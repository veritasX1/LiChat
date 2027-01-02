package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.locks.ReentrantLock

/** „Notiz an mich“ (807d3617): one conversation with nobody else in it, the same id on every device of mine. */
val NOTES = "notiz".toByteArray().joinToString("") { "%02x".format(it) }
const val NOTES_TITLE = "Notiz an mich"
internal const val NOT_FOR_NOTES = "Das geht in „Notiz an mich“ nicht."
private const val ASK_EVERY = 7 * 86400L          // my devices compare their notes this often
private const val MISSING_EVERY = 86400L
private const val AT_ONCE = 60_000                // letters in one packet
private const val PACKET_MOST = 180_000           // bytes; my server takes 256 KiB with everything around them
private const val NOTE_AHEAD_MS = 86_400_000L          // a clock may be wrong, but not by more
private val MID = Regex("[0-9a-f]{1,64}")
private val PLACE = Regex("[0-9a-f]{16,64}")

/*
 * The twin of linux/lichat/notizen.py. No group of its own: what is written here goes through my devices' own group, always the whole note, so that a
 * late or doubled packet spoils nothing. With one device alone nothing leaves it.
 *   {"t": "notiz", "messages": [note, …], "weg": {mid: stand}}       – the same form in the file, the history for a new device and the backup
 *   note: mid, at (s), stand (ms, its last change), text and what it has of KEEP, "anhang", "reaktion"; no sender: it is always me
 * Of two versions the later one counts (shared/notizen/faelle.json). What is gone for good stays as mid and stand in "weg", else another device would
 * bring it back. {"t": "notizen_bitte", "summe"}: whoever has something else answers with everything he has, {"t": "notizen", …}.
 * profiles "notizen": {offen: [mid], gefragt: {group: s}, schuldig, dateien: […], anhaenge: [mid]} – what is still to be done, only on this device.
 */
