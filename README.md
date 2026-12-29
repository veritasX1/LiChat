<p align="center">
  <img src="docs/bilder/symbol.svg" width="112" alt="">
</p>

<h1 align="center">LiChat</h1>

<p align="center">
  <b>Ein Messenger wie Nachrichten am iPhone – auf deinem eigenen Server. Zwischen LiChat-Nutzern immer Ende-zu-Ende verschlüsselt.</b><br>
  Android und Ubuntu · ohne Telefonnummer · ohne Werbung · GPL-3.0<br>
  <a href="https://lisoftware.de/lichat/">lisoftware.de/lichat</a>
</p>

<p align="center">
  <a href="https://github.com/veritasX1/LiChat/releases/download/v1.0.74/LiChat-1.0.74.apk"><b>⬇ APK herunterladen</b></a> · Android · Version 1.0.74<br>
  <sub>SHA-256 6e3add9cbc51490013b751708c5e660b16f88eae062096b9ba9a101e37244502</sub><br>
  <a href="https://github.com/veritasX1/LiChat/releases/tag/v1.0.74"><b>⬇ Für Ubuntu herunterladen</b></a> · Release v1.0.74<br>
  <sub><a href="https://github.com/veritasX1/LiChat/releases">alle Versionen</a> · auch auf <a href="https://lisoftware.de/lichat/">lisoftware.de/lichat</a></sub>
</p>

<p align="center">
  <img src="docs/bilder/01-ubuntu-gespraech.png" width="820" alt="LiChat unter Ubuntu: Gespräch mit formatiertem Text und Sprachnachricht">
</p>

<p align="center">
  <img src="docs/bilder/02-android-gespraech.png" width="200" alt="Dasselbe Gespräch auf dem Android-Handy">
  <img src="docs/bilder/03-android-formatiert.png" width="200" alt="Formatierte Nachricht mit verdecktem Spoiler">
  <img src="docs/bilder/04-android-effekte.png" width="200" alt="Auswahl der Effekte mit Vorschau der eigenen Nachricht">
  <img src="docs/bilder/05-android-plus.png" width="200" alt="Das Plus-Menü: Kamera, Fotos, Audio, Dateien">
</p>

<p align="center">
  <img src="docs/bilder/06-android-aktionen.png" width="200" alt="Das Menü einer Nachricht: Antworten, Weiterleiten, Kopieren, Text auswählen, Teilen, Anheften, Markieren, Info">
  <img src="docs/bilder/07-android-dark-gespraech.png" width="200" alt="Gespräch im dunklen Erscheinungsbild">
</p>

## Was LiChat kann

LiChat fühlt sich an wie die Nachrichten-App, die du kennst. Der Unterschied: Der Server gehört dir, und er kann nicht mitlesen.

