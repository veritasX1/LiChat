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
import uniffi.lichat_core.Gesehen
import java.security.SecureRandom
import java.util.UUID
import kotlin.concurrent.thread

/** What carries calls, by one or more [ways]. The same steps as in Ubuntu's rundruf.py; everything on the main thread, nothing after stop(). */
interface RufTraeger {
    /** ton, morseton, funk, mesh */
    val ways: List<String>
    /** After it was lost: whether it is worth another try. */
    fun back(): Boolean = false
    fun start(core: uniffi.lichat_core.Rundruf, heard: (String, List<Gerufen>) -> Unit, morse: (List<Gesehen>) -> Unit, over: (String) -> Unit, tell: (String) -> Unit)
    /** done(it did not work, or null; else what to say). */
    fun send(way: String, text: String, packet: ByteArray, done: (String?, String) -> Unit)
    /** „Abbrechen“: what goes out ends, listening goes on. */
    fun cancel()
    fun stop()
}

/** „Rundruf“ (9794eef5, a3c94ea7): a room everybody nearby can call into, by whatever way. It listens to all [carriers] at once; one that
 *  is missing does not stop the others. Not encrypted, no name or account in it (rundruf.rs), nothing over the network. Open only while its
 *  bar is on screen. [without]: name of what is missing → why; [calling]: a call of mine is under way. */
