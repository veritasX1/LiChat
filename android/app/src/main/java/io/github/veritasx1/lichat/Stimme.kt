package io.github.veritasx1.lichat

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.media.AudioAttributes
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.media.MediaPlayer
import android.os.PowerManager
import android.view.Surface
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import io.github.veritasx1.lichat.core.Account
import org.json.JSONObject
import java.io.File

/** What plays – a voice message or a round video, one at a time, in whatever conversation (ba78f4f4). It goes on when the conversation is left
 *  (f091; the bar on top stops it), is followed by the next one this person sent (f092), and at the ear only the ear hears it (f093). */
class Voices(private val context: Context, private val later: (job: () -> Unit, done: (String?) -> Unit) -> Unit, private val problem: (String?) -> Unit,
             private val sound: (File, Boolean, () -> Unit) -> Sound = { file, ear, over -> Playing(file, ear, over) }) {

    class Now(val account: Account, val cid: String, val mid: String, val from: String, val info: JSONObject) { val id: String get() = info.optString("id") }

    /** The player underneath – a test hands in one of its own. */
    interface Sound {
        val playing: Boolean
        val at: Int
        val length: Int
        /** Width by height of the picture, 0: none. */
        val shape: Float get() = 0f
        fun start(speed: Float)
        fun pause()
        fun seek(ms: Int)
        fun rate(speed: Float)
        fun show(surface: Surface?)
        fun close()
    }

    var now by mutableStateOf<Now?>(null)
        private set
    var paused by mutableStateOf(false)
        private set
    /** 1× / 1,5× / 2× like Signal (1a682a79) – kept for the next one too. */
    var speed by mutableStateOf(1f)
        private set
    private var player: Sound? = null
    private var file: File? = null
    private var surface: Surface? = null
    private var wanted: String? = null            // the one being fetched: a second tap elsewhere counts, not whichever is loaded last
    private var atEar = false

    /** ▶ or ⏸ on a message; another one takes over from what is playing. */
    fun press(account: Account, cid: String, info: JSONObject) {
        val id = info.optString("id")
        if (now?.id == id) { toggle(); return }
        pause()
        wanted = id
        val message = account.messageWith(cid, id)
        val mid = message?.optString("mid").orEmpty()
        val once = info.optBoolean("einmal")
        var bytes: ByteArray? = null
        later({ bytes = if (once) account.fetchOnce(cid, mid) else account.openAttachment(info) }) { error ->
            problem(error)
            val got = bytes
            if (got == null || wanted != id) return@later
            wanted = null
            close()
            val kept = File(File(context.cacheDir, "geoeffnet").apply { mkdirs() }, "$id.stimme")
            val made = runCatching { kept.writeBytes(got); sound(kept, false) { over(id) } }.getOrElse { kept.delete(); problem("Das lässt sich hier nicht abspielen"); return@later }
            if (once && !account.markOpened(cid, mid)) { made.close(); kept.delete(); Hub.changed(); return@later }      // opened means it begins to play: what could not be loaded or played does not count
            player = made; file = kept
            now = Now(account, cid, mid, message?.optString("from").orEmpty(), info)
            Hub.playing = mid
            paused = false
            if (once) later({ account.onceOpened(cid, mid) }) { Hub.changed() }
            else account.markListened(cid, id, made.length.takeIf { it > 0 }?.let { it / 1000.0 })             // the dot goes (1a682a79)
            made.show(surface)
            made.start(speed)
            if (!info.optBoolean("rund")) listen()
            Hub.changed()
        }
    }

    fun toggle() {
        val p = player ?: return
        if (p.playing) { p.pause(); paused = true } else { p.start(speed); paused = false; if (now?.info?.optBoolean("rund") == false) listen() }
    }

    fun pause() {
        wanted = null
        player?.takeIf { it.playing }?.let { it.pause(); paused = true }
    }

    fun close() {
        deaf()
        player?.close(); player = null
        file?.delete(); file = null
        now = null; paused = false
        Hub.playing = null
    }

    fun nextSpeed() {
        speed = when (speed) { 1f -> 1.5f; 1.5f -> 2f; else -> 1f }
        player?.takeIf { it.playing }?.rate(speed)
    }

    /** (position, duration) in ms, or null. */
    fun progress(): Pair<Int, Int>? = player?.let { it.at to it.length }
    fun seek(fraction: Float) { player?.let { it.seek((it.length * fraction.coerceIn(0f, 1f)).toInt()) } }

    fun shape() = player?.shape ?: 0f

    /** Where a round video is seen; null: only heard. */
    fun show(on: Surface?) { surface = on; player?.show(on) }

    /** Taken back, deleted, or another account: it falls silent as well. */
    fun check(account: Account?) {
        val n = now ?: return
        val message = if (account === n.account && account.chats.has(n.cid)) account.findMessage(n.cid, n.mid) else null
        if (message == null || message.optBoolean("zurueckgerufen") || message.has("geloescht")) close()
    }

    private fun over(id: String) {
        val n = now?.takeIf { it.id == id } ?: return
        n.account.heardOut(n.cid, n.mid)
        close()
        Hub.changed()
        n.account.voiceAfter(n.cid, n.mid)?.let { press(n.account, n.cid, it.getJSONObject("anhang")) }
    }

    // ---------------------------------------------------------------------------------------------------------- at the ear (f093)

    private val sensors = context.getSystemService(SensorManager::class.java)
    private val audio = context.getSystemService(AudioManager::class.java)
    private val dark = context.getSystemService(PowerManager::class.java)?.takeIf { it.isWakeLockLevelSupported(PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK) }
        ?.newWakeLock(PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK, "LiChat:Ohr")?.apply { setReferenceCounted(false) }
    private var hearing = false
    private val ear = object : SensorEventListener {
        override fun onSensorChanged(event: SensorEvent) { near(event.values[0] < minOf(5f, event.sensor.maximumRange)) }
        override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {}
    }

    private fun listen() {
        val sensor = sensors?.getDefaultSensor(Sensor.TYPE_PROXIMITY) ?: return
        if (hearing || headphones()) return
        hearing = sensors.registerListener(ear, sensor, SensorManager.SENSOR_DELAY_NORMAL)
        if (hearing) runCatching { dark?.acquire(60 * 60_000L) }
    }

    private fun deaf() {
        if (hearing) sensors?.unregisterListener(ear)
        hearing = false; atEar = false
        runCatching { dark?.takeIf { it.isHeld }?.release() }
    }

    private fun headphones() = audio?.getDevices(AudioManager.GET_DEVICES_OUTPUTS).orEmpty().any { it.type !in BUILT_IN }

    /** Held to the ear it goes on there, softly; taken away it rests – the room is not to hear the remainder. */
    internal fun near(held: Boolean) {
        val n = now ?: return
        if (held == atEar) return
        val old = player ?: return
        if (held && !old.playing) return
        atEar = held
        val at = old.at
        val kept = file ?: return
        old.close()
        player = runCatching { sound(kept, held) { over(n.id) } }.getOrElse { player = null; close(); return }
        player?.seek(at)
        if (held) player?.start(speed) else { paused = true; deaf() }
    }

    companion object {
        private val BUILT_IN = setOf(AudioDeviceInfo.TYPE_BUILTIN_EARPIECE, AudioDeviceInfo.TYPE_BUILTIN_SPEAKER, AudioDeviceInfo.TYPE_TELEPHONY, 24 /* TYPE_BUILTIN_SPEAKER_SAFE */)
    }
}