- **Schreiben wie gewohnt:** fett, kursiv, durchgestrichen, Code, Zitate und Listen. Unsichtbare Tinte für Spoiler, Effekte wie Konfetti oder Feuerwerk, lautlos oder später senden.
- **Fotos wie in iOS Nachrichten:** Alben, Bildansicht mit Zoom und Wischen, Teilen und Sichern. Wahlweise in hoher Qualität bis 4096 Pixel. Ort und Kameradaten werden vor dem Senden entfernt, sonst fragt LiChat vorher.
- **Sprachnachrichten** mit Welle, vorher anhören, abspielen in 1×, 1,5× oder 2×. Sie laufen weiter, während du woanders liest. Auf Wunsch nur einmal anhörbar.
- **Videonachrichten:** rund, bis zu 60 Sekunden, am Handy und mit der Webcam unter Ubuntu.
- **Sprach- und Videoanrufe** zwischen zwei Personen, Ende-zu-Ende-verschlüsselt. Im selben WLAN direkt von Gerät zu Gerät, unterwegs über die Weiterleitung deines Servers, wenn du sie einrichtest.
- **Große Dateien** bis 2 GB. Nach einem Abbruch geht es an derselben Stelle weiter.
- **Status für 24 Stunden:** Text, Foto oder kurzes Video, auch direkt mit der Kamera aufgenommen und mit Text in sechs Schriften. Du wählst, wer ihn sieht. Danach löscht ihn auch der Server.
- **Verschwindende Nachrichten** (ab Werk aus): je Gespräch nach einer Stunde, einem Tag, einer Woche oder vier Wochen.
- **Lange drücken:** reagieren, antworten, weiterleiten, anheften, bearbeiten (15 Minuten) und widerrufen (2 Minuten).
- **Gruppen** mit Namen, Bild und @Erwähnungen. Auf Wunsch mit Verwaltern, und mit einem Einladungslink, über den Leute um Aufnahme bitten.
- **Umfragen:** Frage stellen, zwei bis zwölf Antworten, eine oder mehrere wählbar. Verschlüsselt wie jede Nachricht.
- **Fediverse (in Erprobung, ab Werk aus):** Wenn dein Server es erlaubt und du es einschaltest, schreibst du auch mit Leuten außerhalb von LiChat. Diese Nachrichten sind unverschlüsselt und deutlich gekennzeichnet. Geprüft mit Mastodon und GoToSocial.
- **Eigenes Mastodon-Konto:** Melde dich mit deinem Konto an und schreib private Nachrichten samt Fotos direkt aus LiChat, auch ohne eigenen Server und ohne LiChat-Konto. Diese Nachrichten sind unverschlüsselt und deutlich gekennzeichnet. Geprüft mit Mastodon.
- **Einladen per QR-Code:** Wer neu ist, scannt den Code und gibt nur noch seinen Namen ein. Als Betreiber entscheidest du, ob nur du einlädst oder alle.
- **Mehrere Geräte:** Handy und Rechner koppeln, der Verlauf kommt verschlüsselt mit.
- **Verschlüsselte Sicherung** (ab Werk aus) in einen Ordner deiner Wahl. Auf einem neuen Gerät spielst du Verlauf und Fotos damit zurück.
- **Archiv und eigene Töne:** Gespräche beiseitelegen und jedem einen eigenen Mitteilungston geben.
- **App-Sperre** mit Fingerabdruck. Gesperrt zeigen Mitteilungen keinen Inhalt.
- **Updates mit einem Tipp:** LiChat meldet neue Versionen von lisoftware.de und prüft vor der Installation Prüfsumme und Signatur. Abschaltbar.
- **Am Rechner** unter Ubuntu mit mehrzeiliger Eingabe, Tastenkürzeln, Videoanrufen, Sprachaufnahme und Fotos einfügen, hineinziehen und bearbeiten.

## Datenschutz

Jede Nachricht wird auf deinem Gerät verschlüsselt, mit **MLS (RFC 9420)**, und erst beim Empfänger wieder lesbar.
Der Server reicht nur verschlüsselte Pakete weiter und löscht sie, sobald sie abgeholt sind. Inhalte, Anhänge,
Gruppennamen und Kontaktlisten kennt er nicht. Es gibt keine Telefonnummer und keinen Push-Dienst von Google oder Apple:
Die App hält selbst die Verbindung zu deinem Server.

Lesebestätigung und Tipp-Anzeige sind ab Werk aus und gelten nur gegenseitig. KI ist nicht eingebaut.
Was die App tut und was nicht: [Transparenzbericht](docs/TRANSPARENZ-1.0.md). Wie wir sie prüfen und was noch fehlt: [Prüfbericht](docs/PRUEFBERICHT.md).

## Grundsätze

Alle Li-Apps folgen demselben Kompass:

- **Privatsphäre:** Deine Daten bleiben auf deinem Gerät oder deinem eigenen Server.
- **Kontrolle:** Jede Funktion lässt sich abschalten, nichts geschieht ungefragt.
- **Einfachheit:** Bedienung nach Apples Human Interface Guidelines, im Glas-Look von iOS 27.
- **Kostenlos für immer:** keine Käufe, keine Abos, keine Werbung, keine Telemetrie.

## Laden

