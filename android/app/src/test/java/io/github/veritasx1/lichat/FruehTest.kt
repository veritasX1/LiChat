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

/** What is said about a message arrives before the message itself (a3f34ebe), and somebody's words behind many changes of the group (0d1703cd): somebody's
 *  mailbox was full, and what waited comes in later. The twin of linux/tests/test_frueh.py. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class FruehTest : WithServer() {
    private lateinit var cid: String; private lateinit var erika: Account; private lateinit var max: Account; private lateinit var otto: Account
    private lateinit var aside: Account          // what is held back lies in this one's mailbox

    private fun begin() { val (c, p) = group("erika", "max", "otto"); cid = c; erika = p[0]; max = p[1]; otto = p[2]; aside = person("abseits"); round(erika, max, otto) }
    private fun sql(what: String) { serverSide("[store.db.execute(\"$what\"), store.db.commit()][1]") }
    private fun park(from: Account) = sql("UPDATE messages SET device = '${aside.deviceId}' WHERE device = '${from.deviceId}'")
    private fun unpark(to: Account, more: Int = 0) = sql("UPDATE messages SET device = '${to.deviceId}', id = id + $more WHERE device = '${aside.deviceId}'")
    /** Everything [job] gives to otto comes in before what was in the mailbox already → the news. */
    private fun late(between: () -> Unit = {}, job: () -> Unit): List<News> { park(otto); job(); val first = otto.fetch(); between(); unpark(otto); return first + otto.fetch() }
    private fun written(text: String = "Hallo", by: Account = max) = by.send(cid, text).let { messages(by, cid).last().getString("mid") }
    private fun at(mid: String, a: Account = otto) = a.findMessage(cid, mid)!!
    private fun early(a: Account = otto) = a.chat(cid).optJSONArray("frueh")?.length() ?: 0
    private fun unreadable() = lines(otto, cid).count { "entschlüsselt" in it }
    private fun say(a: Account, n: Int) = a.groupMessage(cid, JSONObject().put("t", "reaktion").put("mid", "%016x".format(n)).put("emoji", "👍"), null)

    @Test
    fun the_same_rounds_as_ubuntu() {
        val cases = JSONObject(File(repo, "shared/postfach/runden.json").readText()).getJSONArray("faelle"); assertTrue(cases.length() > 10)
        for (case in (0 until cases.length()).map { cases.getJSONObject(it) }) {
            val found = case.getJSONArray("pakete").let { l -> (0 until l.length()).map { l.get(it) } }.map { if (it is JSONArray) Lies.Packet(it.getString(0), it.getLong(1).toULong(), it.getBoolean(2)) else if (it == "anderes") Lies.Other else Lies.Wall }
            assertEquals(case.getString("name"), case.getJSONArray("erwartet").let { l -> (0 until l.length()).map { l.getInt(it) } }, inRounds(found))
        }
    }

    @Test
    fun words_from_long_before() {
        begin(); max.send(cid, "früher"); park(otto)
        for (i in 0 until 6) erika.add(cid, listOf(person("gast$i").username)); erika.send(cid, "später"); unpark(otto, 100000)
        otto.fetch(); assertEquals(listOf("früher", "später"), texts(otto, cid)); assertEquals(0, unreadable()); assertEquals(erika.members(cid).toSet(), otto.members(cid).toSet())
    }

    @Test
    fun only_what_has_to_moves() {
        begin(); val other = max.start(listOf("otto")); max.send(other, "drüben"); erika.send(cid, "eins"); erika.send(cid, "zwei")
        val items = otto.server.call("GET", "/v1/messages").getJSONArray("messages"); assertTrue(items.length() > 3); assertEquals("$items", "${otto.ordered(items)}")
        val odd = JSONArray("""[{"id": 1, "blob": "!!"}, {"id": 2, "blob": ""}, {"id": 3, "blob": 7}, {"id": 4, "blob": "AAAA", "art": "fediverse"}, 5]"""); assertEquals("$odd", "${otto.ordered(odd)}")
        otto.fetch(); assertEquals(listOf("eins", "zwei"), texts(otto, cid))
    }

    @Test
    fun a_reaction() {
        begin(); val mid = written(); erika.fetch(); val news = late { erika.react(cid, mid, "❤️") }
        assertEquals("❤️", at(mid).getJSONObject("reaktionen").getString("erika"))
        assertEquals("the message first, then the heart", listOf(News.Kind.Text, News.Kind.Reaction), news.map { it.kind }.filter { it == News.Kind.Text || it == News.Kind.Reaction }); assertEquals(0, early())
        val next = written(); erika.fetch(); late { erika.react(cid, next, "❤️"); erika.react(cid, next, "") }; assertEquals(0, at(next).optJSONObject("reaktionen")?.length() ?: 0)
    }

    @Test
    fun after_a_new_start() { begin(); val mid = written(); erika.fetch(); late({ otto = Account(otto.folder, KeyVault.Plain.load(otto.folder)!!) }) { erika.react(cid, mid, "👍") }; assertEquals("👍", at(mid).getJSONObject("reaktionen").getString("erika")) }

    /** Nobody may read what is called back, nor hear of it in a notification. */
    @Test
    fun called_back_and_corrected_on_another_device() {
        begin(); val laptop = link(max, "laptop"); round(max, laptop, erika, otto); round(max, laptop, erika, otto)
        var mid = written("Das war für jemand anderen"); laptop.fetch(); var news = late { laptop.unsend(cid, mid) }
        assertTrue(at(mid).optBoolean("zurueckgerufen")); assertFalse("jemand anderen" in "$news${otto.chat(cid)}")
        mid = written("um drei"); laptop.fetch(); news = late { laptop.edit(cid, mid, "um vier") }
        assertEquals("um vier", at(mid).getString("text")); assertEquals(listOf("um vier"), news.filter { it.kind == News.Kind.Text }.map { it.text })
    }

    @Test
    fun nonsense_and_who_did_not_write_it() {
        begin(); val mid = written(); erika.fetch()
        late { for (what in listOf("{\"t\": \"zurueckrufen\", \"at\": -5}", "{\"t\": \"bearbeiten\", \"at\": 5, \"text\": \"gefälscht\"}", "{\"t\": \"reaktion\", \"emoji\": \"kein Herz\"}", "{\"t\": \"reaktion\", \"emoji\": [\"👍\"]}", "{\"t\": \"reaktion\", \"emoji\": \"👍\"}"))
            erika.groupMessage(cid, JSONObject(what).put("mid", mid), null) }
        assertEquals("Hallo", at(mid).getString("text")); assertFalse(at(mid).optBoolean("zurueckgerufen")); assertEquals("👍", at(mid).getJSONObject("reaktionen").getString("erika")); assertEquals(0, early())
    }

    @Test
    fun pinned() {
        begin(); val old = written("alt"); round(max, erika, otto)
        var mid = written(); erika.fetch(); late { erika.pinMessage(cid, mid) }; assertEquals(mid, otto.pinnedMessage(cid)!!.getString("mid"))
        mid = written(); erika.fetch(); late { erika.pinMessage(cid, mid); erika.pinMessage(cid, old) }; assertEquals("the later one counts", old, otto.pinnedMessage(cid)!!.getString("mid"))
        mid = written(); val mine = at(old).getString("mid"); erika.pinMessage(cid, null); round(erika, max, otto)
        val last = written(); erika.fetch(); late({ otto.pinMessage(cid, mine) }) { erika.pinMessage(cid, last) }; round(otto, erika, max); round(otto, erika, max)
        for (a in listOf(erika, max, otto)) assertEquals("mine came after it", old, a.pinnedMessage(cid)!!.getString("mid")); assertTrue(mid.isNotEmpty())
    }

    @Test
    fun opened_once_on_my_other_device() {
        begin(); val laptop = link(otto, "laptop"); round(otto, laptop, erika, max); round(otto, laptop, erika, max)
        max.sendAttachment(cid, byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte(), 1), "e.jpg", "image/jpeg", "bild", once = true); val mid = messages(max, cid).last().getString("mid"); laptop.fetch()
        late { laptop.openOnce(cid, mid) }; assertEquals("geoeffnet", otto.onceState(at(mid)))
    }

    /** Kept for a while, not more than there is room for, and gone with the conversation. */
    @Test
    fun it_never_comes() {
        begin(); val now = System.currentTimeMillis() / 1000; say(erika, 1); otto.fetch(); assertEquals(1, early())
        otto.vanishing.due(now + 6 * 86400); assertEquals(1, early()); otto.vanishing.due(now + 8 * 86400); assertEquals(0, early())
        otto.early.most = 3; for (n in 0 until 5) say(erika, n); otto.fetch(); assertEquals(3, early()); otto.early.most = 100
        otto.chat(cid).remove("frueh"); otto.early.each = 2; say(max, 9); otto.fetch(); for (n in 0 until 5) say(erika, n); otto.fetch()
        assertEquals("erika does not take max's room", listOf("max", "erika", "erika"), otto.chat(cid).getJSONArray("frueh").let { l -> (0 until l.length()).map { l.getJSONObject(it).getString("von") } })
        assertFalse("frueh" in "${synchronized(otto.lock) { otto.history() }}")
        otto.deleteChat(cid); otto.purge(cid); assertEquals(0, early())
    }

    /** 9ea37b93: the backup was made in between, and the device is lost: the one that comes back says it. */
    @Test
    fun called_back_and_only_the_backup_knows() {
        val (c, p) = group("erika", "max"); val (e, m) = p; for (t in listOf("eins", "zwei", "drei")) m.send(c, t); round(e, m)
        fun id(t: String) = messages(m, c).first { it.optString("text") == t }.getString("mid")
        val one = id("eins"); val two = id("zwei"); val three = id("drei")
        serverSide("down.__setitem__(0, True)"); fails { m.unsend(c, one) }; fails { m.edit(c, two, "ZWEI") }; fails { m.react(c, three, "👍") }
        val source = saveOf(m); serverSide("down.__setitem__(0, False)"); m.folder.deleteRecursively(); val new = back(source)
        val owed = new.profiles.getJSONArray("nachtraege"); assertEquals("an older one would take the place of a newer one", listOf("zurueckrufen"), (0 until owed.length()).map { owed.getJSONObject(it).getJSONObject("nachricht").getString("t") })
        assertEquals("not taken in again yet", 0, new.amendments.send())
        round(e, new); new.resendNow(System.currentTimeMillis() / 1000 + 86400); round(e, new)
        assertTrue(e.findMessage(c, one)!!.optBoolean("zurueckgerufen")); assertEquals("zwei", e.findMessage(c, two)!!.getString("text")); assertEquals(0, new.profiles.optJSONArray("nachtraege")?.length() ?: 0)
    }

    @Test
    fun called_back_and_both_came_back() {
        val (c, p) = group("erika", "max"); val (e, m) = p; m.send(c, "eins"); round(e, m); val one = messages(m, c).last().getString("mid")
        serverSide("down.__setitem__(0, True)"); fails { m.unsend(c, one) }; val theirs = saveOf(e, "e"); val mine = saveOf(m, "m"); serverSide("down.__setitem__(0, False)")
        val erika = back(theirs, "e2"); val max = back(mine, "m2"); round(erika, max); val new = max.backups.beginAnew(c)
        assertEquals(new, max.profiles.getJSONArray("nachtraege").getJSONObject(0).getString("chat"))
        repeat(2) { max.resendNow(System.currentTimeMillis() / 1000 + 86400); round(erika, max) }
        assertTrue(erika.chats.keys().asSequence().toList().mapNotNull { erika.findMessage(it, one) }.single().optBoolean("zurueckgerufen"))
    }
}
