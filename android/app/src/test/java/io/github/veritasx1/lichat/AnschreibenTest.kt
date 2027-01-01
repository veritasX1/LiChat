package io.github.veritasx1.lichat

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** b8779b32: out of a group to one person. Looking asks and begins nothing, and there is never a second conversation. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class AnschreibenTest : WithServer() {
    @Test
    fun looking_begins_nothing() {
        val (cid, p) = group("erika", "max", "otto"); val (erika, max, _) = p; serverSide("counted.clear()"); val before = erika.chats.length()
        assertNull(erika.directWith("max")); assertNull(erika.directWith("erika")); assertEquals("0", serverSide("len(counted)")); assertEquals(before, erika.chats.length())
        max.fetch(); assertEquals(listOf(cid), max.visibleChats())
        val direct = erika.chatWith("max"); erika.send(direct, "nur du"); max.fetch(); assertEquals(direct, erika.directWith("max")); assertEquals(direct, max.directWith("erika")); assertTrue("nur du" in texts(max, direct))
        assertEquals(direct, erika.chatWith("max"))
    }
    /** „Verein“ with two people in it is a group all the same. */
    @Test
    fun a_group_of_two_is_no_conversation_with_one() {
        val (_, p) = group("erika", "max"); val erika = p[0]; val club = erika.start(listOf("max"), "Verein"); assertNotEquals(club, erika.directWith("max"))
        val direct = erika.directWith("max") ?: erika.chatWith("max"); assertNotEquals(club, direct)
    }
    /** „Neue Nachricht“ to somebody I already write with: no second conversation. */
    @Test
    fun a_new_message_goes_where_we_write() {
        val (_, p) = group("erika", "max", "otto"); val (erika, max, _) = p; val direct = max.chatWith("erika"); max.send(direct, "zuerst"); erika.fetch()
        assertEquals(direct, erika.chatWithAll(listOf(" Max "))); assertEquals(direct, erika.chatWithAll(listOf("max", "max"))); assertEquals("with myself", direct, erika.chatWithAll(listOf("max", "Erika")))
        val three = erika.chatWithAll(listOf("max", "otto")); assertNotEquals(direct, three); assertEquals(setOf("max", "otto"), erika.others(three).toSet()); assertEquals(io.github.veritasx1.lichat.core.NOTES, erika.chatWithAll(listOf("erika")))
    }
    /** Several with the same person, from before: the one last written in; a deleted one does not count, nor does one I left. */
    @Test
    fun the_newest_of_several() {
        val (_, p) = group("erika", "max", "otto"); val (erika, max, _) = p; val old = erika.start(listOf("max")); erika.send(old, "alt"); Thread.sleep(1100)
        val new = erika.start(listOf("max")); erika.send(new, "neu"); val empty = erika.start(listOf("max")); max.fetch(); erika.archive(new, true); assertEquals(new, erika.directWith("max")); assertEquals(new, max.directWith("erika"))
        Thread.sleep(1100); max.send(old, "doch hier"); erika.fetch(); assertEquals(old, erika.directWith("max")); erika.deleteChat(old); assertEquals(new, erika.directWith("max"))
        erika.deleteChat(new); assertEquals(empty, erika.directWith("max")); synchronized(erika.lock) { erika.chat(empty).put("removed", "erika") }; assertNull(erika.directWith("max"))
    }
    /** Deleted here only hides it, they still have it: writing brings it back instead of beginning a second one. */
    @Test
    fun one_i_deleted_comes_back() {
        val (_, p) = group("erika", "max", "otto"); val (erika, max, _) = p; val direct = erika.chatWith("max"); erika.send(direct, "alt"); max.fetch(); erika.deleteChat(direct)
        assertNull("only looking", erika.directWith("max")); assertTrue(erika.chat(direct).has("geloescht"))
        assertEquals(direct, erika.chatWith("max")); erika.send(direct, "wieder da"); max.fetch(); assertFalse(erika.chat(direct).has("geloescht")); assertTrue(erika.findMessage(direct, messages(erika, direct).first { it.optString("text") == "alt" }.getString("mid"))!!.has("geloescht"))
        assertEquals(listOf("alt", "wieder da"), texts(max, direct).filter { it == "alt" || it == "wieder da" }); assertEquals(1, max.visibleChats().count { max.others(it) == listOf("erika") })
        erika.deleteChat(direct); erika.purge(direct); assertEquals(direct, erika.chatWith("max")); assertTrue("not gone again", direct in erika.filtered())
    }
    /** Without a connection nothing is left behind, and the next try begins one conversation. */
    @Test
    fun no_connection_leaves_nothing() {
        val (_, p) = group("erika", "max", "otto"); val (erika, max, _) = p; val before = erika.chats.length(); serverSide("down.__setitem__(0, True)"); fails { erika.chatWith("max") }; fails { erika.chatWith("max") }
        assertEquals(before, erika.chats.length()); serverSide("down.__setitem__(0, False)"); val direct = erika.chatWith("max"); erika.send(direct, "jetzt"); max.fetch(); assertEquals(1, max.visibleChats().count { max.others(it) == listOf("erika") })
    }

    /** cc59e60b: the quote goes with the first message; one that waits in the conversation already stays there. */
    @Test
    fun privately_out_of_a_group() {
        val erika = person("erika"); val max = person("max"); val quote = JSONObject().put("from", "max").put("text", "Wer kommt?").put("gruppe", "Verein")
        assertNull(erika.directWith("max")); max.fetch(); assertEquals("nothing begun by looking", 0, max.visibleChats().size)
        val cid = erika.chatWith("max"); erika.setDraftQuote(cid, JSONObject(quote.toString()).put("text", "früher")); erika.send(cid, "Ich", quote = quote); max.fetch()
        assertEquals("Wer kommt?", messages(max, cid).last { it.optString("text") == "Ich" }.getJSONObject("antwort").getString("text")); assertEquals("früher", erika.draftQuote(cid)!!.getString("text"))
    }
}
