package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Einstellungssuche
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class EinstellungssucheTest {
    private fun first(query: String) = Einstellungssuche.find(query).firstOrNull()?.key

    @Test
    fun whatPeopleCallIt() {
        for ((query, key) in listOf("Backup" to "sicherung", "gerät" to "geraete", "geraet" to "geraete", "Dunkelmodus" to "darstellung", "Fingerabdruck" to "sperre", "mast" to "mastodon",
            "Account löschen" to "konto", "  bluetooth " to "ohnenetz", "Töne" to "toene", "gelesen" to "nachrichten", "HD" to "fotos", "Open Source" to "lizenzen")) assertEquals(query, key, first(query))
        for (none in listOf("", "  ", "…", "xyz", "backup xyz")) assertEquals(none, null, first(none))
    }

    @Test
    fun onlyWhatIsThere() {
        assertTrue(Einstellungssuche.find("Mastodon") { it.key != "mastodon" }.none { it.key == "mastodon" })
        assertEquals(Einstellungssuche.ALL.size, Einstellungssuche.ALL.map { it.key }.toSet().size)
    }
}
