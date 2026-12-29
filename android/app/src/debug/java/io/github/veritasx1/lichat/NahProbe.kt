package io.github.veritasx1.lichat

import android.Manifest
import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.net.wifi.WifiNetworkSpecifier
import android.net.wifi.p2p.WifiP2pConfig
import android.net.wifi.p2p.WifiP2pManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket

/** Debug only (911f48aa): can phones and computers meet without internet and without a router? One phone opens a Wi-Fi Direct group, the others join it like an ordinary Wi-Fi.
 *  Whatever comes in on port 47800 goes back. No account, nothing of LiChat is sent. Everything is also in the log under „NahProbe“.
 *  Open:  adb shell am start -n <package>/io.github.veritasx1.lichat.NahProbe --es was auf [--es name DIRECT-… --es wort …] [--ei band 0|2|5]
 *  Join:  … --es was bei --es name DIRECT-… --es wort …          End: … --es was zu */
class NahProbe : ComponentActivity() {
    private val lines = mutableStateListOf<String>()
    private val group = mutableStateOf("Keine Gruppe")
    private val main = Handler(Looper.getMainLooper())
    private val p2p by lazy { getSystemService(Context.WIFI_P2P_SERVICE) as WifiP2pManager }
    private val channel by lazy { p2p.initialize(this, mainLooper) { say("Wi-Fi Direct ist weg") } }
    private val net by lazy { getSystemService(ConnectivityManager::class.java) }
    private var server: ServerSocket? = null
    private var joined: ConnectivityManager.NetworkCallback? = null
    private var next: (() -> Unit)? = null
    private val ask = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { got -> if (got.values.all { it }) next?.invoke() else say("Nicht erlaubt: ${got.filterValues { !it }.keys}") }

    private fun say(text: String) { Log.i("NahProbe", text); main.post { lines.add(0, text) } }
    private fun answer(what: String) = object : WifiP2pManager.ActionListener {
        override fun onSuccess() = say("$what: angenommen")
        override fun onFailure(reason: Int) = say("$what: gescheitert, " + when (reason) { WifiP2pManager.P2P_UNSUPPORTED -> "das Gerät kann kein Wi-Fi Direct"; WifiP2pManager.BUSY -> "beschäftigt"; else -> "Fehler $reason" })
    }

    private fun allowed(then: () -> Unit) {
        val needed = if (Build.VERSION.SDK_INT >= 33) arrayOf(Manifest.permission.NEARBY_WIFI_DEVICES) else arrayOf(Manifest.permission.ACCESS_FINE_LOCATION)
        if (needed.all { checkSelfPermission(it) == android.content.pm.PackageManager.PERMISSION_GRANTED }) then() else { next = then; ask.launch(needed) }
    }

