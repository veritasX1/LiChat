package io.github.veritasx1.lichat

import android.app.Activity
import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Bundle
import android.util.Log
import io.github.veritasx1.lichat.core.MastoWire

/**
 * Only in the debug build: a Mastodon on the computer, reached through `adb reverse`, instead of one on the internet. Only names below
 * „.test“, which exist nowhere, and only to this phone itself.
 *
 *     adb shell am start -n io.github.veritasx1.lichat.test/io.github.veritasx1.lichat.MastoStand --es namen m.test --ei port 8451
 *     … --es namen ""      (as in LiChat itself again)
 */
class MastoStand : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val names = intent.getStringExtra("namen").orEmpty().split(',').map { it.trim().lowercase() }.filter { Regex("([a-z0-9-]+\\.)+test").matches(it) }
        val port = intent.getIntExtra("port", 8451).coerceIn(1024, 65535)
        prefs(this).edit().putStringSet("namen", names.toSet()).putInt("port", port).commit()
        set(this); finish()
    }

    companion object {
        private fun prefs(context: Context) = context.getSharedPreferences("masto-stand", Context.MODE_PRIVATE)
        fun set(context: Context) {
            val at = "http://127.0.0.1:${prefs(context).getInt("port", 8451)}"
            val names = prefs(context).getStringSet("namen", emptySet()).orEmpty()
            MastoWire.stand = if (names.isEmpty()) emptyMap() else names.associateWith { at } + ("strom" to at)
            Log.i("LiChat", "Mastodon-Teststand: ${MastoWire.stand}")
        }
    }

    /** Comes before anything else of the app, also when only the service starts. */
    class Early : ContentProvider() {
        override fun onCreate(): Boolean { set(context!!); return true }
        override fun query(uri: Uri, a: Array<String>?, b: String?, c: Array<String>?, d: String?) = null
        override fun getType(uri: Uri) = null
        override fun insert(uri: Uri, values: ContentValues?) = null
        override fun delete(uri: Uri, a: String?, b: Array<String>?) = 0
        override fun update(uri: Uri, values: ContentValues?, a: String?, b: Array<String>?) = 0
    }
}
