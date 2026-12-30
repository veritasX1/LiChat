package io.github.veritasx1.lichat

import android.content.Context
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.DeviceLists
import io.github.veritasx1.lichat.core.HeldWords

/** LiChat has stopped sending in a conversation and waits for a decision (core/Geraeteliste.kt: question()). In the open one the bar asks; in all others
 *  this was only a grey line nobody saw (e1a70e45): now there is a notification, once until it is decided, and a sign in the list. The same on Ubuntu. */
internal object Warnung {
    private var whose: Account? = null
    private val told = mutableMapOf<String, DeviceLists.Question>()          // told already, or there when LiChat started

    private fun questions(account: Account) = account.visibleChats().mapNotNull { cid -> account.lists.question(cid)?.let { cid to it } }.toMap()

    /** Before the first fetch, and after every one. A muted conversation, too: nothing would go out there any more, without a word. */
    @Synchronized fun look(context: Context, account: Account) {
        val there = questions(account)
        if (whose !== account) { whose = account; told.clear(); told.putAll(there); return }
        for (cid in told.keys - there.keys) { told.remove(cid); Notifications.cancelAsking(context, cid) }
        for ((cid, question) in there) {
            val before = told[cid]
            if (before != null && (before.devices.isEmpty() || question.devices.isEmpty() || before.devices.any { d -> question.devices.any { it.key == d.key } })) continue
            val again = question.others && told.values.any { it.others && it.name == question.name }          // one person, several conversations
            told[cid] = question
            if (!again && !(Hub.visible && Hub.openChat == cid) && Settings.notifying(context)) Notifications.asking(context, cid,
                if (question.others) "Die Geräte von ${account.display(question.name)} sind andere als bisher." else HeldWords.note(account.title(cid), question.devices.size))
        }
    }
}
