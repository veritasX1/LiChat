package io.github.veritasx1.lichat.ui

import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.graphics.SurfaceTexture
import android.media.MediaPlayer
import android.view.Surface
import android.view.TextureView
import androidx.camera.core.CameraSelector
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.video.FallbackStrategy
import androidx.camera.video.FileOutputOptions
import androidx.camera.video.Quality
import androidx.camera.video.QualitySelector
import androidx.camera.video.Recorder
import androidx.camera.video.Recording
import androidx.camera.video.VideoCapture
import androidx.camera.video.VideoRecordEvent
import androidx.camera.view.PreviewView
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import io.github.veritasx1.lichat.ClipMaker
import io.github.veritasx1.lichat.RoundClip
import io.github.veritasx1.lichat.waitWork
import org.json.JSONObject

/** Round video messages (f097, ba78f4f4): oneself in a circle, ● and ■, see it first, then send. The camera is on only while this is open, the
 *  microphone only while recording. */
enum class RoundStage { STARTING, READY, RECORDING, WORKING, REVIEW, FAILED }

private val INK = Color.White

/** A circle that shows a video in the middle of it, whatever its shape. */
@Composable
internal fun VideoSurface(shape: Float, modifier: Modifier = Modifier, on: (Surface?) -> Unit) {
    if (androidx.compose.ui.platform.LocalInspectionMode.current) return            // pictures in tests: no graphics card to draw it
    val say by rememberUpdatedState(on)
    AndroidView({ context -> TextureView(context).apply {
        surfaceTextureListener = object : TextureView.SurfaceTextureListener {
            private var surface: Surface? = null
            override fun onSurfaceTextureAvailable(t: SurfaceTexture, w: Int, h: Int) { surface = Surface(t); say(surface) }
            override fun onSurfaceTextureSizeChanged(t: SurfaceTexture, w: Int, h: Int) {}
            override fun onSurfaceTextureDestroyed(t: SurfaceTexture): Boolean { say(null); surface?.release(); surface = null; return true }
            override fun onSurfaceTextureUpdated(t: SurfaceTexture) {}
        }
    } }, modifier, update = { view -> view.post { view.setTransform(filling(shape, view.width.toFloat(), view.height.toFloat())) } })
}

/** The view stretches the picture to itself; this takes that back and fills it, the middle in the middle. */
internal fun filling(shape: Float, width: Float, height: Float): Matrix = Matrix().apply {
    if (shape > 0 && width > 0 && height > 0) { val r = shape / (width / height); setScale(maxOf(1f, r), maxOf(1f, 1 / r), width / 2, height / 2) }
}

/** In the conversation: plays in its circle, with sound; the bar on top stops it from everywhere. */
@Composable
fun RoundBubble(info: JSONObject, playing: Boolean, paused: Boolean, progress: () -> Pair<Int, Int>?, shape: () -> Float, show: (Surface?) -> Unit, uploading: Float?, opening: Float?, onCancel: () -> Unit, onOpen: () -> Unit) {
    val id = info.optString("id")
    val still = remember(id) { info.optString("vorschau").takeIf { it.isNotEmpty() }?.let { runCatching { java.util.Base64.getDecoder().decode(it) }.getOrNull() }?.let { io.github.veritasx1.lichat.core.Pictures.small(it, 640)?.asImageBitmap() } }
    val whole = kotlin.math.round(info.optDouble("dauer", 0.0).takeIf { !it.isNaN() } ?: 0.0).toInt()
    var at by remember(id) { mutableStateOf<Pair<Int, Int>?>(null) }
    LaunchedEffect(playing, paused) {
        if (!playing) { at = null; return@LaunchedEffect }
        while (true) { at = progress(); if (paused) break; kotlinx.coroutines.delay(100) }
    }
    val left = at?.let { (now, length) -> maxOf(0, length - now + 999) / 1000 } ?: whole
    val colors = palette()
    Box(Modifier.size(208.dp).tapOrMenu { onOpen() }.semantics { contentDescription = "Videonachricht, $whole Sekunden" + (if (playing) if (paused) ", angehalten" else ", läuft" else "") }, contentAlignment = Alignment.Center) {
        Box(Modifier.size(200.dp).clip(CircleShape).background(Color(0xFF1C1C1E)), contentAlignment = Alignment.Center) {
            if (playing) VideoSurface(if (at != null) shape() else 0f, Modifier.fillMaxSize(), show)
            // the still stays until the first picture is there – and while nothing plays
            if (still != null && (!playing || (at?.first ?: 0) == 0)) Image(still, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            if (uploading != null) UploadRing(uploading, INK, Modifier.size(48.dp).clip(CircleShape).background(Color(0x99000000)), onCancel)
            else if (opening != null) UploadRing(opening, INK, Modifier.size(48.dp).clip(CircleShape).background(Color(0x99000000)), null)
            else if (!playing || paused) Box(Modifier.size(48.dp).clip(CircleShape).background(Color(0x99000000)), contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Play, INK, 24.dp) }
            BasicText("%d:%02d".format(left / 60, left % 60), style = style(12f, 600, INK), maxLines = 1,
                modifier = Modifier.align(Alignment.BottomCenter).padding(bottom = 10.dp).clip(RoundedCornerShape(9.dp)).background(Color(0x80000000)).padding(horizontal = 7.dp, vertical = 2.dp))
        }
        at?.takeIf { it.second > 0 }?.let { (now, length) -> Ring(now / length.toFloat(), colors.accent, Modifier.fillMaxSize()) }
    }
}

