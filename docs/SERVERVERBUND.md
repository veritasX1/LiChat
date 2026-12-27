# LiChat – Konzept: Server miteinander verbinden

Stand: 27. Dezember 2026. **In Erprobung.** Schritt 1 und 2 sind seit 1.0.47 in den Apps, die übrigen Schritte sind gebaut und seit 1.0.53 dabei. Geprüft sind sie bisher nur mit Testservern. Ab Werk ist die Verbindung zu anderen Servern aus. Einrichten: [SERVER.md](SERVER.md).

## Das Ziel

Jeder kann seinen eigenen LiChat-Server betreiben und trotzdem mit Leuten auf anderen Servern schreiben, so wie bei Mastodon oder E-Mail. Man braucht nur ein Konto.

## So fühlt es sich an

- Jeder hat eine Adresse, zum Beispiel erna@chat.example.org. Auf dem eigenen Server reicht weiter der Name.
- Kontakt aufnehmen geht wie heute: QR-Code scannen oder Link antippen. Die App merkt selbst, dass die andere Person auf einem anderen Server ist.
- Gespräche, Gruppen, Fotos und Sprachnachrichten funktionieren genauso wie auf dem eigenen Server. In den Infos einer Person steht ihre ganze Adresse.
- Ist der andere Server aus, steht an der Nachricht „Wartet“. Sie geht von selbst raus, sobald er wieder da ist.

## So funktioniert es

Erna schreibt an Bernd: Ernas App → Ernas Server → Bernds Server → Bernds App

- Die App spricht nur mit dem eigenen Server. Bernds Server erfährt deshalb nicht, von welchem Internetanschluss Erna schreibt.
- Verschlüsselt wird wie heute auf den Geräten. Beide Server reichen nur verschlossene Pakete weiter.
- Fotos und Dateien bleiben verschlüsselt auf dem Server des Absenders. Bernds Server holt sie dort ab, wenn Bernd sie öffnet, und behält keine Kopie.

## Wer erfährt was

- Inhalte, Dateinamen und Gruppennamen: niemand außer den Beteiligten.
- Ernas Server: dass Erna gerade etwas an Bernds Server schickt und an welche Geräte.
- Bernds Server: dass von Ernas Server etwas für Bernds Geräte kommt, wann und wie groß. Beim Zustellen nennt Ernas Server Ernas Namen nicht.
- Beim ersten Kontakt fragt Ernas Server nach Bernds öffentlichen Schlüsseln. Auch dabei nennt er Erna nicht.
- Auf sehr kleinen Servern lässt sich trotzdem erraten, wer schreibt. Hat ein Server nur einen Nutzer, ist es immer derselbe. Das lässt sich nicht vermeiden und kommt offen in den Transparenzbericht.

## Schutz vor Fremden und Spam

- Es gibt kein öffentliches Verzeichnis und keine Suche über Server.
- Jede Person hat einen Zustellschlüssel. Er steckt im QR-Code und im Link. Ohne ihn nimmt der Server von außen keine Nachrichten an, höchstens eine Anfrage.
- Wer jemanden blockiert, bekommt automatisch einen neuen Zustellschlüssel. Alle anderen Kontakte erhalten ihn verschlüsselt. Ein alter, noch nicht benutzter QR-Code gilt danach nicht mehr.
- Wer deine Adresse kennt, darf anfragen. Das ist ab Werk an, jeder kann es in den Einstellungen abschalten.
- Eine Anfrage zeigt nur Name und Adresse, keinen Text, kein Bild und keinen Link. Schreiben kann die Person erst, wenn du annimmst.
- Anfragen landen gesammelt unter „Anfragen“, ohne Ton. Du kannst annehmen, löschen oder blockieren. Der Absender erfährt nicht, ob du abgelehnt hast.
- Jede Person kann nur eine offene Anfrage an dich haben, und je Server gilt eine Obergrenze pro Tag.
- Ob es eine Adresse gibt oder ob sie Anfragen abgeschaltet hat, verrät der Server nicht. Er antwortet immer gleich.
- Der QR-Code enthält auch den Fingerabdruck der Person. Ein fremder Server kann dann niemanden unbemerkt unterschieben.

## Für Betreiber

