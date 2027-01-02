package io.github.veritasx1.lichat

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.lichat.core.*
import io.github.veritasx1.lichat.ui.*
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.nio.file.Files

/** The Fediverse on the screen (ui/FediView.kt, a18c028c): never in doubt which net, and only what there is over there. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class FediUiTest {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("lichat.shots")
    private val root: File = Files.createTempDirectory("lichat-fedi-ui").toFile()
    private lateinit var net: FediNet
    private lateinit var erika: Account
    private lateinit var cid: String
    private val max = "https://b.test/users/max"
    private var version by mutableStateOf(0)

    @Before
    fun start() {
        net = FediNet(root); erika = net.person("erika")
        erika.fedi.turnOn("Erika Mustermann")
        cid = erika.fedi.start(FediPerson("max@b.test", max, "Max Mustermann"))
        comes("1", "Hallo Erika! *kein Fett* und _kein Kursiv_, mehr auf https://b.test/seite", 1)
        comes("2", "Der Mörder ist der Gärtner.", 2) { put("hinweis", "Ende des Films") }
        comes("3", "Schau mal", 3) { put("anhaenge", JSONArray().put(JSONObject().put("art", "bild").put("url", "https://bilder.b.test/1.jpg").put("alt", "Ein Leuchtturm im Abendlicht"))) }
    }

    @After fun stop() = net.stop()

    private fun comes(id: String, text: String, at: Int, who: String = "max", more: JSONObject.() -> Unit = {}) = synchronized(erika.lock) {
        erika.fedi.take(JSONObject().put("t", "nachricht").put("adresse", "$who@b.test").put("wer", "https://b.test/users/$who").put("name", if (who == "max") "Max Mustermann" else "Moritz Mustermann")
            .put("id", "https://b.test/$id").put("at", System.currentTimeMillis() / 1000 - 600 + at).put("text", text).apply(more)) }

    private fun shot(name: String) { compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/fediverse-$name.png") }
    private fun show(dark: Boolean = false, palette: Palette = Palette(dark), screen: @Composable () -> Unit) = compose.setContent {
        CompositionLocalProvider(LocalPalette provides palette) { Box(Modifier.fillMaxSize().background(palette().background)) { screen() } } }
    private fun text(part: String) = compose.onNodeWithText(part, substring = true)
    private fun messages() = erika.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }

    @Test
    fun aConversation() {
        val sent = mutableListOf<Pair<String, String?>>()
        synchronized(erika.lock) { erika.chat(cid).getJSONArray("messages").put(JSONObject().put("mid", "a".repeat(16)).put("from", "erika").put("at", System.currentTimeMillis() / 1000).put("text", "Guten Tag *Max*")
            .put("netz", FEDI_NET).put("status", "fehler").put("gescheitert", "nicht_erreichbar")) }
        var again: String? = null
        show { ChatScreen(erika, cid, version, null, {}, {}, { t, r -> sent += t to r }, AttachmentActions(plus = {}, micStart = {}, retry = { again = it })) }
        text("max@b.test").assertIsDisplayed(); text(OPEN_LINE).assertIsDisplayed()
        text("*kein Fett* und _kein Kursiv_").assertIsDisplayed()
        text("Gärtner").assertDoesNotExist(); text("entfernt").assertDoesNotExist()
        shot("gespraech")
        text("Inhaltswarnung: Ende des Films").performClick(); text("Gärtner").assertIsDisplayed()
        text("Verbergen").performClick(); text("Gärtner").assertDoesNotExist()
        text("Bild auf bilder.b.test öffnen …").performClick()
        text("https://bilder.b.test/1.jpg").assertIsDisplayed(); text("bilder.b.test erfährt dabei deine Internet-Adresse.").assertIsDisplayed()
        text("Abbrechen").performClick()
        text("Nicht zugestellt:").performClick(); assertEquals("a".repeat(16), again)
        compose.onNodeWithContentDescription("Anhang").assertDoesNotExist(); compose.onNodeWithContentDescription("Sprachnachricht aufnehmen").assertDoesNotExist()
        val input = compose.onNodeWithContentDescription("Fediverse-Nachricht, unverschlüsselt")
        input.performTextInput("x".repeat(5001)); compose.onNodeWithContentDescription("Senden").performClick()
        assertEquals("too long: nothing goes, nothing typed is lost", 0, sent.size); text("höchstens 5000 Zeichen").assertIsDisplayed()
        input.performTextReplacement("Bis bald"); compose.onNodeWithContentDescription("Senden").performClick()
        assertEquals(listOf<Pair<String, String?>>("Bis bald" to null), sent)
        // the menu: copying and deleting, nothing else
        text("Guten Tag *Max*").performTouchInput { longClick() }
        text("Kopieren").assertIsDisplayed(); text("Auf diesem Gerät löschen").assertIsDisplayed()
        for (none in listOf("Antworten", "Weiterleiten", "Teilen …", "Markieren", "Anheften", "Info", "Text auswählen", "Nachricht zurückziehen")) compose.onNodeWithText(none).assertDoesNotExist()
        compose.onNodeWithContentDescription("Anderes Emoji").assertDoesNotExist()
        shot("menue")
    }

    /** The Fediverse never looks like LiChat, whatever colours are chosen: shared/farben/fediverse-faelle.json, the same on Ubuntu. */
    @Test
    fun itsColourInEveryCombination() {
        val shared = generateSequence(java.io.File("").absoluteFile) { it.parentFile }.map { java.io.File(it, "shared/farben") }.first { it.isDirectory }
        val cases = JSONObject(java.io.File(shared, "fediverse-faelle.json").readText())
        val all = Schemes(java.io.File(shared, "farben.json").readText())
        val moved = mutableListOf<String>()
        for (scheme in all.own + all.more) for (dark in listOf(false, true)) {
            val shades = scheme.shades(dark)?.takeIf { it.dark == dark } ?: continue
            val palette = Palette(dark, shades, scheme.foreign)
            val name = "${scheme.id} ${if (dark) "dunkel" else "hell"}"
            if (palette.fediFill == FEDI_OTHER) moved += name
            for (other in listOf(palette.mine, palette.theirs)) assertTrue(name, distance(palette.fediFill, other) >= cases.getDouble("abstand"))
            assertEquals(palette.fediFill, palette.fediverse().mine); assertTrue(contrast(palette.fediFill, palette.fediverse().onMine) >= 4.5f)
        }
        val wanted = cases.getJSONArray("betroffen").let { l -> (0 until l.length()).map { l.getString(it) } }
        assertEquals(wanted.sorted(), moved.sorted())
    }

    @Test
    fun darkAndWithAnotherPalette() {
        var palette by mutableStateOf(Palette(true))
        compose.setContent { CompositionLocalProvider(LocalPalette provides palette) { ChatScreen(erika, cid, version, null, {}, {}, { _, _ -> }) } }
        shot("gespraech-dunkel")
        val context = RuntimeEnvironment.getApplication()
        for (scheme in Schemes.of(context).let { it.own + it.more }) for (dark in listOf(false, true)) {
            val p = paletteFor(context, scheme.id, dark).fediverse()
            assertTrue(p.mine == FEDI_COLOR || p.mine == FEDI_OTHER)
            assertTrue(scheme.id, contrast(p.onMine, p.mine) >= 4.5f && p.surfaces.all { contrast(p.fedi, it) >= 4.5f })
        }
        palette = paletteFor(context, Schemes.of(context).own.last().id, false)
        shot("gespraech-palette")
        erika.fedi.turnOff(); version++
        text("Das Fediverse ist bei dir ausgeschaltet. Dieses Gespräch bleibt lesbar.").assertIsDisplayed()
        compose.onNodeWithContentDescription("Fediverse-Nachricht, unverschlüsselt").assertDoesNotExist()
        shot("aus")
    }

    @Test
    fun theListAndForwarding() {
        val bernd = net.person("bernd"); val pair = erika.start(listOf("bernd")); erika.send(pair, "Bis später"); bernd.fetch()
        comes("9", "Kennst du mich?", 5, "moritz")
        var page by mutableStateOf("liste"); var picked: String? = null
        show { if (page == "liste") ChatList(erika, version, emptyMap(), null, true, {}, {}, {}, {}) else ForwardSheet(erika, "", { picked = it }, {}) }
        compose.onNodeWithContentDescription(OPEN_LINE, useUnmergedTree = true).assertExists()
        text("1 Anfrage").assertIsDisplayed(); text("Moritz").assertDoesNotExist()
        shot("liste")
        page = "weiter"
        text("Max Mustermann").assertDoesNotExist(); text("bernd").performClick(); assertEquals("a tap only chooses", null, picked); text("Senden").performClick(); assertEquals(pair, picked)
    }

    /** f7ee5e73: a photo as the very first message. */
    @Test
    fun aNewMessageCanBeginWithAPhoto() {
        val begun = mutableListOf<Pair<List<String>, String>>()
        show { NewMessage(null, {}, listOf("bernd" to "Bernd"), onAttach = { names, text -> begun += names to text }) { _, _ -> } }
        compose.onNodeWithContentDescription("Anhang").performClick()
        text("An wen? Benutzernamen eintragen.").assertIsDisplayed(); assertEquals(0, begun.size)
        compose.onNodeWithContentDescription("An").performTextInput("Bernd, erika"); compose.onNodeWithContentDescription("Nachricht").performTextInput("Schau mal")
        compose.onNodeWithContentDescription("Anhang").performClick()
        assertEquals(listOf(listOf("bernd", "erika") to "Schau mal"), begun)
        text("An wen? Benutzernamen eintragen.").assertDoesNotExist()
    }

    @Test
    fun aNewMessage() {
        val asked = mutableListOf<Pair<String, String>>(); val inside = mutableListOf<List<String>>()
        var ready by mutableStateOf(false)
        show { NewMessage(null, {}, listOf("bernd" to "Bernd"), onFedi = if (ready) ({ a, t -> asked += a to t }) else null) { names, _ -> inside += names } }
        text("Fediverse").assertDoesNotExist()
        ready = true
        compose.onNodeWithContentDescription("LiChat, verschlüsselt").assertIsSelected()
        compose.onNodeWithContentDescription("An").performTextInput("max@b.test")
        compose.onNodeWithContentDescription("Nachricht").performTextInput("Hallo"); compose.onNodeWithContentDescription("Senden").performClick()
        assertEquals("an address decides nothing", listOf(listOf("max@b.test")) to 0, inside to asked.size)
        compose.onNodeWithContentDescription("Fediverse, unverschlüsselt").performClick()
        text(OPEN_LINE).assertIsDisplayed(); text("Bernd").assertDoesNotExist()
        compose.onNodeWithContentDescription("Fediverse-Nachricht, unverschlüsselt").performTextInput("Hallo Max"); compose.onNodeWithContentDescription("Senden").performClick()
        assertEquals(listOf("max@b.test" to "Hallo Max") to 1, asked to inside.size)
        text("Hallo Max").assertIsDisplayed()
        shot("neu")
        compose.onNodeWithContentDescription("An").performTextClearance(); compose.onNodeWithContentDescription("Senden").performClick()
        text("An wen?").assertIsDisplayed(); assertEquals(1, asked.size)
    }

    @Test
    fun requestsAndDetails() {
        comes("9", "Geheimer Text", 5, "moritz")
        val answers = mutableListOf<String>(); val blocked = mutableListOf<Triple<String, Boolean, String>>()
        var page by mutableStateOf("anfragen")
        show { if (page == "anfragen") RequestsScreen(emptyList(), false, null, {}, {}, {}, { _, _ -> }, fedi = fediRequests(erika), onFedi = { r, a -> answers += "${r.address} $a" })
            else Details(erika, cid, version, {}, {}, GroupActions(fediBlock = { w, on, who -> blocked += Triple(w, on, who) })) }
        text("Aus dem Fediverse · unverschlüsselt").assertIsDisplayed(); text("moritz@b.test").assertIsDisplayed(); text("Geheimer Text").assertDoesNotExist()
        for (b in listOf("Annehmen", "Löschen", "Blockieren")) text(b).performClick()
        assertEquals(listOf("moritz@b.test annehmen", "moritz@b.test loeschen", "moritz@b.test blockieren"), answers)
        shot("anfragen")
        page = "info"
        text("verlass dich auf die Adresse").assertIsDisplayed(); text("SICHERHEITSCODE").assertDoesNotExist()
        text("max@b.test blockieren").performClick(); text("Alle von b.test blockieren").performClick()
        assertEquals(listOf(Triple("max@b.test", true, max), Triple("b.test", true, max)), blocked)
        shot("info")
    }

    @Test
    fun settings() {
        erika.fedi.block("moritz@c.test")
        val done = mutableListOf<String>()
        var page by mutableStateOf("ein")
        show { when (page) {
            "ein" -> Column { FediSettings(erika, version, false, {}, { done += "aus" }, { done += "weg" }, { done += it }, { done += "frei $it" }) }
            "an" -> FediOnCard("Erika Mustermann", false, null, {}) { done += "an $it" }
            "aus" -> FediOffCard({}) { done += "wirklich" }
            else -> FediLeaveCard("erika@lichat.test", {}) { done += "für immer" }
        } }
        text("erika@lichat.test").assertIsDisplayed(); text("Ändern").assertIsNotEnabled()
        compose.onNodeWithContentDescription("Öffentlicher Name").performTextReplacement("Erika M."); text("Ändern").performClick()
        text("Zulassen").performClick(); text("Fediverse ausschalten …").performClick(); text("Profil endgültig löschen …").performClick()
        shot("einstellungen")
        page = "an"; compose.waitForIdle(); text("Dein Name und deine Adresse werden öffentlich.").assertIsDisplayed(); shot("einschalten"); text("Einschalten").let { compose.onNodeWithText("Einschalten").performClick() }
        page = "aus"; compose.waitForIdle(); shot("ausschalten"); compose.onNodeWithText("Ausschalten").performClick()
        page = "weg"; compose.waitForIdle(); text("Auf manchen Servern kannst du als erika@lichat.test danach niemanden mehr erreichen").assertIsDisplayed()
        shot("loeschen"); compose.onNodeWithText("Endgültig löschen").performClick()
        assertEquals(listOf("Erika M.", "frei moritz@c.test", "aus", "weg", "an Erika Mustermann", "wirklich", "für immer"), done)
        erika.fedi.turnOff(); page = "ein"; version++; compose.waitForIdle()
        text("Einschalten …").assertIsDisplayed(); text("Profil endgültig löschen …").assertIsDisplayed(); text("damit deine Kontakte dich").assertIsDisplayed(); shot("einstellungen-pause")
    }

    /** With large letters nothing is cut off: the card scrolls, and its buttons can be reached. */
    @Test
    @Config(qualifiers = "w320dp-h480dp-xhdpi", fontScale = 1.5f)
    fun theListWithLargeLetters() {
        show { ChatList(erika, version, emptyMap(), null, true, {}, {}, {}, {}) }
        for (word in listOf("Einstellungen", "Filter")) compose.onNodeWithText(word).fetchSemanticsNode().let {
            assertEquals("$word is not cut off", it.size.height.toFloat(), it.boundsInRoot.height, 1f)
            val lines = mutableListOf<androidx.compose.ui.text.TextLayoutResult>()
            compose.onNodeWithText(word).performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.GetTextLayoutResult) { get -> get(lines) }
            assertFalse(word, lines.single().didOverflowHeight)
        }
        shot("liste-gross")
    }

    @Test
    @Config(qualifiers = "w320dp-h480dp-xhdpi", fontScale = 1.5f)
    fun smallScreenLargeLetters() {
        var on: String? = null
        show { FediOnCard("Erika Mustermann", false, null, {}) { on = it } }
        repeat(4) { text("Deine Gespräche in LiChat").performTouchInput { swipe(center, center - androidx.compose.ui.geometry.Offset(0f, 600f), 200) }; compose.waitForIdle() }          // as somebody would
        shot("einschalten-gross")
        compose.onNodeWithText("Einschalten").fetchSemanticsNode().let { assertEquals("not only its edge", it.size.height.toFloat(), it.boundsInRoot.height, 1f) }
        compose.onNodeWithText("Einschalten").performClick(); assertEquals("Erika Mustermann", on)
        val lines = mutableListOf<androidx.compose.ui.text.TextLayoutResult>()
        compose.onNodeWithText("Einschalten").performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.GetTextLayoutResult) { it(lines) }
        assertEquals("on one line, not squeezed", 1, lines.single().lineCount); assertTrue(lines.single().multiParagraph.width >= lines.single().getLineRight(0) - 1)
    }

    @Test
    fun theNotificationSaysIt() {
        val context = RuntimeEnvironment.getApplication()
        Notifications.channels(context)
        val news = News(cid, News.Kind.Text, "fedi:max@b.test", "*Hallo*", 1)
        Notifications.message(context, news, "Max Mustermann (max@b.test)", net = OPEN_LINE)
        val manager = Shadows.shadowOf(context.getSystemService(android.app.NotificationManager::class.java))
        val extras = manager.allNotifications.single().extras
        assertEquals(OPEN_LINE, extras.getCharSequence("android.subText").toString())
        assertTrue(messages().isNotEmpty())
    }
}
