package io.github.veritasx1.lichat.ui

import li.material.liZoomFlaeche
import li.material.liAbdunkeln
import li.material.liBlattFlaeche
import li.material.liDialogFlaeche
import li.material.liMenueFlaeche
import android.graphics.BitmapFactory
import io.github.veritasx1.lichat.bytesOf
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.ui.semantics.customActions
import kotlinx.coroutines.launch
import androidx.compose.foundation.layout.offset
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChange
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.awaitHorizontalTouchSlopOrCancellation
import androidx.compose.foundation.gestures.horizontalDrag
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.content.contentReceiver
import androidx.compose.foundation.content.consume
import androidx.compose.foundation.content.hasMediaType
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.wrapContentHeight
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.systemGestureExclusion
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.zIndex
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.boundsInWindow
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInRoot
import androidx.compose.ui.layout.positionInWindow
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.Masto
import io.github.veritasx1.lichat.core.isMastoId
import io.github.veritasx1.lichat.core.canEndPoll
import io.github.veritasx1.lichat.core.canVote
import io.github.veritasx1.lichat.core.pollResult
import io.github.veritasx1.lichat.core.pollUntold
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

/* The screens, like Messages on iOS 18: the list with the large title „Nachrichten“, a conversation with blue and grey
 * bubbles, „Neue Nachricht“ with „An:“, the details with members and safety code, the settings, the first sign-in. */

// ---------------------------------------------------------------------------------------------- pieces

/** „EM“ for „Erika Mustermann“ and „erika.mustermann@example.org“ – the server is no part of the name. */
fun initials(name: String) = name.substringBefore('@').split('.', '_', '-', ' ').filter { it.isNotEmpty() }.take(2).joinToString("") { it.take(1) }
    .uppercase().ifEmpty { "?" }

/** A round picture: the person's profile picture (end-to-end) or the initials on grey, like Messages. */
@Composable
fun Avatar(name: String, picture: ByteArray?, size: Dp, notes: Boolean = false) {          // [notes]: „Notiz an mich“, by its id – anybody can call a group that
    val colors = palette()
    val bitmap = remember(picture) { picture?.let { io.github.veritasx1.lichat.core.Pictures.small(it, 512)?.asImageBitmap() } }
    Box(Modifier.size(size).clip(CircleShape).background(Brush.verticalGradient(listOf(colors.avatarTop, colors.avatarBottom))),
        contentAlignment = Alignment.Center) {
        if (bitmap != null) Image(bitmap, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
        else if (notes) GlyphIcon(Glyph.Pencil, Color.White, size * 0.5f)
        else BasicText(initials(name), style = style(size.value * 0.4f / androidx.compose.ui.platform.LocalDensity.current.fontScale, 600, Color.White), maxLines = 1, softWrap = false)     // the circle does not grow with the letters
    }
}

/** The app's own icon (two interlocked speech bubbles, tools/symbol.py), rounded like an iOS app icon. */
@Composable
fun AppIcon(size: Dp) {
    Box(Modifier.size(size).clip(RoundedCornerShape(size * 0.225f))
        .background(androidx.compose.ui.res.colorResource(if (palette().dark) io.github.veritasx1.lichat.R.color.symbol_pflaume else io.github.veritasx1.lichat.R.color.symbol_beere)), contentAlignment = Alignment.Center) {
        // 72 of the 108 are what a launcher shows of it
        Image(androidx.compose.ui.res.painterResource(io.github.veritasx1.lichat.R.drawable.ic_launcher_foreground), contentDescription = "LiChat",
            modifier = Modifier.requiredSize(size * 1.5f))
    }
}

/** A bar at the top grows with the letters, or its text buttons are cut off (Michelle 27.12.). */
@Composable
fun barHeight(least: androidx.compose.ui.unit.Dp) = maxOf(least, 22.dp + with(androidx.compose.ui.platform.LocalDensity.current) { 17.sp.toDp() } * 1.3f)

/** The bar on top of a page. Like on iOS its words grow only a little with the phone's letters: with 200 % title and buttons lay on top of each
 *  other (ee7f99c1), and what the page says below grows all the way. */
@Composable
fun BarBox(modifier: Modifier = Modifier, content: @Composable androidx.compose.foundation.layout.BoxScope.() -> Unit) {
    val density = androidx.compose.ui.platform.LocalDensity.current
    androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(density.density, minOf(density.fontScale, 1.2f))) {
        Box(modifier.fillMaxWidth().height(barHeight(52.dp)), content = content)
    }
}

@Composable
fun TextButton(text: String, color: Color, weight: Int = 400, enabled: Boolean = true, onClick: () -> Unit) {
    BasicText(text, style = style(17f, weight, if (enabled) color else palette().tertiary),
        modifier = Modifier.clip(RoundedCornerShape(8.dp)).clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(horizontal = 8.dp, vertical = 11.dp))
}

@Composable
@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
fun IconButton(glyph: Glyph, label: String, color: Color, onLongClick: (() -> Unit)? = null, onClick: () -> Unit) {
    Box(Modifier.size(44.dp).clip(RoundedCornerShape(10.dp)).combinedClickable(role = Role.Button, onLongClick = onLongClick, onClick = onClick)
        .semantics { contentDescription = label }, contentAlignment = Alignment.Center) { GlyphIcon(glyph, color, 24.dp) }
}

@Composable
fun LargeTitle(text: String) {
    BasicText(text, style = style(34f, 700, palette().label), maxLines = 1,
        modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 2.dp, bottom = 6.dp).semantics { heading() })
}

fun whenShort(at: Long): String {
    val then = Calendar.getInstance().apply { timeInMillis = at * 1000 }
    val today = Calendar.getInstance().apply { set(Calendar.HOUR_OF_DAY, 0); set(Calendar.MINUTE, 0); set(Calendar.SECOND, 0) }
    val days = ((today.timeInMillis - then.timeInMillis) / 86_400_000L).toInt() + if (then.before(today)) 1 else 0
    return when {
        days <= 0 -> SimpleDateFormat("HH:mm", Locale.GERMANY).format(Date(at * 1000))
        days == 1 -> "Gestern"
        days < 7 -> SimpleDateFormat("EEEE", Locale.GERMANY).format(Date(at * 1000))
        else -> SimpleDateFormat("dd.MM.yy", Locale.GERMANY).format(Date(at * 1000))
    }
}

/** The messages shown – without those in „Zuletzt gelöscht“ (a0ceee6e). */
private fun messages(chat: JSONObject) = chat.getJSONArray("messages").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }
    .filter { !it.has("geloescht") }

// ---------------------------------------------------------------------------------------------- list

/** What lies over a page: a tap beside its rows ends here and never reaches what is behind (64577c8b). */
internal fun Modifier.nothingBehind() = pointerInput(Unit) { detectTapGestures { } }

/** What just did not work: here, at once, whole and however far the page is scrolled (3fb44499). A tap puts it away. */
@Composable
internal fun FailedNote(text: String?, onSeen: () -> Unit) {
    if (text != null) BasicText(text, style = style(13f, 400, palette().red),
        modifier = Modifier.fillMaxWidth().clickable(onClickLabel = "Hinweis schließen", onClick = onSeen).padding(horizontal = 16.dp, vertical = 8.dp)
            .semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
}

/** [masto]: my own Mastodon account, its conversations stand between the others; without a LiChat account ([account] null) alone. */
@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
fun ChatList(account: Account?, version: Int, seen: Map<String, Int>, problem: String?, unrestricted: Boolean,
             onOpen: (String) -> Unit, onNew: () -> Unit, onSettings: () -> Unit, onUnrestrict: () -> Unit,
             notifying: Boolean = true, onNotifications: () -> Unit = {}, onAction: (String, String) -> Unit = { _, _ -> },
             onShare: (user: String?, sound: Boolean) -> Unit = { _, _ -> }, failed: String? = null, onFailedSeen: () -> Unit = {},
             onRequests: () -> Unit = {}, onJoining: () -> Unit = {}, onStatus: (String) -> Unit = {}, onNewStatus: () -> Unit = {}, onHideStatus: (String) -> Unit = {},
             masto: Masto? = null) {
    val asking = remember(version, account) { account?.let { a -> a.visibleChats().filter { a.lists.question(it) != null }.toSet() }.orEmpty() }
    fun asks(cid: String) = cid in asking
    val colors = palette()
    var query by remember { mutableStateOf("") }
    // Filter like Messages (1f800b4f, a0ceee6e): Alle / Bekannte / Unbekannte / Ungelesen / Zuletzt gelöscht.
    var filter by remember { mutableStateOf("alle") }
    var choosingFilter by remember { mutableStateOf(false) }
    var shareMenu by remember { mutableStateOf(false) }      // long press on „Neue Nachricht“: my own contact (47363330)
    var purging by remember { mutableStateOf<String?>(null) }          // b29a8fec: for good is asked first
    var rowMenu by remember { mutableStateOf<String?>(null) }
    var typingClock by remember { mutableStateOf(0L) }     // „schreibt …“ in the list ends 6 s after the last sign
    androidx.activity.compose.BackHandler(filter == "archiviert") { filter = "alle" }
    val pinned = remember(version, filter) { if (filter == "alle") (account?.let { a -> synchronized(a.lock) { a.pinned() } }.orEmpty() + masto?.pinned().orEmpty()) else emptyList() }
    fun over(cid: String) = masto?.takeIf { isMastoId(cid) }
    fun titleOf(cid: String) = over(cid)?.title(cid) ?: account?.title(cid).orEmpty()
    fun unreadOf(cid: String) = over(cid)?.unread(cid) ?: account?.unread(cid) ?: 0
    fun pictureOf(cid: String) = if (over(cid) != null || account == null) null else account.others(cid).let { others -> if (others.size == 1) account.picture(others[0]) else account.groupPicture(cid) }
    fun openLine(cid: String) = over(cid) != null || account?.fedi?.isFedi(cid) == true
    val all = remember(version, filter) {
        val there = masto?.visible.orEmpty().filter { it !in pinned && masto!!.archived(it) == (filter == "archiviert") && (filter in setOf("alle", "bekannt", "archiviert") || filter == "ungelesen" && masto.unread(it) > 0) }
            .map { cid -> masto!!.copied(cid).let { Triple(cid, it.lastOrNull(), it.size) } }
        if (account == null) there else synchronized(account.lock) {
            account.filtered(filter).filter { it !in pinned }.asSequence().map { cid ->   // without my devices' own group and the pinned
                val chat = account.chat(cid)
                val list = messages(chat)
                Triple(cid, list.lastOrNull(), list.size)
            }.plus(there).sortedByDescending { it.second?.optLong("at") ?: 0 }.toList()
        }
    }
    val archive = remember(version) { (account?.let { a -> synchronized(a.lock) { a.filtered("archiviert") } }.orEmpty() + masto?.let { m -> m.visible.filter { m.archived(it) } }.orEmpty()) }
    // Search: by name and in the texts, on the phone only (nothing is asked of the server). In „Alle“ it finds the pinned and the archived, too.
    val rows = if (query.isBlank()) all else (all + (if (filter == "alle") pinned + archive else emptyList()).map { cid ->
        val list = over(cid)?.copied(cid) ?: synchronized(account!!.lock) { messages(account.chat(cid)) }
        Triple(cid, list.lastOrNull(), list.size)
    }).sortedByDescending { it.second?.optLong("at") ?: 0 }.filter { (cid, _, _) ->
        val q = query.trim().lowercase()
        titleOf(cid).lowercase().contains(q) || (over(cid)?.copied(cid) ?: messages(account!!.chat(cid))).any { io.github.veritasx1.lichat.core.describe(it).lowercase().contains(q) }
    }
    Column(Modifier.fillMaxSize().background(colors.background).windowInsetsPadding(WindowInsets.statusBars)) {
        Row(Modifier.fillMaxWidth().height(barHeight(44.dp)).padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            // the archive is one step further in, as on the iPhone: the way back is where it always is
            if (filter == "archiviert") Row(Modifier.clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button) { filter = "alle" }.padding(end = 8.dp, top = 10.dp, bottom = 10.dp),
                verticalAlignment = Alignment.CenterVertically) {
                GlyphIcon(Glyph.Back, colors.accent, 24.dp)
                BasicText("Nachrichten", style = style(17f, 400, colors.accent))
            } else TextButton("Einstellungen", colors.accent, onClick = onSettings)
            Spacer(Modifier.weight(1f))
            if (account != null) TextButton("Filter", colors.accent) { choosingFilter = true }
            IconButton(Glyph.Compose, "Neue Nachricht", colors.accent, onLongClick = { shareMenu = account != null }, onClick = onNew)
        }
        if (failed != problem) FailedNote(failed, onFailedSeen)
        LazyColumn(Modifier.weight(1f)) {
            item {
                LargeTitle(FILTERS.first { it.first == filter }.second.let { if (filter == "alle") "Nachrichten" else it })
                Row(Modifier.padding(horizontal = 16.dp, vertical = 6.dp).fillMaxWidth().height(36.dp).clip(RoundedCornerShape(10.dp))
                    .background(colors.fill).padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    GlyphIcon(Glyph.Search, colors.secondary, 17.dp)
                    Spacer(Modifier.width(6.dp))
                    BasicTextField(query, { query = it }, singleLine = true, keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.None, autoCorrectEnabled = false), textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
                        modifier = Modifier.weight(1f).semantics { contentDescription = "Suchen" },
                        decorationBox = { inner -> Box { if (query.isEmpty()) BasicText("Suchen", style = style(17f, 400, colors.secondary)); inner() } })
                }
                // Honest about late messages (Michelle Z6): without the exemption Android pauses the connection in Doze.
                if (!notifying) BasicText("Mitteilungen sind aus – neue Nachrichten siehst du nur, wenn du LiChat öffnest. Tipp hier, um sie zu erlauben.",
                    style = style(13f, 400, colors.accent), modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp).clickable(onClick = onNotifications))
                if (!unrestricted) BasicText("Nachrichten können sich verspäten, solange Android LiChat beim Akku einschränkt. Tipp hier, um das zu ändern.",
                    style = style(13f, 400, colors.accent), modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp).clickable(onClick = onUnrestrict))
                if (problem != null) BasicText(problem, style = style(13f, 400, colors.red), modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
            }
            if (account != null && filter == "alle" && query.isBlank() && account.status.shown) item { StatusRow(account, version, onStatus, onNewStatus, onHideStatus) }
            val asking = if (filter == "alle" && query.isBlank()) (account?.let { it.requests.list.size + it.links.joins.size + it.fedi.requests.size } ?: 0) + (masto?.requests?.size ?: 0) else 0
            if (asking > 0) item { RequestsRow(asking, onRequests) }
            val joining = if (filter == "alle" && query.isBlank()) account?.links?.joining.orEmpty() else emptyList()
            if (joining.isNotEmpty()) item { JoiningRow(joining, onJoining) }
            if (pinned.isNotEmpty() && query.isBlank()) item {
                // Pinned as big round pictures, three in a row (206118bf).
                Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp)) {
                    pinned.chunked(3).forEach { row ->
                        Row(Modifier.fillMaxWidth()) {
                            row.forEach { cid ->
                                val title = titleOf(cid)
                                Column(Modifier.weight(1f).clip(RoundedCornerShape(12.dp))
                                    .combinedClickable(onClick = { onOpen(cid) }, onLongClick = { rowMenu = cid }).padding(vertical = 8.dp)
                                    .semantics { contentDescription = "$title, angeheftet" + (if (asks(cid)) ", $WARNS" else "") + (if (openLine(cid)) ", $OPEN_LINE" else "") + if (unreadOf(cid) > 0) ", ungelesen" else "" },
                                    horizontalAlignment = Alignment.CenterHorizontally) {
                                    Box {
                                        Avatar(title, pictureOf(cid), 72.dp, cid == io.github.veritasx1.lichat.core.NOTES)
                                        if (asks(cid)) WarnSign(Modifier.align(Alignment.BottomEnd), 20.dp)
                                        if (unreadOf(cid) > 0) Box(Modifier.align(Alignment.TopStart).size(14.dp).clip(CircleShape).background(colors.accent))
                                    }
                                    BasicText(title, style = style(13f, 400, colors.label).copy(textAlign = TextAlign.Center), maxLines = 1,
                                        overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 4.dp, start = 4.dp, end = 4.dp))
                                    if (openLine(cid)) FediSign(Modifier.padding(top = 2.dp))
                                }
                            }
                            repeat(3 - row.size) { Spacer(Modifier.weight(1f)) }
                        }
                    }
                }
            }
            if (filter == "alle" && query.isBlank() && archive.isNotEmpty()) item { ArchiveRow(archive.count { unreadOf(it) > 0 }) { filter = "archiviert" } }
            if (filter == "archiviert") item {
                BasicText("Hier bleiben Gespräche, auch wenn jemand schreibt. Eine Mitteilung kommt nur, wenn dich jemand in einer Gruppe erwähnt. Anrufe klingeln wie sonst.",
                    style = style(13f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp))
            }
            if (rows.isEmpty() && pinned.isEmpty() && (archive.isEmpty() || filter != "alle" || query.isNotBlank())) item {
                BasicText(if (query.isNotBlank()) "Nichts gefunden" else if (filter == "archiviert") "Nichts archiviert" else "Noch keine Gespräche", style = style(17f, 600, colors.secondary).copy(textAlign = TextAlign.Center),
                    modifier = Modifier.fillMaxWidth().padding(top = 120.dp))
                // f7ee5e73: what to do next, but not under an empty search or archive
                if (query.isBlank() && filter == "alle") BasicText("Tipp oben rechts auf den Stift, um jemandem zu schreiben.",
                    style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(start = 32.dp, end = 32.dp, top = 8.dp))
            }
            items(rows, key = { it.first }) { (cid, last, count) ->
                val title = titleOf(cid)
                val gone = if (filter == "geloescht") account?.deletedWords(cid) else null
                Row(Modifier.fillMaxWidth().combinedClickable(onClick = { if (filter == "geloescht") rowMenu = cid else onOpen(cid) },
                    onLongClick = { rowMenu = cid }).padding(start = 6.dp, end = 16.dp, top = 10.dp, bottom = 10.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(10.dp).clip(CircleShape).background(if (unreadOf(cid) > 0) colors.accent else Color.Transparent))
                    Spacer(Modifier.width(6.dp))
                    Avatar(title, pictureOf(cid), 44.dp, cid == io.github.veritasx1.lichat.core.NOTES)
                    // beside the name – with large letters below it, or nothing would be left of the name
                    val sign = openLine(cid)
                    val below = androidx.compose.ui.platform.LocalDensity.current.fontScale > 1.2f
                    RowColumn(Modifier.weight(1f).padding(start = 12.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically) {
                                BasicText(title, style = style(17f, 600, colors.label), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
                                if (gone == null && asks(cid)) WarnSign(Modifier.padding(horizontal = 6.dp))
                                if (sign && !below) FediSign(Modifier.padding(horizontal = 6.dp))      // beside the name: this one is not encrypted (a18c028c)
                            }
                            (gone?.first?.takeIf { it > 1 } ?: last?.optLong("at"))?.let { BasicText(whenShort(it), style = style(15f, 400, colors.secondary)) }
                            GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp, Modifier.padding(start = 4.dp))
                        }
                        if (sign && below) FediSign(Modifier.padding(vertical = 3.dp))
                        over(cid)?.let { m -> MastoPreview(m, cid, last); return@RowColumn }
                        if (account == null) return@RowColumn
                        // Olaf zu 884f7c8a: while someone types, a small blue wave with „schreibt …“ replaces the preview
                        val typists = remember(version, cid, typingClock) { account.typingNow(cid) }
                        LaunchedEffect(typists, typingClock, version) {
                            if (typists.isNotEmpty()) { kotlinx.coroutines.delay(io.github.veritasx1.lichat.core.TYPING_FRESH_MS + 100); typingClock++ }
                        }
                        if (typists.isNotEmpty()) {
                            val group = account.members(cid).size > 2 || account.chat(cid).optString("title").isNotEmpty()
                            ListTyping(when {
                                !group -> "schreibt …"
                                typists.size == 1 -> "${account.display(typists[0])} schreibt …"
                                else -> "${typists.size} Personen schreiben …"
                            })
                            return@RowColumn
                        }
                        // f003: something begun there – „Entwurf:“ in red and what it says, like WhatsApp and Telegram
                        if (gone == null && account.hasDraft(cid)) {
                            BasicText(androidx.compose.ui.text.buildAnnotatedString {
                                pushStyle(androidx.compose.ui.text.SpanStyle(color = colors.red)); append("Entwurf:"); pop()
                                append(" " + account.draft(cid).trim().split(Regex("\\s+")).joinToString(" ").ifEmpty { if (account.draftReply(cid) != null) "Antwort" else "Foto" })
                            }, style = style(15f, 400, colors.secondary), maxLines = 2, overflow = TextOverflow.Ellipsis)
                            return@RowColumn
                        }
                        val preview = when {
                            gone != null -> gone.second
                            last == null -> if (cid == io.github.veritasx1.lichat.core.NOTES) "Noch keine Notizen" else "Noch keine Nachrichten"
                            else -> lastLine(last, account.username)
                        }
                        BasicText(preview, style = style(15f, 400, colors.secondary), maxLines = 2, overflow = TextOverflow.Ellipsis)
                    }
                }
                Box(Modifier.padding(start = 78.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            }
        }
    }
    li.material.LiErscheinen(choosingFilter) { ChoiceSheet(FILTERS.map { it.second }, FILTERS.indexOfFirst { it.first == filter },
        onChoose = { filter = FILTERS[it].first; choosingFilter = false }, onCancel = { choosingFilter = false }) }
    rowMenu?.let { cid -> over(cid)?.let { m ->
        val actions = listOfNotNull((if (m.chat(cid).has("angeheftet")) "loesen" to "Nicht mehr anheften" else "anheften" to "Anheften").takeIf { !m.archived(cid) }, ("gelesen" to "Als gelesen markieren").takeIf { m.unread(cid) > 0 },
            if (m.muted(cid)) "laut" to "Hinweise einblenden" else "stumm" to "Hinweise ausblenden", if (m.archived(cid)) "ausarchiv" to UNARCHIVE else "archivieren" to "Archivieren", "loeschen" to DELETE_HERE)
        ChoiceSheet(title = titleOf(cid), choices = actions.map { it.second }, chosen = -1, destructive = actions.lastIndex, onChoose = { rowMenu = null; onAction(cid, actions[it].first) }, onCancel = { rowMenu = null })
    } }
    if (account != null) rowMenu?.takeIf { over(it) == null }?.let { cid ->
        // Long press on a conversation, like iOS: anheften, (un)gelesen, Hinweise, löschen – in „Zuletzt gelöscht“ wiederherstellen.
        val chat = account.chat(cid)
        val person = account.personOf(cid)
        val actions = if (filter == "geloescht") listOf("wiederherstellen" to "Wiederherstellen", "endgueltig" to "Endgültig löschen")
            else listOfNotNull((if (chat.has("angeheftet")) "loesen" to "Nicht mehr anheften" else "anheften" to "Anheften").takeIf { !account.archived(cid) },
                (if (account.unread(cid) > 0) "gelesen" to "Als gelesen markieren" else "ungelesen" to "Als ungelesen markieren"),
                (if (chat.optBoolean("stumm")) "laut" to "Hinweise einblenden" else "stumm" to "Hinweise ausblenden").takeIf { cid != io.github.veritasx1.lichat.core.NOTES },
                (if (account.archived(cid)) "ausarchiv" to UNARCHIVE else "archivieren" to "Archivieren"),
                ("akustisch" to SHARE_SOUND).takeIf { person != null }, ("teilen" to SHARE_WAYS).takeIf { person != null },
                "loeschen" to if (cid == io.github.veritasx1.lichat.core.NOTES) "Löschen" else DELETE_HERE)
        ChoiceSheet(title = account.title(cid), choices = actions.map { it.second }, chosen = -1, destructive = actions.indexOfFirst { it.first in setOf("loeschen", "endgueltig") },
            onChoose = {
                val what = actions[it].first
                rowMenu = null
                if (what == "endgueltig") purging = cid else if (what == "akustisch" || what == "teilen") onShare(person, what == "akustisch") else onAction(cid, what)
            }, onCancel = { rowMenu = null })
    }
    purging?.let { cid -> SureCard("Endgültig löschen?", "„${account?.title(cid).orEmpty()}“ lässt sich danach nicht wiederherstellen.", "Endgültig löschen", { purging = null }) { purging = null; onAction(cid, "endgueltig") } }
    if (shareMenu) ShareMenu("Mein Kontakt", { shareMenu = false }) { onShare(null, it) }
}

private const val UNARCHIVE = "Aus dem Archiv holen"

/** The way to what is archived, above the conversations; the number: in how many there is something new. */
@Composable
private fun ArchiveRow(unread: Int, onClick: () -> Unit) {
    val colors = palette()
    Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick).padding(horizontal = 16.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
        BasicText("Archiviert", style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
        if (unread > 0) BasicText("$unread", style = style(15f, 400, colors.secondary), modifier = Modifier.semantics { contentDescription = "$unread mit neuen Nachrichten" })
        GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp, Modifier.padding(start = 6.dp))
    }
    Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
}

private const val SHARE_SOUND = "Kontakt per Ton teilen"
private const val SHARE_WAYS = "Kontakt teilen …"

/** Long press on a person (47363330): straight to the tones, or every way. */
@Composable
private fun ShareMenu(name: String, onClose: () -> Unit, onShare: (sound: Boolean) -> Unit) =
    ChoiceSheet(listOf(SHARE_SOUND, SHARE_WAYS), -1, onChoose = { onClose(); onShare(it == 0) }, onCancel = onClose, title = name)

val FILTERS = listOf("alle" to "Alle", "bekannt" to "Bekannte", "unbekannt" to "Unbekannte",
    "ungelesen" to "Ungelesen", "archiviert" to "Archiviert", "geloescht" to "Zuletzt gelöscht")

/** An iOS action sheet: choices from the bottom, „Abbrechen“ apart; the chosen one with a check. */
/** What I delete stays on my other devices; only notes go everywhere (Roman 74). */
internal const val DELETE_HERE = "Auf diesem Gerät löschen"

@Composable
fun ChoiceSheet(choices: List<String>, chosen: Int, destructive: Int = -1, onChoose: (Int) -> Unit, onCancel: () -> Unit, title: String? = null, titleLines: Int = 1) {
    val colors = palette()
    androidx.activity.compose.BackHandler(onBack = onCancel)
    Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x66000000)).clickable(onClick = onCancel), contentAlignment = Alignment.BottomCenter) {
        Column(Modifier.liBlattFlaeche().windowInsetsPadding(WindowInsets.navigationBars).padding(8.dp)) {
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(colors.cell)) {
                if (title != null) BasicText(title, style = style(13f, 600, colors.secondary).copy(textAlign = TextAlign.Center), maxLines = titleLines,
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp))
                choices.forEachIndexed { i, label ->
                    if (i > 0 || title != null) Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                    Row(Modifier.fillMaxWidth().clickable { onChoose(i) }.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                        BasicText(label, style = style(17f, 400, if (i == destructive) colors.red else colors.accent).copy(textAlign = TextAlign.Center), modifier = Modifier.weight(1f))
                        if (i == chosen) BasicText("✓", style = style(17f, 600, colors.accent))
                    }
                }
            }
            Box(Modifier.padding(top = 8.dp).fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(colors.cell).clickable(onClick = onCancel).padding(16.dp),
                contentAlignment = Alignment.Center) { BasicText("Abbrechen", style = style(17f, 600, colors.accent)) }
        }
    }
}

// ---------------------------------------------------------------------------------------------- conversation

