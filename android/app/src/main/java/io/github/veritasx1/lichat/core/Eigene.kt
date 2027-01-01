package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import uniffi.lichat_core.CoreException

/** Which devices are mine, and which of my devices' own groups hold nobody else. The one place that says so.
 *  A device is mine when it was confirmed here, is on my checked, signed list, or a device of mine took it into a group of mine (its signed
 *  change says so) and it is signed in under my account. Just being in a group vouches for nobody: anyone can begin one. */
internal const val TOO_MUCH = "Dein neues Gerät bekommt den Verlauf nicht: Der Verlauf ist zu groß für eine Übertragung"
internal const val UNCONFIRMED = "Bei deinem Konto ist ein Gerät angemeldet, das nicht bestätigt ist. LiChat gleicht nichts mehr mit ihm ab. " +
    "Ist es deins, melde es in den Einstellungen unter „Geräte“ ab und kopple es neu. Kennst du es nicht, melde es ab."

internal const val CAME_BACK = "Ein Gerät, das du abgemeldet hattest, galt zeitweise wieder als deins. LiChat hat es entfernt. " +
    "Möglicherweise konnte es in dieser Zeit neue Nachrichten lesen. Aktualisiere LiChat auf allen deinen Geräten."

internal const val LINK_OVER = "Dein Link in diese Gruppe gilt nicht mehr. Erstelle einen neuen, wenn du ihn noch brauchst."

class OwnDevices internal constructor(private val a: Account) {
    private companion object { const val AGAIN_MS = 600_000L; const val PAUSE_MS = 30_000L }

    private fun self() = b64(a.device.identityKey())
    /** The key being linked right now: confirmed here, not on my list yet. */
    @Volatile internal var linking: String? = null
    private val tried = mutableMapOf<String, Long>()          // under Account.lock

    /** Under Account.lock. */
    internal fun trusted(): Set<String> =
        a.confirmedKeys().toSet() + a.lists.known(a.username)?.devices.orEmpty().map { b64(it) } + (if (fresh()) a.strings(a.profiles.optJSONArray("geraete_erst")) else emptyList()) - takenOff().keys

    /** Those one of my devices took off my list, and how often: never mine again, whatever was confirmed here, whatever the server still names and
     *  whoever puts it back (an older LiChat does, for one it linked itself). A device linked or come back has always a new key. Under Account.lock. */
    internal fun takenOff(): Map<String, Int> {
        val entries = a.profiles.optJSONArray("liste") ?: return emptyMap()
        val mark = "${entries.length()} ${entries.optString(entries.length() - 1)}"
        if (mark != offMark) {
            val off = mutableMapOf<String, Int>(); val again = mutableSetOf<String>(); var before = emptySet<String>()
            for (e in a.strings(entries)) { val now = named(unb64(e)); if (self() in now) again += now.filter { it in off }; for (k in before - now) off[k] = (off[k] ?: 0) + 1; before = now }
            off.remove(self()); offOnes = off; cameBack = again - self(); offMark = mark
        }
        return offOnes
    }
    private var offMark = ""; private var offOnes: Map<String, Int> = emptyMap()
    /** Those of [takenOff] that stood on my list again while this one was on it. */
    private var cameBack: Set<String> = emptySet()

    /** Just linked (or come back): my list has not named me yet, so nobody but me is confirmed. Only until it does, the others in the group
     *  count as far as my server's directory has them – a stranger's device is not in it. */
    private fun fresh(): Boolean = (a.profiles.has("gekoppelt") || a.profiles.has("rueckkehr")) && a.confirmedKeys().toSet() == setOf(self()) &&
        a.lists.known(a.username)?.devices.orEmpty().none { b64(it) == self() }

    /** Everybody in it is a device of mine. Only such a group gets anything. Under the lock. */
    internal fun good(cid: String): Boolean = a.lists.older || inside(cid).let { all -> all.isNotEmpty() && all.all { it.first == a.username } && trusted().containsAll(all.map { it.second }) }

