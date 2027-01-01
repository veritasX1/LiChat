package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import uniffi.lichat_core.CoreException
import uniffi.lichat_core.joinRequestBy
import uniffi.lichat_core.newRequestKey
import uniffi.lichat_core.openRequest
import uniffi.lichat_core.sealRequest
import java.util.Base64

/**
 * A link into a group (34cf8ab6, docs/GRUPPEN.md); the twin of linux/lichat/gruppenlink.py.
 *
 * The link says which group, who made it, and a key and a secret value made for this link alone. Whoever opens it asks that person to be
 * let in: sealed with the key, signed by the device that asks. No server sees the link, nor who wants into which group.
 *  - the link belongs to whoever made it: my devices know it, nobody else in the group. Whoever may not add people any more lets nobody in.
 *  - everybody who has the link can ask. Unless „Beitritt bestätigen“ is off, a person decides; about somebody taken out always.
 *  - a device that cannot open a request leaves it where it is: another one of mine may know the link already.
 */

private const val VERSION = 1
private const val DAY_S = 86400L
private const val KEEP_ASKED_S = 30 * DAY_S              // as long as the server keeps it
private const val TITLE = 80
private const val DEEP = 8                               // brackets: neither of the two has more than one
private const val OLD_SERVER = "Für Einladungslinks braucht dein Server erst eine neuere Fassung."
private fun theirOldServer(name: String) = "Der Server von $name kann noch keine Bitten um Aufnahme annehmen."
private val WHO = Regex("[a-z0-9._-]{2,32}(@[a-z0-9.-]{3,253})?")
private val HEX16 = Regex("[0-9a-f]{16}")
private val HEX32 = Regex("[0-9a-f]{32}")
private val HEX64 = Regex("[0-9a-f]{64}")

private fun raw(text: Any?, size: Int) = text is String && text.length < 100 && runCatching { unb64(text).size == size }.getOrDefault(false)

private fun oneLine(text: String, most: Int): String {
    val plain = StringBuilder()
    text.codePoints().forEach { c -> if (oddSign(c)) plain.append(' ') else plain.appendCodePoint(c) }
    val words = plain.split(' ').filter { it.isNotEmpty() }.joinToString(" ")
    return (if (words.codePointCount(0, words.length) > most) words.substring(0, words.offsetByCodePoints(0, most)) else words).trim()
}

private fun parsed(text: String): JSONObject? =
    if (text.count { it == '{' || it == '[' } > DEEP) null else try { JSONObject(text) } catch (_: JSONException) { null }

/** What the link says about the person who made it, or what the one who asks says; null when a part does not fit. */
private fun JSONObject.optionals(out: JSONObject): JSONObject? {
    for ((key, fits) in listOf("konto" to HEX32, "zustell" to HEX64)) {
        if (!has(key) || isNull(key)) continue
        val value = opt(key) as? String ?: return null
        if (!fits.matches(value)) return null
        out.put(key, value)
    }
    return out
}

/** A link of mine as it is passed on: [link] for sending, [uri] for the QR code; [until]: unix seconds, 0 = until I take it back. */
data class GroupLink(val link: String, val uri: String, val confirm: Boolean, val until: Long)

/** Who waits for my answer. [shown]: the name they give themselves; [out]: was taken out of the group before. */
data class Join(val id: String, val chat: String, val name: String, val shown: String, val out: Boolean, val at: Long)

/** Where I asked and have no answer yet. */
data class Joining(val id: String, val group: String, val from: String, val since: Long)

/** What a link says before anybody asks. [chat]: I am in it already; [waiting]: I asked already. */
/** [checked]: the person it names is one whose code I have compared, and it names their keys. */
class LookedAt(internal val said: JSONObject, val group: String, val name: String, val chat: String?, val waiting: Boolean, val checked: Boolean = false)

class GroupLinks internal constructor(private val a: Account) {
    /** The mark of the requests waiting at my server, as it last said; and the one looked at, "": look again. */
    @Volatile internal var mark: String? = null
    @Volatile private var seen: String? = ""

    private fun now() = System.currentTimeMillis() / 1000 + ahead
    /** For the tests: seconds the clock goes ahead. */
    internal var ahead = 0L

