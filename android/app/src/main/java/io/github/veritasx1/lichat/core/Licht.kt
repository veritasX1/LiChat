package io.github.veritasx1.lichat.core

import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.os.Handler
import android.os.Looper
import android.util.Range
import androidx.annotation.OptIn
import androidx.camera.camera2.interop.Camera2Interop
import androidx.camera.camera2.interop.ExperimentalCamera2Interop
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleOwner
import uniffi.lichat_core.Auge
import uniffi.lichat_core.Gesehen
import uniffi.lichat_core.Koppler
import java.util.concurrent.Executors
import kotlin.concurrent.thread

/** Torch and camera, never both at once: the own light would dazzle the own camera, and Android lends the torch only while no
 *  camera is open. Called and calling on the main thread, nothing after stop(). */
interface LichtGeraet {
    /** Morse as a tone: loudspeaker and microphone instead (Morseton). */
    val ton: Boolean get() = false
    /** Pictures stay on the phone and are gone after a moment, only what blinks in them is handed on. */
    fun look(morse: Boolean, seen: (Gesehen) -> Unit, failed: (String) -> Unit)
    fun blink(times: List<UShort>, done: (String?) -> Unit)
    /** Dark at once; done() of what was blinking does not come any more. */
    fun dark()
    fun stop()
}

/** The Light carrier of Funk.kt (9dc45951). Nobody has to be found: the phones are pointed at each other, one blinks, the other
 *  looks. [tell]: what is going on; [blinking]: nothing can be sent now. */
class Licht(private val device: LichtGeraet, private val tell: (String) -> Unit, private val blinking: (Boolean) -> Unit,
            private val later: (Long, () -> Unit) -> Unit = { ms, what -> Handler(Looper.getMainLooper()).postDelayed(what, ms) }) : Traeger {
    override val way get() = "licht"
    override val searching get() = READY
    override val ready get() = READY
    override val rest get() = "Zehn Minuten war es still. Die Kamera ist wieder aus."
    override val tries get() = 2
    override val finds get() = false

    private var turn = 0
    private lateinit var got: (ByteArray) -> Unit
    private lateinit var over: (String) -> Unit
    private val queue = ArrayDeque<ByteArray>()
    private var busy = false
    private var answering = false
    private var last: ByteArray? = null
    private var now: ByteArray? = null

    override fun start(core: Koppler, linked: (ULong?) -> Unit, got: (ByteArray) -> Unit, over: (String) -> Unit) {
        turn++
        this.got = got; this.over = over
        val epoch = core.epoche() ?: return over("Für dieses Gespräch fehlt noch der Schlüssel")
        look()
        linked(epoch)
    }

    private fun look() = device.look(false, ::seen) { reason -> val tell = over; stop(); tell(reason) }

    private fun seen(what: Gesehen) {
        when (what) {
            is Gesehen.Licht -> if (what.an) tell("Licht erkannt, liest … Beide Geräte ruhig halten.") else tell(READY)
            is Gesehen.Paket -> {
                val now = turn
                answering = true                                 // got() answers at once or after storing it
                for (reading in what.lesarten) if (now == turn) got(reading)      // the packet's own tag decides, the wrong ones fall through
            }
            is Gesehen.Text -> {}
        }
    }

    /** The same once more while it blinks or waits: once is enough, nobody looks meanwhile. */
    override fun send(packet: ByteArray) {
        if (busy && now?.contentEquals(packet) == true || queue.any { it.contentEquals(packet) }) return
        queue.addLast(packet)
        next()
    }

    private fun next() {
        if (busy) return
        val packet = queue.removeFirstOrNull() ?: return
        busy = true
        now = packet
        blinking(true)
        val now = turn
        val answer = packet.size <= ANSWER
        val once = !answer && last?.contentEquals(packet) == true         // nobody has answered
        if (!answer) last = packet
        val times = uniffi.lichat_core.blitze(packet).dropLast(1)      // the last darkness is the camera's turn already
        val length = times.sumOf { it.toLong() }
        // After a message the other side needs a moment to look again.
        later(if (answer || answering) PAUSE else 1) {
            if (now != turn || !busy) return@later
            answering = false
            val ends = System.nanoTime() / 1_000_000 + length + 500
            fun count() {
                if (now != turn || !busy) return
                val left = (ends - System.nanoTime() / 1_000_000 + 999) / 1000
                tell(if (left <= 0) "Gleich fertig …" else if (answer) "Empfangen. Bestätigt mit Licht, noch $left s." else (if (once) "Keine Bestätigung. Blinkt noch einmal, noch " else "Blinkt, noch ") + "$left s. Beide Geräte ruhig halten.")
                if (left > 0) later(1000, ::count)
            }
            count()
            device.blink(times) { error ->
                if (now != turn) return@blink
                if (error != null) { val tell = over; stop(); tell(error); return@blink }
                busy = false
                look()
                blinking(false)
                tell(if (answer) READY else if (once) "Wartet auf die Bestätigung, bis zu einer Minute …" else "Wartet bis zu einer Minute auf die Bestätigung. Kommt keine, blinkt es noch einmal.")
                next()
            }
        }
    }

    /** „Abbrechen“: dark at once. */
    fun abort() {
        queue.clear()
        if (!busy) return
        turn++
        busy = false
        device.dark()
        look()
        blinking(false)
    }

    override fun patience(packets: List<ByteArray>) = packets.sumOf { p -> uniffi.lichat_core.blitze(p).sumOf { it.toLong() } } + 3_000 + PAUSE + LONGEST_ANSWER

    override fun stop() { turn++; queue.clear(); busy = false; device.stop() }

    companion object {
        const val READY = "Haltet die Rückseiten der Geräte zueinander, bis das andere Gerät im Bild ist."
        private const val ANSWER = 22
        private const val PAUSE = 2_500L
        private const val LONGEST_ANSWER = 56_000L
        /** More would be minutes. */
        const val CHARS = 40

        /** About how long a text blinks, in seconds. */
        fun seconds(text: String) = Math.round(1 + ((30 + text.trim().toByteArray().size) * 8 + 2) / 3 * 0.574).toInt()
        const val ANSWER_S = 35

        fun there(context: Context) = context.packageManager.hasSystemFeature(PackageManager.FEATURE_CAMERA_FLASH)
    }
}

