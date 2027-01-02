package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import uniffi.lichat_core.CoreException
import uniffi.lichat_core.keyPackageKnowsAddresses
import uniffi.lichat_core.keyPackageOwner
import java.net.URLEncoder

/*
 * Names with their server's address, „erika@example.org“ (8cfc426b, docs/SERVERVERBUND.md) – what the app does with them. The twin
 * of linux/lichat/adressen.py.
 *
 * People of my own server stay „erika“ to the app everywhere; only the core knows both forms (lib.rs, shown). Here:
 *   - the address is learned from my server once and kept for good (learn). A server without one: everything as before.
 *   - a LiChat from before would take „erika@…“ for somebody new. So each device says that it knows addresses: in its new key
 *     packages (signed, core), and in the conversations it is in already ({"t": "adressen", "adresse": …}, tell).
 *   - where all of them do, each device takes its whole address (take) – nobody sees a line about it.
 *   - from then on nobody comes in with an older LiChat (fits).
 */

private const val ASK_MS = 24 * 3600_000L       // how often my server is asked for its address
private const val AT_ONCE = 5                    // conversations changed over after one fetch, then a pause: the server counts what a device sends
private const val PAUSE_MS = 60_000L
private const val LATER_MS = 3600_000L           // a conversation where it did not work

internal fun olderText(name: String) = "$name hat noch eine ältere Version von LiChat und kann erst nach einem Update in dieses Gespräch."
internal fun movedText(new: String, name: String) = "Dein LiChat-Server nennt jetzt die Adresse $new. Dein Name bleibt $name."
internal fun elsewhereText(name: String) = "„$name“ ist auf einem anderen LiChat-Server. Dorthin kann LiChat noch nicht schreiben."

/** Somebody's LiChat is too old for a conversation with addresses. */
class OlderLiChat(message: String) : LiChatException(message)

class Addresses internal constructor(private val a: Account) {
    @Volatile private var asked = 0L
    @Volatile private var taken = 0L
    private val later = mutableMapOf<String, Long>()         // chat → when changing over did not work there; under Account.lock
    private val olderOwn = mutableMapOf<String, Long>()      // chat and another device of mine → when it was too old for it; under Account.lock
    /** For the tests: as a LiChat from before the addresses behaves. */
    internal var older = false
    internal fun askAgain() { asked = 0; taken = 0; synchronized(a.lock) { later.clear(); olderOwn.clear() } }
    internal fun noPause() { taken = 0 }

    val home: String? get() = a.device.home()

    /** What the person is called everywhere: „erika@example.org“ – the short name as long as my server has no address. */
    fun full(name: String): String = home?.takeIf { name.isNotEmpty() && '@' !in name }?.let { "$name@$it" } ?: name

    /** A typed name as this server knows it: „erika“, also for „@erika@example.org“. */
    internal fun nameHere(typed: String): String {
        val name = typed.trim().lowercase()
        val bare = name.trimStart('@')
        val home = home ?: return name
        if ('@' !in bare) return name
        if (bare.substringAfter('@') != home) {
            if (a.fern.connected && Regex("[a-z0-9._-]+@[a-z0-9.-]{3,253}").matches(bare)) return bare          // needs their contact code (Fern.kt)
            throw LiChatException(elsewhereText(name))
        }
        return bare.substringBefore('@')
    }

    /** After each fetch. */
    internal fun keep() {
        if (older) return
        learn()
        if (home != null) { tell(); take() }
    }

    /** Another device of mine knows addresses – seen in my devices' own group, whatever its first key package said. */
    internal fun ownKnows(key: ByteArray): Boolean = synchronized(a.lock) {
        try { a.ownGroupId()?.let { group -> a.device.knowingAddresses(group.unhex()).any { it.contentEquals(key) } } == true } catch (e: CoreException) { false }      // not in it (yet)
    }

    /** Right after signing in. Not reached: with the first fetch. */
    internal fun first() { try { learn() } catch (_: Exception) { } }

