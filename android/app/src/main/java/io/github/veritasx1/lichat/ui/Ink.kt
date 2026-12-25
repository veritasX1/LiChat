package io.github.veritasx1.lichat.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.animation.core.withInfiniteAnimationFrameNanos
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Paint
import androidx.compose.ui.graphics.drawscope.ContentDrawScope
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.PointerEventType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.TextRange
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.random.Random

/** Spoilers and invisible ink uncovered by a tap. They cover themselves again after a while and when the conversation is left (07ecc820, like iOS). */
object SpoilerShown {
    val ids = mutableStateListOf<String>()
    private val main by lazy { android.os.Handler(android.os.Looper.getMainLooper()) }

    /** Eight seconds, longer for a text that takes longer to read. */
    fun millis(length: Int): Long = (8_000L + (length - 60).coerceAtLeast(0) * 60L).coerceAtMost(60_000L)

    fun show(id: String, length: Int) {
        if (id in ids) return
        ids.add(id)
        main.postDelayed({ ids.remove(id) }, millis(length))
    }

    fun clear() { main.removeCallbacksAndMessages(null); ids.clear() }
}

/** The grains over one covered text: how far it is uncovered ([open] 0 … 1), where the finger came down. */
class Ink internal constructor(internal val moving: Boolean, shown: Boolean) {
    internal val open = Animatable(if (shown) 1f else 0f)
    internal var time by mutableFloatStateOf(Random.nextFloat() * 60f)        // no two bubbles in step
    internal var tap: Offset? = null
    internal var layout by mutableStateOf<TextLayoutResult?>(null)
    /** While this is false the letters are not even drawn – nothing for a screenshot to find. */
    val letters by derivedStateOf { open.value > 0f }
    internal var areas = emptyList<Rect>()
    internal var areasOf: TextLayoutResult? = null
    internal val paint = android.graphics.Paint()
}

private const val LAYERS = 8
private const val TILE = 96f                       // dp; a layer repeats after this much, the layers never move together
private const val PER_LAYER = 460                  // grains on a tile – together one on 2.5 dp²
private const val FRAME = 66L                      // ms between two pictures: at this calm pace a grain moves about a pixel in it; each picture
                                                   // costs the render thread the same, however little is drawn (32 % CPU at 50 ms on a phone)

/** The layers' tiles, drawn once for the whole app: only how dense a grain is, its colour comes with the paint. As on Ubuntu
 *  (ink.py) the graphics card moves them – thousands of single grains in every frame cost 228 % CPU (07ecc820). */
private object InkTiles {
    private var density = 0f
    private var shaders = emptyList<android.graphics.BitmapShader>()

    fun of(density: Float): List<android.graphics.BitmapShader> {
        if (density != this.density) {
            this.density = density
            shaders = List(LAYERS) { layer ->
                val r = Random(layer)
                val side = (TILE * density).roundToInt()
                val tile = android.graphics.Bitmap.createBitmap(side, side, android.graphics.Bitmap.Config.ALPHA_8)
                val canvas = android.graphics.Canvas(tile)
                val paint = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG)
                repeat(PER_LAYER) {
                    val x = r.nextFloat() * side; val y = r.nextFloat() * side; val size = (0.42f + 0.34f * r.nextFloat()) * density
                    paint.alpha = (255 * (0.7f + 0.3f * r.nextFloat())).toInt()
                    for (dx in -1..1) for (dy in -1..1) {      // a grain over the edge goes on at the other side
                        val a = x + dx * side; val b = y + dy * side
                        if (a > -size && a < side + size && b > -size && b < side + size) canvas.drawCircle(a, b, size, paint)
                    }
                }
                android.graphics.BitmapShader(tile, android.graphics.Shader.TileMode.REPEAT, android.graphics.Shader.TileMode.REPEAT)
            }
        }
        return shaders
    }
}

@Composable
fun rememberInk(revealed: Boolean): Ink {
    val moving = motionAllowed()
    val ink = remember { Ink(moving, revealed) }
    LaunchedEffect(revealed) {
        ink.open.animateTo(if (revealed) 1f else 0f, tween(if (!moving) 220 else if (revealed) 750 else 550, easing = LinearEasing))
    }
    // Only while grains are to be seen; it rests with the window (app in the background) and ends with the row (scrolled
    // away). Only the drawing reads the time – nothing is laid out or composed again. All bubbles wake at the same
    // moments, so the screen draws them together in one frame, not each in its own.
    val covered by remember { derivedStateOf { ink.open.value < 1f } }
    if (moving && covered) LaunchedEffect(Unit) {
        var last = 0L
        while (true) {
            withInfiniteAnimationFrameNanos { now ->
                if (last != 0L) ink.time += ((now - last) / 1e9f).coerceAtMost(0.1f)
                last = now
            }
            kotlinx.coroutines.delay(FRAME - android.os.SystemClock.uptimeMillis() % FRAME)
        }
    }
    return ink
}

