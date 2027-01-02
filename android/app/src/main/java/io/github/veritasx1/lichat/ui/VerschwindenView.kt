package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Vanishing
import org.json.JSONObject

/** „Verschwindende Nachrichten“ of a conversation (f145): how long, what it means, and with whom it does not work yet. */
@Composable
fun VanishCard(now: Long, later: List<String>, own: Boolean, owed: Boolean, mayChange: Boolean, onChoose: (Long) -> Unit, onClose: () -> Unit) = TonCard("Nachrichten automatisch löschen", onClose) {
    val colors = palette()
    Column(Modifier.heightIn(max = (androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp * 0.7f).dp).verticalScroll(rememberScrollState()), horizontalAlignment = Alignment.CenterHorizontally) {
        BasicText("Neue Nachrichten verschwinden bei allen. Die Zeit läuft bei dir ab dem Senden, bei den anderen ab dem Lesen. Schon Geschriebenes bleibt.",
            style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(vertical = 10.dp))
        for (seconds in if (now in Vanishing.CHOICES) Vanishing.CHOICES else Vanishing.CHOICES + now)
            Row(Modifier.fillMaxWidth().selectable(seconds == now, enabled = mayChange, role = Role.RadioButton) { onChoose(seconds) }.heightIn(min = 48.dp).padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                BasicText(Vanishing.words(seconds), style = style(17f, 400, if (mayChange) colors.label else colors.secondary), modifier = Modifier.weight(1f))
                if (seconds == now) GlyphIcon(Glyph.Check, colors.accent, 18.dp)
            }
        @Composable
        fun Note(text: String) = BasicText(text, style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 10.dp))
        if (owed) Note(Vanishing.LATER)
        if (!mayChange) Note("Ändern dürfen das in dieser Gruppe nur die Verwalter.")
        if (!owed && (later.isNotEmpty() || own)) Note(Vanishing.notYet(later, own))
        if (!owed && later.size > 1) Note("LiChat aktualisieren müssen noch: ${later.joinToString(", ")}")
        Note("Wer mitliest, kann Nachrichten trotzdem abfotografieren oder kopieren.")
        TextButton("Fertig", colors.accent, 600, onClick = onClose)
    }
}

/** The clock at a bubble, and how long it stays – it goes on while one looks. */
@Composable
fun VanishLine(message: JSONObject, mine: Boolean) {
    var tick by remember { mutableIntStateOf(0) }
    LaunchedEffect(Unit) { while (true) { kotlinx.coroutines.delay(10_000); tick++ } }
    val left = tick.let { Vanishing.left(message) }
    Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 1.dp).semantics(mergeDescendants = true) { contentDescription = "Wird gelöscht: $left" },
        horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start, verticalAlignment = Alignment.CenterVertically) {
        val colors = palette()
        GlyphIcon(Glyph.Clock, colors.secondary, 11.dp, Modifier.padding(end = 3.dp))
        BasicText(left, style = style(11f, 400, colors.secondary))
    }
}
