package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.net.URI
import java.security.MessageDigest
import java.util.zip.GZIPInputStream
import java.util.zip.GZIPOutputStream
import java.util.zip.ZipInputStream
import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.IvParameterSpec
import javax.crypto.spec.SecretKeySpec

/*
 * Stickers (card 32c97057, Olaf 10.10.): the twin of Ubuntu's linux/lichat/sticker.py – both checked against
 * docs/sticker-faelle.json (StickerTest / test_sticker.py).
 *
 * Formats: WebP (still or animated), PNG/APNG, TGS (Lottie, gzip JSON), WebM – unchanged except their metadata
 * (WebP: EXIF/XMP chunks, PNG: text/time chunks, TGS: the top-level "meta"). WebM goes as it is.
 * On the phone only, sealed with the account key like the chats: sticker/index.bin (LICHATS1), one file per sticker
 * (LICHATS2). Shelves: „pakete“ and „meine“ stay until removed; „verlauf“ (own stickers from photos) goes after
 * „behalten“ without use, a pinned one stays. Network only for a Signal pack, only when asked (fetchSignalPack).
 */

private val INDEX_MAGIC = "LICHATS1".toByteArray()
private val FILE_MAGIC = "LICHATS2".toByteArray()
const val STICKER_MAX = 1024 * 1024
private const val TGS_MAX = 2 * 1024 * 1024
private const val PACK_MAX = 200
val STICKER_KEEP = linkedMapOf<String, Long?>("tag" to 86400L, "woche" to 7 * 86400L, "monat" to 30 * 86400L, "immer" to null)
const val STICKER_KEEP_DEFAULT = "woche"
const val STICKER_RECENT_MAX = 30
const val SIGNAL_CDN = "https://cdn.signal.org/stickers"
/** Effects (version 2): only the name travels – the receiver's own sensors make it move; no sensor value leaves the phone. */
val STICKER_EFFECTS = listOf("kontur", "comic", "aufgeblaeht", "glaenzend", "wackelpudding", "glitzer", "leuchten")
private val EXTENSIONS = mapOf("image/webp" to "webp", "image/png" to "png", "application/x-tgsticker" to "tgs",
    "video/webm" to "webm", "image/gif" to "gif")

class StickerException(message: String) : LiChatException(message)

/** One sticker before it is stored: its bytes (cleaned), type and emoji. */
class StickerItem(val data: ByteArray, val mime: String, val emoji: String = "", val name: String = "")

/** A pack to add: from WhatsApp, files (Telegram) or Signal. */
class StickerPack(val name: String, val author: String, val source: String, val stickers: List<StickerItem>,
                  val signal: Pair<String, String>? = null)

object Sticker {
    fun sniff(data: ByteArray): String? = when {
        data.size >= 12 && data.startsWith("RIFF") && String(data, 8, 4, Charsets.ISO_8859_1) == "WEBP" -> "image/webp"
        data.size >= 8 && data.copyOfRange(0, 8).contentEquals(byteArrayOf(-119, 80, 78, 71, 13, 10, 26, 10)) -> "image/png"
        data.size >= 2 && data[0] == 0x1f.toByte() && data[1] == 0x8b.toByte() -> "application/x-tgsticker"
        data.size >= 4 && data.copyOfRange(0, 4).contentEquals(byteArrayOf(0x1a, 0x45, 0xdf.toByte(), 0xa3.toByte())) -> "video/webm"
        data.size >= 6 && (data.startsWith("GIF87a") || data.startsWith("GIF89a")) -> "image/gif"
        else -> null
    }

    private fun ByteArray.startsWith(text: String) = size >= text.length && String(this, 0, text.length, Charsets.ISO_8859_1) == text
    private fun ByteArray.contains(text: String, from: Int, to: Int): Boolean =
        String(this, from.coerceAtMost(size), (to.coerceAtMost(size) - from).coerceAtLeast(0), Charsets.ISO_8859_1).contains(text)

    fun animated(data: ByteArray): Boolean = when (sniff(data)) {
        "image/webp" -> data.contains("ANIM", 12, 4096)
        "image/png" -> data.contains("acTL", 0, 4096)
        "application/x-tgsticker", "video/webm", "image/gif" -> true
        else -> false
    }

    private fun le32(b: ByteArray, at: Int) = (b[at].toInt() and 255) or ((b[at + 1].toInt() and 255) shl 8) or
        ((b[at + 2].toInt() and 255) shl 16) or ((b[at + 3].toInt() and 255) shl 24)
    private fun be32(b: ByteArray, at: Int) = ((b[at].toInt() and 255) shl 24) or ((b[at + 1].toInt() and 255) shl 16) or
        ((b[at + 2].toInt() and 255) shl 8) or (b[at + 3].toInt() and 255)

    private fun webpClean(data: ByteArray): ByteArray {
        val out = ByteArrayOutputStream()
        var pos = 12
        while (pos + 8 <= data.size) {
            val tag = String(data, pos, 4, Charsets.ISO_8859_1)
            val size = le32(data, pos + 4)
            if (size < 0 || pos + 8 + size > data.size) throw StickerException("WebP unvollständig")
            val padded = size + (size and 1)
            val chunk = data.copyOfRange(pos, minOf(data.size, pos + 8 + padded))
            if (tag == "VP8X") chunk[8] = (chunk[8].toInt() and (0x08 or 0x04).inv()).toByte()     // no EXIF, no XMP
            if (tag != "EXIF" && tag != "XMP ") out.write(chunk)
            pos += 8 + padded
        }
        val body = out.toByteArray()
        if (body.size < 4 || String(body, 0, 4, Charsets.ISO_8859_1) !in setOf("VP8 ", "VP8L", "VP8X")) throw StickerException("WebP ohne Bild")
        val size = body.size + 4
        return "RIFF".toByteArray() + byteArrayOf(size.toByte(), (size shr 8).toByte(), (size shr 16).toByte(), (size shr 24).toByte()) +
            "WEBP".toByteArray() + body
    }

