package io.github.veritasx1.lichat.core

/** 198a12be: very long texts. What fits into one message, and in which pieces a long text is shown. Twin of linux/lichat/langtext.py, cases in
 *  shared/langtext/faelle.json. */
object Langtext {
    const val MOST = 200_000          // the server takes 256 KiB for a message; the rest is room for what goes along and the encryption
    const val SHOWN = 3_000           // letters in a bubble, then „Ganzen Text zeigen“
    const val TOO_LONG = "Der Text ist zu lang für eine Nachricht. Kürze ihn oder schick ihn als Datei."

    /** What the text needs once it is packed (JSON in UTF-8), for both apps alike: a sign one of them escapes counts as escaped. */
    fun weight(text: String): Int {
        var sum = 0
        for (c in text) sum += when {
            c == '"' || c == '\\' || c == '/' || c == '\n' || c == '\r' || c == '\t' || c == '\b' || c == '\u000c' -> 2
            c < ' ' || c == '\u2028' || c == '\u2029' -> 6
            c < '\u0080' -> 1
            c < '\u0800' -> 2
            c.isSurrogate() -> 2          // two of them make one letter of four bytes
            else -> 3
        }
        return sum
    }

    fun fits(text: String) = text.length * 6L <= MOST || weight(text) <= MOST

    /** Between these two a letter would fall apart: an accent, an emoji of several. */
    private fun joined(plain: String, at: Int): Boolean {
        val c = plain[at]
        return c.isLowSurrogate() || c == '\u200d' || c == '\ufe0f' || plain[at - 1] == '\u200d' ||
            Character.getType(c).let { it == Character.NON_SPACING_MARK.toInt() || it == Character.COMBINING_SPACING_MARK.toInt() || it == Character.ENCLOSING_MARK.toInt() } ||
            c == '\ud83c' && plain.getOrNull(at + 1)?.let { it in '\udffb'..'\udfff' } == true          // the colour of a skin
    }

    /** [from, to): the text in pieces of at most [size], ending at a line or a word where there is one. One of the [links] ([from, to)) is never
     *  cut (a shortened address leads somewhere else) unless it is longer than two pieces – whoever draws it leaves such a one without the link. */
    fun pieces(plain: String, links: List<Pair<Int, Int>>, size: Int = SHOWN): List<Pair<Int, Int>> {
        val out = mutableListOf<Pair<Int, Int>>(); var a = 0
        while (a < plain.length) {
            var b = minOf(a + size, plain.length)
            if (b < plain.length) {
                val low = a + size * 4 / 5
                val at = plain.lastIndexOf('\n', b - 1).takeIf { it >= low } ?: plain.lastIndexOf(' ', b - 1).takeIf { it >= low }
                if (at != null) b = at + 1
                links.firstOrNull { it.first < b && b < it.second }?.let { (start, end) -> b = if (start > a) start else if (end - a <= 2 * size) end else b }
                while (b < plain.length && b > a + 1 && joined(plain, b)) b--
            }
            out += a to b; a = b
        }
        return out
    }

    private val known = object : LinkedHashMap<String, List<Pair<Int, Int>>>(16, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, List<Pair<Int, Int>>>) = size > 16
    }

    /** The pieces of the formatted text, as bubble and page show it. One entry: it fits into the bubble. */
    fun parts(text: String): List<Pair<Int, Int>> {
        synchronized(known) { known[text] }?.let { return it }
        val (plain, spans) = formatted(text)
        val found = if (plain.length <= SHOWN) listOf(0 to plain.length)
            else pieces(plain, spans.filter { it.kind == "link" }.map { it.start to it.end } + findLinks(plain).map { it.range.first to it.range.last + 1 })
        synchronized(known) { known[text] = found }
        return found
    }

    /** The piece a bubble shows, null: all of it. */
    fun start(text: String): Pair<Int, Int>? = if (text.length <= SHOWN) null else parts(text).takeIf { it.size > 1 }?.first()

    /** The formatted text, or only [part] of it. Looked for covered places is the whole text, so nothing covered opens. */
    fun shown(text: String, part: Pair<Int, Int>?): Pair<String, List<FormatSpan>> {
        val (plain, spans) = formatted(text)
        if (part == null) return plain to spans
        val here = plain.substring(part.first, part.second).trimEnd('\n')
        return here to spans.filter { it.start < part.first + here.length && it.end > part.first }.filter { it.kind != "link" || part.first <= it.start && it.end <= part.second }
            .map { it.copy(start = maxOf(it.start, part.first) - part.first, end = minOf(it.end - part.first, here.length)) }
    }
}
