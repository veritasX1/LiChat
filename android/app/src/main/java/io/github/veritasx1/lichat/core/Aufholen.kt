package io.github.veritasx1.lichat.core

import org.json.JSONObject
import java.util.concurrent.ExecutionException
import java.util.concurrent.FutureTask
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException

/** It goes out by itself and can wait: changes of the group are still on their way to me. Stays owed. */
internal class NotYet : LiChatException("Die Gruppe wird gerade geändert. Versuch es gleich noch einmal.")

/**
 * After a break (16be33a8): before the first packet in a conversation the server is asked once whether this device has every change of the group.
 * What the person does takes them over first. What goes out by itself only asks, and waits until they have come by mail – for a week.
 */
internal class Behind(private val a: Account) {
    private enum class Found { All, Missing, Unsure }

    private var round = 0                                          // one more with every break
    private var seen = 0L                                          // when the mailbox was last emptied; 0: not since the start
    private val looked = mutableMapOf<String, Int>()               // chat → the round in which nothing was missing any more
    private val later = mutableMapOf<String, Long>()               // chat → its list could not be asked: not again before
    private val missing = mutableMapOf<String, Pair<Long, Long>>() // chat → the epoch in which something was missing, and when I asked
    private val itself = ThreadLocal<Boolean>()

    /** The mailbox has just been emptied. */
    fun fetched() = synchronized(this) {
        val now = System.currentTimeMillis()
        if (seen == 0L || kotlin.math.abs(now - seen) > BREAK_MS) round++
        seen = now
    }

    fun away() = synchronized(this) { seen = 0 }
    fun stale() = on && synchronized(this) { seen == 0L || kotlin.math.abs(System.currentTimeMillis() - seen) > BREAK_MS }

    /** Begun by me just now: nothing can be missing. */
    fun begun(cid: String): Unit = synchronized(this) { looked[cid] = round }

    /** For what is worth nothing later: never asks. */
    fun known(cid: String) = !on || synchronized(this) { !stale() && (looked[cid] == round || (later[cid] ?: 0) > System.currentTimeMillis()) }

    /** Everything written in here goes out by itself. */
    fun <T> byItself(work: () -> T): T {
        val before = itself.get()
        itself.set(true)
        try { return work() } finally { itself.set(before) }
    }

    /** Before a packet of this [kind] is encrypted. Throws [NotYet], or when my own server is out of reach. */
    fun before(cid: String, kind: String) {
        if (kind in KEYS) return
        if (itself.get() == true && kind in BY_ITSELF) { if (!mayTell(cid)) throw NotYet() } else ready(cid)
    }

    /** Something is missing there, and what goes out by itself waits. */
    fun lacking(cid: String) = on && synchronized(this) { missing.containsKey(cid) && looked[cid] != round }

    /** The person does something: what is missing is taken over first. */
    fun ready(cid: String) { look(cid, true) }

    /** It goes out by itself: may it now? My devices' own group never waits, nobody else writes in it. */
    fun mayTell(cid: String): Boolean {
        if (stale()) return false                                  // with the next fetch
        return look(cid, synchronized(a.lock) { a.chats.optJSONObject(cid)?.optBoolean("intern") == true })
    }

    private fun look(cid: String, take: Boolean): Boolean {
        if (!on || a.busy()) return true                                  // inside a change of the group: that asks for itself
        val epoch = synchronized(a.lock) { if (a.chats.has(cid)) a.turnOf(cid)?.epoch?.toLong() else null } ?: return true
        val now = System.currentTimeMillis()
        synchronized(this) {
            if (looked[cid] == round || (later[cid] ?: 0) > now) return true
            if (!take) missing[cid]?.let { (then, at) -> if (then == epoch && now - at in 0 until AGAIN_MS && !overdue(cid, epoch)) return false }
        }
        val found = if (!a.fern.isFar(cid)) work(cid, take) else {
            val task = FutureTask { work(cid, take) }
            Thread(task, "LiChat-Aufholen").start()
            try { task.get(ELSEWHERE_MS, TimeUnit.MILLISECONDS) }
            catch (_: TimeoutException) { unsure(cid) }            // it goes on beside this and may still find everything
            catch (e: ExecutionException) { throw e.cause ?: e }
        }
        return found != Found.Missing
    }

    private fun work(cid: String, take: Boolean): Found {
        val now = synchronized(this) { round }
        if (!take) {
            val turn = synchronized(a.lock) { a.turnOf(cid) } ?: return Found.All
            val answer = try { a.fern.order(cid, turn.list, JSONObject().put("epoche", turn.epoch.toLong()).put("zugang", turn.access.hex()), again = true) }
                catch (e: LiChatException) { if (refused(e) || a.fern.isFar(cid)) return unsure(cid) else throw e }
            if (answer.opt("aenderung") is String && !overdue(cid, turn.epoch.toLong())) {
                synchronized(this) { missing[cid] = turn.epoch.toLong() to System.currentTimeMillis() }
                return Found.Missing
            }
            if (answer.opt("aenderung") !is String) return all(cid, now)
        }
        var sure = true
        a.takeMissing(cid) { sure = false }
        return if (sure) all(cid, now) else unsure(cid)
    }

    private fun all(cid: String, now: Int): Found {
        synchronized(this) { looked[cid] = now; missing.remove(cid); later.remove(cid) }
        synchronized(a.lock) { if (a.chats.optJSONObject(cid)?.remove("wechsel_fehlen") != null) a.save() }
        return Found.All
    }

    /** Another server out of reach, or a list nobody knows: as it was before 1.1, and not asked with every packet. */
    private fun unsure(cid: String): Found { synchronized(this) { later[cid] = System.currentTimeMillis() + UNSURE_MS }; return Found.Unsure }

    /** Something has been missing for a week in this epoch: it will not come by mail any more. The server keeps it for thirty days. */
    private fun overdue(cid: String, epoch: Long): Boolean = synchronized(a.lock) {
        val chat = a.chats.optJSONObject(cid) ?: return false
        val now = System.currentTimeMillis() / 1000
        val since = chat.optJSONObject("wechsel_fehlen")?.takeIf { it.optLong("epoche", -1) == epoch }
        if (since == null) { chat.put("wechsel_fehlen", JSONObject().put("epoche", epoch).put("seit", now)); a.save() }
        since != null && now - since.optLong("seit") > WEEK_S
    }

    companion object {
        /** Off: everything as in LiChat 1.0.75. For the tests, and to take it back at one place. */
        @Volatile internal var on = true
        /** Delivery keys go out from how things are here, and once more when nothing is missing (Elsewhere.tellMyKey): the change that is missing may
         *  itself be waiting for that key at the other end, and with it taken over I could not write before their key is here. */
        private val KEYS = setOf("zustellung", "schluessel")
        /** What goes out after a fetch and nobody waits for. Anything else is something a person did. */
        internal val BY_ITSELF = setOf("quittung", "profile", "name", "geraete", "adressen", "verschwinden_kann", "status_gesehen", "nochmal")
        private const val BREAK_MS = 75_000L
        private const val ELSEWHERE_MS = 3_000L
        private const val UNSURE_MS = 60_000L
        private const val AGAIN_MS = 600_000L
        internal const val WEEK_S = 7 * 86400L
    }
}
