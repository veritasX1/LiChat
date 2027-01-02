package io.github.veritasx1.lichat.ui

import androidx.compose.animation.core.animateFloat
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.Clip
import io.github.veritasx1.lichat.ClipMaker
import androidx.compose.ui.graphics.asImageBitmap
import io.github.veritasx1.lichat.Hub
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.Pictures
import io.github.veritasx1.lichat.core.STATUS_CLIP_S
import io.github.veritasx1.lichat.core.STATUS_TEXT_MAX
import io.github.veritasx1.lichat.core.StatusChoice
import io.github.veritasx1.lichat.core.StatusContent
import io.github.veritasx1.lichat.uploadWork
import io.github.veritasx1.lichat.waitWork
import io.github.veritasx1.lichat.sendWork
import io.github.veritasx1.lichat.work
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/*
 * Status for 24 hours (7fb41993, docs/STATUS.md) – what linux/lichat/status_view.py shows on Ubuntu: the row of rings above the
 * conversations, looking at one, making one, who sees it, the settings. No sound of its own, no notification, no counter; at the end of
 * a person's statuses it closes, the next person only comes with a tap.
 */

internal val STATUS_STYLES = listOf("blau" to "Blau", "gruen" to "Grün", "orange" to "Orange", "rosa" to "Rosa", "lila" to "Lila", "grau" to "Grau")
internal val GROUNDS = mapOf("blau" to (0xFF1D63D8 to 0xFF12357F), "gruen" to (0xFF1F7A45 to 0xFF0D4527), "orange" to (0xFFB8500B to 0xFF7A2C06),
    "rosa" to (0xFFB8306F to 0xFF701A47), "lila" to (0xFF6A3FC4 to 0xFF3A2080), "grau" to (0xFF4A4D57 to 0xFF26282E))
/** A photo or a short text; a long one gets more. */
internal var statusShownS = 6.0
internal const val HONEST = "Nach 24 Stunden bei allen weg. Bildschirmfotos kann LiChat nicht verhindern."

internal fun ground(style: String) = (GROUNDS[style] ?: GROUNDS.getValue("blau")).let { (a, b) -> Brush.linearGradient(listOf(Color(a), Color(b))) }
private fun ago(seconds: Double) = (seconds / 60).toInt().let { if (it < 1) "gerade eben" else if (it < 60) "vor $it Min." else "vor ${it / 60} Std." }

// ---------------------------------------------------------------------------------------------- the row

@OptIn(ExperimentalFoundationApi::class)
@Composable
internal fun StatusRow(account: Account, version: Int, onLook: (String) -> Unit, onMake: () -> Unit, onHide: (String) -> Unit) {
    val colors = palette()
    var minute by remember { mutableIntStateOf(0) }          // what is over leaves the row by itself
    LaunchedEffect(Unit) { while (true) { kotlinx.coroutines.delay(60_000); minute++ } }
    val mine = remember(version, minute) { account.status.mine() }
    val people = remember(version, minute) { account.status.peopleWith().map { n -> n to account.status.of(n).all { it.seen } } }

    @Composable
    fun Cell(name: String, label: String, ring: Color?, said: String, onLong: (() -> Unit)?, onClick: () -> Unit, plus: Boolean = false) =
        Column(Modifier.width(76.dp).padding(vertical = 4.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Box {
                Box(Modifier.clip(CircleShape).combinedClickable(role = Role.Button, onLongClick = onLong, onClick = onClick).semantics { contentDescription = said }
                    .then(if (ring != null) Modifier.border(2.5.dp, ring, CircleShape) else Modifier).padding(5.dp)) { Avatar(account.display(name), account.picture(name), 56.dp) }
                if (plus) Box(Modifier.align(Alignment.BottomEnd).size(26.dp).clip(CircleShape).background(colors.background).padding(2.dp).clip(CircleShape).background(colors.mine)
                    .clickable(role = Role.Button, onClick = onMake).semantics { contentDescription = "Neuer Status" }, contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Plus, colors.onMine, 14.dp) }
            }
            BasicText(label, style = style(12f, 400, colors.label), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 3.dp))
        }
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 8.dp)) {
        Cell(account.username, "Mein Status", colors.tertiary.takeIf { mine.isNotEmpty() }, "Mein Status", null, { if (mine.isEmpty()) onMake() else onLook(account.username) }, plus = true)
        for ((name, seen) in people) key(name) {
            val whole = account.display(name)
            Cell(name, whole.substringBefore(' '), if (seen) colors.tertiary else colors.accent, "Status von $whole" + if (seen) "" else ", neu", { onHide(name) }, { onLook(name) })
        }
    }
}

