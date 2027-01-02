package io.github.veritasx1.lichat.ui

import androidx.activity.compose.BackHandler
import androidx.compose.animation.core.animateFloat
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.layout.boundsInWindow
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInWindow
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.FediLink
import io.github.veritasx1.lichat.core.Masto
import io.github.veritasx1.lichat.core.MastoPerson
import io.github.veritasx1.lichat.core.MastoPhoto
import io.github.veritasx1.lichat.core.fediServer
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/*
 * My own Mastodon account on the screen (3f187e40, docs/MASTODON-SCHNITTSTELLE.md) and the three ways to begin with LiChat – the twin of linux/lichat/masto_view.py.
 * The app talks to the provider itself, no LiChat server is involved. Colours, bubbles and words are those of the bridge (FediView.kt).
 */

const val SERVER_GUIDE = "https://lisoftware.de/lichat/server.html"

@Composable
private fun Small(text: String, modifier: Modifier = Modifier, align: TextAlign = TextAlign.Center) =
    BasicText(text, style = style(15f, 400, palette().secondary).copy(textAlign = align), modifier = modifier)

@Composable
private fun Wrong(text: String?, modifier: Modifier = Modifier) {
    if (text != null) BasicText(text, style = style(15f, 400, palette().red).copy(textAlign = TextAlign.Center), modifier = modifier.semantics { liveRegion = LiveRegionMode.Polite })
}

@Composable
private fun Line(from: Int = 16) = Box(Modifier.padding(start = from.dp).fillMaxWidth().height(0.5.dp).background(palette().separator))

@Composable
internal fun BigButton(text: String, enabled: Boolean = true, modifier: Modifier = Modifier, onClick: () -> Unit) {
    val colors = palette()
    Box(modifier.padding(horizontal = 16.dp, vertical = 8.dp).fillMaxWidth().heightIn(min = 50.dp).clip(RoundedCornerShape(14.dp)).background(if (enabled) colors.mine else colors.fill)
        .clickable(enabled = enabled, role = Role.Button, onClick = onClick).padding(horizontal = 12.dp, vertical = 12.dp), contentAlignment = Alignment.Center) {
        BasicText(text, style = style(17f, 600, if (enabled) colors.onMine else colors.tertiary).copy(textAlign = TextAlign.Center))
    }
}

/** A page of the beginning: „Zurück“, a title, and everything can be scrolled. */
@Composable
internal fun BeginPage(title: String, onBack: (() -> Unit)?, content: @Composable ColumnScope.() -> Unit) {
    val colors = palette()
    if (onBack != null) BackHandler(onBack = onBack)
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime))) {
        BarBox {
            if (onBack != null) Row(Modifier.align(Alignment.CenterStart).padding(start = 4.dp).clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onBack)
                .semantics { contentDescription = "Zurück" }.padding(horizontal = 6.dp, vertical = 10.dp)) { GlyphIcon(Glyph.Back, colors.accent, 24.dp) }
        }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), horizontalAlignment = Alignment.CenterHorizontally) {
            BasicText(title, style = style(28f, 700, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 24.dp).semantics { heading() })
            content()
            Spacer(Modifier.height(24.dp))
        }
    }
}

// ---------------------------------------------------------------------------------------------- the beginning

enum class Beginning { Start, Invitation, Linking, Mastodon, Server, Backup }

@Composable
fun StartScreen(waiting: io.github.veritasx1.lichat.core.WaitingLink.Named? = null, problem: String? = null, onDrop: () -> Unit = {}, onWay: (Beginning) -> Unit) = BeginPage("Willkommen bei LiChat", null) {
    val colors = palette()
    Small("Wie möchtest du anfangen?", Modifier.padding(top = 6.dp, bottom = 18.dp))
    Wrong(problem, Modifier.padding(horizontal = 32.dp).padding(bottom = 14.dp))
    if (waiting != null) Column(Modifier.padding(horizontal = 16.dp).padding(bottom = 18.dp).fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(colors.cell).padding(start = 16.dp, end = 16.dp, top = 14.dp, bottom = 2.dp)) {
        BasicText(waiting.title, style = style(17f, 600, colors.label), modifier = Modifier.semantics { heading() })
        Small(waiting.text, Modifier.padding(top = 4.dp), TextAlign.Start)
        BasicText("Link verwerfen", style = style(17f, 400, colors.accent), modifier = Modifier.clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onDrop).padding(vertical = 12.dp))
    }
    @Composable
    fun Way(glyph: Glyph, title: String, text: String, way: Beginning) = Row(Modifier.fillMaxWidth().clickable(role = Role.Button) { onWay(way) }.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
        GlyphIcon(glyph, colors.accent, 28.dp)
        Column(Modifier.weight(1f).padding(horizontal = 14.dp)) {
            BasicText(title, style = style(17f, 600, colors.label))
            BasicText(text, style = style(15f, 400, colors.secondary), modifier = Modifier.padding(top = 2.dp))
        }
        GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp)
    }
    Section(null) {
        Way(Glyph.Envelope, "Ich habe eine Einladung", "Du hast einen Link oder Code bekommen. Was ihr euch in LiChat schreibt, ist verschlüsselt: Nur ihr könnt es lesen.", Beginning.Invitation)
    }
    // 86741e56: the invitation is what nearly everybody has
    Section("Andere Möglichkeiten") {
        Way(Glyph.Person, "Ich habe einen Mastodon-Account", "Schreib privat mit Leuten auf Mastodon. Das ist unverschlüsselt: Die beteiligten Server können mitlesen.", Beginning.Mastodon)
        Line(58)
        Way(Glyph.Gear, "Eigenen Server einrichten", "Für dich, deine Familie oder deinen Verein. Eine Anleitung führt dich Schritt für Schritt.", Beginning.Server)
    }
    BasicText("Ich nutze LiChat schon auf einem anderen Gerät", style = style(17f, 600, colors.accent).copy(textAlign = TextAlign.Center),
        modifier = Modifier.padding(top = 12.dp).clip(RoundedCornerShape(10.dp)).clickable(role = Role.Button) { onWay(Beginning.Linking) }.padding(horizontal = 24.dp, vertical = 12.dp))
    BasicText("Aus einer Sicherung wiederherstellen", style = style(17f, 600, colors.accent).copy(textAlign = TextAlign.Center),
        modifier = Modifier.clip(RoundedCornerShape(10.dp)).clickable(role = Role.Button) { onWay(Beginning.Backup) }.padding(horizontal = 24.dp, vertical = 12.dp))
    Small("Nichts davon? Frag jemanden mit einem LiChat-Server nach einer Einladung.", Modifier.padding(horizontal = 32.dp, vertical = 14.dp))
}

@Composable
fun ServerScreen(onBack: () -> Unit, onGuide: () -> Unit, onRuns: () -> Unit) = BeginPage("Dein eigener Server", onBack) {
    val colors = palette()
    Small("Der Server stellt eure LiChat-Nachrichten zu. Lesen kann er sie nicht.", Modifier.padding(horizontal = 32.dp).padding(top = 6.dp, bottom = 18.dp))
    @Composable
    fun Needs(title: String, text: String) = Column(Modifier.fillMaxWidth().padding(16.dp)) {
        BasicText(title, style = style(17f, 600, colors.label))
        BasicText(text, style = style(15f, 400, colors.secondary), modifier = Modifier.padding(top = 2.dp))
    }
    Section(null) {
        Needs("Ein Rechner, der immer an ist", "Zum Beispiel ein kleiner Rechner zu Hause oder ein gemieteter Server")
        Line()
        Needs("Eine Adresse im Internet", "Zum Beispiel chat.example. Die Anleitung zeigt, wie du eine bekommst")
    }
    BigButton("Anleitung im Browser öffnen", modifier = Modifier.padding(top = 14.dp), onClick = onGuide)
    TextButton("Mein Server läuft schon", colors.accent, onClick = onRuns)
}

/** Before the browser: which address, and what LiChat may do there afterwards. */
@Composable
fun MastoLoginScreen(typed: String, busy: Boolean, problem: String?, servers: List<String>, onBack: () -> Unit, onBegin: (String) -> Unit) = FediColors { BeginPage("Dein Mastodon-Account", onBack) {
    val colors = palette()
    var address by remember(typed) { mutableStateOf(typed) }
    val keyboard = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    fun go() { if (!busy && address.isNotBlank()) { keyboard?.hide(); onBegin(address) } }
    Small("Wie lautet deine Mastodon-Adresse?", Modifier.padding(top = 6.dp, bottom = 14.dp))
    Section(null) {
        BasicTextField(address, { address = it.replace("\n", "").take(300) }, singleLine = true, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
            keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.None, autoCorrectEnabled = false, keyboardType = KeyboardType.Email, imeAction = ImeAction.Go), keyboardActions = KeyboardActions(onGo = { go() }),
            modifier = Modifier.fillMaxWidth().padding(16.dp).semantics { contentDescription = "Mastodon-Adresse" },
            decorationBox = { inner -> Box { if (address.isEmpty()) BasicText("Zum Beispiel @erika@mastodon.example", style = style(17f, 400, colors.placeholder)); inner() } })
        // the server alone is enough; only from the list that came with the app
        val word = address.substringAfterLast('@').trim().lowercase()
        val fitting = if (word.length < 2) emptyList() else servers.filter { it.startsWith(word) && it != word }.take(3)
        for (server in fitting) {
            Line()
            BasicText(server, style = style(17f, 400, colors.accent), modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { address = address.trimEnd().dropLast(word.length) + server }.padding(horizontal = 16.dp, vertical = 13.dp))
        }
    }
    Wrong(problem, Modifier.padding(horizontal = 32.dp, vertical = 12.dp))
    BigButton(if (busy) "Einen Moment …" else "Im Browser anmelden", !busy && address.isNotBlank(), Modifier.padding(top = 10.dp)) { go() }
    Small("Gleich öffnet sich dein Browser. Dort meldest du dich wie gewohnt an und erlaubst LiChat den Zugriff. Dein Kennwort erfährt LiChat nicht.", Modifier.padding(horizontal = 32.dp, vertical = 8.dp))
    Small(Masto.WARNING, Modifier.padding(horizontal = 32.dp, vertical = 8.dp))
    OpenLine(15f, Modifier.padding(top = 10.dp))
    Small("Dein Server und der andere Server können diese Nachrichten lesen.", Modifier.padding(horizontal = 32.dp, vertical = 4.dp))
} }

// ---------------------------------------------------------------------------------------------- list

private fun said(m: JSONObject) = m.optString("hinweis").let { if (it.isNotEmpty()) "Inhaltswarnung: $it" else m.optString("text").ifBlank { if ((m.optJSONArray("anhaenge")?.length() ?: 0) > 0) { if (m.getJSONArray("anhaenge").optJSONObject(0)?.optString("art") == "bild") "Foto" else "Anhang" } else "" } }

@Composable
internal fun MastoPreview(masto: Masto, cid: String, last: JSONObject?) {
    val colors = palette()
    val draft = masto.draft(cid).trim().split(Regex("\\s+")).joinToString(" ")
    val text = when {
        draft.isNotEmpty() -> buildAnnotatedString { pushStyle(SpanStyle(color = colors.red)); append("Entwurf:"); pop(); append(" $draft") }
        last == null -> AnnotatedString("Noch keine Nachrichten")
        last.optBoolean("zurueckgerufen") -> AnnotatedString("Nachricht gelöscht")
        last.optBoolean("system") -> AnnotatedString(last.optString("text"))
        last.optString("from") == masto.username -> AnnotatedString("Du: " + said(last))
        else -> AnnotatedString(said(last))
    }
    BasicText(text, style = style(15f, 400, colors.secondary), maxLines = 2, overflow = TextOverflow.Ellipsis)
}

