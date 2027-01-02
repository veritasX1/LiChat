"""d5424131: where something is in the settings. Found by its name or by what people call it elsewhere („Backup“). Twin of core/Einstellungssuche.kt:
the same places, names and words; „sperre“ exists only on the phone, ONLY_HERE only under Ubuntu."""
import re
from typing import NamedTuple


class Place(NamedTuple):
    key: str
    name: str
    words: str
    other: bool = False          # on the page „Andere Netze und Funk“


ALL = (
    Place("name", "Name und Profilbild", "Vorname Nachname Foto Avatar Benutzername Adresse Profil"),
    Place("mitteilungen", "Mitteilungen", "Benachrichtigungen Ton Töne Klingelton Vibration Sperrbildschirm Absender Text Vorschau"),
    Place("geraete", "Geräte", "Gerät hinzufügen koppeln verbinden Tablet Computer Zweitgerät abmelden QR-Code"),
    Place("sicherung", "Sicherung", "Backup sichern wiederherstellen Verlauf Sicherungscode Code Ordner Umzug neues Handy"),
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
    Place("fediverse", "Fediverse", "Mastodon öffentlich", True),
    Place("mastodon", "Mastodon", "Fediverse Account Konto anmelden abmelden", True),
    Place("server", "Andere Server", "Anfragen gesperrte Server Verbund", True),
    Place("ohnenetz", "Ohne Netz", "Bluetooth Ton Licht Funkgerät Akustikkopplung offline Flugmodus", True),
    Place("mesh", "Meshtastic (Versuch)", "Funkgerät LoRa Funk", True),
    Place("toene", "Töne, Licht und Morsen", "Akustikkopplung Taschenlampe Blitz Hinweis vor dem Senden", True),
)
ONLY_HERE = (
    Place("links", "Links", "Vorschau Webseite Internet"),
    Place("speicher", "Speicher", "Platz Festplatte Größe aufräumen"),
)


def _words(text):
    for sign, plain in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.lower().replace(sign, plain)
    return re.findall(r"[^\W_]+", text)


def find(query, there=lambda _place: True, places=ALL):
    """Every word typed begins one of the place's words; those that match by name come first."""
    typed = _words(query)

    def hit(text):
        words = _words(text)
        return all(any(w.startswith(t) for w in words) for t in typed)
    return sorted((p for p in places if there(p) and hit(f"{p.name} {p.words}")), key=lambda p: not hit(p.name)) if typed else []
