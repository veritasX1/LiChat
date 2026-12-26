package io.github.veritasx1.lichat.core

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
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
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.ParcelUuid
import uniffi.lichat_core.Koppler
import java.nio.ByteBuffer
import java.util.UUID

/** The Bluetooth carrier of Funk.kt. The phone announces itself and looks for the other one at the same time; a computer only
 *  looks (bluetooth.py). What is announced is a service id out of the conversation's key, another one every quarter of an hour,
 *  no name – and Android changes the address it is sent from by itself. The service has one characteristic, id = service id
 *  with the last bit turned: written to it, notified by it. No pairing: the packets are encrypted and signed off in the core,
 *  the radio link counts for nothing. */
@SuppressLint("MissingPermission")          // asked before, see [permissions]; taken away meanwhile: SecurityException, caught
class Bluetooth(private val context: Context) : Traeger {
    private val main = Handler(Looper.getMainLooper())
    private val manager = context.getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager
    private var turn = 0
    private var core: Koppler? = null
    private lateinit var linked: (ULong?) -> Unit
    private lateinit var got: (ByteArray) -> Unit
    private lateinit var over: (String) -> Unit

    private var slot = 0L
    private var here = emptyList<Pair<ULong, UUID>>()           // what this phone announces, newest epoch first
    private var server: BluetoothGattServer? = null
    private var advertising: AdvertiseCallback? = null
    private var showing = 0
    private var scanning: ScanCallback? = null
    private var guest: BluetoothDevice? = null                  // who found this phone, and where it listens
    private var guestChar: BluetoothGattCharacteristic? = null
    private var guestMtu = mutableMapOf<String, Int>()
    private var long = java.io.ByteArrayOutputStream()
    private var gatt: BluetoothGatt? = null                     // whom this phone found
    private var gattChar: BluetoothGattCharacteristic? = null
    private val queue = ArrayDeque<ByteArray>()
    private var writing = false

    private fun mine(what: () -> Unit) { val t = turn; main.post { if (t == turn) guarded(what) } }
    private fun in_(ms: Long, what: () -> Unit) { val t = turn; main.postDelayed({ if (t == turn) guarded(what) }, ms) }
    private fun guarded(what: () -> Unit) = try { what() } catch (_: SecurityException) { fail("LiChat darf Bluetooth gerade nicht benutzen.") }

    override fun start(core: Koppler, linked: (ULong?) -> Unit, got: (ByteArray) -> Unit, over: (String) -> Unit) {
        turn++
        this.core = core; this.linked = linked; this.got = got; this.over = over
        mine {
            val adapter = manager?.adapter
            when {
                adapter == null -> fail("Dieses Gerät hat kein Bluetooth")
                !adapter.isEnabled -> fail(OFF)                     // switching it on is for the person to do
                else -> { announce(); look(); every() }
            }
        }
    }

    override fun stop() {
        turn++
        runCatching { quiet() }
        runCatching { lookNoMore() }
        runCatching { gatt?.disconnect(); gatt?.close() }
        runCatching { guest?.let { server?.cancelConnection(it) } }          // close() alone leaves the other side connected
        runCatching { server?.close() }
        gatt = null; gattChar = null; server = null; guest = null; guestChar = null; core = null
        queue.clear(); writing = false; guestMtu.clear()
    }

    private fun fail(reason: String) { val tell = over; stop(); tell(reason) }

    private fun meetings(slot: Long) = core?.treffpunkt(slot.toULong()).orEmpty().map { it.epoch to uuid(it.id) }

    /** Every five seconds: Bluetooth still on, the ids of the next quarter, the next of the older epochs. */
    private fun every(): Unit = in_(5_000) {
        if (manager?.adapter?.isEnabled != true) return@in_ fail(OFF)
        if (guest == null && gatt == null) {
            if (slot != now()) { quiet(); server?.close(); server = null; lookNoMore(); announce(); look() }
            else if (here.size > 2) { showing++; quiet(); advertise() }
        }
        every()
    }

    // ---------------------------------------------------------------- being found

    private fun announce() {
        slot = now()
        here = meetings(slot)
        showing = 0
        val opened = manager?.openGattServer(context, guests) ?: return
        server = opened
        addService(0)
    }

    /** One after the other: the next only after onServiceAdded. */
    private fun addService(i: Int) {
        val id = here.getOrNull(i)?.second ?: return advertise()
        val service = BluetoothGattService(id, BluetoothGattService.SERVICE_TYPE_PRIMARY)
        service.addCharacteristic(BluetoothGattCharacteristic(characteristic(id),
            BluetoothGattCharacteristic.PROPERTY_WRITE or BluetoothGattCharacteristic.PROPERTY_NOTIFY, BluetoothGattCharacteristic.PERMISSION_WRITE).apply {
            addDescriptor(BluetoothGattDescriptor(NOTIFY, BluetoothGattDescriptor.PERMISSION_READ or BluetoothGattDescriptor.PERMISSION_WRITE))
        })
        server?.addService(service)
    }

