package io.github.veritasx1.lichat.core

import org.json.JSONArray
import org.json.JSONObject

/*
 * With my own Mastodon account (3f187e40, docs/MASTODON-SCHNITTSTELLE.md): everything about text and addresses, no net, no disk.
 * Checked against shared/mastodon/faelle.json, the same file as linux/lichat/masto.py. HTML becomes text by the rules of the
 * bridge (server/lichat_server/fediverse.py, plain) and is never shown as HTML.
 */

internal const val MASTO_NET = "mastodon"
private const val MASTO_TEXT_MAX = 20_000
private const val MASTO_HTML_MAX = 200_000
internal const val MASTO_LINKS_MAX = 16
private val HOST = Regex("(?=.{3,253}$)[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*\\.[a-z][a-z0-9-]*[a-z0-9]")
private val NAME = Regex("[a-z0-9_](?:[a-z0-9_.-]{0,62}[a-z0-9_])?")
/** Who a text would go to over there: @name or @name@server, not behind a letter, a digit, „/“ or „=“. */
private val THERE = Regex("(?<![=/\\p{L}\\p{N}_])@([A-Za-z0-9_]+(?:[.-]+[A-Za-z0-9_]+)*)(?:@([\\p{L}\\p{N}_]+(?:[.-]+[\\p{L}\\p{N}_]+)*))?")
private val LINK = Regex("https?://\\S+")

fun isMastoId(cid: String?) = cid != null && cid.startsWith("masto:")

internal fun mastoWrong(reason: String, text: String) = LiChatException(text).also { it.reason = reason }

private val WRONG_ADDRESS get() = mastoWrong("adresse", "Das ist keine Mastodon-Adresse. Sie sieht so aus: @erika@mastodon.example")

/** What somebody types → server and name (empty when only the server was given). */
fun mastoParse(typed: String): Pair<String, String> {
    val text = typed.trim().lowercase()
    val (host, name) = if (text.startsWith("https://")) {
        val rest = text.removePrefix("https://").removeSuffix("/")
        val path = rest.substringAfter('/', "")
        if ('/' in rest && !(path.startsWith("@") && NAME.matches(path.drop(1)))) throw WRONG_ADDRESS
        rest.substringBefore('/') to path.removePrefix("@")
    } else text.removePrefix("@").let { t -> if ('@' in t) t.substringAfter('@') to t.substringBefore('@') else if (text.startsWith("@")) throw WRONG_ADDRESS else t to "" }
    if (!HOST.matches(host) || name.isEmpty() && '@' in text || name.isNotEmpty() && !NAME.matches(name)) throw WRONG_ADDRESS
    return host to name
}

/** The addresses the text would also reach, as written, each once. [circle]: everybody in the conversation and me. */
fun mastoStrangers(text: String, circle: Collection<String>, domain: String): List<String> =
    THERE.findAll(text).filter { m -> (m.groupValues[1] + "@" + m.groupValues[2].ifEmpty { domain }).lowercase() !in circle }.map { it.value }.distinct().toList()

/** How many characters are left, counted carefully: whole addresses in front, every link as long as the server counts it. */
fun mastoRoom(text: String, limit: Int, perLink: Int, to: Collection<String>): Int =
    limit - to.sumOf { it.length + 2 } - LINK.replace(text, "x".repeat(perLink)).let { it.codePointCount(0, it.length) }

/** The names of the circle in front of a message only say who gets it. */
internal fun mastoWithoutNames(text: String, circle: Collection<String>): String {
    var rest = text
    while (true) {
        val found = THERE.matchAt(rest, 0) ?: return rest
        val end = found.range.last + 1
        if (end < rest.length && !rest[end].isWhitespace()) return rest
        val (name, host) = found.destructured
        if (circle.none { it == "$name@$host".lowercase() || host.isEmpty() && it.substringBefore('@') == name.lowercase() }) return rest
        rest = rest.substring(end).trimStart()
    }
}

private val BLOCKS = setOf("p", "div", "blockquote", "ul", "ol", "pre", "h1", "h2", "h3", "h4", "h5", "h6", "table", "tr", "section", "article")
private val UNSEEN = setOf("script", "style", "template", "head", "title", "noscript", "svg", "math", "iframe", "object")
private val ENTITIES = mapOf("amp" to "&", "lt" to "<", "gt" to ">", "quot" to "\"", "apos" to "'", "nbsp" to "\u00a0", "hellip" to "…", "ndash" to "–", "mdash" to "—")
private val ENTITY = Regex("&(?:#(\\d{1,7})|#[xX]([0-9a-fA-F]{1,6})|([a-zA-Z]{2,8}));")
private val TAG = Regex("<(/?)([a-zA-Z][a-zA-Z0-9-]*)((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>")
private val ATTRIBUTE = Regex("([a-zA-Z-]+)\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)'|([^\\s\"'>]+))")