    private fun inside(cid: String): Set<Pair<String, String>> = try { a.lists.inside(cid) } catch (e: CoreException) { emptySet() }
    private fun onlyMe(cid: String) = inside(cid).let { all -> all.isNotEmpty() && all.all { it.first == a.username } }

    /** Whether what [key] writes about my own things counts. One of mine, and nobody by another name reads it. Under the lock. */
    internal fun speaks(cid: String, sender: String, key: ByteArray): Boolean =
        sender == a.username && (a.lists.older || key.isNotEmpty() && a.chat(cid).optString("removed").isEmpty() && onlyMe(cid) && b64(key) in trusted() + here(cid))

    /** Who came into this group by the word of a device of mine. What one of them wrote before it was signed out still counts, here and nowhere
     *  else: my list may know already that it is gone when a device that was off for long reads it. */
    private fun here(cid: String) = a.strings(a.chat(cid).optJSONArray("eigen")).toSet()

    /** Taken into a group of devices under my name only, or one of my own groups changed: looked at before anything in it is read. The mark is
     *  kept on the disk – the packets after it would be lost otherwise. Under the lock. */
    internal fun came(cid: String, before: Set<Pair<String, String>>, by: ByteArray) {
        if (a.lists.older || !a.chats.has(cid) || a.chat(cid).optString("removed").isNotEmpty()) return
        val now = inside(cid).map { it.second }.toSet(); val mine = trusted(); val known = mine + here(cid); val key = b64(by)
        if (onlyMe(cid) && key in known && before.all { it.first == a.username && it.second in known }) {
            a.chat(cid).put("eigen", JSONArray(((here(cid) intersect now) + now).sorted()))
            val new = now - before.map { it.second }.toSet() - mine
            // let in by another one of mine: counts once my list or the directory has been asked (settle)
            if (key in mine && before.isNotEmpty()) for (k in new) (a.profiles.optJSONObject("geraete_durch") ?: JSONObject().also { a.profiles.put("geraete_durch", it) }).put(k, key)
        }
        if ((a.chat(cid).optBoolean("intern") || onlyMe(cid)) && !good(cid)) a.chat(cid).put("eigen_offen", if (before.isEmpty()) key else a.chat(cid).optString("eigen_offen"))          // who took me in
            .also { if (before.isEmpty() && fresh()) it.put("eigen_frisch", true) }          // my list may know me before the directory answers
    }

    /** Taken in, and not looked at yet whose group it is: not shown until then. Under the lock. */
    internal fun waiting(chat: JSONObject) = chat.optString("eigen_offen").isNotEmpty()

    /** Under the lock. */
    internal fun open(cid: String) = a.chats.optJSONObject(cid)?.has("eigen_offen") == true
    /** Something to ask before the next packet is read. Not again right after there was no answer: only what belongs to these groups waits then. */
    internal val doubtful: Boolean get() = synchronized(a.lock) { System.currentTimeMillis() - failed > PAUSE_MS && marked().isNotEmpty() }
    private var failed = -PAUSE_MS
    private fun marked() = a.chats.keys().asSequence().filter(::open).toList()

    /** Asks my list, and the directory where that is all there is. One group after the other, each to its end: [read] takes what waited for it.
     *  Without an answer the mark stays, and so does what belongs to the group. Never under the lock. */
    internal fun settle(read: (String) -> Unit) {
        for (cid in synchronized(a.lock) { if (doubtful) marked() else emptyList() }) try { settle(cid, read) } catch (e: LiChatException) { failed = System.currentTimeMillis() }
    }

