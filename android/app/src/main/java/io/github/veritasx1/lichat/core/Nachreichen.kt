package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import uniffi.lichat_core.CoreException
import uniffi.lichat_core.about
import java.security.MessageDigest

/*
 * What waits in the queue (profiles "ohne_schluessel", Fern.kt) while the keys change (5c213791). The twin of _how_noted, _once_more and _renew in
 * linux/lichat/fern.py; what is noted for which packet: shared/nachreichen/faelle.json.
 *
 * The core keeps the keys of the last three rounds and reads five packets back. A packet that waited longer could be read by nobody, so it is written
 * once more, at its place, from how things are now – never from a copy of a message. Beside the packet stand "chat", "epoche", "was" (its "t") and what
 * it takes to find the rest. A packet without them (LiChat 1.0.75) goes out as it is, and an older LiChat does not look at them.
 */

/** One round earlier than the core would allow, for a change that comes before it is fetched. */
internal const val MOST_BEHIND = 2
/** So many at a time: each is a gap for everybody else in the conversation. The test takes fewer. */
@Volatile internal var renewAtOnce = 20
private const val MOST_MADE = 2000
/** Written again from how it is now, there is nothing to note. */
private val STATE = setOf("roster", "profile", "name", "verlassen")
/** Worth nothing later. */
private val PASSING = setOf("tippt", "anruf", "kopplung")
/** A newer one that waits behind it says it all. */
private val LATEST = setOf("reaktion", "profile", "name")

/** What every packet that waits has, also in LiChat 1.0.75. */
private val BARE = setOf("to", "blob", "seit", "status", "teil", "zu")

internal fun digestOf(text: String?): String = MessageDigest.getInstance("SHA-256").digest((text ?: "").toByteArray()).hex().take(32)

internal class Renewal(private val a: Account) {
    /** What is in a packet and how often what waits in its conversation had been written again when it was made. */
    internal class Made(val cid: String, val content: JSONObject, val turn: Int, val keys: List<String>)

    private val made = LinkedHashMap<String, Made>()          // digest of the packet → until it is on its way (Elsewhere.post)
    private val turns = mutableMapOf<String, Int>()

    /** Under the lock. */
    internal fun keep(cid: String, content: JSONObject, blob: String) {
        made[digestOf(blob)] = Made(cid, content, turns[cid] ?: 0, if (content.optString("t") in Again.KINDS) a.again.keys(cid) else emptyList())
        while (made.size > MOST_MADE) made.remove(made.keys.first())
    }

    internal fun take(blob: String): Made? = synchronized(a.lock) { made.remove(digestOf(blob)) }

    /** What waits has been written again since: this one, made before, would be out of its order. → the packet to send, and what is in it. */
    internal fun inOrder(blob: String, was: Made?, to: List<String>): Pair<String, Made?> = synchronized(a.lock) {
        if (was == null || (turns[was.cid] ?: 0) == was.turn || a.changing(was.cid)) return blob to was
        val new = try { b64(byteArrayOf(MLS) + a.encrypted(was.cid, was.content)) } catch (_: CoreException) { return blob to was }          // not in it any more
        a.fern.countMissed(was.cid, a.targets(was.cid) - to.toSet())
        a.save()
        new to take(new)
    }

    /** The fields for a packet that has to wait. Under the lock. */
    internal fun howAgain(blob: String, was: Made?): JSONObject {
        val note = was?.let { howNoted(it.cid, it.content) } ?: a.profiles.optJSONObject("ausstehend_was")?.optJSONObject(digestOf(blob)) ?: return JSONObject()
        return JSONObject(note.toString()).put("epoche", about(unb64(blob).let { it.copyOfRange(1, it.size) }).epoch.toLong())
    }

