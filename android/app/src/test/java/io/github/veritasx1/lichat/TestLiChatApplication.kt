package io.github.veritasx1.lichat

import org.robolectric.Shadows.shadowOf
import org.robolectric.TestLifecycleApplication
import java.lang.reflect.Method

/**
 * Robolectric takes this one in every test because of its name. Between two tests it throws away whatever still waits on
 * the main thread – also Compose's message that a state has changed. Compose sends the next one only after that one came
 * and so never again: from then on no screen test comes to rest, each fails after 60 seconds (88: MarkierenTest changes
 * state without a screen). So what waits is done before a test ends.
 */
class TestLiChatApplication : LiChatApplication(), TestLifecycleApplication {
    override fun beforeTest(method: Method) {}
    override fun prepareTest(test: Any) {}
    override fun afterTest(method: Method) { shadowOf(mainLooper).idle() }
}
