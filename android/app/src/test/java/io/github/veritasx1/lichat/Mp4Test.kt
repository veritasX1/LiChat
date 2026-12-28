package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Mp4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

/** Michelle 9780f3a0: no maker, model, Android version or place left in a video – and it still plays (ffprobe). */
class Mp4Test {
    private val folder: File = Files.createTempDirectory("lichat-mp4").toFile()

    private fun run(vararg command: String): String {
        val process = ProcessBuilder(*command).redirectErrorStream(true).start()
        val out = process.inputStream.bufferedReader().readText()
        assertEquals(out, 0, process.waitFor())
        return out
    }

    private fun video(name: String, faststart: Boolean): File {
        val file = File(folder, name)
        run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=2:size=160x120:rate=10", "-f", "lavfi",
            "-i", "sine=frequency=440:duration=2", "-shortest", "-c:v", "libx264", "-c:a", "aac",
            "-metadata", "com.android.manufacturer=motorola", "-metadata", "com.android.model=moto g84 5G",
            "-metadata", "creation_time=2026-12-28T06:21:30Z", "-metadata", "location=+52.5200+013.4050/", "-movflags", "+use_metadata_tags" + (if (faststart) "+faststart" else ""),
            file.absolutePath)
        return file
    }

    /** Maker and time are gone from every header (28.12.: a voice message still said when it was spoken, and on which phone). */
    private fun timeless(data: ByteArray) {
        val text = String(data, Charsets.ISO_8859_1); var found = 0
        for (type in listOf("mvhd", "tkhd", "mdhd")) Regex(type).findAll(text).forEach { m ->
            val at = m.range.last + 1; found++
            assertEquals("$type sagt eine Zeit", 0L, java.nio.ByteBuffer.wrap(data, at + 4, 8).long)
        }
        assertEquals("ein Film, zwei Spuren", 5, found)
    }

    private fun check(faststart: Boolean) {
        val source = video("ein-$faststart.mp4", faststart)
        val raw = source.readBytes()
        assertTrue(String(raw, Charsets.ISO_8859_1).contains("motorola"))
        org.junit.Assert.assertThrows(AssertionError::class.java) { timeless(raw) }
        val clean = Mp4.withoutMetadata(raw)
        timeless(clean)
        val text = String(clean, Charsets.ISO_8859_1)
        for (secret in listOf("motorola", "moto g84", "+52.5200", "com.android")) assertFalse(secret, text.contains(secret))
        val out = File(folder, "aus-$faststart.mp4").apply { writeBytes(clean) }
        val tags = run("ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "default=nw=1", out.absolutePath)
        assertFalse(tags, tags.contains("motorola") || tags.contains("location"))
        // Still the same samples: every frame decodes.
        val frames = run("ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames",
            "-of", "csv=p=0", out.absolutePath).trim()
        assertEquals("20", frames)
        val decoded = run("ffmpeg", "-v", "error", "-i", out.absolutePath, "-f", "null", "-")
        assertEquals("", decoded.trim())
    }

    /** 52726d8e: the same in the file itself, without reading it whole. */
    private fun checkInFile(faststart: Boolean) {
        val file = video("datei-$faststart.mp4", faststart)
        Mp4.withoutMetadata(file)
        timeless(file.readBytes())
        Mp4.withoutMetadata(file); timeless(file.readBytes())          // once more changes nothing
        val text = String(file.readBytes(), Charsets.ISO_8859_1)
        for (secret in listOf("motorola", "moto g84", "+52.5200", "com.android")) assertFalse(secret, text.contains(secret))
        assertEquals("20", run("ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames",
            "-of", "csv=p=0", file.absolutePath).trim())
        assertEquals("", run("ffmpeg", "-v", "error", "-i", file.absolutePath, "-f", "null", "-").trim())
    }

    @Test
    fun inTheFileItself() { checkInFile(faststart = false); checkInFile(faststart = true) }

    @Test
    fun moovAfterMdat() = check(faststart = false)

    @Test
    fun moovBeforeMdatShiftsOffsets() = check(faststart = true)
}