// ---------------------------------------------------------------------------------------------- looking

/** Tap right or left: on or back; holding a finger on it halts; down closes. */
@Composable
internal fun StatusViewer(account: Account, version: Int, start: String, onClose: () -> Unit) {
    val status = account.status
    val order = remember { status.peopleWith() }            // stays while this is open
    var name by remember { mutableStateOf(start) }
    val mine = name == account.username
    fun listed(of: String = name) = if (of == account.username) status.mine() else status.of(of)
    var at by remember { mutableIntStateOf(if (mine) 0 else listed().indexOfFirst { !it.seen }.coerceAtLeast(0)) }
    var clock by remember { mutableIntStateOf(0) }
    val all = remember(version, name, clock) { listed() }
    if (all.isEmpty()) { LaunchedEffect(name) { onClose() }; Box(Modifier.fillMaxSize().background(Color.Black)); return }
    val entry = all[at.coerceIn(0, all.lastIndex)]
    var content by remember(name, entry.id) { mutableStateOf<StatusContent?>(null) }
    var failed by remember(name, entry.id) { mutableStateOf<String?>(null) }
    var progress by remember(name, entry.id) { mutableFloatStateOf(0f) }
    var held by remember { mutableStateOf(false) }          // the button
    var finger by remember { mutableStateOf(false) }
    var writing by remember { mutableStateOf(false) }
    var viewers by remember { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    var asked by remember { mutableStateOf<String?>(null) }          // the one to be deleted
    var away by remember { mutableStateOf(false) }
    var answer by remember(name) { mutableStateOf("") }
    var note by remember(name) { mutableStateOf<String?>(null) }
    var pulled by remember { mutableFloatStateOf(0f) }
    val halted = held || finger || writing || viewers || menu || asked != null || away || answer.isNotEmpty()
    val focus = LocalFocusManager.current
    androidx.activity.compose.BackHandler(onBack = onClose)
    LightBars()

    val lifecycle = (LocalContext.current as? androidx.activity.ComponentActivity)?.lifecycle
    DisposableEffect(lifecycle) {
        val observer = androidx.lifecycle.LifecycleEventObserver { _, event ->
            if (event == androidx.lifecycle.Lifecycle.Event.ON_PAUSE) away = true else if (event == androidx.lifecycle.Lifecycle.Event.ON_RESUME) away = false
        }
        lifecycle?.addObserver(observer)
        onDispose { lifecycle?.removeObserver(observer) }
    }

    fun go(step: Int, byItself: Boolean = false) {
        val now = listed()
        val here = now.indexOfFirst { it.id == entry.id }.let { if (it < 0) at else it }
        if (here + step in now.indices) { at = here + step; clock++; return }
        val there = order.filter { it == name || it in status.peopleWith() }
        val next = if (mine || byItself) null else there.getOrNull(there.indexOf(name) + step)
        if (next != null) { name = next; at = if (step < 0) listed(next).lastIndex.coerceAtLeast(0) else listed(next).indexOfFirst { !it.seen }.coerceAtLeast(0) }
        else if (step > 0) onClose()
        else progress = 0f
    }

    LaunchedEffect(name, entry.id) {
        val who = name
        waitWork({ status.open(who, entry.id) }) { found, error ->
            content = found; failed = error
            if (found != null && who != account.username) {
                work({ status.seen(who, entry.id) }) { _, _ -> Hub.changed() }          // only now that it is shown
                waitWork({ status.loadNext(who, entry.id) }) { _, _ -> }
            }
        }
    }
    val shown = content
    val lasts = if (shown == null) 0.0 else if (shown.kind == "clip") shown.seconds ?: STATUS_CLIP_S else statusShownS + (shown.text.length + shown.description.length) / 25.0
    LaunchedEffect(name, entry.id, shown != null, halted) {
        if (shown == null || shown.kind == "clip") return@LaunchedEffect
        if (halted) return@LaunchedEffect
        var last = withFrameMillis { it }
        while (progress < 1f) withFrameMillis { now -> progress = (progress + (now - last) / 1000.0 / lasts).toFloat(); last = now }
        go(1, byItself = true)
    }
    LaunchedEffect(Unit) { while (true) { kotlinx.coroutines.delay(1000); clock++ } }          // deleted or over meanwhile: gone

    Box(Modifier.wholeScreen("Status").graphicsLayer { translationY = pulled; alpha = 1f - (pulled / size.height.coerceAtLeast(1f)).coerceIn(0f, 0.6f) }.background(Color.Black)) {
        Box(Modifier.fillMaxSize()
            .semantics { contentDescription = "Status"; customActions = listOf(CustomAccessibilityAction("Weiter") { go(1); true }, CustomAccessibilityAction("Zurück") { go(-1); true }) }
            .pointerInput(name, entry.id) {
                detectTapGestures(onPress = { finger = true; try { tryAwaitRelease() } finally { finger = false } }, onLongPress = {},
                    onTap = { if (writing) focus.clearFocus() else go(if (it.x < size.width / 3f) -1 else 1) })
            }
            .pointerInput(Unit) {
                detectVerticalDragGestures(onDragEnd = { if (pulled > size.height * 0.15f) onClose() else pulled = 0f }, onDragCancel = { pulled = 0f }) { _, by -> pulled = (pulled + by).coerceAtLeast(0f) }
            }, contentAlignment = Alignment.Center) {
            when {
                failed != null -> BasicText(failed!!, style = style(17f, 400, Color.White).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(40.dp))
                shown == null -> Waiting()
                shown.kind == null -> Box(Modifier.fillMaxSize().background(ground(shown.style)), contentAlignment = Alignment.Center) { Words(shown.text) }
                shown.kind == "bild" -> {
                    val picture = remember(shown) { FullImages.decode(shown.data, Pictures.PHOTO_PX) }
                    if (picture != null) Image(picture, shown.description.ifEmpty { "Foto von ${account.display(name)}" }, Modifier.fillMaxSize(), contentScale = ContentScale.Fit)
                    else BasicText("Dieser Status lässt sich nicht anzeigen", style = style(17f, 400, Color.White))
                }
                else -> key(entry.id) { ClipPlayer(shown.data, playing = !halted, loop = false, sound = true, onProgress = { progress = (it / lasts).toFloat().coerceIn(0f, 1f) },
                    onEnd = { go(1, byItself = true) }, onFailed = { failed = "Dieser Status lässt sich nicht anzeigen" }) }
            }
        }
        Column(Modifier.fillMaxWidth().background(Brush.verticalGradient(listOf(Color(0x99000000), Color.Transparent))).windowInsetsPadding(WindowInsets.statusBars)
            .padding(start = 10.dp, end = 10.dp, top = 8.dp, bottom = 22.dp)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                all.forEachIndexed { i, one ->
                    val part = if (one.id == entry.id) progress else if (i < all.indexOf(entry)) 1f else 0f
                    Box(Modifier.weight(1f).height(3.dp).clip(CircleShape).background(Color(0x59FFFFFF))) { Box(Modifier.fillMaxHeight().fillMaxWidth(part.coerceIn(0f, 1f)).background(Color.White)) }
                }
            }
            Row(Modifier.fillMaxWidth().padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Avatar(account.display(name), account.picture(name), 36.dp)
                Column(Modifier.weight(1f).padding(start = 10.dp)) {
                    BasicText(if (mine) "Mein Status" else account.display(name), style = style(16f, 600, Color.White), maxLines = 1, overflow = TextOverflow.Ellipsis)
                    BasicText(ago(status.now() - entry.at), style = style(12f, 400, Color(0xD9FFFFFF)))
                }
                IconButton(if (held) Glyph.Play else Glyph.Pause, if (held) "Fortsetzen" else "Anhalten", Color.White) { held = !held }
                if (!mine) IconButton(Glyph.More, "Mehr", Color.White) { menu = true }
                IconButton(Glyph.Close, "Schließen", Color.White, onClick = onClose)
            }
        }
        Column(Modifier.align(Alignment.BottomCenter).fillMaxWidth().background(Brush.verticalGradient(listOf(Color.Transparent, Color(0xA6000000))))
            .windowInsetsPadding(WindowInsets.navigationBars.union(WindowInsets.ime)).padding(start = 12.dp, end = 12.dp, top = 26.dp, bottom = 10.dp)) {
            (note ?: shown?.text?.takeIf { shown.kind != null && it.isNotEmpty() })?.let {
                BasicText(it, style = style(16f, 400, Color.White).copy(textAlign = TextAlign.Center), maxLines = 8, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp))
            }
            if (mine) Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.weight(1f)) { TextButton(if (account.readReceipts) "Gesehen von ${entry.viewers.size}" else "Wer es sieht", Color.White, 600) { viewers = true } }
                IconButton(Glyph.Trash, "Status löschen", Color.White) { asked = entry.id }
            }
            else {
                fun send() {
                    val text = answer.trim(); val who = name; val id = entry.id
                    if (text.isEmpty()) return
                    focus.clearFocus()
                    var cid = ""
                    sendWork(account, { cid }, { status.answer(who, id, text, defer = true) { cid = it } }) { _, error -> if (error == null) answer = ""; note = error ?: "Gesendet"; Hub.changed() }
                }
                LaunchedEffect(note) { if (note == "Gesendet") { kotlinx.coroutines.delay(1500); note = null } }
                Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(20.dp)).background(Color(0x66000000)).border(1.dp, Color(0x99FFFFFF), RoundedCornerShape(20.dp)).padding(start = 14.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    BasicTextField(answer, { answer = it.take(2000) }, textStyle = style(16f, 400, Color.White), cursorBrush = SolidColor(Color.White), maxLines = 4,
                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = ImeAction.Send), keyboardActions = KeyboardActions(onSend = { send() }),
                        modifier = Modifier.weight(1f).heightIn(min = 40.dp).wrapContentHeight().onFocusChanged { writing = it.isFocused }.semantics { contentDescription = "Antworten" },
                        decorationBox = { inner -> Box { if (answer.isEmpty()) BasicText("Antworten", style = style(16f, 400, Color(0xD9FFFFFF))); inner() } })
                    if (answer.isNotBlank()) IconButton(Glyph.ArrowUp, "Senden", Color.White) { send() }
                }
            }
        }
        if (menu) ChoiceSheet(listOf("Status von ${account.display(name)} nicht mehr zeigen"), -1, onChoose = {
            val who = name; menu = false; work({ status.mute(who) }) { _, _ -> Hub.changed() }; onClose()
        }, onCancel = { menu = false })
        // the bin lies where one also taps to go on (Michelle 27.12.)
        asked?.let { id -> ChoiceSheet(listOf("Status löschen"), -1, destructive = 0, onChoose = {
            asked = null; work({ status.delete(listOf(id)) }) { _, error -> note = error; clock++; Hub.changed() }
        }, onCancel = { asked = null }, title = "Er verschwindet bei allen, die ihn sehen können.") }
        if (viewers) TonCard("Dein Status", { viewers = false }) {
            val colors = palette()
            Column(Modifier.fillMaxWidth().heightIn(max = 320.dp).verticalScroll(rememberScrollState())) {
                if (!account.readReceipts) BasicText("Deine Lesebestätigungen sind aus. Deshalb zeigt LiChat nicht, wer ihn gesehen hat.", style = style(13f, 400, colors.secondary), modifier = Modifier.padding(top = 8.dp))
                val seen = entry.viewers.entries.sortedBy { it.value }.map { "${account.display(it.key)}, ${SimpleDateFormat("HH:mm", Locale.GERMANY).format(Date(it.value * 1000))}" }
                val rest = entry.audience.filter { it !in entry.viewers && it !in entry.notReached }.map(account::display)
                for ((heading, lines) in listOf("Gesehen" to (if (account.readReceipts) seen else emptyList()), "Kann ihn sehen" to rest, "Nicht zugestellt" to entry.notReached.map(account::display)))
                    if (lines.isNotEmpty()) {
                        BasicText(heading, style = style(15f, 600, colors.label), modifier = Modifier.padding(top = 10.dp))
                        lines.forEach { BasicText(it, style = style(15f, 400, colors.label), modifier = Modifier.padding(top = 3.dp)) }
                    }
            }
            TextButton("Fertig", colors.accent, 600) { viewers = false }
        }
    }
}

