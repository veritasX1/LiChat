package io.github.veritasx1.lichat

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings as AndroidSettings
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.ui.graphics.toArgb
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.ui.draw.blur
import androidx.compose.ui.unit.dp
import androidx.core.view.WindowCompat
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.deleteForGood
import io.github.veritasx1.lichat.core.endPoll
import io.github.veritasx1.lichat.core.sendPoll
import io.github.veritasx1.lichat.core.vote
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.Pictures
import io.github.veritasx1.lichat.core.NOT_WITH_THEM
import io.github.veritasx1.lichat.core.UNREACHABLE
import li.material.liBlattFlaeche
import io.github.veritasx1.lichat.ui.AttachmentActions
import io.github.veritasx1.lichat.ui.AttachmentSheet
import io.github.veritasx1.lichat.ui.ChatList
import io.github.veritasx1.lichat.ui.PhotoViewer
import io.github.veritasx1.lichat.ui.ChatScreen
import io.github.veritasx1.lichat.ui.Details
import io.github.veritasx1.lichat.ui.Explain
import io.github.veritasx1.lichat.ui.GroupActions
import io.github.veritasx1.lichat.ui.LocalPalette
import io.github.veritasx1.lichat.ui.NewMessage
import io.github.veritasx1.lichat.ui.SettingsScreen
import io.github.veritasx1.lichat.ui.UPDATE_SUCHT
import io.github.veritasx1.lichat.ui.SetupScreen
import java.util.concurrent.Executor
import java.util.concurrent.Executors
import kotlinx.coroutines.launch
import org.json.JSONObject

/** Everything the screens send to the server runs here, one after the other (the service's loop only receives). */
private val worker = Executors.newSingleThreadExecutor()
private val main = Handler(Looper.getMainLooper())

/** What went wrong, for the person – never a system text (52726d8e: „Failed to allocate a 67000032 byte allocation …“).
 *  The raw cause only in the log, without content. */
fun plainly(e: Throwable): String {
    if (e !is LiChatException) android.util.Log.w("LiChat", "Unerwartet: ${e.javaClass.name} in ${e.stackTrace.firstOrNull { "lichat" in it.className }}")
    return io.github.veritasx1.lichat.core.saidOf(e)
}

fun <T> work(job: () -> T, done: (T?, String?) -> Unit) = worker.execute {
    val result = runCatching(job)
    val error = result.exceptionOrNull()?.let(::plainly)
    main.post { done(result.getOrNull(), error) }
}

/** A switch that is the server's: without a connection it stays where it is, and that is said (the same words as Ubuntu). */
internal fun unchanged(error: String?) = if (error in UNREACHABLE) "Keine Verbindung zum Server. Es bleibt, wie es war." else error

/** Attachments go up here, one after the other – beside the texts: a photo going up never holds up a message (Olaf 10.10.). */
private val uploader = Executors.newSingleThreadExecutor()

fun <T> uploadWork(job: () -> T, done: (T?, String?) -> Unit) = uploader.execute {
    val result = runCatching(job)
    val error = result.exceptionOrNull()?.let(::plainly)
    main.post { done(result.getOrNull(), error) }
}

/** 2801e61c: what one sends is on the disk and in the conversation before it waits behind another one – LiChat may be ended any moment.
 *  Laying down needs no network. Attachments on their own thread: making a photo ready holds up no text. */
private val layer = Executors.newSingleThreadExecutor()
private val uploadLayer = Executors.newSingleThreadExecutor()

/** Only looks something up, without the network: never behind a message that is still going out. */
internal fun <T> lookWork(job: () -> T, done: (T?) -> Unit) = layer.execute { val found = runCatching(job).getOrNull(); main.post { done(found) } }

private fun <T : Any> laid(by: Executor, then: Executor, lay: () -> T?, send: (T) -> Unit, done: (Unit?, String?) -> Unit) = by.execute {
    val kept = runCatching(lay)
    val message = kept.getOrNull()
    if (message == null) main.post { done(null, kept.exceptionOrNull()?.let(::plainly)) }
    else then.execute {
        val error = runCatching { send(message) }.exceptionOrNull()?.let(::plainly)
        main.post { done(if (error == null) Unit else null, error) }
    }
}

/** [lay] keeps the message (defer = true), then it goes out in its turn among the texts. */
internal fun sendWork(acc: Account, cid: String, lay: () -> JSONObject?, done: (Unit?, String?) -> Unit) = sendWork(acc, { cid }, lay, done)

/** [cid]: found out beside the screen, it may wait for the lock. */
internal fun sendWork(acc: Account, cid: () -> String, lay: () -> JSONObject?, done: (Unit?, String?) -> Unit) = laid(layer, worker, lay, { acc.sendQueued(cid(), it) }, done)

/** 4332da11: a message taken back, corrected or reacted to – kept here first, then the others hear of it. */
internal fun amendWork(acc: Account, cid: String, lay: () -> Unit, done: (Unit?, String?) -> Unit) = laid(layer, worker, { lay().also { acc.onChange() } }, { acc.amend(cid) }, done)

/** The same for an attachment, in its turn among the uploads. */
internal fun sendUpload(acc: Account, cid: String, lay: () -> JSONObject?, done: (Unit?, String?) -> Unit) =
    laid(uploadLayer, uploader, { lay()?.also { acc.onChange() } }, { acc.sendQueued(cid, it) }, done)

/** What is large goes beside: a video of an hour holds up no photo and no voice message (a7f06566). */
private val largeUploader = Executors.newSingleThreadExecutor()

fun <T> largeWork(job: () -> T, done: (T?, String?) -> Unit) = largeUploader.execute {
    val result = runCatching(job)
    val error = result.exceptionOrNull()?.let(::plainly)
    main.post { done(result.getOrNull(), error) }
}
private fun isLarge(message: JSONObject?) = (message?.optJSONObject("anhang")?.optLong("groesse") ?: 0) > io.github.veritasx1.lichat.core.LARGE

/** Draft photos to disk (f0-04), in the order they changed – beside texts and uploads. */
private val drafter = Executors.newSingleThreadExecutor()

/** Long waits (a new device to link, up to 10 minutes) on their own thread – sending must not wait behind them. */
private val waiter = Executors.newCachedThreadPool()

fun <T> waitWork(job: () -> T, done: (T?, String?) -> Unit) = waiter.execute {
    val result = runCatching(job)
    val error = result.exceptionOrNull()?.let(::plainly)
    main.post { done(result.getOrNull(), error) }
}

sealed class Page {
    data object List : Page()
    /** [from]: the group whose list of people led here; back goes there. */
    data class Chat(val cid: String, val from: String? = null) : Page()
    /** To one person I have no conversation with yet, out of the group [from] (b8779b32). [quote]: privately to this message there, as JSON (cc59e60b). */
    data class Write(val user: String, val from: String, val quote: String? = null) : Page()
    data object New : Page()
    /** Somebody on Mastodon, from „Neue Nachricht“ (3f187e40). */
    data object NewMasto : Page()
    data class Info(val cid: String, val from: String? = null) : Page()
    data object Settings : Page()
    data object Look : Page()
    /** „Was andere sehen“ (930e680d). */
    data object Seen : Page()
    data object Requests : Page()
    data object Backup : Page()
    /** The tones: of one conversation, or the general one for people or groups (c7726964). */
    data class Tone(val cid: String?, val group: Boolean = false, val from: String? = null) : Page()
    /** My link into a group (34cf8ab6). */
    data class Link(val cid: String) : Page()
}

/** The tones, for one conversation or in general. */
@Composable
private fun TonePage(page: Page.Tone, account: Account?, masto: io.github.veritasx1.lichat.core.Masto?, version: Int, onOwn: (String, String?) -> Unit, onBack: () -> Unit) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val cid = page.cid
    if (cid == null) {
        var chosen by remember { mutableStateOf(Toene.general(context, page.group)) }
        io.github.veritasx1.lichat.ui.ToneScreen(if (page.group) "Gruppenton" else "Nachrichtenton", "Einstellungen", chosen, null, onBack = onBack, onChoose = { id ->
            if (id != null) { chosen = id; Settings.setTone(context, page.group, id); Toene.channel(context, id); Toene.tidy(context) }
        })
        return
    }
    val there = masto?.takeIf { io.github.veritasx1.lichat.core.isMastoId(cid) }
    var chosen by remember(version) { mutableStateOf((if (there != null) there.tone(cid) else account?.tone(cid))?.takeIf { Toene.of(context, it, page.group) == it }) }
    io.github.veritasx1.lichat.ui.ToneScreen("Mitteilungston", "Info", chosen, Toene.general(context, page.group), onBack = onBack, onChoose = { id -> chosen = id; onOwn(cid, id) })
}

/** Asks for the phone's screen lock first (MainActivity.confirm). */
private fun sure(context: android.content.Context, title: String, then: () -> Unit) { (context as? MainActivity)?.confirm(title, then) ?: then() }

/** The app lock's state (99eea3f7): locked at a cold start and after the chosen time in the background. */
object AppLock {
    val locked = mutableStateOf(false)
    private var stoppedAt = -1L
    /** The system's PIN screen is an activity of its own: coming back from it must not lock again. */
    @Volatile var prompting = false

    fun started(context: android.content.Context) {
        if (!Settings.lock(context)) { locked.value = false; return }
        if (prompting) return
        val away = if (stoppedAt < 0) Long.MAX_VALUE else (android.os.SystemClock.elapsedRealtime() - stoppedAt) / 1000
        if (away >= Settings.lockAfter(context)) locked.value = true
    }

    fun stopped() { stoppedAt = android.os.SystemClock.elapsedRealtime() }
}

class MainActivity : ComponentActivity() {
    private val opened = mutableStateOf<String?>(null)
    /** Nobody answered the call: „Sprachnachricht“ begins one in this conversation (f190). */
    private val speakAsked = mutableStateOf<String?>(null)
    /** Links and shares that arrive – also while LiChat is already open (Michelle: onNewIntent was ignored). */
    private val incoming = mutableStateOf<Intent?>(null)

    /** The app overview shows no content while the lock is on (Android 13+: without blocking screenshots; before: FLAG_SECURE). */
    fun applyOverview() {
        val on = Settings.lock(this)
        if (Build.VERSION.SDK_INT >= 33) setRecentsScreenshotEnabled(!on)
        else if (on) window.addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE)
        else window.clearFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE)
    }

    /** Unlock with the phone's own screen lock – fingerprint/face where set up, else PIN, pattern or password. No own password. */
    fun unlock() = confirm("LiChat entsperren") { AppLock.locked.value = false }

    /** What happens once the person has shown that it is them. */
    private var whenSure: (() -> Unit)? = null

    /** The phone's own screen lock once more (36bfb0da). Without a screen lock there is nothing to
     *  ask with: it goes on. Broken off: nothing happens. */
    fun confirm(title: String, then: () -> Unit) {
        if (AppLock.prompting) return
        AppLock.prompting = true; whenSure = then
        // Never crash here – a crash at every start shut Olaf out (20:16, missing USE_BIOMETRIC): fall back to the system's
        // PIN screen, and without any screen lock there is nothing to protect with, so it opens.
        try { prompt(title) } catch (e: Exception) {
            android.util.Log.w("LiChat", "Entsperren per BiometricPrompt nicht möglich: $e")
            try { keyguard(title) } catch (e2: Exception) { answered(true) }
        }
    }

    private fun answered(sure: Boolean) { AppLock.prompting = false; val then = whenSure; whenSure = null; if (sure) then?.invoke() }

    @Suppress("DEPRECATION")
    private fun keyguard(title: String) {
        val intent = getSystemService(android.app.KeyguardManager::class.java)?.takeIf { it.isDeviceSecure }?.createConfirmDeviceCredentialIntent(title, null)
        if (intent == null) answered(true) else startActivityForResult(intent, UNLOCK)
    }

    @Suppress("DEPRECATION")
    private fun prompt(title: String) {
        if (Build.VERSION.SDK_INT >= 29 && Settings.lockPossible(this)) {
            val builder = android.hardware.biometrics.BiometricPrompt.Builder(this).setTitle(title)
            if (Build.VERSION.SDK_INT >= 30) builder.setAllowedAuthenticators(
                android.hardware.biometrics.BiometricManager.Authenticators.BIOMETRIC_WEAK or android.hardware.biometrics.BiometricManager.Authenticators.DEVICE_CREDENTIAL)
            else builder.setDeviceCredentialAllowed(true)
            builder.build().authenticate(android.os.CancellationSignal(), mainExecutor, object : android.hardware.biometrics.BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: android.hardware.biometrics.BiometricPrompt.AuthenticationResult) = answered(true)
                override fun onAuthenticationError(errorCode: Int, errString: CharSequence?) = answered(false)
            })
        } else keyguard(title)
    }

    @Deprecated("only for Android 8–9")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == UNLOCK) answered(resultCode == RESULT_OK)
    }

    override fun onStart() {
        super.onStart()
        AppLock.started(this)
        applyOverview()
    }

    override fun onStop() {
        AppLock.stopped()
        super.onStop()
    }

    companion object { const val UNLOCK = 41 }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        Notifications.channels(this)
        // Plain copies handed to other apps (a video, a PDF) live only until the next start.
        java.io.File(cacheDir, "geoeffnet").deleteRecursively()
        if (savedInstanceState == null) ClipMaker.sweep(this)
        // a share is taken once: after a rotation or when Android brings the app back it is not asked again
        if (savedInstanceState != null && intent.component?.className?.endsWith(Geteilt.WAY) == true) setIntent(Intent(this, MainActivity::class.java))
        opened.value = intent.getStringExtra("gespraech")
        speakAsked.value = Hub.toSpeak(opened.value)
        incoming.value = intent
        aktualisieren(intent)
        runCatching { LiChatService.start(this) }
        setContent { LiChatApp(opened, incoming = incoming, speakAsked = speakAsked) }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        intent.getStringExtra("gespraech")?.let { opened.value = it }
        Hub.toSpeak(intent.getStringExtra("gespraech"))?.let { speakAsked.value = it }
        incoming.value = intent
        aktualisieren(intent)
    }

    /** 9f07ed48: the tap on „Update verfügbar“ – fetch (if not yet there), check, install; LiChat is visible for Android's question. */
    private fun aktualisieren(intent: Intent?) {
        if (intent?.action != li.aktualisierung.LiUpdate.AKTION || BuildConfig.UPDATE_QUELLE.isEmpty()) return
        intent.action = null
        setIntent(Intent(this, MainActivity::class.java))   // a rotation must not start it again
        li.aktualisierung.LiUpdate.los()
    }

    override fun onResume() {
        super.onResume()
        Hub.visible = true
        Hub.lookAgain()
        // 9f07ed48: back from „Unbekannte Apps installieren“ with the permission given – the update goes on by itself
        if (BuildConfig.UPDATE_QUELLE.isNotEmpty() && li.aktualisierung.LiUpdate.wartet(this))
            aktualisieren(Intent(li.aktualisierung.LiUpdate.AKTION))
    }

    override fun onPause() {
        Hub.visible = false
        super.onPause()
    }
}

