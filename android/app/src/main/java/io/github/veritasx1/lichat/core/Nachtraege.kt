package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.locks.ReentrantLock

/** A message taken back, corrected or reacted to: here it is so at once, for the others only when it has gone out. */
const val NOT_WITH_THEM = "Das ist noch nicht bei den anderen. LiChat versucht es weiter."
private val DEEDS = setOf("zurueckrufen", "bearbeiten", "reaktion")

/*
 * What I did to a message and the others have not heard of (4332da11). The twin of linux/lichat/nachtraege.py.
 * profiles "nachtraege": [{"chat", "nachricht"}], written in the same save as the change here, before anything goes out – also the first try goes by this
 * list. Taken off once my server has it. "at" stays the time of the deed: the others measure the two minutes by it, however late it comes.
 */
internal class Amendments(private val a: Account) {
    private enum class May { Go, Wait, Gone }

    private val turn = ReentrantLock()                                     // one at a time, so that nothing overtakes; never under a.lock
    private val leaving = mutableMapOf<String, Int>()                      // messages on their way at this moment (Account.deliver)
    @Volatile private var open = emptySet<String>()                        // for the screen, which waits for no lock

    private fun all() = a.profiles.optJSONArray(KEY)?.let { l -> (0 until l.length()).mapNotNull { l.optJSONObject(it) } }.orEmpty().filter { it.optJSONObject("nachricht")?.optString("t") in DEEDS }
    private fun said(entry: JSONObject) = entry.getJSONObject("nachricht")
    private fun key(cid: String, mid: String, kind: String) = "$cid $mid $kind"

    private fun put(entries: List<JSONObject>) { a.profiles.put(KEY, JSONArray(entries)); look() }
    internal fun look() { open = all().map { key(it.optString("chat"), said(it).optString("mid"), said(it).optString("t")) }.toSet() }

    /** The others do not have it yet. */
    fun open(cid: String, mid: String, kind: String) = key(cid, mid, kind) in open

    /** Under the lock, whoever calls saves: with the change itself. */
    fun note(cid: String, content: JSONObject) {
        val kind = content.getString("t"); val mid = content.getString("mid")
        put(all().filterNot { it.optString("chat") == cid && said(it).optString("mid") == mid && (kind == "zurueckrufen" || kind == "reaktion" && said(it).optString("t") == kind) } +
            JSONObject().put("chat", cid).put("nachricht", content))
    }

    private fun off(entry: JSONObject) = synchronized(a.lock) { val kept = all(); val left = kept.filter { it !== entry }; if (left.size < kept.size) { put(left); a.save() } }

    /** Under the lock. A message that has not left itself comes first; taking back never waits, but while that message is just going out. */
    private fun may(entry: JSONObject): May {
        val cid = entry.optString("chat"); val it = said(entry); val mid = it.optString("mid"); val kind = it.optString("t")
        if (!a.chats.has(cid)) return May.Gone
        val message = a.findMessage(cid, mid)
        if (kind != "zurueckrufen") {
            if (message == null || message.optBoolean("zurueckgerufen")) return May.Gone
            // corrected once more by an older LiChat meanwhile: that one counts
            if (kind == "bearbeiten" && it.optString("text") != message.optString("text") &&
                all().dropWhile { e -> e !== entry }.drop(1).none { e -> e.optString("chat") == cid && said(e).optString("mid") == mid && said(e).optString("t") == kind }) return May.Gone
            if (message.optString("from") == a.username && (message.optString("status") in setOf("wartet", "geplant") || message.optString("status") == "fehler" && !message.has("kein_platz"))) return May.Wait
        }
        // just joined, and who else is in there comes with the next fetch: it would go to nobody and count as told
        return if (a.chat(cid).let { c -> c.optString("removed").isNotEmpty() || (c.optJSONObject("roster")?.length() ?: 0) == 0 } || (leaving[key(cid, mid, "")] ?: 0) > 0) May.Wait else May.Go
    }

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
                val content = synchronized(a.lock) {
                    if (all().none { it === entry }) null                 // replaced meanwhile
                    else when (may(entry)) {
                        May.Gone -> { off(entry); null }
                        May.Wait -> null
                        May.Go -> JSONObject(said(entry).toString()).also { c -> if (c.optString("t") == "reaktion") { c.remove("at"); c.put("emoji", a.findMessage(chat, c.optString("mid"))?.optJSONObject("reaktionen")?.optString(a.username).orEmpty()) } }
                    }
                } ?: continue
                try { a.groupMessage(chat, content, null); off(entry); sent++ }
                catch (e: Exception) {
                    stuck.add(chat); a.crowded(e)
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
