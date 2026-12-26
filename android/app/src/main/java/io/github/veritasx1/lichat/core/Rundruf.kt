package io.github.veritasx1.lichat.core

import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattServer
import android.bluetooth.BluetoothGattServerCallback
import android.bluetooth.BluetoothGattService
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.le.AdvertiseCallback
import android.bluetooth.le.AdvertiseData
import android.bluetooth.le.AdvertiseSettings
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanFilter
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.ParcelUuid
import android.os.SystemClock
import uniffi.lichat_core.Gerufen
import java.security.SecureRandom
import java.util.UUID
import kotlin.concurrent.thread

/** What carries a call. The same steps as in Ubuntu's rundruf.py; everything on the main thread, nothing after stop(). */
interface RufTraeger {
    val way: String
    val ready: String
    val rest: String
    fun start(core: uniffi.lichat_core.Rundruf, heard: (List<Gerufen>) -> Unit, over: (String) -> Unit, tell: (String) -> Unit)
    /** What to show meanwhile; done(it did not work, or null; else what to say). */
    fun send(packet: ByteArray, done: (String?, String) -> Unit): String
    fun stop()
}

/** „Rundruf“ (9794eef5): a short text to everybody nearby who listens. Not encrypted, no name or account in it (rundruf.rs), nothing
 *  over the network. Open only while its bar is on screen. */
class Ruf(private val account: Account, private val carrier: RufTraeger, private val show: (String) -> Unit, private val news: () -> Unit,
          private val calling: (Boolean) -> Unit, private val over: (String) -> Unit,
          private val later: (Long, () -> Unit) -> Unit = { ms, what -> Handler(Looper.getMainLooper()).postDelayed(what, ms) },
          private val keep: () -> Unit = { thread(name = "rundruf") { account.keepMorse() } }) {
    private var core: uniffi.lichat_core.Rundruf? = null
    private var active = 0
    private var sending = false
    private var coming = false

    fun open() {
        val core = runCatching { uniffi.lichat_core.Rundruf(carrier.way == "ton") }.getOrElse { return over("Das Mikrofon hört schon zu. Versuch es gleich noch einmal.") }
        this.core = core
        sending = false; coming = false
        show(carrier.ready)
        rest()
        carrier.start(core, ::heard, { reason -> close(); over(reason) }, show)
    }

    /** Something is going on: the ten minutes begin anew. */
    fun rest() { val now = ++active; if (core != null) later(REST) { if (core != null && now == active) { close(); over(carrier.rest) } } }

    private fun heard(events: List<Gerufen>) {
        for (event in events) when (event) {
            is Gerufen.Ruf -> {
                rest()
                coming = false
                account.callNote(event.text, false, carrier.way)
                keep()
                news()
                show(if (sending) "Rundruf empfangen, deiner läuft noch …" else "Rundruf empfangen.")
            }
            is Gerufen.Zuviel -> show(FLOOD)
            is Gerufen.Ton -> if (!sending) {
                if (event.an || coming) show(if (event.an) "Ein Ton kommt an …" else carrier.ready)
                coming = event.an
            }
        }
    }

    /** Whether it goes out. */
    fun send(text: String): Boolean {
        val core = core ?: return false
        if (sending) return false
        val packet = core.senden(text, SecureRandom().nextInt().toUInt()) ?: return false
        rest()
        sending = true
        account.callNote(text.trim(), true, carrier.way)
        keep()
        calling(true)
        news()
        show(carrier.send(packet) { error, said -> sending = false; calling(false); show(error ?: said) })
        return true
    }

    fun close() {
        active++
        if (core == null) return
        core = null; sending = false
        carrier.stop()
    }

    companion object {
        private const val REST = 600_000L
        const val FLOOD = "Zu viele Rundrufe auf einmal. Einige werden ausgelassen."
        const val WARNING = "Alle in der Nähe können mitlesen, und niemand kann sicher sagen, wer ruft."
        val BYTES = uniffi.lichat_core.rundrufPlatz().toInt()

        fun problem(text: String): String? = text.trim().toByteArray().size.takeIf { it > BYTES }
            ?.let { "Zu lang: $it von höchstens $BYTES Zeichen (Umlaute und Emojis zählen mehrfach)." }
    }
}

