package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject

/** Polls (f076). A poll is a text message with {"umfrage": {"frage", "antworten", "mehrfach"}} beside the text; the text says
 *  the same in words, so an older LiChat shows something that makes sense. Everybody in the conversation sees who chose what.
 *
 *  Votes are collected, never replaced, and judged only when counted, so every device comes to the same result in whatever
 *  order things arrive. The end names the votes that count, as whoever asked saw them („stand“: time and choice per person):
 *  no clock decides, nobody votes afterwards under an old time, and whoever ends it cannot make up a vote – it counts only if
 *  that person really cast it. The twin of linux/lichat/umfrage.py, both are held to shared/umfragen/faelle.json. */
object Umfrage {
    const val QUESTION_MAX = 200
    const val ANSWER_MAX = 100
    const val ANSWERS_MAX = 12

    /** Listed here, not asked from the Unicode tables: those differ between Python and Android. */
    private val INVISIBLE = listOf(0xAD..0xAD, 0x34F..0x34F, 0x61C..0x61C, 0x115F..0x1160, 0x17B4..0x17B5, 0x180B..0x180F, 0x200B..0x200F, 0x202A..0x202E,
        0x2060..0x206F, 0x2800..0x2800, 0x3164..0x3164, 0xFE00..0xFE0F, 0xFEFF..0xFEFF, 0xFFA0..0xFFA0, 0xFFF9..0xFFFB, 0x1D173..0x1D17A)
    private const val JOINER = 0x200D          // holds emoji like families together
    private fun invisible(c: Int) = INVISIBLE.any { c in it }
    /** Turns the direction of what follows: an answer could read as another one. */
    private fun turns(c: Int) = c in 0x202A..0x202E || c in 0x2066..0x2069
    private fun breaks(c: Int) = Character.getType(c) == Character.CONTROL.toInt() || c == 0x2028 || c == 0x2029
    private fun String.points() = codePoints().toArray().toList()

    private fun String.length32() = codePointCount(0, length)

    /** One line, nothing around it, not too long, something to see in it – as it has to arrive. */
    private fun proper(text: Any?, max: Int): Boolean = text is String && text.isNotEmpty() && text == text.trim() && text.length32() <= max &&
        text.points().let { all -> all.none { breaks(it) || turns(it) } && all.any { !invisible(it) && !Character.isWhitespace(it) && !Character.isSpaceChar(it) } }

    /** Two answers with the same of this look the same. */
    private fun looks(answer: String): String = java.text.Normalizer.normalize(
        buildString { answer.points().forEach { if (it == JOINER || !invisible(it)) appendCodePoint(it) } }, java.text.Normalizer.Form.NFC)

    fun alike(answers: List<String>) = answers.map { looks(it) }.toSet().size != answers.size

    /** What somebody typed, made to fit: one line, not longer than allowed. */
    fun typed(text: String, max: Int): String {
        val line = buildString { text.points().forEach { if (breaks(it)) append(' ') else if (!turns(it)) appendCodePoint(it) } }
        return if (line.length32() <= max) line else line.substring(0, line.offsetByCodePoints(0, max))
    }

    /** The poll with exactly the fields it has, or null if it is none. */
    fun checked(poll: JSONObject?): JSONObject? {
        val answers = poll?.optJSONArray("antworten") ?: return null
        val list = (0 until answers.length()).map { answers.opt(it) }
        if (!proper(poll.opt("frage"), QUESTION_MAX) || list.size !in 2..ANSWERS_MAX || list.any { !proper(it, ANSWER_MAX) } ||
            alike(list.map { it as String }) || poll.opt("mehrfach") !is Boolean) return null
        return JSONObject().put("frage", poll.getString("frage")).put("antworten", JSONArray(list)).put("mehrfach", poll.getBoolean("mehrfach"))
    }

    fun answers(poll: JSONObject): List<String> = poll.getJSONArray("antworten").let { a -> (0 until a.length()).map { a.getString(it) } }

