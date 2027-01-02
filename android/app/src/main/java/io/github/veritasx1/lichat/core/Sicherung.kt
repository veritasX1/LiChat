package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import uniffi.lichat_core.BackupReader
import uniffi.lichat_core.BackupWriter
import uniffi.lichat_core.CoreException
import uniffi.lichat_core.DateiException
import uniffi.lichat_core.Device
import uniffi.lichat_core.backupCode
import uniffi.lichat_core.backupKey
import uniffi.lichat_core.backupSalt
import uniffi.lichat_core.backupSaltOf
import uniffi.lichat_core.GeraeteStand
import uniffi.lichat_core.checkReturn
import uniffi.lichat_core.geraetePruefen
import uniffi.lichat_core.keyPackageOwner
import java.io.ByteArrayOutputStream
import java.io.File
import java.security.SecureRandom
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.zip.DeflaterOutputStream
import java.util.zip.Inflater

/*
 * The encrypted backup (f164, docs/SICHERUNG.md): one file and a code of 30 digits, the same on both systems. The twin of
 * linux/lichat/sicherung.py – what is in the file and how a device comes back with it stands there.
 *
 * Here the folder is one the person picked in Android's file dialog, so files are only known as [BackupFile].
 */

internal const val RETURN: Byte = 'R'.code.toByte()       // beside WELCOME and MLS
internal const val ASK_AGAIN_S = 7 * 86400L               // who has not taken me in yet is asked again, with fresh key packages
internal const val TRIED_S = 7 * 86400L              // how long I try to do it when their list does not say so yet
private const val MOST_ASKED = 100
private const val DAILY_S = 86400L
private const val KEEP_FILES = 2
private const val SAY_AFTER_S = 3 * 86400L
private const val SPARE = 200L * 1024 * 1024
private const val SMALL = 192 * 1024 * 1024               // the history is read into memory
const val BACKUP_ENDING = ".lichatsicherung"
private val NAME = Regex("LiChat \\d{4}-\\d\\d-\\d\\d \\d\\d\\.\\d\\d\\.\\d\\d" + Regex.escape(BACKUP_ENDING))
private val ID = Regex("[0-9a-f]{16,64}")
private const val WRONG = "Der Sicherungscode passt nicht zu dieser Datei, oder die Datei ist beschädigt."
private const val NO_FILE = "Das ist keine Sicherung von LiChat"
private const val NOT_YET = "Dieses Gerät ist noch nicht fertig gekoppelt. Öffne LiChat auf deinem anderen Gerät, danach geht es."
private const val NOT_WRITTEN = "Die Sicherung ließ sich nicht schreiben"
private const val USED_TEXT = "Mit dieser Datei kommst du nicht mehr in deinen Account: Das Gerät wurde abgemeldet, der Account wurde gelöscht, oder die Sicherung wurde schon einmal benutzt. " +
    "Nach einer Abmeldung kannst du den Verlauf trotzdem wiederherstellen, sobald LiChat hier mit demselben Account eingerichtet ist. Ein gelöschter Account kommt nicht zurück."
internal fun cameBack(name: String) = "$name hat LiChat aus einer Sicherung wiederhergestellt."
internal const val I_CAME_BACK = "Du hast LiChat aus einer Sicherung wiederhergestellt."
/** Of a chat, beside what a linked device gets. */
private val CHAT_KEYS = listOf("title", "bild", "stumm", "angeheftet", "gelesen_mid", "archiviert", "ton", "lesebestaetigungen", "removed", "geloescht", "ordnung", "draussen")
/** Of the profile: what belongs to this device alone, and in a backup it does not. */
private val OWN_AGAIN = listOf("geraete_ok", "listen", "liste", "geraetename", "zustellung", "zustellschluessel", "zustellung_gehoert", LIST_UNSEEN)

/** Back out of a backup, and nobody has said yet which of the other devices are theirs: {stand: „frage“ or „raeumt“, geraete, am}. */
internal const val RETURNING = "rueckkehr_offen"
/** Those signed out with that answer: out of each conversation before anything is written there. */
internal const val DROPPED = "geraete_hinaus"
/** The door was opened without a list of my own: the first one that comes is looked at (Lists.ownList). Of this device alone. */
internal const val LIST_UNSEEN = "liste_ungesehen"
private const val ALL = "*"
internal const val CONFIRM_FIRST = "Du kannst schon lesen. Zum Schreiben und Telefonieren sieh erst deine Geräte durch."
private const val CLEARING = "LiChat ändert gerade deine Geräteliste. Sobald dein Server erreichbar ist, geht es weiter."
private const val LISTS_DIFFER = "Das kommt vor, wenn der Server selbst aus einer Sicherung zurückgeholt wurde. Geändert ist noch nichts."

/** My server's list does not go with the one in the backup; nothing has been changed. [canLink]: another device is signed in; [canAlone]: the device
 *  in the backup is on the server's list, so it can carry that one on with this device alone. */
class ListsDiffer(val canLink: Boolean, val canAlone: Boolean) : LiChatException(LISTS_DIFFER)

/** Only the history can be had from this file. */
class BackupUsed : LiChatException(USED_TEXT)
/** The person has answered, and still nothing may go out: [why], and what to do. Looked at again with each fetch. */
internal class StaysShut(val why: String, detail: String? = null) : LiChatException(why, detail = detail)

/** A file, wherever Android keeps it. [write], [read]: an open descriptor that belongs to the caller; [read] can be searched in. */
interface BackupFile {
    val name: String
    val size: Long
    fun write(): Int
    fun read(): Int
    fun delete()
}

interface BackupFolder {
    val there: Boolean
    fun files(): List<BackupFile>
    fun create(name: String): BackupFile
}

/** Six groups of five. */
fun shownCode(code: String): String = code.chunked(5).joinToString(" ")

private fun JSONArray?.all(): List<JSONObject> = (0 until (this?.length() ?: 0)).mapNotNull { this!!.optJSONObject(it) }
private fun JSONArray?.names(): List<String> = (0 until (this?.length() ?: 0)).mapNotNull { this!!.opt(it) as? String }
private fun JSONObject.keyList(): List<String> = keys().asSequence().toList()