class RufToene(private val level: (Float) -> Unit) : RufTraeger {
    override val way get() = "ton"
    override val ready get() = "Hört zu …"
    override val rest get() = "Zehn Minuten Ruhe – das Mikrofon ist wieder aus."
    private val player = TonPlayer()
    private val ear = TonListener()

    override fun start(core: uniffi.lichat_core.Rundruf, heard: (List<Gerufen>) -> Unit, over: (String) -> Unit, tell: (String) -> Unit) =
        ear.start(core, heard, { over(it ?: "Das Mikrofon ist wieder aus.") }, level)

    override fun send(packet: ByteArray, done: (String?, String) -> Unit): String {
        val sound = uniffi.lichat_core.rundrufKlang(packet) ?: ByteArray(0)
        ear.deaf = true
        player.play(sound, silent = { ear.deaf = false }) { error -> ear.deaf = false; done(error, "Gerufen. Wer in Hörweite auf Empfang ist, liest es.") }
        return "Ruft, etwa ${maxOf(1, (sound.size + 48_000) / 96_000)} s …"
    }

    override fun stop() { player.stop(); ear.stop() }
}

/** By Bluetooth: this phone announces [OPEN] while it listens and, while it calls, a service id with the call's number. Whoever finds a
 *  new number connects and reads the text; computers, which announce nothing, write theirs to [OPEN]. No pairing. */
@SuppressLint("MissingPermission")          // asked before, see Bluetooth.permissions; taken away meanwhile: SecurityException, caught
class RufFunk(private val context: Context) : RufTraeger {
    override val way get() = "funk"
    override val ready get() = "Auf Empfang."
    override val rest get() = "Zehn Minuten Ruhe – Bluetooth ist für LiChat wieder aus."

    private val main = Handler(Looper.getMainLooper())
    private val manager = context.getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager
    private var turn = 0
    private var core: uniffi.lichat_core.Rundruf? = null
    private lateinit var heard: (List<Gerufen>) -> Unit
    private lateinit var over: (String) -> Unit
    private lateinit var tell: (String) -> Unit

    private var server: BluetoothGattServer? = null
    private var advertising: AdvertiseCallback? = null
    private var scanning: ScanCallback? = null
    private var call: ByteArray? = null
    private var callId: UUID? = null
    private var calls = 0
    private val readers = mutableSetOf<String>()
    private val incoming = mutableMapOf<String, java.io.ByteArrayOutputStream>()
    private var gatt: BluetoothGatt? = null
    private val known = mutableSetOf<UUID>()
    private val later = mutableMapOf<String, Long>()

    private fun mine(ms: Long = 0, what: () -> Unit) { val t = turn; main.postDelayed({ if (t == turn) guarded(what) }, ms) }
    private fun guarded(what: () -> Unit) = try { what() } catch (_: SecurityException) { fail("LiChat darf Bluetooth gerade nicht benutzen.") }
    private fun fail(reason: String) { val tell = over; stop(); tell(reason) }

    override fun start(core: uniffi.lichat_core.Rundruf, heard: (List<Gerufen>) -> Unit, over: (String) -> Unit, tell: (String) -> Unit) {
        turn++
        this.core = core; this.heard = heard; this.over = over; this.tell = tell
        mine {
            val adapter = manager?.adapter
            when {
                adapter == null -> fail("Dieses Gerät hat kein Bluetooth")
                !adapter.isEnabled -> fail(Bluetooth.OFF)
                else -> {
                    server = manager?.openGattServer(context, guests)
                    offer(OPEN, BluetoothGattCharacteristic.PROPERTY_WRITE, BluetoothGattCharacteristic.PERMISSION_WRITE)
                    look()
                    every()
                }
            }
        }
    }

    private fun every(): Unit = mine(5_000) { if (manager?.adapter?.isEnabled != true) fail(Bluetooth.OFF) else every() }

