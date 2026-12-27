package io.github.veritasx1.lichat

import android.content.Context
import android.content.Intent
import android.net.Uri

/** 607207cd: photos, videos, files or a text shared into LiChat from another app; the conversation is chosen next. */
data class Geteilt(val uris: List<Uri>, val text: String) {
    companion object {
        const val WAY = ".Teilen"           // the entry in the manifest

        /** Null: not a share, or nothing in it that LiChat takes. */
        fun from(context: Context, intent: Intent?): Geteilt? {
            if (intent?.component?.className?.endsWith(WAY) != true) return null
            if (intent.action != Intent.ACTION_SEND && intent.action != Intent.ACTION_SEND_MULTIPLE) return null
            if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return null      // opened again from the recent apps
            val uris = foreign(context, streams(intent))
            val text = (runCatching { intent.getCharSequenceExtra(Intent.EXTRA_TEXT) }.getOrNull() ?: "").toString().trim()
            return if (uris.isEmpty() && text.isEmpty()) null else Geteilt(uris, text)
        }

        @Suppress("DEPRECATION")
        fun streams(intent: Intent): List<Uri> = runCatching {
            if (intent.action == Intent.ACTION_SEND) listOfNotNull(intent.getParcelableExtra<Uri>(Intent.EXTRA_STREAM))
            else intent.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM).orEmpty().filterNotNull()
        }.getOrDefault(emptyList())

        /** Only what another app hands over by a provider. A path or LiChat's own provider would make LiChat read its own
         *  files for whoever sent the intent – the key, the conversations. */
        fun foreign(context: Context, uris: List<Uri>): List<Uri> = uris.filter {
            it.scheme == "content" && it.authority.orEmpty().substringAfterLast('@').let { a -> a.isNotEmpty() && a != "${context.packageName}.dateien" } }
    }
}
