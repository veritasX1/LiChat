package io.github.veritasx1.lichat.ui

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
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Join
import io.github.veritasx1.lichat.core.Request
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** The line in the list of conversations while somebody waits for an answer (8cfc426b) – no sound, no notification. */
@Composable
internal fun RequestsRow(count: Int, onOpen: () -> Unit) {
    val colors = palette()
    Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onOpen).padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        BasicText(if (count == 1) "1 Anfrage" else "$count Anfragen", style = style(17f, 600, colors.accent), modifier = Modifier.weight(1f))
        GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp)
    }
}

/** Who asks from another server: name, whole address, since when – annehmen, löschen, blockieren. */
@Composable
fun RequestsScreen(requests: List<Request>, busy: Boolean, failed: String?, onFailedSeen: () -> Unit, onBack: () -> Unit,
                   onAccept: (Request) -> Unit, onDecline: (Request, block: Boolean) -> Unit, onServer: (address: String, block: Boolean) -> Unit = { _, _ -> },
                   fedi: List<FediRequest> = emptyList(), onFedi: (FediRequest, answer: String) -> Unit = { _, _ -> },
                   joins: List<Join> = emptyList(), groupOf: (String) -> String = { it }, fullOf: (String) -> String = { it }, onJoin: (Join, answer: String) -> Unit = { _, _ -> }) {
    val colors = palette()
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars)) {
        Box(Modifier.fillMaxWidth().height(barHeight(52.dp))) {
            BasicText("Anfragen", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = onBack) }
        }
        FailedNote(failed, onFailedSeen)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).windowInsetsPadding(WindowInsets.navigationBars)) {
            JoinRows(joins, busy, groupOf, fullOf, onJoin)
            if (joins.isEmpty() || requests.isNotEmpty() || fedi.isNotEmpty()) BasicText(if (requests.isEmpty() && fedi.isEmpty()) "Keine offenen Anfragen" else "Diese Personen möchten dir schreiben. Den Namen wählt jeder selbst, verlass dich auf die Adresse " +
                "darunter. Wer abgelehnt wird, erfährt davon nichts.", style = style(13f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 32.dp, vertical = 12.dp))
            requests.groupBy { it.name.substringAfter('@') }.forEach { (address, some) ->
            some.forEach { request -> androidx.compose.runtime.key(request.id) {
                val shown = request.shown.ifEmpty { request.name.substringBefore('@') }
                Section(null, modifier = Modifier.padding(bottom = 14.dp)) {
                    Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                        Avatar(shown, null, 44.dp)
                        Column(Modifier.weight(1f).padding(start = 12.dp)) {
                            BasicText(shown, style = style(17f, 600, colors.label))
                            BasicText(request.name, style = style(15f, 400, colors.secondary))
                            BasicText("seit " + SimpleDateFormat("dd.MM.yyyy, HH:mm", Locale.GERMANY).format(Date(request.at * 1000)), style = style(13f, 400, colors.secondary))
                        }
                    }
                    Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 2.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                        TextButton("Annehmen", colors.accent, 600, enabled = !busy) { onAccept(request) }
                        TextButton("Löschen", colors.accent, enabled = !busy) { onDecline(request, false) }
                        TextButton("Blockieren", colors.red, enabled = !busy) { onDecline(request, true) }
                    }
                }
            } }
            Section(null, modifier = Modifier.padding(bottom = 22.dp)) {
                Column(Modifier.padding(horizontal = 8.dp, vertical = 2.dp)) {
                    if (some.size > 1) TextButton("Alle ${some.size} von $address löschen", colors.accent, enabled = !busy) { onServer(address, false) }
                    TextButton("Keine Anfragen mehr von $address", colors.red, enabled = !busy) { onServer(address, true) }
                }
            }
            }
            FediRequestRows(fedi, busy, onFedi)
        }
    }
}

/** Somebody on another server whose code I do not have: they can be asked. */
@Composable
fun AskCard(name: String, onYes: () -> Unit, onNo: () -> Unit) {
    val colors = palette()
    TonCard("Anfrage senden?", onNo) {
        BasicText("Du hast noch keinen Kontakt-Code von $name. Du kannst fragen, ob ihr euch schreiben könnt.", style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center),
            modifier = Modifier.padding(top = 10.dp))
        BasicText("Mit der Anfrage gehen deine Adresse und dein Name mit, aber keine Nachricht. Du erfährst nur etwas, wenn sie angenommen wird.",
            style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(vertical = 8.dp))
        Row(Modifier.fillMaxWidth().padding(top = 4.dp), horizontalArrangement = Arrangement.SpaceBetween) {
            TextButton("Abbrechen", colors.accent, onClick = onNo)
            TextButton("Anfrage senden", colors.accent, 600, onClick = onYes)
        }
    }
}
