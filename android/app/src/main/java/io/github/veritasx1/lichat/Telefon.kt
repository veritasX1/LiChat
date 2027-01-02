package io.github.veritasx1.lichat

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioDeviceInfo
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Build
import android.os.PowerManager
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.CALL_RING
import io.github.veritasx1.lichat.core.CallRelay
import io.github.veritasx1.lichat.core.CallWay
import io.github.veritasx1.lichat.core.News
import io.github.veritasx1.lichat.core.goodWays
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** What the call's screen shows. [phase]: ruft | klingelt | verbindet | spricht | weg (for a moment nothing arrives) | vorbei. */
data class Anruf(val id: String, val cid: String, val name: String, val out: Boolean, val phase: String, val said: String = "", val muted: Boolean = false,
                 val held: Boolean = false, val since: Long = 0, val outlet: String = "ohr", val outlets: List<String> = listOf("ohr", "laut"),
                 /** Chosen, but the headset is not there yet: [outlet] says where it really comes out. */
                 val coming: String? = null,
                 /** Nobody answered: a voice message or a line to them is offered. */
                 val offer: Boolean = false,
                 /** Began as a video call. */
                 val video: Boolean = false,
                 /** Both sides know pictures. */
                 val can: Boolean = false,
                 /** My camera is on, theirs is; [front]: which of mine. */
                 val camera: Boolean = false, val theirs: Boolean = false, val front: Boolean = true)

/**
 * The one call of this phone (1ce3a760): brings together who rings (core/Anrufe.kt), the line (Leitung.kt) and the phone's sound. All of
 * it runs on one thread of its own, so nothing overtakes anything; the screens only read [now].
 */
object Telefon {
    var now by mutableStateOf<Anruf?>(null)
        private set
    /** For tests: a line without WebRTC. */
    internal var makeLine: (Context, CallRelay?, (CallWay) -> Unit, (Leitung.State) -> Unit, (Boolean) -> Unit) -> Leitung = { c, r, w, s, l -> WebRtc(c, r, w, s, l) }
    /** My picture and theirs, the same for all calls. */
    val mine = Bild()
    val view = Bild()
    internal var patience = CONNECT_S

    private const val CONNECT_S = 20L         // from „angenommen“ to the first sound
    private const val LOST_S = 20L            // nothing arrives any more
    private val thread = Executors.newSingleThreadScheduledExecutor { Thread(it, "LiChat-Anruf") }
    /** Telling the other side that it is over: without a network that takes a while, and nobody is to wait for it. */
    internal val farewell: java.util.concurrent.ExecutorService = Executors.newSingleThreadExecutor { Thread(it, "LiChat-Anruf-Ende") }
    private val main = android.os.Handler(android.os.Looper.getMainLooper())

    private var context: Context? = null
    private var account: Account? = null
    private var line: Leitung? = null
    private var sound: Ton? = null
    private var id: String? = null
    private var taken = false                 // from here on addresses may go out
    private var remote = false                // … and theirs be used
    private var told = false                  // what the other side knows about my camera
    private var wish = false                  // … and what I want
    private var paused = false                // on, but nobody looks at the call
    private var looking = false               // … whether anybody does: known before there is a call
    private val waysOut = mutableListOf<CallWay>()
    private val theirs = mutableListOf<CallWay>()
    private var running: Anruf? = null
    private var turn = 0                      // which call a timer or a callback belongs to
    private var flush: java.util.concurrent.ScheduledFuture<*>? = null

    /** The line of a call that rings here right now: „missed“ stands in it from the first moment, but it is not yet. */
    fun rings(message: org.json.JSONObject): Boolean = now?.let { it.phase == "klingelt" && it.id == message.optJSONObject("anruf")?.optString("id") } == true
    val busy get() = now?.let { it.phase != "vorbei" } == true

