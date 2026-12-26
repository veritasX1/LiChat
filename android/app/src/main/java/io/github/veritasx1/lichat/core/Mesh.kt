package io.github.veritasx1.lichat.core

import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanFilter
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.ParcelUuid
import uniffi.lichat_core.Funkgeraet
import uniffi.lichat_core.Funkmeldung
import uniffi.lichat_core.Koppler
import java.io.IOException
import java.net.InetSocketAddress
import java.net.Socket
import java.security.SecureRandom
import java.util.UUID
import java.util.concurrent.Executors
import kotlin.concurrent.thread

/** The way to a radio. ready() once, then got(bytes) for what comes; lost(reason) at most once. All of them from any thread. */
interface Leitung {
    /** Messages need a frame here. */
    val line: Boolean
    fun open(ready: () -> Unit, got: (ByteArray) -> Unit, lost: (String) -> Unit)
    fun write(message: ByteArray)
    fun close()
}

/** LiChat over a Meshtastic radio (321eebee), a carrier of Funk.kt; the protocol is in core/src/mesh.rs, the same steps as in Ubuntu's
 *  mesh.py. An attempt: tried with a simulated radio only. [tell]: what the radio says about a packet of mine. */
class Meshtastic(private val line: Leitung, private val tell: (String) -> Unit) : Traeger {
    override val way get() = "mesh"
    override val searching get() = "Verbindet mit dem Funkgerät …"
    override val ready get() = "Bereit. Auf der anderen Seite braucht es auch ein Meshtastic-Gerät."
    override val rest get() = "Zehn Minuten Ruhe – das Funkgerät ist wieder frei."
    override val tries get() = 3
    override val finds get() = false
    /** A packet takes one to two seconds on the air, and up to three radios pass it on, each after a pause. */
    override fun patience(packets: List<ByteArray>) = 20_000L + 8_000 * packets.size

    private val main = Handler(Looper.getMainLooper())
    private var turn = 0
    private var radio: Funkgeraet? = null

    override fun start(core: Koppler, linked: (ULong?) -> Unit, got: (ByteArray) -> Unit, over: (String) -> Unit) {
        val now = ++turn
        fun here(what: () -> Unit) { main.post { if (now == turn) what() } }
        fun end(reason: String) { stop(); over(reason) }
        val epoch = core.epoche() ?: return over("Für dieses Gespräch fehlt noch der Schlüssel")
        val radio = Funkgeraet(number(), line.line).also { this.radio = it }
        fun alive() { main.postDelayed({ if (now == turn) { line.write(radio.lebt()); alive() } }, ALIVE) }
        line.open(ready = { here { line.write(radio.hallo()); alive() } }, got = { bytes ->
            for (event in radio.gelesen(bytes)) here {
                when (event) {
                    is Funkmeldung.Bereit -> if (event.region) linked(epoch) else end(NO_REGION)
                    is Funkmeldung.Paket -> got(event.daten)
                    is Funkmeldung.Fehler -> tell(when (event.grund) {
                        9u -> "Die Sendezeit für diese Stunde ist aufgebraucht. So schreibt es das Gesetz vor."
                        5u -> "Kein anderes Funkgerät hat es gehört."
                        else -> "Das Funkgerät konnte nicht senden."
                    })
                    is Funkmeldung.Gehoert -> {}
                }
            }
        }, lost = { reason -> here { end(reason) } })
    }

    override fun send(packet: ByteArray) { radio?.senden(packet, number())?.let(line::write) }

    override fun stop() {
        turn++
        radio?.let { runCatching { line.write(it.ende()) } }
        radio = null
        line.close()
    }

    private fun number() = (SecureRandom().nextInt() and Int.MAX_VALUE or 1).toUInt()

    companion object {
        /** The radio drops who has been silent for a quarter of an hour. */
        private const val ALIVE = 240_000L
        const val NO_REGION = "Im Funkgerät ist noch keine Region eingestellt, so darf es nicht senden."
        const val BLUETOOTH = "bluetooth"
        /** [where]: [BLUETOOTH] or an address in the house. */
        fun line(context: Context, where: String): Leitung = if (where == BLUETOOTH) BluetoothLeitung(context) else NetzLeitung(where)
    }
}

