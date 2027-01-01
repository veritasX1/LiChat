package io.github.veritasx1.lichat.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Lizenzen
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** 161e53c3: „Lizenzen“, over the settings. A tap shows the whole text, back leads to the list first, at the same place. */
@Composable
fun LizenzenView(onBack: () -> Unit) {
    val colors = palette()
    val assets = LocalContext.current.assets
    val all by produceState<Lizenzen?>(null) { value = withContext(Dispatchers.IO) { Lizenzen(assets.open("LIZENZEN-DRITTER.txt").use { it.readBytes().decodeToString() }) } }
    var open by rememberSaveable { mutableStateOf<String?>(null) }
    val list = rememberLazyListState()
    val back = { if (open != null) open = null else onBack() }
    BackHandler { back() }
    val shown = all?.groups?.flatMap { it.second }?.firstOrNull { it.key == open }
    Column(Modifier.wholeScreen("Lizenzen").nothingBehind().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars)) {
        BarBox {
            BasicText(shown?.name?.substringAfterLast(':') ?: "Lizenzen", style = style(17f, 600, colors.label), maxLines = 1, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.align(Alignment.Center).padding(horizontal = 90.dp).semantics { heading() })
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Zurück", colors.accent, 600) { back() } }
        }
        val edge = PaddingValues(top = 8.dp, bottom = 24.dp + WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding())
        val there = all
        if (there != null && shown != null) LazyColumn(Modifier.fillMaxSize(), contentPadding = edge) {
            items(there.text(shown)) { BasicText(it, style = style(15f, 400, colors.label), modifier = Modifier.padding(horizontal = 16.dp, vertical = 5.dp)) }
        } else if (there != null) LazyColumn(Modifier.fillMaxSize(), list, contentPadding = edge) {
            item { BasicText(OWN, style = style(13f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 32.dp)) }
            for ((heading, parts) in there.groups) {
                item { BasicText(heading, style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 32.dp, end = 32.dp, top = 20.dp, bottom = 6.dp).semantics { heading() }) }
                itemsIndexed(parts) { i, part ->
                    val top = if (i == 0) 10.dp else 0.dp; val bottom = if (i == parts.lastIndex) 10.dp else 0.dp
                    Column(Modifier.padding(horizontal = 16.dp).fillMaxWidth().clip(RoundedCornerShape(top, top, bottom, bottom)).background(colors.cell).clickable(role = Role.Button) { open = part.key }) {
                        if (i > 0) Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                        BasicText(part.name, style = style(17f, 400, colors.label), modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 8.dp))
                        BasicText(part.licence, style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 16.dp, end = 16.dp, bottom = 8.dp))
                    }
                }
            }
        }
    }
}

private const val OWN = "LiChat ist freie Software unter der GNU General Public License, Version 3. Den ganzen Text und den Quelltext gibt es auf lisoftware.de/lichat. Diese Bestandteile von anderen sind enthalten:"
