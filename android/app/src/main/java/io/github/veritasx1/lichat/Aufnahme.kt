package io.github.veritasx1.lichat

import android.content.Context
import android.media.MediaRecorder
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** A voice message as spoken: (bytes, seconds, wave 0…31 × ~50). */
typealias Spoken = Triple<ByteArray, Double, List<Int>>

/** What records – in the tests one that answers late or never. Each call may take as long as the phone's sound service likes. */
interface Microphone { fun start(file: File); fun pause(); fun resume(); fun loudness(): Int; fun stop(); fun release() }

private class PhoneMicrophone(private val context: Context) : Microphone {
    private var r: MediaRecorder? = null
    override fun start(file: File) {
        r = (if (Build.VERSION.SDK_INT >= 31) MediaRecorder(context) else @Suppress("DEPRECATION") MediaRecorder()).apply {
            setAudioSource(MediaRecorder.AudioSource.MIC)
            setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
            setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
            setAudioSamplingRate(44_100)
            setAudioEncodingBitRate(64_000)
            setOutputFile(file.absolutePath)
            prepare()
            start()
        }
    }
    override fun pause() = r!!.pause()
    override fun resume() = r!!.resume()
    override fun loudness() = r!!.maxAmplitude
    override fun stop() = r!!.stop()
    override fun release() { r?.release() }
}

/**
 * One recording, from the tap to the bytes. Nothing of it runs on the main thread: with a Bluetooth headset that does not answer, the phone's sound service
 * takes ten seconds and more for each call, and LiChat would stand still (Michelle 28.12.). The calls follow one another, so one that was ended before
 * the microphone was there is ended as soon as it is – nothing goes on listening.
 */
class Recording(private val file: File, private val microphone: Microphone, private val onFailed: (Recording) -> Unit) {
    constructor(context: Context, file: File, onFailed: (Recording) -> Unit) : this(file, PhoneMicrophone(context), onFailed)

    private val thread = Executors.newSingleThreadScheduledExecutor { job -> Thread(job, "Aufnahme").apply { isDaemon = true } }
    private val main = Handler(Looper.getMainLooper())
    private val asked = now()
    @Volatile private var since = 0L             // 0: the microphone is not there yet
    @Volatile private var rested = 0L
    @Volatile private var ended = 0L
    @Volatile private var broken = false
    private val levels = mutableListOf<Int>()    // the loudness every 100 ms (1a682a79): the wave the receiver sees without fetching it

    private fun now() = SystemClock.elapsedRealtime()
    private val length: Long get() = if (since == 0L) 0 else ((if (rested > 0) rested else if (ended > 0) ended else now()) - since).coerceAtLeast(0)

    val seconds get() = (length / 1000).toInt()
    val rests get() = rested > 0
    /** The microphone takes long: that is said instead of a time that stands still. */
    val waits get() = since == 0L && now() - asked > 600

    init {
        thread.execute {
            if (ended > 0) return@execute
            try { microphone.start(file); since = now() } catch (_: Exception) { broken = true; if (ended == 0L) main.post { onFailed(this) } }
        }
        thread.scheduleWithFixedDelay({ if (since > 0 && rested == 0L && ended == 0L) runCatching { microphone.loudness() }.onSuccess { levels.add(it) } }, 100, 100, TimeUnit.MILLISECONDS)
    }

    /** ⏸ and ● (f086): what follows joins on without a gap – in the sound, the time and the wave. */
    fun pause(done: () -> Unit) = thread.execute {
        if (since > 0 && ended == 0L) runCatching {
            if (rested == 0L) { microphone.pause(); rested = now() }
            else { microphone.resume(); since += now() - rested; rested = 0; runCatching { microphone.loudness() } }
        }
        main.post(done)
    }

    /** Ends it. [done] gets what was spoken, or null and why there is nothing; without it everything is thrown away. */
    fun end(done: ((Spoken?, String?) -> Unit)?) {
        if (ended > 0) return
        ended = now()
        thread.execute {
            val there = since > 0
            val good = there && runCatching { microphone.stop() }.isSuccess
            val ms = length
            runCatching { microphone.release() }
            val spoken = try { if (done != null && good && ms >= 500) Spoken(file.readBytes(), ms / 1000.0, Media.wave(levels)) else null } catch (_: java.io.IOException) { null } finally { file.delete() }
            if (done != null) main.post { done(spoken, if (spoken != null) null else if (!there || since >= ended || ms >= 500) NOT_READY else "Die Aufnahme war zu kurz.") }
            thread.shutdown()
        }
    }

    companion object { const val NOT_READY = "Das Mikrofon war nicht bereit. Bitte versuch es noch einmal." }
}
