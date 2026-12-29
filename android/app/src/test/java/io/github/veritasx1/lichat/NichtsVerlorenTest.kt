package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.NOT_FOLLOWED
import io.github.veritasx1.lichat.core.TAKEN_IN_AGAIN
import io.github.veritasx1.lichat.core.finishTogether
import io.github.veritasx1.lichat.core.unhex
import io.github.veritasx1.lichat.core.writeTogether
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** Wherever the app ends while it saves, and whatever comes in the wrong order: no message is gone. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class NichtsVerlorenTest : WithServer() {
    private val names = listOf("state.bin", "chats.bin", "profile.bin")
    private fun again(a: Account) = Account(a.folder, KeyVault.Plain.load(a.folder)!!)

    /** The files as they lie there at every moment of a save. */
    @Test
    fun ended_at_any_moment() {
        val old = names.map { it to "alt $it".toByteArray() }; val new = names.map { it to "neu $it".toByteArray() }
        fun read(f: File) = names.map { String(File(f, it).readBytes()) }.map { it.substringBefore(' ') }.toSet()
        for (step in 0..7) { val f = File(root, "stand$step").apply { mkdirs() }; writeTogether(f, old)
            for (n in 0 until minOf(step, 3)) File(f, names[n] + ".neu").writeBytes(new[n].second)
            if (step > 3) File(f, "stand.fertig").writeText(new.joinToString("\n") { (n, d) -> "$n ${sum(d)}" })
            for (n in 0 until step - 4) assertTrue(File(f, names[n] + ".neu").renameTo(File(f, names[n])))
            finishTogether(f, names); assertEquals("$step", setOf(if (step > 3) "neu" else "alt"), read(f)); assertEquals("$step", names.toSet(), f.list()!!.toSet())
            writeTogether(f, old); assertEquals(setOf("alt"), read(f)) }
    }

    private fun sum(data: ByteArray) = java.security.MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }

    /** After a power cut: the mark of the save before is still there, beside half of the next one. */
    @Test
    fun an_old_mark_takes_over_nothing() {
        val f = File(root, "strom").apply { mkdirs() }; val old = names.map { it to "alt $it".toByteArray() }; writeTogether(f, old)
        File(f, "stand.fertig").writeText(old.joinToString("\n") { (n, d) -> "$n ${sum(d)}" }); File(f, "state.bin.neu").writeText("hal")
        finishTogether(f, names); assertEquals("alt state.bin", File(f, "state.bin").readText()); assertEquals(names.toSet(), f.list()!!.toSet())
    }

    /** The core's state is there, the message is not yet: read again after the start. */
    @Test
    fun a_message_fetched_when_the_app_ended() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; erika.send(cid, "wichtig")
        val before = names.associateWith { File(max.folder, it).readBytes() }
        assertTrue(File(max.folder, "chats.bin.neu").mkdirs() && File(max.folder, "chats.bin.neu/im Weg").createNewFile())          // the second file cannot be written: as if it ended here
        try { max.fetch(); fail("muss scheitern") } catch (_: Exception) { }
        for ((name, was) in before) assertArrayEquals(name, was, File(max.folder, name).readBytes())
        File(max.folder, "chats.bin.neu").deleteRecursively()
        val back = again(max); round(back); assertTrue("wichtig" in texts(back, cid)); assertFalse(lines(back, cid).any { "entschlüsselt" in it })
    }

    /** Same server: the change is missing, and there is no connection for a moment. */
    @Test
    fun a_message_after_a_missing_change() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; person("moritz")
        erika.add(cid, listOf("moritz")); serverSide("[store.db.execute('DELETE FROM messages'), store.db.commit()]"); erika.send(cid, "wichtig")
        serverSide("broken.__setitem__(0, '/v1/ordnung/')"); max.fetch(); assertFalse("wichtig" in texts(max, cid)); assertTrue(max.profiles.has("voraus")); io.github.veritasx1.lichat.core.AHEAD_MS = 0; try { round(max) } finally { io.github.veritasx1.lichat.core.AHEAD_MS = 60_000 }
        assertTrue("wichtig" in texts(max, cid)); assertFalse(lines(max, cid).any { "entschlüsselt" in it })
    }

    /** More than fits is not kept: one line says so, and everything else goes on. */
    @Test
    fun too_much_after_a_missing_change() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; person("moritz"); val alone = erika.start(listOf("max")); round(max, erika)
        erika.add(cid, listOf("moritz")); serverSide("[store.db.execute('DELETE FROM messages'), store.db.commit()]")
        serverSide("broken.__setitem__(0, '/v1/ordnung/')"); erika.send(cid, "wichtig"); max.fetch(); assertTrue(max.profiles.has("voraus"))
        max.profiles.getJSONArray("voraus").let { v -> while (v.length() < io.github.veritasx1.lichat.core.AHEAD_COUNT) v.put(org.json.JSONObject(v.getJSONObject(0).toString())) }
        repeat(3) { erika.send(cid, "noch $it") }; erika.send(alone, "geht weiter"); round(max)
        assertEquals(io.github.veritasx1.lichat.core.AHEAD_COUNT, max.profiles.getJSONArray("voraus").length()); assertTrue("geht weiter" in texts(max, alone))
        assertEquals(1, lines(max, cid).count { "entschlüsselt" in it }); serverSide("broken.__setitem__(0, None)")
    }

    /** The news are told before anything else is asked: another server may be slow, or the app may end. */
    @Test
    fun told_before_everything_else() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; round(max, erika); erika.send(cid, "hallo"); val back = again(max)
        val told = mutableListOf<String>()
        val rest = back.fetch { news -> told += news.map { it.text }; serverSide("counted.clear()") }; assertTrue("the rest comes after", (serverSide("len(counted)").trim().toInt()) > 0)
        assertEquals(listOf("hallo"), told); assertFalse(rest.any { it.text == "hallo" })
    }

    /** Taken in again: who did it is said, and whether it was allowed. */
    @Test
    fun taken_in_again() {
        val (cid, p) = group("erika", "max", "bernd"); val (erika, max, bernd) = p
        fun taken(by: Account) { val key = bernd.device.identityKey(); val fresh = bernd.device.keyPackages(1u); bernd.save()
            val made = by.device.takeInAgain(cid.unhex(), listOf(key), fresh); by.device.withdraw(cid.unhex()); by.save()
            by.server.call("POST", "/v1/messages", org.json.JSONObject().put("to", org.json.JSONArray().put(bernd.deviceId)).put("blob", io.github.veritasx1.lichat.core.b64(byteArrayOf('W'.code.toByte()) + made.welcome))) }
        erika.roles.set(cid, listOf("erika"), false, false); round(erika, max, bernd)
        serverSide("[store.db.execute('DELETE FROM messages'), store.db.commit()]")          // bernd's device never hears of it and has everybody as before
        taken(max); bernd.fetch(); assertTrue(lines(bernd, cid).toString(), lines(bernd, cid).last().endsWith(TAKEN_IN_AGAIN) && lines(bernd, cid).last().startsWith("max"))
        erika.roles.set(cid, listOf("erika"), true, false); max.fetch(); serverSide("[store.db.execute('DELETE FROM messages'), store.db.commit()]")
        taken(max); bernd.fetch(); assertEquals("max $NOT_FOLLOWED", lines(bernd, cid).last())
    }
}
