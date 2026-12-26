# Transparenzbericht LiChat 1.0

Stand: 26. Dezember 2026 (Android und Ubuntu 1.0.31) · geprüft von Michelle (Test) · Quelltext: github.com/veritasX1/LiChat

Dieser Bericht sagt in einfachen Worten, was LiChat auf deinem Gerät und auf dem Server tut, wohin es Verbindungen aufbaut und was es speichert. Jede Angabe lässt sich im Quelltext nachprüfen. Jeder Punkt richtet sich nach unserem Wertekompass: Privatsphäre zuerst, Kontrolle beim Menschen, einfach zu bedienen, kostenlos für immer.

## Kurz gesagt

- Deine Nachrichten gehen nur über **einen** Server: den, den du selbst einträgst. Ab Werk ist keiner eingetragen.
- Zwei weitere Verbindungen gibt es, beide in deiner Hand: Die Android-App fragt lisoftware.de nach Updates (abschaltbar), und ein Signal-Sticker-Paket lädt LiChat nur, wenn du es verlangst.
- Nachrichten, Fotos, Sprachnachrichten und Dateien sind **Ende-zu-Ende-verschlüsselt** (MLS nach RFC 9420). Der Server leitet nur Pakete weiter, die er nicht lesen kann.
- Keine Werbung, keine Tracker, keine Telemetrie, keine Google-Dienste, kein Firebase.
- Keine Telefonnummer, kein Adressbuch-Hochladen. Du meldest dich mit einer Einladung und einem frei gewählten Namen an.
- Der Server löscht Nachrichten, sobald dein Gerät sie abgeholt hat.

## Verbindungen

| Wohin | Wann | Wozu |
|---|---|---|
| Dein LiChat-Server | solange die App läuft, als wartende Abfrage | Nachrichten senden und abholen, Schlüssel austauschen |
| lisoftware.de (nur Android, APK von lisoftware.de oder GitHub) | höchstens alle 12 Stunden, abschaltbar unter Einstellungen → Updates, und wenn du selbst suchst | fragen, ob es eine neue Version gibt, und sie laden, wenn du auf die Mitteilung tippst |
| cdn.signal.org | nur wenn du einen Signal-Sticker-Link einfügst und das Laden bestätigst | dieses eine Sticker-Paket holen, danach liegt es auf deinem Gerät |
| sonst nirgendwohin | | |

- Mitteilungen laufen über eine eigene, dauerhafte Verbindung zu deinem Server, nicht über Google-Push.
- Links in Nachrichten werden erkannt, aber erst geöffnet, wenn du sie antippst, im Browser deiner Wahl. LiChat lädt **keine Link-Vorschauen** aus dem Netz.
- Die Update-Suche überträgt keine Kennung und keine Gerätedaten. Wie bei jedem Abruf sieht der Server die IP-Adresse. Vor der Installation prüft LiChat Prüfsumme, Signatur und Paketname. Unter Ubuntu gibt es keine Update-Suche.
- Keine Karten, keine GIF-Suche, keine Schriftarten aus dem Netz.
- Die App erlaubt nur verschlüsselte Verbindungen (HTTPS). Unverschlüsseltes HTTP ist gesperrt.

## Berechtigungen (Android)

| Berechtigung | Wofür | Wann gefragt |
|---|---|---|
| Internet, Netzwerkstatus | Verbindung zum Server, Neuverbindung bei Netzwechsel | nie gefragt (Systemrecht) |
| Mitteilungen | neue Nachrichten anzeigen | beim ersten Start |
| Vordergrunddienst, Start nach Neustart | die Verbindung halten, auch nach einem Neustart | nie gefragt (Systemrecht) |
| Akku-Optimierung ausnehmen | damit Nachrichten im Ruhezustand ankommen | einmal, du kannst ablehnen |
| Mikrofon | Sprachnachrichten, „Akustisch empfangen“ (höchstens 60 Sekunden, ohne Aufnahme), Akustikkopplung (nur solange sie im Gespräch eingeschaltet ist, ohne Aufnahme) | erst beim Tippen darauf |
| Kamera | QR-Code scannen, Foto aufnehmen | erst bei Benutzung, Kamera ist optional |
| Geräte in der Nähe (Android 12+), Bluetooth (bis Android 11) | kurze Nachrichten per Bluetooth, nur solange es im Gespräch eingeschaltet ist; nie zur Ortsbestimmung | erst beim Tippen darauf |
| Bildschirmfoto erkennen (Android 14+) | Hinweis, wenn jemand ein Einmal-Bild abfotografiert | nie gefragt (Systemrecht) |
| Pakete installieren, Updates ohne Rückfrage | eine neue LiChat-Version einspielen, sonst nichts | beim ersten Update fragt Android nach |
| Biometrie | App-Sperre mit Fingerabdruck oder Bildschirmsperre | nur wenn du die App-Sperre einschaltest |

