package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/*
 * Status for 24 hours (7fb41993, docs/STATUS.md) – the twin of linux/lichat/status.py.
 *
 * The content – text and its looks, a photo or a short clip – lies once at the server, sealed with its own key and filled up to a
 * step; every chosen person gets that key on their own, in the conversation of two there is already.
 *   - no viewer learns anything about another one: no list, no number, no choice
 *   - my devices hear of mine only in their own group; the copy inside the conversations they drop
 *   - the time is the server's: a wrong or turned-back clock here keeps nothing longer
 *   - off means off: nothing is fetched, nothing stays
 */

private val STATUS_MAGIC = "LiChat-Status-1".toByteArray()
private const val DAY = 24 * 3600L
internal val STATUS_STEPS = listOf(16, 64, 256, 512, 1024, 2048, 4096, 8192, 16384, 28672).map { it * 1024 }
internal const val STATUS_SEAL = 12 + 16                       // nonce and tag
const val STATUS_TEXT_MAX = 700
const val STATUS_CLIP_MAX = 25 * 1024 * 1024
const val STATUS_CLIP_S = 30.0
internal const val STATUS_OPEN_EACH = 30                       // of one person at a time
private const val REMEMBER_S = 2 * DAY                         // deleted ones: a key that comes late brings nothing back
private const val REMEMBER = 300
private val STATUS_KINDS = mapOf("bild" to "image/jpeg", "clip" to "video/mp4")
private val CHOICES = listOf("alle", "ausser", "nur")
internal val STATUS_SHARED = setOf("status", "status_weg", "status_gesehen")
internal val STATUS_OWN = setOf("status_eigen", "status_eigen_weg", "status_gesehen", "status_auswahl", "status_stumm")
/** Not for a new device. */
internal val STATUS_HERE = listOf("status_meine", "status_fremde", "status_weg", "status_loeschen", "status_uhr", "status_server")
private const val GONE = "Dieser Status ist nicht mehr da"
private const val BROKEN = "Dieser Status ist beschädigt oder verändert"
private const val NOT_HERE = "Dein Server kann noch keinen Status"
private val ID = Regex("[0-9a-f]{32}")
private val SHA = Regex("[0-9a-f]{64}")

/** What is inside, every field looked at. [kind]: „bild“, „clip“ or null (just text). */
class StatusContent(val text: String, val style: String, val kind: String?, val mime: String?, val seconds: Double?, val data: ByteArray,
                    /** What is written on the picture, for who cannot see it (048a8652). Older ones do not know it. */
                    val description: String = "")

/** One status. [at], [until]: unix seconds, the server's. [seen]: shown to me (theirs); [viewers]: who has seen it, when (mine);
 *  [notReached]: who could not get it (mine) – only for reasons this device knows itself. */
data class StatusEntry(val id: String, val at: Long, val until: Long, val seen: Boolean, val audience: List<String>, val notReached: List<String>, val viewers: Map<String, Long>)

/** Who sees mine. [kind]: „alle“, „ausser“ or „nur“ [names]. */
data class StatusChoice(val kind: String, val names: Set<String> = emptySet())

internal fun sealStatus(header: JSONObject, media: ByteArray = ByteArray(0)): Pair<ByteArray, ByteArray> {
    val head = header.toString().toByteArray()
    val length = 4 + head.size + media.size
    val size = STATUS_STEPS.firstOrNull { it >= length } ?: throw LiChatException("Der Status ist zu groß")
    val plain = ByteBuffer.allocate(size).putInt(head.size).put(head).put(media).array()
    val key = ByteArray(32).also { SecureRandom().nextBytes(it) }
    val nonce = ByteArray(12).also { SecureRandom().nextBytes(it) }
    val cipher = Cipher.getInstance("AES/GCM/NoPadding")
    cipher.init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
    cipher.updateAAD(STATUS_MAGIC)
    return nonce + cipher.doFinal(plain) to key
}

