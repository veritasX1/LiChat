package io.github.veritasx1.lichat.ui

import android.content.Context
import android.media.AudioManager
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.waitForUpOrCancellation
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.Ton
import io.github.veritasx1.lichat.core.TonListener
import io.github.veritasx1.lichat.core.TonPlayer
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import li.material.liAbdunkeln
import li.material.liDialogFlaeche

const val TON_HINT = "Alle in Hörweite können mithören."

/** „Per Ton senden“ (327fac86): plays once per tap, never by itself, and stops when it leaves the screen.
 *  [makeLink] runs off the main thread. */
@Composable
fun TonSenden(hint: String = TON_HINT, label: String = "Per Ton senden", atOnce: Boolean = false, makeLink: () -> String) {
    val colors = palette()
    val context = LocalContext.current
    val player = remember { TonPlayer() }
    var going by remember { mutableIntStateOf(if (atOnce) 1 else 0) }       // „Kontakt per Ton teilen“ was the tap
    var sending by remember { mutableStateOf(atOnce) }
    var note by remember { mutableStateOf(hint) }
    LeavingStops { player.stop(); sending = false; note = hint }
    LaunchedEffect(going) {
        if (going == 0) return@LaunchedEffect
        try {
            val pcm = withContext(Dispatchers.IO) { Ton.sound(makeLink()) }
            val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
            note = if (audio.getStreamVolume(AudioManager.STREAM_MUSIC) == 0) "Die Medienlautstärke ist aus – lauter stellen und noch einmal."
                else "Töne laufen, etwa ${maxOf(1, Math.round(pcm.size / 96000f))} Sekunden …"
            val silent = note.startsWith("Die Medien")
            if (silent) sending = false
            else player.play(pcm) { error -> sending = false; note = error ?: hint }
        } catch (e: LiChatException) {
            sending = false
            note = e.message ?: ""
        }
    }
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        TextButton(if (sending) "Wird gesendet …" else if (going > 0) "Noch einmal ${label.replaceFirstChar(Char::lowercase)}" else label, colors.accent, enabled = !sending) {
            sending = true
            going++
        }
        BasicText(note, style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center),
            modifier = Modifier.padding(horizontal = 32.dp).semantics { liveRegion = LiveRegionMode.Polite })
    }
}

/** „Per Ton empfangen“: the microphone until a link of this [kind] was heard, at most a minute, and only while on screen.
 *  What was heard is only shown – [onAccept] comes after a tap, whoever played it. */
@Composable
fun TonEmpfangen(kind: String, onAccept: (Ton.Heard) -> Unit, onClose: () -> Unit) {
    val ear = remember { TonListener() }
    var level by remember { mutableFloatStateOf(0f) }
    var note by remember { mutableStateOf("Hört zu …") }
    var heard by remember { mutableStateOf<Ton.Heard?>(null) }
    LeavingStops { ear.stop(); if (heard == null) { level = 0f; note = "Angehalten. Zum Weiterhören noch einmal öffnen." } }
    LaunchedEffect(Unit) {
        ear.start(heard = {
            if (it.kind == kind) { ear.stop(); heard = it }
            else if (it.kind.isEmpty()) note = "Gehört, aber das ist kein gültiger Code von LiChat. Hört weiter zu …"
            else note = "Gehört: ${tonKind(it.kind)}. Hier wird ${tonKind(kind)} gebraucht. Hört weiter zu …"
        }, over = { error -> level = 0f; note = error ?: "Nichts gehört. Lauter stellen, näher heran und noch einmal versuchen." }, level = { level = it })
    }
    val found = heard
    if (found == null) TonHoert(level, note, kind == "kontakt") { ear.stop(); onClose() } else TonGehoert(found, { onAccept(found) }, onClose)
}

private fun tonKind(kind: String) = when (kind) { "einladung" -> "eine Einladung"; "kontakt" -> "ein Kontakt"; else -> "ein neues Gerät" }

/** „Akustikkoppler“ (f0e9923d): a conversation that sounds instead of using the network (Olaf 26.12.: transcript and input stay
 *  as they are, a tap on „Senden“ plays it). A bar says so all the time, and „Senden“ carries the same sign. */