    // ------------------------------------------------------------------------------------------ my links

    private fun links(): JSONObject = a.profiles.optJSONObject("gruppenlinks") ?: JSONObject()
    private fun kept(): List<JSONObject> = (a.profiles.optJSONArray("beitritte") ?: JSONArray()).let { all -> (0 until all.length()).map { all.getJSONObject(it) } }
    internal val any: Boolean get() = synchronized(a.lock) { links().length() > 0 }

    private fun open(cid: String) = a.chats.has(cid) && a.chat(cid).optString("removed").isEmpty() && a.turnOf(cid) != null

    /** Whether it lets anybody in now. */
    private fun holds(link: JSONObject): Boolean = synchronized(a.lock) {
        val cid = link.getString("chat")
        open(cid) && (link.getLong("bis") == 0L || link.getLong("bis") > now()) && a.roles.may(cid, Wish.Add)
    }

    /** My link into this group, or null. */
    fun of(cid: String): GroupLink? {
        val link = synchronized(a.lock) { links().optJSONObject(cid)?.let { JSONObject(it.toString()) } } ?: return null
        if (link.getLong("bis") != 0L && link.getLong("bis") <= now()) return null
        val url = a.server.url.trimEnd('/')
        val title = synchronized(a.lock) { a.title(cid) }
        val said = JSONObject().put("v", VERSION).put("id", short(cid)).put("gruppe", oneLine(title, TITLE)).put("von", a.addresses.full(a.username)).put("server", url)
        me(said).put("key", link.getString("oeffentlich")).put("wert", link.getString("wert"))
        val data = pack(said)
        return GroupLink("$url/g#$data", "lichat://gruppe?d=$data", link.getBoolean("bestaetigen"), link.getLong("bis"))
    }

    /** Fingerprint, list of devices and delivery key, as in my contact code. */
    private fun me(into: JSONObject): JSONObject {
        val mine = a.contactLink()
        into.put("fp", Account.parseContactUri(mine)!!.third)
        Account.contactAccount(mine)?.let { into.put("konto", it) }
        Regex("[?&]zustell=([0-9a-f]{64})(&|$)").find(mine)?.let { into.put("zustell", it.groupValues[1]) }
        return into
    }

    /** A new one; an old one of mine into this group holds no longer. */
    fun make(cid: String, confirm: Boolean = true, days: Int = 0): GroupLink {
        if (!synchronized(a.lock) { open(cid) && !a.chat(cid).optBoolean("intern") }) throw LiChatException("Du bist nicht mehr in diesem Gespräch")
        a.roles.must(cid, Wish.Add)
        try { a.server.call("PUT", "/v1/beitritte", JSONObject().put("offen", true)) }
        catch (e: LiChatException) { throw if (e.status == 404 || e.status == 405) LiChatException(OLD_SERVER, status = 404) else e }
        val key = newRequestKey()
        val now = now()
        keepLink(JSONObject().put("chat", cid).put("privat", b64(key.privateKey)).put("oeffentlich", b64(key.publicKey))
            .put("wert", b64(ByteArray(16).also { java.security.SecureRandom().nextBytes(it) }))
            .put("bestaetigen", confirm).put("bis", if (days > 0) now + days * DAY_S else 0L).put("seit", now))
        return of(cid)!!
    }

    /** „Beitritt bestätigen“ on or off – the link stays the same. */
    fun confirm(cid: String, on: Boolean) {
        val link = synchronized(a.lock) { links().optJSONObject(cid)?.let { JSONObject(it.toString()) } } ?: return
        keepLink(link.put("bestaetigen", on))
    }

    private fun keepLink(link: JSONObject) {
        synchronized(a.lock) {
            a.profiles.put("gruppenlinks", links().put(link.getString("chat"), link))
            seen = ""
            a.save()
        }
        tell()
    }

    private fun forgetOf(cid: String) { a.profiles.put("beitritte", JSONArray(kept().filter { it.getString("chat") != cid })) }

