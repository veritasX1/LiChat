# Rollen und Einladungslink für Gruppen

Stand 28.12.2026: Beides ist seit 1.0.68 für Android und Ubuntu gebaut. Rollen und Gehen stehen im Kern (`core/src/rollen.rs`), dazu `Rollen.kt` und
`linux/lichat/rollen.py`. Der Einladungslink steht in `Gruppenlink.kt`, `linux/lichat/gruppenlink.py` und auf dem Server.

## Was Leute davon haben

- Eine Gruppe kann **Verwalter** haben. Wer sie einsetzt, ist der erste, Verwalter ernennen weitere.
- Verwalter legen fest, wer Personen hinzufügen und wer Name und Bild ändern darf: alle oder nur Verwalter. Entfernen dürfen dann nur Verwalter.
- **Einladungslink**, auch als QR-Code: Wer ihn öffnet, bittet um Aufnahme. Ein Verwalter kann verlangen, dass er jede Bitte einzeln bestätigt.
- Ohne Verwalter bleibt eine Gruppe, wie sie heute ist: Alle dürfen alles. Bestehende Gruppen ändern sich nicht von selbst.

## Rollen

**Wo sie stehen.** In der Gruppe selbst, als Erweiterung des MLS-Gruppenzustands (GroupContext, eigene Nummer 0xF1AE). Eine gewöhnliche Nachricht
reicht nicht: Sie hat keinen festen Platz in der Reihenfolge der Änderungen. Zwei Geräte könnten dann verschieden entscheiden, ob jemand
schon Verwalter war, und die Gruppe wäre gespalten. Im Gruppenzustand sehen alle in derselben Epoche dasselbe.

Inhalt: Fassung, Verwalter (Namen, wie sie in der Gruppe stehen), „hinzufügen: alle | Verwalter“, „Name und Bild: alle | Verwalter“.

**Wer sie durchsetzt.** Der Kern jedes Geräts bei jeder Änderung, vor dem Übernehmen, mit den Rollen der Epoche davor:

| Änderung | erlaubt |
|---|---|
| Person hinzufügen | Verwalter, sonst nur wenn „alle“ |
| Person entfernen | Verwalter |
| Person entfernen, die gegangen ist | alle, mit ihrer unterschriebenen Erklärung (siehe unten) |
| eigene Geräte hinzufügen, tauschen, entfernen | alle, nur eigene |
| Gerät tauschen, der Schlüssel bleibt („neu aufnehmen“) | alle |
| Gerät tauschen, neuer Schlüssel (Sicherung) | Verwalter; alle anderen nur mit dem Paket, das der alte Schlüssel unterschrieben hat |
| Rollen ändern | Verwalter |
| Schlüssel erneuern, Adresse annehmen | alle, nur für sich |

Der Server sieht von Rollen nichts und kann sie nicht prüfen. Name und Bild kommen als Nachricht: Das empfangende Gerät verwirft sie, wenn der
Absender nicht darf. Eine Spaltung kann daraus nicht entstehen.

**Nie ohne Verwalter.** Keine Änderung darf eine Gruppe mit Rollen ohne Verwalter zurücklassen. Es rückt niemand von selbst nach: Wer nachrückt,
könnte sonst durch die Reihenfolge der Plätze bestimmt werden, und die kann ein Mitglied beeinflussen.

**Wiederaufnahme.** Hat ein Gerät den Anschluss verloren, nimmt es jemand mit neuen Schlüsseln wieder auf. Das Gerät hat die Änderungen seitdem
nicht gesehen. Es folgt deshalb nur einem Verwalter von damals, einem eigenen Gerät oder einer Gruppe, die noch dieselben Verwalter, Rechte und
Mitglieder hat; anders sein darf nur, was die aufnehmende Person allein durfte. Sonst behält es seinen Stand, und im Gespräch steht, dass ein
Verwalter helfen kann. Wer entfernt war, wird wie jede andere Person eingeladen und sieht, von wem und wer Verwalter ist.

**Gehen.** Zuerst gibt ein Verwalter sein Amt ab. Hat es sonst niemand, bekommt es die Person, die er aussucht, oder die erste im Alphabet. Der
Server ordnet die Änderungen, darum können auch zwei zugleich gehen. Danach kommt die Nachricht „verlassen“ mit einer Erklärung: Schlüssel und
Unterschrift über die Gruppe und den eigenen Platz darin. Damit darf jeder die Person herausnehmen, und jeder Kern prüft die Erklärung selbst.
Nach einer Wiederaufnahme gilt sie nicht mehr. Ohne gültige Erklärung nimmt der erste Verwalter heraus. Wird jemand im selben Moment Verwalter,
in dem er geht, gibt sein Gerät das Amt beim nächsten Abholen weiter.

