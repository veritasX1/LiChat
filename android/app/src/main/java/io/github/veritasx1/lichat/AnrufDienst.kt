package io.github.veritasx1.lichat

import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Person
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.Build
import android.os.Bundle
import android.os.IBinder
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import io.github.veritasx1.lichat.core.Hinweise
import io.github.veritasx1.lichat.ui.AnrufBild

/** Rings, and while we talk it keeps the microphone open when LiChat is not on the screen (Android allows that only to such a service). */
class AnrufDienst : Service() {
    companion object {
        const val CALLS = "anrufe"
        private const val RINGS = 7401
        private const val TALKS = 7402
        internal const val MISSED = "anruf-verpasst"
        internal const val MISSED_ONES = "verpasst"

        fun channel(context: Context) = context.getSystemService(NotificationManager::class.java).createNotificationChannel(NotificationChannel(CALLS, "Anrufe", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "Klingelt, wenn dich jemand in LiChat anruft"
            setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE), AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
            enableVibration(true); vibrationPattern = longArrayOf(0, 1000, 1000, 1000, 1000); setShowBadge(false)
        })

        /** Who calls: on the lock screen only with „Absender und Text zeigen“, and never with the app lock on. */
        fun named(context: Context) = Settings.preview(context) && !Settings.lock(context)

        /** The same for the call's own page, from the first ring to the last word: the unlocked phone shows it, too – with the app lock only for a
         *  call of my own, which began in the unlocked app. */
        internal fun named(context: Context, guarded: Boolean, mine: Boolean) = named(context) || !guarded && (mine || !Settings.lock(context))

