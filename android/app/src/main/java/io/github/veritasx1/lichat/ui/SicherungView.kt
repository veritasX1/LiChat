package io.github.veritasx1.lichat.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.OffsetMapping
import androidx.compose.ui.text.input.TransformedText
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Account
import li.material.liAbdunkeln
import li.material.liDialogFlaeche

/*
 * The encrypted backup on the screen (core/Sicherung.kt, docs/SICHERUNG.md): Einstellungen › Sicherung, „Aus einer Sicherung“ at the very
 * beginning, a conversation that waits, and the question when another device came back. What is going on is in Sicherungen (app).
 */

/** What there is to show; the page itself asks nobody. [last], [size]: 0 without one. [late]: since when none worked. */
class BackupState(val on: Boolean = false, val folder: String? = null, val last: String? = null, val size: String? = null, val late: Boolean = false, val attachments: Boolean = true,
                  val writing: Boolean = false, val adding: Boolean = false, val progress: Float = 0f, val problem: String? = null, val done: String? = null,
                  val code: String? = null, val file: String? = null, val without: Int = 0)          // [without]: pictures and files this phone did not have

@Composable
private fun Divider() = Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(palette().separator))

@Composable
private fun Value(label: String, value: String, red: Boolean = false) {
    val colors = palette()
    Row(Modifier.fillMaxWidth().semantics(mergeDescendants = true) { }.padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        BasicText(label, style = style(17f, 400, colors.label))
        BasicText(value, style = style(17f, 400, if (red) colors.red else colors.secondary).copy(textAlign = TextAlign.End), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f).padding(start = 12.dp))
    }
}

@Composable
private fun Act(label: String, color: Color = palette().accent, enabled: Boolean = true, onClick: () -> Unit) =
    BasicText(label, style = style(17f, 400, if (enabled) color else palette().tertiary),
        modifier = Modifier.fillMaxWidth().clickable(enabled = enabled, role = Role.Button, onClick = onClick).padding(horizontal = 16.dp, vertical = 12.dp))

@Composable
private fun Going(label: String, progress: Float) {
    val colors = palette()
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp).semantics(mergeDescendants = true) { progressBarRangeInfo = ProgressBarRangeInfo(progress, 0f..1f) }) {
        BasicText(label, style = style(17f, 400, colors.label))
        Box(Modifier.padding(top = 10.dp).fillMaxWidth().height(4.dp).clip(CircleShape).background(colors.fill)) {
            Box(Modifier.fillMaxWidth(progress.coerceIn(0.03f, 1f)).fillMaxHeight().clip(CircleShape).background(colors.accent))
        }
    }
}

/** 30 digits, shown in groups of five as they are typed. */
@Composable
fun CodeField(code: String, onCode: (String) -> Unit, label: String = "Code aus 30 Ziffern", most: Int = 30, modifier: Modifier = Modifier) {
    val colors = palette()
    BasicTextField(code, { typed -> onCode(typed.filter { it in '0'..'9' }.take(most)) }, textStyle = style(17f, 400, colors.label).copy(fontFeatureSettings = "tnum"), cursorBrush = SolidColor(colors.accent),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, autoCorrectEnabled = false), visualTransformation = { text ->
            val end = text.length
            TransformedText(AnnotatedString(text.text.chunked(5).joinToString(" ")), object : OffsetMapping {
                override fun originalToTransformed(offset: Int) = if (offset == 0) 0 else offset + (offset - 1) / 5
                override fun transformedToOriginal(offset: Int) = (offset - offset / 6).coerceIn(0, end)
            })
        }, modifier = modifier.fillMaxWidth().padding(16.dp).semantics { contentDescription = label },
        decorationBox = { inner -> Box { if (code.isEmpty()) BasicText(label, style = style(17f, 400, colors.placeholder)); inner() } })
}