class Ruf(private val account: Account, private val carriers: List<RufTraeger>, private val show: (String) -> Unit, private val news: () -> Unit,
          private val calling: (Boolean) -> Unit, private val over: (String) -> Unit, private val without: (Map<String, String>) -> Unit = {},
          private val later: (Long, () -> Unit) -> Unit = { ms, what -> Handler(Looper.getMainLooper()).postDelayed(what, ms) },
          private val keep: () -> Unit = { thread(name = "rundruf") { account.keepMorse() } }) {
    private var core: uniffi.lichat_core.Rundruf? = null
    private var active = 0
    private var turn = 0                                       // one more with every call of mine, and when it is over
    private var mine: String? = null
    private var coming = false
    private val gone = linkedMapOf<RufTraeger, String>()
    private lateinit var page: Mitschrift

    private val there get() = carriers.filter { it !in gone }
    /** By which ways a call can go out now. */
    val ways get() = there.flatMap { it.ways }
    private val ready get() = "Hört auf " + listing(ways.map(::name)) + "."

    /** [missing]: known before, name → why. */
    fun open(missing: Map<String, String> = emptyMap()) {
        coming = false; mine = null; gone.clear(); active++; turn++
        this.missing = missing
        val sound = carriers.any { "ton" in it.ways }
        val core = runCatching { uniffi.lichat_core.Rundruf(sound) }.getOrElse {
            carriers.filter { "ton" in it.ways }.forEach { gone[it] = "Das Mikrofon hört schon zu." }
            uniffi.lichat_core.Rundruf(false)
        }
        core.kennt(read[account].orEmpty())
        this.core = core
        page = Mitschrift({ text, mid -> account.callNote(text, false, "morseton", mid) }, keep, news, "", "Morsezeichen erkannt, liest …")
        rest()
        there.forEach { begin(it, core) }
        if (this.core === core) { if (there.isEmpty()) return end(); tellMissing(); show(ready) }
    }

    private var missing = emptyMap<String, String>()
    private fun tellMissing() = without(missing + gone.entries.associate { (c, why) -> listing(c.ways.map(::name)) to why })

    private fun begin(carrier: RufTraeger, core: uniffi.lichat_core.Rundruf) = carrier.start(core, ::heard, ::morse,
        over = { reason -> if (this.core === core) lost(carrier, reason, core) }, tell = { if (this.core === core && ticking == 0) show(it) })

    private fun lost(carrier: RufTraeger, reason: String, core: uniffi.lichat_core.Rundruf) {
        carrier.stop()
        gone[carrier] = reason
        waiting.keys.filter { it in carrier.ways }.forEach { waiting.remove(it)?.invoke(reason, "") }
        if (there.isEmpty()) return end()
        tellMissing()
        if (mine == null) show(ready)
        again(carrier, core)
    }

    private fun again(carrier: RufTraeger, core: uniffi.lichat_core.Rundruf): Unit = later(AGAIN) {
        if (this.core !== core || carrier !in gone) return@later
        if (!carrier.back()) return@later again(carrier, core)
        gone.remove(carrier)
        begin(carrier, core)
        tellMissing()
        if (carrier !in gone && mine == null) show(ready)
    }

    private fun end() { val why = (gone.values + missing.values).firstOrNull() ?: "Zurzeit geht hier kein Weg."; close(); over(why) }

    /** Something is going on: the ten minutes begin anew. */
    fun rest() { val now = ++active; if (core != null) later(REST) { if (core != null && now == active) { close(); over("Zehn Minuten war es still. LiChat hört nicht mehr zu.") } } }

    private fun heard(way: String, events: List<Gerufen>) {
        if (core == null) return
        for (event in events) when (event) {
            is Gerufen.Ruf -> {
                rest()
                coming = false
                account.callNote(event.text, false, way)
                keep()
                news()
                show(if (mine != null) "Rundruf empfangen, deiner läuft noch …" else "Rundruf empfangen.")
            }
            is Gerufen.Zuviel -> show(FLOOD)
            is Gerufen.Ton -> if (mine == null) {
                if (event.an || coming) show(if (event.an) "Ein Ton kommt an …" else ready)
                coming = event.an
            }
        }
    }

    private fun morse(events: List<Gesehen>) {
        if (core == null) return
        for (event in events) {
            val said = page.seen(event) ?: continue
            if (mine == null && !coming) show(said.ifEmpty { ready })
        }
        if (page.worthy) rest()          // noise does not keep the microphone open
    }

    // ---------------------------------------------------------------- calling

    /** The ways of the call under way that are not through yet. */
    private val waiting = linkedMapOf<String, (String?, String) -> Unit>()
    private var ticking = 0

    /** Whether it goes out. By [ways], sounds one after the other and the radio meanwhile. */
    fun send(text: String, ways: List<String>): Boolean {
        val core = core ?: return false
        val said = text.trim()
        val chosen = ORDER.filter { it in ways && it in this.ways && problem(said, it) == null }
        if (mine != null || chosen.isEmpty()) return false
        val packet = core.senden(said, SecureRandom().nextInt().toUInt()) ?: if (chosen.all { it == "morseton" }) ByteArray(0) else return false
        rest()
        page.done(); coming = false
        val now = ++turn
        mine = account.callNote(said, true, if (ways.size > 1) "alle" else chosen[0])
        keep()
        calling(true)
        news()
        val results = linkedMapOf<String, Pair<String?, String>>()
        val sounds = ArrayDeque(chosen.filter { it in SOUNDS })
        fun through(way: String) {
            if (results.size < chosen.size) { if (ticking == 0 && way in SOUNDS) show("Ruft noch per ${listing(chosen.filter { it !in results }.map(::name))} …"); return }
            mine = null
            turn++
            calling(false)
            val failed = results.filterValues { it.first != null }
            show(if (chosen.size == 1) results.values.first().let { it.first ?: it.second }
                else if (failed.size == chosen.size) failed.values.first().first!!
                else (listOf("Gerufen.") + results.values.filter { it.first == null }.mapNotNull { it.second.removePrefix("Gerufen.").trim().ifEmpty { null } } +
                    failed.map { (w, r) -> "Nicht mit ${name(w)}: ${r.first}" }).joinToString(" "))
        }
        fun go(way: String, then: () -> Unit = {}) {
            val what: (String?, String) -> Unit = { error, words -> if (now == turn && way !in results) { waiting.remove(way); results[way] = error to words; then(); through(way) } }
            waiting[way] = what
            val carrier = there.firstOrNull { way in it.ways } ?: return what("ist nicht mehr da", "")
            carrier.send(way, said, packet, what)
        }
        fun next() {
            val way = sounds.removeFirstOrNull() ?: run { ticking = 0; return }
            val ends = System.nanoTime() / 1_000_000 + seconds(said, way) * 1000L
            val mark = ++ticks
            ticking = mark
            fun count() {
                if (now != turn || ticking != mark) return
                val left = (ends - System.nanoTime() / 1_000_000 + 999) / 1000
                val verb = if (way == "morseton") "Morst" else "Ruft mit Tönen"
                show(if (left > 0) "$verb, noch $left s." else "Gleich fertig …")
                if (left > 0) later(1000, ::count)
            }
            count()
            go(way) { ticking = 0; next() }
        }
        val quiet = chosen.filter { it !in SOUNDS }
        if (sounds.isEmpty()) show("Ruft per ${listing(quiet.map(::name))} …")
        quiet.forEach { go(it) }
        if (now == turn) next()
        return true
    }
    private var ticks = 0

    fun abort() {
        val mid = mine ?: return
        turn++
        mine = null; ticking = 0; waiting.clear()
        there.forEach { it.cancel() }
        account.morseBroken(CALLS, mid)
        keep()
        calling(false)
        news()
        if (core != null) show("Abgebrochen. $ready")
    }

    fun close() {
        active++
        val core = core ?: return
        page.done()
        abortQuietly()
        this.core = null
        carriers.forEach { it.stop() }
        read[account] = core.gelesen()
        core.close()
    }

    private fun abortQuietly() { val mid = mine ?: return; turn++; mine = null; ticking = 0; waiting.clear(); account.morseBroken(CALLS, mid); keep(); calling(false); news() }

    companion object {
        private const val REST = 600_000L
        /** What was read, by every way: the bar may be closed and opened again while a call still goes on (Michelle 28.12.). */
        private val read = java.util.Collections.synchronizedMap(java.util.WeakHashMap<Account, List<UInt>>())
        private const val AGAIN = 10_000L
        /** In this order they go out. */
        val ORDER = listOf("ton", "morseton", "funk", "mesh")
        private val SOUNDS = setOf("ton", "morseton")
        const val FLOOD = "Zu viele Rundrufe auf einmal. Einige werden ausgelassen."
        const val WARNING = "Alle, die ihn empfangen, können mitlesen, per Funkgerät auch kilometerweit. Niemand kann sicher sagen, wer ruft."
        val BYTES = uniffi.lichat_core.rundrufPlatz().toInt()

        fun name(way: String) = when (way) { "ton" -> "Töne"; "morseton" -> "Morsen"; "funk" -> "Bluetooth"; "mesh" -> "Funkgerät"; else -> "Alle Wege" }
        fun listing(names: List<String>) = if (names.size < 2) names.joinToString("") else names.dropLast(1).joinToString(", ") + " und " + names.last()

        /** Why this cannot go out [way], or null. */
        fun problem(text: String, way: String = "ton"): String? {
            val said = text.trim()
            if (way == "morseton") return said.codePointCount(0, said.length).takeIf { it > Morsen.CHARS }?.let { "Zu lang zum Morsen: $it von höchstens ${Morsen.CHARS} Zeichen." }
                ?: if (said.isNotEmpty() && Morsen.seconds(said, true) == 0) "Daran gibt es nichts zu morsen." else null
            return said.toByteArray().size.takeIf { it > BYTES }?.let { "Zu lang: $it von höchstens $BYTES Zeichen (Umlaute und Emojis zählen mehrfach)." }
        }

        /** About how long it takes. */
        fun seconds(text: String, way: String): Int = when (way) {
            "ton" -> uniffi.lichat_core.Rundruf(false).use { it.senden(text.trim(), 1u) }?.let { p -> uniffi.lichat_core.rundrufKlang(p) }?.let { maxOf(1, (it.size + 48_000) / 96_000) } ?: 0
            "morseton" -> Morsen.seconds(text.trim(), true)
            "funk" -> (RufFunk.CALL_MS / 1000).toInt()
            else -> 2
        }
    }
}