/** Not what was announced: LiChatException. */
internal fun readStatus(sealed: ByteArray, info: JSONObject): StatusContent {
    fun sha(data: ByteArray) = java.security.MessageDigest.getInstance("SHA-256").digest(data).hex()
    if (sealed.size != info.optInt("groesse") || sha(sealed) != info.optString("sha256")) throw LiChatException(BROKEN)
    try {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(unb64(info.getString("schluessel")), "AES"), GCMParameterSpec(128, sealed, 0, 12))
        cipher.updateAAD(STATUS_MAGIC)
        val plain = cipher.doFinal(sealed, 12, sealed.size - 12)
        val headSize = ByteBuffer.wrap(plain).int
        require(headSize in 2..plain.size - 4)
        val end = 4 + headSize
        val head = JSONObject(String(plain, 4, headSize))
        val length = if (head.has("laenge")) head.get("laenge") as? Int ?: -1 else 0
        val kind = if (head.isNull("art")) null else head.get("art") as? String ?: ""
        require(length in 0..plain.size - end && (kind == null || kind in STATUS_KINDS))
        val media = plain.copyOfRange(end, end + length)
        require(when (kind) {
            "bild" -> length > 3 && media[0] == 0xFF.toByte() && media[1] == 0xD8.toByte() && media[2] == 0xFF.toByte()
            "clip" -> length > 8 && String(media, 4, 4, Charsets.ISO_8859_1) == "ftyp"
            else -> length == 0
        })
        return StatusContent((head.opt("text") as? String).orEmpty().replace("\u0000", "").let { if (it.codePointCount(0, it.length) > STATUS_TEXT_MAX) it.substring(0, it.offsetByCodePoints(0, STATUS_TEXT_MAX)) else it }, (head.opt("stil") as? String)?.takeIf { Regex("[a-z0-9-]{1,20}").matches(it) }.orEmpty(),
            kind, STATUS_KINDS[kind], (head.opt("dauer") as? Number)?.toDouble()?.takeIf { !it.isNaN() }?.coerceIn(0.5, STATUS_CLIP_S), media,
            pictureWords(head.opt("beschreibung"), STATUS_TEXT_MAX))
    } catch (e: Exception) { throw LiChatException(BROKEN) }
}

/** The key as it came, or null. [received]: when it reached my server. Whichever was earlier starts the 24 hours. */
private fun announced(data: JSONObject, received: Double): JSONObject? {
    val id = data.opt("id") as? String ?: return null
    val sha = data.opt("sha256") as? String ?: return null
    val key = data.opt("schluessel") as? String ?: return null
    val size = data.opt("groesse") as? Int ?: return null
    val said = data.opt("at").let { it as? Int ?: it as? Long }?.toLong() ?: return null
    if (!ID.matches(id) || !SHA.matches(sha) || size - STATUS_SEAL !in STATUS_STEPS || said <= 0 || runCatching { unb64(key).size }.getOrNull() != 32) return null
    val at = minOf(said, received.toLong())
    return JSONObject().put("id", id).put("schluessel", key).put("sha256", sha).put("groesse", size).put("at", at).put("bis", at + DAY)
}

private fun JSONArray?.all(): List<JSONObject> = if (this == null) emptyList() else (0 until length()).map { getJSONObject(it) }
private fun JSONObject.keyList(): List<String> = keys().asSequence().toList()

class Status internal constructor(private val a: Account) {
    /** For the tests: the clock anybody can set, and the seconds since this phone started, sleep included. */
    internal var wall: () -> Double = { System.currentTimeMillis() / 1000.0 }
    internal var uptime: () -> Double = { android.os.SystemClock.elapsedRealtime() / 1000.0 }

    /** (my server's time, [uptime] then) */
    @Volatile private var clock: Pair<Double, Double>? = null
    /** Whether it said that since the start. */
    @Volatile private var heard = false
    /** Held while something is on its way – never taken under the account's lock. */
    private val sending = Any()

    // ------------------------------------------------------------------------------------------ the time

    internal fun heardTime(value: Any?) {
        val time = (value as? Number)?.toDouble() ?: return
        if (time > 1.6e9 && time < 1e11) { clock = time to uptime(); heard = true }
    }

    /** The time of my server. Not heard since the start: never before the last one known. */
    internal fun now(): Double {
        val (time, then) = clock ?: synchronized(a.lock) {
            val kept = a.profiles.optJSONObject("status_uhr")
            maxOf(kept?.optDouble("zuletzt") ?: 0.0, wall() + (kept?.optDouble("versatz") ?: 0.0)) to uptime()
        }.also { clock = it }
        return time + uptime() - then
    }

    // ------------------------------------------------------------------------------------------ what there is

