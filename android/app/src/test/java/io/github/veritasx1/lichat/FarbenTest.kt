package io.github.veritasx1.lichat

import androidx.compose.ui.graphics.Color
import io.github.veritasx1.lichat.ui.Palette
import io.github.veritasx1.lichat.ui.Schemes
import io.github.veritasx1.lichat.ui.contrast
import io.github.veritasx1.lichat.ui.over
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/** Card e18e7a37: every colour combination is readable everywhere, and without a choice nothing changes. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class FarbenTest {
    private val schemes by lazy { Schemes.of(RuntimeEnvironment.getApplication()) }

    @Test
    fun allAreThere() {
        assertEquals(listOf("Blau", "Indigo", "Violett", "Beere", "Terrakotta", "Petrol", "Graphit"), schemes.own.map { it.name })
        assertEquals(244, schemes.more.size)
        val all = schemes.own + schemes.more
        assertEquals(all.size, all.map { it.id }.toSet().size)
        assertEquals("blau", schemes.find("gibt es nicht").id)
    }

    @Test
    fun everythingIsReadable() {
        val bad = mutableListOf<String>()
        for (s in schemes.own.drop(1) + schemes.more) for (v in listOfNotNull(s.light, s.dark)) {
            val p = Palette(v.dark, v, s.foreign)
            fun check(what: String, text: Color, ground: Color, least: Float = 4.5f) {
                if (contrast(text, ground) < least - 0.02f) bad += "${s.name} ${if (v.dark) "dunkel" else "hell"} $what ${contrast(text, ground)}"
            }
            for (g in p.surfaces) { check("Text", p.label, g); check("Nebentext", p.secondary, g); if (s.foreign) check("Rot", p.red, g) }
            for (g in listOf(p.background, p.grouped, p.cell, p.bar, p.theirs)) check("Akzent", p.accent, g)
            check("eigene Blase", p.onMine, p.mine)
            check("eigene Blase, Code", p.onMine, over(p.patch(true, 0.18f), p.mine))
            check("fremde Blase, Code", p.label, over(p.patch(false, 0.18f), p.theirs))
            check("Markieren", p.accentOnBlack, Color.Black)
        }
        assertTrue("${bad.size} zu schwach:\n" + bad.joinToString("\n"), bad.isEmpty())
    }

    @Test
    fun blueStaysAsItWas() {
        for (dark in listOf(false, true)) Palette(dark).run {
            assertEquals(if (dark) Color(0xFF0A84FF) else Color(0xFF007AFF), mine)
            assertEquals(mine, accent); assertEquals(accent, read); assertEquals(Color.White, onMine)
            assertEquals(if (dark) Color(0xFF26252A) else Color(0xFFE9E9EB), theirs)
            assertEquals(if (dark) Color(0x99EBEBF5) else Color(0x993C3C43), secondary)
            assertEquals(tertiary, placeholder)
            assertEquals(Color.White.copy(alpha = 0.85f), quiet(true, 0.85f))
            assertEquals(Color.White.copy(alpha = 0.18f), patch(true, 0.18f))
        }
    }
}