/** One microphone for both: tones (rundruf.rs) and Morse (morseton.rs) lie far enough apart. Deaf while this phone sounds itself. */
class RufOhr(private val level: (Float) -> Unit) : RufTraeger {
    override val ways get() = listOf("ton", "morseton")
    private val player = TonPlayer()
    private val ear = TonListener()

    override fun start(core: uniffi.lichat_core.Rundruf, heard: (String, List<Gerufen>) -> Unit, morse: (List<Gesehen>) -> Unit, over: (String) -> Unit, tell: (String) -> Unit) =
        ear.start(core, { calls, signs -> if (calls.isNotEmpty()) heard("ton", calls); if (signs.isNotEmpty()) morse(signs) }, { over(it ?: "Das Mikrofon ist wieder aus.") }, level)

    override fun send(way: String, text: String, packet: ByteArray, done: (String?, String) -> Unit) {
        val sound = if (way == "ton") uniffi.lichat_core.rundrufKlang(packet) else uniffi.lichat_core.morseZeiten(text)?.takeIf { it.isNotEmpty() }?.let { t -> uniffi.lichat_core.morseKlang(t) }
        if (sound == null) return done("Das lässt sich so nicht senden", "")
        ear.deaf = true
        player.play(sound, silent = { ear.deaf = false }) { error -> ear.deaf = false; done(error, if (way == "ton") "Gerufen. Wer in Hörweite zuhört, liest es." else "Gemorst.") }
    }

