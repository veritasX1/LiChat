package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import uniffi.lichat_core.CoreException
import uniffi.lichat_core.about

/**
 * A packet that came too late (037e41d5): the keys changed more often than the core keeps them while it was on its way, so nobody can read it here any
 * more. Whoever cannot read it asks for it by its fingerprint ({"t": "nochmal", "pakete": […], "geraet": who asks}), and whoever sent it writes it once
 * more, for that device alone, with "nachgereicht": the fingerprint. It takes the place of the grey line.
 *
 * Everything is encrypted for the whole group as it is now, and that only one device gets a packet is up to the server. So nothing is said again once
 * anybody has come in since, and words not to somebody who had them already – a device in the wrong hands must not get back what was read and deleted.
 * The rules, for both apps: shared/nachfragen/faelle.json.
 *
 * "gesendet": what I sent, newest last – {"p": fingerprint, "an": the keys in the group then, "seit", "schon": who got it again, and the note of
 * Nachreichen.kt}; never the words. "nachfragen": what I ask for, [{"chat", "p", "seit", "gefragt"}]. "nachreichen": what I am asked for, [{"p", "geraet", "von", "s": key}].
 * All three only on this device. An older LiChat neither asks nor answers, and shows nothing. The twin of linux/lichat/nachfragen.py.
 */
internal class Again(private val a: Account) {
    companion object {
        const val SENT = "gesendet"; const val ASKING = "nachfragen"; const val OWED = "nachreichen"
        /** What is worth asking for: words, what was done to them, and what else leaves a grey line although nobody misses a word. Not what an old state
         *  of could overwrite a newer one: devices, keys, addresses. */
        val KINDS = setOf("text", "anhang", "bearbeiten", "zurueckrufen", "stimme", "reaktion", "umfrage_ende", "anheften", "titel", "gruppenbild", "verschwinden", "quittung", "profile", "name")
        const val MOST_SENT = 300; const val MOST_RECEIPTS = 300          // apart, or they push out the messages
        const val MOST_ASKED = 50              // in one packet
        const val MOST_AN_HOUR = 100           // for one device
        const val LONGEST = 7 * 86400L
        val WORDS = setOf("text", "anhang", "bearbeiten")
        private val PRINT = Regex("[0-9a-f]{32}")
        fun print(blob: ByteArray) = sha256(blob).take(32)
        /** A key, short enough to be kept three hundred times. */
        private fun short(key: ByteArray) = sha256(key).take(16)
        private fun sha256(data: ByteArray) = java.security.MessageDigest.getInstance("SHA-256").digest(data).hex()

        /** [then], [now]: the keys in the group when it was sent, and today; [age] in seconds; [had]: „zugestellt“ or „gelesen“ from that person. */
        internal fun may(asks: String, then: Collection<String>, now: Collection<String>, already: Collection<String>, age: Long, words: Boolean, had: Boolean) =
            asks in then && asks in now && then.containsAll(now) && asks !in already && age in 0..LONGEST && !(words && had)

        /** What is left of the time a message has; null: not worth sending any more, or no time at all. */
        internal fun rest(limit: Long, sent: Long, now: Long): Long? = Vanishing.limit(limit - maxOf(0, now - sent))
    }

    private fun list(key: String) = a.profiles.optJSONArray(key)?.let { l -> (0 until l.length()).map { l.getJSONObject(it) } }.orEmpty()
    private fun keep(key: String, all: List<JSONObject>) { if (all.isEmpty()) a.profiles.remove(key) else a.profiles.put(key, JSONArray(all)) }
    /** Who can read what is written now. */
    fun keys(cid: String) = a.device.identities(cid.unhex()).map { short(it.key) }
    private fun now() = System.currentTimeMillis() / 1000

    // ------------------------------------------------------------------------------------------ whoever sent it