class TonModus(val bar: @Composable () -> Unit, val ready: Boolean, val close: () -> Unit, val glyph: Glyph = Glyph.Handset,
               val placeholder: String = "Nachricht als Ton", val label: String = "Als Ton senden", val typed: (String) -> Unit = {},
               /** taken: it is on its way as sound – only then the input is emptied. */
               val send: (text: String, taken: () -> Unit) -> Unit)

/** Microphone and tones run only while this is on screen; it ends with „Fertig“, back, leaving the conversation or the app, a
 *  call or two quiet minutes. Nothing sounds before „Senden“. */
@Composable
fun tonModus(account: io.github.veritasx1.lichat.core.Account, cid: String, onChanged: () -> Unit, onClose: () -> Unit,
             device: io.github.veritasx1.lichat.core.TonGeraet? = null): TonModus {
    val context = LocalContext.current
    var note by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(true) }
    var ended by remember { mutableStateOf(false) }
    var used by remember { mutableStateOf(false) }           // something went through: no need to explain any more
    val levels = remember { androidx.compose.runtime.mutableStateListOf<Float>() }
    var round by remember { mutableIntStateOf(0) }           // „Wieder zuhören“
    val talk = remember(cid, round) {
        io.github.veritasx1.lichat.core.TonGespraech(account, cid, show = { what, going -> note = what; busy = going },
            news = { used = true; onChanged() },
            over = { reason -> note = reason ?: ""; busy = false; ended = true; levels.clear() },
            level = { levels.add(it); if (levels.size > 60) levels.removeAt(0) },
            device = device ?: io.github.veritasx1.lichat.core.EchtesTonGeraet())
    }
    // A call or another player: quiet at once.
    DisposableEffect(talk) {
        val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val stop = { if (!ended) { talk.close(); note = "Angehalten."; busy = false; ended = true; levels.clear() } }
        ended = false; busy = true
        val focus = android.media.AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE)
            .setOnAudioFocusChangeListener({ change -> if (change < 0 && change != AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK) stop() },
                android.os.Handler(android.os.Looper.getMainLooper())).build()
        if (audio.requestAudioFocus(focus) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED || device != null) talk.open()
        else { note = "Der Ton ist gerade belegt, zum Beispiel durch einen Anruf."; busy = false; ended = true }
        onDispose { talk.close(); audio.abandonAudioFocusRequest(focus) }
    }
    val view = androidx.compose.ui.platform.LocalView.current
    DisposableEffect(ended) { view.keepScreenOn = !ended; onDispose { view.keepScreenOn = false } }
    LeavingStops { talk.close(); if (!ended) { note = "Angehalten."; busy = false; ended = true; levels.clear() } }
    val close = { talk.close(); onClose() }
    val ansage = rememberAnsage(account, cid, "ton", active = busy && !ended, open = !busy && !ended)
    return TonModus(bar = {
        if (account.members(cid).size > 2) TonLeiste(account.title(cid), note, levels, !used, close, if (ended) ({ round++ }) else null, about = TON_GRUPPE)
        else TonLeiste(account.title(cid), note, levels, !used, close, if (ended) ({ round++ }) else null) { AnsageZeile(ansage, account.title(cid)) } },
        ready = !busy && !ended && !ansage.waiting, close = close) { text, taken ->
        val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val long = text.trim().let { it.codePointCount(0, it.length) }
        talk.rest()
        when {
            busy || ended || ansage.waiting -> {}
            long > io.github.veritasx1.lichat.core.SOUND_CHARS -> note = "Zu lang für Töne: $long von höchstens ${io.github.veritasx1.lichat.core.SOUND_CHARS} Zeichen."
            audio.getStreamVolume(AudioManager.STREAM_MUSIC) == 0 && device == null -> note = "Die Medienlautstärke ist aus – lauter stellen und noch einmal."
            else -> ansage.first(20 + long / 8, known = talk.met) { talk.send(text, taken) }
        }
    }
}

