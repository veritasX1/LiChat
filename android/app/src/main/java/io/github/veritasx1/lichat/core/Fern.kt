package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import uniffi.lichat_core.AskedPackage
import uniffi.lichat_core.Started
import uniffi.lichat_core.about
import java.net.URLEncoder
import java.util.concurrent.atomic.AtomicBoolean

/*
 * People on other servers, „max@b.example“ (8cfc426b, docs/SERVERVERBUND.md, step 4). The twin of linux/lichat/fern.py.
 *
 * The app talks to its own server only; that one passes on. To the app a person from elsewhere is „max@b.example“ everywhere and
 * their device „<id>@b.example“, so a list of receivers stays a flat list and only post takes it apart.
 *   - delivery key: whoever has it may write to a person from outside. Mine is made by the app; the servers know its hash. It is in my
 *     contact code and goes along in conversations with people elsewhere ({"t": "zustellung"}); a new one when I block somebody there.
 *   - in such a conversation the list of devices says whole names and bare ids (onWire), each side reads them its own way (fromWire).
 *   - the order of changes is kept by the server of whoever began the conversation ("ordnung", fixed with the first list after
 *     joining; whoever was in the group before knows it, and no member can move it).
 *   - an attachment stays on the server of whoever sent it (info["ort"], for one from elsewhere); mine passes it through (keptAt).
 *   - a group: whoever takes somebody in passes on the delivery keys known here (in the roster); everybody says their own again when
 *     somebody is new (tellMyKey). Until a key is there, packets for that person wait here (profiles "ohne_schluessel") – never lost:
 *     the group would fall apart for them.
 */

private const val ONE_DAY_MS = 24 * 3600_000L
private const val GIVE_UP_S = 30 * 24 * 3600L        // the server keeps it no longer
private val KEY = Regex("[0-9a-f]{64}")

// Delivery keys of people elsewhere (715c1e55; the cases for both apps: shared/zustellung/faelle.json). keys: {name: the one in use}. heard:
// {name: {who said it: key}}, only for keys others in a group passed on – a name that is not in it told me themselves (or by their code).

/** Keys for one packet. */
internal const val MOST_TRIES = 5

/** By the person: that counts, whatever others say. */
internal fun keySaid(keys: JSONObject, heard: JSONObject, name: String, key: String) { keys.put(name, key); heard.remove(name) }

/** By somebody else: only as long as the person has not. One of each teller, the newest: nobody can fill the list. */
internal fun keyTold(keys: JSONObject, heard: JSONObject, teller: String, name: String, key: String) {
    if (keys.has(name) && !heard.has(name)) return
    val told = heard.optJSONObject(name) ?: JSONObject().also { heard.put(name, it) }
    told.put(teller, key)
    if (keys.opt(name) !in told.keys().asSequence().map { told.opt(it) }) keys.put(name, key)
}

/** Their server does not take [key]: the next one somebody told is in use → whether there is one. Nothing is thrown away: a server that takes
 *  nothing at all right now refuses the right one, too. */
internal fun keyRefused(keys: JSONObject, heard: JSONObject, name: String, key: String): Boolean {
    if (keys.opt(name) != key) return keys.has(name)          // moved on already
    val told = heard.optJSONObject(name)?.let { t -> t.keys().asSequence().map { t.optString(it) }.distinct().toList() }.orEmpty()
    if (key !in told || told.size < 2) return false
    keys.put(name, told[(told.indexOf(key) + 1) % told.size])
    return true
}
private val ADDRESS = Regex("[a-z0-9-]{1,63}(\\.[a-z0-9-]{1,63})+(:[0-9]{1,5})?")
/** For tests: "5" (packets) or "5,20000" (packets, bytes). */
internal fun most(text: String): Pair<Int, Int> = text.split(',').map { it.toIntOrNull()?.takeIf { n -> n > 0 } }.let { (it[0] ?: 1000) to (it.getOrNull(1) ?: (12 shl 20)) }
/** Packets that wait here: no delivery key yet, or no room in the mailbox. What does not fit is never dropped in silence (ba381c32): a message
 *  is „Nicht gesendet“ and goes out later, anything else is said in the chat (it may use twice as much), a change of keys always fits.
 *  To try it on a phone (debug builds only, then start the app anew): adb shell setprop debug.lichat.warteschlange 5 */
@Volatile internal var mostKept: Pair<Int, Int> = most(if (!io.github.veritasx1.lichat.BuildConfig.DEBUG) "" else
    runCatching { Runtime.getRuntime().exec(arrayOf("getprop", "debug.lichat.warteschlange")).inputStream.bufferedReader().readText().trim() }.getOrDefault(""))
/** The core reads at most 1000 packets of one sender that lie behind a gap. Before that new keys are made, they count from the start. */
@Volatile internal var mostMissed = 800
internal fun fullBox(name: String) = "Das Postfach von $name ist voll. Die Nachricht geht hinaus, sobald dort wieder Platz ist."
internal fun isFullBox(text: String) = fullBox("\n").split("\n").let { (before, after) -> text.startsWith(before) && text.endsWith(after) }
internal fun goneFrom(name: String) = "$name ist nicht mehr in diesem Gespräch. Die Nachricht ist dort nicht angekommen."
internal fun fullNote(name: String) = "Das Postfach von $name ist voll. Was du hier änderst, kommt dort gerade nicht an."

/** Somebody has it on none of their devices; the others got it. */
internal class NoRoom(text: String) : LiChatException(text)

/** What happens to a packet that no longer fits: a message is marked, for something quiet (a receipt, „tippt“) no word is said, what must be is kept. */
internal enum class Kind { Message, Quiet, Must, Other }
internal fun notReady(name: String) = "$name muss LiChat erst aktualisieren und einmal öffnen. Danach kann $name in eine Gruppe mit Personen auf anderen Servern."
/** Not all of their devices: one forgotten in a drawer would close the group for good – whoever it belongs to can take it out. */
internal fun oneNotReady(name: String?) = if (name == null) "Ein anderes Gerät von dir hat noch eine ältere Version von LiChat. Öffne LiChat dort einmal, oder melde es unter Einstellungen › Geräte ab."
    else "Ein Gerät von $name hat noch eine ältere Version von LiChat. $name kann LiChat dort einmal öffnen oder das Gerät unter Einstellungen › Geräte abmelden."
internal fun notThere(name: String, address: String) = "$name bekommt deine Nachrichten hier gerade nicht. Der Server $address nimmt sie nicht an."
internal fun notCheckedText(name: String, address: String) = "Die Geräte von $name lassen sich gerade nicht prüfen, der Server $address antwortet nicht. Du kannst hier schreiben, sobald er wieder da ist."
internal fun keyComes(name: String) = "Der Schlüssel von $name ist noch unterwegs. Versuch es gleich noch einmal."
internal fun needCode(name: String) = "Um „$name“ zu schreiben, brauchst du den Kontakt dieser Person. Lass ihn dir zeigen oder schicken, er steht dort unter „Mein Kontakt“."
internal fun oldCode(name: String) = "Der Kontakt von „$name“ gilt nicht mehr. Lass dir „Mein Kontakt“ noch einmal zeigen oder schicken."
internal fun refusedBy(name: String) = "„$name“ nimmt gerade keine Nachrichten von dir an. Lass dir „Mein Kontakt“ noch einmal zeigen oder schicken."