    /** The poll in words. */
    fun text(poll: JSONObject) = "Umfrage: ${poll.getString("frage")}\n" + answers(poll).joinToString("\n") { "• $it" }

    /** What came with a text message: a poll only if the words say exactly the same. */
    fun received(data: JSONObject): JSONObject? = checked(data.optJSONObject("umfrage"))?.takeIf { text(it) == data.opt("text") }

    fun of(message: JSONObject): JSONObject? = message.optJSONObject("umfrage")?.takeIf { !message.optBoolean("zurueckgerufen") }

    private fun whole(value: Any?): Long? = when (value) { is Int -> value.toLong(); is Long -> value; else -> null }

    /** A time as a whole number a calendar knows, or null. */
    fun time(value: Any?): Long? = whole(value)?.takeIf { it in 0 until (1L shl 33) }

    /** The numbers chosen, rising – or null if they do not fit this poll. */
    fun choice(poll: JSONObject, value: Any?): List<Int>? {
        val given = (value as? JSONArray)?.let { a -> (0 until a.length()).map { whole(a.opt(it)) } } ?: return null
        val count = poll.getJSONArray("antworten").length()
        if (given.any { it == null || it !in 0 until count } || given.toSet().size != given.size || (given.size > 1 && !poll.optBoolean("mehrfach"))) return null
        return given.map { it!!.toInt() }.sorted()
    }

    private class Vote(val at: Long, val choice: List<Int>) : Comparable<Vote> {
        override fun compareTo(other: Vote): Int {
            if (at != other.at) return at.compareTo(other.at)
            for (k in 0 until minOf(choice.size, other.choice.size)) if (choice[k] != other.choice[k]) return choice[k] - other.choice[k]
            return choice.size - other.choice.size
        }
        fun json(): JSONObject = JSONObject().put("at", at).put("wahl", JSONArray(choice))
    }

    private fun vote(poll: JSONObject, data: JSONObject?): Vote? {
        return Vote(time(data?.opt("at")) ?: return null, choice(poll, data?.opt("wahl")) ?: return null)
    }

    private fun names(o: JSONObject?) = o?.keys()?.asSequence()?.toList()?.sorted() ?: emptyList()

    private fun votesOf(message: JSONObject, name: String): List<Vote> {
        val poll = message.optJSONObject("umfrage") ?: return emptyList()
        val list = message.optJSONObject("stimmen")?.optJSONArray(name) ?: return emptyList()
        return (0 until list.length()).mapNotNull { vote(poll, list.optJSONObject(it)) }
    }

    private fun keep(message: JSONObject, name: String, all: List<Vote>) {
        val votes = message.optJSONObject("stimmen") ?: JSONObject().also { message.put("stimmen", it) }
        if (all.isEmpty()) votes.remove(name) else votes.put(name, JSONArray(all.map { it.json() }))
    }

    /** A vote or an end from [sender] for this message; true if something new is kept. All votes are: with a limit it would
     *  depend on the order whether the one the end names is still there. */
    fun heard(message: JSONObject, sender: String, data: JSONObject): Boolean {
        val poll = of(message) ?: return false
        if (data.opt("t") == "umfrage_ende") return heardEnd(message, poll, sender, data)
        if (data.opt("t") != "stimme") return false
        val vote = vote(poll, data) ?: return false
        val before = votesOf(message, sender)
        if (before.any { it.compareTo(vote) == 0 }) return false
        keep(message, sender, (before + vote).sorted())
        return true
    }

