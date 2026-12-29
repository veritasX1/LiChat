package io.github.veritasx1.lichat.ui

import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Hinweise

/** A question with its text, which may be longer than the screen with large letters. */
@Composable
private fun Gefragt(title: String, text: String, onBack: () -> Unit, more: String? = null, extra: @Composable () -> Unit = {}, buttons: @Composable () -> Unit) = TonCard(title, onBack) {
    val colors = palette(); var all by remember { mutableStateOf(false) }
    BasicText(if (all && more != null) more else text, style = style(15f, 400, colors.label), modifier = Modifier.heightIn(max = (LocalConfiguration.current.screenHeightDp * 0.5f).dp).verticalScroll(rememberScrollState()).padding(vertical = 10.dp))
    if (more != null && !all) TextButton("Mehr dazu", colors.accent) { all = true }
    extra(); Choices(Modifier.padding(top = 4.dp), buttons)
}

/** Before a way is used for the first time (930e680d): nothing has gone out yet, and without „Einschalten“ nothing does. */
@Composable
fun HinweisKarte(ask: Hinweise.Ask, onNo: () -> Unit, onYes: () -> Unit) {
    val context = LocalContext.current; val colors = palette()
    Gefragt(Hinweise.title(context, "vorher"), ask.text, onNo, extra = { if (ask.bluetooth) TextButton("Bluetooth-Namen ändern", colors.accent) { runCatching { context.startActivity(Intent(android.provider.Settings.ACTION_BLUETOOTH_SETTINGS)) } } }) {
        TextButton(ask.no ?: "Abbrechen", colors.accent, onClick = onNo); TextButton("Einschalten", colors.accent, 600, onClick = onYes) }
}

/** Before the first look for a newer version. [onLater]: the back button, asked again next time. */
@Composable
fun UpdateFrage(onLater: () -> Unit, onAnswer: (Boolean) -> Unit) { val context = LocalContext.current; val colors = palette()
    Gefragt(Hinweise.say(context, "updates", "frage"), Hinweise.say(context, "updates", "text"), onLater) { TextButton("Nicht suchen", colors.accent) { onAnswer(false) }; TextButton("Suchen", colors.accent, 600) { onAnswer(true) } } }

/** Before the first call of one's own, or with calls switched off. */
@Composable
fun AnrufFrage(off: Boolean, onNo: () -> Unit, onYes: () -> Unit) { val context = LocalContext.current; val colors = palette()
    Gefragt(if (off) "Anrufe sind ausgeschaltet" else Hinweise.title(context, "vorher"), Hinweise.say(context, "anrufe", "kurz"), onNo, more = Hinweise.say(context, "anrufe", "text")) {
        TextButton("Abbrechen", colors.accent, onClick = onNo); TextButton(if (off) "Einschalten" else "Anrufen", colors.accent, 600, onClick = onYes) } }

/** After the first call that was taken without a choice. */
@Composable
fun AnrufKuenftig(onLater: () -> Unit, onChoose: (String) -> Unit) { val context = LocalContext.current; val colors = palette()
    Gefragt(Hinweise.say(context, "anrufe", "danach"), Hinweise.say(context, "anrufe", "kurz") + "\n\nAus: " + Hinweise.say(context, "anrufe", "aus"), onLater, more = Hinweise.say(context, "anrufe", "text")) {
        TextButton("Später", colors.accent, onClick = onLater); TextButton("Aus", colors.accent) { onChoose("aus") }; TextButton("Direkt", colors.accent, 600) { onChoose("direkt") } } }

/** Before the first document. */
@Composable
fun NamenFrage(onNo: () -> Unit, onChoose: (Boolean) -> Unit) { val context = LocalContext.current; val colors = palette()
    Gefragt("Dateiname mitsenden?", Hinweise.say(context, "dateien", "text") + " " + Hinweise.say(context, "dateien", "ohne_text"), onNo, extra = {
        TextButton(Hinweise.say(context, "dateien", "mit"), colors.accent) { onChoose(true) }; TextButton(Hinweise.say(context, "dateien", "ohne"), colors.accent) { onChoose(false) } }) { TextButton("Abbrechen", colors.accent, onClick = onNo) } }

/** „Was andere sehen“. [there]: the switches LiChat had before, by the line's id; without one here the line only tells. */
@Composable
fun HinweisSeite(there: Map<String, Pair<Boolean, (Boolean) -> Unit>>, names: Boolean?, onNames: (Boolean) -> Unit, without: Set<String> = emptySet(), onBack: () -> Unit) {
    val colors = palette(); val context = LocalContext.current
    var round by remember { mutableIntStateOf(0) }
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars)) {
        BarBox {
            Row(Modifier.align(Alignment.CenterStart).padding(start = 4.dp).clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onBack)
                .semantics(mergeDescendants = true) { contentDescription = "Zurück zu Einstellungen" }.heightIn(min = 44.dp).padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically) { GlyphIcon(Glyph.Back, colors.accent, 24.dp) }
            BasicText(Hinweise.title(context, "seite"), style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).semantics { heading() })
        }
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 24.dp)) {
            BasicText(Hinweise.title(context, "kopf"), style = style(15f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 32.dp, vertical = 8.dp))
            for ((title, rows) in Hinweise.page(context)) Section(title) { rows.filter { it.id !in without }.forEachIndexed { i, row ->
                if (i > 0) Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                round
                val old = there[row.id]
                when {
                    row.choice == "schalter" -> { val ask = Hinweise.ask(context, row.id); SwitchRow(row.title, Hinweise.on(context, ask)) { Hinweise.set(context, ask, it); round++ } }
                    old != null -> SwitchRow(row.title, old.first, old.second)
                    else -> BasicText(row.title, style = style(17f, 400, colors.label), modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 12.dp))
                }
                BasicText(row.text, style = style(14f, 400, colors.secondary), modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 2.dp, bottom = 12.dp))
                when (row.choice) {
                    "anrufe" -> { Wahl("Direkt", Hinweise.calls(context) == "direkt") { Hinweise.setCalls(context, "direkt"); round++ }
                        Wahl("Aus", Hinweise.calls(context) == "aus", Hinweise.say(context, "anrufe", "aus")) { Hinweise.setCalls(context, "aus"); round++ } }
                    "dateinamen" -> { Wahl(Hinweise.say(context, row.id, "mit"), names == true) { onNames(true) }; Wahl(Hinweise.say(context, row.id, "ohne"), names == false, Hinweise.say(context, row.id, "ohne_text")) { onNames(false) } }
                }
            } }
        }
    }
}

@Composable
private fun Wahl(label: String, on: Boolean, about: String? = null, onPick: () -> Unit) { val colors = palette()
    Row(Modifier.fillMaxWidth().selectable(selected = on, role = Role.RadioButton, onClick = onPick).heightIn(min = 48.dp).padding(horizontal = 16.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f).padding(start = 12.dp)) { BasicText(label, style = style(17f, 400, colors.label)); if (about != null) BasicText(about, style = style(14f, 400, colors.secondary)) }
        if (on) GlyphIcon(Glyph.Check, colors.accent, 18.dp, Modifier.padding(start = 8.dp)) } }

/** The row in the settings that leads there. */
@Composable
fun HinweisZeile(onOpen: () -> Unit) { val colors = palette()
    Section(null) { Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onOpen).heightIn(min = 48.dp).padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        BasicText(Hinweise.title(LocalContext.current, "seite"), style = style(17f, 400, colors.label), modifier = Modifier.weight(1f)); GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp) } } }
