package io.github.veritasx1.lichat.core

import android.bluetooth.BluetoothManager
import android.content.Context
import org.json.JSONObject

/** What others get to see of names, addresses and ids, said before a way is used for the first time, and a page to decide on it (930e680d). The words are in
 *  shared/hinweise, the same for Ubuntu. One state and one text for each way; kept on this phone only. */
object Hinweise {
    /** One line of the page. [choice]: schalter, vorhanden, anrufe, dateinamen or keine. */
    class Row(val id: String, val title: String, val text: String, val choice: String)
    /** [value]: what was shown with it, another one asks again. [no]: what the other button says. */
    class Ask(val id: String, val value: String, val text: String, val no: String? = null) { val bluetooth get() = "bluetooth" in id }

    @Volatile private var words: JSONObject? = null
    private fun words(context: Context) = words ?: JSONObject(context.assets.open("hinweise.json").bufferedReader().use { it.readText() }).also { words = it }
    private fun rows(context: Context) = words(context).getJSONArray("abschnitte").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }
        .map { part -> part.getString("titel") to part.getJSONArray("zeilen").let { z -> (0 until z.length()).map { z.getJSONObject(it) } } }
    private fun row(context: Context, id: String) = rows(context).flatMap { it.second }.first { it.getString("id") == id }

    fun title(context: Context, which: String): String = words(context).getString(which)
    /** One of the other sentences of a line. */
    fun say(context: Context, id: String, which: String, person: String = ""): String = row(context, id).getString(which).replace("{person}", person)

    private fun text(row: JSONObject, name: String?): String? {
        val here = when { row.has("text") -> row.getString("text"); name == null && row.has("android_ohne") -> row.getString("android_ohne"); row.has("android") -> row.getString("android"); else -> return null }
        return here.replace("{name}", name.orEmpty()).replace("{nummer}", "")
    }

    /** The name this phone shows by Bluetooth; null: not to be read just now. */
    fun bluetoothName(context: Context): String? = try { context.getSystemService(BluetoothManager::class.java)?.adapter?.name?.takeIf { it.isNotBlank() } } catch (_: SecurityException) { null }

    fun ask(context: Context, id: String, name: String? = bluetoothName(context)): Ask = row(context, id).let { Ask(id, if ("bluetooth" in id) name.orEmpty() else "", text(it, name)!!, it.optString("ohne").ifEmpty { null }) }

    fun page(context: Context, name: String? = bluetoothName(context)): List<Pair<String, List<Row>>> = rows(context).map { (title, rows) ->
        title to rows.mapNotNull { r -> text(r, name)?.let { Row(r.getString("id"), r.getString("titel"), it, r.getString("wahl")) } } }

    private fun prefs(context: Context) = context.getSharedPreferences("einstellungen", Context.MODE_PRIVATE)
    /** Switched on, with what was shown then. */
    fun on(context: Context, ask: Ask) = prefs(context).getString("sichtbar_${ask.id}", null) == "an:${ask.value}"
    /** Decided against it: „Rundruf“ goes on without and does not ask every time. */
    fun off(context: Context, ask: Ask) = prefs(context).getString("sichtbar_${ask.id}", null) == "aus"
    fun set(context: Context, ask: Ask, on: Boolean) = prefs(context).edit().putString("sichtbar_${ask.id}", if (on) "an:${ask.value}" else "aus").apply()

    /** Calls: null – not chosen yet, „direkt“ or „aus“. */
    fun calls(context: Context): String? = prefs(context).getString("anrufe", null)
    fun setCalls(context: Context, how: String) = prefs(context).edit().putString("anrufe", how).apply()
    /** Over „Annehmen“, as long as nothing is chosen. [name]: null where the lock screen does not say who calls. */
    fun rings(context: Context, name: String?) = (if (name == null) say(context, "anrufe", "klingelt_unbenannt") else say(context, "anrufe", "klingelt", name)) + " " + say(context, "anrufe", "nur_dieser")
}
