package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.FediLink
import io.github.veritasx1.lichat.core.fediLinks
import io.github.veritasx1.lichat.core.fediServer
import io.github.veritasx1.lichat.core.fediWhy
import io.github.veritasx1.lichat.core.findLinks
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/*
 * The Fediverse on the screen (a18c028c, docs/FEDIVERSE-SCHNITTSTELLE.md, section 8) – the twin of linux/lichat/fedi_view.py. The rules are in core/Fedi.kt.
 *
 * What must never be in doubt: which net a conversation belongs to. So it has its own colour, „Fediverse · unverschlüsselt“ stays under the
 * name, the input says „Fediverse-Nachricht“, and the net of a new conversation is chosen – an address never decides it.
 */

const val OPEN_LINE = "Fediverse · unverschlüsselt"
const val FEDI_INPUT = "Fediverse-Nachricht"
const val FEDI_FIRST = "Wer dir auf Mastodon nicht folgt, findet deine Nachricht dort oft nur unter „Gefilterte Benachrichtigungen“."
private val LINK_NAMES = mapOf("bild" to "Bild", "video" to "Video", "ton" to "Ton", "umfrage" to "Umfrage", "zitat" to "Zitierter Beitrag")

/** Everything inside in the colour of the other net. */
@Composable
internal fun FediColors(on: Boolean = true, content: @Composable () -> Unit) {
    val now = palette()
    val there = remember(now, on) { if (on) now.fediverse() else now }
    CompositionLocalProvider(LocalPalette provides there, content = content)
}

/** Beside the name in the list. */
@Composable
internal fun FediSign(modifier: Modifier = Modifier) = BasicText("Fediverse", style = style(11f, 600, androidx.compose.ui.graphics.Color.White), maxLines = 1,
    modifier = modifier.clip(RoundedCornerShape(6.dp)).background(palette().fediFill).padding(horizontal = 5.dp, vertical = 1.dp).semantics { contentDescription = OPEN_LINE })

@Composable
internal fun OpenLine(size: Float = 11f, modifier: Modifier = Modifier) = BasicText(OPEN_LINE, style = style(size, 600, palette().fedi).copy(textAlign = TextAlign.Center), modifier = modifier)

/** Text as it was written: no signs are formatted, only links can be tapped. */
internal fun fediText(text: String, linkColor: androidx.compose.ui.graphics.Color): AnnotatedString = buildAnnotatedString {
    append(text)
    for (link in findLinks(text)) addLink(LinkAnnotation.Url(link.target, TextLinkStyles(SpanStyle(color = linkColor, textDecoration = TextDecoration.Underline))),
        link.range.first, link.range.last + 1)
}

