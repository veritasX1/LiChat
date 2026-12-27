package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import uniffi.lichat_core.CoreException
import uniffi.lichat_core.newRequestKey
import uniffi.lichat_core.openRequest
import uniffi.lichat_core.sealRequest

/*
 * Requests (8cfc426b, docs/SERVERVERBUND.md, step 6): writing to „max@b.example“ without having their contact code. The twin of
 * linux/lichat/anfragen.py.
 *
 * A request says who asks (whole name, the name people see, fingerprint, delivery key), sealed for the other person (core
 * anfrage.rs): the servers carry it and see only its size. Accepting is adding a contact by its code – the directory has to agree.
 *   - the key for requests belongs to the person: made by one device, passed on in my devices' own group, its public half at my server
 *   - whoever asks hears nothing back: neither „declined“ nor „no such person“ nor „wants none“
 *   - nothing in a request is shown as sure before it is accepted: the whole address always stands beside the name
 */

private const val DAY_S = 24 * 3600L
private const val KEEP_ASKED_S = 60 * DAY_S
private const val SHOWN = 40
internal const val NOT_READY_YET = "Anfragen gehen gleich, dein Server richtet sie gerade ein. Versuch es in einer Minute noch einmal."

/** Nothing of that person known yet: the app offers to ask them. */
class CodeNeeded(val name: String) : LiChatException(needCode(name))

/** Somebody who asks and has no answer yet. [shown]: the name they give themselves; [at]: unix seconds. */
data class Request(val id: String, val name: String, val shown: String, val fp: String, val konto: String?, val key: String, val at: Long)

/** No letter or sign one can see, and not the ordinary space. */
internal fun oddSign(c: Int) = when (Character.getType(c).toByte()) {
    Character.CONTROL, Character.FORMAT, Character.SURROGATE, Character.PRIVATE_USE, Character.UNASSIGNED, Character.LINE_SEPARATOR, Character.PARAGRAPH_SEPARATOR -> true
    Character.SPACE_SEPARATOR -> c != ' '.code
    else -> false
}

/** The name somebody gives themselves, for one line: no line breaks, no signs that turn the writing around, no „@“ – that would look
 *  like an address. */
internal fun shownName(text: String): String {
    val plain = StringBuilder()
    text.codePoints().forEach { c ->
        if (oddSign(c) || c == '@'.code) plain.append(' ') else plain.appendCodePoint(c)
    }
    val words = plain.toString().trim().split(Regex("\\s+")).joinToString(" ")
    return (if (words.codePointCount(0, words.length) > SHOWN) words.substring(0, words.offsetByCodePoints(0, SHOWN)) else words).trim()
}

class Requests internal constructor(private val a: Account) {
    /** The mark of the requests waiting at my server, as it last said; and the one I cannot open yet. */
    @Volatile internal var mark: String? = null
    @Volatile private var markSeen: String? = ""
    /** When the server last heard my key (unix seconds). */
    @Volatile internal var keyChecked = 0L

    private fun now() = System.currentTimeMillis() / 1000
    private val key: JSONObject? get() = a.profiles.optJSONObject("anfrage_schluessel")
    private fun kept(): JSONArray = a.profiles.optJSONArray("anfragen") ?: JSONArray()

    /** Whoever asks, the oldest first. */
    val list: List<Request> get() = synchronized(a.lock) {
        if (!a.fern.connected) return emptyList()
        val all = kept()
        (0 until all.length()).map { all.getJSONObject(it) }.map { r ->
            Request(r.getString("id"), r.getString("name"), r.optString("anzeige"), r.getString("fp"), r.opt("konto") as? String, r.getString("zustell"), r.optLong("eingang"))
        }.filter { !a.blocked.has(it.name) }
    }

    val wanted: Boolean get() = a.profiles.optBoolean("anfragen_an", true)

