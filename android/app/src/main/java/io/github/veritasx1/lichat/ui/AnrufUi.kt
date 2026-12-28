package io.github.veritasx1.lichat.ui

import androidx.compose.runtime.SideEffect
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.indication
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.Anruf
import io.github.veritasx1.lichat.core.callLasted

private val CallGreen = Color(0xFF34C759)
private val CallRed = Color(0xFFFF3B30)
private val Soft = Color.White.copy(alpha = 0.18f)
private val Dim = Color.White.copy(alpha = 0.78f)

/** How long it has lasted, every second anew. */
@Composable
private fun lasted(since: Long): String {
    var now by remember { mutableStateOf(android.os.SystemClock.elapsedRealtime()) }
    LaunchedEffect(since) { while (true) { now = android.os.SystemClock.elapsedRealtime(); kotlinx.coroutines.delay(1000 - (now - since).mod(1000L)) } }
    return callLasted(maxOf(0, (now - since) / 1000))
}

/** Grows with the system's letters, but only so far: words on a button are not to break. */
@Composable
private fun grows(size: Float, weight: Int, most: Float) = style(size * minOf(1f, most / androidx.compose.ui.platform.LocalDensity.current.fontScale), weight, Color.White)

@Composable
private fun Round(glyph: Glyph, label: String, color: Color, onClick: () -> Unit, tint: Color = Color.White, chosen: Boolean? = null) =
    remember { androidx.compose.foundation.interaction.MutableInteractionSource() }.let { touch ->
    Column(Modifier.widthIn(min = 72.dp, max = 112.dp).clickable(touch, null, role = Role.Button, onClick = onClick)          // the word below it as well
        .clearAndSetSemantics { contentDescription = label; role = Role.Button; if (chosen != null) selected = chosen; onClick { onClick(); true } }, horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.size(72.dp).clip(CircleShape).background(color).indication(touch, androidx.compose.foundation.LocalIndication.current), contentAlignment = Alignment.Center) { GlyphIcon(glyph, tint, 34.dp) }
        BasicText(label, style = grows(14f, 400, 1.25f).copy(textAlign = TextAlign.Center), maxLines = 1, softWrap = false, overflow = TextOverflow.Visible, modifier = Modifier.padding(top = 8.dp))
    } }

private fun outletGlyph(where: String) = when (where) { "laut" -> Glyph.Loud; "kabel" -> Glyph.Headphones; "bluetooth" -> Glyph.Bluetooth; else -> Glyph.Phone }
private fun outletName(where: String) = when (where) { "laut" -> "Lautsprecher"; "kabel" -> "Kopfhörer"; "bluetooth" -> "Bluetooth"; else -> "Hörer" }

