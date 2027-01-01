package io.github.veritasx1.lichat

import android.content.Context
import android.media.MediaCodecInfo.CodecProfileLevel
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Handler
import android.os.Looper
import androidx.media3.common.Effect
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.util.Clock
import androidx.media3.common.util.UnstableApi
import androidx.media3.effect.FrameDropEffect
import androidx.media3.effect.Presentation
import androidx.media3.exoplayer.mediacodec.MediaCodecSelector
import androidx.media3.transformer.Composition
import androidx.media3.transformer.DefaultAssetLoaderFactory
import androidx.media3.transformer.DefaultDecoderFactory
import androidx.media3.transformer.DefaultEncoderFactory
import androidx.media3.transformer.EditedMediaItem
import androidx.media3.transformer.EditedMediaItemSequence
import androidx.media3.transformer.Effects
import androidx.media3.transformer.ExportException
import androidx.media3.transformer.ExportResult
import androidx.media3.transformer.Transformer
import androidx.media3.transformer.VideoEncoderSettings
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.Mp4
import io.github.veritasx1.lichat.core.STATUS_CLIP_MAX
import io.github.veritasx1.lichat.core.STATUS_CLIP_S
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** A video made ready for a status (7fb41993): at most 30 seconds, 720 lines, nothing about place, device or time. */
class Clip(val data: ByteArray, val seconds: Double, val cut: Boolean)

/** A round video message (f097) as it is sent, with a small picture of it. */
class RoundClip(val file: File, val seconds: Double, val still: ByteArray)

/** Width and height, upright and even: the short side at most 720, the long one 1280, never larger than before. */
internal fun clipSize(width: Int, height: Int): Pair<Int, Int> {
    val scale = minOf(1.0, 720.0 / minOf(width, height), 1280.0 / maxOf(width, height))
    fun even(v: Int) = maxOf(2, Math.round(v * scale / 2).toInt() * 2)
    return even(width) to even(height)
}

@androidx.annotation.OptIn(UnstableApi::class)
object ClipMaker {
    private fun folder(context: Context) = File(context.cacheDir, "status-clip")

    /** What a stopped app may have left behind. */
    fun sweep(context: Context) { folder(context).deleteRecursively() }

    const val ROUND_S = 60
    const val ROUND_PX = 480

    fun fresh(context: Context) = File(folder(context).apply { mkdirs() }, java.util.UUID.randomUUID().toString() + ".mp4")

    /** What the camera recorded as a round video message: the middle of it, 480 × 480, at most a minute. Not on the main thread. */
    fun round(context: Context, raw: File): RoundClip {
        val target = fresh(context)
        try {
            for (way in Way.entries) try { export(context, Uri.fromFile(raw), target, ROUND_PX to ROUND_PX, 1_200_000, way, ROUND_S, Presentation.LAYOUT_SCALE_TO_FIT_WITH_CROP); break }
                catch (e: ExportException) { if (way == Way.entries.last() || e.errorCode !in NOT_FOR_THIS_DECODER) throw LiChatException("Die Aufnahme lässt sich nicht verarbeiten") }
            Mp4.withoutMetadata(target)
            val still = io.github.veritasx1.lichat.core.Pictures.videoPreview(target)
            val seconds = MediaMetadataRetriever().let { r ->
                try { r.setDataSource(target.path); r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toIntOrNull() ?: 0 } finally { runCatching { r.release() } }
            } / 1000.0
            if (seconds <= 0 || still == null) throw LiChatException("Die Aufnahme lässt sich nicht verarbeiten")
            return RoundClip(target, minOf(seconds, ROUND_S.toDouble()), still)
        } catch (e: Exception) { target.delete(); throw e }
    }

    /** The first picture of a clip that was made ready, as large as it is. */
    fun first(clip: Clip): android.graphics.Bitmap = MediaMetadataRetriever().let { r ->
        try {
            r.setDataSource(object : android.media.MediaDataSource() {
                override fun readAt(position: Long, buffer: ByteArray, offset: Int, size: Int): Int {
                    if (position >= clip.data.size) return -1
                    return minOf(size, clip.data.size - position.toInt()).also { System.arraycopy(clip.data, position.toInt(), buffer, offset, it) }
                }
                override fun getSize() = clip.data.size.toLong()
                override fun close() {}
            })
            r.getFrameAtTime(0, MediaMetadataRetriever.OPTION_CLOSEST)
        } catch (_: Exception) { null } finally { runCatching { r.release() } }
    } ?: throw LiChatException("Dieses Video lässt sich nicht lesen")