private class Playing(file: File, ear: Boolean, over: () -> Unit) : Voices.Sound {
    private val p = MediaPlayer()

    init {
        try {
            p.setAudioAttributes(AudioAttributes.Builder().setUsage(if (ear) AudioAttributes.USAGE_VOICE_COMMUNICATION else AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            p.setDataSource(file.absolutePath)
            p.setOnCompletionListener { over() }
            p.prepare()
        } catch (e: Exception) { p.release(); throw e }
    }

    override val playing get() = runCatching { p.isPlaying }.getOrDefault(false)
    override val at get() = runCatching { p.currentPosition }.getOrDefault(0)
    override val length get() = runCatching { p.duration }.getOrDefault(0)
    override val shape get() = runCatching { p.videoWidth / p.videoHeight.toFloat() }.getOrDefault(0f).takeIf { it.isFinite() } ?: 0f
    override fun start(speed: Float) { runCatching { p.start(); if (speed != p.playbackParams.speed) p.playbackParams = p.playbackParams.setSpeed(speed) } }
    override fun pause() { runCatching { p.pause() } }
    override fun seek(ms: Int) { runCatching { p.seekTo(ms) } }
    override fun rate(speed: Float) { runCatching { p.playbackParams = p.playbackParams.setSpeed(speed) } }
    override fun show(surface: Surface?) { runCatching { p.setSurface(surface) } }
    override fun close() { runCatching { p.stop() }; p.release() }
}