    private fun list(key: String): JSONArray = a.profiles.optJSONArray(key) ?: JSONArray().also { a.profiles.put(key, it) }
    private fun map(key: String): JSONObject = a.profiles.optJSONObject(key) ?: JSONObject().also { a.profiles.put(key, it) }
    private fun strings(entry: JSONObject, key: String) = a.strings(entry.optJSONArray(key))

    val wanted: Boolean get() = a.profiles.optBoolean("status_an", true)

    /** Whether the app offers it: not at an older server – that would keep the content for thirty days. */
    val shown: Boolean get() = wanted && a.profiles.optBoolean("status_server")

    private fun rawMine() = a.profiles.optJSONArray("status_meine").all()
    private fun rawOf(name: String) = a.profiles.optJSONObject("status_fremde")?.optJSONArray(name).all()
    private fun running(entries: List<JSONObject>) = now().let { now -> entries.filter { it.getLong("bis") > now } }

    private fun entry(s: JSONObject) = StatusEntry(s.getString("id"), s.getLong("at"), s.getLong("bis"), s.optBoolean("gesehen"), strings(s, "an"), strings(s, "nicht"),
        s.optJSONObject("gesehen_von")?.let { v -> v.keyList().associateWith { v.getLong(it) } }.orEmpty())

    /** Mine that are still running, the oldest first. */
    fun mine(): List<StatusEntry> = synchronized(a.lock) { running(rawMine()).map(::entry) }

    fun of(name: String): List<StatusEntry> = synchronized(a.lock) { if (shown) running(rawOf(name)).map(::entry) else emptyList() }

    /** Whose statuses there are: unseen first, then the newest; nobody muted or blocked. */
    fun peopleWith(): List<String> = synchronized(a.lock) {
        val theirs = a.profiles.optJSONObject("status_fremde") ?: return emptyList()
        theirs.keyList().filter { it !in muted && !a.blocked.has(it) }.associateWith { of(it) }.filterValues { it.isNotEmpty() }.entries
            .sortedWith(compareBy<Map.Entry<String, List<StatusEntry>>> { e -> e.value.all { it.seen } }.thenByDescending { it.value.last().at }).map { it.key }
    }

    val muted: List<String> get() = synchronized(a.lock) { a.strings(a.profiles.optJSONArray("status_stumm")) }

    /** How many of mine are deleted here but not yet everywhere. */
    val deleting: Int get() = synchronized(a.lock) { running(a.profiles.optJSONArray("status_loeschen").all()).count { it.optBoolean("server") } }

    // ------------------------------------------------------------------------------------------ settings

    /** Off: everything of others goes at once, mine too unless [keepMine] – on all my devices. */
    fun setWanted(on: Boolean, keepMine: Boolean = false) {
        synchronized(a.lock) {
            a.profiles.put("status_an", on)
            if (!on) a.profiles.remove("status_fremde")
            a.save()
        }
        tidy()
        a.tellOwnDevices(JSONObject().put("t", "einstellungen").put("status_an", on))
        if (!on && !keepMine) delete(mine().map { it.id })
    }

    /** Theirs are neither shown nor fetched; they hear nothing of it. */
    fun mute(name: String, on: Boolean = true) {
        setMuted(name, on)
        a.tellOwnDevices(JSONObject().put("t", "status_stumm").put("name", name).put("an", on))
    }

    private fun setMuted(name: String, on: Boolean) = synchronized(a.lock) {
        a.profiles.put("status_stumm", JSONArray((muted - name + (if (on) listOf(name) else emptyList())).sorted()))
        a.save()
    }

    /** Who sees it, or null before the first time. */
    val choice: StatusChoice? get() = synchronized(a.lock) { a.profiles.optJSONObject("status_auswahl")?.let { StatusChoice(it.getString("art"), strings(it, "namen").toSet()) } }

    fun setChoice(choice: StatusChoice) {
        val data = JSONObject().put("art", choice.kind).put("namen", JSONArray(choice.names.sorted()))
        choose(data)
        a.tellOwnDevices(JSONObject(data.toString()).put("t", "status_auswahl"))
    }

    private fun choose(data: JSONObject) {
        val names = data.optJSONArray("namen") ?: return
        if (data.optString("art") !in CHOICES || !(0 until names.length()).all { names.opt(it) is String }) return
        synchronized(a.lock) { a.profiles.put("status_auswahl", JSONObject().put("art", data.getString("art")).put("namen", names)); a.save() }
    }

    // ------------------------------------------------------------------------------------------ who

