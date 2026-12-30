package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.NOT_WITH_THEM
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** 4332da11: taken back, corrected, reacted to – what looks done here gets to the others, whatever came in between. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class NachtraegeTest : WithServer() {
    private fun again(a: Account) = Account(a.folder, KeyVault.Plain.load(a.folder)!!)
    private fun down(on: Boolean) = serverSide("down.__setitem__(0, ${if (on) "True" else "False"})")
    private fun mid(a: Account, cid: String, text: String) = messages(a, cid).last { it.optString("text") == text }.getString("mid")
    private fun open(a: Account) = a.profiles.optJSONArray("nachtraege")?.length() ?: 0
    private fun later(a: Account) = a.resendNow(System.currentTimeMillis() / 1000 + 86400)
    private class Three(val back: String, val fix: String, val like: String)

    private fun talk(): Triple<String, List<Account>, Three> {
        val (cid, p) = group("erika", "max", "otto"); val erika = p[0]
        for (text in listOf("zurück", "falsch", "schön")) erika.send(cid, text)
        round(*p.toTypedArray()); return Triple(cid, p, Three(mid(erika, cid, "zurück"), mid(erika, cid, "falsch"), mid(erika, cid, "schön")))
    }
    private fun all(erika: Account, cid: String, m: Three) = listOf({ erika.unsend(cid, m.back) }, { erika.edit(cid, m.fix, "richtig") }, { erika.react(cid, m.like, "❤️") })
    private fun arrived(a: Account, cid: String, m: Three) {
        val name = a.folder.name; val back = a.findMessage(cid, m.back)!!; val fix = a.findMessage(cid, m.fix)!!
        assertTrue(name, back.optBoolean("zurueckgerufen")); assertEquals(name, "", back.optString("text"))
        assertEquals(name, "richtig", fix.optString("text")); assertEquals("$name: once", 1, fix.getJSONArray("bearbeitet").length())
        assertEquals(name, "❤️", a.findMessage(cid, m.like)!!.getJSONObject("reaktionen").getString("erika"))
    }

    @Test
    fun without_a_connection_then_it_is_back() {
        val (cid, p, m) = talk(); val (erika, max, otto) = p; down(true)
        for (job in all(erika, cid, m)) assertEquals(NOT_WITH_THEM, fails { job() }.message)
        assertEquals(3, open(erika)); assertTrue(erika.notWithThem(cid, erika.findMessage(cid, m.back)!!, "zurueckrufen")); assertTrue(erika.notWithThem(cid, erika.findMessage(cid, m.fix)!!, "bearbeiten"))
        down(false); max.fetch(); assertTrue("zurück" in texts(max, cid))
        assertEquals(3, later(erika)); assertEquals(0, open(erika)); assertFalse(erika.notWithThem(cid, erika.findMessage(cid, m.back)!!, "zurueckrufen"))
        for (a in listOf(max, otto)) { a.fetch(); arrived(a, cid, m) }; assertEquals("nothing left", 0, later(erika))
    }
    @Test
    fun without_a_connection_and_ended() {
        val (cid, p, m) = talk(); val (erika, max, otto) = p; down(true); for (job in all(erika, cid, m)) fails { job() }
        val anew = again(erika); assertTrue(anew.notWithThem(cid, anew.findMessage(cid, m.back)!!, "zurueckrufen")); down(false); anew.fetch(); assertEquals(3, anew.resendFailed())
        for (a in listOf(max, otto)) { a.fetch(); arrived(a, cid, m) }
    }
    /** Ended after it was kept and before anything went out. */
    @Test
    fun ended_before_it_goes_out() {
        val (cid, p, m) = talk(); val (erika, max, otto) = p
        erika.unsend(cid, m.back, defer = true); erika.edit(cid, m.fix, "richtig", defer = true); erika.react(cid, m.like, "❤️", defer = true)
        val anew = again(erika); assertEquals(3, anew.resendFailed()); for (a in listOf(max, otto)) { a.fetch(); arrived(a, cid, m) }
    }
    /** The server had it, only its answer got lost: it comes twice and counts once. */
    @Test
    fun only_the_answer_got_lost() {
        val (cid, p, m) = talk(); val (erika, max, otto) = p
        for (job in all(erika, cid, m)) { serverSide("lost.__setitem__(0, '/v1/messages')"); fails { job() }; assertEquals(1, later(erika)) }
        for (a in listOf(max, otto)) { a.fetch(); arrived(a, cid, m) }
    }
    @Test
    fun corrected_twice_and_taken_back() {
        val (cid, p, m) = talk(); val (erika, max, otto) = p; down(true)
        fails { erika.edit(cid, m.fix, "besser") }; Thread.sleep(1100); fails { erika.edit(cid, m.fix, "am besten") }; assertEquals(2, open(erika))
        down(false); assertEquals(2, later(erika)); max.fetch(); assertEquals(listOf("falsch", "besser"), max.findMessage(cid, m.fix)!!.getJSONArray("bearbeitet").let { l -> (0 until l.length()).map { l.getJSONObject(it).getString("text") } })
        down(true); fails { erika.edit(cid, m.fix, "geheim") }; fails { erika.react(cid, m.fix, "👍") }; fails { erika.unsend(cid, m.fix) }; assertEquals("the last word counts", 1, open(erika)); assertFalse("geheim" in erika.profiles.toString())
        down(false); later(erika); for (a in listOf(max, otto)) { a.fetch(); assertTrue(a.findMessage(cid, m.fix)!!.optBoolean("zurueckgerufen")); assertFalse("geheim" in a.chat(cid).toString()) }
    }
    @Test
    fun another_reaction_and_none() {
        val (cid, p, m) = talk(); val (erika, max, _) = p; down(true)
        fails { erika.react(cid, m.like, "❤️") }; fails { erika.react(cid, m.like, "👍") }; fails { erika.react(cid, m.back, "😂") }; fails { erika.react(cid, m.back, "") }; assertEquals(2, open(erika)); down(false); later(erika); max.fetch()
        assertEquals("👍", max.findMessage(cid, m.like)!!.getJSONObject("reaktionen").getString("erika")); assertFalse(max.findMessage(cid, m.back)!!.optJSONObject("reaktionen")?.has("erika") ?: false)
    }
    /** Taken back within two minutes; the connection comes hours later. */
    @Test
    fun hours_later() {
        val (cid, p, m) = talk(); val (erika, max, _) = p; down(true); fails { erika.unsend(cid, m.back) }
        for (a in listOf(erika, max)) synchronized(a.lock) { a.findMessage(cid, m.back)!!.let { it.put("at", it.getLong("at") - 3 * 3600) } }
        synchronized(erika.lock) { erika.profiles.getJSONArray("nachtraege").getJSONObject(0).getJSONObject("nachricht").let { it.put("at", it.getLong("at") - 3 * 3600) } }
        down(false); assertEquals(1, later(erika)); max.fetch(); assertTrue(max.findMessage(cid, m.back)!!.optBoolean("zurueckgerufen"))
    }
    /** The message itself has not gone out: what was corrected comes behind it, and nobody sees „Bearbeitet“ about words nobody had. */
    @Test
    fun a_message_that_has_not_left() {
        val (cid, p, m) = talk(); val (erika, max, _) = p; down(true); fails { erika.send(cid, "wartte") }; val own = mid(erika, cid, "wartte")
        erika.edit(cid, own, "warte"); fails { erika.unsend(cid, m.back) }; assertEquals(2, open(erika)); down(false)
        later(erika); later(erika); max.fetch(); assertEquals(0, open(erika)); assertEquals("warte", max.findMessage(cid, own)!!.optString("text")); assertFalse(max.findMessage(cid, own)!!.has("bearbeitet"))
        assertTrue(max.findMessage(cid, m.back)!!.optBoolean("zurueckgerufen"))
    }
    /** Sent and just on its way: taking it back waits until it is there, also when LiChat ends in between. */
    @Test
    fun taken_back_while_it_goes_out() {
        val (cid, p, _) = talk(); val (erika, max, otto) = p; serverSide("hold.__setitem__(0, '/v1/messages')")
        val sends = Thread { runCatching { erika.send(cid, "unterwegs") } }.apply { start() }; assertEquals("True", serverSide("held.wait(10)")); val own = mid(erika, cid, "unterwegs")
        erika.unsend(cid, own); assertEquals("not yet", 1, open(erika)); val ended = File(root, "beendet"); erika.folder.copyRecursively(ended)
        serverSide("go.set()"); sends.join(20_000); assertEquals(0, open(erika)); max.fetch(); assertTrue(max.findMessage(cid, own)!!.optBoolean("zurueckgerufen"))
        val copy = Account(ended, KeyVault.Plain.load(ended)!!); assertEquals("kept", 1, open(copy)); otto.fetch(); assertFalse("unterwegs" in texts(otto, cid))
    }
    /** Just joined, and who else is in there is not known yet: it waits, or it would go to nobody and count as told. */
    @Test
    fun nobody_to_tell_yet() {
        val (cid, p, m) = talk(); val (erika, max, _) = p; val roster = synchronized(erika.lock) { erika.chat(cid).getJSONObject("roster").also { erika.chat(cid).put("roster", JSONObject()) } }
        erika.unsend(cid, m.back); assertEquals(1, open(erika)); assertTrue(erika.notWithThem(cid, erika.findMessage(cid, m.back)!!, "zurueckrufen")); assertEquals(0, later(erika))
        synchronized(erika.lock) { erika.chat(cid).put("roster", roster) }; assertEquals(1, later(erika)); max.fetch(); assertTrue(max.findMessage(cid, m.back)!!.optBoolean("zurueckgerufen"))
    }
    /** The server has enough of me: not one conversation after the other, and not before it said. */
    @Test
    fun too_many_requests() {
        val (cid, p, m) = talk(); val (erika, max, otto) = p; val two = erika.start(listOf("otto")); round(erika, otto); erika.send(two, "auch zurück"); otto.fetch(); val other = mid(erika, two, "auch zurück")
        erika.unsend(cid, m.back, defer = true); erika.unsend(two, other, defer = true); serverSide("busy.__setitem__(0, True)"); val now = System.currentTimeMillis() / 1000
        serverSide("counted.clear()"); assertEquals(0, erika.resendNow(now)); val asked = serverSide("sum(1 for c in counted if c == '/v1/messages')").toInt(); assertTrue("$asked", asked <= 1); serverSide("busy.__setitem__(0, False)")
        assertEquals("not before", 0, erika.resendNow(now + 60)); assertEquals(2, open(erika)); assertEquals(2, erika.resendNow(now + 700)); max.fetch(); assertTrue(max.findMessage(cid, m.back)!!.optBoolean("zurueckgerufen"))
    }
    /** One that cannot go out holds up nobody else's conversation, and stays. */
    @Test
    fun not_in_there_any_more() {
        val (cid, p, m) = talk(); val (erika, max, otto) = p; val two = erika.start(listOf("otto")); round(erika, otto); erika.send(two, "auch zurück"); otto.fetch(); val other = mid(erika, two, "auch zurück")
        down(true); fails { erika.unsend(cid, m.back) }; fails { erika.unsend(two, other) }; down(false)
        synchronized(erika.lock) { erika.chat(cid).put("removed", "max") }; assertEquals(1, later(erika)); otto.fetch(); assertTrue(otto.findMessage(two, other)!!.optBoolean("zurueckgerufen"))
        assertEquals(1, open(erika)); assertTrue(erika.notWithThem(cid, erika.findMessage(cid, m.back)!!, "zurueckrufen")); assertEquals(0, erika.resendFailed())
        synchronized(erika.lock) { erika.findMessage(cid, m.like)!!.put("status", "geplant") }; erika.unsend(cid, m.like); assertTrue("planned: nobody has it", erika.findMessage(cid, m.like)!!.optBoolean("zurueckgerufen")); assertEquals(1, open(erika))
        fails { erika.unsend(cid, m.fix) }; assertFalse("nothing changes here", erika.findMessage(cid, m.fix)!!.optBoolean("zurueckgerufen")); assertTrue(max.findMessage(cid, m.fix) != null)
    }
    /** An older LiChat was here in between and corrected the same message. */
    @Test
    fun an_older_one_came_in_between() {
        val (cid, p, m) = talk(); val (erika, max, _) = p; down(true); fails { erika.edit(cid, m.fix, "veraltet") }; down(false)
        synchronized(erika.lock) { erika.findMessage(cid, m.fix)!!.put("text", "neuer") }; assertEquals(0, later(erika)); assertEquals(0, open(erika)); max.fetch(); assertEquals("falsch", max.findMessage(cid, m.fix)!!.optString("text"))
    }
    /** Not in a backup or on a new device: this one sends it. And nothing in there ends LiChat. */
    @Test
    fun stays_on_this_device() {
        val (cid, p, m) = talk(); val erika = p[0]; down(true); fails { erika.unsend(cid, m.back) }; assertEquals(1, open(erika)); assertFalse(synchronized(erika.lock) { erika.history() }.getJSONObject("profile").has("nachtraege")); down(false)
        synchronized(erika.lock) { erika.profiles.getJSONArray("nachtraege").put("x").put(JSONObject()).put(JSONObject().put("chat", 3).put("nachricht", JSONObject().put("t", "text").put("mid", "a"))).put(JSONArray()) }
        assertEquals(1, later(erika)); assertEquals(0, open(erika))
    }
    /** Another device of mine hears of it, too. */
    @Test
    fun my_other_device() {
        val (cid, p, m) = talk(); val (erika, max, otto) = p; val tablet = link(erika, "tablet"); round(erika, tablet, max, otto); erika.send(cid, "auf beiden"); val own = mid(erika, cid, "auf beiden"); round(tablet)
        down(true); fails { erika.unsend(cid, own) }; down(false); later(erika); tablet.fetch(); assertTrue(tablet.findMessage(cid, own)!!.optBoolean("zurueckgerufen")); assertTrue(m.like.isNotEmpty())
    }
}
