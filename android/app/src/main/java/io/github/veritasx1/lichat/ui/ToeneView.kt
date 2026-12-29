package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.Toene

/** A line that leads to the tones and says which one it is. */
@Composable
fun ToneRow(label: String, value: String, onClick: () -> Unit) {
    val colors = palette()
    Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick).padding(horizontal = 16.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
        BasicText(label, style = style(17f, 400, colors.label))
        BasicText(value, style = style(17f, 400, colors.secondary).copy(textAlign = TextAlign.End), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f).padding(start = 12.dp))
        GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp, Modifier.padding(start = 6.dp))
    }
}

/** „Nachrichtenton“ and „Gruppenton“ in the settings. */
@Composable
fun GeneralToneRows(onTone: (group: Boolean) -> Unit) {
    val context = LocalContext.current; val colors = palette()
    for ((label, group) in listOf("Nachrichtenton" to false, "Gruppenton" to true)) {
        Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
        ToneRow(label, Toene.name(context, Toene.general(context, group))) { onTone(group) }
    }
}

/** All tones; a tap chooses one, the button behind it only plays (985e58ed). [standard]: for one conversation – what the general setting is, offered first
 *  ([chosen] null). */
@Composable
fun ToneScreen(title: String, back: String, chosen: String?, standard: String?, onChoose: (String?) -> Unit, onBack: () -> Unit) {
    val colors = palette(); val context = LocalContext.current
    val families = remember { Toene.all(context).groupBy { it.family }.toList() }
    DisposableEffect(Unit) { onDispose { Toene.stop(context) } }
    @Composable
    fun Line(id: String?, name: String, about: String, first: Boolean) {
        if (!first) Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
        val sound = id ?: standard ?: Toene.NONE; val line = id ?: "standard"; val plays = Toene.heard == line
        Row(verticalAlignment = Alignment.CenterVertically) {
            Row(Modifier.weight(1f).selectable(id == chosen, role = Role.RadioButton) { onChoose(id) }.heightIn(min = 48.dp).padding(start = 16.dp, end = 4.dp, top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    BasicText(name, style = style(17f, 400, colors.label))
                    BasicText(about, style = style(13f, 400, colors.secondary))
                }
                if (id == chosen) GlyphIcon(Glyph.Check, colors.accent, 18.dp, Modifier.padding(start = 12.dp))
            }
            if (sound == Toene.NONE) Spacer(Modifier.width(52.dp))          // nothing to hear
            else Box(Modifier.padding(end = 4.dp).size(48.dp).clip(androidx.compose.foundation.shape.CircleShape).clickable(role = Role.Button) { if (plays) Toene.stop(context) else Toene.play(context, sound, line) }
                .semantics { contentDescription = if (plays) "„$name“ anhalten" else "„$name“ anhören" }, contentAlignment = Alignment.Center) { GlyphIcon(if (plays) Glyph.Stop else Glyph.Play, colors.accent, 20.dp) }
        }
    }
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars)) {
        Box(Modifier.fillMaxWidth().height(barHeight(52.dp))) {
            Row(Modifier.align(Alignment.CenterStart).padding(start = 4.dp).clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onBack)
                .semantics(mergeDescendants = true) { contentDescription = "Zurück zu $back" }.heightIn(min = 44.dp).padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                GlyphIcon(Glyph.Back, colors.accent, 24.dp)
                BasicText(back, style = style(17f, 400, colors.accent), modifier = Modifier.clearAndSetSemantics { })
            }
            BasicText(title, style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).offset(x = 24.dp))
        }
        LazyColumn(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.navigationBars), contentPadding = PaddingValues(top = 8.dp, bottom = 24.dp)) {
            item {
                Section(null, footer = "Mit ▶ hörst du einen Ton an, so laut wie eine Mitteilung. Ein Tipp auf die Zeile wählt ihn aus. Ist das Handy stumm, bleibt auch die Probe still." +
                    if (standard != null) " Der Ton dieses Gesprächs gilt auf allen deinen Geräten." else " Gilt nur auf diesem Handy.") {
                    if (standard != null) Line(null, "Standard", "Wie in den Einstellungen: ${Toene.name(context, standard)}", true)
                    Line(Toene.NONE, "Keiner", "Nur Vibration", standard == null)
                    Line(Toene.ANDROID, "Ton des Handys", "Wie in den Android-Einstellungen gewählt", false)
                }
            }
            items(families, key = { it.first }) { (family, tones) ->
                Spacer(Modifier.height(20.dp))
                Section(family.substringAfter(" · ")) { tones.forEachIndexed { i, t -> Line(t.id, t.name, t.about, i == 0) } }
            }
        }
    }
}