    /** This packet leaves. Under the lock. */
    fun sent(blob: String, made: Renewal.Made?) {
        if (made == null || made.content.optString("t") !in KINDS || made.content.has("nachgereicht")) return
        if (made.content.optBoolean("einmal") || made.content.has("einmal_ton")) return          // to be seen once: never a second time
        // Whatever shape it has: a packet that cannot be noted is not said again, but it goes out all the same.
        val note = try { a.renewal.howNoted(made.cid, made.content) } catch (_: org.json.JSONException) { return }
        val p = print(unb64(blob)); val all = list(SENT)
        if (all.any { it.optString("p") == p } || a.chats.optJSONObject(note.optString("chat"))?.optBoolean("intern") != false) return
        val entry = JSONObject(note.toString()).put("p", p).put("an", JSONArray(made.keys)).put("seit", now())
        for (k in listOf("epoche", "neu", "to", "blob", "status", "teil", "zu")) entry.remove(k)
        val (receipts, others) = (all.filter { it.optLong("seit") > now() - LONGEST } + entry).partition { it.optString("was") == "quittung" }
        keep(SENT, others.takeLast(MOST_SENT) + receipts.takeLast(MOST_RECEIPTS))
    }

    /** Somebody could not read these. Under the lock. */
    fun asked(cid: String, sender: String, key: ByteArray, data: JSONObject) {
        val given = data.optString("geraet")
        val device = if (far(sender)) "$given@${sender.substringAfter('@')}" else given
        if (far(given) || device !in a.strings(a.chat(cid).getJSONObject("roster").optJSONArray(sender)) || device == a.deviceId) return
        val mine = list(SENT).filter { it.optString("chat") == cid }.associateBy { it.optString("p") }; val owed = list(OWED).toMutableList()
        for (p in data.optJSONArray("pakete").let { l -> (0 until minOf(l?.length() ?: 0, MOST_ASKED)).mapNotNull { l!!.opt(it) as? String } }.distinct()) {
            val entry = mine[p] ?: continue
            if (!allowed(entry, sender, short(key))) continue
            entry.put("schon", JSONArray(a.strings(entry.optJSONArray("schon")) + short(key)))
            owed.add(JSONObject().put("p", p).put("geraet", device).put("von", sender).put("s", short(key)))
        }
        keep(OWED, owed.takeLast(MOST_SENT)); a.save()
    }

    private fun allowed(entry: JSONObject, person: String, key: String, again: Boolean = false): Boolean {
        val cid = entry.getString("chat"); val words = entry.optString("was") in WORDS
        val message = if (words) a.findMessage(cid, entry.optString("mid")) else null
        val had = listOf("zugestellt", "gelesen").any { message?.optJSONObject(it)?.has(person) == true }
        return may(key, a.strings(entry.optJSONArray("an")), keys(cid), if (again) emptyList() else a.strings(entry.optJSONArray("schon")), now() - entry.optLong("seit"), words, had)
    }

    private val given = mutableMapOf<String, MutableList<Long>>()          // device → when it got something again

    private fun settled(p: String, device: String) { keep(OWED, list(OWED).filter { it.optString("p") != p || it.optString("geraet") != device }); a.save() }

    /** What I was asked for goes out, written from how it is now. What is not there any more is not said again. */
    fun give() {
        for (one in synchronized(a.lock) { list(OWED) }) {
            val p = one.getString("p"); val device = one.getString("geraet")
            val times = given.getOrPut(device) { mutableListOf() }.apply { removeAll { it < now() - 3600 } }
            if (times.size >= MOST_AN_HOUR) continue
            val cid = synchronized(a.lock) { list(SENT).firstOrNull { it.optString("p") == p }?.optString("chat") }
            if (cid != null && a.behind.lacking(cid)) continue
            val packet = synchronized(a.lock) {
                fun done(): String? { settled(p, device); return null }
                val entry = list(SENT).firstOrNull { it.optString("p") == p } ?: return@synchronized done()
                if (cid == null || !a.chats.has(cid) || a.turnOf(cid) == null || device !in a.targets(cid) || device !in a.strings(a.chat(cid).getJSONObject("roster").optJSONArray(one.getString("von")))) return@synchronized done()
                if (a.changing(cid)) return@synchronized null                // a change of mine comes first
                if (!allowed(entry, one.getString("von"), one.getString("s"), again = true)) return@synchronized done()          // somebody came in meanwhile
                val content = try { a.renewal.onceMore(JSONObject(entry.toString()).put("to", JSONArray(listOf(device))), emptyList()) } catch (_: Exception) { null } ?: return@synchronized done()
                if (content.has("frist")) {
                    val sent = a.findMessage(cid, entry.optString("mid"))?.let { m -> m.optLong("gesendet").takeIf { it > 0 } ?: m.optLong("at") } ?: return@synchronized done()
                    content.put("frist", rest(content.getLong("frist"), sent, now()) ?: return@synchronized done())
                }
                val blob = try { b64(byteArrayOf(MLS) + a.encrypted(cid, JSONObject(content.toString()).put("nachgereicht", p))) } catch (_: CoreException) { return@synchronized done() }
                a.renewal.take(blob)                // not to be asked for again
                a.fern.countMissed(cid, a.targets(cid) - device)
                a.save(); blob
            } ?: continue
            times.add(now())
            a.fern.post(listOf(device), packet, kind = Kind.Quiet)
            synchronized(a.lock) { settled(p, device) }          // only now: cut off before, it goes out with the next fetch
        }
    }