- Die Verbindung zu anderen Servern ist ab Werk aus.
- Beim Einschalten gibt es zwei Möglichkeiten: „Alle Server außer gesperrten“ oder „Nur Server auf meiner Liste“.
- Server lassen sich jederzeit sperren. Grenzen für Menge und Größe gelten je Server.
- Die Adresse eines Servers sollte man nicht mehr ändern, weil alle Namen daran hängen. Der Einrichtungsassistent weist darauf hin.

## Was zuerst gelöst werden muss: Gruppen

Ändern heute zwei Leute im selben Moment eine Gruppe, zum Beispiel nimmt jeder jemanden auf, verstehen sich ihre Geräte danach nicht mehr. Das haben wir mit dem LiChat-Kern nachgestellt. Bisher hilft nur, die Person neu in das Gespräch aufzunehmen. Über mehrere Server würde es häufiger passieren.

Lösung: Für jede Gruppe führt ein Server eine kleine Reihenfolge-Liste. Vor einer Änderung fragt die App dort nach. Die erste gewinnt, die zweite wird automatisch neu angesetzt.

- Die Liste enthält eine Zufallskennung und eine laufende Nummer, keine Namen und keine Mitglieder.
- Nachrichten laufen nicht darüber. Fällt dieser Server aus, kann man weiterschreiben, nur Mitglieder ändern geht so lange nicht.
- Das behebt den Fehler auch auf einem einzelnen Server und lohnt sich deshalb sofort.

## Die Schritte

1. Reihenfolge-Liste für Gruppen, noch ohne fremde Server.
2. Ganze Adressen in Konten, QR-Codes und Links. Bestehende Konten laufen ohne neue Anmeldung weiter.
3. Zwei Server verbinden: Einzelgespräche mit Text.
4. Fotos, Dateien, Sprachnachrichten und Gruppen über Server.
5. Schalter und Sperrliste für Betreiber, Anleitung, Transparenzbericht.

Jeder Schritt wird mit zwei Testservern geprüft, bevor der nächste beginnt.

## Was bewusst nicht dabei ist

- Umzug eines Kontos auf einen anderen Server. Das wird ein eigenes Thema.
- Mehrere Konten in einer App. Mit der Verbindung braucht das kaum noch jemand.
- Matrix. Die Verbindung zum Fediverse ist als späterer Schritt vorgesehen, siehe nächster Abschnitt.

## Passt das zum Fediverse?

Ja in der Idee und in den Adressen, aber nicht als Grundlage für private Gespräche.

- Gleich: eigene Server, die miteinander sprechen, und Adressen wie name@server.
- Anders: Das Fediverse ist für Öffentliches gemacht. Private Nachrichten bei Mastodon sind heute nicht Ende-zu-Ende verschlüsselt, die Betreiber können sie lesen. Außerdem steht im Umschlag, wer an wen schreibt.
- Das ändert sich gerade: Eine Arbeitsgruppe beim W3C entwirft verschlüsselte Nachrichten für das Fediverse, und zwar mit MLS, demselben Verfahren wie in LiChat. Laut Berichten vom April 2026 ist es noch ein Entwurf, Mastodon rechnet mit dem Einbau im Jahr 2027.
- Empfehlung: LiChat-Server verbinden wir mit dem eigenen, sparsameren Weg. Adressen und Aufbau wählen wir so, dass später eine Brücke zum Fediverse dazukommen kann, sobald der Standard fertig ist und Mastodon ihn unterstützt.
- Die Brücke wäre freiwillig und ab Werk aus. Solche Gespräche bekommen eine eigene, wählbare Farbe wie bei Signal, und die App sagt vorher, was die fremden Server erfahren. Unverschlüsselte Nachrichten bietet LiChat nicht an.

## Technischer Anhang

