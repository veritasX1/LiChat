package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.locks.ReentrantLock

/** A message taken back, corrected or reacted to: here it is so at once, for the others only when it has gone out. */
const val NOT_WITH_THEM = "Das ist noch nicht bei den anderen. LiChat versucht es weiter."
/** What a group has once (731254d6): only the last one of each counts. */
private val SHARED = setOf("titel", "gruppenbild", "anheften")
/** A one-time picture or voice message I opened: until my other devices know, they would open it once more. */
internal const val OPENED = "einmal_geoeffnet"
/** My vote in a poll and the end of mine (41729119): taken back here because only the server's answer got lost, they would count for everybody else.
 *  Both carry their time and count once, however often they arrive. */
internal const val VOTE = "stimme"
internal const val POLL_OVER = "umfrage_ende"
private val DEEDS = setOf("zurueckrufen", "bearbeiten", "reaktion", "bildschirmfoto", OPENED, VOTE, POLL_OVER) + SHARED

/*
 * What I did to a message and the others have not heard of (4332da11). The twin of linux/lichat/nachtraege.py.
 * profiles "nachtraege": [{"chat", "nachricht"}], written in the same save as the change here, before anything goes out – also the first try goes by this
 * list. Taken off once my server has it. "at" stays the time of the deed: the others measure the two minutes by it, however late it comes. Of what a group
 * has once it is the time of my server, as is that of what comes in: the clock here may be wrong. "mid" is always there, 1.1 on Ubuntu insists on it.
 */
/** Before it went out something later came in: that counts. */
internal class NoLonger : Exception()

internal class Amendments(private val a: Account) {
    private enum class May { Go, Wait, Gone }

    private val turn = ReentrantLock()                                     // one at a time, so that nothing overtakes; never under a.lock
    private val leaving = mutableMapOf<String, Int>()                      // messages on their way at this moment (Account.deliver)
    @Volatile private var open = emptySet<String>()                        // for the screen, which waits for no lock

    /** Polls I just voted in or ended, while that goes out. */
    val polls: MutableSet<String> = java.util.concurrent.ConcurrentHashMap.newKeySet()

    private fun all() = a.profiles.optJSONArray(KEY)?.let { l -> (0 until l.length()).mapNotNull { l.optJSONObject(it) } }.orEmpty().filter { it.optJSONObject("nachricht")?.optString("t") in DEEDS }
    private fun said(entry: JSONObject) = entry.getJSONObject("nachricht")
    private fun key(cid: String, mid: String, kind: String) = "$cid $mid $kind"

    private fun put(entries: List<JSONObject>) { a.profiles.put(KEY, JSONArray(entries)); look() }
    internal fun look() { open = all().map { key(it.optString("chat"), said(it).optString("mid"), said(it).optString("t")) }.toSet() }

    /** The others do not have it yet. */
    fun open(cid: String, mid: String, kind: String) = key(cid, mid, kind) in open

    /** Under the lock, whoever calls saves: with the change itself. */
    fun note(cid: String, content: JSONObject) {
        val kind = content.getString("t"); val mid = content.optString("mid")
        put(all().filterNot { it.optString("chat") == cid && said(it).optString("mid") == mid && said(it).optString("t") !in SHARED && (kind == "zurueckrufen" || kind in setOf("reaktion", VOTE) && said(it).optString("t") == kind) } +
            JSONObject().put("chat", cid).put("nachricht", content))
    }

    /** The same for the name, the picture and the pinned message of a group. [before]: what the others have, should it not be mine to change by then. */
    fun shared(cid: String, content: JSONObject, before: Any?) {
        val kind = content.getString("t"); val old = all().firstOrNull { it.optString("chat") == cid && said(it).optString("t") == kind }
        put(all().filter { it !== old } + JSONObject().put("chat", cid).put("nachricht", content).put("vorher", (if (old != null) old.opt("vorher") else before) ?: JSONObject.NULL))
    }

