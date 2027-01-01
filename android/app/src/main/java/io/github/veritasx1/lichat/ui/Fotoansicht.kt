/*
 * Copyright 2026, LiSoftware
 *
 * This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public
 * License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later
 * version.
 */
package io.github.veritasx1.lichat.ui

import android.content.ContentValues
import android.content.Intent
import android.graphics.BitmapFactory
import android.os.Build
import android.provider.MediaStore
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * One photo in the viewer: a chat photo by its attachment [info] (loaded when its page shows), or plain [bytes]
 * (a profile picture). [fest]: stays in LiChat. [von] and [zeit] go into the bar on top, like Messages.
 */
class Foto(val info: JSONObject? = null, val bytes: ByteArray? = null, val von: String = "", val zeit: Long = 0,
           val nachricht: JSONObject? = null, val worte: String = "", val klein: ImageBitmap? = null, val fest: Boolean = false) {
    val schluessel: String = info?.optString("id") ?: bytes.hashCode().toString()
}

/** The photos of a conversation for the viewer, oldest first – without one-time pictures (they keep their own sealed view)
 *  and without pixelated ones other than the tapped [geoeffnet] (a swipe must not uncover them). */
fun fotosAus(messages: List<JSONObject>, geoeffnet: String = "", name: (String) -> String): List<Foto> = messages.mapNotNull { m ->
    val info = m.optJSONObject("anhang") ?: return@mapNotNull null
    if (info.optString("art") != "bild" || info.optBoolean("einmal") || m.optBoolean("einmal")) return@mapNotNull null
    if (info.optBoolean("geheim") && info.optString("id") != geoeffnet) return@mapNotNull null
    Foto(info, von = name(m.optString("from")), zeit = m.optLong("at"), nachricht = m, worte = info.optString("beschreibung"))
}.sortedBy { it.zeit }

/** Kept for the profile picture: one photo, no share bar. */
@Composable
fun PhotoViewer(bytes: ByteArray, onClose: () -> Unit) =
    Fotoansicht(listOf(Foto(bytes = bytes)), 0, laden = null, aktionen = false, onClose = onClose)

private const val GROESSTER_ZOOM = 5f
private const val DOPPELTIPP_ZOOM = 2.5f

/**
 * Card 8abf9eea (Olaf 18.12.: „Fotos im Vollbild nicht zoombar“), after the photo view of iOS Messages:
 * pinch and double tap zoom, a zoomed photo pans; a tap shows or hides the bars (it no longer closes); a swipe down
 * closes, left/right goes through the conversation's photos; on top sender and time, below Teilen, Weiterleiten, Antworten
 * and Sichern (c9aeff7c). What the sender protected is neither shared nor passed on, as in the message menu.
 * Saving only on that tap (Signal: nothing into the gallery without consent); one-time pictures never come here.
 */