@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
fun ChatScreen(account: Account, cid: String, version: Int, problem: String?, onBack: () -> Unit, onInfo: () -> Unit,
               onSend: (String, String?) -> Unit, actions: AttachmentActions = AttachmentActions(),
               onReact: (String, String) -> Unit = { _, _ -> }, onEdit: (String, String) -> Unit = { _, _ -> },
               onUnsend: (String) -> Unit = {}, onDelete: (String) -> Unit = {},
               onSendWith: ((String, String?, Boolean, Long?, String?) -> Unit)? = null, more: MoreActions = MoreActions(),
               sound: TonModus? = null, onListen: ((String) -> Unit)? = null, onCall: (() -> Unit)? = null, onPhone: ((Boolean) -> Unit)? = null, offerSound: (() -> Unit)? = null, offerRadio: (() -> Unit)? = null,
               decide: ((Account) -> Unit) -> Unit = {}, onWrite: (String) -> Unit = {}, onAnew: (String) -> Unit = {}, onDevices: () -> Unit = {},
               replyAsked: String? = null, onReplyTaken: () -> Unit = {},
               onVote: (String, List<Int>) -> Unit = { _, _ -> }, onEndPoll: (String) -> Unit = {}) {         // „Antworten“ in the photo viewer (c9aeff7c)
    // The Fediverse (a18c028c): its own colour, only text, and always said that it is not encrypted.
    val fedi = account.fedi.isFedi(cid)
    val colors = palette().let { p -> remember(p, fedi) { if (fedi) p.fediverse() else p } }
    androidx.compose.runtime.CompositionLocalProvider(LocalPalette provides colors) {
    var fediShown by remember(cid) { mutableStateOf(emptySet<String>()) }     // content warnings tapped open, until the conversation is left
    var fediLink by remember(cid) { mutableStateOf<io.github.veritasx1.lichat.core.FediLink?>(null) }
    var refused by remember(cid) { mutableStateOf<String?>(null) }
    var tooLong by remember(cid) { mutableStateOf<String?>(null) }; var longSent by remember(cid) { mutableStateOf(0) }; var asFile by remember(cid) { mutableStateOf(true) }          // 198a12be
    val calls = cid == io.github.veritasx1.lichat.core.CALLS          // 9794eef5
    val notes = cid == io.github.veritasx1.lichat.core.NOTES          // 807d3617
    var forwarding by remember(cid) { mutableStateOf<JSONObject?>(null) }     // f043: which chat it goes to
    var infoFor by remember(cid) { mutableStateOf<JSONObject?>(null) }        // f057
    var pollFor by remember(cid) { mutableStateOf<String?>(null) }            // f076: who chose what
    var endingPoll by remember(cid) { mutableStateOf<String?>(null) }
    fun polls(m: JSONObject) = PollActions(account.username, { account.display(it) }, { account.pollResult(it) }, onVote = if (account.canVote(cid, m))
        ({ choice -> onVote(m.optString("mid"), choice) }) else null, onOpen = { pollFor = m.optString("mid") }, untold = { account.pollUntold(cid, it) })
    var selecting by remember(cid) { mutableStateOf<String?>(null) }          // f045: part of the text
    // Olaf 09.10.: swipe a bubble to the right to answer it, press it long for a reaction (card a7d9d987).
    // f004: an answer begun here waits with the draft and is there again when the conversation opens
    var replyTo by remember(cid) { mutableStateOf(account.draftReply(cid)?.let { account.findMessage(cid, it) }?.takeIf { !it.optBoolean("zurueckgerufen") }) }
    LaunchedEffect(version, replyTo) { if (replyTo?.has("frist") == true && account.findMessage(cid, replyTo!!.optString("mid")) == null) replyTo = null }          // f145: it is gone
    LaunchedEffect(cid, replyTo) { runCatching { account.setDraftReply(cid, replyTo?.optString("mid")) } }
    // Leaving the chat covers every secret picture again (f9e3f055)
    androidx.compose.runtime.DisposableEffect(cid) { onDispose { SecretShown.ids.clear(); SpoilerShown.clear() } }
    var menuFor by remember(cid) { mutableStateOf<JSONObject?>(null) }
    // Like iOS: the menu of a long press closes the keyboard first (Olaf 19020c8c: „Bearbeiten“ was cut off under it).
    val menuKeyboard = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    val menuFocus = androidx.compose.ui.platform.LocalFocusManager.current
    LaunchedEffect(menuFor) { if (menuFor != null) { menuKeyboard?.hide(); menuFocus.clearFocus() } }
    // Editing one of my messages (card 4ceca163): its text in the input line, „Nachricht bearbeiten“ above it.
    var editing by remember(cid) { mutableStateOf<JSONObject?>(null) }
    LaunchedEffect(replyAsked) { if (replyAsked != null) { account.findMessage(cid, replyAsked)?.let { editing = null; replyTo = it }; onReplyTaken() } }
    val sendOptions = remember(cid) { SendOptions().also { it.toMyself = notes } }
    var versionsOf by remember(cid) { mutableStateOf<String?>(null) }
    // Where each bubble is on screen: its menu opens right there, the bubble lifted above the dimmed transcript.
    val bounds = remember(cid) { mutableMapOf<String, androidx.compose.ui.geometry.Rect>() }
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    val clipboard = androidx.compose.ui.platform.LocalClipboardManager.current
    val chat = remember(version, cid) { synchronized(account.lock) { JSONObject(account.chat(cid).toString()) } }
    val removed = if (fedi) "" else chat.optString("removed")          // there it only says that no group is behind it
    val title = account.title(cid)
    val others = account.others(cid)
    // A group: more than two, or a chat with a name (Michelle: „Gruppentest“ of two had no suggestions, no sender line).
    val isGroup = !fedi && !notes && (others.size > 1 || chat.optString("title").isNotEmpty())
    val question = remember(version, cid) { account.lists.question(cid) }
    val waits = remember(version, cid) { account.backups.waitingText(cid) }
    val list = messages(chat).filter { question == null || !it.optBoolean("frage") }          // the bar says it: not a second time as a grey line
    // Newest at the bottom and the list anchored there (reverseLayout): the keyboard, a growing input line and a long
    // last bubble never hide the end (card 0c01f599). Item 0 is the newest message.
    val listState = rememberLazyListState()
    val atEnd by remember { androidx.compose.runtime.derivedStateOf { listState.firstVisibleItemIndex == 0 && listState.firstVisibleItemScrollOffset < 40 } }
    var unseen by remember(cid) { mutableStateOf(0) }
    // „↑ Zur ersten ungelesenen“ (300129f8): worked out when the chat opens, before it counts as read.
    val unreadThen = remember(cid) { account.unreadMids(cid) }
    // what has vanished since or was deleted does not count any more (8725fd42)
    val stillUnread = if (unreadThen.isEmpty()) unreadThen else list.mapTo(HashSet()) { it.optString("mid") }.let { there -> unreadThen.filter { it in there } }
    val firstUnread = stillUnread.firstOrNull()
    val unreadCount = stillUnread.size
    var firstDone by remember(cid) { mutableStateOf(false) }
    var known by remember(cid) { mutableStateOf(list.size) }
    LaunchedEffect(list.size) {
        // A new message: follow it when I am at the end or wrote it myself, otherwise offer „↓ Neue Nachricht“ (card be8f93c3).
        val added = list.size - known
        known = list.size
        if (added <= 0) return@LaunchedEffect
        val fromMe = list.lastOrNull()?.optString("from") == account.username
        if (fromMe || listState.firstVisibleItemIndex <= added) { unseen = 0; listState.animateScrollToItem(0) } else unseen += added
    }
    LaunchedEffect(atEnd) { if (atEnd) unseen = 0 }
    val room = roomHere()
    Column(Modifier.fillMaxSize().then(room.measured).background(colors.background).windowInsetsPadding(WindowInsets.statusBars)) {
        // Top: back, the person's picture and name in the middle – a tap shows the details (iOS 18 Messages).
        val canCall = onPhone != null && !calls && !fedi && !isGroup && removed.isEmpty()
        if (!room.crowded) Box(Modifier.fillMaxWidth().background(colors.bar)) {
            Row(Modifier.align(Alignment.CenterStart).padding(start = 4.dp).clip(RoundedCornerShape(8.dp)).clickable(onClick = onBack)
                .semantics { contentDescription = "Zurück" }.padding(horizontal = 6.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                GlyphIcon(Glyph.Back, colors.accent, 24.dp)
            }
            Column(Modifier.align(Alignment.Center).padding(horizontal = if (fedi) 0.dp else if (canCall) 96.dp else 50.dp).clip(RoundedCornerShape(8.dp)).clickable(enabled = !calls, onClick = onInfo).padding(vertical = 6.dp, horizontal = 12.dp),
                horizontalAlignment = Alignment.CenterHorizontally) {
                val picture = if (others.size == 1) account.picture(others[0]) else account.groupPicture(cid)
                if (!room.slim) Avatar(title, picture, 36.dp, notes)
                Row(verticalAlignment = Alignment.CenterVertically, modifier = if (room.slim) Modifier.heightIn(min = 32.dp) else Modifier.padding(top = 2.dp)) {
                    if (room.slim) { Avatar(title, picture, 28.dp, notes); Spacer(Modifier.width(8.dp)) }          // side by side, like the iPhone in landscape
                    BasicText(title, style = style(if (room.slim) 15f else 11f, 400, colors.label), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
                    if (account.vanishing.after(cid) > 0) GlyphIcon(Glyph.Clock, colors.secondary, 11.dp, Modifier.padding(start = 4.dp).semantics { contentDescription = "Nachrichten werden gelöscht: ${io.github.veritasx1.lichat.core.Vanishing.words(account.vanishing.after(cid))}" })
                    if (!calls) GlyphIcon(Glyph.Chevron, colors.tertiary, 9.dp, Modifier.padding(start = 2.dp))
                }
                if (fedi) {          // always there: the whole address, and what this net is
                    BasicText(chat.getString("adresse"), style = style(11f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 40.dp))
                    OpenLine()
                }
            }
            if (canCall) Row(Modifier.align(Alignment.CenterEnd).padding(end = 4.dp)) {
                for ((video, label) in listOf(true to "Videoanruf", false to "Anrufen")) Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = androidx.compose.ui.semantics.Role.Button) { onPhone!!(video) }
                    .semantics { contentDescription = label }, contentAlignment = Alignment.Center) { GlyphIcon(if (video) Glyph.Video else Glyph.Phone, colors.accent, 23.dp) }
            }
        }
        Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
        // f046: the pinned message under the title for everyone – a tap jumps to it, ✕ takes it off
        remember(version, cid) { account.pinnedMessage(cid) }?.let { pinned ->
            Row(Modifier.fillMaxWidth().background(colors.bar).clickable {
                val i = list.indexOfFirst { it.optString("mid") == pinned.optString("mid") }
                if (i >= 0) scope.launch { listState.animateScrollToItem(list.size - 1 - i) }
            }.padding(start = 14.dp, end = 4.dp, top = 6.dp, bottom = 6.dp).semantics(mergeDescendants = true) {
                contentDescription = "Angeheftet: ${io.github.veritasx1.lichat.core.describe(pinned)}" }, verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(3.dp, 30.dp).background(colors.accent))
                Column(Modifier.weight(1f).padding(start = 8.dp)) {
                    BasicText("Angeheftet", style = style(12f, 600, colors.accent))
                    BasicText(io.github.veritasx1.lichat.core.describe(pinned), style = style(14f, 400, colors.label), maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                Box(Modifier.size(44.dp).clip(CircleShape).clickable { more.pin(null) }.semantics { contentDescription = "Nicht mehr anheften" },
                    contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, colors.secondary, 14.dp) }
            }
            Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
        }
        Box(Modifier.weight(1f)) {
        // „•••“ while someone types – it fades a few seconds after the last sign (card 884f7c8a).
        var clock by remember { mutableStateOf(0L) }
        val typing = remember(version, cid, clock) { account.typingNow(cid) }
        LaunchedEffect(typing, clock, version) { if (typing.isNotEmpty()) { kotlinx.coroutines.delay(io.github.veritasx1.lichat.core.TYPING_FRESH_MS + 100); clock++ } }
        LaunchedEffect(typing.isNotEmpty()) { if (typing.isNotEmpty() && listState.firstVisibleItemIndex <= 1) listState.animateScrollToItem(0) }
        val albums = remember(list, version) { albumRuns(list) }
        // f012–f014: the newest effect plays once when it is new to me – sent just now or arrived in the last minutes;
        // older ones count as seen when the conversation opens
        val allowedMotion = motionAllowed()
        LaunchedEffect(cid, list.size) {
            val now = System.currentTimeMillis() / 1000
            val withEffect = list.filter { it.optString("effekt") in io.github.veritasx1.lichat.core.EFFECTS && it.optString("mid").isNotEmpty() }
            val fresh = withEffect.lastOrNull { it.optString("mid") !in Effects.played && now - it.optLong("at") <= 600 }
            withEffect.forEach { if (it.optString("mid") !in Effects.played && it !== fresh) Effects.played.add(it.optString("mid")) }
            if (fresh != null && allowedMotion) Effects.play(fresh.optString("mid"), fresh.optString("effekt"))
            else fresh?.let { Effects.played.add(it.optString("mid")) }
        }
        val older = remember(version, cid) { if (fedi || calls) null else runCatching { account.vanishing.older(cid) }.getOrNull() }          // f145
        // f0-07, like Messages: a swipe to the left anywhere in the conversation pulls the bubbles aside and shows every
        // message's time at the right; letting go brings them back. (A swipe to the right on a bubble still answers it.)
        val peek = remember { androidx.compose.animation.core.Animatable(0f) }
        val peekMax = with(androidx.compose.ui.platform.LocalDensity.current) { PEEK_DP.dp.toPx() }
        LazyColumn(Modifier.fillMaxSize().padding(horizontal = 12.dp)
            .pointerInput(Unit) {
                detectHorizontalDragGestures(onDragEnd = { scope.launch { peek.animateTo(0f) } }, onDragCancel = { scope.launch { peek.animateTo(0f) } }) { change, amount ->
                    change.consume()
                    scope.launch { peek.snapTo((peek.value - amount).coerceIn(0f, peekMax)) }
                }
            },
            state = listState, reverseLayout = true) {
            if (typing.isNotEmpty() && removed.isEmpty()) item(key = "tippt") {
                val who = typing.joinToString(", ") { account.display(it) }
                Column(Modifier.fillMaxWidth().padding(vertical = 2.dp).semantics(mergeDescendants = true) { contentDescription = "$who tippt" }) {
                    TypingBubble(group = isGroup, label = typingLabel(typing.map { account.display(it) }))
                }
            }
            if (notes && list.isEmpty()) item { BasicText("Hier schreibst du dir selbst. Nur du siehst es, auf allen deinen Geräten.",
                style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 16.dp)) }
            if (calls && list.isEmpty()) item { BasicText("Unverschlüsselt: ${io.github.veritasx1.lichat.core.Ruf.WARNING} Tippe auf „Zuhören“. Dann hört LiChat auf Töne, Morsezeichen und Bluetooth zugleich, und du kannst selbst rufen.",
                style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 16.dp)) }
            removed.takeIf { it.isNotEmpty() && !calls && it != account.username }?.let { by ->          // when I left myself the line of the conversation says so
                item { BasicText(account.outOf(by), style = style(11f, 400, colors.secondary).copy(textAlign = TextAlign.Center),
                    modifier = Modifier.fillMaxWidth().padding(vertical = 10.dp)) }
            }
            // One Column per item: with reverseLayout the parts of an item would otherwise stack upside down too.
            items(list.size, key = { list[list.size - 1 - it].optString("mid").ifEmpty { "n${list.size - 1 - it}" } }) { row -> RowColumn {
                val i = list.size - 1 - row
                val m = list[i]
                // An album's photos are drawn together in its last one (5749ebd0) – the others leave no row of their own.
                if (m.optString("mid") in albums.hidden) return@RowColumn
                val album = albums.leaders[m.optString("mid")]
                val previous = list.getOrNull((album?.first()?.let { first -> list.indexOf(first) } ?: i) - 1)
                if (previous == null || m.optLong("at") - previous.optLong("at") > 15 * 60) {
                    BasicText(whenShort(m.optLong("at")).let { if (':' in it) "Heute $it" else it }, style = style(11f, 600, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(top = 12.dp, bottom = 4.dp))
                }
                if (m.has("anruf")) {          // 1ce3a760: who called when, and one tap to call back
                    // the line says „Verpasst“ from the first moment, so that it is true even if the phone goes off – not while it rings
                    val rings = io.github.veritasx1.lichat.Telefon.rings(m)
                    val lost = !rings && io.github.veritasx1.lichat.core.missedCall(m, account.username)
                    Row(Modifier.fillMaxWidth().padding(vertical = 2.dp), horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
                        val video = m.getJSONObject("anruf").optString("art") == "bild"; GlyphIcon(if (video) Glyph.Video else Glyph.Phone, if (lost) colors.red else colors.secondary, 13.dp)
                        BasicText(if (rings) (if (video) "Videoanruf" else "Sprachanruf") else m.optString("text"), style = style(13f, 400, if (lost) colors.red else colors.secondary), modifier = Modifier.padding(start = 6.dp).weight(1f, fill = false))
                        if (lost && onPhone != null && m.getJSONObject("anruf").optString("stand") != "fremd") Box(Modifier.heightIn(min = 44.dp).clip(RoundedCornerShape(8.dp)).clickable(role = androidx.compose.ui.semantics.Role.Button) { onPhone(video) }.padding(horizontal = 10.dp), contentAlignment = Alignment.Center) { BasicText("Zurückrufen", style = style(13f, 600, colors.accent)) }
                    }
                    return@RowColumn
                }
                if (m.optBoolean("system")) {
                    BasicText(m.optString("text"), style = style(11f, 400, colors.secondary).copy(textAlign = TextAlign.Center),
                        modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp))
                    older?.takeIf { (line, _) -> line.optLong("at") == m.optLong("at") && line.optString("text") == m.optString("text") }?.let { BasicText(it.second, style = style(11f, 400, colors.secondary).copy(textAlign = TextAlign.Center),
                        modifier = Modifier.fillMaxWidth().padding(start = 24.dp, end = 24.dp, bottom = 6.dp)) }
                    return@RowColumn
                }
                val mine = m.optString("from") == account.username
                if (m.optBoolean("zurueckgerufen")) {
                    // Called back (iOS): a grey line where the bubble was – for everyone.
                    BasicText(if (fedi) "Nachricht gelöscht" else if (mine && account.notWithThem(cid, m, "zurueckrufen")) "Noch nicht bei allen zurückgezogen." else if (mine) "Du hast eine Nachricht zurückgezogen." else "${account.display(m.optString("from"))} hat eine Nachricht zurückgezogen.",
                        style = style(13f, 400, colors.secondary).copy(fontStyle = androidx.compose.ui.text.font.FontStyle.Italic,
                            textAlign = if (mine) TextAlign.End else TextAlign.Start),
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 6.dp))
                    return@RowColumn
                }
                if (!mine && isGroup && !m.optBoolean("morse") && previous?.optString("from") != m.optString("from"))
                    BasicText(account.display(m.optString("from")), style = style(11f, 400, colors.secondary), modifier = Modifier.padding(start = 12.dp, top = 6.dp))
                val by = if (m.optBoolean("ton")) "∿ Per Ton" else if (m.optBoolean("funk")) "Per Bluetooth" else if (m.optBoolean("licht")) "Per Licht" else if (m.optBoolean("mesh")) "Per Funkgerät"
                    else if (m.optBoolean("morse")) (when (m.optString("rundruf")) { "ton" -> "Rundruf per Ton"; "funk" -> "Rundruf per Bluetooth"; "mesh" -> "Rundruf per Funkgerät"; "alle" -> "Rundruf auf allen Wegen"; else -> "Gemorst" }) + ", unverschlüsselt" + (if (m.optBoolean("abgebrochen")) ", abgebrochen" else if (mine) "" else " · Absender nicht geprüft") else null
                if (by != null) BasicText(by, style = style(12f, 400, colors.secondary).copy(fontStyle = androidx.compose.ui.text.font.FontStyle.Italic,
                    textAlign = if (mine) TextAlign.End else TextAlign.Start), modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 1.dp))
                if (m.optBoolean("weitergeleitet")) BasicText("↪ Weitergeleitet", style = style(12f, 400, colors.secondary).copy(fontStyle = androidx.compose.ui.text.font.FontStyle.Italic,
                    textAlign = if (mine) TextAlign.End else TextAlign.Start), modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 1.dp))
                m.optJSONObject("antwort")?.let { quoted ->
                    // The message this answers, small above the bubble; a tap jumps to it.
                    val target = if (quoted.has("mid")) list.indexOfFirst { it.optString("mid") == quoted.optString("mid") } else -1
                    Box(Modifier.fillMaxWidth().padding(top = 4.dp), contentAlignment = if (mine) Alignment.CenterEnd else Alignment.CenterStart) {
                        BasicText("↩ ${if (quoted.optString("from") == account.username) "Du" else account.display(quoted.optString("from"))}" +
                            quoted.optString("gruppe").takeIf { it.isNotEmpty() }?.let { " in „$it“" }.orEmpty() +
                            ": ${if (quoted.optBoolean("zurueckgerufen")) (if (fedi) "Nachricht gelöscht" else "Nachricht zurückgezogen") else if (quoted.optBoolean("verschwindet") && quoted.optString("text").isEmpty()) io.github.veritasx1.lichat.core.Vanishing.GONE else quoted.optString("text")}",
                            style = style(13f, 400, colors.secondary), maxLines = 2, overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.widthIn(max = 260.dp).clip(RoundedCornerShape(12.dp)).border(1.dp, colors.fill, RoundedCornerShape(12.dp))
                                .clickable(enabled = target >= 0) { scope.launch { listState.animateScrollToItem(list.size - 1 - target + (if (removed.isEmpty() || calls) 0 else 1) + (if (typing.isEmpty()) 0 else 1)) } }
                                .padding(horizontal = 10.dp, vertical = 5.dp))
                    }
                }
                val mid = m.optString("mid")
                var drag by remember(mid) { mutableStateOf(0f) }
                val threshold = with(androidx.compose.ui.platform.LocalDensity.current) { 64.dp.toPx() }
                val gestures = Modifier
                    .offset { androidx.compose.ui.unit.IntOffset(drag.toInt(), 0) }
                    .pointerInput(mid) {
                        // only a swipe to the right is the bubble's (answer) – one to the left goes on to the times (f0-07)
                        awaitEachGesture {
                            val down = awaitFirstDown(requireUnconsumed = false)
                            val started = awaitHorizontalTouchSlopOrCancellation(down.id) { change, over ->
                                if (over > 0 && !fedi) { change.consume(); drag = over.coerceIn(0f, threshold * 1.4f) }
                            } ?: return@awaitEachGesture
                            val ended = horizontalDrag(started.id) { change ->
                                drag = (drag + change.positionChange().x).coerceIn(0f, threshold * 1.4f)
                                change.consume()
                            }
                            if (ended && drag > threshold && mid.isNotEmpty() && !fedi && !m.optBoolean("morse")) replyTo = m
                            drag = 0f
                        }
                    }
                    .semantics {
                        if (mid.isNotEmpty() && !fedi && !m.optBoolean("morse")) customActions = listOf(
                            androidx.compose.ui.semantics.CustomAccessibilityAction("Antworten") { replyTo = m; true },
                            androidx.compose.ui.semantics.CustomAccessibilityAction("Reagieren") { menuFor = m; true })
                    }
                val info = m.optJSONObject("anhang")
                val versions = m.optJSONArray("bearbeitet")?.takeUnless { fedi && m.optString("hinweis").isNotEmpty() && mid !in fediShown }
                if (versions != null && versionsOf == mid) {
                    // The earlier versions, small and grey above the bubble (iOS: tap „Bearbeitet“).
                    for (k in 0 until versions.length()) {
                        BasicText(versions.getJSONObject(k).optString("text"), style = style(13f, 400, colors.secondary).copy(textAlign = if (mine) TextAlign.End else TextAlign.Start),
                            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 1.dp))
                    }
                }
                Box(Modifier.fillMaxWidth()) {
                if (peek.value > 0f) BasicText(SimpleDateFormat("HH:mm", Locale.GERMANY).format(Date(m.optLong("at") * 1000)),
                    style = style(11f, 400, colors.secondary),
                    modifier = Modifier.align(Alignment.CenterEnd).offset { androidx.compose.ui.unit.IntOffset((peekMax - peek.value).toInt(), 0) }
                        .alpha(peek.value / peekMax))
                Row(Modifier.fillMaxWidth().padding(vertical = 2.dp).offset { androidx.compose.ui.unit.IntOffset(-peek.value.toInt(), 0) },
                    horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start,
                    verticalAlignment = Alignment.Bottom) {
                    // In a group: the sender's picture beside the bubble, like Messages (card d45b319a).
                    if (!mine && isGroup && info == null && !m.optBoolean("morse")) Box(Modifier.padding(end = 6.dp)) { Avatar(account.display(m.optString("from")), account.picture(m.optString("from")), 28.dp) }
                    // While its menu is open the bubble is shown lifted – the original is hidden (Michelle 20eb5cc5).
                    Reacted(m, account, gestures.alpha(if (menuFor?.optString("mid") == mid && mid.isNotEmpty()) 0f else 1f)) {
                        androidx.compose.runtime.CompositionLocalProvider(LocalBubbleMenu provides { if (mid.isNotEmpty()) menuFor = m }) { if (fedi) FediBubble(m, mine, Modifier.onGloballyPositioned { if (mid.isNotEmpty()) bounds[mid] = it.boundsInWindow() },
                            Modifier.combinedClickable(onClick = {}, onLongClick = { if (mid.isNotEmpty()) menuFor = m }, onDoubleClick = { if (mid.isNotEmpty()) menuFor = m }),
                            shown = mid in fediShown, onShown = { fediShown = if (mid in fediShown) fediShown - mid else fediShown + mid }, onLink = { fediLink = it })
                        else Bubble(m, mine, Modifier.onGloballyPositioned { if (mid.isNotEmpty()) bounds[mid] = it.boundsInWindow() }
                            .bubbleEffect(m.optString("effekt"), mid).textEffect(m.optString("effekt")),
                            // a tap on a text bubble uncovers its spoiler or invisible ink (like iOS; a screen reader's double tap too)
                            Modifier.combinedClickable(onClick = { if (album == null) info?.let { actions.open(it) } ?: run { if (mid.isNotEmpty() && inkRanges(m).isNotEmpty()) SpoilerShown.show(mid, m.optString("text").length) } },
                                onLongClick = { if (mid.isNotEmpty()) menuFor = m },
                                onDoubleClick = { if (mid.isNotEmpty()) menuFor = m }),        // f038: double tap – the tapbacks, like iOS
                            playing = info != null && actions.playing == info.optString("id"), open = actions.open, load = actions.load, actions = actions,
                            album = album, polls = polls(m)) }
                    }
                }
                }
                if (m.optBoolean("markiert")) BasicText("★ Markiert", style = style(11f, 600, colors.orange).copy(textAlign = if (mine) TextAlign.End else TextAlign.Start),
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 1.dp))
                // f012–f014: a bubble or screen effect can be played again, like „Wiedergeben“ on the iPhone
                m.optString("effekt").takeIf { it in io.github.veritasx1.lichat.core.EFFECTS && it !in io.github.veritasx1.lichat.core.TEXT_EFFECTS && it != "tinte" }?.let { kind ->
                    BasicText("↻ Wiedergeben", style = style(11f, 600, colors.accent).copy(textAlign = if (mine) TextAlign.End else TextAlign.Start),
                        modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { Effects.play(mid, kind) }.padding(horizontal = 12.dp, vertical = 2.dp)
                            .semantics { contentDescription = "Effekt ${io.github.veritasx1.lichat.core.EFFECTS[kind]} wiedergeben" })
                }
                if (m.has("verfaellt_um")) BasicText("Wird gleich gelöscht · Behalten", style = style(11f, 600, colors.accent),
                    modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { actions.keepVoice(mid) }.padding(horizontal = 12.dp, vertical = 4.dp))
                if (m.has("frist") && !m.optBoolean("zurueckgerufen")) VanishLine(m, mine)
                if (versions != null) {
                    BasicText(if (versionsOf == mid) "Frühere Versionen ausblenden" else if (mine && account.notWithThem(cid, m, "bearbeiten")) "Bearbeitet, noch nicht bei den anderen" else "Bearbeitet", style = style(11f, 600, colors.accent).copy(textAlign = if (mine) TextAlign.End else TextAlign.Start),
                        modifier = Modifier.fillMaxWidth().clickable { versionsOf = if (versionsOf == mid) null else mid }.padding(horizontal = 12.dp, vertical = 2.dp))
                }
                // a voice message carries time and ticks inside its bubble like Signal (1a682a79) – only „Nicht gesendet“ stays below
                if (fedi && mine && m.optString("status") == "fehler") FediFailed(m, account.fedi.canWrite(cid)) { actions.retry(mid) }
                else if (mine && !m.optBoolean("morse") && (info?.optString("art") != "sprache" || info.optBoolean("einmal") || account.tick(cid, m).first == "fehler"))
                    TickLine(account.tick(cid, m), m.optLong("at")) { actions.retry(m.optString("mid")) }
            } }
            item { Spacer(Modifier.height(8.dp)) }
        }
        // derived: read straight, every layout would compose the whole conversation anew, and that lays it out again – without end
        val firstVisible by remember(firstUnread) { androidx.compose.runtime.derivedStateOf { firstUnread != null && listState.layoutInfo.visibleItemsInfo.any { it.key == firstUnread } } }
        // a21214d5: landscape with the keyboard leaves hardly any height – a button is there as a whole or not at all, the lower one first
        val density = androidx.compose.ui.platform.LocalDensity.current
        val buttonRoom = with(density) { 24.dp.toPx() + 15.sp.toPx() * 1.4f }; val playerRoom = with(density) { 52.dp.toPx() }
        val rooms by remember(buttonRoom) { androidx.compose.runtime.derivedStateOf { listState.layoutInfo.viewportSize.height / buttonRoom } }
        val upperRoom = 1 + (if (unseen > 0) 1f else 0f) + (if (actions.playing != null) playerRoom / buttonRoom else 0f)
        if (firstUnread != null && !firstDone && !firstVisible && unreadCount > 0 && rooms >= upperRoom) {
            BasicText(if (unreadCount == 1) "↑ 1 ungelesene Nachricht" else "↑ $unreadCount ungelesene Nachrichten", style = style(15f, 600, colors.onMine),
                modifier = Modifier.align(Alignment.TopCenter).padding(top = if (actions.playing != null) 62.dp else 10.dp).clip(RoundedCornerShape(18.dp)).background(colors.mine)
                    .clickable {
                        firstDone = true
                        val i = list.indexOfFirst { it.optString("mid") == firstUnread }
                        val row = list.size - 1 - i + (if (removed.isEmpty() || calls) 0 else 1) + (if (typing.isEmpty()) 0 else 1)
                        if (i >= 0) scope.launch { listState.animateScrollToItem(row) }
                    }.padding(horizontal = 14.dp, vertical = 7.dp))
        }
        Effects.screen?.let { (kind, key) -> ScreenEffect(kind, key) { if (Effects.screen?.second == key) Effects.screen = null } }
        if (unseen > 0 && rooms >= 1) {
            BasicText(if (unseen == 1) "↓ Neue Nachricht" else "↓ $unseen neue Nachrichten", style = style(15f, 600, colors.onMine),
                modifier = Modifier.align(Alignment.BottomCenter).padding(bottom = 10.dp).clip(RoundedCornerShape(18.dp)).background(colors.mine)
                    .clickable { unseen = 0; scope.launch { listState.animateScrollToItem(0) } }.padding(horizontal = 14.dp, vertical = 7.dp))
        }
        }
        // A large file is copied and cleaned before its bubble is there (a7f06566)
        remember(version, cid) { account.large.preparing[cid] }?.let { BasicText("Wird vorbereitet, ${(it * 100).toInt()} %", style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 16.dp, end = 16.dp, bottom = 6.dp)) }
        if (problem != null && problem != question?.text) BasicText(problem, style = style(12f, 400, colors.red), modifier = Modifier.padding(start = 16.dp, end = 16.dp, bottom = 6.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
        // f036: privately from a group – the group message waits above the input until it is sent or ✕
        if (replyTo == null) remember(version, cid) { account.draftQuote(cid) }?.let { quote ->
            var gone by remember(quote.toString()) { mutableStateOf(false) }
            if (!gone) WaitingQuote("Privat an ${account.display(quote.optString("from"))} aus „${quote.optString("gruppe")}“", quote.optString("text")) { gone = true; runCatching { account.setDraftQuote(cid, null) } }
        }
        replyTo?.let { quoted ->
            // Answering: the quote above the input line, ✕ takes it back.
            Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(3.dp, 32.dp).background(colors.accent))
                Column(Modifier.weight(1f).padding(start = 8.dp)) {
                    BasicText("Antwort an ${if (quoted.optString("from") == account.username) "dich" else account.display(quoted.optString("from"))}", style = style(13f, 600, colors.accent))
                    BasicText(io.github.veritasx1.lichat.core.describe(quoted), style = style(13f, 400, colors.secondary), maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                Box(Modifier.size(44.dp).clip(CircleShape).clickable { replyTo = null }.semantics { contentDescription = "Antwort aufheben" },
                    contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, colors.secondary, 16.dp) }
            }
        }
        editing?.let { message ->
            Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(3.dp, 32.dp).background(colors.accent))
                Column(Modifier.weight(1f).padding(start = 8.dp)) {
                    BasicText("Nachricht bearbeiten", style = style(13f, 600, colors.accent))
                    BasicText(message.optString("text"), style = style(13f, 400, colors.secondary), maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                Box(Modifier.size(44.dp).clip(CircleShape).clickable { editing = null }.semantics { contentDescription = "Bearbeiten abbrechen" },
                    contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, colors.secondary, 16.dp) }
            }
        }
        refused?.let { BasicText(it, style = style(12f, 400, colors.red), modifier = Modifier.padding(start = 16.dp, end = 16.dp, bottom = 6.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }) }
        question?.let { Geraetefrage(account, cid, it, decide, onWrite) }
        sound?.bar?.invoke()          // f0e9923d: this conversation sounds now
        if (onListen != null && !fedi) AnsageKarte(account, cid, version, onListen)
        if (sound == null && offerSound != null) TonAngebot(account.title(cid), offerSound, offerRadio, group = account.members(cid).size > 2)
        LaunchedEffect(sound != null) { if (sound != null) { replyTo = null; editing = null } }
        LaunchedEffect(replyTo, editing) { if (replyTo != null || editing != null) sound?.close?.invoke() }      // those go over the network
        // „Rundruf“ without a way chosen: „Senden“ asks for it, the text stays
        val choose = if (calls && sound == null) TonModus(bar = {}, ready = true, close = {}, glyph = Glyph.Megaphone, placeholder = "Rundruf", label = "Zuhören und rufen") { _, _ -> onCall?.invoke() } else null
        if (calls && sound == null && onCall != null) Box(Modifier.fillMaxWidth().padding(vertical = 4.dp), contentAlignment = Alignment.Center) { TextButton("Zuhören", colors.accent, 600, onClick = onCall) }
        val closed = if (fedi) remember(version, cid) { account.fedi.whyNot(cid) } else null
        if (closed != null) BasicText(closed, style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center),
            modifier = Modifier.fillMaxWidth().windowInsetsPadding(WindowInsets.navigationBars).padding(horizontal = 24.dp, vertical = 14.dp))
        else if (fedi) androidx.compose.runtime.key(cid) { InputBar({ text -> onSend(text, null) }, onlyText, draft = account.draft(cid), onDraft = { text -> runCatching { account.setDraft(cid, text) } },
            fedi = true, takes = { text -> refused = fediTooLong(text); refused == null }) }
        else if (waits != null) Waits(account, cid, waits, onDevices) { onAnew(cid) }
        else if (removed.isEmpty() || calls) androidx.compose.runtime.key(cid) { InputBar({ text ->
            val edited = editing
            if (edited != null) { onEdit(edited.optString("mid"), text); editing = null }
            else { onSend(text, replyTo?.optString("mid")); replyTo = null }
        }, if (sound != null) onlyText else if (calls) AttachmentActions(plus = actions.plus) else actions, sound = sound ?: choose, preset = editing?.optString("text"),
            mentions = if (isGroup) ({ typed -> account.mentionCandidates(cid, typed).map { it to account.display(it) } }) else null,
            draft = account.draft(cid), onDraft = { text -> runCatching { account.setDraft(cid, text) } },   // a draft never crashes
            onSendWith = onSendWith?.takeIf { editing == null && sound == null }?.let { with -> { text, silent, later, effect -> with(text, replyTo?.optString("mid"), silent, later, effect); replyTo = null } }, sendOptions = sendOptions,
            takes = { text -> if (notes && actions.staged.isEmpty() && actions.waiting.isEmpty() || sound != null || io.github.veritasx1.lichat.core.Langtext.fits(text.trim())) true else { asFile = true; tooLong = text.trim(); false } }, cleared = longSent,
            takesWith = { text -> io.github.veritasx1.lichat.core.Langtext.fits(text.trim()).also { if (!it) { asFile = false; tooLong = text.trim() } } }) }          // a file would go at once, and not silently
        else Spacer(Modifier.windowInsetsPadding(WindowInsets.navigationBars))
    }
    SendOptionSheets(sendOptions)
    tooLong?.let { text -> TooLongAsk(more.textFile?.takeIf { editing == null && asFile }?.let { send -> { longSent++; send(text) } }) { tooLong = null } }
    // Like iOS 27 (card f97a1bd3): the reactions and the menu grow out of the pressed bubble, the backdrop fades.
    li.material.LiErscheinen(menuFor, li.material.LiAuftrittArt.MENUE) { m ->
        val mine = m.optString("from") == account.username
        val keepable by androidx.compose.runtime.produceState(false, m.optString("mid")) { value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { account.canKeepSticker(m) } }
        MessageMenu(m, account, mine, bounds[m.optString("mid")], { Reacted(m, account) { if (fedi) FediBubble(m, mine, shown = m.optString("mid") in fediShown, maxLines = 6) else Bubble(m, mine, load = actions.load, maxLines = 6, polls = PollActions(account.username, { account.display(it) }, { account.pollResult(it) })) } }, onReact = { emoji -> onReact(m.optString("mid"), emoji); menuFor = null }, onlyCopy = fedi,
            onReply = { replyTo = m; menuFor = null }, onCopy = { clipboard.setText(androidx.compose.ui.text.AnnotatedString(m.optString("text"))); menuFor = null },
            onClose = { menuFor = null },
            onEdit = if (account.canEdit(m)) ({ replyTo = null; editing = m; menuFor = null }) else null,
            onDelete = { onDelete(m.optString("mid")); menuFor = null },
            everywhere = notes,
            onUnsend = if (account.canUnsend(m)) ({ onUnsend(m.optString("mid")); menuFor = null }) else null,
            onForward = if (account.canForward(m)) ({ forwarding = m; menuFor = null }) else null,
            onShare = if (account.canForward(m)) ({ more.share(m); menuFor = null }) else null,
            onPrivate = if (isGroup && !mine && !m.optBoolean("morse")) ({ more.privateReply(m); menuFor = null }) else null,
            onSelect = if (m.optString("text").isNotBlank() && m.optString("effekt") != "tinte") ({ selecting = m.optString("text"); menuFor = null }) else null,
            pinned = account.pinnedMessage(cid)?.optString("mid") == m.optString("mid"),
            onPin = if (m.optBoolean("morse")) null else ({ more.pin(if (account.pinnedMessage(cid)?.optString("mid") == m.optString("mid")) null else m.optString("mid")); menuFor = null }),
            starred = m.optBoolean("markiert"), onStar = if (m.optBoolean("morse")) null else ({ more.star(m.optString("mid"), !m.optBoolean("markiert")); menuFor = null }),
            onInfo = if (mine && !m.optBoolean("morse")) ({ infoFor = m; menuFor = null }) else null,
            onEndPoll = if (account.canEndPoll(cid, m)) ({ endingPoll = m.optString("mid"); menuFor = null }) else null,
            onKeepSticker = if (keepable) ({ more.keepSticker(m.getJSONObject("anhang")); menuFor = null }) else null)
    }
    forwarding?.let { m -> ForwardSheet(account, cid, onPick = { to -> more.forward(m.optString("mid"), to); forwarding = null }, onCancel = { forwarding = null }) }
    infoFor?.let { m -> MessageInfoSheet(account, cid, m) { infoFor = null } }
    selecting?.let { text -> SelectTextSheet(text) { selecting = null } }
    li.material.LiErscheinen(pollFor) { mid -> list.firstOrNull { it.optString("mid") == mid }?.let { m -> PollSheet(m, polls(m), others.size + 1) { pollFor = null } } }
    li.material.LiErscheinen(endingPoll) { mid -> ChoiceSheet(listOf("Umfrage beenden"), -1, destructive = 0, title = "Danach kann niemand mehr abstimmen.",
        onChoose = { onEndPoll(mid); endingPoll = null }, onCancel = { endingPoll = null }) }
    fediLink?.let { link -> LinkCheck(link.url, onCancel = { fediLink = null }, title = "Im Browser öffnen?", note = "${io.github.veritasx1.lichat.core.fediServer(link.url)} erfährt dabei deine Internet-Adresse.") }
        androidx.compose.runtime.key(cid) { TapShield(if (question != null) 0 else -1, inCorner = false) }          // the messages move into its place: a second tap calls nobody (a4a5b20b)
    }
}

private fun fediTooLong(text: String) = if (text.trim().let { it.codePointCount(0, it.length) } > io.github.veritasx1.lichat.core.FEDI_TEXT_MAX) io.github.veritasx1.lichat.core.fediWhy("zu_lang") else null

val TAPBACKS = listOf("❤️", "👍", "👎", "😂", "‼️", "❓")

/** Words for the tapbacks (Michelle a7d9d987: the accessibility tree says what they are). */
val TAPBACK_WORDS = mapOf("❤️" to "Herz", "👍" to "Daumen hoch", "👎" to "Daumen runter", "😂" to "Haha", "‼️" to "Ausrufezeichen", "❓" to "Fragezeichen")
fun tapbackWord(emoji: String) = TAPBACK_WORDS[emoji] ?: emoji

/** The first emoji in what was typed, whole – 👍🏽, 👩‍👩‍👧, 🇫🇷, 1️⃣ stay one – or null for letters and digits. Put
 *  together by hand (skin tones, ZWJ, flags, keycaps, variation selectors), the same on every Android and in tests. */
fun firstEmoji(text: String): String? {
    val cps = text.codePoints().toArray()
    fun joins(cp: Int) = cp == 0xFE0F || cp == 0xFE0E || cp == 0x20E3 || cp in 0x1F3FB..0x1F3FF || cp in 0xE0020..0xE007F
    fun regional(cp: Int) = cp in 0x1F1E6..0x1F1FF
    var i = 0
    while (i < cps.size) {
        val cp = cps[i]
        val keycap = (cp in 0x30..0x39 || cp == 0x23 || cp == 0x2A) && cps.getOrNull(i + 1) in setOf(0xFE0F, 0x20E3)
        if (keycap || (!Character.isLetterOrDigit(cp) && !Character.isWhitespace(cp) && cp > 0x2000)) {
            var end = i + 1
            if (regional(cp) && cps.getOrNull(end)?.let { regional(it) } == true) end++
            while (end < cps.size) {
                when {
                    joins(cps[end]) -> end++
                    cps[end] == 0x200D && end + 1 < cps.size -> end += 2
                    else -> break
                }
            }
            return String(cps, i, end - i).take(16)
        }
        i++
    }
    return null
}

/** A voice message like Signal (Olaf 10.10., 1a682a79): a round ▶/⏸, the message's real wave (heard part bright), under it
 *  the time left, a dot while it was never heard, 1× / 1,5× / 2× while it plays – and time and ticks inside the bubble.
 *  Older messages without a wave keep a fixed one. A tap or swipe on the wave jumps (864041bf). */
@Composable
fun VoiceBubble(info: JSONObject, mine: Boolean, playing: Boolean, paused: Boolean, progress: () -> Pair<Int, Int>?, seek: (Float) -> Unit,
                speed: Float, onSpeed: () -> Unit, unheard: Boolean, stamp: Pair<Pair<String, Long>, Long>?, uploading: Float?,
                onCancel: () -> Unit, onToggle: () -> Unit) {
    val colors = palette()
    val id = info.optString("id")
    val foreground = if (mine) colors.onMine else colors.label
    var fraction by remember(id) { mutableStateOf(0f) }
    var left by remember(id) { mutableStateOf<Int?>(null) }
    LaunchedEffect(playing, paused) {
        if (!playing) { fraction = 0f; left = null; return@LaunchedEffect }
        while (true) {
            progress()?.let { (position, length) -> if (length > 0) { fraction = position / length.toFloat(); left = (length - position + 999) / 1000 } }
            if (paused) break
            kotlinx.coroutines.delay(100)
        }
    }
    val bars = remember(id) {
        info.optJSONArray("welle")?.let { w -> (0 until w.length()).map { w.optInt(it).coerceIn(1, 31) } }?.takeIf { it.isNotEmpty() }
            ?: listOf(6, 12, 18, 10, 16, 8, 14, 20, 12, 6, 10, 16, 8, 12, 18, 9, 15, 7, 13, 19, 11, 6, 14, 10, 17, 8, 12, 16, 9, 13)
                .map { it * 31 / 20 }
    }
    val seconds = left ?: info.optDouble("dauer", 0.0).toInt()
    val menu = LocalBubbleMenu.current
    Column(Modifier.width(260.dp).clip(RoundedCornerShape(18.dp)).background(if (mine) colors.mine else colors.theirs)
        .padding(start = 8.dp, end = 12.dp, top = 8.dp, bottom = 6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            // the round button, white on my blue bubble, blue on theirs – like Signal
            Box(Modifier.size(40.dp).clip(CircleShape).background(if (mine) colors.onMine else colors.mine)
                .clickable(role = Role.Button, onClick = if (uploading != null) onCancel else onToggle)
                .semantics { contentDescription = if (uploading != null) "Wird gesendet – zum Abbrechen antippen" else if (playing && !paused) "Anhalten" else "Sprachnachricht abspielen" },
                contentAlignment = Alignment.Center) {
                val inner = if (mine) colors.mine else colors.onMine
                if (uploading != null) UploadRing(uploading, inner, Modifier.size(30.dp), onCancel)
                else GlyphIcon(if (playing && !paused) Glyph.Pause else Glyph.Play, inner, 20.dp)
            }
            androidx.compose.foundation.Canvas(Modifier.padding(start = 10.dp).weight(1f).height(30.dp).then(if (playing) Modifier.pointerInput(id) {
                    detectTapGestures(onLongPress = { menu?.invoke() }) { offset -> seek(offset.x / size.width); fraction = offset.x / size.width }
                }.pointerInput("$id-ziehen") {
                    detectHorizontalDragGestures { change, _ -> change.consume(); val f = (change.position.x / size.width).coerceIn(0f, 1f); seek(f); fraction = f }
                } else Modifier.tapOrMenu(onTap = onToggle))
                .semantics { contentDescription = if (playing) "Abgespielt ${(fraction * 100).toInt()} Prozent" else "Welle der Sprachnachricht" }) {
                val step = size.width / bars.size
                val bar = (step * 0.55f).coerceAtLeast(1.5f)
                bars.forEachIndexed { i, h ->
                    val done = playing && (i + 0.5f) / bars.size <= fraction
                    val height = (size.height * h / 31f).coerceAtLeast(bar)
                    drawRoundRect(foreground.copy(alpha = if (done) 1f else 0.45f),
                        androidx.compose.ui.geometry.Offset(i * step + (step - bar) / 2, (size.height - height) / 2),
                        androidx.compose.ui.geometry.Size(bar, height), androidx.compose.ui.geometry.CornerRadius(bar / 2))
                }
            }
        }
        Row(Modifier.padding(start = 50.dp, top = 2.dp), verticalAlignment = Alignment.CenterVertically) {
            BasicText("%d:%02d".format(seconds / 60, seconds % 60), style = style(12f, 400, colors.quiet(mine, 0.85f)))
            // never heard: a dot beside the time, like Signal
            if (unheard) Box(Modifier.padding(start = 6.dp).size(6.dp).clip(CircleShape).background(if (mine) colors.onMine else colors.mine)
                .semantics { contentDescription = "Noch nicht angehört" })
            if (playing) BasicText(if (speed == 1.5f) "1,5×" else "${speed.toInt()}×", style = style(12f, 600, foreground),
                modifier = Modifier.padding(start = 8.dp).clip(RoundedCornerShape(6.dp)).background(colors.patch(mine, 0.18f))
                    .clickable(role = Role.Button, onClick = onSpeed).padding(horizontal = 6.dp, vertical = 1.dp)
                    .semantics { contentDescription = "Geschwindigkeit ${if (speed == 1.5f) "1,5" else speed.toInt().toString()}-fach, zum Ändern antippen" })
            Spacer(Modifier.weight(1f))
            stamp?.let { (tick, at) ->
                BasicText(SimpleDateFormat("HH:mm", Locale.GERMANY).format(Date(at * 1000)), style = style(11f, 400, colors.quiet(mine, 0.85f)))
                if (mine) TickGlyph(tick.first, if (tick.first == "gelesen") colors.onMine else foreground.copy(alpha = 0.85f), Modifier.padding(start = 3.dp))
            }
        }
    }
}

