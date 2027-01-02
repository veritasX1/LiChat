package io.github.veritasx1.lichat.ui

import kotlinx.coroutines.withContext
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.sync.withPermit
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.Dispatchers
import li.material.liZoomFlaeche
import li.material.liAbdunkeln
import li.material.liBlattFlaeche
import li.material.liDialogFlaeche
import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.heading
import kotlinx.coroutines.launch
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.StickerPack
import org.json.JSONObject

/*
 * Stickers on Android (card 32c97057) – like Messages on iOS 18: no bubble, cut out, animated; a drawer with what you
 * used lately, what you kept and your packs; your own from a photo; packs from files (WhatsApp, Telegram, saved
 * pictures) or a Signal link (network only after a question that names the server).
 */

private val stillCache = android.util.LruCache<String, ImageBitmap>(120)

/** Is „Animationen entfernen“ on? Then a sticker shows its first frame only. */
@Composable
fun reduceMotion(): Boolean {
    val context = androidx.compose.ui.platform.LocalContext.current
    return remember {
        runCatching { android.provider.Settings.Global.getFloat(context.contentResolver, android.provider.Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }
            .getOrDefault(false)
    }
}

/** First frame as a picture (for the drawer, and when motion is reduced) – null for TGS/WebM. */
fun stickerStill(key: String, bytes: ByteArray): ImageBitmap? {
    stillCache.get(key)?.let { return it }
    val bitmap = io.github.veritasx1.lichat.core.Pictures.small(bytes, 512)?.asImageBitmap() ?: return null
    stillCache.put(key, bitmap)
    return bitmap
}

/** A sticker as it is: WebP/PNG/APNG/GIF animated (Android 9+), TGS via Lottie, WebM as a silent loop. */
@Composable
fun StickerView(bytes: ByteArray, mime: String, key: String, modifier: Modifier = Modifier, animate: Boolean = true) {
    val still = !animate || reduceMotion()
    when (mime) {
        "application/x-tgsticker" -> {
            // entpackt im Hintergrund, nie beim Zeichnen (card 14ef7de1: Chat öffnen ruckelte, 99 % = 300–350 ms)
            if (still) {          // a picture is enough: a drawer full of them does not hold every movement
                val first by produceState<ImageBitmap?>(null, key) { value = withContext(Dispatchers.Default) { TgsShelf.first(bytes) } }
                first?.let { Image(it, contentDescription = null, contentScale = ContentScale.Fit, modifier = modifier) } ?: StickerPlaceholder(modifier)
                return
            }
            val drawing by produceState<com.airbnb.lottie.LottieComposition?>(null, key) { value = withContext(Dispatchers.Default) { TgsShelf.drawing(bytes) } }
            var broken by remember(key) { mutableStateOf(false) }
            val shown = drawing
            if (shown == null || broken) { StickerPlaceholder(modifier); return }
            androidx.compose.ui.viewinterop.AndroidView({ c ->
                TgsView(c) { broken = true }.apply {
                    show(shown)
                    repeatCount = com.airbnb.lottie.LottieDrawable.INFINITE
                    scaleType = android.widget.ImageView.ScaleType.FIT_CENTER
                }
            }, modifier, update = { view -> if (!view.isAnimating) view.playAnimation() })
        }
        "video/webm" -> WebmSticker(bytes, key, still, modifier)
        else -> {
            // dekodiert im Hintergrund (card 14ef7de1); bis dahin der gleich große Platzhalter, das Layout springt nicht
            val drawable by produceState<android.graphics.drawable.Drawable?>(null, key) {
                value = withContext(Dispatchers.Default) {
                    if (android.os.Build.VERSION.SDK_INT >= 28)
                        io.github.veritasx1.lichat.core.Pictures.moving(bytes, 512)
                    else null
                }
            }
            val stillBild by produceState(stillCache.get(key), key) {
                if (value == null && android.os.Build.VERSION.SDK_INT < 28) value = withContext(Dispatchers.Default) { stickerStill(key, bytes) }
            }
            if (drawable != null) androidx.compose.ui.viewinterop.AndroidView({ c ->
                android.widget.ImageView(c).apply { scaleType = android.widget.ImageView.ScaleType.FIT_CENTER }
            }, modifier, update = { view ->
                view.setImageDrawable(drawable)
                (drawable as? android.graphics.drawable.AnimatedImageDrawable)?.let { if (still) it.stop() else it.start() }
            })
            else stillBild?.let { Image(it, contentDescription = null, contentScale = ContentScale.Fit, modifier = modifier) }
                ?: StickerPlaceholder(modifier)
        }
    }
}

private const val SLOW_MS = 150L          // of this thread's own work: a phone that is busy with something else does not make a sticker slow

/**
 * A TGS ready to be drawn, or null: cleaned as if it went out, read, and drawn once out of sight at a few places – what somebody made to fail
 * fails here and not in the conversation.
 */
internal fun tgsDrawing(bytes: ByteArray): com.airbnb.lottie.LottieComposition? = tgsRead(bytes)?.first

/** The drawing and how long its text is, as a measure of the room it takes. */
private fun tgsRead(bytes: ByteArray, onSlow: () -> Unit = {}): Pair<com.airbnb.lottie.LottieComposition, Int>? = try {
    val text = io.github.veritasx1.lichat.core.Sticker.tgsText(bytes)
    val read = com.airbnb.lottie.LottieCompositionFactory.fromJsonStringSync(text, null).value
    if (read != null) {
        val drawing = com.airbnb.lottie.LottieDrawable().apply { composition = read; setBounds(0, 0, 256, 256) }
        val canvas = android.graphics.Canvas(android.graphics.Bitmap.createBitmap(256, 256, android.graphics.Bitmap.Config.ARGB_8888))
        val took = (0..4).map { at -> val from = android.os.Debug.threadCpuTimeNanos(); drawing.progress = at / 4f; drawing.draw(canvas); (android.os.Debug.threadCpuTimeNanos() - from) / 1_000_000 }
        if (took.sorted()[2] > SLOW_MS) { onSlow(); null } else read to text.length          // else the conversation would stand still while it is on the screen
    } else null
} catch (_: Exception) { null } catch (_: StackOverflowError) { null } catch (_: OutOfMemoryError) { null }

/**
 * Reads one TGS at a time, however many come into sight at once, and keeps the last few: reading takes many times the room of the file.
 * What is scrolled past while it waits is never read.
 */
internal object TgsShelf {
    private val turn = kotlinx.coroutines.sync.Mutex()
    private val kept = object : android.util.LruCache<String, Pair<com.airbnb.lottie.LottieComposition, Int>>(1_500_000) {
        override fun sizeOf(key: String, value: Pair<com.airbnb.lottie.LottieComposition, Int>) = value.second
    }
    private val refused = android.util.LruCache<String, Boolean>(500)          // not tried again until LiChat starts anew; what was only slow is
    private fun read(name: String, bytes: ByteArray): Pair<com.airbnb.lottie.LottieComposition, Int>? {
        if (refused.get(name) != null) return null
        var slow = false
        return tgsRead(bytes) { slow = true }.also { if (it == null && !slow) refused.put(name, true) }
    }
    private fun name(bytes: ByteArray) = java.security.MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    suspend fun drawing(bytes: ByteArray): com.airbnb.lottie.LottieComposition? {
        val name = name(bytes)
        return kept.get(name)?.first ?: turn.withLock { currentCoroutineContext().ensureActive(); kept.get(name)?.first ?: read(name, bytes)?.also { kept.put(name, it) }?.first }
    }

    /** Its first moment as a picture, or a later one when there is nothing on it yet. */
    suspend fun first(bytes: ByteArray): ImageBitmap? {
        val plain = name(bytes); val name = "tgs $plain"
        return stillCache.get(name) ?: turn.withLock {
            currentCoroutineContext().ensureActive()
            stillCache.get(name) ?: read(plain, bytes)?.first?.let { read ->
                try {
                    val scale = 256f / maxOf(read.bounds.width(), read.bounds.height(), 1); val wide = (read.bounds.width() * scale).toInt().coerceAtLeast(1); val high = (read.bounds.height() * scale).toInt().coerceAtLeast(1)
                    val drawing = com.airbnb.lottie.LottieDrawable().apply { composition = read; setBounds(0, 0, wide, high) }; val pixels = IntArray(wide * high)
                    val some = listOf(0f, 0.25f, 0.5f, 0.75f).map { at ->
                        val picture = android.graphics.Bitmap.createBitmap(wide, high, android.graphics.Bitmap.Config.ARGB_8888)
                        drawing.progress = at; drawing.draw(android.graphics.Canvas(picture)); picture.getPixels(pixels, 0, wide, 0, 0, wide, high); picture to covered(pixels)
                    }
                    some.first { it.second >= some.maxOf { s -> s.second } / 2 }.first          // many begin with nothing, or with a dot
                        .asImageBitmap().also { stillCache.put(name, it) }
                } catch (_: Exception) { null } catch (_: StackOverflowError) { null } catch (_: OutOfMemoryError) { null }
            }
        }
    }
}

/** Lottie's view, but whatever goes wrong while it draws ends with the stand-in and never with LiChat. */
private class TgsView(context: android.content.Context, private val onBroken: () -> Unit) : com.airbnb.lottie.LottieAnimationView(context) {
    private var broken = false
    init { setFailureListener { fail() } }
    private fun fail() { if (!broken) { broken = true; post { cancelAnimation(); onBroken() } } }
    private inline fun safely(job: () -> Unit) { if (!broken) try { job() } catch (_: Exception) { fail() } catch (_: StackOverflowError) { fail() } }
    fun show(drawing: com.airbnb.lottie.LottieComposition) = safely { setComposition(drawing) }
    override fun onDraw(canvas: android.graphics.Canvas) { val before = canvas.saveCount; safely { super.onDraw(canvas) }; canvas.restoreToCount(before) }
}

@Composable
private fun StickerPlaceholder(modifier: Modifier) {
    val colors = palette()
    Box(modifier.clip(RoundedCornerShape(18.dp)).background(colors.fill), contentAlignment = Alignment.Center) {
        GlyphIcon(Glyph.Sticker, colors.secondary, 40.dp)
    }
}

/** Pictures of WebM stickers are made by at most three threads; more than eight at once stand still. */
private val filming = Dispatchers.Default.limitedParallelism(3)
/** A film mostly waits for its decoder: with a thread for each, none waits for another. */
private val playing = Dispatchers.IO.limitedParallelism(8)
private val films = kotlinx.coroutines.sync.Semaphore(8)

/** How much of a picture is covered, 0 to 1. */
private fun covered(pixels: IntArray) = pixels.count { it ushr 24 > 8 }.toFloat() / pixels.size

/** The first picture on which there is something to see, for where nothing moves and until it does. */
private suspend fun webmFirst(clip: io.github.veritasx1.lichat.core.WebmClip): ImageBitmap? = try {
    io.github.veritasx1.lichat.core.WebmPlayer(clip, 512).use { player ->
        val pixels = IntArray(player.wide * player.high); var best = pixels; var most = -1f
        while (most < 0.02f) { currentCoroutineContext().ensureActive(); player.next { pixels } ?: break; val now = covered(pixels); if (now > most) { most = now; best = pixels.copyOf() } }
        android.graphics.Bitmap.createBitmap(player.wide, player.high, android.graphics.Bitmap.Config.ARGB_8888).also { it.copyPixelsFromBuffer(java.nio.IntBuffer.wrap(best)) }.asImageBitmap()
    }
} catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (_: Exception) { null } catch (_: OutOfMemoryError) { null }

/** A WebM sticker: silent, looping, see-through where it should be – nothing plain on disk, and nothing of it on the main thread. */
@Composable
private fun WebmSticker(bytes: ByteArray, key: String, still: Boolean, modifier: Modifier) {
    var shown by remember(key) { mutableStateOf<ImageBitmap?>(null) }
    val life = androidx.compose.ui.platform.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(key, still) { withContext(filming) {
        val name = "webm " + java.security.MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        stillCache.get(name)?.let { shown = it; if (still) return@withContext }
        val clip = io.github.veritasx1.lichat.core.Sticker.webm(bytes) ?: return@withContext
        if (shown == null) shown = webmFirst(clip)?.also { stillCache.put(name, it) } ?: return@withContext
        if (still || clip.frames.size < 2) return@withContext
        life.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.STARTED) { withContext(playing) { films.withPermit { playWebm(name, clip) { shown = it } } } }
    } }
    shown?.let { Image(it, contentDescription = null, contentScale = ContentScale.Fit, modifier = modifier) } ?: StickerPlaceholder(modifier)
}