fun mastoRequests(masto: Masto): List<FediRequest> = masto.requests.map { cid -> val people = masto.people(cid)
    FediRequest(cid, masto.title(cid), people.joinToString(", ") { it.address }, masto.copied(cid).firstOrNull()?.optLong("at") ?: 0) }

// ---------------------------------------------------------------------------------------------- a new conversation

/** Somebody over there, by the whole address; several make a group whose circle stays as it is. */
@Composable
fun MastoNew(known: List<MastoPerson>, busy: Boolean, problem: String?, onCancel: () -> Unit, onStart: (List<String>) -> Unit) = FediColors {
    val colors = palette()
    var to by remember { mutableStateOf("") }
    val typed = to.split(',', ';', ' ').map { it.trim() }.filter { it.isNotEmpty() }
    Column(Modifier.fillMaxSize().background(colors.background).windowInsetsPadding(WindowInsets.statusBars.union(WindowInsets.ime))) {
        BarBox {
            BasicText("Neue Nachricht", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).semantics { heading() })
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Abbrechen", colors.accent, onClick = onCancel) }
        }
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            BasicText("An:", style = style(17f, 400, colors.secondary))
            BasicTextField(to, { to = it.replace("\n", "").take(1000) }, singleLine = true, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.None, autoCorrectEnabled = false, keyboardType = KeyboardType.Email, imeAction = ImeAction.Go),
                keyboardActions = KeyboardActions(onGo = { if (!busy && typed.isNotEmpty()) onStart(typed) }),
                modifier = Modifier.weight(1f).padding(start = 8.dp).semantics { contentDescription = "An" },
                decorationBox = { inner -> Box { if (to.isEmpty()) BasicText("Eine Adresse, zum Beispiel max@b.example", style = style(17f, 400, colors.placeholder)); inner() } })
        }
        Line(0)
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).windowInsetsPadding(WindowInsets.navigationBars), horizontalAlignment = Alignment.CenterHorizontally) {
            Wrong(problem, Modifier.padding(horizontal = 24.dp, vertical = 10.dp))
            if (typed.isNotEmpty()) BigButton(if (busy) "Wird gesucht …" else "Weiter", !busy) { onStart(typed) }
            val word = to.substringAfterLast(',').trim().trimStart('@').lowercase()
            val fitting = known.filter { it.address !in typed && (word.isEmpty() || word in it.address || word in it.name.lowercase()) }.take(30)
            for (person in fitting) Row(Modifier.fillMaxWidth().clickable(enabled = !busy, role = Role.Button) {
                val before = to.substringBeforeLast(',', "").trim()
                if (before.isEmpty()) onStart(listOf(person.address)) else to = "$before, ${person.address}, "
            }.padding(horizontal = 16.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Avatar(person.name.ifEmpty { person.address }, null, 36.dp)
                Column(Modifier.padding(start = 12.dp)) {
                    BasicText(person.name.ifEmpty { person.address }, style = style(17f, 400, colors.label))
                    if (person.name.isNotEmpty()) BasicText(person.address, style = style(13f, 400, colors.secondary))
                }
            }
            OpenLine(15f, Modifier.padding(top = 20.dp))
            Small("Dein Server und der andere Server können diese Nachrichten lesen.", Modifier.padding(horizontal = 24.dp, vertical = 4.dp))
            Small(FEDI_FIRST, Modifier.padding(horizontal = 24.dp, vertical = 4.dp))
        }
    }
}

// ---------------------------------------------------------------------------------------------- conversation

/** What the screen can do; the work and what goes wrong with it is outside (MastoFlow). */
class MastoActions(val send: (text: String, replyTo: String?, photos: List<MastoPhoto>, failed: () -> Unit) -> Unit = { _, _, _, _ -> }, val edit: (mid: String, text: String, failed: () -> Unit) -> Unit = { _, _, _ -> }, val retry: (String) -> Unit = {}, val unsend: (String) -> Unit = {},
                   val sendAnyway: () -> Unit = {}, val signIn: () -> Unit = {},
                   /** What waits above the input, how many are still being prepared, choosing more and changing them. */
                   val photos: List<MastoPhoto> = emptyList(), val coming: Int = 0, val plus: (() -> Unit)? = null, val stage: (List<MastoPhoto>) -> Unit = {})