/** The same by Bluetooth (9dc45951): the radio is on only while this is on screen. */
@Composable
fun funkModus(account: io.github.veritasx1.lichat.core.Account, cid: String, onChanged: () -> Unit, onClose: () -> Unit,
              /** 321eebee: a Meshtastic radio carries it; "" = Bluetooth from phone to phone. */
              radio: String = ""): TonModus {
    val context = LocalContext.current
    var note by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(true) }
    var ended by remember { mutableStateOf(false) }
    var used by remember { mutableStateOf(false) }
    var round by remember { mutableIntStateOf(0) }
    val talk = remember(cid, round) {
        io.github.veritasx1.lichat.core.FunkGespraech(account, cid, show = { what, going -> note = what; busy = going },
            news = { used = true; onChanged() }, over = { reason -> note = reason ?: ""; busy = false; ended = true },
            carrier = if (radio.isEmpty()) io.github.veritasx1.lichat.core.Bluetooth(context.applicationContext)
                else io.github.veritasx1.lichat.core.Meshtastic(io.github.veritasx1.lichat.core.Meshtastic.line(context.applicationContext, radio)) { note = it })
    }
    DisposableEffect(talk) { ended = false; busy = true; talk.open(); onDispose { talk.close() } }
    val view = androidx.compose.ui.platform.LocalView.current
    DisposableEffect(ended) { view.keepScreenOn = !ended; onDispose { view.keepScreenOn = false } }
    LeavingStops { talk.close(); if (!ended) { note = "Angehalten."; busy = false; ended = true } }
    val close = { talk.close(); onClose() }
    val name = if (radio.isEmpty()) "Bluetooth" else "Funkgerät"
    val again = if (ended) ({ round++; Unit }) else null
    return TonModus(bar = { if (radio.isEmpty()) FunkLeiste(account.title(cid), note, !used, close, again) else MeshLeiste(account.title(cid), note, !used, close, again) },
        ready = !busy && !ended, close = close, glyph = if (radio.isEmpty()) Glyph.Bluetooth else Glyph.Mesh, placeholder = "Nachricht per $name", label = "Per $name senden") { text, taken ->
        val long = text.trim().let { it.codePointCount(0, it.length) }
        when {
            busy || ended -> {}
            long > io.github.veritasx1.lichat.core.SOUND_CHARS -> note = "Zu lang: $long Zeichen, höchstens ${io.github.veritasx1.lichat.core.SOUND_CHARS} gehen."
            else -> talk.send(text, taken)
        }
    }
}

@Composable
fun FunkLeiste(who: String, note: String, explain: Boolean, onClose: () -> Unit, onAgain: (() -> Unit)? = null) =
    TonLeiste(who, note, null, explain, onClose, onAgain, "Per Bluetooth", Glyph.Bluetooth, "Noch einmal suchen",
        "$who muss im Gespräch auch auf „Per Bluetooth“ tippen. Ihr müsst nichts koppeln, und lesen könnt es nur ihr beide." +
            if (android.os.Build.VERSION.SDK_INT < 31) " Dieses Handy wird nur gefunden, selbst suchen kann es nicht." else "")

@Composable
fun MeshLeiste(who: String, note: String, explain: Boolean, onClose: () -> Unit, onAgain: (() -> Unit)? = null) =
    TonLeiste(who, note, null, explain, onClose, onAgain, "Per Funkgerät (Versuch)", Glyph.Mesh, "Noch einmal verbinden",
        "$who muss im Gespräch auch auf „Per Funkgerät (Versuch)“ tippen. Lesen könnt es nur ihr beide. Fremde Funkgeräte leiten es weiter und sehen dabei die Nummer deines Funkgeräts.")

