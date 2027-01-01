package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Tonspur
import org.json.JSONArray
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.nio.file.Files

/** Recordings in their own format, without what they say about anybody (7a56fb6b): the files and the results of both apps. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class TonspurTest {
    private val shared = File(File(System.getProperty("lichat.server")).parentFile, "shared/aufnahmen")
    private val flac = javaClass.getResource("/aufnahmen/einfach.flac")!!.readBytes()

    private fun clean(data: ByteArray): Pair<Tonspur.Made, ByteArray>? {
        val folder = Files.createTempDirectory("lichat-ton").toFile(); val out = File(folder, "aus")
        return try { Tonspur.clean(File(folder, "ein").apply { writeBytes(data) }, out)?.let { it to out.readBytes() } } finally { folder.deleteRecursively() }
    }
    private fun unclear(why: String, data: ByteArray) = try { clean(data); fail("$why: muss fragen") } catch (_: Tonspur.Unclear) { }
    private fun sum(data: ByteArray) = java.security.MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }
    private fun ByteArray.tells(what: String) = String(this, Charsets.ISO_8859_1).contains(what)

    @Test fun theSameAsOnUbuntu() {
        val cases = JSONArray(File(shared, "faelle.json").readText())
        assertTrue(cases.length() >= 15)
        for (i in 0 until cases.length()) cases.getJSONObject(i).let { case ->
            val name = case.getString("datei"); val data = File(shared, name).readBytes()
            if (case.isNull("sauber")) unclear(name, data)
            else {
                val (made, got) = clean(data) ?: throw AssertionError(name)
                assertEquals(name, "${case.getString("endung")} ${case.getString("art")} ${case.getString("sauber")}", "${made.ending} ${made.mime} ${sum(got)}")
                assertArrayEquals("$name: ein zweites Mal ändert nichts", got, clean(got)!!.second)
            }
        }
    }

    @Test fun flacKeepsItsFramesAndNothingElse() {
        assertTrue(flac.tells("Geheimer Titel"))
        val (made, got) = clean(flac)!!
        assertEquals("flac audio/flac", "${made.ending} ${made.mime}")
        // the sound begins behind the notes, untouched
        val sound = got.copyOfRange(42, got.size)
        assertTrue("the test file has sound", sound.size > 2000)
        assertArrayEquals(flac.copyOfRange(flac.size - sound.size, flac.size), sound)
        assertEquals(-1, sound[0].toInt())
        for (word in listOf("Geheimer Titel", "+52.5200", "Lavf", "JFIF")) assertFalse(word, got.tells(word))
        assertArrayEquals(got, clean(got)!!.second)
        val note = "TAG".toByteArray() + "Geheimer Titel".toByteArray().copyOf(125)
        assertArrayEquals("ein alter Zettel dahinter bleibt weg", got, clean(flac + note)!!.second)
    }

    @Test fun flacThatDoesNotAddUpIsAskedAbout() {
        unclear("beschädigt", flac.copyOf().also { it[it.size - 200] = (it[it.size - 200] + 1).toByte() })
        unclear("abgeschnitten", flac.copyOf(flac.size - 50))
        unclear("Fremdes dahinter", flac + "Geheimer Titel".toByteArray())
        unclear("zwei Dateien", flac + flac)
    }

    @Test fun whatIsNoneOfThemIsLeftToOthers() {
        assertNull(clean(ByteArray(8)))
        assertNull(clean("Nur Text, kein Ton, aber lang genug dafür".toByteArray()))
        assertNull(clean(ByteArray(4000) { if (it % 7 == 0) -1 else it.toByte() }))
    }
}
