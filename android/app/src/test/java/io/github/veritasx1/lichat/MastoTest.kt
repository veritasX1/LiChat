package io.github.veritasx1.lichat

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import io.github.veritasx1.lichat.core.*
import io.github.veritasx1.lichat.ui.MastoActions
import io.github.veritasx1.lichat.ui.MastoChat
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.net.URLDecoder
import java.nio.file.Files

/** My own Mastodon account (core/Masto.kt, 3f187e40): the shared cases, then against a made-up provider that behaves like Mastodon 4.5. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
class MastoTest {
    @get:org.junit.Rule val compose = createComposeRule()
    private val root: File = Files.createTempDirectory("lichat-masto").toFile()
    private val repo = File(System.getProperty("lichat.server")).parentFile
    private val vault = KeyVault.Plain

    private lateinit var p: MastoProvider
    @Before fun start() { p = MastoProvider(repo); MastoWire.stand = mapOf("m.example" to p.url, "strom" to p.url) }
    @After fun stop() { p.stop(); MastoWire.stand = emptyMap(); root.deleteRecursively() }

    private fun fails(reason: String, job: () -> Unit): LiChatException { val e = try { job(); null } catch (e: LiChatException) { e } ?: throw AssertionError("muss scheitern: $reason"); assertEquals(reason, e.reason); return e }
    private fun back(login: MastoLogin, answer: String = "code=gut", state: String? = null): String {
        val asked = login.url.substringAfter('?').split('&').associate { it.substringBefore('=') to URLDecoder.decode(it.substringAfter('='), "UTF-8") }
        assertEquals("S256", asked["code_challenge_method"]); p.run("p.challenge = '${asked["code_challenge"]}'")
        return "lichat://mastodon?$answer&state=" + (state ?: asked["state"])
    }
    private fun signIn(): Masto = Masto.finish(root, back(Masto.begin(root, "@erika@m.example", vault)), vault)
    private fun texts(m: Masto, cid: String) = m.messages(cid).filter { !it.optBoolean("system") }.map { it.optString("text") }
    private fun max(m: Masto) = m.start(listOf(m.search("@Max@b.example")))
    private fun until(what: String, ok: () -> Boolean) { val end = System.currentTimeMillis() + 15_000; while (!ok()) { assertTrue(what, System.currentTimeMillis() < end); Thread.sleep(20) } }

    @Test
    fun sharedCases() {
        val cases = JSONObject(File(repo, "shared/mastodon/faelle.json").readText())
        fun each(name: String) = cases.getJSONArray(name).let { l -> (0 until l.length()).map { l.getJSONObject(it) } }.also { assertTrue(name, it.size > 3) }
        fun JSONObject.list(name: String) = getJSONArray(name).let { l -> (0 until l.length()).map { l.getString(it) } }
        for (c in each("eingaben")) assertEquals(c.getString("getippt"), if (c.isNull("server")) null else c.getString("server") to c.getString("name"), runCatching { mastoParse(c.getString("getippt")) }.getOrNull())
        for (c in each("html")) assertEquals(c.getString("text"), mastoPlain(c.getString("html")))
        for (c in each("vorn")) assertEquals(c.getString("gezeigt"), mastoWithoutNames(c.getString("text"), c.list("kreis")))
        for (c in each("fremd")) assertEquals(c.getString("text"), c.list("fremde"), mastoStrangers(c.getString("text"), listOf("erika@m.example", "max@b.example"), "m.example"))
        for (c in each("frei")) assertEquals(c.getString("text"), c.getInt("frei"), mastoRoom(c.getString("text"), c.getInt("grenze"), c.getInt("je_link"), c.list("an")))
        for (c in each("bilder")) assertEquals(c.toString(), if (c.isNull("laden")) null else c.getString("laden"), MastoBilder.loadable(c))
        for (c in each("beitraege")) {
            val got = MastoStatus.of(c.getJSONObject("status"), MastoPerson("1", "erika@m.example"), "m.example")
            if (c.isNull("cid")) { assertNull(c.toString(), got); continue }
            assertEquals(c.getString("cid"), mastoCid("1", "m.example", got!!.others.map { it.number }))
            val wanted = c.getJSONObject("nachricht"); val mine = got.message.apply { if (getString("from") == "erika@m.example") put("from", "ich"); remove("netz") }
            fun flat(o: JSONObject) = o.keys().asSequence().sorted().associateWith { o.get(it).toString() }
            assertEquals(flat(wanted), flat(mine))
        }
    }

    @Test
    fun signingIn() {
        assertNull(Masto.pending(root, vault))
        val login = Masto.begin(root, " @Erika@m.example", vault)
        assertEquals("@Erika@m.example", Masto.pending(root, vault)!!.typed)
        fails("abgelehnt") { Masto.finish(root, back(login, state = "falsch"), vault) }
        fails("abgelehnt") { Masto.finish(root, back(login).replace("lichat://mastodon", "lichat://einladung"), vault) }
        assertTrue("fremde Antwort benutzt nichts", !p.asked("POST /oauth/token"))
        fails("nicht_erlaubt") { Masto.finish(root, back(login, "error=access_denied"), vault) }
        assertNotNull("ein neuer Versuch geht von derselben Seite aus", Masto.pending(root, vault))
        val m = signIn()
        assertNull(Masto.pending(root, vault)); assertNull(m.otherThanTyped); assertEquals("erika@m.example", m.me.address)
        fails("abgelehnt") { Masto.finish(root, back(login), vault) }
        // Nothing on the disk tells the key.
        for (f in root.walkTopDown().filter { it.isFile }) assertFalse(f.name, "schluessel" in String(f.readBytes()) || "geheim" in String(f.readBytes()))
        val scopes = URLDecoder.decode(login.url.substringAfter("scope=").substringBefore('&'), "UTF-8").split(' ')
        assertTrue(scopes.none { it == "read" || it == "write" } && "profile" in scopes)
        assertEquals("erika@m.example", Masto.all(root, vault).single().me.address)
        // Somebody else is signed in than typed; an old server without „profile“.
        p.run("p.old = True")
        val other = Masto.finish(root, back(Masto.begin(root, "paul@m.example", vault)), vault)
        assertEquals("paul", other.otherThanTyped); assertEquals(1, Masto.all(root, vault).size)
        other.leave(); assertEquals(false, p.run("out = p.valid")); assertTrue(Masto.all(root, vault).isEmpty())
    }

    @Test
    fun noMastodonThere() {
        fails("adresse") { Masto.begin(root, "erika", vault) }
        p.run("p.answer = {'/instance': 404}"); fails("kein_mastodon") { Masto.begin(root, "m.example", vault) }
        p.run("p.answer = {'/apps': 429}"); fails("zu_oft") { Masto.begin(root, "m.example", vault) }
        p.stop(); fails("nicht_erreichbar") { Masto.begin(root, "m.example", vault) }
    }

    /** Mastodon takes away what is not named again when a message is changed. */
    @Test
    fun changingKeepsWhatIsAttached() {
        val m = signIn(); val cid = max(m); val sent = m.send(cid, "Sieh mal")!!; val id = sent.getString("masto_id"); val mid = sent.getString("mid")
        p.run("p.statuses['$id']['media_attachments'] = [{'id': '7', 'type': 'image', 'url': 'https://m.example/bild.png', 'description': 'Ein Baum'}]")
        m.fetch(); m.load(cid); assertEquals(1, m.message(cid, mid)!!.getJSONArray("anhaenge").length()); assertTrue(m.editable(m.message(cid, mid)!!))
        m.edit(cid, mid, "Sieh doch mal"); m.load(cid)
        assertEquals("Sieh doch mal", m.message(cid, mid)!!.getString("text")); assertEquals(1, m.message(cid, mid)!!.getJSONArray("anhaenge").length())
        assertEquals(1, p.run("out = len(p.statuses['$id']['media_attachments'])"))
        assertFalse(m.editable(JSONObject("""{"anhaenge": [{"art": "umfrage"}]}""")))
    }

    private fun photo(wide: Int = 60, high: Int = 40, png: Boolean = false): ByteArray = java.io.ByteArrayOutputStream().also { o -> android.graphics.Bitmap.createBitmap(wide, high, android.graphics.Bitmap.Config.ARGB_8888)
        .apply { eraseColor(0xFF3366CC.toInt()) }.compress(if (png) android.graphics.Bitmap.CompressFormat.PNG else android.graphics.Bitmap.CompressFormat.JPEG, 90, o) }.toByteArray()
    private fun files() { MastoWire.stand = MastoWire.stand + ("files.m.example" to p.url); MastoBilder.askMs = 5; MastoBilder.readyMs = 60_000 }
    private fun kept() = root.walkTopDown().filter { it.isFile && it.parentFile!!.name == "bilder" }.toList()
    private fun put(path: String, data: ByteArray) = p.run("import base64; p.files['$path'] = base64.b64decode('${java.util.Base64.getEncoder().encodeToString(data)}')")
    private fun media() = p.run("out = len(p.media)")
    private fun raises(part: String, job: () -> Unit) { val e = try { job(); null } catch (e: LiChatException) { e }; assertTrue("$part: ${e?.message}", e?.message?.contains(part) == true) }

    /** Over there it is gone at once and for good: only after the question. */
    @Test
    fun takingBackAsksFirst() {
        val m = signIn(); val cid = max(m); val mid = m.send(cid, "Bis morgen")!!.getString("mid"); val gone = mutableListOf<String>()
        compose.setContent { MastoChat(m, cid, 0, null, {}, {}, MastoActions(unsend = { gone += it })) }
        fun ask() { compose.onAllNodesWithText("Bis morgen").onFirst().performTouchInput { longClick() }; compose.onNodeWithText("Nachricht zurückziehen").performClick() }
        ask(); compose.onNodeWithText("Nachricht zurückziehen?").assertIsDisplayed(); assertTrue(gone.isEmpty())
        compose.onNodeWithText("Abbrechen").performClick(); compose.waitForIdle(); assertTrue(gone.isEmpty())
        ask(); compose.onNodeWithText("Zurückziehen").performClick(); compose.waitForIdle(); assertEquals(listOf(mid), gone)
    }

    @Test
    fun picturesGoOut() {
        files(); val m = signIn(); val cid = max(m); p.run("p.slow = 2")
        val sent = m.send(cid, "", pictures = listOf(MastoPhoto.of(photo(3000, 2000), "Ein Kuchen für Jürgen"), MastoPhoto.of(photo())))!!
        assertEquals("gesendet", sent.getString("status")); val all = sent.getJSONArray("anhaenge"); assertEquals(2, all.length()); assertEquals("nichts doppelt hochgeladen", 2, media())
        assertEquals("Ein Kuchen für Jürgen", all.getJSONObject(0).getString("alt")); assertTrue((0..1).all { !all.getJSONObject(it).has("lokal") && all.getJSONObject(it).has("vorschau_url") })
        assertEquals("[\"Ein Kuchen für Jürgen\",null]", p.run("out = list(p.media.values())").toString()); assertEquals("direct", p.last("visibility"))
        assertEquals(0xFF.toByte(), m.picture(cid, sent.getString("mid"), 0)[0]); assertEquals("das eigene Bild ist schon da", 0, p.run("out = len(p.loaded)"))
        val begins = String(m.picture(cid, sent.getString("mid"), 0).copyOf(16), Charsets.ISO_8859_1)          // three bytes alone are found by chance now and then
        assertTrue(kept().isNotEmpty() && kept().none { f -> begins in String(f.readBytes(), Charsets.ISO_8859_1) })
        val same = m.fetch(); assertTrue(same.isEmpty()); m.load(cid); assertEquals(1, m.messages(cid).size)
        m.unsend(cid, sent.getString("mid")); assertEquals(0, kept().size)
        raises("Höchstens") { m.send(cid, "Fünf", pictures = List(5) { MastoPhoto.of(photo()) }) }
        fails("fremde_erwaehnung") { m.send(cid, "@lena schau", pictures = listOf(MastoPhoto.of(photo()))) }
        assertEquals(2, media()); assertEquals("nichts bleibt liegen", 0, kept().size)
    }

    @Test
    fun picturesWaitAndGoUpOnce() {
        files(); val m = signIn(); val cid = max(m); m.fetch(); val one = listOf(MastoPhoto.of(photo()))
        fun state(of: Masto = m) = of.messages(cid).last { !it.optBoolean("system") }.getString("status")
        p.run("p.answer = {'POST /api/v1/statuses': 503}"); m.send(cid, "Schau", pictures = one); assertEquals("wartet", state()); assertEquals(1, media())
        val again = Masto.all(root, vault).single(); p.run("p.answer = {}"); again.fetch(); assertEquals("gesendet", state(again)); assertEquals(1, media()); assertEquals(1, p.size())
        // the provider takes long: it waits, and nothing is called a failure
        MastoBilder.readyMs = 30; p.run("p.slow = 100000"); val waits = again.send(cid, "Langsam", pictures = one)!!; assertEquals("wartet", waits.getString("status")); assertFalse(waits.has("versucht"))
        again.fetch(); assertEquals("wartet", state(again)); p.run("p.slow = 0"); again.fetch(); assertEquals("gesendet", state(again)); assertEquals(2, media())
        // it has forgotten it meanwhile: up once more
        p.run("p.answer = {'POST /api/v1/statuses': 503}"); again.send(cid, "Vergessen", pictures = one); p.run("p.answer = {}; p.media.pop(max(p.media, key=int))"); again.fetch(); assertEquals("gesendet", state(again)); assertEquals(3, media())
        // signed in before there were pictures
        p.run("p.answer = {'/api/v2/media': 403}"); fails("recht_fehlt") { again.send(cid, "Darf ich?", pictures = one) }; assertEquals("fehler", state(again)); assertEquals(Masto.NO_MEDIA, again.why(again.messages(cid).last()))
        p.run("p.answer = {}")
        val count = p.size(); again.retry(cid, again.messages(cid).last().getString("mid")); assertEquals("gesendet", state(again)); assertEquals(count + 1, p.size())
    }

    @Test
    fun picturesComeIn() {
        files(); val m = signIn(); m.fetch()
        put("/klein/1.jpg", photo(png = true)); put("/1.jpg", photo(400, 300)); put("/klein/2.jpg", "<html>kein Bild</html>".toByteArray()); put("/klein/3.jpg", photo(9000, 5000))
        val number = p.write("22", "1", "Schau", "t1"); fun picture(n: Int, more: String = "") = "{'id': '$n', 'type': 'image', 'url': 'https://files.m.example/$n.jpg', 'preview_url': 'https://files.m.example/klein/$n.jpg', 'remote_url': None, 'description': 'Ein Kuchen', 'meta': {'original': {'width': 40, 'height': 30}}$more}"
        p.run("p.statuses['$number'].update(sensitive=True, media_attachments=[${picture(1)}, ${picture(2)}, ${picture(3)}, ${picture(4, ", 'remote_url': 'https://files.m.example/x.jpg'")}])")
        assertEquals(listOf("Schau"), m.fetch().map { it.text }); val cid = m.visible[0]; val mid = m.messages(cid).last().getString("mid")
        assertEquals("nichts von selbst", 0, p.run("out = len(p.loaded)")); assertTrue(m.messages(cid).last().getJSONArray("anhaenge").getJSONObject(0).getBoolean("heikel"))
        val small = m.picture(cid, mid, 0); assertEquals(0xFF.toByte(), small[0]); assertArrayEquals(small, m.picture(cid, mid, 0)); assertEquals("einmal, und ohne den Schlüssel", "[[\"/klein/1.jpg\",null]]", p.run("out = p.loaded").toString().replace("\\/", "/"))
        m.picture(cid, mid, 0, whole = true); assertEquals(2, p.run("out = len(p.loaded)")); assertEquals(2, kept().size)
        raises("nicht lesen") { m.picture(cid, mid, 1) }; raises("zu groß") { m.picture(cid, mid, 2) }; raises("nicht mehr") { m.picture(cid, mid, 3) }; raises("nicht mehr") { m.picture(cid, mid, 4) }
        p.run("p.statuses.pop('$number')"); m.load(cid); m.fetch(); if (m.has(cid)) m.deleteChat(cid); assertEquals(0, kept().size)
        // a request: only once it is accepted
        p.run("p.ask('9', 'Kennst du mich?'); p.statuses[max(p.statuses, key=int)]['media_attachments'] = [${picture(1)}]"); m.fetch(); val asked = m.requests.single()
        raises("Anfrage") { m.picture(asked, m.messages(asked).last().getString("mid"), 0) }
    }

    /** One byte after the other keeps every single wait short: the whole time counts, in the head and in the picture. */
    @Test
    fun aPictureThatTrickles() {
        val before = MastoBilder.loadMs; MastoBilder.loadMs = 700
        try { for (first in List(3) { listOf("HTTP/1.1 200 OK\r\nContent-Length: 90000\r\n\r\n", "HTTP/1.1 200 OK\r\nX-Lang: ") }.flatten()) java.net.ServerSocket(0, 5, java.net.InetAddress.getByName("127.0.0.1")).use { server ->
            Thread { try { while (true) server.accept().let { s -> Thread { try { s.getOutputStream().apply { write(first.toByteArray()); flush(); repeat(200) { Thread.sleep(150); write('a'.code); flush() } } } catch (_: java.io.IOException) { } }.start() } } catch (_: java.io.IOException) { } }.start()
            MastoWire.stand = mapOf("files.m.example" to "http://127.0.0.1:${server.localPort}"); val began = System.currentTimeMillis()
            raises("gerade nicht") { MastoBilder.download("https://files.m.example/a.png") }; assertTrue(first, System.currentTimeMillis() - began < 10_000)          // it would take 30 s; a busy computer may take its time
        } } finally { MastoBilder.loadMs = before }
    }

    @Test
    fun whereToAndHowMuch() {
        fun open(a: String) = MastoBilder.public(java.net.InetAddress.getByName(a))
        for (a in listOf("93.184.216.34", "2606:4700::1", "64:ff9b::5db8:d822")) assertTrue(a, open(a))
        for (a in listOf("127.0.0.1", "198.51.100.1", "192.0.2.20", "172.20.0.1", "169.254.1.1", "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "fe80::1", "fd00::1", "64:ff9b::c0a8:b214", "2002:c0a8:1::1", "::ffff:192.0.2.1")) assertFalse(a, open(a))
        raises("gerade nicht") { MastoBilder.download("https://127.0.0.1/a.png") }
        val m = signIn(); val cid = max(m); m.setDraftPhotos(cid, listOf(MastoPhoto.of(photo(), "Kuchen"))); assertEquals("Kuchen", Masto.all(root, vault).single().draftPhotos(cid).single().alt)
        val folder = kept().single().parentFile!!.parentFile!!; val shelf = MastoAblage(folder, ByteArray(32) { 1 }) { setOf("entwurf $cid") }; val most = MastoAblage.most; MastoAblage.most = 2500 + kept().single().length()
        try { for (n in 0..3) { shelf.keep("https://files.m.example/$n", ByteArray(1000)); kept().maxByOrNull { it.lastModified() }!!; Thread.sleep(15) } } finally { MastoAblage.most = most }
        assertEquals(listOf(false, false, true, true), (0..3).map { shelf.has("https://files.m.example/$it") }); assertTrue("was wartet, bleibt", m.hasDraftPhotos(cid))
        m.setDraftPhotos(cid, emptyList()); assertFalse(m.hasDraftPhotos(cid))
    }

    /** Michelle 28.12., Mastodon 5.0.4: the answer is there before the list names it. */
    @Test
    fun aQuickAnswerCounts() {
        val m = signIn(); val cid = max(m); m.fetch()
        for (opened in listOf(false, true)) {
            val mine = m.send(cid, "Kommst du? $opened")!!.getString("masto_id"); val thread = p.run("out = [t for t, l in p.threads.items() if '$mine' in l][0]") as String
            val theirs = p.write("22", "1", "Ja! $opened", thread, mine); p.run("p.late.add('$theirs')")
            val heard = m.fetch().toMutableList(); if (opened) m.load(cid)
            p.run("p.late.clear()"); heard += m.fetch(); heard += m.fetch()
            assertEquals("told once", listOf("Ja! $opened"), heard.filter { it.kind == News.Kind.Text }.map { it.text }); assertEquals(1, m.unread(cid)); assertEquals("Ja! $opened", texts(m, cid).last())
            m.read(cid); assertEquals(0, m.unread(cid))
        }
    }

    /** Writing makes the thread read over there, also what came just before and was never seen. */
    @Test
    fun whatComesWhileISendCounts() {
        val m = signIn(); val cid = max(m); m.fetch()
        val first = m.send(cid, "Kommst du?")!!.getString("masto_id"); assertTrue(m.fetch().isEmpty()); assertEquals(0, m.unread(cid))
        val thread = p.run("out = [t for t, l in p.threads.items() if '$first' in l][0]") as String
        p.write("22", "1", "Nein, krank", thread, first); m.send(cid, "Bring Kuchen mit"); p.run("p.unread.clear()")
        assertEquals(listOf("Nein, krank"), m.fetch().map { it.text }); assertEquals(1, m.unread(cid)); assertEquals(listOf("Kommst du?", "Nein, krank", "Bring Kuchen mit"), texts(m, cid))
        m.read(cid); assertEquals(0, m.unread(cid)); assertTrue(m.fetch().isEmpty())
    }

    @Test
    fun oldMessagesAreQuietAndNewOnesAreNot() {
        p.write("22", "1", "Alt", "t1"); p.write("22", "1", "Auch alt", "t1", "100")
        p.write("9", "1", "Gelesen", "t2"); p.run("p.unread.discard('t2')")
        val m = signIn()
        assertTrue(m.fetch().isEmpty())
        val cid = mastoCid("1", "m.example", listOf("22"))
        assertEquals(listOf(1, 0), listOf(m.unread(cid), m.unread(mastoCid("1", "m.example", listOf("9"))))); assertEquals("Max Mustermann", m.title(cid))
        assertEquals(listOf("Auch alt"), texts(m, cid))
        m.load(cid); assertEquals(listOf("Alt", "Auch alt"), texts(m, cid)); assertEquals("noch immer eine", 1, m.unread(cid))
        // Two at once: the list names only the last one.
        p.write("22", "1", "Neu eins", "t1", "101"); p.write("22", "1", "Neu zwei", "t1", "101")
        assertEquals(setOf("Neu eins", "Neu zwei"), m.fetch().map { it.text }.toSet()); assertTrue(m.fetch().isEmpty())
        assertEquals(listOf("Alt", "Auch alt", "Neu eins", "Neu zwei"), texts(m, cid)); assertEquals(3, m.unread(cid))
        m.read(cid); assertEquals(0, m.unread(cid)); assertEquals(false, p.run("out = 't1' in p.unread"))
        // The same after a restart; another thread with the same person is the same conversation.
        val again = Masto.all(root, vault).single(); assertEquals(4, texts(again, cid).size)
        p.write("22", "1", "Anderer Faden", "t3"); again.fetch(); assertEquals("Anderer Faden", texts(again, cid).last())
        // What is public is never shown.
        p.write("22", "1", "Öffentlich", "t4", visibility = "public"); assertTrue(again.fetch().isEmpty()); assertFalse("Öffentlich" in texts(again, cid))
    }

    @Test
    fun sending() {
        val m = signIn(); m.fetch(); val cid = max(m)
        assertEquals("gesendet", m.send(cid, " Hallo Max ")!!.getString("status"))
        assertEquals("<p>@max@b.example Hallo Max</p>", p.last("content")); assertEquals("direct", p.last("visibility"))
        m.send(cid, "Noch was"); assertEquals("100", p.last("in_reply_to_id"))
        val before = p.size()
        for (text in listOf("Frag @lena@c.example", "Frag @lena", "> @lena schrieb")) fails("fremde_erwaehnung") { m.send(cid, text) }
        fails("fremde_erwaehnung") { m.edit(cid, m.messages(cid).last().getString("mid"), "mit @lena") }
        fails("zu_lang") { m.send(cid, "x".repeat(500)) }
        assertEquals(before, p.size()); assertEquals(2, m.messages(cid).size)
        assertTrue(m.fetch().isEmpty()); assertEquals("nichts doppelt", listOf("Hallo Max", "Noch was"), texts(m, cid))
        val mid = m.messages(cid).last().getString("mid")
        m.edit(cid, mid, "Noch etwas"); m.load(cid); assertEquals(listOf("Hallo Max", "Noch etwas"), texts(m, cid)); assertTrue(m.message(cid, mid)!!.has("bearbeitet_am"))
        m.unsend(cid, mid); assertEquals(1, p.size()); assertTrue(m.message(cid, mid)!!.getBoolean("zurueckgerufen"))
    }

    @Test
    fun theAnswerGetsLost() {
        val m = signIn(); m.fetch(); val cid = max(m)
        p.run("p.lose = 2")
        assertEquals("wartet", m.send(cid, "Hallo")!!.getString("status")); assertEquals(1, p.size())
        m.fetch()                                    // tells of it as something new, and sends again with the same key
        assertEquals(1, p.size()); assertEquals(listOf("Hallo"), texts(m, cid)); assertEquals("gesendet", m.messages(cid).single().getString("status"))
        // No net for more than an hour: it does not go by itself, it could arrive twice.
        p.run("p.answer = {'POST /api/v1/statuses': 503}")
        val waiting = m.send(cid, "Später")!!; assertEquals("wartet", waiting.getString("status"))
        waiting.put("versucht", 1000L); p.run("p.answer = {}"); m.fetch()
        assertEquals("fehler", waiting.getString("status")); assertEquals(1, p.size())
        m.retry(cid, waiting.getString("mid")); assertEquals("gesendet", waiting.getString("status")); assertEquals(2, p.size())
    }

    @Test
    fun notTakenAsPrivate() {
        val m = signIn(); m.fetch(); val cid = max(m)
        p.run("p.public = True")
        assertTrue("möglicherweise öffentlich" in fails("nicht_privat") { m.send(cid, "Geheim") }.message!!)
        assertTrue("gleich gelöscht", (p.size() == 0))
        fails("gesperrt") { m.send(cid, "Noch eins") }; assertTrue((p.size() == 0))
        p.run("p.public = False"); m.sendAnyway(); m.send(cid, "Jetzt"); assertEquals(1, p.size())
        // the provider does not take it back at once: tried again, also after LiChat began anew
        p.run("p.public = True"); p.run("p.answer = {'DELETE /api/v1/statuses': 503}"); fails("nicht_privat") { m.send(cid, "Auch geheim") }; assertEquals(2, p.size())
        p.run("p.answer = {}"); m.fetch(); assertEquals(1, p.size()); m.fetch(); assertEquals(1, p.size())
    }

    @Test
    fun requests() {
        val m = signIn(); m.fetch()
        val r1 = p.run("out = p.ask('22', 'Kennst du mich?')") as String
        val r2 = p.run("out = p.ask('9', 'Öffentlich', 'public')") as String; assertNotEquals(r1, r2)
        val news = m.fetch(); assertEquals(listOf(News.Kind.Asked), news.map { it.kind }); assertTrue(m.fetch().isEmpty())
        val cid = m.requests.single(); assertTrue(m.visible.isEmpty()); fails("gesperrt") { m.send(cid, "Hallo") }
        m.accept(cid); assertTrue(p.run("out = ' '.join(p.requests)") == r2); assertEquals(listOf(cid), m.visible); m.fetch(); assertEquals(listOf("Kennst du mich?"), texts(m, cid)); m.send(cid, "Ja")
        p.run("p.ask('9', 'Und ich?')"); m.fetch(); m.decline(m.requests.single()); assertTrue(m.requests.isEmpty() && p.run("out = len(p.requests)") == 1)
        p.run("p.answer = {'requests': 404}"); assertTrue(m.fetch().isEmpty())
    }

    @Test
    fun groupsAndWhoIsLeftOut() {
        val m = signIn(); m.fetch()
        p.write("22", "1 9", "Zu dritt", "g"); m.fetch()
        val three = mastoCid("1", "m.example", listOf("22", "9")); assertEquals("Lena Mustermann, Max Mustermann", m.title(three))
        p.write("22", "1", "Nur wir", "g", "100"); m.fetch()
        val two = mastoCid("1", "m.example", listOf("22")); assertEquals(listOf("Nur wir"), texts(m, two)); assertEquals(listOf("Zu dritt"), texts(m, three))
        assertEquals("Max Mustermann hat ohne Lena Mustermann geantwortet. Die Nachricht steht in einem eigenen Gespräch.", m.messages(three).last().getString("text"))
        m.fetch(); m.load(three); assertEquals("nur einmal", 1, m.messages(three).count { it.optBoolean("system") })
        m.send(three, "An alle"); assertTrue("@max@b.example" in p.last("content") && "@lena@c.example" in p.last("content"))
    }

    @Test
    fun hidingChangingAndTakingBack() {
        val m = signIn(); m.fetch()
        p.write("22", "1", "Eins", "t"); p.write("22", "1", "Zwei", "t", "100"); m.fetch()
        val cid = m.visible.single(); m.load(cid)
        p.run("p.change('100', 'Eins neu'); del p.statuses['101']")
        p.write("22", "1", "Drei", "t", "100"); m.fetch(); m.load(cid)
        assertEquals(listOf("Eins neu", "", "Drei"), texts(m, cid)); assertTrue(m.messages(cid)[1].getBoolean("zurueckgerufen"))
        m.deleteChat(cid); m.fetch(); assertTrue(m.visible.isEmpty()); assertEquals("dort bleibt es", 2, p.size())
        p.write("22", "1", "Vier", "t", "102"); m.fetch(); m.load(cid); assertEquals(listOf("Vier"), texts(m, m.visible.single()))
        m.block("max@b.example", true); assertTrue(p.asked("POST /api/v1/accounts/22/block")); fails("gesperrt") { m.send(cid, "Hallo") }; m.block("max@b.example", false); m.send(cid, "Hallo")
    }

    /** What the other side takes back or changes while the conversation is open: one question for all of it, gone only after a 404 of its own. */
    @Test
    fun lookedOverWhileOpen() {
        for (many in listOf(true, false)) {
            p.stop(); root.deleteRecursively(); root.mkdirs(); start(); p.run("p.many = ${if (many) "True" else "False"}")
            val m = signIn(); m.fetch(); val ids = listOf("Eins", "Zwei", "Drei").map { p.write("22", "1", it, "t") }; m.fetch()
            val cid = m.visible.single(); m.load(cid); m.read(cid); var changes = 0; m.onChange = { changes++ }
            fun asked() = p.run("out = len([a for a in p.asked if a.startswith('GET /api/v1/statuses')])") as Int
            m.lookOver(cid); val before = asked(); assertFalse(m.lookOver(cid)); assertEquals(if (many) 1 else 3, asked() - before); assertEquals("nichts neu gezeichnet", 0, changes)
            p.run("p.change('${ids[2]}', 'Drei geändert'); del p.statuses['${ids[0]}']; p.hidden = {'${if (many) ids[1] else "0"}'}")
            assertTrue(m.lookOver(cid)); assertEquals(1, changes); assertEquals(listOf("", "Zwei", "Drei geändert"), texts(m, cid))
            assertTrue(m.messages(cid)[0].getBoolean("zurueckgerufen")); assertEquals(0, m.unread(cid)); assertEquals(many, m.many)
            p.run("p.answer = {'GET /api/v1/statuses': 503}"); try { m.lookOver(cid); fail() } catch (_: LiChatException) {}
            assertEquals("keine Antwort sagt nichts", listOf("", "Zwei", "Drei geändert"), texts(m, cid)); p.run("p.answer = {}"); assertFalse(m.lookOver(cid))
        }
    }

    @Test
    fun theStream() {
        val m = signIn(); m.fetch(); val heard = java.util.Collections.synchronizedList(mutableListOf<News>()); var stop = false
        val thread = Thread { m.listen({ stop }, { true }) { heard += it } }.apply { start() }
        until("Datenstrom") { p.run("out = 'GET /api/v1/streaming/direct' in p.asked[:-1]") == true }
        p.write("22", "1", "Sofort", "t"); p.run("p.push('t')"); until("Sofort") { heard.any { it.text == "Sofort" } }
        val cid = m.visible.single(); m.send(cid, "Ich auch"); p.run("p.push('t')"); p.write("22", "1", "Danach", "t", "101"); p.run("p.push('t')")
        until("Danach") { heard.any { it.text == "Danach" } }
        assertEquals(listOf("Sofort", "Ich auch", "Danach"), texts(m, cid)); assertEquals(2, heard.size)
        stop = true; m.interrupt(); thread.join(5000); assertFalse(thread.isAlive)
        // Without one it asks.
        p.run("p.answer = {'streaming': 404}"); stop = false
        val asks = Thread { m.listen({ stop }, { true }) { heard += it } }.apply { start() }
        p.write("22", "1", "Gefragt", "t", "102"); until("Gefragt") { heard.any { it.text == "Gefragt" } }
        stop = true; asks.join(5000); assertFalse(asks.isAlive)
    }

    @Test
    fun signedOutOverThere() {
        val m = signIn(); p.write("22", "1", "Hallo", "t"); m.fetch(); val cid = m.visible.single()
        p.run("p.answer = {'GET /api/v1/conversations': 401}"); fails("abgelehnt") { m.fetch() }; assertFalse("nur einmal 401 heißt nichts", m.signedOut)
        p.run("p.answer = {}"); p.run("p.valid = False"); fails("abgemeldet") { m.fetch() }
        assertTrue(m.signedOut); assertEquals(listOf("Hallo"), texts(m, cid)); fails("gesperrt") { m.send(cid, "Hallo") }
        val again = signIn(); assertFalse(again.signedOut); assertEquals("derselbe Verlauf", listOf("Hallo"), texts(again, cid))
        p.run("p.answer = {'revoke': 503}"); fails("nicht_erreichbar") { again.leave() }; assertEquals(1, Masto.all(root, vault).size)
        again.leave(onlyHere = true); assertTrue(Masto.all(root, vault).isEmpty())
    }
}

/** shared/mastodon/anbieter.py, the same one as for Ubuntu: steered with a line of Python. */
internal class MastoProvider(repo: File) {
    private val process = ProcessBuilder("python3", File(repo, "shared/mastodon/anbieter.py").path).redirectError(ProcessBuilder.Redirect.INHERIT).start()
    val url = "http://127.0.0.1:" + process.inputStream.bufferedReader().readLine()
    fun run(python: String): Any? {
        val connection = java.net.URI("$url/_test").toURL().openConnection() as java.net.HttpURLConnection
        connection.requestMethod = "POST"; connection.doOutput = true; connection.outputStream.use { it.write(python.toByteArray()) }
        return JSONObject(String(connection.inputStream.use { it.readBytes() })).opt("out")
    }
    fun write(by: String, to: String, text: String, thread: String, answers: String = "", visibility: String = "direct") =
        run("out = p.write('$by', '$to'.split(), '$text', '$thread', '$answers' or None, '$visibility')") as String
    fun size() = run("out = len(p.statuses)") as Int
    fun last(what: String) = run("out = str(list(p.statuses.values())[-1]['$what'])") as String
    fun asked(line: String) = run("out = '$line' in p.asked") as Boolean
    fun stop() { process.destroy(); process.waitFor() }
}
