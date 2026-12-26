# LiChat – Architektur (1.0)

```
 Android-App (Kotlin)      Ubuntu-App (GTK4/Python)      lichat-cli (Team)
        │ uniffi                    │ pyo3                       │ pyo3
        └────────────── core/ (Rust): OpenMLS · Speicher verschlüsselt ─────┘
                                   │  nur MLS-Pakete (base64 in JSON, HTTPS)
                       server/ (Pi, hinter Reverse-Proxy und Wächtern)
             Einladungen · Geräte · Key-Packages · Postfach je Gerät · verschlüsselte Anhänge
```

## Was der Server weiß – und was nicht
| weiß | weiß nicht |
|---|---|
| Benutzernamen, Geräte-IDs, öffentliche Identitätsschlüssel | Inhalte, Anhänge, Gruppennamen, Kontaktlisten |
| dass für Gerät X ein Paket wartet (bis zur Abholung) | wer das Paket geschickt hat – das Postfach speichert keinen Absender (beim Senden meldet sich das Gerät aber mit seinem Token an) |
| verschlüsselte Anhänge (ohne Name und Typ) bis zur Löschfrist | wer mit wem spricht (über Postfach-Zeitpunkte hinaus) |

Zugestellte Pakete löscht er sofort beim Quittieren (`/v1/messages/ack`), nicht abgeholte nach 30 Tagen.
Gerätetokens liegen nur als SHA-256 in der Datenbank.

## Ablauf eines Einzelgesprächs (MLS)
1. Jedes Gerät lädt einen Vorrat an **Key-Packages** hoch (`POST /v1/key-packages`).
2. Erika holt sich Bernds Geräte und Schlüssel (`GET /v1/users/bernd`) und vergleicht den Sicherheitscode
   (QR wie bei LiNotes).
3. Erika holt je Gerät ein Key-Package (`POST /v1/key-packages/bernd`, jedes nur einmal), legt die MLS-Gruppe an
   und schickt das **Welcome** an Bernds Geräte sowie den Commit an ihre eigenen weiteren Geräte.
4. Nachrichten sind MLS-Application-Messages an alle Geräte der Gruppe (`POST /v1/messages`, `to` = Geräte-IDs).
5. Jedes Gerät holt sein Postfach (`GET /v1/messages`) und quittiert (`POST /v1/messages/ack`).

### Gruppen ändern: einer nach dem anderen

Ändern zwei Geräte eine Gruppe im selben Moment, hätte jedes danach seinen eigenen Stand, und die Gruppe wäre gespalten.
Deshalb gibt es je Gruppe eine Reihenfolge-Liste auf dem Server:

1. Das Gerät bereitet die Änderung nur vor (MLS: pending commit) und merkt sie sich auch über einen Neustart.
2. Es fragt `POST /v1/ordnung/<Kennung>` mit der Epoche, einem Zugang aus den Geheimnissen dieser Epoche, der Prüfsumme des
   nächsten Zugangs und der verschlüsselten Änderung. Die erste Änderung einer Epoche gilt.
3. War jemand schneller, bekommt das Gerät dessen Änderung, übernimmt sie und setzt die eigene darauf neu an.
4. Fehlt einem Gerät eine Änderung, holt es sie mit `/nachholen`.

Die Kennung ist eine Prüfsumme der Gruppen-ID. Wer entfernt wurde, kennt den nächsten Zugang nicht. Kennt der Server die Liste
nicht (vor 1.0.23) oder passt sie nicht zum Gerät, läuft es wie früher. Ganz ausgeschlossen ist eine Spaltung erst, wenn alle
Geräte einer Gruppe 1.0.23 haben.

### Akustikkopplung (Nachrichten als Ton)

Eine MLS-Nachricht ist für 140 Byte je Ton zu groß. Deshalb kommt ein Schlüssel aus dem MLS-Exporter („lichat koppler“, neu mit
jeder Epoche), daraus einer je Gerät und Zähler für AES-128-GCM (`core/src/koppler.rs`). Der Zähler wird gespeichert, bevor etwas
klingt. Eine vergangene Epoche lässt sich nicht neu ableiten. Damit sich zwei Geräte verstehen, von denen nur eines die letzte
Änderung kennt, hebt jedes Gerät bis zu drei vorige Schlüssel höchstens eine Woche auf, aber nie über das Entfernen eines Geräts
hinweg. Gesendet wird zuerst in der neuesten Epoche, ohne Bestätigung in der nächstälteren, danach in der, in der die andere Seite
zu hören war.
Das beweist, dass die Nachricht aus dem Gespräch stammt, aber nicht, von welchem Gerät. Darum gibt es sie nur zu zweit.
Innerhalb einer Epoche gibt es keine Vorwärtssicherheit.

### Andere Träger: Bluetooth

Die Pakete (höchstens 140 Byte) wissen nicht, was sie trägt. `Funk.kt` und `funk.py` senden sie über einen austauschbaren Träger,
mit denselben Schlüsseln, Zählern und Bestätigungen wie der Ton. Ein Zähler gehört zum Paket, nicht zum Träger.

Bluetooth LE: Das Handy kündigt eine Dienstkennung an, HKDF aus dem Schlüssel der Epoche und der laufenden Viertelstunde
(`Koppler::meeting`). Gesucht wird nach allen bekannten Epochen und den Viertelstunden davor und danach. Die gefundene Kennung sagt
beiden, welche Epoche sie gemeinsam haben. Der Dienst hat ein Merkmal (Kennung mit gedrehtem letztem Bit) zum Schreiben und
Benachrichtigen. Kein Koppeln, die Funkverbindung selbst gilt als unsicher. Ubuntu sucht nur: BlueZ kündigt sich mit der festen
Adresse des Rechners an.

## Schutz vor Missbrauch
- Key-Packages: höchstens ein Abruf-Kontingent je Abrufer und Stunde (danach 429), dazu ein MLS-Last-Resort-Package,
  damit niemand den Vorrat eines Geräts leeren kann.
- Raten-Bremsen für Anmeldung, Einladungen, PINs und Anhänge; Anhänge höchstens 100 MB.

## Bekannte Grenzen (1.0)
- **Anmeldung:** Geräte melden sich mit einem Bearer-Token an (über TLS; in der Datenbank nur als SHA-256, auf dem Gerät
  versiegelt). Später signiert das Gerät seine Anfragen mit seinem Schlüssel.
- Der Server sieht, welches Gerät wann Pakete abholt, und beim Senden, welches Gerät sendet und an welche Geräte.