/** Photos picked together (5749ebd0): leaders (the album's last message, which draws it) → its photos in order, and the
 *  mids drawn inside a leader. Only neighbours from the same sender with the same album id belong together. */
class AlbumRuns(val leaders: Map<String, List<JSONObject>>, val hidden: Set<String>)

fun albumRuns(list: List<JSONObject>): AlbumRuns {
    val leaders = mutableMapOf<String, List<JSONObject>>()
    val hidden = mutableSetOf<String>()
    var k = 0
    while (k < list.size) {
        val id = list[k].optJSONObject("album")?.optString("id")
        var end = k
        if (!id.isNullOrEmpty() && !list[k].optBoolean("zurueckgerufen")) {
            while (end + 1 < list.size && list[end + 1].optJSONObject("album")?.optString("id") == id
                && list[end + 1].optString("from") == list[k].optString("from") && !list[end + 1].optBoolean("zurueckgerufen")) end++
        }
        if (end > k) {
            val run = list.subList(k, end + 1).sortedBy { it.optJSONObject("album")?.optInt("nr") ?: 0 }
            leaders[list[end].optString("mid")] = run
            for (j in k until end) hidden.add(list[j].optString("mid"))
        }
        k = end + 1
    }
    return AlbumRuns(leaders, hidden)
}

/** What a long press on a bubble does – also on the picture, sticker or file in it, which has its own tap (855f0079: it opened the viewer). */
internal val LocalBubbleMenu = androidx.compose.runtime.staticCompositionLocalOf<(() -> Unit)?> { null }

@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
internal fun Modifier.tapOrMenu(enabled: Boolean = true, onTap: () -> Unit): Modifier {
    val menu = LocalBubbleMenu.current
    return combinedClickable(enabled = enabled || menu != null, onLongClick = menu, onClick = { if (enabled) onTap() })
}

/** One photo of an album: the small preview at once, the photo itself once loaded (like a single photo bubble). */
@Composable
fun AlbumTile(info: JSONObject, load: ((JSONObject) -> ByteArray)?, modifier: Modifier, uploading: Float?, onCancel: () -> Unit, onOpen: () -> Unit) {
    val id = info.optString("id")
    val small = remember(id) {
        info.optString("vorschau").takeIf { it.isNotEmpty() }?.let { runCatching { java.util.Base64.getDecoder().decode(it) }.getOrNull() }
            ?.let { io.github.veritasx1.lichat.core.Pictures.small(it, 640)?.asImageBitmap() }
    }
    val full by androidx.compose.runtime.produceState(FullImages.cache.get(id), id) {
        if (value == null && load != null && info.optLong("groesse") <= 15L * 1024 * 1024) {
            value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                runCatching { load(info) }.getOrNull()?.let { FullImages.decode(it) }
            }?.also { FullImages.cache.put(id, it) }
        }
    }
    Box(modifier.background(palette().fill).tapOrMenu(onTap = onOpen), contentAlignment = Alignment.Center) {
        (full ?: small)?.let { Image(it, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize()) }
        if (uploading != null) UploadRing(uploading, Color.White, Modifier.size(36.dp).clip(CircleShape).background(Color(0x99000000)), onCancel)
    }
}

/** Like Messages: 2 photos side by side, 3 as one large and two small, from 4 a stack to swipe through in the bubble
 *  („2 / 7“ in the corner, the edges of the next ones peeking out behind it). */
@Composable
fun AlbumBubble(photos: List<JSONObject>, load: ((JSONObject) -> ByteArray)?, open: (JSONObject) -> Unit,
                uploading: (String) -> Float?, onCancel: (String) -> Unit) {
    val gap = 2.dp
    val shape = RoundedCornerShape(18.dp)
    @Composable
    fun tile(m: JSONObject, modifier: Modifier) = AlbumTile(m.getJSONObject("anhang"), load, modifier, uploading(m.optString("mid")),
        { onCancel(m.optString("mid")) }) { open(m.getJSONObject("anhang")) }
    val label = "${photos.size} Fotos"
    when (photos.size) {
        2 -> Row(Modifier.size(220.dp, 140.dp).clip(shape).semantics { contentDescription = label }, horizontalArrangement = Arrangement.spacedBy(gap)) {
            photos.forEach { tile(it, Modifier.weight(1f).fillMaxHeight()) }
        }
        3 -> Row(Modifier.size(220.dp, 220.dp).clip(shape).semantics { contentDescription = label }, horizontalArrangement = Arrangement.spacedBy(gap)) {
            tile(photos[0], Modifier.weight(1.4f).fillMaxHeight())
            Column(Modifier.weight(1f).fillMaxHeight(), verticalArrangement = Arrangement.spacedBy(gap)) {
                tile(photos[1], Modifier.weight(1f).fillMaxWidth())
                tile(photos[2], Modifier.weight(1f).fillMaxWidth())
            }
        }
        else -> {
            // The count as it is now – while an album is laid down it grows from 2 to n; a count frozen at the start made the
            // stack jump (Michelle 5749ebd0: 1/5 → 4/5 by itself during the upload).
            val count by androidx.compose.runtime.rememberUpdatedState(photos.size)
            val pager = androidx.compose.foundation.pager.rememberPagerState(0) { count }
            Box(Modifier.size(232.dp, 232.dp).semantics { contentDescription = "Stapel mit $label, Foto ${pager.currentPage + 1} – wischen zum Blättern" }) {
                // the next photos' edges behind the top one, like a stack of prints
                Box(Modifier.align(Alignment.TopEnd).size(220.dp).clip(shape).background(palette().separator))
                Box(Modifier.align(Alignment.TopEnd).padding(top = 6.dp, end = 6.dp).size(220.dp).clip(shape).background(palette().fill))
                androidx.compose.foundation.pager.HorizontalPager(pager, Modifier.align(Alignment.BottomStart).size(220.dp).clip(shape), pageSpacing = 8.dp) { page ->
                    tile(photos[page], Modifier.fillMaxSize())
                }
                BasicText("${pager.currentPage + 1} / ${photos.size}", style = style(12f, 600, Color.White),
                    modifier = Modifier.align(Alignment.BottomStart).padding(start = 154.dp, bottom = 10.dp).clip(RoundedCornerShape(10.dp))
                        .background(Color(0x99000000)).padding(horizontal = 8.dp, vertical = 3.dp))
            }
        }
    }
}

/** Like Messages while a photo goes up: a ring that fills, an × in the middle – a tap stops it (cf647f61). */
@Composable
fun UploadRing(share: Float, color: Color, modifier: Modifier, onCancel: (() -> Unit)?, what: String = "Wird gesendet") {
    androidx.compose.foundation.Canvas((if (onCancel != null) modifier.clickable(onClick = onCancel) else modifier)
        .semantics { contentDescription = if (onCancel != null) "$what, ${(share * 100).toInt()} Prozent – zum Abbrechen antippen" else "Wird geladen, ${(share * 100).toInt()} Prozent" }) {
        val ring = size.minDimension * 0.36f
        val stroke = androidx.compose.ui.graphics.drawscope.Stroke(width = size.minDimension * 0.07f, cap = androidx.compose.ui.graphics.StrokeCap.Round)
        val corner = androidx.compose.ui.geometry.Offset(center.x - ring, center.y - ring)
        val box = androidx.compose.ui.geometry.Size(ring * 2, ring * 2)
        drawArc(color.copy(alpha = 0.3f), 0f, 360f, false, corner, box, style = stroke)
        drawArc(color, -90f, 360f * share.coerceIn(0.02f, 1f), false, corner, box, style = stroke)
        if (onCancel == null) return@Canvas           // fetched and opened: only how far
        val x = ring * 0.38f
        drawLine(color, center + androidx.compose.ui.geometry.Offset(-x, -x), center + androidx.compose.ui.geometry.Offset(x, x), stroke.width)
        drawLine(color, center + androidx.compose.ui.geometry.Offset(-x, x), center + androidx.compose.ui.geometry.Offset(x, -x), stroke.width)
    }
}

/** A bubble as it is: text, or the attachment. The same in the transcript and lifted above it while its menu is open. */
@Composable
fun Bubble(m: JSONObject, mine: Boolean, modifier: Modifier = Modifier, interact: Modifier = Modifier, playing: Boolean = false,
           open: (JSONObject) -> Unit = {}, load: ((JSONObject) -> ByteArray)? = null, maxLines: Int = Int.MAX_VALUE,
           actions: AttachmentActions? = null, album: List<JSONObject>? = null, polls: PollActions? = null) {
    val colors = palette()
    val info = m.optJSONObject("anhang")
    io.github.veritasx1.lichat.core.Umfrage.of(m)?.let { poll -> PollBubble(m, poll, mine, polls ?: PollActions(), modifier.then(interact)); return }
    if (info != null) Column(modifier.then(interact), horizontalAlignment = if (mine) Alignment.End else Alignment.Start) {
        if (info.optBoolean("einmal")) OnceBubble(m, mine, playing, actions?.paused ?: false, if (mine) actions?.uploading?.invoke(m.optString("mid")) else null, { actions?.cancelUpload?.invoke(m.optString("mid")) }) {
            if (info.optString("art") == "sprache") open(info) else actions?.openOnce?.invoke(m.optString("mid")) }
        else if (album != null && album.size >= 2) AlbumBubble(album, load, open,
            uploading = { mid -> if (mine) actions?.uploading?.invoke(mid) else null }, onCancel = { mid -> actions?.cancelUpload?.invoke(mid) })
        else if (info.optBoolean("rund")) RoundBubble(info, playing, actions?.paused ?: false, actions?.progress ?: { null }, actions?.videoShape ?: { 1f }, actions?.show ?: {},
            uploading = if (mine) actions?.uploading?.invoke(m.optString("mid")) else null, opening = actions?.opening?.invoke(info.optString("id")), onCancel = { actions?.cancelUpload?.invoke(m.optString("mid")) }) { open(info) }
        else AttachmentBubble(info, mine, playing, load, actions?.paused ?: false, actions?.progress ?: { null }, actions?.seek ?: {},
            uploading = if (mine) actions?.uploading?.invoke(m.optString("mid")) else null, opening = actions?.opening?.invoke(info.optString("id")), onStop = { actions?.stopOpening?.invoke(info.optString("id")) },
            onCancel = { actions?.cancelUpload?.invoke(m.optString("mid")) }, speed = actions?.speed ?: 1f, onSpeed = { actions?.cycleSpeed?.invoke() },
            unheard = !mine && !m.optBoolean("angehoert") && m.has("from"),
            stamp = m.optLong("at").takeIf { it > 0 }?.let { at -> ((if (mine) actions?.tick?.invoke(m) else null) ?: ("" to at)) to at }) { open(info) }
        // The caption under the picture, in the same message (2fcc3eef) – like Messages, a text bubble right below it.
        if (m.optString("text").isNotBlank()) {
            Spacer(Modifier.height(2.dp))
            Bubble(JSONObject().put("text", m.optString("text")), mine, maxLines = maxLines)
        }
    }
    else if (io.github.veritasx1.lichat.core.contactName(m.optString("text")) != null) {
        val short = io.github.veritasx1.lichat.core.contactName(m.optString("text"))!!
        // „erika“ of another server is not the one from here
        val far = actions?.elsewhere?.invoke(m.optString("text")) == true
        val name = if (far) "$short@${io.github.veritasx1.lichat.core.Account.contactAddress(m.optString("text"))}" else actions?.fullName?.invoke(short) ?: short
        val known = if (far) null else actions?.person?.invoke(short)
        ContactCard(name, mine, modifier.then(interact), known?.first?.takeIf { it != short } ?: name, known?.second,
            if (mine || actions == null || known?.third == true) null else ({ actions.contact(m.optString("text").trim()) }))
    }
    else if (io.github.veritasx1.lichat.core.groupInvited(m.optString("text")) != null)
        GroupCard(io.github.veritasx1.lichat.core.groupInvited(m.optString("text"))!!, mine, modifier.then(interact), !mine && actions?.groupAsked?.invoke(m.optString("text").trim()) == true, if (mine || actions == null) null else ({ actions.group(m.optString("text").trim()) }))
    else if (io.github.veritasx1.lichat.core.emojiOnly(m.optString("text")) in 1..3) {
        // f015, like Messages: one to three emoji alone – big, without a bubble
        val size = when (io.github.veritasx1.lichat.core.emojiOnly(m.optString("text"))) { 1 -> 52f; 2 -> 44f; else -> 38f }
        BasicText(m.optString("text").trim(), style = style(size, 400, colors.label), maxLines = maxLines,
            modifier = modifier.then(interact).padding(horizontal = 4.dp).semantics { contentDescription = m.optString("text").trim() })
    }
    else {
        // As wide as its longest line (Olaf 18cfe3d2: wrapped text kept the full 280 dp and left blue space on the right).
        // f005–f011: *fett*, _kursiv_, ||Spoiler|| … shown formatted; a spoiler stays covered until tapped (invisible ink),
        // a link with a title shows its real address before it opens
        val spoilerKey = m.optString("mid").ifEmpty { m.optString("text").hashCode().toString() }
        val revealed = spoilerKey in SpoilerShown.ids
        var asking by remember { mutableStateOf<String?>(null) }
        val part = remember(m.optString("text")) { io.github.veritasx1.lichat.core.Langtext.start(m.optString("text")) }          // 198a12be
        val covers = remember(m.optString("text"), m.optString("effekt")) { inkRanges(m, part) }
        val ink = if (covers.isEmpty()) null else rememberInk(revealed)
        val letters = ink?.letters ?: revealed
        val text = remember(m.optString("text"), letters, mine, colors) {
            formattedText(m.optString("text"), if (mine) colors.onMine else colors.accent, if (mine) colors.onMine else colors.label, letters,
                onSpoiler = { SpoilerShown.show(spoilerKey, m.optString("text").length) }, onTitledLink = { asking = it }, covered = m.optString("effekt") == "tinte",
                quoteColor = colors.quiet(mine, 0.7f), codeGround = colors.patch(mine, 0.12f), part = part)
        }
        asking?.let { url -> LinkCheck(url, onCancel = { asking = null }) }
        val textStyle = style(17f, 400, if (mine) colors.onMine else colors.label)
        val measurer = androidx.compose.ui.text.rememberTextMeasurer()
        val density = androidx.compose.ui.platform.LocalDensity.current
        val inner = with(density) { (280.dp - 24.dp).roundToPx() }
        val tight = remember(text, textStyle, inner, maxLines) {
            val layout = measurer.measure(text, textStyle, maxLines = maxLines, constraints = androidx.compose.ui.unit.Constraints(maxWidth = inner))
            val widest = (0 until layout.lineCount).maxOfOrNull { layout.getLineRight(it) - layout.getLineLeft(it) } ?: 0f
            with(density) { kotlin.math.ceil(widest).toInt().coerceAtMost(inner).toDp() }
        }
        // Michelle: a covered spoiler must not be read aloud – until uncovered the screen reader hears what it is
        val hidden = !revealed && covers.isNotEmpty()
        @Composable
        fun bubble() = BasicText(text, style = textStyle, maxLines = maxLines, overflow = TextOverflow.Ellipsis, onTextLayout = { ink?.layout = it },
            modifier = modifier.clip(RoundedCornerShape(18.dp)).background(if (mine) colors.mine else colors.theirs)
                .then(interact).padding(horizontal = 12.dp, vertical = 7.dp).width(tight + 1.dp)
                .then(if (hidden) Modifier.clearAndSetSemantics {
                    contentDescription = coveredForReader(m.optString("text"), m.optString("effekt") == "tinte", part)
                } else Modifier)
                .then(if (ink != null) Modifier.ink(ink, covers, if (mine) colors.onMine else colors.label) else Modifier))
        if (part == null || maxLines != Int.MAX_VALUE) bubble()
        else Column(horizontalAlignment = if (mine) Alignment.End else Alignment.Start) { bubble(); WholeTextButton(m) }
    }
}

/** What of a message is covered: all of it with „Verdeckt“ (f012), otherwise its ||Spoiler|| (f009). */
fun inkRanges(m: JSONObject, part: Pair<Int, Int>? = null): List<androidx.compose.ui.text.TextRange> {
    if (m.optJSONObject("anhang") != null && m.optString("text").isBlank()) return emptyList()
    val (plain, spans) = io.github.veritasx1.lichat.core.Langtext.shown(m.optString("text"), part)
    if (m.optString("effekt") == "tinte") return listOf(androidx.compose.ui.text.TextRange(0, plain.length))
    return spans.filter { it.kind == "spoiler" }.map { androidx.compose.ui.text.TextRange(it.start, it.end) }
}

const val INK_WORDS = "verdeckt, zum Aufdecken doppeltippen"

/** What a screen reader hears of a message with a covered spoiler: the rest of the text, the spoiler as [INK_WORDS]. */
fun coveredForReader(raw: String, whole: Boolean, part: Pair<Int, Int>? = null): String {
    if (whole) return INK_WORDS
    val (plain, spans) = io.github.veritasx1.lichat.core.Langtext.shown(raw, part)
    return spans.filter { it.kind == "spoiler" }.sortedByDescending { it.start }
        .fold(plain) { shown, s -> shown.substring(0, s.start) + "($INK_WORDS)" + shown.substring(s.end) }
}

/** A message's text with its formatting (f005–f011, core/Format.kt), links and „@name“. */
fun formattedText(raw: String, linkColor: Color, textColor: Color, revealed: Boolean, onSpoiler: () -> Unit = {},
                  onTitledLink: (String) -> Unit = {}, covered: Boolean = false,
                  quoteColor: Color = textColor.copy(alpha = 0.7f), codeGround: Color = textColor.copy(alpha = 0.12f), part: Pair<Int, Int>? = null): androidx.compose.ui.text.AnnotatedString {
    val (plain, found) = io.github.veritasx1.lichat.core.Langtext.shown(raw, part)
    // f012 „Verdeckt“: the whole message is one spoiler
    val spans = if (covered) found + io.github.veritasx1.lichat.core.FormatSpan(0, plain.length, "spoiler") else found
    return androidx.compose.ui.text.buildAnnotatedString {
        append(plain)
        val lines = mutableMapOf<Int, MutableSet<String>>()          // decorations meet: underline and strike together
        for (span in spans) when (span.kind) {
            "fett" -> addStyle(androidx.compose.ui.text.SpanStyle(fontWeight = androidx.compose.ui.text.font.FontWeight.Bold), span.start, span.end)
            "kursiv" -> addStyle(androidx.compose.ui.text.SpanStyle(fontStyle = androidx.compose.ui.text.font.FontStyle.Italic), span.start, span.end)
            "unter", "durch" -> for (k in span.start until span.end) lines.getOrPut(k) { mutableSetOf() }.add(span.kind)
            "code" -> addStyle(androidx.compose.ui.text.SpanStyle(fontFamily = androidx.compose.ui.text.font.FontFamily.Monospace,
                background = codeGround), span.start, span.end)
            "zitat" -> {
                addStyle(androidx.compose.ui.text.SpanStyle(color = quoteColor, fontStyle = androidx.compose.ui.text.font.FontStyle.Italic), span.start, span.end)
                addStyle(androidx.compose.ui.text.ParagraphStyle(textIndent = androidx.compose.ui.text.style.TextIndent(10.sp, 10.sp)), span.start, span.end)
            }
            "spoiler" -> if (!revealed) {
                // covered: the letters are not drawn at all, the grains (Ink.kt) lie in their place – a tap uncovers them
                addStyle(androidx.compose.ui.text.SpanStyle(color = Color.Transparent), span.start, span.end)
                addLink(androidx.compose.ui.text.LinkAnnotation.Clickable("spoiler") { onSpoiler() }, span.start, span.end)
            }
            "link" -> {
                addLink(androidx.compose.ui.text.LinkAnnotation.Clickable(span.target ?: "") { onTitledLink(span.target ?: "") }, span.start, span.end)
                addStyle(androidx.compose.ui.text.SpanStyle(color = linkColor, textDecoration = androidx.compose.ui.text.style.TextDecoration.Underline), span.start, span.end)
            }
        }
        var k = 0
        val keys = lines.keys.sorted()
        while (k < keys.size) {
            val from = keys[k]; val kinds = lines[from]!!
            var to = from + 1
            while (lines[to] == kinds) to++
            val decorations = kinds.map { if (it == "unter") androidx.compose.ui.text.style.TextDecoration.Underline else androidx.compose.ui.text.style.TextDecoration.LineThrough }
            addStyle(androidx.compose.ui.text.SpanStyle(textDecoration = androidx.compose.ui.text.style.TextDecoration.combine(decorations)), from, to)
            k = keys.indexOfFirst { it >= to }.takeIf { it >= 0 } ?: keys.size
        }
        val covered = spans.filter { it.kind == "link" || it.kind == "code" || (it.kind == "spoiler" && !revealed) }
        val links = io.github.veritasx1.lichat.core.findLinks(plain).filter { l -> covered.none { it.start <= l.range.last && l.range.first < it.end } }
        for (link in links) {
            addLink(androidx.compose.ui.text.LinkAnnotation.Url(link.target, androidx.compose.ui.text.TextLinkStyles(
                androidx.compose.ui.text.SpanStyle(color = linkColor, textDecoration = androidx.compose.ui.text.style.TextDecoration.Underline))),
                link.range.first, link.range.last + 1)
        }
        for (match in io.github.veritasx1.lichat.core.MENTION.findAll(plain)) {
            if (links.any { it.range.first <= match.range.last && match.range.first <= it.range.last }) continue
            addStyle(androidx.compose.ui.text.SpanStyle(fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold), match.range.first, match.range.last + 1)
        }
    }
}

/** A link with a title tapped (f011): its real address first, like Telegram – a title can say anything. */
@Composable
fun LinkCheck(url: String, onCancel: () -> Unit, title: String = "Link öffnen?", note: String? = null) {
    val colors = palette()
    val context = androidx.compose.ui.platform.LocalContext.current
    androidx.compose.ui.window.Dialog(onDismissRequest = onCancel) {
        Column(Modifier.width(270.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell)) {
            BasicText(title, style = style(17f, 600, colors.label).copy(textAlign = TextAlign.Center),
                modifier = Modifier.fillMaxWidth().padding(top = 18.dp, start = 16.dp, end = 16.dp))
            BasicText(url, style = style(13f, 400, colors.label).copy(textAlign = TextAlign.Center),
                modifier = Modifier.fillMaxWidth().heightIn(max = 220.dp).verticalScroll(rememberScrollState()).padding(start = 16.dp, end = 16.dp, top = 4.dp, bottom = if (note == null) 18.dp else 8.dp))
            if (note != null) BasicText(note, style = style(13f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, bottom = 18.dp))
            Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
            Row(Modifier.fillMaxWidth().height(barHeight(44.dp))) {
                BasicText("Abbrechen", style = style(17f, 400, colors.accent).copy(textAlign = TextAlign.Center),
                    modifier = Modifier.weight(1f).fillMaxHeight().clickable(role = Role.Button, onClick = onCancel).wrapContentHeight())
                Box(Modifier.width(0.5.dp).fillMaxHeight().background(colors.separator))
                BasicText("Öffnen", style = style(17f, 600, colors.accent).copy(textAlign = TextAlign.Center),
                    modifier = Modifier.weight(1f).fillMaxHeight().clickable(role = Role.Button) {
                        onCancel()
                        runCatching { context.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(url))) }
                    }.wrapContentHeight())
            }
        }
    }
}

/** „@name“ bold and links tappable in a bubble (cards d54175ed, 22c918ce): a tap on a link opens it (browser, mail, phone);
 *  underlined in the bubble's own colour. No preview is fetched. */
fun withMentions(text: String, linkColor: Color = Color.Unspecified): androidx.compose.ui.text.AnnotatedString = androidx.compose.ui.text.buildAnnotatedString {
    append(text)
    val links = io.github.veritasx1.lichat.core.findLinks(text)
    for (link in links) {
        addLink(androidx.compose.ui.text.LinkAnnotation.Url(link.target, androidx.compose.ui.text.TextLinkStyles(
            androidx.compose.ui.text.SpanStyle(color = linkColor, textDecoration = androidx.compose.ui.text.style.TextDecoration.Underline))),
            link.range.first, link.range.last + 1)
    }
    for (match in io.github.veritasx1.lichat.core.MENTION.findAll(text)) {
        if (links.any { it.range.first <= match.range.last && match.range.first <= it.range.last }) continue
        addStyle(androidx.compose.ui.text.SpanStyle(fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold), match.range.first, match.range.last + 1)
    }
}

/** The bubble with its reactions small at its lower right corner (Olaf: „unten rechts“ – for every bubble, Michelle a7d9d987). */
@Composable
fun Reacted(message: JSONObject, account: Account, modifier: Modifier = Modifier, bubble: @Composable () -> Unit) {
    val reactions = message.optJSONObject("reaktionen")
    val has = reactions != null && reactions.length() > 0
    Box(modifier.padding(bottom = if (has) 14.dp else 0.dp)) {
        bubble()
        if (has) ReactionBadge(reactions!!, account, Modifier.align(Alignment.BottomEnd).offset(x = 6.dp, y = 14.dp))
    }
}

/** Each emoji once, with a number when several chose it. */
@Composable
fun ReactionBadge(reactions: JSONObject, account: Account, modifier: Modifier = Modifier) {
    val colors = palette()
    val counts = reactions.keys().asSequence().map { reactions.getString(it) }.groupingBy { it }.eachCount()
    val who = reactions.keys().asSequence().joinToString(", ") {
        "${if (it == account.username) "Du" else account.display(it)}: ${tapbackWord(reactions.getString(it))}"
    }
    BasicText(counts.entries.joinToString(" ") { (emoji, n) -> if (n > 1) "$emoji $n" else emoji }, style = style(13f, 400, colors.label),
        modifier = modifier.clip(RoundedCornerShape(12.dp)).background(colors.cell)
            .border(1.dp, colors.background, RoundedCornerShape(12.dp)).padding(horizontal = 7.dp, vertical = 2.dp)
            .semantics { contentDescription = "Reaktionen – $who" })
}

/** Long press on a bubble, like iOS: the transcript dims, the bubble stays where it was and is lifted above it, the six
 *  tapbacks right above it and Antworten / Kopieren / who reacted right below – on the bubble's side (Michelle a7d9d987). */
@Composable
fun MessageMenu(message: JSONObject, account: Account?, mine: Boolean, at: androidx.compose.ui.geometry.Rect?, bubble: @Composable () -> Unit,
                onReact: (String) -> Unit, onReply: () -> Unit, onCopy: () -> Unit, onClose: () -> Unit,
                onEdit: (() -> Unit)? = null, onUnsend: (() -> Unit)? = null, onDelete: (() -> Unit)? = null,
                onForward: (() -> Unit)? = null, onShare: (() -> Unit)? = null, onPrivate: (() -> Unit)? = null, onSelect: (() -> Unit)? = null,
                pinned: Boolean = false, onPin: (() -> Unit)? = null, starred: Boolean = false, onStar: (() -> Unit)? = null,
                onInfo: (() -> Unit)? = null, onEndPoll: (() -> Unit)? = null, onWeb: (() -> Unit)? = null, onlyCopy: Boolean = false, onKeepSticker: (() -> Unit)? = null, everywhere: Boolean = false) {          // [everywhere]: deleting takes it from all my devices          // [onlyCopy]: the Fediverse – copying and deleting here
    val colors = palette()
    val me = account?.username.orEmpty()
    val reactions = message.optJSONObject("reaktionen") ?: JSONObject()
    val chosen = reactions.optString(me)
    var origin by remember { mutableStateOf(androidx.compose.ui.geometry.Offset.Zero) }
    var picking by remember { mutableStateOf(false) }
    // One step back: the emoji picker, then the menu – never the conversation behind it.
    androidx.activity.compose.BackHandler { if (picking) picking = false else onClose() }
    // Darker than before (Michelle 20eb5cc5): the lifted bubble stands out clearly.
    Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x99000000))
        .clickable(onClick = onClose).semantics { contentDescription = "Menü schließen" }) {
        if (picking) {
            // „+“ (Olaf 20eb5cc5): our own emoji picker at the bottom – categories, recently used, search.
            // Above the keyboard while searching (Michelle 20eb5cc5: it covered the results).
            EmojiPicker({ onReact(it) }, Modifier.align(Alignment.BottomCenter).fillMaxWidth()
                .windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime)).padding(8.dp))
            return@Box
        }
        androidx.compose.ui.layout.Layout(content = {
            val local = account == null || onlyCopy || message.optBoolean("morse")          // nobody else has it: no reaction, no answer
            if (local) Box(Modifier) else Row(Modifier.liMenueFlaeche().clip(RoundedCornerShape(24.dp)).background(colors.cell).clickable(enabled = false) {}.padding(horizontal = 6.dp, vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically) {
                val shown = if (chosen.isNotEmpty() && chosen !in TAPBACKS) TAPBACKS + chosen else TAPBACKS
                shown.forEach { emoji ->
                    BasicText(emoji, style = style(26f, 400, colors.label).copy(textAlign = TextAlign.Center),
                        modifier = Modifier.size(44.dp).clip(CircleShape).background(if (emoji == chosen) colors.accent.copy(alpha = 0.25f) else Color.Transparent)
                            .clickable { onReact(if (emoji == chosen) "" else emoji) }.padding(top = 5.dp)
                            .semantics { contentDescription = if (emoji == chosen) "Reaktion ${tapbackWord(emoji)} zurücknehmen" else "Mit ${tapbackWord(emoji)} reagieren" })
                }
                Box(Modifier.size(44.dp).clip(CircleShape).clickable { picking = true }.semantics { contentDescription = "Anderes Emoji" }, contentAlignment = Alignment.Center) {
                    Box(Modifier.size(36.dp).clip(CircleShape).background(colors.fill), contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Plus, colors.secondary, 18.dp) }
                }
                        }
            // its own node: read on its own, not merged into the full-screen backdrop that closes the menu
            Box(Modifier.semantics(mergeDescendants = true) {}) { bubble() }
            Column(Modifier.liMenueFlaeche().widthIn(min = 200.dp, max = 260.dp).heightIn(max = 420.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell)
                .clickable(enabled = false) {}.verticalScroll(rememberScrollState())) {
                @Composable
                fun row(label: String, color: Color = colors.label, action: () -> Unit) {
                    Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                    BasicText(label, style = style(17f, 400, color), modifier = Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = action).padding(14.dp))
                }
                if (!onlyCopy && !message.optBoolean("morse")) BasicText("Antworten", style = style(17f, 400, colors.label), modifier = Modifier.fillMaxWidth().clickable(onClick = onReply).padding(14.dp))
                onEndPoll?.let { row("Umfrage beenden", action = it) }
                onPrivate?.let { row("Privat antworten", action = it) }
                onKeepSticker?.let { row("Zu meinen Stickern", action = it) }
                onForward?.let { row("Weiterleiten", action = it) }
                if (message.optString("text").isNotEmpty()) {
                    Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                    BasicText("Kopieren", style = style(17f, 400, colors.label), modifier = Modifier.fillMaxWidth().clickable(onClick = onCopy).padding(14.dp))
                }
                // A link in it (22c918ce): copy or share it, like the iPhone's long press on a link.
                if (!onlyCopy) io.github.veritasx1.lichat.core.findLinks(message.optString("text")).firstOrNull()?.let { link ->
                    val context = androidx.compose.ui.platform.LocalContext.current
                    val shown = link.target.removePrefix("mailto:").removePrefix("tel:")
                    val clipboard = androidx.compose.ui.platform.LocalClipboardManager.current
                    Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                    BasicText("Link kopieren", style = style(17f, 400, colors.label), modifier = Modifier.fillMaxWidth()
                        .clickable { clipboard.setText(androidx.compose.ui.text.AnnotatedString(shown)); onClose() }.padding(14.dp))
                    Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                    BasicText("Link teilen …", style = style(17f, 400, colors.label), modifier = Modifier.fillMaxWidth().clickable {
                        runCatching { context.startActivity(android.content.Intent.createChooser(android.content.Intent(android.content.Intent.ACTION_SEND)
                            .setType("text/plain").putExtra(android.content.Intent.EXTRA_TEXT, shown), null)) }
                        onClose()
                    }.padding(14.dp))
                }
                if (!onlyCopy) onSelect?.let { row("Text auswählen", action = it) }
                onShare?.let { row("Teilen …", action = it) }
                if (!onlyCopy) onPin?.let { row(if (pinned) "Nicht mehr anheften" else "Anheften", action = it) }
                if (!onlyCopy) onStar?.let { row(if (starred) "Markierung entfernen" else "Markieren", action = it) }
                onWeb?.let { row("Im Browser öffnen", action = it) }
                if (!onlyCopy) onInfo?.let { row("Info", action = it) }
                onEdit?.let { edit ->
                    Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                    BasicText("Bearbeiten", style = style(17f, 400, colors.label), modifier = Modifier.fillMaxWidth().clickable(onClick = edit).padding(14.dp))
                }
                onDelete?.let { delete ->
                    Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                    BasicText(if (everywhere) "Löschen" else DELETE_HERE, style = style(17f, 400, colors.red), modifier = Modifier.fillMaxWidth().clickable(onClick = delete).padding(14.dp))
                }
                onUnsend?.let { unsend ->
                    Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                    BasicText("Nachricht zurückziehen", style = style(17f, 400, colors.red), modifier = Modifier.fillMaxWidth().clickable(onClick = unsend).padding(14.dp))
                }
                if (reactions.length() > 0) {
                    Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
                    BasicText(reactions.keys().asSequence().joinToString("\n") { "${if (it == me) "Du" else account?.display(it) ?: it}  ${reactions.getString(it)}" },
                        style = style(15f, 400, colors.secondary), modifier = Modifier.fillMaxWidth().padding(14.dp))
                }
            }
        }, modifier = Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime))
            .onGloballyPositioned { origin = it.positionInWindow() }) { parts, limits ->
            val loose = limits.copy(minWidth = 0, minHeight = 0)
            val margin = 12.dp.roundToPx()
            val gap = 8.dp.roundToPx()
            val bar = parts[0].measure(loose)
            val menu = parts[2].measure(loose)
            val room = (limits.maxHeight - bar.height - menu.height - 2 * gap - 2 * margin).coerceAtLeast(48.dp.roundToPx())
            val lifted = parts[1].measure(loose.copy(maxHeight = room))
            layout(limits.maxWidth, limits.maxHeight) {
                // Where the bubble is in the transcript, in this layout's coordinates (without one: in the middle).
                val place = at?.translate(-origin.x, -origin.y)
                val left = (place?.left?.toInt() ?: if (mine) limits.maxWidth - lifted.width - margin else margin)
                    .coerceIn(0, (limits.maxWidth - lifted.width).coerceAtLeast(0))
                val lowest = (limits.maxHeight - margin - menu.height - gap - lifted.height)
                val highest = margin + bar.height + gap
                val wanted = place?.top?.toInt() ?: ((limits.maxHeight - lifted.height) / 2)
                val top = wanted.coerceIn(highest, lowest.coerceAtLeast(highest))
                fun side(width: Int) = (if (mine) left + lifted.width - width else left).coerceIn(margin, (limits.maxWidth - width - margin).coerceAtLeast(margin))
                bar.place(side(bar.width), top - gap - bar.height)
                lifted.place(left, top)
                menu.place(side(menu.width), top + lifted.height + gap)
            }
        }
    }
}

/** What a message's menu can do beyond the basics (card 49bec05f) – the activity does the work. */
class MoreActions(
    val forward: (mid: String, toCid: String) -> Unit = { _, _ -> },
    val pin: (String?) -> Unit = {},
    val star: (String, Boolean) -> Unit = { _, _ -> },
    val privateReply: (JSONObject) -> Unit = {},
    val share: (JSONObject) -> Unit = {},
    val keepSticker: (JSONObject) -> Unit = {},
    val textFile: ((String) -> Unit)? = null,          // 198a12be: a text too long for a message
)

