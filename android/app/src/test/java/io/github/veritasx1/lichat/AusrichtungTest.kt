package io.github.veritasx1.lichat

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.exifinterface.media.ExifInterface
import io.github.veritasx1.lichat.core.Crop
import io.github.veritasx1.lichat.core.MastoPhoto
import io.github.veritasx1.lichat.core.Pictures
import io.github.veritasx1.lichat.core.StickerPictures
import io.github.veritasx1.lichat.ui.FullImages
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.ByteArrayOutputStream
import java.io.File
import kotlin.math.abs

/** A camera stores a photo as it lies on the chip and notes beside it how to turn it, a selfie often mirrored as well: the notes 1 to 8 of Exif.
 *  Wherever a photo is shown or sent, it stands upright. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class AusrichtungTest {
    private val colors = mapOf('R' to Color.RED, 'G' to Color.GREEN, 'B' to Color.BLUE, 'W' to Color.WHITE)
    /** What is stored is always R G over B W. Upright, by the note: top left, top right, bottom left, bottom right. */
    private val upright = mapOf(1 to "RGBW", 2 to "GRWB", 3 to "WBGR", 4 to "BWRG", 5 to "RBGW", 6 to "BRWG", 7 to "WGBR", 8 to "GWRB")

    private fun stored(note: Int): ByteArray {
        val bitmap = Bitmap.createBitmap(800, 400, Bitmap.Config.ARGB_8888); val canvas = Canvas(bitmap)
        "RGBW".forEachIndexed { i, c -> val x = i % 2 * 400f; val y = i / 2 * 200f; canvas.drawRect(x, y, x + 400, y + 200, Paint().apply { color = colors.getValue(c) }) }
        val file = File.createTempFile("foto", ".jpg")
        file.writeBytes(ByteArrayOutputStream().also { bitmap.compress(Bitmap.CompressFormat.JPEG, 95, it) }.toByteArray())
        ExifInterface(file).apply { setAttribute(ExifInterface.TAG_ORIENTATION, "$note"); saveAttributes() }
        return file.readBytes().also { file.delete(); assertEquals(note, ExifInterface(it.inputStream()).getAttributeInt(ExifInterface.TAG_ORIENTATION, 0)) }
    }

    private fun corners(b: Bitmap) = listOf(1 to 1, 3 to 1, 1 to 3, 3 to 3).map { (x, y) ->
        val seen = b.getPixel(b.width * x / 4, b.height * y / 4)
        colors.entries.firstOrNull { (_, c) -> abs(Color.red(c) - Color.red(seen)) < 60 && abs(Color.green(c) - Color.green(seen)) < 60 && abs(Color.blue(c) - Color.blue(seen)) < 60 }?.key ?: '?'
    }.joinToString("")

    private fun read(data: ByteArray) = BitmapFactory.decodeByteArray(data, 0, data.size)

    /** Every way at every note; all that is wrong is told at once. */
    private fun check(vararg ways: Pair<String, (ByteArray) -> Bitmap>) {
        val wrong = (1..8).flatMap { note ->
            val photo = stored(note)
            ways.mapNotNull { (name, way) ->
                val made = way(photo); val lying = note >= 5
                val shape = made.width == made.height || (made.height > made.width) == lying
                "$name, Vermerk $note: ${corners(made)} statt ${upright[note]}".takeIf { corners(made) != upright[note] || !shape }
            }
        }
        assertTrue(wrong.joinToString("\n", "\n"), wrong.isEmpty())
    }

    @Test fun whatIsSent() = check("Foto" to { read(Pictures.photo(it).first) }, "hohe Qualität" to { read(Pictures.photo(it, hoch = true).first) },
        "als Datei" to { read(Pictures.withoutMetadata(it)) }, "Mastodon" to { read(MastoPhoto.of(it).jpeg) }, "Sticker" to { read(StickerPictures.asSticker(it).first) })

    @Test fun thePreviewThatGoesWithIt() = check("Vorschaubild" to { read(Pictures.photo(it).second) })

    @Test fun theProfilePicture() {
        check("Profilbild" to { read(Pictures.prepare(it)) })
        // the chosen square is the one on the screen: at the far end of the upright photo there is nothing of the near one
        for (note in 1..8) {
            val photo = stored(note); val shown = Pictures.forMarkup(photo); val whole = upright.getValue(note)
            val near = corners(read(Pictures.prepare(photo, Crop(0.0, 0.0, 2.0)))); val far = corners(read(Pictures.prepare(photo, Crop(1.0, 1.0, 2.0))))
            assertEquals("Vermerk $note, ${shown.width}×${shown.height}", "${whole[0]}${whole[3]}", "${near[0]}${far[3]}")
        }
    }

    @Test fun whatIsShownBeforeSending() = check("im Eingabefeld" to { FullImages.asSent(it)!!.asAndroidBitmap() }, "im Gespräch" to { FullImages.decode(it, 240)!!.asAndroidBitmap() }, "groß" to { FullImages.decode(it, 2048)!!.asAndroidBitmap() },
        "klein" to { Pictures.small(it, 320)!! }, "Markieren und Zuschneiden" to { Pictures.forMarkup(it) })
}
