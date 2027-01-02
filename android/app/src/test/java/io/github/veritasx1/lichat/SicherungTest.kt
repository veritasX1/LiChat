package io.github.veritasx1.lichat

import com.sun.jna.Library
import com.sun.jna.Native
import io.github.veritasx1.lichat.core.ASK_AGAIN_S
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.BackupFile
import io.github.veritasx1.lichat.core.BackupFolder
import io.github.veritasx1.lichat.core.BackupUsed
import io.github.veritasx1.lichat.core.Backups
import io.github.veritasx1.lichat.core.TRIED_S
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.NewLink
import io.github.veritasx1.lichat.core.News
import io.github.veritasx1.lichat.core.OpenedBackup
import io.github.veritasx1.lichat.core.b64
import io.github.veritasx1.lichat.core.cameBack
import io.github.veritasx1.lichat.core.merged
import io.github.veritasx1.lichat.core.shownCode
import io.github.veritasx1.lichat.core.unhex
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import uniffi.lichat_core.BackupWriter
import uniffi.lichat_core.Device
import java.io.BufferedReader
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.file.Files
import java.util.zip.DeflaterOutputStream

/** A file on this computer in place of one Android's file dialog gave: a real descriptor that belongs to whoever gets it. */
class PlainBackup(val file: File) : BackupFile {
    interface C : Library { fun open(path: String, flags: Int): Int }
    private val c = Native.load("c", C::class.java)
    private val mac = System.getProperty("os.name").orEmpty().startsWith("Mac")
    override val name: String get() = file.name
    override val size: Long get() = file.length()
    override fun write(): Int { file.createNewFile(); return c.open(file.path, if (mac) 0x401 else 0x201).also { check(it >= 0) } }        // write only, emptied
    override fun read(): Int = c.open(file.path, 0).also { check(it >= 0) }
    override fun delete() { file.delete() }
}

class PlainFolder(val folder: File) : BackupFolder {
    override val there: Boolean get() = folder.isDirectory
    override fun files(): List<BackupFile> = folder.listFiles().orEmpty().map { PlainBackup(it) }
    override fun create(name: String): BackupFile = PlainBackup(File(folder, name).apply { createNewFile() })
}

