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

    fun heard(found: TonLink): Heard {
        val server = URLEncoder.encode(found.server, "UTF-8")
        val code = found.text.chunked(4).joinToString("-")          // as people read it
        return when (found.art.toInt()) {
            CONTACT -> Heard("kontakt", found.server, found.text,
                "lichat://kontakt?server=$server&name=${found.text}&fp=${found.fp.joinToString("") { "%02x".format(it) }}")
            INVITATION -> Heard("einladung", found.server, code, "lichat://einladung?server=$server&code=$code")
            else -> Heard("koppeln", found.server, code, "lichat://koppeln?server=$server&code=$code")
        }
    }
}

/** Plays a sound once; done(error or null) on the main thread, never after stop(). */
class TonPlayer {
    @Volatile private var turn = 0
    private val main = Handler(Looper.getMainLooper())

    fun play(pcm: ByteArray, done: (String?) -> Unit) {
        val mine = ++turn
        thread(name = "ton-senden") {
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
                    var at = 0
                    while (at < sound.size && turn == mine) {
                        val wrote = track.write(sound, at, minOf(4800, sound.size - at))
                        if (wrote <= 0) error("write $wrote")
                        at += wrote
                    }
                    track.stop()                                    // plays what is still in its buffer
                    val until = SystemClock.elapsedRealtime() + 2000
                    while (turn == mine && track.playbackHeadPosition < sound.size / 2 && SystemClock.elapsedRealtime() < until) Thread.sleep(20)
                } finally { track.release() }
            }.exceptionOrNull()
            main.post { if (turn == mine) done(if (error == null) null else "Der Ton ließ sich nicht abspielen") }
        }
    }

    fun stop() { turn++ }
}

/** The microphone, raw and only passing through: nothing is written anywhere. Open from start() until stop() or the end of
 *  its minute; heard, over(error or null) and level(0…1) on the main thread, none after stop(). */
class TonListener {
    @Volatile private var turn = 0
    private val main = Handler(Looper.getMainLooper())

    @SuppressLint("MissingPermission")          // asked for before this opens
    fun start(heard: (Ton.Heard) -> Unit, over: (String?) -> Unit, level: (Float) -> Unit = {}, seconds: Int = Ton.LISTEN_S) {
        val mine = ++turn
        fun tell(what: () -> Unit) { main.post { if (turn == mine) what() } }
        thread(name = "ton-hoeren") {
            val error = runCatching {
                TonEmpfaenger().use { ear ->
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
                            ear.hoeren(piece.copyOf(got))?.let { found -> val link = Ton.heard(found); tell { heard(link) } }
                        }
                    } finally { mic.release() }
                }
            }.exceptionOrNull()
            tell { turn++; over(if (error == null) null else "Das Mikrofon lässt sich nicht öffnen") }
        }
    }

    fun stop() { turn++ }
}
