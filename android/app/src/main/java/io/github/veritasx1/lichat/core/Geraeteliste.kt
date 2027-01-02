package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import uniffi.lichat_core.CoreException
import uniffi.lichat_core.Device
import uniffi.lichat_core.GeraeteStand
import uniffi.lichat_core.geraetePruefen
import java.net.URLEncoder

/*
 * Every account's list of devices, signed by the devices themselves (core/src/geraete.rs) – what the app does with it. The twin
 * of linux/lichat/geraeteliste.py.
 *
 * The server keeps the lists. Which devices are a person's, only their own devices say:
 *   - my list: made and carried on here (ownList), told to everyone I write with ({"t": "geraete", "liste": […]})
 *   - theirs: checked against what is known of them (profiles["listen"]), then only those devices come into a conversation
 *   - a device in a group that its person has not confirmed is taken out again (lookAfter)
 * A person without a list (older LiChat, older server) is treated as before.
 *
 * Unlike Ubuntu nothing is asked under Account.lock (the screens need it): who came in is noted there (came), and the lists are
 * asked right after, before the next packet is read (settleDoubts).
 */

private const val TOLD = 100          // entries that go along in a conversation – more is asked from the server
private const val AGAIN_MS = 24 * 3600_000L
private const val LATER_MS = 10 * 60_000L

internal fun leftOut(name: String) = "Ein Gerät von $name ist nicht bestätigt und wurde nicht aufgenommen. Frag $name, ob ein neues Gerät dazugekommen ist."
/** [me]: it is about my own account – then to me, not about me. */
internal fun takenOut(by: String, name: String, me: Boolean = false) = if (me) "Über $by kam ein Gerät unter deinem Namen in die Gruppe. Du hast es nicht bestätigt, LiChat hat es entfernt." else "Über $by kam ein Gerät unter dem Namen von $name in die Gruppe. $name hat es nicht bestätigt, LiChat hat es entfernt."
internal fun insideText(name: String, me: Boolean = false) = if (me) "In diesem Gespräch ist ein Gerät unter deinem Namen, das du nicht bestätigt hast. LiChat sendet hier nichts, " +
    "bis du entscheidest oder das Gerät weg ist." else "In diesem Gespräch ist ein Gerät unter dem Namen von $name, das $name nicht bestätigt hat. LiChat sendet hier nichts, " +
    "bis du entscheidest oder das Gerät weg ist."
internal fun othersText(name: String) = "Die Geräte von $name sind andere als bisher. Vielleicht hat $name LiChat neu eingerichtet. Neue Geräte kommen erst dazu, " +
    "wenn du $name neu bestätigst."
internal fun aloneText(name: String) = "Dieses Gespräch gehört zu einem Gerät, das $name nicht bestätigt hat. LiChat sendet hier nichts. Schreib $name in einem neuen Gespräch."
internal fun wrongNumbers(name: String) = "Die Geräteliste von $name passte nicht zur Gruppe. LiChat hat sie berichtigt."
/** [byMe]: the person had it taken out; otherwise it was gone when LiChat looked, whoever did that. */
internal fun goneText(name: String, me: Boolean = false, byMe: Boolean = true) =
    "Ein Gerät unter ${if (me) "deinem Namen" else "dem Namen von $name"} war nicht bestätigt. " + if (byMe) "Du hast es entfernt." else "Es ist nicht mehr in diesem Gespräch."
const val MINE = "Auf dem Server steht eine Geräteliste für deinen Account, die nicht von deinen Geräten stammt. LiChat benutzt sie nicht. Du musst nichts tun. Kommt der Hinweis wieder, frag, wer den Server betreibt."
internal fun heldText(by: String, name: String, me: Boolean = false) = "Über $by kam wieder ein nicht bestätigtes Gerät unter ${if (me) "deinem Namen" else "dem Namen von $name"} in die Gruppe. LiChat sendet hier nichts, " +
    "bis du entscheidest."

/** A server that never comes to an end is not listened to any longer. */
private const val MOST_ENTRIES = 10_000

/** The devices an entry names (its form: geraete.rs; checked by the core before). */
/** How often a device that was put back is taken off my list again. */
private const val OFF_AGAIN = 2

internal fun named(entry: ByteArray): Set<String> {
    val at = 38 + (entry[37].toInt() and 0xff)
    return (0 until (entry[at].toInt() and 0xff)).map { b64(entry.copyOfRange(at + 1 + 32 * it, at + 33 + 32 * it)) }.toSet()
}

class DeviceLists internal constructor(private val a: Account) {
    /** What the person has to decide in a conversation. [others]: [name]'s devices are not the known ones; else a device nobody
     *  confirmed is in it, brought by [by] (null: it was there before me); [alone]: a conversation of just two without any confirmed device of the other person. */
    data class Question(val others: Boolean, val name: String, val by: String?, val text: String, val alone: Boolean = false, val devices: List<Held> = emptyList())

    private enum class Verdict { Fine, Contradiction, Unvouched, Divided }
    /** [first]: keys seen for the first time now, of people without a known list. */
    private class Doubt(val cid: String, val came: Set<Pair<String, String>>, val by: String?, val byKey: String?, val first: Set<String> = emptySet())

    private val doubts = mutableListOf<Doubt>()       // under Account.lock
    private val listing = Any()                       // one at a time carries my list on; nothing else is taken inside but Account.lock
    private val looking = Any()                       // one at a time takes strangers out; never taken under Account.lock or a change
    private var asked = 0L
    private val behind = mutableSetOf<String>()       // under Account.lock: whose list the server has shorter than I know it, or not at all
    /** For the tests: as a LiChat from before the lists behaves. */
    internal var older = false

    // ------------------------------------------------------------------------------------------ what is known

    internal fun known(name: String): GeraeteStand? = synchronized(a.lock) {
        a.profiles.optJSONObject("listen")?.optJSONObject(name)?.let { k ->
            GeraeteStand(unb64(k.getString("konto")), k.getLong("nummer").toUInt(), unb64(k.getString("letzter")), k.getString("name"),
                a.strings(k.getJSONArray("geraete")).map { unb64(it) })
        }
    }

    private fun strangersIn(chat: JSONObject): Map<String, JSONObject> =
        chat.optJSONObject("fremd")?.let { f -> f.keys().asSequence().toList().associateWith { f.getJSONObject(it) } }.orEmpty()

    /** Checks [entries] of [name]'s list and keeps what follows from them. Contradiction: another list than the known one;
     *  Unvouched: a first list none of the devices in [met] has signed; Divided: one of them has, but others of them were never
     *  on it. Any other CoreException: no list at all. */
    private fun learn(name: String, entries: List<ByteArray>, met: Collection<ByteArray>): Verdict = synchronized(a.lock) {
        val known = known(name)
        val state = try { geraetePruefen(name, known, entries, met.toList()) }
            catch (e: CoreException.Contradiction) { return Verdict.Contradiction }
            catch (e: CoreException.Unvouched) { return Verdict.Unvouched }
        if (known == null && name != a.username && !entries.flatMap { named(it) }.toSet().containsAll(met.map { b64(it) })) return Verdict.Divided
        if (known == null || state.number > known.number) {
            val devices = state.devices.map { b64(it) }
            (a.profiles.optJSONObject("listen") ?: JSONObject().also { a.profiles.put("listen", it) }).put(name, JSONObject().put("konto", b64(state.account))
                .put("nummer", state.number.toLong()).put("letzter", b64(state.last)).put("name", state.name).put("geraete", JSONArray(devices)))
            for (cid in a.chats.keys().asSequence().toList()) {        // one that came in before its entry did
                val chat = a.chat(cid)
                strangersIn(chat).filter { (key, f) -> f.getString("name") == name && key in devices }.keys.forEach { chat.getJSONObject("fremd").remove(it) }
            }
            a.profiles.optJSONObject("fraglich")?.remove(name)
            if (known == null && name != a.username) noteInside(name)
            stillMissing(name)
        }
        Verdict.Fine
    }

