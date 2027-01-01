# LiChat – Architektur

Stand: Fassung 1.4, 1. Januar 2027

```
 Android-App (Kotlin)      Ubuntu-App (GTK4/Python)      lichat-cli (Team)
        │ uniffi                    │ pyo3                       │ pyo3
        └────────────── core/ (Rust): OpenMLS · Speicher verschlüsselt ─────┘
                                   │  nur MLS-Pakete (base64 in JSON, HTTPS)
                       server/ (hinter einem Reverse-Proxy)          
             Einladungen · Geräte · Key-Packages · Postfach je Gerät · verschlüsselte Anhänge
```

## Was der Server weiß – und was nicht
| weiß | weiß nicht |
|---|---|
| Benutzernamen, Geräte-IDs, öffentliche Identitätsschlüssel | Inhalte, Anhänge, Gruppennamen, Kontaktlisten |
| dass für Gerät X ein Paket wartet (bis zur Abholung) | wer das Paket geschickt hat – das Postfach speichert keinen Absender (beim Senden meldet sich das Gerät aber mit seinem Token an) |
| verschlüsselte Anhänge (ohne Name und Typ) bis zur Löschfrist | – |
| beim Senden: welches Gerät wann an welche Geräte sendet und wie viel. Daraus lässt sich ablesen, wer mit wem schreibt. LiChat speichert das dort nicht | worum es geht |

Zugestellte Pakete löscht er sofort beim Quittieren (`/v1/messages/ack`), nicht abgeholte nach 30 Tagen.
Gerätetokens liegen nur als SHA-256 in der Datenbank.

## Ablauf eines Einzelgesprächs (MLS)
1. Jedes Gerät lädt einen Vorrat an **Key-Packages** hoch (`POST /v1/key-packages`).
2. Erika holt sich Max’ Geräte und Schlüssel (`GET /v1/users/max`) und vergleicht den Sicherheitscode
   (QR wie bei LiNotes).
3. Erika holt je Gerät ein Key-Package (`POST /v1/key-packages/max`, jedes nur einmal), legt die MLS-Gruppe an
   und schickt das **Welcome** an Max’ Geräte sowie den Commit an ihre eigenen weiteren Geräte.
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

### Geräteliste: welche Geräte zu wem gehören

Seit 1.0.45 führt jedes Konto eine Liste seiner Geräte (`core/src/geraete.rs`). Ein Eintrag nennt die Signaturschlüssel aller Geräte, die
laufende Nummer und die Prüfsumme des Eintrags davor, und ist mit Ed25519 unterschrieben: der erste von einem Gerät, das er nennt, jeder
weitere von einem Gerät aus dem Eintrag davor. Der Server bewahrt die Einträge in dieser Reihenfolge auf (`GET /v1/users/<Name>/geraeteliste`,
`POST /v1/geraeteliste`), die Unterschriften prüfen die Apps. Sie merken sich je Person den letzten geprüften Eintrag und nehmen nur an, was
lückenlos folgt. Dazu geht die Liste verschlüsselt im Gespräch mit. Im Kontakt-Code steht der Anfang der Prüfsumme des ersten Eintrags.
Ohne Liste, also bei älteren Apps oder Servern, läuft es wie früher.

### Adressen hinter den Namen

Ein Server kann seit 1.0.47 eine Adresse haben (`LICHAT_ADRESSE`, Auskunft unter `GET /v1/server`). Die Apps merken sie sich beim ersten Mal
fest. In den Gesprächen heißt „erika“ dann „erika@example.org“, der Signaturschlüssel bleibt. Leute vom eigenen Server zeigt die App weiter mit
dem kurzen Namen, übersetzt wird nur im Kern (`shown` in `core/src/lib.rs`).

- Eine ältere App hielte den langen Namen für eine neue Person. Darum sagt jedes Gerät erst, dass es Adressen kennt: signiert in seinen
  Key-Packages und einmal verschlüsselt in den Gesprächen, die es schon hat.
