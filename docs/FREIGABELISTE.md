# LiChat – Freigabeliste

Diese Liste gehen wir vor jeder Fassung durch, Punkt für Punkt. Kein Punkt darf still wegfallen: Was wir nicht prüfen, steht mit Grund im Freigabebericht. Ohne die ausdrückliche Zustimmung der Projektleitung laden wir nichts hoch.

## 1. Stand festlegen

- [ ] Commit, Baunummer und Reifegrad (stabil oder Vorschau) stehen fest
- [ ] Die Baunummer ist höher als bei jeder Fassung davor, der Name der Fassung nicht niedriger
- [ ] Android, Ubuntu und Server nennen dieselbe Fassung, soweit sie sich geändert haben
- [ ] Bekannte Fehler sind durchgesehen und eingestuft. Offene schwere Fehler nennt der Freigabebericht

## 2. Automatische Tests an genau diesem Stand

- [ ] Kern
- [ ] Server
- [ ] Android, ganze Reihe
- [ ] Ubuntu, ganze Reihe und die Abläufe in echten Fenstern
- [ ] Zu jeder Behebung gibt es einen Prüffall, der ohne sie rot ist
- [ ] Rote oder wiederholte Tests sind erklärt

## 3. Das fertige Paket

- [ ] Prüfsumme und Signaturschlüssel stimmen, die Fassung im Paket auch
- [ ] Berechtigungen, Webadressen und Netzwege mit der letzten Fassung verglichen. Jede Änderung ist erklärt
- [ ] Bibliotheken gegen osv.dev geprüft
- [ ] Kein KI-Modell und kein Tracker im Paket
- [ ] Update von der letzten Fassung: Konto, Verlauf und Wartendes bleiben, Android und Ubuntu
- [ ] Auf einem echten Handy: Start, Senden, Empfangen, Foto, Anruf mit der anderen Plattform
- [ ] Sicherung in beide Richtungen zurückgespielt, Android und Ubuntu
- [ ] Last im Ruhezustand gemessen, mit den Einstellungen ab Werk: kein Faden arbeitet dauernd, keine wiederholten Netzanfragen
- [ ] Neue Funktionen und Behebungen von Hand nachgesehen
- [ ] Rückweg auf die letzte Fassung erprobt

## 4. Öffentlicher Quelltext

- [ ] LiMaterial ist öffentlich auf dem Stand, mit dem die App gebaut ist. Das README nennt ihn
- [ ] Einmal nur aus dem öffentlichen Quelltext gebaut
- [ ] Suche nach persönlichen Daten in Quelltext, Bildern und Verlauf
- [ ] Zurückgehaltene Testdateien stehen mit Grund im Freigabebericht

## 5. Texte

- [ ] Versionshinweise, [Neuigkeiten](NEUIGKEITEN.md), Hilfe, [Transparenzbericht](TRANSPARENZ-1.0.md) und [Prüfbericht](PRUEFBERICHT.md) passen zur Fassung
- [ ] Behobene Sicherheitslücken stehen in den [Sicherheitshinweisen](SICHERHEITSHINWEISE.md), offene nicht
- [ ] Bilder zeigen nur erfundene Personen

## 6. Freigabe

- [ ] Unabhängiges Review (Adelaine) und Stichprobe der Qualitätssicherung (Jaques) liegen vor, jeder Befund ist beantwortet
- [ ] Freigabebericht mit Empfehlungen, Risiken und allem, was nicht geprüft ist
- [ ] Ausdrückliches Ja der Projektleitung zu genau diesem Stand

## 7. Hochladen, in dieser Reihenfolge

1. LiMaterial, falls geändert
2. Quelltext von LiChat
3. Fassung auf GitHub: Pakete, Prüfsummen, Versionshinweise
4. Pakete auf den Webserver
5. Webseiten
6. **Zuletzt** die Dateien, an denen die Apps ein Update erkennen, erst die Signatur, dann die Angaben

So bietet keine App ein Update an, das noch nicht vollständig da ist.

## 8. Danach

- [ ] Alles von außen heruntergeladen und mit den Prüfsummen verglichen
- [ ] Update aus der App heraus, Android und Ubuntu
- [ ] F-Droid-Quelle nachgezogen
- [ ] Karten und Projektplan nennen die veröffentlichte Fassung