private fun entities(text: String) = ENTITY.replace(text) { m ->
    val number = m.groupValues[1].toIntOrNull() ?: m.groupValues[2].toIntOrNull(16)
    if (number != null) (if (number in 1..0x10FFFF && number !in 0xD800..0xDFFF) String(Character.toChars(number)) else "\uFFFD") else ENTITIES[m.groupValues[3]] ?: m.value
}

private fun turns(c: Int) = c in 0x202A..0x202E || c in 0x2066..0x2069

private fun manyLines(text: String): String {
    val lines = text.replace("\r\n", "\n").replace('\r', '\n').replace('\u2028', '\n').replace('\u2029', '\n')
    val clean = StringBuilder()
    lines.codePoints().forEach { c -> if (c == '\n'.code || c == '\t'.code || !turns(c) && Character.getType(c).toByte() !in setOf(Character.CONTROL, Character.SURROGATE)) clean.appendCodePoint(c) }
    return clean.split("\n").joinToString("\n") { it.trimEnd() }.replace(Regex("\n{3,}"), "\n\n").trim()
}

/** HTML to plain text. A link always shows where it leads, whatever it calls itself. */
fun mastoPlain(html: String): String {
    val out = mutableListOf<String>()
    var unseen: String? = null; var deep = 0
    var link: Triple<Int, String, List<String>>? = null
    fun endLink() {
        val (start, href, kinds) = link ?: return
        link = null
        val shown = out.drop(start).joinToString("").trim()
        if (!Regex("https?://.*", RegexOption.DOT_MATCHES_ALL).matches(href) || kinds.any { it == "mention" || it == "hashtag" } && Regex("[@#][^\\s@/]+").matches(shown)) return
        if (shown.trimEnd('/') != href.trimEnd('/')) {
            val name = shown.substringBefore('/')
            val address = shown.startsWith("http://") || shown.startsWith("https://") || shown.startsWith("www.") || '/' in shown && '.' in name && name.none { it.isWhitespace() }
            while (out.size > start) out.removeAt(out.size - 1)
            out += if (shown.isNotEmpty() && !address) "$shown ($href)" else href
        }
    }
    fun words(text: String) { if (unseen == null && text.isNotEmpty()) out += entities(text).replace(Regex("[ \t\r\n]+"), " ") }
    var at = 0
    while (at < html.length) {
        val next = html.indexOf('<', at)
        if (next < 0) { words(html.substring(at)); break }
        words(html.substring(at, next))
        if (html.startsWith("<!--", next)) { at = html.indexOf("-->", next + 4).let { if (it < 0) html.length else it + 3 }; continue }
        if (html.startsWith("<!", next) || html.startsWith("<?", next)) { at = html.indexOf('>', next).let { if (it < 0) html.length else it + 1 }; continue }
        val tag = TAG.matchAt(html, next)
        if (tag == null) {
            if (next + 1 < html.length && (html[next + 1].isLetter() || html[next + 1] == '/')) break           // one that never ends
            words("<"); at = next + 1; continue
        }
        at = tag.range.last + 1
        val name = tag.groupValues[2].lowercase()
        val closing = tag.groupValues[1].isNotEmpty()
        if (unseen != null) {
            if (name == unseen) { deep += if (closing) -1 else 1; if (deep == 0) unseen = null }
        } else if (closing) { if (name == "a") endLink() else if (name in BLOCKS) out += "\n\n" }
        else when (name) {
            in UNSEEN -> { unseen = name; deep = 1 }
            "br" -> out += "\n"
            "li" -> out += "\n• "
            in BLOCKS -> out += "\n\n"
            "a" -> {
                endLink()
                val given = ATTRIBUTE.findAll(tag.groupValues[3]).associate { m -> m.groupValues[1].lowercase() to entities(m.groupValues.drop(2).firstOrNull { it.isNotEmpty() }.orEmpty()) }
                link = Triple(out.size, given["href"].orEmpty(), given["class"].orEmpty().split(' '))
            }
        }
    }
    endLink()
    return manyLines(out.joinToString(""))
}

/** A field that is text, or nothing: org.json turns null into „null“. */
internal fun JSONObject.words(key: String): String = opt(key) as? String ?: ""
internal fun JSONArray?.things(): List<JSONObject> = if (this == null) emptyList() else (0 until length()).mapNotNull { optJSONObject(it) }

/** Whose account: [number] is the one at my own server, [address] is always whole. */
data class MastoPerson(val number: String, val address: String, val name: String = "")