    private fun run(what: () -> Unit) = thread.execute { try { what() } catch (e: Exception) { android.util.Log.w("LiChat", "Anruf: ${e.javaClass.simpleName}"); if (running?.phase != "vorbei") finish("Der Anruf hat nicht geklappt", failed = true) } }
    private fun after(seconds: Long, what: () -> Unit) { val t = turn; thread.schedule({ if (t == turn) run(what) }, seconds, TimeUnit.SECONDS) }
    private fun inThis(t: Int, what: () -> Unit) = run { if (t == turn && running?.phase != "vorbei") what() }

    private fun show(new: Anruf?) {
        running = new
        main.post { now = new; context?.let { AnrufDienst.follow(it, new) } }
    }

    // ---------------------------------------------------------------------------------------- what the person does

    /** Only with the microphone allowed. */
    fun call(context: Context, account: Account, cid: String, video: Boolean = false) = run {
        if (running?.let { it.phase != "vorbei" } == true) return@run
        begin(context, account)
        show(Anruf("", cid, account.display(account.phone.partner(cid) ?: ""), true, "ruft", "Wird angerufen …", video = video, can = true))
        val relay = account.phone.relay()
        open(relay)
        val t = turn
        line!!.offer { own -> inThis(t) {
            if (own == null) return@inThis finish("Der Anruf hat nicht geklappt", failed = true)
            runCatching { farewell.submit {}.get(20, TimeUnit.SECONDS) }          // the end of the last call first, or the new one finds them busy
            val new = try { account.phone.call(cid, own, relay = relay, picture = video) } catch (e: Exception) { return@inThis finish(plainly(e)) }
            id = new; told = video; show(running!!.copy(id = new)); eye(video); sound?.ring(true); Hub.changed()
            after(CALL_RING.toLong()) { if (running?.phase == "ruft") finish("Keine Antwort", offer = true) }
        } }
    }

    /** Only with the microphone allowed. */
    fun accept(video: Boolean = false) = run {
        val a = account ?: return@run; val call = running?.takeIf { it.phase == "klingelt" } ?: return@run; val theirs = a.phone.offer(call.id) ?: return@run finish("Zu spät, der Anruf ist vorbei")
        if (a.own.returning) return@run          // it goes on ringing; the devices come first (AnrufActivity says so)
        show(call.copy(phase = "verbindet", said = "Verbindet …"))
        open(a.phone.offerRelay(call.id))
        val t = turn
        line!!.answer(theirs) { own -> inThis(t) {
            if (own == null) return@inThis finish("Der Anruf hat nicht geklappt", failed = true)
            if (!a.phone.accept(call.id, own, picture = video)) return@inThis finish(why("Zu spät, der Anruf ist vorbei"))
            Hub.changed(); remote = true; told = video; eye(video); connecting()
        } }
    }

    fun decline() = run { val call = running?.takeIf { it.phase == "klingelt" } ?: return@run; close(); show(null); account?.phone?.decline(call.id); Hub.changed() }

    /** The red button: hangs up, stops calling, or puts the screen away. */
    fun hangUp() = run {
        val call = running ?: return@run
        if (call.phase == "klingelt") return@run decline()
        if (call.phase == "vorbei") return@run show(null)
        finish(if (call.phase == "ruft") "Abgebrochen" else "Aufgelegt")
    }

    fun away() = run { if (running?.phase == "vorbei") show(null) }
    fun mute(on: Boolean) = run { running?.let { show(it.copy(muted = on)); hear() } }
    /** Only with the camera allowed. Always answered by a change of [now]; on only once there is a picture. */
    fun camera(on: Boolean) = run { if (running != null) eye(on) }
    /** The other one: front, back. */
    fun turn() = run { running?.let { show(it.copy(front = !it.front)); if (wish || paused) eye(true) } }
    /** The camera runs only while one looks at the call: LiChat put away or the phone locked, it stops. */
    fun seen(on: Boolean) = run { looking = on; if (running != null && if (on) paused else wish) eye(true) }
    fun outlet(where: String) = run { sound?.tapped(where); refreshOutlets() }

