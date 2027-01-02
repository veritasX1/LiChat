package io.github.veritasx1.lichat

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.util.Log
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.NOTES
import io.github.veritasx1.lichat.core.NOTES_TITLE
import io.github.veritasx1.lichat.core.News
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject
import java.io.File

/*
 * Instant messages without a push service (Olaf 09.10.: „wie bei einem echten Messenger“): a foreground service keeps
 * one waiting fetch open at our own server, like Signal without Google. Android demands a lasting notification for
 * that – it sits in its own silent channel „Verbindung“ that can be hidden (Michelle Z5 d). Started by the app, after a
 * restart of the phone (BootReceiver) and again by Android when the process was killed (START_STICKY, Z5 e).
 */

/** What the service and the screens share: the account and a counter that moves with every change. */
object Hub {
    @Volatile var account: Account? = null
        set(value) { value?.onChange = ::changed; field = value }   // uploads redraw their bubble (cf647f61)
    val changes = MutableStateFlow(0)
    val problem = MutableStateFlow<String?>(null)
    val connected = MutableStateFlow(false)
    /** Counts up whenever something „Nicht gesendet“ went out by itself. */
    val sentAgain = MutableStateFlow(0)
    /** The chat on screen right now – no notification for it (Messages does the same). */
    @Volatile var openChat: String? = null
    @Volatile var visible = false
    /** Back out of a backup: the page with my other devices. „Später“ puts it away until something is to be sent, or LiChat starts anew. */
    val devicesAsked = androidx.compose.runtime.mutableStateOf(true)
    var askDevices: Boolean get() = devicesAsked.value; set(value) { devicesAsked.value = value }
    /** Videos and files waiting above the input, by conversation (b29a8fec): as long as LiChat runs, for the right to read them ends with it. */
    val waiting = androidx.compose.runtime.mutableStateMapOf<String, List<io.github.veritasx1.lichat.ui.Waiting>>()
    /** „Sprachnachricht“ after a call nobody took: only LiChat itself may begin a recording, so it is never said in an intent – those come from any app. */
    @Volatile private var speak: Pair<String, Long>? = null
    fun speakTo(chat: String) { speak = chat to android.os.SystemClock.elapsedRealtime() }
    /** Once, and only right after; null: nobody asked for it. */
    fun toSpeak(chat: String?): String? { val asked = speak ?: return null; speak = null; return chat?.takeIf { it == asked.first && android.os.SystemClock.elapsedRealtime() - asked.second < 10_000 } }
    /** Something is recorded, sounds or listens right now: no update in the middle of it. */
    @Volatile var busy = false
    /** The voice message playing (its mid): it does not lapse meanwhile (f096). */
    @Volatile var playing: String? = null

    /** LiChat was opened or something is sent: a pause after an error ends now, not after up to a minute. */
    fun lookAgain() { if (!connected.value || (account?.crowded ?: 0) > 0) account?.standing?.invoke() }

    fun folder(context: Context) = File(context.filesDir, "konto")

    /** Is there an account, whether it can be opened or not? */
    fun there(context: Context) = File(folder(context), "account.json").exists()

    /** Null: there is none. One that is there and cannot be opened throws – it must never look like none.
     *  Service, screen and the receiver of the notifications may ask at once: one account for all. */
    @Synchronized fun open(context: Context, vault: KeyVault = KeyVault.Keystore): Account? {
        account?.let { return it }
        val folder = folder(context)
        if (!File(folder, "account.json").exists()) return null
        val key = vault.load(folder) ?: throw LiChatException("Der Schlüssel zu deinem Account fehlt")
        return Account(folder, key).also { account = it }
    }

    /** My own Mastodon account (3f187e40), beside the LiChat account and without it. A state of Compose: whatever is on the screen
     *  notices signing in and out by itself (dcf1f4f4 – the questions did not come until LiChat was started anew). */
    private val mastoNow = androidx.compose.runtime.mutableStateOf<io.github.veritasx1.lichat.core.Masto?>(null)
    var masto: io.github.veritasx1.lichat.core.Masto?
        get() = mastoNow.value
        set(value) { value?.onChange = ::changed; mastoNow.value = value }
    fun mastoFolder(context: Context): File = context.filesDir
    /** One that still has to be asked about (somebody else signed in) is not used yet: MastoFlow asks. */
    @Synchronized fun openMasto(context: Context, vault: KeyVault = KeyVault.Keystore): io.github.veritasx1.lichat.core.Masto? = masto
        ?: io.github.veritasx1.lichat.core.Masto.all(mastoFolder(context), vault).minByOrNull { it.since }?.takeIf { it.otherThanTyped == null }?.also { masto = it }

    fun changed() {
        changes.value = changes.value + 1
    }
}

object Settings {
    private fun prefs(context: Context) = context.getSharedPreferences("einstellungen", Context.MODE_PRIVATE)
    /** Sender and text in notifications – off by default, then only „Neue Nachricht“ (Michelle S4). */
    fun preview(context: Context) = prefs(context).getBoolean("vorschau", false)
    fun setPreview(context: Context, on: Boolean) { prefs(context).edit().putBoolean("vorschau", on).apply(); if (!on) Notifications.discreet(context) }
    fun explained(context: Context) = prefs(context).getBoolean("erklaert", false)
    fun setExplained(context: Context) = prefs(context).edit().putBoolean("erklaert", true).apply()

    /** 321eebee: the Meshtastic radio – "", Meshtastic.BLUETOOTH or its address in the house. */
    fun radio(context: Context) = prefs(context).getString("funkgeraet", "").orEmpty()
    fun setRadio(context: Context, where: String) = prefs(context).edit().putString("funkgeraet", where).apply()

    /** 04a000e4: the conversation that was open when the update began – „LiChat wurde aktualisiert“ leads back there. */
    fun keepPlace(context: Context, cid: String?) { prefs(context).edit().putString("vor_dem_update", cid).commit() }
    fun takePlace(context: Context): String? = prefs(context).getString("vor_dem_update", null).also { prefs(context).edit().remove("vor_dem_update").apply() }

    /** By which way „Rundruf“ calls: ton, morseton, funk, mesh or alle. */
    fun callWay(context: Context) = prefs(context).getString("rundrufweg", "ton").orEmpty()
    fun setCallWay(context: Context, way: String) = prefs(context).edit().putString("rundrufweg", way).apply()

    /** Notifications allowed – the app's switch and the channel „Nachrichten“ (Michelle 24e8f89c: say it when not). */
    fun notifying(context: Context): Boolean {
        val manager = context.getSystemService(NotificationManager::class.java)
        return manager.areNotificationsEnabled() &&
            (manager.getNotificationChannel(Toene.channel(context, Toene.general(context, false)))?.importance ?: NotificationManager.IMPORTANCE_DEFAULT) != NotificationManager.IMPORTANCE_NONE
    }

    /** The general tones, only on this phone (Toene.kt); null = LiChat's own standard. */
    fun tone(context: Context, group: Boolean) = prefs(context).getString(if (group) "gruppenton" else "nachrichtenton", null)
    fun setTone(context: Context, group: Boolean, id: String) = prefs(context).edit().putString(if (group) "gruppenton" else "nachrichtenton", id).apply()
    fun toneImportance(context: Context) = prefs(context).getInt("ton_wichtigkeit", NotificationManager.IMPORTANCE_HIGH)
    fun tonesBegun(context: Context) = prefs(context).contains("ton_wichtigkeit")
    fun beginTones(context: Context, id: String?, importance: Int) = prefs(context).edit().putInt("ton_wichtigkeit", importance)
        .apply { if (id != null) { putString("nachrichtenton", id); putString("gruppenton", id) } }.apply()

