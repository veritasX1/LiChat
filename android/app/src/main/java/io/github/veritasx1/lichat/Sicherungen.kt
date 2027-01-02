package io.github.veritasx1.lichat

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import android.system.Os
import android.system.OsConstants
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.BackupFile
import io.github.veritasx1.lichat.core.BackupFolder
import io.github.veritasx1.lichat.core.Backups
import io.github.veritasx1.lichat.core.KeyVault
import java.io.File
import java.io.FileNotFoundException

/** A file from Android's file dialog. */
class ChosenFile(private val context: Context, val uri: Uri) : BackupFile {
    private fun <T> asked(column: String, read: (android.database.Cursor) -> T): T? = runCatching {
        context.contentResolver.query(uri, arrayOf(column), null, null, null)?.use { if (it.moveToFirst() && !it.isNull(0)) read(it) else null } }.getOrNull()
    override val name: String get() = asked(OpenableColumns.DISPLAY_NAME) { it.getString(0) }.orEmpty()
    override val size: Long get() = asked(OpenableColumns.SIZE) { it.getLong(0) } ?: 0

    override fun write(): Int = (context.contentResolver.openFileDescriptor(uri, "w") ?: throw FileNotFoundException(name)).detachFd()

    /** One that comes over a pipe (some storage apps) cannot be searched in: through LiChat's cache, gone from there once it is open. */
    override fun read(): Int {
        val direct = context.contentResolver.openFileDescriptor(uri, "r") ?: throw FileNotFoundException(name)
        if (runCatching { Os.lseek(direct.fileDescriptor, 0, OsConstants.SEEK_SET) }.isSuccess) return direct.detachFd()
        val copy = File.createTempFile("sicherung", null, context.cacheDir)
        try {
            android.os.ParcelFileDescriptor.AutoCloseInputStream(direct).use { from -> copy.outputStream().use { from.copyTo(it) } }
            return android.os.ParcelFileDescriptor.open(copy, android.os.ParcelFileDescriptor.MODE_READ_ONLY).detachFd()
        } finally { copy.delete() }
    }

    override fun delete() { DocumentsContract.deleteDocument(context.contentResolver, uri) }
}

/** A folder from Android's file dialog, for good. */
class ChosenFolder(private val context: Context, private val tree: Uri) : BackupFolder {
    private val id = DocumentsContract.getTreeDocumentId(tree)
    private val here = DocumentsContract.buildDocumentUriUsingTree(tree, id)
    val name: String? get() = ChosenFile(context, here).name.ifEmpty { null }
    override val there: Boolean get() = name != null
    override fun files(): List<BackupFile> = context.contentResolver.query(DocumentsContract.buildChildDocumentsUriUsingTree(tree, id),
        arrayOf(DocumentsContract.Document.COLUMN_DOCUMENT_ID, DocumentsContract.Document.COLUMN_MIME_TYPE), null, null, null)?.use { c ->
        generateSequence { if (c.moveToNext()) c.getString(0) to c.getString(1) else null }.toList()
    }.orEmpty().filter { it.second != DocumentsContract.Document.MIME_TYPE_DIR }.map { ChosenFile(context, DocumentsContract.buildDocumentUriUsingTree(tree, it.first)) }
    override fun create(name: String): BackupFile =
        ChosenFile(context, DocumentsContract.createDocument(context.contentResolver, here, "application/octet-stream", name) ?: throw FileNotFoundException(name))
}

/** What goes on with the backup (core/Sicherung.kt) outside of any screen: it outlives turning the phone and the app lock. */
object Sicherungen {
    /** Where the dialog for the folder opens: Android gives nobody the very top, where it would begin. */
    val START: Uri = DocumentsContract.buildDocumentUri("com.android.externalstorage.documents", "primary:Documents")
    private const val CHANNEL = "hinweise"
    private const val LATE = 41
    private const val OTHER = 42
    private const val DEVICES = 43

    enum class Doing { Nothing, Writing, Restoring, Adding }
    var doing by mutableStateOf(Doing.Nothing); private set
    var progress by mutableStateOf(0f); private set
    var problem by mutableStateOf<String?>(null)
    /** What went well, to be said once. */
    var done by mutableStateOf<String?>(null)
    /** A new code while it is shown; kept nowhere. */
    var code by mutableStateOf<Backups.Companion.Code?>(null)
    /** The file chosen to be read. */
    var file by mutableStateOf<ChosenFile?>(null)
    /** An account that has just come out of a backup, for the screen to take over. */
    var restored by mutableStateOf<Account?>(null)

    /** The server's list of my devices does not go with the file: the person chooses. With what was typed, for going on. */
    var differs by mutableStateOf<Pair<io.github.veritasx1.lichat.core.ListsDiffer, String>?>(null)

    fun forget() { differs = null; code = null; file = null; problem = null; done = null }

    private fun begin(what: Doing): Boolean = synchronized(this) {
        if (doing != Doing.Nothing) return false
        doing = what; progress = 0f; problem = null; done = null
        true
    }

    private fun run(what: Doing, job: () -> Unit, after: () -> Unit) {
        if (!begin(what)) return
        waitWork(job) { _, error -> doing = Doing.Nothing; problem = error; Hub.changed(); if (error == null) after() }
    }

    fun folder(context: Context, account: Account): ChosenFolder? = account.backups.set?.optString("ordner")?.let { runCatching { ChosenFolder(context, Uri.parse(it)) }.getOrNull() }