@Composable
private fun Words(text: String) = BasicText(text, style = style(if (text.length > 200) 18f else 26f, 600, Color.White).copy(textAlign = TextAlign.Center),
    overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(horizontal = 28.dp, vertical = 100.dp))

/** While it comes: something moves (Olaf 25.10.). */
@Composable
private fun Waiting() {
    val turn = androidx.compose.animation.core.rememberInfiniteTransition(label = "laden").animateFloat(0f, 360f,
        androidx.compose.animation.core.infiniteRepeatable(androidx.compose.animation.core.tween(900, easing = androidx.compose.animation.core.LinearEasing)), label = "laden")
    androidx.compose.foundation.Canvas(Modifier.size(34.dp).graphicsLayer { rotationZ = if (TypingAnimation.running) turn.value else 0f }.semantics { contentDescription = "Wird geladen" }) {
        drawArc(Color.White, 0f, 270f, false, style = androidx.compose.ui.graphics.drawscope.Stroke(3.dp.toPx(), cap = androidx.compose.ui.graphics.StrokeCap.Round))
    }
}

/** A clip from memory – nothing plain on disk. */
@Composable
internal fun ClipPlayer(bytes: ByteArray, playing: Boolean, loop: Boolean, sound: Boolean, onProgress: (Double) -> Unit = {}, onEnd: () -> Unit = {}, onFailed: () -> Unit = {}) {
    val player = remember(bytes) { android.media.MediaPlayer() }
    var ready by remember(bytes) { mutableStateOf(false) }
    var ratio by remember(bytes) { mutableFloatStateOf(9f / 16f) }
    val end by rememberUpdatedState(onEnd); val failed by rememberUpdatedState(onFailed); val progress by rememberUpdatedState(onProgress)
    DisposableEffect(player) { onDispose { runCatching { player.release() } } }
    LaunchedEffect(player, ready, playing) {
        if (!ready) return@LaunchedEffect
        // held from the start: a seek shows the first picture without playing
        runCatching { if (playing) player.start() else if (player.isPlaying) player.pause() else if (player.currentPosition == 0) player.seekTo(0) }
        while (playing) { runCatching { progress(player.currentPosition / 1000.0) }; kotlinx.coroutines.delay(50) }
    }
    androidx.compose.ui.viewinterop.AndroidView({ c ->
        android.view.TextureView(c).apply {
            surfaceTextureListener = object : android.view.TextureView.SurfaceTextureListener {
                private var prepared = false
                override fun onSurfaceTextureAvailable(texture: android.graphics.SurfaceTexture, w: Int, h: Int) {
                    runCatching {
                        player.setSurface(android.view.Surface(texture))
                        if (prepared) return
                        prepared = true
                        player.setDataSource(object : android.media.MediaDataSource() {
                            override fun readAt(position: Long, buffer: ByteArray, offset: Int, size: Int): Int {
                                if (position >= bytes.size) return -1
                                val n = minOf(size, bytes.size - position.toInt())
                                System.arraycopy(bytes, position.toInt(), buffer, offset, n)
                                return n
                            }
                            override fun getSize() = bytes.size.toLong()
                            override fun close() {}
                        })
                        if (!sound) player.setVolume(0f, 0f)
                        player.isLooping = loop
                        player.setOnVideoSizeChangedListener { _, vw, vh -> if (vw > 0 && vh > 0) ratio = vw.toFloat() / vh }
                        player.setOnPreparedListener { ready = true }
                        player.setOnCompletionListener { end() }
                        player.setOnErrorListener { _, _, _ -> failed(); true }
                        player.prepareAsync()
                    }.onFailure { failed() }
                }
                override fun onSurfaceTextureSizeChanged(texture: android.graphics.SurfaceTexture, w: Int, h: Int) {}
                override fun onSurfaceTextureDestroyed(texture: android.graphics.SurfaceTexture) = true.also { runCatching { player.setSurface(null) } }
                override fun onSurfaceTextureUpdated(texture: android.graphics.SurfaceTexture) {}
            }
        }
    }, Modifier.aspectRatio(ratio))
}