    /** Only whoever asked ends it; of several the earliest counts, in the same second (two of my devices) the id decides. */
    private fun heardEnd(message: JSONObject, poll: JSONObject, sender: String, data: JSONObject): Boolean {
        val at = time(data.opt("at")) ?: return false
        val id = (data.opt("id") as? String)?.takeIf { Regex("[0-9a-f]{16}").matches(it) } ?: return false
        val given = data.optJSONObject("stand") ?: return false
        if (message.optString("from") != sender || at < message.optLong("at")) return false
        val stand = JSONObject()
        for (name in names(given)) stand.put(name, (vote(poll, given.optJSONObject(name))?.takeIf { it.choice.isNotEmpty() } ?: return false).json())
        message.optJSONObject("umfrage_ende")?.let { if (compareValuesBy(it, data, { e -> e.getLong("at") }, { e -> e.getString("id") }) <= 0) return false }
        message.put("umfrage_ende", JSONObject().put("id", id).put("at", at).put("stand", stand))
        return true
    }

    /** My vote could not be sent: gone again. */
    fun takeBack(message: JSONObject, name: String, at: Long) = keep(message, name, votesOf(message, name).filter { it.at != at })

    fun ended(message: JSONObject) = message.optJSONObject("umfrage_ende") != null

    private fun latest(message: JSONObject) = names(message.optJSONObject("stimmen")).mapNotNull { name -> votesOf(message, name).lastOrNull()?.takeIf { it.choice.isNotEmpty() }?.let { name to it } }

    /** Who chose what, as it counts now; whoever chose nothing is not in it. [hidden]: whom I blocked – not shown to me, for the others they count. */
    fun result(message: JSONObject, hidden: Set<String> = emptySet()): Map<String, List<Int>> {
        val poll = message.optJSONObject("umfrage") ?: return emptyMap()
        val stand = message.optJSONObject("umfrage_ende")?.optJSONObject("stand")
        val found = if (stand == null) latest(message)
            else names(stand).mapNotNull { name -> vote(poll, stand.optJSONObject(name))?.takeIf { v -> votesOf(message, name).any { it.compareTo(v) == 0 } }?.let { name to it } }
        return found.filter { it.first !in hidden }.associate { it.first to it.second.choice }
    }

    /** When my next vote is cast: after my last one, also when this clock is behind. */
    fun nextVote(message: JSONObject, me: String, now: Long): Long = time(maxOf(now, message.optLong("at"), (votesOf(message, me).lastOrNull()?.at ?: -1) + 1))
        ?: throw LiChatException("Deine letzte Stimme trägt eine falsche Uhrzeit und lässt sich nicht mehr ändern")

    /** The end as I send it – also with the votes of people I blocked: missing, they would notice. */
    fun end(message: JSONObject, now: Long): JSONObject = JSONObject().put("t", "umfrage_ende").put("mid", message.optString("mid"))
        .put("id", ByteArray(8).also { java.security.SecureRandom().nextBytes(it) }.joinToString("") { "%02x".format(it) })
        .put("at", maxOf(now, message.optLong("at"))).put("stand", JSONObject().apply { latest(message).forEach { (name, vote) -> put(name, vote.json()) } })
}

private fun nowS() = System.currentTimeMillis() / 1000

/** Asks everybody in this conversation. */
fun Account.sendPoll(cid: String, question: String, answers: List<String>, several: Boolean, defer: Boolean = false): JSONObject {
    if (cid == CALLS) throw LiChatException("Eine Umfrage geht nicht als Rundruf")
    val given = answers.map { it.trim() }.filter { it.isNotEmpty() }
    if (question.isBlank() || given.size < 2) throw LiChatException("Eine Umfrage braucht eine Frage und mindestens zwei Antworten")
    if (Umfrage.alike(given)) throw LiChatException("Zwei Antworten sind gleich")
    val poll = Umfrage.checked(JSONObject().put("frage", question.trim()).put("antworten", JSONArray(given)).put("mehrfach", several))
        ?: throw LiChatException("In der Frage oder einer Antwort steht etwas, das hier nicht geht")
    return send(cid, Umfrage.text(poll), poll = poll, defer = defer)
}

/** Who chose what, without whom I blocked. */
fun Account.pollResult(message: JSONObject) = Umfrage.result(message, blocked.keys().asSequence().toSet())

