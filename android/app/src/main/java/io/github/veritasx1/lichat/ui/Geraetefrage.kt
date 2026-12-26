package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.DeviceLists

/** Above the input when something has to be decided first (core/Geraeteliste.kt): what it is, and the ways out. [decide] runs a
 *  step beside the screen and sends afterwards what waited; [onWrite] opens the conversation with somebody. */
@Composable
fun Geraetefrage(account: Account, cid: String, question: DeviceLists.Question, decide: ((Account) -> Unit) -> Unit, onWrite: (String) -> Unit) {
    val colors = palette()
    val name = account.display(question.name)
    var sure by remember(question) { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp).clip(RoundedCornerShape(18.dp)).background(colors.fill).padding(start = 14.dp, end = 6.dp, top = 10.dp)) {
        BasicText(if (sure) "Frag $name vorher selbst, zum Beispiel am Telefon, ob LiChat neu eingerichtet wurde. Sicherer ist es, den neuen Kontakt-Code von $name zu scannen."
            else question.text, style = style(15f, 400, colors.label), modifier = Modifier.padding(end = 8.dp).semantics { liveRegion = LiveRegionMode.Polite })
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            val by = question.by
            if (question.others) {
                if (sure) TextButton("Abbrechen", colors.accent) { sure = false }
                TextButton(if (sure) "Neu bestätigen" else "Neu bestätigen …", colors.accent, 600) {
                    if (sure) decide { it.lists.confirmAgain(question.name) } else sure = true
                }
            } else {
                if (question.alone) TextButton("Neue Unterhaltung", colors.accent, 600) { onWrite(question.name) }
                else if (by == null) TextButton("Gerät entfernen", colors.red) { decide { it.lists.takeOut(cid) } }
                if (by != null && by != account.username) TextButton("${account.display(by)} entfernen", colors.red) { decide { it.remove(cid, listOf(by)) } }
                TextButton("Trotzdem senden", colors.accent, if (question.alone) 400 else 600) { decide { it.lists.sendAnyway(cid) } }
            }
        }
    }
}