    /** A contact from [address]: right after the start my server may not have said yet whether it is connected with others – so it is
     *  asked first. Throws without a connection. */
    internal fun askBefore(address: String?) {
        if (address == null || older || home != null && (address == home || a.fern.connected)) return
        asked = 0
        learn()
    }

    private fun learn() {
        val now = System.currentTimeMillis()
        if (now - asked > ASK_MS) {
            val about = try { a.server.call("GET", "/v1/server") } catch (e: LiChatException) { if (refused(e)) JSONObject() else throw e }
            val address = about.opt("adresse") as? String
            val others = about.optInt("verbund") == 1
            synchronized(a.lock) { if (others != a.profiles.optBoolean("verbund")) { a.profiles.put("verbund", others); a.save() } }
            val status = about.optInt("status") == 1
            synchronized(a.lock) { if (status != a.profiles.optBoolean("status_server")) { a.profiles.put("status_server", status); a.save() } }
            val fediverse = about.optInt("fediverse") == 1
            synchronized(a.lock) { if (fediverse != a.profiles.optBoolean("fedi_server")) { a.profiles.put("fedi_server", fediverse); a.save() } }
            asked = now
            if (address != null && Regex("[a-z0-9.-]{3,253}").matches(address)) synchronized(a.lock) {
                val home = home
                if (home == null) {
                    a.device.setHome(address)        // CoreException: not an address
                    a.save()
                } else if (address != home && a.profiles.optString("adresse_fremd") != address) {
                    a.profiles.put("adresse_fremd", address)
                    a.aside.add(News(null, News.Kind.Problem, text = movedText(address, full(a.username))))
                    a.save()
                }
            }
        }
        val home = home
        if (home != null) a.fern.keepSupply()          // before I say that I know addresses: then my other devices take me in (heard)
        if ((home == null || a.profiles.optString("adresse_vorrat") == home) && a.profiles.optInt("vorrat_kann") == ABLE) return
        // The supply on the server does not say yet that this device knows addresses, or roles.
        val (packages, reserve) = synchronized(a.lock) { (a.device.keyPackages(SUPPLY.toUInt()) to a.device.lastResortKeyPackage()).also { a.save() } }
        a.server.call("POST", "/v1/key-packages", JSONObject().put("key_packages", JSONArray(packages.map { b64(it) })).put("ersetzen", true))
        a.server.call("PUT", "/v1/key-packages/last-resort", JSONObject().put("key_package", b64(reserve)))
        synchronized(a.lock) { home?.let { a.profiles.put("adresse_vorrat", it) }; a.profiles.put("vorrat_kann", ABLE); a.save() }
    }

    // ------------------------------------------------------------------------------------------ who knows addresses

    /** A device in a conversation says it for itself (under the lock). */
    internal fun heard(sender: String, key: ByteArray, data: JSONObject) {
        val address = data.opt("adresse") as? String ?: return
        if (older || key.isEmpty() || address.length > 253) return
        val said = a.profiles.optJSONObject("adressen") ?: JSONObject().also { a.profiles.put("adressen", it) }
        if (sender == a.username && said.opt(b64(key)) != address) {       // another device of mine, up to date now: it may come in
            olderOwn.clear()
            a.ownTried = 0
        }
        said.put(b64(key), address)
    }

    private fun said(key: String) = a.profiles.optJSONObject("adressen")?.opt(key) == home

    /** Under the lock: I still have the short name in this conversation, and every device in it knows addresses. */
    private fun ready(cid: String): Boolean {
        val conversation = cid.unhex()
        val short = a.device.withoutAddress(conversation).map { b64(it) }.toSet()
        val me = b64(a.device.identityKey())
        val known = a.device.knowingAddresses(conversation).map { b64(it) }.toSet() + me
        return me in short && (short - known).all { said(it) }
    }

    internal fun open(cid: String) = a.chat(cid).optString("removed").isEmpty() && a.turnOf(cid) != null && a.lists.held(cid) == null