    // ---------------------------------------------------------------------------------------- what comes in

    /** From the service, right after a fetch. true: it rings (the service shows it). */
    fun heard(context: Context, account: Account, news: News) = run {
        val which = news.attachment?.optString("id").orEmpty()
        when (news.text) {
            "klingelt" -> {
                val call = account.phone.now()?.takeIf { it.id == which && it.state == "klingelt" } ?: return@run news.chat!!.let { cid ->          // begun and over came together
                    account.phone.lost(cid, which)?.let { video -> main.post { AnrufDienst.missed(context, cid, account.display(news.from), video) } }; Unit }
                if (io.github.veritasx1.lichat.core.Hinweise.calls(context) == "aus") {          // 930e680d: nothing rings and nothing goes back; the caller sees „Keine Antwort“, here it is a missed call
                    thread.schedule({ account.phone.now(); account.phone.lost(call.chat, which)?.let { video -> main.post { AnrufDienst.missed(context.applicationContext, call.chat, account.display(call.with), video) } }; Hub.changed() }, (call.rest * 1000).toLong() + 200, TimeUnit.MILLISECONDS)
                    return@run
                }
                begin(context, account); id = which; val theirs = account.phone.offerPicture(which)
                show(Anruf(which, call.chat, account.display(call.with), false, "klingelt", if (theirs == true) "Videoanruf" else "Sprachanruf", video = theirs == true, can = theirs != null, theirs = theirs == true))
                val t = turn; thread.schedule({ inThis(t) { if (running?.phase == "klingelt") { missed(); account.phone.now(); Hub.changed() } } }, (call.rest * 1000).toLong() + 200, TimeUnit.MILLISECONDS)
            }
            "kreuz" -> {          // both at once: mine is over, theirs goes on, and I wanted it anyway
                val call = account.phone.now()?.takeIf { it.id == which } ?: return@run
                val wished = wish || paused; close(); begin(context, account); id = which; val theirs = account.phone.offerPicture(which)
                show(Anruf(which, call.chat, account.display(call.with), false, "klingelt", video = theirs == true, can = theirs != null, theirs = theirs == true)); accept(wished)
            }
            else -> if (which == id && running?.phase != "vorbei") when (news.text) {
                "an" -> { val t = turn; sound?.ring(false)
                    val theirs = news.attachment?.opt("bild") as? Boolean
                    show(running!!.copy(phase = "verbindet", said = "Verbindet …", can = theirs != null, theirs = theirs == true))
                    if (theirs == null && (wish || paused)) eye(false)
                    line?.take(news.attachment!!.getString("sdp")) { good -> inThis(t) { if (!good) finish("Der Anruf hat nicht geklappt", failed = true) else { remote = true; connecting() } } } }
                "weg" -> { goodWays(news.attachment!!.opt("wege"))?.let { theirs += it }; swap() }
                "bild" -> { val on = news.attachment!!.optBoolean("an"); show(running!!.copy(theirs = on)); if (!on) view.clear() }
                "ab" -> finish("Abgelehnt", told = false, offer = true)
                "besetzt" -> finish("Besetzt", told = false, offer = true)
                "ende" -> if (running?.phase == "klingelt") missed() else finish("Aufgelegt", told = false)
                "woanders" -> { close(); show(null) }
            }
        }
    }

    // ---------------------------------------------------------------------------------------- inside

    private fun begin(c: Context, a: Account) { close(); turn++; context = c.applicationContext; account = a; id = null; taken = false; remote = false; told = false; wish = false; paused = false; waysOut.clear(); theirs.clear() }

