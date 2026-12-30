package io.github.veritasx1.lichat.ui

import li.material.liAbdunkeln
import li.material.liBlattFlaeche
import li.material.liDialogFlaeche
import android.graphics.Bitmap
import android.graphics.Paint
import android.graphics.RectF
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.drag
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.selection.selectable
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.systemGestureExclusion
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Pictures

val MARKUP_COLORS = listOf(0xFF000000, 0xFFFFFFFF, 0xFFFF3B30, 0xFFFFCC00, 0xFF34C759, 0xFF007AFF).map { it.toInt() }
private val COLOR_NAMES = listOf("Schwarz", "Weiß", "Rot", "Gelb", "Grün", "Blau")
private val WIDTHS = listOf("Dünn" to 0.5f, "Mittel" to 1f, "Dick" to 2.2f)

/** The picture with its marks, cropped – ready to be sent as a photo (no metadata: a new bitmap). */
fun flatten(picture: Bitmap, marks: List<Mark>, crop: RectF? = null): Bitmap {
    val out = picture.copy(Bitmap.Config.ARGB_8888, true)
    paintMarks(android.graphics.Canvas(out), marks, picture = picture)
    val area = crop ?: return out
    val left = area.left.toInt().coerceIn(0, out.width - 1); val top = area.top.toInt().coerceIn(0, out.height - 1)
    return Bitmap.createBitmap(out, left, top, (area.width().toInt()).coerceIn(1, out.width - left), (area.height().toInt()).coerceIn(1, out.height - top))
}

fun rotated(picture: Bitmap): Bitmap =
    Bitmap.createBitmap(picture, 0, 0, picture.width, picture.height, android.graphics.Matrix().apply { postRotate(90f) }, true)

/** „Markieren“ before a photo leaves (4fb76dfd), like Apple's Markup. Everything on the photo can be taken hold of again and changed (dfac119b):
 *  the work is done in [Drawing], here is what is seen. Only on the phone, no AI. */
@Composable
fun MarkupEditor(bytes: ByteArray, onCancel: () -> Unit, onDone: (ByteArray) -> Unit) {
    val drawing = remember(bytes) { runCatching { Drawing(Pictures.forMarkup(bytes)) }.getOrNull() } ?: run {
        androidx.compose.runtime.LaunchedEffect(Unit) { onCancel() }       // not a picture LiChat can read
        return
    }
    var working by remember(drawing) { mutableStateOf(false) }
    if (working) androidx.compose.runtime.LaunchedEffect(drawing) {          // a large photo takes its time: the screen must not stand still for it (6a5c76fd)
        val made = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) { runCatching { Pictures.encode(drawing.finished()) }.getOrNull() }
        if (made != null) onDone(made) else working = false
    }
    MarkupScreen(drawing, onCancel, working) { working = true }
}

