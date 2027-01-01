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

    /** cc5b47c2: with the phone's high contrast in every combination, Blau and the Fediverse too. */
    @Test
    fun highContrastReachesEverythingWritten() {
        assertTrue("so ist Blau ohne", contrast(Color.White, Palette(false).mine) < 4.5f)
        val bad = mutableListOf<String>(); val blue = listOf(false, true).map { "blau" to Palette(it, strong = true) }
        for ((name, one) in blue + (schemes.own.drop(1) + schemes.more).flatMap { s -> listOfNotNull(s.light, s.dark).map { s.name to Palette(it.dark, it, s.foreign, strong = true) } }) for (p in listOf(one, one.fediverse())) {
            fun check(what: String, text: Color, ground: Color) { if (text.alpha < 1f || contrast(text, ground) < 4.48f) bad += "$name $what ${contrast(text, ground)}" }
            for (g in p.surfaces) for ((what, c) in listOf("Text" to p.label, "Nebentext" to p.secondary, "leer" to p.placeholder, "leiser" to p.tertiary, "Akzent" to p.accent, "gelesen" to p.read, "Rot" to p.red, "Fediverse" to p.fedi)) check(what, c, g)
            check("eigene Blase", p.quiet(true, 0.5f), p.mine); check("Code", p.onMine, over(p.patch(true, 0.18f), p.mine)); check("Markieren", p.accentOnBlack, Color.Black)
        }
        assertTrue("${bad.size} zu schwach:\n" + bad.take(20).joinToString("\n"), bad.isEmpty())
    }

    @Test
    fun blueStaysAsItWas() {
        for (dark in listOf(false, true)) Palette(dark).run {
            assertEquals(if (dark) Color(0xFF0A84FF) else Color(0xFF007AFF), mine)
            assertEquals(mine, accent); assertEquals(accent, read); assertEquals(Color.White, onMine)
            assertEquals(if (dark) Color(0xFF26252A) else Color(0xFFE9E9EB), theirs)
            assertEquals(if (dark) Color(0x99EBEBF5) else Color(0xFF6D6D72), secondary); assertEquals(if (dark) Color(0xFFFF453A) else Color(0xFFD70015), red)
            for (ground in listOf(background, grouped, cell, bar)) for (text in listOf(secondary, red)) assertTrue("$dark", contrast(over(text, ground), ground) >= 4.5f)          // f94a5d02
            assertEquals(tertiary, placeholder)
            assertEquals(Color.White.copy(alpha = 0.85f), quiet(true, 0.85f))
            assertEquals(Color.White.copy(alpha = 0.18f), patch(true, 0.18f))
        }
    }
}