    /** The conversation of two with them that a status goes through. [leaving]: also with somebody blocked, to take one back. */
    internal fun chatOf(name: String, leaving: Boolean = false): String? = synchronized(a.lock) {
        if (!leaving && a.blocked.has(name)) return null
        a.visibleChats().firstOrNull { cid ->
            a.personOf(cid) == name && a.chat(cid).optString("removed").isEmpty() && a.turnOf(cid) != null && !a.lists.guarded(cid) &&
                (leaving || !a.chat(cid).has("geloescht") && a.known(cid) && !a.lists.leftBehind(cid))
        }
    }

    /** Everybody a status can go to. */
    fun people(): List<String> = synchronized(a.lock) { a.visibleChats().mapNotNull { a.personOf(it) }.distinct().filter { it != a.username && chatOf(it) != null }.sorted() }

    fun audience(choice: StatusChoice? = null): List<String> {
        val by = choice ?: this.choice ?: StatusChoice("alle")
        return people().filter { by.kind == "alle" || (it in by.names) == (by.kind == "nur") }
    }

    // ------------------------------------------------------------------------------------------ making one

    /** One for everybody in [choice] (else the last one chosen). [kind]: „bild“ or „clip“ with its [data] → its id. */
    fun publish(text: String = "", style: String = "", data: ByteArray? = null, kind: String? = null, seconds: Double? = null, choice: StatusChoice? = null,
                progress: ((Long, Long) -> Unit)? = null, cancelled: () -> Boolean = { false }, description: String = ""): String {
        val clean = text.trim()
        if (clean.isEmpty() && data == null) throw LiChatException("Leerer Status")
        if (clean.codePointCount(0, clean.length) > STATUS_TEXT_MAX) throw LiChatException("Der Text ist zu lang (höchstens $STATUS_TEXT_MAX Zeichen)")
        if (synchronized(a.lock) { a.own.returning }) throw DevicesOpen()
        if (!shown) throw LiChatException(if (wanted) NOT_HERE else "Status ist ausgeschaltet")
        val header = JSONObject().put("text", clean).put("stil", style)
        if (data != null) pictureWords(description, STATUS_TEXT_MAX).let { if (it.isNotEmpty()) header.put("beschreibung", it) }
        val media = if (data == null) ByteArray(0) else when (kind) {
            "bild" -> Pictures.photo(data).first
            "clip" -> {
                if (seconds == null || seconds <= 0 || seconds > STATUS_CLIP_S + 0.5) throw LiChatException("Ein Clip darf höchstens ${STATUS_CLIP_S.toInt()} Sekunden lang sein")
                header.put("dauer", Math.round(minOf(seconds, STATUS_CLIP_S) * 10) / 10.0)
                Mp4.withoutMetadata(data)
            }
            else -> throw LiChatException("In einen Status passen Text, ein Foto oder ein kurzer Clip")
        }
        if (media.size > STATUS_CLIP_MAX) throw LiChatException("Der Clip ist zu groß (höchstens 25 MB)")
        if (data != null) header.put("art", kind).put("laenge", media.size)
        val people = audience(choice)
        if (people.isEmpty()) throw LiChatException("Bei dieser Auswahl sieht niemand deinen Status")
        val (sealed, key) = sealStatus(header, media)
        val answer = JSONObject(String(a.server.raw("PUT", "/v1/anhaenge?status=1", sealed, progress, cancelled)))
        val at = (answer.opt("zeit") as? Number)?.toLong() ?: throw LiChatException(NOT_HERE)          // it would stay for thirty days: nobody gets the key
        heardTime(at)
        val id = answer.getString("id")
        val sha = a.sha256(sealed)
        synchronized(a.lock) {
            list("status_meine").put(JSONObject().put("id", id).put("schluessel", b64(key)).put("sha256", sha).put("groesse", sealed.size).put("at", at).put("bis", at + DAY)
                .put("an", JSONArray(people)).put("offen", JSONArray(people)).put("nicht", JSONArray()).put("gesehen_von", JSONObject()).put("geraete", true))
            a.save()
            keepFile(sha, sealed)
        }
        send()
        return id
    }

    /** Gone here at once; at the server and with everybody who has the key as soon as they can be reached. */
    fun delete(ids: List<String>) {
        synchronized(a.lock) {
            val (gone, stay) = rawMine().partition { it.getString("id") in ids }
            a.profiles.put("status_meine", JSONArray(stay))
            for (mine in gone) {
                val have = have(mine, unsent(mine.getString("id")))
                list("status_loeschen").put(JSONObject().put("id", mine.getString("id")).put("bis", mine.getLong("bis"))
                    .put("an", JSONArray(have)).put("server", true).put("geraete", true))
            }
            a.save()
        }
        tidy()
        send()
    }