    private fun settle(cid: String, read: (String) -> Unit) {
        var there = emptySet<String>(); var ever = emptySet<String>()
        val just = synchronized(a.lock) { a.chat(cid).optBoolean("eigen_frisch") }
        if (synchronized(a.lock) { !good(cid) }) {
            there = a.directory(a.username).values.map { b64(it) }.toSet()
            synchronized(a.lock) {
                if (fresh()) a.profiles.put("geraete_erst", JSONArray((a.strings(a.profiles.optJSONArray("geraete_erst")) + inside(cid).map { it.second }.filter { it in there }).distinct()))
            }
            a.lists.ownList()
            if (just && synchronized(a.lock) { a.chat(cid).optString("eigen_offen").let { it.isNotEmpty() && it !in trusted() } }) ever = a.lists.everWithMe()
        }
        synchronized(a.lock) {
            // From before there were lists: on none yet, but the one that let it in is still mine, and my account names it.
            val through = a.profiles.optJSONObject("geraete_durch")
            val more = inside(cid).map { it.second }.filter { it in there && it !in trusted() && through?.optString(it).orEmpty() in trusted() }
            if (more.isNotEmpty()) a.profiles.put("geraete_ok", JSONArray((a.confirmedKeys() + more).distinct().sorted()))
            if (through != null) { inside(cid).forEach { through.remove(it.second) }; if (through.length() == 0) a.profiles.remove("geraete_durch") }
            val by = a.chat(cid).remove("eigen_offen") as? String ?: ""; a.chat(cid).remove("eigen_frisch")
            if (good(cid)) a.chat(cid).put("eigen", JSONArray(inside(cid).map { it.second }.sorted()))
            tell(strange(cid).filter { it in there })
            // Linked by a device that was signed out before this one looked: what it wrote until then counts here, then it is taken out (sortOut).
            if (just && by in ever && onlyMe(cid)) a.chat(cid).put("eigen", JSONArray(inside(cid).map { it.second }.filter { it in ever || it in trusted() }.sorted()))
            // begun by nobody of mine (just linked: nor by one that was on my list with this one), whoever else is in it – or without any other device of mine
            if (!good(cid) && (by.isNotEmpty() && by !in trusted() && by !in ever || inside(cid).none { it.second != self() && (it.second in trusted() || it.second in here(cid)) }) && (a.chat(cid).optBoolean("intern") || onlyMe(cid) && (by.isNotEmpty() && by !in trusted() && by !in ever || bare(cid)))) forget(cid)
            read(cid)
            a.save()
        }
    }

    /** Nothing was ever in it: not a conversation of mine that everybody else has left. */
    private fun bare(cid: String) = a.chat(cid).getJSONArray("messages").length() == 0 && a.chat(cid).optString("title").isEmpty()

    private fun strange(cid: String) = inside(cid).filter { it.first == a.username && it.second !in trusted() }.map { it.second }

    /** One that is signed in under my account and that nobody confirmed – perhaps mine, from long ago, perhaps not. Never without a word, once each. Under the lock. */
    private fun tell(there: List<String>) {
        val said = a.strings(a.profiles.optJSONArray("geraete_unbestaetigt"))
        val new = there.filter { it !in said }.ifEmpty { return }
        a.profiles.put("geraete_unbestaetigt", JSONArray((said + new).takeLast(100)))
        a.profiles.put("geraete_gemeldet", JSONArray(a.strings(a.profiles.optJSONArray("geraete_gemeldet")) + new))
        a.aside.add(News(null, News.Kind.Problem, text = UNCONFIRMED))
    }

    /** What the person has to know about their account: shown until it is closed, or until the reason is gone. */
    fun notices(): List<String> = synchronized(a.lock) {
        listOfNotNull(UNCONFIRMED.takeIf { a.strings(a.profiles.optJSONArray("geraete_gemeldet")).any { it !in trusted() } },
            MINE.takeIf { a.profiles.has("liste_fremd") && !a.profiles.optBoolean("liste_fremd_gesehen") },
            CAME_BACK.takeIf { takenOff(); cameBack.any { it !in a.strings(a.profiles.optJSONArray("geraete_zurueck_gesehen")) } },
            TOO_MUCH.takeIf { a.profiles.has("verlauf_zu_gross") })
    }

