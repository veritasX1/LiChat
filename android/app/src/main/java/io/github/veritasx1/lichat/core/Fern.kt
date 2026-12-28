package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import uniffi.lichat_core.AskedPackage
import uniffi.lichat_core.Started
import java.net.URLEncoder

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
private val ADDRESS = Regex("[a-z0-9-]{1,63}(\\.[a-z0-9-]{1,63})+(:[0-9]{1,5})?")
private const val MOST_KEPT = 1000                   // packets for people whose delivery key has not come yet
internal fun notReady(name: String) = "$name braucht erst ein neueres LiChat und muss es einmal öffnen. Danach geht es in einer Gruppe mit Personen auf anderen Servern."
/** Not all of their devices: one forgotten in a drawer would close the group for good – whoever it belongs to can take it out. */
internal fun oneNotReady(name: String?) = if (name == null) "Ein anderes Gerät von dir hat noch kein neueres LiChat. Öffne LiChat dort einmal, oder nimm es unter Einstellungen › Geräte heraus."
    else "Ein Gerät von $name hat noch kein neueres LiChat. $name kann LiChat dort einmal öffnen oder das Gerät unter Einstellungen › Geräte herausnehmen."
internal fun notThere(name: String, address: String) = "$name bekommt deine Nachrichten hier gerade nicht. Der Server $address nimmt sie nicht an."
internal fun notCheckedText(name: String, address: String) = "Die Geräte von $name lassen sich gerade nicht prüfen, der Server $address antwortet nicht. Du kannst hier schreiben, sobald er wieder da ist."
internal fun keyComes(name: String) = "Der Schlüssel von $name ist noch unterwegs. Versuch es gleich noch einmal."
internal fun needCode(name: String) = "Um „$name“ zu schreiben, brauchst du den Kontakt-Code dieser Person. Lass ihn dir zeigen oder schicken."
internal fun oldCode(name: String) = "Der Kontakt-Code von „$name“ gilt nicht mehr. Lass dir einen neuen geben."
internal fun refusedBy(name: String) = "„$name“ nimmt gerade keine Nachrichten von dir an. Lass dir den Kontakt-Code noch einmal geben."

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

    /** Whether one of my messages still waits for another server. */
    internal fun waits(message: JSONObject) = message.has("fern_wartet")

    // ------------------------------------------------------------------------------------------ asking and sending

    internal fun ask(what: String, name: String, more: JSONObject = JSONObject()): JSONObject {
        val key = keyOf(name) ?: throw synchronized(a.lock) {
            if (names(a.chats).any { a.chat(it).optJSONObject("roster")?.has(name) == true || a.turnOf(it) != null && name in a.members(it) }) LiChatException(keyComes(a.display(name))) else CodeNeeded(name) }
        return a.server.call("POST", "/v1/fern/$what", more.put("name", name).put("schluessel", key))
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

    /** Packets that waited for a delivery key, in order, as far as there is one now. */
    private fun sendKept() = synchronized(sending) {
        val limit = System.currentTimeMillis() / 1000 - GIVE_UP_S
        val entries = synchronized(a.lock) { a.profiles.optJSONArray("ohne_schluessel")?.let { l -> (0 until l.length()).map { l.getJSONObject(it) } } }.orEmpty()
        for (entry in entries) {
            if (synchronized(a.lock) { a.profiles.optJSONArray("ohne_schluessel")?.let { l -> (0 until l.length()).none { l.opt(it) === entry } } != false }) continue       // taken back meanwhile
            val (parts, noKey, _) = parts(splitFar(a.strings(entry.getJSONArray("to"))).second)
            val old = entry.getLong("seit") <= limit
            if (parts.length() == 0 && !old) continue
            if (parts.length() > 0 && entry.has("status")) synchronized(a.lock) { entry.put("teil", true); a.save() }       // some of their devices may have it from here on
            if (parts.length() > 0) try { a.server.call("POST", "/v1/messages", JSONObject().put("to", JSONArray()).put("blob", entry.getString("blob")).put("fern", parts)) }
                catch (e: LiChatException) { if (!refused(e)) return }          // with the next one, in the same order
            synchronized(a.lock) {
                entry.put("to", JSONArray(noKey))
                if (noKey.isEmpty() || old) a.profiles.getJSONArray("ohne_schluessel").let { l -> (0 until l.length()).firstOrNull { l.opt(it) === entry }?.let { l.remove(it) } }
                a.save()
            }
        }
    }

    /** A packet to these devices, wherever they are → the server's answer; "wartet" [address]: not there yet, my server keeps trying;
     *  "abgelehnt" [device]: their server does not take it from me. */
    internal fun post(to: List<String>, blob: String, status: String? = null): JSONObject {
        val (here, there) = splitFar(to)
        val body = JSONObject().put("to", JSONArray(here)).put("blob", blob)
        if (there.isEmpty()) return a.server.call("POST", "/v1/messages", body)
        sendKept()              // what waited for a key goes first
        val waiting = synchronized(a.lock) { a.profiles.optJSONArray("ohne_schluessel")?.let { l -> (0 until l.length()).flatMap { a.strings(l.getJSONObject(it).optJSONArray("to")) } } }.orEmpty().toSet()
        val (parts, noKey, nobody) = parts(there, waiting)
        val answer = if (here.isEmpty() && parts.length() == 0) JSONObject() else a.server.call("POST", "/v1/messages", body.put("fern", parts))
        if (noKey.isNotEmpty()) synchronized(a.lock) {
            val kept = a.profiles.optJSONArray("ohne_schluessel") ?: JSONArray().also { a.profiles.put("ohne_schluessel", it) }
            kept.put(JSONObject().put("to", JSONArray(noKey)).put("blob", blob).put("seit", System.currentTimeMillis() / 1000).apply { status?.let { put("status", it).put("teil", parts.length() > 0) } })
            while (kept.length() > MOST_KEPT) kept.remove(0)
            a.save()
        }
        return answer.put("abgelehnt", JSONArray(a.strings(answer.optJSONArray("abgelehnt")) + nobody))
            .put("wartet", JSONArray((a.strings(answer.optJSONArray("wartet")) + noKey.map { it.substringAfter('@') }).distinct().sorted()))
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
                m.remove("fern_wartet")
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
    internal fun inward(cid: String, data: JSONObject): JSONObject {
        val order = data.opt("ordnung") as? String
        val joining = order != null && a.chat(cid).has("ordnung_offen")          // nobody from elsewhere may be left in it
        if (!isFar(cid) && !(data.optString("t") == "roster" && joining)) return data
        if (data.optString("t") == "schluessel") toldKeys(cid, data)
        if (data.optString("t") == "roster") {
            toldKeys(cid, data)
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
    private fun toldKeys(cid: String, data: JSONObject) {
        val told = data.optJSONObject("schluessel") ?: return
        val members = a.members(cid).toSet()
        for (name in names(told)) (told.opt(name) as? String)?.let { if (name in members && far(name) && KEY.matches(it) && !keys.has(name)) keys.put(name, it) }
    }

    /** I brought somebody in and learned another one's key only afterwards (two people were taken in at the same moment, by two others):
     *  those two cannot reach each other, so I tell. */
    private fun passOnKeys() {
        for (cid in synchronized(a.lock) { a.visibleChats().filter { a.addresses.open(it) && isFar(it) && System.currentTimeMillis() / 1000 - a.chat(it).optLong("gebracht") <= GIVE_UP_S } }) {
            val told = synchronized(a.lock) { a.chat(cid).optJSONArray("schluessel_weiter")?.let { a.strings(it).toSet() } }
            val now = synchronized(a.lock) { keysOf(a.members(cid)) }
            if (told != null && told.containsAll(names(now))) continue
            if (told != null) a.groupMessage(cid, JSONObject().put("t", "schluessel").put("schluessel", now), null)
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

    /** After each fetch, once my server is connected with others. */
    internal fun keep() {
        if (!connected || a.addresses.older) return
        keepMyKey()
        tellMyKey()
        passOnKeys()
        sendKept()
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
            val mark = synchronized(a.lock) {
                if (a.turnOf(cid) == null || a.targets(cid).isEmpty()) return@synchronized null
                val me = b64(a.device.identityKey())
                val people = a.device.identities(cid.unhex())
                val others = people.map { it.key }.filter { b64(it) != me }.map { it.hex() }.sorted()
                if (others.isEmpty() || cid != own && people.map { it.user }.toSet().size == 2 && people.any { a.blocked.has(it.user) }) null
                else a.sha256((key.getString("schluessel") + others.joinToString("")).toByteArray()).take(16).takeIf { it != a.chat(cid).optString("zustellung_gesagt") }
            } ?: continue
            a.groupMessage(cid, copy(key).put("t", "zustellung"), null)
            synchronized(a.lock) { a.chat(cid).put("zustellung_gesagt", mark); a.save() }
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
        } else if ((sender == a.username || name == sender) && far(name)) keys.put(name, key)          // the others only about themselves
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
        if (before != key) a.tellOwnDevices(JSONObject().put("t", "zustellung").put("name", name).put("schluessel", key))
    }
}
