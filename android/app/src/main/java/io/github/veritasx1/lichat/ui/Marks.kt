package io.github.veritasx1.lichat.ui

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.graphics.Typeface
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/** What lies on a photo (4fb76dfd). Every mark stays one of its own and can be changed again (dfac119b), also after the photo was turned or
 *  cropped. In the picture's own pixels, angles in radians, clockwise, around the mark's middle. The same as linux/lichat/bilder.py,
 *  held together by shared/markieren/faelle.json. */
sealed class Mark {
    abstract val angle: Float

    data class Stroke(val points: List<Offset>, val color: Int, val width: Float, val marker: Boolean, val pencil: Boolean = false, override val angle: Float = 0f) : Mark()
    /** [angle]: never for an arrow or a line, their two ends say it. */
    data class Shape(val kind: Tool, val a: Offset, val b: Offset, val color: Int, val width: Float, override val angle: Float = 0f) : Mark()
    data class Label(val text: String, val at: Offset, val color: Int, val size: Float, override val angle: Float = 0f, val font: Font = Font.Classic, val ground: Ground = Ground.None,
        /** Several lines (a status of words alone, 048a8652): [wide] is where they break by themselves, 0: only where it was typed. */
        val wide: Float = 0f, val align: Align = Align.Center) : Mark()
    data class Sticker(val emoji: String, val at: Offset, val size: Float, override val angle: Float = 0f) : Mark()
    /** Written in a field of its own; the points around 0, one high. [size]: its height. */
    data class Signature(val strokes: List<List<Offset>>, val wide: Float, val at: Offset, val color: Int, val size: Float, override val angle: Float = 0f) : Mark()
    /** What is under it, twice as large. The photo only, not the marks. */
    data class Lens(val at: Offset, val size: Float, override val angle: Float = 0f) : Mark()
}

/** For words on a photo or video (4785b820), the same as on Ubuntu; they come with LiChat (shared/schriften). A letter one of them lacks is
 *  drawn with the system's font. */
enum class Font(val title: String, val file: String) {
    Classic("Klassisch", "klassisch.otf"), Handwriting("Handschrift", "handschrift.ttf"), Flowing("Schwungvoll", "schwungvoll.ttf"), Book("Buch", "buch.ttf"),
    Poster("Plakat", "plakat.ttf"), Typewriter("Schreibmaschine", "schreibmaschine.ttf");

    val face: Typeface by lazy { runCatching { Typeface.createFromAsset(files, file) }.getOrNull() ?: Typeface.DEFAULT_BOLD }

    companion object { var files: android.content.res.AssetManager? = null }
}

enum class Align(val title: String) { Left("Linksbündig"), Center("Zentriert"), Right("Rechtsbündig") }

/** The area behind words, in their colour; the letters are black or white then. */
enum class Ground(val title: String, val alpha: Int) { None("Ohne Hintergrund", 0), Full("Mit Hintergrund", 255), Half("Durchscheinend", 128) }

/** White or black on this colour: white as long as it can be read well there (contrast 3 : 1, as for all large letters). */
fun writtenOn(color: Int): Int {
    fun light(shift: Int): Double { val v = (color shr shift and 255) / 255.0; return if (v <= 0.04045) v / 12.92 else Math.pow((v + 0.055) / 1.055, 2.4) }
    return if (1.05 / (0.2126 * light(16) + 0.7152 * light(8) + 0.0722 * light(0) + 0.05) >= 3) 0xFFFFFFFF.toInt() else 0xFF000000.toInt()
}

/** [Select] has no button: a tap chooses something with every tool, a finger that rests also a stroke. */
enum class Tool(val title: String) {
    Select("Auswählen"), Pen("Stift"), Marker("Marker"), Pencil("Bleistift"), Rubber("Radierer"), Line("Linie"), Text("Text"), Rect("Rechteck"), Oval("Kreis"),
    Arrow("Pfeil"), Bubble("Sprechblase"), Emoji("Emoji"), Signature("Unterschrift"), Lens("Lupe"), Crop("Zuschneiden");

    val pen get() = this == Pen || this == Marker || this == Pencil
    val shape get() = this == Rect || this == Oval || this == Arrow || this == Line || this == Bubble
    /** With these a tap takes hold of what lies there. */
    val places get() = this == Text || this == Emoji || this == Signature || this == Lens
}

val Mark.placed get() = this !is Mark.Stroke && this !is Mark.Shape
val Mark.twoEnds get() = this is Mark.Shape && (kind == Tool.Arrow || kind == Tool.Line)
val Mark.colour: Int? get() = when (this) { is Mark.Stroke -> color; is Mark.Shape -> color; is Mark.Label -> color; is Mark.Signature -> color; else -> null }

private fun Mark.box(): RectF {
    val points = when (this) { is Mark.Stroke -> points; is Mark.Shape -> listOf(a, b); else -> emptyList() }
    return RectF(points.minOf { it.x }, points.minOf { it.y }, points.maxOf { it.x }, points.maxOf { it.y })
}

/** What it is turned around. */
fun Mark.middle(): Offset = when (this) {
    is Mark.Label -> at; is Mark.Sticker -> at; is Mark.Signature -> at; is Mark.Lens -> at
    else -> box().let { Offset((it.left + it.right) / 2, (it.top + it.bottom) / 2) }
}

