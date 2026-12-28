package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.Hub
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.CouplingHint
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Outlives the conversation on the screen: the other side still learns that it is over. */
private val telling = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

/**
 * „… sendet mit Tönen“ (d013c546, core/Hinweis.kt), the sending side: tells the other person before anything sounds or blinks and gives
 * them a moment. It begins as soon as they listen, after [WAIT_MS], with „Jetzt senden“, or at once when nobody can be told.
 */
class Ansage internal constructor(private val account: Account, private val cid: String, private val way: String) {
    /** Light: one looks instead of listening. */
    val sight = way == "licht" || way == "morselicht"
    var waiting by mutableStateOf(false); private set
    var listener by mutableStateOf<String?>(null); private set
    /** Both wanted to at once: this one goes first, mine follows by itself. */
    var before by mutableStateOf<String?>(null); private set
    /** Something is under way right now. */
    internal var active = false
    /** Stopped – a call, another app: nothing is begun any more. */
    internal var ended = false
    @Volatile private var closed = false
    private var hurry = false

    /** [seconds]: about how long it takes. [known]: the other side has been heard already. */
    fun first(seconds: Int, known: Boolean = false, go: () -> Unit) {
        if (waiting) return
        listener = null
        if (known && !account.hints.taken(cid, way) || !Hub.connected.value) return go()          // without a network nobody can be told
        waiting = true; hurry = false
        telling.launch {
            val told = async(Dispatchers.IO) { runCatching { account.hints.begin(cid, way, seconds + WAIT_MS / 1000.0) }.getOrNull() }
            var since = System.nanoTime()
            while (!closed && !ended && !hurry && System.nanoTime() - since < WAIT_MS * 1_000_000) {
                if (told.isCompleted) {
                    val id = told.await() ?: break
                    val first = account.hints.waits(cid)
                    if (first != null) { before = account.display(first); since = System.nanoTime(); delay(100); continue }
                    if (before != null) { before = null; since = System.nanoTime(); launch(Dispatchers.IO) { runCatching { account.hints.renew(cid, id, seconds + WAIT_MS / 1000.0) } } }
                    listener = account.hints.heard(cid, id)?.let(account::display); if (listener != null) break
                }
                delay(50)
            }
            waiting = false; before = null
            if (!closed && !ended) { account.hints.begun(cid); go() }
            val id = told.await() ?: return@launch
            // Until it is over: it has begun within three seconds, or it was refused.
            var begun = active; var last = System.nanoTime(); val from = last
            while (!closed && !ended && (active || !begun && System.nanoTime() - from < 3_000_000_000)) {
                begun = begun || active
                if (listener == null) listener = account.hints.heard(cid, id)?.let(account::display)
                if (System.nanoTime() - last > RENEW_MS * 1_000_000) { last = System.nanoTime(); launch(Dispatchers.IO) { runCatching { account.hints.renew(cid, id, 2.0 * RENEW_MS / 1000) } } }
                delay(100)
            }
            withContext(Dispatchers.IO) { runCatching { account.hints.end(cid, id) } }
            listener = null
        }
    }

    fun now() { hurry = true }
    internal fun close() { closed = true }

    companion object { const val WAIT_MS = 5_000L; private const val RENEW_MS = 60_000L }
}

/** [active]: something is under way; [open]: the microphone or the camera is on – then whoever announces the same way learns at once that they are heard. */
@Composable
fun rememberAnsage(account: Account, cid: String, way: String, active: Boolean, open: Boolean): Ansage {
    val ansage = remember(cid, way) { Ansage(account, cid, way) }
    SideEffect { ansage.active = active; ansage.ended = !active && !open }
    DisposableEffect(ansage) { onDispose { ansage.close() } }
    LaunchedEffect(ansage, open) {
        while (open) {
            withContext(Dispatchers.IO) { runCatching { account.hints.now(cid)?.takeIf { it.way == way }?.let { account.hints.ready(cid, it.id) } } }
            delay(300)
        }
    }
    return ansage
}

/** In the bar while one waits: who is waited for, and the way past it. */
@Composable
fun AnsageZeile(ansage: Ansage, who: String) {
    val colors = palette()
    if (ansage.waiting) Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        BasicText(ansage.before?.let { "$it sendet gerade. Danach bist du dran." } ?: if (ansage.sight) "Wartet, bis $who zusieht …" else "Wartet, bis $who zuhört …", style = style(15f, 400, colors.label), modifier = Modifier.weight(1f).semantics { liveRegion = LiveRegionMode.Polite })
        TextButton("Jetzt senden", colors.accent, 600, onClick = { ansage.now() })
    }
    else ansage.listener?.let { BasicText(if (ansage.sight) "$it sieht zu" else "$it hört zu", style = style(15f, 600, colors.accent), modifier = Modifier.padding(top = 2.dp, bottom = 2.dp).semantics { liveRegion = LiveRegionMode.Polite }) }
}

/** „Max sendet mit Tönen“ – the same words in the conversation and in the notification. */
fun ansageText(name: String, way: String) = when (way) { "licht" -> "$name sendet mit Licht"; "morseton" -> "$name morst mit Ton"; "morselicht" -> "$name morst mit Licht"; else -> "$name sendet mit Tönen" }

/** The listening side: an offer in the conversation. Microphone and camera stay off until the tap; × only puts it away here. */
@Composable
fun AnsageKarte(account: Account, cid: String, version: Int, onListen: (String) -> Unit) {
    var hint by remember(cid) { mutableStateOf<CouplingHint?>(null) }
    var away by remember(cid) { mutableStateOf<String?>(null) }
    LaunchedEffect(cid, version) {
        while (true) { val now = withContext(Dispatchers.IO) { if (account.soundOn) account.hints.now(cid)?.takeIf { account.hints.mine[cid]?.way != it.way } else null }; hint = now; delay(((now ?: break).rest * 1000).toLong() + 50) }
    }
    val shown = hint?.takeIf { it.id != away } ?: return
    val colors = palette()
    Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp).clip(RoundedCornerShape(18.dp)).background(colors.fill).padding(start = 14.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.End) {
        GlyphIcon(when (shown.way) { "licht" -> Glyph.Torch; "ton" -> Glyph.Handset; else -> Glyph.Morse }, colors.accent, 24.dp)
        BasicText(ansageText(account.display(shown.from), shown.way), style = style(15f, 400, colors.label),
            modifier = Modifier.weight(1f).padding(start = 10.dp, top = 12.dp, bottom = 12.dp).semantics { liveRegion = LiveRegionMode.Polite })
        TextButton(if (shown.way == "licht" || shown.way == "morselicht") "Zusehen" else "Zuhören", colors.accent, 600, onClick = { onListen(shown.way) })
        Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button) { away = shown.id }.semantics { contentDescription = "Ausblenden" }, contentAlignment = Alignment.Center) {
            GlyphIcon(Glyph.Close, colors.secondary, 16.dp)
        }
    }
}
