package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import uniffi.lichat_core.newRequestKey
import uniffi.lichat_core.openRequest
import java.util.concurrent.atomic.AtomicBoolean
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/*
 * The Fediverse (a18c028c, docs/FEDIVERSE-SCHNITTSTELLE.md). The twin of linux/lichat/fedi.py.
 *
 * These conversations are NOT end-to-end encrypted, and nothing here ever goes over from one net to the other:
 *   - a conversation belongs to one net for good; isFedi(cid) is the only place that decides
 *   - what an MLS group is needed for is refused in the core (lichatOnly), not just missing on the screen
 *   - a person is (adresse, wer), never the cid: two of my devices may have different ones for the same conversation
 *   - what came in is somebody else's text: every field is checked, whatever does not fit is dropped without a word
 */

const val FEDI_NET = "fediverse"
const val FEDI_TEXT_MAX = 5000
private const val TEXT_IN_MAX = 20_000
private const val SEALED_KEY = 1072
private val SIZES = setOf(1 shl 10, 1 shl 12, 1 shl 14, 1 shl 16, 1 shl 18)
private const val HINT_MAX = 200
private const val ALT_MAX = 1500
private const val URL_MAX = 2000
private const val ID_MAX = 500
private const val LINKS_MAX = 16
private const val REQUESTS_MAX = 50
private const val REQUEST_MESSAGES = 20
private const val EARLY_MAX = 200
private const val OWED_MAX = 500
private const val EDITS_KEPT = 20
private val ADDRESS = Regex("[a-z0-9_](?:[a-z0-9_.-]{0,62}[a-z0-9_])?@(?=.{3,253}$)[a-z0-9-]+(?:\\.[a-z0-9-]+)+")
private val MID = Regex("[0-9a-f]{16}")
internal val FEDI_OWN = setOf("fedi_an", "fedi_gesendet", "fedi_gespraech", "fedi_gelesen")
/** Never to a new device. */
internal val FEDI_HERE = listOf("fedi", "fedi_server", "fedi_schluessel", "fedi_offen", "fedi_frueh_stand", "fedi_frueh_geaendert")

const val ONLY_LICHAT = "Das gibt es nur in LiChat, nicht im Fediverse."
const val OTHER_ACCOUNT = "Hinter dieser Adresse steht jetzt ein anderer Account."
const val ACCOUNT_GONE = "Diesen Account gibt es nicht mehr."
private val REASONS = mapOf(
    "bruecke_aus" to "Dein Server ist nicht mit dem Fediverse verbunden.",
    "nicht_an" to "Das Fediverse ist bei dir ausgeschaltet.",
    "ungueltig" to "Das ist keine Fediverse-Adresse. Sie sieht so aus: max@b.example",
    "eigener_server" to "Diese Person ist auf deinem eigenen Server. Schreib ihr mit LiChat.",
    "unbekannt" to "Diese Person gibt es dort nicht.",
    "server_gesperrt" to "Dein Server lässt keine Verbindung zu diesem Server zu.",
    "selbst_gesperrt" to "Du hast diese Person oder ihren Server blockiert.",
    "nicht_erreichbar" to "Der andere Server ist nicht erreichbar.",
    "unverstaendlich" to "Der andere Server hat unverständlich geantwortet.",
    "neues_konto" to OTHER_ACCOUNT,
    "zu_lang" to "Fediverse-Nachrichten dürfen höchstens $FEDI_TEXT_MAX Zeichen lang sein.",
    "zu_viele" to "Das waren gerade sehr viele. LiChat wartet einen Moment.",
    "abgelehnt" to "Der andere Server hat die Nachricht abgelehnt.",
    "neustart" to "Dein Server wurde neu gestartet, bevor die Nachricht ankam.",
    "abgeschaltet" to "Das Fediverse wurde ausgeschaltet, bevor die Nachricht ankam.")

fun fediWhy(reason: String) = REASONS[reason] ?: "Die Nachricht ließ sich nicht zustellen."

/** By the id alone: also for one that is not here (any more). */
fun isFediId(cid: String?) = cid != null && cid.startsWith("fedi:")

/** What an MLS group is needed for, or what the Fediverse does not have (section 7): refused before anything changes. */
internal fun lichatOnly(vararg cids: String) { if (cids.any { isFediId(it) }) throw LiChatException(ONLY_LICHAT) }

/** „ @Max@B.example “ → „max@b.example“, or null. */
fun fediAddress(typed: String): String? = typed.trim().lowercase().removePrefix("@").takeIf { ADDRESS.matches(it) }

private fun sha(text: String) = java.security.MessageDigest.getInstance("SHA-256").digest(text.toByteArray()).hex()
/** The mid of something received: the same on all my devices. */
internal fun fediMid(who: String, there: String) = sha("$who\n$there").take(16)
private fun nowS() = System.currentTimeMillis() / 1000
private fun String.cut(n: Int) = if (codePointCount(0, length) > n) substring(0, offsetByCodePoints(0, n)) else this

/** An https address without anything that could look like something else. */
private fun web(value: Any?, limit: Int): Boolean {
    if (value !is String || value.codePointCount(0, value.length) > limit || value.codePoints().anyMatch { it == ' '.code || oddSign(it) }) return false
    return Regex("https://[^/@\\\\]+(?:/.*)?").matches(value)
}

