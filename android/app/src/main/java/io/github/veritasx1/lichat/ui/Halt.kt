package io.github.veritasx1.lichat.ui

import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.NonSkippableComposable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameMillis
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.unit.dp

/** The Column for what stands in a list and is left early (return@RowColumn). Column itself is inline: leaving it, or the entry around it, from inside
 *  loses count of the groups as soon as the list uses the place of another entry again – LiChat ended while scrolling past a call. */
@Composable
@NonSkippableComposable
fun RowColumn(modifier: Modifier = Modifier, horizontalAlignment: Alignment.Horizontal = Alignment.Start, verticalArrangement: Arrangement.Vertical = Arrangement.Top,
              content: @Composable ColumnScope.() -> Unit) {
    Column(modifier, verticalArrangement, horizontalAlignment, content)
}

/** How long a second tap still belongs to what was there: anywhere, and in the corner where „Fertig“ was and „Anrufen“ is. */
const val TAP_REST_MS = 450L
const val CORNER_REST_MS = 1500L

/** Something that covered everything has gone ([layer] is what lies on top, -1: nothing): a tap meant for it must not reach what shows now. In the
 *  corner somebody who keeps tapping calls nobody either: every tap there makes the rest longer (6a5c76fd, taps 0.7 s apart). */
@Composable
fun TapShield(layer: Int) {
    var last by remember { mutableStateOf(layer) }
    if (last == layer) return
    if (last < 0) { LaunchedEffect(layer) { last = layer }; return }          // something opens
    var corner by remember(layer) { mutableStateOf(false) }          // only that is left
    val tapped = remember(layer) { booleanArrayOf(false) }
    LaunchedEffect(layer) {
        var from = withFrameMillis { it }; val began = from
        while (true) {
            val now = withFrameMillis { it }
            if (tapped[0]) { tapped[0] = false; from = now }
            if (now - began >= TAP_REST_MS) corner = true
            if (now - from >= CORNER_REST_MS || layer >= 0 && corner) break
        }
        last = layer
    }
    Box(Modifier.fillMaxSize()) {
        val all = if (corner) Modifier.align(Alignment.TopEnd).windowInsetsPadding(WindowInsets.statusBars).size(120.dp, 60.dp) else Modifier.fillMaxSize()
        Box(all.pointerInput(Unit) {
            awaitPointerEventScope { while (true) awaitPointerEvent(PointerEventPass.Initial).changes.forEach { if (it.pressed && !it.previousPressed) tapped[0] = true; it.consume() } }
        })
    }
}

/** For a line that says what went wrong: a screen reader reads it out when it appears. */
internal fun Modifier.saidAtOnce() = semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }
