# LiChat – Status für 24 Stunden

Stand: 27. Dezember 2026. Gebaut für 1.0.55 (Server, Android, Ubuntu).

## In einem Satz

Der Inhalt liegt einmal verschlüsselt auf dem Server und verschwindet nach 24 Stunden. Den Schlüssel dazu bekommt jede ausgewählte Person einzeln, im
bestehenden verschlüsselten Einzelgespräch mit ihr. Eine Gruppe entsteht nicht.

## Inhalt und Schlüssel

- **Inhalt:** ein Paket aus Text, Gestaltung und Foto oder Clip. Die Zeit steht beim Schlüssel, weil erst der Server sie nennt. Verschlossen mit einem neuen zufälligen Schlüssel je Status (AES-256-GCM, eigene
  Kennung, damit es nicht mit Anhängen verwechselt werden kann). Auf feste Größenstufen aufgefüllt. Auch ein reiner Text liegt in diesem Paket.
  Ein gestalteter Text geht als Bild hinaus, sein Wortlaut steht für Vorleseprogramme als „beschreibung“ mit im Paket. Ältere Fassungen zeigen nur das Bild.
- **Schlüssel:** `{"t": "status", "id", "schluessel", "sha256", "groesse", "at"}` an jede Person einzeln. Darin steht nichts vom Inhalt und nichts über andere Zuschauer.
- **Wer ihn bekommt:** nur Personen, mit denen es schon ein Einzelgespräch gibt. Nicht: Blockierte, gelöschte Gespräche, Gespräche mit einem unbestätigten Gerät. Wer nicht
  erreicht wurde, steht beim Verfasser, aber nur aus Gründen, die das eigene Gerät kennt. Ob jemand ihn blockiert hat, verrät der Hinweis nicht. Für einen Status wird kein neues Gespräch angelegt.
- **Wer annimmt:** Ein Status zählt nur aus einem Einzelgespräch mit einer bekannten Person: im Kontaktbuch, oder man hat ihr dort schon geschrieben. Nicht aus
  offenen Anfragen, Gruppen oder von Blockierten.
- **Meine anderen Geräte:** Schlüssel, Zuschauerliste und Auswahl gehen nur durch die eigene Gerätegruppe. Die Kopie im Einzelgespräch verwerfen sie.
- **Neue Kontakte** bekommen laufende Status nicht nachgereicht.
- **Neu gekoppelte Geräte** bekommen ab 1.0.65 die eigenen laufenden Status von den anderen eigenen Geräten, durch die Gerätegruppe. Status anderer bekommen sie nicht nachgereicht, und im übertragenen Verlauf stehen beide nicht. Wer einen Status vorher schon gesehen hat, steht nur auf den Geräten, die es damals erfahren haben.

## Was Zuschauer erfahren

Nur, dass die Person einen Status hat. Nicht, wer ihn sonst sehen darf, wie viele das sind oder ob sie eine Auswahl getroffen hat. „Gesehen“ geht allein an den
Verfasser und nur, wenn beide Lesebestätigungen eingeschaltet haben. Er zählt es nur von Personen, denen er den Status geschickt hat.
Grenze: Vergleichen zwei Zuschauer ihre Geräte, erkennen sie an der gleichen Kennung denselben Status. Reden sie miteinander, wissen sie es ohnehin.

## Was der Server sieht

- Nie Inhalt, Text, Art oder Schlüssel.
- **Dass jemand einen Status einstellt:** Der Upload trägt die Angabe „nur 24 Stunden“. Dazu Zeit und Größenstufe.
- **Ungefähr, wer ihn sehen darf:** Kurz danach gehen gleichartige Pakete an die Geräte der Zuschauer.
- **Wer ihn öffnet, im Moment des Abrufs.** Gespeichert wird das nicht, ein veränderter Server könnte es aber mitschreiben.
- Das lässt sich mit einem Server, der Pakete zustellt, nicht verbergen. So steht es auch im Transparenzbericht.

## Verschwinden und Löschen

- **Server nach 24 Stunden:** Die Datei hat eine Ablaufzeit nach der Uhr des Servers. Ab dieser Sekunde gibt er sie nicht mehr heraus, beim nächsten stündlichen Aufräumen ist
  sie gelöscht.
- **Geräte nach 24 Stunden:** gerechnet ab Sendezeit oder Eingang beim Server, je nachdem, was früher war. Beides nach der Uhr des eigenen Servers, die er bei jedem Abholen
  mitschickt, nicht nach der des Geräts. Dazwischen zählt die Laufzeit des Geräts. Zurück geht sie nur, wenn der Server selbst eine frühere Zeit nennt. Grenze: Nach einem Neustart ohne Netz und mit
  zurückgestellter Uhr bleibt ein schon geladener Status länger, bis das Gerät den Server wieder erreicht. War die App zu, löscht sie beim
  nächsten Start, bevor sie etwas zeigt. Was älter ist, wird gar nicht erst geladen.
- **Vorher löschen:** Der Server löscht die Datei sofort (neu: `DELETE /v1/anhaenge/<id>`, nur für das Konto, das sie hochgeladen hat; für fremde und unbekannte Kennungen dieselbe Antwort). Danach geht
  `{"t": "status_weg", "ids"}` an alle, die den Schlüssel haben. Noch nicht verschickte Schlüssel gehen nicht mehr hinaus. Empfänger merken sich gelöschte Kennungen zwei
  Tage, damit ein verspäteter Schlüssel nichts zurückholt, und löschen nur Status derselben Person. Ist die Löschung noch nicht durch, steht das da und wird wiederholt.