// ---------------------------------------------------------------------------------------------- making

/** One looks at a status for a few seconds: large words. In the units of [Drawing]. */
private const val STATUS_WORDS = 16f

/** What was picked for a new one, already made ready. */
class StatusMedia(val data: ByteArray, val clip: Clip?)

@Composable
internal fun StatusMaker(account: Account, version: Int, media: StatusMedia?, preparing: String?, failed: String?, onPick: () -> Unit, onDrop: () -> Unit, onCamera: () -> Unit = {},
                         onClose: () -> Unit) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val colors = palette()
    val status = account.status
    val board = remember { StatusBoard() }
    var text by remember { mutableStateOf("") }
    var going by remember { mutableStateOf<Float?>(null) }
    var problem by remember { mutableStateOf<String?>(null) }
    var choosing by remember { mutableStateOf(false) }
    var shareAfter by remember { mutableStateOf(false) }
    var changed by remember { mutableIntStateOf(0) }
    // 4785b820: what lies on the photo or clip. It can be changed until it is shared; only then a clip is worked out anew with it.
    var drawing by remember(media) { mutableStateOf<Drawing?>(null) }
    var drawn by remember(media) { mutableStateOf<android.graphics.Bitmap?>(null) }          // the finished photo, or the marks alone for a clip
    var editing by remember(media) { mutableStateOf<Drawing?>(null) }
    var opening by remember(media) { mutableStateOf(false) }
    val stopped = remember { java.util.concurrent.atomic.AtomicBoolean(false) }
    DisposableEffect(Unit) { onDispose { stopped.set(true) } }
    val choice = remember(version, changed) { status.choice }
    val audience = remember(version, changed) { status.audience() }
    val busy = going != null || preparing != null || opening
    val length = (if (media == null) board.written else text).trim().let { it.codePointCount(0, it.length) }
    val ready = !busy && (if (media == null) !board.empty else true) && length <= STATUS_TEXT_MAX && audience.isNotEmpty()
    // words and marks go only when somebody says so (048a8652)
    var leaving by remember { mutableStateOf(false) }
    val leave = { if (going == null && (text.isNotBlank() || !board.empty || drawing != null)) leaving = true else onClose() }
    androidx.activity.compose.BackHandler(onBack = leave)
    fun draw() {
        val chosen = media ?: return; val was = drawing
        problem = null
        if (was != null) { editing = was.copy(); return }
        opening = true
        waitWork({ if (chosen.clip != null) Drawing(ClipMaker.first(chosen.clip), film = true, words = STATUS_WORDS) else Drawing(Pictures.forMarkup(chosen.data), words = STATUS_WORDS) }) { made, error ->
            opening = false; problem = error
            made?.let { it.write(); editing = it }
        }
    }
    fun publish() {
        val words = if (media == null) board.drawing.plain else null; val as_picture = if (media == null && words == null) board.drawing.copy() else null
        val told = as_picture?.said.orEmpty()
        val said = words ?: if (media == null) "" else text; val of = if (media == null) board.look else ""; val on = drawn
        going = 0f; problem = null
        uploadWork({
            val clip = media?.clip?.let { if (on != null) ClipMaker.written(context, it, on) else it }
            val painted = as_picture?.finished() ?: on
            val data = clip?.data ?: if (painted != null) Pictures.photo(Pictures.encode(painted)).first else media?.data
            if (stopped.get()) null else status.publish(said, of, data, if (data == null) null else if (clip != null) "clip" else "bild", clip?.seconds,
            progress = { sent, whole -> going = (sent.toFloat() / whole.coerceAtLeast(1)) }, cancelled = { stopped.get() }, description = told) }) { id, error ->
            Hub.changed()
            if (!stopped.get()) { going = null; problem = error; if (id != null) onClose() }
        }
    }
    Box(Modifier.fillMaxSize()) {
        @Composable
        fun Foot() {
                val colors = palette()
                val said = problem ?: failed
                (said ?: preparing ?: when { media?.clip?.cut == true -> "Der Clip ist auf die ersten ${STATUS_CLIP_S.toInt()} Sekunden gekürzt."; else -> HONEST })?.let {
                    BasicText(it, style = style(13f, 400, if (said != null) colors.red else colors.secondary), modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp).saidAtOnce())
                }
                if (busy) Box(Modifier.fillMaxWidth().padding(vertical = 6.dp).height(3.dp).clip(CircleShape).background(colors.fill)) {
                    val run = androidx.compose.animation.core.rememberInfiniteTransition(label = "arbeit").animateFloat(0f, 1f,
                        androidx.compose.animation.core.infiniteRepeatable(androidx.compose.animation.core.tween(1200)), label = "arbeit")
                    val part = going
                    if (part != null && part > 0f) Box(Modifier.fillMaxHeight().fillMaxWidth(part.coerceIn(0f, 1f)).background(colors.accent))
                    else Box(Modifier.fillMaxHeight().fillMaxWidth(0.3f).graphicsLayer { translationX = if (TypingAnimation.running) size.width * 2.4f * run.value else 0f }.background(colors.accent))
                }
                Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f).heightIn(min = 44.dp).clip(RoundedCornerShape(8.dp)).clickable(enabled = !busy, role = Role.Button) { choosing = true }.padding(horizontal = 8.dp, vertical = 5.dp), verticalArrangement = Arrangement.Center) {
                        BasicText("Sehen können ihn", style = style(12f, 400, colors.secondary))
                        BasicText(audienceText(account, choice, audience), style = style(16f, 400, colors.accent), maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    Box(Modifier.clip(CircleShape).background(if (ready) colors.mine else colors.fill).clickable(enabled = ready, role = Role.Button) {
                        if (choice == null) { shareAfter = true; choosing = true } else publish()         // the first time: decide who sees it
                    }.padding(horizontal = 24.dp, vertical = 12.dp)) { BasicText("Teilen", style = style(17f, 600, if (ready) colors.onMine else colors.tertiary)) }
                }
                // why not (048a8652)
                if (!busy) (if (audience.isEmpty()) "Bei dieser Auswahl sieht niemand deinen Status." else if (length > STATUS_TEXT_MAX) "Der Text ist zu lang, höchstens $STATUS_TEXT_MAX Zeichen." else if (!ready) "Schreib oder zeichne zuerst etwas." else null)?.let {
                    BasicText(it, style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 8.dp, bottom = 6.dp))
                }
        }
        if (media == null) CompositionLocalProvider(LocalPalette provides Palette(dark = true)) {
            StatusBoardPage(board, busy, onCamera, onPick, leave) { Foot() }
        } else
        Column(Modifier.wholeScreen("Neuer Status").background(colors.grouped).pointerInput(Unit) { detectTapGestures { } }.windowInsetsPadding(WindowInsets.statusBars)) {
            BarBox {
                Box(Modifier.align(Alignment.CenterStart).padding(start = 8.dp)) { TextButton("Abbrechen", colors.accent, onClick = leave) }
                BasicText("Neuer Status", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
            }
            Column(Modifier.weight(1f).windowInsetsPadding(WindowInsets.navigationBars.union(WindowInsets.ime)).padding(horizontal = 16.dp)) {
                Box(Modifier.fillMaxWidth().weight(1f).clip(RoundedCornerShape(14.dp)).background(Color.Black),
                    contentAlignment = Alignment.Center) {
                    if (media?.clip != null) key(media) { Box {
                        ClipPlayer(media.data, playing = going == null && editing == null, loop = true, sound = false)
                        drawn?.let { Image(it.asImageBitmap(), contentDescription = null, modifier = Modifier.matchParentSize(), contentScale = ContentScale.FillBounds) }
                    } }
                    else if (media != null) (drawn?.asImageBitmap() ?: remember(media) { FullImages.decode(media.data, Pictures.PHOTO_PX) })?.let { Image(it, "Ausgewähltes Foto", Modifier.fillMaxSize(), contentScale = ContentScale.Fit) }
                    if (text.isNotBlank()) BasicText(text.trim(), style = style(16f, 400, Color.White).copy(textAlign = TextAlign.Center), maxLines = 6, overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.align(Alignment.BottomCenter).fillMaxWidth().background(Color(0x80000000)).padding(12.dp))
                }
                BasicTextField(text, { text = it }, enabled = going == null, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent), maxLines = 4,
                    keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
                    modifier = Modifier.fillMaxWidth().padding(top = 8.dp).clip(RoundedCornerShape(12.dp)).background(colors.cell).padding(horizontal = 14.dp, vertical = 12.dp).semantics { contentDescription = "Text für den Status" },
                    decorationBox = { inner -> Box { if (text.isEmpty()) BasicText("Text dazu", style = style(17f, 400, colors.placeholder)); inner() } })
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    TextButton("Text und mehr …", colors.accent, enabled = !busy, onClick = { draw() }); TextButton("Entfernen", colors.red, enabled = !busy, onClick = onDrop)
                    Spacer(Modifier.weight(1f))
                    if (length > STATUS_TEXT_MAX - 100) BasicText("$length von $STATUS_TEXT_MAX", style = style(13f, 400, if (length > STATUS_TEXT_MAX) colors.red else colors.secondary))
                }
                Foot()
            }
        }
        if (leaving) SureCard("Status verwerfen?", "Was du geschrieben oder gezeichnet hast, geht verloren.", "Verwerfen", "Weiter bearbeiten", { leaving = false }, colors.red) { leaving = false; onClose() }
        if (choosing) AudienceCard(account, onClose = { choosing = false; shareAfter = false }) {
            val go = shareAfter
            choosing = false; shareAfter = false; changed++
            if (go) publish()
        }
        li.material.LiErscheinen(editing) { d ->
            MarkupScreen(d, onCancel = { editing = null }) {
                if (d.film) drawn = if (d.marks.isEmpty()) null else d.overlay()
                else { val done = d.finished(); drawn = if (!d.canUndo) null else done }
                drawing = d; editing = null
            }
        }
    }
}

