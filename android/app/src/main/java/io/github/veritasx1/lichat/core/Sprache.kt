package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject

/** Voice and round video messages (ba78f4f4), the twin of linux/lichat/sprache.py; both are held to shared/sprache/faelle.json.
 *
 *  To be heard once (f095): {"t": "text", "mid", "at", "text": [ONCE], "einmal_ton": {"id", "schluessel", "sha256", "name", "mime", "groesse", "dauer",
 *  "welle"?}}. A text, because an older LiChat ignores „einmal“ on a voice message and would play it as often as one likes; so it shows the sentence.
 *  Here it becomes an attachment of the kind „sprache“ with „einmal“, and goes the way of the one-time picture.
 *
 *  Round (f097): an ordinary video with "rund": true – an older LiChat shows an ordinary video.
 *
 *  Gone two minutes after hearing (f096): nothing is sent, every device for itself; off at first. */
internal object Sprache {
    const val ONCE = "Sprachnachricht zum einmaligen Anhören. Dafür musst du LiChat aktualisieren."
    const val EXPIRE_S = 120L
    private val WORDS = listOf("id", "schluessel", "sha256", "name", "mime")
    private val FIELDS = WORDS + listOf("groesse", "dauer")

    /** The bars as they should be – at most WAVE_MAX numbers 0…31 – or null. */
    fun wave(value: Any?): JSONArray? = (value as? JSONArray)?.takeIf { w -> w.length() in 1..WAVE_MAX && (0 until w.length()).all { w.opt(it) is Int && w.getInt(it) in 0..31 } }

    /** The attachment in "einmal_ton", or null: then the sentence stays an ordinary text. */
    fun once(told: Any?): JSONObject? {
        if (told !is JSONObject || WORDS.any { told.opt(it) !is String }) return null
        val size = told.opt("groesse"); val seconds = told.opt("dauer") as? Number ?: return null
        val key = told.getString("schluessel")
        val good = Regex("[0-9a-f]{32}").matches(told.getString("id")) && Regex("[0-9a-f]{64}").matches(told.getString("sha256")) &&
            key.length % 4 == 0 && runCatching { unb64(key).size == 32 }.getOrDefault(false) && told.getString("mime").startsWith("audio/") &&
            (size is Int || size is Long) && (size as Number).toLong() in 1..ATTACHMENT_MAX && seconds.toDouble() >= 0 && seconds.toDouble() < 1e7
        if (!good) return null
        return JSONObject().apply { for (k in FIELDS) put(k, told.get(k)); wave(told.opt("welle"))?.let { put("welle", it) } }.put("art", "sprache").put("einmal", true)
    }

    /** The packet as if it had come as an attachment. */
    fun unpacked(data: JSONObject, once: JSONObject) = JSONObject(data.toString()).apply {
        for (k in listOf("text", "einmal_ton", "album")) remove(k)
        once.keys().forEach { put(it, once.get(it)) }
        put("t", "anhang")
    }

    /** What goes out for [info]: its fields, and what it is. */
    fun packed(info: JSONObject): JSONObject = if (!info.optBoolean("einmal") || info.optString("art") != "sprache") JSONObject(info.toString()).put("t", "anhang")
        else JSONObject().put("t", "text").put("text", ONCE).put("einmal_ton", JSONObject().apply { for (k in FIELDS + "welle") if (info.has(k)) put(k, info.get(k)) })

    fun isRound(data: JSONObject) = data.optString("art") == "video" && data.opt("rund") == true

    /** May it go two minutes after hearing? Only what somebody else sent, never one that is kept. */
    fun expires(message: JSONObject, me: String): Boolean {
        val info = message.optJSONObject("anhang") ?: return false
        return info.optString("art") == "sprache" && !info.optBoolean("einmal") && message.optString("from") != me && !message.optBoolean("behalten")
    }
}
