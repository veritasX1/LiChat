package io.github.veritasx1.lichat

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.StatusChoice
import io.github.veritasx1.lichat.ui.half
import io.github.veritasx1.lichat.ui.lines
import io.github.veritasx1.lichat.ui.*
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.nio.file.Files

/** What a person sees and taps of the status (7fb41993): row, viewer, making one, who sees it, settings. Invented people, own picture. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w411dp-h891dp-420dpi")
class StatusUiTest {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("lichat.shots")
    private lateinit var server: Process
    private val root: File = Files.createTempDirectory("lichat-status-ui").toFile()
    private lateinit var erika: Account
    private lateinit var max: Account
    private lateinit var lena: Account
    private lateinit var photo: ByteArray

    @Before
    fun people() {
        TypingAnimation.running = false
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
        fun person(name: String, invite: String) = File(root, name).let { Account.register(it, "http://127.0.0.1:${first[0]}", invite, "$name.mustermann") { KeyVault.Plain.create(it) } }
            .also { it.setName(name.replaceFirstChar(Char::uppercase), "Mustermann"); it.readReceipts = true; it.fetch() }
        erika = person("erika", first[1]); max = person("max", first[2]); lena = person("lena", first[3])
        for (other in listOf(max, lena)) {
            val cid = erika.start(listOf(other.username))
            other.fetch(); erika.fetch(); other.fetch()
            other.send(cid, "Hallo"); erika.fetch(); erika.send(cid, "Hallo"); other.fetch(); erika.fetch()
        }
        val bitmap = android.graphics.Bitmap.createBitmap(900, 1200, android.graphics.Bitmap.Config.ARGB_8888)
        android.graphics.Canvas(bitmap).apply {
            drawColor(0xFF7FB8D8.toInt())
            val p = android.graphics.Paint()
            p.color = 0xFFD8C48A.toInt(); drawRect(0f, 760f, 900f, 1200f, p)
            p.color = 0xFFFFE27A.toInt(); drawCircle(700f, 190f, 80f, p)
        }
        photo = java.io.ByteArrayOutputStream().also { bitmap.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
    }

    @After
    fun stop() { TypingAnimation.running = true; server.destroy(); root.deleteRecursively() }

    private fun shot(name: String) { compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/$name.png") }

    /** The work goes on other threads and comes back on the main one. */
    private fun until(what: () -> Boolean) {
        val end = System.currentTimeMillis() + 15_000
        while (!what()) {
            assertTrue("zu lange gewartet", System.currentTimeMillis() < end)
            Thread.sleep(20)
            Shadows.shadowOf(android.os.Looper.getMainLooper()).idle()
            compose.mainClock.advanceTimeByFrame()
        }
    }
    private fun there(text: String) = compose.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()
    private fun show(content: @androidx.compose.runtime.Composable () -> Unit) = compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) { content() } }

    /** „… sendet mit Tönen“ (d013c546), who listens: an offer, a tap opens the same way, × puts it away, and it goes when it is over. */
    @Test
    fun somebodyAnnouncesSounds() {
        val cid = erika.others(max.username, max); val version = androidx.compose.runtime.mutableStateOf(0); val asked = mutableListOf<String>()
        show { io.github.veritasx1.lichat.ui.ChatScreen(erika, cid, version.value, null, {}, {}, { _, _ -> }, onListen = { asked += it }) }
        val said = "Max Mustermann sendet mit Tönen"; until { there("Hallo") }; assertFalse(there(said))
        val first = max.hints.begin(cid, "ton", 60.0)!!; erika.fetch(); version.value++; until { there(said) }; shot("hinweis-1-karte")
        compose.onNodeWithText("Zuhören").performClick(); assertEquals(listOf("ton"), asked); assertNull("only when the microphone is open", max.also { it.fetch() }.hints.heard(cid, first))
        max.hints.end(cid, first); erika.fetch(); version.value++; until { !there(said) }
        max.hints.begin(cid, "morselicht", 60.0); erika.fetch(); version.value++; until { there("Max Mustermann morst mit Licht") }
        compose.onNodeWithText("Zusehen").performClick(); assertEquals(listOf("ton", "morselicht"), asked)
        // Michelle 28.12.: once the microphone is open, the offer goes at once – no news comes for what I did myself
        max.hints.end(cid, max.hints.mine[cid]!!.id); erika.fetch(); version.value++; until { !there("Max Mustermann morst mit Licht") }
        erika.onChange = { version.value++ }
        val heard = max.hints.begin(cid, "ton", 60.0)!!; erika.fetch(); version.value++; until { there(said) }
        assertTrue(erika.hints.ready(cid, heard)); until { !there(said) }; erika.onChange = {}
        max.hints.end(cid, heard); erika.fetch(); max.hints.begin(cid, "morselicht", 60.0); erika.fetch(); version.value++; until { there("Max Mustermann morst mit Licht") }
        compose.onNodeWithContentDescription("Ausblenden").performClick(); until { !there("Max Mustermann morst mit Licht") }; version.value++; compose.waitForIdle(); assertFalse(there("Max Mustermann morst mit Licht"))
    }

    /** … and who sends: it waits for the other side, begins as soon as they listen, and says when it is over. */
    @Test
    fun announcedBeforeItBegins() {
        val cid = erika.others(max.username, max); var ends: ((String?) -> Unit)? = null; var blinks = 0; var taken = 0
        val tone = object : io.github.veritasx1.lichat.core.LichtGeraet {
            override val ton = true
            override fun look(morse: Boolean, seen: (uniffi.lichat_core.Gesehen) -> Unit, failed: (String) -> Unit) {}
            override fun blink(times: List<UShort>, done: (String?) -> Unit) { blinks++; ends = done }
            override fun dark() {}
            override fun stop() {}
        }
        lateinit var mode: io.github.veritasx1.lichat.ui.TonModus
        fun waitFor(what: () -> Boolean) { val end = System.currentTimeMillis() + 15_000
            while (!what()) { assertTrue("zu lange gewartet", System.currentTimeMillis() < end); Thread.sleep(10); Shadows.shadowOf(android.os.Looper.getMainLooper()).idleFor(java.time.Duration.ofMillis(50)); compose.mainClock.advanceTimeByFrame() } }
        try {
            Hub.connected.value = true
            show { mode = io.github.veritasx1.lichat.ui.morseModus(erika, cid, {}, {}, ton = true, device = tone); androidx.compose.foundation.layout.Column { mode.bar() } }
            compose.waitForIdle(); mode.typed("Hallo"); compose.waitForIdle(); assertTrue(mode.ready)
            mode.send("Hallo") { taken++ }; waitFor { there("Wartet, bis Max Mustermann zuhört …") }; assertEquals(0 to 0, blinks to taken); assertFalse(mode.ready); shot("hinweis-2-wartet")
            waitFor { max.fetch(); max.hints.now(cid) != null }; assertEquals("morseton", max.hints.now(cid)!!.way)
            max.hints.ready(cid, max.hints.now(cid)!!.id); erika.fetch(); waitFor { blinks == 1 }; assertEquals(1, taken); waitFor { there("Max Mustermann hört zu") }; shot("hinweis-3-hoert-zu")
            val id = erika.hints.mine[cid]!!.id; compose.runOnUiThread { ends!!(null) }; waitFor { erika.hints.mine[cid]?.id != id }; waitFor { !there("Max Mustermann hört zu") }
            // nobody listens: „Jetzt senden“
            compose.waitForIdle(); mode.send("Hallo") { taken++ }; waitFor { there("Jetzt senden") }; compose.onNodeWithText("Jetzt senden").performClick(); waitFor { blinks == 2 }
            waitFor { max.fetch(); max.hints.now(cid) != null }; compose.runOnUiThread { ends!!(null) }; waitFor { max.fetch(); max.hints.now(cid) == null }
            // Max sends already: first theirs, then mine, by itself
            waitFor { mode.ready }; val theirs = max.hints.begin(cid, "morseton", 60.0)!!; erika.fetch(); mode.send("Hallo") { taken++ }
            waitFor { there("Max Mustermann sendet gerade. Danach bist du dran.") }; shot("hinweis-4-danach"); waitFor { max.fetch(); max.hints.heard(cid, theirs) != null }; Thread.sleep(300); assertEquals(2, blinks)
            max.hints.end(cid, theirs); erika.fetch(); waitFor { there("Wartet, bis Max Mustermann zuhört …") }; waitFor { max.fetch(); max.hints.now(cid) != null }
            max.hints.ready(cid, max.hints.now(cid)!!.id); erika.fetch(); waitFor { blinks == 3 }; compose.runOnUiThread { ends!!(null) }; waitFor { max.fetch(); !max.hints.taken(cid, "morseton") }
            // without a network nobody can be told: at once
            waitFor { mode.ready }; Hub.connected.value = false; mode.send("Hallo") { taken++ }; assertEquals(4 to 4, blinks to taken)
        } finally { Hub.connected.value = false }
    }
    private fun Account.others(name: String, them: Account) = visibleChats().first { cid -> cid in them.visibleChats() && name in others(cid) }

    /** A picture that comes later from another device of mine is beside the bubbles of the open group at once (2b67751e). */
    @Test
    fun aPictureThatFollowsShowsInTheOpenGroup() {
        val cid = erika.start(listOf("max.mustermann", "lena.mustermann"), "Grillen"); max.fetch(); lena.fetch(); erika.fetch()
        max.send(cid, "Ich bringe Kohle"); erika.fetch(); val version = androidx.compose.runtime.mutableStateOf(0)
        show { io.github.veritasx1.lichat.ui.ChatScreen(erika, cid, version.value, null, {}, {}, { _, _ -> }) }
        until { there("Ich bringe Kohle") && there("MM") }
        synchronized(erika.lock) { erika.profiles.put("kontaktbilder", org.json.JSONObject().put("max.mustermann", io.github.veritasx1.lichat.core.b64(photo))) }
        version.value++; until { !there("MM") }; assertTrue(there("Ich bringe Kohle"))
    }

    @Test
    fun the_row_says_what_is_new() {
        max.status.publish("Guten Morgen!", "blau")
        erika.fetch()
        val asked = mutableListOf<String>()
        show { ChatList(erika, 0, emptyMap(), null, true, {}, {}, {}, {}, onStatus = { asked += it }, onNewStatus = { asked += "neu" }, onHideStatus = { asked += "weg $it" }) }
        shot("status-1-reihe")
        compose.onNodeWithContentDescription("Status von Max Mustermann, neu").performClick()
        compose.onNodeWithContentDescription("Status von Max Mustermann, neu").performTouchInput { longClick() }
        compose.onNodeWithContentDescription("Mein Status").performClick()          // none of mine: make one
        compose.onNodeWithContentDescription("Neuer Status").performClick()
        assertEquals(listOf("max.mustermann", "weg max.mustermann", "neu", "neu"), asked)
    }

    @Test
    fun looking_answering_and_the_end() {
        max.status.publish("Guten Morgen! Heute geht es ans Meer.", "blau")
        max.status.publish("Angekommen", data = photo, kind = "bild")
        lena.status.publish("Der Kuchen ist fertig", "rosa")
        erika.fetch()
        compose.mainClock.autoAdvance = false
        var closed = 0
        show { StatusViewer(erika, 0, "max.mustermann") { closed++ } }
        until { there("Guten Morgen! Heute geht es ans Meer.") }
        shot("status-2-text")
        until { erika.status.of("max.mustermann")[0].seen }
        assertEquals("not yet shown, not yet seen", false, erika.status.of("max.mustermann")[1].seen)
        compose.onNodeWithContentDescription("Anhalten").performClick()
        compose.mainClock.advanceTimeBy(20_000)
        assertTrue("held", there("Guten Morgen! Heute geht es ans Meer."))
        compose.onNodeWithContentDescription("Status").performTouchInput { click(centerRight) }
        until { there("Angekommen") }
        shot("status-3-foto")
        compose.onNodeWithContentDescription("Antworten").performTextInput("Viel Spaß!")
        compose.mainClock.advanceTimeByFrame()
        compose.onNodeWithContentDescription("Senden").performClick()
        until { max.fetch(); max.visibleChats().any { cid -> max.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).any { l.getJSONObject(it).optString("text") == "Viel Spaß!" } } } }
        until { !there("Viel Spaß!") }
        compose.onNodeWithContentDescription("Fortsetzen").performClick()
        compose.mainClock.advanceTimeBy(300)
        val before = closed
        until { compose.mainClock.advanceTimeBy(500); closed > before }
        assertEquals("Lena's does not begin by itself", false, erika.status.of("lena.mustermann")[0].seen)
    }

    @Test
    fun a_tap_at_the_end_goes_to_the_next_person() {
        max.status.publish("Von Max"); lena.status.publish("Von Lena")
        erika.fetch()
        val order = erika.status.peopleWith()
        fun said(name: String) = if (name.startsWith("max")) "Von Max" else "Von Lena"
        compose.mainClock.autoAdvance = false
        var closed = 0
        show { StatusViewer(erika, 0, order[0]) { closed++ } }
        until { there(said(order[0])) }
        compose.onNodeWithContentDescription("Status").performTouchInput { click(centerRight) }
        until { there(said(order[1])) }
        compose.onNodeWithContentDescription("Status").performTouchInput { click(centerLeft) }
        until { there(said(order[0])) }
        compose.onNodeWithContentDescription("Status").performTouchInput { swipeDown() }
        until { closed > 0 }
    }

    @Test
    fun the_first_one_asks_who_sees_it() {
        var closed = false
        show { StatusMaker(erika, 0, null, null, null, {}, {}) { closed = true } }

        compose.onNodeWithContentDescription("Text für den Status").performTextInput("Heute Abend Spiele bei uns, wer kommt?")
        compose.onNodeWithContentDescription("Hintergrund").performClick(); compose.onNodeWithContentDescription("Hintergrund Grün").performClick()
        shot("status-4-schreiben"); compose.onNodeWithContentDescription("Fertig").performClick(); compose.waitForIdle()
        shot("status-4-neu")
        compose.onNodeWithText("Teilen").performClick()
        compose.waitForIdle()
        assertTrue(there("Wer sieht deinen Status?") && erika.status.mine().isEmpty())
        compose.onNodeWithText("Nur …").performClick()
        compose.onNodeWithText("Übernehmen").assertIsNotEnabled()
        compose.onNode(hasText("Max Mustermann") and hasAnyAncestor(isToggleable()) or (isToggleable() and hasText("Max Mustermann"))).performClick()
        shot("status-5-auswahl")
        compose.onNodeWithText("Übernehmen").performClick()
        until { closed }
        assertEquals(listOf(listOf("max.mustermann")), erika.status.mine().map { it.audience })
        max.fetch(); lena.fetch()
        max.status.open("erika.mustermann", erika.status.mine()[0].id).let { assertEquals("words nobody changed stay words", listOf("gruen", null, "Heute Abend Spiele bei uns, wer kommt?"), listOf(it.style, it.kind, it.text)) }
        assertTrue(lena.status.peopleWith().isEmpty())
    }

    /** 048a8652: written on the area itself, in another letter and larger: it goes as a picture, the words with it for a screen reader. */
    @Test
    fun words_alone_can_be_shaped() {
        erika.status.setChoice(StatusChoice("nur", setOf(max.username)))
        var closed = false
        show { StatusMaker(erika, 0, null, null, null, {}, {}) { closed = true } }
        compose.onNodeWithContentDescription("Text für den Status").performTextInput("Moin\nzusammen!")
        compose.onNodeWithContentDescription("Buch").performScrollTo().performClick(); compose.onNodeWithContentDescription("Gelb").performClick()
        compose.onNodeWithContentDescription("Textgröße").performTouchInput { swipe(centerLeft, center, 300) }
        compose.onNodeWithContentDescription("Ausrichtung: Zentriert").performClick(); shot("status-8-schreiben")
        compose.onNodeWithContentDescription("Fertig").performClick(); compose.waitForIdle(); shot("status-8-gestaltet")
        assertTrue("who sees it, by name", there("Nur Max Mustermann"))
        compose.onNodeWithContentDescription("Abbrechen").performClick(); compose.waitForIdle()
        assertTrue("not lost by accident", there("Status verwerfen?") && !closed)
        compose.onNodeWithText("Weiter bearbeiten").performClick(); compose.waitForIdle()
        compose.onNodeWithText("Teilen").performClick(); until { closed }
        max.fetch(); val sent = max.status.open(erika.username, erika.status.mine()[0].id)
        assertEquals(listOf("bild", "", "Moin zusammen!"), listOf(sent.kind, sent.text, sent.description))
        val b = android.graphics.BitmapFactory.decodeByteArray(sent.data, 0, sent.data.size)
        val rows = (0 until b.height).filter { y -> (0 until b.width step 2).any { x -> b.getPixel(x, y).let { android.graphics.Color.red(it) > 220 && android.graphics.Color.green(it) > 170 && android.graphics.Color.blue(it) < 90 } } }
        assertTrue("two yellow lines in the middle: ${rows.firstOrNull()} to ${rows.lastOrNull()} of ${b.height}", rows.size > 60 && rows.first() > b.height / 4 && rows.last() < b.height * 3 / 4)
    }

    @Test
    fun long_words_break_and_fit() {
        val board = io.github.veritasx1.lichat.ui.StatusBoard(); val d = board.drawing
        board.write(); d.words("Heute Abend Spiele bei uns, wer kommt? ".repeat(17).trim())
        val label = d.marks[0] as io.github.veritasx1.lichat.ui.Mark.Label
        assertTrue(label.lines().size > 5); assertEquals(label.text, label.lines().joinToString(" "))
        assertEquals("untouched", label.text, d.plain)
        d.sized(5f); assertTrue("all of it to be seen", (d.marks[0] as io.github.veritasx1.lichat.ui.Mark.Label).half().height * 2 <= d.picture.height)
        assertEquals(null, d.plain); board.take("rosa"); assertEquals("rosa", board.look); d.undo(); assertEquals("blau", board.look)
        board.write(); d.words("Donaudampfschifffahrtsgesellschaftskapitänsmützenabzeichen"); assertTrue(d.marks.last().half().width * 2 <= d.picture.width)
    }

    @Test
    fun mine_says_who_has_seen_it_and_goes() {
        val id = erika.status.publish("Mein Tag", "lila", choice = StatusChoice("alle"))
        max.fetch(); max.status.seen("erika.mustermann", id); erika.fetch()
        compose.mainClock.autoAdvance = false
        var closed = 0
        show { StatusViewer(erika, 0, "erika.mustermann") { closed++ } }
        until { there("Mein Tag") }
        compose.onNodeWithText("Gesehen von 1").performClick()
        until { there("Kann ihn sehen") }
        assertTrue(compose.onAllNodes(hasText("Max Mustermann, ", substring = true)).fetchSemanticsNodes().isNotEmpty() && there("Lena Mustermann"))
        shot("status-6-gesehen")
        compose.onNodeWithText("Fertig").performClick()
        until { !there("Kann ihn sehen") }
        compose.onNodeWithContentDescription("Status löschen").performClick()
        until { there("Abbrechen") }
        shot("status-6b-loeschen")
        compose.onNodeWithText("Abbrechen").performClick()
        until { !there("Abbrechen") }
        assertEquals("not at the first tap", 1, erika.status.mine().size)
        assertEquals("the bars are light while it is open", 1, io.github.veritasx1.lichat.ui.DarkPages.open)
        compose.onNodeWithContentDescription("Status löschen").performClick()
        until { there("Abbrechen") }
        compose.onNodeWithText("Status löschen").performClick()
        until { compose.mainClock.advanceTimeBy(1100); closed > 0 }
        assertTrue(erika.status.mine().isEmpty())
        until { max.fetch(); max.status.of("erika.mustermann").isEmpty() }          // gone here at once, the word to Max is still on its way
    }

    @Test
    fun the_settings() {
        erika.status.publish("läuft"); erika.status.mute("max.mustermann")
        val asked = mutableListOf<String>()
        show { androidx.compose.foundation.layout.Column { StatusSettings(erika, 0, { asked += "auswahl" }, { asked += "aus" }) } }
        shot("status-7-einstellungen")
        assertTrue(there("Status ausgeblendet"))
        compose.onNodeWithText("Status verwenden").performClick()
        assertEquals("some of mine are running: asked first", listOf("aus") to true, asked.toList() to erika.status.wanted)
        compose.onNodeWithText("Wieder zeigen").performClick()
        until { erika.status.muted.isEmpty() }
    }

    /** 4785b820: a tap is a photo, holding is a video, letting go ends it; with a screen reader it is begun and ended with two taps. */
    @Test
    fun the_camera() {
        val stage = androidx.compose.runtime.mutableStateOf(RoundStage.READY); val did = mutableListOf<String>(); var seconds = 0.0
        show { StatusCameraCard(stage.value, seconds, null, true, { did += "foto" }, { did += "an"; stage.value = RoundStage.RECORDING }, { did += "aus"; stage.value = RoundStage.READY }, { did += "drehen" }, {}) {} }
        shot("status-6-kamera")
        compose.onNodeWithContentDescription("Foto aufnehmen").performTouchInput { click() }; compose.waitForIdle()
        assertEquals(listOf("foto"), did); seconds = 7.0
        compose.onNodeWithContentDescription("Foto aufnehmen").performTouchInput { down(center); advanceEventTime(600); move() }; compose.waitForIdle()
        assertEquals(listOf("foto", "an"), did); shot("status-6-kamera-video")
        compose.onNodeWithContentDescription("Aufnahme beenden").performTouchInput { moveBy(androidx.compose.ui.geometry.Offset(0f, -900f)); up() }; compose.waitForIdle()
        assertEquals(listOf("foto", "an", "aus"), did); did.clear()
        compose.onNodeWithContentDescription("Foto aufnehmen").performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnLongClick); compose.waitForIdle()
        compose.onNodeWithContentDescription("Aufnahme beenden").performTouchInput { click() }; compose.waitForIdle()
        compose.onNodeWithContentDescription("Andere Kamera").performClick()
        assertEquals(listOf("an", "aus", "drehen"), did)
    }

    /** 4785b820: words on the photo, changed once more, and they are in what is shared. */
    @Test
    fun words_on_the_photo() {
        erika.status.setChoice(StatusChoice("nur", setOf(max.username)))
        var closed = false
        show { StatusMaker(erika, 0, StatusMedia(photo, null), null, null, {}, {}) { closed = true } }
        compose.onNodeWithText("Text und mehr …").performClick(); until { compose.onAllNodesWithContentDescription("Dein Text").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithContentDescription("Dein Text").performTextInput("Endlich am Meer"); compose.onNodeWithText("Hinzufügen").performClick(); compose.waitForIdle()
        compose.onNodeWithContentDescription("Plakat").performScrollTo().performClick(); compose.onNodeWithContentDescription("Mit Hintergrund").performScrollTo().performClick()
        shot("status-7-texte"); compose.onNodeWithContentDescription("Fertig").performClick(); compose.waitForIdle(); shot("status-7-texte-fertig")
        compose.onNodeWithText("Text und mehr …").performClick(); compose.waitForIdle()
        compose.onNodeWithContentDescription("Rückgängig").performClick(); compose.onNodeWithContentDescription("Abbrechen").performClick(); until { there("Verwerfen") }; compose.onNodeWithText("Verwerfen").performClick(); compose.waitForIdle()          // given up: it stays as it was
        compose.onNodeWithText("Teilen").performClick(); until { closed }
        val sent = erika.status.open(erika.username, erika.status.mine()[0].id).data
        val b = android.graphics.BitmapFactory.decodeByteArray(sent, 0, sent.size)
        assertTrue("rote Fläche", (0 until b.width).any { x -> b.getPixel(x, b.height / 2).let { android.graphics.Color.red(it) > 220 && android.graphics.Color.green(it) < 90 } })
    }

    @Test
    fun the_size_of_a_clip() {
        assertEquals(listOf(1280 to 720, 720 to 1280, 640 to 360, 720 to 720, 1280 to 548), listOf(clipSize(3840, 2160), clipSize(1080, 1920), clipSize(640, 360), clipSize(1080, 1080), clipSize(1920, 822)))
    }
}