internal fun odd(name: String, detail: String? = null) = LiChatException(
    "Der Server${if (far(name)) " " + name.substringAfter('@') else ""} hat unverständlich geantwortet. Versuch es später noch einmal.", detail = detail)

/** Around reading what another server says: rubbish is a plain sentence, not an error in the program (3fb44499). */
internal fun <T> understood(name: String, read: () -> T): T = try { read() } catch (e: RuntimeException) { throw odd(name, e.toString()) }
    catch (e: JSONException) { throw odd(name, e.toString()) }

internal fun far(name: String) = '@' in name

/** ["1", "2@b.example"] → (["1"], {"b.example": ["2"]}) */
internal fun splitFar(names: List<String>): Pair<List<String>, Map<String, List<String>>> {
    val (there, here) = names.partition { far(it) }
    return here to there.groupBy({ it.substringAfter('@') }, { it.substringBefore('@') })
}

class Elsewhere internal constructor(private val a: Account) {
    /** Whether my server passes on to others. */
    val connected: Boolean get() = a.profiles.optBoolean("verbund") && a.addresses.home != null
    /** When the server last heard which delivery key is mine. */
    @Volatile internal var keyChecked = 0L

    internal val keys: JSONObject get() = a.profiles.optJSONObject("zustellschluessel") ?: JSONObject().also { a.profiles.put("zustellschluessel", it) }
    internal val heardKeys: JSONObject get() = a.profiles.optJSONObject("zustellung_gehoert") ?: JSONObject().also { a.profiles.put("zustellung_gehoert", it) }
    private val mine: JSONObject? get() = a.profiles.optJSONObject("zustellung")
    private fun keyOf(name: String?) = name?.let { synchronized(a.lock) { keys.opt(it) as? String } }
    private fun hashed(key: String) = a.sha256(key.unhex())
    private fun names(o: JSONObject) = o.keys().asSequence().toList()

    /** A conversation with somebody on another server – or begun by somebody there who has left since: its order is still kept there. */
    internal fun isFar(cid: String): Boolean = synchronized(a.lock) {
        val chat = a.chats.optJSONObject(cid) ?: return false
        if (chat.optString("ordnung").let { it.isNotEmpty() && it != a.addresses.home }) return true
        chat.optJSONObject("roster")?.let { names(it).any(::far) } == true || a.turnOf(cid) != null && a.members(cid).any(::far)
    }

    /** Where an attachment is: on my server, or passed through from the one of whoever sent it. */
    internal fun keptAt(info: JSONObject, end: String = ""): String {
        val id = info.getString("id")
        val place = info.optString("ort").ifEmpty { return "/v1/anhaenge/$id$end" }
        return "/v1/fern/anhaenge/$id$end?adresse=${URLEncoder.encode(place, "UTF-8")}"
    }

    /** Whether one of my messages still waits for another server, or for room in a mailbox. */
    internal fun waits(message: JSONObject) = message.has("fern_wartet")

    // What a message still waits for (5eb4116a): message["fern_server"] – servers that have not taken it from mine yet, only a receipt says when –
    // and what lies here in the queue. Both together are message["fern_wartet"]; [""]: only here, for somebody on my own server.

    /** The conversation and message a packet in the queue carries itself; null: something else, or from LiChat 1.0.75. */
    private fun carries(entry: JSONObject): Pair<String, String>? =
        if (entry.optString("was") in setOf("text", "anhang")) entry.optString("chat") to entry.optString("mid")
        else entry.optJSONArray("zu")?.let { it.optString(0) to it.optString(1) }

    /** Under the lock. */
    internal fun waitsNow(cid: String, message: JSONObject) {
        val there = kept().filter { carries(it) == cid to message.optString("mid") }.flatMap { a.strings(it.optJSONArray("to")) }.toSet()
        val roster = a.chat(cid).getJSONObject("roster")
        val on = (a.strings(message.optJSONArray("fern_server")) + there.filter(::far).map { it.substringAfter('@') }).distinct().sorted()
        val here = names(roster).any { name -> name != a.username && a.strings(roster.optJSONArray(name)).let { it.isNotEmpty() && there.containsAll(it) } }
        if (on.isNotEmpty() || here) message.put("fern_wartet", JSONArray(on.ifEmpty { listOf("") })) else message.remove("fern_wartet")
    }

    /** Something of this packet went out, or it is gone. [server]: who has not taken it from my server yet. Under the lock. */
    internal fun lessWaits(entry: JSONObject, server: List<String> = emptyList()) {
        val (cid, mid) = carries(entry) ?: return
        val message = if (a.chats.has(cid)) a.findMessage(cid, mid) ?: return else return
        if (server.isNotEmpty()) message.put("fern_server", JSONArray((a.strings(message.optJSONArray("fern_server")) + server).distinct().sorted()))
        if (!waits(message) || !message.has("fern_server") && a.strings(message.optJSONArray("fern_wartet")) != listOf("")) return          // from before 1.1: which servers is not known
        waitsNow(cid, message)
    }

    /** Thirty days here and still no room: „Nicht gesendet“, unless somebody has it. Under the lock. */
    private fun lost(entry: JSONObject) {
        val (cid, mid) = carries(entry) ?: return
        val message = if (a.chats.has(cid)) a.findMessage(cid, mid) ?: return else return
        message.remove("fern_wartet"); message.remove("fern_server")
        if (!message.has("zugestellt") && !message.has("gelesen") && !message.optBoolean("zurueckgerufen")) message.put("status", "fehler")
    }

    /** Once after the update: marks LiChat 1.0.75 left standing although nothing waits here any more. */
    private fun oldWaits(): Unit = synchronized(a.lock) {
        if (a.profiles.optBoolean("wartet_geprueft")) return
        if (kept().any { carries(it) == null && !it.has("was") && !it.has("status") }) return          // whose that is nobody knows: once it is out
        for (cid in names(a.chats)) {
            val list = a.chat(cid).optJSONArray("messages") ?: continue
            for (i in 0 until list.length()) list.optJSONObject(i)?.let { if (waits(it) && a.strings(it.optJSONArray("fern_wartet")) == listOf("")) waitsNow(cid, it) }
        }
        a.profiles.put("wartet_geprueft", true); a.save()
    }

    // ------------------------------------------------------------------------------------------ asking and sending

    internal fun ask(what: String, name: String, more: JSONObject = JSONObject()): JSONObject {
        var key = keyOf(name) ?: throw synchronized(a.lock) {
            if (names(a.chats).any { a.chat(it).optJSONObject("roster")?.has(name) == true || a.turnOf(it) != null && name in a.members(it) }) LiChatException(keyComes(a.display(name))) else CodeNeeded(name) }
        val tried = mutableSetOf<String>()
        while (true) {
            tried += key
            try { return a.server.call("POST", "/v1/fern/$what", more.put("name", name).put("schluessel", key)) } catch (e: LiChatException) {
                if (e.status != 404 || tried.size >= MOST_TRIES) throw e
                val another = synchronized(a.lock) { keyRefused(keys, heardKeys, name, key).also { a.save() } }
                key = keyOf(name)?.takeIf { another && it !in tried } ?: throw e
            }
        }
    }

