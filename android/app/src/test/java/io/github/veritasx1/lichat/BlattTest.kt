package io.github.veritasx1.lichat

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import li.material.LiErscheinen
import li.material.liBlattFlaeche
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.time.Duration

/** Michelle 28.12.: in one session no sheet went away any more, and the one lying there took every touch. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class BlattTest {
    @get:Rule val compose = createComposeRule()

    @Test
    fun aClosedSheetGoesEvenIfItsMotionDoesNotFinish() {
        val open = mutableStateOf(true)
        compose.setContent { LiErscheinen(open.value) { Box(Modifier.liBlattFlaeche().fillMaxSize()) { BasicText("Blatt") } } }
        fun there() = compose.onAllNodesWithText("Blatt").fetchSemanticsNodes().size
        compose.waitForIdle(); assertEquals(1, there())
        compose.mainClock.autoAdvance = false
        open.value = false
        androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
        repeat(3) { compose.mainClock.advanceTimeByFrame() }
        assertEquals("noch unterwegs", 1, there())
        // From here on the motion gets no frames; only the phone's own time goes on.
        shadowOf(android.os.Looper.getMainLooper()).idleFor(Duration.ofSeconds(2))
        androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
        repeat(3) { compose.mainClock.advanceTimeByFrame() }
        assertEquals(0, there())
        // And it comes back as usual.
        compose.mainClock.autoAdvance = true
        open.value = true; compose.waitForIdle(); assertEquals(1, there())
        open.value = false; compose.waitForIdle(); assertEquals(0, there())
    }
}
