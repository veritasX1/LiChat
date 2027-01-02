package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import uniffi.lichat_core.CoreException
import uniffi.lichat_core.Device
import uniffi.lichat_core.Incoming
import uniffi.lichat_core.Turn
import uniffi.lichat_core.about
import uniffi.lichat_core.conversationOf
import uniffi.lichat_core.keyPackageOwner
import java.io.File
import java.net.HttpURLConnection
import java.net.URI
import java.net.URLEncoder
import java.security.SecureRandom
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/*
 * One LiChat account on this phone – the twin of linux/lichat/account.py: same files, same packets, same checks.
 *
 * On the wire (the server's blob): one tag byte and the core's bytes – „W“ + welcome, „M“ + MLS. Inside the MLS
 * application messages a small JSON: {"t": "roster" | "text" | "profile", …}.
 * On disk (folder 700, files 600): account.json, state.bin (sealed by the core), chats.bin (LICHATC1) and profile.bin
 * (LICHATP1), both AES-256-GCM with the device key. The key itself is kept by KeyVault (Android Keystore), never here.
 */

/** [suggestions]: free user names when the wanted one is taken (ebc3d629). */
/** [status]: what the server answered with (404 …), 0 when it was not the server. */
open class LiChatException(message: String, val suggestions: List<String> = emptyList(), val detail: String? = null, val status: Int = 0) : Exception(message) {
    /** Why, in a word the Fediverse bridge has for it, and the seconds to wait (Fedi.kt). */
    var reason = ""
    var wait = 0L
}

/** What the server answered, for the person. About another server it is a whole sentence already – no „Server:“, no number (3fb44499). */
internal fun saidNo(path: String, text: String?, status: Int, names: List<String> = emptyList()): LiChatException {
    // 5c5a0aab: nothing of its own came with it, so it is the door in front of it that answers
    if (status >= 500 && (text.isNullOrBlank() || text == "Fehler im Server")) return LiChatException(IN_TROUBLE, names, detail = "$status ${text.orEmpty()}".trim(), status = status)
    if (status == 401 && text == "nicht angemeldet") return LiChatException(SIGNED_OUT, names, detail = "401 $text", status = status)
    val said = text?.ifBlank { null } ?: "Fehler"
    val whole = (path.startsWith("/v1/fern/") || said.endsWith('.')) && said[0].isUpperCase() && ' ' in said
    return LiChatException(if (whole) said.trimEnd('.') + "." else "Server: $said ($status)", names, status = status)
}

/** What my server says about inviting: [open] are the invitations of others that still count. */
class Inviting(said: JSONObject) {
    val onlyOperators = said.optString("wer") == "betreiber"
    val may = said.optBoolean("darf", true)
    val mine = said.optBoolean("ich")
    val open = said.optInt("offen")
    val operators = said.optJSONArray("betreiber")?.let { a -> (0 until a.length()).mapNotNull { (a.opt(it) as? String)?.takeIf(Regex("[a-z0-9._-]{2,32}")::matches) } } ?: emptyList()
}

/** A mailbox seen this long ago is up to date: one waiting fetch (50 s) and some air. */
private val SEALED_NAME = Regex("[A-Za-z0-9_-]{1,100}")          // of a file in anhaenge/
private const val FRESH_MS = 75_000L

/** The server said no for good (a 4xx that is no sign-in, waiting or crowding matter) – sending it again changes nothing. */
internal fun refused(e: Exception) = e is LiChatException && e.status in 400..499 && e.status !in setOf(401, 408, 429)

/** What came in, fit to be kept: a number that is none (NaN, 1e999) makes the packet invalid. org.json checks that only in
 *  objects, not in lists – one of them and chats.toString() is null, nothing could be saved any more. */
internal fun cleaned(value: Any?): Any? {
    when (value) {
        is JSONObject -> value.keys().forEach { cleaned(value.get(it)) }
        is JSONArray -> for (i in 0 until value.length()) cleaned(value.opt(i))
        is Double -> if (value.isNaN() || value.isInfinite()) throw LiChatException("Zahl außerhalb")
        is Float -> if (value.isNaN() || value.isInfinite()) throw LiChatException("Zahl außerhalb")
    }
    return value
}

/** The fields the screen draws from, only in their own type. */
internal fun tidyAttachment(info: JSONObject) {
    for (k in listOf("mime", "vorschau", "name")) if (info.has(k) && info.opt(k) !is String) info.remove(k)
    for (k in listOf("groesse", "dauer")) if (info.has(k) && info.opt(k) !is Number) info.remove(k)
    if (info.has("dauer") && info.optDouble("dauer") !in 0.0..1e7) info.remove("dauer")
    if (info.has("vorschau") && runCatching { unb64(info.getString("vorschau")) }.isFailure) info.remove("vorschau")
    if (info.has("beschreibung")) pictureWords(info.remove("beschreibung")).let { if (it.isNotEmpty() && info.optString("art") == "bild") info.put("beschreibung", it) }
}

/** The history from my other device is not what was announced – trying again does not help. */
class HistoryBroken(message: String) : LiChatException(message)
class HistoryTooBig : LiChatException("Der Verlauf ist zu groß für eine Übertragung")

/** The bubble's ring was tapped while the attachment went up (cf647f61): stop, the bubble goes. */
class UploadCancelled : RuntimeException("Abgebrochen")

/** No way to the server: one plain sentence per kind – the raw text (public IP, port, the phone's home address) only as
 *  [LiChatException.detail] for the log, never on the screen (Michelle 8e7a493b). */
fun unreachable(e: java.io.IOException) = LiChatException(when (e) {
    is java.net.UnknownHostException -> NO_HOST
    is javax.net.ssl.SSLException -> NO_TLS
    else -> NO_WAY
}, detail = e.toString())

const val NO_HOST = "Server nicht gefunden. Besteht eine Internetverbindung?"
const val NO_TLS = "Keine sichere Verbindung zum Server möglich."
const val NO_WAY = "Keine Verbindung zum Server. LiChat versucht es gleich wieder."
/** The sentences that are over once the connection is back – the chat's red line goes with them (Michelle, Nachtest bdac9a1). */
val UNREACHABLE = setOf(NO_HOST, NO_TLS, NO_WAY)
const val IN_TROUBLE = "Der Server hat gerade eine Störung. Versuche es in ein paar Minuten noch einmal."
const val LED_AWAY = "Dein Server leitet LiChat an eine andere Adresse um. Dorthin wird nichts gesendet."
/** What keeps a message from going out for now, and is over once it is out (744a3fce). */
internal val FOR_NOW = UNREACHABLE + IN_TROUBLE + LED_AWAY

/** The chat's red line. Only where something had not gone out while it stood there does it go once everything is out:
 *  the same sentence about anything else (a picture that did not load) stays. */
internal class RedLine {
    private var stuck: Pair<String, String>? = null
    @Synchronized fun over(cid: String?, said: String?, goingOut: (String) -> Boolean): Boolean {
        if (cid == null || said == null || said !in FOR_NOW) { stuck = null; return false }
        if (goingOut(cid)) { stuck = cid to said; return false }
        return (stuck == cid to said).also { stuck = null }
    }
}

private const val WELCOME: Byte = 'W'.code.toByte()
internal const val MLS: Byte = 'M'.code.toByte()
private val CHATS_MAGIC = "LICHATC1".toByteArray()
private val PROFILE_MAGIC = "LICHATP1".toByteArray()
private val TOKEN_MAGIC = "LICHATT1".toByteArray()     // the device's server token, sealed like the rest (Michelle f09a8086)
const val SUPPLY = 20
const val PICTURE_MAX = 150 * 1024
private val ATTACHMENT_MAGIC = "LICHATA1".toByteArray()
private val HISTORY_MAGIC = "LICHATV1".toByteArray()
private val DRAFT_MAGIC = "LICHATE1".toByteArray()      // photos waiting above the input (f0-04), sealed like the rest
/** Profile: devices of mine still without my history → when to try again. Belongs to this device alone. */
internal const val HISTORY_OWED = "verlauf_schuldig"
const val HISTORY_LATER = "Das Gerät ist verbunden. Der bisherige Verlauf kommt nach, sobald es geht."
const val ATTACHMENT_MAX = 100 * 1024 * 1024 - 64
val KINDS = setOf("bild", "video", "sprache", "datei", "sticker")
const val ONCE_DAYS = 14      // an unopened one-time picture lapses (fe9f2029; the server deletes it too)

/** The info's overview (43358d35), newest first: one-time pictures never, secret ones carry „geheim“. */
data class Media(val photos: List<JSONObject>, val links: List<Pair<String, JSONObject>>, val documents: List<JSONObject>, val voice: List<JSONObject>)
private const val TIMEOUT_S = 20
val MENTION = Regex("(?<![\\w@])@([a-zA-Z0-9][a-zA-Z0-9._-]{1,31})")
val EVERYONE = setOf("alle", "all")
const val SOUND_CHARS = 300
/** The conversation „Rundruf“, never the id of a real group (those are 16 bytes). The same as in Ubuntu. */
val CALLS = "rundruf".toByteArray().joinToString("") { "%02x".format(it) }
private const val SOUND_BYTES = 700      // six parts of 118, less the mid
/** Each of them answers in turn. */
const val SOUND_PEOPLE = 8
private const val SOUND_EPOCHS = 4
private const val SOUND_KEEP_S = 7 * 86_400
const val UNREADABLE = "Eine Nachricht konnte nicht entschlüsselt werden."
const val FROM_OUTSIDE = "Ein fremdes Gerät wollte ohne Einladung in dieses Gespräch. LiChat hat das nicht zugelassen."
const val TAKEN_IN_AGAIN = "hat dich wieder ins Gespräch aufgenommen – neue Nachrichten sind ab hier lesbar."
const val NOT_FOLLOWED = "wollte dich wieder ins Gespräch aufnehmen. LiChat hat das nicht übernommen, denn die Gruppe hat sich seitdem geändert. Ein Verwalter kann dich wieder aufnehmen."
const val EDIT_WINDOW_S = 15 * 60L   // like iOS: edit for 15 minutes …
const val EDIT_MAX = 5               // … at most five times
const val UNSEND_WINDOW_S = 2 * 60L  // and call back for two minutes
/** f012–f014, like Messages: how a message arrives. Bubble: knall, laut, sanft, tinte (covered until tapped). Screen:
 *  konfetti, ballons, liebe, feuerwerk. Text (in a loop): gross, klein, schuetteln, nicken, zittern. Anything else is dropped. */
val EFFECTS = linkedMapOf("knall" to "Nachdrücklich", "laut" to "Betont", "sanft" to "Behutsam", "tinte" to "Verdeckt",
    "konfetti" to "Konfetti", "ballons" to "Ballons", "liebe" to "Liebe", "feuerwerk" to "Feuerwerk",
    "gross" to "Größer", "klein" to "Kleiner", "schuetteln" to "Schütteln", "nicken" to "Nicken", "zittern" to "Zittern")
val SCREEN_EFFECTS = setOf("konfetti", "ballons", "liebe", "feuerwerk")
/** 1f153144: what a photo or a sticker can come with. On its way it is called [MEDIA_EFFECT]: „effekt“ there is the sticker's own, and an older LiChat passes it over. */
val MEDIA_EFFECTS = setOf("knall", "laut", "sanft") + SCREEN_EFFECTS
internal const val MEDIA_EFFECT = "nachrichteneffekt"
val TEXT_EFFECTS = setOf("gross", "klein", "schuetteln", "nicken", "zittern")
/** Flags a message carries end to end (card 49bec05f): weitergeleitet (f043), schutz = the sender asks not to forward or
 *  share it (f044 – a courtesy between LiChat apps, not a lock), lautlos (f021). The twin of Python's FLAGS. */
val FLAGS = listOf("lautlos", "weitergeleitet", "schutz", "ton", "funk", "licht", "mesh")
const val WAVE_MAX = 100            // bars in a voice message's wave at most (1a682a79)
const val ALBUM_MAX = 10            // photos picked together at most (5749ebd0, like Messages)
const val OUTBOX = "ausgang-"       // an attachment's local id until it is up (cf647f61)
const val RESEND_S = 24 * 3600L     // „Nicht gesendet“ goes out by itself when the connection is back – for a day (72c8a716)
private val RESEND_AFTER = listOf(15L, 60L, 300L, 900L)
private const val LATE_S = 60L       // slack for clocks a little apart (only the sender's own times are compared)
const val TYPING_EVERY_MS = 3_000L   // between two „tippt“ of mine
const val TYPING_FRESH_MS = 6_000L   // a „tippt“ stays shown this long after it arrived
private const val TYPING_LATE_S = 30 // an older one (fetched late) is ignored

fun b64(data: ByteArray): String = Base64.getEncoder().encodeToString(data)
fun unb64(text: String): ByteArray = Base64.getDecoder().decode(text)
fun ByteArray.hex(): String = joinToString("") { "%02x".format(it) }
fun String.unhex(): ByteArray = chunked(2).map { it.toInt(16).toByte() }.toByteArray()

/** What arrived for the user. [received]: when the server took it (Michelle Z5: server_ms). */
data class News(val chat: String?, val kind: Kind, val from: String = "", val text: String = "", val at: Long = 0, val received: Double = 0.0,
                val attachment: JSONObject? = null, val mention: Boolean = false, val silent: Boolean = false) {
    enum class Kind { Text, Joined, Picture, Removed, System, Problem, Receipt, Reaction, Typing, Edited, Synced, Settings, Asked, Hint, Call,
        /** The conversation [text] goes on in this one; a device of mine came back out of a backup (Sicherung.kt). */
        Replaced, CameBack }
}

/** One line for the list and notifications: the text, or what the attachment is (the same words as Ubuntu). */
/** „Erika Mustermann“ → „erika.mustermann“: a user name the server accepts, made from the name instead of refusing input. */
fun suggestUsername(first: String, last: String = ""): String {
    var text = "$first $last".trim().lowercase()
    listOf("ä" to "ae", "ö" to "oe", "ü" to "ue", "ß" to "ss").forEach { (a, b) -> text = text.replace(a, b) }
    text = java.text.Normalizer.normalize(text, java.text.Normalizer.Form.NFKD).replace(Regex("[^\\p{ASCII}]"), "")
    return text.replace(Regex("[^a-z0-9._-]+"), ".").trim('.', '_', '-').replace(Regex("\\.{2,}"), ".").take(32)
}

/** The same while it is still being typed: „erika.“ may stand there, or nobody could ever get to „erika.mustermann“ (9b99cbb6). */
fun typedUsername(text: String): String {
    val end = text.trimEnd().takeLastWhile { it in "._-" }.takeLast(1).ifEmpty { if (text.isNotBlank() && text.last().isWhitespace()) "." else "" }
    return suggestUsername(text).let { if (it.isEmpty() || it.length == 32) it else it + end }
}

private fun pictographic(cp: Int) = cp >= 0x1F000 || cp in setOf(0x00A9, 0x00AE, 0x3030, 0x303D, 0x3297, 0x3299, 0x2139) ||
    (cp in 0x2000..0x2BFF && !Character.isLetterOrDigit(cp) && !Character.isWhitespace(cp) && !Character.isSpaceChar(cp))

/** f015: how many emoji the text is – only emoji (spaces between allowed), else 0. 1–3 are shown big without a bubble
 *  like Messages. The twin of Python's emoji_only. */
fun emojiOnly(text: String): Int {
    val cps = text.codePoints().toArray()
    fun joins(cp: Int) = cp == 0xFE0F || cp == 0xFE0E || cp == 0x20E3 || cp in 0x1F3FB..0x1F3FF || cp in 0xE0020..0xE007F
    fun regional(cp: Int) = cp in 0x1F1E6..0x1F1FF
    var count = 0
    var i = 0
    while (i < cps.size) {
        val cp = cps[i]
        if (Character.isWhitespace(cp)) { i++; continue }
        val keycap = (cp in 0x30..0x39 || cp == 0x23 || cp == 0x2A) && i + 1 < cps.size && (cps[i + 1] == 0xFE0F || cps[i + 1] == 0x20E3)
        if (!keycap && !pictographic(cp)) return 0
        i++
        if (regional(cp)) {
            if (i >= cps.size || !regional(cps[i])) return 0
            i++
        }
        while (i < cps.size) {
            if (joins(cps[i])) i++
            else if (cps[i] == 0x200D && i + 1 < cps.size && pictographic(cps[i + 1])) i += 2
            else break
        }
        count++
    }
    return count
}

/** Exactly one emoji – also as a sequence (👍🏽, 👩‍👩‍👧‍👦, 🇫🇷, 1️⃣, ❤️) – and nothing else (Michelle 09.10.: a reaction must not
 *  be „Gelesen“ or „OK“, else anyone could fake a status under a bubble). The twin of Python's single_emoji. */
fun isSingleEmoji(text: String): Boolean {
    val cps = text.codePoints().toArray()
    if (cps.isEmpty() || text.length > 16) return false
    fun joins(cp: Int) = cp == 0xFE0F || cp == 0xFE0E || cp == 0x20E3 || cp in 0x1F3FB..0x1F3FF || cp in 0xE0020..0xE007F
    fun regional(cp: Int) = cp in 0x1F1E6..0x1F1FF
    val first = cps[0]
    val keycap = (first in 0x30..0x39 || first == 0x23 || first == 0x2A) && cps.size > 1 && (cps[1] == 0xFE0F || cps[1] == 0x20E3)
    if (!keycap && !pictographic(first)) return false
    var end = 1
    if (regional(first)) {
        if (cps.size < 2 || !regional(cps[1])) return false
        end = 2
    }
    while (end < cps.size) {
        end += when {
            joins(cps[end]) -> 1
            cps[end] == 0x200D && end + 1 < cps.size && pictographic(cps[end + 1]) -> 2
            else -> return false
        }
    }
    return true
}

fun describe(message: JSONObject): String {
    if (message.optBoolean("zurueckgerufen")) return if (isFediId(message.optString("from"))) "Nachricht gelöscht" else "Nachricht zurückgezogen"
    message.optString("hinweis").takeIf { it.isNotEmpty() }?.let { return it }              // the text stays covered (Fedi.kt)
    Umfrage.of(message)?.let { return "Umfrage: " + it.optString("frage") }
    if (message.optString("effekt") == "tinte" && message.optJSONObject("anhang") == null) return "Verdeckte Nachricht"   // f012: covered there too
    val info = message.optJSONObject("anhang") ?: return previewText(message.optString("text"))
    if (info.optBoolean("einmal")) return if (info.optString("art") == "sprache") "Sprachnachricht · Einmal anhören" else "Foto · Nur einmal ansehen"
    val label = when (info.optString("art")) {
        "bild" -> "Foto"; "video" -> if (info.optBoolean("rund")) "Videonachricht" else "Video"; "sprache" -> "Sprachnachricht"; "sticker" -> "Sticker"
        else -> "Datei: " + info.optString("name")
    }
    return message.optString("text").takeIf { it.isNotBlank() }?.let { "$label: ${previewText(it)}" } ?: label   // with its caption (2fcc3eef)
}

/** https only – except for a server on this phone (adb reverse in tests: 127.0.0.1 is the computer). */
/** What someone types into the server field: „lichat.example.org“ becomes „https://lichat.example.org“ (bf77cf96). */
fun completeServer(input: String): String {
    val t = input.trim()
    return if (t.isEmpty() || "://" in t) t else "https://$t"
}

fun checkServer(url: String): String {
    val uri = URI(url.trim())
    val local = uri.host in setOf("127.0.0.1", "localhost", "::1")
    if (uri.scheme != "https" && !(uri.scheme == "http" && local)) throw LiChatException("Server nur über https (http nur auf diesem Gerät)")
    return url.trim().trimEnd('/')
}

private fun staysHere(code: Int) { if (code in 300..399) throw LiChatException(LED_AWAY) }

/** On a message of mine: it goes out only when the person says so, never by itself ([Account.waitsForTap]). */
internal const val MISSED = "verpasst"

/** Nothing leaves this device until the person has said which devices are theirs (Sicherung.kt). Like no connection: what was written waits. */
class DevicesOpen : LiChatException(CONFIRM_FIRST)

class Server(url: String, var token: String? = null) {
    val url = checkServer(url)
    /** While this is true only what [quiet] names goes out, whatever part of LiChat wants to send. */
    internal var held: () -> Boolean = { false }
    private val lifted = ThreadLocal<Boolean>()
    /** For what the answer itself leads to: my list, and signing out. */
    internal fun <T> lifted(job: () -> T): T { lifted.set(true); try { return job() } finally { lifted.remove() } }
    private val quiet = setOf("/v1/messages/ack", "/v1/devices/me", "/v1/konto/loeschen")
    private fun mayGo(method: String, path: String) { if (method != "GET" && path !in quiet && lifted.get() != true && held()) throw DevicesOpen() }
    @Volatile private var open: HttpURLConnection? = null

    fun call(method: String, path: String, body: JSONObject? = null, timeoutS: Int = TIMEOUT_S): JSONObject {
        mayGo(method, path)
        val connection = (URI(url + path).toURL().openConnection() as HttpURLConnection).apply {
            instanceFollowRedirects = false          // my sign-in goes to my own server only
            requestMethod = method
            connectTimeout = 15_000
            readTimeout = timeoutS * 1000
            setRequestProperty("Content-Type", "application/json")
            token?.let { setRequestProperty("Authorization", "Bearer $it") }
        }
        open = connection
        try {
            if (body != null) {
                connection.doOutput = true
                connection.outputStream.use { it.write(body.toString().toByteArray()) }
            }
            val code = connection.responseCode.also(::staysHere)
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val text = stream?.use { String(it.readBytes()) } ?: ""
            // nginx answers a restart with an HTML page (502) – that is a server error, never a crash (Michelle 09.10.).
            val json = runCatching { if (text.isBlank()) JSONObject() else JSONObject(text) }.getOrNull()
            if (code !in 200..299) throw saidNo(path, json?.optString("error"), code,
                json?.optJSONArray("vorschlaege")?.let { a -> (0 until minOf(a.length(), 3)).mapNotNull { a.optString(it).takeIf { n -> n.isNotEmpty() } } } ?: emptyList()).also {
                it.reason = json?.opt("grund") as? String ?: ""
                it.wait = (json?.opt("warten") as? Number)?.toLong()?.coerceIn(1, 86_400) ?: 60
            }
            return json ?: throw LiChatException("Server: unverständliche Antwort ($code)")
        } catch (e: java.io.IOException) {
            throw unreachable(e)
        } finally {
            open = null
            connection.disconnect()
        }
    }

    /** Bytes in, bytes out – the attachments (up to 100 MB, no JSON around them). Going up in 64 KB pieces: [progress]
     *  hears (sent, total) after each, [cancelled] is asked before each (cf647f61). */
    fun raw(method: String, path: String, data: ByteArray? = null, progress: ((Long, Long) -> Unit)? = null,
            cancelled: () -> Boolean = { false }, most: Long? = null): ByteArray = exchange(method, path, data?.inputStream(), data?.size?.toLong() ?: 0, progress, cancelled, most)

    /** The same out of a file: a big one is never in memory as a whole (52726d8e). */
    fun upload(path: String, file: File, progress: ((Long, Long) -> Unit)? = null, cancelled: () -> Boolean = { false }, from: Long = 0, length: Long = file.length() - from): ByteArray =
        exchange("PUT", path, file.inputStream().also { it.channel.position(from) }, length, progress, cancelled)

    private fun exchange(method: String, path: String, data: java.io.InputStream?, size: Long, progress: ((Long, Long) -> Unit)?,
                         cancelled: () -> Boolean, most: Long? = null): ByteArray {
        mayGo(method, path)
        val connection = (URI(url + path).toURL().openConnection() as HttpURLConnection).apply {
            instanceFollowRedirects = false          // my sign-in goes to my own server only
            requestMethod = method
            connectTimeout = 15_000
            readTimeout = 120_000
            setRequestProperty("Content-Type", "application/octet-stream")
            token?.let { setRequestProperty("Authorization", "Bearer $it") }
        }
        try {
            if (data != null) {
                connection.doOutput = true
                connection.setFixedLengthStreamingMode(size)
                connection.outputStream.use { out ->
                    val piece = ByteArray(64 * 1024)
                    var sent = 0L
                    while (sent < size) {
                        if (cancelled()) throw UploadCancelled()
                        val n = data.read(piece, 0, minOf(piece.size.toLong(), size - sent).toInt())
                        if (n < 0) break
                        out.write(piece, 0, n)
                        sent += n
                        progress?.invoke(sent, size)
                    }
                }
            }
            val code = connection.responseCode.also(::staysHere)
            if (code !in 200..299) {
                val text = connection.errorStream?.use { String(it.readBytes()) } ?: ""
                val said = runCatching { JSONObject(text) }.getOrDefault(JSONObject())
                throw saidNo(path, said.optString("error"), code).also { it.wait = (said.opt("warten") as? Number)?.toLong()?.coerceIn(1, 86_400) ?: 60 }
            }
            if (most != null && connection.contentLengthLong > most) throw LiChatException(ALTERED)          // more than was announced is not read into memory
            return connection.inputStream.use { given -> if (most == null) given.readBytes() else {
                val all = java.io.ByteArrayOutputStream(); val piece = ByteArray(64 * 1024)
                while (true) { val n = given.read(piece); if (n < 0) break; all.write(piece, 0, n); if (all.size() > most) throw LiChatException(ALTERED) }
                all.toByteArray() } }
        } catch (e: java.io.IOException) {
            throw unreachable(e)
        } finally {
            runCatching { data?.close() }
            connection.disconnect()
        }
    }

    /** An attachment straight into the file [to], readable only by LiChat (Olaf 12.11.: Erika could not open a 67 MB file, the bytes were held in
     *  memory several times over). What is there already is not fetched again (a7f06566), and what came before a break stays: call it once
     *  more. [most]: as many bytes as were announced – with more nothing is kept. */
    fun fetch(path: String, to: File, most: Long, progress: (Long, Long) -> Unit = { _, _ -> }, cancelled: () -> Boolean = { false }) {
        if (to.length() > most) to.delete()
        var there = to.length()
        fun open() = (URI(url + path).toURL().openConnection() as HttpURLConnection).apply {
            instanceFollowRedirects = false          // my sign-in goes to my own server only
            connectTimeout = 15_000; readTimeout = 120_000
            setRequestProperty("Range", "bytes=$there-"); setRequestProperty("Accept-Encoding", "identity")
            token?.let { setRequestProperty("Authorization", "Bearer $it") }
        }
        var connection = open()
        try {
            var code = connection.responseCode.also(::staysHere)
            if (code == 416 && there > 0) { connection.disconnect(); to.delete(); there = 0; connection = open(); code = connection.responseCode }          // longer than what the server has
            if (code !in 200..299) throw saidNo(path, runCatching { JSONObject(connection.errorStream.use { String(it.readBytes()) }).optString("error") }.getOrNull(), code)
            val said = if (code == 206) Regex("bytes ([0-9]{1,15})-[0-9]{1,15}/([0-9]{1,15})").matchEntire(connection.getHeaderField("Content-Range").orEmpty()) else null
            if (said == null || said.groupValues[1].toLong() != there) there = 0          // an older server sends all of it
            val all = if (said != null && said.groupValues[1].toLong() == there) said.groupValues[2].toLong() else connection.contentLengthLong
            if (all > most) { to.delete(); throw LiChatException(ALTERED) }
            Large.room(to, all - there)
            java.io.RandomAccessFile(to, "rw").use { out ->
                to.setReadable(false, false); to.setReadable(true, true); to.setWritable(false, false); to.setWritable(true, true)
                out.setLength(there); out.seek(there)
                connection.inputStream.use { given ->
                    val piece = ByteArray(64 * 1024)
                    while (true) {
                        if (cancelled()) throw UploadCancelled()
                        val n = given.read(piece)
                        if (n < 0) break
                        there += n
                        if (there > most) { out.setLength(0); throw LiChatException(ALTERED) }
                        out.write(piece, 0, n)
                        if (all > 0) progress(there, all)
                    }
                }
                out.fd.sync()
            }
            if (there < all) throw java.io.EOFException("abgebrochen")
        } catch (e: java.io.IOException) {
            throw unreachable(e)
        } finally { connection.disconnect() }
    }

    /** Ends a waiting fetch at once – the network changed, a new connection is better than a dead one. */
    fun interrupt() {
        open?.disconnect()
    }
}

internal fun writePrivate(file: File, data: ByteArray, settled: Boolean = true) {
    ready(file.parentFile!!)
    val tmp = File(file.parentFile, file.name + ".tmp")
    tmp.outputStream().use { it.write(data); if (lasting) it.fd.sync() }
    tmp.setReadable(false, false); tmp.setReadable(true, true)
    tmp.setWritable(false, false); tmp.setWritable(true, true)
    if (!tmp.renameTo(file)) throw LiChatException("${file.name} nicht gespeichert")
    if (settled) settle(file.parentFile!!)
}

/** A folder of LiChat's own is there. It can only be missing room that keeps it away – said so, not that „the file“ is gone (5710e3f1). */
internal fun ready(folder: File): File { if (!folder.isDirectory && !folder.mkdirs() && !folder.isDirectory) throw LiChatException(NO_SPACE); return folder }

/** Off only in the tests: they save thousands of times, and no power cut can be tried there. */
private val lasting = System.getProperty("lichat.server") == null

/** The names in a folder last through a power cut from here on; the bytes alone would not be enough. */
internal fun settle(folder: File) { if (lasting) try { java.nio.channels.FileChannel.open(folder.toPath(), java.nio.file.StandardOpenOption.READ).use { it.force(true) } } catch (_: java.io.IOException) { } }

private fun sumOf(data: ByteArray) = java.security.MessageDigest.getInstance("SHA-256").digest(data).hex()

/** Several files that belong together: all of them or none, wherever the app ends in between. Written beside the old ones first; [READY] says that they are
 *  whole, with the sum of each: after a power cut an old one may still lie there beside half of the next. */
internal fun writeTogether(folder: File, files: List<Pair<String, ByteArray>>) = writeTogether(folder, files, emptyMap())

/** [lying]: name → SHA-256 of one that stays as it lies (d4840b5a). It is one of the set all the same and [READY] names it too: new keys must never come
 *  to lie beside a history that is not the one meant. → name → SHA-256 of all of them */
internal fun writeTogether(folder: File, files: List<Pair<String, ByteArray>>, lying: Map<String, String>): Map<String, String> {
    val names = files.map { it.first } + lying.keys
    finishTogether(folder, names)          // one that could not be finished the last time
    for ((name, data) in files) writePrivate(File(folder, name + FRESH), data, settled = false)          // all with the mark
    val sums = files.associate { (name, data) -> name to sumOf(data) } + lying
    writePrivate(File(folder, READY), sums.entries.joinToString("\n") { (name, sum) -> "$name $sum" }.toByteArray())
    if (!finishTogether(folder, names)) throw LiChatException(NOT_SAVED)
    return sums
}

/** What tells whether somebody touched a file since; null: cannot be told. */
private fun lookOf(file: File): String? = runCatching { java.nio.file.Files.readAttributes(file.toPath(), "unix:ino,size,lastModifiedTime,ctime").toSortedMap().toString() }.getOrNull()

/** Before these files are read: what was whole takes its place, what was not goes. */
internal fun finishTogether(folder: File, names: List<String>): Boolean {
    val ready = File(folder, READY); val there = names.map { File(folder, it) to File(folder, it + FRESH) }
    if (!ready.exists()) { there.forEach { (_, fresh) -> fresh.delete() }; return true }
    val sums = ready.readText().lines().associate { it.substringBefore(' ') to it.substringAfter(' ') }
    val whole = there.all { (old, fresh) -> (if (fresh.exists()) fresh else old).let { it.isFile && sumOf(it.readBytes()) == sums[old.name] } }
    for ((old, fresh) in there) if (!whole) fresh.delete() else if (fresh.exists() && !fresh.renameTo(old)) throw LiChatException(NOT_SAVED, detail = old.name)
    settle(folder)          // all of them before the mark goes
    if (!ready.delete()) throw LiChatException(NOT_SAVED)
    return whole
}
/** How long it waits before asking an unreachable server again for a change. */
internal var AHEAD_MS = 60_000L
/** What waits for a change, of one conversation and of all: the state is written with every save. */
internal const val AHEAD_COUNT = 200
internal const val AHEAD_CHAT = 512 * 1024
internal const val AHEAD_ALL = 2 * 1024 * 1024
/** Of a device just linked, until the one that let it in has said which are mine (Eigene.kt): {code, person, zufall, a?, wort?}. */
internal const val MET = "gegenstueck"
/** The link this device said „Verbinden“ to and that is not through yet. */
internal const val LINKING = "koppeln_offen"
private const val LINK_LASTS_S = 595L
private const val FRESH = ".neu"
private const val READY = "stand.fertig"
private val TOGETHER = listOf("state.bin", "chats.bin", "profile.bin")

internal fun seal(key: ByteArray, magic: ByteArray, plain: ByteArray): ByteArray {
    val nonce = ByteArray(12).also { SecureRandom().nextBytes(it) }
    val cipher = Cipher.getInstance("AES/GCM/NoPadding")
    cipher.init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
    cipher.updateAAD(magic)
    return magic + nonce + cipher.doFinal(plain)
}

internal fun unseal(key: ByteArray, magic: ByteArray, sealed: ByteArray): ByteArray {
    if (sealed.size < magic.size + 28 || !sealed.copyOfRange(0, magic.size).contentEquals(magic)) throw LiChatException("Daten beschädigt")
    val cipher = Cipher.getInstance("AES/GCM/NoPadding")
    cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, sealed, magic.size, 12))
    cipher.updateAAD(magic)
    return cipher.doFinal(sealed, magic.size + 12, sealed.size - magic.size - 12)
}

/** The new device's side of a link: asks for a code, then agrees on the number (see [Account.linkNumber]). */
class NewLink(address: String) {
    val server = Server(address)
    private val secret = Account.random64()
    val code: String
    var username = ""; private set
    var device: Device? = null; private set
    /** What the existing device drew: only the key it was made with belongs to that device ([Account.linkProves]). */
    internal var drawn = ""; private set
    /** The person read both numbers here too. */
    @Volatile internal var confirmed = false; private set

    init {
        val answer = server.call("POST", "/v1/kopplung", JSONObject()
            .put("nachweis", java.security.MessageDigest.getInstance("SHA-256").digest(secret.toByteArray()).hex()))
        if (answer.optInt("fassung") != 2) throw LiChatException(Account.LINK_TOO_OLD)
        code = answer.getString("code")
    }

    private val opened = System.nanoTime()

    val uri get() = Account.linkUri(server.url, code)

    /** The code is gone although an existing device had taken it: it said no – or its ten minutes are over. */
    fun gone() = if (System.nanoTime() - opened < 590_000_000_000) Account.LINK_REJECTED else Account.LINK_EXPIRED

    fun step(name: String, body: JSONObject): JSONObject =
        server.call("POST", "/v1/kopplung/${URLEncoder.encode(code, "UTF-8")}/$name", body.put("geheimnis", secret))

    /** Step 2: waits until an existing device took the code, then returns the number both show now. */
    fun agree(waitS: Long = 600, pollMs: Long = 1000, stopped: () -> Boolean = { false }): String {
        username = Account.linkWait(server, code, "username", waitS, pollMs, stopped).getString("username")
        val mine = Device(username).also { device = it }
        val identity = mine.identityKey()
        val salt = Account.random64()
        step("festlegung", JSONObject().put("festlegung", Account.linkCommitment(identity, salt)))
        val nonce = Account.linkWait(server, code, "zufall", 60, pollMs, stopped, ::gone).getString("zufall")
        if (!Account.linkKnows(nonce)) throw LiChatException(Account.LINK_OTHER_OLDER)          // never the number of before, whoever left the mark out
        step("schluessel", JSONObject().put("identity", b64(identity)).put("salz", salt))
        drawn = nonce
        return Account.linkNumber(code, username, identity, salt, nonce)
    }

    /** Waits until the person has said on this device whether both numbers are the same ([same]); the other device may refuse meanwhile. */
    fun awaitPerson(pollMs: Long = 200, stopped: () -> Boolean = { false }, same: () -> Boolean) {
        var round = 0
        while (!same()) {
            if (stopped()) throw LiChatException("Abgebrochen")
            if (++round % 15 == 0) try { Account.linkWait(server, code, "fassung", 0, pollMs, stopped, ::gone) } catch (e: LiChatException) { if (e.status != 0) throw e }
            Thread.sleep(pollMs)
        }
        confirmNumber()
    }

    /** „Zahl ist gleich“ on the new device. Without it nothing is signed in. */
    fun confirmNumber() {
        if (drawn.isEmpty()) throw LiChatException("Noch nicht verglichen")
        confirmed = true
    }
}

/** The only folder for unencrypted copies in between (in the account's folder); emptied when the process starts. */
const val PLAIN = "klartext"

class Account(val folder: File, private val key: ByteArray) {
    val info: JSONObject
    val device: Device
    val chats: JSONObject
    val profiles: JSONObject
    val server: Server
    /** Held while the state changes (never during a call to the server); the screens read under it too. */
    val lock = Any()
    /** Whose devices are whose, signed by the devices themselves (Geraeteliste.kt). */
    val lists = DeviceLists(this)
    internal val own = OwnDevices(this)
    /** Names with their server's address (Adressen.kt). */
    val addresses = Addresses(this)
    /** People on other servers (Fern.kt). */
    val fern = Elsewhere(this)
    /** What waits is written once more when the keys have changed meanwhile (Nachreichen.kt). */
    internal val renewal = Renewal(this)
    internal val amendments = Amendments(this)
    internal val early = Early(this)
    internal val again = Again(this)
    /** Does my server still know this device? */
    val signedOut = SignedOut(folder)
    /** Asking them, and being asked (Anfragen.kt). */
    val requests = Requests(this)
    /** Links into a group, and who wants in (Gruppenlink.kt). */
    val links = GroupLinks(this)
    /** Status for 24 hours (Status.kt). */
    val status = Status(this)
    /** People in the Fediverse, not encrypted (Fedi.kt). */
    val fedi = Fediverse(this)
    /** „… sendet mit Tönen“ (Hinweis.kt). */
    val hints = Hints(this)
    val phone = Phone(this)
    /** The encrypted backup, and coming back with it (Sicherung.kt). */
    val backups = Backups(this)
    val roles = Administrators(this)
    /** Messages that vanish (Verschwinden.kt). */
    val vanishing = Vanishing(this)
    /** Chats that still have to hear my picture and name – over a restart, too. Under the lock. */
    private fun oweMine(cid: String, gone: Boolean = false) {
        val all = profiles.optJSONObject("bild_offen") ?: JSONObject().also { profiles.put("bild_offen", it) }
        all.put(cid, gone || all.optBoolean(cid))          // true: that I have none any more is news, too
    }
    /** Chat → mids that arrived and still get their „zugestellt“ (card db70d358). */
    /** Receipts that still have to go out: chat → mids. Saved with everything else, a refusal or a restart loses none (323e61fa). Under the lock. */
    private fun owe(what: String, cid: String, mids: List<String>) {
        if (mids.isEmpty()) return
        val all = profiles.optJSONObject(what) ?: JSONObject().also { profiles.put(what, it) }
        all.put(cid, JSONArray(strings(all.optJSONArray(cid)) + mids))
    }
    private fun owed(what: String): Map<String, List<String>> = synchronized(lock) {
        profiles.optJSONObject(what)?.let { all -> all.keys().asSequence().associateWith { strings(all.optJSONArray(it)) } }.orEmpty() }
    private fun paid(what: String, cid: String, mids: List<String>) = synchronized(lock) {
        val all = profiles.optJSONObject(what) ?: return@synchronized
        val left = strings(all.optJSONArray(cid)) - mids.toSet()          // more may have come meanwhile
        if (left.isEmpty()) all.remove(cid) else all.put(cid, JSONArray(left))
        save()
    }
    private val typingSeen = mutableMapOf<String, MutableMap<String, Long>>()   // chat → sender → when (ms), never saved
    private val typed = mutableMapOf<String, Long>()                              // chat → when I last said „tippt“
    /** Chat → people who left and whose devices I take out of the MLS group (the first remaining member does it). */