/** Two histories of one conversation: each message once, in order. [new] wins where both have it. */
internal fun merged(old: List<JSONObject>, new: List<JSONObject>): JSONArray {
    val known = new.map { it.optString("mid") }.filter { it.isNotEmpty() }.toSet()
    val lines = new.filter { it.optString("mid").isEmpty() }.map { it.optDouble("at") to it.optString("text") }.toSet()
    var at = 0.0
    val all = (old.filter { m -> m.optString("mid").let { if (it.isNotEmpty()) it !in known else (m.optDouble("at") to m.optString("text")) !in lines } } + new)
        .map { m -> (m.opt("at") as? Number)?.let { at = it.toDouble() }; at to m }
    return JSONArray(all.sortedBy { it.first }.map { it.second })         // stable
}

private fun attachmentIds(history: JSONObject): Set<String> = history.getJSONObject("chats").let { chats ->
    chats.keyList().flatMap { chats.optJSONObject(it)?.optJSONArray("messages").all() } + history.optJSONObject("notizen")?.optJSONArray("messages").all() }.mapNotNull { it.optJSONObject("anhang")?.opt("id") as? String }.toSet()

private fun roomFor(folder: File, size: Long) {
    if (generateSequence(folder) { it.parentFile }.first { it.exists() }.usableSpace.let { it in 1 until size + SPARE }) throw LiChatException("Dafür ist nicht genug Platz frei")
}

private fun packed(json: String): ByteArray = ByteArrayOutputStream().also { out -> DeflaterOutputStream(out).use { it.write(json.toByteArray()) } }.toByteArray()

/** A backup, checked from end to end. Close it. */
class OpenedBackup internal constructor(source: BackupFile, code: String?, key: ByteArray? = null) : AutoCloseable {
    private val file: BackupReader
    private val parts: List<Triple<UInt, JSONObject, Long>>
    val konto: JSONObject
    internal val history: JSONObject

    init {
        val salt = try { backupSaltOf(source.read()) } catch (e: DateiException) { throw LiChatException(NO_FILE) }
        file = try { BackupReader(source.read(), key ?: backupKey(code.orEmpty(), salt)) } catch (e: DateiException) { throw LiChatException(WRONG) }
        try {
            parts = file.parts().mapIndexedNotNull { i, p -> runCatching { JSONObject(p.head) }.getOrNull()?.let { Triple(i.toUInt(), it, p.size.toLong()) } }
            konto = json("konto")
            history = json("verlauf")
            if (!Regex("[a-z0-9._-]{2,32}").matches(konto.optString("name")) || history.optJSONObject("chats") == null) throw IllegalArgumentException()
        } catch (e: Exception) { file.close(); throw LiChatException(NO_FILE, detail = e.toString()) }
    }

    private fun json(art: String): JSONObject {
        val (number, _, size) = parts.first { it.second.opt("art") == art }
        require(size <= SMALL)
        val inflater = Inflater()
        try {
            inflater.setInput(file.read(number))
            val out = ByteArrayOutputStream()
            val buffer = ByteArray(65536)
            while (!inflater.finished()) {
                val n = inflater.inflate(buffer)
                require(n > 0 || inflater.finished())
                out.write(buffer, 0, n)
                require(out.size() <= SMALL)
            }
            return cleaned(JSONObject(out.toString("UTF-8"))) as JSONObject
        } finally { inflater.end() }
    }

    internal val size: Long get() = parts.sumOf { it.third }

    /** Those [wanted] (ids out of the messages) into [folder]: no name out of the file is ever a path by itself. */
    internal fun attachments(folder: File, wanted: Set<String>, progress: (Float) -> Unit = {}) {
        folder.mkdirs()
        val mine = parts.filter { (_, head, _) -> head.opt("art") == "anhang" && head.opt("id").let { it in wanted && ID.matches(it as String) } }
        val whole = mine.sumOf { it.third }.coerceAtLeast(1)
        var done = 0L
        for ((number, head, size) in mine) {
            val target = File(folder, head.getString("id"))
            if (!target.exists()) {
                val half = File(folder, target.name + ".tmp")
                file.readInto(number, half.path)
                if (!half.renameTo(target)) throw LiChatException("Dafür ist nicht genug Platz frei")
            }
            done += size
            progress(done.toFloat() / whole)
        }
    }

    internal fun stickers(store: StickerStore) {
        val index = runCatching { json("stickerablage") }.getOrNull() ?: return
        store.comeBack(index) { parts.asSequence().filter { (_, head, size) -> head.opt("art") == "sticker" && size <= STICKER_MAX * 2 }.map { file.read(it.first) } }
    }

    override fun close() = file.close()
}

class Backups internal constructor(private val a: Account) {
    // ------------------------------------------------------------------------------------------ writing

    /** Under the lock. */
    private fun history(): JSONObject {
        val archive = a.history(unsent = true)
        val chats = archive.getJSONObject("chats")
        for (cid in chats.keyList()) {
            val chat = a.chat(cid)
            val told = chats.getJSONObject(cid)
            chats.put(cid, JSONObject().apply { for (k in CHAT_KEYS) if (chat.has(k) && !chat.isNull(k)) put(k, chat.get(k)) }
                .put("personen", JSONArray(peopleOf(cid)))
                .put("messages", JSONArray(told.optJSONArray("messages").all().filter { !(onceClosed(it) || it.has("geloescht") || it.has("frist")) }.map {
                    // f145: nothing that vanishes, not even quoted
                    if (it.optJSONObject("antwort")?.optBoolean("verschwindet") != true) it else JSONObject(it.toString()).apply { getJSONObject("antwort").put("text", "") } })))
        }
        archive.put("notizen", a.notes.all(backup = true))
        val profile = archive.getJSONObject("profile")
        for (k in OWN_AGAIN) if (a.profiles.has(k) && !a.profiles.isNull(k)) profile.put(k, a.profiles.get(k))
        a.amendments.toKeep(chats).let { if (it.isNotEmpty()) profile.put(Amendments.KEY, JSONArray(it)) }
        return archive
    }

    private fun onceClosed(m: JSONObject) = m.optJSONObject("anhang")?.optBoolean("einmal") == true && !m.has("geoeffnet")

    private fun peopleOf(cid: String): List<String> {
        val chat = a.chat(cid)
        chat.optJSONArray("wartet")?.let { return it.names() }
        val names = if (chat.optString("removed").isEmpty() && a.turnOf(cid) != null) a.members(cid) else chat.getJSONObject("roster").keyList()
        return (names.toSortedSet() - a.username).toList()
    }

