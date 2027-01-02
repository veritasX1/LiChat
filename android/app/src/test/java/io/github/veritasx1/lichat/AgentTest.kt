package io.github.veritasx1.lichat

import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Card 644ee980: requests that set no name of their own carry only the app's – never the phone's model. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class AgentTest {
    @Test fun onlyTheName() { assertEquals("LiChat", System.getProperty("http.agent")) }
}