/** One message. Behind a content warning nothing shows before a tap, and nothing is ever loaded from over there – only a [picture] my own provider has. */
@Composable
internal fun FediBubble(m: JSONObject, mine: Boolean, modifier: Modifier = Modifier, interact: Modifier = Modifier, shown: Boolean = true, onShown: () -> Unit = {},
                        onLink: (FediLink) -> Unit = {}, maxLines: Int = Int.MAX_VALUE, picture: (@Composable (index: Int, info: JSONObject) -> Unit)? = null) {
    val colors = palette()
    val ink = if (mine) colors.onMine else colors.label
    val box = Modifier.widthIn(max = 280.dp).clip(RoundedCornerShape(18.dp)).background(if (mine) colors.mine else colors.theirs)
    val hint = m.optString("hinweis")
    val text = m.optString("text")
    RowColumn(modifier.then(interact), horizontalAlignment = if (mine) Alignment.End else Alignment.Start, verticalArrangement = Arrangement.spacedBy(2.dp)) {
        if (hint.isNotEmpty()) Column(box.clickable(role = Role.Button, onClick = onShown).padding(horizontal = 12.dp, vertical = 7.dp)) {
            BasicText("Inhaltswarnung: $hint", style = style(17f, 400, ink))
            BasicText(if (shown) "Verbergen" else "Anzeigen", style = style(15f, 600, ink).copy(textDecoration = TextDecoration.Underline))
        }
        if (hint.isNotEmpty() && !shown) return@RowColumn
        if (text.isNotBlank()) BasicText(remember(text, ink, colors) { fediText(text, if (mine) ink else colors.accent) }, style = style(17f, 400, ink), maxLines = maxLines, overflow = TextOverflow.Ellipsis,
            modifier = box.padding(horizontal = 12.dp, vertical = 7.dp))
        if (m.optBoolean("gekuerzt")) BasicText("Gekürzt, die Nachricht war sehr lang.", style = style(12f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 12.dp))
        for ((index, link) in remember(m.toString()) { fediLinks(m) }.withIndex()) {
            val info = m.getJSONArray("anhaenge").optJSONObject(index)
            if (picture != null && info != null && (info.has("vorschau_url") || info.has("lokal"))) picture(index, info)
            else Column(box.clickable(role = Role.Button) { onLink(link) }.padding(horizontal = 12.dp, vertical = 9.dp)) {
            BasicText("${LINK_NAMES[link.kind] ?: "Datei"} auf ${fediServer(link.url)} öffnen …", style = style(15f, 600, ink))
            if (link.alt.isNotBlank()) BasicText(link.alt.trim(), style = style(13f, 400, ink), maxLines = 4, overflow = TextOverflow.Ellipsis)
        } }
    }
}

/** „Nicht zugestellt“ with the reason; a tap sends it again. */
@Composable
internal fun FediFailed(m: JSONObject, can: Boolean, onRetry: () -> Unit) {
    val given = m.optString("gescheitert")
    val text = if (given.isNotEmpty()) "Nicht zugestellt: ${fediWhy(given)}" else if (m.has("warten_bis")) "Wird gleich noch einmal versucht" else "Nicht gesendet"
    val again = if (!can) "" else if (given.isNotEmpty()) "\nErneut senden" else if (m.has("warten_bis")) "" else " – zum Wiederholen antippen"
    BasicText(text + again, style = style(12f, 400, palette().red).copy(textAlign = TextAlign.End),
        modifier = Modifier.fillMaxWidth().clickable(enabled = can, role = Role.Button, onClick = onRetry).padding(start = 48.dp, end = 4.dp, top = 2.dp, bottom = 6.dp))
}

/** Buttons side by side, with large letters below each other instead of cut off. */
@Composable
internal fun Choices(modifier: Modifier, content: @Composable () -> Unit) = androidx.compose.ui.layout.Layout(content, modifier.fillMaxWidth()) { parts, limits ->
    val all = parts.map { it.measure(androidx.compose.ui.unit.Constraints(maxWidth = limits.maxWidth)) }
    val free = limits.maxWidth - all.sumOf { it.width }
    if (free >= 0) {
        val high = all.maxOf { it.height }
        layout(limits.maxWidth, high) { var x = if (all.size == 1) free / 2 else 0; all.forEach { it.placeRelative(x, (high - it.height) / 2); x += it.width + free / maxOf(1, all.size - 1) } }
    } else layout(limits.maxWidth, all.sumOf { it.height }) { var y = 0; all.forEach { it.placeRelative(0, y); y += it.height } }
}

/** Which net a new message goes into. Shown only while mine is on. */
@Composable
internal fun NetChoice(fedi: Boolean, onChoose: (Boolean) -> Unit) {
    val colors = palette()
    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp).clip(RoundedCornerShape(9.dp)).background(colors.fill).padding(2.dp)) {
        for ((label, there) in listOf("LiChat" to false, "Fediverse" to true)) {
            val on = there == fedi
            BasicText(label, style = style(15f, 600, if (!on) colors.label else androidx.compose.ui.graphics.Color.White).copy(textAlign = TextAlign.Center),
                modifier = Modifier.weight(1f).clip(RoundedCornerShape(7.dp)).background(if (!on) androidx.compose.ui.graphics.Color.Transparent else if (there) palette().fediFill else NET_COLOR)
                    .selectable(selected = on, role = Role.RadioButton) { onChoose(there) }.padding(vertical = 9.dp)
                    .semantics { contentDescription = if (there) "Fediverse, unverschlüsselt" else "LiChat, verschlüsselt" })
        }
    }
}