    private val PNG_DROP = setOf("tEXt", "zTXt", "iTXt", "eXIf", "tIME", "dSIG")
    private val PNG_END = byteArrayOf(73, 69, 78, 68, -82, 66, 96, -126)          // IEND + CRC

    private fun pngClean(data: ByteArray): ByteArray {
        val out = ByteArrayOutputStream()
        out.write(data, 0, 8)
        var pos = 8
        while (pos + 12 <= data.size) {
            val size = be32(data, pos)
            val tag = String(data, pos + 4, 4, Charsets.ISO_8859_1)
            if (size < 0 || pos + 12 + size > data.size) throw StickerException("PNG unvollständig")
            if (tag !in PNG_DROP) out.write(data, pos, 12 + size)
            pos += 12 + size
            if (tag == "IEND") break
        }
        val result = out.toByteArray()
        if (result.size < 16 || String(result, 12, 4, Charsets.ISO_8859_1) != "IHDR" ||
            !result.copyOfRange(result.size - 8, result.size).contentEquals(PNG_END)) throw StickerException("PNG unvollständig")
        return result
    }

    private fun tgsClean(data: ByteArray): ByteArray {
        val plain = try {
            GZIPInputStream(ByteArrayInputStream(data)).use { input -> readLimited(input, TGS_MAX) }
        } catch (e: java.io.IOException) { throw StickerException("TGS kaputt") }
        val lottie = try { JSONObject(String(plain, Charsets.UTF_8)) } catch (e: org.json.JSONException) { throw StickerException("TGS kaputt") }
        if (!lottie.has("layers")) throw StickerException("Kein Lottie-Sticker")
        lottie.remove("meta")
        val out = ByteArrayOutputStream()
        GZIPOutputStream(out).use { it.write(lottie.toString().toByteArray()) }
        return out.toByteArray()
    }

    private fun readLimited(input: java.io.InputStream, limit: Int): ByteArray {
        val out = ByteArrayOutputStream()
        val buffer = ByteArray(16 * 1024)
        while (true) {
            val n = input.read(buffer)
            if (n < 0) break
            out.write(buffer, 0, n)
            if (out.size() > limit) throw StickerException("Sticker zu groß")
        }
        return out.toByteArray()
    }

    /** (bytes without metadata, mime) – or StickerException for anything that is no sticker. */
    fun clean(data: ByteArray): Pair<ByteArray, String> {
        if (data.size > STICKER_MAX) throw StickerException("Sticker zu groß (höchstens 1 MB)")
        return when (val mime = sniff(data)) {
            "image/webp" -> webpClean(data) to mime
            "image/png" -> pngClean(data) to mime
            "application/x-tgsticker" -> tgsClean(data) to mime
            "video/webm", "image/gif" -> data to mime
            else -> throw StickerException("Kein Sticker (WebP, PNG, APNG, TGS oder WebM)")
        }
    }

    fun id(data: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }.take(16)
    fun fileName(mime: String, sid: String) = "sticker-${sid.take(8)}.${EXTENSIONS[mime] ?: "bin"}"

    // ------------------------------------------------------------------------------------------ import

    /** Stickers cleaned, saved pictures (also JPEG) made 512 px WebP (Olaf 10.10.); the rest is skipped. */
    private fun items(files: List<Pair<String, ByteArray>>): List<StickerItem> = files.mapNotNull { (file, data) ->
        runCatching { if (data.size <= 20 * STICKER_MAX) StickerPictures.asSticker(data) else clean(data) }.getOrNull()
            ?.let { (clean, mime) -> StickerItem(clean, mime, "", labelOf(file)) }
    }

    /** „pepe_happy-02.png“ → „pepe happy 02“ – a name screen readers can say (Michelle: only numbers before). */
    fun labelOf(fileName: String): String =
        fileName.substringAfterLast('/').substringBeforeLast('.').replace(Regex("[_\\-.]+"), " ").trim().take(60)

    // ------------------------------------------------------------------------------------------ archives (Olaf 10.10.)
    // ZIP, .wastickers and tar(.gz) here; RAR and 7z only on Ubuntu for now (no free RAR5 reader for Android without
    // building libarchive into the core). Only read, never written to disk – names only group (no zip slip) –, with
    // limits against archive bombs; encrypted archives refused with a note. Every folder inside becomes a pack.
    private const val ARCHIVE_FILES = 600
    private const val ARCHIVE_TOTAL = 150L * 1024 * 1024
    private const val ARCHIVE_FILE = 25 * 1024 * 1024
    private const val ARCHIVE_RATIO = 200