/** Not after the end, and not on one of mine that nobody has yet: the vote would arrive before it. */
fun Account.canVote(cid: String, message: JSONObject) = Umfrage.of(message) != null && !Umfrage.ended(message) && chat(cid).optString("removed").isEmpty() &&
    !message.has("geloescht") && message.optString("status") !in setOf("wartet", "fehler", "geplant")

fun Account.canEndPoll(cid: String, message: JSONObject) = message.optString("from") == username && canVote(cid, message)

/** My choice (none takes it back). It shows at once; if it cannot be sent it is taken back, or I would see another result than the others. */
fun Account.vote(cid: String, mid: String, choice: List<Int>) {
    val data = synchronized(lock) {
        val message = findMessage(cid, mid) ?: throw LiChatException("Nachricht nicht gefunden")
        if (!canVote(cid, message)) throw LiChatException("Hier lässt sich nicht mehr abstimmen")
        val data = JSONObject().put("t", "stimme").put("mid", mid).put("wahl", JSONArray(choice)).put("at", Umfrage.nextVote(message, username, System.currentTimeMillis() / 1000))
        if (!Umfrage.heard(message, username, data)) throw LiChatException("Diese Auswahl geht hier nicht")
        data
    }
    onChange()
    try { groupMessage(cid, data, null) }
    catch (e: Exception) {
        synchronized(lock) { findMessage(cid, mid)?.takeIf { Umfrage.of(it) != null }?.let { Umfrage.takeBack(it, username, data.getLong("at")) }; save() }
        throw LiChatException("Deine Stimme ging nicht hinaus. Versuch es noch einmal.")
    }
}

/** My poll is over, for everybody and for good. */
fun Account.endPoll(cid: String, mid: String) {
    val end = synchronized(lock) {
        val message = findMessage(cid, mid) ?: throw LiChatException("Nachricht nicht gefunden")
        if (!canEndPoll(cid, message)) throw LiChatException("Diese Umfrage lässt sich nicht beenden")
        Umfrage.end(message, System.currentTimeMillis() / 1000).also { Umfrage.heard(message, username, it) }
    }
    onChange()
    try { groupMessage(cid, end, null) }
    catch (e: Exception) {
        synchronized(lock) { findMessage(cid, mid)?.let { m -> if (m.optJSONObject("umfrage_ende")?.optString("id") == end.getString("id")) m.remove("umfrage_ende") }; save() }
        throw LiChatException("Die Umfrage ist nicht beendet, LiChat erreicht gerade niemanden. Versuch es noch einmal.")
    }
}

private const val EARLY = 200

/** A vote or an end that arrived; whether there is something new to see. Before its poll (somebody on a third server had it
 *  first: from server to server there is no common order) it waits in the conversation. */
internal fun Account.heardPoll(cid: String, sender: String, data: JSONObject): Boolean {
    val mid = data.opt("mid") as? String ?: return false
    val message = findMessage(cid, mid)
    if (message != null) return Umfrage.heard(message, sender, data) && !blocked.has(sender)
    if (Regex("[0-9a-f]{16}").matches(mid)) {
        val early = chat(cid).optJSONArray("umfrage_frueh") ?: JSONArray()
        val all = (0 until early.length()).map { early.getJSONArray(it) } + JSONArray().put(sender).put(data)
        chat(cid).put("umfrage_frueh", JSONArray(all.takeLast(EARLY)))
    }
    return false
}

/** The poll is here: what waited for it counts now. */
internal fun Account.earlyVotes(cid: String, message: JSONObject) {
    val early = chat(cid).optJSONArray("umfrage_frueh") ?: return
    val (mine, rest) = (0 until early.length()).map { early.getJSONArray(it) }.partition { it.getJSONObject(1).optString("mid") == message.optString("mid") }
    mine.forEach { Umfrage.heard(message, it.getString(0), it.getJSONObject(1)) }
    if (rest.isEmpty()) chat(cid).remove("umfrage_frueh") else chat(cid).put("umfrage_frueh", JSONArray(rest))
}
