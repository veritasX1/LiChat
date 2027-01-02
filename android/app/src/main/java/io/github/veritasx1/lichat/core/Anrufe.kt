package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject
import uniffi.lichat_core.CoreException

/*
 * Voice and video calls between two people (1ce3a760): who rings, who answers, what stands in the history. The twin of linux/lichat/anrufe.py; the
 * sound itself goes from device to device (WebRTC, ../Telefon.kt) and never comes through here.
 *
 * {"t": "anruf", "id", "was": "ruf", "art": "ton", "sdp", "ueber"?, "bild"?, "spur"?}   it rings; the description holds the key's fingerprint, but no address;
 *                                                               [ueber]: the way into the relay of the caller's server, both use the same;
 *                                                               [bild]: there at all – can show pictures, true – a video call („art“ stays
 *                                                               „ton“: who knows no pictures lets it ring as a voice call); [spur]: see [apart]
 * {"t": "anruf", "id", "was": "an", "wer", "sdp", "bild"?}      taken; [wer]: which of the devices (16 hex); [bild]: can, true – camera on
 * {"t": "anruf", "id", "was": "bild", "wer", "an": true|false}  my camera is on or off from now on; the pictures' line is agreed on in every call
 * {"t": "anruf", "id", "was": "weg", "wer", "wege": [[mid, nr, text]]}   where I can be reached – only after it was taken
 * {"t": "anruf", "id", "was": "ab" | "besetzt"}                 no
 * {"t": "anruf", "id", "was": "ende", "dauer"}                  over
 *
 * All of it end-to-end like a message, only between two people, and none of it is kept as a message: the history gets one grey line. Who
 * is called says nothing back unless it really rings there, so blocked, unknown, muted and switched off all look the same to the caller.
 * A call holds 45 s, counted from when my server got it: a clock that is wrong on either side does not matter.
 */

/** s */
const val CALL_RING = 45
private const val TRIES = 3          // that often somebody rings in vain, then only the line in the history
private const val TRIES_S = 600
private const val SDP_MAX = 20_000
private const val WAY_MAX = 1_000
private const val WAYS_MAX = 40
private val ID = Regex("[0-9a-f]{16}")
private val CALL_KINDS = mapOf("ton" to "Sprachanruf", "bild" to "Videoanruf")          // in the history; every packet says „ton“
private val PRINT = Regex("^a=fingerprint:(.*)$")

/** One way to a device: the part of the description it belongs to, its number, the text. */
data class CallWay(val mid: String, val line: Int, val text: String)

/** The way into a relay (TURN): „name:port“, until when with a random part, and the word that belongs to it. */
data class CallRelay(val server: String, val name: String, val word: String) { internal fun json() = JSONObject().put("server", server).put("name", name).put("wort", word) }

/** Only the usual ports: nobody sends me knocking elsewhere. */
internal fun goodRelay(relay: Any?): CallRelay? {
    val r = relay as? JSONObject ?: return null; fun part(key: String, form: String) = (r.opt(key) as? String)?.takeIf(Regex(form)::matches)
    return CallRelay(part("server", "[A-Za-z0-9.-]{1,253}:(3478|443)") ?: return null, part("name", "[0-9]{1,12}:[0-9a-f]{1,32}") ?: return null, part("wort", "[A-Za-z0-9+/=]{1,64}") ?: return null)
}

/** This device's call. [state]: ruft | klingelt | an; [rest]: seconds it still rings. */
data class CallNow(val id: String, val chat: String, val with: String, val out: Boolean, val state: String, val rest: Double)

private fun sdpLines(sdp: String) = sdp.replace("\r\n", "\n").split("\n").filter { it.isNotEmpty() }

/** The description before anybody has taken the call: nothing in it says where I am. */
internal fun withoutAddresses(sdp: String): String = sdpLines(sdp).filter { !it.startsWith("a=candidate:") && !it.startsWith("a=end-of-candidates") }
    .map { if (it.startsWith("c=") || it.startsWith("o=") || it.startsWith("a=rtcp:")) it.replace(Regex("IN IP[46] \\S+"), "IN IP4 0.0.0.0") else it }
    .joinToString("\r\n", postfix = "\r\n")