/** Clips once unpacked ([io.github.veritasx1.lichat.core.WebmFilm]), only in memory; one alone may take a quarter of it. */
private val FILMS_MOST = (Runtime.getRuntime().maxMemory() / 6).coerceAtMost(40L * 1024 * 1024).toInt()
private val unpacked = object : android.util.LruCache<String, io.github.veritasx1.lichat.core.WebmFilm>(FILMS_MOST) {
    override fun sizeOf(key: String, value: io.github.veritasx1.lichat.core.WebmFilm) = value.weight
}

/** Three in turn: one is on the screen, one may still be on its way there. */
private class Sheets(wide: Int, high: Int) {
    private val all = List(3) { android.graphics.Bitmap.createBitmap(wide, high, android.graphics.Bitmap.Config.ARGB_8888) }; private var turn = 0
    fun with(pixels: IntArray): ImageBitmap = all[turn++ % 3].also { it.copyPixelsFromBuffer(java.nio.IntBuffer.wrap(pixels)) }.asImageBitmap()
}

private suspend fun playWebm(name: String, clip: io.github.veritasx1.lichat.core.WebmClip, show: (ImageBitmap) -> Unit) = try {
    val film = unpacked.get(name) ?: unpack(clip, show).also { unpacked.put(name, it) }
    val sheets = Sheets(film.wide, film.high); val pixels = IntArray(film.wide * film.high); var began = System.nanoTime() / 1_000_000
    while (true) {
        for (i in 0 until film.size) {
            film.draw(i, pixels); val sheet = sheets.with(pixels); val now = System.nanoTime() / 1_000_000
            if (now - began - film.at(i) > 100) began = now - film.at(i)
            kotlinx.coroutines.delay(maxOf(1, began + film.at(i) - now)); show(sheet)
        }
        began += film.lasts
    }
} catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (_: Exception) { } catch (_: OutOfMemoryError) { }

