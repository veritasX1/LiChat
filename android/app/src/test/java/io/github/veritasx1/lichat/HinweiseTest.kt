package io.github.veritasx1.lichat

import android.content.Context
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import io.github.veritasx1.lichat.core.Hinweise
import io.github.veritasx1.lichat.ui.AnrufFrage
import io.github.veritasx1.lichat.ui.AnrufKuenftig
import io.github.veritasx1.lichat.ui.HinweisKarte
import io.github.veritasx1.lichat.ui.HinweisSeite
import io.github.veritasx1.lichat.ui.LocalPalette
import io.github.veritasx1.lichat.ui.NamenFrage
import io.github.veritasx1.lichat.ui.Palette
import io.github.veritasx1.lichat.ui.UpdateFrage
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** What others see is said before a way is used for the first time (930e680d). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w411dp-h891dp-xhdpi")
class HinweiseTest {
    @get:Rule val compose = createComposeRule()
    private val context get() = ApplicationProvider.getApplicationContext<Context>()
    private fun shot(name: String) { System.getProperty("lichat.shots")?.let { compose.onRoot().captureRoboImage("$it/$name.png") } }

    @Test
    fun one_state_for_each_way() {
        val ask = Hinweise.ask(context, "bluetooth", "Erikas Handy"); assertTrue("„Erikas Handy“" in ask.text); assertFalse(Hinweise.on(context, ask) || Hinweise.off(context, ask))
        Hinweise.set(context, ask, true); assertTrue(Hinweise.on(context, Hinweise.ask(context, "bluetooth", "Erikas Handy"))); assertFalse("another name", Hinweise.on(context, Hinweise.ask(context, "bluetooth", "Telefon")))
        val call = Hinweise.ask(context, "rundruf_bluetooth", "Erikas Handy"); assertFalse("another way", Hinweise.on(context, call)); assertEquals("Ohne Bluetooth", call.no)
        Hinweise.set(context, call, false); assertTrue(Hinweise.off(context, Hinweise.ask(context, "rundruf_bluetooth", "Telefon"))); assertNull(Hinweise.calls(context))
        for (name in listOf(null, "Telefon")) for ((_, rows) in Hinweise.page(context, name)) for (row in rows) assertFalse(row.text, '{' in row.text)
        assertTrue("not on Android", Hinweise.page(context).flatMap { it.second }.none { it.id == "linkvorschau" }); assertTrue("Max Mustermann" in Hinweise.rings(context, "Max Mustermann")); assertFalse('{' in Hinweise.rings(context, null))
    }

    @Test
    fun nothing_is_looked_for_before_the_answer() {
        assertFalse(Settings.updates(context)); assertFalse(Settings.updatesAsked(context)); Settings.setUpdates(context, false); assertTrue(Settings.updatesAsked(context)); assertFalse(Settings.updates(context))
    }

    @Test
    fun cards_and_page() {
        val show = mutableStateOf("karte"); var said = ""; val names = mutableStateOf<Boolean?>(null)
        compose.setContent { CompositionLocalProvider(LocalPalette provides Palette(false)) { val c = LocalContext.current; when (show.value) {
            "karte" -> HinweisKarte(Hinweise.ask(c, "bluetooth", "Erikas Handy"), { said += "nein " }) { said += "ja " }
            "ruf" -> HinweisKarte(Hinweise.ask(c, "rundruf_bluetooth", "Erikas Handy"), {}) {}
            "anruf" -> AnrufFrage(false, {}) {}
            "danach" -> AnrufKuenftig({}) { said += it }
            "namen" -> NamenFrage({}) { said += it }
            "updates" -> UpdateFrage({}) { said += it }
            else -> HinweisSeite(mapOf("updates" to (true to { said += "u$it" })), names.value, { names.value = it }) {} } } }
        shot("hinweis-bluetooth"); compose.onNodeWithText("Abbrechen").performClick(); compose.onNodeWithText("Einschalten").performClick(); assertEquals("nein ja ", said); said = ""
        for (one in listOf("ruf", "anruf", "danach", "namen", "updates", "seite")) { show.value = one; compose.waitForIdle(); shot("hinweis-$one")
            when (one) { "anruf" -> { compose.onNodeWithText("Mehr dazu").performClick(); compose.waitForIdle(); shot("hinweis-anruf-mehr") }; "danach" -> compose.onNodeWithText("Direkt").performClick()
                "namen" -> compose.onNodeWithText("Ohne Dateinamen").performClick(); "updates" -> compose.onNodeWithText("Nicht suchen").performClick() } }
        assertEquals("direktfalsefalse", said)
        fun tap(text: String) { compose.onNodeWithText(text).performScrollTo().performClick(); compose.waitForIdle() }
        tap("Meshtastic im Gespräch"); assertTrue(Hinweise.on(context, Hinweise.ask(context, "meshtastic"))); tap("Meshtastic im Gespräch"); assertFalse(Hinweise.on(context, Hinweise.ask(context, "meshtastic")))
        tap("Aus"); assertEquals("aus", Hinweise.calls(context)); shot("hinweis-seite2"); tap("Suche nach Updates"); assertTrue(said.endsWith("ufalse")); tap("Ohne Dateinamen"); assertEquals(false, names.value); shot("hinweis-seite3"); tap("Links"); shot("hinweis-seite4")
    }
}