/** One key, and one the other side can check; one line for sound, at most one for pictures, nothing else. The rest is not given to the line. */
internal fun goodSdp(sdp: Any?): Boolean {
    if (sdp !is String || sdp.length > SDP_MAX || !sdp.startsWith("v=0")) return false
    val parts = sdp.replace("\r\n", "\n").split("\nm=").drop(1)
    if (parts.map { it.substringBefore(' ') } !in listOf(listOf("audio"), listOf("audio", "video"))) return false
    for ((part, codec) in parts.zip(listOf("opus/48000", "vp8/90000"))) {          // the one thing each line has to offer
        val words = part.substringBefore('\n').split(Regex("\\s+")).filter { it.isNotEmpty() }
        if (words.size < 4 || words.drop(3).none { "\na=rtpmap:$it $codec" in part.lowercase() }) return false
    }
    val prints = sdpLines(sdp).mapNotNull { PRINT.find(it)?.groupValues?.get(1)?.trim()?.lowercase() }.toSet()
    return prints.size == 1 && Regex("sha-256 ([0-9a-f]{2}:){31}[0-9a-f]{2}").matches(prints.single())
}

// LiChat 1.0.67 and 1.0.68 know calls with sound only, and their description holds nothing else. So the line for pictures travels beside it as „spur“,
// which they do not look at, and their answer, one line short, is completed here.
private val SAME = listOf("a=setup:", "a=ice-ufrag:", "a=ice-pwd:", "a=fingerprint:")

private fun mid(line: String) = Regex("(?m)^a=mid:([^\\s]{1,32})\\r?$").find(line)?.groupValues?.get(1)

/** A description from [withoutAddresses] → without the line for pictures, and that line or null. */
internal fun apart(sdp: String): Pair<String, String?> {
    val parts = sdp.split("\r\nm=")
    if (parts.size < 3 || !parts.last().startsWith("video ") || parts.drop(1).dropLast(1).any { it.startsWith("video ") }) return sdp to null
    val line = "m=" + parts.last(); val mid = mid(line)
    val head = parts[0].split("\r\n").joinToString("\r\n") { one -> if (one.startsWith("a=group:BUNDLE")) one.split(" ").filter { it != mid }.joinToString(" ") else one }
    return (listOf(head) + parts.drop(1).dropLast(1)).joinToString("\r\nm=") + "\r\n" to line
}

/** … and back again. Whatever does not fit is left out: then it is a call with sound. */
internal fun together(sdp: String, line: Any?): String {
    if (line !is String || !line.startsWith("m=video ") || "\nm=" in line || "\nm=video" in sdp) return sdp
    val mid = mid(line) ?: return sdp
    val whole = Regex("(?m)^(a=group:BUNDLE[^\\r\\n]*)").find(sdp)?.let { sdp.replaceRange(it.range, it.value + " " + mid) }.let { it ?: sdp } + line
    return if (goodSdp(whole)) whole else sdp
}

/** [line]: mine, as offered. An answer that does not know it says no to it. */
internal fun completed(answer: String, line: String?): String {
    if (line == null || "\nm=video" in answer) return answer
    val words = line.substringBefore("\r\n").split(" ")
    val same = SAME.mapNotNull { key -> answer.split("\r\n").firstOrNull { it.startsWith(key) } }          // GStreamer wants it in every line
    return answer + (listOf("${words[0]} 0 ${words.drop(2).joinToString(" ")}", "c=IN IP4 0.0.0.0", "a=inactive", "a=mid:${mid(line)}") + same + line.split("\r\n").filter { it.startsWith("a=rtpmap:") }).joinToString("\r\n", postfix = "\r\n")
}

/** null: that side knows no pictures. */
private fun goodPicture(data: JSONObject) = data.opt("bild") as? Boolean

/** null: not one we take. */
internal fun goodWays(ways: Any?): List<CallWay>? {
    if (ways !is JSONArray || ways.length() !in 1..WAYS_MAX) return null
    return (0 until ways.length()).map { i ->
        val w = ways.opt(i) as? JSONArray ?: return null
        val mid = w.opt(0) as? String; val line = w.opt(1) as? Int; val text = w.opt(2) as? String
        if (w.length() != 3 || mid == null || mid.length > 32 || line == null || line !in 0..7 || text == null || text.length > WAY_MAX || '\n' in text || '\r' in text) return null
        CallWay(mid, line, text)
    }
}

fun callLasted(seconds: Long): String = if (seconds >= 3600) "%d:%02d:%02d".format(seconds / 3600, seconds / 60 % 60, seconds % 60) else "%d:%02d".format(seconds / 60, seconds % 60)