    /** Keys that still wait for another server's delivery key do not go out any more. → who has it on none of their devices */
    private fun unsent(status: String, name: String? = null): Set<String> {
        val kept = a.profiles.optJSONArray("ohne_schluessel") ?: return emptySet()
        val gone = mutableSetOf<String>()
        for (i in kept.length() - 1 downTo 0) {
            val waiting = kept.getJSONObject(i)
            if (waiting.optString("status") != status) continue
            val whose = strings(waiting, "to").mapNotNull { a.fern.whose(it) }
            if (name == null || name in whose) { kept.remove(i); if (!waiting.optBoolean("teil")) gone += whose }
        }
        return gone
    }

    /** Who has the key or may have it. Nobody else hears that something is gone – they never knew of it. */
    private fun have(mine: JSONObject, waiting: Set<String>): List<String> {
        val open = strings(mine, "offen") - strings(mine, "versucht").toSet()
        return strings(mine, "an").filter { it !in strings(mine, "nicht") && it !in waiting && it !in open }
    }

    /** Blocked: theirs go, and mine go from them – for them it looks like an ordinary deletion. */
    internal fun block(name: String, tell: Boolean = false) = synchronized(a.lock) {
        a.profiles.optJSONObject("status_fremde")?.remove(name)
        for (mine in rawMine()) {
            if (name !in strings(mine, "an")) continue
            if (name in have(mine, unsent(mine.getString("id"), name)) && tell) list("status_loeschen").put(JSONObject().put("id", mine.getString("id")).put("bis", mine.getLong("bis"))
                .put("an", JSONArray(listOf(name))).put("server", false).put("geraete", false))
            for (key in listOf("an", "offen", "nicht", "versucht")) mine.put(key, JSONArray(strings(mine, key) - name))
            mine.optJSONObject("gesehen_von")?.remove(name)
        }
        a.save()
    }

    // ------------------------------------------------------------------------------------------ on its way

    /** After each fetch. */
    internal fun keep() {
        synchronized(a.lock) {
            val now = now()
            val kept = a.profiles.optJSONObject("status_uhr")
            if ((a.profiles.optJSONObject("status_fremde")?.length() ?: 0) + rawMine().size > 0 &&
                (kept == null || now - kept.optDouble("zuletzt") > 600 || Math.abs(now - wall() - kept.optDouble("versatz")) > 60)) {
                a.profiles.put("status_uhr", JSONObject().put("zuletzt", now).put("versatz", now - wall()))
                a.save()
            }
        }
        tidy()
        send()
    }

    private data class Job(val what: String, val id: String, val name: String? = null)

    /** Whatever is owed: keys, deletions, „gesehen“. What fails stays owed until it is over anyway. */
    internal fun send(): Unit = synchronized(sending) {
        for (job in jobs()) {
            try {
                if (!work(job)) continue
            } catch (e: Exception) {
                if (!refused(e)) {
                    if ((e as? LiChatException)?.detail != null) return            // no connection: the others would only wait for it as well
                    continue
                }
                if (job.what == "schluessel") synchronized(a.lock) { missed(job) }
            }
            done(job)
        }
    }

    private fun jobs(): List<Job> = synchronized(a.lock) {
        val jobs = mutableListOf<Job>()
        for (d in running(a.profiles.optJSONArray("status_loeschen").all())) {
            val id = d.getString("id")
            if (d.optBoolean("server")) jobs += Job("weg_server", id)
            if (d.optBoolean("geraete")) jobs += Job("weg_geraete", id)
            strings(d, "an").mapTo(jobs) { Job("weg", id, it) }
        }
        for (s in running(rawMine())) {
            if (s.optBoolean("geraete")) jobs += Job("geraete", s.getString("id"))
            strings(s, "offen").mapTo(jobs) { Job("schluessel", s.getString("id"), it) }
        }
        if (shown) for (name in a.profiles.optJSONObject("status_fremde")?.keyList().orEmpty())
            running(rawOf(name)).filter { it.optBoolean("melden") }.mapTo(jobs) { Job("gesehen", it.getString("id"), name) }
        jobs
    }