    /** What the phone is connected to otherwise. */
    private fun state() {
        val air = android.provider.Settings.Global.getInt(contentResolver, android.provider.Settings.Global.AIRPLANE_MODE_ON, 0) == 1
        val all = @Suppress("DEPRECATION") net.allNetworks.mapNotNull { n -> net.getNetworkCapabilities(n)?.let { c ->
            (if (c.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)) "Mobilfunk" else if (c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) "WLAN" else "anderes") + if (c.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)) " mit Internet" else " ohne Internet" } }
        say("Android ${Build.VERSION.SDK_INT}, Flugmodus ${if (air) "an" else "aus"}, WLAN ${if ((applicationContext.getSystemService(Context.WIFI_SERVICE) as android.net.wifi.WifiManager).isWifiEnabled) "an" else "aus"}, Netze: ${all.ifEmpty { listOf("keine") }}")
    }

    @android.annotation.SuppressLint("MissingPermission")
    private fun open(name: String, word: String, band: Int) {
        state()
        if (Build.VERSION.SDK_INT < 29) return say("Name und Kennwort lassen sich erst ab Android 10 festlegen")
        val config = WifiP2pConfig.Builder().setNetworkName(name).setPassphrase(word).setGroupOperatingBand(when (band) { 2 -> WifiP2pConfig.GROUP_OWNER_BAND_2GHZ; 5 -> WifiP2pConfig.GROUP_OWNER_BAND_5GHZ; else -> WifiP2pConfig.GROUP_OWNER_BAND_AUTO }).build()
        p2p.createGroup(channel, config, answer("Gruppe öffnen"))
        watch(); listen()
    }

    private var before = ""
    @android.annotation.SuppressLint("MissingPermission")
    private fun watch() {
        main.removeCallbacksAndMessages(this)
        p2p.requestGroupInfo(channel) { g ->
            val now = if (g == null) "Keine Gruppe" else "Name ${g.networkName}\nKennwort ${g.passphrase}\n${g.clientList.size} Geräte" + (if (Build.VERSION.SDK_INT >= 29) ", ${g.frequency} MHz" else "") + ", ${g.`interface`}"
            if (now != before) { before = now; say(now.replace('\n', ' ')) }
            group.value = now
        }
        main.postAtTime({ watch() }, this, android.os.SystemClock.uptimeMillis() + 2000)
    }

    private fun listen() {
        if (server != null) return
        val s = ServerSocket().also { it.reuseAddress = true; it.bind(InetSocketAddress(47800)); server = it }
        kotlin.concurrent.thread(isDaemon = true) {
            var open = 0
            while (true) {
                val c = try { s.accept() } catch (_: Exception) { break }
                synchronized(this) { open++ }; val who = c.inetAddress.hostAddress; say("$who verbunden, $open zugleich")
                kotlin.concurrent.thread(isDaemon = true) {
                    var bytes = 0L; val from = System.currentTimeMillis()
                    runCatching { c.use { val b = ByteArray(65536); val i = it.getInputStream(); val o = it.getOutputStream(); while (true) { val n = i.read(b); if (n < 0) break; o.write(b, 0, n); bytes += n } } }
                    synchronized(this) { open-- }; say("$who fertig: ${bytes / 1024} KB hin und zurück in ${System.currentTimeMillis() - from} ms, noch $open")
                }
            }
        }
    }

    private fun join(name: String, word: String) {
        state()
        if (Build.VERSION.SDK_INT < 29) return say("Beitreten aus der App geht erst ab Android 10, sonst in den WLAN-Einstellungen")
        val from = System.currentTimeMillis()
        val request = NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI).removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
            .setNetworkSpecifier(WifiNetworkSpecifier.Builder().setSsid(name).setWpa2Passphrase(word).build()).build()
        joined?.let { runCatching { net.unregisterNetworkCallback(it) } }
        joined = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) { say("Beigetreten nach ${System.currentTimeMillis() - from} ms"); state(); kotlin.concurrent.thread { measure(network) } }
            override fun onUnavailable() = say("Nicht gefunden oder abgelehnt")
            override fun onLost(network: Network) = say("Verbindung verloren")
        }.also { net.requestNetwork(request, it, 60_000) }
    }

    private fun measure(network: Network) {
        try {
            val s = Socket(); network.bindSocket(s); s.tcpNoDelay = true; s.soTimeout = 20_000; s.connect(InetSocketAddress(InetAddress.getByName("192.0.2.1"), 47800), 10_000)
            s.use {
                val i = java.io.DataInputStream(it.getInputStream()); val o = it.getOutputStream(); val one = ByteArray(1)
                val times = (1..50).map { val t = System.nanoTime(); o.write(1); i.readFully(one); (System.nanoTime() - t) / 1e6 }.sorted()
                say("Laufzeit: Mitte ${"%.1f".format(times[25])} ms, höchstens ${"%.1f".format(times.last())} ms")
                val block = ByteArray(65536).also { java.util.Random(1).nextBytes(it) }; val count = 160; val t = System.nanoTime()
                val writer = kotlin.concurrent.thread { runCatching { repeat(count) { o.write(block) } } }
                val back = ByteArray(65536); var right = true; repeat(count) { i.readFully(back); right = right && back.contentEquals(block) }; writer.join()
                say("10 MB hin und zurück in ${"%.1f".format((System.nanoTime() - t) / 1e9)} s, ${if (right) "alles richtig" else "FEHLER in den Daten"}")
            }
        } catch (e: Exception) { say("Kein Austausch: ${e.javaClass.simpleName} ${e.message}") }
    }

    private fun close() {
        runCatching { server?.close() }; server = null
        joined?.let { runCatching { net.unregisterNetworkCallback(it) } }; joined = null
        p2p.removeGroup(channel, answer("Gruppe schließen"))
    }

    private fun act(intent: android.content.Intent) {
        val signs = "abcdefghjkmnpqrstuvwxyz23456789"; val chance = java.security.SecureRandom()
        fun some(n: Int) = (1..n).map { signs[chance.nextInt(signs.length)] }.joinToString("")
        val name = intent.getStringExtra("name") ?: "DIRECT-${some(2)}-LiChat"; val word = intent.getStringExtra("wort") ?: some(16)
        when (intent.getStringExtra("was")) { "auf" -> allowed { open(name, word, intent.getIntExtra("band", 0)) }; "bei" -> allowed { join(name, word) }; "zu" -> close() }
    }

    override fun onNewIntent(intent: android.content.Intent) { super.onNewIntent(intent); act(intent) }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        window.addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        setContent {
            Column(Modifier.fillMaxSize().background(Color.White).safeDrawingPadding().padding(16.dp)) {
                BasicText("Probe: Direktverbindung", style = TextStyle(fontSize = 20.sp))
                SelectionContainer { BasicText(group.value, Modifier.padding(vertical = 12.dp), style = TextStyle(fontSize = 18.sp)) }
                BasicText("Gruppe öffnen", Modifier.clickable { act(android.content.Intent().putExtra("was", "auf")) }.padding(12.dp), style = TextStyle(fontSize = 18.sp, color = Color(0xFF007AFF)))
                BasicText("Schließen", Modifier.clickable { close() }.padding(12.dp), style = TextStyle(fontSize = 18.sp, color = Color(0xFFFF3B30)))
                lines.take(30).forEach { BasicText(it, Modifier.padding(vertical = 2.dp), style = TextStyle(fontSize = 13.sp)) }
            }
        }
        if (state == null) act(intent)
    }

    override fun onDestroy() { super.onDestroy(); if (isFinishing) close(); main.removeCallbacksAndMessages(this) }
}
