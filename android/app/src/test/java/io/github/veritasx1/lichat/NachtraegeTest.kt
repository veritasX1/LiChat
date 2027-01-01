package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.NOT_WITH_THEM
import io.github.veritasx1.lichat.core.endPoll
import io.github.veritasx1.lichat.core.pollResult
import io.github.veritasx1.lichat.core.pollUntold
import io.github.veritasx1.lichat.core.sendPoll
import io.github.veritasx1.lichat.core.vote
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
    private val picture = byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte(), 1, 2, 3)
    private fun name(a: Account, cid: String) = a.chat(cid).optString("title")
    private fun pinned(a: Account, cid: String) = a.pinnedMessage(cid)?.optString("mid")
    /** 731254d6: the name, the picture and the pinned message of a group. */
    @Test
    fun a_group_without_a_connection() {
        val (cid, p, m) = talk(); val (erika, max, otto) = p; down(true)
        for (job in listOf({ erika.rename(cid, "Chor") }, { erika.rename(cid, "Kirchenchor") }, { erika.setGroupPicture(cid, picture) }, { erika.pinMessage(cid, m.like) }, { erika.reportScreenshot(cid, m.back) })) assertEquals(NOT_WITH_THEM, fails { job() }.message)
        assertEquals("only the last name", 4, open(erika)); assertEquals("Kirchenchor", name(erika, cid)); val anew = again(erika); assertEquals("Kirchenchor", name(anew, cid)); down(false)
        assertEquals(4, later(anew)); assertEquals(0, open(anew))
        for (a in listOf(max, otto)) {
            a.fetch(); assertEquals("Kirchenchor", name(a, cid)); assertEquals(m.like, pinned(a, cid)); assertEquals(io.github.veritasx1.lichat.core.b64(picture), a.chat(cid).optString("bild"))
            for (said in listOf("genannt", "Gruppenbild", "angeheftet", "Bildschirmfoto")) assertEquals(said, 1, lines(a, cid).count { said in it })
        }
        assertEquals("once here", 1, lines(anew, cid).count { "Kirchenchor" in it }); down(true); fails { anew.pinMessage(cid, null) }; down(false); later(anew); max.fetch(); assertNull(pinned(max, cid))
    }
    /** The server had it, only its answer got lost. */
    @Test
    fun a_group_name_that_comes_twice() {
        val (cid, p, _) = talk(); val (erika, max, _) = p; serverSide("lost.__setitem__(0, '/v1/messages')"); fails { erika.rename(cid, "Chor") }
        assertEquals(1, later(erika)); max.fetch(); assertEquals("Chor", name(max, cid)); assertEquals(1, lines(max, cid).count { "Chor" in it })
    }
    /** Two change it: whoever did it last, and all end with the same. */
    @Test
    fun two_names_for_one_group() {
        val (cid, p, m) = talk(); val (erika, max, otto) = p
        for (a in p) { val from = a.status.uptime(); val began = System.nanoTime(); a.status.uptime = { from + (System.nanoTime() - began) / 1e9 } }          // Robolectric's own stands still
        max.rename(cid, "früher"); max.pinMessage(cid, m.fix); Thread.sleep(2100); down(true); fails { erika.rename(cid, "später") }; fails { erika.pinMessage(cid, m.like) }; down(false); erika.fetch(); later(erika); round(erika, max, otto)
        for (a in p) { assertEquals(a.folder.name, "später", name(a, cid)); assertEquals(a.folder.name, m.like, pinned(a, cid)) }
        down(true); fails { erika.rename(cid, "zuerst") }; down(false); Thread.sleep(2100); max.rename(cid, "danach"); erika.fetch(); assertEquals(0, open(erika)); later(erika); round(erika, max, otto)
        for (a in p) assertEquals(a.folder.name, "danach", name(a, cid))
    }
    /** The break was short, so nothing was fetched before mine went out: what they did after me must count all the same. */
    @Test
    fun what_i_missed_comes_first() {
        val (cid, p, _) = talk(); val (erika, max, otto) = p; down(true); fails { erika.rename(cid, "zuerst") }; down(false); Thread.sleep(2100); max.rename(cid, "danach")
        later(erika); round(erika, max, otto); for (a in p) assertEquals(a.folder.name, "danach", name(a, cid)); assertEquals(0, open(erika))
    }
    /** Their hello to the new one carries the old name: mine is kept and goes out. */
    @Test
    fun somebody_comes_in_meanwhile() {
        val (cid, p, _) = talk(); val (erika, max, otto) = p; val clara = person("clara"); down(true); fails { erika.rename(cid, "Chor") }; down(false)
        max.add(cid, listOf("clara")); erika.fetch(); assertEquals("Chor", name(erika, cid)); later(erika); round(erika, max, otto, clara); for (a in p + clara) assertEquals(a.folder.name, "Chor", name(a, cid))
    }
    /** Pinned, and then taken back: the note about the pin does not go with it. */
    @Test
    fun a_pin_is_no_part_of_the_message() {
        val (cid, p, m) = talk(); val (erika, max, _) = p; max.pinMessage(cid, m.fix); erika.fetch(); down(true); fails { erika.pinMessage(cid, m.back) }; fails { erika.unsend(cid, m.back) }; down(false); later(erika); max.fetch()
        assertEquals(0, open(erika)); assertNull(pinned(erika, cid)); assertNull(pinned(max, cid))
        // … and one they never had: what was pinned before must not stay there
        max.pinMessage(cid, m.fix); erika.fetch(); down(true); runCatching { erika.send(cid, "nie") }; val never = mid(erika, cid, "nie"); erika.pinMessage(cid, never); assertEquals("waits for the message itself", 1, open(erika)); runCatching { erika.unsend(cid, never) }
        down(false); later(erika); later(erika); max.fetch(); assertEquals(0, open(erika)); assertNull(pinned(erika, cid)); assertNull(pinned(max, cid))
    }
    /** Not mine to change any more when the connection is back: the old name is here again. */
    @Test
    fun no_longer_allowed_to_name_it() {
        val (cid, p, _) = talk(); val (erika, max, otto) = p; val old = name(max, cid); down(true); fails { max.rename(cid, "verboten") }; down(false)
        erika.roles.set(cid, everybodyNames = false); later(max); assertEquals(1, lines(max, cid).count { "nicht mehr ändern" in it }); assertEquals(0, open(max)); assertEquals(old, name(max, cid)); round(erika, max, otto); for (a in p) assertEquals(old, name(a, cid))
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

    // ---- a one-time picture, opened while the way is gone: on my other device and for the sender it is so all the same (731254d6), as OpenedOnce on Ubuntu
    private class Once(val cid: String, val mid: String, val adele: Account, val phone: Account, val tablet: Account)
    private fun once(): Once {
        val (cid, p) = group("adele", "erika"); val (adele, phone) = p; val tablet = link(phone, "tablet"); round(phone, tablet, adele)
        adele.sendAttachment(cid, picture, "e.jpg", "image/jpeg", "bild", once = true); phone.fetch(); tablet.fetch()
        return Once(cid, messages(adele, cid).last().getString("mid"), adele, phone, tablet)
    }
    private fun state(a: Account, o: Once) = a.onceState(a.findMessage(o.cid, o.mid)!!)
    private fun attachment(o: Once) = o.adele.findMessage(o.cid, o.mid)!!.getJSONObject("anhang").getString("id")
    private fun told(o: Once, phone: Account = o.phone) {
        later(phone); for (a in listOf(phone, o.tablet, o.adele)) a.fetch()
        assertEquals("geoeffnet", state(phone, o)); assertEquals("geoeffnet", state(o.tablet, o)); fails { o.tablet.openOnce(o.cid, o.mid) }
        assertTrue(o.adele.findMessage(o.cid, o.mid)!!.getJSONObject("geoeffnet_von").has("erika"))
        assertFalse("everybody has seen it", File(root, "server/anhaenge/${attachment(o)}").exists()); assertEquals(0, open(phone))
    }

    @Test
    fun opened_and_the_way_is_gone() {
        for (path in listOf("gesehen", "messages")) {
            val o = once().also { serverSide("lost.__setitem__(0, '" + (if (path == "gesehen") "/v1/anhaenge/${attachment(it)}/gesehen" else "/v1/messages") + "')") }
            assertArrayEquals("loaded, so it is shown ($path)", picture, o.phone.openOnce(o.cid, o.mid)); if (path == "messages") assertEquals(1, open(again(o.phone))); told(o)
            stop(); start()
        }
    }
    @Test
    fun opened_and_ended_before_anything_was_said() { val o = once(); assertTrue(o.phone.markOpened(o.cid, o.mid)); told(o, again(o.phone)) }
    @Test
    fun opened_and_deleted_here() {
        val o = once(); down(true); fails { o.phone.onceOpened(o.cid, o.mid) }; o.phone.deleteMessage(o.cid, o.mid); down(false)
        later(o.phone); o.tablet.fetch(); assertEquals("geoeffnet", state(o.tablet, o))
    }
    /** The clock here is ten minutes ahead: what somebody named it after me still counts. */
    @Test
    fun a_clock_that_is_ahead() {
        val (cid, p, _) = talk(); val (erika, max, _) = p
        serverSide("setattr(store, 'clock', lambda: __import__('time').time() - 600)"); round(*p.toTypedArray())
        down(true); fails { erika.rename(cid, "Garten") }; fails { erika.pinMessage(cid, null) }
        val notes = erika.profiles.getJSONArray("nachtraege").let { l -> (0 until l.length()).map { l.getJSONObject(it).getJSONObject("nachricht") } }
        assertTrue("by my server's clock", notes.all { it.has("mid") && it.getLong("at") < System.currentTimeMillis() / 1000 - 500 }); down(false)
        Thread.sleep(1100); max.rename(cid, "Ausflug"); later(erika); round(*p.toTypedArray()); for (a in p) assertEquals("Ausflug", name(a, cid))
    }

    private fun poll(erika: Account, vararg others: Account, cid: String): String {
        erika.sendPoll(cid, "Wann?", listOf("Samstag", "Sonntag"), false); others.forEach { it.fetch() }; return messages(erika, cid).last().getString("mid")
    }
    private fun votes(a: Account, cid: String, mid: String) = a.pollResult(a.findMessage(cid, mid)!!)
    /** No way at all, or only the server's answer got lost: then it counted for everybody but me (41729119). */
    private fun off(lost: Boolean) { if (lost) serverSide("lost.__setitem__(0, '/v1/messages')") else down(true) }

    @Test
    fun a_vote_whose_answer_got_lost() {
        val (cid, p) = group("erika", "max"); val erika = p[0]; var max = p[1]
        for (lost in listOf(true, false)) {
            val mid = poll(erika, max, cid = cid)
            for (choice in listOf(0, 1)) { off(lost); assertEquals(NOT_WITH_THEM, fails { max.vote(cid, mid, listOf(choice)) }.message) }
            assertEquals(mapOf("max" to listOf(1)), votes(max, cid, mid)); assertEquals("only the last one", 1, open(max))
            assertEquals("Deine Stimme ist noch nicht bei den anderen.", max.pollUntold(cid, max.findMessage(cid, mid)!!)); down(false)
            max = again(max); assertEquals(1, later(max)); erika.fetch()
            for (a in listOf(erika, max)) assertEquals("$lost", mapOf("max" to listOf(1)), votes(a, cid, mid))
            assertNull(max.pollUntold(cid, max.findMessage(cid, mid)!!)); assertEquals(0, open(max))
        }
    }

    @Test
    fun the_end_of_a_poll_whose_answer_got_lost() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p
        for (lost in listOf(true, false)) {
            val mid = poll(erika, max, cid = cid); max.vote(cid, mid, listOf(0)); erika.fetch()
            off(lost); fails { erika.vote(cid, mid, listOf(1)) }; off(lost); assertEquals(NOT_WITH_THEM, fails { erika.endPoll(cid, mid) }.message)
            assertEquals("Das Ende ist noch nicht bei den anderen.", erika.pollUntold(cid, erika.findMessage(cid, mid)!!)); fails { erika.vote(cid, mid, listOf(0)) }; down(false)
            assertEquals(2, later(erika)); round(erika, max)
            assertEquals(erika.findMessage(cid, mid)!!.getJSONObject("umfrage_ende").toString(), max.findMessage(cid, mid)!!.getJSONObject("umfrage_ende").toString())
            for (a in p) assertEquals("$lost", mapOf("erika" to listOf(1), "max" to listOf(0)), votes(a, cid, mid))
        }
    }
}
