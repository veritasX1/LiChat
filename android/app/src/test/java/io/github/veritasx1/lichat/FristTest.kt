package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.*
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** „Zuletzt gelöscht“ empties itself after 30 days, without anybody asking for it (c0b228c5) – the twin of linux/tests/test_frist.py. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class FristTest : WithServer() {
    private val day = 86400L
    private fun now() = System.currentTimeMillis() / 1000
    private lateinit var erika: Account; private lateinit var max: Account; private lateinit var cid: String

    private fun begin() {
        erika = person("erika"); max = person("max"); cid = erika.start(listOf("max")); max.fetch()
        for (text in listOf("alt", "neu", "bleibt")) erika.send(cid, text)
    }
    private fun texts() = messages(erika, cid).filter { !it.optBoolean("system") }.map { it.optString("text") }
    private fun deleted(text: String, seconds: Long, from: String = cid) = messages(erika, from).first { it.optString("text") == text }.let { deleted(it, seconds, from) }
    private fun deleted(m: JSONObject, seconds: Long, from: String = cid) {
        erika.deleteMessage(from, m.getString("mid")); erika.findMessage(from, m.getString("mid"))!!.put("geloescht", now() - seconds); erika.save()
    }
    private fun photo(to: String = cid): JSONObject { erika.sendAttachment(to, ByteArray(3000) { 7 }, "Plan.pdf", "application/pdf", "datei"); return messages(erika, to).last { it.has("anhang") } }
    private fun file(m: JSONObject) = File(File(erika.folder, "anhaenge"), m.getJSONObject("anhang").getString("id"))
    /** As if LiChat was started again. */
    private fun again() { erika.purged = null; erika.fetch() }
    private fun written() = File(erika.folder, "chats.bin").readBytes().toList()

    @Test fun after_a_start_and_the_day_itself() {
        begin(); for (d in listOf(29, 30, 31, 40)) erika.send(cid, "$d Tage")
        deleted("29 Tage", 29 * day); deleted("30 Tage", 30 * day - 900); deleted("31 Tage", 31 * day); deleted("40 Tage", 40 * day)
        val gone = photo(); deleted(gone, 31 * day); assertTrue(file(gone).isFile)
        again()
        assertEquals(listOf("alt", "neu", "bleibt", "29 Tage", "30 Tage"), texts()); assertFalse("the file, too", file(gone).exists())
    }

    @Test fun while_it_runs_once_a_day_and_nothing_written_for_nothing() {
        begin(); again(); deleted("alt", 31 * day); erika.fetch(); assertTrue("not twice a day", "alt" in texts())
        val before = written(); erika.purgeDue(erika.purged!! + 3600); erika.purge(now = now() - 10 * day); assertEquals(before, written())
        erika.purgeDue(erika.purged!! + day); assertEquals(listOf("neu", "bleibt"), texts())
    }

    @Test fun a_whole_conversation() {
        begin(); val m = photo(); erika.deleteChat(cid); erika.setDraft(cid, "Angefangen"); erika.chat(cid).put("geloescht", now() - 31 * day); erika.save()
        again(); assertEquals(0, messages(erika, cid).size); assertEquals("", erika.draft(cid)); assertFalse(file(m).exists())
        val before = written(); erika.purge(); assertEquals("empty already", before, written())
        max.send(cid, "Noch da?"); erika.fetch(); assertEquals(listOf(cid), erika.filtered("alle")); assertEquals(1, erika.unread(cid))
    }

    @Test fun a_clock_far_ahead_takes_nothing_away() {
        begin(); erika.fetch(); val ahead = now() + 400 * day; val server = erika.status.now().toLong()
        assertTrue("the server says otherwise", server < now() + day)
        deleted("alt", day); erika.purged = null; erika.purgeDue(minOf(ahead, server)); assertTrue("alt" in texts())
    }

    @Test fun a_file_somebody_still_has() {
        begin(); val m = photo(); erika.chat(cid).getJSONArray("messages").put(JSONObject(m.toString()).put("mid", "f".repeat(16)))
        deleted(m, 31 * day); again(); assertTrue(file(m).isFile); assertNull(erika.findMessage(cid, m.getString("mid")))
    }

    @Test fun when_asked_for() { begin(); val m = photo(); deleted(m, 0); erika.purge(cid, m.getString("mid")); assertFalse(file(m).exists()); assertEquals(3, texts().size) }

    @Test fun where_i_had_read_up_to() {
        begin(); max.send(cid, "eins"); max.send(cid, "zwei"); erika.fetch(); erika.markRead(cid); assertEquals(0, erika.unread(cid))
        deleted("zwei", 31 * day); again(); assertFalse("zwei" in texts()); assertEquals(0, erika.unread(cid))
    }

    @Test fun a_note_with_its_file() {
        begin(); erika.openNotes(); erika.send(NOTES, "Milch"); val m = photo(NOTES)
        deleted("Milch", 31 * day, NOTES); deleted(m, 31 * day, NOTES); again()
        assertEquals(0, messages(erika, NOTES).size); assertEquals(2, erika.chat(NOTES).getJSONObject("weg").length()); assertFalse(file(m).exists())
    }

    @Test fun a_note_on_two_devices() {
        erika = person("erika"); val tablet = link(erika, "erika-tablet")
        fun settle() = repeat(5) { for (a in listOf(erika, tablet)) { a.fetch(); a.notes.work() } }
        settle(); val mid = erika.send(NOTES, "Milch").getString("mid"); settle(); erika.deleteMessage(NOTES, mid); settle()
        for (a in listOf(erika, tablet)) { a.findMessage(NOTES, mid)!!.put("geloescht", now() - 31 * day); a.save() }
        again(); settle(); assertEquals(0, messages(erika, NOTES).size)
        tablet.purged = null; settle(); assertEquals(0, messages(tablet, NOTES).size); assertEquals(0, messages(erika, NOTES).size); assertEquals(erika.notes.sum(), tablet.notes.sum())
    }
}