    override fun send(packet: ByteArray, done: (String?, String) -> Unit): String {
        val id = UUID(CALL.mostSignificantBits, CALL.leastSignificantBits or (java.nio.ByteBuffer.wrap(packet, 1, 4).int.toLong() and 0xFFFFFFFFL))
        call = packet; callId = id
        readers.clear()
        val now = ++calls
        guarded { offer(id, BluetoothGattCharacteristic.PROPERTY_READ, BluetoothGattCharacteristic.PERMISSION_READ) }          // announced once it is there
        mine(CALL_MS) {
            if (now != calls) return@mine
            call = null; callId = null
            server?.getService(id)?.let { server?.removeService(it) }
            announce()
            done(null, if (readers.isEmpty()) "Kein Gerät in der Nähe hat es gelesen." else "Gerufen. In der Nähe ${count()} gelesen.")
        }
        return "Ruft …"
    }

    private fun count() = readers.size.let { if (it == 1) "hat es ein Gerät" else "haben es $it Geräte" }

    override fun stop() {
        turn++; calls++
        runCatching { quiet() }
        runCatching { scanning?.let { manager?.adapter?.bluetoothLeScanner?.stopScan(it) } }
        runCatching { gatt?.disconnect(); gatt?.close() }
        runCatching { server?.close() }
        scanning = null; gatt = null; server = null; call = null; callId = null; core = null
        incoming.clear(); readers.clear(); known.clear(); later.clear()
    }

    // ---------------------------------------------------------------- being found

    private fun offer(id: UUID, property: Int, permission: Int) {
        val service = BluetoothGattService(id, BluetoothGattService.SERVICE_TYPE_PRIMARY)
        service.addCharacteristic(BluetoothGattCharacteristic(Bluetooth.characteristic(id), property, permission))
        server?.addService(service)
    }

    private fun quiet() { advertising?.let { manager?.adapter?.bluetoothLeAdvertiser?.stopAdvertising(it) }; advertising = null }