    fun archiveKind(data: ByteArray): String? = when {
        data.size >= 4 && data[0] == 'P'.code.toByte() && data[1] == 'K'.code.toByte() && (data[2] == 3.toByte() || data[2] == 5.toByte()) -> "zip"
        data.size >= 7 && String(data, 0, 6, Charsets.ISO_8859_1) == "Rar!\u001a\u0007" -> "rar"
        data.size >= 6 && data.copyOfRange(0, 6).contentEquals(byteArrayOf(0x37, 0x7a, 0xbc.toByte(), 0xaf.toByte(), 0x27, 0x1c)) -> "7z"
        data.size > 262 && String(data, 257, 5, Charsets.ISO_8859_1) == "ustar" -> "tar"
        data.size >= 2 && data[0] == 0x1f.toByte() && data[1] == 0x8b.toByte() -> runCatching {
            val head = GZIPInputStream(ByteArrayInputStream(data)).use { input -> ByteArray(512).also { b -> var n = 0; while (n < 512) { val k = input.read(b, n, 512 - n); if (k < 0) break; n += k } } }
            if (String(head, 257, 5, Charsets.ISO_8859_1) == "ustar") "tar.gz" else null
        }.getOrNull()
        else -> null
    }

    /** A path inside an archive as folder parts only – „..“, absolute and drive parts dropped. */
    fun safeName(name: String): String = name.split('/', '\\').filter { it.isNotEmpty() && it != "." && it != ".." && !it.endsWith(":") }.joinToString("/")

    private fun checked(entries: List<Pair<String, ByteArray>>, packed: Int): List<Pair<String, ByteArray>> {
        val total = entries.sumOf { it.second.size.toLong() }
        if (entries.size > ARCHIVE_FILES || total > ARCHIVE_TOTAL) throw StickerException("Das Archiv ist zu groß für ein Sticker-Paket")
        if (packed > 0 && total > ARCHIVE_RATIO.toLong() * packed && total > 10L * 1024 * 1024) throw StickerException("Das Archiv packt sich verdächtig stark aus – nicht übernommen")
        return entries
    }

    private fun readTar(input: java.io.InputStream): List<Pair<String, ByteArray>> {
        val entries = mutableListOf<Pair<String, ByteArray>>()
        val header = ByteArray(512)
        fun full(buffer: ByteArray): Boolean { var n = 0; while (n < buffer.size) { val k = input.read(buffer, n, buffer.size - n); if (k < 0) return false; n += k }; return true }
        while (full(header)) {
            if (header.all { it == 0.toByte() }) break
            fun text(from: Int, length: Int) = String(header, from, length, Charsets.UTF_8).substringBefore('\u0000').trim()
            val size = text(124, 12).ifEmpty { "0" }.toLong(8)
            val type = header[156].toInt().toChar()
            val prefix = if (String(header, 257, 5, Charsets.ISO_8859_1) == "ustar") text(345, 155) else ""
            val name = (if (prefix.isNotEmpty()) "$prefix/" else "") + text(0, 100)
            if (size < 0 || size > ARCHIVE_FILE) throw StickerException("Das Archiv ist zu groß für ein Sticker-Paket")
            val body = ByteArray(size.toInt())
            if (!full(body)) throw StickerException("Das Archiv ist beschädigt")
            val pad = ((512 - size % 512) % 512).toInt()
            if (pad > 0) full(ByteArray(pad))
            if (type == '0' || type == '\u0000') {                // regular files only – links, devices never
                entries.add(safeName(name) to body)
                if (entries.size > ARCHIVE_FILES) throw StickerException("Das Archiv ist zu groß für ein Sticker-Paket")
            }
        }
        return entries
    }

    /** [(path inside, bytes)] of the files in an archive – or StickerException (unknown, encrypted, too big). */
    fun readArchive(data: ByteArray): List<Pair<String, ByteArray>> = when (archiveKind(data)) {
        "zip" -> {
            val entries = mutableListOf<Pair<String, ByteArray>>()
            try {
                ZipInputStream(ByteArrayInputStream(data)).use { zip ->
                    while (true) {
                        val entry = zip.nextEntry ?: break
                        if (entry.isDirectory) continue
                        val out = ByteArrayOutputStream(); val buffer = ByteArray(32 * 1024)
                        while (true) { val n = zip.read(buffer); if (n < 0) break; out.write(buffer, 0, n); if (out.size() > ARCHIVE_FILE) throw StickerException("Das Archiv ist zu groß für ein Sticker-Paket") }
                        entries.add(safeName(entry.name) to out.toByteArray())
                        if (entries.size > ARCHIVE_FILES) throw StickerException("Das Archiv ist zu groß für ein Sticker-Paket")
                    }
                }
            } catch (e: java.util.zip.ZipException) {
                throw StickerException(if ((e.message ?: "").contains("encrypt", true)) "Das Archiv ist verschlüsselt – bitte ohne Passwort packen" else "Das ZIP-Archiv ist beschädigt")
            }
            checked(entries, data.size)
        }
        "tar" -> checked(readTar(ByteArrayInputStream(data)), data.size)
        "tar.gz" -> checked(GZIPInputStream(ByteArrayInputStream(data)).use { readTar(it) }, data.size)
        "rar", "7z" -> throw StickerException("RAR- und 7z-Pakete gehen auf dem Handy noch nicht – bitte als ZIP (am Computer gehen sie schon)")
        else -> throw StickerException("Unbekanntes Archiv (ZIP oder tar.gz)")
    }