    // ------------------------------------------------------------------------------------------ whoever could not read it

    /** Is it only too old? Then the grey line knows which packet it stands for. Under the lock, right after the line was written. */
    fun unread(cid: String, blob: ByteArray) {
        val what = try { about(blob.copyOfRange(1, blob.size)) } catch (_: Exception) { return }
        val here = a.turnOf(cid) ?: return
        val chat = a.chat(cid)
        if (what.change || what.epoch >= here.epoch || chat.optBoolean("intern") || chat.optString("removed").isNotEmpty()) return
        val p = print(blob); val all = list(ASKING).filter { it.optLong("seit") > now() - LONGEST }
        if (all.any { it.optString("p") == p }) return
        chat.getJSONArray("messages").let { m -> m.optJSONObject(m.length() - 1) }?.takeIf { it.optString("text") == UNREADABLE }?.let { it.put("pakete", JSONArray(a.strings(it.optJSONArray("pakete")) + p)) }
        keep(ASKING, (all + JSONObject().put("chat", cid).put("p", p).put("seit", now())).takeLast(MOST_SENT))
    }

    /** Asked for once. */
    fun ask() {
        val open = synchronized(a.lock) { list(ASKING).filter { !it.has("gefragt") } }
        for ((cid, some) in open.groupBy { it.getString("chat") }) for (part in some.chunked(MOST_ASKED)) {
            if (synchronized(a.lock) { !a.chats.has(cid) || a.turnOf(cid) == null || a.chat(cid).optString("removed").isNotEmpty() }) continue
            a.groupMessage(cid, JSONObject().put("t", "nochmal").put("pakete", JSONArray(part.map { it.getString("p") })).put("geraet", a.deviceId), null)
            synchronized(a.lock) { val asked = part.map { it.getString("p") }; list(ASKING).filter { it.optString("p") in asked }.forEach { it.put("gefragt", now()) }; a.save() }
        }
    }

    /** What stands in a packet that was sent again: which one it is – only if I asked for it. Under the lock. */
    fun answers(cid: String, payload: ByteArray): String? {
        if (!a.profiles.has(ASKING)) return null
        val p = runCatching { JSONObject(String(payload)).opt("nachgereicht") as? String }.getOrNull()?.takeIf(PRINT::matches) ?: return null
        return p.takeIf { list(ASKING).any { it.optString("p") == p && it.optString("chat") == cid } }
    }

    /** It is read: [from] messages were there before. The new one goes where the grey line was; the line goes once nothing it stands for is missing. Under the lock. */
    fun came(cid: String, p: String, from: Int) {
        keep(ASKING, list(ASKING).filter { it.optString("p") != p })
        val chat = a.chat(cid); val old = chat.getJSONArray("messages"); val all = (0 until old.length()).map { old.getJSONObject(it) }
        val at = all.indexOfFirst { p in a.strings(it.optJSONArray("pakete")) }
        if (at < 0 || at >= from) return
        val (lines, new) = all.drop(from).partition { it.optBoolean("system") }
        val left = a.strings(all[at].optJSONArray("pakete")) - p
        if (left.isNotEmpty()) all[at].put("pakete", JSONArray(left))
        chat.put("messages", JSONArray(all.take(at) + new + (if (left.isEmpty()) emptyList() else listOf(all[at])) + all.subList(at + 1, from) + lines))
    }
}