- Kennen alle Geräte eines Gesprächs Adressen, nimmt jedes die ganze Adresse an, der Reihe nach über die Liste oben. Zu sehen ist davon nichts.
- Danach kommt kein Gerät mit einer älteren App mehr hinein. Die App sagt, wer zuerst aktualisieren muss.
- Kurze Namen neben Adressen eines anderen Servers nimmt der Kern nirgends an: nicht beim Anlegen, Hinzufügen, Beitreten oder Ändern.

### Andere Server

In Erprobung, ab Werk aus (`LICHAT_VERBUND`, `server/lichat_server/verbund.py`, `linux/lichat/fern.py`, `core/Fern.kt`).

- Die App spricht nur mit dem eigenen Server (`/v1/fern/…`, `POST /v1/messages` mit `fern`), der mit dem anderen (`/v1/verbund/…`). Jede
  Anfrage zwischen Servern ist mit Ed25519 unterschrieben (nach RFC 9421), gilt fünf Minuten, einmal und nur für diesen Empfänger.
  Für wen gefragt oder von wem zugestellt wird, steht nicht darin.
- Den Schlüssel eines anderen Servers merkt sich der Server beim ersten Mal. Einen anderen nimmt er danach nicht von selbst an.
- Er verbindet sich nur mit öffentlichen Internetadressen, Port 443, mit gültigem Zertifikat und ohne Umleitungen. Geprüft wird die Adresse,
  zu der die Verbindung wirklich geht.
- Zustellschlüssel: 256 Bit je Person, von der App erzeugt. Der eigene Server kennt nur die Prüfsumme, der Server eines Absenders reicht ihn
  weiter. Ohne ihn gibt es von außen weder Geräte noch Schlüsselpakete, und Post wird nicht angenommen. Falscher Schlüssel und unbekannter
  Name sehen gleich aus. Er steht im eigenen Kontakt-Code, nicht in einem weitergegebenen Kontakt. Beim Blockieren gibt es einen neuen, der
  alte gilt noch sieben Tage, damit ihn alle bekommen.
- Was nicht ankommt, wartet verschlüsselt im Ausgang, der Reihe nach, höchstens 30 Tage. Doppelt Gesendetes stellt der andere nur einmal zu.
- In solchen Gesprächen gilt ein zweiter Vorrat an Key-Packages mit der ganzen Adresse. Die Reihenfolge der Änderungen führt der Server
  der Person, die das Gespräch begonnen hat, auch wenn sie später geht. Ist er nicht erreichbar, kann man weiter schreiben, aber die Gruppe
  nicht ändern.
- Ein Anhang bleibt auf dem Server der Person, die ihn gesendet hat. Der eigene Server holt ihn beim Öffnen und reicht ihn durch, ohne ihn
  zu speichern. Wer ihn öffnet, erfährt der andere Server nicht, nur ein Kennzeichen je Person und Anhang für das Aufräumen.
- In einer Gruppe gibt weiter, wer jemanden hinzufügt, welche Zustellschlüssel er kennt. Was eine Person selbst sagt, geht immer vor. Fehlt
  ein Schlüssel noch, wartet das verschlüsselte Paket auf dem Gerät des Absenders, höchstens 30 Tage.
- In eine bestehende Gruppe kommt jemand von einem anderen Server erst, wenn alle Geräte darin ihre ganze Adresse haben.
- Wer neu in eine Gruppe kommt, schreibt erst, wenn sich die Geräte der anderen prüfen lassen. Antwortet einer der Server nicht, sagt die App,
  welcher.