    fun closeNotice(text: String) = synchronized(a.lock) {
        when (text) { MINE -> a.profiles.put("liste_fremd_gesehen", true); TOO_MUCH -> a.profiles.remove("verlauf_zu_gross"); CAME_BACK -> a.profiles.put("geraete_zurueck_gesehen", JSONArray(cameBack.sorted())); else -> a.profiles.remove("geraete_gemeldet") }; a.save()
    }

    /** Those of [listed] (my account's directory) that are not mine. None as long as this one is not on my list itself. */
    internal fun unconfirmed(listed: Map<String, ByteArray>): Set<String> = synchronized(a.lock) {
        val there = listed.values.map { b64(it) }
        val open = a.strings(a.profiles.optJSONArray("geraete_gemeldet"))
        if (open.any { it !in there }) { a.profiles.put("geraete_gemeldet", JSONArray(open.filter { it in there })); a.save() }          // signed out since
        if (a.lists.known(a.username)?.devices.orEmpty().none { b64(it) == self() }) emptySet()
        else listed.filterValues { b64(it) !in trusted() }.keys.toSet()
    }

    /** Kept by 1.2 and 1.3 under another name. */
    private fun owedHistory() = synchronized(a.lock) {
        val old = a.profiles.remove("verlauf_fuer") as? JSONObject ?: return@synchronized
        val owed = a.profiles.optJSONObject(HISTORY_OWED) ?: JSONObject().also { a.profiles.put(HISTORY_OWED, it) }
        for (id in old.keys()) if (!owed.has(id)) owed.put(id, 0L)
        a.save()
    }

    /** Not a group of mine: never shown, nothing goes there any more. What gives access and went there when it was taken for one is made
     *  anew (renew) – only that, or anybody could make me change it all the time. */
    private fun forget(cid: String) {
        val told = a.chat(cid)
        if (told.optBoolean("intern")) {
            val again = a.profiles.optJSONObject("eigen_neu") ?: JSONObject().also { a.profiles.put("eigen_neu", it) }
            val links = a.strings(again.optJSONArray("links")) + told.optJSONObject("links_gesagt")?.keys()?.asSequence()?.toList().orEmpty()
            again.put("links", JSONArray(links.distinct()))
            for ((name, mark) in listOf("zustellung" to "zustellung_gesagt", "anfrage" to "anfrage_gesagt")) if (told.has(mark)) again.put(name, true)
        }
        told.put("intern", true).put("removed", "fremd")
    }

    /** A setting changed while my group is being put in order: kept, in its order. Under the lock. */
    internal fun later(content: JSONObject) {
        val all = a.profiles.optJSONArray("eigen_wartet") ?: JSONArray().also { a.profiles.put("eigen_wartet", it) }
        all.put(JSONObject(content.toString())); while (all.length() > 200) all.remove(0)
        a.save()
    }

    /** Something is still to be said first: what comes now would be undone by it on the other device. Under the lock. */
    internal fun waits(): Boolean = unclear() || a.profiles.has("eigen_wartet")
    private val telling = java.util.concurrent.locks.ReentrantLock()          // one at a time, so that nothing overtakes; never under a.lock

    internal fun sayLater() {
        if (!telling.tryLock()) return
        try { sayWaiting() } finally { telling.unlock() }
    }

    private fun sayWaiting() {
        synchronized(a.lock) { if (!unclear() && trusted().none { it != self() } && a.profiles.has("eigen_wartet")) { a.profiles.remove("eigen_wartet"); a.save() } }          // nobody left to tell
        while (true) {
            val next = synchronized(a.lock) { if (a.ownGroupId() == null || unclear()) null else a.profiles.optJSONArray("eigen_wartet")?.optJSONObject(0) } ?: return
            try { a.toOwnGroups(JSONObject(next.toString())) } catch (e: LiChatException) { if (!refused(e)) throw e }          // refused for good: only this one is dropped
            synchronized(a.lock) { a.profiles.optJSONArray("eigen_wartet")?.let { if (it.opt(0) === next) it.remove(0); if (it.length() == 0) a.profiles.remove("eigen_wartet") }; a.save() }
        }
    }

