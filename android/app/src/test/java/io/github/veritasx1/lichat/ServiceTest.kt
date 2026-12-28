package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.News
import org.junit.After
import org.junit.Assert.assertEquals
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

    private fun two(): Triple<Account, Account, String> {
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
print(httpd.server_port, *[app.store.create_invite() for _ in range(2)], flush=True)
httpd.serve_forever()
""").redirectErrorStream(true).start()
        val first = server!!.inputStream.bufferedReader().readLine().split(" ")
        fun person(name: String, invite: String) = File(root, name).let { Account.register(it, "http://127.0.0.1:${first[0]}", invite, name, KeyVault.Plain.create(it)) }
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
        // no connection: it stands in the conversation and says so
        val token = erika.server.token; erika.server.token = "falsch"; MitteilungEmpfaenger.act(context, erika, MitteilungEmpfaenger.REPLY, cid, "Unterwegs"); erika.server.token = token; later()
        val failed = manager.allNotifications.single { it.extras.getCharSequence("android.title").toString() == "Antwort nicht gesendet" }; assertTrue("versucht es wieder" in failed.extras.getCharSequence("android.text").toString())
        assertEquals("", erika.draft(cid)); Notifications.cancel(context, cid); assertTrue(manager.allNotifications.isEmpty())
        // something new meanwhile: that one stays
        comes("Fünf"); MitteilungEmpfaenger.act(context, erika, MitteilungEmpfaenger.REPLY, cid, "Ja"); comes("Sechs"); later(); assertEquals("Sechs", note()?.extras?.getCharSequence("android.text").toString()); Notifications.cancel(context, cid)
        // not possible at all: the words are kept
        comes("Vier"); erika.leave(cid); MitteilungEmpfaenger.act(context, erika, MitteilungEmpfaenger.REPLY, cid, "Zu spät"); assertEquals("Zu spät", erika.draft(cid)); Settings.setPreview(context, false)
    }
}