/** f043: where it goes – my other conversations, like the iPhone's share list. */
@Composable
fun ForwardSheet(account: Account, from: String, onPick: (String) -> Unit, onCancel: () -> Unit, title: String = "Weiterleiten an",
                 without: String? = null, action: String = "Senden") {      // [without]: a contact is not offered to the person it is; [action]: what the last step says
    val colors = palette()
    androidx.activity.compose.BackHandler(onBack = onCancel)
    val chats = remember { listOf(io.github.veritasx1.lichat.core.NOTES).filter { it != from } + account.visibleChats().filter { it != io.github.veritasx1.lichat.core.NOTES && it != from && !account.fedi.isFedi(it) && (without == null || account.others(it) != listOf(without)) } }
    // b29a8fec: a tap chooses, only the button sends; two people of the same name are told apart by their address
    var chosen by remember { mutableStateOf<String?>(null) }
    var query by remember { mutableStateOf("") }
    val note = io.github.veritasx1.lichat.core.NOTES
    val names = remember { chats.associateWith { if (it == note) io.github.veritasx1.lichat.core.NOTES_TITLE else account.title(it) } }
    val twice = remember { names.values.groupingBy { it.lowercase() }.eachCount().filterValues { it > 1 }.keys }
    fun below(c: String): String? = if (c == note || names.getValue(c).lowercase() !in twice) null else account.personOf(c)?.let { "@$it" } ?: "Gruppe, ${account.others(c).size + 1} Personen"
    val wanted = query.trim()
    val shown = chats.filter { c -> wanted.isEmpty() || names.getValue(c).contains(wanted, true) || c != note && account.others(c).any { it.contains(wanted, true) || account.display(it).contains(wanted, true) } }
    Column(Modifier.fillMaxSize().nothingBehind().background(colors.grouped).windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime))) {
        BarBox {
            BasicText(title, style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).semantics { heading() })
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Abbrechen", colors.accent, onClick = onCancel) }
        }
        if (chats.size > 1) Row(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 10.dp).fillMaxWidth().heightIn(min = 44.dp).clip(RoundedCornerShape(10.dp)).background(colors.fill).padding(horizontal = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            GlyphIcon(Glyph.Search, colors.secondary, 17.dp); Spacer(Modifier.width(6.dp))
            BasicTextField(query, { query = it }, singleLine = true, keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.None, autoCorrectEnabled = false),
                textStyle = style(17f, 400, colors.label), cursorBrush = androidx.compose.ui.graphics.SolidColor(colors.accent), modifier = Modifier.weight(1f).semantics { contentDescription = "Suchen" },
                decorationBox = { inner -> Box { if (query.isEmpty()) BasicText("Suchen", style = style(17f, 400, colors.secondary)); inner() } })
        }
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) { Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(colors.cell)) {
            if (shown.isEmpty()) BasicText(if (chats.isEmpty()) "Keine anderen Gespräche" else "Nichts gefunden", style = style(17f, 400, colors.secondary), modifier = Modifier.padding(14.dp))
            shown.forEachIndexed { k, c ->
                if (k > 0) Box(Modifier.padding(start = 62.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                val others = if (c == note) emptyList() else account.others(c); val name = names.getValue(c)
                Row(Modifier.fillMaxWidth().heightIn(min = 54.dp).selectable(c == chosen, role = Role.RadioButton) { chosen = c }.padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Avatar(name, if (c == note) null else if (others.size == 1) account.picture(others[0]) else account.groupPicture(c), 38.dp, c == note)
                    Column(Modifier.weight(1f).padding(start = 12.dp)) {
                        BasicText(name, style = style(17f, 400, colors.label))
                        below(c)?.let { BasicText(it, style = style(13f, 400, colors.secondary)) }
                    }
                    if (c == chosen) GlyphIcon(Glyph.Check, colors.accent, 20.dp)
                }
            }
        } }
        chosen?.let { c ->
            Row(Modifier.fillMaxWidth().background(colors.bar).padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                BasicText("An: " + names.getValue(c) + (below(c)?.let { " ($it)" } ?: ""), style = style(15f, 400, colors.label), maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f).padding(end = 12.dp))
                Box(Modifier.heightIn(min = 44.dp).clip(RoundedCornerShape(22.dp)).background(colors.mine).clickable(role = Role.Button) {
                    if (c == note) io.github.veritasx1.lichat.lookWork({ account.openNotes() }) { if (it != null) onPick(it) } else onPick(c)
                }.padding(horizontal = 20.dp), contentAlignment = Alignment.Center) { BasicText(action, style = style(17f, 600, colors.onMine)) }
            }
        }
    }
}

/** f057/f032/f033: when it went, and per person delivered / read – like „Info“ on the iPhone. */
@Composable
fun MessageInfoSheet(account: Account, cid: String, message: JSONObject, onClose: () -> Unit) {
    val colors = palette()
    androidx.activity.compose.BackHandler(onBack = onClose)
    val people = remember(message) { runCatching { account.messageInfo(cid, message.optString("mid")) }.getOrDefault(emptyList()) }
    val format = java.text.SimpleDateFormat("dd.MM. HH:mm", Locale.GERMANY)
    fun time(at: Long?) = at?.let { format.format(Date(it * 1000)) } ?: "–"
    Column(Modifier.fillMaxSize().nothingBehind().background(colors.grouped).windowInsetsPadding(WindowInsets.systemBars)) {
        BarBox {
            BasicText("Info", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).semantics { heading() })
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = onClose) }
        }
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(16.dp)) {
            BasicText(io.github.veritasx1.lichat.core.describe(message), style = style(15f, 400, colors.secondary), maxLines = 3, overflow = TextOverflow.Ellipsis)
            Spacer(Modifier.height(10.dp))
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(colors.cell).padding(14.dp)) {
                BasicText("${if (message.optString("status") == "geplant") "Geplant" else if (cid == io.github.veritasx1.lichat.core.NOTES) "Geschrieben" else "Gesendet"}  ${time(message.optLong("at"))}", style = style(17f, 400, colors.label))
                message.optLong("bearbeitet_am").takeIf { it > 0 }?.let { BasicText("Bearbeitet  ${time(it)}", style = style(15f, 400, colors.secondary)) }
            }
            Spacer(Modifier.height(18.dp))
            people.forEach { (person, got, read) ->
                Column(Modifier.fillMaxWidth().padding(bottom = 8.dp).clip(RoundedCornerShape(10.dp)).background(colors.cell).padding(14.dp)
                    .semantics(mergeDescendants = true) {}) {
                    BasicText(account.display(person), style = style(17f, 600, colors.label))
                    BasicText("Zugestellt  ${time(got)}", style = style(15f, 400, colors.secondary))
                    BasicText(if (account.receiptsFor(cid)) "Gelesen  ${time(read)}" else "Gelesen  (Lesebestätigungen aus)", style = style(15f, 400, colors.secondary))
                }
            }
        }
    }
}

/** f045: part of a message – the text to select and copy with the system's own handles. */
@Composable
fun SelectTextSheet(text: String, onClose: () -> Unit) {
    val colors = palette()
    androidx.activity.compose.BackHandler(onBack = onClose)
    Column(Modifier.fillMaxSize().background(colors.background).windowInsetsPadding(WindowInsets.systemBars)) {
        BarBox {
            BasicText("Text auswählen", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).semantics { heading() })
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = onClose) }
        }
        androidx.compose.foundation.text.selection.SelectionContainer(Modifier.verticalScroll(rememberScrollState()).padding(16.dp)) {
            BasicText(io.github.veritasx1.lichat.core.formatted(text).first, style = style(20f, 400, colors.label))
        }
    }
}

/** An invitation for someone new (Olaf 10.10.): its QR code (the invitation page – any phone camera opens it, LiChat
 *  takes server and code from it), the code to type instead, and the link to share. */
@Composable
fun InviteSheet(invite: Pair<String, String>?, onShare: (String) -> Unit, onClose: () -> Unit, came: String? = null, onTon: (() -> String)? = null) {
    val colors = palette()
    androidx.activity.compose.BackHandler(onBack = onClose)
    Column(Modifier.fillMaxSize().nothingBehind().background(colors.grouped).windowInsetsPadding(WindowInsets.systemBars), horizontalAlignment = Alignment.CenterHorizontally) {
        BarBox {
            BasicText("Jemanden einladen", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = onClose) }
        }
        Spacer(Modifier.height(24.dp))
        Box(Modifier.size(260.dp).clip(RoundedCornerShape(20.dp)).background(Color.White), contentAlignment = Alignment.Center) {
            if (invite != null) QrCode(invite.second, Modifier.size(236.dp).semantics { contentDescription = "QR-Code der Einladung" })
            else BasicText("…", style = style(17f, 400, colors.secondary))
        }
        invite?.let { (code, link) ->
            BasicText(code, style = style(22f, 600, colors.label).copy(letterSpacing = androidx.compose.ui.unit.TextUnit(1f, androidx.compose.ui.unit.TextUnitType.Sp)),
                modifier = Modifier.padding(top = 16.dp))
            BasicText("Die andere Person installiert LiChat und tippt auf „Einladung scannen“ – Server und Einladung sind dann schon " +
                "eingetragen, sie gibt nur noch ihren Namen ein und landet direkt im Gespräch mit dir. Die Einladung gilt 7 Tage, einmal.",
                style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp, vertical = 8.dp))
            BasicText("Link teilen", style = style(17f, 400, colors.accent), modifier = Modifier.clickable(role = Role.Button) { onShare(link) }.padding(12.dp))
            if (onTon != null) TonSenden("Per Ton gilt die Einladung nur 10 Minuten. $TON_HINT", makeLink = onTon)
            // 327fac86: who came with the played invitation – everybody in the room could have
            if (came != null) BasicText("$came hat sich mit deiner Einladung angemeldet.", style = style(15f, 600, colors.label).copy(textAlign = TextAlign.Center),
                modifier = Modifier.padding(horizontal = 32.dp, vertical = 12.dp))
        }
    }
}

/** What is being shared (47363330): [user]'s contact or mine (null); [sound]: the tones start at once. */
data class Sharing(val user: String?, val name: String, val sound: Boolean = false, val link: String? = null, val pin: String? = null, val error: String? = null)

/** What „Kontakt teilen“ offers besides the QR code. */
class SharingWays(val send: () -> Unit = {}, val link: () -> Unit = {}, val pin: () -> Unit = {}, val close: () -> Unit = {})

/** A contact on every way (89aae55d, 47363330): the QR code to scan, into a conversation here, as sound, as a link – mine with
 *  a PIN on request. */
@Composable
fun ContactCodeSheet(sharing: Sharing, username: String, ways: SharingWays) {
    val colors = palette()
    val mine = sharing.user == null
    androidx.activity.compose.BackHandler(onBack = ways.close)
    Column(Modifier.fillMaxSize().background(colors.grouped).pointerInput(Unit) { detectTapGestures { } }.windowInsetsPadding(WindowInsets.systemBars),
        horizontalAlignment = Alignment.CenterHorizontally) {
        BarBox {
            BasicText(if (mine) "Mein Kontakt" else "Kontakt teilen", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).semantics { heading() })
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = ways.close) }
        }
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Spacer(Modifier.height(12.dp))
            Box(Modifier.size(240.dp).clip(RoundedCornerShape(20.dp)).background(Color.White), contentAlignment = Alignment.Center) {
                if (sharing.link != null) QrCode(sharing.link, Modifier.size(216.dp).semantics { contentDescription = "QR-Code zum Hinzufügen von $username" })
                else if (sharing.error == null) BasicText("…", style = style(17f, 400, Color.Gray))
            }
            BasicText(sharing.name, style = style(20f, 600, colors.label), modifier = Modifier.padding(top = 14.dp))
            if (sharing.name != username) BasicText(username, style = style(15f, 400, colors.secondary))
            BasicText(if (mine) "Wer diesen Code mit LiChat scannt, landet direkt im Gespräch mit dir. Er enthält deinen Benutzernamen, den Server und Prüfsummen deiner Schlüssel. Schreibt dein Server mit anderen Servern, steht auch der Schlüssel darin, mit dem dir Personen von dort schreiben können."
                else "Geteilt werden nur Benutzername, Server und Fingerabdruck der Schlüssel. Beim Empfänger gilt der Kontakt als ungeprüft.",
                style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp, vertical = 8.dp))
            if (sharing.error != null) BasicText(sharing.error, style = style(15f, 400, colors.red).copy(textAlign = TextAlign.Center),
                modifier = Modifier.padding(horizontal = 32.dp, vertical = 8.dp).saidAtOnce())
            if (sharing.link != null) {
                TextButton("In LiChat senden …", colors.accent, onClick = ways.send)
                TonSenden(label = "Per Ton teilen", atOnce = sharing.sound) { sharing.link }
                TextButton("Link teilen …", colors.accent, onClick = ways.link)
            }
            if (mine && sharing.pin != null) {
                BasicText(sharing.pin, style = style(34f, 600, colors.label).copy(letterSpacing = androidx.compose.ui.unit.TextUnit(4f, androidx.compose.ui.unit.TextUnitType.Sp)),
                    modifier = Modifier.semantics { contentDescription = "PIN ${sharing.pin.toList().joinToString(" ")}" })
                BasicText("10 Minuten gültig, nur einmal", style = style(13f, 400, colors.secondary))
            } else if (mine) TextButton("PIN erzeugen", colors.accent, onClick = ways.pin)
        }
    }
}

/** A message that is only a contact link (47363330): whose contact, and „Hinzufügen“ for the others. */
@Composable
private fun ContactCard(name: String, mine: Boolean, modifier: Modifier, shown: String, picture: ByteArray?, onAdd: (() -> Unit)?) {
    val colors = palette()
    Column(modifier.width(androidx.compose.foundation.layout.IntrinsicSize.Max).clip(RoundedCornerShape(18.dp)).background(if (mine) colors.mine else colors.theirs).padding(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Avatar(shown, picture, 40.dp)
            Column(Modifier.padding(start = 10.dp, end = 6.dp)) {
                BasicText(shown, style = style(17f, 600, if (mine) colors.onMine else colors.label))
                BasicText(if (shown == name) "Kontakt" else "Kontakt · $name", style = style(13f, 400, colors.quiet(mine, 0.7f)))
            }
        }
        if (onAdd != null) BasicText("Hinzufügen", style = style(17f, 600, colors.accent).copy(textAlign = TextAlign.Center),
            modifier = Modifier.fillMaxWidth().padding(top = 8.dp).clip(RoundedCornerShape(10.dp)).clickable(role = Role.Button, onClick = onAdd).background(colors.fill)
                .padding(horizontal = 20.dp, vertical = 10.dp))
    }
}

/** A photo waiting above the input (2fcc3eef): what was picked, its bytes (marked up, if so) and how it leaves. */
data class Staged(val uri: android.net.Uri, val bytes: ByteArray?, val once: Boolean = false, val secret: Boolean = false,
                  val markedUp: Boolean = false, val asFile: Boolean = false, val name: String = "Foto.jpg", val mime: String = "image/jpeg", val words: String = "")

/** A video or a file waiting above the input like a photo (b29a8fec): only where it lies, for it may be 2 GB. */
data class Waiting(val uri: android.net.Uri, val name: String, val mime: String, val asFile: Boolean, val size: Long = 0, val thumb: android.graphics.Bitmap? = null)

/** What the conversation can do with attachments (card 9780f3a0) – the activity does the work (pickers, recorder, files). */
/** 32c97057: stickers and pictures from the keyboard (Gboard, FUTO …) arrive here instead of being refused. */
@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
fun Modifier.stickerReceiver(take: (android.net.Uri) -> Unit): Modifier = contentReceiver { content ->
    if (!content.hasMediaType(androidx.compose.foundation.content.MediaType.Image)) return@contentReceiver content
    content.consume { item: android.content.ClipData.Item -> item.uri?.let { take(it); true } ?: false }
}

class AttachmentActions(
    /** „Ansehen“ on a link into a group (34cf8ab6). */
    val group: (String) -> Unit = {},
    /** … where I asked already and wait. */
    val groupAsked: (String) -> Boolean = { false },
    val plus: (() -> Unit)? = null,
    /** … where there is no conversation yet: with what is typed so far. */
    val plusWith: ((String) -> Unit)? = null,
    val micStart: (() -> Unit)? = null,
    val micStop: (send: Boolean) -> Unit = {},
    val open: (JSONObject) -> Unit = {},
    /** Seconds recorded so far, or null when not recording. */
    val recording: Int? = null,
    /** f0-12: ■ while recording (or letting go after holding the microphone) – keep it to hear first. */
    val micPreview: () -> Unit = {},
    /** A recording kept for hearing first: its seconds and whether it plays now – or null. */
    val recorded: Pair<Double, Boolean>? = null,
    /** ▶/⏸ on the recording kept. */
    val previewToggle: () -> Unit = {},
    /** f086: the recording rests, and ⏸/● on it. f095: this one to be heard once, and ① to choose it. */
    val recordRests: Boolean = false,
    /** The phone's microphone is not there yet. */
    val recordWaits: Boolean = false,
    val micPause: () -> Unit = {},
    val recordOnce: Boolean = false,
    val onRecordOnce: () -> Unit = {},
    /** „Behalten“ under a voice message that is about to go (f096): its mid. */
    val keepVoice: (String) -> Unit = {},
    /** Where the round video playing is seen (f097), null when it is out of sight. */
    val show: (android.view.Surface?) -> Unit = {},
    val videoShape: () -> Float = { 1f },
    /** The voice message playing now (its id). */
    val playing: String? = null,
    /** „Nicht gesendet“ tapped: send that message (its mid) again. */
    val retry: (String) -> Unit = {},
    /** Something was typed (with the switch on the others see „…“, card 884f7c8a). */
    val typing: () -> Unit = {},
    /** The voice message playing is paused (its place kept – 864041bf). */
    val paused: Boolean = false,
    /** (position, duration) in ms of the voice message loaded, or null. */
    val progress: () -> Pair<Int, Int>? = { null },
    /** Jump in the voice message playing (0…1 of its length). */
    val seek: (Float) -> Unit = {},
    /** The attachment's bytes (downloaded once, kept sealed on the phone) – for photos sharp in the bubble (ed0686a1). */
    val load: ((JSONObject) -> ByteArray)? = null,
    /** A one-time picture tapped (its mid): opened once, full screen, then gone (fe9f2029). */
    val openOnce: (String) -> Unit = {},
    /** Photos picked but not sent yet – they lie above the input like in Messages (2fcc3eef). */
    val staged: List<Staged> = emptyList(),
    /** × on a staged photo: take it out again. */
    val unstage: (Int) -> Unit = {},
    /** A staged photo tapped: its options (Markieren, Nur einmal ansehen, Verdeckt senden). */
    val openStaged: (Int) -> Unit = {},
    /** … and the videos and files, with what takes one out. */
    val waiting: List<Waiting> = emptyList(),
    val unwait: (Int) -> Unit = {},
    /** Send: the staged photos, the text as the caption of the last one. */
    val sendStaged: (String, String?) -> Unit = { _, _ -> },
    /** They could not go and lie there again (d32177f6): so does their text. */
    val wordsBack: String? = null, val onWordsBack: () -> Unit = {},
    /** Voice messages like Signal (1a682a79): the speed now, and a tap on „1×“ to change it. */
    val speed: Float = 1f,
    val cycleSpeed: () -> Unit = {},
    /** A message's tick state and time (my voice messages show them inside the bubble). */
    val tick: (JSONObject) -> Pair<String, Long>? = { null },
    /** How far my attachment (its mid) is up (0…1), or null when it is not going up now (cf647f61). */
    val uploading: (String) -> Float? = { null },
    /** An attachment (its id) being fetched and opened: how far (52726d8e). */
    val opening: (String) -> Float? = { null },
    /** The ring tapped: stop sending that attachment (its mid). */
    val cancelUpload: (String) -> Unit = {},
    val stopOpening: (String) -> Unit = {},
    /** A sticker or picture the keyboard hands over (32c97057). */
    val keyboardSticker: ((android.net.Uri) -> Unit)? = null,
    /** „Hinzufügen“ on a contact card (47363330): its link. */
    val contact: (String) -> Unit = {},
    /** A user name as I know them: shown name, picture, whether that is me. */
    val person: (String) -> Triple<String, ByteArray?, Boolean>? = { null },
    /** That name with my server's address (Adressen.kt); whether a contact link is of somebody on another server. */
    val fullName: (String) -> String = { it },
    val elsewhere: (String) -> Boolean = { false },
) {
    /** Something lies above the input: ↑ sends it. */
    val lies get() = staged.isNotEmpty() || waiting.isNotEmpty()
}

/** Secret pictures (f9e3f055) tapped open while the app runs – everywhere else they stay pixelated. */
object SecretShown {
    val ids = androidx.compose.runtime.mutableStateListOf<String>()
    const val SECONDS = 10
}

/** Pixelated here, from the picture itself: 6 blocks on the short side (f9e3f055; Michelle: 14 still showed stripes). */
fun pixelated(bitmap: androidx.compose.ui.graphics.ImageBitmap): androidx.compose.ui.graphics.ImageBitmap {
    val source = bitmap.asAndroidBitmap()
    val block = (minOf(source.width, source.height) / 6).coerceAtLeast(1)
    val small = android.graphics.Bitmap.createScaledBitmap(source, (source.width / block).coerceAtLeast(1), (source.height / block).coerceAtLeast(1), true)
    return android.graphics.Bitmap.createScaledBitmap(small, source.width, source.height, false).asImageBitmap()
}

/** A one-time picture's state, the same words as Account.onceState – worked out from the message alone. */
fun onceState(m: JSONObject, mine: Boolean, nowS: Long = System.currentTimeMillis() / 1000): String = when {
    mine && !m.has("stand") -> "eigen"          // a note of mine waits for me
    m.has("geoeffnet") -> "geoeffnet"
    nowS - m.optLong("at") > io.github.veritasx1.lichat.core.ONCE_DAYS * 86400L -> "abgelaufen"
    else -> "neu"
}

/** A one-time picture in the chat: never a preview, only what it is and where it stands (fe9f2029). */
@Composable
fun OnceBubble(m: JSONObject, mine: Boolean, playing: Boolean = false, paused: Boolean = false, uploading: Float? = null, onCancel: () -> Unit = {}, onOpen: () -> Unit) {
    val colors = palette()
    val state = onceState(m, mine)
    // a voice message to be heard once (f095): the sender cannot hear it either; while it plays a tap rests it
    val info = m.optJSONObject("anhang")
    val voice = info?.optString("art") == "sprache"
    val note = if (voice) when {
        playing -> if (paused) "Weiter anhören" else "Anhalten"
        state == "geoeffnet" || state == "eigen" && (m.optJSONObject("geoeffnet_von")?.length() ?: 0) > 0 -> "Angehört"
        state == "abgelaufen" -> "Abgelaufen"
        else -> "Einmal anhören"
    } else when (state) {
        "eigen" -> if ((m.optJSONObject("geoeffnet_von")?.length() ?: 0) > 0) "Geöffnet" else "Nur einmal ansehen"
        "neu" -> "Zum Ansehen antippen"
        "geoeffnet" -> "Geöffnet"
        else -> "Abgelaufen"
    }
    val active = state == "neu" || playing
    val seconds = info?.optDouble("dauer", 0.0)?.let { kotlin.math.round(it).toInt() } ?: 0
    val foreground = if (mine) colors.onMine else if (active) colors.label else colors.secondary
    Row(Modifier.clip(RoundedCornerShape(18.dp)).background(if (mine) colors.mine else colors.theirs)
        .tapOrMenu(active, onOpen).semantics { contentDescription = if (voice) "Sprachnachricht, $seconds Sekunden, $note" else "Foto, nur einmal, $note" }
        .padding(horizontal = 12.dp, vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) {
        if (uploading != null) UploadRing(uploading, foreground, Modifier.size(22.dp), onCancel)
        else Box(Modifier.size(22.dp).border(2.dp, if (active) colors.accent.takeIf { !mine } ?: colors.onMine else foreground, CircleShape),
            contentAlignment = Alignment.Center) { BasicText("1", style = style(12f, 700, if (active && !mine) colors.accent else foreground)) }
        Column(Modifier.padding(start = 10.dp)) {
            BasicText(if (voice) "Sprachnachricht  %d:%02d".format(seconds / 60, seconds % 60) else "Foto", style = style(16f, 600, foreground))
            BasicText(note, style = style(13f, 400, if (mine) colors.quiet(true, 0.85f) else colors.secondary))
        }
    }
}

/** A one-time picture full screen (fe9f2029): no screenshot (FLAG_SECURE also hides it in the app overview); Android 14+
 *  reports an attempt, which puts a fixed line into the chat. Closing it – „Fertig“, back, tap – and it is gone. */
@Composable
fun OnceViewer(bytes: ByteArray, secret: Boolean, words: String = "", onScreenshot: () -> Unit, onClose: () -> Unit) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val activity = context as? android.app.Activity
    val bitmap = remember(bytes) { FullImages.decode(bytes, 2048) }
    var hidden by remember(bytes) { mutableStateOf(secret) }
    androidx.compose.runtime.DisposableEffect(activity) {
        activity?.window?.addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE)
        val callback = if (android.os.Build.VERSION.SDK_INT >= 34 && activity != null)
            android.app.Activity.ScreenCaptureCallback { onScreenshot() }.also { activity.registerScreenCaptureCallback(activity.mainExecutor, it) } else null
        onDispose {
            if (android.os.Build.VERSION.SDK_INT >= 34 && callback != null) activity?.unregisterScreenCaptureCallback(callback as android.app.Activity.ScreenCaptureCallback)
            activity?.window?.clearFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE)
            (activity as? io.github.veritasx1.lichat.MainActivity)?.applyOverview()     // the app lock's protection stays (99eea3f7)
        }
    }
    androidx.activity.compose.BackHandler(onBack = onClose)
    // A tap only uncovers a secret one – closing is „Fertig“ or back (Michelle c5efaa9: the second tap of the opening
    // landed here and closed it before anything was seen).
    Box(Modifier.wholeScreen("Nur einmal ansehen").background(Color.Black).clickable(enabled = hidden) { hidden = false }
        .semantics { contentDescription = if (words.isEmpty() || hidden) "Foto" else "Foto: $words" }, contentAlignment = Alignment.Center) {
        if (bitmap != null) Image(if (hidden) pixelated(bitmap) else bitmap, contentDescription = null, contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize())
        Column(Modifier.align(Alignment.TopCenter).windowInsetsPadding(WindowInsets.statusBars).padding(top = 12.dp),
            horizontalAlignment = Alignment.CenterHorizontally) {
            BasicText("Nur einmal ansehen", style = style(15f, 600, Color.White))
            BasicText(if (hidden) "Zum Aufdecken antippen" else "Nach „Fertig“ ist das Foto weg", style = style(13f, 400, Color.White.copy(alpha = 0.75f)))
        }
        Box(Modifier.align(Alignment.TopEnd).windowInsetsPadding(WindowInsets.statusBars).padding(8.dp)) { TextButton("Fertig", Color.White, 600, onClick = onClose) }
        if (words.isNotEmpty() && !hidden) BasicText(words, style = style(15f, 400, Color.White), maxLines = 6, overflow = TextOverflow.Ellipsis,
            modifier = Modifier.align(Alignment.BottomCenter).fillMaxWidth().background(Color(0x99000000)).windowInsetsPadding(WindowInsets.navigationBars).padding(horizontal = 16.dp, vertical = 10.dp))
    }
}

/** Before a photo leaves (fe9f2029, f9e3f055): normal, as a one-time picture, pixelated – or both. */
@Composable
fun PhotoSendSheet(bytes: ByteArray?, onCancel: () -> Unit, onMarkup: ((once: Boolean, secret: Boolean, words: String) -> Unit)? = null, startOnce: Boolean = false, startSecret: Boolean = false,
                   confirm: String = "Senden", backKeeps: Boolean = false, startWords: String = "", onSend: (once: Boolean, secret: Boolean, words: String) -> Unit) {
    val colors = palette()
    var once by remember { mutableStateOf(startOnce) }
    var secret by remember { mutableStateOf(startSecret) }
    var words by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf(startWords) }
    val bitmap = remember(bytes) { bytes?.let { FullImages.decode(it, 2048) } }   // 5c3cd71a: sharp on a phone screen (600 looked blurry)
    // 5c3cd71a: for a staged photo, back (gesture or key) is „Fertig“ – what was switched stays
    androidx.activity.compose.BackHandler { if (backKeeps) onSend(once, secret, words.trim()) else onCancel() }
    Column(Modifier.wholeScreen("Foto senden").background(colors.grouped).windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime))) {
        BarBox(Modifier.zIndex(1f)) {
            Box(Modifier.align(Alignment.CenterStart).padding(start = 8.dp)) { TextButton("Abbrechen", colors.accent, onClick = onCancel) }
            BasicText("Foto", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton(confirm, colors.accent, 600) { onSend(once, secret, words.trim()) } }
        }
        // 5c3cd71a: a tall picture (a screenshot) fits into the space between – it used to grow over „Abbrechen“/„Fertig“.
        Box(Modifier.weight(1f).fillMaxWidth().clipToBounds().padding(16.dp), contentAlignment = Alignment.Center) {
            if (bitmap != null) Image(if (secret) pixelated(bitmap) else bitmap, contentDescription = "Foto", contentScale = ContentScale.Fit,
                modifier = Modifier.aspectRatio(bitmap.width / bitmap.height.coerceAtLeast(1).toFloat(), matchHeightConstraintsFirst = true)
                    .clip(RoundedCornerShape(12.dp)))
        }
        val writing = WindowInsets.ime.getBottom(androidx.compose.ui.platform.LocalDensity.current) > 0          // then only the picture and its words, or the field would be below the edge
        // 4fb76dfd: draw on it before it leaves, like Apple's „Markieren“
        if (!writing && onMarkup != null && bytes != null) BasicText("Markieren", style = style(17f, 400, colors.accent).copy(textAlign = TextAlign.Center),
            modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { onMarkup(once, secret, words.trim()) }.padding(vertical = 10.dp))
        if (!writing) Section(null, footer = "Was man nur einmal ansehen kann, ist danach überall weg. Bildschirmfotos sperrt LiChat dabei, soweit das Gerät das kann. Ein verdecktes Foto zeigt sich erst nach einem Tippen.") {
            SwitchRow("Nur einmal ansehen", once) { once = it }
            Box(Modifier.fillMaxWidth().padding(start = 16.dp).height(0.5.dp).background(colors.separator))
            SwitchRow("Verdeckt senden", secret) { secret = it }
        }
        // cc5b47c2: for somebody who cannot see it
        if (!writing) Spacer(Modifier.height(16.dp))
        Section(null, footer = "Die Bildbeschreibung hilft Menschen, die das Bild nicht sehen können.") {
            BasicTextField(words, { new -> words = if (new.codePointCount(0, new.length) > io.github.veritasx1.lichat.core.WORDS_MAX) new.substring(0, new.offsetByCodePoints(0, io.github.veritasx1.lichat.core.WORDS_MAX)) else new },
                maxLines = 3, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.Sentences),
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp).semantics { contentDescription = "Bildbeschreibung" },
                decorationBox = { inner -> Box { if (words.isEmpty()) BasicText("Bildbeschreibung", style = style(17f, 400, colors.placeholder)); inner() } })
        }
        Spacer(Modifier.height(12.dp))
    }
}


/** The last line of a conversation in the list. */
internal fun lastLine(last: JSONObject, me: String): String = when {
    io.github.veritasx1.lichat.Telefon.rings(last) -> if (last.getJSONObject("anruf").optString("art") == "bild") "Videoanruf" else "Sprachanruf"          // 4c1c3971: not „missed“ yet
    last.optBoolean("system") -> last.optString("text")
    last.has("stand") -> io.github.veritasx1.lichat.core.describe(last)          // a note to myself
    last.optString("from") == me -> "Du: " + io.github.veritasx1.lichat.core.describe(last)
    else -> io.github.veritasx1.lichat.core.describe(last)
}

/** Photos in the bubbles at display size (Olaf ed0686a1: the 320 px preview blown up was blurry): decoded once, kept
 *  here while the app runs (24 photos), the small preview shows until then. */
object FullImages {
    val cache = android.util.LruCache<String, androidx.compose.ui.graphics.ImageBitmap>(24)
    const val PIXELS = 900
    /** The largest picture shown at full size (f52b9828). */
    const val MOST = 24_000_000L

    /** A chosen photo, small, just as it will arrive: made ready like the one that is sent, never the file as it lies (d8672ef2). Takes a moment. */
    fun asSent(bytes: ByteArray): androidx.compose.ui.graphics.ImageBitmap? =
        try { decode(io.github.veritasx1.lichat.core.Pictures.photo(bytes).second, 320) } catch (_: Exception) { null } catch (_: OutOfMemoryError) { null } ?: decode(bytes, 240)

    fun decode(bytes: ByteArray, target: Int = PIXELS): androidx.compose.ui.graphics.ImageBitmap? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= target) sample *= 2
        while ((bounds.outWidth / sample).toLong() * (bounds.outHeight / sample) > MOST) sample *= 2
        // a small phone with little left: rather half as sharp than nothing at all
        repeat(3) { try { return BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })
            ?.let { io.github.veritasx1.lichat.core.Pictures.turned(it, bytes) }?.asImageBitmap() } catch (_: OutOfMemoryError) { sample *= 2 } }
        return null
    }
}

/** Under my bubble, grey: the time and ◷ / ✓ / ✓✓ / blue ✓✓ (17 × 11, line 1.6, round ends – Olaf's scheme with Jaques,
 *  card db70d358). Not sent: a red line, a tap sends it again. */
/** f020: the quick times for „Später senden“ – in an hour, this evening at 20:00 (while it is still ahead), tomorrow 09:00. */
fun laterChoices(now: Calendar = Calendar.getInstance()): List<Pair<String, Long>> {
    fun at(days: Int, hour: Int) = (now.clone() as Calendar).apply { add(Calendar.DAY_OF_YEAR, days); set(Calendar.HOUR_OF_DAY, hour)
        set(Calendar.MINUTE, 0); set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0) }.timeInMillis / 1000
    val hour = now.timeInMillis / 1000 + 3600
    return listOfNotNull("In einer Stunde" to hour, ("Heute 20:00" to at(0, 20)).takeIf { it.second > hour }, "Morgen 09:00" to at(1, 9))
}

/** f020: when a planned message goes – „heute 20:00“, „morgen 09:00“, „Mo., 13.10. 09:00“. */
fun plannedWhen(at: Long): String {
    val then = Calendar.getInstance().apply { timeInMillis = at * 1000 }
    val now = Calendar.getInstance()
    val days = then.get(Calendar.DAY_OF_YEAR) - now.get(Calendar.DAY_OF_YEAR) + 365 * (then.get(Calendar.YEAR) - now.get(Calendar.YEAR))
    val time = SimpleDateFormat("HH:mm", Locale.GERMANY).format(Date(at * 1000))
    return when (days) { 0 -> "heute $time"; 1 -> "morgen $time"; else -> SimpleDateFormat("EE, dd.MM.", Locale.GERMANY).format(Date(at * 1000)) + " $time" }
}

@Composable
fun TickLine(tick: Pair<String, Long>, at: Long, onRetry: () -> Unit) {
    val colors = palette()
    val (state, whenAt) = tick
    val time = SimpleDateFormat("HH:mm", Locale.GERMANY).format(Date(at * 1000))
    if (state == "geplant") {
        // f020: planned – when it goes, and a tap sends it now
        BasicText("Geplant: ${plannedWhen(at)} · Jetzt senden", style = style(11f, 400, colors.accent).copy(textAlign = TextAlign.End),
            modifier = Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onRetry).padding(end = 4.dp, top = 1.dp, bottom = 2.dp))
        return
    }
    if (state == "verpasst") {          // back out of „Zuletzt gelöscht“ or a backup, its time over: only a tap sends it (f9adb61d)
        Row(Modifier.fillMaxWidth().padding(end = 4.dp), horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically) {
            BasicText("Nicht gesendet, die geplante Zeit ist vorbei.", style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.End), modifier = Modifier.weight(1f, fill = false))
            Box(Modifier.heightIn(min = 44.dp).clickable(role = Role.Button, onClick = onRetry).padding(start = 6.dp), contentAlignment = Alignment.Center) {
                BasicText("Jetzt senden", style = style(13f, 600, colors.accent)) }
        }
        return
    }
    if (state == "fehler") {
        Box(Modifier.fillMaxWidth().heightIn(min = 44.dp).clickable(role = Role.Button, onClick = onRetry).padding(end = 4.dp), contentAlignment = Alignment.CenterEnd) {
            BasicText("Nicht gesendet – zum Wiederholen antippen", style = style(13f, 600, colors.red).copy(textAlign = TextAlign.End)) }
        return
    }
    if (state == "notiz") {          // a note to myself: only when
        BasicText(time, style = style(11f, 400, colors.secondary).copy(textAlign = TextAlign.End), modifier = Modifier.fillMaxWidth().padding(end = 4.dp, top = 1.dp, bottom = 2.dp))
        return
    }
    val words = when (state) { "wartet" -> "Wird gesendet"; "unterwegs" -> "Wartet auf Zustellung seit"; "zugestellt" -> "Zugestellt"; "gelesen" -> "Gelesen"; else -> "Gesendet" }
    val label = "$words " + SimpleDateFormat("HH:mm", Locale.GERMANY).format(Date(whenAt * 1000))
    Row(Modifier.fillMaxWidth().padding(end = 2.dp, top = 1.dp, bottom = 2.dp).semantics(mergeDescendants = true) { contentDescription = label },
        horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically) {
        BasicText(if (state == "unterwegs") "Wartet · $time" else time, style = style(11f, 400, colors.secondary))
        TickGlyph(state, if (state == "gelesen") colors.read else colors.secondary, Modifier.padding(start = 3.dp))
    }
}

/** ◷ waiting, ✓ sent, ✓✓ delivered / read – the mark alone (also inside a voice message's bubble, 1a682a79). */
@Composable
fun TickGlyph(state: String, color: Color, modifier: Modifier = Modifier) {
    run {
        androidx.compose.foundation.Canvas(modifier.size(17.dp, 11.dp)) {
            val s = size.width / 17f
            val stroke = androidx.compose.ui.graphics.drawscope.Stroke(width = (if (state == "wartet" || state == "unterwegs") 1.3f else 1.6f) * s,
                cap = androidx.compose.ui.graphics.StrokeCap.Round, join = androidx.compose.ui.graphics.StrokeJoin.Round)
            fun line(vararg p: Pair<Float, Float>) = drawPath(androidx.compose.ui.graphics.Path().apply {
                moveTo(p[0].first * s, p[0].second * s); p.drop(1).forEach { lineTo(it.first * s, it.second * s) } }, color, style = stroke)
            when (state) {
                "wartet", "unterwegs" -> { drawCircle(color, 4.3f * s, androidx.compose.ui.geometry.Offset(8.5f * s, 5.5f * s), style = stroke)
                              line(8.5f to 3.2f, 8.5f to 5.7f, 10.1f to 6.7f) }
                "gesendet" -> line(4f to 5.8f, 6.6f to 8.4f, 12.6f to 2.4f)
                else -> { line(1.2f to 5.8f, 3.8f to 8.4f, 9.8f to 2.4f); line(7.4f to 8.1f, 7.7f to 8.4f, 13.7f to 2.4f) }
            }
        }
    }
}