    private fun open(relay: CallRelay?) {
        val t = turn; val c = context!!
        sound = Ton(c, { wait, what -> thread.schedule({ inThis(t, what) }, wait, TimeUnit.MILLISECONDS) }, { refreshOutlets() }) { held -> inThis(t) { running?.let { show(it.copy(held = held)); hear() } } }.also { it.open() }
        line = makeLine(c, relay, { way -> inThis(t) { waysOut += way; if (flush?.isDone != false) flush = thread.schedule({ inThis(t) { swap() } }, 50, TimeUnit.MILLISECONDS) } }, { state -> inThis(t) { changed(state) } }, { on -> inThis(t) { light(on) } })
        refreshOutlets()
    }

    /** Taken: from here on both sides say where they are. */
    private fun connecting() { taken = true; tellCamera(); swap(); after(patience) { if (running?.phase == "verbindet") finish(NO_WAY, failed = true) } }

    private fun swap() {
        if (remote && theirs.isNotEmpty()) { line?.add(theirs.toList()); theirs.clear() }
        val call = id ?: return
        while (taken && waysOut.isNotEmpty()) { val part = waysOut.take(20); waysOut.subList(0, part.size).clear(); if (account?.phone?.ways(call, part) == false && account?.phone?.now() == null) return finish(why("Der Anruf hat nicht geklappt")) }
    }

    private fun eye(on: Boolean) {
        val call = running ?: return; val want = on && call.can && line != null && call.phase in listOf("ruft", "verbindet", "spricht", "weg")
        val may = want && looking; paused = want && !looking          // the description may take its time, and LiChat be put away meanwhile (Michelle 29.12.)
        wish = may
        if (may) sound?.watching()          // held in front of the face, not at the ear
        val good = line?.camera(may, call.front) ?: true
        if (!may || !good) light(false)
        if (may) refreshOutlets()
    }

    /** My camera gives pictures, or none any more. */
    private fun light(on: Boolean) {
        val call = running ?: return; val failed = !on && wish; wish = on && wish
        if (failed) line?.camera(false, call.front)
        show(call.copy(camera = wish, said = if (failed) DARK else if (on && call.said == DARK) "" else call.said)); tellCamera()
        if (failed) after(6) { running?.takeIf { it.said == DARK }?.let { show(it.copy(said = when (it.phase) { "ruft" -> "Wird angerufen …"; "verbindet" -> "Verbindet …"; else -> "" })) } }
    }

    private fun tellCamera() { val call = running ?: return; if (taken && call.can && wish == call.camera && call.camera != told && account?.phone?.camera(call.id, call.camera) == true) told = call.camera }

    private fun why(otherwise: String): String { val a = account; val cid = running?.cid
        return if (a != null && cid != null && a.chats.has(cid) && (a.chat(cid).has("ungefragt") || a.lists.question(cid) != null)) "Im Gespräch ist ein neues Gerät, das noch nicht bestätigt ist" else otherwise }

    private fun changed(state: Leitung.State) {
        val call = running ?: return
        when (state) {
            Leitung.State.Connected -> { account?.phone?.connected(call.id); val first = call.since == 0L && call.video && call.out && !call.can; show(call.copy(phase = "spricht", said = if (first) SOUND_ONLY else "", since = if (call.since > 0) call.since else android.os.SystemClock.elapsedRealtime())); hear()
                if (first) after(8) { running?.takeIf { it.said == SOUND_ONLY }?.let { show(it.copy(said = "")) } } }
            Leitung.State.Lost -> if (call.phase == "spricht") { show(call.copy(phase = "weg", said = "Verbindung unterbrochen …")); after(LOST_S) { if (running?.phase == "weg") finish("Verbindung verloren", failed = true) } }
            // we did hear each other: the network may come back, and with it new addresses
            Leitung.State.Failed -> if (call.since > 0) changed(Leitung.State.Lost) else finish(NO_WAY, failed = true)
        }
    }

    private fun hear() { running?.let { line?.sound(!it.muted && !it.held, !it.held) } }
    private fun refreshOutlets() { val s = sound ?: return; running?.takeIf { it.phase != "vorbei" }?.let { val new = it.copy(outlet = s.now, outlets = s.there(), coming = s.coming); if (new != it) show(new) } }

