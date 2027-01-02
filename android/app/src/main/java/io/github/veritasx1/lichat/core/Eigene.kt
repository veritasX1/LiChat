package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import uniffi.lichat_core.CoreException

/** Which devices are mine, and which of my devices' own groups hold nobody else. The one place that says so.
 *  A device is mine when it was confirmed here, is on my checked, signed list, or a device of mine took it into a group of mine (its signed
 *  change says so) and it is signed in under my account. Just being in a group vouches for nobody: anyone can begin one.
 *  A device just linked knows one other: the one whose key fits what it drew while linking. That one says which entry of my list holds; until
 *  this is checked nobody else counts, whatever the server shows. And one that came back out of a backup counts itself alone until the person
 *  has looked at the others (Sicherung.kt). */
internal const val TOO_MUCH = "Dein neues Gerät bekommt den Verlauf nicht: Der Verlauf ist zu groß für eine Übertragung"
internal const val UNCONFIRMED = "Bei deinem Account ist ein Gerät angemeldet, das nicht bestätigt ist. LiChat gleicht nichts mehr mit ihm ab. " +
    "Ist es deins, melde es in den Einstellungen unter „Geräte“ ab und verbinde es neu. Kennst du es nicht, melde es ab."

internal const val CAME_BACK = "Ein Gerät, das du abgemeldet hattest, galt zeitweise wieder als deins. LiChat hat es entfernt. " +
    "Möglicherweise konnte es in dieser Zeit neue Nachrichten lesen. Aktualisiere LiChat auf allen deinen Geräten."

internal const val LINK_OPEN = "Öffne LiChat auf dem Gerät, mit dem du den QR-Code gescannt hast. Dann geht es hier weiter."
internal const val LINK_AGAIN = "Durch das Update sind die Geräte noch nicht verbunden. Melde dieses Gerät auf dem anderen unter Einstellungen › Geräte ab und verbinde es dann neu."

/** The list of my devices is gone: the server is asked who is signed in, and then the person which of them are theirs. */
internal const val LIST_GONE = "liste_fehlt"
/** In account.json: there is a list of my devices. */
internal const val KNOWS_MINE = "geraeteliste"
internal const val ASIDE_FULL = "Dieses Gerät ist noch nicht fertig verbunden, deshalb kommen hier keine Nachrichten an. " +
    "Melde es auf deinem anderen Gerät unter Einstellungen › Geräte ab und verbinde es dann neu."
/** The same while it is open which devices are mine. */
const val LOOK_FIRST = "Neue Nachrichten kommen erst wieder an, wenn du deine Geräte durchgesehen hast."
/** … and answered already: before the reason. */
const val NOTHING_NEW = "Hier kommen gerade keine neuen Nachrichten an."
/** Why it stays shut after the answer. */
internal const val NOT_LISTED = "Dieses Gerät steht nicht auf deiner Geräteliste. Deshalb kannst du hier nur lesen. Melde es auf deinem anderen Gerät unter Einstellungen › Geräte ab und verbinde es dann neu. Geräte, die du abgelehnt hast, sind noch angemeldet. Melde sie dort auch ab."
internal const val NOT_PROVEN = "LiChat kann nicht prüfen, ob die Geräteliste auf dem Server von dir ist. Deshalb kannst du hier nur lesen. Melde dieses Gerät auf deinem anderen Gerät unter Einstellungen › Geräte ab und verbinde es dann neu. Geräte, die du abgelehnt hast, sind noch angemeldet. Melde sie dort auch ab."

/** Packets of devices not known to be mine yet: [{chat, von, wort, um}]. */
internal const val ASIDE = "eigen_vorab"
/** The devices I still owe the word which are mine. */
internal const val WORD_OWED = "wort_schuldig"

internal const val LINK_OVER = "Dein Link in diese Gruppe gilt nicht mehr. Erstelle einen neuen, wenn du ihn noch brauchst."

class OwnDevices internal constructor(private val a: Account) {
    private companion object { const val MOST_ASIDE = 200; const val ASIDE_SIZE = 4 * 1024 * 1024; const val WORD_LATE_S = 600L; const val AGAIN_MS = 600_000L; const val PAUSE_MS = 30_000L }