    // Changing a group in order (5f2fec5e), see [change]
    /** Held while a change of a group is under way, also during the call to the server – never taken under [lock]. */
    private val changing = Any()
    /** For the tests: once, right before the server is asked whose turn it is. */
    internal var beforeOrder: (() -> Unit)? = null
    /** News from changes caught up beside the mailbox – the next fetch tells them. */
    internal val aside = mutableListOf<News>()
    /** Set by the standing connection, which tells the news of every fetch; called when I am back sooner than it noticed. */
    @Volatile var standing: (() -> Unit)? = null
    /** Seconds until the next look, when my server has no room for one more waiting fetch. */
    @Volatile var crowded = 0
    /** When the mailbox was last seen to its end; 0: not since the last break. */
    @Volatile private var upToDate = 0L
    /** Held while the mailbox is worked through – never taken under [lock] or [changing]. */
    private val emptying = Any()
    /** For the tests: as if the connection had been gone. */
    internal fun missed() { upToDate = 0; behind.away() }
    internal val behind = Behind(this)
    /** In the middle of a change or of the mailbox: nobody is asked from there. */
    internal fun busy() = Thread.holdsLock(lock) || Thread.holdsLock(changing) || Thread.holdsLock(emptying)
    private var emptied = 0
    /** Chats whose next change goes without the server's list (it does not fit this device). */
    private val unordered = mutableSetOf<String>()
    /** Chats whose list of devices has gaps; those joined whose list has not come yet. */
    private val oweRoster = mutableSetOf<String>()
    private var bareRosters = emptySet<String>()
    /** What [save] wrote last, once all of it had its place: digest of the content (only here in memory), SHA-256 and look of the file. */
    private class Written(val content: String, val sum: String, val look: String?)
    private var written = emptyMap<String, Written>()
    /** For the tests: what the last save wrote. */
    internal var wrote = emptyList<String>(); private set

    /** Packets from an epoch ahead that catching up was tried for. */
    private val triedAhead = mutableSetOf<String>()

    init {
        val accountFile = File(folder, "account.json")
        if (!accountFile.exists()) throw LiChatException("Noch kein Account")
        info = JSONObject(accountFile.readText())
        finishTogether(folder, TOGETHER)
        device = try { Device.load(File(folder, "state.bin").readBytes(), key) } catch (e: CoreException) {
            throw LiChatException("Gerätezustand lässt sich nicht öffnen")
        }
        chats = File(folder, "chats.bin").takeIf { it.exists() }?.let { JSONObject(String(unseal(key, CHATS_MAGIC, it.readBytes()))) } ?: JSONObject()
        profiles = File(folder, "profile.bin").takeIf { it.exists() }?.let { JSONObject(String(unseal(key, PROFILE_MAGIC, it.readBytes()))) }
            ?: JSONObject().put("me", JSONObject.NULL).put("people", JSONObject())
        amendments.look()
        val plain = info.optString("token")
        val token = if (plain.isNotEmpty()) {
            // An account from before 09.10. evening: the token moves out of account.json into token.bin (sealed), no new
            // sign-in (Michelle f09a8086: a copied account.json let someone fetch – and so lose – this device's packets).
            // The old token stays in backups of account.json – renewed at the first fetch (Michelle, renewTokenIfDue).
            writePrivate(File(folder, "token.bin"), seal(key, TOKEN_MAGIC, JSONObject().put("token", plain).put("erneuern", true).toString().toByteArray()))
            info.remove("token")
            writePrivate(accountFile, info.toString(1).toByteArray())
            plain
        } else {
            File(folder, "token.bin").takeIf { it.exists() }?.let { JSONObject(String(unseal(key, TOKEN_MAGIC, it.readBytes()))).optString("token") }
                ?.takeIf { it.isNotEmpty() } ?: throw LiChatException("Anmeldedaten fehlen – dieses Gerät bitte neu koppeln")
        }
        server = Server(info.getString("server"), token)
        server.held = { synchronized(lock) { own.returning } }
        knowsMine()
        putRight()
        status.tidy()
    }

    /** That there is a list of my devices stands outside of it as well: if it is gone, whatever took it, the server must not write a new one.
     *  Only an account from before 6c9e0340 never had one ([confirmedKeys], once). */
    private fun knowsMine() {
        val had = info.optBoolean(KNOWS_MINE) || !File(folder, "profile.bin").exists() || listOf("liste", "listen", "gekoppelt").any(profiles::has)
        if (!profiles.has("geraete_ok") && had) {
            profiles.put("geraete_ok", JSONArray().put(b64(device.identityKey())))
            if (!profiles.has(MET) && !profiles.has(RETURNING)) profiles.put(RETURNING, JSONObject().put("stand", LIST_GONE))          // the person says it, as after a backup
        }
        if (profiles.has("geraete_ok") && !info.optBoolean(KNOWS_MINE)) remembersMine()
    }
    private fun remembersMine() {
        info.put(KNOWS_MINE, true)
        try { writePrivate(File(folder, "account.json"), info.toString(1).toByteArray()) } catch (_: Exception) { info.remove(KNOWS_MINE) }          // no room: with the next start
    }

    /** At the start: what an ended LiChat left as „Wird gesendet“ is „Nicht gesendet“ (it goes out again with the next
     *  connection, 9507972f), and a message that got in twice stands there once (dff8b7a0: the list crashed on it). */
    internal fun putRight() = synchronized(lock) {
        var changed = false
        for (cid in chats.keys().asSequence().toList()) {
            val chat = chat(cid)
            for (m in liveMessagesAll(cid)) if (m.optString("status") == "wartet" && m.optString("from") == username) {
                m.put("status", "fehler"); changed = true
            }
            for (m in liveMessagesAll(cid)) m.optJSONObject("anhang")?.let {
                tidyAttachment(it)
                if (it.has("beschreibung") && it.optBoolean("einmal") && (if (m.optString("from") == username) m.optString("status") == "gesendet" && !m.has("kein_platz") else onceState(m) != "neu")) { forgetWords(m); changed = true }
            }
            if (onceEach(chat)) changed = true
        }
        if (!profiles.optBoolean("lesemarken")) {          // 84732f1b: from here on no marker means „nothing read yet“ – not for what was there before
            for (cid in chats.keys().asSequence().toList()) readSoFar(chat(cid), chat(cid).getJSONArray("messages"))
            profiles.put("lesemarken", true); changed = true
        }
        if (changed) save()
    }

    /** Every mid once per chat – the list on the screen uses it as its key. The same one from another sender is no copy:
     *  that message stays, without the borrowed mid. */
    internal fun onceEach(chat: JSONObject): Boolean {
        val list = chat.optJSONArray("messages") ?: return false
        val seen = mutableMapOf<String, String>()
        val kept = JSONArray()
        var changed = false
        for (i in 0 until list.length()) {
            val m = list.getJSONObject(i)
            val mid = m.optString("mid")
            if (mid.isNotEmpty()) {
                val from = seen[mid]
                if (from != null) {
                    changed = true
                    if (from == m.optString("from")) continue
                    m.remove("mid")
                } else seen[mid] = m.optString("from")
            }
            kept.put(m)
        }
        if (changed) chat.put("messages", kept)
        return changed
    }

    val username: String get() = info.getString("username")
    val deviceId: String get() = info.getString("device")

    companion object {
        fun register(folder: File, server: String, invite: String, username: String, newKey: () -> ByteArray): Account {
            if (File(folder, "account.json").exists()) throw LiChatException("Hier gibt es schon einen Account")
            folder.mkdirs()
            val key = newKey()
            val anonymous = Server(server)
            val device = Device(username)
            // The real name does not go along (930e680d): the server suggests free names by the user name alone.
            val answer = anonymous.call("POST", "/v1/register", JSONObject().put("invite", invite).put("username", username)
                .put("identity", b64(device.identityKey())))
            val info = JSONObject().put("server", anonymous.url).put("username", username).put(KNOWS_MINE, true)
                .put("device", answer.getString("device"))
            // Key packages are made – their private halves kept in the state – before they are offered.
            val packages = device.keyPackages(SUPPLY.toUInt())
            val reserve = device.lastResortKeyPackage()
            lay(folder, key, device, answer.getString("token"), JSONObject(), JSONObject().put("me", JSONObject.NULL).put("people", JSONObject())
                .put("geraete_ok", JSONArray().put(b64(device.identityKey()))).put("vorrat_kann", ABLE), info)
            device.close()
            val account = Account(folder, key)
            account.save()
            account.server.call("POST", "/v1/key-packages", JSONObject().put("key_packages", JSONArray(packages.map { b64(it) })))
            account.server.call("PUT", "/v1/key-packages/last-resort", JSONObject().put("key_package", b64(reserve)))
            account.addresses.first()
            account.invitedBy = answer.optString("von").takeIf { Regex("[a-z0-9._-]{2,32}").matches(it) }
            return account
        }

        /** The files of an account that came out of a backup, was just linked or is new; account.json last: now there is one. */
        internal fun lay(folder: File, key: ByteArray, device: Device, token: String, chats: JSONObject, profiles: JSONObject, info: JSONObject) {
            writePrivate(File(folder, "state.bin"), device.save(key))
            writePrivate(File(folder, "token.bin"), seal(key, TOKEN_MAGIC, JSONObject().put("token", token).toString().toByteArray()))
            writePrivate(File(folder, "chats.bin"), seal(key, CHATS_MAGIC, chats.toString().toByteArray()))
            writePrivate(File(folder, "profile.bin"), seal(key, PROFILE_MAGIC, profiles.toString().toByteArray()))
            writePrivate(File(folder, "account.json"), info.toString(1).toByteArray())
        }

        /** (server, code) from an invitation's QR code or link (Olaf 10.10.: „der qr code übergibt alle daten zum server“):
         *  lichat://einladung?server=…&code=…, or the page https://host/e/CODE that any phone camera opens.
         *  f5bb8c36: also in the middle of a message, „Komm zu LiChat: https://…“. Two different ones: none, nobody knows which is meant. */
        fun parseInviteUri(text: String): Pair<String, String>? {
            val clean = text.trim()
            if (clean.any(Char::isWhitespace)) return clean.split(Regex("\\s+")).mapNotNull { word ->
                word.trim { it in "„“”‚‘’\"'()<>[],;:!." }.takeIf { "://" in it }?.let { parseInviteUri(it) } }.distinct().singleOrNull()
            Regex("^(https?://[^/\\s]+)/e/([A-Za-z0-9-]{4,40})/?$").find(clean)?.let { return if (LINK_SERVER.matches(it.groupValues[1])) it.groupValues[1] to it.groupValues[2].uppercase() else null }
            val uri = runCatching { URI(clean) }.getOrNull() ?: return null
            if (uri.scheme != "lichat" || uri.host != "einladung") return null
            val query = linkQuery(uri) ?: return null
            val code = query["code"]?.takeIf { LINK_CODE.matches(it) }?.uppercase() ?: return null
            return (query["server"] ?: "") to code
        }

        // -------------------------------------------------------------------------------------- linking (card da5cbfcb)
        // Like Signal: the NEW device shows a code, an existing device of the person accepts it, then the new device
        // makes its keys for that name and signs in once; the existing device puts it into every conversation.

        /** What the new device's QR code says (Olaf: „per QR-Code koppeln“): lichat://koppeln?server=…&code=… */
        fun linkUri(server: String, code: String) = "lichat://koppeln?server=${URLEncoder.encode(server, "UTF-8")}&code=$code"

        /** 16 bytes of SHA-256 over a user's identity keys (sorted byte-wise) – what a contact QR carries (89aae55d);
         *  the same as Python's Account.fingerprint, so a phone's code works in the Ubuntu app and back. */
        fun fingerprint(identities: Collection<ByteArray>): String {
            val sorted = identities.sortedWith { a, b ->
                (0 until minOf(a.size, b.size)).firstOrNull { a[it] != b[it] }?.let { (a[it].toInt() and 0xFF) - (b[it].toInt() and 0xFF) } ?: (a.size - b.size)
            }
            return java.security.MessageDigest.getInstance("SHA-256").digest(sorted.fold(ByteArray(0)) { all, k -> all + k }).hex().take(32)
        }

        /** What a link may name as its server and its code (1ede65eb): both are shown, so neither may be a sentence. shared/links/faelle.json, the same on Ubuntu. */
        private val LINK_SERVER = Regex("(https?://(\\[[0-9A-Fa-f:.]{2,45}\\]|[\\p{L}\\p{N}.-]{1,253})(:[0-9]{1,5})?/?)?")
        private val LINK_CODE = Regex("[A-Za-z0-9-]{4,40}")

        /** What a link says, by name; null if it is broken or its server is none. */
        private fun linkQuery(uri: URI): Map<String, String>? = (uri.rawQuery ?: "").split("&").mapNotNull { part -> part.split("=", limit = 2).takeIf { it.size == 2 } }
            .associate { (k, v) -> k to (runCatching { java.net.URLDecoder.decode(v, "UTF-8") }.getOrNull() ?: return null) }
            .takeIf { LINK_SERVER.matches(it["server"] ?: "") }

        private val NAME_OR_ADDRESS = Regex("[a-z0-9._-]{2,32}(@[a-z0-9.-]{3,253}(:[0-9]{1,5})?)?")

        /** (server, name, fingerprint) from a scanned/pasted lichat://kontakt link, or null. */
        fun parseContactUri(text: String): Triple<String, String, String>? {
            val uri = runCatching { URI(text.trim()) }.getOrNull() ?: return null
            if (uri.scheme != "lichat" || uri.host != "kontakt") return null
            val query = linkQuery(uri) ?: return null
            // Only names a server gives out, here or elsewhere (1ede65eb).
            val name = query["name"]?.trim()?.lowercase()?.takeIf { NAME_OR_ADDRESS.matches(it) } ?: return null
            return Triple(query["server"] ?: "", name, query["weiter"]?.ifEmpty { null } ?: query["fp"] ?: "")
        }

        /** The beginning of the person's list of devices in their contact link (Geraeteliste.kt), if it is there. */
        fun contactAccount(text: String): String? = Regex("[?&]konto=([0-9a-f]{32})(&|$)").find(text.trim())?.groupValues?.get(1)

        /** The address behind the person's name in their contact link (Adressen.kt), if it is there. */
        fun contactAddress(text: String): String? = Regex("[?&]adresse=([A-Za-z0-9.-]{3,253})(&|$)").find(text.trim())?.groupValues?.get(1)?.lowercase()

        /** Passed on by somebody else, not that person's own code (47363330): never verified. */
        fun passedOn(text: String): Boolean = parseContactUri(text) != null &&
            URI(text.trim()).rawQuery.orEmpty().split("&").any { it == "weiter" || it.startsWith("weiter=") }

        /** (server, code) from a scanned/pasted lichat://koppeln link, or null. */
        /** Meant as a link into a group, whole or not – GroupLinks.look says what is wrong with it. */
        fun groupLinkLike(text: String) = Regex("^(https?://[^/\\s]+/g#|lichat://gruppe\\b)").containsMatchIn(text.trim())

        fun parseLinkUri(text: String): Pair<String, String>? {
            val uri = runCatching { URI(text.trim()) }.getOrNull() ?: return null
            if (uri.scheme != "lichat" || uri.host != "koppeln") return null
            val query = linkQuery(uri) ?: return null
            val code = query["code"]?.takeIf { LINK_CODE.matches(it) }?.uppercase() ?: return null
            return (query["server"] ?: "") to code
        }

        // Linking a second device (da5cbfcb, since 6c9e0340 bound to that device and confirmed). The new one shows a code;
        // both then show the same six digits, made from its key, and only „Verbinden“ on the existing one lets it in. The
        // key is fixed before the existing device adds its random value: a server in between cannot try keys until the
        // digits match. The twin of Python's NewLink/request_link – the same texts are hashed.

        const val LINK_TOO_OLD = "Dein LiChat-Server kann das sichere Koppeln noch nicht – er muss zuerst aktualisiert werden"
        const val LINK_REJECTED = "Die Geräte sind nicht verbunden. Fang auf dem neuen Gerät noch einmal an, dort kommt ein neuer QR-Code."
        const val LINK_EXPIRED = "Die Geräte sind nicht verbunden, der QR-Code ist abgelaufen. Lass dir auf dem neuen Gerät einen neuen anzeigen."
        const val LINK_UNKNOWN = "Diesen Code gibt es nicht oder er ist abgelaufen. Vergleiche ihn mit dem neuen Gerät oder zeige dort einen neuen an."

        const val LINK_OTHER_OLDER = "Aktualisiere LiChat auf deinem anderen Gerät. Dort steht nach etwa zwei Minuten „Abgelaufen“, das macht nichts. Fang nach dem Update hier neu an."
        const val LINK_NEW_OLDER = "Aktualisiere LiChat auf dem neuen Gerät und fang dort neu an. Dass dort „abgelehnt“ steht, liegt nur an der älteren Version. Verbunden ist noch nichts."
        private const val LINK_CHANGED = "Der Schlüssel des neuen Geräts wurde unterwegs verändert – nicht verbunden"

        private fun digest(vararg lines: String) = java.security.MessageDigest.getInstance("SHA-256").digest(lines.joinToString("\n").toByteArray())
        fun random64(): String = ByteArray(32).also { SecureRandom().nextBytes(it) }.hex()
        private fun plainCode(code: String) = code.uppercase().filter { it.isLetterOrDigit() }

        // What is hashed here is the same in linux/lichat/account.py; shared/pruefzahl/faelle.json holds both to it.
        // „zufall“ is 64 digits as before: a mark (8), a fresh r (16), and what ties it to the key of the device that drew it (40).

        private val linkMark = digest("LiChat-Kopplung-3").hex().take(8)
        internal fun linkKnows(drawn: String) = Regex("[0-9a-f]{64}").matches(drawn) && drawn.startsWith(linkMark)

        internal fun linkDraw(code: String, username: String, identity: ByteArray, r: String = random64().take(16)): String =
            linkMark + r + digest("LiChat-Gegenstueck-3", plainCode(code), username, b64(identity), r).hex().take(40)

        /** Whether [drawn] was made by the device with this key. */
        internal fun linkProves(code: String, username: String, identity: ByteArray, drawn: String): Boolean =
            linkKnows(drawn) && linkDraw(code, username, identity, drawn.substring(8, 24)) == drawn

        /** The six digits both devices show. */
        fun linkNumber(code: String, username: String, identity: ByteArray, salt: String, drawn: String): String {
            val number = java.math.BigInteger(1, digest("LiChat-Kopplung-3", plainCode(code), username, b64(identity), salt, drawn).copyOf(8))
                .mod(java.math.BigInteger.valueOf(1_000_000)).toInt()
            return "%03d %03d".format(java.util.Locale.ROOT, number / 1000, number % 1000)
        }

        fun linkCommitment(identity: ByteArray, salt: String): String = digest("LiChat-Festlegung-3", b64(identity), salt).hex()
        /** How a LiChat before 1.5 does it: only to say so, never to go on with it. */
        internal fun linkCommitmentBefore(identity: ByteArray, salt: String): String = digest("LiChat-Festlegung-2", b64(identity), salt).hex()

        private fun linkPath(code: String) = "/v1/kopplung/${URLEncoder.encode(code, "UTF-8")}"

        /** The link's state as soon as the other side did its step ([field] is there). */
        fun linkWait(server: Server, code: String, field: String, waitS: Long, pollMs: Long, stopped: () -> Boolean = { false },
                     gone: () -> String = { LINK_EXPIRED }): JSONObject {
            val end = System.currentTimeMillis() + waitS * 1000
            while (true) {
                val state = linkState(server, code, gone)
                if (state.optInt("fassung") != 2) throw LiChatException(LINK_TOO_OLD)
                if (state.has(field)) return state
                if (stopped()) throw LiChatException("Abgebrochen")
                if (System.currentTimeMillis() > end) throw LiChatException("Abgelaufen – bitte noch einmal beginnen")
                Thread.sleep(pollMs)
            }
        }

        private fun linkState(server: Server, code: String, gone: () -> String): JSONObject = try { server.call("GET", linkPath(code)) }
            catch (e: LiChatException) { throw if (e.status == 404) LiChatException(gone()) else e }

        /** New device, step 3: once the existing device said „Verbinden“ – signed in with the key whose number was shown.
         *  The name stays on this device – never on the server (Michelle). */
        fun linkFinish(folder: File, link: NewLink, name: String, waitS: Long = 600, pollMs: Long = 1000, stopped: () -> Boolean = { false },
                       newKey: () -> ByteArray): Account {
            if (File(folder, "account.json").exists()) throw LiChatException("Hier gibt es schon einen Account")
            if (!link.confirmed) throw LiChatException("Tipp zuerst hier auf „Ja, gleiche Zahl“.")
            linkWait(link.server, link.code, "bestaetigt", waitS, pollMs, stopped, link::gone)
            val device = link.device ?: throw LiChatException("Noch nicht verglichen")
            val username = link.username
            val answer = link.step("geraet", JSONObject())
            val packages: List<ByteArray>; val reserve: ByteArray
            val account = try {
                if (answer.getString("username") != username) throw LiChatException("Die Geräte sind nicht verbunden. Der Server hat einen anderen Account genannt. Fang bitte noch einmal an.")
                folder.mkdirs()
                val key = newKey()
                val identity = b64(device.identityKey())
                val info = JSONObject().put("server", link.server.url).put("username", username).put(KNOWS_MINE, true)
                    .put("device", answer.getString("device"))
                packages = device.keyPackages(SUPPLY.toUInt()); reserve = device.lastResortKeyPackage()
                // All of it before account.json: an account that is there without what it waits for would take everybody the server names.
                val profiles = JSONObject().put("me", JSONObject.NULL).put("people", JSONObject()).put("gekoppelt", System.currentTimeMillis() / 1000).put("vorrat_kann", ABLE)
                    .put("geraete_ok", JSONArray().put(identity))
                    // The other device by its key, my others by its word (Eigene.kt) – never by what the server names.
                    .put(MET, JSONObject().put("code", link.code).put("person", username).put("zufall", link.drawn))
                if (name.isNotBlank()) profiles.put("geraetename", name.trim().take(40))
                lay(folder, key, device, answer.getString("token"), JSONObject(), profiles, info)
                device.close()
                Account(folder, key).also { it.save() }
            } catch (e: Throwable) {          // no room: my server already knows it, and my other device would keep one that is not there
                File(folder, "account.json").delete()
                runCatching { Server(link.server.url, answer.getString("token")).call("DELETE", "/v1/devices/me") }          // (by its number the server refuses it: that is for the others)
                throw e
            }
            // The address first: my other device sees this one as soon as its reserve is there. A package from before the address would
            // make it „too old“ for the conversations that have one – out for an hour, without a word.
            account.addresses.first()
            if (account.profiles.optString("adresse_vorrat").isEmpty()) {
                account.server.call("POST", "/v1/key-packages", JSONObject().put("key_packages", JSONArray(packages.map { b64(it) })))
                account.server.call("PUT", "/v1/key-packages/last-resort", JSONObject().put("key_package", b64(reserve)))
            }
            return account
        }
    }

    data class OwnDevice(val id: String, val since: Long, val isThis: Boolean, val name: String, val unconfirmed: Boolean = false)

    /** A device that wants to join: the number to compare, and the key it stands for. */
    class LinkRequest(val code: String, val number: String, val identity: ByteArray) {
        internal val opened = System.nanoTime()
        /** Refused, broken off or done: nothing can be let in with it any more. */
        @Volatile internal var over = false
    }

    /** Existing device, step 1: that code may be my new device. Nothing is let in by this – first the number is compared. */
    fun requestLink(typed: String, waitS: Long = 60, pollMs: Long = 1000): LinkRequest {
        // typed, or the scanned lichat://koppeln link
        val code = parseLinkUri(typed)?.let { (other, code) ->
            if (other.isNotEmpty() && other.trimEnd('/') != server.url.trimEnd('/')) throw LiChatException("Das neue Gerät hat einen anderen Server gewählt")
            code
        } ?: typed.trim()
        // An old server would let the device in with the next call already.
        if (linkState(server, code) { LINK_UNKNOWN }.optInt("fassung") != 2) throw LiChatException(LINK_TOO_OLD)
        server.call("POST", "/v1/kopplung/annehmen", JSONObject().put("code", code).put("fassung", 2))
        try {
            val first = linkWait(server, code, "festlegung", waitS, pollMs)
            if (first.has("identity") || first.has("salz")) throw LiChatException(LINK_CHANGED)          // its key has to come after what is drawn here
            val commitment = first.getString("festlegung")
            val nonce = linkDraw(code, username, device.identityKey())
            server.call("POST", "${linkPath(code)}/zufall", JSONObject().put("zufall", nonce))
            val state = linkWait(server, code, "identity", waitS, pollMs)
            val identity = unb64(state.getString("identity"))
            val salt = state.optString("salz")
            if (linkCommitment(identity, salt) != commitment)
                throw LiChatException(if (linkCommitmentBefore(identity, salt) == commitment) LINK_NEW_OLDER else LINK_CHANGED)
            return LinkRequest(code, linkNumber(code, username, identity, salt, nonce), identity)
        } catch (e: Exception) {
            rejectLink(code)
            throw e
        }
    }

    /** „Nicht verbinden“: the code is gone, the new device learns it. Without a connection it runs out by itself. */
    fun rejectLink(code: String) {
        try { server.call("POST", "${linkPath(code)}/ablehnen", JSONObject()) } catch (e: LiChatException) { }
    }

    fun rejectLink(request: LinkRequest) { request.over = true; rejectLink(request.code) }

    /** „Verbinden“: exactly the key whose number was compared gets in, then into every conversation, and only now the
     *  history goes to it. The new device asks its person too, so this waits until the code runs out ([waitS] null). Returns the new device's id. */
    fun confirmLink(request: LinkRequest, waitS: Long? = null, pollMs: Long = 1000, stopped: () -> Boolean = { false }): String {
        if (request.over) throw LiChatException(LINK_EXPIRED)
        request.over = true          // one try
        val key = b64(request.identity)
        own.linking = key
        try { return confirm(request, key, waitS ?: (LINK_LASTS_S - (System.nanoTime() - request.opened) / 1_000_000_000).coerceAtLeast(1), pollMs, stopped) } finally { own.linking = null }
    }

    private fun confirm(request: LinkRequest, key: String, waitS: Long, pollMs: Long, stopped: () -> Boolean): String {
        confirmedKeys()
        // On the disk before my server is told: however this ends before the device is in, it is taken back (own.takeBack).
        synchronized(lock) { profiles.put(LINKING, JSONObject().put("code", request.code).put("schluessel", key)); save() }
        val id = try {
            server.call("POST", "${linkPath(request.code)}/bestaetigen", JSONObject().put("identity", key))
            val id = linkWait(server, request.code, "device", waitS, pollMs, stopped) { LINK_EXPIRED }.getString("device")
            if (directory(username)[id]?.contentEquals(request.identity) != true) throw LiChatException("Angemeldet hat sich ein anderes Gerät – nicht verbunden")
            if (stopped()) throw LiChatException("Abgebrochen")
            id
        } catch (e: Exception) {
            try { own.takeBack() } catch (_: LiChatException) { }          // without a connection: with the next fetch
            throw e
        }
        synchronized(lock) {
            profiles.put("geraete_ok", JSONArray((confirmedKeys() + key).distinct().sorted())); profiles.remove(LINKING)
            own.oweWord(key); save()
        }
        try { syncOwnDevices() } catch (e: LiChatException) { ownTried = System.currentTimeMillis() - 3300_000L }      // the rest follows by itself; what comes now must not be lost with it
        try { ownGroup() } catch (e: LiChatException) { }            // my devices' private group (holds the new one now)
        try { own.sayWords() } catch (e: LiChatException) { }          // before anything else in it
        giveHistory(id)       // Olaf: „synchronisieren sich einmal und bleiben dann synchronisiert“
        return id
    }

    internal fun linkGone(code: String) {
        try { server.call("POST", "${linkPath(code)}/ablehnen", JSONObject()) } catch (e: LiChatException) { if (!refused(e)) throw e }
    }

    /** Keys of my devices let in on this one. From before 6c9e0340 there is no list: those signed in by then count. */
    fun confirmedKeys(): List<String> {
        if (!profiles.has("geraete_ok")) {
            val listed = directory(username).values.map { b64(it) }
            synchronized(lock) {
                if (!profiles.has("geraete_ok")) {
                    profiles.put("geraete_ok", JSONArray((listed + b64(device.identityKey())).distinct().sorted()))
                    save(); remembersMine()
                }
            }
        }
        return profiles.getJSONArray("geraete_ok").let { a -> (0 until a.length()).map { a.getString(it) } }
    }

    /** The devices that belong into my conversations: confirmed here, or on my signed list (confirmed on another one of mine).
     *  What the server lists beyond that is never taken in – it could name a device of its own. */
    internal fun myKeys(): Set<String> = synchronized(lock) { own.trusted() }

    // ------------------------------------------------------------------------------------------ my devices' own group
    // A conversation of my devices only („intern“, never shown): the history goes through it once when a device is
    // linked, my settings follow on every change. The twin of Python's own_group/send_history – the same format.

    /** Usually one. Two when two devices without one began at the same time, or when one did not know the group the others had. */
    fun ownGroups(): List<String> = synchronized(lock) { internGroups().filter(own::good) }
    internal fun internGroups(): List<String> = synchronized(lock) { chats.keys().asSequence().filter { chats.getJSONObject(it).optBoolean("intern") && chats.getJSONObject(it).optString("removed").isEmpty() }.toList() }

    /** The latest: whoever began it had no other and took in everyone. */
    fun ownGroupId(): String? = ownGroups().lastOrNull()

    private val ownMaking = Any()

    /** The conversations people see (without my devices' own group; requests from the Fediverse stand apart). */
    fun visibleChats(): List<String> = chats.keys().asSequence().filter { chats.getJSONObject(it).let { c -> !c.optBoolean("intern") && !c.optBoolean("anfrage") && !own.waiting(c) } }.toList()

    fun ownGroup(): String? = synchronized(ownMaking) { newOwnGroup() }

    private fun newOwnGroup(): String? {
        ownGroupId()?.let { return it }
        if (synchronized(lock) { own.held() || own.unclear() }) return null
        val listed = directory(username)
        val packages = mutableListOf<ByteArray>()
        val devices = mutableListOf<String>()
        val mine = myKeys()
        for (id in listed.filter { (id, key) -> id != deviceId && b64(key) in mine }.keys.sorted()) {
            val claimed = server.call("POST", "/v1/key-packages/${URLEncoder.encode(username, "UTF-8")}", JSONObject().put("device", id)).getJSONArray("key_packages")
            for (i in 0 until claimed.length()) {
                val item = claimed.getJSONObject(i)
                val bytes = unb64(item.getString("key_package"))
                val owner = try { keyPackageOwner(bytes) } catch (e: CoreException) { continue }
                if (item.getString("device") == id && owner.identity == username && listed[id]?.contentEquals(owner.signatureKey) == true) {
                    packages.add(bytes); devices.add(id)
                }
            }
        }
        if (packages.isEmpty()) return null
        val roster = JSONObject().put(username, JSONArray((devices + deviceId).sorted()))
        val cid: String
        synchronized(lock) {
            val started = device.startConversation(packages)
            cid = started.conversation.hex()
            chats.put(cid, newChat().put("roster", roster).put("intern", true))
            val hello = encrypted(cid, JSONObject().put("t", "roster").put("devices", roster).put("title", "").put("intern", true))
            // On the disk with the group: broken off right here, they would stand in it for ever and never hear of it.
            owe(devices, listOf(b64(byteArrayOf(WELCOME) + started.welcome), b64(byteArrayOf(MLS) + hello)))
            save()
        }
        sendOut()
        return cid
    }

    internal fun tellOwnDevices(content: JSONObject) {
        if (content.optString("chat") == CALLS) return          // only on this device
        if (isFediId(content.optString("chat"))) return fedi.setting(content)
        if (!synchronized(lock) { own.waits().also { if (it) own.later(content) } }) {
            // Broken off: it holds here, and the others hear of it with the next fetch – no error for that. What the server refuses for good is not said again.
            try { return toOwnGroups(content) } catch (e: LiChatException) { if (refused(e)) throw e }
            return synchronized(lock) { own.later(content) }
        }
        try { own.sayLater() } catch (_: LiChatException) { }          // in its turn, kept until it is out: with the next fetch
    }

    internal fun toOwnGroups(content: JSONObject) { for (cid in ownGroups()) if (targets(cid).isNotEmpty()) groupMessage(cid, content, null) }

    // What my devices tell each other goes out when it changes. A device that was not in the group then never heard it (28.12.: linking had
    // broken off before the group was made). So each asks once, with what it has itself; the others answer. Only gaps are filled.

    /** When a group was last begun because there was none. */
    @Volatile internal var ownGroupTried = 0L

    /** After each fetch, and in this order: a group, the question, the answers. The twin of Python's _keep_own_state. */
    private fun keepOwnState() {
        val (alone, fresh) = synchronized(lock) {
            val mine = lists.known(username)?.devices?.map { b64(it) } ?: strings(profiles.optJSONArray("geraete_ok"))
            // Fresh: the device that let me in is just making it.
            mine.none { it != b64(device.identityKey()) } to (kotlin.math.abs(System.currentTimeMillis() / 1000 - profiles.optLong("gekoppelt")) < 600)
        }
        if (alone || profiles.has("verlauf_offen") || synchronized(lock) { own.held() }) return
        if (ownGroupId() == null) {
            if (fresh || System.currentTimeMillis() - ownGroupTried < 3600_000L) return
            ownGroupTried = System.currentTimeMillis()
            ownGroup() ?: return
        }
        val cid = ownGroupId() ?: return
        val ask = profiles.optString("stand_gefragt") != cid
        if (turnOf(cid) == null || targets(cid).isEmpty() || !ask && !profiles.optBoolean("stand_schuldig")) return
        val parts = synchronized(lock) { ownState() }
        if (ask) parts[0].put("bitte", true)
        for (part in parts) tellOwnDevices(part.put("t", "stand"))
        synchronized(lock) { profiles.put("stand_gefragt", cid); profiles.remove("stand_schuldig"); save() }
    }

    private val ownSettings = listOf("lesebestaetigungen", "tippanzeige", "anfragen_an", "status_an", "kopplungshinweis")
    private val ownChat = listOf("stumm", "angeheftet", "lesebestaetigungen", "gelesen_mid", "archiviert", "ton")

    /** What my other devices may lack, in parts: a picture each (under the lock). */
    private fun ownState(): List<JSONObject> {
        val first = JSONObject().put("einstellungen", JSONObject().also { o -> for (k in ownSettings) if (profiles.has(k)) o.put(k, profiles.optBoolean(k)) })
            .put("blockiert", JSONArray(blocked.keys().asSequence().toList().sorted()))
            .put("gespraeche", JSONObject().also { all -> for (cid in visibleChats()) if (cid != CALLS && !isFediId(cid)) {
                val chat = chat(cid); val kept = JSONObject()
                for (k in ownChat) chat.opt(k)?.let { if (it != JSONObject.NULL && it != "" && it != false) kept.put(k, it) }
                if (kept.length() > 0) all.put(cid, kept)
            } })
        status.ownState(first)
        profiles.optJSONObject("name")?.takeIf { it.length() > 0 }?.let { first.put("name", JSONObject(it.toString())) }
        val pictures = contactPictures.let { all -> all.keys().asSequence().toList().mapNotNull { n -> (all.opt(n) as? String)?.takeIf { it.isNotEmpty() }?.let { JSONObject().put("kontaktbilder", JSONObject().put(n, it)) } } }
        return listOf(first) + listOfNotNull((profiles.opt("me") as? String)?.takeIf { it.isNotEmpty() }?.let { JSONObject().put("bild", it) }) + pictures
    }

    /** From another device of mine (under the lock): what is empty here is filled, nothing here is replaced or emptied. */
    private fun heardOwnState(data: JSONObject, arrived: Double) {
        fun fits(v: Any?) = (v as? String)?.takeIf { it.isNotEmpty() && it.length <= PICTURE_MAX * 2 }
        if (data.opt("bitte") == true) profiles.put("stand_schuldig", true)
        readUnsaid()
        data.optJSONObject("einstellungen")?.let { told -> for (k in ownSettings) if (!profiles.has(k) && told.opt(k) is Boolean) profiles.put(k, told.getBoolean(k)) }
        if (!status.wanted) profiles.remove("status_fremde")
        for (name in data.optJSONArray("blockiert").texts()) if (!blocked.has(name)) { blocked.put(name, System.currentTimeMillis() / 1000); notCompared(name); status.block(name) }
        data.optJSONObject("gespraeche")?.let { told -> for (cid in told.keys()) {
            val chat = chats.optJSONObject(cid)?.takeIf { !it.optBoolean("intern") } ?: continue
            val kept = told.optJSONObject(cid) ?: continue
            for (k in ownChat) if (!chat.has(k) && !kept.isNull(k)) { chat.put(k, kept.get(k)); if (k == "gelesen_mid") { chat.remove("gelesen_hier"); toldSoFar(chat) } }          // whether to say so was up to the device it was read on
        } }
        data.optJSONObject("name")?.let { told ->
            val name = JSONObject(); for (k in listOf("vorname", "nachname")) name.put(k, (told.opt(k) as? String).orEmpty().take(40))
            fun some(o: JSONObject?) = o != null && (o.optString("vorname") + o.optString("nachname")).isNotEmpty()
            if (!some(profiles.optJSONObject("name")) && some(name)) {
                profiles.put("name", name)
                (profiles.optJSONObject("names") ?: JSONObject().also { profiles.put("names", it) }).put(username, JSONObject(name.toString()))
            }
        }
        if ((profiles.opt("me") as? String).isNullOrEmpty()) fits(data.opt("bild"))?.let { profiles.put("me", it) }
        data.optJSONObject("kontaktbilder")?.let { told -> for (n in told.keys()) if (!hasContactPicture(n)) fits(told.opt(n))?.let { contactPictures.put(n, it) } }
        status.heardOwnState(data, arrived)
    }

