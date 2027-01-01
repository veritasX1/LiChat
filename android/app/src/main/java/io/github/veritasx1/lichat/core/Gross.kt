package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap

/** What an older server takes in one go, plain bytes. */
internal const val ONE_GO = 100L * 1024 * 1024 - 64
/** Above this an attachment counts as large: it goes in pieces, beside everything else, and keeps the phone awake. */
const val LARGE = 8L * 1024 * 1024
private const val SPARE = 200L * 1024 * 1024          // stays free on the phone
private const val KEEP_PART = 7 * 86_400_000L          // half a download nobody asked for again
internal const val PART = ".teil"
internal const val NO_ROOM = "Auf diesem Handy ist dafür nicht genug Platz frei"
internal const val ALTERED = "Anhang beschädigt oder verändert"

/** „2 GB“, „1,5 GB“, „500 MB“ */
fun roughSize(size: Long): String {
    var left = size.toDouble()
    for (unit in listOf("Byte", "KB", "MB")) { if (left < 1024) return (if (unit == "Byte") "%.0f" else "%.1f").format(Locale.GERMANY, left).removeSuffix(",0") + " $unit"; left /= 1024 }
    return "%.1f".format(Locale.GERMANY, left).removeSuffix(",0") + " GB"
}

/** The plain bytes a message says its attachment has. Whatever is fetched stops there: who announces 1 KB cannot send 2 GB. */
internal fun announced(info: JSONObject): Long = (info.opt("groesse") as? Number)?.toLong()?.coerceAtLeast(0) ?: ONE_GO

/** The processor stays awake while something large is on its way – the app says how (LiChatApplication), here only when. → ends it */
object Awake { @Volatile var hold: () -> () -> Unit = { {} } }

/**
 * Large attachments in pieces (a7f06566), twin of linux/lichat/stuecke.py: up to 2 GB, after a break it goes on where it stopped, also
 * after the next start. Up: the server says what it takes (GET /v1/server, „anhang“); what is larger than one piece goes to
 * /v1/anhaenge/<id>/teil. The id stands in the message as „hoch“ until all of it is there. An older server gets it in one go. Down: into
 * „<id>.teil“, and the rest with Range.
 */
class TooLarge(message: String) : LiChatException(message)

class Large(private val a: Account) {
    /** Between two tries while the connection is gone, in seconds; then „Nicht gesendet“. */
    internal var again = longArrayOf(1, 2, 4, 8, 15, 30)
    private val stopping = ConcurrentHashMap.newKeySet<String>()
    private val turns = ConcurrentHashMap<String, Any>()
    private val sender = java.util.concurrent.Executors.newSingleThreadExecutor { Thread(it, "LiChat-Gross").apply { isDaemon = true } }
    /** Files being copied and cleaned before their bubble is there: conversation → share (0…1). */
    val preparing = ConcurrentHashMap<String, Float>()

    /** While [job] writes [file]: how far it is, by its size – cleaning and sealing do not tell. From share [from] to [to]. */
    fun <T> growing(cid: String, file: File, size: Long, from: Float, to: Float, job: () -> T): T {
        if (size <= LARGE || !preparing.containsKey(cid)) return job()
        val watch = Thread { try { while (true) { Thread.sleep(250); preparing.computeIfPresent(cid) { _, _ -> from + (to - from) * (file.length().toFloat() / size).coerceAtMost(1f) }; a.onChange() } } catch (_: InterruptedException) { } }
        watch.isDaemon = true; watch.start()
        return try { job() } finally { watch.interrupt(); watch.join() }
    }

    // ------------------------------------------------------------------------------------------------------------ up

    /** (bytes one sealed attachment may have, bytes of a piece or null) as my server says – out of reach: as it said last. */
    fun limits(): Pair<Long, Long?> {
        val old = ONE_GO + 28 to null
        val said = try { a.server.call("GET", "/v1/server").optJSONObject("anhang") } catch (e: LiChatException) {
            if (e.status !in setOf(401, 404)) return synchronized(a.lock) { a.profiles.optJSONArray("anhang_grenze") }?.let { it.getLong(0) to it.optLong(1).takeIf { n -> n > 0 } } ?: old
            null
        }
        fun number(key: String) = said?.opt(key)?.takeIf { it is Int || it is Long }?.let { (it as Number).toLong() }?.takeIf { it > 0 }
        val size = number("groesse"); val piece = number("stueck")
        val found = if (size != null && piece != null) size to minOf(piece, 8L shl 20) else old
        val kept = JSONArray().put(found.first).put(found.second ?: 0)
        synchronized(a.lock) { if (a.profiles.optJSONArray("anhang_grenze")?.toString() != kept.toString()) { a.profiles.put("anhang_grenze", kept); a.save() } }
        return found
    }

    /** Before anything is copied, cleaned or sealed: my server takes it, and there is room for [copies] of it. */
    fun check(size: Long, copies: Int = 1) {
        if (size <= LARGE) return
        val most = limits().first
        if (size + 28 > most) throw TooLarge(tooLarge(most))
        if (a.folder.usableSpace < size * copies + SPARE) throw LiChatException(NO_ROOM)
    }

    private fun tooLarge(most: Long) = "Der Anhang ist zu groß. Dein Server nimmt höchstens ${roughSize(most)}."

    private fun pause(tries: Int, stopped: () -> Boolean) {
        val end = System.nanoTime() + again[tries] * 1_000_000_000L
        while (System.nanoTime() < end) { if (stopped()) throw UploadCancelled(); Thread.sleep(100) }
    }