    /** App lock (99eea3f7, Olaf: can be switched on, off by default): unlocked with the phone's own screen lock. */
    fun lock(context: Context) = prefs(context).getBoolean("sperre", false)
    fun setLock(context: Context, on: Boolean) { prefs(context).edit().putBoolean("sperre", on).apply(); if (on) Notifications.discreet(context) }
    /** Seconds in the background before it locks again: 0, 60, 900 or 3600. */
    /** 8abf9eea: photos in high quality (4096 px) instead of 2048 px – on by default, like iOS Messages. */
    fun highQuality(context: Context) = prefs(context).getBoolean("fotos_hoch", true)
    fun setHighQuality(context: Context, on: Boolean) = prefs(context).edit().putBoolean("fotos_hoch", on).apply()
    /** 9f07ed48: look for updates on lisoftware.de by itself (release build only) – only after a yes. */
    fun updates(context: Context) = prefs(context).getBoolean("updates", false)
    /** 930e680d: nothing is looked for until the person has decided. */
    fun updatesAsked(context: Context) = prefs(context).contains("updates")
    fun setUpdates(context: Context, on: Boolean) { prefs(context).edit().putBoolean("updates", on).apply(); if (on) li.aktualisierung.LiUpdate.weiter() }
    /** 486923f5: previews too – off until somebody wants them. */
    fun previews(context: Context) = prefs(context).getBoolean("updates_vorschau", false)
    fun setPreviews(context: Context, on: Boolean) = prefs(context).edit().putBoolean("updates_vorschau", on).apply()
    /** Darstellung (e18e7a37), only on this phone: „auto“, „hell“ or „dunkel“, and the colour combination's id. */
    fun appearance(context: Context) = prefs(context).getString("erscheinungsbild", "auto") ?: "auto"
    fun setAppearance(context: Context, mode: String) {
        prefs(context).edit().putString("erscheinungsbild", mode).apply()
        // Android 12+: the start window and the system's dialogs follow too – for LiChat alone, the phone's setting stays
        if (Build.VERSION.SDK_INT >= 31) context.getSystemService(android.app.UiModeManager::class.java)?.setApplicationNightMode(
            when (mode) { "hell" -> android.app.UiModeManager.MODE_NIGHT_NO; "dunkel" -> android.app.UiModeManager.MODE_NIGHT_YES; else -> android.app.UiModeManager.MODE_NIGHT_AUTO })
    }
    fun colors(context: Context) = prefs(context).getString("farben", "blau") ?: "blau"
    fun setColors(context: Context, id: String) = prefs(context).edit().putString("farben", id).apply()
    fun lockAfter(context: Context) = prefs(context).getInt("sperre_nach", 0)
    fun setLockAfter(context: Context, seconds: Int) = prefs(context).edit().putInt("sperre_nach", seconds).apply()
    /** A lock needs a screen lock on the phone (PIN, pattern, password) – else there is nothing to unlock with. */
    fun lockPossible(context: Context) = context.getSystemService(android.app.KeyguardManager::class.java)?.isDeviceSecure == true

    /** Without this, Android stops the connection in Doze and messages come late (Michelle Z6: said honestly). */
    fun unrestricted(context: Context) =
        (context.getSystemService(Context.POWER_SERVICE) as PowerManager).isIgnoringBatteryOptimizations(context.packageName)
}

object Notifications {
    const val MESSAGES = "nachrichten"
    const val QUIET = "nachrichten-lautlos"     // f021: sent „lautlos“ – shown, without sound or vibration
    const val CONNECTION = "verbindung"
    const val SERVICE_ID = 1

    fun channels(context: Context) {
        AnrufDienst.channel(context)
        val manager = context.getSystemService(NotificationManager::class.java)
        Toene.begin(context)
        for (group in listOf(false, true)) Toene.channel(context, Toene.general(context, group))
        Toene.tidy(context)
        manager.createNotificationChannel(NotificationChannel(QUIET, "Lautlos gesendete Nachrichten", NotificationManager.IMPORTANCE_LOW).apply {
            description = "Nachrichten, die jemand ausdrücklich lautlos geschickt hat – ohne Ton und Vibration"
            setSound(null, null)
            enableVibration(false)
        })
        manager.createNotificationChannel(NotificationChannel(CONNECTION, "Verbindung", NotificationManager.IMPORTANCE_MIN).apply {
            description = "Zeigt, dass LiChat verbunden ist. Darf ausgeblendet werden."
            setSound(null, null)
            enableVibration(false)
            setShowBadge(false)
        })
    }

    /** „LiChat“ or „LiChat Test“ – the app's own name (Michelle: both said „LiChat ist verbunden“). */
    fun appName(context: Context) = context.applicationInfo.loadLabel(context.packageManager).toString()

    fun connection(context: Context, connected: Boolean): Notification =
        Notification.Builder(context, CONNECTION)
            .setSmallIcon(R.drawable.ic_stat_lichat)
            .setContentTitle(if (connected) "${appName(context)} ist verbunden" else "${appName(context)} verbindet …")
            .setOngoing(true)
            .setContentIntent(open(context, null))
            .build()

    /** The lines of each chat's notification since it was last read (MessagingStyle shows them like Messages). */
    private val lines = mutableMapOf<String, MutableList<Triple<String, String, Long>>>()
    /** How many are unread in each – [lines] keeps only the last few. The home screen adds them up at LiChat's symbol (b0a7914a). */
    private val counts = mutableMapOf<String, Int>()