/** Draws the grains over [ranges] of the text. Goes right around the text, inside its padding; [Ink.layout] comes from onTextLayout. */
fun Modifier.ink(ink: Ink, ranges: List<TextRange>, color: Color): Modifier = this
    .pointerInput(ink) {                           // only looks where the finger comes down – they fly away from there
        awaitPointerEventScope { while (true) {
            val e = awaitPointerEvent(PointerEventPass.Initial)
            if (e.type == PointerEventType.Press) ink.tap = e.changes.first().position
        } }
    }
    // Covered, the finished picture is kept: scrolling moves it at the screen's full pace, it is drawn anew only 15 times a
    // second. Flying apart the grains leave these bounds – then without.
    .graphicsLayer { compositingStrategy = if (ink.letters) CompositingStrategy.Auto else CompositingStrategy.Offscreen }
    .drawWithContent {
        val layout = ink.layout
        val open = ink.open.value
        if (open >= 1f || layout == null) { if (open >= 1f || ranges.isEmpty()) drawContent(); return@drawWithContent }
        if (ink.areasOf !== layout) { ink.areas = inkAreas(layout, ranges); ink.areasOf = layout }     // once, not in every frame
        val areas = ink.areas
        if (open == 0f) drawContent()              // the covered letters in it are transparent already
        else {
            // the letters fade in where they were covered, everything else stays as it is
            val hide = (1f - (open - 0.15f) / 0.7f).coerceIn(0f, 1f)
            drawIntoCanvas { canvas ->
                canvas.saveLayer(Rect(Offset.Zero, size), Paint())
                drawContent()
                for (a in areas) drawRect(Color.Black.copy(alpha = hide), a.topLeft - Offset(1f, 0f), Size(a.width + 2f, a.height), blendMode = BlendMode.DstOut)
                canvas.restore()
            }
        }
        grains(ink, areas, color, open)
    }
    .graphicsLayer()                               // the text is recorded once, not with every picture of the grains

/** The covered text line by line. */
fun inkAreas(layout: TextLayoutResult, ranges: List<TextRange>): List<Rect> = ranges.flatMap { r ->
    (0 until layout.lineCount).mapNotNull { line ->
        val from = maxOf(r.start, layout.getLineStart(line)); val to = minOf(r.end, layout.getLineEnd(line, visibleEnd = true))
        if (from >= to) null else layout.getPathForRange(from, to).getBounds().takeIf { it.width > 0f }
    }
}

private fun ContentDrawScope.grains(ink: Ink, areas: List<Rect>, color: Color, open: Float) {
    val tiles = InkTiles.of(density)
    val t = ink.time
    val flight = if (ink.moving) 1f - (1f - open) * (1f - open) else 0f
    val from = ink.tap ?: areas.firstOrNull()?.center ?: Offset.Zero
    val paint = ink.paint
    drawIntoCanvas { c ->
        val canvas = c.nativeCanvas
        val whole = if (flight > 0f) canvas.saveLayer(-20f * density, -20f * density, size.width + 20f * density, size.height + 20f * density, null) else -1
        for (k in 0 until LAYERS) {
            val turn = k * 2.399f; val pace = 0.7f + 0.6f * ((k * 5) % LAYERS) / LAYERS          // golden angle: no two in step
            // mostly dim, now and then a bright flash – that is the glitter
            val wave = 0.5f + 0.5f * sin(t * pace * 3f + turn)
            paint.shader = tiles[k]
            paint.color = color.copy(alpha = color.alpha * (0.32f + 0.68f * wave * wave) * (1f - open)).toArgb()
            val dx = (5f * sin(t * pace * 0.55f + turn) + 3f * sin(t * pace * 0.9f + 2f * turn)) * density
            val dy = (5f * sin(t * pace * 0.5f + 3f * turn) + 3f * sin(t * pace * 0.8f + turn)) * density
            val edge = (k % 4 - 1.5f) * 0.8f * density         // the layers end at slightly different places: a soft edge
            val saved = canvas.save()
            if (flight > 0f) { val grow = 1f + flight * (0.2f + 0.7f * k / LAYERS); canvas.scale(grow, grow, from.x, from.y) }
            canvas.translate(dx, dy)
            for (a in areas) canvas.drawRect(a.left - edge - dx, a.top - edge - dy, a.right + edge - dx, a.bottom + edge - dy, paint)
            canvas.restoreToCount(saved)
        }
        if (whole >= 0) {
            // driven apart: around the finger it is empty first, and that place grows over the whole bubble
            val far = maxOf(from.x, size.width - from.x) + maxOf(from.y, size.height - from.y)
            val hole = (flight * far * 1.3f).coerceAtLeast(1f)
            drawCircle(Brush.radialGradient(0f to Color.Black, 0.55f to Color.Black, 1f to Color.Transparent, center = from, radius = hole), hole, from, blendMode = BlendMode.DstOut)
            canvas.restoreToCount(whole)
        }
    }
}
