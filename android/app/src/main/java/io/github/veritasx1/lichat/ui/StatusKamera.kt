package io.github.veritasx1.lichat.ui

import android.graphics.Bitmap
import android.graphics.Matrix
import android.view.OrientationEventListener
import android.view.Surface
import androidx.camera.core.AspectRatio
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.AspectRatioStrategy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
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
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.waitForUpOrCancellation
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.onLongClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import io.github.veritasx1.lichat.ClipMaker
import io.github.veritasx1.lichat.core.STATUS_CLIP_S
import java.io.File

/** A photo or a clip for the status straight from the camera (4785b820): a tap takes a photo, holding the button records. The camera is on only
 *  while this is open, the microphone only while recording. Camera is allowed when this opens; without the microphone a video has no sound.
 *  [onFilm]: the raw file, the caller's from then on. */
@Composable
fun StatusCamera(onPhoto: (Bitmap) -> Unit, onFilm: (File) -> Unit, onClose: () -> Unit) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current
    val main = remember { ContextCompat.getMainExecutor(context) }
    var stage by remember { mutableStateOf(RoundStage.STARTING) }
    var seconds by remember { mutableStateOf(0.0) }
    var said by remember { mutableStateOf<String?>(null) }
    var front by remember { mutableStateOf(false) }
    var canTurn by remember { mutableStateOf(false) }
    var recording by remember { mutableStateOf<Recording?>(null) }
    val gone = remember { booleanArrayOf(false) }
    val onPhone = remember { booleanArrayOf(false) }              // somebody is on the phone: it would be without sound
    val upright = remember { intArrayOf(Surface.ROTATION_0) }                       // how the phone is held, also where the screen does not turn
    val sound = remember { ContextCompat.checkSelfPermission(context, android.Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED }
    val wide = remember { ResolutionSelector.Builder().setAspectRatioStrategy(AspectRatioStrategy.RATIO_16_9_FALLBACK_AUTO_STRATEGY) }
    val preview = remember { PreviewView(context).apply { scaleType = PreviewView.ScaleType.FILL_CENTER; implementationMode = PreviewView.ImplementationMode.COMPATIBLE; keepScreenOn = true } }
    val still = remember { ImageCapture.Builder().setResolutionSelector(wide.setResolutionStrategy(ResolutionStrategy(android.util.Size(2560, 1440), ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER)).build()).build() }
    var stillThere by remember { mutableStateOf(true) }
    val capture = remember { VideoCapture.withOutput(Recorder.Builder().setAspectRatio(AspectRatio.RATIO_16_9)
        .setQualitySelector(QualitySelector.from(Quality.HD, FallbackStrategy.higherQualityOrLowerThan(Quality.HD))).build()) }

    DisposableEffect(Unit) {
        val listener = object : OrientationEventListener(context) {
            override fun onOrientationChanged(degrees: Int) {
                if (degrees != ORIENTATION_UNKNOWN) upright[0] = when (degrees) { in 45..134 -> Surface.ROTATION_270; in 135..224 -> Surface.ROTATION_180; in 225..314 -> Surface.ROTATION_90; else -> Surface.ROTATION_0 }
            }
        }
        if (listener.canDetectOrientation()) listener.enable()
        onDispose { gone[0] = true; listener.disable() }
    }
    DisposableEffect(front) {
        val future = ProcessCameraProvider.getInstance(context)
        var left = false
        future.addListener({
            if (left) return@addListener
            try {
                val provider = future.get()
                val has = listOf(CameraSelector.DEFAULT_BACK_CAMERA, CameraSelector.DEFAULT_FRONT_CAMERA).filter { provider.hasCamera(it) }
                canTurn = has.size > 1
                val which = if (front && CameraSelector.DEFAULT_FRONT_CAMERA in has) CameraSelector.DEFAULT_FRONT_CAMERA else has.first()
                val look = Preview.Builder().setResolutionSelector(ResolutionSelector.Builder().setAspectRatioStrategy(AspectRatioStrategy.RATIO_16_9_FALLBACK_AUTO_STRATEGY).build()).build().also { it.surfaceProvider = preview.surfaceProvider }
                provider.unbindAll()
                stillThere = try { provider.bindToLifecycle(lifecycle, which, look, still, capture); true }
                    catch (_: IllegalArgumentException) { provider.unbindAll(); provider.bindToLifecycle(lifecycle, which, look, capture); false }          // not all three at once: the photo comes from the preview
                stage = RoundStage.READY
            } catch (e: Exception) { said = "Keine Kamera gefunden, oder eine andere App benutzt sie gerade"; stage = RoundStage.FAILED }
        }, main)
        onDispose { left = true; runCatching { recording?.stop() }; runCatching { future.get().unbindAll() } }
    }

    fun photo() {
        stage = RoundStage.WORKING; said = null
        fun wrong() { if (!gone[0]) { said = "Das Foto hat nicht geklappt. Bitte versuch es noch einmal."; stage = RoundStage.READY } }
        if (!stillThere) { val seen = preview.bitmap; if (seen != null) onPhoto(seen) else wrong(); return }
        still.targetRotation = upright[0]
        still.takePicture(main, object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                val made = runCatching { image.use { val raw = it.toBitmap(); val turn = it.imageInfo.rotationDegrees
                    if (turn == 0) raw else Bitmap.createBitmap(raw, 0, 0, raw.width, raw.height, Matrix().apply { postRotate(turn.toFloat()) }, true) } }.getOrNull()
                if (made == null) wrong() else if (!gone[0]) onPhoto(made)
            }
            override fun onError(exception: ImageCaptureException) = wrong()
        })
    }

    fun record() {
        if (recording != null) return
        val raw = ClipMaker.fresh(context)
        seconds = 0.0; said = null; onPhone[0] = false
        var asked = 0L
        capture.targetRotation = upright[0]
        recording = try {
            capture.output.prepareRecording(context, FileOutputOptions.Builder(raw).setDurationLimitMillis((STATUS_CLIP_S * 1000).toLong()).build()).let { if (sound) it.withAudioEnabled() else it }.start(main) { event ->
                if (event is VideoRecordEvent.Start) asked = android.os.SystemClock.elapsedRealtime()
                if (event is VideoRecordEvent.Status) seconds = event.recordingStats.recordedDurationNanos / 1e9
                if (event is VideoRecordEvent.Finalize) {
                    recording = null
                    if (gone[0]) { raw.delete(); return@start }
                    if (onPhone[0]) { raw.delete(); said = io.github.veritasx1.lichat.ON_THE_PHONE; stage = RoundStage.READY; return@start }
                    if (event.recordingStats.recordedDurationNanos < 500_000_000 || raw.length() == 0L) {
                        raw.delete(); said = roundWrong(event.error, if (asked == 0L) 0 else android.os.SystemClock.elapsedRealtime() - asked); stage = RoundStage.READY
                    } else onFilm(raw)
                }
            }
        } catch (e: Exception) { raw.delete(); said = "Die Aufnahme hat nicht geklappt. Bitte versuch es noch einmal."; stage = RoundStage.READY; null }
        if (recording != null) stage = RoundStage.RECORDING
    }

    io.github.veritasx1.lichat.HoldsTheSound(recording != null && sound, onDenied = { onPhone[0] = true; recording?.stop() }) { recording?.stop() }
    StatusCameraCard(stage, seconds, said ?: if (sound) null else "Ohne Erlaubnis für das Mikrofon haben Videos keinen Ton.", canTurn, onPhoto = { photo() }, onRecord = { record() }, onStop = { recording?.stop() },
        onTurn = { stage = RoundStage.STARTING; front = !front }, onClose = onClose) { if (stage != RoundStage.FAILED) AndroidView({ preview }, Modifier.fillMaxSize()) }
}