- **Android:** APK unter [Releases](https://github.com/veritasX1/LiChat/releases) oder auf [lisoftware.de/lichat](https://lisoftware.de/lichat/). Prüfsummen in `SHA256SUMS`.
- **Ubuntu:** Paket `lichat-ubuntu-*.tar.gz` unter [Releases](https://github.com/veritasX1/LiChat/releases).
- **Eigener Server:** Docker und nginx, Anleitung in [docs/SERVER.md](docs/SERVER.md). Hilfe zur App: [docs/HILFE.md](docs/HILFE.md).

## Aufbau

| Ordner | Inhalt |
|---|---|
| `server/` | LiChat-Server: Einladungen, Geräte, MLS-Key-Packages, Postfach je Gerät, verschlüsselte Anhänge. Python mit der Standardbibliothek, dazu im Betrieb gunicorn und cryptography |
| `core/` | gemeinsamer Kern in Rust: OpenMLS (RFC 9420), Zustand verschlüsselt auf dem Gerät; Bindings für Kotlin (uniffi) und Python (pyo3) |
| `android/` | Android-App (Kotlin, Jetpack Compose) |
| `linux/` | Ubuntu-App (Python, GTK 4, libadwaita) und `lichat-cli` |
| `deploy/` | Docker und nginx für den eigenen Server |
| `docs/` | Architektur, Server-Anleitung, Hilfe, Transparenzbericht, [Fahrplan](docs/FAHRPLAN.md), [Konzept Serververbund](docs/SERVERVERBUND.md), [Sicherheitshinweise](docs/SICHERHEITSHINWEISE.md) |

## Bauen und testen

Die Android-App braucht [LiMaterial](https://github.com/veritasX1/LiMaterial) als Nachbarordner (`../LiMaterial` neben diesem Repo).
LiChat 1.0.74 ist mit dem Stand `834572c` gebaut.

```sh
cd core && cargo test                                  # zwei Geräte, Gruppe, Schlüsselwechsel, Fälschungen
cd server && python3 -m unittest discover -s tests -v  # Server, ohne Netz
LICHAT_DATA=/tmp/lichat python3 wsgi.py                # Server lokal auf 127.0.0.1:8090
cd android && ./gradlew assembleDebug                  # Android-App zum Ausprobieren, neben der richtigen
```

Vor der Android-App baut `tools/kern-android.sh` den Kern dafür, vor der Ubuntu-App `tools/kern-python.sh`. Für `assembleRelease` brauchst du
einen eigenen Signaturschlüssel, eingetragen in `android/keystore.properties`. Ohne ihn bricht der Bau ab.

```sh
cd android && ./gradlew testDebugUnitTest              # Tests der Android-App, ohne Gerät
cd linux/tests && PYTHONPATH=..:../../server python3 -m unittest    # Tests der Ubuntu-App ohne Fenster
cd linux/tests && PYTHONPATH=.. python3 test_gui.py    # ein Ablauf in Fenstern, ebenso die anderen test_gui_*.py; nur in einer unsichtbaren Sitzung
tools/alle-tests.sh                                    # alle Reihen ohne Fenster nacheinander, bei der ersten roten ist Schluss
```

## Lizenz

GNU General Public License, Version 3 ([LICENSE](LICENSE)) für Server, Kern, Ubuntu- und Android-App.
Die Paletten unter „Weitere Farben“ stammen aus dem GNOME-Terminal [Ptyxis](https://gitlab.gnome.org/chergert/ptyxis)
(GPL-3.0-or-later), umgerechnet für Sprechblasen.
Das Koppeln per Ton benutzt [ggwave](https://github.com/ggerganov/ggwave) von Georgi Gerganov (MIT, [core/ggwave](core/ggwave)).
Die Schriften für Texte auf Fotos und Videos sind Inter, Caveat, Pacifico, Lora, Anton und Courier Prime, alle unter der SIL Open Font License
([shared/schriften](shared/schriften), bis auf Lora auf lateinische Zeichen gekürzt).
Der Verlauf dieses Repos wurde bereinigt, um private Daten zu schützen.

---

LiChat ist ein privates, nichtkommerzielles Projekt von LiSoftware und steht in keiner Verbindung zu Apple Inc. oder Google.
Genannte Namen gehören ihren Inhabern. Es werden keine Grafiken oder Schriften von Apple mitgeliefert.
Alle Bilder zeigen erfundene Beispieldaten.
