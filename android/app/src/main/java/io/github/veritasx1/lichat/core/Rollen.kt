package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import uniffi.lichat_core.CoreException
import uniffi.lichat_core.Roles

/**
 * Who may change a group (34cf8ab6, docs/GRUPPEN.md): administrators, what everybody may do beside them, and leaving; the twin of
 * linux/lichat/rollen.py.
 *
 * The roles are in the group itself, and every device checks every change against them (core, rollen.rs). Here:
 *  - a group has none until somebody in it says who administers it; then everybody may do everything, as before.
 *  - all devices in it have to know roles. Each renews its leaf once per group to say so ([renew]), and its supply of key packages
 *    (Adressen.kt). Where there are roles, nobody comes in with an older LiChat (Addresses.fits).
 *  - name and picture are messages, not changes of the group: whoever may not do that is passed over by the one who reads it.
 *  - leaving: first the office, to somebody else if nobody has it then; after it a signed goodbye, with which anybody may take me out.
 */

internal const val ABLE = 1                       // what this version's key packages say: 1 = it knows roles
private const val AT_ONCE = 5
private const val PAUSE_MS = 60_000L
private const val LATER_MS = 3600_000L
internal const val ONLY_ADMINS = "Das dürfen in dieser Gruppe nur die Verwalter"

private fun and(names: List<String>) = if (names.size == 1) names[0] else names.dropLast(1).joinToString(", ") + " und " + names.last()

private fun JSONObject.keyList(): List<String> = keys().asSequence().toList()

data class GroupRoles(val admins: List<String>, val everybodyAdds: Boolean, val everybodyNames: Boolean)

/** What somebody wants to do in a group. */
enum class Wish { Add, Name, Administer }

class Administrators internal constructor(private val a: Account) {
    @Volatile private var renewed = 0L
    private val later = mutableMapOf<String, Long>()         // chat → when renewing did not work there; under Account.lock

    // ------------------------------------------------------------------------------------------ what holds

    /** Null: everybody may do everything. */
    fun of(cid: String): GroupRoles? = synchronized(a.lock) {
        if (!a.chats.has(cid) || a.turnOf(cid) == null) null
        else a.device.roles(cid.unhex())?.let { GroupRoles(it.admins.sorted(), it.everybodyAdds, it.everybodyNames) }
    }

    fun may(cid: String, wish: Wish, who: String = a.username): Boolean {
        val roles = of(cid) ?: return true
        return who in roles.admins || wish == Wish.Add && roles.everybodyAdds || wish == Wish.Name && roles.everybodyNames
    }

    internal fun must(cid: String, wish: Wish) { if (!may(cid, wish)) throw LiChatException(ONLY_ADMINS) }

    /** Whose LiChat (one device is enough) does not know roles yet. */
    fun tooOld(cid: String): List<String> = synchronized(a.lock) {
        if (a.turnOf(cid) == null) return emptyList()
        val knowing = a.device.knowingRoles(cid.unhex()).map { b64(it) }.toSet()
        a.device.identities(cid.unhex()).filter { b64(it.key) !in knowing }.map { it.user }.distinct().sorted()
    }

    // ------------------------------------------------------------------------------------------ changing them

    /** What is not named stays. The first time: I am an administrator, everybody may add and change the name as before. */
    fun set(cid: String, admins: Collection<String>? = null, everybodyAdds: Boolean? = null, everybodyNames: Boolean? = null) {
        val old = tooOld(cid)
        if (old.isNotEmpty()) throw LiChatException(and(old.map { if (it == a.username) "Dein anderes Gerät" else a.display(it) }) +
            (if (old.size == 1) " hat" else " haben") + " noch eine ältere Version von LiChat. Verwalter gibt es hier erst nach dem Update.")
        a.change(cid) {
            val before = of(cid)
            val now = before ?: GroupRoles(listOf(a.username), true, true)
            val after = GroupRoles((admins ?: now.admins).filter { it in a.members(cid) }.distinct().sorted(), everybodyAdds ?: now.everybodyAdds, everybodyNames ?: now.everybodyNames)
            if (after == before) return@change null
            if (after.admins.isEmpty()) throw LiChatException("Eine Gruppe mit Verwaltern braucht mindestens einen. Mach zuerst jemand anderen zum Verwalter.")
            plan(cid, before, after)
        }
    }

    fun make(cid: String, name: String) = set(cid, (of(cid)?.admins ?: listOf(a.username)) + name)
    fun take(cid: String, name: String) = set(cid, of(cid)?.admins.orEmpty() - name)