private fun lettering(size: Float, font: Font? = null) = Paint(Paint.ANTI_ALIAS_FLAG).apply { textSize = size; textAlign = Paint.Align.CENTER; font?.let { typeface = it.face } }

/** The words as they stand below each other. */
fun Mark.Label.lines(): List<String> {
    if (wide <= 0) return text.split("\n")
    val paint = lettering(size, font)
    return text.split("\n").flatMap { whole ->
        val out = mutableListOf<String>(); var rest = whole
        while (paint.measureText(rest) > wide) {
            val fits = paint.breakText(rest, true, wide, null).coerceAtLeast(1)
            val gap = rest.lastIndexOf(' ', fits)
            // a word that is longer than the line is cut, but never through a pair that is one letter
            val cut = if (gap > 0) gap else if (fits < rest.length && Character.isLowSurrogate(rest[fits])) maxOf(fits - 1, 2) else fits
            if (cut >= rest.length) break
            out += rest.substring(0, cut).trimEnd(); rest = rest.substring(cut).trimStart()
        }
        out + rest
    }
}

/** (half its width, half its height), before it is turned. */
fun Mark.half(): Size {
    fun words(text: String, paint: Paint) = Size(paint.measureText(text) / 2, (paint.descent() - paint.ascent()) / 2)
    return when (this) {
        is Mark.Stroke -> box().let { Size((it.width() + width) / 2, (it.height() + width) / 2) }
        is Mark.Shape -> box().let { Size((it.width() + width) / 2, (it.height() + width) / 2) }
        is Mark.Label -> lettering(size, font).let { p -> lines().let { all -> Size(all.maxOf { p.measureText(it) } / 2, (p.descent() - p.ascent()) / 2 * all.size) } }.let { if (ground == Ground.None) it else Size(it.width + size * 0.35f, it.height + size * 0.1f) }
        is Mark.Sticker -> words(emoji, lettering(size))
        is Mark.Signature -> Size(size * wide / 2, size / 2)
        is Mark.Lens -> Size(size / 2, size / 2)
    }
}

/** Where something new goes so that all of it lies on the photo; what is larger than the photo goes into its middle. */
fun inside(at: Offset, half: Size, width: Float, height: Float): Offset {
    fun one(v: Float, h: Float, all: Float) = if (2 * h >= all) all / 2 else v.coerceIn(h, all - h)
    return Offset(one(at.x, half.width, width), one(at.y, half.height, height))
}

fun around(p: Offset, centre: Offset, angle: Float, factor: Float = 1f): Offset {
    val c = cos(angle) * factor; val s = sin(angle) * factor; val dx = p.x - centre.x; val dy = p.y - centre.y
    return Offset(centre.x + dx * c - dy * s, centre.y + dx * s + dy * c)
}

fun Mark.moved(by: Offset): Mark = when (this) {
    is Mark.Stroke -> copy(points = points.map { it + by }); is Mark.Shape -> copy(a = a + by, b = b + by)
    is Mark.Label -> copy(at = at + by); is Mark.Sticker -> copy(at = at + by); is Mark.Signature -> copy(at = at + by); is Mark.Lens -> copy(at = at + by)
}

/** [wanted] times as large and turned by [turn], its middle stays. Its longer side ends between [small] and [large]. */
fun Mark.reshaped(wanted: Float, turn: Float, small: Float, large: Float): Mark {
    val longer = half().let { 2 * max(it.width, it.height) }
    val factor = if (longer > 0) max(small / longer, min(large / longer, wanted)) else 1f
    val centre = middle(); val angle = angle + turn
    return when (this) {
        is Mark.Label -> copy(size = size * factor, wide = wide * factor, angle = angle); is Mark.Sticker -> copy(size = size * factor, angle = angle)
        is Mark.Signature -> copy(size = size * factor, angle = angle); is Mark.Lens -> copy(size = size * factor, angle = angle)
        // a line drawn by hand gets thicker as it grows, a shape keeps its line
        is Mark.Stroke -> copy(points = points.map { around(it, centre, 0f, factor) }, width = width * factor, angle = angle)
        is Mark.Shape -> (if (twoEnds) turn else 0f).let { t -> copy(a = around(a, centre, t, factor), b = around(b, centre, t, factor), angle = if (twoEnds) 0f else angle) }
    }
}

/** A frame pulled wider or, [down], higher to this place; the opposite edge stays where it is. */
private fun Mark.Shape.stretched(down: Boolean, to: Offset, small: Float): Mark {
    val centre = middle(); val box = box(); val there = around(to, centre, -angle)
    if (down) box.bottom = max(box.top + small, there.y) else box.right = max(box.left + small, there.x)
    val now = around(Offset((box.left + box.right) / 2, (box.top + box.bottom) / 2), centre, angle)       // turned around its new middle the edge would wander
    val half = Offset(box.width() / 2, box.height() / 2)
    return copy(a = now - half, b = now + half)
}

/** [Corner] makes it larger and turns it, [Right] and [Bottom] pull a frame wider and higher, [A] and [B] are the ends of a line. */
enum class Handle { Corner, Right, Bottom, A, B }