    /** A packet to my server → its answer. Where a key was not taken that I only heard from others, at once with the next one. */
    private fun handOver(here: List<String>, first: JSONArray, blob: String): JSONObject {
        fun send(here: List<String>, parts: JSONArray) =
            a.server.call("POST", "/v1/messages", JSONObject().put("to", JSONArray(here)).put("blob", blob).apply { if (parts.length() > 0) put("fern", parts) })
        var parts = first
        val answer = send(here, parts)
        val tried = mutableMapOf<String, MutableSet<String>>()
        repeat(MOST_TRIES - 1) {
            // "unknown" for all of them: the key is somebody else's there
            val no = a.strings(answer.optJSONArray("abgelehnt")).toSet(); val unknown = a.strings(answer.optJSONArray("unknown")).toSet()
            val again = linkedMapOf<Pair<String, String>, MutableList<String>>()
            synchronized(a.lock) {
                for (part in (0 until parts.length()).map { parts.getJSONObject(it) }) {
                    val address = part.getString("adresse"); val key = part.getString("schluessel")
                    val devices = a.strings(part.getJSONArray("to")).map { "$it@$address" }
                    if (!no.containsAll(devices) && !unknown.containsAll(devices)) continue
                    for (device in devices) {
                        val name = whose(device)?.takeIf { heardKeys.has(it) } ?: continue
                        val used = tried.getOrPut(name) { mutableSetOf() }.also { it += key }
                        if (!keyRefused(keys, heardKeys, name, key)) continue
                        keyOf(name)?.takeIf { it !in used }?.let { again.getOrPut(address to it) { mutableListOf() }.add(device.substringBefore('@')) }
                    }
                }
                if (again.isNotEmpty()) a.save()
            }
            if (again.isEmpty()) return answer
            parts = JSONArray(again.map { (k, d) -> JSONObject().put("adresse", k.first).put("schluessel", k.second).put("to", JSONArray(d)) })
            val onceMore = again.flatMap { (k, d) -> d.map { "$it@${k.first}" } }.toSet()
            val new = try { send(emptyList(), parts) } catch (_: LiChatException) { return answer }          // the others have it: what the first answer said stands
            for (what in listOf("unknown", "full", "abgelehnt"))
                answer.put(what, JSONArray(a.strings(answer.optJSONArray(what)).filter { it !in onceMore } + a.strings(new.optJSONArray(what))))
            answer.put("wartet", JSONArray((a.strings(answer.optJSONArray("wartet")) + a.strings(new.optJSONArray("wartet"))).distinct().sorted()))
        }
        return answer
    }

    /** Why nothing can be written in a group I just came into: the list of somebody's devices is not to be had. */
    internal fun notChecked(name: String, e: LiChatException) =
        if (far(name) && e.status >= 500) LiChatException(notCheckedText(a.display(name), name.substringAfter('@')), status = e.status) else e

    internal fun directory(name: String): Map<String, ByteArray> {
        val answer = ask("geraete", name)
        return understood(name) {
            val l = answer.getJSONArray("devices")
            (0 until l.length()).associate { l.getJSONObject(it).getString("device") + "@" + name.substringAfter('@') to unb64(l.getJSONObject(it).getString("identity")) }
        }
    }

    /** Claimed key packages: (device, package). [whole]: those with the whole address, also of people here. */
    internal fun packagesOf(name: String, device: String? = null, whole: Boolean = false): List<Pair<String, ByteArray>> {
        val body = JSONObject().apply { device?.let { put("device", it.substringBefore('@')) } }
        val answer = if (far(name)) ask("schluesselpakete", name, body)
            else a.server.call("POST", "/v1/key-packages/${URLEncoder.encode(name, "UTF-8")}", body.apply { if (whole) put("ganz", true) })
        val end = if (far(name)) "@" + name.substringAfter('@') else ""
        return understood(name) {
            val claimed = answer.getJSONArray("key_packages")
            (0 until claimed.length()).map { claimed.getJSONObject(it) }.map { it.getString("device") + end to unb64(it.getString("key_package")) }
        }
    }

    internal fun whose(device: String): String? = synchronized(a.lock) {
        for (cid in names(a.chats)) {
            val roster = a.chat(cid).optJSONObject("roster") ?: continue
            names(roster).firstOrNull { device in a.strings(roster.optJSONArray(it)) }?.let { return it }
        }
        a.profiles.optJSONObject("fern_personen")?.opt(device) as? String
    }

    /** Whose devices these are: whoever is out of the group still has to hear so. Under the lock. */
    internal fun rememberAll(chat: JSONObject) {
        val roster = chat.getJSONObject("roster")
        for (name in names(roster).filter(::far)) {
            val known = a.profiles.optJSONObject("fern_personen") ?: JSONObject().also { a.profiles.put("fern_personen", it) }
            a.strings(roster.optJSONArray(name)).forEach { known.put(it, name) }
        }
    }

    /** The devices of somebody who left; their server may be off right now. */
    internal fun devicesOf(name: String): List<String> = try { a.directory(name).keys.toList() } catch (e: LiChatException) {
        val known = synchronized(a.lock) { a.profiles.optJSONObject("fern_personen")?.let { all -> names(all).filter { all.opt(it) == name } } }.orEmpty()
        if (!far(name) || known.isEmpty()) throw e
        known
    }

    /** → ([{adresse, schluessel, to}], devices whose delivery key is not known yet, devices of nobody here). [waiting]: devices for which
     *  something older still waits here – this goes behind it. */
    private fun parts(there: Map<String, List<String>>, waiting: Set<String> = emptySet()): Triple<JSONArray, List<String>, List<String>> {
        val parts = linkedMapOf<Pair<String, String>, MutableList<String>>()
        val noKey = mutableListOf<String>(); val nobody = mutableListOf<String>()
        for ((address, devices) in there) for (device in devices) {
            val whole = "$device@$address"
            val name = whose(whole)
            val key = keyOf(name)
            if (key != null && whole !in waiting) parts.getOrPut(address to key) { mutableListOf() }.add(device) else (if (name != null) noKey else nobody).add(whole)
        }
        return Triple(JSONArray(parts.map { (k, d) -> JSONObject().put("adresse", k.first).put("schluessel", k.second).put("to", JSONArray(d)) }), noKey, nobody)
    }

    private val sending = Any()
    /** {device: (when to try again, the pause)}: mailboxes without room. */
    internal val full = java.util.concurrent.ConcurrentHashMap<String, Pair<Long, Long>>()
    /** Since when, how many packets from the queue. */
    @Volatile internal var keptSent = 0L to 0

    private fun kept() = synchronized(a.lock) { a.profiles.optJSONArray("ohne_schluessel")?.let { l -> (0 until l.length()).map { l.getJSONObject(it) } } }.orEmpty()