    private fun self() = b64(a.device.identityKey())
    /** The key being linked right now: confirmed here, not on my list yet. */
    @Volatile internal var linking: String? = null
    private var fullSeen = false          // until the next start: as long as it lasts, it is said again
    private val tried = mutableMapOf<String, Long>()          // under Account.lock

    /** Under Account.lock. */
    internal fun trusted(): Set<String> = when {
        returning -> setOf(self())
        linked -> a.confirmedKeys().toSet()
        else -> a.confirmedKeys().toSet() + a.lists.known(a.username)?.devices.orEmpty().map { b64(it) } - takenOff().keys - dropped()
    }
    /** Under the lock. */
    internal fun dropped(): Set<String> = a.strings(a.profiles.optJSONArray(DROPPED)).toSet()

    // ------------------------------------------------------------------------------------------ not clear yet which are mine

    private fun met(): JSONObject? = a.profiles.optJSONObject(MET)
    private val linked get() = a.profiles.has(MET)
    /** Back out of a backup, and the person has not said yet which devices are theirs: nothing goes out. */
    internal val returning: Boolean get() = a.profiles.has(RETURNING)
    /** Until then nobody is taken in or out, and no entry is written. Under the lock. */
    internal fun held() = linked || returning
    /** The device that let this one in. */
    private fun partner() = met()?.optString("a").orEmpty()

    /** Is this the one? Only its key fits what was drawn. Under the lock. */
    private fun meet(key: String) {
        val m = met() ?: return
        if (key.isEmpty() || key == self() || m.has("a") || !Account.linkProves(m.optString("code"), m.optString("person"), unb64(key), m.optString("zufall"))) return
        m.put("a", key)
        a.profiles.put("geraete_ok", JSONArray((a.confirmedKeys() + key).distinct().sorted()))
    }

    /** Which devices are mine, from the one that let me in: once, and only while this is open. Under the lock. */
    internal fun heardWord(key: ByteArray, data: JSONObject) {
        val m = met() ?: return
        if (b64(key) != partner() || m.has("wort")) return
        val devices = a.strings(data.optJSONArray("geraete")).filter { runCatching { unb64(it).size == 32 }.getOrDefault(false) }
        m.put("wort", JSONObject().put("geraete", JSONArray(devices.take(255))).put("nummer", data.optInt("nummer", -1)).put("letzter", data.optString("letzter")))
        failed = -PAUSE_MS
    }

    internal class Word(val from: String, val devices: Set<String>, val number: Int, val last: String)
    internal fun word(): Word? = synchronized(a.lock) { met()?.optJSONObject("wort")?.let { Word(partner(), a.strings(it.optJSONArray("geraete")).toSet(), it.optInt("nummer", -1), it.optString("letzter")) } }

    /** [devices]: those of the entry it named – from here on my list counts. Under the lock. */
    internal fun adopted(devices: Set<String>) {
        a.profiles.remove(MET)
        // What it and they wrote still counts in the group it took me into, also if one of them is signed out by now.
        for (cid in a.chats.keys().asSequence().toList()) if (a.chat(cid).optBoolean("eigen_frisch"))
            a.chat(cid).put("eigen", JSONArray(inside(cid).map { it.second }.filter { it in devices }.sorted()))
        listed()
    }

    /** Somebody under my name writes into what may be my own group: kept until it is clear whether it is a device of mine. Under the lock. */
    internal fun setAside(cid: String, sender: String, key: ByteArray, data: JSONObject, at: Double): Boolean {
        if (!held() || sender != a.username || key.isEmpty() || !onlyMe(cid)) return false
        if (data.optString("t") in setOf("roster", "geraetewort")) return true          // who is in it, LiChat looks up itself by then (numbers)
        a.profiles.put(ASIDE, (a.profiles.optJSONArray(ASIDE) ?: JSONArray()).put(JSONObject().put("chat", cid).put("von", b64(key)).put("wort", data).put("um", at)))
        return true
    }
    /** Nothing is ever pushed out: the next packet is not read before there is room again. A packet is read once, and the server could make
     *  this last as long as it likes. Under the lock. */
    internal fun full(): Boolean {
        val all = a.profiles.optJSONArray(ASIDE) ?: return false
        return all.length() >= MOST_ASIDE || a.jsons(all).sumOf { it.toString().length } >= ASIDE_SIZE
    }