    /** Taken back: nobody comes in by it any more, and who waits hears nothing. */
    fun drop(cid: String) {
        synchronized(a.lock) {
            val gone = links().optJSONObject(cid)
            // Written down with it: my other devices would go on letting people in, should it break off now.
            a.profiles.put("beitritte_weg", JSONArray(a.strings(a.profiles.optJSONArray("beitritte_weg")) + kept().filter { it.getString("chat") == cid }.map { it.getString("id") }))
            links().remove(cid); forgetOf(cid)
            if (gone != null) a.own.later(JSONObject().put("t", "gruppenlink").put("gruppe", cid).put("weg", true).put("seit", gone.getLong("seit")))
            a.save()
        }
        for (step in listOf(a.own::sayLater, ::owedEnds)) try { step() } catch (_: LiChatException) { }          // with the next fetch
    }

    /** After a link was taken back: who waited there is taken off the server, and without any link nobody can ask any more. */
    private fun owedEnds() {
        if (!synchronized(a.lock) { a.profiles.has("beitritte_weg") }) return
        fun softly(job: () -> Unit) { try { job() } catch (e: LiChatException) { if (!refused(e)) throw e } }
        for (id in synchronized(a.lock) { a.strings(a.profiles.optJSONArray("beitritte_weg")) }) {
            softly { answer(id) }
            synchronized(a.lock) { a.profiles.put("beitritte_weg", JSONArray(a.strings(a.profiles.optJSONArray("beitritte_weg")) - id)); a.save() }
        }
        if (!any) softly { a.server.call("PUT", "/v1/beitritte", JSONObject().put("offen", false)) }
        synchronized(a.lock) { if (a.profiles.optJSONArray("beitritte_weg")?.length() == 0) { a.profiles.remove("beitritte_weg"); a.save() } }
    }

    /** To my other devices, once, and again when one is new. With it who was taken out: a new device was not there then. */
    private fun tell() {
        val own = synchronized(a.lock) { a.ownGroupId()?.takeIf { a.turnOf(it) != null && a.targets(it).isNotEmpty() } } ?: return
        for (cid in synchronized(a.lock) { links().keys().asSequence().toList() }) {
            val (data, mark) = synchronized(a.lock) {
                val link = links().optJSONObject(cid) ?: return@synchronized null
                val mark = (listOf(link.getString("oeffentlich"), link.getBoolean("bestaetigen").toString()) + a.targets(own).sorted()).joinToString(" ")
                if (a.chat(own).optJSONObject("links_gesagt")?.opt(cid) == mark) return@synchronized null
                val data = JSONObject(link.toString()).put("t", "gruppenlink").put("gruppe", cid)
                    .put("draussen", JSONArray(if (a.chats.has(cid)) a.strings(a.chat(cid).optJSONArray("draussen")) else emptyList<String>()))
                data.remove("chat")
                data to mark
            } ?: continue
            a.groupMessage(own, data, null)
            synchronized(a.lock) {
                a.chat(own).put("links_gesagt", (a.chat(own).optJSONObject("links_gesagt") ?: JSONObject()).put(cid, mark))
                a.save()
            }
        }
    }

    /** Under the lock, from another device of mine. Of two made at once the later one holds. */
    internal fun heard(data: JSONObject) {
        val cid = data.opt("gruppe") as? String ?: return
        fun whole(key: String) = data.opt(key).takeIf { it is Int || it is Long }?.let { (it as Number).toLong() }
        val since = whole("seit") ?: return
        if (!Regex("([0-9a-f]{2}){1,64}").matches(cid)) return
        val old = links().optJSONObject(cid)
        if (data.opt("weg") == true) {
            if (old != null && old.getLong("seit") <= since) { links().remove(cid); forgetOf(cid) }
            return
        }
        val until = whole("bis") ?: return
        if (!raw(data.opt("privat"), 32) || !raw(data.opt("oeffentlich"), 32) || !raw(data.opt("wert"), 16) || data.opt("bestaetigen") !is Boolean) return
        if (old != null && (old.getLong("seit") > since || old.getLong("seit") == since && old.getString("oeffentlich") > data.getString("oeffentlich"))) return
        a.profiles.put("gruppenlinks", links().put(cid, JSONObject().put("chat", cid).put("bis", until).put("seit", since)
            .apply { for (k in listOf("privat", "oeffentlich", "wert", "bestaetigen")) put(k, data.get(k)) }))
        val out = data.optJSONArray("draussen")
        if (a.chats.has(cid) && out != null) takenOut(cid, (0 until out.length()).mapNotNull { out.opt(it) as? String }.filter { WHO.matches(it) })
        seen = ""
    }

