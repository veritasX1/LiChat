package io.github.veritasx1.lichat.core

import org.json.JSONObject
import uniffi.lichat_core.CoreException

/*
 * „… sendet mit Tönen“ (d013c546): the other side learns that something is about to sound, blink or be morsed for them. The twin of
 * linux/lichat/hinweis.py.
 *
 * {"t": "kopplung", "id", "weg", "an": true, "sek"}   it begins, or goes on (the same id)
 * {"t": "kopplung", "id", "an": false}                it is over
 * {"t": "kopplung", "id", "bereit": true}             I listen
 *
 * Fleeting like „tippt“: end-to-end, only between two people, nothing of it is stored and no word of the message is in it. Never in the
 * Fediverse, in requests, or for a call to everybody. How long it holds is counted here, from when my server got it: a clock that is
 * wrong on either side does not matter. The microphone or the camera only open when somebody taps.
 *
 * Both at once the same way: the smaller id goes first. The other side listens meanwhile, says „bereit“, and follows when the first is
 * over. Nobody says „bereit“ while something of their own sounds or goes first. Who begins with a hint already on the screen takes a
 * greater id than that one.
 */

internal val COUPLING_WAYS = setOf("ton", "licht", "morseton", "morselicht")
/** s one packet holds at most: whoever takes longer says so again. */
const val COUPLING_HINT_MAX = 120
/** s between two notifications about the same person. */
private const val COUPLING_NOTE_EVERY = 10

/** What somebody announces right now; [rest] in seconds. */
data class CouplingHint(val id: String, val from: String, val way: String, val rest: Double)

class Hints(private val a: Account) {
    private class Shown(val id: String, val from: String, val way: String, val until: Double)
    internal class Mine(val id: String, val way: String) {
        @Volatile var heard: String? = null
        /** It sounds or blinks. */
        var begun = false
    }
    // all of this only in memory
    private val shown = mutableMapOf<String, Shown>()
    /** The same, once „bereit“ went out: no longer offered, but it still goes first. */
    private val answered = mutableMapOf<String, Shown>()
    internal val mine = java.util.concurrent.ConcurrentHashMap<String, Mine>()
    /** Ids that are over or were answered: a late packet does not bring them back. */
    private val gone = ArrayDeque<String>()
    private val noted = mutableMapOf<String, Double>()
    /** Seconds since the phone started, sleep included. */
    internal var clock: () -> Double = { android.os.SystemClock.elapsedRealtime() / 1000.0 }

    var wanted: Boolean
        get() = a.profiles.optBoolean("kopplungshinweis", true)
        set(on) {
            synchronized(a.lock) { a.profiles.put("kopplungshinweis", on); if (!on) shown.clear(); a.save() }
            a.onChange()
            a.tellOwnDevices(JSONObject().put("t", "einstellungen").put("kopplungshinweis", on))
        }

    /** The one other person in here; null where there is nobody to tell. */
    internal fun partner(cid: String): String? = synchronized(a.lock) {
        val chat = a.chats.optJSONObject(cid)
        if (isFediId(cid) || chat == null || chat.optString("removed").isNotEmpty() || chat.optBoolean("intern") || chat.optBoolean("anfrage") || a.lists.guarded(cid) || a.turnOf(cid) == null) null
        else a.members(cid).filter { it != a.username }.singleOrNull()?.takeIf { !a.blocked.has(it) }
    }

    /** Whether it went out. Nothing is kept for later: tomorrow it means nothing. */
    private fun send(cid: String, what: JSONObject): Boolean = try { a.fleeting(cid, what.put("t", "kopplung")) } catch (e: LiChatException) { false } catch (e: CoreException) { false } catch (e: java.io.IOException) { false }

    private fun seconds(s: Double) = Math.round(s).toInt().coerceIn(1, COUPLING_HINT_MAX)
    private fun going(m: Mine, s: Double) = JSONObject().put("id", m.id).put("weg", m.way).put("an", true).put("sek", seconds(s))

    /** It is about to begin, [seconds] with the waiting → the id, or null: nobody learns of it, so nothing is worth waiting for. */
    fun begin(cid: String, way: String, seconds: Double): String? {
        if (way !in COUPLING_WAYS || !wanted || partner(cid) == null) return null
        val random = java.security.SecureRandom()
        val own = synchronized(a.lock) {
            val shown = before(cid, way)
            var id = ByteArray(8).also(random::nextBytes).hex()
            if (shown != null && id <= shown.id) id = java.math.BigInteger(shown.id, 16).add(java.math.BigInteger(32, random)).add(java.math.BigInteger.ONE)
                .min(java.math.BigInteger("f".repeat(16), 16)).toString(16).padStart(16, '0')
            Mine(id, way)
        }
        mine[cid] = own; a.onChange()      // before it goes out: the answer may be quicker than the server's
        if (send(cid, going(own, seconds))) return own.id
        mine.remove(cid, own); a.onChange(); return null
    }

    fun renew(cid: String, id: String, seconds: Double): Boolean { val own = mine[cid]; return own?.id == id && partner(cid) != null && send(cid, going(own, seconds)) }

