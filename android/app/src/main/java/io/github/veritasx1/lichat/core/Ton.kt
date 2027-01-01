package io.github.veritasx1.lichat.core

import android.annotation.SuppressLint
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import uniffi.lichat_core.TonEmpfaenger
import uniffi.lichat_core.TonLink
import uniffi.lichat_core.tonSenden
import java.net.URLEncoder
import kotlin.concurrent.thread

// Pairing by sound (327fac86): the same links as in the QR codes, made and heard in the core (ton.rs, ggwave). Everybody in
// the room hears them and could play others – what comes in is shown first, and a contact never counts as verified.

object Ton {
    const val RATE = 48000
    const val LISTEN_S = 60
    private const val INVITATION = 1
    private const val CONTACT = 2
    private const val DEVICE = 3

    /** What was heard, taken apart for showing: [kind] is einladung, kontakt or koppeln, [text] the code or user name. */
    class Heard(val kind: String, val server: String, val text: String, val link: String)

    /** A lichat:// link as sound: 16 bit mono at 48 kHz. */
    fun sound(link: String): ByteArray {
        val packet = Account.parseInviteUri(link)?.let { (server, code) -> TonLink(INVITATION.toUByte(), server, code, ByteArray(0)) }
            ?: Account.parseLinkUri(link)?.let { (server, code) -> TonLink(DEVICE.toUByte(), server, code, ByteArray(0)) }
            ?: Account.parseContactUri(link)?.let { (server, name, fp) ->
                TonLink(CONTACT.toUByte(), server, name, fp.chunked(2).mapNotNull { it.toIntOrNull(16)?.toByte() }.toByteArray())
            }
        return runCatching { tonSenden(packet!!) }.getOrElse { throw LiChatException("Das lässt sich nicht als Ton senden") }
    }

    /** Its [Heard.kind] is empty if server or code are none (1ede65eb): what is heard is shown, so nothing of it is passed on. */
    fun heard(found: TonLink): Heard {
        val server = URLEncoder.encode(found.server, "UTF-8")
        val code = found.text.chunked(4).joinToString("-")          // as people read it
        return when (found.art.toInt()) {
            CONTACT -> Heard("kontakt", found.server, found.text,
                "lichat://kontakt?server=$server&name=${found.text}&fp=${found.fp.joinToString("") { "%02x".format(it) }}")
            INVITATION -> Heard("einladung", found.server, code, "lichat://einladung?server=$server&code=$code")
            else -> Heard("koppeln", found.server, code, "lichat://koppeln?server=$server&code=$code")
        }.takeIf { Account.parseInviteUri(it.link) != null || Account.parseLinkUri(it.link) != null || Account.parseContactUri(it.link) != null } ?: Heard("", "", "", "")
    }
}

/** Plays a sound once; done(error or null) on the main thread, never after stop(). */
class TonPlayer {
    @Volatile private var turn = 0
    private val main = Handler(Looper.getMainLooper())

    /** [silent]: the last tone is out – at once, on the playing thread. done comes right after it, too. */
    fun play(pcm: ByteArray, silent: () -> Unit = {}, done: (String?) -> Unit) {
        val mine = ++turn
        thread(name = "ton-senden") {
            var told = false
            val error = runCatching {
                val quiet = ByteArray(Ton.RATE / 5 * 2)            // a loudspeaker that wakes up swallows the first moment
                val sound = quiet + pcm + quiet
                val format = AudioFormat.Builder().setSampleRate(Ton.RATE).setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build()
                val track = AudioTrack.Builder().setAudioFormat(format).setAudioAttributes(AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
                    .setBufferSizeInBytes(maxOf(AudioTrack.getMinBufferSize(Ton.RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT), 19200))
                    .build()
                try {
                    track.play()
                    val began = SystemClock.elapsedRealtime()
                    var at = 0
                    while (at < sound.size && turn == mine) {
                        val wrote = track.write(sound, at, minOf(4800, sound.size - at))
                        if (wrote <= 0) error("write $wrote")
                        at += wrote
                    }
                    // Before stop(): after it the position never gets to the end (moto g84, 26.12.: always the full two seconds of
                    // waiting, deaf for the answer). By the clock at the latest: what was written cannot take longer than it is.
                    val tones = (quiet.size + pcm.size) / 2
                    fun until(frames: Int, late: Long) {
                        val latest = began + frames * 1000L / Ton.RATE + late
                        while (turn == mine && track.playbackHeadPosition < frames && SystemClock.elapsedRealtime() < latest) Thread.sleep(10)
                    }
                    until(tones, 300)
                    if (turn == mine) { told = true; silent(); main.post { if (turn == mine) done(null) } }
                    until(sound.size / 2, 300)                      // the silence behind it, so nothing is cut off
                    track.stop()
                } finally { track.release() }
            }.exceptionOrNull()
            if (!told) main.post { if (turn == mine) done(if (error == null) null else "Der Ton ließ sich nicht abspielen") }
        }
    }

    fun stop() { turn++ }
}

/** The microphone, raw and only passing through: nothing is written anywhere. Open from start() until stop() or the end of
 *  its minute; heard, over(error or null) and level(0…1) on the main thread, none after stop(). */
class TonListener {
    @Volatile private var turn = 0
    private val main = Handler(Looper.getMainLooper())