/** Asked for the first time: the cid, the name they chose, the whole address, since when. No text before it is accepted. */
data class FediRequest(val cid: String, val name: String, val address: String, val at: Long)

fun fediRequests(account: Account): List<FediRequest> = synchronized(account.lock) { account.fedi.requests.map { cid ->
    val chat = account.chat(cid)
    FediRequest(cid, account.title(cid), chat.getString("adresse"), chat.getJSONArray("messages").optJSONObject(0)?.optLong("at") ?: 0)
} }

@Composable
internal fun FediRequestRows(waiting: List<FediRequest>, busy: Boolean, onAnswer: (FediRequest, answer: String) -> Unit) {
    val colors = palette()
    if (waiting.isEmpty()) return
    BasicText("Aus dem $OPEN_LINE", style = style(13f, 600, colors.fedi), modifier = Modifier.padding(horizontal = 32.dp, vertical = 8.dp).semantics { heading() })
    for (request in waiting) key(request.cid) {
        Section(null, modifier = Modifier.padding(bottom = 14.dp)) {
            Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Avatar(request.name, null, 44.dp)
                Column(Modifier.weight(1f).padding(start = 12.dp)) {
                    BasicText(request.name, style = style(17f, 600, colors.label))
                    BasicText(request.address, style = style(15f, 400, colors.secondary))
                    if (request.at > 0) BasicText("seit " + SimpleDateFormat("dd.MM.yyyy, HH:mm", Locale.GERMANY).format(Date(request.at * 1000)), style = style(13f, 400, colors.secondary))
                }
            }
            Choices(Modifier.padding(horizontal = 8.dp, vertical = 2.dp)) {
                // in the colour of this net: nobody takes it for a request inside LiChat
                BasicText("Annehmen", style = style(17f, 600, androidx.compose.ui.graphics.Color.White), modifier = Modifier.padding(vertical = 5.dp).clip(RoundedCornerShape(8.dp))
                    .background(palette().fediFill.copy(alpha = if (busy) 0.4f else 1f)).clickable(enabled = !busy, role = Role.Button) { onAnswer(request, "annehmen") }.padding(horizontal = 12.dp, vertical = 7.dp))
                TextButton("Löschen", colors.accent, enabled = !busy) { onAnswer(request, "loeschen") }
                TextButton("Blockieren", colors.red, enabled = !busy) { onAnswer(request, "blockieren") }
            }
        }
    }
}