    private fun missed() { val call = running ?: return; close(); show(null); context?.let { AnrufDienst.missed(it, call.cid, call.name, call.video) } }
    private fun close() { line?.close(); line = null; sound?.close(); sound = null; flush?.cancel(false) }

    /** [told]: the other side still has to learn it. The screen says why, and goes away by itself. */
    private fun finish(why: String, failed: Boolean = false, told: Boolean = true, offer: Boolean = false) {
        close()
        val which = id; id = null
        running?.let { show(it.copy(phase = "vorbei", said = why, offer = offer, camera = false, theirs = false)) }
        which?.let { if (told) account?.phone?.end(it, failed) { word -> farewell.execute { runCatching(word) } } }
        Hub.changed()
        after(if (offer || failed) 12 else 2) { if (running?.phase == "vorbei") show(null) }
    }

    const val DARK = "Die Kamera geht nicht, oder eine andere App benutzt sie gerade"
    const val SOUND_ONLY = "Nur Ton: Die andere Person hat noch eine ältere Version von LiChat"
    const val NO_WAY = "Eure beiden Netze lassen keine direkte Verbindung zu."
}

/**
 * Where the sound is to come out, without Android (Michelle 28.12.: a headset whose voice connection does not come about vanished and
 * came back for ever, and the sound jumped with it 27 times in 45 s). By itself it goes to what is plugged in or connected; to Bluetooth
 * not again once that failed, and not away from what a finger chose. What counts is where the sound really is ([really]): on the
 * moto g84 the headset stayed in the list all the while, and only the active device went to and fro every 1.6 s.
 */
internal class Ausgabe {
    var wanted = "ohr"; private set
    private var tapped = false
    private var lame = false          // Bluetooth does not work here: only by a tap
    private var lost = 0
    private var since = 0L
    private var active = -1L          // since when Bluetooth is really used

    private fun set(where: String, at: Long): String { wanted = where; since = at; active = -1; return where }
    private fun dropped(at: Long) { if (at - active > GOOD_MS) lost = 0; active = -1; if (++lost > 1) lame = true }

    /** The system says where it comes out now → where to instead, null: it stays. */
    fun really(where: String, there: List<String>, at: Long): String? {
        if (wanted != "bluetooth") return null
        if (where == "bluetooth") { if (active < 0) active = at; return null }
        if (active < 0) return null          // still being connected
        dropped(at); return if (lame) { tapped = false; set(best(there), at) } else null
    }
    private fun best(there: List<String>) = listOf("kabel", "bluetooth", "ohr", "laut").firstOrNull { it in there && !(it == "bluetooth" && lame) } ?: there.first()

    /** The camera is on: from the ear to the loudspeaker, unless a finger chose. null: it stays. */
    fun watching(there: List<String>, at: Long): String? = if (!tapped && wanted == "ohr" && "laut" in there) set("laut", at) else null
    fun begin(there: List<String>, at: Long) = set(best(there), at)
    fun tap(where: String, at: Long): String { tapped = true; if (where == "bluetooth") { lame = false; lost = 0 }; return set(where, at) }

    /** → where to now, null: it stays. */
    fun came(new: List<String>, at: Long): String? = when {
        "kabel" in new && wanted != "kabel" -> { tapped = false; set("kabel", at) }          // plugging in is a choice as well
        "bluetooth" in new && !tapped && !lame && wanted !in listOf("kabel", "bluetooth") -> set("bluetooth", at)
        else -> null
    }
    fun left(there: List<String>, at: Long): String? {
        if (wanted in there) return null
        if (wanted == "bluetooth") { if (active >= 0) dropped(at); if (at - since < SOON_MS) lame = true }
        tapped = false; return set(best(there), at)
    }
    /** It did not come about, or fell silent. */
    fun failed(there: List<String>, at: Long): String { if (wanted == "bluetooth") lame = true; tapped = false; return set(best(there), at) }

