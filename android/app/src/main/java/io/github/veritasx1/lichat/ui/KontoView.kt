package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp

/** Gone. [said]: what LiChat could not do and the person can. */
@Composable
internal fun AccountDeletedCard(said: String, onDone: () -> Unit) = TonCard("Dein Account ist gelöscht", onDone) {
    BasicText(said, style = style(15f, 400, palette().label), modifier = Modifier.fillMaxWidth().padding(top = 10.dp))
    Choices(Modifier.padding(top = 8.dp)) { TextButton("LiChat beenden", palette().accent, 600, onClick = onDone) }
}

/** The account for good (0dfe02d9): what goes, what stays, and the own user name typed once more. */
@Composable
internal fun DeleteAccountCard(username: String, operator: Boolean, mastodon: Boolean, busy: Boolean, problem: String?, onClose: () -> Unit, onYes: () -> Unit) =
    TonCard("Account endgültig löschen?", { if (!busy) onClose() }) {
        val colors = palette()
        // with the keyboard, too, the two buttons stay in view
        val keyboard = with(androidx.compose.ui.platform.LocalDensity.current) { WindowInsets.ime.getBottom(this).toDp() }
        val room = (androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp.dp - keyboard - 260.dp).coerceAtLeast(120.dp)
        var typed by remember { mutableStateOf("") }
        Column(Modifier.heightIn(max = room).verticalScroll(rememberScrollState())) {
            @Composable fun line(text: String) = BasicText(text, style = style(15f, 400, colors.label), modifier = Modifier.fillMaxWidth().padding(top = 10.dp))
            line("Du verlässt alle Gespräche. Der Server löscht deinen Account mit allem, was dazugehört, und LiChat löscht alles auf diesem Gerät.")
            line("Bei anderen bleibt, was du ihnen geschickt hast. Auf deinen weiteren Geräten bleibt der Verlauf, bis du LiChat dort entfernst. Eine Sicherung bleibt in ihrem Ordner, deinen Account bringt sie nicht zurück.")
            line("Deinen Benutzernamen bekommt niemand mehr, auch du nicht.")
            if (mastodon) line("Dein Mastodon-Account wird hier abgemeldet. Bei deinem Anbieter bleibt er bestehen.")
            if (operator) line("Du betreibst diesen Server. Ist dein Account weg, können ihn in LiChat nur noch die anderen Betreiber verwalten.")
            BasicText("Gib zur Bestätigung deinen Benutzernamen ein: $username", style = style(15f, 600, colors.label), modifier = Modifier.fillMaxWidth().padding(top = 14.dp))
            BasicTextField(typed, { typed = it.take(40) }, singleLine = true, enabled = !busy, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.None, autoCorrectEnabled = false),
                modifier = Modifier.padding(top = 8.dp).fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(colors.grouped).padding(12.dp)
                    .semantics { contentDescription = "Benutzername zur Bestätigung" })
            problem?.let { BasicText(it, style = style(15f, 400, colors.red), modifier = Modifier.fillMaxWidth().padding(top = 10.dp).saidAtOnce()) }
        }
        if (busy) BasicText("Wird gelöscht …", style = style(17f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(vertical = 16.dp))
        else Choices(Modifier.padding(top = 8.dp)) {
            TextButton("Abbrechen", colors.accent, onClick = onClose)
            TextButton("Endgültig löschen", colors.red, 600, enabled = typed.trim().lowercase() == username, onClick = onYes)
        }
    }
