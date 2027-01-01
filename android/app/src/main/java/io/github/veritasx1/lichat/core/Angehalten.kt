package io.github.veritasx1.lichat.core

/** A device nobody confirmed, held until the person decides (Geraeteliste.kt). [by]: who brought it, null: not known. [me]: under my own name. */
data class Held(val key: String, val name: String, val by: String?, val me: Boolean = false)

/** What is asked about them; about a single one the sentences of Geraeteliste.kt stay. Names as they are shown, in the order in
 *  which they came. The twin of linux/lichat/geraeteliste.py, both read shared/geraetefrage/faelle.json. */
internal object HeldWords {
    private fun counted(names: List<String>) = names.groupingBy { it }.eachCount().toList()
    internal fun listed(words: List<String>) = if (words.size < 2) words.joinToString("") else words.dropLast(1).joinToString(", ") + " und " + words.last()
    private fun under(devices: List<Held>) = listed(counted(devices.map { it.name }).map { (name, n) -> "$n unter dem Namen von $name" })

    private fun ways(devices: List<Held>): String {
        val by = counted(devices.mapNotNull { it.by }); val unknown = devices.count { it.by == null }
        if (by.isEmpty()) return ""
        if (unknown == 0 && by.size == 1) return " Alle kamen über ${by[0].first}."
        return " Ü" + by.joinToString(", ü") { (name, n) -> "ber $name ${if (n == 1) "kam" else "kamen"} $n" } + "." +
            if (unknown == 0) "" else " Bei $unknown davon weiß LiChat nicht, über wen ${if (unknown == 1) "es kam" else "sie kamen"}."
    }

    /** Above the input. [alone]: a conversation of two without any confirmed device of the other person. */
    fun bar(devices: List<Held>, alone: Boolean): String {
        val n = devices.size; val names = devices.map { it.name }.distinct()
        if (n == 1) return devices[0].by?.let { heldText(it, names[0], devices[0].me) } ?: if (alone && !devices[0].me) aloneText(names[0]) else insideText(names[0], devices[0].me)
        if (alone && names.size == 1 && devices.all { it.by == null })
            return "Dieses Gespräch gehört zu $n Geräten, die ${names[0]} nicht bestätigt hat. LiChat sendet hier nichts. Schreib ${names[0]} in einem neuen Gespräch."
        val what = if (names.size == 1) "$n nicht bestätigte Geräte unter dem Namen von ${names[0]}" else "$n nicht bestätigte Geräte: ${under(devices)}"
        return "In diesem Gespräch sind $what.${ways(devices)} LiChat sendet hier nichts, bis du entscheidest."
    }

    /** Before „Trotzdem senden“. */
    fun sure(devices: List<Held>): String {
        val n = devices.size; val names = devices.map { it.name }.distinct()
        if (n == 1) return "Das nicht bestätigte Gerät liest dann alles mit, was du hier schreibst. Frag ${names[0]} vorher selbst, zum Beispiel am Telefon, ob es dazugehört."
        val what = if (names.size == 1) "Diese $n Geräte unter dem Namen von ${names[0]} lesen dann alles mit, was du hier schreibst."
            else "Diese $n Geräte lesen dann alles mit, was du hier schreibst: ${under(devices)}."
        return "$what Frag ${listed(names)} vorher selbst, zum Beispiel am Telefon, ob sie dazugehören."
    }

    /** Takes only those out of whom nobody knows who brought them: with others beside them the number says so. null: there are none. */
    fun takeOut(devices: List<Held>): String? = devices.count { it.by == null }.let { n ->
        when { n == 0 -> null; devices.size == 1 -> "Gerät entfernen"; n == devices.size -> "Geräte entfernen"; n == 1 -> "1 Gerät entfernen"; else -> "$n Geräte entfernen" }
    }

    fun note(title: String, n: Int) = if (n < 2) "In „$title“ ist ein Gerät, das nicht bestätigt ist." else "In „$title“ sind $n Geräte, die nicht bestätigt sind."
}
