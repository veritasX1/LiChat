package io.github.veritasx1.lichat

import org.junit.Assert.assertEquals
import org.junit.Test

/** Card a35a239e: every page change goes in the direction it leads, like iOS (template LiNotes). */
class NavigationTest {
    /** The stack the pages slide on (card f97a1bd3): back walks it down; „Neue Nachricht“ is a sheet over the list. */
    @Test
    fun stackFromThePage() {
        assertEquals(listOf(Page.List), stack(Page.List))
        assertEquals(listOf(Page.List, Page.Chat("a")), stack(Page.Chat("a")))
        assertEquals(listOf(Page.List, Page.Chat("a"), Page.Info("a")), stack(Page.Info("a")))
        assertEquals(listOf(Page.List, Page.Settings), stack(Page.Settings))
        assertEquals(listOf(Page.List, Page.Settings, Page.Look), stack(Page.Look))
        assertEquals(listOf(Page.List), stack(Page.New))
    }

    @Test
    fun backLeadsUp() {
        assertEquals(null, parent(Page.List))
        assertEquals(Page.List, parent(Page.Chat("a")))
        assertEquals(Page.Chat("a"), parent(Page.Info("a")))
        assertEquals(Page.List, parent(Page.New))
        assertEquals(Page.Info("a"), parent(Page.Write("max", "a")))
        assertEquals("privately: back into the group's conversation", Page.Chat("a"), parent(Page.Write("max", "a", "{}")))
        assertEquals(Page.List, parent(Page.Requests))
    }
}