internal class Notes(private val a: Account) {
    companion object {
        const val KEY = "notizen"
        private val KEEP = listOf("antwort", "weitergeleitet", "vorschau", "album", "bearbeitet", "bearbeitet_am", "geloescht",
            "effekt", "lautlos", "erinnern", "angeheftet", "geoeffnet", "umfrage")          // 6c497e8d; 1.4 passes these over

        private fun stand(v: Any?): Long? = when (v) { is Int -> v.toLong(); is Long -> v; else -> null }?.takeIf { it > 0 }
        private fun list(v: Any?): List<JSONObject> = (v as? JSONArray)?.let { l -> (0 until l.length()).mapNotNull { l.optJSONObject(it) } }.orEmpty()

        /** What came, only what makes sense: a note that does not is left out, the others count. */
        fun tidy(data: JSONObject?, now: Long = System.currentTimeMillis()): Pair<Map<String, JSONObject>, Map<String, Long>> {
            val notes = mutableMapOf<String, JSONObject>(); val gone = mutableMapOf<String, Long>()
            for (o in list(data?.opt("messages"))) {
                val mid = (o.opt("mid") as? String)?.takeIf(MID::matches) ?: continue
                val stand = stand(o.opt("stand"))?.takeIf { it <= now + NOTE_AHEAD_MS } ?: continue
                val note = JSONObject().put("mid", mid).put("at", o.opt("at").let { if (it is Int || it is Long) (it as Number).toLong() else -1L }.takeIf { it in 0..now / 1000 + 86_400 } ?: continue).put("stand", stand).put("text", o.opt("text") as? String ?: continue)
                if (o.has("anhang")) note.put("anhang", attachment(o.optJSONObject("anhang")) ?: continue)
                for (k in KEEP) when (val v = o.opt(k)) {
                    is JSONObject -> if (k in setOf("antwort", "vorschau", "album")) note.put(k, v)
                    is JSONArray -> if (k == "bearbeitet" && list(v).let { l -> l.size == v.length() && l.all { it.opt("text") is String && (it.opt("at") is Int || it.opt("at") is Long) } }) note.put(k, v)
                    is Boolean -> if (k in setOf("weitergeleitet", "lautlos") && v) note.put(k, true)
                    is Int, is Long -> if (k in setOf("bearbeitet_am", "geloescht") || k in setOf("erinnern", "angeheftet", "geoeffnet") && (v as Number).toLong() > 0) note.put(k, (v as Number).toLong())
                    is String -> if (k == "effekt" && v in (if (o.has("anhang")) MEDIA_EFFECTS else EFFECTS.keys)) note.put(k, v)
                }
                if (!o.has("anhang")) Umfrage.received(o)?.let { poll ->
                    note.put("umfrage", poll)
                    for (k in listOf("stimmen", "umfrage_ende")) if (o.has(k)) note.put(k, o.get(k))          // [take] judges them
                }
                (o.opt("reaktion") as? String)?.takeIf { it.isNotEmpty() && isSingleEmoji(it) }?.let { note.put("reaktion", it) }
                if (notes[mid]?.let { better(note, it) } != false) notes[mid] = note
            }
            data?.optJSONObject("weg")?.let { w -> for (mid in w.keys()) if (MID.matches(mid)) stand(w.opt(mid))?.takeIf { it <= now + NOTE_AHEAD_MS }?.let { gone[mid] = it } }
            return notes to gone
        }

        /** The same demands as for one that comes from somebody else. */
        private fun attachment(given: JSONObject?): JSONObject? {
            if (given == null) return null
            val info = JSONObject()
            for (k in listOf("id", "schluessel", "sha256", "name", "mime", "groesse", "art", "dauer", "vorschau", "beschreibung")) if (given.has(k)) info.put(k, given.get(k))
            tidyAttachment(info)
            val good = (info.opt("id") as? String)?.let { it.isEmpty() || PLACE.matches(it) } == true && runCatching { unb64(info.optString("schluessel")).size == 32 }.getOrDefault(false) &&
                Regex("[0-9a-f]{64}").matches(info.optString("sha256")) && info.opt("art") is String && info.optString("vorschau").length <= 64 * 1024
            if (!good) return null
            info.put("name", info.optString("name", "Datei").take(200).replace('/', '_'))
            if (info.optString("art") == "sprache") Sprache.wave(given.opt("welle"))?.let { info.put("welle", it) }
            if (given.opt("rund") == true && info.optString("art") == "video") info.put("rund", true)
            if (given.opt("einmal") == true && info.optString("art") in setOf("bild", "sprache")) { info.put("einmal", true); info.remove("vorschau") }
            if (given.opt("geheim") == true && info.optString("art") == "bild") info.put("geheim", true)
            if (info.optString("art") == "sticker") {
                given.optString("effekt").takeIf { it in STICKER_EFFECTS }?.let { info.put("effekt", it) }
                given.optJSONObject("paket")?.let { info.put("paket", it) }
            }
            return info
        }

        private fun bytes(text: String) = text.toByteArray()
        /** [new] takes the place of [old]. */
        fun better(new: JSONObject, old: JSONObject): Boolean {
            val by = new.optLong("stand").compareTo(old.optLong("stand"))
            if (by != 0) return by > 0
            if (new.has("geloescht") != old.has("geloescht")) return new.has("geloescht")
            val x = bytes(new.optString("text")); val y = bytes(old.optString("text"))
            for (i in 0 until minOf(x.size, y.size)) if (x[i] != y[i]) return (x[i].toInt() and 255) > (y[i].toInt() and 255)
            return x.size > y.size
        }

        /** Both together, in the order they are shown. */
        fun merged(here: Pair<Map<String, JSONObject>, Map<String, Long>>, came: Pair<Map<String, JSONObject>, Map<String, Long>>,
                   has: (JSONObject) -> Boolean): Pair<List<JSONObject>, Map<String, Long>> {
            val notes = here.first.toMutableMap(); val gone = here.second.toMutableMap()
            for ((mid, s) in came.second) if (s > (gone[mid] ?: 0)) gone[mid] = s
            for ((mid, note) in came.first) {
                val old = notes[mid]
                if (old == null || better(note, old)) notes[mid] = old?.let { kept(note, it, has) } ?: note
                else if (old.optLong("stand") == note.optLong("stand")) placed(old, note)?.let { notes[mid] = it }          // my server has it by now
            }
            for ((mid, s) in gone.toMap()) notes[mid]?.let { if (s >= it.optLong("stand")) notes.remove(mid) else gone.remove(mid) }
            return notes.values.sortedWith(compareBy({ it.optLong("at") }, { it.optString("mid") })) to gone
        }

        /** [note] with the file of [old] that lies here already: no second download. */
        private fun kept(note: JSONObject, old: JSONObject, has: (JSONObject) -> Boolean): JSONObject? {
            val mine = old.optJSONObject("anhang") ?: return null; val info = note.optJSONObject("anhang") ?: return null
            if (mine.optString("sha256") != info.optString("sha256") || !(has(mine) || info.optString("id").isEmpty())) return null
            return JSONObject(note.toString()).apply { val to = getJSONObject("anhang"); for (k in listOf("id", "nur_hier", "fehlt", "gefragt")) if (mine.has(k)) to.put(k, mine.get(k)) }
        }

        /** [old] with the place of its attachment out of [note], if it had none. */
        private fun placed(old: JSONObject, note: JSONObject): JSONObject? {
            val mine = old.optJSONObject("anhang") ?: return null; val id = note.optJSONObject("anhang")?.optString("id").orEmpty()
            if (id.isEmpty() || mine.optString("sha256") != note.optJSONObject("anhang")?.optString("sha256") || !(mine.optString("id").isEmpty() || mine.optBoolean("fehlt"))) return null
            return JSONObject(old.toString()).apply { getJSONObject("anhang").put("id", id).apply { remove("fehlt"); remove("gefragt") } }
        }

        fun sum(notes: Collection<JSONObject>, gone: Map<String, Long>): String {
            val lines = notes.map { Triple(it.optString("mid"), it.optLong("stand"), if (it.has("geloescht")) 1 else 0) } + gone.map { Triple(it.key, it.value, 1) }
            return java.security.MessageDigest.getInstance("SHA-256").digest(lines.sortedBy { it.first }.joinToString("\n") { "${it.first}|${it.second}|${it.third}" }.toByteArray()).hex()
        }
    }