    private fun announce() {
        quiet()
        val advertiser = manager?.adapter?.bluetoothLeAdvertiser ?: return          // some can only look
        fun data(id: UUID) = AdvertiseData.Builder().setIncludeDeviceName(false).setIncludeTxPowerLevel(false).addServiceUuid(ParcelUuid(id)).build()
        val callback = object : AdvertiseCallback() {
            override fun onStartFailure(error: Int) = mine { if (advertising === this) tell("Andere finden dieses Handy gerade nicht. Schalte Bluetooth aus und wieder ein.") }
        }
        advertising = callback
        val id = callId
        advertiser.startAdvertising(AdvertiseSettings.Builder().setConnectable(true).setTimeout(0)
            .setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_LOW_LATENCY).setTxPowerLevel(AdvertiseSettings.ADVERTISE_TX_POWER_HIGH).build(),
            data(id ?: OPEN), if (id == null) null else data(OPEN), callback)
    }

    private val guests = object : BluetoothGattServerCallback() {
        override fun onServiceAdded(status: Int, service: BluetoothGattService) = mine { announce() }

        override fun onConnectionStateChange(device: BluetoothDevice, status: Int, state: Int) = mine { if (state != BluetoothProfile.STATE_CONNECTED) incoming.remove(device.address) }

        override fun onCharacteristicReadRequest(device: BluetoothDevice, id: Int, offset: Int, char: BluetoothGattCharacteristic) = mine {
            val packet = call?.takeIf { callId?.let(Bluetooth::characteristic) == char.uuid }
            if (packet == null || offset > packet.size) { server?.sendResponse(device, id, BluetoothGatt.GATT_READ_NOT_PERMITTED, offset, null); return@mine }
            server?.sendResponse(device, id, BluetoothGatt.GATT_SUCCESS, offset, packet.copyOfRange(offset, packet.size))
            if (readers.size < 1000 && readers.add(device.address)) tell("Ruft … Bisher ${count()} gelesen.")
        }

        override fun onCharacteristicWriteRequest(device: BluetoothDevice, id: Int, char: BluetoothGattCharacteristic, prepared: Boolean, answer: Boolean, offset: Int, value: ByteArray?) = mine {
            if (answer) server?.sendResponse(device, id, BluetoothGatt.GATT_SUCCESS, offset, value)
            if (value == null) return@mine
            if (!prepared) return@mine take(value)
            if (incoming.size >= 20 && device.address !in incoming) return@mine
            val whole = incoming.getOrPut(device.address) { java.io.ByteArrayOutputStream() }
            if (whole.size() == offset && offset + value.size <= MOST) whole.write(value)
        }

        override fun onExecuteWrite(device: BluetoothDevice, id: Int, execute: Boolean) = mine {
            server?.sendResponse(device, id, BluetoothGatt.GATT_SUCCESS, 0, null)
            val whole = incoming.remove(device.address)
            if (execute && whole != null) take(whole.toByteArray())
        }
    }

    /** Whether it was a call, and a new one. */
    private fun taken(packet: ByteArray): Boolean {
        val event = core?.nehmen(packet) ?: return false
        heard(listOf(event))
        return event is Gerufen.Ruf
    }

    private fun take(packet: ByteArray) { taken(packet) }

    // ---------------------------------------------------------------- finding

    private fun look() {
        // Up to Android 11 this needs the location, and LiChat does not ask for it: that phone hears only computers.
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return tell("Auf Empfang für Rufe von Rechnern. Handys hören sich ab Android 12.")
        val scanner = manager?.adapter?.bluetoothLeScanner ?: return
        val callback = object : ScanCallback() {
            override fun onScanResult(type: Int, result: ScanResult) = mine { if (scanning === this) seen(result) }
            override fun onScanFailed(error: Int) = mine { if (scanning === this) { scanning = null; mine(6_500) { if (scanning == null) look() } } }
        }
        scanning = callback
        scanner.startScan(listOf(ScanFilter.Builder().setServiceUuid(ParcelUuid(CALL), ParcelUuid(MASK)).build()),
            ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build(), callback)
    }

    private fun seen(result: ScanResult) {
        val device = result.device
        val id = result.scanRecord?.serviceUuids.orEmpty().map { it.uuid }.firstOrNull { isCall(it) && it !in known } ?: return
        if (gatt != null || (later[device.address] ?: 0) > SystemClock.elapsedRealtime()) return
        gatt = device.connectGatt(context, false, reader(id), BluetoothDevice.TRANSPORT_LE)
        val now = gatt ?: return
        mine(10_000) { leave(now, false) }          // a stranger's device gets no longer than that
    }

    private fun leave(g: BluetoothGatt, fine: Boolean) {
        if (g !== gatt) return
        gatt = null
        if (later.size > 500) later.clear()
        if (!fine) later[g.device.address] = SystemClock.elapsedRealtime() + 10_000
        g.disconnect(); g.close()
    }

    @Suppress("DEPRECATION", "OVERRIDE_DEPRECATION")          // the new ones are Android 13 and later only
    private fun reader(id: UUID) = object : BluetoothGattCallback() {
        private fun ours(g: BluetoothGatt, what: () -> Unit) = mine { if (g === gatt) what() }

        override fun onConnectionStateChange(g: BluetoothGatt, status: Int, state: Int) = ours(g) {
            if (state != BluetoothProfile.STATE_CONNECTED || !g.discoverServices()) leave(g, false)
        }
        override fun onServicesDiscovered(g: BluetoothGatt, status: Int) = ours(g) {
            val char = g.getService(id)?.getCharacteristic(Bluetooth.characteristic(id))
            if (char == null || !g.readCharacteristic(char)) leave(g, false)
        }
        override fun onCharacteristicRead(g: BluetoothGatt, char: BluetoothGattCharacteristic, status: Int) {
            val value = char.value?.copyOf()
            ours(g) {
                // known only when it was one: somebody else could hide the real call behind its number
                val read = status == BluetoothGatt.GATT_SUCCESS && value != null && value.size <= MOST && taken(value)
                if (read) known.add(id)
                leave(g, read)
            }
        }
    }

    companion object {
        /** As in rundruf.py; a call: its number in the last eight digits. */
        val CALL: UUID = UUID.fromString("6c696368-6174-4b72-8275-000000000000")
        val OPEN: UUID = UUID.fromString("6c696368-6174-4b72-8276-000000000000")
        private val MASK: UUID = UUID.fromString("ffffffff-ffff-ffff-ffff-ffff00000000")
        private const val CALL_MS = 30_000L
        private const val MOST = 140

        fun isCall(id: UUID) = id.mostSignificantBits == CALL.mostSignificantBits && id.leastSignificantBits and MASK.leastSignificantBits == CALL.leastSignificantBits
    }
}