    /** Packets that waited for a delivery key or for room, in order for each device. A device that still cannot get the oldest gets none of
     *  the later ones either: without a change of keys in between it could not read them. */
    internal fun sendKept(): Unit = synchronized(sending) {
        val entries = kept().ifEmpty { return }
        val now = System.currentTimeMillis() / 1000; val limit = now - GIVE_UP_S
        val blocked = full.filterValues { it.first > now }.keys.toMutableSet()
        var givenUp = false; var touched = false
        try {
            for (entry in entries) {
                if (synchronized(a.lock) { a.profiles.optJSONArray("ohne_schluessel")?.let { l -> (0 until l.length()).none { l.opt(it) === entry } } != false }) continue       // taken back meanwhile
                fun split(): Triple<List<String>, JSONArray, List<String>> {
                    val (here, there) = splitFar(a.strings(entry.getJSONArray("to")))
                    val (behind, first) = here.partition { it in blocked }
                    val (parts, noKey, _) = parts(there, blocked)
                    return Triple(first, parts, noKey + behind)
                }
                var (first, parts, still) = split(); var server = emptyList<String>()
                val old = entry.getLong("seit") <= limit
                if (first.isEmpty() && parts.length() == 0 && !old) { blocked += still; continue }
                if (first.isNotEmpty() || parts.length() > 0) {
                    // After a break of mine the packet may be from before changes I have not seen (16be33a8).
                    val chat = entry.optString("chat")
                    if (chat.isNotEmpty()) try {
                        if (entries.any { it.optString("chat") == chat && it.optString("was") !in Behind.BY_ITSELF }) a.behind.ready(chat)
                        else if (!a.behind.mayTell(chat)) continue
                    } catch (_: LiChatException) { return }
                    if (!keptTurn(now)) return
                    val ready = synchronized(a.lock) { a.renewal.renew(entry) }          // nobody could read it any more: written once more (5c213791)
                    if (!ready) { blocked += a.strings(entry.getJSONArray("to")); continue }
                    if (entry.getJSONArray("to").length() == 0) continue                     // nothing left to say
                    split().let { first = it.first; parts = it.second; still = it.third }          // who is not in it any more is gone from there
                    if (first.isEmpty() && parts.length() == 0) { blocked += still; continue }
                    if (entry.has("status")) synchronized(a.lock) { entry.put("teil", true); a.save() }       // some of their devices may have it from here on
                    try {
                        val answer = handOver(first, parts, entry.getString("blob"))
                        server = a.strings(answer.optJSONArray("wartet"))
                        still = still + noRoom(answer, first, parts)
                    } catch (e: LiChatException) { if (!refused(e)) return }          // with the next one, in the same order
                }
                blocked += still; touched = true
                synchronized(a.lock) {
                    entry.put("to", JSONArray(still))
                    if (still.isEmpty() || old) a.profiles.getJSONArray("ohne_schluessel").let { l -> (0 until l.length()).firstOrNull { l.opt(it) === entry }?.let { l.remove(it) } }
                    if (old && still.isNotEmpty()) lost(entry) else lessWaits(entry, server)
                }
                if (old && still.isNotEmpty()) givenUp = true
            }
        } finally { if (touched) synchronized(a.lock) { a.save() } }
        if (givenUp) giveUp()
    }

    /** My server takes 300 packets in ten minutes from me: a third stays free for what is written now. */
    private fun keptTurn(now: Long): Boolean {
        val (begun, count) = keptSent.let { if (now - it.first > 600) now to 0 else it }
        keptSent = begun to count + 1
        return count < 200
    }

    /** Which of the devices just written to have a full mailbox: asked again after a minute, later every quarter of an hour. */
    private fun noRoom(answer: JSONObject, here: List<String>, parts: JSONArray): List<String> {
        val none = a.strings(answer.optJSONArray("full")).distinct().sorted()
        val away = (0 until parts.length()).flatMap { i -> parts.getJSONObject(i).let { p -> a.strings(p.getJSONArray("to")).map { "$it@${p.getString("adresse")}" } } }
        for (device in here + away) {
            if (device !in none) { full.remove(device); continue }
            val pause = minOf(2 * (full[device]?.second ?: 30L), 900L)
            full[device] = System.currentTimeMillis() / 1000 + pause to pause
        }
        return none
    }

    /** A packet to these devices, wherever they are → the server's answer; "wartet" [address]: not there yet, my server keeps trying;
     *  "abgelehnt" [device]: their server does not take it from me; "aufgehoben" [device]: no room there right now, it waits here;
     *  "kein_platz" [device]: not here either, they do not get it. */
    internal fun post(to: List<String>, packet: String, status: String? = null, kind: Kind = Kind.Other): JSONObject {
        val made = a.renewal.take(packet)
        sendKept()              // what waited goes first
        val (blob, content) = a.renewal.inOrder(packet, made, to)
        synchronized(a.lock) { a.again.sent(blob, content) }
        val (here, there) = splitFar(to)
        // What waits for the changes of another conversation (16be33a8) holds up nothing in this one.
        val waiting = kept().filter { e -> !(e.optString("was") in Behind.BY_ITSELF && e.optString("chat") != made?.cid && a.behind.lacking(e.optString("chat"))) }.flatMap { a.strings(it.optJSONArray("to")) }.toSet()
        val (behind, first) = here.partition { it in waiting }
        var (parts, noKey, nobody) = if (there.isEmpty()) Triple(JSONArray(), emptyList<String>(), emptyList<String>()) else parts(there, waiting)
        val answer = if (first.isEmpty() && parts.length() == 0) JSONObject() else handOver(first, parts, blob)
        var held = behind + noRoom(answer, first, parts)
        var leftOut = emptyList<String>()
        if (noKey.isNotEmpty() || held.isNotEmpty()) synchronized(a.lock) {
            val (cid, change) = aboutPacket(blob)
            if (kind != Kind.Must && !change && !fits(blob.length, if (kind == Kind.Other) 2 else 1)) {
                leftOut = (noKey + held).sorted(); noKey = emptyList(); held = emptyList()
                countMissed(cid, leftOut)
                if (kind == Kind.Other) sayFull(cid, leftOut)
                a.save()
            } else if (kind == Kind.Other) cid?.let { a.chats.optJSONObject(it) }?.remove("voll_gesagt")
        }
        if (noKey.isNotEmpty() || held.isNotEmpty()) synchronized(a.lock) {
            val kept = a.profiles.optJSONArray("ohne_schluessel") ?: JSONArray().also { a.profiles.put("ohne_schluessel", it) }
            val partly = parts.length() > 0 || first.any { it !in held }
            kept.put(JSONObject().put("to", JSONArray(noKey + held)).put("blob", blob).put("seit", System.currentTimeMillis() / 1000).apply {
                status?.let { put("status", it).put("teil", partly) }
                a.renewal.howAgain(blob, content).let { how -> for (k in how.keys()) put(k, how.get(k)) }
            })
            a.save()
        }
        return answer.put("server_wartet", JSONArray(a.strings(answer.optJSONArray("wartet")))).put("abgelehnt", JSONArray(a.strings(answer.optJSONArray("abgelehnt")) + nobody)).put("aufgehoben", JSONArray(held)).put("kein_platz", JSONArray(leftOut))
            .put("wartet", JSONArray((a.strings(answer.optJSONArray("wartet")) + (noKey + held).filter(::far).map { it.substringAfter('@') }).distinct().sorted()))
    }