    private val turn = ReentrantLock()          // one at a time; never under a.lock
    private val busy = AtomicBoolean(false)
    private val again = AtomicBoolean(false)

    // ------------------------------------------------------------------------------------------ what is here (under a.lock)

    private val state: JSONObject get() = a.profiles.optJSONObject(KEY) ?: JSONObject().also { a.profiles.put(KEY, it) }
    private fun mids(key: String) = a.strings(state.optJSONArray(key))
    private fun put(key: String, mids: List<String>) { if (mids.isEmpty()) state.remove(key) else state.put(key, JSONArray(mids.distinct())) }

    private fun chat(): JSONObject? = a.chats.optJSONObject(NOTES)
    private fun messages(): List<JSONObject> = list(chat()?.opt("messages"))
    private fun gone(): Map<String, Long> = chat()?.optJSONObject("weg")?.let { w -> w.keys().asSequence().associateWith { w.optLong(it) } }.orEmpty()
    private fun file(info: JSONObject) = File(File(a.folder, "anhaenge"), info.optString("id"))
    private fun here(info: JSONObject) = !info.optBoolean("fehlt") && PLACE.matches(info.optString("id")) && file(info).isFile
    fun sum() = synchronized(a.lock) { sum(messages(), gone()) }

    /** Another device of mine that is confirmed, or is in our own group already: just linked, my list may not be here yet. */
    private fun others(): Boolean = groups().isNotEmpty() || (a.lists.known(a.username)?.devices?.map { b64(it) } ?: a.strings(a.profiles.optJSONArray("geraete_ok"))).any { it != b64(a.device.identityKey()) }
    private fun groups() = a.ownGroups().filter { a.turnOf(it) != null && a.targets(it).isNotEmpty() }