    companion object { const val SOON_MS = 10_000L; const val PATIENCE_MS = 6_000L; const val GOOD_MS = 30_000L }
}

/** The phone's side of the sound: where it comes out, nobody else plays meanwhile, and dark at the ear. Everything on the call's thread ([later]). */
private class Ton(private val context: Context, private val later: (Long, () -> Unit) -> Unit, private val changed: () -> Unit, private val held: (Boolean) -> Unit) {
    private val audio = context.getSystemService(AudioManager::class.java)
    private val before = audio.mode
    private val choice = Ausgabe()
    private var tries = 0
    private var sco = false                   // up to Android 11
    private var closed = false
    private fun at() = android.os.SystemClock.elapsedRealtime()
    /** Where it really comes out: a headset is chosen at once, but its voice connection takes a moment or fails. */
    val now: String get() = if (Build.VERSION.SDK_INT >= 31) audio.communicationDevice?.let(::name) ?: choice.wanted else if (choice.wanted == "bluetooth" && !sco) there().first() else choice.wanted
    val coming: String? get() = choice.wanted.takeIf { it == "bluetooth" && now != it }
    private val dark = context.getSystemService(PowerManager::class.java)?.takeIf { it.isWakeLockLevelSupported(PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK) }
        ?.newWakeLock(PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK, "LiChat:Anruf")?.apply { setReferenceCounted(false) }
    private val awake = context.getSystemService(PowerManager::class.java)?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "LiChat:Gespraech")?.apply { setReferenceCounted(false) }
    /** A call on the mobile network in between: neither side of ours is heard until it is over. */
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE)
        .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
        .setOnAudioFocusChangeListener { if (it == AudioManager.AUDIOFOCUS_GAIN) { audio.mode = AudioManager.MODE_IN_COMMUNICATION; held(false) } else if (it != AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK) held(true) }
        .build()
    private val devices = object : android.media.AudioDeviceCallback() {
        override fun onAudioDevicesAdded(added: Array<out AudioDeviceInfo>) { val names = added.mapNotNull(::name); later(0) { choice.came(names.filter { it in there() }, at())?.let(::use); changed() } }
        override fun onAudioDevicesRemoved(removed: Array<out AudioDeviceInfo>) = later(0) { choice.left(there(), at())?.let(::use); settle() }
    }
    private val really: Any? = if (Build.VERSION.SDK_INT >= 31) AudioManager.OnCommunicationDeviceChangedListener { d -> really(d?.let(::name) ?: "") } else null
    private val scoSays = object : android.content.BroadcastReceiver() {
        override fun onReceive(c: Context, i: android.content.Intent) { val on = i.getIntExtra(AudioManager.EXTRA_SCO_AUDIO_STATE, -1) == AudioManager.SCO_AUDIO_STATE_CONNECTED; later(0) { sco = on; really(if (on) "bluetooth" else "ohr") } }
    }

    @Suppress("DEPRECATION")
    fun open() {
        audio.requestAudioFocus(focus)
        audio.mode = AudioManager.MODE_IN_COMMUNICATION
        awake?.acquire(6 * 3600_000L)
        if (Build.VERSION.SDK_INT >= 31) audio.addOnCommunicationDeviceChangedListener({ later(0) { it.run() } }, really as AudioManager.OnCommunicationDeviceChangedListener)
        else context.registerReceiver(scoSays, android.content.IntentFilter(AudioManager.ACTION_SCO_AUDIO_STATE_UPDATED))
        use(choice.begin(there(), at())); settle()
        audio.registerAudioDeviceCallback(devices, android.os.Handler(android.os.Looper.getMainLooper()))
    }

    fun watching() { choice.watching(there(), at())?.let { use(it); settle() } }
    fun tapped(where: String) { if (where in there()) { use(choice.tap(where, at())); settle() } }

    /** After every change: the screen goes dark only where it really is at the ear, and a headset has a few seconds to answer. */
    private fun settle() {
        if (closed) return
        if (now == "ohr") dark?.acquire(6 * 3600_000L) else dark?.let { if (it.isHeld) it.release() }
        changed()
    }

    /** Each change as it came, not what is true by the time it is looked at: a short one would be missed. */
    private fun really(where: String) {
        if (closed) return
        val waiting = where != "bluetooth" && choice.wanted == "bluetooth"
        choice.really(where, there(), at())?.let(::use) ?: run { if (waiting && !patient) patience() }
        settle()
    }

    /** A headset has a few seconds from the choice on, and once more when it fell silent. */
    private var patient = false
    private fun patience() { val mine = ++tries; patient = true; later(Ausgabe.PATIENCE_MS) { if (mine == tries) { patient = false; if (coming != null) { use(choice.failed(there(), at())); settle() } } } }

    private var tone: android.media.ToneGenerator? = null
    /** „Tuut“ while it rings over there. */
    fun ring(on: Boolean) {
        tone?.release(); tone = null
        if (on) tone = runCatching { android.media.ToneGenerator(AudioManager.STREAM_VOICE_CALL, 50).apply { startTone(android.media.ToneGenerator.TONE_SUP_RINGTONE) } }.getOrNull()          // none left: silent, but it rings
    }

    private fun name(d: AudioDeviceInfo) = when (d.type) {
        AudioDeviceInfo.TYPE_BUILTIN_EARPIECE -> "ohr"
        AudioDeviceInfo.TYPE_BUILTIN_SPEAKER -> "laut"
        AudioDeviceInfo.TYPE_WIRED_HEADSET, AudioDeviceInfo.TYPE_WIRED_HEADPHONES, AudioDeviceInfo.TYPE_USB_HEADSET -> "kabel"
        AudioDeviceInfo.TYPE_BLUETOOTH_SCO, AudioDeviceInfo.TYPE_BLE_HEADSET -> "bluetooth"
        else -> null
    }
    private fun all(): List<AudioDeviceInfo> = if (Build.VERSION.SDK_INT >= 31) audio.availableCommunicationDevices else audio.getDevices(AudioManager.GET_DEVICES_OUTPUTS).toList()
    fun there(): List<String> { val names = all().mapNotNull(::name).toSet(); return listOf("ohr", "laut", "kabel", "bluetooth").filter { it in names && !(it == "ohr" && "kabel" in names) }.ifEmpty { listOf("laut") } }

    @Suppress("DEPRECATION")
    private fun use(where: String) {
        if (where == "bluetooth") patience() else { tries++; patient = false }
        if (Build.VERSION.SDK_INT >= 31) { all().firstOrNull { name(it) == where }?.let(audio::setCommunicationDevice) }
        else {
            if (where == "bluetooth") { audio.startBluetoothSco(); audio.isBluetoothScoOn = true } else if (audio.isBluetoothScoOn) { audio.isBluetoothScoOn = false; audio.stopBluetoothSco() }
            audio.isSpeakerphoneOn = where == "laut"
        }
    }

    @Suppress("DEPRECATION")
    fun close() {
        closed = true
        ring(false)
        audio.unregisterAudioDeviceCallback(devices)
        if (Build.VERSION.SDK_INT >= 31) { audio.removeOnCommunicationDeviceChangedListener(really as AudioManager.OnCommunicationDeviceChangedListener); audio.clearCommunicationDevice() }
        else { runCatching { context.unregisterReceiver(scoSays) }; if (audio.isBluetoothScoOn) { audio.isBluetoothScoOn = false; audio.stopBluetoothSco() }; audio.isSpeakerphoneOn = false }
        audio.mode = if (before == AudioManager.MODE_IN_COMMUNICATION) AudioManager.MODE_NORMAL else before
        audio.abandonAudioFocusRequest(focus)
        dark?.let { if (it.isHeld) it.release() }
        awake?.let { if (it.isHeld) it.release() }
    }
}