/** Plays from the decoder and takes it down meanwhile; ends after the first time through. What is too large to be kept plays on like this. */
private suspend fun unpack(clip: io.github.veritasx1.lichat.core.WebmClip, show: (ImageBitmap) -> Unit): io.github.veritasx1.lichat.core.WebmFilm =
    io.github.veritasx1.lichat.core.WebmPlayer(clip, 512).use { player ->
        val sheets = Sheets(player.wide, player.high); val pixels = IntArray(player.wide * player.high)
        var recorder: io.github.veritasx1.lichat.core.WebmFilm.Recorder? = io.github.veritasx1.lichat.core.WebmFilm.Recorder(player.wide, player.high, clip.lasts, FILMS_MOST / 4)
        var began = System.nanoTime() / 1_000_000; var passed = 0; var film: io.github.veritasx1.lichat.core.WebmFilm? = null
        while (film == null) {
            currentCoroutineContext().ensureActive()
            // A device that does not keep up shows fewer pictures and in the end plays more slowly – it never stands still (Michelle 28.12.).
            // While it is taken down none is left out.
            var late = false
            val at = player.next { at ->
                val behind = System.nanoTime() / 1_000_000 - began - at
                late = behind > 100 && passed < 2 && recorder == null
                if (late) passed++ else { passed = 0; if (behind > 100) began += behind }
                pixels.takeIf { !late }
            }
            if (at == null) {
                film = recorder?.film(); recorder = null; if (film != null) break
                began = maxOf(began + clip.lasts, System.nanoTime() / 1_000_000 - 50); player.again(); kotlinx.coroutines.yield(); continue
            }
            if (late) { kotlinx.coroutines.yield(); continue }
            if (recorder?.add(at, pixels) == false) recorder = null
            val sheet = sheets.with(pixels)
            kotlinx.coroutines.delay(began + at - System.nanoTime() / 1_000_000)
            show(sheet)
        }
        film!!
    }

/** The last stickers of the transcript, so the one lifted above the menu is there at once instead of its placeholder. */
private val stickerBytes = object : android.util.LruCache<String, ByteArray>(4 * 1024 * 1024) {
    override fun sizeOf(key: String, value: ByteArray) = value.size
}

/** In the conversation: no bubble, 160 dp, a tap offers „Zu meinen Stickern“. */
@Composable
fun StickerBubble(info: JSONObject, load: ((JSONObject) -> ByteArray)?, uploading: Float?, onCancel: () -> Unit, onOpen: () -> Unit) {
    val id = info.optString("id")
    val bytes by produceState(stickerBytes.get(id), id) {
        if (value == null && load != null) value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { runCatching { load(info) }.getOrNull() }
            ?.also { if (id.isNotEmpty()) stickerBytes.put(id, it) }
    }
    val label = "Sticker" + (info.optJSONObject("paket")?.optString("name")?.takeIf { it.isNotEmpty() }?.let { " aus „$it“" } ?: "") +
        (EFFECT_NAMES[info.optString("effekt")]?.takeIf { info.optString("effekt").isNotEmpty() }?.let { ", Effekt $it" } ?: "")
    Box(Modifier.size(160.dp).tapOrMenu(onTap = onOpen).semantics { contentDescription = label }, contentAlignment = Alignment.Center) {
        val b = bytes
        val effect = info.optString("effekt").takeIf { it in EFFECT_NAMES && it.isNotEmpty() }
        val still by produceState<android.graphics.Bitmap?>(null, id, b, effect) {
            value = if (b != null && effect != null) withContext(Dispatchers.Default) { io.github.veritasx1.lichat.core.Pictures.small(b, 512) } else null
        }
        val standbild = still
        if (effect != null && b != null) {   // a still frame: the effect stops its motion, like Apple
            if (standbild != null) EffectSticker(standbild, effect, Modifier.fillMaxSize()) else StickerPlaceholder(Modifier.fillMaxSize())
        } else if (b != null) StickerView(b, info.optString("mime"), id, Modifier.fillMaxSize()) else StickerPlaceholder(Modifier.fillMaxSize())
        if (uploading != null) UploadRing(uploading, Color.White, Modifier.size(44.dp).clip(CircleShape).background(Color(0x99000000)), onCancel)
    }
}

/** What to do with a received sticker: keep it, take over its Signal pack (asks first – network), or nothing. */
@Composable
fun StickerActions(info: JSONObject, mine: Boolean, onKeep: () -> Unit, onTakePack: (() -> Unit)?, onClose: () -> Unit) {
    val choices = buildList {
        add("Zu meinen Stickern")
        if (onTakePack != null) add("Paket „${info.optJSONObject("paket")?.optString("name") ?: "Sticker"}“ übernehmen …")
    }
    ChoiceSheet(choices, -1, onChoose = { i -> onClose(); if (i == 0) onKeep() else onTakePack?.invoke() }, onCancel = onClose)
}