@Composable
internal fun Title(title: String, back: String, onBack: () -> Unit) {
    val colors = palette()
    BarBox {
        Row(Modifier.fillMaxSize(), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.weight(1f)) {
                Row(Modifier.padding(start = 4.dp).clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onBack)
                    .semantics(mergeDescendants = true) { contentDescription = "Zurück zu $back" }.heightIn(min = 44.dp).padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                    GlyphIcon(Glyph.Back, colors.accent, 24.dp)
                    BasicText(back, style = style(17f, 400, colors.accent), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.clearAndSetSemantics { })
                }
            }
            BasicText(title, style = style(17f, 600, colors.label), maxLines = 1, modifier = Modifier.padding(horizontal = 8.dp).semantics { heading() })
            Spacer(Modifier.weight(1f))
        }
    }
}

/** The line in the settings. */
@Composable
fun BackupRow(value: String, late: Boolean, onOpen: () -> Unit) = Section("SICHERUNG") {
    val colors = palette()
    Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onOpen).padding(horizontal = 16.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
        BasicText("Sicherung", style = style(17f, 400, colors.label))
        BasicText(value, style = style(17f, 400, if (late) colors.red else colors.secondary).copy(textAlign = TextAlign.End), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f).padding(start = 12.dp))
        GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp, Modifier.padding(start = 6.dp))
    }
}

@Composable
fun BackupScreen(state: BackupState, onBack: () -> Unit, onCode: () -> Unit, onForget: () -> Unit, onFolder: () -> Unit, onNow: () -> Unit, onAttachments: (Boolean) -> Unit, onOff: () -> Unit,
                 onFile: () -> Unit, onAdd: (String) -> Unit) {
    val colors = palette()
    if (state.code != null) return NewCode(state.code, androidx.compose.runtime.saveable.rememberSaveable(state.code) { java.security.SecureRandom().nextInt(5) }, onForget, onFolder)
    var ending by remember { mutableStateOf(false) }
    var typed by remember(state.file) { mutableStateOf("") }
    val busy = state.writing || state.adding
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime))) {
        Title("Sicherung", "Einstellungen", onBack)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(bottom = 24.dp)) {
            (state.problem ?: state.done)?.let { BasicText(it, style = style(15f, 400, if (state.problem != null) colors.red else colors.label).copy(textAlign = TextAlign.Center),
                modifier = Modifier.fillMaxWidth().padding(horizontal = 32.dp, vertical = 16.dp).semantics { liveRegion = LiveRegionMode.Polite }) }
            if (!state.on) Section(null, footer = "Eine verschlüsselte Datei in einem Ordner deiner Wahl. Damit und mit einem Code aus 30 Ziffern kommst du nach einem verlorenen Handy wieder in dein Konto, " +
                "mit Verlauf, Bildern und Dateien. Über den Server geht davon nichts.") {
                Act("Sicherung einrichten …", enabled = !busy, onClick = onCode)
            } else {
                Section(null, footer = "Einmal am Tag im WLAN. Die letzten zwei Sicherungen bleiben, ältere löscht LiChat. Nach einem neuen Code oder in einem anderen Ordner bleiben die früheren liegen. In einem Cloud-Ordner sieht der Anbieter Name, Größe und Uhrzeit der Datei.") {
                    Value("Letzte Sicherung", state.last ?: "Noch keine", state.late)
                    if (state.size != null) { Divider(); Value("Größe", state.size) }
                    Divider()
                    Value("Ordner", state.folder ?: "Nicht erreichbar", state.folder == null)
                    Divider()
                    if (state.writing) Going("Wird gesichert …", state.progress) else Act("Jetzt sichern", enabled = !busy, onClick = onNow)
                }
                Spacer(Modifier.height(20.dp))
                Section(null, footer = "Ohne Bilder und Dateien wird die Sicherung viel kleiner. Die kleinen Vorschaubilder sind immer dabei." +
                    if (!state.attachments || state.without == 0) "" else "\n\nNicht enthalten: " + (if (state.without == 1) "ein Foto oder eine Datei" else "${state.without} Fotos und Dateien") + ", weil dieses Handy sie nicht hat.") {
                    SwitchRow("Bilder und Dateien mitsichern", state.attachments, onAttachments)
                }
                Spacer(Modifier.height(20.dp))
                Section(null, footer = if (ending) "LiChat legt dann keine neuen Dateien mehr an. Die vorhandenen bleiben im Ordner." else "Frühere Sicherungen brauchen weiter den Code, mit dem sie gemacht wurden.") {
                    Act("Anderen Ordner wählen …", enabled = !busy, onClick = onFolder)
                    Divider()
                    Act("Neuen Code erzeugen …", enabled = !busy, onClick = onCode)
                    Divider()
                    Act(if (ending) "Wirklich ausschalten?" else "Ausschalten", colors.red, !busy) { if (ending) { ending = false; onOff() } else ending = true }
                }
                BasicText("Wer die Datei und den Code hat, hat dein Konto. Bewahre beides getrennt auf.", style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 32.dp, end = 32.dp, top = 12.dp))
            }
            Section("VERLAUF EINSPIELEN", footer = "Holt die Nachrichten aus einer Sicherung dieses Kontos dazu. Was schon da ist, kommt nicht doppelt.") {
                if (state.adding) Going("Wird eingespielt …", state.progress) else {
                    Act(state.file ?: "Datei wählen …", enabled = !busy, onClick = onFile)
                    if (state.file != null) {
                        Divider(); CodeField(typed, { typed = it })
                        Divider(); Act("Einspielen", enabled = !busy && typed.length == 30) { onAdd(typed) }
                    }
                }
            }
        }
    }
}