fun Mark.handles(): Map<Handle, Offset> {
    if (this is Mark.Shape && twoEnds) return mapOf(Handle.A to a, Handle.B to b)
    val m = middle(); val h = half()
    val places = mutableMapOf(Handle.Corner to Offset(m.x + h.width, m.y + h.height))
    if (this is Mark.Shape) { places[Handle.Right] = Offset(m.x + h.width, m.y); places[Handle.Bottom] = Offset(m.x, m.y + h.height) }
    return places.mapValues { around(it.value, m, angle) }
}

/** With the ruler: the end of the line, level or upright where it nearly is. */
fun straight(a: Offset, b: Offset): Offset {
    val dx = abs(b.x - a.x); val dy = abs(b.y - a.y)
    return if (dy < dx * 0.07f) Offset(b.x, a.y) else if (dx < dy * 0.07f) Offset(a.x, b.y) else b
}

private const val SNAP = 0.06f          // so near to level or upright it is level or upright
private const val QUARTER = (PI / 2).toFloat()

fun snapped(angle: Float): Float = (floor(angle / QUARTER + 0.5f) * QUARTER).let { if (abs(angle - it) < SNAP) it else angle }

/** The mark as it was when its handle was taken at [first], now that the finger is at [to]. */
fun Mark.pulled(handle: Handle, first: Offset, to: Offset, small: Float, large: Float): Mark {
    if (this is Mark.Shape) when (handle) {
        Handle.A -> return copy(a = if (kind == Tool.Line) straight(b, to) else to)
        Handle.B -> return copy(b = if (kind == Tool.Line) straight(a, to) else to)
        Handle.Right, Handle.Bottom -> return stretched(handle == Handle.Bottom, to, small)
        Handle.Corner -> {}
    }
    val m = middle()
    val turned = snapped(angle + atan2(to.y - m.y, to.x - m.x) - atan2(first.y - m.y, first.x - m.x))
    val was = hypot(first.x - m.x, first.y - m.y)
    return reshaped(hypot(to.x - m.x, to.y - m.y) / (if (was > 0) was else 1f), turned - angle, small, large)
}

/** The photo, [height] high, is turned a quarter to the right, and the mark with it. */
fun Mark.withThePhoto(height: Float): Mark {
    fun place(p: Offset) = Offset(height - p.y, p.x)
    if (this is Mark.Shape && twoEnds) return copy(a = place(a), b = place(b))
    return when (val out = moved(place(middle()) - middle())) {
        is Mark.Stroke -> out.copy(angle = angle + QUARTER); is Mark.Shape -> out.copy(angle = angle + QUARTER); is Mark.Label -> out.copy(angle = angle + QUARTER)
        is Mark.Sticker -> out.copy(angle = angle + QUARTER); is Mark.Signature -> out.copy(angle = angle + QUARTER)
        is Mark.Lens -> out                                 // what a lens shows is the turned photo already
    }
}

/** The place seen from the mark, straightened, lies in its frame. */
fun Mark.holds(p: Offset, more: Float = 0f): Boolean {
    val m = middle(); val h = half(); val q = around(p, m, -angle)
    return abs(q.x - m.x) <= h.width + more && abs(q.y - m.y) <= h.height + more
}

private fun apart(p: Offset, a: Offset, b: Offset): Float {
    val d = b - a; val long = d.x * d.x + d.y * d.y
    val along = if (long > 0) (((p.x - a.x) * d.x + (p.y - a.y) * d.y) / long).coerceIn(0f, 1f) else 0f
    return hypot(p.x - a.x - along * d.x, p.y - a.y - along * d.y)
}

/** Whether this place meets the mark: its line, not the empty middle of a shape. */
fun Mark.touches(at: Offset, near: Float): Boolean {
    if (placed) return holds(at, near / 2)
    val p = if (angle != 0f) around(at, middle(), -angle) else at
    val (line, width) = when (this) {
        is Mark.Stroke -> (if (points.size > 1) points else points + points) to width
        is Mark.Shape -> when (kind) {
            Tool.Arrow, Tool.Line -> listOf(a, b)
            Tool.Oval -> List(49) { n -> Offset((a.x + b.x) / 2 + (b.x - a.x) / 2 * cos(n * PI.toFloat() / 24), (a.y + b.y) / 2 + (b.y - a.y) / 2 * sin(n * PI.toFloat() / 24)) }
            else -> listOf(a, Offset(b.x, a.y), b, Offset(a.x, b.y), a)
        } to width
        else -> return false
    }
    return line.zipWithNext().any { (a, b) -> apart(p, a, b) <= near + width / 2 }
}

/** From what was written on the field, or null for a mere dot. */
fun signature(strokes: List<List<Offset>>, at: Offset, color: Int, height: Float, dot: Float): Mark.Signature? {
    val points = strokes.flatten().ifEmpty { return null }
    val left = points.minOf { it.x }; val top = points.minOf { it.y }; val wide = points.maxOf { it.x } - left; val tall = points.maxOf { it.y } - top
    if (max(wide, tall) < dot) return null
    val high = max(tall, wide / 12)             // a flat stroke stays one
    return Mark.Signature(strokes.map { s -> s.map { Offset((it.x - left - wide / 2) / high, (it.y - top - tall / 2) / high) } }, wide / high, at, color, height)
}

// ------------------------------------------------------------------------------------------ painting