Keine Berechtigung für Kontakte, Standort, Speicher oder Fotos. Fotos wählst du über die Fotoauswahl des Systems aus, LiChat sieht nur die Bilder, die du antippst. Bibliotheken bringen keine weiteren Berechtigungen mit.

## Was auf deinem Gerät liegt

- Konto, Schlüssel, Gespräche und Profil, verschlüsselt mit AES-256-GCM. Der Schlüssel liegt auf Android im Keystore, unter Ubuntu im GNOME-Schlüsselbund.
- Keine Sicherung in eine Cloud (Android-Backup ist ausgeschaltet).
- Beim Senden entfernt LiChat aus Fotos die Ortsangabe, Kameradaten und Zeitstempel (EXIF). Auch aus Videos, Sprachnachrichten und GIFs werden Zusatzdaten entfernt.
- Entwürfe bleiben nur auf diesem Gerät.

## Was der Server sieht und speichert

**Er kann nicht lesen:** Inhalte von Nachrichten und Anhängen, Gruppennamen, Gruppenbilder, Profilbilder.

**Er speichert nicht,** wer eine Nachricht geschickt hat. Beim Senden meldet sich dein Gerät aber mit seinem Zugangs-Token an, in diesem Moment könnte er es also wissen.

**Er sieht:** an welche Geräte ein Paket geht, wie groß es ist und wann es kommt, die Benutzernamen und die Anzahl der Geräte je Konto. IP-Adressen nutzt er nur kurz im Speicher, um Missbrauch zu bremsen. Ein Zugriffsprotokoll führt der Server nicht (seit 1.0.20; davor schrieb er Pfade mit Benutzernamen und Codes in ein kleines, sich selbst überschreibendes Protokoll, ohne IP-Adressen und Inhalte). Bei einem Fehler notiert er nur die Art der Anfrage und die Stelle im Programm.

**Akustikkopplung** (Mikrofon und Töne erst nach deinem Tippen darauf): Die Nachrichten sind auch als Ton Ende-zu-Ende-verschlüsselt. Alle in Hörweite können die Töne aufnehmen, aber nicht lesen. Eine abgespielte Aufnahme erkennt LiChat und verwirft sie. Der Schlüssel wechselt mit jeder Änderung des Gesprächs, nicht mit jeder Nachricht: Wer später dein entsperrtes Gerät in die Hand bekommt, könnte Aufnahmen aus dieser Zeit entschlüsseln. Ändert sich ein Gespräch zu zweit, zum Beispiel durch ein neues Gerät, hebt LiChat den vorigen Schlüssel bis zu einer Woche auf dem Gerät auf, höchstens drei davon. Sonst könnten sich zwei Geräte ohne Netz nicht verstehen, wenn nur eines von der Änderung weiß. Wird ein Gerät entfernt, löscht LiChat die alten Schlüssel, sobald es davon erfährt. Danach geht die Nachricht auch über den Server, wie jede andere.

**Bluetooth ohne Netz** (erst nach deinem Tippen darauf): Die Nachrichten sind genauso verschlüsselt wie bei der Akustikkopplung, mit denselben Schlüsseln. Dein Handy sendet dabei nur eine Zufallskennung aus, die aus dem Schlüssel des Gesprächs entsteht und alle 15 Minuten wechselt. Einen Namen sendet es nicht mit, und Android wechselt die Funkadresse von selbst. Trotzdem gilt: Wer in Reichweite ist, sieht, dass ein Gerät funkt. Wer sich gezielt damit verbindet, kann den Bluetooth-Namen deines Handys auslesen, den Android jedem verbundenen Gerät nennt. Ein Rechner mit Ubuntu sucht nur und kündigt sich nie an, zeigt beim Verbinden aber seine feste Bluetooth-Adresse. Nach „Fertig“ ist der Funk von LiChat aus.