    private fun JSONArray?.texts(): List<String> = (0 until (this?.length() ?: 0)).mapNotNull { this!!.opt(it) as? String }

    /** What a new device of mine gets, and a backup (Sicherung.kt). Under the lock. */
    /** Planned, on its way or not gone out: only the device it was written on sends it. Taken along, each device would send it, also what was changed or
     *  deleted there since; once it is out, it comes here like everything I write (f9adb61d). */
    private fun staysThere(message: JSONObject) = message.optString("from") == username &&
        message.optString("status").let { it == "geplant" || it == "wartet" || it == "fehler" && !message.has("kein_platz") }

    /** [unsent]: with what only this device sends – for a backup, never for another device. */
    internal fun history(unsent: Boolean = false): JSONObject {
        val list = JSONObject()
        for (c in visibleChats().filter { it != CALLS && it != NOTES && !isFediId(it) }) {
            val chat = chat(c)
            list.put(c, JSONObject().put("title", chat.optString("title")).put("bild", chat.opt("bild") ?: JSONObject.NULL)
                .put("stumm", chat.optBoolean("stumm")).apply { for (k in listOf("verschwinden", "verschwinden_kann")) if (chat.has(k)) put(k, chat.get(k)) }
                .put("messages", JSONArray(objects(chat.getJSONArray("messages")).filter { !it.optBoolean("morse") && (unsent || !staysThere(it)) })))
        }
        val profile = JSONObject(profiles.toString()).apply { remove(Notes.KEY); remove("sicherung"); remove(MET); remove(LINKING); remove(RETURNING); remove(ASIDE); remove(WORD_OWED); remove(DROPPED); remove("rueckkehr"); remove("rueckkehrer"); remove("wiederhergestellt"); remove("gekoppelt"); remove("geraete_ok"); remove("geraetename"); remove("verlauf_offen"); remove(HISTORY_OWED); remove("ausstehend"); remove("erledigt"); remove("aenderungen"); remove("nachgeholt"); remove("verfrueht"); remove("voraus"); remove("koppler"); remove("koppler_an"); remove("ausstehend_was"); remove("zugestellt_offen"); remove("gelesen_offen"); remove("bild_offen"); remove(Amendments.KEY); remove("kennungen"); remove("geraete_fehlen"); remove("verlauf_fuer"); remove("geraete_erst"); remove("geraete_durch"); remove("eigen_neu"); remove("eigen_wartet"); remove("geraete_unbestaetigt"); remove("geraete_gemeldet"); remove("liste_fremd_gesehen"); remove("geraete_zurueck_gesehen"); remove("verlauf_zu_gross"); remove("beitritte_weg")
            remove("listen"); remove("listen_streit"); remove("liste"); remove("liste_fremd"); remove(LIST_UNSEEN); remove("fraglich"); remove("listen_fragen"); remove("geraete_weg")
            remove(Again.SENT); remove(Again.ASKING); remove(Again.OWED)
            remove("anhang_grenze"); remove("lesemarken"); remove("adressen"); remove("adresse_vorrat"); remove("adresse_fremd"); remove("vorrat_ganz"); remove("vorrat_kann"); remove("ganz_kann"); remove("zustellung_neu"); remove("zustellung_warten"); remove("anfrage_neu"); remove("anfrage_warten"); remove("ohne_schluessel"); remove("nicht_gepasst"); remove("fern_personen"); remove("stand_gefragt"); remove("stand_schuldig"); (STATUS_HERE + FEDI_HERE).forEach { remove(it) } }
        return JSONObject().put("chats", list).put("notizen", notes.all()).put("fediverse", fedi.history()).put("profile", profile)
    }

    /** Everything I have, once to my new device: sealed with a fresh key, put on the server as an attachment, the key only
     *  inside my devices' own group. */
    fun sendHistory(newDevice: String, key: ByteArray): Boolean {
        val cid = synchronized(lock) { ownGroups().lastOrNull { cid -> device.deviceKeys(cid.unhex(), username).any { it.contentEquals(key) } } } ?: return false
        val told = sealArchive(synchronized(lock) { history().toString().toByteArray() })
        groupMessage(cid, told.put("t", "verlauf").put("fuer", newDevice), null)
        return true
    }

    /** The device is in, whatever becomes of the history: that stays owed until it went out (a7b6ed98). */
    internal fun giveHistory(newDevice: String) {
        synchronized(lock) { (profiles.optJSONObject(HISTORY_OWED) ?: JSONObject().also { profiles.put(HISTORY_OWED, it) }).put(newDevice, 0L); save() }
        owedHistory()
    }

    fun owesHistory(id: String): Boolean = synchronized(lock) { profiles.optJSONObject(HISTORY_OWED)?.has(id) == true }

    private fun historySettled(id: String, said: String? = null) = synchronized(lock) {
        profiles.optJSONObject(HISTORY_OWED)?.let { it.remove(id); if (it.length() == 0) profiles.remove(HISTORY_OWED) }
        said?.let { profiles.put("verlauf_zu_gross", true); aside.add(News(null, News.Kind.Problem, text = it)) }          // shown until it is closed (Eigene.kt: notices)
        save()
    }

    /** Which one is being sent just now – sending fetches first, and that leads back here. */
    private val historyGoing = java.util.Collections.synchronizedSet(mutableSetOf<String>())
    /** Seconds until the next try, twice as long after each that failed. */
    @Volatile internal var historyPause = 60L

    private fun owedHistory() {
        val now = System.currentTimeMillis() / 1000
        // further away than an hour: the clock was set back
        val due = synchronized(lock) { profiles.optJSONObject(HISTORY_OWED)?.let { all -> all.keys().asSequence().filter { all.optLong(it) <= now || all.optLong(it) > now + 3600 }.toList() } } ?: return
        for (id in due) {
            if (!historyGoing.add(id)) continue
            try {
                val key = directory(username)[id]
                if (key == null) { historySettled(id); continue }          // signed out meanwhile
                if (synchronized(lock) { b64(key) !in own.trusted() }) throw LiChatException("Das Gerät ist noch nicht bestätigt")
                val cid = ownGroup()
                if (cid == null || id !in targets(cid)) throw LiChatException("Das Gerät ist noch nicht in der Gruppe")
                if (!sendHistory(id, key)) throw LiChatException("Es gibt noch keine Gruppe")
                historySettled(id); historyPause = 60L
            } catch (e: OutOfMemoryError) {
                historySettled(id, TOO_MUCH)
            } catch (e: Exception) {
                if (e is HistoryTooBig || e is LiChatException && e.status == 413) historySettled(id, TOO_MUCH)
                else synchronized(lock) {
                    profiles.optJSONObject(HISTORY_OWED)?.takeIf { it.has(id) }?.put(id, System.currentTimeMillis() / 1000 + historyPause)
                    historyPause = (historyPause * 2).coerceAtMost(3600L); save()
                }
            } finally { historyGoing.remove(id) }
        }
    }

    internal var archiveMax = ATTACHMENT_MAX          // smaller in tests

    /** Sealed with a fresh key and laid on my server → {id, schluessel, sha256}, for my other devices only. */
    internal fun sealArchive(archive: ByteArray): JSONObject {
        val deflater = java.util.zip.Deflater(9)
        deflater.setInput(archive); deflater.finish()
        val packed = java.io.ByteArrayOutputStream().also { out -> val buf = ByteArray(65536); while (!deflater.finished()) out.write(buf, 0, deflater.deflate(buf)) }.toByteArray()
        deflater.end()
        val key = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val nonce = ByteArray(12).also { SecureRandom().nextBytes(it) }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
        cipher.updateAAD(HISTORY_MAGIC)
        val sealed = nonce + cipher.doFinal(packed)
        if (sealed.size > archiveMax) throw HistoryTooBig()
        val id = JSONObject(String(server.raw("PUT", "/v1/anhaenge", sealed))).getString("id")
        return JSONObject().put("id", id).put("schluessel", b64(key)).put("sha256", sha256(sealed))
    }

    /** The history a new device still has to fetch. Its key came in a packet that can be read only once, so it is kept
     *  (sealed, „verlauf_offen“) until the download worked – a server error only means: again with the next fetch. */
    private fun historyDue(): List<News> {
        val data = synchronized(lock) { profiles.optJSONObject("verlauf_offen") } ?: return emptyList()
        return try {
            val sealed = server.raw("GET", "/v1/anhaenge/${data.getString("id")}")
            synchronized(lock) {
                if (profiles.optJSONObject("verlauf_offen") !== data) return emptyList()
                takeHistory(data, sealed).also { profiles.remove("verlauf_offen"); save() }
            }
        } catch (e: OutOfMemoryError) {          // it would end LiChat again at every start
            synchronized(lock) { profiles.remove("verlauf_offen"); save() }
            listOf(News(null, News.Kind.Problem, text = "Der Verlauf vom anderen Gerät ist zu groß für dieses Handy"))
        } catch (e: Exception) {
            val gone = e is LiChatException && e.status in setOf(404, 410)
            if (e is LiChatException && e !is HistoryBroken && !gone) return emptyList()    // no connection, server trouble: later
            synchronized(lock) { profiles.remove("verlauf_offen"); save() }
            listOf(News(null, News.Kind.Problem, text = "Der Verlauf vom anderen Gerät ließ sich nicht übernehmen"))
        }
    }