    /** A note as it goes out. [backup]: with the name its file has there. */
    private fun told(m: JSONObject, backup: Boolean = false): JSONObject {
        val note = JSONObject().put("mid", m.getString("mid")).put("at", m.optLong("at")).put("stand", m.optLong("stand")).put("text", m.optString("text"))
        for (k in KEEP) if (m.has(k)) note.put(k, m.get(k))
        m.optJSONObject("reaktionen")?.optString(a.username)?.takeIf { it.isNotEmpty() }?.let { note.put("reaktion", it) }
        if (m.optString("status") == "geplant") note.put("at", m.optLong("verfasst"))          // an older LiChat leaves out what is from far ahead
        m.optJSONObject("stimmen")?.optJSONArray(a.username)?.let { note.put("stimmen", it) }
        m.optJSONObject("umfrage_ende")?.let { note.put("umfrage_ende", JSONObject().put("id", it.optString("id")).put("at", it.optLong("at"))) }
        m.optJSONObject("anhang")?.let { info ->
            val copy = JSONObject(info.toString()).apply { remove("nur_hier"); remove("fehlt"); remove("gefragt") }
            if (info.optBoolean("fehlt") || !backup && info.optBoolean("nur_hier")) copy.put("id", "")
            note.put("anhang", copy)
        }
        return JSONObject(note.toString())
    }

    private fun form(notes: List<JSONObject>, gone: Map<String, Long>) = JSONObject().put("messages", JSONArray(notes)).put("weg", JSONObject().also { w -> gone.forEach { (k, v) -> w.put(k, v) } })

    /** Everything, for a new device of mine and for the answer; [backup]: without what is deleted, like every conversation there. null: there never was one. */
    fun all(backup: Boolean = false): JSONObject? = synchronized(a.lock) {
        if (chat() == null) null else form(messages().filter { !backup || !it.has("geloescht") }.map { told(it, backup) }, gone())
    }

    /** What came from another device of mine or out of a backup. → did anything change? */
    fun take(data: JSONObject?): Boolean = synchronized(a.lock) {
        val came = tidy(data)
        if (came.first.isEmpty() && came.second.isEmpty()) return false
        val before = messages().associateBy { it.optString("mid") }
        val (all, gone) = merged(before to gone(), came, ::here)
        val was = sum(before.values, gone())
        val had = messages().map { it.optString("mid") }
        val kept = all.map { note ->
            val old = before[note.getString("mid")]
            if (old === note || note.has("from")) return@map note
            val m = JSONObject(note.toString()).put("from", a.username)
            (m.remove("reaktion") as? String)?.let { m.put("reaktionen", JSONObject().put(a.username, it)) }
            if (old?.optBoolean("markiert") == true) m.put("markiert", true)          // only here
            votes(m)
            if (m.optLong("erinnern") > m.optLong("at")) m.put("verfasst", m.optLong("at")).put("at", m.optLong("erinnern")).put("status", "geplant")
            if (m.has("geoeffnet")) used(m)
            m.optJSONObject("anhang")?.let { info ->
                if (info.optString("id").isEmpty()) info.put("id", a.newMid() + a.newMid()).put("fehlt", true)
            }
            m
        }
        val chat = open(false)
        chat.put("messages", JSONArray(ordered(kept))).put("weg", JSONObject().also { w -> gone.forEach { (k, v) -> w.put(k, v) } })
        val changed = sum(kept, gone) != was || had != kept.map { it.optString("mid") } || kept.any { it !== before[it.optString("mid")] }
        if (kept.any { !it.has("geloescht") }) chat.remove("geloescht") else if (changed && !chat.has("geloescht") && !chat.has("entwurf")) chat.put("geloescht", kept.maxOfOrNull { it.optLong("geloescht") } ?: 1L)          // deleted on another device: nothing to see here either
        changed
    }

    /** Out of a backup: my other devices are asked at once whether they have something else. */
    fun takeBackup(data: JSONObject?): Int = synchronized(a.lock) { val before = messages().size; if (take(data)) state.remove("gefragt"); (messages().size - before).coerceAtLeast(0) }

    private fun open(show: Boolean): JSONObject {
        val chat = chat() ?: JSONObject().put("title", NOTES_TITLE).put("roster", JSONObject()).put("messages", JSONArray()).also { a.chats.put(NOTES, it) }
        if (show) chat.remove("geloescht")
        return chat
    }

