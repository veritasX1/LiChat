package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.completeServer
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File

/** Card bf77cf96: the server field starts empty – completeServer adds the https:// people leave out, the same as
 *  Ubuntu's complete_server, both against docs/server-eingabe-faelle.json. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class ServerInputTest {
    @Test
    fun sameAsUbuntu() {
        val file = listOf(File("../../docs/server-eingabe-faelle.json"), File("../docs/server-eingabe-faelle.json")).first { it.exists() }
        val cases = JSONObject(file.readText()).getJSONArray("faelle")
        for (n in 0 until cases.length()) {
            val case = cases.getJSONObject(n)
            assertEquals(case.getString("ein"), case.getString("aus"), completeServer(case.getString("ein")))
        }
    }

    @Test
    fun noBuiltInServer() {
        val file = listOf(File("src/main/java/io/github/veritasx1/lichat/ui/Screens.kt"), File("app/src/main/java/io/github/veritasx1/lichat/ui/Screens.kt")).first { it.exists() }
        assertFalse(file.readText().contains("mutableStateOf(\"https://exampleserver.lisoftware.de\")"))
    }
}
