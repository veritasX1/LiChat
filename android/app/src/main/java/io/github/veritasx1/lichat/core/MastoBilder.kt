package io.github.veritasx1.lichat.core

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.Socket
import java.net.URI
import java.security.SecureRandom
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLSocketFactory

/*
 * Pictures over one's own Mastodon account (3f187e40, docs/MASTODON-SCHNITTSTELLE.md, 12): what may be loaded and from where, kept sealed on
 * this device, and sent. The twin of linux/lichat/masto_bilder.py.
 */

/** A photo as it may leave the phone: at most 2048 px, written anew, so nothing of the file (place, camera, time, comments) is left. Only [of] makes one. */
class MastoPhoto private constructor(val jpeg: ByteArray, val alt: String) {
    fun saying(words: String) = MastoPhoto(jpeg, words)
    internal fun kept() = JSONObject().put("bild", java.util.Base64.getEncoder().encodeToString(jpeg)).put("alt", alt)
    companion object {
        fun of(source: ByteArray, alt: String = "") = MastoPhoto(Pictures.photo(source).first, alt)
        internal fun kept(o: JSONObject) = MastoPhoto(java.util.Base64.getDecoder().decode(o.getString("bild")), o.optString("alt"))
    }
}

/** The provider is still working on a picture: nothing is wrong, it only takes long. */
internal class MastoNotReady : Exception()

internal object MastoBilder {
    const val BYTES_MAX = 16 shl 20
    private const val PIXELS_MAX = 40_000_000L
    var loadMs = 60_000L
    private val watch = java.util.concurrent.Executors.newSingleThreadScheduledExecutor { Thread(it, "lichat-bilder").apply { isDaemon = true } }
    var readyMs = 60_000L; var askMs = 1_000L          // the tests are in a hurry
    private val HOME = Regex("(^|\\.)(local|localhost|internal|intranet|lan|home|corp|private|home\\.arpa|fritz\\.box)$")
    private val HOST = Regex("(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")

    /** The computer of an address, or null when LiChat goes nowhere near it: only https on the usual port, only a name in the internet. */
    private fun hostOf(url: String): String? {
        val at = runCatching { URI(url) }.getOrNull() ?: return null
        val host = at.host?.lowercase() ?: return null
        return host.takeIf { at.scheme == "https" && at.port in setOf(-1, 443) && at.rawAuthority?.contains('@') == false && HOST.matches(it) && !HOME.containsMatchIn(it) }
    }

    /**
     * The address of the small picture, or null: then it stays a link. The provider names its own copy in „url“ and „preview_url“, perhaps on a
     * computer of its own (files.…); where that is the one of „remote_url“, the other person's provider would learn who looks.
     */
    fun loadable(attachment: JSONObject): String? {
        val url = attachment.words("url"); val small = attachment.words("preview_url").ifEmpty { url }; val remote = attachment.words("remote_url")
        val hosts = listOf(hostOf(url) ?: return null, hostOf(small) ?: return null)
        if (remote.isEmpty()) return small
        val far = runCatching { URI(remote).host }.getOrNull()?.lowercase() ?: return null
        return small.takeIf { far !in hosts }
    }

    fun sizeOf(attachment: JSONObject): Pair<Int, Int>? {
        val size = attachment.optJSONObject("meta")?.optJSONObject("original") ?: return null
        val wide = size.opt("width") as? Int ?: return null; val high = size.opt("height") as? Int ?: return null
        return (wide to high).takeIf { wide in 1..100_000 && high in 1..100_000 }
    }

    /** In the internet, not this device and not the network at home. */
    fun public(address: InetAddress): Boolean {
        val b = address.address.map { it.toInt() and 0xFF }
        fun four(a: Int, b: Int, c: Int) = !(a == 0 || a == 10 || a == 127 || a >= 224 || a == 100 && b in 64..127 || a == 169 && b == 254 || a == 172 && b in 16..31 || a == 192 && b == 168 ||
            a == 192 && b == 0 && c in setOf(0, 2) || a == 198 && b in 18..19 || a == 198 && b == 51 && c == 100 || a == 203 && b == 0 && c == 113)
        if (b.size == 4) return four(b[0], b[1], b[2])
        // A phone with IPv6 only reaches the old internet through 64:ff9b::/96: what counts is the address inside.
        if (b.subList(0, 12) == listOf(0, 0x64, 0xFF, 0x9B, 0, 0, 0, 0, 0, 0, 0, 0)) return four(b[12], b[13], b[14])
        return b[0] in 0x20..0x3F && !(b[0] == 0x20 && b[1] == 0x02) && !(b[0] == 0x20 && b[1] == 0x01 && (b[2] == 0x0D && b[3] == 0xB8 || b[2] < 2))
    }

