package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import uniffi.lichat_core.Incoming

/** What lies in the mailbox, as it shows without the keys. */
internal sealed class Lies {
    data class Packet(val chat: String, val round: ULong, val change: Boolean) : Lies()
    /** Nothing moves across it: an invitation, or what cannot be told. */
    object Wall : Lies()
    /** Stays where it is and is in nobody's way (Fediverse, somebody who came back). */
    object Other : Lies()
}

/** As they lie in the mailbox → the places, as they are read (0d1703cd). Somebody's words that had to wait lie behind changes of the group since, and
 *  a few rounds later their keys are gone. Round by round, the change that ends one last; else as they came. shared/postfach/runden.json */
internal fun inRounds(found: List<Lies>): List<Int> {
    val order = found.indices.toMutableList(); val places = LinkedHashMap<String, MutableList<Int>>()
    fun settled() {
        for (there in places.values) {
            val sorted = there.sortedWith(compareBy({ (found[it] as Lies.Packet).round }, { (found[it] as Lies.Packet).change }))
            there.forEachIndexed { i, place -> order[place] = sorted[i] }
        }
        places.clear()
    }
    found.forEachIndexed { place, what -> when (what) { is Lies.Packet -> places.getOrPut(what.chat) { mutableListOf() }.add(place); Lies.Wall -> settled(); Lies.Other -> Unit } }
    settled()
    return order
}

/**
 * What was said about a message before the message itself came (a3f34ebe): somebody's words waited for room in my mailbox, or for their connection.
 *
 * A reaction, a correction, a message called back, pinned, or opened once on another device of mine: kept in the conversation, "frueh":
 * [{"von", "inhalt": the packet's text as it came, "an": when my server had it, "seit": when I read it}], and read again right after the message – by the
 * same rules as ever. Only on this device: neither linking nor a backup takes it along. The twin of linux/lichat/frueh.py. All of it under the lock.
 */
internal class Early(private val a: Account) {
    private val mid = Regex("[0-9a-f]{16}")
    /** For the tests. */
    internal var most = 100; internal var each = 40

    private fun all(chat: JSONObject) = chat.optJSONArray(KEY)?.let { l -> (0 until l.length()).mapNotNull { l.optJSONObject(it) } }.orEmpty()
    private fun keep(chat: JSONObject, kept: List<JSONObject>) { if (kept.isEmpty()) chat.remove(KEY) else chat.put(KEY, JSONArray(kept)) }
    private fun said(entry: JSONObject) = runCatching { JSONObject(entry.optString("inhalt")) }.getOrDefault(JSONObject())

    /** About a message that is not here. It may still come. → no news */
    fun before(cid: String, received: Incoming.Message, about: String, arrived: Double): List<News> {
        if (!mid.matches(about)) return emptyList()
        val chat = a.chat(cid); val kept = all(chat).toMutableList()
        val theirs = kept.filter { it.optString("von") == received.sender }
        if (theirs.size >= each) kept.remove(theirs.first())          // nobody takes the room of the others
        kept.add(JSONObject().put("von", received.sender).put("inhalt", String(received.payload)).put("an", arrived).put("seit", System.currentTimeMillis() / 1000))
        while (kept.size > most || kept.sumOf { it.optString("inhalt").length } > LONGEST) kept.removeAt(0)
        keep(chat, kept); return emptyList()
    }

    /** Something else was pinned since, or nothing is: the one that never turned up is not it any more. */
    fun pinOver(chat: JSONObject) { if (chat.has(KEY)) keep(chat, all(chat).filter { said(it).optString("t") != "anheften" }) }

    /** Right after a packet: was it a message somebody spoke of already? [news]: what it gave; [read]: takes one in, with when my server had it. → all of it */
    fun nowHere(cid: String, news: List<News>, read: (Incoming.Message, Double) -> List<News>): List<News> {
        val chat = a.chats.optJSONObject(cid) ?: return news
        val early = all(chat).ifEmpty { return news }
        val mine = early.filter { a.findMessage(cid, said(it).optString("mid")) != null }.ifEmpty { return news }
        keep(chat, early.filter { e -> mine.none { it === e } })
        var first = news; val more = mutableListOf<News>()
        for (entry in mine) {
            val what = said(entry)
            val got = try { read(Incoming.Message(cid.unhex(), entry.optString("von"), ByteArray(0), entry.optString("inhalt").toByteArray()), entry.optDouble("an", 0.0)) }
                catch (_: Exception) { continue }          // nonsense in it: the message itself is fine
            more += got
            if (got.none { it.kind == News.Kind.Edited }) continue
            val now = a.findMessage(cid, what.optString("mid")) ?: continue          // never told as it was before
            first = if (now.optBoolean("zurueckgerufen")) first.filter { it.kind != News.Kind.Text } else first.map { if (it.kind == News.Kind.Text) it.copy(text = describe(now)) else it }
        }
        return first + more
    }

    /** What never came. Not kept longer than the messages themselves would be. → was there any? */
    fun over(now: Long): Boolean {
        var over = false
        for (cid in a.chats.keys().asSequence().toList()) {
            val chat = a.chats.optJSONObject(cid) ?: continue; val early = all(chat)
            if (early.isEmpty()) continue
            val longest = a.vanishing.after(cid).let { if (it > 0) minOf(it, DAYS) else DAYS }
            val kept = early.filter { it.optLong("seit") > now - longest }
            if (kept.size < early.size) { over = true; keep(chat, kept) }
        }
        return over
    }

    companion object { const val KEY = "frueh"; private const val LONGEST = 100_000; private const val DAYS = 7 * 86400L }
}
