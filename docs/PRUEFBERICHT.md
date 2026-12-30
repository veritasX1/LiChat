# LiChat – Prüfbericht

Stand: 30. Dezember 2026, für die Fassung 1.1.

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

So viele Tests liefen am 30. Dezember 2026 für die Fassung 1.1. Im letzten Lauf waren alle ohne Fehler, was davor nicht klappte, steht darunter. Kern und Server haben sich seit 1.0.75 nicht geändert, ihre Zahlen stammen von dort:

| Teil | Tests | Wer hat gemessen |
|---|---|---|
| Verschlüsselung (Kern) | 99, zwei weitere werden übersprungen | Claude |
| Server | 252 | Claude |
| Android | 728 | Claude |
| Ubuntu | 910 | Jean-Marie |
| Ubuntu, Abläufe in echten Fenstern | 59 Abläufe | Jean-Marie |

Nicht alle Reihen liefen auf demselben Rechner. Vor dem letzten Lauf waren einzelne Tests rot. Dahinter steckten auch einzelne echte Fehler in den neuen Änderungen, unter Android und Ubuntu. Sie sind behoben. Die übrigen Tests passten nicht mehr zum neuen Ablauf oder zum Testrechner und sind berichtigt.

Michelle hat zusätzlich am fertigen Paket geprüft: das Android-Paket in einem virtuellen Handy, mit dem Update von 1.0.75, einem vollen Postfach, der älteren Fassung bei den anderen, vollem Speicher und einem Beenden mitten im Senden. Dabei fand sie in einem früheren Stand von 1.1 zwei Fehler, durch die Nachrichten verloren gehen konnten. Sie sind behoben, die Behebung ist am Paket geprüft. Dazu stellte sie einen Fehler nach, den es auch in 1.0.75 gibt: Ein Widerruf, eine Bearbeitung oder eine Reaktion ohne Verbindung kam nie bei den anderen an, sah aber erledigt aus. Auch das ist in 1.1 behoben. Am endgültigen Android-Paket hat sie das Update, das volle Postfach, das Beenden mitten im Senden, den Widerruf ohne Verbindung und den Weg zurück wiederholt. Voller Speicher und die ältere Fassung bei den anderen sind nur an früheren Ständen von 1.1 vom selben Tag geprüft. Auch der Weg zurück auf den Stand von 1.0.75 hat dort geklappt. Unter Ubuntu hat sie das fertige Paket mit eigenen Prüfprogrammen untersucht: Update von 1.0.75, Weg zurück und wieder nach vorn, volle Postfächer und gemischte Fassungen. Auf einem echten Handy lief ein früherer Stand von 1.1 vom selben Tag: Update von 1.0.75, Starten, Senden, Empfangen und ein Foto klappten. Der endgültige Stand ist dort installiert und läuft, das Senden und Empfangen haben wir damit dort nicht noch einmal geprüft.

**Neu in 1.1 geprüft: ein volles Postfach.** Dafür haben wir Gruppen nachgestellt, die sich oft ändern, während ein Gerät lange weg ist, auch gemischt mit der Fassung 1.0.75. Benutzen alle 1.1 und liegt das Gespräch auf einem einzigen Server, kamen in unseren Messungen alle Nachrichten an. Das galt auch, wenn sich die Gruppe weiter änderte, bevor das Gerät die nachgereichten Nachrichten abgeholt hatte. War ein Gerät weniger als 75 Sekunden ohne Verbindung und änderte sich die Gruppe in dieser Zeit oft, fehlten in einem Versuch Nachrichten. Diese Lücke ist noch offen. Einzelne Reaktionen gingen verloren, zum Beispiel wenn sie vor der Nachricht eintrafen. Das war schon in 1.0.75 so und ist noch nicht behoben. In Gesprächen über zwei Server können weiterhin Nachrichten fehlen. Hat jemand noch eine ältere Fassung, können Nachrichten fehlen. In einem Fall fehlen mit 1.1 sogar mehr als vorher: wenn ein zurückgekehrtes Gerät sofort selbst schreibt. Dafür kommt an, was es schreibt. Das steht auch in den Versionshinweisen.

Sie prüfen zum Beispiel, ob gefälschte Nachrichten abgewiesen werden, ob beim Abbrechen etwas verloren geht, unter Ubuntu auch bei voller Platte, und ob der Server Inhalte lesen könnte. Die Tests liegen zum großen Teil beim Quelltext. Einige Testdateien veröffentlichen wir noch nicht. Die öffentlichen Tests decken deshalb nicht alles ab, was wir intern prüfen.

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
