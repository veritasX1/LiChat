package io.github.veritasx1.lichat

import androidx.compose.ui.unit.dp
import androidx.compose.ui.layout.findRootCoordinates
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.requiredHeight
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.foundation.clickable
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.swipe
import androidx.compose.ui.test.click
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInputSelection
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performImeAction
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.assertIsFocused
import androidx.compose.ui.test.assertTextEquals
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.assertIsOff
import androidx.compose.ui.test.assertIsOn
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.ui.AttachmentActions
import io.github.veritasx1.lichat.ui.ChatList
import io.github.veritasx1.lichat.ui.ChatScreen
import io.github.veritasx1.lichat.ui.Details
import io.github.veritasx1.lichat.ui.Explain
import io.github.veritasx1.lichat.ui.LocalPalette
import io.github.veritasx1.lichat.ui.NewMessage
import io.github.veritasx1.lichat.ui.Palette
import io.github.veritasx1.lichat.ui.SettingsScreen
import io.github.veritasx1.lichat.ui.SetupScreen
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.nio.file.Files

/** Pictures of every screen (iOS 18 Messages), light and dark: ./gradlew recordRoborazziDebug -Pshots=/folder */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class ScreensShotTest {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("lichat.shots")
    private lateinit var server: Process
    private val root: File = Files.createTempDirectory("lichat-shots").toFile()
    private val repo = File(System.getProperty("lichat.server")).parentFile
    private lateinit var erika: Account
    private lateinit var cid: String
    private lateinit var group: String
    private lateinit var bernd: Account

    @Before
    fun conversations() {
        io.github.veritasx1.lichat.ui.TypingAnimation.running = false
        val script = """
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
print(httpd.server_port, *[app.store.create_invite() for _ in range(4)], flush=True)
httpd.serve_forever()
"""
        server = ProcessBuilder("python3", "-c", script).redirectErrorStream(true).start()
        val first = server.inputStream.bufferedReader().readLine().split(" ")
        val url = "http://127.0.0.1:${first[0]}"
        fun person(name: String, invite: String) = File(root, name).let { Account.register(it, url, invite, name) { KeyVault.Plain.create(it) } }
        erika = person("erika", first[1]); bernd = person("bernd", first[2]); val erna = person("erna", first[3])
        cid = bernd.start(listOf("erika"))
        bernd.send(cid, "Hallo! Kommst du Samstag zum Grillen?")
        erika.fetch()
        erika.send(cid, "Ja, gern! Ich bringe Kartoffelsalat mit.")
        bernd.fetch()
        bernd.fetch()
        val salad = bernd.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }.getString("mid")
        bernd.send(cid, "Super, bis dann 🙂", replyTo = salad)
        bernd.react(cid, salad, "❤️")
        bernd.sendAttachment(cid, ByteArray(48_000), "Einladung.pdf", "application/pdf", "datei")
        bernd.sendAttachment(cid, byteArrayOf(0), "Sprachnachricht.m4a", "audio/mp4", "sprache", durationS = 7.0)
        val picture = android.graphics.Bitmap.createBitmap(1200, 900, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xFF4FA36B.toInt()) }
        val raw = java.io.ByteArrayOutputStream().also { picture.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
        val (jpeg, preview) = io.github.veritasx1.lichat.core.Pictures.photo(raw)
        bernd.sendAttachment(cid, jpeg, "garten.jpg", "image/jpeg", "bild", preview = preview)
        erika.fetch()
        group = erika.start(listOf("bernd", "erna"), "Grillabend")
        erika.send(group, "Wer bringt Getränke mit?")
        erna.fetch(); erna.send(group, "Ich nehme Apfelschorle mit")
        erika.fetch()
    }

    @After
    fun stop() {
        server.destroy()
        root.deleteRecursively()
    }

    private fun shot(name: String, dark: Boolean = false, content: @androidx.compose.runtime.Composable () -> Unit) {
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(dark)) { content() } }
        compose.waitForIdle()
        if (out != null) captureScreenRoboImage("$out/$name.png")
    }

    /** Michelle 27.12.: „Zurück“ over the open message menu closed the whole conversation. One step at a time. */
    @Test
    fun backClosesTheMenuFirst() {
        var page: Page by androidx.compose.runtime.mutableStateOf(Page.Chat(cid))
        var back: androidx.activity.OnBackPressedDispatcher? = null
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) {
            back = androidx.activity.compose.LocalOnBackPressedDispatcherOwner.current!!.onBackPressedDispatcher
            Navigation(page, onBack = { page = it }) { p -> if (p is Page.Chat) ChatScreen(erika, p.cid, 0, null, {}, {}, { _, _ -> }) }
        } }
        fun menu() = compose.onAllNodesWithContentDescription("Menü schließen").fetchSemanticsNodes().size
        fun emoji() = compose.onAllNodesWithContentDescription("Anderes Emoji").fetchSemanticsNodes().size
        fun goBack() { compose.runOnUiThread { back!!.onBackPressed() }; compose.waitForIdle() }
        val text = "Ja, gern! Ich bringe Kartoffelsalat mit."
        compose.waitForIdle()
        compose.onAllNodesWithText(text)[0].performTouchInput { longClick() }
        compose.waitForIdle()
        assertEquals(1, menu())
        compose.onNodeWithContentDescription("Anderes Emoji").performClick()
        compose.waitForIdle()
        assertEquals("die Emoji-Auswahl ist offen", 0, emoji())
        goBack()
        assertEquals("zurück im Menü", 1, emoji())
        assertEquals(Page.Chat(cid), page)
        goBack()
        assertEquals("das Menü ist zu", 0, menu())
        assertEquals("das Gespräch bleibt", Page.Chat(cid), page)
        goBack()
        assertEquals(Page.List, page)
    }

    @Test
    fun list() = shot("1-liste") { ChatList(erika, 0, mapOf(group to 1), null, false, {}, {}, {}, {}) }

    /** f7ee5e73: the empty list says what to do next, an empty search does not. */
    @Test
    fun emptyListSaysWhatNext() {
        val next = "Tipp oben rechts auf den Stift, um jemandem zu schreiben."
        shot("1f-leer") { ChatList(null, 0, emptyMap(), null, true, {}, {}, {}, {}) }
        compose.onNodeWithText("Noch keine Gespräche").assertExists(); compose.onNodeWithText(next).assertExists()
        compose.onNodeWithContentDescription("Suchen").performTextInput("gibt es nicht")
        compose.onNodeWithText("Nichts gefunden").assertExists(); compose.onNodeWithText(next).assertDoesNotExist()
    }

    /** f003: a conversation with something begun shows „Entwurf:“ and the text instead of the last message. */
    @Test
    fun draftInList() {
        erika.setDraft(cid, "Bringst du Senf mit")
        try {
            shot("1c-entwurf") { ChatList(erika, 0, emptyMap(), null, false, {}, {}, {}, {}) }
            compose.onNodeWithText("Entwurf: Bringst du Senf mit").assertExists()
        } finally { erika.setDraft(cid, "") }
    }

    /** e1a70e45: where LiChat waits for a decision the list shows it. */
    @Test
    fun warnedInList() {
        val chat = erika.chat(group)
        chat.put("fremd", org.json.JSONObject().put("AAAA", org.json.JSONObject().put("name", "erna").put("von", "bernd").put("art", "angehalten")))
        try {
            shot("1d-warnzeichen") { ChatList(erika, 0, emptyMap(), null, true, {}, {}, {}, {}) }
            compose.onNodeWithContentDescription(io.github.veritasx1.lichat.ui.WARNS, useUnmergedTree = true).assertExists()
        } finally { chat.remove("fremd") }
    }

    /** Michelle 24e8f89c: notifications refused – said plainly in the list and in the settings. */
    /** Something has to be decided in the conversation first: what it is and the ways out, above the input. */
    @Test
    fun devicesToDecide() {
        val chat = erika.chat(group)
        chat.put("fremd", org.json.JSONObject().put("AAAA", org.json.JSONObject().put("name", "erna").put("von", "bernd").put("art", "angehalten")))
        var asked = 0
        val decide = { step: (Account) -> Unit -> asked++; step(erika) }
        try {
            shot("3p-geraet-angehalten", dark = true) { ChatScreen(erika, group, 0, null, {}, {}, { _, _ -> }, decide = decide) }
            compose.onNodeWithText("LiChat sendet hier nichts, bis du entscheidest.", substring = true).assertExists()
            compose.onNodeWithText("bernd entfernen").assertExists()
            compose.onNodeWithText("Trotzdem senden …").performClick(); assertEquals("asked once more", 0, asked)
            compose.onNodeWithText("liest dann alles mit", substring = true).assertExists(); if (out != null) captureScreenRoboImage("$out/3p-trotzdem.png")
            compose.onNodeWithText("Abbrechen").performClick(); compose.onNodeWithText("Trotzdem senden …").performClick()
            compose.onNodeWithText("Trotzdem senden").performClick()
            assertEquals(1, asked); assertEquals(null, erika.lists.question(group))
        } finally { chat.remove("fremd") }
    }

    /** dfdb8f18: all of them are named, also in large type; the ways out wrap. */
    @Test
    fun severalDevicesToDecide() {
        val chat = erika.chat(group); val now = androidx.compose.runtime.mutableStateOf(0)
        fun of(name: String, by: Any) = org.json.JSONObject().put("name", name).put("von", by).put("art", "angehalten")
        val strange = org.json.JSONObject().put("AAAA", of("erna", "bernd")).put("BBBB", of("max.mustermann", "moritz")).put("CCCC", of("erna", org.json.JSONObject.NULL))
        chat.put("fremd", strange)
        val size = androidx.compose.runtime.mutableStateOf(1f)
        try {
            shot("3v-mehrere-geraete") {
                val d = androidx.compose.ui.platform.LocalDensity.current
                androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(d.density, size.value)) {
                    ChatScreen(erika, group, now.value, null, {}, {}, { _, _ -> }, decide = { it(erika) }) }
            }
            for (button in listOf("1 Gerät entfernen", "bernd entfernen", "moritz entfernen", "Trotzdem senden …")) compose.onNodeWithText(button).assertExists()
            compose.onNodeWithText("Trotzdem senden …").performClick()
            compose.onNodeWithText("Diese 3 Geräte lesen dann alles mit", substring = true).assertExists(); if (out != null) captureScreenRoboImage("$out/3v-rueckfrage.png")
            // one more meanwhile: asked anew, with all of them
            strange.put("DDDD", of("karla", "bernd")); now.value++; compose.waitForIdle()
            compose.onNodeWithText("In diesem Gespräch sind 4 nicht bestätigte Geräte", substring = true).assertExists()
            size.value = 2f; compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/3v-grosse-schrift.png")
            compose.onNodeWithText("Trotzdem senden …").assertExists()
        } finally { chat.remove("fremd") }
    }

    /** 7036b45e: the button that agrees lies where the one that asks was. A double tap agrees to nothing, one after reading does. */
    @Test
    fun tappingTwiceAgreesToNothing() {
        val chat = erika.chat(group); var agreed = 0
        try {
            chat.put("fremd", org.json.JSONObject().put("AAAA", org.json.JSONObject().put("name", "erna").put("von", "bernd").put("art", "angehalten")))
            val asked = androidx.compose.runtime.mutableStateOf(erika.lists.question(group)!!)
            shot("3w-doppeltipp") { androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier.fillMaxSize(), contentAlignment = androidx.compose.ui.Alignment.BottomCenter) {
                io.github.veritasx1.lichat.ui.Geraetefrage(erika, group, asked.value, { agreed++ }, {}) } }
            fun twice(ask: String, yes: String) {
                agreed = 0; compose.waitForIdle()
                val spot = compose.onNodeWithText(ask).fetchSemanticsNode().boundsInRoot.center
                fun tap() = compose.onRoot().performTouchInput { click(spot) }
                compose.mainClock.autoAdvance = false
                tap(); compose.mainClock.advanceTimeBy(150)
                assertTrue("same place", compose.onNodeWithText(yes).fetchSemanticsNode().boundsInRoot.contains(spot))
                for (n in 1..5) { tap(); compose.mainClock.advanceTimeBy(300); assertEquals("$yes, tap $n", 0, agreed) }
                compose.mainClock.advanceTimeBy(600); tap(); compose.mainClock.advanceTimeBy(100); assertEquals(yes, 1, agreed)
                compose.mainClock.autoAdvance = true
            }
            twice("Trotzdem senden …", "Trotzdem senden")
            chat.remove("fremd"); erika.profiles.put("listen_streit", org.json.JSONObject().put("erna", 1))
            asked.value = erika.lists.question(group)!!
            twice("Neu bestätigen …", "Neu bestätigen")
        } finally { chat.remove("fremd"); erika.profiles.remove("listen_streit") }
    }

    /** ae9eb299: after „Abbrechen“ a button that takes somebody out lies in its place, and after taking one out the next name moves up. */
    @Test
    fun tappingTwiceTakesNobodyOut() {
        val chat = erika.chat(group); var done = 0
        fun strange(vararg by: String) = org.json.JSONObject().apply { by.forEachIndexed { i, who -> put("AAA$i", org.json.JSONObject().put("name", "erna").put("von", who).put("art", "angehalten")) } }
        try {
            chat.put("fremd", strange("mo")); val asked = androidx.compose.runtime.mutableStateOf(erika.lists.question(group)!!); var then: io.github.veritasx1.lichat.core.DeviceLists.Question? = null
            shot("3x-abbrechen-doppelt") { androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier.fillMaxSize(), contentAlignment = androidx.compose.ui.Alignment.BottomCenter) {
                io.github.veritasx1.lichat.ui.Geraetefrage(erika, group, asked.value, { done++; then?.let { asked.value = it } }, {}) } }
            fun spot(text: String) = compose.onNodeWithText(text).fetchSemanticsNode().boundsInRoot
            fun tap(at: Offset) = compose.onRoot().performTouchInput { click(at) }
            compose.onNodeWithText("Trotzdem senden …").performClick(); compose.waitForIdle()
            val cancel = spot("Abbrechen"); compose.mainClock.autoAdvance = false
            tap(cancel.center); compose.mainClock.advanceTimeBy(150)
            val now = listOf("1 Gerät entfernen", "Gerät entfernen", "mo entfernen").filter { compose.onAllNodesWithText(it).fetchSemanticsNodes().isNotEmpty() }.map { spot(it) }
            val at = now.map { it.intersect(cancel) }.first { it.width > 0 && it.height > 0 }.center          // both buttons are there, one after the other
            tap(at); compose.mainClock.advanceTimeBy(200); tap(at); compose.mainClock.advanceTimeBy(200); assertEquals("nobody is out", 0, done)
            compose.mainClock.advanceTimeBy(600); tap(at); compose.mainClock.advanceTimeBy(100); assertEquals("meant", 1, done)
            compose.mainClock.autoAdvance = true; compose.waitForIdle()
            // two in question: the second tap must not meet the next one
            chat.put("fremd", strange("mo", "li")); val both = erika.lists.question(group)!!
            chat.put("fremd", strange("li")); then = erika.lists.question(group)!!
            done = 0; asked.value = both; compose.waitForIdle(); val out = spot("mo entfernen").center; compose.mainClock.autoAdvance = false
            tap(out); compose.mainClock.advanceTimeBy(150); tap(out); compose.mainClock.advanceTimeBy(200); assertEquals(1, done)
            compose.mainClock.autoAdvance = true
        } finally { chat.remove("fremd") }
    }

    @Test
    fun aDeviceThatWasThereBefore() {
        erika.chat(group).put("fremd", org.json.JSONObject().put("AAAA", org.json.JSONObject().put("name", "erna").put("von", org.json.JSONObject.NULL).put("art", "angehalten")))
        val said = io.github.veritasx1.lichat.core.insideText(erika.display("erna"))
        erika.lists.say(group, said, ask = true)
        val problem = androidx.compose.runtime.mutableStateOf<String?>(said)
        shot("3s-geraet-war-da") { ChatScreen(erika, group, 0, problem.value, {}, {}, { _, _ -> }) }
        compose.onAllNodesWithText(said).assertCountEquals(1)          // the bar only: no red line, no grey one
        problem.value = "Nicht gesendet, keine Verbindung"
        compose.waitForIdle()
        if (out != null) captureScreenRoboImage("$out/3u-anderer-fehler.png")
        compose.onNodeWithText("Nicht gesendet, keine Verbindung").assertExists()
        compose.onNodeWithText("Gerät entfernen").assertExists()
        compose.onNodeWithText("Trotzdem senden …").assertExists()
        erika.chat(group).remove("fremd")
        erika.chat(group).getJSONArray("messages").let { it.remove(it.length() - 1) }
    }

    @Test
    fun aConversationLeftBehind() {
        var to = ""
        val question = io.github.veritasx1.lichat.core.DeviceLists.Question(false, "erna", null, io.github.veritasx1.lichat.core.aloneText("erna"), true)
        shot("3t-alte-unterhaltung") { io.github.veritasx1.lichat.ui.Geraetefrage(erika, cid, question, {}, { to = it }) }
        compose.onNodeWithText("Neues Gespräch").performClick()
        assertEquals("erna", to)
    }

    @Test
    fun devicesAreOthers() {
        erika.profiles.put("listen_streit", org.json.JSONObject().put("erna", 1))
        var asked = 0
        shot("3q-geraete-andere") { ChatScreen(erika, group, 0, null, {}, {}, { _, _ -> }, decide = { asked++ }) }
        compose.onNodeWithText("Neu bestätigen …").performClick()
        compose.waitForIdle()
        if (out != null) captureScreenRoboImage("$out/3r-geraete-frage.png")
        assertEquals("erst die Rückfrage", 0, asked)
        compose.onNodeWithText("Frag erna vorher selbst", substring = true).assertExists()
        compose.onNodeWithText("Neu bestätigen").performClick()
        assertEquals(1, asked)
        erika.profiles.remove("listen_streit")
    }

    @Test
    fun notificationsOff() {
        shot("1b-mitteilungen-aus") { ChatList(erika, 0, emptyMap(), null, true, {}, {}, {}, {}, notifying = false) }
        compose.onNodeWithText("Mitteilungen sind aus", substring = true).assertExists()
    }

    /** 0dfe02d9: only the own user name, typed, opens the way. */
    @Test
    fun deleteAccount() {
        var opened = 0; var yes = 0; var card by androidx.compose.runtime.mutableStateOf(false)
        shot("6n-konto-loeschen") {
            if (!card) SettingsScreen(erika, false, true, {}, {}, {}, {}, onDelete = { opened++ })
            else io.github.veritasx1.lichat.ui.DeleteAccountCard("erika", true, true, false, null, {}) { yes++ }
        }
        compose.onNodeWithText("Account löschen …").performScrollTo().performClick(); org.junit.Assert.assertEquals(1, opened)
        if (out != null) captureScreenRoboImage("$out/6n-konto-zeile.png")
        card = true; compose.waitForIdle()
        if (out != null) captureScreenRoboImage("$out/6n-konto-karte.png")
        compose.onNodeWithText("Endgültig löschen").performClick(); org.junit.Assert.assertEquals(0, yes)
        val field = compose.onNodeWithContentDescription("Benutzername zur Bestätigung")
        field.performTextInput(erika.username.dropLast(1)); compose.onNodeWithText("Endgültig löschen").performClick(); org.junit.Assert.assertEquals(0, yes)
        field.performTextInput(erika.username.takeLast(1)); compose.onNodeWithText("Endgültig löschen").performClick(); org.junit.Assert.assertEquals(1, yes)
    }

    @Test
    fun notificationsOffSettings() {
        shot("6b-einstellungen-mitteilungen-aus") { SettingsScreen(erika, false, true, {}, {}, {}, {}, notifying = false) }
        compose.onNodeWithText("Android zeigt für LiChat keine Mitteilungen", substring = true).assertExists()
    }

    /** Card 884f7c8a / 0c01f599: Bernd types – „•••“ at the very bottom, in view (the list is anchored at its end). */
    /** d54175ed: in a group „@“ suggests the members, a tap writes „@name “. */
    @Test
    fun mentionSuggestions() {
        var sent = ""
        shot("3b-erwaehnen") { ChatScreen(erika, group, 0, null, {}, {}, { text, _ -> sent = text }) }
        compose.onNode(androidx.compose.ui.test.hasSetTextAction()).performTextInput("Danke @er")
        compose.onNode(androidx.compose.ui.test.hasContentDescription("erna erwähnen")).performClick()
        compose.onNode(androidx.compose.ui.test.hasSetTextAction().and(androidx.compose.ui.test.hasText("Danke @erna "))).assertExists()
    }

    /** 4ceca163: „Bearbeitet“ under a corrected bubble (a tap shows the earlier versions), a grey line for one called back,
     *  „Bearbeiten“ and „Senden widerrufen“ in the menu of a fresh message of mine. */
    @Test
    fun editedAndUnsent() {
        erika.send(cid, "Ich bringe Kartoffelsalat")
        val list = erika.chat(cid).getJSONArray("messages")
        val salad = list.getJSONObject(list.length() - 1)
        erika.edit(cid, salad.getString("mid"), "Ich bringe Nudelsalat")
        erika.send(cid, "Ups")
        erika.unsend(cid, list.getJSONObject(list.length() - 1).getString("mid"))
        shot("2h-bearbeitet") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }
        compose.onNodeWithText("Du hast eine Nachricht zurückgezogen.").assertExists()
        compose.onNodeWithText("Bearbeitet").performClick()
        compose.onNodeWithText("Ich bringe Kartoffelsalat").assertExists()
        compose.onNodeWithText("Ich bringe Nudelsalat").performTouchInput { longClick() }
        compose.onNodeWithText("Bearbeiten").assertExists()
        compose.onNodeWithText("Nachricht zurückziehen").assertExists()
    }

    /** „+“ (20eb5cc5): our own emoji picker – a German word finds it, a tap is the reaction; categories too. */
    @Test
    fun anyEmoji() {
        var reacted = ""
        val m = erika.chat(cid).getJSONArray("messages").getJSONObject(1)
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) { io.github.veritasx1.lichat.ui.MessageMenu(m, erika, true, null, {}, { reacted = it }, {}, {}, {}) } }
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Anderes Emoji")).performClick()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Emoji suchen")).performTextInput("einhorn")
        compose.waitForIdle()
        if (out != null) captureScreenRoboImage("$out/2g-emoji-suche.png")
        compose.onNodeWithText("🦄").performClick()
        org.junit.Assert.assertEquals("🦄", reacted)
    }

    @Test
    fun emojiCategories() {
        var reacted = ""
        shot("2g-emoji") { io.github.veritasx1.lichat.ui.EmojiPicker({ reacted = it }) }
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Tiere & Natur")).performClick()
        compose.onAllNodesWithText("🐶").fetchSemanticsNodes().size.let { org.junit.Assert.assertEquals(2, it) }   // tab + grid
        compose.onAllNodesWithText("🐶")[1].performClick()
        org.junit.Assert.assertEquals("🐶", reacted)
    }

    /** 864041bf: a voice message paused at 1 of 4 s – ▶ again, the wave a quarter full, 0:03 left. */
    @Test
    fun voicePaused() {
        val info = org.json.JSONObject().put("id", "v1").put("art", "sprache").put("dauer", 4.0).put("name", "Sprachnachricht.m4a")
        shot("2k-sprache") {
            io.github.veritasx1.lichat.ui.AttachmentBubble(info, true, playing = true, paused = true, progress = { 1000 to 4000 }) {}
        }
        compose.onNodeWithText("0:03").assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Abgespielt 25 Prozent")).assertExists()
    }

    /** cf647f61 + 2fcc3eef: my photo going up (ring with ×, 40 %), a received photo with its caption under it, and two photos
     *  waiting above the input (one pixelated) with × and the send button already there. */
    @Test
    fun photoUploadCaptionStaged() {
        val picture = android.graphics.Bitmap.createBitmap(1200, 900, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xFF4FA36B.toInt()) }
        val raw = java.io.ByteArrayOutputStream().also { picture.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
        val (jpeg, preview) = io.github.veritasx1.lichat.core.Pictures.photo(raw)
        val info = org.json.JSONObject().put("id", "p1").put("art", "bild").put("vorschau", java.util.Base64.getEncoder().encodeToString(preview))
        val mine = org.json.JSONObject().put("from", "erika").put("text", "").put("mid", "m1").put("anhang", info)
        val theirs = org.json.JSONObject().put("from", "bernd").put("text", "Der Garten im Oktober 🍂").put("mid", "m2")
            .put("anhang", org.json.JSONObject(info.toString()).put("id", "p2"))
        val staged = listOf(io.github.veritasx1.lichat.ui.Staged(android.net.Uri.EMPTY, jpeg),
            io.github.veritasx1.lichat.ui.Staged(android.net.Uri.EMPTY, jpeg, secret = true))
        shot("2l-foto-hochladen-bildunterschrift-eingabe") {
            androidx.compose.foundation.layout.Column(androidx.compose.ui.Modifier.background(io.github.veritasx1.lichat.ui.palette().background)) {
                io.github.veritasx1.lichat.ui.Bubble(mine, true, actions = io.github.veritasx1.lichat.ui.AttachmentActions(uploading = { 0.4f }))
                io.github.veritasx1.lichat.ui.Bubble(theirs, false)
                io.github.veritasx1.lichat.ui.InputBar({}, io.github.veritasx1.lichat.ui.AttachmentActions(staged = staged))
            }
        }
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Wird gesendet, 40 Prozent – zum Abbrechen antippen")).assertExists()
        compose.onNodeWithText("Der Garten im Oktober 🍂").assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Foto 2 entfernen")).assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Senden")).assertExists()
        compose.onNodeWithText("Text zum Foto").assertExists()
    }

    /** 5749ebd0: two photos side by side, three as one large and two small, five as a stack with „1 / 5“. */
    @Test
    fun albumCollageAndStack() {
        fun photos(count: Int) = (1..count).map { nr ->
            val picture = android.graphics.Bitmap.createBitmap(600, 450, android.graphics.Bitmap.Config.ARGB_8888)
                .apply { eraseColor(listOf(0xFF4FA36B, 0xFFE2A33B, 0xFF3B7BE2, 0xFFD9534F, 0xFF8E6BD9)[nr - 1].toInt()) }
            val raw = java.io.ByteArrayOutputStream().also { picture.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
            val preview = io.github.veritasx1.lichat.core.Pictures.photo(raw).second
            org.json.JSONObject().put("mid", "a$count-$nr").put("from", "bernd").put("anhang", org.json.JSONObject().put("id", "p$count-$nr").put("art", "bild")
                .put("vorschau", java.util.Base64.getEncoder().encodeToString(preview)))
        }
        shot("2m-album-collage-stapel") {
            androidx.compose.foundation.layout.Column(androidx.compose.ui.Modifier.background(io.github.veritasx1.lichat.ui.palette().background),
                verticalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(androidx.compose.ui.unit.Dp(12f))) {
                io.github.veritasx1.lichat.ui.AlbumBubble(photos(2), null, {}, { null }, {})
                io.github.veritasx1.lichat.ui.AlbumBubble(photos(3), null, {}, { null }, {})
                io.github.veritasx1.lichat.ui.AlbumBubble(photos(5), null, {}, { null }, {})
            }
        }
        compose.onNodeWithText("1 / 5").assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("3 Fotos")).assertExists()
    }

    /** 18cfe3d2: a wrapped message's bubble is only as wide as its longest line – no blue space on the right; links tappable. */
    @Test
    fun wrappedBubbleIsTight() {
        erika.send(cid, "für Gruppen wie du\nvorgeschlagen hast")
        erika.send(cid, "Mehr auf www.lisoftware.de")
        shot("2j-umbruch") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }
        val bubble = compose.onNodeWithText("für Gruppen wie du\nvorgeschlagen hast").fetchSemanticsNode().boundsInRoot
        org.junit.Assert.assertTrue("schmal: ${bubble.width}", bubble.width < 220f * 3)
        val link = compose.onNodeWithText("Mehr auf www.lisoftware.de").fetchSemanticsNode()
        val text = link.config[androidx.compose.ui.semantics.SemanticsProperties.Text].first()
        org.junit.Assert.assertEquals("https://www.lisoftware.de",
            (text.getLinkAnnotations(0, text.length).single().item as androidx.compose.ui.text.LinkAnnotation.Url).url)
    }

    /** 20eb5cc5: a long message lifted for its menu is cut to six lines, the original hidden. */
    @Test
    fun longBubbleLifted() {
        erika.send(cid, (1..40).joinToString(" ") { "Zeile $it mit etwas mehr Text damit sie umbricht" })
        val list = erika.chat(cid).getJSONArray("messages")
        val long = list.getJSONObject(list.length() - 1).getString("text")
        shot("2i-lang") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }
        compose.onNodeWithText(long).performTouchInput { longClick(androidx.compose.ui.geometry.Offset(centerX, bottom - 60f)) }   // taller than the screen
        compose.waitForIdle()
        if (out != null) captureScreenRoboImage("$out/2i-lang-menue.png")
        // The lifted text sits inside the menu's merged node – the unmerged tree shows each text alone.
        val lifted = compose.onAllNodesWithText(long, useUnmergedTree = true).fetchSemanticsNodes().map { it.boundsInRoot }.minBy { it.height }
        org.junit.Assert.assertTrue("höchstens ~6 Zeilen: ${lifted.height}", lifted.height < 6.5f * 22 * 3)
        compose.onNodeWithText("Antworten").assertExists()
    }

    /** Archiv: out of the list, a line leads there; the search finds what is archived and what is pinned. */
    @Test
    fun archive() {
        val name = erika.title(cid)
        erika.pin(cid, true); erika.archive(cid, true)
        org.junit.Assert.assertEquals(emptyList<String>(), erika.pinned()); org.junit.Assert.assertFalse(cid in erika.filtered()); org.junit.Assert.assertEquals(listOf(cid), erika.filtered("archiviert"))
        var action = ""
        shot("1e-archiv-zeile") { ChatList(erika, 0, emptyMap(), null, true, {}, {}, {}, {}, onAction = { _, a -> action = a }) }
        compose.onNodeWithText(name).assertDoesNotExist()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Suchen")).performTextInput(name); compose.onAllNodesWithText(name)[1].assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Suchen")).performTextClearance()
        compose.onNodeWithText("Archiviert").performClick()
        compose.onNodeWithText(name).performTouchInput { longClick() }
        compose.onNodeWithText("Anheften").assertDoesNotExist(); compose.onNodeWithText("Aus dem Archiv holen").performClick()
        org.junit.Assert.assertEquals("ausarchiv", action)
        erika.archive(cid, false); erika.pin(cid, true)
    }

    @Test
    fun archiveOpen() {
        erika.archive(cid, true)
        shot("1f-archiv") { ChatList(erika, 0, emptyMap(), null, true, {}, {}, {}, {}) }
        compose.onNodeWithText("Archiviert").performClick(); compose.onNodeWithText("Hier bleiben Gespräche", substring = true).assertExists()
        compose.onNodeWithText("Einstellungen").assertDoesNotExist(); compose.onNodeWithText("Nachrichten").performClick()
        compose.onNodeWithText("Hier bleiben Gespräche", substring = true).assertDoesNotExist(); compose.onNodeWithText("Einstellungen").assertExists()
    }

    @Test
    fun tonesForOne() {
        var got: String? = "nichts"
        shot("6f-toene") { io.github.veritasx1.lichat.ui.ToneScreen("Mitteilungston", "Info", "kiesel", "zweiklang", { got = it }, {}) }
        compose.onNodeWithText("Glocke").assertDoesNotExist(); compose.onNodeWithContentDescription("„Ton des Handys“ anhören").performClick(); org.junit.Assert.assertEquals("nichts", got)          // only heard, not chosen
        org.junit.Assert.assertTrue(compose.onAllNodesWithContentDescription("„Keiner“ anhören").fetchSemanticsNodes().isEmpty()); compose.onNodeWithText("Standard").performClick(); org.junit.Assert.assertEquals(null, got)
        compose.onNodeWithText("Keiner").performClick(); org.junit.Assert.assertEquals("keiner", got)
    }

    // f164: the backup (ui/SicherungView.kt)
    private fun backups(state: io.github.veritasx1.lichat.ui.BackupState, did: (String) -> Unit = {}): @androidx.compose.runtime.Composable () -> Unit = {
        io.github.veritasx1.lichat.ui.BackupScreen(state, { did("back") }, { did("code") }, { did("forget") }, { did("folder") }, { did("now") }, { did("anhaenge $it") }, { did("off") }, { did("file") }, { did("add $it") })
    }

    @Test
    fun backupOff() {
        var got = ""
        shot("6g-sicherung-aus", content = backups(io.github.veritasx1.lichat.ui.BackupState()) { got = it })
        compose.onNodeWithText("Sicherung einrichten …").performClick(); org.junit.Assert.assertEquals("code", got)
        compose.onNodeWithText("Jetzt sichern").assertDoesNotExist()
    }

    @Test
    fun backupOn() {
        var got = ""
        shot("6h-sicherung-an", content = backups(io.github.veritasx1.lichat.ui.BackupState(true, "Sicherungen", "heute, 14:03", "48,2 MB", done = "Die Sicherung ist fertig.", without = 3)) { got = it })
        compose.onNodeWithText("Ausschalten").performScrollTo().performClick(); org.junit.Assert.assertEquals("", got)
        compose.onNodeWithText("Wirklich ausschalten?").performClick(); org.junit.Assert.assertEquals("off", got)
    }

    @Test
    fun backupLate() = shot("6i-sicherung-spaet", dark = true, content = backups(io.github.veritasx1.lichat.ui.BackupState(true, null, "24.12., 20:15", "48,2 MB", late = true, problem = "Der Ordner für die Sicherung ist nicht da")))

    @Test
    fun backupWriting() = shot("6j-sicherung-laeuft", content = backups(io.github.veritasx1.lichat.ui.BackupState(true, "Sicherungen", "gestern, 9:12", "48,2 MB", writing = true, progress = 0.4f)))

    @Test
    fun backupCode() {
        var got = ""
        shot("6k-sicherung-code") { io.github.veritasx1.lichat.ui.NewCode("482910573628104957361205847391", 1, {}) { got = "folder" } }
        compose.onNodeWithText("Tipp die zweite und die letzte Fünfergruppe", substring = true).assertExists()
        compose.onNodeWithText("Ordner wählen").performScrollTo().performClick(); org.junit.Assert.assertEquals("", got)
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Diese zehn Ziffern")).performTextInput("5736247391")
        compose.onNodeWithText("Das stimmt nicht überein.").assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Diese zehn Ziffern")).performTextClearance()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Diese zehn Ziffern")).performTextInput("0573647391")
        compose.onNodeWithText("Ordner wählen").performScrollTo().performClick(); org.junit.Assert.assertEquals("folder", got)
    }

    @Test
    fun restoring() {
        var got = ""
        shot("0d-aus-einer-sicherung") { io.github.veritasx1.lichat.ui.RestoreScreen("LiChat 2026-12-28 14.03.11.lichatsicherung", false, 0f, null, {}, {}, { got = it }) }
        val field = compose.onNode(androidx.compose.ui.test.hasContentDescription("Sicherungscode, 30 Ziffern"))
        for (part in listOf("48291 05736", "28104 95736", "12058 47391 99")) field.performTextInput(part)          // with spaces and too many
        compose.onNodeWithText("Wiederherstellen").performScrollTo().performClick()
        org.junit.Assert.assertEquals("482910573628104957361205847391", got)
    }

    /** 1f800b4f: whoever is blocked stands in the settings, with or without a conversation. */
    @Test
    fun blockedOnes() {
        var got = ""
        shot("6m-blockierte-oben") { SettingsScreen(erika, true, true, {}, {}, {}, {}, blocked = listOf("bernd", "erika.mustermann"), onUnblock = { got = it }) }
        compose.onAllNodesWithText("Nicht mehr blockieren")[1].performScrollTo(); compose.waitForIdle()
        if (out != null) captureScreenRoboImage("$out/6m-blockierte.png")
        compose.onAllNodesWithText("Nicht mehr blockieren")[1].performClick(); org.junit.Assert.assertEquals("erika.mustermann", got)
    }

    @Test
    fun waiting() {
        var got = ""
        erika.chat(cid).put("wartet", org.json.JSONArray(listOf("bernd")))
        shot("2x-wartet") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, onAnew = { got = it }) }
        compose.onNodeWithText("Dieses Gespräch wartet noch", substring = true).assertExists()
        compose.onNodeWithText("Neues Gespräch beginnen …").performClick(); org.junit.Assert.assertEquals("", got)
        compose.onNodeWithText("Beginnen").performClick(); org.junit.Assert.assertEquals(cid, got)
        erika.chat(cid).remove("wartet")
    }

    @Test
    fun missingDevicesCard() = shot("6m-geraet-abgemeldet") { io.github.veritasx1.lichat.ui.MissingDevicesCard(1, {}, {}) }

    @Test
    fun cameBackCard() = shot("6l-wiederhergestellt") { io.github.veritasx1.lichat.ui.CameBackCard("heute, 14:03", {}, {}) }

    /** 206118bf / 1f800b4f: pinned on top as big pictures; „Filter“ offers Messages' choices; long press offers the actions. */
    @Test
    fun pinnedAndFilter() {
        erika.pin(cid, true)
        var action = ""
        shot("1c-angeheftet") { ChatList(erika, 0, emptyMap(), null, true, {}, {}, {}, {}, onAction = { _, a -> action = a }) }
        compose.onNode(androidx.compose.ui.test.hasContentDescription("bernd, angeheftet", substring = true)).assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("bernd, angeheftet", substring = true)).performTouchInput { longClick() }
        compose.onNodeWithText("Nicht mehr anheften").performClick()
        org.junit.Assert.assertEquals("loesen", action)
        compose.onNodeWithText("Filter").performClick()
        compose.onNodeWithText("Zuletzt gelöscht").assertExists()
        compose.onNodeWithText("Ungelesen").performClick()
        compose.onNodeWithText("Ungelesen").assertExists()      // the title says which filter is on
    }

    /** f145: the setting with whom it does not work yet, the clock beside the title and at a bubble, and what an answer quoted once that is gone. */
    @Test
    fun vanishing() {
        var chosen = -1L
        shot("4v-verschwinden") { Details(erika, cid, 0, {}, {}, io.github.veritasx1.lichat.ui.GroupActions(vanish = { chosen = it })) }
        compose.onNodeWithText("Nachrichten automatisch löschen").performScrollTo().performClick(); compose.waitForIdle()
        compose.onNodeWithText("Schon Geschriebenes bleibt", substring = true).assertExists()
        compose.onNodeWithText("1 Woche").performClick(); org.junit.Assert.assertEquals(604_800L, chosen)
        compose.onAllNodesWithText("Fertig")[1].performClick(); compose.waitForIdle()
        compose.onNodeWithText("Schon Geschriebenes bleibt", substring = true).assertDoesNotExist()
    }

    @Test
    fun vanishingCard() = shot("4w-verschwinden-karte") { io.github.veritasx1.lichat.ui.VanishCard(86_400, listOf("Lena Mustermann", "Max Mustermann"), true, false, true, {}) {} }

    /** 8725fd42: what vanishes while one looks does not stay counted above. */
    @Test
    fun vanishingUnread() {
        val now = System.currentTimeMillis() / 1000; val list = erika.chat(cid).getJSONArray("messages"); val version = androidx.compose.runtime.mutableStateOf(1)
        erika.markRead(cid)
        for (i in 0 until 2) list.put(org.json.JSONObject().put("from", "bernd").put("text", "Kurz $i").put("at", now).put("mid", "$i".repeat(16)).put("frist", 60).put("weg_um", now + 60 + 60 * i))
        for (i in 0 until 40) list.put(org.json.JSONObject().put("from", "erika").put("text", "Zeile $i").put("at", now).put("mid", "e" + "%015d".format(i)))
        shot("2v-ungelesen") { ChatScreen(erika, cid, version.value, null, {}, {}, { _, _ -> }) }
        compose.onNodeWithText("↑ 2 ungelesene Nachrichten").assertExists()
        erika.vanishing.due(now + 61); version.value++; compose.waitForIdle(); compose.onNodeWithText("↑ 1 ungelesene Nachricht").assertExists()
        erika.vanishing.due(now + 121); version.value++; compose.waitForIdle(); compose.onNodeWithText("ungelesene", substring = true).assertDoesNotExist()
    }

    /** 0141d42e: a small phone on its side, the keyboard open – what is typed is seen whole, the head gives way and comes back. */
    @Test
    fun typedTextIsSeenWholeOnASmallPhone() {
        var root: android.view.View? = null; val font = androidx.compose.runtime.mutableStateOf(1f); val height = androidx.compose.runtime.mutableStateOf(360)
        compose.setContent {
            root = androidx.compose.ui.platform.LocalView.current; val d = androidx.compose.ui.platform.LocalDensity.current
            androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(d.density, font.value), LocalPalette provides Palette(false)) {
                androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier.height(height.value.dp)) { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }
            }
        }
        fun keyboard(high: Int) { compose.runOnIdle {
            val type = androidx.core.view.WindowInsetsCompat.Type.ime(); val px = (high * root!!.resources.displayMetrics.density).toInt()
            androidx.core.view.ViewCompat.dispatchApplyWindowInsets(root!!.parent as android.view.View, androidx.core.view.WindowInsetsCompat.Builder().setInsets(type, androidx.core.graphics.Insets.of(0, 0, 0, px)).setVisible(type, high > 0).build())
        }; compose.waitForIdle() }
        val field = compose.onNodeWithContentDescription("Nachricht")
        for (f in listOf(1f, 2f)) {
            font.value = f; keyboard(0); val free = field.fetchSemanticsNode().boundsInRoot.height
            compose.onNodeWithContentDescription("Zurück").assertExists()
            for (high in listOf(180, 220, 250)) {
                keyboard(high); val now = field.fetchSemanticsNode().boundsInRoot
                assertEquals("Schrift $f, Tastatur $high", free, now.height, 1f)
                assertTrue("unter der Tastatur", now.bottom <= with(compose.density) { (360 - high).dp.toPx() } + 1)
                if (f == 1f && high == 220) shot2("0141d42e-quer")
            }
        }
        keyboard(0); compose.onNodeWithContentDescription("Zurück").assertExists()
        height.value = 700; keyboard(300); compose.onNodeWithContentDescription("Zurück").assertExists()
    }

    private fun shot2(name: String) { if (out != null) captureScreenRoboImage("$out/$name.png") }

    /** a21214d5: landscape with the keyboard, the button to the first unread message is whole or not there. */
    @Test
    fun unreadButtonNeedsRoom() {
        val now = System.currentTimeMillis() / 1000; val list = erika.chat(cid).getJSONArray("messages")
        erika.markRead(cid)
        list.put(org.json.JSONObject().put("from", "bernd").put("text", "Kurz").put("at", now).put("mid", "0".repeat(16)))
        for (i in 0 until 40) list.put(org.json.JSONObject().put("from", "erika").put("text", "Zeile $i").put("at", now).put("mid", "e" + "%015d".format(i)))
        val height = androidx.compose.runtime.mutableStateOf(800); val font = androidx.compose.runtime.mutableStateOf(1f)
        compose.setContent {
            val d = androidx.compose.ui.platform.LocalDensity.current
            androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(d.density, font.value), LocalPalette provides Palette(false)) {
                androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier.requiredHeight(height.value.dp)) { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }
            }
        }
        var shown = 0; var gone = 0
        for (f in listOf(1f, 2f)) for (h in 800 downTo 100 step 20) {
            font.value = f; height.value = h; compose.waitForIdle()
            val found = compose.onAllNodesWithText("↑ 1 ungelesene Nachricht").fetchSemanticsNodes()
            if (found.isEmpty()) { gone++; continue }
            shown++
            val least = with(compose.density) { (14.dp.toPx() + 15.dp.toPx() * f) }
            assertTrue("Schrift $f, Höhe $h: ${found.single().boundsInRoot}", found.single().boundsInRoot.height >= least)
        }
        assertTrue("$shown gezeigt, $gone weg", shown > 10 && gone > 0)
    }

    @Test
    fun vanishingChat() {
        val now = System.currentTimeMillis() / 1000
        erika.vanishing.set(cid, 86_400)
        erika.send(cid, "Der Schlüssel liegt unter der Matte")
        val list = erika.chat(cid).getJSONArray("messages")
        list.put(org.json.JSONObject().put("from", "bernd").put("text", "Danke, bin gleich da").put("at", now).put("mid", "b".repeat(16)).put("frist", 86_400).put("weg_um", now + 7000)
            .put("antwort", org.json.JSONObject().put("mid", "c".repeat(16)).put("from", "erika").put("text", "").put("verschwindet", true)))
        shot("2v-verschwinden") { ChatScreen(erika, cid, 1, null, {}, {}, { _, _ -> }) }
        compose.onNodeWithText("Automatisch gelöscht", substring = true).assertExists()
        compose.onNodeWithText("noch 2 Stunden").assertExists()
    }

    @Test
    fun detailsReceiptsAndBlock() {
        var receipts: Boolean? = null; var blocked = ""
        shot("4b-info-einzeln") { Details(erika, cid, 0, {}, {}, io.github.veritasx1.lichat.ui.GroupActions(receipts = { receipts = it }, block = { p, _ -> blocked = p })) }
        compose.onNodeWithText("Lesebestätigungen senden").performScrollTo().performClick()
        org.junit.Assert.assertEquals(true, receipts)
        compose.onNodeWithText("bernd blockieren").performScrollTo().performClick()
        org.junit.Assert.assertEquals("bernd", blocked)
    }

    /** Olaf zu 8534fe11: the other's picture on top, a tap shows it big, „Bild ändern“ only for me, „Zurücksetzen“. */
    @Test
    fun detailsContactPicture() {
        var changed = ""; var reset = ""
        val jpeg = java.io.ByteArrayOutputStream().also {
            android.graphics.Bitmap.createBitmap(64, 64, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xFF3366CC.toInt()) }
                .compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
        erika.setContactPicture("bernd", jpeg)
        val actions = io.github.veritasx1.lichat.ui.GroupActions(contactPicture = { changed = it }, resetContactPicture = { reset = it })
        shot("4c-info-kontaktbild") { Details(erika, cid, 0, {}, {}, actions) }
        compose.onNodeWithText("Bild ändern").performClick()
        org.junit.Assert.assertEquals("bernd", changed)
        compose.onNodeWithText("Zurücksetzen").performClick()
        org.junit.Assert.assertEquals("bernd", reset)
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Bild")).performClick()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Schließen")).assertIsDisplayed()
        erika.setContactPicture("bernd", null)
    }

    private fun testJpeg(color: Int, w: Int = 400, h: Int = 300) = java.io.ByteArrayOutputStream().also { out ->
        android.graphics.Bitmap.createBitmap(w, h, android.graphics.Bitmap.Config.ARGB_8888).apply {
            eraseColor(color)
            android.graphics.Canvas(this).drawCircle(w / 2f, h / 2f, h / 3f, android.graphics.Paint().apply { this.color = 0xFFFFFFFF.toInt() })
        }.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, out) }.toByteArray()

    /** fe9f2029 + f9e3f055: a one-time picture shows no preview, a tap asks to open it; a secret one is pixelated until tapped. */
    @Test
    fun onceAndSecretBubbles() {
        val photo = testJpeg(0xFF3366CC.toInt())
        bernd.sendAttachment(cid, photo, "geheim.jpg", "image/jpeg", "bild", preview = photo, secret = true)
        bernd.sendAttachment(cid, photo, "einmal.jpg", "image/jpeg", "bild", once = true)
        erika.fetch()
        var opened = ""
        shot("2f-einmal-geheim") { ChatScreen(erika, cid, 1, null, {}, {}, { _, _ -> }, AttachmentActions(openOnce = { opened = it })) }
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Foto, nur einmal, Zum Ansehen antippen")).performClick()
        org.junit.Assert.assertTrue(opened.isNotEmpty())
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Verdecktes Foto, zum Aufdecken antippen")).performClick()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Verdecktes Foto, zum Aufdecken antippen")).assertDoesNotExist()
        // Michelle: covered again after a few seconds
        compose.mainClock.advanceTimeBy(11_000)
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Verdecktes Foto, zum Aufdecken antippen")).assertExists()
        io.github.veritasx1.lichat.ui.SecretShown.ids.clear()
    }

    /** 8cfc426b: who asks from another server; the card to ask somebody; their address typed under „Neue Nachricht“. */
    @Test
    fun requests() {
        val all = listOf("Erika Mustermann" to "erika.mustermann", "" to "max.mustermann").mapIndexed { i, (shown, name) ->
            io.github.veritasx1.lichat.core.Request("$i", "$name@example.org", shown, "", null, "", 1_798_300_000L + i) }
        val done = mutableListOf<String>()
        shot("5a-anfragen") { io.github.veritasx1.lichat.ui.RequestsScreen(all, false, null, {}, {}, { done += "an ${it.id}" }, { r, block -> done += "$block ${r.id}" },
            { address, block -> done += "$block $address" }) }
        compose.onNodeWithText("max.mustermann@example.org").assertExists()
        compose.onNodeWithText("max.mustermann").assertExists()
        compose.onAllNodesWithText("Annehmen")[0].performClick()
        compose.onAllNodesWithText("Löschen")[1].performClick()
        compose.onAllNodesWithText("Blockieren")[1].performClick()
        compose.onNodeWithText("Alle 2 von example.org löschen").performScrollTo().performClick()
        compose.onNodeWithText("Keine Anfragen mehr von example.org").performScrollTo().performClick()
        org.junit.Assert.assertEquals(listOf("an 0", "false 1", "true 1", "false example.org", "true example.org"), done)
    }

    @Test
    fun askingSomebody() {
        var typed = ""
        var yes = false
        shot("5b-anfrage-stellen") {
            androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier) {
                io.github.veritasx1.lichat.ui.NewMessage(null, {}, note = "Anfrage gesendet.", onAddress = { typed = it }) { _, _ -> }
                if (typed.isNotEmpty()) io.github.veritasx1.lichat.ui.AskCard(typed, { yes = true }, {})
            }
        }
        compose.onNodeWithText("Anfrage gesendet.").assertExists()
        compose.onNodeWithContentDescription("An").performTextInput("max@example.org")
        compose.onNodeWithText("An max@example.org schreiben").performClick()
        org.junit.Assert.assertEquals("max@example.org", typed)
    }

    /** 855f0079: a long press on what has a tap of its own – photo, one-time picture, file – opens the menu, not the viewer. */
    @Test
    fun longPressOnAnAttachment() {
        bernd.sendAttachment(cid, testJpeg(0xFF3366CC.toInt()), "einmal.jpg", "image/jpeg", "bild", once = true)
        bernd.fileNames = true
        bernd.sendAttachment(cid, ByteArray(4_000), "Packliste.pdf", "application/pdf", "datei")
        erika.fetch()
        var opened = 0
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) {
            ChatScreen(erika, cid, 1, null, {}, {}, { _, _ -> }, AttachmentActions(open = { opened++ }, openOnce = { opened++ })) } }
        for (label in listOf("Datei Packliste.pdf", "Foto, nur einmal, Zum Ansehen antippen", "Foto ohne Beschreibung")) {
            compose.onNodeWithContentDescription(label).performTouchInput { longClick() }
            compose.waitForIdle()
            compose.onNodeWithText("Antworten").assertExists(label)
            org.junit.Assert.assertEquals(label, 0, opened)
            compose.onNodeWithText("Antworten").performClick()
            compose.waitForIdle()
        }
        compose.onNodeWithContentDescription("Foto ohne Beschreibung").performClick()
        compose.waitForIdle()
        org.junit.Assert.assertEquals(1, opened)
    }

    /** Michelle (1.0.53): above the open menu there was the placeholder instead of the sticker. */
    @Test
    fun stickerAboveItsMenu() {
        bernd.sendAttachment(cid, testSticker(0xFF2979F2.toInt(), true), "sticker.webp", "image/webp", "sticker")
        erika.fetch()
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) {
            ChatScreen(erika, cid, 1, null, {}, {}, { _, _ -> }, AttachmentActions(load = { erika.openAttachment(it) })) } }
        fun blue(node: androidx.compose.ui.test.SemanticsNodeInteraction): Int {        // captureToImage() never ends here
            val found = node.fetchSemanticsNode(); val place = found.boundsInRoot
            val view = (found.root as androidx.compose.ui.platform.ViewRootForTest).view
            val picture = android.graphics.Bitmap.createBitmap(view.width, view.height, android.graphics.Bitmap.Config.ARGB_8888)
            compose.runOnUiThread { view.draw(android.graphics.Canvas(picture)) }
            return (place.left.toInt() until place.right.toInt() step 4).sumOf { x -> (place.top.toInt() until place.bottom.toInt() step 4).count { y ->
                picture.getPixel(x, y).let { android.graphics.Color.blue(it) > 200 && android.graphics.Color.red(it) < 80 } } }
        }
        val stickers = compose.onAllNodesWithContentDescription("Sticker")
        compose.waitUntil(10_000) { compose.waitForIdle(); blue(stickers[0]) > 100 }
        stickers[0].performTouchInput { longClick() }
        compose.waitForIdle()
        compose.onNodeWithText("Antworten").assertExists()
        stickers.assertCountEquals(2)
        compose.waitUntil(10_000) { compose.waitForIdle(); blue(stickers[1]) > 100 }
    }

    /** Michelle (Gerätetest c5efaa9): a secret picture stood sharp in its bubble after about a minute, untapped. */
    @Test
    fun secretStaysPixelatedWhenThePhotoLoads() {
        val photo = testJpeg(0xFF3366CC.toInt(), 800, 600)
        bernd.sendAttachment(cid, photo, "geheim.jpg", "image/jpeg", "bild", preview = testJpeg(0xFF3366CC.toInt()), secret = true)
        erika.fetch()
        var loads = 0
        compose.mainClock.autoAdvance = false
        shot("2i-geheim-bleibt") { ChatScreen(erika, cid, 1, null, {}, {}, { _, _ -> }, AttachmentActions(load = { if (it.optBoolean("geheim")) loads++; photo })) }
        compose.mainClock.advanceTimeBy(70_000)
        compose.waitForIdle()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Verdecktes Foto, zum Aufdecken antippen")).assertExists()
        org.junit.Assert.assertEquals("das scharfe Foto wird erst nach dem Antippen geladen", 0, loads)
        compose.mainClock.autoAdvance = true
    }

    /** 4fb76dfd „Markieren“: a stroke drawn on screen is in the sent picture, cropping and rotating change it, undo takes back. */
    @Test
    fun markup() {
        val photo = testJpeg(0xFF34A853.toInt(), 800, 600)
        var result: ByteArray? = null
        shot("2j-markieren") { io.github.veritasx1.lichat.ui.MarkupEditor(photo, {}) { result = it } }
        val canvas = compose.onNode(androidx.compose.ui.test.hasContentDescription("Foto zum Markieren"))
        canvas.performTouchInput { swipe(Offset(centerX - 200, centerY), Offset(centerX + 200, centerY), 300) }    // red pen across the middle
        compose.onNodeWithContentDescription("Rückgängig").performClick()
        canvas.performTouchInput { swipe(Offset(centerX - 200, centerY), Offset(centerX + 200, centerY), 300) }
        compose.onNodeWithContentDescription("Fertig").performClick()
        compose.waitUntil(10_000) { result != null }
        val picture = android.graphics.BitmapFactory.decodeByteArray(result!!, 0, result!!.size)
        org.junit.Assert.assertEquals(800 to 600, picture.width to picture.height)
        val red = (0 until picture.height step 2).sumOf { y -> (0 until picture.width step 2).count { x ->
            picture.getPixel(x, y).let { android.graphics.Color.red(it) > 200 && android.graphics.Color.green(it) < 120 && android.graphics.Color.blue(it) < 120 } } }
        org.junit.Assert.assertTrue("roter Strich im Bild: $red Punkte", red > 200)
        org.junit.Assert.assertTrue("nur ein Strich (der erste ist zurückgenommen): $red Punkte", red < 600)
        val corner = picture.getPixel(20, 20)
        org.junit.Assert.assertTrue("Rand bleibt grün", android.graphics.Color.green(corner) > 120 && android.graphics.Color.red(corner) < 120)
        org.junit.Assert.assertEquals("keine Metadaten", 0, androidx.exifinterface.media.ExifInterface(java.io.ByteArrayInputStream(result)).let { e ->
            listOf(androidx.exifinterface.media.ExifInterface.TAG_MAKE, androidx.exifinterface.media.ExifInterface.TAG_GPS_LATITUDE, androidx.exifinterface.media.ExifInterface.TAG_DATETIME).count { e.getAttribute(it) != null } })
    }

    /** dfac119b: everything on the photo can be chosen again, moved, made larger, turned, and its words, letters and colour changed. */
    @Test
    fun markupChangedAgain() {
        val d = io.github.veritasx1.lichat.ui.Drawing(android.graphics.BitmapFactory.decodeByteArray(testJpeg(0xFF34A853.toInt(), 800, 600), 0, testJpeg(0xFF34A853.toInt(), 800, 600).size))
        shot("2j-markieren-auswahl") { io.github.veritasx1.lichat.ui.MarkupScreen(d, {}) {} }
        val canvas = compose.onNode(androidx.compose.ui.test.hasContentDescription("Foto zum Markieren"))
        fun tool(name: String) {
            when (name) { "Pfeil", "Rechteck", "Linie" -> compose.onNodeWithContentDescription("Formen").performClick(); "Emoji", "Unterschrift", "Lupe" -> compose.onNodeWithContentDescription("Mehr").performClick() }
            compose.waitForIdle()
            val button = compose.onNode((androidx.compose.ui.test.hasText(name).or(androidx.compose.ui.test.hasContentDescription(name))).and(androidx.compose.ui.test.hasClickAction()))
            runCatching { button.performScrollTo() }; button.performClick(); compose.waitForIdle()
        }
        fun label() = d.marks.filterIsInstance<io.github.veritasx1.lichat.ui.Mark.Label>().single()
        tool("Pfeil"); canvas.performTouchInput { swipe(Offset(centerX - 250, centerY + 200), Offset(centerX - 60, centerY + 60), 200) }
        tool("Text"); canvas.performTouchInput { click(center) }
        compose.onNodeWithContentDescription("Dein Text").performTextInput("Hallo"); compose.onNodeWithText("Hinzufügen").performClick(); compose.waitForIdle()
        org.junit.Assert.assertEquals("Hallo", label().text); org.junit.Assert.assertEquals("mit Rahmen", 1, d.chosen)
        tool("Schreibmaschine"); org.junit.Assert.assertEquals(io.github.veritasx1.lichat.ui.Font.Typewriter, label().font)
        tool("Blau"); org.junit.Assert.assertEquals(0xFF007AFF.toInt(), label().color)
        if (out != null) captureScreenRoboImage("$out/2j-markieren-auswahl-text.png"); org.junit.Assert.assertTrue(d.grow(1.2f)); val size = label().size; org.junit.Assert.assertTrue(size > d.unit * 9)
        val was = label().at
        canvas.performTouchInput { swipe(center, Offset(centerX + 150, centerY - 120), 300) }
        org.junit.Assert.assertTrue("verschoben", label().at.x > was.x + 20 && label().at.y < was.y - 20)
        // two fingers, wherever they are: larger and turned
        val at = label().at
        canvas.performTouchInput {
            down(1, Offset(centerX - 60, centerY + 100)); down(2, Offset(centerX + 60, centerY + 100))
            for (i in 1..10) { moveTo(1, Offset(centerX - 60 - 6 * i, centerY + 100 - 3 * i), 0); moveTo(2, Offset(centerX + 60 + 6 * i, centerY + 100 + 3 * i), 0); advanceEventTime(16); move() }
            up(1); up(2)
        }
        org.junit.Assert.assertTrue("größer: ${label().size}", label().size > size * 1.5f); org.junit.Assert.assertTrue("gedreht: ${label().angle}", label().angle > 0.1f)
        org.junit.Assert.assertEquals(at.x, label().at.x, 5f)
        if (out != null) captureScreenRoboImage("$out/2j-markieren-text.png")
        // tapped twice: the words
        val f = canvas.fetchSemanticsNode().size.let { d.frame(it.width.toFloat(), it.height.toFloat()) }
        val spot = f.toScreen(label().at)
        canvas.performTouchInput { click(spot) }; canvas.performTouchInput { click(spot) }; compose.waitForIdle()
        if (out != null) captureScreenRoboImage("$out/2j-markieren-aendern.png")
        compose.onNodeWithContentDescription("Dein Text").performTextReplacement("Moin"); compose.onNodeWithText("Übernehmen").performClick(); compose.waitForIdle()
        org.junit.Assert.assertEquals("Moin", label().text)
        compose.onNodeWithContentDescription("Rückgängig").performClick(); org.junit.Assert.assertEquals("Hallo", label().text)
        compose.onNodeWithContentDescription("Wiederholen").performClick(); org.junit.Assert.assertEquals("Moin", label().text)
        // with the pen a short tap on the arrow chooses it, and it goes on its own
        tool("Stift"); val arrow = d.marks[0] as io.github.veritasx1.lichat.ui.Mark.Shape
        canvas.performTouchInput { click(f.toScreen((arrow.a + arrow.b) / 2f)) }
        org.junit.Assert.assertEquals("the pen stays", io.github.veritasx1.lichat.ui.Tool.Pen, d.tool); org.junit.Assert.assertEquals(0, d.chosen)
        if (out != null) captureScreenRoboImage("$out/2j-markieren-pfeil.png")
        tool("Drehen"); org.junit.Assert.assertEquals("nichts eingebrannt", 2, d.marks.size); org.junit.Assert.assertEquals(600 to 800, d.picture.width to d.picture.height)
        if (out != null) captureScreenRoboImage("$out/2j-markieren-gedreht.png")
        tool("Löschen"); org.junit.Assert.assertEquals("Moin", label().text); org.junit.Assert.assertEquals(1, d.marks.size)
        // nothing chosen: two fingers show the photo closer
        tool("Stift")
        canvas.performTouchInput {
            down(1, Offset(centerX - 60, centerY)); down(2, Offset(centerX + 60, centerY))
            for (i in 1..10) { moveTo(1, Offset(centerX - 60 - 9 * i, centerY), 0); moveTo(2, Offset(centerX + 60 + 9 * i, centerY), 0); advanceEventTime(16); move() }
            up(1); up(2)
        }
        org.junit.Assert.assertEquals("kein Strich dabei", 1, d.marks.size)
        org.junit.Assert.assertTrue(canvas.fetchSemanticsNode().size.let { d.frame(it.width.toFloat(), it.height.toFloat()).scale / 1f } > f.scale)
        // a finger that rests takes a stroke, and it goes with it (464e5feb)
        d.letGo(); val g = canvas.fetchSemanticsNode().size.let { d.frame(it.width.toFloat(), it.height.toFloat()) }
        val from = Offset(canvas.fetchSemanticsNode().size.width / 2f - 200, canvas.fetchSemanticsNode().size.height / 2f + 260)
        canvas.performTouchInput { swipe(from, from + Offset(400f, 0f), 300) }; compose.waitForIdle()
        val line = d.marks.indexOfLast { it is io.github.veritasx1.lichat.ui.Mark.Stroke }; org.junit.Assert.assertTrue(line >= 0)
        val before = (d.marks[line] as io.github.veritasx1.lichat.ui.Mark.Stroke).points[0]; val count = d.marks.size
        canvas.performTouchInput { down(from + Offset(200f, 0f)); advanceEventTime(700); move(); moveBy(Offset(0f, -90f)); up() }; compose.waitForIdle()
        org.junit.Assert.assertEquals("nothing new drawn", count, d.marks.size); org.junit.Assert.assertEquals(line, d.chosen)
        org.junit.Assert.assertEquals(before.y - 90 / g.scale, (d.marks[line] as io.github.veritasx1.lichat.ui.Mark.Stroke).points[0].y, 3f)
        // any colour, and how thick, in one step
        tool("Andere Farbe"); if (out != null) captureScreenRoboImage("$out/2j-markieren-farben.png")
        compose.onNodeWithContentDescription("Farbraster").performTouchInput { click(Offset(width * 0.79f, height * 0.5f)) }; compose.waitForIdle()
        val own = (d.marks[line] as io.github.veritasx1.lichat.ui.Mark.Stroke).color; org.junit.Assert.assertTrue(own !in io.github.veritasx1.lichat.ui.MARKUP_COLORS)
        val thin = (d.marks[line] as io.github.veritasx1.lichat.ui.Mark.Stroke).width
        compose.onNodeWithContentDescription("Strichdicke").performTouchInput { swipe(centerLeft, centerRight, 300) }; compose.waitForIdle()
        org.junit.Assert.assertTrue((d.marks[line] as io.github.veritasx1.lichat.ui.Mark.Stroke).width > thin * 1.5f)
        compose.onNodeWithContentDescription("Rückgängig").performClick(); org.junit.Assert.assertEquals("one step for the whole way", thin, (d.marks[line] as io.github.veritasx1.lichat.ui.Mark.Stroke).width, 0.01f)
        compose.onNodeWithContentDescription("Formen").performClick(); compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/2j-markieren-formen.png")
    }

    @Test
    fun markupFlattenCropRotate() {
        val picture = android.graphics.Bitmap.createBitmap(400, 300, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xFFFFFFFF.toInt()) }
        val marks = listOf(io.github.veritasx1.lichat.ui.Mark.Shape(io.github.veritasx1.lichat.ui.Tool.Rect, Offset(10f, 10f), Offset(390f, 290f), 0xFFFF3B30.toInt(), 6f),
            io.github.veritasx1.lichat.ui.Mark.Sticker("⭐", Offset(200f, 150f), 60f))
        val flat = io.github.veritasx1.lichat.ui.flatten(picture, marks)
        org.junit.Assert.assertEquals(0xFFFF3B30.toInt(), flat.getPixel(200, 10))
        val cropped = io.github.veritasx1.lichat.ui.flatten(picture, marks, android.graphics.RectF(100f, 50f, 300f, 250f))
        org.junit.Assert.assertEquals(200 to 200, cropped.width to cropped.height)
        val turned = io.github.veritasx1.lichat.ui.rotated(flat)
        org.junit.Assert.assertEquals(300 to 400, turned.width to turned.height)
        org.junit.Assert.assertEquals("das Original bleibt unberührt", 0xFFFFFFFF.toInt(), picture.getPixel(200, 10))
    }

    @Test
    fun photoSendSheet() {
        var chosen: Pair<Boolean, Boolean>? = null; var words = ""
        shot("2g-foto-senden") { io.github.veritasx1.lichat.ui.PhotoSendSheet(testJpeg(0xFF34A853.toInt()), {}) { o, s, w -> chosen = o to s; words = w } }
        compose.onNodeWithText("Nur einmal ansehen").performClick()
        compose.onNodeWithContentDescription("Bildbeschreibung").performTextInput("  Ein grünes Feld ")
        compose.onNodeWithText("Senden").performClick()
        org.junit.Assert.assertEquals(true to false, chosen); org.junit.Assert.assertEquals("Ein grünes Feld", words)
    }

    @Test
    fun onceViewer() = shot("2h-einmal-ansicht") { io.github.veritasx1.lichat.ui.OnceViewer(testJpeg(0xFFCC3333.toInt()), false, "Ein rotes Feld", {}) {} }

    /** 43358d35: Fotos, Links, Dokumente in the info – never one-time pictures. */
    @Test
    fun detailsMedia() {
        val photo = testJpeg(0xFFFF9500.toInt())
        bernd.sendAttachment(cid, photo, "a.jpg", "image/jpeg", "bild", preview = photo)
        bernd.sendAttachment(cid, photo, "b.jpg", "image/jpeg", "bild", preview = photo, secret = true)
        bernd.sendAttachment(cid, photo, "c.jpg", "image/jpeg", "bild", once = true)
        bernd.send(cid, "Hier der Plan: https://www.lisoftware.de/lichat")
        bernd.fileNames = true
        bernd.sendAttachment(cid, byteArrayOf(1, 2, 3), "Einkaufsliste.pdf", "application/pdf", "datei")
        erika.fetch()
        var link = ""
        shot("4d-info-medien") { Details(erika, cid, 1, {}, {}, io.github.veritasx1.lichat.ui.GroupActions(openLink = { link = it })) }
        compose.onNodeWithText("FOTOS").performScrollTo().assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Verdecktes Foto")).assertExists()
        compose.onNodeWithText("Einkaufsliste.pdf", substring = true).performScrollTo().assertExists()
        compose.onNodeWithText("www.lisoftware.de/lichat").performScrollTo().performClick()
        org.junit.Assert.assertEquals("https://www.lisoftware.de/lichat", link)
    }

    /** Olaf zu 884f7c8a: „schreibt …“ with the blue wave in place of the preview line in the list. */
    @Test
    fun listTyping() {
        erika.typingIndicator = true; bernd.typingIndicator = true
        org.junit.Assert.assertTrue(bernd.typing(cid))
        erika.fetch()
        shot("1c-liste-schreibt") { ChatList(erika, 1, emptyMap(), null, false, {}, {}, {}, {}) }
        compose.onNode(androidx.compose.ui.test.hasContentDescription("schreibt …")).assertExists()
    }

    @Test
    fun typing() {
        erika.typingIndicator = true; bernd.typingIndicator = true
        org.junit.Assert.assertTrue(bernd.typing(cid))
        erika.fetch()
        shot("2e-tippt") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }
        compose.onNode(androidx.compose.ui.test.hasContentDescription("tippt", substring = true)).assertIsDisplayed()   // the animated dots (884f7c8a)
        compose.onNode(androidx.compose.ui.test.hasContentDescription("tippt", substring = true)).assertExists()
    }

    @Test
    fun typingSwitch() {
        shot("6c-einstellungen-tippen") { SettingsScreen(erika, false, true, {}, {}, {}, {}, typing = true) }
        compose.onNode(androidx.compose.ui.test.isToggleable().and(androidx.compose.ui.test.hasAnyDescendant(androidx.compose.ui.test.hasText("Tipp-Anzeige senden")))
            .or(androidx.compose.ui.test.isToggleable().and(androidx.compose.ui.test.hasText("Tipp-Anzeige senden")))).assertIsOn()
    }

    @Test
    fun listDark() = shot("1-liste-dunkel", dark = true) { ChatList(erika, 0, emptyMap(), null, true, {}, {}, {}, {}) }

    @Test
    fun chat() {
        shot("2-gespraech") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }
        compose.onNodeWithText("Super, bis dann 🙂").assertExists()
    }

    /** Card 9780f3a0 / b7a191c4: attachments in the bubbles, ⊕ and 🎤 in the empty input line, recording, the ⊕ sheet. */
    @Test
    fun attachments() = shot("2b-anhaenge") {
        ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, io.github.veritasx1.lichat.ui.AttachmentActions(plus = {}, micStart = {}))
    }

    /** Michelle 28.12.: the phone's sound service did not answer. */
    @Test
    fun recordingWaitsForTheMicrophone() = shot("2c-aufnahme-wartet") {
        ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, io.github.veritasx1.lichat.ui.AttachmentActions(plus = {}, micStart = {}, recording = 0, recordWaits = true))
    }

    @Test
    fun recordingVoice() = shot("2c-aufnahme") {
        ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, io.github.veritasx1.lichat.ui.AttachmentActions(plus = {}, micStart = {}, recording = 4))
    }

    /** f0-12, like Messages: holding the microphone records and letting go keeps it to hear first; a short tap only records. */
    @Test
    fun holdToRecordThenHear() {
        var recording by androidx.compose.runtime.mutableStateOf<Int?>(null)
        var kept by androidx.compose.runtime.mutableStateOf<Pair<Double, Boolean>?>(null)
        var sent = 0
        shot("2c-aufnahme-halten") {
            ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, io.github.veritasx1.lichat.ui.AttachmentActions(plus = {},
                micStart = { recording = 3 }, recording = recording, recorded = kept,
                micPreview = { recording = null; kept = 3.4 to false },
                previewToggle = { kept = kept?.let { it.first to !it.second } },
                micStop = { send -> if (send) sent++; recording = null; kept = null }))
        }
        val mic = compose.onNode(androidx.compose.ui.test.hasContentDescription("Sprachnachricht aufnehmen"))
        mic.performTouchInput { down(center); advanceEventTime(800); up() }       // held and let go
        compose.waitForIdle()
        assertEquals(3.4 to false, kept)
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Anhören")).performClick()
        compose.waitForIdle()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Anhalten")).assertExists()
        if (out != null) captureScreenRoboImage("$out/2c-aufnahme-anhoeren.png")
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Sprachnachricht senden")).performClick()
        compose.waitForIdle()
        assertEquals(1, sent)
        // Drawn to the left it is thrown away, back again it is not.
        val again = compose.onNode(androidx.compose.ui.test.hasContentDescription("Sprachnachricht aufnehmen"))
        again.performTouchInput { down(center); advanceEventTime(800) }; compose.mainClock.advanceTimeBy(800); compose.waitForIdle()
        compose.onNodeWithText("‹ Nach links zum Verwerfen").assertExists()
        if (out != null) captureScreenRoboImage("$out/2c-aufnahme-gehalten.png")
        compose.onRoot().performTouchInput { moveBy(androidx.compose.ui.geometry.Offset(-120.dp.toPx(), 0f)) }; compose.waitForIdle()
        compose.onNodeWithText("Loslassen zum Verwerfen").assertExists()
        if (out != null) captureScreenRoboImage("$out/2c-aufnahme-weg.png")
        compose.onRoot().performTouchInput { moveBy(androidx.compose.ui.geometry.Offset(100.dp.toPx(), 0f)) }; compose.waitForIdle()
        compose.onNodeWithText("‹ Nach links zum Verwerfen").assertExists()
        compose.onRoot().performTouchInput { moveBy(androidx.compose.ui.geometry.Offset(-100.dp.toPx(), 0f)); up() }; compose.waitForIdle()
        assertEquals("not sent, not kept", listOf<Any?>(1, null, null), listOf(sent, recording, kept))
        // Android takes the finger away in the middle of it (a gesture of its own): kept, not thrown away and not running on.
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Sprachnachricht aufnehmen")).performTouchInput { down(center); advanceEventTime(800) }; compose.mainClock.advanceTimeBy(800); compose.waitForIdle()
        compose.onRoot().performTouchInput { moveBy(androidx.compose.ui.geometry.Offset(-120.dp.toPx(), 0f)); cancel() }; compose.waitForIdle()
        assertEquals("kept", listOf<Any?>(1, null, 3.4 to false), listOf(sent, recording, kept))
        kept = null; compose.waitForIdle()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Sprachnachricht aufnehmen")).performTouchInput { down(center); advanceEventTime(100); up() }       // a tap: it records on
        compose.waitForIdle()
        assertEquals(3, recording)
        assertEquals(null, kept)
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Aufnahme beenden und anhören")).performClick()
        compose.waitForIdle()
        assertEquals(3.4 to false, kept)
    }

    /** ba78f4f4: resting while recording, ① to be heard once, the bar while something plays, one that is about to go – also with large letters. */
    @Test
    fun recordingRestsAndOnce() = recordingRow("2c-aufnahme-pause", 1f)

    @Test
    fun recordingRowWithLargeLetters() = recordingRow("2c-aufnahme-gross", 1.6f)

    private fun recordingRow(name: String, letters: Float) {
        var rests by androidx.compose.runtime.mutableStateOf(false)
        var once by androidx.compose.runtime.mutableStateOf(false)
        var kept = false; var there = false; var closed = false
        val at = System.currentTimeMillis() / 1000
        val list = erika.chat(cid).getJSONArray("messages")
        fun voice(from: String, mid: String, state: String?) = org.json.JSONObject().put("from", from).put("text", "").put("at", at).put("mid", mid)
            .put("anhang", org.json.JSONObject().put("id", mid.repeat(2)).put("art", "sprache").put("dauer", 7.0).apply { if (state != null) put("einmal", true) }).apply { if (state == "geoeffnet") put("geoeffnet", at) }
        list.put(voice("bernd", "a".repeat(16), "neu")); list.put(voice("bernd", "b".repeat(16), "geoeffnet")); list.put(voice("erika", "c".repeat(16), "neu"))
        list.put(voice("bernd", "d".repeat(16), null).put("angehoert", true).put("verfaellt_um", at + 100))
        shot(name) {
            val density = androidx.compose.ui.platform.LocalDensity.current
            androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(density.density, letters)) {
                ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, io.github.veritasx1.lichat.ui.AttachmentActions(plus = {}, micStart = {}, recording = 754,
                    recordRests = rests, micPause = { rests = !rests }, recordOnce = once, onRecordOnce = { once = !once }, keepVoice = { kept = it == "d".repeat(16) }, playing = "x"))
                io.github.veritasx1.lichat.ui.VoiceBar("Bernd Mustermann", false, 1.5f, { 1000 to 63_000 }, onToggle = {}, onThere = { there = true }, onSpeed = {}, onClose = { closed = true })
            }
        }
        fun tap(what: String) { compose.onNode(androidx.compose.ui.test.hasContentDescription(what)).performClick(); compose.waitForIdle() }
        assertEquals(2, compose.onAllNodesWithText("Einmal anhören", substring = true).fetchSemanticsNodes().size); compose.onNodeWithText("Angehört").assertExists()
        // large enough to hit, every one of them (Michelle 28.12.: 27 dp on the phone)
        for (what in listOf("Aufnahme verwerfen", "Einmal anhören, danach ist sie weg", "Aufnahme pausieren", "Aufnahme beenden und anhören", "Sprachnachricht senden"))
            compose.onNode(androidx.compose.ui.test.hasContentDescription(what)).fetchSemanticsNode().let { n -> with(n.layoutInfo.density) {
                assertTrue("$what: ${n.boundsInRoot.width.toDp()} × ${n.boundsInRoot.height.toDp()}", n.boundsInRoot.width.toDp().value > 43.5f && n.boundsInRoot.height.toDp().value > 43.5f) } }
        tap("Aufnahme pausieren"); assertTrue(rests)
        tap("Einmal anhören, danach ist sie weg"); assertTrue(once)
        if (out != null) captureScreenRoboImage("$out/$name-ruht.png")
        tap("Weiter aufnehmen"); org.junit.Assert.assertFalse(rests)
        compose.onNodeWithText("Wird gleich gelöscht · Behalten").performClick(); assertTrue(kept)
        tap("Zum Gespräch, Bernd Mustermann"); assertTrue(there)
        tap("Wiedergabe beenden"); assertTrue(closed)
    }

    /** f097: the round video message – every step of making one, and in the conversation, playing and at rest. */
    @Test
    fun roundVideo() {
        var stage by androidx.compose.runtime.mutableStateOf(io.github.veritasx1.lichat.ui.RoundStage.READY)
        var letters by androidx.compose.runtime.mutableStateOf(1f)
        val done = mutableListOf<String>()
        val shows: @androidx.compose.runtime.Composable () -> Unit = { androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier.fillMaxSize().background(androidx.compose.ui.graphics.Color(0xFF4FA36B))) }
        shot("2p-rund") {
            val density = androidx.compose.ui.platform.LocalDensity.current
            androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(density.density, letters)) {
                io.github.veritasx1.lichat.ui.RoundCard(stage, 23.4, null, true, false, { done += "auf" }, { done += "stop" }, { done += "andere" }, { done += "ansehen" }, { done += "neu" }, { done += "senden" }, { done += "zu" }, shows)
            }
        }
        fun tap(what: String) { compose.onNode(androidx.compose.ui.test.hasContentDescription(what)).performClick(); compose.waitForIdle() }
        fun go(next: io.github.veritasx1.lichat.ui.RoundStage, name: String) { stage = next; compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/2p-rund-$name.png") }
        tap("Andere Kamera"); tap("Aufnehmen")
        go(io.github.veritasx1.lichat.ui.RoundStage.RECORDING, "nimmt-auf"); compose.onNodeWithText("0:23").assertExists(); tap("Aufnahme beenden")
        go(io.github.veritasx1.lichat.ui.RoundStage.WORKING, "moment")
        letters = 1.6f
        go(io.github.veritasx1.lichat.ui.RoundStage.REVIEW, "ansehen"); tap("Ansehen"); tap("Videonachricht senden"); compose.onNodeWithText("Neu aufnehmen").performClick()
        go(io.github.veritasx1.lichat.ui.RoundStage.FAILED, "fehler"); tap("Schließen")
        assertEquals(listOf("andere", "auf", "stop", "ansehen", "senden", "neu", "zu"), done)
    }

    /** Michelle 28.12.: over the list the bar hid „Nachrichten“. */
    @Test
    fun voiceBarOverTheList() {
        shot("2p-leiste-liste") { ChatList(erika, 0, emptyMap(), null, true, {}, {}, {}, {}); io.github.veritasx1.lichat.ui.VoiceBar("Bernd Mustermann", true, 1f, { 1000 to 63_000 }, below = true, onToggle = {}, onThere = {}, onSpeed = {}, onClose = {}) }
        val bar = compose.onNode(androidx.compose.ui.test.hasContentDescription("Weiter anhören")).fetchSemanticsNode().boundsInRoot
        assertTrue(bar.top > compose.onNodeWithText("Suchen").fetchSemanticsNode().boundsInRoot.bottom)
    }

    @Test
    fun roundVideoInTheConversation() {
        val picture = android.graphics.Bitmap.createBitmap(480, 480, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xFF4FA36B.toInt()) }
        val raw = java.io.ByteArrayOutputStream().also { picture.compress(android.graphics.Bitmap.CompressFormat.JPEG, 80, it) }.toByteArray()
        val at = System.currentTimeMillis() / 1000
        val list = erika.chat(cid).getJSONArray("messages")
        for ((n, from) in listOf("bernd", "erika", "bernd").withIndex()) list.put(org.json.JSONObject().put("from", from).put("text", "").put("at", at).put("mid", "$n".repeat(16)).put("anhang",
            org.json.JSONObject().put("id", "$n".repeat(32)).put("art", "video").put("rund", true).put("dauer", 12.4).apply { if (n < 2) put("vorschau", java.util.Base64.getEncoder().encodeToString(raw)) }))
        var opened = 0
        shot("2p-rund-gespraech") { androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalInspectionMode provides true) { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, io.github.veritasx1.lichat.ui.AttachmentActions(plus = {}, open = { opened++ }, playing = "1".repeat(32), paused = true, progress = { 4000 to 12_000 })) } }
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Videonachricht, 12 Sekunden, angehalten")).performClick()
        assertEquals(1, opened); compose.onNodeWithText("0:08").assertExists()
        fun scales(shape: Float) = FloatArray(9).also { io.github.veritasx1.lichat.ui.filling(shape, 200f, 200f).getValues(it) }.let { it[0] to it[4] }
        assertEquals(1f to 1f, scales(1f)); assertEquals("wide: its middle", 2f to 1f, scales(2f)); assertEquals("tall", 1f to 2f, scales(0.5f))
    }

    /** f0-07, like Messages: a swipe to the left shows every message's time while held; to the right on a bubble answers. */
    @Test
    fun swipeForTimesAndToAnswer() {
        shot("2f-uhrzeiten") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }
        val salad = "Ja, gern! Ich bringe Kartoffelsalat mit."
        val list = erika.chat(cid).getJSONArray("messages")
        val at = (0 until list.length()).map { list.getJSONObject(it) }.first { it.optString("text") == salad }.optLong("at")
        val time = java.text.SimpleDateFormat("HH:mm", java.util.Locale.GERMANY).format(java.util.Date(at * 1000))
        val bubble = compose.onNodeWithText(salad)
        val before = compose.onAllNodesWithText(time).fetchSemanticsNodes().size
        val right = bubble.fetchSemanticsNode().boundsInRoot.right
        bubble.performTouchInput { down(center); repeat(6) { moveBy(Offset(-30f, 0f)) } }
        compose.waitForIdle()
        println("f0-07: vorher $before, jetzt ${compose.onAllNodesWithText(time).fetchSemanticsNodes().size}, rechts $right → ${bubble.fetchSemanticsNode().boundsInRoot.right}")
        assertTrue("Blase zur Seite", bubble.fetchSemanticsNode().boundsInRoot.right < right - 20)
        assertTrue("Uhrzeit beim Wischen nach links", compose.onAllNodesWithText(time).fetchSemanticsNodes().size > before)
        if (out != null) captureScreenRoboImage("$out/2f-uhrzeiten.png")
        bubble.performTouchInput { up() }
        compose.mainClock.advanceTimeBy(1000)
        compose.waitForIdle()
        assertEquals("losgelassen: wieder weg", before, compose.onAllNodesWithText(time).fetchSemanticsNodes().size)
        compose.onNodeWithText("Antwort an", substring = true).assertDoesNotExist()
        bubble.performTouchInput { swipe(Offset(centerX - 100, centerY), Offset(centerX + 150, centerY), 300) }
        compose.waitForIdle()
        compose.onNodeWithText("Antwort an", substring = true).assertExists()
    }

    /** f005–f011: a formatted message – signs gone, the spoiler covered until tapped, a titled link asks first. */
    @Test
    fun formattedMessage() {
        bernd.send(cid, "*Grillen* am _Samstag_ ~Freitag~ – wer? ||Barney|| [Plan](https://example.org/plan)")
        erika.fetch()
        shot("2g-formatiert") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }
        val shown = "Grillen am Samstag Freitag – wer? Barney Plan"
        // covered: the screen reader hears „verdeckt“, never „Barney“ (Michelle)
        compose.onNodeWithText(shown).assertDoesNotExist()
        val reader = compose.onNode(androidx.compose.ui.test.hasContentDescription("verdeckt", substring = true))
        assertEquals("Grillen am Samstag Freitag – wer? (verdeckt, zum Aufdecken doppeltippen) Plan",
            reader.fetchSemanticsNode().config[androidx.compose.ui.semantics.SemanticsProperties.ContentDescription].first())
        reader.performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnClick)      // a screen reader's double tap
        compose.waitForIdle()
        val after = compose.onNodeWithText(shown).fetchSemanticsNode().config[androidx.compose.ui.semantics.SemanticsProperties.Text].first()
        assertTrue("aufgedeckt", after.spanStyles.none { it.item.color == androidx.compose.ui.graphics.Color.Transparent })
        val link = after.getLinkAnnotations(0, after.length).first { (it.item as? androidx.compose.ui.text.LinkAnnotation.Clickable)?.tag == "https://example.org/plan" }
        (link.item as androidx.compose.ui.text.LinkAnnotation.Clickable).linkInteractionListener!!.onClick(link.item)
        compose.waitForIdle()
        compose.onNodeWithText("Link öffnen?").assertExists()
        compose.onNodeWithText("https://example.org/plan").assertExists()
        compose.onNodeWithText("Abbrechen").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Link öffnen?").assertDoesNotExist()
        assertEquals("wer? ••• Plan", io.github.veritasx1.lichat.core.describe(erika.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }).substringAfter("Freitag – "))
    }

    /** 07ecc820: invisible ink – grains instead of letters, a tap drives them apart, after a while and on leaving it is covered again. */
    @Test
    fun invisibleInk() {
        bernd.send(cid, "Wir schenken Erika die Karten fürs Konzert, aber psst, sie weiß noch nichts davon!", effect = "tinte")
        bernd.send(cid, "Der Mörder ist ||immer der Gärtner||, wetten?")
        erika.fetch()
        erika.send(cid, "Ich bringe die Torte mit", effect = "tinte")
        fun letters() = compose.onAllNodes(androidx.compose.ui.test.hasText("Ich bringe die Torte mit")).fetchSemanticsNodes().size
        val ink = { compose.onAllNodes(androidx.compose.ui.test.hasContentDescription(io.github.veritasx1.lichat.ui.INK_WORDS))[0] }
        var dark by androidx.compose.runtime.mutableStateOf(false)
        var there by androidx.compose.runtime.mutableStateOf(true)
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(dark)) { if (there) ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) } }
        compose.waitForIdle()
        for (d in listOf(true, false)) {
            dark = d
            compose.waitForIdle()
            if (out != null) captureScreenRoboImage("$out/2m-tinte-${if (d) "dunkel" else "hell"}.png")
        }
        assertEquals(0, letters())
        val shown = io.github.veritasx1.lichat.ui.formattedText("a ||geheim||", androidx.compose.ui.graphics.Color.Blue, androidx.compose.ui.graphics.Color.Black, false)
        assertTrue("covered letters are not drawn", shown.spanStyles.any { it.item.color == androidx.compose.ui.graphics.Color.Transparent && it.start == 2 && it.end == shown.length })
        compose.mainClock.autoAdvance = false
        ink().performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnClick)
        for (k in 1..3) {
            compose.mainClock.advanceTimeBy(if (k == 1) 180 else 170)
            if (out != null) captureScreenRoboImage("$out/2m-tinte-stiebt-$k.png")
        }
        compose.mainClock.autoAdvance = true
        compose.waitForIdle()
        assertEquals(1, letters())
        if (out != null) captureScreenRoboImage("$out/2m-tinte-offen.png")
        // it covers itself again …
        org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(12))
        compose.waitForIdle()
        assertEquals(0, letters())
        // … and at once when the conversation is left
        ink().performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnClick)
        compose.waitForIdle()
        assertEquals(1, letters())
        there = false
        compose.waitForIdle()
        there = true
        compose.waitForIdle()
        assertEquals(0, letters())
    }

    /** 3fb086d0: correcting an older message does not cost what was begun here – neither sent nor broken off, and the draft stays it meanwhile. */
    @Test
    fun correctingKeepsWhatWasBegun() {
        val sent = mutableListOf<String>(); var draft = ""; var old by androidx.compose.runtime.mutableStateOf<String?>(null)
        compose.setContent { io.github.veritasx1.lichat.ui.InputBar({ sent += it; old = null }, preset = old, draft = "lange Antwort", onDraft = { draft = it }) }
        fun field() = compose.onNode(androidx.compose.ui.test.hasSetTextAction()).fetchSemanticsNode().config[androidx.compose.ui.semantics.SemanticsProperties.EditableText].text
        for (send in listOf(true, false)) {
            compose.runOnIdle { old = "alte Nachricht" }; compose.waitForIdle(); assertEquals("alte Nachricht", field())
            compose.mainClock.advanceTimeBy(1000); compose.waitForIdle(); assertEquals("lange Antwort", draft)
            if (send) compose.onNode(androidx.compose.ui.test.hasContentDescription("Senden")).performClick() else compose.runOnIdle { old = null }
            compose.waitForIdle(); compose.mainClock.advanceTimeBy(1000); compose.waitForIdle(); assertEquals("lange Antwort", field()); assertEquals("lange Antwort", draft)
        }
        assertEquals(listOf("alte Nachricht"), sent)
    }

    /** f028: „87,60/4 =“ – „= 21,9“ above the input, a tap puts it in. */
    @Test
    fun sumOffered() {
        var sent = ""
        shot("2k-rechnen") { androidx.compose.foundation.layout.Column { io.github.veritasx1.lichat.ui.InputBar({ sent = it }, draft = "Pro Kopf 87,60/4 =") } }
        compose.onNodeWithText("= 21,9").performClick()
        compose.waitForIdle()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Senden")).performClick()
        assertEquals("Pro Kopf 87,60/4 = 21,9", sent)
    }

    /** Card 49bec05f: the menu offers Weiterleiten, Text auswählen, Anheften, Markieren, Info; Info shows the times,
     *  Weiterleiten the other chats; a pinned message stands under the title. */
    @Test
    fun messageActionsMenu() {
        var pinned: String? = "x"; var starred: Pair<String, Boolean>? = null; var forwarded: Pair<String, String>? = null
        val more = io.github.veritasx1.lichat.ui.MoreActions(forward = { m, to -> forwarded = m to to }, pin = { pinned = it },
            star = { m, on -> starred = m to on })
        shot("2m-aktionen") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, more = more) }
        val salad = "Ja, gern! Ich bringe Kartoffelsalat mit."
        compose.onNodeWithText(salad).performTouchInput { longClick() }
        compose.waitForIdle()
        for (label in listOf("Weiterleiten", "Text auswählen", "Anheften", "Markieren", "Info")) compose.onNodeWithText(label).assertExists()
        compose.onNodeWithText("Privat antworten").assertDoesNotExist()            // 1:1, not a group
        if (out != null) captureScreenRoboImage("$out/2m-aktionen.png")
        compose.onNodeWithText("Markieren").performClick()
        compose.waitForIdle()
        assertEquals(true, starred?.second)
        compose.onNodeWithText(salad).performTouchInput { longClick() }
        compose.waitForIdle()
        compose.onNodeWithText("Anheften").performClick()
        compose.waitForIdle()
        assertTrue(pinned != null && pinned != "x")
        compose.onNodeWithText(salad).performTouchInput { longClick() }
        compose.waitForIdle()
        compose.onNodeWithText("Info").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Zugestellt", substring = true).assertExists()
        compose.onNodeWithText("Fertig").performClick()
        compose.waitForIdle()
        compose.onNodeWithText(salad).performTouchInput { longClick() }
        compose.waitForIdle()
        compose.onNodeWithText("Weiterleiten").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Weiterleiten an").assertExists()
        compose.onNodeWithText("Grillabend", substring = true).performClick()
        compose.waitForIdle()
        org.junit.Assert.assertNull("erst mit „Senden“", forwarded)          // b29a8fec
        compose.onNodeWithText("Senden").performClick()
        compose.waitForIdle()
        assertEquals(group, forwarded?.second)
    }

    /** f012–f014: a new message with Konfetti plays it over the conversation; „Nicken“ moves, „Wiedergeben“ plays again. */
    @Test
    fun effectPlays() {
        bernd.send(cid, "Alles Gute!", effect = "konfetti")
        erika.fetch()
        compose.mainClock.autoAdvance = false
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) } }
        compose.mainClock.advanceTimeBy(1200)
        assertEquals("konfetti", io.github.veritasx1.lichat.ui.Effects.screen?.first)
        if (out != null) captureScreenRoboImage("$out/2j-konfetti.png")
        compose.mainClock.advanceTimeBy(4000)
        assertEquals(null, io.github.veritasx1.lichat.ui.Effects.screen)
        compose.onNodeWithText("↻ Wiedergeben").performClick()
        compose.mainClock.advanceTimeBy(100)
        assertEquals("konfetti", io.github.veritasx1.lichat.ui.Effects.screen?.first)
        compose.mainClock.autoAdvance = true
    }

    /** f005–f011: text selected – a row of formats; „Fett“ puts it between stars. */
    @Test
    @OptIn(androidx.compose.ui.test.ExperimentalTestApi::class)
    fun formatSelection() {
        var sent = ""
        shot("2h-formatieren") { androidx.compose.foundation.layout.Column { io.github.veritasx1.lichat.ui.InputBar({ sent = it }, draft = "Kommt alle") } }
        compose.onNodeWithText("Fett").assertDoesNotExist()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Nachricht")).performTextInputSelection(androidx.compose.ui.text.TextRange(0, 5))
        compose.waitForIdle()
        compose.onNodeWithText("Fett").performClick()
        compose.waitForIdle()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Senden")).performClick()
        assertEquals("*Kommt* alle", sent)
    }

    /** f9adb61d: a planned one that came back after its time: why it stands there, and only „Jetzt senden“ sends it. */
    @Test
    fun missedTime() {
        var sent = 0
        shot("2k-verpasst") { io.github.veritasx1.lichat.ui.TickLine("verpasst" to 1_798_300_000L, 1_798_300_000L) { sent++ } }
        compose.onNodeWithText("Nicht gesendet, die geplante Zeit ist vorbei.").assertIsDisplayed().performClick(); assertEquals(0, sent)
        compose.onNodeWithText("Jetzt senden").assertIsDisplayed().performClick(); assertEquals(1, sent)
    }

    /** f020/f021: holding ↑ offers „Lautlos senden“ and „Später senden“ with quick times. */
    @Test
    fun sendOptions() {
        var sent: Triple<String, Boolean, Long?>? = null
        var effect: String? = null
        val options = io.github.veritasx1.lichat.ui.SendOptions()
        shot("2i-sendeoptionen") {
            androidx.compose.foundation.layout.Column {
                io.github.veritasx1.lichat.ui.InputBar({}, draft = "Psst", onSendWith = { text, silent, later, e -> sent = Triple(text, silent, later); effect = e }, sendOptions = options) }
            io.github.veritasx1.lichat.ui.SendOptionSheets(options)
        }
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Senden")).performTouchInput { longClick() }
        compose.waitForIdle()
        compose.onNodeWithText("Lautlos senden").performClick()
        compose.waitForIdle()
        assertEquals(Triple("Psst", true, null), sent)
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Nachricht")).performTextInput("Morgen")
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Senden")).performTouchInput { longClick() }
        compose.waitForIdle()
        compose.onNodeWithText("Später senden …").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Dein Handy muss dann an sein und Internet haben.").assertExists()
        compose.onNodeWithText("Morgen 09:00").performClick()
        compose.waitForIdle()
        assertEquals("Morgen", sent?.first)
        assertEquals(false, sent?.second)
        assertEquals(io.github.veritasx1.lichat.ui.laterChoices().last().second, sent?.third)
        // f012–f014: „Mit Effekt senden“ → Konfetti
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Nachricht")).performTextInput("Alles Gute")
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Senden")).performTouchInput { longClick() }
        compose.waitForIdle()
        compose.onNodeWithText("Mit Effekt senden …").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Nachdrücklich").assertExists()                           // Blase first, like the iPhone
        compose.onNodeWithText("Bildschirm").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Konfetti").performClick()
        compose.waitForIdle()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Vorschau: Alles Gute", substring = true)).assertExists()
        if (out != null) captureScreenRoboImage("$out/2l-effekte.png")
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Mit Konfetti senden")).performClick()
        compose.waitForIdle()
        assertEquals("Alles Gute" to "konfetti", sent?.first to effect)
    }

    /** 3a46c0cb: status bar and gesture bar, normal and largest type – every button of the send sheets stays whole between the bars, in the app's own window. */
    @Test
    fun sendSheetsBetweenTheBars() {
        lateinit var view: android.view.View
        var scale by androidx.compose.runtime.mutableStateOf(1f)
        var sent: Pair<String, String?>? = null
        compose.setContent {
            view = androidx.compose.ui.platform.LocalView.current
            val density = androidx.compose.ui.platform.LocalDensity.current
            CompositionLocalProvider(LocalPalette provides Palette(false), androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(density.density, scale)) {
                ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, onSendWith = { text, _, _, _, e -> sent = text to e })
            }
        }
        compose.waitForIdle()
        val bar = 126
        compose.runOnIdle {
            val insets = androidx.core.view.WindowInsetsCompat.Builder()
                .setInsets(androidx.core.view.WindowInsetsCompat.Type.statusBars(), androidx.core.graphics.Insets.of(0, bar, 0, 0))
                .setInsets(androidx.core.view.WindowInsetsCompat.Type.navigationBars(), androidx.core.graphics.Insets.of(0, 0, 0, bar)).build()
            androidx.core.view.ViewCompat.dispatchApplyWindowInsets(view, insets)
        }
        fun whole(matcher: androidx.compose.ui.test.SemanticsMatcher, least: Float) {
            val node = compose.onNode(matcher).fetchSemanticsNode()
            val box = node.boundsInWindow
            val name = "${matcher.description} at $scale: $box in ${view.height}"
            assertEquals(name, node.size.height.toFloat(), box.height, 1f)                      // nothing cut off
            assertTrue(name, box.height >= least * node.layoutInfo.density.density - 1f)
            assertTrue(name, box.top >= bar && box.bottom <= view.height - bar)
        }
        for (s in listOf(1f, 2f)) {
            scale = s
            compose.onNode(androidx.compose.ui.test.hasContentDescription("Nachricht")).performTextInput("Alles Gute")
            compose.onNode(androidx.compose.ui.test.hasContentDescription("Senden")).performTouchInput { longClick() }
            compose.waitForIdle()
            compose.onNode(androidx.compose.ui.test.isDialog()).assertDoesNotExist()
            whole(androidx.compose.ui.test.hasText("Abbrechen"), 40f)
            if (out != null) captureScreenRoboImage("$out/2i-sendemenue-$s.png")
            compose.onNodeWithText("Später senden …").performClick()
            compose.waitForIdle()
            whole(androidx.compose.ui.test.hasText("Abbrechen"), 40f)
            compose.onNodeWithText("Abbrechen").performClick()
            compose.waitForIdle()
            compose.onNode(androidx.compose.ui.test.hasContentDescription("Senden")).performTouchInput { longClick() }
            compose.waitForIdle()
            compose.onNodeWithText("Mit Effekt senden …").performClick()
            compose.waitForIdle()
            compose.onNode(androidx.compose.ui.test.isDialog()).assertDoesNotExist()
            for (group in listOf("Bildschirm", "Text", "Blase")) {
                compose.onNodeWithText(group).performClick()
                compose.waitForIdle()
                whole(androidx.compose.ui.test.hasContentDescription("Abbrechen"), 40f)
                whole(androidx.compose.ui.test.hasContentDescription(io.github.veritasx1.lichat.ui.effectSend(io.github.veritasx1.lichat.ui.EFFECT_GROUPS.first { it.first == group }.second[0])), 44f)
                if (out != null) captureScreenRoboImage("$out/2l-effekte-$group-$s.png")
            }
            compose.onNodeWithText("Verdeckt").performScrollTo().performClick()
            compose.waitForIdle()
            if (out != null) captureScreenRoboImage("$out/2l-effekte-Tinte-$s.png")
            compose.onNode(androidx.compose.ui.test.hasContentDescription("Verdeckt senden")).performClick()
            compose.waitForIdle()
            assertEquals("Alles Gute" to "tinte", sent)
            compose.onNode(androidx.compose.ui.test.hasContentDescription("Verdeckt senden")).assertDoesNotExist()
            sent = null
        }
    }

    /** f0-01/30a02f81: the ⊕ menu like iOS 17 – round coloured symbols over the faded chat, a tap beside it closes it. */
    @Test
    fun attachmentSheet() {
        var open by androidx.compose.runtime.mutableStateOf(true)
        var chosen = ""
        shot("2d-anhang-blatt") {
            ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, io.github.veritasx1.lichat.ui.AttachmentActions(plus = {}, micStart = {}))
            if (open) io.github.veritasx1.lichat.ui.AttachmentSheet({ chosen = "Fotos" }, { chosen = "Dateien" }, { open = false },
                onCamera = { chosen = "Kamera" }, onAudio = { chosen = "Audio" })
        }
        for (label in listOf("Kamera", "Fotos", "Audio", "Dateien")) {
            compose.onNodeWithText(label).performClick()
            assertEquals(label, chosen)
        }
        compose.onNodeWithText("Abbrechen").assertDoesNotExist()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Anhang-Menü schließen")).performTouchInput { click(Offset(width - 20f, 200f)) }
        compose.waitForIdle()
        compose.onNodeWithText("Kamera").assertDoesNotExist()
    }

    /** Card a7d9d987: long press shows the tapbacks and Antworten/Kopieren. */
    @Test
    fun messageMenu() {
        // Michelle a7d9d987: the reaction at the bubble's lower right; a long press opens the menu right at the bubble.
        shot("2e-reaktion") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }
        val salad = "Ja, gern! Ich bringe Kartoffelsalat mit."
        val bubble = compose.onNodeWithText(salad).fetchSemanticsNode().boundsInRoot
        val badge = compose.onNode(androidx.compose.ui.test.hasContentDescription("Reaktionen – bernd: Herz")).fetchSemanticsNode().boundsInRoot
        org.junit.Assert.assertTrue("unten rechts: $badge / $bubble", badge.left > bubble.center.x && badge.right >= bubble.right - 8f && badge.top > bubble.center.y)
        compose.onNodeWithText(salad).performTouchInput { longClick() }
        compose.waitForIdle()
        if (out != null) captureScreenRoboImage("$out/2f-reaktion-menue.png")
        val lifted = compose.onAllNodesWithText(salad).fetchSemanticsNodes().map { it.boundsInRoot }.filter { it.height > 0f }.minBy { kotlin.math.abs(it.top - bubble.top) + if (it == bubble) 1000f else 0f }
        val bar = compose.onNode(androidx.compose.ui.test.hasContentDescription("Mit Herz reagieren").or(
            androidx.compose.ui.test.hasContentDescription("Reaktion Herz zurücknehmen"))).fetchSemanticsNode().boundsInRoot
        val menu = compose.onNodeWithText("Antworten").fetchSemanticsNode().boundsInRoot
        org.junit.Assert.assertEquals("die Blase bleibt, wo sie war", bubble.top, lifted.top, 2f)
        org.junit.Assert.assertTrue("Leiste direkt darüber: $bar / $lifted", bar.bottom <= lifted.top && lifted.top - bar.bottom < 80f)
        org.junit.Assert.assertTrue("Menü direkt darunter: $menu / $lifted", menu.top >= lifted.bottom && menu.top - lifted.bottom < 120f)
    }

    @Test
    fun chatDark() = shot("2-gespraech-dunkel", dark = true) { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }

    @Test
    fun groupChat() {
        shot("3-gruppe") { ChatScreen(erika, group, 0, null, {}, {}, { _, _ -> }) }
        compose.onNodeWithText("erna").assertExists()
    }

    @Test
    fun details() = shot("4-info") { Details(erika, group, 0, {}, {}, io.github.veritasx1.lichat.ui.GroupActions()) }

    /** 34cf8ab6: a link into a group: making it, passing it on, who waits, asking. */
    @Test
    fun groupLinks() {
        fun picture(name: String) { compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/$name.png") }
        val done = mutableListOf<String>()
        var page by androidx.compose.runtime.mutableStateOf(0); var version by androidx.compose.runtime.mutableStateOf(0)
        val join = io.github.veritasx1.lichat.core.Join("0123456789abcdef", group, "lena", "Lena Mustermann", false, 1_798_400_000)
        val max = bernd
        val link = max.start(listOf("erika"), "Kegeln").let { max.links.make(it) }
        val ui = io.github.veritasx1.lichat.ui.GroupLinkActions(make = { c, d -> done += "$c $d"; erika.links.make(group, c, d); version++ }, confirm = { done += "bestaetigen $it" }, send = { done += "senden" },
            drop = { done += "weg"; erika.links.drop(group); version++ })
        shot("4l-neu") { when (page) {
            0 -> { val now = version; io.github.veritasx1.lichat.ui.GroupLinkScreen("Grillabend", androidx.compose.runtime.remember(now) { erika.links.of(group) }, false, null, {}, {}, ui) }
            1 -> io.github.veritasx1.lichat.ui.RequestsScreen(emptyList(), false, null, {}, {}, {}, { _, _ -> }, joins = listOf(join, join.copy(id = "1123456789abcdef", name = "paul@b.example", shown = "", out = true)),
                groupOf = { "Grillabend" }, fullOf = { it }, onJoin = { j, answer -> done += "${j.name} $answer" })
            2 -> androidx.compose.foundation.layout.Column(androidx.compose.ui.Modifier.fillMaxSize()) {
                for (mine in listOf(false, true)) io.github.veritasx1.lichat.ui.Bubble(org.json.JSONObject().put("mid", "$mine").put("text", link.link), mine, actions = io.github.veritasx1.lichat.ui.AttachmentActions(group = { done += "ansehen" })) }
            5 -> io.github.veritasx1.lichat.ui.Bubble(org.json.JSONObject().put("mid", "a").put("text", link.link), false, actions = io.github.veritasx1.lichat.ui.AttachmentActions(groupAsked = { it == link.link }))
            3 -> io.github.veritasx1.lichat.ui.JoinCard(erika.links.look(link.link), "Moritz Mustermann", "moritz@example.org", {}, { done += "bitten" })
            4 -> io.github.veritasx1.lichat.ui.JoiningCard(listOf(io.github.veritasx1.lichat.core.Joining("a", "Kegeln", "moritz", 1_798_400_000)), { "Moritz Mustermann" }, { done += "nicht mehr" }, {})
        } }
        compose.onNodeWithText("Nur eine Woche gültig").performClick()
        compose.onNodeWithText("Link erstellen").performClick(); picture("4l-link")
        compose.onNodeWithText("In LiChat senden …").performScrollTo().performClick()
        compose.onNodeWithText("Link kopieren").performScrollTo().performClick(); compose.onNodeWithText("Link kopiert").assertExists()
        compose.onNodeWithText("Beitritt bestätigen").performScrollTo().performClick()
        compose.onNodeWithText("Link zurückziehen …").performScrollTo().performClick(); picture("4l-zurueckziehen")
        compose.onNodeWithText("Zurückziehen").performClick(); compose.onNodeWithText("Link erstellen").assertExists()
        page = 1; picture("4l-bitten")
        compose.onNodeWithText("Wurde dort schon einmal entfernt.").assertExists()
        compose.onAllNodes(androidx.compose.ui.test.hasText("Zustimmen"))[0].performClick()
        page = 5; picture("4l-gesendet"); compose.onNodeWithText("Bitte gesendet").assertExists(); page = 2; picture("4l-karte"); compose.onNodeWithText("Ansehen").performClick()
        page = 3; picture("4l-bitten-um"); compose.onNodeWithText("Um Beitritt bitten").performClick()
        page = 4; picture("4l-wartet"); compose.onNodeWithText("Nicht mehr warten").performClick()
        assertEquals(listOf("true 7", "senden", "bestaetigen false", "weg", "lena aufnehmen", "ansehen", "bitten", "nicht mehr"), done)
    }

    /** 34cf8ab6: as an administrator, then as somebody who is none. */
    @Test
    fun administrators() {
        val done = mutableListOf<String>()
        val actions = io.github.veritasx1.lichat.ui.GroupActions(rules = { a, n -> done += "$a $n" }, admin = { who, on -> done += "$who $on" }, endRoles = { done += "auf" }, leave = { done += "weg $it" })
        var version by androidx.compose.runtime.mutableStateOf(0)
        shot("4r-ohne") { Details(erika, group, version, {}, {}, actions) }
        fun picture(name: String) { compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/$name.png") }
        compose.onNodeWithText("Selbst Verwalter werden …").performScrollTo(); picture("4r-ohne-unten")
        compose.onNodeWithText("Selbst Verwalter werden …").performClick(); picture("4r-einsetzen")
        compose.onNodeWithText("Verwalter werden").performClick()
        assertEquals(listOf("null null"), done)
        erika.roles.set(group, everybodyAdds = false); version++
        compose.waitForIdle()
        compose.onNodeWithText("Alle dürfen Name und Bild ändern").performScrollTo(); picture("4r-verwaltet")
        compose.onNodeWithText("Alle dürfen Name und Bild ändern").performClick()
        compose.onNodeWithContentDescription("Mehr zu bernd").performScrollTo().performClick(); picture("4r-mehr")
        compose.onNodeWithText("Aus der Gruppe entfernen …").assertExists(); compose.onNodeWithText("Zum Verwalter machen …").performClick(); picture("4r-ernennen")
        compose.onNodeWithText("Zum Verwalter machen").performClick()
        compose.onNodeWithText("Gespräch verlassen").performScrollTo().performClick(); picture("4r-uebergeben")
        compose.onNodeWithText("Verlassen").performClick()
        compose.onNodeWithText("Gruppe ohne Verwalter …").performScrollTo().performClick()
        compose.onNodeWithText("Ohne Verwalter").performClick()
        assertEquals(listOf("null null", "null false", "bernd true", "weg bernd", "auf"), done)
        erika.roles.set(group, listOf("bernd"), everybodyNames = false); version++
        compose.waitForIdle()
        compose.onNodeWithText("Gruppenname").assertDoesNotExist(); compose.onNodeWithText("Personen hinzufügen", useUnmergedTree = true).assertExists()
        compose.onNodeWithText("Entfernen").assertDoesNotExist(); compose.onNodeWithText("Bild ändern").assertDoesNotExist()
        picture("4r-mitglied")
    }

    /** b8779b32: a tap on a person of the group leads to them, „Entfernen“ and „Mehr“ beside it do not; I am no button. */
    @Test
    fun writeToOneOfTheGroup() {
        val done = mutableListOf<String>(); var version by androidx.compose.runtime.mutableStateOf(0)
        shot("4e-liste") { Details(erika, group, version, {}, { done += "raus $it" }, io.github.veritasx1.lichat.ui.GroupActions(write = { done += "an $it" }, admin = { who, on -> done += "$who $on" })) }
        fun picture(name: String) { compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/$name.png") }
        compose.onNodeWithText("Tipp auf eine Person, um ihr allein zu schreiben.").performScrollTo(); picture("4e-liste-unten")
        compose.onNodeWithText("bernd").performClick(); compose.onNodeWithText("Ich").performClick(); assertEquals(listOf("an bernd"), done)
        compose.onAllNodesWithText("Entfernen")[0].performClick(); compose.onNodeWithText("Abbrechen").performClick(); compose.waitForIdle(); assertEquals(listOf("an bernd"), done)
        erika.roles.set(group); version++; compose.waitForIdle()
        compose.onNodeWithText("bernd").performScrollTo().performClick(); assertEquals(listOf("an bernd", "an bernd"), done); picture("4e-verwaltet")
        compose.onNodeWithContentDescription("Mehr zu dir").assertDoesNotExist()
        compose.onNodeWithContentDescription("Mehr zu bernd").performClick(); compose.onNodeWithText("Aus der Gruppe entfernen …").performClick()
        compose.onNodeWithText("Entfernen").performClick(); assertEquals("raus bernd", done.last())
    }

    /** 807d3617: „Notiz an mich“ – no calls, no ticks, no people, nothing to be opened once. */
    @Test
    fun notesToMyself() {
        val me = io.github.veritasx1.lichat.core.NOTES; val title = io.github.veritasx1.lichat.core.NOTES_TITLE; val done = mutableListOf<String>(); var page by androidx.compose.runtime.mutableStateOf("neu"); var version by androidx.compose.runtime.mutableStateOf(0)
        fun picture(name: String) { compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/$name.png") }
        shot("4n-neu") { when (page) {
            "neu" -> NewMessage(null, onNotes = { erika.openNotes(); done += "auf" }, onGroup = {}, onCancel = {}) { _, _ -> }
            "chat" -> ChatScreen(erika, me, version, null, {}, {}, { _, _ -> })
            "infos" -> Details(erika, me, version, {}, {})
            "liste" -> ChatList(erika, version, emptyMap(), null, false, {}, {}, {}, {})
            else -> io.github.veritasx1.lichat.ui.ForwardSheet(erika, group, onCancel = {}, onPick = { done += it })
        } }
        compose.onNodeWithText(title).performClick(); assertEquals(listOf("auf"), done); page = "chat"; picture("4n-leer"); compose.onNodeWithText("Hier schreibst du dir selbst. Nur du siehst es, auf allen deinen Geräten.").assertExists()
        val mid = erika.send(me, "Milch, Brot und Käse").getString("mid"); erika.send(me, "Termin beim Zahnarzt am 12. Januar"); erika.react(me, mid, "👍"); version++; picture("4n-chat")
        for (word in listOf("Anrufen", "Videoanruf", "Gesendet")) compose.onAllNodesWithText(word).assertCountEquals(0)
        page = "infos"; picture("4n-infos"); compose.onNodeWithText("Lesebestätigungen senden").assertDoesNotExist()
        page = "liste"; picture("4n-liste"); compose.onNodeWithText("Termin beim Zahnarzt am 12. Januar").assertExists()
        page = "weiter"; picture("4n-weiterleiten"); compose.onNodeWithText(title).performClick(); compose.onNodeWithText("Senden").performClick(); compose.waitUntil(5000) { org.robolectric.shadows.ShadowLooper.idleMainLooper(); me in done }
    }

    /** The empty page: what is typed stays there until it is on its way. */
    @Test
    fun theFirstMessage() {
        val done = mutableListOf<String>(); var problem by androidx.compose.runtime.mutableStateOf<String?>(null); var begins by androidx.compose.runtime.mutableStateOf(false)
        var quote by androidx.compose.runtime.mutableStateOf<Pair<String, String>?>(null)
        shot("4f-erste") { io.github.veritasx1.lichat.ui.FirstMessage("Max Mustermann", "max@b.example", null, problem, "", { }, {}, { done += "zurück" }, begins, quote, { quote = null }, { done += "+$it" }) { done += it } }
        compose.onNodeWithText("Das Gespräch beginnt mit deiner ersten Nachricht.").assertExists()
        compose.onNode(androidx.compose.ui.test.hasSetTextAction()).performTextInput("Hallo Max")
        compose.onNodeWithContentDescription("Senden").performClick(); assertEquals(listOf("Hallo Max"), done); compose.onNodeWithText("Hallo Max").assertExists()
        begins = true; compose.waitForIdle(); compose.onNodeWithText("Das Gespräch beginnt …").assertExists(); begins = false
        problem = "Keine Verbindung zum Server."; compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/4f-ohne-netz.png"); compose.onNodeWithText("Hallo Max").assertExists()
        quote = "Privat an Max Mustermann aus „Verein“" to "Wer kommt am Samstag?"; compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/4f-privat.png")          // cc59e60b
        compose.onNodeWithText("Wer kommt am Samstag?").assertExists(); compose.onNodeWithContentDescription("Zitat aufheben").performClick(); compose.waitForIdle()
        compose.onNodeWithText("Wer kommt am Samstag?").assertDoesNotExist(); compose.onNodeWithText("Hallo Max").assertExists()
        compose.onNodeWithContentDescription("Zurück").performClick(); assertEquals("zurück", done.last())
    }

    /** b29a8fec: a tap only chooses; the search finds people and addresses; two of the same name are told apart. */
    @Test
    fun forwardingAsksForOneMoreStep() {
        val picked = mutableListOf<String>(); val same = erika.start(listOf("bernd"), erika.title(cid))
        shot("4w-weiterleiten") { io.github.veritasx1.lichat.ui.ForwardSheet(erika, "", onPick = { picked += it }, onCancel = {}) }
        compose.onNodeWithText("Senden").assertDoesNotExist()
        compose.onAllNodesWithText(erika.title(cid)).assertCountEquals(2); compose.onNodeWithText("@bernd").assertExists(); compose.onNodeWithText("Gruppe, 2 Personen").performClick(); compose.waitForIdle()
        assertTrue(picked.isEmpty()); if (out != null) captureScreenRoboImage("$out/4w-gewaehlt.png")
        compose.onNodeWithContentDescription("Suchen").performTextInput("gibt es nicht"); compose.onNodeWithText("Nichts gefunden").assertExists()
        compose.onNodeWithText("Senden").performClick(); assertEquals(listOf(same), picked)
    }

    /** b29a8fec: a video and a file wait above the input; × takes one out, ↑ sends. */
    @Test
    fun filesWaitLikePhotos() {
        val sent = mutableListOf<String>(); val lying = androidx.compose.runtime.mutableStateListOf(
            io.github.veritasx1.lichat.ui.Waiting(android.net.Uri.EMPTY, "Urlaub am See.mp4", "video/mp4", false, 48_000_000), io.github.veritasx1.lichat.ui.Waiting(android.net.Uri.EMPTY, "Einkaufsliste.pdf", "application/pdf", true, 120_000))
        shot("2w-dateien-warten") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, actions = io.github.veritasx1.lichat.ui.AttachmentActions(waiting = lying.toList(), unwait = { lying.removeAt(it) }, sendStaged = { words, _ -> sent += words })) }
        compose.onNodeWithText("Text zur Datei").assertExists(); assertTrue(sent.isEmpty())
        compose.onNodeWithContentDescription("Einkaufsliste.pdf entfernen").performClick(); compose.waitForIdle()
        compose.onNodeWithText("Einkaufsliste.pdf").assertDoesNotExist(); compose.onNodeWithText("Text zum Video").assertExists()
        compose.onNodeWithContentDescription("Nachricht").performTextInput("So schön war es"); compose.onNodeWithContentDescription("Senden").performClick()
        assertEquals(listOf("So schön war es"), sent)
    }

    @Test
    fun aContactIsNotOfferedToThemselves() {
        compose.setContent { io.github.veritasx1.lichat.ui.ForwardSheet(erika, "", onPick = {}, onCancel = {}, title = "Kontakt senden an", without = "bernd") }
        compose.onAllNodesWithText(erika.title(cid)).assertCountEquals(0)
        compose.onNodeWithText(erika.title(group)).assertExists()
    }

    /** 3f187e40: „Jemanden einladen“ is gone for the others, with a word about who can; the switch, and the question before invitations end. */
    @Test
    fun onlyTheOperatorInvites() {
        val said = io.github.veritasx1.lichat.ui.whoInvites(listOf("Erika Mustermann"))
        var inviting by androidx.compose.runtime.mutableStateOf(io.github.veritasx1.lichat.core.Inviting(org.json.JSONObject("""{"wer": "alle", "darf": true, "ich": true, "betreiber": ["erika"], "offen": 2}""")))
        var step by androidx.compose.runtime.mutableIntStateOf(0); var asked: Boolean? = null; var yes = 0
        shot("5b-einladen-betreiber") { when (step) {
            0 -> NewMessage(null, {}, people = listOf("bernd" to "Bernd Brandt"), whoInvites = said) { _, _ -> }
            1 -> SettingsScreen(erika, false, true, {}, {}, {}, {}, own = { io.github.veritasx1.lichat.ui.ServerSettings(inviting) { asked = it } })
            else -> io.github.veritasx1.lichat.ui.OnlyOperatorsCard(2, {}) { yes++ }
        } }
        compose.onNodeWithText(said).assertExists()
        compose.onAllNodesWithText("Jemanden einladen").assertCountEquals(0)
        step = 1
        compose.onNodeWithText("Nur der Betreiber lädt ein").performScrollTo().performClick()
        org.junit.Assert.assertEquals(true, asked)
        compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/6f-dein-server.png")
        step = 2
        compose.onNodeWithText("Umstellen").performClick()
        org.junit.Assert.assertEquals(1, yes)
        compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/6f-dein-server-frage.png")
    }

    @Test
    fun newMessage() {
        // 89aae55d: QR code, my code, PIN, and the people I know – nobody types an exact user name
        shot("5-neue-nachricht") { NewMessage(null, {}, people = listOf("bernd" to "Bernd Brandt", "erna" to "erna")) { _, _ -> } }
        compose.onNodeWithText("QR-Code scannen").assertExists()
        compose.onNodeWithText("Meinen Kontakt teilen").assertExists()
        compose.onNodeWithText("PIN eingeben").assertExists()
        compose.onNodeWithText("Bernd Brandt").assertExists()
    }

    /** 34cf8ab6: a group from my contacts – nothing typed, at least two people. */
    @Test
    fun newGroup() {
        var made: Pair<List<String>, String>? = null; var opened = 0
        val step = androidx.compose.runtime.mutableStateOf(0)
        shot("5f-neue-nachricht-gruppe") {
            if (step.value == 0) NewMessage(null, {}, people = emptyList(), onGroup = { opened++ }) { _, _ -> }
            else io.github.veritasx1.lichat.ui.NewGroup(listOf("erika.berg" to "Erika Berg", "bernd" to "Bernd Brandt", "erna" to "erna", "ted" to "Ted Mosby"), null, step.value == 2, false, { step.value = 2 }, {}) { who, name -> made = who to name }
        }
        compose.onNodeWithText("Neue Gruppe").performClick(); org.junit.Assert.assertEquals(1, opened); step.value = 1; compose.waitForIdle()
        fun tick(who: String) = compose.onNode(androidx.compose.ui.test.hasContentDescription(who)).performClick()
        tick("Erika Berg"); compose.onNodeWithText("Gruppe anlegen").performClick(); org.junit.Assert.assertNull(made)          // one is no group
        tick("Ted Mosby"); compose.onNodeWithText("Ausgewählt: Erika Berg, Ted Mosby").assertExists()
        compose.onNodeWithText("Gruppenbild wählen …").performClick(); compose.onNodeWithText("Gruppenbild ausgewählt").assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Gruppenname")).performTextInput("Kegeln")
        compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/5g-neue-gruppe.png")
        // who is typed by hand and ticked stays to be seen
        val search = compose.onNode(androidx.compose.ui.test.hasContentDescription("Name suchen"))
        search.performTextInput("max.m"); tick("max.m"); search.performTextReplacement("")
        compose.onNode(androidx.compose.ui.test.hasContentDescription("max.m, ausgewählt")).assertExists(); tick("max.m, ausgewählt")
        compose.onNodeWithText("Gruppe anlegen").performClick(); org.junit.Assert.assertEquals(listOf("erika.berg", "ted") to "Kegeln", made)
    }

    /** 4da136eb (Olaf 10.10.): add people to a group from my contacts – check marks, who is in already greyed out. */
    @Test
    fun addPeopleToGroup() {
        var added: List<String>? = null
        shot("4b-personen-hinzufuegen") {
            io.github.veritasx1.lichat.ui.AddPeopleSheet(listOf("erika.berg" to "Erika Berg", "bernd" to "Bernd Brandt", "erna" to "erna", "ted" to "Ted Mosby"),
                setOf("otto", "bernd"), {}) { added = it }
        }
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Bernd Brandt, schon in der Gruppe")).assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Erika Berg")).performClick()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Ted Mosby")).performClick()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Bernd Brandt, schon in der Gruppe")).performClick()
        compose.onNodeWithText("Hinzufügen (2)").performClick()
        org.junit.Assert.assertEquals(listOf("erika.berg", "ted"), added)
    }

    /** 1a682a79: voice messages like Signal – mine playing at 1,5× with its real wave, ticks and time inside; theirs unheard. */
    @Test
    fun voiceLikeSignal() {
        val wave = org.json.JSONArray(io.github.veritasx1.lichat.Media.wave((0 until 200).map { (Math.abs(Math.sin(it / 9.0)) * 30000).toInt() + 500 }))
        val mine = org.json.JSONObject().put("id", "v1").put("art", "sprache").put("dauer", 194.0).put("welle", wave)
        val theirs = org.json.JSONObject().put("id", "v2").put("art", "sprache").put("dauer", 23.0)
        shot("2n-sprachnachricht-wie-signal") {
            androidx.compose.foundation.layout.Column(androidx.compose.ui.Modifier.background(io.github.veritasx1.lichat.ui.palette().background)) {
                io.github.veritasx1.lichat.ui.AttachmentBubble(mine, true, playing = true, paused = false, progress = { 30_000 to 194_000 },
                    speed = 1.5f, stamp = ("gelesen" to 1791606000L) to 1791606000L) {}
                io.github.veritasx1.lichat.ui.AttachmentBubble(theirs, false, playing = false, unheard = true, stamp = ("" to 1791606300L) to 1791606300L) {}
            }
        }
        compose.onNodeWithText("1,5×").assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Noch nicht angehört")).assertExists()
        compose.onNodeWithText("0:23").assertExists()
    }

    /** Olaf 10.10.: invite by QR code – the sheet to show, and the setup screen after scanning (only the name is left). */
    @Test
    fun inviteSheet() {
        shot("0b-einladen") { io.github.veritasx1.lichat.ui.InviteSheet("K7QX-ABCD-EFGH-JKMN" to "https://exampleserver.lisoftware.de/e/K7QX-ABCD-EFGH-JKMN", {}, {}) }
        compose.onNodeWithText("K7QX-ABCD-EFGH-JKMN").assertExists()
    }

    /** 327fac86: the played invitation – a button of its own, and who came with it. */
    @Test
    fun inviteSheetWithSound() {
        shot("0b2-einladen-ton") {
            io.github.veritasx1.lichat.ui.InviteSheet("K7QX-ABCD-EFGH-JKMN" to "https://chat.example.org/e/K7QX-ABCD-EFGH-JKMN", {}, {},
                came = "erika.mustermann", onTon = { error("spielt nie von selbst") })
        }
        compose.onNodeWithText("Per Ton senden").assertExists()
        compose.onNodeWithText("erika.mustermann hat sich mit deiner Einladung angemeldet.").assertExists()
    }

    /** f0e9923d: a conversation that sounds – the bar says so, „Senden“ carries a loudspeaker, the transcript stays. */
    private fun soundChat(name: String, dark: Boolean, note: String, levels: List<Float>, explain: Boolean, again: Boolean = false, send: (String, () -> Unit) -> Unit = { _, _ -> }) =
        shot(name, dark = dark) {
            ChatScreen(erika, erika.visibleChats().first(), 0, null, {}, {}, { _, _ -> throw AssertionError("nicht über das Netz") }, sound = io.github.veritasx1.lichat.ui.TonModus(
                bar = { io.github.veritasx1.lichat.ui.TonLeiste("Erika", note, levels, explain, {}, if (again) ({}) else null) }, ready = !again, close = {}, send = send))
        }

    /** 68425a40: a group – what was heard, not „Angekommen“. */
    @Test
    fun soundGroup() = shot("0k-gruppe-bestaetigt") {
        ChatScreen(erika, group, 0, null, {}, {}, { _, _ -> }, sound = io.github.veritasx1.lichat.ui.TonModus(
            bar = { io.github.veritasx1.lichat.ui.TonLeiste("Ausflug", "Bestätigung gehört: Erika, Max. Alle anderen bekommen sie über das Netz.", List(60) { 0.1f }, false, {}) }, ready = true, close = {}) { _, _ -> })
    }

    @Test
    fun soundGroupOpen() = shot("0k-gruppe-offen", dark = true) {
        ChatScreen(erika, group, 0, null, {}, {}, { _, _ -> }, sound = io.github.veritasx1.lichat.ui.TonModus(
            bar = { io.github.veritasx1.lichat.ui.TonLeiste("Ausflug", "Hört zu …", emptyList(), true, {}, about = io.github.veritasx1.lichat.ui.TON_GRUPPE) }, ready = true, close = {}) { _, _ -> })
    }

    @Test
    fun soundGroupOffer() {
        shot("0k-gruppe-angebot") { ChatScreen(erika, group, 0, "Keine Verbindung zum Server. LiChat versucht es gleich wieder.", {}, {}, { _, _ -> }, offerSound = {}) }
        compose.onNodeWithText("Per Bluetooth").assertDoesNotExist()
        compose.onNodeWithText("Ist jemand aus", substring = true).assertExists(); compose.onNodeWithText("Kein Netz", substring = true).assertDoesNotExist()
    }

    @Test
    fun soundGroupTooBig() {
        shot("0k-gruppe-zu-gross") { io.github.veritasx1.lichat.ui.AttachmentSheet({}, {}, {}, onCamera = {}, onSticker = {}, onAudio = {}, onMorse = {}, onMorseTone = {}, soundTooMany = true) }
        compose.onNodeWithText("Geht bis 8 Personen").assertExists()
        compose.onNodeWithText("Per Ton").assertIsNotEnabled()
    }

    /** A tap plays it; the input is emptied only once it is on its way. */
    @Test
    fun soundTalk() {
        var sent = ""
        var taken = {}
        soundChat("0f-koppler", false, "Nachricht empfangen und bestätigt.", List(60) { (1 + kotlin.math.sin(it * 0.7f)) * 0.2f }, false) { text, done -> sent = text; taken = done }
        compose.onNodeWithContentDescription("Als Ton senden").assertIsNotEnabled()
        compose.onNodeWithContentDescription("Anhang").assertDoesNotExist()
        compose.onNodeWithContentDescription("Nachricht").performTextInput("Um acht?")
        compose.onNodeWithContentDescription("Als Ton senden").performClick()
        assertEquals("Um acht?", sent)
        compose.onNodeWithText("Um acht?").assertExists()
        compose.runOnIdle { taken() }
        compose.onNodeWithText("Um acht?").assertDoesNotExist()
    }

    /** 68425a40: without a network only an offer. */
    @Test
    fun soundOffer() {
        var started = 0
        shot("0f-koppler-angebot") {
            ChatScreen(erika, erika.visibleChats().first(), 0, "Keine Verbindung zum Server. LiChat versucht es gleich wieder.", {}, {}, { _, _ -> }, offerSound = { started++ }, offerRadio = { started += 10 })
        }
        assertEquals(0, started)
        compose.onNodeWithText("Per Ton").performClick()
        assertEquals(1, started)
        compose.onNodeWithText("Per Bluetooth").performClick()
        assertEquals(11, started)
    }

    /** 9dc45951: the same conversation by Bluetooth. */
    private fun radioChat(name: String, dark: Boolean, note: String, explain: Boolean, ready: Boolean) = shot(name, dark = dark) {
        ChatScreen(erika, erika.visibleChats().first(), 0, null, {}, {}, { _, _ -> throw AssertionError("nicht über das Netz") }, sound = io.github.veritasx1.lichat.ui.TonModus(
            bar = { io.github.veritasx1.lichat.ui.FunkLeiste("Erika", note, explain, {}) }, ready = ready, close = {}, glyph = io.github.veritasx1.lichat.ui.Glyph.Bluetooth,
            placeholder = "Nachricht per Bluetooth", label = "Per Bluetooth senden") { _, _ -> })
    }

    @Test
    fun radioTalk() {
        radioChat("0g-funk", false, "Verbunden.", false, true)
        compose.onNodeWithContentDescription("Nachricht").performTextInput("Um acht?")
        compose.onNodeWithContentDescription("Per Bluetooth senden").assertIsEnabled()
    }

    @Test
    fun radioTalkDark() = radioChat("0g-funk-dunkel", true, "Sucht in der Nähe …", true, false)

    /** „Weiter“ after the first name: what is typed goes behind the last name, not before it. */
    @Test
    fun nextFieldContinuesAtItsEnd() {
        shot("6e-name") { SettingsScreen(erika, false, true, {}, {}, {}, {}) }
        val last = compose.onNodeWithContentDescription("Nachname")
        last.performTextReplacement("Muster")
        val first = compose.onNodeWithContentDescription("Vorname")
        first.performTextReplacement("Erika")
        first.performImeAction()
        last.assertIsFocused()
        last.performTextInput("mann")
        last.assertTextEquals("Mustermann")
    }

    /** 6b7128dc (Olaf): light „Beere“, dark „Pflaume“. */
    @Test
    fun iconFollowsTheMode() {
        shot("0m-symbol-hell") { io.github.veritasx1.lichat.ui.AppIcon(120.dp) }
    }

    @Test
    fun iconFollowsTheModeDark() {
        shot("0m-symbol-dunkel", dark = true) { io.github.veritasx1.lichat.ui.AppIcon(120.dp) }
    }

    /** 9794eef5: „Rundruf“ – empty, its ways, and under way. */
    @Test
    fun callsEmpty() {
        val cid = erika.callsOpen()
        var asked = 0
        shot("0l-ruf-leer") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> throw AssertionError("nicht über das Netz") }, onCall = { asked++ }, actions = AttachmentActions(plus = {}, micStart = {})) }
        compose.onNodeWithContentDescription("Nachricht").performTextInput("Hallo")
        compose.onNodeWithContentDescription("Zuhören und rufen").performClick()
        assertEquals("erst zuhören", 1, asked)
        compose.onNodeWithText("Hallo").assertExists()
        compose.onNodeWithText("Zuhören").performClick()
        assertEquals(2, asked)
    }

    @Test
    fun callsWays() {
        shot("0l-ruf-wege") { io.github.veritasx1.lichat.ui.AttachmentSheet({}, {}, {}, onCamera = {}, onSound = {}, onRadio = {}, onMorse = {}, onMorseTone = {}, calls = true) }
        compose.onNodeWithText("Fotos").assertDoesNotExist()
        compose.onNodeWithText("Zuhören und rufen").assertExists()
        compose.onNodeWithText("Morsen mit Licht").assertExists()
    }

    @Test
    fun callsTalk() {
        val cid = erika.callsOpen()
        erika.callNote("Wer kommt mit zum Grillen?", true, "ton"); erika.callNote("Ich bringe Salat mit", false, "funk")
        shot("0l-ruf") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, sound = io.github.veritasx1.lichat.ui.TonModus(
            bar = { io.github.veritasx1.lichat.ui.RufLeiste("Rundruf empfangen.", {}, levels = List(60) { (it % 9) / 30f }, length = "Dauert etwa 38 Sekunden: Töne 3 s, Morsen 35 s, Bluetooth 30 s.", ways = listOf("ton", "morseton", "funk", "mesh"), way = "alle", onLight = {}) }, ready = true, close = {},
            glyph = io.github.veritasx1.lichat.ui.Glyph.Megaphone, placeholder = "Rundruf an alle", label = "Rundruf an alle senden") { _, _ -> }) }
        compose.onNodeWithText("Rundruf per Bluetooth, unverschlüsselt · Absender nicht geprüft").assertExists()
    }

    @Test
    fun callsWithoutBluetooth() {
        val cid = erika.callsOpen()
        shot("0l-ruf-ohne") { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, sound = io.github.veritasx1.lichat.ui.TonModus(
            bar = { io.github.veritasx1.lichat.ui.RufLeiste("Ruft mit Tönen, noch 2 s.", {}, ways = listOf("ton", "morseton"), way = "ton", without = mapOf("Bluetooth" to "Bluetooth ist ausgeschaltet."), onAbort = {}) }, ready = false, close = {},
            glyph = io.github.veritasx1.lichat.ui.Glyph.Megaphone, placeholder = "Rundruf an alle", label = "Rundruf an alle senden") { _, _ -> }) }
        compose.onNodeWithText("Ohne Bluetooth: Bluetooth ist ausgeschaltet.").assertExists()
        compose.onNodeWithText("Rundruf abbrechen").assertExists()
    }

    /** 6a849621: how far the update is, and what went wrong with a second try. */
    @Test
    fun updateOnItsWay() {
        var again = 0
        val there = li.aktualisierung.LiUpdate.Stand("1.0.99", 99, "x.apk", "", 17_176_155, listOf("Ladebalken beim Update", "Rundruf auf allen Wegen"))
        val now = androidx.compose.runtime.mutableStateOf(li.aktualisierung.LiUpdate.Zustand(there, phase = li.aktualisierung.LiUpdate.Phase.LAEDT, geladen = 7_200_000, gesamt = there.groesse))
        shot("0m-update") { androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier.fillMaxSize()) {
            ChatScreen(erika, erika.callsOpen(), 0, null, {}, {}, { _, _ -> })
            io.github.veritasx1.lichat.ui.UpdateKarte(now.value, { again++ }, {})
            androidx.compose.foundation.layout.Column(androidx.compose.ui.Modifier.padding(top = 120.dp)) { for (z in listOf(now.value.copy(phase = li.aktualisierung.LiUpdate.Phase.RUHE), now.value.copy(phase = li.aktualisierung.LiUpdate.Phase.KEIN_NETZ), now.value.copy(phase = li.aktualisierung.LiUpdate.Phase.RUHE, bereit = true))) io.github.veritasx1.lichat.ui.UpdateZeile(z) {} }
        } }
        compose.onNodeWithContentDescription("Update wird geladen, 7 von 17 MB").assertExists()
        compose.onNodeWithText("Noch einmal").assertDoesNotExist()
        compose.onNodeWithText("Laden und installieren (17 MB)").assertExists(); compose.onNodeWithText("Installieren").assertExists()
        now.value = li.aktualisierung.LiUpdate.Zustand(null, fehler = "Das Update konnte nicht geladen werden. Bitte versuche es noch einmal.")
        compose.onNodeWithText("Noch einmal").performClick()
        assertEquals(1, again)
    }

    @Test
    fun callsEntry() {
        var opened = 0
        shot("0l-ruf-neu") { NewMessage(null, {}, onCalls = { opened++ }) { _, _ -> } }
        compose.onNodeWithText("Rundruf an alle, die zuhören").performClick()
        assertEquals(1, opened)
    }

    /** 321eebee: by a Meshtastic radio. */
    @Test
    fun meshTalk() {
        shot("0k-mesh") {
            ChatScreen(erika, erika.visibleChats().first(), 0, null, {}, {}, { _, _ -> throw AssertionError("nicht über das Netz") }, sound = io.github.veritasx1.lichat.ui.TonModus(
                bar = { io.github.veritasx1.lichat.ui.MeshLeiste("Erika", "Bereit. Auf der anderen Seite braucht es auch ein Meshtastic-Gerät.", true, {}) }, ready = true, close = {},
                glyph = io.github.veritasx1.lichat.ui.Glyph.Mesh, placeholder = "Nachricht per Funkgerät", label = "Per Funkgerät senden") { _, _ -> })
        }
        compose.onNodeWithContentDescription("Nachricht").performTextInput("Um acht?")
        compose.onNodeWithContentDescription("Per Funkgerät senden").assertIsEnabled()
    }

    /** 86741e56: the grey button says what it waits for; a copied link is enough. */
    @Test
    fun signingInSaysWhatIsMissing() {
        val clipboard = org.robolectric.RuntimeEnvironment.getApplication().getSystemService(android.content.ClipboardManager::class.java)
        var got = ""
        shot("7m-fehlt") { SetupScreen(false, null) { server, code, name, _, _ -> got = "$server $code $name" } }
        compose.onNodeWithText("Es fehlt noch: Server, Einladung und Benutzername").assertExists()
        compose.onNodeWithText("Link oder Code einfügen").performScrollTo().performClick(); compose.onNodeWithText("In der Zwischenablage liegt kein Text.").assertExists()
        clipboard.setPrimaryClip(android.content.ClipData.newPlainText("", "https://chat.example/e/K7QX-ABCD-EFGH-JKMN"))
        compose.onNodeWithText("Link oder Code einfügen").performClick(); compose.waitForIdle()
        compose.onNodeWithText("Einladung erkannt").assertExists(); compose.onNodeWithText("Es fehlt noch: Benutzername").assertExists()
        compose.onNodeWithContentDescription("Vorname").performScrollTo().performTextInput("Erika"); compose.onNodeWithText("Es fehlt noch", substring = true).assertDoesNotExist()
        compose.onNodeWithText("Account erstellen").performScrollTo().performClick(); assertEquals("https://chat.example K7QX-ABCD-EFGH-JKMN erika", got)
    }

    /** d5424131: „Backup“ finds „Sicherung“; a tap leads there, also onto the other page. */
    @Test
    fun theSettingsAreSearched() {
        shot("6s-suche") { SettingsScreen(erika, false, true, {}, {}, {}, {}, sound = true, backup = { io.github.veritasx1.lichat.ui.Section("SICHERUNG") { androidx.compose.foundation.text.BasicText("Jeden Tag") } }) }
        val field = compose.onNodeWithContentDescription("Suchen")
        field.performTextInput("back"); compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/6s-gefunden.png")
        compose.onNodeWithText("Sicherung").performClick(); compose.waitForIdle()
        compose.onNodeWithText("Nichts gefunden").assertDoesNotExist(); compose.onNodeWithText("SICHERUNG").assertIsDisplayed()
        field.performTextInput("löschen konto"); compose.onNodeWithText("Account löschen").performClick(); compose.waitForIdle(); compose.onNodeWithText("Account löschen …").assertIsDisplayed()
        field.performTextInput("status"); compose.onNodeWithText("Nichts gefunden").assertExists(); compose.onNodeWithContentDescription("Suche leeren").performClick()
        field.performTextInput("funkg"); compose.onNodeWithText("Meshtastic (Versuch)").performClick(); compose.waitForIdle()
        if (out != null) captureScreenRoboImage("$out/6s-funk.png")
        compose.onNodeWithText("Per Bluetooth").assertIsDisplayed()
    }

    /** d5424131 (Michelle): the whole line of a result leads there, wherever it is touched – the text and the middle did nothing. */
    @Test
    fun aResultWorksAcrossItsWholeWidth() {
        compose.setContent { SettingsScreen(erika, false, true, {}, {}, {}, {}, backup = { io.github.veritasx1.lichat.ui.Section("SICHERUNG") { androidx.compose.foundation.text.BasicText("Jeden Tag") } }) }
        for (at in listOf(0.1f, 0.5f, 0.95f)) {
            compose.onNodeWithContentDescription("Suchen").performTextInput("backup"); compose.waitForIdle()
            compose.onNodeWithText("Sicherung").performTouchInput { click(androidx.compose.ui.geometry.Offset(width * at, height * 0.5f)) }; compose.waitForIdle()
            compose.onNodeWithText("Sicherung").assertDoesNotExist(); compose.onNodeWithText("SICHERUNG").assertIsDisplayed()
        }
    }

    @Test
    fun meshChoice() {
        var chosen by androidx.compose.runtime.mutableStateOf("")
        shot("0k-mesh-wahl") { SettingsScreen(erika, false, true, {}, {}, {}, {}, sound = true, radio = chosen, onRadio = { chosen = it }) }
        // d5424131: on a page of its own; what is needed more often stands before it
        fun top(what: String) = compose.onNodeWithText(what).fetchSemanticsNode().positionInRoot.y
        assertTrue(listOf("NAME", "MITTEILUNGEN", "Geräte", "Darstellung", "APP-SPERRE", io.github.veritasx1.lichat.ui.OTHER_WAYS, "VERBINDUNG", "ACCOUNT").map(::top).zipWithNext().all { (a, b) -> a < b })
        compose.onNodeWithText("Per Bluetooth").assertDoesNotExist()
        compose.onNodeWithText(io.github.veritasx1.lichat.ui.OTHER_WAYS).performScrollTo().performClick(); compose.waitForIdle()
        if (out != null) captureScreenRoboImage("$out/0k-andere-netze.png")
        compose.onNodeWithText("Per Bluetooth").performScrollTo().performClick()
        assertEquals("bluetooth", chosen)
        compose.onNodeWithText("Im Heimnetz").performScrollTo().performClick()
        assertEquals("", chosen)
        compose.onNodeWithContentDescription("Adresse des Funkgeräts").performScrollTo().performTextInput("192.0.2.50")
        assertEquals("192.0.2.50", chosen)
        if (out != null) captureScreenRoboImage("$out/0k-mesh-wahl-netz.png")
        compose.onNodeWithText("Kein Funkgerät").performScrollTo().performClick()
        assertEquals("", chosen)
    }

    /** 9dc45951: by light, and Morse. */
    private fun lightChat(name: String, dark: Boolean, note: String, asked: String?, blinking: Boolean) = shot(name, dark = dark) {
        ChatScreen(erika, erika.visibleChats().first(), 0, null, {}, {}, { _, _ -> throw AssertionError("nicht über das Netz") }, sound = io.github.veritasx1.lichat.ui.TonModus(
            bar = { io.github.veritasx1.lichat.ui.LichtLeiste("Erika", note, true, {}, asked, blinking, {}, {}, {}) {} }, ready = true, close = {}, glyph = io.github.veritasx1.lichat.ui.Glyph.Torch,
            placeholder = "Nachricht per Licht", label = "Per Licht senden") { _, _ -> })
    }

    @Test
    fun lightTalk() = lightChat("0h-licht", false, io.github.veritasx1.lichat.core.Licht.READY, null, false)

    @Test
    fun lightAsks() {
        lightChat("0h-licht-frage", false, io.github.veritasx1.lichat.core.Licht.READY, "Hallo", false)
        compose.onNodeWithText("Blinken").assertExists()
    }

    @Test
    fun lightBlinksDark() {
        lightChat("0h-licht-dunkel", true, "Blinkt, noch 41 s. Beide Geräte ruhig halten.", null, true)
        compose.onNodeWithText("Blinken abbrechen").assertExists()
    }

    private fun morse(name: String, dark: Boolean, blinking: Boolean, small: Boolean = false) {
        val cid = erika.visibleChats().first()
        erika.morseNote(cid, "SOS UM ACHT", false)
        erika.morseNote(cid, "Komme gleich", true)
        shot(name, dark = dark) {
            androidx.compose.foundation.layout.Box(if (small) androidx.compose.ui.Modifier.size(320.dp, 380.dp) else androidx.compose.ui.Modifier) {          // a small phone over its keyboard
                ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> throw AssertionError("nicht über das Netz") }, sound = io.github.veritasx1.lichat.ui.TonModus(
                    bar = { io.github.veritasx1.lichat.ui.MorseLeiste(if (blinking) "Morst, noch 12 s." else io.github.veritasx1.lichat.core.Morsen.READY, !small, {}, if (blinking) null else "Morst etwa 7 Sekunden.", blinking, {}) {} },
                    ready = true, close = {}, glyph = io.github.veritasx1.lichat.ui.Glyph.Morse, placeholder = "Text zum Morsen", label = "Morsen") { _, _ -> })
            }
        }
        compose.onNodeWithText("Unverschlüsselt, jeder kann mitlesen.").assertExists()
        compose.onNodeWithText("Gemorst, unverschlüsselt").assertExists()
        compose.onNodeWithText("Gemorst, unverschlüsselt · Absender nicht geprüft").assertExists()
    }

    @Test
    fun morseTalk() = morse("0i-morsen", false, false)

    @Test
    fun morseToneTalk() = shot("0j-morsen-ton") {
        ChatScreen(erika, erika.visibleChats().first(), 0, null, {}, {}, { _, _ -> throw AssertionError("nicht über das Netz") }, sound = io.github.veritasx1.lichat.ui.TonModus(
            bar = { io.github.veritasx1.lichat.ui.MorseLeiste("Hört zu …", true, {}, "Morst etwa 7 Sekunden.", false, {}, levels = List(60) { (it % 9) / 30f }, ton = true) {} },
            ready = true, close = {}, glyph = io.github.veritasx1.lichat.ui.Glyph.Morse, placeholder = "Text zum Morsen", label = "Morsen") { _, _ -> })
    }

    @Test
    fun morseToneMenu() = shot("0j-menue") {
        io.github.veritasx1.lichat.ui.AttachmentSheet({}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, onMorseTone = {})
    }.also {
        // 56ed8ad4: who can read it stands above, and nothing unencrypted under „Nur für dieses Gespräch“
        fun top(text: String) = compose.onNodeWithText(text).fetchSemanticsNode().layoutInfo.coordinates.let { it.findRootCoordinates().localPositionOf(it, androidx.compose.ui.geometry.Offset.Zero).y }
        val here = top("Nur für dieses Gespräch"); val all = top("Für alle in der Nähe, unverschlüsselt")
        for (way in listOf("Per Bluetooth", "Per Ton", "Per Licht", "Per Funkgerät (Versuch)")) assertTrue("$way: ${top(way)}, $here, $all", top(way) > here && top(way) < all)
        for (way in listOf("Morsen mit Licht", "Morsen mit Ton")) assertTrue(way, top(way) > all)
        for (other in listOf("Fotos", "Dateien")) assertTrue(other, top(other) < here)
    }

    @Test
    fun morseTalkDark() = morse("0i-morsen-dunkel", true, true)

    @Test
    fun morseTalkSmall() = morse("0i-morsen-klein", false, false, small = true)

    @Test
    fun soundTalkDark() = soundChat("0f-koppler-dunkel", true, "Hört zu …", emptyList(), true)

    @Test
    fun soundTalkAgain() {
        soundChat("0f-koppler-wieder", false, "Zwei Minuten war es still. Das Mikrofon ist wieder aus.", emptyList(), false, again = true)
        compose.onNodeWithText("Wieder zuhören").assertExists()
        compose.onNodeWithContentDescription("Nachricht").performTextInput("Hallo")
        compose.onNodeWithContentDescription("Als Ton senden").assertIsNotEnabled()
    }

    @Test
    fun soundListening() = shot("0d-ton-hoert") { io.github.veritasx1.lichat.ui.TonHoert(0.3f, "Hört zu …") {} }

    /** What was heard is shown first; each button does only its own. */
    @Test
    fun soundIsConfirmed() {
        val answers = mutableListOf<String>()
        val heard = io.github.veritasx1.lichat.core.Ton.Heard("kontakt", "https://chat.example.org", "erika.mustermann", "lichat://kontakt")
        shot("0d2-ton-gehoert") { io.github.veritasx1.lichat.ui.TonGehoert(heard, { answers += "ja" }, { answers += "nein" }) }
        compose.onNodeWithText("Server: chat.example.org").assertExists()
        compose.onNodeWithText("erika.mustermann").assertExists()
        compose.onNodeWithText("Abbrechen").performClick()
        compose.onNodeWithText("Hinzufügen").performClick()
        assertEquals(listOf("nein", "ja"), answers)
    }

    @Test
    fun setupAfterScanningAnInvitation() {
        shot("0c-anmelden-nach-scan") {
            io.github.veritasx1.lichat.ui.SetupScreen(false, null, scannedInvite = "https://exampleserver.lisoftware.de" to "K7QX-ABCD-EFGH-JKMN") { _, _, _, _, _ -> }
        }
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Einladung erkannt, Server https://exampleserver.lisoftware.de")).assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Einladung")).assertDoesNotExist()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Vorname")).assertExists()
    }

    /** 57a67a2d: the whole link typed by hand, letter by letter. */
    @Test
    fun invitationTypedByHand() {
        var got = listOf<String>()
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) { SetupScreen(false, null) { server, code, name, _, _ -> got = listOf(server, code, name) } } }
        fun field(name: String) = compose.onNode(androidx.compose.ui.test.hasContentDescription(name) and androidx.compose.ui.test.hasSetTextAction())
        val link = "https://lichat.example.org/e/K7QX-ABCD-EFGH-JKMN"
        for (letter in link) field("Einladung").performTextInput(letter.toString())
        field("Benutzername").performScrollTo().performTextInput("erika"); compose.onNodeWithText("Account erstellen").performScrollTo().performClick()
        assertEquals(listOf("https://lichat.example.org", "K7QX-ABCD-EFGH-JKMN", "erika"), got)
    }

    /** f52b9828: a photo of 50 megapixels sent as a file. */
    @Test
    fun aHugePhotoIsDrawnSmaller() {
        fun jpeg(w: Int, h: Int) = java.io.ByteArrayOutputStream().also { out -> android.graphics.Bitmap.createBitmap(w, h, android.graphics.Bitmap.Config.RGB_565).apply { compress(android.graphics.Bitmap.CompressFormat.JPEG, 50, out); recycle() } }.toByteArray()
        fun shown(w: Int, h: Int) = io.github.veritasx1.lichat.ui.FullImages.decode(jpeg(w, h), 4096)!!.let { it.width to it.height }
        assertEquals(4080 to 3060, shown(8160, 6120)); assertEquals("zwölf Megapixel bleiben scharf", 4000 to 3000, shown(4000, 3000))
    }

    @Test
    fun backupCodeWithLargeLetters() {
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false), androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(androidx.compose.ui.platform.LocalDensity.current.density, 2f)) {
            backups(io.github.veritasx1.lichat.ui.BackupState(code = "482910573628104957361205847391"))() } }
        if (out != null) captureScreenRoboImage("$out/6k-sicherung-code-gross.png")
        fun box(node: androidx.compose.ui.test.SemanticsNodeInteraction) = node.fetchSemanticsNode().boundsInRoot
        assertTrue(box(compose.onNode(androidx.compose.ui.test.hasContentDescription("Zurück zu Sicherung"))).right <= box(compose.onNodeWithText("Sicherungscode")).left)
    }

    /** 89aae55d: my contact code to show – QR, user name, and a PIN on request. */
    @Test
    fun myContactCode() {
        shot("5b-mein-qr-code") { io.github.veritasx1.lichat.ui.ContactCodeSheet(io.github.veritasx1.lichat.ui.Sharing(null, "erika",
            link = "lichat://kontakt?server=https%3A%2F%2Fbeispiel.de&name=erika&fp=0123456789abcdef0123456789abcdef", pin = "4711"), "erika", io.github.veritasx1.lichat.ui.SharingWays()) }
        compose.onNodeWithText("4711").assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("QR-Code zum Hinzufügen von erika")).assertExists()
    }

    /** 47363330: somebody else's contact – no PIN, and it says that it counts as not verified. */
    @Test
    fun shareSomeone() {
        var sent = 0
        shot("5c-kontakt-teilen") { io.github.veritasx1.lichat.ui.ContactCodeSheet(io.github.veritasx1.lichat.ui.Sharing("erika", "Erika Mustermann",
            link = "lichat://kontakt?server=https%3A%2F%2Fbeispiel.de&name=erika&weiter=0123456789abcdef0123456789abcdef"), "erika", io.github.veritasx1.lichat.ui.SharingWays(send = { sent++ })) }
        compose.onNodeWithText("PIN erzeugen").assertDoesNotExist()
        compose.onNodeWithText("Per Ton teilen").assertExists()
        compose.onNodeWithText("In LiChat senden …").performClick()
        assertEquals(1, sent)
    }

    /** 8cfc426b: names with their server's address – in the info, for a group's members, in the settings, on contact cards. */
    @Test
    fun wholeNames() {
        erika.device.setHome("example.org")
        var page by androidx.compose.runtime.mutableStateOf(0)
        fun card(address: String) = org.json.JSONObject().put("mid", address).put("text", "lichat://kontakt?server=https%3A%2F%2Fbeispiel.de&name=erika&weiter=0123456789abcdef0123456789abcdef&adresse=$address")
        val actions = io.github.veritasx1.lichat.ui.AttachmentActions(person = { if (it == "erika") Triple("Erika Mustermann", null, false) else null },
            fullName = { erika.addresses.full(it) }, elsewhere = { erika.addresses.elsewhere(it) })
        shot("4e-adresse-person") { when (page) {
            0 -> Details(erika, cid, 0, {}, {}, io.github.veritasx1.lichat.ui.GroupActions())
            1 -> Details(erika, group, 0, {}, {}, io.github.veritasx1.lichat.ui.GroupActions())
            2 -> SettingsScreen(erika, false, false, {}, {}, {}, {})
            else -> androidx.compose.foundation.layout.Column { for (address in listOf("example.org", "example.net")) io.github.veritasx1.lichat.ui.Bubble(card(address), false, actions = actions) }
        } }
        compose.onNodeWithText("bernd@example.org").assertExists()
        fun next(name: String) { page++; compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/$name.png") }
        next("4f-adresse-gruppe")
        for (who in listOf("erika", "bernd", "erna")) compose.onNodeWithText("$who@example.org").assertExists()
        next("6e-adresse-einstellungen")
        compose.onNodeWithText("erika@example.org").assertExists()
        next("2q-adresse-karten")
        compose.onNodeWithText("Erika Mustermann").assertExists()
        compose.onNodeWithText("Kontakt · erika@example.org").assertExists()
        compose.onNodeWithText("erika@example.net").assertExists()
    }

    /** A contact card in the conversation: „Hinzufügen“ hands its link over, on my own there is none. */
    @Test
    fun contactCard() {
        val link = "lichat://kontakt?server=https%3A%2F%2Fbeispiel.de&name=erika&weiter=0123456789abcdef0123456789abcdef"
        var asked: String? = null
        val actions = io.github.veritasx1.lichat.ui.AttachmentActions(contact = { asked = it }, person = { Triple("Erika Mustermann", null, false) })
        shot("2p-kontaktkarte") { androidx.compose.foundation.layout.Column {
            for (mine in listOf(false, true)) io.github.veritasx1.lichat.ui.Bubble(org.json.JSONObject().put("text", link).put("mid", "$mine"), mine, actions = actions) } }
        compose.onAllNodesWithText("Hinzufügen").assertCountEquals(1)
        compose.onNodeWithText("Hinzufügen").performClick()
        assertEquals(link, asked)
        assertEquals("Kontakt: erika", io.github.veritasx1.lichat.core.previewText(link))
    }

    @Test
    fun settings() = shot("6-einstellungen") { SettingsScreen(erika, false, false, {}, {}, {}, {}) }

    /** 99eea3f7: the app lock – off by default, „Sperren“ with its times once on; the lock screen itself. */
    @Test
    fun appLock() {
        var on: Boolean? = null; var after = -1
        var lockOn by androidx.compose.runtime.mutableStateOf(false)
        shot("6c-app-sperre") { SettingsScreen(erika, false, false, {}, {}, {}, {}, lock = lockOn, onLock = { on = it; lockOn = it }, onLockAfter = { after = it }) }
        compose.onNodeWithText("Mit Displaysperre schützen").performScrollTo().performClick()
        org.junit.Assert.assertEquals(true, on)
        compose.onNodeWithText("Sofort").performScrollTo().performClick()
        compose.onNodeWithText("Nach 15 Minuten").performClick()
        org.junit.Assert.assertEquals(900, after)
    }

    @Test
    fun lockScreen() {
        var asked = 0
        shot("6d-gesperrt") { io.github.veritasx1.lichat.ui.LockScreen { asked++ } }
        compose.onNodeWithText("Entsperren").performClick()
        org.junit.Assert.assertEquals("gleich beim Erscheinen und auf Antippen", 2, asked)
    }

    @Test
    fun appLockTimes() {
        val context = org.robolectric.RuntimeEnvironment.getApplication()
        Settings.setLock(context, false)
        AppLock.started(context)
        org.junit.Assert.assertFalse("ab Werk aus", AppLock.locked.value)
        Settings.setLock(context, true); Settings.setLockAfter(context, 60)
        AppLock.started(context)
        org.junit.Assert.assertTrue("Kaltstart: gesperrt", AppLock.locked.value)
        AppLock.locked.value = false
        AppLock.stopped(); AppLock.started(context)
        org.junit.Assert.assertFalse("kurz weg, unter 1 Minute: offen", AppLock.locked.value)
        Settings.setLockAfter(context, 0)
        AppLock.stopped(); AppLock.started(context)
        org.junit.Assert.assertTrue("„Sofort“: gesperrt", AppLock.locked.value)
        AppLock.locked.value = false; AppLock.prompting = true
        AppLock.stopped(); AppLock.started(context)
        org.junit.Assert.assertFalse("zurück von der PIN-Abfrage: nicht gleich wieder sperren", AppLock.locked.value)
        AppLock.prompting = false; Settings.setLock(context, false)
    }

    /** A word about my own account: over everything, until it is closed. */
    @Test
    fun notices() {
        var closed = 0; var opened = 0
        shot("6d-hinweis-geraet") { io.github.veritasx1.lichat.ui.NoticeCard("Nicht bestätigtes Gerät", io.github.veritasx1.lichat.core.UNCONFIRMED, { closed++ }) { opened++ } }
        compose.onNodeWithText("Schließen").performClick(); compose.onNodeWithText("Geräte anzeigen").performClick()
        org.junit.Assert.assertEquals(1 to 1, closed to opened)
    }

    @Test
    fun noticeOfAStrangeList() {
        shot("6d-hinweis-liste") { io.github.veritasx1.lichat.ui.NoticeCard("Fremde Geräteliste", io.github.veritasx1.lichat.core.MINE, { }, null) }
        compose.onNodeWithText("Geräte anzeigen").assertDoesNotExist()
    }

    /** Michelle: the switches had no checked state and only their pixels reacted – now the whole row is one switch. */
    /** da5cbfcb: the devices in the settings – this one, another with „Abmelden“ (asked twice), „Gerät hinzufügen …“ with the code. */
    @Test
    fun devices() {
        var added = ""; var removed = ""
        val list = listOf(io.github.veritasx1.lichat.core.Account.OwnDevice("aaaa", 1791500000, true, "Pixel"),
            io.github.veritasx1.lichat.core.Account.OwnDevice("bbbb", 1791540000, false, "", unconfirmed = true))
        shot("6d-geraete") { SettingsScreen(erika, false, true, {}, {}, {}, {}, devices = list, onAddDevice = { added = it }, onRemoveDevice = { removed = it }) }
        compose.onNodeWithText("Dieses Gerät (Pixel)").assertDoesNotExist(); compose.onNodeWithText("2").assertExists()
        compose.onNodeWithText("Geräte").performScrollTo().performClick(); compose.waitForIdle()
        if (out != null) captureScreenRoboImage("$out/6d-geraeteseite.png")
        compose.onNodeWithText("Dieses Gerät (Pixel)").assertExists(); compose.onNodeWithText("Nicht bestätigt").assertExists()
        compose.onNodeWithText("Abmelden").performScrollTo().performClick()
        org.junit.Assert.assertEquals("", removed)
        compose.onNodeWithText("Es bekommt nichts Neues mehr.", substring = true).assertExists()
        compose.onNodeWithText("Wirklich abmelden?").performScrollTo().performClick()
        org.junit.Assert.assertEquals("bbbb", removed)
        compose.onNodeWithText("Gerät hinzufügen …").performScrollTo().performClick()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Code vom neuen Gerät")).performTextInput("abcd-ef23")
        compose.onNodeWithText("Verbinden").performScrollTo().performClick()
        org.junit.Assert.assertEquals("ABCD-EF23", added)
        compose.onNodeWithText("QR-Code scannen …").assertExists()
    }

    @Test
    fun linkSetup() {
        var server = ""
        shot("7b-koppeln") { SetupScreen(false, null, onLink = { server = it }) { _, _, _, _, _ -> } }
        compose.onNodeWithText("Mit vorhandenem Gerät verbinden").performScrollTo().performClick()
        compose.onNodeWithText("Code anzeigen").assertExists()
    }

    @Test
    fun linkCodeShown() = shot("7c-koppeln-code") {
        // the code as the new device shows it (the mode is opened by the link on the sign-in screen)
        SetupScreen(true, null, linkCode = "ABCD-EF23") { _, _, _, _, _ -> }
    }.also { compose.onNode(androidx.compose.ui.test.hasContentDescription("QR-Code zum Verbinden")).assertExists() }

    /** 6c9e0340: the new device shows number and account – no longer the code. */
    @Test
    fun linkNumberShown() = shot("7c2-koppeln-zahl") {
        SetupScreen(true, null, linkCode = "ABCD-EF23", linkNumber = "042 917" to "erika") { _, _, _, _, _ -> }
    }.also {
        compose.onNodeWithText("042 917").assertExists()
        compose.onNodeWithText("Account: erika").assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("QR-Code zum Verbinden")).assertDoesNotExist()
    }

    /** Michelle 26.12.: refused – the used-up code is gone, a new one is one tap away. */
    @Test
    fun linkRefused() {
        val code = androidx.compose.runtime.mutableStateOf<String?>(null)
        val problem = androidx.compose.runtime.mutableStateOf<String?>(null)
        compose.setContent { SetupScreen(false, problem.value, linkCode = code.value) { _, _, _, _, _ -> } }
        compose.onNodeWithText("Mit vorhandenem Gerät verbinden").performScrollTo().performClick()
        compose.runOnIdle { code.value = "ABCD-EF23" }
        compose.onNodeWithText("ABCD-EF23").assertExists()
        compose.runOnIdle { code.value = null; problem.value = io.github.veritasx1.lichat.core.Account.LINK_REJECTED }
        compose.onNodeWithText("ABCD-EF23").assertDoesNotExist()
        compose.onNodeWithText(io.github.veritasx1.lichat.core.Account.LINK_REJECTED).assertExists()
        compose.onNodeWithText("Neuen Code anzeigen").assertExists()
    }

    /** Michelle 26.12.: a wrong code said nothing at all – the reason stands under the field, the code stays to be corrected. */
    @Test
    fun wrongLinkCodeIsExplained() {
        val linking = androidx.compose.runtime.mutableStateOf<String?>(null)
        val problem = androidx.compose.runtime.mutableStateOf<String?>(null)
        shot("6d2-geraete-falscher-code") {
            SettingsScreen(erika, false, true, {}, {}, {}, {}, devices = emptyList(), linking = linking.value, deviceProblem = problem.value,
                onAddDevice = { linking.value = "Warte auf das neue Gerät …"; problem.value = null })
        }
        compose.onNodeWithText("Geräte").performScrollTo().performClick()
        compose.onNodeWithText("Gerät hinzufügen …").performScrollTo().performClick()
        val field = compose.onNode(androidx.compose.ui.test.hasContentDescription("Code vom neuen Gerät"))
        field.performTextInput("ABCD-EF23")
        compose.onNodeWithText("Verbinden").performClick()
        compose.runOnIdle { linking.value = null; problem.value = io.github.veritasx1.lichat.core.Account.LINK_UNKNOWN }
        compose.onNodeWithText(io.github.veritasx1.lichat.core.Account.LINK_UNKNOWN).assertExists()
        field.assertExists()
        compose.onNodeWithText("ABCD-EF23").assertExists()
        compose.onNodeWithText("Verbinden").performClick()
        compose.runOnIdle { linking.value = null }                       // this time it worked
        field.assertDoesNotExist()
    }

    /** Michelle 26.12.: the keyboard covered the code field and „Verbinden“ – field, button and reason stay above it. */
    @Test
    fun linkCodeAboveTheKeyboard() {
        val problem = androidx.compose.runtime.mutableStateOf<String?>(null)
        var root: android.view.View? = null
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) {
            root = androidx.compose.ui.platform.LocalView.current
            SettingsScreen(erika, false, true, {}, {}, {}, {}, devices = emptyList(), deviceProblem = problem.value)
        } }
        compose.onNodeWithText("Geräte").performScrollTo().performClick()
        compose.onNodeWithText("Gerät hinzufügen …").performScrollTo().performClick()
        val field = compose.onNode(androidx.compose.ui.test.hasContentDescription("Code vom neuen Gerät"))
        field.performClick()
        compose.runOnIdle { problem.value = io.github.veritasx1.lichat.core.Account.LINK_UNKNOWN }
        val height = compose.runOnIdle { root!!.height }
        val keyboard = height / 2
        compose.runOnIdle {
            val type = androidx.core.view.WindowInsetsCompat.Type.ime()
            val insets = androidx.core.view.WindowInsetsCompat.Builder().setInsets(type, androidx.core.graphics.Insets.of(0, 0, 0, keyboard)).setVisible(type, true).build()
            androidx.core.view.ViewCompat.dispatchApplyWindowInsets(root!!.parent as android.view.View, insets)
        }
        compose.waitForIdle()
        for (node in listOf(field, compose.onNodeWithText("Verbinden"), compose.onNodeWithText(io.github.veritasx1.lichat.core.Account.LINK_UNKNOWN))) {
            val place = node.fetchSemanticsNode().let { it.positionInRoot.y to it.size.height }
            assertTrue("$place unter der Tastatur (ab ${height - keyboard})", place.first >= 0 && place.first + place.second <= height - keyboard)
            assertTrue("abgeschnitten", node.fetchSemanticsNode().boundsInRoot.height >= place.second - 1)
        }
    }

    /** The existing device asks; each button does only its own. */
    @Test
    fun linkIsConfirmed() {
        val answers = mutableListOf<String>()
        shot("7c3-koppeln-bestaetigen") { io.github.veritasx1.lichat.ui.LinkConfirm("042 917", onConnect = { answers += "ja" }, onReject = { answers += "nein" }) }
        compose.onNodeWithText("Nein").performClick()
        compose.onNodeWithText("Ja, gleiche Zahl").performClick()
        assertEquals(listOf("nein", "ja"), answers)
    }
    /** Both have to say it: until the other one has, it can still be broken off. */
    @Test
    fun linkWaitsForTheOther() {
        var off = 0
        shot("7c4-verbinden-warten") { io.github.veritasx1.lichat.ui.LinkConfirm("042 917", connecting = true, onConnect = { }, onReject = { off++ }) }
        compose.onNodeWithText("Ja, gleiche Zahl").assertDoesNotExist(); compose.onNodeWithText("Abbrechen").performClick(); assertEquals(1, off)
    }
    @Test
    fun linkNumberIsConfirmedHereToo() {
        var said = 0
        shot("7c5-verbinden-zahl-hier") { SetupScreen(true, null, linkCode = "ABCD-EF23", linkNumber = "042 917" to "erika", onNumberSame = { said++ }) { _, _, _, _, _ -> } }
        compose.onNodeWithText("Ja, gleiche Zahl").performScrollTo().performClick(); assertEquals(1, said)
    }

    /** Back out of a backup: nothing is chosen beforehand, each device has its own „Abmelden“, and „Später“ answers nothing. */
    @Test
    fun whichDevicesAreMine() {
        val all = listOf(io.github.veritasx1.lichat.core.Backups.ReturnDevice("a", 1_798_900_000), io.github.veritasx1.lichat.core.Backups.ReturnDevice("b", 1_798_000_000, true))
        val kept = mutableListOf<List<String>>(); var later = 0
        shot("7e-geraete-nach-rueckkehr") { io.github.veritasx1.lichat.ui.MyDevicesPage(1_798_500_000, all, null, false, { later++ }) { kept += it } }
        compose.onNodeWithText("Das sind meine Geräte").performScrollTo().performClick(); assertEquals(listOf(listOf("a", "b")), kept)
        compose.onAllNodesWithText("Abmelden")[0].performScrollTo().performClick(); compose.onNodeWithText("Das sind meine Geräte").performScrollTo().performClick(); assertEquals(listOf("b"), kept.last())
        compose.onNodeWithText("Abmelden").performScrollTo().performClick(); compose.onNodeWithText("Weiter").performScrollTo().performClick(); assertEquals(emptyList<String>(), kept.last())
        compose.onNodeWithText("Später").performScrollTo().performClick(); assertEquals(1, later); assertEquals(3, kept.size)
    }
    /** Asked again because one turned up meanwhile: it goes unless it is kept, the others stand as they were answered. */
    @Test
    fun oneMoreDeviceMeanwhile() {
        val all = listOf(io.github.veritasx1.lichat.core.Backups.ReturnDevice("neu", 1_798_950_000, fresh = true), io.github.veritasx1.lichat.core.Backups.ReturnDevice("a", 1_798_900_000), io.github.veritasx1.lichat.core.Backups.ReturnDevice("b", 1_798_000_000, true, off = true))
        val kept = mutableListOf<List<String>>()
        shot("7e3-geraet-dazugekommen") { io.github.veritasx1.lichat.ui.MyDevicesPage(1_798_500_000, all, null, false, { }) { kept += it } }
        compose.onNodeWithText("Das sind meine Geräte").performScrollTo().performClick(); assertEquals(listOf("a"), kept.last())
        compose.onAllNodesWithText("Behalten")[0].performScrollTo().performClick(); compose.onNodeWithText("Das sind meine Geräte").performScrollTo().performClick(); assertEquals(listOf("neu", "a"), kept.last())
    }
    @Test
    fun whichDevicesAreMineDark() = shot("7e2-geraete-dunkel", dark = true) { io.github.veritasx1.lichat.ui.MyDevicesPage(1_798_500_000, listOf(io.github.veritasx1.lichat.core.Backups.ReturnDevice("a", 0)), "Keine Verbindung zum Server", false, { }) { } }

    /** The lists do not go together: the last way out asks once more. */
    @Test
    fun listsDiffer() {
        val did = mutableListOf<String>()
        shot("7f-listen-passen-nicht") { io.github.veritasx1.lichat.ui.ListsDifferCard("Das kommt vor, wenn der Server selbst aus einer Sicherung zurückgeholt wurde. Geändert ist noch nichts.", { did += "verbinden" }, { did += "allein" }) { did += "ab" } }
        compose.onNodeWithText("Mit einem anderen Gerät verbinden").performClick(); compose.onNodeWithText("Nur dieses Gerät verwenden").performClick(); assertEquals(listOf("verbinden"), did)
        compose.onNodeWithText("Alle anderen Geräte abmelden?").assertExists(); compose.onNodeWithText("Abbrechen").performClick(); assertEquals(1, did.size)
        compose.onNodeWithText("Nur dieses Gerät verwenden").performClick(); compose.onNodeWithText("Abmelden").performClick(); assertEquals(listOf("verbinden", "allein"), did)
    }
    @Test
    fun listsDifferWithoutTheLastWay() {
        shot("7f2-listen-ohne-ausweg") { io.github.veritasx1.lichat.ui.ListsDifferCard("Geändert ist noch nichts.", { }, null) { } }
        compose.onNodeWithText("Nur dieses Gerät verwenden").assertDoesNotExist(); compose.onNodeWithText("Betreiber", substring = true).assertExists()
    }

    @Test
    fun switchRowsAreSwitches() {
        var on = false
        compose.setContent {
            CompositionLocalProvider(LocalPalette provides Palette(false)) {
                var state by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(false) }
                SettingsScreen(erika, false, true, {}, {}, {}, {}, receipts = state, onReceipts = { state = it; on = it })
            }
        }
        val row = compose.onNode(androidx.compose.ui.test.hasText("Lesebestätigungen senden").and(androidx.compose.ui.test.isToggleable())
            .or(androidx.compose.ui.test.isToggleable().and(androidx.compose.ui.test.hasAnyDescendant(androidx.compose.ui.test.hasText("Lesebestätigungen senden")))),
            useUnmergedTree = false)
        row.assertExists()
        row.assertIsOff()
        compose.onNodeWithText("Lesebestätigungen senden").performScrollTo().performClick()
        row.assertIsOn()
        org.junit.Assert.assertTrue(on)
    }

    /** 5c3cd71a: a tall screenshot as a staged photo – „Abbrechen“/„Fertig“ stay above it and work, back keeps the switches. */
    @Test
    fun tallPhotoSheetKeepsItsBar() {
        val bitmap = android.graphics.Bitmap.createBitmap(300, 2400, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(android.graphics.Color.rgb(90, 140, 220)) }
        val bytes = java.io.ByteArrayOutputStream().also { bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
        var result: Pair<Boolean, Boolean>? = null
        var back: androidx.activity.OnBackPressedDispatcher? = null
        shot("3h-hohes-foto") { back = androidx.activity.compose.LocalOnBackPressedDispatcherOwner.current?.onBackPressedDispatcher; io.github.veritasx1.lichat.ui.PhotoSendSheet(bytes, onCancel = {}, onMarkup = { _, _, _ -> }, confirm = "Fertig", backKeeps = true) { o, p, _ -> result = o to p } }
        val bar = compose.onNodeWithText("Fertig").fetchSemanticsNode().boundsInRoot
        val picture = compose.onNode(androidx.compose.ui.test.hasContentDescription("Foto")).fetchSemanticsNode().boundsInRoot
        org.junit.Assert.assertTrue("Foto ragt über die Kopfzeile: $picture / $bar", picture.top >= bar.bottom)
        compose.onNodeWithText("Verdeckt senden").performClick()
        compose.onNodeWithText("Fertig").performClick()
        org.junit.Assert.assertEquals(false to true, result)
        result = null
        compose.runOnUiThread { back!!.onBackPressed() }
        compose.waitForIdle()
        org.junit.Assert.assertEquals(false to true, result)
    }

    /** 32c97057: own test stickers only – coloured shapes made here, never pictures from the net. */
    private fun testSticker(color: Int, round: Boolean): ByteArray {
        val bitmap = android.graphics.Bitmap.createBitmap(512, 512, android.graphics.Bitmap.Config.ARGB_8888)
        val canvas = android.graphics.Canvas(bitmap)
        val paint = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply { this.color = color }
        if (round) canvas.drawCircle(256f, 256f, 220f, paint) else canvas.drawRoundRect(60f, 60f, 452f, 452f, 80f, 80f, paint)
        return io.github.veritasx1.lichat.core.StickerPictures.webp(bitmap)
    }

    private fun testPack(): io.github.veritasx1.lichat.core.StickerPack = io.github.veritasx1.lichat.core.Sticker.parseFiles(
        listOf(0xFFFF9500, 0xFF34C759, 0xFF0A84FF, 0xFFFF2D55, 0xFFAF52DE, 0xFFFFCC00).mapIndexed { i, c -> "$i.webp" to testSticker(c.toInt(), i % 2 == 0) },
        "Testformen", "datei")

    @Test
    fun stickerDrawer() {
        erika.stickers.addPack(testPack())
        erika.stickers.addOwn(testSticker(0xFF5856D6.toInt(), true))
        shot("9a-sticker-schublade") {
            io.github.veritasx1.lichat.ui.StickerDrawer(erika, 0, onSend = {}, onFromPhoto = {}, onImportFiles = {}, onImportFolder = {},
                onSignal = {}, onClose = {}, onChanged = {})
        }
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Sticker 1, tippen sendet", substring = true)).assertExists()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Paket Testformen")).performClick()
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Sticker „5“ aus Testformen", substring = true)).assertExists()
        if (out != null) com.github.takahirom.roborazzi.captureScreenRoboImage("$out/9a-sticker-paket-reiter.png")
    }

    @Test
    fun stickerDrawerDark() {
        erika.stickers.addPack(testPack())
        shot("9a-sticker-schublade-dunkel", dark = true) {
            io.github.veritasx1.lichat.ui.StickerDrawer(erika, 0, onSend = {}, onFromPhoto = {}, onImportFiles = {}, onImportFolder = {},
                onSignal = {}, onClose = {}, onChanged = {})
        }
    }

    /** 9eb91277: looking at an effect sends nothing, only „Senden“ does, and leaving sends nothing either. */
    @Test
    fun effectIsShownBeforeItIsSent() {
        val data = testSticker(0xFFFF9500.toInt(), true); val bitmap = android.graphics.BitmapFactory.decodeByteArray(data, 0, data.size)
        val sent = mutableListOf<Pair<String, String?>>(); var left = 0
        shot("9b-effekt-vorschau") { io.github.veritasx1.lichat.ui.EffectPreview(bitmap, "glaenzend", { left++ }) { own, whole -> sent += own to whole } }
        compose.onNodeWithContentDescription("Vorschau, Effekt Glänzend").assertExists()
        for (name in io.github.veritasx1.lichat.ui.EFFECT_NAMES.values) { compose.onNodeWithContentDescription("Effekt $name").performScrollTo().performClick(); compose.onNodeWithContentDescription("Vorschau, Effekt $name").assertExists() }
        compose.onNodeWithText("Abbrechen").performClick(); assertEquals(1, left); assertTrue(sent.isEmpty())
        compose.onNodeWithContentDescription("Effekt Wackelnd").performScrollTo().performClick(); compose.onNodeWithText("Senden").performClick(); assertEquals(listOf<Pair<String, String?>>("wackelpudding" to null), sent)
        compose.onNodeWithContentDescription("Effekt Original").performScrollTo().performClick(); compose.onNodeWithText("Senden").performClick(); assertEquals("" to null, sent.last())
        compose.onNodeWithContentDescription("Beim Senden Nachdrücklich").performScrollTo().performClick(); compose.onNodeWithContentDescription("Vorschau, Effekt Original, beim Senden Nachdrücklich").assertExists()
        compose.onNodeWithText("Senden").performClick(); assertEquals("" to "knall", sent.last()); assertEquals(3, sent.size)
    }

    /** Version 2: the effects as they look without sensors (tilt 0) – own test shape only. */
    @Test
    fun stickerEffects() {
        val bitmap = android.graphics.BitmapFactory.decodeByteArray(testSticker(0xFFFF9500.toInt(), true), 0, testSticker(0xFFFF9500.toInt(), true).size)
        shot("9d-sticker-effekte") {
            androidx.compose.foundation.layout.Column(androidx.compose.ui.Modifier.fillMaxSize().background(androidx.compose.ui.graphics.Color(0xFFF2F2F7))) {
                for (row in io.github.veritasx1.lichat.ui.EFFECT_NAMES.keys.filter { it.isNotEmpty() }.chunked(2)) androidx.compose.foundation.layout.Row {
                    for (effect in row) io.github.veritasx1.lichat.ui.EffectSticker(bitmap, effect,
                        androidx.compose.ui.Modifier.size(androidx.compose.ui.unit.Dp(180f)).padding(androidx.compose.ui.unit.Dp(12f)), live = false)
                }
            }
        }
    }

    @Test
    fun stickerPackPreview() = shot("9b-sticker-paket") {
        io.github.veritasx1.lichat.ui.StickerPackPreview(testPack(), onAdd = {}, onCancel = {})
    }

    @Test
    fun stickerMaker() {
        // a test photo with a burnt-in fake checkerboard (made here) – „Karo entfernen“ is chosen by itself
        val photo = android.graphics.Bitmap.createBitmap(640, 480, android.graphics.Bitmap.Config.ARGB_8888)
        for (y in 0 until 480) for (x in 0 until 640) photo.setPixel(x, y, if (((x / 16) + (y / 16)) % 2 == 0) 0xFFFFFFFF.toInt() else 0xFFCCCCCC.toInt())
        val canvas = android.graphics.Canvas(photo)
        canvas.drawCircle(320f, 240f, 150f, android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply { color = 0xFFFF3B30.toInt() })
        shot("9c-sticker-aus-foto") { io.github.veritasx1.lichat.ui.StickerMaker(photo, onCancel = {}, onDone = { _, _ -> }) }
        compose.onNodeWithText("Das Karomuster gehört zum Bild", substring = true).assertExists()
        compose.onNodeWithText("Fertig").assertExists()
    }

    /** The app icon as the system draws it (6b7128dc): in the round and the square cut-out, in one colour, in the status bar. */
    @Test
    fun symbol() = shot("app-symbol") {
        val context = androidx.compose.ui.platform.LocalContext.current
        androidx.compose.foundation.Canvas(androidx.compose.ui.Modifier.fillMaxSize()) {
            val canvas = drawContext.canvas.nativeCanvas
            val icon = context.getDrawable(R.mipmap.ic_launcher) as android.graphics.drawable.AdaptiveIconDrawable
            canvas.drawColor(android.graphics.Color.rgb(120, 120, 130))
            val size = this.size.width.toInt() / 2 - 40
            fun cut(x: Int, y: Int, radius: Float, draw: (android.graphics.Rect) -> Unit) {
                canvas.save()
                canvas.clipPath(android.graphics.Path().apply { addRoundRect(x.toFloat(), y.toFloat(), (x + size).toFloat(), (y + size).toFloat(), radius, radius, android.graphics.Path.Direction.CW) })
                val edge = size / 4       // 108 drawn, 72 of them seen
                draw(android.graphics.Rect(x - edge, y - edge, x + size + edge, y + size + edge))
                canvas.restore()
            }
            for ((i, radius) in listOf(size / 2f, size * 0.225f).withIndex()) {
                val x = 20 + i * (size + 40)
                cut(x, 40, radius) { r -> listOf(icon.background, icon.foreground).forEach { it.bounds = r; it.draw(canvas) } }
                cut(x, size + 100, radius) { r -> canvas.drawColor(android.graphics.Color.rgb(40, 60, 90)); icon.monochrome!!.let { it.bounds = r; it.draw(canvas) } }
            }
            var x = 20
            for (px in listOf(size, 24 * 3, 24 * 2, 24)) {
                context.getDrawable(R.drawable.ic_stat_lichat)!!.apply { setBounds(x, 2 * size + 160, x + px, 2 * size + 160 + px); draw(canvas) }
                x += px + 30
            }
        }
    }

    @Test
    fun setup() {
        shot("7-anmelden") { SetupScreen(false, null) { _, _, _, _, _ -> } }
        compose.onNodeWithText("Account erstellen").assertExists(); compose.onNodeWithText("Anmelden").assertDoesNotExist()
        for (word in listOf("Benutzername", "Vorname", "Server")) { compose.onNodeWithText(word).performTouchInput { click() }; compose.waitForIdle(); compose.onNodeWithContentDescription(word).assertIsFocused() }
    }

    /** ebc3d629: a taken user name – free ones to tap; the tapped one is what „Konto erstellen“ sends. */
    @Test
    fun setupSuggestions() {
        var sent = ""
        var to = ""
        shot("7d-name-vergeben") { SetupScreen(false, "„erika“ ist schon vergeben. Frei wären:", suggestions = listOf("erika.mueller", "erika.m", "erika2")) { s, _, n, _, _ -> sent = n; to = s } }
        compose.onNodeWithText("erika.m").performClick()
        // bf77cf96: no server from the factory – typed without https://, which is added
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Server")).performTextInput("chat.example.org")
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Einladung")).performTextInput("ABCD-EFGH")
        compose.onNodeWithText("Account erstellen").performClick()
        org.junit.Assert.assertEquals("erika.m", sent)
        org.junit.Assert.assertEquals("https://chat.example.org", to)
    }

    @Test
    fun explain() = shot("8-erklaerung") { ChatList(erika, 0, emptyMap(), null, false, {}, {}, {}, {}); Explain({}, {}) }

    /** 5ed660a9: while a question that has to be answered is there, nothing beside it does anything – the buttons in it do. */
    @Test
    fun nothingBehindAQuestion() {
        var behind = 0; var answered = 0; val which = androidx.compose.runtime.mutableStateOf(0)
        shot("8b-dahinter") {
            androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier.fillMaxSize().clickable { behind++ })
            when (which.value) { 1 -> Explain({ answered++ }, {}); 2 -> io.github.veritasx1.lichat.ui.MissingDevicesCard(1, {}, { answered++ }); 3 -> io.github.veritasx1.lichat.ui.CameBackCard("heute", {}, { answered++ }) }
        }
        fun beside() { for (at in listOf(Offset(8f, 8f), Offset(60f, 60f))) compose.onRoot().performTouchInput { click(at) }; compose.waitForIdle() }
        beside(); assertEquals("without one", 2, behind)
        for ((i, yes) in listOf("Weiter", "Behalten", "Das war ich").withIndex()) {
            which.value = i + 1; compose.waitForIdle(); beside(); assertEquals(yes, 2, behind)
            compose.onNodeWithText(yes).performClick(); compose.waitForIdle(); assertEquals(yes, i + 1, answered); assertEquals(yes, 2, behind)
        }
    }

    /** Card e18e7a37: every own combination and some of the palettes, light and dark. */
    @Test
    fun colourCombinations() {
        val schemes = io.github.veritasx1.lichat.ui.Schemes.of(org.robolectric.RuntimeEnvironment.getApplication())
        var look by androidx.compose.runtime.mutableStateOf("blau" to false)
        var page by androidx.compose.runtime.mutableStateOf(0)
        compose.setContent {
            CompositionLocalProvider(LocalPalette provides io.github.veritasx1.lichat.ui.paletteFor(org.robolectric.RuntimeEnvironment.getApplication(), look.first, look.second)) {
                when (page) {
                    0 -> ChatList(erika, 0, mapOf(group to 1), null, true, {}, {}, {}, {})
                    1 -> ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> })
                    2 -> SettingsScreen(erika, true, false, {}, {}, {}, {})
                    else -> io.github.veritasx1.lichat.ui.LookScreen("auto", look.first, look.second, {}, {}, {})
                }
            }
        }
        for (id in schemes.own.map { it.id } + schemes.more.filterIndexed { i, _ -> i % 35 == 3 }.map { it.id }) for (dark in listOf(false, true)) for (p in 0..3) {
            look = id to dark; page = p
            compose.waitForIdle()
            if (out != null) captureScreenRoboImage("$out/farben/$id-${if (dark) "dunkel" else "hell"}-$p.png")
        }
    }

    @Test
    fun lookPage() {
        var mode by androidx.compose.runtime.mutableStateOf("auto")
        var chosen by androidx.compose.runtime.mutableStateOf("blau")
        val context = org.robolectric.RuntimeEnvironment.getApplication()
        compose.setContent {
            CompositionLocalProvider(LocalPalette provides io.github.veritasx1.lichat.ui.paletteFor(context, chosen, mode == "dunkel")) {
                io.github.veritasx1.lichat.ui.LookScreen(mode, chosen, mode == "dunkel", { mode = it }, { chosen = it }, {})
            }
        }
        compose.onNodeWithText("Dunkel").performClick()
        assertEquals("dunkel", mode)
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Petrol")).performClick()
        assertEquals("petrol", chosen)
        val list = compose.onNode(androidx.compose.ui.test.hasScrollToNodeAction())
        list.performScrollToNode(androidx.compose.ui.test.hasText("Weitere Farben anzeigen"))
        compose.onNodeWithText("Weitere Farben anzeigen").performClick()
        list.performScrollToNode(androidx.compose.ui.test.hasContentDescription("Palette suchen"))
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Palette suchen")).performTextInput("dracula")
        compose.waitForIdle()
        list.performScrollToNode(androidx.compose.ui.test.hasContentDescription("Dracula"))
        compose.onNode(androidx.compose.ui.test.hasContentDescription("Dracula")).performClick()
        assertEquals("ptyxis-dracula", chosen)
        if (out != null) captureScreenRoboImage("$out/farben/seite-suche.png")
    }

    /** Olaf 26.12.: the own name was lost without the keyboard's ✓ – kept on leaving the fields, the page or LiChat, sent once. */
    @Test
    fun namesAreKeptOnLeaving() {
        val sent = mutableListOf<String>()
        var page by androidx.compose.runtime.mutableStateOf("einstellungen")
        val owner = object : androidx.lifecycle.LifecycleOwner {
            val registry = androidx.lifecycle.LifecycleRegistry.createUnsafe(this)
            override val lifecycle get() = registry
        }
        owner.registry.currentState = androidx.lifecycle.Lifecycle.State.RESUMED
        @Suppress("DEPRECATION")
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false), androidx.compose.ui.platform.LocalLifecycleOwner provides owner) {
            when (page) {
                "einstellungen" -> SettingsScreen(erika, false, false, {}, {}, {}, {}, onName = { f, l -> sent += "$f|$l" })
                "gruppe" -> Details(erika, group, 0, {}, {}, io.github.veritasx1.lichat.ui.GroupActions(rename = { sent += it }))
            }
        } }
        fun field(name: String) = compose.onNode(androidx.compose.ui.test.hasContentDescription(name) and androidx.compose.ui.test.hasSetTextAction())
        field("Vorname").performTextInput("Erika")
        field("Nachname").performTextInput("Mustermann")
        compose.waitForIdle()
        assertEquals("zwischen den Feldern noch nichts", emptyList<String>(), sent)
        compose.onNodeWithText("Mustermann").performImeAction()      // ✓ leaves the fields
        compose.waitForIdle()
        assertEquals(listOf("Erika|Mustermann"), sent)
        page = "liste"; compose.waitForIdle()
        assertEquals("beim Schließen nicht noch einmal", 1, sent.size)
        sent.clear(); page = "einstellungen"; compose.waitForIdle()
        page = "liste"; compose.waitForIdle()
        assertEquals("ohne Änderung nichts", emptyList<String>(), sent)
        page = "einstellungen"; compose.waitForIdle()
        field("Vorname").performTextInput("Max")
        compose.waitForIdle()
        compose.runOnIdle { owner.registry.currentState = androidx.lifecycle.Lifecycle.State.CREATED }
        assertEquals("im Hintergrund", listOf("Max|"), sent)
        page = "liste"; compose.waitForIdle()
        assertEquals("nicht zweimal", 1, sent.size)
        sent.clear(); page = "gruppe"; compose.waitForIdle()
        field("Gruppenname").performTextInput("Neu ")
        page = "liste"; compose.waitForIdle()
        assertEquals(1, sent.size); assertTrue(sent[0], "Neu" in sent[0])
    }
}