- Anfragen (`core/src/anfrage.rs`, `linux/lichat/anfragen.py`, `core/Anfragen.kt`): Jede Person hat einen eigenen Schlüssel dafür (X25519), ihre Geräte
  geben ihn sich in der Gerätegruppe weiter. Die öffentliche Hälfte liegt beim Server (`PUT /v1/anfragen`). Wer fragt, holt sie über den
  eigenen Server und verschließt damit Adresse, Namen, Fingerabdruck und Zustellschlüssel (HPKE nach RFC 9180, an die Empfängeradresse gebunden,
  immer 1072 Byte). Für unbekannte Namen liefert der Server einen festen Scheinschlüssel, und die Antwort auf eine Anfrage ist immer gleich.
  Angenommen wird wie mit einem Kontakt-Code: Name und Fingerabdruck müssen zum Verzeichnis passen. Die Person bleibt ungeprüft.

### Namen in Gruppen

Bei jeder Änderung prüft der Kern die Namen (seit 1.0.39). Ein Mitglied kann in einer Gruppe nicht den Namen wechseln, vorgesehen ist nur ein
späterer Zusatz `@server`. Einen Beitritt von außen ohne Einladung nimmt der Kern nicht an. Eine abgelehnte Änderung steht als graue Zeile im
Gespräch.

### Akustikkopplung (Nachrichten als Ton)

Eine MLS-Nachricht ist für 140 Byte je Ton zu groß. Deshalb kommt ein Schlüssel aus dem MLS-Exporter („lichat koppler“, neu mit
jeder Epoche), daraus einer je Gerät und Zähler für AES-128-GCM (`core/src/koppler.rs`). Der Zähler wird gespeichert, bevor etwas
klingt. Eine vergangene Epoche lässt sich nicht neu ableiten. Damit sich zwei Geräte verstehen, von denen nur eines die letzte
Änderung kennt, hebt jedes Gerät bis zu drei vorige Schlüssel höchstens eine Woche auf, aber nie über das Entfernen eines Geräts
hinweg. Gesendet wird zuerst in der neuesten Epoche, ohne Bestätigung in der nächstälteren, danach in der, in der die andere Seite
zu hören war.
Das beweist, dass die Nachricht aus dem Gespräch stammt, aber nicht, von welchem Gerät. Zu zweit genügt das.

In Gruppen (bis 8 Personen) hängt an jeder Nachricht eine Ed25519-Unterschrift des Geräteschlüssels, 64 Byte, mitverschlüsselt. Sie gilt für
Zweck, Gesprächskennung, Epoche, Gerät, Zähler, Nachrichtenkennung und Text (`koppler::signed`). Gruppenpakete haben eigene Kennungen
(0x23, 0x24), eine Nachricht ohne Unterschrift gilt dort nie. Ob eine Epoche zu einer Gruppe gehört, steht bei der Epoche: Wer die dritte
Person noch nicht kennt, wird in der älteren Epoche zu zweit erreicht. Eigene andere Geräte zählen nicht als Gegenüber.

Bestätigt wird nacheinander, in der Reihenfolge der Geräteschlüssel. Für jedes Gerät davor wartet ein Gerät 1,8 Sekunden Stille oder das Ende
von dessen Ton. Der Sender sammelt, was wem fehlt, und spielt es einmal für alle. Hören zwei gleichzeitig Sendende voneinander nichts, wartet jeder
so viele Schritte, wie sein Platz in der Liste angibt. Wer eine Nachricht überhört hat und sich innerhalb einer Minute meldet, bekommt sie einmal
nachgereicht. Bestätigungen sind nicht unterschrieben, darum nur „Bestätigung gehört“ und keine Häkchen.

Innerhalb einer Epoche gibt es keine Vorwärtssicherheit.

### Andere Träger: Bluetooth

Die Pakete (höchstens 140 Byte) wissen nicht, was sie trägt. `Funk.kt` und `funk.py` senden sie über einen austauschbaren Träger,
mit denselben Schlüsseln, Zählern und Bestätigungen wie der Ton. Ein Zähler gehört zum Paket, nicht zum Träger.

