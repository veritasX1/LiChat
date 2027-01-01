package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Messages that vanish (f145, 8725fd42); the twin of linux/lichat/verschwinden.py, both are checked against shared/verschwinden/faelle.json.
 *
 * A conversation says how long: {"t": "verschwinden", "s": seconds, 0 = off}. From then on every message carries its own time, "frist", so the order
 * of the packets does not matter; what was written before stays. It runs from sending for whoever wrote it, from reading for the others, and from the
 * same moment on all devices of one person ("um" beside the read marker). What is over goes for good: text, attachment, the quote of it in answers.
 * An older LiChat knows nothing of this and keeps everything. So every device that knows it says so once per conversation,
 * {"t": "verschwinden_kann"}, and who has a device that did not is named beside the setting.
 */
class Vanishing internal constructor(private val a: Account) {
    private fun now() = System.currentTimeMillis() / 1000
    private fun JSONArray?.texts(): List<String> = (0 until (this?.length() ?: 0)).mapNotNull { this!!.opt(it) as? String }
    private fun messages(chat: JSONObject) = chat.getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }

    /** Seconds, 0 = off. */
    fun after(cid: String): Long = a.chats.optJSONObject(cid)?.opt("verschwinden")?.let(::limit) ?: 0

    // what set() and again() stand on; the test takes others
    internal var out: (String, Long) -> Unit = { cid, seconds -> a.groupMessage(cid, JSONObject().put("t", "verschwinden").put("s", seconds), null) }
    internal var must: (String) -> Unit = { a.roles.must(it, Wish.Name) }
    internal var within: (String) -> Boolean = { a.turnOf(it) != null }

    /** Set here, but the others do not know yet: no connection. */
    fun owed(cid: String): Boolean = a.chats.optJSONObject(cid)?.has(OWED) == true

    /** → true: the others have it. false: no connection, it is owed („verschwinden_schuldig“, with what the group has till then) and goes with the next
     *  fetch. An answer that says no takes it back and is thrown. */
    fun set(cid: String, seconds: Long): Boolean {
        must(cid)
        require(seconds == 0L || limit(seconds) != null)
        val chat = a.chat(cid); var line: JSONObject? = null
        synchronized(a.lock) {
            val now = after(cid); val owed = chat.optJSONObject(OWED)
            if (seconds == now && owed == null) return true
            chat.put(OWED, JSONObject().put("vorher", owed?.optLong("vorher") ?: now))
            if (seconds != now) {
                chat.put("verschwinden", seconds); a.system(chat, said("Du hast", seconds))
                line = messages(chat).last()
            }
            a.save()
        }
        try { send(cid, chat, seconds) } catch (e: Exception) {
            if (notReached(e)) return false
            synchronized(a.lock) {
                back(chat)
                line?.let { l -> chat.put("messages", JSONArray(messages(chat).filter { it !== l })) }
                a.save()
            }
            throw e
        }
        return true
    }

    /** What is owed. [chosen]: just now by me – it also stands against a word of somebody else that came in on the way there. */
    private fun send(cid: String, chat: JSONObject, chosen: Long? = null) {
        a.catchUpFirst()                     // may bring such a word
        val (seconds, owed) = synchronized(a.lock) {
            if (!chat.has(OWED) && (chosen == null || chosen == after(cid))) return          // or gone out just now, with that look
            (chosen ?: after(cid)) to chat.optJSONObject(OWED)
        }
        out(cid, seconds)
        synchronized(a.lock) {
            if (chat.optJSONObject(OWED) === owed) { chat.remove(OWED); chat.put("verschwinden", seconds); a.save() }          // else: chosen anew meanwhile
        }
    }

    /** As the group has it. */
    private fun back(chat: JSONObject) { (chat.remove(OWED) as? JSONObject)?.let { chat.put("verschwinden", it.optLong("vorher")) } }

    private fun again(cid: String, chat: JSONObject) {
        if (chat.optString("removed").isNotEmpty() || !within(cid)) { synchronized(a.lock) { chat.remove(OWED); a.save() }; return }          // not my conversation any more
        try {
            must(cid); send(cid, chat)
            synchronized(a.lock) { a.aside.add(News(cid, News.Kind.Settings)) }          // nothing else may have come: the open page still says that it is owed
        } catch (e: Exception) {
            if (notReached(e)) return
            synchronized(a.lock) {
                back(chat); a.system(chat, NOT_TAKEN)
                a.aside.add(News(cid, News.Kind.System, text = NOT_TAKEN, received = System.currentTimeMillis() / 1000.0)); a.save()
            }
        }
    }

    /** The setting came in (under the lock); „bisher“ = brought along by whoever took me in: nobody changed it. → the line, or null */
    internal fun heard(cid: String, sender: String, key: ByteArray, data: JSONObject): String? {
        val chat = a.chat(cid); val brought = data.opt("bisher") == true; val seconds = whole(data.opt("s"))
        if (seconds == null || seconds != 0L && limit(seconds) == null || !a.roles.may(cid, Wish.Name, sender) && !brought) return null
        knows(chat, key.hex())
        if (brought) {
            if (!chat.has("verschwinden")) chat.put("verschwinden", seconds)
            data.optJSONArray("kann").texts().filter { it.length <= 128 }.forEach { knows(chat, it) }
            return null
        }
        chat.remove(OWED)                    // decided after me: what I still owed would overrule it
        val same = after(cid) == seconds
        chat.put("verschwinden", seconds)
        return if (same) null else said(if (sender == a.username) "Du hast" else "${a.display(sender)} hat", seconds)
    }

    internal fun knows(chat: JSONObject, key: String) {
        val all = chat.optJSONArray("verschwinden_kann") ?: JSONArray().also { chat.put("verschwinden_kann", it) }
        if (key.isNotEmpty() && key !in all.texts()) all.put(key)
    }

    /** What I set without a connection; and once per conversation where it is on: this device knows it. One that fails stays owed and does not hold up the others. */
    internal fun keep() {
        for (cid in synchronized(a.lock) { a.chats.keys().asSequence().filter(::owed).toList() }) a.chats.optJSONObject(cid)?.let { again(cid, it) }
        val owed = synchronized(a.lock) { a.chats.keys().asSequence().toList().filter { cid ->
            val chat = a.chat(cid)
            after(cid) > 0 && !chat.optBoolean("verschwinden_gesagt") && chat.optString("removed").isEmpty() && !chat.optBoolean("intern") && a.turnOf(cid) != null &&
                a.lists.held(cid) == null && a.targets(cid).isNotEmpty()
        } }
        for (cid in owed) {
            try { a.groupMessage(cid, JSONObject().put("t", "verschwinden_kann"), null) } catch (_: Exception) { continue }
            synchronized(a.lock) { a.chat(cid).put("verschwinden_gesagt", true); a.save() }
        }
    }

    /** For somebody who comes in. */
    internal fun note(chat: JSONObject): JSONObject? = chat.opt("verschwinden")?.let(::limit)?.let { s ->
        JSONObject().put("t", "verschwinden").put("s", s).put("bisher", true).put("kann", JSONArray(chat.optJSONArray("verschwinden_kann").texts().take(200))) }

    /** Whose LiChat (one device is enough) did not say yet that it knows this. */
    fun notYet(cid: String): List<String> = synchronized(a.lock) {
        if (after(cid) == 0L || a.turnOf(cid) == null) return emptyList()
        val knowing = a.chat(cid).optJSONArray("verschwinden_kann").texts().toSet() + a.device.identityKey().hex()
        a.device.identities(cid.unhex()).filter { it.key.hex() !in knowing }.map { it.user }.distinct().sorted()
    }

    /** In the conversation, below the line that it was switched on: with whom the messages may stay. → that line and the words, or null. A LiChat
     *  that knows it says so only when it is online the next time, so this is no more than a perhaps. */
    fun older(cid: String): Pair<JSONObject, String>? = synchronized(a.lock) {
        val seconds = after(cid); if (seconds == 0L || owed(cid)) return null
        val names = (notYet(cid) - a.username).ifEmpty { return null }
        val line = messages(a.chat(cid)).lastOrNull { it.optBoolean("system") && it.optString("text").endsWith(said("", seconds)) } ?: return null
        line to older(names.map(a::display))
    }

    /** Their time starts for what is read or sent by now. Under the lock. → did one start? */
    internal fun begin(chat: JSONObject, now: Long = now()): Boolean {
        val timed = messages(chat).withIndex().filter { (_, m) -> m.has("frist") && !m.has("weg_um") }.ifEmpty { return false }
        val read = a.readIndex(chat); var began = false
        for ((i, m) in timed) if (!a.phone.goesOn(m)) begins(m, a.username, read == null || i <= read, now)?.let { m.put("weg_um", it + m.getLong("frist")); began = true }
        return began
    }

    /** With the last [due] the time of something began: it is told at the bubble. */
    @Volatile var started = false; private set

    /** What is over goes for good – except the one just [playing]. → the conversations it went from. */
    fun due(now: Long = now(), playing: String? = null): Set<String> = synchronized(a.lock) {
        val gone = mutableSetOf<String>(); var began = false; started = false
        val never = a.early.over(now)
        for (cid in a.chats.keys().asSequence().toList()) {
            val chat = a.chat(cid)
            if (begin(chat, now)) began = true
            val due = messages(chat).filter { it.has("weg_um") && it.optLong("weg_um") <= now && (playing == null || it.optString("mid") != playing) }
            if (due.isNotEmpty()) { goneForGood(chat, due); gone.add(cid) }
        }
        started = began
        if (began || never || gone.isNotEmpty()) a.save()
        gone
    }

    private fun goneForGood(chat: JSONObject, due: List<JSONObject>) {
        val mids = due.map { it.optString("mid") }.filter { it.isNotEmpty() }.toSet()
        markerStays(chat, mids)
        for (m in due) m.optJSONObject("anhang")?.optString("id")?.takeIf { it.isNotEmpty() }?.let { File(File(a.folder, "anhaenge"), it).delete(); wentAway(it) }
        val kept = messages(chat).filter { m -> due.none { it === m } }
        for (m in kept) m.optJSONObject("antwort")?.let { if (it.optString("mid") in mids) it.put("text", "").put("verschwindet", true) }
        if (chat.optString("nachricht_angeheftet") in mids) chat.remove("nachricht_angeheftet")
        if (chat.optString("entwurf_antwort") in mids) chat.remove("entwurf_antwort")
        chat.put("messages", JSONArray(kept))
    }

    /** Before these go: is the one I had read up to among them, the last one before it that stays says so – else what came since would count as read. */
    internal fun markerStays(chat: JSONObject, mids: Set<String>) {
        var before = ""
        for (m in messages(chat)) {
            val mid = m.optString("mid").ifEmpty { null } ?: continue
            if (mid !in mids) before = mid
            else if (mid == chat.optString("gelesen_mid") || mid == chat.optString("gelesen_hier")) chat.put("gelesen_hier", before)
        }
    }

    /** A quote that came in: what is gone here already does not come back with an answer to it. */
    internal fun quoteKept(cid: String, answer: JSONObject): JSONObject = if (answer.opt("verschwindet") == true && a.findMessage(cid, answer.optString("mid")) == null) answer.put("text", "") else answer

    companion object {
        /** The screens keep decoded photos: this one is gone (its id). */
        @Volatile var wentAway: (String) -> Unit = {}
        val CHOICES = listOf(0L, 3600L, 86_400L, 604_800L, 2_419_200L)
        const val GONE = "Verschwundene Nachricht"             // in place of what an answer quoted
        const val LATER = "Die anderen erfahren davon, sobald du wieder verbunden bist."          // set without a connection
        const val NOT_TAKEN = "Deine Änderung an den verschwindenden Nachrichten wurde nicht übernommen."          // owed, and meanwhile it may not be
        private const val OWED = "verschwinden_schuldig"
        const val WILL_GO = "Verschwindende Nachricht"         // quoted into another conversation: nobody there could take it away
        private val UNITS = listOf(Triple(604_800L, "Woche", "Wochen"), Triple(86_400L, "Tag", "Tage"), Triple(3600L, "Stunde", "Stunden"), Triple(60L, "Minute", "Minuten"))

        private fun whole(value: Any?): Long? = when (value) { is Int -> value.toLong(); is Long -> value; else -> null }
        /** The seconds, if this is a time a message may carry, else null. */
        fun limit(value: Any?): Long? = whole(value)?.takeIf { it in 60..366 * 86_400L }

        fun words(seconds: Long): String {
            if (seconds == 0L) return "Aus"
            val (unit, one, many) = UNITS.firstOrNull { seconds % it.first == 0L } ?: UNITS.last()
            val count = maxOf(1, (2 * seconds + unit) / (2 * unit))
            return "$count ${if (count == 1L) one else many}"
        }

        /** Beside the clock at a bubble: how long it stays once read, or how much of that is left. */
        fun left(m: JSONObject, now: Long = System.currentTimeMillis() / 1000): String {
            if (!m.has("weg_um")) return words(m.optLong("frist"))
            var rest = maxOf(60, m.optLong("weg_um") - now)
            for ((unit) in UNITS.reversed()) if (rest >= unit) rest = (rest + unit - 1) / unit * unit          // rounded up, and what makes a whole larger one by that is one: never „60 Minuten“
            val (unit, one, many) = UNITS.first { rest >= it.first }
            val count = rest / unit
            return "noch $count ${if (count == 1L) one else many}"
        }

        /** No way to the server, or it is crowded or out of order: later it may work. Everything else is an answer. */
        private fun notReached(e: Exception) = e is java.io.IOException || e is LiChatException && (e.message in UNREACHABLE || e.status in setOf(401, 408, 429) || e.status >= 500)

        /** The line in the history; [who]: „Du hast“ or „Lena hat“. */
        fun said(who: String, seconds: Long) = "$who verschwindende Nachrichten " + if (seconds > 0) "eingeschaltet: ${words(seconds)}." else "ausgeschaltet."

        /** Under the setting: with whom they stay for now; [own]: on another device of mine. */
        fun notYet(names: List<String>, own: Boolean = false): String = listOfNotNull(when (names.size) {
            0 -> null
            1 -> "Bei ${names[0]} verschwinden sie noch nicht, dafür braucht ${names[0]} ein neueres LiChat."
            else -> "Bei ${names.size} Personen verschwinden sie noch nicht."
        }, if (own) "Auf deinem anderen Gerät verschwinden sie noch nicht, dafür braucht es ein neueres LiChat." else null).joinToString(" ")

        fun older(names: List<String>) = (if (names.size == 1) "${names[0]} hat" else "${names.size} Personen haben") + " vielleicht noch ein älteres LiChat. Dann bleiben die Nachrichten dort stehen."

        /** When its time starts, or null: not yet. What did not go out waits; what was deleted unread runs too. The line of a call: once it is over
         *  ([Phone.goesOn] is asked before), a missed one once it was seen. */
        internal fun begins(m: JSONObject, me: String, read: Boolean, now: Long): Long? =
            if (m.has("anruf")) now.takeIf { read || !missedCall(m, me) }
            else if (m.optString("from") == me) { if (m.optString("status") in setOf("wartet", "fehler", "geplant")) null else m.optLong("gesendet").takeIf { it > 0 } ?: m.optLong("at", now) }
            else if (read || m.has("geloescht")) now else null
    }
}
