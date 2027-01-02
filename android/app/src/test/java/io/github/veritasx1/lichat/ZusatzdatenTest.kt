package io.github.veritasx1.lichat

import android.graphics.BitmapFactory
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.*
import androidx.compose.ui.graphics.asAndroidBitmap
import io.github.veritasx1.lichat.ui.StickerView
import io.github.veritasx1.lichat.ui.TgsShelf
import kotlinx.coroutines.async
import io.github.veritasx1.lichat.ui.tgsDrawing
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** Only the picture goes out, nothing that stood beside it in the file (b48db666): every way a picture can take, with the cases of both apps. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class ZusatzdatenTest {
    @get:org.junit.Rule val compose = androidx.compose.ui.test.junit4.createComposeRule()
    private val cases = JSONObject(File(File(System.getProperty("lichat.server")).parentFile, "shared/bilder/faelle.json").readText())
    private val word = cases.getString("wort")
    private fun bytes(text: String) = java.util.Base64.getDecoder().decode(text)
    private fun packed(text: String) = java.io.ByteArrayOutputStream().also { o -> java.util.zip.GZIPOutputStream(o).use { it.write(text.toByteArray()) } }.toByteArray()
    private fun unpacked(data: ByteArray) = String(java.util.zip.GZIPInputStream(data.inputStream()).use { it.readBytes() })
    /** The same content, in whatever order and however its numbers are written. */
    private fun plain(o: Any?): Any? = when (o) {
        is JSONObject -> o.keys().asSequence().associateWith { plain(o.get(it)) }
        is org.json.JSONArray -> (0 until o.length()).map { plain(o.get(it)) }
        is Number -> o.toDouble()
        else -> o
    }

    /** What the phone draws of a TGS stays the same to the dot; only a text or a picture in it goes, which TGS does not have. */
    @Test
    fun tgsLooksTheSame() {
        val before = cases.getJSONObject("tgs").getJSONObject("vorher"); val layers = before.getJSONArray("layers"); layers.remove(2); layers.remove(1)
        layers.getJSONObject(1).remove("parent")
        // a pattern too fine to be seen becomes a plain line, on purpose
        for (layer in listOf(before.getJSONArray("assets").getJSONObject(0).getJSONArray("layers").getJSONObject(0), layers.getJSONObject(1))) layer.getJSONArray("shapes").getJSONObject(0).getJSONArray("it").remove(2)
        val after = unpacked(Sticker.clean(packed(before.toString())).first)
        fun drawn(text: String): List<Int> {
            val made = com.airbnb.lottie.LottieCompositionFactory.fromJsonStringSync(text, null); made.exception?.let { throw it }
            val picture = com.airbnb.lottie.LottieDrawable().apply { composition = made.value; setBounds(0, 0, 128, 128) }
            return listOf(0f, 0.3f, 0.7f).map { at -> val map = android.graphics.Bitmap.createBitmap(128, 128, android.graphics.Bitmap.Config.ARGB_8888); picture.progress = at; picture.draw(android.graphics.Canvas(map))
                val dots = StickerPictures.pixels(map); assertTrue("leer", dots.any { it != 0 }); dots.contentHashCode() }
        }
        assertEquals(drawn(before.toString()), drawn(after)); assertEquals("es bewegt sich", 3, drawn(after).toSet().size)
    }

    /** What somebody made to fail shows its stand-in: nothing of it reaches the drawing of the conversation. */
    @Test
    fun nothingSentEndsTheApp() {
        val broken = cases.getJSONObject("kaputt"); val odd = cases.getJSONObject("seltsam"); assertTrue(odd.length() > 3)
        for (name in broken.keys()) if (name.startsWith("tgs")) assertNull(name, tgsDrawing(bytes(broken.getString(name))))
        for (name in odd.keys()) tgsDrawing(bytes(odd.getString(name)))
        val good = packed(cases.getJSONObject("tgs").getJSONObject("vorher").toString()); assertNotNull(tgsDrawing(good))
        val pages = broken.keys().asSequence().filter { it.startsWith("tgs") }.map { bytes(broken.getString(it)) } + odd.keys().asSequence().map { bytes(odd.getString(it)) } + good
        var now by androidx.compose.runtime.mutableStateOf(good)
        compose.setContent { StickerView(now, "application/x-tgsticker", now.contentHashCode().toString(), androidx.compose.ui.Modifier.size(160.dp)) }
        for (page in pages) { compose.runOnIdle { now = page }; Thread.sleep(60); compose.waitForIdle() }
    }

    /** Many at once are read one after the other, the second time not at all; at rest a picture stands for the whole movement. */
    @Test
    fun oneAfterTheOther() = kotlinx.coroutines.runBlocking(kotlinx.coroutines.Dispatchers.Default) {
        val good = packed(cases.getJSONObject("tgs").getJSONObject("vorher").toString())
        val all = List(12) { async { TgsShelf.drawing(good) } }.map { it.await() }; assertNotNull(all[0]); all.forEach { assertSame(all[0], it) }
        val first = TgsShelf.first(good)!!; assertEquals(256, maxOf(first.width, first.height)); assertSame(first, TgsShelf.first(good))
        val pixels = IntArray(first.width * first.height).also { first.asAndroidBitmap().getPixels(it, 0, first.width, 0, 0, first.width, first.height) }; assertTrue("nicht leer", pixels.any { it != 0 })
        val broken = bytes(cases.getJSONObject("kaputt").getString("tgs_viele_bewegungen")); assertNull(TgsShelf.first(broken)); assertNull(TgsShelf.drawing(broken))
    }

    /** Where the pictures stand in a WebM, and how much shows through beside them. */
    @Test
    fun whatIsInAWebm() {
        val sample = javaClass.getResourceAsStream("/durchsichtig.webm")!!.readBytes(); val clip = Sticker.webm(sample)!!
        assertEquals("video/x-vnd.on2.vp9", clip.codec); assertEquals(listOf(256, 256, 30), listOf(clip.wide, clip.high, clip.frames.size)); assertTrue(clip.seeThrough); assertTrue(clip.frames.all { it.alphaSize > 0 })
        assertEquals(listOf(0L, 67L, 133L), clip.frames.take(3).map { it.at }); assertEquals(2000L, clip.lasts / 100 * 100 + if (clip.lasts % 100 > 50) 100 else 0)
        // every picture of VP9 begins with the same two bits
        assertTrue(clip.frames.all { f -> listOf(f.from, f.alphaFrom).all { (clip.data[it].toInt() and 0xC0) == 0x80 } })
        val stickers = cases.getJSONObject("sticker")
        for (name in stickers.keys()) if (name.startsWith("webm")) { val c = Sticker.webm(bytes(stickers.getJSONObject(name).getString("vorher"))); assertNotNull(name, c); assertFalse(name, c!!.seeThrough) }
        val broken = cases.getJSONObject("kaputt"); for (name in broken.keys()) if (!name.startsWith("tgs")) assertNull(name, Sticker.webm(bytes(broken.getString(name))))
        // nested far deeper than any film: null from the second reader too, which does not rely on the cleaning before it
        var deep = ByteArray(0); repeat(20_000) { deep = byteArrayOf(0xE0.toByte(), 0x10, (deep.size ushr 16).toByte(), (deep.size ushr 8).toByte(), deep.size.toByte()) + deep }
        assertNull(io.github.veritasx1.lichat.core.WebmClip.of(deep))
        for (cut in 1 until sample.size step 97) Sticker.webm(sample.copyOf(cut))          // whatever comes: an answer, no crash
        val noise = java.util.Random(7); repeat(400) { Sticker.webm(sample.copyOf().also { d -> repeat(3) { d[noise.nextInt(d.size)] = noise.nextInt(256).toByte() } }) }
        fun near(want: Int, got: Int) = (0..24 step 8).all { Math.abs((want ushr it and 255) - (got ushr it and 255)) <= 2 }
        assertTrue(near(0xFFFFFFFF.toInt(), colour(235, 128, 128, 255, false, false))); assertTrue(near(0x80000000.toInt(), colour(16, 128, 128, 128, false, false)))
        assertTrue(near(0xFFFF0000.toInt(), colour(81, 90, 240, 255, false, false))); assertTrue(near(0xFFFF0000.toInt(), colour(63, 102, 240, 255, true, false))); assertTrue(near(0xFF00FF00.toInt(), colour(145, 54, 34, 255, false, false)))
        assertEquals(0, colour(90, 1, 2, 0, false, false))
        // … and a whole line at once gives the same, as Android keeps it: share worked in, red first
        for (bt709 in listOf(false, true)) for (full in listOf(false, true)) for (apart in 1..2) for (see in listOf(true, false)) for (step in 1..2) {
            val n = 64; fun some(size: Int) = ByteArray(size).also(noise::nextBytes)
            val y = some(n); val u = some(n / 2 * apart); val v = some(n / 2 * apart); val a = some(n + 7).also { it[8] = 0; it[9] = -1 }; val wide = n / step; val out = IntArray(n + 7)
            WebmPlayer.points(y, 1, u, apart, v, apart, a.takeIf { see }, 7, out, wide, 0, n - 1, step, bt709, full)
            for (x in 0 until wide) { val at = x * step; val alpha = if (see) a[7 + x].toInt() and 255 else 255
                val plain = colour(y[at].toInt() and 255, u[at / 2 * apart].toInt() and 255, v[at / 2 * apart].toInt() and 255, alpha, bt709, full); val got = out[7 + x]
                assertEquals(alpha, got ushr 24); for ((want, have) in listOf(16 to 0, 8 to 8, 0 to 16)) assertTrue(Math.abs(Math.round((plain ushr want and 255) * alpha / 255f) - (got ushr have and 255)) <= 1) }
        }
    }

    /** One point of a film, the plain way – what [WebmPlayer.points] is measured against. */
    private fun colour(y: Int, u: Int, v: Int, a: Int, bt709: Boolean, full: Boolean): Int {
        if (a == 0) return 0
        val l = if (full) y * 1024 else (y - 16) * 1192; val cb = u - 128; val cr = v - 128
        var r: Int; var g: Int; var b: Int
        if (bt709) { r = 1836 * cr; g = -218 * cb - 546 * cr; b = 2163 * cb } else { r = 1634 * cr; g = -401 * cb - 832 * cr; b = 2066 * cb }
        if (full) { r = r * 224 / 255; g = g * 224 / 255; b = b * 224 / 255 }
        fun fit(c: Int) = ((l + c + 512) shr 10).coerceIn(0, 255)
        return (a shl 24) or (fit(r) shl 16) or (fit(g) shl 8) or fit(b)
    }

    /** A clip kept unpacked gives every picture back point by point, also when it begins again; too much is refused. */
    @Test
    fun anUnpackedClipIsTheSame() {
        val chance = java.util.Random(3); val n = 40 * 30; var now = IntArray(n)
        val all = List(12) { i -> now = now.copyOf(); when (i) { 0, 5 -> Unit; 7 -> now.fill(-1); 8 -> for (x in now.indices) now[x] = chance.nextInt()
            else -> repeat(9) { val from = chance.nextInt(n); for (x in from until minOf(n, from + chance.nextInt(60))) now[x] = chance.nextInt(3) }.also { now[0] = i; now[n - 1] = i } }; now }
        val recorder = io.github.veritasx1.lichat.core.WebmFilm.Recorder(40, 30, 480, 1_000_000)
        val live = IntArray(n); for ((i, p) in all.withIndex()) { p.copyInto(live); assertTrue(recorder.add(i * 40L, live)) }
        val film = recorder.film()!!; val got = IntArray(n); assertEquals(12, film.size); assertTrue(film.weight < 12 * n * 4 / 2)
        repeat(2) { for (i in all.indices) { film.draw(i, got); assertTrue("Bild $i", all[i].contentEquals(got)); assertEquals(i * 40L, film.at(i)) } }
        // the hardest there is for it: short stretches of every length, thousands of pictures
        val hard = io.github.veritasx1.lichat.core.WebmFilm.Recorder(40, 30, 480, 100_000_000); val kept = List(1500) { val a = IntArray(n); var x = 0; val most = 1 + chance.nextInt(9); val colours = 1 + chance.nextInt(4)
            while (x < n) { val c = chance.nextInt(colours); repeat(1 + chance.nextInt(most)) { if (x < n) a[x++] = c } }; assertTrue(hard.add(it.toLong(), a)); a }
        hard.film()!!.let { for (i in kept.indices) { it.draw(i, got); assertTrue("Bild $i", kept[i].contentEquals(got)) } }
        val small = io.github.veritasx1.lichat.core.WebmFilm.Recorder(40, 30, 480, 1000); assertFalse(small.add(0, all[8])); assertNull(small.film())
    }

    /** A few bytes can be a picture of any size: never unpacked as it is, on no way a picture is shown. */
    @Test
    fun largePicturesStaySmall() {
        fun plain(wide: Int, high: Int): ByteArray {          // a grey PNG, written line by line
            val out = java.io.ByteArrayOutputStream(); out.write(byteArrayOf(-119, 80, 78, 71, 13, 10, 26, 10))
            fun part(name: String, data: ByteArray) { val all = name.toByteArray() + data; val sum = java.util.zip.CRC32().apply { update(all) }.value.toInt()
                java.io.DataOutputStream(out).run { writeInt(data.size); write(all); writeInt(sum); flush() } }
            part("IHDR", java.nio.ByteBuffer.allocate(13).putInt(wide).putInt(high).put(byteArrayOf(8, 0, 0, 0, 0)).array())
            part("IDAT", java.io.ByteArrayOutputStream().also { o -> java.util.zip.DeflaterOutputStream(o).use { z -> val row = ByteArray(wide + 1); repeat(high) { z.write(row) } } }.toByteArray()); part("IEND", ByteArray(0))
            return out.toByteArray()
        }
        val large = plain(9000, 9000); assertTrue(large.size < 200_000)
        Pictures.small(large, 512)!!.let { assertTrue("${it.width}", it.width <= 1024) }; assertNull(Pictures.moving(large, 512))
        Pictures.moving(plain(3000, 1500), 512)!!.let { assertEquals(512, it.intrinsicWidth); assertEquals(256, it.intrinsicHeight) }
        assertNull(Pictures.small(ByteArray(9), 512)); assertNull(Pictures.moving(ByteArray(9), 512)); assertNull(tgsDrawing(ByteArray(9)))
    }

    private fun says(data: ByteArray) = String(data, Charsets.ISO_8859_1).contains(word)

    @Test
    fun photosOnEveryWay() {
        val pictures = cases.getJSONObject("bilder"); assertEquals(setOf("jpeg", "png", "gif"), pictures.keys().asSequence().toSet())
        for (name in pictures.keys()) {
            val source = bytes(pictures.getString(name)); assertTrue(name, says(source))
            val ways = mapOf("foto" to Pictures.photo(source).first, "vorschau" to Pictures.photo(source).second, "hohe Qualität" to Pictures.photo(source, hoch = true).first, "als Datei" to Pictures.withoutMetadata(source),
                "markiert" to Pictures.encode(Pictures.forMarkup(source)), "Profilbild" to Pictures.prepare(source), "Sticker" to StickerPictures.asSticker(source).first) + if (name == "gif") mapOf("GIF" to Gif.withoutMetadata(source)) else emptyMap()
            for ((way, out) in ways) { assertFalse("$name, $way", says(out)); assertNotNull("$name, $way", BitmapFactory.decodeByteArray(out, 0, out.size)) }
        }
    }

    @Test
    fun stickersByteForByteAsOnUbuntu() {
        val stickers = cases.getJSONObject("sticker"); assertTrue(stickers.length() > 3)
        for (name in stickers.keys()) {
            val case = stickers.getJSONObject(name); val before = bytes(case.getString("vorher")); val after = bytes(case.getString("nachher"))
            assertTrue(name, says(before)); assertArrayEquals(name, after, Sticker.clean(before).first); assertFalse(name, says(after))
            assertArrayEquals("$name noch einmal", after, Sticker.clean(after).first)
            assertThrows(name, LiChatException::class.java) { Sticker.clean(before.copyOf(before.size / 3)) }
        }
        val tgs = cases.getJSONObject("tgs"); val before = tgs.getJSONObject("vorher").toString(); val after = unpacked(Sticker.clean(packed(before)).first)
        assertEquals(plain(tgs.getJSONObject("nachher")), plain(JSONObject(after))); assertTrue(word in before); assertFalse(word in after)
        val broken = cases.getJSONObject("kaputt"); assertTrue(broken.length() > 3)
        for (name in broken.keys()) assertThrows(name, LiChatException::class.java) { Sticker.clean(bytes(broken.getString(name))) }
    }
}
