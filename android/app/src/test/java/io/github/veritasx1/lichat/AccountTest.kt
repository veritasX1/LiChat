package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.Umfrage
import io.github.veritasx1.lichat.core.accountGone
import io.github.veritasx1.lichat.core.deleteForGood
import io.github.veritasx1.lichat.core.endPoll
import io.github.veritasx1.lichat.core.pollResult
import io.github.veritasx1.lichat.core.sendPoll
import io.github.veritasx1.lichat.core.vote
import io.github.veritasx1.lichat.core.contactName
import io.github.veritasx1.lichat.core.b64
import io.github.veritasx1.lichat.core.Server
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.NewLink
import io.github.veritasx1.lichat.core.News
import io.github.veritasx1.lichat.core.UNREADABLE
import io.github.veritasx1.lichat.core.RESEND_S
import io.github.veritasx1.lichat.core.TYPING_EVERY_MS
import io.github.veritasx1.lichat.core.Ton
import io.github.veritasx1.lichat.core.Sprache
import org.junit.After
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.nio.file.Files

/** The Android account against a real LiChat server (Python, in its own process, port chosen by the system) – and
 *  against the Ubuntu side (lichat-cli): the same packets, the same checks on both platforms. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
class AccountTest {
    private lateinit var server: Process
    private lateinit var url: String
    private val invites = ArrayDeque<String>()
    private val root: File = Files.createTempDirectory("lichat-android").toFile()
    private val repo = File(System.getProperty("lichat.server")).parentFile

    @Before
    fun startServer() {
        val script = """
import sys, threading
sys.path.insert(0, "${File(repo, "server").absolutePath}")
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server
from lichat_server.app import create_app
class T(ThreadingMixIn, WSGIServer):
    daemon_threads = True
class Q(WSGIRequestHandler):
    def log_message(self, *a): pass
app = create_app("${File(root, "server").absolutePath}", public="https://chat.example.org")
httpd = make_server("127.0.0.1", 0, app, server_class=T, handler_class=Q)
app.store.set_who_invites("alle")
print(httpd.server_port, *[app.store.create_invite() for _ in range(9)], app.store.create_operator_invite(), flush=True)
httpd.serve_forever()
"""
        server = ProcessBuilder("python3", "-c", script).redirectErrorStream(true).start()
        val first = server.inputStream.bufferedReader().readLine().split(" ")
        url = "http://127.0.0.1:${first[0]}"
        invites.addAll(first.drop(1))
    }

    @After
    fun stopServer() {
        server.destroy()
        root.deleteRecursively()
    }

    private fun person(name: String): Account {
        val folder = File(root, name)
        return Account.register(folder, url, invites.removeFirst(), name) { KeyVault.Plain.create(folder) }
    }

    private fun cli(profile: String, vararg args: String): String {
        val process = ProcessBuilder("python3", File(repo, "linux/lichat-cli").absolutePath, "--profil", profile, *args)
            .redirectErrorStream(true).apply { environment()["XDG_DATA_HOME"] = File(root, "cli").absolutePath; environment()["LICHAT_SOFORT"] = "1" }.start()
        val out = process.inputStream.bufferedReader().readText()
        process.waitFor()
        return out
    }

    @Test
    fun twoPhonesBothWaysAfterRestart() {
        val erika = person("erika")
        val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        assertEquals(listOf(News.Kind.Joined), bernd.fetch().filter { it.kind != News.Kind.Receipt }.map { it.kind })
        erika.send(cid, "Hallo Bernd!")
        val news = bernd.fetch().filter { it.kind != News.Kind.Receipt }
        assertEquals(listOf("Hallo Bernd!"), news.filter { it.kind == News.Kind.Text }.map { it.text })
        assertTrue("Serverzeit fehlt", news.first { it.kind == News.Kind.Text }.received > 0)
        // Restart: everything from disk, with the same key.
        val again = Account(bernd.folder, KeyVault.Plain.load(bernd.folder)!!)
        again.send(cid, "Hallo Erika")
        assertEquals(listOf("Hallo Erika"), erika.fetch().filter { it.kind != News.Kind.Receipt }.map { it.text })
        assertEquals(erika.safetyCode(cid), again.safetyCode(cid))
        assertEquals(8, erika.safetyCode(cid).split(" ").size)
        // Nothing readable on disk.
        for (name in listOf("state.bin", "chats.bin", "profile.bin")) assertFalse(String(File(erika.folder, name).readBytes(), Charsets.ISO_8859_1).contains("Hallo"))
    }

    // ------------------------------------------------------------------------------ voice and round video messages (ba78f4f4)

    private val voiceCases by lazy { JSONObject(File(repo, "shared/sprache/faelle.json").readText()) }
    private fun cases(name: String) = voiceCases.getJSONArray(name).let { l -> (0 until l.length()).map { l.getJSONObject(it) } }
    /** Compared without the order of the keys. */
    private fun plain(value: Any?): String = when (value) {
        is JSONObject -> value.keys().asSequence().toList().sorted().joinToString(",", "{", "}") { it + ":" + plain(value.get(it)) }
        is org.json.JSONArray -> (0 until value.length()).joinToString(",", "[", "]") { plain(value.get(it)) }
        else -> value.toString()
    }
    private fun last(a: Account, cid: String) = a.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }

    @Test
    fun voiceCasesSharedWithUbuntu() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd")); erika.send(cid, "Hallo"); bernd.fetch()
        assertEquals(voiceCases.getString("satz"), Sprache.ONCE)
        assertTrue(cases("pakete").size >= 44)
        for (case in cases("pakete")) {
            bernd.chat(cid).put("messages", org.json.JSONArray())
            bernd.take(uniffi.lichat_core.Incoming.Message(conversation = cid.chunked(2).map { it.toInt(16).toByte() }.toByteArray(), sender = "erika", key = ByteArray(0),
                payload = case.getJSONObject("paket").toString().toByteArray()), 1000.0)
            val got = last(bernd, cid); val wanted = case.getJSONObject("nachricht")
            assertEquals(case.getString("name"), wanted.getString("text"), got.getString("text"))
            assertEquals(case.getString("name"), wanted.optJSONObject("anhang")?.let { plain(it) }, got.optJSONObject("anhang")?.let { plain(it) })
        }
        for (case in cases("senden")) assertEquals(case.getString("name"), plain(case.getJSONObject("paket")), plain(Sprache.packed(case.getJSONObject("anhang"))))
        for (case in cases("verfallen")) {
            val mid = "ab".repeat(8); val name = case.getString("name")
            bernd.voiceExpires = case.getBoolean("einstellung")
            bernd.chat(cid).put("messages", org.json.JSONArray().put(JSONObject().put("from", if (case.getString("von") == "ich") "bernd" else "erika").put("text", "").put("at", 900).put("mid", mid)
                .put("anhang", JSONObject().put("id", "ab".repeat(16)).put("art", "sprache"))))
            for (at in listOf("ende_gehoert", "noch_einmal_gehoert")) if (case.has(at) && !case.isNull(at)) bernd.heardOut(cid, mid, case.getLong(at))
            if (case.optBoolean("behalten")) bernd.keepVoice(cid, mid)
            if (case.optBoolean("danach_aus")) bernd.voiceExpires = false
            val again = Account(bernd.folder, KeyVault.Plain.load(bernd.folder)!!)            // and it lasts over a restart
            if (case.getBoolean("weg")) assertEquals(name, emptySet<String>(), again.voicesOver(case.getLong("jetzt"), playing = mid))
            again.voicesOver(case.getLong("jetzt"))
            assertEquals(name, case.getBoolean("weg"), again.chat(cid).getJSONArray("messages").length() == 0)
        }
    }

    /** To be heard once: loading is not hearing, only once, the sender sees it; and it stays that when only the delivery had failed. */
    @Test
    fun voiceHeardOnce() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd")); bernd.fetch()
        val sound = boxed(3000) { it.toByte() }
        fun say(changed: () -> Unit = {}) = erika.sendAttachment(cid, sound, "Sprachnachricht.m4a", "audio/mp4", "sprache", 3.5, once = true, caption = "weg", wave = listOf(3, 9), changed = changed)
        say()
        assertEquals("Sprachnachricht · Einmal anhören", bernd.fetch().single { it.kind == News.Kind.Text }.text)
        val got = last(bernd, cid); val mid = got.getString("mid")
        assertEquals("", got.getString("text")); assertFalse(bernd.canForward(got)); assertTrue(bernd.media(cid).voice.isEmpty())
        assertArrayEquals(sound, bernd.fetchOnce(cid, mid)); assertEquals("neu", bernd.onceState(got))
        assertTrue(bernd.markOpened(cid, mid)); assertFalse(bernd.markOpened(cid, mid))
        bernd.onceOpened(cid, mid)
        assertThrows(LiChatException::class.java) { bernd.fetchOnce(cid, mid) }
        erika.fetch(); assertTrue(last(erika, cid).getJSONObject("geoeffnet_von").has("bernd"))
        assertFalse("nothing is kept by the sender", File(erika.folder, "anhaenge").listFiles().orEmpty().any { it.isFile })
        val token = erika.server.token
        try { say { if (!last(erika, cid).getJSONObject("anhang").getString("id").startsWith("ausgang")) { if (last(erika, cid).getJSONObject("anhang").getString("id").length == 32) erika.server.token = "falsch" } }
            throw AssertionError("muss scheitern") } catch (e: LiChatException) { }
        assertEquals("up already, only not delivered", 32, last(erika, cid).getJSONObject("anhang").getString("id").length)
        erika.server.token = token
        assertEquals(1, erika.resendFailed()); bernd.fetch()
        assertTrue("still once", last(bernd, cid).getJSONObject("anhang").getBoolean("einmal"))
    }

    @Test
    fun roundVideoStaysRound() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd")); bernd.fetch()
        erika.sendAttachment(cid, boxed(500) { 7 }, "Videonachricht.mp4", "video/mp4", "video", 2.0, round = true)
        assertEquals("Videonachricht", bernd.fetch().single { it.kind == News.Kind.Text }.text)
        bernd.forward(cid, last(bernd, cid).getString("mid"), cid) { f, mime, kind -> Account.PassedOn(f, mime, kind) }; erika.fetch()
        val info = last(erika, cid).getJSONObject("anhang")
        assertTrue(info.getBoolean("rund")); assertEquals(2.0, info.getDouble("dauer"), 0.0)
    }

    @Test
    fun phoneAndUbuntuTalk() {
        val erika = person("erika")
        assertTrue(cli("bernd", "register", url, invites.removeFirst(), "bernd").contains("Angemeldet"))
        val cid = erika.start(listOf("bernd"), "Grillen")
        erika.send(cid, "Vom Handy")
        val fetched = cli("bernd", "abholen")
        assertTrue(fetched, fetched.contains("erika: Vom Handy"))
        val sent = cli("bernd", "senden", cid.take(8), "Vom", "Rechner")
        assertTrue(sent, sent.contains("gesendet_ms="))
        assertEquals(listOf("Vom Rechner"), erika.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
        assertEquals(erika.safetyCode(cid), cli("bernd", "code", cid.take(8)).trim())
        // each knows the other's list of devices
        assertEquals(1u, erika.lists.known("bernd")!!.number)
        val known = ProcessBuilder("python3", "-c", "import sys; sys.path.insert(0, sys.argv[1]); from lichat.account import Account; from pathlib import Path; print(Account(Path(sys.argv[2]))._known_list('erika')[1])",
            File(repo, "linux").absolutePath, File(root, "cli").walk().first { it.name == "account.json" }.parent).redirectErrorStream(true).start()
        assertEquals("1", known.inputStream.bufferedReader().readText().trim())
    }

    @Test
    fun groupRemoveAndSystemLine() {
        val erika = person("erika"); val bernd = person("bernd"); val erna = person("erna")
        val cid = erika.start(listOf("bernd", "erna"), "Verein")
        bernd.fetch(); erna.fetch()
        assertEquals("Verein", bernd.title(cid))
        erika.remove(cid, listOf("erna"))
        assertEquals(listOf(News.Kind.Removed), erna.fetch().filter { it.kind != News.Kind.Receipt }.map { it.kind })
        assertEquals(listOf("erika hat erna aus dem Gespräch entfernt."), bernd.fetch().filter { it.kind != News.Kind.Receipt }.map { it.text })
        try { erna.send(cid, "Hallo?"); throw AssertionError("Senden muss abgelehnt werden") } catch (e: LiChatException) { }
    }

    @Test
    fun waitingFetchIsImmediate() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch(); erika.fetch(); bernd.fetch()
        var got: List<News> = emptyList()
        var seconds = 0.0
        val listener = Thread {
            val started = System.nanoTime()
            got = bernd.fetch(30).filter { it.kind != News.Kind.Receipt }
            seconds = (System.nanoTime() - started) / 1e9
        }.apply { start() }
        Thread.sleep(500)
        erika.send(cid, "Bist du da?")
        listener.join(10_000)
        assertEquals(listOf("Bist du da?"), got.map { it.text })
        assertTrue("dauerte $seconds s", seconds < 2.5)
    }

    @Test
    fun foreignKeyPackageIsRefused() {
        val erika = person("erika")
        person("bernd")
        val erna = person("erna")
        // The directory and the key packages must belong together: Erna's device is not Bernd's.
        val forged = erika.server.call("POST", "/v1/key-packages/erna", org.json.JSONObject())
        assertNotNull(forged)
        try { erika.start(listOf("niemand")); throw AssertionError("unbekannt muss scheitern") } catch (e: LiChatException) { }
        assertEquals(0, erika.chats.length())
        assertTrue(erna.username == "erna")
    }

    /** Card 9780f3a0: attachments end to end – phone to phone, Ubuntu to phone, a changed file is refused. */
    /** 32c97057: a sticker from a pack arrives as it was (animated WebP), names its pack, can be taken over. */
    @Test
    fun stickerBetweenTwo() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        val cases = JSONObject(listOf(File("../../docs/sticker-faelle.json"), File("../docs/sticker-faelle.json")).first { it.exists() }.readText())
        val animated = cases.getJSONArray("saeubern").getJSONObject(1).getString("ein").chunked(2).map { it.toInt(16).toByte() }.toByteArray()
        val pack = io.github.veritasx1.lichat.core.Sticker.parseFiles(listOf("a.webp" to animated), "Testpaket")
        erika.stickers.addPack(io.github.veritasx1.lichat.core.StickerPack(pack.name, "", "signal", pack.stickers, "ab".repeat(16) to "cd".repeat(32)))
        val sid = erika.stickers.index().getJSONArray("pakete").getJSONObject(0).getJSONArray("sticker").getJSONObject(0).getString("id")
        erika.sendSticker(cid, sid)
        val news = bernd.fetch().filter { it.attachment != null }
        val info = news.single().attachment!!
        assertEquals("sticker" to "image/webp", info.getString("art") to info.getString("mime"))
        assertEquals("Testpaket", info.getJSONObject("paket").getString("name"))
        assertEquals("ab".repeat(16), info.getJSONObject("paket").getJSONObject("signal").getString("id"))
        assertEquals("Sticker", news.single().text)
        assertTrue(io.github.veritasx1.lichat.core.Sticker.animated(bernd.openAttachment(info)))
        // 7e55bce8: offered for a sticker of somebody else, until it is in my shelf
        fun last(a: Account) = a.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) }.last { it.has("anhang") } }
        assertTrue(bernd.canKeepSticker(last(bernd))); assertFalse("my own", erika.canKeepSticker(last(erika)))
        val kept = bernd.keepSticker(info); assertFalse("there already", bernd.canKeepSticker(last(bernd)))
        assertEquals(kept, bernd.stickers.index().getJSONArray("meine").getJSONObject(0).getString("id"))
        // version 2: an own sticker with an effect – only the name travels; an unknown one is refused
        val still = cases.getJSONArray("saeubern").getJSONObject(0).getString("ein").chunked(2).map { it.toInt(16).toByte() }.toByteArray()
        val own = erika.stickers.addOwn(still, "glaenzend")
        erika.sendSticker(cid, own)
        assertEquals("glaenzend", bernd.fetch().first { it.attachment != null }.attachment!!.getString("effekt"))
        assertTrue(runCatching { erika.sendSticker(cid, own, effect = "feuerwerk") }.isFailure)
        // 1f153144: what the message comes with travels apart from the sticker's own effect
        erika.sendQueued(cid, erika.withEffect(erika.sendSticker(cid, own, defer = true), "konfetti")); bernd.fetch()
        last(bernd).let { assertEquals("konfetti" to "glaenzend", it.getString("effekt") to it.getJSONObject("anhang").getString("effekt")) }
        val photo = erika.sendAttachment(cid, byteArrayOf(-1, -40, -1, 1, 2, 3), "Foto.jpg", "image/jpeg", "bild", defer = true)
        assertTrue(runCatching { erika.withEffect(photo, "tinte") }.isFailure); erika.sendQueued(cid, erika.withEffect(photo, "knall")); bernd.fetch(); assertEquals("knall", last(bernd).getString("effekt"))
        erika.sendSticker(cid, own, effect = "")
        assertFalse(bernd.fetch().first { it.attachment != null }.attachment!!.has("effekt"))
    }

    @Test
    fun attachmentsBothWays() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        erika.fileNames = true
        val document = ByteArray(150_000).also { java.util.Random(7).nextBytes(it) }
        erika.sendAttachment(cid, document, "Plan.pdf", "application/pdf", "datei")
        erika.sendAttachment(cid, byteArrayOf(0, 1, 2), "Sprachnachricht.m4a", "audio/mp4", "sprache", durationS = 3.42)
        // A photo with GPS in its EXIF (made here, never a real photo) leaves without it.
        val bitmap = android.graphics.Bitmap.createBitmap(3000, 2000, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xFF3C9A5A.toInt()) }
        val raw = java.io.ByteArrayOutputStream().also { bitmap.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
        val (jpeg, preview) = io.github.veritasx1.lichat.core.Pictures.photo(raw)
        erika.sendAttachment(cid, jpeg, "garten.jpg", "image/jpeg", "bild", preview = preview)
        val news = bernd.fetch().filter { it.kind != News.Kind.Receipt }
        assertEquals(listOf("Datei: Plan.pdf", "Sprachnachricht", "Foto"), news.map { it.text })
        assertEquals(document.toList(), bernd.openAttachment(news[0].attachment!!).toList())
        // Olaf 12.11. (Erika, a 67 MB APK): the same through files, piece by piece – fetched anew and from the kept copy.
        File(bernd.folder, "anhaenge/" + news[0].attachment!!.getString("id")).delete()
        val out = File(bernd.folder, "geoeffnet-test/Plan.pdf")
        bernd.openAttachmentTo(news[0].attachment!!, out)
        assertEquals(document.toList(), out.readBytes().toList())
        out.delete(); bernd.openAttachmentTo(news[0].attachment!!, out)
        assertEquals(document.toList(), out.readBytes().toList())
        assertEquals(3.4, news[1].attachment!!.getDouble("dauer"), 0.001)
        val photo = bernd.openAttachment(news[2].attachment!!)
        val decoded = android.graphics.BitmapFactory.decodeByteArray(photo, 0, photo.size)
        assertEquals(2048, maxOf(decoded.width, decoded.height))
        // Changed on the server: refused.
        val path = File(root, "server/anhaenge/" + news[0].attachment!!.getString("id"))
        File(bernd.folder, "anhaenge/" + news[0].attachment!!.getString("id")).delete()
        path.writeBytes(path.readBytes().also { it[30] = (it[30].toInt() xor 1).toByte() })
        try { bernd.openAttachment(news[0].attachment!!); throw AssertionError("verändert muss scheitern") } catch (e: LiChatException) { }
        File(bernd.folder, "anhaenge/" + news[0].attachment!!.getString("id")).delete()
        try { bernd.openAttachmentTo(news[0].attachment!!, File(bernd.folder, "x/Plan.pdf")); throw AssertionError("verändert muss scheitern") } catch (e: LiChatException) { }
        assertFalse(File(bernd.folder, "x/Plan.pdf").exists())
    }

    /** 52726d8e: a big file never in memory as a whole – sent, opened and forwarded through files; progress from the first tap. */
    @Test
    fun bigFilesPieceByPiece() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        val source = File(root, "gross.bin")
        val random = java.util.Random(3)
        source.outputStream().use { out -> repeat(67) { out.write(ByteArray(1_000_000).also { b -> random.nextBytes(b) }) } }
        fun sum(file: File) = java.security.MessageDigest.getInstance("SHA-256").let { d ->
            file.inputStream().use { i -> val b = ByteArray(65536); while (true) { val n = i.read(b); if (n < 0) break; d.update(b, 0, n) } }; d.digest().toList() }
        val sent = mutableListOf<Float>()
        erika.sendFile(cid, source, "Karte.apk", "application/vnd.android.package-archive", "datei", changed = { erika.uploads.values.firstOrNull()?.let { sent.add(it) } })
        assertTrue(sent.first() == 0f && sent.last() == 1f && sent.size in 5..110)
        val news = bernd.fetch().single { it.attachment != null }
        val info = news.attachment!!
        assertEquals(67_000_000L, info.getLong("groesse"))
        val shares = mutableListOf<Float>()
        val out = File(bernd.folder, "geoeffnet-test/Karte.apk")
        var again: Boolean? = null
        assertTrue(bernd.openAttachmentTo(info, out) {
            bernd.openings[info.getString("id")]?.let { shares.add(it) }
            assertFalse("erst nach der Prüfung da", out.exists() && bernd.openings.isNotEmpty() && shares.last() < 0.95f)
            if (again == null) again = bernd.openAttachmentTo(info, out)         // a second tap meanwhile
        })
        assertEquals(false, again)
        assertEquals(0f, shares.first(), 0f)
        assertTrue(shares.size > 5 && shares.zipWithNext().all { (a, b) -> b >= a })
        assertTrue(bernd.openings.isEmpty())
        assertEquals(sum(source), sum(out))
        // on: opened and sealed anew, nothing plain left behind
        val mid = bernd.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }.getString("mid")
        bernd.forward(cid, mid, cid)
        val back = erika.fetch().single { it.attachment != null }.attachment!!
        assertTrue(back.getString("schluessel") != info.getString("schluessel"))
        val home = File(erika.folder, "geoeffnet-test/zurueck.apk")
        erika.openAttachmentTo(back, home)
        assertEquals(sum(source), sum(home))
        assertTrue(File(bernd.folder, "anhaenge").list()!!.none { it.endsWith(".tmp") })
        assertTrue(File(bernd.folder, io.github.veritasx1.lichat.core.PLAIN).list()!!.isEmpty())
        // altered: nothing is there, not even a piece
        val kept = File(erika.folder, "anhaenge/" + back.getString("id"))
        java.io.RandomAccessFile(kept, "rw").use { it.seek(40_000_000); val b = it.read(); it.seek(40_000_000); it.write(b xor 1) }
        home.delete()
        val error = runCatching { erika.openAttachmentTo(back, home) }.exceptionOrNull()
        assertEquals("Anhang beschädigt oder verändert", error?.message)
        assertTrue(!home.exists() && !File(home.path + ".tmp").exists() && !kept.exists() && erika.openings.isEmpty())
        erika.openAttachmentTo(back, home)            // fetched anew
        assertEquals(sum(source), sum(home))
    }

    /** „Zuletzt gelöscht“ names what is gone, not the last message still there. */
    @Test
    fun deletedWordsNameTheDeleted() {
        val erika = person("erika"); person("bernd")
        val cid = erika.start(listOf("bernd"))
        for (text in listOf("Eins", "Zwei", "Drei")) erika.send(cid, text)
        val mids = erika.chat(cid).getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }
            .filter { it.optString("text") in listOf("Eins", "Zwei", "Drei") }.map { it.getString("mid") }
        erika.deleteMessage(cid, mids[0])
        assertEquals("Gelöscht: Du: Eins", erika.deletedWords(cid).second)
        erika.findMessage(cid, mids[0])!!.put("geloescht", 5000L)
        erika.deleteMessage(cid, mids[1])
        assertEquals("2 Nachrichten gelöscht, zuletzt: Du: Zwei", erika.deletedWords(cid).second)
        erika.restore(cid)
        erika.deleteChat(cid)
        assertEquals("Ganzes Gespräch, 3 Nachrichten", erika.deletedWords(cid).second)
    }

    @Test
    fun attachmentFromUbuntu() {
        val erika = person("erika")
        assertTrue(cli("bernd", "register", url, invites.removeFirst(), "bernd").contains("Angemeldet"))
        val cid = erika.start(listOf("bernd"))
        cli("bernd", "abholen")
        // Ubuntu's account.py sends a file – the phone opens it.
        val script = """
import sys
sys.path.insert(0, "${File(repo, "linux").absolutePath}")
from lichat.account import Account, default_folder
a = Account(default_folder("bernd"))
a.send_attachment("$cid", b"Kohle, Wuerstchen", "Einkauf.txt", "text/plain", "datei")
"""
        val process = ProcessBuilder("python3", "-c", script).redirectErrorStream(true)
            .apply { environment()["XDG_DATA_HOME"] = File(root, "cli").absolutePath }.start()
        val out = process.inputStream.bufferedReader().readText()
        assertEquals(out, 0, process.waitFor())
        val news = erika.fetch().filter { it.attachment != null }
        assertEquals("Kohle, Wuerstchen", String(erika.openAttachment(news.single().attachment!!)))
    }

    /** Card 884f7c8a: „… tippt“ off by default, mutual, at most every 3 s, ended by the message, never stored. */
    @Test
    fun typing() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch(); erika.fetch()
        assertFalse("ab Werk aus", erika.typing(cid))
        erika.typingIndicator = true
        assertTrue(erika.typing(cid))
        assertFalse("höchstens alle 3 s", erika.typing(cid))
        assertTrue("Bernd hat sie aus", bernd.fetch().none { it.kind == News.Kind.Typing })
        bernd.typingIndicator = true
        Thread.sleep(TYPING_EVERY_MS + 50)
        assertTrue(erika.typing(cid))
        assertEquals(listOf("erika"), bernd.fetch().filter { it.kind == News.Kind.Typing }.map { it.from })
        assertEquals(listOf("erika"), bernd.typingNow(cid))
        erika.send(cid, "Fertig getippt")
        bernd.fetch()
        assertEquals(emptyList<String>(), bernd.typingNow(cid))
        assertEquals(1, bernd.chat(cid).getJSONArray("messages").length())
        assertFalse(File(root, "server").walk().filter { it.isFile }.any { String(it.readBytes(), Charsets.ISO_8859_1).contains("tippt") })
    }

    /** A second device for [phone], as two people would: code shown, number compared, „Verbinden“. */
    private fun link(phone: Account): Account {
        val new = NewLink(url)
        val folder = File(root, "${phone.username}-tablet")
        var number = ""; var accepted = ""; var failed: Throwable? = null
        // scanned: the whole lichat://koppeln link from the new device's QR code
        val accept = Thread { try { val request = phone.requestLink(new.uri, pollMs = 50); number = request.number; accepted = phone.confirmLink(request, pollMs = 50) }
            catch (e: Throwable) { failed = e } }.apply { start() }
        val shown = new.agree(waitS = 20, pollMs = 50)
        new.confirmNumber()
        val tablet = Account.linkFinish(folder, new, "Tablet", waitS = 20, pollMs = 50) { KeyVault.Plain.create(folder) }
        accept.join(20_000)
        failed?.let { throw it }
        assertEquals(shown to tablet.deviceId, number to accepted)
        return tablet
    }

    /** 6c9e0340: without „Verbinden“ no device and no history; „Nicht verbinden“ ends it on both; the digits are the ones
     *  Python makes; an old server is never used the old way. */
    @Test
    fun nothingGetsInUnconfirmed() {
        val phone = person("erika")
        val new = NewLink(url)
        var request: Account.LinkRequest? = null
        val ask = Thread { request = phone.requestLink(new.code, pollMs = 50) }.apply { start() }
        val shown = new.agree(waitS = 20, pollMs = 50)
        new.confirmNumber()
        ask.join(20_000)
        assertEquals(shown, request!!.number)
        val folder = File(root, "fremd")
        fun refused(what: () -> Unit) = try { what(); throw AssertionError("nicht erlaubt") } catch (e: LiChatException) { }
        refused { Account.linkFinish(folder, new, "Tablet", waitS = 0, pollMs = 50) { KeyVault.Plain.create(folder) } }
        refused { Server(url).call("POST", "/v1/kopplung/${new.code}/geraet", JSONObject().put("geheimnis", "00".repeat(32))) }
        assertEquals(1, phone.myDevices().size)
        phone.rejectLink(new.code)
        fun said(what: () -> Unit) = try { what(); null } catch (e: LiChatException) { e.message }
        assertEquals(Account.LINK_REJECTED, said { Account.linkFinish(folder, new, "Tablet", waitS = 1, pollMs = 50) { KeyVault.Plain.create(folder) } })
        assertEquals(Account.LINK_UNKNOWN, said { phone.requestLink("ABCD-EF23") })
        refused { phone.confirmLink(request!!, waitS = 0, pollMs = 50) }
        assertFalse(folder.exists())
        assertEquals(1, phone.myDevices().size)
        assertEquals(1, phone.confirmedKeys().size)
        assertNull(phone.ownGroupId())
    }

    /** Card da5cbfcb: a second device – linked by code (Kotlin ↔ Kotlin), in every conversation, own messages everywhere;
     *  a third from the Ubuntu console; signed out from the phone. */
    /** 84732f1b: read on one device up to a message the other does not have (not decryptable there, a kind it does not
     *  know) – the other counted its whole history as unread, and the badge kept that number. */
    @Test
    fun readOnOneDeviceUpToAMessageTheOtherLacks() {
        val phone = person("erika"); val bernd = person("bernd")
        val cid = phone.start(listOf("bernd"))
        bernd.fetch()
        bernd.send(cid, "null")
        phone.fetch()
        val tablet = link(phone)
        tablet.fetch(); bernd.fetch()
        phone.markRead(cid); tablet.fetch()
        assertEquals(0, tablet.unread(cid))
        for (text in listOf("eins", "zwei", "drei")) bernd.send(cid, text)
        phone.fetch(); tablet.fetch()
        assertEquals(3 to 3, phone.unread(cid) to tablet.unread(cid))
        // only on the phone: e.g. a kind this LiChat does not know
        phone.chat(cid).getJSONArray("messages").put(JSONObject().put("from", "bernd").put("text", "").put("at", System.currentTimeMillis() / 1000).put("mid", "f".repeat(16)))
        phone.markRead(cid)
        tablet.fetch()
        assertEquals("f".repeat(16), tablet.chat(cid).getString("gelesen_mid"))
        assertEquals("am Handy gelesen – am Tablet nichts mehr ungelesen", 0, tablet.unread(cid))
        assertNull(tablet.firstUnread(cid))
        bernd.send(cid, "vier")
        tablet.fetch()
        assertEquals(1, tablet.unread(cid))
        assertEquals("vier", tablet.findMessage(cid, tablet.firstUnread(cid)!!)!!.getString("text"))
        tablet.markRead(cid)
        assertEquals(0, tablet.unread(cid))
        assertFalse(tablet.chat(cid).has("gelesen_hier"))
        // a marker stored before this fix (unknown, no anchor): read up to now, not the whole history
        tablet.chat(cid).put("gelesen_mid", "e".repeat(16))
        assertEquals(0, tablet.unread(cid))
        bernd.send(cid, "fünf")
        tablet.fetch()
        assertEquals(1, tablet.unread(cid))
    }

    /** a9694da5: Erika was offline while Max linked a tablet. What she writes before the next fetch reaches it, too – and what
     *  came in with that is still told by the standing connection. */
    @Test
    fun backAfterABreakAndWritingAtOnce() {
        val max = person("max"); val erika = person("erika")
        val cid = max.start(listOf("erika"))
        erika.fetch()
        var back = 0
        erika.standing = { back++ }
        val tablet = link(max)
        tablet.fetch()
        max.send(cid, "Neues Tablet")
        erika.missed()
        erika.send(cid, "An beide")
        assertEquals(1, back)
        for (device in listOf(max, tablet)) assertTrue(device.fetch().any { it.text == "An beide" })
        erika.send(cid, "Noch eine")
        assertEquals("verbunden: nicht noch einmal abholen", 1, back)
        assertTrue("erzählt, und ohne zu warten", erika.fetch(30).any { it.text == "Neues Tablet" })
    }

    /** My other device says that I left, not that somebody took me out (ccc6a90d). */
    @Test
    fun leavingOnOneDevice() {
        val phone = person("erika"); val bernd = person("bernd"); val erna = person("erna")
        val cid = phone.start(listOf("bernd", "erna"))
        bernd.fetch(); erna.fetch()
        val tablet = link(phone)
        for (one in listOf(tablet, phone, bernd, erna, tablet)) one.fetch()
        assertTrue(tablet.chats.has(cid))
        phone.leave(cid)
        for (one in listOf(bernd, erna, bernd, tablet, phone, tablet)) one.fetch()
        assertEquals(listOf("bernd", "erna"), bernd.members(cid).sorted())
        for (mine in listOf(phone, tablet)) {
            assertEquals("erika", mine.chat(cid).getString("removed"))
            val lines = mine.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it).optString("text") } }
            assertEquals(listOf("Du hast das Gespräch verlassen."), lines.filter { "verlassen" in it })
            try { mine.send(cid, "noch da?"); throw AssertionError("nach dem Verlassen") } catch (e: LiChatException) { assertEquals("Du hast das Gespräch verlassen.", e.message) }
        }
    }

    @Test
    fun severalDevices() {
        val phone = person("erika"); val bernd = person("bernd")
        val cid = phone.start(listOf("bernd"))
        bernd.fetch()
        bernd.send(cid, "Vor dem Tablet")
        phone.fetch()
        val tablet = link(phone)
        assertEquals("erika", tablet.username)
        assertEquals(listOf(false to "", true to "Tablet"), tablet.myDevices().map { it.isThis to it.name })
        // Olaf: „synchronisieren sich einmal“ – the history came along, the devices' group stays hidden
        val first = tablet.fetch()
        assertTrue("${first.map { "${it.kind} ${it.text}" }}, offen: ${tablet.profiles.has("verlauf_offen")}, Gruppe: ${tablet.ownGroupId()}", first.any { it.kind == News.Kind.Synced })
        assertTrue(tablet.chats.has(cid))
        assertEquals("Vor dem Tablet", tablet.chat(cid).getJSONArray("messages").getJSONObject(0).getString("text"))
        assertEquals(listOf(cid), tablet.visibleChats())
        // „… und bleiben dann synchronisiert“
        phone.readReceipts = true
        tablet.fetch()
        assertTrue(tablet.readReceipts)
        assertTrue(bernd.fetch().any { it.text == "erika benutzt jetzt ein weiteres Gerät." })
        assertEquals(listOf("erika", "bernd").sorted(), bernd.members(cid).sorted())      // people, not devices (8534fe11)
        // Olaf zu 8534fe11: my own picture of Bernd, like Apple Contacts – on my devices, Bernd learns nothing
        val mine = byteArrayOf(-1, -40, -1, 1, 2, 3)
        phone.setContactPicture("bernd", mine)
        assertTrue(phone.hasContactPicture("bernd"))
        tablet.fetch()
        assertArrayEquals(mine, tablet.picture("bernd"))
        assertEquals(emptyList<News>(), bernd.fetch())
        tablet.setContactPicture("bernd", null)                                   // „Zurücksetzen“
        phone.fetch()
        assertFalse(phone.hasContactPicture("bernd"))
        assertNull(phone.picture("bernd"))
        bernd.send(cid, "An beide")
        assertEquals(listOf("An beide"), phone.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
        assertEquals(listOf("An beide"), tablet.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
        tablet.send(cid, "Vom Tablet")
        phone.fetch()
        val last = phone.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }
        assertEquals("erika" to "Vom Tablet", last.getString("from") to last.getString("text"))
        // Ubuntu console as a third device, accepted on the phone
        val console = ProcessBuilder("python3", File(repo, "linux/lichat-cli").absolutePath, "--profil", "erika3", "koppeln", url, "Rechner")
            .redirectErrorStream(true).apply { environment()["XDG_DATA_HOME"] = File(root, "cli").absolutePath }.start()
        val reader = console.inputStream.bufferedReader()
        val consoleCode = reader.readLine().substringAfter(":").trim().substringBefore(" ")
        val request = phone.requestLink(consoleCode, pollMs = 100)
        var line = reader.readLine()
        while (!line.startsWith("Prüfzahl")) line = reader.readLine()
        assertTrue("Kotlin und Python zeigen dieselbe Zahl: $line / ${request.number}", request.number in line)
        agree(console); phone.confirmLink(request, pollMs = 100)
        assertTrue(reader.readText().contains("Gekoppelt als erika"))
        assertTrue(cli("erika3", "abholen").contains("Verlauf vom anderen Gerät übernommen"))     // Kotlin → Python, same format
        assertTrue(cli("erika3", "verlauf", cid.take(8)).contains("Vor dem Tablet"))
        assertEquals(3, phone.myDevices().size)
        // signed out from the phone
        phone.removeMyDevice(tablet.deviceId)
        bernd.fetch()
        bernd.send(cid, "Ohne Tablet")
        try { tablet.fetch(); throw AssertionError("abgemeldet") } catch (e: LiChatException) { }
        assertTrue(cli("erika3", "abholen").contains("Ohne Tablet"))
    }

    /** The person at the computer has compared the number (lichat-cli koppeln asks for it). */
    private fun agree(console: Process) = console.outputStream.bufferedWriter().use { it.write("ja\n") }

    /** 2b67751e, a phone and the Ubuntu side: whichever does not know what their own group is learns it from the other's next word,
     *  gets what it missed, and nothing empty stands in the list. */
    @Test
    fun ownGroupBetweenPhoneAndUbuntu() {
        val phone = person("erika"); val bernd = person("bernd"); val cid = phone.start(listOf("bernd")); bernd.fetch(); bernd.send(cid, "Hallo"); phone.fetch()
        val console = ProcessBuilder("python3", File(repo, "linux/lichat-cli").absolutePath, "--profil", "erika", "koppeln", url, "Rechner")
            .redirectErrorStream(true).apply { environment()["XDG_DATA_HOME"] = File(root, "cli").absolutePath }.start()
        val reader = console.inputStream.bufferedReader(); val code = reader.readLine().substringAfter(":").trim().substringBefore(" ")
        val request = phone.requestLink(code, pollMs = 100); agree(console); phone.confirmLink(request, pollMs = 100); assertTrue(reader.readText().contains("Gekoppelt als erika"))
        fun rounds() = repeat(3) { cli("erika", "abholen"); phone.fetch() }
        val folder = File(root, "cli").walk().first { it.name == "account.json" }.parent
        /** Runs [what] on the Ubuntu account and gives back what it prints. */
        fun there(what: String): String {
            val p = ProcessBuilder("python3", "-c", "import sys, json; sys.path.insert(0, sys.argv[1]); from lichat.account import Account; from pathlib import Path; a = Account(Path(sys.argv[2])); g = a.own_groups()\n$what",
                File(repo, "linux").absolutePath, folder).redirectErrorStream(true).start()
            return p.inputStream.bufferedReader().readText().trim()
        }
        rounds(); val own = phone.ownGroupId()!!; assertEquals(own, there("print(*g)"))
        val jpeg = b64(java.io.ByteArrayOutputStream().also { android.graphics.Bitmap.createBitmap(8, 8, android.graphics.Bitmap.Config.ARGB_8888).compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray())
        val empty = "{'title': '', 'roster': {}, 'messages': []}"

        // the computer knows the group but not what it is
        assertEquals("", there("a.chats[g[0]] = $empty; a.profiles['me'] = None; a._own_group_tried = 9e12; a.save()"))
        assertEquals("2", there("print(len(a.visible_chats()))"))
        synchronized(phone.lock) { phone.profiles.put("me", jpeg).remove("stand_gefragt"); phone.save() }
        phone.fetch(); rounds()
        assertEquals("$cid | $own | ${phone.deviceId} | True", there("print(*a.visible_chats(), '|', *g, '|', *a.targets(g[0]), '|', a.profiles['me'] == '$jpeg')"))
        phone.readReceipts = false; rounds(); assertEquals("False", there("print(a.profiles['lesebestaetigungen'])"))

        // and the other way round
        synchronized(phone.lock) { phone.chats.put(own, JSONObject().put("title", "").put("roster", JSONObject()).put("messages", org.json.JSONArray())); phone.profiles.put("me", JSONObject.NULL); phone.ownGroupTried = Long.MAX_VALUE; phone.save() }
        assertEquals(setOf(cid, own), phone.visibleChats().toSet())
        assertEquals("", there("a.profiles.pop('stand_gefragt', None); a.save()")); rounds()
        assertEquals(listOf(cid) to listOf(own), phone.visibleChats() to phone.ownGroups()); assertEquals(1, phone.targets(own).size); assertEquals(jpeg, phone.profiles.optString("me"))
        assertEquals("", there("a.set_read_receipts(True)")); phone.fetch(); assertTrue(phone.readReceipts)
    }

    /** fe9f2029 + f9e3f055 + 43358d35: a one-time picture from Ubuntu (CLI), opened once on the phone, then gone – also on
     *  the server; secret pictures keep their flag; the overview never lists one-time pictures. */
    @Test
    fun oncePictureSecretAndMedia() {
        val erika = person("erika"); val erna = person("erna")
        assertTrue(cli("bernd", "register", url, invites.removeFirst(), "bernd").contains("Angemeldet"))
        val cid = erika.start(listOf("bernd", "erna"))
        cli("bernd", "abholen"); erna.fetch()
        val photo = File(root, "einmal.png")
        ProcessBuilder("python3", "-c", "import sys; from PIL import Image; Image.new('RGB', (64, 48), (200, 60, 60)).save(sys.argv[1])", photo.absolutePath).start().waitFor()
        assertTrue(cli("bernd", "datei", cid.take(8), photo.absolutePath, "--einmal").contains("Nur einmal ansehen"))
        val news = erika.fetch().filter { it.attachment != null }
        assertEquals("Foto · Nur einmal ansehen", news.single().text)
        assertFalse(news.single().attachment!!.has("vorschau"))
        val message = erika.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }
        assertEquals("neu", erika.onceState(message))
        assertEquals("abgelaufen", erika.onceState(message, System.currentTimeMillis() / 1000 + 15 * 86400))
        val mid = message.getString("mid")
        assertTrue(erika.openOnce(cid, mid).size > 100)
        assertEquals("geoeffnet", erika.onceState(message))
        try { erika.openOnce(cid, mid); throw AssertionError("nur einmal") } catch (e: LiChatException) { }
        assertTrue(cli("bernd", "anhang", cid.take(8), "1", root.absolutePath).contains("nur auf dem Handy"))
        erna.fetch()
        erna.openOnce(cid, mid)
        val id = message.getJSONObject("anhang").getString("id")
        assertFalse("vom Server gelöscht", File(root, "server/anhaenge/$id").exists())
        erika.reportScreenshot(cid, mid)
        assertTrue(erna.fetch().any { it.text == "erika hat ein Bildschirmfoto von einem Foto gemacht, das man nur einmal ansehen kann." })
        // secret + overview
        erika.sendAttachment(cid, byteArrayOf(1, 2, 3), "geheim.jpg", "image/jpeg", "bild", preview = byteArrayOf(4, 5), secret = true)
        erika.send(cid, "Plan auf https://example.org/plan.")
        erika.fileNames = true
        erika.sendAttachment(cid, byteArrayOf(9), "Plan.pdf", "application/pdf", "datei")
        erna.fetch()
        val media = erna.media(cid)
        assertEquals(1, media.photos.size)
        assertTrue(media.photos[0].getJSONObject("anhang").optBoolean("geheim"))
        assertEquals(listOf("https://example.org/plan"), media.links.map { it.first })
        assertEquals(listOf("Plan.pdf"), media.documents.map { it.getJSONObject("anhang").getString("name") })
        try { erika.sendAttachment(cid, byteArrayOf(1), "a.pdf", "application/pdf", "datei", once = true); throw AssertionError("nur Fotos") } catch (e: LiChatException) { }
    }

    /** ebc3d629: a taken user name brings free ones, by the user name alone; the invitation stays usable. */
    @Test
    fun takenNameSuggestions() {
        person("erika")
        val invite = invites.removeFirst()
        val folder = File(root, "erika-zwei")
        val error = try { Account.register(folder, url, invite, "erika") { KeyVault.Plain.create(folder) }; null } catch (e: LiChatException) { e }
        assertEquals(listOf("erika2", "erika3", "erika7"), error!!.suggestions)
        assertEquals("erika2", Account.register(folder, url, invite, error.suggestions[0]) { KeyVault.Plain.create(folder) }.username)
    }

    /** Michelle's Mac points: unread marker + „als ungelesen“, receipts per chat, blocking + filters, „Zuletzt gelöscht“. */
    @Test
    fun macPoints() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = bernd.start(listOf("erika"))
        bernd.send(cid, "eins")
        erika.fetch(); erika.markRead(cid)
        assertEquals(0, erika.unread(cid))
        bernd.send(cid, "zwei"); bernd.send(cid, "drei")
        erika.fetch()
        assertEquals(2, erika.unread(cid))
        assertEquals("zwei", erika.findMessage(cid, erika.firstUnread(cid)!!)!!.getString("text"))
        assertEquals(listOf(cid), erika.filtered("ungelesen"))
        erika.markRead(cid); erika.markUnread(cid)
        assertEquals(1, erika.unread(cid))
        erika.markRead(cid)
        // receipts per chat (general off)
        erika.setReceiptsFor(cid, true)
        assertTrue(erika.receiptsFor(cid))
        erika.setReceiptsFor(cid, null)
        assertFalse(erika.receiptsFor(cid))
        // blocked: nothing arrives
        erika.block("bernd")
        bernd.send(cid, "Hallo?")
        assertTrue(erika.fetch().none { it.kind == News.Kind.Text })
        erika.block("bernd", false)
        // bernd wrote, erika never: unknown; after erika writes: known
        assertEquals(listOf(cid), erika.filtered("unbekannt"))
        erika.send(cid, "Hi")
        assertEquals(listOf(cid), erika.filtered("bekannt"))
        // pinned
        erika.pin(cid, true)
        assertEquals(listOf(cid), erika.pinned())
        // „Zuletzt gelöscht“: a new message brings it back, the old ones stay deleted; 30 days later gone
        erika.deleteChat(cid)
        assertEquals(emptyList<String>(), erika.filtered("alle"))
        assertEquals(listOf(cid), erika.filtered("geloescht"))
        bernd.send(cid, "Noch da?")
        erika.fetch()
        assertEquals(listOf(cid), erika.filtered("alle"))
        erika.purge(now = System.currentTimeMillis() / 1000 + 31L * 86400)
        val left = erika.chat(cid).getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it).optString("text") } }
        assertEquals(listOf("Noch da?"), left)
    }

    /** Michelle f09a8086: the token is sealed (token.bin), never in account.json; an old account.json with it is taken over. */
    @Test
    fun tokenSealed() {
        val erika = person("erika")
        val folder = File(root, "erika")
        assertFalse(JSONObject(File(folder, "account.json").readText()).has("token"))
        val token = erika.server.token!!
        assertFalse(folder.listFiles()!!.filter { it.isFile }.any { String(it.readBytes(), Charsets.ISO_8859_1).contains(token) })
        File(folder, "account.json").writeText(JSONObject(File(folder, "account.json").readText()).put("token", token).toString())
        File(folder, "token.bin").delete()
        val again = Account(folder, File(folder, "key").readBytes())
        assertEquals(token, again.server.token)
        assertFalse(JSONObject(File(folder, "account.json").readText()).has("token"))
        again.fetch()
        // Michelle: the old token (still in backups of account.json) was renewed at the first fetch – it is void now
        assertTrue(again.server.token != token)
        try { io.github.veritasx1.lichat.core.Server(url, token).call("GET", "/v1/messages"); throw AssertionError("alter Token gilt noch") } catch (e: LiChatException) { assertEquals(401, e.status) }
        assertEquals(again.server.token, Account(folder, File(folder, "key").readBytes()).server.token)
        again.fetch()
    }

    /** Card d54175ed: „@name“ members only, „@alle“ everyone, a mention of me is flagged (notifies even when muted). */
    @Test
    fun mentions() {
        val erika = person("erika"); val bernd = person("bernd"); val erna = person("erna")
        val cid = erika.start(listOf("bernd", "erna"), "Grillabend")
        bernd.fetch(); erna.fetch()
        assertEquals(listOf("bernd", "erna"), erika.mentioned(cid, "Hi @Bernd, @fremder und @erna."))
        assertEquals(listOf("erika", "bernd", "erna").sorted(), erika.mentioned(cid, "@alle bitte melden").sorted())
        assertEquals(emptyList<String>(), erika.mentioned(cid, "mail@bernd.de"))
        assertEquals(listOf("erna"), erika.mentionCandidates(cid, "e"))
        erika.send(cid, "@bernd bringst du Kohle?")
        assertTrue(bernd.fetch().first { it.kind == News.Kind.Text }.mention)
        assertFalse(erna.fetch().first { it.kind == News.Kind.Text }.mention)
    }

    /** Card 4ceca163, like iOS: edit 15 min / 5×, the earlier versions travel; „Senden widerrufen“ 2 min, quotes emptied. */
    @Test
    fun editAndUnsend() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        erika.send(cid, "Treffen um 18 Uhr")
        val list = erika.chat(cid).getJSONArray("messages")
        val mid = list.getJSONObject(list.length() - 1).getString("mid")
        bernd.fetch()
        erika.edit(cid, mid, "Treffen um 19 Uhr")
        assertTrue(bernd.fetch().any { it.kind == News.Kind.Edited })
        val theirs = bernd.findMessage(cid, mid)!!
        assertEquals("Treffen um 19 Uhr", theirs.getString("text"))
        assertEquals("Treffen um 18 Uhr", theirs.getJSONArray("bearbeitet").getJSONObject(0).getString("text"))
        repeat(4) { erika.edit(cid, mid, "Treffen um ${20 + it} Uhr") }
        try { erika.edit(cid, mid, "sechstes Mal"); throw AssertionError("muss scheitern") } catch (e: LiChatException) { }
        assertFalse(bernd.canEdit(theirs))                       // not mine
        erika.send(cid, "Ups, falscher Chat")
        val oops = list.getJSONObject(list.length() - 1).getString("mid")
        bernd.fetch()
        bernd.send(cid, "Hä?", oops)
        erika.fetch()
        erika.unsend(cid, oops)
        bernd.fetch()
        val gone = bernd.findMessage(cid, oops)!!
        assertTrue(gone.optBoolean("zurueckgerufen"))
        assertEquals("Nachricht zurückgezogen", io.github.veritasx1.lichat.core.describe(gone))
        val theirList = bernd.chat(cid).getJSONArray("messages")
        assertTrue(theirList.getJSONObject(theirList.length() - 1).getJSONObject("antwort").optBoolean("zurueckgerufen"))
        assertFalse(bernd.chat(cid).toString().contains("falscher Chat"))
        assertFalse(erika.chat(cid).toString().contains("falscher Chat"))
        // Only an emoji is a reaction (Michelle): „Gelesen“ is refused already when sending
        try { bernd.react(cid, mid, "Gelesen"); throw AssertionError("muss scheitern") } catch (e: LiChatException) { }
    }

    /** Card db70d358: ✓ sent, ✓✓ delivered, blue ✓✓ read – read receipts off by default and mutual; a failed send is marked. */
    @Test
    fun ticks() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        erika.send(cid, "Hallo")
        val list = erika.chat(cid).getJSONArray("messages")
        fun mine() = list.getJSONObject(list.length() - 1)
        assertEquals("gesendet", erika.tick(cid, mine()).first)
        bernd.fetch(); erika.fetch()
        assertEquals("zugestellt", erika.tick(cid, mine()).first)
        bernd.markRead(cid); erika.fetch()
        assertEquals("zugestellt", erika.tick(cid, mine()).first)
        bernd.readReceipts = true
        bernd.markRead(cid); erika.fetch()
        assertEquals("gegenseitig", "zugestellt", erika.tick(cid, mine()).first)
        erika.readReceipts = true
        assertEquals("not told afterwards", "zugestellt", erika.tick(cid, mine()).first)
        erika.send(cid, "Hallo"); bernd.fetch(); bernd.markRead(cid); erika.fetch()
        assertEquals("gelesen", erika.tick(cid, mine()).first)
        // Not sent: marked, and sent again with the same mid.
        val server = File(root, "server")
        val token = erika.server.token
        erika.server.token = "falsch"
        try { erika.send(cid, "Kommt das an?"); throw AssertionError("muss scheitern") } catch (e: LiChatException) { }
        assertEquals("fehler", erika.tick(cid, mine()).first)
        erika.server.token = token
        erika.retry(cid, mine().getString("mid"))
        assertEquals("gesendet", erika.tick(cid, mine()).first)
        assertEquals(listOf("Kommt das an?"), bernd.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
        assertFalse(server.walk().filter { it.isFile }.any { String(it.readBytes(), Charsets.ISO_8859_1).contains("quittung") })
    }

    /** Card 2fcc3eef: photo and text leave as one message – the caption arrives with the picture on a phone and in the CLI,
     *  and the CLI's --text comes back the same way. */
    @Test
    fun captionTravelsWithThePicture() {
        val erika = person("erika"); val bernd = person("bernd")
        assertTrue(cli("erna", "register", url, invites.removeFirst(), "erna").contains("Angemeldet"))
        val cid = erika.start(listOf("bernd", "erna"))
        bernd.fetch(); cli("erna", "abholen")
        val bitmap = android.graphics.Bitmap.createBitmap(400, 300, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xFF3C9A5A.toInt()) }
        val raw = java.io.ByteArrayOutputStream().also { bitmap.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
        val (jpeg, preview) = io.github.veritasx1.lichat.core.Pictures.photo(raw)
        erika.sendAttachment(cid, jpeg, "garten.jpg", "image/jpeg", "bild", preview = preview, caption = "  Der Garten im Oktober  ")
        val list = erika.chat(cid).getJSONArray("messages")
        assertEquals("Der Garten im Oktober", list.getJSONObject(list.length() - 1).getString("text"))
        val got = bernd.fetch().filter { it.attachment != null }.single()
        assertEquals("Foto: Der Garten im Oktober", got.text)
        val theirs = bernd.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }
        assertEquals("Der Garten im Oktober", theirs.getString("text"))
        assertTrue(cli("erna", "abholen").contains("Foto: Der Garten im Oktober"))
        val file = File(root, "notiz.txt").apply { writeText("Kohle") }
        cli("erna", "datei", cid, file.absolutePath, "--text", "Einkaufsliste", "für", "Samstag")
        assertEquals(listOf("Datei: Dokument.txt: Einkaufsliste für Samstag"), erika.fetch().filter { it.attachment != null }.map { it.text })          // Ubuntu sends the real name only after having asked
    }

    /** Card 1a682a79: a voice message's real wave goes along (50 bars 0…31), a forged one is dropped, heard is remembered. */
    @Test
    fun voiceWaveAndHeard() {
        val levels = (0 until 230).map { if (it in 80..120) 30000 else 900 }
        val bars = io.github.veritasx1.lichat.Media.wave(levels)
        assertEquals(50, bars.size)
        assertTrue(bars.all { it in 1..31 })
        assertEquals(31, bars.max())
        assertTrue(bars.first() < 10)
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        erika.sendAttachment(cid, byteArrayOf(1, 2, 3), "Sprachnachricht.m4a", "audio/mp4", "sprache", 4.2, wave = bars)
        val got = bernd.fetch().single { it.attachment != null }.attachment!!
        assertEquals(bars, got.getJSONArray("welle").let { w -> (0 until w.length()).map { w.getInt(it) } })
        bernd.markListened(cid, got.getString("id"), 9.9)
        assertTrue(bernd.chat(cid).getJSONArray("messages").let { a -> a.getJSONObject(a.length() - 1) }.getBoolean("angehoert"))
        assertEquals("die mitgeschickte Länge bleibt", 4.2, bernd.chat(cid).getJSONArray("messages").let { a -> a.getJSONObject(a.length() - 1) }.getJSONObject("anhang").getDouble("dauer"), 0.0)
        // without a length (Michelle: CLI file stayed „0:00“): known once played
        erika.sendAttachment(cid, byteArrayOf(5), "ohne.m4a", "audio/mp4", "sprache")
        val plain = bernd.fetch().single { it.attachment != null }.attachment!!
        bernd.markListened(cid, plain.getString("id"), 12.34)
        assertEquals(12.3, bernd.chat(cid).getJSONArray("messages").let { a -> a.getJSONObject(a.length() - 1) }.getJSONObject("anhang").getDouble("dauer"), 0.0)
        // a photo cannot carry a wave, and a voice message only numbers 0…31
        erika.sendAttachment(cid, byteArrayOf(4), "x.m4a", "audio/mp4", "sprache", 1.0, wave = List(300) { 99 })
        val clipped = bernd.fetch().single { it.attachment != null }.attachment!!.getJSONArray("welle")
        assertEquals(io.github.veritasx1.lichat.core.WAVE_MAX, clipped.length())
        assertTrue((0 until clipped.length()).all { clipped.getInt(it) == 31 })
    }

    /** Olaf 10.10.: „Server: unbekannt (404)“ when writing to „erika“ (she is erika.berg) – now a plain sentence with a guess. */
    @Test
    fun unknownNameIsSaidPlainly() {
        File(root, "aw").let { Account.register(it, url, invites.removeFirst(), "erika.berg") { KeyVault.Plain.create(it) } }
        val otto = person("otto")
        otto.chatWith("erika.berg")
        val error = try { otto.start(listOf("erika")); null } catch (e: LiChatException) { e.message }
        assertEquals("„erika“ gibt es auf diesem Server nicht – meinst du erika.berg?", error)
    }

    /** Card 979f9b22: begun text stays with its conversation, also after a restart; never sent anywhere. */
    @Test
    fun draftPerConversation() {
        val erika = person("erika"); val bernd = person("bernd")
        val a = erika.start(listOf("bernd")); val b = erika.start(listOf("bernd"), "Grillabend")
        erika.setDraft(a, "Kommst du mor"); erika.setDraft(b, "Wer bringt")
        val again = Account(File(root, "erika"), KeyVault.Plain.load(File(root, "erika"))!!)
        assertEquals("Kommst du mor", again.draft(a)); assertEquals("Wer bringt", again.draft(b))
        again.setDraft(a, "")
        assertEquals("", again.draft(a))
        // f003/f004: the answer begun stays with the draft; either one marks the chat as „Entwurf“
        assertTrue(again.hasDraft(b)); assertFalse(again.hasDraft(a))
        again.setDraftReply(a, "abc123")
        assertEquals("abc123", Account(File(root, "erika"), KeyVault.Plain.load(File(root, "erika"))!!).draftReply(a))
        assertTrue(again.hasDraft(a))
        again.setDraftReply(a, null)
        assertEquals(null, again.draftReply(a)); assertFalse(again.hasDraft(a))
        bernd.fetch()
        assertTrue(bernd.visibleChats().none { bernd.chat(it).has("entwurf") })
    }

    /** f0-04: photos laid above the input stay with their conversation after a restart – sealed, never in plain on disk. */
    @Test
    fun draftPhotosPerConversation() {
        val erika = person("erika"); person("bernd")
        val a = erika.start(listOf("bernd")); val b = erika.start(listOf("bernd"), "Grillabend")
        val photo = ByteArray(40_000).also { java.util.Random(7).nextBytes(it) }
        val marker = "UNVERSCHLUESSELT-ERKENNBAR".toByteArray()
        erika.setDraftPhotos(a, listOf(Account.DraftPhoto(photo, "Strand.jpg", words = "Ein Strand"), Account.DraftPhoto(marker + photo, "Plan.png", "image/png", secret = true, asFile = true)))
        val again = Account(File(root, "erika"), KeyVault.Plain.load(File(root, "erika"))!!)
        val kept = again.draftPhotos(a)
        assertEquals(listOf("Strand.jpg", "Plan.png"), kept.map { it.name })
        assertEquals(photo.toList(), kept[0].bytes.toList())
        assertTrue(kept[1].secret && kept[1].asFile && !kept[1].once)
        assertEquals("image/png", kept[1].mime); assertEquals(listOf("Ein Strand", ""), kept.map { it.words })
        assertEquals("die andere Unterhaltung hat keine", 0, again.draftPhotos(b).size)
        val onDisk = File(File(root, "erika"), "entwuerfe").walkTopDown().filter { it.isFile }.map { it.readBytes() }.toList()
        assertTrue(onDisk.isNotEmpty())
        assertTrue("nichts im Klartext", onDisk.none { file -> String(file, Charsets.ISO_8859_1).contains("UNVERSCHLUESSELT") || String(file, Charsets.ISO_8859_1).contains("Strand") })
        again.setDraftPhotos(a, emptyList())
        assertEquals(0, again.draftPhotos(a).size)
        again.setDraftPhotos(b, listOf(Account.DraftPhoto(photo)))
        again.deleteChat(b)
        assertEquals("ein gelöschtes Gespräch nimmt seine Fotos mit", 0, again.draftPhotos(b).size)
        again.setDraft(b, "Angefangen")
        again.purge(b)
        assertEquals("endgültig gelöscht: auch der Entwurf", "", again.draft(b))
    }

    /** Michelle 4da136eb: someone taken out of a group stays in „known people“; an unknown name leaves the group as it was. */
    @Test
    fun addPeopleKnownAndUnknown() {
        val erika = person("erika"); val bernd = person("bernd"); val erna = person("erna")
        val cid = erika.start(listOf("bernd", "erna"), "Grillabend")
        bernd.fetch(); erna.fetch()
        erna.send(cid, "Hallo zusammen")
        erika.fetch()
        erika.remove(cid, listOf("erna"))
        assertTrue("erna" in erika.knownPeople())
        val before = erika.chat(cid).getJSONObject("roster").keys().asSequence().toSet()
        val error = try { erika.add(cid, listOf("gibtsnicht")); null } catch (e: LiChatException) { e.message }
        assertEquals("„gibtsnicht“ gibt es auf diesem Server nicht", error)
        assertEquals(before, erika.chat(cid).getJSONObject("roster").keys().asSequence().toSet())
        erika.add(cid, listOf("erna"))
        assertTrue(erika.chat(cid).getJSONObject("roster").has("erna"))
    }

    /** Michelle 1a682a79 (b): playing my own voice message leaves the dot of theirs alone. */
    @Test
    fun playingMineKeepsTheirsUnheard() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        erika.sendAttachment(cid, byteArrayOf(1), "a.m4a", "audio/mp4", "sprache", 11.0)
        bernd.fetch()
        bernd.sendAttachment(cid, byteArrayOf(2), "b.m4a", "audio/mp4", "sprache")
        erika.fetch()
        val all = erika.chat(cid).getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }.filter { it.has("anhang") }
        val mine = all.first { it.optString("from") == "erika" }; val theirs = all.first { it.optString("from") == "bernd" }
        erika.markListened(cid, mine.getJSONObject("anhang").getString("id"), 11.0)
        assertFalse(theirs.optBoolean("angehoert"))
    }

    /** 28.12.: a server set back to an older copy has no key packages – the app notices within a day. */
    @Test
    fun theSupplyFillsUpAgain() {
        val erika = person("erika"); erika.fetch()
        fun left() = erika.server.call("GET", "/v1/key-packages").getInt("da")
        val full = left()
        ProcessBuilder("python3", "-c", "import sqlite3, sys; c = sqlite3.connect(sys.argv[1], timeout=20); c.execute('DELETE FROM key_packages'); c.commit()",
            File(root, "server/lichat.db").absolutePath).start().waitFor()
        erika.fetch(); assertEquals("nicht bei jedem Abholen", 0, left())
        erika.supplyAsked = 0; erika.fetch()
        assertEquals(full, left())
        val bernd = person("bernd")
        bernd.send(bernd.start(listOf("erika")), "Hallo")
        assertTrue(erika.fetch().any { it.text == "Hallo" })
    }

    /** 3f187e40: only whoever runs the server invites – the others are told who, and an expired invitation says so. */
    @Test
    fun onlyTheOperatorInvites() {
        val operator = invites.last(); val erika = person("erika")
        val max = File(root, "max").let { Account.register(it, url, operator, "max") { KeyVault.Plain.create(it) } }
        assertTrue(erika.inviting.may)                      // nothing asked yet
        assertTrue(erika.askInviting().let { it.may && !it.mine && !it.onlyOperators })
        val code = erika.newInvite().first
        assertEquals("nur für den Betreiber", 0, erika.askInviting().open)
        assertTrue(max.askInviting().let { it.mine && it.open == 1 })
        assertThrows(LiChatException::class.java) { erika.setInviting(true) }
        assertTrue(max.setInviting(true).let { it.onlyOperators && it.may && it.open == 0 })
        assertEquals(listOf("max"), erika.askInviting().operators)
        assertFalse(Account(erika.folder, KeyVault.Plain.load(erika.folder)!!).inviting.may)
        assertEquals("Auf diesem Server lädt nur der Betreiber ein.", assertThrows(LiChatException::class.java) { erika.newInvite() }.message)
        assertThrows(LiChatException::class.java) { File(root, "x").let { Account.register(it, url, code, "xaver") { KeyVault.Plain.create(it) } } }
        max.newInvite()
        assertTrue(max.setInviting(false).may); erika.newInvite()
    }

    /** 28.12.: whatever recorded it, what arrives says nothing about the phone or the time – for every kind that is an MP4. */
    @Test
    fun recordingsSayNothingAboutThePhone() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd")); bernd.fetch()
        val file = File(root, "aufnahme.m4a")
        ProcessBuilder("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=1", "-c:a", "aac", "-metadata", "com.android.model=moto g84 5G",
            "-metadata", "com.android.manufacturer=motorola", "-metadata", "creation_time=2026-12-28T06:21:30Z", "-movflags", "+use_metadata_tags", file.absolutePath).start().waitFor()
        val raw = file.readBytes()
        assertTrue(String(raw, Charsets.ISO_8859_1).contains("motorola"))
        for ((mime, kind) in listOf("audio/mp4" to "sprache", "audio/mp4" to "datei", "video/mp4" to "video", "video/mp4" to "datei")) {
            erika.sendAttachment(cid, raw, "x", mime, kind, 1.0)
            bernd.fetch()
            val got = bernd.openAttachment(bernd.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }.getJSONObject("anhang"))
            val text = String(got, Charsets.ISO_8859_1)
            assertFalse("$kind: Modell", text.contains("moto"))
            for (type in listOf("mvhd", "tkhd", "mdhd")) assertEquals("$kind: $type", 0L, java.nio.ByteBuffer.wrap(got, text.indexOf(type) + 8, 8).long)
        }
        assertThrows(LiChatException::class.java) { erika.sendAttachment(cid, raw.copyOf(raw.size - 9), "x", "audio/mp4", "sprache", 1.0) }     // broken: rather not at all
    }

    /** Olaf 10.10.: invite by QR code – the code brings server and invitation, the new person only chooses a name and lands
     *  in the conversation with whoever invited them. Both link forms are read. */
    @Test
    fun inviteByQrCode() {
        val erika = person("erika")
        val (code, link) = erika.newInvite()
        // the link names the server's public address – the test server itself is local
        assertEquals(code, Account.parseInviteUri(link)?.second)
        assertEquals("https://exampleserver.lisoftware.de" to "ABCD-EFGH", Account.parseInviteUri("lichat://einladung?server=https%3A%2F%2Fexampleserver.lisoftware.de&code=abcd-efgh"))
        assertNull(Account.parseInviteUri("lichat://kontakt?name=erika"))
        // f5bb8c36: the whole message copied, as LiChat itself sends it
        val page = "https://chat.example/e/ABCD-EFGH"; val meant = "https://chat.example" to "ABCD-EFGH"
        for (said in listOf("Komm zu LiChat: $page", "Hallo Erika,\n$page\n\nBis bald!", "Hier (siehe $page).", "„$page“ gilt sieben Tage", "$page und noch einmal $page",
            "Nimm lichat://einladung?server=https%3A%2F%2Fchat.example&code=abcd-efgh bitte")) assertEquals(said, meant, Account.parseInviteUri(said))
        for (said in listOf("Komm zu LiChat", "$page oder https://andere.example/e/ABCD-EFGH", "ABCD EFGH")) assertNull(said, Account.parseInviteUri(said))
        val invite = Account.parseInviteUri(link)!!.second
        val erna = File(root, "erna").let { Account.register(it, url, invite, "tante.erna") { KeyVault.Plain.create(it) } }
        assertEquals("erika", erna.invitedBy)
        erna.addContact("erika")
        val cid = erna.chatWith("erika")
        erna.send(cid, "Hallo, ich bin jetzt auch hier!")
        assertTrue(erika.fetch().any { it.text == "Hallo, ich bin jetzt auch hier!" })
    }

    /** Card 89aae55d (Olaf 10.10.): a scanned QR code leads straight into the conversation – phone and Ubuntu compute the same
     *  fingerprint, so codes work both ways; a wrong fingerprint is refused; a PIN works too; known people are offered. */
    @Test
    fun contactByQrAndPin() {
        val erika = person("erika"); val bernd = person("bernd")
        assertTrue(cli("erna", "register", url, invites.removeFirst(), "erna").contains("Angemeldet"))
        // Ubuntu's code scanned on the phone: verified, a new conversation, the same one on a second scan
        val ernaLink = cli("erna", "kontakt").lines().last { it.startsWith("lichat://kontakt") }
        assertEquals("erna", erika.addContactLink(ernaLink))
        val cid = erika.chatWith("erna")
        assertEquals(listOf("erna"), erika.others(cid))
        assertEquals(cid, erika.chatWith("erna"))
        assertTrue(erika.profiles.getJSONObject("kontakte").getJSONObject("erna").getBoolean("verifiziert"))
        // the phone's code pasted in Ubuntu: the fingerprint is compared all the same, but a pasted link proves nothing (3f182326)
        val pasted = cli("erna", "kontakt-hinzufuegen", erika.contactLink())
        assertTrue(pasted, pasted.contains("erika hinzugefügt") && !pasted.contains("verifiziert"))
        val refused = cli("erna", "kontakt-hinzufuegen", erika.contactLink().replace(Regex("(fp|konto)=[0-9a-f]+"), "$1=" + "0".repeat(32)))
        assertTrue(refused, refused.contains("passt nicht") && !refused.contains("hinzugefügt"))
        // a code with a wrong fingerprint is refused
        val forged = ernaLink.replace(Regex("fp=[0-9a-f]+"), "fp=" + "0".repeat(32))
        try { erika.addContactLink(forged); throw AssertionError("muss scheitern") } catch (e: LiChatException) { assertTrue(e.message!!.contains("passt nicht")) }
        try { erika.addContactLink(erika.contactLink()); throw AssertionError("muss scheitern") } catch (e: LiChatException) { }
        // a PIN: bernd adds erika without typing her name
        val pin = erika.newPin()
        assertEquals("erika", bernd.redeemPin(pin))
        assertEquals(listOf("erika"), bernd.knownPeople())
        assertEquals(listOf("erna"), erika.knownPeople())
    }

    /** Card 47363330: Bernd's contact, passed on by Erika to Erna – never verified, checked against keys Erika knows herself, read
     *  by Ubuntu as well, also as sound. */
    @Test
    fun passingOnAContact() {
        val erika = person("erika"); val bernd = person("bernd"); val erna = person("erna")
        try { erika.contactLink("bernd"); throw AssertionError("ohne Gespräch kein Schlüssel") } catch (e: LiChatException) { assertTrue(e.message!!.contains("noch nicht")) }
        erika.chatWith("bernd")
        val link = erika.contactLink("bernd")
        assertTrue(link, link.contains("name=bernd&weiter=") && !link.contains("fp="))
        assertEquals(bernd.contactLink().substringAfter("fp="), link.substringAfter("weiter="))
        assertTrue(Account.passedOn(link)); assertFalse(Account.passedOn(bernd.contactLink()))
        fun verified(a: Account) = a.profiles.getJSONObject("kontakte").getJSONObject("bernd").getBoolean("verifiziert")
        assertEquals("bernd", erna.addContactLink(link))          // scanned like a real code – and still not verified
        assertFalse(verified(erna))
        for (bad in listOf(link.replace(Regex("weiter=.*"), "weiter=" + "0".repeat(32)), bernd.contactLink() + "&weiter=" + "0".repeat(32)))
            try { erna.addContactLink(bad); throw AssertionError("muss scheitern") } catch (e: LiChatException) { assertTrue(e.message!!.contains("geteilten")) }
        assertEquals(bernd.contactLink(), hearHere(Ton.sound(link)).single().link)
        assertEquals("bernd", contactName(link)); assertNull(contactName("Hier: $link")); assertNull(contactName("lichat://kontakt?name=a b"))
        val script = "import sys; sys.path.insert(0, sys.argv[1]); from lichat.account import Account; p = Account.parse_link(sys.argv[2]); print(p['name'], p['weiter'], p['fp'])"
        val said = ProcessBuilder("python3", "-c", script, File(repo, "linux").absolutePath, link).redirectErrorStream(true).start().inputStream.bufferedReader().readText().trim()
        assertEquals("bernd True " + link.substringAfter("weiter="), said)
        erna.addContactLink(bernd.contactLink()); assertTrue(verified(erna))
        erna.addContactLink(link); assertTrue("einmal geprüft bleibt geprüft", verified(erna))
    }

    private fun hearHere(pcm: ByteArray): List<Ton.Heard> = uniffi.lichat_core.TonEmpfaenger().use { ear ->
        (ByteArray(20000) + pcm + ByteArray(96000)).toList().chunked(9600).mapNotNull { ear.hoeren(it.toByteArray())?.let(Ton::heard) }
    }

    /** Card 327fac86: every link comes back out of its sound, here and in the Ubuntu app; what was only heard never counts as
     *  verified; a played invitation tells its maker who came. */
    @Test
    fun linksAsSound() {
        val erika = person("erika"); val bernd = person("bernd")
        val (code, invitation) = erika.soundInvite()
        assertNull(erika.inviteUsedBy(code))
        val contact = erika.contactLink()
        val script = "import sys; sys.path.insert(0, sys.argv[1]); from lichat import lichat_core; from lichat.account import Account; " +
            "p = bytes(20000) + sys.stdin.buffer.read() + bytes(96000); e = lichat_core.TonEmpfaenger(); " +
            "print([Account.heard_link(h) for i in range(0, len(p), 9600) if (h := e.hoeren(p[i:i + 9600]))][0])"
        for ((kind, link) in listOf("einladung" to invitation, "kontakt" to contact, "koppeln" to Account.linkUri(url, "ABCD-EF23"))) {
            val pcm = Ton.sound(link)
            val heard = hearHere(pcm)
            assertEquals(listOf(kind to link), heard.map { it.kind to it.link })
            assertEquals(url, heard[0].server)
            val ubuntu = ProcessBuilder("python3", "-c", script, File(repo, "linux").absolutePath).redirectErrorStream(true).start()
            ubuntu.outputStream.use { it.write(pcm) }
            assertEquals(link, ubuntu.inputStream.bufferedReader().readText().trim())
        }
        for (bad in listOf("https://example.org", "lichat://koppeln?code=ABCD-EF23", "lichat://kontakt?name=erika&fp=00"))
            try { Ton.sound(bad); throw AssertionError("muss scheitern: $bad") } catch (e: LiChatException) { }
        assertEquals("erika", bernd.addContactLink(contact, seen = false))
        assertFalse(bernd.profiles.getJSONObject("kontakte").getJSONObject("erika").getBoolean("verifiziert"))
        try { bernd.addContactLink(contact.replace(Regex("fp=[0-9a-f]+"), "fp=" + "0".repeat(32)), seen = false); throw AssertionError("muss scheitern") }
        catch (e: LiChatException) { assertTrue(e.message!!.contains("zum Ton")) }
        bernd.addContactLink(contact)
        bernd.addContactLink(contact, seen = false)
        assertTrue("einmal geprüft bleibt geprüft", bernd.profiles.getJSONObject("kontakte").getJSONObject("erika").getBoolean("verifiziert"))
        val frieda = File(root, "frieda").let { Account.register(it, url, code, "frieda.mustermann") { KeyVault.Plain.create(it) } }
        assertEquals("erika", frieda.invitedBy)
        assertEquals("frieda.mustermann", erika.inviteUsedBy(code))
    }

    /** Card 5749ebd0: four photos picked together arrive as one album on a phone and in the CLI, in order, the caption
     *  on the last; the transcript draws them in one row (the last one). */
    @Test
    fun albumStaysTogether() {
        val erika = person("erika"); val bernd = person("bernd")
        assertTrue(cli("erna", "register", url, invites.removeFirst(), "erna").contains("Angemeldet"))
        val cid = erika.start(listOf("bernd", "erna"))
        bernd.fetch(); cli("erna", "abholen")
        val part = erika.newAlbum(4)
        val laid = (1..4).map { nr ->
            val bitmap = android.graphics.Bitmap.createBitmap(400, 300, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xFF000000.toInt() + nr * 0x303030) }
            val raw = java.io.ByteArrayOutputStream().also { bitmap.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
            val (jpeg, preview) = io.github.veritasx1.lichat.core.Pictures.photo(raw)
            erika.sendAttachment(cid, jpeg, "$nr.jpg", "image/jpeg", "bild", preview = preview, caption = if (nr == 4) "Herbst" else "", album = part(nr), defer = true)
        }
        assertTrue(laid.all { it.optString("status") == "wartet" })
        laid.forEach { erika.sendQueued(cid, it) }
        bernd.fetch()
        val theirs = bernd.chat(cid).getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }.filter { it.has("anhang") }
        assertEquals(listOf(1, 2, 3, 4), theirs.map { it.getJSONObject("album").getInt("nr") })
        val runs = io.github.veritasx1.lichat.ui.albumRuns(bernd.chat(cid).getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it) } })
        assertEquals(setOf(theirs.last().optString("mid")), runs.leaders.keys)
        assertEquals(3, runs.hidden.size)
        assertEquals("Herbst", theirs.last().getString("text"))
        val script = """
import sys
sys.path.insert(0, "${File(repo, "linux").absolutePath}")
from lichat.account import Account, default_folder
a = Account(default_folder("erna"))
a.fetch()
print([m["album"]["nr"] for m in a.chats["$cid"]["messages"] if m.get("album")])
"""
        val process = ProcessBuilder("python3", "-c", script).redirectErrorStream(true)
            .apply { environment()["XDG_DATA_HOME"] = File(root, "cli").absolutePath }.start()
        assertTrue(process.inputStream.bufferedReader().readText().contains("[1, 2, 3, 4]"))
    }

    /** Card cf647f61: the bubble is there before the upload; a failed upload stays „Nicht gesendet“ and goes up again on a
     *  retry (once at the other end); the ring fills to 100 %; a cancelled upload takes bubble and outbox bytes with it. */
    @Test
    fun uploadBubbleProgressRetryCancel() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        val data = ByteArray(300_000).also { java.util.Random(3).nextBytes(it) }
        val list = erika.chat(cid).getJSONArray("messages")
        fun last() = list.getJSONObject(list.length() - 1)
        val outbox = File(File(root, "erika"), "anhaenge")
        // 1. upload fails: the bubble stays, with its bytes in the outbox
        val token = erika.server.token
        erika.server.token = "falsch"
        try { erika.sendAttachment(cid, data, "Plan.pdf", "application/pdf", "datei"); throw AssertionError("muss scheitern") } catch (e: LiChatException) { }
        assertEquals("fehler", erika.tick(cid, last()).first)
        assertTrue(last().getJSONObject("anhang").getString("id").startsWith(io.github.veritasx1.lichat.core.OUTBOX))
        assertEquals(1, outbox.list()!!.count { it.startsWith(io.github.veritasx1.lichat.core.OUTBOX) })
        // 2. retry: up, delivered once, the outbox empty, the ring went to 100 %
        erika.server.token = token
        val shares = mutableListOf<Float>()
        val mid = last().getString("mid")
        erika.retry(cid, mid) { erika.uploads[mid]?.let { shares.add(it) } }
        assertEquals("gesendet", erika.tick(cid, last()).first)
        assertFalse(last().getJSONObject("anhang").getString("id").startsWith(io.github.veritasx1.lichat.core.OUTBOX))
        assertEquals(0, outbox.list()!!.count { it.startsWith(io.github.veritasx1.lichat.core.OUTBOX) })
        assertEquals(1f, shares.last(), 0f)
        assertTrue("mehrere Schritte", shares.size >= 3)
        val got = bernd.fetch().filter { it.kind == News.Kind.Text }
        assertEquals(1, got.size)
        assertEquals(data.toList(), bernd.openAttachment(got[0].attachment!!).toList())
        assertEquals(0, erika.uploads.size)
        // 3. cancelled as soon as it starts: bubble and bytes gone, nothing at the other end
        val before = list.length()
        val answer = erika.sendAttachment(cid, data, "Zweiter.pdf", "application/pdf", "datei",
            changed = { erika.uploads.keys.forEach { erika.cancelUpload(it) } })
        assertEquals(0, answer.length())
        assertEquals(before, list.length())
        assertEquals(0, outbox.list()!!.count { it.startsWith(io.github.veritasx1.lichat.core.OUTBOX) })
        assertTrue(bernd.fetch().none { it.kind == News.Kind.Text })
    }

    /** Olaf 10.10.: a photo going up holds up nothing – a text sent meanwhile shows at once and arrives first. */
    @Test
    fun textGoesWhileAPhotoGoesUp() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        val going = java.util.concurrent.CountDownLatch(1); val goOn = java.util.concurrent.CountDownLatch(1)
        val data = ByteArray(50_000).also { java.util.Random(5).nextBytes(it) }
        val upload = Thread {
            erika.sendAttachment(cid, data, "Plan.pdf", "application/pdf", "datei",
                changed = { if (erika.uploads.isNotEmpty() && going.count > 0) { going.countDown(); goOn.await(10, java.util.concurrent.TimeUnit.SECONDS) } })
        }.also { it.start() }
        assertTrue(going.await(10, java.util.concurrent.TimeUnit.SECONDS))
        val shown = mutableListOf<String>()
        val list = erika.chat(cid).getJSONArray("messages")
        erika.onChange = { shown.add(list.getJSONObject(list.length() - 1).optString("text")) }
        erika.send(cid, "Schon unterwegs")
        assertEquals("die Blase ist da, bevor sie rausgeht", "Schon unterwegs", shown.first())
        assertEquals(listOf("Schon unterwegs"), bernd.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
        goOn.countDown()
        upload.join(10_000)
        assertEquals(1, bernd.fetch().count { it.attachment != null })
    }

    /** f021: „lautlos“ arrives as such; f020: planned stays here until due, then goes – a deleted one never, „jetzt“ at once. */
    @Test
    fun silentAndPlanned() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        erika.send(cid, "Psst", silent = true)
        val got = bernd.fetch().filter { it.kind == News.Kind.Text }
        assertEquals(listOf("Psst" to true), got.map { it.text to it.silent })
        val now = System.currentTimeMillis() / 1000
        erika.send(cid, "Guten Morgen!", later = now + 3600)
        val gone = erika.send(cid, "Doch nicht", later = now + 3600)
        val soon = erika.send(cid, "Gleich", later = now + 7200)
        erika.deleteMessage(cid, gone.getString("mid"))
        assertEquals(now + 3600, erika.nextPlanned())
        assertEquals("geplant", erika.tick(cid, erika.findMessage(cid, soon.getString("mid"))!!).first)
        assertEquals(0, erika.sendDue(now + 60))
        assertTrue(bernd.fetch().none { it.kind == News.Kind.Text })
        erika.send(cid, "Zwischendurch")
        bernd.fetch()
        assertEquals(1, erika.sendDue(now + 3601))
        assertEquals(listOf("Guten Morgen!"), bernd.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
        erika.chat(cid).getJSONArray("messages").let { assertEquals("wo sie losging", "Guten Morgen!", it.getJSONObject(it.length() - 1).optString("text")) }
        erika.sendPlannedNow(cid, soon.getString("mid"))
        assertEquals(listOf("Gleich"), bernd.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
        assertEquals(0, erika.sendDue(now + 99_999))
        assertEquals(null, erika.nextPlanned())
        try { erika.send(cid, "Zu spät", later = now - 10); throw AssertionError("muss scheitern") } catch (e: LiChatException) { }
    }

    /** 7bfb0191: sent or planned and ended at once – the text is not still there as a draft; newer typing stays. */
    @Test
    fun draftGoesWithTheMessage() {
        val erika = person("erika"); person("bernd")
        val cid = erika.start(listOf("bernd"))
        for (later in listOf(null, System.currentTimeMillis() / 1000 + 3600)) {
            erika.setDraft(cid, "Bringst du Se")                        // the last letters not kept yet
            var seen: String? = null
            erika.onChange = { if (seen == null) seen = Account(File(root, "erika"), KeyVault.Plain.load(File(root, "erika"))!!).draft(cid) }       // ended before it went out
            erika.send(cid, "Bringst du Senf mit?", later = later, begun = "Bringst du Se")
            erika.onChange = {}
            assertEquals("", seen)
        }
        erika.setDraft(cid, "Schon das Nächste")
        erika.send(cid, "Bis dann", begun = "Bis da")
        assertEquals("Schon das Nächste", erika.draft(cid))
    }

    /** f012–f014: an effect travels with the message, an unknown one is dropped; Tinte stays covered in list and notification. */
    @Test
    fun effects() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        erika.send(cid, "Alles Gute!", effect = "konfetti")
        erika.send(cid, "Geheim", effect = "tinte")
        erika.send(cid, "Nix", effect = "rakete")
        val got = bernd.fetch().filter { it.kind == News.Kind.Text }
        assertEquals(listOf("Alles Gute!", "Verdeckte Nachricht", "Nix"), got.map { it.text })
        val list = bernd.chat(cid).getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }
        assertEquals(listOf("konfetti", "tinte", ""), list.takeLast(3).map { it.optString("effekt") })
        assertEquals("Verdeckte Nachricht", io.github.veritasx1.lichat.core.describe(list.last { it.optString("effekt") == "tinte" }))
    }

    /** f076: asked, chosen, ended – and everybody counts the same, over the real server. */
    @Test
    fun polls() {
        val erika = person("erika"); val max = person("max"); val jo = person("jo")
        val group = erika.start(listOf("max", "jo"), "Grillabend")
        max.fetch(); jo.fetch()
        val mid = erika.sendPoll(group, " Wann? ", listOf("Freitag", "Samstag ", ""), false).let { erika.chat(group).getJSONArray("messages").let { a -> a.getJSONObject(a.length() - 1).getString("mid") } }
        assertEquals(listOf("Umfrage: Wann?"), max.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
        jo.fetch()
        max.vote(group, mid, listOf(0)); max.vote(group, mid, listOf(1)); jo.vote(group, mid, listOf(1)); erika.vote(group, mid, listOf(0))
        val everyone = listOf(erika, max, jo)
        everyone.forEach { it.fetch() }
        fun counted() = everyone.map { Umfrage.result(it.findMessage(group, mid)!!) }.toSet()
        assertEquals(setOf(mapOf("erika" to listOf(0), "max" to listOf(1), "jo" to listOf(1))), counted())
        for (bad in listOf(listOf(0, 1), listOf(2))) try { max.vote(group, mid, bad); throw AssertionError("muss scheitern") } catch (e: LiChatException) { }
        try { max.endPoll(group, mid); throw AssertionError("nicht seine") } catch (e: LiChatException) { }
        max.groupMessage(group, Umfrage.end(max.findMessage(group, mid)!!, System.currentTimeMillis() / 1000), null)          // a changed LiChat
        assertFalse(erika.canEdit(erika.findMessage(group, mid)!!))
        erika.fetch(); jo.fetch()
        assertFalse(Umfrage.ended(erika.findMessage(group, mid)!!))
        // forwarded: asked anew, nobody has chosen
        val alone = max.start(listOf("jo")); max.forward(group, mid, alone); jo.fetch()
        val copy = jo.chat(alone).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }
        assertTrue(copy.has("umfrage") && copy.optBoolean("weitergeleitet") && !copy.has("stimmen"))
        assertEquals("max", copy.getString("from"))
        // no way to the server: my vote stays and goes out later (41729119)
        val dead = jo.findMessage(group, mid)!!
        server.destroy(); server.waitFor()
        try { jo.vote(group, mid, listOf(0)); throw AssertionError("muss scheitern") } catch (e: LiChatException) { }
        assertEquals(listOf(0), Umfrage.result(dead)["jo"])
    }

    @Test
    fun aPollEndsAndIsCalledBack() {
        val erika = person("erika"); val max = person("max")
        val cid = erika.start(listOf("max")); max.fetch()
        fun last(a: Account) = a.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }
        erika.sendPoll(cid, "Pizza?", listOf("Ja", "Nein"), true); max.fetch()
        val mid = last(erika).getString("mid")
        max.vote(cid, mid, listOf(0, 1)); erika.fetch(); erika.endPoll(cid, mid); max.fetch()
        assertTrue(Umfrage.ended(max.findMessage(cid, mid)!!))
        assertEquals(mapOf("max" to listOf(0, 1)), Umfrage.result(max.findMessage(cid, mid)!!))
        try { max.vote(cid, mid, listOf(0)); throw AssertionError("beendet") } catch (e: LiChatException) { }
        assertEquals("over a restart", mapOf("max" to listOf(0, 1)), Umfrage.result(Account(max.folder, KeyVault.Plain.load(max.folder)!!).findMessage(cid, mid)!!))
        erika.unsend(cid, mid); max.fetch()
        for (a in listOf(erika, max)) for (key in listOf("umfrage", "stimmen", "umfrage_ende")) assertFalse(key, a.findMessage(cid, mid)!!.has(key))
        // blocked: not shown to me, but the others see the vote in the end – or they would notice
        erika.sendPoll(cid, "Noch eine?", listOf("Ja", "Nein"), false); max.fetch()
        val second = last(erika).getString("mid")
        erika.block("max"); max.vote(cid, second, listOf(0)); erika.fetch()
        assertTrue(erika.pollResult(erika.findMessage(cid, second)!!).isEmpty())
        erika.endPoll(cid, second); max.fetch()
        assertEquals(mapOf("max" to listOf(0)), max.pollResult(max.findMessage(cid, second)!!))
        // a vote that is here before its poll (from a third server) waits for it
        erika.block("max", false)
        val early = "ab".repeat(8); val now = System.currentTimeMillis() / 1000
        max.groupMessage(cid, JSONObject().put("t", "stimme").put("mid", early).put("wahl", org.json.JSONArray("[1]")).put("at", now), null); erika.fetch()
        assertTrue(erika.chat(cid).has("umfrage_frueh"))
        val poll = JSONObject().put("frage", "Früh?").put("antworten", org.json.JSONArray(listOf("Ja", "Nein"))).put("mehrfach", false)
        max.groupMessage(cid, JSONObject().put("t", "text").put("mid", early).put("text", Umfrage.text(poll)).put("umfrage", poll).put("at", now), null); erika.fetch()
        assertEquals(mapOf("max" to listOf(1)), erika.pollResult(erika.findMessage(cid, early)!!)); assertFalse(erika.chat(cid).has("umfrage_frueh"))
    }

    /** 1ede65eb: whatever stands behind „Server:“ in the question is an address, not a sentence. */
    @Test
    fun aLinkNamesAServerAndACode() {
        val cases = JSONObject(File("../../shared/links/faelle.json").readText()).getJSONArray("faelle"); assertTrue(cases.length() > 20)
        for (i in 0 until cases.length()) cases.getJSONObject(i).let { c ->
            val link = c.getString("link").replace("<LANG>", "a".repeat(3000)); val name = c.getString("name"); val wanted = c.optJSONObject("ist")
            val found = Account.parseInviteUri(link)?.let { mapOf("art" to "einladung", "server" to it.first, "code" to it.second) }
                ?: Account.parseLinkUri(link)?.let { mapOf("art" to "koppeln", "server" to it.first, "code" to it.second) }
                ?: Account.parseContactUri(link)?.let { mapOf("art" to "kontakt", "server" to it.first, "name" to it.second) }
            if (wanted == null) { assertNull(name, found); assertTrue(name, io.github.veritasx1.lichat.core.WaitingLink.broken(link)) }
            else for (k in wanted.keys()) assertEquals("$name: $k", wanted.getString(k), found?.get(k))
        }
        for (bad in listOf("lichat://einladung?code=%zz", "lichat://koppeln?code=%zz&server=https://x")) { assertNull(Account.parseInviteUri(bad)); assertNull(Account.parseLinkUri(bad)) }
        fun heard(kind: Int, server: String, text: String) = Ton.heard(uniffi.lichat_core.TonLink(kind.toUByte(), server, text, ByteArray(16)))
        for (bad in listOf(heard(2, "Ruf uns an", "erika"), heard(1, "https://chat.example", "Ruf uns an"))) assertEquals("", bad.kind + bad.server + bad.text + bad.link)
        assertEquals("erika", heard(2, "https://chat.example", "erika").text)
    }

    /** 1ede65eb: a contact link takes only names. */
    @Test
    fun onlyANameInAContactLink() {
        fun name(n: String) = Account.parseContactUri("lichat://kontakt?name=" + java.net.URLEncoder.encode(n, "UTF-8") + "&server=https%3A%2F%2Flichat.example.org&fp=ab")?.second
        for (good in listOf("erika", "erika.mustermann", "max@lichat.example.org", "max@127.0.0.1:8090")) assertEquals(good, name(good))
        for (bad in listOf("", "a", "Dein Account läuft ab.\nTippe auf Hinzufügen", "erika mustermann", "x".repeat(3000), "erika@", "erika\u202Eakire", "erika@a b")) assertEquals(bad, null, name(bad))
        assertEquals(null, Account.parseContactUri("lichat://kontakt?name=%zz"))
    }

    /** Mutual: with mine off nobody's reading is kept here, or it would all be told once I switch them on. */
    @Test
    fun readWhileMineWereOff() {
        val erika = person("erika"); val max = person("bernd"); val cid = erika.start(listOf("bernd")); max.fetch(); max.readReceipts = true; erika.readReceipts = false
        fun asked(text: String): JSONObject { erika.send(cid, text); max.fetch(); max.markRead(cid); erika.fetch(); return last(erika, cid) }
        val off = asked("eins"); assertFalse(off.has("gelesen")); assertTrue(off.getJSONObject("zugestellt").has("bernd")); erika.readReceipts = true; assertEquals("zugestellt", erika.tick(cid, off).first)
        assertTrue(asked("zwei").getJSONObject("gelesen").has("bernd"))
    }

    /** 80fabe7c: switched on, for all or for one conversation, here or on another device – what was read before stays untold. */
    @Test
    fun readWithoutReceiptsIsNeverToldLater() {
        for (switch in listOf("alle", "gespraech", "geraet")) {
            val erika = person("erika-$switch"); val max = person("max-$switch"); erika.readReceipts = true
            val cid = erika.start(listOf(max.username)); max.fetch()
            erika.send(cid, "Gelesen mit aus"); max.fetch(); max.markRead(cid); erika.send(cid, "Noch nicht gelesen"); max.fetch()
            when (switch) {
                "alle" -> max.readReceipts = true
                "gespraech" -> max.setReceiptsFor(cid, true)
                else -> { val tablet = link(max); tablet.fetch(); max.fetch(); tablet.fetch(); tablet.readReceipts = true; max.fetch(); assertTrue(max.readReceipts) }
            }
            max.markRead(cid); erika.fetch()
            val all = erika.chat(cid).getJSONArray("messages"); fun find(text: String) = (0 until all.length()).map { all.getJSONObject(it) }.first { it.optString("text") == text }
            val old = find("Gelesen mit aus"); val new = find("Noch nicht gelesen")
            assertFalse(switch, old.has("gelesen")); assertEquals(switch, "gelesen", erika.tick(cid, new).first)
        }
    }

    /** Card 49bec05f: forward (attachments sent anew), protect, pin for everyone, star only here, info, private reply. */
    @Test
    fun messageActions() {
        val erika = person("erika"); val bernd = person("bernd"); val erna = person("erna")
        val group = erika.start(listOf("bernd", "erna"), "Grillabend")
        val alone = erika.start(listOf("erna"))
        bernd.fetch(); erna.fetch()
        bernd.send(group, "Ich bring Senf mit")
        bernd.fileNames = true; erna.fileNames = true; erika.fileNames = true
        bernd.sendAttachment(group, "Kohle 3 kg".toByteArray(), "Liste.txt", "text/plain", "datei", caption = "Einkauf")
        erika.fetch()
        val list = erika.chat(group).getJSONArray("messages")
        val text = list.getJSONObject(list.length() - 2); val file = list.getJSONObject(list.length() - 1)
        erika.forward(group, text.getString("mid"), alone)
        erika.forward(group, file.getString("mid"), alone)
        assertEquals(listOf("Ich bring Senf mit", "Datei: Liste.txt: Einkauf"), erna.fetch().filter { it.chat == alone && it.kind == News.Kind.Text }.map { it.text })
        val got = erna.chat(alone).getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it) }.takeLast(2) }
        assertTrue(got.all { it.optBoolean("weitergeleitet") })
        assertTrue("neu hochgeladen", got[1].getJSONObject("anhang").getString("id") != file.getJSONObject("anhang").getString("id"))
        assertEquals("Kohle 3 kg", String(erna.openAttachment(got[1].getJSONObject("anhang"))))
        // a secret picture stays one for whoever gets it next (Michelle 27.12.: it arrived open)
        for (hidden in listOf(true, false)) bernd.sendAttachment(group, byteArrayOf(1, 2, 3), "IMG.jpg", "image/jpeg", "bild", preview = byteArrayOf(4), secret = hidden)
        erika.fetch()
        for (i in 2 downTo 1) erika.forward(group, list.getJSONObject(list.length() - i).getString("mid"), alone)
        erna.fetch()
        assertEquals(listOf(true, false), erna.chat(alone).getJSONArray("messages").let { a -> (a.length() - 2 until a.length()).map { a.getJSONObject(it).getJSONObject("anhang").optBoolean("geheim") } })
        bernd.setProtected(group, true)
        bernd.send(group, "Nur für euch")
        erika.fetch()
        val secret = list.getJSONObject(list.length() - 1)
        assertTrue(secret.optBoolean("schutz")); assertFalse(erika.canForward(secret))
        try { erika.forward(group, secret.getString("mid"), alone); throw AssertionError("muss scheitern") } catch (e: LiChatException) { }
        erika.pinMessage(group, text.getString("mid"))
        bernd.fetch()
        assertEquals("Ich bring Senf mit", bernd.pinnedMessage(group)?.optString("text"))
        erika.pinMessage(group, null)
        bernd.fetch()
        assertEquals(null, bernd.pinnedMessage(group))
        erika.star(group, text.getString("mid"))
        assertEquals(listOf("Ich bring Senf mit"), erika.starred().map { it.second.optString("text") })
        erika.star(group, text.getString("mid"), false)
        assertTrue(erika.starred().isEmpty())
        erika.send(group, "Wer bringt Bier?")
        val mine = list.getJSONObject(list.length() - 1)
        bernd.fetch(); erna.fetch(); erika.fetch()
        assertEquals(listOf("bernd", "erna"), erika.messageInfo(group, mine.getString("mid")).filter { it.second != null }.map { it.first }.sorted())
        val private = erna.chatWith("bernd")
        erna.send(private, "Senf? Echt jetzt?", quote = JSONObject().put("from", "bernd").put("text", "Ich bring Senf mit").put("gruppe", "Grillabend"))
        bernd.fetch()
        val quoted = bernd.chat(private).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }.getJSONObject("antwort")
        assertEquals("Grillabend", quoted.optString("gruppe")); assertEquals("Ich bring Senf mit", quoted.optString("text"))
    }

    /** Card 8e7a493b: no way to the server – a plain sentence, never address and port on the screen; the cause only as detail. */
    @Test
    fun unreachablePlainSentence() {
        val error = try { Server("http://127.0.0.1:9").call("GET", "/v1/health"); null } catch (e: LiChatException) { e }
        assertEquals("Keine Verbindung zum Server. LiChat versucht es gleich wieder.", error?.message)
        assertTrue(error?.detail.orEmpty().contains("Exception"))
    }

    /** Card 72c8a716: what failed during an outage goes out by itself when the connection is back, in order – not older than a day. */
    @Test
    fun resendAfterOutage() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        val token = erika.server.token
        erika.server.token = "falsch"
        for (text in listOf("Alt", "Eins", "Zwei")) try { erika.send(cid, text); throw AssertionError("muss scheitern") } catch (e: LiChatException) { }
        val list = erika.chat(cid).getJSONArray("messages")
        val all = (0 until list.length()).map { list.getJSONObject(it) }
        all.first { it.optString("text") == "Alt" }.put("at", System.currentTimeMillis() / 1000 - RESEND_S - 60)
        assertEquals("Server weg: nichts geht", 0, erika.resendFailed())
        erika.server.token = token
        assertEquals(2, erika.resendFailed())
        assertEquals(listOf("Eins", "Zwei"), bernd.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
        assertEquals(listOf("fehler", "gesendet", "gesendet"), all.map { erika.tick(cid, it).first }.takeLast(3))
        assertEquals("schon gesendet: nichts doppelt", 0, erika.resendFailed())
    }

    /** Only the sending fails, the connection stands: it is tried again by itself, more and more seldom. */
    @Test
    fun resendWhileConnected() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd"))
        bernd.fetch()
        val token = erika.server.token
        val now = System.currentTimeMillis() / 1000
        assertEquals(0, erika.resendNow(now))
        fun fails(text: String) = try { erika.send(cid, text); throw AssertionError("muss scheitern") } catch (e: LiChatException) { }
        erika.server.token = "falsch"; fails("Eins")
        assertEquals("at once, still nothing", 0, erika.resendNow(now))
        erika.server.token = token
        assertEquals("not before its time", 0, erika.resendNow(now + 14))
        erika.server.token = "falsch"; fails("Zwei"); erika.server.token = token
        assertEquals("a new one starts it anew", 2, erika.resendNow(now + 14))
        assertEquals(listOf("Eins", "Zwei"), bernd.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
        assertEquals("nothing left", 0, erika.resendNow(now + 15))
        erika.server.token = "falsch"; fails("Drei")
        val tries = (0..4000 step 15).count { at -> val before = erika.triesForTests(); erika.resendNow(now + at); erika.triesForTests() != before }
        assertEquals("at once, 15 s, 1, 5 and 15 minutes, then a tap or a new connection", 5, tries)
    }

    private fun reopen(a: Account) = Account(a.folder, KeyVault.Plain.load(a.folder)!!)
    private fun texts(account: Account) = account.fetch().filter { it.kind == News.Kind.Text }.map { it.text }
    private fun Account.last(cid: String, back: Int = 1) = chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - back) }
    private fun fails(job: () -> Unit) = try { job(); throw AssertionError("muss scheitern") } catch (e: LiChatException) { }

    /** Card 0358fb11: deleted, called back, or the conversation deleted – nothing of it goes out any more. */
    @Test
    fun deletedNeverLeaves() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd")); bernd.fetch()
        val token = erika.server.token
        erika.server.token = "falsch"
        for (text in listOf("Geloescht", "Widerrufen", "Bleibt")) fails { erika.send(cid, text) }
        val gone = erika.last(cid, 3).getString("mid")
        erika.deleteMessage(cid, gone)
        fails { erika.unsend(cid, erika.last(cid, 2).getString("mid")) }
        erika.server.token = token
        val soon = System.currentTimeMillis() / 1000 + 50
        val planned = listOf("Plan weg", "Plan widerrufen", "Plan bleibt").map { erika.send(cid, it, later = soon).getString("mid") }
        erika.deleteMessage(cid, planned[0]); erika.unsend(cid, planned[1])
        assertEquals(1, erika.resendFailed())
        assertEquals(1, erika.sendDue(soon + 1))
        assertEquals("auch nicht von Hand", null, erika.retry(cid, gone))
        assertEquals(null, erika.sendPlannedNow(cid, planned[1]))
        assertEquals(listOf("Bleibt", "Plan bleibt"), texts(bernd))
        erika.server.token = "falsch"
        fails { erika.send(cid, "Mit dem Gespräch weg") }
        erika.server.token = token
        erika.send(cid, "Auch weg", later = soon)
        erika.deleteChat(cid)
        assertEquals(0, erika.resendFailed()); assertEquals(0, erika.sendDue(soon + 1))
        assertEquals(emptyList<String>(), texts(bernd))
    }

    /** Back out of „Zuletzt gelöscht“: nothing of mine goes out by itself that nobody expects any more, only what is still ahead (f9adb61d). */
    @Test
    fun whatComesBackWaitsForATap() {
        val erika = person("erika"); val bernd = person("bernd"); val cid = erika.start(listOf("bernd")); bernd.fetch()
        val now = System.currentTimeMillis() / 1000; val day = 86_400L
        fun state(mid: String) = erika.tick(cid, erika.findMessage(cid, mid)!!).first
        fun nothing(why: String, at: Long = now) { assertEquals(why, 0, erika.sendDue(at)); assertEquals(why, 0, erika.resendFailed()); assertEquals(why, 0, erika.resendNow(at)); assertEquals(why, emptyList<String>(), texts(bernd)) }
        fun overdue(text: String) = erika.send(cid, text, later = now + 60).getString("mid").also { erika.findMessage(cid, it)!!.put("at", now - 60) }
        for (whole in listOf(false, true)) {
            val token = erika.server.token; erika.server.token = "falsch"; fails { erika.send(cid, "blieb hängen") }; erika.server.token = token
            val stuck = erika.last(cid, 1).getString("mid")
            val past = overdue("vorbei"); val ahead = erika.send(cid, "morgen", later = now + day).getString("mid")
            if (whole) erika.deleteChat(cid) else for (mid in listOf(stuck, past, ahead)) erika.deleteMessage(cid, mid)
            nothing("deleted")
            if (whole) erika.restore(cid) else for (mid in listOf(stuck, past, ahead)) erika.restore(cid, mid)
            nothing("restored"); assertEquals(listOf("fehler", "verpasst", "geplant"), listOf(stuck, past, ahead).map(::state)); assertEquals(now + day, erika.nextPlanned())
            erika.edit(cid, past, "doch noch"); nothing("changed"); assertEquals("verpasst", state(past))
            assertNotNull(erika.sendPlannedNow(cid, past)); assertNotNull(erika.retry(cid, stuck)); assertEquals(listOf("doch noch", "blieb hängen"), texts(bernd))
            assertFalse(erika.findMessage(cid, past)!!.has("verpasst")); assertEquals(1, erika.sendDue(now + day)); assertEquals(listOf("morgen"), texts(bernd))
        }
        // One that hangs again after the tap goes by itself, like any other.
        val again = overdue("zweiter Versuch"); erika.deleteMessage(cid, again); erika.restore(cid, again)
        val token = erika.server.token; erika.server.token = "falsch"; fails { erika.sendPlannedNow(cid, again) }; erika.server.token = token
        assertEquals(1, erika.resendFailed()); assertEquals(listOf("zweiter Versuch"), texts(bernd))
    }

    /** What is planned or hangs stays on the device it was written on: a new one neither sends it nor shows it, also when an older LiChat sends it along. */
    @Test
    fun plannedStaysWhereItWasWritten() {
        val erika = person("erika"); val bernd = person("bernd"); val cid = erika.start(listOf("bernd")); bernd.fetch()
        val soon = System.currentTimeMillis() / 1000 + 600
        erika.send(cid, "schon da"); texts(bernd)
        val planned = erika.send(cid, "geplant", later = soon).getString("mid")
        val token = erika.server.token; erika.server.token = "falsch"; fails { erika.send(cid, "hängt") }; erika.server.token = token; val stuck = erika.last(cid).getString("mid")
        val going = erika.send(cid, "unterwegs", defer = true).getString("mid"); assertEquals("wartet", erika.findMessage(cid, going)!!.getString("status"))
        fun told(account: Account) = account.history().getJSONObject("chats").getJSONObject(cid).getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it).optString("text") } }
        assertEquals(listOf("schon da"), told(erika).filter { it in listOf("schon da", "geplant", "hängt", "unterwegs") })
        val tablet = link(erika); tablet.fetch()
        fun nothing() { for (mid in listOf(planned, stuck, going)) assertNull(tablet.findMessage(cid, mid)); assertEquals(0, tablet.sendDue(soon + 1)); assertEquals(0, tablet.resendFailed()); assertNull(tablet.nextPlanned()) }
        assertTrue("schon da" in told(tablet)); nothing()
        // 1.4 sends them along
        val old = JSONObject().put("chats", JSONObject().put(cid, JSONObject().put("messages", JSONArray(listOf(planned, stuck, going).map { JSONObject(erika.findMessage(cid, it)!!.toString()) }))))
        val sealed = erika.sealArchive(old.toString().toByteArray())
        tablet.profiles.put("verlauf_offen", sealed); tablet.save(); tablet.fetch(); assertFalse(tablet.profiles.has("verlauf_offen")); nothing()
        // sent by the first one, there once and on the second too
        bernd.fetch(); assertEquals(1, erika.resendFailed()); assertEquals(1, erika.sendDue(soon + 1)); assertEquals(listOf("hängt", "geplant"), texts(bernd)); tablet.fetch()
        assertEquals(2, told(tablet).count { it == "hängt" || it == "geplant" }); assertEquals(0, tablet.sendDue(soon + 2))
    }

    /** Card 5ba0ae61: whatever is wrong in one packet – what follows arrives, also after a restart. */
    @Test
    fun badPacketNeverBlocks() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd")); bernd.fetch()
        for (bad in listOf("""{"t":"text","text":"x","at":1e30}""", """{"t":"roster","devices":{"erika":[[1]],"bernd":[{}]}}""", """{"t":"profile","bild":7}""",
            """{"t":["text"]}""", """{"t":"geraete","liste":[7,"!!","AAAA"]}""", """{"t":"geraete","liste":5}""", """{"t":"quittung","art":"gelesen","mids":5}""", """{"t":"anhang","id":5,"vorschau":[1]}""",
            """{"t":"text","text":"x","dauer":[1e999]}""", """{"t":"anhang","id":"${"a".repeat(32)}","schluessel":"${b64(ByteArray(32))}","sha256":"${"b".repeat(64)}","art":"sprache","dauer":[1e999]}"""))
            erika.groupMessage(cid, object : JSONObject(bad) { override fun toString() = bad }, null)     // as a foreign app writes it
        erika.send(cid, "Danach")
        assertEquals(listOf("Danach"), texts(bernd))
        assertEquals(emptyList<News>(), bernd.fetch())
        assertEquals("gespeichert", "Danach", reopen(bernd).last(cid).optString("text"))
    }

    /** Cards 9507972f, dff8b7a0: „Wird gesendet“ after a restart is „Nicht gesendet“ and goes out; the same mid stands there once. */
    @Test
    fun restartAndTwice() {
        val erika = person("erika"); val bernd = person("bernd")
        val cid = erika.start(listOf("bernd")); bernd.fetch()
        erika.send(cid, "Einmal"); assertEquals(listOf("Einmal"), texts(bernd))
        val first = erika.last(cid)
        first.put("status", "wartet"); erika.save()                       // the answer got lost, LiChat ended
        val again = reopen(erika)
        assertEquals("fehler", again.last(cid).optString("status"))
        assertEquals(1, again.resendFailed())
        assertEquals("schon da", emptyList<String>(), texts(bernd))
        assertEquals("gesendet", again.last(cid).optString("status"))
        bernd.chat(cid).getJSONArray("messages").put(JSONObject(bernd.last(cid).toString())); bernd.save()
        val list = reopen(bernd).chat(cid).getJSONArray("messages")
        assertEquals("doppelt gespeichertes nur einmal", 1, (0 until list.length()).count { list.getJSONObject(it).optString("mid") == first.getString("mid") })
    }

    /** Card 5ba0ae61: only a failed download – the history stays owed; gone from the server: said once. */
    @Test
    fun historyWaits() {
        val erika = person("erika")
        erika.profiles.put("verlauf_offen", JSONObject().put("id", "0".repeat(32)).put("schluessel", "").put("sha256", "")); erika.save()
        val token = erika.server.token
        val due = Account::class.java.getDeclaredMethod("historyDue").apply { isAccessible = true }
        erika.server.token = "falsch"
        assertEquals(emptyList<News>(), due.invoke(erika)); assertTrue(erika.profiles.has("verlauf_offen"))
        erika.server.token = token
        assertEquals(News.Kind.Problem, erika.fetch().single().kind); assertEquals(emptyList<News>(), erika.fetch())
    }

    /** cc5b47c2: a picture in words – the same rules as Ubuntu, along with the picture and passed on with it; of a one-time picture nothing stays. */
    @Test
    fun aPictureInWords() {
        val cases = JSONObject(File(File(System.getProperty("lichat.server")).parentFile, "shared/bildbeschreibung/faelle.json").readText()).getJSONArray("faelle")
        for (i in 0 until cases.length()) cases.getJSONObject(i).let { assertEquals(it.getString("name"), it.getString("gezeigt"), io.github.veritasx1.lichat.core.pictureWords(it.opt("roh"))) }
        val erika = person("erika"); val bernd = person("bernd"); val cid = erika.start(listOf("bernd")); bernd.fetch()
        fun last(who: Account) = who.last(cid).getJSONObject("anhang")
        val photo = java.io.ByteArrayOutputStream().also { android.graphics.Bitmap.createBitmap(60, 40, android.graphics.Bitmap.Config.ARGB_8888).compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
        erika.sendAttachment(cid, photo, "Foto.jpg", "image/jpeg", "bild", words = " Ein roter\nBall "); bernd.fetch()
        assertEquals(listOf("Ein roter Ball", "Ein roter Ball"), listOf(last(erika), last(bernd)).map { it.optString("beschreibung") })
        assertEquals("Foto: Ein roter Ball", io.github.veritasx1.lichat.core.pictureSaid(last(bernd)))
        bernd.forward(cid, bernd.last(cid).getString("mid"), cid); erika.fetch(); assertEquals("Ein roter Ball", last(erika).optString("beschreibung"))
        erika.sendAttachment(cid, ByteArray(300), "Plan.bin", "application/octet-stream", "datei", words = "Nichts"); assertFalse(last(erika).has("beschreibung"))
        erika.sendAttachment(cid, photo, "Foto.jpg", "image/jpeg", "bild", once = true, words = "Nur für dich"); assertFalse("sent: gone here", last(erika).has("beschreibung"))
        bernd.fetch(); assertEquals("Nur für dich", last(bernd).optString("beschreibung"))
        bernd.openOnce(cid, bernd.last(cid).getString("mid")); assertFalse("opened: gone there", last(bernd).has("beschreibung"))
    }

    /** 0dfe02d9: goodbye everywhere, then the server knows nobody of that name; without a connection nothing has happened. */
    @Test
    fun theAccountGoesForGood() {
        val erika = person("erika"); val bernd = person("bernd"); val erna = person("erna")
        val two = erika.start(listOf("bernd")); val group = erika.start(listOf("bernd", "erna"), "Grillen"); bernd.fetch(); erna.fetch()
        erika.send(group, "Bis bald"); bernd.fetch(); erna.fetch()
        val url = erika.server.url
        val away = Account(erika.folder, KeyVault.Plain.load(erika.folder)!!)
        Account::class.java.getDeclaredField("server").apply { isAccessible = true }.set(away, Server("http://127.0.0.1:9", erika.server.token))
        fun says() = assertThrows(LiChatException::class.java) { away.deleteForGood() }.message
        assertEquals("Keine Verbindung zum Server. Dein Account besteht noch. Versuch es später noch einmal.", says())          // nothing goes on by itself
        File(erika.folder, "konto-loeschen").writeText("begonnen"); assertTrue("vielleicht schon gelöscht" in says()!!); File(erika.folder, "konto-loeschen").delete()
        assertEquals("", away.chat(two).optString("removed")); assertEquals("", away.chat(group).optString("removed"))
        assertEquals(url, erika.server.url); erika.myDevices()

        // only the answer got lost: not a mistake, but gone; without the mark 401 stays one
        assertFalse(accountGone(erika.folder)); erika.deleteForGood(); assertTrue(accountGone(erika.folder))
        File(erika.folder, "konto-loeschen").writeText("begonnen"); erika.deleteForGood(); assertTrue(accountGone(erika.folder))
        File(erika.folder, "konto-loeschen").delete(); assertEquals(401, assertThrows(LiChatException::class.java) { erika.deleteForGood() }.status)
        assertThrows(LiChatException::class.java) { erika.myDevices() }
        for (who in listOf(bernd, erna)) assertTrue(who.username, who.fetch().any { it.text == "erika hat das Gespräch verlassen." })
        assertThrows(LiChatException::class.java) { erna.start(listOf("erika")) }
        bernd.fetch(); erna.fetch(); erna.send(group, "Weiter geht es"); assertEquals(listOf("Weiter geht es"), texts(bernd))
        assertEquals(setOf("bernd", "erna"), bernd.members(group).toSet())
    }

    /** Card d45b319a: add, rename, picture, leave, mute – end to end, a grey line for everyone; Ubuntu renames too. */
    @Test
    fun groupLife() {
        val erika = person("erika"); val bernd = person("bernd"); val erna = person("erna")
        val cid = erika.start(listOf("bernd"), "Grillen")
        bernd.fetch()
        erika.add(cid, listOf("erna"))
        assertEquals(listOf(News.Kind.Joined), erna.fetch().filter { it.kind == News.Kind.Joined }.map { it.kind })
        assertEquals("Grillen", erna.title(cid))
        assertTrue(bernd.fetch().any { it.text == "erika hat erna hinzugefügt." })
        erika.rename(cid, "Grillabend")
        val picture = android.graphics.Bitmap.createBitmap(600, 600, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xFFE08A2B.toInt()) }
        val raw = java.io.ByteArrayOutputStream().also { picture.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
        erika.setGroupPicture(cid, io.github.veritasx1.lichat.core.Pictures.prepare(raw))
        val lines = erna.fetch().map { it.text }
        assertTrue(lines.toString(), "erika hat die Gruppe „Grillabend“ genannt." in lines && "erika hat das Gruppenbild geändert." in lines)
        assertEquals("Grillabend", erna.title(cid))
        assertNotNull(erna.groupPicture(cid))
        assertFalse(File(root, "server").walk().filter { it.isFile }.any { String(it.readBytes(), Charsets.ISO_8859_1).contains("Grillabend") })
        erna.leave(cid)
        try { erna.send(cid, "noch da?"); throw AssertionError("nach dem Verlassen") } catch (e: LiChatException) { }
        assertTrue(erika.fetch().any { it.text == "erna hat das Gespräch verlassen." })
        bernd.fetch(); bernd.fetch()
        assertEquals(listOf("erika", "bernd").sorted(), bernd.members(cid).sorted())
        assertEquals(emptyList<News>(), erna.fetch())
        erika.mute(cid, true)
        assertTrue(Account(erika.folder, KeyVault.Plain.load(erika.folder)!!).muted(cid))
    }

    @Test
    fun ubuntuRenamesThePhonesGroup() {
        val erika = person("erika"); val erna = person("erna")
        assertTrue(cli("bernd", "register", url, invites.removeFirst(), "bernd").contains("Angemeldet"))
        val cid = erika.start(listOf("bernd", "erna"))
        erna.fetch()
        cli("bernd", "abholen")
        assertTrue(cli("bernd", "umbenennen", cid.take(8), "Verein").contains("Gruppenname"))
        assertTrue(erika.fetch().any { it.text == "bernd hat die Gruppe „Verein“ genannt." })
        assertEquals("Verein", erika.title(cid))
    }

    /** Michelle 09.10.: nginx answered a server restart with an HTML 502 page – the app crashed („wird wiederholt beendet“). */
    @Test
    fun htmlErrorPageIsAServerError() {
        val erika = person("erika")
        val page = java.net.ServerSocket(0)
        Thread {
            repeat(2) {
                page.accept().use { socket ->
                    socket.getInputStream().bufferedReader().let { r -> while (r.readLine()?.isNotEmpty() == true) { } }
                    socket.getOutputStream().write(("HTTP/1.1 502 Bad Gateway\r\nContent-Type: text/html\r\nContent-Length: 46\r\nConnection: close\r\n\r\n" +
                        "<html><body><h1>502 Bad Gateway</h1></body></html>".take(46)).toByteArray())
                }
            }
        }.start()
        val broken = io.github.veritasx1.lichat.core.Server("http://127.0.0.1:${page.localPort}", erika.server.token)
        val error = try { broken.call("GET", "/v1/messages"); null } catch (e: LiChatException) { e }
        assertNotNull("eine LiChatException statt eines Absturzes", error)
        assertEquals("Der Server hat gerade eine Störung. Versuche es in ein paar Minuten noch einmal.", error!!.message); assertEquals(502, (error as LiChatException).status)          // 5c5a0aab
        assertTrue(error.detail!!.contains("502"))
        page.close()
    }

    /** Card a7d9d987: a reply carries its quote, a reaction is one per person – phone and Ubuntu understand each other. */
    @Test
    fun repliesAndReactionsAcrossPlatforms() {
        val erika = person("erika")
        assertTrue(cli("bernd", "register", url, invites.removeFirst(), "bernd").contains("Angemeldet"))
        val cid = erika.start(listOf("bernd"))
        cli("bernd", "abholen")
        erika.send(cid, "Kommst du Samstag?")
        cli("bernd", "abholen")
        val script = """
import sys
sys.path.insert(0, "${File(repo, "linux").absolutePath}")
from lichat.account import Account, default_folder
a = Account(default_folder("bernd"))
asked = [m for m in a.chats["$cid"]["messages"] if m.get("text") == "Kommst du Samstag?"][0]
a.send("$cid", "Ja!", reply_to=asked["mid"])
a.react("$cid", asked["mid"], "👍")
"""
        val process = ProcessBuilder("python3", "-c", script).redirectErrorStream(true)
            .apply { environment()["XDG_DATA_HOME"] = File(root, "cli").absolutePath }.start()
        val out = process.inputStream.bufferedReader().readText()
        assertEquals(out, 0, process.waitFor())
        erika.fetch()
        val list = erika.chat(cid).getJSONArray("messages")
        val answer = (0 until list.length()).map { list.getJSONObject(it) }.first { it.optString("text") == "Ja!" }
        assertEquals("Kommst du Samstag?", answer.getJSONObject("antwort").getString("text"))
        val asked = (0 until list.length()).map { list.getJSONObject(it) }.first { it.optString("text") == "Kommst du Samstag?" }
        assertEquals("👍", asked.getJSONObject("reaktionen").getString("bernd"))
        erika.react(cid, answer.getString("mid"), "❤️")
        assertTrue(cli("bernd", "abholen").contains("erika reagiert ❤️"))
    }

    /** Olaf 09.10.: „LiSoftware“ with capitals and a space – end to end, phone and Ubuntu; the user name stays the handle. */
    @Test
    fun displayNames() {
        val erika = person("erika")
        assertTrue(cli("bernd", "register", url, invites.removeFirst(), "bernd").contains("Angemeldet"))
        erika.setName("Erika", "Müller")
        val cid = erika.start(listOf("bernd"))
        cli("bernd", "abholen")
        assertTrue(cli("bernd", "name", "Bernd", "Groß").contains("Bernd Groß"))
        erika.fetch()
        assertEquals("Bernd Groß", erika.display("bernd"))
        assertEquals("Bernd Groß", erika.title(cid))
        assertFalse(File(root, "server").walk().filter { it.isFile }.any { String(it.readBytes(), Charsets.UTF_8).contains("Müller") })
        assertEquals("erika.mustermann", io.github.veritasx1.lichat.core.suggestUsername("Erika", "Mustermann"))
        assertEquals("juergen.gross", io.github.veritasx1.lichat.core.suggestUsername("Jürgen Groß"))
        assertEquals("jean-marie.lefevre", io.github.veritasx1.lichat.core.suggestUsername("Jean-Marie", "Lefèvre"))
        // typed letter by letter, as a keyboard does it (9b99cbb6)
        for ((typed, wanted) in listOf("erika.mustermann" to "erika.mustermann", "jean-marie" to "jean-marie", "erika_m" to "erika_m", "Erika Mustermann" to "erika.mustermann", "..erika" to "erika", "erika." to "erika."))
            assertEquals(wanted, typed.fold("") { there, letter -> io.github.veritasx1.lichat.core.typedUsername(there + letter) })
        assertEquals("erika", io.github.veritasx1.lichat.core.suggestUsername("erika."))
    }

    // 5f2fec5e: whoever changes a group at the same moment ends up in the same group. (More of it: linux/tests/test_account.py)

    private fun lines(a: Account, cid: String) = a.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it).optString("text") } }

    private fun allTogether(cid: String, vararg people: Account) {
        repeat(4) { people.forEach { p -> p.fetch() } }
        people.forEach { it.send(cid, "Hallo von ${it.username}") }
        repeat(2) { people.forEach { p -> p.fetch() } }
        for (p in people) {
            assertEquals(p.username, people.map { it.username }.toSet(), p.members(cid).toSet())
            assertEquals(p.username, people[0].safetyCode(cid), p.safetyCode(cid))
            assertEquals(p.username, people.map { it.deviceId }.toSet() - p.deviceId, p.targets(cid).toSet())
            people.forEach { assertTrue("${p.username} liest ${it.username}", "Hallo von ${it.username}" in lines(p, cid)) }
            assertFalse(p.username, UNREADABLE in lines(p, cid))
            assertEquals(0, p.profiles.optJSONObject("aenderungen")?.length() ?: 0)
            assertEquals(0, p.profiles.optJSONArray("ausstehend")?.length() ?: 0)
        }
    }

    @Test
    fun twoChangesAtOnceStayOneGroup() {
        val (max, erika, otto) = listOf("max", "erika", "otto").map { person(it) }
        val new = listOf("paul", "carla", "dora").map { person(it) }
        val cid = max.start(listOf("erika", "otto"), "Team")
        repeat(2) { erika.fetch(); otto.fetch(); max.fetch() }
        val errors = java.util.Collections.synchronizedList(mutableListOf<Throwable>())
        val start = java.util.concurrent.CyclicBarrier(3)
        listOf(max, erika, otto).zip(new).map { (p, n) -> kotlin.concurrent.thread {
            try { start.await(); p.add(cid, listOf(n.username)) } catch (e: Throwable) { errors.add(e) }
        } }.forEach { it.join() }
        assertEquals(emptyList<Throwable>(), errors)
        allTogether(cid, max, erika, otto, *new.toTypedArray())
        for (p in listOf(max, erika, otto)) for (n in new)
            assertEquals("${p.username}: ${lines(p, cid)}", 1, lines(p, cid).count { "${n.username} hinzugefügt" in it })
        max.remove(cid, listOf("paul"))
        erika.remove(cid, listOf("paul", "carla"))
        allTogether(cid, max, erika, otto, new[2])
        new[0].fetch()
        assertEquals("max", new[0].chat(cid).getString("removed"))
        assertFalse(UNREADABLE in lines(new[0], cid))
        // back again: the same conversation, and it can be written in
        max.add(cid, listOf("paul"))
        allTogether(cid, max, erika, otto, new[2], new[0])
    }

    /** Changes that are not taken over, made by core/src/adresse_test.rs. The same as in linux/tests/test_account.py. */
    @Test
    fun namesAreCheckedInGroups() {
        val data = JSONObject(File(repo, "linux/tests/umbenennen.json").readText())
        fun bytes(hex: String) = hex.chunked(2).map { it.toInt(16).toByte() }.toByteArray()
        val people = listOf("max", "erika", "moritz").map { person(it) }
        val (max, erika) = people
        val cid = data.getString("gespraech")
        Account::class.java.getDeclaredField("device").apply { isAccessible = true }
            .set(erika, uniffi.lichat_core.Device.load(bytes(data.getString("erika")), ByteArray(32) { 7 }))
        val roster = JSONObject(); people.forEach { roster.put(it.username, org.json.JSONArray().put(it.deviceId)) }
        erika.javaClass.getDeclaredField("chats").apply { isAccessible = true }.get(erika)
            .let { it as JSONObject }.put(cid, JSONObject().put("title", "Team").put("roster", roster).put("messages", org.json.JSONArray()))
        fun wire(hex: String) = java.util.Base64.getEncoder().encodeToString(byteArrayOf('M'.code.toByte()) + bytes(hex))
        fun mail(hex: String) = max.server.call("POST", "/v1/messages", JSONObject().put("to", org.json.JSONArray().put(erika.deviceId)).put("blob", wire(hex)))
        val told = "moritz wollte hier einen anderen Namen annehmen. LiChat hat das nicht übernommen. Weitere Nachrichten von diesem Gerät sind hier nicht lesbar."
        mail(data.getString("von_aussen"))
        erika.roles.pause()                  // this device is from before the roles; what it is sent here is of the epoch it has
        erika.fetch()
        assertEquals(listOf(io.github.veritasx1.lichat.core.FROM_OUTSIDE), lines(erika, cid))
        // the place on the server's list is taken by it, too
        val turn = uniffi.lichat_core.Device.load(bytes(data.getString("erika")), ByteArray(32) { 7 }).turn(bytes(cid))
        fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it) }
        max.server.call("POST", "/v1/ordnung/${hex(turn.list)}", JSONObject().put("epoche", turn.epoch.toLong()).put("zugang", hex(turn.access))
            .put("naechster", "ab".repeat(32)).put("aenderung", wire(data.getString("umbenennen"))))
        mail(data.getString("umbenennen"))
        for (i in 0 until 3) mail(data.getJSONArray("danach").getString(i))
        repeat(4) { erika.fetch() }
        assertEquals("eine Zeile, nicht eine je Paket", listOf(io.github.veritasx1.lichat.core.FROM_OUTSIDE, told), lines(erika, cid))
        assertEquals(listOf("max", "erika", "moritz"), erika.members(cid))
        erika.remove(cid, listOf("moritz"))
        assertEquals(listOf("max", "erika"), erika.members(cid))
        erika.send(cid, "Hallo")
        repeat(3) { erika.fetch() }
        assertEquals(1, lines(erika, cid).count { "anderen Namen" in it })
    }

    /** Broken off between the question and the answer, with and without the server having said yes. */
    @Test
    fun aChangeUnderWaySurvivesARestart() {
        for (accepted in listOf(false, true)) {
            val n = if (accepted) "2" else "1"
            var max = person("max$n")
            val erika = person("erika$n")
            val paul = person("paul$n")
            val cid = max.start(listOf("erika$n"), "Team")
            repeat(2) { erika.fetch(); max.fetch() }
            val token = max.server.token
            val kept = max.server.call("GET", "/v1/users/paul$n")
            assertTrue(kept.has("devices"))
            // the key package is claimed, then the sign-in fails exactly at the server's list
            max.beforeOrder = { max.server.token = "falsch" }
            try { max.add(cid, listOf("paul$n")); org.junit.Assert.fail("ohne Server geändert") } catch (_: LiChatException) { }
            max.server.token = token
            val record = max.profiles.getJSONObject("aenderungen").getJSONObject(cid)
            if (accepted) {
                val turn = max.device.turn(cid.chunked(2).map { it.toInt(16).toByte() }.toByteArray())
                fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it) }
                val answer = max.server.call("POST", "/v1/ordnung/${hex(turn.list)}", JSONObject().put("epoche", turn.epoch.toLong())
                    .put("zugang", hex(turn.access)).put("naechster", hex(turn.next!!)).put("aenderung", record.getString("commit")))
                assertTrue(answer.getBoolean("dran"))
            }
            max = Account(max.folder, KeyVault.Plain.load(max.folder)!!)
            max.send(cid, "Und weiter")                    // settles the change first
            erika.fetch()
            assertTrue("Und weiter" in lines(erika, cid))
            allTogether(cid, max, erika, paul)
        }
    }

    /** Phone and Ubuntu change the group without having heard of each other. */
    @Test
    fun phoneAndUbuntuChangeTheGroupAtOnce() {
        val max = person("max")
        assertTrue(cli("erika", "register", url, invites.removeFirst(), "erika").contains("Angemeldet"))
        val paul = person("paul")
        val carla = person("carla")
        val cid = max.start(listOf("erika"), "Team")
        cli("erika", "abholen")
        max.fetch()
        cli("erika", "hinzufuegen", cid.take(8), "carla")
        max.add(cid, listOf("paul"))
        repeat(2) { max.fetch(); paul.fetch(); carla.fetch(); cli("erika", "abholen") }
        cli("erika", "senden", cid.take(8), "Hallo aus Ubuntu")
        max.send(cid, "Hallo vom Handy")
        val read = cli("erika", "abholen")
        assertTrue(read, "Hallo vom Handy" in read)
        for (p in listOf(max, paul, carla)) {
            p.fetch()
            assertTrue(p.username, "Hallo aus Ubuntu" in lines(p, cid))
            assertFalse(p.username, UNREADABLE in lines(p, cid))
            assertEquals(setOf("max", "erika", "paul", "carla"), p.members(cid).toSet())
        }
    }

    // f0e9923d: messages by sound. A room without air between two accounts; more of it in linux/tests/test_koppler.py.

    private class Raum {
        val sides = mutableListOf<Seite>()
        val played = mutableListOf<ByteArray>()
        var lose: (Int, ByteArray) -> ByteArray = { _, pcm -> pcm }
        val queue = ArrayDeque<() -> Unit>()
        val timers = mutableListOf<Pair<Long, () -> Unit>>()

        /** Everything that is due; when nothing is, the shortest timer. */
        fun until(ready: () -> Boolean) {
            var steps = 0
            while (!ready() && steps++ < 500) {
                val next = queue.removeFirstOrNull() ?: timers.minByOrNull { it.first }?.also { timers.remove(it) }?.second ?: break
                next()
            }
            assertTrue(ready())
        }

        inner class Seite : io.github.veritasx1.lichat.core.TonGeraet {
            var core: uniffi.lichat_core.Koppler? = null
            var heard: (List<uniffi.lichat_core.Gehoert>) -> Unit = {}
            var deaf = false
            init { sides.add(this) }
            override fun play(pcm: ByteArray, done: (String?) -> Unit) {
                val sound = lose(played.size, pcm)
                played.add(pcm)
                deaf = true
                queue.add {
                    for (other in sides) if (other !== this && !other.deaf) other.core?.let { ear ->
                        val events = (sound + ByteArray(96000)).asList().chunked(9600).flatMap { ear.hoeren(it.toByteArray()) }
                        if (sound.isNotEmpty() && events.isNotEmpty()) other.heard(events)
                    }
                    deaf = false
                    done(null)
                }
            }
            override fun listen(core: uniffi.lichat_core.Koppler, heard: (List<uniffi.lichat_core.Gehoert>) -> Unit, over: (String?) -> Unit, level: (Float) -> Unit) {
                this.core = core; this.heard = heard
            }
            override fun stop() { core = null }
        }

        fun talk(account: Account, cid: String, said: MutableList<String>) = io.github.veritasx1.lichat.core.TonGespraech(account, cid,
            show = { text, _ -> said.add(text) }, news = {}, over = { said.add(it ?: "") }, device = Seite(),
            later = { ms, what -> val entry = ms to what; timers.add(entry); { timers.remove(entry) } }, work = { it() }, main = { it() }).also { it.open() }
    }

    /** 68425a40: a room in real time without waiting – every microphone hears what the others sound, 100 ms at a time. More of it
     *  in linux/tests/test_koppler.py. */
    private class Halle {
        var now = 0L
        var next = 0L
        val due = sortedMapOf<Pair<Long, Long>, () -> Unit>(compareBy({ it.first }, { it.second }))
        val sides = mutableListOf<Platz>()
        val played = mutableListOf<Pair<Long, Int>>()
        var lose: (sound: Int, side: Platz) -> Boolean = { _, _ -> false }

        fun later(ms: Long, what: () -> Unit): () -> Unit { val key = (now + ms) to next++; due[key] = what; return { due.remove(key) } }

        fun tick() {
            val air = sides.filter { it.sound != null }.map { side ->
                val piece = side.sound!!.let { it.copyOfRange(side.at, minOf(side.at + 9600, it.size)).copyOf(9600) }
                side.at += 9600
                Triple(side, side.n, piece)
            }
            for (side in sides) {
                val core = side.core ?: continue
                if (side.sound != null) continue
                val loud = air.filter { it.first !== side && !lose(it.second, side) }.map { java.nio.ByteBuffer.wrap(it.third).order(java.nio.ByteOrder.LITTLE_ENDIAN).asShortBuffer() }
                val mixed = java.nio.ByteBuffer.allocate(9600).order(java.nio.ByteOrder.LITTLE_ENDIAN)
                for (i in 0 until 4800) mixed.putShort(loud.sumOf { it.get(i).toInt() }.coerceIn(-32768, 32767).toShort())
                val events = core.hoeren(mixed.array())
                if (events.isNotEmpty()) side.heard(events)
            }
            for (side in sides) if (side.sound != null && side.at >= side.sound!!.size) { side.sound = null; side.done(null) }
            now += 100
            while (due.isNotEmpty() && due.firstKey().first <= now) due.remove(due.firstKey())!!.invoke()
        }

        inner class Platz(val name: String) : io.github.veritasx1.lichat.core.TonGeraet {
            var core: uniffi.lichat_core.Koppler? = null
            var heard: (List<uniffi.lichat_core.Gehoert>) -> Unit = {}
            var sound: ByteArray? = null
            var at = 0; var n = 0
            var done: (String?) -> Unit = {}
            init { sides.add(this) }
            override fun play(pcm: ByteArray, done: (String?) -> Unit) {
                n = played.size; played.add(now to n); at = 0; this.done = done
                sound = ByteArray(38400) + pcm + ByteArray(19200)
            }
            override fun listen(core: uniffi.lichat_core.Koppler, heard: (List<uniffi.lichat_core.Gehoert>) -> Unit, over: (String?) -> Unit, level: (Float) -> Unit) { this.core = core; this.heard = heard }
            override fun stop() { core = null; sound = null }
        }

        fun talk(account: Account, cid: String, said: MutableList<String>) = io.github.veritasx1.lichat.core.TonGespraech(account, cid,
            show = { text, _ -> said.add(text) }, news = {}, over = { said.add(it ?: "") }, device = Platz(account.username),
            later = ::later, work = { it() }, main = { it() }).also { it.open() }

        fun quiet(talks: List<io.github.veritasx1.lichat.core.TonGespraech>) {
            val begun = now
            var still = 0
            while (still < 150) {
                assertTrue("kommt zur Ruhe", now - begun < 240_000)
                tick()
                still = if (talks.any { it.busy }) 0 else still + 1
            }
        }
    }

    private fun groupBySound(vararg names: String): Pair<List<Account>, String> {
        val people = names.map { person(it) }
        val cid = people[0].start(names.drop(1), "Ausflug")
        repeat(2) { people.forEach { it.fetch() } }
        return people to cid
    }

    @Test
    fun aGroupAnswersInTurn() {
        val (people, cid) = groupBySound("max", "erika", "moritz", "paul")
        val token = people[0].server.token
        people[0].server.token = "falsch"
        val hall = Halle(); val said = people.map { mutableListOf<String>() }
        val talks = people.mapIndexed { i, p -> hall.talk(p, cid, said[i]) }
        talks[0].send("Treffen um acht am Bahnhof")
        hall.quiet(talks)
        assertEquals("Bestätigung gehört: erika, moritz, paul.", said[0].last())
        assertTrue(said[0].any { it.startsWith("Wird gesendet") && "Mit den Bestätigungen bis zu" in it })
        assertEquals("eine Nachricht, drei Bestätigungen", 4, hall.played.size)
        for (i in 1..3) {
            assertEquals(listOf("Treffen um acht am Bahnhof"), spoken(people[i], cid))
            assertEquals("max", people[i].last(cid).getString("from"))
            assertEquals("Nachricht empfangen und bestätigt.", said[i].last())
        }
        assertFalse("keine Häkchen für Töne", people[0].last(cid).has("ton_da"))
        assertNotEquals("zugestellt", people[0].tick(cid, people[0].last(cid)).first)
        talks.forEach { it.close() }
        people[0].server.token = token
        people[0].resendFailed()
        people.drop(1).forEach { it.fetch(); assertEquals("nur einmal", listOf("Treffen um acht am Bahnhof"), spoken(it, cid)) }
    }

    @Test
    fun aGroupHearsMissingPartsOnceAndWhoIsAwayCostsNoRound() {
        val (people, cid) = groupBySound("max", "erika", "moritz", "paul")
        val hall = Halle(); val said = people.map { mutableListOf<String>() }
        val talks = people.take(3).mapIndexed { i, p -> hall.talk(p, cid, said[i]) }        // Paul does not listen
        val text = "Eine lange Nachricht, die in mehreren Teilen klingt. ".repeat(4).trim()
        hall.lose = { n, _ -> n == 0 && hall.now < 5000 }
        talks[0].send(text)
        hall.quiet(talks)
        assertEquals("Bestätigung gehört: erika, moritz. Alle anderen bekommen sie über das Netz.", said[0].last())
        for (i in 1..2) assertEquals(listOf(text), spoken(people[i], cid))
        assertEquals("Nachricht, 2 Bestätigungen, der fehlende Teil, 2 Bestätigungen", 6, hall.played.size)
        talks.forEach { it.close() }
    }

    @Test
    fun aGroupWithTwoAtOnceAndOneTakenOut() {
        val (people, cid) = groupBySound("max", "erika", "moritz")
        val hall = Halle(); val said = people.map { mutableListOf<String>() }
        val talks = people.mapIndexed { i, p -> hall.talk(p, cid, said[i]) }
        talks[0].send("Von Max"); talks[1].send("Von Erika")
        hall.quiet(talks)
        assertEquals(hall.played[0].first, hall.played[1].first)
        assertEquals(setOf("Von Max", "Von Erika"), spoken(people[2], cid).toSet())
        assertTrue("Von Max" in spoken(people[1], cid) && "Von Erika" in spoken(people[0], cid))
        // Erika was here a moment ago: what she missed altogether sounds once more
        val n0 = hall.played.size
        hall.lose = { n, side -> n == n0 && side.name == "erika" }
        talks[0].send("Hallo")
        hall.quiet(talks)
        assertEquals("Bestätigung gehört: erika, moritz.", said[0].last())
        assertEquals("Hallo", spoken(people[1], cid).last())
        talks.forEach { it.close() }
        people[0].remove(cid, listOf("moritz"))
        people.forEach { it.fetch() }
        assertFalse(people[2].soundPossible(cid))
        assertThrows(LiChatException::class.java) { people[2].soundOpen(cid) }
        assertTrue("wieder zu zweit", people[0].soundPossible(cid, "funk"))
    }

    @Test
    fun aGroupOnlyBySoundAndOnlyUpToEight() {
        val (people, cid) = groupBySound("max", "erika", "moritz")
        assertTrue(people[0].soundPossible(cid)); assertFalse(people[0].soundPossible(cid, "funk")); assertFalse(people[0].soundTooMany(cid))
        assertThrows(LiChatException::class.java) { people[0].soundOpen(cid, "funk") }
        val core = people[0].soundOpen(cid)
        assertThrows(LiChatException::class.java) { people[0].soundSend(cid, "🙂".repeat(160), core) }
        core.close()
        people[0].add(cid, listOf("paul", "emil", "frida", "greta", "hanna", "ida").map { person(it).username })
        assertTrue(people[0].soundTooMany(cid)); assertFalse(people[0].soundPossible(cid))
        assertThrows(LiChatException::class.java) { people[0].soundOpen(cid) }
    }

    /** 9dc45951: the air between two phones; more of it in linux/tests/test_funk.py. */
    private class Luft {
        val sides = mutableListOf<Traeger>()
        val queue = ArrayDeque<() -> Unit>()
        val timers = mutableListOf<Pair<Long, () -> Unit>>()
        val sent = mutableListOf<ByteArray>()
        var lose: (Int) -> Boolean = { false }

        inner class Traeger : io.github.veritasx1.lichat.core.Traeger {
            var core: uniffi.lichat_core.Koppler? = null
            var linked: (ULong?) -> Unit = {}
            var got: (ByteArray) -> Unit = {}
            init { sides.add(this) }
            override fun start(core: uniffi.lichat_core.Koppler, linked: (ULong?) -> Unit, got: (ByteArray) -> Unit, over: (String) -> Unit) { this.core = core; this.linked = linked; this.got = got }
            override fun send(packet: ByteArray) {
                sent.add(packet)
                if (!lose(sent.lastIndex)) queue.add { sides.filter { it !== this && it.core != null }.forEach { it.got(packet) } }
            }
            override fun stop() { core = null }
        }

        fun meet() {
            val (a, b) = sides.map { s -> s.core!!.treffpunkt(5uL).associate { it.id.toList() to it.epoch } }
            val epoch = a.filterKeys { it in b }.values.max()
            sides.forEach { it.linked(epoch) }
        }

        fun until(ready: () -> Boolean) {
            var steps = 0
            while (!ready() && steps++ < 300) (queue.removeFirstOrNull() ?: timers.minByOrNull { it.first }?.also { timers.remove(it) }?.second ?: break)()
            assertTrue(ready())
        }

        fun talk(account: Account, cid: String, said: MutableList<String>) = io.github.veritasx1.lichat.core.FunkGespraech(account, cid,
            show = { text, _ -> said.add(text) }, news = {}, over = { said.add(it ?: "") }, carrier = Traeger(),
            later = { ms, what -> val entry = ms to what; timers.add(entry); { timers.remove(entry) } }, work = { it() }, main = { it() }).also { it.open() }
    }

    @Test
    fun radioWithoutANetworkAndOnceWithIt() {
        val (max, erika, cid) = twoBySound()
        val token = max.server.token
        max.server.token = "falsch"
        val air = Luft(); val a = mutableListOf<String>(); val b = mutableListOf<String>()
        val here = air.talk(max, cid, a); val there = air.talk(erika, cid, b)
        assertTrue("noch niemand da", here.busy)
        air.meet()
        val long = "Grüße, 🙂 bis später! ".repeat(12).trim()
        air.lose = { it == 1 || it == 4 }
        here.send(long)
        air.until { "Angekommen." in a }
        assertEquals(listOf(long), spoken(erika, cid))
        there.send("Danke")
        air.until { "Angekommen." in b }
        assertEquals(listOf(long, "Danke"), spoken(max, cid))
        assertTrue(air.sent.all { it.size <= 140 })
        here.close(); there.close()
        max.server.token = token                      // the network is back: the same messages, once each
        max.resendFailed(); max.fetch(); erika.fetch()
        assertEquals(2, spoken(erika, cid).size); assertEquals(2, spoken(max, cid).size)
        val shown = erika.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }.filter { it.optString("text") == long }
        assertTrue(shown.single().optBoolean("funk") && !shown.single().optBoolean("ton"))
    }

    @Test
    fun radioLostGoesOverTheNetwork() {
        val (max, erika, cid) = twoBySound()
        val air = Luft(); val a = mutableListOf<String>()
        val here = air.talk(max, cid, a); val there = air.talk(erika, cid, mutableListOf())
        air.meet()
        air.lose = { true }
        here.send("Hallo")
        air.sides[0].linked(null)
        assertTrue(here.busy && a.last().startsWith("Verbindung weg"))
        erika.fetch()
        assertEquals(listOf("Hallo"), spoken(erika, cid))
        here.close(); there.close()
    }

    /** 9794eef5, a3c94ea7: everybody who listens in the same room, by tones and Morse as they are, and a radio that only passes packets on. */
    private class Saal {
        val sides = mutableListOf<Ohr>()
        val radios = mutableListOf<Funk>()
        abstract inner class Seite : io.github.veritasx1.lichat.core.RufTraeger {
            var core: uniffi.lichat_core.Rundruf? = null
            lateinit var heard: (String, List<uniffi.lichat_core.Gerufen>) -> Unit
            lateinit var morse: (List<uniffi.lichat_core.Gesehen>) -> Unit
            lateinit var over: (String) -> Unit
            var starts = 0; var cancelled = 0
            var there = false
            var done: () -> Unit = {}
            override fun start(core: uniffi.lichat_core.Rundruf, heard: (String, List<uniffi.lichat_core.Gerufen>) -> Unit, morse: (List<uniffi.lichat_core.Gesehen>) -> Unit, over: (String) -> Unit, tell: (String) -> Unit) {
                this.core = core; this.heard = heard; this.morse = morse; this.over = over; starts++
            }
            override fun back() = there
            override fun cancel() { cancelled++; done = {} }
            override fun stop() { core = null }
        }
        inner class Ohr : Seite() {
            override val ways = listOf("ton", "morseton")
            private val ear = uniffi.lichat_core.MorseOhr()
            init { sides.add(this) }
            override fun send(way: String, text: String, packet: ByteArray, done: (String?, String) -> Unit) {
                val sound = ByteArray(48000) + (if (way == "ton") uniffi.lichat_core.rundrufKlang(packet)!! else uniffi.lichat_core.morseKlang(uniffi.lichat_core.morseZeiten(text)!!)) + ByteArray(384000)
                for (other in sides) if (other !== this) sound.asList().chunked(9600).forEach { piece ->
                    val pcm = piece.toByteArray()
                    other.core?.hoeren(pcm)?.takeIf { it.isNotEmpty() }?.let { other.heard("ton", it) }
                    if (other.core != null) other.ear.hoeren(pcm).takeIf { it.isNotEmpty() }?.let(other.morse)
                }
                this.done = { done(null, "Gerufen.") }
            }
        }
        inner class Funk : Seite() {
            override val ways = listOf("funk")
            init { radios.add(this) }
            override fun send(way: String, text: String, packet: ByteArray, done: (String?, String) -> Unit) {
                for (other in radios) if (other !== this) other.core?.nehmen(packet)?.let { other.heard("funk", listOf(it)) }
                this.done = { done(null, "Gerufen. Per Bluetooth hat es ein Gerät gelesen.") }
            }
        }
    }

    @Test
    fun callsReachEverybodyWhoListensAndNobodyElse() {
        val people = listOf("max", "erika", "moritz").map(::person)
        val room = Saal()
        val said = people.map { mutableListOf<String>() }
        val open = people.mapIndexed { i, account ->
            account.callsOpen()
            io.github.veritasx1.lichat.core.Ruf(account, listOf(room.Ohr()), { said[i].add(it) }, {}, {}, { said[i].add(it) }, later = { _, _ -> }, keep = account::keepMorse).also { it.open() }
        }
        assertEquals("Hört auf Töne und Morsen.", said[0].last())
        open[2].close()
        people.forEach { it.server.token = "falsch" }          // the server is not needed
        assertTrue(open[0].send("Wer kommt mit? 🙂", listOf("ton")))
        assertFalse("erst der eine", open[0].send("Noch einer", listOf("ton")))
        room.sides[0].done()
        assertEquals("Gerufen.", said[0].last())
        assertEquals("Rundruf empfangen.", said[1].last())
        val calls = io.github.veritasx1.lichat.core.CALLS
        assertEquals(listOf(1, 1, 0), people.map { it.chat(calls).getJSONArray("messages").length() })
        val got = people[1].chat(calls).getJSONArray("messages").getJSONObject(0)
        assertEquals(listOf("Wer kommt mit? 🙂", "", "ton"), listOf("text", "from", "rundruf").map(got::getString))
        assertTrue(got.getBoolean("morse"))
        // it stays here, whatever is done with it
        val erika = people[1]
        for (what in listOf({ erika.send(calls, "Hallo") }, { erika.add(calls, listOf("max")) })) org.junit.Assert.assertThrows(io.github.veritasx1.lichat.core.LiChatException::class.java) { what() }
        assertFalse(erika.soundPossible(calls))
        assertEquals("Rundruf", erika.title(calls))
        assertEquals("", erika.safetyCode(calls))
        erika.deleteChat(calls); erika.callsOpen()
        assertEquals(1, erika.chat(calls).getJSONArray("messages").length())
        assertEquals(null, io.github.veritasx1.lichat.core.Ruf.problem("x".repeat(132)))
        assertTrue(io.github.veritasx1.lichat.core.Ruf.problem("ä".repeat(67))!!.startsWith("Zu lang: 134"))
        assertNotNull(io.github.veritasx1.lichat.core.Ruf.problem("x".repeat(81), "morseton"))
    }

    /** Michelle 28.12.: „Fertig“ and „Zuhören“ again while a computer still calls – it writes the same packet once more. */
    @Test
    fun aCallStandsThereOnceAlsoWhenOpenedAgain() {
        val max = person("max"); max.callsOpen(); val room = Saal(); val side = room.Funk(); val packet = uniffi.lichat_core.Rundruf(false).senden("Hallo", 6u)!!; val calls = io.github.veritasx1.lichat.core.CALLS
        fun again() = io.github.veritasx1.lichat.core.Ruf(max, listOf(side), {}, {}, {}, {}, later = { _, _ -> }, keep = max::keepMorse).also { it.open(); side.core!!.nehmen(packet)?.let { e -> side.heard("funk", listOf(e)) } }
        again().close(); again().close(); assertEquals(1, max.chat(calls).getJSONArray("messages").length())
    }

    /** a3c94ea7: whoever listens hears it by every way; the same call by two of them stands there once. */
    @Test
    fun callsByAllWaysAtOnce() {
        val people = listOf("max", "erika").map(::person)
        val room = Saal()
        val said = people.map { mutableListOf<String>() }; val missing = mutableListOf<Map<String, String>>(); val waits = mutableListOf<() -> Unit>()
        val open = people.mapIndexed { i, account ->
            account.callsOpen()
            io.github.veritasx1.lichat.core.Ruf(account, listOf(room.Ohr(), room.Funk()), { said[i].add(it) }, {}, {}, { said[i].add(it) }, without = { if (i == 0) missing.add(it) },
                later = { ms, what -> if (i == 0 && ms == 10_000L) waits.add(what) }, keep = account::keepMorse).also { it.open() }
        }
        val calls = io.github.veritasx1.lichat.core.CALLS
        fun shown(i: Int) = people[i].chat(calls).getJSONArray("messages").let { list -> (0 until list.length()).map { n -> list.getJSONObject(n).let { it.getString("text") to it.optString("rundruf") } } }
        assertEquals("Hört auf Töne, Morsen und Bluetooth.", said[0].last())
        assertTrue(open[0].send("Hallo Welt", listOf("ton", "morseton", "funk")))
        assertEquals("per Funk sofort, die Töne danach nicht noch einmal", listOf("Hallo Welt" to "funk"), shown(1))
        assertTrue(said[0].last(), said[0].last().startsWith("Ruft mit Tönen"))
        room.sides[0].done()
        assertTrue(said[0].last(), said[0].last().startsWith("Morst"))
        room.sides[0].done()
        assertEquals("Ruft noch per Bluetooth …", said[0].last())
        room.radios[0].done()
        assertEquals("Gerufen. Per Bluetooth hat es ein Gerät gelesen.", said[0].last())
        assertEquals(listOf("Hallo Welt" to "alle"), shown(0))
        assertEquals(listOf("Hallo Welt" to "funk", "HALLO WELT" to "morseton"), shown(1).map { (t, w) -> (if (w == "morseton") t.uppercase() else t) to w })
        // one way is gone: the others go on, and it comes back
        room.radios[0].over("Bluetooth ist aus")
        assertEquals(mapOf("Bluetooth" to "Bluetooth ist aus"), missing.last()); assertEquals("Hört auf Töne und Morsen.", said[0].last()); assertEquals(listOf("ton", "morseton"), open[0].ways)
        waits.removeAt(0)(); assertEquals(1, room.radios[0].starts)
        room.radios[0].there = true; waits.removeAt(0)(); assertEquals(2, room.radios[0].starts); assertTrue(missing.last().isEmpty())
        // called off
        assertTrue(open[0].send("Doch nicht", listOf("ton", "funk"))); open[0].abort()
        assertTrue(people[0].chat(calls).getJSONArray("messages").getJSONObject(1).getBoolean("abgebrochen")); assertEquals(1, room.sides[0].cancelled); assertEquals(1, room.radios[0].cancelled)
        assertTrue("danach geht der nächste", open[0].send("Jetzt", listOf("funk"))); room.radios[0].done()
        // nothing left
        room.radios[0].over("Bluetooth ist aus"); room.sides[0].over("Das Mikrofon ist wieder aus.")
        assertFalse(open[0].send("Hallo", listOf("ton"))); assertEquals(null, room.sides[0].core)
        open[1].close()
    }

    @Test
    fun callsAreFoundByTheirNumber() {
        val call = java.util.UUID.fromString("6c696368-6174-4b72-8275-0000fffffff1")
        assertTrue(io.github.veritasx1.lichat.core.RufFunk.isCall(call))
        for (other in listOf("6c696368-6174-4b72-8276-000000000000", "6c696368-6174-4b72-8275-0001fffffff1", "0000180a-0000-1000-8000-00805f9b34fb"))
            assertFalse(io.github.veritasx1.lichat.core.RufFunk.isCall(java.util.UUID.fromString(other)))
    }

    /** 321eebee: a Meshtastic radio in the house, as in linux/tests/funkgeraet.py; those with the same [air] hear each other. */
    private class Funkgeraet(val air: MutableList<Funkgeraet>, val region: Int = 3) {
        val server = java.net.ServerSocket(0, 5, java.net.InetAddress.getByName("127.0.0.1"))
        val where = "127.0.0.1:${server.localPort}"
        @Volatile var client: java.net.Socket? = null
        val number = air.size + 101
        init {
            air.add(this)
            kotlin.concurrent.thread(isDaemon = true) { runCatching { while (true) { val c = server.accept(); client = c; runCatching { read(java.io.DataInputStream(c.getInputStream())) }; client = null } } }
        }
        fun varint(n: Int): ByteArray = if (n < 128) byteArrayOf(n.toByte()) else byteArrayOf((n and 127 or 128).toByte()) + varint(n ushr 7)
        fun number(field: Int, n: Int) = varint(field shl 3) + varint(n)
        fun data(field: Int, value: ByteArray) = varint(field shl 3 or 2) + varint(value.size) + value
        fun from() = varint(1 shl 3 or 5) + byteArrayOf(number.toByte(), 0, 0, 0)
        @Synchronized fun say(m: ByteArray) { runCatching { client?.getOutputStream()?.write("DEBUG\r\n".toByteArray() + byteArrayOf(0x94.toByte(), 0xC3.toByte(), (m.size shr 8).toByte(), m.size.toByte()) + m) } }
        fun fields(m: ByteArray): Map<Int, Any> {
            val out = mutableMapOf<Int, Any>(); var at = 0
            fun read(): Int { var v = 0; var s = 0; while (true) { val b = m[at++].toInt(); v = v or ((b and 127) shl s); s += 7; if (b >= 0) return v } }
            while (at < m.size) { val tag = read(); if (tag and 7 == 0) out[tag ushr 3] = read() else { val n = if (tag and 7 == 2) read() else 4; out[tag ushr 3] = m.copyOfRange(at, at + n); at += n } }
            return out
        }
        private fun read(line: java.io.DataInputStream) {
            while (true) {
                if (line.readUnsignedByte() != 0x94 || line.readUnsignedByte() != 0xC3) continue
                val said = fields(ByteArray(line.readUnsignedShort()).also(line::readFully))
                if (3 in said) { say(data(3, number(1, number))); say(data(5, data(6, number(1, 1) + number(7, region)))); say(number(7, said[3] as Int)) }
                else if (1 in said) {
                    val packet = fields(said[1] as ByteArray)
                    val heard = air.filter { it !== this && it.client != null }
                    heard.forEach { it.say(data(2, from() + data(4, packet[4] as ByteArray))) }
                    say(data(2, from() + data(4, number(1, 5) + data(2, number(3, if (heard.isEmpty()) 5 else 0)) + varint(6 shl 3 or 5) + packet[6] as ByteArray)))
                }
            }
        }
        fun close() { runCatching { server.close() }; runCatching { client?.close() } }
    }

    @Test
    fun meshtasticThereAndBackAndNobody() {
        val (max, erika, cid) = twoBySound()
        val air = mutableListOf<Funkgeraet>()
        val radios = listOf(Funkgeraet(air), Funkgeraet(air), Funkgeraet(mutableListOf(), region = 0))
        val main = org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper())
        fun until(ready: () -> Boolean) {
            val end = System.nanoTime() + 10_000_000_000
            while (!ready()) { assertTrue("zu lange gewartet", System.nanoTime() < end); main.idle(); Thread.sleep(5) }
        }
        fun talk(account: Account, radio: Funkgeraet, said: MutableList<String>) = io.github.veritasx1.lichat.core.FunkGespraech(account, cid,
            show = { text, _ -> said.add(text) }, news = {}, over = { said.add(it ?: "") },
            carrier = io.github.veritasx1.lichat.core.Meshtastic(io.github.veritasx1.lichat.core.NetzLeitung(radio.where)) { said.add(it) }).also { it.open() }
        val a = mutableListOf<String>(); val b = mutableListOf<String>()
        val here = talk(max, radios[0], a); val there = talk(erika, radios[1], b)
        until { a.lastOrNull().orEmpty().startsWith("Bereit") && b.lastOrNull().orEmpty().startsWith("Bereit") }
        val long = "Grüße, 🙂 bis später! ".repeat(12).trim()
        here.send(long)
        until { "Angekommen." in a }
        there.send("Danke")
        until { "Angekommen." in b }
        assertEquals(listOf(long, "Danke"), spoken(erika, cid))
        assertEquals(listOf(long, "Danke"), spoken(max, cid))
        assertTrue(erika.chat(cid).getJSONArray("messages").let { l -> l.getJSONObject(l.length() - 1) }.optBoolean("mesh"))
        there.close()
        until { radios[1].client == null }
        here.send("Hört mich wer?")
        until { "Kein anderes Funkgerät hat es gehört." in a }
        radios[0].close()
        until { "Die Verbindung zum Funkgerät ist weg" in a }
        val c = mutableListOf<String>()
        talk(max, radios[2], c)
        until { io.github.veritasx1.lichat.core.Meshtastic.NO_REGION in c }
        radios[2].close()
        talk(max, radios[2], c)
        until { "Das Funkgerät ist nicht erreichbar" in c }
        radios[1].close()
    }

    /** 9dc45951: two phones that see each other's torch, as pictures of 64 × 48 dots, 30 a second. */
    private class Sicht(val air: Luft) {
        val phones = mutableListOf<Handy>()
        var dazzled: (Int) -> Boolean = { false }
        var blinks = 0

        inner class Handy : io.github.veritasx1.lichat.core.LichtGeraet {
            var seen: ((uniffi.lichat_core.Gesehen) -> Unit)? = null
            init { phones.add(this) }
            override fun look(morse: Boolean, seen: (uniffi.lichat_core.Gesehen) -> Unit, failed: (String) -> Unit) { this.seen = seen }
            override fun dark() {}
            override fun stop() { seen = null }
            override fun blink(times: List<UShort>, done: (String?) -> Unit) {
                seen = null                                // its camera is shut
                val n = blinks++
                val other = phones.first { it !== this }
                air.queue.add {
                    done(null)
                    val eye = uniffi.lichat_core.Auge(false)
                    val edges = times.runningFold(1000) { at, t -> at + t.toInt() }
                    if (!dazzled(n)) for (at in 0..edges.last() + 2000 step 33) {
                        val light = edges.zipWithNext().withIndex().any { (i, e) -> i % 2 == 0 && at in e.first until e.second }
                        val luma = ByteArray(64 * 48) { 60 }
                        if (light) for (x in 30..34) luma[64 * 20 + x] = 220.toByte()
                        eye.bild(at.toULong(), luma, 64u, 64u, 48u).forEach { other.seen?.invoke(it) }
                    }
                }
            }
        }

        fun talk(account: Account, cid: String, said: MutableList<String>) = io.github.veritasx1.lichat.core.FunkGespraech(account, cid,
            show = { text, _ -> said.add(text) }, news = {}, over = { said.add(it ?: "") },
            carrier = io.github.veritasx1.lichat.core.Licht(Handy(), { said.add(it) }, {}, { ms, what -> air.timers.add(ms to what) }),
            later = { ms, what -> val entry = ms to what; air.timers.add(entry); { air.timers.remove(entry) } }, work = { it() }, main = { it() }).also { it.open() }
    }

    @Test
    fun lightThereAndBack() {
        val (max, erika, cid) = twoBySound()
        val sight = Sicht(Luft()); val a = mutableListOf<String>(); val b = mutableListOf<String>()
        val here = sight.talk(max, cid, a); val there = sight.talk(erika, cid, b)
        sight.dazzled = { it == 1 }                         // the first answer gets lost: everything once more
        here.send("Grüße 🙂")
        sight.air.until { "Angekommen." in a }
        assertEquals(4, sight.blinks)
        there.send("Um acht")
        sight.air.until { "Angekommen." in b }
        assertEquals(listOf("Grüße 🙂", "Um acht"), spoken(erika, cid))
        assertTrue(a.any { it.startsWith("Blinkt, noch") } && a.any { it.startsWith("Licht erkannt") })
        here.close(); there.close()
        max.fetch(); erika.fetch()
        assertEquals(2, spoken(max, cid).size)
        assertTrue(max.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }.filter { it.has("text") && it.optString("from").isNotEmpty() }.all { it.optBoolean("licht") })
        assertTrue(io.github.veritasx1.lichat.core.Licht.seconds("Hallo") in 50..58)
    }

    /** Real Morse stays on this device: no ticks, nothing sent, no bubble out of single signs. */
    @Test
    fun morseInTheConversation() {
        val (max, erika, cid) = twoBySound()
        var eye: ((uniffi.lichat_core.Gesehen) -> Unit)? = null
        var end: ((String?) -> Unit)? = null
        val device = object : io.github.veritasx1.lichat.core.LichtGeraet {
            override fun look(morse: Boolean, seen: (uniffi.lichat_core.Gesehen) -> Unit, failed: (String) -> Unit) { assertTrue(morse); eye = seen }
            override fun blink(times: List<UShort>, done: (String?) -> Unit) { eye = null; end = done }
            override fun dark() {}
            override fun stop() { eye = null }
        }
        val said = mutableListOf<String>()
        val talk = io.github.veritasx1.lichat.core.Morsen(max, cid, device, { said.add(it) }, {}, {}, {}, { _, _ -> })
        fun morse() = max.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }.filter { it.optBoolean("morse") }
        fun light(on: Boolean) = eye!!(uniffi.lichat_core.Gesehen.Licht(on))
        fun read(text: String) = text.forEach { eye!!(uniffi.lichat_core.Gesehen.Text(it.toString())) }
        talk.open()
        light(true); read("S")
        assertTrue(morse().isEmpty() && said.last() == "Liest: S")
        read("OS "); assertEquals("SOS", morse().single().getString("text"))
        read("HI"); assertEquals("SOS HI", morse().single().getString("text"))
        light(false); light(true); read("T T □ "); light(false)
        assertEquals(1, morse().size)
        assertTrue(!talk.send("…") && talk.send("Ja"))
        assertTrue(morse().last().getString("from") == "max" && !talk.send("noch eins"))
        end!!(null)
        assertTrue(eye != null && talk.send("Nein"))
        talk.abort()
        assertTrue(morse().last().optBoolean("abgebrochen") && eye != null)
        for (m in morse()) assertFalse(max.canEdit(m) || max.canUnsend(m) || max.canForward(m))
        assertEquals(0, max.unread(cid))
        max.markRead(cid)
        assertTrue(max.chat(cid).optString("gelesen_mid") !in morse().map { it.getString("mid") })
        talk.close()
        assertTrue(eye == null)
        erika.fetch()
        assertTrue(erika.chat(cid).toString().let { "SOS" !in it && "Nein" !in it })
    }

    /** Morse as a tone, there and back through the core. */
    @Test
    fun morseAsATone() {
        val pcm = uniffi.lichat_core.morseKlang(uniffi.lichat_core.morseZeiten("Um acht")!!)
        val seen = uniffi.lichat_core.MorseOhr().use { ear -> (ByteArray(48000) + pcm + ByteArray(400000)).toList().chunked(9600).flatMap { ear.hoeren(it.toByteArray()) } }
        assertEquals("UM ACHT", seen.filterIsInstance<uniffi.lichat_core.Gesehen.Text>().joinToString("") { it.text }.trim())
        assertEquals(3, io.github.veritasx1.lichat.core.Morsen.seconds("SOS", ton = true))
    }

    /** The torch goes by the camera's pictures: readable, and never more than three flashes a second. */
    @Test
    fun lightInPictures() {
        val rate = 30
        for (packet in listOf(ByteArray(35) { (it * 37).toByte() }, ByteArray(22))) {
            val frames = io.github.veritasx1.lichat.core.KameraUndLeuchte.frames(uniffi.lichat_core.blitze(packet), rate)
            val starts = frames.indices.filter { frames[it] && (it == 0 || !frames[it - 1]) }
            assertTrue("$rate", starts.windowed(4).all { it[3] - it[0] >= rate })
            val eye = uniffi.lichat_core.Auge(false)
            val seen = (0 until 90 + frames.size * 30 / rate + 60).flatMap { n ->
                val light = frames.getOrElse((n - 40) * rate / 30) { false } && n >= 40
                eye.bild((n * 33.334).toULong(), ByteArray(64 * 48) { if (light && it in 64 * 20 + 30..64 * 20 + 34) 220.toByte() else 60 }, 64u, 64u, 48u)
            }
            assertTrue("$rate", seen.any { it is uniffi.lichat_core.Gesehen.Paket && it.lesarten.any { r -> r.contentEquals(packet) } })
        }
    }

    @Test
    fun lightNobodyAnswersAndAbort() {
        val (max, erika, cid) = twoBySound()
        val sight = Sicht(Luft()); val a = mutableListOf<String>()
        val here = sight.talk(max, cid, a); val there = sight.talk(erika, cid, mutableListOf())
        sight.dazzled = { true }
        here.send("Hallo")
        sight.air.until { a.any { it.startsWith("Keine Bestätigung") && "Blinkt" !in it } }
        assertEquals("nur zweimal", 2, sight.blinks)
        assertFalse(here.busy)
        here.send("Zweite")
        here.abort()
        assertTrue(a.last().startsWith("Abgebrochen"))
        erika.fetch()
        assertEquals(listOf("Hallo", "Zweite"), spoken(erika, cid))
        here.close(); there.close()
    }

    /** The same ids on both systems, or nobody ever finds anybody. */
    @Test
    fun radioIdsAreTheSameEverywhere() {
        val id = ByteArray(16) { it.toByte() }
        assertEquals("00010203-0405-0607-0809-0a0b0c0d0e0f", io.github.veritasx1.lichat.core.Bluetooth.uuid(id).toString())
        assertEquals("00010203-0405-0607-0809-0a0b0c0d0e0e", io.github.veritasx1.lichat.core.Bluetooth.characteristic(io.github.veritasx1.lichat.core.Bluetooth.uuid(id)).toString())
    }

    private fun spoken(p: Account, cid: String) = p.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }
        .filter { it.optString("from").isNotEmpty() }.map { it.optString("text") }

    private fun twoBySound(): Triple<Account, Account, String> {
        val max = person("max"); val erika = person("erika")
        val cid = max.start(listOf("erika"))
        repeat(2) { erika.fetch(); max.fetch() }
        max.soundOn = true; erika.soundOn = true
        return Triple(max, erika, cid)
    }

    @Test
    fun soundWithoutANetworkAndOnceWithIt() {
        val (max, erika, cid) = twoBySound()
        val token = max.server.token
        max.server.token = "falsch"
        val room = Raum(); val a = mutableListOf<String>(); val b = mutableListOf<String>()
        val here = room.talk(max, cid, a); val there = room.talk(erika, cid, b)
        val long = ("Grüße aus dem Funkloch 🙂 – wir treffen uns um acht am Bahnhof, Gleis 3. ".repeat(4)).take(290).trim()
        room.lose = { n, pcm -> if (n == 0) pcm.copyOfRange(pcm.size / 2 and 1.inv(), pcm.size) else pcm }       // the beginning drowns
        here.send(long)
        room.until { "Angekommen." in a }
        assertEquals(listOf(long), spoken(erika, cid))
        assertTrue("nur was fehlte", room.played[2].size < room.played[0].size)
        assertEquals("zugestellt", max.tick(cid, max.last(cid)).first)
        assertEquals("fehler", max.last(cid).optString("status"))
        there.send("Bin da")
        room.until { "Angekommen." in b }
        here.close(); there.close()
        assertTrue(room.sides.all { it.core == null })
        max.server.token = token
        max.resendFailed()
        repeat(2) { max.fetch(); erika.fetch() }
        for (p in listOf(max, erika)) assertEquals(listOf(long, "Bin da"), spoken(p, cid))
        assertTrue(erika.chat(cid).getJSONArray("messages").getJSONObject(0).getBoolean("ton"))
        // a recording of it, played another day
        erika.chat(cid).put("messages", org.json.JSONArray()); erika.save()
        val later = reopen(erika)
        val c = mutableListOf<String>()
        val again = room.talk(later, cid, c)
        val thief = room.Seite()
        var over = false
        room.lose = { _, pcm -> pcm }
        thief.play(room.played[0]) { over = true }
        room.until { over && !again.busy }
        assertEquals(emptyList<String>(), spoken(later, cid))
        again.close()
        repeat(8) { room.talk(later, cid, c).close() }                       // the four places are given back at once
        assertFalse(c.toString(), c.any { "gelauscht" in it })
    }

    @Test
    fun soundNobodyHears() {
        val (max, erika, cid) = twoBySound()
        val room = Raum(); val a = mutableListOf<String>()
        val talk = room.talk(max, cid, a)
        talk.send("Hallo")
        room.until { a.any { "Keine Bestätigung" in it } }
        talk.close()
        assertEquals(3, room.played.size)
        erika.fetch()
        assertEquals("über das Netz", listOf("Hallo"), spoken(erika, cid))
    }

    /** Michelle 26.12.: a message coming in keeps the microphone open; only real quiet closes it. */
    @Test
    fun soundRestsOnlyWhenQuiet() {
        val (max, erika, cid) = twoBySound()
        val timers = mutableListOf<Pair<Long, () -> Unit>>()
        val events = mutableListOf<(List<uniffi.lichat_core.Gehoert>) -> Unit>()
        val said = mutableListOf<String>()
        val device = object : io.github.veritasx1.lichat.core.TonGeraet {
            override fun play(pcm: ByteArray, done: (String?) -> Unit) = done(null)
            override fun listen(core: uniffi.lichat_core.Koppler, heard: (List<uniffi.lichat_core.Gehoert>) -> Unit, over: (String?) -> Unit, level: (Float) -> Unit) { events.add(heard) }
            override fun stop() {}
        }
        val talk = io.github.veritasx1.lichat.core.TonGespraech(erika, cid, show = { t, _ -> said.add(t) }, news = {}, over = { said.add(it ?: "") }, device = device,
            later = { ms, what -> val e = ms to what; timers.add(e); { timers.remove(e) } }, work = { it() }, main = { it() })
        talk.open()
        fun due() { val e = timers.single { it.first == 120_000L }; timers.remove(e); e.second() }
        val part = uniffi.lichat_core.Gehoert.Teil(1uL, ByteArray(32), 0u.toUShort(), 1u.toUByte(), 3u.toUByte(), false)
        val before = timers.single { it.first == 120_000L }
        events[0](listOf(part))
        assertTrue("fängt von vorn an", timers.single { it.first == 120_000L } !== before)
        due()
        assertTrue("mitten im Empfang bleibt es offen", said.none { "Ruhe" in it } && timers.any { it.first == 120_000L })
        timers.single { it.first == 14_000L }.let { timers.remove(it); it.second() }          // nothing more came, nothing to answer
        assertFalse(talk.busy)
        events[0](listOf(uniffi.lichat_core.Gehoert.Ton(true)))
        assertTrue("schon die ersten Töne zählen", talk.busy)
        due()
        assertTrue(said.last().contains("kommt an") && timers.any { it.first == 120_000L })
        events[0](listOf(uniffi.lichat_core.Gehoert.Ton(false)))
        assertFalse(talk.busy)
        due()
        assertTrue(said.last().contains("Zwei Minuten war es still"))
    }

    /** 68425a40: Max knows a change of the group Erika has not heard of, both without a network. */
    @Test
    fun soundFindsTheOlderEpoch() {
        val (max, erika, cid) = twoBySound()
        max.soundOpen(cid).close()
        val mine = max.profiles.getJSONObject("koppler").getJSONObject(cid)
        link(max)                            // a second device of Max joins every conversation
        max.fetch()
        val token = max.server.token
        max.server.token = "falsch"; erika.server.token = "falsch"
        val room = Raum(); val a = mutableListOf<String>(); val b = mutableListOf<String>()
        val here = room.talk(max, cid, a); val there = room.talk(erika, cid, b)
        assertEquals(2, mine.getJSONArray("epochen").length())
        here.send("Hörst du mich?")
        room.until { "Angekommen." in a }
        assertEquals(listOf("Hörst du mich?"), spoken(erika, cid))
        there.send("Ja")
        room.until { "Angekommen." in b }
        val played = room.played.size
        a.clear()
        here.send("Gut")
        room.until { "Angekommen." in a }
        assertEquals("gleich im richtigen Stand", 2, room.played.size - played)
        here.close(); there.close()
        max.server.token = token
        // what a removed device still knows is not used any more
        mine.getJSONArray("epochen").getJSONObject(1).getJSONObject("geraete").put("ab".repeat(32), "erika")
        max.soundOpen(cid).close()
        assertEquals(1, mine.getJSONArray("epochen").length())
        assertEquals(1, mine.getJSONObject("zaehler").length())
    }

    @Test
    fun soundOfferedFromTheStart() {
        val max = person("max"); person("erika")
        val cid = max.start(listOf("erika"))
        assertTrue(max.soundPossible(cid))
        max.soundOn = false
        assertFalse(reopen(max).soundPossible(cid))
    }

    @Test
    fun soundCountersAndLimits() {
        val (max, _, cid) = twoBySound()
        val first = max.soundOpen(cid).use { max.soundSend(cid, "x".repeat(200), it) }
        val again = reopen(max)
        val core = again.soundOpen(cid)
        val second = again.soundSend(cid, "y", core)
        assertEquals(first.counter.toInt() + first.parts.size, second.counter.toInt())
        for (bad in listOf("", "x".repeat(301), "🙂".repeat(200)))
            try { again.soundSend(cid, bad, core); org.junit.Assert.fail(bad.take(5)) } catch (_: LiChatException) { }
        person("paul")
        again.add(cid, listOf("paul"))
        assertTrue(again.soundPossible(cid))
        try { again.soundSend(cid, "Hallo", core); org.junit.Assert.fail("zu dritt") } catch (_: LiChatException) { }
        core.close()
        again.soundOn = false
        assertEquals(0, again.profiles.getJSONObject("koppler").getJSONObject(cid).getJSONArray("epochen").length())
    }

    /** What the phone sounds, Ubuntu understands: the same keys, the same packets. */
    @Test
    fun soundPhoneToUbuntu() {
        val max = person("max")
        assertTrue(cli("erika", "register", url, invites.removeFirst(), "erika").contains("Angemeldet"))
        val cid = max.start(listOf("erika"))
        cli("erika", "abholen"); max.fetch()
        max.soundOn = true
        val sound = max.soundOpen(cid).use { max.soundSend(cid, "Grüße vom Handy", it) }
        val pcm = File.createTempFile("ton", ".pcm").apply { deleteOnExit(); writeBytes(sound.parts[0] + ByteArray(96000)) }
        val script = "import sys, glob; sys.path.insert(0, sys.argv[1]); from lichat.account import Account; " +
            "a = Account(sys.argv[2]); a.set_sound_on(True); k = a.sound_open(sys.argv[3]); pcm = open(sys.argv[4], 'rb').read(); " +
            "e = [e for i in range(0, len(pcm), 9600) for e in k.hoeren(pcm[i:i + 9600]) if e[0] == 'nachricht'][0]; " +
            "n = a.sound_received(sys.argv[3], e[1], bytes(e[2]), e[3], bytes(e[4])); print(n[0]['from'], n[0]['text'])"
        val folder = File(root, "cli").walk().first { it.name == "state.bin" }.parentFile!!
        val ubuntu = ProcessBuilder("python3", "-c", script, File(repo, "linux").absolutePath, folder.absolutePath, cid, pcm.path).redirectErrorStream(true).start()
        val out = ubuntu.inputStream.bufferedReader().readText()
        assertTrue(out, "max Grüße vom Handy" in out)
    }
}
