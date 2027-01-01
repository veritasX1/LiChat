package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.GroupLinks
import io.github.veritasx1.lichat.core.groupInvited
import io.github.veritasx1.lichat.core.previewText
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** A link into a group (core/Gruppenlink.kt, 34cf8ab6) – the twin of linux/tests/test_gruppenlink.py; shared/gruppenlink/faelle.json. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class GruppenlinkTest : WithServer() {
    private fun plain(o: JSONObject?) = o?.keys()?.asSequence()?.associateWith { o.get(it) }?.toSortedMap()?.toString()
    private fun inside(a: Account, cid: String) = a.members(cid).sorted()
    private fun waiting(a: Account) = a.server.call("GET", "/v1/beitritte").getJSONArray("bitten").length()

    /** e1a70e45: a name in a link is a fact only for a person whose code I have compared, with their own keys in it. */
    @Test
    fun whoInvitesIsOnlyWhatTheLinkSays() {
        val erika = person("erika"); val max = person("max"); val lena = person("lena")
        val link = erika.start(listOf("max"), "Kegeln").let { erika.links.make(it) }.link
        assertFalse(lena.links.look(link).checked)
        lena.addContact("erika"); assertFalse("a contact, but never compared", lena.links.look(link).checked)
        lena.addContactLink(erika.contactLink()); assertTrue(lena.links.look(link).checked)
        val real = lena.links.look(link).said
        assertFalse(lena.links.namesAChecked(JSONObject(real.toString()).put("fp", "0".repeat(32)).put("konto", "0".repeat(32)), "erika"))
        assertFalse(lena.links.namesAChecked(real, "max"))
    }

    /** 3f182326: compared once is not compared for ever – blocked, here or on another device of mine, or other devices taken without the code. */
    @Test
    fun comparedNoLonger() {
        val erika = person("erika"); val max = person("max"); val lena = person("lena")
        val link = erika.start(listOf("max"), "Kegeln").let { erika.links.make(it) }.link
        fun compared() = lena.links.look(link).checked
        fun scan() { lena.addContactLink(erika.contactLink()); assertTrue(compared()) }
        scan(); lena.block("erika"); lena.block("erika", false); assertFalse("blockiert", compared())
        assertTrue("der Kontakt bleibt", lena.profiles.getJSONObject("kontakte").has("erika"))
        scan(); lena.lists.confirmAgain("erika"); assertFalse("ohne Code bestätigt", compared())
        scan(); lena.addContact("erika"); assertTrue("noch einmal dazu, ohne Code", compared())
        scan(); lena.lists.confirmAgain("erika", Account.contactAccount(erika.contactLink())); assertTrue("mit Code bestätigt", compared())
        val laptop = link(lena, "laptop"); repeat(5) { lena.fetch(); laptop.fetch() }
        laptop.addContactLink(erika.contactLink()); assertTrue(laptop.links.look(link).checked)
        lena.block("erika"); laptop.fetch(); assertTrue(laptop.blocked.has("erika")); lena.block("erika", false); laptop.fetch()
        assertFalse(laptop.blocked.has("erika")); assertFalse("vom anderen Gerät blockiert", laptop.links.look(link).checked)
    }

    @Test
    fun the_same_as_ubuntu() {
        val cases = JSONObject(File(repo, "shared/gruppenlink/faelle.json").readText())
        cases.getJSONArray("links").let { all -> (0 until all.length()).map { all.getJSONObject(it) } }.forEach {
            assertEquals(it.getString("name"), plain(it.optJSONObject("steht_drin")), plain(GroupLinks.parse(it.getString("link")))) }
        cases.getJSONArray("bitten").let { all -> (0 until all.length()).map { all.getJSONObject(it) } }.forEach {
            assertEquals(it.getString("name"), plain(it.optJSONObject("gelesen")), plain(GroupLinks.asked(it.optJSONObject("bitte")))) }
        assertNull(groupInvited("Hier: https://a.example/g#abc"))
    }

    @Test
    fun ask_and_let_in() {
        val (cid, people) = group("erika", "max", "bernd")
        val (erika, max, bernd) = people
        val lena = person("lena").also { it.setName("Lena", "Mustermann"); it.fetch() }
        assertNull(erika.links.of(cid))
        val link = erika.links.make(cid)
        assertEquals(link, erika.links.of(cid))
        assertEquals("Einladung in die Gruppe „Kegeln“", previewText(link.link))
        val seen = lena.links.look(link.uri)
        assertEquals(listOf("Kegeln", "erika", null, false), listOf(seen.group, seen.name, seen.chat, seen.waiting))
        assertNull(lena.links.ask(link.link))
        assertEquals(listOf("Kegeln" to "erika"), lena.links.joining.map { it.group to it.from })
        assertTrue(lena.links.look(link.link).waiting)
        assertEquals(listOf(true, true, false), listOf(link.link, link.uri, "Hallo").map(lena.links::waits))
        lena.links.ask(link.link)                    // once more: still one
        erika.fetch()
        val one = erika.links.joins.single()
        assertEquals(listOf("lena", "Lena Mustermann", false, cid), listOf(one.name, one.shown, one.out, one.chat))
        assertEquals(listOf("bernd", "erika", "max"), inside(erika, cid))
        assertEquals(cid, erika.links.accept(one.id))
        assertEquals(listOf("bernd", "erika", "lena", "max") to 0, inside(erika, cid) to erika.links.joins.size)
        assertEquals("Du hast Lena Mustermann hinzugefügt.", erika.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }.getString("text"))
        assertFalse(erika.profiles.optJSONObject("kontakte")?.has("lena") == true)
        round(erika, max, bernd, lena)
        assertFalse(lena.links.waits(link.link))
        assertEquals("Kegeln" to 0, lena.title(cid) to lena.links.joining.size)
        assertEquals(cid, lena.links.ask(link.link))
        reads(lena, listOf(erika, max), cid, "Hallo zusammen")
        assertTrue(fails { erika.links.look(link.link) }.message!!.contains("eigener Link"))
        assertTrue(fails { lena.links.look(link.link.dropLast(9)) }.message!!.contains("fehlt ein Teil"))
        assertTrue(fails { erika.links.accept(one.id) }.message!!.contains("schon beantwortet"))
    }

    @Test
    fun nobody_asked_but_about_who_was_taken_out() {
        val (cid, people) = group("erika", "max", "bernd")
        val (erika, max, bernd) = people
        val lena = person("lena")
        val link = erika.links.make(cid, confirm = false).link
        lena.links.ask(link); erika.fetch()
        assertTrue("lena" in inside(erika, cid))
        round(erika, max, bernd, lena)
        max.remove(cid, listOf("lena"))
        round(erika, max, bernd, lena)
        lena.links.ask(link); erika.fetch()
        assertTrue(erika.links.joins.single().out)
        assertFalse("lena" in inside(erika, cid))
        erika.links.accept(erika.links.joins.single().id)
        round(erika, max, bernd, lena)
        assertFalse(erika.chat(cid).has("draussen"))
        lena.leave(cid)                              // by herself: comes back by the link
        round(erika, max, bernd, lena)
        lena.links.ask(link); erika.fetch()
        assertTrue("lena" in inside(erika, cid))
    }

    @Test
    fun declined_blocked_taken_back_and_over() {
        val (cid, people) = group("erika", "max", "bernd")
        val erika = people[0]
        val lena = person("lena"); val moritz = person("moritz")
        val link = erika.links.make(cid).link
        lena.links.ask(link); erika.fetch()
        erika.links.decline(erika.links.joins.single().id, block = true)
        lena.links.stopWaiting(lena.links.joining.single().id)
        lena.links.ask(link); erika.fetch()
        assertEquals(0 to 0, erika.links.joins.size to waiting(erika))
        moritz.links.ask(link); erika.fetch()
        assertEquals(1, erika.links.joins.size)
        erika.links.drop(cid)
        assertEquals(listOf(0, null, 0), listOf(erika.links.joins.size, erika.links.of(cid), waiting(erika)))
        val new = erika.links.make(cid, confirm = false, days = 7).link
        person("clara").links.ask(link); erika.fetch()
        assertFalse("clara" in inside(erika, cid))
        erika.links.ahead = 8 * 86400
        moritz.links.ask(new); erika.fetch()
        assertFalse("moritz" in inside(erika, cid))
        assertNull(erika.links.of(cid))
        assertFalse(erika.links.any)
    }

    /** The link of somebody who may not add people any more lets nobody in. */
    @Test
    fun who_may() {
        val (cid, people) = group("erika", "max", "bernd")
        val (erika, max, bernd) = people
        val link = max.links.make(cid, confirm = false).link
        round(erika, max, bernd)
        erika.roles.set(cid, everybodyAdds = false)
        round(erika, max, bernd)
        person("lena").links.ask(link); max.fetch()
        assertEquals(listOf("bernd", "erika", "max") to 0, inside(max, cid) to max.links.joins.size)
        assertTrue(fails { max.links.make(cid) }.message!!.contains("nur die Verwalter"))
    }

    /** Every contact of Lena knows her name and fingerprint; without a signature of one of her devices she does not come in. */
    @Test
    fun not_in_somebody_elses_name() {
        val (cid, people) = group("erika", "max", "bernd")
        val erika = people[0]
        val lena = person("lena"); val thief = person("moritz")
        val link = erika.links.make(cid, confirm = false).link
        val said = GroupLinks.parse(link)!!
        val fp = Account.parseContactUri(lena.contactLink())!!.third
        fun request(device: Account, name: String) {
            val key = io.github.veritasx1.lichat.core.unb64(said.getString("key")); val value = io.github.veritasx1.lichat.core.unb64(said.getString("wert"))
            val packet = uniffi.lichat_core.sealRequest(key, "erika", JSONObject().put("t", "beitritt").put("wert", said.getString("wert")).put("name", "lena").put("anzeige", "Lena")
                .put("fp", fp).put("konto", Account.contactAccount(lena.contactLink())).put("siegel", io.github.veritasx1.lichat.core.b64(device.device.joinRequest(key, value, name))).toString().toByteArray())
            thief.server.call("POST", "/v1/beitritte/an", JSONObject().put("name", "erika").put("paket", io.github.veritasx1.lichat.core.b64(packet)).put("zu", Account.random64().take(16)))
            erika.fetch()
        }
        request(thief, "lena"); request(thief, "moritz"); request(lena, "moritz")
        assertEquals(listOf("bernd", "erika", "max") to 0, inside(erika, cid) to erika.links.joins.size + waiting(erika))
        request(lena, "lena")
        assertTrue("lena" in inside(erika, cid))
    }

    @Test
    fun my_other_device() {
        val (cid, people) = group("erika", "max", "bernd")
        val (erika, max, bernd) = people
        val laptop = link(erika, "laptop")
        round(erika, laptop, max, bernd)
        val link = erika.links.make(cid)
        val lena = person("lena")
        lena.links.ask(link.link)
        round(laptop, times = 2)
        assertEquals(link.link, laptop.links.of(cid)!!.link)
        laptop.links.accept(laptop.links.joins.single().id)
        round(erika, laptop, max, bernd, lena)
        assertEquals(0, erika.links.joins.size)
        assertTrue("lena" in inside(erika, cid))
        laptop.links.drop(cid)
        erika.fetch()
        assertNull(erika.links.of(cid))
    }

    /** Asked between two waits: the next one does not wait. */
    @Test
    fun between_two_waits() {
        val (cid, people) = group("erika", "max", "bernd")
        val erika = people[0]
        val link = erika.links.make(cid).link
        erika.fetch()
        person("lena").links.ask(link)
        val began = System.currentTimeMillis()
        erika.fetch(10)
        assertTrue(System.currentTimeMillis() - began < 5000)
        assertEquals("lena", erika.links.joins.single().name)
    }

    /** With Ubuntu on the other side, in both directions. */
    @Test
    fun with_ubuntu() {
        val (cid, people) = group("erika", "max", "bernd")
        val (erika, max, bernd) = people
        val link = erika.links.make(cid).link
        val script = """
import sys
sys.path.insert(0, "${File(repo, "linux").absolutePath}")
from lichat.account import Account
for line in sys.stdin:
    try: print(eval(line), flush=True)
    except Exception as e: print("Fehler", repr(e), flush=True)
"""
        val ubuntu = ProcessBuilder("python3", "-W", "ignore", "-c", script).redirectError(ProcessBuilder.Redirect.to(File(root, "ubuntu.log"))).start()
        try {
            val said = ubuntu.inputStream.bufferedReader()
            fun run(python: String): String { ubuntu.outputStream.apply { write((python + "\n").toByteArray()); flush() }; return said.readLine() }
            run("globals().update(lena=Account.register(__import__('pathlib').Path('${root.absolutePath}/ubuntu'), '$url', '${serverSide("store.create_invite()")}', 'lena'))")
            assertEquals("None", run("lena.ask_to_join('$link')"))
            erika.fetch()
            erika.links.accept(erika.links.joins.single().id)
            round(erika, max, bernd)
            assertEquals("Kegeln", run("[lena.fetch(), lena.fetch(), lena.title('$cid')][-1]"))
            val theirs = run("lena.make_group_link('$cid', ask=False)['link']")
            val moritz = person("moritz")
            assertEquals("Kegeln" to "lena", moritz.links.look(theirs).let { it.group to it.name })
            moritz.links.ask(theirs)
            run("lena.fetch()")
            round(erika, moritz)
            assertTrue("moritz" in inside(erika, cid))
        } finally { ubuntu.destroy() }
    }
}
