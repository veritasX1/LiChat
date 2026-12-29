package io.github.veritasx1.lichat

import android.graphics.Bitmap
import androidx.compose.ui.geometry.Offset
import io.github.veritasx1.lichat.ui.Drawing
import io.github.veritasx1.lichat.ui.Frame
import io.github.veritasx1.lichat.ui.Handle
import io.github.veritasx1.lichat.ui.Mark
import io.github.veritasx1.lichat.ui.Tool
import io.github.veritasx1.lichat.ui.handles
import io.github.veritasx1.lichat.ui.half
import io.github.veritasx1.lichat.ui.moved
import io.github.veritasx1.lichat.ui.placed
import io.github.veritasx1.lichat.ui.pulled
import io.github.veritasx1.lichat.ui.reshaped
import io.github.veritasx1.lichat.ui.withThePhoto
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** dfac119b: what lies on a photo and how it is changed again – the same cases as linux/tests/test_bilder.py. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class MarkierenTest {
    private val repo = File(System.getProperty("lichat.server")).parentFile
    private val cases = JSONObject(File(repo, "shared/markieren/faelle.json").readText())
    private val names = mapOf("rechteck" to Tool.Rect, "kreis" to Tool.Oval, "pfeil" to Tool.Arrow, "linie" to Tool.Line, "sprechblase" to Tool.Bubble)
    private val small = cases.getDouble("klein").toFloat(); private val large = cases.getDouble("gross").toFloat()

    private fun JSONArray.point() = Offset(getDouble(0).toFloat(), getDouble(1).toFloat())
    private fun JSONArray.objects() = (0 until length()).map { getJSONObject(it) }

    private fun mark(o: JSONObject): Mark {
        val angle = o.getDouble("winkel").toFloat()
        return when (o.getString("typ")) {
            "strich" -> Mark.Stroke(o.getJSONArray("punkte").let { p -> (0 until p.length()).map { p.getJSONArray(it).point() } }, -1, o.getDouble("breite").toFloat(), false, angle = angle)
            "form" -> Mark.Shape(names.getValue(o.getString("art")), o.getJSONArray("a").point(), o.getJSONArray("b").point(), -1, o.getDouble("breite").toFloat(), angle)
            "lupe" -> Mark.Lens(o.getJSONArray("mitte").point(), o.getDouble("groesse").toFloat(), angle)
            else -> Mark.Signature(listOf(listOf(Offset.Zero)), 2f, o.getJSONArray("mitte").point(), -1, o.getDouble("groesse").toFloat() / 2, angle)          // half as high as wide
        }
    }

    private fun numbers(m: Mark): List<Float> = when (m) {
        is Mark.Stroke -> m.points.flatMap { listOf(it.x, it.y) } + m.width; is Mark.Shape -> listOf(m.a.x, m.a.y, m.b.x, m.b.y, m.width)
        is Mark.Signature -> listOf(m.at.x, m.at.y, m.size); is Mark.Lens -> listOf(m.at.x, m.at.y, m.size); else -> error("nicht in den Fällen")
    }

    private fun same(what: String, wanted: Mark, got: Mark) {
        numbers(wanted).zip(numbers(got)).forEach { (w, g) -> assertEquals("$what: $wanted / $got", w, g, 0.02f) }
        assertEquals("$what: Winkel", 0.0, Math.IEEEremainder((wanted.angle - got.angle).toDouble(), 2 * Math.PI), 0.002)
    }

    private val marks = cases.getJSONArray("elemente").objects().map { mark(it) }

    @Test
    fun sharedCases() {
        val d = Drawing(Bitmap.createBitmap(1200, 800, Bitmap.Config.ARGB_8888)); marks.forEach { d.add(it) }
        assertEquals(cases.getDouble("einheit").toFloat(), d.unit, 0f)
        for (c in cases.getJSONArray("treffer").objects()) {
            val p = c.getJSONArray("bei").point(); fun wanted(key: String) = if (c.isNull(key)) null else c.getInt(key)
            assertEquals("$p", wanted("treffer"), d.find(p)); assertEquals("$p schnell", wanted("schnell"), d.findQuick(p)); assertEquals("$p gesetzt", wanted("gesetzt"), d.find(p) { it.placed })
        }
        val handles = mapOf("ecke" to Handle.Corner, "rechts" to Handle.Right, "unten" to Handle.Bottom, "a" to Handle.A, "b" to Handle.B)
        cases.getJSONArray("griffstellen").objects().forEachIndexed { i, o ->
            val got = marks[i].handles()
            assertEquals(o.keys().asSequence().map { handles.getValue(it) }.toSet(), got.keys)
            for (key in o.keys()) assertTrue("Griff $i $key", (o.getJSONArray(key).point() - got.getValue(handles.getValue(key))).getDistance() < 0.02f)
        }
        for (c in cases.getJSONArray("griffe").objects()) same("$c", mark(c.getJSONObject("danach")),
            marks[c.getInt("element")].pulled(handles.getValue(c.getString("griff")), c.getJSONArray("von").point(), c.getJSONArray("nach").point(), small, large))
        for (c in cases.getJSONArray("schritt").objects()) same("$c", mark(c.getJSONObject("danach")), marks[c.getInt("element")].reshaped(c.getDouble("faktor").toFloat(), 0f, small, large))
        cases.getJSONArray("foto_drehen").objects().forEachIndexed { i, o -> same("Foto drehen $i", mark(o), marks[i].withThePhoto(800f)) }
        for (c in cases.getJSONArray("einruecken").objects()) assertEquals("$c", c.getJSONArray("danach").point(),
            io.github.veritasx1.lichat.ui.inside(c.getJSONArray("bei").point(), c.getJSONArray("halb").point().let { androidx.compose.ui.geometry.Size(it.x, it.y) }, 1200f, 800f))
        val area = cases.getJSONObject("zuschneiden").getJSONArray("bereich")
        cases.getJSONObject("zuschneiden").getJSONArray("danach").objects().forEachIndexed { i, o -> same("Zuschneiden $i", mark(o), marks[i].moved(-area.point())) }
    }

    private val whole = Frame(1f, 0f, 0f)
    private fun Drawing.drag(vararg to: Pair<Int, Int>) { val p = to.map { Offset(it.first.toFloat(), it.second.toFloat()) }; begin(p[0], whole, 22f); p.forEach { go(it, whole, 8f) }; end(p.last(), whole, false) }

    @Test
    fun oneStepEach() {
        val d = Drawing(Bitmap.createBitmap(800, 640, Bitmap.Config.ARGB_8888))
        d.choose(Tool.Rect); d.drag(100 to 100, 200 to 150, 300 to 300)
        assertEquals("gleich mit Rahmen", 0, d.chosen)
        d.drag(200 to 200, 230 to 210, 260 to 220, 300 to 240)
        assertEquals(Offset(200f, 140f), (d.mark as Mark.Shape).a)
        d.undo(); assertEquals("ein Ziehen, ein Schritt", Offset(100f, 100f), (d.marks[0] as Mark.Shape).a); assertEquals(0, d.chosen)
        d.redo(); assertEquals(Offset(200f, 140f), (d.marks[0] as Mark.Shape).a)
        // a second finger takes back what the first began
        d.begin(Offset(300f, 240f), whole, 22f); d.go(Offset(340f, 240f), whole, 8f); d.beginTwo(Offset(320f, 240f), whole)
        d.goTwo(Offset(330f, 260f), 1.5f, 0f, whole, 800f, 640f); d.goTwo(Offset(320f, 240f), 1f, 0f, whole, 800f, 640f); d.endTwo()
        assertEquals(Offset(200f, 140f), (d.marks[0] as Mark.Shape).a)
        d.undo(); d.undo(); d.undo(); assertEquals(0, d.marks.size); assertTrue(!d.canUndo)
        // the rubber: all it took in one stroke comes back at once, a tap beside does nothing
        d.choose(Tool.Pen); d.drag(100 to 100, 100 to 300); d.drag(200 to 100, 200 to 300)
        assertNull("Striche ohne Rahmen", d.chosen)
        d.choose(Tool.Rubber); d.drag(50 to 200, 100 to 200, 200 to 200); assertEquals(0, d.marks.size)
        d.undo(); assertEquals(2, d.marks.size)
        // to the front, away, and other words; without any it goes
        d.choose(Tool.Select); d.drag(100 to 200); assertEquals(0, d.chosen); d.layer(true); assertEquals(1, d.chosen); d.remove(); assertEquals(1, d.marks.size)
        d.choose(Tool.Text); d.drag(500 to 400); assertEquals(Tool.Text, d.asking?.tool); d.words("  "); assertEquals(1, d.marks.size)
        d.drag(500 to 400); d.words("Hallo"); d.asking = io.github.veritasx1.lichat.ui.Asking(Tool.Text, Offset.Zero, d.chosen); d.words(""); assertEquals(1, d.marks.size)
        // a tap beside the photo: the words still lie on it as a whole
        d.choose(Tool.Text); d.asking = io.github.veritasx1.lichat.ui.Asking(Tool.Text, Offset(-20f, -10f)); d.words("Rand")
        (d.mark as Mark.Label).let { m -> val h = m.half(); assertEquals(Offset(h.width, h.height), m.at) }; d.undo()
        // turned four times it is what it was, cropped it keeps its place on the photo; the sent picture shows it
        val was = d.marks; repeat(4) { d.turn() }
        same("viermal gedreht", was[0], d.marks[0]); assertEquals(800, d.picture.width)
        d.choose(Tool.Crop); d.drag(5 to 5, 100 to 50); val out = d.finished()
        assertTrue("${out.width} × ${out.height}", out.width in 690..710 && out.height in 580..600)
        assertEquals(0xFFFF3B30.toInt(), out.getPixel(200 - (800 - out.width), 100)); assertEquals(1, d.marks.size)
        // nothing chosen: two fingers look closer, the place between them stays
        d.choose(Tool.Pen); val before = d.frame(700f, 590f); val p = before.toPicture(Offset(300f, 300f))
        d.begin(Offset(300f, 300f), before, 22f); d.beginTwo(Offset(300f, 300f), before); d.goTwo(Offset(300f, 300f), 3f, 0.2f, before, 700f, 590f); d.endTwo()
        val near = d.frame(700f, 590f); assertEquals(before.scale * 3, near.scale, 0.01f); assertTrue((near.toScreen(p) - Offset(300f, 300f)).getDistance() < 1f)
    }
}