    /** „Notiz an mich“ is there from now on. */
    fun open(): String = synchronized(a.lock) { if (chat()?.has("geloescht") != false) { open(true); a.save() }; NOTES }

    private fun ordered(notes: List<JSONObject>) = notes.sortedWith(compareBy({ it.optLong("at") }, { it.optString("mid") }))

    /** What came of my votes and the end, judged like those of anybody else. */
    private fun votes(m: JSONObject) {
        val cast = m.remove("stimmen") as? JSONArray; val end = m.remove("umfrage_ende") as? JSONObject
        for (v in list(cast)) Umfrage.heard(m, a.username, v.put("t", "stimme"))
        end?.let { Umfrage.heard(m, a.username, Umfrage.end(m, 0).put("id", it.opt("id")).put("at", it.opt("at"))) }
    }

    /** Seen once: its file goes here too. */
    private fun used(m: JSONObject) { m.optJSONObject("anhang")?.let { if (it.optBoolean("einmal")) { if (PLACE.matches(it.optString("id"))) file(it).delete(); it.remove("beschreibung"); it.remove("nur_hier"); it.remove("fehlt") } } }

    /** A picture or a recording to be opened once: the first device that opens it is the only one. */
    fun opened(mid: String): Boolean { var was = false; change(mid) { m -> !m.has("geoeffnet") && { m.put("geoeffnet", System.currentTimeMillis() / 1000); used(m); was = true; true }() }; return was }

    // „Später senden“: a note I want to see again at that time. Every device of mine waits for it by itself.

    /** What is due now, or [only] this one, before its time. → the notes to tell me about */
    fun due(nowS: Long, only: String? = null): List<JSONObject> {
        val there = synchronized(a.lock) {
            val due = messages().filter { it.optString("status") == "geplant" && !it.has("geloescht") && if (only != null) it.optString("mid") == only else it.optLong("at") <= nowS }
            if (due.isEmpty()) return emptyList()
            for (m in due) {
                m.remove("status"); m.remove("verfasst")
                if (only != null) { m.put("at", nextAt()); m.remove("erinnern"); touch(m) }
            }
            chat()!!.put("messages", JSONArray(ordered(messages()))); a.save(); due
        }
        a.onChange(); if (only != null) soon()
        return there
    }

    /** f046 for my notes: the one pinned last. */
    fun pin(mid: String?) {
        synchronized(a.lock) {
            for (m in messages()) if (m.has("angeheftet") && m.optString("mid") != mid) { m.remove("angeheftet"); touch(m) }
            messages().firstOrNull { it.optString("mid") == mid }?.let { it.put("angeheftet", System.currentTimeMillis()); touch(it) }
            a.save()
        }
        soon()
    }
    fun pinned(): JSONObject? = synchronized(a.lock) { messages().filter { it.has("angeheftet") && !it.has("geloescht") }.maxByOrNull { it.optLong("angeheftet") } }

    /** When the next note is from: never the same second twice, else two devices could order them differently. */
    fun nextAt(): Long = synchronized(a.lock) {
        val now = System.currentTimeMillis() / 1000
        maxOf(now, (messages().filter { it.optString("status") != "geplant" }.map { it.optLong("at") }.filter { it < now + 600 }.maxOrNull() ?: 0) + 1)          // one from a clock far ahead does not pull the others along
    }

    /** Under the lock, whoever calls saves: this note is a new version now, my other devices are to have it. */
    private fun touch(m: JSONObject) {
        m.put("stand", maxOf(System.currentTimeMillis(), m.optLong("stand") + 1)); owe(m.getString("mid"))
    }
    private fun owe(mid: String) { if (others()) put("offen", mids("offen") - mid + mid) }

    // ------------------------------------------------------------------------------------------ what I do

