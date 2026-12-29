package io.github.veritasx1.lichat

import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.RemoteInput
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Icon
import android.os.Build
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.CALLS
import io.github.veritasx1.lichat.core.isFediId

/**
 * „Antworten“ and „Gelesen“ in a message's notification (f133, f134). „Antworten“ only where it says who wrote: without the preview nobody
 * would know whom the words go to. None of both with the app lock, that is what it is for. Android asks for the phone's own lock first.
 */
class MitteilungEmpfaenger : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val chat = intent.getStringExtra(CHAT) ?: return
        val words = RemoteInput.getResultsFromIntent(intent)?.getCharSequence(WORDS)?.toString()
        val what = intent.action ?: return
        val pending = goAsync(); val app = context.applicationContext
        Thread({
            val done = java.util.concurrent.atomic.AtomicBoolean(); val finish = { if (done.compareAndSet(false, true)) pending?.finish() }
            // a slow net: Android wants to be told within ten seconds, the sending goes on in the service's process
            val timer = java.util.Timer(true).also { it.schedule(object : java.util.TimerTask() { override fun run() = finish() }, 8_000) }
            try {
                val account = try { Hub.open(app) } catch (_: Throwable) { return@Thread Notifications.again(app, chat) }          // there, but shut just now
                if (account != null && account.chats.has(chat) && !Settings.lock(app)) { runCatching { LiChatService.start(app) }; act(app, account, what, chat, words) } else Notifications.cancel(app, chat)
            } finally { timer.cancel(); finish() }
        }, "LiChat-Mitteilung").start()
    }

    companion object {
        const val REPLY = "io.github.veritasx1.lichat.ANTWORTEN"
        const val READ = "io.github.veritasx1.lichat.GELESEN"
        const val CHAT = "gespraech"
        const val WORDS = "text"
        private const val FAILED = "nicht-gesendet"

        internal fun act(context: Context, account: Account, what: String, chat: String, words: String?) {
            when (what) {
                READ -> { Notifications.cancel(context, chat); read(account, chat) }
                REPLY -> {
                    val text = words?.trim().orEmpty()
                    if (text.isEmpty()) return Notifications.again(context, chat)
                    try { account.send(chat, text); Notifications.answered(context, chat); read(account, chat) }
                    catch (e: Exception) {
                        // It is in the conversation and goes out by itself with the next connection – or it never got there: then it is kept as what I began to write.
                        val there = account.liveMessages(chat).takeLast(5).any { it.optString("from") == account.username && it.optString("text") == text && it.optString("status") in listOf("fehler", "wartet") }
                        if (!there) account.setDraft(chat, listOf(account.draft(chat), text).filter { it.isNotBlank() }.joinToString("\n"))
                        Notifications.answered(context, chat)
                        context.getSystemService(NotificationManager::class.java).notify(FAILED, chat.hashCode(), Notification.Builder(context, Notifications.QUIET)
                            .setSmallIcon(R.drawable.ic_stat_lichat).setAutoCancel(true).setContentIntent(Notifications.open(context, chat)).setContentTitle("Antwort nicht gesendet")
                            .setContentText(if (there) "LiChat versucht es wieder, sobald es verbunden ist." else "Sie steht als Entwurf im Gespräch.").build())
                    }
                }
            }
            Hub.changed()
        }

        private fun read(account: Account, chat: String) { try { account.markRead(chat) } catch (_: Exception) { } }          // the receipt follows with the next connection

        fun cancelFailed(context: Context, chat: String) = context.getSystemService(NotificationManager::class.java).cancel(FAILED, chat.hashCode())

        /** Only in LiChat's own conversations, where I may write. */
        fun actions(context: Context, chat: String, named: Boolean): List<Notification.Action> {
            val account = Hub.account
            if (Settings.lock(context) || account == null || !account.chats.has(chat) || isFediId(chat) || chat == CALLS) return emptyList()
            val c = account.chat(chat)
            if (c.optString("removed").isNotEmpty() || c.optBoolean("anfrage")) return emptyList()
            fun way(what: String, flags: Int) = PendingIntent.getBroadcast(context, chat.hashCode(), Intent(context, MitteilungEmpfaenger::class.java).setAction(what).putExtra(CHAT, chat), PendingIntent.FLAG_UPDATE_CURRENT or flags)
            fun action(label: String, what: String, meaning: Int, flags: Int, more: Notification.Action.Builder.() -> Unit = {}) =
                Notification.Action.Builder(Icon.createWithResource(context, R.drawable.ic_stat_lichat), label, way(what, flags)).setSemanticAction(meaning)
                    .setAllowGeneratedReplies(false)          // nothing on the phone reads along to propose an answer
                    .apply { if (Build.VERSION.SDK_INT >= 31) setAuthenticationRequired(true) }.apply(more).build()
            val read = action("Gelesen", READ, Notification.Action.SEMANTIC_ACTION_MARK_AS_READ, PendingIntent.FLAG_IMMUTABLE)
            if (!named || account.lists.question(chat) != null) return listOf(read)
            // mutable: Android puts the words in
            val reply = action("Antworten", REPLY, Notification.Action.SEMANTIC_ACTION_REPLY, if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0) {
                addRemoteInput(RemoteInput.Builder(WORDS).setLabel("Nachricht").build()) }
            return listOf(reply, read)
        }
    }
}