/** What holding ↑ offers (f012–f021): which sheet is open, the text it is for and how it goes out. */
class SendOptions {
    var menu by mutableStateOf(false)
    var later by mutableStateOf(false)
    var effect by mutableStateOf(false)
    var text by mutableStateOf("")
    var send: (silent: Boolean, later: Long?, effect: String?) -> Unit = { _, _, _ -> }
    /** Photos lie above the input: they go at once, with an effect or without. */
    var photos by mutableStateOf<List<Staged>>(emptyList())
    /** A note: nothing goes out, LiChat only reminds. */
    var toMyself = false
}

/** The sheets of [SendOptions], over the whole screen like every other sheet. 3a46c0cb: they were a window of their own (Dialog),
 *  which began under the status bar but was as tall as the screen – ✕ and ↑ lay below its edge. */
@Composable
fun SendOptionSheets(o: SendOptions) {
    val dark = palette().dark
    val systemDark = androidx.compose.foundation.isSystemInDarkTheme()
    val context = androidx.compose.ui.platform.LocalContext.current
    val keyboard = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    val focus = androidx.compose.ui.platform.LocalFocusManager.current
    val open = o.menu || o.later || o.effect
    LaunchedEffect(open) { if (open) { keyboard?.hide(); focus.clearFocus() } }     // it would lie over the sheet
    li.material.LiErscheinen(o.menu) { ChoiceSheet(if (o.photos.isNotEmpty()) listOf("Mit Effekt senden …") else listOf("Mit Effekt senden …", "Lautlos senden", "Später senden …"), -1, onChoose = { choice ->
        o.menu = false
        when (choice) { 0 -> o.effect = true; 1 -> o.send(true, null, null); else -> o.later = true }
    }, onCancel = { o.menu = false }) }
    // f012–f014, like holding the arrow on the iPhone: Blase | Bildschirm | Text with a preview of the message (Michelle)
    li.material.LiErscheinen(o.effect) {
        val text = remember { o.text }              // sending empties the input while the sheet still leaves
        val photos = remember { o.photos }
        val first by androidx.compose.runtime.produceState<android.graphics.Bitmap?>(null, photos) {
            value = photos.firstOrNull { !it.once && !it.secret }?.let { one -> kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { runCatching { io.github.veritasx1.lichat.core.Pictures.small(one.bytes ?: context.bytesOf(one.uri), 640) }.getOrNull() } }
        }
        EffectSheet(text, first, photos.isNotEmpty(), onSend = { kind -> if (o.effect) { o.effect = false; o.send(false, null, kind) } }, onCancel = { o.effect = false })
    }
    li.material.LiErscheinen(o.later) {
        val choices = remember { laterChoices() }
        ChoiceSheet(choices.map { it.first } + "Eigene Zeit …", -1, title = "Dein Handy muss dann an sein und Internet haben.".takeIf { !o.toMyself }, titleLines = Int.MAX_VALUE, onChoose = { k ->
            o.later = false
            if (k < choices.size) o.send(false, choices[k].second, null)
            else {
                // a day, then a time – the system's own pickers
                val now = Calendar.getInstance()
                // LiChat's own appearance (e18e7a37) also in the system's pickers; 0: as the system shows them anyway
                val look = if (dark == systemDark) 0 else if (dark) android.R.style.Theme_Material_Dialog_Alert else android.R.style.Theme_Material_Light_Dialog_Alert
                android.app.DatePickerDialog(context, look, { _, y, mo, d ->
                    android.app.TimePickerDialog(context, look, { _, h, mi ->
                        val at = Calendar.getInstance().apply { set(y, mo, d, h, mi, 0) }.timeInMillis / 1000
                        if (at > System.currentTimeMillis() / 1000) o.send(false, at, null)
                    }, now.get(Calendar.HOUR_OF_DAY) + 1, 0, true).show()
                }, now.get(Calendar.YEAR), now.get(Calendar.MONTH), now.get(Calendar.DAY_OF_MONTH)).apply { datePicker.minDate = now.timeInMillis }.show()
            }
        }, onCancel = { o.later = false })
    }
}

/** While a conversation sounds: no attachment, no microphone, no „…“ over the network. */
private val onlyText = AttachmentActions()

/** The input line like iOS 18: ⊕ on the left, the rounded field „LiChat“, inside it 🎤 while empty and the blue ↑ with
 *  text (Michelle b7a191c4: without a visible button it looked as if one could not send). While recording: the time, ✕, ↑. */
@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
fun InputBar(onSend: (String) -> Unit, actions: AttachmentActions = AttachmentActions(), preset: String? = null,
             mentions: ((String) -> List<Pair<String, String>>)? = null, draft: String = "", onDraft: (String) -> Unit = {},
             onSendWith: ((String, Boolean, Long?, String?) -> Unit)? = null, sendOptions: SendOptions? = null, sound: TonModus? = null,
             fedi: Boolean = false, takes: (String) -> Boolean = { true }, cleared: Int = 0, takesWith: (String) -> Boolean = takes) {      // [takes]: false – not sent, and what was typed stays; [takesWith]: the same for silent, later, with an effect; [cleared]: one more – it went another way
    val colors = palette()
    // The text with its cursor: after „Bearbeiten“ or a suggested name the cursor stands at the end (Michelle 4ceca163).
    // It starts with the draft left here before (979f9b22) and keeps it, a moment after each change.
    var field by remember { mutableStateOf(androidx.compose.ui.text.input.TextFieldValue(draft, androidx.compose.ui.text.TextRange(draft.length))) }
    LaunchedEffect(field.text, sound != null) { sound?.typed?.invoke(field.text) }          // Morse says how long it takes
    // While a message is being corrected, what was begun here waits: it comes back afterwards and stays the draft meanwhile (3fb086d0).
    var begun by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(field.text, begun) { kotlinx.coroutines.delay(400); onDraft(begun ?: field.text) }
    val latest by androidx.compose.runtime.rememberUpdatedState(begun ?: field.text)
    androidx.compose.runtime.DisposableEffect(Unit) { onDispose { onDraft(latest) } }     // leaving at once: the last letters too
    val text = field.text
    fun setText(value: String) { field = androidx.compose.ui.text.input.TextFieldValue(value, androidx.compose.ui.text.TextRange(value.length)) }
    // „@…“ at the end in a group: the members that fit as a row above the input, a tap writes „@name “ (card d54175ed).
    val typedMention = mentions?.let { Regex("(?:^|\\s)@([\\w.-]*)$").find(text) }
    val suggestions = typedMention?.let { mentions(it.groupValues[1]) }.orEmpty()
    if (suggestions.isNotEmpty()) Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(start = 12.dp, end = 12.dp, top = 6.dp)) {
        suggestions.forEach { (user, name) ->
            Box(Modifier.padding(end = 8.dp).heightIn(min = 44.dp).clip(RoundedCornerShape(16.dp)).clickable(role = androidx.compose.ui.semantics.Role.Button) {
                    val start = text.lastIndexOf('@')
                    setText(text.substring(0, start) + "@$user ")
                }.semantics { contentDescription = "$name erwähnen" }, contentAlignment = Alignment.Center) {
                BasicText(name, style = style(15f, 600, colors.accent), modifier = Modifier.clip(RoundedCornerShape(16.dp)).background(colors.fill).padding(horizontal = 12.dp, vertical = 6.dp))
            }
        }
    }
    // f005–f011, like „Formatieren“ on the iPhone: with text selected a row of formats above the input – a tap puts the
    // selection between the signs (*fett*, _kursiv_ …); the bubble shows it formatted (core/Format.kt).
    if (!fedi && !field.selection.collapsed) Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(start = 12.dp, end = 12.dp, top = 6.dp)
        .semantics { contentDescription = "Formatieren" }) {
        for ((label, sign, look) in TEXT_FORMATS) {
            BasicText(label, style = look(style(15f, 400, colors.label)), modifier = Modifier.padding(end = 8.dp).clip(RoundedCornerShape(16.dp))
                .background(colors.fill).clickable(role = Role.Button) {
                    val sel = field.selection
                    val a = minOf(sel.start, sel.end); val b = maxOf(sel.start, sel.end)
                    val wrapped = field.text.substring(0, a) + sign + field.text.substring(a, b) + sign + field.text.substring(b)
                    field = androidx.compose.ui.text.input.TextFieldValue(wrapped, androidx.compose.ui.text.TextRange(b + 2 * sign.length))
                }.padding(horizontal = 12.dp, vertical = 6.dp))
        }
    }
    // f028, like Math Notes: „87,60/4 =“ at the end – the result offered above the input, a tap puts it in
    val sum = remember(text) { if (suggestions.isEmpty()) io.github.veritasx1.lichat.core.calcSuggestion(text) else null }
    if (sum != null) Row(Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, top = 6.dp)) {
        BasicText("= $sum", style = style(15f, 600, colors.accent), modifier = Modifier.clip(RoundedCornerShape(16.dp)).background(colors.fill)
            .clickable(role = Role.Button) { setText(text.trimEnd() + " " + sum) }.padding(horizontal = 12.dp, vertical = 6.dp)
            .semantics { contentDescription = "Ergebnis $sum einsetzen" })
    }
    LaunchedEffect(actions.wordsBack) { actions.wordsBack?.let { back ->          // what was typed meanwhile stays behind it
        val there = begun ?: field.text; val all = if (there.isBlank() || there.trim() == back.trim()) back else "$back\n$there"
        if (begun != null) begun = all else setText(all); actions.onWordsBack() } }
    LaunchedEffect(preset) {          // „Bearbeiten“: the message's text to correct
        if (preset != null) { if (begun == null) begun = field.text; setText(preset) }
        else begun?.let { setText(it); begun = null }
    }
    // Picked photos lie in the input capsule above the text (2fcc3eef, like Messages – Michelle: inside, not above it):
    // × takes one out, a tap opens its options.
    @Composable
    fun StagedRow() = Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(start = 8.dp, end = 8.dp, top = 8.dp)) {
        actions.staged.forEachIndexed { index, item ->
            val thumb by androidx.compose.runtime.produceState<androidx.compose.ui.graphics.ImageBitmap?>(null, item.bytes) {
                value = item.bytes?.let { kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { FullImages.asSent(it) } } }
            Box(Modifier.padding(end = 8.dp).size(92.dp)) {          // the × takes 44 of it, the middle opens the photo
                Box(Modifier.fillMaxSize().clip(RoundedCornerShape(12.dp)).background(colors.fill).clickable(role = Role.Button) { actions.openStaged(index) }
                    .semantics { contentDescription = "Foto ${index + 1}" + (if (item.once) ", nur einmal ansehen" else "") + (if (item.secret) ", verdeckt" else "") + (if (item.words.isNotEmpty()) ": ${item.words}" else "") + if (fedi) " – Bildbeschreibung" else " – Optionen" }) {
                    thumb?.let { Image(if (item.secret) pixelated(it) else it, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize()) }
                }
                if (!fedi || item.bytes != null) Box(Modifier.align(Alignment.TopEnd).size(44.dp).clip(RoundedCornerShape(12.dp))          // 2152b684: the sign is small, what one hits is not
                    .clickable(role = Role.Button) { actions.unstage(index) }.semantics { contentDescription = "Foto ${index + 1} entfernen" }.padding(3.dp),
                    contentAlignment = Alignment.TopEnd) { Box(Modifier.size(22.dp).background(Color(0x99000000), CircleShape), contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, Color.White, 12.dp) } }
            }
        }
    }
    val keyboard = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    val focus = androidx.compose.ui.platform.LocalFocusManager.current
    val clearedBefore = remember { cleared }
    LaunchedEffect(cleared) { if (cleared != clearedBefore) setText("") }
    fun sendWith(silent: Boolean, later: Long?, effect: String? = null) { if (!takesWith(text)) return; if (actions.staged.isNotEmpty()) actions.sendStaged(text.trim(), effect) else onSendWith?.invoke(text, silent, later, effect); setText("") }
    val optionen = if (onSendWith != null) sendOptions else null
    androidx.compose.runtime.SideEffect { optionen?.let { it.text = text.trim(); it.photos = actions.staged; it.send = ::sendWith } }
    // f0-12, like Messages: holding the microphone records, letting go keeps it to hear first; a short tap records until ■ or ↑.
    // The microphone gives way to the recording row at once – so the letting go is watched here, on the row that stays.
    // Drawn to the left it is thrown away, as on Ubuntu; back again it is not.
    val density = androidx.compose.ui.platform.LocalDensity.current.density
    var armed by remember { mutableStateOf(false) }
    var held by remember { mutableStateOf<Boolean?>(null) }            // null: not held; true: letting go throws it away
    val holding by androidx.compose.runtime.rememberUpdatedState(actions)
    Row(Modifier.fillMaxWidth().windowInsetsPadding(WindowInsets.navigationBars.union(WindowInsets.ime))
        // The microphone lies where Android's „Zurück“ begins: drawing it to the left is mine here (Michelle 28.12.). Only at that end, and only while it is there.
        .systemGestureExclusion { all -> if (actions.micStart == null || actions.recording == null && (text.isNotBlank() || actions.lies || actions.recorded != null)) androidx.compose.ui.geometry.Rect.Zero
            else androidx.compose.ui.geometry.Rect(all.size.width - 96 * density, 0f, all.size.width.toFloat(), all.size.height.toFloat()) }
        .padding(horizontal = 12.dp, vertical = 8.dp)
        .pointerInput(Unit) {
            awaitEachGesture {
                val down = awaitFirstDown(requireUnconsumed = false)
                try {
                    var left = HOLD_MS           // until it counts as held
                    while (true) {
                        val event = if (held != null) awaitPointerEvent() else withTimeoutOrNull(left.coerceAtLeast(1)) { awaitPointerEvent() }
                        val speaks = armed && holding.recording != null
                        if (event == null) { if (!speaks) break; held = false; continue }          // break: it was not the microphone
                        val finger = event.changes.firstOrNull { it.id == down.id } ?: break
                        left = HOLD_MS - (finger.uptimeMillis - down.uptimeMillis)
                        if (finger.pressed) { if (held != null) held = finger.position.x - down.position.x < -DROP_AWAY.toPx(); continue }
                        // Taken away by Android (it says so with an up that is consumed already): kept, never thrown away for that.
                        if (speaks && (held != null || left <= 0)) if (held == true && !finger.isConsumed) holding.micStop(false) else holding.micPreview()
                        break
                    }
                } finally { armed = false; held = null }
            }
        },
        verticalAlignment = Alignment.Bottom) {
        (actions.plus ?: actions.plusWith?.let { begin -> { begin(text) } })?.let { plus ->
            Box(Modifier.padding(end = 4.dp).size(44.dp).clip(CircleShape)
                .clickable(role = Role.Button) { keyboard?.hide(); focus.clearFocus(); plus() }.semantics { contentDescription = "Anhang" }, contentAlignment = Alignment.Center) {
                Box(Modifier.size(34.dp).background(colors.fill, CircleShape), contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Plus, colors.secondary, 20.dp) }
            }
        }
        val kept = actions.recorded
        if (kept != null) {
            Row(Modifier.weight(1f).height(44.dp).clip(RoundedCornerShape(22.dp)).background(colors.theirs),
                verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button) { actions.micStop(false) }
                    .semantics { contentDescription = "Aufnahme löschen" }, contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, colors.secondary, 16.dp) }
                Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button) { actions.previewToggle() }
                    .semantics { contentDescription = if (kept.second) "Anhalten" else "Anhören" }, contentAlignment = Alignment.Center) {
                    GlyphIcon(if (kept.second) Glyph.Pause else Glyph.Play, colors.accent, 16.dp)
                }
                val whole = kotlin.math.round(kept.first).toInt()
                BasicText("%d:%02d".format(whole / 60, whole % 60), style = style(17f, 400, colors.label), maxLines = 1,
                    modifier = Modifier.weight(1f).padding(start = 6.dp).semantics { contentDescription = "Sprachnachricht, $whole Sekunden" })
                OnceChoice(actions)
                SendVoice(actions)
            }
            return@Row
        }
        val seconds = actions.recording
        if (seconds != null) {
            Row(Modifier.weight(1f).height(44.dp).clip(RoundedCornerShape(22.dp)).background(colors.theirs),
                verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button) { actions.micStop(false) }
                    .semantics { contentDescription = "Aufnahme verwerfen" }, contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, if (held == true) colors.red else colors.secondary, 16.dp) }
                Box(Modifier.padding(start = 6.dp).size(8.dp).clip(CircleShape).background(colors.red.copy(alpha = if (actions.recordRests || actions.recordWaits) 0.3f else 1f)))
                BasicText(if (actions.recordWaits) "Einen Moment …" else "%d:%02d".format(seconds / 60, seconds % 60), style = style(17f, 400, if (actions.recordRests || actions.recordWaits) colors.secondary else colors.label), maxLines = 1,
                    modifier = (if (held == null || actions.recordWaits) Modifier.weight(1f) else Modifier).padding(start = 8.dp).semantics { contentDescription = if (actions.recordWaits) "Das Mikrofon startet" else "${if (actions.recordRests) "Pausiert" else "Aufnahme"}, $seconds Sekunden" })
                if (actions.recordWaits) return@Row          // nothing to hear or to send yet, only to give up
                if (held != null) {          // letting go decides, there is nothing to press
                    BasicText(if (held == true) "Loslassen zum Verwerfen" else "‹ Nach links zum Verwerfen", style = style(15f, 400, if (held == true) colors.red else colors.secondary), maxLines = 1,
                        overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f).padding(horizontal = 12.dp))
                    return@Row
                }
                OnceChoice(actions)
                Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button) { actions.micPause() }
                    .semantics { contentDescription = if (actions.recordRests) "Weiter aufnehmen" else "Aufnahme pausieren" }, contentAlignment = Alignment.Center) {
                    if (actions.recordRests) Box(Modifier.size(14.dp).clip(CircleShape).background(colors.red)) else GlyphIcon(Glyph.Pause, colors.secondary, 16.dp)
                }
                Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button) { actions.micPreview() }
                    .semantics { contentDescription = "Aufnahme beenden und anhören" }, contentAlignment = Alignment.Center) {
                    Box(Modifier.size(12.dp).clip(RoundedCornerShape(2.dp)).background(colors.red))
                }
                SendVoice(actions)
            }
            return@Row
        }
        Box(Modifier.weight(1f).heightIn(min = 44.dp).clip(RoundedCornerShape(22.dp)).background(colors.background)
            .border(if (fedi) 1.dp else 0.5.dp, if (fedi) colors.fedi else colors.separator, RoundedCornerShape(22.dp))) {
            Column {
            if (actions.staged.isNotEmpty()) StagedRow()
            actions.waiting.forEachIndexed { index, one -> WaitingRow(one) { actions.unwait(index) } }
            BasicTextField(field, { field = it; if (it.text.isNotEmpty()) actions.typing() }, keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.Sentences, autoCorrectEnabled = true), textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
                modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 46.dp, top = 12.dp, bottom = 12.dp).semantics { contentDescription = if (fedi) "$FEDI_INPUT, unverschlüsselt" else "Nachricht" }
                    .let { m -> actions.keyboardSticker?.let { take -> m.stickerReceiver(take) } ?: m },
                decorationBox = { inner -> Box { if (text.isEmpty()) BasicText(if (fedi) FEDI_INPUT else if (sound != null) sound.placeholder else if (actions.staged.isNotEmpty()) "Text zum Foto" else actions.waiting.lastOrNull()?.let { if (!it.asFile && it.mime.startsWith("video/")) "Text zum Video" else "Text zur Datei" } ?: "LiChat", style = style(17f, 400, colors.placeholder)); inner() } })
            }
            if (sound != null) {
                val can = sound.ready && text.isNotBlank()
                Box(Modifier.align(Alignment.BottomEnd).size(44.dp).clip(CircleShape)
                    .clickable(enabled = can, role = Role.Button) { sound.send(text) { setText("") } }.semantics { contentDescription = sound.label },
                    contentAlignment = Alignment.Center) { Box(Modifier.size(32.dp).background(if (can) colors.mine else colors.fill, CircleShape), contentAlignment = Alignment.Center) { GlyphIcon(sound.glyph, if (can) colors.onMine else colors.secondary, 18.dp) } }
            }
            else if (text.isNotBlank() || actions.lies) Box(Modifier.align(Alignment.BottomEnd).size(44.dp).clip(CircleShape)
                // f020/f021, like Telegram and iOS: holding ↑ offers „Lautlos senden“ and „Später senden“
                .combinedClickable(role = Role.Button, onLongClick = { if (!actions.lies || actions.staged.isNotEmpty()) optionen?.menu = true }) {
                    if (takes(text)) { if (actions.lies) actions.sendStaged(text.trim(), null) else onSend(text); setText("") } }
                .semantics { contentDescription = "Senden"
                    if (optionen != null && (!actions.lies || actions.staged.isNotEmpty())) customActions = listOf(androidx.compose.ui.semantics.CustomAccessibilityAction("Weitere Sendeoptionen") { optionen.menu = true; true }) },
                contentAlignment = Alignment.Center) { Box(Modifier.size(32.dp).background(colors.mine, CircleShape), contentAlignment = Alignment.Center) { GlyphIcon(Glyph.ArrowUp, colors.onMine, 18.dp) } }
            else actions.micStart?.let { mic ->
                Box(Modifier.align(Alignment.BottomEnd).size(44.dp).clip(CircleShape)
                    .pointerInput(mic) { detectTapGestures(onPress = { armed = true; mic() }) }
                    .semantics(mergeDescendants = true) { contentDescription = "Sprachnachricht aufnehmen"; role = Role.Button
                        onClick(label = "Aufnehmen") { mic(); true } }, contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Mic, colors.secondary, 20.dp) }
            }
        }
    }
}

/** How high a conversation is (0141d42e): what is typed must be seen whole, so its head gives way. [measured] belongs to what fills the screen. */
internal class Room(val measured: Modifier, /** The head as one low line. */ val slim: Boolean, /** Between the keyboard and the status bar there is only room to write. */ val crowded: Boolean)

@Composable
internal fun roomHere(): Room {
    val density = androidx.compose.ui.platform.LocalDensity.current
    var height by remember { mutableStateOf(0) }
    val keyboard = WindowInsets.ime; val bar = WindowInsets.statusBars
    val crowded by remember(density, keyboard, bar) { androidx.compose.runtime.derivedStateOf {
        height > 0 && keyboard.getBottom(density) > 0 && height - keyboard.getBottom(density) - bar.getTop(density) < with(density) { 90.dp.toPx() + 60.dp.toPx() * fontScale } } }
    return Room(Modifier.onSizeChanged { height = it.height }, height > 0 && height < with(density) { 480.dp.toPx() }, crowded)
}

/** ↑ for a recording: looks like the one for text, but as large as everything one has to hit here (Michelle 28.12.). */
@Composable
private fun SendVoice(actions: AttachmentActions) {
    val colors = palette()
    Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button) { actions.micStop(true) }.semantics { contentDescription = "Sprachnachricht senden" }, contentAlignment = Alignment.Center) {
        Box(Modifier.size(32.dp).background(colors.mine, CircleShape), contentAlignment = Alignment.Center) { GlyphIcon(Glyph.ArrowUp, colors.onMine, 18.dp) }
    }
}

/** ① on a recording (f095): the others can hear it once, then it is gone. */
@Composable
private fun OnceChoice(actions: AttachmentActions) {
    val colors = palette()
    val on = actions.recordOnce
    Box(Modifier.size(44.dp).clip(CircleShape).toggleable(on, role = Role.Switch) { actions.onRecordOnce() }.semantics { contentDescription = "Einmal anhören, danach ist sie weg" }, contentAlignment = Alignment.Center) {
        Box(Modifier.size(20.dp).then(if (on) Modifier.background(colors.accent, CircleShape) else Modifier.border(1.5.dp, colors.secondary, CircleShape)), contentAlignment = Alignment.Center) {
            BasicText("1", style = style(12f, 700, if (on) colors.onMine else colors.secondary).copy(fontSize = with(androidx.compose.ui.platform.LocalDensity.current) { 12.dp.toSp() }))      // a sign in its ring: it does not grow with the letters
        }
    }
}

/** While something plays or rests midway (f091): on top of the conversation, at the bottom of the other pages – ⏸, whose it is (a tap goes there), the time left, the speed, ✕. It lies
 *  over what is there, so nothing moves. */
@Composable
fun VoiceBar(name: String, paused: Boolean, speed: Float, progress: () -> Pair<Int, Int>?, soft: Boolean = false, below: Boolean = false, onToggle: () -> Unit, onThere: () -> Unit, onSpeed: () -> Unit, onClose: () -> Unit) {
    val colors = palette()
    val left by androidx.compose.runtime.produceState(0, paused, name) {
        while (true) { progress()?.let { (at, length) -> value = maxOf(0, length - at + 999) / 1000 }; if (paused) break; kotlinx.coroutines.delay(200) }
    }
    val top = 58.dp + with(androidx.compose.ui.platform.LocalDensity.current) { 11.sp.toDp() } * 1.4f          // below the head of a conversation
    Box(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime)).padding(top = top, bottom = 76.dp, start = 12.dp, end = 12.dp).alpha(if (soft) 0f else 1f),
        contentAlignment = if (below) Alignment.BottomCenter else Alignment.TopCenter) {          // the other pages have their title there
        Row(Modifier.heightIn(min = 44.dp).clip(RoundedCornerShape(22.dp)).background(colors.theirs).border(0.5.dp, colors.separator, RoundedCornerShape(22.dp)), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button, onClick = onToggle).semantics { contentDescription = if (paused) "Weiter anhören" else "Wiedergabe anhalten" },
                contentAlignment = Alignment.Center) { GlyphIcon(if (paused) Glyph.Play else Glyph.Pause, colors.accent, 20.dp) }
            Row(Modifier.weight(1f, fill = false).clickable(role = Role.Button, onClick = onThere).padding(vertical = 10.dp).semantics(mergeDescendants = true) { contentDescription = "Zum Gespräch, $name" }) {
                BasicText(name, style = style(15f, 600, colors.label), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false).widthIn(max = 200.dp))
                BasicText("%d:%02d".format(left / 60, left % 60), style = style(15f, 400, colors.secondary), maxLines = 1, modifier = Modifier.padding(start = 8.dp))
            }
            BasicText(if (speed == 1.5f) "1,5×" else "${speed.toInt()}×", style = style(15f, 600, colors.accent), maxLines = 1,
                modifier = Modifier.clickable(role = Role.Button, onClick = onSpeed).padding(horizontal = 10.dp, vertical = 10.dp).semantics { contentDescription = "Geschwindigkeit ${if (speed == 1.5f) "1,5" else speed.toInt().toString()}-fach" })
            Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button, onClick = onClose).semantics { contentDescription = "Wiedergabe beenden" }, contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, colors.secondary, 16.dp) }
        }
    }
}

/** The formats offered for a selection (f005–f011): what the chip says, the sign around the text, how the chip looks. */
val TEXT_FORMATS: List<Triple<String, String, (androidx.compose.ui.text.TextStyle) -> androidx.compose.ui.text.TextStyle>> = listOf(
    Triple("Fett", "*", { it.copy(fontWeight = androidx.compose.ui.text.font.FontWeight.Bold) }),
    Triple("Kursiv", "_", { it.copy(fontStyle = androidx.compose.ui.text.font.FontStyle.Italic) }),
    Triple("Unterstrichen", "__", { it.copy(textDecoration = androidx.compose.ui.text.style.TextDecoration.Underline) }),
    Triple("Durchgestrichen", "~", { it.copy(textDecoration = androidx.compose.ui.text.style.TextDecoration.LineThrough) }),
    Triple("Code", "`", { it.copy(fontFamily = androidx.compose.ui.text.font.FontFamily.Monospace) }),
    Triple("Verdeckt", "||", { it }),
)

/** How far a swipe to the left pulls the bubbles aside for the times (f0-07). */
const val PEEK_DP = 64

/** Holding the microphone this long and letting go keeps the recording to hear first (f0-12); shorter is a tap. */
const val HOLD_MS = 400L
private val DROP_AWAY = 80.dp

/** A photo or video as its picture (rounded like a bubble), a voice message with ▶ and its length, a file with its name. */
@Composable
fun AttachmentBubble(info: JSONObject, mine: Boolean, playing: Boolean, load: ((JSONObject) -> ByteArray)? = null,
                     paused: Boolean = false, progress: () -> Pair<Int, Int>? = { null }, seek: (Float) -> Unit = {},
                     uploading: Float? = null, onCancel: () -> Unit = {}, speed: Float = 1f, onSpeed: () -> Unit = {},
                     unheard: Boolean = false, stamp: Pair<Pair<String, Long>, Long>? = null, opening: Float? = null, onStop: () -> Unit = {}, onOpen: () -> Unit) {
    val colors = palette()
    val kind = info.optString("art")
    val id = info.optString("id")
    val small = remember(id) {
        info.optString("vorschau").takeIf { it.isNotEmpty() }?.let { runCatching { java.util.Base64.getDecoder().decode(it) }.getOrNull() }
            ?.let { io.github.veritasx1.lichat.core.Pictures.small(it, 640)?.asImageBitmap() }
    }
    val hidden = info.optBoolean("geheim") && id !in SecretShown.ids
    // Uncovered, it is covered again after a few seconds like on the iPhone (Michelle: it stayed sharp)
    if (info.optBoolean("geheim") && !hidden) LaunchedEffect(id) { kotlinx.coroutines.delay(SecretShown.SECONDS * 1000L); SecretShown.ids.remove(id) }
    // The photo itself at display size replaces the preview (photos up to 15 MB, like Messages loads them) – a secret one
    // only once it was tapped open (Michelle c5efaa9: it stood sharp in the bubble after a minute).
    val full by androidx.compose.runtime.produceState(if (hidden) null else FullImages.cache.get(id), id, hidden) {
        if (!hidden && value == null && kind == "bild" && load != null && info.optLong("groesse") <= 15L * 1024 * 1024) {
            value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                runCatching { load(info) }.getOrNull()?.let { FullImages.decode(it) }
            }?.also { FullImages.cache.put(id, it) }
        }
    }
    val coarse = remember(id, small) { if (info.optBoolean("geheim")) small?.let { pixelated(it) } else null }
    val preview = if (hidden) coarse else full ?: small
    // An animated GIF runs in the bubble like in Messages (Michelle 999f37be) – still with „Animationen entfernen“.
    val gifBytes by androidx.compose.runtime.produceState<ByteArray?>(null, id) {
        if (!info.optBoolean("geheim") && info.optString("mime") == "image/gif" && load != null && android.os.Build.VERSION.SDK_INT >= 28)
            value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { runCatching { load(info) }.getOrNull() }
    }
    val label = when (kind) { "bild" -> io.github.veritasx1.lichat.core.pictureSaid(info); "video" -> "Video"; "sprache" -> "Sprachnachricht"; else -> "Datei ${info.optString("name")}" }
    if (kind == "sticker") {       // 32c97057: no bubble, cut out, animated
        StickerBubble(info, load, uploading, onCancel, onOpen)
        return
    }
    if ((kind == "bild" || kind == "video") && preview != null) {
        val width = 220.dp
        val height = width * (preview.height.toFloat() / preview.width.coerceAtLeast(1)).coerceIn(0.4f, 1.6f)
        Box(Modifier.size(width, height).clip(RoundedCornerShape(18.dp)).tapOrMenu { if (hidden) SecretShown.ids.add(id) else onOpen() }
            .semantics { contentDescription = if (hidden) "Verdecktes Foto, zum Aufdecken antippen" else label }, contentAlignment = Alignment.Center) {
            val bytes = gifBytes
            if (hidden) {
                Image(preview, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                Box(Modifier.fillMaxSize().background(Color(0x8C8E8E93)))      // frosted: no colours or shapes to make out
                BasicText("Verdecktes Foto", style = style(15f, 600, Color.White), modifier = Modifier.clip(RoundedCornerShape(12.dp))
                    .background(Color(0x66000000)).padding(horizontal = 10.dp, vertical = 4.dp))
            }
            else if (bytes != null && android.os.Build.VERSION.SDK_INT >= 28) GifView(bytes, Modifier.fillMaxSize())
            else Image(preview, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
            if (uploading != null) UploadRing(uploading, Color.White, Modifier.size(44.dp).clip(CircleShape).background(Color(0x99000000)), onCancel)
            else if (opening != null) UploadRing(opening, Color.White, Modifier.size(48.dp).clip(CircleShape).background(Color(0x99000000)), onStop.takeIf { opening < 0.95f }, "Wird geladen")
            else if (kind == "video") Box(Modifier.size(48.dp).clip(CircleShape).background(Color(0x99000000)), contentAlignment = Alignment.Center) {
                GlyphIcon(Glyph.Play, Color.White, 24.dp)
            }
        }
        return
    }
    if (kind == "sprache") {
        VoiceBubble(info, mine, playing, paused, progress, seek, speed, onSpeed, unheard, stamp, uploading, onCancel, onOpen)
        return
    }
    val foreground = if (mine) colors.onMine else colors.label
    Row(Modifier.widthIn(max = 280.dp).clip(RoundedCornerShape(18.dp)).background(if (mine) colors.mine else colors.theirs)
        .tapOrMenu(onTap = onOpen).semantics { contentDescription = label }.padding(horizontal = 12.dp, vertical = 9.dp),
        verticalAlignment = Alignment.CenterVertically) {
        if (uploading != null) UploadRing(uploading, foreground, Modifier.padding(end = 8.dp).size(28.dp), onCancel)
        run {
            if (opening != null) UploadRing(opening, foreground, Modifier.size(28.dp), onStop.takeIf { opening < 0.95f }, "Wird geladen") else GlyphIcon(Glyph.Document, foreground, 26.dp)
            Column(Modifier.padding(start = 8.dp)) {
                BasicText(info.optString("name", "Datei"), style = style(15f, 600, foreground), maxLines = 1, overflow = TextOverflow.Ellipsis)
                BasicText(if (opening == null) sizeText(info.optLong("groesse")) else if (opening >= 0.95f) "Wird geöffnet …" else "Wird geladen, ${(opening * 100).toInt()} %",
                    style = style(13f, 400, colors.quiet(mine, 0.8f)))
            }
        }
    }
}

fun sizeText(size: Long): String = when {
    size < 1024 -> "$size Byte"
    size < 1024 * 1024 -> "%.1f KB".format(Locale.GERMANY, size / 1024.0)
    size < 1L shl 30 -> "%.1f MB".format(Locale.GERMANY, size / 1048576.0)
    else -> "%.1f GB".format(Locale.GERMANY, size / 1073741824.0)
}

internal const val WAYS_HERE = "Nur für dieses Gespräch"
internal const val WAYS_ALL = "Für alle in der Nähe, unverschlüsselt"

/** The ⊕ choices, as an action sheet from the bottom with „Abbrechen“ (iOS 18). */
@Composable
fun AttachmentSheet(onPhotos: () -> Unit, onFile: () -> Unit, onCancel: () -> Unit, onCamera: (() -> Unit)? = null,
                    onAudio: (() -> Unit)? = null, onSticker: (() -> Unit)? = null, onSound: (() -> Unit)? = null, onRadio: (() -> Unit)? = null,
                    onMesh: (() -> Unit)? = null, onLight: (() -> Unit)? = null, onMorse: (() -> Unit)? = null, onMorseTone: (() -> Unit)? = null, onRound: (() -> Unit)? = null,
                    onPoll: (() -> Unit)? = null,
                    /** „Rundruf“: only the ways to everybody. */
                    calls: Boolean = false,
                    /** The group is too big for sounds: the entry stays and says so. */
                    soundTooMany: Boolean = false) {
    // f0-01/30a02f81, like Messages since iOS 17: the chat fades behind, above the input a list of round coloured symbols
    // with their names, left-aligned – no „Abbrechen“, a tap beside it or „zurück“ closes it.
    val colors = palette()
    androidx.activity.compose.BackHandler(onBack = onCancel)
    Box(Modifier.fillMaxSize().liAbdunkeln(if (colors.dark) Color(0x99000000) else Color(0xA6FFFFFF))
        .clickable(interactionSource = remember { androidx.compose.foundation.interaction.MutableInteractionSource() }, indication = null, onClick = onCancel)
        .semantics { contentDescription = "Anhang-Menü schließen" }, contentAlignment = Alignment.BottomStart) {
        Column(Modifier.liMenueFlaeche().windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime)).padding(start = 20.dp, bottom = 76.dp).verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            @Composable
            fun entry(label: String, glyph: Glyph, tint: Color, about: String? = null, on: Boolean = true, onClick: () -> Unit) {
                Row(Modifier.alpha(if (on) 1f else 0.5f).clip(RoundedCornerShape(26.dp)).clickable(on, role = Role.Button, onClick = onClick).padding(end = 16.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(44.dp).clip(CircleShape).background(tint), contentAlignment = Alignment.Center) { GlyphIcon(glyph, Color.White, 24.dp) }
                    Column(Modifier.padding(start = 14.dp)) {
                        BasicText(label, style = style(19f, 400, colors.label))
                        about?.let { BasicText(it, style = style(13f, 400, colors.secondary)) }
                    }
                }
            }
            @Composable
            fun heading(text: String) = BasicText(text, style = style(13f, 600, colors.secondary), modifier = Modifier.padding(top = 8.dp, end = 16.dp).semantics(mergeDescendants = true) { heading() })          // a node of its own, or it is read as part of the backdrop
            if (calls) {
                onSound?.let { entry("Zuhören und rufen", Glyph.Megaphone, Color(0xFF30B0C7), "Töne, Morsen und Bluetooth zugleich", onClick = it) }
                onMorse?.let { entry("Morsen mit Licht", Glyph.Morse, Color(0xFFFF9F0A), "Für alle sichtbar, mit der Kamera", onClick = it) }
                return@Column
            }
            onCamera?.let { entry("Kamera", Glyph.Camera, Color(0xFF8E8E93), onClick = it) }
            entry("Fotos", Glyph.Photo, Color(0xFF0A84FF), onClick = onPhotos)
            onSticker?.let { entry("Sticker", Glyph.Sticker, Color(0xFFFF2D55), onClick = it) }
            onAudio?.let { entry("Audio", Glyph.Mic, Color(0xFFFF9500), onClick = it) }
            onRound?.let { entry("Videonachricht", Glyph.Camera, Color(0xFFFF3B30), onClick = it) }
            entry("Dateien", Glyph.Document, Color(0xFF5856D6), onClick = onFile)
            onPoll?.let { entry("Umfrage", Glyph.Poll, Color(0xFF34C759), onClick = it) }
            // who can read it, before anyone chooses (Olaf 01.01., 56ed8ad4); what stands where is proven in LS-2027-415
            if (soundTooMany || listOf(onRadio, onSound, onLight, onMesh).any { it != null }) heading(WAYS_HERE)
            onRadio?.let { entry("Per Bluetooth", Glyph.Bluetooth, Color(0xFF0A84FF), "Schnell, verschlüsselt", onClick = it) }
            onSound?.let { entry("Per Ton", Glyph.Handset, Color(0xFF30B0C7), "Mit Tönen, verschlüsselt", onClick = it) }
            if (soundTooMany) entry("Per Ton", Glyph.Handset, Color(0xFF30B0C7), "Geht bis ${io.github.veritasx1.lichat.core.SOUND_PEOPLE} Personen", on = false) {}
            onLight?.let { entry("Per Licht", Glyph.Torch, Color(0xFFFF9F0A), "Mit Lichtblitzen, verschlüsselt", onClick = it) }
            onMesh?.let { entry("Per Funkgerät (Versuch)", Glyph.Mesh, Color(0xFF34C759), "Kilometerweit, verschlüsselt", onClick = it) }
            if (onMorse != null || onMorseTone != null) heading(WAYS_ALL)
            onMorse?.let { entry("Morsen mit Licht", Glyph.Morse, Color(0xFFFF9F0A), "Für alle sichtbar", onClick = it) }
            onMorseTone?.let { entry("Morsen mit Ton", Glyph.Morse, Color(0xFF30B0C7), "Für alle hörbar", onClick = it) }
        }
    }
}

