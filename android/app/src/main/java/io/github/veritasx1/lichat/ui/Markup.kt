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
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.width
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
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.setProgress
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Pictures

val MARKUP_COLORS = listOf(0xFF000000, 0xFFFFFFFF, 0xFFFF3B30, 0xFFFFCC00, 0xFF34C759, 0xFF007AFF).map { it.toInt() }
internal val COLOR_NAMES = listOf("Schwarz", "Weiß", "Rot", "Gelb", "Grün", "Blau")
internal val BAR = Color(0xFF242426)
private val SHAPES = mapOf(Tool.Line to Glyph.Line, Tool.Arrow to Glyph.Arrow, Tool.Rect to Glyph.Rect, Tool.Oval to Glyph.Oval, Tool.Bubble to Glyph.Bubble)
private val MORE = mapOf(Tool.Emoji to Glyph.Smile, Tool.Signature to Glyph.Signature, Tool.Lens to Glyph.Search)
/** The thinnest and the thickest line. */
private const val THIN = 0.35f
private const val THICK = 3.5f

@Composable
internal fun Touch(glyph: Glyph, name: String, on: Boolean = false, enabled: Boolean = true, modifier: Modifier = Modifier, onClick: () -> Unit) =
    Box(modifier.size(48.dp).clip(CircleShape).background(if (on) Color.White else Color.Transparent).selectable(on, enabled, Role.Button, onClick).semantics { contentDescription = name }, contentAlignment = Alignment.Center) {
        GlyphIcon(glyph, if (on) Color.Black else if (enabled) Color.White else Color(0x59FFFFFF), 24.dp)
    }

@Composable
internal fun Round(glyph: Glyph, name: String, modifier: Modifier, ground: Color = BAR, onClick: () -> Unit) =
    Box(modifier.size(48.dp).clip(CircleShape).background(ground).clickable(role = Role.Button, onClick = onClick).semantics { contentDescription = name }, contentAlignment = Alignment.Center) { GlyphIcon(glyph, Color.White, 22.dp) }

@Composable
internal fun Dot(name: String, on: Boolean, fill: androidx.compose.ui.graphics.Brush, onClick: () -> Unit) =
    Box(Modifier.size(width = 44.dp, height = 48.dp).selectable(on, role = Role.RadioButton, onClick = onClick).semantics { contentDescription = name }, contentAlignment = Alignment.Center) {
        // a ring with a gap: seen around any colour
        Box(Modifier.size(34.dp).border(if (on) 2.5.dp else 0.dp, if (on) Color.White else Color.Transparent, CircleShape), contentAlignment = Alignment.Center) {
            Box(Modifier.size(if (on) 24.dp else 28.dp).clip(CircleShape).background(fill).border(1.dp, Color(0x66FFFFFF), CircleShape))
        }
    }

/** How thick, or how large the words: a wedge with a knob, thin on the left. */
@Composable
internal fun Thickness(drawing: Drawing, modifier: Modifier, words: Boolean = false) {
    val thin = if (words) 0.6f else THIN; val thick = if (words) 5f else THICK
    val whole = kotlin.math.ln(thick / thin); val now = (kotlin.math.ln((if (words) drawing.size else drawing.thick).coerceIn(thin, thick) / thin) / whole)
    fun set(part: Float, step: Boolean): Boolean = (thin * kotlin.math.exp(part.coerceIn(0f, 1f) * whole)).let { if (words) drawing.sized(it, step) else drawing.thicker(it, step) }
    Canvas(modifier.padding(start = 6.dp).semantics {
        contentDescription = if (words) "Textgröße" else "Strichdicke"
        progressBarRangeInfo = androidx.compose.ui.semantics.ProgressBarRangeInfo(now, 0f..1f, 9)
        setProgress { set(it, true); true }
    }.pointerInput(drawing) {
        val r = 13.dp.toPx()
        awaitEachGesture {
            var stepped = false
            fun to(x: Float) { if (set((x - r) / (size.width - 2 * r), !stepped)) stepped = true }
            val down = awaitFirstDown(); down.consume(); to(down.position.x)
            drag(down.id) { it.consume(); to(it.position.x) }
        }
    }) {
        val r = 13.dp.toPx(); val m = size.height / 2
        drawPath(androidx.compose.ui.graphics.Path().apply { moveTo(0f, m - 1.dp.toPx()); lineTo(size.width, m - 7.dp.toPx()); lineTo(size.width, m + 7.dp.toPx()); lineTo(0f, m + 1.dp.toPx()); close() }, Color(0x66FFFFFF))
        drawCircle(Color.White, r, Offset(r + now * (size.width - 2 * r), m))
    }
}