/** One status as my server told it, checked and put into my words. */
class MastoStatus private constructor(val id: String, val author: MastoPerson, val others: List<MastoPerson>, val message: JSONObject, val replyTo: String, val link: String) {
    companion object {
        fun person(told: JSONObject, domain: String): MastoPerson? {
            val number = told.words("id"); val acct = told.words("acct").lowercase()
            if (number.isEmpty() || number.length > 64 || acct.isEmpty() || acct.length > 320 || acct.codePoints().anyMatch { it == ' '.code || oddSign(it) }) return null
            return MastoPerson(number, if ('@' in acct) acct else "$acct@$domain", shownName(told.words("display_name")))
        }

        fun time(text: String): Long? = runCatching { java.time.OffsetDateTime.parse(text).toEpochSecond() }.getOrNull()

        /** null: not a private message, nobody else in it, or nothing one can make sense of. */
        fun of(told: JSONObject, me: MastoPerson, server: String): MastoStatus? {
            val domain = me.address.substringAfter('@')
            if (told.words("visibility") != "direct" || told.optJSONObject("reblog") != null) return null
            val id = told.words("id").takeIf { it.length in 1..64 } ?: return null
            val at = time(told.words("created_at")) ?: return null
            val author = told.optJSONObject("account")?.let { person(it, domain) } ?: return null
            val all = (listOf(author) + told.optJSONArray("mentions").things().mapNotNull { person(it, domain) }).distinctBy { it.number }
            val others = all.filter { it.number != me.number }
            if (others.isEmpty()) return null
            val message = JSONObject().put("mid", mastoMid(server, id)).put("from", if (author.number == me.number) me.address else "masto:" + author.address).put("at", at)
                .put("netz", MASTO_NET).put("masto_id", id)
            var text = mastoWithoutNames(mastoPlain(told.words("content").take(MASTO_HTML_MAX)), all.map { it.address } + me.address)
            if (text.codePointCount(0, text.length) > MASTO_TEXT_MAX) { text = text.substring(0, text.offsetByCodePoints(0, MASTO_TEXT_MAX)); message.put("gekuerzt", true) }
            message.put("text", text)
            manyLines(told.words("spoiler_text")).replace('\n', ' ').take(200).trim().takeIf { it.isNotEmpty() }?.let { message.put("hinweis", it) }
            time(told.words("edited_at"))?.let { message.put("bearbeitet_am", it) }
            val here = told.words("url").takeIf(::mastoWeb).orEmpty()
            val links = told.optJSONArray("media_attachments").things().mapNotNull { m ->
                val url = listOf("url", "remote_url").map { m.words(it) }.firstOrNull(::mastoWeb) ?: return@mapNotNull null
                JSONObject().put("art", when (m.words("type")) { "image" -> "bild"; "video", "gifv" -> "video"; "audio" -> "ton"; else -> "datei" }).put("url", url)
                    .put("alt", manyLines(m.words("description")).replace('\n', ' ').take(1500)).also { link ->
                        val small = if (m.words("type") == "image") MastoBilder.loadable(m)?.takeIf(::mastoWeb) else null
                        val number = m.words("id")
                        if (small != null && number.length in 1..64) {             // shown here; without „vorschau_url“ it is a link
                            link.put("id", number).put("vorschau_url", small)
                            MastoBilder.sizeOf(m)?.let { (wide, high) -> link.put("breite", wide).put("hoehe", high) }
                            if (told.opt("sensitive") == true) link.put("heikel", true)
                        }
                    }
            }.take(MASTO_LINKS_MAX).toMutableList()
            if (here.isNotEmpty()) for ((key, what) in listOf("poll" to "umfrage", "quote" to "zitat"))
                if (told.optJSONObject(key) != null) links += JSONObject().put("art", what).put("url", here).put("alt", "")
            if (links.isNotEmpty()) message.put("anhaenge", JSONArray(links))
            return MastoStatus(id, author, others, message, told.words("in_reply_to_id"), here)
        }
    }
}

internal fun mastoWeb(url: String) = url.length <= 2000 && url.codePoints().noneMatch { it == ' '.code || oddSign(it) } && Regex("https://[^/@\\\\]+(?:/.*)?").matches(url)

private fun sha(text: String) = java.security.MessageDigest.getInstance("SHA-256").digest(text.toByteArray()).hex()
internal fun mastoMid(server: String, id: String) = sha("$server\n$id").take(16)
/** One conversation per circle of people, whatever threads it has over there. */
internal fun mastoCid(me: String, server: String, others: Collection<String>) = "masto:" + sha("$me@$server\n" + others.sorted().joinToString(",")).take(16)
/** Numbers over there grow; GoToSocial's are letters and digits of the same length that sort the same way. */
internal fun mastoNewer(a: String, b: String) = a.length > b.length || a.length == b.length && a > b
