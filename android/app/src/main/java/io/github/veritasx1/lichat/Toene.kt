package io.github.veritasx1.lichat

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.net.Uri
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import org.json.JSONObject

/** Tones for notifications (c7726964, ed4e0eea): LiChat's own 24 from shared/toene/raw, each with a vibration in its time.
 *  Android fixes sound and vibration of a channel when it is made, so every tone has a channel of its own – made when it is
 *  first needed, taken away when nothing uses it any more. */
object Toene {
    class Ton(val id: String, val name: String, val about: String, val family: String, val file: String, val pattern: LongArray)

    const val NONE = "keiner"           // only the vibration
    const val ANDROID = "android"       // the phone's own notification tone, in the channel LiChat has always had
    private const val CHANNEL = "nachrichten-ton-"
    private val SHORT = longArrayOf(0, 70)
    private val SOUND = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()

    private var loaded: Pair<String, List<Ton>>? = null
    private fun file(context: Context) = loaded ?: JSONObject(context.resources.openRawResource(R.raw.toene).use { it.readBytes().decodeToString() }).let { all ->
        val list = all.getJSONArray("toene")
        all.getString("standard") to (0 until list.length()).map { list.getJSONObject(it) }.map { t ->
            val m = t.getJSONArray("muster")
            Ton(t.getString("id"), t.getString("name"), t.getString("beschreibung"), t.getString("gruppe"), t.getString("datei"), LongArray(m.length()) { m.getLong(it) })
        }
    }.also { loaded = it }

    fun all(context: Context) = file(context).second
    private fun find(context: Context, id: String?) = all(context).firstOrNull { it.id == id }
    private fun known(context: Context, id: String?) = id == NONE || id == ANDROID || find(context, id) != null

    /** The general tone, for people or for groups – only on this phone. */
    fun general(context: Context, group: Boolean): String =
        Settings.tone(context, group)?.takeIf { known(context, it) } ?: file(context).first

    /** What a conversation sounds like: its own tone, or the general one (also for a tone this version does not know). */
    fun of(context: Context, own: String?, group: Boolean): String = own?.takeIf { known(context, it) } ?: general(context, group)

    fun name(context: Context, id: String): String = when (id) { NONE -> "Keiner"; ANDROID -> "Ton des Handys"; else -> find(context, id)?.name ?: id }

    /** For the info of a conversation. */
    fun said(context: Context, own: String?, group: Boolean): String =
        if (own != null && known(context, own)) name(context, own) else "Standard (${name(context, general(context, group))})"

    /** The channel of a tone, made if it is not there yet. */
    fun channel(context: Context, id: String): String {
        val manager = context.getSystemService(NotificationManager::class.java)
        val importance = Settings.toneImportance(context)
        if (id == ANDROID) {
            manager.createNotificationChannel(NotificationChannel(Notifications.MESSAGES, "Nachrichten", importance).apply { description = "Neue Nachrichten in deinen Gesprächen" })
            return Notifications.MESSAGES
        }
        val tone = find(context, id)
        manager.createNotificationChannel(NotificationChannel(CHANNEL + id, "Nachrichten · " + if (tone == null) "ohne Ton" else tone.name, importance).apply {
            description = "Neue Nachrichten in Gesprächen mit diesem Ton"
            setSound(tone?.let { uri(context, it) }, SOUND)
            enableVibration(true)
            vibrationPattern = tone?.pattern ?: SHORT
        })
        return CHANNEL + id
    }

    /** By name, not by number: the number may be another one in the next version, and the channel keeps what it was given. */
    private fun uri(context: Context, tone: Ton): Uri = Uri.parse("android.resource://${context.packageName}/raw/${tone.file}")

    /** Up to now there was one channel with the phone's tone. Who had chosen a tone for it in Android's settings keeps that,
     *  and who had made it quieter or switched it off finds the new ones the same. Once. */
    fun begin(context: Context) {
        if (Settings.tonesBegun(context)) return
        val old = context.getSystemService(NotificationManager::class.java).getNotificationChannel(Notifications.MESSAGES)
        val own = old != null && old.sound != android.provider.Settings.System.DEFAULT_NOTIFICATION_URI
        Settings.beginTones(context, if (own) ANDROID else null, old?.importance ?: NotificationManager.IMPORTANCE_HIGH)
    }

    /** Channels no conversation uses any more go – but not while one of their notifications is still shown, it would go with them. */
    fun tidy(context: Context) {
        val account = Hub.account; val masto = Hub.masto
        if (account == null && masto == null) return          // not known yet what is used
        val used = mutableSetOf(general(context, false), general(context, true))
        account?.let { a -> synchronized(a.lock) { a.visibleChats().mapNotNullTo(used) { a.tone(it) } } }
        masto?.let { m -> m.visible.mapNotNullTo(used) { m.tone(it) } }
        val keep = used.map { if (it == ANDROID) Notifications.MESSAGES else CHANNEL + it }
        val manager = context.getSystemService(NotificationManager::class.java)
        val shown = runCatching { manager.activeNotifications.map { it.notification.channelId } }.getOrDefault(emptyList())
        for (c in manager.notificationChannels) if ((c.id == Notifications.MESSAGES || c.id.startsWith(CHANNEL)) && c.id !in keep && c.id !in shown) manager.deleteNotificationChannel(c.id)
    }

    private var playing: MediaPlayer? = null

    /** To try it: as loud as a notification would be, and with its vibration. */
    fun play(context: Context, id: String) {
        stop()
        val tone = find(context, id)
        val from = if (id == ANDROID) android.provider.Settings.System.DEFAULT_NOTIFICATION_URI else tone?.let { uri(context, it) }
        if (from != null) runCatching {
            playing = MediaPlayer().apply {
                setAudioAttributes(SOUND); setDataSource(context, from)
                setOnPreparedListener { it.start() }
                setOnCompletionListener { stop() }
                setOnErrorListener { _, _, _ -> stop(); true }
                prepareAsync()
            }
        }
        if (id != ANDROID) runCatching {
            @Suppress("DEPRECATION")
            vibrator(context)?.vibrate(VibrationEffect.createWaveform(tone?.pattern ?: SHORT, -1), SOUND)
        }
    }

    fun stop() { playing?.let { runCatching { it.release() } }; playing = null }

    @Suppress("DEPRECATION")
    private fun vibrator(context: Context): Vibrator? =
        if (Build.VERSION.SDK_INT >= 31) context.getSystemService(VibratorManager::class.java)?.defaultVibrator else context.getSystemService(Vibrator::class.java)
}