    /** It is clear now which are mine: groups I was in all along are looked at like one I just came into, so what was set aside there is read with the next
     *  fetch. What nobody of mine wrote goes – left lying, it would fill the room for ever. Under the lock. */
    internal fun readAside() {
        val (read, rest) = a.jsons(a.profiles.optJSONArray(ASIDE)).ifEmpty { return }.partition { it.optString("chat").let { cid -> a.chats.has(cid) && (open(cid) || it.optString("von") in trusted() + here(cid)) } }
        for (cid in read.map { it.optString("chat") }.toSet()) if (!a.chat(cid).has("eigen_offen")) a.chat(cid).put("eigen_offen", "")
        if (rest.isNotEmpty()) a.profiles.put(ASIDE, JSONArray(read))
    }

    /** What was set aside of this group, of those that are mine. Under the lock. */
    internal fun takeAside(cid: String): List<JSONObject> {
        val (here, rest) = a.jsons(a.profiles.optJSONArray(ASIDE)).ifEmpty { return emptyList() }.partition { it.optString("chat") == cid }
        if (rest.isEmpty()) a.profiles.remove(ASIDE) else a.profiles.put(ASIDE, JSONArray(rest))
        if (a.chat(cid).optString("removed").isNotEmpty() || !onlyMe(cid)) return emptyList()
        val mine = trusted() + here(cid)
        return here.filter { it.optString("von") in mine }
    }

    // the other side: this device lets one in

    /** Under the lock. */
    internal fun oweWord(key: String) { a.profiles.put(WORD_OWED, JSONArray((a.strings(a.profiles.optJSONArray(WORD_OWED)) + key).distinct())) }

    /** To each device I let in, once: which are mine, and the entry of my list that says so. Until my list names it, it waits. */
    internal fun sayWords() {
        for (key in synchronized(a.lock) { a.strings(a.profiles.optJSONArray(WORD_OWED)) }) {
            if (synchronized(a.lock) { key in trusted() }) {
                val cid = synchronized(a.lock) { a.ownGroups().lastOrNull { c -> inside(c).any { it.second == key } } } ?: continue
                a.groupMessage(cid, wordFor(key) ?: continue, null)
            }
            synchronized(a.lock) { a.strings(a.profiles.optJSONArray(WORD_OWED)).filter { it != key }.let { if (it.isEmpty()) a.profiles.remove(WORD_OWED) else a.profiles.put(WORD_OWED, JSONArray(it)) }; a.save() }
        }
    }

    private fun wordFor(key: String): JSONObject? {
        val list = a.lists.known(a.username)
        val devices = if (list != null) list.devices.map { b64(it) } else synchronized(a.lock) { trusted().toList() }
        if (key !in devices || list == null && a.lists.served(a.username)) return null
        return JSONObject().put("t", "geraetewort").put("geraete", JSONArray(devices.sorted())).put("nummer", list?.number?.toLong() ?: 0L).put("letzter", list?.let { b64(it.last) } ?: "")
    }

    /** „Verbinden“ did not go through (broken off, closed, out of time, no connection): the code is refused, and the device is signed out again if
     *  it was quicker. It was never one of mine, so it got nothing. The one place that says what breaking off means. */
    internal fun takeBack() {
        val open = synchronized(a.lock) { a.profiles.optJSONObject(LINKING) } ?: return
        a.linkGone(open.getString("code"))          // first this, then nobody can come in with it any more
        val key = open.getString("schluessel")
        a.directory(a.username).filterValues { b64(it) == key }.keys.forEach { a.server.call("DELETE", "/v1/devices/$it") }
        synchronized(a.lock) { if (a.profiles.optJSONObject(LINKING)?.optString("schluessel") == key) a.profiles.remove(LINKING); a.save() }
    }

    /** After each fetch: what linking left to do. */
    internal fun keepLinking() {
        if (linking != null) return
        for (step in listOf(::takeBack, ::sayWords)) try { step() } catch (_: LiChatException) { }
    }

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

    /** Everybody in it is a device of mine. Only such a group gets anything. Under the lock. */
    internal fun good(cid: String): Boolean = a.lists.older || inside(cid).let { all -> all.isNotEmpty() && all.all { it.first == a.username } && trusted().containsAll(all.map { it.second }) }

