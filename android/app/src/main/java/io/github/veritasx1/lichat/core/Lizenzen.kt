package io.github.veritasx1.lichat.core

/** 161e53c3: what LiChat brings along from others, read from shared/lizenzen/LIZENZEN-DRITTER.txt (tools/lizenzen.py) – the same file as on Ubuntu. */
class Lizenzen(file: String) {
    /** [key]: whose text it is. */
    class Part(val name: String, val licence: String, val key: String)

    private val texts: List<Pair<List<String>, List<String>>>
    /** The headings as in the file with what stands below them; what only Ubuntu has is left out. */
    val groups: List<Pair<String, List<Part>>>

    init {
        val (overview, rest) = file.split("\n$LINE\nLIZENZTEXTE\n$LINE\n", limit = 2).let { it[0] to it.getOrElse(1) { "" } }
        texts = ("\n$LINE\n$rest").split("\n$LINE\n\n$FOR").drop(1).map { block ->
            val who = block.substringBefore("\n")
            who.split(", ") to block.substringAfter("\n").removeSuffix("\n$LINE\n").trim('\n').split("\n\n")
        }
        val found = mutableListOf<Pair<String, MutableList<Part>>>()
        for (line in overview.lines()) {
            if (line.startsWith("  ") && found.isNotEmpty()) line.trim().split(" – ").let { found.last().second += Part(it[0], it.getOrElse(1) { "" }, it[0]) }
            else if (line.isNotBlank() && line.substringBefore(" (").let { it == it.uppercase() }) found += line.substringBefore(" (") to mutableListOf()
        }
        groups = found.filter { (heading, parts) -> parts.isNotEmpty() && heading != "NUR UBUNTU" }
    }

    /** All that applies to [part], paragraph by paragraph: one text of this length would hold up scrolling. */
    fun text(part: Part): List<String> = texts.filter { (who, _) -> who.any { it == part.key || it == "Schrift ${part.key}" || it.startsWith("WebRTC in ${part.key.substringBefore(' ')}.") } }
        .flatMapIndexed { i, (_, paragraphs) -> if (i == 0) paragraphs else listOf(LINE.take(20)) + paragraphs }

    private companion object { val LINE = "=".repeat(78); const val FOR = "Gilt für: " }
}
