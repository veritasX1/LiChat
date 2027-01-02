package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.*
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** 807d3617: „Notiz an mich“ – the twin of linux/tests/test_notizen.py, with shared/notizen/faelle.json. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class NotizenTest : WithServer() {
    private fun JSONArray?.all() = (0 until (this?.length() ?: 0)).map { this!!.getJSONObject(it) }
    private fun plain(v: Any?): Any? = when (v) {
        is JSONObject -> v.keys().asSequence().associateWith { plain(v.get(it)) }
        is JSONArray -> (0 until v.length()).map { plain(v.get(it)) }
        is Number -> v.toLong()
        else -> v
    }
    private fun two(): Pair<Account, Account> { val phone = person("erika"); val tablet = link(phone, "erika-tablet"); settle(phone, tablet); return phone to tablet }
    /** Until nothing moves any more; what goes beside is done here by hand. */
    private fun settle(vararg all: Account) = repeat(5) { all.forEach { it.fetch(); it.notes.work() } }
    private fun notes(a: Account) = if (a.chats.has(NOTES)) messages(a, NOTES).filter { !it.has("geloescht") }.map { it.optString("text") } else emptyList()
    private fun same(a: Account, b: Account) = assertEquals(a.notes.sum(), b.notes.sum())

    @Test
    fun the_same_rules_on_both_systems() {
        val cases = JSONObject(File(repo, "shared/notizen/faelle.json").readText()); val now = cases.getLong("jetzt")
        for (case in cases.getJSONArray("einordnen").all()) {
            val here = case.getJSONObject("hier"); val name = case.getString("name")
            var state = here.getJSONArray("messages").all().associateBy { it.getString("mid") } to here.getJSONObject("weg").let { w -> w.keys().asSequence().associateWith { w.getLong(it) } }
            repeat(2) { turn ->
                val (all, gone) = Notes.merged(state, Notes.tidy(case.getJSONObject("kommt"), now)) { it.optString("id").isNotEmpty() }
                assertEquals("$name ($turn)", plain(case.getJSONObject("ergebnis").getJSONArray("messages")), plain(JSONArray(all)))
                assertEquals("$name ($turn)", plain(case.getJSONObject("ergebnis").getJSONObject("weg")), gone)
                state = all.associateBy { it.getString("mid") } to gone
            }
        }
        for (case in cases.getJSONArray("summe").all()) {
            val given = if (case.has("hier")) case.getJSONObject("hier") else case
            assertEquals(case.optString("name"), case.getString("summe"), Notes.sum(given.getJSONArray("messages").all(), given.optJSONObject("weg")?.let { w -> w.keys().asSequence().associateWith { w.getLong(it) } }.orEmpty()))
        }
    }

    @Test
    fun one_device_keeps_it_to_itself() {
        val erika = person("erika"); erika.fetch(); serverSide("counted.clear()")
        assertFalse(erika.chats.has(NOTES)); assertEquals(NOTES, erika.openNotes()); assertEquals(NOTES_TITLE, erika.title(NOTES)); assertTrue(NOTES in erika.visibleChats())
        val m = erika.send(NOTES, "Milch kaufen"); val mid = m.getString("mid"); erika.sendAttachment(NOTES, ByteArray(3000) { 7 }, "Zettel.pdf", "application/pdf", "datei", defer = true)
        erika.edit(NOTES, mid, "Milch und Brot"); erika.react(NOTES, mid, "👍"); erika.setName("Erika", "M."); erika.markRead(NOTES); Thread.sleep(300)
        assertEquals("setName alone may ask", "0", serverSide("len([p for p in counted if 'anhaenge' in p])"))
        assertEquals(listOf("Milch und Brot", ""), notes(erika)); assertEquals("notiz", erika.tick(NOTES, m).first); assertTrue(erika.canEdit(m)); assertFalse(erika.canUnsend(m)); assertEquals(0, erika.unread(NOTES))
        assertArrayEquals(ByteArray(3000) { 7 }, erika.openAttachment(messages(erika, NOTES)[1].getJSONObject("anhang")))
        assertEquals(NOTES, erika.chatWithAll(listOf("Erika"))); assertEquals(emptyList<String>(), erika.others(NOTES)); assertEquals("", erika.safetyCode(NOTES))
        fails { erika.send(NOTES, "früher", later = System.currentTimeMillis() / 1000 - 1) }
        assertFalse("nothing owed to anybody", erika.profiles.optJSONObject(Notes.KEY)?.has("offen") == true)
    }

    @Test
    fun without_any_connection() {
        val erika = person("erika"); serverSide("counted.clear()"); serverSide("down.__setitem__(0, True)")
        erika.openNotes(); val m = erika.send(NOTES, "offline"); erika.edit(NOTES, m.getString("mid"), "noch offline"); erika.deleteMessage(NOTES, m.getString("mid")); erika.restore(NOTES, m.getString("mid"))
        assertEquals(listOf("noch offline"), notes(erika)); assertEquals("0", serverSide("len(counted)"))
    }

    @Test
    fun two_devices_have_the_same() {
        val (phone, tablet) = two()
        val m = phone.send(NOTES, "Idee"); val mid = m.getString("mid"); phone.notes.work()
        val news = tablet.fetch(); assertEquals(listOf("Idee"), notes(tablet)); assertTrue("no notification", news.none { it.kind == News.Kind.Text }); assertEquals(0, tablet.unread(NOTES))
        tablet.edit(NOTES, mid, "Bessere Idee"); tablet.react(NOTES, mid, "👍"); settle(tablet, phone)
        assertEquals(listOf("Bessere Idee"), notes(phone)); assertEquals("👍", messages(phone, NOTES)[0].getJSONObject("reaktionen").getString("erika")); same(phone, tablet)
        phone.deleteMessage(NOTES, mid); settle(phone, tablet); assertEquals(emptyList<String>(), notes(tablet)); same(phone, tablet)
        tablet.restore(NOTES, mid); settle(tablet, phone); assertEquals(listOf("Bessere Idee"), notes(phone))
        phone.deleteMessage(NOTES, mid); phone.purge(NOTES, mid); settle(phone, tablet); assertEquals(0, messages(tablet, NOTES).size); same(phone, tablet)
    }

    /** 6c497e8d, Olaf: as much as in every other conversation – and my other device has the same. */
    @Test
    fun everything_another_conversation_has() {
        val (phone, tablet) = two(); fun there(a: Account, mid: String) = messages(a, NOTES).single { it.optString("mid") == mid }
        val loud = phone.send(NOTES, "Geschafft", effect = "konfetti", silent = true).getString("mid"); settle(phone, tablet)
        assertEquals("konfetti" to true, there(tablet, loud).let { it.optString("effekt") to it.optBoolean("lautlos") })
        val photo = phone.withEffect(phone.sendAttachment(NOTES, ByteArray(900) { 3 }, "Foto.jpg", "image/jpeg", "bild", defer = true), "knall").getString("mid"); settle(phone, tablet)
        assertEquals("knall", there(tablet, photo).optString("effekt"))
        // pinned: the last one, on both
        phone.pinMessage(NOTES, loud); settle(phone, tablet); tablet.pinMessage(NOTES, photo); settle(tablet, phone)
        assertEquals(listOf(photo, photo), listOf(phone, tablet).map { it.pinnedMessage(NOTES)?.optString("mid") })
        phone.pinMessage(NOTES, null); settle(phone, tablet); assertNull(tablet.pinnedMessage(NOTES)); same(phone, tablet)
        // a poll: my choice and its end
        val poll = phone.sendPoll(NOTES, "Wohin?", listOf("Berge", "Meer"), false).getString("mid"); settle(phone, tablet)
        tablet.vote(NOTES, poll, listOf(1)); settle(tablet, phone); assertEquals(mapOf("erika" to listOf(1)), phone.pollResult(there(phone, poll)))
        phone.vote(NOTES, poll, listOf(0)); phone.endPoll(NOTES, poll); settle(phone, tablet)
        assertEquals(mapOf("erika" to listOf(0)), tablet.pollResult(there(tablet, poll))); assertFalse(tablet.canVote(NOTES, there(tablet, poll)))
        assertEquals(emptyList<Any>(), phone.messageInfo(NOTES, poll)); same(phone, tablet)
        assertFalse("nothing owed to anybody else", phone.chat(NOTES).has("nachtraege"))
    }

    /** „Später senden“ to myself: each of my devices tells me at that time, an older LiChat would take it for a plain note. */
    @Test
    fun a_note_for_later() {
        val (phone, tablet) = two(); val now = System.currentTimeMillis() / 1000; val told = mutableListOf<String>()
        phone.onReminder = { told += "phone ${it.getString("text")}" }; tablet.onReminder = { told += "tablet ${it.getString("text")}" }
        val mid = phone.send(NOTES, "Oma anrufen", later = now + 3 * 86_400).getString("mid"); phone.send(NOTES, "jetzt"); settle(phone, tablet)
        for (a in listOf(phone, tablet)) { assertEquals(listOf("jetzt", "Oma anrufen"), notes(a)); assertEquals("geplant" to now + 3 * 86_400, a.tick(NOTES, messages(a, NOTES).last())); assertEquals(0, a.sendDue(now + 100)) }
        assertTrue("for 1.4 from today", phone.notes.all()!!.getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }.single { it.getString("mid") == mid }.getLong("at") <= now + 5)
        phone.edit(NOTES, mid, "Oma besuchen"); settle(phone, tablet); assertEquals("geplant", tablet.tick(NOTES, messages(tablet, NOTES).last()).first)
        assertEquals(1, phone.sendDue(now + 3 * 86_400)); assertEquals(1, tablet.sendDue(now + 3 * 86_400 + 60)); assertEquals(0, phone.sendDue(now + 4 * 86_400))
        assertEquals(listOf("phone Oma besuchen", "tablet Oma besuchen"), told); settle(phone, tablet); same(phone, tablet)
        assertEquals(messages(phone, NOTES).map { it.optLong("at") }, messages(tablet, NOTES).map { it.optLong("at") }); assertEquals("notiz", tablet.tick(NOTES, messages(tablet, NOTES).last()).first)
        // now instead of later: the other one does not remind me any more
        val soon = tablet.send(NOTES, "Blumen", later = now + 9000).getString("mid"); settle(tablet, phone); tablet.sendPlannedNow(NOTES, soon); settle(tablet, phone)
        assertEquals(0, phone.sendDue(now + 9001)); assertEquals(2, told.size)
        val gone = phone.send(NOTES, "doch nicht", later = now + 9000).getString("mid"); phone.deleteMessage(NOTES, gone); settle(phone, tablet); assertEquals(0, phone.sendDue(now + 9001) + tablet.sendDue(now + 9001))
    }

    @Test
    fun seen_once_and_gone_everywhere() {
        val (phone, tablet) = two(); val data = ByteArray(700) { 9 }
        val mid = phone.sendAttachment(NOTES, data, "Foto.jpg", "image/jpeg", "bild", preview = byteArrayOf(1), once = true, defer = true).getString("mid"); settle(phone, tablet)
        fun m(a: Account) = messages(a, NOTES).single { it.optString("mid") == mid }
        fun file(a: Account) = File(File(a.folder, "anhaenge"), m(a).getJSONObject("anhang").getString("id"))
        assertEquals(listOf("neu", "neu"), listOf(phone, tablet).map { it.onceState(m(it)) }); assertFalse(m(tablet).getJSONObject("anhang").has("vorschau"))
        assertArrayEquals(data, tablet.openOnce(NOTES, mid)); assertFalse(file(tablet).exists()); fails { tablet.openOnce(NOTES, mid) }
        settle(tablet, phone); assertEquals("geoeffnet", phone.onceState(m(phone))); assertFalse(file(phone).exists()); fails { phone.openOnce(NOTES, mid) }; same(phone, tablet)
    }

    /** The new device fetches before our own group is made: it must not take itself for the only one (Michelle 31.12.). */
    @Test
    fun a_very_long_one_holds_up_nobody() {
        val (phone, tablet) = two(); val long = "Lange Notiz mit Ä und 😀. ".repeat(14_000)
        phone.send(NOTES, long); phone.send(NOTES, "kurz danach"); phone.notes.work(); settle(phone, tablet)
        assertEquals(listOf(long.trim(), "kurz danach"), texts(tablet, NOTES)); assertEquals(phone.notes.sum(), tablet.notes.sum())
        tablet.send(NOTES, "zurück"); settle(tablet, phone); assertEquals(3, texts(phone, NOTES).size)
    }

    @Test
    fun just_linked_and_quicker_than_the_group() {
        val phone = person("erika"); val new = NewLink(url); var request: Account.LinkRequest? = null; val ask = Thread { request = phone.requestLink(new.code, 10, 50) }.apply { start() }
        new.agree(10, 50); new.confirmNumber(); ask.join(); serverSide("hold.__setitem__(0, '/v1/messages')"); val confirm = Thread { phone.confirmLink(request!!, 10, 50) }.apply { start() }
        val folder = File(root, "erika-tablet"); val tablet = Account.linkFinish(folder, new, "Tablet", 10, 50) { KeyVault.Plain.create(folder) }
        assertEquals("True", serverSide("held.wait(10)")); tablet.fetch(); assertNull("nobody vouches yet", tablet.lists.known("erika")); tablet.openNotes(); tablet.send(NOTES, "zu früh")
        serverSide("go.set()"); confirm.join(); tablet.fetch(); tablet.fetch(); assertNotNull("the list is here, today", tablet.lists.known("erika"))
        tablet.send(NOTES, "gleich danach"); settle(tablet, phone); assertEquals(listOf("zu früh", "gleich danach"), notes(phone)); same(phone, tablet)
    }

    @Test
    fun both_write_without_a_connection() {
        val (phone, tablet) = two(); val mid = phone.send(NOTES, "gemeinsam").getString("mid"); settle(phone, tablet)
        serverSide("down.__setitem__(0, True)")
        phone.send(NOTES, "vom Handy"); phone.edit(NOTES, mid, "Handy"); phone.notes.work(); Thread.sleep(20)
        tablet.send(NOTES, "vom Tablet"); tablet.edit(NOTES, mid, "Tablet"); tablet.notes.work(); Thread.sleep(300)
        serverSide("down.__setitem__(0, False)"); settle(phone, tablet)
        assertEquals(setOf("Tablet", "vom Handy", "vom Tablet"), notes(phone).toSet()); assertEquals(notes(phone), notes(tablet)); same(phone, tablet)
    }

    @Test
    fun attachments_go_along() {
        val (phone, tablet) = two(); val data = ByteArray(5000) { (it % 251).toByte() }
        phone.sendAttachment(NOTES, data, "Foto.jpg", "image/jpeg", "bild", defer = true); settle(phone, tablet)
        assertArrayEquals(data, tablet.openAttachment(messages(tablet, NOTES)[0].getJSONObject("anhang")))
        assertArrayEquals(data, phone.openAttachment(messages(phone, NOTES)[0].getJSONObject("anhang")))
    }

    /** Deleted before it ever went out: the picture never gets to the server. */
    @Test
    fun a_deleted_picture_stays_here() {
        val (phone, tablet) = two(); serverSide("down.__setitem__(0, True)")
        val m = phone.sendAttachment(NOTES, ByteArray(3000) { 5 }, "Foto.jpg", "image/jpeg", "bild", defer = true); phone.deleteMessage(NOTES, m.getString("mid")); Thread.sleep(300)
        serverSide("down.__setitem__(0, False)"); serverSide("counted.clear()"); settle(phone, tablet)
        assertEquals("0", serverSide("len([p for p in counted if p.startswith('/v1/anhaenge')])")); same(phone, tablet); assertEquals("", phone.notes.all()!!.getJSONArray("messages").getJSONObject(0).getJSONObject("anhang").getString("id"))
        serverSide("counted.clear()"); settle(phone, tablet); assertEquals("nobody answers forever", "0", serverSide("len([p for p in counted if p.startswith('/v1/anhaenge')])")); assertFalse(NOTES in tablet.filtered())
    }

    /** Written before there was a second device: the new one gets the words with the history and the file when it asks. */
    @Test
    fun a_new_device_gets_old_notes_and_pictures() {
        val phone = person("erika"); phone.openNotes(); val data = ByteArray(4000) { 9 }
        phone.send(NOTES, "alt"); phone.sendAttachment(NOTES, data, "Foto.jpg", "image/jpeg", "bild", defer = true)
        val tablet = link(phone, "erika-tablet"); settle(phone, tablet)
        assertEquals(listOf("alt", ""), notes(tablet)); same(phone, tablet)
        assertArrayEquals(data, tablet.openAttachment(messages(tablet, NOTES)[1].getJSONObject("anhang")))
        assertFalse("not as a conversation", tablet.others(NOTES).isNotEmpty())
    }

    /** What one of them never heard of comes when they compare. */
    @Test
    fun comparing_brings_what_got_lost() {
        val (phone, tablet) = two(); phone.send(NOTES, "da"); settle(phone, tablet)
        synchronized(phone.lock) { phone.send(NOTES, "verloren"); phone.profiles.getJSONObject(Notes.KEY).remove("offen") }
        val gone = tablet.send(NOTES, "auch verloren"); synchronized(tablet.lock) { tablet.profiles.getJSONObject(Notes.KEY).remove("offen") }
        settle(phone, tablet); Thread.sleep(200)
        for (a in listOf(phone, tablet)) synchronized(a.lock) { a.profiles.optJSONObject(Notes.KEY)?.remove("gefragt") }
        settle(phone, tablet); assertEquals(setOf("da", "verloren", "auch verloren"), notes(phone).toSet()); same(phone, tablet)
        assertTrue(gone.getLong("stand") > 0); serverSide("counted.clear()"); settle(phone, tablet)
        assertEquals("quiet again", "0", serverSide("len([p for p in counted if p.endswith('anhaenge')])"))
    }

    @Test
    fun a_clock_that_is_ahead_stays_alone() {
        val erika = person("erika"); erika.openNotes(); val now = System.currentTimeMillis() / 1000
        assertTrue(erika.notes.take(JSONObject().put("messages", JSONArray().put(JSONObject().put("mid", "ab").put("at", now + 40_000).put("stand", now * 1000).put("text", "von morgen")))))
        val first = erika.send(NOTES, "a").getLong("at"); val second = erika.send(NOTES, "b").getLong("at"); assertTrue(first in now..now + 600); assertTrue(second > first)
    }

    /** All of it deleted here and brought back: there it is to be seen again, too. */
    @Test
    fun a_conversation_brought_back_shows_everywhere() {
        val (phone, tablet) = two(); phone.send(NOTES, "a"); settle(phone, tablet); phone.deleteChat(NOTES); settle(phone, tablet); assertFalse(NOTES in tablet.filtered())
        phone.restore(NOTES); settle(phone, tablet); assertTrue(NOTES in tablet.filtered()); assertEquals(listOf("a"), notes(tablet)); same(phone, tablet)
    }

    /** What Ubuntu shows of a link belongs to the words it was written with. */
    @Test
    fun a_preview_goes_with_the_old_words() {
        val erika = person("erika"); erika.openNotes()
        erika.notes.take(JSONObject().put("messages", JSONArray().put(JSONObject().put("mid", "ab").put("at", 5).put("stand", 5).put("text", "https://a.example").put("vorschau", JSONObject().put("titel", "A")))))
        assertTrue(erika.notes.all()!!.getJSONArray("messages").getJSONObject(0).has("vorschau")); erika.edit(NOTES, "ab", "https://b.example")
        assertFalse(erika.notes.all()!!.getJSONArray("messages").getJSONObject(0).has("vorschau"))
    }

    @Test
    fun somebody_else_cannot_write_there() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; erika.openNotes(); erika.send(NOTES, "meins")
        val note = JSONObject().put("mid", "ab").put("at", 5).put("stand", 5).put("text", "fremd")
        max.groupMessage(cid, JSONObject().put("t", "notiz").put("messages", JSONArray().put(note)).put("weg", JSONObject().put(messages(erika, NOTES)[0].getString("mid"), System.currentTimeMillis() + 5000)), null)
        erika.fetch(); assertEquals(listOf("meins"), notes(erika))
    }

    @Test
    fun a_backup_brings_them_back() {
        val erika = person("erika"); erika.openNotes(); val data = ByteArray(2000) { 3 }
        erika.send(NOTES, "gesichert"); erika.sendAttachment(NOTES, data, "Foto.jpg", "image/jpeg", "bild", defer = true)
        val saved = saveOf(erika); val again = back(saved)
        assertEquals(listOf("gesichert", ""), notes(again)); assertArrayEquals(data, again.openAttachment(messages(again, NOTES)[1].getJSONObject("anhang")))
        assertEquals("once is enough", 2, again.backups.run { addHistory(saved, shownCode(code.code)); messages(again, NOTES).size })
    }

    @Test
    fun what_goes_over_all_conversations_leaves_it_alone() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; erika.openNotes(); erika.send(NOTES, "bleibt")
        erika.setName("Erika", "Mustermann"); max.fetch(); erika.send(cid, "weiter"); erika.forward(cid, messages(erika, cid).last().getString("mid"), NOTES); assertEquals(listOf("bleibt", "weiter"), notes(erika))
        erika.forward(NOTES, messages(erika, NOTES)[0].getString("mid"), cid); max.fetch(); assertTrue("bleibt" in texts(max, cid))
        erika.deleteChat(NOTES); assertFalse(NOTES in erika.filtered()); erika.restore(NOTES); assertEquals(listOf("bleibt", "weiter"), notes(erika))
        erika.deleteChat(NOTES); erika.openNotes(); assertTrue(NOTES in erika.filtered()); erika.send(NOTES, "neu"); assertEquals(listOf("neu"), notes(erika))
    }
}
