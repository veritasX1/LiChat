package io.github.veritasx1.lichat.core

import org.json.JSONObject
import java.io.File

private const val WAY = "/v1/konto/loeschen"
internal const val MARK = "konto-loeschen"          // „begonnen“: the server was asked for it; „fertig“: it is gone there, now everything here

private const val STILL_THERE = "Keine Verbindung zum Server. Dein Account besteht noch. Versuch es später noch einmal."
private const val PARTLY = "Keine Verbindung zum Server. Dein Account besteht noch, aber Gespräche hat LiChat schon verlassen. Versuch es später noch einmal."
private const val UNCLEAR = "Die Verbindung ist abgebrochen. Deine Gespräche hat LiChat schon verlassen, und dein Account ist vielleicht schon gelöscht. Versuch es noch einmal."

/** Without the name the server deletes nothing: 400 is a yes. → is the account still there? */
private fun Account.asks(): Boolean {
    try { server.call("POST", WAY, JSONObject()) } catch (e: LiChatException) {
        if (e.status == 404) throw LiChatException("Dein Server kann das noch nicht. Bitte den Betreiber um das neueste Update.", status = 404)
        if (e.status == 401 && File(folder, MARK).exists()) return false          // it went the last time, only the answer never came
        if (e.status != 400) throw e
    }
    return true
}

/** The own account for good (0dfe02d9), the twin of linux/lichat/konto.py: asked first whether the server can do that, then the goodbye in every
 *  conversation, so nobody writes to somebody who is gone and no group is left without an administrator, then the server forgets it. What this
 *  device keeps goes afterwards: the app is emptied as a whole (MainActivity). Fails before anything has happened, or with the account still there. */
fun Account.deleteForGood() {
    val mark = File(folder, MARK)
    fun left() = synchronized(lock) { chats.keys().asSequence().count { chat(it).optString("removed") == username } }
    val before = left()
    try { goodbye(mark) } catch (e: LiChatException) {          // nothing is tried again by itself here, unlike everywhere else
        throw if (e.status != 0) e else LiChatException(if (mark.exists() && e.message != STILL_THERE) UNCLEAR else if (left() > before) PARTLY else STILL_THERE)
    }
    mark.writeText("fertig")
}

private fun Account.goodbye(mark: File) {
    if (asks()) {
        val mine = synchronized(lock) {
            chats.keys().asSequence().toList().filter { !fedi.isFedi(it) && chat(it).optString("removed").isEmpty() && !chat(it).optBoolean("intern") && it != NOTES && members(it).any { name -> name != username } }
        }
        for (cid in mine) try { leave(cid) } catch (e: LiChatException) {
            if (e.status == 429) throw e          // too much at once: the next time goes on where this one stopped
            if (e.status == 0) asks()             // no way to the server: ends here, with the account still there
        } catch (e: uniffi.lichat_core.CoreException) { }          // one that is damaged keeps nobody here
        mark.writeText("begonnen")
        try { server.call("POST", WAY, JSONObject().put("name", username)) } catch (e: LiChatException) {
            if (e.status != 0) { mark.delete(); throw e }
            if (asks()) throw LiChatException(STILL_THERE)          // was it only the answer that got lost?
        }
    }
}

/** At the start: the account is gone, but LiChat was ended before everything here was. */
fun accountGone(folder: File) = runCatching { File(folder, MARK).readText() == "fertig" }.getOrDefault(false)