    fun add(message: JSONObject): JSONObject {
        synchronized(a.lock) {
            val before = chat()?.let { it.opt("messages") to listOf("entwurf", "entwurf_antwort").associateWith { k -> it.opt(k) } }
            if (message.optString("status") != "geplant") message.remove("status"); open(true).let { it.put("messages", JSONArray(ordered(list(it.opt("messages")) + message))) }; touch(message)
            a.draftSent(NOTES, message.optString("text"), null, message.optJSONObject("antwort")?.optString("mid"))
            try { a.save() } catch (e: Exception) {          // no room: it is not there, whoever wrote it still has it (8097d04c)
                chat()?.let { c -> c.put("messages", before?.first ?: JSONArray()); before?.second?.forEach { (k, v) -> if (v != null) c.put(k, v) } }
                throw e
            }
        }
        a.onChange(); soon()
        return message
    }

    /** Something about one of them changed; [change] says whether. */
    fun change(mid: String, change: (JSONObject) -> Boolean) {
        val done = synchronized(a.lock) { messages().firstOrNull { it.optString("mid") == mid }?.let { m -> change(m).also { if (it) { touch(m); a.save() } } } ?: false }
        if (done) soon()
    }

    fun delete(mid: String? = null) {
        synchronized(a.lock) {
            val now = System.currentTimeMillis() / 1000
            for (m in messages()) if ((mid == null || m.optString("mid") == mid) && !m.has("geloescht")) { m.put("geloescht", now); touch(m) }
            if (mid == null) chat()?.put("geloescht", now)
            a.save()
        }
        soon()
    }

    fun restore(mid: String? = null) {
        synchronized(a.lock) {
            chat()?.remove("geloescht")
            for (m in messages()) if ((mid == null || m.optString("mid") == mid) && m.has("geloescht")) { m.remove("geloescht"); touch(m) }
            a.save()
        }
        soon()
    }

    /** Gone for good: the 30 days are over (on every device by itself, so nothing is said) or now, [asked]. Under the lock, whoever calls saves
     *  and takes the files. → what went */
    fun purge(mid: String?, asked: Boolean, limit: Long): List<JSONObject> {
        val chat = chat() ?: return emptyList(); val over = mutableListOf<JSONObject>()
        val weg = JSONObject(chat.optJSONObject("weg")?.toString() ?: "{}"); val kept = JSONArray()
        for (m in messages()) {
            val mine = m.optString("mid") == mid || mid == null && asked
            if (!m.has("geloescht") || !mine && (mid != null || m.optLong("geloescht") >= limit)) { kept.put(m); continue }
            if (mine) touch(m)
            weg.put(m.getString("mid"), m.optLong("stand"))
            over += m
        }
        if (over.isEmpty()) return over
        chat.put("messages", kept).put("weg", weg)
        if (kept.length() == 0 && chat.has("geloescht")) chat.put("geloescht", 1)
        soon()
        return over
    }

    /** An attachment my server does not have (any more): another device of mine is asked for it. → what to say, null: not one of these. */
    fun missing(info: JSONObject): String? = synchronized(a.lock) {
        val m = messages().firstOrNull { it.optJSONObject("anhang")?.optString("id") == info.optString("id") } ?: return null
        if (!others()) return "Dieser Anhang ist nicht mehr da."
        if (!m.getJSONObject("anhang").optBoolean("fehlt")) { m.getJSONObject("anhang").put("fehlt", true); a.save(); soon() }
        "Dieser Anhang liegt auf einem anderen deiner Geräte. Er kommt, sobald es wieder verbunden ist."
    }

    // ------------------------------------------------------------------------------------------ from my other devices (under a.lock)