    internal fun howNoted(cid: String, content: JSONObject): JSONObject {
        val kind = content.optString("t")
        val note = JSONObject().put("chat", cid).put("was", kind)
        fun early() { if (content.optBoolean("bisher")) note.put("bisher", true) }
        when (kind) {
            "text", "anhang" -> {
                note.put("mid", content.getString("mid"))
                if (content.optBoolean("einmal")) content.optString("beschreibung").takeIf { it.isNotEmpty() }?.let { note.put("worte", it) }          // forgotten in the message once it is sent
            }
            "bearbeiten", "stimme", "reaktion", "umfrage_ende", "anheften" -> { note.put("mid", content.getString("mid")); if (content.has("at")) note.put("at", content.get("at")) }
            "titel" -> { note.put("wert", digestOf(content.optString("titel"))); early() }
            "gruppenbild" -> { note.put("wert", digestOf(content.optString("bild"))); early() }
            "verschwinden" -> { note.put("wert", content.get("s")); early() }
            "status" -> note.put("id", content.getString("id"))
            in STATE, in PASSING -> { }
            else -> note.put("inhalt", JSONObject(content.toString()))               // receipts, a message called back, what my devices tell each other: never the words of a message
        }
        return note
    }

    /** What the packet has to say today; null: nothing any more. [later]: what waits behind it in that conversation. Under the lock. */
    internal fun onceMore(entry: JSONObject, later: List<JSONObject>): JSONObject? {
        val cid = entry.getString("chat"); val kind = entry.getString("was"); val mid = entry.optString("mid")
        entry.optJSONObject("inhalt")?.let { return if (kind == "quittung" && it.optString("art") == "gelesen" && !a.receiptsFor(cid)) null else it }
        if (kind in PASSING) return null
        val to = to(entry)
        if (kind in LATEST && later.any { it.optString("was") == kind && it.optString("mid") == mid && to(it).containsAll(to) }) return null
        val chat = a.chat(cid)
        val message = if (mid.isEmpty()) null else a.findMessage(cid, mid)
        val content = JSONObject().put("t", kind)
        when (kind) {
            "text", "anhang" -> {
                if (message == null || !a.mayLeave(cid, message)) return null
                val again = a.againContent(message)
                val waiting = later.count { it.optString("was") == "bearbeiten" && it.optString("mid") == mid }
                message.optJSONArray("bearbeitet")?.takeIf { waiting > 0 && it.length() > 0 }?.let { again.put("text", it.getJSONObject(maxOf(0, it.length() - waiting)).getString("text")) }          // they come behind it
                if (message.has("frist")) again.put("frist", message.getLong("frist"))
                entry.optString("worte").takeIf { it.isNotEmpty() }?.let { again.put("beschreibung", it) }
                return again
            }
            "bearbeiten" -> {
                if (message == null || !a.mayLeave(cid, message)) return null
                val at = entry.getLong("at"); val before = message.optJSONArray("bearbeitet")
                val text = if (message.has("bearbeitet_am") && message.getLong("bearbeitet_am") == at) message.optString("text")
                    else (0 until (before?.length() ?: 0)).map { before!!.getJSONObject(it) }.lastOrNull { it.optLong("at") == at }?.optString("text")
                return if (text.isNullOrEmpty()) null else content.put("mid", mid).put("text", text).put("at", at)
            }
            "reaktion", "stimme", "umfrage_ende" -> {
                if (message == null || message.optBoolean("zurueckgerufen")) return null
                content.put("mid", mid)
                if (kind == "reaktion") return content.put("emoji", message.optJSONObject("reaktionen")?.optString(a.username).orEmpty())
                val said = if (kind == "umfrage_ende") message.optJSONObject("umfrage_ende")
                    else message.optJSONObject("stimmen")?.optJSONArray(a.username)?.let { l -> (0 until l.length()).map { l.getJSONObject(it) }.firstOrNull { it.optLong("at") == entry.getLong("at") } }
                return said?.let { with(content, it) }
            }
            // The rest is how the conversation is: changed since, by me or somebody else, that word counts and not this one.
            "anheften" -> return if (chat.optString("nachricht_angeheftet") == mid) content.put("mid", mid) else null
            "titel" -> return chat.optString("title").takeIf { digestOf(it) == entry.getString("wert") }?.let { content.put("titel", it) }
            "gruppenbild" -> {
                val now = (chat.opt("bild") as? String).orEmpty(); val early = entry.optBoolean("bisher")
                if (digestOf(now) != entry.getString("wert") && !(early && now.isNotEmpty())) return null
                return content.put("bild", now).apply { if (early) put("bisher", true) }
            }
            "verschwinden" -> return if (entry.optBoolean("bisher")) a.vanishing.note(chat) else entry.getLong("wert").takeIf { it == a.vanishing.after(cid) }?.let { content.put("s", it) }
            "roster" -> return content.put("devices", chat.getJSONObject("roster")).put("title", chat.optString("title")).apply { if (chat.optBoolean("intern")) put("intern", true) }
            "profile" -> return content.put("bild", (a.profiles.opt("me") as? String).orEmpty())
            "name" -> return content.put("vorname", "").put("nachname", "").also { c -> a.profiles.optJSONObject("name")?.let { with(c, it) } }
            "status" -> return a.status.forOthers(entry.getString("id"))?.put("t", kind)
            "verlassen" -> return a.roles.farewell(cid)
        }
        return null
    }

