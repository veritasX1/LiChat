package io.github.veritasx1.lichat

import android.net.Uri
import androidx.test.core.app.ApplicationProvider
import io.github.veritasx1.lichat.core.*
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** e723d841: a file from another app that is gone or not allowed – the words say so, in every place that reads one. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class FremddateiTest {
    private val context = ApplicationProvider.getApplicationContext<android.app.Application>()
    private fun uri(name: String, stream: () -> InputStream) = Uri.parse("content://andere.app/$name").also { shadowOf(context.contentResolver).registerInputStreamSupplier(it, stream) }
    private val gone = uri("weg") { throw java.io.FileNotFoundException("No content provider: content://andere.app.weg/foto") }          // so says Android; Robolectric something of its own
    private val shut = uri("zu") { throw SecurityException("Permission Denial") }
    private val deleted = uri("geloescht") { throw IllegalArgumentException("Missing file for primary:x") }
    private val broken = uri("kaputt") { object : InputStream() { override fun read(): Int = throw IOException("EIO") } }
    private val png = byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0, 0, 0, 13)
    private val fine = uri("gut") { ByteArrayInputStream(png) }

    @Test fun whyItIsNotToBeRead() {
        assertEquals(FILE_GONE, context.whyUnread(gone)); assertEquals(FILE_GONE, context.whyUnread(deleted))
        assertEquals(NO_RIGHTS, context.whyUnread(shut)); assertEquals(FILE_TROUBLE, context.whyUnread(broken))
    }

    @Test fun whatIsThereIsReadAsBefore() {
        assertArrayEquals(png, context.bytesOf(fine)); assertEquals("image/png", Media(context).typeOf(fine))
        for (u in listOf(gone, shut, deleted, broken)) assertNull(Media(context).typeOf(u))
    }

    @Test fun sendingSaysIt() {
        for ((u, said) in listOf(gone to FILE_GONE, shut to NO_RIGHTS, deleted to FILE_GONE, broken to FILE_TROUBLE))
            assertEquals(said, saidOf(assertThrows(Exception::class.java) { Media(context).kindOf(u) }))
    }

    @Test fun nobodyElseOpensThem() {
        val folder = listOf("src/main/java", "app/src/main/java").map(::File).first { it.exists() }
        assertEquals(listOf("Fremddatei.kt"), folder.walk().filter { it.extension == "kt" && ".openInputStream(" in it.readText() }.map { it.name }.toList())
    }
}
