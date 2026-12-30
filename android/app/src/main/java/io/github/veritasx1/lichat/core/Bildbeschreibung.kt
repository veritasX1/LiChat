package io.github.veritasx1.lichat.core

import org.json.JSONObject

const val WORDS_MAX = 1500
private val UNSEEN = setOf(0x034F, 0x115F, 0x1160, 0x2800, 0x3164, 0xFFA0)

/** What is on a picture, said by whoever sent it (cc5b47c2): one line, no signs one cannot see (they may join two emojis), nothing that turns the
 *  writing around, at most [WORDS_MAX] characters. The same on Ubuntu (fremdtext.py), shared/bildbeschreibung/faelle.json holds the two together. */
fun pictureWords(said: Any?, most: Int = WORDS_MAX): String {
    if (said !is String) return ""
    val signs = said.codePoints().toArray(); val plain = StringBuilder()
    fun kind(i: Int) = Character.getType(signs[i]).toByte()
    signs.forEachIndexed { i, c ->
        val joins = c == 0x200D && i > 0 && i < signs.size - 1 && kind(i + 1) == Character.OTHER_SYMBOL && (signs[i - 1] == 0xFE0F || kind(i - 1) == Character.OTHER_SYMBOL || kind(i - 1) == Character.MODIFIER_SYMBOL)
        when {
            joins -> plain.appendCodePoint(c)
            kind(i) == Character.FORMAT || c in UNSEEN -> Unit
            kind(i) in setOf(Character.CONTROL, Character.SURROGATE, Character.LINE_SEPARATOR, Character.PARAGRAPH_SEPARATOR, Character.SPACE_SEPARATOR) -> plain.append(' ')
            else -> plain.appendCodePoint(c)
        }
    }
    val words = plain.split(' ').filter { it.isNotEmpty() }.joinToString(" ")
    return (if (words.codePointCount(0, words.length) > most) words.substring(0, words.offsetByCodePoints(0, most)) else words).trim()
}

/** For the screen reader and under the picture: „Foto: ein roter Ball“. */
fun pictureSaid(info: JSONObject, what: String = "Foto"): String {
    val words = info.optString("beschreibung")
    return if (words.isNotEmpty()) "$what: $words" else if (what == "Foto") "Foto ohne Beschreibung" else what
}

/** A one-time picture in words goes with the picture: opened, lapsed, or mine and sent. */
internal fun forgetWords(message: JSONObject) { message.optJSONObject("anhang")?.let { if (it.optBoolean("einmal")) it.remove("beschreibung") } }