    override fun cancel() { player.stop(); ear.deaf = false }
    override fun stop() { player.stop(); ear.stop() }
}

/** By a Meshtastic radio (321eebee): the packet as it is, to all of them. An attempt, like the coupling in Mesh.kt. */
class RufMesh(private val line: Leitung) : RufTraeger {
    override val ways get() = listOf("mesh")
    private val main = Handler(Looper.getMainLooper())
    private var turn = 0
    private var radio: uniffi.lichat_core.Funkgeraet? = null
    private var bound = false
    private var sent: ((String?, String) -> Unit)? = null

    override fun start(core: uniffi.lichat_core.Rundruf, heard: (String, List<Gerufen>) -> Unit, morse: (List<Gesehen>) -> Unit, over: (String) -> Unit, tell: (String) -> Unit) {
        val now = ++turn
        bound = false
        fun here(what: () -> Unit) { main.post { if (now == turn) what() } }
        val radio = uniffi.lichat_core.Funkgeraet(Meshtastic.number(), line.line).also { this.radio = it }
        fun alive() { main.postDelayed({ if (now == turn) { line.write(radio.lebt()); alive() } }, Meshtastic.ALIVE) }
        line.open(ready = { here { line.write(radio.hallo()); alive() } }, got = { bytes ->
            for (event in radio.gelesen(bytes)) here {
                when (event) {
                    is uniffi.lichat_core.Funkmeldung.Bereit -> if (event.region) bound = true else over(Meshtastic.NO_REGION)
                    is uniffi.lichat_core.Funkmeldung.Paket -> core.nehmen(event.daten)?.let { heard("mesh", listOf(it)) }
                    // nobody has to answer a call to everybody
                    is uniffi.lichat_core.Funkmeldung.Fehler -> if (event.grund != 5u) finish(Meshtastic.why(event.grund))
                    is uniffi.lichat_core.Funkmeldung.Gehoert -> finish(null)
                }
            }
        }, lost = { reason -> here { over(reason) } })
    }

    private fun finish(error: String?) { val done = sent ?: return; sent = null; done(error, "Gerufen. Das Funkgerät hat es gesendet.") }

    override fun send(way: String, text: String, packet: ByteArray, done: (String?, String) -> Unit) {
        val message = radio?.takeIf { bound }?.senden(packet, Meshtastic.number()) ?: return done("Das Funkgerät ist noch nicht bereit.", "")
        sent = done
        line.write(message)
        val now = turn
        main.postDelayed({ if (now == turn && sent === done) finish(null) }, 10_000)
    }

    override fun cancel() { sent = null }

    override fun stop() {
        turn++
        sent = null
        radio?.let { runCatching { line.write(it.ende()) } }
        radio = null
        line.close()
    }
}