/** What the grey line says. „stand“: offen | an | ab | besetzt | gescheitert | fremd. */
internal fun callLine(call: JSONObject, mine: Boolean): String {
    val name = CALL_KINDS[call.optString("art")] ?: "Anruf"; val how = call.optString("stand")
    return when {
        how == "an" -> if (call.optLong("dauer") > 0) "$name, ${callLasted(call.getLong("dauer"))}" else name
        how == "gescheitert" -> "$name, keine Verbindung"
        mine -> "$name, " + when (how) { "ab" -> "abgelehnt"; "besetzt" -> "besetzt"; else -> "keine Antwort" }
        how == "fremd" -> "Anruf hat nicht geklingelt, du hast hier noch nie geschrieben"
        how == "ab" -> "Abgelehnter $name"
        else -> "Verpasster $name"
    }
}

fun missedCall(message: JSONObject, me: String): Boolean = message.optJSONObject("anruf")?.let { message.optString("from") != me && it.optString("stand") in setOf("offen", "besetzt", "fremd") } == true

class Phone(private val a: Account) {
    internal class Call(val id: String, val chat: String, val with: String, val out: Boolean, var state: String, val until: Double, var sdp: String? = null, val relay: CallRelay? = null, val picture: Boolean? = null) {
        var who: String? = null
        /** My line for pictures, as offered. */
        var line: String? = null
        var since: Double? = null
    }
    internal var call: Call? = null; private set
    /** For the shared cases (shared/verschwinden): this call goes on, without a call. */
    internal fun pretend(id: String?) { call = id?.let { Call(it, "", "", false, "an", 0.0) } }
    /** Another device of mine calls there. */
    private var elsewhere: Pair<String, Double>? = null
    private val vain = mutableMapOf<String, List<Double>>()
    /** Calls that are over: a late packet does not bring them back. */
    private val gone = ArrayDeque<String>()
    /** Answers that go out after the fetch. */
    private val owed = java.util.concurrent.ConcurrentLinkedQueue<Pair<String, JSONObject>>()
    internal var clock: () -> Double = { android.os.SystemClock.elapsedRealtime() / 1000.0 }
    internal var newId: () -> String = { ByteArray(8).also { java.security.SecureRandom().nextBytes(it) }.hex() }
    internal var send: (String, JSONObject) -> Boolean = { cid, what ->
        // once more under its lock, so that nothing can come between
        try { a.fleeting(cid, what.put("t", "anruf")) { what.optString("was") !in listOf("an", "weg", "bild") || call?.let(::sure) == true } } catch (e: LiChatException) { false } catch (e: CoreException) { false } catch (e: java.io.IOException) { false }
    }
    internal var knows: (String) -> Boolean = { cid -> a.known(cid) || lines(cid).any { it.optString("from") == a.username && it.has("anruf") } }

    // ---------------------------------------------------------------------------------------- what the app does

    /** Whom I can call in here, or null. */
    fun partner(cid: String): String? = a.hints.partner(cid)

    fun now(): CallNow? = synchronized(a.lock) {
        val c = call ?: return null
        if (c.state == "klingelt" && c.until <= clock()) { over(); return null }          // nobody took it: the line says so since it began
        CallNow(c.id, c.chat, c.with, c.out, c.state, maxOf(0.0, c.until - clock()))
    }

    /** For a call I begin: the way into my server's relay, or null (none there, an older server, no net). */
    fun relay(): CallRelay? = try { goodRelay(a.server.call("POST", "/v1/anrufe/weiterleitung", JSONObject())) } catch (_: LiChatException) { null } catch (_: java.io.IOException) { null }

    /** Rings at the other side → the call's id. Addresses do not go along ([ways], once it is taken). [picture]: null – this device has no
     *  pictures, true – a video call. */
    fun call(cid: String, description: String, relay: CallRelay? = null, picture: Boolean? = null): String {
        val whole = withoutAddresses(description); val (sdp, film) = apart(whole)
        if (!goodSdp(whole)) throw LiChatException("Der Anruf ist nicht möglich")
        val who = partner(cid) ?: throw LiChatException("Hier kannst du nicht anrufen")
        if (synchronized(a.lock) { a.own.returning }) throw DevicesOpen()
        if (now() != null) throw LiChatException("Du telefonierst gerade schon")
        a.catchUp(); a.behind.ready(cid)
        val c = synchronized(a.lock) {
            if (call != null) throw LiChatException("Du telefonierst gerade schon")
            Call(newId(), cid, who, true, "ruft", clock() + CALL_RING).also { call = it; it.line = film; line(cid, it.id, a.username, if (picture == true) "bild" else "ton"); a.save() }
        }
        if (!send(cid, JSONObject().put("id", c.id).put("was", "ruf").put("art", "ton").put("sdp", sdp).apply { film?.let { put("spur", it) }; relay?.let { put("ueber", it.json()) }; picture?.let { put("bild", it) } })) {
            synchronized(a.lock) { if (call === c) over(); unline(cid, c.id); a.save() }
            throw LiChatException("Keine Verbindung zum Server")
        }
        return c.id
    }

