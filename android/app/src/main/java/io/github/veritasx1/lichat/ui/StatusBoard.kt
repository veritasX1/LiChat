package io.github.veritasx1.lichat.ui

import android.graphics.Bitmap
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp

/*
 * A status of words alone (048a8652): one writes on the area itself, and everything that goes on a photo goes here too – the same Drawing,
 * with a gradient instead of a photo. Words nobody changed are sent as words, everything else as a picture that looks the same everywhere.
 */

internal const val PAPER_W = 1080
internal const val PAPER_H = 1920
/** So large that untouched words look here as they do to who opens them. */
internal const val PAPER_WORDS = 10f

private fun paper(style: String): Bitmap = Bitmap.createBitmap(PAPER_W, PAPER_H, Bitmap.Config.ARGB_8888).also { b ->
    val (from, to) = GROUNDS.getValue(style)
    android.graphics.Canvas(b).drawPaint(android.graphics.Paint(android.graphics.Paint.DITHER_FLAG).apply {
        shader = android.graphics.LinearGradient(0f, 0f, PAPER_W.toFloat(), PAPER_H.toFloat(), from.toInt(), to.toInt(), android.graphics.Shader.TileMode.CLAMP) })
}

class StatusBoard {
    private val papers = HashMap<String, Bitmap>()
    private fun of(style: String) = papers.getOrPut(style) { paper(style) }
    val drawing = Drawing(of("blau"), words = PAPER_WORDS, board = true)
    /** What is just being written. */
    var typed by mutableStateOf(TextFieldValue(""))

    val writing get() = drawing.asking?.tool == Tool.Text
    /** Found by its paper, so that a step back brings the right one. */
    val look get() = papers.entries.firstOrNull { it.value === drawing.picture }?.key ?: "blau"
    fun take(style: String) = drawing.paper(of(style))
    /** Nothing on it and nothing just being written. */
    val empty get() = drawing.marks.isEmpty() && !(writing && typed.text.isNotBlank())
    val written: String get() {
        val ask = drawing.asking?.takeIf { writing } ?: return drawing.said
        val rest = drawing.marks.filterIndexed { i, _ -> i != ask.mark }.mapNotNull { (it as? Mark.Label)?.text ?: (it as? Mark.Sticker)?.emoji }
        return (rest + typed.text).joinToString("\n")
    }

    fun write() { drawing.write() }
    fun done() { if (writing) drawing.words(typed.text) }
}

@Composable
internal fun StatusBoardPage(board: StatusBoard, busy: Boolean, onCamera: () -> Unit, onPick: () -> Unit, onClose: () -> Unit, foot: @Composable () -> Unit) {
    val drawing = board.drawing; val writing = board.writing
    LaunchedEffect(board) { if (board.empty && !board.writing) board.write() }
    androidx.activity.compose.BackHandler(enabled = writing || drawing.mark != null || drawing.asking != null) { if (writing) board.done() else if (drawing.asking != null) drawing.asking = null else drawing.letGo() }
    var papers by remember { mutableStateOf(false) }          // the backgrounds instead of the colours
    var grid by remember { mutableStateOf(false) }
    Box(Modifier.wholeScreen("Status schreiben").background(Color.Black).windowInsetsPadding(WindowInsets.statusBars.union(WindowInsets.navigationBars).union(WindowInsets.ime))) {
        Column(Modifier.fillMaxSize()) {
            Row(Modifier.fillMaxWidth().height(60.dp).padding(horizontal = 12.dp), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Round(Glyph.Close, "Abbrechen", Modifier, onClick = onClose)
                Row(Modifier.clip(CircleShape).background(BAR)) {
                    Touch(Glyph.Undo, "Rückgängig", enabled = !busy && !writing && drawing.canUndo) { drawing.undo() }
                    Touch(Glyph.Camera, "Kamera", enabled = !busy) { board.done(); onCamera() }
                    Touch(Glyph.Photo, "Foto oder Clip", enabled = !busy) { board.done(); onPick() }
                    Touch(Glyph.Smile, "Emoji", enabled = !busy) { board.done(); drawing.choose(Tool.Text); drawing.asking = Asking(Tool.Emoji, Offset(PAPER_W / 2f, PAPER_H / 3f)) }
                    Touch(Glyph.Pen, "Zeichnen", on = drawing.tool == Tool.Pen, enabled = !busy) { board.done(); papers = false; drawing.choose(if (drawing.tool == Tool.Pen) Tool.Text else Tool.Pen) }
                }
                if (writing) Round(Glyph.Check, "Fertig", Modifier, Color(0xFF0A84FF)) { board.done() }
                else Round(Glyph.Letter, "Text", Modifier) { if (!busy) board.write() }
            }
            Box(Modifier.weight(1f).fillMaxWidth().padding(horizontal = 12.dp).clipToBounds()) {
                if (writing) Writing(board, Modifier.fillMaxSize()) else MarkupCanvas(drawing, Modifier.fillMaxSize())
            }
            // beside the fonts, so the colours have their 44 dp and the size enough of a way (e2cd8382)
            if (drawing.hasFont) Letters(drawing, Modifier) {
                Touch(when (drawing.align) { Align.Left -> Glyph.AlignLeft; Align.Center -> Glyph.AlignCenter; Align.Right -> Glyph.AlignRight }, "Ausrichtung: ${drawing.align.title}") {
                    drawing.take(Align.entries[(drawing.align.ordinal + 1) % Align.entries.size]) }
            }
            Row(Modifier.fillMaxWidth().height(52.dp).padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                if (papers) for ((id, label) in STATUS_STYLES) Dot("Hintergrund $label", id == board.look, ground(id)) { board.take(id); papers = false }
                else {
                    if (drawing.hasColor) {
                        for (i in listOf(1, 0, 3)) MARKUP_COLORS[i].let { c -> Dot(COLOR_NAMES[i], c == drawing.color, SolidColor(Color(c))) { drawing.take(c) } }
                        val own = MARKUP_COLORS.indexOf(drawing.color) !in listOf(1, 0, 3)
                        Dot("Andere Farbe", own, if (own) SolidColor(Color(drawing.color)) else Brush.sweepGradient((0..6).map { Color.hsv(it * 60f % 360f, 0.85f, 1f) })) { grid = true }
                    }
                    Box(Modifier.size(width = 44.dp, height = 48.dp).clickable(role = androidx.compose.ui.semantics.Role.Button) { papers = true }.semantics { contentDescription = "Hintergrund" }, contentAlignment = Alignment.Center) {
                        Box(Modifier.size(28.dp).clip(RoundedCornerShape(8.dp)).background(ground(board.look)).border(1.dp, Color(0x99FFFFFF), RoundedCornerShape(8.dp)))
                    }
                    if (drawing.hasFont) Thickness(drawing, Modifier.weight(1f).height(48.dp), words = true)
                    else if (drawing.hasLine) Thickness(drawing, Modifier.weight(1f).height(48.dp))
                }
            }
            if (!writing) Column(Modifier.padding(horizontal = 16.dp)) { foot() }
        }
        if (grid) {
            androidx.activity.compose.BackHandler { grid = false }
            Box(Modifier.fillMaxSize().clickable(remember { MutableInteractionSource() }, null) { grid = false }.semantics { contentDescription = "Schließen" })
            ColourGrid(drawing.color, Modifier.align(Alignment.Center).padding(horizontal = 20.dp).clip(RoundedCornerShape(16.dp))) { drawing.take(it); grid = false }
        }
    }
    EmojiAsk(drawing)
}

