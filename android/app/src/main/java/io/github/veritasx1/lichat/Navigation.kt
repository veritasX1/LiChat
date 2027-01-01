package io.github.veritasx1.lichat

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import li.material.liBlattFlaeche

private val Page.sheet get() = this == Page.New || this == Page.NewMasto

/** Where „Zurück“ leads from a page; null on the list. */
fun parent(page: Page): Page? = when (page) {
    Page.List -> null
    is Page.Chat -> page.from?.let { Page.Info(it) } ?: Page.List
    is Page.Write -> if (page.quote == null) Page.Info(page.from) else Page.Chat(page.from)
    Page.New, Page.NewMasto, Page.Settings, Page.Requests -> Page.List
    is Page.Info -> Page.Chat(page.cid, page.from)
    is Page.Link -> Page.Info(page.cid)
    Page.Look, Page.Seen, Page.Backup -> Page.Settings
    is Page.Tone -> page.cid?.let { Page.Info(it, page.from) } ?: Page.Settings
}

/** The pages under [page], from the list up – what the back gesture walks through (a new conversation is a sheet, not a page). */
fun stack(page: Page): kotlin.collections.List<Page> =
    if (page.sheet) listOf(Page.List) else (parent(page)?.let { stack(it) } ?: emptyList()) + page

/**
 * Shows [page] and moves every change like iOS 27 (card f97a1bd3, Michelle's iPhone measurement): LiMaterial's page
 * stack – forward on a spring 0.30 s from the right, the page below glides 30 % along and darkens, back the other way,
 * the back swipe follows the finger 1:1 and keeps its speed, a cancelled swipe springs back. „Neue Nachricht“ rises as
 * a sheet over the list. With „Animationen entfernen“ everything only cross-fades. The page's state (scroll position)
 * is kept while it is on the stack.
 */
@Composable
fun Navigation(page: Page, onBack: (Page) -> Unit, content: @Composable (Page) -> Unit) {
    val pages = stack(page)
    li.material.LiSeitenstapel(
        seiten = pages,
        schluessel = { p -> "${pages.indexOf(p)}:$p" },
        zurueck = { parent(pages.last())?.let(onBack) },
        zurueckErlaubt = !page.sheet,
    ) { p -> content(p) }
    li.material.LiErscheinen(page.takeIf { it.sheet }) { sheet ->
        androidx.compose.foundation.layout.Box(Modifier.liBlattFlaeche().fillMaxSize()) { content(sheet) }
        BackHandler { onBack(Page.List) }
    }
}