    /** The clip with [marks] on every picture (4785b820). Not on the main thread. */
    fun written(context: Context, clip: Clip, marks: android.graphics.Bitmap): Clip {
        val file = fresh(context)
        return try { file.writeBytes(clip.data); prepare(context, Uri.fromFile(file), marks).let { Clip(it.data, it.seconds, clip.cut) } } finally { file.delete() }
    }

    /** Not on the main thread. */
    fun prepare(context: Context, uri: Uri, marks: android.graphics.Bitmap? = null): Clip {
        context.opened(uri).close()                  // gone or not allowed: its own words
        val broken = "Dieses Video lässt sich nicht lesen"
        val (size, whole) = MediaMetadataRetriever().let { r ->
            try {
                r.setDataSource(context, uri)
                fun number(key: Int) = r.extractMetadata(key)?.toIntOrNull() ?: 0
                val w = number(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH); val h = number(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)
                if (w <= 0 || h <= 0) throw LiChatException(broken)
                val turned = number(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION) % 180 != 0
                (if (turned) clipSize(h, w) else clipSize(w, h)) to number(MediaMetadataRetriever.METADATA_KEY_DURATION) / 1000.0
            } catch (e: LiChatException) { throw e } catch (e: Exception) { throw LiChatException(broken) } finally { runCatching { r.release() } }
        }
        val way = intArrayOf(0)                      // the second round starts where the first one got through
        val target = File(folder(context).apply { mkdirs() }, java.util.UUID.randomUUID().toString() + ".mp4")
        try {
            for (bitrate in intArrayOf(4_000_000, 2_000_000)) {
                while (true) try { export(context, uri, target, size, bitrate, Way.entries[way[0]], marks = marks); break } catch (e: ExportException) {
                    android.util.Log.w("LiChat", "Clip: ${Way.entries[way[0]]} ${e.errorCodeName}")
                    if (e.errorCode !in NOT_FOR_THIS_DECODER || ++way[0] > Way.entries.lastIndex)
                        throw LiChatException(if (demanding(context, uri)) "Dieses Handy kann das Video nicht umrechnen. Nimm eines in Full HD ohne HDR." else "Dieses Video lässt sich nicht umrechnen")
                }
                val data = Mp4.withoutMetadata(target.readBytes())
                if (data.size > STATUS_CLIP_MAX) continue
                val seconds = MediaMetadataRetriever().let { r ->
                    try { r.setDataSource(target.path); r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toIntOrNull() ?: 0 } finally { runCatching { r.release() } }
                } / 1000.0
                if (seconds <= 0) throw LiChatException(broken)
                return Clip(data, minOf(seconds, STATUS_CLIP_S), whole > STATUS_CLIP_S + 0.5)
            }
            throw LiChatException("Der Clip ist zu groß (höchstens 25 MB)")
        } finally { target.delete() }
    }

    /** The phone's own decoder first; many cannot do 4K or 10 bit, and Android's own in software often can (7fb41993, moto g84). */
    private enum class Way { PHONE, SOFTWARE, SOFTWARE_PLAIN }

    private val NOT_FOR_THIS_DECODER = setOf(ExportException.ERROR_CODE_DECODER_INIT_FAILED, ExportException.ERROR_CODE_DECODING_FAILED,
        ExportException.ERROR_CODE_DECODING_FORMAT_UNSUPPORTED, ExportException.ERROR_CODE_VIDEO_FRAME_PROCESSING_FAILED, ExportException.ERROR_CODE_FAILED_RUNTIME_CHECK)

    /** More than Full HD, HDR or 10 bit. */
    private fun demanding(context: Context, uri: Uri): Boolean {
        val reader = MediaExtractor()
        return try {
            reader.setDataSource(context, uri, null)
            (0 until reader.trackCount).map(reader::getTrackFormat).filter { it.getString(MediaFormat.KEY_MIME)?.startsWith("video/") == true }.any { f ->
                fun number(key: String) = if (f.containsKey(key)) runCatching { f.getInteger(key) }.getOrDefault(0) else 0
                number(MediaFormat.KEY_WIDTH).toLong() * number(MediaFormat.KEY_HEIGHT) > 1920L * 1088
                    || number(MediaFormat.KEY_COLOR_TRANSFER) in setOf(MediaFormat.COLOR_TRANSFER_ST2084, MediaFormat.COLOR_TRANSFER_HLG)
                    || f.getString(MediaFormat.KEY_MIME) == MimeTypes.VIDEO_H265 && number(MediaFormat.KEY_PROFILE) > CodecProfileLevel.HEVCProfileMain
            }
        } catch (_: Exception) { false } finally { reader.release() }
    }

