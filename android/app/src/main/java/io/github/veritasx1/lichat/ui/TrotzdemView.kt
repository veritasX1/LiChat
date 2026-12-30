package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

/** 930e680d: place, camera and time cannot be taken out of [what] („diesem Video“) – the person decides, nothing has gone out yet. */
@Composable
fun TrotzdemSenden(what: String, to: String, onNo: () -> Unit, onYes: () -> Unit) = TonCard(if (to.isEmpty()) "Trotzdem senden?" else "Trotzdem an „$to“ senden?", onNo) { val colors = palette()
    BasicText("LiChat kann Ort, Kamera und Uhrzeit nicht sicher aus $what entfernen.", style = style(15f, 400, colors.label), modifier = Modifier.padding(vertical = 10.dp))
    Choices(Modifier.padding(top = 4.dp)) { TextButton("Trotzdem senden", colors.accent, onClick = onYes); TextButton("Nicht senden", colors.accent, 600, onClick = onNo) } }
