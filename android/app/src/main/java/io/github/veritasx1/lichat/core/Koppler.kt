package io.github.veritasx1.lichat.core

import android.os.Handler
import android.os.Looper
import uniffi.lichat_core.Gehoert
import uniffi.lichat_core.Koppler
import kotlin.concurrent.thread

/** What an open „Per Ton“ screen sounds and hears with; a room without air in the tests. */
interface TonGeraet {
    /** Plays once, done(error or null) on the main thread. Until then nothing is heard. */
    fun play(pcm: ByteArray, done: (String?) -> Unit)
    fun listen(core: Koppler, heard: (List<Gehoert>) -> Unit, over: (String?) -> Unit, level: (Float) -> Unit)
    fun stop()
}

class EchtesTonGeraet : TonGeraet {
    private val player = TonPlayer()
    private val ear = TonListener()
    override fun play(pcm: ByteArray, done: (String?) -> Unit) { ear.deaf = true; player.play(pcm, silent = { ear.deaf = false }) { ear.deaf = false; done(it) } }
    override fun listen(core: Koppler, heard: (List<Gehoert>) -> Unit, over: (String?) -> Unit, level: (Float) -> Unit) = ear.start(core, heard, over, level)
    override fun stop() { player.stop(); ear.stop() }
}

/** „Akustikkoppler“ (f0e9923d): texts of one conversation as sound, both ways, end-to-end encrypted in the core (koppler.rs).
 *  Microphone and loudspeaker only run between open() and close(). One at a time: while this side sounds it does not listen.
 *  The parts of a message go out in one go, then the other side says „I have it“ or which parts are missing; those sound
 *  again. The same steps as in Ubuntu's koppler.py. Everything here happens on the main thread, [work] is the way out of it. */