    // ------------------------------------------------------------------------------------------ more than fits here (ba381c32)
    // A message that did not fit: message["kein_platz"] = {"an": [devices without it], "ganz": [people who have it on none], "da": somebody has it}; its place in
    // the order is in profiles["nicht_gepasst"] = [[cid, mid]]. It is written once more for those devices only – the others have it.

    private fun fits(size: Int, much: Int = 1): Boolean {
        val kept = kept()
        return kept.isEmpty() || kept.size < mostKept.first.toLong() * much && kept.sumOf { it.getString("blob").length.toLong() } + size <= mostKept.second.toLong() * much
    }

    private fun behind() = kept().flatMap { a.strings(it.optJSONArray("to")) }.toSet()

    /** Nothing would get to anybody there: their packets wait here, and no more fit. */
    internal fun shut(cid: String): Boolean = synchronized(a.lock) {
        val behind = behind()
        behind.isNotEmpty() && behind.containsAll(a.targets(cid)) && !fits(2000)
    }

    /** → its conversation, and whether nothing after it can be read without it. */
    internal fun aboutPacket(blob: String): Pair<String?, Boolean> {
        val packet = unb64(blob)
        if (packet.firstOrNull() == 'W'.code.toByte()) return null to true
        return try { about(packet.copyOfRange(1, packet.size)).let { it.conversation.hex() to it.change } } catch (e: Exception) { null to false }
    }

    /** These devices do not get a packet of mine (under the lock): counted until the keys change, see [closeGaps]. */
    internal fun countMissed(cid: String?, devices: Collection<String>) {
        val chat = cid?.let { a.chats.optJSONObject(it) } ?: return
        if (devices.isEmpty()) return
        val gaps = chat.optJSONObject("luecken") ?: JSONObject().also { chat.put("luecken", it) }
        for (device in devices) gaps.put(device, gaps.optInt(device) + 1)
    }

    /** New keys before somebody missed so much that they could not read what comes after it. */
    internal fun closeGaps(only: String? = null) {
        val due = synchronized(a.lock) { (only?.let { listOf(it) } ?: names(a.chats)).filter { cid ->
            val gaps = a.chat(cid).optJSONObject("luecken")
            gaps != null && names(gaps).any { gaps.optInt(it) >= mostMissed } && a.chat(cid).optString("removed").isEmpty() && a.turnOf(cid) != null
        } }
        for (cid in due) try { a.change(cid) { Account.Plan(a.device.updateKeys(cid.unhex()), a.targets(cid), a.rosterCopy(cid)) } } catch (_: LiChatException) { }      // with the next fetch
    }

    /** A reaction, a new name … does not get there: one grey line, once until something fits again. Under the lock. */
    private fun sayFull(cid: String?, devices: List<String>) {
        val chat = cid?.let { a.chats.optJSONObject(it) } ?: return
        if (chat.optBoolean("intern")) return
        val said = a.strings(chat.optJSONArray("voll_gesagt"))
        val new = (devices.mapNotNull { whose(it) }.toSet() - a.username - said.toSet()).sorted()
        for (name in new) {
            val text = fullNote(a.display(name))
            a.system(chat, text)
            a.aside.add(News(cid, News.Kind.System, text = text, received = System.currentTimeMillis() / 1000.0))
        }
        chat.put("voll_gesagt", JSONArray(said + new))
    }

    private fun waitingPlaces(): List<Pair<String, String>> = a.profiles.optJSONArray("nicht_gepasst")?.let { l -> (0 until l.length()).map { l.getJSONArray(it).let { p -> p.getString(0) to p.getString(1) } } }.orEmpty()
    private fun keepPlaces(places: List<Pair<String, String>>) { a.profiles.put("nicht_gepasst", JSONArray(places.map { JSONArray(listOf(it.first, it.second)) })) }

    /** Its place in the order: where it has been, or last. Under the lock. */
    internal fun place(cid: String, mid: String) { waitingPlaces().let { if (cid to mid !in it) keepPlaces(it + (cid to mid)) } }

    /** The devices that lack it, as things are now: somebody without it may have other devices meanwhile. */
    private fun stillWithout(cid: String, message: JSONObject): Set<String> {
        val lacks = message.optJSONObject("kein_platz") ?: return emptySet()
        val roster = a.chat(cid).getJSONObject("roster")
        return (a.strings(lacks.optJSONArray("an")) + a.strings(lacks.optJSONArray("ganz")).flatMap { a.strings(roster.optJSONArray(it)) }).toSet() intersect a.targets(cid).toSet()
    }

