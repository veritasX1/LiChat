package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.*
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.nio.file.Files

/** The Fediverse side of an account (core/Fedi.kt, a18c028c): the shared cases, then against the real server with its bridge and the made-up
 *  other server of server/tests/test_fediverse.py. The twin of linux/tests/test_fedi.py and test_fedi_server.py. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class FediTest {
    private lateinit var net: FediNet
    private lateinit var erika: Account
    private val root: File = Files.createTempDirectory("lichat-fedi").toFile()
    private val repo = File(System.getProperty("lichat.server")).parentFile
    private val max = "https://b.test/users/max"
    private val cid = "fedi:max@b.test"

    @Before
    fun start() {
        net = FediNet(root)
        erika = net.person("erika")
    }

    @After
    fun stop() = net.stop()

    private fun there(python: String) = net.there(python)
    private fun person(name: String) = net.person(name)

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

    private fun on(): String { erika.fedi.turnOn(" Erika  Mustermann "); return erika.fedi.start(erika.fedi.search("@Max@b.test")) }
    private fun fails(job: () -> Unit): LiChatException = try { job(); null } catch (e: LiChatException) { e } ?: throw AssertionError("muss scheitern")
    private fun messages(a: Account, cid: String) = a.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }
    private fun until(what: () -> Boolean) { val end = System.currentTimeMillis() + 10_000; while (!what()) { assertTrue("nichts passiert", System.currentTimeMillis() < end); Thread.sleep(20) } }
    private fun both(a: Account, b: Account) = repeat(3) { a.fetch(); b.fetch() }

    // ------------------------------------------------------------------------------------------ the same as on Ubuntu

    private fun shown(a: Account): Map<String, String> = a.chats.keys().asSequence().toList().filter { a.fedi.isFedi(it) }.associate { cid ->
        val chat = a.chat(cid)
        val rows = messages(a, cid).filter { !it.optBoolean("system") && !it.has("geloescht") }.sortedBy { it.getLong("at") }.map { m ->
            val mine = m.getString("from") == a.username
            row(if (mine) "ich" else "sie", m.getString("text"), m.optString("status").takeIf { mine }, m.optString("hinweis"), fediLinks(m), m.optString("gescheitert"),
                m.optJSONObject("antwort")?.getString("text"), m.has("bearbeitet"), m.optBoolean("zurueckgerufen"))
        }
        chat.getString("wer") to listOf(chat.getString("adresse"), chat.optString("title"), chat.optBoolean("anfrage"), chat.optBoolean("weg"), rows).toString()
    }
    private fun row(vararg what: Any?) = what.map { if (it == null || it == "") "-" else it }.toString()
    private fun wanted(case: JSONObject): Map<String, String> = case.getJSONArray("ergebnis").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }.associate { c ->
        val rows = c.getJSONArray("nachrichten").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }.map { m ->
            row(m.getString("von"), m.getString("text"), m.optString("status"), m.optString("hinweis"), fediLinks(m), m.optString("gescheitert"), m.optString("antwort"), m.optBoolean("bearbeitet"), m.optBoolean("geloescht")) }
        c.getString("wer") to listOf(c.getString("adresse"), c.getString("name"), c.getBoolean("anfrage"), c.getBoolean("weg"), rows).toString()
    }
    private fun <T> orders(all: List<T>): List<List<T>> = if (all.size < 2) listOf(all) else all.indices.flatMap { i -> orders(all.take(i) + all.drop(i + 1)).map { listOf(all[i]) + it } }

    @Test
    fun sharedCases() {
        val cases = JSONObject(File(repo, "shared/fediverse/faelle.json").readText())
        fun each(name: String) = cases.getJSONArray(name).let { l -> (0 until l.length()).map { l.getJSONObject(it) } }
        assertTrue(each("gespraeche").size >= 34)
        for (case in each("gespraeche")) {
            val steps = case.getJSONArray("schritte").let { l -> (0 until l.length()).map { l.getJSONObject(it).toString() } }
            for (order in if (case.optBoolean("jede_reihenfolge")) orders(steps) else listOf(steps)) {
                for (o in listOf(erika.chats, erika.profiles)) o.keys().asSequence().toList().forEach { o.remove(it) }
                erika.profiles.put("people", JSONObject())
                synchronized(erika.lock) { for (step in order.map { JSONObject(it) }) if (step.getString("t").startsWith("fedi_")) erika.fedi.heardOwn(step) else erika.fedi.take(step) }
                assertEquals(case.getString("name"), wanted(case).toSortedMap().toString(), shown(erika).toSortedMap().toString())
            }
        }
        assertTrue(each("bezug").size >= 10)
        for (case in each("bezug")) {
            val told = case.getJSONArray("nachrichten")
            for (i in 0 until told.length()) told.getJSONObject(i).let { it.put("from", if (it.optString("von") == "ich") "erika" else "fedi:max@b.example") }
            val new = JSONObject()
            erika.fedi.refer(JSONObject().put("messages", told), new)
            assertEquals(case.getString("name"), case.getJSONObject("bezug").toString(), new.toString())
        }
        for (case in each("mids")) assertEquals(case.getString("mid"), fediMid(case.getString("wer"), case.getString("id")))
        for (case in each("adressen")) assertEquals(case.getString("getippt"), case.opt("adresse").takeIf { it is String }, fediAddress(case.getString("getippt")))
        for (case in each("gesperrt")) {
            erika.profiles.put("fedi", JSONObject().put("an", true).put("gesperrt", case.getJSONArray("gesperrt")))
            assertEquals(case.toString(), case.getBoolean("trifft"), erika.fedi.isBlocked(case.getString("adresse"), case.getString("wer")))
        }
    }

    // ------------------------------------------------------------------------------------------ against the server

    @Test
    fun aConversation() {
        assertTrue(erika.fedi.possible); assertFalse(erika.fedi.ready)
        val cid = on()
        assertEquals("erika@lichat.test" to "Erika Mustermann", erika.fedi.address to erika.fedi.name)
        assertEquals(this.cid, cid); assertEquals("Max Mustermann", erika.title(cid)); assertEquals("max@b.test", erika.display(cid))
        assertEquals("unbekannt", fails { erika.fedi.search("niemand@b.test") }.reason)
        assertEquals("eigener_server", fails { erika.fedi.search("erika@lichat.test") }.reason)
        val mid = erika.fedi.send(cid, " Guten Tag & <hallo> ")!!.getString("mid")
        until { erika.fetch(); erika.tick(cid, erika.findMessage(cid, mid)!!).first == "zugestellt" }
        val got = JSONArray(there("there()")).getJSONObject(0).getJSONObject("object")
        assertTrue(got.toString(), got.getString("content").contains("Guten Tag &amp; &lt;hallo&gt;"))
        assertEquals("202", there("note(inReplyTo=s.app.bridge.actor_id(s.app.bridge.person('erika')['kennung']) + '/n/$mid', published='2099-01-01T00:00:00Z')"))
        val news = erika.fetch().single { it.kind == News.Kind.Text }
        assertEquals(listOf(cid, "fedi:max@b.test", "Hallo Erika"), listOf(news.chat, news.from, news.text))
        val theirs = messages(erika, cid).last()
        assertFalse("it answers the one right before", theirs.has("antwort")); assertEquals(1, erika.unread(cid))
        there("note('Hallo liebe Erika', kind='Update', updated='2099-01-01T00:00:00Z')")
        assertEquals(listOf(News.Kind.Edited), erika.fetch().map { it.kind })
        assertEquals("Hallo liebe Erika", messages(erika, cid).last().getString("text"))
        erika.fedi.send(cid, "Und selbst?")
        there("gone()"); erika.fetch()
        assertEquals("Nachricht gelöscht", describe(erika.findMessage(cid, theirs.getString("mid"))!!))
        until { JSONArray(there("there()")).length() == 2 }
        fun about(n: Int) = JSONArray(there("there()")).getJSONObject(n).getJSONObject("object").getString("inReplyTo")
        assertEquals("$max/statuses/1", about(1))
        val mine = messages(erika, cid).last().getString("mid")
        erika.fedi.send(cid, "Noch was")
        until { JSONArray(there("there()")).length() == 3 }
        assertTrue("my own one before, theirs is deleted", about(2).endsWith("/n/$mine"))
        assertEquals("zu lang", "Fediverse-Nachrichten dürfen höchstens 5000 Zeichen lang sein.", fails { erika.fedi.send(cid, "x".repeat(5001)) }.message)
        erika.fedi.send(cid, "😀".repeat(5000))
        val again = Account(erika.folder, KeyVault.Plain.load(erika.folder)!!)
        assertEquals(5, messages(again, cid).size)
    }

    @Test
    fun requestsAndBlocking() {
        erika.fedi.turnOn("Erika")
        there("note('Kennst du mich?')"); there("note('Noch da?', number=2)")
        val news = erika.fetch().filter { it.kind != News.Kind.Settings }
        assertEquals("once, and without what it says", listOf(News.Kind.Asked to ""), news.map { it.kind to it.text })
        assertEquals(listOf(cid), erika.fedi.requests); assertFalse(cid in erika.visibleChats())
        erika.profiles.getJSONObject("fedi").put("an", false); assertEquals("kept, but not shown while it is off", emptyList<String>(), erika.fedi.requests)
        erika.profiles.getJSONObject("fedi").put("an", true); assertEquals(listOf(cid), erika.fedi.requests)
        assertEquals("Nimm zuerst die Anfrage an.", fails { erika.fedi.send(cid, "x") }.message)
        erika.fedi.accept(cid)
        assertEquals(listOf(cid), erika.filtered()); assertEquals(2, erika.unread(cid))
        erika.markRead(cid); assertEquals(0, erika.unread(cid))
        erika.deleteChat(cid)
        there("note('Hallo?', number=3)"); erika.fetch()
        assertEquals("deleted: forgotten that I knew them", listOf(cid), erika.fedi.requests)
        erika.fedi.block("max@b.test", who = max)
        assertEquals(emptyList<String>(), erika.fedi.requests); assertFalse(erika.chats.has(cid)); assertEquals(listOf("max@b.test"), erika.fedi.blocked)
        there("note('Ich nochmal', number=4)")
        assertTrue(erika.fetch().none { it.kind == News.Kind.Asked })
        assertEquals("selbst_gesperrt", fails { erika.fedi.send(erika.fedi.start(FediPerson("max@b.test", max)), "x") }.let { if (it.message == fediWhy("selbst_gesperrt")) "selbst_gesperrt" else it.message })
    }

    @Test
    fun noConnectionAndGivenUp() {
        val cid = on()
        there("setattr(s.app.bridge, 'send', lambda me, body: 1 / 0)")            // my server fails: 500
        fails { erika.fedi.send(cid, "eins") }
        val mid = messages(erika, cid).last().getString("mid")
        assertEquals("fehler", messages(erika, cid).last().getString("status"))
        there("s.app.bridge.__dict__.pop('send')")
        assertEquals("by itself, the same mid", 1, erika.resendFailed()); assertEquals(0, erika.resendFailed())
        until { JSONArray(there("there()")).length() == 1 }
        assertEquals(mid, messages(erika, cid).single().getString("mid"))
        // two that waited: one thread over there, not both answering the same old one
        there("setattr(s.app.bridge, 'send', lambda me, body: 1 / 0)")
        for (text in listOf("wartet", "wartet auch")) fails { erika.fedi.send(cid, text) }
        there("s.app.bridge.__dict__.pop('send')"); assertEquals(2, erika.resendFailed())
        until { JSONArray(there("there()")).length() == 3 }
        val (first, next) = messages(erika, cid).takeLast(2)
        assertEquals(mid to first.getString("mid"), first.getString("antwort_mid") to next.getString("antwort_mid"))
        there("setattr(s.other, 'answer', 403)")
        erika.fetch()
        val second = erika.fedi.send(cid, "zwei")!!.getString("mid")
        until { erika.fetch(); erika.findMessage(cid, second)!!.has("gescheitert") }
        assertEquals("only by hand", 0, erika.resendFailed())
        there("setattr(s.other, 'answer', 202)")
        val new = erika.fedi.retry(cid, second)!!.getString("mid")
        assertNotEquals(second, new); assertEquals(4, messages(erika, cid).size)
        there("setattr(s.app.bridge.sends, 'limit', 0)")
        val many = fails { erika.fedi.send(cid, "drei") }
        assertEquals("zu_viele" to 600L, many.reason to many.wait)
        there("setattr(s.app.bridge.sends, 'limit', 60)")
        assertEquals(0, erika.fedi.resend()); assertEquals(1, erika.fedi.resend(System.currentTimeMillis() / 1000 + 601))
        there("s.other.person('max', key=t.KEYS[1])"); there("s.other.people.clear()"); there("s.other.names.clear()")
    }

    /** Nothing goes over from one net to the other, and nothing LiChat only has is tried there. */
    @Test
    fun neverFromOneNetIntoTheOther() {
        val bernd = person("bernd")
        val pair = erika.start(listOf("bernd"))
        erika.send(pair, "geheim")
        val secret = messages(erika, pair).last().getString("mid")
        val cid = on()
        val own = erika.fedi.send(cid, "offen")!!.getString("mid")
        until { erika.fetch(); erika.findMessage(cid, own)!!.getString("status") == "zugestellt" }
        there("note()"); erika.fetch()
        val theirs = messages(erika, cid).last().getString("mid")
        val before = erika.chat(cid).toString(); val sent = JSONArray(there("there()")).length()
        val e = erika
        val poll = JSONObject().put("frage", "?").put("antworten", JSONArray(listOf("a", "b")))
        for ((what, tried) in mapOf<String, () -> Any?>("send" to { e.send(cid, "x") }, "later" to { e.send(cid, "x", later = Long.MAX_VALUE / 2) }, "poll" to { e.sendPoll(cid, "Wer?", listOf("a", "b"), false) },
            "raw poll" to { e.send(cid, "x", poll = poll) }, "react" to { e.react(cid, theirs, "👍") }, "edit" to { e.edit(cid, own, "y") }, "unsend" to { e.unsend(cid, own) }, "into" to { e.forward(pair, secret, cid) }, "out" to { e.forward(cid, theirs, pair) },
            "attachment" to { e.sendAttachment(cid, byteArrayOf(1), "x.txt", "text/plain", "datei") }, "file" to { e.sendFile(cid, File(root, "nichts"), "x", "text/plain", "datei") }, "photos" to { e.setDraftPhotos(cid, listOf(Account.DraftPhoto(byteArrayOf(1)))) },
            "sticker" to { e.sendSticker(cid, "x") }, "pin" to { e.pinMessage(cid, own) }, "star" to { e.star(cid, own) }, "add" to { e.add(cid, listOf("bernd")) }, "remove" to { e.remove(cid, listOf("bernd")) }, "rename" to { e.rename(cid, "x") },
            "picture" to { e.setGroupPicture(cid, null) }, "leave" to { e.leave(cid) }, "retry" to { e.retry(cid, own) }, "sound" to { e.soundOpen(cid) }, "morse" to { e.morseNote(cid, "x", true) }, "once" to { e.openOnce(cid, own) },
            "protected" to { e.setProtected(cid, true) }, "receipts" to { e.setReceiptsFor(cid, true) }, "planned" to { e.sendPlannedNow(cid, own) }, "raw" to { e.groupMessage(cid, JSONObject().put("t", "text"), null) }))
            assertEquals(what, ONLY_LICHAT, fails { tried() }.message)
        assertFalse(e.typing(cid)); assertEquals(before, e.chat(cid).toString()); assertEquals(sent, JSONArray(there("there()")).length())
        for (m in messages(e, cid)) assertFalse(e.canEdit(m) || e.canUnsend(m) || e.canForward(m) || e.canVote(cid, m))
        assertFalse(e.soundPossible(cid) || e.soundPossible(cid, "funk")); assertNull(e.personOf(cid)); assertEquals(listOf("bernd"), e.knownPeople())
        assertEquals("Das ist kein Fediverse-Gespräch.", fails { e.fedi.send(pair, "x") }.message)
        assertEquals(listOf("geheim"), bernd.fetch().filter { it.kind == News.Kind.Text }.map { it.text })
    }

    @Test
    fun myOtherDevice() {
        val cid = on()
        erika.fedi.send(cid, "vorher"); there("note('Antwort')"); there("note('Wer da?', who='https://b.test/users/lisa', number=7)"); erika.fetch()
        val laptop = link(erika, "laptop")
        both(erika, laptop)
        assertTrue(laptop.fedi.ready); assertEquals(listOf("vorher", "Antwort"), messages(laptop, cid).map { it.getString("text") })
        assertEquals(listOf("fedi:lisa@b.test"), laptop.fedi.requests)
        assertNotEquals(laptop.profiles.getJSONObject("fedi_schluessel").toString(), erika.profiles.getJSONObject("fedi_schluessel").toString())
        val said = erika.fedi.send(cid, "vom Handy")!!.getString("mid")
        until { both(erika, laptop); laptop.findMessage(cid, said)?.optString("status") == "zugestellt" }
        there("setattr(s.other, 'answer', 403)")
        val failed = erika.fedi.send(cid, "klemmt")!!.getString("mid")
        until { both(erika, laptop); laptop.findMessage(cid, failed)?.has("gescheitert") == true && erika.findMessage(cid, failed)!!.has("gescheitert") }
        there("setattr(s.other, 'answer', 202)")
        erika.fedi.retry(cid, failed); both(erika, laptop)
        assertEquals("the one that failed is replaced there, too", listOf("vorher", "Antwort", "vom Handy", "klemmt"), messages(laptop, cid).map { it.getString("text") })
        erika.markRead(cid); both(erika, laptop)
        assertEquals(0, laptop.unread(cid))
        laptop.fedi.accept("fedi:lisa@b.test"); both(erika, laptop)
        assertEquals(emptyList<String>(), erika.fedi.requests)
        erika.deleteChat("fedi:lisa@b.test"); both(erika, laptop)
        assertTrue(laptop.chat("fedi:lisa@b.test").has("geloescht"))
        laptop.fedi.turnOff(); both(erika, laptop)
        assertFalse(erika.fedi.ready); assertEquals("Das Fediverse ist bei dir ausgeschaltet. Dieses Gespräch bleibt lesbar.", erika.fedi.whyNot(cid))
        // a pause: the same profile again, and who knew me is still there
        assertTrue(erika.fedi.paused); assertEquals("erika@lichat.test", erika.fedi.address)
        val mark = there("s.app.bridge._rows('SELECT kennung FROM fedi_personen WHERE an = 2')[0]['kennung']")
        erika.fedi.turnOn("Erika M."); both(erika, laptop)
        assertTrue(erika.fedi.ready); assertTrue(laptop.fedi.on); assertFalse(erika.fedi.paused)
        assertEquals(mark, there("s.app.bridge.person('erika')['kennung']"))
        val after = erika.fedi.send(cid, "wieder da")!!.getString("mid")
        until { both(erika, laptop); erika.findMessage(cid, after)!!.optString("status") == "zugestellt" }
        erika.fedi.leave(); both(erika, laptop)
        assertFalse(erika.fedi.on); assertFalse(erika.fedi.paused); assertFalse(laptop.fedi.on); assertFalse(laptop.fedi.paused)
        erika.setPicture(byteArrayOf(1)); erika.setName("Erika", "Mustermann")           // such conversations hold nothing up
    }

    @Test
    fun oddPackets() {
        on()
        val public = unb64(erika.profiles.getJSONObject("fedi_schluessel").getString("oeffentlich"))
        fun sealed(data: String, device: String = erika.deviceId, claimed: Int? = null): ByteArray {
            val key = ByteArray(32) { 7 }; val nonce = ByteArray(12) { 9 }; val said = data.toByteArray()
            val plain = java.nio.ByteBuffer.allocate(1024).putInt(claimed ?: said.size).put(said).array()
            val cipher = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(javax.crypto.Cipher.ENCRYPT_MODE, javax.crypto.spec.SecretKeySpec(key, "AES"), javax.crypto.spec.GCMParameterSpec(128, nonce)); cipher.updateAAD("LiChat-Fediverse-1".toByteArray())
            return uniffi.lichat_core.sealRequest(public, "fediverse/$device", key) + nonce + cipher.doFinal(plain)
        }
        val good = JSONObject().put("t", "nachricht").put("adresse", "max@b.test").put("wer", max).put("id", "$max/1").put("at", 100).put("text", "Hallo")
        fun packet(blob: ByteArray) = synchronized(erika.lock) { erika.fedi.packet(blob) }.size
        for (blob in listOf(sealed(good.toString(), "0".repeat(32)), sealed(good.toString()).dropLast(1).toByteArray(), sealed(good.toString(), claimed = -1), sealed(good.toString(), claimed = 5000), sealed("[1]"), sealed("{"), ByteArray(0),
            sealed(good.toString().replace("100", "1e2")), sealed(good.toString().replace("100", "true")), sealed(good.toString().replace("100", "-1")), sealed(JSONObject(good.toString()).put("wer", "https://b.test\\@c.test/").toString())))
            assertEquals(0, packet(blob))
        assertEquals(1, packet(sealed(good.toString()))); assertEquals("twice the same", 0, packet(sealed(good.toString())))
        // without the server's mark it is LiChat's, and never opened as this
        val number = messages(erika, cid).size
        there("s.app.store.deliver([s.app.store.db.execute('SELECT id FROM devices').fetchone()[0]], __import__('base64').b64decode('${b64(sealed(JSONObject(good.toString()).put("id", "$max/2").toString()))}'))")
        erika.fetch()
        assertEquals(number, messages(erika, cid).size)
    }
}
