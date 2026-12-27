package io.github.veritasx1.lichat

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.File

/** 52726d8e: a process killed while sending, forwarding or opening leaves unencrypted copies – the next one starts without them. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class PlainLeftTest {
    @Test
    fun goneWhenTheProcessStarts() {
        val app = RuntimeEnvironment.getApplication()
        assertTrue("im Manifest eingetragen", app is LiChatApplication)
        val account = Hub.folder(app)
        fun put(folder: File, name: String) = File(folder, name).apply { parentFile!!.mkdirs(); writeText("offen") }
        val left = listOf("klartext/senden-1/ein", "klartext/senden-1/aus.mp4", "klartext/weiter-2", "klartext/weiter-2.tmp", "klartext/aufnahme.m4a",
            "anhaenge/weiter-3", "anhaenge/weiter-3.tmp", "anhaenge/abc.tmp").map { put(account, it) } +
            listOf("senden-4/ein", "bereinigen-ein.mp4", "bereinigen-aus.m4a", "video-vorschau", "aufnahme.m4a", "status-clip/film.mp4",
                "geoeffnet/Karte.apk.tmp", "geoeffnet/x/Karte.apk.tmp").map { put(app.cacheDir, it) } +
            put(app.cacheDir, "kamera/foto.jpg").apply { setLastModified(System.currentTimeMillis() - 7200_000) }
        val stays = listOf(put(account, "anhaenge/abc"), put(account, "account.json"), put(app.cacheDir, "geoeffnet/Plan.pdf"))
        app.onCreate()
        assertEquals(emptyList<File>(), left.filter { it.exists() })
        assertTrue(stays.all { it.exists() })
        // the camera is open right now: its photo is still wanted
        val photo = put(app.cacheDir, "kamera/foto.jpg")
        app.onCreate()
        assertTrue(photo.exists())
        stays.forEach { it.delete() }; photo.delete()
    }
}