    /** Under the lock: somebody else set [kind] to [value]; my server took that at [arrived]. Before I did it: mine stays and goes out after it,
     *  so that all end with mine. Otherwise theirs counts. → does mine stay? */
    fun stays(cid: String, kind: String, arrived: Double, value: Any?): Boolean {
        val mine = all().firstOrNull { it.optString("chat") == cid && said(it).optString("t") == kind } ?: return false
        if (arrived > 0 && arrived < said(mine).optLong("at")) { mine.put("vorher", value ?: JSONObject.NULL); return true }
        put(all().filter { it !== mine }); return false
    }

    /** Under the lock: somebody came in, and what they bring along carries the name from before. Mine still goes out. → does it stay? */
    fun named(cid: String, title: String): Boolean =
        all().firstOrNull { it.optString("chat") == cid && said(it).optString("t") == "titel" }?.put("vorher", title) != null

    /** Not mine to change any more: here it is again what the others have. */
    private fun undo(entry: JSONObject) = synchronized(a.lock) {
        val field = when (said(entry).optString("t")) { "titel" -> "title"; "gruppenbild" -> "bild"; else -> null }
        val chat = a.chats.optJSONObject(entry.optString("chat"))
        if (field != null && chat != null && all().any { it === entry }) {
            chat.put(field, entry.opt("vorher") ?: JSONObject.NULL)
            a.system(chat, if (field == "title") "Du kannst den Gruppennamen nicht mehr ändern. Es gilt wieder der vorige." else "Du kannst das Gruppenbild nicht mehr ändern. Es gilt wieder das vorige.")
        }
    }

    private fun off(entry: JSONObject) = synchronized(a.lock) { val kept = all(); val left = kept.filter { it !== entry }; if (left.size < kept.size) { put(left); a.save() } }

    /** Pinned and then taken back: nothing is pinned now. The others are told so, they may never have had that message. */
    private fun pinGone(entry: JSONObject) = said(entry).optString("t") == "anheften" && a.findMessage(entry.optString("chat"), said(entry).optString("mid"))?.optBoolean("zurueckgerufen") == true

    /** Under the lock. A message that has not left itself comes first; taking back never waits, but while that message is just going out. */
    private fun may(entry: JSONObject): May {
        val cid = entry.optString("chat"); val it = said(entry); val mid = it.optString("mid"); val kind = it.optString("t")
        if (!a.chats.has(cid)) return May.Gone
        val chat = a.chat(cid)
        if (chat.has("wartet")) return May.Wait          // back out of a backup, not taken in again yet
        if ((kind == "titel" || kind == "gruppenbild") && chat.optString("removed").isEmpty() && !a.roles.may(cid, Wish.Name)) return May.Gone
        if (kind == "anheften" && chat.optString("nachricht_angeheftet") != mid) return May.Gone
        val message = if (mid.isEmpty()) null else a.findMessage(cid, mid)
        if (kind == OPENED && message?.optBoolean("zurueckgerufen") == true) return May.Gone          // deleted here since: they are told all the same
        if (kind != "zurueckrufen" && kind != "bildschirmfoto" && kind != OPENED && mid.isNotEmpty() && !pinGone(entry)) {
            if (message == null || message.optBoolean("zurueckgerufen")) return May.Gone
            // corrected once more by an older LiChat meanwhile: that one counts
            if (kind == "bearbeiten" && it.optString("text") != message.optString("text") &&
                all().dropWhile { e -> e !== entry }.drop(1).none { e -> e.optString("chat") == cid && said(e).optString("mid") == mid && said(e).optString("t") == kind }) return May.Gone
            if (message.optString("from") == a.username && (message.optString("status") in setOf("wartet", "geplant") || message.optString("status") == "fehler" && !message.has("kein_platz"))) return May.Wait
        }
        // just joined, and who else is in there comes with the next fetch: it would go to nobody and count as told
        return if (a.chat(cid).let { c -> c.optString("removed").isNotEmpty() || (c.optJSONObject("roster")?.length() ?: 0) == 0 } || (leaving[key(cid, mid, "")] ?: 0) > 0) May.Wait else May.Go
    }