private const val COLUMNS = 12
private const val ROWS = 9
private fun gridColour(column: Int, row: Int) = if (row == 0) Color.hsl(0f, 0f, 1f - column / (COLUMNS - 1f)) else Color.hsl(column * 360f / COLUMNS, 0.9f, 0.14f + 0.76f * (row - 1) / (ROWS - 2f))

/** Any colour, from a grid like Apple's. */
@Composable
internal fun ColourGrid(now: Int, modifier: Modifier, onPick: (Int) -> Unit) =
    Canvas(modifier.fillMaxWidth().height(270.dp).semantics { contentDescription = "Farbraster" }.pointerInput(Unit) {
        awaitEachGesture {
            val down = awaitFirstDown(); down.consume(); var at = down.position
            drag(down.id) { it.consume(); at = it.position }
            onPick(gridColour((at.x * COLUMNS / size.width).toInt().coerceIn(0, COLUMNS - 1), (at.y * ROWS / size.height).toInt().coerceIn(0, ROWS - 1)).toArgb())
        }
    }) {
        val w = size.width / COLUMNS; val h = size.height / ROWS
        for (x in 0 until COLUMNS) for (y in 0 until ROWS) {
            val c = gridColour(x, y); drawRect(c, Offset(x * w, y * h), androidx.compose.ui.geometry.Size(w + 1, h + 1))
            if (c.toArgb() == now) drawRect(if (y in 5 until ROWS || y == 0 && x < 6) Color.Black else Color.White, Offset(x * w + 2, y * h + 2), androidx.compose.ui.geometry.Size(w - 4, h - 4), style = androidx.compose.ui.graphics.drawscope.Stroke(3.dp.toPx()))
        }
    }