/** The sticker drawer above the input (⊕ → Sticker). */
@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
fun StickerDrawer(account: Account, version: Int, onSend: (String) -> Unit, onFromPhoto: () -> Unit, onImportFiles: () -> Unit,
                  onImportFolder: () -> Unit, onSignal: (String) -> Unit, onClose: () -> Unit, onChanged: () -> Unit,
                  onSendWithEffect: (String, String, String?) -> Unit = { sid, _, _ -> onSend(sid) }) {
    var effectFor by remember { mutableStateOf<String?>(null) }
    val colors = palette()
    androidx.activity.compose.BackHandler(onBack = onClose)
    val index = remember(version) { account.stickers.index() }
    val packs = (0 until index.getJSONArray("pakete").length()).map { index.getJSONArray("pakete").getJSONObject(it) }
    val tabs = listOf("Zuletzt", "Meine") + packs.map { it.optString("name").ifEmpty { "Paket" } }
    var tab by remember { mutableIntStateOf(0) }
    if (tab >= tabs.size) tab = 0
    var menuFor by remember { mutableStateOf<Pair<String, String?>?>(null) }   // sticker id, pack id
    var removing by remember { mutableStateOf<Pair<String?, String?>?>(null) }   // what goes after the question: one sticker, or a pack
    var linkOpen by remember { mutableStateOf(false) }
    var link by remember { mutableStateOf("") }
    val shelf = when (tab) {
        0 -> account.stickers.recent()          // what was sent lately (also from packs), then own ones – Michelle: it stayed empty
        1 -> index.getJSONArray("meine").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }
        else -> packs[tab - 2].getJSONArray("sticker").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }
    }
    Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x66000000)).clickable(onClick = onClose).semantics { contentDescription = "Sticker schließen" },
        contentAlignment = Alignment.BottomCenter) {
        Column(Modifier.liBlattFlaeche().fillMaxWidth().fillMaxHeight(0.62f).clip(RoundedCornerShape(topStart = 14.dp, topEnd = 14.dp)).background(colors.grouped)
            .clickable(enabled = false) {}.windowInsetsPadding(WindowInsets.navigationBars)) {
            BarBox {
                BasicText("Sticker", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
                Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = onClose) }
            }
            // like iOS 18: „Zuletzt“ and „Meine“ as words, each pack as a round symbol (its first sticker)
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                tabs.forEachIndexed { i, label ->
                    if (i < 2) BasicText(label, style = style(15f, if (i == tab) 600 else 400, if (i == tab) colors.onMine else colors.label), maxLines = 1,
                        modifier = Modifier.heightIn(min = 44.dp).clip(CircleShape).background(if (i == tab) colors.mine else colors.cell)
                            .clickable(role = Role.Tab) { tab = i }.padding(horizontal = 14.dp, vertical = 11.dp))
                    else {
                        val first = packs[i - 2].getJSONArray("sticker").optJSONObject(0)
                        val bytes = remember(first?.optString("id")) { first?.let { runCatching { account.stickers.data(it.getString("id")) }.getOrNull() } }
                        Box(Modifier.size(44.dp).clip(CircleShape).background(if (i == tab) colors.accent.copy(alpha = 0.25f) else colors.cell)
                            .border(if (i == tab) 2.dp else 0.dp, if (i == tab) colors.accent else Color.Transparent, CircleShape)
                            .clickable(role = Role.Tab) { tab = i }.semantics { contentDescription = "Paket $label" }, contentAlignment = Alignment.Center) {
                            if (bytes != null && first != null) StickerView(bytes, first.optString("mime"), first.getString("id"), Modifier.size(34.dp), animate = false)
                        }
                    }
                }
            }
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                @Composable
                fun chip(label: String, onClick: () -> Unit) = BasicText(label, style = style(14f, 400, colors.accent), maxLines = 1,
                    modifier = Modifier.clip(CircleShape).border(1.dp, colors.accent, CircleShape).clickable(role = Role.Button, onClick = onClick)
                        .padding(horizontal = 12.dp, vertical = 6.dp))
                chip("Aus Foto …", onFromPhoto)
                chip("Dateien …", onImportFiles)
                chip("Ordner …", onImportFolder)
                chip("Signal-Link …") { linkOpen = true }
            }
            if (shelf.isEmpty()) {
                BasicText(when (tab) {
                    0 -> "Noch nichts gesendet. Hier erscheinen die Sticker, die du zuletzt geschickt hast, und deine eigenen aus Fotos („Aus Foto …“)."
                    1 -> "Hier landen Sticker, die du aus einem Gespräch übernimmst (Sticker gedrückt halten → „Zu meinen Stickern“)."
                    else -> "Dieses Paket ist leer."
                }, style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(32.dp))
            } else LazyVerticalGrid(GridCells.Fixed(4), Modifier.weight(1f).padding(horizontal = 8.dp)) {
                items(shelf, key = { it.getString("id") }) { entry ->
                    val sid = entry.getString("id")
                    val bytes = remember(sid) { runCatching { account.stickers.data(sid) }.getOrNull() }
                    Box(Modifier.aspectRatio(1f).padding(6.dp).clip(RoundedCornerShape(12.dp))
                        .combinedClickable(onClick = { onSend(sid) }, onLongClick = { menuFor = sid to (if (tab >= 2) packs[tab - 2].getString("id") else null) })
                        .semantics { contentDescription = "Sticker " + (entry.optString("name").takeIf { it.isNotEmpty() }?.let { "„$it“" } ?: "${shelf.indexOf(entry) + 1}") +
                            (if (tab >= 2) " aus ${tabs[tab]}" else "") +
                            entry.optString("emoji").let { if (it.isNotEmpty()) ", $it" else "" } + (if (entry.optBoolean("angeheftet")) ", angeheftet" else "") +
                            ", tippen sendet, lange drücken zeigt ihn groß" }, contentAlignment = Alignment.Center) {
                        val effect = entry.optString("effekt").takeIf { it.isNotEmpty() && it in EFFECT_NAMES }
                        val still = remember(sid, effect) { if (bytes != null && effect != null) io.github.veritasx1.lichat.core.Pictures.small(bytes, 512) else null }
                        if (still != null && effect != null) EffectSticker(still, effect, Modifier.fillMaxSize(), live = false)
                        else if (bytes != null) StickerView(bytes, entry.optString("mime"), sid, Modifier.fillMaxSize(), animate = false)
                        if (entry.optBoolean("angeheftet")) BasicText("★", style = style(13f, 600, colors.accent), modifier = Modifier.align(Alignment.TopEnd))
                    }
                }
            }
        }
        // Held down (card f97a1bd3): the sticker zooms out of where it was pressed, the actions rise from the bottom.
        li.material.LiErscheinen(menuFor, li.material.LiAuftrittArt.ZOOM) { (sid, pid) ->
            val pinned = account.stickers.find(sid).first?.optBoolean("angeheftet") == true
            val choices = buildList {
                add("Mit Effekt senden …")
                if (tab == 0) add(if (pinned) "Nicht mehr anheften" else "Anheften (bleibt)")
                add("Entfernen")
                if (pid != null) add("Paket entfernen")
            }
            // the sticker big above its actions (long press, like iOS)
            val big = remember(sid) { runCatching { account.stickers.data(sid) }.getOrNull() }
            Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x99000000)), contentAlignment = Alignment.TopCenter) {
                if (big != null) StickerView(big, account.stickers.find(sid).first?.optString("mime") ?: "image/webp", sid,
                    Modifier.padding(top = 96.dp).size(220.dp).liZoomFlaeche())
            }
            ChoiceSheet(choices, -1, destructive = choices.indexOf("Entfernen"), onChoose = { i ->
                when (choices[i]) {
                    "Nicht mehr anheften" -> account.stickers.pin(sid, false)
                    "Anheften (bleibt)" -> account.stickers.pin(sid, true)
                    // Only used lately, kept nowhere: nothing is lost, nothing is asked.
                    "Entfernen" -> if (pinned || pid != null || tab > 0) removing = sid to null else account.stickers.remove(sid)
                    "Paket entfernen" -> removing = null to pid
                    "Mit Effekt senden …" -> effectFor = sid
                }
                menuFor = null
                onChanged()
            }, onCancel = { menuFor = null })
        }
        removing?.let { (sid, pid) ->
            val pack = packs.firstOrNull { it.optString("id") == pid }
            val name = pack?.optString("name").orEmpty(); val many = pack?.optJSONArray("sticker")?.length() ?: 0
            SureCard(if (sid != null) "Sticker entfernen?" else if (name.isEmpty()) "Paket entfernen?" else "Paket „$name“ entfernen?",
                if (sid != null) "LiChat löscht ihn von diesem Gerät. Zurückholen lässt er sich nicht." else "LiChat löscht ${if (many == 1) "den Sticker" else "alle $many Sticker"} darin von diesem Gerät. Zurückholen lässt sich das Paket nicht.",
                "Entfernen", { removing = null }) {
                removing = null
                if (sid != null) account.stickers.remove(sid) else pid?.let { account.stickers.removePack(it) }
                onChanged()
            }
        }
        li.material.LiErscheinen(effectFor) { sid ->
            val entry = account.stickers.find(sid).first
            val still = remember(sid) { runCatching { io.github.veritasx1.lichat.core.Pictures.small(account.stickers.data(sid), 768) }.getOrNull() }
            EffectPreview(still, entry?.optString("effekt").orEmpty(), onCancel = { effectFor = null }) { chosen, whole -> effectFor = null; onSendWithEffect(sid, chosen, whole) }
        }
        li.material.LiErscheinen(linkOpen, li.material.LiAuftrittArt.DIALOG) { Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x66000000)).clickable { linkOpen = false }, contentAlignment = Alignment.Center) {
            Column(Modifier.liDialogFlaeche().padding(32.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell).clickable(enabled = false) {}.padding(16.dp)) {
                BasicText("Signal-Sticker-Link", style = style(17f, 600, colors.label))
                BasicText("Einen Link wie signal.art/addstickers/#pack_id=… einfügen.", style = style(13f, 400, colors.secondary),
                    modifier = Modifier.padding(vertical = 8.dp))
                BasicTextField(link, { link = it }, singleLine = true, textStyle = style(15f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
                    modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).background(colors.fill).padding(10.dp)
                        .semantics { contentDescription = "Signal-Link" })
                Row(Modifier.fillMaxWidth().padding(top = 12.dp), horizontalArrangement = Arrangement.End) {
                    TextButton("Abbrechen", colors.accent) { linkOpen = false }
                    TextButton("Weiter", colors.accent, 600, enabled = link.isNotBlank()) { linkOpen = false; onSignal(link.trim()); link = "" }
                }
            }
        } }
    }
}

