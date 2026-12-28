package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.GroupLink
import io.github.veritasx1.lichat.core.Join
import io.github.veritasx1.lichat.core.Joining
import io.github.veritasx1.lichat.core.LookedAt
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/* A link into a group (core/Gruppenlink.kt, 34cf8ab6): making and passing it on, asking to be let in, and who waits for an answer.
   The words are those of Ubuntu's gruppenlink_view.py. */

private const val ABOUT = "Wer den Link öffnet, kann um Aufnahme bitten. Schick ihn nur Leuten, die in die Gruppe sollen, denn jeder kann ihn weitergeben."
private const val CONFIRM = "Du entscheidest bei jeder Person. Wer schon einmal entfernt wurde, muss immer warten."
private const val TAKE_BACK = "Wer den Link hat, kommt damit nicht mehr in die Gruppe. Offene Bitten verfallen. Wer schon dabei ist, bleibt."

private fun moment(seconds: Long) = SimpleDateFormat("dd.MM.yyyy, HH:mm", Locale.GERMANY).format(Date(seconds * 1000))

class GroupLinkActions(
    val make: (confirm: Boolean, days: Int) -> Unit = { _, _ -> },
    val confirm: (Boolean) -> Unit = {},
    val send: (String) -> Unit = {},
    val share: (String) -> Unit = {},
    val drop: () -> Unit = {},
)

