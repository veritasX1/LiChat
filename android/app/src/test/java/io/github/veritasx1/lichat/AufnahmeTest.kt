package io.github.veritasx1.lichat

import android.os.Looper
import androidx.camera.video.VideoRecordEvent.Finalize
import io.github.veritasx1.lichat.ui.roundWrong
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowSystemClock
import java.io.File
import java.time.Duration
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** The phone's sound service may take ten seconds for a call (a Bluetooth headset that does not answer, Michelle 28.12.): LiChat goes on, and no microphone is left running. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class AufnahmeTest {
    @get:org.junit.Rule val compose = androidx.compose.ui.test.junit4.createComposeRule()

    /** Nobody leaves LiChat, and still it is over: the phone rings, a call begins, another app takes the sound (divided screen). */
    @Test
    fun whoTakesTheSoundEndsIt() {
        val audio = shadowOf(org.robolectric.RuntimeEnvironment.getApplication().getSystemService(android.media.AudioManager::class.java))
        val active = androidx.compose.runtime.mutableStateOf(false); var lost = 0; var denied = 0
        lateinit var view: android.view.View
        compose.setContent { view = androidx.compose.ui.platform.LocalView.current; HoldsTheSound(active.value, onDenied = { denied++ }) { lost++ } }
        compose.waitForIdle(); assertNull("quiet as long as nothing is recorded", audio.lastAudioFocusRequest)
        active.value = true; compose.waitForIdle()
        val asked = audio.lastAudioFocusRequest.audioFocusRequest; assertEquals(0, lost); assertEquals(0, denied); assertTrue(view.keepScreenOn)
        fun says(change: Int) { audio.lastAudioFocusRequest.listener.onAudioFocusChange(change); compose.waitForIdle() }
        says(android.media.AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK); assertEquals("a short notification is no reason", 0, lost)
        says(android.media.AudioManager.AUDIOFOCUS_LOSS_TRANSIENT); assertEquals(1, lost); says(android.media.AudioManager.AUDIOFOCUS_LOSS); assertEquals(2, lost)
        active.value = false; compose.waitForIdle(); assertFalse(view.keepScreenOn); assertSame("given back", asked, audio.lastAbandonedAudioFocusRequest)
        audio.setNextFocusRequestResponse(android.media.AudioManager.AUDIOFOCUS_REQUEST_FAILED); active.value = true; compose.waitForIdle(); assertEquals(1, denied)
    }

    /** The list of the last apps: LiChat rests, but is not stopped. Divided, it goes on. */
    @Test
    fun amongTheLastAppsItEnds() {
        val owner = object : androidx.lifecycle.LifecycleOwner { val own = androidx.lifecycle.LifecycleRegistry(this); override val lifecycle get() = own }
        val activity = org.robolectric.Robolectric.buildActivity(android.app.Activity::class.java).setup().get(); var lost = 0
        fun says(event: androidx.lifecycle.Lifecycle.Event) = compose.runOnIdle { owner.own.handleLifecycleEvent(event) }
        val active = androidx.compose.runtime.mutableStateOf(false)
        compose.setContent { androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalContext provides android.view.ContextThemeWrapper(activity, 0), androidx.compose.ui.platform.LocalLifecycleOwner provides owner) { HoldsTheSound(active.value, onDenied = {}) { lost++ } } }
        says(androidx.lifecycle.Lifecycle.Event.ON_RESUME); says(androidx.lifecycle.Lifecycle.Event.ON_PAUSE); assertEquals("nothing is recorded", 0, lost)
        says(androidx.lifecycle.Lifecycle.Event.ON_RESUME); active.value = true; compose.waitForIdle()
        shadowOf(activity).setInMultiWindowMode(true); says(androidx.lifecycle.Lifecycle.Event.ON_PAUSE); assertEquals("beside another app", 0, lost)
        shadowOf(activity).setInMultiWindowMode(false); says(androidx.lifecycle.Lifecycle.Event.ON_RESUME); says(androidx.lifecycle.Lifecycle.Event.ON_PAUSE); assertEquals(1, lost)
    }

    private class Slow(val opens: CountDownLatch = CountDownLatch(0), val stops: CountDownLatch = CountDownLatch(0), val fails: Boolean = false) : Microphone {
        val said = java.util.concurrent.CopyOnWriteArrayList<String>()
        val begun = CountDownLatch(1); val gone = CountDownLatch(1)
        override fun start(file: File) { assertFalse("never on the main thread", Looper.getMainLooper().isCurrentThread); opens.await(); if (fails) throw IllegalStateException(); file.writeBytes(ByteArray(9)); said += "start"; begun.countDown() }
        override fun pause() { said += "pause" }
        override fun resume() { said += "resume" }
        override fun loudness() = 1000
        override fun stop() { stops.await(); said += "stop" }
        override fun release() { said += "release"; gone.countDown() }
    }
    private val file = File.createTempFile("aufnahme", ".m4a")
    private var got: Pair<Spoken?, String?>? = null
    private fun later(ms: Long) = ShadowSystemClock.advanceBy(Duration.ofMillis(ms))
    private fun until(what: () -> Boolean) { val end = System.nanoTime() + 5_000_000_000; while (!what()) { shadowOf(Looper.getMainLooper()).idle(); assertTrue("kam nicht", System.nanoTime() < end); Thread.sleep(5) } }

    @Test
    fun spokenAndRested() {
        val mic = Slow(); val r = Recording(file, mic) { fail() }
        mic.begun.await(); until { later(100); r.seconds == 2 }; assertFalse(r.waits)
        var rests = false; r.pause { rests = r.rests }; until { rests }
        val at = r.seconds; later(60_000); assertEquals("the clock rests, too", at, r.seconds)
        r.pause { rests = r.rests }; until { !rests }; assertEquals(at, r.seconds)
        r.end { spoken, why -> got = spoken to why }; until { got != null }
        assertNull(got!!.second); assertEquals(9, got!!.first!!.first.size); assertTrue(got!!.first!!.second in 2.0..3.0)
        assertFalse(file.exists()); assertEquals(listOf("start", "pause", "resume", "stop", "release"), mic.said.toList())
    }

    @Test
    fun endedBeforeTheMicrophoneWasThere() {
        for (keep in listOf(true, false)) {
            got = null
            val opens = CountDownLatch(1); val mic = Slow(opens); val r = Recording(file, mic) { fail() }
            Thread.sleep(50); later(5000); assertTrue(r.waits); assertEquals(0, r.seconds)
            r.end(if (keep) { spoken, why -> got = spoken to why } else null)          // returns at once
            later(5000); opens.countDown(); assertTrue(mic.gone.await(5, TimeUnit.SECONDS))
            assertTrue("nothing goes on listening", mic.said.last() == "release"); if ("start" in mic.said) assertTrue("stop" in mic.said)
            if (keep) { until { got != null }; assertEquals(null to Recording.NOT_READY, got) }
            until { !file.exists() }
        }
    }

    @Test
    fun endingTakesLongToo() {
        val stops = CountDownLatch(1); val mic = Slow(stops = stops); val r = Recording(file, mic) { fail() }
        mic.begun.await(); until { later(100); r.seconds == 1 }
        r.end { spoken, why -> got = spoken to why }; later(12_000); assertEquals("not longer than spoken", 1, r.seconds)
        shadowOf(Looper.getMainLooper()).idle(); assertNull(got); stops.countDown(); until { got != null }; assertTrue(got!!.first!!.second < 2.0)
    }

    @Test
    fun noMicrophoneAtAll() {
        var failed = 0
        val r = Recording(file, Slow(fails = true)) { failed++ }
        until { failed == 1 }; r.end(null); until { !file.exists() }; assertEquals(1, failed)
    }

    @Test
    fun aRoundVideoSaysWhatWasWrong() {
        assertEquals("Die Aufnahme war zu kurz.", roundWrong(Finalize.ERROR_NO_VALID_DATA, 300))
        assertTrue(roundWrong(Finalize.ERROR_NO_VALID_DATA, 4000).contains("nicht geklappt")); assertTrue(roundWrong(Finalize.ERROR_ENCODING_FAILED, 300).contains("nicht geklappt"))
        assertTrue(roundWrong(Finalize.ERROR_INSUFFICIENT_STORAGE, 9000).contains("kein Platz"))
    }
}
