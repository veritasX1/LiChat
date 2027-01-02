package io.github.veritasx1.lichat

import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.lichat.core.*
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** A link into a group or to a contact, but no account yet (3f42b407) – the twin of linux/tests/test_gui_gruppenlink_neu.py. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class WartenderLinkTest : WithServer() {
    @get:Rule val compose = createAndroidComposeRule<androidx.activity.ComponentActivity>()
    private val app = RuntimeEnvironment.getApplication()
    private val out = System.getProperty("lichat.shots")
    private val incoming = mutableStateOf<Intent?>(null)
    private val kept get() = File(app.filesDir, "wartender-link.txt")

    @Before fun fresh() { Hub.account = null; Hub.masto = null; Settings.setExplained(app); kept.delete(); Hub.folder(app).deleteRecursively() }
    @After fun clean() { compose.runOnIdle { incoming.value = null }; Hub.account = null; kept.delete(); Hub.folder(app).deleteRecursively() }

    private fun shot(name: String) { compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/link-$name.png") }
    private fun there(part: String) = compose.onAllNodesWithText(part, substring = true).fetchSemanticsNodes().isNotEmpty()
    private fun until(part: String) = try { compose.waitUntil(20_000) { compose.waitForIdle(); there(part) } } catch (e: Throwable) { shot("FEHLT"); throw AssertionError("kam nicht: $part, zu sehen: " + compose.onAllNodes(SemanticsMatcher("") { true }).fetchSemanticsNodes().flatMap { it.config.getOrNull(androidx.compose.ui.semantics.SemanticsProperties.Text).orEmpty() }.joinToString(" | "), e) }
    private fun tap(text: String) { compose.waitForIdle(); compose.onNodeWithText(text).performClick(); compose.waitForIdle() }
    private fun open(link: String) { compose.runOnIdle { incoming.value = Intent(Intent.ACTION_VIEW, Uri.parse(link)) }; compose.waitForIdle() }

    /** It cannot be opened just now: no „Willkommen“, nothing replaces its key, and once it opens everything is there. */
    @Test
    fun an_account_that_cannot_be_opened_is_not_a_missing_one() {
        val folder = Hub.folder(app); io.github.veritasx1.lichat.core.Account.register(folder, url, serverSide("store.create_invite()"), "erika") { KeyVault.Plain.create(folder) }; Hub.account = null
        val chats = File(folder, "chats.bin"); val good = chats.readBytes(); chats.writeBytes(ByteArray(3)); val key = File(folder, "key").readBytes()
        compose.setContent { LiChatApp(mutableStateOf(null), KeyVault.Plain, incoming = incoming) }
        until("LiChat kann deinen Account gerade nicht öffnen"); until("Es ist noch da."); assertFalse(there("Willkommen")); shot("5-nicht-offen")
        assertThrows(io.github.veritasx1.lichat.core.LiChatException::class.java) { KeyVault.Plain.create(folder) }
        assertThrows(io.github.veritasx1.lichat.core.LiChatException::class.java) { io.github.veritasx1.lichat.core.Account.register(folder, url, "x", "max") { KeyVault.Plain.create(folder) } }
        assertArrayEquals(key, File(folder, "key").readBytes())
        tap("Noch einmal versuchen"); until("Starte dein Handy neu"); chats.writeBytes(good); tap("Noch einmal versuchen"); until("Noch keine Gespräche"); assertEquals("erika", Hub.account!!.username)
    }

    @Test
    fun waitsForAnAccount() {
        val (cid, people) = group("max", "lena", "bernd"); val link = people[0].links.make(cid); val contact = people[1].contactLink()
        compose.setContent { LiChatApp(mutableStateOf(null), KeyVault.Plain, incoming = incoming) }
        until("Willkommen bei LiChat"); open("lichat://gruppe?d=abc"); until(WaitingLink.UNKNOWN); assertFalse(kept.exists())
        open(link.uri); until("Einladung in die Gruppe „Kegeln“"); assertFalse(there(WaitingLink.UNKNOWN)); until("siehst du die Gruppe von selbst"); assertTrue(kept.exists()); shot("1-start")
        tap("Link verwerfen"); assertFalse(kept.exists()); assertFalse(there("Kegeln"))
        // the last one is the one that waits
        open(contact); until("Kontakt „lena“"); until("kannst du die Person hinzufügen"); shot("2-kontakt")
        // put where the invitation belongs
        tap("Ich habe eine Einladung"); until("Neuer Account"); assertFalse(there("keine Einladung zu LiChat"))
        compose.onNodeWithContentDescription("Einladung").performTextInput(link.link); until("Das ist ein Gruppenlink, keine Einladung zu LiChat."); shot("3-feld")
        assertEquals(link.link, kept.readText()); assertFalse(there(link.link))
        // the whole invitation pasted: only the name is left
        compose.onNodeWithContentDescription("Einladung").performTextInput("lichat://einladung?server=${Uri.encode(url)}&code=${serverSide("store.create_invite()")}"); until("Einladung erkannt")
        compose.onNodeWithContentDescription("Vorname").performScrollTo().performTextInput("Erika"); compose.onNodeWithText("Account erstellen").performScrollTo(); tap("Account erstellen")
        until("Um Beitritt bitten"); until("Kegeln"); shot("4-gefragt"); assertFalse(kept.exists())
        people[0].fetch(); assertEquals("nichts geht hinaus, bevor man es will", 0, people[0].links.joins.size)
        tap("Um Beitritt bitten"); compose.waitUntil(20_000) { compose.waitForIdle(); people[0].fetch(); people[0].links.joins.size == 1 }
        assertEquals("erika", people[0].links.joins.single().name)
    }

    @Test
    fun aContactLinkThatNamesNobodyIsSaid() {
        val folder = Hub.folder(app); Hub.account = Account.register(folder, url, serverSide("store.create_invite()"), "erika") { KeyVault.Plain.create(folder) }
        compose.setContent { LiChatApp(mutableStateOf(null), KeyVault.Plain, incoming = incoming) }
        until("Noch keine Gespräche"); open("lichat://kontakt?name=" + Uri.encode("dein konto wird gesperrt\nruf an")); until(WaitingLink.UNKNOWN); shot("6-ungueltig")
        assertFalse(there("gesperrt")); assertFalse(there("Kontakt hinzufügen?"))
        open("lichat://kontakt?server=${Uri.encode(url)}&name=lena&fp=00"); until("Kontakt hinzufügen?")
    }

    /** f7ee5e73: „+“ under „Neue Nachricht“ begins the conversation, once, and offers what can be attached; what was typed goes along. */
    @Test
    fun aPhotoAsTheFirstMessage() {
        val hers = File(root, "lena"); Account.register(hers, url, serverSide("store.create_invite()"), "lena") { KeyVault.Plain.create(hers) }
        val folder = Hub.folder(app); val erika = Account.register(folder, url, serverSide("store.create_invite()"), "erika") { KeyVault.Plain.create(folder) }; Hub.account = erika
        compose.setContent { LiChatApp(mutableStateOf(null), KeyVault.Plain, incoming = incoming) }
        until("Noch keine Gespräche"); compose.onNodeWithContentDescription("Neue Nachricht").performClick(); until("QR-Code scannen")
        compose.onNodeWithContentDescription("An").performTextInput("lena"); compose.onNodeWithContentDescription("Nachricht").performTextInput("Schau mal")
        compose.onNodeWithContentDescription("Anhang").performTouchInput { doubleClick() }
        until("Fotos"); shot("7-erstes-foto")
        assertEquals(1, erika.visibleChats().size); assertEquals("Schau mal", erika.draft(erika.visibleChats().single()))
    }

    @Test
    fun keptThirtyDays() {
        val folder = File(root, "wartet"); val links = WaitingLink(folder); val lena = "lichat://kontakt?server=https%3A%2F%2Fa.example&name=lena&fp=00"
        assertNull(links.kept()); links.keep(" $lena\n"); assertEquals(lena, links.kept()); assertEquals("Kontakt „lena“", WaitingLink.named(lena)!!.title)
        assertNull(WaitingLink(folder).kept(System.currentTimeMillis() + WaitingLink.KEEP_MS + 5000)); assertNull(links.kept())
        links.keep("Hallo"); assertNull(links.kept()); assertTrue(WaitingLink.broken("lichat://kontakt?x=1")); assertTrue(WaitingLink.broken("lichat://einladung?x=1")); assertFalse(WaitingLink.broken(lena))
    }
}
