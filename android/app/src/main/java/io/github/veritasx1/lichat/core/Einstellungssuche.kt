package io.github.veritasx1.lichat.core

/** d5424131: where something is in the settings. Found by its name or by what people call it elsewhere („Backup“). */
object Einstellungssuche {
    /** [other]: on the page „Andere Netze und Funk“. */
    class Place(val key: String, val name: String, val words: String, val other: Boolean = false)

    val ALL = listOf(
        Place("name", "Name und Profilbild", "Vorname Nachname Foto Avatar Benutzername Adresse Profil"),
        Place("mitteilungen", "Mitteilungen", "Benachrichtigungen Ton Töne Klingelton Vibration Sperrbildschirm Absender Text Vorschau"),
        Place("geraete", "Geräte", "Gerät hinzufügen koppeln verbinden Tablet Computer Zweitgerät abmelden QR-Code"),
        Place("sicherung", "Sicherung", "Backup sichern wiederherstellen Verlauf Code Ordner Umzug neues Handy"),
        Place("darstellung", "Darstellung", "Farben Aussehen Design Theme hell dunkel Dunkelmodus Nachtmodus"),
        Place("sehen", "Was andere sehen", "Privatsphäre Datenschutz Hinweise Dateinamen"),
        Place("sperre", "App-Sperre", "Fingerabdruck PIN Passwort Displaysperre Gesicht entsperren"),
        Place("nachrichten", "Lesebestätigungen und Tipp-Anzeige", "Nachrichten gelesen Haken tippt schreibt Privatsphäre"),
        Place("sprache", "Sprachnachrichten", "Audio anhören löschen Aufnahme"),
        Place("fotos", "Fotos", "Bilder Qualität Datenvolumen Auflösung HD"),
        Place("sticker", "Sticker", "Aufkleber behalten"),
        Place("status", "Status", "Story"),
        Place("blockiert", "Blockierte Personen", "sperren blockieren Kontakte"),
        Place("betreiber", "Einladungen", "einladen Server Betreiber"),
        Place("updates", "Updates", "Softwareupdate Aktualisierung Version Vorschau neu"),
        Place("verbindung", "Verbindung", "Akku Server Adresse verspätet Hintergrund Internet"),
        Place("konto", "Account löschen", "Account Konto abmelden entfernen"),
        Place("lizenzen", "Lizenzen", "Open Source Quelltext Bibliotheken Urheber Rechtliches Copyright"),
        Place("fediverse", "Fediverse", "Mastodon öffentlich", other = true),
        Place("mastodon", "Mastodon", "Fediverse Account Konto anmelden abmelden", other = true),
        Place("server", "Andere Server", "Anfragen gesperrte Server Verbund", other = true),
        Place("ohnenetz", "Ohne Netz", "Bluetooth Ton Licht Funkgerät Akustikkopplung offline Flugmodus", other = true),
        Place("mesh", "Meshtastic (Versuch)", "Funkgerät LoRa Funk", other = true),
        Place("toene", "Töne, Licht und Morsen", "Akustikkopplung Taschenlampe Blitz Hinweis vor dem Senden", other = true),
    )

    private fun plain(text: String) = text.lowercase().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    private fun words(text: String) = plain(text).split(Regex("[^\\p{L}\\p{N}]+")).filter { it.isNotEmpty() }

    /** Every word typed begins one of the place's words; those that match by name come first. */
    fun find(query: String, there: (Place) -> Boolean = { true }): List<Place> {
        val typed = words(query)
        if (typed.isEmpty()) return emptyList()
        fun hit(text: String) = words(text).let { all -> typed.all { t -> all.any { it.startsWith(t) } } }
        return ALL.filter { there(it) && hit(it.name + " " + it.words) }.sortedBy { !hit(it.name) }
    }
}
