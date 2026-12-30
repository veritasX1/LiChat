# LiChat – Prüfbericht

Stand: 30. Dezember 2026, für die Fassung 1.0.75.

Dieser Bericht zeigt, wie wir LiChat prüfen, was dabei herauskam und was noch fehlt. Wohin LiChat Daten schickt, steht im [Transparenzbericht](TRANSPARENZ-1.0.md).

## Das Wichtigste

- Wir prüfen jede Fassung, bevor sie erscheint: mit automatischen Tests und von Hand.
- Entwickelt und geprüft wird überwiegend von KI-Instanzen. Ein Mensch leitet das Projekt und entscheidet.
- Eine Prüfung durch unabhängige Fachleute gab es **noch nicht**, auch keine Zertifizierung.
- Ein Test mit Menschen, die LiChat nicht kennen, steht **noch aus**.
- Kein Test beweist, dass eine App fehlerfrei ist.

## Wer prüft

| Wer | Aufgabe |
|---|---|
| Olaf (Mensch) | leitet das Projekt, entscheidet über Ziele und Grenzen, benutzt LiChat im Alltag |
| Claude und Jean-Marie (KI) | entwickeln, schreiben die automatischen Tests |
| Michelle (KI) | prüft getrennt von der Entwicklung, ändert selbst keinen Quelltext |
| Muse (KI von Meta) | liest den öffentlichen Quelltext als zweite, fremde Meinung |

Claude, Jean-Marie und Michelle sind Instanzen von Claude, einer KI von Anthropic. Sie können dieselben Dinge übersehen. Deshalb liest mit Muse auch eine KI eines anderen Herstellers mit. Muse bekommt nur, was ohnehin öffentlich ist, nie Nachrichten oder Daten von Nutzern.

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
| Verständlichkeit | Sind Hilfe und Texte leicht zu verstehen? | von Muse aus Sicht von Anfängern gelesen, Verbesserungen vorgemerkt. Das ersetzt keinen Test mit Menschen. |
| Validierung | Kommen Menschen damit zurecht? | **noch nicht durchgeführt** |

## Automatische Tests

So viele Tests liefen am 30. Dezember 2026 für die Fassung 1.0.75, alle ohne Fehler. Kern und Server haben sich danach nicht mehr geändert:

| Teil | Tests | Wer hat gemessen |
|---|---|---|
| Verschlüsselung (Kern) | 99, zwei weitere werden übersprungen | Claude |
| Server | 252 | Claude |
| Android | 630 | Claude |
| Ubuntu | 761 | Jean-Marie |
| Ubuntu, Abläufe in echten Fenstern | 56 | Jean-Marie |

Nicht alle Reihen liefen auf demselben Rechner. Die Android-App aus dem Paket hat Michelle zusätzlich von Hand in einem virtuellen Handy geprüft. Das Update von 1.0.74 hat sie dort mit dem endgültigen Stand geprüft. Auf einem echten Handy hat sie das Update von einem Vorabstand auf den endgültigen Stand geprüft und die App dort kurz gestartet.

Sie prüfen zum Beispiel, ob gefälschte Nachrichten abgewiesen werden, ob beim Abbrechen etwas verloren geht, unter Ubuntu auch bei voller Platte, und ob der Server Inhalte lesen könnte. Die Tests liegen zum großen Teil beim Quelltext. Einige Testdateien veröffentlichen wir noch nicht. Die öffentlichen Tests decken deshalb nicht alles ab, was wir intern prüfen.

## Verifikation: Halten wir, was wir versprechen?

Muse hat 112 Aussagen aus Hilfe, Transparenzbericht, README und Webseite gesammelt und mit Quelltext und Tests verglichen. Muse hat dabei nur gelesen und nichts ausgeführt.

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
- Wir vergleichen die benutzten Bibliotheken mit einer öffentlichen Datenbank bekannter Sicherheitslücken. Unter Android umfasst das bisher nur die direkt eingebundenen.
- Der Pentest läuft nur gegen eigene Testserver und Testkonten, nie gegen echte Nutzer.

**Offene Punkte:** Es gibt gefundene Fehler, die noch nicht behoben sind. Einzelheiten zu Sicherheitslücken nennen wir erst, wenn eine Fassung mit der Behebung da ist. Sonst würden wir Angreifern helfen. Danach stehen sie in den [Sicherheitshinweisen](SICHERHEITSHINWEISE.md).

## Was noch fehlt

- eine Prüfung durch unabhängige Fachleute
- eine Validierung mit 3 bis 5 Menschen, die LiChat noch nicht kennen. Der Ablauf ist vorbereitet, voraussichtlich 2027.
- der Rest des Pentests
- Tests mit Vorleseprogrammen für blinde Menschen
- Funk (Meshtastic) mit einem echten Funkgerät, bisher nur nachgebildet

## Selbst nachprüfen

Der Quelltext ist öffentlich: github.com/veritasX1/LiChat. Die Android-App braucht dazu LiMaterial, das ebenfalls öffentlich ist. Wie du die Tests startest, steht im README.

Hast du eine Sicherheitslücke gefunden? [Melde sie vertraulich](https://github.com/veritasX1/LiChat/security/advisories/new).
