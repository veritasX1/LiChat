package io.github.veritasx1.lichat.ui

import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.FunkGespraech
import io.github.veritasx1.lichat.core.KameraUndLeuchte
import io.github.veritasx1.lichat.core.Licht
import io.github.veritasx1.lichat.core.LichtGeraet
import io.github.veritasx1.lichat.core.Morsen
import uniffi.lichat_core.Gesehen

const val BLITZE = "Höchstens drei Blitze je Sekunde. Wer empfindlich auf flackerndes Licht reagiert, sollte nicht hinsehen."

/** About how long, in words. */
fun dauer(seconds: Int) = if (seconds < 90) "$seconds Sekunden" else "${Math.round(seconds / 6f) / 10f} Minuten".replace('.', ',')

/** A conversation by light (9dc45951): the torch blinks the same encrypted packets, the other one's camera reads them. Camera and
 *  torch are on only while this is on screen. Before anything blinks it says how long that takes. */
@Composable
fun lichtModus(account: Account, cid: String, onChanged: () -> Unit, onClose: () -> Unit, device: LichtGeraet? = null): TonModus {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current
    val view = remember { if (device == null) PreviewView(context).apply { scaleType = PreviewView.ScaleType.FIT_CENTER } else null }
    var note by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(true) }
    var blinking by remember { mutableStateOf(false) }
    var ended by remember { mutableStateOf(false) }
    var used by remember { mutableStateOf(false) }
    var round by remember { mutableIntStateOf(0) }
    var asked by remember { mutableStateOf<Pair<String, () -> Unit>?>(null) }        // waits for „Blinken“
    val light = remember(cid, round) { Licht(device ?: KameraUndLeuchte(context, lifecycle, view!!), { note = it }, { blinking = it }) }
    val talk = remember(cid, round) {
        FunkGespraech(account, cid, show = { what, going -> note = what; busy = going }, news = { used = true; onChanged() },
            over = { reason -> note = reason ?: ""; busy = false; blinking = false; ended = true }, carrier = light)
    }
    DisposableEffect(talk) { ended = false; busy = true; talk.open(); onDispose { talk.close() } }
    val screen = LocalView.current
    DisposableEffect(ended) { screen.keepScreenOn = !ended; onDispose { screen.keepScreenOn = false } }
    LeavingStops { talk.close(); if (!ended) { note = "Angehalten."; busy = false; blinking = false; ended = true } }
    val close = { talk.close(); onClose() }
    val ansage = rememberAnsage(account, cid, "licht", active = (busy || blinking) && !ended, open = !busy && !blinking && !ended)
    return TonModus(bar = {
        LichtLeiste(account.title(cid), note, !used, close, asked?.first, blinking,
            onBlink = { asked?.let { (text, taken) -> asked = null; ansage.first(Licht.seconds(text) + Licht.ANSWER_S) { talk.send(text, taken) } } },
            onNot = { asked = null }, onAbort = { light.abort(); talk.abort() }, onAgain = if (ended) ({ round++ }) else null, ansage = ansage) {
            if (view != null && !ended && !blinking) AndroidView({ view }, Modifier.fillMaxSize())
        }
    }, ready = !busy && !blinking && !ended && asked == null && !ansage.waiting, close = close, glyph = Glyph.Torch, placeholder = "Nachricht per Lichtkopplung", label = "Per Lichtkopplung senden") { text, taken ->
        val long = text.trim().let { it.codePointCount(0, it.length) }
        when {
            busy || blinking || ended || ansage.waiting -> {}
            long > Licht.CHARS || text.trim().toByteArray().size > 100 -> note = "Zu lang für die Lichtkopplung: $long von höchstens ${Licht.CHARS} Zeichen."
            else -> asked = text to taken
        }
    }
}

@Composable
fun LichtLeiste(who: String, note: String, explain: Boolean, onClose: () -> Unit, asked: String?, blinking: Boolean, onBlink: () -> Unit, onNot: () -> Unit,
                onAbort: () -> Unit, onAgain: (() -> Unit)? = null, ansage: Ansage? = null, picture: @Composable () -> Unit) =
    TonLeiste(who, note, null, explain && asked == null, onClose, onAgain, "Lichtkopplung", Glyph.Torch, "Noch einmal",
        "Schaltet die Lichtkopplung auch auf dem Gerät von $who ein. Alle sehen das Blinken, lesen kann nur dieses Gespräch.",
        picture = if (onAgain == null && !blinking) picture else null) {
        val colors = palette()
        ansage?.let { AnsageZeile(it, who) }
        when {
            asked != null -> {
                BasicText("Blinkt etwa ${dauer(Licht.seconds(asked))}, die Bestätigung danach noch einmal ${Licht.ANSWER_S}. Kommt keine, blinkt es ein zweites Mal. $BLITZE",
                    style = style(13f, 400, colors.secondary), modifier = Modifier.padding(end = 8.dp, bottom = 2.dp).semantics { liveRegion = LiveRegionMode.Polite })
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    TextButton("Doch nicht", colors.accent, onClick = onNot)
                    TextButton("Blinken", colors.accent, 600, onClick = onBlink)
                }
            }
            blinking -> TextButton("Blinken abbrechen", colors.red, 600, onClick = onAbort)
        }
    }