Bluetooth LE: Das Handy kündigt eine Dienstkennung an, HKDF aus dem Schlüssel der Epoche und der laufenden Viertelstunde
(`Koppler::meeting`). Gesucht wird nach allen bekannten Epochen und den Viertelstunden davor und danach. Die gefundene Kennung sagt
beiden, welche Epoche sie gemeinsam haben. Der Dienst hat ein Merkmal (Kennung mit gedrehtem letztem Bit) zum Schreiben und
Benachrichtigen. Kein Koppeln, die Funkverbindung selbst gilt als unsicher. Ubuntu sucht nur: BlueZ kündigt sich mit der festen
Adresse des Rechners an.

### Andere Träger: Lichtkopplung

`licht.rs` macht aus einem Paket Blitze: ein langer (300 ms), dann kurze (100 ms). Der Abstand vom Beginn eines Blitzes zum nächsten
trägt drei Bit, 340 ms und je Schritt 67 ms mehr. So sind es nie mehr als drei Blitze je Sekunde.
Sobald etwas im Takt blinkt, hält das Handy seine Belichtung fest. Manche Leuchten brauchen für jedes
Umschalten ein Kamerabild länger; um wie viel alle Abstände zu lang sind, bestimmt der Empfänger aus dem Paket selbst. Der Prüfwert bleibt bei 16 Byte. Statt
zusätzlicher Fehlerkorrektur probiert der Empfänger bei den unsichersten Abständen auch den zweitbesten Wert, der Prüfwert
entscheidet. Der Empfänger verkleinert jedes Bild auf 16 × 12 Felder und verfolgt jede Stelle, die blinkt. Gemeldet wird nur, was im Takt
einer LiChat-Leuchte blinkt. Leuchte und Kamera sind nie zugleich an. Es sucht niemand eine gemeinsame Epoche: Gesendet wird in der
neuesten, danach in der, in der die andere Seite zu sehen war. Kennt nur eine Seite die letzte Änderung, kommt eine Nachricht mit Licht
daher unter Umständen erst über das Netz an. Morsen nutzt dieselbe Erkennung, aber keine Schlüssel. Gemorstes steht mit
`morse` gekennzeichnet nur im Verlauf dieses Geräts, ohne Absender, und verlässt es auch nicht mit der Übertragung an ein neues Gerät.
`morseton.rs` macht dasselbe mit einem Piepton (650 Hz, Punkt 80 ms). Das Ohr sucht unter 350 bis 1100 Hz einen einzelnen, sauberen Ton,
dessen Längen alle zu einem Tempo passen. Sprache, Musik und Tippen erfüllen das nicht.

### Andere Träger: Meshtastic (Versuch)

`mesh.rs` spricht das Protokoll eines Meshtastic-Funkgeräts, nur die wenigen Felder, die LiChat braucht, und ohne fremde Bibliothek. Ein Paket geht
unverändert als „private App“ (Port 317 aus dem dafür vorgesehenen Bereich) an alle auf dem ersten Kanal, mit höchstens drei Weiterleitungen. Wer das
Gespräch nicht hat, kann es nicht öffnen. Die Verbindung zum Funkgerät: Bluetooth LE oder TCP (Port 4403) auf Android, USB-Seriell oder TCP unter
Ubuntu. Der Schlüssel des Meshtastic-Kanals zählt nicht zum Schutz. Region und Sendezeit überwacht das Funkgerät, seine Fehlermeldung steht in der Leiste.

### Rundruf

`rundruf.rs`: ein Byte Art, vier Byte Zufallszahl, Text (höchstens 132 Byte), drei Byte Prüfsumme. Keine Schlüssel, kein Absender. Der Kern entfernt
Steuerzeichen und unsichtbare Zeichen, zeigt jede Nummer nur einmal und höchstens zehn Rufe je Minute. Als Ton geht das Paket durch ggwave wie die Akustikkopplung.
Per Bluetooth kündigt ein Handy auf Empfang eine feste Dienstkennung an und, solange es ruft, zusätzlich eine mit der Nummer des Rufs. Wer eine neue
Nummer sieht, verbindet sich und liest das Paket. Rechner kündigen nichts an, sie schreiben ihren Ruf in den Dienst der Handys. Das Gespräch „Rundruf“
hat keine MLS-Gruppe und keine Mitglieder. Es ist als verlassen gekennzeichnet, damit jeder Weg über das Netz es ablehnt.

