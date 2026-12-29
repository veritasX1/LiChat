package io.github.veritasx1.lichat

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Handler
import android.os.Looper
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.Masto
import io.github.veritasx1.lichat.core.MastoPhoto
import io.github.veritasx1.lichat.ui.*
import java.util.concurrent.Executors

/** So often an open conversation is compared with what is over there. */
internal var LOOK_MS = 60_000L

/**
 * What happens around my Mastodon account (3f187e40): signing in through the browser, asking back, and the work behind the screens of ui/MastoView.kt.
 * It has its own threads: a slow provider never holds up LiChat, and fetching never holds up sending.
 */
class MastoFlow(private val context: Context, private val vault: KeyVault) {
    private companion object {
        val doing = Executors.newSingleThreadExecutor()!!
        val disk = Executors.newSingleThreadExecutor()!!                // never waits for the net: what was written or chosen is safe at once
        val fetching = Executors.newSingleThreadExecutor()!!
        val main = Handler(Looper.getMainLooper())
    }

    var busy by mutableStateOf(false)
        private set
    var problem by mutableStateOf<String?>(null)
    /** The sign-in is on the screen, over whatever is there. */
    var signingIn by mutableStateOf(false)
    var typed by mutableStateOf("")
        private set
    /** Signed in, but as somebody else than typed or than before: nothing happens until the person has said yes. */
    var asked by mutableStateOf<Masto?>(null)
        private set
    /** Over everything: „abmelden“, „blockieren:<address>“, „loeschen:<cid>“. */
    var card by mutableStateOf<String?>(null)
    /** The provider could not be reached while leaving: leaving only here is offered. */
    private var onlyHere by mutableStateOf(false)
    private var waiting = false
    private val folder get() = Hub.mastoFolder(context)

    init {
        val all = Masto.all(folder, vault).sortedBy { it.since }
        val other = all.lastOrNull()?.takeIf { all.size > 1 || it.otherThanTyped != null }
        if (other != null) asked = other
        // Android may have ended LiChat while the browser was open: the same page is there again
        else Masto.pending(folder, vault)?.let { typed = it.typed; signingIn = true; waiting = true }
    }

    private fun <T> run(on: java.util.concurrent.Executor, job: () -> T, done: (T?, Throwable?) -> Unit) = on.execute {
        val result = runCatching(job)
        main.post { done(result.getOrNull(), result.exceptionOrNull()) }
    }
    private fun words(e: Throwable?) = e?.let { (it as? LiChatException)?.message ?: "Das hat nicht geklappt. Bitte versuch es noch einmal." }

    fun open(address: String = "") { problem = null; typed = address.ifEmpty { typed }; signingIn = true }
    fun close() { signingIn = false; waiting = false; problem = null; typed = ""; run(doing, { Masto.cancel(folder) }) { _, _ -> } }

