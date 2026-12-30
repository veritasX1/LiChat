# Verschlüsselte Sicherung

Stand: Fassung 1.0.75, 30. Dezember 2026

Eine Datei, die du selbst aufbewahrst. Mit ihr und einem Code aus 30 Ziffern kommst du nach einem verlorenen Handy wieder in dein Konto,
mit Verlauf, Bildern und Dateien. Kein Dienst dahinter, nichts davon geht über den Server. Dasselbe Format auf Android und Ubuntu.

## Was in der Datei steht

- Verlauf, Namen, Bilder und Einstellungen, dasselbe wie beim Koppeln eines Geräts.
- Die Anhänge, die auf dem Gerät liegen (abschaltbar, dann nur Vorschaubilder).
- Die **Identität des Geräts**: Signaturschlüssel, Gerätekennung, Zugang zum Server.

Nicht darin: die MLS-Zustände der Gespräche und Schlüsselpakete, ungeöffnete Einmal-Bilder, Rundrufe und Gemorstes (bleiben auf dem Gerät), das Mastodon-Konto (neu anmelden).

**Warum keine MLS-Zustände:** Ein alter Stand, der wieder anläuft, benutzt verbrauchte Schlüssel ein zweites Mal und spaltet Gruppen. Eine kopierte
Datei könnte damit außerdem spätere Nachrichten mitlesen. Ohne sie beginnt jedes Gespräch nach dem Zurückspielen mit neuen Schlüsseln.

## Verschlüsselung

- Code: 30 zufällige Ziffern (knapp 100 Bit), von der App erzeugt und einmal gezeigt, sechs Fünfergruppen. Kein selbst gewähltes Passwort.
- Hauptschlüssel: PBKDF2-HMAC-SHA-512, 300 000 Runden, Salz 16 Byte, über die Ziffern. Bei knapp 100 Bit Zufall hält kein Raten das ein,
  die Runden sind nur Zugabe.
- Schlüssel der Datei: HMAC-SHA-256 mit dem Hauptschlüssel über den Kopf. Darin steht ein neues Dateisalz von 32 Byte je Datei. Zwei Sicherungen
  haben also nie denselben Schlüssel, auch bei gleichem Code und gleichem Inhalt (`never_the_same_twice`).
- Datei: Kennung, Fassung, beide Salze, dann Stücke zu 1 MiB mit AES-256-GCM. Zähler und „letztes Stück“ stehen in der Nonce, der Kopf in den
  Zusatzdaten. Vertauschte, fehlende und abgeschnittene Stücke fallen auf. Eingespielt wird erst, wenn die ganze Datei geprüft ist.
- Inhalt: Folge aus Kopf (JSON mit Art, Name, Größe) und Daten. Unbekannte Arten werden übergangen.
- Namen aus der Datei werden nie als Pfad benutzt, jede Größe ist begrenzt, und der freie Platz wird vorher geprüft.
- Der Dateiname nennt Tag und Uhrzeit, keinen Benutzernamen. Abgelaufenes bleibt beim Einspielen weg.
- Das Gerät hebt den Hauptschlüssel für die nächste automatische Sicherung auf, im Schlüsselspeicher wie die Gespräche. Der Code selbst
  wird nicht gespeichert.

## Automatisch

Ab Werk aus. Eingeschaltet: Ordner wählen, einmal am Tag im WLAN, die letzten zwei bleiben. Erst wenn die neue Datei ganz geschrieben und geprüft ist,
geht die älteste. Schlägt es drei Tage lang fehl, sagt die App es.

## Zurückspielen

**Neues Gerät, kein anderes mehr da.** Beim Einrichten „Aus einer Sicherung“, Datei, Code.

Das Gerät bekommt einen **neuen Signaturschlüssel**. Der alte aus der Datei unterschreibt nur noch die Übergabe und gilt danach nicht mehr. Wer später
an die Datei oder das verlorene Handy kommt, kann damit nichts mehr unterschreiben.

1. Datei ganz prüfen. Neues Gerät mit leerem MLS-Speicher anlegen, mit dem Zugang aus der Datei beim Server anmelden (`POST /v1/devices`).
2. Der alte Schlüssel unterschreibt den nächsten Eintrag der Geräteliste: altes Gerät raus, neues rein.
3. Das alte Gerät meldet sich ab (`DELETE /v1/devices/me`). Zugang, Postfach und Schlüsselpakete des verlorenen Geräts sind damit weg.
4. Neue Schlüsselpakete hochladen. An die Geräte der Gesprächspartner geht je ein Paket „Bitte neu aufnehmen“ (unten). Bis dahin ist ein
   Gespräch lesbar, Schreiben wartet.

