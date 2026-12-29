package io.github.veritasx1.lichat

import android.os.Bundle
import android.util.Log
import androidx.activity.ComponentActivity
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import java.io.File
import java.util.Random

/** Debug only (52726d8e): makes the app's own account (only where there is none) and a second one at a test server, which sends it a
 *  file of --ei mb <n> million bytes; then opens it. Says how long it takes and how much of the heap it needs. The app shows the
 *  conversation afterwards. adb reverse tcp:<port> tcp:<port>; adb shell am start -n <package>/io.github.veritasx1.lichat.FileProbe
 *  --es server http://127.0.0.1:<port> --es einladungen <a>,<b> --ei mb 67 */
class FileProbe : ComponentActivity() {
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val server = intent.getStringExtra("server") ?: return finish()
        val invites = intent.getStringExtra("einladungen").orEmpty().split(",")
        val mb = intent.getIntExtra("mb", 67)
        Thread {
            try {
                check(!File(Hub.folder(this), "account.json").exists()) { "Hier gibt es schon ein Konto" }
                val mine = Account.register(Hub.folder(this), server, invites[0], "max", "Max") { KeyVault.Keystore.create(Hub.folder(this)) }
                val other = File(cacheDir, "probe-erika").apply { deleteRecursively() }
                val erika = Account.register(other, server, invites[1], "erika", "Erika") { KeyVault.Plain.create(other) }
                val cid = erika.start(listOf("max"))
                erika.send(cid, "Hallo Max")
                mine.fetch()
                val file = File(cacheDir, "probe.bin")
                val random = Random(1)
                file.outputStream().use { out -> val piece = ByteArray(1_000_000); repeat(mb) { random.nextBytes(piece); out.write(piece) } }
                measured("senden") { erika.sendFile(cid, file, "Karte.apk", "application/vnd.android.package-archive", "datei") }
                val info = mine.fetch().first { it.attachment != null }.attachment!!
                val out = File(cacheDir, "probe-offen/Karte.apk")
                var steps = 0
                measured("öffnen") { mine.openAttachmentTo(info, out) { steps++ } }
                Log.i("FileProbe", "gleich=${file.readBytesEqual(out)} Schritte=$steps")
                File(mine.folder, "anhaenge/" + info.getString("id")).delete()          // the app fetches it anew
                file.delete(); out.delete()
                Log.i("FileProbe", "zu Ende")
            } catch (e: Throwable) { Log.i("FileProbe", "Fehler: $e") }
        }.start()
    }

    private fun measured(what: String, job: () -> Unit) {
        val runtime = Runtime.getRuntime()
        runtime.gc()
        fun used() = (runtime.totalMemory() - runtime.freeMemory()) / 1_000_000
        val before = used()
        var most = before
        var going = true
        val watch = Thread { while (going) { most = maxOf(most, used()); Thread.sleep(5) } }.apply { start() }
        val start = System.nanoTime()
        try { job() } finally { going = false; watch.join() }
        Log.i("FileProbe", "$what: ${(System.nanoTime() - start) / 1_000_000} ms, Heap $before → höchstens $most MB von ${runtime.maxMemory() / 1_000_000}")
    }

    private fun File.readBytesEqual(other: File): Boolean = inputStream().buffered().use { a -> other.inputStream().buffered().use { b ->
        while (true) { val x = a.read(); if (x != b.read()) return false; if (x < 0) return true }
        @Suppress("UNREACHABLE_CODE") false
    } }
}