    /** Under the lock, for a backup (9ea37b93): called back, opened once, a vote or the end of a poll – if this device is lost, the one that comes back still has to say so. Said twice
     *  they do no harm; an old correction, reaction or name would take the place of a newer one, so these are left out. */
    fun toKeep(chats: JSONObject): List<JSONObject> = all().filter { said(it).optString("t") in setOf("zurueckrufen", OPENED, VOTE, POLL_OVER) && chats.has(it.optString("chat")) }
        .map { JSONObject().put("chat", it.optString("chat")).put("nachricht", JSONObject(said(it).toString())) }

    /** Under the lock: the conversation goes on in another one. */
    fun moved(cid: String, new: String) { val mine = all().filter { it.optString("chat") == cid }; if (mine.isNotEmpty()) { mine.forEach { it.put("chat", new) }; look() } }

    /** What could go out now, for the pauses between the tries (Account.resendNow). */
    fun waiting(): Set<String> = synchronized(a.lock) { all().filter { may(it) != May.Wait }.map { said(it).let { m -> m.optString("mid") + m.optString("t") + m.optLong("at") } }.toSet() }

    /** Everything that waits, or only [cid]'s, each conversation in its order → how many went out. One that fails holds up its own conversation only.
     *  [asked]: somebody just did it and hears when it did not go out; otherwise whoever is at it already goes on alone. */
    fun send(cid: String? = null, asked: Boolean = false): Int {
        if (turn.isHeldByCurrentThread) return 0                          // on the way of one of them
        if (asked) turn.lock() else if (!turn.tryLock()) return 0
        try {
            var sent = 0; val stuck = mutableSetOf<String>()
            for (entry in synchronized(a.lock) { all() }) {
                val chat = entry.optString("chat")
                if (cid != null && chat != cid || chat in stuck) continue
                fun now() = synchronized(a.lock) {
                    if (all().none { it === entry }) null                 // replaced meanwhile
                    else when (may(entry)) {
                        May.Gone -> { undo(entry); off(entry); null }
                        May.Wait -> null
                        May.Go -> JSONObject(said(entry).toString()).also { c ->
                            if (c.optString("t") in SHARED || c.optString("t") == "bildschirmfoto" || c.optString("t") == OPENED) c.remove("at")
                            if (pinGone(entry)) c.put("mid", "")
                            if (c.optString("t") == "titel") c.put("titel", a.chat(chat).optString("title"))
                            if (c.optString("t") == "gruppenbild") c.put("bild", (a.chat(chat).opt("bild") as? String).orEmpty())
                            if (c.optString("t") == "reaktion") { c.remove("at"); c.put("emoji", a.findMessage(chat, c.optString("mid"))?.optJSONObject("reaktionen")?.optString(a.username).orEmpty()) } }
                    }
                }
                val once = said(entry).optString("t") in SHARED
                try {
                    if (once && now() != null) a.catchUpFirst(now = true)          // what somebody changed after me has to be here before mine goes out
                    val content = now() ?: continue
                    if (content.optString("t") == OPENED) a.openedThere(chat, content.optString("mid"))
                    a.groupMessage(chat, content, null, still = if (once) ({ now()?.toString() == content.toString() }) else null); off(entry); sent++
                }
                catch (_: NoLonger) { }
                catch (e: Exception) {
                    stuck.add(chat); a.crowded(e)
                    if (synchronized(a.lock) { a.own.returning }) { if (asked) throw DevicesOpen() else break }
                    if (asked) throw LiChatException(NOT_WITH_THEM, detail = e.toString())
                    // no way to my server, or it has enough of me for now: that goes for the others, too
                    if (e is LiChatException && (e.status == 429 || e.message in UNREACHABLE && !a.fern.isFar(chat))) break
                }
            }
            return sent
        } finally { turn.unlock() }
    }

    /** While [mid] itself goes out, taking it back waits: it would come first and find nothing. Afterwards it goes, however that ended. */
    fun <T> around(cid: String, mid: String, work: () -> T): T {
        val k = key(cid, mid, "")
        synchronized(a.lock) { leaving[k] = (leaving[k] ?: 0) + 1 }
        try { return work() } finally {
            val some = synchronized(a.lock) { leaving[k]!!.let { if (it > 1) leaving[k] = it - 1 else leaving.remove(k) }; all().any { it.optString("chat") == cid } }
            if (some) runCatching { send(cid) }
        }
    }

    companion object { const val KEY = "nachtraege" }
}