    /** One notification per conversation (Olaf 2e35e6a3): sender (or group) as the title – no „LiChat“ twice – and gone
     *  as soon as the conversation is read here or on another of my devices. */
    fun message(context: Context, news: News, who: String = news.from, group: String? = null, net: String? = null, tone: String? = null) {          // [net]: not LiChat's own (a18c028c)
        val chat = news.chat ?: return
        val preview = Settings.preview(context) && !Settings.lock(context)     // locked app: notifications without content
        val shown = if (net != null) news.text else io.github.veritasx1.lichat.core.previewText(news.text)      // no signs, a spoiler stays covered (f009)
        val text = if (preview) (if (news.mention) "hat dich erwähnt: $shown" else shown) else if (news.mention) "Neue Erwähnung" else "Neue Nachricht"
        val list = synchronized(lines) { lines.getOrPut(chat) { mutableListOf() }.also { it.add(Triple(if (preview) who else "", text, System.currentTimeMillis())); while (it.size > 6) it.removeAt(0) }.toList() }
        val manager = context.getSystemService(NotificationManager::class.java)
        // begun anew: what still stands there says how many it were
        val before = synchronized(lines) { counts[chat] } ?: runCatching { manager.activeNotifications.find { it.tag == null && it.id == chat.hashCode() }?.notification?.number }.getOrNull() ?: 0
        val count = before + 1; synchronized(lines) { counts[chat] = count }
        val builder = Notification.Builder(context, if (news.silent && !news.mention) QUIET else Toene.channel(context, Toene.of(context, tone, group != null)))
            .setSmallIcon(R.drawable.ic_stat_lichat)
            .setAutoCancel(true)
            .setCategory(Notification.CATEGORY_MESSAGE)
            .setContentIntent(open(context, chat))
            .setNumber(count)
        if (net == null) MitteilungEmpfaenger.actions(context, chat, named = preview).forEach { builder.addAction(it) }
        if (Build.VERSION.SDK_INT >= 29) builder.setAllowSystemGeneratedContextualActions(false)
        if (net != null) builder.setSubText(net)          // on the lock screen and without the preview, too
        if (preview) {
            val style = Notification.MessagingStyle(android.app.Person.Builder().setName("Ich").build())
            if (group != null) { style.conversationTitle = group; style.isGroupConversation = true }
            list.forEach { (name, line, at) -> style.addMessage(line, at, android.app.Person.Builder().setName(name).build()) }
            builder.setStyle(style).setContentTitle(group ?: who).setContentText(text)
        } else {
            // Without preview only „Neue Nachricht“ (Michelle S4) – the title says nothing either.
            builder.setContentTitle(appName(context)).setContentText(if (count > 1) "$count neue Nachrichten" else text)
        }
        val built = builder.build(); synchronized(lines) { shownLast[chat] = built }
        manager.notify(chat.hashCode(), built)
    }