    /** The backup into the new file [target] – whole and checked, or not at all. [key], [salt]: [newCode]. → how many pictures and files are not in it,
     *  because this phone does not have them (never opened, or gone). */
    fun write(target: BackupFile, key: ByteArray, salt: ByteArray, attachments: Boolean = true, progress: (Float) -> Unit = {}): Int {
        var whole = false
        try {
            val sealing = ByteArray(32).also { SecureRandom().nextBytes(it) }
            val konto: JSONObject
            val told: String
            val ids: Set<String>
            val index: JSONObject
            synchronized(a.lock) {
                konto = JSONObject().put("server", a.info.getString("server")).put("name", a.username).put("geraet", a.deviceId).put("zugang", a.server.token)
                    .put("seit", System.currentTimeMillis() / 1000).put("schluessel", b64(sealing)).put("identitaet", b64(a.device.saveBare(sealing)))
                val history = history()
                ids = attachmentIds(history)
                told = history.toString()
                index = JSONObject(a.stickers.index().toString())
            }
            val files = if (attachments) ids.filter { ID.matches(it) }.map { File(File(a.folder, "anhaenge"), it) }.filter { it.isFile }.sortedBy { it.name } else emptyList()
            val all = files.sumOf { it.length() }.coerceAtLeast(1)
            var done = 0L; var inside = 0
            BackupWriter(target.write(), key, salt).use { out ->
                out.add("""{"art": "konto"}""", packed(konto.toString()))
                out.add("""{"art": "verlauf"}""", packed(told))
                out.add("""{"art": "stickerablage"}""", packed(index.toString()))
                val shelves = listOf(index.optJSONArray("meine"), index.optJSONArray("verlauf")) + index.optJSONArray("pakete").all().map { it.optJSONArray("sticker") }
                for (sid in shelves.flatMap { it.all() }.map { it.getString("id") }.distinct())
                    runCatching { a.stickers.data(sid) }.getOrNull()?.let { out.add(JSONObject().put("art", "sticker").put("id", sid).toString(), it) }
                for (file in files) {
                    val size = file.length()
                    if (!file.exists()) continue               // gone meanwhile
                    out.addFile(JSONObject().put("art", "anhang").put("id", file.name).toString(), file.path)
                    done += size; inside++
                    progress(done.toFloat() / all)
                }
                out.finish()
            }
            OpenedBackup(target, null, key).close()             // read once more, from end to end
            whole = true
            return if (attachments) ids.size - inside else 0
        } catch (e: java.io.IOException) { throw LiChatException(NOT_WRITTEN, detail = e.toString()) }
        catch (e: DateiException) { throw LiChatException(NOT_WRITTEN, detail = e.toString()) }
        catch (e: SecurityException) { throw LiChatException(NOT_WRITTEN, detail = e.toString()) }
        finally { if (!whole) runCatching { target.delete() } }
    }

    // by itself: profiles["sicherung"] = {ordner, anhaenge, schluessel, salz, zuletzt, versucht, fehlt_seit, unfertig}

    /** What is set, or null: no backups. */
    val set: JSONObject? get() = synchronized(a.lock) { a.profiles.optJSONObject("sicherung") }

    /** Every day into [folder] (its address); null: no more. The key of the code is kept, never the code. */
    fun set(folder: String?, key: ByteArray? = null, salt: ByteArray? = null, attachments: Boolean = true) = synchronized(a.lock) {
        if (folder == null) a.profiles.remove("sicherung") else {
            val b = a.profiles.optJSONObject("sicherung") ?: JSONObject().put("fehlt_seit", System.currentTimeMillis() / 1000).also { a.profiles.put("sicherung", it) }
            b.put("ordner", folder).put("anhaenge", attachments)
            key?.let { b.put("schluessel", b64(it)) }
            salt?.let { b.put("salz", b64(it)) }
        }
        a.save()
    }

    fun due(nowS: Long = System.currentTimeMillis() / 1000, every: Long = DAILY_S): Boolean = set?.let {
        kotlin.math.abs(nowS - it.optLong("zuletzt")) >= every && kotlin.math.abs(nowS - it.optLong("versucht")) >= minOf(3600, every) } ?: false

    /** Since when there should have been one – the app says so after three days. */
    fun late(nowS: Long = System.currentTimeMillis() / 1000): Long? =
        set?.let { maxOf(it.optLong("zuletzt"), it.optLong("fehlt_seit")) }?.takeIf { it > 0 && nowS - it > SAY_AFTER_S }

    private val writing = Any()

    /** One into the chosen folder, then the older ones go – only mine, and only when the new one is whole. */
    fun backUp(folder: BackupFolder, nowS: Long = System.currentTimeMillis() / 1000, progress: (Float) -> Unit = {}): BackupFile = synchronized(writing) {
        val b = synchronized(a.lock) {
            val b = a.profiles.optJSONObject("sicherung") ?: throw LiChatException("Es ist keine Sicherung eingerichtet")
            b.put("versucht", nowS); a.save()
            JSONObject(b.toString())
        }
        if (!folder.there) throw LiChatException("Der Ordner für die Sicherung ist nicht da")
        // just linked: nobody could come back with that file, my list would be a stranger's to it
        if (a.own.returning) throw LiChatException(shutBecause() ?: CONFIRM_FIRST)
        if (synchronized(a.lock) { a.own.held() } && !a.lists.adopt()) throw LiChatException(NOT_YET)
        if (a.lists.known(a.username) == null && !a.lists.ownList() && a.lists.served(a.username)) throw LiChatException(NOT_YET)
        val salt = unb64(b.getString("salz"))
        // one LiChat was ended in the middle of
        b.optString("unfertig").takeIf { NAME.matches(it) }?.let { half -> folder.files().filter { it.name == half }.forEach { runCatching { it.delete() } } }
        val name = SimpleDateFormat("'LiChat' yyyy-MM-dd HH.mm.ss", Locale.ROOT).format(Date(nowS * 1000)) + BACKUP_ENDING
        synchronized(a.lock) { a.profiles.optJSONObject("sicherung")?.put("unfertig", name); a.save() }
        val target = try { folder.create(name) } catch (e: Exception) { throw LiChatException("Der Ordner für die Sicherung ist nicht da", detail = e.toString()) }
        val without = write(target, unb64(b.getString("schluessel")), salt, b.optBoolean("anhaenge", true), progress)
        synchronized(a.lock) {
            a.profiles.optJSONObject("sicherung")?.let { it.put("zuletzt", nowS).put("groesse", target.size).put("fehlen", without); it.remove("unfertig"); a.save() }
        }
        val mine = folder.files().filter { NAME.matches(it.name) }.sortedBy { it.name }.filter { f -> runCatching { backupSaltOf(f.read()).contentEquals(salt) }.getOrDefault(false) }
        mine.dropLast(KEEP_FILES).forEach { runCatching { it.delete() } }
        target
    }

    // ------------------------------------------------------------------------------------------ coming back

    private fun step(vararg done: Pair<String, Any>) = synchronized(a.lock) {
        a.profiles.optJSONObject("rueckkehr")?.let { back -> done.forEach { (k, v) -> back.put(k, v) } }
        a.save()
    }

    private fun waitingChats() = a.chats.keyList().filter { a.chat(it).has("wartet") }

    /** The steps that are left; each may be done again. Then, once a week, whoever has not taken me in yet is asked again. */
    internal fun keepComingBack(nowS: Long = System.currentTimeMillis() / 1000) {
        listGone()
        val back = synchronized(a.lock) { a.profiles.optJSONObject("rueckkehr").takeIf { a.profiles.optJSONObject(RETURNING)?.optString("stand") != "frage" } } ?: return
        a.server.lifted { goOn(back, nowS) }
    }

    /** There is no list of my devices any more, and no backup it could come from (Account.knowsMine): who is signed in, says the server; which of
     *  them are mine, says the person. Until then nothing goes out. */
    private fun listGone() {
        fun stand() = synchronized(a.lock) { a.profiles.optJSONObject(RETURNING)?.optString("stand").takeIf { !a.profiles.has("rueckkehr") } }
        if (stand() == LIST_GONE) {
            val others = (a.directory(a.username).values.map { b64(it) } + a.lists.namedNow()).toSet() - b64(a.device.identityKey())          // a set: minus takes one out of a list only once
            synchronized(a.lock) {
                if (others.isEmpty()) { a.profiles.remove(RETURNING); unseen(); a.own.readAside() } else a.profiles.put(RETURNING, JSONObject().put("stand", "frage").put("geraete", JSONArray(others.distinct().sorted())))
                a.save()
            }
        } else if (stand() == "raeumt") a.server.lifted { carriedOut(null, true) }
    }

    /** Which of my devices the server and the backup name: to be looked at before anything goes out. Null: nothing to ask. */
    fun returned(): Pair<Long, List<String>>? = synchronized(a.lock) {
        a.profiles.optJSONObject(RETURNING)?.takeIf { it.optString("stand") == "frage" }?.let { it.optLong("am") to a.strings(it.optJSONArray("geraete")) }
    }

    /** One of them, as far as anybody knows it: devices have no names outside. [saved]: the backup itself names it. [since] is only what the
     *  server says; 0: not signed in any more. */
    class ReturnDevice(val key: String, val since: Long, val saved: Boolean = false, /** Turned up while the person was answering. */ val fresh: Boolean = false,
        /** What is chosen to begin with: a fresh one goes unless the person keeps it, the others stand as answered before. */ val off: Boolean = fresh)
    fun returnDevices(): List<ReturnDevice> {
        val asked = returned()?.second ?: return emptyList()
        val numbers = a.directory(a.username).entries.associate { b64(it.value) to it.key }
        val since = a.jsons(a.server.call("GET", "/v1/devices").optJSONArray("devices")).associate { it.optString("device") to it.optLong("created") }
        val saved = synchronized(a.lock) { a.strings(a.profiles.optJSONObject(RETURNING)?.optJSONArray("gesichert")) }
        val (fresh, off) = synchronized(a.lock) { a.strings(a.profiles.optJSONObject(RETURNING)?.optJSONArray("neu")) to a.own.dropped() }
        return asked.map { ReturnDevice(it, numbers[it]?.let { n -> since[n] } ?: 0L, it in saved, it in fresh, it in fresh || it in off) }
            .sortedWith(compareBy<ReturnDevice> { !it.fresh }.thenBy { it.saved }.thenByDescending { it.since })
    }

    private fun unseen() { if (a.lists.known(a.username) == null) a.profiles.put(LIST_UNSEEN, true) }

    /** Of those [on] my list, whom the person said no to, or who was taken off it before. */
    internal fun refused(on: Set<String>): Set<String> = synchronized(a.lock) { a.own.dropped().let { if (ALL in it) on else on intersect (it + a.own.takenOff().keys) } }

    /** The answer counts only for those the person was shown: with another one among those [on] my list it is asked once more, beside those they
     *  keep. Until then everything stays shut. True: asked again. */
    internal fun askAnew(on: Collection<String>): Boolean = synchronized(a.lock) {
        val off = a.own.dropped()
        if (ALL in off) return false                          // „Nur dieses Gerät verwenden“: nobody else stays anyhow
        val self = b64(a.device.identityKey()); val kept = a.strings(a.profiles.optJSONArray("geraete_ok")).toSet() - self
        val fresh = (on.toSet() - self - kept - off - a.own.takenOff().keys).sorted()
        if (fresh.isEmpty()) return false
        val open = a.profiles.optJSONObject(RETURNING) ?: JSONObject().also { a.profiles.put(RETURNING, it) }
        open.put("stand", "frage").put("geraete", JSONArray((kept + fresh).sorted())).put("neu", JSONArray(fresh)).remove("grund")
        a.save()
        true
    }

    /** „Das sind meine Geräte“: [mine] of those asked about. The others are signed out and off my list before the first word goes out. None of them:
     *  that is „Nur dieses Gerät verwenden“, so that nobody can have it asked for ever. */
    fun confirmDevices(mine: Collection<String>) {
        synchronized(a.lock) {
            val open = a.profiles.optJSONObject(RETURNING)?.takeIf { it.optString("stand") == "frage" } ?: return
            val asked = a.strings(open.optJSONArray("geraete"))
            a.profiles.put("geraete_ok", JSONArray((asked.filter { it in mine } + b64(a.device.identityKey())).distinct().sorted()))
            val off = a.own.dropped() - mine.toSet() + asked.filter { it !in mine } + setOfNotNull(ALL.takeIf { asked.isNotEmpty() && asked.none { it in mine } })
            if (off.isEmpty()) a.profiles.remove(DROPPED) else a.profiles.put(DROPPED, JSONArray(off.sorted()))
            open.put("stand", "raeumt").remove("geraete"); open.remove("neu")          // "gesichert" stays, it may have to be asked again (askAnew)
            a.save()
        }
        keepComingBack()
    }

    /** Whoever the person said no to, signed out at the server. → their keys */
    private fun signOut(off: List<String>, old: Device?): Set<String> {
        if (off.isEmpty()) return emptySet()
        val keep = setOfNotNull(b64(a.device.identityKey()), old?.let { b64(it.identityKey()) })
        val out = a.directory(a.username).filterValues { b64(it).let { k -> k !in keep && (ALL in off || k in off) } }
        for (id in out.keys) try { a.server.call("DELETE", "/v1/devices/$id") } catch (e: LiChatException) { if (!refused(e)) throw e }
        return out.values.map { b64(it) }.toSet()
    }

    /** What the person said about my devices, done: first signed out – they can write nothing then, on my list neither –, then off my list. Only then
     *  this device speaks again. Another answer meanwhile, on another thread: from the beginning, that one holds. [listed]: this device stood on
     *  my list already. False: asked once more, or still to do. */
    private fun carriedOut(old: Device?, listed: Boolean): Boolean {
        fun said() = a.profiles.optJSONObject(RETURNING)?.optString("stand") to listOf("geraete_ok", DROPPED).map { a.strings(a.profiles.optJSONArray(it)) }
        var written = listed
        repeat(5) {
            val before = synchronized(a.lock) { said() }; val off = before.second[1]
            if (before.first == "frage") return false
            if (before.first == null && written) return true
            val from = old.takeIf { !written }
            val out = try {
                a.lists.asSaid(from, look = true)          // first: a device that is not on my list itself signs nobody out, or nobody could let it in any more
                signOut(off, old).also { if (!a.lists.asSaid(from)) return false }
            } catch (e: StaysShut) {
                synchronized(a.lock) { a.profiles.optJSONObject(RETURNING)?.takeIf { it.optString("grund") != e.why }?.let { it.put("grund", e.why); a.save() } }
                throw e
            }
            if (!written) { step("liste" to true); written = true }
            synchronized(a.lock) {
                val now = said()
                if (now.first == "frage") return false
                if (now.second == before.second) {
                    if (ALL in off) a.profiles.put(DROPPED, JSONArray((off - ALL + a.own.takenOff().keys + out).distinct().sorted()))
                    a.profiles.remove(RETURNING); unseen(); a.own.readAside(); a.save()
                    return true
                }
            }
        }
        return false
    }

    private fun goOn(back: JSONObject, nowS: Long) {
        Device.load(unb64(back.getString("alt")), unb64(back.getString("schluessel"))).use { old ->
            if (!back.optBoolean("vorrat")) {
                a.addresses.first()
                val (packages, reserve) = synchronized(a.lock) { (a.device.keyPackages(SUPPLY.toUInt()) to a.device.lastResortKeyPackage()).also { a.save() } }
                a.server.call("POST", "/v1/key-packages", JSONObject().put("key_packages", JSONArray(packages.map { b64(it) })))
                a.server.call("PUT", "/v1/key-packages/last-resort", JSONObject().put("key_package", b64(reserve)))
                synchronized(a.lock) { a.profiles.put("vorrat_kann", ABLE) }
                step("vorrat" to true)
            }
            if (!carriedOut(old, back.optBoolean("liste"))) return
            if (!back.optBoolean("abgemeldet")) {
                try { Server(a.server.url, back.getString("zugang")).call("DELETE", "/v1/devices/me") }
                catch (e: LiChatException) { if (e.status != 401 && e.status != 404) throw e }
                step("abgemeldet" to true, "zugang" to "")
            }
            val waiting = synchronized(a.lock) { waitingChats() }
            if (waiting.isEmpty() && back.optLong("gefragt") != 0L) synchronized(a.lock) { a.profiles.remove("rueckkehr"); a.save() }          // the old key is not needed any more
            else if (kotlin.math.abs(nowS - back.optLong("gefragt")) >= ASK_AGAIN_S) ask(old, nowS)
        }
    }

    internal fun keepOn() = keepComingBack()

    /** „Take me in again“ to everybody in a conversation that waits, and to my other devices. */
    private fun ask(old: Device, nowS: Long) {
        val people = synchronized(a.lock) { waitingChats().flatMap { a.chat(it).optJSONArray("wartet").names() }.toSortedSet() }
        val to = sortedSetOf<String>()
        var missing = false
        for (name in listOf(a.username) + people) try {
            val there = a.directory(name).keys - a.deviceId
            if (far(name)) synchronized(a.lock) {             // whose they are, for the way there (Elsewhere.parts)
                val known = a.profiles.optJSONObject("fern_personen") ?: JSONObject().also { a.profiles.put("fern_personen", it) }
                there.forEach { known.put(it, name) }
            }
            to += there
        } catch (e: LiChatException) {
            if (!far(name) && !refused(e)) throw e
            missing = true
        }
        val packet = synchronized(a.lock) { old.handOver(a.device, nowS.toULong()).also { a.save() } }          // the private halves of the packages in it
        if (to.isNotEmpty()) a.fern.post(to.toList(), b64(byteArrayOf(RETURN) + packet))
        step("gefragt" to nowS - if (missing) ASK_AGAIN_S - 3600 else 0)        // somebody's server out of reach: once more in an hour
    }

    /** Asks everybody now, whenever that was done last. */
    internal fun askAgain(nowS: Long = System.currentTimeMillis() / 1000) {
        val back = synchronized(a.lock) { a.profiles.optJSONObject("rueckkehr").takeIf { !a.own.returning } } ?: return
        Device.load(unb64(back.getString("alt")), unb64(back.getString("schluessel"))).use { ask(it, nowS) }
    }

    /** Answered already, and still shut: why. Null: the question is open, or nothing is shut. */
    fun shutBecause(): String? = synchronized(a.lock) { if (a.own.returning && returned() == null) waitingText("") else null }

    /** Why nothing can be written here yet – or null. */
    fun waitingText(cid: String): String? = synchronized(a.lock) {
        if (a.own.returning && cid != NOTES) return if (returned() != null) CONFIRM_FIRST else a.profiles.getJSONObject(RETURNING).optString("grund").ifEmpty { CLEARING }
        val waits = a.chats.optJSONObject(cid)?.optJSONArray("wartet")?.names() ?: return null
        if (waits.isEmpty()) "In diesem Gespräch ist niemand mehr."
        else "Dieses Gespräch wartet noch, bis ${if (waits.size == 1) a.display(waits[0]) else "jemand aus der Gruppe"} wieder online ist. Dann kannst du hier schreiben."
    }