    private fun doubted(name: String): Set<String> = a.strings(a.profiles.optJSONObject("fraglich")?.optJSONArray(name)).toSet()

    /** Groups I am in, without my devices' own one. */
    private fun mine(): List<String> = a.visibleChats().filter { a.chat(it).optString("removed").isEmpty() && a.turnOf(it) != null }

    /** The devices whose word counts for a first list of [name]'s: those in a conversation of just the two of us, where nobody
     *  else can bring one in; without any, those I know from groups. Never [but], and none that turned up when I knew others of
     *  that person already (profiles["fraglich"]). */
    private fun vouchers(name: String, but: Set<String> = emptySet()): Set<String> = synchronized(a.lock) {
        val doubtful = doubted(name) + but
        val alone = mutableSetOf<String>()
        val all = mutableSetOf<String>()
        for (cid in mine()) {
            val inside = inside(cid)
            val keys = inside.filter { it.first == name }.map { it.second }.toSet() - doubtful
            all += keys
            val chat = a.chat(cid)
            val us = setOf(a.username, name)
            val messages = chat.getJSONArray("messages")
            if (inside.all { it.first in us } && chat.optString("title").isEmpty() &&
                (0 until messages.length()).all { messages.getJSONObject(it).optString("from").let { from -> from.isEmpty() || from in us } }) alone += keys
        }
        alone.ifEmpty { all }
    }

    /** [name]'s list is known now: who is in my conversations under that name and not on it. */
    private fun noteInside(name: String) {
        for (cid in mine()) for ((user, key) in strangers(inside(cid))) if (user == name && key !in strangersIn(a.chat(cid)))
            (a.chat(cid).optJSONObject("fremd") ?: JSONObject().also { a.chat(cid).put("fremd", it) })
                .put(key, JSONObject().put("name", name).put("von", JSONObject.NULL).put("art", "neu"))
    }

    /** Entries from the server and the number of its last one; (empty, null): it keeps no lists. Throws without a connection. */
    private fun ask(name: String, start: Int): Pair<List<ByteArray>, Int?> {
        val entries = mutableListOf<ByteArray>()
        while (true) {
            val answer = try { if (far(name)) a.fern.ask("geraeteliste", name, JSONObject().put("ab", start + entries.size)) else a.server.call("GET", "/v1/users/${URLEncoder.encode(name, "UTF-8")}/geraeteliste?ab=${start + entries.size}") }
                catch (e: LiChatException) { if (refused(e)) return emptyList<ByteArray>() to null else throw e }
            val (more, last) = understood(name) { a.strings(answer.getJSONArray("eintraege")).map { unb64(it) } to answer.getInt("letzter") }
            entries += more
            if (more.isEmpty() || start + entries.size > last) return entries to last
            if (entries.size > MOST_ENTRIES) throw odd(name)
        }
    }

    /** [name]'s list from the server, checked. For a first one the devices I know vouch (vouchers) – not [but], those it is about. */
    private fun refresh(name: String, but: Set<String> = emptySet()): Verdict {
        val known = known(name)
        var (entries, last) = ask(name, known?.number?.toInt() ?: 1)
        synchronized(a.lock) { behind.remove(name); if (known != null && (last == null || last < known.number.toInt())) behind.add(name) }
        if (known != null && last != null && last > 0 && last < known.number.toInt()) entries = ask(name, 1).first     // shorter than what I know: set back – or another one altogether
        if (entries.isEmpty()) return Verdict.Fine.also { judgeAgain(name) }
        var verdict = try { learn(name, entries, if (known != null) emptyList() else vouchers(name, but).map { unb64(it) }) }
            catch (e: CoreException) { if (known != null) Verdict.Contradiction else Verdict.Unvouched }       // no list at all: nothing of it counts
        if (verdict == Verdict.Unvouched && allGone(name, vouchers(name, but))) verdict = Verdict.Divided
        if (verdict == Verdict.Contradiction || verdict == Verdict.Divided) otherDevices(name)
        if (verdict == Verdict.Fine) judgeAgain(name)
        return verdict
    }

    /** Whether what I know of [name]'s devices may be out of date: another list than mine is going round, or the server does not
     *  have mine. A device I do not know may well be theirs then: this app sends nothing itself and leaves the others alone. */
    private fun unsure(name: String): Boolean = synchronized(a.lock) { differs(name) || name in behind }

    /** [name]'s list is good (again): devices that were only held because of that are looked after now. */
    private fun judgeAgain(name: String) = synchronized(a.lock) {
        stillMissing(name)
        if (!unsure(name)) for (cid in a.chats.keys().asSequence().toList()) for (f in strangersIn(a.chat(cid)).values)
            if (f.getString("name") == name && f.remove("streit") != null && f.getString("art") == "angehalten") f.put("art", "neu")
    }

    /** [name]'s list is good, and a device one of theirs let in is still not on it (715c1e55): no longer waited for once the one that brought it is
     *  signed out, or after a day. (It is on the list before it is invited – the day is only for safety.) */
    internal fun stillMissing(name: String): Unit = synchronized(a.lock) {
        val allowed = allowed(name) ?: return
        if (name != a.username && unsure(name)) return
        val now = System.currentTimeMillis() / 1000
        for (cid in a.chats.keys().asSequence().toList()) for ((key, f) in strangersIn(a.chat(cid))) {
            if (f.getString("name") != name || f.getString("art") != "wartet" || f.optBoolean("ich") || key in allowed) continue
            if (!f.has("seit")) {
                if (f.optString("von") != name || f.isNull("von") || f.optBoolean("streit")) continue          // from before, and the person's word
                f.put("seit", now)
            }
            val by = f.optString("durch")
            if (by.isNotEmpty() && by !in allowed || now - f.getLong("seit") > AGAIN_MS / 1000) f.put("art", "neu")
        }
    }

    // ------------------------------------------------------------------------------------------ which number is whose key

    private fun numbersOf(name: String): JSONObject {
        val all = a.profiles.optJSONObject("kennungen") ?: JSONObject().also { a.profiles.put("kennungen", it) }
        return all.optJSONObject(name) ?: JSONObject().also { all.put(name, it) }
    }

    /** The numbers of [name]'s devices in this conversation, by their keys in the group – or null: not all known. [listed]: what the server's
     *  directory says. A list of participants is only somebody's word, and with a wrong number a person gets nothing any more (715c1e55). */
    private fun numbers(cid: String, name: String, listed: Map<String, ByteArray>? = null): List<String>? = synchronized(a.lock) {
        val keys = inside(cid).filter { it.first == name }.map { it.second }.toSet()
        val seen = numbersOf(name)
        listed?.forEach { (number, key) -> seen.put(number, b64(key)) }
        val here = mutableMapOf<String, String>()
        for (number in seen.keys()) seen.getString(number).let { if (it in keys) here[it] = number }
        if (keys.isNotEmpty() && here.size == keys.size) here.values.sorted() else null
    }