Jeder Schritt lässt sich nach einem Abbruch wiederholen. Der Fortschritt steht verschlüsselt auf dem neuen Gerät.

**Der Zugang gilt nicht mehr** (Gerät abgemeldet, Konto gelöscht oder die Sicherung schon einmal zurückgespielt). Dann hilft die Datei nur noch für den Verlauf:
Konto per Kopplung oder Einladung einrichten, danach Einstellungen › Sicherung › „Verlauf einspielen“. Vorhandene Nachrichten werden nicht doppelt.

## „Bitte neu aufnehmen“

Ein eigenes Paket neben MLS, eines je Empfängergerät: alter Schlüssel, neuer Schlüssel, Zeit, die Schlüsselpakete des neuen Geräts, Ed25519-Unterschrift
des alten Schlüssels über alles. Es nennt kein Gespräch und keinen Namen, denn der Server reicht es weiter und kann es lesen.

Wer es bekommt, handelt nur, wenn alles stimmt:
- Die Unterschrift gilt.
- Der alte Schlüssel gehört in einem gemeinsamen Gespräch einer Person.
- Auf der frisch geholten Geräteliste dieser Person steht der neue Schlüssel und der alte nicht mehr.

Dann ersetzt eine einzige Änderung in jedem gemeinsamen Gespräch das alte Gerät durch das neue (`replace_device`), nur mit dem mitgeschickten Paket. Der Server
kann also kein liegen gebliebenes Paket des verlorenen Geräts unterschieben. Ist der alte Schlüssel in einem Gespräch schon ersetzt, passiert nichts. Darum
braucht es keine Merkliste, und wenn zwei zugleich anfangen, entscheidet die vorhandene Reihenfolge beim Server.

Eine Altersgrenze gibt es bewusst nicht. Die Uhr eines neuen Handys kann falsch gehen, und ein altes Paket richtet nichts an: Die Geräteliste wird frisch
geholt, und in der Gruppe steht der alte Schlüssel dann nicht mehr. Sagt die Liste noch nichts, versucht es der Empfänger eine Woche lang bei jedem Abruf.

Wer nach sieben Tagen noch fehlt, wird erneut gefragt, jede Woche und jedes Mal mit frischen Schlüsselpaketen. Ist ein anderer Server gerade nicht erreichbar,
schon nach einer Stunde. Wartet kein Gespräch mehr, löscht das Gerät den alten Schlüssel.

„Max hat LiChat aus einer Sicherung wiederhergestellt.“ schreibt **jeder Empfänger selbst** in das Gespräch, sobald er sieht, dass eine Änderung ein Gerät
dieser Person gegen ein anderes tauscht. Das neue Gerät könnte es sonst verschweigen.

**Beide haben zugleich zurückgespielt:** Dann ist niemand mehr da, der aufnehmen könnte. „Neues Gespräch beginnen“ legt eines mit denselben Personen an, der
Verlauf zieht mit. Zu zweit führt die Gegenseite ihr wartendes Gespräch von selbst damit zusammen.

**Eigene andere Geräte** nehmen das neue über die Geräteliste auf und schicken ihm den Verlauf, der seit der Sicherung dazukam. Sie melden mit Uhrzeit, dass
das Konto aus einer Sicherung wiederhergestellt wurde, und bieten an, das Gerät zu entfernen. Das abgemeldete Gerät sagt es ebenfalls.

## Grenzen, die in der Hilfe stehen müssen

- Was nach der Sicherung kam, fehlt, außer ein eigenes zweites Gerät hat es noch.
- Wer Datei **und** Code hat, hat dein Konto. Beides getrennt aufbewahren.
- Spielt jemand Fremdes die Datei zuerst zurück, kommst du ohne ein zweites Gerät nicht mehr in dein Konto.
- Auch Gelöschtes, das bei der Sicherung noch da war, kommt zurück.
- Ohne Code ist die Datei wertlos, niemand kann ihn wiederherstellen.
- Gesprächspartner mit einer älteren Fassung nehmen das Gerät nicht von selbst auf, bis sie aktualisieren.

## Verhalten älterer Fassungen

Sie kennen das Paket nicht und verwerfen es mit einer allgemeinen Meldung, in den Gesprächen steht nichts. Nach dem Update fragt das wiederhergestellte Gerät
spätestens nach einer Woche noch einmal.