    /** The caller's description – to be read only once the call is taken. */
    fun offer(id: String): String? = synchronized(a.lock) { call?.takeIf { it.id == id && !it.out }?.sdp }

    /** The way into the caller's relay. */
    fun offerRelay(id: String): CallRelay? = synchronized(a.lock) { call?.takeIf { it.id == id && !it.out }?.relay }

    /** It rang and was over before anybody could be told (both came together): video or not; null: not missed. */
    fun lost(cid: String, id: String): Boolean? = synchronized(a.lock) { if (call?.id == id) null else find(cid, id)?.takeIf { missedCall(it, a.username) }?.getJSONObject("anruf")?.let { it.optString("art") == "bild" } }

    /** null: the caller knows no pictures. true: a video call. */
    fun offerPicture(id: String): Boolean? = synchronized(a.lock) { call?.takeIf { it.id == id && !it.out }?.picture }

    /** Taken here; my other devices stop ringing. false: too late. [picture]: null – no pictures here, true – my camera is on. */
    fun accept(id: String, description: String, picture: Boolean? = null): Boolean {
        val sdp = withoutAddresses(description)
        if (!goodSdp(sdp)) return false
        if (synchronized(a.lock) { a.own.returning }) return false          // it goes on ringing
        now()
        var sure = false
        val c = synchronized(a.lock) {
            val c = call?.takeIf { it.id == id && it.state == "klingelt" } ?: return false
            sure = sure(c); c.state = "an"; c.who = ByteArray(8).also { java.security.SecureRandom().nextBytes(it) }.hex()
            mark(c.chat, id, "an"); vain.remove(c.with); a.save(); c
        }
        if (sure && send(c.chat, JSONObject().put("id", id).put("was", "an").put("wer", c.who).put("sdp", sdp).apply { picture?.let { put("bild", it) } })) return true
        end(id, failed = true); return false
    }

    fun decline(id: String): Boolean {
        val c = synchronized(a.lock) {
            val c = call?.takeIf { it.id == id && it.state == "klingelt" } ?: return false
            mark(c.chat, id, "ab"); over(); a.save(); c
        }
        return send(c.chat, JSONObject().put("id", id).put("was", "ab"))
    }

    /** Where I can be reached. Nothing goes out before the call was taken. */
    fun ways(id: String, ways: List<CallWay>): Boolean {
        val list = JSONArray(ways.map { JSONArray().put(it.mid).put(it.line).put(it.text) })
        val c = synchronized(a.lock) { call?.takeIf { it.id == id && it.state == "an" && goodWays(list) != null } } ?: return false
        if (!sure(c)) { end(id, failed = true); return false }
        return send(c.chat, JSONObject().put("id", id).put("was", "weg").put("wer", c.who).put("wege", list))
    }

    /** Tells the other side that my pictures begin or end. */
    fun camera(id: String, on: Boolean): Boolean {
        val c = synchronized(a.lock) { call?.takeIf { it.id == id && it.state == "an" } } ?: return false
        return send(c.chat, JSONObject().put("id", id).put("was", "bild").put("wer", c.who).put("an", on))
    }

    /** From here on we hear each other: the time counts. */
    fun connected(id: String) = synchronized(a.lock) { call?.takeIf { it.id == id && it.since == null }?.let { it.since = clock() }; Unit }

    /** Seconds we have been talking. */
    fun lasts(id: String): Long? = synchronized(a.lock) { call?.takeIf { it.id == id && it.since != null }?.let(::seconds) }

    /** Hung up, given up, or [failed]: no connection between the two. */
    /** [later]: where the other side is told; what is known here changes at once. */
    fun end(id: String, failed: Boolean = false, later: ((() -> Unit) -> Unit)? = null): Boolean {
        val (c, long) = synchronized(a.lock) {
            val c = call?.takeIf { it.id == id } ?: return false
            val long = seconds(c)
            if (c.state == "an") mark(c.chat, id, if (failed && c.since == null) "gescheitert" else "an", long)
            over(); a.save(); c to long
        }
        val word = JSONObject().put("id", id).put("was", "ende").put("dauer", long)
        if (later != null) { later { send(c.chat, word) }; return true }
        return send(c.chat, word)
    }