/** Before a Signal pack is loaded: say where it comes from (Kompass: network only when asked). */
@Composable
fun SignalQuestion(onYes: () -> Unit, onNo: () -> Unit) {
    ChoiceSheet(listOf("Einmal von Signal laden (cdn.signal.org)"), -1, onChoose = { onYes() }, onCancel = onNo)
}

/** Before a pack is added: its name, how many, the first ones. */
@Composable
fun StickerPackPreview(pack: StickerPack, onAdd: () -> Unit, onCancel: () -> Unit) {
    val colors = palette()
    androidx.activity.compose.BackHandler(onBack = onCancel)
    Column(Modifier.liBlattFlaeche().fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars.union(WindowInsets.navigationBars))) {
        BarBox {
            Box(Modifier.align(Alignment.CenterStart).padding(start = 8.dp)) { TextButton("Abbrechen", colors.accent, onClick = onCancel) }
            BasicText("Sticker-Paket", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Hinzufügen", colors.accent, 600, onClick = onAdd) }
        }
        BasicText(pack.name, style = style(22f, 700, colors.label), maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(horizontal = 16.dp))
        BasicText(listOfNotNull("${pack.stickers.size} Sticker", pack.author.takeIf { it.isNotEmpty() }?.let { "von $it" },
            when (pack.source) { "whatsapp" -> "aus WhatsApp"; "signal" -> "aus Signal"; "telegram" -> "aus Telegram"; else -> null }).joinToString(" · "),
            style = style(15f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp))
        BasicText("Pakete sind für den eigenen Gebrauch. Sie bleiben, bis du sie entfernst – nur auf diesem Gerät, verschlüsselt.",
            style = style(13f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 16.dp))
        LazyVerticalGrid(GridCells.Fixed(4), Modifier.weight(1f).padding(8.dp)) {
            items(pack.stickers.withIndex().toList()) { (i, item) ->
                Box(Modifier.aspectRatio(1f).padding(6.dp).semantics { contentDescription = "Sticker " + (item.name.takeIf { it.isNotEmpty() }?.let { "„$it“, " } ?: "") + "${i + 1} von ${pack.stickers.size}" +
                    item.emoji.let { if (it.isNotEmpty()) ", $it" else "" } }) {
                    StickerView(item.data, item.mime, "vorschau-$i-${item.data.size}", Modifier.fillMaxSize(), animate = false)
                }
            }
        }
    }
}

