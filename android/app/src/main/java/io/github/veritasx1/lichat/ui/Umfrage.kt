package io.github.veritasx1.lichat.ui

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.snapshots.SnapshotStateList
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusDirection
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Umfrage
import li.material.liBlattFlaeche
import org.json.JSONObject

/** Polls (f076): what a poll in the conversation can do. [onVote] null: only shown (its menu is open, I am not in the group any more). */
class PollActions(val me: String = "", val name: (String) -> String = { it }, val result: (JSONObject) -> Map<String, List<Int>> = { Umfrage.result(it) },
                  val onVote: ((List<Int>) -> Unit)? = null, val onOpen: (() -> Unit)? = null,
                  /** Once a try did not get through (41729119). */ val untold: (JSONObject) -> String? = { null })

private fun votes(count: Int) = when (count) { 0 -> "Noch keine Stimme"; 1 -> "1 Person hat abgestimmt"; else -> "$count Personen haben abgestimmt" }

/** The question, the answers with their share, how many took part. A tap on an answer chooses it, another takes it back. */
@Composable
fun PollBubble(m: JSONObject, poll: JSONObject, mine: Boolean, actions: PollActions, modifier: Modifier = Modifier) {
    val colors = palette()
    val text = if (mine) colors.onMine else colors.label
    val quiet = colors.quiet(mine, 0.75f)
    val answers = remember(poll.toString()) { Umfrage.answers(poll) }
    val result = actions.result(m)
    val own = result[actions.me] ?: emptyList()
    val several = poll.optBoolean("mehrfach")
    val ended = Umfrage.ended(m)
    val open = if (ended) null else actions.onVote
    val most = answers.indices.maxOf { k -> result.values.count { k in it } }
    Column(modifier.width(272.dp).clip(RoundedCornerShape(18.dp)).background(if (mine) colors.mine else colors.theirs).padding(top = 10.dp)) {
        BasicText(if (ended) "Umfrage beendet" else if (several) "Umfrage, mehrere Antworten möglich" else "Umfrage", style = style(12f, 600, quiet),
            modifier = Modifier.padding(horizontal = 12.dp))
        BasicText(poll.optString("frage"), style = style(17f, 600, text), modifier = Modifier.padding(start = 12.dp, end = 12.dp, top = 2.dp, bottom = 4.dp))
        answers.forEachIndexed { k, answer ->
            val count = result.values.count { k in it }
            val chosen = k in own
            val share by animateFloatAsState(if (result.isEmpty()) 0f else count / result.size.toFloat(), label = "Anteil")
            Row(Modifier.fillMaxWidth().tapOrMenu(enabled = open != null) {
                open?.invoke(if (chosen) own - k else if (several) (own + k).sorted() else listOf(k))
            }.clearAndSetSemantics {
                contentDescription = "$answer, " + (if (count == 1) "1 Stimme" else "$count Stimmen")
                selected = chosen
                role = if (several) Role.Checkbox else Role.RadioButton
                if (open != null) onClick(if (chosen) "Stimme zurücknehmen" else "Abstimmen") { open(if (chosen) own - k else if (several) (own + k).sorted() else listOf(k)); true }
            }.padding(horizontal = 12.dp, vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                // square: more than one can be chosen
                val mark = if (several) RoundedCornerShape(6.dp) else CircleShape
                if (!ended || chosen) Box(Modifier.size(22.dp).clip(mark).then(if (chosen) Modifier.background(text) else Modifier.border(1.5.dp, quiet, mark)),
                    contentAlignment = Alignment.Center) { if (chosen) GlyphIcon(Glyph.Check, if (mine) colors.mine else colors.theirs, 14.dp) }
                else Spacer(Modifier.width(22.dp))
                Column(Modifier.weight(1f).padding(start = 10.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        BasicText(answer, style = style(16f, if (ended && count == most && most > 0) 600 else 400, text), modifier = Modifier.weight(1f))
                        if (count > 0) BasicText("$count", style = style(14f, 600, text), modifier = Modifier.padding(start = 8.dp))
                    }
                    Box(Modifier.fillMaxWidth().padding(top = 5.dp).height(5.dp).clip(CircleShape).background(colors.patch(mine, 0.14f))) {
                        Box(Modifier.fillMaxWidth(share.coerceIn(0f, 1f)).fillMaxHeight().clip(CircleShape).background(if (mine) text else colors.accent))
                    }
                }
            }
        }
        val canOpen = result.isNotEmpty() && actions.onOpen != null
        BasicText(votes(result.size) + if (canOpen) "  ›" else "", style = style(13f, if (canOpen) 600 else 400, if (canOpen) text else quiet),
            modifier = Modifier.fillMaxWidth().tapOrMenu(enabled = canOpen) { actions.onOpen?.invoke() }.padding(start = 12.dp, end = 12.dp, top = 8.dp, bottom = 11.dp)
                .semantics { contentDescription = votes(result.size) + if (canOpen) ", anzeigen, wer was gewählt hat" else "" })
        actions.untold(m)?.let { BasicText(it, style = style(13f, 400, quiet), modifier = Modifier.padding(start = 12.dp, end = 12.dp, bottom = 11.dp)) }
    }
}

@Composable
private fun PollPage(title: String, left: Pair<String, () -> Unit>?, right: Triple<String, Boolean, () -> Unit>, content: @Composable ColumnScope.() -> Unit) {
    val colors = palette()
    Column(Modifier.liBlattFlaeche().fillMaxSize().background(colors.grouped).clickable(enabled = false) {}.windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime))) {
        BarBox {
            left?.let { Box(Modifier.align(Alignment.CenterStart).padding(start = 8.dp)) { TextButton(it.first, colors.accent, onClick = it.second) } }
            BasicText(title, style = style(17f, 600, colors.label), modifier = Modifier.align(Alignment.Center).semantics { heading() })
            Box(Modifier.align(Alignment.CenterEnd).padding(end = 8.dp)) { TextButton(right.first, if (right.second) colors.accent else colors.tertiary, 600, enabled = right.second, onClick = right.third) }
        }
        Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 8.dp), content = content)
    }
}