/** With their names where there are few. */
private fun audienceText(account: Account, choice: StatusChoice?, who: List<String>): String {
    val people = if (who.size == 1) "1 Person" else "${who.size} Personen"
    return when (choice?.kind) {
        "ausser" -> "Alle außer … ($people)"
        "nur" -> who.map(account::display).sortedBy { it.lowercase() }.let { if (it.isEmpty()) "Nur … ($people)" else "Nur " + it.take(2).joinToString(if (it.size == 2) " und " else ", ") + if (it.size > 2) " und ${it.size - 2} weitere" else "" }
        else -> "Alle ($people)"
    }
}

/** Who sees mine – kept until changed. */
@Composable
internal fun AudienceCard(account: Account, onClose: () -> Unit, onDone: () -> Unit) = TonCard("Wer sieht deinen Status?", onClose) {
    val colors = palette()
    val now = remember { account.status.choice ?: StatusChoice("alle") }
    val people = remember { account.status.people().sortedBy { account.display(it).lowercase() } }
    var kind by remember { mutableStateOf(now.kind) }
    var names by remember { mutableStateOf(now.names intersect people.toSet()) }
    var problem by remember { mutableStateOf<String?>(null) }
    BasicText("Gilt für neue Status, bis du es änderst. Die anderen erfahren nicht, wen du ausgewählt hast.", style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center),
        modifier = Modifier.padding(vertical = 8.dp))
    for ((id, label) in listOf("alle" to "Alle meine Einzelgespräche", "ausser" to "Alle außer …", "nur" to "Nur …"))
        Row(Modifier.fillMaxWidth().selectable(selected = kind == id, role = Role.RadioButton) { kind = id }.padding(horizontal = 4.dp, vertical = 11.dp), verticalAlignment = Alignment.CenterVertically) {
            BasicText(label, style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
            if (kind == id) GlyphIcon(Glyph.Check, colors.accent, 18.dp)
        }
    if (kind != "alle") Column(Modifier.fillMaxWidth().heightIn(max = 260.dp).verticalScroll(rememberScrollState()).padding(start = 12.dp)) {
        for (name in people) {
            val on = name in names; val shown = account.display(name)
            Row(Modifier.fillMaxWidth().toggleable(value = on, role = Role.Checkbox) { names = if (it) names + name else names - name }.padding(vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(24.dp).clip(CircleShape).then(if (on) Modifier.background(colors.mine) else Modifier.border(1.5.dp, colors.tertiary, CircleShape)), contentAlignment = Alignment.Center) {
                    if (on) GlyphIcon(Glyph.Check, colors.onMine, 14.dp)
                }
                Column(Modifier.padding(start = 12.dp)) {
                    BasicText(shown, style = style(16f, 400, colors.label))
                    if (shown != name) BasicText(name, style = style(12f, 400, colors.secondary))
                }
            }
        }
    }
    problem?.let { BasicText(it, style = style(13f, 400, colors.red), modifier = Modifier.saidAtOnce()) }
    Row(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.SpaceBetween) {
        TextButton("Abbrechen", colors.accent, onClick = onClose)
        val left = if (kind == "ausser") people.size - names.size else names.size
        TextButton("Übernehmen", colors.accent, 600, enabled = kind == "alle" || left > 0) {
            val chosen = StatusChoice(kind, if (kind == "alle") emptySet() else names)
            work({ account.status.setChoice(chosen) }) { _, error -> problem = error; Hub.changed(); if (error == null) onDone() }
        }
    }
}