    /** Under the lock: these were taken out by somebody – they do not come back by a link alone. Who is in again is forgotten here. */
    internal fun takenOut(cid: String, names: Collection<String>) {
        val chat = a.chat(cid)
        val out = (a.strings(chat.optJSONArray("draussen")) + names).toSortedSet() - a.roles.inside(cid) - a.username
        if (out.isEmpty()) chat.remove("draussen") else chat.put("draussen", JSONArray(out.sorted()))
    }

    // ------------------------------------------------------------------------------------------ who wants in

    /** Who waits for my answer, the oldest first. */
    val joins: List<Join> get() = synchronized(a.lock) {
        kept().filter { !a.blocked.has(it.getString("name")) }
            .map { Join(it.getString("id"), it.getString("chat"), it.getString("name"), it.optString("anzeige"), it.optBoolean("draussen"), it.optLong("eingang")) }
    }

    /** After each fetch. */
    internal fun keep() {
        try { owedEnds() } catch (_: LiChatException) { }
        joined()
        if (!any) return
        tell()
        val over = synchronized(a.lock) {
            val links = links()
            links.keys().asSequence().toList().filter { cid -> !a.chats.has(cid) || a.chat(cid).optString("removed").isNotEmpty() || links.getJSONObject(cid).getLong("bis").let { it != 0L && it <= now() } }
        }
        over.forEach { drop(it) }
        if (mark != seen) load()
    }

    fun load() {
        val mark = mark
        val items = a.server.call("GET", "/v1/beitritte").optJSONArray("bitten") ?: JSONArray()
        val found = mutableListOf<JSONObject>()
        for (i in 0 until items.length()) {
            val item = items.getJSONObject(i)
            val id = item.getString("id")
            val (link, said) = open(item) ?: continue          // rubbish, or for a link another device of mine is about to tell
            val cid = link.getString("chat")
            val whole = said.getString("name")
            val name = try { a.addresses.nameHere(whole) } catch (_: LiChatException) { answer(id); continue }
            if (a.blocked.has(name) || !holds(link) || name in a.roles.inside(cid) || name == a.username) { answer(id); continue }
            val out = synchronized(a.lock) { name in a.strings(a.chat(cid).optJSONArray("draussen")) }
            val join = said.put("id", id).put("chat", cid).put("name", name).put("ganz", whole).put("eingang", item.getDouble("eingang").toLong()).put("draussen", out)
            if (link.getBoolean("bestaetigen") || out) { found.add(join); continue }
            try { letIn(join) } catch (_: NotThem) { answer(id) }
                catch (_: LiChatException) { found.add(join) }           // the person sees it, and why when they try
        }
        synchronized(a.lock) {
            val before = kept()
            seen = mark
            if (JSONArray(found).toString() != JSONArray(before).toString()) {
                a.profiles.put("beitritte", JSONArray(found))
                a.save()
                a.aside.add(News(null, News.Kind.Settings))              // no sound, no notification
            }
        }
    }

    /** → my link and what is said. */
    private fun open(item: JSONObject): Pair<JSONObject, JSONObject>? {
        val mine = synchronized(a.lock) { links().let { all -> all.keys().asSequence().map { JSONObject(all.getJSONObject(it).toString()) }.toList() } }
        val from = item.opt("server") as? String ?: ""
        for (link in mine) {
            val said = try { asked(parsed(String(openRequest(unb64(link.getString("privat")), a.addresses.full(a.username), unb64(item.getString("paket")))))) }
                catch (_: CoreException) { null } catch (_: IllegalArgumentException) { null }
            if (said == null || !java.security.MessageDigest.isEqual(said.getString("wert").toByteArray(), link.getString("wert").toByteArray())) continue
            val address = said.getString("name").substringAfter('@', "")
            if (if (from.isNotEmpty()) address == from && from != a.addresses.home else address.isEmpty() || address == a.addresses.home) return link to said
        }
        return null
    }