/** Your own sticker from a photo: square, circle, cut out (corner colour) or without a fake checkerboard. */
@Composable
fun StickerMaker(photo: android.graphics.Bitmap, onCancel: () -> Unit, onDone: (ByteArray, String) -> Unit) {
    var effect by remember { mutableStateOf("") }
    var touched by remember { mutableIntStateOf(0) }
    val colors = palette()
    androidx.activity.compose.BackHandler(onBack = onCancel)
    val checker = remember(photo) { io.github.veritasx1.lichat.core.StickerPictures.hasCheckerboard(photo) }
    val shapes = listOf("quadrat" to "Quadratisch", "kreis" to "Rund", "freistellen" to "Freigestellt", "karo" to "Ohne Karomuster")
    var shape by remember { mutableStateOf(if (checker) "karo" else "quadrat") }
    var backdrop by remember { mutableIntStateOf(0) }
    val result by produceState<android.graphics.Bitmap?>(null, shape) {
        value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
            runCatching { io.github.veritasx1.lichat.core.StickerPictures.fromPhoto(photo, shape) }.getOrNull()
        }
    }
    Column(Modifier.liBlattFlaeche().fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars.union(WindowInsets.navigationBars))) {
        BarBox {
            Box(Modifier.align(Alignment.CenterStart).padding(start = 8.dp)) { TextButton("Abbrechen", colors.accent, onClick = onCancel) }
            BasicText("Eigener Sticker", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) {
                TextButton("Fertig", colors.accent, 600, enabled = result != null) {
                    result?.let { onDone(io.github.veritasx1.lichat.core.StickerPictures.webp(it), effect) }
                }
            }
        }
        if (checker) BasicText("Das Karomuster gehört zum Bild. Mit „Ohne Karomuster“ verschwindet es, das ist schon gewählt.",
            style = style(13f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
        // the result on a changing background, so you see what became transparent
        // Michelle: on white the cut-out looked like white/the checkerboard – start dark, a tap changes it
        val back = listOf(Color(0xFF3A3A3C), Color.White, Color(0xFF34C759))[backdrop]
        Box(Modifier.weight(1f).fillMaxWidth().padding(24.dp).clip(RoundedCornerShape(18.dp)).background(back)
            .clickable { backdrop = (backdrop + 1) % 3; touched++ }.semantics { contentDescription = "Vorschau, tippen wechselt den Hintergrund" },
            contentAlignment = Alignment.Center) {
            result?.let {
                if (effect.isNotEmpty()) EffectSticker(it, effect, Modifier.fillMaxSize().padding(16.dp), shown = touched)
                else Image(it.asImageBitmap(), contentDescription = null, contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize().padding(16.dp))
            }
        }
        EffectRow(effect) { effect = it; touched++ }
        BasicText("Durchsichtiges zeigt den Hintergrund – tippen wechselt ihn.", style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center),
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp))
        Row(Modifier.fillMaxWidth().padding(16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            shapes.forEach { (key, label) ->
                BasicText(label, style = style(14f, if (key == shape) 600 else 400, if (key == shape) colors.onMine else colors.label).copy(textAlign = TextAlign.Center),
                    maxLines = 1, modifier = Modifier.weight(1f).clip(CircleShape).background(if (key == shape) colors.mine else colors.cell)
                        .clickable(role = Role.RadioButton) { shape = key }.padding(vertical = 9.dp))
            }
        }
        Spacer(Modifier.height(4.dp))
    }
}

// ---------------------------------------------------------------------------------------------- effects (version 2)
// Only the effect's NAME came with the sticker – these sensors here make it move. They run only while the sticker is on
// screen (registered in a DisposableEffect), need no permission, send nothing anywhere; „Animationen entfernen“ stops all.

val EFFECT_NAMES = linkedMapOf("" to "Original", "kontur" to "Kontur", "comic" to "Comic", "aufgeblaeht" to "Aufgebläht",
    "glaenzend" to "Glänzend", "wackelpudding" to "Wackelnd", "glitzer" to "Glitzernd", "leuchten" to "Leuchtend")

private val WHOLE_NAMES = linkedMapOf("" to "Ohne") + io.github.veritasx1.lichat.core.EFFECTS.filterKeys { it in io.github.veritasx1.lichat.core.MEDIA_EFFECTS }

/** Effects like Apple's (and a few more) – only the name travels, the receiver's phone makes it move. */
@Composable
private fun EffectRow(effect: String, names: Map<String, String> = EFFECT_NAMES, kind: String = "Effekt", onEffect: (String) -> Unit) {
    val colors = palette()
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        names.forEach { (key, label) ->
            BasicText(label, style = style(14f, if (key == effect) 600 else 400, if (key == effect) colors.onMine else colors.label), maxLines = 1,
                modifier = Modifier.heightIn(min = 44.dp).clip(CircleShape).background(if (key == effect) colors.mine else colors.cell)
                    .clickable(role = Role.RadioButton) { onEffect(key) }.padding(horizontal = 14.dp, vertical = 11.dp)
                    .semantics { contentDescription = "$kind $label"; selected = key == effect })
        }
    }
}

/** 9eb91277: what it will look like, before it goes out. Only „Senden“ sends. */
@Composable
fun EffectPreview(still: android.graphics.Bitmap?, first: String, onCancel: () -> Unit, onSend: (effect: String, whole: String?) -> Unit) {
    val colors = palette()
    var effect by remember { mutableStateOf(first.takeIf { it in EFFECT_NAMES }.orEmpty()) }
    var touched by remember { mutableIntStateOf(1) }
    var whole by remember { mutableStateOf("") }          // 1f153144: what the message comes with, apart from the sticker's own
    fun playWhole() { if (whole.isNotEmpty() && whole !in io.github.veritasx1.lichat.core.SCREEN_EFFECTS) Effects.bubble = "sticker" to touched }
    androidx.activity.compose.BackHandler(onBack = onCancel)
    Column(Modifier.liBlattFlaeche().fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars.union(WindowInsets.navigationBars))) {
        BarBox {
            Box(Modifier.align(Alignment.CenterStart).padding(start = 8.dp)) { TextButton("Abbrechen", colors.accent, onClick = onCancel) }
            BasicText("Effekt", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Senden", colors.accent, 600) { onSend(effect, whole.ifEmpty { null }) } }
        }
        Box(Modifier.weight(1f).fillMaxWidth().clickable { touched++; playWhole() }.semantics { contentDescription = "Vorschau, Effekt ${EFFECT_NAMES[effect]}" + if (whole.isEmpty()) "" else ", beim Senden ${WHOLE_NAMES[whole]}" }, contentAlignment = Alignment.Center) {
            Box(Modifier.padding(32.dp).bubbleEffect(whole, "sticker"), contentAlignment = Alignment.Center) { if (still == null) StickerPlaceholder(Modifier.size(220.dp))
            else if (effect.isEmpty()) Image(still.asImageBitmap(), contentDescription = null, contentScale = ContentScale.Fit, modifier = Modifier.size(280.dp))
            else EffectSticker(still, effect, Modifier.size(280.dp), shown = touched) }
            if (whole in io.github.veritasx1.lichat.core.SCREEN_EFFECTS) ScreenEffect(whole, touched) {}
        }
        BasicText("Effekt am Sticker", style = style(13f, 600, colors.secondary), modifier = Modifier.padding(start = 16.dp, bottom = 6.dp).semantics { heading() })
        EffectRow(effect) { effect = it; touched++ }
        BasicText("Effekt beim Senden", style = style(13f, 600, colors.secondary), modifier = Modifier.padding(start = 16.dp, top = 12.dp, bottom = 6.dp).semantics { heading() })
        EffectRow(whole, WHOLE_NAMES, "Beim Senden") { whole = it; touched++; playWhole() }
        Spacer(Modifier.height(16.dp))
    }
}