@Composable
fun MarkupScreen(drawing: Drawing, onCancel: () -> Unit, working: Boolean = false, onDone: () -> Unit) {
    val colors = palette()
    // what was drawn goes only when somebody says so (464e5feb): a stroke that began at the edge is Android's „back“
    val began = remember(drawing) { drawing.marks.toList() to drawing.picture }
    var asked by remember(drawing) { mutableStateOf(false) }
    val leave = { if (working) Unit else if (drawing.crop != null || drawing.picture !== began.second || drawing.marks.toList() != began.first) asked = true else onCancel() }
    androidx.activity.compose.BackHandler { if (drawing.asking != null) drawing.asking = null else if (drawing.mark != null) drawing.letGo() else leave() }
    Column(Modifier.fillMaxSize().background(Color.Black).windowInsetsPadding(WindowInsets.systemBars)) {
        Row(Modifier.fillMaxWidth().height(barHeight(52.dp)).padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.weight(1f)) { TextButton("Abbrechen", Color.White, onClick = leave) }
            IconButton(Glyph.Undo, "Rückgängig", if (drawing.canUndo) Color.White else Color(0x59FFFFFF)) { drawing.undo() }
            IconButton(Glyph.Redo, "Wiederholen", if (drawing.canRedo) Color.White else Color(0x59FFFFFF)) { drawing.redo() }
            Box(Modifier.weight(1f), contentAlignment = Alignment.CenterEnd) {
                if (working) BasicText("Wird fertig …", style = style(17f, 400, Color(0xB3FFFFFF)), maxLines = 1, modifier = Modifier.padding(horizontal = 8.dp))
                else TextButton("Fertig", colors.accentOnBlack, 600, onClick = onDone)
            }
        }
        MarkupCanvas(drawing, Modifier.weight(1f).fillMaxWidth().clipToBounds().systemGestureExclusion())
        // Rows that stay as high as they are, so the photo does not jump when something is chosen
        Row(Modifier.fillMaxWidth().height(44.dp).horizontalScroll(rememberScrollState()).padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            val mark = drawing.mark
            if (mark == null) BasicText(if (drawing.marks.isEmpty() || drawing.tool == Tool.Crop) "" else if (drawing.tool == Tool.Rubber) "Fahr über ein Element, um es wegzunehmen"
                else if (drawing.tool == Tool.Select) "Tipp auf ein Element, um es zu ändern" else "Mit „Auswählen“ änderst du, was schon auf dem ${if (drawing.film) "Clip" else "Foto"} ist",
                style = style(13f, 400, Color(0xB3FFFFFF)), modifier = Modifier.padding(horizontal = 12.dp))
            else {
                if (mark is Mark.Label) TextButton("Ändern", Color.White) { drawing.asking = Asking(Tool.Text, mark.at, drawing.chosen) }
                TextButton("Kleiner", Color.White) { drawing.grow(1 / 1.2f) }
                TextButton("Größer", Color.White) { drawing.grow(1.2f) }
                TextButton("Löschen", Color(0xFFFF6961)) { drawing.remove() }
                TextButton("Nach vorne", Color.White) { drawing.layer(true) }
                TextButton("Nach hinten", Color.White) { drawing.layer(false) }
            }
        }
        Row(Modifier.fillMaxWidth().height(44.dp).horizontalScroll(rememberScrollState()).padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            @Composable
            fun Choice(name: String, on: Boolean, onClick: () -> Unit, content: @Composable () -> Unit) =
                Box(Modifier.size(width = 38.dp, height = 44.dp).clip(RoundedCornerShape(10.dp)).selectable(on, role = Role.RadioButton, onClick = onClick).semantics { contentDescription = name },
                    contentAlignment = Alignment.Center) { content() }
            if (drawing.hasColor) MARKUP_COLORS.forEachIndexed { i, c ->
                val on = c == drawing.color
                Choice(COLOR_NAMES[i], on, { drawing.take(c) }) {
                    Box(Modifier.size(30.dp).border(if (on) 2.5.dp else 0.dp, if (on) Color.White else Color.Transparent, CircleShape), contentAlignment = Alignment.Center) {          // a ring with a gap: seen around any colour
                        Box(Modifier.size(if (on) 20.dp else 26.dp).clip(CircleShape).background(Color(c)).border(1.dp, Color(0x66FFFFFF), CircleShape))
                    }
                }
            }
            if (drawing.hasLine) WIDTHS.forEachIndexed { i, (name, thick) ->
                val on = kotlin.math.abs(thick / drawing.thick - 1) < 0.05f
                Choice(name, on, { drawing.thicker(thick) }) { Box(Modifier.size((6 + 6 * i).dp).clip(CircleShape).background(if (on) colors.accentOnBlack else Color.White)) }
            }
        }
        Row(Modifier.fillMaxWidth().height(44.dp).horizontalScroll(rememberScrollState()).padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            @Composable
            fun Look(name: String, on: Boolean, onClick: () -> Unit, content: @Composable () -> Unit) =
                Box(Modifier.height(44.dp).clip(RoundedCornerShape(10.dp)).selectable(on, role = Role.RadioButton, onClick = onClick).semantics(mergeDescendants = true) { contentDescription = name }.padding(horizontal = 9.dp),
                    contentAlignment = Alignment.Center) { content() }
            if (drawing.hasFont) {
                Ground.entries.forEach { g ->
                    val on = g == drawing.ground
                    Look(g.title, on, { drawing.take(g) }) {
                        Box(Modifier.size(28.dp).border(if (on) 2.dp else 0.dp, if (on) colors.accentOnBlack else Color.Transparent, RoundedCornerShape(8.dp)).padding(3.dp).clip(RoundedCornerShape(5.dp))
                            .background(Color.White.copy(alpha = g.alpha / 255f)), contentAlignment = Alignment.Center) { BasicText("A", style = style(15f, 700, if (g == Ground.None) Color.White else Color.Black)) }
                    }
                }
                Font.entries.forEach { f ->          // each in itself
                    Look(f.title, f == drawing.font, { drawing.take(f) }) {
                        BasicText(f.title, maxLines = 1, style = style(17f, 400, if (f == drawing.font) colors.accentOnBlack else Color.White).copy(fontFamily = androidx.compose.ui.text.font.FontFamily(f.face)))
                    }
                }
            }
        }
        val tools = rememberScrollState()
        androidx.compose.runtime.LaunchedEffect(drawing.tool) { if (drawing.tool == Tool.Select) tools.animateScrollTo(0) }          // a quick tap on something chose it
        Row(Modifier.fillMaxWidth().horizontalScroll(tools).padding(horizontal = 8.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            @Composable
            fun Chip(title: String, spoken: String, on: Boolean, onClick: () -> Unit) =
                BasicText(title, style = style(15f, 600, if (on) Color.Black else Color.White), modifier = Modifier.clip(RoundedCornerShape(18.dp))
                    .background(if (on) Color.White else Color(0x33FFFFFF)).clickable(role = Role.Button, onClick = onClick)
                    .semantics { if (spoken != title) contentDescription = spoken; selected = on }.padding(horizontal = 12.dp, vertical = 9.dp))
            Tool.entries.filter { !drawing.film || it != Tool.Lens && it != Tool.Crop }.forEach { t -> Chip(t.title, t.spoken, t == drawing.tool) { drawing.choose(t) } }
            if (!drawing.film) Chip("Drehen", "Drehen", false) { drawing.turn() }
        }
    }
    if (working) Box(Modifier.fillMaxSize().pointerInput(Unit) { awaitPointerEventScope { while (true) awaitPointerEvent().changes.forEach { it.consume() } } })
    if (asked) SureCard("Markierungen verwerfen?", "Was du auf ${if (drawing.film) "dem Clip" else "dem Foto"} gezeichnet oder geändert hast, geht verloren.", "Verwerfen", "Weiter bearbeiten", { asked = false }, colors.red) { asked = false; onCancel() }
    li.material.LiErscheinen(drawing.asking?.takeIf { it.tool == Tool.Text }, li.material.LiAuftrittArt.DIALOG) { ask ->
        val old = ask.mark?.let { drawing.marks.getOrNull(it) as? Mark.Label }?.text.orEmpty()
        var typed by remember(ask) { mutableStateOf(androidx.compose.ui.text.input.TextFieldValue(old, androidx.compose.ui.text.TextRange(old.length))) }
        val focus = remember { androidx.compose.ui.focus.FocusRequester() }
        androidx.compose.runtime.LaunchedEffect(ask) { runCatching { focus.requestFocus() } }
        Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x99000000)).imePadding(), contentAlignment = Alignment.Center) {
            Column(Modifier.liDialogFlaeche().padding(24.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell).padding(16.dp)) {
                BasicTextField(typed, { typed = it }, singleLine = true, textStyle = style(22f, 400, colors.label).copy(fontFamily = androidx.compose.ui.text.font.FontFamily(drawing.font.face)), cursorBrush = SolidColor(colors.accent),
                    modifier = Modifier.fillMaxWidth().focusRequester(focus).semantics { contentDescription = "Text" },
                    decorationBox = { inner -> Box { if (typed.text.isEmpty()) BasicText("Text", style = style(20f, 400, colors.placeholder)); inner() } })
                Row(Modifier.fillMaxWidth().padding(top = 12.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                    TextButton("Abbrechen", colors.accent) { drawing.asking = null }
                    TextButton(if (ask.mark != null) "Übernehmen" else "Hinzufügen", colors.accent, 600) { drawing.words(typed.text) }
                }
            }
        }
    }
    li.material.LiErscheinen(drawing.asking?.takeIf { it.tool == Tool.Signature }, li.material.LiAuftrittArt.DIALOG) { ask ->
        val strokes = remember(ask) { mutableStateListOf<List<Offset>>() }
        val ink = drawing.color.let { if (it == MARKUP_COLORS[1] || it == MARKUP_COLORS[3]) MARKUP_COLORS[0] else it }           // on white paper
        Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x99000000)), contentAlignment = Alignment.Center) {
            Column(Modifier.liDialogFlaeche().padding(16.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell).padding(16.dp)) {
                BasicText("Schreib mit dem Finger oder einem Stift. LiChat speichert die Unterschrift nicht.", style = style(13f, 400, colors.secondary))
                Canvas(Modifier.padding(top = 10.dp).fillMaxWidth().height(170.dp).clip(RoundedCornerShape(10.dp)).background(Color.White).semantics { contentDescription = "Feld für die Unterschrift" }
                    .pointerInput(ask) {
                        awaitEachGesture {
                            val down = awaitFirstDown(); down.consume(); strokes.add(listOf(down.position))
                            drag(down.id) { it.consume(); strokes[strokes.lastIndex] = strokes.last() + it.position }
                        }
                    }) { drawIntoCanvas { c -> paintMarks(c.nativeCanvas, strokes.map { Mark.Stroke(it, ink, 3.dp.toPx(), false) }) } }
                val dot = with(androidx.compose.ui.platform.LocalDensity.current) { 12.dp.toPx() }
                Row(Modifier.fillMaxWidth().padding(top = 12.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                    TextButton("Abbrechen", colors.accent) { drawing.asking = null }
                    TextButton("Hinzufügen", colors.accent, 600, enabled = strokes.isNotEmpty()) {
                        drawing.asking = null
                        signature(strokes.toList(), ask.at, drawing.color, drawing.unit * 26, dot)?.let { drawing.add(it) }
                    }
                }
            }
        }
    }
    li.material.LiErscheinen(drawing.asking?.takeIf { it.tool == Tool.Emoji }) { ask ->
        Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x66000000)).clickable { drawing.asking = null }, contentAlignment = Alignment.BottomCenter) {
            EmojiPicker(onPick = { emoji -> drawing.asking = null; drawing.add(Mark.Sticker(emoji, ask.at, drawing.unit * 22)) }, modifier = Modifier.liBlattFlaeche().fillMaxWidth().height(320.dp))
        }
    }
}