@Composable
fun LiChatApp(opened: androidx.compose.runtime.MutableState<String?> = mutableStateOf(null), vault: KeyVault = KeyVault.Keystore,
              incoming: androidx.compose.runtime.MutableState<Intent?> = mutableStateOf(null), speakAsked: androidx.compose.runtime.MutableState<String?> = remember { mutableStateOf(null) }) {
    val context = LocalContext.current
    // Darstellung (e18e7a37): LiChat's own appearance and colours; a palette with one version decides itself what is dark
    var appearance by remember { mutableStateOf(Settings.appearance(context)) }
    var ownName by remember { mutableStateOf<Pair<String, String>?>(null) }     // as typed, until it is stored behind other work
    var colorsId by remember { mutableStateOf(Settings.colors(context)) }
    val darkWanted = when (appearance) { "hell" -> false; "dunkel" -> true; else -> isSystemInDarkTheme() }
    var strong by remember { mutableStateOf(io.github.veritasx1.lichat.ui.strongContrast(context)) }
    val colors = remember(darkWanted, colorsId, strong) { io.github.veritasx1.lichat.ui.paletteFor(context, colorsId, darkWanted, strong) }
    val dark = colors.dark
    val window = (context as? ComponentActivity)?.window
    // Behind the pages (keyboard coming and going): the same ground.
    if (window != null) LaunchedEffect(colors) { window.setBackgroundDrawable(android.graphics.drawable.ColorDrawable(colors.background.toArgb())) }
    // The status bar's clock follows the appearance, also when it changes while LiChat is open (Li-Gestaltung).
    val darkBars = dark || io.github.veritasx1.lichat.ui.DarkPages.open > 0
    if (window != null) SideEffect {
        WindowCompat.getInsetsController(window, window.decorView).run { isAppearanceLightStatusBars = !darkBars; isAppearanceLightNavigationBars = !darkBars }
    }
    val first = remember { runCatching { Hub.open(context, vault) } }
    var account by remember { mutableStateOf(first.getOrNull()) }
    // An account that cannot be opened right now is no missing one: nothing here may begin a new one over it.
    var shut by remember { mutableStateOf(account == null && Hub.there(context)) }
    if (shut) {
        androidx.compose.runtime.CompositionLocalProvider(io.github.veritasx1.lichat.ui.LocalPalette provides colors) {
            io.github.veritasx1.lichat.ui.ShutScreen(first.exceptionOrNull()?.let { io.github.veritasx1.lichat.core.notOpened(it) } ?: io.github.veritasx1.lichat.core.ACCOUNT_RESTART) {
                val opened = runCatching { Hub.open(context, vault) }
                opened.getOrNull()?.let { account = it; shut = false; runCatching { LiChatService.start(context, vault) } }
                if (opened.getOrNull() != null) null else opened.exceptionOrNull()?.let { io.github.veritasx1.lichat.core.notOpened(it) } ?: io.github.veritasx1.lichat.core.ACCOUNT_RESTART
            }
        }
        return
    }
    val version by Hub.changes.collectAsState()
    val serverProblem by Hub.problem.collectAsState()
    // My own Mastodon account (3f187e40): beside the LiChat account, before it and without it.
    val flow = remember { runCatching { Hub.openMasto(context, vault) }; MastoFlow(context, vault) }
    val masto = remember(version) { Hub.masto }
    var beginning by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf(io.github.veritasx1.lichat.ui.Beginning.Start) }
    var joining by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf(false) }          // a LiChat account besides
    var problem by remember { mutableStateOf<String?>(null) }
    var updateHinweis by remember { mutableStateOf<String?>(null) }
    val connected by Hub.connected.collectAsState()
    // Back online: a „no connection“ line is out of date – what failed is sent again by the service (8e7a493b, 72c8a716).
    val sentAgain by Hub.sentAgain.collectAsState()
    LaunchedEffect(connected, sentAgain) { if (connected && (problem in UNREACHABLE || problem == NOT_WITH_THEM || problem == unchanged(UNREACHABLE.first()))) problem = null }
    var offline by remember { mutableStateOf(false) }          // not just while connecting, and not when the server answers with an error
    LaunchedEffect(connected, serverProblem) {
        if (connected) offline = false else { kotlinx.coroutines.delay(4_000); offline = serverProblem != null && serverProblem != io.github.veritasx1.lichat.core.SIGNED_OUT && !Regex("\\(\\d{3}\\)$").containsMatchIn(serverProblem!!) }
    }
    var busy by remember { mutableStateOf(false) }
    var page by remember { mutableStateOf<Page>(Page.List) }
    // It belongs where it happened, never to the conversation opened next (3fb44499).
    LaunchedEffect(page) { problem = null; if (!flow.signingIn) flow.problem = null }
    val seen = remember { mutableStateMapOf<String, Int>() }
    var preview by remember { mutableStateOf(Settings.preview(context)) }
    var lockOn by remember { mutableStateOf(Settings.lock(context)) }
    var lockAfter by remember { mutableStateOf(Settings.lockAfter(context)) }
    var hochQualitaet by remember { mutableStateOf(Settings.highQuality(context)) }
    var updatesAn by remember { mutableStateOf(Settings.updates(context)) }
    var previewsOn by remember { mutableStateOf(Settings.previews(context)) }
    var updatesAsked by remember { mutableStateOf(Settings.updatesAsked(context)) }
    var toldRound by remember { mutableStateOf(0) }          // the Bluetooth name may be another one after a look at the settings
    androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle.let { life -> DisposableEffect(life) {
        val back = androidx.lifecycle.LifecycleEventObserver { _, event -> if (event == androidx.lifecycle.Lifecycle.Event.ON_RESUME) toldRound++ }; life.addObserver(back); onDispose { life.removeObserver(back) } } }
    val locked by AppLock.locked
    var unrestricted by remember { mutableStateOf(runCatching { Settings.unrestricted(context) }.getOrDefault(true)) }
    var explaining by remember { mutableStateOf(false) }
    var sheet by remember { mutableStateOf(false) }
    var photoForward by remember { mutableStateOf<Pair<String, String>?>(null) }     // c9aeff7c, out of the viewer: conversation and message
    var photoReply by remember { mutableStateOf<String?>(null) }
    var photo by remember { mutableStateOf<Pair<List<io.github.veritasx1.lichat.ui.Foto>, Int>?>(null) }   // 8abf9eea: the chat's photos, the tapped one
    var recording by remember { mutableStateOf<Int?>(null) }
    // f0-12: a recording kept to hear first (bytes, seconds, wave) and whether it plays now – only in memory
    var recorded by remember { mutableStateOf<Triple<ByteArray, Double, List<Int>>?>(null) }
    var recordingFor by remember { mutableStateOf<String?>(null) }        // the conversation it is spoken for: nowhere else is it shown or sent
    var previewPlaying by remember { mutableStateOf(false) }
    var recordOnce by remember { mutableStateOf(false) }           // f095: this one to be heard once
    var recordRests by remember { mutableStateOf(false) }          // f086
    var recordWaits by remember { mutableStateOf(false) }          // the phone's microphone takes its time
    var take by remember { mutableStateOf<Recording?>(null) }      // the one that runs, or is being ended
    val unkept = Recording.waiting
    val over = remember { booleanArrayOf(false) }
    DisposableEffect(Unit) { onDispose {                           // swiped away: nothing goes on listening, and what was spoken waits
        over[0] = true
        val cid = recordingFor; val once = recordOnce
        if (cid != null) recorded?.let { unkept += Triple(cid, it, once) }
        take?.end { spoken, _ -> if (spoken != null && cid != null) unkept += Triple(cid, spoken, once) }
    } }
    val media = remember { Media(context) }
    // What came and plays, in whatever conversation (Stimme.kt)
    val voices = remember { Voices(context, later = { job, done -> waitWork(job) { _, error -> done(error) } }, problem = { problem = it }) }
    fun previewQuiet() { if (previewPlaying) { media.stopPlaying(); previewPlaying = false } }
    fun playVoice(info: JSONObject) { val acc = account; val cid = (page as? Page.Chat)?.cid ?: (page as? Page.Info)?.cid; if (acc != null && cid != null) { previewQuiet(); voices.press(acc, cid, info) } }
    DisposableEffect(Unit) { onDispose { voices.close() } }
    var notifying by remember { mutableStateOf(runCatching { Settings.notifying(context) }.getOrDefault(true)) }
    // Back from Android's settings: look again (the person may have switched notifications on or off there).
    val lifecycle = (context as? ComponentActivity)?.lifecycle
    androidx.compose.runtime.DisposableEffect(lifecycle) {
        val observer = androidx.lifecycle.LifecycleEventObserver { _, event ->
            if (event == androidx.lifecycle.Lifecycle.Event.ON_RESUME) {
                flow.lookedAgain(); strong = io.github.veritasx1.lichat.ui.strongContrast(context)
                notifying = runCatching { Settings.notifying(context) }.getOrDefault(true)
                unrestricted = runCatching { Settings.unrestricted(context) }.getOrDefault(true)
            }
        }
        lifecycle?.addObserver(observer)
        onDispose { lifecycle?.removeObserver(observer) }
    }
    fun openNotificationSettings() {
        runCatching { context.startActivity(Intent(AndroidSettings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(AndroidSettings.EXTRA_APP_PACKAGE, context.packageName)) }
    }

    LaunchedEffect(opened.value) { opened.value?.let { cid -> if (account?.chats?.has(cid) == true || Hub.masto?.has(cid) == true) page = Page.Chat(cid); opened.value = null } }
    Hub.openChat = (page as? Page.Chat)?.cid

    val battery = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        unrestricted = runCatching { Settings.unrestricted(context) }.getOrDefault(true)
    }
    fun askBattery() {
        runCatching { battery.launch(Intent(AndroidSettings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${context.packageName}"))) }
    }
    val notifications = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { askBattery() }
    // afaa478e: which part of the chosen photo, before anything becomes of it
    var cropping by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf<Uri?>(null) }
    var cropFor by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf("ich") }
    // The same picker for my profile picture and a group's picture (groupPictureFor = that chat).
    var groupPictureFor by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf<String?>(null) }
    var contactPictureFor by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf<String?>(null) }   // „Bild ändern“ of a person: only for me
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        val group = groupPictureFor.also { groupPictureFor = null }
        val person = contactPictureFor.also { contactPictureFor = null }
        if (uri != null) { cropFor = if (person != null) "person:$person" else if (group != null) "gruppe:$group" else "ich"; cropping = uri }
    }

    // A new group (34cf8ab6): its picture is chosen before there is a group.
    var groupOpen by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf(false) }
    var newGroupPicture by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf<ByteArray?>(null) }          // as it will be sent
    var makingGroup by remember { mutableStateOf(false) }
    val newGroupPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri -> if (uri != null) { cropFor = "neu"; cropping = uri } }

    /** Of my LiChat account only: what goes on around a conversation there must never meet one of Mastodon (it has its own page). */
    fun chatId() = (page as? Page.Chat)?.cid?.takeUnless { io.github.veritasx1.lichat.core.isMastoId(it) }
    LaunchedEffect(version, problem) {          // room again, and everything is on its way (88052cf8)
        val acc = account; val cid = chatId(); val said = problem
        if (acc != null && cid != null && said != null && kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) { acc.fern.roomAgain(cid, said) } && problem == said) problem = null
    }
    val line = remember { io.github.veritasx1.lichat.core.RedLine() }
    LaunchedEffect(version, problem, page) {          // it is out: what kept it is over (744a3fce)
        val acc = account ?: return@LaunchedEffect; val cid = chatId(); val said = problem
        if (kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) { line.over(cid, said, acc::goingOut) } && problem == said) problem = null
    }
    val taking = androidx.compose.runtime.rememberCoroutineScope()
    /** 930e680d: documents that wait for „Mit Dateinamen“ or „Ohne Dateinamen“. */
    var stagedFor by remember { mutableStateOf<String?>(null) }
    var wordsBack by remember { mutableStateOf<Pair<String, String>?>(null) }
    val unnamed = remember { androidx.compose.runtime.mutableStateListOf<() -> Unit>() }
    /** 930e680d: what could not be cleaned, each with the way to send it as it is. */
    val unclean = remember { androidx.compose.runtime.mutableStateListOf<Triple<String, String, () -> JSONObject>>() }
    fun passOn(acc: Account, from: String, mid: String, to: String): () -> JSONObject? =
        { try { media.passOn(acc, from, mid, to) } catch (e: io.github.veritasx1.lichat.core.NotClean) { unclean += Triple(e.what, to) { media.passOn(acc, from, mid, to, anyway = true) }; null } }
    /** b29a8fec: a video or a file goes only with ↑. What could not even be laid down lies above the input again, with its words. */
    fun giveBack(acc: Account, cid: String, one: io.github.veritasx1.lichat.ui.Waiting, caption: String) {
        Hub.waiting[cid] = listOf(one) + Hub.waiting[cid].orEmpty()
        if (caption.isBlank()) return
        if (stagedFor == cid) wordsBack = cid to caption
        else drafter.execute { runCatching { if (acc.draft(cid).isBlank()) acc.setDraft(cid, caption) } }
    }
    val unasked = remember { mutableListOf<() -> Unit>() }          // the question about names put away: they wait on
    fun sendFile(cid: String, one: io.github.veritasx1.lichat.ui.Waiting, caption: String) {
        val acc = account ?: return
        if (one.mime.isNotEmpty() && !io.github.veritasx1.lichat.core.Anhangart.isMedia(one.mime) && acc.fileNames == null) {
            unasked += { giveBack(acc, cid, one, caption) }; unnamed += { sendFile(cid, one, caption) }; return
        }
        val picture = one.mime.startsWith("image/")          // the rest is made ready and laid down by itself, beside
        val lies = java.util.concurrent.atomic.AtomicBoolean()
        val job = { try { media.send(acc, cid, one.uri, one.asFile, caption = caption, defer = picture, made = { lies.set(true) }).also { lies.set(true) } }
            catch (e: io.github.veritasx1.lichat.core.NotClean) { unclean += Triple(e.what, cid) { media.send(acc, cid, one.uri, one.asFile, caption = caption, anyway = true) }; null } }
        val done = { error: String? -> problem = error; if (error != null && !lies.get()) giveBack(acc, cid, one, caption); Hub.changed() }
        if (picture) sendUpload(acc, cid, job) { _, error -> done(error) } else largeWork(job) { _, error -> done(error) }
    }
    fun hold(cid: String, uris: List<Pair<Uri, Boolean>>) {          // each with whether as a file
        val acc = account ?: return
        if (uris.isEmpty()) return
        taking.launch {
            val read = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { uris.map { (uri, asFile) -> media.waiting(uri, asFile) } }
            val why = if (read.size == 1 && read[0] == null) kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { context.whyUnread(uris[0].first) } else null
            val max = io.github.veritasx1.lichat.core.ALBUM_MAX; val there = Hub.waiting[cid].orEmpty(); val good = read.filterNotNull()
            Hub.waiting[cid] = (there + good).take(max)
            problem = if (good.size < read.size) (why ?: "Nicht alle Dateien ließen sich lesen. Wähl die fehlenden noch einmal aus.")
                else if (there.size + good.size > max) "Höchstens $max Dateien auf einmal. Die übrigen bitte danach senden."
                else if ((opened.value ?: chatId()) != cid) "${if (good.size == 1) "Die Datei wartet" else "Die Dateien warten"} im Gespräch „${acc.title(cid)}“." else problem
        }
    }
    // A photo lies above the input first (2fcc3eef, like Messages): text to it, options by a tap.
    val staged = remember { androidx.compose.runtime.mutableStateListOf<io.github.veritasx1.lichat.ui.Staged>() }
    var stagedOpen by remember { mutableStateOf<Int?>(null) }
    // they belong to the conversation they were picked in – and wait there when one goes elsewhere and comes back (979f9b22),
    // also after the app was closed (f0-04): sealed on this device, read again when the conversation opens
    var stagedLoaded by remember { mutableStateOf<List<io.github.veritasx1.lichat.ui.Staged>>(emptyList()) }
    LaunchedEffect(chatId(), account) {
        stagedFor = null                    // in the same step as the clearing: the old conversation keeps its photos
        staged.clear(); stagedOpen = null
        val cid = chatId() ?: return@LaunchedEffect
        val acc = account ?: return@LaunchedEffect
        val kept = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { acc.draftPhotos(cid) }.map {
            io.github.veritasx1.lichat.ui.Staged(Uri.EMPTY, it.bytes, it.once, it.secret, it.markedUp, it.asFile, it.name, it.mime, it.words)
        }
        staged.addAll(kept)
        stagedLoaded = kept
        stagedFor = cid
    }
    LaunchedEffect(Unit) {
        androidx.compose.runtime.snapshotFlow { stagedFor to staged.toList() }.collect { (cid, list) ->
            val acc = account
            if (cid == null || acc == null || list == stagedLoaded) return@collect
            stagedLoaded = list
            val photos = list.mapNotNull { item -> item.bytes?.let {
                Account.DraftPhoto(it, item.name, item.mime, item.once, item.secret, item.asFile, item.markedUp, item.words) } }
            drafter.execute { runCatching { acc.setDraftPhotos(cid, photos) } }
        }
    }
    // What was picked or photographed belongs to the conversation it was picked for – a notification may have led elsewhere meanwhile.
    var pickFor by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf<String?>(null) }
    var photoFor by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf<String?>(null) }
    var stickerFor by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf<String?>(null) }
    var picked by remember { mutableStateOf<Pair<String, List<io.github.veritasx1.lichat.ui.Staged>>?>(null) }      // while its conversation still opens
    fun stage(cid: String, items: List<io.github.veritasx1.lichat.ui.Staged>) {
        val acc = account ?: return
        val max = io.github.veritasx1.lichat.core.ALBUM_MAX
        if (items.isEmpty()) return
        if ((opened.value ?: chatId()) == cid) {
            if (stagedFor == cid) staged.addAll(items.take(maxOf(0, max - staged.size)))
            else picked = cid to (picked?.takeIf { it.first == cid }?.second.orEmpty() + items)
            return
        }
        drafter.execute { runCatching { acc.setDraftPhotos(cid, (acc.draftPhotos(cid) + items.mapNotNull { item -> item.bytes?.let {
            Account.DraftPhoto(it, item.name, item.mime, asFile = item.asFile) } }).take(max)) } }
        problem = "${if (items.size == 1) "Das Foto wartet" else "Die Fotos warten"} im Gespräch „${acc.title(cid)}“."
    }
    LaunchedEffect(stagedFor, chatId(), picked) {
        val (cid, items) = picked ?: return@LaunchedEffect
        if (chatId() == cid && stagedFor != cid) return@LaunchedEffect
        picked = null
        stage(cid, items)
    }
    fun stageOf(uri: Uri, asFile: Boolean = false): io.github.veritasx1.lichat.ui.Staged {
        val resolver = context.contentResolver
        val name = runCatching { resolver.query(uri, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) c.getString(0) else null } }.getOrNull() ?: "Foto.jpg"
        return io.github.veritasx1.lichat.ui.Staged(uri, runCatching { context.bytesOf(uri) }.getOrNull(),
            asFile = asFile, name = name, mime = resolver.getType(uri) ?: "image/jpeg")
    }
    // Up to 10 at once (5749ebd0, like Messages): photos and videos lie above the input.
    val pickMedia = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(io.github.veritasx1.lichat.core.ALBUM_MAX)) { uris ->
        val cid = pickFor.also { pickFor = null } ?: return@rememberLauncherForActivityResult
        val (photos, others) = uris.partition { context.contentResolver.getType(it)?.startsWith("image/") == true }
        hold(cid, others.map { it to false })
        stage(cid, photos.map { stageOf(it) })
    }
    // Status (7fb41993): whose is looked at, whether one is being made and what was picked for it
    var statusOf by remember { mutableStateOf<String?>(null) }
    var statusNew by remember { mutableStateOf(false) }
    var statusMedia by remember { mutableStateOf<io.github.veritasx1.lichat.ui.StatusMedia?>(null) }
    var statusPreparing by remember { mutableStateOf<String?>(null) }
    var statusFailed by remember { mutableStateOf<String?>(null) }
    var statusCard by remember { mutableStateOf<String?>(null) }       // over the settings: „auswahl“, „aus“
    // 607207cd: shared from another app – first which conversation, then then all of it waits in its input
    var shared by remember { mutableStateOf<Geteilt?>(null) }
    var sharedTo by remember { mutableStateOf<Pair<String, List<Uri>>?>(null) }
    LaunchedEffect(incoming.value) {
        val activity = context as? android.app.Activity
        val intent = incoming.value ?: activity?.intent
        if (intent?.component?.className?.endsWith(Geteilt.WAY) != true) return@LaunchedEffect
        shared = Geteilt.from(context, intent)
        if (shared != null) { photo = null; statusOf = null; statusNew = false; page = Page.List }        // whatever was open keeps its draft
        else if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY == 0) problem = "Das lässt sich nicht an LiChat teilen"
        val done = Intent(context, MainActivity::class.java)
        activity?.intent = done
        incoming.value = done
    }
    LaunchedEffect(stagedFor, sharedTo) {
        val (cid, uris) = sharedTo?.takeIf { it.first == stagedFor } ?: return@LaunchedEffect
        val acc = account ?: return@LaunchedEffect
        sharedTo = null                     // ends this effect – so the reading goes on in a scope of its own (Michelle: photos got lost)
        taking.launch {
            val types = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { uris.associateWith { media.typeOf(it).orEmpty() } }
            val (photos, others) = uris.partition { types[it]!!.startsWith("image/") && types[it] != "image/svg+xml" }
            hold(cid, others.map { it to !types[it]!!.startsWith("video/") })
            val max = io.github.veritasx1.lichat.core.ALBUM_MAX
            val room = maxOf(0, max - staged.size)
            val read = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { photos.take(room).map { stageOf(it) } }
            val why = if (read.size == 1 && read[0].bytes == null) kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { context.whyUnread(photos[0]) } else null
            val good = read.filter { it.bytes != null }
            if (stagedFor == cid) staged.addAll(good)
            else drafter.execute { runCatching {        // gone elsewhere meanwhile: they wait there with the draft
                acc.setDraftPhotos(cid, (acc.draftPhotos(cid) + good.map { Account.DraftPhoto(it.bytes!!, it.name, it.mime) }).take(max)) } }
            if (photos.size > room) problem = "Höchstens $max Fotos auf einmal. Die übrigen bitte danach teilen."
            else if (good.size < read.size) problem = why ?: "Nicht alle Fotos ließen sich lesen. Wähl die fehlenden noch einmal aus."
        }
    }
    fun statusTake(clip: Boolean, load: () -> io.github.veritasx1.lichat.ui.StatusMedia) {
        statusPreparing = if (clip) "Der Clip wird vorbereitet …" else "Das Foto wird vorbereitet …"
        statusFailed = null
        waitWork(load) { found, error -> statusPreparing = null; statusFailed = error; if (found != null && statusNew) statusMedia = found }
    }
    val pickStatus = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri == null || !statusNew) return@rememberLauncherForActivityResult
        val clip = context.contentResolver.getType(uri)?.startsWith("video/") == true
        statusTake(clip) {
            if (clip) ClipMaker.prepare(context, uri).let { io.github.veritasx1.lichat.ui.StatusMedia(it.data, it) }
            else {
                val bytes = context.bytesOf(uri)
                io.github.veritasx1.lichat.ui.StatusMedia(Pictures.photo(bytes).first, null)
            }
        }
    }
    // 4785b820: straight from the camera. Without the microphone a video has no sound.
    var statusCamera by remember { mutableStateOf(false) }
    val statusCameraAllowed = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        if (granted[Manifest.permission.CAMERA] != true && androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) != android.content.pm.PackageManager.PERMISSION_GRANTED)
            statusFailed = "LiChat darf die Kamera nicht benutzen – in den Android-Einstellungen erlauben."
        else if (statusNew && !Telefon.busy) statusCamera = true
    }
    fun openStatusCamera() {
        statusFailed = null
        if (Telefon.busy) { statusFailed = "Du telefonierst gerade."; return }
        previewQuiet(); voices.pause()
        val needed = arrayOf(Manifest.permission.CAMERA, Manifest.permission.RECORD_AUDIO)
        if (needed.all { androidx.core.content.ContextCompat.checkSelfPermission(context, it) == android.content.pm.PackageManager.PERMISSION_GRANTED }) statusCamera = true else statusCameraAllowed.launch(needed)
    }
    fun closeStatusMaker() { statusNew = false; statusCamera = false; statusMedia = null; statusFailed = null }
    fun sendStaged(caption: String, effect: String? = null) {
        val acc = account ?: return
        val cid = chatId() ?: return
        if (stagedFor != cid) return          // another conversation has just opened: these belong to the one before
        val items = staged.toList()
        // videos and files first: the text belongs to the last of all
        val files = Hub.waiting.remove(cid).orEmpty()
        files.forEachIndexed { n, one -> sendFile(cid, one, if (items.isEmpty() && n == files.lastIndex) caption else "") }
        if (items.isEmpty()) return
        staged.clear()
        Hub.lookAgain()
        var problemText: String? = null; val back = mutableListOf<io.github.veritasx1.lichat.ui.Staged>(); var wordsToo = false
        laid(uploadLayer, uploader, {
            // Two or more ordinary photos form an album (5749ebd0): all bubbles at once, then up one after the other.
            val plain = items.filter { !it.once && !it.secret }
            val album = if (plain.size >= 2) acc.newAlbum(plain.size) else null
            items.mapIndexedNotNull { index, item -> try {
                val text = if (index == items.lastIndex) caption else ""     // the text belongs to the last photo
                val part = album?.takeIf { !item.once && !item.secret }?.invoke(plain.indexOf(item) + 1)
                if (item.markedUp && item.bytes != null) {
                    // the marked-up picture: a new JPEG, then the same way as every photo (upright, 2048 px, preview)
                    val (jpeg, preview) = Pictures.photo(item.bytes, hoch = Settings.highQuality(context))
                    acc.sendAttachment(cid, jpeg, "Foto.jpg", "image/jpeg", "bild", preview = preview, once = item.once, secret = item.secret,
                        caption = text, album = part, defer = true, words = item.words)
                } else if (item.bytes != null)
                    media.send(acc, cid, item.bytes, item.name, item.mime, item.asFile, item.once, item.secret, text, album = part, defer = true, words = item.words)
                else media.send(acc, cid, item.uri, item.asFile, item.once, item.secret, text, album = part, defer = true, words = item.words)
            } catch (e: io.github.veritasx1.lichat.core.NotClean) {
                val text = if (index == items.lastIndex) caption else ""
                if (item.once || item.secret) problemText = problemText ?: e.message
                else unclean += Triple(e.what, cid) { if (item.bytes != null) media.send(acc, cid, item.bytes, item.name, item.mime, item.asFile, caption = text, anyway = true) else media.send(acc, cid, item.uri, item.asFile, caption = text, anyway = true) }
                null
            } catch (e: Exception) {
                // one photo not readable: the others still go (laid down ones never hang on „wartet“)
                val why = plainly(e)
                problemText = problemText ?: if (why == io.github.veritasx1.lichat.core.UNKNOWN_TROUBLE) "Ein Foto ließ sich nicht vorbereiten" else why
                // no room: it lies in the input again, for when there is some (d32177f6)
                if (why == io.github.veritasx1.lichat.core.NO_SPACE && item.bytes != null) { back += item; wordsToo = wordsToo || index == items.lastIndex }
                null
            } }.also { laid -> laid.lastOrNull { it.optJSONObject("anhang")?.optString("art") == "bild" }?.let { acc.withEffect(it, effect) }; acc.onChange() }
        }, { messages ->
            for (message in messages) {
                try { acc.sendQueued(cid, message) } catch (e: LiChatException) { problemText = problemText ?: e.message }
            }
            problemText?.let { throw LiChatException(it) }
        }) { _, error ->
            problem = error; Hub.changed()
            if (back.isNotEmpty()) {
                if (stagedFor == cid) { staged.addAll(0, back); if (wordsToo && caption.isNotBlank()) wordsBack = cid to caption }
                else drafter.execute { runCatching {
                    acc.setDraftPhotos(cid, back.map { Account.DraftPhoto(it.bytes!!, it.name, it.mime, it.once, it.secret, it.asFile, it.markedUp, it.words) } + acc.draftPhotos(cid))
                    if (wordsToo && acc.draft(cid).isBlank()) acc.setDraft(cid, caption)
                } }
            }
        }
    }
    // A one-time picture open now: chat, mid, bytes (only in memory) and whether it is also secret.
    var oncePhoto by remember { mutableStateOf<Triple<String, String, ByteArray>?>(null) }
    var onceSecret by remember { mutableStateOf(false) }; var onceWords by remember { mutableStateOf("") }          // the words go with the picture once it is opened
    var onceOpening by remember { mutableStateOf<String?>(null) }
    // 4fb76dfd: the editor over the send sheet. It stays when a notification leads elsewhere – what is blacked out must not get lost, and it
    // goes back to the photo of its own conversation.
    var markingUp by remember { mutableStateOf<Pair<String, io.github.veritasx1.lichat.ui.Staged>?>(null) }
    fun markedUp(cid: String, item: io.github.veritasx1.lichat.ui.Staged, marked: ByteArray) {
        val at = if (stagedFor == cid) staged.indexOfFirst { it.bytes.contentEquals(item.bytes) } else -1
        if (at >= 0) { staged[at] = staged[at].copy(bytes = marked, markedUp = true); return }
        val acc = account ?: return
        drafter.execute { runCatching { acc.setDraftPhotos(cid, acc.draftPhotos(cid).map {
            if (it.bytes.contentEquals(item.bytes)) Account.DraftPhoto(marked, it.name, it.mime, it.once, it.secret, it.asFile, markedUp = true, words = it.words) else it }) } }
    }
    // A picture chosen as a file waits in the input too (Michelle 2fcc3eef: it went at once, without preview or text) –
    // it still leaves at full size; everything else goes at once.
    // f164: where the backup goes, and which one is read
    val backupFolder = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { tree -> val acc = account; if (tree != null && acc != null) Sicherungen.chosen(context, acc, tree) }
    val backupFile = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri -> if (uri != null) { Sicherungen.problem = null; Sicherungen.done = null; Sicherungen.file = ChosenFile(context, uri) } }
    LaunchedEffect(Sicherungen.restored) {
        val back = Sicherungen.restored ?: return@LaunchedEffect
        Sicherungen.restored = null
        Hub.account = back; account = back
        beginning = io.github.veritasx1.lichat.ui.Beginning.Start; page = Page.List
        runCatching { LiChatService.start(context) }
        if (!Settings.explained(context)) explaining = true
    }
    fun takeFile(cid: String, uri: Uri?) {
        taking.launch {
        val type = uri?.let { kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { media.typeOf(it) } }.orEmpty()
        if (uri != null && type.startsWith("image/") && type != "image/svg+xml" && (chatId() != cid || staged.size < io.github.veritasx1.lichat.core.ALBUM_MAX))
            stage(cid, listOf(kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { stageOf(uri, asFile = true) }))
        else if (uri != null) hold(cid, listOf(uri to true))
        }
    }
    val pickFile = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri -> pickFor.also { pickFor = null }?.let { cid -> takeFile(cid, uri) } }
    // b8779b32: „+“ before the first message – the conversation begins with what was chosen, not with the tap (Michelle 31.12.)
    var firstSheet by remember { mutableStateOf<String?>(null) }
    var firstFor by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf<String?>(null) }
    var firstTaken by remember { mutableStateOf<Triple<String, List<Uri>, Boolean>?>(null) }          // for whom, what, and whether as a file
    fun firstGot(uris: List<Uri>, asFile: Boolean) { val user = firstFor.also { firstFor = null }; if (user != null && uris.isNotEmpty()) firstTaken = Triple(user, uris, asFile) }
    val firstMedia = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(io.github.veritasx1.lichat.core.ALBUM_MAX)) { uris -> firstGot(uris, false) }
    val firstFile = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri -> firstGot(listOfNotNull(uri), true) }
    // 32c97057: stickers – the drawer, your own from a photo, a pack before it is added, a Signal question, a tapped sticker
    var stickers by remember { mutableStateOf(false) }
    var pollIn by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf<String?>(null) }          // f076: a poll for this conversation
    var stickerPhoto by remember { mutableStateOf<android.graphics.Bitmap?>(null) }
    var stickerPack by remember { mutableStateOf<io.github.veritasx1.lichat.core.StickerPack?>(null) }
    var signalAsk by remember { mutableStateOf<Pair<String, String>?>(null) }
    var stickerTapped by remember { mutableStateOf<org.json.JSONObject?>(null) }
    fun readFiles(uris: List<Uri>): List<Pair<String, ByteArray>> = uris.take(300).mapNotNull { uri ->
        val resolver = context.contentResolver
        val name = runCatching { resolver.query(uri, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) c.getString(0) else null } }.getOrNull() ?: "sticker"
        runCatching { context.opened(uri).use { input ->
            val out = java.io.ByteArrayOutputStream(); val buffer = ByteArray(64 * 1024)
            while (true) { val n = input.read(buffer); if (n < 0) break; out.write(buffer, 0, n); if (out.size() > 30 * 1024 * 1024) return@use null }
            out.toByteArray() } }.getOrNull()?.let { name to it }
    }
    /** The same, and the reason when nothing of it is to be read. */
    fun readSome(uris: List<Uri>) = readFiles(uris).ifEmpty { throw LiChatException(if (uris.size == 1) context.whyUnread(uris[0]) else "Keine der Dateien lässt sich lesen. Wähl sie noch einmal aus.") }
    fun packFrom(files: List<Pair<String, ByteArray>>, name: String): io.github.veritasx1.lichat.core.StickerPack {
        val single = files.singleOrNull()
        if (single != null && (single.first.lowercase().endsWith(".wastickers") || runCatching {
                io.github.veritasx1.lichat.core.Sticker.readZip(single.second).any { it.first == "title.txt" || it.first == "contents.json" } }.getOrDefault(false)))
            return io.github.veritasx1.lichat.core.Sticker.parseWastickers(single.second, single.first.substringBeforeLast('.'))
        return io.github.veritasx1.lichat.core.Sticker.parseFiles(files, name, "datei")
    }
    val pickStickerPhoto = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        uri ?: return@rememberLauncherForActivityResult
        work({ Pictures.forMarkup(readSome(listOf(uri))[0].second) }) { bitmap, error -> stickerPhoto = bitmap; problem = error }
    }
    val pickStickerFiles = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isEmpty()) return@rememberLauncherForActivityResult
        work({ val files = readSome(uris); packFrom(files, if (files.size == 1) files[0].first.substringBeforeLast('.') else "Meine Bilder") }) { pack, error ->
            stickerPack = pack; problem = error }
    }
    var stickerPacks by remember { mutableStateOf<List<io.github.veritasx1.lichat.core.StickerPack>>(emptyList()) }
    val pickStickerFolder = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { tree ->
        tree ?: return@rememberLauncherForActivityResult
        work({
            // the folder's own files are one pack, every subfolder one more (Michelle: Olaf's pepe/ was left out)
            fun children(document: String): List<Triple<String, String, Boolean>> {
                val found = mutableListOf<Triple<String, String, Boolean>>()
                context.contentResolver.query(android.provider.DocumentsContract.buildChildDocumentsUriUsingTree(tree, document),
                    arrayOf(android.provider.DocumentsContract.Document.COLUMN_DOCUMENT_ID, android.provider.DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                        android.provider.DocumentsContract.Document.COLUMN_MIME_TYPE), null, null, null)?.use { c ->
                    while (c.moveToNext()) found.add(Triple(c.getString(0), c.getString(1) ?: "", c.getString(2) == android.provider.DocumentsContract.Document.MIME_TYPE_DIR))
                }
                return found.sortedBy { it.second }
            }
            val top = android.provider.DocumentsContract.getTreeDocumentId(tree)
            val name = top.substringAfterLast(':').substringAfterLast('/').ifEmpty { "Ordner" }
            val groups = listOf(name to children(top).filter { !it.third }) +
                children(top).filter { it.third && !it.second.startsWith(".") }.map { dir -> dir.second to children(dir.first).filter { !it.third } }
            groups.mapNotNull { (packName, files) ->
                val uris = files.filter { !it.second.startsWith(".") }.map { android.provider.DocumentsContract.buildDocumentUriUsingTree(tree, it.first) }
                if (uris.isEmpty()) null else runCatching { io.github.veritasx1.lichat.core.Sticker.parseFiles(readFiles(uris), packName, "datei") }.getOrNull()
            }.ifEmpty { throw LiChatException("In diesem Ordner sind keine Bilder oder Sticker") }
        }) { packs, error -> problem = error; if (packs?.size == 1) stickerPack = packs[0] else if (packs != null) stickerPacks = packs }
    }
    fun sendSticker(sid: String) {
        val acc = account ?: return
        val cid = chatId() ?: return
        stickers = false
        sendUpload(acc, cid, { acc.sendSticker(cid, sid, defer = true) }) { _, error -> problem = error; Hub.changed() }
    }
    fun askSignal(text: String) {
        val found = io.github.veritasx1.lichat.core.Sticker.signalLink(text)
        when {
            found != null -> signalAsk = found
            text.contains("t.me/addstickers") -> problem = "Telegram-Pakete bitte als Dateien importieren – ein Link bräuchte Telegrams Bot-Dienst."
            else -> problem = "Das ist kein Signal-Sticker-Link."
        }
    }
    fun keyboardSticker(uri: Uri) {
        val acc = account ?: return
        val cid = chatId() ?: return
        sendUpload(acc, cid, {
            val bytes = readSome(listOf(uri))[0].second
            val (data, mime) = if (io.github.veritasx1.lichat.core.Sticker.sniff(bytes) != null && bytes.size <= io.github.veritasx1.lichat.core.STICKER_MAX)
                io.github.veritasx1.lichat.core.Sticker.clean(bytes) else io.github.veritasx1.lichat.core.StickerPictures.asSticker(bytes)
            acc.sendAttachment(cid, data, "", mime, "sticker", defer = true)
        }) { _, error -> problem = error; Hub.changed() }
    }
    LaunchedEffect(account) {
        // own stickers unused too long go (pinned ones stay) – once at start, like the server tidies hourly
        account?.let { acc -> work({ acc.stickers.tidy() }) { _, _ -> } }
    }
    LaunchedEffect(account, incoming.value) {
        // a Signal sticker link opened with LiChat (signal.art/addstickers …), also while it is open
        val intent = incoming.value ?: (context as? android.app.Activity)?.intent
        intent?.data?.toString()?.let { io.github.veritasx1.lichat.core.Sticker.signalLink(it) }?.let { signalAsk = it }
        // pictures or a pack shared „Als Sticker zu LiChat“: shown first, added only on „Hinzufügen“
        if (intent?.component?.className?.endsWith(".StickerImport") == true && intent.action in setOf(Intent.ACTION_SEND, Intent.ACTION_SEND_MULTIPLE)) {
            val uris = Geteilt.foreign(context, Geteilt.streams(intent))
            if (uris.isNotEmpty()) work({ val files = readSome(uris); packFrom(files, if (files.size == 1) files[0].first.substringBeforeLast('.') else "Geteilte Bilder") }) { pack, error ->
                stickerPack = pack; problem = error }
        }
        // A drop folder for adb (testing, setting up a phone): Android/data/<app>/files/sticker-import – each subfolder or
        // .wastickers/.zip there becomes a pack at start, then the file goes. Only the app and adb can write there.
        account?.let { acc -> work({
            val drop = context.getExternalFilesDir("sticker-import") ?: return@work emptyList<String>()
            drop.listFiles().orEmpty().sortedBy { it.name }.flatMap { entry ->
                // a folder: its files are one pack, each subfolder one more; a .wastickers/.zip: one pack
                val packs = if (entry.isDirectory) (listOf(entry) + entry.listFiles().orEmpty().filter { it.isDirectory }.sortedBy { it.name }).mapNotNull { dir ->
                    val files = dir.listFiles().orEmpty().filter { it.isFile && !it.name.startsWith(".") }.sortedBy { it.name }
                    if (files.isEmpty()) null else runCatching { io.github.veritasx1.lichat.core.Sticker.parseFiles(files.map { it.name to it.readBytes() }, dir.name, "datei") }.getOrNull()
                } else listOfNotNull(runCatching { packFrom(listOf(entry.name to entry.readBytes()), entry.name.substringBeforeLast('.')) }.getOrNull())
                entry.deleteRecursively()
                packs.map { acc.stickers.addPack(it); it.name }
            }
        }) { names, _ -> if (!names.isNullOrEmpty()) { problem = "Sticker-Paket hinzugefügt: ${names.joinToString(", ")}"; Hub.changed() } } }
    }
    /** What waits comes back above the input, one after the other. */
    LaunchedEffect(unkept.size, take, recorded, chatId()) {
        if (take != null || recorded != null) return@LaunchedEffect
        val (cid, voice, once) = unkept.firstOrNull { it.first == chatId() } ?: return@LaunchedEffect
        unkept.removeAt(unkept.indexOfFirst { it.second === voice }); recordingFor = cid; recordOnce = once; recorded = voice
    }
    fun startRecording() {
        val cid = chatId() ?: return
        voices.pause()                    // it would be in the recording
        if (recordingFor != cid) { recorded?.let { kept -> recordingFor?.let { unkept += Triple(it, kept, recordOnce) } }; recorded = null }          // one kept in another conversation waits there
        take?.end(null)
        val mine = media.record { failed -> if (take === failed) { take = null; recording = null; problem = Recording.NOT_READY } }
        take = mine
        recording = 0; recordingFor = cid; recordOnce = false; recordRests = false; recordWaits = false
        main.postDelayed(object : Runnable {
            override fun run() { if (take === mine) { recording = mine.seconds; recordWaits = mine.waits; main.postDelayed(this, 100) } }
        }, 100)
    }
    /** What was spoken so far waits to be heard. The row stays until it is there. */
    fun keepRecording() {
        val mine = take ?: return
        val cid = recordingFor; val once = recordOnce
        mine.end { spoken, why -> if (over[0]) { if (spoken != null && cid != null) unkept += Triple(cid, spoken, once) } else if (take === mine) { take = null; recording = null; recorded = spoken; if (spoken == null) problem = why } }
    }
    // LiChat in the background gets only silence from the microphone: it ends there, as with a call, and waits to be heard.
    DisposableEffect(lifecycle) {
        val observer = androidx.lifecycle.LifecycleEventObserver { _, event -> if (event == androidx.lifecycle.Lifecycle.Event.ON_STOP && recording != null) keepRecording() }
        lifecycle?.addObserver(observer); onDispose { lifecycle?.removeObserver(observer) }
    }
    HoldsTheSound(take != null, onDenied = { take?.end(null); take = null; recording = null; problem = ON_THE_PHONE }) { if (recording != null) keepRecording() }
    // Scanning a new device's QR code (Olaf: „per QR-Code koppeln“): the camera only for that moment.
    var scanning by remember { mutableStateOf(false) }
    var scanFor by remember { mutableStateOf("koppeln") }                 // what the scanner looks for: koppeln | kontakt
    var sharing by remember { mutableStateOf<io.github.veritasx1.lichat.ui.Sharing?>(null) }   // a contact, mine or another's (89aae55d, 47363330)
    var sendingContact by remember { mutableStateOf<String?>(null) }                 // its link while a conversation is chosen
    var asking by remember { mutableStateOf<String?>(null) }                         // 8cfc426b: „max@b.example“, whose code I do not have
    var askedNote by remember { mutableStateOf<String?>(null) }
    var answering by remember { mutableStateOf(false) }
    var sheetFor by remember { mutableStateOf<String?>(null) }          // … and in that conversation the ways to attach something open by themselves
    val firstWords = remember(account) { mutableMapOf<String, String>() }          // begun for somebody I have no conversation with yet; only while LiChat is open
    var begunWith by remember { mutableStateOf<String?>(null) }          // … and went out: what the page says when it goes is old
    var unblocking by remember { mutableStateOf<Pair<Page.Write, Page>?>(null) }          // where it goes on, and from which page
    var attaching by remember { mutableStateOf(false) }          // the conversation for a first photo is being begun: once, however often „+“ is tapped
    fun <T> orAsk(job: () -> T): T = try { job() } catch (e: io.github.veritasx1.lichat.core.CodeNeeded) { Handler(Looper.getMainLooper()).post { asking = e.name }; throw e }
    // a link into a group (34cf8ab6): what it says is shown first, nothing leaves before „Um Beitritt bitten“
    var offeredGroup by remember { mutableStateOf<Pair<String, io.github.veritasx1.lichat.core.LookedAt>?>(null) }
    var sendingGroup by remember { mutableStateOf<String?>(null) }
    var joiningOpen by remember { mutableStateOf(false) }
    fun offerGroup(acc: Account, text: String) = work({ acc.links.look(text) }) { found, error ->
        problem = error
        if (found != null) { if (found.chat != null) page = Page.Chat(found.chat) else offeredGroup = text to found }
    }
    var offered by remember { mutableStateOf<String?>(null) }                        // a passed-on contact: added only after „Hinzufügen“
    // Olaf 10.10.: invite by QR code – my invitation while shown (code, link); a scanned/opened one on the setup screen.
    var inviting by remember { mutableStateOf<Pair<String, String>?>(null) }
    var invitingOpen by remember { mutableStateOf(false) }
    var scannedInvite by remember { mutableStateOf<Pair<String, String>?>(null) }
    // 3f42b407: a link that needs an account waits for one
    val waitingLinks = remember { io.github.veritasx1.lichat.core.WaitingLink(context.filesDir) }
    var waitingLink by remember { mutableStateOf(waitingLinks.kept()) }
    var linkNote by remember { mutableStateOf<String?>(null) }                       // it was put where the invitation belongs
    var needsAccount by remember { mutableStateOf<io.github.veritasx1.lichat.core.WaitingLink.Named?>(null) }           // only Mastodon so far
    fun keepLink(text: String) { waitingLinks.keep(text); waitingLink = text }
    fun dropLink() { waitingLinks.forget(); waitingLink = null }
    fun noInvitation(text: String) { keepLink(text); problem = null; linkNote = io.github.veritasx1.lichat.core.WaitingLink.named(text)?.noInvitation }
    LaunchedEffect(account, explaining) {
        // signed in now: offered as if it had just been opened, after what is explained first; nobody is asked anything before that
        val acc = account ?: return@LaunchedEffect; val text = waitingLinks.kept() ?: return@LaunchedEffect
        if (explaining || !Settings.explained(context)) return@LaunchedEffect
        dropLink(); linkNote = null
        if (Account.groupLinkLike(text)) offerGroup(acc, text)
        else if (io.github.veritasx1.lichat.core.contactName(text) !in setOf(acc.username, acc.invitedBy) || Account.contactAddress(text).let { it != null && it != acc.addresses.home }) offered = text          // who invited me is there already
    }
    LaunchedEffect(incoming.value) {
        // the invitation page's „In LiChat öffnen“ (lichat://einladung?…) lands here with server and code – also when
        // the setup screen is already open
        (incoming.value ?: (context as? android.app.Activity)?.intent)?.data?.toString()?.let { Account.parseInviteUri(it) }?.let { scannedInvite = it }
        // the browser comes back from the sign-in at the Mastodon server; used once, never again after a rotation
        (incoming.value ?: (context as? android.app.Activity)?.intent)?.let { back -> back.data?.toString()?.takeIf { it.startsWith(io.github.veritasx1.lichat.core.Masto.BACK) }?.let { back.data = null; flow.returned(it) } }
        // 47363330: a contact link from outside – shown first, like every passed-on one
        val intent = incoming.value ?: (context as? android.app.Activity)?.intent
        if (account == null) intent?.data?.toString()?.let { link ->
            val named = io.github.veritasx1.lichat.core.WaitingLink.named(link)
            if (named != null) {
                intent.data = null; keepLink(link); problem = null
                if (masto != null) needsAccount = named else if (!busy) { scannedInvite = null; joining = false; beginning = io.github.veritasx1.lichat.ui.Beginning.Start }
            } else if (io.github.veritasx1.lichat.core.WaitingLink.broken(link)) { intent.data = null; problem = io.github.veritasx1.lichat.core.WaitingLink.UNKNOWN }
        }
        intent?.data?.toString()?.takeIf { Account.parseContactUri(it) != null }?.let { offered = it; intent.data = null }
        account?.let { acc -> intent?.data?.toString()?.takeIf { Account.groupLinkLike(it) }?.let { intent.data = null; offerGroup(acc, it) } }
        // a contact link that names nobody (1ede65eb): say so, a link into a group says it itself
        if (account != null && intent?.data?.toString()?.let { io.github.veritasx1.lichat.core.WaitingLink.broken(it) } == true) { intent.data = null; problem = io.github.veritasx1.lichat.core.WaitingLink.UNKNOWN }
    }
    fun share(acc: Account, user: String?, sound: Boolean) {
        val shown = io.github.veritasx1.lichat.ui.Sharing(user, acc.display(user ?: acc.username), sound)
        sharing = shown
        work({ acc.contactLink(user) }) { link, error -> if (sharing === shown) sharing = shown.copy(link = link, error = error) }
    }
    // f0-01/607207cd: „Kamera“ in the ⊕ menu – the system camera takes one photo into LiChat's cache; it lies above the
    // input like a picked one (its place and camera data go when it is prepared for sending), the file goes at once.
    val shotFile = remember { java.io.File(java.io.File(context.cacheDir, "kamera"), "foto.jpg") }
    val takePhoto = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { taken ->
        val bytes = if (taken) runCatching { shotFile.readBytes() }.getOrNull() else null
        shotFile.delete()
        val cid = photoFor.also { photoFor = null }
        if (cid != null && bytes != null && bytes.isNotEmpty())
            stage(cid, listOf(io.github.veritasx1.lichat.ui.Staged(Uri.EMPTY, bytes, name = "Foto.jpg", mime = "image/jpeg")))
    }
    fun openCamera() {
        shotFile.parentFile?.mkdirs()
        val uri = androidx.core.content.FileProvider.getUriForFile(context, "${context.packageName}.dateien", shotFile)
        runCatching { takePhoto.launch(uri) }.onFailure { problem = "Keine Kamera-App gefunden" }
    }
    var toDevices by remember { mutableStateOf(false) }; var noticeClosed by remember { mutableStateOf(0) }
    var deviceProblem by remember { mutableStateOf<String?>(null) }                 // shown under Einstellungen › Geräte
    var cameraForPhoto by remember { mutableStateOf(false) }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) { if (cameraForPhoto) openCamera() else scanning = true }
        else problem = if (cameraForPhoto) "LiChat darf die Kamera nicht benutzen – in den Android-Einstellungen erlauben."
            else "LiChat darf die Kamera nicht benutzen – den Code stattdessen eintippen."
        if (!granted && !cameraForPhoto && scanFor == "koppeln") { deviceProblem = problem; problem = null }
    }
    fun startCamera() {
        photoFor = chatId()
        cameraForPhoto = true
        problem = null
        if (androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
            android.content.pm.PackageManager.PERMISSION_GRANTED) openCamera() else camera.launch(Manifest.permission.CAMERA)
    }
    fun startScan(purpose: String) {
        scanFor = purpose
        cameraForPhoto = false
        problem = null
        if (androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
            android.content.pm.PackageManager.PERMISSION_GRANTED) scanning = true else camera.launch(Manifest.permission.CAMERA)
    }
    // 327fac86: „Per Ton empfangen“ – what for (einladung | kontakt | koppeln) while it is open; the microphone only then
    var hearing by remember { mutableStateOf<String?>(null) }
    var hearFor by remember { mutableStateOf("kontakt") }
    val tonMicrophone = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        val refused = "LiChat darf das Mikrofon nicht benutzen – in den Android-Einstellungen erlauben."
        if (granted) hearing = hearFor else if (hearFor == "koppeln") deviceProblem = refused else problem = refused
    }
    fun startHearing(purpose: String) {
        problem = null
        deviceProblem = null
        hearFor = purpose
        if (androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) ==
            android.content.pm.PackageManager.PERMISSION_GRANTED) hearing = purpose else tonMicrophone.launch(Manifest.permission.RECORD_AUDIO)
    }
    // f0e9923d „Per Ton senden“: the conversation it is open for
    var koppler by remember { mutableStateOf<String?>(null) }
    var funk by remember { mutableStateOf<String?>(null) }          // 9dc45951: the same by Bluetooth
    var mesh by remember { mutableStateOf<String?>(null) }          // 321eebee: … by a Meshtastic radio
    var meshRadio by remember { mutableStateOf(Settings.radio(context)) }
    var licht by remember { mutableStateOf<String?>(null) }         // … by light
    var morsen by remember { mutableStateOf<String?>(null) }
    var morseton by remember { mutableStateOf<String?>(null) }
    var morseHears by remember { mutableStateOf(false) }          // what the microphone is asked for
    var soundOn by remember { mutableStateOf(account?.soundOn ?: true) }
    val kopplerMicrophone = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) { if (morseHears) morseton = chatId() else koppler = chatId() } else problem = "LiChat darf das Mikrofon nicht benutzen – in den Android-Einstellungen erlauben."
    }
    fun startSound(cid: String, morse: Boolean = false) {
        koppler = null; morseHears = morse
        funk = null; mesh = null; licht = null; morsen = null; morseton = null
        problem = null          // „darf nicht“ from before
        if (androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) ==
            android.content.pm.PackageManager.PERMISSION_GRANTED) { if (morse) morseton = cid else koppler = cid } else kopplerMicrophone.launch(Manifest.permission.RECORD_AUDIO)
    }
    var ruf by remember { mutableStateOf<String?>(null) }           // a3c94ea7: „Rundruf“ listens, to whatever is allowed
    var afterLight by remember { mutableStateOf(false) }           // … and does so again once the lamp is through
    fun may(what: String) = androidx.core.content.ContextCompat.checkSelfPermission(context, what) == android.content.pm.PackageManager.PERMISSION_GRANTED
    val bluetoothThere = remember { io.github.veritasx1.lichat.core.Bluetooth.there(context) }
    val callAllowed = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        val reachable = meshRadio.isNotEmpty() && meshRadio != io.github.veritasx1.lichat.core.Meshtastic.BLUETOOTH
        if (may(Manifest.permission.RECORD_AUDIO) || bluetoothThere && io.github.veritasx1.lichat.core.Bluetooth.allowed(context) || reachable) ruf = chatId()?.takeIf { it == io.github.veritasx1.lichat.core.CALLS }
        else problem = "LiChat darf weder das Mikrofon benutzen noch Geräte in der Nähe finden – in den Android-Einstellungen erlauben."
    }
    fun startCalls(cid: String) {
        morsen = null
        problem = null
        val asks = listOf(Manifest.permission.RECORD_AUDIO) + if (bluetoothThere) io.github.veritasx1.lichat.core.Bluetooth.permissions.toList() else emptyList()
        if (asks.all(::may)) ruf = cid else callAllowed.launch(asks.toTypedArray())
    }
    fun startMesh(cid: String) {
        koppler = null; funk = null; licht = null; morsen = null; morseton = null
        problem = null
        mesh = cid
    }
    val meshAllowed = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        if (granted.values.all { it }) chatId()?.let(::startMesh) else problem = "LiChat darf Geräte in der Nähe nicht finden – in den Android-Einstellungen erlauben."
    }
    val funkAllowed = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        if (granted.values.all { it }) funk = chatId() else problem = "LiChat darf Geräte in der Nähe nicht finden – in den Android-Einstellungen erlauben."
    }
    /** 930e680d: whichever way led here, nothing is switched on before it was said what others see of it. „Rundruf“ goes on without what was declined. */
    fun tells(cid: String): io.github.veritasx1.lichat.core.Hinweise.Ask? {
        toldRound; val hints = io.github.veritasx1.lichat.core.Hinweise; val blue = bluetoothThere && io.github.veritasx1.lichat.core.Bluetooth.allowed(context)
        return when (cid) {
            ruf -> listOfNotNull("rundruf_bluetooth".takeIf { blue }, "rundruf_meshtastic".takeIf { meshRadio.isNotEmpty() && (meshRadio != io.github.veritasx1.lichat.core.Meshtastic.BLUETOOTH || blue) }).map { hints.ask(context, it) }.firstOrNull { !hints.on(context, it) && !hints.off(context, it) }
            funk -> hints.ask(context, "bluetooth").takeIf { !hints.on(context, it) }; mesh -> hints.ask(context, "meshtastic").takeIf { !hints.on(context, it) }; else -> null
        }
    }
    fun shown(id: String) = io.github.veritasx1.lichat.core.Hinweise.let { it.on(context, it.ask(context, id)) }
    fun startRadio(cid: String) {
        koppler = null; mesh = null; licht = null; morsen = null; morseton = null
        problem = null
        if (io.github.veritasx1.lichat.core.Bluetooth.allowed(context)) funk = cid
        else funkAllowed.launch(io.github.veritasx1.lichat.core.Bluetooth.permissions.toTypedArray())
    }
    var lightFor by remember { mutableStateOf<Pair<String, Boolean>?>(null) }       // which conversation, and whether Morse
    fun shine() { lightFor?.takeIf { it.first == chatId() }?.let { (cid, morse) -> if (morse) morsen = cid else licht = cid } }
    val lichtCamera = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) shine() else problem = "LiChat darf die Kamera nicht benutzen – in den Android-Einstellungen erlauben."
    }
    fun startLight(cid: String, morse: Boolean = false) {
        koppler = null; funk = null; mesh = null; licht = null; morsen = null; morseton = null
        problem = null
        lightFor = cid to morse
        if (androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
            android.content.pm.PackageManager.PERMISSION_GRANTED) shine() else lichtCamera.launch(Manifest.permission.CAMERA)
    }
    val lamp = remember { io.github.veritasx1.lichat.core.Licht.there(context) }
    val radio = remember { io.github.veritasx1.lichat.core.Bluetooth.there(context) }
    // Gone to another conversation while speaking: it ends there and waits where it belongs, to be heard and sent.
    LaunchedEffect(chatId()) {
        if (recording != null && chatId() != recordingFor) keepRecording()
        if (previewPlaying && chatId() != recordingFor) { media.stopPlaying(); previewPlaying = false }
    }
    var speakFor by remember { mutableStateOf<String?>(null) }           // asked for the microphone there
    val microphone = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) { problem = null; if (chatId() == speakFor) startRecording() } else problem = "LiChat darf das Mikrofon nicht benutzen – in den Android-Einstellungen erlauben."
    }
    // f097: a round video message – camera and microphone are asked for when it is opened
    var rounding by remember { mutableStateOf<String?>(null) }
    var roundGoing by remember { mutableStateOf(false) }; var roundProblem by remember { mutableStateOf<String?>(null) }
    val roundAllowed = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        if (granted.values.all { it }) { if (chatId() == speakFor) rounding = speakFor } else problem = "LiChat darf Kamera oder Mikrofon nicht benutzen – in den Android-Einstellungen erlauben."
    }
    val eye = remember { context.packageManager.hasSystemFeature(android.content.pm.PackageManager.FEATURE_CAMERA_ANY) }
    fun startRound() {
        problem = null
        previewQuiet(); voices.pause()
        val needed = arrayOf(Manifest.permission.CAMERA, Manifest.permission.RECORD_AUDIO)
        if (needed.all { androidx.core.content.ContextCompat.checkSelfPermission(context, it) == android.content.pm.PackageManager.PERMISSION_GRANTED }) rounding = chatId() else { speakFor = chatId(); roundAllowed.launch(needed) }
    }
    val actions = AttachmentActions(
        contact = { offered = it },
        group = { text -> account?.let { offerGroup(it, text) } },
        groupAsked = { text -> account?.links?.waits(text) == true },
        person = { user -> account?.let { Triple(it.display(user), it.picture(user), user == it.username) } },
        fullName = { user -> account?.addresses?.full(user) ?: user },
        elsewhere = { link -> account?.addresses?.elsewhere(link) == true },
        keyboardSticker = { uri -> keyboardSticker(uri) },
        load = { info -> account?.openAttachment(info) ?: throw LiChatException("kein Account") },
        uploading = { mid -> account?.uploads?.get(mid) },
        opening = { id -> account?.openings?.get(id) },
        speed = voices.speed,
        cycleSpeed = { voices.nextSpeed() },
        tick = { m -> chatId()?.let { cid -> account?.tick(cid, m) } },
        staged = staged,
        unstage = { index -> if (index in staged.indices) staged.removeAt(index) },
        openStaged = { index -> stagedOpen = index },
        sendStaged = ::sendStaged,
        waiting = stagedFor?.let { Hub.waiting[it] }.orEmpty(),
        unwait = { index -> stagedFor?.let { cid -> Hub.waiting[cid] = Hub.waiting[cid].orEmpty().filterIndexed { n, _ -> n != index } } },
        wordsBack = wordsBack?.takeIf { it.first == stagedFor }?.second, onWordsBack = { wordsBack = null },
        cancelUpload = { mid -> account?.cancelUpload(mid) },
        stopOpening = { id -> account?.large?.stop(id) },
        openOnce = { mid ->
            val acc = account; val cid = chatId()
            // One opening at a time: a double tap must not spend the picture on a second, failing call (Michelle c5efaa9).
            if (acc != null && cid != null && onceOpening == null) { onceOpening = mid; onceWords = acc.findMessage(cid, mid)?.optJSONObject("anhang")?.optString("beschreibung").orEmpty(); work({ acc.openOnce(cid, mid) }) { bytes, error ->
                onceOpening = null
                problem = error
                if (bytes != null) { onceSecret = acc.findMessage(cid, mid)?.optJSONObject("anhang")?.optBoolean("geheim") == true; oncePhoto = Triple(cid, mid, bytes) }
                Hub.changed()
            } }
        },
        plus = { sheet = true },
        micStart = {
            if (Telefon.busy) problem = "Du telefonierst gerade." else if (androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) ==
                android.content.pm.PackageManager.PERMISSION_GRANTED) startRecording() else { speakFor = chatId(); microphone.launch(Manifest.permission.RECORD_AUDIO) }
        },
        micStop = { send ->
            val mine = take
            val kept = recorded
            if (mine == null) previewQuiet()
            val once = recordOnce
            take = null
            recording = null
            recorded = null
            val acc = account
            val cid = recordingFor
            fun go(voice: Spoken) { var laid = false; if (acc != null && cid != null) sendUpload(acc, cid, {
                acc.sendAttachment(cid, voice.first, "Sprachnachricht.m4a", "audio/mp4", "sprache", voice.second, wave = voice.third, once = once, defer = true).also { laid = true }
            }) { _, error -> problem = error; if (error != null && !laid) unkept += Triple(cid, voice, once); Hub.changed() } }
            if (mine != null) mine.end(if (send) { spoken, why -> if (spoken != null) go(spoken) else problem = why } else null)
            else if (send && kept != null) go(kept)
        },
        open = { info ->
            val acc = account
            if (acc != null) {
                if (info.optString("art") == "sticker") stickerTapped = info      // 32c97057: keep it, take over its pack
                else if (info.optString("art") == "sprache" || info.optBoolean("rund") && page is Page.Chat) playVoice(info)       // in the info it has no circle to play in
                // Olaf 12.11. (Erika, a 67 MB APK): files that are neither pictures nor voice go through a file, never all in memory.
                // 8abf9eea: a photo opens the viewer at once (it loads itself, the preview shows meanwhile), with all the chat's photos
                else if (info.optString("art") == "bild") {
                    val cid = chatId()
                    val alle = cid?.let { c -> runCatching { acc.chat(c).getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it) } } }.getOrNull() }
                        ?.let { io.github.veritasx1.lichat.ui.fotosAus(it, info.optString("id")) { from -> if (from == acc.username) "Du" else acc.display(from) } }.orEmpty()
                    val stelle = alle.indexOfFirst { it.info?.optString("id") == info.optString("id") }
                    photo = if (stelle >= 0) alle to stelle else listOf(io.github.veritasx1.lichat.ui.Foto(info, fest = acc.stays(info.optString("id")))) to 0
                }
                else waitWork({
                        val cid = chatId()?.takeIf { acc.messageWith(it, info.optString("id")) != null }
                        media.fileFor(info).takeIf { acc.openAttachmentTo(info, it) }?.also { if (cid != null) stillThere(context, acc, cid, info) }
                    }) { file, error ->
                        problem = error
                        if (file != null) media.viewFile(file, info)?.let { problem = it }
                    }
            }
        },
        recording = recording.takeIf { chatId() == recordingFor },
        micPreview = {
            keepRecording()
        },
        recorded = recorded?.takeIf { chatId() == recordingFor }?.let { it.second to previewPlaying },
        recordRests = recordRests,
        micPause = { take?.let { mine -> mine.pause { if (take === mine) recordRests = mine.rests } } },
        recordWaits = recordWaits,
        recordOnce = recordOnce,
        onRecordOnce = { recordOnce = !recordOnce },
        previewToggle = {
            val kept = recorded
            if (previewPlaying) previewQuiet()
            else if (kept != null) { voices.pause(); media.play(kept.first) { previewPlaying = false }; previewPlaying = true }
        },
        playing = voices.now?.id,
        paused = voices.paused,
        progress = { voices.progress() },
        seek = { fraction -> voices.seek(fraction) },
        show = { surface -> voices.show(surface) },
        videoShape = { voices.shape() },
        keepVoice = { mid -> val acc = account; val cid = chatId(); if (acc != null && cid != null) work({ acc.keepVoice(cid, mid) }) { _, error -> problem = error; Hub.changed() } },
        retry = { mid ->
            val acc = account
            val cid = chatId()
            if (acc != null && cid != null) {
                // f020: a planned one goes now; everything else is sent again
                val job = { if (acc.findMessage(cid, mid)?.optString("status") == "geplant") acc.sendPlannedNow(cid, mid) else if (acc.fedi.isFedi(cid)) acc.fedi.retry(cid, mid) else acc.retry(cid, mid) }
                val done = { _: JSONObject?, error: String? -> problem = error; Hub.changed() }
                val m = acc.findMessage(cid, mid); if (isLarge(m)) largeWork(job, done) else if (m?.has("anhang") == true) uploadWork(job, done) else work(job, done)
            }
        },
        typing = {
            val acc = account
            val cid = chatId()
            if (acc != null && cid != null && acc.typingIndicator) work({ acc.typing(cid) }) { _, _ -> }
        },
    )
    var receipts by remember { mutableStateOf(account?.readReceipts ?: false) }
    var hintsOn by remember { mutableStateOf(account?.hints?.wanted ?: true) }
    var typingOn by remember { mutableStateOf(account?.typingIndicator ?: false) }
    var linkCode by remember { mutableStateOf<String?>(null) }
    var linkNumber by remember { mutableStateOf<Pair<String, String>?>(null) }     // new device: (number, account) to compare (6c9e0340)
    var linked by remember { mutableStateOf(false) }          // just now, on either side: said once
    var numberSame by remember { mutableStateOf(false) }          // … and the person said so here
    val sameSaid = remember { java.util.concurrent.atomic.AtomicBoolean() }          // the same for the thread that waits
    var connecting by remember { mutableStateOf(false) }
    val connectStopped = remember { java.util.concurrent.atomic.AtomicBoolean() }
    androidx.compose.runtime.DisposableEffect(Unit) { onDispose { connectStopped.set(true) } }          // closed is broken off
    LaunchedEffect(problem) { if (problem == io.github.veritasx1.lichat.core.CONFIRM_FIRST) { problem = account?.backups?.shutBecause(); Hub.askDevices = true } }          // whatever was to be sent
    var linkRequest by remember { mutableStateOf<Account.LinkRequest?>(null) }      // existing device: somebody wants to join
    var nameSuggestions by remember { mutableStateOf<List<String>>(emptyList()) }   // a taken user name: free ones (ebc3d629)
    var devices by remember { mutableStateOf<List<Account.OwnDevice>?>(null) }
    var linking by remember { mutableStateOf<String?>(null) }
    fun requestLink(acc: Account, code: String) {
        linking = "Warte auf das neue Gerät …"
        deviceProblem = null
        waitWork({ acc.requestLink(code) }) { request, error -> linking = if (request != null) "Zahl vergleichen …" else null; deviceProblem = error; linkRequest = request }
    }

    // Pressing answers at once like iOS (card f97a1bd3): small buttons dim, rows turn grey (systemGray4), both fade back.
    CompositionLocalProvider(LocalPalette provides colors, androidx.compose.foundation.LocalIndication provides
        remember(colors) { li.material.LiDruckAnzeige(colors.pressed, dark) }) {
        val acc = account
        // Over whatever is there: my own Mastodon account wants something (3f187e40).
        val lookForUpdate: () -> Unit = {
            updateHinweis = UPDATE_SUCHT
            waitWork({ li.aktualisierung.LiUpdate.suchen() }) { stand, error ->
                updateHinweis = when {
                    error != null -> "Keine Verbindung zu lisoftware.de"
                    stand == null -> "LiChat ${BuildConfig.VERSION_NAME} ist aktuell."
                    else -> null          // the row turns into the update itself
                }
            }
        }
        // 486923f5: off – a preview on offer goes at once; and a new look, if LiChat looks by itself
        val switchPreviews: (Boolean) -> Unit = { on ->
            previewsOn = on; Settings.setPreviews(context, on); updateHinweis = null
            waitWork({ li.aktualisierung.LiUpdate.umgeschaltet(); if (updatesAn) li.aktualisierung.LiUpdate.suchen() }) { _, _ -> }
        }
        @Composable
        fun UpdateOver() {
            val now = io.github.veritasx1.lichat.ui.UpdateStand.now
            if (page != Page.Settings && (now.phase != li.aktualisierung.LiUpdate.Phase.RUHE || now.fehler != null)) io.github.veritasx1.lichat.ui.UpdateKarte(now,
                onAgain = { li.aktualisierung.LiUpdate.los() }, onClose = { li.aktualisierung.LiUpdate.fehlerGesehen() })
            if (page == Page.List && !updatesAsked && !explaining && BuildConfig.UPDATE_QUELLE.isNotEmpty()) io.github.veritasx1.lichat.ui.UpdateFrage({ updatesAsked = true }) { on -> updatesAsked = true; updatesAn = on; Settings.setUpdates(context, on) }
            // the settings show a newer version without being asked
            LaunchedEffect(page) { if (page == Page.Settings && updatesAn && BuildConfig.UPDATE_QUELLE.isNotEmpty() && li.aktualisierung.LiUpdate.zustand.stand == null) waitWork({ li.aktualisierung.LiUpdate.suchen() }) { _, _ -> } }
        }
        @Composable
        fun MastoOver() {
            li.material.LiErscheinen(flow.signingIn) {
                androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier.liBlattFlaeche().fillMaxSize()) {
                    io.github.veritasx1.lichat.ui.MastoLoginScreen(flow.typed, flow.busy, flow.problem, remember { io.github.veritasx1.lichat.core.Masto.servers(context) }, onBack = { flow.close() }, onBegin = { flow.begin(it) })
                }
            }
            flow.Cards { page = it }
        }
        if (acc == null && masto != null && !joining && scannedInvite == null) {
            if (locked) { io.github.veritasx1.lichat.ui.LockScreen { (context as? MainActivity)?.unlock() }; return@CompositionLocalProvider }
            LaunchedEffect(Unit) { if (!Settings.explained(context)) explaining = true }
            Navigation(page, onBack = { page = it }) { p -> when (p) {
                is Page.Chat, is Page.Info -> flow.Conversation(masto, p, version) { page = it }
                Page.New, Page.NewMasto -> NewOnMasto(flow, masto, version) { page = it }
                is Page.Tone -> TonePage(p, null, masto, version, onOwn = { cid, id -> flow.work { masto.setTone(cid, id) } }) { page = parent(p)!! }
                Page.Requests -> io.github.veritasx1.lichat.ui.RequestsScreen(emptyList(), flow.busy, flow.problem, { flow.problem = null }, onBack = { page = Page.List }, onAccept = {}, onDecline = { _, _ -> },
                    fedi = remember(version) { io.github.veritasx1.lichat.ui.mastoRequests(masto) }, onFedi = { request, answer -> flow.answerRequest(masto, request, answer) })
                is Page.Link, is Page.Write -> LaunchedEffect(Unit) { page = Page.List }
                Page.Backup -> LaunchedEffect(Unit) { page = Page.Settings }          // only of a LiChat account
                Page.Look -> io.github.veritasx1.lichat.ui.LookScreen(appearance, colorsId, darkWanted, onAppearance = { appearance = it; Settings.setAppearance(context, it) },
                    onColors = { colorsId = it; Settings.setColors(context, it) }, onBack = { page = Page.Settings })
                Page.Seen -> LaunchedEffect(Unit) { page = Page.Settings }          // only with a LiChat account
                Page.Settings -> io.github.veritasx1.lichat.ui.MastoOnlySettings(masto, version, flow.busy, flow.problem, { flow.problem = null }, onBack = { page = Page.List }, look = io.github.veritasx1.lichat.ui.lookName(context, appearance, colorsId), onLook = { page = Page.Look }, onTone = { page = Page.Tone(null, it) },
                    preview = preview, onPreview = { preview = it; Settings.setPreview(context, it) }, lock = lockOn, lockPossible = Settings.lockPossible(context),
                    onLock = { on -> lockOn = on; Settings.setLock(context, on); (context as? MainActivity)?.applyOverview() }, updates = updatesAn.takeIf { BuildConfig.UPDATE_QUELLE.isNotEmpty() },
                    onUpdates = { on -> updatesAn = on; Settings.setUpdates(context, on) }, previews = previewsOn, onPreviews = switchPreviews, appVersion = BuildConfig.VERSION_NAME, updateRow = { io.github.veritasx1.lichat.ui.UpdateSuche(updateHinweis, lookForUpdate) { li.aktualisierung.LiUpdate.los() } }, onSignIn = { flow.open(masto.me.address) }, onLeave = { flow.card = "abmelden" },
                    onUnblock = { whom -> flow.work { masto.block(whom, false) } }, onJoin = { beginning = io.github.veritasx1.lichat.ui.Beginning.Invitation; joining = true })
                Page.List -> ChatList(null, version, seen, masto.trouble, unrestricted, onOpen = { page = Page.Chat(it) }, onNew = { page = Page.New }, onSettings = { page = Page.Settings }, onRequests = { page = Page.Requests },
                    onUnrestrict = { askBattery() }, notifying = notifying, onNotifications = { openNotificationSettings() }, onAction = { cid, action -> flow.rowAction(masto, cid, action) },
                    failed = flow.problem, onFailedSeen = { flow.problem = null }, masto = masto)
            } }
            MastoOver()
            li.material.LiErscheinen(needsAccount, li.material.LiAuftrittArt.DIALOG) { named ->
                io.github.veritasx1.lichat.ui.MastoCard(named.title, named.text, null, false, listOf("Einladung eintragen" to { needsAccount = null; beginning = io.github.veritasx1.lichat.ui.Beginning.Invitation; joining = true }), onClose = { needsAccount = null }, close = "Später")
            }
            UpdateOver()
            li.material.LiErscheinen(explaining, li.material.LiAuftrittArt.DIALOG) { Explain(onContinue = {
                explaining = false
                Settings.setExplained(context)
                if (Build.VERSION.SDK_INT >= 33) notifications.launch(Manifest.permission.POST_NOTIFICATIONS) else askBattery()
            }, onLater = { explaining = false; Settings.setExplained(context) }) }
            return@CompositionLocalProvider
        }
        if (acc == null && !joining && scannedInvite == null && linkCode == null && beginning != io.github.veritasx1.lichat.ui.Beginning.Invitation && beginning != io.github.veritasx1.lichat.ui.Beginning.Linking) {
            if (beginning == io.github.veritasx1.lichat.ui.Beginning.Server) io.github.veritasx1.lichat.ui.ServerScreen(onBack = { beginning = io.github.veritasx1.lichat.ui.Beginning.Start },
                onGuide = { runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(io.github.veritasx1.lichat.ui.SERVER_GUIDE))) } }, onRuns = { beginning = io.github.veritasx1.lichat.ui.Beginning.Invitation })
            else if (beginning == io.github.veritasx1.lichat.ui.Beginning.Backup) io.github.veritasx1.lichat.ui.RestoreScreen(Sicherungen.file?.let { file -> remember(file) { file.name.ifEmpty { "Datei" } } },
                Sicherungen.doing == Sicherungen.Doing.Restoring, Sicherungen.progress, Sicherungen.problem, onBack = { Sicherungen.forget(); beginning = io.github.veritasx1.lichat.ui.Beginning.Start },
                onFile = { runCatching { backupFile.launch(arrayOf("*/*")) }.onFailure { Sicherungen.problem = "Android zeigt gerade keine Dateien" } },
                onRestore = { typed -> Sicherungen.file?.let { Sicherungen.restore(context, vault, it, typed) } })
            else io.github.veritasx1.lichat.ui.StartScreen(remember(waitingLink) { waitingLink?.let { io.github.veritasx1.lichat.core.WaitingLink.named(it) } }, problem, onDrop = { dropLink() }) { way -> problem = null; linkNote = null; if (way == io.github.veritasx1.lichat.ui.Beginning.Mastodon) flow.open() else beginning = way }
            li.material.LiErscheinen(Sicherungen.differs, li.material.LiAuftrittArt.DIALOG) { (found, typed) ->
                io.github.veritasx1.lichat.ui.ListsDifferCard(found.message.orEmpty(), onCancel = { Sicherungen.differs = null },
                    onLink = { Sicherungen.forget(); beginning = io.github.veritasx1.lichat.ui.Beginning.Linking }.takeIf { found.canLink },
                    onAlone = { Sicherungen.differs = null; Sicherungen.file?.let { Sicherungen.restore(context, vault, it, typed, alone = true) }; Unit }.takeIf { found.canAlone })
            }
            MastoOver()
            return@CompositionLocalProvider
        }
        if (acc == null) {
            SetupScreen(busy, problem, linkCode, linkNumber = linkNumber, numberSame = numberSame, onNumberSame = { numberSame = true; sameSaid.set(true) }, suggestions = nameSuggestions, scannedInvite = scannedInvite,
                onNoInvitation = { noInvitation(it) }, note = linkNote.takeIf { waitingLink != null },
                onBack = { problem = null; linkNote = null; scannedInvite = null; joining = false; beginning = io.github.veritasx1.lichat.ui.Beginning.Start }, startLinking = beginning == io.github.veritasx1.lichat.ui.Beginning.Linking,
                onScanInvite = { problem = null; startScan("einladung") }, onHearInvite = { startHearing("einladung") },
                onLink = { server ->
                    // A second device (card da5cbfcb): show a code, wait for the other device to accept it, then sign in.
                    problem = null
                    work({ io.github.veritasx1.lichat.core.NewLink(server) }) { link, error ->
                        problem = error
                        if (link == null) return@work
                        linkCode = link.code
                        busy = true; numberSame = false; sameSaid.set(false)
                        val stopped = { linkCode != link.code }
                        waitWork({
                            val number = link.agree(stopped = stopped)
                            Handler(Looper.getMainLooper()).post { if (!stopped()) linkNumber = number to link.username }
                            link.awaitPerson(stopped = stopped) { sameSaid.get() }
                            Account.linkFinish(Hub.folder(context), link, "Android", stopped = stopped) { vault.create(Hub.folder(context)) }
                        }) { created, failed ->
                            if (created == null && stopped()) return@waitWork
                            busy = false
                            problem = failed
                            linkNumber = null
                            linkCode = null                 // used up, however it ended
                            if (created != null) {
                                linked = true
                                Hub.account = created
                                account = created
                                runCatching { LiChatService.start(context) }
                                if (!Settings.explained(context)) explaining = true
                            }
                        }
                    }
                },
                onLinkCancel = { linkCode = null; linkNumber = null; busy = false; problem = null }) { server, invite, name, first, last ->
                busy = true
                problem = null
                nameSuggestions = emptyList()
                work({
                    try {
                        Account.register(Hub.folder(context), server, invite, name) { vault.create(Hub.folder(context)) }
                            .also { if (first.isNotEmpty() || last.isNotEmpty()) it.setName(first, last) }
                    } catch (e: LiChatException) {
                        if (e.suggestions.isNotEmpty()) { nameSuggestions = e.suggestions; throw LiChatException("„$name“ ist schon vergeben. Frei wären:") }
                        throw e
                    }
                }) { created, error ->
                    busy = false
                    problem = error
                    if (created != null) {
                        Hub.account = created
                        account = created
                        runCatching { LiChatService.start(context) }
                        if (!Settings.explained(context)) explaining = true
                        // invited by someone (Olaf 10.10.): they are a contact at once, and their conversation is open – „direkt loslegen“
                        created.invitedBy?.let { inviter ->
                            work({ created.addContact(inviter); created.chatWith(inviter) }) { cid, _ -> Hub.changed(); if (cid != null) page = Page.Chat(cid) }
                        }
                    }
                }
            }
            if (scanning) io.github.veritasx1.lichat.ui.QrScanner { text ->
                scanning = false
                val invite = text?.let { Account.parseInviteUri(it) }
                if (invite != null) scannedInvite = invite else if (text != null && io.github.veritasx1.lichat.core.WaitingLink.named(text) != null) noInvitation(text) else if (text != null) problem = "Das ist keine LiChat-Einladung. Bitte die Person, die dich einlädt, um einen neuen Code."
            }
            li.material.LiErscheinen(hearing, li.material.LiAuftrittArt.DIALOG) { kind ->
                io.github.veritasx1.lichat.ui.TonEmpfangen(kind, onAccept = { hearing = null; scannedInvite = Account.parseInviteUri(it.link) }, onClose = { hearing = null })
            }
            return@CompositionLocalProvider
        }
        if (locked) {
            io.github.veritasx1.lichat.ui.LockScreen { (context as? MainActivity)?.unlock() }
            return@CompositionLocalProvider
        }
        LaunchedEffect(Unit) { if (!Settings.explained(context)) explaining = true }
        // behind the ⊕ menu the chat is drawn soft like iOS (Michelle 38b5c1e) – Android 12+, older ones only fade it
        // while we talk the green bar is on top, and everything else begins below it (1ce3a760)
        val talking = Telefon.now?.takeIf { it.phase != "vorbei" && it.phase != "klingelt" }
        val below = if (talking == null) androidx.compose.ui.Modifier else androidx.compose.ui.Modifier.windowInsetsPadding(androidx.compose.foundation.layout.WindowInsets.statusBars).padding(top = io.github.veritasx1.lichat.ui.CALL_BAR.dp)
        androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier.fillMaxSize().then(below).then(if (sheet) androidx.compose.ui.Modifier.blur(16.dp) else androidx.compose.ui.Modifier)) {
        Navigation(page, onBack = { page = it }) { p -> when (p) {
            Page.List -> ChatList(acc, version, seen, serverProblem, unrestricted,
                onOpen = { page = Page.Chat(it) }, onNew = { problem = null; askedNote = null; groupOpen = false; page = Page.New }, onSettings = { deviceProblem = null; page = Page.Settings },
                onRequests = { problem = null; page = Page.Requests }, onJoining = { joiningOpen = true },
                onStatus = { statusOf = it }, onHideStatus = { statusCard = "@$it" },
                onNewStatus = {
                    if (acc.status.people().isEmpty()) problem = "Einen Status sehen Personen, mit denen du schon ein Einzelgespräch hast. Schreib erst jemandem."
                    else { problem = null; statusNew = true }
                },
                onUnrestrict = { askBattery() }, notifying = notifying, onNotifications = { openNotificationSettings() },
                masto = masto, onAction = { cid, action ->
                    if (masto != null && io.github.veritasx1.lichat.core.isMastoId(cid)) flow.rowAction(masto, cid, action) else work({
                        when (action) {
                            "anheften" -> acc.pin(cid, true); "loesen" -> acc.pin(cid, false)
                            "ungelesen" -> acc.markUnread(cid); "gelesen" -> acc.markRead(cid)
                            "stumm" -> acc.mute(cid, true); "laut" -> acc.mute(cid, false)
                            "archivieren" -> { acc.archive(cid, true); Notifications.cancel(context, cid) }; "ausarchiv" -> acc.archive(cid, false)
                            "loeschen" -> acc.deleteChat(cid); "wiederherstellen" -> acc.restore(cid); "endgueltig" -> acc.purge(cid)
                        }
                    }) { _, error -> problem = error; Hub.changed() }
                }, onShare = { user, sound -> share(acc, user, sound) },
                failed = problem ?: flow.problem, onFailedSeen = { problem = null; flow.problem = null })
            Page.NewMasto -> masto?.let { NewOnMasto(flow, it, version) { page = it } }
            is Page.Chat -> if (masto != null && io.github.veritasx1.lichat.core.isMastoId(p.cid)) flow.Conversation(masto, p, version) { page = it } else {
                // opened = read (2e35e6a3); so is what came while LiChat was in the background, once it is back on the screen
                WhileLookedAt(version, p.cid) {
                    Notifications.cancel(context, p.cid); Notifications.cancelAsking(context, p.cid)          // the bar asks there
                    seen[p.cid] = synchronized(acc.lock) { acc.chat(p.cid).getJSONArray("messages").length() }
                    // On screen = read (only reported with read receipts on, card db70d358).
                    // read up to here on all my devices; receipts only if on for this chat (inside markRead)
                    work({ acc.markRead(p.cid) }) { began, _ -> if (began == true) Hub.changed() }
                }
                // the bar in the conversation says it – and it is not to come back in red once that is settled
                LaunchedEffect(problem, version) { if (problem != null && problem == acc.lists.question(p.cid)?.text) problem = null }
                ChatScreen(acc, p.cid, version, problem,
                    sound = if (tells(p.cid) != null) null else if (ruf == p.cid) io.github.veritasx1.lichat.ui.rufModus(acc, mic = may(Manifest.permission.RECORD_AUDIO), funk = if (radio && shown("rundruf_bluetooth")) io.github.veritasx1.lichat.core.Bluetooth.allowed(context) else null,
                            mesh = if (shown("rundruf_meshtastic")) meshRadio else "", onChanged = { Hub.changed() }, onClose = { ruf = null }, onLight = if (lamp) ({ ruf = null; afterLight = true; startLight(p.cid, morse = true) }) else null)
                        else if (koppler == p.cid) io.github.veritasx1.lichat.ui.tonModus(acc, p.cid, onChanged = { Hub.changed() }, onClose = { koppler = null })
                        else if (funk == p.cid) io.github.veritasx1.lichat.ui.funkModus(acc, p.cid, onChanged = { Hub.changed() }, onClose = { funk = null })
                        else if (mesh == p.cid) io.github.veritasx1.lichat.ui.funkModus(acc, p.cid, onChanged = { Hub.changed() }, onClose = { mesh = null }, radio = meshRadio)
                        else if (licht == p.cid) io.github.veritasx1.lichat.ui.lichtModus(acc, p.cid, onChanged = { Hub.changed() }, onClose = { licht = null })
                        else if (morsen == p.cid) io.github.veritasx1.lichat.ui.morseModus(acc, p.cid, onChanged = { Hub.changed() }, onClose = { morsen = null; if (afterLight) { afterLight = false; startCalls(p.cid) } })
                        else if (morseton == p.cid) io.github.veritasx1.lichat.ui.morseModus(acc, p.cid, onChanged = { Hub.changed() }, onClose = { morseton = null }, ton = true) else null,
                    onPhone = if (acc.phone.partner(p.cid) != null) ({ video -> if (Telefon.busy) AnrufActivity.show(context) else AnrufActivity.show(context, p.cid, video) }) else null,
                    onCall = if (p.cid == io.github.veritasx1.lichat.core.CALLS) ({ startCalls(p.cid) }) else null,
                    onListen = { way -> when (way) { "licht" -> startLight(p.cid); "morselicht" -> startLight(p.cid, morse = true); "morseton" -> startSound(p.cid, morse = true); else -> startSound(p.cid) } },
                    offerSound = if (offline && soundOn && acc.soundPossible(p.cid)) ({ startSound(p.cid) }) else null,
                    offerRadio = if (radio && acc.soundPossible(p.cid, "funk")) ({ startRadio(p.cid) }) else null,
                    onDevices = { Hub.askDevices = true },
                    onAnew = { old -> work({ acc.backups.beginAnew(old) }) { cid, error -> problem = error; if (cid != null) page = Page.Chat(cid); Hub.changed() } },
                    onWrite = { name -> work({ acc.chatWith(name) }) { cid, error -> problem = error; Hub.changed(); if (cid != null) page = Page.Chat(cid) } },
                    decide = { step -> work({
                        step(acc)
                        acc.resendFailed()          // what was written meanwhile stands there as „Nicht gesendet“
                    }) { _, error -> problem = error; Hub.changed() } },
                    onBack = { page = parent(p)!! }, onInfo = { page = Page.Info(p.cid, p.from) },
                    onSend = { text, replyTo -> val begun = acc.draft(p.cid); var laid = false; sendWork(acc, p.cid, {
                        if (acc.fedi.isFedi(p.cid)) return@sendWork acc.fedi.send(p.cid, text, begun, defer = true).also { laid = true }
                        val quote = acc.draftQuote(p.cid)                // f036: a private answer to a group message
                        acc.send(p.cid, text, replyTo, quote = quote, begun = begun, defer = true).also { laid = true; if (quote != null) acc.setDraftQuote(p.cid, null) }
                    }) { _, error -> problem = error; if (error != null && !laid) wordsBack = p.cid to text; Hub.changed() } },
                    replyAsked = photoReply, onReplyTaken = { photoReply = null },
                    more = io.github.veritasx1.lichat.ui.MoreActions(
                        forward = forward@{ mid, to ->
                            val m = acc.findMessage(p.cid, mid)
                            if (acc.fileNames == null && m?.optJSONObject("anhang")?.let { it.optString("art") == "datei" && !io.github.veritasx1.lichat.core.Anhangart.isMedia(it.optString("mime")) } == true) { unnamed += { largeWork({ acc.forward(p.cid, mid, to) }) { _: JSONObject?, error: String? -> problem = error; Hub.changed() } }; return@forward }
                            val job = passOn(acc, p.cid, mid, to)
                            val done = { _: JSONObject?, error: String? -> problem = error; Hub.changed() }
                            if (isLarge(m)) largeWork(job, done) else if (m?.has("anhang") == true) uploadWork(job, done)
                            else sendWork(acc, to, { acc.forward(p.cid, mid, to, defer = true) }) { _, error -> problem = error; Hub.changed() }
                        },
                        pin = { mid -> work({ acc.pinMessage(p.cid, mid) }) { _, error -> problem = error; Hub.changed() } },
                        keepSticker = { info -> work({ acc.keepSticker(info) }) { _, error -> problem = error; Hub.changed() } },
                        star = { mid, on -> work({ acc.star(p.cid, mid, on) }) { _, error -> problem = error; Hub.changed() } },
                        privateReply = { m ->
                            // cc59e60b: without a conversation yet it begins with the first message, not with the tap
                            val person = m.optString("from"); problem = null
                            lookWork({ runCatching {
                                val quote = JSONObject().put("from", m.optString("from")).put("text", if (m.has("frist")) io.github.veritasx1.lichat.core.Vanishing.WILL_GO else io.github.veritasx1.lichat.core.describe(m).take(120))
                                    .put("gruppe", acc.title(p.cid))
                                val to = acc.directWith(person)
                                if (to != null) acc.setDraftQuote(to, quote)
                                Triple(to, acc.blocked.has(person), quote.toString())
                            } }) { looked ->
                                val found = looked?.getOrNull(); problem = looked?.exceptionOrNull()?.let(::plainly); Hub.changed()
                                if (found != null && page == p) { if (found.first != null) page = Page.Chat(found.first!!) else Page.Write(person, p.cid, found.third).let { if (found.second) unblocking = it to p else page = it } }
                            }
                        },
                        share = { m ->
                            // f056: into another app – text as text, an attachment as its file (only LiChat's cache, shared once)
                            waitWork({
                                m.optJSONObject("anhang")?.let { info ->
                                    val file = Klartext.file(context, info); val there = acc.messageWith(p.cid, info.optString("id")) != null
                                    when (acc.openInto(info, file)) {
                                        Account.Opened.Already -> throw LiChatException("Der Anhang wird gerade schon geladen")
                                        Account.Opened.Stopped -> throw LiChatException("Laden abgebrochen")
                                        Account.Opened.Done -> { }
                                    }
                                    if (there) stillThere(context, acc, p.cid, info)
                                    androidx.core.content.FileProvider.getUriForFile(context, "${context.packageName}.dateien", file) to info.optString("mime", "application/octet-stream")
                                }
                            }) { found, error ->
                                problem = error
                                val intent = Intent(Intent.ACTION_SEND)
                                if (found != null) intent.setType(found.second).putExtra(Intent.EXTRA_STREAM, found.first).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                                    .also { m.optString("text").takeIf { t -> t.isNotBlank() }?.let { t -> it.putExtra(Intent.EXTRA_TEXT, io.github.veritasx1.lichat.core.formatted(t).first) } }
                                else intent.setType("text/plain").putExtra(Intent.EXTRA_TEXT, io.github.veritasx1.lichat.core.formatted(m.optString("text")).first)
                                if (error == null) runCatching { context.startActivity(Intent.createChooser(intent, null)) }
                            }
                        },
                        textFile = { text -> var lost = false; sendUpload(acc, p.cid, { try { acc.sendAttachment(p.cid, text.toByteArray(), "Text.txt", "text/plain", "datei", defer = true) }
                            catch (e: Exception) { runCatching { if (acc.draft(p.cid).isBlank()) acc.setDraft(p.cid, text) }; lost = true; throw e } }) { _, error -> problem = error; if (lost) wordsBack = p.cid to text; Hub.changed() } },          // nothing typed is lost
                    ),
                    onSendWith = { text, replyTo, silent, later, effect ->
                        Hub.lookAgain()
                        val begun = acc.draft(p.cid); var laid = false
                        sendWork(acc, p.cid, { acc.send(p.cid, text, replyTo, silent = silent, later = later, effect = effect, begun = begun, defer = true).also { laid = true } }) { _, error -> problem = error; if (error != null && !laid) wordsBack = p.cid to text; Hub.changed() } },
                    actions = actions,
                    onVote = { mid, choice -> work({ acc.vote(p.cid, mid, choice) }) { _, error -> problem = error; Hub.changed() } },
                    onEndPoll = { mid -> work({ acc.endPoll(p.cid, mid) }) { _, error -> problem = error; Hub.changed() } },
                    onReact = { mid, emoji -> amendWork(acc, p.cid, { acc.react(p.cid, mid, emoji, defer = true) }) { _, error -> problem = error; Hub.changed() } },
                    onEdit = { mid, text -> amendWork(acc, p.cid, { acc.edit(p.cid, mid, text, defer = true) }) { _, error -> problem = error; Hub.changed() } },
                    onUnsend = { mid -> amendWork(acc, p.cid, { acc.unsend(p.cid, mid, defer = true) }) { _, error -> problem = error; Hub.changed() } },
                    onDelete = { mid -> work({ acc.deleteMessage(p.cid, mid) }) { _, error -> problem = error; Hub.changed() } })
            }
            Page.New -> {
                // 89aae55d (Olaf 10.10.): someone new by QR code or PIN, someone known by a tap – straight into the conversation.
                fun openWith(job: () -> String) = work({ orAsk { acc.chatWith(job()) } }) { cid, error ->
                    problem = error
                    Hub.changed()
                    if (cid != null) page = Page.Chat(cid)
                }
                if (groupOpen) {
                    io.github.veritasx1.lichat.ui.NewGroup(remember(version) { acc.knownPeople().map { it to acc.display(it) } }, problem, newGroupPicture != null, makingGroup,
                        onPicture = { newGroupPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                        onCancel = { groupOpen = false; problem = null; newGroupPicture = null }) { names, title ->
                        problem = null; makingGroup = true; val picture = newGroupPicture
                        work({
                            val cid = orAsk { acc.start(names, title) }
                            // the group is there all the same
                            cid to picture?.let { runCatching { acc.setGroupPicture(cid, it) }.exceptionOrNull()?.let(::plainly) }
                        }) { made, error ->
                            makingGroup = false; problem = made?.second ?: error; Hub.changed()
                            if (made != null) { val here = groupOpen && page == Page.New; groupOpen = false; newGroupPicture = null; if (here) page = Page.Chat(made.first) }
                        }
                    }
                    return@Navigation
                }
                LaunchedEffect(Unit) { work({ acc.askInviting() }) { _, _ -> Hub.changed() } }       // without a connection: what it said last
                NewMessage(problem, onNotes = { work({ acc.openNotes() }) { cid, error -> problem = error; Hub.changed(); if (cid != null && page == Page.New) page = Page.Chat(cid) } }, onGroup = { problem = null; askedNote = null; newGroupPicture = null; groupOpen = true }, onMasto = masto?.let { { page = Page.NewMasto } }, whoInvites = remember(version) { acc.inviting }.takeIf { !it.may }?.let { io.github.veritasx1.lichat.ui.whoInvites(it.operators.map(acc::display)) }, fediBusy = answering, onFedi = if (!remember(version) { acc.fedi.ready }) null else ({ address, text ->
                    problem = null; askedNote = null; answering = true
                    work({
                        val cid = acc.fedi.start(acc.fedi.search(address))
                        cid to runCatching { acc.fedi.send(cid, text) }.exceptionOrNull()?.let(::plainly)
                    }) { made, error -> answering = false; problem = made?.second ?: error; Hub.changed(); if (made != null && page == Page.New) page = Page.Chat(made.first) }
                }), note = askedNote, onGroupLink = { text -> problem = null; askedNote = null; offerGroup(acc, text) }, onAddress = { typed -> problem = null; askedNote = null; openWith { acc.requests.nameOf(typed) } }, onCancel = { page = Page.List }, people = remember(version) { acc.knownPeople().map { it to acc.display(it) } },
                    onScan = { problem = null; startScan("kontakt") }, onHear = { startHearing("kontakt") },
                    onMyCode = { share(acc, null, false) }, onShare = { user, sound -> share(acc, user, sound) }, onLink = { offered = it },
                    onCalls = { problem = null; work({ acc.callsOpen() }) { cid, error -> problem = error; Hub.changed(); if (cid != null) page = Page.Chat(cid) } },
                    onPin = { pin -> problem = null; openWith { acc.redeemPin(pin) } },
                    onPick = { user -> openWith { user } },
                    onInvite = { inviting = null; invitingOpen = true; work({ acc.newInvite() }) { made, error -> problem = error; if (made != null) inviting = made else invitingOpen = false } },
                    onAttach = { names, text -> if (!attaching) {
                        problem = null; askedNote = null; attaching = true
                        work({ orAsk {
                            val cid = acc.chatWithAll(names.map { if ('@' in it) acc.requests.nameOf(it) else it })
                            if (text.isNotBlank()) acc.setDraft(cid, listOf(acc.draft(cid), text).filter { it.isNotBlank() }.joinToString("\n"))
                            cid
                        } }) { cid, error ->
                            attaching = false; problem = error; Hub.changed()
                            if (cid != null && page == Page.New) { sheetFor = cid; page = Page.Chat(cid) }
                        }
                    } }) { names, text ->
                    if (!attaching) {
                        problem = null; askedNote = null; attaching = true
                        work({ orAsk { acc.chatWithAll(names.map { if ('@' in it) acc.requests.nameOf(it) else it }) }.let { it to acc.send(it, text, defer = true) } }) { made, error ->
                            attaching = false; problem = error; Hub.changed()
                            if (made != null) { if (page == Page.New) page = Page.Chat(made.first); sendWork(acc, made.first, { made.second }) { _, failed -> problem = failed; Hub.changed() } }
                        }
                    }
                }
            }
            is Page.Info -> if (masto != null && io.github.veritasx1.lichat.core.isMastoId(p.cid)) flow.Conversation(masto, p, version) { page = it } else {
                fun groupWork(job: () -> Unit) = work(job) { _, error -> problem = error; Hub.changed() }
                Details(acc, p.cid, version, failed = problem, onFailedSeen = { problem = null }, onBack = { page = parent(p)!! }, onRemove = { name -> groupWork { acc.remove(p.cid, listOf(name)) } },
                    group = GroupActions(
                        rename = { name -> groupWork { acc.rename(p.cid, name) } },
                        picture = { groupPictureFor = p.cid; picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                        add = { names -> groupWork { acc.add(p.cid, names) } },
                        mute = { on -> groupWork { acc.mute(p.cid, on) } },
                        archive = { on -> groupWork { acc.archive(p.cid, on) } },
                        tone = { group -> page = Page.Tone(p.cid, group, p.from) },
                        write = { person ->
                            problem = null
                            lookWork({ acc.directWith(person) to acc.blocked.has(person) }) { found ->
                                if (found != null && page == p) { if (found.first != null) page = Page.Chat(found.first!!, p.cid) else Page.Write(person, p.cid).let { if (found.second) unblocking = it to p else page = it } }
                            }
                        },
                        receipts = { on -> groupWork { acc.setReceiptsFor(p.cid, on) } },
                        vanish = { seconds -> groupWork { acc.vanishing.set(p.cid, seconds) } },
                        block = { person, on -> groupWork { acc.block(person, on) } },
                        openAttachment = { info -> actions.open(info) },
                        openLink = { url -> runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } },
                        contactPicture = { person -> contactPictureFor = person; picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                        resetContactPicture = { person -> groupWork { acc.setContactPicture(person, null) } },
                        link = { problem = null; page = Page.Link(p.cid) },
                        leave = { next -> groupWork { acc.leave(p.cid, next) }; page = Page.Chat(p.cid) },
                        admin = { person, on -> groupWork { if (on) acc.roles.make(p.cid, person) else acc.roles.take(p.cid, person) } },
                        rules = { adds, names -> groupWork { acc.roles.set(p.cid, everybodyAdds = adds, everybodyNames = names) } },
                        endRoles = { groupWork { acc.roles.end(p.cid) } },
                        share = { person -> share(acc, person, false) },
                        fediBlock = { whom, on, who -> groupWork { acc.fedi.block(whom, on, who) } },
                    ))
            }
            is Page.Write -> {
                var quote by androidx.compose.runtime.saveable.rememberSaveable(p) { mutableStateOf(p.quote) }          // null once it was closed with ✕
                /** The conversation begins (or is there: they wrote first); [words] are kept in it before the page goes there. */
                fun begin(words: String, more: (String) -> JSONObject?, then: (String, JSONObject?) -> Unit) {
                    if (attaching) return
                    problem = null; attaching = true; firstWords[p.user] = words
                    work({ orAsk { acc.chatWith(p.user) }.let { it to more(it) } }) { made, error ->
                        attaching = false; problem = error; Hub.changed()
                        if (made != null) { begunWith = p.user; firstWords.remove(p.user); if (page == p) page = Page.Chat(made.first, p.from.takeIf { p.quote == null }); then(made.first, made.second) }
                    }
                }
                LaunchedEffect(firstTaken) {
                    val (user, uris, asFile) = firstTaken ?: return@LaunchedEffect
                    firstTaken = null
                    if (user != p.user) return@LaunchedEffect
                    val words = firstWords[p.user].orEmpty()
                    val said = quote
                    begin(words, { cid -> if (said != null && acc.draftQuote(cid) == null) acc.setDraftQuote(cid, JSONObject(said)); if (words.isNotBlank()) acc.setDraft(cid, listOf(acc.draft(cid), words).filter { it.isNotBlank() }.joinToString("\n")); null }) { cid, _ -> if (asFile) takeFile(cid, uris[0]) else sharedTo = cid to uris }
                }
                io.github.veritasx1.lichat.ui.FirstMessage(remember(version) { acc.display(p.user) }, remember(version) { acc.addresses.full(p.user).takeIf { acc.addresses.home != null } }, remember(version) { acc.picture(p.user) }, problem,
                    remember { begunWith = null; firstWords[p.user].orEmpty() }, { if (begunWith != p.user) firstWords[p.user] = it }, onProblemSeen = { problem = null }, onBack = { problem = null; page = parent(p)!! }, beginning = attaching,
                    quote = quote?.let { q -> remember(q, version) { JSONObject(q).let { "Privat an ${acc.display(it.optString("from"))} aus „${it.optString("gruppe")}“" to it.optString("text") } } }, onQuoteGone = { if (!attaching) quote = null },
                    onAttach = { words -> firstWords[p.user] = words; if (!attaching) firstSheet = p.user }) { words ->
                    val said = quote          // one that waits in the conversation already stays there
                    begin(words, { cid -> acc.send(cid, words, quote = said?.let { JSONObject(it) }, defer = true) }) { cid, message -> if (message != null) sendWork(acc, cid, { message }) { _, error -> problem = error; Hub.changed() } }
                }
            }
            Page.Look -> io.github.veritasx1.lichat.ui.LookScreen(appearance, colorsId, darkWanted,
                onAppearance = { appearance = it; Settings.setAppearance(context, it) },
                onColors = { colorsId = it; Settings.setColors(context, it) }, onBack = { page = Page.Settings })
            Page.Seen -> io.github.veritasx1.lichat.ui.HinweisSeite(listOfNotNull("hinweis_vorher" to (hintsOn to { on: Boolean -> hintsOn = on; work({ acc.hints.wanted = on }) { _, _ -> Hub.changed() } }),
                    "lesebestaetigung" to (receipts to { on: Boolean -> receipts = on; work({ acc.readReceipts = on }) { _, _ -> Hub.changed() } }), "tippen" to (typingOn to { on: Boolean -> typingOn = on; work({ acc.typingIndicator = on }) { _, _ -> Hub.changed() } }),
                    if (BuildConfig.UPDATE_QUELLE.isNotEmpty()) "updates" to (updatesAn to { on: Boolean -> updatesAn = on; updatesAsked = true; Settings.setUpdates(context, on) }) else null).toMap(),
                names = remember(version, toldRound) { acc.fileNames }, onNames = { on -> work({ acc.fileNames = on }) { _, error -> problem = error; toldRound++ } }, without = if (BuildConfig.UPDATE_QUELLE.isEmpty()) setOf("updates") else emptySet()) { page = Page.Settings }
            is Page.Tone -> TonePage(p, acc, masto, version, onBack = { page = parent(p)!! }, onOwn = { cid, id ->
                if (masto != null && io.github.veritasx1.lichat.core.isMastoId(cid)) flow.work { masto.setTone(cid, id) } else work({ acc.setTone(cid, id) }) { _, error -> problem = error; Hub.changed() } })
            Page.Requests -> io.github.veritasx1.lichat.ui.RequestsScreen(remember(version) { acc.requests.list }, answering || flow.busy, problem ?: flow.problem, { problem = null; flow.problem = null }, onBack = { page = Page.List },
                onAccept = { request -> answering = true; work({ acc.requests.accept(request.id) }) { cid, error -> answering = false; problem = error; Hub.changed(); if (cid != null) page = Page.Chat(cid) } },
                onDecline = { request, block -> answering = true; work({ acc.requests.decline(request.id, block) }) { _, error ->
                    answering = false; problem = error; Hub.changed()
                    if (error == null && acc.requests.list.isEmpty() && acc.links.joins.isEmpty() && acc.fedi.requests.isEmpty() && page == Page.Requests) page = Page.List
                } },
                onServer = { address, block -> answering = true; work({ acc.requests.answerServer(address, if (block) true else null) }) { _, error ->
                    answering = false; problem = error; Hub.changed()
                    if (error == null && acc.requests.list.isEmpty() && acc.links.joins.isEmpty() && acc.fedi.requests.isEmpty() && page == Page.Requests) page = Page.List
                } }, joins = remember(version) { acc.links.joins }, groupOf = { acc.title(it) }, fullOf = { acc.addresses.full(it) },
                onJoin = { join, answer -> answering = true; work({ if (answer == "aufnehmen") acc.links.accept(join.id) else acc.links.decline(join.id, answer == "blockieren") }) { _, error ->
                    answering = false; problem = error; Hub.changed()
                    if (error == null && acc.requests.list.isEmpty() && acc.links.joins.isEmpty() && acc.fedi.requests.isEmpty() && page == Page.Requests) page = Page.List
                } },
                fedi = remember(version) { io.github.veritasx1.lichat.ui.fediRequests(acc) + masto?.let { io.github.veritasx1.lichat.ui.mastoRequests(it) }.orEmpty() },
                onFedi = { request, answer -> if (masto != null && io.github.veritasx1.lichat.core.isMastoId(request.cid)) flow.answerRequest(masto, request, answer) else { answering = true; work({
                    when (answer) { "annehmen" -> acc.fedi.accept(request.cid); "loeschen" -> acc.fedi.decline(request.cid)
                        else -> acc.fedi.block(request.address, true, acc.chat(request.cid).getString("wer")) }
                }) { _, error ->
                    answering = false; problem = error; Hub.changed()
                    if (error == null && page == Page.Requests) { if (answer == "annehmen") page = Page.Chat(request.cid) else if (acc.requests.list.isEmpty() && acc.links.joins.isEmpty() && acc.fedi.requests.isEmpty()) page = Page.List }
                } } })
            is Page.Link -> {
                fun linkWork(job: () -> Unit) { answering = true; work(job) { _, error -> answering = false; problem = error; Hub.changed() } }
                io.github.veritasx1.lichat.ui.GroupLinkScreen(remember(version) { acc.title(p.cid) }, remember(version) { acc.links.of(p.cid) }, answering, problem, { problem = null }, onBack = { problem = null; page = parent(p)!! },
                    actions = io.github.veritasx1.lichat.ui.GroupLinkActions(
                        make = { confirm, days -> linkWork { acc.links.make(p.cid, confirm, days) } },
                        confirm = { on -> linkWork { acc.links.confirm(p.cid, on) } },
                        send = { link -> sendingGroup = link },
                        share = { link -> runCatching { context.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, link), "Einladungslink teilen")) } },
                        drop = { linkWork { acc.links.drop(p.cid) } }))
            }
            Page.Backup -> {
                val set = remember(version, Sicherungen.doing) { acc.backups.set?.let { JSONObject(it.toString()) } }
                val folder = remember(set?.optString("ordner"), Sicherungen.doing) { Sicherungen.folder(context, acc)?.name }
                DisposableEffect(Unit) { onDispose { if ((context as? android.app.Activity)?.isChangingConfigurations != true && !AppLock.locked.value) Sicherungen.forget() } }
                io.github.veritasx1.lichat.ui.BackupScreen(io.github.veritasx1.lichat.ui.BackupState(set != null, folder, set?.optLong("zuletzt")?.takeIf { it > 0 }?.let { day(it) },
                    set?.optLong("groesse")?.takeIf { it > 0 }?.let { io.github.veritasx1.lichat.ui.sizeText(it) }, set != null && acc.backups.late() != null, set?.optBoolean("anhaenge", true) ?: true,
                    Sicherungen.doing == Sicherungen.Doing.Writing, Sicherungen.doing == Sicherungen.Doing.Adding, Sicherungen.progress, Sicherungen.problem, Sicherungen.done,
                    Sicherungen.code?.code, Sicherungen.file?.let { file -> remember(file) { file.name.ifEmpty { "Datei" } } }, set?.optInt("fehlen") ?: 0),
                    onBack = { page = Page.Settings }, onForget = { Sicherungen.code = null },
                    onCode = { sure(context, "Sicherung erstellen") { waitWork({ io.github.veritasx1.lichat.core.Backups.newCode() }) { code, error -> Sicherungen.problem = error; Sicherungen.done = null; if (page == Page.Backup) Sicherungen.code = code } } },
                    onFolder = { runCatching { backupFolder.launch(Sicherungen.START) }.onFailure { Sicherungen.problem = "Android zeigt gerade keine Ordner" } },
                    onNow = { Sicherungen.now(context, acc) },
                    onAttachments = { on -> work({ acc.backups.set?.let { b -> acc.backups.set(b.getString("ordner"), attachments = on) } }) { _, error -> Sicherungen.problem = error; Hub.changed() } },
                    onOff = { work({ Sicherungen.off(context, acc) }) { _, error -> Sicherungen.problem = error; Hub.changed() } },
                    onFile = { runCatching { backupFile.launch(arrayOf("*/*")) }.onFailure { Sicherungen.problem = "Android zeigt gerade keine Dateien" } },
                    onAdd = { typed -> Sicherungen.file?.let { Sicherungen.addHistory(acc, it, typed) } })
            }
            Page.Settings -> {
                LaunchedEffect(Unit) { work({ acc.askInviting() }) { _, _ -> Hub.changed() } }
                var requestsOn by remember(version) { mutableStateOf(acc.requests.wanted) }
                var expires by remember { mutableStateOf(acc.voiceExpires) }
                SettingsScreen(acc, preview, unrestricted, onSeen = { page = Page.Seen }, failed = problem ?: flow.problem, onFailedSeen = { problem = null; flow.problem = null }, look = io.github.veritasx1.lichat.ui.lookName(context, appearance, colorsId), onLook = { page = Page.Look }, onTone = { page = Page.Tone(null, it) }, onPreview = { preview = it; Settings.setPreview(context, it) },
                    status = if (acc.profiles.optBoolean("status_server")) { { io.github.veritasx1.lichat.ui.StatusSettings(acc, version, onAudience = { statusCard = "auswahl" }, onOff = { statusCard = "aus" }) } } else null,
                    fediverse = if (acc.fedi.possible || acc.fedi.on) { {
                        fun fedi(job: () -> Unit) { answering = true; work(job) { _, error -> answering = false; problem = error; Hub.changed() } }
                        io.github.veritasx1.lichat.ui.FediSettings(acc, version, answering, onTurnOn = { problem = null; statusCard = "fedi-an" }, onTurnOff = { statusCard = "fedi-aus" }, onLeave = { statusCard = "fedi-weg" },
                            onName = { name -> fedi { acc.fedi.turnOn(name) } }, onAllow = { whom -> fedi { acc.fedi.block(whom, false) } })
                    } } else null,
                    blocked = remember(version) { synchronized(acc.lock) { acc.blocked.keys().asSequence().toList() }.sortedBy { acc.display(it).lowercase() } },
                    onUnblock = { name -> work({ acc.block(name, false) }) { _, error -> problem = error; Hub.changed() } },
                    onDelete = { problem = null; statusCard = "konto" },
                    backup = {
                        val (value, late) = remember(version) { (acc.backups.set?.optLong("zuletzt")?.let { if (it > 0) day(it) else "Noch keine" } ?: "Aus") to (acc.backups.late() != null) }
                        io.github.veritasx1.lichat.ui.BackupRow(value, late) { Sicherungen.forget(); page = Page.Backup }
                    },
                    mastodon = { io.github.veritasx1.lichat.ui.MastoSection(masto, version, flow.busy, onSignIn = { flow.open(masto?.me?.address.orEmpty()) }, onLeave = { flow.card = "abmelden" }, onUnblock = { whom -> masto?.let { m -> flow.work { m.block(whom, false) } } }) },
                    own = remember(version) { acc.inviting }.takeIf { it.mine }?.let { inviting -> {
                        io.github.veritasx1.lichat.ui.ServerSettings(inviting) { only -> work({ if (only) acc.askInviting() else acc.setInviting(false) }) { now, error ->
                            problem = unchanged(error); Hub.changed()
                            if (only && now != null) if (now.open > 0) statusCard = "einladen" else work({ acc.setInviting(true) }) { _, no -> problem = unchanged(no); Hub.changed() }
                        } }
                    } },
                    lock = lockOn, lockAfter = lockAfter, lockPossible = Settings.lockPossible(context),
                    highQuality = hochQualitaet, onHighQuality = { on -> hochQualitaet = on; Settings.setHighQuality(context, on) },
                    updates = updatesAn.takeIf { BuildConfig.UPDATE_QUELLE.isNotEmpty() }, version = BuildConfig.VERSION_NAME,
                    onUpdates = { on -> updatesAn = on; Settings.setUpdates(context, on) }, previews = previewsOn, onPreviews = switchPreviews,
                    updateStatus = updateHinweis, onUpdate = { li.aktualisierung.LiUpdate.los() },
                    onUpdateNow = lookForUpdate,
                    onLock = { on -> lockOn = on; Settings.setLock(context, on); (context as? MainActivity)?.applyOverview() },
                    onLockAfter = { seconds -> lockAfter = seconds; Settings.setLockAfter(context, seconds) },
                    onPicture = { picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                    onUnrestrict = { askBattery() }, onBack = { page = Page.List }, notifying = notifying,
                    onNotifications = { openNotificationSettings() }, receipts = receipts,
                    onReceipts = { on -> receipts = on; work({ acc.readReceipts = on }) { _, _ -> Hub.changed() } },
                    ownName = ownName, onName = { first, last ->
                        val typed = first to last
                        ownName = typed
                        work({ acc.setName(first, last) }) { _, error -> if (ownName === typed) ownName = null; problem = error; Hub.changed() }
                    },
                    voiceExpires = expires, onVoiceExpires = { on -> expires = on; work({ acc.voiceExpires = on }) { _, error -> problem = error; Hub.changed() } },
                    typing = typingOn, onTyping = { on -> typingOn = on; work({ acc.typingIndicator = on }) { _, _ -> Hub.changed() } },
                    hints = hintsOn, onHints = { on -> hintsOn = on; work({ acc.hints.wanted = on }) { _, _ -> Hub.changed() } },
                    requests = requestsOn.takeIf { acc.fern.connected },
                    blockedServers = remember(version) { acc.requests.blockedServers },
                    onAllowServer = { address -> work({ acc.requests.answerServer(address, false) }) { _, error -> problem = error; Hub.changed() } },
                    onRequests = { on -> requestsOn = on; work({ acc.requests.setWanted(on) }) { _, error -> problem = error; Hub.changed() } },
                    sound = soundOn, onSound = { on -> soundOn = on; work({ acc.soundOn = on }) { _, error -> problem = error } },
                    radio = meshRadio, radioPossible = radio && android.os.Build.VERSION.SDK_INT >= 31, onRadio = { where -> meshRadio = where; Settings.setRadio(context, where) },
                    devices = devices, linking = linking, deviceProblem = deviceProblem,
                    onAddDevice = { code -> requestLink(acc, code) },
                    onRemoveDevice = { id -> work({ acc.removeMyDevice(id); acc.myDevices() }) { list, error -> deviceProblem = error; list?.let { devices = it } } },
                    onScanDevice = { startScan("koppeln") }, onHearDevice = { startHearing("koppeln") }, toDevices = toDevices)
                DisposableEffect(Unit) { onDispose { toDevices = false } }
                LaunchedEffect(Unit) { work({ acc.myDevices() }) { list, _ -> devices = list ?: emptyList() } }
                DisposableEffect(Unit) { onDispose { updateHinweis = null } }
            }
        } }
        }
        LaunchedEffect(version, account) { voices.check(account) }
        LaunchedEffect(version, page) { when (val p = page) { is Page.Chat -> acc.backups.nowIn(p.cid).let { if (it != p.cid) page = Page.Chat(it) }; is Page.Info -> acc.backups.nowIn(p.cid).let { if (it != p.cid) page = Page.Chat(it) }; else -> { } } }
        voices.now?.let { n -> io.github.veritasx1.lichat.ui.VoiceBar(if (n.from == acc.username) "Du" else if (n.from.isEmpty()) "Sprachnachricht" else acc.display(n.from), voices.paused, voices.speed,
            progress = { voices.progress() }, soft = sheet, below = page !is Page.Chat, onToggle = { previewQuiet(); voices.toggle() }, onThere = { page = Page.Chat(n.cid) }, onSpeed = { voices.nextSpeed() }, onClose = { voices.close() }) }
        UpdateOver()
        chatId()?.let { cid -> tells(cid)?.let { ask -> io.github.veritasx1.lichat.ui.HinweisKarte(ask, { if (cid == ruf) { io.github.veritasx1.lichat.core.Hinweise.set(context, ask, false); toldRound++ } else { funk = null; mesh = null } }) { io.github.veritasx1.lichat.core.Hinweise.set(context, ask, true); toldRound++ } } }
        if (unnamed.isNotEmpty()) io.github.veritasx1.lichat.ui.NamenFrage({ unnamed.clear(); unasked.toList().also { unasked.clear() }.asReversed().forEach { it() } }) { on -> val all = unnamed.toList(); unnamed.clear(); unasked.clear(); work({ acc.fileNames = on }) { _, error -> problem = error; if (error == null) all.forEach { it() } } }
        unclean.firstOrNull()?.let { one -> io.github.veritasx1.lichat.ui.TrotzdemSenden(one.first, account?.takeIf { it.chats.has(one.second) }?.title(one.second).orEmpty(), { unclean.remove(one) }) { unclean.remove(one); largeWork(one.third) { _, error -> problem = error; Hub.changed() } } }
        // 1ce3a760: a call takes the microphone and the sound from everything else in LiChat
        LaunchedEffect(Telefon.busy) { if (Telefon.busy) { voices.pause(); previewQuiet(); if (recording != null) actions.micPreview(); ruf = null; koppler = null; morseton = null; hearing = null; rounding = null; statusCamera = false } }
        talking?.let { call -> io.github.veritasx1.lichat.ui.AnrufLeiste(call) { AnrufActivity.show(context) } }
        LaunchedEffect(speakAsked.value, chatId()) { val cid = speakAsked.value; if (cid != null && chatId() == cid) { speakAsked.value = null; actions.micStart?.invoke() } }
        // never installed in the middle of one of these
        val busyNow = recording != null || ruf != null || koppler != null || funk != null || mesh != null || licht != null || morsen != null || morseton != null || rounding != null || statusCamera
        androidx.compose.runtime.SideEffect { Hub.busy = busyNow }
        DisposableEffect(Unit) { onDispose { Hub.busy = false } }
        val calls = chatId() == io.github.veritasx1.lichat.core.CALLS
        LaunchedEffect(page) { if (page !is Page.Write) firstSheet = null }
        li.material.LiErscheinen(firstSheet, li.material.LiAuftrittArt.MENUE) { user -> AttachmentSheet(
            onPhotos = { firstSheet = null; firstFor = user; firstMedia.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageAndVideo)) },
            onFile = { firstSheet = null; firstFor = user; firstFile.launch(arrayOf("*/*")) }, onCancel = { firstSheet = null }) }
        li.material.LiErscheinen(sheet, li.material.LiAuftrittArt.MENUE) { AttachmentSheet(
            onPhotos = { sheet = false; pickFor = chatId(); pickMedia.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageAndVideo)) },
            onFile = { sheet = false; pickFor = chatId(); pickFile.launch(arrayOf("*/*")) }, onCancel = { sheet = false },
            onCamera = { sheet = false; startCamera() },
            onAudio = { sheet = false; actions.micStart?.invoke() },
            onRound = if (eye) ({ sheet = false; startRound() }) else null,
            onSticker = { sheet = false; stickers = true },
            onPoll = { sheet = false; pollIn = chatId() },
            onSound = chatId()?.takeIf { cid -> calls || account?.soundPossible(cid) == true }?.let { cid -> {
                sheet = false
                if (calls) startCalls(cid) else startSound(cid)
            } }, onRadio = chatId()?.takeIf { cid -> radio && account?.soundPossible(cid, "funk") == true }?.let { cid -> { sheet = false; startRadio(cid) } },
            onMesh = chatId()?.takeIf { cid -> meshRadio.isNotEmpty() && account?.soundPossible(cid, "funk") == true }?.let { cid -> {
                sheet = false
                if (meshRadio != io.github.veritasx1.lichat.core.Meshtastic.BLUETOOTH || io.github.veritasx1.lichat.core.Bluetooth.allowed(context)) startMesh(cid)
                else meshAllowed.launch(io.github.veritasx1.lichat.core.Bluetooth.permissions.toTypedArray())
            } },
            onLight = chatId()?.takeIf { cid -> lamp && account?.soundPossible(cid, "funk") == true }?.let { cid -> { sheet = false; startLight(cid) } },
            onMorse = chatId()?.takeIf { lamp && (soundOn || calls) && it != io.github.veritasx1.lichat.core.NOTES }?.let { cid -> { sheet = false; afterLight = false; ruf = null; startLight(cid, morse = true) } },
            onMorseTone = chatId()?.takeIf { soundOn && !calls && it != io.github.veritasx1.lichat.core.NOTES }?.let { cid -> { sheet = false; startSound(cid, morse = true) } }, calls = calls, soundTooMany = chatId()?.let { account?.soundTooMany(it) } == true) }
        LaunchedEffect(chatId()) { sheet = sheetFor != null && sheetFor == chatId(); sheetFor = null; stickers = false }          // opened for the conversation before
        LaunchedEffect(page) { if ((page as? Page.Chat)?.cid != ruf) ruf = null; if (morsen == null || (page as? Page.Chat)?.cid != morsen) afterLight = false; if ((page as? Page.Chat)?.cid != koppler) koppler = null; if ((page as? Page.Chat)?.cid != funk) funk = null; if ((page as? Page.Chat)?.cid != mesh) mesh = null; if ((page as? Page.Chat)?.cid != licht) licht = null; if ((page as? Page.Chat)?.cid != morsen) morsen = null; if ((page as? Page.Chat)?.cid != morseton) morseton = null }       // only in its own conversation
        account?.let { acc ->
            li.material.LiErscheinen(rounding) { cid -> io.github.veritasx1.lichat.ui.RoundMaker(onClose = { if (!roundGoing) rounding = null }, problem = roundProblem, onSend = { clip ->
                // The file goes with the maker: that stays until the message is on the disk (5710e3f1).
                if (!roundGoing) {
                    roundGoing = true; roundProblem = null; var laid = false
                    sendUpload(acc, cid, { acc.sendAttachment(cid, clip.file.readBytes(), "Videonachricht.mp4", "video/mp4", "video", clip.seconds, preview = clip.still, round = true, defer = true)
                        .also { laid = true; main.post { roundGoing = false; rounding = null } } }) { _, error -> if (laid) problem = error else { roundGoing = false; roundProblem = error }; Hub.changed() }
                }
            }) }
            li.material.LiErscheinen(pollIn) { cid -> io.github.veritasx1.lichat.ui.PollCreator(onCancel = { pollIn = null }) { question, answers, several ->
                pollIn = null
                sendWork(acc, cid, { acc.sendPoll(cid, question, answers, several, defer = true) }) { _, error -> problem = error; Hub.changed() }
            } }
            li.material.LiErscheinen(stickers) { io.github.veritasx1.lichat.ui.StickerDrawer(acc, version, onSend = { sendSticker(it) },
                onFromPhoto = { stickerFor = chatId(); pickStickerPhoto.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                onImportFiles = { pickStickerFiles.launch(arrayOf("*/*")) }, onImportFolder = { pickStickerFolder.launch(null) },
                onSignal = { askSignal(it) }, onClose = { stickers = false }, onChanged = { Hub.changed() },
                onSendWithEffect = { sid, effect, whole ->
                    val cid = chatId()
                    stickers = false
                    if (cid != null) sendUpload(acc, cid, { acc.withEffect(acc.sendSticker(cid, sid, effect = effect, defer = true), whole) }) { _, error -> problem = error; Hub.changed() }
                }) }
            stickerPhoto?.let { bitmap ->
                io.github.veritasx1.lichat.ui.StickerMaker(bitmap, onCancel = { stickerPhoto = null }) { webp, effect ->
                    stickerPhoto = null
                    val cid = stickerFor.also { stickerFor = null }
                    if (cid == null) uploadWork({ acc.stickers.addOwn(webp, effect.ifEmpty { null }) }) { _, error -> problem = error; Hub.changed() }
                    else sendUpload(acc, cid, { acc.sendSticker(cid, acc.stickers.addOwn(webp, effect.ifEmpty { null }), defer = true) }) { _, error -> problem = error; Hub.changed() }
                }
            }
            li.material.LiErscheinen(stickerPacks.takeIf { it.isNotEmpty() }) { shown -> io.github.veritasx1.lichat.ui.ChoiceSheet(
                listOf("${shown.size} Pakete hinzufügen: " + shown.joinToString(", ") { "${it.name} (${it.stickers.size})" }), -1,
                onChoose = { val packs = stickerPacks; stickerPacks = emptyList()
                    work({ packs.map { acc.stickers.addPack(it) } }) { _, error -> problem = error; Hub.changed(); if (error == null) stickers = true } },
                onCancel = { stickerPacks = emptyList() }) }
            li.material.LiErscheinen(stickerPack) { pack ->
                io.github.veritasx1.lichat.ui.StickerPackPreview(pack, onAdd = {
                    stickerPack = null
                    work({ acc.stickers.addPack(pack) }) { _, error -> problem = error; Hub.changed(); if (error == null) stickers = true }
                }, onCancel = { stickerPack = null })
            }
            li.material.LiErscheinen(signalAsk) { (id, key) ->
                io.github.veritasx1.lichat.ui.SignalQuestion(onYes = {
                    signalAsk = null
                    waitWork({ io.github.veritasx1.lichat.core.Sticker.fetchSignalPack(id, key) }) { pack, error -> stickerPack = pack; problem = error }
                }, onNo = { signalAsk = null })
            }
            li.material.LiErscheinen(stickerTapped) { info ->
                val signal = info.optJSONObject("paket")?.optJSONObject("signal")
                io.github.veritasx1.lichat.ui.StickerActions(info, false, onKeep = {
                    work({ acc.keepSticker(info) }) { _, error -> problem = error; Hub.changed() }
                }, onTakePack = signal?.let { s -> { signalAsk = s.getString("id") to s.getString("key") } }, onClose = { stickerTapped = null })
            }
        }
        account?.let { acc ->
            li.material.LiErscheinen(statusNew) { io.github.veritasx1.lichat.ui.StatusMaker(acc, version, statusMedia, statusPreparing, statusFailed,
                onPick = { pickStatus.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageAndVideo)) },
                onDrop = { statusMedia = null; statusFailed = null }, onCamera = { openStatusCamera() }, onClose = { closeStatusMaker() }) }
            li.material.LiErscheinen(statusCamera) { io.github.veritasx1.lichat.ui.StatusCamera(
                onPhoto = { photo -> statusCamera = false; statusTake(false) { io.github.veritasx1.lichat.ui.StatusMedia(Pictures.photo(Pictures.encode(photo)).first, null) } },
                onFilm = { raw -> statusCamera = false; statusTake(true) { try { ClipMaker.prepare(context, android.net.Uri.fromFile(raw)).let { io.github.veritasx1.lichat.ui.StatusMedia(it.data, it) } } finally { raw.delete() } } },
                onClose = { statusCamera = false }) }
            li.material.LiErscheinen(statusOf, li.material.LiAuftrittArt.ZOOM) { name -> io.github.veritasx1.lichat.ui.StatusViewer(acc, version, name) { statusOf = null } }
            li.material.LiErscheinen(statusCard, li.material.LiAuftrittArt.MENUE) { what -> when (what) {
                "fedi-an" -> io.github.veritasx1.lichat.ui.FediOnCard(acc.fedi.name.ifEmpty { acc.display(acc.username) }, answering, problem, onClose = { statusCard = null; problem = null }) { name ->
                    answering = true
                    work({ acc.fedi.turnOn(name) }) { _, error -> answering = false; problem = error; Hub.changed(); if (error == null) statusCard = null }
                }
                "fedi-aus" -> io.github.veritasx1.lichat.ui.FediOffCard(onClose = { statusCard = null }) {
                    statusCard = null; answering = true
                    work({ acc.fedi.turnOff() }) { _, error -> answering = false; problem = error; Hub.changed() }
                }
                "fedi-weg" -> io.github.veritasx1.lichat.ui.FediLeaveCard(acc.fedi.address, onClose = { statusCard = null }) {
                    statusCard = null; answering = true
                    work({ acc.fedi.leave() }) { _, error -> answering = false; problem = error; Hub.changed() }
                }
                "konto-weg" -> io.github.veritasx1.lichat.ui.AccountDeletedCard("Dein Mastodon-Anbieter war nicht erreichbar. LiChat ist dort noch eingetragen. Melde LiChat dort bitte selbst ab, bei Mastodon in den Einstellungen unter „Konto“ › „Autorisierte Anwendungen“.") { emptied(context) }
                "konto" -> io.github.veritasx1.lichat.ui.DeleteAccountCard(acc.username, acc.username in acc.inviting.operators, Hub.masto != null, answering, problem,
                    onClose = { statusCard = null; problem = null }) {
                    sure(context, "Account löschen") {
                        answering = true; problem = null
                        work({ acc.deleteForGood(); Hub.masto?.let { runCatching { it.leave() }.isFailure } == true }) { mastoStays, error ->
                            answering = false; problem = error
                            if (error == null) if (mastoStays == true) statusCard = "konto-weg" else emptied(context)
                        }
                    }
                }
                "einladen" -> io.github.veritasx1.lichat.ui.OnlyOperatorsCard(remember { acc.inviting.open }, onClose = { statusCard = null }) {
                    statusCard = null; work({ acc.setInviting(true) }) { _, error -> problem = unchanged(error); Hub.changed() }
                }
                "auswahl" -> io.github.veritasx1.lichat.ui.AudienceCard(acc, onClose = { statusCard = null }) { statusCard = null }
                "aus" -> {
                    fun off(keep: Boolean) { statusCard = null; work({ acc.status.setWanted(false, keep) }) { _, error -> problem = error; Hub.changed() } }
                    io.github.veritasx1.lichat.ui.StatusOffCard(onKeep = { off(true) }, onDelete = { off(false) }, onClose = { statusCard = null })
                }
                else -> io.github.veritasx1.lichat.ui.ChoiceSheet(listOf("Status von ${acc.display(what.drop(1))} nicht mehr zeigen"), -1,          // „@“ and the name: nobody is called „aus“
                    onChoose = { statusCard = null; work({ acc.status.mute(what.drop(1)) }) { _, error -> problem = error; Hub.changed() } }, onCancel = { statusCard = null })
            } }
        }
        LaunchedEffect(version, photo) {          // f145: a photo that vanished does not stay open
            val cid = chatId() ?: return@LaunchedEffect
            if (photo?.first?.any { f -> f.nachricht?.has("frist") == true && account?.findMessage(cid, f.nachricht.optString("mid")) == null } == true) photo = null
        }
        li.material.LiErscheinen(photo, li.material.LiAuftrittArt.ZOOM) { (fotos, start) -> BackHandler { photo = null }
            io.github.veritasx1.lichat.ui.Fotoansicht(fotos, start, laden = { i -> account?.openAttachment(i) ?: throw LiChatException("kein Account") },
                antworten = { m -> photo = null; photoReply = m.optString("mid") },
                weiterleiten = { m -> chatId()?.let { photoForward = it to m.optString("mid") }; photo = null },
                darfWeiter = { m -> account?.canForward(m) == true }) { photo = null } }   // zooms out of the tapped photo (card f97a1bd3)
        stagedOpen?.let { index -> staged.getOrNull(index)?.let { item ->
            if (markingUp == null) io.github.veritasx1.lichat.ui.PhotoSendSheet(item.bytes, onCancel = { stagedOpen = null },
                onMarkup = { once, secret, words -> stagedFor?.let { cid -> if (item.bytes != null) {          // what was switched on the sheet stays: it goes away meanwhile
                    val now = item.copy(once = once, secret = secret, words = words); staged[index] = now; markingUp = cid to now } } }, startOnce = item.once, startSecret = item.secret, confirm = "Fertig", backKeeps = true, startWords = item.words) { once, secret, words ->
                staged[index] = item.copy(once = once, secret = secret, words = words)
                stagedOpen = null
            }
        } ?: run { stagedOpen = null } }
        val cropAcc = account
        cropping?.let { uri -> if (cropAcc != null) io.github.veritasx1.lichat.ui.CropScreen(uri, { context.bytesOf(uri) },
            onProblem = { problem = plainly(it); cropping = null }, onCancel = { cropping = null }) { bytes, crop ->
            val whose = cropFor; cropping = null
            work({
                val made = Pictures.prepare(bytes, crop)
                when {
                    whose.startsWith("person:") -> cropAcc.setContactPicture(whose.substringAfter(":"), made)
                    whose.startsWith("gruppe:") -> cropAcc.setGroupPicture(whose.substringAfter(":"), made)
                    whose == "ich" -> cropAcc.setPicture(made)
                }
                made
            }) { made, error -> problem = error; if (whose == "neu" && made != null) newGroupPicture = made; Hub.changed() }
        } }
        markingUp?.let { (cid, item) -> io.github.veritasx1.lichat.ui.MarkupEditor(item.bytes!!, onCancel = { markingUp = null }) { marked -> markingUp = null; stagedOpen = null; markedUp(cid, item, marked) } }
        oncePhoto?.let { (cid, mid, bytes) ->
            io.github.veritasx1.lichat.ui.OnceViewer(bytes, onceSecret, onceWords, onScreenshot = {
                account?.let { acc -> work({ acc.reportScreenshot(cid, mid) }) { _, error -> problem = error; Hub.changed() } }
            }) { oncePhoto = null }
        }
        if (scanning) io.github.veritasx1.lichat.ui.QrScanner { text ->
            scanning = false
            val acc = account
            if (text != null && acc != null && Account.passedOn(text)) offered = text
            else if (text != null && acc != null && Account.parseContactUri(text) != null) {
                // a contact's code: into my contacts (verified by its fingerprint) and straight into the conversation
                work({ acc.chatWith(acc.addContactLink(text)) }) { cid, error ->
                    problem = error
                    Hub.changed()
                    if (cid != null) page = Page.Chat(cid)
                }
            } else if (text != null && acc != null && Account.groupLinkLike(text)) offerGroup(acc, text)
            else if (text != null && acc != null) {
                if (Account.parseLinkUri(text) == null)
                    if (scanFor == "kontakt") problem = "Das ist kein LiChat-Kontakt. Den Code zeigt die andere Person unter „Mein Kontakt“." else deviceProblem = "Das ist kein LiChat-Code zum Koppeln. Den richtigen zeigt dein neues Gerät."
                else requestLink(acc, text)
            }
        }
        // what covers the conversation, the uppermost last
        io.github.veritasx1.lichat.ui.TapShield(listOf(photo != null, stickers, stickerPack != null, pollIn != null, statusOf != null, statusNew, statusCamera, rounding != null,
            stagedOpen != null, cropping != null, markingUp != null, oncePhoto != null, scanning).indexOfLast { it })
        li.material.LiErscheinen(hearing, li.material.LiAuftrittArt.DIALOG) { kind ->
            io.github.veritasx1.lichat.ui.TonEmpfangen(kind, onAccept = { heard ->
                hearing = null
                account?.let { acc ->
                    if (heard.kind == "koppeln") requestLink(acc, heard.link)
                    else work({ acc.chatWith(acc.addContactLink(heard.link, seen = false)) }) { cid, error ->
                        problem = error
                        Hub.changed()
                        if (cid != null) page = Page.Chat(cid)
                    }
                }
            }, onClose = { hearing = null })
        }
        // 327fac86: the invitation played last (code, link, until when) and who signed up with it
        var played by remember { mutableStateOf<Triple<String, String, Long>?>(null) }
        var came by remember { mutableStateOf<String?>(null) }
        if (invitingOpen) LaunchedEffect(played?.first) {
            val code = played?.first ?: return@LaunchedEffect
            while (came == null) {
                kotlinx.coroutines.delay(3000)
                came = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { runCatching { account?.inviteUsedBy(code) }.getOrNull() }
            }
        }
        if (invitingOpen) io.github.veritasx1.lichat.ui.InviteSheet(inviting, came = came, onTon = {
            val now = System.currentTimeMillis()
            (played?.takeIf { it.third > now + 30_000 && came == null } ?: account!!.soundInvite().let { (code, link) -> Triple(code, link, now + 600_000) }
                .also { made -> Handler(Looper.getMainLooper()).post { came = null; played = made } }).second
        },
            onShare = { link ->
                context.startActivity(android.content.Intent.createChooser(android.content.Intent(android.content.Intent.ACTION_SEND)
                    .setType("text/plain").putExtra(android.content.Intent.EXTRA_TEXT, "Komm zu LiChat: $link"), "Einladung teilen"))
            },
            onClose = { invitingOpen = false; inviting = null; played = null; came = null })
        sharing?.let { shown ->
            io.github.veritasx1.lichat.ui.ContactCodeSheet(shown, account?.let { it.addresses.full(shown.user ?: it.username) } ?: "", io.github.veritasx1.lichat.ui.SharingWays(
                send = { sharing = null; sendingContact = shown.link },
                link = { runCatching { context.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, shown.link), "Kontakt teilen")) } },
                pin = { account?.let { acc -> work({ acc.newPin() }) { p, error -> sharing = sharing?.copy(pin = p, error = error, sound = false) } } },
                close = { sharing = null }))
        }
        shared?.let { what -> account?.let { acc ->
            io.github.veritasx1.lichat.ui.ForwardSheet(acc, "", title = "Senden an", action = "Weiter", onCancel = { shared = null }, onPick = { cid ->
                shared = null
                if (what.text.isNotEmpty()) acc.setDraft(cid, listOf(acc.draft(cid).trimEnd(), what.text).filter { it.isNotEmpty() }.joinToString("\n"))
                if (what.uris.isNotEmpty()) sharedTo = cid to what.uris
                problem = null
                page = Page.Chat(cid)
            })
        } }
        photoForward?.let { (from, mid) -> account?.let { acc ->
            io.github.veritasx1.lichat.ui.ForwardSheet(acc, from, onCancel = { photoForward = null }, onPick = { cid ->
                photoForward = null
                uploadWork(passOn(acc, from, mid, cid)) { _, error -> problem = error; Hub.changed() }
            })
        } }
        sendingContact?.let { link -> account?.let { acc ->
            io.github.veritasx1.lichat.ui.ForwardSheet(acc, "", title = "Kontakt senden an", without = Account.parseContactUri(link)?.second, onCancel = { sendingContact = null }, onPick = { cid ->
                sendingContact = null
                sendWork(acc, cid, { acc.send(cid, link, defer = true) }) { _, error -> problem = error; Hub.changed(); if (error == null) page = Page.Chat(cid) }
            })
        } }
        account?.let { acc -> li.material.LiErscheinen(offered, li.material.LiAuftrittArt.DIALOG) { link ->
            val (server, name, _) = Account.parseContactUri(link) ?: Triple("", "", "")
            io.github.veritasx1.lichat.ui.TonGehoert(io.github.veritasx1.lichat.core.Ton.Heard("kontakt", server, Account.contactAddress(link)?.let { "$name@$it" } ?: name, link), bySound = false, onNo = { offered = null }, onYes = {
                offered = null
                work({ acc.chatWith(acc.addContactLink(link, seen = false, source = "zum geteilten Kontakt")) }) { cid, error ->
                    problem = error
                    Hub.changed()
                    if (cid != null) page = Page.Chat(cid)
                }
            })
        } }
        sendingGroup?.let { link -> account?.let { acc ->
            io.github.veritasx1.lichat.ui.ForwardSheet(acc, "", title = "Einladungslink senden an", onCancel = { sendingGroup = null }, onPick = { cid ->
                sendingGroup = null
                sendWork(acc, cid, { acc.send(cid, link, defer = true) }) { _, error -> problem = error; Hub.changed(); if (error == null) page = Page.Chat(cid) }
            })
        } }
        account?.let { acc -> li.material.LiErscheinen(offeredGroup, li.material.LiAuftrittArt.DIALOG) { (text, link) ->
            io.github.veritasx1.lichat.ui.JoinCard(link, acc.display(link.name), acc.addresses.full(link.name), onNo = { offeredGroup = null }, onYes = {
                offeredGroup = null
                work({ acc.links.ask(text) }) { cid, error -> problem = error; Hub.changed(); if (cid != null) page = Page.Chat(cid) else if (error == null && page == Page.New) page = Page.List }
            })
        } }
        account?.let { acc -> li.material.LiErscheinen(joiningOpen, li.material.LiAuftrittArt.DIALOG) {
            val waiting = remember(version) { acc.links.joining }
            io.github.veritasx1.lichat.ui.JoiningCard(waiting, acc::display, onStop = { one -> if (waiting.size == 1) joiningOpen = false; work({ acc.links.stopWaiting(one.id) }) { _, _ -> Hub.changed() } }) { joiningOpen = false }
        } }
        account?.let { acc -> li.material.LiErscheinen(asking, li.material.LiAuftrittArt.DIALOG) { name ->
            io.github.veritasx1.lichat.ui.AskCard(name, onNo = { asking = null }, onYes = {
                asking = null
                work({ acc.requests.ask(name) }) { _, error ->
                    problem = error
                    if (error == null) askedNote = "Anfrage gesendet. Nimmt $name sie an, erscheint das Gespräch in deiner Liste."
                }
            })
        } }
        // b8779b32: whoever I blocked without having a conversation can be let in again only here
        account?.let { acc -> li.material.LiErscheinen(unblocking, li.material.LiAuftrittArt.DIALOG) { (next, asked) -> val who = next.user
            io.github.veritasx1.lichat.ui.SureCard("Du hast ${acc.display(who)} blockiert", "Solange kommt keine Antwort bei dir an.", "Nicht mehr blockieren", { unblocking = null }, io.github.veritasx1.lichat.ui.palette().accent) {
                unblocking = null
                work({ acc.block(who, false) }) { _, error -> problem = error; Hub.changed(); if (!acc.blocked.has(who) && page == asked) page = next }
            }
        } }
        // Back out of a backup: nothing goes out before the person has looked at the other devices.
        if (page == Page.New && account?.backups?.returned() != null) LaunchedEffect(Unit) { page = Page.List; Hub.askDevices = true }
        account?.let { acc -> li.material.LiErscheinen(remember(version, account, Hub.askDevices) { acc.backups.returned()?.takeIf { Hub.askDevices } }, li.material.LiAuftrittArt.DIALOG) { (at, asked) ->
            var mine by remember(asked) { mutableStateOf<List<io.github.veritasx1.lichat.core.Backups.ReturnDevice>?>(null) }
            var failed by remember(asked) { mutableStateOf<String?>(null) }; var going by remember { mutableStateOf(false) }
            LaunchedEffect(asked) { work({ acc.backups.returnDevices() }) { found, error -> mine = found; failed = error } }
            io.github.veritasx1.lichat.ui.MyDevicesPage(at, mine, failed, going, onLater = { Hub.askDevices = false }) { kept ->
                sure(context, "Geräte bestätigen") { going = true; waitWork({ acc.backups.confirmDevices(kept) }) { _, error -> going = false; problem = error; Hub.changed() } }
            }
        } }
        // f164: a device came into my account out of a backup
        account?.let { acc -> li.material.LiErscheinen(remember(version, account) { acc.backups.otherCameBack }, li.material.LiAuftrittArt.DIALOG) { (at, device) ->
            io.github.veritasx1.lichat.ui.CameBackCard(day(at), onMe = { Sicherungen.answered(context); work({ acc.backups.itWasMe() }) { _, _ -> Hub.changed() } },
                onRemove = { Sicherungen.answered(context); if (device.isEmpty()) page = Page.Settings          // not known which one: the list of my devices
                    work({ if (device.isNotEmpty()) acc.removeMyDevice(device); acc.backups.itWasMe() }) { _, error -> problem = error; Hub.changed() } })
        } }
        account?.let { acc -> li.material.LiErscheinen(remember(version, account) { acc.lists.missing().ifEmpty { null } }, li.material.LiAuftrittArt.DIALOG) { keys ->
            io.github.veritasx1.lichat.ui.MissingDevicesCard(keys.size, onRemove = { work({ acc.lists.removeMissing(keys) }) { _, error -> problem = error; Hub.changed() } },
                onKeep = { work({ acc.lists.keepMissing(keys) }) { _, error -> problem = error; Hub.changed() } })
        } }
        account?.let { acc -> li.material.LiErscheinen(remember(version, account, noticeClosed) { acc.own.notices().firstOrNull() }, li.material.LiAuftrittArt.DIALOG) { text ->
            val strange = text == io.github.veritasx1.lichat.core.MINE
            val close = { acc.own.closeNotice(text); Sicherungen.devices(context, acc); noticeClosed++ }
            io.github.veritasx1.lichat.ui.NoticeCard(when { strange -> "Fremde Geräteliste"; text == io.github.veritasx1.lichat.core.TOO_MUCH -> "Verlauf nicht übertragen"; text == io.github.veritasx1.lichat.core.CAME_BACK -> "Abgemeldetes Gerät"; text == io.github.veritasx1.lichat.core.ASIDE_FULL || text == io.github.veritasx1.lichat.core.LINK_OPEN || text == io.github.veritasx1.lichat.core.LINK_AGAIN -> "Geräte verbinden"; text == io.github.veritasx1.lichat.core.LOOK_FIRST || text.startsWith(io.github.veritasx1.lichat.core.NOTHING_NEW) -> "Keine neuen Nachrichten"; else -> "Nicht bestätigtes Gerät" }, text, onClose = { close() },
                onDevices = if (text == io.github.veritasx1.lichat.core.LOOK_FIRST) { { close(); Hub.askDevices = true } } else if (text != io.github.veritasx1.lichat.core.UNCONFIRMED) null else { { close(); deviceProblem = null; toDevices = true; page = Page.Settings } })
        } }
        li.material.LiErscheinen(linked && !explaining, li.material.LiAuftrittArt.DIALOG) {
            io.github.veritasx1.lichat.ui.NoticeCard("Verbunden", "Dein Verlauf wird geladen, lass LiChat auf beiden Geräten offen.", onClose = { linked = false }, onDevices = null)
        }
        // 6c9e0340: nothing is let in before the number was compared; back and a tap beside it mean no.
        li.material.LiErscheinen(linkRequest, li.material.LiAuftrittArt.DIALOG) { request ->
            io.github.veritasx1.lichat.ui.LinkConfirm(request.number, connecting, onConnect = {
                sure(context, "Gerät verbinden") {
                    connecting = true; connectStopped.set(false)
                    linking = "Verbinde …"
                    account?.let { acc -> waitWork({ val id = acc.confirmLink(request) { connectStopped.get() }; acc.myDevices() to acc.owesHistory(id) }) { done, error ->
                        deviceProblem = error ?: io.github.veritasx1.lichat.core.HISTORY_LATER.takeIf { done?.second == true }; linked = done != null && !done.second
                        if (linkRequest === request) linkRequest = null
                        if (connectStopped.get() && done == null) deviceProblem = null
                        connecting = false; linking = null; done?.let { devices = it.first }; Hub.changed() } }
                }
            }, onReject = {
                linkRequest = null
                if (connecting) connectStopped.set(true)          // confirmLink takes it back itself
                else { linking = null; account?.let { acc -> waitWork({ acc.rejectLink(request) }) { _, _ -> } } }
            })
        }
        MastoOver()
        li.material.LiErscheinen(explaining, li.material.LiAuftrittArt.DIALOG) { Explain(onContinue = {
            explaining = false
            Settings.setExplained(context)
            if (Build.VERSION.SDK_INT >= 33) notifications.launch(Manifest.permission.POST_NOTIFICATIONS) else askBattery()
        }, onLater = { explaining = false; Settings.setExplained(context) }) }
    }
}

@Composable
private fun NewOnMasto(flow: MastoFlow, masto: io.github.veritasx1.lichat.core.Masto, version: Int, go: (Page) -> Unit) = io.github.veritasx1.lichat.ui.MastoNew(
    remember(version) { masto.visible.flatMap(masto::people).distinctBy { it.number }.sortedBy { it.name.ifEmpty { it.address }.lowercase() } }, flow.busy, flow.problem,
    onCancel = { go(Page.List) }, onStart = { addresses -> flow.start(masto, addresses) { go(Page.Chat(it)) } })

/** Everything of LiChat on this device: keys, conversations, settings (0dfe02d9). The process ends with it. */
private fun emptied(context: android.content.Context) { context.getSystemService(android.app.ActivityManager::class.java).clearApplicationUserData() }

/** It went away while its attachment was still loading: then no copy stays (6216a320). */
private fun stillThere(context: android.content.Context, account: Account, cid: String, info: JSONObject) {
    val message = account.messageWith(cid, info.optString("id"))
    if (message != null && !message.has("geloescht")) return
    Klartext.gone(context, info.optString("id"))
    throw LiChatException("Diese Nachricht ist nicht mehr da")
}