    // ---------------------------------------------------------------------------------------- inside

    private fun seconds(c: Call): Long = c.since?.let { maxOf(0L, (clock() - it).toLong()) } ?: 0L
    /** Still the two of us, and no device nobody confirmed: one that came while it rang would learn where I am (Michelle 28.12.). */
    private fun sure(c: Call): Boolean = synchronized(a.lock) { partner(c.chat) == c.with && !a.chat(c.chat).has("ungefragt") }
    private fun over() { call?.let { forget(it.id) }; call = null }
    private fun forget(id: String) { gone.addLast(id); while (gone.size > 50) gone.removeFirst() }

    /** After a fetch: what is owed to a caller. */
    internal fun answer() { while (true) { val (cid, what) = owed.poll() ?: return; send(cid, what) } }

    private fun messages(cid: String) = a.chat(cid).getJSONArray("messages")
    private fun lines(cid: String) = messages(cid).let { m -> (0 until m.length()).map { m.getJSONObject(it) } }
    private fun find(cid: String, id: String) = lines(cid).takeLast(200).lastOrNull { it.optJSONObject("anruf")?.optString("id") == id }

    private fun line(cid: String, id: String, who: String, kind: String, how: String = "offen") {
        val what = JSONObject().put("id", id).put("art", kind).put("stand", how)
        // the number only for „gelesen bis hierher“: findMessage leaves it out, so nobody edits, answers or takes back this line
        messages(cid).put(JSONObject().put("from", who).put("system", true).put("at", System.currentTimeMillis() / 1000).put("mid", id).put("anruf", what).put("text", callLine(what, who == a.username))
            .apply { a.vanishing.after(cid).takeIf { it > 0 }?.let { put("frist", it) } })
    }

    private fun mark(cid: String, id: String, how: String, seconds: Long = 0) {
        val l = find(cid, id) ?: return; val what = l.getJSONObject("anruf").put("stand", how)
        if (seconds > 0) what.put("dauer", seconds)
        if (l.has("frist")) l.remove("weg_um")          // its time counts from the end
        l.put("text", callLine(what, l.optString("from") == a.username))
    }

    /** The line of the call that rings or goes on just now. */
    internal fun goesOn(m: JSONObject) = m.optJSONObject("anruf")?.let { it.optString("id") == call?.id } == true

    private fun unline(cid: String, id: String) { val m = messages(cid); (m.length() - 1 downTo 0).firstOrNull { m.getJSONObject(it).optJSONObject("anruf")?.optString("id") == id }?.let { m.remove(it) } }

