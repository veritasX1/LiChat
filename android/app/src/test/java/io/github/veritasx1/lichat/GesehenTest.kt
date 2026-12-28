package io.github.veritasx1.lichat

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** What nobody has looked at is not read (28.12.): in the background and behind the app lock nothing is said to be seen. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class GesehenTest {
    @get:Rule val compose = createComposeRule()
    private val owner = object : LifecycleOwner { val registry = LifecycleRegistry.createUnsafe(this); override val lifecycle: Lifecycle get() = registry }
    @After fun open() { AppLock.locked.value = false }

    @Test
    fun onlyWhatIsOnTheScreen() {
        val version = mutableStateOf(1); val seen = mutableListOf<Int>()
        owner.registry.currentState = Lifecycle.State.RESUMED
        compose.setContent { CompositionLocalProvider(LocalLifecycleOwner provides owner) { WhileLookedAt(version.value) { seen += version.value } } }
        compose.waitForIdle(); assertEquals(listOf(1), seen)
        version.value = 2; compose.waitForIdle(); assertEquals(listOf(1, 2), seen)
        for (away in listOf(Lifecycle.State.STARTED, Lifecycle.State.CREATED)) {          // half covered, then gone
            compose.runOnIdle { owner.registry.currentState = away }
            version.value++; compose.waitForIdle(); assertEquals("$away", listOf(1, 2), seen)
        }
        compose.runOnIdle { owner.registry.currentState = Lifecycle.State.RESUMED }; compose.waitForIdle(); assertEquals("back again", listOf(1, 2, 4), seen)
        compose.runOnIdle { owner.registry.currentState = Lifecycle.State.CREATED; AppLock.locked.value = true; version.value = 5; owner.registry.currentState = Lifecycle.State.RESUMED }
        compose.waitForIdle(); assertEquals("behind the lock", listOf(1, 2, 4), seen)
    }
}