    /** Whether [beginAnew] can help here. */
    fun canBeginAnew(cid: String): Boolean = synchronized(a.lock) { (a.chats.optJSONObject(cid)?.optJSONArray("wartet")?.length() ?: 0) > 0 }

    internal fun mayWrite(cid: String) { waitingText(cid)?.let { throw LiChatException(it) } }

    /** A new conversation with the same people, the history goes along: nobody is left who could take me in. → its id */
    fun beginAnew(cid: String): String {
        val (waits, title) = synchronized(a.lock) { a.chat(cid).let { it.optJSONArray("wartet").names() to it.optString("title") } }
        if (waits.isEmpty()) throw LiChatException("Dieses Gespräch wartet auf niemanden")
        val new = a.start(waits, title)
        synchronized(a.lock) { moveHistory(cid, new); a.save() }
        return new
    }

    private val moved = java.util.concurrent.ConcurrentHashMap<String, String>()
    /** Where a conversation goes on: somebody may just be looking at the one it was before. */
    fun nowIn(cid: String): String = moved[cid] ?: cid

    private fun moveHistory(cid: String, new: String) {
        moved[cid] = new
        val old = a.chats.remove(cid) as? JSONObject ?: return
        a.amendments.moved(cid, new)
        val chat = a.chat(new)
        chat.put("messages", merged(old.optJSONArray("messages").all(), chat.optJSONArray("messages").all()))
        for (k in CHAT_KEYS) if (k !in setOf("removed", "geloescht", "ordnung") && old.has(k) && !old.isNull(k) && (!chat.has(k) || chat.isNull(k) || chat.opt(k) == "")) chat.put(k, old.get(k))
    }

    /** Under the lock. Joined a new conversation with just one person, while the one with them waits (both of us came back at once): one goes on in the other. */
    internal fun waitedFor(cid: String) {
        val person = (a.members(cid) - a.username).singleOrNull() ?: return
        val old = a.chats.keyList().firstOrNull { c -> a.chat(c).let { it.optJSONArray("wartet")?.names() == listOf(person) && it.optString("title").isEmpty() } } ?: return
        moveHistory(old, cid)
        a.aside.add(News(cid, News.Kind.Replaced, text = old))
    }

    // ------------------------------------------------------------------------------------------ somebody came back

    private fun returners() = a.profiles.optJSONArray("rueckkehrer").all()

    /** Under the lock: kept, and done after the fetch ([owedReturns]). Whose old key I share no conversation with is nothing to me. */
    internal fun heardReturn(packet: ByteArray) {
        val told = checkReturn(packet)
        if (told.newKey.contentEquals(a.device.identityKey())) return
        val new = b64(told.newKey)
        val entry = JSONObject().put("paket", b64(packet)).put("neu", new).put("seit", System.currentTimeMillis() / 1000)
        val kept = returners().filter { it.optString("neu") != new }
        // whose old key I share no conversation with may still be a device of mine; anybody else's is the first to go when there are too many
        a.profiles.put("rueckkehrer", JSONArray((if (nameOf(told.old) != null) kept + entry else listOf(entry) + kept).takeLast(MOST_ASKED)))
    }

    private fun nameOf(key: ByteArray): String? = a.device.conversations().flatMap { raw -> a.device.identities(raw).filter { it.key.contentEquals(key) }.map { it.user } }.toSet().singleOrNull()

    internal fun owedReturns() {
        for (entry in synchronized(a.lock) { returners() }) {
            val done = try { takeBack(unb64(entry.getString("paket"))) } catch (e: LiChatException) {
                if (!refused(e) && e !is OlderLiChat) continue              // no connection: with the next fetch, the others all the same
                false
            }
            if (done || System.currentTimeMillis() / 1000 - entry.optLong("seit") > TRIED_S) synchronized(a.lock) {
                a.profiles.put("rueckkehrer", JSONArray(returners().filter { it.optString("neu") != entry.optString("neu") }))
                a.save()
            }
        }
    }

    /** That device in the place of its old one, in every conversation. False: their list does not say so (yet). */
    private fun takeBack(whole: ByteArray): Boolean {
        val told = checkReturn(whole)
        val name = synchronized(a.lock) { nameOf(told.old) }
        if (name == null) {              // done already, by whoever was quicker – or a device of mine that was in no conversation yet
            if (b64(told.newKey) !in a.strings(a.profiles.optJSONArray("zurueck_gesagt"))) myOtherCameBack(told.old, told.newKey)
            return true
        }
        if (name == a.username) return myOtherCameBack(told.old, told.newKey)
        if (!a.lists.changedOver(name, told.old, told.newKey)) return false
        val listed = a.directory(name)
        val device = listed.entries.firstOrNull { it.value.contentEquals(told.newKey) }?.key ?: return false
        val byName = told.keyPackages.associateBy { keyPackageOwner(it).identity }
        for (cid in synchronized(a.lock) { a.chats.keyList().filter { a.chat(it).optString("removed").isEmpty() && a.turnOf(it) != null } }) {
            val conversation = cid.unhex()
            fun here() = a.device.deviceKeys(conversation, name)
            if (synchronized(a.lock) { here().none { it.contentEquals(told.old) } }) continue
            val packet = byName[if (a.fern.isFar(cid)) a.fern.wholeName(name) else name] ?: continue         // not from here: whoever holds the other form does it
            val line = cameBack(a.display(name))
            val changed = a.change(cid) {
                val here = here()
                if (here.none { it.contentEquals(told.old) } || here.any { it.contentEquals(told.newKey) }) null else {
                    a.addresses.fits(cid, listOf(name to packet))
                    val roster = a.rosterCopy(cid)
                    roster.put(name, JSONArray((a.strings(roster.optJSONArray(name)).filter { it in listed } + device).toSortedSet().toList()))
                    val rest = roster.keyList().flatMap { a.strings(roster.optJSONArray(it)) }.toSortedSet() - device - a.deviceId
                    val started = a.device.replaceDevice(conversation, told.old, packet, whole)
                    Account.Plan(started.conversation, rest.toList(), roster, started.welcome, listOf(device), listOf(line), "alles")
                }
            }
            if (changed) synchronized(a.lock) { a.aside.add(News(cid, News.Kind.System, text = line, received = System.currentTimeMillis() / 1000.0)) }
        }
        return true
    }