    /** Once in each conversation from before, and again when somebody came in. Where my key package said it already: nothing. */
    private fun tell() {
        val home = home ?: return
        // In my devices' own group, too: there one of mine is heard that is not in the other conversations yet.
        for (cid in synchronized(a.lock) { a.visibleChats() + listOfNotNull(a.ownGroupId()) }) {
            val mark = synchronized(a.lock) {
                if (!open(cid)) null else {
                    val me = b64(a.device.identityKey())
                    val others = a.device.identities(cid.unhex()).map { it.key }.filter { b64(it) != me }.map { it.hex() }.sorted()
                    if (others.isEmpty() || a.device.knowingAddresses(cid.unhex()).any { b64(it) == me }) null
                    else a.sha256(others.joinToString("").toByteArray()).take(16).takeIf { it != a.chat(cid).optString("adresse_gesagt") }
                }
            } ?: continue
            try { a.groupMessage(cid, JSONObject().put("t", "adressen").put("adresse", home), null) } catch (_: NotYet) { continue }
            synchronized(a.lock) { a.chat(cid).put("adresse_gesagt", mark); a.save() }
        }
    }

    /** Before somebody from elsewhere comes in here: me, if I have not yet. */
    internal fun takeNow(cid: String) { taken = 0; synchronized(a.lock) { later.remove(cid) }; take() }

    /** My whole address, in every conversation whose devices all know what that is. */
    private fun take() {
        if (System.currentTimeMillis() - taken < PAUSE_MS) return
        var done = 0
        for (cid in synchronized(a.lock) { a.visibleChats() }) {
            val now = System.currentTimeMillis()
            if (!synchronized(a.lock) { open(cid) && a.chat(cid).getJSONObject("roster").length() > 0 && now - (later[cid] ?: 0) >= LATER_MS && ready(cid) }) continue
            try {
                if (a.change(cid) { if (ready(cid)) Account.Plan(a.device.takeAddress(cid.unhex()), a.targets(cid), a.rosterCopy(cid)) else null }) done++
            } catch (e: LiChatException) { synchronized(a.lock) { later[cid] = now } }
            if (done >= AT_ONCE) { taken = now; return }
        }
    }

    /** [newcomers]: (person, key package) about to come in. Where somebody has the whole address already, an older LiChat would take
     *  them for strangers – it stays out. Asked under the lock, right before the change. */
    internal fun fits(cid: String, newcomers: List<Pair<String, ByteArray>>) {
        val conversation = cid.unhex()
        if (a.roles.of(cid) != null) for ((person, packet) in newcomers)
            if (!a.device.keyPackageKnowsRoles(packet)) throw OlderLiChat(olderText(if (person == a.username) "Dein anderes Gerät" else a.display(person)))
        if (older || a.device.withoutAddress(conversation).size == a.device.identities(conversation).size) return
        for ((person, packet) in newcomers) {
            val knows = try { keyPackageKnowsAddresses(packet) || said(b64(keyPackageOwner(packet).signatureKey)) } catch (e: CoreException) { false }
            if (!knows) throw OlderLiChat(olderText(if (person == a.username) "Dein anderes Gerät" else a.display(person)))
        }
    }

    /** Another device of mine was too old for this conversation a moment ago: its key packages are not used up by asking again and again. */
    internal fun tooOld(cid: String, id: String) = synchronized(a.lock) { System.currentTimeMillis() - (olderOwn["$cid $id"] ?: 0) < LATER_MS }
    internal fun wasTooOld(cid: String, ids: Collection<String>) = synchronized(a.lock) { ids.forEach { olderOwn["$cid $it"] = System.currentTimeMillis() } }

    /** For a contact's link: an older LiChat passes over it. */
    internal fun inLink(name: String): String = full(name).substringAfter('@', "").let { if (it.isEmpty()) "" else "&adresse=" + URLEncoder.encode(it, "UTF-8") }

    /** Whether a contact link is of somebody on another server than mine, as far as both say so. */
    fun elsewhere(link: String): Boolean = Account.contactAddress(link).let { it != null && home != null && it != home }
}