// ---------------------------------------------------------------------------------------------- new message

@Composable
@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
fun NewMessage(problem: String?, onCancel: () -> Unit, people: List<Pair<String, String>> = emptyList(), onScan: () -> Unit = {},
               onMyCode: () -> Unit = {}, onPin: (String) -> Unit = {}, onPick: (String) -> Unit = {}, onInvite: () -> Unit = {}, onHear: () -> Unit = {}, whoInvites: String? = null,      // [whoInvites]: not I, but …
               onShare: (user: String?, sound: Boolean) -> Unit = { _, _ -> }, onLink: (String) -> Unit = {}, onCalls: (() -> Unit)? = null, onGroup: (() -> Unit)? = null, onNotes: (() -> Unit)? = null,
               note: String? = null, onAddress: (String) -> Unit = {}, onGroupLink: (String) -> Unit = {}, onFedi: ((address: String, text: String) -> Unit)? = null, fediBusy: Boolean = false, onMasto: (() -> Unit)? = null,       // [onFedi]: only while mine is on
               onAttach: ((List<String>, String) -> Unit)? = null,       // a photo or a file as the very first message: the conversation begins, what is typed goes along
               onSend: (List<String>, String) -> Unit) {
    val colors = palette()
    var to by remember { mutableStateOf("") }
    // The net is chosen here, an address never decides it (a18c028c).
    var there by remember { mutableStateOf(false) }
    val fedi = there && onFedi != null
    var missing by remember { mutableStateOf<String?>(null) }
    var pinOpen by remember { mutableStateOf(false) }
    var pin by remember { mutableStateOf("") }
    var shareMenu by remember { mutableStateOf<Pair<String, String>?>(null) }      // long press on a person: user, name
    val pasted = if (fedi) null else io.github.veritasx1.lichat.core.contactName(to)
    val invited = if (fedi) null else io.github.veritasx1.lichat.core.groupInvited(to)
    Column(Modifier.fillMaxSize().background(colors.background).windowInsetsPadding(WindowInsets.statusBars)) {
        BarBox {
            BasicText("Neue Nachricht", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Abbrechen", colors.accent, onClick = onCancel) }
        }
        if (onFedi != null) NetChoice(fedi) { there = it; missing = null }
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            BasicText("An:", style = style(17f, 400, colors.secondary))
            BasicTextField(to, { to = it }, singleLine = true, keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.None, autoCorrectEnabled = false), textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
                modifier = Modifier.weight(1f).padding(start = 8.dp).semantics { contentDescription = "An" },
                decorationBox = { inner -> Box { if (to.isEmpty()) BasicText(if (fedi) "Eine Adresse, zum Beispiel max@b.example" else "Benutzernamen, durch Komma getrennt", style = style(17f, 400, colors.placeholder)); inner() } })
        }
        Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
        // Nobody has to type an exact user name (Olaf 10.10., 89aae55d): people I know appear while typing (name or user
        // name, anywhere in it); a QR code or a PIN finds someone new and opens the conversation with them at once.
        val typed = to.substringAfterLast(',').trim().lowercase()
        val matches = if (typed.isEmpty()) people else people.filter { (user, name) -> typed in user || typed in name.lowercase() }
        if (fedi) Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            OpenLine(15f)
            BasicText("Dein Server und der andere Server können diese Nachrichten lesen.", style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 4.dp))
            // Mastodon filters private mentions of people one does not follow: „Zugestellt“ is true, and still nobody may notice
            BasicText(FEDI_FIRST, style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 8.dp))
        }
        else Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            if (typed.isEmpty() && to.isBlank()) {
                @Composable
                fun Action(label: String, glyph: Glyph, onClick: () -> Unit) = Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick)
                    .padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    GlyphIcon(glyph, colors.accent, 22.dp)
                    BasicText(label, style = style(17f, 400, colors.accent), modifier = Modifier.padding(start = 12.dp))
                }
                onNotes?.let { Action(io.github.veritasx1.lichat.core.NOTES_TITLE, Glyph.Pencil, it) }          // 807d3617
                onGroup?.let { Action("Neue Gruppe", Glyph.People, it) }          // without typing one user name (34cf8ab6)
                Action("QR-Code scannen", Glyph.Camera, onScan)
                Action("Kontakt per Ton empfangen", Glyph.Mic, onHear)
                Action("Meinen Kontakt teilen", Glyph.QrCode, onMyCode)
                onCalls?.let { Action("Rundruf an alle, die zuhören", Glyph.Megaphone, it) }
                onMasto?.let { Action("Jemandem auf Mastodon schreiben", Glyph.Person, it) }
                Action("PIN eingeben", Glyph.Keypad) { pinOpen = !pinOpen }
                if (whoInvites == null) Action("Jemanden einladen", Glyph.Envelope, onInvite)
                else BasicText(whoInvites, style = style(15f, 400, colors.secondary), modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp))
                if (pinOpen) Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    BasicTextField(pin, { pin = it.filter(Char::isLetterOrDigit).take(12) }, singleLine = true, textStyle = style(17f, 400, colors.label),
                        cursorBrush = SolidColor(colors.accent), modifier = Modifier.weight(1f).clip(RoundedCornerShape(10.dp)).background(colors.fill)
                            .padding(horizontal = 12.dp, vertical = 9.dp).semantics { contentDescription = "PIN" },
                        decorationBox = { inner -> Box { if (pin.isEmpty()) BasicText("PIN der anderen Person", style = style(17f, 400, colors.placeholder)); inner() } })
                    TextButton("Hinzufügen", colors.accent, 600) { if (pin.isNotBlank()) { onPin(pin); pin = ""; pinOpen = false } }
                }
                Box(Modifier.fillMaxWidth().padding(start = 16.dp).height(0.5.dp).background(colors.separator))
            }
            // a contact link pasted into „An:“
            if (invited != null) TextButton(if (invited.isEmpty()) "Einladung in eine Gruppe ansehen …" else "Einladung in die Gruppe „$invited“ ansehen …", colors.accent) { onGroupLink(to.trim()); to = "" }
            else if (pasted != null) TextButton("Kontakt $pasted hinzufügen …", colors.accent) { onLink(to.trim()); to = "" }
            // 8cfc426b: somebody by their whole address; who I do not know yet can be asked
            if (pasted == null && ',' !in to && Regex("@?[a-z0-9._-]{2,32}@[a-z0-9-]+(\\.[a-z0-9-]+)+(:[0-9]{1,5})?").matches(typed) && matches.none { it.first == typed })
                Row(Modifier.fillMaxWidth().clickable(role = Role.Button) { onAddress(typed) }.padding(horizontal = 16.dp, vertical = 12.dp)) {
                    BasicText("An $typed schreiben", style = style(17f, 400, colors.accent))
                }
            if (matches.isNotEmpty()) BasicText(if (typed.isEmpty()) "KONTAKTE" else "VORSCHLÄGE", style = style(13f, 400, colors.secondary),
                modifier = Modifier.padding(start = 16.dp, top = 14.dp, bottom = 4.dp))
            matches.take(30).forEach { (user, name) ->
                Row(Modifier.fillMaxWidth().combinedClickable(onLongClick = { shareMenu = user to name }) {
                    // a tap: straight into the conversation with them (only one person typed so far), else into the list
                    val before = to.substringBeforeLast(',', "").trim()
                    if (before.isEmpty()) onPick(user) else to = "$before, $user, "
                }.padding(horizontal = 16.dp, vertical = 8.dp).semantics { contentDescription = "$name ($user)" }, verticalAlignment = Alignment.CenterVertically) {
                    Avatar(name, null, 36.dp)
                    Column(Modifier.padding(start = 12.dp)) {
                        BasicText(name, style = style(17f, 400, colors.label))
                        if (name != user) BasicText(user, style = style(13f, 400, colors.secondary))
                    }
                }
            }
        }
        (missing ?: problem)?.let { BasicText(it, style = style(12f, 400, colors.red), modifier = Modifier.padding(horizontal = 16.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }) }
        if (missing == null && problem == null && note != null) BasicText(note, style = style(13f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp)
            .semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
        if (fedi) FediColors { InputBar(onSend = {}, onlyText, fedi = true, takes = { text ->
            // what is typed stays here until it is on its way
            missing = if (to.isBlank()) "An wen? Eine Adresse eintragen, zum Beispiel max@b.example." else fediTooLong(text)
            if (missing == null && !fediBusy) onFedi?.invoke(to.trim(), text)
            false
        }) }
        else {
            fun names() = to.split(',', ';', ' ').map { it.trim().lowercase() }.filter { it.isNotEmpty() }
            // what is typed stays until the conversation is there (the page goes then)
            InputBar(onSend = {}, takes = { text -> missing = if (io.github.veritasx1.lichat.core.Langtext.fits(text.trim())) null else io.github.veritasx1.lichat.core.Langtext.TOO_LONG; if (missing == null) onSend(names(), text); false }, actions = if (onAttach == null) onlyText else AttachmentActions(plusWith = { text ->
                missing = if (names().isEmpty()) "An wen? Benutzernamen eintragen." else null
                if (missing == null) onAttach(names(), text)
            }))
        }
    }
    shareMenu?.let { (user, name) -> ShareMenu(name, { shareMenu = null }) { onShare(user, it) } }
}

// ---------------------------------------------------------------------------------------------- details

@Composable
fun Details(account: Account, cid: String, version: Int, onBack: () -> Unit, onRemove: (String) -> Unit,
            group: GroupActions = GroupActions(), failed: String? = null, onFailedSeen: () -> Unit = {}) {
    if (account.fedi.isFedi(cid)) { FediDetails(account, cid, version, onBack, group.mute, group.fediBlock, failed, onFailedSeen, onTone = group.tone, onArchive = group.archive); return }
    if (cid == io.github.veritasx1.lichat.core.NOTES) { NotesDetails(account, version, onBack, group, failed, onFailedSeen); return }
    val colors = palette()
    val members = remember(version, cid) { runCatching { account.members(cid) }.getOrDefault(emptyList()) }
    val code = remember(version, cid) { runCatching { account.safetyCode(cid) }.getOrDefault("") }
    val title = account.title(cid)
    val others = account.others(cid)
    val chat = account.chat(cid)
    val isGroup = members.size > 2 || chat.optString("title").isNotEmpty()
    val active = chat.optString("removed").isEmpty() && !chat.has("wartet")
    var vanishing by remember(cid) { mutableStateOf(false) }
    // 34cf8ab6: who administers this group; null: everybody may do everything
    val roles = remember(version, cid) { if (isGroup && active) runCatching { account.roles.of(cid) }.getOrNull() else null }
    val administers = roles != null && account.username in roles.admins
    val mayAdd = roles == null || administers || roles.everybodyAdds
    val mayName = roles == null || administers || roles.everybodyNames
    var name by remember(cid, chat.optString("title")) { mutableStateOf(chat.optString("title")) }     // not by version: a message coming in must not undo the typing
    // 4da136eb (Olaf 10.10.: „ich brauche eine art auswahlmenü mit meinen kontakten“): pick people like in Messages
    var picking by remember(cid) { mutableStateOf(false) }
    if (picking) {
        AddPeopleSheet(remember(version) { account.knownPeople().map { it to account.display(it) } }, members.toSet(),
            onCancel = { picking = false }) { chosen -> picking = false; if (chosen.isNotEmpty()) group.add(chosen) }
        return
    }
    // ccc6a90d: neither is undone alone, so both ask first
    var removing by remember(cid) { mutableStateOf<String?>(null) }
    var leaving by remember(cid) { mutableStateOf(false) }
    var about by remember(cid) { mutableStateOf<String?>(null) }           // the person whose office is about to change
    var more by remember(cid) { mutableStateOf<String?>(null) }            // what an administrator can do with this person
    var beginning by remember(cid) { mutableStateOf(false) }
    var ending by remember(cid) { mutableStateOf(false) }
    val person = others.singleOrNull()?.takeIf { !isGroup }
    val picture = if (person != null) account.picture(person) else account.groupPicture(cid)
    // Olaf zu 8534fe11: a tap on the picture shows it big and whole
    var big by remember(cid) { mutableStateOf(false) }
    if (big && picture != null) {
        androidx.activity.compose.BackHandler { big = false }
        PhotoViewer(picture) { big = false }
        return
    }
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars.union(WindowInsets.ime))) {
        BarBox {
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = onBack) }
        }
        FailedNote(failed, onFailedSeen)
      Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
        Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
            Box(Modifier.clip(CircleShape).semantics { contentDescription = "Bild" }
                .clickable(enabled = picture != null || (isGroup && active && mayName)) { if (picture != null) big = true else group.picture() }) {
                Avatar(title, picture, 88.dp)
            }
            if (isGroup && active && mayName) BasicText("Bild ändern", style = style(15f, 400, colors.accent), modifier = Modifier.padding(top = 6.dp).clickable(onClick = group.picture))
            // Like Apple Contacts: my own picture of this person, only for me – „Zurücksetzen“ brings their shared one back
            if (person != null) Row(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                BasicText("Bild ändern", style = style(15f, 400, colors.accent), modifier = Modifier.clickable { group.contactPicture(person) })
                if (account.hasContactPicture(person))
                    BasicText("Zurücksetzen", style = style(15f, 400, colors.accent), modifier = Modifier.clickable { group.resetContactPicture(person) })
            }
            if (!isGroup || !active || !mayName) BasicText(title, style = style(22f, 600, colors.label), modifier = Modifier.padding(top = 10.dp, bottom = if (person != null) 2.dp else 20.dp))
            // 8cfc426b: what to tell somebody who asks how to reach this person – to select and copy
            val full = person?.let { account.addresses.full(it) }?.takeIf { it != title }
            if (person != null && full == null) Spacer(Modifier.height(18.dp))
            if (full != null) androidx.compose.foundation.text.selection.SelectionContainer {
                BasicText(full, style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(start = 24.dp, end = 24.dp, bottom = 20.dp))
            }
        }
        if (isGroup && active && mayName) {
          val focus = androidx.compose.ui.platform.LocalFocusManager.current
          val saveName = saveOnLeave({ name.trim() }, chat.optString("title").trim()) { group.rename(it) }
          Section("GRUPPENNAME", modifier = saveName.modifier, footer = "Name und Bild sehen nur die Mitglieder – sie stehen nie im Klartext auf dem Server.") {
            BasicTextField(name, { name = it }, singleLine = true, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.Words,
                    autoCorrectEnabled = true, imeAction = androidx.compose.ui.text.input.ImeAction.Done),
                keyboardActions = androidx.compose.foundation.text.KeyboardActions(onDone = { saveName.now(); focus.clearFocus() }),
                modifier = Modifier.fillMaxWidth().padding(16.dp).semantics { contentDescription = "Gruppenname" },
                decorationBox = { inner -> Box { if (name.isEmpty()) BasicText("Gruppenname", style = style(17f, 400, colors.placeholder)); inner() } })
          }
        }
        // Members only in a group – a single chat shows the person on top, like Messages (Michelle zu 8534fe11)
        if (isGroup) Section("${members.size} Personen", footer = if (group.write != null && members.any { it != account.username }) "Tipp auf eine Person, um ihr allein zu schreiben." else null) {
            members.forEachIndexed { i, member ->
                // an administrator gives or takes the office with „Mehr“; my own only when somebody else has it too
                val office = administers && (member != account.username || roles!!.admins.size > 1)
                val write = group.write?.takeIf { member != account.username }
                Row(Modifier.fillMaxWidth().then(if (write != null) Modifier.clickable(role = Role.Button, onClickLabel = "Nachricht schreiben") { write(member) } else Modifier).padding(start = 16.dp, end = if (office) 8.dp else 16.dp, top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Avatar(account.display(member), account.picture(member), 32.dp)     // the same initials as everywhere else
                    Column(Modifier.weight(1f).padding(start = 12.dp)) {
                        val shown = if (member == account.username) "Ich" else account.display(member)
                        BasicText(shown, style = style(17f, 400, colors.label))
                        account.addresses.full(member).takeIf { account.addresses.home != null && it != shown }?.let { BasicText(it, style = style(13f, 400, colors.secondary)) }
                        if (roles != null && member in roles.admins) BasicText("Verwalter", style = style(13f, 400, colors.secondary))
                    }
                    // In a group someone can be taken out (test plan S2).
                    if (office) IconButton(Glyph.More, "Mehr zu " + (if (member == account.username) "dir" else account.display(member)), colors.accent) { more = member }
                    else if (members.size > 2 && member != account.username && active && roles == null) TextButton("Entfernen", colors.red) { removing = member }
                }
                Box(Modifier.padding(start = 60.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            }
            if (active && mayAdd) Row(Modifier.fillMaxWidth().clickable(role = Role.Button) { picking = true }.padding(horizontal = 16.dp, vertical = 10.dp)
                .semantics(mergeDescendants = true) { contentDescription = "Personen hinzufügen" }, verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(32.dp).clip(CircleShape).background(colors.fill), contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Plus, colors.accent, 18.dp) }
                BasicText("Personen hinzufügen", style = style(17f, 400, colors.accent), modifier = Modifier.padding(start = 12.dp))
            }
        }
        if (isGroup && active && mayAdd) { Spacer(Modifier.height(20.dp)); Section(null) {
            Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = group.link).padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                BasicText("Einladungslink …", style = style(17f, 400, colors.accent), modifier = Modifier.weight(1f))
                GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp)
            }
        } }
        if (isGroup && active) RolesSection(roles, administers, group, onBegin = { beginning = true }, onEnd = { ending = true })
        if (isGroup) Spacer(Modifier.height(20.dp))
        if (person != null) Section(null) {
            BasicText("Kontakt teilen …", style = style(17f, 400, colors.accent),
                modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { group.share(person) }.padding(16.dp))
        }
        if (person != null) Spacer(Modifier.height(20.dp))
        if (active) Section(null) {
            // In a group a muted chat still notifies when someone writes @me or @alle (iOS, card d54175ed).
            SwitchRow(if (isGroup) "Nur bei Erwähnung benachrichtigen" else "Mitteilungen stummschalten", account.muted(cid), group.mute)
            if (!isGroup) BasicText("Anrufe aus diesem Gespräch klingeln dann auch nicht.", style = style(13f, 400, colors.secondary),
                modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, bottom = 10.dp))
            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            ToneRow("Mitteilungston", io.github.veritasx1.lichat.Toene.said(androidx.compose.ui.platform.LocalContext.current, account.tone(cid), isGroup)) { group.tone(isGroup) }
            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            SwitchRow("Archivieren", account.archived(cid), group.archive)
            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            // Read receipts for this conversation (3c0400ad) – otherwise the general setting applies.
            SwitchRow("Lesebestätigungen senden", account.receiptsFor(cid), group.receipts)
            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            ToneRow("Nachrichten automatisch löschen", io.github.veritasx1.lichat.core.Vanishing.words(account.vanishing.after(cid))) { vanishing = true }
            if (!isGroup && others.size == 1) group.block?.let { block ->
                val person = others[0]
                val blocked = account.blocked.has(person)
                Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                BasicText(if (blocked) "${account.display(person)} nicht mehr blockieren" else "${account.display(person)} blockieren", style = style(17f, 400, colors.red),
                    modifier = Modifier.fillMaxWidth().clickable { block(person, !blocked) }.padding(16.dp))
            }
            if (isGroup) {
                Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                BasicText("Gespräch verlassen", style = style(17f, 400, colors.red),
                    modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { leaving = true }.padding(16.dp))
            }
        }
        MediaSections(account, cid, version, group)
        if (code.isNotEmpty()) Section("SICHERHEITSCODE", footer = "Vergleicht den Code auf allen Geräten – gleich heißt: niemand liest mit.") {
            BasicText(code.split(" ").chunked(4).joinToString("\n") { it.joinToString("  ") }, style = style(20f, 500, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(16.dp).semantics { contentDescription = "Sicherheitscode $code" })
        }
        Spacer(Modifier.height(24.dp))
    }
      }
    li.material.LiErscheinen(vanishing, li.material.LiAuftrittArt.DIALOG) {
        val later = remember(version, cid) { account.vanishing.notYet(cid) }
        VanishCard(account.vanishing.after(cid), (later - account.username).map { account.display(it) }, account.username in later, account.vanishing.owed(cid),
            account.roles.may(cid, io.github.veritasx1.lichat.core.Wish.Name), onChoose = group.vanish) { vanishing = false } }
    li.material.LiErscheinen(removing, li.material.LiAuftrittArt.DIALOG) { who ->
        SureCard("${account.display(who)} entfernen?", "Neue Nachrichten kommen dort nicht mehr an, frühere bleiben lesbar.", "Entfernen", { removing = null }) { removing = null; onRemove(who) } }
    val handing = remember(leaving, version, cid) { if (leaving) account.roles.successor(cid) else null }
    li.material.LiErscheinen(leaving && handing == null, li.material.LiAuftrittArt.DIALOG) {
        SureCard("Gespräch verlassen?", "Zurück kommst du nur, wenn dich jemand wieder hinzufügt. Der Verlauf bleibt hier lesbar.", "Verlassen", { leaving = false }) { leaving = false; group.leave(null) } }
    li.material.LiErscheinen(handing, li.material.LiAuftrittArt.DIALOG) { first ->
        HandOverCard(account, members.filter { it != account.username }, first, { leaving = false }) { next -> leaving = false; group.leave(next) } }
    li.material.LiErscheinen(more) { who ->
        val mine = who == account.username
        val has = roles != null && who in roles.admins
        ChoiceSheet(listOfNotNull(if (!has) "Zum Verwalter machen …" else if (mine) "Verwaltung abgeben …" else "Nicht mehr Verwalter …", if (!mine && members.size > 2) "Aus der Gruppe entfernen …" else null), -1, destructive = 1,
            onChoose = { more = null; if (it == 0) about = who else removing = who }, onCancel = { more = null }, title = if (mine) "Ich" else account.display(who)) }
    li.material.LiErscheinen(about, li.material.LiAuftrittArt.DIALOG) { who ->
        val has = roles != null && who in roles.admins
        AdminCard(if (who == account.username) null else account.display(who), has, { about = null }) { about = null; group.admin(who, !has) } }
    li.material.LiErscheinen(beginning, li.material.LiAuftrittArt.DIALOG) {
        SureCard("Selbst Verwalter werden?", "Du wirst Verwalter. Danach können nur noch Verwalter Personen entfernen. Mach am besten noch jemanden zum Verwalter: " +
            "Verlierst du dein Handy, kann sonst niemand mehr die Gruppe verwalten.", "Verwalter werden", { beginning = false }, colors.accent) { beginning = false; group.rules(null, null) } }
    li.material.LiErscheinen(ending, li.material.LiAuftrittArt.DIALOG) {
        SureCard("Gruppe ohne Verwalter?", "Dann dürfen wieder alle Personen hinzufügen und entfernen und die Gruppe ändern.", "Ohne Verwalter", { ending = false }) { ending = false; group.endRoles() } }
}

/** 807d3617: what „Notiz an mich“ is, and what lies in it. */
@Composable
private fun NotesDetails(account: Account, version: Int, onBack: () -> Unit, group: GroupActions, failed: String?, onFailedSeen: () -> Unit) {
    val colors = palette(); val cid = io.github.veritasx1.lichat.core.NOTES; val title = io.github.veritasx1.lichat.core.NOTES_TITLE
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars)) {
        BarBox { Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = onBack) } }
        FailedNote(failed, onFailedSeen)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
                Avatar(title, null, 88.dp, true)
                BasicText(title, style = style(22f, 600, colors.label), modifier = Modifier.padding(top = 10.dp, bottom = 12.dp).semantics { heading() })
            }
            Section(null) {
                BasicText("Nur du siehst, was hier steht. Deine Notizen sind Ende-zu-Ende-verschlüsselt und erscheinen auf allen deinen Geräten. Löschst du eine, verschwindet sie überall.",
                    style = style(15f, 400, colors.label), modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 14.dp, bottom = 8.dp))
                BasicText("Hast du nur ein Gerät, liegen sie nur dort. Geht es verloren, hilft nur eine Sicherung.", style = style(15f, 400, colors.label), modifier = Modifier.padding(start = 16.dp, end = 16.dp, bottom = 14.dp))
            }
            Spacer(Modifier.height(20.dp))
            Section(null) { SwitchRow("Archivieren", account.archived(cid), group.archive) }
            MediaSections(account, cid, version, group)
            Spacer(Modifier.height(24.dp))
        }
    }
}

/** 34cf8ab6: the rules of a group, for administrators to change, for everybody else to read. */
@Composable
private fun RolesSection(roles: io.github.veritasx1.lichat.core.GroupRoles?, administers: Boolean, group: GroupActions, onBegin: () -> Unit, onEnd: () -> Unit) {
    val colors = palette()
    if (roles == null) {
        Section("VERWALTUNG", footer = "In dieser Gruppe dürfen alle Personen hinzufügen und entfernen.") {
            BasicText("Selbst Verwalter werden …", style = style(17f, 400, colors.accent), modifier = Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onBegin).padding(16.dp))
        }
        return
    }
    // moves at once, the group follows; what the group says then counts
    var adds by remember(roles) { mutableStateOf(roles.everybodyAdds) }
    var names by remember(roles) { mutableStateOf(roles.everybodyNames) }
    Section("VERWALTUNG", footer = if (administers) "Personen entfernen können nur Verwalter. Über „Mehr“ neben einer Person bestimmst du, ob sie Verwalter ist." else "Personen entfernen können nur Verwalter.") {
        if (administers) {
            SwitchRow("Alle dürfen Personen hinzufügen", adds) { adds = it; group.rules(it, null) }
            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            SwitchRow("Alle dürfen Name und Bild ändern", names) { names = it; group.rules(null, it) }
            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            BasicText("Gruppe ohne Verwalter …", style = style(17f, 400, colors.red), modifier = Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onEnd).padding(16.dp))
        } else for ((i, rule) in listOf("Personen hinzufügen" to adds, "Name und Bild ändern" to names).withIndex()) {
            if (i > 0) Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            Row(Modifier.fillMaxWidth().padding(16.dp).semantics(mergeDescendants = true) {}) {
                BasicText(rule.first, style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
                BasicText(if (rule.second) "Alle" else "Nur Verwalter", style = style(17f, 400, colors.secondary), modifier = Modifier.padding(start = 12.dp))
            }
        }
    }
}

/** [name]: null is me. */
@Composable
private fun AdminCard(name: String?, has: Boolean, onClose: () -> Unit, onYes: () -> Unit) =
    if (has) SureCard(if (name == null) "Verwaltung abgeben?" else "Soll $name nicht mehr Verwalter sein?",
        (if (name == null) "Du bleibst" else "$name bleibt") + " in der Gruppe, kann sie aber nicht mehr verwalten.", if (name == null) "Abgeben" else "Nicht mehr Verwalter", onClose, onYes = onYes)
    else SureCard("$name zum Verwalter machen?", "Verwalter können Personen entfernen, die Regeln der Gruppe ändern und bestimmen, wer noch Verwalter ist.", "Zum Verwalter machen", onClose, palette().accent, onYes)

/** Leaving as the only administrator: who takes over. [first] is chosen already. */
@Composable
private fun HandOverCard(account: Account, people: List<String>, first: String, onClose: () -> Unit, onLeave: (String) -> Unit) {
    val colors = palette()
    var next by remember(first) { mutableStateOf(first) }
    TonCard("Gespräch verlassen?", onClose) {
        BasicText("Du bist der einzige Verwalter. Wer übernimmt die Gruppe?", style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(top = 10.dp, bottom = 6.dp))
        Column(Modifier.fillMaxWidth().heightIn(max = 280.dp).verticalScroll(rememberScrollState())) {
            for (who in people) Row(Modifier.fillMaxWidth().selectable(selected = who == next, role = Role.RadioButton) { next = who }.padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Avatar(account.display(who), account.picture(who), 32.dp)
                BasicText(account.display(who), style = style(17f, 400, colors.label), modifier = Modifier.weight(1f).padding(horizontal = 12.dp))
                if (who == next) GlyphIcon(Glyph.Check, colors.accent, 18.dp)
            }
        }
        Choices(Modifier.padding(top = 8.dp)) {
            TextButton("Abbrechen", colors.accent, onClick = onClose)
            TextButton("Verlassen", colors.red, 600) { onLeave(next) }
        }
    }
}

/** Add people to a group like Messages (4da136eb): search, my contacts with check marks, who is already in greyed out,
 *  an exact user name typed that is not in the list as its own row; „Hinzufügen“ takes all at once. */
@Composable
fun AddPeopleSheet(people: List<Pair<String, String>>, members: Set<String>, onCancel: () -> Unit, onAdd: (List<String>) -> Unit) {
    val colors = palette()
    var query by remember { mutableStateOf("") }
    val chosen = remember { androidx.compose.runtime.mutableStateListOf<String>() }
    androidx.activity.compose.BackHandler(onBack = onCancel)
    Column(Modifier.fillMaxSize().background(colors.background).windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime))) {
        BarBox {
            Box(Modifier.align(Alignment.CenterStart).padding(start = 8.dp)) { TextButton("Abbrechen", colors.accent, onClick = onCancel) }
            BasicText("Personen", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) {
                TextButton(if (chosen.isEmpty()) "Hinzufügen" else "Hinzufügen (${chosen.size})", if (chosen.isEmpty()) colors.tertiary else colors.accent, 600) {
                    if (chosen.isNotEmpty()) onAdd(chosen.toList())
                }
            }
        }
        PeoplePicker(people, members, chosen, query) { query = it }
        BasicText("Neue Mitglieder sehen die Nachrichten ab jetzt – frühere bleiben für sie verborgen (Ende-zu-Ende-verschlüsselt).",
            style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(16.dp))
    }
}

/** The search and the contacts with their check marks – for adding people and for a new group. */
@Composable
private fun androidx.compose.foundation.layout.ColumnScope.PeoplePicker(people: List<Pair<String, String>>, members: Set<String>, chosen: MutableList<String>,
                                                                        query: String, onQuery: (String) -> Unit) {
    val colors = palette()
    val typed = query.trim().lowercase()
    val shown = people.filter { (user, name) -> typed.isEmpty() || typed in user || typed in name.lowercase() } +
        chosen.filter { c -> people.none { it.first == c } && typed in c && c != typed }.map { it to it }          // typed by hand and ticked: stays to be seen
    val exact = typed.takeIf { it.length >= 2 && Regex("[a-z0-9._-]+").matches(it) && people.none { p -> p.first == it } && it !in members }
    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        BasicText("An:", style = style(17f, 400, colors.secondary))
        BasicTextField(query, onQuery, singleLine = true, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
            keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.None, autoCorrectEnabled = false),
            modifier = Modifier.weight(1f).padding(start = 8.dp).semantics { contentDescription = "Name suchen" },
            decorationBox = { inner -> Box { if (query.isEmpty()) BasicText("Name oder Benutzername", style = style(17f, 400, colors.placeholder)); inner() } })
    }
    Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
    Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
        @Composable
        fun Person(user: String, name: String) {
            val inside = user in members
            val ticked = user in chosen
            Row(Modifier.fillMaxWidth().clickable(enabled = !inside, role = Role.Checkbox) { if (ticked) chosen.remove(user) else chosen.add(user) }
                .padding(horizontal = 16.dp, vertical = 8.dp)
                .semantics(mergeDescendants = true) { contentDescription = "$name" + (if (inside) ", schon in der Gruppe" else if (ticked) ", ausgewählt" else "") },
                verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(24.dp).clip(CircleShape).background(if (ticked) colors.mine else Color.Transparent)
                    .border(1.5.dp, if (ticked) colors.mine else colors.tertiary, CircleShape), contentAlignment = Alignment.Center) {
                    if (ticked) GlyphIcon(Glyph.Check, colors.onMine, 14.dp)
                }
                Box(Modifier.padding(start = 12.dp).alpha(if (inside) 0.4f else 1f)) { Avatar(name, null, 36.dp) }
                Column(Modifier.padding(start = 12.dp).weight(1f).alpha(if (inside) 0.4f else 1f)) {
                    BasicText(name, style = style(17f, 400, colors.label))
                    if (inside) BasicText("Schon in der Gruppe", style = style(13f, 400, colors.secondary))
                    else if (name != user) BasicText(user, style = style(13f, 400, colors.secondary))
                }
            }
        }
        exact?.let { Person(it, it) }
        if (shown.isNotEmpty()) BasicText("KONTAKTE", style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 16.dp, top = 14.dp, bottom = 4.dp))
        shown.forEach { (user, name) -> Person(user, name) }
        if (people.isEmpty() && exact == null) BasicText("Noch keine Kontakte – tipp einen Benutzernamen ein oder füge Leute über „Neue Nachricht“ per QR-Code hinzu.",
            style = style(15f, 400, colors.secondary), modifier = Modifier.padding(16.dp))
    }
}

/** A group without typing one user name (34cf8ab6), the same words as on Ubuntu: tick who is in it; a name and a picture if one likes. */
@Composable
fun NewGroup(people: List<Pair<String, String>>, problem: String?, picture: Boolean, busy: Boolean, onPicture: () -> Unit, onCancel: () -> Unit, onMake: (List<String>, String) -> Unit) {
    val colors = palette()
    // picking a picture leaves the app for a moment: nothing of it may be lost
    var name by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf("") }
    var query by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf("") }
    val chosen = androidx.compose.runtime.saveable.rememberSaveable(saver = androidx.compose.runtime.saveable.listSaver<androidx.compose.runtime.snapshots.SnapshotStateList<String>, String>(
        { it.toList() }, { androidx.compose.runtime.mutableStateListOf<String>().apply { addAll(it) } })) { androidx.compose.runtime.mutableStateListOf<String>() }
    androidx.activity.compose.BackHandler(onBack = onCancel)
    Column(Modifier.fillMaxSize().background(colors.background).windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime))) {
        BarBox {
            BasicText("Neue Gruppe", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).semantics { heading() })
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Abbrechen", colors.accent, onClick = onCancel) }
        }
        BasicText("Wähle mindestens zwei Personen aus.", style = style(15f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 16.dp))
        BasicTextField(name, { name = it.take(80) }, singleLine = true, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
            keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.Words),
            modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 12.dp).clip(RoundedCornerShape(10.dp)).background(colors.fill)
                .padding(horizontal = 12.dp, vertical = 9.dp).semantics { contentDescription = "Gruppenname" },
            decorationBox = { inner -> Box { if (name.isEmpty()) BasicText("Gruppenname (freiwillig)", style = style(17f, 400, colors.placeholder)); inner() } })
        Box(Modifier.padding(start = 8.dp)) { TextButton(if (picture) "Gruppenbild ausgewählt" else "Gruppenbild wählen …", colors.accent, onClick = onPicture) }
        if (chosen.isNotEmpty()) BasicText("Ausgewählt: " + chosen.map { c -> people.firstOrNull { it.first == c }?.second ?: c }.sorted().joinToString(", "),
            style = style(13f, 400, colors.secondary), maxLines = 3, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(horizontal = 16.dp, vertical = 2.dp))
        PeoplePicker(people, emptySet(), chosen, query) { query = it }
        problem?.let { BasicText(it, style = style(13f, 400, colors.red), modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }) }
        BigButton(if (busy) "Wird angelegt …" else "Gruppe anlegen", enabled = chosen.size >= 2 && !busy) { onMake(chosen.toList(), name.trim()) }
    }
}