@Composable
internal fun Ring(share: Float, color: Color, modifier: Modifier) = Canvas(modifier) {
    val w = 3.dp.toPx()
    drawArc(color, -90f, 360f * share.coerceIn(0f, 1f), false, Offset(w / 2, w / 2), Size(size.width - w, size.height - w), style = Stroke(w, cap = StrokeCap.Round))
}

/** The whole maker, without what the camera and the player show: [picture] draws that into the circle. */
@Composable
fun RoundCard(stage: RoundStage, seconds: Double, failed: String?, canTurn: Boolean, playing: Boolean, onRecord: () -> Unit, onStop: () -> Unit, onTurn: () -> Unit, onPlay: () -> Unit,
              onAgain: () -> Unit, onSend: () -> Unit, onClose: () -> Unit, picture: @Composable () -> Unit) {
    androidx.activity.compose.BackHandler(onBack = onClose)
    Column(Modifier.wholeScreen("Videonachricht").background(Color.Black).clickable(interactionSource = remember { androidx.compose.foundation.interaction.MutableInteractionSource() }, indication = null) {}
        .windowInsetsPadding(WindowInsets.systemBars), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.fillMaxWidth().heightIn(min = barHeight(52.dp))) {
            BasicText("Videonachricht", style = style(17f, 600, INK), modifier = Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterStart).padding(start = 8.dp).size(44.dp).clip(CircleShape).clickable(role = Role.Button, onClick = onClose).semantics { contentDescription = "Schließen" },
                contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, INK, 20.dp) }
        }
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 32.dp, vertical = 16.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
            Box(Modifier.widthIn(max = 340.dp).fillMaxWidth().aspectRatio(1f), contentAlignment = Alignment.Center) {
                Box(Modifier.fillMaxSize().padding(8.dp).clip(CircleShape).background(Color(0xFF1C1C1E))) { picture() }
                if (stage == RoundStage.RECORDING) Ring((seconds / ClipMaker.ROUND_S).toFloat(), Color(0xFFFF453A), Modifier.fillMaxSize())
                if (stage == RoundStage.REVIEW && !playing) Box(Modifier.size(64.dp).clip(CircleShape).background(Color(0x99000000)).clickable(role = Role.Button, onClick = onPlay).semantics { contentDescription = "Ansehen" },
                    contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Play, INK, 30.dp) }
            }
            val whole = (if (stage == RoundStage.REVIEW) kotlin.math.round(seconds) else seconds).toInt()
            BasicText(when (stage) {
                RoundStage.STARTING -> "Kamera startet …"
                RoundStage.READY -> "Höchstens ${ClipMaker.ROUND_S} Sekunden. Das Mikrofon hört erst mit, wenn du aufnimmst."
                RoundStage.WORKING -> "Einen Moment …"
                RoundStage.FAILED -> failed ?: "Die Aufnahme lässt sich nicht verarbeiten"
                else -> "%d:%02d".format(whole / 60, whole % 60)
            }, style = style(if (stage == RoundStage.RECORDING || stage == RoundStage.REVIEW) 22f else 15f, 400, if (stage == RoundStage.FAILED) Color(0xFFFF6961) else INK.copy(alpha = 0.8f)).copy(textAlign = TextAlign.Center),
                modifier = Modifier.padding(top = 16.dp))
            if (stage == RoundStage.REVIEW && failed != null) BasicText(failed, style = style(15f, 400, Color(0xFFFF6961)).copy(textAlign = TextAlign.Center),
                modifier = Modifier.padding(top = 8.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
        }
        Box(Modifier.fillMaxWidth().heightIn(min = 96.dp).padding(horizontal = 24.dp, vertical = 12.dp), contentAlignment = Alignment.Center) {
            when (stage) {
                RoundStage.READY, RoundStage.RECORDING -> {
                    val on = stage == RoundStage.RECORDING
                    Box(Modifier.size(72.dp).clip(CircleShape).background(INK.copy(alpha = 0.25f)).clickable(role = Role.Button, onClick = if (on) onStop else onRecord)
                        .semantics { contentDescription = if (on) "Aufnahme beenden" else "Aufnehmen" }, contentAlignment = Alignment.Center) {
                        Box(if (on) Modifier.size(28.dp).clip(RoundedCornerShape(6.dp)).background(Color(0xFFFF453A)) else Modifier.size(58.dp).clip(CircleShape).background(Color(0xFFFF453A)))
                    }
                    if (!on && canTurn) Box(Modifier.align(Alignment.CenterEnd).size(48.dp).clip(CircleShape).background(INK.copy(alpha = 0.18f)).clickable(role = Role.Button, onClick = onTurn)
                        .semantics { contentDescription = "Andere Kamera" }, contentAlignment = Alignment.Center) { BasicText("⟳", style = style(24f, 400, INK)) }
                }
                RoundStage.REVIEW, RoundStage.FAILED -> Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    TextButton("Neu aufnehmen", INK, onClick = onAgain)
                    if (stage == RoundStage.REVIEW) Box(Modifier.size(56.dp).clip(CircleShape).background(palette().mine).clickable(role = Role.Button, onClick = onSend).semantics { contentDescription = "Videonachricht senden" },
                        contentAlignment = Alignment.Center) { GlyphIcon(Glyph.ArrowUp, palette().onMine, 28.dp) }
                }
                else -> {}
            }
        }
    }
}

