package io.github.veritasx1.lichat.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import io.github.veritasx1.lichat.R

/** One version of a colour combination: ground, text, the others' bubble, my bubble with its text, accent for links and signs. */
class Shades(val dark: Boolean, val ground: Color, val text: Color, val theirs: Color, val mine: Color, val onMine: Color, val accent: Color)

/** A colour combination of „Darstellung“ (card e18e7a37). Blau has no versions here: it is LiChat's own look. One with a
 *  single version is used in both appearances; bars and controls then follow whether that version is dark. */
class Scheme(val id: String, val name: String, val light: Shades?, val dark: Shades?, val foreign: Boolean = false) {
    fun shades(darkWanted: Boolean) = if (darkWanted) dark ?: light else light ?: dark
    /** What a preview card shows. */
    fun preview(darkWanted: Boolean) = shades(darkWanted)
        ?: Palette(darkWanted).run { Shades(dark, background, label, theirs, mine, onMine, accent) }
}

/** shared/farben/farben.json, the same file as on Ubuntu: LiChat's own seven and the palettes of the terminal Ptyxis (GPL-3+). */
class Schemes(json: String) {
    private val root = org.json.JSONObject(json)
    private fun read(list: String, foreign: Boolean) = root.getJSONArray(list).let { all -> List(all.length()) { i ->
        val e = all.getJSONObject(i)
        fun version(name: String) = e.optJSONObject(name)?.let { v ->
            fun color(key: String) = Color(0xFF000000 or v.getString(key).drop(1).toLong(16))
            Shades(name == "dunkel", color("grund"), color("text"), color("fremd"), color("eigen"), color("eigentext"), color("akzent"))
        }
        Scheme(e.getString("id"), e.getString("name"), version("hell"), version("dunkel"), foreign)
    } }
    val own = read("kombinationen", false)
    val more = read("paletten", true)
    fun find(id: String) = own.firstOrNull { it.id == id } ?: more.firstOrNull { it.id == id } ?: own.first()

    companion object {
        @Volatile private var loaded: Schemes? = null
        fun of(context: android.content.Context) = loaded
            ?: Schemes(context.assets.open("farben.json").use { it.readBytes().decodeToString() }).also { loaded = it }
    }
}

/** The palette for a chosen combination; with Blau the file is not even read. */
fun paletteFor(context: android.content.Context, id: String, darkWanted: Boolean, strong: Boolean = strongContrast(context)): Palette {
    if (id == "blau") return Palette(darkWanted, strong = strong)
    val scheme = Schemes.of(context).find(id)
    val shades = scheme.shades(darkWanted) ?: return Palette(darkWanted, strong = strong)
    return Palette(shades.dark, shades, scheme.foreign, strong = strong)
}

/** More contrast, switched on for the whole phone (cc5b47c2): Android 14's step for colours, or „Text mit hohem Kontrast“ of older ones. */
fun strongContrast(context: android.content.Context): Boolean = runCatching {
    android.os.Build.VERSION.SDK_INT >= 34 && (context.getSystemService(android.app.UiModeManager::class.java)?.contrast ?: 0f) >= 0.5f }.getOrDefault(false) ||
    runCatching { android.provider.Settings.Secure.getInt(context.contentResolver, "high_text_contrast_enabled", 0) == 1 }.getOrDefault(false)

/** Automatisch, Hell, Dunkel – as stored and as shown. */
val APPEARANCES = listOf("auto" to "Automatisch", "hell" to "Hell", "dunkel" to "Dunkel")

/** Colors and type like Messages on iOS 18 (no Liquid Glass): Apple's system colors, blue bubbles for LiChat, grey for
 *  the others, Inter (close to SF Pro). With another combination ground, bars and
 *  cells are mixed from its ground and the others' bubble, as in linux/lichat/farben.py; warning red, switch green and the
 *  ⊕ menu stay (on a foreign palette the red only moves as far as it must to be readable). */