/** What the details of a group can do (card d45b319a) – the activity does the work. */
class GroupActions(
    val rename: (String) -> Unit = {},
    /** To one person of the group alone (b8779b32); null: not offered. */
    val write: ((String) -> Unit)? = null,
    val picture: () -> Unit = {},
    val add: (List<String>) -> Unit = {},
    val mute: (Boolean) -> Unit = {},
    val archive: (Boolean) -> Unit = {},
    val tone: (group: Boolean) -> Unit = {},
    val link: () -> Unit = {},
    val leave: (String?) -> Unit = {},
    val admin: (String, Boolean) -> Unit = { _, _ -> },
    val rules: (Boolean?, Boolean?) -> Unit = { _, _ -> },       // who may add, who may change name and picture; null: as it is
    val endRoles: () -> Unit = {},
    val receipts: (Boolean) -> Unit = {},
    val vanish: (Long) -> Unit = {},
    val block: ((String, Boolean) -> Unit)? = null,
    val contactPicture: (String) -> Unit = {},
    val resetContactPicture: (String) -> Unit = {},
    val openAttachment: (JSONObject) -> Unit = {},
    val openLink: (String) -> Unit = {},
    val share: (String) -> Unit = {},
    /** a18c028c: a person or a whole server over there. */
    val fediBlock: (whom: String, on: Boolean, who: String) -> Unit = { _, _, _ -> },
)

/** Fotos, Links, Dokumente, Sprachnachrichten of this chat in the info, like the iPhone (43358d35): sent and received,
 *  newest first; one-time pictures never, secret ones only pixelated. A section shows only when it has something. */
@Composable
fun MediaSections(account: Account, cid: String, version: Int, group: GroupActions) {
    val colors = palette()
    val media = remember(cid, version) { runCatching { account.media(cid) }.getOrNull() } ?: return
    var allPhotos by remember(cid) { mutableStateOf(false) }
    val date = java.text.SimpleDateFormat("dd.MM.yyyy", Locale.GERMANY)
    fun who(m: JSONObject) = if (m.optString("from") == account.username) "Du" else account.display(m.optString("from"))
    fun line(m: JSONObject) = "${who(m)} · ${date.format(java.util.Date(m.optLong("at") * 1000))}"
    if (media.photos.isNotEmpty()) Section("FOTOS") {
        val shown = if (allPhotos) media.photos else media.photos.take(8)
        shown.chunked(4).forEach { row ->
            Row(Modifier.fillMaxWidth().padding(1.dp), horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                row.forEach { m ->
                    val info = m.getJSONObject("anhang")
                    val bitmap = remember(info.optString("id")) {
                        info.optString("vorschau").takeIf { it.isNotEmpty() }?.let { runCatching { java.util.Base64.getDecoder().decode(it) }.getOrNull() }
                            ?.let { io.github.veritasx1.lichat.core.Pictures.small(it, 640)?.asImageBitmap() }
                            ?.let { if (info.optBoolean("geheim")) pixelated(it) else it }
                    }
                    Box(Modifier.weight(1f).aspectRatio(1f).background(colors.fill).clickable { group.openAttachment(info) }
                        .semantics { contentDescription = if (info.optBoolean("geheim")) "Verdecktes Foto" else if (info.optString("art") == "video") "Video" else io.github.veritasx1.lichat.core.pictureSaid(info) },
                        contentAlignment = Alignment.Center) {
                        if (bitmap != null) Image(bitmap, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                        if (info.optBoolean("geheim")) Box(Modifier.fillMaxSize().background(Color(0x8C8E8E93)))
                        if (info.optString("art") == "video") GlyphIcon(Glyph.Play, Color.White, 20.dp)
                    }
                }
                repeat(4 - row.size) { Spacer(Modifier.weight(1f)) }
            }
        }
        if (media.photos.size > 8) BasicText(if (allPhotos) "Weniger zeigen" else "Alle ${media.photos.size} zeigen", style = style(17f, 400, colors.accent),
            modifier = Modifier.fillMaxWidth().clickable { allPhotos = !allPhotos }.padding(horizontal = 16.dp, vertical = 11.dp))
    }
    @Composable
    fun rows(header: String, items: List<Pair<String, JSONObject>>, open: (Int) -> Unit) {
        if (items.isEmpty()) return
        Section(header) {
            items.take(20).forEachIndexed { index, (title, m) ->
                if (index > 0) Box(Modifier.fillMaxWidth().padding(start = 16.dp).height(0.5.dp).background(colors.separator))
                Column(Modifier.fillMaxWidth().clickable { open(index) }.padding(horizontal = 16.dp, vertical = 9.dp)) {
                    BasicText(title, style = style(17f, 400, colors.label), maxLines = 1, overflow = TextOverflow.Ellipsis)
                    BasicText(line(m), style = style(13f, 400, colors.secondary))
                }
            }
        }
    }
    rows("LINKS", media.links.map { (url, m) -> url.removePrefix("https://").removePrefix("http://") to m }) { group.openLink(media.links[it].first) }
    rows("DOKUMENTE", media.documents.map { it.getJSONObject("anhang").let { a -> "${a.optString("name")} · ${sizeText(a.optLong("groesse"))}" } to it }) {
        group.openAttachment(media.documents[it].getJSONObject("anhang")) }
    rows("SPRACHNACHRICHTEN", media.voice.map { m -> m.getJSONObject("anhang").optDouble("dauer", 0.0).toInt().let { "Sprachnachricht · ${it / 60}:${"%02d".format(it % 60)}" } to m }) {
        group.openAttachment(media.voice[it].getJSONObject("anhang")) }
}

@Composable
fun Section(header: String?, footer: String? = null, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    val colors = palette()
    if (header != null) BasicText(header.uppercase(), style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 32.dp, top = 20.dp, bottom = 6.dp))
    Column(modifier.padding(horizontal = 16.dp).fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(colors.cell)) { content() }
    if (footer != null) BasicText(footer, style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 32.dp, end = 32.dp, top = 6.dp))
}

/** One video or file waiting above the input: what it is, how large, and × to take it out. */
@Composable
private fun WaitingRow(one: Waiting, onRemove: () -> Unit) {
    val colors = palette(); val film = !one.asFile && one.mime.startsWith("video/")
    Row(Modifier.fillMaxWidth().padding(start = 10.dp, end = 2.dp, top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(44.dp).clip(RoundedCornerShape(10.dp)).background(colors.fill), contentAlignment = Alignment.Center) {
            val seen = remember(one.thumb) { one.thumb?.asImageBitmap() }
            if (seen != null) Image(seen, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize()) else GlyphIcon(if (film) Glyph.Video else Glyph.Paperclip, colors.secondary, 22.dp)
        }
        Column(Modifier.weight(1f).padding(horizontal = 10.dp).semantics(mergeDescendants = true) { }) {
            BasicText(one.name, style = style(15f, 400, colors.label), maxLines = 1, overflow = TextOverflow.Ellipsis)
            BasicText((if (film) "Video" else "Datei") + if (one.size > 0) " · ${sizeText(one.size)}" else "", style = style(13f, 400, colors.secondary))
        }
        Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button, onClick = onRemove).semantics { contentDescription = "${one.name} entfernen" }, contentAlignment = Alignment.Center) {
            Box(Modifier.size(22.dp).background(Color(0x99000000), CircleShape), contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, Color.White, 12.dp) }
        }
    }
}

/** Fields without a „Sichern“ button: [save] when the focus leaves them, the page goes or LiChat goes to the background –
 *  not only on the keyboard's ✓ (Olaf: the own name was lost). Only a real change, since it is sent into the conversations. */
class LeaveSaver<T>(private var stored: T) {
    private var saved = stored
    /** Asked at the moment of saving: the last letter may have come in the very frame the page goes. */
    internal var value: () -> T = { stored }
    internal var save: (T) -> Unit = {}
    fun now() { val typed = value(); if (typed != saved) { saved = typed; save(typed) } }
    /** Somebody else changed it meanwhile (a group renamed): that is no change of ours. */
    internal fun stored(now: T) { if (now != stored) { stored = now; saved = now } }
    /** For the box around the fields: moving between two of them is not leaving. */
    val modifier = Modifier.onFocusChanged { inside = it.hasFocus }
    /** Going from one field to the next is „outside“ for a moment – [saveOnLeave] only looks once that has settled. */
    internal var inside by mutableStateOf(false)
}

@Composable
fun <T> saveOnLeave(value: () -> T, stored: T, save: (T) -> Unit): LeaveSaver<T> {
    val saver = remember { LeaveSaver(stored) }
    androidx.compose.runtime.SideEffect { saver.stored(stored); saver.value = value; saver.save = save }
    LaunchedEffect(saver.inside) { if (!saver.inside) saver.now() }
    val lifecycle = androidx.compose.ui.platform.LocalLifecycleOwner.current.lifecycle
    androidx.compose.runtime.DisposableEffect(saver, lifecycle) {
        val observer = androidx.lifecycle.LifecycleEventObserver { _, event -> if (event == androidx.lifecycle.Lifecycle.Event.ON_STOP) saver.now() }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer); saver.now() }
    }
    return saver
}

// ---------------------------------------------------------------------------------------------- settings

/** Under the code field: why it did not work (Michelle 26.12. – it said nothing at all). */
@Composable
private fun DeviceProblem(problem: String?) {
    if (problem != null) BasicText(problem, style = style(13f, 400, if (problem == io.github.veritasx1.lichat.core.HISTORY_LATER) palette().secondary else palette().red), modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
        .semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Assertive })
}

/** What the switch means (486923f5), the same on Ubuntu. */
const val PREVIEWS = "Vorschau-Versionen kommen früher und können noch Fehler haben. Schaltest du das aus, behältst du deine Version, bis eine neuere fertige erscheint."
const val UPDATE_SUCHT = "Suche nach Update …"

/** The app's own update (04a000e4), as Compose sees it: the same words in the settings, over every other screen and in the notification. */
object UpdateStand { var now by androidx.compose.runtime.mutableStateOf(li.aktualisierung.LiUpdate.Zustand()) }

/** Under way: what it does, and how far it is. */
@Composable
fun UpdateBalken(now: li.aktualisierung.LiUpdate.Zustand) {
    val colors = palette()
    val said = li.aktualisierung.LiUpdate.worte(now)
    val far = if (now.phase == li.aktualisierung.LiUpdate.Phase.INSTALLIERT || now.bereit) 1f else if (now.gesamt > 0) (now.geladen.toFloat() / now.gesamt).coerceIn(0f, 1f) else 0f
    Column(Modifier.fillMaxWidth().clearAndSetSemantics { contentDescription = said; progressBarRangeInfo = androidx.compose.ui.semantics.ProgressBarRangeInfo(far, 0f..1f) }) {
        BasicText(said, style = style(15f, 400, colors.label))
        Box(Modifier.padding(top = 8.dp).fillMaxWidth().height(4.dp).clip(RoundedCornerShape(2.dp)).background(colors.separator)) {
            Box(Modifier.fillMaxWidth(far).height(4.dp).clip(RoundedCornerShape(2.dp)).background(colors.accent))
        }
    }
}

/** Over whatever is on the screen, e.g. after the tap on „LiChat 1.0.x ist da“. */
@Composable
fun UpdateKarte(now: li.aktualisierung.LiUpdate.Zustand, onAgain: () -> Unit, onClose: () -> Unit) {
    val colors = palette()
    Box(Modifier.fillMaxWidth().windowInsetsPadding(WindowInsets.statusBars).padding(horizontal = 12.dp, vertical = 8.dp)) {
        Column(Modifier.fillMaxWidth().shadow(12.dp, RoundedCornerShape(18.dp)).clip(RoundedCornerShape(18.dp)).background(colors.cell).clickable(enabled = false) {}.padding(16.dp)) {
            if (now.phase != li.aktualisierung.LiUpdate.Phase.RUHE) UpdateBalken(now)
            else if (now.fehler != null) {
                BasicText(now.fehler.orEmpty(), style = style(15f, 400, colors.label), modifier = Modifier.semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    TextButton("Schließen", colors.accent, onClick = onClose)
                    TextButton("Noch einmal", colors.accent, 600, onClick = onAgain)
                }
            }
        }
    }
}

/** In the settings: „Jetzt nach Update suchen“ with the answer right there (62d4acfe, like iOS „Softwareupdate“) – or the update itself. */
@Composable
fun UpdateSuche(status: String?, onLook: () -> Unit, onUpdate: () -> Unit) {
    val colors = palette()
    val now = UpdateStand.now
    if (now.stand != null) return UpdateZeile(now, onUpdate)
    val busy = status == UPDATE_SUCHT || now.phase != li.aktualisierung.LiUpdate.Phase.RUHE
    Column(Modifier.fillMaxWidth().clickable(enabled = !busy, role = Role.Button, onClick = onLook).padding(16.dp)) {
        BasicText("Jetzt nach Update suchen", style = style(17f, 400, if (busy) colors.secondary else colors.accent))
        (now.fehler ?: status)?.let { BasicText(it, style = style(13f, 400, colors.secondary), modifier = Modifier.padding(top = 4.dp)) }
    }
}

/** In the settings: a newer version with what is new and the one button – or how far it is. */
@Composable
fun UpdateZeile(now: li.aktualisierung.LiUpdate.Zustand, onUpdate: () -> Unit) {
    val colors = palette()
    val there = now.stand ?: return
    Column(Modifier.fillMaxWidth().padding(16.dp)) {
        BasicText("LiChat ${there.version}", style = style(17f, 600, colors.label))
        BasicText(li.aktualisierung.LiUpdate.artWorte(io.github.veritasx1.lichat.BuildConfig.VERSION_NAME, there), style = style(13f, 400, colors.secondary), modifier = Modifier.padding(bottom = 2.dp))          // 486923f5
        there.neu.forEach { BasicText("• $it", style = style(15f, 400, colors.secondary), modifier = Modifier.padding(top = 2.dp)) }
        now.fehler?.let { BasicText(it, style = style(15f, 400, colors.red), modifier = Modifier.padding(top = 8.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite }) }
        if (now.phase != li.aktualisierung.LiUpdate.Phase.RUHE) Box(Modifier.padding(top = 12.dp)) { UpdateBalken(now) }
        else Box(Modifier.padding(top = 12.dp).fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(colors.accent).clickable(role = Role.Button, onClick = onUpdate).padding(vertical = 12.dp), contentAlignment = Alignment.Center) {
            BasicText(if (now.fehler != null) "Noch einmal" else if (now.bereit || there.groesse <= 0) "Installieren" else "Laden und installieren (${li.aktualisierung.LiUpdate.mb(there.groesse)})", style = style(17f, 600, Color.White))
        }
    }
}

@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
fun SettingsScreen(account: Account, preview: Boolean, unrestricted: Boolean, onPreview: (Boolean) -> Unit, onPicture: () -> Unit,
                   onUnrestrict: () -> Unit, onBack: () -> Unit, onSeen: () -> Unit = {}, look: String = "Automatisch · Blau", onLook: () -> Unit = {}, onTone: (group: Boolean) -> Unit = {}, notifying: Boolean = true, onNotifications: () -> Unit = {},
                   receipts: Boolean = false, onReceipts: (Boolean) -> Unit = {}, ownName: Pair<String, String>? = null, onName: (String, String) -> Unit = { _, _ -> },
                   voiceExpires: Boolean = false, onVoiceExpires: (Boolean) -> Unit = {},
                   typing: Boolean = false, onTyping: (Boolean) -> Unit = {}, hints: Boolean = true, onHints: (Boolean) -> Unit = {}, sound: Boolean = false, onSound: (Boolean) -> Unit = {},
                   requests: Boolean? = null, onRequests: (Boolean) -> Unit = {}, blockedServers: List<String> = emptyList(), onAllowServer: (String) -> Unit = {},
                   radio: String = "", radioPossible: Boolean = true, onRadio: (String) -> Unit = {},
                   devices: List<Account.OwnDevice>? = null, linking: String? = null, deviceProblem: String? = null, onAddDevice: (String) -> Unit = {},
                   onRemoveDevice: (String) -> Unit = {}, onScanDevice: () -> Unit = {}, onHearDevice: () -> Unit = {}, toDevices: Boolean = false,
                   highQuality: Boolean = true, onHighQuality: (Boolean) -> Unit = {},
                   updates: Boolean? = null, onUpdates: (Boolean) -> Unit = {}, previews: Boolean = false, onPreviews: (Boolean) -> Unit = {}, onUpdateNow: () -> Unit = {}, onUpdate: () -> Unit = {}, version: String = "", updateStatus: String? = null,
                   lock: Boolean = false, lockAfter: Int = 0, lockPossible: Boolean = true, onLock: (Boolean) -> Unit = {}, onLockAfter: (Int) -> Unit = {},
                   failed: String? = null, onFailedSeen: () -> Unit = {}, status: (@Composable () -> Unit)? = null, fediverse: (@Composable () -> Unit)? = null, mastodon: (@Composable () -> Unit)? = null,
                   own: (@Composable () -> Unit)? = null, backup: (@Composable () -> Unit)? = null, blocked: List<String> = emptyList(), onUnblock: (String) -> Unit = {}, onDelete: () -> Unit = {}) {        // [own]: only for whoever runs the server
    val colors = palette()
    val focus = androidx.compose.ui.platform.LocalFocusManager.current
    var choosingLock by remember { mutableStateOf(false) }
    var choosingKeep by remember { mutableStateOf(false) }
    var elsewhere by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf(false) }
    var showingDevices by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(toDevices) { if (toDevices) showingDevices = true }
    var showingLicences by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf(false) }
    var adding by remember { mutableStateOf(false) }
    var code by remember { mutableStateOf("") }
    // linked: the field closes; a wrong code stays there to be put right
    LaunchedEffect(linking) { if (linking == null && (deviceProblem == null || deviceProblem == io.github.veritasx1.lichat.core.HISTORY_LATER)) { adding = false; code = "" } }
    var confirm by remember { mutableStateOf<String?>(null) }
    // d5424131: a tap on what was found leads to its place
    var query by remember { mutableStateOf("") }
    var target by remember { mutableStateOf<String?>(null) }
    val places = remember { mutableMapOf<String, androidx.compose.ui.layout.LayoutCoordinates>() }
    fun Modifier.place(key: String) = onGloballyPositioned { places[key] = it }
    val scroll = rememberScrollState(); val otherScroll = rememberScrollState()
    LaunchedEffect(target) {
        val key = target ?: return@LaunchedEffect
        repeat(3) { androidx.compose.runtime.withFrameNanos { } }          // the other page is there only then
        val other = io.github.veritasx1.lichat.core.Einstellungssuche.ALL.first { it.key == key }.other; val way = if (other) otherScroll else scroll
        places[key]?.takeIf { it.isAttached }?.let { at -> places[if (other) "/anderes" else "/"]?.takeIf { it.isAttached }?.let { page -> way.animateScrollTo((way.value + at.positionInRoot().y - page.positionInRoot().y).toInt().coerceAtLeast(0)) } }
        target = null
    }
    val keepNames = listOf("tag" to "1 Tag", "woche" to "1 Woche", "monat" to "1 Monat", "immer" to "Immer")
    var stickerKeep by remember { mutableStateOf(runCatching { account.stickers.index().optString("behalten", "woche") }.getOrDefault("woche")) }
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars.union(WindowInsets.ime))) {
        BarBox {
            BasicText("Einstellungen", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Fertig", colors.accent, 600, onClick = onBack) }
        }
        FailedNote(failed, onFailedSeen)
        Row(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 8.dp).fillMaxWidth().heightIn(min = 44.dp).clip(RoundedCornerShape(10.dp)).background(colors.fill).padding(start = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            GlyphIcon(Glyph.Search, colors.secondary, 17.dp); Spacer(Modifier.width(6.dp))
            BasicTextField(query, { query = it }, singleLine = true, keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(autoCorrectEnabled = false),
                textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent), modifier = Modifier.weight(1f).semantics { contentDescription = "Suchen" },
                decorationBox = { inner -> Box { if (query.isEmpty()) BasicText("Suchen", style = style(17f, 400, colors.secondary)); inner() } })
            if (query.isNotEmpty()) Box(Modifier.size(44.dp).clickable(role = Role.Button) { query = "" }.semantics { contentDescription = "Suche leeren" }, contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, colors.secondary, 14.dp) }
        }
     Box(Modifier.weight(1f).fillMaxWidth().place("/")) {
      Column(Modifier.fillMaxSize().verticalScroll(scroll)) {
        Section(null, modifier = Modifier.place("name")) {
            Row(Modifier.fillMaxWidth().clickable(onClick = onPicture).padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                Avatar(account.username, account.picture(account.username), 56.dp)
                Column(Modifier.weight(1f).padding(start = 14.dp)) {
                    BasicText(account.display(account.username), style = style(20f, 600, colors.label))
                    if (account.addresses.home != null) BasicText(account.addresses.full(account.username), style = style(15f, 400, colors.secondary))
                    BasicText("Profilbild wählen", style = style(15f, 400, colors.accent))
                }
            }
        }
        val myName = account.profiles.optJSONObject("name")
        var first by remember { mutableStateOf(ownName?.first ?: myName?.optString("vorname") ?: "") }
        var last by remember { mutableStateOf(ownName?.second ?: myName?.optString("nachname") ?: "") }
        val saveName = saveOnLeave({ first.trim() to last.trim() }, remember { first.trim() to last.trim() }) { (f, l) -> onName(f, l) }
        Section("NAME", modifier = saveName.modifier, footer = "So sehen dich deine Gesprächspartner – nur Ende-zu-Ende. Dein Benutzername bleibt „${account.addresses.full(account.username)}“.") {
            listOf(Triple("Vorname", first) { v: String -> first = v }, Triple("Nachname", last) { v: String -> last = v }).forEachIndexed { i, (label, value, set) ->
                LineField(value, set, singleLine = true, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
                    keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.Words, autoCorrectEnabled = true, imeAction = if (i == 0) androidx.compose.ui.text.input.ImeAction.Next else androidx.compose.ui.text.input.ImeAction.Done),
                    keyboardActions = androidx.compose.foundation.text.KeyboardActions(onNext = { focus.moveFocus(androidx.compose.ui.focus.FocusDirection.Down) }, onDone = { saveName.now(); focus.clearFocus() }),
                    modifier = Modifier.fillMaxWidth().padding(16.dp).semantics { contentDescription = label },
                    decorationBox = { inner -> Box { if (value.isEmpty()) BasicText(label, style = style(17f, 400, colors.placeholder)); inner() } })
                if (i == 0) Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            }
        }
        Column(Modifier.place("mitteilungen")) {
        Section("MITTEILUNGEN", footer = if (notifying) "„Absender und Text zeigen“ gilt auch auf dem Sperrbildschirm, und du kannst direkt in der Mitteilung antworten. Ausgeschaltet steht dort nur „Neue Nachricht“."
            else "Android zeigt für LiChat keine Mitteilungen – neue Nachrichten siehst du nur, wenn du LiChat öffnest.") {
            Row(Modifier.fillMaxWidth().clickable(enabled = !notifying, onClick = onNotifications).padding(horizontal = 16.dp, vertical = 12.dp),
                verticalAlignment = Alignment.CenterVertically) {
                BasicText("Mitteilungen", style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
                BasicText(if (notifying) "An" else "Aus", style = style(17f, 400, if (notifying) colors.secondary else colors.accent))
            }
            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            SwitchRow("Absender und Text zeigen", preview, onPreview)
            GeneralToneRows(onTone)
        }
        }
        // Several devices per person (card da5cbfcb): the list, „Gerät hinzufügen“ with the new device's code, sign out others.
        // d5424131: with several devices the list pushed everything below it off the screen – one line here, the list on its own page
        Section(null, modifier = Modifier.place("geraete")) {
            Row(Modifier.fillMaxWidth().clickable(role = Role.Button) { focus.clearFocus(); showingDevices = true }.padding(horizontal = 16.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
                BasicText("Geräte", style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
                if (devices != null) BasicText(devices.size.toString(), style = style(17f, 400, colors.secondary))
                GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp, Modifier.padding(start = 6.dp))
            }
        }
        Column(Modifier.place("sicherung")) { backup?.invoke() }
        Spacer(Modifier.height(20.dp))
        Section(null, modifier = Modifier.place("darstellung")) {
            Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onLook).padding(horizontal = 16.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
                BasicText("Darstellung", style = style(17f, 400, colors.label))
                BasicText(look, style = style(17f, 400, colors.secondary).copy(textAlign = TextAlign.End), maxLines = 1, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f).padding(start = 12.dp))
                GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp, Modifier.padding(start = 6.dp))
            }
        }
        Column(Modifier.place("sehen")) { HinweisZeile(onSeen) }
        // 99eea3f7 (Olaf): off by default; unlocked with the phone's own screen lock, no password of its own
        Column(Modifier.place("sperre")) {
        Section("APP-SPERRE", footer = if (!lockPossible) "Dafür braucht das Handy eine Displaysperre (PIN, Muster oder Passwort) – in den Android-Einstellungen einrichten."
            else "Entsperrt wird mit der Displaysperre des Handys oder dem Fingerabdruck. Solange die Sperre an ist, zeigen Mitteilungen keinen Inhalt und die App-Übersicht kein Bild.") {
            Row(Modifier.fillMaxWidth().toggleable(value = lock, enabled = lockPossible || lock, role = Role.Switch, onValueChange = onLock)
                .padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                BasicText("Mit Displaysperre schützen", style = style(17f, 400, if (lockPossible || lock) colors.label else colors.tertiary), modifier = Modifier.weight(1f))
                Switch(lock)
            }
            if (lock) {
                Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                Row(Modifier.fillMaxWidth().clickable { choosingLock = true }.padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    BasicText("Sperren", style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
                    BasicText(LOCK_TIMES.first { it.first == lockAfter }.second, style = style(17f, 400, colors.secondary))
                    GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp, Modifier.padding(start = 6.dp))
                }
            }
        }
        }
        Column(Modifier.place("nachrichten")) {
        Section("NACHRICHTEN", footer = "Wenn eingeschaltet, sehen andere, dass du ihre Nachrichten gelesen hast oder gerade schreibst – und " +
            "du siehst es bei ihnen (farbige Haken, „•••“). Ausgeschaltet gilt beides nicht. „Zugestellt“ gibt es immer.") {
            SwitchRow("Lesebestätigungen senden", receipts, onReceipts)
            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            SwitchRow("Tipp-Anzeige senden", typing, onTyping)
        }
        }
        Column(Modifier.place("sprache")) {
        Section("SPRACHNACHRICHTEN", footer = "Gilt nur auf diesem Gerät und nur für empfangene Nachrichten, die du ganz angehört hast. „Behalten“ unter der Nachricht hebt sie auf.") {
            SwitchRow("2 Minuten nach dem Anhören löschen", voiceExpires, onVoiceExpires)
        }
        }
        // 8abf9eea: like iOS Messages (full quality unless „Bildmodus mit niedriger Qualität“) and Telegram/WhatsApp HD
        Column(Modifier.place("fotos")) {
        Section("FOTOS", footer = "Hohe Qualität sendet Fotos bis 4096 Pixel, sonst bis 2048 Pixel (spart Daten). Ort, Kamera und Aufnahmezeit " +
            "werden immer entfernt. Das unveränderte Original geht über „Datei“.") {
            SwitchRow("Fotos in hoher Qualität senden", highQuality, onHighQuality)
        }
        }
        // 32c97057: own stickers from photos go after this time without use (pinned ones and packs stay)
        Column(Modifier.place("sticker")) {
        Section("STICKER", footer = "Eigene Sticker aus Fotos verschwinden nach dieser Zeit ohne Benutzung – angeheftete (★) und Pakete bleiben, bis du sie entfernst.") {
            Row(Modifier.fillMaxWidth().clickable(role = Role.Button) { choosingKeep = true }.padding(16.dp)
                .semantics { contentDescription = "Eigene Sticker behalten: " + (keepNames.toMap()[stickerKeep] ?: "1 Woche") },
                verticalAlignment = Alignment.CenterVertically) {
                BasicText("Eigene Sticker behalten", style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
                BasicText(keepNames.toMap()[stickerKeep] ?: "1 Woche", style = style(17f, 400, colors.secondary))
            }
        }
        }
        Column(Modifier.place("status")) { status?.invoke() }
        // 1f800b4f: also whoever has no conversation here any more
        Column(Modifier.place("blockiert")) {
        if (blocked.isNotEmpty()) Section("BLOCKIERTE PERSONEN", footer = "Von ihnen kommt nichts mehr bei dir an. Sie erfahren es nicht.") {
            blocked.forEachIndexed { i, name ->
                if (i > 0) Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                // a long name keeps its line, the button goes below it
                @OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
                androidx.compose.foundation.layout.FlowRow(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp),
                    horizontalArrangement = Arrangement.SpaceBetween, verticalArrangement = Arrangement.Center) {
                    Column(Modifier.align(Alignment.CenterVertically).padding(vertical = 6.dp)) {
                        BasicText(account.display(name), style = style(17f, 400, colors.label))
                        if (account.display(name) != name) BasicText(name, style = style(13f, 400, colors.secondary))
                    }
                    TextButton("Nicht mehr blockieren", colors.accent) { onUnblock(name) }
                }
            }
        }
        }
        // d5424131: what few need, on a page of its own
        Spacer(Modifier.height(20.dp))
        Section(null) {
            Row(Modifier.fillMaxWidth().clickable(role = Role.Button) { focus.clearFocus(); elsewhere = true }.padding(horizontal = 16.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    BasicText(OTHER_WAYS, style = style(17f, 400, colors.label))
                    BasicText(if (mastodon != null) "Fediverse, Mastodon, ohne Netz, Funk, Morsen" else "Andere Server, ohne Netz, Funk, Morsen", style = style(13f, 400, colors.secondary))
                }
                GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp, Modifier.padding(start = 6.dp))
            }
        }
        Column(Modifier.place("betreiber")) { own?.invoke() }
        // 9f07ed48: like Signal's APK – a notification „Update verfügbar“, one tap installs (only the build from lisoftware.de)
        Column(Modifier.place("updates")) {
        if (updates != null) Section("UPDATES", footer = "LiChat $version. Fragt nur lisoftware.de nach der neuesten Version, ohne Kennung oder " +
            "Gerätedaten. Installiert wird erst, wenn du es antippst.\n\n$PREVIEWS") {
            SwitchRow("Automatisch nach Updates suchen", updates, onUpdates)
            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            SwitchRow("Vorschau-Versionen anbieten", previews, onPreviews)
            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            UpdateSuche(updateStatus, onUpdateNow, onUpdate)
        }
        }
        Column(Modifier.place("verbindung")) {
        Section("VERBINDUNG", footer = "LiChat hält selbst eine Verbindung zu deinem Server – kein anderer Dienst erfährt, wann du Nachrichten bekommst. " +
            "Solange Android LiChat beim Akku einschränkt, können Nachrichten verspätet kommen.") {
            Row(Modifier.fillMaxWidth().clickable(enabled = !unrestricted, onClick = onUnrestrict).padding(horizontal = 16.dp, vertical = 12.dp),
                verticalAlignment = Alignment.CenterVertically) {
                BasicText("Akku-Einschränkung", style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
                BasicText(if (unrestricted) "Aus" else "An", style = style(17f, 400, if (unrestricted) colors.secondary else colors.accent))
            }
            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp)) {
                BasicText("Server", style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
                BasicText(account.server.url.removePrefix("https://"), style = style(15f, 400, colors.secondary), maxLines = 1)
            }
        }
        }
        Column(Modifier.place("konto")) {
        Section("ACCOUNT") {
            BasicText("Account löschen …", style = style(17f, 400, colors.red),
                modifier = Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onDelete).padding(horizontal = 16.dp, vertical = 12.dp))
        }
        }
        Spacer(Modifier.height(20.dp))
        Section(null, modifier = Modifier.place("lizenzen")) {
            Row(Modifier.fillMaxWidth().clickable(role = Role.Button) { focus.clearFocus(); showingLicences = true }.padding(horizontal = 16.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
                BasicText("Lizenzen", style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
                GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp, Modifier.padding(start = 6.dp))
            }
        }
        BasicText("LiChat ${io.github.veritasx1.lichat.BuildConfig.VERSION_NAME} · lisoftware.de/lichat", style = style(13f, 400, colors.secondary).copy(textAlign = TextAlign.Center),
            modifier = Modifier.fillMaxWidth().padding(top = 8.dp, bottom = 24.dp))
      }
      if (query.isNotBlank()) Column(Modifier.wholeScreen("Suchergebnisse").nothingBehind().background(colors.grouped).verticalScroll(rememberScrollState())) {
        androidx.activity.compose.BackHandler { query = "" }
        val found = io.github.veritasx1.lichat.core.Einstellungssuche.find(query) { when (it.key) {
            "sicherung" -> backup != null; "status" -> status != null; "blockiert" -> blocked.isNotEmpty(); "betreiber" -> own != null; "updates" -> updates != null
            "fediverse" -> fediverse != null; "mastodon" -> mastodon != null; "server" -> requests != null; "mesh" -> sound; else -> true } }
        if (found.isEmpty()) BasicText("Nichts gefunden", style = style(17f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 32.dp, vertical = 14.dp))
        else Section(null) { found.forEachIndexed { i, one ->
            if (i > 0) Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(role = Role.Button) { focus.clearFocus(); query = ""; elsewhere = one.other; showingDevices = one.key == "geraete"; showingLicences = one.key == "lizenzen"; target = one.key }.padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    BasicText(one.name, style = style(17f, 400, colors.label))
                    if (one.other) BasicText(OTHER_WAYS, style = style(13f, 400, colors.secondary))
                }
                GlyphIcon(Glyph.Chevron, colors.tertiary, 14.dp, Modifier.padding(start = 6.dp))
            }
        } }
      }
     }
    }
    if (showingLicences) LizenzenView { showingLicences = false }
    // over the settings, which stay as they are beneath it
    if (showingDevices) {
        androidx.activity.compose.BackHandler { showingDevices = false }
        Column(Modifier.wholeScreen("Geräte").nothingBehind().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars.union(WindowInsets.ime))) {
            BarBox {
                BasicText("Geräte", style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).semantics { heading() })
                Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Zurück", colors.accent, 600) { showingDevices = false } }
            }
            FailedNote(failed, onFailedSeen)
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
        Section(null, footer = "Auf dem neuen Gerät „Ich nutze LiChat schon auf einem anderen Gerät“ wählen. Es zeigt einen Code. Es bekommt deinen Verlauf und " +
            "liest mit, was danach kommt. Gerätenamen bleiben auf dem Gerät, der Server kennt sie nicht. Wie viele Geräte du hast und hattest, kann jeder Account auf deinem Server abrufen.") {
            devices.orEmpty().forEachIndexed { i, d ->
                if (i > 0) Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    val since = java.text.SimpleDateFormat("dd.MM.yyyy, HH:mm", java.util.Locale.GERMANY).format(java.util.Date(d.since * 1000))
                    Column(Modifier.weight(1f)) {
                        BasicText(if (d.isThis) "Dieses Gerät" + (if (d.name.isNotEmpty()) " (${d.name})" else "") else "Gerät", style = style(17f, 400, colors.label))
                        BasicText("seit $since", style = style(13f, 400, colors.secondary))
                        if (d.unconfirmed) BasicText("Nicht bestätigt", style = style(13f, 600, colors.red))
                        if (confirm == d.id) BasicText("Es bekommt nichts Neues mehr. Was schon darauf ist, bleibt dort lesbar. Was dort noch auf das Senden wartet, wird nicht mehr gesendet.", style = style(13f, 400, colors.secondary),
                            modifier = Modifier.padding(top = 2.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
                    }
                    if (!d.isThis) Box(Modifier.heightIn(min = 44.dp).clip(RoundedCornerShape(8.dp)).clickable(role = Role.Button) {
                            if (confirm == d.id) { confirm = null; onRemoveDevice(d.id) } else confirm = d.id
                        }.padding(horizontal = 6.dp), contentAlignment = Alignment.Center) {
                        BasicText(if (confirm == d.id) "Wirklich abmelden?" else "Abmelden", style = style(15f, if (confirm == d.id) 600 else 400, colors.red))
                    }
                }
            }
            if (devices == null) BasicText("Wird geladen …", style = style(15f, 400, colors.secondary), modifier = Modifier.padding(16.dp))
            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            when {
                linking != null -> BasicText(linking, style = style(17f, 400, colors.secondary), modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp))
                adding -> {
                    // the whole of it above the keyboard, not only the line with the cursor (Michelle 26.12.)
                    val view = remember { androidx.compose.foundation.relocation.BringIntoViewRequester() }
                    val keyboard = WindowInsets.ime.getBottom(androidx.compose.ui.platform.LocalDensity.current)
                    LaunchedEffect(keyboard, deviceProblem) { if (keyboard > 0 || deviceProblem != null) view.bringIntoView() }
                    Column(Modifier.bringIntoViewRequester(view)) {
                        BasicText(BOTH_NEW, style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 10.dp))
                        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                            BasicTextField(code, { code = it.uppercase().take(12) }, singleLine = true, keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.Characters, autoCorrectEnabled = false, keyboardType = androidx.compose.ui.text.input.KeyboardType.Ascii), textStyle = style(17f, 400, colors.label),
                                cursorBrush = SolidColor(colors.accent), modifier = Modifier.weight(1f).padding(vertical = 6.dp).semantics { contentDescription = "Code vom neuen Gerät" },
                                decorationBox = { inner -> if (code.isEmpty()) BasicText("Code vom neuen Gerät", style = style(17f, 400, colors.placeholder)); inner() })
                            TextButton("Verbinden", colors.accent, 600, enabled = code.replace("-", "").length >= 8) { onAddDevice(code.trim()) }
                        }
                        DeviceProblem(deviceProblem)
                    }
                }
                else -> DeviceProblem(deviceProblem)
            }
            if (linking == null && adding) {
                Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                BasicText("QR-Code scannen …", style = style(17f, 400, colors.accent),
                    modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { adding = false; onScanDevice() }.padding(horizontal = 16.dp, vertical = 12.dp))
                Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                BasicText("Per Ton empfangen …", style = style(17f, 400, colors.accent),
                    modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { adding = false; onHearDevice() }.padding(horizontal = 16.dp, vertical = 12.dp))
            }
            when {
                linking != null || adding -> Unit
                else -> BasicText("Gerät hinzufügen …", style = style(17f, 400, colors.accent),
                    modifier = Modifier.fillMaxWidth().clickable(role = Role.Button) { adding = true }.padding(horizontal = 16.dp, vertical = 12.dp))
            }
        }
                Spacer(Modifier.height(24.dp).windowInsetsPadding(WindowInsets.navigationBars))
            }
        }
    }
    if (elsewhere) {
        androidx.activity.compose.BackHandler { elsewhere = false }
        Column(Modifier.wholeScreen(OTHER_WAYS).nothingBehind().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars.union(WindowInsets.ime))) {
            BarBox {
                BasicText(OTHER_WAYS, style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).semantics { heading() })
                Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton("Zurück", colors.accent, 600) { elsewhere = false } }
            }
            FailedNote(failed, onFailedSeen)
            Column(Modifier.weight(1f).place("/anderes").verticalScroll(otherScroll)) {
                Column(Modifier.place("fediverse")) { fediverse?.invoke() }
                Column(Modifier.place("mastodon")) { mastodon?.invoke() }
        Column(Modifier.place("server")) {
                if (requests != null) Section("ANDERE SERVER", footer = "Personen auf anderen Servern können anfragen, ob sie dir schreiben dürfen. Sie erfahren nicht, ob du das ausgeschaltet hast. " +
                    "Wer „Mein Kontakt“ von dir hat, braucht keine Anfrage.") {
                    SwitchRow("Anfragen annehmen", requests, onRequests)
                    blockedServers.forEach { address ->
                        Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                        Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                BasicText(address, style = style(17f, 400, colors.label))
                                BasicText("Keine Anfragen von hier", style = style(13f, 400, colors.secondary))
                            }
                            TextButton("Zulassen", colors.accent) { onAllowServer(address) }
                        }
                    }
                }
        }
                // f0e9923d: only adds an entry to the ⊕ menu, nothing sounds or listens from here
        Column(Modifier.place("ohnenetz")) {
                Section("OHNE NETZ", footer = "Kurze Texte an ein Gerät in der Nähe, per Bluetooth, mit Tönen oder Licht. Du findest das im Gespräch unter „+“. Es beginnt " +
                    "erst, wenn du darauf tippst. Gemorstes kann jeder mitlesen, alles andere ist Ende-zu-Ende-verschlüsselt.") {
                    SwitchRow("Wege ohne Netz anbieten", sound, onSound)
                }
        }
                // 321eebee: an attempt, only for who has such a radio
                if (sound) {
                    var address by remember { mutableStateOf(radio.takeIf { it != io.github.veritasx1.lichat.core.Meshtastic.BLUETOOTH }.orEmpty()) }
                    var home by remember { mutableStateOf(address.isNotEmpty()) }
        Column(Modifier.place("mesh")) {
                    Section("MESHTASTIC (VERSUCH)", footer = "Kleine Funkgeräte, die kurze Texte kilometerweit weitergeben. Beide brauchen ein eigenes. " +
                        "Ist eins gewählt, steht „Per Funkgerät (Versuch)“ in Einzelgesprächen unter „+“. LiChat verbindet sich erst, wenn du darauf tippst. Mit echten Funkgeräten noch nicht erprobt.") {
                        @Composable
                        fun choice(label: String, on: Boolean, onPick: () -> Unit) = Row(Modifier.fillMaxWidth().selectable(selected = on, role = Role.RadioButton, onClick = onPick)
                            .padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                            BasicText(label, style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
                            if (on) GlyphIcon(Glyph.Check, colors.accent, 18.dp)
                        }
                        choice("Kein Funkgerät", radio.isEmpty() && !home) { home = false; onRadio("") }
                        Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                        if (radioPossible) {
                            choice("Per Bluetooth", !home && radio == io.github.veritasx1.lichat.core.Meshtastic.BLUETOOTH) { home = false; onRadio(io.github.veritasx1.lichat.core.Meshtastic.BLUETOOTH) }
                            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                        }
                        choice("Im Heimnetz", home) { home = true; onRadio(address.trim()) }
                        if (home) {
                            Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                            BasicTextField(address, { address = it.take(80); onRadio(address.trim()) }, singleLine = true, textStyle = style(17f, 400, colors.label),
                                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(autoCorrectEnabled = false, keyboardType = androidx.compose.ui.text.input.KeyboardType.Uri),
                                cursorBrush = SolidColor(colors.accent), modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp).semantics { contentDescription = "Adresse des Funkgeräts" },
                                decorationBox = { inner -> if (address.isEmpty()) BasicText("Adresse, z. B. 192.0.2.50", style = style(17f, 400, colors.placeholder)); inner() })
                        }
                    }
        }
                }
        Column(Modifier.place("toene")) {
                Section("TÖNE, LICHT UND MORSEN", footer = "Die andere Person erfährt, dass du gleich sendest, und kann zuhören. Du siehst es ebenso.") {
                    SwitchRow("Hinweis vor dem Senden", hints, onHints)
                }
        }
                Spacer(Modifier.height(24.dp).windowInsetsPadding(WindowInsets.navigationBars))
            }
        }
    }
    // over the page, not in its scrolling column – there they opened somewhere below the fold (e18e7a37)
    li.material.LiErscheinen(choosingLock) { ChoiceSheet(LOCK_TIMES.map { it.second }, LOCK_TIMES.indexOfFirst { it.first == lockAfter },
        onChoose = { onLockAfter(LOCK_TIMES[it].first); choosingLock = false }, onCancel = { choosingLock = false }) }
    li.material.LiErscheinen(choosingKeep) { ChoiceSheet(keepNames.map { it.second }, keepNames.indexOfFirst { it.first == stickerKeep }, onChoose = { n ->
        choosingKeep = false
        stickerKeep = keepNames[n].first
        runCatching { account.stickers.setKeep(stickerKeep) }
    }, onCancel = { choosingKeep = false }) }
}

