package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.NewLink
import io.github.veritasx1.lichat.core.elsewhereText
import io.github.veritasx1.lichat.core.movedText
import io.github.veritasx1.lichat.core.olderText
import io.github.veritasx1.lichat.core.unhex
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.BufferedReader
import java.io.File
import java.nio.file.Files

/** Names with their server's address (core/Adressen.kt): conversations change over by themselves, nobody notices, and an older LiChat
 *  keeps everybody where they are – the twin of linux/tests/test_adressen.py. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class AdressenTest {
    private lateinit var server: Process
    private lateinit var said: BufferedReader
    private lateinit var url: String
    private val root: File = Files.createTempDirectory("lichat-adressen").toFile()
    private val repo = File(System.getProperty("lichat.server")).parentFile

    @Before
    fun start() {
        // A line on its input is run in the server – that is how it cheats here.
        val script = """
import sys, threading
sys.path.insert(0, "${File(repo, "server").absolutePath}")
from base64 import b64decode
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server
from lichat_server.app import create_app
class T(ThreadingMixIn, WSGIServer):
    daemon_threads = True
class Q(WSGIRequestHandler):
    def log_message(self, *a): pass
app = create_app("${File(root, "server").absolutePath}")
store = app.store
httpd = make_server("127.0.0.1", 0, app, server_class=T, handler_class=Q)
print(httpd.server_port, flush=True)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
for line in sys.stdin:
    print(eval(line), flush=True)
"""
        server = ProcessBuilder("python3", "-c", script).redirectError(ProcessBuilder.Redirect.to(File(root, "server.log"))).start()
        said = server.inputStream.bufferedReader()
        url = "http://127.0.0.1:${said.readLine()}"
    }

    @After
    fun stop() { server.destroy(); root.deleteRecursively() }

    private fun serverSide(python: String): String {
        server.outputStream.apply { write((python + "\n").toByteArray()); flush() }
        return said.readLine()
    }

    private fun person(name: String, folder: String = name): Account {
        val file = File(root, folder)
        return Account.register(file, url, serverSide("store.create_invite()"), name) { KeyVault.Plain.create(file) }
    }

    private fun reopen(a: Account) = Account(a.folder, KeyVault.Plain.load(a.folder)!!)

    private fun link(account: Account, name: String): Account {
        val new = NewLink(url)
        val waiting = Thread { new.agree(10, 50); new.confirmNumber() }.apply { start() }
        val request = account.requestLink(new.code, 10, 50)
        waiting.join()
        var done: Account? = null
        val finish = Thread { val folder = File(root, name); done = Account.linkFinish(folder, new, name, 10, 50) { KeyVault.Plain.create(folder) } }.apply { start() }
        account.confirmLink(request, 10, 50)
        finish.join()
        return done!!
    }

    private fun messages(a: Account, cid: String) = a.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }
    private fun keys(a: Account, cid: String, name: String) = a.device.deviceKeys(cid.unhex(), name).size
    private fun fails(job: () -> Unit): String = try { job(); null } catch (e: LiChatException) { e.message!! } ?: throw AssertionError("muss scheitern")
    private fun short(a: Account, cid: String) = a.device.withoutAddress(cid.unhex()).size
    private fun shorts(people: List<Account>, cid: String) = people.map { short(it, cid) }.toSet()
    private fun epoch(a: Account, cid: String) = a.device.turn(cid.unhex()).epoch

    /** The server gets its address, the apps are started again. */
    private fun named(people: List<Account>, address: String? = "example.org") {
        serverSide("setattr(app, 'behind_names', ${address?.let { "'$it'" } ?: "None"})")
        people.forEach { it.addresses.askAgain() }
    }

    /** → what anybody was told meanwhile (receipts aside) */
    private fun quiet(people: List<Account>, times: Int = 5): List<String> {
        val news = mutableListOf<String>()
        repeat(times) { people.forEach { p -> p.addresses.noPause(); news += p.fetch().filter { it.kind != io.github.veritasx1.lichat.core.News.Kind.Receipt }.map { "${p.username}: ${it.kind} ${it.text}" } } }
        return news
    }

    private fun everybody(people: List<Account>, cid: String, tag: String) = people.forEachIndexed { n, sender ->
        sender.send(cid, "$tag $n")
        for (reader in people) if (reader !== sender) {
            reader.fetch()
            assertEquals("$tag $n", sender.username, messages(reader, cid).last { it.optString("text") == "$tag $n" }.getString("from"))
        }
    }

    @Test
    fun aGroupChangesOverAndNobodyNotices() {
        val erika = person("erika"); val max = person("max"); val moritz = person("moritz")
        val cid = erika.start(listOf("max", "moritz"), "Kegeln")
        val laptop = link(erika, "laptop")
        val all = listOf(erika, max, moritz, laptop)
        quiet(all)
        everybody(all, cid, "vorher")
        quiet(all, 1)
        val rosters = all.map { a -> a.chat(cid).getJSONObject("roster").let { r -> r.keys().asSequence().sorted().map { it to a.strings(r.getJSONArray(it)).sorted() }.toList() } }
        val lines = all.map { messages(it, cid).size }
        assertEquals(setOf(4), shorts(all, cid))
        named(all)
        assertEquals(emptyList<String>(), quiet(all, 7))
        assertEquals(setOf(0), shorts(all, cid))
        assertEquals(rosters, all.map { a -> a.chat(cid).getJSONObject("roster").let { r -> r.keys().asSequence().sorted().map { it to a.strings(r.getJSONArray(it)).sorted() }.toList() } })
        assertEquals("keine Zeile darüber", lines, all.map { messages(it, cid).size })
        for (a in all) { assertEquals(2, keys(a, cid, "erika")); assertNull(a.lists.held(cid)) }
        everybody(all, cid, "nachher")
        assertEquals("meine eigene Gerätegruppe bleibt", 2, short(erika, erika.ownGroupId()!!))
        val before = all.map { epoch(it, cid) }
        quiet(all)
        assertEquals("danach ist Ruhe", before, all.map { epoch(it, cid) })
        val again = reopen(max)
        assertEquals("example.org", again.addresses.home)
        erika.send(cid, "noch da?")
        assertTrue("noch da?" in again.fetch().map { it.text })
        val hans = person("hans")
        erika.add(cid, listOf(" Hans@example.org"))
        val more = listOf(erika, again, moritz, laptop, hans)
        quiet(more, 6)
        assertEquals(setOf(0), shorts(more, cid))
        everybody(more, cid, "zu viert")
        again.remove(cid, listOf("moritz"))
        quiet(more, 2)
        assertEquals(setOf("hans", "erika", "max"), hans.members(cid).toSet())
    }

    @Test
    fun anOlderLiChatKeepsTheShortNames() {
        val erika = person("erika"); val max = person("max"); val moritz = person("moritz").also { it.addresses.older = true }
        val all = listOf(erika, max, moritz)
        val cid = erika.start(listOf("max", "moritz"), "Kegeln"); val both = erika.start(listOf("max"))
        quiet(all)
        named(listOf(erika, max))
        quiet(all)
        assertEquals(setOf(3), shorts(all, cid))
        assertEquals("ein anderes Gespräch wartet nicht darauf", setOf(0), shorts(listOf(erika, max), both))
        everybody(all, cid, "gemischt")
        assertEquals(olderText("moritz"), fails { erika.add(both, listOf("moritz")) })
        assertFalse(erika.chat(both).getJSONObject("roster").has("moritz"))
        everybody(listOf(erika, max), both, "zu zweit")
        moritz.addresses.older = false
        moritz.addresses.askAgain()          // updated: started anew
        assertEquals(emptyList<String>(), quiet(all, 7))
        assertEquals(setOf(0), shorts(all, cid))
        everybody(all, cid, "alle neu")
        erika.add(both, listOf("moritz"))
        quiet(all)
        everybody(all, both, "jetzt mit Moritz")
    }

    @Test
    fun updatedOneAfterTheOther() {
        val all = listOf("erika", "max", "moritz").map { person(it) }.onEach { it.addresses.older = true }
        val cid = all[0].start(listOf("max", "moritz"), "Kegeln")
        quiet(all, 2)
        named(all)
        for (a in all) { assertEquals(setOf(3), shorts(all, cid)); a.addresses.older = false; quiet(all, 2) }
        quiet(all, 6)
        assertEquals(setOf(0), shorts(all, cid))
        everybody(all, cid, "fertig")
    }

    /** 28.12.: now and then a new device was missing in a conversation for an hour. It was there before the server had told it the address. */
    @Test
    fun linkedWhileTheAddressIsOnItsWay() {
        val erika = person("erika"); val max = person("max")
        val cid = erika.start(listOf("max"))
        named(listOf(erika, max))
        quiet(listOf(erika, max))
        serverSide("setattr(app, 'routes', [(v, p, (lambda *a, h=h: __import__('time').sleep(0.3) or h(*a)) if p == '/v1/server' else h, s) for v, p, h, s in app.routes])")
        val laptop = link(erika, "laptop")
        assertEquals("sofort dabei", 2, keys(erika, cid, "erika"))
        assertEquals(listOf(true, false), listOf(laptop, max).map { erika.addresses.ownKnows(it.device.identityKey()) })
        // said to be too old a moment ago, and yet it is not kept waiting for it
        erika.addresses.wasTooOld(cid, listOf(laptop.deviceId))
        quiet(listOf(laptop, erika, max))
        everybody(listOf(erika, max, laptop), cid, "zu dritt")
    }

    @Test
    fun aDeviceOfMineThatIsOlder() {
        val erika = person("erika"); val max = person("max")
        val cid = erika.start(listOf("max"))
        named(listOf(erika, max))
        quiet(listOf(erika, max))
        assertEquals(0, short(erika, cid))
        // linked while the server says nothing of an address: its key packages carry no mark
        serverSide("setattr(app, 'behind_names', None)")
        val laptop = link(erika, "laptop").also { it.addresses.older = true }
        val all = listOf(erika, max, laptop)
        quiet(all, 2)
        assertEquals("kommt noch nicht hinein", 1, keys(erika, cid, "erika"))
        everybody(listOf(erika, max), cid, "derweil")
        laptop.addresses.older = false
        named(all)
        quiet(all, 8)            // updated: it comes in by itself
        assertEquals(setOf(0), shorts(all, cid))
        everybody(all, cid, "zu dritt")
    }

    @Test
    fun theServersWord() {
        val erika = person("erika"); val max = person("max")
        val cid = erika.start(listOf("max"))
        val all = listOf(erika, max)
        quiet(all)
        assertNull(erika.addresses.home)
        assertEquals("max", erika.addresses.full("max"))
        assertFalse("adresse" in erika.contactLink())
        named(all, "kein Name")
        quiet(all, 1)
        assertNull(erika.addresses.home)
        named(listOf(erika))
        erika.fetch()
        named(listOf(erika), "example.net")
        assertEquals(listOf(movedText("example.net", "erika@example.org")), erika.fetch().map { it.text })
        val again = reopen(erika)
        assertEquals("einmal gesagt", emptyList<String>(), again.fetch().map { it.text })
        assertEquals("example.org", again.addresses.home)
        everybody(listOf(again, max), cid, "weiter")
    }

    @Test
    fun typedNamesAndLinks() {
        val erika = person("erika"); val max = person("max")
        named(listOf(erika, max))
        quiet(listOf(erika, max), 2)
        assertEquals(listOf("erika@example.org", "max@example.net"), listOf("erika", "max@example.net").map { erika.addresses.full(it) })
        val cid = erika.start(listOf(" @Max@Example.org "))
        assertEquals(setOf("erika", "max"), erika.chat(cid).getJSONObject("roster").keys().asSequence().toSet())
        assertEquals(elsewhereText("max@example.net"), fails { erika.start(listOf("max@example.net")) })
        val link = max.contactLink()
        assertTrue(link, link.endsWith("&adresse=example.org"))
        assertEquals("max", erika.addContactLink(link))
        assertEquals("auf einem anderen Weg, derselbe Server", "max", erika.addContactLink(link.replace("127.0.0.1", "anderswo.example")))
        val far = link.replace("adresse=example.org", "adresse=example.net")
        assertTrue(erika.addresses.elsewhere(far)); assertFalse(erika.addresses.elsewhere(link))
        assertEquals(elsewhereText("max@example.net"), fails { erika.addContactLink(far) })
        assertTrue("&adresse=example.org" in erika.contactLink("max"))
        assertEquals("was ein älteres LiChat daraus liest", Account.parseContactUri(link.substringBefore("&adresse=")), Account.parseContactUri(link))
        assertNull(Account.contactAddress(link.substringBefore("&adresse=") + "&adresse=a%20b"))
        assertEquals("example.org", Account.contactAddress(link))
        assertEquals(1, JSONObject(erika.chats.toString()).length())
    }
}