/** The letters and the area behind them. */
@Composable
internal fun Letters(drawing: Drawing, modifier: Modifier, first: @Composable () -> Unit = {}) {
    val colors = palette()
    Row(modifier.padding(horizontal = 12.dp, vertical = 6.dp).fillMaxWidth().height(48.dp).clip(CircleShape).background(Color(0xE6242426)).horizontalScroll(rememberScrollState()).padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        @Composable
        fun Look(name: String, on: Boolean, onClick: () -> Unit, content: @Composable () -> Unit) =
            Box(Modifier.height(48.dp).clip(RoundedCornerShape(10.dp)).selectable(on, role = Role.RadioButton, onClick = onClick).semantics(mergeDescendants = true) { contentDescription = name }.padding(horizontal = 9.dp),
                contentAlignment = Alignment.Center) { content() }
        first()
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
    var menu by remember(drawing) { mutableStateOf("") }          // „formen“, „mehr“, „farbe“
    Box(Modifier.wholeScreen("Markieren").background(Color.Black).windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets(bottom = 48.dp)))) {          // well above the edge, where a swipe is Android's
        Column(Modifier.fillMaxSize()) {
            Box(Modifier.fillMaxWidth().height(60.dp).padding(horizontal = 12.dp)) {
                Round(Glyph.Close, "Abbrechen", Modifier.align(Alignment.CenterStart), onClick = leave)
                if (working) BasicText("Wird fertig …", style = style(17f, 400, Color(0xB3FFFFFF)), maxLines = 1, modifier = Modifier.align(Alignment.CenterEnd).padding(horizontal = 8.dp))
                else {
                    Row(Modifier.align(Alignment.Center).clip(CircleShape).background(BAR)) {
                        Touch(Glyph.Undo, "Rückgängig", enabled = drawing.canUndo) { drawing.undo() }
                        Touch(Glyph.Redo, "Wiederholen", enabled = drawing.canRedo) { drawing.redo() }
                        if (!drawing.film) {
                            Touch(Glyph.Crop, Tool.Crop.title, on = drawing.tool == Tool.Crop) { drawing.choose(if (drawing.tool == Tool.Crop) Tool.Pen else Tool.Crop) }
                            Touch(Glyph.Rotate, "Drehen") { drawing.turn() }
                        }
                    }
                    Round(Glyph.Check, "Fertig", Modifier.align(Alignment.CenterEnd), Color(0xFF0A84FF), onDone)
                }
            }
            Box(Modifier.weight(1f).fillMaxWidth().clipToBounds()) {
                MarkupCanvas(drawing, Modifier.fillMaxSize().systemGestureExclusion())
                if (drawing.hasFont) Letters(drawing, Modifier.align(Alignment.BottomCenter))          // over the photo, so it does not jump
            }
            // each colour takes 44 dp (e2cd8382): on a narrow screen the thickness has its own line, always kept free so the photo does not jump
            BoxWithConstraints(Modifier.fillMaxWidth()) {
                val narrow = maxWidth < 24.dp + 44.dp * (MARKUP_COLORS.size + 1) + 120.dp
                Column {
            if (narrow) Box(Modifier.fillMaxWidth().height(48.dp).padding(horizontal = 12.dp)) { if (drawing.hasLine) Thickness(drawing, Modifier.fillMaxSize()) }
            Row(Modifier.fillMaxWidth().height(if (narrow) 48.dp else 56.dp).padding(horizontal = 12.dp), horizontalArrangement = if (narrow) Arrangement.SpaceBetween else Arrangement.Start, verticalAlignment = Alignment.CenterVertically) {
                if (drawing.hasColor) {
                    MARKUP_COLORS.forEachIndexed { i, c -> Dot(COLOR_NAMES[i], c == drawing.color, SolidColor(Color(c))) { drawing.take(c) } }
                    val own = drawing.color !in MARKUP_COLORS
                    Dot("Andere Farbe", own, if (own) SolidColor(Color(drawing.color)) else androidx.compose.ui.graphics.Brush.sweepGradient((0..6).map { Color.hsv(it * 60f % 360f, 0.85f, 1f) })) { menu = "farbe" }
                }
                if (!narrow && drawing.hasLine) Thickness(drawing, Modifier.weight(1f).height(48.dp))
            }
                }
            }
            Row(Modifier.padding(horizontal = 12.dp).fillMaxWidth().height(56.dp).clip(CircleShape).background(BAR), horizontalArrangement = Arrangement.SpaceEvenly, verticalAlignment = Alignment.CenterVertically) {
                val tool = drawing.tool
                for ((t, glyph) in listOf(Tool.Pen to Glyph.Pen, Tool.Marker to Glyph.Marker, Tool.Pencil to Glyph.Pencil, Tool.Rubber to Glyph.Rubber, Tool.Text to Glyph.Letter))
                    Touch(glyph, t.title, on = t == tool, modifier = Modifier.weight(1f, fill = false)) { drawing.choose(t) }
                Touch(SHAPES[tool] ?: Glyph.Shapes, "Formen", on = tool.shape, modifier = Modifier.weight(1f, fill = false)) { menu = "formen" }          // the one in use shows itself
                Touch(MORE[tool] ?: Glyph.Plus, "Mehr", on = tool in MORE, modifier = Modifier.weight(1f, fill = false)) { menu = "mehr" }
            }
        }
        if (menu.isNotEmpty()) {
            androidx.activity.compose.BackHandler { menu = "" }
            Box(Modifier.fillMaxSize()) {
                // under it, not around it: what is inside something clickable is one with it for a screen reader
                Box(Modifier.fillMaxSize().clickable(interactionSource = remember { androidx.compose.foundation.interaction.MutableInteractionSource() }, indication = null) { menu = "" }.semantics { contentDescription = "Schließen" })
                val place = Modifier.align(Alignment.BottomEnd).padding(end = 20.dp, bottom = 64.dp).clip(RoundedCornerShape(20.dp)).background(Color(0xF22C2C2E))
                if (menu == "farbe") ColourGrid(drawing.color, Modifier.align(Alignment.BottomCenter).padding(horizontal = 20.dp).padding(bottom = 120.dp).clip(RoundedCornerShape(16.dp))) { drawing.take(it); menu = "" }
                else Column(place.width(230.dp).padding(vertical = 6.dp)) {
                    for ((t, glyph) in if (menu == "formen") SHAPES else MORE.filterKeys { !drawing.film || it != Tool.Lens })
                        Row(Modifier.fillMaxWidth().height(48.dp).selectable(t == drawing.tool, role = Role.Button) { menu = ""; drawing.choose(t) }.padding(horizontal = 18.dp), verticalAlignment = Alignment.CenterVertically) {
                            GlyphIcon(glyph, Color.White, 22.dp); BasicText(t.title, style = style(17f, 400, Color.White), modifier = Modifier.padding(start = 14.dp).weight(1f))
                            if (t == drawing.tool) GlyphIcon(Glyph.Check, Color.White, 18.dp)
                        }
                }
            }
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
                    modifier = Modifier.fillMaxWidth().focusRequester(focus).semantics { contentDescription = "Dein Text" },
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
    EmojiAsk(drawing)
}

@Composable
internal fun EmojiAsk(drawing: Drawing) {
    li.material.LiErscheinen(drawing.asking?.takeIf { it.tool == Tool.Emoji }) { ask ->
        Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x66000000)).clickable { drawing.asking = null }, contentAlignment = Alignment.BottomCenter) {
            EmojiPicker(onPick = { emoji -> drawing.asking = null; drawing.add(Mark.Sticker(emoji, ask.at, drawing.unit * 22)) }, modifier = Modifier.liBlattFlaeche().fillMaxWidth().height(320.dp))
        }
    }
}