/** Tilt of the phone, -1…1 on both axes (gravity), only while [on]. */
@Composable
private fun rememberTilt(on: Boolean): androidx.compose.runtime.State<androidx.compose.ui.geometry.Offset> {
    val context = androidx.compose.ui.platform.LocalContext.current
    val tilt = remember { mutableStateOf(androidx.compose.ui.geometry.Offset.Zero) }
    DisposableEffect(on) {
        val manager = context.getSystemService(android.content.Context.SENSOR_SERVICE) as? android.hardware.SensorManager
        val sensor = manager?.getDefaultSensor(android.hardware.Sensor.TYPE_GRAVITY) ?: manager?.getDefaultSensor(android.hardware.Sensor.TYPE_ACCELEROMETER)
        val listener = object : android.hardware.SensorEventListener {
            override fun onSensorChanged(event: android.hardware.SensorEvent) {
                val g = android.hardware.SensorManager.GRAVITY_EARTH
                val next = androidx.compose.ui.geometry.Offset((-event.values[0] / g).coerceIn(-1f, 1f), (event.values[1] / g - 0.6f).coerceIn(-1f, 1f))
                tilt.value = tilt.value + (next - tilt.value) * 0.25f            // a little smoothing
            }
            override fun onAccuracyChanged(sensor: android.hardware.Sensor?, accuracy: Int) {}
        }
        if (on && sensor != null) manager?.registerListener(listener, sensor, android.hardware.SensorManager.SENSOR_DELAY_UI)
        onDispose { manager?.unregisterListener(listener) }
    }
    return tilt
}

/** Counts shakes (a jolt clearly above gravity), only while [on]. */
@Composable
private fun rememberShakes(on: Boolean): androidx.compose.runtime.State<Int> {
    val context = androidx.compose.ui.platform.LocalContext.current
    val shakes = remember { mutableIntStateOf(0) }
    DisposableEffect(on) {
        val manager = context.getSystemService(android.content.Context.SENSOR_SERVICE) as? android.hardware.SensorManager
        val sensor = manager?.getDefaultSensor(android.hardware.Sensor.TYPE_LINEAR_ACCELERATION) ?: manager?.getDefaultSensor(android.hardware.Sensor.TYPE_ACCELEROMETER)
        var last = 0L
        val listener = object : android.hardware.SensorEventListener {
            override fun onSensorChanged(event: android.hardware.SensorEvent) {
                val (x, y, z) = Triple(event.values[0], event.values[1], event.values[2])
                var force = kotlin.math.sqrt(x * x + y * y + z * z)
                if (event.sensor.type == android.hardware.Sensor.TYPE_ACCELEROMETER) force = kotlin.math.abs(force - android.hardware.SensorManager.GRAVITY_EARTH)
                if (force > 9f && event.timestamp - last > 350_000_000L) { last = event.timestamp; shakes.intValue++ }
            }
            override fun onAccuracyChanged(sensor: android.hardware.Sensor?, accuracy: Int) {}
        }
        if (on && sensor != null) manager?.registerListener(listener, sensor, android.hardware.SensorManager.SENSOR_DELAY_GAME)
        onDispose { manager?.unregisterListener(listener) }
    }
    return shakes
}

/** Is it dark around the phone (light sensor below ~8 lux)? Only while [on]; without a light sensor: never. */
@Composable
private fun rememberDark(on: Boolean): androidx.compose.runtime.State<Boolean> {
    val context = androidx.compose.ui.platform.LocalContext.current
    val dark = remember { mutableStateOf(false) }
    DisposableEffect(on) {
        val manager = context.getSystemService(android.content.Context.SENSOR_SERVICE) as? android.hardware.SensorManager
        val sensor = manager?.getDefaultSensor(android.hardware.Sensor.TYPE_LIGHT)
        val listener = object : android.hardware.SensorEventListener {
            override fun onSensorChanged(event: android.hardware.SensorEvent) { dark.value = event.values[0] < 8f }
            override fun onAccuracyChanged(sensor: android.hardware.Sensor?, accuracy: Int) {}
        }
        if (on && sensor != null) manager?.registerListener(listener, sensor, android.hardware.SensorManager.SENSOR_DELAY_NORMAL)
        onDispose { manager?.unregisterListener(listener) }
    }
    return dark
}

/** The sticker's silhouette, grown by [radius] px, in [color] (for Kontur, Comic, Leuchten). */
fun silhouette(source: android.graphics.Bitmap, radius: Int, color: Int, blur: Float = 0f): android.graphics.Bitmap {
    val pad = radius + blur.toInt() + 2
    val out = android.graphics.Bitmap.createBitmap(source.width + 2 * pad, source.height + 2 * pad, android.graphics.Bitmap.Config.ARGB_8888)
    val canvas = android.graphics.Canvas(out)
    val alpha = source.extractAlpha()
    val paint = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
        this.color = color
        if (blur > 0f) maskFilter = android.graphics.BlurMaskFilter(blur, android.graphics.BlurMaskFilter.Blur.NORMAL)
    }
    val steps = 24
    for (i in 0 until steps) {
        val a = 2 * Math.PI * i / steps
        canvas.drawBitmap(alpha, pad + (radius * kotlin.math.cos(a)).toFloat(), pad + (radius * kotlin.math.sin(a)).toFloat(), paint)
    }
    canvas.drawBitmap(alpha, pad.toFloat(), pad.toFloat(), paint)
    return out
}

/** Comic look: colours in a few steps (like print), with a black and a white line around. */
fun comic(source: android.graphics.Bitmap): android.graphics.Bitmap {
    val px = IntArray(source.width * source.height).also { source.getPixels(it, 0, source.width, 0, 0, source.width, source.height) }
    for (i in px.indices) {
        val p = px[i]
        fun q(v: Int) = ((v + 32) / 64 * 64).coerceAtMost(255)
        px[i] = (p and 0xFF000000.toInt()) or (q((p shr 16) and 255) shl 16) or (q((p shr 8) and 255) shl 8) or q(p and 255)
    }
    val flat = android.graphics.Bitmap.createBitmap(px, source.width, source.height, android.graphics.Bitmap.Config.ARGB_8888)
    val white = silhouette(source, source.width / 40 + 8, android.graphics.Color.WHITE)
    val black = silhouette(source, source.width / 90 + 3, android.graphics.Color.BLACK)
    val out = android.graphics.Bitmap.createBitmap(white.width, white.height, android.graphics.Bitmap.Config.ARGB_8888)
    val canvas = android.graphics.Canvas(out)
    canvas.drawBitmap(white, 0f, 0f, null)
    canvas.drawBitmap(black, ((white.width - black.width) / 2).toFloat(), ((white.height - black.height) / 2).toFloat(), null)
    canvas.drawBitmap(flat, ((white.width - flat.width) / 2).toFloat(), ((white.height - flat.height) / 2).toFloat(), null)
    return out
}

/** 85a9847f: how fast it trembles and how long – three to choose from, until Olaf has. */
internal val WOBBLES = listOf(700f to 0.12f, 1200f to 0.09f, 1900f to 0.07f)
internal var wobbling = 1

/** A sticker with its effect. [live]: sensors on (in the conversation, in the maker) – off in the drawer and with reduced motion.
 *  [shown] > 0: a preview – nobody shakes the phone or sits in the dark for it, each change of the number starts it. */
