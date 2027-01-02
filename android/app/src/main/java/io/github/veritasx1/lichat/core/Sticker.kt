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

    // What a picture needs to be shown; all else goes, also what nobody knows yet.
    private val WEBP_KEEP = setOf("VP8X", "VP8 ", "VP8L", "ALPH", "ANIM", "ICCP")
    private val PNG_KEEP = setOf("IHDR", "PLTE", "IDAT", "IEND", "tRNS", "gAMA", "cHRM", "sRGB", "iCCP", "cICP", "sBIT", "bKGD", "pHYs", "acTL", "fcTL", "fdAT")

    private fun webpPieces(data: ByteArray): ByteArray {
        val out = ByteArrayOutputStream(); var pos = 0
        while (pos + 8 <= data.size) {
            val size = le32(data, pos + 4)
            if (size < 0 || size > data.size - pos - 8) throw StickerException("WebP unvollständig")
            if (String(data, pos, 4, Charsets.ISO_8859_1) in setOf("ALPH", "VP8 ", "VP8L")) { out.write(data, pos, 8 + size); if (size and 1 == 1) out.write(0) }
            pos += 8 + size + (size and 1)
        }
        return out.toByteArray()
    }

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
            if (tag == "ANMF") {                              // a frame: its place and time, then pieces like these
                if (size < 16) throw StickerException("WebP unvollständig")
                val inner = webpPieces(chunk.copyOfRange(24, 8 + size)); val whole = inner.size + 16
                out.write("ANMF".toByteArray()); for (i in 0 until 4) out.write(whole ushr (8 * i)); out.write(chunk, 8, 16); out.write(inner)
            } else if (tag in WEBP_KEEP) out.write(chunk)
            pos += 8 + padded
        }
        val body = out.toByteArray()
        if (body.size < 4 || String(body, 0, 4, Charsets.ISO_8859_1) !in setOf("VP8 ", "VP8L", "VP8X")) throw StickerException("WebP ohne Bild")
        val size = body.size + 4
        return "RIFF".toByteArray() + byteArrayOf(size.toByte(), (size shr 8).toByte(), (size shr 16).toByte(), (size shr 24).toByte()) +
            "WEBP".toByteArray() + body
    }

    private val PNG_END = byteArrayOf(73, 69, 78, 68, -82, 66, 96, -126)          // IEND + CRC

    private fun pngClean(data: ByteArray): ByteArray {
        val out = ByteArrayOutputStream()
        out.write(data, 0, 8)
        var pos = 8
        while (pos + 12 <= data.size) {
            val size = be32(data, pos)
            val tag = String(data, pos + 4, 4, Charsets.ISO_8859_1)
            if (size < 0 || pos + 12 + size > data.size) throw StickerException("PNG unvollständig")
            if (tag in PNG_KEEP) out.write(data, pos, 12 + size)
            pos += 12 + size
            if (tag == "IEND") break
        }
        val result = out.toByteArray()
        if (result.size < 16 || String(result, 12, 4, Charsets.ISO_8859_1) != "IHDR" ||
            !result.copyOfRange(result.size - 8, result.size).contentEquals(PNG_END)) throw StickerException("PNG unvollständig")
        return result
    }

    // What a TGS needs to be drawn: these fields and no others, and words only where the drawing knows them. No names, marks, scripts, texts or pictures.
    private val TGS_KEYS = ("a ao b bm c closed ct d ddd e eo fr g h hasMask hd i id ind inv ip ir is it k ks l layers lc lj m masksProperties ml ml2 mm " +
        "mode n o op or os p parent pt r refId rx ry rz s sa sc sh shapes sk so sr st sw sy t td tm to ti tp tr tt ty v w x y z").split(' ').toSet()
    private val TGS_WORDS = mapOf("ty" to Regex("gr|sh|rc|el|sr|fl|st|gf|gs|tr|tm|rd|rp|mm|op|pb|zz|tw"), "mode" to Regex("[nasildf]"), "n" to Regex("[dgo]|[0-9p_]{1,48}"),          // of a movement: the name of its curve, made of its numbers
        "sc" to Regex("#[0-9a-fA-F]{3,8}"))
    private const val TGS_DEEP = 100
    private const val TGS_PARTS = 10                   // how deep parts may stand in parts
    private const val TGS_NODES = 60_000.0            // how much may be drawn at once, everything repeated counted each time
    private const val TGS_CHAIN = 60                   // how many layers may hang on one another
    private const val TGS_THINGS = 200_000             // how many values and lists there may be in all, over all its movements
    private const val TGS_FAR = 100_000.0              // no place, size or width is further out
    private fun tgsStill() = JSONObject("""{"o":{"a":0,"k":100},"r":{"a":0,"k":0},"p":{"a":0,"k":[0,0,0]},"a":{"a":0,"k":[0,0,0]},"s":{"a":0,"k":[100,100,100]}}""")

    /** How long a dash and its gap are together, at their shortest. */
    private fun tgsDash(marks: Any?): Double = (0 until ((marks as? JSONArray)?.length() ?: 0)).mapNotNull { (marks as JSONArray).optJSONObject(it) }.filter { it.opt("n") != "o" }.sumOf { mark ->
        val values = when (val k = (mark.opt("v") as? JSONObject)?.opt("k")) {
            is JSONArray -> (0 until k.length()).flatMap { i -> val s = (k.opt(i) as? JSONObject)?.optJSONArray("s"); if (s == null) listOf(k.opt(i)) else (0 until s.length()).map { s.opt(it) } }
            else -> listOf(k)
        }
        values.filterIsInstance<Number>().minOfOrNull { Math.abs(it.toDouble()) } ?: 0.0
    }

    /** Refuses what never ends or draws without measure: parts inside themselves, or repeated over and over. */
    private fun tgsWeight(lottie: JSONObject) {
        fun all(a: JSONArray?) = (0 until (a?.length() ?: 0)).map { a!!.opt(it) }
        val parts = all(lottie.getJSONArray("assets")).associate { (it as JSONObject).getString("id") to it.getJSONArray("layers") }; val known = mutableMapOf<String, Double>()
        fun most(value: Any?): Double {
            val found = when (val k = (value as? JSONObject)?.opt("k")) {
                is Number -> listOf(k)
                is JSONArray -> all(k).flatMap { x -> if (x is JSONObject) all(x.optJSONArray("s")) + all(x.optJSONArray("e")) else listOf(x) }
                else -> emptyList()
            }
            return found.filterIsInstance<Number>().maxOfOrNull { Math.abs(it.toDouble()) }?.coerceAtLeast(1.0) ?: 1.0
        }
        /** Roughly how long the lines in it are, at most. */
        fun length(node: Any?): Double {
            if (node is JSONArray) return all(node).sumOf { length(it) }
            if (node !is JSONObject) return 0.0
            var inner = node.keys().asSequence().sumOf { length(node.opt(it)) }; val kind = node.opt("ty")
            if (kind == "el" || kind == "rc") inner += 4 * most(node.opt("s"))
            if (kind == "sr") inner += 2 * most(node.opt("pt")) * (most(node.opt("or")) + most(node.opt("ir")))
            (node.opt("v") as? JSONArray)?.let { v ->                 // a path: its points and the handles beside them
                fun pair(p: JSONArray, i: Int) = (p.opt(i) as? Number)?.toDouble() ?: 0.0
                val points = all(v).filterIsInstance<JSONArray>()
                points.forEachIndexed { n, p -> val before = points[if (n == 0) points.size - 1 else n - 1]; inner += Math.abs(pair(p, 0) - pair(before, 0)) + Math.abs(pair(p, 1) - pair(before, 1)) }
                for (side in listOf("i", "o")) for (p in all(node.opt(side) as? JSONArray).filterIsInstance<JSONArray>()) inner += Math.abs(pair(p, 0)) + Math.abs(pair(p, 1))
            }
            return inner
        }
        /** How many things it draws. A repeater repeats what stands in the same list. */
        fun look(node: Any?): Double = when (node) {
            is JSONObject -> 1 + (if (node.opt("ty") == "sr") most(node.opt("pt")) else 0.0) + node.keys().asSequence().sumOf { look(node.opt(it)) }
            is JSONArray -> all(node).fold(all(node).sumOf { x -> look(x) +          // each stroke of a dashed line is drawn on its own
                (if (x is JSONObject && (x.opt("ty") == "st" || x.opt("ty") == "gs") && (x.optJSONArray("d")?.length() ?: 0) > 0) length(node) / tgsDash(x.opt("d")) else 0.0) }) { n, x -> if (x is JSONObject && x.opt("ty") == "rp") minOf(n * most(x.opt("c")), 10 * TGS_NODES) else n }
            else -> 0.0
        }
        fun weigh(layers: JSONArray, deep: Int): Double {
            if (deep > TGS_PARTS) throw StickerException("TGS kaputt")
            var total = 0.0
            for (layer in all(layers)) {
                total += look(layer)
                (layer as JSONObject).optString("refId").takeIf { it.isNotEmpty() }?.let { about -> total += known.getOrPut(about) { weigh(parts.getValue(about), deep + 1) } }
                if (total > TGS_NODES) throw StickerException("TGS zu aufwendig")
            }
            return total
        }
        weigh(lottie.getJSONArray("layers"), 0)
    }

    /** Refuses layers that hang on one another in a circle, or in a chain without measure: who draws follows it up to its end. */
    private fun tgsChain(layers: List<JSONObject>) {
        val above = mutableMapOf<Long?, MutableSet<Long?>>(); val known = mutableMapOf<Long, Int>()          // number → the numbers its layers hang on (one may be there twice)
        fun number(value: Any?) = (value as? Number)?.toDouble()?.toLong()
        for (layer in layers) above.getOrPut(number(layer.opt("ind"))) { mutableSetOf() }.add(number(layer.opt("parent")))
        fun height(which: Long?, deep: Int): Int {
            val up = above[which ?: return 0] ?: return 0
            if (deep > TGS_CHAIN) throw StickerException("TGS kaputt")
            return known[which] ?: (1 + up.maxOf { height(it, deep + 1) }).also { known[which] = it }
        }
        if (above.keys.any { height(it, 1) > TGS_CHAIN }) throw StickerException("TGS kaputt")
    }

    private fun tgsClean(data: ByteArray): ByteArray = ByteArrayOutputStream().also { packed -> GZIPOutputStream(packed).use { it.write(tgsPlain(data).toByteArray()) } }.toByteArray()

    private fun tgsPlain(data: ByteArray): String {
        val plain = try { GZIPInputStream(ByteArrayInputStream(data)).use { input -> readLimited(input, TGS_MAX) } } catch (e: java.io.IOException) { throw StickerException("TGS kaputt") }
        var deep = 0; var things = 0; var inside = false; var escaped = false            // looked at first: what is nested without end, or too much, is never unpacked
        for (b in plain) {
            val c = b.toInt()
            if (inside) { val before = escaped; inside = before || c != 34; escaped = !before && c == 92 }
            else if (c == 44 || c == 91 || c == 123) {
                if (++things > TGS_THINGS) throw StickerException("TGS zu aufwendig")
                if (c != 44 && ++deep > TGS_DEEP) throw StickerException("TGS kaputt")
            } else when (c.toChar()) { '"' -> inside = true; ']', '}' -> deep-- }
        }
        val lottie = try { JSONObject(String(plain, Charsets.UTF_8)) } catch (e: org.json.JSONException) { throw StickerException("TGS kaputt") }
        val drawn = lottie.optJSONArray("layers") ?: throw StickerException("Kein Lottie-Sticker")
        fun each(all: JSONArray?) = (0 until (all?.length() ?: 0)).mapNotNull { all!!.optJSONObject(it) }
        val assets = each(lottie.optJSONArray("assets"))
        val parts = mutableMapOf<String, String>()
        assets.forEachIndexed { n, a -> (a.opt("id") as? String)?.let { if (a.optJSONArray("layers") != null) parts[it] = "c$n" } }

        fun fits(key: String, value: Any?) = value !is String || TGS_WORDS[key]?.matches(value) == true
        fun bare(node: Any?, key: String = ""): Any? = when (node) {
            is JSONArray -> JSONArray().also { out -> for (i in 0 until node.length()) if (fits(key, node.opt(i))) out.put(bare(node.opt(i))) }
            is JSONObject -> JSONObject().also { out -> for (k in node.keys()) { val v = node.opt(k); if (k in TGS_KEYS && fits(k, v)) out.put(k, bare(v, k)) }
                if ((out.opt("ty") == "st" || out.opt("ty") == "gs") && out.has("d") && tgsDash(out.opt("d")) < 1) out.remove("d") }          // too fine to be seen
            is Number -> if (Math.abs(node.toDouble()) <= TGS_FAR) node else throw StickerException("TGS kaputt")
            else -> node
        }
        fun layers(all: JSONArray) = JSONArray(each(all).map { layer ->
            val kept = bare(layer) as JSONObject; val about = layer.opt("refId") as? String; val kind = (layer.opt("ty") as? Number)?.toDouble()
            kept.remove("refId")
            if (kind == 0.0 && about in parts) kept.put("refId", parts[about])
            else if (kind != 1.0 && kind != 3.0 && kind != 4.0) kept.put("ty", 3)          // a text, a picture or nothing: it draws nothing, but others may move with it
            if (kept.optJSONObject("ks") == null) kept.put("ks", tgsStill())
            kept
        }.also(::tgsChain))
        fun value(name: String) = (lottie.opt(name) as? Number)?.toDouble() ?: if (name == "ip" && !lottie.has("ip")) 0.0 else Double.NaN
        if (value("fr") !in 1.0..240.0 || value("w") !in 1.0..10000.0 || value("h") !in 1.0..10000.0 || value("ip") !in 0.0..36000.0 || value("op") !in value("ip") + 1..36000.0) throw StickerException("TGS kaputt")
        val out = JSONObject()
        for (k in listOf("fr", "ip", "op", "w", "h", "ddd", "tgs")) (lottie.opt(k) as? Number)?.let { out.put(k, it) }
        (lottie.opt("v") as? String)?.takeIf { it.matches(Regex("[0-9]{1,3}(\\.[0-9]{1,3}){1,2}")) }?.let { out.put("v", it) }
        out.put("assets", JSONArray(assets.filter { a -> (a.opt("id") as? String) in parts && a.optJSONArray("layers") != null }.map { a -> JSONObject().put("id", parts[a.getString("id")]).put("layers", layers(a.getJSONArray("layers"))) }))
        out.put("layers", layers(drawn))
        tgsWeight(out)
        val text: String? = out.toString()           // null: a number without end
        return text ?: throw StickerException("TGS kaputt")
    }

    // What a WebM needs to be shown, by the element it stands in: „>“ is looked into, „*“ may be long (everything else is a number of at most eight
    // bytes), „_“ has to be there, but its text becomes blanks. All that is not named here goes: titles, tags, dates, fonts, unknown things, old gaps.
    private val WEBM: Map<Long, Map<Long, Char>> = mapOf(
        0L to "1A45DFA3> 18538067>",
        0x1A45DFA3L to "4286 42F7 42F2 42F3 4282 4287 4285",
        0x18538067L to "114D9B74> 1549A966> 1654AE6B> 1F43B675> 1C53BB6B>",
        0x114D9B74L to "4DBB>", 0x4DBBL to "53AB 53AC",
        0x1549A966L to "2AD7B1 4489 4D80_ 5741_",
        0x1654AE6BL to "AE>", 0xAEL to "D7 73C5 83 B9 88 55AA 9C 6DE7 6DF8 23E383 234E7A 55EE 86 63A2* 56AA 56BB E0> 6D80> 41E4>",
        0xE0L to "9A 53B8 53C0 B0 BA 54AA 54BB 54CC 54DD 54B0 54BA 54B2 54B3 55B0>",
        0x55B0L to "55B1 55B2 55B3 55B4 55B5 55B6 55B7 55B8 55B9 55BA 55BB 55BC 55BD 55D0>",
        0x55D0L to "55D1 55D2 55D3 55D4 55D5 55D6 55D7 55D8 55D9 55DA",
        0x41E4L to "41F0 41E7", 0x6D80L to "6240>", 0x6240L to "5031 5032 5033 5034>", 0x5034L to "4254 4255",
        0x1F43B675L to "E7 A7 AB A3* A0>", 0xA0L to "A1* 9B FA FB 75A2 75A1>", 0x75A1L to "A6>", 0xA6L to "EE A5*",
        0x1C53BB6BL to "BB>", 0xBBL to "B3 B7>", 0xB7L to "F7 F1 F0 B2 5378 EA",
    ).mapValues { (_, names) -> names.split(' ').associate { it.trimEnd('>', '*', '_').toLong(16) to it.last() } }
    private const val WEBM_SEGMENT = 0x18538067L
    private const val WEBM_CLUSTER = 0x1F43B675L

    /** What there is to show in a WebM, cleaned as if it went out; null when it cannot be read. */
    internal fun webm(data: ByteArray): WebmClip? = if (data.size > STICKER_MAX) null else try { WebmClip.of(webmClean(data)) } catch (_: StickerException) { null }

    /** A WebM of the same length: whatever is not needed becomes „Void“ full of zeros, so every place named in it stays right. Only the picture stays, a sticker makes no sound. */
    private fun webmClean(data: ByteArray): ByteArray {
        val out = data.copyOf(); val pictures = mutableSetOf<Long>()          // the numbers of the tracks that stay
        var codec = ""; var track = 0L; var block = -1L
        /** → value and how many bytes: with its marker for an element's name, without for a length. */
        fun number(at: Int, end: Int, whole: Boolean): Pair<Long, Int> {
            val first = if (at < end) data[at].toInt() and 255 else 0
            val length = Integer.numberOfLeadingZeros(first) - 23
            if (first == 0 || length > end - at) throw StickerException("WebM kaputt")
            var value = 0L
            for (i in 0 until length) value = (value shl 8) or (data[at + i].toLong() and 255)
            return (if (whole) value else value and ((1L shl 7 * length) - 1)) to length
        }
        fun blank(start: Int, end: Int) {
            val whole = end - start
            out.fill(0, start, end); out[start] = 0xEC.toByte()
            if (whole < 129) out[start + 1] = (0x80 or (whole - 2)).toByte()
            else { out[start + 1] = 1; for (i in 0 until 4) out[start + 8 - i] = ((whole - 9) ushr (8 * i)).toByte() }
        }
        /** → where it ended. Never deeper than the table, nothing in it stands in itself. */
        fun walk(from: Int, end: Int, parent: Long, openEnd: Boolean = false): Int {
            var at = from
            while (at < end) {
                val start = at
                val (name, used) = number(at, end, true); at += used
                val (size, more) = number(at, end, false); at += more
                if (openEnd && parent == WEBM_CLUSTER && WEBM[WEBM_SEGMENT]!![name] == '>') return start          // a cluster of unknown length ends where the next part begins
                val kind = WEBM[parent]!![name]
                if (size == (1L shl 7 * more) - 1) {
                    if (kind != '>' || name != WEBM_SEGMENT && name != WEBM_CLUSTER) throw StickerException("WebM kaputt")
                    at = walk(at, end, name, true)
                    continue
                }
                if (size > end - at) throw StickerException("WebM unvollständig")
                val stop = at + size.toInt()
                when {
                    kind == '>' -> {
                        walk(at, stop, name)
                        if (name == 0xAEL) { if (codec in setOf("V_VP8", "V_VP9", "V_AV1")) pictures += track else blank(start, stop); codec = ""; track = 0 }
                        else if (name == 0xA0L) { if (block !in pictures) blank(start, stop); block = -1 }
                    }
                    kind == '_' -> out.fill(' '.code.toByte(), at, stop)
                    kind == null || size > 8 && kind != '*' -> blank(start, stop)
                    name == 0x86L -> codec = String(data, at, size.toInt(), Charsets.ISO_8859_1).trimEnd('\u0000')
                    name == 0xD7L -> { track = 0; for (i in at until stop) track = (track shl 8) or (data[i].toLong() and 255) }
                    name == 0xA1L -> block = number(at, stop, false).first
                    name == 0xA3L && number(at, stop, false).first !in pictures -> blank(start, stop)
                }
                at = stop
            }
            return at
        }
        walk(0, data.size, 0)
        if (pictures.isEmpty()) throw StickerException("WebM ohne Bild")
        return out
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

    /** What a TGS says, ready to be drawn: cleaned like one that goes out, so nothing somebody sends reaches the drawing as it came. */
    fun tgsText(data: ByteArray): String {
        if (data.size > STICKER_MAX) throw StickerException("Sticker zu groß (höchstens 1 MB)")
        return tgsPlain(data)
    }

    /** (bytes without metadata, mime) – or StickerException for anything that is no sticker. */
    fun clean(data: ByteArray): Pair<ByteArray, String> {
        if (data.size > STICKER_MAX) throw StickerException("Sticker zu groß (höchstens 1 MB)")
        return when (val mime = sniff(data)) {
            "image/webp" -> webpClean(data) to mime
            "image/png" -> pngClean(data) to mime
            "application/x-tgsticker" -> tgsClean(data) to mime
            "video/webm" -> webmClean(data) to mime
            "image/gif" -> try { Gif.withoutMetadata(data) to mime } catch (e: LiChatException) { throw StickerException("GIF kaputt") } catch (e: IndexOutOfBoundsException) { throw StickerException("GIF kaputt") }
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
        if (packed > 0 && total > ARCHIVE_RATIO.toLong() * packed && total > 10L * 1024 * 1024) throw StickerException("Das Archiv wäre ausgepackt verdächtig groß. LiChat hat es nicht übernommen.")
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

    /** Those out of a backup, where there are none yet. A sticker's id is made from what it is, whatever the file says. */
    internal fun comeBack(old: JSONObject, files: () -> Sequence<ByteArray>) {
        if (listOf("pakete", "meine", "verlauf").any { shelf(it).length() > 0 }) return           // mine stay as they are
        val there = files().map { store(it) }.toSet()
        fun kept(shelf: JSONArray?) = JSONArray((0 until (shelf?.length() ?: 0)).mapNotNull { shelf!!.optJSONObject(it) }.filter { it.opt("id") in there })
        for (shelf in listOf("meine", "verlauf")) index().put(shelf, kept(old.optJSONArray(shelf)))
        (old.opt("behalten") as? String)?.let { index().put("behalten", it) }
        val packs = old.optJSONArray("pakete")
        index().put("pakete", JSONArray((0 until (packs?.length() ?: 0)).mapNotNull { packs!!.optJSONObject(it) }.filter { it.opt("id") is String && it.opt("name") is String }
            .map { it.put("sticker", kept(it.optJSONArray("sticker"))) }.filter { it.getJSONArray("sticker").length() > 0 }))
        save()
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

    /** Whether [data] is among „Meine“ already. */
    fun kept(data: ByteArray): Boolean = runCatching { Sticker.id(Sticker.clean(data).first) }.getOrNull()?.let { sid -> shelf("meine").objects().any { it.getString("id") == sid } } == true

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
