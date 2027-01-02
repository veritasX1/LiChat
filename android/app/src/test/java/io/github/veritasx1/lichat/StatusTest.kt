package io.github.veritasx1.lichat

import android.graphics.Bitmap
import android.graphics.Color
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.NewLink
import io.github.veritasx1.lichat.core.STATUS_OPEN_EACH
import io.github.veritasx1.lichat.core.StatusChoice
import io.github.veritasx1.lichat.core.b64
import io.github.veritasx1.lichat.core.readStatus
import io.github.veritasx1.lichat.core.sealStatus
import io.github.veritasx1.lichat.core.unb64
import org.json.JSONArray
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

/** Status for 24 hours (core/Status.kt, 7fb41993, docs/STATUS.md) – the twin of linux/tests/test_status.py. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class StatusTest {
    private lateinit var server: Process
    private lateinit var said: BufferedReader
    private val url = mutableMapOf<String, String>()
    private val root: File = Files.createTempDirectory("lichat-status").toFile()
    private val repo = File(System.getProperty("lichat.server")).parentFile
    private val a = "a.example"
    private val b = "b.example"
    private val day = 24 * 3600

    @Before
    fun start() {
        // Two servers in one process, both with a clock of their own; a line on its input is run there. „ubuntu“: the other app's own file.
        val script = """
import sys, threading, time, types, base64, hashlib, json
sys.path[:0] = ["${File(repo, "server").absolutePath}", "${File(repo, "linux").absolutePath}"]
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server
from lichat_server import app as module
class T(ThreadingMixIn, WSGIServer):
    daemon_threads = True
class Q(WSGIRequestHandler):
    def log_message(self, *a): pass
apps, ports, ahead, asked = {}, {}, [0], []
def ubuntu():
    import lichat
    lichat.lichat_core = sys.modules["lichat.lichat_core"] = types.ModuleType("lichat_core")
    from lichat import account, status
    return status
def there(sealed, key):
    sealed = base64.b64decode(sealed)
    got = ubuntu().read_status(sealed, {"groesse": len(sealed), "sha256": hashlib.sha256(sealed).hexdigest(), "schluessel": key})
    return json.dumps({**got, "daten": base64.b64encode(got["daten"]).decode()})
def back():
    sealed, key = ubuntu().seal_status({"text": "Grüße 🎂", "stil": "blau", "art": "clip", "laenge": 12, "dauer": 3.5}, b"\0\0\0\x0cftypisom")
    return " ".join(base64.b64encode(x).decode() for x in (sealed, key))
def on(address):
    def front(e, s):
        asked.append(e["REQUEST_METHOD"] + " " + e["PATH_INFO"])
        return apps[address](e, s)
    http = make_server("127.0.0.1", 0, front, server_class=T, handler_class=Q)
    ports[address] = http.server_port
    threading.Thread(target=http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
for address in ("$a", "$b"): on(address)
places = " ".join(f"{a}=http://127.0.0.1:{p}" for a, p in ports.items())
for address in ports:
    apps[address] = module.create_app("${root.absolutePath}/" + address, address=address, federation={"LICHAT_VERBUND": "alle", "LICHAT_VERBUND_TESTZIELE": places})
    apps[address].store.clock = lambda: time.time() + ahead[0]
print(ports["$a"], flush=True)
print(ports["$b"], flush=True)
for line in sys.stdin:
    print(eval(line), flush=True)
"""
        server = ProcessBuilder("python3", "-c", script).redirectError(ProcessBuilder.Redirect.to(File(root, "server.log"))).start()
        said = server.inputStream.bufferedReader()
        for (address in listOf(a, b)) url[address] = "http://127.0.0.1:${said.readLine()}"
    }

    @After
    fun stop() { server.destroy(); root.deleteRecursively() }

    private fun serverSide(python: String): String {
        server.outputStream.apply { write((python + "\n").toByteArray()); flush() }
        return said.readLine()
    }

    private fun later(seconds: Int) { serverSide("ahead.__setitem__(0, ahead[0] + $seconds)") }
    private fun stored() = serverSide("' '.join(r[0] for r in apps['$a'].store.db.execute('SELECT id FROM befristet'))").split(" ").filter { it.isNotEmpty() }
    /** What asked for a file since the last time. */
    private fun fetched() = serverSide("[' '.join(x.split('/')[-1] for x in asked if x.startswith('GET') and 'anhaenge' in x), asked.clear()][0]").split(" ").filter { it.isNotEmpty() }

    private fun person(name: String, address: String = a): Account {
        val file = File(root, "geraete/$name-$address")
        return Account.register(file, url.getValue(address), serverSide("apps['$address'].store.create_invite()"), name) { KeyVault.Plain.create(file) }.also { it.fetch() }
    }

    private fun link(account: Account, name: String): Account {
        val new = NewLink(account.server.url)
        val waiting = Thread { new.agree(10, 50); new.confirmNumber() }.apply { start() }
        val request = account.requestLink(new.code, 10, 50)
        waiting.join()
        var done: Account? = null
        val finish = Thread { val folder = File(root, name); done = Account.linkFinish(folder, new, name, 10, 50) { KeyVault.Plain.create(folder) } }.apply { start() }
        account.confirmLink(request, 10, 50)
        finish.join()
        return done!!
    }

    private fun round(vararg people: Account, times: Int = 3) = repeat(times) { people.forEach { it.fetch() } }
    private fun files(a: Account) = File(a.folder, "status").list().orEmpty().toList()
    private fun fails(job: () -> Unit): String = try { job(); null } catch (e: LiChatException) { e.message!! } ?: throw AssertionError("muss scheitern")
    private fun ids(a: Account, name: String) = a.status.of(name).map { it.id }
    private fun good(id: String = "a".repeat(32)) = JSONObject().put("t", "status").put("id", id).put("schluessel", b64(ByteArray(32))).put("sha256", "b".repeat(64))
        .put("groesse", 16 * 1024 + 28).put("at", System.currentTimeMillis() / 1000)

    private fun friends(vararg names: String, receipts: Boolean = false): List<Account> {
        val erika = person("erika")
        val others = names.map { person(it) }
        for (o in others) {
            val cid = erika.start(listOf(o.username))
            round(o, erika)
            o.send(cid, "Hallo"); erika.send(cid, "Hallo")
        }
        round(erika, *others.toTypedArray())
        return (listOf(erika) + others).onEach { if (receipts) it.readReceipts = true }
    }

    private fun photo(): ByteArray = java.io.ByteArrayOutputStream().also { Bitmap.createBitmap(300, 200, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.CYAN) }.compress(Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()

    @Test
    fun shared_and_seen() {
        val (erika, max, moritz) = friends("max", "moritz", receipts = true)
        val first = erika.status.publish("Guten Morgen", "blau")
        val second = erika.status.publish(data = photo(), kind = "bild")
        val third = erika.status.publish("drei")
        fetched()
        round(max, moritz)
        assertEquals(listOf("erika"), max.status.peopleWith())
        assertEquals("nothing is fetched by itself", emptyList<String>(), fetched())
        val inside = max.status.open("erika", first)
        assertEquals(Triple("Guten Morgen", "blau", null), Triple(inside.text, inside.style, inside.kind))
        max.status.loadNext("erika", first)
        assertEquals("the next one of the same person", listOf(first, second), fetched())
        assertEquals("image/jpeg", max.status.open("erika", second).mime)
        erika.fetch()
        assertEquals("loaded is not seen", emptyMap<String, Long>(), erika.status.mine()[0].viewers)
        max.status.seen("erika", first)
        erika.fetch()
        assertEquals(setOf("max"), erika.status.mine()[0].viewers.keys)
        assertEquals(listOf(true, false, false), max.status.of("erika").map { it.seen })
        max.status.answer("erika", third, "Ich komme")
        erika.fetch()
        val message = erika.visibleChats().map { erika.chat(it).getJSONArray("messages") }.map { it.getJSONObject(it.length() - 1) }.first { it.optString("text") == "Ich komme" }
        assertEquals("Status", message.getJSONObject("antwort").getString("gruppe"))
        assertTrue("nothing in a conversation", moritz.visibleChats().all { c -> moritz.chat(c).getJSONArray("messages").let { l -> (0 until l.length()).all { l.getJSONObject(it).optString("text") == "Hallo" || l.getJSONObject(it).optBoolean("system") } } })
    }

    /** 691d598c: blocked between laying the answer down and sending it – it does not wait for ever. */
    @Test
    fun an_answer_and_a_block_in_between() {
        val (erika, max) = friends("max")
        val id = erika.status.publish("Guten Morgen"); round(max); max.status.open("erika", id)
        var cid = ""; val laid = max.status.answer("erika", id, "Oh", defer = true) { cid = it }
        assertEquals("wartet", laid.getString("status"))
        max.block("erika"); assertNull(max.status.chatOf("erika"))
        runCatching { max.sendQueued(cid, laid) }
        assertFalse("wartet" == max.findMessage(cid, laid.getString("mid"))!!.optString("status"))
    }

    @Test
    fun choice_and_limits() {
        val (erika, max, moritz) = friends("max", "moritz")
        erika.status.setChoice(StatusChoice("ausser", setOf("max")))
        erika.status.publish("nicht für Max")
        round(max, moritz)
        assertEquals(emptyList<String>() to listOf("erika"), max.status.peopleWith() to moritz.status.peopleWith())
        assertTrue("niemand" in fails { erika.status.publish("x", choice = StatusChoice("nur", setOf("niemand.da"))) })
        fails { erika.status.publish("a".repeat(701)) }
        fails { erika.status.publish("  ") }
        fails { erika.status.publish(data = ByteArray(9), kind = "clip", seconds = 31.0) }
        fails { erika.status.publish(data = ByteArray(9), kind = "datei") }
        assertEquals(1, stored().size)
        assertEquals(listOf(16, 16, 256).map { it * 1024 + 28 }, listOf(1, 700, 70_000).map { sealStatus(JSONObject().put("laenge", it), ByteArray(it)).first.size })
    }

    @Test
    fun both_apps_read_the_same_file() {
        val (sealed, key) = sealStatus(JSONObject().put("text", "Grüße 🎂").put("stil", "rot").put("art", "bild").put("laenge", 5), byteArrayOf(-1, -40, -1, 7, 0))
        val there = JSONObject(serverSide("there('${b64(sealed)}', '${b64(key)}')"))
        assertEquals(listOf("Grüße 🎂", "rot", "bild", "image/jpeg", b64(byteArrayOf(-1, -40, -1, 7, 0))), listOf("text", "stil", "art", "mime", "daten").map { there.getString(it) })
        val (theirs, theirKey) = serverSide("back()").split(" ")
        val bytes = unb64(theirs)
        val here = readStatus(bytes, JSONObject().put("groesse", bytes.size).put("schluessel", theirKey).put("sha256", java.security.MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }))
        assertEquals(listOf("Grüße 🎂", "blau", "clip", 3.5, 12), listOf(here.text, here.style, here.kind, here.seconds, here.data.size))
    }

    @Test
    fun over_after_a_day() {
        val (erika, max) = friends("max", receipts = true)
        val id = erika.status.publish("vergeht")
        max.fetch()
        max.status.open("erika", id)
        assertEquals(1 to 1, files(erika).size to files(max).size)
        later(day - 60)
        round(erika, max)
        assertEquals(1 to 1, erika.status.mine().size to max.status.of("erika").size)
        later(61)
        round(erika, max, times = 1)
        assertEquals(emptyList<String>() to emptyList<String>(), files(erika) to files(max))
        assertFalse(id in erika.profiles.toString() || id in max.profiles.toString())
        assertTrue("nicht mehr da" in fails { max.status.open("erika", id) })
    }

    @Test
    fun a_clock_turned_back_keeps_nothing_longer() {
        val (erika, max) = friends("max")
        val id = erika.status.publish("vergeht")
        max.fetch()
        max.status.open("erika", id)
        max.status.wall = { System.currentTimeMillis() / 1000.0 - 5 * day }
        assertEquals(1, max.status.of("erika").size)
        max.status.uptime = { 1e6 + day }         // the app just stays open, without a connection
        assertEquals(0, max.status.of("erika").size)
        // started again a day later, still without one: gone before anything is shown
        val file = max.folder
        max.status.tidy()
        assertEquals(emptyList<String>() to false, files(max) to Account(file, KeyVault.Plain.load(file)!!).profiles.toString().contains(id))
    }

    /** Michelle 27.12.: started without a connection, the clock 30 days ahead – what is to be deleted still is, mine come back. */
    @Test
    fun a_clock_ahead_at_the_start_forgets_nothing() {
        val (erika, max) = friends("max")
        val id = erika.status.publish("weg damit")
        val stays = erika.status.publish("bleibt")
        max.fetch()
        val token = erika.server.token
        erika.server.token = "falsch"
        erika.status.delete(listOf(id))
        erika.server.token = token
        assertEquals(1 to 2, erika.status.deleting to stored().size)
        erika.profiles.put("status_uhr", JSONObject().put("zuletzt", 0).put("versatz", 30 * day))
        erika.save()
        val again = Account(erika.folder, KeyVault.Plain.load(erika.folder)!!)
        assertEquals(0 to emptyList<String>(), again.status.mine().size to files(again))
        round(again, max)
        assertEquals(Triple(listOf(stays), listOf(stays), listOf(stays)), Triple(stored(), again.status.mine().map { it.id }, ids(max, "erika")))
    }

    @Test
    fun a_lie_about_the_time() {
        val (erika, max) = friends("max")
        val cid = erika.chatWith("max")
        erika.groupMessage(cid, good().put("at", System.currentTimeMillis() / 1000 + 9 * day), null)
        erika.groupMessage(cid, good("c".repeat(32)).put("at", System.currentTimeMillis() / 1000 - day - 5), null)
        max.fetch()
        assertEquals(listOf("a".repeat(32)), ids(max, "erika"))
        assertTrue(max.status.of("erika")[0].until <= System.currentTimeMillis() / 1000 + day + 5)
    }

    @Test
    fun deleted() {
        val (erika, max) = friends("max")
        val id = erika.status.publish("weg damit")
        val stays = erika.status.publish("bleibt")
        max.fetch()
        max.status.open("erika", id)
        val key = erika.profiles.getJSONArray("status_meine").getJSONObject(0).let { m -> JSONObject().put("t", "status").apply { for (k in listOf("id", "schluessel", "sha256", "groesse", "at")) put(k, m.get(k)) } }
        erika.status.delete(listOf(id))
        assertEquals(listOf(stays) to 0, stored() to erika.status.deleting)
        erika.groupMessage(erika.chatWith("max"), key, null)            // late, or sent twice
        max.fetch()
        assertEquals(listOf(stays) to emptyList<String>(), ids(max, "erika") to files(max))
        assertFalse(id in erika.profiles.toString())
    }

    @Test
    fun nobody_touches_somebody_elses() {
        val (erika, max, moritz) = friends("max", "moritz", receipts = true)
        val cid = moritz.start(listOf("max"))
        round(max, moritz)
        max.send(cid, "Hallo")
        val id = erika.status.publish("meins", choice = StatusChoice("nur", setOf("max")))
        round(max, moritz, erika)
        moritz.server.call("DELETE", "/v1/anhaenge/$id")
        moritz.groupMessage(cid, JSONObject().put("t", "status_weg").put("ids", JSONArray(listOf(id))), null)
        moritz.groupMessage(moritz.chatWith("erika"), JSONObject().put("t", "status_gesehen").put("id", id), null)
        round(max, erika)
        assertEquals(Triple(listOf(id), listOf(id), emptyMap<String, Long>()), Triple(stored(), ids(max, "erika"), erika.status.mine()[0].viewers))
    }

    @Test
    fun odd_packets_and_too_many() {
        val (erika, max) = friends("max")
        val cid = erika.chatWith("max")
        for ((k, v) in listOf("id" to "../../x", "id" to 7, "schluessel" to "kurz", "schluessel" to JSONObject.NULL, "sha256" to "../x", "groesse" to 5, "groesse" to true, "at" to "gestern", "at" to -1, "at" to 1.5))
            erika.groupMessage(cid, good().put(k, v), null)
        for (odd in listOf(JSONObject().put("t", "status_weg"), JSONObject().put("t", "status_weg").put("ids", JSONArray(listOf(7, JSONObject()))), JSONObject().put("t", "status_gesehen").put("id", JSONArray()),
            good().put("t", "status_eigen").put("an", JSONArray(listOf("max"))))) erika.groupMessage(cid, odd, null)
        val news = max.fetch()
        assertEquals(Triple(0, 0, 0), Triple(max.status.of("erika").size, max.status.mine().size, news.count { it.kind == io.github.veritasx1.lichat.core.News.Kind.Problem || it.kind == io.github.veritasx1.lichat.core.News.Kind.System }))
        for (n in 0 until STATUS_OPEN_EACH + 3) erika.groupMessage(cid, good("%032x".format(n)).put("ort", "boese.example"), null)
        max.fetch()
        assertEquals(STATUS_OPEN_EACH, max.status.of("erika").size)
        assertFalse("boese" in max.profiles.toString())
        for ((header, media) in listOf(JSONObject().put("art", "bild").put("laenge", 3) to "PNG", JSONObject().put("art", "exe") to "", JSONObject().put("laenge", -1) to "", JSONObject().put("laenge", 1_000_000_000) to "")) {
            val (sealed, key) = sealStatus(header, media.toByteArray())
            val sha = java.security.MessageDigest.getInstance("SHA-256").digest(sealed).joinToString("") { "%02x".format(it) }
            assertTrue("beschädigt" in fails { readStatus(sealed, JSONObject().put("groesse", sealed.size).put("schluessel", b64(key)).put("sha256", sha)) })
        }
    }

    @Test
    fun blocked_groups_and_strangers() {
        val (erika, max, moritz) = friends("max", "moritz")
        val lena = person("lena")
        val first = lena.start(listOf("erika"))               // erika never wrote there
        val group = max.start(listOf("erika", "moritz"), "Verein")
        round(erika, lena, max, moritz)
        lena.groupMessage(first, good(), null)
        max.groupMessage(group, good(), null)
        erika.fetch()
        assertEquals(emptyList<String>() to listOf("max", "moritz"), erika.status.peopleWith() to erika.status.people())
        val mine = erika.status.publish("von Erika")
        max.status.publish("von Max")
        round(erika, max, moritz)
        assertEquals(listOf("max"), erika.status.peopleWith())
        erika.block("max")
        round(max, moritz, erika)
        assertEquals(Triple(emptyList<String>(), emptyList<String>(), listOf(mine)), Triple(erika.status.peopleWith(), ids(max, "erika"), ids(moritz, "erika")))
        assertEquals(listOf("moritz"), erika.status.mine()[0].audience)
        erika.status.publish("nochmal"); max.status.publish("nochmal")
        round(erika, max)
        assertEquals(0 to 0, erika.status.of("max").size to max.status.of("erika").size)
        assertTrue("not told", max.status.mine().all { it.notReached.isEmpty() })
    }

    @Test
    fun receipts_need_both_and_muting() {
        val (erika, max) = friends("max")
        for ((theirs, mine) in listOf(true to false, false to true)) {
            erika.readReceipts = mine; max.readReceipts = theirs
            val id = erika.status.publish("gesehen?")
            max.fetch()
            max.status.seen("erika", id)
            erika.fetch()
            assertEquals(emptyMap<String, Long>(), erika.status.mine().last().viewers)
        }
        max.status.mute("erika")
        fetched()
        max.status.loadNext("erika", ids(max, "erika")[0])
        assertEquals(emptyList<String>() to emptyList<String>(), max.status.peopleWith() to fetched())
    }

    @Test
    fun off_asks_for_nothing() {
        val (erika, max) = friends("max")
        val first = erika.status.publish("vorher")
        max.status.publish("von Max")
        max.fetch()
        max.status.open("erika", first)
        max.status.setWanted(false)
        assertEquals(Triple(emptyList<String>(), 0, listOf(first)), Triple(files(max), max.status.mine().size, stored()))
        fetched()
        erika.status.publish("nachher")
        round(max)
        assertEquals(emptyList<String>(), fetched())
        fails { max.status.publish("geht nicht") }
        max.status.setWanted(true)
        assertEquals(emptyList<String>(), max.status.peopleWith())
    }

    @Test
    fun an_older_server() {
        val (erika) = friends("max")
        serverSide("setattr(apps['$a'], 'routes', [r for r in apps['$a'].routes if r[1] != '/v1/server'])")
        erika.addresses.askAgain()
        erika.fetch()
        assertFalse(erika.status.shown)
        assertTrue("Server" in fails { erika.status.publish("geht nicht") })
        assertEquals(0, stored().size)
    }

    @Test
    fun my_devices() {
        val (erika, max) = friends("max", receipts = true)
        val early = erika.status.publish("vorher")
        val laptop = link(erika, "laptop")
        round(laptop, erika, max)
        assertEquals("what still runs comes along", listOf(early), laptop.status.mine().map { it.id })
        val id = erika.status.publish("von beiden")
        round(laptop, max)
        assertEquals(listOf(early to listOf("max"), id to listOf("max")), laptop.status.mine().map { it.id to it.audience })
        assertEquals("von beiden", laptop.status.open("erika", id).text)
        max.status.seen("erika", id)
        round(laptop, erika)
        assertEquals(setOf("max") to setOf("max"), laptop.status.mine()[1].viewers.keys to erika.status.mine()[1].viewers.keys)
        val theirs = max.status.publish("von Max")
        round(laptop, erika)
        erika.status.seen("max", theirs)
        erika.status.mute("max")
        erika.status.setChoice(StatusChoice("nur", setOf("max")))
        laptop.fetch()
        assertEquals(Triple(true, listOf("max"), StatusChoice("nur", setOf("max"))), Triple(laptop.status.of("max")[0].seen, laptop.status.muted, laptop.status.choice))
        laptop.status.delete(listOf(id))
        round(erika, max)
        assertEquals(listOf(early) to listOf(early), erika.status.mine().map { it.id } to ids(max, "erika"))
        erika.status.setWanted(false)
        laptop.fetch()
        assertFalse(laptop.status.wanted || laptop.profiles.has("status_fremde"))
    }

    /** As it was after a link that broke off (28.12.): nobody has a group. It comes by itself, and with it what a device missed. */
    @Test
    fun a_group_that_was_missing() {
        val (erika, max) = friends("max"); person("moritz")
        val laptop = link(erika, "laptop"); val tablet = link(erika, "tablet"); round(erika, laptop, tablet, max, times = 5)
        fun without(vararg all: Account) = all.forEach { a -> synchronized(a.lock) {
            a.ownGroups().forEach { a.chats.remove(it) }; listOf("stand_gefragt", "stand_schuldig", "gekoppelt").forEach { a.profiles.remove(it) }; a.ownGroupTried = 0; a.save() } }
        val picture = b64(photo())
        for (missing in listOf(listOf(erika, laptop, tablet), listOf(laptop))) {
            without(*missing.toTypedArray())
            synchronized(laptop.lock) { laptop.profiles.put("me", JSONObject.NULL); listOf("name", "status_meine", "lesebestaetigungen", "blockiert", "status_auswahl").forEach { laptop.profiles.remove(it) }; laptop.profiles.put("kontakte", JSONObject().put("moritz", JSONObject().put("verifiziert", true).put("seit", 1))); laptop.save() }
            synchronized(erika.lock) { erika.profiles.put("me", picture).put("name", JSONObject().put("vorname", "Erika").put("nachname", "Mustermann")).put("lesebestaetigungen", false).put("blockiert", JSONObject().put("moritz", 1)); erika.save() }
            val id = erika.status.publish("Guten Morgen", choice = StatusChoice("nur", setOf("max"))); erika.status.setChoice(StatusChoice("nur", setOf("max")))
            assertNull(laptop.ownGroupId()); round(laptop, erika, tablet, times = 6)
            assertEquals(picture, laptop.profiles.optString("me")); assertEquals("Mustermann", laptop.profiles.getJSONObject("name").getString("nachname"))
            assertFalse(laptop.profiles.getBoolean("lesebestaetigungen")); assertTrue(laptop.blocked.has("moritz")); assertFalse("3f182326", laptop.profiles.getJSONObject("kontakte").getJSONObject("moritz").getBoolean("verifiziert"))
            assertTrue(id in laptop.status.mine().map { it.id }); assertEquals(StatusChoice("nur", setOf("max")), laptop.status.choice)
            for ((n, a) in listOf(erika, laptop, tablet, laptop).withIndex()) { a.readReceipts = n % 2 == 0; round(erika, laptop, tablet, times = 1); assertEquals(listOf(n % 2 == 0), listOf(erika, laptop, tablet).map { it.readReceipts }.distinct()) }
        }
        // Two begin at the same time: both are read, nothing of it is shown.
        without(erika, laptop, tablet); val shown = laptop.visibleChats().toSet(); erika.ownGroup(); laptop.ownGroup(); round(erika, laptop, tablet, times = 5)
        assertEquals(listOf(2, 2, 2), listOf(erika, laptop, tablet).map { it.ownGroups().size }); assertEquals(shown, laptop.visibleChats().toSet())
        tablet.readReceipts = true; tablet.readReceipts = false; round(erika, laptop, times = 1); assertEquals(listOf(false, false), listOf(erika, laptop).map { it.readReceipts })
        assertEquals("nothing here is replaced", picture, laptop.profiles.optString("me"))
    }

    /** Voice calls (1ce3a760): the rules in shared/anrufe/faelle.json, the same for Ubuntu. */
    @Test
    fun call_cases() {
        val (me, max) = friends("max"); val cid = me.visibleChats().single(); var now = 1000.0
        val file = JSONObject(File(repo, "shared/anrufe/faelle.json").readText()); val sdp = file.getString("sdp"); val cases = file.getJSONArray("faelle"); assertTrue(cases.length() >= 25)
        val way = listOf(io.github.veritasx1.lichat.core.CallWay("0", 0, "candidate:1 1 udp 2 192.0.2.1 5000 typ host"))
        val history = me.chat(cid).getJSONArray("messages").toString()
        for (i in 0 until cases.length()) {
            val case = cases.getJSONObject(i); val name = case.getString("name"); val steps = case.getJSONArray("schritte"); val sent = mutableListOf<String>(); var who = ""
            val phone = io.github.veritasx1.lichat.core.Phone(me); phone.clock = { now }; phone.newId = { case.getString("eigen") }; phone.knows = { !case.optBoolean("unbekannt") }
            phone.send = { _, what -> sent += what.getString("was"); if (what.getString("was") == "an") who = what.getString("wer"); true }
            me.chat(cid).put("messages", JSONArray(history)).put("stumm", case.optBoolean("stumm")).remove("ungefragt")
            for (k in 0 until steps.length()) {
                val step = steps.getJSONObject(k); val where = "$name, Schritt $k"; sent.clear(); now += step.optDouble("nach", 0.0); val id = phone.now()?.id ?: ""
                val packet = step.optJSONObject("paket")
                if (packet != null) {
                    if (packet.opt("sdp") == "SDP") packet.put("sdp", sdp)
                    if (who.isNotEmpty() && packet.opt("wer") == "1".repeat(16)) packet.put("wer", who)
                    val from = step.getString("von").let { if (it == "ich") me.username else it }
                    val news = if (case.optBoolean("blockiert")) emptyList() else synchronized(me.lock) { phone.heard(cid, from, packet, step.optDouble("alter", 0.0)) }; phone.answer()
                    assertEquals(where, listOfNotNull(step.opt("neu") as? String), news.map { it.text.ifEmpty { "einstellung" } })
                    if (step.has("melden")) assertEquals(where, step.getBoolean("melden"), !news[0].silent)
                } else assertEquals(where, step.optBoolean("klappt", true), when (step.getString("tun")) {
                    "anrufen" -> phone.call(cid, sdp).isNotEmpty(); "video" -> phone.call(cid, sdp, picture = true).isNotEmpty(); "kamera" -> phone.camera(id, true); "annehmen" -> phone.accept(id, sdp); "ablehnen" -> phone.decline(id); "auflegen" -> phone.end(id)
                    "gescheitert" -> phone.end(id, failed = true); "wege" -> phone.ways(id, way); "verbunden" -> { phone.connected(id); true }; "fremdes gerät" -> { me.chat(cid).put("ungefragt", JSONArray()); true }; else -> true })
                assertEquals(where, step.opt("stand") as? String, phone.now()?.state)
                step.optJSONArray("geht")?.let { want -> assertEquals(where, (0 until want.length()).map(want::getString), sent) }
                if (step.has("zeile")) assertEquals(where, step.getString("zeile"), me.liveMessages(cid).lastOrNull { it.has("anruf") }?.optString("text").orEmpty())
            }
        }
    }

    @Test
    fun call_line_for_pictures() {
        JSONObject(File(repo, "shared/anrufe/faelle.json").readText()).getJSONObject("beschreibungen").let { b -> for (good in listOf(true, false)) b.getJSONArray(if (good) "gut" else "schlecht").let { all -> for (i in 0 until all.length()) assertEquals("$good $i", good, io.github.veritasx1.lichat.core.goodSdp(all.opt(i))) } }
        val one = JSONObject(File(repo, "shared/anrufe/faelle.json").readText()).getJSONObject("spur"); val whole = one.getString("ganz"); val sdp = one.getString("sdp"); val line = one.getString("spur")
        assertEquals(sdp to line, io.github.veritasx1.lichat.core.apart(whole)); assertEquals(sdp to null, io.github.veritasx1.lichat.core.apart(sdp)); assertEquals(whole, io.github.veritasx1.lichat.core.together(sdp, line))
        one.getJSONArray("passt_nicht").let { bad -> for (i in 0 until bad.length()) assertEquals("$i", sdp, io.github.veritasx1.lichat.core.together(sdp, bad.opt(i))) }
        assertEquals(one.getString("nein"), io.github.veritasx1.lichat.core.completed(sdp, line)); assertEquals(whole, io.github.veritasx1.lichat.core.completed(whole, line)); assertEquals(sdp, io.github.veritasx1.lichat.core.completed(sdp, null))
        val (erika, max) = friends("max"); val cid = erika.visibleChats().single(); for (p in listOf(erika, max)) p.phone.knows = { true }
        val id = erika.phone.call(cid, whole, picture = false); max.fetch(); assertEquals(whole, max.phone.offer(id)); assertTrue(max.phone.accept(id, sdp))
        assertEquals(one.getString("nein"), erika.fetch().single { it.text == "an" }.attachment!!.getString("sdp"))
    }

    /** Two apps and a server: it rings, is taken, addresses go only then, and both have one line. */
    @Test
    fun call_between_two() {
        val (erika, max) = friends("max"); val cid = erika.visibleChats().single(); fun calls(news: List<io.github.veritasx1.lichat.core.News>) = news.filter { it.kind == io.github.veritasx1.lichat.core.News.Kind.Call }
        val sdp = JSONObject(File(repo, "shared/anrufe/faelle.json").readText()).getString("sdp"); val way = listOf(io.github.veritasx1.lichat.core.CallWay("0", 0, "candidate:1 1 udp 2 192.0.2.1 5000 typ host"))
        for (one in listOf(erika, max)) one.phone.knows = { true }
        erika.send(cid, "Hallo"); max.fetch(); max.markRead(cid); erika.fetch()
        val over = JSONObject(File(repo, "shared/anrufe/faelle.json").readText()).getJSONObject("ueber"); val relay = io.github.veritasx1.lichat.core.goodRelay(over.getJSONObject("gut"))!!
        over.getJSONArray("schlecht").let { bad -> for (i in 0 until bad.length()) assertNull(bad.opt(i)?.toString(), io.github.veritasx1.lichat.core.goodRelay(bad.opt(i))) }; assertNull(erika.phone.relay())
        val id = erika.phone.call(cid, sdp + "c=IN IP4 192.0.2.7\r\na=candidate:1 1 udp 2 192.0.2.7 5000 typ host\r\n", relay = relay)
        assertEquals(listOf("klingelt"), calls(max.fetch()).map { it.text }); assertFalse("192.168" in max.phone.offer(id)!!); assertEquals(relay, max.phone.offerRelay(id)); assertEquals(1, max.unread(cid)); assertNull(max.findMessage(cid, id))
        assertTrue(max.phone.accept(id, sdp)); assertEquals(0, max.unread(cid)); assertEquals(listOf("an"), calls(erika.fetch()).map { it.text })
        assertTrue(erika.phone.ways(id, way)); assertEquals(way, io.github.veritasx1.lichat.core.goodWays(calls(max.fetch()).single().attachment!!.getJSONArray("wege")))
        erika.phone.connected(id); assertTrue(max.phone.end(id)); assertEquals(listOf("ende"), calls(erika.fetch()).map { it.text }); assertNull(erika.phone.now())
        for (one in listOf(erika, max)) assertEquals(1, one.liveMessages(cid).count { it.has("anruf") && it.optString("text").startsWith("Sprachanruf") })
        max.block("erika"); erika.phone.call(cid, sdp); max.fetch(); assertTrue(calls(erika.fetch()).isEmpty()); assertEquals("ruft", erika.phone.now()?.state)
    }

    /** „… sendet mit Tönen“ (d013c546): the rules in shared/kopplung/faelle.json, the same for Ubuntu. */
    @Test
    fun coupling_hint_cases() {
        val (me, _) = friends("max"); val cid = me.visibleChats().single(); var now = 1000.0
        val cases = JSONObject(File(repo, "shared/kopplung/faelle.json").readText()).getJSONArray("faelle"); assertTrue(cases.length() >= 11)
        for (i in 0 until cases.length()) {
            val case = cases.getJSONObject(i); val name = case.getString("name"); val steps = case.getJSONArray("schritte"); val own = case.optString("eigen")
            val hints = io.github.veritasx1.lichat.core.Hints(me); hints.clock = { now }; if (own.isNotEmpty()) hints.mine[cid] = io.github.veritasx1.lichat.core.Hints.Mine(own, "ton")
            for (k in 0 until steps.length()) {
                val step = steps.getJSONObject(k); val where = "$name, Schritt $k"; now += step.optDouble("nach", 0.0)
                step.optJSONObject("paket")?.let { packet ->
                    val from = step.getString("von").let { if (it == "ich") me.username else it }
                    val news = synchronized(me.lock) { hints.heard(cid, from, packet, step.optDouble("alter", 0.0)) }
                    assertEquals(where, listOfNotNull(step.opt("neu") as? String), news.map { it.text })
                    if (step.has("melden")) assertEquals(where, step.getBoolean("melden"), !news[0].silent)
                }
                if (step.has("bereit")) assertEquals(where, step.getBoolean("geht"), hints.ready(cid, step.getString("bereit")))
                if (step.optBoolean("beginnt")) hints.begun(cid)
                if (step.has("wartet")) assertEquals(where, step.opt("wartet") as? String, hints.waits(cid))
                val shown = hints.now(cid); val want = step.optJSONObject("jetzt")
                assertEquals(where, want?.let { Triple(it.getString("id"), it.getString("way"), it.getDouble("rest")) }, shown?.let { Triple(it.id, it.way, it.rest) })
                if (step.has("gehoert")) assertEquals(where, step.opt("gehoert") as? String, hints.heard(cid, own))
            }
        }
    }

    @Test
    fun coupling_hint_both_ways() {
        val (erika, max) = friends("max"); val cid = erika.visibleChats().single(); val before = max.chat(cid).getJSONArray("messages").toString()
        fun hints(news: List<io.github.veritasx1.lichat.core.News>) = news.filter { it.kind == io.github.veritasx1.lichat.core.News.Kind.Hint }.map { it.text }
        val id = erika.hints.begin(cid, "ton", 20.0)!!; assertEquals(listOf("beginn"), hints(max.fetch())); assertEquals("erika" to id, max.hints.now(cid)!!.let { it.from to it.id })
        assertTrue(max.hints.ready(cid, id)); assertNull(max.hints.now(cid)); assertEquals(listOf("bereit"), hints(erika.fetch())); assertEquals("max", erika.hints.heard(cid, id))
        assertTrue(erika.hints.renew(cid, id, 20.0)); assertTrue(max.fetch().isEmpty()); assertTrue(erika.hints.end(cid, id)); assertFalse(erika.hints.end(cid, id)); max.fetch()
        erika.hints.begin(cid, "ton", 20.0); later(21); assertEquals(emptyList<String>(), hints(max.fetch())); assertNull(max.hints.now(cid))
        val next = erika.hints.begin(cid, "licht", 20.0)!!; erika.hints.end(cid, next); assertEquals(listOf("beginn", "ende"), hints(max.fetch())); assertNull(max.hints.now(cid))
        assertEquals(before, max.chat(cid).getJSONArray("messages").toString())

        val laptop = link(max, "laptop"); round(max, laptop, erika, times = 4); val both = erika.hints.begin(cid, "morseton", 60.0)!!; round(max, laptop, times = 1)
        assertEquals(both to both, max.hints.now(cid)?.id to laptop.hints.now(cid)?.id); laptop.hints.ready(cid, both); max.fetch(); erika.fetch()
        assertNull(max.hints.now(cid)); assertEquals("max", erika.hints.heard(cid, both))
        max.hints.wanted = false; laptop.fetch(); assertFalse(laptop.hints.wanted); erika.hints.begin(cid, "ton", 20.0); assertEquals(emptyList<String>(), hints(max.fetch())); assertNull(max.hints.begin(cid, "ton", 9.0))
        max.hints.wanted = true; max.block("erika"); erika.hints.begin(cid, "ton", 20.0); assertEquals(emptyList<String>(), hints(max.fetch())); assertNull(max.hints.now(cid))
        server.destroy(); server.waitFor(); assertNull(erika.hints.begin(cid, "ton", 9.0)); assertFalse(erika.hints.mine.containsKey(cid))
    }

    /** Michelle 28.12.: both waited, both said „bereit“, both sounded at once. */
    @Test
    fun coupling_hint_both_at_once() {
        val (erika, max) = friends("max"); val cid = erika.visibleChats().single()
        val ids = listOf(erika, max).associateWith { it.hints.begin(cid, "ton", 20.0)!! }; erika.fetch(); max.fetch()
        val (first, second) = ids.keys.sortedBy { ids[it] }
        assertNull(first.hints.waits(cid)); assertEquals(first.username, second.hints.waits(cid))
        assertFalse(first.hints.ready(cid, ids[second]!!)); assertTrue(second.hints.ready(cid, ids[first]!!))
        first.fetch(); assertEquals(second.username, first.hints.heard(cid, ids[first]!!)); first.hints.begun(cid); assertEquals(first.username, second.hints.waits(cid))
        first.hints.end(cid, ids[first]!!); second.fetch(); assertNull(second.hints.waits(cid)); assertTrue(second.hints.renew(cid, ids[second]!!, 20.0))
        first.fetch(); assertTrue(first.hints.ready(cid, ids[second]!!)); second.fetch(); assertEquals(first.username, second.hints.heard(cid, ids[second]!!))
        second.hints.end(cid, ids[second]!!); first.fetch()
        // whoever begins with a hint on the screen comes after it, whatever the dice say
        repeat(8) { val a = erika.hints.begin(cid, "ton", 20.0)!!; max.fetch(); val b = max.hints.begin(cid, "ton", 20.0)!!; assertTrue(b > a); assertEquals("erika", max.hints.waits(cid)); erika.hints.end(cid, a); max.hints.end(cid, b); max.fetch(); erika.fetch() }
        // … also into one that was answered already
        val a = erika.hints.begin(cid, "ton", 20.0)!!; max.fetch(); max.hints.ready(cid, a); assertNull(max.hints.now(cid)); assertTrue(max.hints.taken(cid, "ton"))
        max.hints.begin(cid, "ton", 20.0); assertEquals("erika", max.hints.waits(cid)); erika.hints.end(cid, a); max.fetch(); assertNull(max.hints.waits(cid)); assertFalse(max.hints.taken(cid, "ton"))
    }

    /** The invitation came, but not the packet that says what kind of group it is (Michelle 28.12.: an empty conversation in the list). */
    @Test
    fun a_group_nobody_introduced() {
        val erika = person("erika"); val laptop = link(erika, "laptop"); round(erika, laptop, times = 4); val cid = erika.ownGroupId()!!; assertEquals(cid, laptop.ownGroupId())
        synchronized(laptop.lock) { laptop.chats.put(cid, JSONObject().put("title", "").put("roster", JSONObject()).put("messages", org.json.JSONArray())); laptop.profiles.put("me", JSONObject.NULL); laptop.ownGroupTried = Long.MAX_VALUE; laptop.save() }
        val picture = b64(photo()); synchronized(erika.lock) { erika.profiles.put("me", picture).remove("stand_gefragt"); erika.save() }
        assertEquals(listOf(cid), laptop.visibleChats()); round(erika, laptop, times = 3)
        assertEquals(emptyList<String>() to listOf(cid), laptop.visibleChats() to laptop.ownGroups()); assertEquals(listOf(erika.deviceId), laptop.targets(cid)); assertEquals(picture, laptop.profiles.optString("me"))
        laptop.readReceipts = false; erika.fetch(); assertFalse(erika.readReceipts)
        synchronized(laptop.lock) { laptop.chats.remove(cid); laptop.save() }; erika.readReceipts = true; laptop.fetch()          // any word is enough
        assertEquals(emptyList<String>() to listOf(cid), laptop.visibleChats() to laptop.ownGroups()); assertTrue(laptop.readReceipts)
    }

    @Test
    fun on_another_server() {
        val erika = person("erika"); val max = person("max", b)
        val cid = erika.chatWith(erika.addContactLink(max.contactLink()))
        round(max, erika)
        max.send(cid, "Hallo"); round(erika, max)
        erika.readReceipts = true; max.readReceipts = true
        val name = "erika@$a"
        val id = erika.status.publish("über zwei Server")
        max.fetch()
        assertEquals("über zwei Server", max.status.open(name, id).text)
        max.status.seen(name, id)
        erika.fetch()
        assertEquals(setOf("max@$b"), erika.status.mine()[0].viewers.keys)
        val second = erika.status.publish("bald weg")
        max.fetch()
        erika.status.delete(listOf(second))
        assertTrue("nicht mehr da" in fails { max.status.open(name, second) })
        max.block(name)
        erika.fetch()
        erika.status.publish("sieht Max nicht")
        serverSide("[t.join() for x in apps.values() for t in (x.others.outbox.due.clear(), x.others.outbox.pump())[1]]")
        erika.fetch()
        assertEquals("being blocked is not told", emptyList<String>(), erika.status.mine().last().notReached)
    }

    @Test
    fun a_key_that_still_waits_goes_with_it() {
        val erika = person("erika"); val max = person("max", b)
        val name = erika.addContactLink(max.contactLink())
        val cid = erika.chatWith(name)
        round(max, erika)
        max.send(cid, "Hallo"); round(erika, max)
        fun waiting() = erika.profiles.optJSONArray("ohne_schluessel").let { l -> (0 until (l?.length() ?: 0)).map { l!!.getJSONObject(it).opt("status") as? String } }
        val id = erika.status.publish("noch nicht fort")
        // as if one device had it and another still had to wait for a delivery key
        fun waits(status: String, part: Boolean) = erika.profiles.put("ohne_schluessel", JSONArray(listOf(JSONObject().put("to", JSONArray(listOf("${max.deviceId}@$b")))
            .put("blob", "x").put("seit", 1).put("status", status).put("teil", part))))
        waits(id, true)
        assertEquals(listOf<String?>(id), waiting())
        erika.status.delete(listOf(id))
        assertEquals(emptyList<String?>(), waiting())
        max.fetch()
        assertEquals(emptyList<String>(), ids(max, "erika@$a"))
        assertNull(erika.profiles.optJSONArray("status_loeschen")?.optJSONObject(0))
        // on none of the devices: nobody hears of it (here Max has it in truth, so it stays – that shows nothing was sent)
        val second = erika.status.publish("nie angekommen")
        waits(second, false)
        erika.status.delete(listOf(second))
        assertEquals(emptyList<String?>(), waiting())
        max.fetch()
        assertEquals(listOf(second), ids(max, "erika@$a"))
    }
}