/** Mine into this group, or how to make one. */
@Composable
fun GroupLinkScreen(title: String, link: GroupLink?, busy: Boolean, failed: String?, onFailedSeen: () -> Unit, onBack: () -> Unit, actions: GroupLinkActions) {
    val colors = palette()
    val clipboard = LocalClipboardManager.current
    var confirm by remember { mutableStateOf(true) }
    var week by remember { mutableStateOf(false) }
    var copied by remember(link?.link) { mutableStateOf(false) }
    var taking by remember { mutableStateOf(false) }
    @Composable
    fun Line() = Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
    @Composable
    fun Row(text: String, red: Boolean = false, onClick: () -> Unit) = BasicText(text, style = style(17f, 400, if (busy) colors.tertiary else if (red) colors.red else colors.accent),
        modifier = Modifier.fillMaxWidth().clickable(enabled = !busy, role = Role.Button, onClick = onClick).padding(16.dp))
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars)) {
        Box(Modifier.fillMaxWidth().height(barHeight(52.dp))) {
            Row(Modifier.align(Alignment.CenterStart).padding(start = 4.dp).clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onBack)
                .semantics(mergeDescendants = true) { contentDescription = "Zurück zu Info" }.heightIn(min = 44.dp).padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                GlyphIcon(Glyph.Back, colors.accent, 24.dp)
                BasicText("Info", style = style(17f, 400, colors.accent), modifier = Modifier.clearAndSetSemantics { })
            }
            BasicText("Einladungslink", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
        }
        FailedNote(failed, onFailedSeen)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).windowInsetsPadding(WindowInsets.navigationBars)) {
            if (link == null) {
                BasicText(ABOUT, style = style(15f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 32.dp, vertical = 12.dp))
                Section(null, footer = CONFIRM) {
                    SwitchRow("Beitritt bestätigen", confirm) { confirm = it }
                    Line()
                    SwitchRow("Nur eine Woche gültig", week) { week = it }
                }
                Spacer(Modifier.height(20.dp))
                Section(null) { Row(if (busy) "Link wird erstellt …" else "Link erstellen") { actions.make(confirm, if (week) 7 else 0) } }
            } else {
                Column(Modifier.fillMaxWidth().padding(vertical = 12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    QrCode(link.uri, Modifier.size(260.dp).semantics { contentDescription = "QR-Code für die Gruppe $title" }, dense = true)
                    BasicText(if (link.until > 0) "Gültig bis ${moment(link.until)}" else "Gültig, bis du ihn zurückziehst",
                        style = style(13f, 400, colors.secondary), modifier = Modifier.padding(top = 8.dp))
                }
                Section(null, footer = ABOUT) {
                    Row(if (copied) "Link kopiert" else "Link kopieren") { clipboard.setText(AnnotatedString(link.link)); copied = true }
                    Line()
                    Row("In LiChat senden …") { actions.send(link.link) }
                    Line()
                    Row("Mit anderer App senden …") { actions.share(link.link) }
                }
                Spacer(Modifier.height(20.dp))
                Section(null, footer = CONFIRM) { SwitchRow("Beitritt bestätigen", link.confirm, actions.confirm) }
                Spacer(Modifier.height(20.dp))
                Section(null) { Row("Link zurückziehen …", red = true) { taking = true } }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
    li.material.LiErscheinen(taking, li.material.LiAuftrittArt.DIALOG) {
        SureCard("Link zurückziehen?", TAKE_BACK, "Zurückziehen", { taking = false }) { taking = false; actions.drop() } }
}

/** Who wants into a group of mine: part of „Anfragen“. [groupOf]: its name; [fullOf]: the whole address. */
@Composable
internal fun JoinRows(joins: List<Join>, busy: Boolean, groupOf: (String) -> String, fullOf: (String) -> String, onAnswer: (Join, answer: String) -> Unit) {
    if (joins.isEmpty()) return
    val colors = palette()
    BasicText("Diese Personen möchten in eine deiner Gruppen. Den Namen wählt jeder selbst, verlass dich auf die Adresse darunter. Wer abgelehnt wird, erfährt davon nichts.",
        style = style(13f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 32.dp, vertical = 12.dp))
    for (join in joins) androidx.compose.runtime.key(join.id) {
        val shown = join.shown.ifEmpty { join.name.substringBefore('@') }
        Section(null, modifier = Modifier.padding(bottom = 14.dp)) {
            Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Avatar(shown, null, 44.dp)
                Column(Modifier.weight(1f).padding(start = 12.dp)) {
                    BasicText(shown, style = style(17f, 600, colors.label))
                    BasicText(fullOf(join.name), style = style(15f, 400, colors.secondary))
                    BasicText("möchte in die Gruppe „${groupOf(join.chat)}“", style = style(15f, 400, colors.label), modifier = Modifier.padding(top = 2.dp))
                    if (join.out) BasicText("Wurde dort schon einmal entfernt.", style = style(15f, 400, colors.red), modifier = Modifier.padding(top = 2.dp))
                    BasicText("seit " + moment(join.at), style = style(13f, 400, colors.secondary))
                }
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 2.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                TextButton("Aufnehmen", colors.accent, 600, enabled = !busy) { onAnswer(join, "aufnehmen") }
                TextButton("Löschen", colors.accent, enabled = !busy) { onAnswer(join, "loeschen") }
                TextButton("Blockieren", colors.red, enabled = !busy) { onAnswer(join, "blockieren") }
            }
        }
    }
}

/** A message that is only a link into a group: which one, and „Ansehen“ – what is asked for stands there. */
@Composable
internal fun GroupCard(name: String, mine: Boolean, modifier: Modifier, asked: Boolean = false, onLook: (() -> Unit)?) {
    val colors = palette()
    Column(modifier.width(IntrinsicSize.Max).clip(RoundedCornerShape(18.dp)).background(if (mine) colors.mine else colors.theirs).padding(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Avatar(name.ifEmpty { "Gruppe" }, null, 40.dp)
            Column(Modifier.padding(start = 10.dp, end = 6.dp)) {
                BasicText(name.ifEmpty { "Gruppe" }, style = style(17f, 600, if (mine) colors.onMine else colors.label), maxLines = 2, overflow = TextOverflow.Ellipsis)
                BasicText("Einladung in eine Gruppe", style = style(13f, 400, colors.quiet(mine, 0.7f)))
            }
        }
        if (onLook != null) BasicText(if (asked) "Bitte gesendet" else "Ansehen", style = style(17f, 600, colors.accent).copy(textAlign = TextAlign.Center),
            modifier = Modifier.fillMaxWidth().padding(top = 8.dp).clip(RoundedCornerShape(10.dp)).clickable(role = Role.Button, onClick = onLook).background(colors.fill)
                .padding(horizontal = 20.dp, vertical = 10.dp))
    }
}

/** What the link says – nothing leaves before „Um Aufnahme bitten“. [who]: as shown here, [whole]: their whole address. */
@Composable
fun JoinCard(link: LookedAt, who: String, whole: String, onNo: () -> Unit, onYes: () -> Unit) {
    val colors = palette()
    TonCard(if (link.group.isEmpty()) "In diese Gruppe?" else "In die Gruppe „${link.group}“?", onNo) {
        BasicText("Eingeladen hat ${if (who == whole) who else "$who ($whole)"}.", style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(top = 10.dp))
        BasicText("Mit deiner Bitte gehen dein Name und deine Adresse mit. In der Gruppe sehen dich dann alle, die dabei sind.",
            style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(vertical = 8.dp))
        if (link.waiting) BasicText("Du hast schon gebeten und wartest auf Aufnahme.", style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(bottom = 4.dp))
        Choices(Modifier.padding(top = 4.dp)) {
            TextButton("Abbrechen", colors.accent, onClick = onNo)
            TextButton(if (link.waiting) "Noch einmal bitten" else "Um Aufnahme bitten", colors.accent, 600, onClick = onYes)
        }
    }
}

/** The line above the conversations while I wait somewhere. */
@Composable
internal fun JoiningRow(waiting: List<Joining>, onOpen: () -> Unit) {
    val colors = palette()
    Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onOpen).padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        BasicText(if (waiting.size == 1) "Wartet auf Aufnahme: ${waiting[0].group.ifEmpty { "Gruppe" }}" else "Wartet auf Aufnahme in ${waiting.size} Gruppen",
            style = style(15f, 400, colors.secondary), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
        GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp)
    }
}

@Composable
fun JoiningCard(waiting: List<Joining>, nameOf: (String) -> String, onStop: (Joining) -> Unit, onClose: () -> Unit) {
    val colors = palette()
    TonCard("Wartet auf Aufnahme", onClose) {
        BasicText("Wirst du aufgenommen, erscheint die Gruppe in deiner Liste. Eine Ablehnung erfährst du nicht.",
            style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(vertical = 10.dp))
        Column(Modifier.fillMaxWidth().heightIn(max = 320.dp).verticalScroll(rememberScrollState())) {
            for (one in waiting) Column(Modifier.fillMaxWidth().padding(vertical = 6.dp)) {
                BasicText(one.group.ifEmpty { "Gruppe" }, style = style(17f, 600, colors.label))
                BasicText("${nameOf(one.from)}, ${moment(one.since)}", style = style(13f, 400, colors.secondary))
                TextButton("Nicht mehr warten", colors.red) { onStop(one) }
            }
        }
        TextButton("Fertig", colors.accent, 600, onClick = onClose)
    }
}
