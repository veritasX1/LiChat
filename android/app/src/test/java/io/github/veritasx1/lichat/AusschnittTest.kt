package io.github.veritasx1.lichat

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.exifinterface.media.ExifInterface
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.lichat.core.Crop
import io.github.veritasx1.lichat.core.Pictures
import io.github.veritasx1.lichat.ui.CropScreen
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.ByteArrayOutputStream
import java.io.File
import kotlin.math.abs

/** The part of a photo that becomes a profile picture (afaa478e) – the twin of linux/tests/test_ausschnitt.py; shared/ausschnitt/faelle.json. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class AusschnittTest {
    @get:Rule val compose = createAndroidComposeRule<androidx.activity.ComponentActivity>()
    private val out = System.getProperty("lichat.shots")
    private val colors = listOf(Color.RED, Color.GREEN, Color.BLUE, Color.WHITE)

    /** Four quarters of their own colour. */
    private fun quarters(wide: Int, high: Int, turned: Boolean = false): ByteArray {
        val map = Bitmap.createBitmap(wide, high, Bitmap.Config.ARGB_8888)
        colors.forEachIndexed { n, c -> val l = n % 2 * wide / 2f; val t = n / 2 * high / 2f; Canvas(map).drawRect(l, t, l + wide / 2f, t + high / 2f, Paint().apply { color = c }) }
        val stored = if (turned) Bitmap.createBitmap(map, 0, 0, wide, high, Matrix().apply { postRotate(-90f) }, true) else map
        val file = File.createTempFile("ausschnitt", ".jpg")
        file.outputStream().use { stored.compress(Bitmap.CompressFormat.JPEG, 95, it) }
        if (turned) ExifInterface(file).apply { setAttribute(ExifInterface.TAG_ORIENTATION, "6"); setAttribute(ExifInterface.TAG_MAKE, "Mustermann"); saveAttributes() }
        return file.readBytes().also { file.delete() }
    }
    private fun near(a: Int, b: Int) = listOf<(Int) -> Int>(Color::red, Color::green, Color::blue).all { abs(it(a) - it(b)) < 14 }

    @Test
    fun the_same_as_ubuntu() {
        val repo = File(System.getProperty("lichat.server")!!).parentFile
        val cases = JSONObject(File(repo, "shared/ausschnitt/faelle.json").readText()).getJSONArray("faelle")
        assertTrue(cases.length() > 10)
        for (n in 0 until cases.length()) {
            val case = cases.getJSONObject(n); val name = case.getString("name"); val wide = case.getInt("breit"); val high = case.getInt("hoch"); var crop = Crop()
            val steps = case.getJSONArray("schritte")
            for (s in 0 until steps.length()) steps.getJSONArray(s).let { crop = if (it.getString(0) == "ziehen") crop.moved(wide, high, it.getDouble(1), it.getDouble(2)) else crop.larger(wide, high, it.getDouble(1), it.getDouble(2), it.getDouble(3)) }
            assertEquals(name, case.getJSONArray("mitte").getDouble(0), crop.x, 1e-4); assertEquals(name, case.getJSONArray("mitte").getDouble(1), crop.y, 1e-4)
            assertEquals(name, case.getDouble("zoom"), crop.zoom, 1e-4)
            assertEquals(name, case.getJSONArray("quadrat").let { q -> Triple(q.getInt(0), q.getInt(1), q.getInt(2)) }, crop.square(wide, high))
        }
    }

    @Test
    fun what_is_chosen_is_what_arrives() {
        for ((wide, high, turned) in listOf(Triple(1200, 800, false), Triple(1200, 800, true), Triple(4000, 3000, false), Triple(3000, 4000, true)))          // the large ones are read smaller
            listOf(0.0 to 0.0, 1.0 to 0.0, 0.0 to 1.0, 1.0 to 1.0).forEachIndexed { n, (x, y) ->
                val jpeg = Pictures.prepare(quarters(wide, high, turned), Crop(x, y, 2.5)); val made = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size)
                assertEquals(512 to 512, made.width to made.height); assertNull(ExifInterface(jpeg.inputStream()).getAttribute(ExifInterface.TAG_MAKE))
                for (at in listOf(20, 490)) assertTrue("$wide $turned $n ${Integer.toHexString(made.getPixel(at, at))}", near(colors[n], made.getPixel(at, at)))
            }
        val middle = Pictures.prepare(quarters(1200, 800)).let { BitmapFactory.decodeByteArray(it, 0, it.size) }
        listOf(100 to 100, 400 to 100, 100 to 400, 400 to 400).forEachIndexed { n, (x, y) -> assertTrue(near(colors[n], middle.getPixel(x, y))) }
    }

    @Test
    fun pulled_and_enlarged() {
        var done: Crop? = null; var cancelled = 0; val photo = quarters(1200, 800)
        compose.setContent { CropScreen("eins", { photo }, { throw it }, { cancelled++ }) { _, crop -> done = crop } }
        val node = compose.onNodeWithContentDescription("Bildausschnitt")
        compose.waitUntil(10_000) { compose.onAllNodesWithContentDescription("Bildausschnitt").fetchSemanticsNodes().isNotEmpty() }
        if (out != null) captureScreenRoboImage("$out/ausschnitt-1-anfang.png")
        node.performTouchInput { down(center); moveBy(Offset(60f, 0f)); moveBy(Offset(9000f, 0f)); up() }
        compose.onNodeWithText("Fertig").performClick(); compose.waitForIdle()
        assertEquals("ganz links ist Schluss", Triple(0, 0, 800), done!!.square(1200, 800))
        node.performTouchInput { pinch(center - Offset(80f, 0f), center - Offset(240f, 0f), center + Offset(80f, 0f), center + Offset(240f, 0f)) }
        compose.onNodeWithText("Fertig").performClick(); compose.waitForIdle()
        assertTrue("${done!!.zoom}", done!!.zoom in 1.8..3.2)
        if (out != null) captureScreenRoboImage("$out/ausschnitt-2-groesser.png")
        val before = done!!
        val actions = node.fetchSemanticsNode().config.getOrNull(SemanticsActions.CustomActions)!!
        assertEquals(listOf("Vergrößern", "Verkleinern", "Nach links", "Nach rechts", "Nach oben", "Nach unten"), actions.map { it.label })
        compose.runOnIdle { actions[2].action() }; compose.onNodeWithText("Fertig").performClick(); compose.waitForIdle()
        assertTrue(done!!.x > before.x)
        compose.onNodeWithText("Abbrechen").performClick(); compose.waitForIdle(); assertEquals(1, cancelled)
    }
}