    /** An archive → its packs: its own files one pack (named like the archive), every folder another (named like it). */
    fun parseArchive(data: ByteArray, name: String = "Sticker"): List<StickerPack> {
        var groups = linkedMapOf<String, MutableList<Pair<String, ByteArray>>>()
        for ((path, content) in readArchive(data)) {
            val base = path.substringAfterLast('/')
            if (base.isEmpty() || base.startsWith(".") || path.contains("__MACOSX")) continue
            groups.getOrPut(if ('/' in path) path.substringBeforeLast('/') else "") { mutableListOf() }.add(base to content)
        }
        if (groups.size == 1 && "" !in groups) groups = linkedMapOf("" to groups.values.first())     // one folder around all
        val packs = groups.keys.sorted().mapNotNull { folder ->
            val files = groups.getValue(folder)
            val label = if (folder.isEmpty()) name else folder.substringAfterLast('/')
            runCatching {
                if (files.any { it.first == "contents.json" || it.first == "title.txt" }) {
                    val out = ByteArrayOutputStream()
                    java.util.zip.ZipOutputStream(out).use { z -> files.forEach { (n, d) -> z.putNextEntry(java.util.zip.ZipEntry(n)); z.write(d); z.closeEntry() } }
                    parseWastickers(out.toByteArray(), label)
                } else parseFiles(files, label, "datei")
            }.getOrNull()
        }
        if (packs.isEmpty()) throw StickerException("Im Archiv sind keine Bilder oder Sticker")
        return packs
    }

    /** [(name, bytes)] from a ZIP – sizes checked while unpacking (no zip bombs), folders flattened, hidden files out. */
    fun readZip(data: ByteArray, limit: Int = PACK_MAX): List<Pair<String, ByteArray>> {
        val files = mutableListOf<Pair<String, ByteArray>>()
        try {
            ZipInputStream(ByteArrayInputStream(data)).use { zip ->
                while (true) {
                    val entry = zip.nextEntry ?: break
                    val base = entry.name.substringAfterLast('/')
                    if (entry.isDirectory || base.isEmpty() || base.startsWith(".")) continue
                    val bytes = runCatching { readLimited(zip, STICKER_MAX) }.getOrNull() ?: continue
                    files.add(base to bytes)
                    if (files.size > limit + 10) break
                }
            }
        } catch (e: java.io.IOException) { throw StickerException("Kein Sticker-Paket (ZIP)") }
        if (files.isEmpty() && !(data.size >= 4 && data[0] == 'P'.code.toByte() && data[1] == 'K'.code.toByte())) throw StickerException("Kein Sticker-Paket (ZIP)")
        return files
    }

    /** A WhatsApp pack (.wastickers / ZIP): title.txt + author.txt + WebPs, or a contents.json like WhatsApp's sample app. */
    fun parseWastickers(data: ByteArray, fallback: String = "WhatsApp-Paket"): StickerPack {
        val files = readZip(data).toMap()
        var name = fallback
        var author = ""
        val emojis = mutableMapOf<String, String>()
        files["contents.json"]?.let { raw ->
            runCatching {
                val pack = JSONObject(String(raw, Charsets.UTF_8)).getJSONArray("sticker_packs").getJSONObject(0)
                name = pack.optString("name").ifEmpty { name }
                author = pack.optString("publisher")
                val list = pack.optJSONArray("stickers") ?: JSONArray()
                for (i in 0 until list.length()) {
                    val s = list.getJSONObject(i)
                    val e = s.optJSONArray("emojis")
                    emojis[s.optString("image_file")] = (0 until (e?.length() ?: 0)).joinToString("") { e!!.optString(it) }.take(8)
                }
            }
        }
        files["title.txt"]?.let { name = String(it, Charsets.UTF_8).trim().ifEmpty { name } }
        files["author.txt"]?.let { author = String(it, Charsets.UTF_8).trim() }
        val stickers = files.keys.sorted().filterNot { it.startsWith("tray") || it.endsWith(".json") || it.endsWith(".txt") }.mapNotNull { file ->
            runCatching { clean(files.getValue(file)) }.getOrNull()?.let { (clean, mime) -> StickerItem(clean, mime, emojis[file] ?: "", labelOf(file)) }
        }
        if (stickers.isEmpty()) throw StickerException("Im Paket sind keine Sticker")
        return StickerPack(name.take(80), author.take(80), "whatsapp", stickers.take(PACK_MAX))
    }

    /** Single sticker files or ZIPs of them (Telegram exports .webp/.tgs/.webm). */
    fun parseFiles(files: List<Pair<String, ByteArray>>, name: String = "Sticker", source: String = "datei"): StickerPack {
        val flat = files.flatMap { (file, data) ->
            if (archiveKind(data) != null) readArchive(data).map { it.first.substringAfterLast('/') to it.second } else listOf(file to data)
        }
        val stickers = items(flat)
        if (stickers.isEmpty()) throw StickerException("Keine Sticker gefunden (WebP, PNG, APNG, TGS oder WebM)")
        return StickerPack(name.take(80), "", source, stickers.take(PACK_MAX))
    }

    /** (pack_id, pack_key) from a Signal sticker link – or null. Order of the two parts does not matter. */
    fun signalLink(text: String?): Pair<String, String>? {
        val t = text?.trim() ?: return null
        if (!t.contains("signal.art/addstickers") && !t.contains("sgnl://addstickers")) return null
        val id = Regex("pack_id=([0-9a-fA-F]{32})").find(t)?.groupValues?.get(1) ?: return null
        val key = Regex("pack_key=([0-9a-fA-F]{64})").find(t)?.groupValues?.get(1) ?: return null
        return id.lowercase() to key.lowercase()
    }

    private fun hex(text: String) = ByteArray(text.length / 2) { text.substring(it * 2, it * 2 + 2).toInt(16).toByte() }

