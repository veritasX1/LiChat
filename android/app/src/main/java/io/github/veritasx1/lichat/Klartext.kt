package io.github.veritasx1.lichat

import android.content.Context
import org.json.JSONObject
import java.io.File

/** Plain copies for other apps: a video, a PDF, what is shared. Each attachment has a folder of its own, so two of the same name do not
 *  overwrite each other, and the copy goes with its message (6216a320). What is still there goes at the next start. */
object Klartext {
    private fun folder(context: Context, id: String) = File(File(context.cacheDir, "geoeffnet"), id.filter { it.isLetterOrDigit() || it == '-' || it == '_' }.ifEmpty { "ohne" })

    fun file(context: Context, info: JSONObject, name: String = info.optString("name", "anhang")): File =
        File(folder(context, info.optString("id")).apply { mkdirs() }, name.replace('/', '_').takeIf { it.isNotBlank() && it != "." && it != ".." } ?: "anhang")

    /** Its message is gone. Another app that has it open keeps what it has read; it cannot open it anew. */
    fun gone(context: Context, id: String) { if (id.isNotEmpty()) folder(context, id).deleteRecursively() }
}
