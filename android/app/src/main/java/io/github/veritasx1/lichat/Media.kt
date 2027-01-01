package io.github.veritasx1.lichat

import android.content.Context
import android.content.Intent
import android.media.MediaPlayer
import android.net.Uri
import android.provider.OpenableColumns
import androidx.core.content.FileProvider
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.NotClean
import io.github.veritasx1.lichat.core.PLAIN
import io.github.veritasx1.lichat.core.Pictures
import io.github.veritasx1.lichat.core.Tonspur
import org.json.JSONObject
import java.io.File

/** Attachments on the phone (card 9780f3a0): what is picked, recorded, played and handed to other apps. Plain bytes only
 *  in LiChat's own folders, never in shared storage – and gone with the next start (LiChatApplication, MainActivity). */
class Media(private val context: Context) {
    /** What a file really is, by its first bytes; null: not to be read. Not on the main thread, it may lie in a cloud. */
    fun typeOf(uri: Uri): String? = runCatching { kindOf(uri) }.getOrNull()
    /** The same; what is not to be read throws, with the reason ([send] says it). */
    internal fun kindOf(uri: Uri): String = context.opened(uri).use { from ->
        val b = ByteArray(io.github.veritasx1.lichat.core.Anhangart.HEAD); var n = 0
        while (n < b.size) { val more = from.read(b, n, b.size - n); if (more < 0) break; n += more }
        io.github.veritasx1.lichat.core.Anhangart.really(context.contentResolver.getType(uri), b.copyOf(n)) }

    private var player: MediaPlayer? = null
    /** Copies in between, all in one folder: what a killed process leaves there goes when the next one starts. */
    private fun plain(name: String) = File(File(Hub.folder(context), PLAIN).apply { mkdirs() }, name)