    fun heard(data: JSONObject): List<News> {
        when (data.optString("t")) {
            "notiz" -> if (take(data)) return listOf(News(NOTES, News.Kind.Edited))
            "notizen_bitte" -> if (data.opt("summe") is String && data.getString("summe") != sum()) state.put("schuldig", true)
            "notizen" -> if (data.optString("summe") != sum() && PLACE.matches(data.optString("id")))
                state.put("dateien", JSONArray(list(state.opt("dateien")).takeLast(4) + JSONObject().put("id", data.getString("id")).put("schluessel", data.optString("schluessel")).put("sha256", data.optString("sha256"))))
            "notiz_anhang_bitte" -> data.optString("mid").let { mid -> if (messages().any { it.optString("mid") == mid && it.optJSONObject("anhang")?.let(::here) == true }) put("anhaenge", mids("anhaenge") + mid) }
            "notiz_anhang" -> {
                val info = messages().firstOrNull { it.optString("mid") == data.optString("mid") }?.optJSONObject("anhang") ?: return emptyList()
                if (here(info) || info.optString("sha256") != data.optString("sha256") || !PLACE.matches(data.optString("id"))) return emptyList()
                info.put("id", data.getString("id")); info.remove("fehlt"); info.remove("gefragt")
                return listOf(News(NOTES, News.Kind.Edited))
            }
        }
        return emptyList()
    }

    /** Something in my devices' group could not be read: it may have been a note. */
    fun lost() { state.remove("gefragt") }

    // ------------------------------------------------------------------------------------------ on the way

    /** After each fetch: the question now and then; the rest goes beside, so that no upload holds up what comes in. */
    fun keep() {
        if (a.profiles.has("verlauf_offen")) return
        val now = System.currentTimeMillis() / 1000
        val (ask, sum) = synchronized(a.lock) {
            if (!others()) return
            val asked = state.optJSONObject("gefragt")
            groups().filter { now - (asked?.optLong(it) ?: 0L) !in 0 until ASK_EVERY } to sum()
        }
        for (cid in ask) {
            a.groupMessage(cid, JSONObject().put("t", "notizen_bitte").put("summe", sum), null)
            synchronized(a.lock) { state.put("gefragt", (state.optJSONObject("gefragt") ?: JSONObject()).put(cid, now)); a.save() }
        }
        if (synchronized(a.lock) { listOf("offen", "schuldig", "dateien", "anhaenge").any(state::has) || lacking(now).isNotEmpty() }) soon()
    }

    private fun lacking(now: Long) = messages().filter { m -> !m.has("geloescht") && !m.has("geoeffnet") && m.optJSONObject("anhang")?.let { it.optBoolean("fehlt") && now - it.optLong("gefragt") !in 0 until MISSING_EVERY } == true }

    fun soon() {
        if (!synchronized(a.lock) { others() }) return
        again.set(true)
        if (!busy.compareAndSet(false, true)) return
        Thread { try { while (again.getAndSet(false)) work() } finally { busy.set(false); if (again.get()) soon() } }.apply { isDaemon = true; name = "notizen" }.start()
    }

    /** What is owed, in its order. The first that fails ends it: with the next fetch it goes on. → is there nothing left? */
    fun work(): Boolean {
        if (turn.isHeldByCurrentThread) return false          // on the way of one of them
        turn.lock()
        try {
            if (synchronized(a.lock) { groups() }.isEmpty()) return false
            files(); out(); answer(); attachments(); askMissing()
            return true
        } catch (e: Exception) { a.crowded(e); return false } finally { turn.unlock() }
    }

    private fun files() {
        while (true) {
            val next = synchronized(a.lock) { list(state.opt("dateien")).firstOrNull() } ?: return
            val given = try { JSONObject(String(a.openArchive(next, a.server.raw("GET", "/v1/anhaenge/${next.getString("id")}")))) }
                catch (e: Exception) { if (e is LiChatException && e !is HistoryBroken && e.status !in setOf(404, 410)) throw e; null }          // no way there: later
            val changed = synchronized(a.lock) {
                val left = list(state.opt("dateien")).filter { it !== next }
                if (left.isEmpty()) state.remove("dateien") else state.put("dateien", JSONArray(left))
                val changed = given != null && take(given)
                // I have something that was not in there: they get mine. Compared with what I took, so nobody answers forever.
                if (given != null) tidy(given).let { (n, w) -> if (sum(n.values.filter { m -> (w[m.optString("mid")] ?: 0) < m.optLong("stand") }, w) != sum()) state.put("schuldig", true) }
                a.save(); changed
            }
            if (changed) a.onChange()
        }
    }

