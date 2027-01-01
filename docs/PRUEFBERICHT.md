# LiChat – Prüfbericht

Stand: 1. Januar 2027, für die Fassung 1.4.

Wohin LiChat Daten schickt, steht im [Transparenzbericht](TRANSPARENZ-1.0.md).

## Das Wichtigste

- Wir prüfen jede Fassung, bevor sie erscheint: mit automatischen Tests und von Hand.
- Entwickelt und geprüft wird LiChat überwiegend von KI. Ein Mensch leitet das Projekt und entscheidet.
- Unabhängige Fachleute haben LiChat noch nicht geprüft, und ein Zertifikat hat es nicht. Auch Menschen, die es nicht kennen, haben es noch nicht getestet.
- Kein Test beweist, dass eine App fehlerfrei ist.

## Wer prüft

| Wer | Aufgabe |
|---|---|
| Olaf (Mensch) | leitet das Projekt, entscheidet über Ziele und Grenzen, benutzt LiChat im Alltag |
| Claude und Jean-Marie (KI) | entwickeln, schreiben die automatischen Tests |
| Michelle (KI) | prüft getrennt von der Entwicklung, ändert selbst keinen Quelltext |
| Adelaine (KI) | liest Änderungen unabhängig von der Entwicklung gegen |
| Jaques (KI) | Qualitätssicherung: prüft in Stichproben, ob die Nachweise stimmen und vollständig sind |
| Muse (KI von Meta) | liest den öffentlichen Quelltext als zweite, fremde Meinung |

Claude, Jean-Marie, Michelle, Adelaine und Jaques sind Instanzen von Claude, einer KI von Anthropic. Sie können dieselben Dinge übersehen. Deshalb liest mit Muse auch eine KI eines anderen Herstellers mit. Muse bekommt nur, was ohnehin öffentlich ist, nie Nachrichten oder Daten von Nutzern.

In der App selbst steckt keine KI.

## Was wir prüfen

| Prüfung | Frage | Stand |
|---|---|---|
| Automatische Tests | Funktioniert noch alles? | läuft vor jeder Fassung, nach letzten kleinen Änderungen nur der betroffene Teil |
| Prüfung am Gerät | Klappt es auch auf dem Bildschirm? | an Android und Ubuntu, nicht jede Funktion bei jeder Fassung |
| Code-Review | Ist der Quelltext richtig und sicher geschrieben? | Kern, Server, Android und Ubuntu durchgesehen (nicht jede Zeile), Dezember 2026 |
| Bedrohungsanalyse | Wer könnte angreifen, und wie? | erstellt, 20 Prüffälle daraus abgeleitet |
| Pentest | Kommt man wirklich hinein? | begonnen, noch nicht abgeschlossen |
| Verifikation | Tut LiChat, was wir versprechen? | 112 Aussagen mit dem Quelltext verglichen |
| Verständlichkeit | Sind Hilfe und Texte leicht zu verstehen? | von Muse aus Sicht von Anfängern gelesen, Verbesserungen vorgemerkt. |
| Validierung | Kommen Menschen damit zurecht? | **noch nicht durchgeführt** |

## Automatische Tests

Diese Tests liefen am 1. Januar 2027 für die Fassung 1.4. Nur die Zahl für den Kern ist älter, denn er hat sich seit 1.1 nicht geändert. Was nicht gleich klappte, steht unter der Tabelle.

| Teil | Tests | Gezählt von |
|---|---|---|
| Verschlüsselung (Kern) | 99, zwei weitere liefen nicht mit | Claude |
| Server | 261 | Claude |
| Android | 892 | Claude |
| Ubuntu | 1116 in 68 Testdateien, zwei davon zählen nicht einzeln mit | Jean-Marie |
| Ubuntu, Abläufe in echten Fenstern | 67 | Jean-Marie |

Die automatischen Tests prüfen zum Beispiel, ob LiChat gefälschte Nachrichten abweist, ob beim Abbrechen etwas verloren geht und ob der Server Inhalte lesen könnte. Unter Ubuntu prüfen sie auch, was bei voller Festplatte geschieht. Die Tests liegen zum großen Teil beim Quelltext. Einige Testdateien veröffentlichen wir noch nicht. Die öffentlichen Tests decken deshalb nicht alles ab, was wir intern prüfen.

Nicht alle Tests liefen auf demselben Rechner. Unter Android schlugen zuerst drei fehl: Zwei Tests waren selbst veraltet, der dritte fand zwei Bibliotheken, die in der Lizenzliste fehlten. Danach liefen alle Android-Tests noch einmal, ohne Fehler und ohne ausgelassene Tests. Kurz vor der Veröffentlichung fiel auf, dass Ubuntu und Server sich noch als 1.3 meldeten. Auch das ist behoben. Danach liefen alle Tests für Server und Ubuntu noch einmal.

**Die Android-Datei zum Herunterladen, auf einem virtuellen Handy** (Android 13), mit eigenem Testserver und erfundenen Personen: Michelle hat das Update von 1.1, das Koppeln, einen Serverausfall und den Wechsel auf ein neues Gerät geprüft, das Abmelden eines Geräts, die Rückkehr aus einer Sicherung, dazu die Neuerungen: Einstellungen durchsuchen, Lizenzen, zur ersten ungelesenen Nachricht springen, Weiterleiten, privat antworten, lange Texte, Serverstörung, Querformat, Umfrage ohne Verbindung, erster Start, Tonaufnahmen in fünf Formaten. Alles bestanden.