/** Without a network the conversation offers the ways that go without – only offers, a tap starts one (Olaf 26.12., 68425a40). */
@Composable
fun TonAngebot(who: String, onStart: () -> Unit, onRadio: (() -> Unit)? = null, group: Boolean = false) {
    val colors = palette()
    Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp).clip(RoundedCornerShape(18.dp)).background(colors.fill).padding(start = 14.dp, end = 6.dp),
        verticalAlignment = Alignment.CenterVertically) {
        GlyphIcon(Glyph.Handset, colors.accent, 24.dp)
        BasicText(if (group) "Ist jemand aus „$who“ in der Nähe?" else "Ist $who in der Nähe?", style = style(15f, 400, colors.label), modifier = Modifier.weight(1f).padding(start = 10.dp, top = 8.dp, bottom = 8.dp)
            .semantics { liveRegion = LiveRegionMode.Polite })
        Column(horizontalAlignment = Alignment.End) {
            onRadio?.let { TextButton("Per Bluetooth", colors.accent, 600, onClick = it) }
            TextButton("Per Ton", colors.accent, 600, onClick = onStart)
        }
    }
}

const val TON_GRUPPE = "Die anderen müssen in dieser Gruppe auch auf „Per Ton“ tippen. Alle in Hörweite hören die Töne, lesen kann sie nur " +
    "diese Gruppe. Die Geräte bestätigen nacheinander."

/** The bar above the input: that this conversation sounds now, what is going on, and the way out. */
@Composable
fun TonLeiste(who: String, note: String, levels: List<Float>?, explain: Boolean, onClose: () -> Unit, onAgain: (() -> Unit)? = null,
              title: String = "Per Ton", glyph: Glyph = Glyph.Handset, again: String = "Wieder zuhören",
              about: String = "$who muss im Gespräch auch auf „Per Ton“ tippen. Alle in Hörweite hören die Töne, lesen könnt sie nur ihr beide.",
              /** What the camera sees, small beside the words: the transcript stays readable, also over the keyboard. */
              picture: (@Composable () -> Unit)? = null, warning: String? = null, length: String? = null,
              extra: @Composable () -> Unit = {}) {
    val colors = palette()
    val keyboard = androidx.compose.foundation.layout.WindowInsets.ime.getBottom(androidx.compose.ui.platform.LocalDensity.current) > 0
    androidx.activity.compose.BackHandler(onBack = onClose)
    Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp).clip(RoundedCornerShape(18.dp)).background(colors.fill).padding(start = 14.dp, end = 6.dp, bottom = 10.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            if (picture == null) GlyphIcon(glyph, colors.accent, 26.dp)
            else Box(Modifier.padding(top = 10.dp).size(if (keyboard) 60.dp else 84.dp, if (keyboard) 80.dp else 112.dp).clip(RoundedCornerShape(12.dp)).background(Color.Black)
                .semantics { contentDescription = "Bild der Kamera" }) { picture() }
            Column(Modifier.weight(1f).padding(start = 10.dp, top = 8.dp, bottom = 4.dp)) {
                BasicText(title, style = style(15f, 600, colors.accent))
                warning?.let { BasicText(it, style = style(13f, 600, colors.red), modifier = Modifier.saidAtOnce()) }
                BasicText(note, style = style(15f, 400, colors.label), modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                length?.let { BasicText(it, style = style(13f, 400, colors.secondary)) }
            }
            TextButton("Fertig", colors.accent, 600, onClick = onClose)
        }
        if (explain && !(keyboard && picture != null)) BasicText(about,
            style = style(13f, 400, colors.secondary), modifier = Modifier.padding(end = 8.dp, bottom = 4.dp))
        extra()
        if (onAgain != null) Row { Spacer(Modifier.width(24.dp)); TextButton(again, colors.accent, 600, onClick = onAgain) }
        else if (levels != null) androidx.compose.foundation.Canvas(Modifier.padding(end = 8.dp, top = 4.dp).fillMaxWidth().height(24.dp).clearAndSetSemantics {}) {
            val step = size.width / 60
            for (i in 0 until 60) {
                val loud = kotlin.math.sqrt(levels.getOrElse(levels.size - 60 + i) { 0f }).coerceIn(0f, 1f)
                val half = maxOf(step * 0.25f, loud * size.height / 2)
                val x = (i + 0.5f) * step
                drawLine(if (loud > 0.02f) colors.accent else colors.tertiary, androidx.compose.ui.geometry.Offset(x, size.height / 2 - half),
                    androidx.compose.ui.geometry.Offset(x, size.height / 2 + half), step * 0.5f, androidx.compose.ui.graphics.StrokeCap.Round)
            }
        }
    }
}