/** Morse as a beeping tone: played, and heard with the microphone, never both at once. Nothing is recorded. */
class Morseton(private val level: (Float) -> Unit = {}) : LichtGeraet {
    override val ton get() = true
    private val player = TonPlayer()
    private val ear = TonListener()
    override fun look(morse: Boolean, seen: (Gesehen) -> Unit, failed: (String) -> Unit) =
        ear.start(uniffi.lichat_core.MorseOhr(), { for (what in it) seen(what) }, { failed(it ?: "Das Mikrofon ist wieder aus.") }, level)
    override fun blink(times: List<UShort>, done: (String?) -> Unit) { ear.stop(); level(0f); player.play(uniffi.lichat_core.morseKlang(times), done = done) }
    override fun dark() = player.stop()
    override fun stop() { player.stop(); ear.stop() }
}

/** What is read of Morse grows in one bubble until it is quiet. [write]: the text so far and the bubble it is in → that bubble. */
class Mitschrift(private val write: (String, String?) -> String, private val keep: () -> Unit, private val news: () -> Unit,
                 private val ready: String, private val reads: String) {
    private var mid: String? = null
    private var read = ""

    /** Something that could be read stands there. */
    val worthy get() = mid != null

    /** What to show, or null. */
    fun seen(what: Gesehen): String? {
        when (what) {
            is Gesehen.Licht -> { done(); return if (what.an) reads else ready }
            is Gesehen.Text -> {
                read += what.text
                val text = read.trim()
                if (mid == null && !Morsen.worth(text)) return if (text.isEmpty()) null else "Liest: $text"
                val fresh = mid == null
                mid = write(text, mid)
                if (fresh) keep()
                news()
                return if (fresh) reads else null
            }
            is Gesehen.Paket -> return null
        }
    }

    fun done() {
        // what could not be read at the very end was no sign any more
        mid?.let { write(read.trim().trimEnd('□', ' '), it); keep() }
        mid = null; read = ""
    }
}

/** Real Morse in a conversation (Olaf 26.12.), readable by everybody. [show]: what is going on; [news]: the transcript has changed;
 *  [over]: it ended by itself. Nothing goes over the network. Everything on the main thread, only storing is not. */