class TonGespraech(
    private val account: Account, private val cid: String,
    private val show: (text: String, busy: Boolean) -> Unit,
    private val news: (List<News>) -> Unit,
    private val over: (String?) -> Unit,
    private val level: (Float) -> Unit = {},
    private val device: TonGeraet = EchtesTonGeraet(),
    private val times: Times = Times(),
    private val later: (Long, () -> Unit) -> (() -> Unit) = ::onMain,
    private val work: (() -> Unit) -> Unit = { job -> thread(name = "koppler") { job() } },
    private val main: (() -> Unit) -> Unit = { what -> Handler(Looper.getMainLooper()).post(what) },
) {
    /** [answer]: the other's loudspeaker has to end first. [part]: the longest part and its gap – nothing by then, ask for what
     *  is missing. [wait]: for an answer. [rest]: nobody does anything, it closes itself. */
    class Times(val answer: Long = 1_200, val part: Long = 14_000, val wait: Long = 10_000, val rest: Long = 120_000)

    private data class Key(val epoch: ULong, val device: String, val counter: UShort)

    private class Sending(var sound: Account.SoundOut) {
        var tries = 1
        var epochs = sound.epochs
        val begun = mutableMapOf(sound.epoch to sound)
    }

    private var core: Koppler? = null
    private var closed = false
    private var sending: Sending? = null
    private var preparing = false
    private var coming: Key? = null
    private val known = mutableSetOf<Key>()
    private var playing = false
    private var incoming = false          // a sound has begun, nobody knows yet what it says
    private var partner: ULong? = null    // the epoch the other side was heard in
    private var begun = false             // „Ein Ton kommt an …“ stands there
    private val timers = mutableMapOf<String, () -> Unit>()

    val busy get() = core == null || playing || preparing || sending != null || coming != null || incoming

    fun open() {
        show("Einen Moment …", true)
        work {
            val made = runCatching { account.soundOpen(cid) }
            main {
                val opened = made.getOrNull()
                if (closed) { opened?.close(); return@main }
                if (opened == null) { closed = true; over(made.exceptionOrNull()?.message); return@main }
                core = opened
                device.listen(opened, ::heard, ::ended, level)
                rest()
                show("Hört zu …", false)
            }
        }
    }

    /** Quiet at once, microphone shut. What was not confirmed goes over the network. */
    fun close() {
        if (closed) return
        closed = true
        timers.values.forEach { it() }
        timers.clear()
        device.stop()
        core?.close()               // ggwave has only four places; a call still in it on the microphone's thread ends first
        core = null
        playing = false
        sending?.let { finish(it, false) }
    }

    private fun ended(error: String?) { if (!closed) { close(); over(error) } }

    /** Something happens – a part came in, somebody types: the two quiet minutes begin again. */
    fun rest() { if (!closed) after("ruhe", times.rest) { if (busy) rest() else ended("Zwei Minuten Ruhe – die Akustikkopplung ist wieder aus.") } }

    private fun after(name: String, ms: Long, what: () -> Unit) {
        timers.remove(name)?.invoke()
        timers[name] = later(ms) { timers.remove(name); if (!closed) what() }
    }

    /** Only from a held button. */
    fun send(text: String, taken: () -> Unit = {}) {
        val core = core
        if (busy || core == null) return
        preparing = true
        show("Einen Moment …", true)
        work {
            val made = runCatching { account.soundSend(cid, text, core, partner) }
            main {
                preparing = false
                val out = made.getOrNull()
                if (out == null) { if (!closed) show(made.exceptionOrNull()?.message ?: "Das lässt sich nicht als Ton senden", false); return@main }
                taken()
                news(emptyList())
                val going = Sending(out)
                if (closed) finish(going, false) else { sending = going; parts(going, out.parts.indices.toList()) }
            }
        }
    }

    private fun parts(going: Sending, which: List<Int>) {
        val gap = ByteArray(Ton.RATE)           // half a second
        val sound = which.map { going.sound.parts[it] }.reduce { a, b -> a + gap + b }
        show("Wird gesendet, etwa ${maxOf(1, Math.round(sound.size / 96000f))} Sekunden …", true)
        play(sound) {
            show("Wartet auf die Bestätigung …", true)
            after("antwort", times.wait) { silence() }
        }
    }

    private fun silence() {
        val going = sending ?: return
        if (going.tries++ >= TRIES + going.epochs.size - 1) return finish(going, false)
        // nobody answers: perhaps the other side does not know the group's last change yet – the next older epoch (68425a40)
        val epoch = going.epochs[(going.epochs.indexOf(going.sound.epoch) + 1) % going.epochs.size]
        val before = going.begun[epoch]
        if (before != null) {
            going.sound = before
            return parts(going, listOf(before.parts.lastIndex))                 // the other side answers again to any part it knows
        }
        val core = core ?: return
        work {
            val made = runCatching { account.soundAgain(cid, going.sound.mid, core, epoch) }.getOrNull()
            main {
                if (closed || sending !== going) return@main
                if (made == null) { going.epochs -= epoch; parts(going, listOf(going.sound.parts.lastIndex)) }
                else { going.begun[epoch] = made; going.sound = made; parts(going, made.parts.indices.toList()) }
            }
        }
    }

    private fun finish(going: Sending, arrived: Boolean) {
        sending = null
        timers.remove("antwort")?.invoke()
        work { account.soundDone(cid, going.sound.mid, arrived); main { news(emptyList()) } }
        if (!closed) show(if (arrived) "Angekommen." else "Keine Bestätigung gehört. Die Nachricht geht über das Netz, sobald es da ist.", false)
    }

    private fun play(sound: ByteArray, then: () -> Unit) {
        playing = true
        device.play(sound) { error ->
            playing = false
            if (closed) return@play
            if (error != null) {
                sending?.let { finish(it, false) }
                show(error, false)
            } else { rest(); then() }
        }
    }

    private fun heard(events: List<Gehoert>) {
        for (event in events) {
            if (closed) return
            rest()
            when (event) {
                is Gehoert.Ton -> sound(event.an)
                is Gehoert.Antwort -> answered(event)
                is Gehoert.Teil -> {
                    val key = Key(event.epoch, event.device.hex(), event.counter)
                    if (key in known) { answerSoon(key, times.answer); continue }       // it only missed my answer
                    coming = key
                    show("Empfängt … Teil ${event.have} von ${event.count}", true)
                    answerSoon(key, if (event.last) times.answer else times.part)
                }
                is Gehoert.Nachricht -> {
                    val key = Key(event.epoch, event.device.hex(), event.counter)
                    if (key in known) { answerSoon(key, times.answer); continue }
                    coming = key
                    work {
                        val got = runCatching { account.soundReceived(cid, event.epoch, event.device, event.counter, event.payload) }.getOrNull()
                        main {
                            if (coming == key) coming = null
                            if (got != null) news(got)
                            if (closed) return@main
                            if (got == null) { rest(); show("Hört zu …", false); return@main }     // an old recording
                            known.add(key)
                            partner = event.epoch             // my answer to it in the same one
                            show("Nachricht empfangen.", true)
                            answerSoon(key, times.answer)
                        }
                    }
                }
            }
        }
    }

    /** Michelle 26.12.: the first tones already count – the microphone stays open, and nobody sends into them. */
    private fun sound(began: Boolean) {
        incoming = began
        if (began && sending != null && !playing) after("antwort", times.wait) { silence() }            // that may be the answer
        if (sending == null && coming == null && !playing && !preparing && "bestaetigen" !in timers) {
            if (began) show("Ein Ton kommt an …", true)
            else if (begun) show("Hört zu …", false)                // „Angekommen.“ stays (Michelle 26.12.)
            begun = began
        }
    }

    private fun answerSoon(key: Key, ms: Long) = after("bestaetigen", ms) { answer(key) }

    private fun answer(key: Key) {
        val core = core ?: return
        val missing = if (key in known) 0u else core.fehlt(key.epoch, key.device.unhex(), key.counter)
        if (playing || (incoming && missing != null && missing.toInt() != 0)) return answerSoon(key, times.answer)
        val sound = missing?.let { core.antwort(key.epoch, key.device.unhex(), key.counter, it.toUByte()) }
        if (missing == null || sound == null) { coming = null; return show("Hört zu …", sending != null) }
        play(sound) {
            if (missing.toInt() == 0) show("Nachricht empfangen und bestätigt.", sending != null)
            else {
                show("Teile fehlen noch. Hört weiter zu …", true)
                after("bestaetigen", times.part) { coming = null; show("Die Nachricht kam nicht vollständig an.", false) }
            }
        }
    }

    private fun answered(event: Gehoert.Antwort) {
        val going = sending ?: return
        if (playing || event.epoch != going.sound.epoch || event.counter != going.sound.counter) return
        timers.remove("antwort")?.invoke()
        partner = event.epoch
        going.epochs = listOf(event.epoch)
        val again = going.sound.parts.indices.filter { event.missing.toInt() shr it and 1 == 1 }
        when {
            again.isEmpty() -> finish(going, true)
            going.tries++ < TRIES -> parts(going, again)
            else -> finish(going, false)
        }
    }

    companion object {
        const val TRIES = 3

        private fun onMain(ms: Long, what: () -> Unit): () -> Unit {
            val handler = Handler(Looper.getMainLooper())
            val due = Runnable { what() }
            handler.postDelayed(due, ms)
            return { handler.removeCallbacks(due) }
        }
    }
}