### Status für 24 Stunden

Der Inhalt (Text, Foto oder Clip) liegt einmal auf dem Server, mit einem eigenen Schlüssel verschlossen (AES-256-GCM) und auf eine von zehn Größen
aufgefüllt. Den Schlüssel bekommt jede ausgewählte Person einzeln über das bestehende Einzelgespräch. Eine Gruppe entsteht nicht, und kein Paket sagt, wer den Status
noch bekommt. Die 24 Stunden zählt der Server. Solange eine App seine Zeit seit dem Start nicht gehört hat, blendet sie Abgelaufenes nur aus und vergisst
keinen Löschauftrag. Clips verkleinert das Gerät selbst: Android mit Media3, Ubuntu mit ffmpeg. Einzelheiten stehen in [STATUS.md](STATUS.md).

### Notiz an mich

Ein Gespräch mit fester Kennung (`6e6f74697a`), auf jedem Gerät dasselbe, ohne eigene MLS-Gruppe (`core/Notizen.kt`, `linux/lichat/notizen.py`). Mit
nur einem Gerät verlässt nichts dieses Gerät. Bei mehreren geht jede Notiz durch die Gerätegruppe, in der auch die Einstellungen reisen. Der Server
sieht davon ein verschlüsseltes Paket an die eigenen Geräte, nicht, dass es eine Notiz ist.

- Verschickt wird immer die ganze Notiz mit der Zeit ihrer letzten Änderung (`stand`, Millisekunden), nie nur die Änderung. Von zwei Fassungen gilt
  die spätere. Bei gleicher Zeit gilt gelöscht vor vorhanden, sonst der Text, dessen Bytes größer sind. Zeiten mehr als einen Tag in der Zukunft
  werden verworfen. Android und Ubuntu rechnen mit denselben Prüffällen (`shared/notizen/faelle.json`).
- Von endgültig Gelöschtem bleiben nur Kennung und Zeit (`weg`), sonst brächte ein anderes Gerät es zurück.
- Zum Abgleich fragt ein Gerät mit einer Prüfsumme über alle Notizen (`notizen_bitte`), spätestens nach sieben Tagen. Wer etwas anderes hat, antwortet
  mit einer verschlossenen Datei (`notizen`), wie beim Verlauf für ein neues Gerät.
- Ein Anhang, den der Server nicht mehr hat, wird von einem anderen eigenen Gerät erbeten und noch einmal hochgeladen (`notiz_anhang_bitte`).
- In Verlauf und Sicherung stehen die Notizen unter einem eigenen Schlüssel. Fassungen vor 1.4 übergehen ihn.

### Zuletzt gelöscht

Gelöschtes liegt 30 Tage auf dem Gerät, dann löscht es die App endgültig, samt den Dateien der Anhänge, die keine andere Nachricht mehr braucht.
Nachgesehen wird nach dem Start und danach täglich. Es gilt die frühere von zwei Uhren, der eigenen und der des Servers. Der Server erfährt davon nichts.

## Schutz vor Missbrauch
- Key-Packages: höchstens ein Abruf-Kontingent je Abrufer und Stunde (danach 429), dazu ein MLS-Last-Resort-Package,
  damit niemand den Vorrat eines Geräts leeren kann.
- Raten-Bremsen für Anmeldung, Einladungen, PINs und Anhänge; Anhänge ab Werk höchstens 2 GB (einstellbar), je Gerät 10 GB.

## Bekannte Grenzen
- **Anmeldung:** Geräte melden sich mit einem Bearer-Token an (über TLS; in der Datenbank nur als SHA-256, auf dem Gerät
  versiegelt). Später signiert das Gerät seine Anfragen mit seinem Schlüssel.
- Der Server sieht, welches Gerät wann Pakete abholt, und beim Senden, welches Gerät sendet und an welche Geräte.
