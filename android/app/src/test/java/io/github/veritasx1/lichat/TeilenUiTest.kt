package io.github.veritasx1.lichat

import android.content.ComponentName
import android.content.ContentProvider
import android.content.ContentValues
import android.content.Intent
import android.net.Uri
import android.os.ParcelFileDescriptor
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.nio.file.Files

/** Another app's photos, like the gallery hands them over. */
class Galerie : ContentProvider() {
    override fun onCreate() = true
    override fun getType(uri: Uri) = if (uri.lastPathSegment == "brief") "application/pdf" else "image/jpeg"
    override fun query(uri: Uri, p: Array<String>?, s: String?, a: Array<String>?, o: String?) = null
    override fun insert(uri: Uri, values: ContentValues?) = null
    override fun delete(uri: Uri, s: String?, a: Array<String>?) = 0
    override fun update(uri: Uri, v: ContentValues?, s: String?, a: Array<String>?) = 0
    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor = ParcelFileDescriptor.open(if (uri.lastPathSegment == "brief") File(photo.parentFile, "brief.txt").apply { writeText("Liebe Erika") } else photo, ParcelFileDescriptor.MODE_READ_ONLY)
    companion object { lateinit var photo: File }
}

/** 607207cd through the real screens: shared, the conversation chosen, and the photos lie in its input – with LiChat just
 *  started and already open (Michelle 27.12.: they got lost, four of four). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w411dp-h891dp-420dpi")
class TeilenUiTest {
    @get:Rule val compose = createEmptyComposeRule()
    private val app = RuntimeEnvironment.getApplication()
    private val root: File = Files.createTempDirectory("lichat-teilen").toFile()
    private lateinit var server: Process
    private lateinit var max: Account
    private lateinit var cid: String
    private lateinit var other: String
    private var activity: ActivityController<MainActivity>? = null

    @Before
    fun people() {
        val repo = File(System.getProperty("lichat.server")).parentFile
        server = ProcessBuilder("python3", "-c", """
import sys
sys.path.insert(0, "${File(repo, "server").absolutePath}")
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server
from lichat_server.app import create_app
class T(ThreadingMixIn, WSGIServer):
    daemon_threads = True
class Q(WSGIRequestHandler):
    def log_message(self, *a): pass
app = create_app("${File(root, "server").absolutePath}")
httpd = make_server("127.0.0.1", 0, app, server_class=T, handler_class=Q)
print(httpd.server_port, *[app.store.create_invite() for _ in range(3)], flush=True)
httpd.serve_forever()
""").redirectErrorStream(true).start()
        val first = server.inputStream.bufferedReader().readLine().split(" ")
        fun person(name: String, invite: String) = File(root, name).let { Account.register(it, "http://127.0.0.1:${first[0]}", invite, name) { KeyVault.Plain.create(it) } }
        person("erika", first[1])
        max = person("max", first[2])
        cid = max.start(listOf("erika"))
        person("paul", first[3])
        other = max.start(listOf("paul"))
        val bitmap = android.graphics.Bitmap.createBitmap(300, 200, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xFF7FB8D8.toInt()) }
        Galerie.photo = File(root, "foto.jpg").apply { outputStream().use { bitmap.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) } }
        Robolectric.setupContentProvider(Galerie::class.java, "org.example.galerie")
        Settings.setExplained(app)
        Hub.account = max
    }

    @After
    fun stop() {
        runCatching { activity?.pause()?.stop()?.destroy() }
        // What still runs in the background ends here: a state written after the test would wait for a dead looper, and
        // every later test with it (Compose asks for „something changed“ only once).
        val done = java.util.concurrent.CountDownLatch(1); work({ }) { _, _ -> done.countDown() }
        val end = System.currentTimeMillis() + 10_000
        while (done.count > 0 && System.currentTimeMillis() < end) { Thread.sleep(10); Shadows.shadowOf(android.os.Looper.getMainLooper()).idle() }
        Hub.account = null; Hub.visible = false; Hub.openChat = null
        androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
        repeat(5) { compose.mainClock.advanceTimeByFrame(); Shadows.shadowOf(android.os.Looper.getMainLooper()).idle() }
        server.destroy(); root.deleteRecursively()
    }

    private fun share(count: Int) = Intent(if (count == 1) Intent.ACTION_SEND else Intent.ACTION_SEND_MULTIPLE)
        .setComponent(ComponentName(app.packageName, "io.github.veritasx1.lichat.Teilen")).setType("image/jpeg").apply {
            val uris = (1..count).map { Uri.parse("content://org.example.galerie/$it") }
            if (count == 1) putExtra(Intent.EXTRA_STREAM, uris[0]) else putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(uris))
        }

    private fun open(intent: Intent) { activity = Robolectric.buildActivity(MainActivity::class.java, intent).setup() }
    private fun named(what: String) = compose.onAllNodesWithContentDescription(what).fetchSemanticsNodes().size
    private fun texts(text: String) = compose.onAllNodesWithText(text).fetchSemanticsNodes().size
    private fun photos() = compose.onAllNodesWithContentDescription("entfernen", substring = true).fetchSemanticsNodes().size
    private fun until(what: String, done: () -> Boolean) {
        val end = System.currentTimeMillis() + 15_000
        while (!done()) {
            assertTrue("vergeblich gewartet: $what", System.currentTimeMillis() < end)
            Thread.sleep(20)
            Shadows.shadowOf(android.os.Looper.getMainLooper()).idle()
            compose.mainClock.advanceTimeByFrame()
        }
    }

    private fun choose() {
        until("Senden an") { texts("Senden an") == 1 }
        val rows = compose.onAllNodesWithText("erika")
        rows[rows.fetchSemanticsNodes().size - 1].performClick()              // the sheet lies over the list
        until("der letzte Schritt") { texts("Weiter") == 1 }; assertEquals(1, texts("Senden an")); compose.onNodeWithText("Weiter").performClick()
        until("das Gespräch") { texts("Senden an") == 0 }
    }

    @Test
    fun onePhotoWithLiChatJustStarted() {
        open(share(1)); choose()
        until("das Foto im Eingabefeld") { photos() == 1 }
        until("im Entwurf gesichert") { max.draftPhotos(cid).size == 1 }
    }

    @Test
    fun onePhotoWithLiChatOpen() {
        open(Intent(app, MainActivity::class.java))
        until("die Liste") { texts("erika") > 0 }
        activity!!.newIntent(share(1)); choose()
        until("das Foto im Eingabefeld") { photos() == 1 }
        // once more into the same conversation, now open: both are there
        activity!!.newIntent(share(1)); choose()
        until("beide Fotos") { photos() == 2 }
    }

    /** 64577c8b: a tap beside the rows of the sheet opened the conversation lying behind it. */
    @Test
    fun aTapBesideTheRowsReachesNothingBehind() {
        open(Intent(app, MainActivity::class.java))
        until("die Liste") { texts("erika") > 0 }
        activity!!.newIntent(share(1)); until("Senden an") { texts("Senden an") == 1 }
        val all = listOf("erika", "paul").flatMap { name -> compose.onAllNodesWithText(name).let { n -> n.fetchSemanticsNodes().mapIndexed { i, node -> node.boundsInRoot.top to n[i] } } }
        all.maxByOrNull { it.first }!!.second.performClick()                   // the lowest one: in the list, under the empty part of the sheet
        repeat(40) { Thread.sleep(10); Shadows.shadowOf(android.os.Looper.getMainLooper()).idle(); compose.mainClock.advanceTimeByFrame() }
        assertEquals(null, Hub.openChat); assertEquals(1, texts("Senden an"))
    }

    @Test
    fun twelvePhotos() {
        open(share(12)); choose()
        until("der Hinweis") { texts("Höchstens 10 Fotos auf einmal. Die übrigen bitte danach teilen.") == 1 }
        until("zehn im Entwurf") { max.draftPhotos(cid).size == 10 }
        assertEquals(10, max.draftPhotos(cid).size)
    }

    private fun plus(entry: String) {
        until("das Plus") { compose.onAllNodesWithContentDescription("Anhang").fetchSemanticsNodes().isNotEmpty() }
        compose.onAllNodesWithContentDescription("Anhang")[0].performClick()
        until(entry) { texts(entry) == 1 }
        compose.onAllNodesWithText(entry)[0].performClick()
    }

    /** 28.12.: picked for Erika, meanwhile a notification led to Paul – it stays Erika's. */
    @Test
    fun pickedForOneNeverGoesToAnother() {
        open(Intent(app, MainActivity::class.java))
        val shadow = Shadows.shadowOf(activity!!.get())
        fun show(chat: String) { activity!!.newIntent(Intent(app, MainActivity::class.java).putExtra("gespraech", chat)); until("Gespräch") { Hub.openChat == chat } }
        fun files(chat: String) = max.chat(chat).getJSONArray("messages").let { a -> (0 until a.length()).count { a.getJSONObject(it).has("anhang") } }
        fun asked(): Intent { until("die Auswahl") { shadow.peekNextStartedActivityForResult() != null }; return shadow.nextStartedActivityForResult.intent }
        while (shadow.nextStartedActivityForResult != null) { }

        show(cid); plus("Dateien")
        val file = asked()
        show(other)
        shadow.receiveResult(file, android.app.Activity.RESULT_OK, Intent().setData(Uri.parse("content://org.example.galerie/brief")))
        // b29a8fec: it waits in Erika's conversation until ↑, and again when the question about its name is put away
        until("die Datei wartet") { Hub.waiting[cid]?.size == 1 }; assertEquals(null, Hub.waiting[other]); assertEquals(0, photos())
        show(cid); until("die Datei im Eingabefeld") { photos() == 1 }; assertEquals(0, files(cid))
        fun up() { compose.onNodeWithContentDescription("Senden").performClick(); until("die Frage nach dem Namen") { texts("Ohne Dateinamen") == 1 } }
        up(); assertEquals(0, photos()); compose.onNodeWithText("Abbrechen").performClick(); until("die Datei wieder da") { photos() == 1 }
        up(); assertEquals(0, files(cid)); compose.onAllNodesWithText("Ohne Dateinamen")[0].performClick()
        until("die Datei bei Erika") { files(cid) == 1 }
        assertEquals(0, files(other))

        show(cid); plus("Fotos")
        val photo = asked()
        show(other)
        shadow.receiveResult(photo, android.app.Activity.RESULT_OK, Intent().setData(Uri.parse("content://org.example.galerie/1")))
        until("das Foto in Erikas Entwurf") { max.draftPhotos(cid).size == 1 }
        assertEquals(0, photos()); assertEquals(0, max.draftPhotos(other).size)
        show(cid)
        until("das Foto im Eingabefeld") { photos() == 1 }

        // the menu opened for Erika does not stay open over Paul's conversation
        compose.onAllNodesWithContentDescription("Anhang")[0].performClick()
        until("das Menü") { texts("Dateien") == 1 }
        show(other)
        until("das Menü zu") { texts("Dateien") == 0 }
    }

    /** 28.12.: the editor stays open over another conversation, and what was drawn is not lost. */
    @Test
    fun markedUpStaysWithItsPhoto() {
        open(share(1)); choose()
        until("im Entwurf") { max.draftPhotos(cid).size == 1 }
        compose.onAllNodesWithContentDescription("Foto 1 – Optionen")[0].performClick()
        until("die Optionen") { texts("Markieren") == 1 }
        compose.onAllNodesWithText("Markieren")[0].performClick()
        until("der Editor") { texts("Markieren") == 0 && named("Fertig") == 1 }
        activity!!.newIntent(Intent(app, MainActivity::class.java).putExtra("gespraech", other)); until("Paul") { Hub.openChat == other }
        compose.onAllNodesWithContentDescription("Fertig")[0].performClick()
        until("markiert bei Erika") { max.draftPhotos(cid).singleOrNull()?.markedUp == true }
        assertEquals(0, photos()); assertEquals(0, max.draftPhotos(other).size)
    }

    /** 6a5c76fd: „Fertig“ of the editor leads into the conversation, there is no second one below it – and what was switched on the sheet before stays. */
    @Test
    fun markedUpGoesBackToTheConversation() {
        open(share(1)); choose()
        until("im Entwurf") { max.draftPhotos(cid).size == 1 }
        compose.onAllNodesWithContentDescription("Foto 1 – Optionen")[0].performClick()
        until("die Optionen") { texts("Markieren") == 1 }
        compose.onAllNodesWithText("Nur einmal ansehen")[0].performClick(); compose.waitForIdle()
        compose.onAllNodesWithText("Markieren")[0].performClick()
        until("der Editor") { texts("Markieren") == 0 && named("Fertig") == 1 }
        compose.onAllNodesWithContentDescription("Fertig")[0].performClick()
        until("markiert") { max.draftPhotos(cid).singleOrNull()?.markedUp == true }
        until("im Gespräch") { named("Fertig") == 0 }
        assertEquals(0, texts("Nur einmal ansehen")); assertTrue("still to be seen once", max.draftPhotos(cid).single().once)
    }

    /** f076, the whole way: ⊕, „Umfrage“, given up, once more, sent and chosen. */
    @Test
    fun aPollFromThePlusMenu() {
        open(Intent(app, MainActivity::class.java))
        until("die Liste") { texts("erika") > 0 }
        compose.onAllNodesWithText("erika")[0].performClick()
        fun creator() {
            until("das Plus") { compose.onAllNodesWithContentDescription("Anhang").fetchSemanticsNodes().isNotEmpty() }
            compose.onAllNodesWithContentDescription("Anhang")[0].performClick()
            until("das Menü") { texts("Umfrage") == 1 }
            compose.onAllNodesWithText("Umfrage")[0].performClick()
            until("das Fenster") { texts("Mehrere Antworten möglich") == 1 }
        }
        creator()
        compose.onAllNodesWithText("Abbrechen")[0].performClick()
        until("wieder zu") { texts("Mehrere Antworten möglich") == 0 }
        creator()
        for ((field, text) in listOf("Frage" to "Pizza?", "Antwort 1" to "Ja", "Antwort 2" to "Nein")) {
            compose.onAllNodesWithContentDescription(field)[0].performTextInput(text); until(text) { texts(text) >= 1 }
        }
        compose.onAllNodesWithText("Senden")[0].performClick()
        until("die Umfrage im Gespräch") { compose.onAllNodesWithContentDescription("Ja, 0 Stimmen").fetchSemanticsNodes().size == 1 }
        until("gesendet") { max.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }.optString("status") == "gesendet" }
        Hub.changed()
        until("meine Stimme") {
            compose.onAllNodesWithContentDescription("Ja, 0 Stimmen").let { if (it.fetchSemanticsNodes().isNotEmpty()) it[0].performClick() }
            compose.onAllNodesWithContentDescription("Ja, 1 Stimme").fetchSemanticsNodes().size == 1
        }
        until("beim Server") { io.github.veritasx1.lichat.core.Umfrage.result(max.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }) == mapOf("max" to listOf(0)) }
    }
}
