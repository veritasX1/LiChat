package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp

/** Writing to one person I have no conversation with yet (b8779b32): the page of a conversation that begins with the first message. Until then
 *  nothing is asked, kept or sent. What is typed stays until it is on its way; [beginning]: that takes a moment, and is said at once. [quote]: privately to a message in
 *  a group – to whom out of which, and its words. */
@Composable
fun FirstMessage(name: String, full: String?, picture: ByteArray?, problem: String?, draft: String, onDraft: (String) -> Unit, onProblemSeen: () -> Unit, onBack: () -> Unit,
                 beginning: Boolean = false, quote: Pair<String, String>? = null, onQuoteGone: () -> Unit = {}, onAttach: (String) -> Unit, onSend: (String) -> Unit) {
    val colors = palette()
    Column(Modifier.fillMaxSize().background(colors.background).windowInsetsPadding(WindowInsets.statusBars)) {
        BarBox {
            Box(Modifier.align(Alignment.CenterStart).padding(start = 4.dp).clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onBack)
                .semantics { contentDescription = "Zurück" }.padding(horizontal = 8.dp, vertical = 12.dp)) { GlyphIcon(Glyph.Back, colors.accent, 22.dp) }
            BasicText("Neues Gespräch", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
        }
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 24.dp), Arrangement.Top, Alignment.CenterHorizontally) {
            Avatar(name, picture, 88.dp)
            BasicText(name, style = style(22f, 600, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 10.dp))
            if (full != null && full != name) BasicText(full, style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 2.dp))
            BasicText(if (beginning) "Das Gespräch beginnt …" else "Das Gespräch beginnt mit deiner ersten Nachricht.", style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 20.dp).semantics { liveRegion = LiveRegionMode.Polite })
        }
        FailedNote(problem, onProblemSeen)
        quote?.let { (whose, words) -> WaitingQuote(whose, words, onQuoteGone) }
        InputBar(onSend = {}, AttachmentActions(plusWith = onAttach), draft = draft, onDraft = onDraft, takes = { text -> onSend(text); false })
    }
}