/** The call (iOS 27 Phone): who, how it stands, and the few round buttons. */
@Composable
fun AnrufBild(call: Anruf?, named: Boolean, picture: ByteArray?, problem: String?, chat: Boolean, onAccept: () -> Unit, onDecline: () -> Unit, onHangUp: () -> Unit,
              onMute: (Boolean) -> Unit, onOutlet: (String) -> Unit, onWrite: () -> Unit, onSpeak: () -> Unit) {
    val name = if (call == null || !named) "Anruf in LiChat" else call.name
    var choosing by remember { mutableStateOf(false) }
    val several = call != null && call.phase !in listOf("klingelt", "vorbei") && call.outlets.size > 2
    if (choosing && !several) SideEffect { choosing = false }
    Box(Modifier.fillMaxSize()) {
    Column(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color(0xFF3A4256), Color(0xFF12151D)))).safeDrawingPadding().padding(horizontal = 24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(top = 40.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            if (call != null) {
                if (named) Avatar(name, picture, 112.dp) else Box(Modifier.size(112.dp).clip(CircleShape).background(Soft), contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Phone, Color.White, 52.dp) }
                BasicText(name, style = grows(32f, 600, 1.2f).copy(textAlign = TextAlign.Center, hyphens = androidx.compose.ui.text.style.Hyphens.Auto), maxLines = 3, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 20.dp))
                val said = when { call.held -> "Pausiert, ein anderer Anruf läuft"; call.phase == "spricht" -> null; else -> call.said }
                if (said != null) BasicText(said, style = style(19f, 400, Dim).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 8.dp).semantics { liveRegion = LiveRegionMode.Polite })
                else BasicText(lasted(call.since), style = style(19f, 400, Dim), modifier = Modifier.padding(top = 8.dp))
                if (call.phase == "spricht" || call.phase == "verbindet") Row(Modifier.padding(top = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    GlyphIcon(Glyph.Lock, Dim, 13.dp); BasicText("Ende-zu-Ende-verschlüsselt", style = style(13f, 400, Dim), modifier = Modifier.padding(start = 5.dp))
                }
            }
            if (problem != null) BasicText(problem, style = style(16f, 400, Color.White).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 20.dp).semantics { liveRegion = LiveRegionMode.Polite })
        }
        val row = Modifier.fillMaxWidth().widthIn(max = 420.dp).padding(bottom = 28.dp)
        when (call?.phase) {
            "klingelt" -> {
                if (chat) Box(Modifier.heightIn(min = 48.dp).clip(CircleShape).background(Soft).clickable(role = Role.Button, onClick = onWrite).padding(horizontal = 20.dp, vertical = 13.dp)) { BasicText("Nachricht schicken", style = style(16f, 400, Color.White)) }
                Spacer(Modifier.height(28.dp))
                Row(row, horizontalArrangement = Arrangement.SpaceBetween) { Round(Glyph.HangUp, "Ablehnen", CallRed, onDecline); Round(Glyph.Phone, "Annehmen", CallGreen, onAccept) }
            }
            "vorbei" -> {
                if (call.offer) Row(row, horizontalArrangement = Arrangement.SpaceEvenly) { Round(Glyph.Mic, "Sprachnachricht", Soft, onSpeak); Round(Glyph.Compose, "Schreiben", Soft, onWrite) }
                Row(row, horizontalArrangement = Arrangement.Center) { Round(Glyph.Close, "Schließen", Soft, onHangUp) }
            }
            null -> Row(row, horizontalArrangement = Arrangement.Center) { Round(Glyph.Close, "Schließen", Soft, onHangUp) }
            else -> {
                val shown = call.coming ?: call.outlet; val away = shown != "ohr"
                val tint = if (away) Color(0xFF12151D) else Color.White; val behind = if (away) Color.White else Soft
                Row(row, horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.Top) {
                    // on: white with the sign dark, like on the iPhone
                    Round(Glyph.MicOff, "Stumm", if (call.muted) Color.White else Soft, { onMute(!call.muted) }, if (call.muted) Color(0xFF12151D) else Color.White, call.muted)
                    Round(Glyph.HangUp, "Auflegen", CallRed, onHangUp)
                    if (several) Round(outletGlyph(shown), outletName(shown) + if (call.coming != null) " …" else "", behind, { choosing = true }, tint, away)
                    else { val loud = shown == "laut"          // one other way: there and back
                        Round(Glyph.Loud, "Lautsprecher", if (loud) Color.White else Soft, { onOutlet(if (loud) call.outlets.firstOrNull { it != "laut" } ?: "laut" else "laut") }, if (loud) Color(0xFF12151D) else Color.White, loud) }
                }
            }
        }
    }
    if (choosing && call != null && several) {          // where it comes out, all of them at a glance (Michelle 28.12.)
        androidx.activity.compose.BackHandler { choosing = false }
        Box(Modifier.fillMaxSize().clickable(remember { androidx.compose.foundation.interaction.MutableInteractionSource() }, null) { choosing = false }.semantics { contentDescription = "Auswahl schließen" })
        Column(Modifier.align(Alignment.BottomEnd).safeDrawingPadding().padding(end = 24.dp, bottom = 148.dp).widthIn(min = 230.dp, max = 320.dp).clip(RoundedCornerShape(20.dp)).background(Color(0xFF3B4150)).verticalScroll(rememberScrollState())) {
            for ((i, where) in call.outlets.withIndex()) {
                if (i > 0) Box(Modifier.fillMaxWidth().height(0.5.dp).background(Color(0x33FFFFFF)))
                val on = where == (call.coming ?: call.outlet)
                Row(Modifier.fillMaxWidth().heightIn(min = 52.dp).clickable(role = Role.Button) { choosing = false; onOutlet(where) }.semantics(mergeDescendants = true) { selected = on }.padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.width(26.dp)) { if (on) GlyphIcon(Glyph.Check, Color.White, 18.dp) }
                    BasicText(outletName(where), style = style(17f, 400, Color.White), modifier = Modifier.weight(1f))
                    GlyphIcon(outletGlyph(where), Color.White, 22.dp)
                }
            }
        }
    }
    }
}

const val CALL_BAR = 44

/** While we talk and look at something else in LiChat: back to the call. */
@Composable
fun AnrufLeiste(call: Anruf, onOpen: () -> Unit) = Row(Modifier.fillMaxWidth().background(Color(0xFF248A3D)).windowInsetsPadding(WindowInsets.statusBars).height(CALL_BAR.dp).clickable(role = Role.Button, onClick = onOpen),
    horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
    GlyphIcon(Glyph.Phone, Color.White, 18.dp)
    BasicText(when (call.phase) { "spricht" -> "Zurück zum Anruf · ${lasted(call.since)}"; "weg" -> "Verbindung unterbrochen"; else -> "Zurück zum Anruf" }, style = grows(15f, 600, 1.4f), maxLines = 1, modifier = Modifier.padding(start = 8.dp))
}