    /** From now on without names and words: what is shown already says no more than a new one would. Also what was there before LiChat began anew. */
    fun discreet(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java)
        for (there in runCatching { manager.activeNotifications }.getOrNull().orEmpty()) {
            val old = there.notification; val missed = there.tag == AnrufDienst.MISSED
            if (there.tag == "hinweis") { manager.cancel(there.tag, there.id); continue }
            if (there.tag == ASKING) { manager.notify(there.tag, there.id, askingNote(context, old.contentIntent, null)); continue }
            if (!missed && (there.tag != null || old.category != Notification.CATEGORY_MESSAGE)) continue
            val chat = synchronized(lines) { lines.keys.find { it.hashCode() == there.id } }; val count = maxOf(old.number, synchronized(lines) { lines[chat]?.size ?: 1 })
            val plain = Notification.Builder(context, old.channelId).setSmallIcon(R.drawable.ic_stat_lichat).setAutoCancel(true).setCategory(old.category).setContentIntent(old.contentIntent).setOnlyAlertOnce(true)
                .setWhen(old.`when`).setSubText(old.extras.getCharSequence(Notification.EXTRA_SUB_TEXT)).setContentTitle(appName(context))
                .setContentText(if (missed) old.extras.getCharSequence(Notification.EXTRA_TEXT) else if (count > 1) "$count neue Nachrichten" else "Neue Nachricht")
            if (!missed) plain.setNumber(count)
            if (missed) plain.setGroup(AnrufDienst.MISSED_ONES) else if (chat != null && Hub.account?.chats?.has(chat) == true) MitteilungEmpfaenger.actions(context, chat, named = false).forEach { plain.addAction(it) }
            if (Build.VERSION.SDK_INT >= 29) plain.setAllowSystemGeneratedContextualActions(false)
            val built = plain.build(); if (!missed && chat != null) synchronized(lines) { lines[chat]?.replaceAll { (_, _, at) -> Triple("", "Neue Nachricht", at) }; shownLast[chat] = built }
            manager.notify(there.tag, there.id, built)
        }
        AnrufDienst.discreet(context)
    }

    private val shownLast = mutableMapOf<String, Notification>()
    /** An empty answer: Android waits until the notification comes anew. */
    internal fun again(context: Context, chat: String) { synchronized(lines) { shownLast[chat] }?.let { it.flags = it.flags or Notification.FLAG_ONLY_ALERT_ONCE; context.getSystemService(NotificationManager::class.java).notify(chat.hashCode(), it) } }

    /** Just answered, until it goes by itself: the service sees the conversation read and would take it away too early. */
    private val answering = mutableMapOf<String, Notification>()

    /** Answered in the notification: taken away right then, Android would keep it standing until somebody wipes it off. So it comes once more, and
     *  goes a moment later – unless something new has arrived. */
    internal fun answered(context: Context, chat: String) {
        val old = synchronized(lines) { lines.remove(chat); counts.remove(chat); shownLast[chat]?.also { answering[chat] = it } } ?: return cancel(context, chat, failed = false)
        again(context, chat)
        Handler(Looper.getMainLooper()).postDelayed({
            if (synchronized(lines) { answering.remove(chat, old); shownLast[chat] === old }) cancel(context, chat, failed = false)
        }, 1_000)
    }

    /** The conversation was read (here or on another of my devices): its notification goes. */
    fun cancel(context: Context, chat: String, failed: Boolean = true) {
        if (synchronized(lines) { answering[chat].let { it != null && it === shownLast[chat] } }) return
        synchronized(lines) { lines.remove(chat); counts.remove(chat); shownLast.remove(chat) }
        context.getSystemService(NotificationManager::class.java).cancel(chat.hashCode())
        cancelHint(context, chat)
        if (failed) MitteilungEmpfaenger.cancelFailed(context, chat)
        AnrufDienst.cancelMissed(context, chat)
    }

    /** „Max sendet mit Tönen“ (d013c546): beside the messages of that conversation; it goes by itself when it would no longer be true. */
    fun hint(context: Context, chat: String, who: String, way: String, seconds: Double) {
        val preview = Settings.preview(context) && !Settings.lock(context)
        context.getSystemService(NotificationManager::class.java).notify("hinweis", chat.hashCode(), Notification.Builder(context, Toene.channel(context, Toene.general(context, false)))
            .setSmallIcon(R.drawable.ic_stat_lichat).setAutoCancel(true).setCategory(Notification.CATEGORY_MESSAGE).setContentIntent(open(context, chat))
            .setTimeoutAfter((seconds * 1000).toLong().coerceAtLeast(1000))
            .setContentTitle(if (preview) who else appName(context)).setContentText(io.github.veritasx1.lichat.ui.ansageText(if (preview) who else "Jemand", way)).build())
    }
    fun cancelHint(context: Context, chat: String) = context.getSystemService(NotificationManager::class.java).cancel("hinweis", chat.hashCode())

    private const val ASKING = "frage"
    private fun askingNote(context: Context, open: PendingIntent?, said: String?) = Notification.Builder(context, Toene.channel(context, Toene.general(context, false)))
        .setSmallIcon(R.drawable.ic_stat_lichat).setAutoCancel(true).setOnlyAlertOnce(true).setContentIntent(open).setContentTitle(appName(context))
        .setContentText(said ?: "Bitte ein Gespräch ansehen.").setStyle(Notification.BigTextStyle().bigText(said ?: "Bitte ein Gespräch ansehen.")).build()
    /** LiChat waits for a decision there (Warnung.kt). */
    fun asking(context: Context, chat: String, said: String) = context.getSystemService(NotificationManager::class.java).notify(ASKING, chat.hashCode(),
        askingNote(context, open(context, chat), said.takeIf { Settings.preview(context) && !Settings.lock(context) }))
    fun cancelAsking(context: Context, chat: String) = context.getSystemService(NotificationManager::class.java).cancel(ASKING, chat.hashCode())

    internal fun open(context: Context, chat: String?): PendingIntent =
        PendingIntent.getActivity(context, chat?.hashCode() ?: 0,
            Intent(context, MainActivity::class.java).putExtra("gespraech", chat).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
}

class LiChatService : Service() {
    @Volatile private var running = false
    @Volatile private var listening = false
    @Volatile private var heard: io.github.veritasx1.lichat.core.Masto? = null
    private fun reached() = if (Hub.account != null) Hub.connected.value else Hub.masto?.connected == true
    /** Wakes the pause after an error at once when a network comes (Michelle 79b25b24: 21,8 s after flight mode). */
    private val wake = Object()
    @Volatile private var networkCame = false
    private var connectedSince = 0L
    private var networkCallback: ConnectivityManager.NetworkCallback? = null

