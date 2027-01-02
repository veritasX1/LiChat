package io.github.veritasx1.lichat.core

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import androidx.exifinterface.media.ExifInterface
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream

/** A profile picture as it may leave the phone (Michelle B7): the chosen square (from the middle, unless chosen), 512 px, JPEG – and nothing else
 *  from the file. A Bitmap carries no EXIF, so place, camera and time stay behind. The same as account.py. */
object Pictures {
    const val PX = 512
    const val PHOTO_PX = 2048

    /** How a photo lies in its file: the degrees it has to be turned by, and whether it is mirrored (many cameras store selfies like that). */
    private fun lies(source: ByteArray): Pair<Int, Boolean> {
        if (source.size > 2 && source[0] == 0xFF.toByte() && source[1] == 0xD8.toByte() && !noted(source)) return 0 to false          // LiChat's own say nothing
        return runCatching { ExifInterface(ByteArrayInputStream(source)).let { it.rotationDegrees to it.isFlipped } }.getOrDefault(0 to false)
    }

    /** What was read from [source], as it is to be seen. BitmapFactory leaves it as it lies: every picture from outside goes through here (d8672ef2). */
    fun turned(read: Bitmap, source: ByteArray): Bitmap {
        val (degrees, mirrored) = lies(source)
        return if (degrees == 0 && !mirrored) read else Bitmap.createBitmap(read, 0, 0, read.width, read.height,
            Matrix().apply { if (mirrored) postScale(-1f, 1f); postRotate(degrees.toFloat()) }, true)
    }

