package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.Large
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.News
import io.github.veritasx1.lichat.core.OUTBOX
import io.github.veritasx1.lichat.core.PART
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.nio.file.Files

/** Large attachments (a7f06566) against the real server: in pieces, and after a break on from where it stopped. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class GrossTest {
    private val root: File = Files.createTempDirectory("lichat-gross").toFile()
    private var server: Process? = null
    private var port = 0
    private val invites = mutableListOf<String>()
    private val counted = File(root, "gezaehlt")

    @After fun stop() { server?.destroyForcibly(); root.deleteRecursively() }

    /** [more]: Python before the server starts. Each request goes into „gezaehlt“. */
    private fun start(more: String = "") {
        val repo = File(System.getProperty("lichat.server")).parentFile
        server = ProcessBuilder("python3", "-c", """
import sys
sys.path.insert(0, "${File(repo, "server").absolutePath}")
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server
from lichat_server import app as module, stuecke
$more
class T(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    allow_reuse_address = True
class Q(WSGIRequestHandler):
    def log_message(self, *a): pass
app = module.create_app("${File(root, "server").absolutePath}", **globals().get("extra", {}))
def counting(environ, start):
    with open("${counted.absolutePath}", "a") as out:
        out.write(environ["REQUEST_METHOD"] + " " + environ["PATH_INFO"] + " " + environ.get("QUERY_STRING", "") + " " + environ.get("HTTP_RANGE", "") + chr(10))
    return app(environ, start)
httpd = make_server("127.0.0.1", $port, counting, server_class=T, handler_class=Q)
print(httpd.server_port, *[app.store.create_invite() for _ in range(3)], flush=True)
httpd.serve_forever()
""").redirectErrorStream(true).start()
        val first = server!!.inputStream.bufferedReader().readLine().split(" ")
        port = first[0].toInt(); invites.clear(); invites += first.drop(1)
    }
    private fun crash() { server!!.destroyForcibly().waitFor(); Thread { Thread.sleep(700); start() }.start() }
    private fun person(name: String) = File(root, name).let { Account.register(it, "http://127.0.0.1:$port", invites.removeAt(0), name) { KeyVault.Plain.create(it) } }
    private fun two(): Triple<Account, Account, String> {
        val erika = person("erika"); val max = person("max"); val cid = erika.start(listOf("max")); max.fetch()
        return Triple(erika, max, cid)
    }
    private fun big(mb: Int, seed: Long = 9) = File(root, "gross-$mb.bin").apply { val r = java.util.Random(seed); outputStream().use { out -> repeat(mb) { out.write(ByteArray(1 shl 20).also(r::nextBytes)) } } }
    private fun asked(what: String) = counted.readLines().count { it.startsWith(what) }
    private fun last(who: Account, cid: String) = who.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }

    /** The server dies in the middle, going up and coming down: nobody has to tap anything, and nothing goes twice. */
    @Test
    fun onAfterABreak() {
        start(); val (erika, max, cid) = two(); erika.large.again = LongArray(8) { 1 }; max.large.again = erika.large.again
        val file = big(41); var broken = false; val shares = mutableListOf<Float>()
        erika.sendFile(cid, file, "Film.bin", "application/octet-stream", "datei", changed = {
            erika.uploads.values.firstOrNull()?.let { shares += it; if (it > 0.55f && !broken) { broken = true; crash() } } })
        assertTrue(broken); assertEquals("gesendet", last(erika, cid).optString("status")); assertFalse(last(erika, cid).has("hoch"))
        assertEquals(1, asked("POST /v1/anhaenge/teile")); assertTrue("Stücke", asked("PUT /v1/anhaenge/") in 6..8); assertEquals(1f, shares.last(), 0f)
        val info = max.fetch().single { it.attachment != null }.attachment!!; val out = File(max.folder, "offen/Film.bin")
        broken = false; counted.delete()
        assertTrue(max.openAttachmentTo(info, out) { max.openings.values.firstOrNull()?.let { if (it > 0.4f && !broken) { broken = true; crash() } } })
        assertTrue(broken); assertEquals(Large.digest(file), Large.digest(out))
        val ranges = counted.readLines().filter { "bytes=" in it }.map { it.substringAfter("bytes=").removeSuffix("-").toLong() }
        assertEquals(0L, ranges.first()); assertTrue("$ranges", ranges.size >= 2 && ranges.last() > 10_000_000)
        assertTrue(File(max.folder, "anhaenge").list()!!.none { it.endsWith(PART) || it.endsWith(".tmp") })
    }

    /** LiChat itself was closed in the middle: the next start goes on, up and down. „Abbrechen“ of a download keeps what is here. */
    @Test
    fun onAfterTheNextStart() {
        start(); val (erika, max, cid) = two(); erika.large.again = longArrayOf(); val file = big(33)
        val failed = runCatching { erika.sendFile(cid, file, "Film.bin", "application/octet-stream", "datei", changed = { if ((erika.uploads.values.firstOrNull() ?: 0f) > 0.6f && server!!.isAlive) server!!.destroyForcibly().waitFor() }) }
        assertTrue(failed.exceptionOrNull() is LiChatException); assertTrue(last(erika, cid).optString("hoch").isNotEmpty()); assertEquals("fehler", last(erika, cid).optString("status"))
        start(); counted.delete()
        val anew = Account(erika.folder, KeyVault.Plain.load(erika.folder)!!); assertTrue(anew.large.waits(last(anew, cid)))
        anew.resendFailed(); val end = System.currentTimeMillis() + 20_000
        while (last(anew, cid).optString("status") != "gesendet") { assertTrue(System.currentTimeMillis() < end); Thread.sleep(50) }
        assertEquals(0, asked("POST /v1/anhaenge/teile")); assertTrue(asked("PUT /v1/anhaenge/") in 1..3)
        val info = max.fetch().single { it.attachment != null }.attachment!!; val out = File(max.folder, "offen/Film.bin"); val id = info.getString("id")
        assertEquals(Account.Opened.Stopped, max.openInto(info, out) { if ((max.openings[id] ?: 0f) > 0.4f) max.large.stop(id) })
        val here = File(max.folder, "anhaenge/$id$PART").length(); assertTrue(here in 8_000_000..30_000_000); assertFalse(out.exists()); assertTrue(max.openings.isEmpty())
        counted.delete(); assertEquals(Account.Opened.Done, max.openInto(info, out)); assertEquals(1, asked("GET /v1/anhaenge/$id  bytes=$here-")); assertEquals(Large.digest(file), Large.digest(out))
    }

    /** What the server does not take is said before anything is sent; cancelled: the server's place is given back. */
    @Test
    fun limitsAndCancel() {
        start("extra = {'limits': stuecke.Limits(one=20 << 20)}"); val (erika, max, cid) = two()
        val message = runCatching { erika.sendFile(cid, big(21), "x.bin", "application/octet-stream", "datei") }.exceptionOrNull()?.message
        assertEquals("Der Anhang ist zu groß. Dein Server nimmt höchstens 20 MB.", message); assertTrue(erika.chat(cid).getJSONArray("messages").let { a -> (0 until a.length()).none { a.getJSONObject(it).has("anhang") } })
        erika.sendFile(cid, big(18), "y.bin", "application/octet-stream", "datei", changed = { erika.uploads.entries.firstOrNull()?.let { if (it.value > 0.5f) erika.cancelUpload(it.key) } })
        assertTrue(max.fetch().none { it.kind == News.Kind.Text }); assertTrue(File(erika.folder, "anhaenge").list()!!.none { it.startsWith(OUTBOX) })
        val end = System.currentTimeMillis() + 5_000; while (asked("DELETE /v1/anhaenge/") == 0) { assertTrue(System.currentTimeMillis() < end); Thread.sleep(20) }
    }

    /** A server from before: in one go, and what comes without Range is taken from the start. */
    @Test
    fun withAnOlderServer() {
        start("""
was = module.App.about
def about(self, *a):
    said = was(self, *a); said.pop("anhang"); return said
module.App.about = about"""); val (erika, max, cid) = two(); val file = big(12)
        assertEquals(104_857_600L - 36 to null, erika.large.limits())
        erika.sendFile(cid, file, "x.bin", "application/octet-stream", "datei"); assertEquals(0, asked("POST /v1/anhaenge/teile")); assertEquals(1, asked("PUT /v1/anhaenge"))
        val info = max.fetch().single { it.attachment != null }.attachment!!; val out = File(max.folder, "offen/x.bin"); assertTrue(max.openAttachmentTo(info, out)); assertEquals(Large.digest(file), Large.digest(out))
    }

    /** Who announces 1 KB cannot make this phone fetch more, neither into a file nor into memory. */
    @Test
    fun neverMoreThanAnnounced() {
        start(); val (erika, max, cid) = two(); erika.sendFile(cid, big(10), "x.bin", "application/octet-stream", "datei")
        val info = max.fetch().single { it.attachment != null }.attachment!!.put("groesse", 1000)
        assertEquals("Anhang beschädigt oder verändert", runCatching { max.openAttachmentTo(info, File(max.folder, "offen/x.bin")) }.exceptionOrNull()?.message)
        assertEquals("Anhang beschädigt oder verändert", runCatching { max.openAttachment(info) }.exceptionOrNull()?.message)
        assertEquals("Anhang beschädigt oder verändert", runCatching { max.server.raw("GET", "/v1/anhaenge/" + info.getString("id"), most = 1028) }.exceptionOrNull()?.message)
        assertTrue(File(max.folder, "anhaenge").list().orEmpty().none { info.getString("id") in it && File(max.folder, "anhaenge/$it").length() > 0 })
    }

    @Test
    fun halvesGoAfterAWeek() {
        val folder = File(root, "a").apply { mkdirs() }; val old = File(folder, "alt$PART").apply { writeText("x"); setLastModified(System.currentTimeMillis() - 8 * 86_400_000L) }; val young = File(folder, "neu$PART").apply { writeText("x") }
        Large.tidy(folder); assertFalse(old.exists()); assertTrue(young.exists())
        assertEquals(listOf("2 GB", "1,5 GB", "500 MB", "12 Byte"), listOf(2L shl 30, 3L shl 29, 500L shl 20, 12L).map(::sized))
    }
    private fun sized(n: Long) = io.github.veritasx1.lichat.core.roughSize(n)
}