@OptIn(ExperimentalFoundationApi::class)
@Composable
fun MastoChat(masto: Masto, cid: String, version: Int, problem: String?, onBack: () -> Unit, onInfo: () -> Unit, actions: MastoActions = MastoActions()) = FediColors {
    val colors = palette()
    val list = remember(version, cid) { masto.copied(cid) }
    val people = remember(version, cid) { masto.people(cid) }
    val title = remember(version, cid) { masto.title(cid) }
    val state = rememberLazyListState()
    val scope = rememberCoroutineScope()
    val clipboard = LocalClipboardManager.current
    val keyboard = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    var shown by remember(cid) { mutableStateOf(emptySet<String>()) }
    var link by remember(cid) { mutableStateOf<FediLink?>(null) }
    var replyTo by remember(cid) { mutableStateOf(masto.draftReply(cid)?.let { mid -> list.firstOrNull { it.optString("mid") == mid && !it.optBoolean("zurueckgerufen") } }) }
    var editing by remember(cid) { mutableStateOf<JSONObject?>(null) }
    var menuFor by remember(cid) { mutableStateOf<JSONObject?>(null) }
    var info by remember(cid) { mutableStateOf<JSONObject?>(null) }
    var unsending by remember(cid) { mutableStateOf<String?>(null) }
    var refused by remember(cid) { mutableStateOf<String?>(null) }
    var strangers by remember(cid) { mutableStateOf<String?>(null) }           // the text that would reach somebody else
    var text by remember(cid) { mutableStateOf(masto.draft(cid)) }
    var gone by remember(cid) { mutableStateOf<String?>(null) }               // went out without the @: the input begins anew, this is no draft
    var uncovered by remember(cid) { mutableStateOf(emptySet<String>()) }     // sensitive pictures I wanted to see
    var looking by remember(cid) { mutableStateOf<Pair<List<Foto>, Int>?>(null) }
    var describing by remember(cid) { mutableStateOf<Int?>(null) }
    var returned by remember(cid) { mutableStateOf(0) }                       // not sent: the input begins anew with it
    val bounds = remember(cid) { mutableMapOf<String, Rect>() }
    val staying = remember(cid) { Staying() }
    LaunchedEffect(cid, replyTo) { masto.setDraftReply(cid, replyTo?.optString("mid")) }
    LaunchedEffect(menuFor) { if (menuFor != null) keyboard?.hide() }
    // follow what is new when I am at the end or wrote it myself
    LaunchedEffect(list.lastOrNull()?.optString("mid")) { if (state.firstVisibleItemIndex <= 2 || list.lastOrNull()?.optString("from") == masto.username) state.animateScrollToItem(0) }
    fun out(typed: String): Boolean {
        val pictures = if (editing == null) actions.photos else emptyList()
        if (editing == null && actions.coming > 0) { refused = "Einen Moment, deine Fotos werden noch vorbereitet."; return false }
        val wrong = masto.wrong(cid, typed, pictures.isNotEmpty() || editing?.has("anhaenge") == true)
        refused = wrong?.message
        if (wrong?.reason == "fremde_erwaehnung") { refused = null; strangers = typed }
        if (wrong != null) return false
        val change = editing
        if (change != null) actions.edit(change.optString("mid"), typed) { if (editing == null) { editing = JSONObject(change.toString()).put("text", typed); text = typed } }       // what was typed is not lost
        else { masto.setDraft(cid, ""); actions.send(typed, replyTo?.optString("mid"), pictures) { masto.setDraft(cid, typed); text = typed; returned++ } }
        editing = null; replyTo = null; text = if (change != null) masto.draft(cid) else ""
        return true
    }
    /** Sensitive, and not wanted yet. Who read the warning and chose „Anzeigen“ has decided for its pictures too. */
    fun covered(m: JSONObject, index: Int, a: JSONObject) = a.optBoolean("heikel") && "${m.optString("mid")} $index" !in uncovered && !(m.optString("hinweis").isNotEmpty() && m.optString("mid") in shown)
    /** The pictures of a message, the tapped one first in sight; what is still covered stays out. */
    fun look(m: JSONObject, index: Int) {
        val mid = m.optString("mid"); val all = m.optJSONArray("anhaenge") ?: return
        val open = (0 until all.length()).filter { i -> all.getJSONObject(i).let { (it.has("vorschau_url") || it.has("lokal")) && !covered(m, i, it) } }
        keyboard?.hide()
        looking = open.map { i -> val a = all.getJSONObject(i); val name = a.optString("lokal").ifEmpty { a.optString("vorschau_url") }
            Foto(JSONObject().put("id", "$mid $i").put("nr", i).put("name", "Foto.jpg").put("mime", "image/jpeg"), von = masto.display(m.optString("from")), zeit = m.optLong("at"), worte = a.optString("alt").trim(), klein = FullImages.cache.get(name)) } to open.indexOf(index).coerceAtLeast(0)
    }
    Box(Modifier.fillMaxSize()) {
        val room = roomHere()
        Column(Modifier.fillMaxSize().then(room.measured).background(colors.background).windowInsetsPadding(WindowInsets.statusBars)) {
            if (!room.crowded) Box(Modifier.fillMaxWidth().background(colors.bar)) {
                Row(Modifier.align(Alignment.CenterStart).padding(start = 4.dp).clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClick = onBack).semantics { contentDescription = "Zurück" }
                    .padding(horizontal = 6.dp, vertical = 10.dp)) { GlyphIcon(Glyph.Back, colors.accent, 24.dp) }
                Column(Modifier.align(Alignment.Center).padding(horizontal = 44.dp).clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button, onClickLabel = "Details", onClick = onInfo).padding(vertical = 6.dp, horizontal = 12.dp),
                    horizontalAlignment = Alignment.CenterHorizontally) {
                    if (!room.slim) Avatar(title, null, 36.dp)
                    BasicText(title, style = style(13f, 600, colors.label), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 2.dp))
                    if (people.size == 1 && people[0].name.isNotEmpty()) BasicText(people[0].address, style = style(11f, 400, colors.secondary), maxLines = 1, overflow = TextOverflow.Ellipsis)
                    OpenLine()
                }
                Box(Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(0.5.dp).background(colors.separator))
            }
            LazyColumn(Modifier.weight(1f).fillMaxWidth().padding(horizontal = 12.dp).onGloballyPositioned { staying.list = it.boundsInWindow() }, state = state, reverseLayout = true) {
                item { Spacer(Modifier.height(6.dp)) }
                if (list.isEmpty()) item { Small("Noch keine Nachrichten", Modifier.fillMaxWidth().padding(24.dp)) }
                items(list.size, key = { list[list.size - 1 - it].optString("mid").ifEmpty { "n${list.size - 1 - it}" } }) { row -> RowColumn {
                    val i = list.size - 1 - row
                    val m = list[i]; val before = list.getOrNull(i - 1)
                    val mid = m.optString("mid"); val at = m.optLong("at")
                    if (before == null || at - before.optLong("at") > 3600) BasicText(whenShort(at).let { day -> val time = SimpleDateFormat("HH:mm", Locale.GERMANY).format(Date(at * 1000)); if (day == time) "Heute $time" else "$day $time" },
                        style = style(11f, 600, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(top = 12.dp, bottom = 6.dp))
                    if (m.optBoolean("system")) { BasicText(m.optString("text"), style = style(12f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 6.dp)); return@RowColumn }
                    val mine = m.optString("from") == masto.username
                    if (!mine && people.size > 1 && before?.optString("from") != m.optString("from"))
                        BasicText(masto.display(m.optString("from")), style = style(11f, 400, colors.secondary), modifier = Modifier.padding(start = 12.dp, top = 6.dp))
                    if (m.optBoolean("zurueckgerufen")) {
                        BasicText(if (mine) "Du hast eine Nachricht gelöscht" else "Nachricht gelöscht", style = style(13f, 400, colors.secondary).copy(fontStyle = FontStyle.Italic, textAlign = if (mine) TextAlign.End else TextAlign.Start),
                            modifier = Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 6.dp))
                        return@RowColumn
                    }
                    m.optJSONObject("antwort")?.let { quoted ->
                        val target = list.indexOfFirst { it.optString("mid") == quoted.optString("mid") }
                        Box(Modifier.fillMaxWidth().padding(top = 4.dp), contentAlignment = if (mine) Alignment.CenterEnd else Alignment.CenterStart) {
                            BasicText("↩ ${if (quoted.optString("from") == masto.username) "Du" else masto.display(quoted.optString("from"))}: ${quoted.optString("text")}", style = style(13f, 400, colors.secondary), maxLines = 2, overflow = TextOverflow.Ellipsis,
                                modifier = Modifier.widthIn(max = 260.dp).clip(RoundedCornerShape(12.dp)).border(1.dp, colors.fill, RoundedCornerShape(12.dp))
                                    .clickable(enabled = target >= 0) { scope.launch { state.animateScrollToItem(list.size - target) } }.padding(horizontal = 10.dp, vertical = 5.dp))
                        }
                    }
                    Row(Modifier.fillMaxWidth().padding(vertical = 2.dp), horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start) {
                        FediBubble(m, mine, Modifier.onGloballyPositioned { bounds[mid] = it.boundsInWindow(); staying.at(mid, it, state) }.alpha(if (menuFor?.optString("mid") == mid) 0f else 1f),
                            Modifier.combinedClickable(onClick = {}, onLongClickLabel = "Menü", onLongClick = { menuFor = m }, onDoubleClick = { menuFor = m }),
                            shown = mid in shown, onShown = { staying.hold(mid); shown = if (mid in shown) shown - mid else shown + mid }, onLink = { link = it }) { index, a ->
                            MastoPicture(masto, cid, mid, index, a, covered = covered(m, index, a), onUncover = { uncovered = uncovered + "$mid $index" }, onOpen = { look(m, index) }, onMenu = { menuFor = m }) }
                    }
                    if (m.has("bearbeitet_am")) BasicText("Bearbeitet", style = style(11f, 400, colors.secondary).copy(textAlign = if (mine) TextAlign.End else TextAlign.Start), modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 1.dp))
                    if (mine && m.optString("status") == "fehler") BasicText("Nicht gesendet: ${masto.why(m)}\nErneut senden", style = style(12f, 400, colors.red).copy(textAlign = TextAlign.End),
                        modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { actions.retry(mid) }.padding(start = 48.dp, end = 4.dp, top = 2.dp, bottom = 6.dp))
                    else if (mine) TickLine(m.optString("status") to m.optLong("status_um", at), at) { actions.retry(mid) }
                } }
            }
            Wrong(refused ?: problem, Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp))
            @Composable
            fun Above(title: String, text: String, close: String, onClose: () -> Unit) = Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(3.dp, 32.dp).background(colors.accent))
                Column(Modifier.weight(1f).padding(start = 8.dp)) {
                    BasicText(title, style = style(13f, 600, colors.accent))
                    BasicText(text, style = style(13f, 400, colors.secondary), maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                Box(Modifier.size(44.dp).clip(androidx.compose.foundation.shape.CircleShape).clickable(role = Role.Button, onClick = onClose).semantics { contentDescription = close }, contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, colors.secondary, 16.dp) }
            }
            replyTo?.let { m -> Above("Antwort an ${if (m.optString("from") == masto.username) "dich" else masto.display(m.optString("from"))}", said(m), "Antwort aufheben") { replyTo = null } }
            editing?.let { m -> Above("Nachricht bearbeiten", m.optString("text"), "Bearbeiten abbrechen") { editing = null; refused = null; text = masto.draft(cid) } }
            val closed = remember(version, cid) { if (masto.has(cid)) masto.whyNot(cid) else null }
            if (closed != null) Column(Modifier.fillMaxWidth().windowInsetsPadding(WindowInsets.navigationBars).padding(horizontal = 24.dp, vertical = 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Small(closed)
                if (masto.signedOut) TextButton("Neu anmelden", colors.accent, 600, onClick = actions.signIn)
                else if (masto.stopped) TextButton("Trotzdem wieder senden", colors.accent, onClick = actions.sendAnyway)
            } else {
                val room = remember(text) { masto.room(cid, text) }
                if (text.isNotBlank() && room < 50) BasicText(if (room < 0) "${-room} Zeichen zu viel" else "Noch $room Zeichen", style = style(12f, 600, if (room < 0) colors.red else colors.secondary).copy(textAlign = TextAlign.End),
                    modifier = Modifier.fillMaxWidth().padding(end = 24.dp, top = 4.dp))
                val change = editing
                val tray = if (change != null) AttachmentActions() else AttachmentActions(plus = actions.plus, openStaged = { if (it < actions.photos.size) describing = it },
                    staged = actions.photos.map { Staged(android.net.Uri.EMPTY, it.jpeg) } + List(actions.coming) { Staged(android.net.Uri.EMPTY, null) },
                    unstage = { i -> if (i < actions.photos.size) actions.stage(actions.photos.filterIndexed { n, _ -> n != i }) })
                key(cid, change?.toString(), gone, returned) { InputBar({}, tray, draft = change?.optString("text") ?: masto.draft(cid), onDraft = { now -> if (now != gone) { if (change == null) masto.setDraft(cid, now); if (editing === change) text = now } },
                    fedi = true, takes = ::out) }
            }
        }
        li.material.LiErscheinen(menuFor, li.material.LiAuftrittArt.MENUE) { m ->
            val mine = m.optString("from") == masto.username; val mid = m.optString("mid"); val sent = mine && m.optString("masto_id").isNotEmpty()
            MessageMenu(m, null, mine, bounds[mid], { FediBubble(m, mine, shown = mid in shown, maxLines = 6) { index, a -> MastoPicture(masto, cid, mid, index, a, covered = covered(m, index, a)) } }, onReact = {}, onReply = { editing = null; replyTo = m; menuFor = null },
                onCopy = { clipboard.setText(AnnotatedString(m.optString("text"))); menuFor = null }, onClose = { menuFor = null },
                // changing it over there would drop a poll or a quote
                onEdit = if (sent && masto.editable(m)) ({ replyTo = null; editing = m; text = m.optString("text"); menuFor = null }) else null,
                onUnsend = if (sent) ({ unsending = mid; menuFor = null }) else null, onInfo = if (mine) ({ info = m; menuFor = null }) else null,
                onWeb = masto.link(cid, mid)?.let { url -> { link = FediLink("datei", url, ""); menuFor = null } })
        }
        info?.let { m -> MastoInfo(m) { info = null } }
        // Gone over there at once and for good: asked first, like everything that cannot be taken back.
        unsending?.let { mid -> SureCard("Nachricht zurückziehen?", "Dein Mastodon-Server löscht sie sofort. Das lässt sich nicht rückgängig machen. Andere Server können sie trotzdem behalten.",
            "Zurückziehen", { unsending = null }) { unsending = null; actions.unsend(mid) } }
        describing?.let { i -> val photo = actions.photos.getOrNull(i)
            if (photo == null) describing = null
            else MastoWords(photo, masto.mostWords, { describing = null }) { words -> actions.stage(actions.photos.mapIndexed { n, p -> if (n == i) p.saying(words) else p }); describing = null } }
        strangers?.let { typed ->
            val names = masto.strangers(cid, typed)
            TonCard("Nur für dieses Gespräch?", { strangers = null }) {
                BasicText("Mit ${names.joinToString(" und ") { "„$it“" }} ginge die Nachricht auch an ${if (names.size == 1) "diese Person" else "diese Personen"}.", style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(vertical = 12.dp))
                Choices(Modifier) {
                    TextButton("Abbrechen", colors.accent) { strangers = null }
                    TextButton("Ohne @ senden", colors.accent, 600) {
                        strangers = null
                        if (out(masto.withoutStrangers(cid, typed))) gone = typed
                    }
                }
            }
        }
        link?.let { LinkCheck(it.url, onCancel = { link = null }, title = "Im Browser öffnen?", note = "${fediServer(it.url)} erfährt dabei deine Internet-Adresse.") }
        li.material.LiErscheinen(looking, li.material.LiAuftrittArt.ZOOM) { (photos, first) -> BackHandler { looking = null }; Fotoansicht(photos, first, laden = { masto.picture(cid, it.getString("id").substringBefore(' '), it.getInt("nr"), whole = true) }, onClose = { looking = null }) }
    }
}

