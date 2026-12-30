package io.github.veritasx1.lichat

import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.database.MatrixCursor
import android.graphics.Bitmap
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import androidx.test.core.app.ApplicationProvider
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.NotClean
import androidx.compose.ui.test.performClick
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.ByteArrayOutputStream
import java.io.File

/** Place, camera, time and file name of a photo or video do not go along, on no way (930e680d) – looked at in what the other side gets. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class OhneSpurenTest : WithServer() {
    /** Another app that hands over a file: its name, and a type that may be wrong. */
    class Shelf : ContentProvider() {
        override fun onCreate() = true
        override fun query(uri: Uri, p: Array<String>?, s: String?, a: Array<String>?, o: String?) = MatrixCursor(p ?: arrayOf(OpenableColumns.DISPLAY_NAME)).apply {
            addRow(columnNames.map { if (it == OpenableColumns.DISPLAY_NAME) name else if (it == OpenableColumns.SIZE) file.length() else null }.toTypedArray()) }
        override fun getType(uri: Uri): String? = type
        override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
        override fun insert(uri: Uri, v: ContentValues?): Uri? = null
        override fun delete(uri: Uri, s: String?, a: Array<String>?) = 0
        override fun update(uri: Uri, v: ContentValues?, s: String?, a: Array<String>?) = 0
        companion object { lateinit var file: File; var name = ""; var type: String? = null }
    }

    private val secret = "GEHEIMER ORT"
    private val context get() = ApplicationProvider.getApplicationContext<Context>()
    private val erika by lazy { person("erika") }
    private val max by lazy { person("max") }
    private val cid by lazy { erika.chatWith("max") }
    private fun ByteArray.has(what: String) = String(this, Charsets.ISO_8859_1).contains(what)

    private fun picture(format: Bitmap.CompressFormat) = ByteArrayOutputStream().also { Bitmap.createBitmap(64, 48, Bitmap.Config.ARGB_8888).compress(format, 90, it) }.toByteArray()
    /** A photo as a camera writes it: the place stands in the Exif part. */
    private fun photo(): ByteArray { val plain = picture(Bitmap.CompressFormat.JPEG); val exif = "Exif\u0000\u0000$secret".toByteArray(Charsets.ISO_8859_1)
        return plain.copyOf(2) + byteArrayOf(-1, 0xE1.toByte(), 0, (exif.size + 2).toByte()) + exif + plain.copyOfRange(2, plain.size) }

    private fun given(bytes: ByteArray, name: String, type: String?): Uri {
        Robolectric.setupContentProvider(Shelf::class.java, "regal"); Shelf.file = File(root, "regal").apply { writeBytes(bytes) }; Shelf.name = name; Shelf.type = type
        return Uri.parse("content://regal/1")
    }
    /** What the last message brought to the other side: what is said about it, and its bytes. */
    private fun got(): Pair<JSONObject, ByteArray> { max.fetch(); val info = max.visibleChats().flatMap { c -> max.chat(c).getJSONArray("messages").let { a -> (0 until a.length()).map(a::getJSONObject) } }.last { it.has("anhang") }.getJSONObject("anhang")
        return info to max.openAttachment(info) }

    @Test
    fun a_photo_says_nothing_beside_the_picture() {
        max; val media = Media(context); val name = "PXL_20261229_142233.jpg"; assertTrue(photo().has(secret))
        for (type in listOf("image/jpeg", "application/octet-stream", null)) for (asFile in listOf(false, true)) {
            media.send(erika, cid, given(photo(), name, type), asFile); val (info, bytes) = got()
            assertEquals("$type, as a file: $asFile", "Foto.jpg", info.getString("name")); assertFalse("$type, as a file: $asFile", bytes.has(secret)); assertEquals("image/jpeg", info.getString("mime"))
        }
        // the same from the draft
        media.send(erika, cid, photo(), name, "application/octet-stream", true); got().let { (info, bytes) -> assertEquals("Foto.jpg", info.getString("name")); assertFalse(bytes.has(secret)) }
    }

    /** Nothing leaves before the person has decided; then it goes as it is, still without its name. */
    @Test
    fun what_cannot_be_cleaned_is_asked_for() {
        max; val media = Media(context); fun messages() = erika.chat(cid).getJSONArray("messages").length()
        val clip = byteArrayOf(0, 0, 0, 24) + "ftypisom".toByteArray() + ByteArray(12) + secret.toByteArray() + ByteArray(600); val torn = photo().copyOf(60)
        for ((bytes, says, called) in listOf(Triple(clip, "diesem Video", "Video.mp4"), Triple(torn, "diesem Foto", "Foto.jpg"), Triple("ID3".toByteArray() + clip, "dieser Aufnahme", "Aufnahme.mp4")))
            for (type in listOf("video/mp4", "application/octet-stream", null).filter { says == "diesem Video" || it != "video/mp4" }) for (asFile in listOf(false, true)) {
                val before = messages(); val uri = given(bytes, "VID_20261229.mp4", type)
                assertEquals(says, assertThrows("$says $type", NotClean::class.java) { media.send(erika, cid, uri, asFile) }.what); assertEquals(before, messages())
                media.send(erika, cid, uri, asFile, anyway = true); val (info, came) = got(); assertArrayEquals(bytes, came); assertEquals(called, info.getString("name")); assertEquals("datei", info.getString("art"))
            }
        assertThrows(NotClean::class.java) { media.send(erika, cid, torn, "a.jpg", "image/jpeg", false, once = true, anyway = true) }
    }

    /** H.264 and HEVC can be looked into; of any other kind LiChat says that it does not know. */
    @Test
    fun which_films_are_known() {
        for ((codec, known) in listOf("libx264" to true, "libx265" to true, "mpeg4" to false, "libaom-av1" to false)) { val film = File(root, "$codec.mp4")
            run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=0.4:size=128x96:rate=5", "-c:v", codec, "-pix_fmt", "yuv420p", film.path); assertEquals(codec, known, io.github.veritasx1.lichat.core.Mp4.withoutMetadata(film)) }
    }

    /** Whatever name it had once: passing it on does not tell it to anybody else. */
    @Test
    fun passed_on_without_the_old_name() {
        val lena = person("lena"); max; val plain = picture(Bitmap.CompressFormat.PNG)
        erika.sendAttachment(cid, plain, "PXL_20261229_142233.png", "image/png", "bild"); val old = erika.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }; assertEquals("Foto.png", got().first.getString("name"))
        synchronized(erika.lock) { erika.findMessage(cid, old.getString("mid"))!!.getJSONObject("anhang").put("name", "PXL_20261229_142233.png") }          // from an older LiChat
        erika.forward(cid, old.getString("mid"), erika.chatWith("lena")); lena.fetch()
        val there = lena.visibleChats().map { lena.chat(it).getJSONArray("messages").toString() }.joinToString(""); assertTrue("Foto.png" in there); assertFalse("PXL_" in there)
    }

    /** Somebody else's app may not have cleaned it: a film or photo that came as it is does not go on like that. */
    @Test
    fun passed_on_is_cleaned_as_well() {
        val lena = person("lena"); max; erika.send(cid, "Hallo"); max.fetch(); val media = Media(context); val to = erika.chatWith("lena")
        fun came(bytes: ByteArray, name: String, mime: String): String { val file = File(root, "roh").apply { writeBytes(bytes) }; max.sendFile(cid, file, name, mime, "datei"); erika.fetch()
            return erika.chat(cid).getJSONArray("messages").let { it.getJSONObject(it.length() - 1) }.getString("mid") }
        fun arrived(): Pair<org.json.JSONObject, ByteArray> { lena.fetch(); val info = lena.visibleChats().flatMap { c -> lena.chat(c).getJSONArray("messages").let { a -> (0 until a.length()).map(a::getJSONObject) } }.last { it.has("anhang") }.getJSONObject("anhang"); return info to lena.openAttachment(info) }
        val from = cid; val photo = picture(Bitmap.CompressFormat.JPEG).let { it.copyOf(2) + byteArrayOf(-1, 0xE1.toByte(), 0, 12) + "Exif\u0000\u0000GEO!".toByteArray() + it.copyOfRange(2, it.size) }
        assertTrue(io.github.veritasx1.lichat.core.Pictures.noted(photo)); assertFalse(io.github.veritasx1.lichat.core.Pictures.noted(picture(Bitmap.CompressFormat.JPEG)))
        for (said in listOf("image/jpeg", "image/svg+xml", "application/pdf")) { media.passOn(erika, from, came(photo, "x.jpg", said), to); val (info, bytes) = arrived()
            assertEquals(listOf("bild", "image/jpeg", "Foto.jpg"), listOf("art", "mime", "name").map(info::getString)); assertFalse(said, "GEO!" in String(bytes, Charsets.ISO_8859_1)) }
        // LiChat cannot look into it: the person is asked, and nothing has gone out before
        val film = came("\u0000\u0000\u0000\u0018ftypisomGEO!".toByteArray(Charsets.ISO_8859_1), "film.bin", "application/octet-stream")
        for (way in listOf<() -> Unit>({ media.passOn(erika, from, film, to) }, { erika.forward(from, film, to) })) assertThrows(io.github.veritasx1.lichat.core.NotClean::class.java) { way() }
        assertTrue(lena.fetch().none { it.attachment != null }); media.passOn(erika, from, film, to, anyway = true); assertTrue("GEO!" in String(arrived().second, Charsets.ISO_8859_1))
        assertEquals("nothing left behind", 0, File(erika.folder, "klartext").listFiles().orEmpty().size)
    }

    /** A document keeps its name only if the person wants that; nothing is said about it before the choice. */
    @Test
    fun documents_as_chosen() {
        max; val pdf = "%PDF-1.4 Inhalt".toByteArray(); val media = Media(context); assertNull(erika.fileNames)
        fun sent(): String { media.send(erika, cid, given(pdf, "Kündigung Max.PDF", "application/pdf"), true); val (info, bytes) = got(); assertArrayEquals(pdf, bytes); return info.getString("name") }
        assertEquals("Dokument.pdf", sent()); erika.fileNames = true; assertEquals("Kündigung Max.PDF", sent()); erika.fileNames = false; assertEquals("Dokument.pdf", sent())
        assertEquals(false, Account(erika.folder, io.github.veritasx1.lichat.core.KeyVault.Plain.load(erika.folder)!!).fileNames)
    }

    /** The status goes its own way to the others. */
    @Test
    fun status_and_profile_picture() {
        val out = io.github.veritasx1.lichat.core.Pictures.photo(photo()).first; assertFalse(out.has(secret)); assertFalse(io.github.veritasx1.lichat.core.Pictures.withoutMetadata(photo()).has(secret))
        for (quality in listOf(false, true)) assertFalse(io.github.veritasx1.lichat.core.Pictures.photo(photo(), hoch = quality).first.has(secret))
        assertFalse(io.github.veritasx1.lichat.core.Pictures.prepare(photo()).has(secret))
    }

    @get:org.junit.Rule val compose = androidx.compose.ui.test.junit4.createComposeRule()
    @Test
    fun the_question() {
        var said = ""; compose.setContent { androidx.compose.runtime.CompositionLocalProvider(io.github.veritasx1.lichat.ui.LocalPalette provides io.github.veritasx1.lichat.ui.Palette(false)) {
            io.github.veritasx1.lichat.ui.TrotzdemSenden("diesem Video", "Kegeln", { said += "nein " }) { said += "ja" } } }
        System.getProperty("lichat.shots")?.let { com.github.takahirom.roborazzi.captureScreenRoboImage("$it/trotzdem.png") }
        for (label in listOf("Nicht senden", "Trotzdem senden")) compose.onNode(androidx.compose.ui.test.hasText(label)).performClick(); assertEquals("nein ja", said)
    }

    @Test
    fun saved_photos_do_not_share_a_name() {
        val names = List(20) { io.github.veritasx1.lichat.ui.gesichert(JSONObject().put("name", "Foto.png")) }; assertEquals(20, names.toSet().size); assertTrue(names.all { it.endsWith(".png") })
    }

    private fun run(vararg command: String): String = ProcessBuilder(*command).redirectErrorStream(true).start().let { p -> p.inputStream.bufferedReader().readText().also { assertEquals(it, 0, p.waitFor()) } }

    /** Time and model between the pictures themselves, as some cameras write them. Afterwards the film still plays, picture for picture. */
    @Test
    fun a_film_keeps_no_notes_inside_its_pictures() {
        for ((codec, order) in listOf("libx264" to "+faststart", "libx264" to "0", "libx265" to "+faststart", "libx265" to "0")) {
            val raw = File(root, "roh.mkv"); val film = File(root, "film.mp4"); val note = "17ee8c60f84d11d98cd60800200c9a66+$secret"
            run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=2:size=128x96:rate=10", "-f", "lavfi", "-i", "sine=duration=2", "-c:v", codec, "-pix_fmt", "yuv420p",
                *(if (codec == "libx265") arrayOf("-x265-params", "log-level=none") else emptyArray()), "-c:a", "aac", raw.path)
            run("ffmpeg", "-v", "error", "-y", "-i", raw.path, "-c", "copy", *(if (codec == "libx264") arrayOf("-bsf:v", "h264_metadata=sei_user_data=$note") else arrayOf("-tag:v", "hvc1")), "-movflags", order, film.path)
            val marks = if (codec == "libx264") listOf(secret, "x264 - core") else listOf("x265 (build"); val before = film.readBytes(); for (mark in marks) assertTrue("$codec $mark", before.has(mark))
            fun pictures(f: File) = run("ffmpeg", "-v", "error", "-i", f.path, "-f", "framemd5", "-").lines().filter { !it.startsWith("#") }
            val wanted = pictures(film); val inMemory = File(root, "speicher.mp4").apply { writeBytes(io.github.veritasx1.lichat.core.Mp4.withoutMetadata(before)) }
            io.github.veritasx1.lichat.core.Mp4.withoutMetadata(film)
            for (out in listOf(film, inMemory)) { for (mark in marks) assertFalse("$codec $order ${out.name}: $mark", out.readBytes().has(mark)); assertEquals("$codec $order ${out.name}", wanted, pictures(out)) }
        }
    }
}
