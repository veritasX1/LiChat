package io.github.veritasx1.lichat.core

import android.system.ErrnoException
import android.system.OsConstants

/*
 * What the screens say about an error that does not come from LiChat itself (5c5a0aab): a cause and a way on, never the system's own words. The twin of
 * linux/lichat/fehlertext.py.
 */

const val UNKNOWN_TROUBLE = "Das hat nicht geklappt. Bitte versuch es noch einmal."
const val NO_SPACE = "Auf diesem Handy ist kein Platz mehr frei. Lösch etwas und versuch es noch einmal."
const val NO_MEMORY = "Dafür reicht der Arbeitsspeicher dieses Handys gerade nicht. Schließ andere Apps und versuch es noch einmal."
const val NO_RIGHTS = "LiChat hat darauf keinen Zugriff. Wähl die Datei noch einmal aus oder nimm eine andere."
const val NOT_ALLOWED = "Darauf hat LiChat keinen Zugriff. Sieh in den Android-Einstellungen nach, ob es erlaubt ist."
const val FILE_GONE = "Die Datei ist nicht mehr da. Vielleicht wurde sie verschoben oder gelöscht. Sieh nach, ob es sie noch gibt, und versuch es noch einmal."
const val FILE_TROUBLE = "Die Datei lässt sich gerade nicht lesen oder schreiben. Versuch es noch einmal oder nimm eine andere."

const val ACCOUNT_RESTART = "Starte dein Handy neu und öffne LiChat noch einmal. Lösch LiChat dabei nicht. Ohne Sicherung wäre dein Account dann weg."
const val ACCOUNT_DAMAGED = "Eine Datei deines Accounts lässt sich nicht lesen. Starte dein Handy neu und öffne LiChat noch einmal. " +
    "Lösch LiChat nur, wenn du eine Sicherung und ihren Sicherungscode hast. Ohne Sicherung wäre dein Account dann weg."

private fun causes(e: Throwable) = generateSequence(e) { it.cause }.take(8)
/** The number the system gave, wherever it is packed in. */
private fun number(e: Throwable) = causes(e).filterIsInstance<ErrnoException>().firstOrNull()?.errno

private val ROOM = setOf(OsConstants.ENOSPC, OsConstants.EDQUOT)
private val RIGHTS = setOf(OsConstants.EACCES, OsConstants.EPERM, OsConstants.EROFS)

/** The server sent a key (null: for a device of mine) that is not the one its own list names, or none at all: never advised to go past it. */
fun wrongKey(name: String?) = "${name ?: "Dein Gerät"} wurde nicht hinzugefügt. Der Schlüssel, den der Server dafür geschickt hat, stimmt nicht. " +
    "Versuch es später noch einmal. Bleibt es dabei, frag, wer den Server betreibt."
fun noKeyLeft(name: String?) = if (name == null) "Dein anderes Gerät lässt sich gerade nicht hinzufügen. Öffne dort LiChat einmal und versuch es dann noch einmal."
    else "$name lässt sich gerade nicht hinzufügen. Bitte $name, LiChat einmal zu öffnen, und versuch es dann noch einmal."
const val NOT_SAVED = "LiChat konnte gerade nicht speichern. Versuch es noch einmal. Bleibt es dabei, starte dein Handy neu."
const val STICKER_BROKEN = "Diese Datei ist beschädigt oder LiChat kann sie nicht lesen. Nimm eine andere."
private val STICKER_INSIDE = Regex("^(?!Signal).*(kaputt|unvollständig|ohne Bild$|zu aufwendig)|^Kein Bild$")

/** One sentence at least, always. */
fun saidOf(e: Throwable): String = when (e) {
    is StickerException -> e.message?.let { if (STICKER_INSIDE.containsMatchIn(it)) STICKER_BROKEN else it } ?: UNKNOWN_TROUBLE
    is LiChatException -> e.message ?: UNKNOWN_TROUBLE
    is OutOfMemoryError -> NO_MEMORY
    is SecurityException -> NOT_ALLOWED          // a permission taken away, not only files
    is java.io.IOException -> when {
        // first: their numbers are not those of files
        e is java.net.UnknownHostException -> NO_HOST
        e is javax.net.ssl.SSLException -> NO_TLS
        e is java.net.SocketException || e is java.net.SocketTimeoutException -> NO_WAY
        number(e) in ROOM -> NO_SPACE
        number(e) in RIGHTS -> NO_RIGHTS
        number(e) == OsConstants.ENOENT || number(e) == null && e is java.io.FileNotFoundException -> FILE_GONE
        else -> FILE_TROUBLE
    }
    else -> UNKNOWN_TROUBLE
}

/** Why the account that is there does not open, and what helps. */
fun notOpened(e: Throwable): String = when {
    e is OutOfMemoryError -> NO_MEMORY
    number(e) in ROOM -> NO_SPACE
    e is LiChatException && e.message == SHUT -> ACCOUNT_RESTART          // the phone does not give the key just now: nothing is broken
    // a file is there, but not what it should be; the key store refusing for a moment looks different (GeneralSecurityException)
    e is LiChatException || e is org.json.JSONException || e is javax.crypto.AEADBadTagException || e is java.io.FileNotFoundException -> ACCOUNT_DAMAGED
    else -> ACCOUNT_RESTART
}
