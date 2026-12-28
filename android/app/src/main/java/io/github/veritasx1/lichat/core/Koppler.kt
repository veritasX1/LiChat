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
 *  again. The same steps as in Ubuntu's koppler.py. In a group (68425a40) everybody answers in turn: all devices work out the
 *  same order, and each lets those before it go first – a sound, or [Times.slot] of silence if that one is not listening. The
 *  sender adds up what is missing and plays it once for all. The answers are not signed: „Bestätigung gehört“, never
 *  „Angekommen“ and no ticks. Everything here happens on the main thread, [work] is the way out of it. */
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
    /** [slot]: until the next one's first tones are surely heard. [pause]: nothing more sounds, the last part is over or everybody
     *  has answered. [answer]: the other's loudspeaker has to end first. [part]: the longest part and its gap – nothing by then, ask for what
     *  is missing. [wait]: for an answer. [rest]: nobody does anything, it closes itself. */
    class Times(val answer: Long = 1_200, val part: Long = 14_000, val wait: Long = 10_000, val rest: Long = 120_000,
                /** Whoever turns up within that time after a message still gets it. */
                val late: Long = 60_000,
                val slot: Long = 1_800, val pause: Long = 2_500)

    private data class Key(val epoch: ULong, val device: String, val counter: UShort)

    private class Sending(var sound: Account.SoundOut) {
        var tries = 1
        var epochs = sound.epochs
        val begun = mutableMapOf(sound.epoch to sound)
        // a group: how many may still answer, who lacks what, and the names of those that have it
        var left = 0; var count = 0
        var answers = mutableMapOf<String, Int>()
        val done = sortedSetOf<String>()
        var apart = false; var late = false
    }

    /** A group: whose answers I let go first; [done]: mine is given, [after] come behind me. */
    private class Turn(val key: Key, var left: Int, val after: Int) { var begun = false; var slot = false; var done = false }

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
    private var group = false
    private var turn: Turn? = null
    private var missed: Sending? = null              // my last message, while somebody has not confirmed it
    private val present = mutableSetOf<String>()     // a group: who was heard since it was opened
    private val timers = mutableMapOf<String, () -> Unit>()

    /** The other side has been heard since this was opened. */
    val met get() = partner != null
    val busy get() = core == null || playing || preparing || sending != null || coming != null || incoming || turn != null

    fun open() {
        show("Einen Moment …", true)
        work {
            val made = runCatching { account.soundOpen(cid) to (account.members(cid).size > 2) }
            main {
                val opened = made.getOrNull()?.first
                group = made.getOrNull()?.second == true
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
        missed = null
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
        val seconds = maxOf(1, Math.round(sound.size / 96000f))
        if (group) {
            going.count = account.soundTurn(cid, going.sound.epoch)?.second ?: 1
            going.left = going.count
            going.answers = mutableMapOf()
            show("Wird gesendet, etwa $seconds Sekunden. Mit den Bestätigungen bis zu ${seconds + Math.round(going.count * 4.5f) + 3} …", true)
            return play(sound) { show("Wartet auf die Bestätigungen …", true); collect(going) }
        }
        show("Wird gesendet, etwa $seconds Sekunden …", true)
        play(sound) {
            show("Wartet auf die Bestätigung …", true)
            after("antwort", times.wait) { silence() }
        }
    }

    /** A group: until nobody can be about to answer any more. */
    private fun collect(going: Sending) = after("antwort", times.pause + going.left * times.slot) { collected() }

    private fun collected() {
        val going = sending ?: return
        if (playing || incoming || turn != null || coming != null) {             // somebody else talks: let them finish
            going.left = going.count
            return collect(going)
        }
        val missing = going.answers.filterKeys { who -> account.soundNames(cid, going.sound.epoch, listOf(who)).none { it in going.done } }.values.fold(0, Int::or)
        val silent = present intersect account.soundNames(cid, going.sound.epoch) subtract going.done
        val again = going.sound.parts.indices.filter { missing shr it and 1 == 1 }
        when {
            again.isNotEmpty() && going.tries < TRIES -> { going.tries++; parts(going, again) }
            going.done.isNotEmpty() && silent.isNotEmpty() && going.tries < TRIES -> {   // was here a moment ago and heard nothing: once more, then no longer
                present -= silent
                going.tries++
                parts(going, going.sound.parts.indices.toList())
            }
            going.done.isNotEmpty() || again.isNotEmpty() -> finish(going, false)
            // two began at the same moment and heard nothing of each other: each waits as many turns as its place in the list
            !going.apart -> { going.apart = true; after("antwort", (account.soundTurn(cid, going.sound.epoch)?.first ?: 0) * times.slot) { collected() } }
            else -> { going.apart = false; silence() }
        }
    }

    /** Somebody who has not confirmed my last message has just been heard – perhaps they sent at the same moment and were the
     *  quieter one. They get it once more, only once. */
    private fun latecomer() {
        val going = missed ?: return
        if (sending != null || (present intersect account.soundNames(cid, going.sound.epoch) subtract going.done).isEmpty()) return
        if (busy) return after("nachholen", times.pause) { latecomer() }
        missed = null
        sending = going
        going.late = true; going.apart = true; going.tries = TRIES - 1
        parts(going, going.sound.parts.indices.toList())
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
        if (!going.late) work { account.soundDone(cid, going.sound.mid, arrived); main { news(emptyList()) } }
        if (group && !closed && !going.late && !going.done.containsAll(account.soundNames(cid, going.sound.epoch))) {
            missed = going
            after("verpasst", times.late) { missed = null }
        }
        if (going.done.isNotEmpty()) {
            val everybody = (going.done + account.username).containsAll(account.members(cid))
            if (!closed) show("Bestätigung gehört: ${going.done.joinToString { account.display(it) }}." + if (everybody) "" else " Alle anderen bekommen sie über das Netz.", false)
        } else if (!closed) show(if (arrived) "Angekommen." else "Keine Bestätigung gehört. Die Nachricht geht über das Netz, sobald es da ist.", false)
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
                    here(event.epoch, event.device)
                    val key = Key(event.epoch, event.device.hex(), event.counter)
                    if (key in known) { answerSoon(key, times.answer); continue }       // it only missed my answer
                    coming = key
                    show("Empfängt … Teil ${event.have} von ${event.count}", true)
                    answerSoon(key, if (event.last) times.answer else times.part)
                }
                is Gehoert.Nachricht -> {
                    here(event.epoch, event.device)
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

    private fun here(epoch: ULong, device: ByteArray) { if (group) present += account.soundNames(cid, epoch, listOf(device.hex())) }

    /** Michelle 26.12.: the first tones already count – the microphone stays open, and nobody sends into them. */
    private fun sound(began: Boolean) {
        incoming = began
        val going = sending
        if (group && !playing) {
            if (going != null) {
                if (began) after("antwort", times.part) { collected() }
                else { going.left = maxOf(0, going.left - 1); collect(going) }
            }
            turn?.let {
                if (began) after("bestaetigen", times.part) { myTurn() }
                else {
                    if (it.begun) it.left = maxOf(0, it.left - 1)
                    it.slot = false
                    after("bestaetigen", times.answer) { myTurn() }
                }
            }
        } else if (began && sending != null && !playing) after("antwort", times.wait) { silence() }            // that may be the answer
        if (sending == null && coming == null && !playing && !preparing && "bestaetigen" !in timers) {
            if (began) show("Ein Ton kommt an …", true)
            else if (begun) show("Hört zu …", false)                // „Angekommen.“ stays (Michelle 26.12.)
            begun = began
        }
    }

    private fun answerSoon(key: Key, ms: Long) {
        if (!group) return after("bestaetigen", ms) { answer(key) }
        val order = account.soundTurn(cid, key.epoch, key.device)
        if (order == null) {                                          // taken out meanwhile, one of us
            timers.remove("bestaetigen")?.invoke()
            coming = null; turn = null
            return show("Hört zu …", sending != null)
        }
        turn = Turn(key, order.first, order.second - 1 - order.first)
        sending?.let { it.left = it.count }                           // mine waits until everybody has answered this one
        after("bestaetigen", minOf(ms, times.pause)) { myTurn() }
    }

    /** One more has answered or stays silent: is it me? */
    private fun myTurn() {
        val turn = turn ?: return
        if (playing) return after("bestaetigen", times.answer) { myTurn() }
        turn.begun = true
        if (turn.slot) turn.left--
        when {
            turn.left > 0 -> { turn.slot = true; after("bestaetigen", times.slot) { myTurn() } }
            turn.done -> {
                this.turn = null
                show("Nachricht empfangen und bestätigt.", sending != null)
                missed?.let { after("nachholen", (account.soundTurn(cid, it.sound.epoch)?.first ?: 0) * times.slot) { latecomer() } }
            }
            else -> answer(turn.key)
        }
    }

    private fun answer(key: Key) {
        val core = core ?: return
        val missing = if (key in known) 0u else core.fehlt(key.epoch, key.device.unhex(), key.counter)
        if (playing || (incoming && !group && missing != null && missing.toInt() != 0)) return answerSoon(key, times.answer)
        val sound = missing?.let { core.antwort(key.epoch, key.device.unhex(), key.counter, it.toUByte()) }
        if (missing == null || sound == null) { coming = null; turn = null; return show("Hört zu …", sending != null) }
        play(sound) {
            val mine = turn?.takeIf { group && it.key == key }
            if (mine != null && missing.toInt() == 0) {               // nobody sends until the others have answered, too
                mine.left = mine.after; mine.done = true; mine.slot = false
                show("Nachricht empfangen und bestätigt.", true)
                return@play after("bestaetigen", times.answer) { myTurn() }
            }
            if (mine != null) turn = null
            if (missing.toInt() == 0) show("Nachricht empfangen und bestätigt.", sending != null)
            else {
                show("Teile fehlen noch. Hört weiter zu …", true)
                after("bestaetigen", times.part + (mine?.after ?: 0) * 5_000L) { coming = null; show("Die Nachricht kam nicht vollständig an.", false) }
            }
        }
    }

    private fun answered(event: Gehoert.Antwort) {
        val going = sending ?: return
        if (playing || event.epoch != going.sound.epoch || event.counter != going.sound.counter) return
        partner = event.epoch
        going.epochs = listOf(event.epoch)
        if (group) {
            val who = event.device.hex()
            going.answers[who] = event.missing.toInt()
            here(event.epoch, event.device)
            if (event.missing.toInt() != 0) return
            going.done += account.soundNames(cid, event.epoch, listOf(who))
            if (going.left == 0 && going.done.containsAll(account.soundNames(cid, event.epoch))) finish(going, false)     // else somebody's second device may still answer
            return
        }
        timers.remove("antwort")?.invoke()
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
