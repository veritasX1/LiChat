package io.github.veritasx1.lichat

import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.lichat.core.*
import io.github.veritasx1.lichat.ui.OPEN_LINE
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

/** From the first start to a conversation, with a Mastodon account and no LiChat account (3f187e40), against the made-up provider. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class MastoUiTest {
    @get:Rule val compose = createAndroidComposeRule<androidx.activity.ComponentActivity>()
    private val app = RuntimeEnvironment.getApplication()
    private val out = System.getProperty("lichat.shots")
    private val incoming = mutableStateOf<Intent?>(null)
    private lateinit var p: MastoProvider

    @Before fun start() {
        p = MastoProvider(File(System.getProperty("lichat.server")).parentFile); MastoWire.stand = mapOf("m.example" to p.url, "strom" to p.url)
        Hub.account = null; Hub.masto = null
        Settings.setExplained(app)
    }
    @After fun stop() { Hub.masto = null; p.stop(); MastoWire.stand = emptyMap(); File(app.filesDir, "mastodon").deleteRecursively() }

    private fun show() = compose.setContent { LiChatApp(mutableStateOf(null), KeyVault.Plain, incoming = incoming) }
    private fun shot(name: String) { compose.waitForIdle(); if (out != null) captureScreenRoboImage("$out/mastodon-$name.png") }
    private fun there(part: String) = compose.onAllNodesWithText(part, substring = true).fetchSemanticsNodes().isNotEmpty()
    private fun until(part: String) = try { compose.waitUntil(15_000) { there(part) } } catch (e: Throwable) { shot("FEHLT"); throw AssertionError("kam nicht: $part", e) }
    private fun gone(part: String) = compose.waitUntil(15_000) { !there(part) }
    private fun tap(text: String) { compose.waitForIdle(); compose.onNodeWithText(text).performClick(); compose.waitForIdle() }
    private fun browser(): Uri { try { compose.waitUntil(15_000) { compose.waitForIdle(); Shadows.shadowOf(app).peekNextStartedActivity() != null } } catch (e: Throwable) { shot("KEIN-BROWSER"); throw AssertionError("kein Browser: " + p.run("out = str(p.asked)") + " " + Masto.pending(app.filesDir, KeyVault.Plain)?.url, e) }; return Shadows.shadowOf(app).nextStartedActivity.data!! }
    private fun back(asked: Uri, answer: String = "code=gut") { p.run("p.challenge = '${asked.getQueryParameter("code_challenge")}'")
        incoming.value = Intent(Intent.ACTION_VIEW, Uri.parse("lichat://mastodon?$answer&state=${asked.getQueryParameter("state")}")) }
    private fun signIn() { tap("Ich habe einen Mastodon-Account"); until("Dein Mastodon-Account"); compose.onNodeWithContentDescription("Mastodon-Adresse").performTextInput("@erika@m.example"); tap("Im Browser anmelden"); back(browser()); until("Noch keine Gespräche") }
    private fun looks() { compose.runOnIdle { Hub.masto!!.let { m -> Thread { m.fetch() }.apply { start(); join() } } } }

    @Test
    fun fromTheFirstStartToAConversation() {
        p.write("22", "1", "Hallo Erika, kommst du am Samstag?", "t1")
        show(); until("Willkommen bei LiChat"); shot("1-start")
        tap("Eigenen Server einrichten"); until("Dein eigener Server"); shot("2-server")
        compose.onNodeWithContentDescription("Zurück").performClick(); until("Willkommen bei LiChat")
        tap("Ich habe eine Einladung"); until("Neuer Account"); compose.onNodeWithText("Zurück").performScrollTo(); tap("Zurück")
        tap("Ich habe einen Mastodon-Account"); until("Dein Mastodon-Account")
        compose.onNodeWithText(Masto.WARNING).assertExists(); assertFalse("nichts geht hinaus, bevor man es will", p.asked("GET /api/v2/instance"))
        compose.onNodeWithContentDescription("Mastodon-Adresse").performTextInput("@erika@m.example"); shot("3-anmelden")
        tap("Im Browser anmelden")
        val asked = browser(); assertEquals("/oauth/authorize", asked.path)
        back(asked, "error=access_denied"); until("den Zugriff nicht erlaubt"); compose.onNodeWithText("@erika@m.example").assertExists(); shot("4-abgelehnt")
        tap("Im Browser anmelden"); back(browser())
        until("Noch keine Gespräche"); looks(); until("kommst du am Samstag"); shot("5-liste")
        tap("Max Mustermann"); until("max@b.example"); compose.onNodeWithText(OPEN_LINE).assertIsDisplayed()
        compose.waitUntil(15_000) { compose.waitForIdle(); Hub.masto!!.let { m -> m.unread(m.visible[0]) } == 0 }

        val input = compose.onNodeWithContentDescription("Fediverse-Nachricht, unverschlüsselt")
        input.performTextInput("Ja, gern!"); compose.onNodeWithContentDescription("Senden").performClick(); until("Ja, gern!")
        compose.waitUntil(15_000) { compose.waitForIdle(); p.size() == 2 }; assertEquals("direct", p.last("visibility")); shot("6-gespraech")

        // Somebody who is not here: nothing goes out until it is said what happens.
        input.performTextInput("Frag mal @lena"); compose.onNodeWithContentDescription("Senden").performClick(); until("Nur für dieses Gespräch?"); shot("7-fremde")
        assertEquals(2, p.size())
        tap("Ohne @ senden"); until("Frag mal lena"); compose.waitUntil(15_000) { compose.waitForIdle(); p.size() == 3 }
        Thread.sleep(600); compose.waitForIdle(); assertEquals("", Hub.masto!!.let { it.draft(it.visible[0]) }); gone("@lena")

        compose.onNodeWithText("Ja, gern!").performTouchInput { longClick() }; until("Im Browser öffnen"); shot("8-menue")
        compose.onNodeWithText("Bearbeiten").assertExists(); tap("Info"); until(Masto.ONLY_SENT); shot("9-info"); tap("Fertig")
        compose.onNodeWithText("Ja, gern!").performTouchInput { longClick() }; until("Bearbeiten"); tap("Bearbeiten"); until("Nachricht bearbeiten")
        compose.onNodeWithContentDescription("Fediverse-Nachricht, unverschlüsselt").performTextReplacement("Ja, sehr gern!"); compose.onNodeWithContentDescription("Senden").performClick()
        until("Ja, sehr gern!"); until("Bearbeitet"); shot("10-bearbeitet")
        compose.onNodeWithText("Max Mustermann").performClick(); until("nicht mehr blockieren".drop(11)); shot("11-details")
        tap("max@b.example blockieren"); until("Das gilt in deinem ganzen Mastodon-Account"); shot("12-blockieren"); tap("Abbrechen")
    }

    private fun picture(wide: Int, high: Int, color: Int) = java.io.ByteArrayOutputStream().also { o -> android.graphics.Bitmap.createBitmap(wide, high, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(color)
        android.graphics.Canvas(this).drawCircle(wide / 2f, high / 2f, high / 4f, android.graphics.Paint().apply { this.color = 0xFFFFFFFF.toInt() }) }.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, o) }.toByteArray()
    private fun marked(part: String) = compose.onAllNodesWithContentDescription(part, substring = true).fetchSemanticsNodes().isNotEmpty()
    private fun untilMarked(part: String) = try { compose.waitUntil(15_000) { compose.waitForIdle(); marked(part) } } catch (e: Throwable) { shot("FEHLT"); throw AssertionError("kam nicht: $part", e) }
    private fun choose(vararg pictures: ByteArray) {
        val shadow = Shadows.shadowOf(compose.activity); while (shadow.nextStartedActivityForResult != null) { }
        compose.onNodeWithContentDescription("Anhang").performClick(); compose.waitForIdle()
        val asked = shadow.nextStartedActivityForResult!!; val clip = android.content.ClipData.newRawUri("", Uri.EMPTY); val uris = pictures.mapIndexed { n, data -> Uri.parse("content://fotos/${System.nanoTime()}$n").also { u -> Shadows.shadowOf(app.contentResolver).registerInputStreamSupplier(u) { data.inputStream() } } }
        val all = android.content.ClipData.newRawUri("", uris[0]); uris.drop(1).forEach { all.addItem(android.content.ClipData.Item(it)) }
        compose.runOnUiThread { shadow.receiveResult(asked.intent, android.app.Activity.RESULT_OK, Intent().apply { clipData = all }) }; compose.waitForIdle()
    }

    /** Pictures both ways: nothing sensitive by itself, words for those who cannot see it, and what cannot be sent is not lost. */
    @Test
    fun pictures() {
        MastoWire.stand = MastoWire.stand + ("files.m.example" to p.url)
        fun put(path: String, data: ByteArray) = p.run("import base64; p.files['$path'] = base64.b64decode('${java.util.Base64.getEncoder().encodeToString(data)}')")
        put("/klein/1.jpg", picture(400, 300, 0xFF3366CC.toInt())); put("/1.jpg", picture(1600, 1200, 0xFF3366CC.toInt())); put("/klein/2.jpg", picture(300, 400, 0xFFCC6633.toInt())); put("/2.jpg", picture(900, 1200, 0xFFCC6633.toInt()))
        fun come(number: String, n: Int, sensitive: String) = p.run("p.statuses['$number'].update(sensitive=$sensitive, media_attachments=[{'id': '$n', 'type': 'image', 'url': 'https://files.m.example/$n.jpg', 'preview_url': 'https://files.m.example/klein/$n.jpg', 'remote_url': None, 'description': 'Ein Kuchen', 'meta': {'original': {'width': ${if (n == 1) 1600 else 900}, 'height': 1200}}}])")
        come(p.write("22", "1", "Schau mal", "t1"), 1, "False"); come(p.write("22", "1", "Und das", "t1"), 2, "True")
        show(); until("Willkommen bei LiChat"); signIn(); looks(); until("Und das"); tap("Max Mustermann"); untilMarked("Foto: Ein Kuchen"); untilMarked("heiklem Inhalt"); shot("30-bilder")
        assertEquals("das heikle nicht von selbst", 0, p.run("out = len([x for x in p.loaded if '2.jpg' in x[0]])"))
        compose.onNodeWithContentDescription("Foto mit heiklem Inhalt anzeigen").performClick(); compose.waitUntil(15_000) { compose.waitForIdle(); compose.onAllNodesWithContentDescription("Foto: Ein Kuchen").fetchSemanticsNodes().size == 2 }; shot("31-aufgedeckt")
        compose.onAllNodesWithContentDescription("Foto: Ein Kuchen")[0].performClick(); untilMarked("Schließen"); until("Ein Kuchen"); shot("32-gross"); compose.runOnUiThread { compose.activity.onBackPressedDispatcher.onBackPressed() }; try { compose.waitUntil(5_000) { compose.waitForIdle(); !marked("Schließen") } } catch (e: Throwable) { throw AssertionError(compose.onAllNodes(androidx.compose.ui.test.isRoot()).fetchSemanticsNodes().size.toString() + compose.onAllNodesWithContentDescription("Schließen", substring = true).fetchSemanticsNodes().map { it.config.toString() + it.boundsInRoot }, e) }; until("Und das"); assertTrue("noch im Gespräch", marked("Anhang"))

        choose(picture(1200, 900, 0xFF339966.toInt()), picture(900, 900, 0xFF993366.toInt())); untilMarked("Foto 2 entfernen"); shot("33-gewaehlt")
        compose.onNodeWithContentDescription("Foto 2 entfernen").performClick(); compose.waitUntil(5_000) { compose.waitForIdle(); !marked("Foto 2 entfernen") }
        compose.onNodeWithContentDescription("Foto 1 – Bildbeschreibung").performClick(); until("nicht sehen können"); compose.onNodeWithContentDescription("Bildbeschreibung").performTextInput("Eine Wiese"); shot("34-beschreibung"); tap("Fertig")
        compose.onNodeWithContentDescription("Zurück").performClick(); until("Und das"); tap("Max Mustermann"); untilMarked("Foto 1 entfernen")          // kept with the draft

        p.run("p.answer = {'/api/v2/media': 422}"); compose.onNodeWithContentDescription("Senden").performClick(); until("Nicht gesendet"); shot("35-nicht-gesendet")
        p.run("p.answer = {}"); compose.onNodeWithText("Erneut senden", substring = true).performClick(); gone("Nicht gesendet"); compose.waitUntil(15_000) { compose.waitForIdle(); p.size() == 3 }
        assertEquals("[\"Eine Wiese\"]", p.run("out = list(p.media.values())").toString()); untilMarked("Foto: Eine Wiese"); assertFalse(marked("Foto 1 entfernen")); shot("36-gesendet")
    }

    /** Who has read the warning and wants to see it has decided for its pictures too: one tap, not one for each. */
    @Test
    fun aWarningCountsForItsPictures() {
        MastoWire.stand = MastoWire.stand + ("files.m.example" to p.url); val data = java.util.Base64.getEncoder().encodeToString(picture(400, 300, 0xFF3366CC.toInt()))
        val number = p.write("22", "1", "Hinter der Warnung", "t1")
        p.run("import base64\nfor n in (7, 8): p.files[f'/klein/{n}.jpg'] = base64.b64decode('$data')\np.statuses['$number'].update(sensitive=True, spoiler_text='Achtung, Spinnen', media_attachments=[{'id': f'{n}', 'type': 'image', 'url': f'https://files.m.example/{n}.jpg', 'preview_url': f'https://files.m.example/klein/{n}.jpg', 'remote_url': None, 'description': f'Spinne {n}', 'meta': {'original': {'width': 400, 'height': 100}}} for n in (7, 8)])")
        repeat(20) { p.write("22", "1", if (it < 12) "Danach $it" else "Zuletzt $it", "t1") }
        show(); until("Willkommen bei LiChat"); signIn(); looks(); until("Zuletzt 19"); tap("Max Mustermann"); until("Zuletzt 19"); Thread.sleep(500); compose.waitForIdle()
        compose.onNode(androidx.compose.ui.test.SemanticsMatcher.keyIsDefined(androidx.compose.ui.semantics.SemanticsActions.ScrollToIndex)).performScrollToNode(androidx.compose.ui.test.hasText("Achtung, Spinnen", substring = true)); compose.waitForIdle()
        assertFalse(marked("Foto")); assertEquals(0, p.run("out = len(p.loaded)"))
        fun top() = compose.onNodeWithText("Achtung, Spinnen", substring = true).fetchSemanticsNode().boundsInRoot.top
        val before = top(); tap("Anzeigen"); untilMarked("Foto: Spinne 7"); shot("37-warnung"); assertEquals("die Warnung bleibt stehen", before, top(), 3f)
        untilMarked("Foto: Spinne 8"); Thread.sleep(300); assertEquals("jedes Bild einmal", "2", p.run("out = str(len(p.loaded)) if len(p.loaded) == 2 else str(p.loaded)"))
        tap("Verbergen"); assertFalse(marked("Foto: Spinne 7")); compose.onNodeWithText("Achtung, Spinnen", substring = true).assertIsDisplayed()
    }

    @Test
    fun requestsSettingsAndLeaving() {
        p.run("p.ask('9', 'Darf ich dir schreiben?')")
        show(); until("Willkommen"); signIn(); looks(); until("1 Anfrage"); tap("1 Anfrage"); until("Aus dem"); shot("13-anfrage")
        tap("Annehmen"); until("Keine offenen Anfragen"); tap("Fertig"); until("Darf ich dir schreiben?")
        tap("Einstellungen"); until("LiChat-Account dazu anlegen"); shot("14-einstellungen")
        tap("Vom Mastodon-Account abmelden …"); until("LiChat kann dann nicht mehr"); shot("15-abmelden")
        p.stop(); tap("Abmelden"); until("Nur hier abmelden"); shot("16-ohne-netz"); tap("Nur hier abmelden"); until("Willkommen bei LiChat")
        assertNull(Hub.masto); assertTrue(Masto.all(app.filesDir, KeyVault.Plain).isEmpty())
    }

    /** Signed in while the page stands still: the questions come all the same, without LiChat being started anew (dcf1f4f4). */
    @Test
    fun theQuestionsKnowWhoSignedInJustNow() {
        val flow = MastoFlow(app, KeyVault.Plain); compose.setContent { flow.Cards {} }; compose.waitForIdle()
        val (cid, m) = run { val url = Masto.begin(app.filesDir, "@erika@m.example", KeyVault.Plain).url.let(Uri::parse); p.run("p.challenge = '${url.getQueryParameter("code_challenge")}'")
            val m = Masto.finish(app.filesDir, "lichat://mastodon?code=gut&state=${url.getQueryParameter("state")}", KeyVault.Plain); m.start(listOf(m.search("@max@b.example"))) to m }
        compose.runOnIdle { Hub.masto = m }; compose.waitForIdle()
        for ((card, title) in listOf("abmelden" to "Vom Mastodon-Account abmelden?", "loeschen:$cid" to "Gespräch löschen?", "blockieren:max@b.example" to "max@b.example blockieren?")) {
            compose.runOnIdle { flow.card = card }; until(title); tap("Abbrechen"); gone(title)
        }
    }

    @Test
    fun somebodyElseInTheBrowser() {
        show(); until("Willkommen"); tap("Ich habe einen Mastodon-Account"); compose.onNodeWithContentDescription("Mastodon-Adresse").performTextInput("paul@m.example"); tap("Im Browser anmelden"); back(browser())
        until("Bist du das?"); shot("17-wer"); assertNull("noch nicht benutzt", Hub.masto)
        tap("Abbrechen"); compose.waitUntil(15_000) { compose.waitForIdle(); p.run("out = p.valid") == false }; until("Dein Mastodon-Account"); assertNull(Hub.masto)
    }

    @Test
    fun theAppWasClosedInBetween() {
        Masto.begin(app.filesDir, "@erika@m.example", KeyVault.Plain)
        show(); until("Dein Mastodon-Account"); until("Die Anmeldung ist noch nicht fertig."); compose.onNodeWithText("@erika@m.example").assertExists()
        compose.onNodeWithContentDescription("Zurück").performClick(); until("Willkommen bei LiChat")
        compose.waitUntil(15_000) { compose.waitForIdle(); Masto.pending(app.filesDir, KeyVault.Plain) == null }
    }

    /** LiChat and Mastodon side by side: one list, and each conversation goes its own way. */
    @Test
    @Config(qualifiers = "w393dp-h852dp-night-xxhdpi")
    fun besideMyLiChatAccount() {
        val root = java.nio.file.Files.createTempDirectory("lichat-masto-ui").toFile(); val net = FediNet(root)
        try {
            val erika = net.person("erika"); val moritz = net.person("moritz")
            val cid = moritz.start(listOf("erika")); moritz.send(cid, "Bis morgen im Garten!"); erika.fetch()
            Hub.account = erika
            p.write("22", "1", "Hallo Erika, kommst du am Samstag?", "t1"); p.run("p.ask('9', 'Darf ich dir schreiben?')")
            show(); until("Bis morgen im Garten!"); tap("Einstellungen"); compose.onNodeWithText(io.github.veritasx1.lichat.ui.OTHER_WAYS).performScrollTo(); tap(io.github.veritasx1.lichat.ui.OTHER_WAYS); compose.onNodeWithText("Mit Mastodon-Account anmelden …").performScrollTo(); shot("20-anbieten")
            tap("Mit Mastodon-Account anmelden …"); until("Dein Mastodon-Account"); compose.onNodeWithContentDescription("Mastodon-Adresse").performTextInput("@erika@m.example"); tap("Im Browser anmelden"); back(browser())
            until("Vom Mastodon-Account abmelden"); compose.onNodeWithText("Vom Mastodon-Account abmelden …").performScrollTo(); shot("21-einstellungen"); tap("Zurück"); tap("Fertig"); looks(); until("kommst du am Samstag"); until("Bis morgen im Garten!"); shot("22-beide")
            tap("Max Mustermann"); until("max@b.example"); compose.onNodeWithContentDescription("Fediverse-Nachricht, unverschlüsselt").performTextInput("Ja, gern!"); compose.onNodeWithContentDescription("Senden").performClick(); until("Ja, gern!")
            compose.waitUntil(15_000) { compose.waitForIdle(); p.size() == 3 }; shot("23-gespraech"); compose.onNodeWithContentDescription("Zurück").performClick(); until("Bis morgen im Garten!")
            tap("1 Anfrage"); until("lena@c.example"); tap("Annehmen"); until("Keine offenen Anfragen"); tap("Fertig")
            tap("moritz"); until("Bis morgen im Garten!"); compose.onNodeWithContentDescription("Nachricht").performTextInput("Ich bringe Kuchen mit."); compose.onNodeWithContentDescription("Senden").performClick()
            compose.waitUntil(15_000) { compose.waitForIdle(); moritz.fetch().any { it.text.contains("Kuchen") } }; assertEquals("nichts davon ging über Mastodon", 3, p.size())
            compose.onNodeWithContentDescription("Zurück").performClick(); until("Einstellungen")
            compose.onNodeWithContentDescription("Neue Nachricht").performClick(); until("Jemandem auf Mastodon schreiben"); shot("24-neu"); tap("Jemandem auf Mastodon schreiben"); until("Max Mustermann"); shot("25-neu-mastodon")
            // my LiChat account is untouched when the other one goes
            Hub.masto!!.leave(); compose.runOnIdle { Hub.masto = null; Hub.changed() }; compose.waitForIdle(); assertNotNull(Hub.account)
        } finally { Hub.account = null; net.stop() }
    }

    @Test
    @Config(qualifiers = "w320dp-h480dp-xhdpi", fontScale = 1.5f)
    fun largeLetters() {
        p.write("22", "1", "Hallo Erika, kommst du am Samstag?", "t1")
        show(); until("Willkommen"); shot("gross-1-start"); compose.onNodeWithText("Ich habe einen Mastodon-Account").performScrollTo(); tap("Ich habe einen Mastodon-Account"); shot("gross-2-anmelden")
        compose.onNodeWithContentDescription("Mastodon-Adresse").performTextInput("@erika@m.example"); compose.onNodeWithText("Im Browser anmelden").performScrollTo(); tap("Im Browser anmelden"); back(browser())
        until("Noch keine Gespräche"); looks(); until("Max Mustermann"); shot("gross-3-liste"); tap("Max Mustermann"); until("max@b.example"); shot("gross-4-gespraech")
    }
}