@Composable
fun Fotoansicht(fotos: List<Foto>, start: Int, laden: ((JSONObject) -> ByteArray)?, aktionen: Boolean = true,
                antworten: ((JSONObject) -> Unit)? = null, weiterleiten: ((JSONObject) -> Unit)? = null, darfWeiter: (JSONObject) -> Boolean = { true },
                onClose: () -> Unit) {
    val colors = palette()
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val seiten = rememberPagerState(initialPage = start.coerceIn(0, max(0, fotos.size - 1))) { fotos.size }
    var leisten by remember { mutableStateOf(true) }
    var gezoomt by remember { mutableStateOf(false) }
    // Swipe down: the photo follows the finger, the background fades; let go far enough and it closes
    val runter = remember { Animatable(0f) }
    var hinweis by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(hinweis) { if (hinweis != null) { kotlinx.coroutines.delay(1600); hinweis = null } }
    LaunchedEffect(seiten.currentPage) { gezoomt = false }

    BoxWithConstraints(Modifier.wholeScreen("Fotoansicht")) {
        val hoehe = constraints.maxHeight.toFloat().coerceAtLeast(1f)
        val anteil = (abs(runter.value) / (hoehe * 0.45f)).coerceIn(0f, 1f)
        // Like Messages: white (dark: black) with the bars, black without
        val grund = if (leisten) colors.background else Color.Black
        Box(Modifier.fillMaxSize().graphicsLayer { alpha = 1f - anteil }.background(grund))
        HorizontalPager(seiten, Modifier.fillMaxSize(), userScrollEnabled = !gezoomt && runter.value == 0f, beyondViewportPageCount = 1,
            key = { fotos[it].schluessel }) { seite ->
            ZoomBild(
                foto = fotos[seite], laden = laden, aktiv = seite == seiten.currentPage,
                runter = runter.value,
                zoomGeaendert = { if (seite == seiten.currentPage) gezoomt = it },
                tipp = { leisten = !leisten },
                ziehen = { dy -> scope.launch { runter.snapTo(runter.value + dy) } },
                loslassen = { tempo ->
                    scope.launch {
                        if (abs(runter.value) > hoehe * 0.15f || abs(tempo) > 1500f) {
                            runter.animateTo(if (runter.value >= 0) hoehe else -hoehe, tween(180)); onClose()
                        } else runter.animateTo(0f, spring(dampingRatio = Spring.DampingRatioMediumBouncy))
                    }
                },
            )
        }
        val foto = fotos.getOrNull(seiten.currentPage)
        AnimatedVisibility(leisten && runter.value == 0f, enter = fadeIn(), exit = fadeOut(), modifier = Modifier.align(Alignment.TopCenter)) {
            Box(Modifier.fillMaxWidth().background(colors.background.copy(alpha = 0.92f)).windowInsetsPadding(WindowInsets.statusBars).height(barHeight(52.dp))) {
                Box(Modifier.align(Alignment.CenterStart).padding(start = 8.dp).size(44.dp).clip(CircleShape)
                    .clickable(role = Role.Button, onClick = onClose).semantics { contentDescription = "Schließen" }, contentAlignment = Alignment.Center) {
                    GlyphIcon(Glyph.Back, colors.accent, 22.dp)
                }
                if (foto != null && (foto.von.isNotEmpty() || foto.zeit > 0)) Column(Modifier.align(Alignment.Center), horizontalAlignment = Alignment.CenterHorizontally) {
                    if (foto.von.isNotEmpty()) androidx.compose.foundation.text.BasicText(foto.von, style = style(15f, 600, colors.label), maxLines = 1)
                    if (foto.zeit > 0) androidx.compose.foundation.text.BasicText(wann(foto.zeit), style = style(12f, 400, colors.secondary), maxLines = 1)
                }
                if (fotos.size > 1) androidx.compose.foundation.text.BasicText("${seiten.currentPage + 1} von ${fotos.size}",
                    style = style(13f, 400, colors.secondary), modifier = Modifier.align(Alignment.CenterEnd).padding(end = 16.dp))
            }
        }
        if (aktionen && foto?.info != null && laden != null) AnimatedVisibility(leisten && runter.value == 0f, enter = fadeIn(), exit = fadeOut(),
            modifier = Modifier.align(Alignment.BottomCenter)) { androidx.compose.foundation.layout.Column(Modifier.fillMaxWidth().background(colors.background.copy(alpha = 0.92f)).windowInsetsPadding(WindowInsets.navigationBars)) {
            if (foto.worte.isNotEmpty()) androidx.compose.foundation.text.BasicText(foto.worte, style = style(15f, 400, colors.label), maxLines = 6, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
                modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 10.dp))
            Row(Modifier.fillMaxWidth().height(50.dp)
                .padding(horizontal = 12.dp), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                val nachricht = foto.nachricht
                val weiter = !foto.fest && (nachricht == null || darfWeiter(nachricht))
                if (weiter) Knopf(Glyph.Share, "Teilen", colors.accent) {
                    scope.launch {
                        val fehler = runCatching { withContext(Dispatchers.IO) { teilen(context, foto.info, laden) } }.exceptionOrNull()
                        if (fehler != null) hinweis = "Teilen nicht möglich"
                    }
                }
                if (weiter && nachricht != null && weiterleiten != null) Knopf(Glyph.Forward, "Weiterleiten", colors.accent) { weiterleiten(nachricht) }
                if (nachricht != null && antworten != null) Knopf(Glyph.Reply, "Antworten", colors.accent) { antworten(nachricht) }
                if (weiter) Knopf(Glyph.Save, "In Fotos sichern", colors.accent) {
                    scope.launch {
                        hinweis = if (runCatching { withContext(Dispatchers.IO) { sichern(context, foto.info, laden(foto.info)) } }.isSuccess)
                            "In Fotos gesichert" else "Sichern nicht möglich"
                    }
                }
            } }
        }
        hinweis?.let {
            Box(Modifier.align(Alignment.Center).clip(androidx.compose.foundation.shape.RoundedCornerShape(14.dp)).background(Color(0xCC1C1C1E))
                .padding(horizontal = 18.dp, vertical = 12.dp)) {
                androidx.compose.foundation.text.BasicText(it, style = style(15f, 600, Color.White))
            }
        }
    }
}