    /** For media3's shader: it multiplies the colours by their opacity itself, in an Android picture they already are. Drawn twice, everything
     *  half transparent came out too dark (4785b820). Not for a Canvas. */
    internal fun straight(marks: android.graphics.Bitmap): android.graphics.Bitmap {
        val pixels = IntArray(marks.width * marks.height).also { marks.getPixels(it, 0, marks.width, 0, 0, marks.width, marks.height) }
        return android.graphics.Bitmap.createBitmap(marks.width, marks.height, android.graphics.Bitmap.Config.ARGB_8888).apply { isPremultiplied = false; setPixels(pixels, 0, width, 0, 0, width, height) }
    }

    private fun export(context: Context, uri: Uri, target: File, size: Pair<Int, Int>, bitrate: Int, way: Way, longest: Number = STATUS_CLIP_S, fit: Int = Presentation.LAYOUT_SCALE_TO_FIT,
                       marks: android.graphics.Bitmap? = null) {
        val done = CountDownLatch(1)
        var failed: Exception? = null
        var running: Transformer? = null
        val main = Handler(Looper.getMainLooper())
        main.post {
            try {
                val item = MediaItem.Builder().setUri(uri)
                    .setClippingConfiguration(MediaItem.ClippingConfiguration.Builder().setEndPositionMs((longest.toDouble() * 1000).toLong()).build()).build()
                val over = marks?.let { if (it.width == size.first && it.height == size.second) it else android.graphics.Bitmap.createScaledBitmap(it, size.first, size.second, true) }
                val effects = listOfNotNull<Effect>(FrameDropEffect.createDefaultFrameDropEffect(30f),
                    Presentation.createForWidthAndHeight(size.first, size.second, fit),
                    over?.let { androidx.media3.effect.OverlayEffect(com.google.common.collect.ImmutableList.of<androidx.media3.effect.TextureOverlay>(androidx.media3.effect.BitmapOverlay.createStaticBitmapOverlay(straight(it)))) })
                val edited = EditedMediaItem.Builder(item).setEffects(Effects(emptyList(), effects)).build()
                val whole = Composition.Builder(EditedMediaItemSequence(edited))
                    .setHdrMode(if (way == Way.SOFTWARE_PLAIN) Composition.HDR_MODE_EXPERIMENTAL_FORCE_INTERPRET_HDR_AS_SDR          // a little pale, but there
                        else if (android.os.Build.VERSION.SDK_INT >= 29) Composition.HDR_MODE_TONE_MAP_HDR_TO_SDR_USING_OPEN_GL else Composition.HDR_MODE_KEEP_HDR).build()
                val decoders = DefaultDecoderFactory.Builder(context.applicationContext).setEnableDecoderFallback(true)
                if (way != Way.PHONE) decoders.setMediaCodecSelector { mime, secure, tunneling ->
                    val found = MediaCodecSelector.DEFAULT.getDecoderInfos(mime, secure, tunneling)
                    found.filter { it.softwareOnly }.ifEmpty { found }
                }
                val transformer = Transformer.Builder(context.applicationContext)
                    .setAssetLoaderFactory(DefaultAssetLoaderFactory(context.applicationContext, decoders.build(), Clock.DEFAULT))
                    .setVideoMimeType(MimeTypes.VIDEO_H264).setAudioMimeType(MimeTypes.AUDIO_AAC)
                    .setEncoderFactory(DefaultEncoderFactory.Builder(context.applicationContext)
                        .setRequestedVideoEncoderSettings(VideoEncoderSettings.Builder().setBitrate(bitrate).build()).build())
                    .addListener(object : Transformer.Listener {
                        override fun onCompleted(composition: Composition, result: ExportResult) { done.countDown() }
                        override fun onError(composition: Composition, result: ExportResult, exception: ExportException) { failed = exception; done.countDown() }
                    }).build()
                running = transformer
                transformer.start(whole, target.path)
            } catch (e: Exception) { failed = e; done.countDown() }
        }
        if (!done.await(5, TimeUnit.MINUTES)) {
            main.post { runCatching { running?.cancel() } }
            throw LiChatException("Dieses Video lässt sich nicht umrechnen")
        }
        failed?.let {
            if (it is ExportException) throw it
            android.util.Log.w("LiChat", "Clip: ${it.javaClass.simpleName}")
            throw LiChatException("Dieses Video lässt sich nicht umrechnen")
        }
    }
}