    private fun advertise() {
        val advertiser = manager?.adapter?.bluetoothLeAdvertiser ?: return          // some can only look
        val pairs = here.chunked(2).ifEmpty { return }
        val ids = pairs[showing % pairs.size]
        fun data(id: UUID) = AdvertiseData.Builder().setIncludeDeviceName(false).setIncludeTxPowerLevel(false).addServiceUuid(ParcelUuid(id)).build()
        val callback = object : AdvertiseCallback() {}
        advertising = callback
        advertiser.startAdvertising(AdvertiseSettings.Builder().setConnectable(true).setTimeout(0)
            .setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_LOW_LATENCY).setTxPowerLevel(AdvertiseSettings.ADVERTISE_TX_POWER_HIGH).build(),
            data(ids[0].second), ids.getOrNull(1)?.let { data(it.second) }, callback)
    }

    private fun quiet() { advertising?.let { manager?.adapter?.bluetoothLeAdvertiser?.stopAdvertising(it) }; advertising = null }

    private val guests = object : BluetoothGattServerCallback() {
        override fun onServiceAdded(status: Int, service: BluetoothGattService) = mine { addService(here.indexOfFirst { it.second == service.uuid } + 1) }

        override fun onConnectionStateChange(device: BluetoothDevice, status: Int, state: Int) = mine {
            if (state != BluetoothProfile.STATE_CONNECTED) { guestMtu.remove(device.address); if (device == guest) { guest = null; guestChar = null; gone() } }
        }

        override fun onMtuChanged(device: BluetoothDevice, mtu: Int) = mine { guestMtu[device.address] = mtu }

        override fun onDescriptorReadRequest(device: BluetoothDevice, id: Int, offset: Int, descriptor: BluetoothGattDescriptor) = mine {
            val on = device == guest && descriptor.characteristic == guestChar
            server?.sendResponse(device, id, BluetoothGatt.GATT_SUCCESS, 0, if (on) BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE else BluetoothGattDescriptor.DISABLE_NOTIFICATION_VALUE)
        }

        override fun onDescriptorWriteRequest(device: BluetoothDevice, id: Int, descriptor: BluetoothGattDescriptor, prepared: Boolean, answer: Boolean, offset: Int, value: ByteArray?) = mine {
            if (answer) server?.sendResponse(device, id, BluetoothGatt.GATT_SUCCESS, 0, null)
            val epoch = here.firstOrNull { characteristic(it.second) == descriptor.characteristic.uuid }?.first
            if (epoch != null && value?.firstOrNull() == 1.toByte() && guest == null) {
                guest = device; guestChar = descriptor.characteristic
                server?.connect(device, false)              // a link the other side made: only so this one may end it
                found()
                if (gattChar == null) linked(epoch)
            }
        }

        override fun onCharacteristicWriteRequest(device: BluetoothDevice, id: Int, char: BluetoothGattCharacteristic, prepared: Boolean, answer: Boolean, offset: Int, value: ByteArray?) = mine {
            if (answer) server?.sendResponse(device, id, BluetoothGatt.GATT_SUCCESS, offset, value)
            if (device != guest || value == null) return@mine
            if (!prepared) got(value) else if (long.size() == offset && long.size() + value.size <= MOST) long.write(value)
        }

        override fun onExecuteWrite(device: BluetoothDevice, id: Int, execute: Boolean) = mine {
            server?.sendResponse(device, id, BluetoothGatt.GATT_SUCCESS, 0, null)
            if (device == guest) { val whole = long.toByteArray(); long.reset(); if (execute && whole.isNotEmpty()) got(whole) }
        }

        override fun onNotificationSent(device: BluetoothDevice, status: Int) = mine { writing = false; write() }
    }

    // ---------------------------------------------------------------- finding

    private fun look() {
        // Up to Android 11 this needs the location. LiChat does not ask for it – that phone is only found by others.
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return
        val scanner = manager?.adapter?.bluetoothLeScanner ?: return
        val filters = listOf(slot - 1, slot, slot + 1).flatMap(::meetings).map { ScanFilter.Builder().setServiceUuid(ParcelUuid(it.second)).build() }
        val callback = object : ScanCallback() {
            override fun onScanResult(type: Int, result: ScanResult) = mine {
                if (scanning === this && gatt == null && guest == null) connect(result.device)
            }
            override fun onScanFailed(error: Int) = mine { if (scanning === this) { scanning = null; in_(AGAIN) { if (scanning == null && gatt == null) look() } } }
        }
        scanning = callback
        scanner.startScan(filters, ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build(), callback)
    }

    private fun lookNoMore() { val callback = scanning; scanning = null; callback?.let { manager?.adapter?.bluetoothLeScanner?.stopScan(it) } }

    private fun connect(device: BluetoothDevice) {
        lookNoMore()
        val made = device.connectGatt(context, false, host, BluetoothDevice.TRANSPORT_LE) ?: return gone()
        gatt = made
        in_(12_000) { if (gatt === made && gattChar == null) leave() }
    }

    private fun leave() {
        val was = gatt ?: return
        gatt = null; gattChar = null
        was.disconnect(); was.close()
        gone()
    }

    @Suppress("DEPRECATION", "OVERRIDE_DEPRECATION")          // the new ones are Android 13 and later only
    private val host = object : BluetoothGattCallback() {
        private fun ours(g: BluetoothGatt, what: () -> Unit) = mine { if (g === gatt) what() }

        override fun onConnectionStateChange(g: BluetoothGatt, status: Int, state: Int) = ours(g) {
            if (state == BluetoothProfile.STATE_CONNECTED) { if (!g.requestMtu(MOST + 7)) leave() } else leave()
        }

        /** „Fertig“ over there, or its app is gone (called from Android 12 on). */
        override fun onServiceChanged(g: BluetoothGatt) = ours(g) { if (gattChar != null) leave() }

        override fun onMtuChanged(g: BluetoothGatt, mtu: Int, status: Int) = ours(g) { if (!g.discoverServices()) leave() }

        override fun onServicesDiscovered(g: BluetoothGatt, status: Int) = ours(g) {
            val known = listOf(slot - 1, slot, slot + 1).flatMap(::meetings)
            val best = known.filter { g.getService(it.second)?.getCharacteristic(characteristic(it.second)) != null }.maxByOrNull { it.first } ?: return@ours leave()
            val char = g.getService(best.second).getCharacteristic(characteristic(best.second))
            val notify = char.getDescriptor(NOTIFY)
            if (notify == null || !g.setCharacteristicNotification(char, true)) return@ours leave()
            notify.value = BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
            if (!g.writeDescriptor(notify)) leave()
        }

        override fun onDescriptorWrite(g: BluetoothGatt, descriptor: BluetoothGattDescriptor, status: Int) = ours(g) {
            if (status != BluetoothGatt.GATT_SUCCESS) return@ours leave()
            val id = descriptor.characteristic.uuid
            gattChar = descriptor.characteristic
            found()
            if (guest == null) linked(listOf(slot - 1, slot, slot + 1).flatMap(::meetings).first { characteristic(it.second) == id }.first)
        }

        override fun onCharacteristicChanged(g: BluetoothGatt, char: BluetoothGattCharacteristic) { val value = char.value?.copyOf() ?: return; ours(g) { got(value) } }

        override fun onCharacteristicWrite(g: BluetoothGatt, char: BluetoothGattCharacteristic, status: Int) = ours(g) {
            writing = false
            if (status == BluetoothGatt.GATT_SUCCESS) write() else leave()
        }
    }

    // ---------------------------------------------------------------- both ways

    private fun found() { lookNoMore(); quiet() }

    /** One of the two is gone. Both had found each other: the other link goes on. */
    private fun gone() {
        writing = false
        if (guest != null || gattChar != null) return write()
        queue.clear()
        linked(null)
        in_(AGAIN) { if (guest == null && gatt == null && scanning == null) look() }
        if (advertising == null) advertise()
    }

    override fun again() = guarded {
        val device = guest
        if (gatt != null) leave()
        else if (device != null) { server?.cancelConnection(device); guest = null; guestChar = null; gone() }
    }

    override fun send(packet: ByteArray) { queue.addLast(packet); guarded(::write) }

    @Suppress("DEPRECATION")
    private fun write() {
        if (writing || queue.isEmpty()) return
        val out = gatt
        val outChar = gattChar
        val device = guest
        val inChar = guestChar
        if (out != null && outChar != null) {
            outChar.value = queue.removeFirst()
            outChar.writeType = BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
            writing = out.writeCharacteristic(outChar)
            if (!writing) leave()
        } else if (device != null && inChar != null) {
            if ((guestMtu[device.address] ?: 23) - 3 < queue.first().size) { server?.cancelConnection(device); return }     // it would be cut off
            val packet = queue.removeFirst()
            writing = if (Build.VERSION.SDK_INT >= 33) server?.notifyCharacteristicChanged(device, inChar, false, packet) == BluetoothGatt.GATT_SUCCESS
                else { inChar.value = packet; server?.notifyCharacteristicChanged(device, inChar, false) == true }
        }
    }

    companion object {
        const val OFF = "Bluetooth ist ausgeschaltet. Schalte es ein und versuch es noch einmal."
        private const val MOST = 180                 // a packet is at most 140
        private const val AGAIN = 6_500L             // Android allows five scans in half a minute
        private val NOTIFY: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")

        fun now() = System.currentTimeMillis() / 900_000
        fun uuid(id: ByteArray): UUID = ByteBuffer.wrap(id).let { UUID(it.long, it.long) }
        fun characteristic(service: UUID) = UUID(service.mostSignificantBits, service.leastSignificantBits xor 1)

        /** What Android asks the person for; nothing up to Android 11. */
        val permissions: List<String> = if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) emptyList()
            else listOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT, Manifest.permission.BLUETOOTH_ADVERTISE)

        fun allowed(context: Context) = permissions.all { context.checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED }
        fun there(context: Context) = context.packageManager.hasSystemFeature(PackageManager.FEATURE_BLUETOOTH_LE)
    }
}