    /** Everybody may do everything again. */
    fun end(cid: String) { a.change(cid) { of(cid)?.let { plan(cid, it, null) } } }

    private fun plan(cid: String, before: GroupRoles?, after: GroupRoles?): Account.Plan {
        val commit = if (after == null) a.device.endRoles(cid.unhex()) else a.device.setRoles(cid.unhex(), Roles(after.admins, after.everybodyAdds, after.everybodyNames))
        return Account.Plan(commit, a.targets(cid), a.rosterCopy(cid), lines = lines(a.username, before, after, inside(cid)))
    }

    /** What everybody reads about it. Who came or went has lines of their own. */
    private fun lines(by: String, before: GroupRoles?, after: GroupRoles?, here: Set<String>): List<String> {
        if (after == before) return emptyList()
        val me = by == a.username
        val who = a.display(by)
        val has = if (me) "Du hast" else "$who hat"
        val administers = if (me) "Du verwaltest" else "$who verwaltet"
        if (after == null) return listOf("$has die Verwalter abgeschafft. Hier dürfen wieder alle alles ändern.")
        val was = before ?: GroupRoles(emptyList(), true, true)
        val changed = if (me) "das hast du geändert" else "das hat $who geändert"
        fun may(what: String, everybody: Boolean) = "$what dürfen jetzt ${if (everybody) "alle" else "nur noch die Verwalter"}."
        return (after.admins - was.admins.toSet()).sortedWith(compareBy({ it != by }, { it })).map { if (it == by) "$administers diese Gruppe jetzt." else "$has ${if (it == a.username) "dich" else a.display(it)} zum Verwalter gemacht." } +
            (was.admins - after.admins.toSet()).filter { it in here }.sorted().map { if (it == by) noMore(by) else "${if (it == a.username) "Du bist" else "${a.display(it)} ist"} nicht mehr Verwalter, $changed." } +
            listOfNotNull(may("Personen hinzufügen", after.everybodyAdds).takeIf { after.everybodyAdds != was.everybodyAdds },
                may("Name und Bild der Gruppe ändern", after.everybodyNames).takeIf { after.everybodyNames != was.everybodyNames })
    }

    private fun noMore(by: String) = (if (by == a.username) "Du verwaltest" else "${a.display(by)} verwaltet") + " diese Gruppe nicht mehr."

    /** Under the lock: [by] leaves – that they gave up the office for it goes without saying. */
    internal fun unsay(cid: String, by: String) {
        val all = a.chat(cid).getJSONArray("messages")
        val last = all.optJSONObject(all.length() - 1) ?: return
        if (last.optBoolean("system") && last.optString("text") == noMore(by)) all.remove(all.length() - 1)
    }

    /** Under the lock, after a change of somebody else: the lines about it. */
    internal fun said(cid: String, by: String, before: GroupRoles?): List<String> =
        if (a.chat(cid).optString("removed").isNotEmpty() || a.turnOf(cid) == null) emptyList() else lines(by, before, of(cid), inside(cid)).onEach { a.system(a.chat(cid), it) }

    // ------------------------------------------------------------------------------------------ leaving

    /** Who is in the group, also when I have left it already (members() says only me then). */
    internal fun inside(cid: String): Set<String> = synchronized(a.lock) { if (a.turnOf(cid) != null) a.device.members(cid.unhex()).toSet() else emptySet() }

    /** Who gets the office if I leave now and name nobody – null: I have none, or am not the only one. */
    fun successor(cid: String): String? {
        if (of(cid)?.admins != listOf(a.username)) return null
        val gone = a.strings(a.chat(cid).optJSONArray("gegangen"))
        return inside(cid).sorted().firstOrNull { it != a.username && it !in gone }
    }

    /** Before the goodbye. In the order of the server: two who leave at once cannot leave a group without an administrator. */
    internal fun giveUp(cid: String, next: String? = null): Boolean = a.change(cid, leaving = true) {
        val before = of(cid)
        val others = inside(cid) - a.username
        if (before == null || a.username !in before.admins || others.isEmpty()) return@change null
        var left = before.admins - a.username
        if (left.isEmpty() || next in others) left = (left + (next?.takeIf { it in others } ?: successor(cid) ?: others.min())).distinct()
        plan(cid, before, before.copy(admins = left.sorted()))
    }

    /** „I leave“ – with my signature under it where there are roles. */
    internal fun farewell(cid: String): JSONObject = JSONObject().put("t", "verlassen").apply {
        synchronized(a.lock) { if (of(cid) != null) put("abschied", b64(a.device.goodbye(cid.unhex()))) }
    }