@Composable
private fun Knopf(glyph: Glyph, beschreibung: String, farbe: Color, onClick: () -> Unit) {
    Box(Modifier.size(44.dp).clip(CircleShape).clickable(role = Role.Button, onClick = onClick).semantics { contentDescription = beschreibung },
        contentAlignment = Alignment.Center) { GlyphIcon(glyph, farbe, 24.dp) }
}

/** „Heute 14:32“, „Gestern 09:10“, otherwise „12. Dez. 2026, 14:32“ – like the bar in Messages. */
private fun wann(sekunden: Long): String {
    val dann = Calendar.getInstance().apply { timeInMillis = sekunden * 1000 }
    val heute = Calendar.getInstance()
    fun gleicherTag(a: Calendar, b: Calendar) = a.get(Calendar.YEAR) == b.get(Calendar.YEAR) && a.get(Calendar.DAY_OF_YEAR) == b.get(Calendar.DAY_OF_YEAR)
    val uhr = SimpleDateFormat("HH:mm", Locale.GERMANY).format(Date(sekunden * 1000))
    val gestern = (heute.clone() as Calendar).apply { add(Calendar.DAY_OF_YEAR, -1) }
    return when {
        gleicherTag(dann, heute) -> "Heute $uhr"
        gleicherTag(dann, gestern) -> "Gestern $uhr"
        else -> SimpleDateFormat("d. MMM yyyy, HH:mm", Locale.GERMANY).format(Date(sekunden * 1000))
    }
}

/**
 * One page: the preview at once, the photo itself once loaded (up to 4096 px, enough to zoom in on a camera picture).
 * Gestures: two fingers zoom about their middle, a double tap zooms to 2.5× at the finger (or back), a zoomed photo
 * pans – at its edge a sideways swipe goes on to the pager; unzoomed, a mostly downward drag is the close swipe.
 */