    /** Looks once more at the computer that is really there, before a single byte goes to it: a name can lead somewhere else a moment later. */
    private class OnlyPublic(private val real: SSLSocketFactory) : SSLSocketFactory() {
        private fun no(): Nothing = throw java.io.IOException("Keine Adresse im Internet")
        override fun getDefaultCipherSuites(): Array<String> = real.defaultCipherSuites
        override fun getSupportedCipherSuites(): Array<String> = real.supportedCipherSuites
        override fun createSocket(there: Socket, host: String, port: Int, close: Boolean): Socket { if (!public(there.inetAddress)) no(); return real.createSocket(there, host, port, close) }
        override fun createSocket(host: String, port: Int): Socket = no()
        override fun createSocket(host: String, port: Int, local: InetAddress, localPort: Int): Socket = no()
        override fun createSocket(host: InetAddress, port: Int): Socket = no()
        override fun createSocket(host: InetAddress, port: Int, local: InetAddress, localPort: Int): Socket = no()
    }

    private val loader = java.util.concurrent.Executors.newCachedThreadPool { Thread(it, "LiChat-Mastobild").apply { isDaemon = true } }

    /** The bytes at [url]: without a key, without following anywhere, at most 16 MB in a minute. Whatever the connection does, nobody waits
     *  longer: disconnect() alone can be in vain. */
    fun download(url: String): ByteArray {
        val task = loader.submit(java.util.concurrent.Callable { load(url) })
        return try { task.get(loadMs + 1_000, java.util.concurrent.TimeUnit.MILLISECONDS) }
            catch (e: java.util.concurrent.ExecutionException) { throw (e.cause as? LiChatException) ?: LiChatException("Das Bild lässt sich gerade nicht laden.") }
            catch (_: java.util.concurrent.TimeoutException) { throw LiChatException("Das Bild lässt sich gerade nicht laden.") }
    }

    private fun load(url: String): ByteArray {
        val at = URI(url); val stand = MastoWire.stand[at.host]
        try {
            val target = if (stand != null) URI(stand + at.rawPath).toURL() else at.toURL()
            val connection = (target.openConnection() as HttpURLConnection).apply {
                connectTimeout = 15_000; readTimeout = 20_000; instanceFollowRedirects = false
                setRequestProperty("Accept", "image/*"); setRequestProperty("User-Agent", "LiChat")
            }
            // Through a proxy it is the proxy that connects, and the name is all there is to look at.
            val direct = java.net.ProxySelector.getDefault()?.select(at).orEmpty().all { it.type() == java.net.Proxy.Type.DIRECT }
            if (stand == null && direct) {
                if (InetAddress.getAllByName(at.host).any { !public(it) }) throw java.io.IOException("Keine Adresse im Internet")
                (connection as HttpsURLConnection).let { it.sslSocketFactory = OnlyPublic(it.sslSocketFactory) }
            }
            // All of it within a minute, however slowly the bytes drip in, the head of the answer too.
            val until = System.nanoTime() + loadMs * 1_000_000
            // again and again: one disconnect() can be in vain, while the connection is only being made or is made a second time
            val end = watch.scheduleWithFixedDelay({ runCatching { connection.disconnect() } }, loadMs, 500, java.util.concurrent.TimeUnit.MILLISECONDS)
            try {
                if (connection.responseCode != 200) throw java.io.IOException("${connection.responseCode}")
                val out = ByteArrayOutputStream(); val piece = ByteArray(64 * 1024)
                connection.inputStream.use { while (true) {
                    val n = it.read(piece); if (n < 0) break
                    out.write(piece, 0, n)
                    if (System.nanoTime() > until) throw java.io.IOException("zu langsam")
                    if (out.size() > BYTES_MAX) throw LiChatException("Das Bild ist zu groß.")
                } }
                if (System.nanoTime() > until) throw java.io.IOException("zu langsam")
                return out.toByteArray()
            } finally { end.cancel(false); connection.disconnect() }
        } catch (e: LiChatException) { throw e } catch (_: Exception) { throw LiChatException("Das Bild lässt sich gerade nicht laden.") }
    }

