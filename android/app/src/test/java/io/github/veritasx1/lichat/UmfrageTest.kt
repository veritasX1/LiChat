package io.github.veritasx1.lichat

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.dp
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.lichat.core.Umfrage
import io.github.veritasx1.lichat.core.describe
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

/** Polls (f076): what counts as one, that every device counts the same, and the screens. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class UmfrageTest {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("lichat.shots")

    private fun poll(vararg answers: Any, question: Any = "Wann grillen wir?", several: Any = false) =
        JSONObject().put("frage", question).put("antworten", JSONArray(answers.toList())).put("mehrfach", several)
    private fun message(poll: JSONObject = poll("Freitag", "Samstag", "Sonntag")) = JSONObject().put("mid", "0".repeat(16)).put("from", "erika").put("at", 100).put("text", Umfrage.text(poll)).put("umfrage", poll)

    @Test
    fun onlyAProperPollIsOne() {
        assertNotNull(Umfrage.checked(poll("a", "b")))
        assertNotNull("capital letters differ", Umfrage.checked(poll("a", "A")))
        assertNotNull("counted in characters, not in halves", Umfrage.checked(poll("😀".repeat(100), "b")))
        for (bad in listOf(poll("a"), poll("a", "a"), poll("a", ""), poll("a", " b"), poll("a", "b\nc"), poll("a", "b\u2028c"), poll("a", "b\u0007"), poll("a", 1), poll("a", "b", question = ""),
            poll("a", "b", question = "x".repeat(201)), poll("a", "x".repeat(101)), poll("a", "b", several = "true"), poll("a", "b", several = 1), poll(*Array(13) { "$it" }))) assertNull(bad.toString(), Umfrage.checked(bad))
        val good = poll("a", "b")
        assertNotNull(Umfrage.received(JSONObject().put("text", Umfrage.text(good)).put("umfrage", good)))
        assertNull("words and poll say different things", Umfrage.received(JSONObject().put("text", "Umfrage: Etwas anderes?\n• a\n• b").put("umfrage", good)))
        assertEquals("Umfrage: Wann grillen wir?\n• a\n• b", Umfrage.text(good))
        assertEquals("Umfrage: Wann grillen wir?", describe(message(good)))
        assertEquals("a b", Umfrage.typed("a\nb", 100)); assertEquals("😀😀", Umfrage.typed("😀😀😀", 2))
    }

    @Test
    fun aChoiceIsStrict() {
        val one = poll("a", "b", "c"); val many = poll("a", "b", "c", several = true)
        assertEquals(listOf(0, 2), Umfrage.choice(many, JSONArray("[2,0]")))
        assertEquals(emptyList<Int>(), Umfrage.choice(one, JSONArray("[]")))
        for (bad in listOf("[0,1]", "[3]", "[-1]", "[true]", "[\"1\"]", "[1.0]", "[null]")) assertNull(bad, Umfrage.choice(one, JSONArray(bad)))
        assertNull(Umfrage.choice(many, JSONArray("[1,1]"))); assertNull(Umfrage.choice(one, "0")); assertNull(Umfrage.choice(one, null))
        assertNull(Umfrage.time("5")); assertNull(Umfrage.time(true)); assertNull(Umfrage.time(1L shl 33)); assertEquals(5L, Umfrage.time(5))
    }

    private fun cast(m: JSONObject, name: String, choice: List<Int>, at: Long) = Umfrage.heard(m, name, JSONObject().put("t", "stimme").put("wahl", JSONArray(choice)).put("at", at))

    /** A clock ahead or behind changes nothing: the end names the votes, and nobody votes afterwards or is given a vote. */
    @Test
    fun theEndNamesWhatCounts() {
        val m = message()
        cast(m, "max", listOf(1), 90_000); cast(m, "jo", listOf(0), 150); cast(m, "jo", emptyList(), 151)
        val end = Umfrage.end(m, 200)
        assertEquals("not moved by a clock a day ahead", 200L, end.getLong("at")); assertEquals(setOf("max"), end.getJSONObject("stand").keys().asSequence().toSet())
        end.getJSONObject("stand").put("moritz", JSONObject().put("at", 160).put("wahl", JSONArray("[2]")))          // made up
        assertFalse("not whoever asked", Umfrage.heard(m, "max", end)); assertTrue(Umfrage.heard(m, "erika", end))
        cast(m, "jo", listOf(2), 170); cast(m, "max", listOf(0), 90_001)
        assertEquals(mapOf("max" to listOf(1)), Umfrage.result(m)); assertEquals(emptyMap<String, Any>(), Umfrage.result(m, setOf("max")))
        assertEquals("a clock behind: still after my last one", 90_002L, Umfrage.nextVote(m, "max", 10))
        cast(m, "jo", listOf(1), (1L shl 33) - 1)
        assertThrows(io.github.veritasx1.lichat.core.LiChatException::class.java) { Umfrage.nextVote(m, "jo", 10) }
        assertFalse("twice the same", cast(m, "max", listOf(0), 90_001))
    }

    /** The same cases as on Ubuntu. */
    @Test
    fun sharedCases() {
        fun JSONArray.each() = (0 until length()).map { getJSONObject(it) }
        val all = JSONObject(java.io.File(java.io.File(System.getProperty("lichat.server")).parentFile, "shared/umfragen/faelle.json").readText())
        val polls = all.getJSONArray("umfragen").each(); val counts = all.getJSONArray("auswertungen").each()
        assertTrue(polls.size >= 30 && counts.size >= 25)
        for (c in polls) assertEquals(c.getString("name"), c.getBoolean("gueltig"), Umfrage.received(c) != null)
        val base = all.getJSONObject("auswertung_umfrage")
        for (c in counts) for (order in 0 until 22) {
            val poll = Umfrage.checked(JSONObject(base.toString()).put("mehrfach", c.getBoolean("mehrfach")))!!
            val m = JSONObject().put("mid", "0".repeat(16)).put("from", base.getString("von")).put("at", base.getLong("at")).put("umfrage", poll)
            val events = c.getJSONArray("ereignisse").each().let { when (order) { 0 -> it; 1 -> it.reversed(); else -> it.shuffled(kotlin.random.Random(order)) } }
            for (e in events) Umfrage.heard(m, e.getString("von"), e.getJSONObject("inhalt"))
            val wanted = c.getJSONObject("ergebnis").let { r -> r.keys().asSequence().associateWith { n -> r.getJSONArray(n).let { a -> (0 until a.length()).map { a.getInt(it) } } } }
            assertEquals(c.getString("name"), wanted, Umfrage.result(m))
            assertEquals(c.getString("name"), if (c.isNull("ende")) null else c.getLong("ende"), m.optJSONObject("umfrage_ende")?.getLong("at"))
        }
    }

    private fun shot(name: String) { if (out != null) captureScreenRoboImage("$out/$name.png") }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun aPollIsMade() {
        var sent: Triple<String, List<String>, Boolean>? = null
        compose.setContent { PollCreator({}) { q, a, s -> sent = Triple(q, a, s) } }
        compose.onNodeWithText("Senden").performClick(); assertNull("nothing in it yet", sent)
        compose.onNodeWithContentDescription("Frage").performTextInput("Wann grillen wir?")
        compose.onNodeWithContentDescription("Antwort 1").performTextInput("Freitag")
        compose.onNodeWithContentDescription("Antwort 3").assertDoesNotExist()
        compose.onNodeWithContentDescription("Antwort 2").performTextInput("Freitag")
        compose.onNodeWithText("Zwei Antworten sind gleich.").assertExists()
        compose.onNodeWithText("Senden").performClick(); assertNull(sent)
        compose.onNodeWithContentDescription("Antwort 2").performTextReplacement("Samstag")
        compose.onNodeWithContentDescription("Antwort 3").performTextInput("Sonntag")
        compose.onNodeWithContentDescription("Antwort 4").assertExists()
        compose.onNodeWithText("Mehrere Antworten möglich").performClick()
        shot("umfrage-neu")
        compose.onNodeWithText("Senden").performClick()
        assertEquals(Triple("Wann grillen wir?", listOf("Freitag", "Samstag", "Sonntag"), true), sent)
    }

    @Test
    fun votingInTheBubble() {
        val state = mutableStateOf(0); val chosen = mutableListOf<List<Int>>(); var opened = 0
        val one = message(); val several = message(poll("Salat", "Brot, Grillkäse und alles, was sonst noch auf den Rost passt", several = true))
        cast(one, "max", listOf(1), 101); cast(several, "jo", listOf(0, 1), 101)
        fun actions(m: JSONObject) = PollActions("erika", { it.replaceFirstChar(Char::uppercase) }, onVote = { c -> chosen.add(c); cast(m, "erika", c, 110L + chosen.size); state.value++ }, onOpen = { opened++ })
        var dark by mutableStateOf(false)
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(dark)) {
            Column(Modifier.fillMaxSize().background(palette().background).padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                key(state.value) { Bubble(one, false, polls = actions(one)); Bubble(several, true, polls = actions(several)) }
            }
        } }
        compose.onNodeWithContentDescription("Samstag, 1 Stimme").performClick()
        compose.onNodeWithContentDescription("Samstag, 2 Stimmen").assertIsSelected()
        compose.onNodeWithContentDescription("Freitag, 0 Stimmen").performClick()          // one answer: it moves
        compose.onNodeWithContentDescription("Freitag, 1 Stimme").assertIsSelected().performClick()          // again: taken back
        compose.onNodeWithContentDescription("Freitag, 0 Stimmen").performClick()
        compose.onNodeWithContentDescription("Salat, 1 Stimme").performClick()
        compose.onNodeWithContentDescription("Brot, Grillkäse und alles, was sonst noch auf den Rost passt, 1 Stimme").performClick()
        assertEquals(listOf(listOf(1), listOf(0), listOf(), listOf(0), listOf(0), listOf(0, 1)), chosen)
        shot("umfrage-blasen-hell"); dark = true; compose.waitForIdle(); shot("umfrage-blasen-dunkel")
        compose.onAllNodesWithContentDescription("2 Personen haben abgestimmt, anzeigen, wer was gewählt hat")[0].performClick()
        assertEquals(1, opened)
        compose.runOnIdle { Umfrage.heard(one, "erika", Umfrage.end(one, 200)); state.value++ }
        val before = chosen.size
        compose.onNodeWithContentDescription("Sonntag, 0 Stimmen").performClick()
        assertEquals("ended: nothing to choose", before, chosen.size)
        compose.onNodeWithText("Umfrage beendet").assertExists()
        shot("umfrage-beendet")
    }

    @Test
    fun whoChoseWhat() {
        val m = message(); cast(m, "erika", listOf(0), 101); cast(m, "max", listOf(0), 102)
        compose.setContent { PollSheet(m, PollActions("erika", { "Max Mustermann" }), 3) {} }
        compose.onNodeWithText("2 von 3 haben abgestimmt").assertExists()
        compose.onNodeWithText("Du, Max Mustermann", substring = true).assertExists()
        shot("umfrage-ergebnis")
    }
}