    private fun myStatus(id: String) = rawMine().firstOrNull { it.getString("id") == id }

    /** What others need to see it; null: it is gone. Under the lock. */
    internal fun forOthers(id: String): JSONObject? = myStatus(id)?.let { mine -> JSONObject().apply { for (k in listOf("id", "schluessel", "sha256", "groesse", "at")) put(k, mine.get(k)) } }

    private fun missed(job: Job) {
        val mine = myStatus(job.id) ?: return
        if (job.name in strings(mine, "offen")) mine.getJSONArray("nicht").put(job.name)
    }

    /** False: not now. */
    private fun work(job: Job): Boolean {
        when (job.what) {
            "weg_server" -> a.server.call("DELETE", "/v1/anhaenge/${job.id}")
            "weg_geraete" -> a.tellOwnDevices(JSONObject().put("t", "status_eigen_weg").put("ids", JSONArray(listOf(job.id))))
            "geraete", "schluessel" -> {
                val (told, people) = synchronized(a.lock) {
                    val mine = myStatus(job.id) ?: return false                  // deleted meanwhile
                    if (job.what == "schluessel" && job.name !in strings(mine, "offen")) return false
                    forOthers(job.id)!! to strings(mine, "an")
                }
                if (job.what == "geraete") a.tellOwnDevices(told.put("t", "status_eigen").put("an", JSONArray(people)))
                else {
                    val cid = chatOf(job.name!!)
                    if (cid == null) synchronized(a.lock) { missed(job) }             // known here: nothing about them that they alone know
                    else {
                        synchronized(a.lock) {            // from here on they may have it, whatever the answer
                            myStatus(job.id)?.let { mine -> if (job.name !in strings(mine, "versucht")) { mine.put("versucht", JSONArray(strings(mine, "versucht") + job.name)); a.save() } }
                        }
                        a.groupMessage(cid, told.put("t", "status"), null, status = job.id)
                    }
                }
            }
            else -> {
                val cid = chatOf(job.name!!, leaving = job.what == "weg") ?: return false
                if (job.what == "weg") a.groupMessage(cid, JSONObject().put("t", "status_weg").put("ids", JSONArray(listOf(job.id))), null)
                else if (a.receiptsFor(cid)) a.groupMessage(cid, JSONObject().put("t", "status_gesehen").put("id", job.id), null)
            }
        }
        return true
    }

    private fun done(job: Job) = synchronized(a.lock) {
        when (job.what) {
            "weg", "weg_server", "weg_geraete" -> {
                val all = a.profiles.optJSONArray("status_loeschen").all()
                for (d in all.filter { it.getString("id") == job.id }) {
                    if (job.name != null) d.put("an", JSONArray(strings(d, "an") - job.name)) else d.put(job.what.removePrefix("weg_"), false)
                }
                a.profiles.put("status_loeschen", JSONArray(all.filter { it.optBoolean("server") || it.optBoolean("geraete") || strings(it, "an").isNotEmpty() }))
            }
            "gesehen" -> rawOf(job.name!!).filter { it.getString("id") == job.id }.forEach { it.remove("melden") }
            "geraete" -> myStatus(job.id)?.put("geraete", false)
            else -> myStatus(job.id)?.let { it.put("offen", JSONArray(strings(it, "offen") - job.name!!)) }
        }
        a.save()
    }

    // ------------------------------------------------------------------------------------------ what arrives

    private fun arrived(received: Double) = now().let { now -> if (received > 0) minOf(received, now) else now }

    /** From a conversation (under the lock). My own packets come back to my other devices this way: dropped. */
    internal fun heard(cid: String, sender: String, data: JSONObject, received: Double): Boolean {
        val kind = data.optString("t")
        if (sender == a.username) return false
        if (kind == "status_gesehen") {
            val mine = (data.opt("id") as? String)?.let(::myStatus) ?: return false
            val seen = mine.getJSONObject("gesehen_von")
            if (sender !in strings(mine, "an") || seen.has(sender) || !a.receiptsFor(cid)) return false
            seen.put(sender, now().toLong())
            return true
        }
        if (!wanted) return false
        if (kind == "status_weg") {
            val said = data.opt("ids") as? JSONArray ?: return false
            val ids = (0 until minOf(said.length(), 60)).mapNotNull { said.opt(it) as? String }.filter(ID::matches)
            for (id in ids) forget(sender, id)
            putTheirs(sender, rawOf(sender).filter { it.getString("id") !in ids })
            return true
        }
        if (a.personOf(cid) != sender || a.blocked.has(sender) || !a.known(cid)) return false
        val info = announced(data, arrived(received)) ?: return false
        val listed = running(rawOf(sender))
        if (info.getLong("bis") <= now() || a.profiles.optJSONObject("status_weg")?.optJSONObject(sender)?.has(info.getString("id")) == true ||
            listed.any { it.getString("id") == info.getString("id") } || listed.size >= STATUS_OPEN_EACH) return false
        if (far(sender)) info.put("ort", sender.substringAfter('@'))            // never what the message says: only their own server
        putTheirs(sender, (listed + info).sortedBy { it.getLong("at") })
        return true
    }

