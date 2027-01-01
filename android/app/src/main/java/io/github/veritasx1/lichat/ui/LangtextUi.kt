package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Langtext
import org.json.JSONObject

/** 198a12be: a text too long for one message – asked before anything happens, it stays in the field. */
@Composable
fun TooLongAsk(onFile: (() -> Unit)?, onCancel: () -> Unit) {
    val colors = palette()
    androidx.compose.ui.window.Dialog(onDismissRequest = onCancel) {
        Column(Modifier.width(270.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell)) {
            BasicText("Der Text ist zu lang für eine Nachricht", style = style(17f, 600, colors.label).copy(textAlign = TextAlign.Center),
                modifier = Modifier.fillMaxWidth().padding(top = 18.dp, start = 16.dp, end = 16.dp).semantics { heading() })
            BasicText(if (onFile != null) "Du kannst ihn als Textdatei senden." else "Kürze ihn, bitte.", style = style(13f, 400, colors.label).copy(textAlign = TextAlign.Center),
                modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 18.dp))
            @Composable
            fun choice(words: String, weight: Int, action: () -> Unit) {
                Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                BasicText(words, style = style(17f, weight, colors.accent).copy(textAlign = TextAlign.Center),
                    modifier = Modifier.fillMaxWidth().heightIn(min = barHeight(44.dp)).clickable(role = Role.Button, onClick = action).wrapContentHeight())
            }
            if (onFile != null) choice("Als Datei senden", 600) { onCancel(); onFile() }
            choice(if (onFile != null) "Abbrechen" else "OK", if (onFile != null) 400 else 600, onCancel)
        }
    }
}

/** Under a shortened bubble. */
@Composable
fun WholeTextButton(m: JSONObject) {
    var open by remember { mutableStateOf(false) }
    Box(Modifier.heightIn(min = 44.dp).clickable(role = Role.Button) { open = true }.padding(horizontal = 12.dp), contentAlignment = Alignment.Center) {
        BasicText("Ganzen Text zeigen", style = style(15f, 400, palette().accent)) }
    if (open) WholeText(m) { open = false }
}

/** All of a very long text, laid out piece by piece while one scrolls. What is covered stays covered until it is tapped. */
@Composable
fun WholeText(m: JSONObject, onClose: () -> Unit) {
    val colors = palette(); val text = m.optString("text"); val ink = m.optString("effekt") == "tinte"
    val context = androidx.compose.ui.platform.LocalContext.current
    val parts = remember(text) { Langtext.parts(text) }
    var revealed by remember { mutableStateOf(m.optString("mid") in SpoilerShown.ids) }
    var asking by remember { mutableStateOf<String?>(null) }; var copied by remember { mutableStateOf(false) }
    androidx.compose.ui.window.Dialog(onDismissRequest = onClose, properties = androidx.compose.ui.window.DialogProperties(usePlatformDefaultWidth = false)) {
        Column(Modifier.fillMaxSize().background(colors.background).windowInsetsPadding(WindowInsets.systemBars)) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                TextButton(if (copied) "Kopiert" else "Kopieren", colors.accent) {
                    val clip = context.getSystemService(android.content.ClipboardManager::class.java)
                    copied = runCatching { clip.setPrimaryClip(android.content.ClipData.newPlainText("LiChat", io.github.veritasx1.lichat.core.formatted(text).first)) }.isSuccess
                }
                BasicText("Ganzer Text", style = style(17f, 600, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.weight(1f).semantics { heading() })
                TextButton("Fertig", colors.accent, 600, onClick = onClose)
            }
            LazyColumn(Modifier.weight(1f).fillMaxWidth(), contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp)) {
                items(parts) { part ->
                    val covered = !revealed && (ink || Langtext.shown(text, part).second.any { it.kind == "spoiler" })
                    val shown = remember(part, revealed, colors) { formattedText(text, colors.accent, colors.label, revealed, onSpoiler = { revealed = true }, onTitledLink = { asking = it },
                        covered = ink, part = part) }
                    val line: @Composable () -> Unit = { BasicText(shown, style = style(17f, 400, colors.label), modifier = Modifier.fillMaxWidth()
                        .then(if (covered) Modifier.clickable(role = Role.Button) { revealed = true }.clearAndSetSemantics { contentDescription = coveredForReader(text, ink, part) } else Modifier)) }
                    if (covered) line() else SelectionContainer { line() }
                }
            }
        }
        asking?.let { url -> LinkCheck(url, onCancel = { asking = null }) }
    }
}