    /** The folder was chosen: with the code on the screen the backup is set up, else only the place changes. A first one is made at once. */
    fun chosen(context: Context, account: Account, tree: Uri) {
        runCatching { context.contentResolver.takePersistableUriPermission(tree, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION) }
        val new = code
        val before = account.backups.set
        if (new == null && before == null) return
        account.backups.set(tree.toString(), new?.key, new?.salt, before?.optBoolean("anhaenge", true) ?: true)
        code = null
        before?.optString("ordner")?.takeIf { it != tree.toString() }?.let { release(context, it) }
        now(context, account)
    }

    private fun release(context: Context, old: String) {
        runCatching { context.contentResolver.releasePersistableUriPermission(Uri.parse(old), Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION) }
    }

    fun off(context: Context, account: Account) {
        val old = account.backups.set?.optString("ordner")
        account.backups.set(null)
        old?.let { release(context, it) }
        cancel(context, LATE)
        Hub.changed()
    }

    private fun make(context: Context, account: Account) {
        account.backups.backUp(folder(context, account) ?: throw io.github.veritasx1.lichat.core.LiChatException("Der Ordner für die Sicherung ist nicht da")) { progress = it }
        cancel(context, LATE)
    }

    fun now(context: Context, account: Account) = run(Doing.Writing, { make(context, account) }) { done = "Die Sicherung ist fertig." }

    fun addHistory(account: Account, source: ChosenFile, typed: String) {
        var count = 0
        run(Doing.Adding, { count = account.backups.addHistory(source, typed) { progress = it } }) {
            file = null
            done = when (count) { 0 -> "Es war schon alles da."; 1 -> "1 Nachricht ist dazugekommen."; else -> "$count Nachrichten sind dazugekommen." }
        }
    }

    fun restore(context: Context, vault: KeyVault, source: ChosenFile, typed: String, alone: Boolean = false) {
        var account: Account? = null; var other: io.github.veritasx1.lichat.core.ListsDiffer? = null
        run(Doing.Restoring, {
            try { account = Backups.comeBack(Hub.folder(context), source, typed, { progress = it }, alone) { vault.create(Hub.folder(context)) } }
            catch (e: io.github.veritasx1.lichat.core.ListsDiffer) { other = e }
        }) { if (account != null) { file = null; restored = account } else differs = other?.let { it to typed } }
    }

    /** From the service, every now and then: one a day, over Wi-Fi only. Not possible for three days: said once. */
    fun look(context: Context, account: Account) {
        if (account.backups.due(every = BuildConfig.SICHERUNG_ALLE_S) && unmetered(context) && !Hub.busy && begin(Doing.Writing)) try { make(context, account) }
            catch (e: Exception) { problem = plainly(e) }
            finally { doing = Doing.Nothing; Hub.changed() }
        val late = account.backups.late() ?: return
        val prefs = context.getSharedPreferences("einstellungen", Context.MODE_PRIVATE)
        if (prefs.getLong("sicherung_gesagt", 0) == late) return
        prefs.edit().putLong("sicherung_gesagt", late).apply()
        say(context, LATE, "Keine neue Sicherung", "Seit ${day(late)} ist keine gelungen. ${problem ?: "LiChat sichert nur im WLAN."}")
    }

    /** Another device came into my account out of a backup: whoever has the file and the code could do that. */
    fun otherCameBack(context: Context) = say(context, OTHER, "Dein Account wurde wiederhergestellt", "Aus einer Sicherung, auf einem anderen Gerät. Öffne LiChat, falls du das nicht warst.")
    fun answered(context: Context) = cancel(context, OTHER)

    /** What the person has to know about their devices (core/Eigene.kt: notices()): LiChat shows it when it is open; until then it is said once
     *  here, without saying what. After every fetch, and when it was closed there. */
    fun devices(context: Context, account: Account) {
        val prefs = context.getSharedPreferences("einstellungen", Context.MODE_PRIVATE); val before = prefs.getStringSet("geraete_hinweis", null).orEmpty()
        val now = account.own.notices().toSet()
        if (now.isEmpty() || Hub.visible) cancel(context, DEVICES) else if ((now - before).isNotEmpty()) say(context, DEVICES, "Hinweis zu deinen Geräten", "Öffne LiChat, um ihn zu lesen.")
        if (now != before) prefs.edit().putStringSet("geraete_hinweis", now).apply()
    }

    private fun unmetered(context: Context): Boolean = context.getSystemService(ConnectivityManager::class.java).let { m ->
        m.getNetworkCapabilities(m.activeNetwork)?.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED) == true }

    private fun say(context: Context, id: Int, title: String, text: String) {
        if (!Settings.notifying(context)) return
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel(CHANNEL, "Hinweise zu deinem Account", NotificationManager.IMPORTANCE_DEFAULT).apply { description = "Zum Beispiel, wenn die Sicherung nicht mehr gelingt" })
        manager.notify(id, Notification.Builder(context, CHANNEL).setSmallIcon(R.drawable.ic_stat_lichat).setContentTitle(title).setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text)).setAutoCancel(true).setContentIntent(Notifications.open(context, null)).build())
    }
    private fun cancel(context: Context, id: Int) = context.getSystemService(NotificationManager::class.java).cancel(id)
}

/** „heute, 14:03“, „gestern, 9:12“, „24.12., 20:15“. */
internal fun day(atS: Long, nowMs: Long = System.currentTimeMillis()): String {
    val zone = java.time.ZoneId.systemDefault()
    val at = java.time.Instant.ofEpochSecond(atS).atZone(zone)
    val today = java.time.Instant.ofEpochMilli(nowMs).atZone(zone).toLocalDate()
    val name = when (at.toLocalDate()) { today -> "heute"; today.minusDays(1) -> "gestern"
        else -> at.format(java.time.format.DateTimeFormatter.ofPattern(if (at.year == today.year) "d.M." else "d.M.yyyy")) }
    return name + ", " + at.format(java.time.format.DateTimeFormatter.ofPattern("H:mm"))
}