    private fun putTheirs(name: String, all: List<JSONObject>) { if (all.isEmpty()) map("status_fremde").remove(name) else map("status_fremde").put(name, JSONArray(all)) }

    /** Deleted ones are remembered, so that a key that comes late brings nothing back. */
    private fun forget(name: String, id: String) {
        val gone = map("status_weg").let { all -> all.optJSONObject(name) ?: JSONObject().also { all.put(name, it) } }
        gone.put(id, now().toLong())
        if (gone.length() > REMEMBER) gone.keyList().filter { it != id }.minByOrNull { gone.getLong(it) }?.let { gone.remove(it) }
    }

    /** From one of my devices, in our own group (under the lock). */
    internal fun heardOwn(data: JSONObject, received: Double) {
        when (data.optString("t")) {
            "status_auswahl" -> choose(data)
            "status_stumm" -> (data.opt("name") as? String)?.let { setMuted(it, data.optBoolean("an")) }
            "status_gesehen" -> rawOf(data.optString("von")).filter { it.getString("id") == data.optString("id") }.forEach { it.put("gesehen", true) }
            "status_eigen" -> {
                val info = announced(data, arrived(received)) ?: return
                val people = data.optJSONArray("an") ?: return
                if (info.getLong("bis") <= now() || myStatus(info.getString("id")) != null || !(0 until people.length()).all { people.opt(it) is String } ||
                    a.profiles.optJSONObject("status_weg")?.optJSONObject(a.username)?.has(info.getString("id")) == true) return
                list("status_meine").put(info.put("an", JSONArray(a.strings(people).filter { !a.blocked.has(it) })).put("offen", JSONArray()).put("nicht", JSONArray())
                    .put("gesehen_von", JSONObject()).put("geraete", false))
            }
            "status_eigen_weg" -> for (id in data.optJSONArray("ids").let { ids -> (0 until (ids?.length() ?: 0)).mapNotNull { ids!!.opt(it) as? String } }) {
                forget(a.username, id)
                a.profiles.put("status_meine", JSONArray(rawMine().filter { it.getString("id") != id }))
                unsent(id)
            }
        }
    }

    /** What a device of mine that was not in our group before may lack (under the lock). */
    internal fun ownState(into: JSONObject) {
        into.put("status_stumm", JSONArray(muted))
        a.profiles.optJSONObject("status_auswahl")?.let { into.put("status_auswahl", JSONObject(it.toString())) }
        into.put("status", JSONArray(running(rawMine()).map { s -> JSONObject().apply { for (k in listOf("id", "schluessel", "sha256", "groesse", "at")) put(k, s.get(k)) }.put("an", JSONArray(strings(s, "an"))) }))
    }

    internal fun heardOwnState(data: JSONObject, received: Double) {
        data.optJSONArray("status_stumm")?.let { l -> for (i in 0 until l.length()) (l.opt(i) as? String)?.let { if (it !in muted) setMuted(it, true) } }
        if (choice == null) data.optJSONObject("status_auswahl")?.let(::choose)
        for (s in data.optJSONArray("status").let { l -> (0 until (l?.length() ?: 0)).mapNotNull { l!!.optJSONObject(it) } }) heardOwn(JSONObject(s.toString()).put("t", "status_eigen"), received)
    }

    // ------------------------------------------------------------------------------------------ looking at one

    private val folder get() = File(a.folder, "status")

    private fun keepFile(sha: String, sealed: ByteArray) { folder.mkdirs(); writePrivate(File(folder, sha), sealed) }

