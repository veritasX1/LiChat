package io.github.veritasx1.lichat.core

import java.io.File

/** A link into a group or to a contact, but no LiChat account yet (3f42b407): it waits on this device only, until there is one – an invitation may
 *  take days. Only the last one. The twin of gruppenlink_view.py; the words are the same. */
class WaitingLink(private val folder: File) {
    data class Named(val group: Boolean, val title: String) {
        val text get() = NEEDS_ACCOUNT + if (group) "Nach dem Anmelden siehst du die Gruppe von selbst." else "Nach dem Anmelden kannst du die Person hinzufügen."
        val noInvitation get() = (if (group) "Das ist ein Gruppenlink, keine Einladung zu LiChat. " else "Das ist ein Kontakt, keine Einladung zu LiChat. ") + text
    }

    private val file get() = File(folder, "wartender-link.txt")

    fun keep(text: String) { runCatching { folder.mkdirs(); val next = File(folder, "wartender-link.neu"); next.writeText(text.trim()); next.renameTo(file) } }
    fun forget() { file.delete() }

    /** The link as it came, or null. */
    fun kept(now: Long = System.currentTimeMillis()): String? {
        if (!file.exists()) return null
        runCatching { file.readText() }.getOrNull()?.takeIf { now - file.lastModified() < KEEP_MS && named(it) != null }?.let { return it }
        forget(); return null
    }

    companion object {
        private const val NEEDS_ACCOUNT = "Dafür brauchst du einen LiChat-Account. Bitte die Person, die dir den Link geschickt hat, um eine Einladung. "
        const val UNKNOWN = "Der Link ist unvollständig, oder LiChat kennt ihn nicht."
        const val KEEP_MS = 30L * 86_400_000

        /** Whose or which, of a link that needs an account and can wait for one; null for anything else. */
        fun named(text: String): Named? = groupInvited(text)?.let { Named(true, invitedWords(it)) } ?: contactName(text)?.let { Named(false, "Kontakt „$it“") }

        /** Opened with LiChat, but nothing it knows. */
        fun broken(text: String) = Regex("^lichat://(gruppe|kontakt|einladung|koppeln)\\b").containsMatchIn(text) && named(text) == null &&
            Account.parseInviteUri(text) == null && Account.parseLinkUri(text) == null
    }
}