    /** Another device of mine: my list says which are mine, it comes in like a linked one and gets what came since. And I am told – whoever has
     *  the file and the code could have done that. */
    private fun myOtherCameBack(old: ByteArray, new: ByteArray): Boolean {
        if (!a.lists.ownList()) return false
        val mine = a.lists.known(a.username)?.devices ?: return false
        if (mine.none { it.contentEquals(new) } || mine.any { it.contentEquals(old) }) return false
        a.syncOwnDevices()
        val device = a.directory(a.username).entries.firstOrNull { it.value.contentEquals(new) }?.key
        a.ownGroup()
        device?.let { a.giveHistory(it) }
        synchronized(a.lock) {
            val said = a.strings(a.profiles.optJSONArray("zurueck_gesagt"))
            if (b64(new) !in said) {             // it asks again every week while somebody has not taken it in: told once
                a.profiles.put("zurueck_gesagt", JSONArray((said + b64(new)).takeLast(MOST_ASKED)))
                a.profiles.put("wiederhergestellt", JSONObject().put("at", System.currentTimeMillis() / 1000).put("geraet", device ?: ""))
                a.aside.add(News(null, News.Kind.CameBack, text = device ?: ""))
            }
            a.save()
        }
        return true
    }

    /** A device of mine came back out of a backup, and nobody has said yet that it was them. → (when, which device) */
    val otherCameBack: Pair<Long, String>? get() = synchronized(a.lock) { a.profiles.optJSONObject("wiederhergestellt")?.let { it.optLong("at") to it.optString("geraet") } }
    fun itWasMe() = synchronized(a.lock) { a.profiles.remove("wiederhergestellt"); a.save() }

    /** Under the lock. After a change by somebody else: a device out and another one of that person in at one stroke is one that came back.
     *  I say it myself – that device could keep it to itself. */
    internal fun saySwapped(cid: String, before: Set<Pair<String, String>>): List<News> {
        val now = a.lists.inside(cid)
        if (now.isEmpty() || before.isEmpty()) return emptyList()
        return ((before - now).map { it.first }.toSet() intersect (now - before).map { it.first }.toSet()).sorted().map { name ->
            val text = if (name == a.username) I_CAME_BACK else cameBack(a.display(name))
            a.system(a.chat(cid), text)
            News(cid, News.Kind.System, text = text)
        }
    }

    // ------------------------------------------------------------------------------------------ only the history

    /** „Verlauf einspielen“: into the account that is here, nothing twice. → how many messages came. */
    fun addHistory(source: BackupFile, code: String, progress: (Float) -> Unit = {}): Int = OpenedBackup(source, code).use { opened ->
        opened.konto.getString("name").let { if (it != a.username) throw LiChatException("Die Sicherung gehört zu einem anderen Account ($it)") }
        roomFor(a.folder, opened.size)
        val chats = opened.history.getJSONObject("chats")
        opened.attachments(File(a.folder, "anhaenge"), attachmentIds(opened.history), progress)
        var count = 0
        synchronized(a.lock) {
            for (cid in chats.keyList()) {
                val chat = chats.optJSONObject(cid) ?: continue
                val people = chat.optJSONArray("personen").names()
                val known = a.chats.has(cid)
                val here = if (a.chats.has(cid)) cid else a.visibleChats().firstOrNull { c -> people.size == 1 && chat.optString("title").isEmpty() && a.personOf(c) == people[0] } ?: cid.also {
                    a.chats.put(cid, JSONObject().put("title", "").apply { for (k in CHAT_KEYS) if (chat.has(k) && !chat.isNull(k)) put(k, chat.get(k)) }
                        .put("roster", JSONObject().apply { people.forEach { put(it, JSONArray()) } }).put("messages", JSONArray())
                        .apply { if (!has("removed")) put("wartet", JSONArray(people)) })
                }
                // „… nicht bestätigt“ is what each device says for itself, by its own clock: this one has said it, or has no reason to (3e347a73)
                val came = chat.optJSONArray("messages").all().filter { !known || !it.optBoolean("frage") }.onEach { a.waitsForTap(it) }
                a.readSoFar(a.chat(here), JSONArray(came))
                val before = a.chat(here).getJSONArray("messages")
                val all = merged(came, before.all())
                count += all.length() - before.length()
                a.chat(here).put("messages", all)
            }
            opened.history.optJSONObject("profile")?.optJSONObject("people")?.let { pictures ->
                val mine = a.profiles.optJSONObject("people") ?: JSONObject().also { a.profiles.put("people", it) }
                for (name in pictures.keyList()) if (!mine.has(name)) mine.put(name, pictures.get(name))
            }
            count += a.notes.takeBackup(opened.history.optJSONObject("notizen"))
            a.putRight()
            a.save()
        }
        opened.stickers(a.stickers)
        count
    }