/** The encrypted backup and coming back with it (core/Sicherung.kt) – the twin of linux/tests/test_sicherung.py. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class SicherungTest : WithServer() {

    @Test
    fun there_and_back() {
        val (cid, people) = group("erika", "max")
        val (erika, max) = people
        max.setName("Max", "Mustermann"); erika.setName("Erika", "Mustermann")
        max.send(cid, "Hallo"); erika.send(cid, "Hallo zurück")
        val content = "Inhalt".repeat(1000).toByteArray()
        erika.sendAttachment(cid, content, "brief.txt", "text/plain", "datei")
        round(erika, max)
        val info = messages(max, cid).first { it.has("anhang") }.getJSONObject("anhang")
        max.openAttachment(info)
        val oldKey = b64(max.device.identityKey()); val oldDevice = max.deviceId
        val source = saveOf(max)
        max.folder.deleteRecursively()
        erika.send(cid, "nach der Sicherung")

        val new = back(source)
        assertEquals(listOf("max", "Erika Mustermann", "Erika Mustermann"), listOf(new.username, new.display("erika"), new.title(cid)))
        assertEquals(listOf("Hallo", "Hallo zurück"), texts(new, cid).take(2))
        assertNotEquals(oldKey, b64(new.device.identityKey()))
        assertEquals("1", serverSide("len(list(store.devices('max')))"))
        assertTrue(File(File(new.folder, "anhaenge"), info.getString("id")).exists())
        assertArrayEquals(content, new.openAttachment(info))
        assertTrue(fails { new.send(cid, "zu früh") }.message!!.contains("wartet noch, bis Erika Mustermann"))

        val news = round(erika, new)
        val said = cameBack("Max Mustermann")
        assertEquals(1, news.getValue(erika).count { it.text == said })
        assertEquals(said, lines(erika, cid).last())
        assertEquals(setOf(b64(new.device.identityKey())), keys(erika, cid, "max"))
        assertFalse(erika.chat(cid).getJSONObject("roster").toString().contains(oldDevice))
        assertNull(new.backups.waitingText(cid))
        reads(new, listOf(erika), cid, "wieder da")
        reads(erika, listOf(new), cid, "schön")
        assertFalse(new.profiles.has("rueckkehr"))              // the old key is gone from here
        val again = Account(new.folder, KeyVault.Plain.load(new.folder)!!)
        reads(again, listOf(erika), cid, "nach dem Neustart")
        val laptop = link(again, "laptop")
        round(erika, again, laptop)
        reads(laptop, listOf(erika, again), cid, "vom Laptop")
        // and once more, from there
        val third = back(saveOf(again, "s2"), "dritt")
        round(laptop, erika, third)
        reads(third, listOf(erika, laptop), cid, "noch einmal")
    }

    @Test
    fun everybody_says_it_once() {
        val (cid, people) = group("erika", "max", "moritz")
        val (erika, max, moritz) = people
        val new = back(saveOf(max))
        erika.fetch()
        round(moritz, erika, moritz)
        for (a in listOf(erika, moritz)) assertEquals(a.username, 1, lines(a, cid).count { it == cameBack("max") })
        round(new, erika, moritz)
        reads(new, listOf(erika, moritz), cid, "da")
        reads(moritz, listOf(new, erika), cid, "gut")
    }

    @Test
    fun the_lost_device_is_out_and_the_file_worthless() {
        val (cid, people) = group("erika", "max")
        val (erika, max) = people
        val source = saveOf(max)
        val new = back(source)
        round(erika, new)
        erika.send(cid, "nur für den neuen")
        assertEquals(401, fails { max.fetch() }.status)
        assertTrue(fails { back(source, "dieb") } is BackupUsed)
        assertFalse(File(root, "dieb/account.json").exists())
        assertTrue("nur für den neuen" in new.fetch().map { it.text })
    }

    @Test
    fun only_with_the_list() {
        val (cid, people) = group("erika", "max")
        val (erika, max) = people
        val thief = Device("max")
        serverSide("store.add_device('max', '${b64(thief.identityKey())}')[0]")
        val packet = max.device.handOver(thief, (System.currentTimeMillis() / 1000).toULong())
        max.fern.post(listOf(erika.deviceId), b64(byteArrayOf('R'.code.toByte()) + packet))
        round(erika, max)
        assertEquals(setOf(b64(max.device.identityKey())), keys(erika, cid, "max"))
        assertFalse("Sicherung" in lines(erika, cid).joinToString())
        val kept = erika.profiles.getJSONArray("rueckkehrer")
        assertEquals(1, kept.length())
        kept.getJSONObject(0).let { it.put("seit", it.getLong("seit") - TRIED_S - 1) }
        erika.fetch()
        assertEquals(0, erika.profiles.getJSONArray("rueckkehrer").length())
        reads(max, listOf(erika), cid, "ich bin noch ich")
    }

    @Test
    fun my_other_device_hears_of_it_and_has_what_came_since() {
        val (cid, people) = group("erika", "max")
        val (erika, max) = people
        val laptop = link(max, "laptop")
        round(erika, max, laptop)
        max.send(cid, "vorher")
        round(erika, laptop, max)
        val source = saveOf(max)
        erika.send(cid, "dazwischen")
        round(laptop, erika)
        val new = back(source)
        val news = round(laptop, new, erika, laptop, new)
        assertTrue(news.getValue(laptop).any { it.kind == News.Kind.CameBack && it.text == new.deviceId })
        assertEquals(new.deviceId, laptop.backups.otherCameBack?.second)
        assertEquals(listOf("vorher", "dazwischen"), texts(new, cid))
        assertEquals(setOf(laptop, new).map { b64(it.device.identityKey()) }.toSet(), keys(erika, cid, "max"))
        reads(new, listOf(erika, laptop), cid, "wieder da")
        laptop.removeMyDevice(new.deviceId)                  // it was not me
        round(erika, laptop)
        assertEquals(setOf(b64(laptop.device.identityKey())), keys(erika, cid, "max"))
    }

    /** a7b6ed98: the history does not go out at first – that a device came back is said all the same, and the history follows. */
    @Test
    fun it_is_said_although_the_history_waits() {
        val (cid, people) = group("erika", "max"); val (erika, max) = people
        val laptop = link(max, "laptop"); round(erika, max, laptop); max.send(cid, "vorher"); round(erika, laptop, max)
        val source = saveOf(max); erika.send(cid, "dazwischen"); round(laptop, erika)
        val new = back(source); serverSide("broken.__setitem__(0, '/v1/anhaenge')")
        val news = round(laptop, new, erika, laptop, new)
        assertEquals("the upload failed", "None", serverSide("broken[0]"))
        assertTrue(news.getValue(laptop).any { it.kind == News.Kind.CameBack && it.text == new.deviceId }); assertEquals(new.deviceId, laptop.backups.otherCameBack?.second)
        assertFalse("not there yet", "dazwischen" in texts(new, cid))
        laptop.profiles.getJSONObject("verlauf_schuldig").let { all -> all.keys().asSequence().toList().forEach { all.put(it, 0L) } }
        round(laptop, new, laptop, new); assertEquals(listOf("vorher", "dazwischen"), texts(new, cid)); assertFalse(laptop.profiles.has("verlauf_schuldig"))
    }

    /** Just linked its list is not known to it: with a backup from then nobody could come back. */
    @Test
    fun just_linked_and_not_in_yet() {
        val (cid, people) = group("erika", "max")
        val (erika, max) = people
        val laptop = link(max, "laptop")
        laptop.backups.set("ziel", code.key, code.salt)
        val folder = File(root, "ziel").apply { mkdirs() }
        assertTrue(fails { laptop.backups.backUp(PlainFolder(folder)) }.message!!.contains("noch nicht fertig gekoppelt"))
        assertEquals(0, folder.list()!!.size)
        round(erika, max, laptop, max, laptop)
        val tablet = link(max, "tablet")
        round(erika, max, laptop, tablet, max, laptop)
        val new = back(saveOf(laptop))
        val news = round(max, erika, new, max, tablet, new, erika, tablet, max)
        for (device in listOf(max, tablet)) {              // each of them once, also the one that comes to it later
            assertEquals(listOf(new.deviceId), news.getValue(device).filter { it.kind == News.Kind.CameBack }.map { it.text })
        }
        reads(new, listOf(erika, max, tablet), cid, "auch hier")
    }

    @Test
    fun broken_off_at_every_step() {
        val (cid, people) = group("erika", "max")
        val (erika, max) = people
        var source = saveOf(max)
        for ((i, path) in listOf("/v1/key-packages/last-resort", "/v1/geraeteliste", "/v1/messages").withIndex()) {
            serverSide("broken.__setitem__(0, '$path')")
            var new = back(source, "neu$i")
            assertEquals(path, "None", serverSide("broken[0]"))
            new = Account(new.folder, KeyVault.Plain.load(new.folder)!!)
            round(new, erika)
            reads(new, listOf(erika), cid, path)
            source = saveOf(new, "s$i")
        }
    }

    @Test
    fun whoever_was_away_longer_is_asked_again() {
        val (cid, people) = group("erika", "max")
        val (erika, max) = people
        val new = back(saveOf(max))
        serverSide("[store.acknowledge('${erika.deviceId}', [i['id']]) for i in store.fetch('${erika.deviceId}')]")
        round(erika, new)
        assertNotNull(new.backups.waitingText(cid))
        val now = System.currentTimeMillis() / 1000
        new.backups.keepComingBack(now + ASK_AGAIN_S - 60)
        assertEquals("0", serverSide("len(store.fetch('${erika.deviceId}'))"))
        new.backups.keepComingBack(now + ASK_AGAIN_S + 60)
        round(erika, new)
        assertNull(new.backups.waitingText(cid))
        reads(new, listOf(erika), cid, "endlich")
    }

    @Test
    fun both_came_back() {
        val (cid, people) = group("erika", "max")
        people[1].send(cid, "Hallo")
        round(*people.toTypedArray())
        val one = saveOf(people[0], "e"); val two = saveOf(people[1], "m")
        val erika = back(one, "e2"); val max = back(two, "m2")
        round(erika, max)
        assertNotNull(erika.backups.waitingText(cid))
        val new = erika.backups.beginAnew(cid)
        val news = round(max, erika)
        assertTrue(news.getValue(max).any { it.kind == News.Kind.Replaced && it.chat == new && it.text == cid })
        for (a in listOf(erika, max)) { assertEquals(listOf(new), a.visibleChats()); assertEquals(listOf("Hallo"), texts(a, new)) }
        reads(max, listOf(erika), new, "weiter")
    }

    @Test
    fun wrong_code_wrong_file() {
        val erika = person("erika")
        val source = saveOf(erika)
        for (typed in listOf("1".repeat(30), "", "12345")) assertTrue(fails { back(source, typed = typed) }.message!!.contains("Sicherungscode passt nicht"))
        assertTrue(fails { back(PlainBackup(File(root, "x").apply { writeText("nichts") })) }.message!!.contains("keine Sicherung"))
        val data = source.file.readBytes()
        data[data.size - 5] = (data[data.size - 5].toInt() xor 1).toByte()
        assertTrue(fails { back(PlainBackup(File(root, "y").apply { writeBytes(data) })) }.message!!.contains("beschädigt"))
        assertEquals("1", serverSide("len(list(store.devices('erika')))"))            // nobody signed in for that
    }

    private fun packed(o: JSONObject) = ByteArrayOutputStream().also { out -> DeflaterOutputStream(out).use { it.write(o.toString().toByteArray()) } }.toByteArray()

    @Test
    fun names_in_the_file_are_no_paths_and_what_is_not_in_it() {
        val (cid, people) = group("erika", "max")
        val (erika, max) = people
        erika.send(cid, "weg"); erika.send(cid, "bleibt")
        round(max, erika)
        max.morseNote(cid, "gemorst", false)
        max.deleteMessage(cid, messages(max, cid).first { it.optString("text") == "weg" }.getString("mid"))
        val (konto, history) = OpenedBackup(saveOf(max), code.code).use { it.konto to it.history }
        val chat = history.getJSONObject("chats").getJSONObject(cid)
        assertEquals(listOf("bleibt"), chat.getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }.filter { !it.optBoolean("system") }.map { it.optString("text") })
        for (own in listOf("rueckkehr", "sicherung", "ausstehend")) assertFalse(own, history.getJSONObject("profile").has(own))
        chat.getJSONArray("messages").put(JSONObject().put("from", "erika").put("text", "x").put("at", 1).put("mid", "m1").put("anhang",
            JSONObject().put("id", "../../../boese.txt").put("art", "datei").put("name", "x").put("groesse", 5).put("sha256", "0".repeat(64)).put("schluessel", b64(ByteArray(32)))))
        val bad = PlainBackup(File(root, "boese"))
        BackupWriter(bad.write(), code.key, code.salt).use { out ->
            out.add("""{"art": "konto"}""", packed(konto))
            out.add("""{"art": "verlauf"}""", packed(history))
            out.add("""{"art": "stickerablage"}""", packed(JSONObject("""{"pakete": [], "meine": [{"id": "../../a"}], "verlauf": [], "behalten": "woche"}""")))
            out.add("""{"art": "sticker", "id": "../../a"}""", "RIFFxxxxWEBP".toByteArray())
            out.add("""{"art": "anhang", "id": "../../../boese.txt"}""", "boese".toByteArray())
            out.add("nicht einmal JSON", ByteArray(0))
            out.add("""{"art": "von morgen"}""", ByteArray(0))
            out.finish()
        }
        val new = back(bad)
        assertEquals(emptyList<File>(), root.walkTopDown().filter { "boese.txt" in it.name }.toList())
        assertEquals(0, new.stickers.index().getJSONArray("meine").length())
    }

    @Test
    fun by_itself() {
        val erika = person("erika")
        val folder = File(root, "Sicherungen").apply { mkdirs() }
        File(folder, "Urlaub.jpg").writeText("meins")
        assertFalse(erika.backups.due())
        erika.backups.set(folder.path, code.key, code.salt)
        assertTrue(erika.backups.due())
        val other = Backups.newCode()
        val theirs = PlainBackup(File(folder, "LiChat 2020-01-01 10.00.00.lichatsicherung"))
        person("max").backups.write(theirs, other.key, other.salt)
        val now = System.currentTimeMillis() / 1000
        val made = (0L until 4L).map { erika.backups.backUp(PlainFolder(folder), now + it * 86400) }
        assertEquals((listOf("Urlaub.jpg", theirs.name) + made.takeLast(2).map { it.name }).toSet(), folder.list()!!.toSet())
        assertFalse(erika.backups.due(now + 3 * 86400 + 60))
        assertTrue(erika.backups.due(now + 4 * 86400 + 60))
        val (one, two) = made.takeLast(2).map { (it as PlainBackup).file.readBytes() }
        assertFalse(one.copyOfRange(65, 200).contentEquals(two.copyOfRange(65, 200)))
        // LiChat was ended in the middle of one
        val half = "LiChat 2030-01-01 10.00.00.lichatsicherung"
        File(folder, half).writeText("halb")
        erika.backups.set!!.put("unfertig", half)
        erika.backups.backUp(PlainFolder(folder), now + 4 * 86400)
        assertFalse(File(folder, half).exists())
        folder.deleteRecursively()
        assertTrue(fails { erika.backups.backUp(PlainFolder(folder), now + 5 * 86400) }.message!!.contains("Ordner"))
        assertNull(erika.backups.late(now + 5 * 86400))
        assertNotNull(erika.backups.late(now + 8 * 86400))
        erika.backups.set(null)
        assertNull(erika.backups.set)
    }

    /** Pictures this phone does not have cannot be in it: how many is said, not kept quiet. */
    @Test
    fun what_is_not_in_it_is_said() {
        val erika = person("erika"); person("max"); val cid = erika.start(listOf("max"))
        val sent = (1..3).map { erika.sendAttachment(cid, ByteArray(50) { _ -> it.toByte() }, "a$it.txt", "text/plain", "datei"); erika.chat(cid).getJSONArray("messages").let { a -> a.getJSONObject(a.length() - 1) }.getJSONObject("anhang").getString("id") }
        assertEquals(0, erika.backups.write(PlainBackup(File(root, "ganz")), code.key, code.salt)); assertTrue(File(erika.folder, "anhaenge/${sent[1]}").delete())
        assertEquals(1, erika.backups.write(PlainBackup(File(root, "eins")), code.key, code.salt)); assertEquals(0, erika.backups.write(PlainBackup(File(root, "ohne")), code.key, code.salt, attachments = false))
        val folder = File(root, "S").apply { mkdirs() }; erika.backups.set(folder.path, code.key, code.salt); erika.backups.backUp(PlainFolder(folder)); assertEquals(1, erika.backups.set!!.getInt("fehlen"))
    }

    /** f9adb61d: what was planned when the backup was made and is over by now waits for a tap, also after a restart; what is still ahead stays planned. */
    @Test
    fun planned_out_of_a_backup() {
        val (cid, people) = group("erika", "max"); val (erika, max) = people; val now = System.currentTimeMillis() / 1000
        max.send(cid, "vorbei", later = now + 60).put("at", now - 60); max.send(cid, "morgen", later = now + 86_400); val source = saveOf(max)
        fun both(a: Account) = messages(a, cid).filter { it.optString("text") in setOf("vorbei", "morgen") }.associate { it.getString("text") to a.tick(cid, it).first }
        val waits = mapOf("vorbei" to "verpasst", "morgen" to "geplant")
        max.chat(cid).put("messages", merged(emptyList(), messages(max, cid).filter { it.optString("text") !in setOf("vorbei", "morgen") })); max.save()
        assertEquals(2, max.backups.addHistory(source, code.code)); assertEquals(waits, both(max)); assertEquals(0, max.sendDue(now)); assertEquals(0, max.resendFailed())
        val back = back(source); assertEquals(waits, both(back)); assertEquals(0, back.sendDue(now))
        assertEquals(waits, both(Account(back.folder, KeyVault.Plain.load(back.folder)!!)))
        assertTrue(texts(erika, cid).none { it == "vorbei" })
    }

    @Test
    fun history_into_an_account() {
        val (cid, people) = group("erika", "max")
        val (erika, max) = people
        max.send(cid, "eins"); erika.send(cid, "zwei")
        round(erika, max)
        val source = saveOf(max)
        max.send(cid, "drei")
        max.chat(cid).put("messages", merged(emptyList(), messages(max, cid).filter { it.optString("text") != "eins" }))
        assertEquals(1, max.backups.addHistory(source, code.code))
        assertEquals(listOf("eins", "zwei", "drei"), texts(max, cid))
        assertEquals(0, max.backups.addHistory(source, code.code))
        assertTrue(fails { erika.backups.addHistory(source, code.code) }.message!!.contains("anderen Account"))
    }

    /** 3e347a73: „… nicht bestätigt“ is what each device writes for itself, by its own clock. It neither comes a second time nor counts, nor lifts the conversation. */
    @Test
    fun the_word_about_a_device_does_not_come_twice() {
        val (cid, people) = group("erika", "max"); val max = people[1]
        max.send(cid, "eins"); round(people[0], max)
        fun told(at: Long) = JSONObject().put("system", true).put("frage", true).put("at", at).put("text", io.github.veritasx1.lichat.core.aloneText("Erika Mustermann"))
        val before = messages(max, cid); val now = before.last().getLong("at")
        max.chat(cid).put("messages", merged(emptyList(), before + told(now + 90))); val source = saveOf(max)
        max.chat(cid).put("messages", merged(emptyList(), before + told(now + 30)))
        assertEquals(0, max.backups.addHistory(source, code.code)); assertEquals(before.size + 1, messages(max, cid).size); assertEquals(now + 30, messages(max, cid).last().getLong("at"))
        max.chat(cid).put("messages", merged(emptyList(), before))
        assertEquals("no reason to say it here", 0, max.backups.addHistory(source, code.code)); assertEquals(before.size, messages(max, cid).size)
    }
}