private fun linePath(points: List<Offset>) = Path().apply {
    points.firstOrNull()?.let { moveTo(it.x, it.y) }
    points.drop(1).forEach { lineTo(it.x, it.y) }
    if (points.size == 1) lineTo(points[0].x + 0.1f, points[0].y)
}

/** A speech bubble in this frame, its tip at the lower left. */
private fun bubble(box: RectF) = Path().apply {
    val body = box.height() * 0.8f; val r = min(box.width(), body) * 0.25f; val bottom = box.top + body; val left = box.left
    moveTo(left + r, box.top); lineTo(box.right - r, box.top); arcTo(RectF(box.right - 2 * r, box.top, box.right, box.top + 2 * r), -90f, 90f)
    arcTo(RectF(box.right - 2 * r, bottom - 2 * r, box.right, bottom), 0f, 90f)
    lineTo(left + max(r, box.width() * 0.35f), bottom); lineTo(left + box.width() * 0.12f, box.bottom); lineTo(left + max(r, box.width() * 0.18f), bottom)
    arcTo(RectF(left, bottom - 2 * r, left + 2 * r, bottom), 90f, 90f); arcTo(RectF(left, box.top, left + 2 * r, box.top + 2 * r), 180f, 90f)
    close()
}

/** How much smaller a new text gets that is [text] wide with its area, on a photo [photo] wide (shared/texte/faelle.json: neuer_text). */
internal fun fitting(photo: Float, text: Float) = min(1f, photo * 0.94f / text)

/** Draws the marks onto a canvas: picture pixels × [scale], moved by ([dx], [dy]) – for the screen and the file. [picture]: what a lens enlarges. */
fun paintMarks(canvas: Canvas, marks: List<Mark>, scale: Float = 1f, dx: Float = 0f, dy: Float = 0f, picture: Bitmap? = null) {
    canvas.save()
    canvas.translate(dx, dy); canvas.scale(scale, scale)
    fun line(color: Int, width: Float) = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND; this.color = color; strokeWidth = width
    }
    for (mark in marks) {
        canvas.save()
        val m = mark.middle()
        if (mark.angle != 0f) canvas.rotate(Math.toDegrees(mark.angle.toDouble()).toFloat(), m.x, m.y)
        if (mark.placed) canvas.translate(m.x, m.y)
        when (mark) {
            is Mark.Stroke -> canvas.drawPath(linePath(mark.points), line(mark.color, mark.width).apply {
                if (mark.marker) { alpha = 90; strokeCap = Paint.Cap.SQUARE } else if (mark.pencil) alpha = 178
            })
            is Mark.Shape -> {
                val paint = line(mark.color, mark.width)
                val box = RectF(min(mark.a.x, mark.b.x), min(mark.a.y, mark.b.y), max(mark.a.x, mark.b.x), max(mark.a.y, mark.b.y))
                when (mark.kind) {
                    Tool.Rect -> canvas.drawRect(box, paint)
                    Tool.Oval -> canvas.drawOval(box, paint)
                    Tool.Bubble -> if (box.width() > 0 && box.height() > 0) canvas.drawPath(bubble(box), paint)
                    else -> {
                        canvas.drawLine(mark.a.x, mark.a.y, mark.b.x, mark.b.y, paint)
                        if (mark.kind == Tool.Arrow) {
                            val angle = atan2(mark.b.y - mark.a.y, mark.b.x - mark.a.x); val head = mark.width * 4
                            for (side in listOf(-0.5f, 0.5f)) canvas.drawLine(mark.b.x, mark.b.y, mark.b.x - head * cos(angle + side), mark.b.y - head * sin(angle + side), paint)
                        }
                    }
                }
            }
            is Mark.Label -> {
                val paint = lettering(mark.size, mark.font); val lines = mark.lines(); val high = paint.descent() - paint.ascent()
                val half = lines.maxOf { paint.measureText(it) } / 2
                paint.textAlign = when (mark.align) { Align.Left -> Paint.Align.LEFT; Align.Center -> Paint.Align.CENTER; Align.Right -> Paint.Align.RIGHT }
                val x = when (mark.align) { Align.Left -> -half; Align.Center -> 0f; Align.Right -> half }
                fun write() = lines.forEachIndexed { i, line -> canvas.drawText(line, x, high * (i - lines.size / 2f) - paint.ascent(), paint) }
                if (mark.ground == Ground.None && mark.wide > 0) Unit          // on an even area no edge is needed
                else if (mark.ground == Ground.None) {          // a thin edge, so it reads on any picture
                    paint.style = Paint.Style.STROKE; paint.strokeJoin = Paint.Join.ROUND; paint.strokeWidth = mark.size / 14
                    paint.color = if (mark.color == MARKUP_COLORS[1]) 0x8C000000.toInt() else 0x73FFFFFF
                    write()
                } else {
                    val h = mark.half(); val r = min(mark.size * 0.25f, h.height)
                    canvas.drawRoundRect(RectF(-h.width, -h.height, h.width, h.height), r, r, Paint(Paint.ANTI_ALIAS_FLAG).apply { color = mark.color; alpha = mark.ground.alpha })
                }
                paint.style = Paint.Style.FILL; paint.color = if (mark.ground == Ground.None) mark.color else writtenOn(mark.color)
                write()
            }
            is Mark.Sticker -> lettering(mark.size).let { canvas.drawText(mark.emoji, 0f, -(it.ascent() + it.descent()) / 2, it) }
            is Mark.Signature -> line(mark.color, mark.size / 22).let { paint -> for (s in mark.strokes) canvas.drawPath(linePath(s.map { it * mark.size }), paint) }
            is Mark.Lens -> {
                val r = mark.size / 2
                if (picture != null) {
                    canvas.save()
                    canvas.clipPath(Path().apply { addCircle(0f, 0f, r, Path.Direction.CW) })
                    canvas.drawColor(0xFFFFFFFF.toInt())
                    canvas.scale(2f, 2f)
                    canvas.drawBitmap(picture, -mark.at.x, -mark.at.y, Paint(Paint.FILTER_BITMAP_FLAG))
                    canvas.restore()
                }
                canvas.drawCircle(0f, 0f, r, line(0x59000000, mark.size / 22)); canvas.drawCircle(0f, 0f, r, line(0xFFFFFFFF.toInt(), mark.size / 32))
            }
        }
        canvas.restore()
    }
    canvas.restore()
}