    companion object {
        /** The code to be shown once, and what is kept of it. */
        class Code(val code: String, val key: ByteArray, val salt: ByteArray)
        fun newCode(): Code { val code = backupCode(); val salt = backupSalt(); return Code(code, backupKey(code, salt), salt) }

        /** My list on the server beside the one in the backup, before anything is signed in. → what holds now; null: there is none.
         *  What the server lacks and the backup has, it gets again. */
        private fun checkedList(server: Server, name: String, old: ByteArray, profile: JSONObject, alone: Boolean): Pair<GeraeteStand, List<ByteArray>>? {
            val way = "/v1/users/$name/geraeteliste"
            fun theirs(): List<ByteArray>? {
                val all = mutableListOf<ByteArray>()
                while (true) {
                    val answer = try { server.call("GET", "$way?ab=${1 + all.size}") } catch (e: LiChatException) { if (refused(e)) return null else throw e }
                    val more = try { answer.getJSONArray("eintraege").let { l -> (0 until l.length()).map { unb64(l.getString(it)) } } } catch (e: Exception) { throw LiChatException("Der Server hat nicht richtig geantwortet.", detail = e.toString()) }
                    all += more
                    if (more.isEmpty() || all.size >= answer.optInt("letzter")) return all
                }
            }
            fun checked(known: GeraeteStand?, entries: List<ByteArray>, by: List<ByteArray>) =
                (try { geraetePruefen(name, known, entries, by) } catch (e: CoreException) { null })?.takeIf { s -> s.devices.any { it.contentEquals(old) } }
            val saved = profile.optJSONArray("liste")?.let { l -> (0 until l.length()).map { unb64(l.getString(it)) } }.orEmpty()
            var there = theirs()
            fun differ(): Nothing {
                val others = server.call("GET", "/v1/devices").optJSONArray("devices")?.length() ?: 0
                throw ListsDiffer(others > 1, there.orEmpty().let { it.isNotEmpty() && checked(null, it, emptyList()) != null })
            }
            if (alone) return there.orEmpty().let { l -> if (l.isEmpty()) null else checked(null, l, emptyList())?.let { it to l } } ?: differ()
            if (saved.isEmpty()) return if (there.isNullOrEmpty()) null else checked(null, there!!, listOf(old))?.let { it to there!! } ?: differ()
            val known = try { geraetePruefen(name, null, saved, emptyList()) } catch (e: CoreException) { differ() }
            for (start in (there ?: differ()).size until saved.size step 200)
                try { server.call("POST", "/v1/geraeteliste", JSONObject().put("eintraege", JSONArray(saved.subList(start, minOf(start + 200, saved.size)).map { b64(it) }))) }
                catch (e: LiChatException) { if (refused(e)) differ() else throw e }
            if (there!!.size < saved.size) there = theirs() ?: differ()
            return if (there!!.size < saved.size) differ() else checked(known, there!!, emptyList())?.let { it to there!! } ?: differ()
        }

        /** The account out of a backup, on a device without LiChat. [BackupUsed]: only the history can be had from it. [ListsDiffer]: nothing has
         *  happened, the person chooses; [alone] is „Nur dieses Gerät verwenden“: the server's list goes on with this device and nobody else. */
        fun comeBack(folder: File, source: BackupFile, code: String, progress: (Float) -> Unit = {}, alone: Boolean = false, newKey: () -> ByteArray): Account {
            if (File(folder, "account.json").exists()) throw LiChatException("Hier gibt es schon einen Account")
            OpenedBackup(source, code).use { opened ->
                val konto = opened.konto
                val name = konto.getString("name")
                val url: String; val token: String; val home: String?; val before: String
                try {
                    url = checkServer(konto.getString("server")); token = konto.getString("zugang"); before = konto.getString("geraet")
                    home = Device.load(unb64(konto.getString("identitaet")), unb64(konto.getString("schluessel"))).use { it.home() }
                } catch (e: Exception) { throw LiChatException(NO_FILE, detail = e.toString()) }
                val oldKey = Device.load(unb64(konto.getString("identitaet")), unb64(konto.getString("schluessel"))).use { it.identityKey() }
                val profile = opened.history.optJSONObject("profile") ?: JSONObject()
                val server = Server(url, token)
                fun <T> asOld(job: () -> T): T = try { job() } catch (e: LiChatException) { throw if (e.status == 401) BackupUsed() else e }
                asOld { server.call("GET", "/v1/devices") }                // before anything big is unpacked
                val list = asOld { checkedList(server, name, oldKey, profile, alone) }
                folder.mkdirs()
                roomFor(folder, opened.size)
                val chats = opened.history.getJSONObject("chats")
                for (cid in chats.keyList()) {
                    val chat = chats.optJSONObject(cid) ?: run { chats.remove(cid); null } ?: continue
                    val people = chat.optJSONArray("personen").names()
                    chat.remove("personen")
                    chat.put("roster", JSONObject().apply { people.forEach { put(it, JSONArray()) } })
                    if (!chat.has("title")) chat.put("title", "")
                    chat.put("messages", JSONArray(chat.optJSONArray("messages").all()))
                    if (chat.optString("removed").isEmpty()) chat.put("wartet", JSONArray(people))
                }
                opened.attachments(File(folder, "anhaenge"), attachmentIds(opened.history), progress)
                val key = newKey()
                Device(name).use { device ->
                    home?.let { device.setHome(it) }
                    val identity = b64(device.identityKey())
                    val answer = asOld { server.call("POST", "/v1/devices", JSONObject().put("identity", identity)) }
                    // Who else is mine says the person, not the server: it could keep to itself that one was signed out after the backup.
                    val saved = (profile.remove("geraete_ok") as? JSONArray).names()
                    val known = saved + profile.optJSONObject("listen")?.optJSONObject(name)?.optJSONArray("geraete").names()          // as it was when the backup was made
                    val others = if (alone) emptyList() else (list?.first?.devices.orEmpty().map { b64(it) } + saved.filter { list == null }).distinct() - b64(oldKey) - identity
                    if (alone) profile.put(DROPPED, JSONArray().put(ALL))
                    if (alone || others.isNotEmpty()) profile.put(RETURNING, JSONObject().put("stand", if (alone) "raeumt" else "frage").put("geraete", JSONArray(others)).put("gesichert", JSONArray(others.filter { it in known })).put("am", konto.optLong("seit")))
                    list?.let { (state, entries) ->
                        profile.put("liste", JSONArray(entries.map { b64(it) }))
                        (profile.optJSONObject("listen") ?: JSONObject().also { profile.put("listen", it) }).put(name, JSONObject().put("konto", b64(state.account))
                            .put("nummer", state.number.toLong()).put("letzter", b64(state.last)).put("name", state.name).put("geraete", JSONArray(state.devices.map { b64(it) })))
                    }
                    val profiles = profile.put("geraete_ok", JSONArray().put(identity))
                        .put("rueckkehr", JSONObject().put("alt", konto.getString("identitaet")).put("schluessel", konto.getString("schluessel")).put("zugang", token)
                            .put("geraet", before).put("seit", System.currentTimeMillis() / 1000))
                    if (!profiles.has("me")) profiles.put("me", JSONObject.NULL)
                    if (!profiles.has("people")) profiles.put("people", JSONObject())
                    Account.lay(folder, key, device, answer.getString("token"), chats, profiles, JSONObject().put("server", url).put("username", name).put("device", answer.getString("device")).put(KNOWS_MINE, true))
                }
                val account = Account(folder, key)
                synchronized(account.lock) { for (cid in account.chats.keyList()) account.chats.optJSONObject(cid)?.optJSONArray("messages").all().forEach { account.waitsForTap(it) } }
                opened.stickers(account.stickers)
                account.fedi.takeHistory(opened.history.optJSONArray("fediverse"))
                account.notes.takeBackup(opened.history.optJSONObject("notizen"))
                account.save()
                try { account.backups.keepComingBack() } catch (_: LiChatException) { }           // it goes on with the next fetch
                return account
            }
        }
    }
}
