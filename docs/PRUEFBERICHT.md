# LiChat – Prüfbericht

Stand: 2. Januar 2027, für die Fassung 1.5.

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

Diese Tests liefen am 2. Januar 2027 für die Fassung 1.5. Was nicht gleich klappte, steht unter der Tabelle.

| Teil | Tests | Gezählt von |
|---|---|---|
| Verschlüsselung (Kern) | 97, zwei weitere liefen nicht mit | Claude |
| Server | 261 | Jean-Marie |
| Android | 1001, dazu 17 Bildaufnahmen, die nicht mitliefen | Claude |
| Ubuntu | 1207 in 73 Testdateien | Michelle |
| Ubuntu, Abläufe in echten Fenstern | 67 | Jean-Marie |

Die automatischen Tests prüfen zum Beispiel, ob LiChat gefälschte Nachrichten abweist, ob beim Abbrechen etwas verloren geht und ob der Server Inhalte lesen könnte. Unter Ubuntu prüfen sie auch, was bei voller Festplatte geschieht. Die Tests liegen zum großen Teil beim Quelltext. Einige Testdateien veröffentlichen wir noch nicht. Die öffentlichen Tests decken deshalb nicht alles ab, was wir intern prüfen.

Nicht alle Tests liefen auf demselben Rechner. Am Server schlug zuerst ein Test fehl, weil er noch den alten Ablauf beim Verbinden erwartete. Nach der Korrektur liefen alle. Unter Android schlug auf dem öffentlichen Quelltext zuerst ein Test fehl, weil ein Bild hinter einer Mastodon-Warnung zu spät erschien. Bei der Wiederholung liefen alle. Die Ursache klären wir noch. Unter Ubuntu fielen auf dem gemeinsamen Stand ein fehlender Bindestrich in einem Hinweis und ein Fehler in einem Test auf. Beides ist berichtigt. Die Tests für Ubuntu hat Michelle am endgültigen Stand selbst laufen lassen. Die Abläufe in echten Fenstern liefen kurz davor. Nach der letzten Textänderung lief nur der betroffene Ablauf noch einmal.

**Die Android-Datei zum Herunterladen, auf einem virtuellen Handy** (Android 13), mit eigenem Testserver und erfundenen Personen: Michelle hat das Update von 1.4 geprüft, auch mit zwei Geräten, das Verbinden zweier Geräte mit „Ja“ und mit „Nein“, die Rückkehr aus einer Sicherung, den Abbruch der Verbindung beim Anlegen eines Gesprächs, vollen Speicher beim Senden und ein Gespräch im dunklen Modus mit doppelt so großer Schrift. Alles bestanden. Das war noch eine Vorabfassung. Danach änderte sich nur, wie LiChat gedrehte und gespiegelte Fotos anzeigt und sendet. An der endgültigen Datei haben wir das Update und die Fotos noch einmal geprüft.

**Fotos**, ebenfalls auf dem virtuellen Handy: Zwölf Testbilder in verschiedenen Lagen, JPEG und HEIC, kamen aufrecht an und stimmten mit dem Original überein. Nicht von Hand geprüft: Profilbild, Sticker, Zuschneiden, Markieren und Senden als Datei. Dafür gibt es einen automatischen Test.

**Auf einem echten Handy:** Auf einem moto g84 haben wir erst von 1.4 auf eine Vorabfassung von 1.5 aktualisiert und dann auf die endgültige. Die Bilder waren danach noch da, Nachrichten gingen in beide Richtungen, LiChat stürzte nicht ab. In der Vorabfassung fiel auf, dass Selfies auf dem Kopf ankamen. Das ist behoben: Mit der endgültigen Fassung kamen ein neues Selfie und zwei Fotos der hinteren Kamera, hoch und quer, richtig herum an.

**Das Ubuntu-Paket zum Herunterladen:** Sicherungen aus 1.1, 1.2 und 1.4 ließen sich in 1.5 zurückholen, mit vollständigem Verlauf und einer Datei. Auch der Weg zurück auf 1.4 klappte. Geprüft hat Michelle den Kern der App ohne Oberfläche. Nach diesen Prüfungen haben wir das Paket noch einmal gepackt, dabei änderten sich nur Kommentare im Programmtext, zwei Bindestriche und die laufende Nummer.

**Nicht geprüft:** Anrufe zwischen 1.4 und 1.5, Anrufe über das Mobilfunknetz, der Rückweg auf 1.4 unter Android, der Betrieb über viele Stunden, Funk mit einem echten Meshtastic-Gerät, Vorleseprogramme.

**Bekannte Lücken:**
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

Die meisten Widersprüche haben wir selbst nachgeprüft, die „teilweise“ belegten Aussagen erst zum kleinen Teil. In einigen Punkten hatte Muse recht: Mehrere Texte waren zu einfach. So stand in der Hilfe, nur Nachrichten ins Fediverse seien unverschlüsselt. Das gilt aber auch für den Mastodon-Account, für Morsen und für Rundrufe. In anderen Punkten sehen wir es anders als Muse.

## Code-Review und Sicherheit

- Ein Hinweis von Muse gilt für uns erst, wenn wir ihn am Quelltext oder mit einem eigenen Versuch bestätigt haben. Manche waren falsch oder zu hoch eingestuft.
- Bestätigte Fehler bekommen eine Karte mit Ablauf, Erwartung und Beobachtung. Nach der Behebung wird noch einmal geprüft.
- Wir vergleichen die benutzten Bibliotheken mit einer öffentlichen Datenbank bekannter Sicherheitslücken, unter Android jetzt auch die mittelbar eingebundenen.
- Der Pentest läuft nur gegen eigene Testserver und Testaccounts, nie gegen echte Nutzer.

**Offene Punkte:** Es gibt gefundene Fehler, die noch nicht behoben sind. Einzelheiten zu Sicherheitslücken nennen wir erst, wenn eine Fassung mit der Behebung da ist. Sonst würden wir Angreifern helfen. Danach stehen sie in den [Sicherheitshinweisen](SICHERHEITSHINWEISE.md).

## Was noch fehlt

- eine Prüfung durch unabhängige Fachleute
- ein vollständiges Review: Adelaine hat zu 1.5 die geänderten Teile gelesen, die für die Sicherheit wichtig sind, nicht jede Zeile
- eine Validierung mit 3 bis 5 Menschen, die LiChat noch nicht kennen. Der Ablauf ist vorbereitet, voraussichtlich 2027.
- der Rest des Pentests
- Tests mit Vorleseprogrammen für blinde Menschen
- Funk (Meshtastic) mit einem echten Funkgerät, bisher nur nachgebildet

## Selbst nachprüfen

Der Quelltext ist öffentlich: github.com/veritasX1/LiChat. Die Android-App braucht dazu LiMaterial, das ebenfalls öffentlich ist. Wie du die Tests startest, steht im README.

Hast du eine Sicherheitslücke gefunden? [Melde sie vertraulich](https://github.com/veritasX1/LiChat/security/advisories/new).
