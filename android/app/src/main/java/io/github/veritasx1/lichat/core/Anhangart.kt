package io.github.veritasx1.lichat.core

/** Place, camera and time cannot be taken out of it, or LiChat cannot tell whether they are gone: the person decides (930e680d). [what]: „diesem Foto“ … */
class NotClean(val what: String) : LiChatException("LiChat kann Ort, Kamera und Uhrzeit nicht sicher aus $what entfernen.")

/** What an attachment really is, and what it is called for others (930e680d): a camera writes day and time into the name, and an app that hands over a photo may
 *  call it „application/octet-stream“ – then nothing would be taken out of it. */
object Anhangart {
    /** So many first bytes are enough for [really]. */
    const val HEAD = 64
    const val VOICE = "Sprachnachricht.m4a"
    const val ROUND = "Videonachricht.mp4"

    /** Text, not a photo: goes as a document. Whatever only claims to be one is what its bytes say. */
    private const val DRAWING = "image/svg+xml"

    fun isMedia(mime: String) = (mime.startsWith("image/") && mime != DRAWING) || mime.startsWith("video/") || mime.startsWith("audio/")

    /** The type by the first bytes, where it is a picture, a film or a sound; else what was [said]. */
    fun really(said: String?, head: ByteArray): String {
        val claimed = said?.takeIf { '/' in it } ?: "application/octet-stream"
        val seen = seen(head) ?: return claimed
        // the family counts: „image/x-adobe-dng“ is said more exactly than its bytes show
        return if (claimed != DRAWING && claimed.substringBefore('/') == seen.substringBefore('/') || isMedia(claimed) && seen in EITHER) claimed else seen
    }

    /** Film or sound, the first bytes do not tell. */
    private val EITHER = setOf("video/mp4", "video/webm", "video/ogg")

    private fun seen(b: ByteArray): String? {
        fun at(n: Int, what: String) = b.size >= n + what.length && what.indices.all { b[n + it] == what[it].code.toByte() }
        return when {
            at(0, "\u00FF\u00D8\u00FF") -> "image/jpeg"
            at(0, "\u0089PNG\r\n") -> "image/png"
            at(0, "GIF8") -> "image/gif"
            at(0, "RIFF") && at(8, "WEBP") -> "image/webp"
            at(0, "RIFF") && at(8, "AVI ") -> "video/x-msvideo"
            at(0, "RIFF") && at(8, "WAVE") -> "audio/x-wav"
            at(0, "II*\u0000") || at(0, "MM\u0000*") -> "image/tiff"          // most raw photos as well
            at(4, "ftyp") -> when { HEIF.any { at(8, it) } -> "image/heif"; at(8, "M4A") || at(8, "M4B") -> "audio/mp4"; else -> "video/mp4" }
            at(4, "moov") || at(4, "mdat") || at(4, "wide") -> "video/mp4"          // older QuickTime
            at(0, "\u001AE\u00DF\u00A3") -> "video/webm"
            at(0, "OggS") -> "video/ogg"
            at(0, "ID3") -> "audio/mpeg"
            at(0, "fLaC") -> "audio/flac"
            else -> null
        }
    }
    private val HEIF = listOf("heic", "heix", "heim", "heis", "hevc", "hevx", "mif1", "msf1", "avif", "avis")

    /** The name others see. Photos, films and sounds never keep theirs; a document does only if [names] – that is the person's choice. */
    fun name(name: String, mime: String, kind: String, names: Boolean): String {
        if (kind == "sticker" || name == VOICE || name == ROUND) return name          // LiChat's own
        val end = name.substringAfterLast('.', "").lowercase().takeIf { e -> e.length in 1..8 && e.all { it in 'a'..'z' || it in '0'..'9' } }
        fun called(stem: String, usual: String?) = (usual ?: end)?.let { "$stem.$it" } ?: stem
        return when {
            kind == "bild" || mime.startsWith("image/") && mime != "image/svg+xml" -> called("Foto", when (mime) { "image/jpeg" -> "jpg"; "image/png" -> "png"; "image/gif" -> "gif"; "image/webp" -> "webp"; else -> null })
            kind == "video" || mime.startsWith("video/") -> called("Video", "mp4".takeIf { mime == "video/mp4" })
            kind == "sprache" || mime.startsWith("audio/") -> called("Aufnahme", "m4a".takeIf { mime == "audio/mp4" })
            names -> name
            else -> called("Dokument", null)
        }
    }
}