/** The code, once. One group of it by chance and the last one are typed back before it goes on: then all of it stands somewhere (f7ee5e73). */
@Composable
internal fun NewCode(code: String, asked: Int, onBack: () -> Unit, onFolder: () -> Unit) {
    val colors = palette()
    BackHandler(onBack = onBack)
    var typed by remember(code) { mutableStateOf("") }
    val wanted = code.chunked(5)[asked] + code.takeLast(5); val right = typed == wanted
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime))) {
        Title("Dein Code", "Sicherung", onBack)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(bottom = 24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            BasicText("Schreib diese 30 Ziffern auf Papier und bewahre sie nicht bei der Sicherung auf. LiChat zeigt sie nur jetzt. Ohne sie ist die Datei wertlos, niemand kann sie dir wiedergeben.",
                style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp, vertical = 12.dp))
            Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp).fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(colors.cell).padding(vertical = 18.dp)
                .clearAndSetSemantics { contentDescription = "Code: " + code.chunked(5).joinToString(", ") { it.toList().joinToString(" ") } }, horizontalAlignment = Alignment.CenterHorizontally) {
                for (row in code.chunked(5).chunked(2)) Row(Modifier.padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(28.dp)) {
                    for (group in row) BasicText(group, style = style(26f, 600, colors.label).copy(fontFeatureSettings = "tnum"))
                }
            }
            Section(null, footer = "Zur Kontrolle: Tipp die ${listOf("erste", "zweite", "dritte", "vierte", "fünfte")[asked]} und die letzte Fünfergruppe von deinem Zettel ab.") { CodeField(typed, { typed = it }, "Diese zehn Ziffern", 10) }
            if (typed.length == 10 && !right) BasicText("Das stimmt nicht überein.", style = style(15f, 400, colors.red), modifier = Modifier.padding(top = 10.dp).semantics { liveRegion = LiveRegionMode.Polite })
            Spacer(Modifier.height(10.dp))
            BigButton("Ordner wählen", enabled = right, onClick = onFolder)
        }
    }
}

/** At the very beginning: „Aus einer Sicherung“. */
@Composable
fun RestoreScreen(file: String?, busy: Boolean, progress: Float, problem: String?, onBack: () -> Unit, onFile: () -> Unit, onRestore: (String) -> Unit) = BeginPage("Aus einer Sicherung", onBack.takeIf { !busy }) {
    val colors = palette()
    var typed by remember { mutableStateOf("") }
    BasicText("Du bekommst dein Konto mit dem Verlauf zurück. Danach nehmen dich deine Gesprächspartner wieder auf, sobald sie online sind. Bis dahin kannst du alles lesen, aber noch nicht schreiben.",
        style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp).padding(top = 6.dp, bottom = 18.dp))
    Section(null) {
        if (busy) Going("Dein Konto kommt zurück …", progress) else {
            Act(file ?: "Datei wählen …", onClick = onFile)
            if (file != null) { Divider(); CodeField(typed, { typed = it }) }
        }
    }
    if (problem != null) BasicText(problem, style = style(15f, 400, colors.red).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp, vertical = 14.dp).semantics { liveRegion = LiveRegionMode.Polite })
    Spacer(Modifier.height(12.dp))
    if (!busy) BigButton("Wiederherstellen", enabled = file != null && typed.length == 30) { onRestore(typed) }
    BasicText("Hast du das alte Gerät noch? Auf ihm wird LiChat dabei abgemeldet. Richte danach in den Einstellungen eine neue Sicherung ein, diese hier bringt dich nur einmal zurück.", style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp, vertical = 10.dp))
}