    /** The sealed [file] to my server → its id there. [people]: a one-time attachment, so many open it. */
    internal fun send(message: JSONObject, file: File, people: Int, step: (Long, Long) -> Unit, stopped: () -> Boolean): String {
        val size = file.length()
        val (limit, piece) = if (size > LARGE) limits() else ONE_GO + 28 to null
        if (size > limit) throw TooLarge(tooLarge(limit))
        if (piece == null || size <= piece) return JSONObject(String(a.server.upload("/v1/anhaenge" + (if (people > 0) "?einmal=$people" else ""), file, step, stopped))).getString("id")
        val awake = Awake.hold()
        try {
            var there: Long? = null; var tries = 0; var anew = 0
            while (there != size) {
                if (stopped()) throw UploadCancelled()
                try {
                    if (message.optString("hoch").isEmpty()) {
                        val begun = a.server.call("POST", "/v1/anhaenge/teile", JSONObject().put("groesse", size).apply { if (people > 0) put("einmal", people) })
                        synchronized(a.lock) { message.put("hoch", begun.getString("id")); a.save() }
                        there = 0
                    }
                    val at = "/v1/anhaenge/${message.getString("hoch")}/teil"
                    if (there == null) { there = JSONObject(String(a.server.raw("GET", at))).getLong("da"); step(there, size); continue }
                    val from: Long = there
                    there = JSONObject(String(a.server.upload("$at?ab=$from", file, { sent, _ -> step(from + sent, size) }, stopped, from, minOf(piece, size - from)))).getLong("da")
                    tries = 0
                } catch (e: LiChatException) {
                    if (e.status == 404 && message.optString("hoch").isNotEmpty() && anew < 2) {          // lay there too long, or the server lost it
                        message.remove("hoch"); there = null; anew++
                        continue
                    }
                    if (e.status !in setOf(0, 400, 409, 500, 502, 503, 504) || tries >= again.size) throw e
                    pause(tries, stopped)
                    there = null; tries++
                }
            }
            return message.getString("hoch")
        } finally { awake() }
    }

    /** „Abbrechen“: my server need not keep the place. */
    internal fun drop(message: JSONObject) {
        val begun = (message.remove("hoch") as? String)?.ifEmpty { null } ?: return
        Thread { try { a.server.call("DELETE", "/v1/anhaenge/$begun") } catch (_: LiChatException) { } }.apply { isDaemon = true }.start()          // else it goes there after two days
    }

    /** Large and still here: it goes beside everything else, so that no text and no photo waits for it. */
    internal fun waits(message: JSONObject) = message.optJSONObject("anhang")?.let { it.optString("id").startsWith(OUTBOX) && it.optLong("groesse") > LARGE } == true
    internal fun beside(job: () -> Unit) = sender.execute { try { job() } catch (_: LiChatException) { } }

    // ------------------------------------------------------------------------------------------------------------ down

    /** A tap on the ring. What is here already stays, the next tap goes on from there. */
    fun stop(id: String) { if (a.openings.containsKey(id)) stopping.add(id) }
    internal fun stopped(id: String) = id in stopping
    internal fun over(id: String) { stopping.remove(id) }

    /** The sealed file, fetched if it is not here yet. Only what matches the sender's SHA-256 is kept. */
    internal fun sealed(info: JSONObject, progress: (Float) -> Unit = {}, stopped: () -> Boolean = { false }): File {
        if (info.optBoolean("fehlt")) a.notes.missing(info)?.let { throw LiChatException(it) }
        val id = info.getString("id")
        val whole = File(File(a.folder, "anhaenge").apply { mkdirs() }, id)
        if (whole.exists()) return whole
        synchronized(turns.getOrPut(id) { Any() }) {          // the bubble and the photo viewer may both want it
            if (whole.exists()) return whole
            val part = File(whole.parentFile, id + PART)
            val most = announced(info) + 28
            val awake = if (most > LARGE) Awake.hold() else ({})
            try {
                var tries = 0
                while (true) {
                    val before = part.length()
                    try { a.server.fetch(a.fern.keptAt(info), part, most, { had, all -> progress(had.toFloat() / all) }, stopped); break }
                    catch (e: LiChatException) {
                        if (e.status in setOf(404, 410)) { part.delete(); a.notes.missing(info)?.let { throw LiChatException(it) } }
                        val now = part.length()
                        if (now > before) tries = 0
                        // Nothing of it is here yet: said at once. No room or more than announced: waiting changes nothing.
                        val saidHere = e.status == 0 && e.detail == null
                        if (saidHere || e.status !in setOf(0, 502, 503, 504) || now == 0L || tries >= again.size) throw e
                        pause(tries, stopped); tries++
                    }
                }
            } finally { awake() }
            if (digest(part) != info.optString("sha256")) { part.delete(); throw LiChatException(ALTERED) }
            if (!part.renameTo(whole)) throw LiChatException("Anhang nicht gespeichert")
        }
        return whole
    }

    companion object {
        internal fun digest(file: File): String = java.security.MessageDigest.getInstance("SHA-256").let { d ->
            file.inputStream().use { given -> val piece = ByteArray(256 * 1024); while (true) { val n = given.read(piece); if (n < 0) break; d.update(piece, 0, n) } }
            d.digest().joinToString("") { "%02x".format(it) }
        }

        /** Room for the rest of a large one. */
        internal fun room(at: File, needed: Long) { if (needed > LARGE && (at.parentFile?.usableSpace ?: Long.MAX_VALUE) < needed + SPARE) throw LiChatException(NO_ROOM) }

        /** At the start: halves nobody asked for again. */
        fun tidy(folder: File, now: Long = System.currentTimeMillis()) { folder.listFiles { f -> f.name.endsWith(PART) && f.lastModified() < now - KEEP_PART }?.forEach { it.delete() } }
    }
}