/** The list hangs on its lower end. What unfolds in it is to grow downwards all the same: its top stays where it was tapped, and only gives way as far as the rest needs to be seen. */
private class Staying {
    var list: Rect = Rect.Zero
    private val tops = mutableMapOf<String, Float>(); private var held: String? = null; private var top = 0f
    fun hold(mid: String) { tops[mid]?.let { held = mid; top = it } }
    fun at(mid: String, there: androidx.compose.ui.layout.LayoutCoordinates, state: androidx.compose.foundation.lazy.LazyListState) {
        val y = there.positionInWindow().y; tops[mid] = y
        if (mid != held || kotlin.math.abs(top - y) <= 1) return
        held = null
        state.dispatchRawDelta(minOf(top, maxOf(list.top, list.bottom - there.size.height)) - y)
    }
}

private val loading = kotlinx.coroutines.Dispatchers.IO.limitedParallelism(3)

/** A picture in its bubble. Its place has its size from the start, so nothing jumps; what the sender marked as sensitive is loaded only after a tap. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun MastoPicture(masto: Masto, cid: String, mid: String, index: Int, a: JSONObject, covered: Boolean, onUncover: (() -> Unit)? = null, onOpen: () -> Unit = {}, onMenu: () -> Unit = {}) {
    val colors = palette()
    val name = a.optString("lokal").ifEmpty { a.optString("vorschau_url") }; val words = a.optString("alt").trim()
    var image by remember(mid, index) { mutableStateOf(FullImages.cache.get(name)) }
    var failed by remember(mid, index) { mutableStateOf<String?>(null) }
    var again by remember(mid, index) { mutableStateOf(0) }
    LaunchedEffect(name, covered, again) {
        if (covered) return@LaunchedEffect
        FullImages.cache.get(name)?.let { image = it; failed = null; return@LaunchedEffect }
        failed = null
        val got = kotlinx.coroutines.withContext(loading) { runCatching { FullImages.decode(masto.picture(cid, mid, index)) } }
        got.getOrNull()?.let { image = it; FullImages.cache.put(name, it) }
        if (image == null) failed = (got.exceptionOrNull() as? io.github.veritasx1.lichat.core.LiChatException)?.message ?: "Das Bild lässt sich gerade nicht laden."
    }
    val wide = a.optInt("breite", 4).coerceAtLeast(1); val high = a.optInt("hoehe", 3).coerceAtLeast(1); val scale = minOf(260f / wide, 320f / high)
    val picture = image.takeIf { !covered }
    val said = when { covered -> "Foto mit heiklem Inhalt anzeigen"; picture != null -> if (words.isEmpty()) "Foto" else "Foto: $words"; failed != null -> "$failed Noch einmal versuchen"; else -> "Foto wird geladen" }
    Box(Modifier.size((wide * scale).coerceAtLeast(80f).dp, (high * scale).coerceAtLeast(60f).dp).clip(RoundedCornerShape(18.dp)).background(colors.fill)
        .then(if (onUncover == null) Modifier else Modifier.combinedClickable(role = Role.Button, onLongClickLabel = "Menü", onLongClick = onMenu) { if (covered) onUncover() else if (picture != null) onOpen() else if (failed != null) again++ })
        .semantics(mergeDescendants = true) { contentDescription = said }, contentAlignment = Alignment.Center) {
        if (picture != null) androidx.compose.foundation.Image(picture, null, Modifier.fillMaxSize(), contentScale = androidx.compose.ui.layout.ContentScale.Crop)
        else if (covered) Told("Heikler Inhalt\nAnzeigen") else if (failed != null) Told("$failed\nNoch einmal versuchen") else Coming()
    }
}

/** Inside a picture that is not there: as small as its place, a screen reader hears it from the place itself. */
@Composable
private fun Told(text: String) = BasicText(text, style = style(13f, 600, palette().secondary).copy(textAlign = TextAlign.Center), overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(8.dp).clearAndSetSemantics {})