    private fun with(o: JSONObject, more: JSONObject) = o.apply { for (k in more.keys()) if (k != "t" && k != "mid") put(k, more.get(k)) }
    private fun to(entry: JSONObject) = a.strings(entry.getJSONArray("to"))

    /** Before it goes out: too many changes ago nobody could read it. Then it is written once more, and what waits behind it in that conversation as well.
     *  False: not now. entry["to"] is empty when nothing is left to say. Under the lock, and only in the turn that sends (Elsewhere.sendKept): what is on its way stays as it is. */
    internal fun renew(entry: JSONObject): Boolean {
        val cid = entry.optString("chat")
        if (cid.isEmpty() || !a.chats.has(cid)) return true                          // as it is
        val epoch = a.turnOf(cid)?.epoch?.toLong() ?: return true
        if (!entry.optBoolean("neu") && epoch - entry.getLong("epoche") <= MOST_BEHIND) return true
        if (a.changing(cid)) return false                          // a change of mine comes first
        val kept = a.profiles.getJSONArray("ohne_schluessel").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }
        val mine = kept.dropWhile { it !== entry }.filter { it.optString("chat") == cid }; val now = a.targets(cid).toSet()
        turns[cid] = (turns[cid] ?: 0) + 1
        mine.forEach { it.put("neu", true) }          // all of them, before the first: if one fails, those behind it still must not go out as they are
        val done = try {
            for ((at, each) in mine.withIndex()) if (at < renewAtOnce) anew(cid, each, mine.drop(at + 1), now, epoch)
            true
        } catch (_: Exception) { false }              // with the next one; nothing else is held up
        a.profiles.put("ohne_schluessel", JSONArray(kept.filter { it.getJSONArray("to").length() > 0 }))
        mine.filter { it.getJSONArray("to").length() == 0 }.forEach { a.fern.lessWaits(it) }
        a.save()                              // before anything leaves: a key must not be used for two packets
        return done
    }

    /** The test lets it fail here. */
    internal var before: () -> Unit = { }

    private fun anew(cid: String, entry: JSONObject, later: List<JSONObject>, now: Set<String>, epoch: Long) {
        val content = try { onceMore(entry, later) } catch (_: Exception) {
            // What it is about is broken: it goes out as it is, like one from LiChat 1.0.75. It holds nothing up, and whoever cannot read it is told so.
            if (entry.optString("was") in setOf("text", "anhang")) entry.put("zu", JSONArray(listOf(cid, entry.optString("mid"))))          // which message still waits (Elsewhere.waitsNow)
            for (key in entry.keys().asSequence().toList()) if (key !in BARE) entry.remove(key)
            return
        }
        val to = if (content == null) emptyList() else to(entry).filter { it in now }
        if (to.isEmpty()) { entry.put("to", JSONArray()); return }
        before()
        val blob = b64(byteArrayOf(MLS) + a.encrypted(cid, content!!))
        a.again.sent(blob, take(blob))
        a.fern.countMissed(cid, now - to.toSet())
        entry.put("to", JSONArray(to)).put("blob", blob).put("epoche", epoch).remove("neu")
    }
}