@Composable
internal fun LeavingStops(stop: () -> Unit) {
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle) {
        val observer = LifecycleEventObserver { _, event -> if (event == Lifecycle.Event.ON_STOP) stop() }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer); stop() }
    }
}

@Composable
internal fun TonCard(title: String, onClose: () -> Unit, content: @Composable () -> Unit) {
    val colors = palette()
    androidx.activity.compose.BackHandler(onBack = onClose)
    Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x66000000)).clickable(enabled = false) {}.windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime)), contentAlignment = Alignment.Center) {
        Column(Modifier.liDialogFlaeche().padding(32.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell).padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally) {
            BasicText(title, style = style(17f, 600, colors.label).copy(textAlign = TextAlign.Center))
            content()
        }
    }
}

@Composable
fun TonHoert(level: Float, note: String, contact: Boolean = false, onCancel: () -> Unit) = TonCard(if (contact) "Kontakt per Ton empfangen" else "Per Ton empfangen", onCancel) {
    val colors = palette()
    BasicText("Halte die Geräte nah aneinander und tippe auf dem anderen Gerät auf „${if (contact) "Per Ton teilen" else "Per Ton senden"}“. " +
        "Das Mikrofon ist höchstens ${Ton.LISTEN_S} Sekunden an, nichts wird aufgenommen.",
        style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(vertical = 8.dp))
    Box(Modifier.padding(vertical = 10.dp).fillMaxWidth().height(6.dp).clip(CircleShape).background(colors.fill).clearAndSetSemantics {}) {
        Box(Modifier.fillMaxWidth(kotlin.math.sqrt(level).coerceIn(0f, 1f)).fillMaxHeight().background(colors.accent))
    }
    BasicText(note, style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center),
        modifier = Modifier.padding(vertical = 6.dp).semantics { liveRegion = LiveRegionMode.Polite })
    TextButton("Abbrechen", colors.accent, 600, onClick = onCancel)
}

/** What was heard, before anything happens with it: purpose, server and name. */
@Composable
fun TonGehoert(heard: Ton.Heard, onYes: () -> Unit, onNo: () -> Unit, bySound: Boolean = true) {
    val colors = palette()
    val (title, hint, yes) = when (heard.kind) {
        "einladung" -> Triple("Einladung gehört", "Stimmt der Server? Danach gibst du deinen Namen ein.", "Übernehmen")
        "kontakt" -> Triple(if (bySound) "Kontakt gehört" else "Kontakt hinzufügen?", "${if (bySound) "Ein Kontakt per Ton" else "Ein weitergegebener Kontakt"} gilt noch nicht als geprüft. Vergleicht dafür im Gespräch den Sicherheitscode.", "Hinzufügen")
        else -> Triple("Neues Gerät gehört", "Ein Gerät möchte sich mit deinem Account verbinden. Mach nur weiter, wenn es deins ist und neben dir liegt. Gleich vergleichst du die Zahl auf beiden Geräten.", "Weiter")
    }
    TonCard(title, onNo) {
        if (heard.kind == "kontakt") BasicText(heard.text, style = style(20f, 600, colors.label), modifier = Modifier.padding(top = 10.dp))
        BasicText("Server: ${heard.server.removePrefix("https://")}", style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center),
            modifier = Modifier.padding(top = 8.dp))
        BasicText(hint, style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(vertical = 8.dp))
        Row(Modifier.fillMaxWidth().padding(top = 4.dp), horizontalArrangement = Arrangement.SpaceBetween) {
            TextButton("Abbrechen", colors.accent, onClick = onNo)
            TextButton(yes, colors.accent, 600, onClick = onYes)
        }
    }
}

/** „Rundruf“ (9794eef5, a3c94ea7): hears every way at once and calls by the chosen one, or by all. Open only while this is on screen.
 *  [mic], [funk]: allowed; [mesh]: the radio, or ""; [onLight]: Morse with the lamp needs the camera and has its own bar. */