/** Behind the name of the conversation. */
@Composable
internal fun FediDetails(account: Account, cid: String, version: Int, onBack: () -> Unit, onMute: (Boolean) -> Unit, onBlock: (whom: String, on: Boolean, who: String) -> Unit,
                         failed: String?, onFailedSeen: () -> Unit, onTone: (Boolean) -> Unit = {}, onArchive: (Boolean) -> Unit = {}) {
    val colors = palette()
    val chat = account.chat(cid)
    val (address, who) = chat.getString("adresse") to chat.getString("wer")
    val where = fediServer(who)
    val blocked = remember(version) { account.fedi.blocked }
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars)) {
        BarBox { Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = onBack) } }
        FailedNote(failed, onFailedSeen)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).windowInsetsPadding(WindowInsets.navigationBars)) {
            Column(Modifier.fillMaxWidth().padding(horizontal = 24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Avatar(account.title(cid), null, 88.dp)
                BasicText(account.title(cid), style = style(22f, 600, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 10.dp, bottom = 2.dp))
                SelectionContainer { BasicText(address, style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center)) }
                if (where != address.substringAfter('@')) BasicText("Der Account liegt auf $where.", style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 4.dp))
                OpenLine(13f, Modifier.padding(top = 8.dp))
                BasicText("Dein Server und der andere Server können diese Nachrichten lesen. Den Namen hat die Person selbst gewählt, verlass dich auf die Adresse.",
                    style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 4.dp, bottom = 20.dp))
            }
            Section(null, modifier = Modifier.padding(bottom = 24.dp)) {
                SwitchRow("Mitteilungen stummschalten", account.muted(cid), onMute)
                Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                ToneRow("Mitteilungston", io.github.veritasx1.lichat.Toene.said(androidx.compose.ui.platform.LocalContext.current, account.tone(cid), false)) { onTone(false) }
                Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                SwitchRow("Archivieren", account.archived(cid), onArchive)
                if (account.fedi.ready) for (whom in listOf(address) + sortedSetOf(where.substringBefore(':'), address.substringAfter('@'))) {
                    Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                    BasicText((if (whom == address) whom else "Alle von $whom") + if (whom in blocked) " nicht mehr blockieren" else " blockieren", style = style(17f, 400, colors.red),
                        modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { onBlock(whom, whom !in blocked, who) }.padding(16.dp))
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------------------------- settings

@Composable
private fun PublicName(value: String, onValue: (String) -> Unit, modifier: Modifier = Modifier) {
    val colors = palette()
    BasicTextField(value, { onValue(it.replace('\n', ' ').take(40)) }, singleLine = true, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Words, autoCorrectEnabled = false), modifier = modifier.semantics { contentDescription = "Öffentlicher Name" },
        decorationBox = { inner -> Box { if (value.isEmpty()) BasicText("Öffentlicher Name", style = style(17f, 400, colors.placeholder)); inner() } })
}

/** In the settings once my server has the bridge, and as long as mine is on. */
@Composable
internal fun FediSettings(account: Account, version: Int, busy: Boolean, onTurnOn: () -> Unit, onTurnOff: () -> Unit, onLeave: () -> Unit, onName: (String) -> Unit, onAllow: (String) -> Unit) {
    val colors = palette()
    val fedi = account.fedi
    @Composable fun Line() = Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
    if (!fedi.on) {
        Section("FEDIVERSE", footer = if (fedi.paused) "Ausgeschaltet. Unter ${fedi.address} bist du nicht zu finden. Dein Server hebt dein Profil auf, damit deine Kontakte dich nach dem Einschalten wieder erreichen."
            else "Ein Netz aus vielen unabhängigen Servern, zum Beispiel Mastodon. Nachrichten dorthin sind nicht Ende-zu-Ende-verschlüsselt.") {
            BasicText("Einschalten …", style = style(17f, 400, if (busy) colors.tertiary else colors.accent), modifier = Modifier.fillMaxWidth().clickable(enabled = !busy, role = Role.Button, onClick = onTurnOn).padding(16.dp))
            if (fedi.paused) { Line(); Leave(busy, onLeave) }
        }
        return
    }
    val clipboard = LocalClipboardManager.current
    val stored = remember(version) { fedi.name }
    var name by remember(stored) { mutableStateOf(stored) }
    Section("FEDIVERSE", footer = "Unter dieser Adresse bist du dort erreichbar. Adresse und Name sind öffentlich, Nachrichten sind unverschlüsselt.") {
        Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            BasicText(fedi.address, style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
            TextButton("Kopieren", colors.accent) { clipboard.setText(AnnotatedString(fedi.address)) }
        }
        Line()
        Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                BasicText("Öffentlicher Name", style = style(13f, 400, colors.secondary))
                PublicName(name, { name = it }, Modifier.fillMaxWidth().padding(vertical = 4.dp))
            }
            TextButton("Ändern", colors.accent, enabled = !busy && name.trim().let { it.isNotEmpty() && it != stored }) { onName(name) }
        }
        for (whom in remember(version) { fedi.blocked }) {
            Line()
            Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    BasicText(whom, style = style(17f, 400, colors.label))
                    BasicText("Blockiert", style = style(13f, 400, colors.secondary))
                }
                TextButton("Zulassen", colors.accent, enabled = !busy) { onAllow(whom) }
            }
        }
        Line()
        BasicText("Fediverse ausschalten …", style = style(17f, 400, colors.accent), modifier = Modifier.fillMaxWidth().clickable(enabled = !busy, role = Role.Button, onClick = onTurnOff).padding(16.dp))
        Line()
        Leave(busy, onLeave)
    }
}