    private fun hmac(key: ByteArray, data: ByteArray): ByteArray =
        Mac.getInstance("HmacSHA256").apply { init(SecretKeySpec(key, "HmacSHA256")) }.doFinal(data)

    /** HKDF-SHA256(pack_key, salt 32×0, info "Sticker Pack", 64) → (AES key, HMAC key), as Signal does it. */
    private fun signalKeys(packKey: String): Pair<ByteArray, ByteArray> {
        val prk = hmac(ByteArray(32), hex(packKey))
        val info = "Sticker Pack".toByteArray()
        val t1 = hmac(prk, info + byteArrayOf(1))
        val t2 = hmac(prk, t1 + info + byteArrayOf(2))
        return t1 to t2
    }

    fun signalDecrypt(blob: ByteArray, packKey: String): ByteArray {
        val (aes, mac) = signalKeys(packKey)
        if (blob.size < 16 + 16 + 32) throw StickerException("Signal-Paket kaputt")
        val body = blob.copyOfRange(0, blob.size - 32)
        if (!MessageDigest.isEqual(hmac(mac, body), blob.copyOfRange(blob.size - 32, blob.size))) throw StickerException("Signal-Paket: Schlüssel passt nicht")
        return try {
            Cipher.getInstance("AES/CBC/PKCS5Padding").apply { init(Cipher.DECRYPT_MODE, SecretKeySpec(aes, "AES"), IvParameterSpec(body, 0, 16)) }
                .doFinal(body, 16, body.size - 16)
        } catch (e: java.security.GeneralSecurityException) { throw StickerException("Signal-Paket kaputt") }
    }

    /** Only for tests and our own test packs. */
    fun signalEncrypt(plain: ByteArray, packKey: String, iv: ByteArray = ByteArray(16).also { java.security.SecureRandom().nextBytes(it) }): ByteArray {
        val (aes, mac) = signalKeys(packKey)
        val body = iv + Cipher.getInstance("AES/CBC/PKCS5Padding").apply { init(Cipher.ENCRYPT_MODE, SecretKeySpec(aes, "AES"), IvParameterSpec(iv)) }.doFinal(plain)
        return body + hmac(mac, body)
    }

    private class Reader(val data: ByteArray) {
        var pos = 0
        fun varint(): Long {
            var value = 0L; var shift = 0
            while (true) {
                if (pos >= data.size) throw StickerException("Signal-Paket kaputt")
                val b = data[pos++].toInt() and 255
                value = value or ((b and 0x7f).toLong() shl shift)
                if (b and 0x80 == 0) return value
                shift += 7
            }
        }
        fun fields(): List<Pair<Int, Any>> {
            val out = mutableListOf<Pair<Int, Any>>()
            while (pos < data.size) {
                val key = varint()
                val number = (key shr 3).toInt()
                when ((key and 7).toInt()) {
                    0 -> out.add(number to varint())
                    2 -> { val n = varint().toInt(); if (n < 0 || pos + n > data.size) throw StickerException("Signal-Paket kaputt")
                        out.add(number to data.copyOfRange(pos, pos + n)); pos += n }
                    5 -> pos += 4
                    1 -> pos += 8
                    else -> throw StickerException("Signal-Paket kaputt")
                }
            }
            return out
        }
    }

    /** Pack {title=1, author=2, cover=3, stickers=4 {id=1, emoji=2, contentType=3}} → (name, author, [(id, emoji)]). */
    fun parseSignalManifest(data: ByteArray): Triple<String, String, List<Pair<Int, String>>> {
        var name = "Signal-Paket"; var author = ""
        val stickers = mutableListOf<Pair<Int, String>>()
        for ((number, value) in Reader(data).fields()) {
            when (number) {
                1 -> name = String(value as ByteArray, Charsets.UTF_8).take(80)
                2 -> author = String(value as ByteArray, Charsets.UTF_8).take(80)
                4 -> {
                    var id = 0; var emoji = ""
                    for ((inner, item) in Reader(value as ByteArray).fields()) {
                        if (inner == 1) id = (item as Long).toInt()
                        if (inner == 2) emoji = String(item as ByteArray, Charsets.UTF_8).take(8)
                    }
                    stickers.add(id to emoji)
                }
            }
        }
        return Triple(name, author, stickers)
    }

    /** Load a Signal pack ONCE from Signal's CDN – only after the person said yes (the question names the server). */
    fun fetchSignalPack(packId: String, packKey: String, get: (String) -> ByteArray = ::download): StickerPack {
        val (name, author, list) = parseSignalManifest(signalDecrypt(get("$SIGNAL_CDN/$packId/manifest.proto"), packKey))
        val stickers = list.take(PACK_MAX).mapNotNull { (number, emoji) ->
            runCatching { clean(signalDecrypt(get("$SIGNAL_CDN/$packId/full/$number"), packKey)) }.getOrNull()
                ?.let { (data, mime) -> StickerItem(data, mime, emoji) }
        }
        if (stickers.isEmpty()) throw StickerException("Im Signal-Paket sind keine Sticker")
        return StickerPack(name, author, "signal", stickers, packId to packKey)
    }

    private fun download(url: String): ByteArray {
        val connection = URI(url).toURL().openConnection() as java.net.HttpURLConnection
        connection.connectTimeout = 15_000
        connection.readTimeout = 20_000
        connection.setRequestProperty("User-Agent", "LiChat")
        try {
            if (connection.responseCode != 200) throw StickerException("Signal antwortet nicht (${connection.responseCode})")
            return connection.inputStream.use { readLimited(it, STICKER_MAX * 2) }
        } finally { connection.disconnect() }
    }

