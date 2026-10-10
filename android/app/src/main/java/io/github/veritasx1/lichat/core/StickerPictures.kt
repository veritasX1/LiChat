package io.github.veritasx1.lichat.core

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import java.io.ByteArrayOutputStream

/** Pictures into stickers on the phone (32c97057) – the Android side of Ubuntu's sticker.from_photo and
 *  as_sticker_picture: 512 px WebP with transparency, never with the photo's metadata (a new bitmap is encoded). */
object StickerPictures {
    const val SIZE = 512

    fun webp(bitmap: Bitmap): ByteArray = ByteArrayOutputStream().also {
        @Suppress("DEPRECATION")
        val format = if (android.os.Build.VERSION.SDK_INT >= 30) Bitmap.CompressFormat.WEBP_LOSSLESS else Bitmap.CompressFormat.WEBP
        bitmap.compress(format, 100, it)
    }.toByteArray()

    private fun fit(bitmap: Bitmap, longest: Int): Bitmap {
        val scale = minOf(1f, longest.toFloat() / maxOf(bitmap.width, bitmap.height))
        return if (scale >= 1f) bitmap else Bitmap.createScaledBitmap(bitmap, (bitmap.width * scale).toInt().coerceAtLeast(1),
            (bitmap.height * scale).toInt().coerceAtLeast(1), true)
    }

    /** A saved picture (PNG, WebP, JPEG, still GIF …) as a sticker – animated ones and TGS/WebM only cleaned. */
    fun asSticker(data: ByteArray): Pair<ByteArray, String> {
        val kind = Sticker.sniff(data)
        if (kind == "application/x-tgsticker" || kind == "video/webm" || (kind != null && Sticker.animated(data))) return Sticker.clean(data)
        val jpeg = data.size > 3 && data[0] == 0xFF.toByte() && data[1] == 0xD8.toByte() && data[2] == 0xFF.toByte()
        val heif = data.size > 12 && String(data, 4, 4, Charsets.ISO_8859_1) == "ftyp"
        if (kind == null && !jpeg && !heif) throw StickerException("Kein Bild")
        val bitmap = fit(Pictures.upright(data, SIZE * 4), SIZE).copy(Bitmap.Config.ARGB_8888, true)
        return Sticker.clean(webp(bitmap))
    }

    fun pixels(bitmap: Bitmap): IntArray = IntArray(bitmap.width * bitmap.height).also { bitmap.getPixels(it, 0, bitmap.width, 0, 0, bitmap.width, bitmap.height) }

    /** Does the photo have a fake checkerboard instead of transparency? (Then „Karo entfernen“ is offered first.) */
    fun hasCheckerboard(photo: Bitmap): Boolean {
        val small = fit(photo, 600)
        return Sticker.hasCheckerboard(pixels(small), small.width, small.height)
    }

    /** Your own sticker: shape "quadrat" | "kreis" | "freistellen" | "karo", from the middle square (or [box]). */
    fun fromPhoto(photo: Bitmap, shape: String, box: android.graphics.Rect? = null, tolerance: Int = 40): Bitmap {
        val side = minOf(photo.width, photo.height)
        val area = box ?: android.graphics.Rect((photo.width - side) / 2, (photo.height - side) / 2, (photo.width + side) / 2, (photo.height + side) / 2)
        var cut = fit(Bitmap.createBitmap(photo, area.left, area.top, area.width(), area.height()), 1024).copy(Bitmap.Config.ARGB_8888, true)
        if (shape == "freistellen" || shape == "karo") {
            val px = pixels(cut)
            val out = if (shape == "karo") {
                val keep = Sticker.checkerKeep(px, cut.width, cut.height)
                if (keep == null) px else IntArray(px.size) { if (keep[it]) px[it] else px[it] and 0x00FFFFFF }
            } else Sticker.removeBackground(px, cut.width, cut.height, tolerance)
            cut.setPixels(out, 0, cut.width, 0, 0, cut.width, cut.height)
            cut = trim(cut)
        }
        val scaled = fit(cut, SIZE).let { if (maxOf(it.width, it.height) < SIZE) Bitmap.createScaledBitmap(it,
            (it.width * SIZE / maxOf(it.width, it.height)).coerceAtLeast(1), (it.height * SIZE / maxOf(it.width, it.height)).coerceAtLeast(1), true) else it }
        val canvas = Bitmap.createBitmap(SIZE, SIZE, Bitmap.Config.ARGB_8888)
        val c = Canvas(canvas)
        if (shape == "kreis") c.clipPath(Path().apply { addCircle(SIZE / 2f, SIZE / 2f, SIZE / 2f, Path.Direction.CW) })
        c.drawBitmap(scaled, (SIZE - scaled.width) / 2f, (SIZE - scaled.height) / 2f, Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG))
        return canvas
    }

    /** Cut away fully transparent edges. */
    private fun trim(bitmap: Bitmap): Bitmap {
        val px = pixels(bitmap)
        var x0 = bitmap.width; var y0 = bitmap.height; var x1 = -1; var y1 = -1
        for (y in 0 until bitmap.height) for (x in 0 until bitmap.width) if ((px[y * bitmap.width + x] ushr 24) != 0) {
            if (x < x0) x0 = x; if (y < y0) y0 = y; if (x > x1) x1 = x; if (y > y1) y1 = y
        }
        return if (x1 < 0) bitmap else Bitmap.createBitmap(bitmap, x0, y0, x1 - x0 + 1, y1 - y0 + 1)
    }
}