    private fun renew() {
        val again = synchronized(a.lock) { a.profiles.optJSONObject("eigen_neu")?.let { JSONObject(it.toString()) } } ?: return
        for (cid in a.strings(again.optJSONArray("links"))) if (a.links.of(cid) != null) {
            synchronized(a.lock) { if (a.chats.has(cid)) { a.system(a.chat(cid), LINK_OVER); a.aside.add(News(cid, News.Kind.System, text = LINK_OVER)) } }
            a.links.drop(cid)
        }
        synchronized(a.lock) {
            if (again.optBoolean("zustellung")) a.fern.newDeliveryKey()
            if (again.optBoolean("anfrage")) { a.profiles.remove("anfrage_neu"); a.profiles.put("anfrage_warten", 1L) }          // long enough ago: a new one at once
            a.profiles.remove("eigen_neu"); a.save()
        }
    }

    /** One of my groups is just being put in order: no second one meanwhile. Under the lock. */
    internal fun unclear(): Boolean = a.internGroups().any { cid -> !good(cid) && inside(cid).any { it.second != self() && it.second in trusted() } }

    /** After each fetch: a group of mine with somebody in it who is not (any more). They are taken out, until then it gets nothing. */
    internal fun keep() {
        if (a.lists.older) return
        for (step in listOf(::numbers, ::sortOut, ::numbers, ::renew, ::sayLater, ::owedHistory)) try { step() } catch (_: LiChatException) { }          // each stays owed until it got through
    }

    private fun numbers() { for (cid in synchronized(a.lock) { a.ownGroups() }) a.lists.ownNumbers(cid) }

    private fun sortOut() {
        synchronized(a.lock) {
            for (cid in a.internGroups().filter(::good)) inside(cid).map { it.second }.sorted().let { now ->
                if (a.strings(a.chat(cid).optJSONArray("eigen")) != now) { a.chat(cid).put("eigen", JSONArray(now)); a.save() }
            }
        }
        val bad = synchronized(a.lock) { a.internGroups().filter { !good(it) && System.currentTimeMillis() - (tried[it] ?: 0L) > AGAIN_MS } }
        if (bad.isEmpty()) return
        synchronized(a.lock) { bad.forEach { a.chat(it).put("eigen_offen", a.chat(it).optString("eigen_offen")); tried[it] = System.currentTimeMillis() }; a.save() }
        failed = -PAUSE_MS
        a.settleOwn()
        for (cid in bad) {
            if (synchronized(a.lock) { open(cid) }) continue          // no answer
            if (synchronized(a.lock) { a.chat(cid).optString("removed").isNotEmpty() || good(cid) }) continue
            if (synchronized(a.lock) { !onlyMe(cid) }) { synchronized(a.lock) { forget(cid); a.save() }; continue }
            try {
                while (a.change(cid) { strange(cid).firstOrNull()?.let { key ->
                    val rest = a.targets(cid); val roster = a.rosterCopy(cid)
                    val numbers = a.lists.myNumbers(trusted())
                    roster.put(a.username, JSONArray(a.strings(roster.optJSONArray(a.username)).filter { it in numbers }))
                    Account.Plan(a.device.removeDevice(cid.unhex(), unb64(key)), rest, roster)
                } }) { }
            } catch (e: LiChatException) {
                if (e.message == ONLY_ADMINS) synchronized(a.lock) { forget(cid); a.save() } else throw e
            }
        }
    }

    /** My list holds everything that was confirmed here and is still signed in: what is not on it was signed out. Under the lock. */
    internal fun listed() {
        val list = a.lists.known(a.username)?.devices?.map { b64(it) }?.toSet() ?: return
        if (self() !in list) return
        val ok = a.strings(a.profiles.optJSONArray("geraete_ok"))
        val left = ok.filter { it in list || it == linking }
        if (left.size != ok.size) a.profiles.put("geraete_ok", JSONArray(left))
        a.profiles.remove("geraete_erst")
    }
}