    private fun answer(id: String) {
        try { a.server.call("DELETE", "/v1/beitritte/$id") } catch (e: LiChatException) { if (e.status != 404) throw e }          // another device of mine was quicker
    }

    private class NotThem(name: String) : LiChatException("Die Bitte passt nicht zu $name. LiChat nimmt sie nicht an.", status = 409)

    /** Is it them? Then in. */
    private fun letIn(join: JSONObject) {
        val cid = join.getString("chat"); val name = join.getString("name")
        val link = synchronized(a.lock) { links().optJSONObject(cid)?.let { JSONObject(it.toString()) } }
        if (link == null || !holds(link)) throw LiChatException("Dein Link in diese Gruppe gilt nicht mehr.")
        withoutContact(name) {
            val konto = join.opt("konto") as? String
            if (far(name)) a.fern.take(name, join.opt("zustell") as? String ?: throw NotThem(a.display(name))) { a.addContact(name, join.getString("fp"), false, "zur Bitte", konto) }
            else a.addContact(name, join.getString("fp"), false, "zur Bitte", konto)
            val key = try { joinRequestBy(unb64(join.getString("siegel")), unb64(link.getString("oeffentlich")), unb64(link.getString("wert")), join.getString("ganz")) }
                catch (_: CoreException) { throw NotThem(a.display(name)) } catch (_: IllegalArgumentException) { throw NotThem(a.display(name)) }
            if (a.directory(name).values.none { it.contentEquals(key) } || a.lists.allowed(name)?.contains(b64(key)) == false) throw NotThem(a.display(name))
        }
        // until they say it themselves; before they are in, so that the line says it too
        val said = synchronized(a.lock) {
            val names = a.profiles.optJSONObject("names") ?: JSONObject().also { a.profiles.put("names", it) }
            if (join.optString("anzeige").isEmpty() || names.has(name)) null else JSONObject().put("vorname", join.getString("anzeige")).put("nachname", "").also { names.put(name, it) }
        }
        try { if (name !in a.roles.inside(cid)) a.add(cid, listOf(name)) }
        catch (e: Exception) { synchronized(a.lock) { a.profiles.optJSONObject("names")?.let { if (said != null && it.optJSONObject(name) === said) it.remove(name) } }; throw e }
        synchronized(a.lock) {
            takenOut(cid, emptyList())
            a.save()
        }
        forget(join.getString("id"))
    }

    /** What [job] adds as a contact is none afterwards: being in a group with me does not make somebody that. */
    private fun withoutContact(name: String, job: () -> Unit) {
        fun known() = synchronized(a.lock) { a.profiles.optJSONObject("kontakte")?.has(name) == true }
        val before = known()
        try { job() } finally { if (!before) synchronized(a.lock) { a.profiles.optJSONObject("kontakte")?.remove(name); a.save() } }
    }

    private fun forget(id: String) {
        answer(id)
        synchronized(a.lock) { a.profiles.put("beitritte", JSONArray(kept().filter { it.getString("id") != id })); a.save() }
    }

    private fun find(id: String) = synchronized(a.lock) { kept().firstOrNull { it.getString("id") == id }?.let { JSONObject(it.toString()) } }
        ?: throw LiChatException("Diese Bitte ist schon beantwortet.")

    /** → the conversation. */
    fun accept(id: String): String = find(id).let { letIn(it); it.getString("chat") }

    /** They hear nothing of it. */
    fun decline(id: String, block: Boolean = false) {
        val join = find(id)
        if (block) a.block(join.getString("name"))
        forget(id)
    }

    // ------------------------------------------------------------------------------------------ I want in

    private fun waiting(): JSONObject = a.profiles.optJSONObject("beitreten") ?: JSONObject().also { a.profiles.put("beitreten", it) }

    val joining: List<Joining> get() = synchronized(a.lock) {
        val all = a.profiles.optJSONObject("beitreten") ?: return emptyList()
        all.keys().asSequence().map { it to all.getJSONObject(it) }.filter { (_, w) -> w.optBoolean("gesendet") && w.getLong("seit") > now() - KEEP_ASKED_S }
            .map { (id, w) -> Joining(id, w.getString("gruppe"), w.getString("von"), w.getLong("seit")) }.sortedBy { it.since }.toList()
    }