// ---------------------------------------------------------------------------------------------- settings

/** The part of the settings; [onAudience] and [onOff] open what lies over the whole page. */
@Composable
internal fun StatusSettings(account: Account, version: Int, onAudience: () -> Unit, onOff: () -> Unit) {
    val colors = palette()
    val status = account.status
    var on by remember(version) { mutableStateOf(status.wanted) }
    val left = remember(version) { status.deleting }
    @Composable fun Line() = Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
    Section("STATUS", footer = "Fotos, kurze Clips und Texte, die nach 24 Stunden verschwinden. Ist Status aus, lädt LiChat keine und löscht die gespeicherten." +
        if (left > 0) " Noch nicht überall gelöscht: $left. LiChat holt das nach, sobald der Server erreichbar ist." else "") {
        SwitchRow("Status verwenden", on) { want ->
            if (!want && status.mine().isNotEmpty()) onOff()
            else { on = want; work({ status.setWanted(want) }) { _, _ -> Hub.changed() } }
        }
        if (on) {
            Line()
            Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onAudience).padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    BasicText("Wer sieht meinen Status?", style = style(17f, 400, colors.label))
                    BasicText(remember(version) { audienceText(account, status.choice, status.audience()) }, style = style(13f, 400, colors.secondary))
                }
                GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp)
            }
            for (name in remember(version) { status.muted }) {
                Line()
                Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        BasicText(account.display(name), style = style(17f, 400, colors.label))
                        BasicText("Status ausgeblendet", style = style(13f, 400, colors.secondary))
                    }
                    TextButton("Wieder zeigen", colors.accent) { work({ status.mute(name, false) }) { _, _ -> Hub.changed() } }
                }
            }
        }
    }
}

/** Switched off while some of mine are running. */
@Composable
internal fun StatusOffCard(onKeep: () -> Unit, onDelete: () -> Unit, onClose: () -> Unit) = TonCard("Deine laufenden Status löschen?", onClose) {
    val colors = palette()
    BasicText("Sonst bleiben sie für die anderen bis zum Ablauf sichtbar.", style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(vertical = 10.dp))
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        TextButton("Behalten", colors.accent, onClick = onKeep)
        TextButton("Löschen", colors.red, 600, onClick = onDelete)
    }
}
