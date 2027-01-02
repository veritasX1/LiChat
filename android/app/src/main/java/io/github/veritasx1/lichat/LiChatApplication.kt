package io.github.veritasx1.lichat

import android.app.Application
import android.content.Context
import io.github.veritasx1.lichat.core.PLAIN
import java.io.File

/** The process starts here, before the service, a receiver or the screens – so nothing is being sent yet. */
open class LiChatApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        // Card 644ee980: without a name of our own Android sends the phone's model and version with every request.
        System.setProperty("http.agent", "LiChat")
        if (io.github.veritasx1.lichat.core.accountGone(Hub.folder(this))) getSystemService(android.app.ActivityManager::class.java).clearApplicationUserData()          // 0dfe02d9
        sweepPlain(this)
        runCatching { AnrufDienst.quiet(this) }
        io.github.veritasx1.lichat.ui.Font.files = assets
        io.github.veritasx1.lichat.core.Vanishing.wentAway = { io.github.veritasx1.lichat.ui.FullImages.cache.remove(it); Klartext.gone(this, it) }
        // A large attachment on its way: the processor stays awake with the screen off – each for two hours at most.
        val power = getSystemService(android.os.PowerManager::class.java)
        io.github.veritasx1.lichat.core.Awake.hold = {
            val lock = power?.newWakeLock(android.os.PowerManager.PARTIAL_WAKE_LOCK, "LiChat:Anhang")?.apply { setReferenceCounted(false); acquire(2 * 3600_000L) };
            { runCatching { lock?.release() } }
        }
        if (BuildConfig.UPDATE_QUELLE.isNotEmpty()) li.aktualisierung.LiUpdate.apply {
            einrichten(this@LiChatApplication, BuildConfig.UPDATE_QUELLE, Notifications.appName(this@LiChatApplication), R.drawable.ic_stat_lichat,
                android.content.Intent(this@LiChatApplication, MainActivity::class.java), sichtbar = { Hub.visible },
                belegt = { Hub.busy || Telefon.busy || Hub.account?.uploads?.isNotEmpty() == true }, vorher = { Settings.keepPlace(this@LiChatApplication, Hub.openChat) },
                vorschau = { Settings.previews(this@LiChatApplication) })
            val main = android.os.Handler(android.os.Looper.getMainLooper())
            beobachter = { main.post { io.github.veritasx1.lichat.ui.UpdateStand.now = zustand } }
        }
    }

    companion object {
        /** What a killed process left behind unencrypted (52726d8e, Michelle): copies for sending, cleaning, forwarding, half
         *  opened files. Not „geoeffnet“ itself: another app may still be showing it, MainActivity clears it. */
        fun sweepPlain(context: Context) {
            val account = Hub.folder(context)
            val cache = context.cacheDir
            File(account, PLAIN).deleteRecursively()
            ClipMaker.sweep(context)
            File(cache, "geoeffnet").walkBottomUp().filter { it.isFile && it.name.endsWith(".tmp") }.forEach { it.delete() }
            // the system camera may be open right now and hand its photo to this new process
            File(cache, "kamera/foto.jpg").let { if (it.lastModified() < System.currentTimeMillis() - 3600_000) it.delete() }
            // where versions up to 1.0.55 kept them, and halves of sealed attachments
            cache.listFiles { f -> f.name.startsWith("senden-") || f.name.startsWith("bereinigen-") || f.name in setOf("video-vorschau", "aufnahme.m4a") }
                ?.forEach { it.deleteRecursively() }
            io.github.veritasx1.lichat.core.Large.tidy(File(account, "anhaenge"))
            File(account, "anhaenge").listFiles { f -> f.name.startsWith("weiter-") || f.name.endsWith(".tmp") }?.forEach { it.delete() }
        }
    }
}