/** The photo and the fingers on it. One finger uses the tool or takes hold, two make the chosen one larger and turn it – or show the photo closer. */
@Composable
private fun MarkupCanvas(drawing: Drawing, modifier: Modifier) {
    val accent = Color(0xFF007AFF)
    Canvas(modifier.semantics { contentDescription = if (drawing.film) "Clip zum Markieren" else "Foto zum Markieren" }.pointerInput(drawing) {
        var tapped = 0L; var tappedAt = Offset.Zero
        fun frame() = drawing.frame(size.width.toFloat(), size.height.toFloat())
        awaitEachGesture {
            val down = awaitFirstDown(); down.consume()
            var at = down.position; val slop = viewConfiguration.touchSlop
            drawing.begin(at, frame(), 22.dp.toPx())
            var two: List<androidx.compose.ui.input.pointer.PointerId>? = null; var centre = Offset.Zero; var span = Offset.Zero; var turned = 0f
            var over = false
            while (true) {
                val event = awaitPointerEvent(); val fingers = event.changes.filter { it.pressed }
                if (event.changes.any { it.isConsumed }) { drawing.cancel(); over = true }
                event.changes.forEach { it.consume() }
                if (over) { if (fingers.isEmpty()) break else continue }
                val pair = two?.mapNotNull { id -> fingers.firstOrNull { it.id == id } }
                if (two == null && fingers.size >= 2) {
                    two = fingers.take(2).map { it.id }
                    centre = (fingers[0].position + fingers[1].position) / 2f; span = fingers[1].position - fingers[0].position; turned = 0f
                    drawing.beginTwo(centre, frame())
                } else if (pair != null && pair.size == 2) {
                    val now = pair[1].position - pair[0].position
                    val angle = kotlin.math.atan2(now.y, now.x) - kotlin.math.atan2(span.y, span.x)
                    turned += Math.IEEEremainder((angle - turned).toDouble(), 2 * Math.PI).toFloat()             // on past half a turn, without a jump
                    drawing.goTwo((pair[0].position + pair[1].position) / 2f, now.getDistance() / maxOf(1f, span.getDistance()), turned, frame(), size.width.toFloat(), size.height.toFloat())
                } else if (two != null) { drawing.endTwo(); over = true }                                         // the one that stays draws nothing
                else fingers.firstOrNull { it.id == down.id }?.let { at = it.position; drawing.go(at, frame(), slop) }
                if (fingers.isEmpty()) {
                    if (!over && two == null) {
                        val time = event.changes.first().uptimeMillis; val tap = (at - down.position).getDistance() < slop
                        val twice = tap && time - tapped < 400 && (at - tappedAt).getDistance() < 24.dp.toPx()
                        drawing.end(at, frame(), twice)
                        tapped = if (tap && !twice) time else 0L; tappedAt = at
                    }
                    break
                }
            }
        }
    }) {
        val f = drawing.frame(size.width, size.height); val image = drawing.picture
        drawIntoCanvas { canvas ->
            val native = canvas.nativeCanvas
            val place = RectF(f.dx, f.dy, f.dx + image.width * f.scale, f.dy + image.height * f.scale)
            native.save(); native.clipRect(place)
            native.drawBitmap(image, null, place, Paint(Paint.FILTER_BITMAP_FLAG))
            paintMarks(native, drawing.marks + listOfNotNull(drawing.now), f.scale, f.dx, f.dy, image)
            native.restore()                                          // a handle may lie beside the photo
            fun edge(color: Int, width: Float) = Paint(Paint.ANTI_ALIAS_FLAG).apply { this.color = color; style = Paint.Style.STROKE; strokeWidth = width }
            drawing.crop?.let { area ->
                val shade = Paint().apply { this.color = 0x99000000.toInt() }
                val l = f.dx + area.left * f.scale; val t = f.dy + area.top * f.scale; val r = f.dx + area.right * f.scale; val b = f.dy + area.bottom * f.scale
                native.drawRect(place.left, place.top, place.right, t, shade); native.drawRect(place.left, b, place.right, place.bottom, shade)
                native.drawRect(place.left, t, l, b, shade); native.drawRect(r, t, place.right, b, shade)
                native.drawRect(l, t, r, b, edge(0xFFFFFFFF.toInt(), 2.dp.toPx()))
                val corner = edge(0xFFFFFFFF.toInt(), 5.dp.toPx()); val c = 18.dp.toPx()
                for ((x, y, sx, sy) in listOf(listOf(l, t, 1f, 1f), listOf(r, t, -1f, 1f), listOf(l, b, 1f, -1f), listOf(r, b, -1f, -1f))) {
                    native.drawLine(x, y, x + c * sx, y, corner); native.drawLine(x, y, x, y + c * sy, corner)
                }
            }
            drawing.mark?.let { mark ->
                if (!mark.twoEnds) {
                    val m = f.toScreen(mark.middle()); val h = mark.half()
                    native.save(); native.rotate(Math.toDegrees(mark.angle.toDouble()).toFloat(), m.x, m.y)
                    for ((color, width) in listOf(0x80000000.toInt() to 3.dp, 0xFFFFFFFF.toInt() to 1.5.dp))
                        native.drawRect(m.x - h.width * f.scale, m.y - h.height * f.scale, m.x + h.width * f.scale, m.y + h.height * f.scale, edge(color, width.toPx()))
                    native.restore()
                }
                for ((handle, place) in mark.handles()) {
                    val r = (if (handle == Handle.Right || handle == Handle.Bottom) 7.dp else 10.dp).toPx()
                    drawCircle(accent, r, f.toScreen(place)); drawCircle(Color.White, r, f.toScreen(place), style = androidx.compose.ui.graphics.drawscope.Stroke(2.dp.toPx()))
                }
            }
        }
    }
}