class Morsen(private val account: Account, private val cid: String, private val device: LichtGeraet, private val show: (String) -> Unit,
             private val news: () -> Unit, private val blinking: (Boolean) -> Unit, private val over: (String) -> Unit,
             private val later: (Long, () -> Unit) -> Unit = { ms, what -> Handler(Looper.getMainLooper()).postDelayed(what, ms) }) {
    private var open = false
    private var turn = 0
    private var active = 0
    private var sending: String? = null

    fun open() { open = true; look() }

    /** Something is going on: the ten minutes begin anew. */
    fun rest() { val now = ++active; if (open) later(REST) { if (open && now == active) fail("Zehn Minuten war es still. ${if (device.ton) "Das Mikrofon" else "Die Kamera"} ist wieder aus.") } }

    private val ready = if (device.ton) HEARS else READY
    private val reads = if (device.ton) "Morsezeichen erkannt, liest …" else "Licht erkannt, liest …"

    private fun look() { rest(); show(ready); device.look(true, ::seen, ::fail) }

    private fun fail(reason: String) { close(); over(reason) }

    private val page = Mitschrift({ text, mid -> account.morseNote(cid, text, false, mid) }, ::keep, news, ready, reads)

    private fun seen(what: Gesehen) { rest(); page.seen(what)?.let(show) }

    private fun readDone() = page.done()

    private fun keep() { thread(name = "morsen") { account.keepMorse() } }

    /** false: nothing in it that Morse knows, or it blinks already. */
    fun send(text: String): Boolean {
        val times = times(text, device.ton)
        if (!open || sending != null || times.isNullOrEmpty()) return false
        readDone()
        val now = ++turn
        val ends = System.nanoTime() / 1_000_000 + times.sumOf { it.toLong() } + 500
        sending = account.morseNote(cid, text, true)
        keep()
        blinking(true)
        news()
        fun count() {
            if (now != turn || sending == null) return
            val left = (ends - System.nanoTime() / 1_000_000 + 999) / 1000
            show(if (left > 0) "Morst, noch $left s." else "Gleich fertig …")
            if (left > 0) later(1000, ::count)
        }
        count()
        device.blink(times) { error ->
            if (now != turn) return@blink
            if (error != null) { broken(); fail(error); return@blink }
            sending = null
            blinking(false)
            look()
        }
        return true
    }

    private fun broken() {
        turn++
        val mid = sending ?: return
        sending = null
        account.morseBroken(cid, mid)
        keep()
        blinking(false)
        news()
    }

    fun abort() { if (sending != null) { device.dark(); broken(); look() } }

    fun close() {
        if (!open) return
        open = false
        device.stop()
        readDone()
        broken()
    }

    companion object {
        const val READY = "Halte die Kamera auf das blinkende Licht."
        const val HEARS = "Hört zu …"
        const val CHARS = 80
        private const val REST = 600_000L

        /** Enough for a bubble: a word of two signs that could be read. Less is shown in the bar only. */
        fun worth(text: String) = text.split(' ').any { word -> word.replace("□", "").length > 1 }

        private fun times(text: String, ton: Boolean) = if (ton) uniffi.lichat_core.morseZeiten(text) else uniffi.lichat_core.morse(text)

        /** About how long it blinks, 0: nothing in it that Morse knows. */
        fun seconds(text: String, ton: Boolean = false): Int = times(text, ton)?.takeIf { it.isNotEmpty() }?.let { t -> maxOf(1, Math.round(t.sumOf { it.toInt() } / 1000f)) } ?: 0
    }
}

class KameraUndLeuchte(private val context: Context, private val lifecycle: LifecycleOwner, private val view: PreviewView) : LichtGeraet {
    private val manager = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
    private val main = Handler(Looper.getMainLooper())
    private val executor = Executors.newSingleThreadExecutor()
    private var turn = 0
    @Volatile private var lamp: Any? = null                  // whoever holds this may switch the torch
    private var provider: ProcessCameraProvider? = null
    private var looking: androidx.camera.core.Camera? = null

    /** While something blinks the exposure stays as it is: a bright screen would drag it along, and flashes run together (moto g84, 26.12.).
     *  To compare on a real phone: adb shell setprop debug.lichat.belichtung frei */
    @OptIn(ExperimentalCamera2Interop::class)
    private fun steady(on: Boolean) {
        if (io.github.veritasx1.lichat.BuildConfig.DEBUG && property("debug.lichat.belichtung") == "frei") return
        if (io.github.veritasx1.lichat.BuildConfig.DEBUG) android.util.Log.i("LiChatLicht", "Belichtung ${if (on) "gesperrt" else "frei"}")
        looking?.let { androidx.camera.camera2.interop.Camera2CameraControl.from(it.cameraControl).addCaptureRequestOptions(
            androidx.camera.camera2.interop.CaptureRequestOptions.Builder().setCaptureRequestOption(CaptureRequest.CONTROL_AE_LOCK, on).build()) }
    }

