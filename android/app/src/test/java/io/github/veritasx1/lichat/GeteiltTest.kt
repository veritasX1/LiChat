package io.github.veritasx1.lichat

import android.content.ComponentName
import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performClick
import io.github.veritasx1.lichat.ui.Fotoansicht
import io.github.veritasx1.lichat.ui.LocalPalette
import io.github.veritasx1.lichat.ui.Palette
import io.github.veritasx1.lichat.ui.fotosAus
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** 607207cd: what other apps share into LiChat – and what LiChat does not take from them. c9aeff7c: on from the photo viewer. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34])
class GeteiltTest {
    @get:Rule val compose = createComposeRule()
    private val app = RuntimeEnvironment.getApplication()
    private fun share(action: String = Intent.ACTION_SEND, way: String = ".Teilen", fill: Intent.() -> Unit) =
        Intent(action).setComponent(ComponentName(app.packageName, "io.github.veritasx1.lichat$way")).apply(fill)

    @Test
    fun takesPicturesFilesAndText() {
        val a = Uri.parse("content://media/external/images/1"); val b = Uri.parse("content://media/external/images/2")
        assertEquals(Geteilt(listOf(a), ""), Geteilt.from(app, share { putExtra(Intent.EXTRA_STREAM, a) }))
        assertEquals(Geteilt(listOf(a, b), "Dazu"), Geteilt.from(app, share(Intent.ACTION_SEND_MULTIPLE) {
            putParcelableArrayListExtra(Intent.EXTRA_STREAM, arrayListOf(a, b)); putExtra(Intent.EXTRA_TEXT, " Dazu ") }))
        assertEquals(Geteilt(emptyList(), "https://example.org"), Geteilt.from(app, share { putExtra(Intent.EXTRA_TEXT, "https://example.org") }))
        assertNull(Geteilt.from(app, share { }))
        assertNull("das ist der Weg der Sticker", Geteilt.from(app, share(way = ".StickerImport") { putExtra(Intent.EXTRA_STREAM, a) }))
        assertNull("aus den zuletzt benutzten Apps", Geteilt.from(app, share { putExtra(Intent.EXTRA_TEXT, "x"); addFlags(Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) }))
    }

    @Test
    fun neverReadsItsOwnFilesForOthers() {
        for (own in listOf("file://${app.filesDir}/konto/state.bin", "content://${app.packageName}.dateien/geoeffnet/Plan.pdf",
            "content://0@${app.packageName}.dateien/geoeffnet/Plan.pdf", "content:///x", "${app.filesDir}/konto/key.wrapped"))
            assertNull(own, Geteilt.from(app, share { putExtra(Intent.EXTRA_STREAM, Uri.parse(own)) }))
    }

    @Test
    fun othersFindTheWay() {
        for ((action, type) in listOf(Intent.ACTION_SEND to "image/jpeg", Intent.ACTION_SEND_MULTIPLE to "image/*", Intent.ACTION_SEND to "video/mp4",
            Intent.ACTION_SEND to "application/pdf", Intent.ACTION_SEND to "text/plain"))
            assertTrue(type, app.packageManager.queryIntentActivities(Intent(action).setType(type).addCategory(Intent.CATEGORY_DEFAULT), 0)
                .any { it.activityInfo.packageName == app.packageName && it.activityInfo.name.endsWith(".Teilen") })
    }

    private fun message(protected: Boolean) = JSONObject().put("mid", "m1").put("from", "erika").put("at", 1000)
        .put("anhang", JSONObject().put("id", "a1").put("art", "bild")).apply { if (protected) put("schutz", true) }

    @Test
    fun onFromTheViewer() {
        var answered: String? = null; var passedOn: String? = null
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) {
            Fotoansicht(fotosAus(listOf(message(false))) { it }, 0, laden = { ByteArray(0) }, antworten = { answered = it.optString("mid") },
                weiterleiten = { passedOn = it.optString("mid") }) { } } }
        compose.onNodeWithContentDescription("Antworten").performClick()
        compose.onNodeWithContentDescription("Weiterleiten").performClick()
        assertEquals("m1", answered); assertEquals("m1", passedOn)
        assertTrue(compose.onAllNodesWithContentDescription("Teilen").fetchSemanticsNodes().isNotEmpty())
    }

    @Test
    fun protectedPhotosStay() {
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) {
            Fotoansicht(fotosAus(listOf(message(true))) { it }, 0, laden = { ByteArray(0) }, antworten = { }, weiterleiten = { }, darfWeiter = { !it.optBoolean("schutz") }) { } } }
        compose.onNodeWithContentDescription("Antworten").assertExists()
        for (what in listOf("Teilen", "Weiterleiten", "In Fotos sichern")) assertTrue(what, compose.onAllNodesWithContentDescription(what).fetchSemanticsNodes().isEmpty())
    }
}