/** The photo and the fingers on it. One finger uses the tool or takes hold, two make the chosen one larger and turn it – or show the photo closer. */
@Composable
internal fun MarkupCanvas(drawing: Drawing, modifier: Modifier) {
    val accent = Color(0xFF007AFF)
    var touching by remember { mutableStateOf(false) }
    val haptic = androidx.compose.ui.platform.LocalHapticFeedback.current
    androidx.compose.foundation.layout.BoxWithConstraints(modifier) {
    Canvas(Modifier.fillMaxSize().semantics {
        contentDescription = if (drawing.board) "Fläche zum Schreiben" else if (drawing.film) "Clip zum Markieren" else "Foto zum Markieren"
        if (drawing.mark != null) customActions = listOf(androidx.compose.ui.semantics.CustomAccessibilityAction("Größer") { drawing.grow(1.2f) }, androidx.compose.ui.semantics.CustomAccessibilityAction("Kleiner") { drawing.grow(1 / 1.2f) })
    }.pointerInput(drawing) {
        var tapped = 0L; var tappedAt = Offset.Zero
        fun frame() = drawing.frame(size.width.toFloat(), size.height.toFloat())
        awaitEachGesture {
            touching = false; val down = awaitFirstDown(); down.consume(); touching = true
            var at = down.position; val slop = viewConfiguration.touchSlop; var rested = false
            drawing.begin(at, frame(), 22.dp.toPx())
            var two: List<androidx.compose.ui.input.pointer.PointerId>? = null; var centre = Offset.Zero; var span = Offset.Zero; var turned = 0f
            var over = false
            while (true) {
                val left = viewConfiguration.longPressTimeoutMillis - (currentEvent.changes.first().uptimeMillis - down.uptimeMillis)
                val event = if (rested || over || two != null || (at - down.position).getDistance() >= slop) awaitPointerEvent()
                    else withTimeoutOrNull(maxOf(1L, left)) { awaitPointerEvent() } ?: run { rested = true; if (drawing.rest()) haptic.performHapticFeedback(androidx.compose.ui.hapticfeedback.HapticFeedbackType.LongPress); null } ?: continue
                val fingers = event.changes.filter { it.pressed }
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
    val mark = drawing.mark
    if (mark != null && !touching) {          // beside it, never on it
        val density = androidx.compose.ui.platform.LocalDensity.current
        val wide = constraints.maxWidth.toFloat(); val high = constraints.maxHeight.toFloat(); val f = drawing.frame(wide, high)
        val m = f.toScreen(mark.middle()); val h = mark.half(); val c = kotlin.math.abs(kotlin.math.cos(mark.angle)); val n = kotlin.math.abs(kotlin.math.sin(mark.angle))
        val up = (h.height * c + h.width * n) * f.scale
        val tall = with(density) { 48.dp.toPx() }; val gap = with(density) { 20.dp.toPx() }; val w = tall * (if (mark is Mark.Label) 4 else 3)
        val y = if (m.y - up - gap - tall >= 0) m.y - up - gap - tall else (m.y + up + gap).coerceIn(0f, maxOf(0f, high - tall))
        Row(Modifier.offset { androidx.compose.ui.unit.IntOffset((m.x - w / 2).coerceIn(0f, maxOf(0f, wide - w)).toInt(), y.toInt()) }.clip(CircleShape).background(Color(0xE6242426))) {
            if (mark is Mark.Label) Touch(Glyph.Compose, "Ändern") { drawing.asking = Asking(Tool.Text, mark.at, drawing.chosen) }
            Touch(Glyph.Front, "Nach vorne") { drawing.layer(true) }
            Touch(Glyph.Rear, "Nach hinten") { drawing.layer(false) }
            Touch(Glyph.Trash, "Löschen") { drawing.remove() }
        }
    }
    }
}