/** Nothing came of it: too short only if it was – with a microphone that does not answer there is nothing after a minute either (Michelle 28.12.). */
internal fun roundWrong(error: Int, ms: Long) = if (ms < 1500 && error in setOf(VideoRecordEvent.Finalize.ERROR_NONE, VideoRecordEvent.Finalize.ERROR_NO_VALID_DATA)) "Die Aufnahme war zu kurz."
    else if (error == VideoRecordEvent.Finalize.ERROR_INSUFFICIENT_STORAGE) "Auf dem Handy ist kein Platz mehr." else "Die Aufnahme hat nicht geklappt. Bitte versuch es noch einmal."

/** Camera and microphone are allowed when this opens. Leaving LiChat ends the recording; it is there to be seen when one comes back. */
@Composable
fun RoundMaker(onSend: (RoundClip) -> Unit, onClose: () -> Unit, problem: String? = null) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current
    val main = remember { ContextCompat.getMainExecutor(context) }
    var stage by remember { mutableStateOf(RoundStage.STARTING) }
    var seconds by remember { mutableStateOf(0.0) }
    var failed by remember { mutableStateOf<String?>(null) }
    var front by remember { mutableStateOf(true) }
    var canTurn by remember { mutableStateOf(false) }
    var round by remember { mutableStateOf(0) }                    // counts up for a new one: the camera starts again
    var clip by remember { mutableStateOf<RoundClip?>(null) }
    var playing by remember { mutableStateOf(false) }
    var recording by remember { mutableStateOf<Recording?>(null) }
    var player by remember { mutableStateOf<MediaPlayer?>(null) }
    val gone = remember { booleanArrayOf(false) }
    val onPhone = remember { booleanArrayOf(false) }              // somebody is on the phone: it would be without sound
    val preview = remember { PreviewView(context).apply { scaleType = PreviewView.ScaleType.FILL_CENTER; implementationMode = PreviewView.ImplementationMode.COMPATIBLE; keepScreenOn = true } }
    val capture = remember { VideoCapture.withOutput(Recorder.Builder().setQualitySelector(QualitySelector.from(Quality.SD, FallbackStrategy.higherQualityOrLowerThan(Quality.SD))).build()) }

    fun quiet() { player?.release(); player = null; playing = false }
    DisposableEffect(front, round) {
        val future = ProcessCameraProvider.getInstance(context)
        var left = false
        future.addListener({
            if (left) return@addListener
            try {
                val provider = future.get()
                val has = listOf(CameraSelector.DEFAULT_FRONT_CAMERA, CameraSelector.DEFAULT_BACK_CAMERA).filter { provider.hasCamera(it) }
                canTurn = has.size > 1
                provider.unbindAll()
                provider.bindToLifecycle(lifecycle, if (front && CameraSelector.DEFAULT_FRONT_CAMERA in has) CameraSelector.DEFAULT_FRONT_CAMERA else has.last(),
                    Preview.Builder().build().also { it.surfaceProvider = preview.surfaceProvider }, capture)
                stage = RoundStage.READY
            } catch (e: Exception) { failed = "Keine Kamera gefunden, oder eine andere App benutzt sie gerade"; stage = RoundStage.FAILED }
        }, main)
        onDispose { left = true; runCatching { recording?.stop() }; runCatching { future.get().unbindAll() } }
    }
    DisposableEffect(Unit) { onDispose { gone[0] = true; quiet(); clip?.file?.delete() } }
    io.github.veritasx1.lichat.HoldsTheSound(recording != null, onDenied = { onPhone[0] = true; recording?.stop() }) { recording?.stop() }

    fun record() {
        val raw = ClipMaker.fresh(context)
        seconds = 0.0; onPhone[0] = false
        var asked = 0L
        recording = try {
            capture.output.prepareRecording(context, FileOutputOptions.Builder(raw).setDurationLimitMillis(ClipMaker.ROUND_S * 1000L).build()).withAudioEnabled().start(main) { event ->
                if (event is VideoRecordEvent.Start) asked = android.os.SystemClock.elapsedRealtime()
                if (event is VideoRecordEvent.Status) seconds = event.recordingStats.recordedDurationNanos / 1e9
                if (event is VideoRecordEvent.Finalize) {
                    val long = event.recordingStats.recordedDurationNanos / 1e9
                    recording = null
                    if (gone[0]) { raw.delete(); return@start }
                    runCatching { ProcessCameraProvider.getInstance(context).get().unbindAll() }                 // it is off while one looks at what was made
                    if (onPhone[0]) { raw.delete(); failed = io.github.veritasx1.lichat.ON_THE_PHONE; stage = RoundStage.FAILED; return@start }
                    if (long < 0.5 || raw.length() == 0L) { raw.delete(); failed = roundWrong(event.error, if (asked == 0L) 0 else android.os.SystemClock.elapsedRealtime() - asked); stage = RoundStage.FAILED; return@start }
                    stage = RoundStage.WORKING
                    waitWork({ try { ClipMaker.round(context, raw) } finally { raw.delete() } }) { made, error ->
                        if (gone[0]) made?.file?.delete()
                        else if (made == null) { failed = error; stage = RoundStage.FAILED }
                        else { clip = made; seconds = made.seconds; stage = RoundStage.REVIEW }
                    }
                }
            }
        } catch (e: SecurityException) { raw.delete(); failed = "LiChat darf das Mikrofon nicht benutzen – in den Android-Einstellungen erlauben."; stage = RoundStage.FAILED; null }
        if (recording != null) stage = RoundStage.RECORDING
    }

    RoundCard(stage, seconds, failed ?: problem, canTurn, playing, onRecord = { record() }, onStop = { recording?.stop() }, onTurn = { stage = RoundStage.STARTING; front = !front },
        onPlay = { playing = true }, onAgain = { quiet(); clip?.file?.delete(); clip = null; failed = null; stage = RoundStage.STARTING; round++ },
        onSend = { clip?.let { quiet(); onSend(it) } }, onClose = onClose) {
        val made = clip
        if (made == null) { if (stage != RoundStage.FAILED) AndroidView({ preview }, Modifier.fillMaxSize()) }
        else {
            val still = remember(made) { BitmapFactory.decodeByteArray(made.still, 0, made.still.size)?.asImageBitmap() }
            if (playing) VideoSurface(1f, Modifier.fillMaxSize()) { surface ->
                if (surface == null) quiet()
                else if (player == null) player = runCatching { MediaPlayer().apply { setDataSource(made.file.path); setSurface(surface); setOnCompletionListener { quiet() }; prepare(); start() } }.getOrElse { playing = false; null }
            }
            if (still != null && !playing) Image(still, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
        }
    }
}