        private fun open(context: Context, action: String? = null) = PendingIntent.getActivity(context, action.hashCode(), Intent(context, AnrufActivity::class.java).setAction(action).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        private fun tell(context: Context, action: String) = PendingIntent.getService(context, action.hashCode(), Intent(context, AnrufDienst::class.java).setAction(action), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

        internal fun ringing(context: Context, call: Anruf): Notification {
            val name = if (named(context)) call.name else "Anruf in ${Notifications.appName(context)}"
            val b = Notification.Builder(context, CALLS).setGroup("anruf").setSmallIcon(R.drawable.ic_stat_lichat).setCategory(Notification.CATEGORY_CALL).setOngoing(true).setShowWhen(false)
                .setContentTitle(name).setContentText(if (call.video) "Videoanruf" else "Sprachanruf").setContentIntent(open(context)).setFullScreenIntent(open(context), true).setVisibility(Notification.VISIBILITY_PUBLIC)
            val no = tell(context, "ablehnen"); val yes = open(context, "annehmen")          // from here without the camera: that one is only switched on where one sees it
            if (Build.VERSION.SDK_INT >= 31) b.setStyle(Notification.CallStyle.forIncomingCall(Person.Builder().setName(name).setImportant(true).build(), no, yes))
            else b.addAction(Notification.Action.Builder(null, "Ablehnen", no).build()).addAction(Notification.Action.Builder(null, if (call.video) "Nur Ton" else "Annehmen", yes).build())
            return b.build().apply { flags = flags or Notification.FLAG_INSISTENT }          // rings on until somebody does something
        }

        internal fun talking(context: Context, call: Anruf): Notification {
            val name = if (named(context)) call.name else "Anruf in ${Notifications.appName(context)}"; val end = tell(context, "auflegen")
            val b = Notification.Builder(context, Notifications.CONNECTION).setGroup("anruf").setSmallIcon(R.drawable.ic_stat_lichat).setCategory(Notification.CATEGORY_CALL).setOngoing(true)
                .setContentTitle(name).setContentText(call.said.ifEmpty { if (call.video) "Videoanruf" else "Sprachanruf" }).setContentIntent(open(context))
            if (call.since > 0) b.setUsesChronometer(true).setWhen(System.currentTimeMillis() - (android.os.SystemClock.elapsedRealtime() - call.since)).setShowWhen(true)
            if (Build.VERSION.SDK_INT >= 31) b.setStyle(Notification.CallStyle.forOngoingCall(Person.Builder().setName(name).setImportant(true).build(), end))
            else b.addAction(Notification.Action.Builder(null, "Auflegen", end).build())
            return b.build()
        }

        /** „Verpasster Anruf“ beside the messages of that conversation; reading it takes both away. */
        fun missed(context: Context, cid: String, name: String, video: Boolean = false) {
            if (!Settings.notifying(context) || Hub.visible && Hub.openChat == cid) return
            context.getSystemService(NotificationManager::class.java).notify(MISSED, cid.hashCode(), Notification.Builder(context, Toene.channel(context, Toene.general(context, false))).setGroup(MISSED_ONES).setSmallIcon(R.drawable.ic_stat_lichat)
                .setAutoCancel(true).setCategory(if (Build.VERSION.SDK_INT >= 31) Notification.CATEGORY_MISSED_CALL else Notification.CATEGORY_CALL)
                .setContentTitle(if (named(context)) name else Notifications.appName(context)).setContentText(if (video) "Verpasster Videoanruf" else "Verpasster Anruf")
                .setContentIntent(PendingIntent.getActivity(context, cid.hashCode(), Intent(context, MainActivity::class.java).putExtra("gespraech", cid).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)).build())
        }
        fun cancelMissed(context: Context, cid: String) = context.getSystemService(NotificationManager::class.java).cancel(MISSED, cid.hashCode())

        /** Names are not to be shown any more: the one of a running call, too. */
        fun discreet(context: Context) { val call = Telefon.now ?: return; if (shown == "spricht") context.getSystemService(NotificationManager::class.java).notify(TALKS, talking(context, call)) }

        /** No call is running in this process: what a former one left rings on forever otherwise. */
        fun quiet(context: Context) = context.getSystemService(NotificationManager::class.java).run { cancel(RINGS); cancel(TALKS) }

        private var shown = ""
        /** On the main thread, with every change of the call. */
        fun follow(context: Context, call: Anruf?) {
            val manager = context.getSystemService(NotificationManager::class.java)
            val state = if (call == null || call.phase == "vorbei") "" else if (call.phase == "klingelt") "klingelt" else "spricht"
            val changed = state != shown; shown = state
            if (state != "klingelt") manager.cancel(RINGS)
            if (state == "klingelt" && changed) runCatching { channel(context); manager.notify(RINGS, ringing(context, call!!)) }
            if (state == "spricht") runCatching { if (changed) context.startForegroundService(Intent(context, AnrufDienst::class.java)) else manager.notify(TALKS, talking(context, call!!)) }
                .onFailure { android.util.Log.w("LiChat", "Anrufdienst: ${it.javaClass.simpleName}") }
            if (state.isEmpty() && changed) context.stopService(Intent(context, AnrufDienst::class.java))
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {          // from a button of the notification
            "ablehnen" -> { if (Telefon.now == null) quiet(this); Telefon.decline(); if (shown != "spricht") stopSelf(); return START_NOT_STICKY }
            "auflegen" -> { if (Telefon.now == null) { quiet(this); stopSelf() }; Telefon.hangUp(); return START_NOT_STICKY }
        }
        val call = Telefon.now ?: Anruf("", "", "", true, "vorbei")
        Notifications.channels(this)
        if (Build.VERSION.SDK_INT >= 30) startForeground(TALKS, talking(this, call), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE) else startForeground(TALKS, talking(this, call))
        if (call.phase == "vorbei") stopSelf()
        return START_NOT_STICKY
    }
}

/** The call by itself, also above the lock screen: nothing else of LiChat can be reached from here while it is locked. */
class AnrufActivity : ComponentActivity() {
    companion object {
        fun show(context: Context, cid: String? = null, video: Boolean = false) = context.startActivity(Intent(context, AnrufActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK).apply { if (cid != null) setAction("anrufen").putExtra("wen", cid).putExtra("bild", video) })
    }

    private val NO_EYE = "Damit man dich sieht, braucht LiChat die Kamera. Du kannst sie in den Android-Einstellungen erlauben."
    private val problem = mutableStateOf<String?>(null)
    private var wanted: ((Boolean) -> Unit)? = null
    private val microphone = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { _ ->
        val go = wanted; wanted = null
        if (may(android.Manifest.permission.RECORD_AUDIO)) go?.invoke(may(android.Manifest.permission.CAMERA)) else { problem.value = "Zum Telefonieren braucht LiChat das Mikrofon. Du kannst es in den Android-Einstellungen erlauben."; if (Telefon.now == null) wait = true }
    }
    /** The reason is on the screen, though there is no call. */
    private var wait by mutableStateOf(false)

    private fun may(what: String) = checkSelfPermission(what) == android.content.pm.PackageManager.PERMISSION_GRANTED

    /** [go] learns whether the camera is allowed – asked for only with [video]. */
    private fun allowed(video: Boolean, go: (Boolean) -> Unit) {
        problem.value = null
        val missing = listOfNotNull(android.Manifest.permission.RECORD_AUDIO, android.Manifest.permission.CAMERA.takeIf { video }).filter { !may(it) }
        if (missing.isEmpty()) go(true) else { wanted = go; microphone.launch(missing.toTypedArray()) }
    }

    /** What I say would go to devices I have not looked at: that page comes first. */
    private fun devicesFirst(why: String): Boolean {
        if (Hub.account?.own?.returning != true) return false
        problem.value = why; Hub.askDevices = true
        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP))
        return true
    }
    private fun accept(video: Boolean) = if (devicesFirst("Zum Annehmen sieh erst deine Geräte durch.")) Unit else allowed(video) { eye -> Telefon.accept(video && eye); if (video && !eye) problem.value = NO_EYE }
    private fun camera(on: Boolean) { if (!on) Telefon.camera(false) else allowed(true) { eye -> if (eye) Telefon.camera(true) else problem.value = NO_EYE } }