class Palette(val dark: Boolean, private val shades: Shades? = null, private val foreign: Boolean = false, private val otherNet: Boolean = false,
    /** Everything written reaches 4.5:1, each colour only as much darker or lighter as that takes. The same on Ubuntu (farben.py, stronger). */
    val strong: Boolean = false) {
    /** The same for a conversation in the Fediverse (a18c028c): my bubbles in its colour, in every combination. */
    fun fediverse() = if (otherNet) this else Palette(dark, shades, foreign, true, strong)
    /** Another combination than Blau: all text reaches 4.5:1 there. */
    val tinted = shades != null
    private fun clear(color: Color) = if (strong) readable(over(color, background), surfaces) else color
    private fun pick(own: Color, tint: (Shades) -> Color) = if (shades == null) own else tint(shades)
    private fun between(s: Shades, part: Float) = mixed(s.ground, s.theirs, part)

    val background = pick(if (dark) Color.Black else Color.White) { it.ground }
    val grouped = pick(if (dark) Color.Black else Color(0xFFF2F2F7)) { if (dark) it.ground else between(it, 0.6f) }
    val cell = pick(if (dark) Color(0xFF1C1C1E) else Color.White) { if (dark) between(it, 0.7f) else Color.White }
    /** The others' bubbles. */
    val theirs = pick(if (dark) Color(0xFF26252A) else Color(0xFFE9E9EB)) { it.theirs }
    /** Tool bars (matt, the same as LiMail and LiCal). */
    val bar = pick(if (dark) Color(0xFF121212) else Color(0xFFF9F9F9)) { between(it, if (dark) 0.35f else 0.25f) }
    val fill = if (dark) Color(0x3D767680) else Color(0x1F767680)
    /** Everything text stands on, the grey of search fields included. */
    val surfaces = listOf(background, grouped, cell, theirs, bar).let { all -> all + listOf(background, grouped, cell).map { over(fill, it) } }

    val label = pick(if (dark) Color.White else Color.Black) { readable(it.text, surfaces) }.let(::clear)
    // Olaf 31.12.2026 (f94a5d02): the quiet text and the red are a little darker than the iPhone's, or small letters stay below 4.5:1.
    val secondary = pick(if (dark) Color(0x99EBEBF5) else Color(0xFF6D6D72)) { quieter(label, it.ground, surfaces) }.let(::clear)
    val tertiary = pick(if (dark) Color(0x4DEBEBF5) else Color(0x4D3C3C43)) { label.copy(alpha = 0.3f) }.let(::clear)
    /** The words in an empty field. */
    val placeholder = if (tinted) secondary else tertiary
    val separator = pick(if (dark) Color(0xFF38383A) else Color(0xFFC6C6C8)) { mixed(it.theirs, label, 0.12f) }
    /** Links, text buttons, signs, the unread dot, the cursor. */
    val accent = pick(if (dark) Color(0xFF0A84FF) else Color(0xFF007AFF)) { it.accent }.let(::clear)
    /** The Fediverse: my bubbles there, its sign and button. */
    val fediFill = if (shades == null) FEDI_COLOR else fediColor(shades.mine, shades.theirs)
    /** My bubbles and filled buttons; [onMine] stands on it – white, on many palettes black. */
    val onMine = if (otherNet) Color.White else pick(Color.White) { it.onMine }
    val mine = (if (otherNet) fediFill else pick(if (dark) Color(0xFF0A84FF) else Color(0xFF007AFF)) { it.mine }).let { if (strong) readable(it, listOf(onMine)) else it }
    /** „unverschlüsselt“ as text, readable on every surface. */
    val fedi = readable(fediFill, surfaces)
    /** The accent where the ground is black in both appearances (Markieren). */
    val accentOnBlack = if (tinted || strong) readable(accent, listOf(Color.Black)) else accent
    /** ✓✓ „gelesen“: a grey accent (Graphit) would look like „zugestellt“, so there it stays blue. */
    val read = if (tinted && maxOf(accent.red, accent.green, accent.blue) - minOf(accent.red, accent.green, accent.blue) < 0.16f)
        clear(if (dark) Color(0xFF0A84FF) else Color(0xFF007AFF)) else accent
    val red = (if (dark) Color(0xFFFF453A) else if (foreign) Color(0xFFFF3B30) else Color(0xFFD70015)).let { if (foreign) readable(it, surfaces) else clear(it) }
    val green = if (dark) Color(0xFF30D158) else Color(0xFF34C759)
    val orange = if (dark) Color(0xFFFF9F0A) else Color(0xFFFF9500)
    /** A pressed row. */
    val pressed = pick(if (dark) Color(0xFF3A3A3C) else Color(0xFFD1D1D6)) { mixed(it.theirs, label, 0.1f) }
    val avatarTop = Color(0xFFA5ABB8)
    val avatarBottom = Color(0xFF858994)

    /** Quieter text in a bubble: outside of Blau it keeps its full colour, or it falls below 4.5:1. */
    fun quiet(mine: Boolean, alpha: Float) = (if (mine) onMine else label).let { if (tinted || strong) it else it.copy(alpha = alpha) }
    /** A patch under text in a bubble (code, 1,5×) – away from the text's colour, so it stays readable. */
    fun patch(mine: Boolean, alpha: Float): Color {
        val text = if (mine) onMine else label
        return if (!tinted && !strong) text.copy(alpha = alpha) else (if (luminance(text) > 0.18f) Color.Black else Color.White).copy(alpha = alpha)
    }
}