    fun setWanted(on: Boolean) {
        synchronized(a.lock) { a.profiles.put("anfragen_an", on); keyChecked = 0; a.save() }
        a.tellOwnDevices(JSONObject().put("t", "einstellungen").put("anfragen_an", on))
        if (a.fern.connected) keepKey()
    }

    /** Servers I want no requests from; whoever there has my code can write all the same. */
    val blockedServers: List<String> get() = synchronized(a.lock) { if (a.fern.connected) a.strings(a.profiles.optJSONArray("anfragen_gesperrt")) else emptyList() }

    /** All requests from one server go. [block]: none from there any more (true), or again (false). */
    fun answerServer(address: String, block: Boolean? = null) {
        a.server.call("POST", "/v1/anfragen/server", JSONObject().put("adresse", address).apply { block?.let { put("sperren", it) } })
        synchronized(a.lock) {
            if (block != false) kept().let { all ->
                a.profiles.put("anfragen", JSONArray((0 until all.length()).map { all.getJSONObject(it) }.filter { it.getString("name").substringAfter('@') != address })) }
            if (block != null) a.profiles.put("anfragen_gesperrt", JSONArray((blockedServers - address + (if (block) listOf(address) else emptyList())).sorted()))
            a.save()
        }
    }

    // ------------------------------------------------------------------------------------------ asking

    /** „@Max@b.example“ → who that is to me; my server is asked first whether it is connected with others. */
    fun nameOf(typed: String): String {
        a.addresses.askBefore(typed.trim().lowercase().trimStart('@').substringAfter('@', "").ifEmpty { null })
        return a.addresses.nameHere(typed)
    }

    /** May I write to them? Answered, if at all, by a conversation they begin. */
    fun ask(typed: String): String {
        val name = nameOf(typed)
        if (!far(name)) throw LiChatException("$name ist auf deinem Server, dafür braucht es keine Anfrage.")
        val address = name.substringAfter('@')
        val mine = synchronized(a.lock) { a.profiles.optJSONObject("zustellung")?.optString("schluessel") }
        if (!a.fern.connected || mine.isNullOrEmpty()) throw LiChatException(NOT_READY_YET)
        val own = a.profiles.optJSONObject("name")
        val link = a.contactLink()
        val said = JSONObject().put("name", a.addresses.full(a.username)).put("anzeige", shownName("${own?.optString("vorname").orEmpty()} ${own?.optString("nachname").orEmpty()}"))
            .put("fp", Account.parseContactUri(link)!!.third).put("konto", Account.contactAccount(link) ?: JSONObject.NULL).put("zustell", mine)
        try {
            val theirs = a.server.call("POST", "/v1/fern/anfrageschluessel", JSONObject().put("name", name)).optString("schluessel")
            val packet = try { sealRequest(unb64(theirs), name, said.toString().toByteArray()) }
                catch (e: CoreException) { throw odd(name, e.toString()) } catch (e: IllegalArgumentException) { throw odd(name, e.toString()) }
            a.server.call("POST", "/v1/fern/anfrage", JSONObject().put("name", name).put("paket", b64(packet)))
        } catch (e: LiChatException) {
            if (e.status == 404) throw LiChatException("Anfragen an $address sind noch nicht möglich. " + needCode(name), status = 404)       // their server is older, or mine
            throw e
        }
        synchronized(a.lock) {
            (a.profiles.optJSONObject("gefragt") ?: JSONObject().also { a.profiles.put("gefragt", it) }).put(name, now())
            a.save()
        }
        return name
    }

    /** Somebody I asked began a conversation: I know them. */
    private fun answered() = synchronized(a.lock) {
        val asked = a.profiles.optJSONObject("gefragt") ?: return
        if (asked.length() == 0) return
        val there = a.visibleChats().filter { a.chat(it).optString("removed").isEmpty() }
            .flatMap { a.chat(it).optJSONObject("roster")?.keys()?.asSequence()?.toList().orEmpty() }.toSet()
        for (name in asked.keys().asSequence().toList()) {
            if (name !in there && asked.optLong(name) >= now() - KEEP_ASKED_S) continue
            asked.remove(name)
            if (name in there) (a.profiles.optJSONObject("kontakte") ?: JSONObject().also { a.profiles.put("kontakte", it) }).let {
                if (!it.has(name)) it.put(name, JSONObject().put("verifiziert", false).put("seit", now())) }
            a.save()
        }
    }