/** In place of the input: nobody has taken me in here again yet. */
@Composable
fun Waits(account: Account, cid: String, text: String, onAnew: () -> Unit) {
    val colors = palette()
    var sure by remember(cid) { mutableStateOf(false) }
    val anew = remember(cid, text) { account.backups.canBeginAnew(cid) }
    Column(Modifier.fillMaxWidth().windowInsetsPadding(WindowInsets.navigationBars).padding(horizontal = 24.dp, vertical = 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        BasicText(if (sure) "Das hilft, wenn dort ebenfalls niemand mehr im Gespräch ist, zum Beispiel weil LiChat neu eingerichtet wurde. Der Verlauf zieht mit um." else text,
            style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
        if (anew) Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            if (sure) TextButton("Abbrechen", colors.accent) { sure = false }
            TextButton(if (sure) "Beginnen" else "Neues Gespräch beginnen …", colors.accent, if (sure) 600 else 400) { if (sure) { sure = false; onAnew() } else sure = true }
        }
    }
}

/** Only one of my devices takes another out (715c1e55). They have no names here, so none is said. */
@Composable
fun MissingDevicesCard(count: Int, onRemove: () -> Unit, onKeep: () -> Unit) {
    val colors = palette()
    Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x66000000)), contentAlignment = Alignment.Center) {
        Column(Modifier.liDialogFlaeche().padding(36.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell), horizontalAlignment = Alignment.CenterHorizontally) {
            BasicText(if (count == 1) "Hast du eines deiner Geräte abgemeldet?" else "Hast du mehrere deiner Geräte abgemeldet?", style = style(17f, 600, colors.label).copy(textAlign = TextAlign.Center),
                modifier = Modifier.padding(top = 18.dp, start = 16.dp, end = 16.dp).semantics { heading() })
            BasicText(if (count == 1) "Dein Server führt es nicht mehr auf." else "Dein Server führt sie nicht mehr auf.", style = style(13f, 400, colors.label).copy(textAlign = TextAlign.Center),
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp))
            for ((label, color, act) in listOf(Triple("Behalten", colors.accent, onKeep), Triple("Entfernen", colors.red, onRemove))) {
                Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                BasicText(label, style = style(17f, if (act === onKeep) 600 else 400, color).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = act).padding(12.dp))
            }
        }
    }
}

/** Another device of mine came back out of a backup. */
@Composable
fun CameBackCard(at: String, onRemove: () -> Unit, onMe: () -> Unit) {
    val colors = palette()
    Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x66000000)), contentAlignment = Alignment.Center) {
        Column(Modifier.liDialogFlaeche().padding(36.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell), horizontalAlignment = Alignment.CenterHorizontally) {
            BasicText("Dein Konto wurde aus einer Sicherung wiederhergestellt", style = style(17f, 600, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 18.dp, start = 16.dp, end = 16.dp))
            BasicText("Das war $at auf einem anderen Gerät. Warst du es nicht, hat jemand deine Sicherung und den Code. Entferne das Gerät dann und erzeuge einen neuen Code.",
                style = style(13f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp))
            for ((label, color, act) in listOf(Triple("Das war ich", colors.accent, onMe), Triple("Gerät entfernen", colors.red, onRemove))) {
                Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                BasicText(label, style = style(17f, if (act === onMe) 600 else 400, color).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = act).padding(12.dp))
            }
        }
    }
}