@Composable
private fun Words(vararg parts: String) {
    for (part in parts) BasicText(part, style = style(15f, 400, palette().label), modifier = Modifier.fillMaxWidth().padding(top = 10.dp))
}

@Composable
internal fun FediOnCard(suggested: String, busy: Boolean, problem: String?, onClose: () -> Unit, onYes: (String) -> Unit) = TonCard("Fediverse einschalten?", onClose) {
    val colors = palette()
    var name by remember { mutableStateOf(suggested.take(40)) }
    Column(Modifier.verticalScroll(rememberScrollState())) {
        Words("Das Fediverse ist ein Netz aus vielen unabhängigen Servern, zum Beispiel Mastodon. Du kannst dort mit einzelnen Personen schreiben.",
            "Dein Name und deine Adresse werden öffentlich. Nachrichten ins Fediverse sind nicht Ende-zu-Ende-verschlüsselt. Dein Server und der andere Server können sie lesen.",
            "Deine Gespräche in LiChat bleiben verschlüsselt und getrennt davon.")
        BasicText("Öffentlicher Name", style = style(13f, 400, colors.secondary), modifier = Modifier.padding(top = 14.dp, bottom = 4.dp))
        PublicName(name, { name = it }, Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(colors.fill).padding(horizontal = 12.dp, vertical = 10.dp))
        if (problem != null) BasicText(problem, style = style(13f, 400, colors.red), modifier = Modifier.padding(top = 8.dp).semantics { liveRegion = LiveRegionMode.Polite })
        Choices(Modifier.padding(top = 8.dp)) {
            TextButton("Abbrechen", colors.accent, onClick = onClose)
            TextButton("Einschalten", colors.accent, 600, enabled = !busy && name.isNotBlank()) { onYes(name) }
        }
    }
}

@Composable
internal fun FediOffCard(onClose: () -> Unit, onYes: () -> Unit) = TonCard("Fediverse ausschalten?", onClose) {
    val colors = palette()
    Column(Modifier.verticalScroll(rememberScrollState())) {
        Words("Du bist dort nicht mehr zu finden und bekommst keine Nachrichten von dort. Deine Gespräche bleiben hier lesbar.",
            "Schaltest du es wieder ein, erreichen dich deine Kontakte wie vorher. Dafür behält dein Server deinen öffentlichen Namen, deinen Schlüssel und verschlüsselt die Eingänge der Server, mit denen du Kontakt hattest.")
        Choices(Modifier.padding(top = 8.dp)) {
            TextButton("Abbrechen", colors.accent, onClick = onClose)
            TextButton("Ausschalten", colors.accent, 600, onClick = onYes)
        }
    }
}

@Composable
private fun Leave(busy: Boolean, onLeave: () -> Unit) = BasicText("Profil endgültig löschen …", style = style(17f, 400, palette().red),
    modifier = Modifier.fillMaxWidth().clickable(enabled = !busy, role = Role.Button, onClick = onLeave).padding(16.dp))

@Composable
internal fun FediLeaveCard(address: String, onClose: () -> Unit, onYes: () -> Unit) = TonCard("Profil endgültig löschen?", onClose) {
    val colors = palette()
    Column(Modifier.verticalScroll(rememberScrollState())) {
        Words("Dein Server bittet die anderen Server, dein Profil zu löschen. Auf manchen Servern kannst du als $address danach niemanden mehr erreichen, auch wenn du das Fediverse wieder einschaltest.",
            "Was andere Server schon haben, lässt sich nicht sicher zurückholen. Deine Gespräche bleiben hier lesbar.")
        Choices(Modifier.padding(top = 8.dp)) {
            TextButton("Abbrechen", colors.accent, onClick = onClose)
            TextButton("Endgültig löschen", colors.red, 600, onClick = onYes)
        }
    }
}