    private fun back() = manager.cameraIdList.firstOrNull {
        val c = manager.getCameraCharacteristics(it)
        c.get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_BACK && c.get(CameraCharacteristics.FLASH_INFO_AVAILABLE) == true
    }

    @OptIn(ExperimentalCamera2Interop::class)
    override fun look(morse: Boolean, seen: (Gesehen) -> Unit, failed: (String) -> Unit) {
        val now = ++turn
        lamp = null
        val future = ProcessCameraProvider.getInstance(context)
        future.addListener({
            if (now != turn) return@addListener
            try {
                val provider = future.get().also { this.provider = it }
                val eye = Auge(morse)
                val show = Preview.Builder().build().also { it.surfaceProvider = view.surfaceProvider }
                val builder = ImageAnalysis.Builder().setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                // Thirty pictures a second also in the dark: longer exposed, the flashes would run into each other.
                val rates = back()?.let { manager.getCameraCharacteristics(it).get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES) }
                if (rates?.contains(Range(30, 30)) == true)
                    Camera2Interop.Extender(builder).setCaptureRequestOption(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, Range(30, 30))
                val analysis = builder.build()
                analysis.setAnalyzer(executor) { image ->
                    image.use {
                        val plane = it.planes[0]
                        val bytes = ByteArray(plane.buffer.remaining()).also(plane.buffer::get)
                        val found = eye.bild((it.imageInfo.timestamp / 1_000_000).toULong(), bytes, plane.rowStride.toUInt(), it.width.toUInt(), it.height.toUInt())
                        if (io.github.veritasx1.lichat.BuildConfig.DEBUG) for (note in eye.notizen()) note.chunked(3000).forEach { android.util.Log.i("LiChatLicht", "gesehen: $it") }
                        found.filterIsInstance<Gesehen.Licht>().lastOrNull()?.let { light -> main.post { if (now == turn) steady(light.an) } }
                        if (found.isNotEmpty()) main.post { if (now == turn) for (what in found) seen(what) }
                    }
                }
                provider.unbindAll()
                val camera = provider.bindToLifecycle(lifecycle, CameraSelector.DEFAULT_BACK_CAMERA, show, analysis)
                // A little dark: the lamp stays a point, and the room behind it does not reach white.
                looking = camera
                val exposure = camera.cameraInfo.exposureState
                if (exposure.isExposureCompensationSupported)
                    camera.cameraControl.setExposureCompensationIndex(maxOf(exposure.exposureCompensationRange.lower, (-1.5 / exposure.exposureCompensationStep.toDouble()).toInt()))
            } catch (_: Exception) {
                failed("Die Kamera lässt sich gerade nicht öffnen")
            }
        }, ContextCompat.getMainExecutor(context))
    }

    override fun blink(times: List<UShort>, done: (String?) -> Unit) {
        val now = ++turn
        provider?.unbindAll()
        val mine = Any()
        lamp = mine
        thread(name = "leuchte", priority = Thread.MAX_PRIORITY) {
            val error = when (io.github.veritasx1.lichat.BuildConfig.DEBUG.let { if (it) kind() else "" }) {
                "schalter" -> shine(times, mine)
                "dauernd" -> Aufnahme(times, mine, false).run()
                else -> Aufnahme(times, mine, true).run()
            }
            main.post { if (now == turn) done(error) }
        }
    }

    /** Only to compare on a real phone: adb shell setprop debug.lichat.leuchte schalter|dauernd|einzeln */
    private fun kind() = property("debug.lichat.leuchte")

    private fun property(name: String) = runCatching { Runtime.getRuntime().exec(arrayOf("getprop", name)).inputStream.bufferedReader().readText().trim() }.getOrDefault("")

    /** The torch out of a running recording that nobody looks at. setTorchMode takes up to a second on some phones (moto g84:
     *  the camera is set up and taken down every time). Here every picture carries whether there is light, thirty a second, so the
     *  camera keeps the time. [each] false: the lasting request is changed by the clock instead. */
    private inner class Aufnahme(private val times: List<UShort>, private val mine: Any, private val each: Boolean) {
        private val hands = android.os.HandlerThread("leuchte-kamera").apply { start() }
        private val handler = Handler(hands.looper)
        private val done = java.util.concurrent.LinkedBlockingQueue<Any>()
        private val seen = java.util.concurrent.atomic.AtomicInteger()
        private val log = StringBuilder()
        private var lit = false
        private var since = 0L

        private val results = object : CameraCaptureSession.CaptureCallback() {
            override fun onCaptureCompleted(session: CameraCaptureSession, request: CaptureRequest, result: android.hardware.camera2.TotalCaptureResult) {
                val at = (result.get(android.hardware.camera2.CaptureResult.SENSOR_TIMESTAMP) ?: 0) / 1_000_000
                val now = request.get(CaptureRequest.FLASH_MODE) == CaptureRequest.FLASH_MODE_TORCH
                if (now != lit) { if (log.length < 3000) log.append(if (now) "aus " else "an ").append(at - since).append(' '); lit = now; since = at }
                if (request.tag == FRAME) seen.incrementAndGet() else done.offer(Unit)
            }
        }

        fun run(): String? {
            var camera: CameraDevice? = null
            var reader: android.media.ImageReader? = null
            try {
                val id = back() ?: return "Dieses Gerät hat keine Leuchte"
                val facts = manager.getCameraCharacteristics(id)
                val rate = Range(30, 30)
                // Slower pictures are too coarse for three bits a flash.
                if (facts.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES)?.contains(rate) != true) return shine(times, mine)
                val size = facts.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)!!.getOutputSizes(android.graphics.ImageFormat.YUV_420_888)
                    .filter { it.width >= 320 }.minBy { it.width * it.height }
                reader = android.media.ImageReader.newInstance(size.width, size.height, android.graphics.ImageFormat.YUV_420_888, 3)
                reader.setOnImageAvailableListener({ it.acquireLatestImage()?.close() }, handler)         // nobody looks
                // The preview takes a moment to close; until then the camera is refused.
                val until = System.nanoTime() + 4_000_000_000
                while (camera == null) {
                    if (lamp !== mine) return null
                    if (System.nanoTime() > until) return "Die Leuchte ist gerade nicht frei"
                    camera = open(id) ?: run { Thread.sleep(80); null }
                }
                val session = session(camera, reader.surface) ?: return "Die Leuchte ließ sich nicht einschalten"
                fun request(light: Boolean, tag: Any?) = camera.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW).apply {
                    addTarget(reader.surface)
                    set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, rate)
                    set(CaptureRequest.CONTROL_AE_MODE, CaptureRequest.CONTROL_AE_MODE_ON)
                    set(CaptureRequest.FLASH_MODE, if (light) CaptureRequest.FLASH_MODE_TORCH else CaptureRequest.FLASH_MODE_OFF)
                    setTag(tag)
                }.build()
                session.setRepeatingRequest(request(false, null), results, handler)
                repeat(10) { done.poll(2, java.util.concurrent.TimeUnit.SECONDS) ?: return "Die Leuchte ließ sich nicht einschalten" }      // running evenly
                if (each) pictures(session, frames(times, rate.upper), request(true, FRAME), request(false, FRAME))
                else clock(session, request(true, null), request(false, null))
                return null
            } catch (_: Exception) {
                return if (lamp === mine) "Die Leuchte ging mittendrin aus" else null
            } finally {
                runCatching { camera?.close() }          // dark
                runCatching { reader?.close() }
                hands.quitSafely()
                if (io.github.veritasx1.lichat.BuildConfig.DEBUG) android.util.Log.i("LiChatLicht", "${if (each) "einzeln" else "dauernd"}: $log")
            }
        }

        /** Two seconds ahead, not more: „Abbrechen“ has to work, and thousands at once are too many for the system. */
        private fun pictures(session: CameraCaptureSession, light: BooleanArray, on: CaptureRequest, off: CaptureRequest) {
            var next = 0
            var still = 0
            while (seen.get() < light.size) {
                if (lamp !== mine) return
                val before = seen.get()
                while (next < light.size && next - before < 60) {
                    val some = light.slice(next until minOf(next + 15, light.size)).map { if (it) on else off }
                    session.captureBurst(some, results, handler)
                    next += some.size
                }
                Thread.sleep(20)
                still = if (seen.get() == before) still + 1 else 0
                if (still > 100) error("no pictures any more")
            }
        }

        private fun clock(session: CameraCaptureSession, on: CaptureRequest, off: CaptureRequest) {
            var due = System.nanoTime()
            for ((i, time) in times.withIndex()) {
                while (due > System.nanoTime()) { if (lamp !== mine) return; Thread.sleep(minOf((due - System.nanoTime()) / 1_000_000 + 1, 20)) }
                session.setRepeatingRequest(if (i % 2 == 0) on else off, results, handler)
                due += time.toLong() * 1_000_000
            }
            Thread.sleep(300)
        }

        @SuppressLint("MissingPermission")
        private fun open(id: String): CameraDevice? {
            val answer = java.util.concurrent.LinkedBlockingQueue<java.util.Optional<CameraDevice>>()
            try {
                manager.openCamera(id, object : CameraDevice.StateCallback() {
                    override fun onOpened(camera: CameraDevice) { answer.offer(java.util.Optional.of(camera)) }
                    override fun onDisconnected(camera: CameraDevice) { camera.close(); answer.offer(java.util.Optional.empty()) }
                    override fun onError(camera: CameraDevice, error: Int) { camera.close(); answer.offer(java.util.Optional.empty()) }
                }, handler)
            } catch (_: android.hardware.camera2.CameraAccessException) { return null }
            return answer.poll(3, java.util.concurrent.TimeUnit.SECONDS)?.orElse(null)
        }

        @Suppress("DEPRECATION")          // the new way is Android 9 and later only
        private fun session(camera: CameraDevice, surface: android.view.Surface): CameraCaptureSession? {
            val answer = java.util.concurrent.LinkedBlockingQueue<java.util.Optional<CameraCaptureSession>>()
            camera.createCaptureSession(listOf(surface), object : CameraCaptureSession.StateCallback() {
                override fun onConfigured(session: CameraCaptureSession) { answer.offer(java.util.Optional.of(session)) }
                override fun onConfigureFailed(session: CameraCaptureSession) { answer.offer(java.util.Optional.empty()) }
            }, handler)
            return answer.poll(3, java.util.concurrent.TimeUnit.SECONDS)?.orElse(null)
        }
    }

    private fun shine(times: List<UShort>, mine: Any): String? {
        val id = runCatching { back() }.getOrNull() ?: return "Dieses Gerät hat keine Leuchte"
        // The camera takes a moment to close; until then the torch is refused.
        val until = System.nanoTime() + 4_000_000_000
        while (runCatching { manager.setTorchMode(id, false) }.isFailure) {
            if (lamp !== mine) return null
            if (System.nanoTime() > until) return "Die Leuchte ist gerade nicht frei"
            Thread.sleep(50)
        }
        var due = System.nanoTime() + 400_000_000
        var last = 0L
        try {
            for ((i, time) in times.withIndex()) {
                val light = i % 2 == 0
                // Never sooner than a third of a second after the flash before, even if that one came late.
                if (light) due = maxOf(due, last + 336_000_000)
                while (true) {
                    if (lamp !== mine) return null
                    val left = due - System.nanoTime()
                    if (left <= 0) break
                    Thread.sleep(minOf(left / 1_000_000, 50), if (left < 1_000_000) (left % 1_000_000).toInt() else 0)
                }
                manager.setTorchMode(id, light)
                if (light) last = System.nanoTime()
                due += time.toLong() * 1_000_000
            }
            while (due > System.nanoTime() && lamp === mine) Thread.sleep(10)
            return null
        } catch (_: Exception) {
            return "Die Leuchte ging mittendrin aus"
        } finally {
            runCatching { manager.setTorchMode(id, false) }
        }
    }

    companion object {
        private const val FRAME = "bild"

        /** Light or dark for every picture of a camera with [rate] a second. Each length on its own in whole pictures, so that three
         *  bits stay two pictures apart: a torch that needs one more for every change (moto g84) is late by the same every time, and
         *  the other side finds out by how much. Never more than three flashes a second. */
        fun frames(times: List<UShort>, rate: Int): BooleanArray {
            val out = ArrayList<Boolean>()
            for ((i, time) in times.withIndex()) repeat(Math.round(time.toInt() * rate / 1000f)) { out.add(i % 2 == 0) }
            repeat(3) { out.add(false) }
            return out.toBooleanArray()
        }
    }

    override fun dark() { turn++; lamp = null }

    override fun stop() { dark(); runCatching { provider?.unbindAll() } }
}