    private fun inside(cid: String): Set<Pair<String, String>> = try { a.lists.inside(cid) } catch (e: CoreException) { emptySet() }
    private fun onlyMe(cid: String) = inside(cid).let { all -> all.isNotEmpty() && all.all { it.first == a.username } }

    /** Whether what [key] writes about my own things counts. One of mine, and nobody by another name reads it. Under the lock. */
    internal fun speaks(cid: String, sender: String, key: ByteArray): Boolean = if (held() && !a.lists.older)
        sender == a.username && key.isNotEmpty() && a.chat(cid).optString("removed").isEmpty() && onlyMe(cid) && b64(key).let { meet(it); it in trusted() }
        else sender == a.username && (a.lists.older || key.isNotEmpty() && a.chat(cid).optString("removed").isEmpty() && onlyMe(cid) && b64(key) in trusted() + here(cid))

    /** Who came into this group by the word of a device of mine. What one of them wrote before it was signed out still counts, here and nowhere
     *  else: my list may know already that it is gone when a device that was off for long reads it. */
    private fun here(cid: String) = a.strings(a.chat(cid).optJSONArray("eigen")).toSet() - dropped()          // the person said no to those: not a word of theirs

    /** Taken into a group of devices under my name only, or one of my own groups changed: looked at before anything in it is read. The mark is
     *  kept on the disk – the packets after it would be lost otherwise. Under the lock. */
    internal fun came(cid: String, before: Set<Pair<String, String>>, by: ByteArray) {
        if (a.lists.older || !a.chats.has(cid) || a.chat(cid).optString("removed").isNotEmpty()) return
        val key = b64(by); if (linked && onlyMe(cid)) meet(key)
        val now = inside(cid).map { it.second }.toSet(); val mine = trusted(); val known = mine + here(cid)
        if (held()) {          // who took me in is kept, everything else is looked at once it is clear who is mine
            if (before.isEmpty() && (a.chat(cid).optBoolean("intern") || onlyMe(cid))) { a.chat(cid).put("eigen_offen", key); if (key == partner()) a.chat(cid).put("eigen_frisch", true) }
            return
        }
        if (onlyMe(cid) && key in known && before.all { it.first == a.username && it.second in known }) {
            a.chat(cid).put("eigen", JSONArray(((here(cid) intersect now) + now).sorted()))
            val new = now - before.map { it.second }.toSet() - mine
            // let in by another one of mine: counts once my list or the directory has been asked (settle)
            if (key in mine && before.isNotEmpty()) for (k in new) (a.profiles.optJSONObject("geraete_durch") ?: JSONObject().also { a.profiles.put("geraete_durch", it) }).put(k, key)
        }
        if ((a.chat(cid).optBoolean("intern") || onlyMe(cid)) && !good(cid)) a.chat(cid).put("eigen_offen", if (before.isEmpty()) key else a.chat(cid).optString("eigen_offen"))          // who took me in
    }

    /** Taken in, and not looked at yet whose group it is: not shown until then. Under the lock. */
    internal fun waiting(chat: JSONObject) = chat.optString("eigen_offen").isNotEmpty()

    /** Under the lock. */
    internal fun open(cid: String) = !held() && a.chats.optJSONObject(cid)?.has("eigen_offen") == true
    /** Something to ask before the next packet is read. Not again right after there was no answer: only what belongs to these groups waits then. */
    internal val doubtful: Boolean get() = synchronized(a.lock) { System.currentTimeMillis() - failed > PAUSE_MS && (marked().isNotEmpty() || met()?.has("wort") == true) }
    private var failed = -PAUSE_MS
    private fun marked() = a.chats.keys().asSequence().filter(::open).toList()

    /** Asks my list, and the directory where that is all there is. One group after the other, each to its end: [read] takes what waited for it.
     *  Without an answer the mark stays, and so does what belongs to the group. Never under the lock. */
    internal fun settle(read: (String) -> Unit) {
        if (doubtful && word() != null) try { if (!a.lists.adopt()) failed = System.currentTimeMillis() } catch (e: LiChatException) { failed = System.currentTimeMillis() }
        for (cid in synchronized(a.lock) { if (doubtful) marked() else emptyList() }) try { settle(cid, read) } catch (e: LiChatException) { failed = System.currentTimeMillis() }
    }