/** How long the button is held before it is a video. */
private const val FILM_AFTER_MS = 350L

/** The whole screen without what the camera shows: [picture] draws that. */
@Composable
fun StatusCameraCard(stage: RoundStage, seconds: Double, said: String?, canTurn: Boolean, onPhoto: () -> Unit, onRecord: () -> Unit, onStop: () -> Unit, onTurn: () -> Unit, onClose: () -> Unit, picture: @Composable () -> Unit) {
    val now by rememberUpdatedState(stage); val photo by rememberUpdatedState(onPhoto); val record by rememberUpdatedState(onRecord); val stop by rememberUpdatedState(onStop)
    val on = stage == RoundStage.RECORDING
    androidx.activity.compose.BackHandler(onBack = onClose)
    Column(Modifier.wholeScreen("Kamera").background(Color.Black).pointerInput(Unit) { detectTapGestures { } }
        .windowInsetsPadding(WindowInsets.systemBars), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.fillMaxWidth().heightIn(min = barHeight(52.dp))) {
            BasicText(if (on) "%d:%02d".format(seconds.toInt() / 60, seconds.toInt() % 60) else "Kamera", style = style(17f, 600, if (on) Color(0xFFFF6961) else Color.White), modifier = Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterStart).padding(start = 8.dp).size(44.dp).clip(CircleShape).clickable(role = Role.Button, onClick = onClose).semantics { contentDescription = "Schließen" },
                contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, Color.White, 20.dp) }
        }
        Box(Modifier.weight(1f).fillMaxWidth().padding(horizontal = 8.dp), contentAlignment = Alignment.Center) {
            val lying = LocalConfiguration.current.let { it.screenWidthDp > it.screenHeightDp }
            Box(Modifier.aspectRatio(if (lying) 16f / 9f else 9f / 16f).clip(RoundedCornerShape(16.dp)).background(Color(0xFF1C1C1E))) { picture() }
        }
        BasicText(when {
            stage == RoundStage.STARTING -> "Kamera startet …"
            stage == RoundStage.WORKING -> "Einen Moment …"
            on -> "Loslassen beendet das Video"
            else -> said ?: "Tippen: Foto · Halten: Video bis ${STATUS_CLIP_S.toInt()} Sekunden"
        }, style = style(14f, 400, if (stage == RoundStage.FAILED) Color(0xFFFF6961) else Color.White.copy(alpha = 0.8f)).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
        Box(Modifier.fillMaxWidth().height(96.dp).padding(horizontal = 32.dp), contentAlignment = Alignment.Center) {
            if (stage != RoundStage.FAILED) Box(Modifier.size(84.dp).pointerInput(Unit) {
                awaitEachGesture {
                    awaitFirstDown().consume()
                    if (now == RoundStage.RECORDING) { if (waitForUpOrCancellation() != null) stop(); return@awaitEachGesture }          // begun without holding, by a screen reader or a switch
                    if (now != RoundStage.READY) return@awaitEachGesture
                    var held = true
                    withTimeoutOrNull(FILM_AFTER_MS) { val up = waitForUpOrCancellation(); held = false; if (up != null) photo() }
                    if (!held) return@awaitEachGesture
                    record()
                    try { do { val event = awaitPointerEvent(); event.changes.forEach { it.consume() } } while (event.changes.any { it.pressed }) } finally { stop() }
                }
            }.semantics(mergeDescendants = true) {
                role = Role.Button; contentDescription = if (on) "Aufnahme beenden" else "Foto aufnehmen"
                onClick(if (on) "Aufnahme beenden" else "Foto aufnehmen") { if (now == RoundStage.RECORDING) stop() else if (now == RoundStage.READY) photo(); true }
                if (!on) onLongClick("Video aufnehmen") { if (now == RoundStage.READY) record(); true }
            }, contentAlignment = Alignment.Center) {
                Ring(if (on) (seconds / STATUS_CLIP_S).toFloat() else 1f, if (on) Color(0xFFFF453A) else Color.White, Modifier.fillMaxSize())
                Box(Modifier.size(if (on) 44.dp else 66.dp).clip(CircleShape).background(if (on) Color(0xFFFF453A) else Color.White.copy(alpha = if (stage == RoundStage.READY) 1f else 0.4f)))
            }
            if (!on && canTurn) Box(Modifier.align(Alignment.CenterEnd).size(48.dp).clip(CircleShape).background(Color.White.copy(alpha = 0.18f)).clickable(enabled = stage == RoundStage.READY, role = Role.Button, onClick = onTurn)
                .semantics { contentDescription = "Andere Kamera" }, contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Turn, Color.White, 24.dp) }
        }
    }
}
