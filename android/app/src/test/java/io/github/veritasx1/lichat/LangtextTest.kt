package io.github.veritasx1.lichat

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.lichat.core.*
import io.github.veritasx1.lichat.ui.*
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** 198a12be: very long texts – the limit and the pieces (shared/langtext/faelle.json, as on Ubuntu), what a real server takes, and the screen. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class LangtextTest : WithServer() {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("lichat.shots")
    private fun JSONArray.all() = (0 until length()).map { getJSONObject(it) }
    private fun text(c: JSONObject) = c.getJSONArray("text").let { all -> (0 until all.length()).joinToString("") { all.getJSONArray(it).let { one -> one.getString(0).repeat(one.getInt(1)) } } }
    private val cases by lazy { JSONObject(File(repo, "shared/langtext/faelle.json").readText()) }

    @Test fun weightAndPieces() {
        for (c in cases.getJSONArray("gewicht").all()) { assertEquals(c.getString("name"), c.getInt("gewicht"), Langtext.weight(text(c))); assertEquals(c.getString("name"), c.getBoolean("passt"), Langtext.fits(text(c))) }
        for (c in cases.getJSONArray("abschnitte").all()) {
            val links = c.getJSONArray("links").let { l -> (0 until l.length()).map { l.getJSONArray(it).getInt(0) to l.getJSONArray(it).getInt(1) } }
            val wanted = c.getJSONArray("erwartet").let { l -> (0 until l.length()).map { l.getJSONArray(it).getInt(0) to l.getJSONArray(it).getInt(1) } }
            assertEquals(c.getString("name"), wanted, Langtext.pieces(text(c), links, c.getInt("groesse")))
        }
        val emoji = "😀".repeat(4000)
        assertEquals(emoji, Langtext.pieces(emoji, emptyList(), 2999).onEach { (a, _) -> assertFalse(emoji[a].isLowSurrogate()) }.joinToString("") { emoji.substring(it.first, it.second) })
    }

    @Test fun neverTooLight() {
        val some = java.util.Random(1); val from = listOf("a", "b", " ", "\"", "\\", "/", "\n", "\r", "\t", "\b", "\u000c", "ü", "ß", "€", "😀", "\u2028", "\u007f", "\u0001")
        repeat(300) { val made = (1..60).joinToString("") { from[some.nextInt(from.size)] }
            assertTrue(made, Langtext.weight(made) >= JSONObject().put("t", made).toString().toByteArray().size - 8) }
    }

    @Test fun nothingCoveredOpensAndNoAddressIsShortened() {
        val covered = "wort ".repeat(590) + "||" + "geheim ".repeat(100).trim() + "|| ende"
        val (plain, spans) = Langtext.shown(covered, Langtext.start(covered))
        assertEquals(listOf(plain.indexOf("geheim") to plain.length), spans.filter { it.kind == "spoiler" }.map { it.start to it.end })
        assertFalse("geheim" in coveredForReader(covered, false, Langtext.start(covered)))
        val whole = "https://beispiel.test/" + "x".repeat(50)
        for (made in listOf("wort ".repeat(598) + whole + " ende", "wort ".repeat(598) + "[Titel der Seite]($whole) ende" + " wort".repeat(20))) {
            val targets = Langtext.parts(made).also { assertTrue(it.size > 1) }.flatMap { part ->
                val shown = formattedText(made, androidx.compose.ui.graphics.Color.Blue, androidx.compose.ui.graphics.Color.Black, false, part = part)
                shown.getLinkAnnotations(0, shown.length).map { (it.item as? androidx.compose.ui.text.LinkAnnotation.Url)?.url ?: (it.item as androidx.compose.ui.text.LinkAnnotation.Clickable).tag } }
            assertEquals(listOf(whole), targets)
        }
    }

    @Test fun sent() {
        val erika = person("erika"); val max = person("max"); val cid = erika.start(listOf("max"), "")
        max.fetch(); erika.fetch()
        fun last() = max.chat(cid).getJSONArray("messages").all().last().getString("text")
        for ((letter, each) in listOf("a" to 1, "ä" to 2, "😀" to 4, "\"" to 2, "/" to 2, "x\n" to 3)) {
            val made = letter.repeat(Langtext.MOST / each - 1).trim()
            erika.send(cid, made); max.fetch(); assertEquals(letter, made, last())
        }
        val before = erika.chat(cid).getJSONArray("messages").length()
        assertEquals(Langtext.TOO_LONG, assertThrows(LiChatException::class.java) { erika.send(cid, "ä".repeat(Langtext.MOST / 2 + 1), defer = true) }.message)
        assertEquals(before, erika.chat(cid).getJSONArray("messages").length())
        val mid = erika.chat(cid).getJSONArray("messages").all().last().getString("mid")
        assertThrows(LiChatException::class.java) { erika.edit(cid, mid, "a".repeat(Langtext.MOST + 1)) }
        erika.openNotes(); erika.send(NOTES, "a".repeat(Langtext.MOST + 1))          // a note may be longer
    }

    private fun shot(name: String) { compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/langtext-$name.png") }

    @Test fun onTheScreen() {
        val erika = person("erika"); person("max"); val cid = erika.start(listOf("max"), "")
        val long = "Ein Satz mit *fetten* Worten.\n".repeat(300) + "||Das Geheimnis||" + "\nNoch eine Zeile über das Wetter.".repeat(3500)
        synchronized(erika.lock) { erika.chat(cid).getJSONArray("messages").put(JSONObject().put("mid", "a".repeat(16)).put("from", "max").put("at", System.currentTimeMillis() / 1000).put("text", long)) }
        val sent = mutableListOf<String>(); val files = mutableListOf<String>(); val began = System.nanoTime()
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) { Box(Modifier.fillMaxSize().background(palette().background)) {
            ChatScreen(erika, cid, 0, null, {}, {}, { t, _ -> sent += t }, onSendWith = { t, _, _, _, _ -> sent += t }, more = MoreActions(textFile = { files += it })) } } }
        compose.onNodeWithText("Ganzen Text zeigen").assertIsDisplayed()
        println("${long.length} Zeichen, Bild nach ${(System.nanoTime() - began) / 1_000_000} ms (JVM)")
        compose.onAllNodes(SemanticsMatcher("too much laid out") { n -> n.config.getOrNull(SemanticsProperties.Text)?.any { it.length > Langtext.SHOWN } == true }).assertCountEquals(0)
        shot("blase")
        compose.onNodeWithText("Ganzen Text zeigen").performClick()
        compose.onNodeWithText("Ganzer Text").assertIsDisplayed(); shot("seite")
        compose.onNode(hasScrollToIndexAction() and hasAnyAncestor(isDialog())).performScrollToNode(hasContentDescription(INK_WORDS, substring = true))
        compose.onAllNodesWithText("Das Geheimnis", substring = true).assertCountEquals(0)
        compose.onNode(hasContentDescription(INK_WORDS, substring = true) and hasAnyAncestor(isDialog())).performClick()
        compose.onNodeWithText("Das Geheimnis", substring = true).assertExists()
        compose.onNodeWithText("Fertig").performClick()

        // too long: „Abbrechen“ leaves it in the field, as a file it goes whole
        val field = hasSetTextAction(); val large = "Das ist ein langer Satz. ".repeat(8100).trim()
        fun type(t: String) = compose.onNode(field).performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.SetText) { it(androidx.compose.ui.text.AnnotatedString(t)) }
        fun typed() = compose.onNode(field).fetchSemanticsNode().config[SemanticsProperties.EditableText].text
        type(large)
        compose.onNodeWithContentDescription("Senden").performClick()
        compose.onNodeWithText("Der Text ist zu lang für eine Nachricht").assertIsDisplayed(); shot("frage")
        compose.onNodeWithText("Abbrechen").performClick()
        assertEquals(large, typed()); assertTrue(sent.isEmpty())
        compose.onNodeWithContentDescription("Senden").performTouchInput { longClick() }          // silent: a file would go at once and loudly, none is offered
        compose.onNodeWithText("Lautlos senden").performClick()
        compose.onNodeWithText("Der Text ist zu lang für eine Nachricht").assertIsDisplayed()
        compose.onAllNodesWithText("Als Datei senden").assertCountEquals(0)
        compose.onNodeWithText("OK").performClick()
        assertEquals(large, typed()); assertTrue(sent.isEmpty() && files.isEmpty())
        compose.onNodeWithContentDescription("Senden").performClick()
        compose.onNodeWithText("Als Datei senden").performClick()
        compose.waitForIdle()
        assertEquals(listOf(large), files); assertEquals("", typed()); assertTrue(sent.isEmpty())
        type("kurz"); compose.onNodeWithContentDescription("Senden").performClick()
        compose.waitForIdle(); assertEquals(listOf("kurz"), sent)
    }
}