/** While it comes: a light runs over its place (Olaf 25.10.). */
@Composable
private fun Coming() {
    val run = androidx.compose.animation.core.rememberInfiniteTransition(label = "bild").animateFloat(-0.5f, 1.5f,
        androidx.compose.animation.core.infiniteRepeatable(androidx.compose.animation.core.tween(1300)), label = "bild")
    val light = palette().background
    Box(Modifier.fillMaxSize().drawBehind {
        val at = size.width * if (TypingAnimation.running) run.value else 0.5f; val half = size.width * 0.35f
        drawRect(androidx.compose.ui.graphics.Brush.horizontalGradient(listOf(light.copy(alpha = 0f), light.copy(alpha = 0.6f), light.copy(alpha = 0f)), at - half, at + half))
    })
}

/** What somebody hears who cannot see the picture. */
@Composable
private fun MastoWords(photo: MastoPhoto, most: Int, onClose: () -> Unit, onDone: (String) -> Unit) = TonCard("Bildbeschreibung", onClose) {
    val colors = palette()
    var words by remember { mutableStateOf(photo.alt) }
    val small = remember(photo) { FullImages.decode(photo.jpeg, 600) }
    Column(Modifier.verticalScroll(rememberScrollState()), horizontalAlignment = Alignment.CenterHorizontally) {
        small?.let { androidx.compose.foundation.Image(it, null, Modifier.padding(top = 12.dp).heightIn(max = 160.dp).clip(RoundedCornerShape(12.dp))) }
        BasicText("Für Menschen, die das Foto nicht sehen können.", style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(vertical = 10.dp))
        BasicTextField(words, { words = it.take(most) }, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent), keyboardOptions = KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.Sentences),
            modifier = Modifier.fillMaxWidth().heightIn(min = 72.dp, max = 160.dp).clip(RoundedCornerShape(10.dp)).background(colors.fill).padding(10.dp).semantics { contentDescription = "Bildbeschreibung" })
        Choices(Modifier.padding(top = 8.dp)) {
            TextButton("Abbrechen", colors.accent, onClick = onClose)
            TextButton("Fertig", colors.accent, 600) { onDone(words.trim()) }
        }
    }
}