    private fun settle(cid: String, read: (String) -> Unit) {
        var there = emptySet<String>(); var ever = emptySet<String>()
        val just = synchronized(a.lock) { a.chat(cid).optBoolean("eigen_frisch") }
        if (synchronized(a.lock) { !good(cid) }) {
            there = a.directory(a.username).values.map { b64(it) }.toSet()
            a.lists.ownList()
        }
        if (just) ever = synchronized(a.lock) { here(cid) }          // those the entry names that let me in (adopted)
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
        listOfNotNull((if (!returning) ASIDE_FULL else a.backups.shutBecause()?.let { "$NOTHING_NEW $it" } ?: LOOK_FIRST).takeIf { full() && !fullSeen }, LINK_OPEN.takeIf { linked && !full() && !met()!!.optBoolean("gesehen") && a.linkedSince() > WORD_LATE_S },
            LINK_AGAIN.takeIf { !a.profiles.has("neu_koppeln_gesehen") && halfLinked() },
            UNCONFIRMED.takeIf { !halfLinked() && a.strings(a.profiles.optJSONArray("geraete_gemeldet")).any { it !in trusted() } },
            MINE.takeIf { a.profiles.has("liste_fremd") && !a.profiles.optBoolean("liste_fremd_gesehen") },
            CAME_BACK.takeIf { takenOff(); cameBack.any { it !in a.strings(a.profiles.optJSONArray("geraete_zurueck_gesehen")) } },
            TOO_MUCH.takeIf { a.profiles.has("verlauf_zu_gross") })
    }

    fun closeNotice(text: String) = synchronized(a.lock) {
        if (text.startsWith(NOTHING_NEW)) fullSeen = true
        when (text) { ASIDE_FULL, LOOK_FIRST -> fullSeen = true; LINK_OPEN -> met()?.put("gesehen", true); LINK_AGAIN -> a.profiles.put("neu_koppeln_gesehen", true); MINE -> a.profiles.put("liste_fremd_gesehen", true); TOO_MUCH -> a.profiles.remove("verlauf_zu_gross"); CAME_BACK -> a.profiles.put("geraete_zurueck_gesehen", JSONArray(cameBack.sorted())); else -> a.profiles.remove("geraete_gemeldet") }; a.save()
    }

    /** Those of [listed] (my account's directory) that are not mine. None as long as this one is not on my list itself. */
    internal fun unconfirmed(listed: Map<String, ByteArray>): Set<String> = synchronized(a.lock) {
        val there = listed.values.map { b64(it) }
        val open = a.strings(a.profiles.optJSONArray("geraete_gemeldet"))
        if (open.any { it !in there }) { a.profiles.put("geraete_gemeldet", JSONArray(open.filter { it in there })); a.save() }          // signed out since
        if (a.lists.known(a.username)?.devices.orEmpty().none { b64(it) == self() }) emptySet()
        else listed.filterValues { b64(it) !in trusted() }.keys.toSet()
    }

    /** Linked by a LiChat before 1.5, and nobody had put this one on my list when it was updated: what would vouch for the others is not there. */
    private fun halfLinked() = a.profiles.has("gekoppelt") && !held() && a.linkedSince() > WORD_LATE_S && a.confirmedKeys() == listOf(self()) &&
        a.lists.known(a.username)?.devices.orEmpty().none { b64(it) == self() } && a.ownGroups().isEmpty()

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
        if (synchronized(a.lock) { held() }) return a.settleOwn()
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

    /** Those I signed out when I came back are out of this conversation before anything is written here. */
    internal fun clear(cid: String) {
        fun there() = synchronized(a.lock) { dropped().let { off -> off.isNotEmpty() && a.turnOf(cid) != null && inside(cid).any { it.first == a.username && it.second in off } } }
        if (!there()) return
        a.syncOne(cid)
        if (there()) throw LiChatException("Eines deiner abgemeldeten Geräte ist noch in diesem Gespräch. Versuch es gleich noch einmal.")
    }

    /** My list holds everything that was confirmed here and is still signed in: what is not on it was signed out. Under the lock. */
    internal fun listed() {
        val list = a.lists.known(a.username)?.devices?.map { b64(it) }?.toSet() ?: return
        if (self() !in list) return
        val ok = a.strings(a.profiles.optJSONArray("geraete_ok"))
        val left = ok.filter { it in list || it == linking }
        if (left.size != ok.size) a.profiles.put("geraete_ok", JSONArray(left))
    }
}