/** A radio in the house's network. */
class NetzLeitung(private val where: String) : Leitung {
    override val line get() = true
    @Volatile private var socket: Socket? = null
    private var out = Executors.newSingleThreadExecutor()

    override fun open(ready: () -> Unit, got: (ByteArray) -> Unit, lost: (String) -> Unit) {
        val mine = Socket()
        socket = mine
        out = Executors.newSingleThreadExecutor()
        thread(name = "funkgeraet") {
            var there = false
            try {
                val port = where.substringAfterLast(':', "").toIntOrNull()?.takeIf { where.count { c -> c == ':' } == 1 }
                mine.connect(InetSocketAddress(if (port == null) where else where.substringBeforeLast(':'), port ?: PORT), 8_000)
                there = true
                ready()
                val buffer = ByteArray(4096)
                while (true) {
                    val n = mine.getInputStream().read(buffer)
                    if (n < 0) throw IOException()
                    got(buffer.copyOf(n))
                }
            } catch (_: Exception) {
                lost(if (there) "Die Verbindung zum Funkgerät ist weg" else "Das Funkgerät ist nicht erreichbar")
            } finally { runCatching { mine.close() } }
        }
    }

    override fun write(message: ByteArray) {
        val to = socket ?: return
        runCatching { out.execute { runCatching { to.getOutputStream().write(message) } } }          // the reading thread notices when it is gone
    }

    override fun close() {
        val old = socket ?: return
        socket = null
        runCatching { out.execute { runCatching { old.close() } } }          // after the last word
        out.shutdown()
    }

    private companion object { const val PORT = 4403 }
}

/** A radio by Bluetooth: the paired one if it is there, else the nearest; Android asks for the number on its display. */
@SuppressLint("MissingPermission")          // asked before, see Bluetooth.permissions; taken away meanwhile: SecurityException, caught
@Suppress("DEPRECATION", "OVERRIDE_DEPRECATION")
class BluetoothLeitung(private val context: Context) : Leitung {
    override val line get() = false
    private val main = Handler(Looper.getMainLooper())
    private val adapter = (context.getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager)?.adapter
    private var turn = 0
    private var gatt: BluetoothGatt? = null
    private var scan: ScanCallback? = null
    private val queue = ArrayDeque<ByteArray>()
    private var busy = false
    private var unread = false
    private var closing = false