@Composable
private fun MastoInfo(m: JSONObject, onClose: () -> Unit) {
    val colors = palette()
    BackHandler(onBack = onClose)
    val format = SimpleDateFormat("dd.MM.yyyy, HH:mm", Locale.GERMANY)
    Column(Modifier.fillMaxSize().nothingBehind().background(colors.grouped).windowInsetsPadding(WindowInsets.systemBars)) {
        BarBox {
            BasicText("Info", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).semantics { heading() })
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = onClose) }
        }
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState())) {
            Section(null, footer = Masto.ONLY_SENT) {
                Column(Modifier.padding(16.dp)) {
                    BasicText(when (m.optString("status")) { "wartet" -> "Wird gesendet"; "fehler" -> "Nicht gesendet"; else -> "Gesendet  " + format.format(Date(m.optLong("status_um", m.optLong("at")) * 1000)) }, style = style(17f, 400, colors.label))
                    m.optLong("bearbeitet_am").takeIf { it > 0 }?.let { BasicText("Bearbeitet  " + format.format(Date(it * 1000)), style = style(15f, 400, colors.secondary)) }
                }
            }
        }
    }
}

/** Behind the name of the conversation. */
@Composable
fun MastoDetails(masto: Masto, cid: String, version: Int, failed: String?, onFailedSeen: () -> Unit, onBack: () -> Unit, onMute: (Boolean) -> Unit, onBlock: (String, Boolean) -> Unit, onDelete: () -> Unit, onTone: (Boolean) -> Unit = {}, onArchive: (Boolean) -> Unit = {}) = FediColors {
    val colors = palette()
    val people = remember(version, cid) { masto.people(cid) }
    val blocked = remember(version) { masto.blocked.keys }
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars)) {
        BarBox { Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = onBack) } }
        FailedNote(failed, onFailedSeen)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).windowInsetsPadding(WindowInsets.navigationBars)) {
            Column(Modifier.fillMaxWidth().padding(horizontal = 24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Avatar(masto.title(cid), null, 88.dp)
                BasicText(masto.title(cid), style = style(22f, 600, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 10.dp, bottom = 2.dp))
                for (p in people) SelectionContainer { BasicText(if (people.size > 1 && p.name.isNotEmpty()) "${p.name}: ${p.address}" else p.address, style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center)) }
                OpenLine(13f, Modifier.padding(top = 8.dp))
                BasicText("Dein Server und ${if (people.size > 1) "die anderen Server" else "der andere Server"} können diese Nachrichten lesen. Den Namen hat jede Person selbst gewählt, verlass dich auf die Adresse." +
                    if (people.size > 1) " Wer dabei ist, steht fest. Mit anderen beginnt ein neues Gespräch." else "",
                    style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 4.dp, bottom = 20.dp))
            }
            Section(null, modifier = Modifier.padding(bottom = 24.dp)) {
                SwitchRow("Mitteilungen stummschalten", remember(version, cid) { masto.muted(cid) }, onMute)
                Line()
                ToneRow("Mitteilungston", io.github.veritasx1.lichat.Toene.said(androidx.compose.ui.platform.LocalContext.current, remember(version, cid) { masto.tone(cid) }, people.size > 1)) { onTone(people.size > 1) }
                Line()
                SwitchRow("Archivieren", remember(version, cid) { masto.archived(cid) }, onArchive)
                for (p in people) {
                    Line()
                    BasicText(p.address + if (p.address in blocked) " nicht mehr blockieren" else " blockieren", style = style(17f, 400, colors.red),
                        modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { onBlock(p.address, p.address !in blocked) }.padding(16.dp))
                }
                Line()
                BasicText("Gespräch löschen", style = style(17f, 400, colors.red), modifier = Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onDelete).padding(16.dp))
            }
        }
    }
}