    private fun info(name: String, id: String): JSONObject? = synchronized(a.lock) {
        running(if (name == a.username) rawMine() else if (shown) rawOf(name) else emptyList()).firstOrNull { it.getString("id") == id }?.let { JSONObject(it.toString()) }
    }

    /** What is inside – from here or fetched. Nobody is told; that is [seen], once it is really shown. */
    fun open(name: String, id: String): StatusContent {
        val info = info(name, id) ?: throw LiChatException(GONE)
        val sha = info.getString("sha256")
        synchronized(a.lock) { File(folder, sha).takeIf { it.exists() }?.readBytes() }?.let { return readStatus(it, info) }
        val sealed = try { a.server.raw("GET", a.fern.keptAt(info)) } catch (e: LiChatException) {
            if (e.status != 404 && e.status != 410) throw e
            if (name != a.username) synchronized(a.lock) { putTheirs(name, rawOf(name).filter { it.getString("id") != id }); a.save() }
            throw LiChatException(GONE)
        }
        val content = readStatus(sealed, info)
        synchronized(a.lock) {
            if (info(name, id) == null) throw LiChatException(GONE)                  // deleted or over while it came
            keepFile(sha, sealed)
        }
        return content
    }

    /** The one behind it, of the same person only – so it is there when it is wanted. */
    fun loadNext(name: String, id: String) {
        val all = of(name)
        val at = all.indexOfFirst { it.id == id }
        if (at >= 0 && name !in muted) all.getOrNull(at + 1)?.let { open(name, it.id) }
    }

    /** Shown to me. The author hears of it only if both of us have read receipts on. */
    fun seen(name: String, id: String) {
        synchronized(a.lock) {
            if (name == a.username || !shown) return
            val info = running(rawOf(name)).firstOrNull { it.getString("id") == id && !it.optBoolean("gesehen") } ?: return
            info.put("gesehen", true)
            if (chatOf(name)?.let { a.receiptsFor(it) } == true) info.put("melden", true)
            a.save()
        }
        a.tellOwnDevices(JSONObject().put("t", "status_gesehen").put("von", name).put("id", id))
        send()
    }

    /** An ordinary message with „Status“ as its quote – older apps show that too. [into]: told the conversation it was laid down in; asked
     *  for later, there may be none any more (691d598c: blocked in between, it would wait for ever). */
    fun answer(name: String, id: String, text: String, defer: Boolean = false, into: (String) -> Unit = {}): JSONObject {
        val cid = chatOf(name)
        if (cid == null || info(name, id) == null) throw LiChatException(GONE)
        into(cid)
        return a.send(cid, text, quote = JSONObject().put("from", name).put("text", "Status").put("gruppe", "Status"), defer = defer)
    }

    // ------------------------------------------------------------------------------------------ when it is over

    /** What is over goes, with everything that belonged to it – also right at the start, before anything is shown. As long as the server
     *  has not said the time since then, that is a guess: enough to drop the content, not to forget what is still to be deleted. */
    internal fun tidy() = synchronized(a.lock) {
        val now = now()
        fun state() = STATUS_HERE.map { a.profiles.opt(it)?.toString() }
        val before = state()
        rawMine().filter { heard && it.getLong("bis") <= now }.takeIf { it.isNotEmpty() }?.let { old ->
            old.forEach { unsent(it.getString("id")) }
            a.profiles.put("status_meine", JSONArray(rawMine() - old.toSet()))
        }
        a.profiles.optJSONObject("status_fremde")?.let { all -> all.keyList().forEach { name -> putTheirs(name, rawOf(name).filter { it.getLong("bis") > now }) } }
        if (heard) a.profiles.optJSONArray("status_loeschen")?.let { a.profiles.put("status_loeschen", JSONArray(it.all().filter { d -> d.getLong("bis") > now })) }
        if (heard) a.profiles.optJSONObject("status_weg")?.let { all ->
            for (name in all.keyList()) {
                val gone = all.getJSONObject(name)
                gone.keyList().filter { gone.getLong(it) <= now - REMEMBER_S }.forEach { gone.remove(it) }
                if (gone.length() == 0) all.remove(name)
            }
        }
        if (state() != before) a.save()
        val kept = (rawMine().filter { it.getLong("bis") > now } + a.profiles.optJSONObject("status_fremde")?.keyList().orEmpty().flatMap(::rawOf)).map { it.getString("sha256") }.toSet()
        folder.listFiles()?.filter { it.name !in kept }?.forEach { it.delete() }
        Unit
    }
}