/** Who chose what. */
@Composable
fun PollSheet(m: JSONObject, actions: PollActions, people: Int, onClose: () -> Unit) {
    val colors = palette()
    val poll = Umfrage.of(m)
    LaunchedEffect(poll == null) { if (poll == null) onClose() }          // called back meanwhile
    if (poll == null) return
    androidx.activity.compose.BackHandler(onBack = onClose)
    val result = actions.result(m)
    PollPage("Ergebnis", null, Triple("Fertig", true, onClose)) {
        BasicText(poll.optString("frage"), style = style(20f, 600, colors.label))
        BasicText("${result.size} von $people haben abgestimmt" + if (Umfrage.ended(m)) ", beendet" else "", style = style(15f, 400, colors.secondary), modifier = Modifier.padding(top = 4.dp, bottom = 14.dp))
        Umfrage.answers(poll).forEachIndexed { k, answer ->
            val who = result.filter { k in it.value }.keys
            Column(Modifier.fillMaxWidth().padding(bottom = 10.dp).clip(RoundedCornerShape(10.dp)).background(colors.cell).padding(14.dp).semantics(mergeDescendants = true) {}) {
                Row {
                    BasicText(answer, style = style(17f, 600, colors.label), modifier = Modifier.weight(1f))
                    BasicText("${who.size}", style = style(17f, 400, colors.secondary), modifier = Modifier.padding(start = 10.dp))
                }
                if (who.isNotEmpty()) BasicText(who.joinToString(", ") { if (it == actions.me) "Du" else actions.name(it) }, style = style(15f, 400, colors.secondary), modifier = Modifier.padding(top = 3.dp))
            }
        }
    }
}

private val answersSaver = listSaver<SnapshotStateList<String>, String>(save = { it.toList() }, restore = { it.toMutableStateList() })

/** A new poll: a question, answers (another empty line appears by itself), one or several. */
@Composable
fun PollCreator(onCancel: () -> Unit, onSend: (question: String, answers: List<String>, several: Boolean) -> Unit) {
    val colors = palette()
    var question by rememberSaveable { mutableStateOf("") }
    val answers = rememberSaveable(saver = answersSaver) { mutableStateListOf("", "") }
    var several by rememberSaveable { mutableStateOf(false) }
    androidx.activity.compose.BackHandler(onBack = onCancel)
    val focus = LocalFocusManager.current
    val first = remember { FocusRequester() }
    LaunchedEffect(Unit) { runCatching { first.requestFocus() } }
    val filled = answers.map { it.trim() }.filter { it.isNotEmpty() }
    val twice = Umfrage.alike(filled)
    val ready = question.isNotBlank() && filled.size >= 2 && !twice

    @Composable
    fun field(value: String, hint: String, last: Boolean, modifier: Modifier = Modifier, set: (String) -> Unit) = BasicTextField(value, set, singleLine = true,
        textStyle = style(17f, 400, colors.label), cursorBrush = SolidColor(colors.accent),
        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = if (last) ImeAction.Done else ImeAction.Next),
        keyboardActions = KeyboardActions(onNext = { focus.moveFocus(FocusDirection.Down) }, onDone = { focus.clearFocus() }),
        modifier = modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 13.dp).semantics { contentDescription = hint },
        decorationBox = { inner -> Box { if (value.isEmpty()) BasicText(hint, style = style(17f, 400, colors.placeholder), maxLines = 1, overflow = TextOverflow.Ellipsis); inner() } })

    PollPage("Umfrage", "Abbrechen" to onCancel, Triple("Senden", ready, { if (ready) onSend(question, filled, several) })) {
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(colors.cell)) {
            field(question, "Frage", false, Modifier.focusRequester(first)) { question = Umfrage.typed(it, Umfrage.QUESTION_MAX) }
        }
        Spacer(Modifier.height(20.dp))
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(colors.cell)) {
            answers.forEachIndexed { k, answer ->
                if (k > 0) Box(Modifier.padding(start = 14.dp).fillMaxWidth().height(0.5.dp).background(colors.separator))
                field(answer, "Antwort ${k + 1}", k == Umfrage.ANSWERS_MAX - 1) { typed ->
                    answers[k] = Umfrage.typed(typed, Umfrage.ANSWER_MAX)
                    while (answers.size > 2 && answers.last().isEmpty() && answers[answers.size - 2].isEmpty()) answers.removeAt(answers.lastIndex)
                    if (answers.last().isNotEmpty() && answers.size < Umfrage.ANSWERS_MAX) answers.add("")
                }
            }
        }
        if (twice) BasicText("Zwei Antworten sind gleich.", style = style(13f, 400, colors.red), modifier = Modifier.padding(start = 14.dp, top = 6.dp).saidAtOnce())
        Spacer(Modifier.height(20.dp))
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(colors.cell)) { SwitchRow("Mehrere Antworten möglich", several) { several = it } }
        BasicText("Alle in diesem Gespräch sehen, wer was gewählt hat.", style = style(13f, 400, colors.secondary), modifier = Modifier.padding(start = 14.dp, end = 14.dp, top = 6.dp, bottom = 16.dp))
    }
}