/** By Bluetooth: this phone announces [OPEN] while it listens and, while it calls, a service id with the call's number. Whoever finds a
 *  new number connects and reads the text; computers, which announce nothing, write theirs to [OPEN]. No pairing. */
@SuppressLint("MissingPermission")          // asked before, see Bluetooth.permissions; taken away meanwhile: SecurityException, caught
class RufFunk(private val context: Context) : RufTraeger {
    override val ways get() = listOf("funk")
    override fun back() = manager?.adapter?.isEnabled == true

    private val main = Handler(Looper.getMainLooper())
    private val manager = context.getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager
    private var turn = 0
    private var core: uniffi.lichat_core.Rundruf? = null
    private lateinit var heard: (String, List<Gerufen>) -> Unit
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
    private val later = mutableMapOf<String, Long>()

    private fun mine(ms: Long = 0, what: () -> Unit) { val t = turn; main.postDelayed({ if (t == turn) guarded(what) }, ms) }
    private fun guarded(what: () -> Unit) = try { what() } catch (_: SecurityException) { fail("LiChat darf Bluetooth gerade nicht benutzen.") }
    private fun fail(reason: String) { val tell = over; stop(); tell(reason) }

    override fun start(core: uniffi.lichat_core.Rundruf, heard: (String, List<Gerufen>) -> Unit, morse: (List<Gesehen>) -> Unit, over: (String) -> Unit, tell: (String) -> Unit) {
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

    override fun send(way: String, text: String, packet: ByteArray, done: (String?, String) -> Unit) {
        val id = UUID(CALL.mostSignificantBits, CALL.leastSignificantBits or (java.nio.ByteBuffer.wrap(packet, 1, 4).int.toLong() and 0xFFFFFFFFL))
        call = packet; callId = id
        readers.clear()
        val now = ++calls
        guarded { offer(id, BluetoothGattCharacteristic.PROPERTY_READ, BluetoothGattCharacteristic.PERMISSION_READ) }          // announced once it is there
        mine(CALL_MS) {
            if (now != calls) return@mine
            silent()
            done(null, if (readers.isEmpty()) "Per Bluetooth hat es kein Gerät in der Nähe gelesen." else "Gerufen. Per Bluetooth ${count()} gelesen.")
        }
    }

    private fun silent() {
        val id = callId
        call = null; callId = null
        server?.getService(id ?: return)?.let { server?.removeService(it) }
        announce()
    }

    override fun cancel() { calls++; if (call != null) guarded { silent() } }

    private fun count() = readers.size.let { if (it == 1) "hat es ein Gerät" else "haben es $it Geräte" }

    override fun stop() {
        turn++; calls++
        runCatching { quiet() }
        runCatching { scanning?.let { manager?.adapter?.bluetoothLeScanner?.stopScan(it) } }
        runCatching { gatt?.disconnect(); gatt?.close() }
        runCatching { server?.close() }
        scanning = null; gatt = null; server = null; call = null; callId = null; core = null
        incoming.clear(); readers.clear(); later.clear()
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
        heard("funk", listOf(event))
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
                if (read) { known.add(id); if (known.size > 500) known.remove(known.first()) }
                leave(g, read)
            }
        }
    }

    companion object {
        /** As in rundruf.py; a call: its number in the last eight digits. */
        val CALL: UUID = UUID.fromString("6c696368-6174-4b72-8275-000000000000")
        /** Read already; also when the bar was closed and opened again meanwhile, a call goes on for half a minute. */
        private val known = linkedSetOf<UUID>()
        val OPEN: UUID = UUID.fromString("6c696368-6174-4b72-8276-000000000000")
        private val MASK: UUID = UUID.fromString("ffffffff-ffff-ffff-ffff-ffff00000000")
        const val CALL_MS = 30_000L
        private const val MOST = 140

        fun isCall(id: UUID) = id.mostSignificantBits == CALL.mostSignificantBits && id.leastSignificantBits and MASK.leastSignificantBits == CALL.leastSignificantBits
    }
}