    companion object {
        const val WAIT_S = 50
        const val SEEN_PAUSE = 5_000L

        fun start(context: Context, vault: KeyVault = KeyVault.Keystore) {
            if (runCatching { Hub.open(context, vault) }.getOrNull() == null && Hub.openMasto(context, vault) == null) return
            context.startForegroundService(Intent(context, LiChatService::class.java))
        }

        /** The Mastodon account was signed out: without a LiChat account there is nothing left to wait for. */
        fun check(context: Context) { if (Hub.account == null && Hub.masto == null) context.stopService(Intent(context, LiChatService::class.java)) }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        Notifications.channels(this)
        val notification = Notifications.connection(this, reached())
        if (Build.VERSION.SDK_INT >= 34) startForeground(Notifications.SERVICE_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING)
        else startForeground(Notifications.SERVICE_ID, notification)
        if (!running) {
            running = true
            watchNetwork()
            Thread(::planned, "LiChat-Geplant").start()
            Thread(::updates, "LiChat-Update").start()
            Thread(::backups, "LiChat-Sicherung").start()
        }
        // Either account can come later than the service.
        if (!listening && runCatching { Hub.open(this) }.getOrNull() != null) { listening = true; Thread(::listen, "LiChat-Verbindung").start() }
        Hub.openMasto(this)?.takeIf { it !== heard }?.let { m -> heard = m; Thread({ m.listen({ !running || Hub.masto !== m }, { Hub.visible }) { news -> handleMasto(m, news) } }, "LiChat-Mastodon").start(); showMasto() }
        return START_STICKY
    }

    /** 9f07ed48: once an hour, and when a network comes, LiUpdate is asked; it looks every 6 h, fetches over Wi-Fi and says „LiChat … ist bereit“ once per version. */
    private fun updates() {
        while (running) {
            try { lookForUpdate(this, BuildConfig.UPDATE_QUELLE.isNotEmpty()) } catch (_: InterruptedException) { return }
        }
    }

    /** One look and the wait after it. Updates off: neither a look nor an ear for the network (3b320b05). */
    internal fun lookForUpdate(context: Context, there: Boolean, ms: Long = 3600_000) {
        val on = there && Settings.updates(context)
        if (on) runCatching { li.aktualisierung.LiUpdate.imHintergrund() }
        li.aktualisierung.LiUpdate.warten(ms, aufNetz = on)
    }

    /** f164: whether a backup is due, and whether none worked for too long. */
    private fun backups() {
        while (running) {
            Hub.account?.let { account -> runCatching { Sicherungen.look(this, account) } }
            try { Thread.sleep(60_000) } catch (_: InterruptedException) { return }
        }
    }

    /** 6c497e8d: a note to myself that I wanted to see again at this time. */
    private fun remind(account: Account, note: JSONObject) {
        if (Hub.visible && Hub.openChat == NOTES || !Settings.notifying(this)) return
        Notifications.message(this, News(NOTES, News.Kind.Text, from = account.username, text = io.github.veritasx1.lichat.core.describe(note), at = note.optLong("at")), NOTES_TITLE, tone = account.tone(NOTES))
    }

    /** f020: every 15 s whatever was planned and is due goes out („Später senden“) – beside the fetch, never holding it up. */
    private fun planned() {
        while (running) {
            Hub.account?.let { account -> 
                account.onReminder = { note -> remind(account, note) }
                if (runCatching { account.sendDue() }.getOrDefault(0) > 0) Hub.changed()
                if (runCatching { account.voicesOver(playing = Hub.playing) }.getOrDefault(emptySet()).isNotEmpty()) Hub.changed()       // f096
                if (runCatching { account.vanishing.due(playing = Hub.playing) }.getOrDefault(emptySet()).isNotEmpty() || account.vanishing.started) Hub.changed()       // f145
                if (Hub.connected.value && runCatching { account.resendNow() }.getOrDefault(0) > 0) { Hub.sentAgain.value++; Hub.changed() }
            }
            try { Thread.sleep(15_000) } catch (_: InterruptedException) { return }
        }
    }