/** The Fediverse, not encrypted: the same on Ubuntu, under white letters. */
val FEDI_COLOR = Color(0xFFB34A00)
/** Instead of it where LiChat's own bubbles, or the others', are nearly that colour. */
internal val FEDI_OTHER = Color(0xFF6B2FA0)

/** Too close to tell apart: less than 0.15 in Oklab. The same on Ubuntu, shared/farben/fediverse-faelle.json. */
fun fediColor(mine: Color, theirs: Color) = if (minOf(distance(FEDI_COLOR, mine), distance(FEDI_COLOR, theirs)) < 0.15) FEDI_OTHER else FEDI_COLOR

/** How different two colours look (Oklab). */
fun distance(a: Color, b: Color): Double {
    fun lab(c: Color): DoubleArray {
        fun part(v: Float) = if (v <= 0.04045f) v / 12.92 else Math.pow((v + 0.055) / 1.055, 2.4)
        val r = part(c.red); val g = part(c.green); val u = part(c.blue)
        val l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * u)
        val m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * u)
        val s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * u)
        return doubleArrayOf(0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)
    }
    val x = lab(a); val y = lab(b)
    return Math.sqrt((0..2).sumOf { (x[it] - y[it]) * (x[it] - y[it]) })
}
/** LiChat beside it in the choice of the net – dark enough for white letters. */
internal val NET_COLOR = Color(0xFF0062CC)

/** Straight between two sRGB colours. */
fun mixed(a: Color, b: Color, part: Float) =
    Color(a.red + (b.red - a.red) * part, a.green + (b.green - a.green) * part, a.blue + (b.blue - a.blue) * part)

fun over(top: Color, below: Color) = mixed(below, top.copy(alpha = 1f), top.alpha)

private fun luminance(c: Color): Float {
    fun part(v: Float) = if (v <= 0.03928f) v / 12.92f else Math.pow((v + 0.055) / 1.055, 2.4).toFloat()
    return 0.2126f * part(c.red) + 0.7152f * part(c.green) + 0.0722f * part(c.blue)
}

/** Contrast as in WCAG 2, 1 to 21. */
fun contrast(a: Color, b: Color): Float {
    val x = luminance(a); val y = luminance(b)
    return (maxOf(x, y) + 0.05f) / (minOf(x, y) + 0.05f)
}

private const val READABLE = 4.5f

/** [color], moved towards white or black only as far as it takes to be readable on all [grounds]. */
fun readable(color: Color, grounds: List<Color>): Color {
    val pole = listOf(Color.White, Color.Black).maxBy { p -> grounds.minOf { contrast(p, it) } }
    for (i in 0..50) mixed(color, pole, i / 50f).let { c -> if (grounds.all { contrast(c, it) >= READABLE }) return c }
    return pole
}

/** The secondary text: [label] moved up to 40 % towards the ground, as far as it stays readable. */
fun quieter(label: Color, ground: Color, grounds: List<Color>): Color {
    for (i in 20 downTo 1) mixed(label, ground, i / 50f).let { c -> if (grounds.all { contrast(c, it) >= READABLE }) return c }
    return label
}

val LocalPalette = staticCompositionLocalOf { Palette(false) }

@Composable
fun palette(): Palette = LocalPalette.current

val Inter = FontFamily(Font(R.font.inter))

fun style(size: Float, weight: Int = 400, color: Color = Color.Unspecified) =
    TextStyle(fontFamily = Inter, fontSize = size.sp, fontWeight = FontWeight(weight), color = color,
        letterSpacing = if (size >= 28) (-0.6).sp else 0.sp)
