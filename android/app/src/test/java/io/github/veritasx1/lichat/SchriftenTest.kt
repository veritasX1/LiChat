package io.github.veritasx1.lichat

import android.graphics.Bitmap
import androidx.compose.ui.geometry.Offset
import io.github.veritasx1.lichat.ui.*
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** Words on a photo or video (4785b820): the same cases as linux/tests/test_schriften.py. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class SchriftenTest {
    private val cases = JSONObject(File(File(System.getProperty("lichat.server")).parentFile, "shared/texte/faelle.json").readText())
    private fun JSONArray.objects() = (0 until length()).map { getJSONObject(it) }
    private fun JSONArray.color() = android.graphics.Color.rgb(getInt(0), getInt(1), getInt(2))
    private val grey = 0xFF5A5A5A.toInt(); private val red = 0xFFFF3B30.toInt()

    private fun pixels(mark: Mark) = flatten(Bitmap.createBitmap(600, 200, Bitmap.Config.ARGB_8888).also { it.eraseColor(grey) }, listOf(mark))
    private fun Bitmap.all() = IntArray(width * height).also { getPixels(it, 0, width, 0, 0, width, height) }

    @Test
    fun the_same_as_on_ubuntu() {
        val app = org.robolectric.RuntimeEnvironment.getApplication()
        assertEquals(cases.getJSONArray("schriften").objects().map { Triple(it.getString("name"), it.getString("datei"), it.getString("sha256")) }, Font.entries.map { f ->
            val bytes = app.assets.open(f.file).use { it.readBytes() }
            Triple(f.title, f.file, java.security.MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) })
        })
        assertEquals(cases.getJSONArray("flaechen").objects().map { it.getString("name") }, Ground.entries.map { it.title })
        assertEquals(Math.round(cases.getJSONObject("deckkraft").getDouble("halb") * 255).toInt(), Ground.Half.alpha)
        for (c in cases.getJSONArray("schrift_auf").objects()) assertEquals(c.toString(), c.getJSONArray("schrift").color(), writtenOn(c.getJSONArray("farbe").color()))
        val edge = cases.getJSONObject("rand"); val plain = Mark.Label("Hallo", Offset.Zero, red, 60f).half(); val full = Mark.Label("Hallo", Offset.Zero, red, 60f, ground = Ground.Full).half()
        assertEquals(edge.getDouble("seite") * 60, (full.width - plain.width).toDouble(), 0.01); assertEquals(edge.getDouble("oben") * 60, (full.height - plain.height).toDouble(), 0.01)
    }

    @Test
    fun each_looks_different_and_none_shows_an_empty_box() {
        assertEquals(6, Font.entries.map { pixels(Mark.Label("Hallo Welt", Offset(300f, 100f), red, 60f, font = it)).all().contentHashCode() }.toSet().size)
        val paint = android.graphics.Paint()
        for (font in Font.entries) for (i in 0 until cases.getJSONArray("fremde_zeichen").length()) {
            paint.typeface = font.face
            val text = cases.getJSONArray("fremde_zeichen").getString(i); var at = 0
            while (at < text.length) { val n = Character.charCount(text.codePointAt(at)); val sign = text.substring(at, at + n); assertTrue("$font: $sign", sign.isBlank() || paint.hasGlyph(sign)); at += n }
        }
    }

    @Test
    fun the_area_behind() {
        fun label(ground: Ground) = Mark.Label("Hallo", Offset(300f, 100f), red, 60f, ground = ground)
        val half = label(Ground.Full).half(); val x = Math.round(300 - half.width + 5)
        assertEquals(grey, pixels(label(Ground.None)).getPixel(x, 100)); assertEquals(red, pixels(label(Ground.Full)).getPixel(x, 100))
        val mixed = pixels(label(Ground.Half)).getPixel(x, 100)
        for (shift in listOf(0, 8, 16)) assertEquals(((red shr shift and 255) + (grey shr shift and 255)) / 2.0, (mixed shr shift and 255).toDouble(), 2.0)
        for (ground in listOf(Ground.Full, Ground.Half)) {
            val picture = pixels(label(ground))
            assertEquals(grey, picture.getPixel(Math.round(300 - half.width - 3), 100)); assertEquals(grey, picture.getPixel(300, Math.round(100 - half.height - 3)))
            assertTrue("weiße Schrift", picture.all().any { it == -1 })
        }
    }

    @Test
    fun a_long_text_stays_readable_and_only_the_marks_go_over_a_film() {
        val d = Drawing(Bitmap.createBitmap(720, 1280, Bitmap.Config.ARGB_8888).also { it.eraseColor(grey) }, film = true, words = 16f)
        d.write(); d.words("Hallo"); assertEquals(d.unit * 16, (d.marks[0] as Mark.Label).size, 0.01f)
        d.write(); d.words("Heute Abend Spiele bei uns, wer kommt noch dazu?")
        assertTrue(2 * d.marks[1].half().width <= 720f)
        val kept = d.copy(); d.remove(); assertEquals(1 to 2, d.marks.size to kept.marks.size); kept.undo(); assertEquals(1, kept.marks.size)
        val over = d.overlay(); assertEquals(720 to 1280, over.width to over.height); assertEquals(0, over.getPixel(5, 5)); assertTrue(over.all().any { it == red })
    }

    @Test
    fun a_long_new_text_as_small_as_on_ubuntu() {
        for (c in cases.getJSONArray("neuer_text").objects()) assertEquals("$c", c.getDouble("faktor"), fitting(c.getInt("foto").toFloat(), c.getInt("text").toFloat()).toDouble(), 0.00006)
    }

    /** What media3's shader makes of it (insert_overlay_fragment_shader_methods.glsl): colour × opacity + film × (1 − opacity). It has to come out as in the app. */
    @Test
    fun half_transparent_on_a_film_as_in_the_app() {
        val film = Bitmap.createBitmap(720, 1280, Bitmap.Config.ARGB_8888).also { it.eraseColor(android.graphics.Color.rgb(200, 180, 60)) }
        val d = Drawing(film, film = true, words = 16f).apply { take(Font.entries[1]); take(Ground.Half); write(); words("Hallo") }
        val marks = d.overlay(); val shown = flatten(film, d.marks); val raw = ClipMaker.straight(marks)
        assertFalse(raw.isPremultiplied)
        val bytes = java.nio.ByteBuffer.allocate(raw.byteCount).also { raw.copyPixelsToBuffer(it) }.array(); var half = 0
        for (i in 0 until 720 * 1280) {
            val a = (bytes[i * 4 + 3].toInt() and 255) / 255f; if (a > 0.2f && a < 0.8f) half++
            val want = shown.getPixel(i % 720, i / 720); val under = intArrayOf(200, 180, 60)
            for (c in 0..2) {
                val got = (bytes[i * 4 + c].toInt() and 255) * a + under[c] * (1 - a); val should = want shr (16 - 8 * c) and 255
                assertTrue("${i % 720},${i / 720}: $got statt $should bei Deckkraft $a", kotlin.math.abs(got - should) <= 3)
            }
        }
        assertTrue("$half", half > 5000)
    }

    /** The same lines on Ubuntu (048a8652). */
    @Test
    fun theAreaToWriteOn() {
        val c = cases.getJSONObject("schreibflaeche")
        assertEquals(listOf(c.getInt("breite"), c.getInt("hoehe")), listOf(io.github.veritasx1.lichat.ui.PAPER_W, io.github.veritasx1.lichat.ui.PAPER_H))
        assertEquals(listOf("umbruch", "ausgang", "hoechstens", "stufe").map { c.getDouble(it).toFloat() },
            listOf(io.github.veritasx1.lichat.ui.WIDE, io.github.veritasx1.lichat.ui.PAPER_WORDS, io.github.veritasx1.lichat.ui.HIGH, io.github.veritasx1.lichat.ui.SMALLER))
        assertEquals(c.getJSONArray("ausrichtungen").let { a -> List(a.length()) { a.getString(it) } }, io.github.veritasx1.lichat.ui.Align.entries.map { it.title })
    }
}