    /** Under the lock; [age]: seconds since my server got it. News.text: klingelt | kreuz | verpasst | an | weg | bild | ab | besetzt | ende |
     *  woanders; attachment: id and what belongs to it; silent: no notification. */
    internal fun heard(cid: String, sender: String, data: JSONObject, age: Double): List<News> {
        val id = (data.opt("id") as? String)?.takeIf(ID::matches) ?: return emptyList(); val what = data.opt("was") as? String
        if (isFediId(cid)) return emptyList()
        val me = sender == a.username; val c = call?.takeIf { it.id == id && it.chat == cid }
        fun news(how: String, silent: Boolean = true, more: JSONObject.() -> Unit = {}) = listOf(News(cid, News.Kind.Call, from = sender, text = how, attachment = JSONObject().put("id", id).apply(more), silent = silent))
        if (what == "ruf") return rings(cid, id, sender, data, maxOf(0.0, age), ::news)
        if (!me && sender != a.hints.partner(cid)) return emptyList()
        when (what) {
            "an" -> {
                val who = (data.opt("wer") as? String)?.takeIf(ID::matches) ?: return emptyList()
                if (me) {
                    if (c?.state == "klingelt") { mark(cid, id, "an"); over(); return news("woanders") }          // another device of mine took it
                    if (c == null) mark(cid, id, "an")
                    return emptyList()
                }
                if (c == null) { if (find(cid, id)?.optString("from") == a.username && id !in gone) mark(cid, id, "an"); return emptyList() }          // another device of mine called
                if (!c.out || c.state != "ruft") return emptyList()          // a second device of theirs was slower: [ways] tells it
                if (c.until <= clock() || !goodSdp(data.opt("sdp")) || "\nm=video" in data.getString("sdp") && c.line == null) {
                    mark(cid, id, "gescheitert"); over(); owed.add(cid to JSONObject().put("id", id).put("was", "ende").put("dauer", 0)); return news("ende")
                }
                c.state = "an"; c.who = who; mark(cid, id, "an"); return news("an") { put("sdp", completed(data.getString("sdp"), c.line)); goodPicture(data)?.let { put("bild", it) } }
            }
            "weg" -> {
                if (me || c == null || c.state != "an" || goodWays(data.opt("wege")) == null) return emptyList()
                if (data.opt("wer") != c.who) { if (c.out) return emptyList(); over(); return news("woanders") }          // two of my devices took it, the other one was first
                return news("weg") { put("wege", data.getJSONArray("wege")) }
            }
            "bild" -> {
                val on = data.opt("an") as? Boolean
                if (me || c == null || c.state != "an" || data.opt("wer") != c.who || on == null) return emptyList()
                return news("bild") { put("an", on) }
            }
            "ab", "besetzt" -> {
                if (me) {
                    if (what == "ab" && c?.state == "klingelt") { mark(cid, id, "ab"); over(); return news("woanders") }
                    if (what == "ab" && c == null) mark(cid, id, "ab")
                    return emptyList()
                }
                val l = find(cid, id)
                if (l == null || l.optString("from") != a.username || l.getJSONObject("anruf").optString("stand") != "offen" || c != null && c.state != "ruft") return emptyList()
                mark(cid, id, what); if (c == null) return emptyList()
                over(); return news(what)
            }
            "ende" -> {
                val long = ((data.opt("dauer") as? Number)?.toLong() ?: 0L).coerceIn(0L, 7L * 86400)
                if (me || c == null) {
                    val l = find(cid, id)?.getJSONObject("anruf")
                    if (c == null && l != null && l.optString("stand") == "an" && !l.has("dauer")) mark(cid, id, "an", long)          // on another device of mine
                    if (me && elsewhere?.first == cid) elsewhere = null
                    return emptyList()
                }
                if (c.state == "an") mark(cid, id, "an", seconds(c)) else if (c.out) return emptyList()          // not theirs to end before they took it
                over(); return news("ende")
            }
        }
        return emptyList()
    }

    private fun rings(cid: String, id: String, sender: String, data: JSONObject, age: Double, news: (String, Boolean, JSONObject.() -> Unit) -> List<News>): List<News> {
        val picture = goodPicture(data); val kind = if (picture == true) "bild" else "ton"; val now = clock(); val rest = CALL_RING - age
        if (find(cid, id) != null || id in gone || data.opt("art") != "ton" || !goodSdp(data.opt("sdp")) || "\nm=video" in data.getString("sdp")) return emptyList()
        if (sender == a.username) {
            line(cid, id, sender, kind); elsewhere = if (rest > 0) cid to now + rest else null          // called on another device of mine
            return listOf(News(null, News.Kind.Settings))
        }
        if (a.hints.partner(cid) != sender) return emptyList()
        var crossed = false
        call?.takeIf { rest > 0 && it.chat == cid && it.out && it.state == "ruft" }?.let { mine ->
            if (mine.id < id) { forget(id); return emptyList() }          // both at once: the smaller one goes on, the other side takes it
            unline(cid, mine.id); over(); crossed = true
        }
        if (rest > 0 && elsewhere?.let { it.first == cid && it.second > now } == true) return emptyList()          // my other device has just called there: the two find each other
        val known = crossed || knows(cid); line(cid, id, sender, kind, if (known) "offen" else "fremd")
        val muted = a.chat(cid).optBoolean("stumm"); val before = vain[sender].orEmpty().filter { now - it < TRIES_S }; vain[sender] = (before + now).takeLast(TRIES)
        if (!crossed && (rest <= 0 || !known || muted || before.size >= TRIES)) return news("verpasst", !(known && !muted && before.size < TRIES)) { put("bild", picture == true) }
        if (call != null) { owed.add(cid to JSONObject().put("id", id).put("was", "besetzt")); return news("verpasst", false) { put("bild", picture == true) } }
        call = Call(id, cid, sender, false, "klingelt", now + rest, together(data.getString("sdp"), data.opt("spur")), goodRelay(data.opt("ueber")), picture)
        return news(if (crossed) "kreuz" else "klingelt", false) {}
    }
}