    // ------------------------------------------------------------------------------------------ being asked

    /** After each fetch, once my server is connected with others. */
    internal fun keep() {
        try {
            answered()
            keepKey()
            val stand = synchronized(a.lock) { a.profiles.opt("anfragen_stand") as? String }
            if (mark != stand && mark != markSeen) load()
        } catch (e: LiChatException) {
            if (e.status != 404 && e.status != 405) throw e
            keyChecked = now()                 // my server is older
        }
    }

    /** My server has the public half. Another device of mine was quicker: it tells me; if it never does, a new one. */
    private fun keepKey() {
        val now = now()
        val (mine, waiting) = synchronized(a.lock) {
            val waiting = a.profiles.optLong("anfrage_warten")
            if (waiting > 0 && now - waiting < DAY_S) return
            val had = key
            if (had != null && waiting == 0L) {
                if (now - keyChecked < DAY_S) null to 0L else had to 0L
            } else (a.profiles.optJSONObject("anfrage_neu") ?: newRequestKey().let {
                JSONObject().put("privat", b64(it.privateKey)).put("oeffentlich", b64(it.publicKey)).put("seit", now)
            }.also { a.profiles.put("anfrage_neu", it); a.save() }) to waiting           // kept first: the answer may get lost
        }
        if (mine == null) return tellKey()
        try {
            a.server.call("PUT", "/v1/anfragen", JSONObject().put("schluessel", mine.getString("oeffentlich")).put("offen", wanted).put("ersetzen", waiting > 0))
        } catch (e: LiChatException) {
            if (e.status != 409) throw e
            synchronized(a.lock) { a.profiles.put("anfrage_warten", now); a.save() }
            return
        }
        keyChecked = now
        synchronized(a.lock) {
            a.profiles.put("anfrage_schluessel", mine); a.profiles.remove("anfrage_neu"); a.profiles.remove("anfrage_warten")
            a.save()
        }
        tellKey()
    }

    /** To my other devices, once, and again when one is new. */
    private fun tellKey() {
        val (own, mine, said) = synchronized(a.lock) {
            val own = a.ownGroupId() ?: return
            val mine = key ?: return
            if (a.turnOf(own) == null || a.targets(own).isEmpty()) return
            val said = (listOf(mine.getString("oeffentlich")) + a.targets(own)).joinToString(" ")
            if (a.chat(own).optString("anfrage_gesagt") == said) return
            Triple(own, JSONObject(mine.toString()), said)
        }
        a.groupMessage(own, mine.put("t", "anfrageschluessel"), null)
        synchronized(a.lock) { a.chat(own).put("anfrage_gesagt", said); a.save() }
    }

    /** From another device of mine (under the lock). When two made one each, the server took one: the later one replaced it. */
    internal fun heardKey(data: JSONObject) {
        val fits = runCatching { unb64(data.getString("privat")).size == 32 && unb64(data.getString("oeffentlich")).size == 32 && data.get("seit") is Number }.getOrDefault(false)
        if (!fits || data.getLong("seit") < (key?.optLong("seit") ?: 0)) return
        a.profiles.put("anfrage_schluessel", JSONObject().apply { for (k in listOf("privat", "oeffentlich", "seit")) put(k, data.get(k)) })
        a.profiles.remove("anfrage_warten"); a.profiles.remove("anfrage_neu")
        keyChecked = 0; markSeen = ""           // what is waiting can be opened now
    }

