package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameMillis
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.DeviceLists
import io.github.veritasx1.lichat.core.HeldWords

/** Above the input when something has to be decided first (core/Geraeteliste.kt): what it is, and the ways out. [decide] runs a
 *  step beside the screen and sends afterwards what waited; [onWrite] opens the conversation with somebody. */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun Geraetefrage(account: Account, cid: String, question: DeviceLists.Question, decide: ((Account) -> Unit) -> Unit, onWrite: (String) -> Unit) {
    val colors = palette()
    val name = account.display(question.name)
    var sure by remember(question) { mutableStateOf(false) }; var anyway by remember(question) { mutableStateOf(false) }
    // Whenever the buttons change, another one lies where the finger still is: a second quick tap does nothing, whoever keeps tapping waits longer
    // (7036b45e: it agreed unread; ae9eb299: „Abbrechen“ twice took somebody out). Only „Abbrechen“ always works.
    val shown = Triple(question, sure, anyway); var rested by remember(shown) { mutableStateOf(false) }; var early by remember { mutableIntStateOf(0) }
    LaunchedEffect(shown, early) { val from = withFrameMillis { it }; while (withFrameMillis { it } - from < TAP_REST_MS) Unit; rested = true }
    fun meant(step: () -> Unit) { if (rested) step() else early++ }
    Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp).clip(RoundedCornerShape(18.dp)).background(colors.fill).padding(start = 14.dp, end = 6.dp, top = 10.dp)) {
        key(anyway) { val scroll = rememberScrollState(); BasicText(if (anyway) HeldWords.sure(account.lists.shown(question.devices))
            else if (sure) "Frag $name vorher selbst, zum Beispiel am Telefon, ob LiChat neu eingerichtet wurde. Sicherer ist es, den neuen Kontakt-Code von $name zu scannen."
            else question.text, style = style(15f, 400, colors.label), modifier = Modifier.padding(end = 8.dp).heightIn(max = (LocalConfiguration.current.screenHeightDp * 0.4f).dp).fading(scroll).verticalScroll(scroll).semantics { liveRegion = LiveRegionMode.Polite }) }
        FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            val by = question.devices.mapNotNull { it.by }.distinct().filter { it != account.username }.take(2)          // the next ones after these
            val out = HeldWords.takeOut(question.devices)
            if (question.others) {
                if (sure) TextButton("Abbrechen", colors.accent) { sure = false }
                TextButton(if (sure) "Neu bestätigen" else "Neu bestätigen …", colors.accent, 600) {
                    meant { if (sure) decide { it.lists.confirmAgain(question.name) } else sure = true }
                }
            } else if (anyway) {
                TextButton("Abbrechen", colors.accent, 600) { anyway = false }
                TextButton("Trotzdem senden", colors.red) { meant { decide { it.lists.sendAnyway(cid, question.devices.map { d -> d.key }) } } }
            } else {
                if (question.alone) TextButton("Neues Gespräch", colors.accent, 600) { meant { onWrite(question.name) } }
                else if (out != null) TextButton(out, colors.red) { meant { decide { it.lists.takeOut(cid) } } }
                for (who in by) TextButton("${account.display(who)} entfernen", colors.red) { meant { decide { it.remove(cid, listOf(who)) } } }
                TextButton("Trotzdem senden …", colors.accent, if (question.alone) 400 else 600) { meant { anyway = true } }
            }
        }
    }
}

/** The lower edge fades as long as there is more to read. */
private fun Modifier.fading(scroll: ScrollState) = graphicsLayer { compositingStrategy = if (scroll.canScrollForward) CompositingStrategy.Offscreen else CompositingStrategy.Auto }.drawWithContent {
    drawContent()
    if (scroll.canScrollForward) drawRect(Brush.verticalGradient(listOf(Color.Black, Color.Transparent), startY = size.height - 56.dp.toPx(), endY = size.height), blendMode = BlendMode.DstIn)
}
