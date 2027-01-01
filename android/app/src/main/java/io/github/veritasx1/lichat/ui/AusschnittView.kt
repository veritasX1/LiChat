package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Crop
import io.github.veritasx1.lichat.core.Pictures
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlin.math.roundToInt

private val KEPT = listSaver<Crop, Double>({ listOf(it.x, it.y, it.zoom) }, { Crop(it[0], it[1], it[2]) })

/** „Bewegen und skalieren“ (afaa478e): the photo under a circle, before it becomes a profile picture. [read] gives the file. */
@Composable
fun CropScreen(key: Any, read: () -> ByteArray, onProblem: (Throwable) -> Unit, onCancel: () -> Unit, onDone: (ByteArray, Crop) -> Unit) {
    var photo by remember(key) { mutableStateOf<Pair<ByteArray, android.graphics.Bitmap>?>(null) }
    var crop by rememberSaveable(key.toString(), stateSaver = KEPT) { mutableStateOf(Crop()) }
    LaunchedEffect(key) { try { photo = withContext(Dispatchers.IO) { read().let { it to Pictures.forMarkup(it) } } } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Throwable) { onProblem(e) } }
    androidx.activity.compose.BackHandler(onBack = onCancel)
    Column(Modifier.wholeScreen("Ausschnitt").background(Color.Black).windowInsetsPadding(WindowInsets.systemBars), horizontalAlignment = Alignment.CenterHorizontally) {
        BasicText("Bewegen und skalieren", style = style(17f, 600, Color.White), modifier = Modifier.padding(16.dp).semantics { heading() })
        val shown = photo
        if (shown == null) Box(Modifier.weight(1f)) else CropCanvas(shown.second, crop, { crop = it(crop) }, Modifier.weight(1f).fillMaxWidth().clipToBounds())
        Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 12.dp), horizontalArrangement = Arrangement.SpaceBetween) {
            TextButton("Abbrechen", Color.White, onClick = onCancel)
            TextButton("Fertig", palette().accentOnBlack, 600, enabled = shown != null) { shown?.let { onDone(it.first, crop) } }
        }
    }
}

@Composable
private fun CropCanvas(photo: android.graphics.Bitmap, crop: Crop, onCrop: ((Crop) -> Crop) -> Unit, modifier: Modifier) {
    val wide = photo.width; val high = photo.height; val image = remember(photo) { photo.asImageBitmap() }
    val latest by rememberUpdatedState(onCrop)
    fun act(name: String, how: (Crop) -> Crop) = CustomAccessibilityAction(name) { latest(how); true }
    Canvas(modifier.semantics {
        contentDescription = "Bildausschnitt"
        customActions = listOf(act("Vergrößern") { it.larger(wide, high, 1.2) }, act("Verkleinern") { it.larger(wide, high, 1 / 1.2) },
            act("Nach links") { it.moved(wide, high, -.1, 0.0) }, act("Nach rechts") { it.moved(wide, high, .1, 0.0) },
            act("Nach oben") { it.moved(wide, high, 0.0, -.1) }, act("Nach unten") { it.moved(wide, high, 0.0, .1) })
    }.pointerInput(photo) {
        detectTransformGestures { at, pull, by, _ ->
            val circle = across(size.width.toFloat(), size.height.toFloat()).toDouble()
            // the fingers were at [at] − [pull]: what was under them comes along
            val from = at - pull - Offset(size.width / 2f, size.height / 2f)
            latest { it.larger(wide, high, by.toDouble(), from.x / circle, from.y / circle).moved(wide, high, pull.x / circle, pull.y / circle) }
        }
    }) {
        val circle = across(size.width, size.height); val scale = circle / crop.side(wide, high)
        drawImage(image, dstOffset = IntOffset((size.width / 2 - crop.x * wide * scale).roundToInt(), (size.height / 2 - crop.y * high * scale).roundToInt()),
            dstSize = IntSize((wide * scale).roundToInt(), (high * scale).roundToInt()), filterQuality = androidx.compose.ui.graphics.FilterQuality.Medium)
        val hole = Rect(center, circle / 2)
        drawPath(Path().apply { fillType = PathFillType.EvenOdd; addRect(Rect(Offset.Zero, Size(size.width, size.height))); addOval(hole) }, Color(0x99000000))
        drawCircle(Color.White, circle / 2, style = Stroke(1.dp.toPx()))
    }
}

/** How wide the circle is in what there is. */
private fun across(wide: Float, high: Float) = (minOf(wide, high) * 0.92f).coerceAtLeast(1f)