    // ------------------------------------------------------------------------------------------ checkerboard (Olaf 10.10.)
    // A fake checkerboard burnt into „transparent“ pictures from an image search: learn it at the edge, flood only through
    // pixels with exactly the colour the checkerboard would have there, close the bites – the twin of sticker.py.

    class Checker(val cell: Int, val offset: Int, val light: IntArray, val dark: IntArray, val firstLight: Boolean)

    fun learnChecker(pixels: IntArray, width: Int, height: Int): Checker? {
        if (width < 8 || height < 3) return null
        val row = IntArray(width) { pixels[width + it] }
        val light = row.map { (((it shr 16) and 255) + ((it shr 8) and 255) + (it and 255)) / 3.0 }
        val middle = (light.max() + light.min()) / 2
        val bits = light.map { it > middle }
        val runs = mutableListOf<Int>()
        var n = 1
        for (i in 1 until bits.size) { if (bits[i] == bits[i - 1]) n++ else { runs.add(n); n = 1 } }
        runs.add(n)
        if (runs.size < 4) return null
        val inner = runs.subList(1, runs.size - 1)
        val cell = inner.distinct().maxWith(compareBy<Int>({ v -> inner.count { it == v } }, { -it }))
        val offset = Math.floorMod(cell - runs[0], cell)
        fun common(want: Boolean): IntArray {
            val found = linkedMapOf<List<Int>, Int>()
            for (x in 0 until width) if (bits[x] == want) {
                val p = row[x]
                val key = listOf(((p shr 16) and 255) / 8 * 8, ((p shr 8) and 255) / 8 * 8, (p and 255) / 8 * 8)
                found[key] = (found[key] ?: 0) + 1
            }
            val best = found.entries.maxWith(compareBy<Map.Entry<List<Int>, Int>>({ it.value }, { it.key[0] }, { it.key[1] }, { it.key[2] })).key
            return best.toIntArray()
        }
        return Checker(cell, offset, common(true), common(false), bits[0])
    }

    private fun fits(c: Checker, pixel: Int, x: Int, y: Int, tolerance: Int): Boolean {
        val parity = ((x + c.offset) / c.cell + (y + c.offset) / c.cell) % 2
        val e = if ((parity == 0) == c.firstLight) c.light else c.dark
        return kotlin.math.abs(((pixel shr 16) and 255) - e[0]) + kotlin.math.abs(((pixel shr 8) and 255) - e[1]) +
            kotlin.math.abs((pixel and 255) - e[2]) <= tolerance
    }

    fun hasCheckerboard(pixels: IntArray, width: Int, height: Int, tolerance: Int = 40): Boolean {
        if ((pixels.indices step 97).any { ((pixels[it] ushr 24) and 255) < 250 }) return false
        val c = learnChecker(pixels, width, height) ?: return false
        if (c.cell !in 4..48) return false
        for (colour in listOf(c.light, c.dark)) if (colour.min() < 140 || colour.max() - colour.min() > 24) return false
        if (kotlin.math.abs(c.light.sum() - c.dark.sum()) / 3.0 !in 8.0..100.0) return false
        val edge = (0 until width).map { it to 0 } + (0 until height).map { 0 to it }
        return edge.count { (x, y) -> fits(c, pixels[y * width + x], x, y, tolerance) } >= 0.8 * edge.size
    }

    /** true = background (connected to the edge, has the checkerboard's colour at its place). */
    fun checkerMask(pixels: IntArray, width: Int, height: Int, c: Checker, tolerance: Int = 40): BooleanArray {
        val gone = BooleanArray(width * height)
        val seen = BooleanArray(width * height)
        val queue = ArrayDeque<Int>()
        for (x in 0 until width) { queue.add(x); queue.add((height - 1) * width + x) }
        for (y in 0 until height) { queue.add(y * width); queue.add(y * width + width - 1) }
        while (queue.isNotEmpty()) {
            val at = queue.removeFirst()
            if (seen[at]) continue
            seen[at] = true
            val x = at % width; val y = at / width
            if (!fits(c, pixels[at], x, y, tolerance)) continue
            gone[at] = true
            if (x + 1 < width) queue.add(at + 1)
            if (x > 0) queue.add(at - 1)
            if (y + 1 < height) queue.add(at + width)
            if (y > 0) queue.add(at - width)
        }
        return gone
    }

    /** Square max (dilate) or min (erode) filter of size k, separable, window clipped at the edges – like Pillow's. */
    private fun filter(mask: BooleanArray, width: Int, height: Int, k: Int, max: Boolean): BooleanArray {
        val r = k / 2
        val rows = BooleanArray(mask.size)
        for (y in 0 until height) for (x in 0 until width) {
            var v = !max
            for (i in maxOf(0, x - r)..minOf(width - 1, x + r)) { val m = mask[y * width + i]; if (max && m) { v = true; break }; if (!max && !m) { v = false; break } }
            rows[y * width + x] = v
        }
        val out = BooleanArray(mask.size)
        for (y in 0 until height) for (x in 0 until width) {
            var v = !max
            for (j in maxOf(0, y - r)..minOf(height - 1, y + r)) { val m = rows[j * width + x]; if (max && m) { v = true; break }; if (!max && !m) { v = false; break } }
            out[y * width + x] = v
        }
        return out
    }