    override fun open(ready: () -> Unit, got: (ByteArray) -> Unit, lost: (String) -> Unit) {
        val now = ++turn
        closing = false
        fun mine(ms: Long = 0, what: () -> Unit) {
            main.postDelayed({ if (now == turn) try { what() } catch (_: SecurityException) { close(); lost("LiChat darf Bluetooth gerade nicht benutzen.") } }, ms)
        }
        fun end(reason: String) { shut(); lost(reason) }

        val callback = object : BluetoothGattCallback() {
            private var subscribed = false
            private var tries = 0
            private fun ours(g: BluetoothGatt, what: () -> Unit) = mine { if (g === gatt) what() }
            private fun char(g: BluetoothGatt, id: UUID) = g.getService(SERVICE)?.getCharacteristic(id)

            private fun subscribe(g: BluetoothGatt) {
                val char = char(g, NUMBER)
                val notify = char?.getDescriptor(NOTIFY)
                if (notify == null || char(g, FROM) == null || char(g, TO) == null) return end("Dieses Funkgerät versteht LiChat nicht")
                g.setCharacteristicNotification(char, true)
                notify.value = BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
                g.writeDescriptor(notify)
            }

            override fun onConnectionStateChange(g: BluetoothGatt, status: Int, state: Int) = ours(g) {
                if (state == BluetoothProfile.STATE_CONNECTED) { if (!g.requestMtu(512)) g.discoverServices() }
                else end(if (subscribed) "Die Verbindung zum Funkgerät ist weg" else "Das Funkgerät ist nicht erreichbar")
            }
            override fun onMtuChanged(g: BluetoothGatt, mtu: Int, status: Int) = ours(g) { g.discoverServices() }
            override fun onServicesDiscovered(g: BluetoothGatt, status: Int) = ours(g) { subscribe(g) }
            override fun onDescriptorWrite(g: BluetoothGatt, descriptor: BluetoothGattDescriptor, status: Int) = ours(g) {
                when {
                    status == BluetoothGatt.GATT_SUCCESS -> { subscribed = true; ready(); next() }
                    // Not paired yet: Android asks for the number meanwhile.
                    ++tries <= 30 -> { if (g.device.bondState == BluetoothDevice.BOND_NONE) g.device.createBond(); mine(2_000) { if (g === gatt) subscribe(g) } }
                    else -> end("Das Funkgerät wurde nicht gekoppelt")
                }
            }
            /** Only a wake-up: there is something to fetch. */
            override fun onCharacteristicChanged(g: BluetoothGatt, char: BluetoothGattCharacteristic) = ours(g) { unread = true; next() }
            override fun onCharacteristicWrite(g: BluetoothGatt, char: BluetoothGattCharacteristic, status: Int) = ours(g) {
                busy = false
                if (closing && queue.isEmpty()) return@ours shut()
                unread = true; next()
            }
            override fun onCharacteristicRead(g: BluetoothGatt, char: BluetoothGattCharacteristic, status: Int) {
                val value = char.value?.copyOf() ?: ByteArray(0)
                ours(g) {
                    busy = false
                    if (status == BluetoothGatt.GATT_SUCCESS && value.isNotEmpty()) got(value) else unread = false          // empty: all of it
                    next()
                }
            }
        }

        mine {
            val scanner = adapter?.takeIf { it.isEnabled }?.bluetoothLeScanner ?: return@mine end(if (adapter == null) "Dieses Gerät hat kein Bluetooth" else Bluetooth.OFF)
            var best: ScanResult? = null
            fun take(device: BluetoothDevice) {
                scan?.let { runCatching { scanner.stopScan(it) } }
                scan = null
                gatt = device.connectGatt(context, false, callback, BluetoothDevice.TRANSPORT_LE)
            }
            scan = object : ScanCallback() {
                override fun onScanResult(type: Int, result: ScanResult): Unit = mine {
                    if (scan == null) return@mine
                    if (result.device.bondState == BluetoothDevice.BOND_BONDED) take(result.device)
                    else if (result.rssi > (best?.rssi ?: -200)) best = result
                }
                override fun onScanFailed(error: Int) { mine { end("Bluetooth konnte nicht suchen") } }
            }
            scanner.startScan(listOf(ScanFilter.Builder().setServiceUuid(ParcelUuid(SERVICE)).build()),
                ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build(), scan)
            fun look(left: Int): Unit = mine(3_000) {
                if (scan == null) return@mine
                best?.let { take(it.device) } ?: if (left > 0) look(left - 1) else end("Kein Funkgerät in der Nähe gefunden")
            }
            look(6)
        }
    }

    /** One thing at a time: first what is to be said, then what is to be fetched. */
    private fun next() {
        val g = gatt ?: return
        if (busy) return
        val service = g.getService(SERVICE) ?: return
        val message = queue.removeFirstOrNull()
        busy = if (message != null) {
            val char = service.getCharacteristic(TO)
            char.value = message
            char.writeType = BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
            g.writeCharacteristic(char)
        } else unread && g.readCharacteristic(service.getCharacteristic(FROM))
    }

    override fun write(message: ByteArray) { main.post { if (gatt != null && !closing) { queue.addLast(message); runCatching { next() } } } }

    private fun shut() {
        turn++
        runCatching { scan?.let { adapter?.bluetoothLeScanner?.stopScan(it) } }
        runCatching { gatt?.disconnect(); gatt?.close() }
        scan = null; gatt = null; queue.clear(); busy = false; unread = false
    }

    /** After the last word, but not later than in a second. */
    override fun close() {
        val now = turn
        main.post { if (now == turn) { if (gatt == null || !busy && queue.isEmpty()) shut() else { closing = true; main.postDelayed({ if (now == turn) shut() }, 1_000) } } }
    }

    private companion object {
        val SERVICE: UUID = UUID.fromString("6ba1b218-15a8-461f-9fa8-5dcae273eafd")
        val TO: UUID = UUID.fromString("f75c76d2-129e-4dad-a1dd-7866124401e7")
        val FROM: UUID = UUID.fromString("2c55e69e-4993-11ed-b878-0242ac120002")
        val NUMBER: UUID = UUID.fromString("ed9da18c-a800-4f66-a670-aa7547e34453")
        val NOTIFY: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")
    }
}
