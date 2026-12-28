package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Inviting

/** Who may invite, for somebody who may not (3f187e40). */
internal fun whoInvites(names: List<String>) = when (names.size) {
    0 -> "Einladen kann auf diesem Server nur der Betreiber."
    1 -> "Einladen kann auf diesem Server nur der Betreiber: ${names[0]}"
    else -> "Einladen können auf diesem Server nur die Betreiber: ${names.dropLast(1).joinToString(", ")} und ${names.last()}"
}

/** In the settings of whoever runs the server. */
@Composable
internal fun ServerSettings(inviting: Inviting, onOnlyMe: (Boolean) -> Unit) =
    Section("DEIN SERVER", footer = if (inviting.onlyOperators) "Du betreibst diesen Server. Neue Leute kommen nur mit einer Einladung von dir dazu."
        else "Du betreibst diesen Server. Zurzeit können alle, die ihn nutzen, weitere Leute einladen.") {
        SwitchRow("Nur der Betreiber lädt ein", inviting.onlyOperators, onOnlyMe)
    }

/** Asked before invitations of others end. */
@Composable
internal fun OnlyOperatorsCard(open: Int, onClose: () -> Unit, onYes: () -> Unit) = TonCard("Nur noch selbst einladen?", onClose) {
    val colors = palette()
    Column(Modifier.verticalScroll(rememberScrollState())) {
        BasicText(if (open == 1) "Eine Einladung, die jemand anderes verschickt hat, ist noch offen. Sie gilt danach nicht mehr."
            else "$open Einladungen, die andere verschickt haben, sind noch offen. Sie gelten danach nicht mehr.",
            style = style(15f, 400, colors.label), modifier = Modifier.fillMaxWidth().padding(top = 8.dp))
        BasicText("Wer schon dabei ist, bleibt dabei.", style = style(15f, 400, colors.label), modifier = Modifier.fillMaxWidth().padding(top = 8.dp))
        Choices(Modifier.padding(top = 8.dp)) {
            TextButton("Abbrechen", colors.accent, onClick = onClose)
            TextButton("Umstellen", colors.accent, 600, onClick = onYes)
        }
    }
}