// ------------------------------------------------------------------------------------------ marking up

/** Where the picture sits on the screen. */
data class Frame(val scale: Float, val dx: Float, val dy: Float) {
    fun toPicture(p: Offset) = Offset((p.x - dx) / scale, (p.y - dy) / scale)
    fun toScreen(p: Offset) = Offset(dx + p.x * scale, dy + p.y * scale)
}

/** Where words on a board break, as a part of its width. */
internal const val WIDE = 0.86f
internal const val HIGH = 0.94f
internal const val SMALLER = 0.95f

/** What is asked for on a layer of its own. [mark]: the one whose words are changed. */
data class Asking(val tool: Tool, val at: Offset, val mark: Int? = null)

/** The picture being marked up, with a way back for every step, and what the fingers do to it. [film]: the picture is the first one of a video, the
 *  marks lie over all of it; what changes the photo itself is left out. [words]: how large a new text is, in [unit]s. [board]: no picture, an area
 *  to write on (048a8652). */
class Drawing(first: Bitmap, val film: Boolean = false, private val words: Float = 9f, val board: Boolean = false) {
    private data class Step(val picture: Bitmap, val marks: List<Mark>)

    var picture by mutableStateOf(first); private set
    var marks by mutableStateOf(emptyList<Mark>()); private set
    var crop by mutableStateOf<RectF?>(null); private set
    var tool by mutableStateOf(Tool.Pen); private set
    /** The one with the frame. */
    var chosen by mutableStateOf<Int?>(null); private set
    /** Just being drawn. */
    var now by mutableStateOf<Mark?>(null); private set
    var asking by mutableStateOf<Asking?>(null)
    private var ownColor by mutableIntStateOf(MARKUP_COLORS[if (board) 1 else 2])
    private var ownThick by mutableFloatStateOf(1f)
    private var ownFont by mutableStateOf(Font.Classic)
    private var ownGround by mutableStateOf(Ground.None)
    private var ownAlign by mutableStateOf(Align.Center)
    private var ownSize by mutableFloatStateOf(1f)
    private var zoom by mutableFloatStateOf(1f)
    private var pan by mutableStateOf(Offset.Zero)
    private val before = mutableStateListOf<Step>()
    private val after = mutableStateListOf<Step>()

    val mark get() = chosen?.let { marks.getOrNull(it) }
    val canUndo get() = before.isNotEmpty() || crop != null
    val canRedo get() = after.isNotEmpty()
    /** A line's width: the same look on any picture size. */
    val unit get() = min(picture.width, picture.height) / 160f
    private val small get() = unit * 4
    private val large get() = 2f * max(picture.width, picture.height)

    // --- what it is like: the chosen one's, else the tool's

    val color get() = mark?.colour ?: ownColor
    val font get() = (mark as? Mark.Label)?.font ?: ownFont
    val ground get() = (mark as? Mark.Label)?.ground ?: ownGround
    val align get() = (mark as? Mark.Label)?.align ?: ownAlign
    /** How large the words are; 1: as they begin. */
    val size get() = (mark as? Mark.Label)?.let { it.size / unit / words } ?: ownSize
    val thick get() = when (val m = mark) { is Mark.Stroke -> m.width / unit / penOf(m); is Mark.Shape -> m.width / unit; else -> ownThick }
    val hasColor get() = mark?.let { it.colour != null } ?: (tool.pen || tool.shape || tool == Tool.Text || tool == Tool.Signature)
    val hasLine get() = mark?.let { !it.placed } ?: (tool.pen || tool.shape)
    val hasFont get() = mark?.let { it is Mark.Label } ?: (tool == Tool.Text)

    private fun penOf(m: Mark.Stroke) = pen(if (m.marker) Tool.Marker else if (m.pencil) Tool.Pencil else Tool.Pen)
    private fun pen(t: Tool) = when (t) { Tool.Marker -> 6f; Tool.Pencil -> 0.7f; else -> 1.6f }

    fun take(color: Int) {
        ownColor = color
        alter { when (it) { is Mark.Stroke -> it.copy(color = color); is Mark.Shape -> it.copy(color = color); is Mark.Label -> it.copy(color = color); is Mark.Signature -> it.copy(color = color); else -> it } }
    }

