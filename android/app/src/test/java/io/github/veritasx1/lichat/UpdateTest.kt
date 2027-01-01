package io.github.veritasx1.lichat

import android.content.Context
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.content.pm.Signature
import androidx.test.core.app.ApplicationProvider
import li.aktualisierung.LiUpdate
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.io.File
import java.net.InetAddress
import java.net.ServerSocket
import java.security.MessageDigest
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread

/** The app's own update (LiMaterial kern, LiUpdate): two at once, a slow server, a download that breaks off. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class UpdateTest {
    private val context: Context = ApplicationProvider.getApplicationContext()
    private val apk = ByteArray(400_000) { (it * 31 + it / 997).toByte() }
    private val asked = AtomicInteger()
    private lateinit var server: ServerSocket
    /** How much of it comes before the server hangs up. */
    @Volatile private var most = apk.size
    @Volatile private var ranges = true
    /** Says no with this instead. */
    @Volatile private var refuses = 0
    /** vorschau.json; null: there is none. */
    @Volatile private var previewJson: String? = null
    private val cm get() = context.getSystemService(android.net.ConnectivityManager::class.java)
    private val net by lazy { cm.activeNetwork!! }
    private fun leads(out: Boolean, wifi: Boolean = true) = org.robolectric.shadows.ShadowNetworkCapabilities.newInstance().also { c ->
        if (out) for (one in listOf(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET, android.net.NetworkCapabilities.NET_CAPABILITY_VALIDATED)) shadowOf(c).addCapability(one)
        if (wifi) shadowOf(c).addCapability(android.net.NetworkCapabilities.NET_CAPABILITY_NOT_METERED)
    }
    private fun network(out: Boolean, wifi: Boolean = true) { shadowOf(cm).setNetworkCapabilities(net, leads(out, wifi)) }
    private val begins = java.util.Collections.synchronizedList(mutableListOf<Int>())
    private val source get() = "http://127.0.0.1:${server.localPort}/"
    private val sha = MessageDigest.getInstance("SHA-256").digest(apk).joinToString("") { "%02x".format(it) }
    private val stand get() = LiUpdate.Stand("9.9.9", 9999, "LiChat-9.9.9.apk", sha, apk.size.toLong(), emptyList())
    private val folder get() = File(context.cacheDir, "aktualisierung")

    @Suppress("DEPRECATION")
    @Before
    fun setUp() {
        folder.deleteRecursively(); LiUpdate.pausen = longArrayOf(20, 20, 20); network(true)
        server = ServerSocket(0, 20, InetAddress.getByName("127.0.0.1"))
        thread(isDaemon = true) { runCatching { while (true) server.accept().let { s -> thread(isDaemon = true) { runCatching { s.use {
            asked.incrementAndGet()
            val read = s.getInputStream().bufferedReader(); var from = 0; var asksVersion = false; var asksPreview = false
            while (true) { val line = read.readLine(); if (line != null && "version.json" in line) asksVersion = true; if (line != null && "vorschau.json" in line) asksPreview = true; if (line.isNullOrEmpty()) break; if (ranges && line.startsWith("Range: bytes=")) from = line.removePrefix("Range: bytes=").trimEnd('-').toInt() }
            begins.add(from)
            if (refuses != 0) { s.getOutputStream().write("HTTP/1.1 $refuses No\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".toByteArray()); return@use }
            if (asksPreview) { asked.decrementAndGet(); begins.removeAt(begins.size - 1); val json = previewJson?.toByteArray()
                s.getOutputStream().write((if (json == null) "HTTP/1.1 404 No\r\nContent-Length: 0" else "HTTP/1.1 200 OK\r\nContent-Length: ${json.size}").toByteArray() + "\r\nConnection: close\r\n\r\n".toByteArray() + (json ?: ByteArray(0))); return@use }
            if (asksVersion) { val json = """{"version":"9.9.9","code":9999,"datei":"LiChat-9.9.9.apk","sha256":"$sha","groesse":${apk.size}}""".toByteArray()
                s.getOutputStream().write("HTTP/1.1 200 OK\r\nContent-Length: ${json.size}\r\nConnection: close\r\n\r\n".toByteArray() + json); return@use }
            val out = s.getOutputStream(); val end = minOf(apk.size, from + most)
            out.write(((if (from > 0) "HTTP/1.1 206 Partial Content\r\nContent-Range: bytes $from-${apk.size - 1}/${apk.size}" else "HTTP/1.1 200 OK") + "\r\nContent-Length: ${apk.size - from}\r\nConnection: close\r\n\r\n").toByteArray())
            for (at in from until end step 20_000) { out.write(apk, at, minOf(20_000, end - at)); out.flush(); Thread.sleep(30) }
        } } } } } }
        // the same certificate on both sides, and newer
        val sign = arrayOf(Signature("30820122"))
        fun info(code: Long) = PackageInfo().apply { packageName = context.packageName; longVersionCode = code; signatures = sign
            signingInfo = org.robolectric.shadow.api.Shadow.newInstanceOf(android.content.pm.SigningInfo::class.java).also { shadowOf(it).setSignatures(sign); shadowOf(it).setPastSigningCertificates(sign) } }
        shadowOf(context.packageManager).installPackage(info(1))
        shadowOf(context.packageManager).setPackageArchiveInfo(File(folder, stand.datei).path, info(9999))
    }

    @After
    fun tearDown() { server.close(); folder.deleteRecursively() }

    private fun load(progress: (LiUpdate.Weit) -> Unit = {}, patience: Int = Int.MAX_VALUE) = runCatching { LiUpdate.laden(context, source, stand, patience, fortschritt = progress) }

    /** Olaf 28.12., under way: a second tap while it loads – „Prüfsumme stimmt nicht“, then a path. */
    @Test
    fun twoAtOnceAreOne() {
        val got = arrayOfNulls<Result<File>>(3)
        val seen = java.util.Collections.synchronizedList(mutableListOf<LiUpdate.Weit>())
        val all = (0..2).map { i -> thread { Thread.sleep(i * 150L); got[i] = load({ if (i == 1) seen.add(it) }) } }
        all.forEach { it.join() }
        for (one in got) assertArrayEquals(apk, one!!.getOrThrow().readBytes())
        assertEquals("nur einmal geladen", 1, asked.get())
        assertTrue("auch der zweite sieht, wie weit es ist", seen.isNotEmpty() && seen.last().geladen == apk.size.toLong())
        assertEquals("nichts bleibt liegen", listOf(stand.datei), folder.list()!!.toList())
        load().getOrThrow(); assertEquals("schon da", 1, asked.get())
    }

    /** The network goes away again and again: on from where it was, nothing twice. */
    @Test
    fun onFromWhereItWas() {
        most = 150_000; val waited = AtomicInteger()
        assertArrayEquals(apk, load({ if (it.wartet) waited.incrementAndGet() }).getOrThrow().readBytes())
        assertEquals(listOf(0, 150_000, 300_000), begins.toList()); assertEquals(2, waited.get())
    }

    /** The server cannot begin in the middle: from the start, and still whole. */
    @Test
    fun serverWithoutPieces() {
        most = 150_000; load(patience = 0); most = apk.size; ranges = false
        assertArrayEquals(apk, load().getOrThrow().readBytes())
    }

    /** What lies there from before is broken: once more in one piece. */
    @Test
    fun brokenPieceIsFetchedAnew() {
        folder.mkdirs(); File(folder, "$sha.teil").writeBytes(ByteArray(100_000))
        assertArrayEquals(apk, load().getOrThrow().readBytes()); assertEquals(listOf(100_000, 0), begins.toList())
    }

    @Test
    fun givenUpIsSaidInWordsAndGoesOnLater() {
        most = 0
        val why = load().exceptionOrNull()!!.message!!
        assertEquals("Das Update konnte nicht geladen werden. Bitte versuche es noch einmal.", why); assertEquals("mit Geduld", 4, asked.get())
        most = 100_000; load(patience = 0); most = apk.size; begins.clear()
        assertArrayEquals(apk, load().getOrThrow().readBytes()); assertEquals("auch später weiter", listOf(100_000), begins.toList())
    }

    /** Fetched beforehand with little patience, and then the tap: that one does not give up with it. */
    @Test
    fun theTapHasMorePatience() {
        most = 60_000; var early: Result<File>? = null
        val before = thread { most = 0; early = load(patience = 0) }; Thread.sleep(5)
        val tap = arrayOfNulls<Result<File>>(1); val second = thread { tap[0] = load() }
        before.join(); most = apk.size; second.join()
        assertTrue(early!!.isFailure); assertArrayEquals(apk, tap[0]!!.getOrThrow().readBytes())
    }

    /** Michelle 28.12.: a short 503 threw away what was there, and it said „Wartet auf das Netz“. */
    @Test
    fun aServerThatIsAwayForAMoment() {
        most = 150_000; load(patience = 0); most = apk.size; begins.clear(); refuses = 503
        val said = java.util.Collections.synchronizedList(mutableListOf<Boolean>())
        assertArrayEquals(apk, load({ if (it.wartet) { said.add(it.server); refuses = 0 } }).getOrThrow().readBytes())
        assertEquals(listOf(150_000, 150_000), begins.toList()); assertEquals("der Server, nicht das Netz", listOf(true), said.toList())
    }

    /** Michelle 28.12.: without a network it gave up after nine minutes, and slept on for up to two when it was back. */
    @Test
    fun waitsForTheNetworkAndGoesOnAtOnce() {
        most = 0; network(false); var got: Result<File>? = null
        val said = java.util.Collections.synchronizedList(mutableListOf<Boolean>())
        val it = thread { got = load({ w -> if (w.wartet) said.add(w.server) }) }
        while (asked.get() < 8) Thread.sleep(10)
        assertTrue("wartet weiter", it.isAlive); assertTrue("das Netz, nicht der Server", said.none { s -> s })
        LiUpdate.pausen = longArrayOf(60_000); val before = asked.get()
        while (asked.get() == before) Thread.sleep(5)
        while (shadowOf(cm).networkCallbacks.isEmpty()) Thread.sleep(5)
        Thread.sleep(100); most = apk.size; network(true); val since = System.nanoTime()
        shadowOf(cm).networkCallbacks.forEach { c -> c.onCapabilitiesChanged(net, leads(true)) }
        it.join(10_000); assertTrue("sofort", System.nanoTime() - since < 8_000_000_000)
        assertArrayEquals(apk, got!!.getOrThrow().readBytes()); assertTrue("hört nicht weiter zu", shadowOf(cm).networkCallbacks.isEmpty())
    }

    /** Fetched beforehand: when the Wi-Fi goes away in the middle, not one byte over mobile data. */
    @Test
    fun beforehandOnlyOverWifi() {
        most = 150_000
        val r = runCatching { LiUpdate.laden(context, source, stand, 2, nurWlan = true) { if (it.wartet) network(true, wifi = false) } }
        assertTrue(r.isFailure); assertEquals(1, asked.get())
        most = apk.size; assertArrayEquals("nach dem Tipp weiter", apk, load().getOrThrow().readBytes()); assertEquals(listOf(0, 150_000), begins.toList())
    }

    /** Michelle 28.12.: started without a network, the service looked again only an hour later. */
    @Test
    fun looksAsSoonAsThereIsANetwork() {
        LiUpdate.einrichten(context, source, "LiChat", android.R.drawable.ic_menu_add, android.content.Intent(), { false }, { false })
        network(false); refuses = 503; LiUpdate.imHintergrund(); assertEquals(null, LiUpdate.zustand.stand)
        val it = thread { LiUpdate.warten(60_000) }
        while (shadowOf(cm).networkCallbacks.isEmpty()) Thread.sleep(5)
        refuses = 0; network(true); shadowOf(cm).networkCallbacks.forEach { c -> c.onCapabilitiesChanged(net, leads(true)) }
        it.join(5_000); assertTrue("wartet nicht weiter", !it.isAlive)
        LiUpdate.imHintergrund(); assertTrue(LiUpdate.zustand.bereit)
    }

    /** How often [round] ends within a second, while Android tells every callback about the network there is – as it does right after registering. */
    private fun rounds(round: () -> Unit): Int {
        val ended = AtomicInteger()
        val told = java.util.Collections.synchronizedSet(java.util.Collections.newSetFromMap(java.util.IdentityHashMap<Any, Boolean>()))
        val loop = thread { try { while (true) { round(); ended.incrementAndGet() } } catch (_: InterruptedException) { } }
        val until = System.nanoTime() + 1_000_000_000
        while (System.nanoTime() < until) { shadowOf(cm).networkCallbacks.toList().forEach { c -> if (told.add(c)) c.onCapabilitiesChanged(net, leads(true)) }; Thread.sleep(2) }
        loop.interrupt(); loop.join(5_000); assertTrue(!loop.isAlive); assertTrue("hört nicht weiter zu", shadowOf(cm).networkCallbacks.isEmpty())
        return ended.get()
    }
    private fun setUpUpdates() = LiUpdate.einrichten(context, source, "LiChat", android.R.drawable.ic_menu_add, android.content.Intent(), { false }, { false })

    /** 3b320b05: with updates off the wait ended at once, again and again. */
    @Test
    fun restsWhileUpdatesAreOff() {
        setUpUpdates(); Settings.setUpdates(context, false); val service = LiChatService()
        assertEquals(0, rounds { service.lookForUpdate(context, true, 60_000) }); assertEquals("fragt niemanden", 0, asked.get())
    }

    @Test
    fun turnedOnItLooksAtOnce() {
        setUpUpdates(); LiUpdate.umgeschaltet(); refuses = 503; Settings.setUpdates(context, false); val service = LiChatService()
        val loop = thread { try { while (true) service.lookForUpdate(context, true, 60_000) } catch (_: InterruptedException) { } }
        Thread.sleep(300); assertEquals(0, asked.get()); Settings.setUpdates(context, true)
        val until = System.nanoTime() + 5_000_000_000; while (asked.get() == 0 && System.nanoTime() < until) Thread.sleep(10)
        loop.interrupt(); loop.join(10_000); assertTrue("sieht sofort nach", asked.get() > 0)
    }

    /** Nobody looked before the wait – as while an update is under way. */
    @Test
    fun restsWithoutALookBefore() {
        LiUpdate::class.java.getDeclaredField("netzDabei").apply { isAccessible = true }.set(LiUpdate, null)          // left there by another case
        setUpUpdates(); assertEquals(0, rounds { LiUpdate.warten(60_000) })
    }

    /** Android tells an app that may not use the network just now that there is none, and the callback all the same. */
    @Test
    fun theSameNetworkEndsItOnlyOnce() {
        setUpUpdates(); network(false); refuses = 503
        assertTrue(rounds { LiUpdate.imHintergrund(); LiUpdate.warten(60_000) } <= 1)
    }

    private fun cases(what: String) = org.json.JSONObject(File(File(System.getProperty("lichat.server")).parentFile, "shared/updates/faelle.json").readText()).getJSONArray(what).let { a -> (0 until a.length()).map { a.getJSONObject(it) } }

    /** 486923f5: the same cases as on Ubuntu. */
    @Test
    fun whatKindOfUpdateItIs() {
        for (c in cases("art")) assertEquals(c.toString(), c.getString("art"), LiUpdate.art(c.getString("von"), c.getString("auf")))
        assertEquals("korrektur", LiUpdate.art("1.1-test", "1.1.1"))
    }

    @Test
    fun whatIsOffered() {
        fun one(c: org.json.JSONObject, key: String) = c.optJSONObject(key)?.let { LiUpdate.Stand(it.getString("version"), it.getLong("code"), "$key.apk", "", 0, emptyList(), it.getString("reife")) }
        for (c in cases("angebot")) {
            val mine = one(c, "installiert")!!
            val got = LiUpdate.auswahl(mine.version, mine.code, one(c, "stabil"), one(c, "vorschau").takeIf { c.getBoolean("schalter") })
            assertEquals(c.getString("fall"), if (c.isNull("angeboten")) null else c.getString("angeboten") + ".apk", got?.datei)
            if (got != null) assertEquals(c.getString("fall"), c.getString("sagt"), LiUpdate.artWorte(mine.version, got))
        }
    }

    private val preview get() = LiUpdate.Stand("10.0", 10_001, "LiChat-10.0-vorschau.apk", sha, apk.size.toLong(), emptyList(), LiUpdate.VORSCHAU)
    private fun json(reife: String?) = """{"version":"10.0","code":10001,"datei":"LiChat-10.0-vorschau.apk","sha256":"$sha","groesse":${apk.size}${if (reife == null) "" else ",\"reife\":\"$reife\""}}"""
    @Suppress("DEPRECATION")
    private fun lies(reife: String?, file: String = preview.datei) = shadowOf(context.packageManager).setPackageArchiveInfo(File(folder, file).path, PackageInfo().apply {
        val sign = arrayOf(Signature("30820122")); packageName = context.packageName; longVersionCode = 10_001; signatures = sign
        signingInfo = org.robolectric.shadow.api.Shadow.newInstanceOf(android.content.pm.SigningInfo::class.java).also { shadowOf(it).setSignatures(sign); shadowOf(it).setPastSigningCertificates(sign) }
        applicationInfo = android.content.pm.ApplicationInfo().apply { packageName = context.packageName; metaData = android.os.Bundle().apply { if (reife != null) putString("li.reife", reife) } }
    })

    /** Off: only the file for everybody. On: the preview, and when that file is missing, broken or something else, the stable one all the same. */
    @Test
    fun previewsOnlyForWhoWantsThem() {
        previewJson = json("vorschau")
        assertEquals("9.9.9", LiUpdate.pruefen(context, source)!!.version); assertEquals("10.0", LiUpdate.pruefen(context, source, true)!!.version)
        for (other in listOf(null, "kein json", json(null), json("stabil"), json("test"))) { previewJson = other; assertEquals(other, "9.9.9", LiUpdate.pruefen(context, source, true)!!.version) }
    }

    /** version.json is not signed: what the app itself says about it counts. */
    @Test
    fun aPreviewThatIsCalledStableIsRefused() {
        lies("vorschau"); val said = preview.let { LiUpdate.Stand(it.version, it.code, it.datei, it.sha256, it.groesse, it.neu) }
        assertTrue(runCatching { LiUpdate.laden(context, source, said) }.isFailure); assertEquals(0, folder.list()!!.size)
        assertArrayEquals(apk, LiUpdate.laden(context, source, preview).readBytes())
        folder.deleteRecursively(); lies(null); assertTrue("und umgekehrt", runCatching { LiUpdate.laden(context, source, preview) }.isFailure)
    }

    @Test
    fun switchedOffTheOfferIsGoneAtOnce() {
        var on = true; previewJson = json("vorschau"); lies("vorschau")
        LiUpdate.einrichten(context, source, "LiChat", android.R.drawable.ic_menu_add, android.content.Intent(), { false }, { false }, vorschau = { on })
        LiUpdate.laden(context, source, preview); LiUpdate.suchen(); assertEquals("10.0", LiUpdate.zustand.stand!!.version); assertTrue(LiUpdate.zustand.bereit)
        on = false; LiUpdate.umgeschaltet()
        assertEquals(null, LiUpdate.zustand.stand); assertTrue("auch das Geladene", folder.list()!!.none { "vorschau" in it })
        LiUpdate.suchen(); assertEquals("9.9.9", LiUpdate.zustand.stand!!.version)
        // LiUpdate is one for the whole process: nothing stays on offer for the next test
        on = true; LiUpdate.suchen(); on = false; LiUpdate.umgeschaltet(); assertEquals(null, LiUpdate.zustand.stand)
    }

    /** Turned off in the middle of the download: called off, without a word about something that failed. */
    @Test
    fun switchedOffWhileItLoads() {
        var on = true; previewJson = json("vorschau"); lies("vorschau")
        LiUpdate.einrichten(context, source, "LiChat", android.R.drawable.ic_menu_add, android.content.Intent(), { false }, { false }, vorschau = { on })
        LiUpdate.suchen(); LiUpdate.los(); while (LiUpdate.zustand.geladen < 100_000) Thread.sleep(5)
        on = false; LiUpdate.umgeschaltet(); assertEquals(null, LiUpdate.zustand.stand)
        Thread.sleep(1_500); assertEquals(LiUpdate.Zustand(), LiUpdate.zustand); assertTrue(folder.list()!!.joinToString(), folder.list()!!.none { "vorschau" in it || it.endsWith(".teil") })
    }

    @Test
    fun anotherFileIsRefused() {
        val other = LiUpdate.Stand("9.9.9", 9999, "LiChat-9.9.9.apk", "00".repeat(32), apk.size.toLong(), emptyList())
        val why = runCatching { LiUpdate.laden(context, source, other) }.exceptionOrNull()!!.message!!
        assertEquals("Das Update ist beschädigt angekommen. Es wurde nichts verändert.", why)
        assertEquals(0, folder.list()!!.size); assertEquals(1, asked.get())
    }
}
