package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.News
import io.github.veritasx1.lichat.core.SIGNED_OUT
import io.github.veritasx1.lichat.core.SignedOut
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.nio.file.Files

/** The standing connection against the real server (Michelle 27.12.): what was left lying goes out as soon as LiChat is
 *  connected, though nobody writes – not after the server's 50 s. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class ServiceTest {
    private val root: File = Files.createTempDirectory("lichat-dienst").toFile()
    private var server: Process? = null

    @After
    fun stop() { Hub.account = null; Hub.connected.value = false; server?.destroy(); root.deleteRecursively() }

    /** [says]: seconds until the next look instead of a waiting fetch; 0: only a refusal. Every one of them is a line in „waits“. */
    private fun two(says: Int? = null): Triple<Account, Account, String> {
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
import json, time
def serve(e, s):
    if ${if (says == null) "False" else "True"} and "warten=" in e.get("QUERY_STRING", ""):
        with open("${File(root, "waits").absolutePath}", "a") as f: print(e["QUERY_STRING"], file=f)
        s("${if (says == 0) "503 voll" else "200 OK"}", [("Content-Type", "application/json")]); return [json.dumps({"messages": [], "pause": ${says ?: 0}} if ${says ?: 0} else {"error": "voll"}).encode()]
    return app(e, s)
httpd = make_server("127.0.0.1", 0, serve, server_class=T, handler_class=Q)
print(httpd.server_port, *[app.store.create_invite() for _ in range(2)], flush=True)
httpd.serve_forever()
""").redirectErrorStream(true).start()
        val first = server!!.inputStream.bufferedReader().readLine().split(" ")
        fun person(name: String, invite: String) = File(root, name).let { Account.register(it, "http://127.0.0.1:${first[0]}", invite, name) { KeyVault.Plain.create(it) } }
        val erika = person("erika", first[1]); val max = person("max", first[2])
        val cid = erika.start(listOf("max"))
        max.fetch(); erika.fetch(); max.fetch(); erika.fetch()
        return Triple(erika, max, cid)
    }

    @Test
    fun whatWasLeftLyingGoesAtOnce() {
        val (erika, max, cid) = two()
        val token = erika.server.token
        erika.server.token = "falsch"
        try { erika.send(cid, "Liegengeblieben") } catch (_: LiChatException) { }
        val message = erika.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }
        assertEquals("fehler", message.getString("status"))
        erika.server.token = token
        Hub.account = erika
        val service = Robolectric.buildService(LiChatService::class.java).create()
        val begun = System.currentTimeMillis()
        service.startCommand(0, 1)
        try {
            while ((message.optString("status") == "fehler" || message.optString("status") == "wartet" || !Hub.connected.value) && System.currentTimeMillis() - begun < 20_000) Thread.sleep(20)
            val took = System.currentTimeMillis() - begun
            assertTrue("verbunden und gesendet nach $took ms", Hub.connected.value && took < 3_000)
            assertEquals(listOf("Liegengeblieben"), max.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
        } finally { service.destroy() }
    }

    /** The device is no longer known to the server (81ffc9ff): said in a sentence, asked seldom, kept over a restart, and over as soon as it is known again. */
    @Test
    fun signedOutIsSaidAndAskedSeldom() {
        val (erika, max, cid) = two(); val token = erika.server.token; erika.server.token = "falsch"; Hub.account = erika
        fun until(ms: Long = 10_000, what: () -> Boolean) { val end = System.currentTimeMillis() + ms; while (!what()) { assertTrue("zu spät: ${Hub.problem.value}", System.currentTimeMillis() < end); Thread.sleep(20) } }
        val said = java.util.Collections.synchronizedSet(mutableSetOf<String?>())
        val service = Robolectric.buildService(LiChatService::class.java).create(); service.startCommand(0, 1)
        try {
            until { said.add(Hub.problem.value); erika.signedOut.now && Hub.problem.value == SIGNED_OUT }; assertEquals("never a number", setOf(null, SIGNED_OUT), said + null)
            assertTrue(File(root, "erika/abgemeldet").exists()); assertTrue("known after a restart", Account(erika.folder, KeyVault.Plain.load(erika.folder)!!).signedOut.now)
            Hub.visible = true; Thread.sleep(200); Hub.problem.value = "steht noch"; Thread.sleep(6_500); assertEquals("nobody asked meanwhile", "steht noch", Hub.problem.value)
            max.send(cid, "für dich"); erika.server.token = token; Hub.lookAgain()
            until { Hub.connected.value }; assertEquals(null, Hub.problem.value); assertFalse(erika.signedOut.now); assertFalse(File(root, "erika/abgemeldet").exists())
        } finally { Hub.visible = false; Hub.problem.value = null; service.destroy() }
    }

    @Test
    fun oneNoIsNoSignOut() {
        val folder = File(root, "x").apply { mkdirs() }; val out = SignedOut(folder); val no = LiChatException("nein", status = 401)
        assertEquals(null, out.said(no)); out.over(); assertEquals(null, out.said(no)); assertEquals("Störung", out.said(LiChatException("Störung", status = 500))); assertEquals(null, out.said(no)); assertFalse(out.now)
        assertEquals(SIGNED_OUT, out.said(no)); assertEquals("too many tries change nothing", SIGNED_OUT, out.said(LiChatException("zu viele Versuche", status = 429))); assertEquals(SIGNED_OUT, out.said(java.io.IOException()))
        assertTrue(SignedOut(folder).now); out.over(); assertFalse(SignedOut(folder).now)
        File(folder, "konto-loeschen").writeText("begonnen"); repeat(3) { assertEquals("nein", out.said(no)) }; assertFalse(out.now)
    }

    /** Runs the service for [ms] and counts the waiting fetches. */
    private fun waits(says: Int, ms: Long, then: (() -> Int) -> Unit = {}): Int {
        val (erika) = two(says); val file = File(root, "waits"); fun seen() = if (file.exists()) file.readLines().size else 0
        Hub.account = erika; val service = Robolectric.buildService(LiChatService::class.java).create(); service.startCommand(0, 1)
        try { Thread.sleep(ms); val n = seen(); then(::seen); assertTrue(file.readLines().all { "pause=1" in it }); return n } finally { service.destroy() }
    }

    /** A server that takes no waiting fetch, but answers the others: the pauses grow all the same – at 0, 2 and 6 s, not every 2 s. */
    @Test
    fun no_room_and_refused() { val n = waits(0, 7_000); assertTrue("$n", n in 2..3) }

    /** It says when to come again: connected all the same, and opening LiChat asks at once. */
    @Test
    fun no_room_and_told_when() {
        val n = waits(30, 2_500) { seen -> assertTrue(Hub.connected.value); val before = seen(); Hub.lookAgain(); Thread.sleep(1_000); assertEquals(before + 1, seen()) }
        assertEquals(1, n)
    }

    /** The process ended while it rang: the next one makes it quiet, and so do its buttons. */
    @Test
    fun a_call_left_over_rings_no_more() {
        val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.app.Application>(); val manager = context.getSystemService(android.app.NotificationManager::class.java)
        fun left() { AnrufDienst.channel(context); manager.notify(7401, AnrufDienst.ringing(context, Anruf("", "", "Erika", false, "klingelt"))); assertEquals(1, manager.activeNotifications.size) }
        left(); (context as LiChatApplication).onCreate(); assertEquals(0, manager.activeNotifications.size)
        for (what in listOf("ablehnen", "auflegen")) { left(); Robolectric.buildService(AnrufDienst::class.java, android.content.Intent(what)).create().startCommand(0, 1); assertEquals(what, 0, manager.activeNotifications.size) }
    }

    /** Every tone has a channel of its own, with its vibration (c7726964, ed4e0eea). */
    @Test
    fun tones() {
        val (erika, max, cid) = two(); val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.app.Application>()
        val manager = context.getSystemService(android.app.NotificationManager::class.java); val seen = org.robolectric.Shadows.shadowOf(manager)
        fun ids() = manager.notificationChannels.map { it.id }.filter { it.startsWith("nachrichten") && it != Notifications.QUIET }.toSet()
        // the old channel, made quieter by its owner: the new ones are the same, the old one goes once it is known that nobody uses it
        manager.createNotificationChannel(android.app.NotificationChannel("nachrichten", "Nachrichten", android.app.NotificationManager.IMPORTANCE_LOW))
        Notifications.channels(context); assertEquals(setOf("nachrichten", "nachrichten-ton-zweiklang"), ids())
        Hub.account = erika; Notifications.channels(context); assertEquals(setOf("nachrichten-ton-zweiklang"), ids())
        val channel = manager.getNotificationChannel("nachrichten-ton-zweiklang")
        assertEquals(android.app.NotificationManager.IMPORTANCE_LOW, channel.importance); assertEquals("android.resource://${context.packageName}/raw/ton_zweiklang", channel.sound.toString())
        assertEquals(listOf(5L, 45L, 75L, 70L), channel.vibrationPattern.toList())
        assertEquals(24, Toene.all(context).size)
        for (t in Toene.all(context)) assertTrue(t.file, context.resources.getIdentifier(t.file, "raw", context.packageName) != 0)
        fun comes(group: String? = null): String { max.send(cid, "Hallo"); erika.fetch().filter { it.kind == News.Kind.Text }.forEach { Notifications.message(context, it, "Max Mustermann", group, tone = erika.tone(cid)) }; return seen.allNotifications.last().channelId }
        assertEquals("nachrichten-ton-zweiklang", comes()); Settings.setTone(context, true, "glocke"); assertEquals("nachrichten-ton-glocke", comes("Kegeln")); assertEquals("nachrichten-ton-zweiklang", comes())
        erika.setTone(cid, "keiner"); assertEquals("nachrichten-ton-keiner", comes()); assertEquals(null, manager.getNotificationChannel("nachrichten-ton-keiner").sound); assertTrue(manager.getNotificationChannel("nachrichten-ton-keiner").shouldVibrate())
        erika.setTone(cid, "gibtesnicht"); assertEquals("nachrichten-ton-zweiklang", comes()); assertEquals("Standard (Zweiklang)", Toene.said(context, "gibtesnicht", false))
        erika.setTone(cid, "android"); assertEquals("nachrichten", comes()); Toene.tidy(context); assertTrue("nachrichten" in ids())
        erika.setTone(cid, null); Settings.setTone(context, true, "zweiklang"); Notifications.cancel(context, cid); Toene.tidy(context); assertEquals(setOf("nachrichten-ton-zweiklang"), ids())
    }

    /** 985e58ed: over, broken, or repeated by Android – the sign in the list goes back each time. The tones last ten minutes here: in the
     *  whole run Robolectric's clock was seen to go two seconds ahead by itself, a tone of one second was over then. */
    @Test
    fun aToneTriedEnds() {
        val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.app.Application>(); val made = mutableListOf<org.robolectric.shadows.ShadowMediaPlayer>(); var last: android.media.MediaPlayer? = null
        org.robolectric.shadows.ShadowMediaPlayer.setMediaInfoProvider { org.robolectric.shadows.ShadowMediaPlayer.MediaInfo(600_000, 0) }
        org.robolectric.shadows.ShadowMediaPlayer.setCreateListener { player, shadow -> made += shadow; last = player }
        val main = org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper())
        fun over() = made.last().state == org.robolectric.shadows.ShadowMediaPlayer.State.END
        try {
            Toene.play(context, "zweiklang", "eins"); assertEquals("eins", Toene.heard); main.idleFor(java.time.Duration.ofMillis(10)); assertEquals("eins", Toene.heard)
            made.last().invokeCompletionListener(); assertEquals(null, Toene.heard); assertTrue(over())
            Toene.play(context, "zweiklang"); main.idleFor(java.time.Duration.ofMillis(10)); made.last().invokeErrorListener(1, 1); assertEquals(null, Toene.heard); assertTrue(over())
            val begun = android.os.SystemClock.uptimeMillis(); Toene.play(context, "glocke"); last!!.isLooping = true
            main.idleFor(java.time.Duration.ofMillis(500_000)); assertEquals("glocke", Toene.heard)
            main.idleFor(java.time.Duration.ofMillis(100_300)); if (android.os.SystemClock.uptimeMillis() - begun < 600_700) assertEquals("glocke", Toene.heard)
            main.idleFor(java.time.Duration.ofMillis(500)); assertEquals(null, Toene.heard); assertTrue(over())
        } finally { Toene.stop() }
    }

    /** Who had chosen a tone for LiChat in Android's settings keeps it. */
    @Test
    fun aToneOfTheirOwnStays() {
        val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.app.Application>(); val manager = context.getSystemService(android.app.NotificationManager::class.java)
        manager.createNotificationChannel(android.app.NotificationChannel("nachrichten", "Nachrichten", 4).apply { setSound(android.net.Uri.parse("content://media/internal/audio/media/7"), null) })
        Notifications.channels(context); assertEquals("android", Toene.general(context, false)); assertEquals("android", Toene.general(context, true)); assertEquals(null, manager.getNotificationChannel("nachrichten-ton-zweiklang"))
    }

    /** „Antworten“ and „Gelesen“ in the notification (f133, f134). */
    @Test
    fun answeredInTheNotification() {
        val (erika, max, cid) = two(); Hub.account = erika; val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.app.Application>()
        Notifications.channels(context); Settings.setPreview(context, true); val manager = org.robolectric.Shadows.shadowOf(context.getSystemService(android.app.NotificationManager::class.java))
        fun comes(text: String) { max.send(cid, text); erika.fetch().filter { it.kind == News.Kind.Text }.forEach { Notifications.message(context, it, "Max Mustermann") } }
        fun note() = manager.allNotifications.lastOrNull { it.category == android.app.Notification.CATEGORY_MESSAGE }
        fun labels() = note()?.actions.orEmpty().map { it.title.toString() }
        max.send(cid, "Hallo"); erika.fetch(); erika.markRead(cid)
        comes("Kommst du?"); assertEquals(listOf("Antworten", "Gelesen"), labels()); assertTrue(note()!!.actions.all { it.isAuthenticationRequired && !it.allowGeneratedReplies })
        assertTrue(note()!!.actions[1].actionIntent.isImmutable); assertEquals(1, erika.unread(cid))
        MitteilungEmpfaenger.act(context, erika, MitteilungEmpfaenger.REPLY, cid, "  "); assertTrue(note() != null)          // nothing written: it stays
        MitteilungEmpfaenger.act(context, erika, MitteilungEmpfaenger.REPLY, cid, " Bin gleich da "); Notifications.cancel(context, cid); assertTrue(note() != null)          // the service, right after
        fun later() = org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(2))
        later()
        assertEquals(null, note()); assertEquals(0, erika.unread(cid)); assertEquals(listOf("Bin gleich da"), max.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
        comes("Gut"); MitteilungEmpfaenger.act(context, erika, MitteilungEmpfaenger.READ, cid, null); assertEquals(null, note()); assertEquals(0, erika.unread(cid))
        // without the preview it does not say who: no answer; with the app lock neither
        Settings.setPreview(context, false); comes("Eins"); assertEquals(listOf("Gelesen"), labels()); Settings.setLock(context, true); comes("Zwei"); assertEquals(emptyList<String>(), labels())
        Settings.setLock(context, false); Settings.setPreview(context, true); comes("Drei")
        // switched off, or the app lock on: what is shown already loses names and words, and an earlier one does not come back
        fun words() = manager.allNotifications.joinToString { n -> n.extras.keySet().map { n.extras.get(it) }.joinToString { if (it is Array<*>) it.joinToString() else it.toString() } }
        for (off in listOf({ Settings.setPreview(context, false) }, { Settings.setLock(context, true) })) {
            comes("Vier Uhr am See"); AnrufDienst.missed(context, cid, "Max Mustermann"); Notifications.hint(context, cid, "Max Mustermann", "ton", 60.0); assertTrue("Vier Uhr" in words() && "Mustermann" in words())
            off(); assertFalse(words(), "Uhr" in words() || "Mustermann" in words()); assertEquals("missed and message", 2, manager.allNotifications.size); assertTrue("Verpasster Anruf" in words())
            Notifications.again(context, cid); assertFalse("Uhr" in words()); Settings.setPreview(context, true); Settings.setLock(context, false); Notifications.cancel(context, cid)
        }
        comes("Drei")
        // no connection: it stands in the conversation and says so
        val token = erika.server.token; erika.server.token = "falsch"; MitteilungEmpfaenger.act(context, erika, MitteilungEmpfaenger.REPLY, cid, "Unterwegs"); erika.server.token = token; later()
        val failed = manager.allNotifications.single { it.extras.getCharSequence("android.title").toString() == "Antwort nicht gesendet" }; assertTrue("versucht es wieder" in failed.extras.getCharSequence("android.text").toString())
        assertEquals("", erika.draft(cid)); Notifications.cancel(context, cid); assertTrue(manager.allNotifications.isEmpty())
        // something new meanwhile: that one stays
        comes("Fünf"); MitteilungEmpfaenger.act(context, erika, MitteilungEmpfaenger.REPLY, cid, "Ja"); comes("Sechs"); later(); assertEquals("Sechs", note()?.extras?.getCharSequence("android.text").toString()); Notifications.cancel(context, cid)
        // not possible at all: the words are kept
        comes("Vier"); erika.leave(cid); MitteilungEmpfaenger.act(context, erika, MitteilungEmpfaenger.REPLY, cid, "Zu spät"); assertEquals("Zu spät", erika.draft(cid)); Settings.setPreview(context, false)
    }

    /** b0a7914a: the notification says how many are unread, more than it shows; the home screen adds that up at the symbol. */
    @Test
    fun theNotificationCounts() {
        val (erika, max, cid) = two(); Hub.account = erika; val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.app.Application>()
        Notifications.channels(context); Settings.setPreview(context, true); Notifications.cancel(context, cid); val manager = org.robolectric.Shadows.shadowOf(context.getSystemService(android.app.NotificationManager::class.java))
        fun comes(n: Int) = repeat(n) { max.send(cid, "Nachricht $it"); erika.fetch().filter { it.kind == News.Kind.Text }.forEach { Notifications.message(context, it, "Max Mustermann") } }
        fun note() = manager.allNotifications.last { it.category == android.app.Notification.CATEGORY_MESSAGE }
        comes(1); assertEquals(1, note().number); comes(8); assertEquals(9, note().number); assertEquals(erika.unread(cid), note().number)
        Settings.setPreview(context, false); assertEquals(9, note().number); assertEquals("9 neue Nachrichten", note().extras.getCharSequence("android.text").toString())
        comes(1); assertEquals("10 neue Nachrichten", note().extras.getCharSequence("android.text").toString())
        erika.markRead(cid); Notifications.cancel(context, cid); comes(1); assertEquals(1, note().number); Notifications.cancel(context, cid)
    }

    /** e1a70e45: said once, until it is decided; what was there at the start is not news. */
    @Test
    fun aDecisionIsAskedForOnce() {
        val (erika, _, cid) = two()
        val context = org.robolectric.RuntimeEnvironment.getApplication(); val manager = org.robolectric.Shadows.shadowOf(context.getSystemService(android.app.NotificationManager::class.java))
        fun said() = manager.allNotifications.map { it.extras.getCharSequence("android.text").toString() }
        fun stranger(there: Boolean) { if (there) erika.chat(cid).put("fremd", org.json.JSONObject().put("AAAA", org.json.JSONObject().put("name", "max").put("von", "max").put("art", "angehalten"))) else erika.chat(cid).remove("fremd") }
        Settings.setPreview(context, true); Hub.openChat = null
        stranger(true); Warnung.look(context, erika); assertEquals("there at the start", emptyList<String>(), said())
        stranger(false); Warnung.look(context, erika); stranger(true); Warnung.look(context, erika)
        assertEquals(listOf("In „${erika.title(cid)}“ ist ein Gerät, das nicht bestätigt ist."), said())
        Notifications.cancelAsking(context, cid); Warnung.look(context, erika); assertEquals("only once", emptyList<String>(), said())
        stranger(false); Warnung.look(context, erika); stranger(true); erika.mute(cid, true); Warnung.look(context, erika); assertEquals("muted, too", 1, said().size)
        Settings.setPreview(context, false); assertEquals(listOf("Bitte ein Gespräch ansehen."), said())
        stranger(false); Warnung.look(context, erika); assertEquals(emptyList<String>(), said())
        // several (dfdb8f18): nothing new as long as one that was told is still there
        fun held(vararg keys: String) { erika.chat(cid).put("fremd", org.json.JSONObject().also { all -> keys.forEach { all.put(it, org.json.JSONObject().put("name", "max").put("von", "max").put("art", "angehalten")) } }); Warnung.look(context, erika) }
        Settings.setPreview(context, true); held("AAAA", "BBBB"); assertEquals(listOf("In „${erika.title(cid)}“ sind 2 Geräte, die nicht bestätigt sind."), said())
        Notifications.cancelAsking(context, cid); held("BBBB", "CCCC"); assertEquals(emptyList<String>(), said())
        held("CCCC"); assertEquals(listOf("In „${erika.title(cid)}“ ist ein Gerät, das nicht bestätigt ist."), said())
        stranger(false); Warnung.look(context, erika); assertEquals(emptyList<String>(), said()); Settings.setPreview(context, false)
    }

    @Test
    fun whoCallsIsNotShownToEverybody() {
        val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.app.Application>()
        fun shown(guarded: Boolean, mine: Boolean) = AnrufDienst.named(context, guarded, mine)
        for (mine in listOf(true, false)) { Settings.setPreview(context, false); Settings.setLock(context, false); assertFalse(shown(true, mine)); assertTrue(shown(false, mine))
            Settings.setPreview(context, true); assertTrue(shown(true, mine)); Settings.setLock(context, true); assertFalse(shown(true, mine)); assertEquals(mine, shown(false, mine)) }
        Settings.setLock(context, false); Settings.setPreview(context, false)
    }

    /** MainActivity is open to every app: a recording begins only if LiChat itself asked for it, once and right then. */
    @Test
    fun noOtherAppBeginsARecording() {
        val cid = "ab".repeat(16); assertEquals(null, Hub.toSpeak(cid)); Hub.speakTo(cid); assertEquals(null, Hub.toSpeak("anders")); assertEquals(null, Hub.toSpeak(cid))
        Hub.speakTo(cid); assertEquals(cid, Hub.toSpeak(cid)); assertEquals(null, Hub.toSpeak(cid))
        Hub.speakTo(cid); android.os.SystemClock.setCurrentTimeMillis(android.os.SystemClock.uptimeMillis() + 11_000); assertEquals(null, Hub.toSpeak(cid))
    }

    /** Before a backup code and before another device comes in: the phone's own lock once more – where there is one. */
    @Test
    @Config(sdk = [28])
    fun thePhonesLockIsAskedOnceMore() {
        val activity = org.robolectric.Robolectric.buildActivity(MainActivity::class.java).get(); val lock = org.robolectric.Shadows.shadowOf(activity.getSystemService(android.app.KeyguardManager::class.java))
        var went = 0; lock.setIsDeviceSecure(false); activity.confirm("Sicherung erstellen") { went++ }; assertEquals("no lock: nobody is shut out", 1, went)
        lock.setIsDeviceSecure(true)
        for ((answer, after) in listOf(android.app.Activity.RESULT_CANCELED to 1, android.app.Activity.RESULT_OK to 2)) {
            activity.confirm("Sicherung erstellen") { went++ }; assertEquals("asked first", 1, went); assertTrue(AppLock.prompting)
            val shadow = org.robolectric.Shadows.shadowOf(activity); shadow.receiveResult(shadow.nextStartedActivityForResult.intent, answer, null); assertEquals(after, went); assertFalse(AppLock.prompting)
        }
    }

    /** d1e25644: a file is what its name says. */
    @Test
    fun aFileIsWhatItsNameSays() {
        val app = org.robolectric.RuntimeEnvironment.getApplication(); val media = Media(app); val installer = "application/vnd.android.package-archive"
        fun open(name: String, mime: String): Pair<String?, android.content.Intent?> {
            val file = java.io.File(app.cacheDir, "geoeffnet/$name").apply { parentFile!!.mkdirs(); writeText("x") }
            val said = media.viewFile(file, org.json.JSONObject().put("name", name).put("mime", mime)); val begun = org.robolectric.Shadows.shadowOf(app).nextStartedActivity
            return said to (begun?.getParcelableExtra<android.content.Intent>(android.content.Intent.EXTRA_INTENT) ?: begun)
        }
        for (mime in listOf(installer, "Application/VND.android.package-archive", "$installer; a=b")) assertEquals("Die Datei ist nicht, was ihr Name sagt." to null, open("Urlaub", mime))
        org.robolectric.Shadows.shadowOf(android.webkit.MimeTypeMap.getSingleton()).addExtensionMimeTypeMapping("jpg", "image/jpeg")
        assertEquals("image/jpeg", open("Urlaub.jpg", installer).second!!.type); assertEquals("application/x-eigen", open("Plan.xyz", "application/x-eigen").second!!.type)
        assertEquals(installer, open("LiChat.apk", "image/jpeg").second!!.type)
    }

    /** While LiChat is closed a notice about my devices is said once, without what it is about; it goes with the notice. */
    @Test
    fun aNoticeAboutMyDevicesIsSaidOnce() {
        val (erika, _, _) = two(); val context = org.robolectric.RuntimeEnvironment.getApplication()
        val manager = org.robolectric.Shadows.shadowOf(context.getSystemService(android.app.NotificationManager::class.java))
        fun said() = manager.allNotifications.map { it.extras.getCharSequence("android.title").toString() to it.extras.getCharSequence("android.text").toString() }
        Hub.visible = false; Sicherungen.devices(context, erika); assertTrue(said().isEmpty())
        erika.profiles.put("liste_fremd", 1L); Sicherungen.devices(context, erika)
        assertEquals(listOf("Hinweis zu deinen Geräten" to "Öffne LiChat, um ihn zu lesen."), said())
        manager.setNotificationsEnabled(true); context.getSystemService(android.app.NotificationManager::class.java).cancelAll()
        Sicherungen.devices(context, erika); assertTrue("once", said().isEmpty())
        erika.profiles.put("verlauf_zu_gross", true); Sicherungen.devices(context, erika); assertEquals("another one", 1, said().size)
        erika.own.closeNotice(io.github.veritasx1.lichat.core.MINE); erika.own.closeNotice(io.github.veritasx1.lichat.core.TOO_MUCH)
        Sicherungen.devices(context, erika); assertTrue(said().isEmpty())
        Hub.visible = true; try { erika.profiles.put("verlauf_zu_gross", true); Sicherungen.devices(context, erika); assertTrue("open: the window says it", said().isEmpty()) } finally { Hub.visible = false }
    }
}