**Verwalter spurlos weg** (Konto gelöscht, Gerät verloren): Niemand kann das Amt übernehmen. Es hilft nur eine neue Gruppe mit denselben
Personen. Darum rät LiChat beim Einsetzen zu einem zweiten Verwalter.

**Ältere Fassungen.** Ein Gerät sagt in seinem Blatt, dass es Rollen kennt. Verwalter gibt es erst, wenn das alle Geräte der Gruppe sagen. Die
App nennt, wer noch aktualisieren muss. Danach kommt kein älteres Gerät mehr hinein, wie bei den Adressen. Blätter, die schon in Gruppen
stehen, erneuert jedes Gerät einmal, ebenso seinen Vorrat an Schlüsselpaketen. 1.0.67 liest und schreibt in solchen Gruppen weiter (geprüft).

**Was Rollen nicht können.** Mitglieder lesen mit und können weitergeben, was sie lesen. Ein verändertes LiChat kann eine unerlaubte
Änderung senden, alle anderen lehnen sie ab, und das veränderte Gerät steht danach allein da.

## Einladungslink

**Inhalt.** `https://<server>/g#<daten>`, als QR-Code `lichat://gruppe?d=<daten>`. Die Daten sind JSON in base64url ohne Auffüllung: `v` (1), `id` (woran man sieht, dass
man schon drin ist), `gruppe` (Name), `von`, `server`, `fp`, wahlweise `konto` und `zustell` wie im Kontakt-Code, dazu `key` (öffentlicher Schlüssel nur für diesen Link)
und `wert` (128 Bit Zufall). Beispiele, die jede App gleich lesen muss: `shared/gruppenlink/faelle.json`.

**Wem er gehört.** Dem, der ihn macht. Geheimer Schlüssel und Zufallswert liegen nur auf seinen eigenen Geräten (Nachricht `gruppenlink` an sie). Einen Link machen kann jeder,
der Personen hinzufügen darf, auch in Gruppen ohne Verwalter. Darf er es nicht mehr, gilt der Link nicht mehr.

**Beitreten.** Wer den Link öffnet, sieht Gruppenname und Einladenden und tippt auf „Um Aufnahme bitten“. Vorher geht nichts hinaus. Die Bitte ist mit dem Schlüssel aus
dem Link verschlossen (HPKE, immer gleich groß) und enthält Zufallswert, Adresse, Name und Fingerabdruck. Das Gerät unterschreibt sie (`join_request`).
Beim Aufnehmen prüft die App des Einladenden Zufallswert, Unterschrift, Verzeichnis und noch einmal, ob er hinzufügen darf.

- Der Einladende muss dafür online sein. Bis dahin steht beim Beitretenden „Wartet auf Aufnahme“. Von einer Ablehnung erfährt er nichts.
- Der Link gilt, bis er zurückgezogen wird, wahlweise eine Woche.
- Blockierte werden still verworfen. Bei Entfernten fragt LiChat immer nach, auch wenn „Beitritt bestätigen“ aus ist. Jede App merkt sich dafür, wer entfernt wurde.
- Ein weitergegebener Link lässt jeden bitten, der ihn hat. „Beitritt bestätigen“ ist darum ab Werk an.

**Server.** `/v1/beitritte` für Leute auf demselben Server, `/v1/fern/beitritt` für andere. Höchstens 50 Bitten warten je Person, unbeantwortete verfallen nach 30 Tagen.
Der Server sieht, wer wen bittet, aber nicht, um welche Gruppe es geht. Beim Warten auf Nachrichten nennt die App den Stand, den sie kennt (`&beitritte=`, für Anfragen `&anfragen=`), damit eine Bitte
zwischen zwei Abfragen nicht liegen bleibt.

**Die Seite `/g`.** Der Browser schickt den Teil hinter „#“ nicht mit. Das Skript der Seite liest ihn aber, um den Knopf zum Öffnen in LiChat zu bauen, und es
kommt vom Server. Ein bösartiger Server könnte den Link so erfahren. Wer das vermeiden will, fügt ihn direkt in LiChat ein.

## Entschieden

- Neue Gruppen haben ab Werk keine Verwalter, erst wenn jemand „Verwalter einsetzen“ antippt.
- Name und Bild sind Nachrichten. Wer sie nicht ändern darf, dessen Nachricht übergeht der Empfänger ohne Hinweis.