    fun begin(address: String) {
        if (busy) return
        busy = true; problem = null; typed = address
        run(doing, { Masto.begin(folder, address, vault) }) { login, e ->
            busy = false; problem = words(e)
            if (login == null || !signingIn) return@run
            waiting = true
            if (runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(login.url)).addCategory(Intent.CATEGORY_BROWSABLE)) }.isFailure) problem = "Auf diesem Handy ist kein Browser eingerichtet. Ohne ihn geht die Anmeldung nicht."
        }
    }

    /** Back in LiChat without an answer from the browser. */
    fun lookedAgain() { if (waiting && signingIn && !busy && problem == null) problem = "Die Anmeldung ist noch nicht fertig." }

    fun returned(address: String) {
        if (busy) return
        busy = true; problem = null; signingIn = true
        run(doing, { Masto.finish(folder, address, vault) }) { account, e ->
            busy = false; problem = words(e)
            if (account == null) return@run
            waiting = false; signingIn = false; typed = ""
            val before = Hub.masto
            if (account.otherThanTyped != null || before != null && before.folder != account.folder) asked = account else use(account)
        }
    }

    private fun use(account: Masto) {
        Hub.masto?.takeIf { it !== account }?.interrupt()
        Hub.masto = account
        Hub.changed()
        runCatching { LiChatService.start(context, vault) }
    }

    fun answer(yes: Boolean) {
        val account = asked ?: return
        busy = true; problem = null
        run(doing, {
            if (yes) { Masto.all(folder, vault).filter { it.folder != account.folder }.forEach { old -> runCatching { old.leave() }.onFailure { old.leave(onlyHere = true) } }; account.confirmed() }
            else runCatching { account.leave() }.onFailure { account.leave(onlyHere = true) }
        }) { _, e ->
            busy = false; asked = null; problem = words(e)
            if (yes) use(account) else { typed = ""; signingIn = Hub.masto == null; Hub.changed() }
        }
    }

    fun work(job: () -> Unit) { problem = null; run(doing, job) { _, e -> problem = words(e); Hub.changed() } }
    fun quietly(job: () -> Unit) = run(fetching, job) { _, _ -> }

    fun start(m: Masto, addresses: List<String>, done: (String) -> Unit) {
        if (busy) return
        busy = true; problem = null
        run(doing, { m.start(addresses.map(m::search)) }) { cid, e -> busy = false; problem = words(e); Hub.changed(); if (cid != null) done(cid) }
    }

    // ---- photos above the input, of the conversation that is open
    private var photos by mutableStateOf("" to emptyList<MastoPhoto>())
    private var coming by mutableStateOf(0)

    private fun stage(m: Masto, cid: String, all: List<MastoPhoto>) { photos = cid to all; run(disk, { m.setDraftPhotos(cid, all) }) { _, e -> if (e != null) problem = words(e) } }

    private fun chosen(m: Masto, cid: String, uris: List<Uri>) {
        if (uris.isEmpty()) return
        val free = m.mostPictures - (if (photos.first == cid) photos.second.size else 0); val taken = uris.take(maxOf(0, free))
        problem = if (taken.size < uris.size) "Dein Anbieter nimmt höchstens ${m.mostPictures} Fotos in einer Nachricht." else null
        coming += taken.size
        for (uri in taken) run(disk, {
            val bytes = context.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: throw LiChatException("Das Foto lässt sich nicht öffnen.")
            MastoPhoto.of(bytes).also { m.setDraftPhotos(cid, m.draftPhotos(cid) + it) }
        }) { photo, e ->
            coming = maxOf(0, coming - 1)
            if (photo == null) problem = (e as? LiChatException)?.message ?: "Das Foto lässt sich nicht öffnen."
            else if (photos.first == cid) photos = cid to photos.second + photo
        }
    }

    private fun send(m: Masto, cid: String, text: String, replyTo: String?, pictures: List<MastoPhoto>, failed: () -> Unit) {
        problem = null
        if (pictures.isNotEmpty()) photos = cid to emptyList()
        run(disk, { m.queue(cid, text, replyTo, pictures) }) { mid, e ->
            if (mid != null) run(doing, { m.deliver(cid, mid) }) { _, _ -> Hub.changed() }          // what went wrong stands under the message
            else { problem = words(e); if (photos.first == cid) { photos = cid to pictures + photos.second; failed() } }
        }
    }

    private fun conversation(m: Masto, cid: String, plus: () -> Unit) = MastoActions(send = { text, replyTo, pictures, failed -> send(m, cid, text, replyTo, pictures, failed) },
        photos = if (photos.first == cid) photos.second else emptyList(), coming = coming, plus = plus, stage = { stage(m, cid, it) },
        edit = { mid, text, failed -> problem = null; run(doing, { m.edit(cid, mid, text) }) { _, e -> problem = words(e); if (e != null) failed(); Hub.changed() } },
        retry = { mid -> problem = null; run(doing, { m.retry(cid, mid) }) { _, _ -> Hub.changed() } }, unsend = { mid -> work { m.unsend(cid, mid) } }, sendAnyway = { work { m.sendAnyway() } }, signIn = { open(m.me.address) })

    fun answerRequest(m: Masto, request: FediRequest, answer: String) {
        when (answer) {
            "annehmen" -> { busy = true; problem = null; run(doing, { m.accept(request.cid) }) { _, e -> busy = false; problem = words(e); Hub.changed() } }
            "loeschen" -> work { m.decline(request.cid) }
            else -> card = "anfrage:" + request.cid
        }
    }

    fun rowAction(m: Masto, cid: String, action: String) = when (action) {
        "anheften" -> work { m.pin(cid, true) }
        "loesen" -> work { m.pin(cid, false) }
        "gelesen" -> work { m.read(cid) }
        "stumm" -> work { m.mute(cid, true) }
        "laut" -> work { m.mute(cid, false) }
        "archivieren" -> { work { m.archive(cid, true) }; Notifications.cancel(context, cid) }
        "ausarchiv" -> work { m.archive(cid, false) }
        else -> card = "loeschen:$cid"
    }

    /** The questions, drawn over the page. */
    @Composable
    fun Cards(go: (Page) -> Unit) {
        val m = Hub.masto
        li.material.LiErscheinen(asked, li.material.LiAuftrittArt.DIALOG) { account ->
            val before = m?.me?.address
            MastoCard("Bist du das?", "Im Browser ist ${account.me.address} angemeldet. " + if (before != null && before != account.me.address)
                "Bisher war es hier $before. Nimmst du das neue Konto, wird das alte abgemeldet, und seine Gespräche verschwinden von diesem Gerät. Bei deinem Anbieter bleiben sie."
                else "Eingegeben hattest du ${account.otherThanTyped ?: "eine andere Adresse"}.", problem, busy, listOf("${account.me.address} verwenden" to { answer(true) })) { if (!busy) answer(false) }
        }
        li.material.LiErscheinen(if (m == null) null else card, li.material.LiAuftrittArt.DIALOG) { which ->
            val what = which.substringAfter(':', "")
            fun shut() { card = null; onlyHere = false; problem = null }
            if (m != null) when (which.substringBefore(':')) {
                "abmelden" -> MastoCard("Vom Mastodon-Konto abmelden?", if (onlyHere) "Dein Mastodon-Server ist nicht zu erreichen, der Zugriff ist dort noch erlaubt. Du kannst dich nur hier abmelden und den Zugriff später dort selbst entziehen: Einstellungen › Konto › Autorisierte Anwendungen."
                    else "LiChat gibt den Zugriff zurück und löscht die Gespräche von diesem Gerät. Bei deinem Anbieter bleiben sie.", problem, busy,
                    listOf((if (onlyHere) "Noch einmal versuchen" else "Abmelden") to { leave(m, false, go) }) + if (onlyHere) listOf("Nur hier abmelden" to { leave(m, true, go) }) else emptyList(), onClose = ::shut)
                "blockieren" -> MastoCard("$what blockieren?", "Das gilt in deinem ganzen Mastodon-Konto, nicht nur in LiChat.", null, busy, listOf("Blockieren" to { shut(); work { m.block(what, true) } }), onClose = ::shut)
                "anfrage" -> MastoCard("Blockieren?", m.people(what).joinToString(", ") { it.address } + "\n\nDas gilt in deinem ganzen Mastodon-Konto, nicht nur in LiChat.", null, busy, listOf("Blockieren" to { shut()
                    work { val who = m.people(what).map { it.address }; who.forEach { m.block(it, true) }; m.decline(what) } }), onClose = ::shut)
                "loeschen" -> MastoCard("Gespräch löschen?", "Es verschwindet von diesem Gerät. Bei deinem Anbieter und bei den anderen bleibt es bestehen. Kommt etwas Neues, erscheint es wieder, ohne das Alte.", null, busy,
                    listOf("Löschen" to { shut(); work { m.deleteChat(what) }; Notifications.cancel(context, what); go(Page.List) }), onClose = ::shut)
            }
        }
    }

    private fun leave(m: Masto, here: Boolean, go: (Page) -> Unit) {
        busy = true; problem = null
        run(doing, { m.leave(onlyHere = here) }) { _, e ->
            busy = false
            if (e == null) { m.visible.forEach { Notifications.cancel(context, it) }; Hub.masto = null; card = null; onlyHere = false; go(Page.List); Hub.changed(); LiChatService.check(context) }
            else onlyHere = true          // the card says what that means
        }
    }

    /** One conversation of it, or what stands behind its name. */
    @Composable
    fun Conversation(m: Masto, page: Page, version: Int, go: (Page) -> Unit) {
        val cid = (page as? Page.Chat)?.cid ?: (page as Page.Info).cid
        LaunchedEffect(version, cid) { if (!m.has(cid) || m.chat(cid).has("geloescht")) go(Page.List) }
        if (page is Page.Info) {
            MastoDetails(m, cid, version, problem, { problem = null }, onBack = { go(Page.Chat(cid)) }, onMute = { on -> work { m.mute(cid, on) } }, onTone = { group -> go(Page.Tone(cid, group)) }, onArchive = { on -> work { m.archive(cid, on) } },
                onBlock = { who, on -> if (on) card = "blockieren:$who" else work { m.block(who, false) } }, onDelete = { card = "loeschen:$cid" })
            return
        }
        LaunchedEffect(m, cid) { quietly { m.load(cid) } }
        LaunchedEffect(m, cid) { photos = cid to emptyList(); run(disk, { m.draftPhotos(cid) }) { there, _ -> if (photos.first == cid && photos.second.isEmpty() && there != null) photos = cid to there } }
        val pick = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(maxOf(2, m.mostPictures))) { chosen(m, cid, it) }
        WhileLookedAt(m, cid, version) { Notifications.cancel(context, cid); if (m.has(cid) && m.unread(cid) > 0) quietly { m.read(cid) } }
        // What the other side takes back or changes is told by nobody: looked for every minute, only while this is on the screen (Michelle 28.12.).
        WhileLookedAt(m, cid, AppLock.locked.value) { while (true) { kotlinx.coroutines.delay(LOOK_MS); if (!AppLock.locked.value) quietly { m.lookOver(cid) } } }
        MastoChat(m, cid, version, problem, onBack = { go(Page.List) }, onInfo = { go(Page.Info(cid)) }, actions = conversation(m, cid) { pick.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) })
    }
}