/** The words where they will stand, as they will look. Over the whole width: with the keyboard open the area itself would be tiny. */
@Composable
private fun Writing(board: StatusBoard, modifier: Modifier) {
    val drawing = board.drawing; val ask = drawing.asking ?: return
    val old = ask.mark?.let { drawing.marks.getOrNull(it) as? Mark.Label }
    val focus = remember { FocusRequester() }
    remember(ask) { board.typed = TextFieldValue(old?.text.orEmpty(), TextRange(old?.text?.length ?: 0)) }
    LaunchedEffect(ask) { runCatching { focus.requestFocus() } }
    BoxWithConstraints(modifier.clip(RoundedCornerShape(16.dp)).background(ground(board.look)).clickable(remember { MutableInteractionSource() }, null) { board.done() }, contentAlignment = Alignment.Center) {
        val per = constraints.maxWidth.toFloat() / PAPER_W; val density = LocalDensity.current
        val color = drawing.color; val area = drawing.ground
        val wide = with(density) { (PAPER_W * WIDE * per).toDp() } + 12.dp          // and the room beside it: the lines break where they will
        // in pixels of the area, not in the system's letter size: it is a picture of what will be sent
        val size = with(density) { (drawing.size * PAPER_WORDS * drawing.unit * per).toSp() }
        val look = TextStyle(color = if (area == Ground.None) Color(color) else Color(writtenOn(color)), fontSize = size, fontFamily = FontFamily(drawing.font.face),
            textAlign = when (drawing.align) { Align.Left -> TextAlign.Left; Align.Center -> TextAlign.Center; Align.Right -> TextAlign.Right })
        Box(Modifier.verticalScroll(rememberScrollState()).padding(vertical = 16.dp), contentAlignment = Alignment.Center) {
            BasicTextField(board.typed, { board.typed = it }, textStyle = look, cursorBrush = SolidColor(look.color), keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
                modifier = Modifier.widthIn(max = wide).focusRequester(focus).semantics { contentDescription = "Text für den Status" },
                decorationBox = { inner -> Box(Modifier.clip(RoundedCornerShape(8.dp)).background(Color(color).copy(alpha = area.alpha / 255f)).padding(horizontal = 6.dp), contentAlignment = Alignment.Center) {
                    if (board.typed.text.isEmpty()) BasicText("Was gibt es Neues?", style = look.copy(color = look.color.copy(alpha = 0.6f)))
                    inner()
                } })
        }
    }
}
