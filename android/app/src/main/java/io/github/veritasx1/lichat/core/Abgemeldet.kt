package io.github.veritasx1.lichat.core

import java.io.File

/** The server does not know this device any more (81ffc9ff): a backup came back elsewhere, or somebody took it out of the list. Word for word as on Ubuntu. */
const val SIGNED_OUT = "LiChat ist auf diesem Gerät abgemeldet, zum Beispiel weil du deine Sicherung auf einem anderen Gerät zurückgespielt hast. Deine Nachrichten kannst du hier weiter lesen."

/** One no can be a mistake, two in a row are a sign-out. Nothing is ever deleted for it: a server may err, or lie. Kept in a file of its own beside the
 *  account, so it never travels in a backup or to a device that is linked. */
class SignedOut(private val folder: File) {
    private val file = File(folder, "abgemeldet")
    @Volatile private var once = false
    @Volatile var now = file.exists(); private set

    /** What to say about an [error] while fetching; null: nothing yet, it is asked once more. */
    fun said(error: Exception): String? {
        if (error is LiChatException && error.status == 401 && !File(folder, MARK).exists()) {          // while the account is being deleted that has words of its own
            if (!once && !now) { once = true; return null }
            if (!now) { now = true; runCatching { file.writeText("") } }
        } else if (!now) once = false
        return if (now) SIGNED_OUT else (error as? LiChatException)?.message ?: "Verbindung unterbrochen – neuer Versuch"
    }

    /** The server answered as it does to its own. */
    fun over() { once = false; if (now) { now = false; file.delete() } }

    companion object { const val PAUSE = 15 * 60_000L }
}