- **Nicht abgeholte Schlüssel-Pakete** können bis zu 30 Tage im Postfach liegen. Sie öffnen dann nichts mehr. Eigens gelöscht werden sie nicht: Dazu müsste der Server sich merken,
  welche Pakete Status sind. Auch Sicherungen des Betreibers können die verschlüsselte Datei länger enthalten. Beides steht im Transparenzbericht.
- **Beim Verfasser** verschwindet nach Ablauf ebenfalls alles: Datei, Zwischendateien, „Gesehen“-Liste.
- **Blockieren:** Die Person bekommt dieselbe Löschnachricht für alle laufenden Status. Sie sieht keinen Unterschied zum normalen Löschen.
  Grenze: Mit einer veränderten App könnte sie die Datei bis zum Ablauf weiter abrufen, weil sie Kennung und Schlüssel schon hatte.
- Grenze: Bildschirmfotos und veränderte Apps lassen sich nicht verhindern. Das steht beim ersten Erstellen dabei.

## Abschalten

- **Aus heißt:** kein Bereich, kein Ring, nichts wird geladen, gespeicherte Status werden gelöscht. Gilt für alle eigenen Geräte.
- Schlüssel-Pakete kommen trotzdem an, weil Absender von der Einstellung nichts erfahren. Die App wirft sie ungelesen weg.
- Eigene laufende Status: Beim Abschalten fragt LiChat, ob sie gelöscht werden sollen. Ohne Auswahl werden sie gelöscht.
- **Eine Person stumm:** ihre Status erscheinen nicht und werden nicht geladen. Sie erfährt es nicht.
- Auch wenn der Bereich an ist, wird der Inhalt erst beim Öffnen geladen, dazu höchstens der nächste derselben Person. „Gesehen“ geht erst beim Anzeigen hinaus, nicht beim Laden.
- Ab Werk ist der Bereich an. Ohne eigenes Zutun wird nichts gesendet und kein Inhalt geladen.

## Ältere Fassungen

- **App bis 1.0.53:** Unbekannte Pakete verwirft sie ohne Meldung, ein Status erscheint dort nicht.
- **Alter Server:** Er kennt die Ablaufzeit nicht und würde den Inhalt 30 Tage behalten. Deshalb sagt der neue unter `GET /v1/server`, dass er Status kann. Fehlt das, bietet die App
  den Bereich nicht an.
- **Antworten** sind normale Textnachrichten mit dem Zitat „Status“, ohne Vorschaubild. Ältere Apps zeigen den Text.

## Andere Server

- Geht mit, sobald der eigene Server verbunden ist. Der Inhalt bleibt auf dem Server des Verfassers, der andere reicht ihn beim Öffnen durch und behält keine Kopie. Ablauf und Löschen
  gelten deshalb auch dort sofort.
- Der Server des Verfassers sieht vom anderen nur ein Kennzeichen je Person und Datei, wie bei Anhängen.
- Ins Fediverse geht nichts.

## Grenzen

| | |
|---|---|
| Clip | 30 Sekunden, 720p, höchstens 25 MB, ohne Metadaten (Ort, Gerät, Aufnahmezeit). Auf Android hängt es vom Handy ab, ob sich HDR- und 10-Bit-Videos umrechnen lassen |
| Foto | 2048 Pixel an der langen Seite, ohne Metadaten |
| Text | 700 Zeichen |
| Laufende Status je Person | 30, zusammen höchstens 200 MB auf dem Server |
| Beim Empfänger | mehr als 30 je Person werden nicht angenommen, Größe und Prüfsumme werden vor dem Öffnen geprüft |

## Bedienung

- Android: eigener Bereich über der Gesprächsliste mit Ringen um die Profilbilder. Antippen öffnet, ein Tipp rechts oder links blättert, Halten pausiert, Wischen nach unten schließt.
- Ubuntu: dieselbe Reihe über der Liste, der Status öffnet sich im Fenster. Pfeiltasten blättern, Leertaste hält an, Esc schließt.
- Beim ersten Status wählt man, wer ihn sieht: alle Kontakte, alle außer, nur bestimmte. Die Wahl bleibt bestehen und steht vor jedem Senden neben dem Knopf.
- Keine Mitteilungen, kein Ton, keine Zähler, keine Vorschläge.

## Was getestet wird, bevor eine Fassung herausgeht

1. In keinem Paket an einen Zuschauer steht ein anderer Zuschauer, auch nicht in Antworten, „Gesehen“ oder Fehlermeldungen.
2. Nach Ablauf und nach dem Löschen: weder Datei noch Eintrag auf dem Server, nichts auf den Geräten, auch nach Neustart, ausgeschaltetem Gerät und falscher Uhr.
3. Niemand kann fremde Status löschen, „Gesehen“ für andere melden oder mit einem fremden Paket etwas laden lassen.
4. Aus heißt aus: kein einziger Abruf.
5. Alte App, alter Server, alter fremder Server, Zweitgeräte, Blockierte.