    /** A picked photo, video or file → prepared and sent. Photos without EXIF and smaller; [asFile]: unchanged as a file.
     *  What cannot be cleaned throws [NotClean]; [anyway]: the person wants it to go as it is. */
    fun send(account: Account, cid: String, uri: Uri, asFile: Boolean, once: Boolean = false, secret: Boolean = false, caption: String = "",
             album: org.json.JSONObject? = null, defer: Boolean = false, anyway: Boolean = false, words: String = "", made: () -> Unit = {}): org.json.JSONObject {
        val resolver = context.contentResolver
        val mime = kindOf(uri)
        val name = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) c.getString(0) else null
        } ?: "Datei"
        if (!mime.startsWith("image/")) return sendBig(account, cid, uri, name, mime, asFile, anyway, caption, made)
        val bytes = context.bytesOf(uri)
        return send(account, cid, bytes, name, mime, asFile, once, secret, caption, album, defer, anyway, words)
    }

    /** What waits above the input: its name, size and, for a video, how it looks. null: not to be read. */
    fun waiting(uri: Uri, asFile: Boolean): io.github.veritasx1.lichat.ui.Waiting? = runCatching {
        val resolver = context.contentResolver
        val mime = typeOf(uri) ?: return null
        var name = "Datei"; var size = 0L
        resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c -> if (c.moveToFirst()) {
            c.getColumnIndex(OpenableColumns.DISPLAY_NAME).takeIf { it >= 0 }?.let { name = c.getString(it) ?: name }
            c.getColumnIndex(OpenableColumns.SIZE).takeIf { it >= 0 && !c.isNull(it) }?.let { size = c.getLong(it) }
        } }
        val thumb = if (mime.startsWith("video/") && android.os.Build.VERSION.SDK_INT >= 29) runCatching { resolver.loadThumbnail(uri, android.util.Size(240, 240), null) }.getOrNull() else null
        io.github.veritasx1.lichat.ui.Waiting(uri, name, mime, asFile, size, thumb)
    }.getOrNull()

    /** Videos, recordings and files of any kind: through files, never as a whole in memory (52726d8e, a7f06566: up to what my server takes).
     *  The unencrypted copies are gone before it goes up – that may take an hour. */
    private fun sendBig(account: Account, cid: String, uri: Uri, name: String, mime: String, asFile: Boolean, anyway: Boolean, caption: String, made: () -> Unit): org.json.JSONObject {
        val resolver = context.contentResolver
        val folder = plain("senden-${java.util.UUID.randomUUID()}").apply { mkdirs() }
        val cleaned = mime.startsWith("video/") || mime.startsWith("audio/")          // is copied once more, without its metadata
        val size = resolver.query(uri, arrayOf(OpenableColumns.SIZE), null, null, null)?.use { c -> if (c.moveToFirst() && !c.isNull(0)) c.getLong(0) else null } ?: 0L
        val seen = { share: Float -> if (size > io.github.veritasx1.lichat.core.LARGE) { account.large.preparing[cid] = share; account.onChange() } }
        val message = try {
            account.large.check(size, 2)
            seen(0f)
            val plain = File(folder, "ein")
            val limit = if (size > io.github.veritasx1.lichat.core.LARGE) account.large.limits().first - 28 else null
            context.opened(uri).use { input ->
                plain.outputStream().use { out ->
                    val piece = ByteArray(256 * 1024)
                    var had = 0L; var told = 0f; var most = limit
                    while (true) {
                        val n = input.read(piece)
                        if (n < 0) break
                        had += n
                        if (most == null && had > io.github.veritasx1.lichat.core.LARGE) most = account.large.limits().first - 28          // its size was not said, or wrong
                        if (most != null && had > most) account.large.check(had)
                        out.write(piece, 0, n)
                        if (size > 0 && had.toFloat() / size - told >= 0.02f) { told = had.toFloat() / size; seen(told * if (cleaned) 0.3f else 0.6f) }
                    }
                }
            }
            val stem = name.substringBeforeLast('.')
            when {
                mime.startsWith("video/") -> {
                    // Without the container's metadata (Michelle: an MP4 carries the place ©xyz and the recording time).
                    val clean = File(folder, "aus.mp4")
                    if (!account.large.growing(cid, clean, plain.length(), 0.3f, 0.6f) { clean(plain, clean, anyway) }) { if (!anyway) throw NotClean(FILM); account.sendFile(cid, plain, name, mime, "datei", caption = caption, defer = true) }
                    else if (plain.delete() && asFile) account.sendFile(cid, clean, "$stem.mp4", "video/mp4", "datei", caption = caption, defer = true)
                    else account.sendFile(cid, clean, "$stem.mp4", "video/mp4", "video", preview = Pictures.videoPreview(clean), caption = caption, defer = true)
                }
                mime.startsWith("audio/") -> {
                    val clean = File(folder, "aus")
                    var sound: Tonspur.Made? = null
                    if (!account.large.growing(cid, clean, plain.length(), 0.3f, 0.6f) { sound = sound(plain, clean); sound != null }) { if (!anyway) throw NotClean(SOUND); account.sendFile(cid, plain, name, mime, "datei", caption = caption, defer = true) }
                    // what is too long to be played in its bubble goes as a file
                    else if (asFile || clean.length() > 2 * io.github.veritasx1.lichat.core.LARGE) account.sendFile(cid, clean, "$stem.${sound!!.ending}", sound!!.mime, "datei", caption = caption, defer = true)
                    else account.sendAttachment(cid, clean.readBytes(), "$stem.${sound!!.ending}", sound!!.mime, "sprache", caption = caption, defer = true)
                }
                else -> account.sendFile(cid, plain, name, mime, "datei", caption = caption, defer = true)
            }
        } finally { folder.deleteRecursively(); if (account.large.preparing.remove(cid) != null) account.onChange() }
        made()
        return account.sendQueued(cid, message)
    }

    /** The same from bytes already read – a photo kept in the draft (f0-04) has no picker link any more after a restart. */
    fun send(account: Account, cid: String, bytes: ByteArray, name: String, said: String, asFile: Boolean, once: Boolean = false,
             secret: Boolean = false, caption: String = "", album: org.json.JSONObject? = null, defer: Boolean = false, anyway: Boolean = false, words: String = ""): org.json.JSONObject {
        val mime = io.github.veritasx1.lichat.core.Anhangart.really(said, bytes.copyOf(minOf(bytes.size, io.github.veritasx1.lichat.core.Anhangart.HEAD)))
        // A one-time or secret picture is never a file: without the picture itself it stays here.
        fun asItIs(why: NotClean): org.json.JSONObject {
            if (!anyway || once || secret) throw why
            val file = plain("wie-es-ist-${java.util.UUID.randomUUID()}")
            return try { file.writeBytes(bytes); account.sendFile(cid, file, name, mime, "datei", caption = caption, defer = defer) } finally { file.delete() }
        }
        return when {
            mime == "image/gif" || io.github.veritasx1.lichat.core.Gif.isGif(bytes) -> {
                // A GIF stays a GIF – animated, looping (Michelle 999f37be): only comments, XMP and other extra blocks go.
                val gif = try { io.github.veritasx1.lichat.core.Gif.withoutMetadata(bytes) } catch (_: Exception) { return asItIs(NotClean(PHOTO)) }
                account.sendAttachment(cid, gif, name.substringBeforeLast('.') + ".gif", "image/gif", "bild", preview = Pictures.photo(gif).second, once = once, secret = secret, caption = caption,
                    album = album, defer = defer, words = words)
            }
            !asFile && mime.startsWith("image/") -> {
                val (jpeg, preview) = try { Pictures.photo(bytes, hoch = io.github.veritasx1.lichat.Settings.highQuality(context)) } catch (_: Exception) { return asItIs(NotClean(PHOTO)) }
                account.sendAttachment(cid, jpeg, name.substringBeforeLast('.') + ".jpg", "image/jpeg", "bild", preview = preview, once = once, secret = secret, caption = caption,
                    album = album, defer = defer, words = words)
            }
            !asFile && mime.startsWith("video/") -> {
                // Without the container's metadata (Michelle: an MP4 carries the place ©xyz and the recording time).
                val clean = clean(bytes, "mp4") ?: return asItIs(NotClean(FILM))
                val temp = plain("vorschau-${java.util.UUID.randomUUID()}").apply { writeBytes(clean) }
                val preview = try { Pictures.videoPreview(temp) } finally { temp.delete() }
                account.sendAttachment(cid, clean, name.substringBeforeLast('.') + ".mp4", "video/mp4", "video", preview = preview)
            }
            mime.startsWith("audio/") -> {
                val (clean, made) = sound(bytes) ?: return asItIs(NotClean(SOUND))
                account.sendAttachment(cid, clean, name.substringBeforeLast('.') + "." + made.ending, made.mime, if (asFile) "datei" else "sprache")
            }
            // Sent as a file the content stays as it is – but never its metadata (Michelle: an MP4 via „Datei“ kept its place).
            asFile && mime.startsWith("image/") && mime != "image/gif" && mime != "image/svg+xml" -> {
                // Full size, only without EXIF – and shown as a picture with its preview, like on the iPhone (Michelle).
                val full = try { Pictures.withoutMetadata(bytes) } catch (_: Exception) { return asItIs(NotClean(PHOTO)) }
                account.sendAttachment(cid, full, name.substringBeforeLast('.') + ".jpg", "image/jpeg", "bild", preview = Pictures.photo(full).second,
                    caption = caption, album = album, defer = defer, words = words)
            }
            asFile && mime.startsWith("video/") -> account.sendAttachment(cid,
                clean(bytes, "mp4") ?: return asItIs(NotClean(FILM)),
                name.substringBeforeLast('.') + ".mp4", "video/mp4", "datei")
            else -> account.sendAttachment(cid, bytes, name, mime, "datei")
        }
    }

    /** Passed on: whoever sent it may not have cleaned it, or it was their choice – then it is asked for here again. */
    fun passOn(account: Account, from: String, mid: String, to: String, anyway: Boolean = false): JSONObject {
        val out = plain("weiter-aus-${java.util.UUID.randomUUID()}")
        fun asItIs(file: File, mime: String, what: String) = if (anyway) Account.PassedOn(file, mime, "datei") else throw NotClean(what)
        return try { account.forward(from, mid, to) { file, mime, kind -> when {
            mime.startsWith("image/") -> try {
                val bytes = file.readBytes(); val gif = io.github.veritasx1.lichat.core.Gif.isGif(bytes)
                val picture = if (gif) io.github.veritasx1.lichat.core.Gif.withoutMetadata(bytes) else Pictures.withoutMetadata(bytes)
                out.writeBytes(picture); Account.PassedOn(out, if (gif) "image/gif" else "image/jpeg", "bild", Pictures.photo(picture).second)
            } catch (_: Exception) { asItIs(file, mime, PHOTO) }
            mime.startsWith("video/") -> if (clean(file, out, anyway)) Account.PassedOn(out, "video/mp4", kind) else asItIs(file, mime, FILM)
            else -> sound(file, out)?.let { Account.PassedOn(out, it.mime, kind) } ?: asItIs(file, mime, SOUND)
        } } } finally { out.delete() }
    }

    /** A recording without what it says about anybody: MP3, Ogg, WAV and FLAC stay what they are (7a56fb6b), the others are copied into an MP4. null: not possible for sure. */
    fun sound(input: File, output: File): Tonspur.Made? = try {
        Tonspur.clean(input, output) ?: if (clean(input, output)) Tonspur.Made("m4a", "audio/mp4") else null
    } catch (_: Tonspur.Unclear) { null } catch (_: java.io.IOException) { null }

    private fun sound(bytes: ByteArray): Pair<ByteArray, Tonspur.Made>? {
        val id = java.util.UUID.randomUUID(); val input = plain("ein-$id"); val output = plain("aus-$id")
        return try { input.writeBytes(bytes); sound(input, output)?.let { output.readBytes() to it } } finally { input.delete(); output.delete() }
    }

    /** Copies the audio and video tracks into a fresh MP4 – samples unchanged, nothing else: no place, no user data,
     *  no camera; only the rotation is kept so the video stands upright. Null when it cannot be read. */
    fun clean(bytes: ByteArray, suffix: String): ByteArray? {
        val id = java.util.UUID.randomUUID()
        val input = plain("ein-$id.$suffix")
        val output = plain("aus-$id.$suffix")
        return try { input.writeBytes(bytes); if (clean(input, output)) output.readBytes() else null } finally { input.delete(); output.delete() }
    }

    /** The same from file to file. [unseen]: also when LiChat cannot look into the pictures themselves. */
    fun clean(input: File, output: File, unseen: Boolean = false): Boolean {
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
            io.github.veritasx1.lichat.core.Mp4.withoutMetadata(output) || unseen
        } catch (e: Exception) {
            false
        }
    }

    /** The microphone runs from now on, on a thread of its own (Aufnahme.kt). */
    fun record(onFailed: (Recording) -> Unit) = Recording(context, plain("aufnahme-${java.util.UUID.randomUUID()}.m4a"), onFailed)

    companion object {
        private const val PHOTO = "diesem Foto"; private const val FILM = "diesem Video"; private const val SOUND = "dieser Aufnahme"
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

    // Only the own recording, heard before it goes; what came is played by Stimme.kt.
    fun play(bytes: ByteArray, done: () -> Unit) {
        stopPlaying()
        val file = File(File(context.cacheDir, "geoeffnet").apply { mkdirs() }, "wiedergabe.m4a").apply { writeBytes(bytes) }
        player = MediaPlayer().apply {
            setDataSource(file.absolutePath)
            setOnCompletionListener { stopPlaying(); done() }      // at the end back to the start (Messages)
            prepare()
            start()
        }
    }

    fun stopPlaying() {
        player?.run { runCatching { stop() }; release() }
        player = null
        File(File(context.cacheDir, "geoeffnet"), "wiedergabe.m4a").delete()
    }

    /** Where an opened file goes – only LiChat's cache. */
    fun fileFor(info: JSONObject): File = Klartext.file(context, info)

    /** A video or a file opened in the app that can show it; the plain copy only in LiChat's cache. Null, or a problem. */
    fun view(bytes: ByteArray, info: JSONObject): String? {
        val file = fileFor(info)
        file.writeBytes(bytes)
        return viewFile(file, info)
    }

    /** Olaf 12.11.: an APK opens Android's installer (LiChat may hand it over: REQUEST_INSTALL_PACKAGES – Android asks once
     *  whether LiChat may install apps). */
    fun viewFile(file: File, info: JSONObject): String? {
        // What the sender calls it does not count where the name says something else (d1e25644).
        val app = "application/vnd.android.package-archive"; val apk = file.name.endsWith(".apk", ignoreCase = true)
        val mime = if (apk) app else android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension.lowercase()) ?: info.optString("mime").trim().lowercase().ifEmpty { "application/octet-stream" }
        if (!apk && mime.startsWith(app)) return "Die Datei ist nicht, was ihr Name sagt."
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