    fun take(font: Font) { ownFont = font; alter { if (it is Mark.Label) it.copy(font = font) else it } }

    fun take(ground: Ground) { ownGround = ground; alter { if (it is Mark.Label) it.copy(ground = ground) else it } }

    fun take(align: Align) { ownAlign = align; alter { if (it is Mark.Label) it.copy(align = align) else it } }

    /** The words this large; no larger than all of them have room for. */
    fun sized(size: Float, step: Boolean = true): Boolean { ownSize = size; return alter(step) { if (it is Mark.Label) fitted(it.copy(size = unit * words * size)) else it } }

    /** Several lines are as small as it takes for all of them to be seen. */
    private fun fitted(label: Mark.Label): Mark.Label {
        var now = label
        while (now.wide > 0 && 2 * now.half().height > picture.height * HIGH && now.size > unit) now = now.copy(size = now.size * SMALLER)
        return now
    }

    /** New words: on a board they break into lines, on a photo they stay one line and get smaller. */
    private fun fresh(text: String, at: Offset): Mark.Label {
        val new = Mark.Label(text.trim(), at, ownColor, unit * words * (if (board) ownSize else max(1f, ownThick)), font = ownFont, ground = ownGround, align = ownAlign)
        return if (board) fitted(new.copy(wide = picture.width * WIDE)) else new.copy(size = new.size * fitting(picture.width.toFloat(), 2 * new.half().width))
    }

    /** Other paper under the same words. */
    fun paper(next: Bitmap) { if (next === picture) return; remember(); picture = next }

    /** All that is written, for who cannot see it. */
    val said get() = marks.mapNotNull { (it as? Mark.Label)?.text ?: (it as? Mark.Sticker)?.emoji }.joinToString("\n")

    /** The words if nothing else was done to them: then they are sent as words, not as a picture. */
    val plain: String? get() = (marks.singleOrNull() as? Mark.Label)?.takeIf {
        it == fitted(Mark.Label(it.text, Offset(picture.width / 2f, picture.height / 2f), MARKUP_COLORS[1], unit * words, wide = picture.width * WIDE)) }?.text

    /** [step]: a slider makes one step for all its way. → has it changed something? */
    fun thicker(thick: Float, step: Boolean = true): Boolean {
        ownThick = thick
        return alter(step) { when (it) { is Mark.Stroke -> it.copy(width = unit * penOf(it) * thick); is Mark.Shape -> it.copy(width = unit * thick); else -> it } }
    }

    private fun alter(step: Boolean = true, how: (Mark) -> Mark): Boolean {
        val m = mark ?: return false; val next = how(m)
        if (next == m) return false
        if (step) remember()
        put(next); return true
    }

    // --- one step each

    private fun remember() {
        after.clear()
        before.add(Step(picture, marks))
        // a turned or cropped picture is kept whole, at most 8 of them (16 MB each)
        val pictures = before.map { it.picture }.distinct()
        if (pictures.size > 8) before.removeAll { it.picture === pictures[0] }
    }

    private fun put(mark: Mark) { val i = chosen ?: return; marks = marks.toMutableList().also { it[i] = mark } }

    /** Something new; what was set with a tap lies on the photo as a whole – a tap beside it would cut it in half. */
    fun add(new: Mark) {
        fun there(at: Offset) = inside(at, new.half(), picture.width.toFloat(), picture.height.toFloat())
        val mark = when (new) { is Mark.Label -> new.copy(at = there(new.at)); is Mark.Sticker -> new.copy(at = there(new.at)); is Mark.Lens -> new.copy(at = there(new.at)); else -> new }
        remember(); marks = marks + mark; chosen = if (mark is Mark.Stroke) null else marks.lastIndex
    }

    private fun step(from: MutableList<Step>, to: MutableList<Step>) {
        val i = chosen; val count = marks.size
        crop = null; if (tool == Tool.Crop) tool = Tool.Pen
        val last = from.removeLastOrNull() ?: return
        to.add(Step(picture, marks))
        if (last.picture !== picture) whole()
        picture = last.picture; marks = last.marks
        chosen = i.takeIf { marks.size == count }            // the frame stays on the same one, as far as it is there
    }

    fun undo() = step(before, after)
    fun redo() = step(after, before)
    fun grow(factor: Float): Boolean = alter { it.reshaped(factor, 0f, small, large) }
    fun letGo() { chosen = null }

    fun layer(front: Boolean) {
        val m = mark ?: return; val rest = marks.filterIndexed { i, _ -> i != chosen }
        remember(); marks = if (front) rest + m else listOf(m) + rest; chosen = if (front) rest.size else 0
    }

    fun remove() { val i = chosen ?: return; remember(); marks = marks.filterIndexed { n, _ -> n != i }; chosen = null }

    /** The answer to [asking] for words: new ones, or others for the mark. Without any it goes. */
    fun words(text: String) {
        val ask = asking ?: return; asking = null
        if (ask.mark == null) { if (text.isNotBlank()) add(fresh(text, ask.at)); return }
        chosen = ask.mark
        if (text.isBlank()) remove() else alter { if (it is Mark.Label) fitted(it.copy(text = text.trim())) else it }
    }

