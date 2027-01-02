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
import io.github.veritasx1.lichat.day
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
fun CodeField(code: String, onCode: (String) -> Unit, label: String = "Sicherungscode, 30 Ziffern", most: Int = 30, modifier: Modifier = Modifier) {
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
            if (!state.on) Section(null, footer = "Eine verschlüsselte Datei in einem Ordner deiner Wahl. Damit und mit einem Sicherungscode aus 30 Ziffern kommst du nach einem verlorenen Handy wieder in deinen Account, " +
                "mit Verlauf, Bildern und Dateien. Über den Server geht davon nichts.") {
                Act("Sicherung einrichten …", enabled = !busy, onClick = onCode)
            } else {
                Section(null, footer = "Einmal am Tag im WLAN. Die letzten zwei Sicherungen bleiben, ältere löscht LiChat. Nach einem neuen Sicherungscode oder in einem anderen Ordner bleiben die früheren liegen. In einem Cloud-Ordner sieht der Anbieter Name, Größe und Uhrzeit der Datei.") {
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
                Section(null, footer = if (ending) "LiChat legt dann keine neuen Dateien mehr an. Die vorhandenen bleiben im Ordner." else "Frühere Sicherungen brauchen weiter den Sicherungscode, mit dem sie gemacht wurden.") {
                    Act("Anderen Ordner wählen …", enabled = !busy, onClick = onFolder)
                    Divider()
                    Act("Neuen Sicherungscode erzeugen …", enabled = !busy, onClick = onCode)
                    Divider()
                    Act(if (ending) "Wirklich ausschalten?" else "Ausschalten", colors.red, !busy) { if (ending) { ending = false; onOff() } else ending = true }
                }
                BasicText("Wer die Datei und den Sicherungscode hat, hat deinen Account. Bewahre beides getrennt auf.", style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 32.dp, end = 32.dp, top = 12.dp))
            }
            Section("VERLAUF WIEDERHERSTELLEN", footer = "Holt die Nachrichten aus einer Sicherung dieses Accounts dazu. Was schon da ist, kommt nicht doppelt.") {
                if (state.adding) Going("Wird wiederhergestellt …", state.progress) else {
                    Act(state.file ?: "Datei wählen …", enabled = !busy, onClick = onFile)
                    if (state.file != null) {
                        Divider(); CodeField(typed, { typed = it })
                        Divider(); Act("Wiederherstellen", enabled = !busy && typed.length == 30) { onAdd(typed) }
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
        Title("Sicherungscode", "Sicherung", onBack)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(bottom = 24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            BasicText("Schreib diese 30 Ziffern auf Papier und bewahre sie nicht bei der Sicherung auf. LiChat zeigt sie nur jetzt. Ohne sie ist die Datei wertlos, niemand kann sie dir wiedergeben.",
                style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp, vertical = 12.dp))
            Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp).fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(colors.cell).padding(vertical = 18.dp)
                .clearAndSetSemantics { contentDescription = "Sicherungscode: " + code.chunked(5).joinToString(", ") { it.toList().joinToString(" ") } }, horizontalAlignment = Alignment.CenterHorizontally) {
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
    BasicText("Du bekommst deinen Account mit dem Verlauf zurück. Lesen kannst du sofort alles. Schreiben kannst du in einem Gespräch, sobald dort jemand online war.",
        style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp).padding(top = 6.dp, bottom = 18.dp))
    Section(null) {
        if (busy) Going("Dein Account kommt zurück …", progress) else {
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
fun Waits(account: Account, cid: String, text: String, onDevices: () -> Unit = {}, onAnew: () -> Unit) {
    val colors = palette()
    var sure by remember(cid) { mutableStateOf(false) }
    val anew = remember(cid, text) { account.backups.canBeginAnew(cid) }
    Column(Modifier.fillMaxWidth().windowInsetsPadding(WindowInsets.navigationBars).padding(horizontal = 24.dp, vertical = 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        BasicText(if (sure) "Das hilft, wenn dort ebenfalls niemand mehr im Gespräch ist, zum Beispiel weil LiChat neu eingerichtet wurde. Der Verlauf zieht mit um." else text,
            style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
        if (text == io.github.veritasx1.lichat.core.CONFIRM_FIRST) TextButton("Geräte ansehen", colors.accent, 600, onClick = onDevices)
        else if (anew) Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            if (sure) TextButton("Abbrechen", colors.accent) { sure = false }
            TextButton(if (sure) "Beginnen" else "Neues Gespräch beginnen …", colors.accent, if (sure) 600 else 400) { if (sure) { sure = false; onAnew() } else sure = true }
        }
    }
}

/** Only one of my devices takes another out (715c1e55). They have no names here, so none is said. */
@Composable
fun MissingDevicesCard(count: Int, onRemove: () -> Unit, onKeep: () -> Unit) {
    val colors = palette()
    Box(Modifier.fillMaxSize().dimmedAndShut(), contentAlignment = Alignment.Center) {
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

/** Back out of a backup: which of my other devices are really mine – a page of its own before anything else. Until then nothing goes out.
 *  Devices have no names outside, so the day they were signed in stands for them. [devices] null: still asking the server. */
@Composable
fun MyDevicesPage(at: Long, devices: List<io.github.veritasx1.lichat.core.Backups.ReturnDevice>?, problem: String?, busy: Boolean, onLater: () -> Unit, onMine: (List<String>) -> Unit) {
    BackHandler(onBack = onLater)
    BeginPage("Sind das deine Geräte?", null) {
        val colors = palette()
        var off by remember(devices) { mutableStateOf(devices.orEmpty().filter { it.off }.map { it.key }.toSet()) }
        BasicText(if (devices.orEmpty().any { it.fresh }) "Inzwischen ist ein Gerät dazugekommen. Behalte es nur, wenn du es gerade selbst verbunden hast." else "Auf diesen Geräten erscheinen gleich auch deine neuen Nachrichten. Was du nicht mehr hast oder nicht kennst, meldest du ab.",
            style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp).padding(top = 6.dp, bottom = 18.dp))
        Section(null, "Im Zweifel abmelden. Du kannst das Gerät später wieder verbinden.") {
            if (devices == null && problem == null) BasicText("Wird geladen …", style = style(17f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp))
            devices?.forEachIndexed { i, one ->
                val out = one.key in off
                if (i > 0) Divider()
                Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        BasicText(if (one.fresh) "Gerade dazugekommenes Gerät" else if (at == 0L) "Anderes Gerät" else if (one.saved) "Gerät aus der Sicherung, ${day(at)}" else "Gerät, nach der Sicherung dazugekommen", style = style(17f, 400, if (out) colors.secondary else colors.label))
                        BasicText(if (out) "Wird abgemeldet" else if (one.since > 0) "Laut Server angemeldet seit ${day(one.since)}" else "Laut Server nicht mehr angemeldet", style = style(13f, 400, colors.secondary))
                    }
                    TextButton(if (out) "Behalten" else "Abmelden", if (out) colors.accent else colors.red, enabled = !busy) { off = if (out) off - one.key else off + one.key }
                }
            }
        }
        if (problem != null) BasicText(problem, style = style(15f, 400, colors.red).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp, vertical = 14.dp).semantics { liveRegion = LiveRegionMode.Polite })
        Spacer(Modifier.height(12.dp))
        BigButton(if (devices != null && off.size == devices.size) "Weiter" else "Das sind meine Geräte", enabled = devices != null && !busy) { onMine(devices.orEmpty().map { it.key } - off) }
        TextButton("Später", colors.accent, enabled = !busy, onClick = onLater)
    }
}

/** The server's list of my devices does not go with the backup: nothing has been changed yet. */
@Composable
fun ListsDifferCard(text: String, onLink: (() -> Unit)?, onAlone: (() -> Unit)?, onCancel: () -> Unit) {
    val colors = palette()
    var sure by remember { mutableStateOf(false) }
    BackHandler { if (sure) sure = false else onCancel() }
    Box(Modifier.fillMaxSize().dimmedAndShut(), contentAlignment = Alignment.Center) {
        Column(Modifier.liDialogFlaeche().padding(28.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell).verticalScroll(rememberScrollState()), horizontalAlignment = Alignment.CenterHorizontally) {
            BasicText(if (sure) "Alle anderen Geräte abmelden?" else "Deine Sicherung und der Server passen nicht zusammen.", style = style(17f, 600, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 18.dp, start = 16.dp, end = 16.dp).semantics { heading() })
            BasicText(if (sure) "Deine Kontakte sehen, dass sich deine Geräte geändert haben." else text + if (onAlone == null) "\n\nHast du kein anderes Gerät mehr, wende dich an den Betreiber eures Servers." else "",
                style = style(13f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp))
            @Composable fun way(label: String, note: String, color: Color, act: () -> Unit) {
                Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                Column(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = act).padding(horizontal = 16.dp, vertical = 12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    BasicText(label, style = style(17f, 400, color).copy(textAlign = TextAlign.Center))
                    if (note.isNotEmpty()) BasicText(note, style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center))
                }
            }
            if (sure) {
                way("Abbrechen", "", colors.accent) { sure = false }
                way("Abmelden", "", colors.red, onAlone ?: onCancel)
            } else {
                if (onLink != null) way("Mit einem anderen Gerät verbinden", "Du hast LiChat noch auf einem zweiten Gerät. Den Verlauf holst du danach aus der Sicherung.", colors.accent, onLink)
                if (onAlone != null) way("Nur dieses Gerät verwenden", "Alle anderen Geräte werden abgemeldet. Du kannst sie später neu verbinden.", colors.red) { sure = true }
                way("Abbrechen", "Es bleibt alles, wie es ist.", colors.accent, onCancel)
            }
        }
    }
}

/** Another device of mine came back out of a backup. */
@Composable
fun CameBackCard(at: String, onRemove: () -> Unit, onMe: () -> Unit) {
    val colors = palette()
    Box(Modifier.fillMaxSize().dimmedAndShut(), contentAlignment = Alignment.Center) {
        Column(Modifier.liDialogFlaeche().padding(36.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell), horizontalAlignment = Alignment.CenterHorizontally) {
            BasicText("Dein Account wurde aus einer Sicherung wiederhergestellt", style = style(17f, 600, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 18.dp, start = 16.dp, end = 16.dp))
            BasicText("Das war $at auf einem anderen Gerät. Warst du es nicht, hat jemand deine Sicherung und den Sicherungscode. Melde das Gerät dann ab und erzeuge einen neuen Sicherungscode.",
                style = style(13f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp))
            for ((label, color, act) in listOf(Triple("Das war ich", colors.accent, onMe), Triple("Gerät entfernen", colors.red, onRemove))) {
                Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                BasicText(label, style = style(17f, if (act === onMe) 600 else 400, color).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = act).padding(12.dp))
            }
        }
    }
}