/** Real Morse in a conversation (Olaf 26.12.): readable by everybody, and the bar and every bubble say so. */
@Composable
fun morseModus(account: Account, cid: String, onChanged: () -> Unit, onClose: () -> Unit, ton: Boolean = false, device: LichtGeraet? = null): TonModus {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current
    val view = remember { if (device == null && !ton) PreviewView(context).apply { scaleType = PreviewView.ScaleType.FIT_CENTER } else null }
    val levels = remember { androidx.compose.runtime.mutableStateListOf<Float>() }
    var note by remember { mutableStateOf(if (ton) Morsen.HEARS else Morsen.READY) }
    var typed by remember { mutableStateOf("") }
    var blinking by remember { mutableStateOf(false) }
    var ended by remember { mutableStateOf(false) }
    var used by remember { mutableStateOf(false) }
    var round by remember { mutableIntStateOf(0) }
    val talk = remember(cid, round) {
        Morsen(account, cid, device ?: if (ton) io.github.veritasx1.lichat.core.Morseton { levels.add(it); if (levels.size > 60) levels.removeAt(0) } else KameraUndLeuchte(context, lifecycle, view!!), show = { note = it }, news = { used = true; onChanged() },
            blinking = { blinking = it }, over = { note = it; ended = true })
    }
    val audio = context.getSystemService(android.content.Context.AUDIO_SERVICE) as android.media.AudioManager
    DisposableEffect(talk) {
        ended = false
        // A call or another player: quiet at once.
        val focus = if (!ton || device != null) null else android.media.AudioFocusRequest.Builder(android.media.AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE)
            .setOnAudioFocusChangeListener({ change -> if (change < 0 && change != android.media.AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK && !ended) {
                talk.close(); note = "Angehalten."; ended = true; levels.clear() } }, android.os.Handler(android.os.Looper.getMainLooper())).build()
        if (focus == null || audio.requestAudioFocus(focus) == android.media.AudioManager.AUDIOFOCUS_REQUEST_GRANTED) talk.open()
        else { note = "Der Ton ist gerade belegt, zum Beispiel durch einen Anruf."; ended = true }
        onDispose { talk.close(); focus?.let(audio::abandonAudioFocusRequest) }
    }
    val screen = LocalView.current
    DisposableEffect(ended) { screen.keepScreenOn = !ended; onDispose { screen.keepScreenOn = false } }
    LeavingStops { talk.close(); if (!ended) { note = "Angehalten."; ended = true; levels.clear() } }
    val close = { talk.close(); onClose() }
    val ansage = rememberAnsage(account, cid, if (ton) "morseton" else "morselicht", active = blinking && !ended, open = !blinking && !ended)
    val seconds = remember(typed) { if (typed.isBlank()) 0 else Morsen.seconds(typed.trim(), ton) }
    val long = typed.trim().let { it.codePointCount(0, it.length) }
    return TonModus(bar = {
        MorseLeiste(note, !used, close, when {
            blinking || typed.isBlank() -> null
            long > Morsen.CHARS -> "Zu lang: $long von höchstens ${Morsen.CHARS} Zeichen."
            seconds == 0 -> "Daran gibt es nichts zu morsen."
            else -> "Morst etwa ${dauer(seconds)}."
        }, blinking, onAbort = { talk.abort() }, onAgain = if (ended) ({ round++ }) else null, levels = if (ton && !blinking) levels else null, ton = ton, ansage = ansage, who = account.title(cid)) {
            if (view != null && !ended && !blinking) AndroidView({ view }, Modifier.fillMaxSize())
        }
    }, ready = !blinking && !ended && !ansage.waiting && seconds > 0 && long <= Morsen.CHARS, close = close, glyph = Glyph.Morse, placeholder = "Text zum Morsen", label = "Morsen",
        typed = { typed = it; talk.rest() }) { text, taken ->
        if (ton && device == null && audio.getStreamVolume(android.media.AudioManager.STREAM_MUSIC) == 0) note = "Die Medienlautstärke ist aus – lauter stellen und noch einmal."
        else ansage.first(seconds) { if (talk.send(text.trim())) taken() }
    }
}

@Composable
fun MorseLeiste(note: String, explain: Boolean, onClose: () -> Unit, length: String?, blinking: Boolean, onAbort: () -> Unit, onAgain: (() -> Unit)? = null,
                levels: List<Float>? = null, ton: Boolean = false, ansage: Ansage? = null, who: String = "", picture: @Composable () -> Unit) =
    TonLeiste("", note, levels, explain, onClose, onAgain, if (ton) "Morsen mit Ton" else "Morsen mit Licht", Glyph.Morse, "Noch einmal",
        if (ton) "Alle in Hörweite hören es, und niemand kann sicher sagen, wer morst." else "Niemand kann sicher sagen, wer blinkt. $BLITZE",
        picture = if (!ton && onAgain == null && !blinking) picture else null, warning = "Unverschlüsselt, jeder kann mitlesen.", length = length) {
        ansage?.let { AnsageZeile(it, who) }
        if (blinking) TextButton("Morsen abbrechen", palette().red, 600, onClick = onAbort)
    }