**Kontakte teilen:** Wer deinen Kontakt hat, kann ihn an andere weitergeben: Benutzername, Server und den Fingerabdruck deiner Schlüssel, nie deinen Namen oder dein Bild. Du erfährst davon nichts. Beim Empfänger gilt er immer als ungeprüft.

**Er ordnet Gruppenänderungen** (seit 1.0.23): Nimmst du jemanden auf oder entfernst jemanden, fragt dein Gerät den Server, ob gerade jemand anderes schneller war. So kann sich eine Gruppe nicht mehr spalten. Der Server erfährt dabei, dass dein Gerät eine Gruppe mit dieser Kennung ändert, aber nicht, was sich ändert oder wie die Gruppe heißt. Wer die Gruppe geändert hat, speichert er nicht.

**Er speichert und löscht:**

| Was | wie lange |
|---|---|
| Nachrichten | bis dein Gerät sie abgeholt hat, sonst höchstens 30 Tage |
| Anhänge (verschlüsselt) | 30 Tage |
| Einmal-Bilder | bis alle sie geöffnet haben, sonst 14 Tage |
| Einladungen | 7 Tage (vom Nutzer), 14 Tage (vom Betreiber), 10 Minuten (per Ton) |
| Wer sich mit einer Einladung per Ton angemeldet hat | 1 Stunde, nur für den Einladenden abrufbar |
| Reihenfolge der Änderungen je Gruppe: eine Kennung ohne Namen, eine laufende Nummer, die verschlüsselte Änderung | 30 Tage, die letzte Nummer ohne Inhalt bis zu 1 Jahr |
| Kontakt-PIN, Kopplungscode | 10 Minuten |
| Anmeldeschlüssel der Geräte | nur als Prüfsumme |

## Bibliotheken

- **Android:** AndroidX (Core, Activity, Lifecycle, Compose, ExifInterface, CameraX), ZXing (nur die QR-Code-Berechnung, ohne Google-Dienste), JNA.
- **Verschlüsselung (Rust-Kern):** OpenMLS mit RustCrypto, AES-GCM.
- **Koppeln und Nachrichten per Ton (Rust-Kern):** ggwave mit Reed-Solomon von Mike Lubinets (beide MIT).
- **Ubuntu:** GTK 4, libadwaita, GStreamer (Sprachaufnahme, Koppeln per Ton), libsecret (Schlüsselbund), Python cryptography.
- **Server:** nur die Python-Standardbibliothek, im Docker-Abbild zusätzlich gunicorn.
- Keine Werbe-, Analyse- oder Absturz-Bibliotheken.

## Unser Wertekompass

| Grundsatz | Stand in 1.0 |
|---|---|
| Privatsphäre zuerst | Ende-zu-Ende-verschlüsselt, keine Telefonnummer, Metadaten aus Medien entfernt, Server löscht sofort. ✔ |
| Kontrolle beim Menschen | eigener Server möglich, Lesebestätigungen und Tipp-Anzeige ab Werk aus, Mitteilungsvorschau ab Werk aus, App-Sperre wählbar. ✔ |
| Netz nur, wenn nötig | Nachrichten nur über deinen eigenen Server, Update-Suche abschaltbar, keine Vorschauen aus dem Netz. ✔ |
| Keine KI ab Werk | LiChat enthält keine KI. ✔ |
| Kostenlos für immer | keine Käufe, keine Abos, keine Werbung. Quelltext unter GPL-3.0. ✔ |

## Was wir noch verbessern wollen

- Die Anmeldung am Server nutzt einen geheimen Geräteschlüssel (Bearer-Token über HTTPS). Geplant ist, dass jedes Gerät seine Anfragen zusätzlich selbst signiert.
- Der Server kann sehen, welche Pakete zur selben Unterhaltung gehören (die MLS-Gruppenkennung ist ein zufälliger Wert, aber sie wiederholt sich).
- Neue Gruppenmitglieder und neue Geräte sehen ältere Nachrichten nicht (außer der einmaligen Übertragung beim Koppeln). Das ist so gewollt, kann aber überraschen.

Fragen oder Fehler? Schreib uns über die Hilfeseite.