    private fun messagesOf(cid: String): Map<String, JSONObject> = a.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) }.filter { it.has("mid") }.associateBy { it.getString("mid") } }

    /** Devices that still lack an older message here: a newer one goes behind it. Under the lock. */
    internal fun without(cid: String): Set<String> {
        val waiting = waitingPlaces().filter { it.first == cid }.ifEmpty { return emptySet() }
        val messages = messagesOf(cid)
        return waiting.mapNotNull { messages[it.second] }.filter { a.mayLeave(cid, it) }.flatMap { stillWithout(cid, it) }.toSet()
    }

    /** Notes who did not get it → the people who have it on none of their devices. Under the lock. */
    internal fun notFitted(cid: String, message: JSONObject, refused: Set<String>, unknown: Set<String>, again: Boolean): List<String> {
        val mid = message.getString("mid")
        val lacked = message.remove("kein_platz") as? JSONObject
        val before = a.strings(lacked?.optJSONArray("ganz"))
        if (refused.isEmpty()) { waitingPlaces().let { if (cid to mid in it) keepPlaces(it - (cid to mid)) }; return emptyList() }
        val roster = a.chat(cid).getJSONObject("roster")
        val nowhere = names(roster).filter { name -> a.strings(roster.optJSONArray(name)).let { d -> name != a.username && d.any { it in refused } && d.all { it in refused || it in unknown } } && (!again || name in before) }.sorted()
        val there = lacked?.optBoolean("da") == true || names(roster).any { name -> name != a.username && name !in nowhere && a.strings(roster.optJSONArray(name)).any { it !in unknown } }
        message.put("kein_platz", JSONObject().put("an", JSONArray(refused.sorted())).put("ganz", JSONArray(nowhere)).put("da", there))
        place(cid, mid)
        return nowhere
    }

    /** Tapped: then the server is asked, too, whatever the pause. */
    internal fun askAnew(cid: String, message: JSONObject) = synchronized(a.lock) { for (device in stillWithout(cid, message)) full.computeIfPresent(device) { _, was -> 0L to was.second } }

    internal fun fullText(names: List<String>) = fullBox(names.joinToString(", ") { a.display(it) })

    /** That line under the messages is out of date: nothing in this chat is „nicht gesendet“ for want of room any more (88052cf8). */
    internal fun roomAgain(cid: String, said: String?): Boolean = said != null && isFullBox(said) && synchronized(a.lock) {
        val messages = a.chats.optJSONObject(cid)?.optJSONArray("messages") ?: return@synchronized true
        (0 until messages.length()).map { messages.getJSONObject(it) }.none { !it.optBoolean("zurueckgerufen") && (it.optJSONObject("kein_platz")?.optJSONArray("ganz")?.length() ?: 0) > 0 }
    }

    private val refusedTurn = AtomicBoolean()

    /** What did not fit, the oldest first: a device that still has no room for it gets none of the later ones in that chat either.
     *  [mid]: tapped – also after thirty days. */
    internal fun sendRefused(only: String? = null, mid: String? = null) {
        val places = synchronized(a.lock) { waitingPlaces().filter { only == null || it.first == only } }
        if (places.isEmpty() || !refusedTurn.compareAndSet(false, true)) return
        try {
            val now = System.currentTimeMillis() / 1000
            val shut = mutableMapOf<String, MutableSet<String>>(); val known = mutableMapOf<String, Map<String, JSONObject>>()
            for (place in places) {
                val (cid, m) = place
                val closed = shut.getOrPut(cid) { mutableSetOf() }
                val (message, ready, missing) = synchronized(a.lock) {
                    fun gone() { keepPlaces(waitingPlaces() - place); a.save() }
                    val chat = a.chats.optJSONObject(cid)
                    if (chat == null || chat.optString("removed").isNotEmpty()) { gone(); return@synchronized null }
                    val message = known.getOrPut(cid) { messagesOf(cid) }[m]
                    val leaves = a.mayLeave(cid, message)
                    val missing = if (message != null && leaves) stillWithout(cid, message) else emptySet()
                    if (message == null || missing.isEmpty() || m != mid && message.optLong("at") < now - GIVE_UP_S) {
                        if (message != null && missing.isEmpty()) {          // whoever lacked it is not here any more
                            val failed = message.optString("status") == "fehler"
                            if (!leaves || !failed || message.optJSONObject("kein_platz")?.optBoolean("da") == true) { message.remove("kein_platz"); if (failed && leaves) message.put("status", "gesendet") }
                        } else if (message != null && message.optString("status") != "fehler") message.remove("kein_platz")      // a device nobody has used for thirty days; the person has it
                        gone(); return@synchronized null
                    }
                    val behind = behind()
                    var ready = missing - closed
                    val atOnce = ready.filter { it !in behind && (full[it]?.first ?: 0) <= now }.toSet()
                    if (!fits(a.againContent(message).toString().toByteArray().size * 3 / 2 + 2000)) ready = atOnce
                    if (ready.isEmpty()) { closed += missing; return@synchronized null }
                    if (atOnce.isNotEmpty() && !keptTurn(now)) return
                    Triple(message, ready, missing)
                } ?: continue
                try {
                    a.deliver(cid, message, a.againContent(message), ready to missing - ready)
                } catch (_: NoRoom) { } catch (_: LiChatException) { closed += missing }
                closed += synchronized(a.lock) { a.strings(message.optJSONObject("kein_platz")?.optJSONArray("an")) }
            }
        } finally { refusedTurn.set(false) }
    }

    /** Somebody in a group does not get it although the others do: one grey line, once. */
    internal fun sayRefused(cid: String, answer: JSONObject) = synchronized(a.lock) {
        val gone = a.strings(answer.optJSONArray("abgelehnt")).toSet()
        val chat = a.chat(cid)
        val roster = chat.getJSONObject("roster")
        val before = a.strings(chat.optJSONArray("abgewiesen"))
        val now = names(roster).filter { far(it) && roster.getJSONArray(it).length() > 0 && gone.containsAll(a.strings(roster.getJSONArray(it))) }.sorted()
        for (name in now.filter { it !in before }) {
            val text = notThere(a.display(name), name.substringAfter('@'))
            a.system(chat, text)
            a.aside.add(News(cid, News.Kind.System, text = text, received = System.currentTimeMillis() / 1000.0))
        }
        if (now != before) { chat.put("abgewiesen", JSONArray(now)); a.save() }
    }

    /** Nobody got it: that is said, the message stays „nicht gesendet“. */
    internal fun checkRefused(cid: String, answer: JSONObject) {
        val gone = a.strings(answer.optJSONArray("abgelehnt")).toSet()
        if (gone.isEmpty()) return
        val others = synchronized(a.lock) {
            val roster = a.chat(cid).getJSONObject("roster")
            names(roster).filter { it != a.username }.associateWith { a.strings(roster.optJSONArray(it)) }.filterValues { it.isNotEmpty() }
        }
        if (others.isNotEmpty() && others.values.all { gone.containsAll(it) }) throw LiChatException(refusedBy(a.display(others.keys.min())))
    }

    /** What another server did not take for thirty days is not there any more: „Nicht gesendet“. */
    internal fun giveUp() = synchronized(a.lock) {
        val limit = System.currentTimeMillis() / 1000 - GIVE_UP_S
        var changed = false
        for (cid in names(a.chats)) {
            val list = a.chat(cid).getJSONArray("messages")
            for (i in 0 until list.length()) {
                val m = list.getJSONObject(i)
                if (!waits(m) || m.optLong("gesendet", m.optLong("at")) >= limit) continue
                m.remove("fern_wartet"); m.remove("fern_server")
                if (!m.has("zugestellt") && !m.has("gelesen") && !m.optBoolean("zurueckgerufen")) m.put("status", "fehler")
                changed = true
            }
        }
        if (changed) a.save()
    }

    // ------------------------------------------------------------------------------------------ conversations

    internal fun wholeName(name: String) = if (far(name)) name else "$name@${a.addresses.home}"

    /** My list of devices as everybody can read it, whatever server they are on. */
    private fun onWire(devices: JSONObject): JSONObject {
        return JSONObject().apply { for (name in names(devices)) put(wholeName(name), JSONArray(a.strings(devices.getJSONArray(name)).map { it.substringBefore('@') })) }
    }

    private fun fromWire(devices: JSONObject): JSONObject {
        val out = JSONObject()
        for (name in names(devices)) {
            val address = name.substringAfter('@', "")
            val ids = devices.optJSONArray(name)
            if (address.isEmpty() || ids == null || !(0 until ids.length()).all { (ids.opt(it) as? String)?.let { id -> !far(id) } == true })
                return JSONObject()                       // fits nobody: not taken over
            val here = address == a.addresses.home
            out.put(if (here) name.substringBefore('@') else name, JSONArray(a.strings(ids).map { if (here) it else "$it@$address" }))
        }
        return out
    }

    private fun copy(o: JSONObject) = JSONObject(o.toString())

    /** Names inside a message, for a conversation with somebody elsewhere. */
    internal fun outward(cid: String, payload: JSONObject): JSONObject {
        if (!isFar(cid)) return payload
        if (payload.optString("t") == "roster") return copy(payload).put("devices", onWire(payload.getJSONObject("devices"))).apply {
            val told = keysOf(names(payload.getJSONObject("devices")))
            put("schluessel", told)
            a.chat(cid).put("schluessel_weiter", JSONArray(names(told).sorted()))
            put("ordnung", a.chat(cid).optString("ordnung").ifEmpty { a.addresses.home }) }
        if (payload.optString("t") == "umfrage_ende") return copy(payload).apply { put("stand", renamed(payload.getJSONObject("stand")) { wholeName(it) }) }
        val from = payload.optJSONObject("antwort")?.optString("from").orEmpty()
        return if (from.isEmpty()) payload else copy(payload).apply { getJSONObject("antwort").put("from", wholeName(from)) }
    }

    /** The votes that count at the end of a poll, by name (Umfrage.kt). */
    private fun renamed(stand: JSONObject, name: (String) -> String) = JSONObject().apply { for (n in names(stand)) put(name(n), stand.get(n)) }

    /** … and what came in, under the lock. */
    internal fun inward(cid: String, data: JSONObject, sender: String): JSONObject {
        val order = data.opt("ordnung") as? String
        val joining = order != null && a.chat(cid).has("ordnung_offen")          // nobody from elsewhere may be left in it
        if (!isFar(cid) && !(data.optString("t") == "roster" && joining)) return data
        if (data.optString("t") == "schluessel") toldKeys(cid, data, sender)
        if (data.optString("t") == "roster") {
            toldKeys(cid, data, sender)
            return copy(data).put("devices", data.optJSONObject("devices")?.let { fromWire(it) } ?: JSONObject())
        }
        if (data.optString("t") == "umfrage_ende") return data.optJSONObject("stand")?.let { stand -> copy(data).put("stand", renamed(stand) { it.removeSuffix("@" + a.addresses.home) }) } ?: data
        val from = data.optJSONObject("antwort")?.opt("from") as? String ?: return data
        return if (from.substringAfter('@', "") != a.addresses.home) data else copy(data).apply { getJSONObject("antwort").put("from", from.substringBefore('@')) }
    }

    private fun keysOf(people: Collection<String>) = JSONObject().apply {
        for (name in people) (if (name == a.username) mine?.optString("schluessel") else keys.opt(name) as? String)?.let { put(wholeName(name), it) }
    }

    /** Delivery keys of the others in a group, by whoever brought us together: only as long as they have not told me themselves. */
    private fun toldKeys(cid: String, data: JSONObject, sender: String) {
        val told = data.optJSONObject("schluessel") ?: return
        val members = a.members(cid).toSet()
        for (name in names(told)) (told.opt(name) as? String)?.let {
            if (name !in members || !far(name) || !KEY.matches(it)) return@let
            if (name == sender) keySaid(keys, heardKeys, name, it) else keyTold(keys, heardKeys, sender, name, it)
        }
    }

    /** Chat → what I told of the delivery keys although changes were missing here. */
    private val early = java.util.concurrent.ConcurrentHashMap<String, String>()

    /** I brought somebody in and learned another one's key only afterwards (two people were taken in at the same moment, by two others):
     *  those two cannot reach each other, so I tell. */
    private fun passOnKeys() {
        for (cid in synchronized(a.lock) { a.visibleChats().filter { a.addresses.open(it) && isFar(it) && System.currentTimeMillis() / 1000 - a.chat(it).optLong("gebracht") <= GIVE_UP_S } }) {
            val told = synchronized(a.lock) { a.chat(cid).optJSONArray("schluessel_weiter")?.let { a.strings(it).toSet() } }
            val now = synchronized(a.lock) { keysOf(a.members(cid)) }
            if (told != null && told.containsAll(names(now))) continue
            val sure = told == null || a.behind.mayTell(cid); val mark = names(now).sorted().joinToString(" ")
            if (!sure && early["$cid+"] == mark) continue
            if (told != null) a.groupMessage(cid, JSONObject().put("t", "schluessel").put("schluessel", now), null)
            if (!sure) { early["$cid+"] = mark; continue }
            synchronized(a.lock) { a.chat(cid).put("schluessel_weiter", JSONArray(names(now).sorted())); a.save() }
        }
    }

    /** With a list of devices that fits (under the lock): whose server keeps the order of changes. */
    internal fun takeOrder(cid: String, sender: String, key: ByteArray, order: Any?): List<News> {
        val chat = a.chat(cid)
        val inviter = chat.opt("ordnung_offen")
        if (inviter != null) {
            if (inviter != true && inviter != b64(key)) return emptyList()       // true: from 1.0.51
            chat.remove("ordnung_offen")
            if (chat.optString("ordnung").isEmpty() && order is String && ADDRESS.matches(order)) chat.put("ordnung", order)
        } else if (order != null && order != chat.optString("ordnung").ifEmpty { a.addresses.home.orEmpty() })
            "${a.display(sender)} wollte die Gruppe an einen anderen Server binden – nicht übernommen".let { text ->
                a.system(chat, text)                 // in the conversation: whoever is in it with them should know
                return listOf(News(cid, News.Kind.System, text = text, received = System.currentTimeMillis() / 1000.0))
            }
        return emptyList()
    }

    /** Before the first person from elsewhere comes into a group: everybody in it has the whole address there, and a LiChat that can write to
     *  other servers. Throws with the name of whoever has not. */
    internal fun allReady(cid: String) {
        a.addresses.takeNow(cid)
        val (short, people) = synchronized(a.lock) {
            a.device.withoutAddress(cid.unhex()).map { b64(it) }.toSet() to a.device.identities(cid.unhex()).groupBy({ it.user }, { b64(it.key) }) }
        for (name in people.keys.sorted()) {
            val listed = a.server.call("GET", "/v1/users/${URLEncoder.encode(name, "UTF-8")}").getJSONArray("devices")
            val ready = (0 until listed.length()).map { listed.getJSONObject(it) }.filter { it.optBoolean("verbund") }.map { b64(unb64(it.getString("identity"))) }.toSet()
            val late = people.getValue(name).count { it in short || it !in ready }
            if (late > 0) throw LiChatException(if (name == a.username) oneNotReady(null) else if (late < people.getValue(name).size) oneNotReady(a.display(name)) else notReady(a.display(name)))
        }
    }

    /** The core's invitation, with the names the packages were asked for where somebody is elsewhere. [people]: (name, package);
     *  [cid] null: a new conversation. */
    internal fun invite(cid: String?, people: List<Pair<String, ByteArray>>): Started {
        if (people.none { far(it.first) } && (cid == null || !isFar(cid))) return people.map { it.second }.let {
            if (cid == null) a.device.startConversation(it) else a.device.addMembers(cid.unhex(), it) }
        val asked = people.map { (name, packet) -> AskedPackage(wholeName(name), packet) }
        return if (cid == null) a.device.startConversationWithOthers(asked) else a.device.addOthers(cid.unhex(), asked)
    }

    /** The list of changes of this conversation, wherever it is kept. */
    internal fun order(cid: String, list: ByteArray, question: JSONObject, again: Boolean = false): JSONObject {
        val address = synchronized(a.lock) { a.chat(cid).optString("ordnung") }
        val end = "ordnung/${list.hex()}${if (again) "/nachholen" else ""}"
        return if (address.isEmpty() || address == a.addresses.home) a.server.call("POST", "/v1/$end", question)
            else a.server.call("POST", "/v1/fern/$end", question.put("adresse", address)).also { answer -> understood("@$address") {
                if (answer.opt("dran") != true && !(again && answer.get("aenderung") == JSONObject.NULL)) unb64(answer.get("aenderung") as String)
            } }
    }

    // ------------------------------------------------------------------------------------------ delivery keys

    /** After each fetch; most of it once my server is connected with others. */
    internal fun keep() {
        oldWaits()
        if (!connected || a.addresses.older) { sendKept(); sendRefused(); closeGaps(); return }          // a mailbox may have been full
        keepMyKey()
        tellMyKey()
        passOnKeys()
        sendKept()
        sendRefused()
        closeGaps()
        giveUp()
        a.requests.keep()
    }

    /** Key packages with my whole address, for people elsewhere. */
    internal fun keepSupply() {
        val home = a.addresses.home
        if (!connected || a.profiles.optString("vorrat_ganz") == home && a.profiles.optInt("ganz_kann") == ABLE) return
        val (packages, reserve) = synchronized(a.lock) { (a.device.keyPackagesForOthers(SUPPLY.toUInt()) to a.device.lastResortKeyPackageForOthers()).also { a.save() } }
        a.server.call("POST", "/v1/key-packages", JSONObject().put("key_packages", JSONArray(packages.map { b64(it) })).put("ersetzen", true).put("ganz", true))
        a.server.call("PUT", "/v1/key-packages/last-resort", JSONObject().put("key_package", b64(reserve)).put("ganz", true))
        synchronized(a.lock) { a.profiles.put("vorrat_ganz", home).put("ganz_kann", ABLE); a.save() }
    }

    private fun newKey() = JSONObject().put("schluessel", Account.random64()).put("seit", System.currentTimeMillis() / 1000)

    /** The server has my delivery key. Another device of mine was quicker: it tells me; if it never does, a new one. */
    private fun keepMyKey() {
        val now = System.currentTimeMillis()
        val (body, key) = synchronized(a.lock) {
            val waiting = a.profiles.optLong("zustellung_warten")
            var coming = a.profiles.optJSONObject("zustellung_neu")
            if (coming == null) {
                if (waiting > 0) { if (now - waiting * 1000 < ONE_DAY_MS) return }
                else if (mine != null && now - keyChecked < ONE_DAY_MS) return
                if (waiting > 0 || mine == null) coming = newKey().also { a.profiles.put("zustellung_neu", it); a.save() }      // kept first: the answer may get lost
            }
            val before = mine
            val key = coming ?: before!!
            JSONObject().put("schluessel", hashed(key.getString("schluessel"))).put("ersetzen", waiting > 0).apply {
                if (coming != null && before != null) put("statt", hashed(before.getString("schluessel"))) } to key
        }
        try { a.server.call("PUT", "/v1/zustellschluessel", body) } catch (e: LiChatException) {
            if (e.status != 409) throw e
            synchronized(a.lock) { a.profiles.remove("zustellung_neu"); a.profiles.put("zustellung_warten", now / 1000); a.save() }
            return
        }
        keyChecked = now
        synchronized(a.lock) {
            a.profiles.put("zustellung", key); a.profiles.remove("zustellung_warten")
            if (a.profiles.optJSONObject("zustellung_neu")?.optString("schluessel") == key.getString("schluessel")) a.profiles.remove("zustellung_neu")
            a.save()
        }
    }

    /** To my other devices, and to everybody elsewhere I write with: once, and again when it or the devices changed. Not to somebody I
     *  blocked – but a group we share goes on, and there everybody needs it. */
    private fun tellMyKey() {
        val (key, own, chats) = synchronized(a.lock) { Triple(mine ?: return, a.ownGroupId(), a.visibleChats().filter { a.addresses.open(it) && isFar(it) }) }
        for (cid in chats + listOfNotNull(own)) {
            fun mark() = synchronized(a.lock) {
                if (a.turnOf(cid) == null || a.targets(cid).isEmpty()) return@synchronized null
                val me = b64(a.device.identityKey())
                val people = a.device.identities(cid.unhex())
                val others = people.map { it.key }.filter { b64(it) != me }.map { it.hex() }.sorted()
                if (others.isEmpty() || cid != own && people.map { it.user }.toSet().size == 2 && people.any { a.blocked.has(it.user) }) null
                else a.sha256((key.getString("schluessel") + others.joinToString("")).toByteArray()).take(16).takeIf { it != a.chat(cid).optString("zustellung_gesagt") }
            }
            if (mark() == null) continue
            val sure = a.behind.mayTell(cid); val mark = mark() ?: continue
            if (!sure && early[cid] == mark) continue
            a.groupMessage(cid, copy(key).put("t", "zustellung"), null)
            if (sure) synchronized(a.lock) { a.chat(cid).put("zustellung_gesagt", mark); a.save() } else early[cid] = mark          // once more when nothing is missing
        }
    }

    /** For a new conversation with somebody elsewhere: so they can answer. */
    internal fun firstWord(): JSONObject? = mine?.let { copy(it).put("t", "zustellung") }

    /** Somebody's delivery key from themselves; in my devices' own group also mine, or one I got by a code (under the lock). */
    internal fun heard(sender: String, data: JSONObject) {
        val key = (data.opt("schluessel") as? String)?.takeIf { KEY.matches(it) } ?: return
        val name = if (data.has("name")) data.opt("name") as? String ?: return else sender
        if (sender == a.username && name == sender) {
            val at = (data.opt("seit") as? Number)?.toLong() ?: 0
            if (at >= (mine?.optLong("seit") ?: 0)) {
                a.profiles.put("zustellung", JSONObject().put("schluessel", key).put("seit", at))
                a.profiles.remove("zustellung_warten")
            }
        } else if ((sender == a.username || name == sender) && far(name)) keySaid(keys, heardKeys, name, key)          // the others only about themselves
    }

    /** Whoever has the old one can write to me for a few more days, then no longer – everybody I write with gets the new one. */
    internal fun newDeliveryKey() = synchronized(a.lock) { if (mine != null) { a.profiles.put("zustellung_neu", newKey()); a.save() } }

    /** In my own contact code: lets people on other servers write to me. Not in a contact passed on. */
    internal fun inLink(): String = if (connected) mine?.let { "&zustell=" + it.getString("schluessel") }.orEmpty() else ""

    /** By the code of somebody on another server → their name. */
    internal fun addContact(link: String, short: String, address: String, fp: String, seen: Boolean): String {
        val name = "$short@$address"
        if (!connected) throw LiChatException(elsewhereText(name))
        val key = Regex("[?&]zustell=([0-9a-f]{64})(&|$)").find(link.trim())?.groupValues?.get(1)
        if (Account.passedOn(link) || key == null) throw LiChatException(needCode(name))
        take(name, key) { a.addContact(name, fp, seen, null, Account.contactAccount(link)) }
        return name
    }

    /** By their request (Anfragen.kt): checked the same, but nobody saw their code. */
    internal fun addAsked(asked: Request) = take(asked.name, asked.key) { a.addContact(asked.name, asked.fp, false, "zur Anfrage", asked.konto) }

    internal fun take(name: String, key: String, add: () -> Unit) {
        val before = synchronized(a.lock) { (keys.opt(name) as? String).also { keys.put(name, key) } }
        try { add() } catch (e: Exception) {
            synchronized(a.lock) { if (before != null) keys.put(name, before) else keys.remove(name) }
            throw e
        }
        synchronized(a.lock) { if (heardKeys.has(name)) { heardKeys.remove(name); a.save() } }
        if (before != key) a.tellOwnDevices(JSONObject().put("t", "zustellung").put("name", name).put("schluessel", key))
    }
}