    /** [devices] as they came with somebody's list: what I know to be wrong is put right at once. Under the lock. → whose was wrong */
    internal fun checkNumbers(cid: String, devices: JSONObject): List<String> {
        if (older) return emptyList()
        val wrong = mutableListOf<String>()
        for (name in devices.keys().asSequence().toList().sorted()) {
            val right = numbers(cid, name)
            if (right == null) a.chat(cid).put("kennungen_offen", true)          // holds until the directory has been asked
            else if (right.toSet() != a.strings(devices.optJSONArray(name)).toSet()) { devices.put(name, JSONArray(right)); wrong += name }
        }
        return wrong
    }

    /** Whose numbers nobody has checked yet: a question at the server each, and only the first time. */
    internal fun owedNumbers() {
        if (older) return
        synchronized(a.lock) {
            if (!a.profiles.has("kennungen")) {          // once, for what came before there was this
                a.profiles.put("kennungen", JSONObject())
                for (cid in mine()) if (a.chat(cid).getJSONObject("roster").length() > 0) a.chat(cid).put("kennungen_offen", true)
            }
        }
        for (cid in synchronized(a.lock) { mine().filter { a.chat(it).optBoolean("kennungen_offen") } }) {
            var missing = false
            for (name in synchronized(a.lock) { a.chat(cid).getJSONObject("roster").keys().asSequence().toList().sorted() }) {
                if (numbers(cid, name) == null && !directoryOf(cid, name)) { missing = true; continue }
                synchronized(a.lock) {
                    val roster = a.chat(cid).getJSONObject("roster")
                    val right = numbers(cid, name)
                    if (right != null && roster.has(name) && right.toSet() != a.strings(roster.optJSONArray(name)).toSet()) {
                        roster.put(name, JSONArray(right))
                        say(cid, wrongNumbers(a.display(name)))
                    }
                }
            }
            synchronized(a.lock) { if (!missing) a.chat(cid).remove("kennungen_offen"); a.save() }
        }
    }

    /** Where packets for my devices' own group go, by the keys in it: a word about its numbers may have been missed, and one of mine would
     *  get nothing any more without anybody noticing. Asks the directory only about a key it has no number for. */
    internal fun ownNumbers(cid: String) {
        val now = System.currentTimeMillis()
        if (numbers(cid, a.username) == null && now - ownAsked > 600_000L) { ownAsked = now; directoryOf(cid, a.username) }
        synchronized(a.lock) {
            val keys = inside(cid).filter { it.first == a.username }.map { it.second }.toSet(); val seen = numbersOf(a.username)
            val roster = a.chat(cid).getJSONObject("roster"); val told = a.strings(roster.optJSONArray(a.username)).toSet()
            // all known: exactly those. Else what was said stays, as far as nothing speaks against it.
            val right = numbers(cid, a.username)?.toSet() ?: (told.filter { !seen.has(it) || seen.getString(it) in keys } + seen.keys().asSequence().filter { seen.getString(it) in keys }).toSet()
            if (right.isNotEmpty() && right != told) { roster.put(a.username, JSONArray(right.sorted())); a.save() }
        }
    }
    private var ownAsked = 0L

    /** Asks for [name]'s numbers; one that is out of reach is not asked again for a while, nobody else waits for it. */
    private fun directoryOf(cid: String, name: String): Boolean {
        val place = name.substringAfter('@', "").ifEmpty { name }; val now = System.currentTimeMillis()
        if (now - (unanswered[place] ?: 0L) < LATER_MS) return false
        return (tried { numbers(cid, name, a.directory(name)); true } == true).also { if (it) unanswered.remove(place) else unanswered[place] = now }
    }
    internal val unanswered = mutableMapOf<String, Long>()

    /** The devices I know of [name] are signed out, every one: set up anew, or not that person – nobody left to vouch, so I am asked. */
    private fun allGone(name: String, keys: Set<String>) = keys.isNotEmpty() && a.directory(name).values.none { b64(it) in keys }

    /** Whether the server has a list of [name]'s. */
    internal fun has(name: String): Boolean = !older && ask(name, 1).first.isNotEmpty()

    /** [name]'s list as it is now, as far as there is a connection. */
    internal fun lookIfThere(name: String) { try { look(name) } catch (_: LiChatException) { } }

    /** The server knows none of the devices of somebody here any more ([unknown]): are there others by now? Throws when nobody
     *  at all got the message – it stays, not sent. Never under the lock. */
    internal fun unreached(cid: String, unknown: Set<String>) {
        if (older || unknown.isEmpty()) return
        val others = synchronized(a.lock) {
            val roster = a.chat(cid).getJSONObject("roster")
            roster.keys().asSequence().filter { it != a.username }.associateWith { a.strings(roster.optJSONArray(it)) }.filterValues { it.isNotEmpty() }
        }
        val gone = others.filterValues { unknown.containsAll(it) }.keys
        gone.forEach { lookIfThere(it) }
        if (gone.isNotEmpty() && gone.size == others.size) gone.firstOrNull { differs(it) }?.let { throw LiChatException(othersText(a.display(it))) }
    }

    /** Before a contact is taken over: their list as it is now. */
    internal fun look(name: String) { if (!older) refresh(name) }

    /** Said once, in every conversation with that person: the list is not the one I know. */
    private fun otherDevices(name: String) = synchronized(a.lock) {
        val said = a.profiles.optJSONObject("listen_streit") ?: JSONObject().also { a.profiles.put("listen_streit", it) }
        if (said.has(name)) return
        said.put(name, System.currentTimeMillis() / 1000)
        for (cid in a.visibleChats()) if (a.chat(cid).let { it.optString("removed").isEmpty() && it.getJSONObject("roster").has(name) }) say(cid, othersText(a.display(name)), ask = true)
        a.save()
    }

    /** Whether [name]'s devices are others than the known ones – the app offers „Neu bestätigen“ then. */
    fun differs(name: String): Boolean = synchronized(a.lock) { a.profiles.optJSONObject("listen_streit")?.has(name) == true }

    /** The person says: these are [name]'s devices now (after a call, or by their code: [account], the beginning in hex). */
    fun confirmAgain(name: String, account: String? = null) {
        val shown = a.display(name)
        val entries = ask(name, 1).first
        if (entries.isEmpty()) throw LiChatException("$shown hat gerade keine Geräteliste auf dem Server")
        val state = try { geraetePruefen(name, null, entries, emptyList()) }
            catch (e: CoreException) { throw LiChatException("Die Geräteliste von $shown stimmt nicht – nichts geändert") }
        if (account != null && !state.account.hex().startsWith(account)) throw LiChatException("Dieser Kontakt passt nicht zu den Geräten von $shown. Geändert wurde nichts. Lass dir „Mein Kontakt“ noch einmal zeigen.")
        synchronized(a.lock) {
            a.profiles.optJSONObject("listen")?.remove(name)
            learn(name, entries, emptyList())
            a.profiles.optJSONObject("listen_streit")?.remove(name)
            behind.remove(name)
            if (account == null) a.notCompared(name)
            judgeAgain(name)
            a.save()
        }
    }

    /** The keys (base64) that may come in under [name], or null: no list, as before. */
    internal fun allowed(name: String): Set<String>? {
        val devices = known(name)?.devices?.map { b64(it) }?.toSet() ?: return null
        return if (name != a.username) devices else if (b64(a.device.identityKey()) in devices) a.myKeys() else null
    }

    /** The same, asked from the server first: who may be invited. */
    internal fun allowedNow(name: String): Set<String>? {
        if (older) return null
        val verdict = refresh(name)
        if (verdict == Verdict.Divided) throw LiChatException(othersText(a.display(name)))
        if (verdict == Verdict.Unvouched && known(name) == null) return vouchers(name)        // a list, but not by a device I know: those I know, until one of them speaks
        return allowed(name)
    }

