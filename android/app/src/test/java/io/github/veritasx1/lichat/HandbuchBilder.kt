package io.github.veritasx1.lichat

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Shader
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.Backups
import io.github.veritasx1.lichat.core.Pictures
import io.github.veritasx1.lichat.ui.*
import org.json.JSONObject
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.ByteArrayOutputStream

/** The pictures of the manual, each light and dark: -Pshots=/folder -Proborazzi.test.record=true */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "de-w393dp-h852dp-xxhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class HandbuchBilder : WithServer() {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("lichat.shots")
    private var dark by mutableStateOf(false)
    private val now = System.currentTimeMillis() / 1000

    @Before fun only() { assumeTrue(out != null); TypingAnimation.running = false }

    private fun show(content: @Composable () -> Unit) { compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(dark)) { content() } }; compose.waitForIdle() }
    private fun take(name: String) { for (d in listOf(false, true)) { dark = d; compose.waitForIdle(); captureScreenRoboImage("$out/$name-${if (d) "dunkel" else "hell"}.png") }; dark = false; compose.waitForIdle() }
    private fun shot(name: String, content: @Composable () -> Unit) { show(content); take(name) }
    private fun tap(text: String) { compose.onNodeWithText(text).performClick(); compose.waitForIdle() }

    private lateinit var erika: Account; private lateinit var max: Account; private lateinit var lena: Account
    private lateinit var cid: String; private lateinit var group: String
    private fun photo(): ByteArray {
        val b = Bitmap.createBitmap(1200, 900, Bitmap.Config.ARGB_8888); val c = Canvas(b); val p = Paint(Paint.ANTI_ALIAS_FLAG)
        p.shader = LinearGradient(0f, 0f, 0f, 620f, 0xFF7DB7E8.toInt(), 0xFFFCE3C0.toInt(), Shader.TileMode.CLAMP); c.drawRect(0f, 0f, 1200f, 900f, p); p.shader = null
        p.color = 0xFFFFF3D0.toInt(); c.drawCircle(880f, 250f, 70f, p)
        fun hill(color: Int, vararg y: Float) { p.color = color; c.drawPath(Path().apply { moveTo(0f, 900f); lineTo(0f, y[0]); cubicTo(300f, y[1], 500f, y[2], 760f, y[3]); cubicTo(900f, y[4], 1050f, y[5], 1200f, y[6]); lineTo(1200f, 900f); close() }, p) }
        hill(0xFF8FB3A8.toInt(), 520f, 380f, 560f, 470f, 420f, 500f, 440f); hill(0xFF5F9470.toInt(), 640f, 560f, 700f, 620f, 560f, 640f, 600f); hill(0xFF3F7350.toInt(), 780f, 700f, 800f, 760f, 730f, 790f, 740f)
        return ByteArrayOutputStream().also { b.compress(Bitmap.CompressFormat.JPEG, 92, it) }.toByteArray()
    }
    private fun talk() {
        erika = person("erika"); max = person("max"); lena = person("lena"); for ((a, n) in listOf(erika to "Erika", max to "Max", lena to "Lena")) a.setName(n, "Mustermann")
        group = lena.start(listOf("erika", "max"), "Wanderung am Sonntag"); lena.send(group, "Treffen wir uns um zehn am Bahnhof?"); round(erika, max, lena)
        max.send(group, "Passt mir gut."); round(erika, max, lena)
        cid = max.start(listOf("erika")); max.send(cid, "Hallo Erika! Kommst du am Sonntag mit?"); round(erika, max)
        erika.send(cid, "Ja, gern! Ich bringe Kuchen mit."); round(max, erika); val cake = messages(max, cid).last().getString("mid")
        max.react(cid, cake, "❤️"); val (jpeg, small) = Pictures.photo(photo()); max.sendAttachment(cid, jpeg, "aussicht.jpg", "image/jpeg", "bild", preview = small)
        max.send(cid, "So sah es letztes Mal von oben aus."); round(erika, max, lena)
        erika.send(cid, "Schön! Dann bis Sonntag."); round(max, erika, lena)
    }
    @Composable private fun Chat(id: String) = ChatScreen(erika, id, 0, null, {}, {}, { _, _ -> }, AttachmentActions(plus = {}, micStart = {}), more = MoreActions(), onPhone = {})

    @Test fun firstStart() = shot("01-erster-start") { StartScreen { } }

    @Test fun invitation() {
        shot("02-einladung-annehmen") { SetupScreen(false, null) { _, _, _, _, _ -> } }
    }
    @Test fun invitationScanned() {
        show { SetupScreen(false, null, scannedInvite = "https://chat.example.org" to "K7QX-ABCD-EFGH-JKMN") { _, _, _, _, _ -> } }
        compose.onNodeWithContentDescription("Vorname").performTextInput("Erika"); compose.onNodeWithContentDescription("Nachname").performTextInput("Mustermann"); take("03-einladung-erkannt")
    }
    @Test fun list() {
        talk(); erika.markRead(cid); erika.markRead(group); max.send(group, "Ich bringe die Karte mit."); round(erika, max, lena); val read = messages(erika, group).size - 1
        shot("04-gespraechsliste") { ChatList(erika, 0, mapOf(group to read, cid to messages(erika, cid).size), null, true, {}, {}, {}, {}) }
    }
    @Test fun chat() { talk(); shot("05-gespraech") { Chat(cid) } }
    @Test fun menu() {
        talk(); show { Chat(cid) }; compose.onNodeWithText("So sah es letztes Mal von oben aus.").performTouchInput { longClick() }; take("06-nachricht-aktionen")
    }

    private val here = listOf(Account.OwnDevice("aaaa", 1_797_000_000, true, "Erikas Handy"))
    @Composable private fun Devices(all: List<Account.OwnDevice> = here) = SettingsScreen(erika, true, true, {}, {}, {}, {}, devices = all, toDevices = true)
    @Test fun devices() { erika = person("erika"); show { Devices() }; take("07-geraete"); tap("Gerät hinzufügen …"); take("08-geraet-hinzufuegen") }
    @Test fun linking() {
        var code by mutableStateOf<String?>(null)
        show { SetupScreen(code != null, null, linkCode = code, startLinking = true, onBack = {}) { _, _, _, _, _ -> } }
        compose.onNode(hasSetTextAction()).performTextInput("chat.example.org"); take("09-neues-geraet-server"); tap("Code anzeigen"); code = "ABCD-EF23"; compose.waitForIdle(); take("10-neues-geraet-qr-code")
    }
    @Test fun numberOnTheNewOne() = shot("11-zahlenvergleich-neues-geraet") { SetupScreen(true, null, linkCode = "ABCD-EF23", linkNumber = "042 917" to "erika", onNumberSame = {}) { _, _, _, _, _ -> } }
    @Test fun numberOnTheOldOne() { erika = person("erika"); shot("12-zahlenvergleich-altes-geraet") { Devices(); LinkConfirm("042 917", onConnect = {}, onReject = {}) } }
    @Test fun whichAreMine() = shot("13-sind-das-deine-geraete") {
        MyDevicesPage(now - 10 * 86400, listOf(Backups.ReturnDevice("a", now - 40 * 86400, saved = true), Backups.ReturnDevice("b", now - 3 * 86400)), null, false, {}) {} }

    @Composable private fun Backup(s: BackupState) = BackupScreen(s, {}, {}, {}, {}, {}, {}, {}, {}, {})
    @Test fun backupOff() = shot("14-sicherung-aus") { Backup(BackupState()) }
    @Test fun backupCode() = shot("15-sicherungscode") { NewCode("482910573628104957361205847391", 1, {}) {} }
    @Test fun backupOn() = shot("16-sicherung-an") { Backup(BackupState(true, "Sicherungen", "heute, 14:03", "48,2 MB")) }
    @Test fun restore() = shot("17-sicherung-wiederherstellen") { RestoreScreen("LiChat 2027-01-02 14.03.11.lichatsicherung", false, 0f, null, {}, {}, {}) }

    @Test fun notSent() {
        talk(); serverSide("down.__setitem__(0, True)"); runCatching { erika.send(cid, "Soll ich auch Tee mitbringen?") }; shot("18-nicht-gesendet") { Chat(cid) }; serverSide("down.__setitem__(0, False)")
    }
    @Test fun otherDevices() {
        talk(); serverSide("down.__setitem__(0, True)"); runCatching { erika.send(cid, "Soll ich auch Tee mitbringen?") }; serverSide("down.__setitem__(0, False)")          // not sent, as when Max set LiChat up anew
        synchronized(erika.lock) { erika.profiles.put("listen_streit", JSONObject().put("max", 1)) }; show { Chat(cid) }; take("19-andere-geraete")
        tap("Neu bestätigen …"); take("20-andere-geraete-bestaetigen")
    }
}