    fun start(heard: (Ton.Heard) -> Unit, over: (String?) -> Unit, level: (Float) -> Unit = {}, seconds: Int = Ton.LISTEN_S) =
        listen({ TonEmpfaenger() }, { ear, pcm -> ear.hoeren(pcm)?.let(Ton::heard) }, heard, over, level, seconds)

    /** While this device sounds itself. */
    @Volatile var deaf = false

    /** For koppler.rs: until stop(). */
    fun start(core: uniffi.lichat_core.Koppler, heard: (List<uniffi.lichat_core.Gehoert>) -> Unit, over: (String?) -> Unit, level: (Float) -> Unit) =
        listen({ AutoCloseable { } }, { _, pcm -> core.hoeren(pcm).ifEmpty { null } }, heard, over, level, Int.MAX_VALUE)

    /** For „Rundruf“ (rundruf.rs), tones and Morse out of the same sound: until stop(). [core] stays open, others use it too. */
    fun start(core: uniffi.lichat_core.Rundruf, heard: (List<uniffi.lichat_core.Gerufen>, List<uniffi.lichat_core.Gesehen>) -> Unit, over: (String?) -> Unit, level: (Float) -> Unit) =
        listen({ uniffi.lichat_core.MorseOhr() }, { morse, pcm -> (core.hoeren(pcm) to morse.hoeren(pcm)).takeIf { it.first.isNotEmpty() || it.second.isNotEmpty() } },
            { heard(it.first, it.second) }, over, level, Int.MAX_VALUE)

    /** For real Morse (morseton.rs): until stop(). */
    fun start(core: uniffi.lichat_core.MorseOhr, heard: (List<uniffi.lichat_core.Gesehen>) -> Unit, over: (String?) -> Unit, level: (Float) -> Unit) =
        listen({ core }, { ear, pcm -> ear.hoeren(pcm).ifEmpty { null } }, heard, over, level, Int.MAX_VALUE)

    @SuppressLint("MissingPermission")
    private fun <E : AutoCloseable, T : Any> listen(open: () -> E, hear: (E, ByteArray) -> T?, heard: (T) -> Unit, over: (String?) -> Unit,
                                                    level: (Float) -> Unit, seconds: Int) {
        val mine = ++turn
        deaf = false
        fun tell(what: () -> Unit) { main.post { if (turn == mine) what() } }
        thread(name = "ton-hoeren") {
            val error = runCatching {
                open().use { ear ->
                    val size = maxOf(AudioRecord.getMinBufferSize(Ton.RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), Ton.RATE)
                    // VOICE_RECOGNITION: the one source every phone has without noise suppression, which would eat the tones
                    val mic = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, Ton.RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, size)
                    try {
                        mic.startRecording()
                        check(mic.recordingState == AudioRecord.RECORDSTATE_RECORDING)
                        val piece = ByteArray(9600)
                        val until = SystemClock.elapsedRealtime() + seconds * 1000L
                        while (turn == mine && SystemClock.elapsedRealtime() < until) {
                            val got = mic.read(piece, 0, piece.size)
                            check(got >= 0)
                            var loud = 0
                            for (i in 0 until got - 1 step 2) loud = maxOf(loud, kotlin.math.abs((piece[i].toInt() and 0xFF) or (piece[i + 1].toInt() shl 8)))
                            tell { level(loud / 32768f) }
                            if (!deaf) hear(ear, piece.copyOf(got))?.let { found -> tell { heard(found) } }
                        }
                    } finally { mic.release() }
                }
            }.exceptionOrNull()
            tell { turn++; over(if (error == null) null else "Das Mikrofon lässt sich nicht öffnen") }
        }
    }

    fun stop() { turn++ }
}