    // ------------------------------------------------------------------------------------------ my own list

    /** Just linked: the entry my other device named has to stand in my signed list, with exactly that content, and name this one. What is before it is
     *  never enough – my server could show a true but old list, with a device on it that was signed out long ago. Only where there are no lists
     *  the word itself says who is mine. False: not yet. */
    internal fun adopt(): Boolean = synchronized(listing) {
        val word = a.own.word() ?: return false
        val me = a.username; val self = b64(a.device.identityKey())
        val (entries, last) = ask(me, 1)
        val first = if (word.number > 0) entries.take(word.number) else entries
        val named = if (first.isEmpty()) word.devices.takeIf { word.number == 0 && (last ?: 0) == 0 } ?: return false else {
            val state = try { geraetePruefen(me, null, first, if (word.number > 0) emptyList() else listOf(unb64(word.from))) } catch (e: CoreException) { return false }
            if (word.number > 0 && (state.number.toInt() != word.number || b64(state.last) != word.last)) return false
            state.devices.map { b64(it) }.toSet()
        }
        if (self !in named) return false
        synchronized(a.lock) {
            if (first.isNotEmpty()) {
                if (learn(me, first, emptyList()) != Verdict.Fine) return false
                a.profiles.put("liste", JSONArray(first.map { b64(it) }))
            } else a.profiles.put("geraete_ok", JSONArray((a.confirmedKeys() + word.devices).distinct().sorted()))
            a.own.adopted(named)
            a.save()
        }
        true
    }

    /** Does the server keep lists at all? */
    internal fun served(name: String) = ask(name, 1).second != null

    /** My list says which devices are mine: begun by the first device with this version, carried on by whichever lets one in or
     *  signs one out. Only the server's order decides between two at the same moment – without it there is no list. [without]: a
     *  device about to be signed out, [gone]: the keys of those that are. True when the list is as it should be. */
    fun ownList(without: String? = null, gone: Set<String> = emptySet()): Boolean = synchronized(listing) {
        if (older) return false
        if (synchronized(a.lock) { a.own.held() } && (a.own.returning || !adopt())) return false          // not clear yet which are mine: nothing is written
        val me = a.username
        fun mine() = synchronized(a.lock) { a.strings(a.profiles.optJSONArray("liste")) }
        repeat(5) {
            val mine = mine()
            val (entries, last) = ask(me, maxOf(mine.size, 1))
            if (last == null) return false
            if (mine.isNotEmpty() && last < mine.size) {
                // set back to an older copy: it gets the missing ones again – if they still fit
                try { a.server.call("POST", "/v1/geraeteliste", JSONObject().put("eintraege", JSONArray(mine.subList(last, minOf(last + 200, mine.size))))) }
                catch (e: LiChatException) { if (refused(e)) return notMine() else throw e }
                return@repeat
            }
            if (entries.isNotEmpty()) {
                // The server had none when the person was asked, or said so: the first one it shows is not taken on with somebody they never saw.
                val unseen = known(me) == null && a.profiles.has(LIST_UNSEEN)
                val met = if (known(me) != null) emptyList() else (a.myKeys() + if (unseen) inMyChats() else emptySet()).map { unb64(it) }
                if (unseen) {
                    val first = try { geraetePruefen(me, null, entries, met) } catch (e: CoreException) { return notMine() }
                    if (a.backups.askAnew(first.devices.map { b64(it) })) return false
                }
                val verdict = try { learn(me, entries, met) }
                    catch (e: CoreException) { Verdict.Contradiction }
                if (verdict == Verdict.Contradiction) return notMine()
                if (verdict != Verdict.Fine) return false         // just linked: my other devices' own group has not come yet
                val fresh = entries.map { b64(it) }.drop(if (mine.isNotEmpty()) 1 else 0)
                if (fresh.isNotEmpty()) synchronized(a.lock) { a.profiles.put("liste", JSONArray(mine + fresh)); a.save() }
            }
            val known = known(me)
            if (known != null) synchronized(a.lock) { a.profiles.remove(LIST_UNSEEN) }
            val listed = a.directory(me)
            val own = b64(a.device.identityKey())
            val before = known?.devices?.map { b64(it) }?.toSet().orEmpty()
            if (known != null && own !in before) return false             // another of my devices has to let this one in
            noteMissing(known, listed)
            val there = listed.filterKeys { it != without }.values.map { b64(it) }.toSet()
            // The server leaving one out takes nobody off: that says one of my devices.
            val wanted = (before - gone - setOfNotNull(without?.let { listed[it] }?.let { b64(it) })) + (there intersect a.myKeys()) + own -
                // put back by an older LiChat: off again, but not for ever while the server names it – it would do the same. It is not mine all the same.
                synchronized(a.lock) { a.own.takenOff().filter { (k, often) -> often < OFF_AGAIN || k !in there }.keys + a.own.dropped() }
            if (known != null && wanted == before) {
                synchronized(a.lock) { a.profiles.remove("liste_fremd"); a.profiles.remove("liste_fremd_gesehen"); a.own.listed() }
                return true
            }
            val entry = a.device.signDevices(known, wanted.map { unb64(it) }.sortedBy { it.hex() })
            try { a.server.call("POST", "/v1/geraeteliste", JSONObject().put("eintraege", JSONArray().put(b64(entry)))) }
            catch (e: LiChatException) { if (refused(e)) return@repeat else throw e }     // another of my devices was quicker: on top of theirs
            synchronized(a.lock) {
                learn(me, listOf(entry), emptyList())
                a.profiles.put("liste", JSONArray(mine() + b64(entry)))
                val gone = before - wanted
                a.profiles.optJSONArray("geraete_ok")?.let { ok -> a.profiles.put("geraete_ok", JSONArray(a.strings(ok).filter { it !in gone })) }
                a.own.listed()
                a.save()
            }
            return true
        }
        false
    }

    /** A device on my list that the server does not name any more: signed out on itself with an older LiChat – or the server keeps it from me. Only I
     *  know (715c1e55), so it stays until I said so. Asked once; „behalten“ holds until it is listed again. */
    private fun noteMissing(known: GeraeteStand?, listed: Map<String, ByteArray>) = synchronized(a.lock) {
        val there = listed.values.map { b64(it) }.toSet()
        if (b64(a.device.identityKey()) !in there) return@synchronized          // not a word about me at all
        val seen = numbersOf(a.username)
        listed.forEach { (number, key) -> seen.put(number, b64(key)) }          // whose number it was, for when it is gone
        val before = a.profiles.optJSONObject("geraete_fehlen") ?: JSONObject()
        val now = JSONObject()
        for (key in known?.devices.orEmpty().map { b64(it) } - a.own.takenOff().keys) if (key !in there) now.put(key, before.optJSONObject(key) ?: JSONObject().put("seit", System.currentTimeMillis() / 1000))
        if (now.keys().asSequence().toSet() != before.keys().asSequence().toSet()) { a.profiles.put("geraete_fehlen", now); a.save() }
    }

    /** The devices of mine to ask about (their keys). They have no names here, so it is one question for all of them. */
    fun missing(): List<String> = synchronized(a.lock) {
        a.profiles.optJSONObject("geraete_fehlen")?.let { all -> all.keys().asSequence().filter { !all.getJSONObject(it).optBoolean("behalten") }.sorted().toList() }.orEmpty()
    }