    /** A new network (Wi-Fi ↔ mobile): end the waiting fetch at once – the next one goes over the new way. */
    private fun watchNetwork() {
        val manager = getSystemService(ConnectivityManager::class.java)
        var first = true
        networkCallback = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) {
                if (!first) Hub.masto?.interrupt()
                if (first) { first = false; return }
                // A new way out: end the waiting fetch on the old one, and end any pause – connect again right now.
                Hub.account?.server?.interrupt()
                synchronized(wake) { networkCame = true; wake.notifyAll() }
            }

            override fun onLost(network: Network) {
                Hub.masto?.interrupt()
                // The way is gone (flight mode): do not wait for the old connection's timeout.
                Hub.account?.server?.interrupt()
            }
        }.also { manager.registerDefaultNetworkCallback(it) }
    }

    private fun listen() {
        var pause = 2_000L
        while (running) {
            val account = Hub.open(this) ?: break
            // someone got through while this waits: go on at once
            account.standing = { synchronized(wake) { networkCame = true; wake.notifyAll() } }
            val waiting = Hub.connected.value
            if (account.signedOut.now) Hub.problem.value = io.github.veritasx1.lichat.core.SIGNED_OUT          // known from the last time
            try {
                Sicherungen.devices(this, account)
                Warnung.look(this, account)          // before the first fetch, and after every one
                // First without waiting: connected at once, and what was left lying goes out now – not after the
                // server's 50 s without news (Michelle 27.12.).
                val news = account.fetch(if (waiting) WAIT_S else 0) { handle(account, it) }
                account.signedOut.over()
                if (!Hub.connected.value) {
                    connectedSince = System.currentTimeMillis()
                    setConnected(true)
                    // What failed while the server was out of reach goes now – beside the fetch, never holding it up (72c8a716).
                    Thread({ if (runCatching { account.resendFailed() }.getOrDefault(0) > 0) Hub.changed() }, "LiChat-Nachsenden").start()
                }
                Hub.problem.value = null
                if (waiting) pause = 2_000L          // only now it is all right again: a server that takes no waiting fetch still answers the others
                if (news.isNotEmpty()) handle(account, news)
                // No room for one more that waits: connected all the same, only looking now and then – until LiChat is opened or something is sent.
                if (waiting && account.crowded > 0) synchronized(wake) { if (!networkCame) wake.wait(account.crowded * 1000L); networkCame = false }
            } catch (e: Exception) {
                // Whatever goes wrong here – a server restart, no network, a broken answer – the connection waits and
                // tries again; it never takes the app down (Michelle 09.10.: „wird wiederholt beendet“).
                setConnected(false)
                Hub.problem.value = account.signedOut.said(e)
                // The raw cause (address, port) only in the test build's log, never on the screen (8e7a493b).
                if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0) Log.w("LiChat", "Verbindung: ${(e as? LiChatException)?.detail ?: e}")
                synchronized(wake) {
                    // Someone looks at LiChat: never longer than 5 s; in the background up to a minute (battery).
                    // Signed out (81ffc9ff): the server counts every try as a wrong one, so only now and then – and when LiChat is opened or something is sent.
                    if (!networkCame) wake.wait(if (account.signedOut.now) io.github.veritasx1.lichat.core.SignedOut.PAUSE else if (Hub.visible) minOf(pause, SEEN_PAUSE) else pause)
                    if (networkCame) { networkCame = false; pause = 1_000L } else pause = minOf(pause * 2, 60_000L)
                }
            }
        }
    }

    /** Without a LiChat account the lasting notification says how it is with Mastodon. */
    private fun showMasto() = Thread({
        var last: Boolean? = null
        while (running && Hub.account == null && Hub.masto != null) {
            val now = reached()
            if (now != last) { last = now; getSystemService(NotificationManager::class.java).notify(Notifications.SERVICE_ID, Notifications.connection(this, now)) }
            try { Thread.sleep(2_000) } catch (_: InterruptedException) { return@Thread }
        }
    }, "LiChat-Anzeige").start()

    private fun handleMasto(m: io.github.veritasx1.lichat.core.Masto, news: List<News>) {
        for (cid in m.visible) if (m.unread(cid) == 0) Notifications.cancel(this, cid)
        for (item in news) {
            val cid = item.chat ?: continue
            if (item.kind != News.Kind.Text || Hub.visible && Hub.openChat == cid || m.quiet(cid) || !Settings.notifying(this)) continue
            val people = m.people(cid)
            // the name was chosen over there: never without the whole address
            val from = item.from.removePrefix("masto:"); val name = m.display(item.from)
            Notifications.message(this, item, if (name == from) from else "$name ($from)", if (people.size > 1) m.title(cid) else null, net = io.github.veritasx1.lichat.ui.OPEN_LINE, tone = m.tone(cid))
        }
    }

    private fun setConnected(on: Boolean) {
        if (Hub.connected.value == on) return
        Hub.connected.value = on
        getSystemService(NotificationManager::class.java).notify(Notifications.SERVICE_ID, Notifications.connection(this, on))
    }

    private fun handle(account: Account, news: List<News>) {
        Hub.changed()
        // Read on another of my devices (its read marker came through my devices' group): the notification goes here too.
        if (news.any { it.kind == News.Kind.Settings || it.kind == News.Kind.Synced })
            for (c in account.visibleChats()) if (account.unread(c) == 0) Notifications.cancel(this, c)
        val debuggable = applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0
        val read = readAlready(account, news).toMutableMap()
        for (item in news) {
            if (item.kind == News.Kind.Hint && item.chat != null) {
                val now = account.hints.now(item.chat)          // begun and over may have come together
                if (now == null) Notifications.cancelHint(this, item.chat)
                else if (!item.silent && account.soundOn && !(Hub.visible && Hub.openChat == item.chat) && Settings.notifying(this)) Notifications.hint(this, item.chat, account.display(now.from), now.way, now.rest)
            }
            if (item.kind == News.Kind.CameBack) Sicherungen.otherCameBack(this)
            if (item.kind == News.Kind.Call && item.chat != null) {          // 1ce3a760
                if (item.text == "verpasst") { if (!item.silent) AnrufDienst.missed(this, item.chat, account.display(item.from), item.attachment?.optBoolean("bild") == true) } else Telefon.heard(this, account, item)
            }
            if (item.kind != News.Kind.Text || item.from == account.username) continue
            if (item.chat != null && read.merge(item.chat, -1, Int::plus)!! >= 0) continue          // neither banner nor tone
            if (Hub.visible && Hub.openChat == item.chat) continue
            if (item.chat != null && account.quiet(item.chat) && !item.mention) continue   // muted or archived – but a mention comes through (d54175ed)
            val shown = Settings.notifying(this)
            // the name was chosen over there: never without the whole address
            if (shown && account.fedi.isFedi(item.chat)) Notifications.message(this, item, "${account.title(item.chat!!)} (${account.display(item.chat)})", net = io.github.veritasx1.lichat.ui.OPEN_LINE, tone = account.tone(item.chat))
            else if (shown) Notifications.message(this, item, account.display(item.from),
                item.chat?.let { c -> if (account.others(c).size > 1 || account.chat(c).optString("title").isNotEmpty()) account.title(c) else null }, tone = item.chat?.let { account.tone(it) })
            if (debuggable) {
                // Michelle Z5 a: one line per message, without content and names – only to measure the way. When Android
                // does not let LiChat notify, it says so instead of a time (24e8f89c).
                Log.i("LiChatZ5", "hash=${(item.chat + item.at + item.text.length).hashCode().toUInt().toString(16)} " +
                    "server_ms=${(item.received * 1000).toLong()} " + (if (shown) "gezeigt_ms=${System.currentTimeMillis()}" else "gezeigt=nein") +
                    " verbunden_seit=$connectedSince")
            }
        }
    }

    override fun onDestroy() {
        running = false
        networkCallback?.let { getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(it) }
        Hub.account?.server?.interrupt()
        Hub.masto?.interrupt()
        Hub.connected.value = false
        super.onDestroy()
    }
}

/** After a restart of the phone (and after an update of the app) the connection comes back by itself. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED || intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) {
            runCatching { LiChatService.start(context) }
            // 9f07ed48: „LiChat wurde aktualisiert“ after our own update
            if (intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) runCatching {
                li.aktualisierung.LiUpdate.nachAktualisierung(context, Notifications.appName(context), R.drawable.ic_stat_lichat,
                    Intent(context, MainActivity::class.java).apply { Settings.takePlace(context)?.let { putExtra("gespraech", it) } })
            }
        }
    }
}

/** 8db81f59: how many of the first messages of each conversation came in together with the word that I read them on another device – the twin of
 *  read_already in app.py. */
internal fun readAlready(account: Account, news: List<News>): Map<String, Int> =
    news.filter { it.kind == News.Kind.Text && it.chat != null && it.from != account.username }.groupingBy { it.chat!! }.eachCount()
        .mapValues { (cid, came) -> if (account.chats.optJSONObject(cid)?.optString("gelesen_mid").isNullOrEmpty()) 0 else came - account.unread(cid) }