    internal fun upright(source: ByteArray, longest: Int): Bitmap {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(source, 0, source.size, bounds)
        if (bounds.outWidth <= 0) throw LiChatException("Kein Bild")
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= longest) sample *= 2
        val decoded = BitmapFactory.decodeByteArray(source, 0, source.size, BitmapFactory.Options().apply { inSampleSize = sample })
            ?: throw LiChatException("Kein Bild")
        return turned(decoded, source)
    }

    /** Whatever somebody sent, to be shown at about [longest] px: never unpacked larger than twice that, and null when it is no picture. */
    fun small(source: ByteArray, longest: Int): Bitmap? = try {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(source, 0, source.size, bounds)
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= longest) sample *= 2
        if (bounds.outWidth <= 0) null else BitmapFactory.decodeByteArray(source, 0, source.size, BitmapFactory.Options().apply { inSampleSize = sample })?.let { turned(it, source) }
    } catch (_: Exception) { null } catch (_: OutOfMemoryError) { null }

    /** The same for what may move (Android 9+). Something this large is no sticker and no GIF of a conversation. */
    @androidx.annotation.RequiresApi(28)
    fun moving(source: ByteArray, longest: Int): android.graphics.drawable.Drawable? = try {
        android.graphics.ImageDecoder.decodeDrawable(android.graphics.ImageDecoder.createSource(java.nio.ByteBuffer.wrap(source))) { decoder, info, _ ->
            val wide = info.size.width; val high = info.size.height; val scale = longest.toFloat() / maxOf(wide, high)
            if (wide.toLong() * high > MOVING_MAX) throw java.io.IOException("zu groß")
            if (scale < 1f) decoder.setTargetSize((wide * scale).toInt().coerceAtLeast(1), (high * scale).toInt().coerceAtLeast(1))
        }
    } catch (_: Exception) { null } catch (_: OutOfMemoryError) { null }
    private const val MOVING_MAX = 4096L * 4096

    internal fun fit(bitmap: Bitmap, longest: Int): Bitmap {
        val scale = minOf(1f, longest.toFloat() / maxOf(bitmap.width, bitmap.height))
        return if (scale >= 1f) bitmap else Bitmap.createScaledBitmap(bitmap, (bitmap.width * scale).toInt().coerceAtLeast(1),
            (bitmap.height * scale).toInt().coerceAtLeast(1), true)
    }

    private fun jpeg(bitmap: Bitmap, quality: Int) = ByteArrayOutputStream().also { bitmap.compress(Bitmap.CompressFormat.JPEG, quality, it) }.toByteArray()

    /** For „Markieren“ (4fb76dfd): the photo upright and at most 2048 px – drawn on, then sent like any photo. */
    fun forMarkup(source: ByteArray): Bitmap = fit(upright(source, PHOTO_PX), PHOTO_PX)

    /** The marked-up picture as a JPEG – a new bitmap, so nothing of the original file's metadata is left. */
    fun encode(bitmap: Bitmap): ByteArray = jpeg(bitmap, 92)

    /** A picture sent as a file: full size, upright, JPEG 95 – only the metadata (EXIF: place, camera, time) stays behind. */
    fun withoutMetadata(source: ByteArray): ByteArray = jpeg(upright(source, Int.MAX_VALUE / 4), 95)

    /** A JPEG that says more than its picture: EXIF, XMP, IPTC or a comment – LiChat's own never do. */
    fun noted(data: ByteArray): Boolean {
        fun at(i: Int) = data[i].toInt() and 0xFF
        if (data.size < 4 || at(0) != 0xFF || at(1) != 0xD8) return false
        var i = 2
        while (i + 4 <= data.size && at(i) == 0xFF) { when (at(i + 1)) { 0xE1, 0xED, 0xFE -> return true; 0xDA -> return false }; i += 2 + (at(i + 2) shl 8 or at(i + 3)) }
        return false
    }

    /** A photo as it leaves (card 9780f3a0): upright, at most 2048 px, JPEG without EXIF – and a small preview (320 px). */
    fun photo(source: ByteArray, hoch: Boolean = false): Pair<ByteArray, ByteArray> {
        val px = if (hoch) HOCH_PX else PHOTO_PX
        val image = fit(upright(source, px), px)
        return jpeg(image, if (hoch) 92 else 85) to jpeg(fit(image, 320), 70)
    }

    /** 8abf9eea „Originalqualität“ (Telegram/WhatsApp HD): up to 4096 px, JPEG 92 – still upright and without EXIF.
     *  The untouched original goes as „Datei“. */
    const val HOCH_PX = 4096

    /** The preview of a video: a frame from its first second, 320 px (MediaMetadataRetriever reads the file). */
    fun videoPreview(file: java.io.File): ByteArray? = runCatching {
        val retriever = android.media.MediaMetadataRetriever()
        try {
            retriever.setDataSource(file.absolutePath)
            retriever.getFrameAtTime(500_000)?.let { jpeg(fit(it, 320), 70) }
        } finally {
            retriever.release()
        }
    }.getOrNull()

    fun prepare(source: ByteArray, crop: Crop = Crop()): ByteArray {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(source, 0, source.size, bounds)
        if (bounds.outWidth <= 0) throw LiChatException("Kein Bild")
        // Upright as shown in the gallery; afterwards EXIF is gone.
        val lying = lies(source).first % 180 != 0
        val wide = if (lying) bounds.outHeight else bounds.outWidth; val high = if (lying) bounds.outWidth else bounds.outHeight
        val (left, top, side) = crop.square(wide, high)
        var sample = 1
        while (side / (sample * 2) >= PX) sample *= 2
        val decoded = BitmapFactory.decodeByteArray(source, 0, source.size, BitmapFactory.Options().apply { inSampleSize = sample })
            ?: throw LiChatException("Kein Bild")
        val upright = turned(decoded, source)
        // it may have been read smaller: the square in its dots
        val sideThere = (side.toDouble() * upright.width / wide).toInt().coerceIn(1, minOf(upright.width, upright.height))
        val square = Bitmap.createBitmap(upright, (left.toDouble() * upright.width / wide).toInt().coerceIn(0, upright.width - sideThere),
            (top.toDouble() * upright.height / high).toInt().coerceIn(0, upright.height - sideThere), sideThere, sideThere)
        val scaled = Bitmap.createScaledBitmap(square, PX, PX, true)
        return ByteArrayOutputStream().also { scaled.compress(Bitmap.CompressFormat.JPEG, 82, it) }.toByteArray()
    }
}