    /** The camera is on only while one looks at the call. */
    override fun onStart() { super.onStart(); Telefon.seen(true) }
    override fun onStop() { Telefon.seen(false); super.onStop() }

    private var expecting by mutableStateOf(false)
    private fun take(intent: Intent?) {
        val action = intent?.action; val cid = intent?.getStringExtra("wen"); val video = intent?.getBooleanExtra("bild", false) == true
        setIntent(Intent(this, AnrufActivity::class.java))          // turned or brought back: not once more
        // 930e680d: the notification has no room for what others learn; until a choice is made the page says it, and it goes on ringing
        if (action == "annehmen" && Hinweise.calls(this) == "direkt") accept(false)
        if (action == "anrufen" && cid != null) { if (devicesFirst(io.github.veritasx1.lichat.core.CONFIRM_FIRST)) return finish()
            val account = Hub.account ?: return; expecting = true; told { allowed(video) { eye -> if (video && !eye) { problem.value = NO_EYE; if (Telefon.now == null) wait = true } else Telefon.call(this, account, cid, video) } } }
    }

    private var asking by mutableStateOf<(() -> Unit)?>(null)
    /** A call was taken without a choice; asked once it is over. */
    private var later by mutableStateOf(false)
    /** What the other side learns, before the first call of one's own. */
    private fun told(go: () -> Unit) { if (Hinweise.calls(this) == "direkt") go() else asking = go }

    private fun toChat(cid: String, speak: Boolean = false) {
        if (speak) Hub.speakTo(cid)
        startActivity(Intent(this, MainActivity::class.java).putExtra("gespraech", cid).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP))
    }

    @Suppress("DEPRECATION")
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(androidx.activity.SystemBarStyle.dark(0), androidx.activity.SystemBarStyle.dark(0))
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        else window.addFlags(android.view.WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or android.view.WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON)
        if (Settings.lock(this) && Build.VERSION.SDK_INT >= 33) setRecentsScreenshotEnabled(false)
        take(intent); guard()
        setContent {
            val call = Telefon.now
            LaunchedEffect(call?.phase) { if (call?.phase == "spricht" && Hinweise.calls(this@AnrufActivity) == null) later = true }
            LaunchedEffect(call == null, expecting, wait, later) { if (call != null) expecting = false else if (!expecting && !wait && !later) finishAndRemoveTask() }
            val pictures = call != null && (call.camera || call.theirs) && call.phase !in listOf("klingelt", "vorbei")
            LaunchedEffect(pictures) { val on = android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON; if (pictures) window.addFlags(on) else window.clearFlags(on) }
            val named = call == null || AnrufDienst.named(this, guarded, call.out)
            val picture = remember(call?.cid, named) { if (named) call?.let { c -> Hub.account?.let { a -> a.phone.partner(c.cid)?.let(a::picture) } } else null }
            AnrufBild(call, named, picture, problem.value, chat = !guarded && !Settings.lock(this),
                onAccept = ::accept, onDecline = { Telefon.decline() }, onHangUp = { if (call == null) { expecting = false; wait = false; finishAndRemoveTask() } else Telefon.hangUp() },
                onMute = Telefon::mute, onOutlet = Telefon::outlet, onCamera = ::camera, onTurn = Telefon::turn, chosen = Hinweise.calls(this) != null,
                onWrite = { call?.let { c -> if (c.phase == "klingelt") Telefon.decline() else Telefon.away(); toChat(c.cid) } },
                onSpeak = { call?.let { c -> Telefon.away(); toChat(c.cid, speak = true) } })
            if (asking != null || later && (call == null || call.phase == "vorbei")) {
                val dark = when (Settings.appearance(this)) { "hell" -> false; "dunkel" -> true; else -> androidx.compose.foundation.isSystemInDarkTheme() }
                androidx.compose.runtime.CompositionLocalProvider(io.github.veritasx1.lichat.ui.LocalPalette provides remember(dark) { io.github.veritasx1.lichat.ui.paletteFor(this, Settings.colors(this), dark) }) {
                    val go = asking
                    if (go != null) io.github.veritasx1.lichat.ui.AnrufFrage(Hinweise.calls(this) == "aus", { asking = null; expecting = false; wait = false }) { asking = null; Hinweise.setCalls(this, "direkt"); go() }
                    else io.github.veritasx1.lichat.ui.AnrufKuenftig({ later = false }) { how -> Hinweise.setCalls(this, how); later = false } }
            }
        }
    }

    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); take(intent) }
    /** Locked or unlocked while the call is on the screen. */
    private var guarded by mutableStateOf(true)
    private fun guard() { guarded = getSystemService(KeyguardManager::class.java)?.isKeyguardLocked == true }
    override fun onResume() { super.onResume(); guard() }
    override fun onPause() { super.onPause(); guard() }
    override fun onWindowFocusChanged(hasFocus: Boolean) { super.onWindowFocusChanged(hasFocus); guard() }
}