    fun keepMissing(keys: List<String>) = synchronized(a.lock) {
        a.profiles.optJSONObject("geraete_fehlen")?.let { all -> keys.forEach { all.optJSONObject(it)?.put("behalten", true) } }
        a.save()
    }

    /** I signed them out: off my list, then out of every conversation. */
    fun removeMissing(keys: List<String>) {
        if (!ownList(gone = keys.toSet())) throw LiChatException("Die Geräteliste ließ sich gerade nicht ändern")
        a.syncOwnDevices()
    }

    /** The numbers of devices on my list that the server does not name just now – they stay where they are. */
    internal fun myNumbers(keys: Set<String>): Set<String> = synchronized(a.lock) { numbersOf(a.username).let { n -> n.keys().asSequence().filter { n.getString(it) in keys }.toSet() } }

    /** The person has said which devices are mine (Sicherung.kt): my signed list says so afterwards, whoever wrote on it meanwhile. Every attempt goes the
     *  same way, whether this device is on it already or not: first whoever was refused goes – from then on they can let in nobody any more –, then
     *  somebody the person was not shown is asked about ([Backups.askAnew]; they stay until the answer, a key taken off never counts again), and
     *  only without one this device comes on and the [old] one goes off. [old]: back out of a backup, and not written yet. False: asked once more.
     *  [look]: nothing is written, only whether it can be done. [StaysShut]: it cannot, and why. */
    internal fun asSaid(old: Device?, look: Boolean = false): Boolean = synchronized(listing) {
        val me = a.username
        val self = b64(a.device.identityKey())
        val before = old?.identityKey()
        repeat(8) {
            val (entries, last) = ask(me, 1)
            if (last == null) {                          // a server without lists – it cannot take away the one I know
                if (known(me) == null) return true
                throw LiChatException("LiChat kann deine Geräteliste gerade nicht laden.")
            }
            if (old == null && last < (known(me)?.number?.toInt() ?: 1)) return true          // none, or set back: [ownList] begins it or puts it right
            val met = (listOfNotNull(before?.let { b64(it) }) + a.confirmedKeys() + inMyChats()).distinct().map { unb64(it) }
            val state = if (entries.isEmpty()) null else try { geraetePruefen(me, known(me), entries, met) } catch (e: CoreException) { throw StaysShut(NOT_PROVEN, e.toString()) }
            if (look && state == null) return true
            if (state == null) { carriedOn((old ?: throw odd(me)).signDevices(null, listOf(before!!))); return@repeat }
            val on = state.devices.map { b64(it) }.toSet()
            val signer = if (self in on) a.device else old?.takeIf { b64(before!!) in on } ?: throw StaysShut(NOT_LISTED)          // another of my devices has to let this one in
            if (look) return true
            val refused = a.backups.refused(on - setOfNotNull(self, before?.let { b64(it) }))
            if (refused.isNotEmpty()) { carriedOn(signer.signDevices(state, (on - refused).map { unb64(it) }.sortedBy { it.hex() })); return@repeat }
            if (a.backups.askAnew(on - setOfNotNull(before?.let { b64(it) }))) return false
            val wanted = on - setOfNotNull(before?.let { b64(it) }) + self
            if (wanted == on) {
                synchronized(a.lock) {
                    learn(me, entries, met)
                    a.profiles.put("liste", JSONArray(entries.map { b64(it) }))
                    a.save()
                }
                return true
            }
            carriedOn(signer.signDevices(state, wanted.map { unb64(it) }.sortedBy { it.hex() }))
        }
        throw LiChatException("Die Geräteliste ließ sich gerade nicht ändern")
    }
    /** Under my name in the conversations that are left: my list is gone, so these say that the one at the server is mine – and nothing else. None of them
     *  counts as my device for it. Not those noted as strange. */
    private fun inMyChats(): Set<String> = synchronized(a.lock) {
        a.chats.keys().asSequence().toList().flatMap { cid -> inside(cid).filter { it.first == a.username }.map { it.second } - strangersIn(a.chat(cid)).keys }.toSet()
    }
    /** From the server once more afterwards: it counts as it stands there. */
    private fun carriedOn(entry: ByteArray) {
        try { a.server.call("POST", "/v1/geraeteliste", JSONObject().put("eintraege", JSONArray().put(b64(entry)))) }
        catch (e: LiChatException) { if (!refused(e)) throw e }
    }

    /** Whom the last entry names, checked or not: only to ask about. */
    internal fun namedNow(): List<String> = ask(a.username, 1).first.lastOrNull()?.let { runCatching { named(it) }.getOrNull() }.orEmpty().toList()

    /** Whether [name]'s list, asked now, has [new] on it and [old] not any more. */
    internal fun changedOver(name: String, old: ByteArray, new: ByteArray): Boolean {
        if (older || refresh(name) != Verdict.Fine) return false              // another list than the known one: the person decides
        val allowed = allowed(name) ?: return false
        return b64(new) in allowed && b64(old) !in allowed
    }

    private fun notMine(): Boolean = synchronized(a.lock) {
        if (!a.profiles.has("liste_fremd")) {
            a.profiles.put("liste_fremd", System.currentTimeMillis() / 1000)
            a.aside.add(News(null, News.Kind.Problem, text = MINE))
            a.save()
        }
        false
    }

    /** After each fetch: my list once a day, then who has not heard it yet, then what is odd in my groups. */
    internal fun keep() {
        if (older) return
        // Just linked, nobody vouches for my list before my devices' own group is here: looked at again as soon as I know more of them.
        // Waiting for the next day, this device took itself for the only one (31.12.).
        val vouchers = synchronized(a.lock) { if (known(a.username) == null) a.myKeys() else null }
        if (System.currentTimeMillis() - asked > AGAIN_MS) {
            asked = System.currentTimeMillis()
            if (tried { myList() } == null) later.add(a.username) else vouched = vouchers
            val people = synchronized(a.lock) { mine().flatMap { a.chat(it).getJSONObject("roster").keys().asSequence().toList() }.toSortedSet() - a.username }
            later += people.filter { !reached(it) }; laterAt = asked
        } else if (vouchers != null && vouchers != vouched) {
            if (tried { myList() } == null) later.add(a.username)
            vouched = vouchers
        } else if (later.isNotEmpty() && System.currentTimeMillis() - laterAt > LATER_MS) {
            silent.clear(); laterAt = System.currentTimeMillis()
            later.removeAll(later.filter { if (it == a.username) tried { myList() } != null else reached(it) }.toSet())
        }
        for (name in synchronized(a.lock) { a.strings(a.profiles.optJSONArray("listen_fragen")) }) {
            if (!reached(name)) continue
            synchronized(a.lock) { a.profiles.put("listen_fragen", JSONArray(a.strings(a.profiles.optJSONArray("listen_fragen")) - name)); a.save() }
        }
        for (cid in synchronized(a.lock) { a.visibleChats() }) if (unasked(cid)) tried { askAgain(cid) }
        for (cid in synchronized(a.lock) { a.visibleChats().filter { c -> strangersIn(a.chat(c)).values.any { it.getString("art") == "neu" } } }) tried { lookAfter(cid) }
        tried { tell() }
        sayDevicesOut()
    }

    private var vouched: Set<String>? = null
    private fun myList() { if (ownList()) stillMissing(a.username) }