/** Where a link leads, to be shown with it. */
fun fediServer(url: String) = url.split("/")[2]

data class FediPerson(val address: String, val who: String, val name: String = "")
data class FediLink(val kind: String, val url: String, val alt: String)

fun fediLinks(message: JSONObject): List<FediLink> = message.optJSONArray("anhaenge").let { a -> (0 until (a?.length() ?: 0)).mapNotNull { a!!.optJSONObject(it) } }
    .map { FediLink(it.optString("art"), it.optString("url"), it.optString("alt")) }

class Fediverse internal constructor(private val a: Account) {
    private class Odd : Exception()
    /** Asked once after the start, and again when another device of mine says so. */
    @Volatile private var checked = false
    private val telling = AtomicBoolean()

    private fun text(data: JSONObject, key: String) = data.opt(key) as? String ?: throw Odd()
    private fun list(key: String): List<JSONObject> = a.profiles.optJSONArray(key)?.let { l -> (0 until l.length()).map { l.getJSONObject(it) } }.orEmpty()
    private fun keep(key: String, all: List<JSONObject>) { a.profiles.put(key, JSONArray(all)) }
    private fun messages(chat: JSONObject) = chat.getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }

    // ------------------------------------------------------------------------------------------ what is

    /** Does this conversation belong to the Fediverse? By its id and its field: both are set together and never change. */
    fun isFedi(cid: String?) = cid != null && isFediId(cid) && a.chats.optJSONObject(cid)?.optString("netz") == FEDI_NET

    /** My server has the bridge. */
    val possible: Boolean get() = a.profiles.optBoolean("fedi_server")
    private val state: JSONObject get() = a.profiles.optJSONObject("fedi") ?: JSONObject()
    val on: Boolean get() = state.optBoolean("an")
    /** Mine is on, and this device is signed up. */
    val ready: Boolean get() = possible && on && state.optBoolean("geraet")
    val address: String get() = state.optString("adresse")
    val name: String get() = state.optString("name")
    /** People and whole servers. */
    /** Switched off, but my server keeps the profile. */
    val paused: Boolean get() = state.optBoolean("pause")
    val blocked: List<String> get() = a.strings(state.optJSONArray("gesperrt"))

    private fun chats(): List<Pair<String, JSONObject>> = a.chats.keys().asSequence().toList().filter { isFedi(it) }.map { it to a.chat(it) }

    private fun call(method: String, path: String, body: JSONObject? = null): JSONObject = try { a.server.call(method, "/v1/fediverse$path", body) }
        catch (e: LiChatException) {
            if (e.reason.isEmpty()) throw e
            throw LiChatException(fediWhy(e.reason), status = e.status).also { it.reason = e.reason; it.wait = e.wait }
        }

    private fun heard(answer: JSONObject) = synchronized(a.lock) {
        val before = a.profiles.optJSONObject("fedi")?.toString()
        val now = JSONObject().put("an", answer.opt("an") == true).put("adresse", answer.opt("adresse") as? String ?: "").put("name", shownName(answer.opt("name") as? String ?: ""))
            .put("pause", answer.opt("pause") == true).put("geraet", answer.opt("geraet") == true).put("gesperrt", JSONArray(a.strings(answer.optJSONArray("gesperrt"))))
        a.profiles.put("fedi", now)
        if (now.toString() != before) a.aside.add(News(null, News.Kind.Settings))         // the screen looks anew
        a.save()
    }

    /** This device's own key, made once and kept: something may still be waiting for it. */
    private fun key(): String = synchronized(a.lock) {
        (a.profiles.optJSONObject("fedi_schluessel") ?: newRequestKey().let { JSONObject().put("privat", b64(it.privateKey)).put("oeffentlich", b64(it.publicKey)) }
            .also { a.profiles.put("fedi_schluessel", it); a.save() }).getString("oeffentlich")         // kept before the server hears of it
    }

    // ------------------------------------------------------------------------------------------ on and off

    /** Switches it on, or changes the name everybody can see. */
    fun turnOn(name: String) {
        val shown = shownName(name)
        if (shown.isEmpty()) throw LiChatException("Gib einen Namen ein. Er wird öffentlich.")
        val was = on
        heard(call("PUT", "", JSONObject().put("name", shown).put("schluessel", key())))
        checked = true
        if (!was) tell(JSONObject().put("t", "fedi_an").put("an", true))
    }

    /** A pause: nobody finds me there, nothing comes in. On again, whoever knew me still reaches me. */
    fun turnOff() = off("")

    /** For good: the other servers are asked to delete my profile, and mostly never take this address again. */
    fun leave() = off("/profil")

    private fun off(path: String) {
        heard(call("DELETE", path))
        tell(JSONObject().put("t", "fedi_an").put("an", false))
    }

    /** After each fetch: this device signs itself up once the bridge is on, what is owed goes out. */
    internal fun keep() {
        if (possible && !checked) {
            try {
                var state = call("GET", "")
                if (state.opt("an") == true && state.opt("geraet") != true) state = call("PUT", "/geraet", JSONObject().put("schluessel", key()))
                heard(state)
            } catch (e: LiChatException) {
                if (!refused(e)) throw e
                if (e.reason in setOf("bruecke_aus", "nicht_an")) heard(JSONObject().put("an", false))
            }
            checked = true
        }
        tellOut()
        val now = nowS()
        if (synchronized(a.lock) { chats().any { (_, chat) -> messages(chat).any { it.optLong("warten_bis") in 1..now } } }) resend()
    }

    /** [whom]: „max@b.example“, or „b.example“ for everybody there; [who]: their account, so another name does not help. They are not told. */
    fun block(whom: String, on: Boolean = true, who: String? = null) {
        val clean = whom.trim().lowercase().trimStart('@')
        heard(call("POST", "/sperren", JSONObject().put("adresse", clean).put("an", on).apply { if (who != null && '@' in clean) put("wer", who) }))
        if (on) synchronized(a.lock) { chats().filter { (_, c) -> c.optBoolean("anfrage") && isBlocked(c.getString("adresse"), c.getString("wer")) } }.forEach { decline(it.first) }
    }

    /** The person, or a server: the one in the address and the one the account is on can be two (max@example.org on social.example.org). */
    fun isBlocked(address: String, who: String): Boolean {
        val hosts = setOf(address.substringAfter('@'), fediServer(who).substringBefore(':').lowercase())
        return blocked.any { b -> b == address || '@' !in b && hosts.any { it == b || it.endsWith(".$b") } }
    }

    // ------------------------------------------------------------------------------------------ people and conversations

    /** The cid of the conversation with this person, or null. Never by the address alone. */
    fun find(address: String, who: String): String? = chats().firstOrNull { (_, c) -> c.optString("adresse") == address && c.optString("wer") == who }?.first

    /** The person behind an address. Their server learns that somebody here asks, not who. */
    fun search(typed: String): FediPerson {
        val address = fediAddress(typed) ?: throw LiChatException(fediWhy("ungueltig"))
        val answer = call("POST", "/suchen", JSONObject().put("adresse", address))
        return try { person(answer).copy(name = shownName(answer.opt("name") as? String ?: "")) } catch (_: Odd) { throw LiChatException(fediWhy("unverstaendlich")) }
    }

    /** The conversation with somebody [search] found; a request of theirs is accepted by that. */
    fun start(person: FediPerson): String {
        val (cid, asked) = synchronized(a.lock) {
            val cid = open(person.address, person.who, person.name)
            (cid to (a.chat(cid).remove("anfrage") != null)).also { a.save() }
        }
        if (asked) say(a.chat(cid), "angenommen")
        return cid
    }

    /** The conversation with this person, made if there is none (under the lock). Whoever was behind the address before is not. */
    private fun open(address: String, who: String, name: String?): String {
        val cid = find(address, who) ?: run {
            for ((_, chat) in chats()) if (chat.optString("adresse") == address && !chat.optBoolean("weg")) over(chat, OTHER_ACCOUNT)
            val plain = "fedi:$address"
            (if (a.chats.has(plain)) plain + "#" + sha(who).take(8) else plain).also {
                a.chats.put(it, JSONObject().put("netz", FEDI_NET).put("adresse", address).put("wer", who).put("title", "").put("roster", JSONObject()).put("removed", FEDI_NET)
                    .put("messages", JSONArray()))
            }
        }
        val chat = a.chat(cid)
        if (chat.has("geloescht")) {               // as in LiChat: what was there stays in „Zuletzt gelöscht“
            val since = chat.optLong("geloescht").takeIf { it > 1 } ?: nowS()
            for (m in messages(chat)) if (!m.has("geloescht")) m.put("geloescht", since)
            chat.remove("geloescht")
        }
        shownName(name.orEmpty()).takeIf { it.isNotEmpty() }?.let { chat.put("title", it) }
        return cid
    }

    private fun over(chat: JSONObject, line: String) { chat.put("weg", true); a.system(chat, line) }

    /** Who wrote to me for the first time, the newest first: the cids. Name and whole address are shown, no text. */
    val requests: List<String> get() = if (ready) asking() else emptyList()          // kept while it is off

    private fun asking(): List<String> = synchronized(a.lock) {
        chats().filter { (_, c) -> c.optBoolean("anfrage") && !c.has("geloescht") }.sortedByDescending { (_, c) -> messages(c).lastOrNull()?.optLong("at") ?: 0 }.map { it.first }
    }

    fun accept(cid: String) {
        synchronized(a.lock) { a.chat(cid).remove("anfrage"); a.save() }
        say(a.chat(cid), "angenommen")
    }

    /** The request goes, with everything in it. They hear nothing. */
    fun decline(cid: String) {
        val chat = synchronized(a.lock) {
            val chat = a.chats.optJSONObject(cid)?.takeIf { isFedi(cid) && it.optBoolean("anfrage") } ?: return
            a.chats.remove(cid); a.save()
            chat
        }
        say(chat, "abgelehnt")
    }

    internal fun deleted(cid: String) = say(a.chat(cid), "geloescht")

    private fun say(chat: JSONObject, state: String) =
        tell(JSONObject().put("t", "fedi_gespraech").put("adresse", chat.getString("adresse")).put("wer", chat.getString("wer")).put("stand", state))

    /** A setting of a conversation, for my other devices: only how far I read – and the cid may be another one there. */
    internal fun setting(content: JSONObject) {
        val mid = content.opt("value") as? String ?: return
        if (content.optString("key") != "gelesen_mid" || mid.isEmpty()) return
        val chat = a.chats.optJSONObject(content.optString("chat")) ?: return
        tell(JSONObject().put("t", "fedi_gelesen").put("adresse", chat.getString("adresse")).put("wer", chat.getString("wer")).put("mid", mid))
    }

    // ------------------------------------------------------------------------------------------ writing

    fun canWrite(cid: String): Boolean {
        val chat = a.chats.optJSONObject(cid) ?: return false
        return isFedi(cid) && ready && !chat.optBoolean("weg") && !chat.optBoolean("anfrage") && !isBlocked(chat.getString("adresse"), chat.getString("wer"))
    }

    /** Why nothing can be written here, or null: a sentence for the place where the input would be. */
    fun whyNot(cid: String): String? {
        if (canWrite(cid)) return null
        val chat = a.chats.optJSONObject(cid) ?: return null
        return when {
            chat.optBoolean("weg") -> "In dieses Gespräch lässt sich nicht mehr schreiben."
            ready -> fediWhy("selbst_gesperrt")
            possible -> "Das Fediverse ist bei dir ausgeschaltet. Dieses Gespräch bleibt lesbar."
            else -> "Dein Server ist nicht mit dem Fediverse verbunden. Dieses Gespräch bleibt lesbar."
        }
    }

    /** Into the Fediverse, readable by the servers. Never called for a LiChat conversation: it refuses one. */
    fun send(cid: String, text: String, begun: String? = null, defer: Boolean = false, changed: () -> Unit = a.onChange): JSONObject? {
        val clean = text.trim()
        if (!isFedi(cid)) throw LiChatException("Das ist kein Fediverse-Gespräch.")
        if (clean.isEmpty()) throw LiChatException("Leere Nachricht")
        if (clean.codePointCount(0, clean.length) > FEDI_TEXT_MAX) throw LiChatException(fediWhy("zu_lang"))
        val mid = synchronized(a.lock) {
            val chat = a.chat(cid)
            if (!canWrite(cid)) throw LiChatException(if (chat.optBoolean("weg")) OTHER_ACCOUNT else if (chat.optBoolean("anfrage")) "Nimm zuerst die Anfrage an."
                else if (ready) fediWhy("selbst_gesperrt") else fediWhy("nicht_an"))
            val message = JSONObject().put("mid", a.newMid()).put("from", a.username).put("at", nowS()).put("text", clean).put("netz", FEDI_NET).put("status", "wartet")
            a.keepNew(cid, message) { a.draftSent(cid, clean, begun, null) }
            message.getString("mid")
        }
        changed()
        return if (defer) a.findMessage(cid, mid) else post(cid, mid)
    }
    internal fun sendQueued(cid: String, mid: String): JSONObject? = post(cid, mid)

    /** Theirs count from when they came in (da_um): their clock is not mine. */
    private fun outAt(m: JSONObject) = m.optLong("da_um").takeIf { it > 0 } ?: maxOf(m.optLong("at"), m.optLong("raus_um"))

    /** Over there everything without this is a conversation of its own: always the last message that is there, whoever wrote it.
     *  Settled when it leaves: what waited for a connection counts from then on (raus_um), or the thread forks over there. */
    internal fun refer(chat: JSONObject, message: JSONObject) {
        message.remove("antwort_auf"); message.remove("antwort_mid")
        val last = messages(chat).filter { !it.optBoolean("system") && !it.optBoolean("zurueckgerufen") && it !== message &&
            (it.optString("fedi_id").isNotEmpty() || it.optString("status") in setOf("gesendet", "zugestellt")) }
            .reduceOrNull { a, b -> if (outAt(b) >= outAt(a)) b else a } ?: return           // in the same second: the one that came later
        if (last.optString("fedi_id").isNotEmpty()) message.put("antwort_auf", last.getString("fedi_id")) else message.put("antwort_mid", last.getString("mid"))
    }

    private fun mine(cid: String, mid: String) = a.findMessage(cid, mid)?.takeIf { it.optString("from") == a.username && isFedi(cid) } ?: throw LiChatException("Nachricht nicht gefunden")

    /** One message to my server; the same mid twice is sent once. → the message as it stands now. */
    private fun post(cid: String, mid: String): JSONObject? {
        val body = synchronized(a.lock) {
            val message = mine(cid, mid)
            val chat = a.chat(cid)
            refer(chat, message)
            JSONObject().put("adresse", chat.getString("adresse")).put("wer", chat.getString("wer")).put("id", mid).put("text", message.getString("text"))
                .apply { for (k in listOf("antwort_auf", "antwort_mid")) message.optString(k).takeIf { it.isNotEmpty() }?.let { put(k, it) } }
        }
        try { call("POST", "/senden", body) }
        catch (e: Exception) {
            val reason = (e as? LiChatException)?.reason.orEmpty()
            synchronized(a.lock) {
                a.chats.optJSONObject(cid)?.let { a.findMessage(cid, mid) }?.takeIf { it.optString("status") == "wartet" }?.let { message ->       // its note may have been quicker
                    message.put("status", "fehler").remove("warten_bis")
                    if (reason == "zu_viele") message.put("warten_bis", nowS() + (e as LiChatException).wait)
                    else if (reason.isNotEmpty()) message.put("gescheitert", reason)
                    if (reason == "neues_konto" && !a.chat(cid).optBoolean("weg")) over(a.chat(cid), OTHER_ACCOUNT)
                    a.save()
                }
            }
            if (reason in setOf("nicht_an", "bruecke_aus")) checked = false
            throw (e as? LiChatException) ?: LiChatException("Nicht gesendet")
        }
        val message = synchronized(a.lock) {
            val message = a.chats.optJSONObject(cid)?.let { a.findMessage(cid, mid) } ?: return null
            if (message.optString("status") == "wartet") message.put("status", "gesendet").put("status_um", nowS())
            message.remove("warten_bis")
            nowS().let { if (it > message.optLong("at")) message.put("raus_um", it) }
            oweSent(cid, message)
            a.save()
            message
        }
        tellOut()
        return message
    }

    /** „Erneut senden“. What the bridge had given up goes out as a new message; what never got to my server keeps its mid. */
    fun retry(cid: String, mid: String, changed: () -> Unit = a.onChange): JSONObject? {
        val now = synchronized(a.lock) {
            val message = mine(cid, mid)
            val chat = a.chat(cid)
            if (message.optString("status") != "fehler" || !a.mayLeave(cid, message)) return null
            if (!canWrite(cid)) throw LiChatException(if (chat.optBoolean("weg")) OTHER_ACCOUNT else if (ready) fediWhy("selbst_gesperrt") else fediWhy("nicht_an"))
            if (message.remove("gescheitert") != null) {
                val new = a.newMid()
                if (chat.optString("gelesen_mid") == mid) chat.put("gelesen_mid", new)
                if (!message.has("fedi_ersetzt")) message.put("fedi_ersetzt", mid)          // the first one: my other devices know that, if any
                message.put("mid", new).put("at", nowS()).remove("fedi_gesagt")
                a.toEnd(cid, message)
            }
            message.remove(MISSED)
            message.put("status", "wartet").remove("warten_bis")
            a.save()
            message.getString("mid")
        }
        changed()
        return post(cid, now)
    }

    internal fun failed(now: Long) = synchronized(a.lock) {
        chats().filter { canWrite(it.first) }.flatMap { (cid, chat) -> messages(chat).filter { m ->
            m.optString("status") == "fehler" && !m.has("gescheitert") && !m.has(MISSED) && a.mayLeave(cid, m) && m.optLong("warten_bis") <= now && now - m.optLong("at") <= RESEND_S
        }.map { cid to it } }.sortedBy { it.second.optLong("at") }
    }

    /** By itself, once there is a connection: only what never got to my server. What failed over there waits for the person. */
    fun resend(now: Long = nowS(), changed: () -> Unit = a.onChange): Int {
        var sent = 0
        for ((cid, message) in failed(now)) try { if (retry(cid, message.getString("mid"), changed) != null) sent++ } catch (e: LiChatException) {
            if (e.reason.isEmpty() || e.reason == "zu_viele") break                 // no connection, or enough for now: the others would only say the same
        }
        return sent
    }

    // ------------------------------------------------------------------------------------------ my other devices

    /** My other devices get what I wrote, once it is out (under the lock). */
    private fun oweSent(cid: String, message: JSONObject) {
        if (message.optBoolean("fedi_gesagt")) return
        val chat = a.chat(cid)
        message.put("fedi_gesagt", true)
        owe(JSONObject().put("t", "fedi_gesendet").put("adresse", chat.getString("adresse")).put("wer", chat.getString("wer")).put("name", chat.optString("title"))
            .put("mid", message.getString("mid")).put("at", message.getLong("at")).put("text", message.getString("text"))
            .apply { for (k in listOf("antwort_auf", "antwort_mid")) message.optString(k).takeIf { it.isNotEmpty() }?.let { put(k, it) }
                (message.remove("fedi_ersetzt") as? String)?.let { put("ersetzt", it) } })
    }

    private fun owe(payload: JSONObject) {
        if (a.ownGroupId() == null && !a.own.unclear()) return
        var owed = list("fedi_offen")
        fun same(p: JSONObject) = listOf("t", "adresse", "wer").all { p.optString(it) == payload.optString(it) }
        if (payload.getString("t") == "fedi_gelesen") owed = owed.filter { !same(it) }        // only the last one counts
        keep("fedi_offen", (owed + payload).takeLast(OWED_MAX))
    }

    private fun tell(payload: JSONObject) {
        synchronized(a.lock) { owe(payload); a.save() }
        tellOut()
    }

    /** In their order; what does not get out stays for the next fetch. */
    private fun tellOut() {
        if (synchronized(a.lock) { list("fedi_offen") }.isEmpty() || !telling.compareAndSet(false, true)) return
        try {
            while (true) {
                val next = synchronized(a.lock) { list("fedi_offen").firstOrNull() } ?: return
                try { a.tellOwnDevices(JSONObject(next.toString())) } catch (_: LiChatException) { return }
                synchronized(a.lock) { keep("fedi_offen", list("fedi_offen").filter { it !== next }); a.save() }
            }
        } finally { telling.set(false) }
    }

    /** From another device of mine (under the lock). */
    internal fun heardOwn(data: JSONObject): List<News> = try { own(data) } catch (_: Odd) { emptyList() }

    private fun own(data: JSONObject): List<News> {
        val look = listOf(News(null, News.Kind.Settings))
        val kind = data.getString("t")
        if (kind == "fedi_an") {
            checked = false
            if (data.opt("an") == false) a.profiles.put("fedi", JSONObject().put("an", false))
            return look
        }
        val (address, who) = person(data)
        val known = find(address, who)
        if (kind == "fedi_gesendet") {
            val mid = text(data, "mid")
            if (!MID.matches(mid) || known != null && a.findMessage(known, mid) != null) return emptyList()
            val message = JSONObject().put("mid", mid).put("from", a.username).put("at", time(data)).put("text", text(data, "text").cut(TEXT_IN_MAX)).put("netz", FEDI_NET)
                .put("status", "gesendet").put("fedi_gesagt", true)
            (data.opt("antwort_auf") as? String)?.let { message.put("antwort_auf", it.cut(ID_MAX)) }
            (data.opt("antwort_mid") as? String)?.takeIf { MID.matches(it) }?.let { message.put("antwort_mid", it) }
            val cid = open(address, who, data.opt("name") as? String)
            a.chat(cid).remove("anfrage")                  // I wrote to them
            // „Erneut senden“ over there: it failed under another mid
            (data.opt("ersetzt") as? String)?.takeIf { MID.matches(it) }?.let { a.findMessage(cid, it) }?.takeIf { it.optString("from") == a.username && it.optString("status") != "zugestellt" }?.let { old ->
                a.chat(cid).put("messages", JSONArray(messages(a.chat(cid)).filter { it !== old }))
                if (a.chat(cid).optString("gelesen_mid") == old.getString("mid")) a.chat(cid).put("gelesen_mid", mid)          // else everything would be unread again
            }
            a.chat(cid).getJSONArray("messages").put(message)
            val (mine, rest) = list("fedi_frueh_stand").partition { it.optString("id") == mid }
            mine.forEach { stands(message, it) }
            keep("fedi_frueh_stand", rest)
            return listOf(News(cid, News.Kind.Text, a.username, message.getString("text"), message.getLong("at")))
        }
        val chat = a.chat(known ?: return emptyList())
        if (kind == "fedi_gespraech") when (data.optString("stand")) {
            "angenommen" -> chat.remove("anfrage")
            "abgelehnt" -> if (chat.optBoolean("anfrage")) a.chats.remove(known)
            "geloescht" -> if (!chat.has("geloescht")) chat.put("geloescht", nowS())
        } else if (kind == "fedi_gelesen" && MID.matches(text(data, "mid"))) {
            chat.put("gelesen_mid", text(data, "mid")).remove("gelesen_hier")
            a.readIndex(chat)
        }
        return look
    }

    // ------------------------------------------------------------------------------------------ the mailbox

    /** One entry „art: fediverse“ → news (under the lock). Never throws: what cannot be opened or does not fit is dropped (section 4). */
    internal fun packet(blob: ByteArray): List<News> = try {
        val key = a.profiles.optJSONObject("fedi_schluessel")
        if (key == null || blob.size - SEALED_KEY - 28 !in SIZES) emptyList() else {
            val secret = openRequest(unb64(key.getString("privat")), "fediverse/" + a.deviceId, blob.copyOf(SEALED_KEY))
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(secret, "AES"), GCMParameterSpec(128, blob, SEALED_KEY, 12))
            cipher.updateAAD("LiChat-Fediverse-1".toByteArray())
            val plain = cipher.doFinal(blob, SEALED_KEY + 12, blob.size - SEALED_KEY - 12)
            val size = java.nio.ByteBuffer.wrap(plain).int
            if (size < 0 || size > plain.size - 4) emptyList() else {
                take(cleaned(JSONObject(String(plain, 4, size))) as JSONObject)
            }
        }
    } catch (_: Exception) { emptyList() }            // whatever one packet does, the mailbox goes on

    internal fun take(data: JSONObject): List<News> = try {
        when (data.opt("t")) {
            "nachricht" -> message(data)
            "geaendert" -> changed(data)
            "geloescht" -> deleted(data)
            "konto_weg" -> gone(data)
            "zustellung" -> note(data)
            else -> emptyList()
        }
    } catch (_: Odd) { emptyList() }

    private fun person(data: JSONObject): FediPerson {
        val address = text(data, "adresse"); val who = text(data, "wer")
        if (!ADDRESS.matches(address) || !web(who, ID_MAX)) throw Odd()
        return FediPerson(address, who)
    }

    private fun time(data: JSONObject): Long {
        val at = data.opt("at")
        if (at !is Int && at !is Long || (at as Number).toLong() !in 0 until (1L shl 33)) throw Odd()
        return at.toLong()
    }

    private fun there(data: JSONObject) = text(data, "id").also { if (it.isEmpty() || it.codePointCount(0, it.length) > ID_MAX) throw Odd() }

    /** What a message says, into [to]: text, hinweis?, anhaenge?, gekuerzt? */
    private fun content(data: JSONObject, to: JSONObject): JSONObject {
        val text = text(data, "text")
        to.put("text", text.cut(TEXT_IN_MAX))
        if (data.opt("gekuerzt") == true || to.getString("text").length < text.length) to.put("gekuerzt", true)
        (data.opt("hinweis") as? String)?.takeIf { it.isNotBlank() }?.let { hint ->
            to.put("hinweis", buildString { hint.codePoints().forEach { if (oddSign(it)) append(' ') else appendCodePoint(it) } }.trim().split(Regex("\\s+")).joinToString(" ").cut(HINT_MAX)
                .ifEmpty { "Inhaltswarnung" })
        }
        val given = data.optJSONArray("anhaenge") ?: return to
        val links = (0 until minOf(given.length(), LINKS_MAX)).mapNotNull { given.optJSONObject(it) }.filter { web(it.opt("url"), URL_MAX) }.map {
            JSONObject().put("art", (it.opt("art") as? String)?.takeIf { k -> k in setOf("bild", "video", "ton") } ?: "datei").put("url", it.getString("url"))
                .put("alt", (it.opt("alt") as? String).orEmpty().cut(ALT_MAX))
        }
        if (links.isNotEmpty()) to.put("anhaenge", JSONArray(links))
        return to
    }

    private fun message(data: JSONObject): List<News> {
        val (address, who) = person(data)
        val there = there(data)
        if (isBlocked(address, who)) return emptyList()
        val message = content(data, JSONObject().put("mid", fediMid(who, there)).put("from", "fedi:$address").put("at", time(data)).put("da_um", nowS()).put("fedi_id", there).put("netz", FEDI_NET))
        val known = find(address, who)
        if (known != null && (a.chat(known).optBoolean("weg") || a.findMessage(known, message.getString("mid")) != null)) return emptyList()
        val asks = known == null || a.chat(known).has("geloescht") || a.chat(known).optBoolean("anfrage")
        val cid = open(address, who, data.opt("name") as? String)
        val chat = a.chat(cid)
        quoted(chat, data)?.let { message.put("antwort", it) }
        val (mine, rest) = list("fedi_frueh_geaendert").partition { it.optString("wer") == who && it.optString("id") == there }
        if (mine.isNotEmpty()) {
            keep("fedi_frueh_geaendert", rest)
            mine.sortedBy { it.getLong("at") }.forEach { edit(message, it) }
        }
        chat.getJSONArray("messages").put(message)
        if (!asks) return listOf(News(cid, News.Kind.Text, message.getString("from"), describe(message), message.getLong("at")))
        chat.put("anfrage", true)
        val here = messages(chat).filter { !it.has("geloescht") && !it.optBoolean("system") }
        val old = here.dropLast(REQUEST_MESSAGES)
        if (old.isNotEmpty()) chat.put("messages", JSONArray(messages(chat).filter { m -> old.none { it === m } }))
        asking().drop(REQUESTS_MAX).forEach { a.chats.remove(it) }
        return if (here.size == 1 && a.chats.has(cid)) listOf(News(cid, News.Kind.Asked)) else emptyList()
    }

    /** What this answers, as LiChat shows it – only a message that is here, and not the one right before it: over there nearly every message answers one. */
    private fun quoted(chat: JSONObject, data: JSONObject): JSONObject? {
        val before = messages(chat).lastOrNull { !it.optBoolean("system") && !it.has("geloescht") }
        for ((field, value) in listOf("mid" to data.opt("antwort_mid"), "fedi_id" to data.opt("antwort_auf"))) {
            if (value !is String || value.isEmpty()) continue
            val told = messages(chat).firstOrNull { it.optString(field) == value } ?: continue
            if (told !== before && !told.optBoolean("zurueckgerufen") && !told.has("geloescht")) return JSONObject().put("mid", told.getString("mid")).put("from", told.getString("from"))
                .put("text", told.optString("hinweis").ifEmpty { told.optString("text") }.cut(120))
        }
        return null
    }

    /** The conversation and the message this is about, if the same person wrote it. */
    private fun theirs(data: JSONObject): Pair<String, JSONObject>? {
        val (address, who) = person(data)
        val cid = find(address, who) ?: return null
        val there = there(data)
        return a.findMessage(cid, fediMid(who, there))?.takeIf { it.optString("fedi_id") == there }?.let { cid to it }
    }

    private fun said(m: JSONObject) = listOf(m.optString("text"), m.optString("hinweis"), m.optBoolean("gekuerzt"), fediLinks(m))

    /** → did it count? No older version than the one shown; within the same second the one that came later. */
    private fun edit(message: JSONObject, edit: JSONObject): Boolean {
        val at = edit.getLong("at")
        if (message.optBoolean("zurueckgerufen") || at < message.optLong("bearbeitet_am", message.getLong("at")) || said(edit) == said(message)) return false
        a.applyEdit(message, edit.getString("text"), at)
        message.getJSONArray("bearbeitet").let { v -> if (v.length() > EDITS_KEPT) message.put("bearbeitet", JSONArray((v.length() - EDITS_KEPT until v.length()).map { v.get(it) })) }
        for (key in listOf("hinweis", "anhaenge", "gekuerzt")) if (edit.has(key)) message.put(key, edit.get(key)) else message.remove(key)
        return true
    }

    private fun changed(data: JSONObject): List<News> {
        val (address, who) = person(data)
        val there = there(data)
        if (isBlocked(address, who)) return emptyList()
        val edit = content(data, JSONObject().put("wer", who).put("id", there).put("at", time(data)))
        val (cid, message) = theirs(data) ?: run {
            keep("fedi_frueh_geaendert", (list("fedi_frueh_geaendert") + edit).takeLast(EARLY_MAX))
            return emptyList()
        }
        if (a.chat(cid).optBoolean("weg") || !edit(message, edit) || a.chat(cid).optBoolean("anfrage")) return emptyList()
        return listOf(News(cid, News.Kind.Edited, message.getString("from")))
    }

    private fun deleted(data: JSONObject): List<News> {
        val (cid, message) = theirs(data) ?: return emptyList()
        if (message.optBoolean("zurueckgerufen")) return emptyList()
        a.applyUnsend(a.chat(cid), message)
        for (key in listOf("hinweis", "anhaenge", "gekuerzt")) message.remove(key)
        return if (a.chat(cid).optBoolean("anfrage")) emptyList() else listOf(News(cid, News.Kind.Edited, message.getString("from")))
    }

    private fun gone(data: JSONObject): List<News> {
        val cid = person(data).let { find(it.address, it.who) } ?: return emptyList()
        if (a.chat(cid).optBoolean("weg")) return emptyList()
        over(a.chat(cid), ACCOUNT_GONE)
        return if (a.chat(cid).optBoolean("anfrage")) emptyList() else listOf(News(cid, News.Kind.System, text = ACCOUNT_GONE))
    }

    /** What became of one of mine. */
    private fun note(data: JSONObject): List<News> {
        val mid = text(data, "id"); val stand = text(data, "stand")
        if (!MID.matches(mid) || stand !in setOf("zugestellt", "gescheitert")) return emptyList()
        val note = JSONObject().put("id", mid).put("stand", stand).put("grund", ((data.opt("grund") as? String)?.ifEmpty { null } ?: "abgelehnt").take(40))
        for ((cid, _) in chats()) {
            val message = a.findMessage(cid, mid)?.takeIf { it.optString("from") == a.username } ?: continue
            oweSent(cid, message)            // it is out, even if my server's „ok“ got lost
            return if (stands(message, note)) listOf(News(cid, News.Kind.Receipt)) else emptyList()
        }
        keep("fedi_frueh_stand", (list("fedi_frueh_stand") + note).takeLast(EARLY_MAX))
        return emptyList()
    }

    private fun stands(message: JSONObject, note: JSONObject): Boolean {
        if (message.optString("status") == "zugestellt") return false
        val there = note.getString("stand") == "zugestellt"
        message.put("status", if (there) "zugestellt" else "fehler").put("status_um", nowS())
        message.remove("gescheitert"); message.remove("warten_bis")
        if (!there) message.put("gescheitert", note.getString("grund"))
        return true
    }

    // ------------------------------------------------------------------------------------------ the history for a new device

    /** In a field of its own, so an older LiChat never makes ordinary conversations of it (under the lock). What is not out yet stays
     *  here: this device sends it and says so then. */
    internal fun history(): JSONArray = JSONArray(chats().filter { !it.second.has("geloescht") }.map { (_, chat) ->
        JSONObject().apply { for (k in listOf("netz", "adresse", "wer", "title", "weg", "anfrage", "stumm", "gelesen_mid")) if (chat.has(k) && !chat.isNull(k)) put(k, chat.get(k)) }
            .put("messages", JSONArray(messages(chat).filter { it.optString("status") !in setOf("wartet", "fehler") || it.has("gescheitert") }))
    })

    internal fun takeHistory(told: JSONArray?) {
        for (old in (0 until (told?.length() ?: 0)).mapNotNull { told!!.optJSONObject(it) }) try {
            val (address, who) = person(old)
            val known = find(address, who)
            val before = messages(old)
            val chat = a.chat(known ?: open(address, who, old.opt("title") as? String))
            val mids = before.map { it.optString("mid") }.filter { it.isNotEmpty() }.toSet()
            chat.put("messages", JSONArray(before + messages(chat).filter { it.optString("mid").isEmpty() || it.optString("mid") !in mids }))
            for (key in listOf("weg", "stumm")) if (old.optBoolean(key)) chat.put(key, true)
            old.optString("gelesen_mid").takeIf { it.isNotEmpty() && chat.optString("gelesen_mid").isEmpty() }?.let { chat.put("gelesen_mid", it) }
            if (!old.optBoolean("anfrage")) chat.remove("anfrage") else if (known == null) chat.put("anfrage", true)
            a.onceEach(chat)
        } catch (_: Odd) { } catch (_: org.json.JSONException) { }
    }
}