    /** What stays (true) after removing the checkerboard and closing the bites – or null if there is no pattern. */
    fun checkerKeep(pixels: IntArray, width: Int, height: Int, tolerance: Int = 40): BooleanArray? {
        val c = learnChecker(pixels, width, height) ?: return null
        val gone = checkerMask(pixels, width, height, c, tolerance)
        val k = if (c.cell % 2 == 0) c.cell + 1 else c.cell + 2
        val kept = BooleanArray(gone.size) { !gone[it] }
        return filter(filter(kept, width, height, k, true), width, height, k, false)
    }

    /** Edge-connected pixels close (per channel ≤ tolerance) to one of the four corner colours become transparent – the
     *  same rule as Ubuntu's sticker.remove_background. Pixels as ARGB ints. */
    fun removeBackground(pixels: IntArray, width: Int, height: Int, tolerance: Int = 40): IntArray {
        val out = pixels.copyOf()
        val corners = listOf(pixels[0], pixels[width - 1], pixels[(height - 1) * width], pixels[height * width - 1]).map { it and 0xFFFFFF }.distinct()
        fun near(color: Int) = corners.any { c ->
            kotlin.math.abs(((color shr 16) and 255) - ((c shr 16) and 255)) <= tolerance &&
                kotlin.math.abs(((color shr 8) and 255) - ((c shr 8) and 255)) <= tolerance &&
                kotlin.math.abs((color and 255) - (c and 255)) <= tolerance
        }
        val seen = BooleanArray(width * height)
        val queue = ArrayDeque<Int>()
        for (x in 0 until width) { queue.add(x); queue.add((height - 1) * width + x) }
        for (y in 0 until height) { queue.add(y * width); queue.add(y * width + width - 1) }
        while (queue.isNotEmpty()) {
            val at = queue.removeFirst()
            if (seen[at]) continue
            seen[at] = true
            if (!near(pixels[at])) continue
            out[at] = pixels[at] and 0x00FFFFFF
            val x = at % width; val y = at / width
            if (x + 1 < width && !seen[at + 1]) queue.add(at + 1)
            if (x > 0 && !seen[at - 1]) queue.add(at - 1)
            if (y + 1 < height && !seen[at + width]) queue.add(at + width)
            if (y > 0 && !seen[at - width]) queue.add(at - width)
        }
        return out
    }
}

/** The sticker shelves of an account, sealed with the account key (like chats.bin). */
class StickerStore(val folder: File, private val key: ByteArray, private val now: () -> Double = { System.currentTimeMillis() / 1000.0 }) {
    init { folder.mkdirs(); folder.setReadable(false, false); folder.setReadable(true, true); folder.setExecutable(false, false); folder.setExecutable(true, true) }

    private var cached: JSONObject? = null

    fun index(): JSONObject {
        cached?.let { return it }
        val file = File(folder, "index.bin")
        val loaded = runCatching { if (file.exists()) JSONObject(String(unseal(key, INDEX_MAGIC, file.readBytes()))) else JSONObject() }.getOrDefault(JSONObject())
        for (shelf in listOf("pakete", "meine", "verlauf", "benutzt")) if (!loaded.has(shelf)) loaded.put(shelf, JSONArray())
        if (!loaded.has("behalten")) loaded.put("behalten", STICKER_KEEP_DEFAULT)
        cached = loaded
        return loaded
    }

    private fun save() = writePrivate(File(folder, "index.bin"), seal(key, INDEX_MAGIC, index().toString().toByteArray()))

    private fun store(data: ByteArray): String {
        val sid = Sticker.id(data)
        val file = File(folder, "$sid.bin")
        if (!file.exists()) writePrivate(file, seal(key, FILE_MAGIC, data))
        return sid
    }

    fun data(sid: String): ByteArray = unseal(key, FILE_MAGIC, File(folder, "$sid.bin").readBytes())

    private fun JSONArray.objects() = (0 until length()).map { getJSONObject(it) }
    private fun shelf(name: String) = index().getJSONArray(name)
    private fun setShelf(name: String, items: List<JSONObject>) { index().put(name, JSONArray(items)) }

    private fun inUse(sid: String) = shelf("pakete").objects().any { p -> p.getJSONArray("sticker").objects().any { it.getString("id") == sid } } ||
        (shelf("meine").objects() + shelf("verlauf").objects()).any { it.getString("id") == sid }

    private fun dropFile(sid: String) { if (!inUse(sid)) File(folder, "$sid.bin").delete() }

    fun addPack(pack: StickerPack): String {
        // the same files under another name stay a pack of their own (Michelle: the first one was pushed out)
        val pid = pack.signal?.first ?: Sticker.id((pack.name + "\u0000" + pack.stickers.joinToString("") { Sticker.id(it.data) }).toByteArray())
        val old = shelf("pakete").objects().filter { it.getString("id") == pid }
        val entry = JSONObject().put("id", pid).put("name", pack.name).put("autor", pack.author).put("quelle", pack.source)
            .put("sticker", JSONArray(pack.stickers.map { item -> JSONObject().put("id", store(item.data)).put("mime", item.mime).put("emoji", item.emoji)
                .apply { if (item.name.isNotEmpty()) put("name", item.name) } }))
        pack.signal?.let { (id, k) -> entry.put("signal", JSONObject().put("id", id).put("key", k)) }
        setShelf("pakete", shelf("pakete").objects().filter { it.getString("id") != pid } + entry)
        save()
        old.forEach { p -> p.getJSONArray("sticker").objects().forEach { dropFile(it.getString("id")) } }
        return pid
    }

