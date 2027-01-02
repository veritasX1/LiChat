package io.github.veritasx1.lichat

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.dp
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.StatusChoice
import io.github.veritasx1.lichat.ui.*
import org.junit.After
import org.json.JSONObject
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
    fun stop() { Telefon.makeLine = ::WebRtc; Telefon.patience = 20; Telefon.hangUp(); Telefon.away(); wait { Telefon.now == null }; Telefon.farewell.submit {}.get(); Hub.account = null; TypingAnimation.running = true; server.destroy(); root.deleteRecursively() }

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
    private fun named(what: String) = compose.onAllNodesWithContentDescription(what).fetchSemanticsNodes().isNotEmpty()
    private fun there(text: String) = compose.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()
    private fun show(content: @androidx.compose.runtime.Composable () -> Unit) = compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) { content() } }

    private class Line(val way: (io.github.veritasx1.lichat.core.CallWay) -> Unit, val state: (Leitung.State) -> Unit, val light: (Boolean) -> Unit) : Leitung {
        var slow: (() -> Unit)? = null
        val eyes = java.util.Collections.synchronizedList(mutableListOf<String>())
        override fun camera(on: Boolean, front: Boolean): Boolean { eyes += if (!on) "aus" else if (front) "vorn" else "hinten"; return true }
        val got = java.util.Collections.synchronizedList(mutableListOf<String>())
        @Volatile var hears = true to true
        @Volatile var closed = false
        override fun offer(done: (String?) -> Unit) { way(WAY); if (late) slow = { done(SDP) } else done(SDP) }
        override fun answer(theirs: String, done: (String?) -> Unit) { got += "ruf"; way(WAY); if (late) slow = { done(SDP) } else done(SDP) }
        override fun take(theirs: String, done: (Boolean) -> Unit) { got += "an"; done(true) }
        override fun add(ways: List<io.github.veritasx1.lichat.core.CallWay>) { got += "wege ${ways.size}" }
        override fun sound(mine: Boolean, theirs: Boolean) { hears = mine to theirs }
        override fun close() { closed = true }
    }
    private companion object {
        @Volatile var late = false
        val SDP: String = org.json.JSONObject(File(File(System.getProperty("lichat.server")).parentFile, "shared/anrufe/faelle.json").readText()).getString("sdp")
        val WAY = io.github.veritasx1.lichat.core.CallWay("0", 0, "candidate:1 1 udp 2 192.0.2.1 5000 typ host")
    }
    private val context get() = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.app.Application>()
    private val lines = mutableListOf<Line>()
    private val relays = java.util.Collections.synchronizedList(mutableListOf<io.github.veritasx1.lichat.core.CallRelay?>())
    private fun Account.others(name: String, them: Account) = visibleChats().first { cid -> cid in them.visibleChats() && name in others(cid) }
    private fun fake() { Telefon.hangUp(); wait { !Telefon.busy }; Telefon.away(); wait { Telefon.now == null }; Telefon.seen(true)          // what the test before left behind
        Telefon.makeLine = { _, relay, way, state, light -> relays += relay; Line(way, state, light).also { lines += it } }; for (one in listOf(erika, max)) one.phone.knows = { true }; Hub.account = erika }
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
        val id = max.phone.call(cid, SDP); comes(); wait { Telefon.now?.id == id }; assertEquals("Sprachanruf", line(cid)); Telefon.accept(); wait { Telefon.now?.phase == "verbindet" }
        wait { told(max).contains("an") }; assertTrue(max.phone.ways(id, listOf(WAY))); comes(); wait { "wege 1" in lines[0].got }
        lines[0].state(Leitung.State.Failed); wait { Telefon.now?.phase == "vorbei" }; assertEquals(Telefon.NO_WAY, Telefon.now!!.said)
    }

    /** Back out of a backup, the devices not looked at yet: it rings, nothing of me goes out, and afterwards I can take it. */
    @Test
    fun devicesComeFirst() {
        fake(); val cid = erika.others(max.username, max); erika.profiles.put(io.github.veritasx1.lichat.core.RETURNING, org.json.JSONObject().put("stand", "frage"))
        val id = max.phone.call(cid, SDP); comes(); wait { Telefon.now?.id == id }; Telefon.accept(); Thread.sleep(300); Shadows.shadowOf(android.os.Looper.getMainLooper()).idle()
        assertEquals("klingelt", Telefon.now?.phase); assertTrue(lines.isEmpty()); assertFalse("an" in told(max))
        erika.profiles.remove(io.github.veritasx1.lichat.core.RETURNING); Telefon.accept(); wait { Telefon.now?.phase == "verbindet" }; wait { told(max).contains("an") }
    }

    private fun line(cid: String) = erika.chat(cid).getJSONArray("messages").let { io.github.veritasx1.lichat.ui.lastLine(it.getJSONObject(it.length() - 1), erika.username) }

    /** 4c1c3971: in the list it is a call while it rings, and missed only then. */
    @Test
    fun missedOnlyAfterwards() {
        fake(); val cid = erika.others(max.username, max); val id = max.phone.call(cid, SDP, picture = true); comes(); wait { Telefon.now?.id == id }
        assertEquals("Videoanruf", line(cid)); max.phone.end(id); comes(); wait { Telefon.now?.phase != "klingelt" }; assertEquals("Verpasster Videoanruf", line(cid))
    }

    /** In a conversation whose messages vanish, that somebody called does too: from the end of the call, or once the missed one is read. */
    @Test
    fun theLineVanishesAsWell() {
        fake(); val cid = erika.others(max.username, max); erika.vanishing.set(cid, 3600); max.fetch()
        fun all(who: Account) = who.chat(cid).getJSONArray("messages").let { a -> (0 until a.length()).map(a::getJSONObject) }.filter { it.has("anruf") }
        val now = System.currentTimeMillis() / 1000; val id = erika.phone.call(cid, SDP); max.fetch(); assertEquals(3600L, all(erika).single().getLong("frist"))
        erika.vanishing.due(now + 4000); max.vanishing.due(now + 4000); assertEquals("while it rings it stays", listOf(1, 1), listOf(erika, max).map { all(it).size })
        erika.phone.end(id); max.fetch(); erika.vanishing.due(now); assertTrue(all(erika).single().getLong("weg_um") in now + 3600..now + 3660)
        erika.vanishing.due(now + 3700); assertEquals(0, all(erika).size); max.vanishing.due(now + 3700); assertEquals("not read yet", 1, all(max).size)
        max.markRead(cid); max.vanishing.due(now + 90_000); assertEquals(0, all(max).size)
    }

    /** Hung up without a network: the screen goes away all the same, the other side hears of it once there is one, and before the next call. */
    @Test
    fun hungUpOffline() {
        fake(); val cid = erika.others(max.username, max); Telefon.call(context, erika, cid); wait { Telefon.now?.id?.isNotEmpty() == true }; told(max)
        val net = java.util.concurrent.CountDownLatch(1); Telefon.farewell.execute { net.await() }
        Telefon.hangUp(); wait { Telefon.now?.phase == "vorbei" }; wait { Telefon.now == null }; assertEquals(emptyList<String>(), told(max))
        Telefon.call(context, erika, cid); wait { Telefon.now?.phase == "ruft" }; Thread.sleep(200); assertTrue(Telefon.now!!.id.isEmpty()); net.countDown()
        wait { Telefon.now?.id?.isNotEmpty() == true }; assertEquals("klingelt", told(max).last())
    }

    @Test
    fun noWayBetweenUs() {
        fake(); Telefon.patience = 1; val cid = erika.others(max.username, max); Telefon.call(context, erika, cid); wait { Telefon.now?.id?.isNotEmpty() == true }
        told(max); max.phone.accept(Telefon.now!!.id, SDP); comes(); wait { Telefon.now?.phase == "vorbei" }; assertEquals(Telefon.NO_WAY, Telefon.now!!.said)
        Telefon.away(); wait { Telefon.now == null }; Telefon.call(context, erika, cid); wait { Telefon.now?.id?.isNotEmpty() == true }; told(max); max.phone.decline(Telefon.now!!.id); comes()
        wait { Telefon.now?.said == "Abgelehnt" }; assertTrue(Telefon.now!!.offer)
    }

    private fun bild(who: Account) = who.fetch().filter { it.kind == io.github.veritasx1.lichat.core.News.Kind.Call }.map { it.text + (it.attachment?.opt("an") ?: it.attachment?.opt("bild") ?: "") }

    /** A video call: the camera from the start, off, the other one, broken, and put away for a moment. */
    @Test
    fun withPictures() {
        fake(); val cid = erika.others(max.username, max); Telefon.call(context, erika, cid, video = true); wait { Telefon.now?.id?.isNotEmpty() == true && lines[0].eyes == listOf("vorn") }
        val id = Telefon.now!!.id; Thread.sleep(200); assertEquals(listOf("klingelt"), told(max)); assertEquals(true, max.phone.offerPicture(id)); assertFalse(Telefon.now!!.camera)
        lines[0].light(true); wait { Telefon.now!!.camera }; assertTrue(max.phone.accept(id, SDP, picture = false)); comes(); wait { Telefon.now?.phase == "verbindet" }; assertTrue(Telefon.now!!.can); assertFalse(Telefon.now!!.theirs)
        lines[0].state(Leitung.State.Connected); wait { Telefon.now?.phase == "spricht" }; told(max); max.phone.camera(id, true); comes(); wait { Telefon.now!!.theirs }
        Telefon.camera(false); wait { !Telefon.now!!.camera }; Thread.sleep(200); assertEquals(listOf("bildfalse"), bild(max)); Telefon.camera(true); wait { lines[0].eyes.last() == "vorn" }; assertFalse(Telefon.now!!.camera)
        lines[0].light(true); wait { Telefon.now!!.camera }; Thread.sleep(200); assertEquals(listOf("bildtrue"), bild(max)); Telefon.turn(); wait { lines[0].eyes.last() == "hinten" }
        Telefon.seen(false); wait { !Telefon.now!!.camera && lines[0].eyes.last() == "aus" }; Telefon.seen(true); wait { lines[0].eyes.last() == "hinten" }; lines[0].light(true); wait { Telefon.now!!.camera }
        lines[0].light(false); wait { !Telefon.now!!.camera }; assertEquals(Telefon.DARK, Telefon.now!!.said); Telefon.seen(false); Telefon.seen(true); Thread.sleep(200); assertEquals("aus", lines[0].eyes.last())
        max.phone.end(id); comes(); wait { Telefon.now?.phase == "vorbei" }; assertFalse(Telefon.now!!.theirs)
    }

    /** I am called with pictures; taking it with the camera tells nothing false, and who knows no pictures gets none. */
    @Test
    fun calledWithPictures() {
        fake(); val cid = erika.others(max.username, max); val id = max.phone.call(cid, SDP, picture = true); comes(); wait { Telefon.now?.phase == "klingelt" }
        assertTrue(Telefon.now!!.video && Telefon.now!!.can && Telefon.now!!.theirs); assertEquals("Videoanruf", Telefon.now!!.said); assertTrue(notes.allNotifications.any { it.extras.getCharSequence("android.text").toString() == "Videoanruf" })
        Telefon.accept(video = true); wait { lines.size == 1 && lines[0].eyes == listOf("vorn") }; Thread.sleep(200); assertEquals(listOf("antrue"), bild(max).filter { !it.startsWith("weg") })
        max.phone.end(id); comes(); wait { Telefon.now?.phase == "vorbei" }; Telefon.away(); wait { Telefon.now == null }
        max.phone.end(max.phone.call(cid, SDP, picture = true)); comes(); wait { notes.allNotifications.any { it.extras.getCharSequence("android.text").toString() == "Verpasster Videoanruf" } }
        max.phone.call(cid, SDP); comes(); wait { Telefon.now?.phase == "klingelt" }; assertFalse(Telefon.now!!.can); Telefon.accept(); wait { Telefon.now?.phase == "verbindet" }; Telefon.camera(true); Thread.sleep(200); assertFalse("vorn" in lines.last().eyes)
    }

    /** Put away while the description is still on its way: the camera stays off until one looks again (Michelle 29.12.). */
    @Test
    fun nobodyLooks() {
        fake(); val cid = erika.others(max.username, max); late = true
        try {
            Telefon.call(context, erika, cid, video = true); wait { lines.size == 1 && lines[0].slow != null }; Telefon.seen(false); lines[0].slow!!(); wait { Telefon.now?.id?.isNotEmpty() == true }
            Thread.sleep(200); assertFalse("vorn" in lines[0].eyes); Telefon.seen(true); wait { lines[0].eyes.last() == "vorn" }; Telefon.hangUp(); wait { Telefon.now?.phase == "vorbei" }; Telefon.away(); wait { Telefon.now == null }; Telefon.farewell.submit {}.get(); told(max)          // it has gone out
            max.phone.call(cid, SDP, picture = true); comes(); wait { Telefon.now?.phase == "klingelt" }; Telefon.accept(true); wait { lines.size == 2 && lines[1].slow != null }; Telefon.seen(false); lines[1].slow!!(); wait { Telefon.now?.phase == "verbindet" }
            Thread.sleep(300); assertFalse("vorn" in lines[1].eyes); assertEquals(listOf("antrue", "bildfalse"), bild(max).filter { !it.startsWith("weg") }); Telefon.seen(true); wait { lines[1].eyes.last() == "vorn" }
        } finally { late = false }
    }

    @Test
    fun screensWithPictures() {
        val now = androidx.compose.runtime.mutableStateOf(Anruf("1", "c", "Max Mustermann", false, "klingelt", "Videoanruf", video = true, can = true, theirs = true)); val done = mutableListOf<String>()
        show { AnrufBild(now.value, true, null, null, true, { done += "an $it" }, {}, {}, {}, {}, {}, {}, { done += "kamera $it" }, { done += "andere" },
            image = { own, where -> androidx.compose.foundation.layout.Box(where.background(if (own) androidx.compose.ui.graphics.Color(0xFF5B7FA6) else androidx.compose.ui.graphics.Color(0xFF7A6A52))) }) }
        shot("bild-1-klingelt"); compose.onNodeWithContentDescription("Nur Ton").performClick(); compose.onNodeWithContentDescription("Annehmen").performClick()
        now.value = now.value.copy(phase = "ruft", said = "Wird angerufen …", theirs = false, camera = true); shot("bild-2-ruft"); compose.onNodeWithContentDescription("Andere Kamera").performClick()
        now.value = now.value.copy(phase = "weg", said = "Verbindung unterbrochen …", theirs = true); shot("bild-3-beide"); compose.onNodeWithContentDescription("Kamera").performClick()
        now.value = now.value.copy(camera = false); shot("bild-4-nur-andere"); compose.onNodeWithContentDescription("Kamera").performClick()
        now.value = now.value.copy(theirs = false); shot("bild-5-ton"); for (b in listOf("Kamera", "Stumm", "Auflegen", "Lautsprecher")) compose.onNodeWithContentDescription(b).assertIsDisplayed()
        assertEquals(listOf("an false", "an true", "andere", "kamera false", "kamera true"), done)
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
        show { AnrufBild(now.value, named.value, null, null, named.value, { done += if (it) "an mit Bild" else "an" }, { done += "ab" }, { done += "aus" }, { done += "stumm $it" }, { done += it }, { done += "schreiben" }, { done += "sprechen" }) }
        val call = Anruf("1", "c", "Max Mustermann", false, "klingelt", "Sprachanruf")
        now.value = call; shot("anruf-1-klingelt"); compose.onNodeWithContentDescription("Annehmen").performClick(); compose.onNodeWithContentDescription("Ablehnen").performClick(); compose.onNodeWithText("Ablehnen und schreiben").performClick()
        named.value = false; shot("anruf-2-gesperrt"); assertFalse(there("Max Mustermann")); assertFalse(there("Ablehnen und schreiben")); named.value = true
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
        max.phone.end(max.phone.call(cid, SDP, picture = true)); erika.fetch(); var video = 0
        show { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, onPhone = { calls++; if (it) video++ }) }
        until { there("Zurückrufen") }; shot("anruf-8-verlauf"); assertTrue(there("Verpasster Videoanruf")); for (i in 0..1) compose.onAllNodesWithText("Zurückrufen")[i].performClick(); assertEquals(1, video)
        compose.onNodeWithContentDescription("Anrufen").performClick(); compose.onNodeWithContentDescription("Videoanruf").performClick(); assertEquals(4, calls); assertEquals(2, video)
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
        compose.onNodeWithText("Gespräch verlassen").performScrollTo().performClick()
        until { there("Gespräch verlassen?") }; shot("gruppe-2-verlassen"); assertEquals(1, done.size)
        compose.onNodeWithText("Verlassen").performClick(); assertEquals("weg", done.last())
    }

    @Test
    fun afterLeaving() {
        val cid = erika.start(listOf(max.username, lena.username)); erika.remove(cid, listOf(lena.username)); erika.add(cid, listOf(lena.username)); erika.leave(cid)
        for (line in listOf("entfernt", "hinzugefügt")) assertTrue(line, erika.chat(cid).getJSONArray("messages").toString().contains("Du hast Lena Mustermann " + if (line == "entfernt") "aus dem Gespräch entfernt." else "hinzugefügt."))
        show { ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }) }
        until { there("Du hast das Gespräch verlassen.") }; shot("gruppe-3-danach")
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

    /** Bubbles, calls and grey lines take each other's places in the list while it is scrolled and while new ones come in. */
    @Test
    fun callsAmongMessages() {
        for (one in listOf(erika, max)) one.phone.knows = { true }
        val cid = erika.others(max.username, max); val version = androidx.compose.runtime.mutableStateOf(0)
        fun missed(video: Boolean = false) { max.phone.end(max.phone.call(cid, SDP, picture = video)); erika.fetch() }
        fun grey(n: Int) = erika.chat(cid).getJSONArray("messages").put(org.json.JSONObject().put("system", true).put("text", "Zeile $n").put("at", System.currentTimeMillis() / 1000).put("mid", "grau$n"))
        for (n in 1..36) { if (n % 3 == 0) missed(n % 2 == 0) else if (n % 7 == 0) grey(n) else if (n % 2 == 0) erika.send(cid, "Nachricht $n") else { max.send(cid, "Antwort $n " + "lang ".repeat(n)); erika.fetch() } }
        show { ChatScreen(erika, cid, version.value, null, {}, {}, { _, _ -> }, onPhone = {}) }
        until { there("Zurückrufen") }
        val rows = compose.onAllNodes(hasScrollToIndexAction())[0]
        for (round in 1..3) {
            for (to in listOf(12, 30, 3, 22, 0, 34, 8, 0)) { rows.performScrollToIndex(to); compose.waitForIdle() }
            for (n in 1..6) { rows.performTouchInput { swipeDown(durationMillis = 90) }; compose.waitForIdle() }
            missed(); version.value++; compose.waitForIdle()
            for (n in 1..6) { rows.performTouchInput { swipeUp(durationMillis = 90) }; compose.waitForIdle() }
            grey(100 + round); max.send(cid, "Neu $round"); erika.fetch(); version.value++; compose.waitForIdle()
        }
        rows.performScrollToIndex(0); until { there("Neu 3") }
    }

    /** „Fertig“ of the editor lies where „Anrufen“ is: the second tap of a double one calls nobody, one a moment later does. */
    @Test
    fun doneTwiceCallsNobody() {
        for (one in listOf(erika, max)) one.phone.knows = { true }
        val cid = erika.others(max.username, max); var calls = 0; val open = androidx.compose.runtime.mutableStateOf(true)
        show { androidx.compose.foundation.layout.Box {
            ChatScreen(erika, cid, 0, null, {}, {}, { _, _ -> }, onPhone = { calls++ })
            if (open.value) MarkupEditor(photo, onCancel = { open.value = false }) { open.value = false }
            TapShield(if (open.value) 0 else -1)
        } }
        until { named("Fertig") }
        val at = compose.onNodeWithContentDescription("Fertig").fetchSemanticsNode().boundsInRoot
        val phone = compose.onNodeWithContentDescription("Anrufen").fetchSemanticsNode().boundsInRoot
        assertTrue("$at $phone", at.overlaps(phone)); val spot = at.intersect(phone).center
        fun tap() = compose.onAllNodes(isRoot())[0].performTouchInput { click(spot) }
        compose.mainClock.autoAdvance = false
        tap(); compose.mainClock.advanceTimeByFrame(); assertFalse("at once", named("Fertig")); tap()          // the photo is still being made
        val end = System.currentTimeMillis() + 10_000
        while (open.value) { assertTrue(System.currentTimeMillis() < end); Thread.sleep(5); Shadows.shadowOf(android.os.Looper.getMainLooper()).idle(); compose.mainClock.advanceTimeByFrame() }
        tap(); compose.mainClock.advanceTimeBy(100); assertEquals(0, calls)
        for (n in 1..4) { compose.mainClock.advanceTimeBy(700); tap() }; compose.mainClock.advanceTimeBy(100); assertEquals("whoever keeps tapping calls nobody", 0, calls)
        compose.mainClock.advanceTimeBy(CORNER_REST_MS + 100); tap(); compose.mainClock.advanceTimeBy(100); assertEquals(1, calls)
    }

    /** a4a5b20b: the question about a device goes, a missed call moves into its place – the second tap calls nobody, one a moment later does. */
    @Test
    fun theQuestionGoesAndNobodyIsCalled() {
        for (one in listOf(erika, max)) one.phone.knows = { true }
        val cid = erika.others(max.username, max); val chat = erika.chat(cid); val now = System.currentTimeMillis() / 1000
        repeat(3) { chat.getJSONArray("messages").put(JSONObject().put("mid", "ruf$it").put("from", max.username).put("at", now).put("text", "Verpasster Sprachanruf").put("system", true).put("anruf", JSONObject().put("stand", "besetzt").put("art", "ton"))) }
        chat.put("fremd", JSONObject().put("AAAA", JSONObject().put("name", max.username).put("von", JSONObject.NULL).put("art", "angehalten")))
        var calls = 0; val version = androidx.compose.runtime.mutableStateOf(0)
        show { ChatScreen(erika, cid, version.value, null, {}, {}, { _, _ -> }, onPhone = { calls++ }, decide = { chat.remove("fremd"); version.value++ }) }
        assertTrue("there is a question", erika.lists.question(cid) != null); until { there("Zurückrufen") && there("Trotzdem senden …") }; compose.waitForIdle()
        fun spots() = compose.onAllNodesWithText("Zurückrufen").fetchSemanticsNodes().map { it.boundsInRoot }
        val before = spots(); compose.mainClock.autoAdvance = false
        compose.runOnUiThread { chat.remove("fremd"); version.value++; androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications() }
        Shadows.shadowOf(android.os.Looper.getMainLooper()).idle(); compose.mainClock.advanceTimeBy(100); assertFalse(there("Trotzdem senden …"))
        val after = spots(); assertTrue("they moved: $before $after", before != after); val spot = after.last().center
        fun tap() = compose.onAllNodes(isRoot())[0].performTouchInput { click(spot) }
        tap(); compose.mainClock.advanceTimeBy(300); tap(); compose.mainClock.advanceTimeBy(100); assertEquals("a second tap calls nobody", 0, calls)
        compose.mainClock.advanceTimeBy(TAP_REST_MS + 100); tap(); compose.mainClock.advanceTimeBy(100); assertEquals("meant", 1, calls)
        compose.mainClock.autoAdvance = true
    }

    /** 464e5feb: „back“ and „Abbrechen“ throw nothing away unasked; with nothing drawn they just leave. */
    @Test
    fun marksAreNotLostByAccident() {
        val d = Drawing(android.graphics.BitmapFactory.decodeByteArray(photo, 0, photo.size)); var left = 0
        show { MarkupScreen(d, onCancel = { left++ }) {} }
        compose.onNodeWithContentDescription("Abbrechen").performClick(); compose.waitForIdle(); assertEquals(1, left)
        val canvas = compose.onNodeWithContentDescription("Foto zum Markieren")
        fun draw() = canvas.performTouchInput { swipe(androidx.compose.ui.geometry.Offset(centerX - 200, centerY), androidx.compose.ui.geometry.Offset(centerX + 200, centerY), 300) }
        draw(); compose.onNodeWithContentDescription("Abbrechen").performClick(); until { there("Markierungen verwerfen?") }; shot("markieren-verwerfen"); assertEquals(1, left)
        compose.onNodeWithText("Weiter bearbeiten").performClick(); until { !there("Markierungen verwerfen?") }; assertEquals(1, left); assertEquals(1, d.marks.size)
        compose.onNodeWithContentDescription("Abbrechen").performClick(); until { there("Verwerfen") }; compose.onNodeWithText("Verwerfen").performClick(); compose.waitForIdle(); assertEquals(2, left)
        d.undo(); compose.onNodeWithContentDescription("Abbrechen").performClick(); compose.waitForIdle(); assertEquals("taken back: nothing to lose", 3, left)
    }

    /** e2cd8382: what lies behind is not offered to accessibility services, and every colour takes 44 dp – also on a narrow screen. */
    @Test
    @Config(sdk = [34], qualifiers = "w360dp-h740dp-420dpi")
    fun markingHidesWhatLiesBehind() {
        val d = Drawing(android.graphics.BitmapFactory.decodeByteArray(photo, 0, photo.size)); var over by mutableStateOf(false); lateinit var view: android.view.View
        show {
            view = androidx.compose.ui.platform.LocalView.current
            androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier.fillMaxSize()) {
                androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier.size(60.dp).clickable { }.semantics { contentDescription = "Foto 1 entfernen" })
                if (over) MarkupScreen(d, onCancel = { }) {}
            }
        }
        org.robolectric.Shadows.shadowOf(compose.runOnIdle { view.context.getSystemService(android.view.accessibility.AccessibilityManager::class.java) }).setEnabled(true)
        fun offered(name: String) = compose.onNodeWithContentDescription(name).fetchSemanticsNode().id.let { id -> compose.runOnIdle { view.accessibilityNodeProvider.createAccessibilityNodeInfo(id) } } != null
        assertTrue("seen as long as nothing covers it", offered("Foto 1 entfernen"))
        over = true; compose.waitForIdle()
        assertFalse("behind", offered("Foto 1 entfernen")); assertTrue(offered("Abbrechen")); assertTrue(offered("Rot"))
        for (name in listOf("Schwarz", "Weiß", "Rot", "Gelb", "Grün", "Blau", "Andere Farbe")) compose.onNodeWithContentDescription(name).assertWidthIsAtLeast(44.dp).assertHeightIsAtLeast(44.dp).assertIsDisplayed()
        compose.onNodeWithContentDescription("Strichdicke").assertWidthIsAtLeast(120.dp).assertIsDisplayed(); shot("markieren-schmal")
    }
}