    /** Whose list gave no answer – asked again after a while. One server that is gone holds up nobody else. */
    private val later = sortedSetOf<String>()
    private var laterAt = 0L
    /** Servers that did not answer: nobody else there is asked before [LATER_MS]. */
    private val silent = mutableMapOf<String, Long>()
    private fun <T> tried(step: () -> T): T? = try { step() } catch (_: Exception) { null }
    private fun reached(name: String): Boolean {
        val host = name.substringAfter('@', ""); val now = System.currentTimeMillis()
        if (host.isNotEmpty() && now - (silent[host] ?: 0L) < LATER_MS) return false
        return (tried { refresh(name) } != null).also { if (it) silent.remove(host) else if (host.isNotEmpty()) silent[host] = now }
    }

    /** 52532800: somebody took out a device of another member who stays – nobody would see why nothing arrives there any more. Under
     *  Account.lock; said after the fetch, when their list is known as it is now (sayDevicesOut). */
    internal fun deviceOut(cid: String, before: Set<Pair<String, String>>, by: String) {
        if (older || a.chat(cid).optBoolean("intern")) return
        val now = inside(cid)
        val stay = now.map { it.first }.toSet() - (now - before).map { it.first }.toSet() - by
        val gone = (before - now).filter { (user, key) -> user in stay && key !in strangersIn(a.chat(cid)) }
        if (now.isEmpty() || gone.isEmpty()) return
        val all = (a.profiles.optJSONArray("geraete_weg") ?: JSONArray()).let { w -> (0 until w.length()).map { w.getJSONArray(it) } } +
            gone.sortedBy { it.first + it.second }.map { (user, key) -> JSONArray(listOf(cid, user, key, by)) }
        a.profiles.put("geraete_weg", JSONArray(all.takeLast(100)))
    }

    /** Only of a device that is on their list: what they signed out themselves, or never confirmed, is taken out by whoever sees it first. */
    private fun sayDevicesOut() {
        val entries = synchronized(a.lock) { a.profiles.optJSONArray("geraete_weg")?.let { w -> (0 until w.length()).map { w.getJSONArray(it) } }.orEmpty() }
        for (entry in entries) {
            val (cid, user, key, by) = a.strings(entry)
            try { if (user == a.username) ownList() else refresh(user) }
            catch (e: LiChatException) { continue }        // no answer about this one: asked again with the next fetch, the others are said
            synchronized(a.lock) {
                if (known(user)?.devices.orEmpty().any { b64(it) == key } && cid in a.visibleChats() && a.chat(cid).optString("removed").isEmpty())
                    say(cid, "${a.display(by)} hat ein Gerät von ${if (user == a.username) "dir" else a.display(user)} aus dem Gespräch entfernt.")
                val left = a.profiles.optJSONArray("geraete_weg") ?: JSONArray()
                a.profiles.put("geraete_weg", JSONArray((0 until left.length()).map { left.getJSONArray(it) }.filter { a.strings(it) != a.strings(entry) }))
                a.save()
            }
        }
    }

    /** My list, end-to-end, to everybody I write with: again when it grew or somebody (or a device) came in. */
    private fun tell() {
        val mine = synchronized(a.lock) { a.strings(a.profiles.optJSONArray("liste")) }
        if (mine.isEmpty()) return
        for (cid in synchronized(a.lock) { a.visibleChats() }) tried {
            val mark = synchronized(a.lock) {
                val chat = a.chat(cid)
                if (chat.optString("removed").isNotEmpty() || a.turnOf(cid) == null || chat.getJSONObject("roster").length() < 2 || held(cid) != null) null else {
                    val who = a.device.identities(cid.unhex()).filter { it.user != a.username }.map { it.key.hex() }.sorted()
                    "${mine.size}:${a.sha256(who.joinToString("").toByteArray()).take(16)}".takeIf { it != chat.optString("liste_gesagt") }
                }
            } ?: return@tried
            a.groupMessage(cid, JSONObject().put("t", "geraete").put("liste", JSONArray(mine.takeLast(TOLD))), null)
            synchronized(a.lock) { a.chat(cid).put("liste_gesagt", mark); a.save() }
        }
    }

    private fun ask(name: String) = synchronized(a.lock) {
        a.profiles.put("listen_fragen", JSONArray((a.strings(a.profiles.optJSONArray("listen_fragen")) + name).distinct()))
    }

    /** Somebody's list out of a conversation: their device's own word, and more than the server's. */
    internal fun heard(cid: String, sender: String, key: ByteArray, data: JSONObject) {
        if (older || sender == a.username) return
        try {
            val entries = a.strings(data.optJSONArray("liste")).takeLast(TOLD).map { unb64(it) }
            if (entries.isEmpty()) return
            val first = known(sender) == null
            if (first && vouchers(sender) != setOf(b64(key))) {
                // The first I hear, and there are other devices of theirs that could say so: the server's copy is compared with them
                ask(sender)
                return
            }
            if (first && geraetePruefen(sender, null, entries, emptyList()).devices.none { it.contentEquals(key) }) return
            if (learn(sender, entries, if (first) listOf(key) else emptyList()) != Verdict.Contradiction) return
            val unconfirmed = synchronized(a.lock) {
                b64(key) in strangersIn(a.chat(cid)) || a.chat(cid).optJSONArray("entfernt").let { l -> l != null && (0 until l.length()).any { l.getJSONArray(it).getString(0) == b64(key) } }
            }
            if (unconfirmed) ask(sender) else otherDevices(sender)
            // An unconfirmed list counts for its own conversation only; the server is asked for the one that counts.
        } catch (e: CoreException) {              // a part of a long list, or none: the server is asked when it matters
        } catch (e: IllegalArgumentException) { }
    }

    // ------------------------------------------------------------------------------------------ devices nobody confirmed

    /** (user, key) of everybody in this group; empty: I am not in it. */
    internal fun inside(cid: String): Set<Pair<String, String>> =
        if (a.turnOf(cid) == null) emptySet() else a.device.identities(cid.unhex()).map { it.user to b64(it.key) }.toSet()

    private fun strangers(inside: Set<Pair<String, String>>): Set<Pair<String, String>> {
        val allowed = inside.map { it.first }.toSet().associateWith { allowed(it) }
        return inside.filter { (user, key) -> allowed[user]?.contains(key) == false }.toSet()
    }

    /** Under the lock, after a change ([by], from the device [byKey]; [before]: who was in the group) or on joining (nobody
     *  named): who came in. Those not confirmed as far as I know are noted at once; settleDoubts asks and corrects it. */
    internal fun came(cid: String, before: Set<Pair<String, String>>, by: String? = null, byKey: ByteArray? = null) {
        if (older || a.chat(cid).optBoolean("intern")) return
        val inside = inside(cid)
        val came = inside - before
        val doubt = Doubt(cid, came, by, byKey?.let { b64(it) }, firstSeen(cid, came, before, by, byKey?.let { b64(it) }))
        note(doubt)
        if (doubt.came.any { (user, _) -> user != a.username && known(user) == null } || (strangers(inside) intersect doubt.came).isNotEmpty()) doubts.add(doubt)
    }

    /** A device that turns up under the name of somebody I know other devices of, not let in by one of those: it vouches for
     *  nothing until their list names it. → the devices seen for the first time now, of people without a known list */
    private fun firstSeen(cid: String, came: Set<Pair<String, String>>, before: Set<Pair<String, String>>, by: String?, byKey: String?): Set<String> {
        val first = mutableSetOf<String>()
        for (user in came.map { it.first }.toSet()) if (user != a.username && known(user) == null) {
            val new = came.filter { it.first == user }.map { it.second }.toSet()
            val earlier = (before + mine().filter { it != cid }.flatMap { inside(it) }).filter { it.first == user }.map { it.second }.toSet()
            var doubted = doubted(user)
            first += new - earlier
            if (by == user && byKey in earlier - doubted) doubted = doubted - new
            else if ((earlier - doubted).isNotEmpty()) doubted = doubted + (new - earlier)
            val all = a.profiles.optJSONObject("fraglich") ?: JSONObject().also { a.profiles.put("fraglich", it) }
            if (doubted.isEmpty()) all.remove(user) else all.put(user, JSONArray(doubted.sorted()))
        }
        return first
    }

