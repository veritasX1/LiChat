package io.github.veritasx1.lichat.core

import android.os.Handler
import android.os.Looper
import uniffi.lichat_core.Gehoert
import uniffi.lichat_core.Koppler
import kotlin.concurrent.thread

/** What carries packets of at most 140 bytes: Bluetooth (Bluetooth.kt), others can follow. Everything on the main thread,
 *  nothing after stop(). */
interface Traeger {
    /** linked(epoch or null): the other device is there, both know this epoch. over(reason): it cannot go on. */
    fun start(core: Koppler, linked: (ULong?) -> Unit, got: (ByteArray) -> Unit, over: (String) -> Unit)
    fun send(packet: ByteArray)
    /** Nobody answers on this link: drop it and look again (linked(null) follows). */
    fun again() {}
    fun stop()
}

/** Messages without a network by Bluetooth (9dc45951): the packets of the sound coupling (koppler.rs), carried by radio. The
 *  same steps as in Ubuntu's funk.py. Everything here happens on the main thread, [work] is the way out of it. */
class FunkGespraech(
    private val account: Account, private val cid: String,
    private val show: (text: String, busy: Boolean) -> Unit,
    private val news: (List<News>) -> Unit,
    private val over: (String?) -> Unit,
    private val carrier: Traeger,
    private val later: (Long, () -> Unit) -> (() -> Unit) = ::onMain,
    private val work: (() -> Unit) -> Unit = { job -> thread(name = "funk") { job() } },
    private val main: (() -> Unit) -> Unit = { what -> Handler(Looper.getMainLooper()).post(what) },
) {
    private data class Key(val epoch: ULong, val device: String, val counter: UShort)
    private class Sending(val sound: Account.SoundOut) { var tries = 1 }

    private var core: Koppler? = null
    private var closed = false
    private var epoch: ULong? = null          // of the link; null: nobody there
    private var sending: Sending? = null
    private var preparing = false
    private var silent = false
    private val known = mutableSetOf<Key>()
    private val taking = mutableSetOf<Key>()
    private val timers = mutableMapOf<String, () -> Unit>()

    val busy get() = core == null || epoch == null || preparing || sending != null

    fun open() {
        show("Einen Moment …", true)
        work {
            val made = runCatching { account.soundOpen(cid, "funk") }
            main {
                val opened = made.getOrNull()
                if (closed) { opened?.close(); return@main }
                if (opened == null) { closed = true; over(made.exceptionOrNull()?.message); return@main }
                core = opened
                show("Sucht in der Nähe …", true)
                rest()
                carrier.start(opened, ::linked, ::got, ::ended)
            }
        }
    }

    /** Radio off at once. What was not confirmed goes over the network. */
    fun close() {
        if (closed) return
        closed = true
        timers.values.forEach { it() }
        timers.clear()
        carrier.stop()
        core?.close()
        core = null
        epoch = null
        sending?.let { finish(it, false) }
    }

    private fun ended(reason: String?) { if (!closed) { close(); over(reason) } }

    fun rest() { if (!closed) after("ruhe", REST) { ended("Zehn Minuten Ruhe – Bluetooth ist für LiChat wieder aus.") } }

    private fun after(name: String, ms: Long, what: () -> Unit) {
        timers.remove(name)?.invoke()
        timers[name] = later(ms) { timers.remove(name); if (!closed) what() }
    }

    private fun linked(now: ULong?) {
        if (closed || now == epoch) return
        epoch = now
        if (now == null) {
            sending?.let { finish(it, false) }
            show(if (silent) "$NO_ANSWER Sucht neu …" else "Verbindung weg. Sucht in der Nähe …", true)
        } else { rest(); show("Verbunden.", false) }
    }

    /** Only from a tap. */
    fun send(text: String, taken: () -> Unit = {}) {
        val core = core
        val epoch = epoch
        if (busy || core == null || epoch == null) return
        preparing = true
        rest()
        show("Wird gesendet …", true)
        work {
            val made = runCatching { account.soundSend(cid, text, core, epoch, "funk") }
            main {
                preparing = false
                val out = made.getOrNull()
                if (out == null) { if (!closed) show(made.exceptionOrNull()?.message ?: "Das lässt sich nicht senden", false); return@main }
                taken()
                news(emptyList())
                val going = Sending(out)
                if (closed || this.epoch == null) finish(going, false) else { sending = going; parts(going, out.parts.indices.toList()) }
            }
        }
    }

    private fun parts(going: Sending, which: List<Int>) {
        show("Wird gesendet …", true)
        which.forEach { carrier.send(going.sound.parts[it]) }
        after("antwort", WAIT) { sending?.let { again(it, listOf(it.sound.parts.lastIndex)) } }   // answered to any part it knows
    }

    private fun again(going: Sending, which: List<Int>) {
        if (going.tries++ < TRIES) return parts(going, which)
        finish(going, false)
        silent = true
        carrier.again()
        silent = false
    }

    private fun finish(going: Sending, arrived: Boolean) {
        sending = null
        timers.remove("antwort")?.invoke()
        work { account.soundDone(cid, going.sound.mid, arrived); main { news(emptyList()) } }
        if (!closed) show(if (arrived) "Angekommen." else NO_ANSWER, epoch == null)
    }

    private fun got(packet: ByteArray) {
        val event = core?.empfangen(packet) ?: return          // forged, foreign, broken
        rest()
        when (event) {
            is Gehoert.Ton -> {}
            is Gehoert.Antwort -> {
                val going = sending ?: return
                if (event.epoch != going.sound.epoch || event.counter != going.sound.counter) return
                val missing = going.sound.parts.indices.filter { event.missing.toInt() shr it and 1 == 1 }
                if (missing.isEmpty()) finish(going, true) else again(going, missing)
            }
            is Gehoert.Teil -> {
                val key = Key(event.epoch, event.device.hex(), event.counter)
                if (key in known) answer(key) else after("fehlt", if (event.last) 1 else PART) { answer(key) }
            }
            is Gehoert.Nachricht -> {
                val key = Key(event.epoch, event.device.hex(), event.counter)
                if (key in known) return answer(key)
                if (!taking.add(key)) return                   // its answer comes when it is stored
                timers.remove("fehlt")?.invoke()
                work {
                    val news = runCatching { account.soundReceived(cid, event.epoch, event.device, event.counter, event.payload, "funk") }.getOrNull()
                    main {
                        taking.remove(key)
                        if (news != null) this.news(news)
                        if (closed || news == null) return@main          // null: a recording from another day
                        known.add(key)
                        answer(key)
                        if (sending == null && !preparing) show("Nachricht empfangen.", epoch == null)
                    }
                }
            }
        }
    }

    private fun answer(key: Key) {
        val core = core ?: return
        val device = key.device.unhex()
        val missing = if (key in known) 0u.toUByte() else core.fehlt(key.epoch, device, key.counter) ?: return
        core.antwortPaket(key.epoch, device, key.counter, missing)?.let(carrier::send)
    }

    companion object {
        const val WAIT = 3_000L
        const val PART = 1_500L
        const val REST = 600_000L
        const val TRIES = 4
        private const val NO_ANSWER = "Keine Bestätigung. Die Nachricht geht über das Netz, sobald es da ist."

        private fun onMain(ms: Long, what: () -> Unit): () -> Unit {
            val handler = Handler(Looper.getMainLooper())
            val due = Runnable { what() }
            handler.postDelayed(due, ms)
            return { handler.removeCallbacks(due) }
        }
    }
}
