package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.NO_WAY
import io.github.veritasx1.lichat.core.Vanishing
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** Messages that vanish (core/Verschwinden.kt, f145) – the twin of linux/tests/test_verschwinden.py; shared/verschwinden/faelle.json. And how many
 *  messages are unread (84732f1b), on which it stands: shared/ungelesen/faelle.json. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class VerschwindenTest : WithServer() {
    private fun cases(name: String) = JSONObject(File(repo, "shared/$name/faelle.json").readText())
    private fun JSONArray.all() = (0 until length()).map { get(it) }
    private fun now() = System.currentTimeMillis() / 1000

    @Test
    fun unread_the_same_as_ubuntu() {
        val erika = person("erika"); val cid = "c".repeat(32)
        for (case in cases("ungelesen").getJSONArray("faelle").all().map { it as JSONObject }) {
            val chat = JSONObject(case.getJSONObject("gespraech").toString()).put("roster", JSONObject()).put("title", ""); erika.chats.put(cid, chat)
            fun count(o: JSONObject, what: String) = assertEquals("${case.getString("was")}: $what", o.getInt("ungelesen") to (if (o.isNull("erste")) null else o.getString("erste")), erika.unread(cid) to erika.firstUnread(cid))
            count(case, "vorher")
            for (step in case.getJSONArray("schritte").all().map { it as JSONObject }) {
                when (val what = step.getString("schritt")) {
                    "vorhanden" -> erika.readSoFar(chat, chat.getJSONArray("messages"))
                    "neu" -> chat.getJSONArray("messages").put(step.getJSONObject("wert"))
                    "marke" -> step.getString("wert").let { if (!erika.olderMarker(chat, it)) { chat.put("gelesen_mid", it); chat.remove("gelesen_hier"); erika.readIndex(chat) } }
                    else -> throw AssertionError(what)
                }
                count(step, "$step")
            }
        }
    }

    @Test
    fun the_same_as_ubuntu() {
        val all = cases("verschwinden"); val erika = person("erika"); val cid = "c".repeat(32)
        for (c in all.getJSONArray("worte").all().map { it as JSONArray }) assertEquals(c.getString(1), Vanishing.words(c.getLong(0)))
        for (c in all.getJSONArray("frist").all().map { it as JSONArray }) assertEquals("${c.opt(0)}", if (c.isNull(1)) null else c.getLong(1), Vanishing.limit(c.opt(0)))
        for (c in all.getJSONArray("rest").all().map { it as JSONArray })
            assertEquals(c.getString(2), Vanishing.left(JSONObject().put("frist", c.getLong(0)).apply { if (!c.isNull(1)) put("weg_um", 1000 + c.getLong(1)) }, 1000))
        for (c in all.getJSONArray("aelter").all().map { it as JSONArray }) assertEquals(c.getString(1), Vanishing.older(c.getJSONArray(0).all().map { it as String }))
        for (c in all.getJSONArray("noch_nicht").all().map { it as JSONArray }) assertEquals(c.getString(2), Vanishing.notYet(c.getJSONArray(0).all().map { it as String }, c.getBoolean(1)))
        for (case in all.getJSONArray("faelle").all().map { it as JSONObject }) {
            val name = case.getString("name")
            val chat = JSONObject(case.getJSONObject("gespraech").toString()).put("roster", JSONObject()).put("title", ""); erika.chats.put(cid, chat)
            erika.phone.pretend(case.optString("laeuft").ifEmpty { null }); erika.vanishing.due(case.getLong("jetzt")); erika.phone.pretend(null)
            val left = messages(erika, cid)
            assertEquals(name, case.getJSONObject("weg_um").let { o -> o.keys().asSequence().associateWith { o.getLong(it) } }, left.filter { it.has("weg_um") }.associate { it.getString("mid") to it.getLong("weg_um") })
            assertEquals(name, case.getJSONArray("bleibt").all(), left.map { it.getString("mid") })
            assertEquals(name, case.getInt("ungelesen"), erika.unread(cid))
            case.optJSONObject("zitate")?.let { o -> for (mid in o.keys()) assertEquals(name, o.getString(mid), left.first { it.getString("mid") == mid }.getJSONObject("antwort").getString("text")) }
            if (case.has("angeheftet")) assertFalse(name, chat.has("nachricht_angeheftet") || chat.has("entwurf_antwort"))
        }
        for (c in all.getJSONArray("zitat").all().map { it as JSONObject }) {
            erika.chats.put(cid, JSONObject().put("title", "").put("roster", JSONObject()).put("messages", JSONArray().apply { if (c.getBoolean("da")) put(JSONObject().put("mid", "a".repeat(16)).put("from", "max").put("text", "Hallo").put("at", 1)) }))
            assertEquals(c.getString("bleibt"), erika.vanishing.quoteKept(cid, JSONObject(c.getJSONObject("antwort").toString())).getString("text"))
        }
    }

    @Test
    fun owed_the_same_as_ubuntu() {
        val all = cases("verschwinden"); val erika = person("erika"); val cid = "c".repeat(32); val v = erika.vanishing
        assertEquals(all.getJSONObject("saetze").run { getString("spaeter") to getString("nicht_uebernommen") }, Vanishing.LATER to Vanishing.NOT_TAKEN)
        for (case in all.getJSONArray("nachsenden").all().map { it as JSONObject }) {
            val name = case.getString("name"); val way = case.getString("weg"); val s = case.opt("s"); val sent = mutableListOf<Long>()
            val chat = JSONObject().put("title", "").put("roster", JSONObject()).put("messages", JSONArray()).put("verschwinden", case.getLong("gilt")).put("verschwinden_gesagt", true)
            if (!case.isNull("vorher")) chat.put("verschwinden_schuldig", JSONObject().put("vorher", case.getLong("vorher")))
            erika.chats.put(cid, chat)
            v.out = { _, seconds -> if (way == "gut") sent.add(seconds) else throw LiChatException(if (way == "netz") NO_WAY else "Server: nein (403)", status = if (way == "netz") 0 else 403) }
            v.must = { if (!case.getBoolean("darf")) throw LiChatException("Das dürfen nur die Verwalter") }
            v.within = { case.getBoolean("drin") }
            when (case.getString("was")) {
                "wahl" -> { val done = runCatching { v.set(cid, (s as Int).toLong()) }; if (way == "nein") assertTrue(name, done.isFailure) else assertEquals(name, way == "gut", done.getOrThrow()) }
                "abholen" -> v.keep()
                else -> v.heard(cid, "max", ByteArray(32) { 1 }, JSONObject().put("s", s).apply { if (case.getString("was") == "mitgebracht") put("bisher", true) })?.let { erika.system(chat, it) }
            }
            val then = case.getJSONObject("danach")
            assertEquals(name, listOf(then.getLong("gilt"), if (then.isNull("vorher")) null else then.getLong("vorher"), then.getJSONArray("gesendet").all().map { (it as Int).toLong() }, then.getInt("zeilen")),
                listOf(chat.getLong("verschwinden"), chat.optJSONObject("verschwinden_schuldig")?.getLong("vorher"), sent, chat.getJSONArray("messages").length()))
        }
    }

    @Test
    fun from_switching_on_to_gone() {
        val (cid, people) = group("erika", "max", "bernd"); val (erika, max, bernd) = people
        erika.send(cid, "vorher"); round(erika, max, bernd)
        erika.vanishing.set(cid, 3600)
        assertEquals("nobody answered yet", listOf("bernd", "max"), erika.vanishing.notYet(cid))
        erika.vanishing.older(cid)!!.let { (line, words) -> assertEquals("Du hast verschwindende Nachrichten eingeschaltet: 1 Stunde.", line.getString("text")); assertTrue(words, words.startsWith("2 Personen haben")) }
        round(erika, max, bernd)
        for (a in people) assertEquals(3600L to emptyList<String>(), a.vanishing.after(cid) to a.vanishing.notYet(cid)).also { assertEquals(null, a.vanishing.older(cid)) }
        assertEquals("Du hast verschwindende Nachrichten eingeschaltet: 1 Stunde.", lines(erika, cid).last())
        assertEquals("erika hat verschwindende Nachrichten eingeschaltet: 1 Stunde.", lines(max, cid).last())
        erika.send(cid, "geheim"); val mid = messages(erika, cid).last().getString("mid"); round(erika, max, bernd)
        max.send(cid, "Antwort", replyTo = mid); max.markRead(cid); round(erika, max, bernd)
        val now = now()
        assertEquals(emptySet<String>(), max.vanishing.due(now + 3540))
        for (a in people) a.vanishing.due(now + 3660)
        assertEquals(listOf("vorher") to listOf("vorher", "geheim", "Antwort"), texts(max, cid) to texts(bernd, cid))
        assertEquals("hers went, his answer she has not read", listOf("vorher", "Antwort"), texts(erika, cid))
        assertEquals("", messages(erika, cid).last().getJSONObject("antwort").getString("text"))
        bernd.send(cid, "Noch eine", replyTo = mid); round(erika, max, bernd)
        assertEquals(listOf("", "", "geheim"), people.map { a -> messages(a, cid).last { it.getString("text") == "Noch eine" }.getJSONObject("antwort").getString("text") })
        // a backup brings none of it back
        val again = back(saveOf(bernd)); assertEquals(listOf("vorher"), again.visibleChats().flatMap { texts(again, it) })
        erika.vanishing.set(cid, 0); erika.send(cid, "danach"); round(erika, max)
        assertFalse(messages(max, cid).last().has("frist")); assertTrue("erika hat verschwindende Nachrichten ausgeschaltet." in lines(max, cid))
    }

    @Test
    fun an_attachment_and_who_comes_later() {
        val (cid, people) = group("erika", "max", "bernd"); val (erika, max, bernd) = people
        erika.vanishing.set(cid, 86_400); round(erika, max, bernd)
        val clara = person("clara"); erika.add(cid, listOf("clara")); round(erika, max, bernd, clara)
        assertEquals(86_400L to emptyList<String>(), clara.vanishing.after(cid) to clara.vanishing.notYet(cid))
        assertTrue(lines(clara, cid).none { "verschwindend" in it })
        // only administrators may change it, whatever somebody sends
        erika.roles.set(cid, everybodyNames = false); round(erika, max, bernd, clara)
        assertTrue(runCatching { bernd.vanishing.set(cid, 0) }.exceptionOrNull()!!.message!!.contains("nur die Verwalter"))
        bernd.groupMessage(cid, JSONObject().put("t", "verschwinden").put("s", 0), null)
        for (wrong in listOf<Any>("3600", 5, true, JSONObject.NULL, 1_000_000_000_000L)) erika.groupMessage(cid, JSONObject().put("t", "verschwinden").put("s", wrong), null)
        round(erika, max, bernd, clara)
        assertEquals(List(3) { 86_400L }, listOf(erika, max, clara).map { it.vanishing.after(cid) })
        erika.sendAttachment(cid, ByteArray(500) { 7 }, "Brief.txt", "text/plain", "datei"); round(erika, max, bernd, clara)
        val info = messages(max, cid).last().getJSONObject("anhang"); max.openAttachment(info); val file = File(File(File(root, "max"), "anhaenge"), info.getString("id")); assertTrue(file.exists())
        val gone = mutableListOf<String>(); Vanishing.wentAway = { gone.add(it) }
        max.markRead(cid); max.vanishing.due(now() + 86_500); assertEquals(listOf(info.getString("id")), gone)
        assertEquals(emptyList<String>() to false, texts(max, cid) to file.exists())
    }

    @Test
    fun my_other_device_from_the_same_moment() {
        val (cid, people) = group("erika", "max"); val (erika, max) = people
        val tablet = link(max, "tablet"); round(erika, max, tablet)
        erika.vanishing.set(cid, 3600); round(erika, max, tablet); assertEquals(emptyList<String>(), erika.vanishing.notYet(cid))
        erika.send(cid, "geheim"); round(erika, max, tablet)
        assertEquals(1 to 1, max.unread(cid) to tablet.unread(cid))
        assertTrue("the bubble has to be drawn again", max.markRead(cid)); assertFalse(max.markRead(cid)); val began = messages(max, cid).last().getLong("weg_um"); Thread.sleep(1200); round(erika, max, tablet)
        assertTrue(kotlin.math.abs(messages(tablet, cid).last().getLong("weg_um") - began) <= 1); assertEquals(0, tablet.unread(cid))
        val phone = link(max, "handy"); round(erika, max, tablet, phone)
        assertEquals(3600L to listOf(began), phone.vanishing.after(cid) to messages(phone, cid).filter { it.optString("text") == "geheim" }.map { it.getLong("weg_um") })
    }

    /** 8db81f59: the tablet comes back; two were read on the phone meanwhile, the third was not – only that one is told. */
    @Test
    fun read_on_the_phone_meanwhile() {
        val (cid, people) = group("erika", "max"); val (erika, max) = people
        val tablet = link(max, "tablet"); round(erika, max, tablet)
        erika.send(cid, "eins"); erika.send(cid, "zwei"); max.fetch(); max.markRead(cid); erika.send(cid, "drei")
        val news = tablet.fetch() + tablet.fetch()
        assertEquals(listOf("eins", "zwei", "drei"), news.filter { it.kind == io.github.veritasx1.lichat.core.News.Kind.Text }.map { it.text })
        assertEquals(mapOf(cid to 2), readAlready(tablet, news))
    }

    /** 6216a320: what another app was given to show goes with its message, however that goes; one of the same name stays. */
    @Test
    fun no_opened_copy_stays_behind() {
        val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.app.Application>(); val erika = person("erika"); val cid = "c".repeat(32); val before = Vanishing.wentAway
        Vanishing.wentAway = { Klartext.gone(context, it) }
        try {
            fun info(id: String) = JSONObject().put("id", id).put("name", "Testfilm.mp4").put("art", "datei")
            fun begin(): Pair<File, File> {
                val list = JSONArray().put(JSONObject().put("mid", "eins").put("from", "max").put("at", 1).put("text", "").put("anhang", info("a1")).put("weg_um", 50)).put(JSONObject().put("mid", "zwei").put("from", "max").put("at", 2).put("text", "").put("anhang", info("a2")))
                erika.chats.put(cid, JSONObject().put("roster", JSONObject()).put("title", "").put("messages", list))
                return (Klartext.file(context, info("a1")) to Klartext.file(context, info("a2"))).also { it.first.writeText("eins"); it.second.writeText("zwei") }
            }
            val ways = mapOf<String, () -> Unit>("Frist" to { erika.vanishing.due(100) }, "gelöscht" to { erika.deleteMessage(cid, "eins") },
                "widerrufen" to { erika.applyUnsend(erika.chat(cid), messages(erika, cid).first { it.getString("mid") == "eins" }) })
            for ((name, way) in ways) {
                val (one, two) = begin(); assertEquals("Testfilm.mp4", one.name); assertEquals("eins", one.readText())
                way(); assertFalse(name, one.exists()); assertEquals(name, "zwei", two.readText())
            }
            val (one, two) = begin(); erika.deleteChat(cid); assertFalse(one.exists() || two.exists())
            for (id in listOf("../../x", "..", "")) assertTrue(id, Klartext.file(context, info(id)).canonicalPath.startsWith(File(context.cacheDir, "geoeffnet").canonicalPath + "/"))
            assertEquals("anhang", Klartext.file(context, info("a3"), "..").name)
        } finally { Vanishing.wentAway = before }
    }
}
