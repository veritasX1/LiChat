package io.github.veritasx1.lichat

import android.content.Context
import android.content.Intent
import android.media.MediaPlayer
import android.media.MediaRecorder
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import android.provider.OpenableColumns
import androidx.core.content.FileProvider
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.PLAIN
import io.github.veritasx1.lichat.core.Pictures
import org.json.JSONObject
import java.io.File

/** Attachments on the phone (card 9780f3a0): what is picked, recorded, played and handed to other apps. Plain bytes only
 *  in LiChat's own folders, never in shared storage – and gone with the next start (LiChatApplication, MainActivity). */
class Media(private val context: Context) {
    private var recorder: MediaRecorder? = null
    private var started = 0L
    private var player: MediaPlayer? = null
    /** Copies in between, all in one folder: what a killed process leaves there goes when the next one starts. */
    private fun plain(name: String) = File(File(Hub.folder(context), PLAIN).apply { mkdirs() }, name)
    private val recordFile get() = plain("aufnahme.m4a")

    /** A picked photo, video or file → prepared and sent. Photos without EXIF and smaller; [asFile]: unchanged as a file. */
    fun send(account: Account, cid: String, uri: Uri, asFile: Boolean, once: Boolean = false, secret: Boolean = false, caption: String = "",
             album: org.json.JSONObject? = null, defer: Boolean = false): org.json.JSONObject {
        val resolver = context.contentResolver
        val mime = resolver.getType(uri) ?: "application/octet-stream"
        val name = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) c.getString(0) else null
        } ?: "Datei"
        if (!mime.startsWith("image/")) return sendBig(account, cid, uri, name, mime, asFile)
        val bytes = resolver.openInputStream(uri)?.use { it.readBytes() } ?: throw LiChatException("Datei nicht lesbar")
        return send(account, cid, bytes, name, mime, asFile, once, secret, caption, album, defer)
    }

    /** Videos, recordings and files of any kind: through files, never as a whole in memory (52726d8e). */
    private fun sendBig(account: Account, cid: String, uri: Uri, name: String, mime: String, asFile: Boolean): org.json.JSONObject {
        val folder = plain("senden-${java.util.UUID.randomUUID()}").apply { mkdirs() }
        try {
            val plain = File(folder, "ein")
            val limit = io.github.veritasx1.lichat.core.ATTACHMENT_MAX.toLong()
            (context.contentResolver.openInputStream(uri) ?: throw LiChatException("Datei nicht lesbar")).use { input ->
                plain.outputStream().use { out ->
                    val piece = ByteArray(256 * 1024)
                    var had = 0L
                    while (true) {
                        val n = input.read(piece)
                        if (n < 0) break
                        had += n
                        if (had > limit) throw LiChatException("Anhang zu groß (höchstens 100 MB)")
                        out.write(piece, 0, n)
                    }
                }
            }
            val stem = name.substringBeforeLast('.')
            return when {
                mime.startsWith("video/") -> {
                    // Without the container's metadata (Michelle: an MP4 carries the place ©xyz and the recording time).
                    val clean = File(folder, "aus.mp4")
                    if (!clean(plain, clean)) throw LiChatException("Video lässt sich nicht ohne Ortsangaben verschicken")
                    if (asFile) account.sendFile(cid, clean, "$stem.mp4", "video/mp4", "datei")
                    else account.sendFile(cid, clean, "$stem.mp4", "video/mp4", "video", preview = Pictures.videoPreview(clean))
                }
                mime.startsWith("audio/") -> {
                    val clean = File(folder, "aus.m4a")
                    if (!clean(plain, clean)) throw LiChatException("Aufnahme lässt sich nicht ohne Metadaten verschicken")
                    if (asFile) account.sendFile(cid, clean, "$stem.m4a", "audio/mp4", "datei")
                    else account.sendAttachment(cid, clean.readBytes(), "$stem.m4a", "audio/mp4", "sprache")
                }
                else -> account.sendFile(cid, plain, name, mime, "datei")
            }
        } finally { folder.deleteRecursively() }
    }

    /** The same from bytes already read – a photo kept in the draft (f0-04) has no picker link any more after a restart. */
    fun send(account: Account, cid: String, bytes: ByteArray, name: String, mime: String, asFile: Boolean, once: Boolean = false,
             secret: Boolean = false, caption: String = "", album: org.json.JSONObject? = null, defer: Boolean = false): org.json.JSONObject {
        return when {
            mime == "image/gif" || io.github.veritasx1.lichat.core.Gif.isGif(bytes) -> {
                // A GIF stays a GIF – animated, looping (Michelle 999f37be): only comments, XMP and other extra blocks go.
                val gif = io.github.veritasx1.lichat.core.Gif.withoutMetadata(bytes)
                account.sendAttachment(cid, gif, name.substringBeforeLast('.') + ".gif", "image/gif", "bild", preview = Pictures.photo(gif).second, once = once, secret = secret, caption = caption,
                    album = album, defer = defer)
            }
            !asFile && mime.startsWith("image/") -> {
                val (jpeg, preview) = Pictures.photo(bytes, hoch = io.github.veritasx1.lichat.Settings.highQuality(context))
                account.sendAttachment(cid, jpeg, name.substringBeforeLast('.') + ".jpg", "image/jpeg", "bild", preview = preview, once = once, secret = secret, caption = caption,
                    album = album, defer = defer)
            }
            !asFile && mime.startsWith("video/") -> {
                // Without the container's metadata (Michelle: an MP4 carries the place ©xyz and the recording time).
                val clean = clean(bytes, "mp4") ?: throw LiChatException("Video lässt sich nicht ohne Ortsangaben verschicken")
                val temp = plain("vorschau-${java.util.UUID.randomUUID()}").apply { writeBytes(clean) }
                val preview = try { Pictures.videoPreview(temp) } finally { temp.delete() }
                account.sendAttachment(cid, clean, name.substringBeforeLast('.') + ".mp4", "video/mp4", "video", preview = preview)
            }
            !asFile && mime.startsWith("audio/") -> {
                val clean = clean(bytes, "m4a") ?: throw LiChatException("Aufnahme lässt sich nicht ohne Metadaten verschicken")
                account.sendAttachment(cid, clean, name.substringBeforeLast('.') + ".m4a", "audio/mp4", "sprache")
            }
            // Sent as a file the content stays as it is – but never its metadata (Michelle: an MP4 via „Datei“ kept its place).
            asFile && mime.startsWith("image/") && mime != "image/gif" && mime != "image/svg+xml" -> {
                // Full size, only without EXIF – and shown as a picture with its preview, like on the iPhone (Michelle).
                val full = Pictures.withoutMetadata(bytes)
                account.sendAttachment(cid, full, name.substringBeforeLast('.') + ".jpg", "image/jpeg", "bild", preview = Pictures.photo(full).second,
                    caption = caption, album = album, defer = defer)
            }
            asFile && mime.startsWith("video/") -> account.sendAttachment(cid,
                clean(bytes, "mp4") ?: throw LiChatException("Video lässt sich nicht ohne Ortsangaben verschicken"),
                name.substringBeforeLast('.') + ".mp4", "video/mp4", "datei")
            asFile && mime.startsWith("audio/") -> account.sendAttachment(cid,
                clean(bytes, "m4a") ?: throw LiChatException("Aufnahme lässt sich nicht ohne Metadaten verschicken"),
                name.substringBeforeLast('.') + ".m4a", "audio/mp4", "datei")
            else -> account.sendAttachment(cid, bytes, name, mime, "datei")
        }
    }

    /** Copies the audio and video tracks into a fresh MP4 – samples unchanged, nothing else: no place, no user data,
     *  no camera; only the rotation is kept so the video stands upright. Null when it cannot be read. */
    fun clean(bytes: ByteArray, suffix: String): ByteArray? {
        val id = java.util.UUID.randomUUID()
        val input = plain("ein-$id.$suffix")
        val output = plain("aus-$id.$suffix")
        return try { input.writeBytes(bytes); if (clean(input, output)) output.readBytes() else null } finally { input.delete(); output.delete() }
    }

    /** The same from file to file. */
    fun clean(input: File, output: File): Boolean {
        return try {
            val extractor = android.media.MediaExtractor().apply { setDataSource(input.absolutePath) }
            val muxer = android.media.MediaMuxer(output.absolutePath, android.media.MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            val tracks = mutableMapOf<Int, Int>()
            var buffer = 1 shl 20
            for (i in 0 until extractor.trackCount) {
                val format = extractor.getTrackFormat(i)
                val type = format.getString(android.media.MediaFormat.KEY_MIME) ?: continue
                if (!type.startsWith("video/") && !type.startsWith("audio/")) continue
                if (type.startsWith("video/") && format.containsKey(android.media.MediaFormat.KEY_ROTATION))
                    muxer.setOrientationHint(format.getInteger(android.media.MediaFormat.KEY_ROTATION))
                if (format.containsKey(android.media.MediaFormat.KEY_MAX_INPUT_SIZE))
                    buffer = maxOf(buffer, format.getInteger(android.media.MediaFormat.KEY_MAX_INPUT_SIZE))
                tracks[i] = muxer.addTrack(format)
            }
            if (tracks.isEmpty()) return false
            muxer.start()
            val data = java.nio.ByteBuffer.allocate(buffer)
            val info = android.media.MediaCodec.BufferInfo()
            for ((source, target) in tracks) {
                extractor.selectTrack(source)
                while (true) {
                    val size = extractor.readSampleData(data, 0)
                    if (size < 0) break
                    info.set(0, size, extractor.sampleTime, extractor.sampleFlags)
                    muxer.writeSampleData(target, data, info)
                    extractor.advance()
                }
                extractor.unselectTrack(source)
                extractor.seekTo(0, android.media.MediaExtractor.SEEK_TO_CLOSEST_SYNC)
            }
            muxer.stop(); muxer.release(); extractor.release()
            // MediaMuxer adds the phone's maker, model and Android version itself (Michelle) – those go too.
            io.github.veritasx1.lichat.core.Mp4.withoutMetadata(output)
            true
        } catch (e: Exception) {
            false
        }
    }

    fun startRecording(): Boolean = runCatching {
        val r = if (Build.VERSION.SDK_INT >= 31) MediaRecorder(context) else @Suppress("DEPRECATION") MediaRecorder()
        r.setAudioSource(MediaRecorder.AudioSource.MIC)
        r.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
        r.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
        r.setAudioSamplingRate(44_100)
        r.setAudioEncodingBitRate(64_000)
        r.setOutputFile(recordFile.absolutePath)
        r.prepare()
        r.start()
        recorder = r
        started = SystemClock.elapsedRealtime()
    }.isSuccess

    fun recordedSeconds() = ((SystemClock.elapsedRealtime() - started) / 1000).toInt()

    // The loudness while recording (1a682a79, like Signal): sampled every 100 ms, sent as ~50 bars – the receiver draws the
    // real wave of this message without fetching and decoding it first.
    private val levels = mutableListOf<Int>()
    fun sampleLevel() { recorder?.let { r -> runCatching { r.maxAmplitude }.getOrNull()?.let { levels.add(it) } } }

    /** A recording ended: (bytes, seconds, wave 0…31 × ~50) to send, or null when discarded or too short. */
    fun stopRecording(send: Boolean): Triple<ByteArray, Double, List<Int>>? {
        val r = recorder ?: return null
        recorder = null
        val seconds = (SystemClock.elapsedRealtime() - started) / 1000.0
        val ok = runCatching { r.stop() }.isSuccess
        r.release()
        val bars = wave(levels.toList())
        levels.clear()
        val file = recordFile
        return try { if (send && ok && seconds >= 0.5) Triple(file.readBytes(), seconds, bars) else null } finally { file.delete() }
    }

    companion object {
        const val WAVE_BARS = 50

        /** Raw levels (0…32767) → [WAVE_BARS] bars 0…31: the loudest of each slice, on a square-root scale like the ear. */
        fun wave(raw: List<Int>): List<Int> {
            if (raw.isEmpty()) return emptyList()
            val slices = (0 until WAVE_BARS).map { k ->
                val from = k * raw.size / WAVE_BARS
                val to = maxOf(from + 1, (k + 1) * raw.size / WAVE_BARS)
                raw.subList(minOf(from, raw.size - 1), minOf(to, raw.size)).maxOrNull() ?: 0
            }
            val top = slices.maxOrNull()?.coerceAtLeast(1) ?: 1
            return slices.map { (31 * Math.sqrt(it / top.toDouble())).toInt().coerceIn(1, 31) }
        }
    }

    /** Playback speed like Signal: 1× → 1,5× → 2× → 1× – kept for the next voice message too. */
    var speed = 1f
        private set
    fun cycleSpeed(): Float {
        speed = when (speed) { 1f -> 1.5f; 1.5f -> 2f; else -> 1f }
        player?.let { p -> runCatching { if (p.isPlaying) p.playbackParams = p.playbackParams.setSpeed(speed) } }
        return speed
    }

    fun play(bytes: ByteArray, done: () -> Unit) {
        stopPlaying()
        val file = File(File(context.cacheDir, "geoeffnet").apply { mkdirs() }, "wiedergabe.m4a").apply { writeBytes(bytes) }
        player = MediaPlayer().apply {
            setDataSource(file.absolutePath)
            setOnCompletionListener { stopPlaying(); done() }      // at the end back to the start (Messages)
            prepare()
            start()
            if (speed != 1f) runCatching { playbackParams = playbackParams.setSpeed(speed) }
        }
    }

    // Voice messages like Messages (Olaf 864041bf): pause keeps the place, play goes on from there, a swipe jumps.
    fun pause() = runCatching { player?.pause() }
    fun resume() = runCatching { player?.let { it.start(); if (speed != 1f) it.playbackParams = it.playbackParams.setSpeed(speed) } }
    val isPlaying: Boolean get() = runCatching { player?.isPlaying == true }.getOrDefault(false)
    /** (position, duration) in ms of what is loaded, or null. */
    fun progress(): Pair<Int, Int>? = runCatching { player?.let { it.currentPosition to it.duration } }.getOrNull()
    fun seek(fraction: Float) = runCatching { player?.let { it.seekTo((it.duration * fraction.coerceIn(0f, 1f)).toInt()) } }

    fun stopPlaying() {
        player?.run { runCatching { stop() }; release() }
        player = null
        File(File(context.cacheDir, "geoeffnet"), "wiedergabe.m4a").delete()
    }

    /** Where an opened file goes – only LiChat's cache. */
    fun fileFor(info: JSONObject): File = File(File(context.cacheDir, "geoeffnet").apply { mkdirs() },
        info.optString("name", "anhang").replace('/', '_').ifBlank { "anhang" })

    /** A video or a file opened in the app that can show it; the plain copy only in LiChat's cache. Null, or a problem. */
    fun view(bytes: ByteArray, info: JSONObject): String? {
        val file = fileFor(info)
        file.writeBytes(bytes)
        return viewFile(file, info)
    }

    /** Olaf 12.11.: an APK opens Android's installer (LiChat may hand it over: REQUEST_INSTALL_PACKAGES – Android asks once
     *  whether LiChat may install apps). */
    fun viewFile(file: File, info: JSONObject): String? {
        val apk = file.name.endsWith(".apk", ignoreCase = true)
        val mime = if (apk) "application/vnd.android.package-archive" else info.optString("mime", "application/octet-stream")
        val uri = FileProvider.getUriForFile(context, context.packageName + ".dateien", file)
        if (apk) {
            val install = Intent(Intent.ACTION_VIEW).setDataAndType(uri, mime)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
            return runCatching { context.startActivity(install); null }.getOrElse { "Die Installation ließ sich nicht starten" }
        }
        val intent = Intent(Intent.ACTION_VIEW).setDataAndType(uri, mime)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        return runCatching { context.startActivity(Intent.createChooser(intent, info.optString("name")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); null }
            .getOrElse { "Keine App zum Öffnen gefunden" }
    }
}
