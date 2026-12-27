package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp

/** „Dunkel · Petrol“ – what stands beside „Darstellung“ in the settings. */
fun lookName(context: android.content.Context, appearance: String, colorsId: String) =
    (APPEARANCES.firstOrNull { it.first == appearance } ?: APPEARANCES[0]).second + " · " +
        if (colorsId == "blau") "Blau" else Schemes.of(context).find(colorsId).name

/** Einstellungen › Darstellung (card e18e7a37): appearance and colours, for this phone only. A tap works at once. */
@Composable
fun LookScreen(appearance: String, colorsId: String, darkWanted: Boolean, onAppearance: (String) -> Unit, onColors: (String) -> Unit, onBack: () -> Unit) {
    val colors = palette()
    val schemes = Schemes.of(LocalContext.current)
    val chosen = schemes.find(colorsId)
    var more by rememberSaveable { mutableStateOf(chosen.foreign) }
    var query by rememberSaveable { mutableStateOf("") }
    val found = remember(query) { query.trim().let { q -> if (q.isEmpty()) schemes.more else schemes.more.filter { it.name.contains(q, ignoreCase = true) } } }
    val whole: androidx.compose.foundation.lazy.grid.LazyGridItemSpanScope.() -> GridItemSpan = { GridItemSpan(maxLineSpan) }
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars)) {
        Box(Modifier.fillMaxWidth().height(barHeight(52.dp))) {
            Row(Modifier.align(Alignment.CenterStart).padding(start = 4.dp).clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onBack)
                .semantics(mergeDescendants = true) { contentDescription = "Zurück zu Einstellungen" }.heightIn(min = 44.dp).padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                GlyphIcon(Glyph.Back, colors.accent, 24.dp)
                BasicText("Einstellungen", style = style(17f, 400, colors.accent), modifier = Modifier.clearAndSetSemantics { })
            }
            BasicText("Darstellung", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).offset(x = 24.dp))
        }
        LazyVerticalGrid(GridCells.Adaptive(150.dp), Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.ime.union(WindowInsets.navigationBars)),
            contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 24.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item(key = "modus", span = whole) {
                Column {
                    Caption("ERSCHEINUNGSBILD")
                    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(colors.cell)) {
                        APPEARANCES.forEachIndexed { i, (key, name) ->
                            if (i > 0) Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                            Row(Modifier.fillMaxWidth().selectable(key == appearance, role = Role.RadioButton) { onAppearance(key) }
                                .heightIn(min = 48.dp).padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                                BasicText(name, style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
                                if (key == appearance) GlyphIcon(Glyph.Check, colors.accent, 18.dp)
                            }
                        }
                    }
                    Note(if (chosen.foreign && (chosen.light == null || chosen.dark == null))
                        "„${chosen.name}“ gibt es nur in einer Fassung – sie gilt in Hell und Dunkel."
                        else "Gilt nur für LiChat. Automatisch folgt der Einstellung deines Handys.")
                }
            }
            item(key = "farben", span = whole) { Caption("FARBEN") }
            items(schemes.own, key = { it.id }, contentType = { "karte" }) { SchemeCard(it, it.id == chosen.id, darkWanted) { onColors(it.id) } }
            item(key = "mehr", span = whole) {
                Column {
                    Box(Modifier.padding(top = 8.dp).fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(colors.cell)
                        .clickable(role = Role.Button) { more = !more; query = "" }.padding(16.dp)) {
                        BasicText(if (more) "Weitere Farben ausblenden" else "Weitere Farben anzeigen", style = style(17f, 400, colors.accent))
                    }
                    Note(if (more) "${schemes.more.size} Paletten aus dem GNOME-Terminal Ptyxis. Manche haben nur eine Fassung, sie gilt dann in Hell und Dunkel."
                        else "Nur auf diesem Handy gespeichert. Deine Gesprächspartner sehen ihre eigenen Farben.")
                }
            }
            if (more) {
                item(key = "suche", span = whole) {
                    BasicTextField(query, { query = it }, singleLine = true, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
                        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(colors.fill).padding(horizontal = 12.dp, vertical = 11.dp)
                            .semantics { contentDescription = "Palette suchen" },
                        decorationBox = { inner -> Box { if (query.isEmpty()) BasicText("Palette suchen", style = style(17f, 400, colors.placeholder)); inner() } })
                }
                if (found.isEmpty()) item(key = "nichts", span = whole) { BasicText("Keine Palette gefunden", style = style(15f, 400, colors.secondary), modifier = Modifier.padding(16.dp)) }
                items(found, key = { it.id }, contentType = { "karte" }) { SchemeCard(it, it.id == chosen.id, darkWanted) { onColors(it.id) } }
            }
        }
    }
}

@Composable
private fun Caption(text: String) = BasicText(text, style = style(13f, 400, palette().secondary), modifier = Modifier.padding(start = 16.dp, top = 20.dp, bottom = 6.dp))

@Composable
private fun Note(text: String) = BasicText(text, style = style(13f, 400, palette().secondary), modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 6.dp))

/** A small conversation in the combination's own colours, its name below, the chosen one with a check. */
@Composable
private fun SchemeCard(scheme: Scheme, chosen: Boolean, darkWanted: Boolean, onChoose: () -> Unit) {
    val colors = palette()
    val look = remember(scheme, darkWanted) { scheme.preview(darkWanted) }
    Column(Modifier.clip(RoundedCornerShape(12.dp)).selectable(chosen, role = Role.RadioButton, onClick = onChoose).semantics(mergeDescendants = true) { contentDescription = scheme.name }) {
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(look.ground)
            .border(if (chosen) 2.dp else 0.5.dp, if (chosen) colors.accent else colors.separator, RoundedCornerShape(12.dp))
            .padding(10.dp).clearAndSetSemantics { }, verticalArrangement = Arrangement.spacedBy(6.dp)) {
            BasicText("Kommst du?", style = style(12f, 400, look.text), maxLines = 1,
                modifier = Modifier.clip(RoundedCornerShape(11.dp)).background(look.theirs).padding(horizontal = 9.dp, vertical = 4.dp))
            BasicText("Ja, gleich!", style = style(12f, 400, look.onMine), maxLines = 1,
                modifier = Modifier.align(Alignment.End).clip(RoundedCornerShape(11.dp)).background(look.mine).padding(horizontal = 9.dp, vertical = 4.dp))
        }
        Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 6.dp).clearAndSetSemantics { }, verticalAlignment = Alignment.CenterVertically) {
            BasicText(scheme.name, style = style(13f, if (chosen) 600 else 400, colors.label), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
            if (chosen) GlyphIcon(Glyph.Check, colors.accent, 15.dp)
        }
    }
}