    private fun openChats() = a.visibleChats().filter { open(it) }

    /** Before asking: nothing leaves for the person who made the link. */
    fun look(text: String): LookedAt {
        val link = parse(text) ?: throw LiChatException("Das ist kein Link in eine Gruppe, oder es fehlt ein Teil davon.")
        val name = from(link)
        return synchronized(a.lock) {
            val id = link.getString("id")
            val mine = a.profiles.optJSONObject("beitreten")?.optJSONObject(id)
            LookedAt(link, link.getString("gruppe"), name, openChats().firstOrNull { short(it) == id }, mine != null && mine.optBoolean("gesendet") && mine.getString("key") == link.getString("key"),
                namesAChecked(link, name))
        }
    }

    internal fun namesAChecked(link: JSONObject, name: String): Boolean {
        if (a.profiles.optJSONObject("kontakte")?.optJSONObject(name)?.optBoolean("verifiziert") != true || a.lists.differs(name)) return false
        val known = a.lists.known(name)?.account?.hex()?.take(32); val konto = link.optString("konto")
        return if (known != null && konto.isNotEmpty()) known == konto else Account.fingerprint(a.knownKeys(name).map { it.unhex() }) == link.optString("fp")
    }

    /** Whether I asked by this link and have no answer yet. Asks nobody. */
    fun waits(text: String): Boolean { val link = parse(text) ?: return false
        return synchronized(a.lock) { a.profiles.optJSONObject("beitreten")?.optJSONObject(link.getString("id"))?.let { it.optBoolean("gesendet") && it.getString("key") == link.getString("key") && it.getLong("seit") > now() - KEEP_ASKED_S } == true } }

    private fun from(link: JSONObject): String {
        val von = link.getString("von")
        val address = von.substringAfter('@', "")
        val home = a.addresses.home
        if (if (address.isNotEmpty() && home != null) address == home else link.getString("server") == a.server.url.trimEnd('/')) {
            val name = von.substringBefore('@')
            if (name == a.username) throw LiChatException("Das ist dein eigener Link.")
            return name
        }
        if (address.isEmpty() || !a.fern.connected)
            throw LiChatException("Diese Gruppe ist auf einem anderen LiChat-Server (${link.getString("server").substringAfter("://")}), mit dem deiner nicht verbunden ist.")
        a.addresses.askBefore(address)
        return a.addresses.nameHere(von)
    }

    /** → the conversation, if I am in it already, else null: the answer, if any, is that I am in it. */
    fun ask(text: String): String? {
        val looked = look(text)
        looked.chat?.let { return it }
        val link = looked.said; val name = looked.name; val id = link.getString("id"); val key = link.getString("key")
        if (far(name)) {                         // they write to me, I to them
            val theirs = link.opt("zustell") as? String ?: throw LiChatException(theirOldServer(name))
            withoutContact(name) { a.fern.take(name, theirs) { a.addContact(name, link.getString("fp"), false, "zum Link", link.opt("konto") as? String) } }
        }
        val round = synchronized(a.lock) {       // kept first: sent again it has to be the same one
            val before = waiting().optJSONObject(id)?.takeIf { it.getString("key") == key && it.getLong("seit") >= now() - KEEP_ASKED_S }
            (before ?: JSONObject().put("gruppe", looked.group).put("von", name).put("key", key).put("zu", Account.random64().take(16)).put("seit", now()).put("gesendet", false)
                .also { waiting().put(id, it); a.save() }).getString("zu")
        }
        val own = a.profiles.optJSONObject("name")
        val whole = a.addresses.full(a.username)
        val said = me(JSONObject().put("t", "beitritt").put("wert", link.getString("wert")).put("name", whole)
            .put("anzeige", shownName("${own?.optString("vorname").orEmpty()} ${own?.optString("nachname").orEmpty()}")))
            .put("siegel", b64(a.device.joinRequest(unb64(key), unb64(link.getString("wert")), whole)))
        try {
            val packet = try { sealRequest(unb64(key), link.getString("von"), plain(said).toByteArray()) } catch (_: CoreException) { throw LiChatException("Dieser Link ist beschädigt.") }
            a.server.call("POST", if (far(name)) "/v1/fern/beitritt" else "/v1/beitritte/an", JSONObject().put("name", name).put("paket", b64(packet)).put("zu", round))
        } catch (e: LiChatException) {
            throw if (e.status == 404 || e.status == 405) LiChatException(if (far(name)) theirOldServer(name) else OLD_SERVER, status = 404) else e
        }
        synchronized(a.lock) { waiting().optJSONObject(id)?.put("gesendet", true); a.save() }
        return null
    }

    /** No longer shown as waiting. Whoever has the request already may still let me in. */
    fun stopWaiting(id: String) = synchronized(a.lock) { waiting().remove(id); a.save() }

    private fun joined(): Unit = synchronized(a.lock) {
        val waiting = a.profiles.optJSONObject("beitreten")?.takeIf { it.length() > 0 } ?: return
        val inside = openChats().map { short(it) }.toSet()
        val gone = waiting.keys().asSequence().filter { it in inside || waiting.getJSONObject(it).getLong("seit") < now() - KEEP_ASKED_S }.toList()
        if (gone.isEmpty()) return
        gone.forEach { waiting.remove(it) }
        a.save()
        a.aside.add(News(null, News.Kind.Settings))
    }

    companion object {
        /** What the link calls the group: enough to see that I am in it already, nothing anybody else can use. */
        internal fun short(cid: String) = java.security.MessageDigest.getInstance("SHA-256").digest("lichat-gruppe:".toByteArray() + cid.unhex()).hex().take(16)

        /** org.json writes „/“ as „\\/“: longer than need be. */
        private fun plain(said: JSONObject) = said.toString().replace("\\/", "/")
        internal fun pack(said: JSONObject): String = Base64.getUrlEncoder().withoutPadding().encodeToString(plain(said).toByteArray())

        /** A link into a group, from a message, a QR code or a web page; null: something else, or a part is missing. Nothing in it is
         *  believed before that person's server and keys agree. */
        fun parse(text: String): JSONObject? {
            val clean = text.trim()
            val data = (Regex("^https?://[^/\\s]+/g#([A-Za-z0-9_-]+)$").find(clean) ?: Regex("^lichat://gruppe/?\\?d=([A-Za-z0-9_-]+)$").find(clean))?.groupValues?.get(1) ?: return null
            if (data.length !in 100..3000) return null
            val bytes = try { Base64.getUrlDecoder().decode(data) } catch (_: IllegalArgumentException) { return null }
            val said = (try { Charsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(bytes)).toString() } catch (_: java.nio.charset.CharacterCodingException) { return null }).let { parsed(it) } ?: return null
            if (said.opt("v") != VERSION) return null
            val out = JSONObject()
            for (k in listOf("id", "gruppe", "von", "server", "fp", "key", "wert")) out.put(k, said.opt(k) as? String ?: return null)
            val server = out.getString("server")
            val host = Regex("https?://(.+)", RegexOption.DOT_MATCHES_ALL).matchEntire(server)?.groupValues?.get(1) ?: return null
            if (!HEX16.matches(out.getString("id")) || !WHO.matches(out.getString("von")) || !HEX32.matches(out.getString("fp")) ||
                host.codePointCount(0, host.length) > 260 || '/' in host || host.any { it.isWhitespace() } || !raw(out.opt("key"), 32) || !raw(out.opt("wert"), 16)) return null
            out.put("gruppe", oneLine(out.getString("gruppe"), TITLE))
            return said.optionals(out)
        }

        /** What somebody says who asks to be let in, or null. */
        internal fun asked(said: JSONObject?): JSONObject? {
            if (said == null || said.opt("t") != "beitritt") return null
            val out = JSONObject()
            for (k in listOf("wert", "name", "fp", "siegel")) out.put(k, said.opt(k) as? String ?: return null)
            if (!raw(out.opt("wert"), 16) || !WHO.matches(out.getString("name")) || !HEX32.matches(out.getString("fp")) ||
                runCatching { unb64(out.getString("siegel")).size }.getOrDefault(300) >= 300) return null
            out.put("anzeige", shownName(said.opt("anzeige") as? String ?: ""))
            return said.optionals(out)
        }
    }
}