    internal fun openArchive(data: JSONObject, sealed: ByteArray): ByteArray {
        if (java.security.MessageDigest.getInstance("SHA-256").digest(sealed).hex() != data.optString("sha256"))
            throw HistoryBroken("Verlauf verändert – nicht übernommen")
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(unb64(data.getString("schluessel")), "AES"), GCMParameterSpec(128, sealed, 0, 12))
        cipher.updateAAD(HISTORY_MAGIC)
        val packed = cipher.doFinal(sealed, 12, sealed.size - 12)
        val inflater = java.util.zip.Inflater()
        inflater.setInput(packed)
        val plain = java.io.ByteArrayOutputStream().also { out -> val buf = ByteArray(65536); while (!inflater.finished()) { val n = inflater.inflate(buf); if (n == 0 && inflater.needsInput()) break; out.write(buf, 0, n) } }.toByteArray()
        inflater.end()
        return plain
    }

    private fun takeHistory(data: JSONObject, sealed: ByteArray): List<News> {
        val plain = openArchive(data, sealed)
        val archive = cleaned(JSONObject(String(plain))) as JSONObject
        val old = archive.optJSONObject("chats") ?: JSONObject()
        for (c in old.keys()) {
            val from = old.getJSONObject(c)
            if (!chats.has(c)) chats.put(c, newChat())
            val chat = chat(c)
            val before = JSONArray(objects(from.optJSONArray("messages") ?: JSONArray()).filter { !staysThere(it) })          // an older LiChat sends them too
            val known = (0 until before.length()).mapNotNull { before.getJSONObject(it).optString("mid").takeIf { m -> m.isNotEmpty() } }.toSet()
            val merged = JSONArray()
            for (i in 0 until before.length()) merged.put(before.getJSONObject(i))
            readSoFar(chat, before)          // until my other device says how far I read
            for (k in listOf("verschwinden", "verschwinden_kann")) if (!chat.has(k) && from.has(k) && !from.isNull(k)) chat.put(k, from.get(k))
            val now = chat.getJSONArray("messages")
            for (i in 0 until now.length()) {
                val m = now.getJSONObject(i)
                if (m.optString("text") == "Ältere Nachrichten gibt es nur auf deinen anderen Geräten.") continue
                if (m.optString("mid").isNotEmpty() && m.optString("mid") in known) continue
                merged.put(m)
            }
            // out of a backup there may be older ones here than the other device has
            chat.put("messages", if (profiles.has("rueckkehr")) merged(objects(now).filter { it.optString("text") != "Ältere Nachrichten gibt es nur auf deinen anderen Geräten." }, objects(before)) else merged)
            onceEach(chat)
            if (chat.optString("title").isEmpty() && from.optString("title").isNotEmpty()) chat.put("title", from.optString("title"))
            if (chat.opt("bild") !is String && from.opt("bild") is String) chat.put("bild", from.getString("bild"))
            if (from.optBoolean("stumm")) chat.put("stumm", true)
        }
        fedi.takeHistory(archive.optJSONArray("fediverse"))
        notes.take(archive.optJSONObject("notizen"))
        val profile = archive.optJSONObject("profile") ?: JSONObject()
        for (k in profile.keys()) {
            val value = profile.get(k)
            if (k in setOf("people", "names", "kontakte") && value is JSONObject) {
                val mine = profiles.optJSONObject(k) ?: JSONObject().also { profiles.put(k, it) }
                for (n in value.keys()) mine.put(n, value.get(n))
            } else if (!profiles.has(k) || profiles.isNull(k) || profiles.optString(k).isEmpty() || (profiles.opt(k) as? JSONObject)?.length() == 0) {
                profiles.put(k, value)
            }
        }
        return listOf(News(null, News.Kind.Synced))
    }

    /** My devices with the time each signed in; a name only for this one (it stays here). */
    fun myDevices(): List<OwnDevice> = server.call("GET", "/v1/devices").getJSONArray("devices").let { a ->
        val strange = own.unconfirmed(directory(username))
        (0 until a.length()).map { a.getJSONObject(it) }.map {
            val mine = it.getString("device") == deviceId
            OwnDevice(it.getString("device"), it.optLong("created"), mine, if (mine) profiles.optString("geraetename") else "", it.getString("device") in strange)
        }
    }

    /** Signs out another of my devices and takes it out of every conversation – it reads nothing that follows. */
    fun removeMyDevice(id: String) {
        if (id == deviceId) throw LiChatException("Dieses Gerät meldest du in seinen eigenen Einstellungen ab")
        lists.ownList(without = id)
        server.call("DELETE", "/v1/devices/$id")
        if (owesHistory(id)) historySettled(id)
        syncOwnDevices()
    }

    /** Every conversation holds exactly my devices from the directory: new ones added (MLS), signed-out ones taken out. One that fails keeps
     *  none of the others waiting; it is told at the end. */
    fun syncOwnDevices(): Int {
        if (synchronized(lock) { own.held() }) { lists.ownList(); if (synchronized(lock) { own.held() }) return 0 }          // which are mine is not clear: nobody in, nobody out
        lists.ownList()              // first the list others check, then the invitations
        val listed = directory(username)
        val mine = myKeys()
        var changed = 0; var failed: LiChatException? = null
        for (cid in chats.keys().asSequence().toList()) try { changed += syncOne(cid, listed, mine) } catch (e: LiChatException) {
            if (refused(e) || !fern.isFar(cid)) { failed = failed ?: e; continue }
            ownTried = System.currentTimeMillis() - 3300_000L        // another server is out of reach: once more in five minutes, the rest goes on
            offTried = offTried.first to System.currentTimeMillis() - 3300_000L
        }
        failed?.let { throw it }
        return changed
    }

    internal fun syncOne(cid: String) { syncOne(cid, directory(username), emptySet()) }

    private fun syncOne(cid: String, listed: Map<String, ByteArray>, mine: Set<String>): Int {
        val listedKeys = listed.values
        val chat = chat(cid)
        if (chat.optString("removed").isNotEmpty()) return 0
        val keys = try { device.deviceKeys(cid.unhex(), username) } catch (e: CoreException) { return 0 }
        val roster = chat.getJSONObject("roster")
        val have = roster.optJSONArray(username)?.let { a -> (0 until a.length()).map { a.getString(it) } }.orEmpty().toSet()
        // On my list: not the server's to take out (715c1e55).
        val stay = listedKeys.map { b64(it) }.toSet() + lists.known(username)?.devices.orEmpty().map { b64(it) } - synchronized(lock) { own.takenOff().keys + own.dropped() }
        val numbers = listed.keys + lists.myNumbers(stay)
        val goneKeys = keys.filter { b64(it) !in stay }
        for (n in goneKeys.indices) change(cid) {
            device.deviceKeys(cid.unhex(), username).firstOrNull { b64(it) !in stay }?.let { key ->
                val rest = targets(cid)
                val roster = rosterCopy(cid)
                roster.put(username, JSONArray(strings(roster.optJSONArray(username)).filter { it in numbers }))
                Plan(device.removeDevice(cid.unhex(), key), rest, roster)
            }
        }
        val packages = sortedMapOf<String, ByteArray>()
        val whole = fern.isFar(cid)
        for (id in listed.filter { (id, key) -> id !in have && b64(key) in mine }.keys.sorted()) {
            if (addresses.tooOld(cid, id) && !addresses.ownKnows(listed.getValue(id))) continue
            for ((number, bytes) in fern.packagesOf(username, id, whole)) {
                val owner = try { keyPackageOwner(bytes) } catch (e: CoreException) { continue }
                if (number == id && owner.identity == (if (whole) fern.wholeName(username) else username) && listed[id]?.contentEquals(owner.signatureKey) == true)
                    packages[id] = bytes
            }
        }
        if (packages.isNotEmpty()) try { change(cid) {
            val here = device.deviceKeys(cid.unhex(), username)
            val adding = packages.keys.filter { id -> here.none { it.contentEquals(listed.getValue(id)) } }   // another of my devices may have been quicker
            if (adding.isEmpty()) null else {
                addresses.fits(cid, adding.map { username to packages.getValue(it) })
                val rest = targets(cid)
                val roster = rosterCopy(cid)
                roster.put(username, JSONArray((strings(roster.optJSONArray(username)) + adding).toSortedSet().toList()))
                val started = fern.invite(cid, adding.map { username to packages.getValue(it) })
                Plan(started.conversation, rest, roster, started.welcome, adding, greet = "liste")
            }
        } } catch (e: OlderLiChat) {           // it comes in once it is up to date; the other conversations do not wait for it
            addresses.wasTooOld(cid, packages.keys)
            packages.clear()
        }
        return if (packages.isNotEmpty() || goneKeys.isNotEmpty()) 1 else 0
    }

    /** When a device of mine was last taken into the conversations it is missing in. */
    @Volatile internal var ownTried = 0L
    /** Which were off my list when one of them was last taken out of my conversations, and when. */
    @Volatile internal var offTried: Pair<Set<String>, Long> = emptySet<String>() to 0L

    /** After each fetch: a device of mine that is missing somewhere comes in by itself – its LiChat was too old for a conversation when it
     *  was linked, or there was no connection. And one that is off my list goes out of every conversation it is still in. Looked for without
     *  the server; tried once an hour, at once when that device says that it is up to date (Addresses.heard) or another one came off my list. */
    private fun keepOwnDevices() {
        if (synchronized(lock) { own.held() }) return
        var missing = false; var tooMany = false
        synchronized(lock) {
            val off = own.takenOff().keys.toSet(); val now = System.currentTimeMillis()
            val lookMissing = now - ownTried >= 3600_000L
            val lookOff = off.isNotEmpty() && (off != offTried.first || now - offTried.second >= 3600_000L)
            if (!lookMissing && !lookOff) return
            val mine = own.trusted()          // also one that is not on my list yet: writing it down failed while it was linked
            for (cid in chats.keys().asSequence().toList()) {
                val chat = chat(cid)
                if (chat.optString("removed").isNotEmpty() || chat.getJSONObject("roster").length() == 0 || turnOf(cid) == null) continue
                val here = device.deviceKeys(cid.unhex(), username).map { b64(it) }.toSet()
                if (lookMissing && (mine - here).isNotEmpty()) missing = true
                if (lookOff && here.any { it in off }) tooMany = true
            }
            if (tooMany) offTried = off to now
            if (missing) ownTried = now
        }
        if (missing || tooMany) try { syncOwnDevices() } catch (e: Exception) {
            if (tooMany) offTried = offTried.first to System.currentTimeMillis() - 3300_000L          // broken off: once more in five minutes
            throw e
        }
    }

    /** All three or none: a state ahead of its chats would lose the messages in between. The core's state is always written; a history or a profile
     *  that is the same as last time stays as it lies – with a long history that is most of the work (d4840b5a). */
    /** What is read together is kept together: nothing of it lies on the disk before all of it does. A write that fails in between would pass for a
     *  packet nobody can read, and be acknowledged. Under [lock]. */
    private inline fun <T> asOne(read: () -> T): T {
        if (reading) return read()
        reading = true; owesSave = false
        try { return read() } finally { reading = false; if (owesSave) save() }
    }
    private var reading = false; private var owesSave = false

    fun save(): Unit = synchronized(lock) {
        if (reading) { owesSave = true; return }
        finishTogether(folder, TOGETHER)          // before looking: it may still put one of them in its place
        val last = written; written = emptyMap()          // whatever happens on the way: next time all of it
        val files = mutableListOf("state.bin" to device.save(key)); val lying = mutableMapOf<String, String>(); val content = mutableMapOf<String, String>()
        for ((name, magic, data) in listOf(Triple("chats.bin", CHATS_MAGIC, chats), Triple("profile.bin", PROFILE_MAGIC, profiles))) {
            val plain = data.toString().toByteArray(); val now = sumOf(key + plain); content[name] = now
            val was = last[name]
            if (was != null && was.content == now && was.look != null && was.look == lookOf(File(folder, name))) lying[name] = was.sum else files += name to seal(key, magic, plain)
        }
        val sums = writeTogether(folder, files, lying)
        written = content.mapValues { (name, now) -> Written(now, sums.getValue(name), lookOf(File(folder, name))) }
        wrote = files.map { it.first }
    }

    // ------------------------------------------------------------------------------------------ conversations

    fun chat(cid: String): JSONObject = chats.optJSONObject(cid) ?: chats.getJSONObject(backups.nowIn(cid))

    private fun newChat(title: String = "") = JSONObject().put("title", title).put("roster", JSONObject()).put("messages", JSONArray())

    private fun payload(data: JSONObject) = data.toString().toByteArray()
    private fun payload(cid: String, data: JSONObject): ByteArray {
        val chat = chats.optJSONObject(cid)
        if (chat?.optBoolean("intern") != true) return payload(fern.outward(cid, data))
        // Every packet says what this group is: the one that said so first may have been lost, and it would stand in the list, empty.
        val told = JSONObject(); for (k in data.keys()) told.put(k, data.get(k))
        told.put("intern", true); if (data.optString("t") == "stand") told.put("devices", chat.getJSONObject("roster"))
        return payload(fern.outward(cid, told))
    }

    /** A packet for everybody in this conversation; what is in it is remembered until it is on its way. Under the lock. */
    internal fun encrypted(cid: String, content: JSONObject): ByteArray {
        // The one way out. Who is in a group of my devices is said while it is put in order, everything else only once it is (Eigene.kt).
        if (chats.optJSONObject(cid)?.optBoolean("intern") == true && content.optString("t") != "roster" && !own.good(cid))
            throw LiChatException("Deine Geräte werden gerade geprüft. Versuch es gleich noch einmal.")
        if (own.returning) throw DevicesOpen()
        return device.encrypt(cid.unhex(), payload(cid, content)).also { renewal.keep(cid, content, b64(byteArrayOf(MLS) + it)) }
    }

    /** A change of mine is under way, or what belongs to one has not gone out yet: nothing is written before it. Under the lock. */
    internal fun changing(cid: String) = underway(cid) != null || (profiles.optJSONArray("ausstehend")?.length() ?: 0) > 0

    fun targets(cid: String): List<String> {
        val roster = chat(cid).getJSONObject("roster")
        return roster.keys().asSequence().flatMap { user -> roster.getJSONArray(user).let { a -> (0 until a.length()).map { a.getString(it) } } }
            .filter { it != deviceId }.toSortedSet().toList()
    }

    private fun post(targets: List<String>, blob: ByteArray, status: String? = null, kind: Kind = Kind.Other): JSONObject = fern.post(targets, b64(blob), status, kind)

    /** A conversation with these people (all their devices). Every claimed key package must belong to the user and the
     *  device the directory names – the server cannot slip in a device of its own. */
    fun start(usernames: List<String>, title: String = ""): String {
        val others = usernames.map { addresses.nameHere(it) }.filter { it.isNotEmpty() && it != username }.toSortedSet()
        if (others.isEmpty()) throw LiChatException("Mit wem? Mindestens eine andere Person")
        checkNames(others)
        val (roster, packages, left) = claim(others.toList(), others.any { far(it) })
        roster.put(username, JSONArray().put(deviceId))
        val notes = mutableListOf<JSONObject>()
        val welcome: String
        val cid: String
        synchronized(lock) {
            val started = fern.invite(null, packages)
            welcome = b64(byteArrayOf(WELCOME) + started.welcome)
            cid = started.conversation.hex()
            val outside = others.any { far(it) }
            chats.put(cid, newChat(title).put("roster", roster).apply { if (outside) put("ordnung", addresses.home) })
            left.forEach { lists.say(cid, leftOut(display(it))) }
            notes.add(JSONObject().put("t", "roster").put("devices", roster).put("title", title))
            if (outside) fern.firstWord()?.let { notes.add(it) }
            profiles.optString("me").takeIf { profiles.get("me") != JSONObject.NULL && it.isNotEmpty() }?.let { notes.add(JSONObject().put("t", "profile").put("bild", it)) }
            profiles.optJSONObject("name")?.let { notes.add(JSONObject(it.toString()).put("t", "name")) }
            // On the disk with the conversation: broken off right here, they would stand in it, never hear of it, and could read nothing I write there.
            owe(targets(cid), listOf(welcome))
            for (note in notes) {
                val blob = b64(byteArrayOf(MLS) + encrypted(cid, note)); owe(targets(cid), listOf(blob))
                (profiles.optJSONObject("ausstehend_was") ?: JSONObject().also { profiles.put("ausstehend_was", it) }).put(digestOf(blob), renewal.howNoted(cid, note))
            }
            save()
        }
        behind.begun(cid)
        // No connection: the conversation is there, and everything for it goes out with the next one, before the first message.
        try { sendOut(welcome) } catch (e: LiChatException) { if (refused(e)) throw e; return cid }
        try { syncOwnDevices() } catch (e: LiChatException) { if (refused(e)) throw e; ownTried = System.currentTimeMillis() - 3300_000L }      // my other devices belong in it too (card da5cbfcb); without a connection soon
        return cid
    }

    /** One key package per device of each user – each checked against the directory (name and identity key) and against the
     *  person's own list of devices → (roster, (person, package), whose devices were left out). [whole]: with the whole address, for a
     *  conversation across servers. */
    private fun claim(users: List<String>, whole: Boolean): Triple<JSONObject, List<Pair<String, ByteArray>>, List<String>> {
        val left = mutableListOf<String>()
        val roster = JSONObject()
        val packages = mutableListOf<Pair<String, ByteArray>>()
        fun named(user: String) = if (user == username) null else display(user)
        for (user in users) {
            val listed = directory(user)
            val claimed = fern.packagesOf(user, whole = whole)
            if (claimed.isEmpty() && whole && !far(user)) throw LiChatException(notReady(display(user)))
            if (claimed.isEmpty()) throw LiChatException(noKeyLeft(named(user)))
            val allowed = lists.allowedNow(user)
            val devices = JSONArray()
            for ((number, packageBytes) in claimed) {
                val owner = try { keyPackageOwner(packageBytes) } catch (e: CoreException) { throw LiChatException(wrongKey(named(user))) }
                if (owner.identity != (if (whole) fern.wholeName(user) else user) || !(listed[number]?.contentEquals(owner.signatureKey) ?: false))
                    throw LiChatException(wrongKey(named(user)))
                if (allowed != null && b64(owner.signatureKey) !in allowed) { if (user !in left) left.add(user); continue }
                devices.put(number)
                packages.add(user to packageBytes)
            }
            if (devices.length() == 0) throw LiChatException("Von ${display(user)} ist gerade kein bestätigtes Gerät erreichbar")
            roster.put(user, devices)
        }
        return Triple(roster, packages, left)
    }

    internal fun directory(user: String): Map<String, ByteArray> = try {
        if (far(user)) fern.directory(user) else server.call("GET", "/v1/users/${URLEncoder.encode(user, "UTF-8")}").getJSONArray("devices").let { a ->
            (0 until a.length()).associate { a.getJSONObject(it).getString("device") to unb64(a.getJSONObject(it).getString("identity")) }
        }
    } catch (e: LiChatException) {
        if (e.status == 404) emptyMap() else throw e
    }

    // ------------------------------------------------------------------------------------------ groups (card d45b319a)

    /** Adds people: the commit to everyone so far, the welcome to the new devices, then roster, name, picture to all. */
    fun add(cid: String, usernames: List<String>) {
        lichatOnly(cid)
        val chat = chat(cid)
        if (chat.optString("removed").isNotEmpty()) throw LiChatException("Du bist nicht mehr in diesem Gespräch")
        val roster = chat.getJSONObject("roster")
        val new = usernames.map { addresses.nameHere(it) }.filter { it.isNotEmpty() && it != username && !roster.has(it) }.toSortedSet().toList()
        if (new.isEmpty()) throw LiChatException("Wen hinzufügen? Die Person ist schon dabei")
        roles.must(cid, Wish.Add)
        checkNames(new)          // before anything changes – an unknown name leaves the group as it was (Michelle 4da136eb)
        val across = fern.isFar(cid)
        if (!across && new.any { far(it) }) fern.allReady(cid)
        val claimed = new.associateWith { claim(listOf(it), across || new.any(::far)) }
        change(cid) {
            val names = new.filter { it !in members(cid) }      // someone else may have been quicker
            if (names.isEmpty()) null else {
                addresses.fits(cid, names.flatMap { claimed.getValue(it).second })
                val rest = targets(cid)
                val now = rosterCopy(cid)
                names.forEach { now.put(it, claimed.getValue(it).first.getJSONArray(it)) }
                val started = fern.invite(cid, names.flatMap { claimed.getValue(it).second })
                Plan(started.conversation, rest, now, started.welcome, names.flatMap { strings(now.getJSONArray(it)) }.sorted(),
                    names.map { "Du hast ${display(it)} hinzugefügt." } + names.filter { claimed.getValue(it).third.isNotEmpty() }.map { leftOut(display(it)) }, "alles")
            }
        }
    }

    // Changing a group in order (5f2fec5e). Two devices that changed it at the same moment each went on with their own
    // change, and the group had split for good. Now a change is only prepared (core: pending), then the server's list says
    // whether it is the first of this epoch. If not, the first one is taken over and mine made anew on top of it.
    // A change under way is kept in profiles["aenderungen"] (also over a restart: the server may have said yes already).
    // The same as in linux/lichat/account.py – only that here nobody waits for the server under [lock] (the screens).

    /** What follows from a prepared change: who gets it, the new list of devices, for newcomers the welcome; grey lines, and
     *  what everyone is told then: "liste" (roster, group picture) or "alles" (my picture and name too). */
    internal class Plan(val commit: ByteArray, val rest: List<String>, val roster: JSONObject, val welcome: ByteArray? = null,
                       val newcomers: List<String> = emptyList(), val lines: List<String> = emptyList(), val greet: String = "")

    internal fun jsons(a: JSONArray?): List<JSONObject> = (0 until (a?.length() ?: 0)).mapNotNull { a!!.optJSONObject(it) }
    /** Seconds since this device was linked; the clock may have been set back. */
    internal fun linkedSince(): Long = kotlin.math.abs(System.currentTimeMillis() / 1000 - profiles.optLong("gekoppelt"))
    internal fun strings(a: JSONArray?) = a?.let { (0 until it.length()).map { i -> it.optString(i) } }.orEmpty()
    internal fun rosterCopy(cid: String) = JSONObject(chat(cid).getJSONObject("roster").toString())
    private fun underway(cid: String): JSONObject? = profiles.optJSONObject("aenderungen")?.optJSONObject(cid)
    internal fun turnOf(cid: String): Turn? = try { device.turn(cid.unhex()) } catch (e: CoreException) { null }
    private fun mls(bytes: ByteArray) = byteArrayOf(MLS) + bytes

    /** [plan] (under the lock, called again when someone else was quicker) prepares the change in the core – null: nothing
     *  left to do. */
    internal fun change(cid: String, leaving: Boolean = false, plan: () -> Plan?): Boolean {
        catchUpFirst()          // what is in my mailbox was written before the changes I may have missed
        return changed(cid, leaving, plan)
    }

    private fun changed(cid: String, leaving: Boolean, plan: () -> Plan?): Boolean = synchronized(changing) {
        lichatOnly(cid)
        settle(cid)
        if (fern.isFar(cid)) catchUp(cid, strict = true)      // out of reach: said now, before a change is under way and nothing can be written
        for (attempt in 0 until 10) {
            completeRoster(cid)
            synchronized(lock) {
                if (chat(cid).optString("removed").isNotEmpty() && !leaving) throw LiChatException("Du bist nicht mehr in diesem Gespräch")
                val made = try { plan() } catch (e: CoreException.NotAllowed) { throw LiChatException(ONLY_ADMINS) }        // or not any more (Rollen.kt)
                    catch (e: CoreException) { throw LiChatException("Die Gruppe ließ sich nicht ändern", detail = e.toString()) }
                    ?: return false
                val record = JSONObject().put("epoche", device.turn(cid.unhex()).epoch.toLong()).put("commit", b64(mls(made.commit)))
                    .put("rest", JSONArray(made.rest)).put("roster", made.roster).put("neu", JSONArray(made.newcomers))
                    .put("zeilen", JSONArray(made.lines)).put("gruss", made.greet)
                made.welcome?.let { record.put("welcome", b64(byteArrayOf(WELCOME) + it)) }
                (profiles.optJSONObject("aenderungen") ?: JSONObject().also { profiles.put("aenderungen", it) }).put(cid, record)
                save()
            }
            if (settle(cid)) {
                try { sendOut() } catch (_: LiChatException) { }      // the change holds; it goes out with the next connection
                return true
            }
        }
        throw LiChatException("Die Gruppe wird gerade von anderen geändert. Versuch es gleich noch einmal.")
    }

    /** Asks the server about the change under way, if there is one (only under [changing]). False: someone else was first,
     *  theirs is taken over and mine dropped. Throws when the server cannot be asked – then it stays under way. */
    private fun settle(cid: String): Boolean {
        val record: JSONObject
        val turn: Turn
        synchronized(lock) {
            record = underway(cid) ?: return true
            val now = turnOf(cid)
            if (now?.next == null || now.epoch.toLong() != record.getLong("epoche")) {      // a change from the mailbox came in between
                dropChange(cid); save()
                return false
            }
            turn = now
        }
        beforeOrder?.let { beforeOrder = null; it() }
        val first = if (cid in unordered) null else try {
            val answer = fern.order(cid, turn.list, JSONObject().put("epoche", turn.epoch.toLong())
                .put("zugang", turn.access.hex()).put("naechster", turn.next!!.hex()).put("aenderung", record.getString("commit")))
            if (answer.optBoolean("dran")) null else unb64(answer.getString("aenderung"))
        } catch (e: LiChatException) {
            // A server without the list (404), or one whose list does not fit this device (403): as it was before it.
            if (!refused(e)) throw e
            null
        }
        unordered.remove(cid)
        val by = synchronized(lock) {
            val now = turnOf(cid)
            if (underway(cid) !== record || now?.next == null || now.epoch != turn.epoch) {
                dropChange(cid); save()
                return false
            }
            if (first == null) { finish(cid, record); return true }
            dropChange(cid)
            takeChange(cid, first).also { if (it == null) unordered.add(cid); save() }
        }
        if (by != null) { lists.settleDoubts(); completeRoster(cid, by); catchUp(cid) }
        return false
    }

    private fun dropChange(cid: String) {
        profiles.optJSONObject("aenderungen")?.remove(cid)
        try { device.withdraw(cid.unhex()) } catch (_: CoreException) { }       // no longer in it
    }

    /** My change holds: this device goes over to it, and everything the others need is kept until it is out. */
    private fun finish(cid: String, record: JSONObject) {
        val chat = chat(cid)
        device.accept(cid.unhex())
        profiles.optJSONObject("aenderungen")?.remove(cid)
        fern.rememberAll(chat)
        whoIsIn(chat, record.getJSONObject("roster").keys().asSequence().toSet())
        chat.put("roster", record.getJSONObject("roster"))
        chat.remove("luecken")
        stillLeaving(cid)
        if (chat.optString("ordnung").isEmpty() && chat.getJSONObject("roster").keys().asSequence().any(::far))
            chat.put("ordnung", addresses.home)                 // the first ones from elsewhere: the list stays where it is
        strings(record.optJSONArray("zeilen")).forEach { system(chat, it) }
        val out = profiles.optJSONArray("ausstehend") ?: JSONArray().also { profiles.put("ausstehend", it) }
        fun owe(to: JSONArray, blob: String) { if (to.length() > 0) out.put(JSONObject().put("to", to).put("blob", blob)) }
        owe(record.getJSONArray("rest"), record.getString("commit"))
        if (record.has("welcome")) owe(record.getJSONArray("neu"), record.getString("welcome"))
        val notes = mutableListOf<JSONObject>()
        if (record.optString("gruss").isNotEmpty()) {
            notes.add(JSONObject().put("t", "roster").put("devices", chat.getJSONObject("roster")).put("title", chat.optString("title")))
            if (chat.optBoolean("intern")) notes[0].put("intern", true)      // a third device knows it as my devices' group, never shown
            (chat.opt("bild") as? String)?.takeIf { it.isNotEmpty() }?.let { notes.add(JSONObject().put("t", "gruppenbild").put("bild", it).put("bisher", true)) }      // as it was: nobody changed it
            vanishing.note(chat)?.let { notes.add(it) }
        }
        if (record.optString("gruss") == "alles") {
            chat.put("gebracht", System.currentTimeMillis() / 1000)
            (profiles.opt("me") as? String)?.takeIf { it.isNotEmpty() }?.let { notes.add(JSONObject().put("t", "profile").put("bild", it)) }
            profiles.optJSONObject("name")?.let { notes.add(JSONObject(it.toString()).put("t", "name")) }
        }
        val everyone = JSONArray(targets(cid))
        if (everyone.length() > 0) for (note in notes) {
            val blob = b64(mls(device.encrypt(cid.unhex(), payload(cid, note))))
            owe(everyone, blob)          // what is in it stands beside: an older LiChat could not send an entry with more in it
            (profiles.optJSONObject("ausstehend_was") ?: JSONObject().also { profiles.put("ausstehend_was", it) }).put(digestOf(blob), renewal.howNoted(cid, note))
        }
        save()
    }

    /** A change from the server's list (under the lock) → who made it. Null: this device cannot use it. */
    private fun takeChange(cid: String, blob: ByteArray): String? {
        underway(cid)?.let { if (unb64(it.getString("commit")).contentEquals(blob)) { finish(cid, it); return username } }   // only the answer had got lost
        val before = lists.inside(cid)
        val rolesBefore = roles.of(cid)
        val received = try {
            val body = blob.copyOfRange(1, blob.size)
            val what = about(body)
            if (blob[0] != MLS || !what.change || what.conversation.hex() != cid) return null
            device.receive(body)
        } catch (e: CoreException.Rejected) { aside.add(notTaken(cid, e.by, blob, 0.0)); return null }
        catch (e: CoreException.NotAllowed) { aside.add(notTaken(cid, e.by, blob, 0.0, roles = true)); return null }
        catch (e: Exception) { return null }
        profiles.optJSONObject("aenderungen")?.remove(cid)
        know(blob)                // it still comes by mail, too
        aside.addAll(take(received, System.currentTimeMillis() / 1000.0, before = before, rolesBefore = rolesBefore))
        return when (received) { is Incoming.Changed -> received.by; is Incoming.Removed -> received.by; is Incoming.Message -> received.sender }
    }

    /** Takes over the changes this device has missed → how many. Never under [lock]. [strict]: throws when another server is out of reach.
     *  [to]: only up to this epoch – the packet to be read was written in it, and the core keeps the keys of three rounds. */
    internal fun takeMissing(cid: String, unsure: () -> Unit) { catchUp(cid, unsure = unsure) }

    private fun catchUp(cid: String, strict: Boolean = false, to: ULong? = null, unsure: () -> Unit = { }): Int {
        var count = 0
        while (count < 1000) {
            readReached(cid, to ?: ULong.MAX_VALUE)
            val turn = synchronized(lock) { turnOf(cid) } ?: break
            if (to != null && turn.epoch >= to) break
            val change = try {
                fern.order(cid, turn.list, JSONObject().put("epoche", turn.epoch.toLong()).put("zugang", turn.access.hex()), again = true)
                    .opt("aenderung") as? String
            } catch (e: LiChatException) { if (refused(e) || fern.isFar(cid) && !strict) { unsure(); break } else throw e } ?: break       // another server out of reach holds up nothing here
            val by = synchronized(lock) {
                val now = turnOf(cid) ?: return count
                if (now.epoch != turn.epoch) "" else takeChange(cid, unb64(change)).also { save() }
            }
            if (by == null) { unsure(); break }
            lists.settleDoubts()
            if (by.isNotEmpty()) completeRoster(cid, by)
            count++
        }
        return count
    }

    /** Who is in the group but not (with every device) in my list – after a change whose list has not come yet, or no longer
     *  fits because another change followed. The keys in the group say which devices they are. Never under [lock]. */
    private fun completeRoster(cid: String, by: String? = null, bare: Boolean = false) {
        fun gaps(): Map<String, Set<String>> {
            val chat = chat(cid)
            val roster = chat.getJSONObject("roster")
            if (chat.optString("removed").isNotEmpty() || (roster.length() == 0 && !bare)) return emptyMap()     // just joined: the list is on its way
            return (members(cid) - leaving(cid)).associateWith { name -> device.deviceKeys(cid.unhex(), name).map { b64(it) }.toSet() }
                .filter { (name, keys) -> strings(roster.optJSONArray(name)).toSet().size != keys.size }
        }
        var again = false
        val names = synchronized(lock) { gaps().keys }
        if (names.isEmpty()) return
        val listed = names.associateWith { name ->
            try { directory(name) } catch (e: LiChatException) {
                if (!far(name)) throw e
                if (!refused(e)) again = true          // their server is out of reach: with a later fetch
                emptyMap()
            }
        }
        synchronized(lock) {
            val chat = chat(cid)
            val gaps = gaps()
            whoIsIn(chat, gaps.filter { (name, keys) -> listed[name].orEmpty().values.any { b64(it) in keys } }.keys, more = true)
            for ((name, keys) in gaps) {
                val devices = listed[name].orEmpty().filter { b64(it.value) in keys }.keys.sorted()
                if (devices.isEmpty()) continue
                if (by != null && !chat.getJSONObject("roster").has(name)) {
                    val text = "${display(by)} hat ${display(name)} hinzugefügt."
                    system(chat, text)
                    aside.add(News(cid, News.Kind.System, text = text, received = System.currentTimeMillis() / 1000.0))
                }
                chat.getJSONObject("roster").put(name, JSONArray(devices))
            }
            if (again) oweRoster.add(cid)
            save()
        }
    }

    private fun known(blob: ByteArray) = sha256(blob).take(32) in strings(profiles.optJSONArray("nachgeholt"))

    /** Read already: the same packet once more (sent again because an answer got lost) is no news and no riddle. */
    private fun know(blob: ByteArray) {
        profiles.put("nachgeholt", JSONArray(strings(profiles.optJSONArray("nachgeholt")).takeLast(499) + sha256(blob).take(32)))
    }

    /** Encrypts under the lock, after a change of mine under way: it comes first, and what builds on it behind it. */
    private fun <T> written(cid: String, always: Boolean = false, encrypt: () -> T): T {
        backups.mayWrite(cid)
        if (!always) lists.mayWrite(cid)       // nothing goes to a device nobody confirmed; that I leave does
        for (attempt in 0 until 20) {
            if (synchronized(lock) { underway(cid) != null || (profiles.optJSONArray("ausstehend")?.length() ?: 0) > 0 })
                synchronized(changing) { settle(cid); sendOut() }
            synchronized(lock) {
                if (turnOf(cid) == null) throw LiChatException("Du bist nicht mehr in diesem Gespräch")      // taken out, as it turned out just now
                if (underway(cid) == null) return encrypt()
            }
        }
        throw LiChatException("Die Gruppe wird gerade geändert. Versuch es gleich noch einmal.")
    }

    /** [status]: whose key this is – taken back if it still waits when that status goes. */
    internal fun groupMessage(cid: String, content: JSONObject, line: String?, status: String? = null, leaving: Boolean = false, still: (() -> Boolean)? = null) {          // [still]: asked once more when all I had missed is here
        lichatOnly(cid); if (cid == NOTES) throw LiChatException(NOT_FOR_NOTES)
        catchUpFirst()
        if (!leaving) behind.before(cid, content.optString("t"))
        val chat = chat(cid)
        if (chat.optString("removed").isNotEmpty() && !leaving) throw LiChatException("Du bist nicht mehr in diesem Gespräch")
        val (targets, packet) = written(cid, always = content.optString("t") == "verlassen") {
            if (still?.invoke() == false) throw NoLonger()
            line?.let { system(chat, it) }
            val packet = encrypted(cid, content)
            save()
            targets(cid) to packet
        }
        if (targets.isNotEmpty()) post(targets, byteArrayOf(MLS) + packet, status)          // the last one in a group writes to nobody any more
    }

    /** The group's name – only inside the conversation, never on the server. */
    fun rename(cid: String, title: String) {
        lichatOnly(cid)
        roles.must(cid, Wish.Name)
        val clean = title.trim().take(80)
        shared(cid, "titel", "title", clean, if (clean.isNotEmpty()) "Du hast die Gruppe „$clean“ genannt." else "Du hast den Gruppennamen entfernt.")
    }

    /** 731254d6: here it is done at once, and the others get it as soon as there is a way (Nachtraege.kt). */
    private fun shared(cid: String, kind: String, field: String, value: Any, line: String, mid: String? = null) {
        synchronized(lock) {
            val chat = chat(cid)
            if (chat.optString("removed").isNotEmpty()) throw LiChatException("Du bist nicht mehr in diesem Gespräch")
            amendments.shared(cid, JSONObject().put("t", kind).put("at", status.now().toLong()).put("mid", mid.orEmpty()), chat.opt(field))
            if (kind == "anheften") early.pinOver(chat)
            if (kind == "anheften" && value == "") chat.remove(field) else chat.put(field, value)
            system(chat, line); save()
        }
        amend(cid)
    }

    /** The group's picture (already 512 px without EXIF – Pictures.prepare); null removes it. */
    fun setGroupPicture(cid: String, jpeg: ByteArray?) {
        lichatOnly(cid)
        roles.must(cid, Wish.Name)
        val value = jpeg?.let { b64(it) } ?: ""
        shared(cid, "gruppenbild", "bild", if (value.isEmpty()) JSONObject.NULL else value, if (value.isNotEmpty()) "Du hast das Gruppenbild geändert." else "Du hast das Gruppenbild entfernt.")
    }

    /** Why nothing can be written here any more; [by] is „removed“ of the conversation. */
    fun outOf(by: String): String = if (by == username) "Du hast das Gespräch verlassen." else "${display(by)} hat dich aus dem Gespräch entfernt."

    /** Leaving: the others are told, the first of them takes this device out; here the history stays readable. [next] gets my office if
     *  nobody else has it (Rollen.kt). */
    fun leave(cid: String, next: String? = null) {
        lichatOnly(cid)
        if (username in roles.of(cid)?.admins.orEmpty()) roles.giveUp(cid, next)
        synchronized(lock) { roles.unsay(cid, username) }
        groupMessage(cid, roles.farewell(cid), "Du hast das Gespräch verlassen.")
        synchronized(lock) { chat(cid).put("removed", username); save() }
    }

    /** Stummschalten – on all my devices (their own group). */
    fun mute(cid: String, on: Boolean) = chatSetting(cid, "stumm", on)

    /** Archiv: out of the list and without notifications (a mention still comes through) until I take it out again – new
     *  messages do not bring it back. On all my devices. What is archived is not pinned any more. */
    fun archive(cid: String, on: Boolean) {
        if (on && chat(cid).has("angeheftet")) pin(cid, false)
        chatSetting(cid, "archiviert", if (on) System.currentTimeMillis() / 1000 else null)
    }
    fun archived(cid: String) = chats.optJSONObject(cid)?.has("archiviert") ?: false
    /** No notification for what comes there: muted or archived. */
    fun quiet(cid: String) = muted(cid) || archived(cid)
    /** The tone of this conversation: an id from shared/toene/raw/toene.json, „keiner“, or null – the general one. */
    fun tone(cid: String): String? = (chats.optJSONObject(cid)?.opt("ton") as? String)?.ifEmpty { null }
    fun setTone(cid: String, tone: String?) = chatSetting(cid, "ton", tone?.ifEmpty { null })

    // ------------------------------------------------------------------------------------------ Mac points (Michelle 09.10.)
    // Twin of Python: pinned (206118bf), unread marker (300129f8), receipts per chat (3c0400ad), blocking + filters
    // (1f800b4f), „Zuletzt gelöscht“ (a0ceee6e). Chat settings follow on my devices; deleting stays on this one.

    private val syncedChatKeys = setOf("stumm", "angeheftet", "lesebestaetigungen", "ungelesen", "gelesen_mid", "archiviert", "ton")

    private fun chatSetting(cid: String, key: String, value: Any?, tell: Boolean = true) {
        synchronized(lock) { if (value == null) chat(cid).remove(key) else chat(cid).put(key, value); save() }
        if (tell && key in syncedChatKeys) tellOwnDevices(JSONObject().put("t", "gespraech").put("chat", cid).put("key", key).put("value", value ?: JSONObject.NULL)
            .apply { if (key == "gelesen_mid") put("um", System.currentTimeMillis() / 1000) })
    }

    /** What I had begun to type here (979f9b22, like Messages): kept per conversation, also over a restart – only on this
     *  phone, sealed with the chats, never sent to my other devices; empty once sent. */
    fun draft(cid: String): String = chats.optJSONObject(cid)?.optString("entwurf").orEmpty()

    fun setDraft(cid: String, text: String) {
        if (draft(cid) == text || chats.optJSONObject(cid) == null) return
        chatSetting(cid, "entwurf", text.takeIf { it.isNotBlank() }, tell = false)
    }

    /** 7bfb0191: what goes is no draft any more – dropped in the same save as the message, so an app ended right then never
     *  offers the text a second time. [begun]: the draft as it stood when I tapped send (it may lack the last letters);
     *  something else typed since then stays. */
    internal fun draftSent(cid: String, text: String, begun: String?, replyTo: String?) {
        val kept = draft(cid)
        if (kept.isNotEmpty() && (kept == begun || kept.trim() == text.trim())) chat(cid).remove("entwurf")
        if (replyTo != null && draftReply(cid) == replyTo) chat(cid).remove("entwurf_antwort")
    }

    /** f004: the message I had begun to answer here (its mid) – it waits with the draft, like Messages. */
    fun draftReply(cid: String): String? = chats.optJSONObject(cid)?.optString("entwurf_antwort")?.takeIf { it.isNotEmpty() }

    fun setDraftReply(cid: String, mid: String?) {
        if (chats.optJSONObject(cid) == null || draftReply(cid) == mid?.takeIf { it.isNotEmpty() }) return
        chatSetting(cid, "entwurf_antwort", mid?.takeIf { it.isNotEmpty() }, tell = false)
    }

    /** f003: something begun here – text, the answer to a message or photos – shown in the list as „Entwurf:“. */
    fun hasDraft(cid: String): Boolean = draft(cid).isNotBlank() || draftReply(cid) != null ||
        File(draftFolder(cid), "liste.bin").exists()

    fun receiptsFor(cid: String): Boolean {
        val chat = chats.optJSONObject(cid) ?: return readReceipts
        return if (chat.has("lesebestaetigungen")) chat.optBoolean("lesebestaetigungen") else readReceipts
    }

    /** null = like the general setting again. */
    fun setReceiptsFor(cid: String, on: Boolean?) { lichatOnly(cid); synchronized(lock) { readUnsaid(cid) }; chatSetting(cid, "lesebestaetigungen", on) }

    /** Before read receipts change (under the lock): what was read without them is never told later (80fabe7c). */
    private fun readUnsaid(cid: String? = null) {
        for (c in cid?.let(::listOf) ?: chats.keys().asSequence().toList()) if (chats.has(c) && !isFediId(c) && !receiptsFor(c)) toldSoFar(chat(c))
    }

    private fun toldSoFar(chat: JSONObject) {
        val index = readIndex(chat) ?: return; val list = chat.getJSONArray("messages")
        for (i in 0..index) list.getJSONObject(i).let { if (it.has("mid") && it.optString("from") !in setOf("", username) && !it.optBoolean("system")) it.put("gelesen_gemeldet", true) }
    }

    fun pin(cid: String, on: Boolean) = chatSetting(cid, "angeheftet", if (on) System.currentTimeMillis() / 1000 else null)

    fun pinned(): List<String> = visibleChats().filter { chat(it).has("angeheftet") && !chat(it).has("geloescht") && !archived(it) }.sortedBy { chat(it).optLong("angeheftet") }

    internal fun liveMessages(cid: String): List<JSONObject> = chat(cid).getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }
        .filter { !it.has("geloescht") }

    /** → did the time of messages that vanish begin with it? */
    private fun readUpTo(cid: String): Boolean {
        val chat = chat(cid)
        val last = liveMessages(cid).lastOrNull { it.has("mid") && !it.optBoolean("morse") }?.getString("mid")
        if (chat.optBoolean("ungelesen")) chatSetting(cid, "ungelesen", null)
        if (last != null && cid != NOTES && chat.optString("gelesen_mid") != last) chatSetting(cid, "gelesen_mid", last)
        return synchronized(lock) { chat.remove("gelesen_hier"); vanishing.begin(chat).also { if (it) save() } }
    }

    /** Where the read marker stands in the chat's messages (deleted ones too): its index, -1 = nothing read yet, null = nobody
     *  reads there (my devices among themselves, calls to all). 84732f1b, twin of Python: the marker can name a message this device does not have – read on my other
     *  device up to one that could not be decrypted here or of a kind this LiChat does not know. Then everything here until
     *  that moment counts as read: the last message this device had then is kept as „gelesen_hier“ (only on this device). Without a
     *  marker that one alone counts, for what was here already when it came in ([readSoFar]). */
    internal fun readIndex(chat: JSONObject): Int? {
        if (chat.optBoolean("intern") || chat.optString("removed") == "rundruf") return null
        val marker = chat.optString("gelesen_mid"); val messages = chat.optJSONArray("messages") ?: return null
        for (anchor in listOf(marker, chat.optString("gelesen_hier"))) {
            if (anchor.isEmpty()) continue
            for (i in messages.length() - 1 downTo 0) if (messages.getJSONObject(i).optString("mid") == anchor) return i
        }
        if (marker.isNotEmpty() && !chat.has("gelesen_hier")) {
            val last = (messages.length() - 1 downTo 0).map { messages.getJSONObject(it) }.firstOrNull { it.has("mid") }?.getString("mid")
            synchronized(lock) { chat.put("gelesen_hier", last ?: "") }
            return messages.length() - 1
        }
        return -1
    }

    /** These were here already or came with a history: read, as long as no marker says anything else. Only on this device. */
    internal fun readSoFar(chat: JSONObject, messages: JSONArray) {
        if (chat.optString("gelesen_mid").isEmpty() && !chat.has("gelesen_hier"))
            chat.put("gelesen_hier", (messages.length() - 1 downTo 0).firstNotNullOfOrNull { messages.optJSONObject(it)?.optString("mid")?.ifEmpty { null } } ?: "")
    }

    /** From another device of mine, late: it had read less than is read here already. „Als ungelesen markieren“ is a key of its own. */
    internal fun olderMarker(chat: JSONObject, mid: String): Boolean {
        val messages = chat.optJSONArray("messages") ?: return false; val here = readIndex(chat) ?: return false
        val there = if (mid.isEmpty()) null else (0 until messages.length()).firstOrNull { messages.getJSONObject(it).optString("mid") == mid }
        return there != null && there < here
    }

    /** The messages after the read marker, deleted ones left out. */
    private fun afterMarker(chat: JSONObject, index: Int): List<JSONObject> {
        val messages = chat.getJSONArray("messages")
        return (index + 1 until messages.length()).map { messages.getJSONObject(it) }.filter { !it.has("geloescht") }
    }

    /** „Als ungelesen markieren“ – the blue dot comes back (on all my devices). */
    fun markUnread(cid: String) = chatSetting(cid, "ungelesen", true)

    /** Messages of others after the read marker (a chat marked unread counts at least 1). */
    fun unread(cid: String): Int {
        val chat = chats.optJSONObject(cid) ?: return 0
        val after = readIndex(chat)?.let { afterMarker(chat, it) } ?: emptyList()
        val count = after.count { it.optString("from") !in setOf("", username) && (!it.optBoolean("system") || missedCall(it, username)) }
        return maxOf(count, if (chat.optBoolean("ungelesen")) 1 else 0)
    }

    /** The mids of what [unread] counts, the oldest first. */
    fun unreadMids(cid: String): List<String> {
        val chat = chats.optJSONObject(cid) ?: return emptyList()
        return (readIndex(chat)?.let { afterMarker(chat, it) } ?: emptyList()).filter { it.optString("from") !in setOf("", username) && (!it.optBoolean("system") || missedCall(it, username)) }
            .map { it.optString("mid") }.filter { it.isNotEmpty() }
    }

    /** The mid of the first unread message („↑ Zur ersten ungelesenen“), or null. */
    fun firstUnread(cid: String): String? = unreadMids(cid).firstOrNull()

    val blocked: JSONObject get() = profiles.optJSONObject("blockiert") ?: JSONObject().also { profiles.put("blockiert", it) }

    /** The code of [name] was compared once, that no longer counts: blocked, or other devices taken without their code (under the lock). */
    internal fun notCompared(name: String) { profiles.optJSONObject("kontakte")?.optJSONObject(name)?.takeIf { it.optBoolean("verifiziert") }?.put("verifiziert", false) }

    /** Nothing more from this person: messages, reactions, „tippt“ are dropped, no receipts, no notification. */
    fun block(user: String, on: Boolean = true) {
        synchronized(lock) { if (on) { blocked.put(user, System.currentTimeMillis() / 1000); notCompared(user) } else blocked.remove(user); save() }
        if (on) status.block(user, tell = true)
        if (on && far(user)) fern.newDeliveryKey()
        tellOwnDevices(JSONObject().put("t", "blockiert").put("name", user).put("an", on))
        if (on) status.send()
    }

    private val contactsObject: JSONObject get() = profiles.optJSONObject("kontakte") ?: JSONObject()

    // ------------------------------------------------------------------------------------------ contacts (89aae55d)
    // Olaf 10.10.: „man soll auch einen QR code des anderen scannen können und man kommt direkt zu ihm in den
    // gesprächsdialog“ – no exact typing of names. The QR holds only name, server and the keys' fingerprint.

    /** My contact as a link (and QR code): lichat://kontakt?server=…&name=…&fp=… */
    /** The identity keys of a person's devices as my conversations with them know them – not as the server says. */
    fun knownKeys(user: String): Set<String> = device.conversations().filter { raw ->
        synchronized(lock) { runCatching { chat(raw.hex()).optString("removed").isEmpty() }.getOrDefault(true) }
    }.flatMap { raw -> device.identities(raw).filter { it.user == user }.map { it.key.hex() } }.toSet()

    /** A contact as a link. Somebody else's (47363330) says „weiter“ instead of „fp“: whoever gets it from me has not seen
     *  that person's own code – never verified, also in a LiChat that does not know the word yet. The fingerprint is of keys
     *  I know myself. */
    fun contactLink(user: String?): String {
        if (user == null || user == username) return contactLink()
        val known = knownKeys(user)
        val shown = display(user)
        if (known.isEmpty()) throw LiChatException("LiChat kennt den Schlüssel von $shown noch nicht. Beginne zuerst ein Gespräch.")
        val listed = try { directory(user).values.map { it.hex() }.toSet() } catch (e: LiChatException) { known }       // no network: what I know
        if (listed.isEmpty()) throw LiChatException("$shown gibt es auf diesem Server nicht mehr")
        if (!known.containsAll(listed)) throw LiChatException("$shown hat ein Gerät, das in eurem Gespräch noch fehlt. Versuch es später noch einmal.")
        val at = if (far(user)) "https://" + user.substringAfter('@') else server.url          // an older LiChat must not look for that name here
        return "lichat://kontakt?server=${URLEncoder.encode(at, "UTF-8")}&name=${user.substringBefore('@')}&weiter=${fingerprint(listed.map { it.unhex() })}${addresses.inLink(user)}"
    }

    /** The one other person of a 1:1 conversation, else null. */
    fun personOf(cid: String): String? = others(cid).singleOrNull()?.takeIf { chat(cid).optString("title").isEmpty() }

    fun contactLink(): String {
        val mine = lists.known(username)       // what my devices say, not what the server lists
        val fp = fingerprint(mine?.devices ?: directory(username).values.ifEmpty { listOf(device.identityKey()) })
        val konto = mine?.let { "&konto=" + it.account.hex().take(32) }.orEmpty()       // stays the same whatever devices I get later
        return "lichat://kontakt?server=${URLEncoder.encode(server.url, "UTF-8")}&name=$username$konto&fp=$fp${addresses.inLink(username)}${fern.inLink()}"
    }

    /** Into my contacts – verified when the fingerprint from their QR code matches the server's directory now. Not [seen], only
     *  heard (327fac86): it must match as well, but anybody could have played it – not verified. [konto]: the beginning of that
     *  person's list of devices, in their own code – it holds when they have other devices by now, and seen with my own eyes it
     *  settles whose list counts. */
    fun addContact(user: String, fp: String = "", seen: Boolean = true, source: String? = null, konto: String? = null): Boolean {
        val name = addresses.nameHere(user)
        val listed = directory(name)
        if (listed.isEmpty()) throw LiChatException(if (far(name)) oldCode(name) else "$name gibt es auf diesem Server nicht")
        lists.look(name)
        fun first() = lists.known(name)?.account?.hex()?.take(32)
        if (konto != null && seen && (if (first() != null) lists.differs(name) || first() != konto else lists.has(name))) lists.confirmAgain(name, konto)
        val matches = if (konto != null && first() != null) first() == konto && !lists.differs(name) else fp.isNotEmpty() && fingerprint(listed.values) == fp
        if (fp.isNotEmpty() && !matches) throw LiChatException("Der Schlüssel von $name passt nicht ${source ?: if (seen) "zum QR-Code" else "zum Ton"} – Kontakt nicht übernommen")
        val verified = matches && seen
        synchronized(lock) {
            val contacts = profiles.optJSONObject("kontakte") ?: JSONObject().also { profiles.put("kontakte", it) }
            val known = contacts.optJSONObject(name) ?: JSONObject()
            contacts.put(name, JSONObject().put("verifiziert", verified || known.optBoolean("verifiziert"))
                .put("seit", known.optLong("seit", System.currentTimeMillis() / 1000)))
            save()
        }
        return verified
    }

    /** A scanned/pasted contact link: added (and verified) – its user name, for opening the conversation with them. */
    fun addContactLink(text: String, seen: Boolean = true, source: String? = null): String {
        val (server, name, fp) = parseContactUri(text) ?: throw LiChatException("Das ist kein LiChat-Kontakt")
        // The address says whose server it is – that one may be reached in more than one way. Its keys are compared all the same.
        val address = contactAddress(text)
        addresses.askBefore(address)
        if (addresses.elsewhere(text)) return fern.addContact(text, name, address!!, fp, seen)
        if ((address == null || addresses.home == null) && server.isNotEmpty() && runCatching { checkServer(server) }.getOrNull() != this.server.url)
            throw LiChatException(address?.let { elsewhereText("$name@$it") } ?: "Dieser Kontakt ist auf einem anderen LiChat-Server")
        if (name == username) throw LiChatException("Das ist dein eigener Code")
        val passed = passedOn(text)
        addContact(name, fp, seen && !passed, source ?: if (passed) "zum geteilten Kontakt" else null, if (passed) null else contactAccount(text))
        return name
    }

    /** A voice message heard (1a682a79): Signal's dot beside its time goes. Only here, not told to anyone. */
    fun markListened(cid: String, attachment: String, seconds: Double? = null) = synchronized(lock) {
        lichatOnly(cid)
        val list = chat(cid).getJSONArray("messages")
        for (k in 0 until list.length()) {
            val m = list.getJSONObject(k)
            val info = m.optJSONObject("anhang") ?: continue
            if (info.optString("id") != attachment) continue
            m.put("angehoert", true)
            // one without its length (e.g. sent as a file from the CLI) knows it once played (Michelle: stayed „0:00“)
            if (!info.has("dauer") && seconds != null && seconds > 0) info.put("dauer", Math.round(seconds * 10) / 10.0)
            save()
        }
    }

    // Voice messages that go two minutes after they were heard to the end (f096): only here, off at first, never my own.

    var voiceExpires: Boolean
        get() = profiles.opt("sprache_verfaellt") == true
        set(on) = synchronized(lock) {
            profiles.put("sprache_verfaellt", on)
            if (!on) for (cid in chats.keys()) liveMessagesAll(cid).forEach { it.remove("verfaellt_um") }
            save()
        }

    /** Heard to the end: from now on two minutes. Heard again: from then. */
    fun heardOut(cid: String, mid: String, now: Long = System.currentTimeMillis() / 1000): Boolean = synchronized(lock) {
        val message = if (voiceExpires && chats.has(cid)) findMessage(cid, mid) else null
        if (message == null || !Sprache.expires(message, username)) return false
        message.put("verfaellt_um", now + Sprache.EXPIRE_S)
        save()
        true
    }

    fun keepVoice(cid: String, mid: String) = synchronized(lock) {
        findMessage(cid, mid)?.put("behalten", true)?.remove("verfaellt_um")
        save()
    }

    /** What is due goes for good, not to „Zuletzt gelöscht“ – except the one just [playing]. → the conversations it went from. */
    fun voicesOver(now: Long = System.currentTimeMillis() / 1000, playing: String? = null): Set<String> = synchronized(lock) {
        val gone = mutableSetOf<String>()
        if (!voiceExpires) return gone
        for (cid in chats.keys()) {
            val (due, kept) = liveMessagesAll(cid).partition { m -> m.has("verfaellt_um") && m.optLong("verfaellt_um") <= now && Sprache.expires(m, username) && m.optString("mid") != playing }
            if (due.isEmpty()) continue
            for (m in due) File(File(folder, "anhaenge"), m.getJSONObject("anhang").optString("id")).delete()
            noCopies(due)
            vanishing.markerStays(chat(cid), due.map { it.optString("mid") }.toSet())
            chat(cid).put("messages", JSONArray(kept))
            gone.add(cid)
        }
        if (gone.isNotEmpty()) save()
        gone
    }

    internal fun messageWith(cid: String, attachment: String): JSONObject? = synchronized(lock) {
        if (chats.has(cid)) liveMessagesAll(cid).firstOrNull { it.optJSONObject("anhang")?.optString("id") == attachment } else null
    }

    /** At the end of one: the next voice message this person sent that I have not heard yet, in the same conversation (f092); none – silence. */
    fun voiceAfter(cid: String, mid: String): JSONObject? = synchronized(lock) {
        val list = if (mid.isNotEmpty() && chats.has(cid)) liveMessagesAll(cid) else return null
        val at = list.indexOfFirst { it.optString("mid") == mid }
        val from = list.getOrNull(at)?.optString("from")
        if (from == null || from == username) return null
        list.drop(at + 1).firstOrNull { m -> m.optString("from") == from && m.optJSONObject("anhang")?.let { it.optString("art") == "sprache" && !it.optBoolean("einmal") } == true &&
            !m.optBoolean("angehoert") && !m.has("geloescht") && !m.optBoolean("zurueckgerufen") }
    }

    /** Who invited this account – set right after register, for opening the conversation with them (not stored). */
    @Volatile var invitedBy: String? = null

    /** Who may invite on my server (3f187e40). An older server says nothing about it: everybody. */
    val inviting: Inviting get() = synchronized(lock) { Inviting(profiles.optJSONObject("einladen") ?: JSONObject()) }

    /** Asks my server again. */
    fun askInviting(): Inviting {
        val said = try { server.call("GET", "/v1/einladungen") } catch (e: LiChatException) { if (e.status == 404 || e.status == 405) JSONObject() else throw e }
        synchronized(lock) { if (said.toString() != profiles.optJSONObject("einladen")?.toString()) { profiles.put("einladen", said); save() } }
        return inviting
    }

    /** Only for whoever runs the server: [only] they invite, or everybody. Ends the open invitations of the others. */
    fun setInviting(only: Boolean): Inviting {
        server.call("PUT", "/v1/einladungen", JSONObject().put("wer", if (only) "betreiber" else "alle"))
        return askInviting()
    }

    /** An invitation for someone new (7 days, at most 5 open): (code, link). The link's page has its own QR code and opens
     *  LiChat; scanned in LiChat it fills in server and code – the new person only types their name. */
    fun newInvite(): Pair<String, String> = server.call("POST", "/v1/einladungen", JSONObject()).let { it.getString("code") to it.getString("link") }

    /** An invitation to play as sound (327fac86): its own code, ten minutes – everybody in the room hears it. (code, link) */
    fun soundInvite(): Pair<String, String> {
        val made = server.call("POST", "/v1/einladungen", JSONObject().put("ton", true))
        if (made.optInt("gueltig") != 600) throw LiChatException("Dein LiChat-Server kann Einladungen per Ton noch nicht. Er muss zuerst aktualisiert werden.")
        val code = made.getString("code")
        return code to "lichat://einladung?server=${URLEncoder.encode(server.url, "UTF-8")}&code=$code"
    }

    /** The user name that signed up with my played invitation, or null so far. */
    fun inviteUsedBy(code: String): String? = server.call("GET", "/v1/einladungen/$code").optString("angemeldet").ifEmpty { null }

    /** A PIN for someone to add me (10 minutes, once). */
    fun newPin(): String = server.call("POST", "/v1/pins", JSONObject()).getString("pin")

    /** Someone's PIN typed in: added – their user name. */
    fun redeemPin(pin: String): String {
        val name = server.call("POST", "/v1/pins/einloesen", JSONObject().put("pin", pin.trim())).getString("username")
        addContact(name)
        return name
    }

    /** The conversation with just this person, if there is one; of several the one with the newest message, empty ones last. Not one that was
     *  deleted or left. Only looks: nothing is asked, begun or sent (b8779b32). */
    fun directWith(user: String): String? = direct(user, deleted = false)

    private fun direct(user: String, deleted: Boolean): String? = synchronized(lock) {
        visibleChats().filter { cid -> chat(cid).let { it.optString("removed").isEmpty() && it.optString("title").isEmpty() && it.has("geloescht") == deleted } && others(cid) == listOf(user) && !lists.leftBehind(cid) }
            .maxByOrNull { cid -> liveMessagesAll(cid).filter { !it.optBoolean("system") && !it.has("geloescht") }.maxOfOrNull { it.optLong("at") } ?: 0L }
    }

    /** One I deleted is only hidden, they still have it: a second one would stand beside it there. It comes back empty, as when they write – what was
     *  in it stays in „Zuletzt gelöscht“. */
    private fun deletedWith(user: String): String? = synchronized(lock) {
        direct(user, deleted = true)?.also { comeBack(it); save() }
    }

    /** A new message brings a deleted conversation back – what was there stays in „Zuletzt gelöscht“. Under the lock. */
    private fun comeBack(cid: String) {
        val stamp = chat(cid).optLong("geloescht").takeIf { it > 1 } ?: (System.currentTimeMillis() / 1000)
        liveMessagesAll(cid).forEach { if (!it.has("geloescht")) it.put("geloescht", stamp) }
        chat(cid).remove("geloescht")
    }

    /** The conversation with just this person: the one there is, else a new one (scan → straight into it). */
    fun chatWith(user: String): String =
        (directWith(user) ?: deletedWith(user))?.also { if (lists.known(user) == null) lists.lookIfThere(user) }        // perhaps set up anew: then this conversation asks
            ?: start(listOf(user))

    /** With all of these: one person alone gets the conversation there is (b8779b32), more of them a new group. */
    fun chatWithAll(typed: List<String>): String {
        val people = typed.map { addresses.nameHere(it) }.filter { it.isNotEmpty() && it != username }.distinct()          // I am in it anyway
        if (people.isEmpty() && typed.any { addresses.nameHere(it) == username }) return openNotes()          // only myself: that is „Notiz an mich“
        return people.singleOrNull()?.let(::chatWith) ?: start(people)
    }

    /** A name nobody has (Olaf 10.10.: „Server: unbekannt (404)“ for „erika“ – she is erika.berg): plainly, with a guess. */
    private fun checkNames(names: Collection<String>) {
        names.firstOrNull { directory(it).isEmpty() }?.let { missing ->
            if (far(missing)) throw LiChatException(oldCode(missing))
            val guess = knownPeople().firstOrNull { missing in it || it.substringBefore('.') == missing }
            throw LiChatException("„$missing“ gibt es auf diesem Server nicht" + (guess?.let { " – meinst du $it?" } ?: ""))
        }
    }

    /** People I could write to without typing their exact name: contacts, everyone in my conversations, and everyone who
     *  ever wrote in one of them (also someone who was taken out of a group since – Michelle 4da136eb). */
    fun knownPeople(): List<String> = (contactsObject.keys().asSequence().toList() +
        visibleChats().flatMap { cid -> others(cid) + liveMessagesAll(cid).mapNotNull { m -> m.optString("from").takeIf { it.isNotEmpty() && !isFediId(it) && !m.optBoolean("system") } } })
        .distinct().filter { it != username }.sorted()

    /** Bekannt: someone in my contacts, or a chat I wrote in myself; else Unbekannt. */
    fun known(cid: String): Boolean = isFediId(cid) ||           // accepted, or begun by me
        others(cid).any { contactsObject.has(it) } || liveMessages(cid).any { it.optString("from") == username && !it.optBoolean("system") }

    /** alle | bekannt | unbekannt | ungelesen | geloescht */
    fun filtered(which: String = "alle"): List<String> {
        val chats = visibleChats()
        if (which == "geloescht") return chats.filter { c -> chat(c).has("geloescht") ||
            chat(c).getJSONArray("messages").let { a -> (0 until a.length()).any { a.getJSONObject(it).has("geloescht") } } }
        val shown = chats.filter { !chat(it).has("geloescht") && archived(it) == (which == "archiviert") }
        return when (which) {
            "bekannt" -> shown.filter { known(it) }
            "unbekannt" -> shown.filter { !known(it) }
            "ungelesen" -> shown.filter { unread(it) > 0 }
            else -> shown
        }
    }

    fun deleteChat(cid: String) {
        if (cid == NOTES) { setDraftPhotos(cid, emptyList()); noCopies(liveMessagesAll(cid)); return notes.delete() }
        if (!isFediId(cid)) setDraftPhotos(cid, emptyList())
        chatSetting(cid, "geloescht", System.currentTimeMillis() / 1000, tell = false)
        synchronized(lock) { if (chats.has(cid)) noCopies(liveMessagesAll(cid)) }
        if (fedi.isFedi(cid)) fedi.deleted(cid)
    }

    // ------------------------------------------------------------------------------------------ draft photos (f0-04)
    // Like Messages: photos laid above the input stay with their conversation, also after the app was closed. Only on
    // this device, sealed with the profile key in entwuerfe/<hash of the chat>/ – never sent, gone once they are sent.

    class DraftPhoto(val bytes: ByteArray, val name: String = "Foto.jpg", val mime: String = "image/jpeg", val once: Boolean = false,
                     val secret: Boolean = false, val asFile: Boolean = false, val markedUp: Boolean = false, val words: String = "")

    private fun draftFolder(cid: String) = File(File(folder, "entwuerfe"), sha256(cid.toByteArray()).take(32))

    fun draftPhotos(cid: String): List<DraftPhoto> = synchronized(lock) {
        val dir = draftFolder(cid)
        val index = File(dir, "liste.bin").takeIf { it.exists() } ?: return emptyList()
        runCatching {
            val list = JSONArray(String(unseal(key, DRAFT_MAGIC, index.readBytes())))
            (0 until list.length()).mapNotNull { n ->
                val o = list.getJSONObject(n)
                val file = File(dir, o.getString("datei")).takeIf { it.exists() } ?: return@mapNotNull null
                DraftPhoto(unseal(key, DRAFT_MAGIC, file.readBytes()), o.optString("name", "Foto.jpg"), o.optString("mime", "image/jpeg"),
                    o.optBoolean("einmal"), o.optBoolean("geheim"), o.optBoolean("datei_art"), o.optBoolean("markiert"), o.optString("beschreibung"))
            }
        }.getOrDefault(emptyList())
    }

    fun setDraftPhotos(cid: String, photos: List<DraftPhoto>) = synchronized(lock) {
        lichatOnly(cid)
        val dir = draftFolder(cid)
        if (photos.isEmpty()) { dir.deleteRecursively(); return@synchronized }
        dir.mkdirs()
        // The new ones lie beside the old ones until the list names them: without room the old ones stay (5710e3f1).
        val list = JSONArray(); val new = photos.map { "${newMid()}.bin" }
        try { photos.forEachIndexed { n, p ->
            writePrivate(File(dir, new[n]), seal(key, DRAFT_MAGIC, p.bytes))
            list.put(JSONObject().put("datei", new[n]).put("name", p.name).put("mime", p.mime).put("einmal", p.once)
                .put("geheim", p.secret).put("datei_art", p.asFile).put("markiert", p.markedUp).apply { if (p.words.isNotEmpty()) put("beschreibung", p.words) })
        }
        writePrivate(File(dir, "liste.bin"), seal(key, DRAFT_MAGIC, list.toString().toByteArray())) }
        catch (e: Exception) { dir.listFiles().orEmpty().filter { f -> new.any { f.name.startsWith(it) } || f.name.endsWith(".tmp") }.forEach { it.delete() }; throw e }
        dir.listFiles().orEmpty().filter { it.name != "liste.bin" && it.name !in new }.forEach { it.delete() }
    }

    fun deleteMessage(cid: String, mid: String) = if (cid == NOTES) { synchronized(lock) { findMessage(cid, mid)?.let { noCopies(listOf(it)) } }; notes.delete(mid) } else synchronized(lock) { findMessage(cid, mid)?.put("geloescht", System.currentTimeMillis() / 1000)?.let { noCopies(listOf(it)) }; save() }

    /** These went, also into „Zuletzt gelöscht“: what the app keeps of their attachments unencrypted goes at once (6216a320). */
    private fun noCopies(messages: List<JSONObject>) { for (m in messages) m.optJSONObject("anhang")?.optString("id")?.takeIf { it.isNotEmpty() }?.let { Vanishing.wentAway(it) } }

    /** Back from „Zuletzt gelöscht“: the conversation (and its messages), or one message. */
    /** (when, what) „Zuletzt gelöscht“ says about a conversation: which messages are gone, not the last one still there. */
    fun deletedWords(cid: String): Pair<Long, String> = synchronized(lock) {
        val chat = chat(cid)
        if (chat.has("geloescht")) {
            val count = liveMessagesAll(cid).count { !it.optBoolean("system") }
            return@synchronized chat.optLong("geloescht") to "Ganzes Gespräch" + if (count > 0) ", $count Nachricht${if (count > 1) "en" else ""}" else ""
        }
        val gone = liveMessagesAll(cid).filter { it.has("geloescht") }.sortedBy { it.optLong("geloescht") }
        val last = gone.lastOrNull() ?: return@synchronized 0L to ""
        val said = (if (last.optString("from") == username && cid != NOTES) "Du: " else "") + describe(last)
        last.optLong("geloescht") to if (gone.size == 1) "Gelöscht: $said" else "${gone.size} Nachrichten gelöscht, zuletzt: $said"
    }

    fun restore(cid: String, mid: String? = null) = if (cid == NOTES) notes.restore(mid) else synchronized(lock) {
        if (mid == null) {
            val whole = chat(cid).has("geloescht")
            chat(cid).remove("geloescht")
            liveMessagesAll(cid).forEach { if (it.has("geloescht") || whole) waitsForTap(it, unsent = true); it.remove("geloescht") }
        } else findMessage(cid, mid)?.let { if (it.has("geloescht")) waitsForTap(it, unsent = true); it.remove("geloescht") }
        save()
    }

    /** Back here, out of „Zuletzt gelöscht“ or a backup: what was planned for a time that is over by now never goes out by itself, nobody expects
     *  it any more (f9adb61d). It stands there until it is tapped. [unsent]: nor does what was deleted before it had gone out. */
    internal fun waitsForTap(message: JSONObject, unsent: Boolean = false, nowS: Long = System.currentTimeMillis() / 1000) {
        if (message.optString("from") != username) return
        val state = message.optString("status")
        if (state == "geplant" && message.optLong("at") <= nowS || unsent && state in setOf("wartet", "fehler")) message.put(MISSED, true)
    }

    private fun liveMessagesAll(cid: String): List<JSONObject> = chat(cid).getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }

    /** Gone for good: what was deleted 30 days ago, or now when asked. The conversation stays a member, empty and hidden. What was attached goes from
     *  the phone, too. */
    fun purge(cid: String? = null, mid: String? = null, now: Long = System.currentTimeMillis() / 1000) = synchronized(lock) {
        val limit = now - 30L * 86400; val over = mutableListOf<JSONObject>(); var emptied = false
        for (c in chats.keys().asSequence().toList()) {
            if (cid != null && c != cid) continue
            if (c == NOTES) { over += notes.purge(mid, asked = cid != null, limit); continue }
            val chat = chat(c); val all = liveMessagesAll(c)
            val whole = chat.has("geloescht") && mid == null && (cid != null || chat.optLong("geloescht") < limit)
            val (due, kept) = all.partition { whole || it.has("geloescht") && (if (mid != null) it.optString("mid") == mid else cid != null || it.optLong("geloescht") < limit) }
            if (whole && (due.isNotEmpty() || chat.optLong("geloescht") != 1L)) {
                chat.put("geloescht", 1); emptied = true
                for (begun in listOf("entwurf", "entwurf_antwort", "entwurf_zitat", Early.KEY)) chat.remove(begun)
                draftFolder(c).deleteRecursively()               // what was begun there goes too
            }
            if (due.isEmpty()) continue
            vanishing.markerStays(chat, due.map { it.optString("mid") }.filter { it.isNotEmpty() }.toSet())
            chat.put("messages", JSONArray(kept)); over += due
        }
        if (emptied || over.isNotEmpty() || cid != null) save()
        // only now: had it not been kept, they would still be needed
        fun file(m: JSONObject) = m.optJSONObject("anhang")?.optString("id")?.takeIf { SEALED_NAME.matches(it) }
        val names = over.mapNotNull(::file).toSet(); if (names.isEmpty()) return@synchronized
        val needed = chats.keys().asSequence().flatMap { liveMessagesAll(it).asSequence() }.mapNotNull(::file).toSet()
        for (name in names - needed) { File(File(folder, "anhaenge"), name).delete(); Vanishing.wentAway(name) }
    }

    /** When it was looked through last. */
    internal var purged: Long? = null

    /** „Zuletzt gelöscht“ empties itself: looked through after the start, then once a day. By the clock here and that of my server – one that is far
     *  ahead must not take anything away. */
    internal fun purgeDue(now: Long = minOf(System.currentTimeMillis() / 1000, status.now().toLong())) {
        if (purged?.let { now - it in 0 until 86400 } == true) return
        purged = now
        try { purge(now = now) } catch (_: Exception) { purged = null }          // not kept, no room: with the next fetch
    }

    fun muted(cid: String) = chats.optJSONObject(cid)?.optBoolean("stumm") ?: false

    // ------------------------------------------------------------------------------------------ mentions (d54175ed)

    /** The names „@…“ in a text (lower case, without trailing punctuation). */
    private fun mentionNames(text: String) = MENTION.findAll(text).map { it.groupValues[1].lowercase().trimEnd('.', '_', '-') }.toSet()

    /** Who „@name“ means: members of this conversation only, „@alle“ = everyone – worked out by every receiver from the text. */
    fun mentioned(cid: String, text: String): List<String> {
        val names = mentionNames(text)
        val members = chats.optJSONObject(cid)?.optJSONObject("roster")?.keys()?.asSequence()?.toSet() ?: emptySet()
        return (if (names.any { it in EVERYONE }) members else names intersect members).sorted()
    }

    fun mentionsMe(text: String) = mentionNames(text).let { username in it || it.any { n -> n in EVERYONE } }

    /** While typing „@…“ in a group: the members that fit (user or display name), me left out. */
    fun mentionCandidates(cid: String, typed: String): List<String> {
        val members = chats.optJSONObject(cid)?.optJSONObject("roster")?.keys()?.asSequence()?.toList() ?: emptyList()
        return members.filter { it != username && (it.startsWith(typed.lowercase()) || display(it).lowercase().startsWith(typed.lowercase())) }.sorted()
    }

    fun groupPicture(cid: String): ByteArray? = (chats.optJSONObject(cid)?.opt("bild") as? String)?.takeIf { it.isNotEmpty() }?.let { unb64(it) }

    /** [replyTo]: the mid of the message this answers (Olaf 09.10.: swipe to answer) – sender and a short quote travel along.
     *  [silent] (f021, like Telegram/iOS „Lautlos senden“): the others get it without sound or vibration.
     *  [later] (f020, „Später senden“): kept here as „geplant“ and sent by [sendDue] at that time (unix seconds).
     *  [defer] (2801e61c): only kept and shown, [sendQueued] sends it – it may wait behind another one. */
    fun send(cid: String, text: String, replyTo: String? = null, silent: Boolean = false, later: Long? = null, effect: String? = null,
             forwarded: Boolean = false, quote: JSONObject? = null, begun: String? = null, poll: JSONObject? = null, defer: Boolean = false): JSONObject {
        lichatOnly(cid)
        val clean = text.trim()
        if (clean.isEmpty()) throw LiChatException("Leere Nachricht")
        if (cid != NOTES && !Langtext.fits(clean)) throw LiChatException(Langtext.TOO_LONG)          // a note that large goes to my devices as an attachment
        if (cid == NOTES) {          // 807d3617: said as soon as it is written down
            val note = JSONObject().put("from", username).put("text", clean).put("at", notes.nextAt()).put("mid", newMid())
            if (forwarded) note.put("weitergeleitet", true)
            // 6c497e8d: everything another conversation has
            if (silent) note.put("lautlos", true)
            effect?.takeIf { it in EFFECTS }?.let { note.put("effekt", it) }
            poll?.let { note.put("umfrage", it) }
            later?.let {
                if (it <= System.currentTimeMillis() / 1000) throw LiChatException("Der Zeitpunkt ist schon vorbei")
                note.put("verfasst", minOf(note.getLong("at"), it - 1)).put("at", it).put("erinnern", it).put("status", "geplant")
            }
            replyTo?.let { mid -> notes.open(); findMessage(cid, mid) }?.let { quoted -> note.put("antwort", JSONObject().put("mid", quoted.getString("mid")).put("from", username).put("text", describe(quoted).take(120))) }
            return notes.add(note)
        }
        backups.mayWrite(cid)
        chat(cid).optString("removed").takeIf { it.isNotEmpty() }?.let { throw LiChatException(if (cid == CALLS) "Ein Rundruf geht nur als kurzer Text, mit Tönen, per Bluetooth oder gemorst." else outOf(it)) }
        val at = System.currentTimeMillis() / 1000
        if (later != null && later <= at) throw LiChatException("Der Zeitpunkt ist schon vorbei")
        val message = JSONObject().put("from", username).put("text", clean).put("at", later ?: at).put("mid", newMid())
            .put("status", if (later != null) "geplant" else "wartet")
        if (silent) message.put("lautlos", true)
        val content = JSONObject().put("t", "text").put("text", clean).put("at", at).put("mid", message.getString("mid"))
        poll?.let { message.put("umfrage", it); content.put("umfrage", it) }
        if (silent) content.put("lautlos", true)
        if (forwarded) { message.put("weitergeleitet", true); content.put("weitergeleitet", true) }
        if (chat(cid).optBoolean("schutz")) { message.put("schutz", true); content.put("schutz", true) }
        if (quote != null && replyTo == null) {
            // f036 „Privat antworten“: the group message as the quote, with the group's name
            val q = JSONObject().put("from", quote.optString("from").take(300)).put("text", quote.optString("text").take(120))
                .put("gruppe", quote.optString("gruppe").take(80))
            message.put("antwort", q); content.put("antwort", JSONObject(q.toString()))
        }
        effect?.takeIf { it in EFFECTS }?.let { message.put("effekt", it); content.put("effekt", it) }
        replyTo?.let { mid -> findMessage(cid, mid) }?.let { quoted ->
            val answer = JSONObject().put("mid", quoted.getString("mid")).put("from", quoted.optString("from"))
                .put("text", describe(quoted).take(120))
            if (quoted.has("frist")) answer.put("verschwindet", true)
            message.put("antwort", answer)
            content.put("antwort", answer)
        }
        if (vanishing.after(cid) > 0) message.put("frist", vanishing.after(cid))
        keepNew(cid, message) { draftSent(cid, clean, begun, replyTo) }
        onChange()          // the bubble is there at once, before it goes out (Olaf 10.10.)
        if (later != null || defer) return message
        return deliver(cid, message, content) ?: JSONObject()
    }

    /** A note of mine is due that I wanted to see again. */
    var onReminder: (JSONObject) -> Unit = {}

    /** f020: what was planned and is due now goes out, oldest first – with the time it really leaves. */
    fun sendDue(nowS: Long = System.currentTimeMillis() / 1000, changed: () -> Unit = onChange): Int {
        val told = notes.due(nowS).onEach { onReminder(it) }.size
        if (synchronized(lock) { own.returning }) return told          // stays planned
        val due = synchronized(lock) {
            visibleChats().filter { chat(it).optString("removed").isEmpty() && !chat(it).has("geloescht") }.flatMap { cid ->
                val list = chat(cid).getJSONArray("messages")
                (0 until list.length()).map { list.getJSONObject(it) }.filter { it.optString("status") == "geplant" && !it.has(MISSED) && cid != NOTES && mayLeave(cid, it) && it.optLong("at") <= nowS }.map { cid to it }
            }.sortedBy { it.second.optLong("at") }.onEach { (cid, m) -> m.put("status", "fehler").put("at", nowS); toEnd(cid, m) }.also { if (it.isNotEmpty()) save() }
        }
        var sent = told
        for ((cid, message) in due) {
            try { if (retry(cid, message.getString("mid"), changed) != null) sent++ } catch (_: LiChatException) { }   // stays „Nicht gesendet“, resent later
        }
        return sent
    }

    /** f020: the planned message now instead of later. */
    fun sendPlannedNow(cid: String, mid: String): JSONObject? {
        lichatOnly(cid)
        if (cid == NOTES) return notes.due(0, mid).firstOrNull()
        synchronized(lock) {
            findMessage(cid, mid)?.takeIf { it.optString("status") == "geplant" && mayLeave(cid, it) }?.let { it.put("status", "fehler").put("at", System.currentTimeMillis() / 1000).remove(MISSED); toEnd(cid, it) }
            save()
        }
        return retry(cid, mid)
    }

    /** A planned message that leaves now stands where it leaves – after what was sent meanwhile (Michelle, like Apple). */
    internal fun toEnd(cid: String, message: JSONObject) {
        val list = chat(cid).getJSONArray("messages")
        val k = (0 until list.length()).firstOrNull { list.getJSONObject(it) === message } ?: return
        list.remove(k)
        list.put(message)
    }

    /** Never out of here any more: deleted, called back, or in a conversation deleted since (0358fb11). */
    internal fun mayLeave(cid: String, message: JSONObject?) =
        message != null && !message.has("geloescht") && !message.optBoolean("zurueckgerufen") &&
            chat(cid).optLong("geloescht") < maxOf(message.optLong("at"), 2L)

    /** A message of mine, on the disk from here on – or, without room, not there at all: then whoever wrote it still has it. Left in the list it
     *  would stand there with its clock, never go out and be gone with the next start (8097d04c). */
    internal fun keepNew(cid: String, message: JSONObject, sent: () -> Unit) = synchronized(lock) {
        val chat = chat(cid); val before = listOf("entwurf", "entwurf_antwort").associateWith { chat.opt(it) }
        chat.getJSONArray("messages").put(message); sent()
        try { save() } catch (e: Exception) {
            chat.getJSONArray("messages").let { all -> (all.length() - 1 downTo 0).firstOrNull { all.opt(it) === message }?.let(all::remove) }
            before.forEach { (k, v) -> if (v != null) chat.put(k, v) }
            throw e
        }
    }

    /** „Nicht gesendet“ – unless it is called back. */
    private fun notSent(message: JSONObject) = synchronized(lock) {
        if (!message.optBoolean("zurueckgerufen")) message.put("status", "fehler")
        save()
    }

    /** The next planned time anywhere, for a wake-up – or null. */
    fun nextPlanned(): Long? = synchronized(lock) {
        visibleChats().filter { !chat(it).has("geloescht") }.flatMap { cid -> val list = chat(cid).getJSONArray("messages")
            (0 until list.length()).map { list.getJSONObject(it) }.filter { it.optString("status") == "geplant" && !it.has(MISSED) && mayLeave(cid, it) }.map { it.optLong("at") } }.minOrNull()
    }

    fun findMessage(cid: String, mid: String): JSONObject? {
        val list = chat(cid).getJSONArray("messages")
        return (0 until list.length()).map { list.getJSONObject(it) }.firstOrNull { it.optString("mid") == mid && !it.has("anruf") }
    }

    /** Before anything is changed here. */
    private fun stillIn(cid: String) { if (chat(cid).optString("removed").isNotEmpty()) throw LiChatException("Du bist nicht mehr in diesem Gespräch") }

    /** What I did to this message ("zurueckrufen", "bearbeiten", "reaktion") has not gone out yet. Waits for nothing. */
    fun notWithThem(cid: String, message: JSONObject, kind: String) = amendments.open(cid, message.optString("mid"), kind)

    /** What waits for the others since [react], [edit] or [unsend] with defer = true: now it goes out. Throws when it did not – it is tried again by itself. */
    fun amend(cid: String) { onChange(); if (cid != NOTES) amendments.send(cid, asked = true) }

    /** My reaction on a message (one per person, like iOS tapbacks); "" takes it back. [defer]: only kept and shown, [amend] sends it. */
    fun react(cid: String, mid: String, emoji: String, defer: Boolean = false) {
        lichatOnly(cid)
        val clean = emoji.trim()   // any emoji (Olaf: „+“), ZWJ sequences included – but only an emoji
        if (clean.isNotEmpty() && !isSingleEmoji(clean)) throw LiChatException("Als Reaktion geht genau ein Emoji")
        synchronized(lock) {
            stillIn(cid)
            val target = findMessage(cid, mid) ?: throw LiChatException("Nachricht nicht gefunden")
            val reactions = target.optJSONObject("reaktionen") ?: JSONObject().also { target.put("reaktionen", it) }
            if (clean.isEmpty()) reactions.remove(username) else reactions.put(username, clean)
            if (cid == NOTES) { notes.change(mid) { true }; return }
            amendments.note(cid, JSONObject().put("t", "reaktion").put("mid", mid).put("emoji", clean).put("at", System.currentTimeMillis() / 1000))
            save()
        }
        if (!defer) amend(cid)
    }

    // ------------------------------------------------------------------------------------------ edit / unsend (4ceca163)

    fun canEdit(message: JSONObject, now: Long = System.currentTimeMillis() / 1000) =
        message.optString("from") == username && !message.has("netz") && message.optString("text").isNotEmpty() && !message.has("umfrage") && !message.optBoolean("zurueckgerufen") && !message.optBoolean("morse") &&
            message.has("mid") && (message.has("stand") || now - message.optLong("at") <= EDIT_WINDOW_S && (message.optJSONArray("bearbeitet")?.length() ?: 0) < EDIT_MAX)          // „stand“: a note to myself, for as long as I like

    fun canUnsend(message: JSONObject, now: Long = System.currentTimeMillis() / 1000) =
        message.optString("from") == username && !message.has("netz") && !message.has("stand") && message.has("mid") && !message.optBoolean("zurueckgerufen") && !message.optBoolean("morse") &&
            now - message.optLong("at") <= UNSEND_WINDOW_S

    /** My message, corrected (iOS: 15 minutes, five times) – everyone sees „Bearbeitet“ and the earlier versions. */
    fun edit(cid: String, mid: String, text: String, defer: Boolean = false) {
        lichatOnly(cid)
        val clean = text.trim()
        if (clean.isEmpty()) throw LiChatException("Die Nachricht ist leer. Zum Entfernen tipp auf „Nachricht zurückziehen“.")
        if (cid != NOTES && !Langtext.fits(clean)) throw LiChatException(Langtext.TOO_LONG)
        val now = System.currentTimeMillis() / 1000
        synchronized(lock) {
            stillIn(cid)
            val message = findMessage(cid, mid) ?: throw LiChatException("Nachricht nicht gefunden")
            if (!canEdit(message, now)) throw LiChatException("Bearbeiten geht nur 15 Minuten lang und höchstens fünfmal")
            if (clean == message.optString("text")) return          // nothing new, and the others would not take it for something new either
            if (cid == NOTES) { notes.change(mid) { applyEdit(it, clean, now); it.remove("vorschau"); val all = objects(it.getJSONArray("bearbeitet")); it.put("bearbeitet", JSONArray(all.takeLast(EDIT_MAX))); true }; return }
            applyEdit(message, clean, now)
            if (message.optString("status") != "geplant") amendments.note(cid, JSONObject().put("t", "bearbeiten").put("mid", mid).put("text", clean).put("at", now))          // planned: it leaves as it is then
            save()
        }
        if (!defer) amend(cid)
    }

    // ------------------------------------------------------------------------------------------ message actions (49bec05f)

    /** f044: what the sender protected, a one-time picture or a called-back message is not passed on. */
    fun canForward(message: JSONObject): Boolean = !(message.has("netz") || message.optBoolean("zurueckgerufen") || message.optBoolean("morse") || message.optJSONObject("anhang")?.optBoolean("einmal") == true ||
        (message.optBoolean("schutz") && message.optString("from") != username) || message.optBoolean("system"))

    /** The same for an attachment out of the overview of a conversation. */
    fun stays(attachment: String): Boolean = synchronized(lock) {
        chats.keys().asSequence().any { cid -> chat(cid).getJSONArray("messages").let { a -> (0 until a.length()).any { i -> a.getJSONObject(i).let { m -> m.optJSONObject("anhang")?.optString("id") == attachment && !canForward(m) } } } }
    }

    /** What a photo, film or sound is once it has been cleaned (Media.passOn). */
    class PassedOn(val file: File, val mime: String, val kind: String, val preview: ByteArray? = null)

    /** f043: the message once more in another chat, marked „Weitergeleitet“ – an attachment opened here and sent anew. Whoever sent it may not have
     *  cleaned it: [clean] gets a photo, film or sound that came as a file or video, and says what goes on instead; without one it stays here. */
    fun forward(fromCid: String, mid: String, toCid: String, changed: () -> Unit = onChange, defer: Boolean = false, clean: ((File, String, String) -> PassedOn)? = null): JSONObject {
        lichatOnly(fromCid, toCid)
        val message = findMessage(fromCid, mid)?.takeIf { canForward(it) } ?: throw LiChatException("Diese Nachricht lässt sich nicht weiterleiten")
        val info = message.optJSONObject("anhang")
        if (info != null) {
            val kind = info.optString("art").takeIf { it in KINDS } ?: "datei"
            val preview = info.optString("vorschau").takeIf { it.isNotEmpty() }?.let { runCatching { unb64(it) }.getOrNull() }
            // may be big: through a file (52726d8e); a recording in another format than LiChat's own is looked at as well (7a56fb6b)
            if (kind == "video" || kind == "datei" || kind == "sprache" && info.optString("mime") != "audio/mp4") {
                val plain = File(File(folder, PLAIN).apply { mkdirs() }, "weiter-" + newMid())
                try {
                    while (true) when (openInto(info, plain)) { Opened.Done -> break; Opened.Stopped -> return JSONObject(); Opened.Already -> Thread.sleep(200) }          // it is being opened for the person right now
                    val mime = Anhangart.really(info.optString("mime"), plain.inputStream().use { i -> ByteArray(Anhangart.HEAD).let { b -> var n = 0; while (n < b.size) { val k = i.read(b, n, b.size - n); if (k < 0) break; n += k }; b.copyOf(n) } })
                    val on = if (!Anhangart.isMedia(mime)) PassedOn(plain, mime, kind) else clean?.invoke(plain, mime, kind) ?: throw NotClean("dieser Datei")
                    if (on.kind == "bild") return sendAttachment(toCid, on.file.readBytes(), info.optString("name", "Datei"), on.mime, on.kind, preview = on.preview, caption = message.optString("text"), changed = changed, forwarded = true)
                    return sendFile(toCid, on.file, info.optString("name", "Datei"), on.mime, on.kind,
                        preview = preview, caption = message.optString("text"), changed = changed, forwarded = true,
                        durationS = info.optDouble("dauer").takeIf { !it.isNaN() }, round = info.optBoolean("rund"))
                } finally { plain.delete() }
            }
            val data = openAttachment(info).let { if (kind == "bild" && Pictures.noted(it)) Pictures.withoutMetadata(it) else it }
            val wave = info.optJSONArray("welle")?.let { w -> (0 until w.length()).map { w.optInt(it) } }
            return sendAttachment(toCid, data, info.optString("name", "Datei"), info.optString("mime", "application/octet-stream"), kind,
                info.optDouble("dauer").takeIf { !it.isNaN() }, preview = preview, secret = kind == "bild" && info.optBoolean("geheim"),         // pixelated there too
                caption = message.optString("text"), wave = wave, changed = changed, forwarded = true,
                pack = if (kind == "sticker") info.optJSONObject("paket") else null,
                effect = if (kind == "sticker") info.optString("effekt").takeIf { it in STICKER_EFFECTS } else null, words = info.optString("beschreibung"))
        }
        return send(toCid, message.optString("text"), forwarded = true, poll = Umfrage.of(message)?.let { JSONObject(it.toString()) }, defer = defer)          // a poll anew, without votes
    }

    /** f046: one message pinned at the top for everyone in the chat; null takes it off. */
    fun pinMessage(cid: String, mid: String?) {
        lichatOnly(cid)
        if (mid != null && findMessage(cid, mid) == null) throw LiChatException("Nachricht nicht gefunden")
        if (cid == NOTES) return notes.pin(mid)
        shared(cid, "anheften", "nachricht_angeheftet", mid ?: "", if (mid != null) "Du hast eine Nachricht angeheftet." else "Du hast die angeheftete Nachricht gelöst.", mid ?: "")
    }

    fun pinnedMessage(cid: String): JSONObject? = if (cid == NOTES) notes.pinned() else chats.optJSONObject(cid)?.optString("nachricht_angeheftet")?.takeIf { it.isNotEmpty() }
        ?.let { findMessage(cid, it) }?.takeIf { !it.optBoolean("zurueckgerufen") && !it.has("geloescht") }

    /** f047: marked for me (only on this phone, never sent) – like WhatsApp's star. */
    fun star(cid: String, mid: String, on: Boolean = true) = synchronized(lock) {
        lichatOnly(cid)
        val message = findMessage(cid, mid) ?: throw LiChatException("Nachricht nicht gefunden")
        if (on) message.put("markiert", true) else message.remove("markiert")
        save()
    }

    /** (cid, message) newest first – one chat or all. */
    fun starred(cid: String? = null): List<Pair<String, JSONObject>> = synchronized(lock) {
        chats.keys().asSequence().toList().filter { (cid == null || it == cid) && !chat(it).has("geloescht") }.flatMap { c ->
            val list = chat(c).getJSONArray("messages")
            (0 until list.length()).map { list.getJSONObject(it) }.filter { it.optBoolean("markiert") && !it.optBoolean("zurueckgerufen") && !it.has("geloescht") }.map { c to it }
        }.sortedByDescending { it.second.optLong("at") }
    }

    /** f036: the group message quoted in a private answer – waits with the draft of the 1:1 chat (only here). */
    fun draftQuote(cid: String): JSONObject? = chats.optJSONObject(cid)?.optJSONObject("entwurf_zitat")

    fun setDraftQuote(cid: String, quote: JSONObject?) = chatSetting(cid, "entwurf_zitat", quote, tell = false)

    /** f044: my messages in this chat from now on ask the others not to forward or share them. */
    fun setProtected(cid: String, on: Boolean) { lichatOnly(cid); chatSetting(cid, "schutz", if (on) true else null, tell = false) }

    /** f057/f032/f033: per person delivered / read (read only with read receipts on – mutual). */
    fun messageInfo(cid: String, mid: String): List<Triple<String, Long?, Long?>> {
        val message = findMessage(cid, mid) ?: throw LiChatException("Nachricht nicht gefunden")
        if (message.optString("from") != username) return emptyList()
        val got = message.optJSONObject("zugestellt") ?: JSONObject()
        val read = if (receiptsFor(cid)) message.optJSONObject("gelesen") ?: JSONObject() else JSONObject()
        val counted = strings(message.optJSONArray("an")).takeIf { message.has("an") }          // whoever came later never got it
        return members(cid).filter { it != username && (counted == null || it in counted) }.map { person ->
            Triple(person, (if (got.has(person)) got.getLong(person) else null) ?: (if (read.has(person)) read.getLong(person) else null),
                if (read.has(person)) read.getLong(person) else null)
        }
    }

    /** My message taken back (iOS: two minutes) – for everyone a grey line instead of the bubble. */
    fun unsend(cid: String, mid: String, defer: Boolean = false) {
        lichatOnly(cid)
        synchronized(lock) {
            val message = findMessage(cid, mid) ?: throw LiChatException("Nachricht nicht gefunden")
            if (!canUnsend(message)) throw LiChatException("Zurückziehen geht nur in den ersten zwei Minuten")
            val planned = message.optString("status") == "geplant"
            if (!planned) stillIn(cid)          // planned: nobody has it, that goes everywhere
            applyUnsend(chat(cid), message)
            if (!planned) amendments.note(cid, JSONObject().put("t", "zurueckrufen").put("mid", mid).put("at", System.currentTimeMillis() / 1000))          // planned: nobody has it
            save()
        }
        if (!defer) amend(cid)
    }

    internal fun applyEdit(message: JSONObject, text: String, at: Long) {
        val versions = message.optJSONArray("bearbeitet") ?: JSONArray().also { message.put("bearbeitet", it) }
        versions.put(JSONObject().put("text", message.optString("text")).put("at", message.optLong("bearbeitet_am", message.optLong("at"))))
        message.put("text", text).put("bearbeitet_am", at)
    }

    internal fun applyUnsend(chat: JSONObject, message: JSONObject) {
        noCopies(listOf(message))
        for (key in listOf("anhang", "bearbeitet", "bearbeitet_am", "antwort", "reaktionen", "umfrage", "stimmen", "umfrage_ende")) message.remove(key)
        message.put("text", "").put("zurueckgerufen", true)
        if (message.optString("status") != "gesendet") message.remove("status")   // never „Nicht gesendet“ or „geplant“ again
        val list = chat.getJSONArray("messages")
        for (k in 0 until list.length()) {
            val quote = list.getJSONObject(k).optJSONObject("antwort") ?: continue
            if (quote.optString("mid") == message.optString("mid")) quote.put("text", "").put("zurueckgerufen", true)
        }
    }

    internal fun newMid() = ByteArray(8).also { SecureRandom().nextBytes(it) }.hex()

    /** Encrypts and posts one of my messages; its status follows: wartet → gesendet, or fehler (a red line, retry).
     *  [again]: (devices, devices still without room) – once more, only for whoever had no room for it (fern.sendRefused). */
    internal fun deliver(cid: String, message: JSONObject, content: JSONObject, again: Pair<Set<String>, Set<String>>? = null): JSONObject? =
        amendments.around(cid, message.optString("mid")) { delivered(cid, message, content, again) }

    private fun delivered(cid: String, message: JSONObject, content: JSONObject, again: Pair<Set<String>, Set<String>>?): JSONObject? {
        lichatOnly(cid)
        if (message.has("frist")) content.put("frist", message.getLong("frist"))            // f145, for every kind and every further try
        val had = message.optString("status") == "gesendet"          // somebody lacks it on one of their devices only
        var without = emptySet<String>(); var whom = emptyList<String>()
        val answer = try {
            if (!Langtext.fits(message.optString("text"))) throw LiChatException(Langtext.TOO_LONG)          // laid down before there was a limit: it can never leave
            catchUpFirst()
            behind.ready(cid)
            // Just joined: the roster (devices) comes with the next fetch – say so instead of the server's 400 (Jean-Marie 09.10.).
            if (synchronized(lock) { targets(cid) }.isEmpty())
                throw LiChatException("Das Gespräch wird gerade noch eingerichtet – in ein paar Sekunden noch einmal senden")
            if (again == null) fern.sendRefused(cid)          // older ones that did not fit go first
            fern.closeGaps(cid)
            val (targets, packet) = written(cid) {
                if (!mayLeave(cid, findMessage(cid, message.optString("mid")))) { if (!had) notSent(message); null }
                else {
                    val all = targets(cid)
                    without = (again?.second ?: fern.without(cid)) intersect all.toSet()
                    val targets = (again?.first?.sorted() ?: all) - without
                    val packet = if (targets.isEmpty()) null else encrypted(cid, content).also { fern.countMissed(cid, all - targets.toSet()) }
                    whom = others(cid)
                    save()
                    targets to packet
                }
            } ?: return null
            if (packet == null) JSONObject().put("wartet", JSONArray())
            else post(targets, byteArrayOf(MLS) + packet, kind = Kind.Message).also { fern.checkRefused(cid, it); fern.sayRefused(cid, it); lists.unreached(cid, strings(it.optJSONArray("unknown")).toSet()) }
        } catch (e: Exception) {
            if (!had) notSent(message)
            crowded(e)
            if (!refused(e)) upToDate = 0          // perhaps no way to the server
            throw (e as? LiChatException) ?: LiChatException("Nicht gesendet")
        }
        var nowhere = emptyList<String>()
        synchronized(lock) {
            val lack = without + strings(answer.optJSONArray("kein_platz"))
            nowhere = fern.notFitted(cid, message, lack, strings(answer.optJSONArray("unknown")).toSet(), again != null)
            if (nowhere.isEmpty() || !message.optBoolean("zurueckgerufen")) message.put("status", if (nowhere.isEmpty()) "gesendet" else "fehler")
            if (!had) message.put("gesendet", System.currentTimeMillis() / 1000)
            // Somebody came in while it was on its way: they do not get it.
            if (!had && !message.has("an") && (others(cid) - whom.toSet()).isNotEmpty()) message.put("an", JSONArray(whom.filter { it in others(cid) }.sorted()))
            if (lack.isEmpty()) forgetWords(message)
            message.put("fern_server", JSONArray(((if (again == null) emptyList() else strings(message.optJSONArray("fern_server"))) + strings(answer.optJSONArray("server_wartet"))).distinct().sorted()))
            fern.waitsNow(cid, message)          // from what lies in the queue now: it may be out already
            if (!fern.waits(message)) message.remove("fern_server")
            // Called back on another device of mine while it was on its way: that word may have come first and found nothing – so once more behind it. In
            // time for the others, however long the upload took.
            if (message.optBoolean("zurueckgerufen") && !amendments.open(cid, message.optString("mid"), "zurueckrufen"))
                amendments.note(cid, JSONObject().put("t", "zurueckrufen").put("mid", message.optString("mid")).put("at", minOf(System.currentTimeMillis() / 1000, message.optLong("at") + UNSEND_WINDOW_S)))
            save()
        }
        if (nowhere.isNotEmpty()) throw NoRoom(fern.fullText(nowhere))
        return answer
    }

    /** „Nicht gesendet“ tapped: the same message (same mid) once more. Null: nothing to send (deleted, called back, or on
     *  its way already). */
    fun retry(cid: String, mid: String, changed: () -> Unit = onChange): JSONObject? {
        lichatOnly(cid)
        val message = synchronized(lock) {
            val m = findMessage(cid, mid) ?: throw LiChatException("Nachricht nicht gefunden")
            if (!mayLeave(cid, m) || m.optString("status") != "fehler") return null
            m.remove(MISSED)
            if (strings(m.optJSONObject("kein_platz")?.optJSONArray("ganz")).isEmpty()) m.put("status", "wartet") else fern.place(cid, mid)
            m
        }
        val lacks = strings(message.optJSONObject("kein_platz")?.optJSONArray("ganz"))
        if (lacks.isNotEmpty()) {
            fern.askAnew(cid, message)
            fern.sendKept()
            fern.sendRefused(cid, mid)
            if (message.optString("status") == "fehler" && message.has("kein_platz"))
                throw if (lacks.any { synchronized(lock) { chat(cid).getJSONObject("roster").has(it) } }) NoRoom(fern.fullText(lacks)) else LiChatException(goneFrom(lacks.joinToString(", ") { display(it) }))
            return JSONObject()
        }
        if (message.optJSONObject("anhang")?.optString("id")?.startsWith(OUTBOX) == true) return upload(cid, message, changed)
        return deliver(cid, message, againContent(message))
    }

    internal fun againContent(message: JSONObject): JSONObject {
        val content = message.optJSONObject("anhang")?.let { a ->
            Sprache.packed(a).also { c ->
                message.optString("text").takeIf { it.isNotEmpty() }?.let { c.put("text", it) }
                message.optJSONObject("album")?.let { c.put("album", it) }
            }
        } ?: JSONObject().put("t", "text").put("text", message.optString("text")).also { c -> Umfrage.of(message)?.let { c.put("umfrage", it) } }
        content.put("at", message.optLong("at")).put("mid", message.getString("mid"))
        FLAGS.forEach { if (message.optBoolean(it)) content.put(it, true) }
        if (message.has("anhang")) message.optString("effekt").takeIf { it in MEDIA_EFFECTS }?.let { content.put(MEDIA_EFFECT, it) }
        else message.optString("effekt").takeIf { it in EFFECTS }?.let { content.put("effekt", it) }
        message.optJSONObject("antwort")?.let { content.put("antwort", it) }
        return content
    }

    /** Back online: what stayed „Nicht gesendet“ during the outage goes out by itself, oldest first (72c8a716: Olaf's
     *  messages from the morning of the IP change never left the phone). Only the last day – older ones wait for a tap. */
    fun resendFailed(nowS: Long = System.currentTimeMillis() / 1000, changed: () -> Unit = onChange): Int {
        if (synchronized(lock) { own.returning }) return 0
        val failed = failed(nowS)
        var sent = 0
        for ((cid, message) in failed) {
            if (large.waits(message)) large.beside { retry(cid, message.getString("mid"), changed) }
            else try { if (retry(cid, message.getString("mid"), changed) != null) sent++ } catch (_: LiChatException) { }
        }
        return sent + amendments.send() + fedi.resend(nowS, changed)          // behind the messages they belong to
    }

    private fun failed(nowS: Long) = synchronized(lock) {
        visibleChats().filter { chat(it).optString("removed").isEmpty() }.flatMap { cid ->
            val list = chat(cid).getJSONArray("messages")
            (0 until list.length()).map { list.getJSONObject(it) }
                .filter { it.optString("from") == username && it.optString("status") == "fehler" && !it.has("kein_platz") && !it.has(MISSED) && mayLeave(cid, it) && nowS - it.optLong("at") <= RESEND_S }
                .map { cid to it }
        }.sortedBy { it.second.optLong("at") }
    }

    private var failedBefore = emptySet<String>()
    private var failedTries = 0
    private var failedNext = 0L
    internal fun triesForTests() = failedTries
    /** My server said how long to wait: not tried earlier, but then at once. */
    @Volatile private var notBefore = 0L
    internal fun crowded(e: Exception) { if (e is LiChatException && e.status == 429) notBefore = System.currentTimeMillis() / 1000 + e.wait }

    /** Only the sending failed, the waiting fetch lives on: nobody would try again (Michelle 27.12.). Called every few seconds while
     *  connected; tries at once, then after 15 s, 1, 5 and 15 minutes. A message that failed newly starts this anew. */
    fun resendNow(nowS: Long = System.currentTimeMillis() / 1000): Int {
        val waiting = (failed(nowS).map { it.second } + fedi.failed(nowS).map { it.second }).map { it.getString("mid") }.toSet() + amendments.waiting()
        if (nowS < notBefore) return 0
        if (notBefore > 0) { notBefore = 0; failedTries = 0; failedNext = 0 }
        if (waiting.isEmpty() || waiting.any { it !in failedBefore }) { failedTries = 0; failedNext = 0 }
        failedBefore = waiting
        if (waiting.isEmpty() || failedTries > RESEND_AFTER.size || nowS < failedNext) return 0
        failedNext = nowS + (RESEND_AFTER.getOrNull(failedTries) ?: 0)
        failedTries++
        return resendFailed(nowS)
    }

    // ------------------------------------------------------------------------------------------ by sound (f0e9923d)
    // Offered in every chat with up to seven others, only this device can hide it (68425a40). Without a network one side may not
    // have heard of the group's last change yet, and an epoch that is over cannot be derived again. So its key is kept
    // (profiles["koppler"]) for a week – never once a device was taken out: that one still knows it, and may stand in earshot.
    // The same as in linux/lichat/account.py.

    /** A message as sounds; [epoch] and [counter] are what the answer names, [epochs] those worth a try, this one first. */
    class SoundOut(val mid: String, val parts: List<ByteArray>, val counter: UShort, val epoch: ULong, val epochs: List<ULong>)

    /** 930e680d: whether a document goes with its own name. null: nobody has chosen yet – then without. A device linked later begins with the same choice. */
    var fileNames: Boolean?
        get() = profiles.opt("dateinamen") as? Boolean
        set(on) = synchronized(lock) { profiles.put("dateinamen", on); save() }

    var soundOn: Boolean
        get() = profiles.optBoolean("koppler_an", true)
        set(on) = synchronized(lock) {
            profiles.put("koppler_an", on)
            if (!on) profiles.optJSONObject("koppler")?.let { all -> all.keys().forEach { all.getJSONObject(it).put("epochen", JSONArray()) } }   // which counters were used stays
            keepSoundKeys()
            save()
        }

    /** Groups only by sound: Bluetooth links two devices, light would take minutes. */
    fun soundPossible(cid: String, way: String = "ton"): Boolean = soundOn && soundPeople(cid) in 2..(if (way == "ton") SOUND_PEOPLE else 2)

    /** A group in which nothing but its size is in the way. */
    fun soundTooMany(cid: String): Boolean = soundOn && soundPeople(cid) > SOUND_PEOPLE

    private fun soundPeople(cid: String): Int = synchronized(lock) {
        if (chats.has(cid) && !lists.guarded(cid) && chat(cid).let { it.optString("removed").isEmpty() && !it.optBoolean("intern") } && turnOf(cid) != null) members(cid).size else 0
    }

    private fun soundDevices(cid: String, epoch: ULong): Map<String, String> = synchronized(lock) {
        val all = profiles.optJSONObject("koppler")?.optJSONObject(cid)?.optJSONArray("epochen") ?: return emptyMap()
        val devices = objects(all).firstOrNull { it.getLong("epoche") == epoch.toLong() }?.getJSONObject("geraete") ?: return emptyMap()
        devices.keys().asSequence().associateWith { devices.getString(it) }
    }

    /** Who answers [sender] (a device; null: me) when: (how many are before me, how many answer at all) – or null: not in it any
     *  more. Every device works out the same order. For my own the first number is my place among all. */
    fun soundTurn(cid: String, epoch: ULong, sender: String? = null): Pair<Int, Int>? {
        val devices = soundDevices(cid, epoch)
        val me = device.identityKey().hex()
        val who = devices[sender ?: me] ?: return null
        val order = devices.keys.filter { devices[it] != who }.sorted()
        if (sender != null && me !in order) return null
        return (if (sender != null) order else devices.keys.sorted()).indexOf(me) to order.size
    }

    /** User names behind these devices, each once. */
    fun soundNames(cid: String, epoch: ULong, of: Collection<String>? = null): Set<String> =
        soundDevices(cid, epoch).filter { (key, name) -> name != username && (of == null || key in of) }.values.toSortedSet()

    private fun objects(a: JSONArray) = (0 until a.length()).map { a.getJSONObject(it) }

    private fun keepSoundKeys() {
        if (!soundOn) return
        synchronized(lock) {
            val kept = profiles.optJSONObject("koppler") ?: JSONObject().also { profiles.put("koppler", it) }
            var changed = false
            for (cid in kept.keys()) if (kept.getJSONObject(cid).getJSONArray("epochen").length() > 0 && !soundPossible(cid)) {
                kept.getJSONObject(cid).put("epochen", JSONArray())
                changed = true
            }
            for (cid in chats.keys()) {
                if (!soundPossible(cid)) continue
                val mine = kept.optJSONObject(cid) ?: JSONObject().put("epochen", JSONArray()).put("zaehler", JSONObject()).put("gehoert", JSONArray())
                    .also { kept.put(cid, it) }
                val now = device.soundKey(cid.unhex())
                val epoch = now.epoch.toLong()
                val before = objects(mine.getJSONArray("epochen"))
                val time = System.currentTimeMillis() / 1000
                val devices = JSONObject()
                for (name in members(cid)) for (key in device.deviceKeys(cid.unhex(), name)) devices.put(key.hex(), name)
                val epochs = listOf(JSONObject().put("epoche", epoch).put("schluessel", b64(now.key)).put("geraete", devices)) +
                    before.filter { e -> e.getLong("epoche") < epoch && e.getJSONObject("geraete").keys().asSequence().all { devices.has(it) } &&
                        kotlin.math.abs(time - e.optLong("vorbei", time)) < SOUND_KEEP_S }.take(SOUND_EPOCHS - 1)
                if (epochs.size == before.size && epochs.zip(before).withIndex().all { (i, both) -> both.first.getLong("epoche") == both.second.getLong("epoche") &&
                        both.first.getString("schluessel") == both.second.getString("schluessel") && (i == 0 || both.second.has("vorbei")) }) continue
                epochs.drop(1).forEach { if (!it.has("vorbei")) it.put("vorbei", time) }
                mine.put("epochen", JSONArray(epochs))
                val still = epochs.map { it.getLong("epoche").toString() }
                // one without a counter was never begun here: 1.0.28 forgot those of older epochs, nothing is written in them
                val counters = mine.getJSONObject("zaehler")
                counters.keys().asSequence().toList().forEach { if (it !in still) counters.remove(it) }
                if (!counters.has(epoch.toString())) counters.put(epoch.toString(), 0)
                mine.put("gehoert", JSONArray(strings(mine.getJSONArray("gehoert")).filter { it.substringBefore(':') in still }))
                changed = true
            }
            if (changed) save()
        }
    }

    /** What an open „Per Ton“ screen listens and sounds with (core). [way]: „ton“ or „funk“ (9dc45951, Funk.kt) – the same keys,
     *  counters and packets, only what carries them differs. */
    fun soundOpen(cid: String, way: String = "ton"): uniffi.lichat_core.Koppler = synchronized(lock) {
        lichatOnly(cid)
        if (!soundPossible(cid, way)) throw LiChatException(if (way == "ton") "„Per Ton“ geht nur mit höchstens $SOUND_PEOPLE Personen" else "Das geht nur in Gesprächen mit einer Person")
        keepSoundKeys()
        val epochs = objects(profiles.getJSONObject("koppler").getJSONObject(cid).getJSONArray("epochen")).map { soundEpoch(cid, it) }
        if (way != "ton") return uniffi.lichat_core.Koppler.ohneTon(epochs, device.identityKey())
        try { uniffi.lichat_core.Koppler(epochs, device.identityKey()) } catch (e: CoreException) { throw LiChatException("Es wird schon gelauscht", detail = e.toString()) }
    }

    /** Sounds of [payload] in one epoch (null: this one). The counters are used up before anything sounds – the caller saves. */
    private fun soundParts(cid: String, core: uniffi.lichat_core.Koppler, mid: String, payload: ByteArray, wanted: ULong?, epochs: List<ULong>, way: String): SoundOut {
        val mine = profiles.getJSONObject("koppler").getJSONObject(cid)
        val newest = mine.getJSONArray("epochen").optJSONObject(0)
        val here = device.soundKey(cid.unhex())
        if (newest == null || newest.getLong("epoche") != here.epoch.toLong() || newest.getString("schluessel") != b64(here.key) || core.epoche() != here.epoch)
            throw LiChatException("Im Gespräch hat sich gerade etwas geändert. Beende „Per Ton“ und schalte es wieder ein.")
        val epoch = wanted ?: here.epoch
        val cannot = "Das lässt sich nicht als Ton senden"
        val counters = mine.getJSONObject("zaehler")
        val counter: Int
        val group = objects(mine.getJSONArray("epochen")).firstOrNull { it.getLong("epoche") == epoch.toLong() }?.let(::soundGroup) == true
        fun signed(counter: Int) = if (group) device.soundSign(cid.unhex(), epoch, counter.toUShort(), payload) else payload
        val parts = try {
            if (epoch == here.epoch) {
                counter = counters.optInt(epoch.toString(), 0)
                if (counter > 0xFFFF) throw LiChatException(cannot)
                if (way == "ton") core.senden(counter.toUShort(), signed(counter)) else core.pakete(counter.toUShort(), signed(counter))
            } else {
                keepSoundKeys()                       // a week over, a device taken out: not in that one any more
                val old = objects(mine.getJSONArray("epochen")).firstOrNull { it.getLong("epoche") == epoch.toLong() }
                if (old == null || !counters.has(epoch.toString())) throw LiChatException(cannot)
                counter = counters.getInt(epoch.toString())
                if (counter > 0xFFFF) throw LiChatException(cannot)
                if (way == "ton") uniffi.lichat_core.Koppler(listOf(soundEpoch(cid, old)), device.identityKey()).use { it.senden(counter.toUShort(), signed(counter)) }
                else uniffi.lichat_core.Koppler.ohneTon(listOf(soundEpoch(cid, old)), device.identityKey()).use { it.pakete(counter.toUShort(), signed(counter)) }
            }
        } catch (e: CoreException) { throw LiChatException(cannot, detail = e.toString()) }
        counters.put(epoch.toString(), counter + parts.size)
        return SoundOut(mid, parts, counter.toUShort(), epoch, epochs.ifEmpty { listOf(epoch) })
    }

    private fun soundGroup(e: JSONObject) = e.getJSONObject("geraete").let { all -> all.keys().asSequence().map { all.getString(it) }.toSet().size > 2 }

    /** For the core. My other devices are left out: one lying next to me would answer for the others. */
    private fun soundEpoch(cid: String, e: JSONObject): uniffi.lichat_core.TonEpoche {
        val all = e.getJSONObject("geraete")
        val me = device.identityKey().hex()
        return uniffi.lichat_core.TonEpoche(e.getLong("epoche").toULong(), unb64(e.getString("schluessel")),
            all.keys().asSequence().filter { all.getString(it) != username || it == me }.map { it.unhex() }.toList(), if (soundGroup(e)) cid.unhex() else null)
    }

    /** The same message in an older epoch: nobody answered, the other side may not know the newest one yet. */
    fun soundAgain(cid: String, mid: String, core: uniffi.lichat_core.Koppler, epoch: ULong): SoundOut = synchronized(lock) {
        val message = findMessage(cid, mid)
        if (message == null || !soundPossible(cid)) throw LiChatException("Per Ton geht es in diesem Gespräch nicht mehr")
        soundParts(cid, core, mid, mid.unhex() + message.getString("text").toByteArray(), epoch, listOf(epoch), "ton").also { save() }
    }

    /** The bubble and its sounds; [known]: the epoch the other side was heard in. Saved before anything sounds: never two texts
     *  under one counter. */
    fun soundSend(cid: String, text: String, core: uniffi.lichat_core.Koppler, known: ULong? = null, way: String = "ton"): SoundOut {
        lichatOnly(cid)
        val clean = text.trim()
        if (clean.isEmpty()) throw LiChatException("Leere Nachricht")
        if (clean.codePointCount(0, clean.length) > SOUND_CHARS || clean.toByteArray().size > SOUND_BYTES - (if (members(cid).size > 2) 64 else 0))         // the signature
            throw LiChatException("Zu lang für Töne – höchstens $SOUND_CHARS Zeichen")
        val mid = newMid()
        return synchronized(lock) {
            if (!soundPossible(cid, way)) throw LiChatException("Per Ton geht es in diesem Gespräch nicht mehr")
            val mine = profiles.getJSONObject("koppler").getJSONObject(cid)
            var epochs = objects(mine.getJSONArray("epochen")).map { it.getLong("epoche") }.filter { mine.getJSONObject("zaehler").has(it.toString()) }.map { it.toULong() }
            if (known != null && known in epochs) epochs = listOf(known)
            val out = soundParts(cid, core, mid, mid.unhex() + clean.toByteArray(), epochs.firstOrNull(), epochs, way)
            chat(cid).getJSONArray("messages").put(JSONObject().put("from", username).put("text", clean).put("at", System.currentTimeMillis() / 1000)
                .put("mid", mid).put("status", "wartet").put(way, true))
            save()
            out
        }
    }

    /** The sounds are over: the same message (same mid) also goes the usual way – to everyone's other devices, and to the other
     *  side in case it heard nothing. Without a network it waits like any other. */
    fun soundDone(cid: String, mid: String, arrived: Boolean) {
        synchronized(lock) {
            val message = findMessage(cid, mid) ?: return
            if (arrived) message.put("ton_da", System.currentTimeMillis() / 1000)
            if (message.optString("status") == "wartet") message.put("status", "fehler")
            save()
        }
        try { retry(cid, mid) } catch (_: LiChatException) { }        // resendFailed takes it along later
    }

    /** A message heard → news for the user; null: it was here already, somebody plays a recording. */
    fun soundReceived(cid: String, epoch: ULong, device: ByteArray, counter: UShort, payload: ByteArray, way: String = "ton"): List<News>? = synchronized(lock) {
        val mine = profiles.getJSONObject("koppler").getJSONObject(cid)
        val key = "$epoch:${device.hex()}:$counter"
        val sender = objects(mine.getJSONArray("epochen")).firstOrNull { it.getLong("epoche") == epoch.toLong() }
            ?.getJSONObject("geraete")?.optString(device.hex()).orEmpty()
        val heard = strings(mine.getJSONArray("gehoert"))
        if (sender.isEmpty() || key in heard) return null
        mine.put("gehoert", JSONArray(heard.takeLast(999) + key))
        val text = if (payload.size > 8) runCatching {
            Charsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(payload, 8, payload.size - 8)).toString() }.getOrDefault("") else ""
        val content = JSONObject().put("t", "text").put("text", text).put("at", System.currentTimeMillis() / 1000)
            .put("mid", payload.copyOf(8).hex()).put(way, true)
        val news = if (text.isEmpty()) emptyList() else take(Incoming.Message(cid.unhex(), sender, device, content.toString().toByteArray()), System.currentTimeMillis() / 1000.0)
        save()
        news
    }

    /** Real Morse in the transcript (9dc45951): plain, only on this device – no ticks, nothing goes over the network. What was read
     *  has no sender, anybody can blink. With [mid] the bubble grows. In memory only, keepMorse() stores it. → its mid */
    fun morseNote(cid: String, text: String, mine: Boolean, mid: String? = null): String = synchronized(lock) {
        lichatOnly(cid)
        val message = mid?.let { findMessage(cid, it) } ?: JSONObject().put("from", if (mine) username else "").put("at", System.currentTimeMillis() / 1000)
            .put("mid", mid ?: newMid()).put("morse", true).also { chat(cid).getJSONArray("messages").put(it) }
        message.put("text", text).getString("mid")
    }

    /** „Rundruf“ (9794eef5): a conversation without a group and without people, only on this device. „removed“: nothing goes over the network
     *  from here, every way there asks for that already. */
    fun callsOpen(): String = synchronized(lock) {
        if (!chats.has(CALLS)) chats.put(CALLS, newChat("Rundruf").put("removed", "rundruf"))
        chat(CALLS).remove("geloescht")
        save()
        CALLS
    }

    /** A call in the transcript, kept like Morse; nobody knows who calls. [way]: ton, morseton, funk, mesh, alle. keepMorse() stores it. → its mid */
    fun callNote(text: String, mine: Boolean, way: String, mid: String? = null): String = synchronized(lock) {
        morseNote(CALLS, text, mine, mid).also { findMessage(CALLS, it)?.put("rundruf", way) }
    }

    /** „Abbrechen“ while it was blinking: the bubble says so. */
    fun morseBroken(cid: String, mid: String) { synchronized(lock) { findMessage(cid, mid)?.put("abgebrochen", true) } }

    fun keepMorse() = synchronized(lock) { save() }

    // ------------------------------------------------------------------------------------------ delivery state (db70d358)

    /** Kept, or as before: a setting that is not on the disk must not count until the next start only. */
    private fun keepSetting(what: String, on: Boolean) = synchronized(lock) {
        val before = profiles.opt(what)
        profiles.put(what, on)
        try { save() } catch (e: Exception) { profiles.put(what, before); throw e }
    }

    /** Read receipts: off by default like the iPhone (Olaf), mutual – off means none sent and no blue ticks seen. */
    var readReceipts: Boolean
        get() = profiles.optBoolean("lesebestaetigungen", false)
        set(on) {
            synchronized(lock) { readUnsaid(); keepSetting("lesebestaetigungen", on) }
            tellOwnDevices(JSONObject().put("t", "einstellungen").put("lesebestaetigungen", on))
        }

    // ------------------------------------------------------------------------------------------ typing (884f7c8a)

    /** „… tippt“ (Olaf 09.10.): off by default for privacy, mutual like read receipts; flüchtig – never stored. */
    var typingIndicator: Boolean
        get() = profiles.optBoolean("tippanzeige", false)
        set(on) {
            keepSetting("tippanzeige", on); if (!on) synchronized(lock) { typingSeen.clear() }
            tellOwnDevices(JSONObject().put("t", "einstellungen").put("tippanzeige", on))
        }

    /** I am typing in this chat: the others see „…“ – at most every 3 s, nothing when switched off. */
    fun typing(cid: String): Boolean {
        val now = System.nanoTime() / 1_000_000
        if (!typingIndicator || synchronized(lock) { own.returning } || chat(cid).optString("removed").isNotEmpty() || now - (typed[cid] ?: -TYPING_EVERY_MS) < TYPING_EVERY_MS) return false
        typed[cid] = now
        return fleeting(cid, JSONObject().put("t", "tippt").put("at", System.currentTimeMillis() / 1000))
    }

    /** For what means nothing tomorrow: sent once or not at all, false when it cannot go right now. */
    internal fun fleeting(cid: String, content: JSONObject, still: () -> Boolean = { true }): Boolean {
        val packet: ByteArray
        val targets: List<String>
        synchronized(lock) {
            targets = targets(cid)
            if (content.optString("t") == "tippt" && !behind.known(cid)) return false
            if (targets.isEmpty() || underway(cid) != null || lists.guarded(cid) || !still()) return false      // nobody to tell yet (just joined) – no 400 every 3 s from the server
            // Their server is out of reach.
            if (fern.isFar(cid) && chat(cid).getJSONArray("messages").let { it.length() > 0 && fern.waits(it.getJSONObject(it.length() - 1)) }) return false
            packet = encrypted(cid, content)
            save()
        }
        post(targets, byteArrayOf(MLS) + packet, kind = Kind.Quiet)
        return true
    }

    /** Who is typing in this chat right now. */
    fun typingNow(cid: String): List<String> = synchronized(lock) {
        if (!typingIndicator) return emptyList()
        val now = System.currentTimeMillis()
        typingSeen[cid]?.filterValues { now - it < TYPING_FRESH_MS }?.keys?.sorted() ?: emptyList()
    }

    private fun receipt(cid: String, kind: String, mids: List<String>) {
        if (mids.isEmpty() || chat(cid).optString("removed").isNotEmpty()) return
        if (!behind.mayTell(cid)) throw NotYet()
        val (targets, packet) = written(cid) {
            val packet = encrypted(cid, JSONObject().put("t", "quittung").put("art", kind)
                .put("mids", JSONArray(mids)).put("at", System.currentTimeMillis() / 1000))
            save()
            targets(cid) to packet
        }
        post(targets, byteArrayOf(MLS) + packet, kind = Kind.Quiet)
    }

    /** The chat is on screen: with read receipts on, the others learn which of their messages were read. */
    /** → is there something new to be seen (f145: a clock began to run)? */
    fun markRead(cid: String): Boolean {
        val began = readUpTo(cid)          // read up to here, on all my devices (300129f8)
        if (isFediId(cid) || !receiptsFor(cid) || lists.guarded(cid)) return began      // receipts for this chat, else the general setting (3c0400ad)
        val mids = synchronized(lock) {
            val list = chat(cid).getJSONArray("messages")
            (0 until list.length()).map { list.getJSONObject(it) }
                .filter { it.has("mid") && it.optString("from") !in setOf("", username) && !it.optBoolean("system") && !it.optBoolean("gelesen_gemeldet") }
                .onEach { it.put("gelesen_gemeldet", true) }.map { it.getString("mid") }.also { owe("gelesen_offen", cid, it) }          // until it is out
        }
        if (mids.isNotEmpty()) sayRead(cid)
        return began
    }

    /** (state, time) of one of my messages: wartet | unterwegs (waits for another server) | fehler | gesendet | zugestellt | gelesen – in a group once everyone has. */
    fun tick(cid: String, message: JSONObject): Pair<String, Long> {
        if (message.has("stand")) return (if (message.optString("status") == "geplant") "geplant" else "notiz") to message.optLong("at")          // nobody else is to get it
        val state = message.optString("status", "gesendet")
        if (message.has("netz")) return state to message.optLong("status_um", message.optLong("at"))
        if (message.has("ton_da") && (state == "wartet" || state == "fehler")) return "zugestellt" to message.getLong("ton_da")   // answered by sound; the network comes later
        if (state == "geplant" && message.has(MISSED)) return MISSED to message.optLong("at")
        if (state == "wartet" || state == "fehler" || state == "geplant") return state to message.optLong("at")
        val others = counted(cid, message)
        val delivered = message.optJSONObject("zugestellt") ?: JSONObject()
        val read = message.optJSONObject("gelesen") ?: JSONObject()
        if (others.isNotEmpty() && receiptsFor(cid) && others.all { read.has(it) }) return "gelesen" to others.maxOf { read.getLong(it) }
        if (others.isNotEmpty() && others.all { delivered.has(it) || read.has(it) })
            return "zugestellt" to others.maxOf { if (delivered.has(it)) delivered.getLong(it) else read.getLong(it) }
        if (message.has("ton_da")) return "zugestellt" to message.getLong("ton_da")
        if (fern.waits(message)) return "unterwegs" to message.optLong("at")        // another server has not taken it yet
        return "gesendet" to message.optLong("gesendet", message.optLong("at"))
    }

    fun remove(cid: String, names: List<String>) {
        lichatOnly(cid)
        roles.must(cid, Wish.Administer)
        val out = names.filter { it != username }.toSortedSet().toList()
        change(cid) {
            val here = out.filter { it in members(cid) }
            if (here.isEmpty()) null else {
                val rest = targets(cid)
                val roster = rosterCopy(cid)
                here.forEach { roster.remove(it) }
                Plan(device.removeMembers(cid.unhex(), here), rest, roster, lines = here.map { "Du hast ${display(it)} aus dem Gespräch entfernt." })
            }
        }
        lists.broughtBy(cid, out)
        synchronized(lock) { links.takenOut(cid, out.filter { it !in leaving(cid) }); save() }
    }

    internal fun system(chat: JSONObject, text: String) {
        chat.getJSONArray("messages").put(JSONObject().put("from", "").put("system", true).put("text", text).put("at", System.currentTimeMillis() / 1000))
    }

    /** The people in it – each once, however many devices they have (Michelle 8534fe11). */
    fun members(cid: String): List<String> =
        if (cid == NOTES || chat(cid).optString("removed").isNotEmpty()) listOf(username) else if (chat(cid).has("wartet")) listOf(username) + strings(chat(cid).optJSONArray("wartet")) else device.members(backups.nowIn(cid).unhex()).distinct()

    /** Groups of five digits, the same on every member's device (the same digits as Ubuntu). */
    fun safetyCode(cid: String): String {
        if (cid == NOTES || chat(cid).optString("removed").isNotEmpty() || chat(cid).has("wartet")) return ""
        val raw = device.safetyCode(cid.unhex())
        return (0..raw.size - 4 step 4).joinToString(" ") { i ->
            val value = ((raw[i].toLong() and 0xff) shl 24) or ((raw[i + 1].toLong() and 0xff) shl 16) or ((raw[i + 2].toLong() and 0xff) shl 8) or (raw[i + 3].toLong() and 0xff)
            "%05d".format(value % 100000)
        }
    }

    fun title(cid: String): String {
        val chat = chat(cid)
        chat.optString("title").takeIf { it.isNotEmpty() }?.let { return it }
        val roster = chat.getJSONObject("roster").keys().asSequence().toList()
        if (isFediId(cid)) return chat.optString("adresse")
        val names = roster.filter { it != username }.ifEmpty { runCatching { members(cid).filter { it != username } }.getOrDefault(emptyList()) }
        return names.map { display(it) }.sorted().joinToString(", ").ifEmpty { "(leer)" }
    }

    /** 4e727b92: whose receipt counts for one of my messages – who was there when it went out, and still is. */
    private fun counted(cid: String, message: JSONObject): List<String> = others(cid).let { all -> if (message.has("an")) strings(message.optJSONArray("an")).toSet().let { was -> all.filter { it in was } } else all }

    /** Who is in this conversation changes, right before "roster" does. Somebody new: my messages that went out before keep whom they went to ("an").
     *  Whoever goes is taken from there, also for when they come back. [more]: only added, the list may not be whole. Under the lock. */
    internal fun whoIsIn(chat: JSONObject, now: Set<String>, more: Boolean = false) {
        val before = (if (chat.has("roster_vorher")) strings(chat.optJSONArray("roster_vorher")) else chat.getJSONObject("roster").keys().asSequence().toList()).toSet()
        if (!more) chat.remove("roster_vorher")
        if (before.isEmpty()) return                                  // just joined
        val after = if (more) before + now else now
        val came = (after - before - username).isNotEmpty()
        val list = chat.optJSONArray("messages") ?: return
        for (i in 0 until list.length()) {
            val m = list.optJSONObject(i) ?: continue
            if (m.optString("from") != username || !m.has("mid")) continue
            // The next try goes to everybody who is in it then.
            val open = m.optString("status").let { it == "wartet" || it == "geplant" || it == "fehler" && !m.has("kein_platz") }
            if (came && !open && !m.has("an")) m.put("an", JSONArray((before - username).sorted()))
            if (m.has("an")) m.put("an", JSONArray(strings(m.optJSONArray("an")).filter { it in after }))
        }
        if (more && chat.has("roster_vorher")) chat.put("roster_vorher", JSONArray(after.sorted()))
    }

    /** Is something of mine in this chat still to go out? */
    internal fun goingOut(cid: String): Boolean = synchronized(lock) {
        val list = chats.optJSONObject(cid)?.optJSONArray("messages") ?: return@synchronized false
        (0 until list.length()).any { i -> list.optJSONObject(i)?.let { it.optString("from") == username && it.optString("status") in setOf("wartet", "fehler") && !it.optBoolean("zurueckgerufen") } == true }
    }

    /** Taken in again: the list comes with the next packet, until then I remember who was there. Under the lock. */
    internal fun emptied(chat: JSONObject) {
        val was = chat.getJSONObject("roster").keys().asSequence().toList().sorted()
        if (was.isNotEmpty() && !chat.has("roster_vorher")) chat.put("roster_vorher", JSONArray(was))
        chat.put("roster", JSONObject())
    }

    fun others(cid: String): List<String> = chat(cid).getJSONObject("roster").keys().asSequence().filter { it != username }.toList()

    // ------------------------------------------------------------------------------------------ attachments (card 9780f3a0)

    /** Encrypts [data] with its own key, uploads the encrypted bytes, announces it end-to-end. Photos come already
     *  prepared (Pictures.photo: without EXIF, at most 2048 px) with their [preview]. */
    fun sendAttachment(cid: String, data: ByteArray, name: String, mime: String, kind: String, durationS: Double? = null,
                       preview: ByteArray? = null, once: Boolean = false, secret: Boolean = false, caption: String = "",
                       album: JSONObject? = null, defer: Boolean = false, wave: List<Int>? = null, changed: () -> Unit = onChange,
                       forwarded: Boolean = false, pack: JSONObject? = null, effect: String? = null, round: Boolean = false, words: String = ""): JSONObject {
        lichatOnly(cid)
        if (kind == "sticker") {
            // 32c97057: transparency and animation stay – only metadata goes; no preview, it is small anyway
            if (effect != null && effect !in STICKER_EFFECTS) throw LiChatException("unbekannter Sticker-Effekt")
            val (clean, cleanMime) = Sticker.clean(data)
            return sendPlain(cid, clean, Sticker.fileName(cleanMime, Sticker.id(clean)), cleanMime, kind, changed = changed, defer = defer,
                forwarded = forwarded, pack = pack, effect = effect)
        }
        // Whoever made it – recorder, camera, another app – may have put the phone's model and the time into it (28.12.): out here, for all.
        val clean = if (mime != "audio/mp4" && mime != "video/mp4") data else try { Mp4.withoutMetadata(data) }
            catch (_: RuntimeException) { throw LiChatException("${if (kind == "video") "Das Video" else "Die Aufnahme"} lässt sich nicht ohne Zusatzdaten verschicken") }
        return sendPlain(cid, clean, name, mime, kind, durationS, preview, once, secret, caption, album, defer,
            wave, changed, forwarded, null, round = round, words = words)
    }

    /** A video or a file out of [file], sealed piece by piece – 100 MB do not fit into a phone's memory several times (52726d8e). */
    fun sendFile(cid: String, file: File, name: String, mime: String, kind: String, preview: ByteArray? = null, caption: String = "",
                 changed: () -> Unit = onChange, forwarded: Boolean = false, durationS: Double? = null, round: Boolean = false, defer: Boolean = false): JSONObject =
        sendPlain(cid, null, name, mime, kind, durationS, preview = preview, caption = caption, defer = defer, changed = changed, forwarded = forwarded, file = file, round = round)

    /** Attachments up to 2 GB (Gross.kt, a7f06566). */
    val large = Large(this)

    /** „Notiz an mich“ (Notizen.kt, 807d3617). */
    internal val notes = Notes(this)
    /** There from now on, if it was not → its id. */
    fun openNotes(): String = notes.open()

    private fun sendPlain(cid: String, data: ByteArray?, name: String, mime: String, kind: String, durationS: Double? = null,
                          preview: ByteArray? = null, once: Boolean = false, secret: Boolean = false, caption: String = "",
                          album: JSONObject? = null, defer: Boolean = false, wave: List<Int>? = null, changed: () -> Unit = onChange,
                          forwarded: Boolean = false, pack: JSONObject? = null, effect: String? = null, file: File? = null, round: Boolean = false, words: String = ""): JSONObject {
        lichatOnly(cid)
        if (kind !in KINDS) throw LiChatException("unbekannte Art von Anhang")
        if (cid == NOTES) notes.open()
        if (once && kind !in setOf("bild", "sprache") || secret && kind != "bild") throw LiChatException("Das geht mit dieser Art Anhang nicht")
        chat(cid).optString("removed").takeIf { it.isNotEmpty() }?.let { throw LiChatException(if (cid == CALLS) "Ein Rundruf geht nur als kurzer Text, mit Tönen, per Bluetooth oder gemorst." else outOf(it)) }
        val size = data?.size?.toLong() ?: file!!.length()
        if (data == null) large.check(size) else if (size > ATTACHMENT_MAX) throw LiChatException("Anhang zu groß (höchstens 100 MB)")
        val key = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val nonce = ByteArray(12).also { SecureRandom().nextBytes(it) }
        // The bubble is there at once (cf647f61, like Messages): the sealed bytes wait in the outbox under a local id until
        // they are up – then the server's id replaces it. A one-time picture's preview stays out as before.
        val mid = newMid()
        val local = if (cid == NOTES) newMid() + newMid() else OUTBOX + mid          // a note is done here: it has its place, also in a backup
        val sum = if (data != null) {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
            cipher.updateAAD(ATTACHMENT_MAGIC)
            val sealed = nonce + cipher.doFinal(data)
            keepSealed(local, sealed)
            sha256(sealed)
        } else {
            val target = File(ready(File(folder, "anhaenge")), local)
            val tmp = File(target.parentFile, "$local.tmp")
            val made = large.growing(cid, tmp, size, 0.6f, 1f) { inFiles { uniffi.lichat_core.sealFile(file!!.path, tmp.path, key, nonce, ATTACHMENT_MAGIC) } }
            tmp.setReadable(false, false); tmp.setReadable(true, true)
            if (!tmp.renameTo(target)) { tmp.delete(); throw LiChatException("Anhang nicht gespeichert") }
            made.hex()
        }
        val info = JSONObject().put("id", local).put("schluessel", b64(key)).put("sha256", sum).put("name", Anhangart.name(name, mime, kind, fileNames == true).take(200))
            .put("mime", mime.take(100)).put("groesse", size).put("art", kind)
        durationS?.let { info.put("dauer", Math.round(it * 10) / 10.0) }
        // A voice message's real wave (1a682a79, like Signal): ~50 bars 0…31 measured while recording.
        if (kind == "sprache" && !wave.isNullOrEmpty()) info.put("welle", JSONArray(wave.take(WAVE_MAX).map { it.coerceIn(0, 31) }))
        if (round && kind == "video") info.put("rund", true)
        if (once) info.put("einmal", true)            // no preview, nothing kept – the sender cannot open it either
        else preview?.let { info.put("vorschau", b64(it)) }
        if (secret) info.put("geheim", true)
        if (kind == "bild") pictureWords(words).let { if (it.isNotEmpty()) info.put("beschreibung", it) }
        if (kind == "sticker" && effect != null) info.put("effekt", effect)     // only the name – the receiver's sensors make it move
        if (kind == "sticker" && pack != null) {
            val named = JSONObject().put("id", pack.optString("id").take(64)).put("name", pack.optString("name").take(80))
            pack.optJSONObject("signal")?.let { named.put("signal", JSONObject().put("id", it.optString("id")).put("key", it.optString("key"))) }
            info.put("paket", named)
        }
        val at = System.currentTimeMillis() / 1000
        // The caption lives in the same message as the picture (2fcc3eef, like Messages) – one bubble, one delivery.
        val message = JSONObject().put("from", username).put("text", if (once && kind == "sprache") "" else caption.trim()).put("at", at)          // the sentence for an older LiChat has that place
            .put("anhang", info).put("mid", mid).put("status", "wartet")
        if (forwarded) message.put("weitergeleitet", true)
        if (chat(cid).optBoolean("schutz")) message.put("schutz", true)
        // Several photos picked together stay together (5749ebd0): collage for 2–3, a stack from 4 – one-time and secret ones alone.
        if (album != null && !once && !secret) message.put("album", album)
        if (cid == NOTES) { info.put("nur_hier", true); return notes.add(message.put("at", notes.nextAt())) }
        if (vanishing.after(cid) > 0) message.put("frist", vanishing.after(cid))
        try { keepNew(cid, message) { draftSent(cid, message.optString("text"), null, null) } }
        catch (e: Exception) { File(File(folder, "anhaenge"), local).delete(); throw e }
        if (defer) return message          // an album shows up whole once its first photo goes up – not growing bubble by bubble
        changed()
        return upload(cid, message, changed) ?: JSONObject()
    }

    /** A photo or a sticker that was laid down with defer = true comes with [kind]. Of an album the last one carries it: it draws them all. */
    fun withEffect(message: JSONObject, kind: String?): JSONObject = message.also {
        if (kind != null) synchronized(lock) {
            if (kind !in MEDIA_EFFECTS || it.optJSONObject("anhang")?.optString("art") !in setOf("bild", "sticker")) throw LiChatException("Dieser Effekt geht hier nicht")
            it.put("effekt", kind); save()
            if (it.has("stand")) notes.change(it.optString("mid")) { true }
        }
    }

    /** What was laid down with defer = true goes out now, one after the other (2801e61c: all bubbles first, on the disk already).
     *  Once only, and not if it was deleted or called back while it waited. */
    fun sendQueued(cid: String, message: JSONObject, changed: () -> Unit = onChange): JSONObject {
        val goes = synchronized(lock) {
            if (message.optString("status") != "wartet") return JSONObject()
            mayLeave(cid, findMessage(cid, message.optString("mid"))).also { if (!it) notSent(message) }          // brought back later, it waits for a tap
        }
        if (!goes) return JSONObject()
        if (fedi.isFedi(cid)) return fedi.sendQueued(cid, message.getString("mid")) ?: JSONObject()
        return (if (message.has("anhang")) upload(cid, message, changed) else deliver(cid, message, againContent(message))) ?: JSONObject()
    }

    /** A fresh album: {id, nr, anzahl} for photo [nr] (1…) of [count]. */
    fun newAlbum(count: Int): (Int) -> JSONObject {
        val id = newMid()
        return { nr -> JSONObject().put("id", id).put("nr", nr).put("anzahl", count) }
    }

    /** Told when an upload moves on (the app redraws its bubbles) – set once by whoever shows them. */
    @Volatile var onChange: () -> Unit = {}

    /** Attachments going up now: mid → share sent (0…1). The bubble shows it as a ring; a tap on it cancels. */
    val uploads = java.util.concurrent.ConcurrentHashMap<String, Float>()
    private val cancelling = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()

    fun cancelUpload(mid: String) { if (uploads.containsKey(mid)) cancelling.add(mid) }

    /** Up with it (if it still waits in the outbox), then delivered. Fails → „Nicht gesendet“, the bytes stay for a retry;
     *  cancelled → the bubble and the bytes go. */
    private fun upload(cid: String, message: JSONObject, changed: () -> Unit): JSONObject? {
        val info = message.getJSONObject("anhang")
        val mid = message.getString("mid")
        val local = info.optString("id")
        if (local.startsWith(OUTBOX)) {
            val file = File(File(folder, "anhaenge"), local)
            if (!file.exists()) {
                notSent(message)
                throw LiChatException("Anhang ist nicht mehr da – bitte neu senden")
            }
            uploads[mid] = 0f
            changed()
            try {
                catchUpFirst(); backups.mayWrite(cid); lists.mayWrite(cid)          // may nothing be sent here, nothing goes up either (715c1e55)
                val once = info.optBoolean("einmal")
                val people = members(cid).count { it != username }.coerceAtLeast(1)
                val id = large.send(message, file, if (once) people else 0, { sent, total ->
                    val share = sent.toFloat() / total
                    if (kotlin.math.abs(share - (uploads[mid] ?: 0f)) >= (if (total > 50L shl 20) 0.01f else 0.04f) || sent == total) { uploads[mid] = share; changed() }
                }, { mid in cancelling })
                synchronized(lock) {
                    if (!mayLeave(cid, findMessage(cid, mid))) {
                        // Deleted or called back while it went up: nobody gets its key.
                        if (message.optBoolean("zurueckgerufen")) file.delete()
                        notSent(message)
                        return null
                    }
                    info.put("id", id); message.remove("hoch")
                    if (once) file.delete() else file.renameTo(File(File(folder, "anhaenge"), id))
                    save()
                }
            } catch (e: UploadCancelled) {
                synchronized(lock) {
                    val list = chat(cid).getJSONArray("messages")
                    (0 until list.length()).firstOrNull { list.getJSONObject(it).optString("mid") == mid }?.let { list.remove(it) }
                    save()
                }
                file.delete()
                large.drop(message)
                return JSONObject()
            } catch (e: Exception) {
                notSent(message); crowded(e)
                throw (e as? LiChatException) ?: LiChatException("Nicht gesendet")
            } finally {
                uploads.remove(mid)
                cancelling.remove(mid)
                changed()
            }
        }
        val content = Sprache.packed(info).put("at", message.optLong("at")).put("mid", mid)
        FLAGS.forEach { if (message.optBoolean(it)) content.put(it, true) }
        message.optString("text").takeIf { it.isNotEmpty() }?.let { content.put("text", it) }
        message.optJSONObject("album")?.let { content.put("album", it) }
        message.optString("effekt").takeIf { it in MEDIA_EFFECTS }?.let { content.put(MEDIA_EFFECT, it) }
        return deliver(cid, message, content)
    }

    internal fun sha256(data: ByteArray) = java.security.MessageDigest.getInstance("SHA-256").digest(data).hex()

    private fun keepSealed(id: String, sealed: ByteArray) {
        writePrivate(File(File(folder, "anhaenge"), id), sealed)
    }

    /** The plain bytes: from the local (still encrypted) copy or fetched again, checked against the announced SHA-256. */
    /** The sticker shelves of this account (32c97057), sealed with the account key. */
    val stickers: StickerStore by lazy { StickerStore(File(folder, "sticker"), key) }

    /** A sticker from the shelves into the chat – its pack named, a Signal pack with its key (to take over). */
    fun sendSticker(cid: String, sid: String, changed: () -> Unit = onChange, effect: String? = null, defer: Boolean = false): JSONObject {
        lichatOnly(cid)
        val (entry, pack) = stickers.find(sid)
        entry ?: throw LiChatException("Diesen Sticker gibt es nicht mehr")
        // an own sticker keeps the effect it was made with, unless [effect] says another ("" = none)
        val chosen = if (effect == null) entry.optString("effekt").takeIf { it in STICKER_EFFECTS } else effect.takeIf { it.isNotEmpty() }
        val message = sendAttachment(cid, stickers.data(sid), "", entry.optString("mime"), "sticker", changed = changed, pack = pack, effect = chosen, defer = defer)
        stickers.used(sid)
        return message
    }

    /** 7e55bce8: a sticker somebody sent me that is not in my shelf yet. May have to fetch it: not on the main thread. */
    fun canKeepSticker(message: JSONObject): Boolean {
        val info = message.optJSONObject("anhang")?.takeIf { it.optString("art") == "sticker" && message.optString("from") !in setOf("", username) } ?: return false
        return try { !stickers.kept(openAttachment(info)) } catch (_: Exception) { false }
    }

    /** „Zu meinen Stickern“: a received sticker into my shelf – only on a tap, never by itself. */
    fun keepSticker(info: JSONObject): String = stickers.keep(openAttachment(info), pack = info.optJSONObject("paket")).also { sid ->
        info.optString("effekt").takeIf { it in STICKER_EFFECTS }?.let { stickers.setEffect(sid, it) }
    }

    /** What the core says about files, in words for the person (never a system text). */
    private fun <T> inFiles(job: () -> T): T = try { job() } catch (e: uniffi.lichat_core.DateiException.Altered) {
        throw LiChatException("Anhang beschädigt oder verändert")
    } catch (e: uniffi.lichat_core.DateiException.Storage) {
        throw LiChatException("Zu wenig Speicherplatz oder kein Zugriff auf die Datei", detail = e.reason)
    }

    /** Attachments being fetched and opened now: id → share (0…1). The bubble shows it from the first tap on. */
    val openings = java.util.concurrent.ConcurrentHashMap<String, Float>()

    fun openAttachment(info: JSONObject): ByteArray {
        val file = large.sealed(info)
        if (file.length() > ATTACHMENT_MAX + 28L) throw LiChatException("Dieser Anhang ist zu groß, um ihn hier zu zeigen")
        val sealed = file.readBytes()
        if (sha256(sealed) != info.getString("sha256")) { if (!file.name.startsWith(OUTBOX)) file.delete(); throw LiChatException(ALTERED) }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(unb64(info.getString("schluessel")), "AES"), GCMParameterSpec(128, sealed, 0, 12))
        cipher.updateAAD(ATTACHMENT_MAGIC)
        return cipher.doFinal(sealed, 12, sealed.size - 12)
    }

    /** Olaf 12.11.2026 (a 67 MB APK could not be opened), 52726d8e: the attachment through files, by the core – Android's own
     *  AES-GCM keeps everything in memory until the end. [out] is there only after the whole file proved genuine.
     *  False: it is being opened already (a second tap), or it was stopped. */
    fun openAttachmentTo(info: JSONObject, out: File, changed: () -> Unit = onChange): Boolean = openInto(info, out, changed) == Opened.Done

    enum class Opened { Done, Already, Stopped }

    fun openInto(info: JSONObject, out: File, changed: () -> Unit = onChange): Opened {
        val id = info.getString("id")
        if (openings.putIfAbsent(id, 0f) != null) return Opened.Already
        changed()
        val tmp = File(out.parentFile?.apply { mkdirs() }, out.name + ".tmp")
        val step = if (announced(info) > 50L shl 20) 0.01f else 0.03f
        try {
            val local = large.sealed(info, { share ->
                val shown = share * 0.95f                 // the rest: decrypting
                if (kotlin.math.abs(shown - (openings[id] ?: 0f)) >= step) { openings[id] = shown; changed() }
            }, { large.stopped(id) })
            openings[id] = 0.95f
            changed()
            Large.room(tmp, local.length())
            val sum = runCatching { info.getString("sha256").chunked(2).map { it.toInt(16).toByte() }.toByteArray() }.getOrElse { throw LiChatException(ALTERED) }
            try {
                val size = inFiles { uniffi.lichat_core.openFile(local.path, tmp.path, unb64(info.getString("schluessel")), sum, ATTACHMENT_MAGIC) }
                if ((info.opt("groesse") as? Number)?.let { it.toLong() != size.toLong() } == true) throw LiChatException(ALTERED)
            }
            catch (e: LiChatException) { if (e.detail == null && !local.name.startsWith(OUTBOX)) local.delete(); throw e }     // fetched anew next time
            if (!tmp.renameTo(out)) throw LiChatException("Anhang nicht gespeichert")
            return Opened.Done
        } catch (_: UploadCancelled) { return Opened.Stopped }
        finally { tmp.delete(); openings.remove(id); large.over(id); changed() }
    }

    /** A one-time picture: "eigen" (I sent it), "neu", "geoeffnet" or "abgelaufen" (14 days unopened); else null. */
    fun onceState(message: JSONObject, nowS: Long = System.currentTimeMillis() / 1000): String? {
        if (message.optJSONObject("anhang")?.optBoolean("einmal") != true) return null
        return when {
            message.has("stand") -> if (message.has("geoeffnet")) "geoeffnet" else "neu"          // a note: I am the one it is for, and it waits
            message.optString("from") == username -> "eigen"
            message.has("geoeffnet") -> "geoeffnet"
            nowS - message.optLong("at") > ONCE_DAYS * 86400L -> "abgelaufen"
            else -> "neu"
        }
    }

    /** The one-time picture's bytes – only in memory, once: then marked opened here, my other devices drop it, the sender
     *  sees „Geöffnet“, and the server deletes it when every other person has opened it. */
    fun openOnce(cid: String, mid: String): ByteArray = fetchOnce(cid, mid).also {
        try { onceOpened(cid, mid) } catch (_: LiChatException) { }          // written down, it goes out later; what is loaded is shown all the same (731254d6)
    }

    /** The bytes, not opened yet: a voice message counts as opened when it starts to play ([markOpened], [onceOpened]). */
    fun fetchOnce(cid: String, mid: String): ByteArray {
        lichatOnly(cid)
        val message = findMessage(cid, mid)
        if (message == null || onceState(message) != "neu") throw LiChatException("Das lässt sich nicht mehr öffnen")
        synchronized(lock) { if (!openingOnce.add(mid)) throw LiChatException("Das wird schon geöffnet") }
        try { return fetchOnceNow(message) } finally { synchronized(lock) { openingOnce.remove(mid) } }
    }

    /** Here at once, before the first sound. → may it be opened? Not a second time, and not if another device was quicker. */
    fun markOpened(cid: String, mid: String): Boolean = synchronized(lock) {
        val message = chats.optJSONObject(cid)?.let { findMessage(cid, mid) }
        if (message == null || onceState(message) != "neu") return false
        if (cid == NOTES) return notes.opened(mid)
        val at = System.currentTimeMillis() / 1000
        message.put("geoeffnet", at); forgetWords(message)
        amendments.note(cid, JSONObject().put("t", OPENED).put("mid", mid).put("at", at))
        save()
        true
    }

    /** Opened: said to the server, my other devices and the sender – now, or when there is a way again (Nachtraege.kt). */
    fun onceOpened(cid: String, mid: String) {
        markOpened(cid, mid)
        amend(cid)
    }

    /** My server deletes it when everybody has opened it. Without a way to it the whole note waits; whatever else it says does not matter: there it
     *  lapses after 14 days anyway. */
    internal fun openedThere(cid: String, mid: String) {
        val info = findMessage(cid, mid)?.optJSONObject("anhang") ?: return
        try { server.call("POST", fern.keptAt(info, "/gesehen"), JSONObject()) } catch (e: LiChatException) { if (e.message in UNREACHABLE) throw e }
    }

    private val openingOnce = mutableSetOf<String>()

    private fun fetchOnceNow(message: JSONObject): ByteArray {
        val info = message.getJSONObject("anhang")
        if (message.has("stand")) return openAttachment(info)
        val sealed = try { server.raw("GET", fern.keptAt(info), most = announced(info) + 28) } catch (e: LiChatException) {
            if (e.status !in setOf(404, 410)) throw e        // offline: try again later
            synchronized(lock) { message.put("geoeffnet", System.currentTimeMillis() / 1000); forgetWords(message); save() }
            throw LiChatException("Das ist nicht mehr da")
        }
        if (sha256(sealed) != info.getString("sha256")) throw LiChatException("Anhang beschädigt oder verändert")
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(unb64(info.getString("schluessel")), "AES"), GCMParameterSpec(128, sealed, 0, 12))
        cipher.updateAAD(ATTACHMENT_MAGIC)
        return cipher.doFinal(sealed, 12, sealed.size - 12)
    }

    /** The phone saw a screenshot while a one-time picture was open: a fixed line for everyone in the chat. */
    fun reportScreenshot(cid: String, mid: String) {
        if (cid == NOTES) return          // nobody else to tell
        synchronized(lock) {
            amendments.note(cid, JSONObject().put("t", "bildschirmfoto").put("mid", mid).put("at", System.currentTimeMillis() / 1000))
            system(chat(cid), "Du hast ein Bildschirmfoto von einem Foto gemacht, das man nur einmal ansehen kann."); save()
        }
        amend(cid)
    }

    fun media(cid: String): Media {
        val photos = mutableListOf<JSONObject>(); val links = mutableListOf<Pair<String, JSONObject>>()
        val documents = mutableListOf<JSONObject>(); val voice = mutableListOf<JSONObject>()
        val list = chat(cid).getJSONArray("messages")
        for (k in list.length() - 1 downTo 0) {
            val m = list.getJSONObject(k)
            if (m.optBoolean("system") || m.optBoolean("zurueckgerufen") || m.optBoolean("geloescht")) continue
            val info = m.optJSONObject("anhang")
            if (info != null) {
                if (info.optBoolean("einmal")) continue
                when (info.optString("art")) { "bild", "video" -> photos.add(m); "sprache" -> voice.add(m); else -> documents.add(m) }
            } else findLinks(m.optString("text")).filter { it.target.startsWith("http://") || it.target.startsWith("https://") }.forEach { links.add(it.target to m) }
        }
        return Media(photos, links, documents, voice)
    }

    // ------------------------------------------------------------------------------------------ profile pictures

    /** What people see (Olaf 09.10.): „Vorname Nachname“ when that person told us end-to-end, else the user name. */
    fun display(user: String): String {
        if (isFediId(user)) return user.removePrefix("fedi:")            // the whole address: their name can be the same as somebody's in LiChat
        val name = if (user == username) profiles.optJSONObject("name") else profiles.optJSONObject("names")?.optJSONObject(user)
        return listOfNotNull(name?.optString("vorname"), name?.optString("nachname")).filter { it.isNotBlank() }.joinToString(" ").ifBlank { user }
    }

    /** My first and last name – capitals, spaces, umlauts – sent end-to-end into every conversation. */
    fun setName(first: String, last: String) {
        val name = JSONObject().put("vorname", first.trim().take(40)).put("nachname", last.trim().take(40))
        val sends = mutableListOf<Pair<List<String>, ByteArray>>()
        synchronized(lock) {
            profiles.put("name", name)
            for (cid in chats.keys()) {
                if (cid == NOTES || chat(cid).optString("removed").isNotEmpty()) continue
                if (underway(cid) != null || lists.guarded(cid) || !behind.known(cid)) { oweMine(cid); continue }      // a change of the group comes first, or what the person has to decide
                sends.add(targets(cid) to encrypted(cid, JSONObject(name.toString()).put("t", "name")))
            }
            save()
        }
        sends.filter { it.first.isNotEmpty() }.forEach { (targets, packet) -> post(targets, byteArrayOf(MLS) + packet) }
        try { owedPictures() } catch (_: LiChatException) { }          // the others stay owed
    }

    fun picture(user: String): ByteArray? {
        val own = contactPictures.opt(user) as? String
        val value = own?.takeIf { it.isNotEmpty() } ?: if (user == username) profiles.opt("me") else profiles.getJSONObject("people").opt(user)
        return (value as? String)?.takeIf { it.isNotEmpty() }?.let { unb64(it) }
    }

    private val contactPictures: JSONObject get() = profiles.optJSONObject("kontaktbilder") ?: JSONObject().also { profiles.put("kontaktbilder", it) }

    fun hasContactPicture(user: String): Boolean = (contactPictures.opt(user) as? String)?.isNotEmpty() == true

    /** A picture of someone only for me, like Apple Contacts (Olaf 8534fe11): it follows on my devices (their own group),
     *  the person learns nothing. [jpeg] already prepared (Pictures.prepare); null: their shared picture again („Zurücksetzen“). */
    fun setContactPicture(user: String, jpeg: ByteArray?) {
        val value = jpeg?.let { b64(it) }
        synchronized(lock) { if (value != null) contactPictures.put(user, value) else contactPictures.remove(user); save() }
        tellOwnDevices(JSONObject().put("t", "kontaktbild").put("name", user).put("bild", value ?: JSONObject.NULL))
    }

    /** My picture (already square, 512 px, JPEG without EXIF – Pictures.prepare), sent end-to-end into every chat. */
    fun setPicture(jpeg: ByteArray?) {
        val value = jpeg?.let { b64(it) } ?: ""
        val sends = mutableListOf<Pair<List<String>, ByteArray>>()
        synchronized(lock) {
            profiles.put("me", if (value.isEmpty()) JSONObject.NULL else value)
            for (cid in chats.keys()) {
                if (cid == NOTES || chat(cid).optString("removed").isNotEmpty()) continue
                if (underway(cid) != null || lists.guarded(cid) || !behind.known(cid)) { oweMine(cid, value.isEmpty()); continue }      // a change of the group comes first, or what the person has to decide
                sends.add(targets(cid) to encrypted(cid, JSONObject().put("t", "profile").put("bild", value)))
            }
            save()
        }
        sends.filter { it.first.isNotEmpty() }.forEach { (targets, packet) -> post(targets, byteArrayOf(MLS) + packet) }
        try { owedPictures() } catch (_: LiChatException) { }          // the others stay owed
    }

    // ------------------------------------------------------------------------------------------ mailbox

    /** Fetches the mailbox, decrypts, keeps – and only then acknowledges. [waitS]: the server answers as soon as something
     *  arrives (the standing connection, no push service). Only one fetch at a time – the service's loop. */
    /** After the move out of account.json: a new token, the old one void – copies of the old account.json fetch nothing
     *  any more. Offline or an older server: tried again at the next fetch. */
    private fun renewTokenIfDue() {
        if (tokenSettled) return
        val file = File(folder, "token.bin")
        val stored = runCatching { JSONObject(String(unseal(key, TOKEN_MAGIC, file.readBytes()))) }.getOrNull() ?: return
        if (!stored.optBoolean("erneuern")) { tokenSettled = true; return }
        val fresh = runCatching { server.call("POST", "/v1/devices/me/token", JSONObject()).getString("token") }.getOrNull() ?: return
        synchronized(lock) { writePrivate(file, seal(key, TOKEN_MAGIC, JSONObject().put("token", fresh).toString().toByteArray())) }
        server.token = fresh
        tokenSettled = true
    }

    @Volatile private var tokenSettled = false

    /** Fetches the mailbox, a history in front of what comes behind it, then what the packets left to do. */
    /** [first] gets the news before everything that is still to do with other servers: that may take long. What comes after it is returned. */
    fun fetch(waitS: Int = 0, first: ((List<News>) -> Unit)? = null): List<News> {
        // something to tell already: no waiting
        var (news, more) = try { fetchPackets(if (synchronized(lock) { aside.isEmpty() }) waitS else 0) } catch (e: Exception) { upToDate = 0; throw e }
        upToDate = System.currentTimeMillis()
        purgeDue()
        behind.fetched()
        news = news + historyDue()
        while (more) {             // stopped at a history: it stands in front of what comes behind it
            val part = try { fetchPackets(0) } catch (e: LiChatException) { break }   // the rest waits at the server
            more = part.second
            news = news + part.first + historyDue()
        }
        if (first != null) { val now = synchronized(lock) { (news + aside).also { aside.clear() } }; news = emptyList(); if (now.isNotEmpty()) first(now) }
        followUps()
        return synchronized(lock) { (news + aside).also { aside.clear() } }
    }

    /** Before the first message after a break (a9694da5): meanwhile someone may have come in or linked a device, and what is
     *  written for the old round never reaches them. Only where a standing connection tells the news afterwards. */
    internal fun catchUp() = catchUpFirst()
    /** [now]: however short the break was (Nachtraege.kt). */
    internal fun catchUpFirst(now: Boolean = false) {
        val back = standing
        if (!now && !behind.stale() && (back == null || kotlin.math.abs(System.currentTimeMillis() - upToDate) < FRESH_MS) || busy()) return
        val news = fetch()
        synchronized(lock) { aside.addAll(0, news) }
        back?.invoke()
    }

    /** What the packets left to do: new key packages, taking out who left, „zugestellt“, my picture. Each on its own – one
     *  that fails stays owed for the next fetch and never costs the news. */
    private fun followUps() = behind.byItself {
        for (step in listOf(backups::keepOn, phone::answer, ::keepSoundKeys, ::owedChanges, own::keepLinking, own::keep, ::owedAhead, ::owedRosters, lists::owedNumbers, backups::owedReturns, ::owedPackages, ::checkSupply, ::owedRemovals, ::sendOut, ::owedReceipts, ::owedReads, ::owedPictures, lists::keep, ::keepOwnDevices, ::owedHistory, ::keepOwnState, notes::keep, addresses::keep, roles::keep, vanishing::keep, fern::keep, links::keep, status::keep, fedi::keep, again::ask, again::give))
            try { step() } catch (_: Exception) { }
    }

    private var owePackages = 0
    private var oweWhole = 0        // of these: those with the whole address

    private fun owedPackages() {
        val far = oweWhole
        if (far > 0) {
            val packages = synchronized(lock) { device.keyPackagesForOthers(far.toUInt()).also { save() } }
            server.call("POST", "/v1/key-packages", JSONObject().put("key_packages", JSONArray(packages.map { b64(it) })).put("ganz", true))
            oweWhole -= far; owePackages -= far
        }
        val count = owePackages
        if (count == 0) return
        val packages = synchronized(lock) { device.keyPackages(count.toUInt()).also { save() } }
        server.call("POST", "/v1/key-packages", JSONObject().put("key_packages", JSONArray(packages.map { b64(it) })))
        owePackages -= count
    }

    internal var supplyAsked = 0L

    /** Once a day: is there still a supply? A server set back to an older copy starts without one, and what is used up is replaced only
     *  one for one. */
    private fun checkSupply() {
        if (System.currentTimeMillis() - supplyAsked < 24 * 3600_000L) return
        val there = try { server.call("GET", "/v1/key-packages") } catch (e: LiChatException) { if (refused(e)) JSONObject() else throw e }
        for (whole in listOf(false, true)) {
            if (whole && !(fern.connected && profiles.optString("vorrat_ganz") == addresses.home)) continue
            val left = there.opt(if (whole) "ganz" else "da") as? Int ?: continue
            if (left < 0 || left >= SUPPLY / 2) continue
            val count = (SUPPLY - left).toUInt()
            val packages = synchronized(lock) { (if (whole) device.keyPackagesForOthers(count) else device.keyPackages(count)).also { save() } }
            server.call("POST", "/v1/key-packages", JSONObject().put("key_packages", JSONArray(packages.map { b64(it) })).put("ganz", whole))
        }
        supplyAsked = System.currentTimeMillis()
    }

    /** Who said goodbye and is still in the MLS group (under the lock). */
    private fun leaving(cid: String): Set<String> = strings(chat(cid).optJSONArray("gegangen")).toSet()
    private fun stillLeaving(cid: String) {
        val names = leaving(cid).ifEmpty { return } intersect roles.inside(cid)
        if (names.isEmpty()) chat(cid).remove("gegangen") else chat(cid).put("gegangen", JSONArray(names.sorted()))
        chat(cid).optJSONObject("abschiede")?.let { said -> (said.keys().asSequence().toList() - names).forEach { said.remove(it) }; if (said.length() == 0) chat(cid).remove("abschiede") }
    }

    /** The first of those still here takes out who left – looked at anew each time: several may go at once, that first one too. */
    private fun owedRemovals() {
        for (cid in synchronized(lock) { chats.keys().asSequence().toList() }) {
            val names = synchronized(lock) { leaving(cid) }
            if (names.isEmpty()) continue
            if (synchronized(lock) { chat(cid).optString("removed").isEmpty() } && roles.of(cid) != null) { roles.takeOut(cid, names); continue }
            val first = synchronized(lock) {
                val across = fern.isFar(cid)              // the same for everybody
                chat(cid).getJSONObject("roster").keys().asSequence().minByOrNull { if (across) fern.wholeName(it) else it }
            }
            if (first != username || synchronized(lock) { chat(cid).optString("removed").isNotEmpty() || turnOf(cid) == null }) continue
            val left = names.sorted().flatMap { fern.devicesOf(it) }        // they get the commit too (and forget the group)
            try {
                change(cid) {
                    val still = names.filter { it in members(cid) }.sorted()
                    if (still.isEmpty()) null else {
                        val rest = (targets(cid) + left).toSortedSet().toList()
                        val roster = rosterCopy(cid)
                        still.forEach { roster.remove(it) }
                        Plan(device.removeMembers(cid.unhex(), still), rest, roster)
                    }
                }
            } catch (e: LiChatException) { if (refused(e) || !fern.isFar(cid)) throw e }       // another server out of reach holds up nothing here
        }
    }

    /** Kept until it is out. Under the lock. */
    private fun owe(to: List<String>, blobs: List<String>) {
        val out = profiles.optJSONArray("ausstehend") ?: JSONArray().also { profiles.put("ausstehend", it) }
        for (blob in blobs) out.put(JSONObject().put("to", JSONArray(to)).put("blob", blob))
    }

    private fun sendOut() = sendOut("")
    /** What has to get out, in its order: sent by two at once, everyone would get it twice. [mine]: this one refused is an error. */
    private fun sendOut(mine: String): Unit = synchronized(changing) {
        while (true) {
            val item = synchronized(lock) { profiles.optJSONArray("ausstehend")?.optJSONObject(0) } ?: break
            var no: LiChatException? = null
            try { fern.post(strings(item.getJSONArray("to")), item.getString("blob"), kind = Kind.Must) } catch (e: LiChatException) { if (!refused(e)) throw e; no = e }
            synchronized(lock) { profiles.optJSONArray("ausstehend")?.let { if (it.opt(0) === item) it.remove(0); if (it.length() == 0) profiles.remove("ausstehend_was") }; save() }
            if (no != null && item.getString("blob") == mine) throw no
        }
    }

    private fun owedChanges() {
        for (cid in synchronized(lock) { profiles.optJSONObject("aenderungen")?.keys()?.asSequence()?.toList().orEmpty() })
            synchronized(changing) { settle(cid) }
    }

    private fun owedRosters() {
        val bare = synchronized(lock) { chats.keys().asSequence().filter {
            chat(it).getJSONObject("roster").length() == 0 && chat(it).optString("removed").isEmpty() }.toSet() }
        // Across servers also: somebody whose key had not come yet when the list was made.
        val gaps = synchronized(lock) { visibleChats().filter { it !in bare && addresses.open(it) && fern.isFar(it) &&
            chat(it).getJSONObject("roster").keys().asSequence().toSet() != members(it).toSet() - leaving(it) } }
        for (cid in synchronized(lock) { oweRoster.toSet() } + gaps + (bare intersect bareRosters)) {   // the list has not come by the next time either
            synchronized(lock) { oweRoster.remove(cid) }
            if (synchronized(lock) { turnOf(cid) } != null) completeRoster(cid, bare = true)
        }
        bareRosters = bare
    }

    private fun owedReceipts() {
        // „zugestellt“ for what just arrived (always on – only „gelesen“ can be switched off).
        for ((cid, mids) in owed("zugestellt_offen")) {
            if (lists.held(cid) != null) continue        // told once the person has decided
            if (chats.has(cid) && fern.shut(cid)) continue        // one for all of them, once there is room
            if (chats.has(cid)) try { receipt(cid, "zugestellt", mids) } catch (_: NotYet) { continue } catch (e: LiChatException) { if (!refused(e)) throw e }
            paid("zugestellt_offen", cid, mids)
        }
    }

    private fun owedReads() { for (cid in owed("gelesen_offen").keys) sayRead(cid) }

    private fun sayRead(cid: String) {
        if (synchronized(lock) { own.returning }) return          // stays owed
        val mids = owed("gelesen_offen")[cid] ?: return
        if (chats.has(cid) && fern.shut(cid)) return              // one for all of them, once there is room
        if (chats.has(cid) && receiptsFor(cid) && !lists.guarded(cid))          // switched off meanwhile: nothing goes out any more
            try { receipt(cid, "gelesen", mids) } catch (_: NotYet) { return } catch (e: LiChatException) { if (!refused(e)) throw e }
        paid("gelesen_offen", cid, mids)
    }

    private fun owedPictures() {
        for ((cid, gone) in synchronized(lock) { profiles.optJSONObject("bild_offen")?.let { all -> all.keys().asSequence().map { it to all.optBoolean(it) }.toList() }.orEmpty() }) {
            if (!chats.has(cid)) { synchronized(lock) { profiles.optJSONObject("bild_offen")?.remove(cid) }; continue }
            if (lists.held(cid) != null) continue
            val notes = synchronized(lock) {
                listOfNotNull((profiles.opt("me") as? String).orEmpty().takeIf { it.isNotEmpty() || gone }?.let { JSONObject().put("t", "profile").put("bild", it) },
                    profiles.optJSONObject("name")?.let { JSONObject(it.toString()).put("t", "name") })
            }
            try { behind.byItself { notes.forEach { groupMessage(cid, it, null) } } } catch (_: NotYet) { continue } catch (e: LiChatException) {
                if (!refused(e) && chat(cid).optString("removed").isEmpty()) throw e
            }
            synchronized(lock) { profiles.optJSONObject("bild_offen")?.remove(cid); save() }
        }
    }

    /** One round at the mailbox → (news, whether packets are left behind a history that has to come first). */
    private fun fetchPackets(waitS: Int): Pair<List<News>, Boolean> {
        renewTokenIfDue()
        // No more room for what has to wait until this device is linked: it stays at the server, nothing of it is lost.
        if (synchronized(lock) { own.full() }) { settleOwn(); if (synchronized(lock) { own.full() }) { crowded = 60; return emptyList<News>() to false } }
        val path = if (waitS > 0) "/v1/messages?warten=$waitS&pause=1" + (if (links.any) "&beitritte=${links.mark.orEmpty()}" else "") + (if (fern.connected) "&anfragen=${requests.mark.orEmpty()}" else "") else "/v1/messages"     // who asked since the last answer is not waited for
        val before = synchronized(emptying) { emptied }
        fun waiting(answer: JSONObject): JSONArray { requests.mark = answer.opt("anfragen") as? String; links.mark = answer.opt("beitritte") as? String; status.heardTime(answer.opt("zeit")); return ordered(answer.getJSONArray("messages")) }
        val first = waiting(server.call("GET", path, timeoutS = TIMEOUT_S + waitS).also { if (waitS > 0) crowded = (it.opt("pause") as? Number)?.toInt()?.coerceIn(1, 60) ?: 0 })
        // Another one worked through it meanwhile: once more, so that nothing is read twice.
        return synchronized(emptying) {
            workThrough(if (emptied == before) first else waiting(server.call("GET", "/v1/messages"))).also { emptied++ }
        }
    }

    /** The mailbox, what was written earlier in a conversation first (Frueh.kt). */
    internal fun ordered(items: JSONArray): JSONArray {
        val all = (0 until items.length()).map { items.get(it) }
        val order = inRounds(all.map { item ->
            runCatching {
                val blob = if ((item as JSONObject).isNull("art")) unb64(item.getString("blob")) else ByteArray(0)
                when (blob.firstOrNull()) {
                    MLS -> about(blob.copyOfRange(1, blob.size)).let { Lies.Packet(it.conversation.hex(), it.epoch, it.change) }
                    WELCOME -> Lies.Wall
                    else -> Lies.Other
                }
            }.getOrDefault(Lies.Wall)
        })
        return JSONArray(order.map { all[it] })
    }

    /** When the packet being read reached my server; 0: not known. */
    private var arrived = 0.0

    /** Which of the groups under my name are really mine, before the next packet is read. */
    internal fun settleOwn() = own.settle { cid -> asOne { aside.addAll(earlyOnes(cid)); aside.addAll(laidAside(cid)) } }

    /** What my other devices said before it was clear that they are mine ([OwnDevices.setAside]). Under the lock. */
    private fun laidAside(cid: String): List<News> = own.takeAside(cid).flatMap { e ->
        val before = arrived
        runCatching { arrived = e.optDouble("um"); ownWord(cid, username, unb64(e.getString("von")), e.getJSONObject("wort")) }.getOrDefault(emptyList()).also { arrived = before }
    }

    private fun workThrough(waiting: JSONArray): Pair<List<News>, Boolean> {
        val news = mutableListOf<News>()
        val done = JSONArray()
        var joined = 0
        var more = false
        settleOwn()          // left from before: there was no connection
        var due: String? = null; var behind: Got.Ahead? = null; var ahead: JSONObject? = null
        synchronized(lock) { asOne {
            val handled = profiles.optJSONArray("erledigt")?.let { a -> (0 until a.length()).map { a.optString(it) }.toSet() } ?: emptySet()
            val owed = profiles.has("verlauf_offen")      // one the server could not give before holds up nothing
            val marks = JSONArray()           // by content: the server starts its numbers over once the mailbox was empty
            for (i in 0 until waiting.length()) {
                val item = waiting.getJSONObject(i)
                val mark = sha256(item.optString("blob").toByteArray()).take(32)
                marks.put(mark)
                if (mark in handled) { done.put(item.getLong("id")); continue }     // kept already, only the acknowledgement got lost
                if (own.full()) { marks.remove(marks.length() - 1); break }
                val blob = runCatching { unb64(item.getString("blob")) }.getOrDefault(ByteArray(0))
                if (item.has("art") && !item.isNull("art")) {          // set by my server alone; such an entry is never read as LiChat, nor the other way round
                    if (item.opt("art") == "fediverse") news.addAll(fedi.packet(blob).map { it.copy(received = item.optDouble("received")) })
                    done.put(item.getLong("id"))
                    continue
                }
                val received = item.optDouble("received")
                try {
                    when (blob.firstOrNull()) {
                        WELCOME -> {
                            val cid = device.join(blob.copyOfRange(1, blob.size)).hex()
                            if (chats.has(cid)) {          // taken in again: the same conversation, readable from here on
                                val out = chat(cid).remove("removed") != null
                                if (chat(cid).remove("wartet") != null) emptied(chat(cid))          // who is in it now, they say
                                if (chat(cid).getJSONObject("roster").length() == 0) chat(cid).put("ordnung_offen", b64(device.inviter()))       // came with the history
                                val by = device.inviter().let { key -> device.identities(cid.unhex()).firstOrNull { it.key.contentEquals(key) }?.user }
                                // after a time outside it may have other administrators: said, since nobody saw it happen here
                                val rule = if (out) roles.of(cid)?.admins?.joinToString(", ") { if (it == username) "du" else display(it) }?.let { " Verwalter: $it." }.orEmpty() else ""
                                val text = (if (by == null || by == username) "Du bist wieder im Gespräch – neue Nachrichten sind ab hier lesbar." else "${display(by)} $TAKEN_IN_AGAIN") + rule
                                system(chat(cid), text)
                                news.add(News(cid, News.Kind.System, text = text, received = received))
                            } else {
                                chats.put(cid, newChat().put("ordnung_offen", b64(device.inviter())))          // Elsewhere.takeOrder
                                joined++
                                backups.waitedFor(cid)
                                news.add(News(cid, News.Kind.Joined, received = received))
                            }
                            lists.came(cid, emptySet())
                            own.came(cid, emptySet(), device.inviter())
                            if (!own.open(cid)) news.addAll(earlyOnes(cid))          // else once it is settled
                        }
                        MLS -> when (val got = try { arrived = received.takeIf { !it.isNaN() } ?: 0.0; receivePacket(blob, mark, received) } finally { arrived = 0.0 }) {
                            is Got.News -> news.addAll(got.news.map { it.copy(received = received) })
                            is Got.Ahead -> behind = got
                        }
                        RETURN -> backups.heardReturn(blob.copyOfRange(1, blob.size))
                        else -> news.add(News(null, News.Kind.Problem, text = "unbekanntes Paket"))
                    }
                } catch (e: Exception) {
                    // Replayed, forged or from an epoch long gone: the core refused it. Or a wrong type inside (5ba0ae61) –
                    // whatever one packet does, the mailbox goes on: noted, acknowledged, never tried again. Not swallowed (Michelle 09.10.): its
                    // conversation shows a grey line, so nobody believes a message never came.
                    val cid = if (blob.firstOrNull() == MLS) runCatching { conversationOf(blob.copyOfRange(1, blob.size)).hex() }.getOrNull() else null
                    val kept = if (blob.firstOrNull() == WELCOME && e is CoreException.NotAllowed) device.notFollowed().hex().takeIf(chats::has) else null
                    if (kept != null) {
                        val text = "${display((e as CoreException.NotAllowed).by)} $NOT_FOLLOWED"
                        system(chat(kept), text)
                        news.add(News(kept, News.Kind.System, text = text, received = received))
                    } else if (cid != null && chats.has(cid)) { if (chat(cid).optBoolean("intern")) notes.lost(); if (!saidAlready(cid)) {
                        system(chat(cid), UNREADABLE); if (!known(blob)) again.unread(cid, blob)
                        news.add(News(cid, News.Kind.System, text = UNREADABLE, received = received))
                    } } else news.add(News(null, News.Kind.Problem, text = "Paket verworfen"))
                }
                if (behind == null && blob.firstOrNull() == MLS && profiles.has("voraus")) runCatching { conversationOf(blob.copyOfRange(1, blob.size)).hex() }.getOrNull()?.let { if (reached(it, 0uL)) due = it }          // a change came by mail; the next packet may be of the same round
                if (behind != null) { ahead = item; marks.remove(marks.length() - 1); break }      // it stays at the server until I am there
                done.put(item.getLong("id"))
                if ((lists.doubtful || !owed && profiles.has("verlauf_offen")) && i < waiting.length() - 1) { more = true; break }
            }
            if (done.length() == 0 && behind == null) return news to false
            if (done.length() > 0) {
                profiles.put("erledigt", marks)
                save()
            }
        } }
        owePackages += joined
        oweWhole += news.count { it.kind == News.Kind.Joined && it.chat?.let { cid -> fern.isFar(cid) } == true }
        lists.settleDoubts()          // who came in, before the next packet is read
        due?.let { readReached(it, 0uL) }
        if (done.length() > 0) try { server.call("POST", "/v1/messages/ack", JSONObject().put("ids", done)) }
        catch (e: LiChatException) { return news to false }       // they come once more and are only acknowledged then
        behind?.let { (cid, epoch) ->
            try {
                if (System.currentTimeMillis() - aheadTried < AHEAD_MS) throw LiChatException("gerade nicht erreichbar")          // asked a moment ago
                catchUp(cid, strict = true, to = epoch); aheadTried = 0; more = true
            } catch (e: LiChatException) {
                triedAhead.clear()
                // It waits on the phone, everything after it goes on. Left at the server, every waiting fetch would come back at once.
                ahead?.let { item -> keepAhead(cid, item); more = true; try { server.call("POST", "/v1/messages/ack", JSONObject().put("ids", JSONArray().put(item.getLong("id")))) } catch (_: LiChatException) { more = false } }
            }
        }
        return news to more
    }

    private var aheadTried = 0L
    private fun ahead(): List<JSONObject> = profiles.optJSONArray("voraus")?.let { a -> (0 until a.length()).map { a.getJSONObject(it) } }.orEmpty()

    /** Written after a change this device cannot get just now – or, not [tried], has not asked for yet: then nothing waits a minute for it. */
    private fun keepAhead(cid: String, item: JSONObject, tried: Boolean = true) = synchronized(lock) {
        val blob = item.getString("blob"); val mark = sha256(blob.toByteArray()).take(32)
        val all = ahead(); val here = all.filter { it.optString("chat") == cid }; fun size(of: List<JSONObject>) = of.sumOf { it.optString("blob").length } + blob.length
        if (here.size < AHEAD_COUNT && size(here) <= AHEAD_CHAT && size(all) <= AHEAD_ALL)
            profiles.put("voraus", JSONArray(all + JSONObject().put("chat", cid).put("blob", blob).put("at", item.optDouble("received", 0.0)).put("seit", System.currentTimeMillis() / 1000)))
        else if (chat(cid).getJSONArray("messages").let { m -> m.optJSONObject(m.length() - 1)?.optString("text") != UNREADABLE }) { system(chat(cid), UNREADABLE); aside.add(News(cid, News.Kind.System, text = UNREADABLE)) }
        profiles.put("erledigt", (profiles.optJSONArray("erledigt") ?: JSONArray()).put(mark))
        if (tried) aheadTried = System.currentTimeMillis()
        save()
    }

    /** What had to wait for a change is read once it is there, in its order; after two weeks the conversation says that something is missing. */
    private fun owedAhead() {
        if (System.currentTimeMillis() - aheadTried < AHEAD_MS) return
        for (cid in synchronized(lock) { ahead().map { it.optString("chat") }.distinct() }) {
            val there = synchronized(lock) { chats.has(cid) && turnOf(cid) != null }
            val far = synchronized(lock) { ahead().filter { it.optString("chat") == cid }.maxOfOrNull(::roundOf) } ?: continue
            try { if (there) catchUp(cid, strict = true, to = far) } catch (_: LiChatException) { aheadTried = System.currentTimeMillis() }
            readReached(cid, ULong.MAX_VALUE)
            synchronized(lock) {
                // yet another change is missing: my server has forgotten these packets, so they wait here on
                val mine = ahead().filter { it.optString("chat") == cid }; if (mine.isEmpty()) return@synchronized
                aheadTried = System.currentTimeMillis()
                val lost = mine.filter { it.optLong("seit") < System.currentTimeMillis() / 1000 - 14 * 86400 }; if (lost.isEmpty()) return@synchronized
                keptAhead(ahead().filter { one -> lost.none { it === one } }); missed(cid); save()
            }
        }
    }

    /** Under [lock], after every single change: what waited for this round is read before the next one – the core keeps the keys of three rounds
     *  only. Asks nobody; what is from a later round waits on. A change among it leads to the next round: only below [until], never past a packet
     *  that is to be read there, and after the messages of its own round. → whether the lists of who came in have to be asked first: until then a
     *  new device counts as a stranger, and what a stranger writes is not shown. */
    private fun reached(cid: String, until: ULong): Boolean = if (!profiles.has("voraus")) false else asOne { readWaiting(cid, until) }
    private fun readWaiting(cid: String, until: ULong): Boolean {
        while (true) {
            val here = turnOf(cid)
            val (changes, messages) = ahead().filter { it.optString("chat") == cid && (here == null || roundOf(it) <= here.epoch) }.partition { fern.aboutPacket(it.optString("blob")).second }
            val mine = messages.ifEmpty { changes.filter { here == null || here.epoch < until || roundOf(it) < here.epoch }.take(1) }
            if (mine.isEmpty()) return false
            if (lists.doubtful) return true
            keptAhead(ahead().filter { one -> mine.none { it === one } })
            var lost = false; val before = arrived; val unread = mutableListOf<ByteArray>()
            for (one in mine) { val at = one.optDouble("at")
                try { arrived = at; when (val got = receivePacket(unb64(one.getString("blob")), at = at, late = true)) { is Got.News -> aside.addAll(got.news.map { it.copy(received = at) }); is Got.Ahead -> lost = true }
                } catch (_: Exception) { lost = true; unb64(one.getString("blob")).let { if (!known(it)) unread.add(it) } } finally { arrived = before } }
            if (lost && here != null && chats.has(cid)) { missed(cid); unread.forEach { again.unread(cid, it) } }
            save()
        }
    }
    /** Never under [lock]. */
    private fun readReached(cid: String, until: ULong) { do lists.settleDoubts() while (synchronized(lock) { reached(cid, until) }) }
    private fun keptAhead(all: List<JSONObject>) { if (all.isEmpty()) profiles.remove("voraus") else profiles.put("voraus", JSONArray(all)) }
    private fun missed(cid: String) { if (chat(cid).optBoolean("intern")) notes.lost(); system(chat(cid), UNREADABLE); aside.add(News(cid, News.Kind.System, text = UNREADABLE)) }
    private fun roundOf(kept: JSONObject): ULong = runCatching { unb64(kept.getString("blob")).let { about(it.copyOfRange(1, it.size)).epoch } }.getOrDefault(0uL)

    /** The core did not take over a change (lib.rs, Rejected): another name for the member [by], or "" from outside; or [roles] do not allow it. One line; the
     *  device goes on without it, that member's cannot be read here any more. */
    private fun notTaken(cid: String, by: String, blob: ByteArray, received: Double, roles: Boolean = false): News {
        know(blob)                // it comes by mail and from the server's list
        val text = if (by.isEmpty()) FROM_OUTSIDE
            else "${display(by)} wollte ${if (roles) "etwas ändern, das hier nur die Verwalter dürfen" else "hier einen anderen Namen annehmen"}. LiChat hat das nicht übernommen. Weitere Nachrichten von diesem Gerät sind hier nicht lesbar."
        if (by.isNotEmpty()) chat(cid).put("abgelehnt", JSONObject().put("von", by).put("zeile", System.currentTimeMillis() / 1000))
        system(chat(cid), text)
        return News(cid, News.Kind.System, text = text, received = received)
    }

    /** notTaken() has said why; every receipt of that device would be another line. */
    private fun saidAlready(cid: String): Boolean {
        val refused = chat(cid).optJSONObject("abgelehnt")?.takeIf { it.optString("von") in members(cid) } ?: return false
        val now = System.currentTimeMillis() / 1000
        if (now - refused.optLong("zeile") < 3600) return true
        refused.put("zeile", now)
        return false
    }

    private sealed class Got {
        class News(val news: List<io.github.veritasx1.lichat.core.News>) : Got()
        /** From an epoch this device has not reached: the change in between is on the server's list. */
        data class Ahead(val cid: String, val epoch: ULong) : Got()
    }

    /** [late]: my server does not have it any more, so whoever gives it here keeps it when a change is still missing ([Got.Ahead]). */
    private fun receivePacket(blob: ByteArray, mark: String = "", at: Double = 0.0, late: Boolean = false): Got {
        if (known(blob)) return Got.News(emptyList())
        val body = blob.copyOfRange(1, blob.size)
        val before = runCatching { lists.inside(conversationOf(body).hex()) }.getOrDefault(emptySet())
        val rolesBefore = runCatching { roles.of(conversationOf(body).hex()) }.getOrNull()
        conversationOf(body).hex().let { if (own.open(it)) { tooEarly(it, blob); return Got.News(emptyList()) } }          // read once it is clear whose group it is
        val received = try { device.receive(body) } catch (e: CoreException.Rejected) {
            return Got.News(listOf(notTaken(conversationOf(body).hex(), e.by, blob, at)))
        } catch (e: CoreException.NotAllowed) {
            return Got.News(listOf(notTaken(conversationOf(body).hex(), e.by, blob, at, roles = true)))
        } catch (e: Exception) {
            val what = about(body)
            val cid = what.conversation.hex()
            val here = turnOf(cid)
            if (here == null) {
                // Someone wrote before the invitation got here (whoever sent it was cut off): read once it does.
                tooEarly(cid, blob)
                return Got.News(emptyList())
            }
            if (what.epoch > here.epoch && (late || mark.isNotEmpty() && triedAhead.add(mark))) return Got.Ahead(cid, what.epoch)
            throw e
        }
        know(blob)
        val what = about(body); val place = what.conversation.hex()
        val missing = (received as? Incoming.Message)?.let { again.answers(place, it.payload) }; val had = chats.optJSONObject(place)?.optJSONArray("messages")?.length() ?: 0
        val news = try { take(received, 0.0, what.epoch.toLong(), before, rolesBefore) } finally { missing?.let { again.came(place, it, had) } }
        return Got.News(early.nowHere(what.conversation.hex(), news) { said, had ->
            val now = arrived; try { arrived = had; take(said, 0.0) } finally { arrived = now }
        })
    }

    /** What a device of mine says in my devices' own group. Under the lock. */
    private fun ownWord(cid: String, sender: String, key: ByteArray, data: JSONObject): List<News> {
        val chat = chat(cid)
        chat.put("intern", true)
        when (data.optString("t")) {
            "geraetewort" -> { own.heardWord(key, data); return emptyList() }
            "roster" -> chat.put("roster", JSONObject().put(username, data.optJSONObject("devices")?.optJSONArray(username) ?: JSONArray()))
            "adressen" -> { addresses.heard(sender, key, data); return emptyList() }
            "notiz", "notizen", "notizen_bitte", "notiz_anhang", "notiz_anhang_bitte" -> return notes.heard(data)
            "stand" -> {
                val listed = strings(data.optJSONObject("devices")?.optJSONArray(username))
                if ((chat.getJSONObject("roster").optJSONArray(username)?.length() ?: 0) == 0 && listed.isNotEmpty() && listed.toSet().size == device.deviceKeys(cid.unhex(), username).size)
                    chat.put("roster", JSONObject().put(username, JSONArray(listed)))          // the packet with it was lost
                heardOwnState(data, arrived); return listOf(News(null, News.Kind.Settings)) }
            "zustellung" -> { fern.heard(sender, data); return emptyList() }
            "gruppenlink" -> { links.heard(data); return listOf(News(null, News.Kind.Settings)) }
            "anfrageschluessel" -> { requests.heardKey(data); return emptyList() }
            "verlauf" -> {
                if (data.optString("fuer") != deviceId) return emptyList()
                profiles.put("verlauf_offen", JSONObject().put("id", data.optString("id")).put("schluessel", data.optString("schluessel")).put("sha256", data.optString("sha256")))
                return emptyList()        // fetch loads it before it goes on
            }
            "einstellungen" -> {
                if (data.has("lesebestaetigungen")) readUnsaid()
                for (k in ownSettings) if (data.has(k)) profiles.put(k, data.getBoolean(k))
                if (!status.wanted) profiles.remove("status_fremde")
                return listOf(News(null, News.Kind.Settings))
            }
            in STATUS_OWN -> { status.heardOwn(data, arrived); return listOf(News(null, News.Kind.Settings)) }
            in FEDI_OWN -> return fedi.heardOwn(data)
            "gespraech" -> {
                val key = data.optString("key")
                val target = chats.optJSONObject(data.optString("chat"))
                if (target != null && key == "gelesen_mid" && olderMarker(target, data.optString("value"))) return emptyList()
                if (target != null && key == "lesebestaetigungen") readUnsaid(data.optString("chat"))
                if (target != null && key in syncedChatKeys) { if (data.isNull("value")) target.remove(key) else target.put(key, data.get("value")) }
                if (target != null && key == "gelesen_mid") {
                    target.remove("gelesen_hier"); toldSoFar(target)          // whether to say so was up to the device it was read on (80fabe7c)
                    val now = System.currentTimeMillis() / 1000          // when it was read there: their time runs from then here too (f145)
                    vanishing.begin(target, data.optLong("um").takeIf { it in 1..now } ?: now)
                }   // 84732f1b: anchored anew
                return listOf(News(null, News.Kind.Settings))
            }
            "kontaktbild" -> {
                val value = data.opt("bild") as? String
                if (!value.isNullOrEmpty() && value.length <= PICTURE_MAX * 2) contactPictures.put(data.optString("name"), value)
                else contactPictures.remove(data.optString("name"))
                return listOf(News(null, News.Kind.Settings))
            }
            "blockiert" -> {
                if (data.optBoolean("an")) blocked.put(data.optString("name"), System.currentTimeMillis() / 1000) else blocked.remove(data.optString("name"))
                if (data.optBoolean("an")) { notCompared(data.optString("name")); status.block(data.optString("name")) }
                return listOf(News(null, News.Kind.Settings))
            }
            "stumm" -> {
                chats.optJSONObject(data.optString("chat"))?.put("stumm", data.optBoolean("an"))
                return listOf(News(null, News.Kind.Settings))
            }
            "name" -> {
                val name = JSONObject().put("vorname", data.optString("vorname").take(40)).put("nachname", data.optString("nachname").take(40))
                profiles.put("name", name)
                (profiles.optJSONObject("names") ?: JSONObject().also { profiles.put("names", it) }).put(sender, JSONObject(name.toString()))
                return listOf(News(null, News.Kind.Settings))
            }
            "profile" -> {
                profiles.put("me", data.optString("bild").ifEmpty { null } ?: JSONObject.NULL)
                return listOf(News(null, News.Kind.Settings))
            }
        }
        return emptyList()
    }

    private fun tooEarly(cid: String, blob: ByteArray) {
        val now = System.currentTimeMillis() / 1000
        val early = profiles.optJSONArray("verfrueht")?.let { a -> (0 until a.length()).map { a.getJSONObject(it) } }.orEmpty()
            .filter { it.optLong("at") > now - 7 * 86400 }.takeLast(99)
        profiles.put("verfrueht", JSONArray(early + JSONObject().put("chat", cid).put("blob", b64(blob)).put("at", now)))
    }

    /** What came before the invitation into this conversation. From before my time in it: not for me, no word about it. */
    private fun earlyOnes(cid: String): List<News> {
        val early = profiles.optJSONArray("verfrueht")?.let { a -> (0 until a.length()).map { a.getJSONObject(it) } }.orEmpty()
        if (early.none { it.optString("chat") == cid }) return emptyList()
        profiles.put("verfrueht", JSONArray(early.filter { it.optString("chat") != cid }))
        return early.filter { it.optString("chat") == cid }.flatMap { e ->
            runCatching { when (val got = receivePacket(unb64(e.getString("blob")), late = true)) {
                is Got.News -> got.news
                is Got.Ahead -> { keepAhead(cid, JSONObject().put("blob", e.getString("blob")).put("received", e.optDouble("at")), tried = false); emptyList() }
            } }.getOrDefault(emptyList())
        }
    }

    /** The packet's time; one no calendar knows makes the packet invalid. */
    private fun sentAt(data: JSONObject): Long = data.optLong("at", System.currentTimeMillis() / 1000).also {
        if (it !in 0 until (1L shl 33)) throw LiChatException("Zeit außerhalb")
    }

    private fun rememberMid(cid: String, message: JSONObject, data: JSONObject) {
        val mid = data.optString("mid")
        if (Regex("[0-9a-f]{16}").matches(mid) && findMessage(cid, mid) == null) {
            message.put("mid", mid)
            // my own, written on another of my devices: no receipt to myself
            if (message.optString("from") != username) owe("zugestellt_offen", cid, listOf(mid))
        }
    }

    internal fun take(received: Incoming, at: Double, epoch: Long = Long.MAX_VALUE, before: Set<Pair<String, String>> = emptySet(), rolesBefore: GroupRoles? = null): List<News> {
        val conversation = when (received) {
            is Incoming.Message -> received.conversation
            is Incoming.Changed -> received.conversation
            is Incoming.Removed -> received.conversation
        }
        val cid = conversation.hex()
        if (!chats.has(cid)) chats.put(cid, newChat())
        val chat = chat(cid)
        when (received) {
            is Incoming.Removed -> {
                if (chat.optString("removed") == username) return emptyList()   // I left myself – the commit only confirms it
                chat.put("removed", received.by)
                return listOf(News(cid, News.Kind.Removed, from = received.by, received = at))
            }
            is Incoming.Changed -> {
                // Whoever is no longer in the group gets no more packets – and everyone reads who took whom out (31ec7628).
                val members = roles.inside(cid)
                val roster = chat.getJSONObject("roster")
                val gone = if (chat.optString("removed").isNotEmpty()) emptyList()
                    else roster.keys().asSequence().filter { it !in members }.sorted().toList()
                fern.rememberAll(chat)
                links.takenOut(cid, gone.filter { it !in leaving(cid) })
                if (gone.isNotEmpty()) whoIsIn(chat, roster.keys().asSequence().toSet() - gone.toSet())
                return gone.map { name ->
                    roster.remove(name)
                    val text = "${display(received.by)} hat ${display(name)} aus dem Gespräch entfernt."
                    system(chat, text)
                    News(cid, News.Kind.System, text = text, received = at)
                }.let { it + backups.saySwapped(cid, before) + roles.said(cid, received.by, rolesBefore).map { text -> News(cid, News.Kind.System, text = text, received = at) } }.also { own.came(cid, before, received.key); stillLeaving(cid); lists.deviceOut(cid, before, received.by); lists.came(cid, before, received.by, received.key) }
            }
            is Incoming.Message -> {
                val sender = received.sender
                if (lists.isStranger(cid, sender, received.key)) return emptyList()       // under somebody's name, but not from a device of theirs
                val told = runCatching { cleaned(JSONObject(String(received.payload))) as JSONObject }.getOrNull()?.let { fern.inward(cid, it, sender) }
                    ?: return listOf(News(cid, News.Kind.Problem, text = "unlesbare Nachricht von $sender"))
                val once = if (told.optString("t") == "text") Sprache.once(told.opt("einmal_ton")) else null
                val data = once?.let { Sprache.unpacked(told, it) } ?: told          // to be heard once: from here on an attachment like the one-time picture
                if (chat.optBoolean("intern") || data.optBoolean("intern")) {
                    // My devices' own group: only I may write in it (MLS says who sent it).
                    if (!own.speaks(cid, sender, received.key)) return if (own.setAside(cid, sender, received.key, data, arrived)) emptyList()
                        else listOf(News(cid, News.Kind.Problem, text = "fremde Nachricht in der Gerätegruppe – verworfen"))
                    return ownWord(cid, sender, received.key, data)
                }
                val kind = data.optString("t")
                if (blocked.has(sender) && kind in setOf("text", "anhang", "reaktion", "tippt", "kopplung", "anruf", "bearbeiten", "zurueckrufen", "profile", "name", "nochmal"))
                    return emptyList()     // blocked (1f800b4f): nothing from them, no receipt, no notification
                if (kind == "nochmal") { again.asked(cid, sender, received.key, data); return emptyList() }
                if (kind in STATUS_SHARED) return if (status.heard(cid, sender, data, arrived)) listOf(News(null, News.Kind.Settings)) else emptyList()
                if (kind in setOf("text", "anhang")) data.optString("mid").takeIf { it.isNotEmpty() }?.let { findMessage(cid, it) }?.let { there ->
                    if (there.optString("from") == sender) {
                        // Sent again because only the server's answer got lost (dff8b7a0): it is here – say „zugestellt“ once more.
                        if (sender != username) owe("zugestellt_offen", cid, listOf(there.optString("mid")))
                        return emptyList()
                    }
                }
                if (chat.has("geloescht") && kind in setOf("text", "anhang")) comeBack(cid)
                when (data.optString("t")) {
                    "roster" -> {
                        var devices = data.optJSONObject("devices") ?: JSONObject()
                        val told = devices.keys().asSequence().toSet()
                        val outdated = epoch < (turnOf(cid)?.epoch?.toLong() ?: 0L) || fern.isFar(cid) && (members(cid).toSet() - leaving(cid)).let { it != told && it.containsAll(told) }
                        if (outdated) {
                            // Another change came after it (5f2fec5e), or the sender does not know everybody's devices yet (another
                            // server): what still fits counts, the rest stays as it is here.
                            val still = JSONObject()
                            val mine = chat.getJSONObject("roster")
                            for (name in members(cid)) {
                                val told = devices.optJSONArray(name)?.takeIf { a -> (0 until a.length()).all { a.opt(it) is String } &&
                                    strings(a).toSet().size == device.deviceKeys(cid.unhex(), name).size }
                                (told ?: mine.optJSONArray(name))?.let { still.put(name, it) }
                            }
                            oweRoster.add(cid)
                            devices = still
                        }
                        val names = devices.keys().asSequence().toSet()
                        // Only names that really are in the MLS group may get packets.
                        if (!outdated && names - leaving(cid) != members(cid).toSet() - leaving(cid) || names.any { n -> devices.optJSONArray(n)?.let { a -> (0 until a.length()).all { a.opt(it) is String } } != true })
                            return listOf(News(cid, News.Kind.Problem, text = "Teilnehmerliste von $sender passt nicht zur Gruppe – nicht übernommen"))
                        // Per device too (da5cbfcb): as many devices per person as the MLS group has leaves for them.
                        if (!outdated) for (name in names) {
                            val count = devices.getJSONArray(name).let { a -> (0 until a.length()).map { a.getString(it) }.toSet().size }
                            if (count != device.deviceKeys(cid.unhex(), name).size)
                                return listOf(News(cid, News.Kind.Problem, text = "Geräteliste von $name passt nicht zur Gruppe – nicht übernommen"))
                        }
                        val wrong = lists.checkNumbers(cid, devices)
                        val oldRoster = chat.getJSONObject("roster")
                        val known = oldRoster.keys().asSequence().toSet()
                        val lines = fern.takeOrder(cid, sender, received.key, data.opt("ordnung")).toMutableList()
                        for (name in wrong) wrongNumbers(display(name)).let { system(chat, it); lines.add(News(cid, News.Kind.System, text = it, received = at)) }
                        if (known.isNotEmpty()) {
                            for (name in names.filter { it !in known }.sorted()) {
                                val text = if (name == username) "${display(sender)} hat dich hinzugefügt." else "${display(sender)} hat ${display(name)} hinzugefügt."
                                system(chat, text)
                                lines.add(News(cid, News.Kind.System, text = text, received = at))
                            }
                            for (name in names.filter { it in known && it != username }.sorted()) {
                                if (devices.getJSONArray(name).length() > (oldRoster.optJSONArray(name)?.length() ?: 0) && !lists.strangeUnder(cid, name)) {
                                    val text = "${display(name)} benutzt jetzt ein weiteres Gerät."
                                    system(chat, text)
                                    lines.add(News(cid, News.Kind.System, text = text, received = at))
                                }
                            }
                        } else if (profiles.has("gekoppelt") && (devices.optJSONArray(username)?.length() ?: 0) > 1 &&
                            chat.getJSONArray("messages").length() == 0) {
                            system(chat, "Ältere Nachrichten gibt es nur auf deinen anderen Geräten.")
                        }
                        whoIsIn(chat, names.toSet())
                        chat.put("roster", devices)
                        if (known.isEmpty() || roles.may(cid, Wish.Name, sender)) data.optString("title").takeIf { it.isNotEmpty() }?.let { if (!amendments.named(cid, it)) chat.put("title", it) }
                        if ((profiles.opt("me") is String || profiles.has("name")) && sender != username) oweMine(cid)
                        return lines
                    }
                    "adressen" -> { addresses.heard(sender, received.key, data); return emptyList() }
                    "zustellung" -> { fern.heard(sender, data); return emptyList() }
                    "schluessel" -> return emptyList()            // Elsewhere.inward has them
                    "geraete" -> { lists.heard(cid, sender, received.key, data); return emptyList() }
                    "titel" -> {
                        if (!roles.may(cid, Wish.Name, sender)) return emptyList()
                        val title = data.optString("titel").take(80)
                        if (amendments.stays(cid, "titel", arrived, title) || chat.optString("title") == title) return emptyList()          // mine is later, or it came twice
                        chat.put("title", title)
                        val text = if (title.isNotEmpty()) "${display(sender)} hat die Gruppe „$title“ genannt." else "${display(sender)} hat den Gruppennamen entfernt."
                        system(chat, text)
                        return listOf(News(cid, News.Kind.System, text = text, received = at))
                    }
                    "gruppenbild" -> {
                        // „bisher“: what whoever takes somebody in brings along
                        if (!roles.may(cid, Wish.Name, sender) && !(data.opt("bisher") == true && (chat.opt("bild") as? String).isNullOrEmpty())) return emptyList()
                        val picture = data.optString("bild")
                        val raw = runCatching { if (picture.isEmpty()) ByteArray(0) else unb64(picture) }.getOrDefault(byteArrayOf(0))
                        val jpeg = raw.size >= 3 && raw[0] == 0xFF.toByte() && raw[1] == 0xD8.toByte() && raw[2] == 0xFF.toByte()
                        if (raw.isNotEmpty() && (raw.size > PICTURE_MAX || !jpeg))
                            return listOf(News(cid, News.Kind.Problem, text = "Gruppenbild von $sender nicht übernommen"))
                        if (data.opt("bisher") != true && amendments.stays(cid, "gruppenbild", arrived, picture.ifEmpty { null })) return emptyList()
                        val same = ((chat.opt("bild") as? String) ?: "") == picture
                        chat.put("bild", if (picture.isEmpty()) JSONObject.NULL else picture)
                        if (same || data.opt("bisher") == true) return emptyList()
                        val text = if (picture.isNotEmpty()) "${display(sender)} hat das Gruppenbild geändert." else "${display(sender)} hat das Gruppenbild entfernt."
                        system(chat, text)
                        return listOf(News(cid, News.Kind.System, text = text, received = at))
                    }
                    "verlassen" -> {
                        if (sender == username) {          // on another device of mine: the commit of whoever takes me out only confirms it (ccc6a90d)
                            val text = outOf(username)
                            system(chat, text); chat.put("removed", username)
                            return listOf(News(cid, News.Kind.System, text = text, received = at))
                        }
                        fern.rememberAll(chat)
                        whoIsIn(chat, chat.getJSONObject("roster").keys().asSequence().toSet() - sender)
                        chat.getJSONObject("roster").remove(sender)
                        roles.unsay(cid, sender)
                        val text = "${display(sender)} hat das Gespräch verlassen."
                        system(chat, text)
                        if (sender in roles.inside(cid)) {
                            chat.put("gegangen", JSONArray((leaving(cid) + sender).sorted()))      // owedRemovals
                            roles.heard(cid, sender, data.opt("abschied"))
                        }
                        return listOf(News(cid, News.Kind.System, text = text, received = at))
                    }
                    "name" -> {
                        val first = data.optString("vorname").trim().take(40)
                        val last = data.optString("nachname").trim().take(40)
                        val names = profiles.optJSONObject("names") ?: JSONObject().also { profiles.put("names", it) }
                        if (first.isEmpty() && last.isEmpty()) names.remove(sender) else names.put(sender, JSONObject().put("vorname", first).put("nachname", last))
                        return listOf(News(cid, News.Kind.Picture, from = sender, received = at))
                    }
                    "profile" -> {
                        val picture = data.optString("bild")
                        val raw = runCatching { if (picture.isEmpty()) ByteArray(0) else unb64(picture) }.getOrDefault(byteArrayOf(0))
                        val jpeg = raw.size >= 3 && raw[0] == 0xFF.toByte() && raw[1] == 0xD8.toByte() && raw[2] == 0xFF.toByte()
                        if (raw.isNotEmpty() && (raw.size > PICTURE_MAX || !jpeg))
                            return listOf(News(cid, News.Kind.Problem, text = "Profilbild von $sender nicht übernommen"))
                        val people = profiles.getJSONObject("people")
                        if (raw.isEmpty()) people.remove(sender) else people.put(sender, picture)
                        return listOf(News(cid, News.Kind.Picture, from = sender, received = at))
                    }
                    "bearbeiten", "zurueckrufen" -> {
                        // Only the one who wrote it, only in time – on the sender's own clock (message „at“ vs. the edit's).
                        val target = findMessage(cid, data.optString("mid")) ?: return early.before(cid, received, data.optString("mid"), arrived)
                        val sentAt = data.optLong("at")
                        if (target.optString("from") != sender || target.optBoolean("zurueckgerufen")) return emptyList()
                        if (data.optString("t") == "bearbeiten") {
                            val text = data.optString("text").trim()
                            if (text == target.optString("text")) return emptyList()          // the same once more, because an answer got lost
                            if (text.isEmpty() || target.has("umfrage") || target.optString("text").isEmpty() || sentAt - target.optLong("at") > EDIT_WINDOW_S + LATE_S ||
                                (target.optJSONArray("bearbeitet")?.length() ?: 0) >= EDIT_MAX) return emptyList()
                            applyEdit(target, text, sentAt)
                        } else {
                            if (sentAt - target.optLong("at") > UNSEND_WINDOW_S + LATE_S) return emptyList()
                            applyUnsend(chat, target)
                        }
                        return listOf(News(cid, News.Kind.Edited, from = sender, received = at))
                    }
                    "einmal_geoeffnet" -> {
                        val target = (findMessage(cid, data.optString("mid")) ?: return early.before(cid, received, data.optString("mid"), arrived))
                            .takeIf { it.optJSONObject("anhang")?.optBoolean("einmal") == true } ?: return emptyList()
                        if (sender == username) {          // opened on another of my devices: gone here too
                            target.put("geoeffnet", System.currentTimeMillis() / 1000); forgetWords(target)
                            File(File(folder, "anhaenge"), target.getJSONObject("anhang").optString("id")).delete()
                        } else if (target.optString("from") == username)
                            (target.optJSONObject("geoeffnet_von") ?: JSONObject().also { target.put("geoeffnet_von", it) }).put(sender, System.currentTimeMillis() / 1000)
                        return listOf(News(cid, News.Kind.Settings))
                    }
                    "bildschirmfoto" -> {
                        val text = (if (sender == username) "Du hast" else "${display(sender)} hat") + " ein Bildschirmfoto von einem Foto gemacht, das man nur einmal ansehen kann."
                        system(chat, text)
                        return listOf(News(cid, News.Kind.System, text = text, received = at))
                    }
                    "verschwinden" -> {
                        val text = vanishing.heard(cid, sender, received.key, data) ?: return listOf(News(null, News.Kind.Settings))
                        system(chat, text)
                        return listOf(News(cid, News.Kind.System, text = text, received = at))
                    }
                    "verschwinden_kann" -> { vanishing.knows(chat, received.key.hex()); return listOf(News(null, News.Kind.Settings)) }
                    "anheften" -> {
                        // f046: one message pinned at the top of the chat, for everyone; "" takes it off
                        val mid = data.optString("mid")
                        early.pinOver(chat)
                        if (mid.isNotEmpty() && findMessage(cid, mid) == null) return early.before(cid, received, mid, arrived)
                        if (amendments.stays(cid, "anheften", arrived, mid) || chat.optString("nachricht_angeheftet") == mid) return emptyList()
                        if (mid.isEmpty()) chat.remove("nachricht_angeheftet") else chat.put("nachricht_angeheftet", mid)
                        val text = (if (sender == username) "Du hast" else "${display(sender)} hat") +
                            if (mid.isNotEmpty()) " eine Nachricht angeheftet." else " die angeheftete Nachricht gelöst."
                        system(chat, text)
                        return listOf(News(cid, News.Kind.System, text = text, received = at))
                    }
                    "reaktion" -> {
                        val target = findMessage(cid, data.optString("mid")) ?: return early.before(cid, received, data.optString("mid"), arrived)
                        val emoji = data.optString("emoji").trim()
                        if (emoji.isNotEmpty() && !isSingleEmoji(emoji)) return emptyList()   // no „Gelesen“ dressed up as a reaction
                        val reactions = target.optJSONObject("reaktionen") ?: JSONObject().also { target.put("reaktionen", it) }
                        if (emoji.isEmpty()) reactions.remove(sender) else reactions.put(sender, emoji)
                        return listOf(News(cid, News.Kind.Reaction, from = sender, text = emoji, received = at))
                    }
                    "stimme", "umfrage_ende" -> return if (heardPoll(cid, sender, data)) listOf(News(cid, News.Kind.Edited, from = sender, received = at)) else emptyList()
                    "tippt" -> {
                        val late = kotlin.math.abs(System.currentTimeMillis() / 1000 - data.optLong("at")) > TYPING_LATE_S
                        if (sender == username || !typingIndicator || late) return emptyList()
                        typingSeen.getOrPut(cid) { mutableMapOf() }[sender] = System.currentTimeMillis()
                        return listOf(News(cid, News.Kind.Typing, from = sender, received = at))
                    }
                    "anruf" -> return phone.heard(cid, sender, data, if (arrived > 0) status.now() - arrived else 0.0)
                    "kopplung" -> return hints.heard(cid, sender, data, if (arrived > 0) status.now() - arrived else 0.0)
                    "quittung" -> {
                        val told = data.optString("art")
                        // mutual: with mine off nothing is kept of who has read, only that it got there – else it would all be told once I switch them on
                        val kind = if (told == "gelesen" && !receiptsFor(cid)) "zugestellt" else told
                        val mids = data.optJSONArray("mids")?.let { a -> (0 until a.length()).map { a.optString(it) }.toSet() } ?: emptySet()
                        if (kind in setOf("zugestellt", "gelesen") && sender != username) {
                            val sentAt = data.optLong("at", System.currentTimeMillis() / 1000)
                            val list = chat.getJSONArray("messages")
                            for (k in 0 until list.length()) {
                                val m = list.getJSONObject(k)
                                if (m.optString("from") == username && m.optString("mid") in mids)
                                    (m.optJSONObject(kind) ?: JSONObject().also { m.put(kind, it) }).let { if (kind == told || !it.has(sender)) it.put(sender, sentAt) }
                            }
                        }
                        return listOf(News(cid, News.Kind.Receipt, received = at))
                    }
                    "anhang" -> {
                        val info = JSONObject()
                        for (k in listOf("id", "schluessel", "sha256", "name", "mime", "groesse", "art", "dauer", "vorschau", "beschreibung")) if (data.has(k)) info.put(k, data.get(k))
                        tidyAttachment(info)
                        // the wave only as it should be: a voice message, at most WAVE_MAX numbers 0…31
                        if (data.optString("art") == "sprache") Sprache.wave(data.opt("welle"))?.let { info.put("welle", it) }
                        if (Sprache.isRound(data)) info.put("rund", true)
                        val good = Regex("[0-9a-f]{32}").matches(info.optString("id")) &&
                            runCatching { unb64(info.optString("schluessel")).size == 32 }.getOrDefault(false) &&
                            Regex("[0-9a-f]{64}").matches(info.optString("sha256")) && info.optString("art") in KINDS &&
                            info.optString("vorschau").length <= 64 * 1024
                        if (!good) return listOf(News(cid, News.Kind.Problem, text = "Anhang von $sender unvollständig – nicht übernommen"))
                        info.put("name", info.optString("name", "Datei").take(200).replace('/', '_'))
                        if (far(sender)) info.put("ort", sender.substringAfter('@'))        // never what the message says: only their own server
                        for (flag in listOf("einmal", "geheim")) if (data.optBoolean(flag) && info.optString("art") == "bild") info.put(flag, true)
                        if (once != null) info.put("einmal", true)
                        if (info.optBoolean("einmal")) { info.remove("vorschau"); if (sender == username) info.remove("beschreibung") }
                        if (info.optString("art") == "sticker" && data.optString("effekt") in STICKER_EFFECTS) info.put("effekt", data.getString("effekt"))
                        // 32c97057: which pack a sticker is from – a Signal pack only with a well-formed id and key
                        data.optJSONObject("paket")?.takeIf { info.optString("art") == "sticker" }?.let { p ->
                            val named = JSONObject().put("id", p.optString("id").take(64)).put("name", p.optString("name").take(80))
                            p.optJSONObject("signal")?.let { sig ->
                                if (Regex("[0-9a-f]{32}").matches(sig.optString("id")) && Regex("[0-9a-f]{64}").matches(sig.optString("key")))
                                    named.put("signal", JSONObject().put("id", sig.getString("id")).put("key", sig.getString("key")))
                            }
                            info.put("paket", named)
                        }
                        val sent = sentAt(data)
                        val message = JSONObject().put("from", sender).put("text", data.optString("text")).put("at", sent).put("anhang", info)
                        FLAGS.forEach { if (data.optBoolean(it)) message.put(it, true) }
                        Vanishing.limit(data.opt("frist"))?.let { message.put("frist", it); vanishing.knows(chat, received.key.hex()) }
                        data.optJSONObject("album")?.let { a ->
                            val nr = a.optInt("nr"); val count = a.optInt("anzahl")
                            if (Regex("[0-9a-f]{16}").matches(a.optString("id")) && count in 2..ALBUM_MAX && nr in 1..count && !info.optBoolean("einmal") && !info.optBoolean("geheim"))
                                message.put("album", JSONObject().put("id", a.optString("id")).put("nr", nr).put("anzahl", count))
                        }
                        if (info.optString("art") in setOf("bild", "sticker")) data.optString(MEDIA_EFFECT).takeIf { it in MEDIA_EFFECTS }?.let { message.put("effekt", it) }
                        typingSeen[cid]?.remove(sender)
                        rememberMid(cid, message, data)
                        chat.getJSONArray("messages").put(message)
                        return listOf(News(cid, News.Kind.Text, from = sender, text = describe(message), at = sent, received = at, attachment = info))
                    }
                    "text" -> {
                        val text = data.optString("text")
                        val sent = sentAt(data)
                        val message = JSONObject().put("from", sender).put("text", text).put("at", sent)
                        Umfrage.received(data)?.let { message.put("umfrage", it) }
                        data.optJSONObject("antwort")?.takeIf { Regex("[0-9a-f]{16}").matches(it.optString("mid")) }?.let { a ->
                            message.put("antwort", vanishing.quoteKept(cid, JSONObject().put("mid", a.optString("mid")).put("from", a.optString("from").take(300))
                                .put("text", a.optString("text").take(120)).apply { if (a.opt("verschwindet") == true) put("verschwindet", true) }))
                        } ?: data.optJSONObject("antwort")?.takeIf { it.optString("gruppe").isNotEmpty() }?.let { a ->
                            message.put("antwort", JSONObject().put("from", a.optString("from").take(300)).put("text", a.optString("text").take(120))
                                .put("gruppe", a.optString("gruppe").take(80)))
                        }
                        FLAGS.forEach { if (data.optBoolean(it)) message.put(it, true) }
                        Vanishing.limit(data.opt("frist"))?.let { message.put("frist", it); vanishing.knows(chat, received.key.hex()) }
                        typingSeen[cid]?.remove(sender)
                        rememberMid(cid, message, data)
                        if (message.has("umfrage")) earlyVotes(cid, message)
                        chat.getJSONArray("messages").put(message)
                        // „@ich“ / „@alle“ in a group: a notification even when the chat is muted (iOS)
                        val group = chat.getJSONObject("roster").length() > 2 || chat.optString("title").isNotEmpty()
                        val mention = group && mentionsMe(text)
                        data.optString("effekt").takeIf { it in EFFECTS }?.let { message.put("effekt", it) }
                        return listOf(News(cid, News.Kind.Text, from = sender, text = if (message.optString("effekt") == "tinte" || message.has("umfrage")) describe(message) else text,
                            at = sent, received = at, mention = mention,
                            silent = data.optBoolean("lautlos")))
                    }
                }
                return emptyList()
            }
        }
    }
}