    private fun note(doubt: Doubt) {
        val chat = a.chat(doubt.cid)
        val inside = inside(doubt.cid)
        val strange = strangers(inside)
        val keys = inside.map { it.second }.toSet()
        val noted = strangersIn(chat).toMutableMap()
        for ((user, key) in strange intersect doubt.came) if (key !in noted || noted.getValue(key).getString("art") == "neu") {
            val own = doubt.by == user && doubt.byKey in allowed(user).orEmpty()          // let in by a confirmed device of that person
            noted[key] = JSONObject().put("name", user).put("von", doubt.by ?: JSONObject.NULL).put("art", if (own) "wartet" else "neu")
                .apply { if (own) put("seit", System.currentTimeMillis() / 1000).put("durch", doubt.byKey) }
            if (user == a.username && key in a.own.dropped()) noted.getValue(key).put("art", "neu").put("raus", true)          // I said so when I came back: out, without another question
            // Unsure of the list: read, with the notice, when that person's own device let it in or none of theirs was here.
            if (user != a.username && unsure(user) && (doubt.by == user && doubt.byKey != null && !isStranger(doubt.cid, user, unb64(doubt.byKey))
                    || inside.none { it.first == user && it !in doubt.came })) noted.getValue(key).put("offen", true)
        }
        for ((key, f) in noted) if (key !in keys && f.optBoolean("streit") && !f.optBoolean("offen"))       // held, and taken out by somebody who knows better: what it still wrote is not shown either
            chat.put("entfernt", JSONArray((takenOutOf(chat) + JSONArray().put(key).put(f.opt("von")).put(f.getString("name"))).takeLast(100)))
        val still = strange.map { it.second }.toSet()
        noted.entries.removeAll { (key, f) -> key !in still && !(key !in keys && f.getString("art") == "neu") }       // gone: the stop is over
        if (noted.isNotEmpty() || chat.has("fremd")) chat.put("fremd", JSONObject().also { all -> noted.forEach { (key, f) -> all.put(key, f) } })
    }

    internal val doubtful: Boolean get() = synchronized(a.lock) { doubts.isNotEmpty() } || a.own.doubtful

    /** Asks the lists of those who came in anew – they may just have grown. Without an answer they stay noted: asked again before
     *  anything is sent. Never under the lock. */
    internal fun settleDoubts() {
        while (true) {
            val doubt = synchronized(a.lock) { doubts.removeFirstOrNull() } ?: return a.settleOwn()
            val new = synchronized(a.lock) { doubt.came.map { it.first }.toSet().filter { it != a.username && known(it) == null } }.sorted()
            for (user in new) try { refresh(user, doubt.first) } catch (_: LiChatException) {
                synchronized(a.lock) {             // no answer: kept, and asked again before anything is sent (askAgain)
                    val chat = a.chat(doubt.cid)
                    val open = chat.optJSONArray("ungefragt") ?: JSONArray().also { chat.put("ungefragt", it) }
                    doubt.came.filter { it.first == user }.forEach { (_, key) ->
                        open.put(JSONArray().put(user).put(key).put(doubt.by ?: JSONObject.NULL).put(doubt.byKey ?: JSONObject.NULL)) }
                }
            }
            val strange = synchronized(a.lock) { (strangers(inside(doubt.cid)) intersect doubt.came).map { it.first }.toSet() }.sorted()
            for (user in strange) try { if (user == a.username) ownList() else if (user !in new) refresh(user) } catch (_: LiChatException) { }
            synchronized(a.lock) { note(doubt); a.save() }
        }
    }

    /** Who came in while the server did not answer for their list. Throws when it still does not. Never under the lock. */
    private fun askAgain(cid: String) {
        while (true) {
            val open = synchronized(a.lock) { a.chat(cid).optJSONArray("ungefragt")?.optJSONArray(0) } ?: break
            val user = open.getString(0)
            fun text(i: Int) = open.optString(i).takeIf { !open.isNull(i) }
            if (synchronized(a.lock) { a.turnOf(cid) != null && user in a.members(cid) } && known(user) == null) {        // who is out again holds nobody up
                val asked = synchronized(a.lock) { a.chat(cid).getJSONArray("ungefragt").let { l -> (0 until l.length()).map { l.getJSONArray(it) } }.filter { it.getString(0) == user }.map { it.getString(1) }.toSet() }
                try { refresh(user, asked) } catch (e: LiChatException) { throw a.fern.notChecked(user, e) }
            }
            synchronized(a.lock) {
                note(Doubt(cid, setOf(user to open.getString(1)), text(2), text(3)))
                a.chat(cid).optJSONArray("ungefragt")?.let { if (it.opt(0) === open) it.remove(0) }
                a.save()
            }
        }
        synchronized(a.lock) { a.chat(cid).remove("ungefragt") }
    }

    private fun unasked(cid: String) = synchronized(a.lock) { a.chat(cid).has("ungefragt") }

    /** Whether what this device writes is not shown. An empty [key]: it is out of the group already – hers are still in it, so
     *  after one that was taken out under [sender]'s name it is that one's. */
    internal fun isStranger(cid: String, sender: String, key: ByteArray): Boolean {
        val chat = a.chat(cid)
        if (key.isEmpty()) return strangeUnder(cid, sender) || takenOutOf(chat).any { it.optString(2) == sender }
        if (sender == a.username && b64(key) in a.own.dropped()) return true
        // one that was there before me is read, with the notice: it may be that person, set up anew
        return strangersIn(chat)[b64(key)]?.let { it.getString("art") != "wartet" && !it.isNull("von") && !it.optBoolean("offen") } ?: false
    }

    private fun takenOutOf(chat: JSONObject): List<JSONArray> = chat.optJSONArray("entfernt")?.let { l -> (0 until l.length()).map { l.getJSONArray(it) } }.orEmpty()

    internal fun strangeUnder(cid: String, name: String) = strangersIn(a.chat(cid)).values.any { it.getString("name") == name && it.getString("art") != "wartet" }

