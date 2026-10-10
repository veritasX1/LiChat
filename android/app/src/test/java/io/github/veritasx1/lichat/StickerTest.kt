package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.STICKER_KEEP
import io.github.veritasx1.lichat.core.STICKER_KEEP_DEFAULT
import io.github.veritasx1.lichat.core.SIGNAL_CDN
import io.github.veritasx1.lichat.core.Sticker
import io.github.veritasx1.lichat.core.StickerException
import io.github.veritasx1.lichat.core.StickerStore
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.file.Files
import java.security.MessageDigest
import java.util.zip.GZIPInputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/** Card 32c97057: the same cases as Ubuntu's test_sticker.py – docs/sticker-faelle.json – plus imports and shelves. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class StickerTest {
    private val cases = JSONObject(listOf(File("../../docs/sticker-faelle.json"), File("../docs/sticker-faelle.json")).first { it.exists() }.readText())
    private fun hex(text: String) = ByteArray(text.length / 2) { text.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
    private fun sha(data: ByteArray) = MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }
    private fun webp(n: Int) = hex(cases.getJSONArray("saeubern").getJSONObject(n).getString("ein"))

    @Test
    fun sameAsUbuntu() {
        val list = cases.getJSONArray("saeubern")
        for (i in 0 until list.length()) {
            val case = list.getJSONObject(i)
            val data = hex(case.getString("ein"))
            val (clean, mime) = Sticker.clean(data)
            assertEquals(case.getString("name"), case.getString("mime"), mime)
            assertEquals(case.getString("name"), case.getString("aus_sha256"), sha(clean))
            assertEquals(case.getString("name"), case.getBoolean("animiert"), Sticker.animated(data))
            for (secret in listOf("Testkamera", "Testort", "Testperson")) assertFalse(String(clean, Charsets.ISO_8859_1).contains(secret))
        }
        val (tgs, tgsMime) = Sticker.clean(hex(cases.getJSONObject("tgs").getString("ein")))
        assertEquals("application/x-tgsticker", tgsMime)
        val lottie = JSONObject(String(GZIPInputStream(tgs.inputStream()).readBytes()))
        assertFalse(lottie.has("meta"))
        assertTrue(lottie.has("layers") && lottie.has("fr") && lottie.has("w"))
        val none = cases.getJSONArray("kein_sticker")
        for (i in 0 until none.length()) assertTrue(runCatching { Sticker.clean(hex(none.getString(i))) }.exceptionOrNull() is StickerException)
    }

    @Test
    fun signal() {
        val s = cases.getJSONObject("signal")
        assertEquals(s.getString("klartext"), sha256Hex(Sticker.signalDecrypt(hex(s.getString("blob")), s.getString("pack_key")), raw = true))
        val broken = hex(s.getString("blob")).also { it[20] = (it[20].toInt() xor 1).toByte() }
        assertTrue(runCatching { Sticker.signalDecrypt(broken, s.getString("pack_key")) }.exceptionOrNull() is StickerException)
        val (name, author, stickers) = Sticker.parseSignalManifest(hex(s.getString("manifest")))
        assertEquals(s.getString("manifest_name"), name)
        assertEquals(s.getString("manifest_autor"), author)
        val expected = s.getJSONArray("manifest_sticker")
        assertEquals((0 until expected.length()).map { expected.getJSONArray(it).let { p -> p.getInt(0) to p.getString(1) } }, stickers)
        val links = cases.getJSONArray("signal_links")
        for (i in 0 until links.length()) {
            val link = links.getJSONObject(i)
            val want = link.optJSONArray("aus")?.let { it.getString(0) to it.getString(1) }
            assertEquals(link.getString("ein"), want, Sticker.signalLink(link.getString("ein")))
        }
    }

    private fun sha256Hex(data: ByteArray, raw: Boolean) = if (raw) data.joinToString("") { "%02x".format(it) } else sha(data)

    @Test
    fun background() {
        val c = cases.getJSONObject("freistellen")
        val input = c.getJSONArray("ein").let { a -> IntArray(a.length()) { a.getLong(it).toInt() } }
        val want = c.getJSONArray("aus").let { a -> IntArray(a.length()) { a.getLong(it).toInt() } }
        assertEquals(want.toList(), Sticker.removeBackground(input, c.getInt("breite"), c.getInt("hoehe"), c.getInt("toleranz")).toList())
    }

    @Test
    fun checkerboard() {
        val c = cases.getJSONObject("karo")
        val w = c.getInt("breite"); val h = c.getInt("hoehe")
        val pixels = c.getJSONArray("ein").let { a -> IntArray(a.length()) { a.getLong(it).toInt() } }
        val learned = Sticker.learnChecker(pixels, w, h)!!
        assertEquals(c.getInt("zelle"), learned.cell)
        assertEquals(c.getInt("versatz"), learned.offset)
        assertEquals((0..2).map { c.getJSONArray("hell").getInt(it) }, learned.light.toList())
        assertEquals((0..2).map { c.getJSONArray("dunkel").getInt(it) }, learned.dark.toList())
        assertEquals(c.getBoolean("erste_hell"), learned.firstLight)
        assertEquals(c.getString("weg"), Sticker.checkerMask(pixels, w, h, learned).joinToString("") { if (it) "1" else "0" })
        assertEquals(c.getString("behalten"), Sticker.checkerKeep(pixels, w, h)!!.joinToString("") { if (it) "1" else "0" })
        assertTrue(Sticker.hasCheckerboard(pixels, w, h))
        val other = cases.getJSONObject("kein_karo")
        val noise = other.getJSONArray("ein").let { a -> IntArray(a.length()) { a.getLong(it).toInt() } }
        assertFalse(Sticker.hasCheckerboard(noise, other.getInt("breite"), other.getInt("hoehe")))
    }

    @Test
    fun archives() {
        val list = cases.getJSONArray("archive")
        for (i in 0 until list.length()) {
            val case = list.getJSONObject(i)
            val data = hex(case.getString("ein"))
            assertEquals(case.getString("name"), case.getString("art"), Sticker.archiveKind(data))
            val want = case.getJSONArray("pakete").let { a -> (0 until a.length()).map { a.getJSONArray(it).let { p -> p.getString(0) to p.getInt(1) } } }
            assertEquals(case.getString("name"), want, Sticker.parseArchive(data, case.getString("archivname")).map { it.name to it.stickers.size })
        }
        val kinds = cases.getJSONObject("archiv_art")
        assertEquals("rar", Sticker.archiveKind(hex(kinds.getString("rar4"))))
        assertEquals("rar", Sticker.archiveKind(hex(kinds.getString("rar5"))))
        assertEquals("7z", Sticker.archiveKind(hex(kinds.getString("7z"))))
        assertNull(Sticker.archiveKind(hex(kinds.getString("tgs_ist_kein_archiv"))))
        assertTrue(runCatching { Sticker.readArchive(hex(kinds.getString("rar5"))) }.exceptionOrNull()?.message?.contains("noch nicht") == true)
        val names = cases.getJSONArray("sichere_namen")
        for (i in 0 until names.length()) assertEquals(names.getJSONArray(i).getString(1), Sticker.safeName(names.getJSONArray(i).getString(0)))
        // a bomb: 12 MB of zeros packed to a few KB
        val out = ByteArrayOutputStream()
        ZipOutputStream(out).use { z -> z.putNextEntry(ZipEntry("leer.webp")); z.write(ByteArray(12 * 1024 * 1024)); z.closeEntry() }
        assertTrue(runCatching { Sticker.readArchive(out.toByteArray()) }.exceptionOrNull() is StickerException)
    }

    @Test
    fun keepTimes() {
        val k = cases.getJSONObject("behalten")
        for (name in listOf("tag", "woche", "monat")) assertEquals(k.getLong(name), STICKER_KEEP[name])
        assertTrue(k.isNull("immer") && STICKER_KEEP["immer"] == null)
        assertEquals(k.getString("standard"), STICKER_KEEP_DEFAULT)
    }

    private fun zip(files: Map<String, ByteArray>): ByteArray {
        val out = ByteArrayOutputStream()
        ZipOutputStream(out).use { z -> files.forEach { (n, d) -> z.putNextEntry(ZipEntry(n)); z.write(d); z.closeEntry() } }
        return out.toByteArray()
    }

    @Test
    fun imports() {
        val wa = Sticker.parseWastickers(zip(mapOf("title.txt" to "Testpaket".toByteArray(), "author.txt" to "Testperson".toByteArray(),
            "tray.png" to webp(0), "1.webp" to webp(0), "2.webp" to webp(1), "notiz.pdf" to "%PDF".toByteArray())))
        assertEquals(listOf("Testpaket", "Testperson", "2"), listOf(wa.name, wa.author, wa.stickers.size.toString()))
        val contents = """{"sticker_packs":[{"name":"Sample","publisher":"Test","stickers":[{"image_file":"a.webp","emojis":["😀","🎉"]}]}]}"""
        val sample = Sticker.parseWastickers(zip(mapOf("contents.json" to contents.toByteArray(), "a.webp" to webp(0))))
        assertEquals("Sample" to "😀🎉", sample.name to sample.stickers[0].emoji)
        val tg = Sticker.parseFiles(listOf("a.webp" to webp(0), "b.tgs" to hex(cases.getJSONObject("tgs").getString("ein")),
            "c.zip" to zip(mapOf("d.webp" to webp(1)))), "Telegram", "telegram")
        assertEquals(3, tg.stickers.size)
        assertTrue(runCatching { Sticker.parseFiles(listOf("x.txt" to "nichts".toByteArray())) }.exceptionOrNull() is StickerException)
        // our own Signal test pack, served by a fake CDN – never Signal itself
        val key = "42".repeat(32); val id = "ab".repeat(16)
        val manifest = hex(cases.getJSONObject("signal").getString("manifest"))
        val served = mapOf("$SIGNAL_CDN/$id/manifest.proto" to Sticker.signalEncrypt(manifest, key),
            "$SIGNAL_CDN/$id/full/0" to Sticker.signalEncrypt(webp(0), key), "$SIGNAL_CDN/$id/full/1" to Sticker.signalEncrypt(webp(1), key))
        val asked = mutableListOf<String>()
        val pack = Sticker.fetchSignalPack(id, key) { url -> asked.add(url); served.getValue(url) }
        assertEquals(listOf("😀", "🎉"), pack.stickers.map { it.emoji })
        assertEquals(id to key, pack.signal)
        assertTrue(asked.all { it.startsWith("https://cdn.signal.org/") })
    }

    @Test
    fun shelves() {
        val folder = Files.createTempDirectory("sticker").toFile()
        var clock = 1_000_000.0
        val store = StickerStore(File(folder, "sticker"), ByteArray(32) { 7 }) { clock }
        val pid = store.addPack(Sticker.parseFiles(listOf("a.webp" to webp(0)), "Paket"))
        val kept = store.keep(webp(1))
        val old = store.addOwn(hex(cases.getJSONArray("saeubern").getJSONObject(2).getString("ein")))
        clock += 8 * 86400
        assertEquals(1, store.tidy())                           // unused for 8 days, „woche“
        assertNull(store.find(old).first)
        val own = store.addOwn(webp(0))
        store.pin(own)
        clock += 400 * 86400
        assertEquals(0, store.tidy())                           // pinned stays
        assertEquals(kept, store.index().getJSONArray("meine").getJSONObject(0).getString("id"))
        assertEquals(pid, store.index().getJSONArray("pakete").getJSONObject(0).getString("id"))
        // sealed: nothing of the picture readable, and back after a restart
        File(folder, "sticker").listFiles()!!.forEach { assertFalse(String(it.readBytes(), Charsets.ISO_8859_1).contains("VP8L")) }
        val again = StickerStore(File(folder, "sticker"), ByteArray(32) { 7 }) { clock }
        assertEquals(Sticker.clean(webp(1)).first.toList(), again.data(kept).toList())
        again.removePack(pid)
        again.remove(kept)
        again.remove(own)
        assertEquals(listOf("index.bin"), File(folder, "sticker").listFiles()!!.map { it.name })
        // Michelle: same files under another name stay two packs; „Zuletzt“ has pack stickers; names for screen readers
        val files = listOf("pepe_happy-02.webp" to webp(0), "b.webp" to webp(1))
        val first = again.addPack(Sticker.parseFiles(files, "Olafs Sticker"))
        val second = again.addPack(Sticker.parseFiles(files, "Kopie"))
        assertTrue(first != second)
        assertEquals(2, again.index().getJSONArray("pakete").length())
        val entry = again.index().getJSONArray("pakete").getJSONObject(0).getJSONArray("sticker").getJSONObject(0)
        assertEquals("pepe happy 02", entry.getString("name"))
        val mineOwn = again.addOwn(webp(2))
        again.used(entry.getString("id"))
        assertEquals(listOf(entry.getString("id"), mineOwn), again.recent().map { it.getString("id") })
        folder.deleteRecursively()
    }
}
