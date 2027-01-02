package io.github.veritasx1.lichat

import androidx.compose.runtime.*
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import io.github.veritasx1.lichat.core.*
import io.github.veritasx1.lichat.ui.*
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.file.Files

/** Stickers somebody kept go only after a question; „Abbrechen“ keeps them. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w393dp-h852dp-xxhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class StickerNachfrageTest {
    @get:Rule val compose = createComposeRule()
    private val root: File = Files.createTempDirectory("lichat-sticker-frage").toFile()
    private lateinit var net: FediNet
    private lateinit var erika: Account
    private var version by mutableStateOf(0)

    private fun picture(color: Long) = ByteArrayOutputStream().also { o -> android.graphics.Bitmap.createBitmap(64, 64, android.graphics.Bitmap.Config.ARGB_8888)
        .apply { eraseColor(color.toInt()) }.compress(android.graphics.Bitmap.CompressFormat.PNG, 90, o) }.toByteArray()

    @Before fun start() {
        net = FediNet(root); erika = net.person("erika")
        erika.stickers.addPack(Sticker.parseFiles(listOf("a.png" to picture(0xFF3366CC), "b.png" to picture(0xFFCC3366)), "Testpaket"))
        compose.setContent { StickerDrawer(erika, version, {}, {}, {}, {}, {}, {}, { version++ }) }
    }
    @After fun stop() = net.stop()

    private fun kept() = erika.stickers.index().getJSONArray("pakete").let { l -> (0 until l.length()).sumOf { l.getJSONObject(it).getJSONArray("sticker").length() } }
    private fun hold() { compose.onAllNodesWithContentDescription("aus Testpaket", substring = true).onFirst().performTouchInput { longClick() }; compose.waitForIdle() }

    @Test fun aPackGoesOnlyAfterTheQuestion() {
        compose.onNodeWithContentDescription("Paket Testpaket").performClick()
        hold(); compose.onNodeWithText("Paket entfernen").performClick()
        compose.onNodeWithText("Paket „Testpaket“ entfernen?").assertIsDisplayed(); assertEquals(2, kept())
        compose.onNodeWithText("Abbrechen").performClick(); compose.waitForIdle(); assertEquals(2, kept())
        hold(); compose.onNodeWithText("Paket entfernen").performClick()
        compose.onNodeWithText("Entfernen").performClick(); compose.waitForIdle(); assertEquals(0, kept())
    }

    @Test fun aKeptStickerToo() {
        compose.onNodeWithContentDescription("Paket Testpaket").performClick()
        hold(); compose.onNodeWithText("Entfernen").performClick()
        compose.onNodeWithText("Sticker entfernen?").assertIsDisplayed(); assertEquals(2, kept())
        compose.onNodeWithText("Entfernen").performClick(); compose.waitForIdle(); assertEquals(1, kept())
    }
}
