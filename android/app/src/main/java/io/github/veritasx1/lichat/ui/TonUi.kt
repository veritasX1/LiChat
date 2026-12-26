package io.github.veritasx1.lichat.ui

import android.content.Context
import android.media.AudioManager
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.liveRegion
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
fun TonSenden(hint: String = TON_HINT, makeLink: () -> String) {
    val colors = palette()
    val context = LocalContext.current
    val player = remember { TonPlayer() }
    var going by remember { mutableIntStateOf(0) }
    var sending by remember { mutableStateOf(false) }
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
        TextButton(if (sending) "Wird gesendet …" else if (going > 0) "Noch einmal per Ton senden" else "Per Ton senden", colors.accent, enabled = !sending) {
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
            else note = "Gehört: ${tonKind(it.kind)}. Hier wird ${tonKind(kind)} gebraucht. Hört weiter zu …"
        }, over = { error -> level = 0f; note = error ?: "Nichts gehört. Lauter stellen, näher heran und noch einmal versuchen." }, level = { level = it })
    }
    val found = heard
    if (found == null) TonHoert(level, note) { ear.stop(); onClose() } else TonGehoert(found, { onAccept(found) }, onClose)
}

private fun tonKind(kind: String) = when (kind) { "einladung" -> "eine Einladung"; "kontakt" -> "ein Kontakt"; else -> "ein neues Gerät" }

@Composable
private fun LeavingStops(stop: () -> Unit) {
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle) {
        val observer = LifecycleEventObserver { _, event -> if (event == Lifecycle.Event.ON_STOP) stop() }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer); stop() }
    }
}

@Composable
private fun TonCard(title: String, onClose: () -> Unit, content: @Composable () -> Unit) {
    val colors = palette()
    androidx.activity.compose.BackHandler(onBack = onClose)
    Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x66000000)).clickable(enabled = false) {}, contentAlignment = Alignment.Center) {
        Column(Modifier.liDialogFlaeche().padding(32.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell).padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally) {
            BasicText(title, style = style(17f, 600, colors.label).copy(textAlign = TextAlign.Center))
            content()
        }
    }
}

@Composable
fun TonHoert(level: Float, note: String, onCancel: () -> Unit) = TonCard("Per Ton empfangen", onCancel) {
    val colors = palette()
    BasicText("Halte die Geräte nah aneinander und tippe auf dem anderen Gerät auf „Per Ton senden“. " +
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
fun TonGehoert(heard: Ton.Heard, onYes: () -> Unit, onNo: () -> Unit) {
    val colors = palette()
    val (title, hint, yes) = when (heard.kind) {
        "einladung" -> Triple("Einladung gehört", "Stimmt der Server? Danach gibst du deinen Namen ein.", "Übernehmen")
        "kontakt" -> Triple("Kontakt gehört", "Ein Kontakt per Ton gilt noch nicht als geprüft. Vergleicht dafür im Gespräch den Sicherheitscode.", "Hinzufügen")
        else -> Triple("Neues Gerät gehört", "Ein Gerät möchte sich mit deinem Konto verbinden. Als Nächstes vergleichst du eine Zahl.", "Weiter")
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
