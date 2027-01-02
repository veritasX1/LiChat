package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.EFFECTS
import io.github.veritasx1.lichat.core.SCREEN_EFFECTS
import io.github.veritasx1.lichat.core.TEXT_EFFECTS
import io.github.veritasx1.lichat.core.describe
import io.github.veritasx1.lichat.ui.EFFECT_GROUPS
import io.github.veritasx1.lichat.ui.effectSend
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** 56ed8ad4: the names may change, what goes into a message may not – LiChat 1.2 knows an effect by exactly these words. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class EffekteNamenTest {
    private val sent = listOf("knall", "laut", "sanft", "tinte", "konfetti", "ballons", "liebe", "feuerwerk", "gross", "klein", "schuetteln", "nicken", "zittern")

    @Test fun whatIsSentStays() {
        assertEquals(sent.toSet(), EFFECTS.keys)
        assertEquals(sent, EFFECT_GROUPS.flatMap { it.second })
        assertEquals(setOf("konfetti", "ballons", "liebe", "feuerwerk"), SCREEN_EFFECTS)
        assertEquals(setOf("gross", "klein", "schuetteln", "nicken", "zittern"), TEXT_EFFECTS)
    }

    @Test fun namesAsDecided() {
        assertEquals(listOf("Nachdrücklich", "Betont", "Behutsam", "Verdeckt"), EFFECT_GROUPS[0].second.map(EFFECTS::get))
        assertEquals("Größer" to "Kleiner", EFFECTS["gross"] to EFFECTS["klein"])
        assertEquals(listOf("Verdeckt senden", "Mit Konfetti senden", "Größer senden", "Mit Nicken senden"), listOf("tinte", "konfetti", "gross", "nicken").map(::effectSend))
        assertEquals("Verdeckte Nachricht", describe(JSONObject().put("text", "geheim").put("effekt", "tinte")))
    }
}