    /** → what is shown, or null: rubbish, or said in the name of another server than the one it came from. */
    private fun open(item: JSONObject, key: JSONObject): JSONObject? = try {
        val said = JSONObject(String(openRequest(unb64(key.getString("privat")), a.addresses.full(a.username), unb64(item.getString("paket")))))
        val name = said.get("name") as String
        val fp = said.get("fp") as String
        val konto = said.opt("konto").takeIf { it != JSONObject.NULL } as String?
        val theirs = said.get("zustell") as String
        val address = name.substringAfter('@', "")
        if (address == item.getString("server") && address != a.addresses.home && Regex("[a-z0-9._-]{2,32}").matches(name.substringBefore('@')) &&
            Regex("[0-9a-f]{64}").matches(theirs) && Regex("[0-9a-f]{32}").matches(fp) && (konto == null || Regex("[0-9a-f]{32}").matches(konto)))
            JSONObject().put("id", item.getString("id")).put("name", name).put("anzeige", shownName(said.opt("anzeige") as? String ?: "")).put("fp", fp)
                .put("zustell", theirs).put("eingang", item.getDouble("eingang").toLong()).apply { konto?.let { put("konto", it) } }
        else null
    } catch (_: CoreException) { null } catch (_: JSONException) { null } catch (_: ClassCastException) { null } catch (_: IllegalArgumentException) { null }

    /** What waits at my server. Rubbish and people I blocked go without a word. */
    fun load() {
        val stand = mark
        val answer = a.server.call("GET", "/v1/anfragen")
        val key = synchronized(a.lock) { key }
        if (key == null || answer.optString("schluessel") != key.getString("oeffentlich")) { markSeen = stand; return }      // another device of mine is about to tell the key
        val items = answer.optJSONArray("anfragen") ?: JSONArray()
        val found = JSONArray()
        for (i in 0 until items.length()) {
            val request = open(items.getJSONObject(i), key)
            if (request != null && !a.blocked.has(request.getString("name"))) found.put(request) else answer(items.getJSONObject(i).getString("id"))
        }
        synchronized(a.lock) {
            val before = kept().toString() + a.strings(a.profiles.optJSONArray("anfragen_gesperrt"))
            val blocked = a.strings(answer.optJSONArray("gesperrt"))
            a.profiles.put("anfragen_gesperrt", JSONArray(blocked))
            a.profiles.put("anfragen", found).put("anfragen_stand", stand ?: JSONObject.NULL)
            a.save()
            if (found.toString() + blocked != before) a.aside.add(News(null, News.Kind.Settings))
        }
    }

    private fun answer(id: String) {
        try { a.server.call("DELETE", "/v1/anfragen/$id") } catch (e: LiChatException) { if (e.status != 404) throw e }          // another device of mine was quicker
    }

    private fun forget(id: String) {
        answer(id)
        synchronized(a.lock) {
            val all = kept()
            a.profiles.put("anfragen", JSONArray((0 until all.length()).map { all.getJSONObject(it) }.filter { it.getString("id") != id }))
            a.save()
        }
    }

    private fun find(id: String) = list.firstOrNull { it.id == id } ?: throw LiChatException("Diese Anfrage ist schon beantwortet.")

    /** They become a contact – checked like one by a code – and there is a conversation, begun by me → its id. */
    fun accept(id: String): String {
        val asked = find(id)
        a.fern.addAsked(asked)
        val cid = a.chatWith(asked.name)
        synchronized(a.lock) {
            a.chat(cid).remove("zustellung_gesagt")             // one we had already: they may have lost my key
            if (asked.shown.isNotEmpty()) (a.profiles.optJSONObject("names") ?: JSONObject().also { a.profiles.put("names", it) }).let {
                if (!it.has(asked.name)) it.put(asked.name, JSONObject().put("vorname", asked.shown).put("nachname", "")) }          // until they say it themselves
            a.save()
        }
        forget(id)
        return cid
    }

    /** They hear nothing of it. */
    fun decline(id: String, block: Boolean = false) {
        val asked = find(id)
        if (block) a.block(asked.name)
        forget(id)
    }
}