@Composable
fun rufModus(account: io.github.veritasx1.lichat.core.Account, mic: Boolean, funk: Boolean?, mesh: String, onChanged: () -> Unit, onClose: () -> Unit,
             onLight: (() -> Unit)? = null, carriers: List<io.github.veritasx1.lichat.core.RufTraeger>? = null): TonModus {
    val context = LocalContext.current
    var note by remember { mutableStateOf("") }
    var calling by remember { mutableStateOf(false) }
    var ended by remember { mutableStateOf(false) }
    var typed by remember { mutableStateOf("") }
    var way by remember { mutableStateOf(io.github.veritasx1.lichat.Settings.callWay(context)) }
    var without by remember { mutableStateOf(emptyMap<String, String>()) }
    val levels = remember { androidx.compose.runtime.mutableStateListOf<Float>() }
    var round by remember { mutableIntStateOf(0) }
    val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    // A call or another player: quiet at once. Taken already: the other ways do without the sound.
    var stop: () -> Unit = {}
    val focus = remember(round) { if (!mic || carriers != null) null else android.media.AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE)
        .setOnAudioFocusChangeListener({ change -> if (change < 0 && change != AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK) stop() },
            android.os.Handler(android.os.Looper.getMainLooper())).build() }
    val sound = remember(round) { mic && (focus == null || audio.requestAudioFocus(focus) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED) }
    val talk = remember(round) {
        io.github.veritasx1.lichat.core.Ruf(account, carriers ?: listOfNotNull(
                if (sound) io.github.veritasx1.lichat.core.RufOhr { levels.add(it); if (levels.size > 60) levels.removeAt(0) } else null,
                if (funk == true) io.github.veritasx1.lichat.core.RufFunk(context.applicationContext) else null,
                if (mesh.isNotEmpty() && (mesh != io.github.veritasx1.lichat.core.Meshtastic.BLUETOOTH || funk == true))
                    io.github.veritasx1.lichat.core.RufMesh(io.github.veritasx1.lichat.core.Meshtastic.line(context.applicationContext, mesh)) else null),
            show = { note = it }, news = onChanged, calling = { calling = it }, over = { note = it; calling = false; ended = true; levels.clear() }, without = { without = it })
    }
    stop = { talk.close(); if (!ended) { note = "Angehalten."; calling = false; ended = true; levels.clear() } }
    DisposableEffect(talk) {
        ended = false
        talk.open(listOfNotNull(
            if (carriers != null || sound) null else "Töne und Morsen" to if (mic) "Der Ton ist gerade belegt, zum Beispiel durch einen Anruf." else "LiChat darf das Mikrofon nicht benutzen.",
            if (funk == false) "Bluetooth" to "LiChat darf Geräte in der Nähe nicht finden." else null).toMap())
        onDispose { talk.close(); focus?.let(audio::abandonAudioFocusRequest) }
    }
    val view = androidx.compose.ui.platform.LocalView.current
    DisposableEffect(ended) { view.keepScreenOn = !ended; onDispose { view.keepScreenOn = false } }
    LeavingStops { stop() }
    val close = { talk.close(); onClose() }
    val ways = remember(without, ended, talk) { if (ended) emptyList() else talk.ways }
    val chosen = if (way == "alle" && ways.size > 1) ways else listOf(way.takeIf { it in ways } ?: ways.firstOrNull() ?: "")
    val fits = remember(typed, chosen) { chosen.filter { io.github.veritasx1.lichat.core.Ruf.problem(typed, it) == null } }
    val length = remember(typed, chosen, calling) {
        when {
            typed.isBlank() || ended || ways.isEmpty() -> null
            calling -> "Dein Rundruf läuft noch. Danach kannst du den nächsten senden."
            fits.isEmpty() -> io.github.veritasx1.lichat.core.Ruf.problem(typed, chosen[0])
            else -> rufDauer(typed, fits) + (chosen - fits.toSet()).joinToString("") { " Ohne ${io.github.veritasx1.lichat.core.Ruf.name(it)}, dafür ist der Text nicht geeignet." }
        }
    }
    return TonModus(bar = { RufLeiste(note, close, if (ended) ({ round++; Unit }) else null, if (sound && !calling && "ton" in ways) levels else null, length, ways,
            if (chosen.size > 1) "alle" else chosen[0], { way = it; io.github.veritasx1.lichat.Settings.setCallWay(context, it) }, onLight?.let { light -> { talk.close(); light() } }, without, if (calling) talk::abort else null) },
        ready = !calling && !ended && fits.isNotEmpty(), close = close, glyph = Glyph.Megaphone, placeholder = "Rundruf an alle",
        label = "Rundruf an alle senden", typed = { typed = it; talk.rest() }) { text, taken ->
        if (carriers == null && fits.any { it == "ton" || it == "morseton" } && audio.getStreamVolume(AudioManager.STREAM_MUSIC) == 0) note = "Die Medienlautstärke ist aus – lauter stellen und noch einmal."
        else if (talk.send(text, if (chosen.size > 1) chosen else fits)) taken()
    }
}