- Namen: Die MLS-Identität (BasicCredential) enthält heute nur den Benutzernamen. Künftig trägt sie name@server bei gleichem Signaturschlüssel, bestehende Mitglieder werden per Update umgestellt. Alte und neue Form müssen überall gleich verglichen werden. Das wird vor dem Bau als Probe abgesichert.
- Reihenfolge-Liste: Schlüssel ist ein Hash aus Gruppen-ID, Zugang über ein in der Gruppe geteiltes Geheimnis. Eintrag (Epoche, Commit-Hash) nur, wenn die Epoche genau folgt, sonst 409. Der Commit bleibt im Gerät „pending“ und wird erst nach der Zusage gemischt. Abbruch zwischen Zusage und Versand muss wiederholbar sein. Nachrichten einer noch unbekannten Epoche puffern statt verwerfen.
- Server zu Server: HTTPS mit gültigem Zertifikat, dazu Ed25519-Schlüssel je Server und signierte Anfragen (RFC 9421) mit Zeitstempel und Einmalwert. Auskunft unter /v1/server: Adresse, Schlüssel, Protokollfassung, Verbund an/aus. Schlüsselwechsel nur mit dem alten Schlüssel signiert, sonst Warnung an den Betreiber.
- Ausgehende Verbindungen: Zieladressen kommen von Fremden. Private und lokale Adressen, Umleitungen und andere Ports ablehnen, geprüfte IP auch wirklich verwenden, kurze Zeitgrenzen. Servernamen klein und als Punycode vergleichen.
- Zustellschlüssel: 256 Bit je Person, der Server speichert nur den Hash. Er gilt auch für Key-Package-Abrufe von außen, damit niemand den Vorrat leert. In Gruppen erhalten alle Mitglieder die Schlüssel der übrigen über das Gespräch; beim Wechsel kurze Übergangsfrist außer für den Blockierten klären, denn der Server kann Kontakte nicht unterscheiden.
- Anfragen: eigener Weg ohne Zustellschlüssel. Er nimmt nur ein kleines Paket mit Name, Adresse, Fingerabdruck und Zustellschlüssel des Anfragenden an, feste Höchstgröße, unbekannte Felder verwerfen. Der Name kommt von Fremden: Länge begrenzen, Steuer- und Richtungszeichen entfernen, Adresse immer daneben zeigen. Bremsen je Absender, je Server und je Empfänger. Gleiche Antwort und möglichst gleiche Dauer bei unbekannt, abgeschaltet und blockiert. Den anfragenden Namen kennt dabei zwangsläufig der Zielserver, sofern das Paket nicht mit dem Schlüssel des Empfängers verschlossen wird; bevorzugt verschließen.
- Warteschlange je Zielserver mit wachsendem Abstand, höchstens 30 Tage, gleiche Paket-Kennung gegen Dopplungen.
- Alte Fassungen: Verbund nur, wenn alle Geräte im Gespräch die Fähigkeit melden, sonst verständlicher Hinweis.
- Standards: Die IETF arbeitet mit MIMI an Verbindungen zwischen Messengern auf MLS-Basis. Stand 02.11.2026 ist draft-ietf-mimi-protocol-07 ein Entwurf, kein fertiger Standard. Dort ordnet und verteilt ein „Hub“-Server alles für einen Raum. Wir übernehmen das Ordnen, aber nicht das Verteilen, damit kein Server die Mitglieder einer Gruppe kennt und Nachrichten seinen Ausfall überstehen. Kompatibel zu MIMI ist LiChat damit nicht.
- Fediverse: Entwurf „MLS over ActivityPub“ (swicg.github.io/activitypub-e2ee/mls). Beim Bau freihalten: Adressen, die auch per WebFinger (acct:name@server) auffindbar sein könnten, und eine Trennung zwischen Transport und MLS-Inhalt. Ciphersuite, Credential-Format und Inhaltsformat des Entwurfs vor einer Brücke gegen unseren Kern abgleichen, noch nicht geprüft.

## Prüfung

Zwei eigene Testserver, je zwei Konten, Handy und Ubuntu: Kontakt per QR-Code, Text in beide Richtungen, Anhänge, Gruppe mit gleichzeitigen Änderungen, gleicher Name auf beiden Servern, Ausfall eines Servers für eine Stunde, gesperrter Server, gefälschter Server, falscher und alter Zustellschlüssel, Blockieren, Anfrage annehmen/löschen/abgeschaltet/unbekannte Adresse (von außen nicht unterscheidbar), Anfragenflut, private Zieladresse, alte App. Im Mitschnitt und in beiden Datenbanken: kein Klartext, keine Nutzer-IP beim fremden Server, kein Absendername beim Zustellen.