    fun turn() {
        applyCrop(); remember(); whole()
        marks = marks.map { it.withThePhoto(picture.height.toFloat()) }; picture = rotated(picture)
        if (tool == Tool.Crop) wholeCrop()
    }

    private fun wholeCrop() { crop = RectF(0f, 0f, picture.width.toFloat(), picture.height.toFloat()) }

    fun applyCrop() {
        val area = crop ?: return; crop = null
        val left = Math.round(area.left).coerceIn(0, picture.width - 1); val top = Math.round(area.top).coerceIn(0, picture.height - 1)
        val wide = Math.round(area.width()).coerceIn(1, picture.width - left); val high = Math.round(area.height()).coerceIn(1, picture.height - top)
        if (wide == picture.width && high == picture.height) return
        remember(); whole()
        picture = Bitmap.createBitmap(picture, left, top, wide, high); marks = marks.map { it.moved(Offset(-left.toFloat(), -top.toFloat())) }
    }

    fun choose(next: Tool) {
        if (tool == Tool.Crop && next != Tool.Crop) applyCrop()
        tool = next; chosen = null
        val middle = Offset(picture.width / 2f, picture.height / 2f)
        when (next) {
            Tool.Crop -> { whole(); wholeCrop() }
            Tool.Lens -> add(Mark.Lens(middle, unit * 50))              // into the middle, from there it can be moved
            Tool.Signature -> asking = Asking(next, middle)
            else -> {}
        }
    }

    /** Straight to writing, into the middle. */
    fun write() { choose(Tool.Text); asking = Asking(Tool.Text, Offset(picture.width / 2f, picture.height / 2f)) }

    /** To go on with it and still be able to give it up. */
    fun copy() = Drawing(picture, film, words, board).also { it.marks = marks; it.before.addAll(before); it.after.addAll(after); it.tool = if (tool == Tool.Crop) Tool.Pen else tool
        it.ownColor = ownColor; it.ownThick = ownThick; it.ownFont = ownFont; it.ownGround = ownGround; it.ownAlign = ownAlign; it.ownSize = ownSize }

    /** Only the marks, on nothing, as large as the picture: to be laid over a film. */
    fun overlay(): Bitmap = Bitmap.createBitmap(picture.width, picture.height, Bitmap.Config.ARGB_8888).also { paintMarks(Canvas(it), marks) }

    fun finished(): Bitmap { applyCrop(); return flatten(picture, marks) }

    // --- the fingers

    fun frame(width: Float, height: Float): Frame {
        val scale = min(width / picture.width, height / picture.height) * zoom
        val roomX = max(0f, picture.width * scale - width) / 2; val roomY = max(0f, picture.height * scale - height) / 2
        return Frame(scale, (width - picture.width * scale) / 2 + pan.x.coerceIn(-roomX, roomX), (height - picture.height * scale) / 2 + pan.y.coerceIn(-roomY, roomY))
    }

    private fun whole() { zoom = 1f; pan = Offset.Zero }

    /** What lies there, the topmost first: whose line or frame is met; [hollow]: else the shape around this place. */
    fun find(p: Offset, hollow: Boolean = true, kinds: (Mark) -> Boolean = { true }): Int? {
        val order = marks.indices.reversed().filter { kinds(marks[it]) }
        return order.firstOrNull { marks[it].touches(p, unit * 4) } ?: order.firstOrNull { hollow && marks[it] is Mark.Shape && !marks[it].twoEnds && marks[it].holds(p) }
    }

    /** Found by a tap with any pen; not the strokes, or no „i“ would get its dot. */
    fun findQuick(p: Offset): Int? = find(p, hollow = false) { it !is Mark.Stroke }

    private fun over(m: Mark, p: Offset) = if (m.twoEnds) m.touches(p, unit * 3) else m.holds(p, unit * 3)

    private class Hold(val chosen: Int?, val at: Offset, val first: Offset) {
        var handle: Handle? = null; var mark: Mark? = null; var corner = -1; var rubs = false; var stepped = false; var far = false; var letGo = false
        var spread = 0f; var turned = 0f
    }

    private var hold: Hold? = null

    /** A finger comes down at [at]. [grip]: so near a handle is on it. */
    fun begin(at: Offset, frame: Frame, grip: Float) {
        val p = frame.toPicture(at); val was = mark
        val h = Hold(chosen, at, p).also { hold = it }
        now = null
        if (was != null) {
            val near = was.handles().mapValues { (frame.toScreen(it.value) - at).getDistance() }.minBy { it.value }
            // on something small the middle belongs to moving it
            if (near.value < grip && near.value <= (frame.toScreen(was.middle()) - at).getDistance()) { h.handle = near.key; h.mark = was; return }
        }
        when {
            tool == Tool.Crop -> crop?.let { c -> h.corner = listOf(c.left to c.top, c.right to c.top, c.left to c.bottom, c.right to c.bottom).withIndex().minBy { (_, v) -> hypot(v.first - p.x, v.second - p.y) }.index }
            tool == Tool.Rubber -> { h.rubs = true; chosen = null; rub(p) }
            tool == Tool.Select || tool.places -> {
                var found = if (tool == Tool.Select) find(p) else find(p) { it.placed }          // a text goes into a frame
                if (was != null && (found == null || tool.places) && over(was, p)) found = chosen
                h.letGo = was != null && found == null                                            // a tap beside it only takes the frame away
                chosen = found; h.mark = mark
            }
            was != null && over(was, p) -> h.mark = was                                           // just drawn: into its place, before the next one
            else -> {
                chosen = null
                now = if (tool.pen) Mark.Stroke(listOf(p), ownColor, unit * pen(tool) * ownThick, tool == Tool.Marker, tool == Tool.Pencil) else Mark.Shape(tool, p, p, ownColor, unit * ownThick)
            }
        }
    }