    /**
     * What a stranger's picture becomes before anything shows it: read by its content, not by what the answer calls it, its size looked at before
     * unpacking, and written anew as a JPEG of our own.
     */
    fun madeSafe(data: ByteArray): ByteArray {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(data, 0, data.size, bounds)
        if (bounds.outWidth <= 0 || bounds.outMimeType !in setOf("image/jpeg", "image/png", "image/webp", "image/gif")) throw LiChatException("Das Bild lässt sich nicht lesen.")
        if (bounds.outWidth.toLong() * bounds.outHeight > PIXELS_MAX || maxOf(bounds.outWidth, bounds.outHeight) > 30_000) throw LiChatException("Das Bild ist zu groß.")
        val read = try { Pictures.upright(data, Pictures.PHOTO_PX) } catch (_: Exception) { throw LiChatException("Das Bild lässt sich nicht lesen.") } catch (_: OutOfMemoryError) { throw LiChatException("Das Bild ist zu groß.") }
        val shown = if (!read.hasAlpha()) read else Bitmap.createBitmap(read.width, read.height, Bitmap.Config.ARGB_8888).also { Canvas(it).apply { drawColor(Color.WHITE); drawBitmap(read, 0f, 0f, null) } }
        return Pictures.encode(Pictures.fit(shown, Pictures.PHOTO_PX))
    }

    /** multipart/form-data with the picture and its words → (type, bytes). */
    fun form(jpeg: ByteArray, alt: String): Pair<String, ByteArray> {
        val mark = ByteArray(16).also { SecureRandom().nextBytes(it) }.hex(); val out = ByteArrayOutputStream()
        fun part(head: String, data: ByteArray) { out.write("--$mark\r\nContent-Disposition: form-data; $head\r\n\r\n".toByteArray()); out.write(data); out.write("\r\n".toByteArray()) }
        part("name=\"file\"; filename=\"bild.jpg\"\r\nContent-Type: image/jpeg", jpeg)
        if (alt.isNotEmpty()) part("name=\"description\"", alt.toByteArray())
        out.write("--$mark--\r\n".toByteArray())
        return "multipart/form-data; boundary=$mark" to out.toByteArray()
    }
}

/** The pictures of one account on this device, each sealed on its own. [needed]: names that are nowhere else and must not go. */
internal class MastoAblage(home: File, private val key: ByteArray, private val needed: () -> Set<String>) {
    private val folder = File(home, "bilder")
    companion object { private val MAGIC = "LICHATM4".toByteArray(); var most = 200L shl 20 }

    private fun digest(name: String) = java.security.MessageDigest.getInstance("SHA-256").digest(name.toByteArray())
    private fun place(name: String) = File(folder, digest(name).hex().take(32) + ".bin")
    private fun sign(name: String) = MAGIC + digest(name)
    fun has(name: String) = place(name).exists()
    fun drop(name: String) { if (name.isNotEmpty()) place(name).delete() }

    @Synchronized
    fun keep(name: String, data: ByteArray) {
        folder.mkdirs()
        writePrivate(place(name), seal(key, sign(name), data))
        val stay = needed().mapTo(mutableSetOf(place(name).name)) { place(it).name }
        val files = folder.listFiles().orEmpty().filter { it.name.endsWith(".bin") }
        var over = files.sumOf { it.length() } - most
        for (old in files.filter { it.name !in stay }.sortedBy { it.lastModified() }) { if (over <= 0) break; over -= old.length(); old.delete() }          // it can be loaded again
    }

    fun kept(name: String): ByteArray? {
        val at = place(name).takeIf { it.exists() } ?: return null
        return runCatching { unseal(key, sign(name), at.readBytes()) }.getOrNull()?.also { at.setLastModified(System.currentTimeMillis()) }
    }
}