@Composable
fun EffectSticker(still: android.graphics.Bitmap, effect: String, modifier: Modifier = Modifier, live: Boolean = true, shown: Int = 0) {
    val moving = live && !reduceMotion()
    val tiltOn = moving && effect in setOf("aufgeblaeht", "glaenzend", "glitzer")
    val tilt by rememberTilt(tiltOn)
    val shakes by rememberShakes(moving && effect == "wackelpudding")
    val dark by rememberDark(moving && effect == "leuchten")
    val drawn = remember(still, effect) {
        when (effect) {
            "kontur", "aufgeblaeht", "glaenzend", "glitzer", "wackelpudding" -> {
                // Apple puts a white outline around effect stickers – so do we
                val line = silhouette(still, still.width / 40 + 6, android.graphics.Color.WHITE)
                val out = android.graphics.Bitmap.createBitmap(line.width, line.height, android.graphics.Bitmap.Config.ARGB_8888)
                android.graphics.Canvas(out).apply {
                    drawBitmap(line, 0f, 0f, null)
                    drawBitmap(still, ((line.width - still.width) / 2).toFloat(), ((line.height - still.height) / 2).toFloat(), null)
                }
                out
            }
            "comic" -> comic(still)
            else -> still
        }.asImageBitmap()
    }
    val glow = remember(still, effect) {
        if (effect == "leuchten") silhouette(still, still.width / 50 + 4, 0xFF5AF0FF.toInt(), blur = still.width / 18f).asImageBitmap() else null
    }
    val glowing by androidx.compose.animation.core.animateFloatAsState(if (effect == "leuchten" && (dark || !moving || shown > 0)) 1f else 0f, label = "leuchten")
    // width, height and turn each at their own pace: together they tremble like jelly, in step they only pump
    val wobble = remember { List(3) { androidx.compose.animation.core.Animatable(0f) } }
    androidx.compose.runtime.LaunchedEffect(shakes, if (effect == "wackelpudding") shown else 0) {
        if (effect == "wackelpudding" && moving && (shakes > 0 || shown > 0)) kotlinx.coroutines.coroutineScope {
            val (stiff, damp) = WOBBLES[wobbling]
            wobble.forEachIndexed { i, one -> launch {
                one.snapTo(1f); one.animateTo(0f, androidx.compose.animation.core.spring(dampingRatio = damp, stiffness = stiff * (1f + 0.14f * i)))
            } }
        }
    }
    val sparkles = remember(still) {
        val random = java.util.Random(still.width.toLong() * 31 + still.height)
        val points = mutableListOf<Triple<Float, Float, Float>>()
        repeat(400) {
            if (points.size < 26) {
                val x = random.nextInt(still.width); val y = random.nextInt(still.height)
                if ((still.getPixel(x, y) ushr 24) > 200) points.add(Triple(x.toFloat() / still.width, y.toFloat() / still.height, random.nextFloat() * 6.28f))
            }
        }
        points
    }
    Box(modifier.graphicsLayer {
        compositingStrategy = androidx.compose.ui.graphics.CompositingStrategy.Offscreen
        if (effect == "wackelpudding") {
            scaleX = 1f + 0.12f * wobble[0].value; scaleY = 1f - 0.10f * wobble[1].value; rotationZ = 6f * wobble[2].value
        }
    }, contentAlignment = Alignment.Center) {
        glow?.let { Image(it, contentDescription = null, contentScale = ContentScale.Fit, alpha = glowing, modifier = Modifier.fillMaxSize()) }
        Image(drawn, contentDescription = null, contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize().drawWithContent {
            drawContent()
            val t = tilt
            when (effect) {
                "glaenzend" -> {
                    // holographic: a rainbow band that wanders with the tilt, only on the sticker itself
                    val shift = (t.x + t.y) * size.width
                    drawRect(androidx.compose.ui.graphics.Brush.linearGradient(
                        listOf(Color(0xFFFF5E9C), Color(0xFFFFD25E), Color(0xFF7CFF8C), Color(0xFF5ED8FF), Color(0xFFB57CFF), Color(0xFFFF5E9C)),
                        start = androidx.compose.ui.geometry.Offset(-size.width + shift, 0f), end = androidx.compose.ui.geometry.Offset(size.width + shift, size.height),
                        tileMode = androidx.compose.ui.graphics.TileMode.Mirror),
                        alpha = 0.42f, blendMode = androidx.compose.ui.graphics.BlendMode.SrcAtop)
                    drawRect(androidx.compose.ui.graphics.Brush.radialGradient(listOf(Color.White.copy(alpha = 0.55f), Color.Transparent),
                        center = androidx.compose.ui.geometry.Offset(size.width * (0.5f - t.x * 0.4f), size.height * (0.4f - t.y * 0.4f)), radius = size.minDimension * 0.45f),
                        blendMode = androidx.compose.ui.graphics.BlendMode.SrcAtop)
                }
                "aufgeblaeht" -> {
                    // puffy: light from where the phone leans, shade on the other side
                    val light = androidx.compose.ui.geometry.Offset(size.width * (0.5f - t.x * 0.35f), size.height * (0.32f - t.y * 0.35f))
                    drawRect(androidx.compose.ui.graphics.Brush.radialGradient(listOf(Color.White.copy(alpha = 0.6f), Color.White.copy(alpha = 0f)),
                        center = light, radius = size.minDimension * 0.55f), blendMode = androidx.compose.ui.graphics.BlendMode.SrcAtop)
                    drawRect(androidx.compose.ui.graphics.Brush.radialGradient(listOf(Color.Transparent, Color.Black.copy(alpha = 0.28f)),
                        center = light, radius = size.minDimension * 0.85f), blendMode = androidx.compose.ui.graphics.BlendMode.SrcAtop)
                }
                "glitzer" -> {
                    // the drawn picture has the white outline around it: map sticker pixels into it
                    val box = kotlin.math.min(size.width / drawn.width, size.height / drawn.height)
                    val left = (size.width - drawn.width * box) / 2 + (drawn.width - still.width) / 2f * box
                    val top = (size.height - drawn.height * box) / 2 + (drawn.height - still.height) / 2f * box
                    for ((x, y, phase) in sparkles) {
                        val power = kotlin.math.sin(phase + t.x * 7f + t.y * 5f).coerceAtLeast(0f).let { it * it * it * it }
                        if (power < 0.05f) continue
                        val c = androidx.compose.ui.geometry.Offset(left + x * still.width * box, top + y * still.height * box)
                        val r = size.minDimension * 0.035f * (0.5f + power)
                        drawLine(Color.White.copy(alpha = power), c.copy(x = c.x - r), c.copy(x = c.x + r), strokeWidth = r / 4)
                        drawLine(Color.White.copy(alpha = power), c.copy(y = c.y - r), c.copy(y = c.y + r), strokeWidth = r / 4)
                        drawCircle(Color.White.copy(alpha = power), r / 4, c)
                    }
                }
            }
        })
    }
}
