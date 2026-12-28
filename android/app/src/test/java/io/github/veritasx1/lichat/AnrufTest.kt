package io.github.veritasx1.lichat

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.StatusChoice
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

/** Voice calls on the phone (1ce3a760): the way of a call with a line made up for it, and what is seen of it. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w411dp-h891dp-420dpi")
class AnrufTest {
    @get:Rule val compose = createComposeRule()
    private val out = System.getProperty("lichat.shots")
    private lateinit var server: Process
    private val root: File = Files.createTempDirectory("lichat-anruf").toFile()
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
        fun person(name: String, invite: String) = File(root, name).let { Account.register(it, "http://127.0.0.1:${first[0]}", invite, "$name.mustermann", KeyVault.Plain.create(it)) }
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
    fun stop() { Telefon.makeLine = ::WebRtc; Telefon.patience = 20; Telefon.hangUp(); Telefon.away(); Hub.account = null; TypingAnimation.running = true; server.destroy(); root.deleteRecursively() }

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

    private class Line(val way: (io.github.veritasx1.lichat.core.CallWay) -> Unit, val state: (Leitung.State) -> Unit) : Leitung {
        val got = java.util.Collections.synchronizedList(mutableListOf<String>())
        @Volatile var hears = true to true
        @Volatile var closed = false
        override fun offer(done: (String?) -> Unit) { way(WAY); done(SDP) }
        override fun answer(theirs: String, done: (String?) -> Unit) { got += "ruf"; way(WAY); done(SDP) }
        override fun take(theirs: String, done: (Boolean) -> Unit) { got += "an"; done(true) }
        override fun add(ways: List<io.github.veritasx1.lichat.core.CallWay>) { got += "wege ${ways.size}" }
        override fun sound(mine: Boolean, theirs: Boolean) { hears = mine to theirs }
        override fun close() { closed = true }
    }
    private companion object {
        val SDP: String = org.json.JSONObject(File(File(System.getProperty("lichat.server")).parentFile, "shared/anrufe/faelle.json").readText()).getString("sdp")
        val WAY = io.github.veritasx1.lichat.core.CallWay("0", 0, "candidate:1 1 udp 2 192.0.2.1 5000 typ host")
    }
    private val context get() = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.app.Application>()
    private val lines = mutableListOf<Line>()
    private val relays = java.util.Collections.synchronizedList(mutableListOf<io.github.veritasx1.lichat.core.CallRelay?>())
    private fun Account.others(name: String, them: Account) = visibleChats().first { cid -> cid in them.visibleChats() && name in others(cid) }
    private fun fake() { Telefon.makeLine = { _, relay, way, state -> relays += relay; Line(way, state).also { lines += it } }; for (one in listOf(erika, max)) one.phone.knows = { true }; Hub.account = erika }
    private fun wait(what: () -> Boolean) { val end = System.currentTimeMillis() + 15_000
        while (!what()) { assertTrue("zu lange gewartet: ${Telefon.now}", System.currentTimeMillis() < end); Thread.sleep(10); Shadows.shadowOf(android.os.Looper.getMainLooper()).idle() } }
    private fun comes() { for (n in erika.fetch()) if (n.kind == io.github.veritasx1.lichat.core.News.Kind.Call && n.text != "verpasst") Telefon.heard(context, erika, n) }
    private fun told(who: Account) = who.fetch().filter { it.kind == io.github.veritasx1.lichat.core.News.Kind.Call }.map { it.text }
    private val notes get() = Shadows.shadowOf(context.getSystemService(android.app.NotificationManager::class.java))

    /** I call: addresses go out only once it is taken, then we talk, silent for a moment, and hang up. */
    @Test
    fun iCall() {
        fake(); val cid = erika.others(max.username, max); Telefon.call(context, erika, cid)
        wait { Telefon.now?.let { it.phase == "ruft" && it.id.isNotEmpty() } == true }; val id = Telefon.now!!.id; Thread.sleep(200)
        assertEquals(listOf("klingelt"), told(max)); assertTrue(max.phone.accept(id, SDP)); comes()
        wait { "wege 1" in lines[0].got || Telefon.now?.phase == "verbindet" }; wait { told(max).contains("weg") }
        assertTrue(max.phone.ways(id, listOf(WAY))); comes(); wait { lines[0].got == listOf("an", "wege 1") }
        lines[0].state(Leitung.State.Connected); wait { Telefon.now?.phase == "spricht" }; Telefon.mute(true); wait { lines[0].hears == (false to true) }
        lines[0].state(Leitung.State.Lost); wait { Telefon.now?.phase == "weg" }; lines[0].state(Leitung.State.Connected); wait { Telefon.now?.phase == "spricht" && Telefon.now!!.muted }
        lines[0].state(Leitung.State.Failed); wait { Telefon.now?.phase == "weg" }; lines[0].state(Leitung.State.Connected); wait { Telefon.now?.phase == "spricht" }
        Telefon.hangUp(); wait { Telefon.now?.phase == "vorbei" }; assertTrue(lines[0].closed); assertFalse(Telefon.busy); val last = mutableListOf<String>(); wait { last += told(max); last.isNotEmpty() }; assertEquals(listOf("ende"), last)          // it says so at once, the word goes out behind it
    }

    /** I am called: it rings without a line being open, and what comes in vain leaves „Verpasster Anruf“. */
    @Test
    fun iAmCalled() {
        fake(); val cid = erika.others(max.username, max); val first = max.phone.call(cid, SDP); comes()
        wait { Telefon.now?.phase == "klingelt" }; assertTrue(lines.isEmpty()); assertTrue(notes.allNotifications.any { it.channelId == AnrufDienst.CALLS && it.fullScreenIntent != null })
        max.phone.end(first); comes(); wait { Telefon.now == null }; assertFalse(notes.allNotifications.any { it.channelId == AnrufDienst.CALLS })
        assertTrue(notes.allNotifications.any { it.extras.getCharSequence("android.text").toString() == "Verpasster Anruf" })
        val id = max.phone.call(cid, SDP); comes(); wait { Telefon.now?.id == id }; Telefon.accept(); wait { Telefon.now?.phase == "verbindet" }
        wait { told(max).contains("an") }; assertTrue(max.phone.ways(id, listOf(WAY))); comes(); wait { "wege 1" in lines[0].got }
        lines[0].state(Leitung.State.Failed); wait { Telefon.now?.phase == "vorbei" }; assertEquals(Telefon.NO_WAY, Telefon.now!!.said)
    }

    @Test
    fun noWayBetweenUs() {
        fake(); Telefon.patience = 1; val cid = erika.others(max.username, max); Telefon.call(context, erika, cid); wait { Telefon.now?.id?.isNotEmpty() == true }
        told(max); max.phone.accept(Telefon.now!!.id, SDP); comes(); wait { Telefon.now?.phase == "vorbei" }; assertEquals(Telefon.NO_WAY, Telefon.now!!.said)
        Telefon.away(); wait { Telefon.now == null }; Telefon.call(context, erika, cid); wait { Telefon.now?.id?.isNotEmpty() == true }; told(max); max.phone.decline(Telefon.now!!.id); comes()
        wait { Telefon.now?.said == "Abgelehnt" }; assertTrue(Telefon.now!!.offer)
    }

    @Test
    fun steadyRate() {
        val line = WebRtc.steady("m=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=rtpmap:111 opus/48000/2\r\na=fmtp:111 minptime=10;useinbandfec=1\r\na=ptime:20\r\n")
        assertTrue("cbr=1" in line && "usedtx=0" in line); assertEquals(4, line.split("\r\n").count { it.isNotEmpty() })
    }

    /** The screens, and each button does its own. */
    @Test
    fun screens() {
        val now = androidx.compose.runtime.mutableStateOf<Anruf?>(null); val named = androidx.compose.runtime.mutableStateOf(true); val done = mutableListOf<String>()
        show { AnrufBild(now.value, named.value, null, null, named.value, { done += "an" }, { done += "ab" }, { done += "aus" }, { done += "stumm $it" }, { done += it }, { done += "schreiben" }, { done += "sprechen" }) }
        val call = Anruf("1", "c", "Max Mustermann", false, "klingelt", "Sprachanruf")
        now.value = call; shot("anruf-1-klingelt"); compose.onNodeWithContentDescription("Annehmen").performClick(); compose.onNodeWithContentDescription("Ablehnen").performClick(); compose.onNodeWithText("Nachricht schicken").performClick()
        named.value = false; shot("anruf-2-gesperrt"); assertFalse(there("Max Mustermann")); assertFalse(there("Nachricht schicken")); named.value = true
        now.value = call.copy(phase = "ruft", said = "Wird angerufen …", out = true); shot("anruf-3-ruft")
        now.value = call.copy(phase = "spricht", said = "", muted = true, since = android.os.SystemClock.elapsedRealtime()); compose.mainClock.autoAdvance = false; androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications(); repeat(5) { compose.mainClock.advanceTimeByFrame(); Shadows.shadowOf(android.os.Looper.getMainLooper()).idle() }; if (out != null) captureScreenRoboImage("$out/anruf-4-spricht.png")
        compose.onNodeWithContentDescription("Stumm").performClick(); compose.onNodeWithContentDescription("Lautsprecher").performClick(); compose.onNodeWithContentDescription("Auflegen").performClick()
        now.value = call.copy(phase = "vorbei", said = "Keine Antwort", offer = true); compose.mainClock.autoAdvance = true; shot("anruf-5-keine-antwort")
        compose.onNodeWithContentDescription("Sprachnachricht").performClick(); compose.onNodeWithContentDescription("Schreiben").performClick()
        assertEquals(listOf("an", "ab", "schreiben", "stumm false", "laut", "aus", "sprechen", "schreiben"), done)
    }

    @Test
    @Config(fontScale = 2f)
    fun screensLarge() {
        val now = androidx.compose.runtime.mutableStateOf(Anruf("1", "c", "Maximiliane Mustermann-Beispielhausen", true, "vorbei", "Keine Antwort", offer = true))
        show { AnrufBild(now.value, true, null, null, true, {}, {}, {}, {}, {}, {}, {}) }
        shot("anruf-6-gross"); now.value = now.value.copy(phase = "verbindet", said = "Verbindet …", outlets = listOf("ohr", "laut", "bluetooth"), outlet = "bluetooth"); shot("anruf-7-gross")
        for (b in listOf("Stumm", "Auflegen", "Bluetooth")) compose.onNodeWithContentDescription(b).assertIsDisplayed()
    }

    /** In the conversation: the receiver on top, one line per call, calling back. */
    @Test
    fun inTheConversation() {
        for (one in listOf(erika, max)) one.phone.knows = { true }
        val cid = erika.others(max.username, max); val first = max.phone.call(cid, SDP); erika.fetch(); max.phone.end(first); erika.fetch(); var calls = 0
        show { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, onPhone = { calls++ }) }
        until { there("Zurückrufen") }; shot("anruf-8-verlauf"); compose.onNodeWithText("Zurückrufen").performClick(); compose.onNodeWithContentDescription("Anrufen").performClick(); assertEquals(2, calls)
    }

    /** ccc6a90d: neither leaving nor taking somebody out happens at the first tap. */
    @Test
    fun askedBeforeLeaving() {
        val cid = erika.start(listOf(max.username, lena.username)); val done = mutableListOf<String>()
        show { Details(erika, cid, 0, {}, { done += it }, GroupActions(leave = { done += "weg" })) }
        until { there("Entfernen") }; compose.onAllNodesWithText("Entfernen")[0].performScrollTo().performClick()
        until { there("Abbrechen") }; shot("gruppe-1-entfernen"); assertTrue(done.isEmpty())
        compose.onNodeWithText("Abbrechen").performClick(); until { !there("Abbrechen") }; assertTrue(done.isEmpty())
        compose.onAllNodesWithText("Entfernen")[0].performClick(); until { there("Abbrechen") }
        compose.onAllNodesWithText("Entfernen").let { it[it.fetchSemanticsNodes().size - 1] }.performClick(); assertEquals(1, done.size); assertTrue(done[0] in listOf(max.username, lena.username))
        until { !there("Abbrechen") }
        compose.onNodeWithText("Unterhaltung verlassen").performScrollTo().performClick()
        until { there("Unterhaltung verlassen?") }; shot("gruppe-2-verlassen"); assertEquals(1, done.size)
        compose.onNodeWithText("Verlassen").performClick(); assertEquals("weg", done.last())
    }

    @Test
    fun afterLeaving() {
        val cid = erika.start(listOf(max.username, lena.username)); erika.remove(cid, listOf(lena.username)); erika.add(cid, listOf(lena.username)); erika.leave(cid)
        for (line in listOf("entfernt", "hinzugefügt")) assertTrue(line, erika.chat(cid).getJSONArray("messages").toString().contains("Du hast Lena Mustermann " + if (line == "entfernt") "aus der Unterhaltung entfernt." else "hinzugefügt."))
        show { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }
        until { there("Du hast die Unterhaltung verlassen.") }; shot("gruppe-3-danach")
        assertTrue(compose.onAllNodesWithText("hat dich", substring = true).fetchSemanticsNodes().isEmpty())
    }

    /** Michelle 28.12.: a headset that is there but cannot be reached – it vanishes and comes back, and the sound must not follow. */
    @Test
    fun whereItComesOut() {
        val all = listOf("ohr", "laut", "bluetooth"); val without = listOf("ohr", "laut")
        val a = Ausgabe(); assertEquals("bluetooth", a.begin(all, 0)); assertEquals("ohr", a.left(without, 1500))
        repeat(27) { assertNull(a.came(listOf("bluetooth"), 2000L + it * 1000)); assertNull(a.left(without, 2500L + it * 1000)) }
        assertEquals("bluetooth", a.tap("bluetooth", 40_000)); assertEquals("ohr", a.failed(all, 46_000)); assertNull(a.came(listOf("bluetooth"), 47_000))
        assertEquals("kabel", a.came(listOf("kabel"), 50_000)); assertEquals("ohr", a.left(all, 90_000))
        // a good one that was out of reach once comes back by itself
        val b = Ausgabe(); b.begin(without, 0); assertEquals("bluetooth", b.came(listOf("bluetooth"), 100)); assertNull(b.really("bluetooth", all, 900))
        assertNull(b.really("ohr", all, 60_000)); assertEquals("ohr", b.left(without, 60_010)); assertEquals("bluetooth", b.came(listOf("bluetooth"), 70_000))
        // the moto g84: it stays in the list, only what is really used goes to and fro
        val d = Ausgabe(); d.begin(all, 0); assertNull(d.really("ohr", all, 100)); assertNull(d.really("bluetooth", all, 800)); assertNull(d.really("ohr", all, 1600)); assertNull(d.left(all, 1610))
        assertNull(d.really("bluetooth", all, 2400)); assertEquals("ohr", d.really("ohr", all, 3200))
        repeat(20) { assertNull(d.really("bluetooth", all, 4000L + it * 1600)); assertNull(d.came(listOf("bluetooth"), 4100L + it * 1600)); assertNull(d.really("ohr", all, 4800L + it * 1600)); assertEquals("ohr", d.wanted) }
        assertEquals("bluetooth", d.tap("bluetooth", 60_000)); d.really("bluetooth", all, 61_000); assertNull(d.really("ohr", all, 200_000))          // two hiccups far apart are no failure
        d.really("bluetooth", all, 201_000); assertNull(d.really("ohr", all, 400_000)); assertEquals("bluetooth", d.wanted)
        // what a finger chose stays
        val c = Ausgabe(); c.begin(without, 0); c.tap("laut", 10); assertNull(c.came(listOf("bluetooth"), 20)); assertEquals("laut", c.wanted)
    }

    @Test
    fun choosingWhere() {
        val now = androidx.compose.runtime.mutableStateOf(Anruf("1", "c", "Max Mustermann", true, "verbindet", "Verbindet …", outlets = listOf("ohr", "laut", "bluetooth"))); val done = mutableListOf<String>()
        show { AnrufBild(now.value, true, null, null, true, {}, {}, {}, {}, { done += it }, {}, {}) }
        compose.onNodeWithContentDescription("Hörer").performClick(); shot("anruf-9-ausgabe"); assertTrue(done.isEmpty())
        compose.onNodeWithText("Bluetooth").performClick(); assertEquals(listOf("bluetooth"), done); assertFalse(there("Lautsprecher"))
        now.value = now.value.copy(coming = "bluetooth"); compose.onNodeWithContentDescription("Bluetooth …").assertIsDisplayed()
        now.value = now.value.copy(coming = null, outlet = "kabel", outlets = listOf("laut", "kabel")); compose.onNodeWithContentDescription("Lautsprecher").performClick(); assertEquals("laut", done.last())
        now.value = now.value.copy(outlet = "laut"); shot("anruf-10-laut"); compose.onNodeWithContentDescription("Lautsprecher").performClick(); assertEquals("kabel", done.last())
    }

    @Test
    fun notMissedWhileItRings() {
        fake(); val cid = erika.others(max.username, max); val id = max.phone.call(cid, SDP); comes(); wait { Telefon.now?.phase == "klingelt" }
        show { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, onPhone = {}) }
        until { there("Sprachanruf") }; assertFalse(there("Zurückrufen")); max.phone.end(id); comes(); until { there("Zurückrufen") }; assertTrue(there("Verpasster Sprachanruf"))
    }
}
