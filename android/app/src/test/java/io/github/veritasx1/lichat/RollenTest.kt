package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.GroupRoles
import io.github.veritasx1.lichat.core.News
import io.github.veritasx1.lichat.core.Wish
import io.github.veritasx1.lichat.core.b64
import io.github.veritasx1.lichat.core.unhex
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Administrators in groups and leaving (core/Rollen.kt) – the twin of linux/tests/test_rollen.py. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class RollenTest : WithServer() {
    private val picture = b64(byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte()) + ByteArray(40) { 'x'.code.toByte() })

    private fun settled(vararg people: Account) = round(*people).forEach { (a, news) ->
        assertEquals(a.folder.name, emptyList<String>(), news.filter { it.kind == News.Kind.Problem }.map { it.text }) }

    @Test
    fun who_may_what() {
        val (cid, people) = group("erika", "max", "bernd")
        val (erika, max, bernd) = people
        val clara = person("clara")
        assertNull(max.roles.of(cid))
        assertTrue(max.roles.may(cid, Wish.Administer))
        erika.roles.set(cid, everybodyAdds = false, everybodyNames = false)
        settled(erika, max, bernd)
        for (a in people) assertEquals(GroupRoles(listOf("erika"), false, false), a.roles.of(cid))
        assertEquals(listOf("Du verwaltest diese Gruppe jetzt.", "Personen hinzufügen dürfen jetzt nur noch die Verwalter.", "Name und Bild der Gruppe ändern dürfen jetzt nur noch die Verwalter."), lines(erika, cid).takeLast(3))
        assertTrue("erika verwaltet diese Gruppe jetzt." in lines(max, cid))
        val before = messages(max, cid).size
        for (forbidden in listOf<() -> Unit>({ max.add(cid, listOf("clara")) }, { max.remove(cid, listOf("bernd")) }, { max.rename(cid, "Skat") }, { max.setGroupPicture(cid, null) },
            { max.roles.make(cid, "max") }, { max.roles.end(cid) })) assertTrue(fails(forbidden).message!!.contains("nur die Verwalter"))
        assertEquals(before to "Kegeln", messages(max, cid).size to max.chat(cid).getString("title"))
        reads(max, listOf(erika, bernd), cid, "geht weiter")
        erika.roles.make(cid, "max")
        settled(erika, max, bernd)
        assertEquals("erika hat dir die Verwaltung der Gruppe gegeben.", lines(max, cid).last())
        assertEquals("erika hat max die Verwaltung der Gruppe gegeben.", lines(bernd, cid).last())
        max.add(cid, listOf("clara")); max.rename(cid, "Skat"); max.roles.take(cid, "erika")
        settled(erika, max, bernd, clara)
        assertEquals(listOf("max"), clara.roles.of(cid)!!.admins)
        assertEquals("max hat dir die Verwaltung der Gruppe genommen.", lines(erika, cid).last())
        assertTrue(fails { max.roles.take(cid, "max") }.message!!.contains("mindestens einen"))
        max.remove(cid, listOf("erika"))
        settled(erika, max, bernd, clara)
        assertEquals("max", erika.chat(cid).getString("removed"))
        max.roles.end(cid)
        settled(max, bernd, clara)
        assertEquals("max hat die Verwaltung aufgehoben. Hier dürfen wieder alle alles ändern.", lines(clara, cid).last())
        bernd.rename(cid, "Doppelkopf")
        settled(max, clara)
        assertEquals("Doppelkopf", clara.chat(cid).getString("title"))
    }

    /** They are messages: whoever reads them passes over what the sender may not do. */
    @Test
    fun name_and_picture_of_a_changed_app() {
        val (cid, people) = group("erika", "max", "bernd")
        val (erika, max, bernd) = people
        erika.roles.set(cid, everybodyNames = false)
        settled(erika, max, bernd)
        val before = lines(bernd, cid)
        val good = picture.replace("eHh4", "eXl5")
        fun say(a: Account, type: String, vararg more: Pair<String, Any>) = a.groupMessage(cid, JSONObject().put("t", type).apply { more.forEach { put(it.first, it.second) } }, null)
        say(max, "titel", "titel" to "Meins")
        say(max, "gruppenbild", "bild" to picture)
        say(erika, "gruppenbild", "bild" to good)
        say(max, "gruppenbild", "bild" to picture, "bisher" to true)
        say(max, "roster", "devices" to max.chat(cid).getJSONObject("roster"), "title" to "Meins")
        settled(bernd)
        assertEquals("Kegeln" to good, bernd.chat(cid).getString("title") to bernd.chat(cid).getString("bild"))
        assertEquals(before + "erika hat das Gruppenbild geändert.", lines(bernd, cid))
        // but whoever comes in gets both from the one who took them in
        val clara = person("clara")
        settled(erika, max)
        max.add(cid, listOf("clara"))
        settled(max, clara, erika, bernd)
        assertEquals("Kegeln" to good, clara.chat(cid).getString("title") to clara.chat(cid).getString("bild"))
    }

    /** Its change is refused by everybody; asked for once more it says why. */
    @Test
    fun a_change_made_before_the_roles_came() {
        val (cid, people) = group("erika", "max", "bernd")
        val (erika, max, bernd) = people
        settled(erika, max, bernd)
        erika.roles.set(cid)
        assertTrue(fails { max.change(cid) { Account.Plan(max.device.removeMembers(cid.unhex(), listOf("bernd")), max.targets(cid), max.rosterCopy(cid).apply { remove("bernd") }) } }.message!!.contains("nur die Verwalter"))
        settled(erika, max, bernd)
        assertEquals(listOf("bernd", "erika", "max"), bernd.members(cid).sorted())
        reads(max, listOf(erika, bernd), cid, "alle noch da")
    }

    @Test
    fun my_own_devices_and_a_backup() {
        val (cid, people) = group("erika", "max", "bernd")
        val (erika, max, bernd) = people
        erika.roles.set(cid, everybodyAdds = false)
        settled(erika, max, bernd)
        val laptop = link(max, "laptop")
        settled(max, erika, bernd, laptop)
        assertEquals(listOf("erika"), laptop.roles.of(cid)!!.admins)
        reads(laptop, listOf(erika, max, bernd), cid, "vom Laptop")
        max.removeMyDevice(laptop.deviceId)
        settled(max, erika, bernd)
        assertEquals(1, keys(erika, cid, "max").size)
        val new = back(saveOf(erika))                 // an administrator, taken in by somebody who is none
        settled(max, new, bernd, max)
        reads(new, listOf(max, bernd), cid, "wieder da")
        new.roles.make(cid, "max")
        settled(max, bernd)
        assertEquals(listOf("erika", "max"), bernd.roles.of(cid)!!.admins)
    }

    @Test
    fun leaving() {
        val (cid, people) = group("erika", "max", "erika")
        val (erika, max, erika) = people
        erika.roles.set(cid)
        settled(erika, max, erika)
        assertEquals("erika" to null, erika.roles.successor(cid) to max.roles.successor(cid))
        erika.leave(cid, "max")
        settled(erika, max, erika)                     // erika takes her out and is no administrator
        assertEquals(listOf("erika hat dir die Verwaltung der Gruppe gegeben.", "erika hat die Unterhaltung verlassen."), lines(max, cid).takeLast(2))
        assertFalse(lines(erika, cid).any { "nicht mehr" in it })
        assertEquals(listOf("erika", "max") to listOf("max"), erika.members(cid).sorted() to erika.roles.of(cid)!!.admins)
        assertFalse(erika.chat(cid).has("abschiede"))
        assertNull(erika.turnOf(cid))
        max.leave(cid)
        settled(erika, max)
        assertEquals(listOf("erika") to listOf("erika"), erika.members(cid) to erika.roles.of(cid)!!.admins)
        erika.leave(cid)                               // the last one
    }

    @Test
    fun two_at_once_and_a_successor_who_has_left() {
        val (cid, people) = group("erika", "max", "bernd")
        val (erika, max, bernd) = people
        erika.roles.set(cid, listOf("erika", "max"))
        settled(erika, max, bernd)
        erika.leave(cid); max.leave(cid)              // has not heard of it yet
        settled(bernd, erika, max)
        assertEquals(listOf("bernd") to listOf("bernd"), bernd.members(cid) to bernd.roles.of(cid)!!.admins)
        val (erika, clara) = person("erika") to person("clara")
        val other = erika.start(listOf("clara", "bernd"), "Skat")
        settled(erika, clara, bernd)
        erika.roles.set(other)
        settled(erika, clara, bernd)
        clara.leave(other); erika.leave(other, "clara")
        settled(bernd, clara, bernd, erika, bernd, clara)
        assertEquals(listOf("bernd") to listOf("bernd"), bernd.members(other) to bernd.roles.of(other)!!.admins)
    }

    /** An administrator takes them out then, and nobody believes a goodbye of somebody else. */
    @Test
    fun no_goodbye_that_counts() {
        val (cid, people) = group("erika", "max", "erika")
        val (erika, max, erika) = people
        erika.roles.set(cid)
        settled(erika, max, erika)
        for (odd in listOf(b64(erika.device.goodbye(cid.unhex())), "???", 5, JSONObject.NULL)) max.groupMessage(cid, JSONObject().put("t", "verlassen").put("abschied", odd), null)
        erika.fetch()
        assertFalse(erika.chat(cid).has("abschiede"))
        assertEquals(3, erika.members(cid).size)
        settled(erika, erika, max)
        assertEquals(listOf("erika", "erika"), erika.members(cid).sorted())
    }

    @Test
    fun nobody_renews_without_a_reason() {
        val (cid, people) = group("erika", "max", "bernd")
        settled(*people.toTypedArray())
        assertEquals(emptyList<String>(), people[0].roles.tooOld(cid))
        val epoch = people[0].device.turn(cid.unhex()).epoch
        people.forEach { it.roles.again() }
        settled(*people.toTypedArray())
        assertEquals(epoch, people[0].device.turn(cid.unhex()).epoch)
    }
}