    /** Takes the devices out that nobody confirmed – each once, and nobody's second one: then the person decides (held).
     *  Throws without a connection: they stay noted, nothing is sent. */
    private fun lookAfter(cid: String): Unit = synchronized(looking) {
        for (key in synchronized(a.lock) { strangersIn(a.chat(cid)).filterValues { it.getString("art") == "neu" }.keys }) {
            val stranger = synchronized(a.lock) {
                strangersIn(a.chat(cid))[key]?.takeIf { it.getString("art") == "neu" && a.chat(cid).optString("removed").isEmpty() && a.turnOf(cid) != null && !a.own.waiting(a.chat(cid)) }
            } ?: continue
            val name = stranger.getString("name")
            val by = stranger.optString("von").takeIf { !stranger.isNull("von") }
            val verdict = if (name == a.username) Verdict.Fine else refresh(name)
            val here = synchronized(a.lock) {
                val here = (name to key) in inside(cid)
                val chat = a.chat(cid)
                if (here && verdict == Verdict.Fine && allowed(name)?.contains(key) != false) {
                    chat.optJSONObject("fremd")?.remove(key); a.save()
                    return@synchronized null
                }
                val out = stranger.optBoolean("raus")            // takeOut(): the person says so
                if (here && by == null && !out) {
                    // was there before me: who brought it, and why, I cannot know – so it stays, but nothing goes to it
                    stranger.put("art", "angehalten")
                    say(cid, a.display(name).let { if (name != a.username && leftBehind(cid)) aloneText(it) else insideText(it, name == a.username) }, ask = true); a.save()
                    return@synchronized null
                }
                // Unsure of the list: it may be theirs. I send nothing; whoever has the list takes it out, if it is not.
                if (name != a.username && (verdict != Verdict.Fine || unsure(name)) && (!out || differs(name))) {
                    if (here) {
                        val said = strangersIn(chat).values.any { it.getString("name") == name && it.getString("art") == "angehalten" }
                        stranger.put("art", "angehalten").put("streit", true)
                        if (!said) say(cid, insideText(a.display(name)), ask = true)
                        a.save()
                        return@synchronized null
                    }
                    if (stranger.optBoolean("offen")) {
                        chat.optJSONObject("fremd")?.remove(key); a.save()       // signed out by that person, for all I know
                        return@synchronized null
                    }
                }
                if (here && !out && takenOutOf(chat).any { it.optString(0) == key || it.optString(1) == by }) {
                    stranger.put("art", "angehalten")
                    say(cid, heldText(a.display(by!!), a.display(name), name == a.username), ask = true); a.save()
                    return@synchronized null
                }
                here
            } ?: continue
            if (here) {
                val listed = a.directory(name)
                val raw = unb64(key)
                a.change(cid) {
                    if ((name to key) !in inside(cid)) null else {
                        val rest = a.targets(cid)
                        val left = a.device.deviceKeys(cid.unhex(), name).map { b64(it) }.toSet() - key
                        val roster = a.rosterCopy(cid)
                        val devices = a.strings(roster.optJSONArray(name)).filter { d -> listed[d]?.let { b64(it) in left } == true }
                        if (devices.isEmpty()) roster.remove(name) else roster.put(name, JSONArray(devices))
                        val gone = listed.filterValues { it.contentEquals(raw) }.keys
                        Account.Plan(a.device.removeDevice(cid.unhex(), raw), (rest + gone).toSortedSet().toList(), roster, greet = "liste")
                    }
                }
            }
            synchronized(a.lock) {
                val chat = a.chat(cid)
                chat.put("entfernt", JSONArray((takenOutOf(chat) + JSONArray().put(key).put(by ?: JSONObject.NULL).put(name)).takeLast(100)))
                chat.optJSONObject("fremd")?.remove(key)
                say(cid, by?.let { takenOut(a.display(it), a.display(name), name == a.username) } ?: goneText(a.display(name), name == a.username, here && stranger.optBoolean("raus")))
                a.save()
            }
        }
    }

    /** A grey line – once, however many devices it is about. [ask]: the bar asks the same, the line is not drawn meanwhile. */
    internal fun say(cid: String, text: String, ask: Boolean = false) {
        val messages = a.chat(cid).getJSONArray("messages")
        fun last() = messages.optJSONObject(messages.length() - 1)
        if (last()?.let { it.optBoolean("system") && it.optString("text") == text } == true) return
        a.system(a.chat(cid), text)
        if (ask) last()?.put("frage", true)
        a.aside.add(News(cid, News.Kind.System, text = text, received = System.currentTimeMillis() / 1000.0))
    }

    /** Nothing is sent here until the person decides about all of these: remove who brought them from the group, or sendAnyway(). */
    internal fun allHeld(cid: String): List<Held> = synchronized(a.lock) {
        strangersIn(a.chat(cid)).filterValues { it.getString("art") == "angehalten" }
            .map { (key, f) -> Held(key, f.getString("name"), f.optString("von").takeIf { !f.isNull("von") && !f.optBoolean("streit") }, f.getString("name") == a.username) }
    }

    /** The first of them: (name, brought by). */
    internal fun held(cid: String): Pair<String, String?>? = allHeld(cid).firstOrNull()?.let { it.name to it.by }

    internal fun shown(held: List<Held>) = held.map { Held(it.key, a.display(it.name), it.by?.let(a::display), it.me) }

    private fun textOf(held: List<Held>, cid: String) = HeldWords.bar(shown(held), leftBehind(cid))

    /** A conversation of just two without any confirmed device of the other person (they set LiChat up anew, or it never was them):
     *  writing to them goes on in a new one. */
    internal fun leftBehind(cid: String): Boolean = synchronized(a.lock) {
        if (a.chat(cid).optString("title").isNotEmpty()) return false
        val others = inside(cid).filter { it.first != a.username }
        val name = others.map { it.first }.toSet().singleOrNull() ?: return false
        val allowed = allowed(name) ?: return false
        others.none { it.second in allowed }
    }

    /** The person says: the device that was here before me goes. */
    fun takeOut(cid: String) {
        synchronized(a.lock) { strangersIn(a.chat(cid)).values.filter { it.getString("art") == "angehalten" && (it.isNull("von") || it.optBoolean("streit")) }.forEach { it.put("art", "neu").put("raus", true) } }
        lookAfter(cid)
    }

    /** Somebody nobody confirmed is in here, and nothing has been decided: no other way of writing is offered either. */
    internal fun guarded(cid: String): Boolean = synchronized(a.lock) { a.own.returning || undecided(cid) }
    internal fun undecided(cid: String): Boolean = synchronized(a.lock) { a.chats.has(cid) && strangersIn(a.chat(cid)).values.any { it.getString("art") != "wartet" } }

    fun question(cid: String): Question? = synchronized(a.lock) {
        val chat = a.chats.optJSONObject(cid)?.takeIf { it.optString("removed").isEmpty() && !it.optBoolean("intern") } ?: return null
        chat.getJSONObject("roster").keys().asSequence().sorted().firstOrNull { differs(it) }?.let { return Question(true, it, null, othersText(a.display(it))) }
        allHeld(cid).takeIf { it.isNotEmpty() }?.let { Question(false, it[0].name, it[0].by, textOf(it, cid), leftBehind(cid), it) }
    }

    /** [devices]: exactly those the person was asked about (Held.key). One that came in meanwhile is asked about anew. */
    fun sendAnyway(cid: String, devices: Collection<String>) = synchronized(a.lock) {
        strangersIn(a.chat(cid)).filterKeys { it in devices }.values.filter { it.getString("art") == "angehalten" }.forEach { it.put("art", "wartet").put("ich", true) }          // my word, not LiChat's: it stays so
        a.save()
    }

    /** These people were taken out: what they brought goes too, and the stop is over. */
    internal fun broughtBy(cid: String, names: List<String>) {
        synchronized(a.lock) {
            val chat = a.chat(cid)
            strangersIn(chat).values.filter { it.optString("von") in names && it.getString("art") == "angehalten" }.forEach { it.put("art", "neu"); chat.put("entfernt", JSONArray()) }
        }
        lookAfter(cid)
    }

    /** Before anything is written here: strangers are looked after first. */
    internal fun mayWrite(cid: String) {
        if (doubtful) settleDoubts()
        if (unasked(cid)) askAgain(cid)
        if (synchronized(a.lock) { strangersIn(a.chat(cid)).values.any { it.getString("art") == "neu" } }) lookAfter(cid)
        a.own.clear(cid)
        allHeld(cid).takeIf { it.isNotEmpty() }?.let { throw LiChatException(textOf(it, cid)) }
    }
}