    private fun out() {
        while (true) {
            val due = synchronized(a.lock) { mids("offen") }
            if (due.isEmpty()) return
            var letters = 0; val now = mutableListOf<String>()
            for (mid in due) {
                val m = synchronized(a.lock) { messages().firstOrNull { it.optString("mid") == mid } }
                m?.takeIf { !it.has("geloescht") }?.optJSONObject("anhang")?.let { if (it.optBoolean("nur_hier")) up(m) }          // deleted meanwhile: it never gets there
                val size = m?.let { synchronized(a.lock) { told(it).toString().length } } ?: 80
                if (now.isNotEmpty() && letters + size > AT_ONCE) break
                now.add(mid); letters += size
            }
            val content = synchronized(a.lock) { form(messages().filter { it.optString("mid") in now }.map(::told), gone().filterKeys { it in now }) }.put("t", "notiz")
            // More than fits into one packet (f8a63874): it goes sealed as an attachment with all the others, like to a new device, and holds up nobody.
            if (content.toString().toByteArray().size > PACKET_MOST) {
                synchronized(a.lock) { state.put("schuldig", true); put("offen", mids("offen") - now.toSet()); a.save() }
                continue
            }
            for (cid in synchronized(a.lock) { groups() }) a.groupMessage(cid, content, null)
            synchronized(a.lock) {
                val sent = list(content.opt("messages")).associate { it.optString("mid") to it.optLong("stand") } + content.getJSONObject("weg").let { w -> w.keys().asSequence().associateWith { w.optLong(it) } }
                put("offen", mids("offen").filter { mid -> mid !in now || (messages().firstOrNull { it.optString("mid") == mid }?.optLong("stand") ?: gone()[mid]).let { it != null && it != sent[mid] } })
                a.save()
            }
        }
    }

    /** The sealed bytes to my server, under a new id. Refused for good: it stays here, the note goes without. */
    private fun up(m: JSONObject): Boolean {
        val info = m.getJSONObject("anhang"); val from = file(info)
        if (!from.isFile) return false
        val id = try { a.large.send(m, from, 0, { _, _ -> }, { false }) } catch (e: LiChatException) { if (refused(e) || e is TooLarge) { m.remove("hoch"); return false }; throw e }
        synchronized(a.lock) {
            m.remove("hoch")
            // whoever is opening it right now goes on with the old name
            val to = File(from.parentFile, id)
            if (from.renameTo(to)) { info.put("id", id); info.remove("nur_hier") }
            a.save()
        }
        a.onChange()
        return true
    }

    private fun answer() {
        val all = synchronized(a.lock) { if (!state.has("schuldig")) return; (all() ?: form(emptyList(), emptyMap())).toString().toByteArray() to sum() }
        val told = a.sealArchive(all.first).put("t", "notizen").put("summe", all.second)
        for (cid in synchronized(a.lock) { groups() }) a.groupMessage(cid, told, null)
        synchronized(a.lock) { state.remove("schuldig"); a.save() }
    }

    private fun attachments() {
        while (true) {
            val mid = synchronized(a.lock) { mids("anhaenge").firstOrNull() } ?: return
            val m = synchronized(a.lock) { messages().firstOrNull { it.optString("mid") == mid } }
            if (m?.optJSONObject("anhang")?.let(::here) == true && up(m)) {
                val info = m.getJSONObject("anhang")
                for (cid in synchronized(a.lock) { groups() }) a.groupMessage(cid, JSONObject().put("t", "notiz_anhang").put("mid", mid).put("sha256", info.optString("sha256")).put("id", info.getString("id")), null)
            }
            synchronized(a.lock) { put("anhaenge", mids("anhaenge") - mid); a.save() }
        }
    }

    private fun askMissing() {
        val now = System.currentTimeMillis() / 1000
        for (m in synchronized(a.lock) { lacking(now) }) {
            for (cid in synchronized(a.lock) { groups() }) a.groupMessage(cid, JSONObject().put("t", "notiz_anhang_bitte").put("mid", m.getString("mid")), null)
            synchronized(a.lock) { m.optJSONObject("anhang")?.put("gefragt", now); a.save() }
        }
    }
}