@Composable
private fun ZoomBild(foto: Foto, laden: ((JSONObject) -> ByteArray)?, aktiv: Boolean, runter: Float, zoomGeaendert: (Boolean) -> Unit,
                     tipp: () -> Unit, ziehen: (Float) -> Unit, loslassen: (Float) -> Unit) {
    val vorschau = remember(foto.schluessel) {
        foto.klein ?: foto.info?.optString("vorschau")?.takeIf { it.isNotEmpty() }?.let { runCatching { java.util.Base64.getDecoder().decode(it) }.getOrNull() }
            ?.let { io.github.veritasx1.lichat.core.Pictures.small(it, 640)?.asImageBitmap() }
    }
    var fehler by remember(foto.schluessel) { mutableStateOf(false) }
    val bild by produceState<ImageBitmap?>(null, foto.schluessel) {
        value = withContext(Dispatchers.IO) {
            runCatching { (foto.bytes ?: foto.info?.let { i -> laden?.invoke(i) })?.let { FullImages.decode(it, 4096) } }.getOrNull()
        }
        fehler = value == null
    }
    val zoom = remember { Animatable(1f) }
    var verschoben by remember { mutableStateOf(Offset.Zero) }
    var groesse by remember { mutableStateOf(IntSize.Zero) }
    val scope = rememberCoroutineScope()
    val schwelle = with(LocalDensity.current) { 8.dp.toPx() }
    LaunchedEffect(aktiv) { if (!aktiv) { zoom.snapTo(1f); verschoben = Offset.Zero } }
    LaunchedEffect(zoom.value) { zoomGeaendert(zoom.value > 1.01f) }
    val gezeigt = bild ?: vorschau

    // The picture's drawn size inside the page (ContentScale.Fit), to keep a zoomed picture from leaving the screen
    fun grenze(z: Float): Offset {
        val b = gezeigt ?: return Offset.Zero
        if (groesse.width == 0 || groesse.height == 0) return Offset.Zero
        val passt = min(groesse.width / b.width.toFloat(), groesse.height / b.height.toFloat())
        val w = b.width * passt * z; val h = b.height * passt * z
        return Offset(max(0f, (w - groesse.width) / 2f), max(0f, (h - groesse.height) / 2f))
    }
    fun begrenzt(o: Offset, z: Float) = grenze(z).let { g -> Offset(o.x.coerceIn(-g.x, g.x), o.y.coerceIn(-g.y, g.y)) }

    Box(
        Modifier.fillMaxSize()
            .onSizeChanged { groesse = it }
            .pointerInput(foto.schluessel) {
                detectTapGestures(
                    onTap = { tipp() },
                    onDoubleTap = { stelle ->
                        scope.launch {
                            if (zoom.value > 1.01f) { zoom.animateTo(1f, tween(250)); verschoben = Offset.Zero }
                            else {
                                // the tapped spot stays under the finger
                                val mitte = Offset(groesse.width / 2f, groesse.height / 2f)
                                val ziel = begrenzt((mitte - stelle) * (DOPPELTIPP_ZOOM - 1f), DOPPELTIPP_ZOOM)
                                val von = verschoben
                                launch { zoom.animateTo(DOPPELTIPP_ZOOM, tween(250)) }
                                val weg = Animatable(0f)
                                weg.animateTo(1f, tween(250)) { verschoben = von + (ziel - von) * value }
                            }
                        }
                    },
                )
            }
            .pointerInput(foto.schluessel) {
                awaitEachGesture {
                    awaitFirstDown(requireUnconsumed = false)
                    var art = 0 // 0 undecided, 1 zoom/pan, 2 close swipe, 3 left to the pager
                    var summe = Offset.Zero
                    var tempo = 0f
                    var zeit = 0L
                    do {
                        val ereignis = awaitPointerEvent()
                        val finger = ereignis.changes.count { it.pressed }
                        if (ereignis.changes.none { it.positionChanged() }) continue
                        val pan = ereignis.calculatePan()
                        if (art == 0) {
                            summe += pan
                            when {
                                finger >= 2 -> art = 1
                                zoom.value > 1.01f -> art = 1
                                summe.getDistance() > schwelle -> art = if (abs(summe.y) > abs(summe.x) * 1.2f) 2 else 3
                            }
                        }
                        when (art) {
                            1 -> {
                                val faktor = if (finger >= 2) ereignis.calculateZoom() else 1f
                                val neuZoom = (zoom.value * faktor).coerceIn(1f, GROESSTER_ZOOM)
                                val mitte = Offset(groesse.width / 2f, groesse.height / 2f)
                                val punkt = if (finger >= 2) ereignis.calculateCentroid() - mitte else Offset.Zero
                                // zoom about the fingers' middle, then follow the pan
                                val roh = (verschoben - punkt) * (neuZoom / zoom.value) + punkt + pan
                                val neu = begrenzt(roh, neuZoom)
                                val amRand = finger < 2 && neuZoom <= zoom.value && abs(pan.x) > abs(pan.y) && neu.x == verschoben.x
                                scope.launch { zoom.snapTo(neuZoom) }
                                verschoben = neu
                                if (neuZoom <= 1.01f) verschoben = Offset.Zero
                                // at the edge a sideways swipe is the pager's (Messages goes on to the next photo)
                                if (!amRand) ereignis.changes.forEach { it.consume() }
                            }
                            2 -> {
                                ziehen(pan.y)
                                val jetzt = ereignis.changes.first().uptimeMillis
                                if (zeit > 0 && jetzt > zeit) tempo = pan.y / (jetzt - zeit) * 1000f
                                zeit = jetzt
                                ereignis.changes.forEach { it.consume() }
                            }
                        }
                    } while (ereignis.changes.any { it.pressed })
                    if (art == 2) loslassen(tempo)
                    if (art == 1 && zoom.value < 1.01f) scope.launch { zoom.animateTo(1f); verschoben = Offset.Zero }
                }
            },
        contentAlignment = Alignment.Center,
    ) {
        if (gezeigt != null) Image(gezeigt, contentDescription = if (foto.worte.isEmpty()) "Foto" else "Foto: ${foto.worte}", contentScale = ContentScale.Fit,
            modifier = Modifier.fillMaxSize().graphicsLayer {
                scaleX = zoom.value; scaleY = zoom.value
                translationX = verschoben.x; translationY = verschoben.y + runter
                val klein = 1f - (abs(runter) / (size.height.coerceAtLeast(1f) * 2f)).coerceIn(0f, 0.25f)
                scaleX *= klein; scaleY *= klein
            })
        if (bild == null && (foto.info != null || fehler)) androidx.compose.foundation.text.BasicText(if (fehler) "Foto ließ sich nicht laden" else "Lädt …", style = style(13f, 400, Color.White),
            modifier = Modifier.align(Alignment.BottomCenter).padding(bottom = 96.dp).clip(CircleShape).background(Color(0x99000000))
                .padding(horizontal = 12.dp, vertical = 6.dp))
    }
}

