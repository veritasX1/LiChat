package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.NOT_FOLLOWED
import io.github.veritasx1.lichat.core.NO_SPACE
import io.github.veritasx1.lichat.core.TAKEN_IN_AGAIN
import io.github.veritasx1.lichat.core.finishTogether
import io.github.veritasx1.lichat.core.saidOf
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

    /** No room while the mailbox is read: nothing is acknowledged, no message passes for one nobody can read, and with room again all of it is there. */
    @Test
    fun no_room_while_reading() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; var tablet = link(erika, "tablet"); round(erika, tablet, max, times = 4)
        erika.send(cid, "da"); tablet.fetch(); assertEquals(listOf("da"), texts(tablet, cid).takeLast(1))
        for ((nr, file) in names.withIndex()) {
            max.send(cid, "vorher $nr"); erika.status.mute("max", nr % 2 == 0); erika.markRead(cid); erika.send(cid, "danach $nr")
            fun waiting() = serverSide("len(store.fetch('${tablet.deviceId}'))").toInt()
            val there = waiting(); assertTrue(there >= 3)
            File(tablet.folder, "$file.neu/da").mkdirs()
            assertTrue(file, runCatching { tablet.fetch() }.isFailure); assertEquals("$file: nothing acknowledged", there, waiting())
            File(tablet.folder, "$file.neu").deleteRecursively()
            // the same app goes on, or it was closed meanwhile
            for (closed in if (nr == 1) listOf(true) else listOf(false, true)) { val one = if (closed) again(tablet) else tablet; repeat(3) { one.fetch() }
                assertEquals(file, listOf("vorher $nr", "danach $nr"), texts(one, cid).takeLast(2)); assertTrue(texts(one, cid).none { "lesen" in it && "nicht" in it }); tablet = one }
        }
    }

    /** 8097d04c: no room just when something is sent: then it is not there, with a clock or without, and what was typed is still the draft. Sent once more
     *  it arrives once. */
    @Test
    fun no_room_while_sending() {
        val (cid, p) = group("erika", "max"); var erika = p[0]; val max = p[1]; round(erika, max, times = 2); val photo = ByteArray(2000) { it.toByte() }
        for ((nr, file) in names.withIndex()) for (closed in listOf(false, true)) {
            val text = "wichtig $nr $closed"; erika.setDraft(cid, text); val before = texts(erika, cid); val outbox = File(erika.folder, "anhaenge").list().orEmpty().toSet()
            File(erika.folder, "$file.neu/da").mkdirs()
            assertTrue(runCatching { erika.send(cid, text, begun = text, defer = true) }.isFailure); assertTrue(runCatching { erika.sendAttachment(cid, photo, "a.txt", "text/plain", "datei", defer = true) }.isFailure)
            assertEquals(before, texts(erika, cid)); assertEquals(text, erika.draft(cid)); assertEquals(outbox, File(erika.folder, "anhaenge").list().orEmpty().toSet())
            File(erika.folder, "$file.neu").deleteRecursively(); if (closed) erika = again(erika); assertEquals(before, texts(erika, cid)); assertEquals(text, erika.draft(cid))
            erika.send(cid, text, begun = erika.draft(cid)); assertEquals("", erika.draft(cid)); erika.resendFailed(); repeat(2) { max.fetch() }
            assertEquals(1, texts(max, cid).count { it == text })
        }
        val note = erika.openNotes(); val were = texts(erika, note); File(erika.folder, "chats.bin.neu/da").mkdirs(); assertTrue(runCatching { erika.send(note, "Notiz") }.isFailure)
        assertEquals(were, texts(erika, note)); File(erika.folder, "chats.bin.neu").deleteRecursively(); erika.send(note, "Notiz"); assertEquals(were + "Notiz", texts(again(erika), note))
    }

    /** 5710e3f1: new photos in the draft, and no room for them: those of before stay. */
    /** The first attachment ever, and no room even for its folder: that is said, not that a file is gone. */
    @Test
    fun no_room_for_the_folder() {
        val (cid, people) = group("erika", "max"); val erika = people[0]; val before = messages(erika, cid).size
        val folder = File(erika.folder, "anhaenge"); folder.deleteRecursively(); folder.writeText("im Weg")
        assertEquals(NO_SPACE, saidOf(fails { erika.sendAttachment(cid, ByteArray(50), "a.m4a", "audio/mp4", "sprache", 2.0, defer = true) }))
        assertEquals(before, messages(erika, cid).size); folder.delete()
        erika.sendAttachment(cid, ByteArray(50), "a.m4a", "audio/mp4", "sprache", 2.0); assertEquals(before + 1, messages(erika, cid).size)
    }

    @Test
    fun no_room_for_draft_photos() {
        val (cid, p) = group("erika", "max"); val erika = p[0]
        fun photo(n: Int) = Account.DraftPhoto(ByteArray(500) { n.toByte() }, "$n.jpg", "image/jpeg")
        fun there() = again(erika).draftPhotos(cid).map { it.name }
        erika.setDraftPhotos(cid, listOf(photo(1), photo(2))); assertEquals(listOf("1.jpg", "2.jpg"), there())
        val dir = File(erika.folder, "entwuerfe").listFiles()!!.single(); val files = dir.list()!!.toSet(); File(dir, "liste.bin.tmp/da").mkdirs()
        assertTrue(runCatching { erika.setDraftPhotos(cid, listOf(photo(1), photo(2), photo(3))) }.isFailure); assertEquals(listOf("1.jpg", "2.jpg"), there()); assertEquals(files, dir.list()!!.toSet() - "liste.bin.tmp")
        File(dir, "liste.bin.tmp").deleteRecursively(); erika.setDraftPhotos(cid, listOf(photo(3))); assertEquals(listOf("3.jpg"), there()); assertEquals(2, dir.list()!!.size)
        erika.setDraftPhotos(cid, emptyList()); assertEquals(emptyList<String>(), there())
    }

    /** d4840b5a: an unchanged history is not written again – and is one of the set all the same, wherever it ends. */
    @Test
    fun what_is_the_same_stays_as_it_lies() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; erika.send(cid, "eins"); erika.save(); val chats = File(erika.folder, "chats.bin")
        val was = chats.readBytes(); erika.save(); assertEquals(listOf("state.bin"), erika.wrote); assertArrayEquals(was, chats.readBytes()); assertFalse(File(erika.folder, "stand.fertig").exists())
        erika.setDraft(cid, "angefangen"); assertEquals(listOf("state.bin", "chats.bin"), erika.wrote)
        chats.setLastModified(1_700_000_000_000); erika.save(); assertTrue("somebody touched it", "chats.bin" in erika.wrote); erika.save(); assertEquals(listOf("state.bin"), erika.wrote)
        chats.writeBytes(was); erika.save(); assertTrue("somebody else wrote it", "chats.bin" in erika.wrote); assertEquals("angefangen", again(erika).draft(cid))
        val fresh = again(erika); fresh.save(); assertTrue("all of it after a start", fresh.wrote.containsAll(names))
        // it cannot be brought to its end: nothing is taken for written
        assertTrue(File(fresh.folder, "state.bin.neu").mkdirs() && File(fresh.folder, "state.bin.neu/im Weg").createNewFile())
        try { fresh.save(); fail("muss scheitern") } catch (_: Exception) { }
        File(fresh.folder, "state.bin.neu").deleteRecursively(); fresh.save(); assertTrue(fresh.wrote.containsAll(names))
        val back = again(fresh); round(max, back); back.send(cid, "zwei"); max.fetch(); assertEquals(listOf("eins", "zwei"), texts(max, cid))
    }

    /** The mark is there, the history was left out: it goes on – unless another history lies there by now. */
    @Test
    fun ended_with_a_history_left_out() {
        val old = names.map { it to "alt $it".toByteArray() }; val new = "neu state.bin".toByteArray()
        for (other in listOf(false, true)) {
            val f = File(root, "aus$other").apply { mkdirs() }; writeTogether(f, old)
            File(f, "state.bin.neu").writeBytes(new); File(f, "stand.fertig").writeText((listOf("state.bin" to new) + old.drop(1)).joinToString("\n") { (n, d) -> "$n ${sum(d)}" })
            if (other) File(f, "chats.bin").writeText("fremd")
            finishTogether(f, names); assertEquals(if (other) "alt state.bin" else "neu state.bin", File(f, "state.bin").readText()); assertEquals(names.toSet(), f.list()!!.toSet())
        }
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

    /** What waits is from several rounds, more than the core reads back: each in its own. */
    @Test
    fun messages_after_many_missing_changes() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; person("moritz"); for (n in 0 until 6) person("gast$n")
        erika.add(cid, listOf("moritz")); serverSide("[store.db.execute('DELETE FROM messages'), store.db.commit()]"); erika.send(cid, "eins")
        serverSide("broken.__setitem__(0, '/v1/ordnung/')"); max.fetch(); assertTrue(max.profiles.has("voraus")); serverSide("broken.__setitem__(0, None)")
        for (n in 0 until 6) { erika.add(cid, listOf("gast$n")); erika.send(cid, "danach $n") }; max.fetch()
        io.github.veritasx1.lichat.core.AHEAD_MS = 0; try { round(max) } finally { io.github.veritasx1.lichat.core.AHEAD_MS = 60_000 }
        assertEquals(listOf("eins") + (0 until 6).map { "danach $it" }, texts(max, cid).filter { it == "eins" || it.startsWith("danach") }); assertFalse(lines(max, cid).any { "entschlüsselt" in it }); assertFalse(max.profiles.has("voraus"))
    }

    private fun mailGone() = serverSide("[store.db.execute('DELETE FROM messages'), store.db.commit()]")
    /** „eins“ waits from the first round; then six more changes that never came by mail. [then]: what max meets after a restart. */
    private fun waitsFromLongAgo(then: (Account, Account, String) -> Unit) {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; person("moritz"); erika.add(cid, listOf("moritz")); mailGone(); erika.send(cid, "eins")
        serverSide("broken.__setitem__(0, '/v1/ordnung/')"); max.fetch(); assertTrue(max.profiles.has("voraus")); serverSide("broken.__setitem__(0, None)")
        repeat(3) { erika.remove(cid, listOf("moritz")); erika.add(cid, listOf("moritz")) }; mailGone()
        val back = again(max); then(erika, back, cid); round(back)
        assertTrue("eins" in texts(back, cid)); assertFalse(lines(back, cid).any { "entschlüsselt" in it }); assertFalse(back.profiles.has("voraus"))
    }
    @Test fun an_early_one_waits_and_a_late_one_comes() = waitsFromLongAgo { erika, max, cid -> erika.send(cid, "spät"); max.fetch(); assertTrue("spät" in texts(max, cid)) }
    @Test fun an_early_one_waits_and_i_write() = waitsFromLongAgo { erika, max, cid -> max.send(cid, "selbst"); erika.fetch(); assertTrue("selbst" in texts(erika, cid)) }
    @Test fun an_early_one_waits_and_i_change_the_group() = waitsFromLongAgo { _, max, cid -> max.remove(cid, listOf("moritz")) }

    /** They stand in the wrong order among what waits. */
    @Test
    fun a_late_one_waits_in_front_of_an_early_one() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; person("moritz"); erika.add(cid, listOf("moritz")); mailGone(); erika.send(cid, "eins")
        serverSide("broken.__setitem__(0, '/v1/ordnung/')"); max.fetch(); repeat(3) { erika.remove(cid, listOf("moritz")); erika.add(cid, listOf("moritz")) }; mailGone(); erika.send(cid, "spät"); max.fetch(); serverSide("broken.__setitem__(0, None)")
        val kept = max.profiles.getJSONArray("voraus"); assertEquals(2, kept.length()); max.profiles.put("voraus", org.json.JSONArray(listOf(kept.get(1), kept.get(0)))); max.save()
        val back = again(max); round(back)
        assertTrue("${texts(back, cid)}", texts(back, cid).containsAll(listOf("eins", "spät"))); assertFalse(lines(back, cid).any { "entschlüsselt" in it }); assertFalse(back.profiles.has("voraus"))
    }

    /** The other way round: a late one waits, and somebody who has not heard of the changes writes. */
    @Test
    fun a_late_one_waits_and_an_early_one_comes() {
        val (cid, p) = group("erika", "max", "otto"); val (erika, max, otto) = p; person("moritz"); otto.send(cid, "vorher"); round(max, erika)
        repeat(3) { erika.add(cid, listOf("moritz")); erika.remove(cid, listOf("moritz")) }; mailGone(); erika.send(cid, "spät")
        serverSide("broken.__setitem__(0, '/v1/ordnung/')"); max.fetch(); assertTrue(max.profiles.has("voraus")); serverSide("broken.__setitem__(0, None)")
        otto.send(cid, "früh"); val back = again(max); round(back)
        assertTrue(texts(back, cid).containsAll(listOf("vorher", "früh", "spät"))); assertFalse(lines(back, cid).any { "entschlüsselt" in it }); assertFalse(back.profiles.has("voraus"))
    }

    /** There are changes among what waits, and one leads to the next: never past a packet that comes just now. [first]: the change before it comes by mail, too. */
    private fun changesWaitAndAnEarlyOneComes(first: Boolean) {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; person("moritz"); erika.add(cid, listOf("moritz")); if (!first) mailGone(); erika.send(cid, "eins")
        serverSide("[setattr(store, 'early', store.db.execute('SELECT device, blob, received FROM messages ORDER BY id').fetchall()), store.db.execute('DELETE FROM messages'), store.db.commit()]")
        repeat(3) { erika.remove(cid, listOf("moritz")); erika.add(cid, listOf("moritz")) }; erika.send(cid, "spät")
        serverSide("broken.__setitem__(0, '/v1/ordnung/')"); max.fetch(); assertTrue(max.profiles.getJSONArray("voraus").length() > 3); serverSide("broken.__setitem__(0, None)")
        serverSide("[store.db.executemany('INSERT INTO messages (device, blob, received) VALUES (?, ?, ?)', store.early), store.db.commit()]")
        val back = again(max); round(back)
        assertTrue("${texts(back, cid)}", texts(back, cid).containsAll(listOf("eins", "spät"))); assertFalse(lines(back, cid).any { "entschlüsselt" in it }); assertFalse(back.profiles.has("voraus"))
    }
    @Test fun changes_wait_and_an_early_one_comes() = changesWaitAndAnEarlyOneComes(false)
    @Test fun changes_wait_and_an_early_change_comes() = changesWaitAndAnEarlyOneComes(true)

    /** A new device of somebody I know, taken in by somebody else: until their list is asked it counts as a stranger, and what a stranger writes is not
     *  shown. So the list comes first, then what waits from there. [waits]: the change that took it in waits, too. */
    private fun fromADeviceIDoNotKnowYet(waits: Boolean) {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; person("moritz"); val otto = person("otto"); max.start(listOf("otto")); otto.start(listOf("erika")); round(max, otto, erika)
        val tablet = link(otto, "tablet"); round(otto, tablet, erika); val mine = "device = '${max.deviceId}'"
        fun gone() = serverSide("[store.db.execute(\"DELETE FROM messages WHERE $mine\"), store.db.commit()]")
        if (waits) erika.add(cid, listOf("moritz")); gone(); erika.add(cid, listOf("otto")); round(otto, tablet)
        if (!waits) serverSide("[setattr(store, 'early', store.db.execute(\"SELECT device, blob, received FROM messages WHERE $mine ORDER BY id\").fetchall()), store.db.execute(\"DELETE FROM messages WHERE $mine\"), store.db.commit()]")
        tablet.send(cid, "vom Tablet"); serverSide("broken.__setitem__(0, '/v1/ordnung/')"); max.fetch(); assertTrue(max.profiles.has("voraus")); serverSide("broken.__setitem__(0, None)")
        if (!waits) serverSide("[store.db.executemany('INSERT INTO messages (device, blob, received) VALUES (?, ?, ?)', store.early), store.db.commit()]")
        val back = again(max); round(back)
        assertTrue("${texts(back, cid)} ${lines(back, cid)}", "vom Tablet" in texts(back, cid)); assertFalse(back.profiles.has("voraus"))
    }
    @Test fun a_message_waits_from_a_device_i_do_not_know_yet() = fromADeviceIDoNotKnowYet(false)
    @Test fun a_message_and_its_change_wait_from_a_device_i_do_not_know_yet() = fromADeviceIDoNotKnowYet(true)

    /** Read too early once more: my server has forgotten the packet by then, so it waits here on. */
    @Test
    fun a_message_that_is_still_too_early() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; person("moritz"); person("lena")
        erika.add(cid, listOf("moritz")); serverSide("[store.db.execute('DELETE FROM messages'), store.db.commit()]"); erika.send(cid, "wichtig")
        serverSide("broken.__setitem__(0, '/v1/ordnung/')"); max.fetch(); assertTrue(max.profiles.has("voraus"))
        // the server answers, but does not know of the change yet
        serverSide("[broken.__setitem__(0, None), setattr(store, 'weg', store.db.execute('SELECT * FROM ordnung').fetchall()), store.db.execute('DELETE FROM ordnung'), store.db.commit()]")
        val early = max.profiles.getJSONArray("voraus").getJSONObject(0).getString("blob"); io.github.veritasx1.lichat.core.AHEAD_MS = 0
        try { max.fetch(); assertEquals("still there", early, max.profiles.getJSONArray("voraus").getJSONObject(0).getString("blob")); assertFalse(lines(max, cid).any { "entschlüsselt" in it })
            serverSide("[store.db.executemany('INSERT INTO ordnung VALUES (' + ','.join('?' * len(store.weg[0])) + ')', store.weg), store.db.commit()]"); round(max) } finally { io.github.veritasx1.lichat.core.AHEAD_MS = 60_000 }
        assertTrue("wichtig" in texts(max, cid)); assertFalse(max.profiles.has("voraus"))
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

    private fun refusing(wait: Int?) = serverSide(if (wait == null) "setattr(app, 'routes', app.wie_immer)" else
        "[setattr(app, 'wie_immer', app.routes), setattr(app, 'routes', [(m, p, (lambda *a, **k: (_ for _ in ()).throw(__import__('lichat_server.app', fromlist=['HttpError']).HttpError(429, 'zu viele Nachrichten', {'warten': $wait}))) if (m, p) == ('POST', '/v1/messages') else h, s) for m, p, h, s in app.routes])]")
    private fun told(a: Account, cid: String, text: String) = a.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map(l::getJSONObject) }.last { it.optString("text") == text }

    /** 323e61fa: refused for a while, and LiChat was ended: the receipts still go out later. */
    @Test
    fun receipts_are_not_lost() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; erika.readReceipts = true; max.readReceipts = true; round(erika, max); erika.send(cid, "Ist das da?")
        refusing(400); max.fetch(); try { max.markRead(cid); fail("muss scheitern") } catch (_: io.github.veritasx1.lichat.core.LiChatException) { }; refusing(null)
        val back = again(max); back.fetch(); erika.fetch(); val m = told(erika, cid, "Ist das da?"); assertTrue(m.getJSONObject("zugestellt").has("max")); assertTrue(m.getJSONObject("gelesen").has("max"))
        for (what in listOf("zugestellt_offen", "gelesen_offen")) assertEquals(0, back.profiles.optJSONObject(what)?.length() ?: 0)
    }

    @Test
    fun read_is_not_said_once_switched_off() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; erika.readReceipts = true; max.readReceipts = true; round(erika, max); erika.send(cid, "Ist das da?")
        refusing(400); max.fetch(); try { max.markRead(cid); fail("muss scheitern") } catch (_: io.github.veritasx1.lichat.core.LiChatException) { }; refusing(null)
        max.readReceipts = false; round(max, erika); assertFalse(told(erika, cid, "Ist das da?").has("gelesen")); assertEquals(0, max.profiles.getJSONObject("gelesen_offen").length())
    }

    /** The server said when: not before that, but then at once. */
    @Test
    fun sent_again_when_the_server_said() {
        val (cid, p) = group("erika", "max"); val (erika, max) = p; val now = System.currentTimeMillis() / 1000
        refusing(2000); try { erika.send(cid, "später"); fail("muss scheitern") } catch (_: io.github.veritasx1.lichat.core.LiChatException) { }; refusing(null)
        for (after in listOf(0, 20, 400, 1500)) assertEquals(0, erika.resendNow(now + after)); assertEquals(1, erika.resendNow(now + 2005)); max.fetch(); assertTrue("später" in texts(max, cid))
    }

    /** No room on the disk, whichever file it hits: what was there stays whole, the setting does not count, and the next time it goes. */
    @Test
    fun no_room_on_the_disk() {
        val max = person("max"); val f = max.folder; val before = names.associateWith { File(f, it).readBytes() }
        for (full in names.map { "$it.neu.tmp" } + "stand.fertig.tmp") {
            val block = File(f, full).apply { mkdirs() }; File(block, "voll").createNewFile()
            try { max.readReceipts = true; fail("$full: muss scheitern") } catch (_: Exception) { }
            block.deleteRecursively(); assertFalse(full, max.readReceipts)
            for ((name, was) in before) assertArrayEquals("$full: $name", was, File(f, name).readBytes()); assertFalse(again(max).readReceipts)
        }
        max.readReceipts = true; assertTrue(again(max).readReceipts)
    }

    /** 744a3fce: „Dein Server leitet … um“ goes once the message is out – and only then. */
    @Test
    fun theRedLineGoesWithTheMessage() {
        val erika = person("erika"); val max = person("max"); val cid = erika.start(listOf("max")); round(max, erika)
        val line = io.github.veritasx1.lichat.core.RedLine(); val away = io.github.veritasx1.lichat.core.LED_AWAY
        assertFalse(erika.goingOut(cid)); assertFalse("nothing waited: it is about something else", line.over(cid, away, erika::goingOut))
        val m = erika.send(cid, "Hallo", defer = true); assertTrue(erika.goingOut(cid)); assertFalse(max.goingOut(cid))
        for (said in listOf(away, io.github.veritasx1.lichat.core.IN_TROUBLE, io.github.veritasx1.lichat.core.NO_WAY)) {
            assertFalse(line.over(cid, said) { true }); assertFalse("another chat", line.over("x", said) { false })
            assertFalse(line.over(cid, said) { true }); assertTrue(said, line.over(cid, said) { false }); assertFalse("once", line.over(cid, said) { false })
        }
        assertFalse(line.over(cid, away, erika::goingOut)); erika.sendQueued(cid, m); assertFalse(erika.goingOut(cid)); assertTrue(line.over(cid, away, erika::goingOut))
        line.over(cid, "Keine Kamera-App gefunden") { true }; assertFalse("any other line stays", line.over(cid, "Keine Kamera-App gefunden") { false })
    }

    /** My sign-in goes to my own server only. */
    @Test
    fun the_sign_in_goes_nowhere_else() {
        val seen = java.util.Collections.synchronizedList(mutableListOf<String>())
        fun place(to: () -> String?) = java.net.ServerSocket(0, 5, java.net.InetAddress.getByName("127.0.0.1")).also { door -> Thread { try { while (true) door.accept().use { c ->
            val head = generateSequence(c.getInputStream().bufferedReader()::readLine).takeWhile { it.isNotEmpty() }.toList(); seen += head[0].split(" ")[1] + head.last { it.startsWith("Authorization", true) }.substringAfter(": ")
            c.getOutputStream().write((to()?.let { "HTTP/1.1 302 Found\r\nLocation: $it\r\nContent-Length: 0\r\nConnection: close\r\n\r\n" } ?: "HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}").toByteArray()) } } catch (_: java.io.IOException) { } }.start() }
        val other = place { null }; val mine = place { "http://127.0.0.1:${other.localPort}/anders" }
        try { val server = io.github.veritasx1.lichat.core.Server("http://127.0.0.1:${mine.localPort}", "geheim")
            for (ask in listOf<() -> Unit>({ server.call("GET", "/fort") }, { server.raw("GET", "/fort") }, { server.fetch("/fort", File(root, "x"), 10) })) try { ask(); fail("muss scheitern") } catch (e: io.github.veritasx1.lichat.core.LiChatException) { assertTrue(e.message!!, "leitet LiChat" in e.message!!) }
            assertEquals(List(3) { "/fortBearer geheim" }, seen.toList())
        } finally { mine.close(); other.close() }
    }
}