    /** Under the lock. */
    internal fun heard(cid: String, sender: String, said: Any?) {
        if (said !is String || said.length >= 1000) return
        val by = runCatching { a.device.goodbyeOf(cid.unhex(), unb64(said)) }.getOrNull()
        if (by == sender) (a.chat(cid).optJSONObject("abschiede") ?: JSONObject().also { a.chat(cid).put("abschiede", it) }).put(sender, said)
    }

    /** In a group with roles: with their goodbye the first of those here does it, without one the first administrator. */
    internal fun takeOut(cid: String, names: Set<String>) {
        for (name in names.sorted()) {
            val goodbye: String?
            val mine = synchronized(a.lock) {
                goodbye = a.chat(cid).optJSONObject("abschiede")?.optString(name)?.takeIf { it.isNotEmpty() }
                val across = a.fern.isFar(cid)                // the same order for everybody
                val admins = of(cid)?.admins ?: return
                a.chat(cid).getJSONObject("roster").keys().asSequence().filter { goodbye != null || it in admins }.minByOrNull { if (across) a.fern.wholeName(it) else it } == a.username
            }
            if (!mine) continue
            var odd = false
            try {
                val left = a.fern.devicesOf(name)
                a.change(cid) {
                    if (name !in a.members(cid)) return@change null
                    val commit = try { if (goodbye != null) a.device.takeOut(cid.unhex(), unb64(goodbye)) else a.device.removeMembers(cid.unhex(), listOf(name)) }
                        catch (e: CoreException) { if (e is CoreException.NotAllowed) throw e; odd = true; return@change null }
                    Account.Plan(commit, (a.targets(cid) + left).toSortedSet().toList(), a.rosterCopy(cid).apply { remove(name) })
                }
            } catch (_: LiChatException) { continue }           // the only administrator, on the way to hand over ([stillInOffice]), or no connection: later
            // the goodbye is from before a change of theirs: an administrator does it
            if (odd) synchronized(a.lock) { a.chat(cid).optJSONObject("abschiede")?.remove(name); a.save() }
        }
    }

    /** I have left, and was made an administrator at the same moment: on to somebody who is there. */
    private fun stillInOffice() {
        for (cid in synchronized(a.lock) { a.chats.keyList().filter { a.chat(it).optString("removed") == a.username && a.turnOf(it) != null } }) {
            val others = inside(cid) - a.username
            if (a.username !in of(cid)?.admins.orEmpty() || others.isEmpty()) continue
            val roster = JSONObject().put(a.username, JSONArray(listOf(a.deviceId)))        // not kept for a conversation I have left
            for (name in others) {
                val keys = synchronized(a.lock) { a.device.deviceKeys(cid.unhex(), name).map { b64(it) }.toSet() }
                roster.put(name, JSONArray(a.directory(name).filter { b64(it.value) in keys }.keys.sorted()))
            }
            synchronized(a.lock) { a.chat(cid).put("roster", roster) }
            if (giveUp(cid)) a.groupMessage(cid, farewell(cid), null, leaving = true)
        }
    }

    // ------------------------------------------------------------------------------------------ after each fetch

    internal fun keep() {
        if (a.addresses.older) return
        stillInOffice()
        renew()
    }

    /** For the tests: at once, without the pause. */
    internal fun pause() { renewed = System.currentTimeMillis() }
    internal fun again() { renewed = 0; synchronized(a.lock) { later.clear() } }

    /** Says in every group from before that this device knows roles – nobody sees a line about it. */
    private fun renew() {
        if (System.currentTimeMillis() - renewed < PAUSE_MS) return
        var done = 0
        fun lacking(cid: String): Boolean { val me = a.device.identityKey(); return a.device.knowingRoles(cid.unhex()).none { it.contentEquals(me) } }
        for (cid in synchronized(a.lock) { a.visibleChats() }) {
            val now = System.currentTimeMillis()
            if (!synchronized(a.lock) { a.addresses.open(cid) && (a.members(cid).size > 2 || a.chat(cid).optString("title").isNotEmpty()) &&
                    a.chat(cid).getJSONObject("roster").length() > 0 && now - (later[cid] ?: 0) >= LATER_MS && lacking(cid) }) continue
            try { if (a.change(cid) { if (lacking(cid)) Account.Plan(a.device.renewLeaf(cid.unhex()), a.targets(cid), a.rosterCopy(cid)) else null }) done++ }
            catch (e: LiChatException) { synchronized(a.lock) { later[cid] = now } }
            if (done >= AT_ONCE) { renewed = now; return }
        }
    }
}