/** Teilen: the photo as a file from LiChat's cache, handed over once (like „Teilen“ in a chat's menu). */
private fun teilen(context: android.content.Context, info: JSONObject, laden: (JSONObject) -> ByteArray) {
    val datei = io.github.veritasx1.lichat.Klartext.file(context, info, dateiname(info))
    datei.writeBytes(laden(info))
    val uri = androidx.core.content.FileProvider.getUriForFile(context, "${context.packageName}.dateien", datei)
    val intent = Intent(Intent.ACTION_SEND).setType(info.optString("mime", "image/jpeg")).putExtra(Intent.EXTRA_STREAM, uri)
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    context.startActivity(Intent.createChooser(intent, null).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
}

/** Sichern: into Pictures/LiChat, only on this tap. The photo was sent without its metadata (EXIF), it stays so. */
private fun sichern(context: android.content.Context, info: JSONObject, bytes: ByteArray) {
    check(Build.VERSION.SDK_INT >= 29) { "Sichern ab Android 10" }   // older ones would need a storage permission
    val werte = ContentValues().apply {
        put(MediaStore.Images.Media.DISPLAY_NAME, gesichert(info))
        put(MediaStore.Images.Media.MIME_TYPE, info.optString("mime", "image/jpeg"))
        put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/LiChat")
        put(MediaStore.Images.Media.IS_PENDING, 1)
    }
    val aufloeser = context.contentResolver
    val uri = aufloeser.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, werte) ?: error("kein Eintrag")
    runCatching {
        aufloeser.openOutputStream(uri)?.use { it.write(bytes) } ?: error("nicht beschreibbar")
        aufloeser.update(uri, ContentValues().apply { put(MediaStore.Images.Media.IS_PENDING, 0) }, null, null)
    }.onFailure { aufloeser.delete(uri, null, null); throw it }
}

/** 930e680d: every photo is called „Foto.jpg“ now, so a saved one gets a number of its own – by chance, no time in it. */
internal fun gesichert(info: JSONObject): String = "LiChat-Foto-${java.security.SecureRandom().nextInt(90_000_000) + 10_000_000}." + dateiname(info).substringAfterLast('.')

private fun dateiname(info: JSONObject): String {
    val name = info.optString("name").replace('/', '_').trim()
    return if (name.isNotEmpty() && name.contains('.')) name else "Foto.jpg"
}