**Auf einem echten Handy** im WLAN hat Michelle eine Testfassung aus demselben Quelltext geprüft: Update, Nachrichten in beide Richtungen, ein Foto empfangen, Mitteilung, Notiz an mich, zwei Sprachanrufe und ein Videoanruf. Ton und Bild kamen in beide Richtungen an. Alles bestanden. Die Datei zum Herunterladen selbst lief dort nicht.

**Das Ubuntu-Paket zum Herunterladen:** LiChat 1.1 hat das Paket selbst gefunden, geladen und eingerichtet. Ein beschädigtes Paket und eines mit falscher Unterschrift lehnt LiChat ab und ändert dabei nichts. Nach dem Update, nach dem Rückweg auf 1.1 und nach erneutem Update waren alle Nachrichten und Dateien lesbar. Geprüft mit einer Testunterschrift. Die echte entsteht erst beim Hochladen.

**Nicht geprüft:** Anrufe über das Mobilfunknetz, der Betrieb über viele Stunden, Funk mit einem echten Meshtastic-Gerät, Vorleseprogramme. Auf dem echten Handy haben wir auch kein Foto verschickt und keine Sicherung zurückgespielt.

**Bekannte Lücken:**
- Widerrufst du eine Nachricht, die du über ein Mastodon-Konto geschickt hast, löscht LiChat sie dort sofort und ohne Nachfrage.
- Manche Anfragen nennen dem Server die Technik des Geräts, siehe [Transparenzbericht](TRANSPARENZ-1.0.md).
- War ein Ubuntu-Rechner während eines Videoanrufs überlastet, kann das Bild der anderen Person danach ruckeln oder stocken.
- In Gesprächen über zwei Server oder mit älteren Fassungen können Nachrichten fehlen.

## Verifikation: Halten wir, was wir versprechen?

Muse hat am Stand 1.0.73 112 Aussagen aus Hilfe, Transparenzbericht, README und Webseite gesammelt und mit Quelltext und Tests verglichen. Muse hat dabei nur gelesen und nichts ausgeführt.

| Urteil von Muse | Aussagen |
|---|---|
| belegt | 15 |
| teilweise belegt | 78 |
| widerspricht | 10 |
| im Quelltext gesehen, ohne ausreichenden Test | 4 |
| durch Lesen nicht prüfbar | 5 |

„Teilweise“ heißt meist: Der Kern stimmt, aber eine Ausnahme steht nicht dabei oder ein Test fehlt.

Die meisten Widersprüche haben wir selbst nachgeprüft, die „teilweise“ belegten Aussagen erst zum kleinen Teil. In einigen Punkten hatte Muse recht: Mehrere Texte waren zu einfach. So stand in der Hilfe, nur Nachrichten ins Fediverse seien unverschlüsselt. Das gilt aber auch für das Mastodon-Konto, für Morsen und für Rundrufe. In anderen Punkten sehen wir es anders als Muse.

## Code-Review und Sicherheit

- Ein Hinweis von Muse gilt für uns erst, wenn wir ihn am Quelltext oder mit einem eigenen Versuch bestätigt haben. Manche waren falsch oder zu hoch eingestuft.
- Bestätigte Fehler bekommen eine Karte mit Ablauf, Erwartung und Beobachtung. Nach der Behebung wird noch einmal geprüft.
- Wir vergleichen die benutzten Bibliotheken mit einer öffentlichen Datenbank bekannter Sicherheitslücken, unter Android jetzt auch die mittelbar eingebundenen.
- Der Pentest läuft nur gegen eigene Testserver und Testkonten, nie gegen echte Nutzer.

**Offene Punkte:** Es gibt gefundene Fehler, die noch nicht behoben sind. Einzelheiten zu Sicherheitslücken nennen wir erst, wenn eine Fassung mit der Behebung da ist. Sonst würden wir Angreifern helfen. Danach stehen sie in den [Sicherheitshinweisen](SICHERHEITSHINWEISE.md).

## Was noch fehlt

- eine Prüfung durch unabhängige Fachleute
- ein vollständiges Review: Adelaine hat zu 1.4 die Teile gelesen, die für die Sicherheit wichtig sind, nicht jede Zeile
- eine Validierung mit 3 bis 5 Menschen, die LiChat noch nicht kennen. Der Ablauf ist vorbereitet, voraussichtlich 2027.
- der Rest des Pentests
- Tests mit Vorleseprogrammen für blinde Menschen
- Funk (Meshtastic) mit einem echten Funkgerät, bisher nur nachgebildet

## Selbst nachprüfen

Der Quelltext ist öffentlich: github.com/veritasX1/LiChat. Die Android-App braucht dazu LiMaterial, das ebenfalls öffentlich ist. Wie du die Tests startest, steht im README.

Hast du eine Sicherheitslücke gefunden? [Melde sie vertraulich](https://github.com/veritasX1/LiChat/security/advisories/new).