    private fun rub(p: Offset) {
        val i = marks.indices.reversed().firstOrNull { marks[it].touches(p, unit * 3) } ?: return
        hold?.let { if (!it.stepped) remember(); it.stepped = true }                              // one step back brings all it took
        marks = marks.filterIndexed { n, _ -> n != i }
    }

    /** [slop]: up to here it is a tap. */
    fun go(at: Offset, frame: Frame, slop: Float) {
        val h = hold ?: return; val p = frame.toPicture(at)
        h.far = h.far || (at - h.at).getDistance() >= slop
        when (val m = now) {
            is Mark.Stroke -> { if (p != m.points.last()) now = m.copy(points = m.points + p); return }
            is Mark.Shape -> { now = m.copy(b = if (tool == Tool.Line) straight(m.a, p) else p); return }
            else -> {}
        }
        if (h.rubs) { rub(p); return }
        if (h.corner >= 0) { if (h.far) dragCrop(h.corner, p); return }
        val m = h.mark ?: return
        if (!h.far) return
        if (!h.stepped) { remember(); h.stepped = true }
        put(h.handle?.let { m.pulled(it, h.first, p, small, large) } ?: m.moved(p - h.first))      // always from what it was, so nothing adds up on the way
    }

    private fun dragCrop(corner: Int, p: Offset) {
        val c = RectF(crop ?: return); val least = min(picture.width, picture.height) / 10f
        if (corner == 0 || corner == 2) c.left = p.x.coerceIn(0f, c.right - least) else c.right = p.x.coerceIn(c.left + least, picture.width.toFloat())
        if (corner < 2) c.top = p.y.coerceIn(0f, c.bottom - least) else c.bottom = p.y.coerceIn(c.top + least, picture.height.toFloat())
        crop = c
    }

    /** The finger rests: what lies there is taken, also a stroke, and goes with it. → is there something? */
    fun rest(): Boolean {
        val h = hold ?: return false
        if (h.far || h.stepped || h.handle != null || h.corner >= 0 || h.rubs) return false
        val found = find(h.first) ?: return false
        now = null; chosen = found; h.mark = mark; return true
    }

    /** The last finger is gone. [twice]: the second tap at this place. */
    fun end(at: Offset, frame: Frame, twice: Boolean) {
        val h = hold ?: return; hold = null
        val drawn = now; now = null
        val quick = if (drawn != null && !h.far) findQuick(h.first) else null
        when {
            quick != null -> chosen = quick                               // a tap on something chooses it, whatever the tool
            drawn is Mark.Stroke || drawn != null && h.far -> add(drawn)
            drawn != null || h.far || h.rubs || h.corner >= 0 -> {}
            mark is Mark.Label && twice -> asking = Asking(Tool.Text, h.first, chosen)
            h.mark != null || h.letGo || !tool.places -> {}
            tool == Tool.Lens -> add(Mark.Lens(h.first, unit * 50))
            // the first words on an empty area stand in its middle, wherever it was tapped
            else -> asking = Asking(tool, if (board && marks.isEmpty()) Offset(picture.width / 2f, picture.height / 2f) else h.first)
        }
    }

    /** What the finger began does not count: a second one came, or the gesture was taken away. */
    fun cancel() {
        val h = hold ?: return; hold = null; now = null
        if (h.stepped) { before.removeLastOrNull()?.let { marks = it.marks } }
        chosen = h.chosen
    }

    /** Two fingers since [begin]: larger, turned and moved – the chosen one, else the view of the photo. All since the two are down. */
    fun beginTwo(at: Offset, frame: Frame) {
        cancel()
        hold = Hold(chosen, at, frame.toPicture(at)).also { it.mark = mark; it.spread = zoom; it.corner = -1 }
        panned = pan
    }

    private var panned = Offset.Zero

    fun goTwo(at: Offset, factor: Float, turn: Float, frame: Frame, width: Float, height: Float) {
        val h = hold ?: return; val m = h.mark
        if (m != null) {
            if (!h.stepped) { remember(); h.stepped = true }
            val turned = if (m.twoEnds) turn else snapped(m.angle + turn) - m.angle
            put(m.reshaped(factor, turned, small, large).moved(frame.toPicture(at) - h.first))
        } else if (tool != Tool.Crop) {
            zoom = (h.spread * factor).coerceIn(1f, 8f)
            // the place between the fingers stays between them
            val scale = min(width / picture.width, height / picture.height) * zoom
            val roomX = max(0f, picture.width * scale - width) / 2; val roomY = max(0f, picture.height * scale - height) / 2
            pan = Offset((at.x - h.first.x * scale - (width - picture.width * scale) / 2).coerceIn(-roomX, roomX), (at.y - h.first.y * scale - (height - picture.height * scale) / 2).coerceIn(-roomY, roomY))
        }
    }

    fun endTwo() { hold = null }
}