// ---------------------------------------------------------------------------------------------- settings

/** In the settings: my account over there, or the way to it. */
@Composable
fun MastoSection(masto: Masto?, version: Int, busy: Boolean, onSignIn: () -> Unit, onLeave: () -> Unit, onUnblock: (String) -> Unit) {
    val colors = palette()
    if (masto == null) {
        Section("MASTODON", footer = "Hast du einen Account bei Mastodon, kannst du deine privaten Nachrichten von dort auch hier lesen und schreiben. Sie sind unverschlüsselt.") {
            BasicText("Mit Mastodon-Account anmelden …", style = style(17f, 400, colors.accent), modifier = Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onSignIn).padding(16.dp))
        }
        return
    }
    val blocked = remember(version) { masto.blocked.keys.sorted() }
    Section("MASTODON", footer = if (masto.signedOut) "Dieses Gerät ist dort abgemeldet. Deine Gespräche bleiben hier lesbar." else "Private Nachrichten aus diesem Account stehen in deiner Liste. Sie sind unverschlüsselt.") {
        Column(Modifier.fillMaxWidth().padding(16.dp)) {
            BasicText(masto.me.name.ifEmpty { masto.me.address }, style = style(17f, 600, colors.label))
            if (masto.me.name.isNotEmpty()) BasicText(masto.me.address, style = style(15f, 400, colors.secondary))
        }
        for (whom in blocked) {
            Line()
            Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    BasicText(whom, style = style(17f, 400, colors.label))
                    BasicText("Blockiert", style = style(13f, 400, colors.secondary))
                }
                TextButton("Zulassen", colors.accent, enabled = !busy) { onUnblock(whom) }
            }
        }
        if (masto.signedOut) { Line(); BasicText("Neu anmelden …", style = style(17f, 400, colors.accent), modifier = Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onSignIn).padding(16.dp)) }
        Line()
        BasicText("Vom Mastodon-Account abmelden …", style = style(17f, 400, colors.red), modifier = Modifier.fillMaxWidth().clickable(enabled = !busy, role = Role.Button, onClick = onLeave).padding(16.dp))
    }
}

/** The settings while there is no LiChat account: only what there is something of. */
@Composable
fun MastoOnlySettings(masto: Masto, version: Int, busy: Boolean, failed: String?, onFailedSeen: () -> Unit, onBack: () -> Unit, look: String, onLook: () -> Unit, preview: Boolean, onPreview: (Boolean) -> Unit,
                      lock: Boolean, lockPossible: Boolean, onLock: (Boolean) -> Unit, updates: Boolean?, onUpdates: (Boolean) -> Unit, previews: Boolean = false, onPreviews: (Boolean) -> Unit = {}, updateRow: @Composable () -> Unit = {}, appVersion: String,
                      onSignIn: () -> Unit, onLeave: () -> Unit, onUnblock: (String) -> Unit, onJoin: () -> Unit, onTone: (group: Boolean) -> Unit = {}) {
    val colors = palette()
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars)) {
        BarBox {
            BasicText("Einstellungen", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = onBack) }
        }
        FailedNote(failed, onFailedSeen)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).windowInsetsPadding(WindowInsets.navigationBars)) {
            MastoSection(masto, version, busy, onSignIn, onLeave, onUnblock)
            Section("LICHAT", footer = "Mit einer Einladung schreibst du in LiChat auch verschlüsselt. Dein Mastodon-Account bleibt daneben bestehen.") {
                BasicText("LiChat-Account dazu anlegen …", style = style(17f, 400, colors.accent), modifier = Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onJoin).padding(16.dp))
            }
            Spacer(Modifier.height(20.dp))
            Section(null) {
                Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onLook).padding(horizontal = 16.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
                    BasicText("Darstellung", style = style(17f, 400, colors.label))
                    BasicText(look, style = style(17f, 400, colors.secondary).copy(textAlign = TextAlign.End), modifier = Modifier.weight(1f).padding(horizontal = 8.dp))
                    GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp)
                }
            }
            Section("MITTEILUNGEN", footer = "Aus: Die Mitteilung sagt nur „Neue Nachricht“. An: Absender und Text stehen auch auf dem Sperrbildschirm.") { SwitchRow("Absender und Text zeigen", preview, onPreview); GeneralToneRows(onTone) }
            if (lockPossible) Section("APP-SPERRE", footer = "LiChat öffnet sich dann nur mit der Displaysperre des Handys. Mitteilungen zeigen keinen Inhalt.") { SwitchRow("LiChat sperren", lock, onLock) }
            if (updates != null) Section("UPDATES", footer = "LiChat $appVersion. Fragt nur lisoftware.de nach der neuesten Version, ohne Kennung.\n\n$PREVIEWS") {
                SwitchRow("Automatisch nach Updates suchen", updates, onUpdates)
                Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                SwitchRow("Vorschau-Versionen anbieten", previews, onPreviews)
                Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                updateRow()
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

/** A question with two or three answers, over everything. */
@Composable
fun MastoCard(title: String, text: String, problem: String?, busy: Boolean, answers: List<Pair<String, () -> Unit>>, close: String = "Abbrechen", onClose: () -> Unit) = TonCard(title, onClose) {
    val colors = palette()
    Column(Modifier.verticalScroll(rememberScrollState()), horizontalAlignment = Alignment.CenterHorizontally) {
        BasicText(text, style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(vertical = 12.dp))
        Wrong(problem, Modifier.padding(bottom = 8.dp))
        for ((label, go) in answers) TextButton(label, colors.accent, 600, enabled = !busy, onClick = go)
        TextButton(close, colors.accent, onClick = onClose)
    }
}