const val OTHER_WAYS = "Andere Netze und Funk"

val LOCK_TIMES = listOf(0 to "Sofort", 60 to "Nach 1 Minute", 900 to "Nach 15 Minuten", 3600 to "Nach 1 Stunde")

/** LiChat locked (99eea3f7): nothing of the chats shows; „Entsperren“ asks for the phone's screen lock – at once when it appears. */
@Composable
fun LockScreen(onUnlock: () -> Unit) {
    val colors = palette()
    LaunchedEffect(Unit) { onUnlock() }
    Column(Modifier.fillMaxSize().background(colors.background).windowInsetsPadding(WindowInsets.systemBars),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
        AppIcon(72.dp)
        GlyphIcon(Glyph.Lock, colors.secondary, 22.dp, Modifier.padding(top = 24.dp))
        BasicText("LiChat ist gesperrt", style = style(22f, 600, colors.label), modifier = Modifier.padding(top = 8.dp))
        BasicText("Mit der Displaysperre deines Handys entsperren.", style = style(15f, 400, colors.secondary), modifier = Modifier.padding(top = 6.dp))
        Box(Modifier.padding(top = 28.dp).clip(RoundedCornerShape(14.dp)).background(colors.mine).clickable(role = Role.Button, onClick = onUnlock)
            .padding(horizontal = 40.dp, vertical = 14.dp)) { BasicText("Entsperren", style = style(17f, 600, colors.onMine)) }
    }
}

/** The account is there, but could not be opened (too little memory, a key the phone does not give just now). [reason]: why not and what helps, there before the first tap;
 *  [again]: null when it is open now, else the same anew. */
@Composable
fun ShutScreen(reason: String, again: () -> String?) {
    val colors = palette(); var why by remember { mutableStateOf(reason) }
    Column(Modifier.fillMaxSize().background(colors.background).windowInsetsPadding(WindowInsets.systemBars).verticalScroll(rememberScrollState()).padding(horizontal = 32.dp, vertical = 16.dp),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
        AppIcon(72.dp)
        BasicText("LiChat kann deinen Account gerade nicht öffnen", style = style(22f, 600, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 24.dp))
        BasicText("Es ist noch da.", style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 6.dp))
        Box(Modifier.padding(top = 28.dp).clip(RoundedCornerShape(14.dp)).background(colors.mine).clickable(role = Role.Button) { again()?.let { why = "Das hat noch nicht geklappt. $it" } }
            .padding(horizontal = 32.dp, vertical = 14.dp)) { BasicText("Noch einmal versuchen", style = style(17f, 600, colors.onMine)) }
        BasicText(why, style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center),
            modifier = Modifier.padding(top = 20.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
    }
}

/** Apple's switch: green when on, 51 × 31 dp (Li-Gestaltung) – only drawn; the row around it is what is tapped. */
@Composable
fun Switch(on: Boolean) {
    val colors = palette()
    Box(Modifier.size(51.dp, 31.dp).clip(CircleShape).background(if (on) colors.green else colors.fill).padding(2.dp),
        contentAlignment = if (on) Alignment.CenterEnd else Alignment.CenterStart) {
        Box(Modifier.size(27.dp).clip(CircleShape).background(Color.White))
    }
}

/** A settings row with a switch: the whole row toggles, and it is one switch node with its label and state – like iOS
 *  and LiMail (Michelle: before, only the pixels of the switch reacted and it had no checked state). */
@Composable
fun SwitchRow(label: String, on: Boolean, onChange: (Boolean) -> Unit) {
    val colors = palette()
    Row(Modifier.fillMaxWidth().toggleable(value = on, role = Role.Switch, onValueChange = onChange)
        .padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        BasicText(label, style = style(17f, 400, colors.label), modifier = Modifier.weight(1f))
        Switch(on)
    }
}

// ---------------------------------------------------------------------------------------------- sign in

private const val SERVER_PLACEHOLDER = "https://…"

/** „Neues Gerät verbinden?“ (6c9e0340): the number to compare with the new device; everything but „Verbinden“ means no. */
@Composable
fun LinkConfirm(number: String, connecting: Boolean = false, onConnect: () -> Unit, onReject: () -> Unit) {
    val colors = palette()
    androidx.activity.compose.BackHandler(onBack = onReject)
    Box(Modifier.fillMaxSize().liAbdunkeln(Color(0x66000000)).clickable(onClick = onReject), contentAlignment = Alignment.Center) {
        Column(Modifier.liDialogFlaeche().padding(32.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell).clickable(enabled = false) {}.padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally) {
            BasicText(number, style = style(40f, 700, colors.label).copy(letterSpacing = androidx.compose.ui.unit.TextUnit(2f, androidx.compose.ui.unit.TextUnitType.Sp)),
                modifier = Modifier.padding(vertical = 12.dp).semantics { contentDescription = "Prüfzahl ${number.toList().joinToString(" ")}" })
            BasicText(if (connecting) SAME_THERE else SAME_HERE, style = style(17f, 600, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
            Spacer(Modifier.height(12.dp))
            if (connecting) TextButton("Abbrechen", colors.accent, onClick = onReject)
            else {
                BigButton("Ja, gleiche Zahl", onClick = onConnect)
                TextButton("Nein", colors.accent, onClick = onReject)
            }
        }
    }
}

private const val SAME_HERE = "Steht diese Zahl auch auf dem anderen Gerät?"
private const val SAME_THERE = "Tipp jetzt auch auf dem anderen Gerät auf „Ja, gleiche Zahl“."
internal const val BOTH_NEW = "Beide Geräte brauchen LiChat 1.5 oder neuer. Leg sie nebeneinander."

@Composable
fun SetupScreen(busy: Boolean, problem: String?, linkCode: String? = null, linkNumber: Pair<String, String>? = null, numberSame: Boolean = false, onNumberSame: () -> Unit = {}, onLink: (String) -> Unit = {}, onLinkCancel: () -> Unit = {},
                suggestions: List<String> = emptyList(), scannedInvite: Pair<String, String>? = null, onScanInvite: () -> Unit = {}, onHearInvite: () -> Unit = {},
                onBack: (() -> Unit)? = null, startLinking: Boolean = false, onNoInvitation: (String) -> Unit = {}, note: String? = null,
                onSignIn: (String, String, String, String, String) -> Unit) {
    val colors = palette()
    // Empty from the factory (Olaf 10.10., bf77cf96): the address comes with the invitation – no server is built in,
    // and nothing goes out before „Konto erstellen“.
    var server by remember { mutableStateOf("") }
    var linkMode by remember { mutableStateOf(startLinking) }
    if (onBack != null && !busy && linkCode == null) androidx.activity.compose.BackHandler(onBack = onBack)
    var hadCode by remember { mutableStateOf(false) }
    LaunchedEffect(linkCode) { if (linkCode != null) hadCode = true }
    if (linkMode || linkCode != null) {
        // A second device (card da5cbfcb): this one shows a code, the existing device accepts it – like Signal.
        Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars.union(WindowInsets.ime))
            .verticalScroll(rememberScrollState()).padding(top = 48.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            AppIcon(88.dp)
            BasicText("Mit vorhandenem Gerät verbinden", style = style(24f, 700, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(16.dp))
            if (linkCode == null) {
                Section(null) {
                    val focus = remember { FocusRequester() }
                    Row(Modifier.fillMaxWidth().opens(focus).padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                        BasicText("Server", style = style(17f, 400, colors.label), modifier = Modifier.width(120.dp))
                        BasicTextField(server, { server = it }, singleLine = true, keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.None, autoCorrectEnabled = false, keyboardType = androidx.compose.ui.text.input.KeyboardType.Uri), textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
                            modifier = Modifier.weight(1f).focusRequester(focus).semantics { contentDescription = "Server" },
                            decorationBox = { field -> Box { if (server.isEmpty()) BasicText(SERVER_PLACEHOLDER, style = style(17f, 400, colors.placeholder)); field() } })
                    }
                }
                BasicText("Dieselbe Adresse wie auf deinem anderen Gerät. Auf dem Handy steht sie dort in den Einstellungen unter „Verbindung“.", style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 32.dp, end = 32.dp, top = 6.dp))
                if (problem != null) BasicText(problem, style = style(13f, 400, colors.red).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(16.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
                val ready = !busy && io.github.veritasx1.lichat.core.completeServer(server).length > 8
                Box(Modifier.padding(16.dp).fillMaxWidth().height(50.dp).clip(RoundedCornerShape(14.dp)).background(if (ready) colors.mine else colors.fill)
                    .clickable(enabled = ready, role = Role.Button) { server = io.github.veritasx1.lichat.core.completeServer(server); onLink(server) }, contentAlignment = Alignment.Center) {
                    BasicText(if (hadCode) "Neuen Code anzeigen" else "Code anzeigen", style = style(17f, 600, if (ready) colors.onMine else colors.tertiary))
                }
            } else if (linkNumber != null) {
                // 6c9e0340: both devices show the same number, and it is confirmed on both.
                BasicText(linkNumber.first, style = style(48f, 700, colors.label).copy(letterSpacing = androidx.compose.ui.unit.TextUnit(3f, androidx.compose.ui.unit.TextUnitType.Sp)),
                    modifier = Modifier.padding(16.dp).semantics { contentDescription = "Prüfzahl ${linkNumber.first.toList().joinToString(" ")}" })
                BasicText("Account: ${linkNumber.second}", style = style(17f, 600, colors.label), modifier = Modifier.padding(bottom = 12.dp))
                BasicText(if (numberSame) SAME_THERE else SAME_HERE, style = style(17f, 600, colors.label).copy(textAlign = TextAlign.Center),
                    modifier = Modifier.padding(horizontal = 32.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
                if (!numberSame) BigButton("Ja, gleiche Zahl", modifier = Modifier.padding(top = 12.dp), onClick = onNumberSame)
                if (problem != null) BasicText(problem, style = style(13f, 400, colors.red).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(16.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
            } else {
                QrCode(io.github.veritasx1.lichat.core.Account.linkUri(server, linkCode), Modifier.padding(top = 8.dp).size(220.dp)
                    .semantics { contentDescription = "QR-Code zum Verbinden" })
                BasicText(linkCode, style = style(40f, 700, colors.label).copy(letterSpacing = androidx.compose.ui.unit.TextUnit(3f, androidx.compose.ui.unit.TextUnitType.Sp)),
                    modifier = Modifier.padding(16.dp).semantics { contentDescription = "Code ${linkCode.toList().joinToString(" ")}" })
                BasicText(BOTH_NEW, style = style(15f, 600, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp).padding(bottom = 8.dp))
                BasicText("Auf deinem anderen Gerät: Einstellungen › Geräte › „Gerät hinzufügen …“ – den QR-Code scannen oder den Code eingeben. Er gilt 10 Minuten.",
                    style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp))
                TonSenden { io.github.veritasx1.lichat.core.Account.linkUri(server, linkCode) }
                BasicText(if (busy) "Warte auf dein anderes Gerät …" else "", style = style(15f, 400, colors.secondary), modifier = Modifier.padding(16.dp))
                if (problem != null) BasicText(problem, style = style(13f, 400, colors.red).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(16.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
            }
            TextButton(if (linkNumber != null && !numberSame) "Nein" else "Abbrechen", colors.accent) { linkMode = false; hadCode = false; onLinkCancel(); if (startLinking) onBack?.invoke() }
        }
        return
    }
    var invite by remember { mutableStateOf("") }
    // Olaf 10.10.: an invitation's QR code brings server and code along – the new person only types their name.
    var fromCode by remember { mutableStateOf(false) }
    LaunchedEffect(scannedInvite) {
        scannedInvite?.let { (address, code) -> if (address.isNotBlank()) server = address; invite = code; fromCode = true }
    }
    // Name as people write it (Olaf 09.10.: capitals, spaces); the user name is made from it and can be changed.
    var first by remember { mutableStateOf("") }
    var last by remember { mutableStateOf("") }
    var name by remember { mutableStateOf("") }
    var nameTouched by remember { mutableStateOf(false) }
    if (!nameTouched) name = io.github.veritasx1.lichat.core.suggestUsername(first, last)
    Column(Modifier.fillMaxSize().background(colors.grouped).windowInsetsPadding(WindowInsets.statusBars.union(WindowInsets.ime))
        .verticalScroll(rememberScrollState()).padding(top = 48.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        AppIcon(88.dp)
        BasicText("Neuer Account", style = style(28f, 700, colors.label), modifier = Modifier.padding(top = 16.dp))
        BasicText("Mit der Einladung deines Servers. Deine Gespräche in LiChat sind Ende-zu-Ende-verschlüsselt.", style = style(15f, 400, colors.secondary).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(horizontal = 32.dp, vertical = 10.dp))
        if (fromCode) Row(Modifier.fillMaxWidth().padding(horizontal = 32.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            GlyphIcon(Glyph.Check, colors.green, 18.dp)
            Column(Modifier.weight(1f).padding(start = 8.dp).semantics(mergeDescendants = true) { contentDescription = "Einladung erkannt, Server ${server}" }) {
                BasicText("Einladung erkannt", style = style(15f, 600, colors.label))
                BasicText(server.removePrefix("https://").removePrefix("http://"), style = style(13f, 400, colors.secondary), maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            TextButton("Ändern", colors.accent) { fromCode = false }
        } else Box(Modifier.padding(horizontal = 16.dp, vertical = 6.dp).fillMaxWidth().height(50.dp).clip(RoundedCornerShape(14.dp))
            .border(1.dp, colors.accent, RoundedCornerShape(14.dp)).clickable(role = Role.Button, onClick = onScanInvite), contentAlignment = Alignment.Center) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                GlyphIcon(Glyph.Camera, colors.accent, 20.dp)
                BasicText("Einladung scannen", style = style(17f, 600, colors.accent), modifier = Modifier.padding(start = 8.dp))
            }
        }
        // 57a67a2d: typed by hand it is whole only at the end, then „Konto erstellen“ takes it apart
        fun takeInvite(v: String, all: Boolean) {
            val whole = io.github.veritasx1.lichat.core.Account.parseInviteUri(v)?.takeIf { all }
            if (whole != null) { if (whole.first.isNotBlank()) server = whole.first; invite = whole.second; fromCode = true }          // the whole link pasted
            else if (io.github.veritasx1.lichat.core.WaitingLink.named(v) != null) { invite = ""; onNoInvitation(v) }                    // looks like an invitation, but is none (3f42b407)
            else invite = v
        }
        // 86741e56: pasting stands beside scanning. The clipboard is read only at the tap.
        val clipboard = androidx.compose.ui.platform.LocalClipboardManager.current; var empty by remember { mutableStateOf(false) }
        if (!fromCode) {
            TextButton("Link oder Code einfügen", colors.accent) { val copied = clipboard.getText()?.text?.trim().orEmpty(); empty = copied.isEmpty(); if (!empty) takeInvite(copied.take(2000), true) }
            if (empty) BasicText("In der Zwischenablage liegt kein Text.", style = style(13f, 400, colors.secondary), modifier = Modifier.semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
            TextButton("Per Ton empfangen", colors.accent, onClick = onHearInvite)
        }
        Section(null) {
            val rows = listOf(Triple("Server", server) { v: String -> server = v }, Triple("Einladung", invite) { v: String -> takeInvite(v, v.length > invite.length + 1) },
                Triple("Vorname", first) { v: String -> first = v }, Triple("Nachname", last) { v: String -> last = v },
                Triple("Benutzername", name) { v: String -> name = io.github.veritasx1.lichat.core.typedUsername(v); nameTouched = true })
            (if (fromCode) rows.drop(2) else rows).let { shown -> shown.forEachIndexed { i, (label, value, set) ->
                val focus = remember(label) { FocusRequester() }
                Row(Modifier.fillMaxWidth().opens(focus).padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    BasicText(label, style = style(17f, 400, colors.label), modifier = Modifier.width(120.dp))
                    LineField(value, set, singleLine = true, keyboardOptions = when (label) { "Vorname", "Nachname" -> androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.Words, autoCorrectEnabled = true); "Server" -> androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.None, autoCorrectEnabled = false, keyboardType = androidx.compose.ui.text.input.KeyboardType.Uri); "Einladung" -> androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.Characters, autoCorrectEnabled = false, keyboardType = androidx.compose.ui.text.input.KeyboardType.Ascii); else -> androidx.compose.foundation.text.KeyboardOptions(capitalization = androidx.compose.ui.text.input.KeyboardCapitalization.None, autoCorrectEnabled = false) }, textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
                        modifier = Modifier.weight(1f).focusRequester(focus).semantics { contentDescription = label },
                        decorationBox = { field -> Box { if (label == "Server" && value.isEmpty()) BasicText(SERVER_PLACEHOLDER, style = style(17f, 400, colors.placeholder)); field() } })
                }
                if (i < shown.lastIndex) Box(Modifier.padding(start = 16.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
            } }
        }
        if (note != null) BasicText(note, style = style(15f, 400, colors.label), modifier = Modifier.padding(start = 32.dp, end = 32.dp, top = 8.dp, bottom = 4.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
        if (!fromCode) BasicText("Die Server-Adresse steht in deiner Einladung. Am einfachsten: „Einladung scannen“.",
            style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 32.dp, end = 32.dp, top = 6.dp))
        BasicText("Den Benutzernamen sehen dein Server und alle, mit denen du schreibst. Du kannst ihn frei wählen: klein, ohne Leerzeichen. Er bleibt für immer. Ein Kennwort brauchst du nicht. Vor- und Nachname gehen nur an deine Gesprächspartner und dürfen leer bleiben.",
            style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 32.dp, end = 32.dp, top = 6.dp))
        if (problem != null) BasicText(problem, style = style(13f, 400, colors.red).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(16.dp).semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
        // ebc3d629: the name is taken – free ones to tap, then „Konto erstellen“ again
        var picked by remember(suggestions) { mutableStateOf<String?>(null) }
        if (suggestions.isNotEmpty() && picked == null) Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally)) {
            suggestions.forEach { free ->
                Box(Modifier.heightIn(min = 44.dp).clip(CircleShape).clickable(role = Role.Button) { name = free; nameTouched = true; picked = free }, contentAlignment = Alignment.Center) {
                    BasicText(free, style = style(15f, 400, colors.accent), modifier = Modifier.clip(CircleShape).background(colors.cell).padding(horizontal = 12.dp, vertical = 7.dp))
                }
            }
        }
        val typed = io.github.veritasx1.lichat.core.Account.parseInviteUri(invite)          // the whole link, typed by hand
        val missing = listOfNotNull("Server".takeIf { typed?.first?.isNotBlank() != true && io.github.veritasx1.lichat.core.completeServer(server).length <= 8 }, "Einladung".takeIf { invite.isBlank() }, "Benutzername".takeIf { name.isBlank() })
        val ready = !busy && missing.isEmpty()
        // why the button is grey (86741e56)
        if (!busy && missing.isNotEmpty()) BasicText("Es fehlt noch: " + (if (missing.size > 1) missing.dropLast(1).joinToString(", ") + " und " else "") + missing.last(),
            style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 32.dp, end = 32.dp, top = 14.dp))
        Box(Modifier.padding(16.dp).fillMaxWidth().height(50.dp).clip(RoundedCornerShape(14.dp)).background(if (ready) colors.mine else colors.fill)
            .clickable(enabled = ready, role = Role.Button) { typed?.let { (address, code) -> if (address.isNotBlank()) server = address; invite = code }; server = io.github.veritasx1.lichat.core.completeServer(server); name = io.github.veritasx1.lichat.core.suggestUsername(name); onSignIn(server, invite.trim(), name, first.trim(), last.trim()) }, contentAlignment = Alignment.Center) {
            BasicText(if (busy) "Account wird erstellt …" else "Account erstellen", style = style(17f, 600, if (ready) colors.onMine else colors.tertiary))
        }
        TextButton("Mit vorhandenem Gerät verbinden", colors.accent) { linkMode = true }
        if (onBack != null) TextButton("Zurück", colors.accent, onClick = onBack)
        Spacer(Modifier.height(24.dp))
    }
}

// ---------------------------------------------------------------------------------------------- explanation

/** Once, before Android asks (Michelle Z6): why LiChat wants to notify and to run without battery limits. */
@Composable
fun Explain(onContinue: () -> Unit, onLater: () -> Unit) {
    val colors = palette()
    Box(Modifier.fillMaxSize().dimmedAndShut(), contentAlignment = Alignment.Center) {
        Column(Modifier.liDialogFlaeche().padding(36.dp).clip(RoundedCornerShape(14.dp)).background(colors.cell), horizontalAlignment = Alignment.CenterHorizontally) {
            BasicText("Nachrichten sofort bekommen", style = style(17f, 600, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.padding(top = 18.dp, start = 16.dp, end = 16.dp))
            BasicText("LiChat hält selbst eine Verbindung zu deinem Server, auch wenn die App geschlossen ist. Für Mitteilungen ist kein anderer Dienst nötig. " +
                "Dafür fragt Android gleich zweimal: ob LiChat Mitteilungen zeigen darf und ob es vom Akkusparen ausgenommen wird. " +
                "Ohne das kommen Nachrichten erst, wenn du LiChat öffnest.", style = style(13f, 400, colors.label).copy(textAlign = TextAlign.Center),
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp))
            Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
            BasicText("Weiter", style = style(17f, 600, colors.accent).copy(textAlign = TextAlign.Center),
                modifier = Modifier.fillMaxWidth().clickable(onClick = onContinue).padding(12.dp))
            Box(Modifier.fillMaxWidth().height(0.5.dp).background(colors.separator))
            BasicText("Später", style = style(17f, 400, colors.accent).copy(textAlign = TextAlign.Center),
                modifier = Modifier.fillMaxWidth().clickable(onClick = onLater).padding(12.dp))
        }
    }
}

/** „… tippt“ as Olaf chose it (884f7c8a, variants 4 and 5 of the template page): alone a thought bubble – the wave in a
 *  grey capsule with two small circles at its lower left; in a group „X schreibt …“ over a smaller wave. The wave: each dot
 *  in turn darker and ~38 % bigger, peaks at 380/580/760 ms, a cycle of 1.84 s with a rest. With „Animationen entfernen“
 *  the dots breathe together (lighter, darker – no movement). */
@Composable
fun TypingBubble(group: Boolean = false, label: String = "") {
    val context = androidx.compose.ui.platform.LocalContext.current
    val colors = palette()
    val dark = colors.dark      // LiChat's own appearance, not always the system's
    val still = remember {
        runCatching { android.provider.Settings.Global.getFloat(context.contentResolver, android.provider.Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }.getOrDefault(false)
    }
    // Our own clock (frames, not the animator): it runs for the breathing too when the system's animations are off.
    var time by remember { mutableStateOf(0f) }
    LaunchedEffect(Unit) {
        if (!TypingAnimation.running) return@LaunchedEffect
        val start = androidx.compose.runtime.withFrameMillis { it }
        while (true) androidx.compose.runtime.withFrameMillis { time = ((it - start) % 1840).toFloat() }
    }
    val capsule = if (dark || colors.tinted) colors.theirs else Color(0xFFECECEC)
    val rest = if (dark) Color(0xFF6C6C72) else Color(0xFFB0B2B4)
    val peak = if (dark) Color(0xFFE6E6EA) else Color(0xFF606060)
    val dot = if (group) 6.dp else 9.dp
    fun strength(top: Float) = if (still) (0.5f - 0.5f * kotlin.math.cos(2 * Math.PI.toFloat() * time / 1840f))
        else (1f - kotlin.math.abs(time - top) / 200f).coerceIn(0f, 1f)
    Column {
        if (group && label.isNotEmpty()) BasicText(label, style = style(11f, 400, colors.secondary), modifier = Modifier.padding(start = 12.dp, top = 6.dp, bottom = 2.dp))
        Box(Modifier.padding(start = if (group) 0.dp else 6.dp, bottom = if (group) 0.dp else 10.dp)) {
            if (!group) {
                // the thought bubble's two little circles at the lower left
                Box(Modifier.align(Alignment.BottomStart).offset(x = (-2).dp, y = 6.dp).size(12.dp).clip(CircleShape).background(capsule))
                Box(Modifier.align(Alignment.BottomStart).offset(x = (-7).dp, y = 13.dp).size(6.dp).clip(CircleShape).background(capsule))
            }
            Row(Modifier.clip(RoundedCornerShape(18.dp)).background(capsule).padding(horizontal = if (group) 10.dp else 12.dp, vertical = if (group) 8.dp else 12.dp),
                horizontalArrangement = Arrangement.spacedBy(if (group) 4.dp else 5.dp), verticalAlignment = Alignment.CenterVertically) {
                listOf(380f, 580f, 760f).forEach { top ->
                    val power = strength(top)
                    val grow = if (still) 1f else 1f + 0.38f * power
                    Box(Modifier.size(dot).graphicsLayer { scaleX = grow; scaleY = grow }.clip(CircleShape)
                        .background(androidx.compose.ui.graphics.lerp(rest, peak, power)))
                }
            }
        }
    }
}

/** „schreibt …“ in the chat list: three small dots in the accent blue as a wave (breathing with „Animationen entfernen“). */
@Composable
fun ListTyping(label: String) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val colors = palette()
    val still = remember {
        runCatching { android.provider.Settings.Global.getFloat(context.contentResolver, android.provider.Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }.getOrDefault(false)
    }
    var time by remember { mutableStateOf(0f) }
    LaunchedEffect(Unit) {
        if (!TypingAnimation.running) return@LaunchedEffect
        val start = androidx.compose.runtime.withFrameMillis { it }
        while (true) androidx.compose.runtime.withFrameMillis { time = ((it - start) % 1840).toFloat() }
    }
    Row(Modifier.semantics(mergeDescendants = true) { contentDescription = label }, verticalAlignment = Alignment.CenterVertically) {
        Row(horizontalArrangement = Arrangement.spacedBy(3.dp), verticalAlignment = Alignment.CenterVertically) {
            listOf(380f, 580f, 760f).forEach { top ->
                val power = if (still) 0.5f - 0.5f * kotlin.math.cos(2 * Math.PI.toFloat() * time / 1840f) else (1f - kotlin.math.abs(time - top) / 200f).coerceIn(0f, 1f)
                val lift = if (still) 0f else -3f * power
                Box(Modifier.size(6.dp).graphicsLayer { translationY = lift * density }.clip(CircleShape)
                    .background(colors.accent.copy(alpha = 0.45f + 0.55f * power)))
            }
        }
        BasicText(label, style = style(15f, 400, colors.accent), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(start = 7.dp))
    }
}

/** Tests switch the endless frame clock off (it would drive their virtual clock past the 6 s of a „tippt“). */
object TypingAnimation { @Volatile var running = true }

/** „Erika schreibt …“, „Erika und Bernd schreiben …“, „Erika, Bernd und Erna schreiben …“ */
fun typingLabel(names: List<String>): String = when (names.size) {
    0 -> ""
    1 -> "${names[0]} schreibt …"
    else -> names.dropLast(1).joinToString(", ") + " und ${names.last()} schreiben …"
}

/** A GIF playing (Android 9+): ImageDecoder's AnimatedImageDrawable in an ImageView, cropped like a photo; it stands still
 *  when the system's animations are off (a tap opens it in the viewer). */
@androidx.annotation.RequiresApi(28)
@Composable
fun GifView(bytes: ByteArray, modifier: Modifier = Modifier) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val still = remember {
        runCatching { android.provider.Settings.Global.getFloat(context.contentResolver, android.provider.Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }.getOrDefault(false)
    }
    val drawable = remember(bytes) {
        io.github.veritasx1.lichat.core.Pictures.moving(bytes, 1024)
    }
    androidx.compose.ui.viewinterop.AndroidView({ c -> android.widget.ImageView(c).apply { scaleType = android.widget.ImageView.ScaleType.CENTER_CROP } }, modifier,
        update = { view ->
            view.setImageDrawable(drawable)
            (drawable as? android.graphics.drawable.AnimatedImageDrawable)?.let { if (still) it.stop() else it.start() }
        })
}

/** A tap on the word in front of a field counts for the field, too. */
@Composable
private fun Modifier.opens(field: FocusRequester): Modifier {
    val keyboard = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    return pointerInput(field) { detectTapGestures { field.requestFocus(); keyboard?.show() } }
}

/** One line of a form. Reached from the field before („Weiter“), the cursor stands behind what is there already; a tap puts it where it was tapped. */
@Composable
private fun LineField(value: String, set: (String) -> Unit, singleLine: Boolean, textStyle: androidx.compose.ui.text.TextStyle, cursorBrush: androidx.compose.ui.graphics.Brush,
                      keyboardOptions: androidx.compose.foundation.text.KeyboardOptions, modifier: Modifier,
                      keyboardActions: androidx.compose.foundation.text.KeyboardActions = androidx.compose.foundation.text.KeyboardActions.Default,
                      decorationBox: @Composable (@Composable () -> Unit) -> Unit) {
    var field by remember { mutableStateOf(androidx.compose.ui.text.input.TextFieldValue(value, androidx.compose.ui.text.TextRange(value.length))) }
    var focused by remember { mutableStateOf(false) }
    // changed on the way in (a user name in small letters): the cursor stays; filled in from elsewhere: behind it
    val shown = if (field.text == value) field else androidx.compose.ui.text.input.TextFieldValue(value, androidx.compose.ui.text.TextRange(if (focused) minOf(field.selection.end, value.length) else value.length))
    BasicTextField(shown, { field = it; if (it.text != value) set(it.text) }, singleLine = singleLine, textStyle = textStyle, cursorBrush = cursorBrush,
        keyboardOptions = keyboardOptions, keyboardActions = keyboardActions, decorationBox = decorationBox,
        modifier = modifier.onFocusChanged {
            if (it.isFocused && !focused) field = shown
            if (!it.isFocused) field = field.copy(selection = androidx.compose.ui.text.TextRange(field.text.length))
            focused = it.isFocused
        })
}

/** A word about my own account (Eigene.kt, notices). [onDevices]: null where there is nothing to look at. */
@Composable
internal fun NoticeCard(title: String, text: String, onClose: () -> Unit, onDevices: (() -> Unit)?) = TonCard(title, onClose) {
    val colors = palette()
    BasicText(text, style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(top = 10.dp))
    Choices(Modifier.padding(top = 8.dp)) {
        TextButton("Schließen", colors.accent, if (onDevices == null) 600 else 400, onClick = onClose)
        if (onDevices != null) TextButton("Geräte anzeigen", colors.accent, 600, onClick = onDevices)
    }
}

/** For what cannot be undone alone. */
@Composable
internal fun SureCard(title: String, text: String, yes: String, onClose: () -> Unit, tint: Color? = null, onYes: () -> Unit) = SureCard(title, text, yes, "Abbrechen", onClose, tint, onYes)

@Composable
internal fun SureCard(title: String, text: String, yes: String, no: String, onClose: () -> Unit, tint: Color?, onYes: () -> Unit) = TonCard(title, onClose) {
    val colors = palette()
    BasicText(text, style = style(15f, 400, colors.label).copy(textAlign = TextAlign.Center), modifier = Modifier.fillMaxWidth().padding(top = 10.dp))
    Choices(Modifier.padding(top = 8.dp)) {
        TextButton(no, colors.accent, onClick = onClose)
        TextButton(yes, tint ?: colors.red, 600, onClick = onYes)
    }
}

/** f036: the group message I answer privately, above the input until it is sent or ✕. */
@Composable
internal fun WaitingQuote(whose: String, words: String, onGone: () -> Unit) {
    val colors = palette()
    Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(3.dp, 32.dp).background(colors.accent))
        Column(Modifier.weight(1f).padding(start = 8.dp)) {
            BasicText(whose, style = style(13f, 600, colors.accent))
            BasicText(words, style = style(13f, 400, colors.secondary), maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Box(Modifier.size(44.dp).clip(CircleShape).clickable(onClick = onGone).semantics { contentDescription = "Zitat aufheben" }, contentAlignment = Alignment.Center) { GlyphIcon(Glyph.Close, colors.secondary, 16.dp) }
    }
}