    /** Over, or broken off. */
    fun end(cid: String, id: String): Boolean {
        val own = mine[cid]
        if (own == null || own.id != id || !mine.remove(cid, own)) return false
        a.onChange()
        return partner(cid) != null && send(cid, JSONObject().put("id", id).put("an", false))
    }

    /** Mine sounds or blinks from now on: from here it lets nobody go first. */
    fun begun(cid: String) = synchronized(a.lock) { mine[cid]?.begun = true }

    /** What the other side has announced for the same way, answered or not. */
    private fun before(cid: String, way: String) = listOfNotNull(answered[cid], shown[cid]).firstOrNull { it.way == way && it.until > clock() && !a.blocked.has(it.from) }

    /** Whether the other side sends this way right now, or is about to. */
    fun taken(cid: String, way: String) = synchronized(a.lock) { before(cid, way) != null }

    /** Who goes before mine, or null: then it is my turn (and time to say so again, renew). */
    fun waits(cid: String): String? = synchronized(a.lock) {
        val own = mine[cid]?.takeIf { !it.begun } ?: return null
        before(cid, own.way)?.takeIf { it.id < own.id }?.from
    }

    /** The microphone or the camera is open: they may begin; my other devices no longer offer it. False too while mine goes first. */
    fun ready(cid: String, id: String): Boolean {
        synchronized(a.lock) {
            val s = shown[cid]?.takeIf { it.id == id } ?: return false
            mine[cid]?.let { own -> if (own.begun || s.way != own.way || id >= own.id) return false }
            shown.remove(cid); answered[cid] = s; over(id)
        }
        a.onChange()                       // no news comes for what I did myself: the offer goes away now, not when its time is up
        return partner(cid) != null && send(cid, JSONObject().put("id", id).put("bereit", true))
    }

    /** What somebody announces in this chat right now. */
    fun now(cid: String): CouplingHint? = synchronized(a.lock) {
        val s = shown[cid] ?: return null; val rest = s.until - clock()
        if (rest <= 0 || a.blocked.has(s.from) || !wanted) { shown.remove(cid); null } else CouplingHint(s.id, s.from, s.way, rest)
    }

    /** Who listens to mine. */
    fun heard(cid: String, id: String): String? = mine[cid]?.takeIf { it.id == id }?.heard

    private fun over(id: String) { gone.addLast(id); while (gone.size > 50) gone.removeFirst() }

    /** Under the lock; [age]: seconds since my server got it. News.text: beginn | weiter | bereit | ende; attachment: id, way; silent: no notification. */
    internal fun heard(cid: String, sender: String, data: JSONObject, age: Double): List<News> {
        val id = (data.opt("id") as? String)?.takeIf { Regex("[0-9a-f]{16}").matches(it) } ?: return emptyList()
        val s = shown[cid]; val own = mine[cid]
        fun news(what: String, from: String, way: String, silent: Boolean = true) =
            listOf(News(cid, News.Kind.Hint, from = from, text = what, attachment = JSONObject().put("id", id).put("way", way), silent = silent))
        if (data.opt("bereit") == true) {
            if (sender == a.username) {                 // another device of mine listens
                over(id); if (s?.id == id) { shown.remove(cid); answered[cid] = s; return news("ende", s.from, s.way) }
            } else if (own?.id == id && own.heard == null) { own.heard = sender; return news("bereit", sender, own.way) }
            return emptyList()
        }
        if (sender == a.username) return emptyList()
        val before = answered[cid]?.takeIf { it.id == id && it.from == sender }
        if (data.opt("an") == false) {
            over(id)
            if (before != null) answered.remove(cid)
            if (s == null || s.id != id || s.from != sender) return emptyList()          // a late end does not take away the next one
            shown.remove(cid); return news("ende", sender, s.way)
        }
        val way = data.opt("weg") as? String; val seconds = (data.opt("sek") as? Number)?.toDouble() ?: return emptyList()
        if (before != null && data.opt("an") == true && seconds > 0 && seconds < 1e6) {          // it takes longer
            answered[cid] = Shown(id, sender, before.way, clock() + minOf(seconds, COUPLING_HINT_MAX.toDouble()) - maxOf(0.0, age)); return emptyList()
        }
        if (data.opt("an") != true || way == null || way !in COUPLING_WAYS || !(seconds > 0 && seconds < 1e6) || id in gone || !wanted || partner(cid) != sender) return emptyList()
        val now = clock(); val rest = minOf(seconds, COUPLING_HINT_MAX.toDouble()) - maxOf(0.0, age)
        if (rest <= 0) return emptyList()
        val again = s != null && s.id == id && s.until > now
        shown[cid] = Shown(id, sender, way, now + rest)
        val note = !again && !a.chat(cid).optBoolean("stumm") && now - (noted[sender] ?: Double.NEGATIVE_INFINITY) >= COUPLING_NOTE_EVERY
        if (note) noted[sender] = now
        return news(if (again) "weiter" else "beginn", sender, way, !note)
    }
}