    fun removePack(pid: String) {
        val gone = shelf("pakete").objects().filter { it.getString("id") == pid }
        setShelf("pakete", shelf("pakete").objects().filter { it.getString("id") != pid })
        save()
        gone.forEach { p -> p.getJSONArray("sticker").objects().forEach { dropFile(it.getString("id")) } }
    }

    fun movePack(pid: String, to: Int) {
        val packs = shelf("pakete").objects().toMutableList()
        val pack = packs.firstOrNull { it.getString("id") == pid } ?: return
        packs.remove(pack)
        packs.add(to.coerceIn(0, packs.size), pack)
        setShelf("pakete", packs)
        save()
    }

    /** „Zu meinen Stickern“ – a received sticker, for good (until removed). */
    fun keep(data: ByteArray, emoji: String = "", pack: JSONObject? = null): String {
        val (clean, mime) = Sticker.clean(data)
        val sid = store(clean)
        if (shelf("meine").objects().none { it.getString("id") == sid }) {
            val entry = JSONObject().put("id", sid).put("mime", mime).put("emoji", emoji)
            pack?.let { p -> entry.put("paket", JSONObject().apply { listOf("id", "name").forEach { k -> if (p.has(k)) put(k, p.get(k)) } }) }
            shelf("meine").put(entry)
            save()
        }
        return sid
    }

    /** A sticker made from a photo → the Verlauf (goes after „behalten“ without use). */
    fun addOwn(data: ByteArray, effect: String? = null): String {
        val (clean, mime) = Sticker.clean(data)
        val sid = store(clean)
        val entry = shelf("verlauf").objects().firstOrNull { it.getString("id") == sid }
            ?: JSONObject().put("id", sid).put("mime", mime).put("angeheftet", false).also { shelf("verlauf").put(it) }
        entry.put("zuletzt", now())
        if (effect in STICKER_EFFECTS) entry.put("effekt", effect) else entry.remove("effekt")
        save()
        return sid
    }

    fun setEffect(sid: String, effect: String?) {
        val (entry, _) = find(sid)
        entry ?: return
        if (effect in STICKER_EFFECTS) entry.put("effekt", effect) else entry.remove("effekt")
        save()
    }

    /** Sent: an own sticker counts as used again; every sticker goes to the front of „Zuletzt“ (like iOS). */
    fun used(sid: String) {
        shelf("verlauf").objects().firstOrNull { it.getString("id") == sid }?.put("zuletzt", now())
        val used = shelf("benutzt").let { a -> (0 until a.length()).map { a.getString(it) } }
        index().put("benutzt", JSONArray((listOf(sid) + used.filter { it != sid }).take(STICKER_RECENT_MAX)))
        save()
    }

    /** „Zuletzt“: what was sent lately (still there), then own stickers not yet sent – pinned ones first. */
    fun recent(): List<JSONObject> {
        val used = shelf("benutzt").let { a -> (0 until a.length()).map { a.getString(it) } }
        val found = used.mapNotNull { find(it).first } + shelf("verlauf").objects().filter { it.getString("id") !in used }
        return found.sortedBy { !it.optBoolean("angeheftet") }
    }

    fun pin(sid: String, on: Boolean = true) {
        shelf("verlauf").objects().firstOrNull { it.getString("id") == sid }?.let { it.put("angeheftet", on); save() }
    }

    /** One sticker – from the Verlauf, from „Meine“, or out of its pack. */
    fun remove(sid: String) {
        setShelf("verlauf", shelf("verlauf").objects().filter { it.getString("id") != sid })
        setShelf("meine", shelf("meine").objects().filter { it.getString("id") != sid })
        val used = shelf("benutzt").let { a -> (0 until a.length()).map { a.getString(it) } }
        index().put("benutzt", JSONArray(used.filter { it != sid }))
        val packs = shelf("pakete").objects().onEach { p -> p.put("sticker", JSONArray(p.getJSONArray("sticker").objects().filter { it.getString("id") != sid })) }
        setShelf("pakete", packs.filter { it.getJSONArray("sticker").length() > 0 })
        save()
        dropFile(sid)
    }

    /** (entry, pack or null). */
    fun find(sid: String): Pair<JSONObject?, JSONObject?> {
        for (pack in shelf("pakete").objects()) pack.getJSONArray("sticker").objects().firstOrNull { it.getString("id") == sid }?.let { return it to pack }
        return (shelf("meine").objects() + shelf("verlauf").objects()).firstOrNull { it.getString("id") == sid } to null
    }

    fun setKeep(value: String) {
        if (value !in STICKER_KEEP) throw StickerException("unbekannte Dauer")
        index().put("behalten", value)
        save()
        tidy()
    }

    /** Own stickers unused longer than „behalten“ go (pinned ones stay). How many went. */
    fun tidy(): Int {
        val setting = index().optString("behalten").takeIf { it in STICKER_KEEP } ?: STICKER_KEEP_DEFAULT
        val limit = STICKER_KEEP[setting] ?: return 0          // „immer“
        val t = now()
        val gone = shelf("verlauf").objects().filter { !it.optBoolean("angeheftet") && t - it.optDouble("zuletzt", 0.0) > limit }
        if (gone.isNotEmpty()) {
            val ids = gone.map { it.getString("id") }.toSet()
            setShelf("verlauf", shelf("verlauf").objects().filter { it.getString("id") !in ids })
            save()
            ids.forEach { dropFile(it) }
        }
        return gone.size
    }
}