/** „Etwa 40 s: Töne 3 s, Morsen 37 s.“ Sounds go one after the other, the radio meanwhile. */
internal fun rufDauer(text: String, ways: List<String>): String {
    val each = ways.map { it to io.github.veritasx1.lichat.core.Ruf.seconds(text, it) }
    val (loud, quiet) = each.partition { it.first == "ton" || it.first == "morseton" }
    val all = maxOf(loud.sumOf { it.second }, quiet.maxOfOrNull { it.second } ?: 0)
    return if (each.size < 2) "Dauert etwa ${dauer(all)}." else "Dauert etwa ${dauer(all)}: " + each.joinToString(", ") { (way, s) -> "${io.github.veritasx1.lichat.core.Ruf.name(way)} $s s" } + "."
}

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun RufLeiste(note: String, onClose: () -> Unit, onAgain: (() -> Unit)? = null, levels: List<Float>? = null, length: String? = null, ways: List<String> = emptyList(),
              way: String = "", onWay: (String) -> Unit = {}, onLight: (() -> Unit)? = null, without: Map<String, String> = emptyMap(), onAbort: (() -> Unit)? = null) =
    TonLeiste("", note, levels, true, onClose, onAgain, "Rundruf", Glyph.Megaphone, "Wieder zuhören", io.github.veritasx1.lichat.core.Ruf.WARNING, warning = "Unverschlüsselt", length = length) {
        val colors = palette()
        without.forEach { (what, why) -> BasicText("Ohne $what: $why", style = style(13f, 400, colors.secondary), modifier = Modifier.padding(end = 8.dp, bottom = 4.dp)) }
        if (onAbort != null) TextButton("Rundruf abbrechen", colors.red, 600, onClick = onAbort)
        else if (onAgain == null) androidx.compose.foundation.layout.FlowRow(Modifier.fillMaxWidth().padding(end = 8.dp, top = 2.dp, bottom = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            @Composable
            fun chip(text: String, on: Boolean, role: androidx.compose.ui.semantics.Role, label: String, onClick: () -> Unit) =
                Box(Modifier.clip(RoundedCornerShape(16.dp)).background(if (on) colors.accent else colors.background).clickable(role = role, onClick = onClick)
                    .semantics { contentDescription = label; if (role == androidx.compose.ui.semantics.Role.RadioButton) selected = on }.padding(horizontal = 12.dp, vertical = 8.dp)) {
                    BasicText(text, style = style(14f, if (on) 600 else 400, if (on) Color.White else colors.label), modifier = Modifier.clearAndSetSemantics {})
                }
            for (one in ways + if (ways.size > 1) listOf("alle") else emptyList()) io.github.veritasx1.lichat.core.Ruf.name(one).let { name ->
                chip(name, one == way, androidx.compose.ui.semantics.Role.RadioButton, if (one == "alle") "Auf allen Wegen rufen" else "Rufen mit $name") { onWay(one) } }
            onLight?.let { chip("Licht …", false, androidx.compose.ui.semantics.Role.Button, "Morsen mit Licht, braucht die Kamera", it) }
        }
    }
