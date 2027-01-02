# LiChat – Brücke ins Fediverse: Schnittstelle zwischen App und Server

Stand: 27. Dezember 2026, Fassung 4. Grundlage: [FEDIVERSE.md](FEDIVERSE.md). Für Server, Android und Ubuntu verbindlich.

## 1. Grundregeln

- Ein Gespräch gehört für immer zu einem Netz. Gewählt wird es beim Anlegen, nie von LiChat erraten und nie gewechselt. Schlägt etwas im einen Netz fehl,
  versucht LiChat es nicht im anderen.
- `max@b.example` in LiChat und `max@b.example` im Fediverse sind zwei verschiedene Kontakte. Name, Bild, Sicherheitsnummer, Blockierung und Verlauf teilen sie nicht.
- Der Server hält Klartext nur im Arbeitsspeicher, nie in der Datenbank, einer Datei oder einem Protokoll. Damit steht er auch in keiner Sicherung.
- Ältere Apps am selben Konto erfahren nichts: Der Server legt Fediverse-Nachrichten nur Geräten ins Postfach, die sich dafür angemeldet haben.

## 2. Server einschalten

| Einstellung | Bedeutung |
|---|---|
| `LICHAT_FEDIVERSE` | `aus` (ab Werk), `alle` (außer den gesperrten) oder `liste`. Braucht `LICHAT_ADRESSE`. Unabhängig von `LICHAT_VERBUND`. |
| `LICHAT_FEDIVERSE_SERVER`, `LICHAT_FEDIVERSE_GESPERRT` | wie beim Serververbund. Gesperrt gilt auch für Unterdomains. |
| `LICHAT_FEDIVERSE_TESTNETZ` | Pfad der eigenen Zertifizierungsstelle (PEM), nur für Tests |
| `LICHAT_FEDIVERSE_TESTZIELE` | `gts.test=127.0.0.1:8443, …`, nur zusammen mit dem Testnetz |

**Testnetz:** Der Server startet damit nur, wenn seine eigene `LICHAT_ADRESSE` auf `.test` endet. Diese Endung ist für Tests reserviert und kann im Internet nicht
vorkommen. Er spricht dann **nur** mit Adressen auf `.test`, nur über 127.0.0.1 und nur mit Zertifikaten der angegebenen Stelle. Ohne Testnetz lehnt er `.test` ab.
Im Normalbetrieb lässt sich der Schalter also nicht versehentlich mitlaufen lassen.

`GET /v1/server` nennt bei eingeschalteter Brücke zusätzlich `"fediverse": 1`. Fehlt das Feld, zeigen die Apps nirgends etwas vom Fediverse, außer schon vorhandenen Gesprächen.

## 3. App → Server

Alle Aufrufe mit der gewöhnlichen Anmeldung. Fehler: HTTP-Status und `{"error": "Text", "grund": "kennung"}`. Die App richtet sich nach `grund`, nie nach dem Text.

### `GET /v1/fediverse` – mein Stand
→ `{"an": false}`, ausgeschaltet mit aufgehobenem Profil `{"an": false, "pause": true, "adresse", "name", "gesperrt"}` oder `{"an": true, "adresse": "erna@example.org", "name": "Erna Mustermann", "geraet": true, "gesperrt": ["max@b.example", "c.example"]}`
`geraet`: ob dieses Gerät angemeldet ist. `gesperrt`: Personen und ganze Server.

### `PUT /v1/fediverse` – einschalten oder Namen ändern
`{"name": "Erna Mustermann", "schluessel": "<öffentlicher Schlüssel dieses Geräts, Base64, 32 Byte>"}` → wie `GET`.
Der Name wird öffentlich: 1 bis 40 Codepoints, eine Zeile. Schaltet ein und meldet dieses Gerät an. Nach dem Ausschalten gilt wieder dieselbe Kennung hinter der Adresse, nach dem endgültigen Löschen eine neue.

### `PUT /v1/fediverse/geraet` – ein weiteres eigenes Gerät anmelden
`{"schluessel": "…"}` → wie `GET`. Fehler `nicht_an`, solange keins eingeschaltet hat. Derselbe Aufruf ersetzt den Schlüssel dieses Geräts.

### `DELETE /v1/fediverse` – ausschalten
→ wie `GET`, mit `"pause": true`. Wirkt sofort: Profil, WebFinger und Eingang antworten mit 404, nie mit 410, denn das verstehen andere als endgültig. Wartendes wird verworfen (Bescheid `abgeschaltet`), Noch-nicht-Abgeholtes bleibt im Postfach.
Andere Server erfahren nichts davon. Kennung, Name, Brückenschlüssel und Kontakteingänge bleiben auf dem Server, Einschalten setzt genau dort fort.
Meldet sich das letzte angemeldete Gerät vom Konto ab, geschieht dasselbe von selbst. Hat das Konto danach 30 Tage lang gar kein Gerät, löscht der Server das Profil endgültig.

### `DELETE /v1/fediverse/profil` – endgültig löschen
→ `{"an": false}`. Geht eingeschaltet und in der Pause. Der Server meldet das Profil mit `Delete` bei allen Servern ab, mit denen es Kontakt gab, und antwortet danach mit 410. Den Brückenschlüssel behält er dafür höchstens 24 Stunden, den öffentlichen Namen löscht er sofort. Die Kennung bleibt ein Jahr, nur für das 410.
Danach ist die Adresse bei diesen Servern meist verbrannt: GoToSocial 0.22.6 bindet den Namen für immer an die alte Kennung und weist eine neue mit 401 ab.

### `POST /v1/fediverse/suchen` – vor dem Anlegen eines Gesprächs
`{"adresse": "max@b.example"}` → `{"adresse": "max@b.example", "wer": "https://b.example/users/max", "name": "Max Mustermann"}`
Die App nimmt führendes „@“ und Leerzeichen weg, alles klein. `adresse` in der Antwort ist die gültige Form und gilt fortan.
`wer` ist die feste Kennung der Person. `name` ist gereinigt (eine Zeile, höchstens 40 Codepoints, keine Richtungszeichen) und kann leer sein. Kein Bild.

### `POST /v1/fediverse/senden`
`{"adresse", "wer", "id": "<16 Hexzeichen, die mid>", "text", "antwort_auf": "<fedi_id>" oder "antwort_mid": "<eigene mid>"}` → `{"ok": true}`

Bezug, festgelegt beim tatsächlichen Hinausgehen und nicht beim Schreiben: immer die zeitlich letzte Nachricht im Gespräch (meine zählt ab `raus_um`, der Zeit, zu der mein Server sie angenommen hat, wenn sie später ist als `at`; das Feld ist nur örtlich), egal von wem, sonst ist drüben jede Nachricht ein eigenes Gespräch. Ist sie von der anderen Person, steht ihre `fedi_id` in `antwort_auf`, ist sie von mir, ihre mid in `antwort_mid`. Nicht mitgezählt: Systemzeilen, gelöschte und eigene, die nicht `gesendet` oder `zugestellt` sind. Gibt es keine, fehlt beides. Nach „Erneut senden“ mit neuer mid wird der Bezug neu bestimmt.
Höchstens **5000 Codepoints**, nach dem Entfernen von Leerraum am Rand nicht leer. Dieselbe `id` noch einmal: `{"ok": true}`, gesendet wird nur einmal.
`ok` heißt: angenommen. Ob es ankam, sagt der Bescheid `zustellung` (Abschnitt 4).

### `POST /v1/fediverse/sperren`
`{"adresse": "max@b.example" oder "b.example", "wer": "https://…" (bei Personen, wenn bekannt), "an": true|false}` → wie `GET`. Mit `wer` ist auch das Konto selbst gesperrt, ein neuer Name hilft dann nicht. Von dort nimmt der Server nichts mehr an. Die andere Seite erfährt es nicht.

### Fehlerkennungen

| `grund` | Status | Bedeutung |
|---|---|---|
| `bruecke_aus` | 403 | Der Betreiber hat die Brücke nicht (mehr) an |
| `nicht_an` | 409 | Ich habe sie nicht eingeschaltet, oder dieses Gerät ist nicht angemeldet |
| `ungueltig` | 400 | Adresse oder Eingabe ist keine |
| `eigener_server` | 400 | Die Adresse liegt auf meinem eigenen Server: dafür gibt es LiChat |
| `unbekannt` | 404 | Dort gibt es diese Person nicht |
| `server_gesperrt` | 403 | Der Betreiber hat diesen Server gesperrt oder nicht auf der Liste |
| `selbst_gesperrt` | 409 | Ich habe die Person oder ihren Server blockiert |
| `nicht_erreichbar` | 502 | Zeitüberschreitung, keine Verbindung, Fehler 5xx, Zertifikat ungültig |
| `unverstaendlich` | 502 | Die Antwort ergibt keine Person |
| `neues_konto` | 409 | Hinter der Adresse steht jetzt eine andere `wer`. Nicht still weitersenden |
| `zu_lang` | 413 | mehr als 5000 Codepoints |
| `zu_viele` | 429 | Grenze erreicht, dazu `"warten": <Sekunden>` |

Grenzen je Person: 60 Nachrichten in 10 Minuten, 30 neue Empfänger am Tag, 60 Suchen in der Stunde.

## 4. Server → App: über das gewöhnliche Postfach

Ein Eintrag in `GET /v1/messages` hat dann zusätzlich `"art": "fediverse"`. Das Feld setzt nur der Server, wer Pakete schickt, kann es nicht. Ohne das Feld ist ein Paket
immer LiChat und wird nie als Fediverse gelesen, und umgekehrt. Abgeholt und bestätigt (`/ack`) wird wie immer. **Jedes angemeldete Gerät bekommt sein eigenes Paket** für seinen eigenen Schlüssel, niemand reicht Empfangenes weiter.

**Verschlossen** ist `blob` = `P` (1072 Byte) ‖ Nonce (12) ‖ AES-256-GCM des Inhalts, Zusatzdaten `LiChat-Fediverse-1`.
`P` öffnet `anfrage_oeffnen(privater Schlüssel, "fediverse/" + Gerätekennung, P)` aus dem Kern und ergibt die 32 Byte des Inhaltsschlüssels. Das Schlüsselpaar macht
`anfrage_schluessel()`. Der Kern bleibt unverändert. Der Inhalt: Länge (4 Byte, groß zuerst) ‖ JSON ‖ Nullen bis 1, 4, 16, 64 oder 256 KiB. Lässt sich ein Paket nicht öffnen oder
passt ein Feld nicht, wird es verworfen und bestätigt.

| `t` | Felder | Bedeutung |
|---|---|---|
| `nachricht` | `adresse`, `wer`, `name`, `id`, `at`, `text`, dazu falls vorhanden `antwort_mid` oder `antwort_auf`, `hinweis`, `anhaenge`, `gekuerzt` | neue Nachricht |
| `geaendert` | `adresse`, `wer`, `id`, `at`, `text`, `hinweis`?, `anhaenge`?, `gekuerzt`? | sie hat diese Nachricht bearbeitet |
| `geloescht` | `adresse`, `wer`, `id` | sie hat diese Nachricht gelöscht |
| `konto_weg` | `adresse`, `wer` | das Konto dort gibt es nicht mehr |
| `zustellung` | `id` (meine mid), `stand`: `zugestellt` oder `gescheitert`, bei `gescheitert` ein `grund` | Bescheid zu einer eigenen Nachricht |

- `id` ist hier eine Webadresse, höchstens 500 Zeichen. `at`: Unix-Sekunden, vom Server auf höchstens jetzt begrenzt. `text`: reiner Text, höchstens 20 000 Codepoints, sonst abgeschnitten mit `"gekuerzt": true`.
- `antwort_mid`: Sie antwortet auf meine Nachricht mit dieser mid, der Server übersetzt die Webadresse. Bezieht sie sich auf eine andere, steht deren Webadresse in `antwort_auf`.
- `hinweis`: die Inhaltswarnung, eine Zeile, höchstens 200 Codepoints. Der Text bleibt verdeckt, bis man darauf tippt.
- `anhaenge`: höchstens 16 × `{"art": "bild"|"video"|"ton"|"datei", "url": "https://…", "alt": "…"}`, `url` nur https und höchstens 2000 Zeichen, sonst fällt der Anhang weg, `alt` höchstens 1500 Codepoints.
  Die App lädt **nichts** davon, sie zeigt einen Link und immer den Namen des Servers dazu, auf den er führt.
- **Reihenfolge:** Der andere Server stellt nach Fehlschlägen erneut zu, die Reihenfolge ist nicht sicher. Gelöschte Kennungen merkt sich der Server 31 Tage (Prüfsumme über `wer` und `id`) und lässt eine
  später eintreffende `nachricht` oder `geaendert` dazu nicht mehr durch. `geaendert` gilt in der App, wenn `at` nicht kleiner ist als bei der gezeigten Fassung. Bei gleicher Sekunde gilt die später angekommene.
- `grund` bei `zustellung`: `abgelehnt`, `nicht_erreichbar`, `neustart`, `abgeschaltet`, `server_gesperrt`.

**Reihenfolge beim Senden:** Von einer Person an dieselbe andere geht immer nur eine Nachricht zugleich hinaus, die nächste erst, wenn die vorige angekommen oder endgültig gescheitert ist.
Muss eine auf den nächsten Versuch warten, warten die folgenden an dieselbe Person mit. In der App stehen sie so lange auf „gesendet“. Andere Empfänger sind davon nicht betroffen.

**Frist:** Kommt eine Nachricht nicht an, versucht es der Server eine Stunde lang weiter. Danach, bei einem Neustart des Servers oder beim Ausschalten vergisst er den Text und
schickt `gescheitert`. Die App zeigt „Nicht zugestellt“ mit „Erneut senden“, siehe Abschnitt 5.

## 5. In den Apps speichern

`chats["fedi:" + adresse]`, zum Beispiel `fedi:max@b.example`:

```
{"netz": "fediverse", "adresse": "max@b.example", "wer": "https://…", "title": "Max Mustermann", "roster": {}, "removed": "fediverse", "messages": [], "anfrage": true, "weg": true}
```

- `netz` wird beim Anlegen gesetzt und nie geändert. Eine Stelle in `account.py` und `Account.kt` (`is_fedi(cid)` / `isFedi(cid)`) entscheidet. Alles, was eine LiChat-Gruppe braucht, bricht für diese
  Gespräche dort mit einem Fehler ab, nicht erst in der Oberfläche. `bytes.fromhex("fedi:…")` scheitert zusätzlich von selbst.
- `"removed": "fediverse"` steht immer dabei, wie `"rundruf"` beim Rundruf: Alle vorhandenen Wege über MLS (Nachladen, Geräteabgleich, Beitritt) lassen das Gespräch damit von sich aus liegen. `is_fedi` gibt nur frei, was Abschnitt 7 erlaubt.
- **Gesucht wird immer über `adresse` und `wer`, nie über die cid.** Das gilt für alles Eingehende und für Abschnitt 6. Kannte ein Gerät ein älteres Konto hinter der Adresse und ein anderes nicht, heißt dasselbe Gespräch auf beiden verschieden.
- Nachrichten: `{"mid", "from", "at", "text"}`, `from` ist mein Benutzername oder `"fedi:" + adresse`, dazu `"fedi_id"` bei empfangenen (für `antwort_auf`, `geaendert`, `geloescht`), `hinweis`, `anhaenge`, `gekuerzt`.
  `mid` empfangener Nachrichten: die ersten 16 Hexzeichen von SHA-256 über `wer` ‖ Zeilenumbruch ‖ `id`. So ist sie auf allen Geräten gleich, und Doppelte fallen auf.
- `status` eigener Nachrichten: `wartet` → `gesendet` (vom eigenen Server angenommen) → `zugestellt` | `fehler`. Gelesen gibt es dort nicht. Zwei Arten von `fehler`:
  - Der Aufruf kam nicht durch (kein Netz, 5xx vom eigenen Server): LiChat sendet wie sonst von selbst nach, **mit derselben mid**. Der Server erkennt Doppelte.
  - Bescheid `gescheitert` oder ein `grund` aus Abschnitt 3 außer `zu_viele`: Die Nachricht bekommt `"gescheitert": "<grund>"` und geht **nur auf Tipp** noch einmal hinaus, mit neuer mid. Bei `zu_viele` wartet LiChat die genannte Zeit.
- **Neue Person:** Der erste Eintrag von jemandem, dem ich nie geschrieben habe, setzt `"anfrage": true`. In „Anfragen“ stehen Name und ganze Adresse, kein Text, keine Mitteilung mit Text. „Annehmen“ zeigt das
  Gespräch, „Ablehnen“ verwirft es, „Blockieren“ ruft zusätzlich `sperren`. Nachrichten an mehrere Personen kommen nicht an, das steht in der Hilfe. Wer ein Gespräch löscht, vergisst auch, dass er der Person geschrieben hat: Schreibt sie wieder, ist das eine Anfrage. Höchstens 50 Anfragen und je Anfrage 20 Nachrichten, die ältesten fallen heraus.
- **Anderes `wer` hinter derselben Adresse:** Das Gespräch nimmt nichts Neues auf und lässt sich nicht weiterschreiben (`"weg": true`, Zeile „Hinter dieser Adresse steht jetzt ein anderes Konto“). Die Nachricht wird
  zu einer neuen Anfrage unter `fedi:<adresse>#<erste 8 Hexzeichen von SHA-256(wer)>`.
- **Bearbeitet:** Text ersetzt, „Bearbeitet“ darunter, frühere Fassung wie in LiChat aufgehoben. **Gelöscht:** Platzhalter „Nachricht gelöscht“. Beides nur, wenn `wer` dieselbe Person ist wie bei der Nachricht.
  `geaendert` zu einer unbekannten `id` hebt die App auf (höchstens 200, wie frühe Stimmen) und wendet es an, wenn die Nachricht kommt. `geloescht` zu einer unbekannten verwirft sie, das erledigt der Server. **`konto_weg`:** `"weg": true`, Verlauf bleibt.
- Private Geräteschlüssel: im Profil unter `fedi_schluessel` (steht auf der Liste, die nicht an neue Geräte geht).

## 6. Eigene Geräte untereinander

Über die eigene Gerätegruppe (MLS), wie Einstellungen heute. Ältere Fassungen kennen diese `t` nicht und lassen sie liegen.

| `t` | Felder | Wann |
|---|---|---|
| `fedi_an` | `an` | nach dem Ein- oder Ausschalten; die anderen fragen dann `GET` |
| `fedi_gesendet` | `adresse`, `wer`, `name`, `mid`, `at`, `text`, `antwort_auf`? oder `antwort_mid`?, `ersetzt`? | nachdem der Server angenommen hat; das andere Gerät legt das Gespräch wenn nötig an. `ersetzt`: die mid, unter der dieselbe Nachricht vor „Erneut senden“ gescheitert war. Das andere Gerät nimmt sie heraus, aber nur eine eigene in diesem Gespräch, die nicht zugestellt ist |
| `fedi_gespraech` | `adresse`, `wer`, `stand`: `angenommen`, `abgelehnt`, `geloescht` | Entscheidungen zu Anfragen und Gesprächen |
| `fedi_gelesen` | `adresse`, `wer`, `mid` | bis hierher gelesen |

**Anmelden:** Nennt der Server `"fediverse"`, fragt jede App nach dem Start und nach `fedi_an` einmal `GET /v1/fediverse`. Steht dort `an`, aber nicht `geraet`, meldet sie sich mit einem eigenen Schlüssel an. So klappt es auch für ein
später gekoppeltes Gerät. Scheitert eine Nachricht an die eigenen Geräte (`fedi_gesendet` und die anderen), wird sie aufgehoben und nachgeholt.

Bescheide `zustellung` bekommt jedes angemeldete Gerät vom Server. Kommt einer vor `fedi_gesendet`, hebt das Gerät ihn auf (höchstens 200, wie frühe Stimmen).

**Verlauf für ein neues Gerät:** Fediverse-Gespräche stehen nicht unter `chats`, sondern in einem eigenen Feld `fediverse` desselben Archivs. Ein älteres LiChat übergeht es, statt daraus gewöhnliche Gespräche zu machen.

## 7. Was es in Fediverse-Gesprächen nicht gibt

Reaktionen, Bearbeiten und Zurückrufen eigener Nachrichten, Anhänge, Sprachnachrichten, Sticker, Umfragen, Effekte, Einmal-Ansicht, Selbstlöschen, geplantes und stilles Senden, Lesebestätigung, Tippanzeige, Erwähnungen, Kontakt teilen, Status,
Ton, Licht, Bluetooth, Meshtastic, Morsen, Rundruf, Gruppen. Nichts davon wird angeboten, und `account.py`/`Account.kt` weisen es zurück.

Fotos und Dateien aus anderen Apps lassen sich nicht in ein Fediverse-Gespräch teilen, es steht dort nicht zur Auswahl.

**Weiterleiten gibt es weder hinein noch heraus.** So wandert keine verschlüsselte Nachricht mit zwei Tippern ins Offene. Text kopieren geht.
Es bleiben: Text senden, Antworten mit Bezug auf die letzte Nachricht, Kopieren, Suchen, Entwürfe, Anheften und Stummschalten des Gesprächs, Löschen nur bei mir.

## 8. Was man sieht

- Beim neuen Gespräch zwei getrennte Wege: „LiChat“ und „Fediverse“, der zweite nur, wenn die Brücke an ist. Eine Adresse sagt nie von selbst, in welches Netz sie gehört.
- Vor dem Einschalten: „Dein Name und deine Adresse werden öffentlich. Nachrichten ins Fediverse sind nicht Ende-zu-Ende verschlüsselt. Dein Server und der andere Server können sie lesen.“
- In jedem Gespräch dauerhaft „Fediverse · unverschlüsselt“, eigene Farbe, im Eingabefeld „Fediverse-Nachricht“. Die Farbe ist #B34A00, bei Farbkombinationen mit ähnlichen Blasen #6B2FA0 (Abstand in Oklab unter 0,15, `shared/farben/fediverse-faelle.json`). In der Liste ein Zeichen neben dem Namen.
- Drüben nennt fast jede Nachricht die, auf die sie antwortet. Ein Zitat gibt es nur, wenn das nicht die ist, die beim Eintreffen unmittelbar davor steht. Systemzeilen und bei mir gelöschte zählen nicht.
- Den Namen wählt die andere Seite, er kann genau so lauten wie bei jemandem aus LiChat. In Kopfzeile, Liste, Anfragen und Mitteilungen steht deshalb immer auch die ganze Adresse.
- Eine Antwort direkt aus der Mitteilung nimmt denselben Weg wie im Gespräch. Die Mitteilung zeigt „Fediverse · unverschlüsselt“.
- Beim Ausschalten: Man ist dort nicht mehr zu finden, nach dem Wiedereinschalten erreichen einen die Kontakte wie vorher, und der Server behält dafür Name, Schlüssel und verschlüsselte Eingänge. Die Gespräche bleiben lesbar.
- „Profil endgültig löschen …“ steht rot darunter, auch wenn das Fediverse ausgeschaltet ist und ein Profil aufgehoben wird. Die Warnung sagt, dass man als diese Adresse danach auf manchen Servern niemanden mehr erreicht (bei GoToSocial ist es so, bei Mastodon 5.0.4 nicht).

## 9. Server ↔ Fediverse (ActivityPub)

- **WebFinger** `/.well-known/webfinger?resource=acct:erna@example.org` und Profil `/fedi/p/<Kennung>` (32 zufällige Hexzeichen) nur bei eingeschalteten Personen, sonst 404. Ob es den Namen in LiChat gibt oder nur die Brücke aus ist, lässt sich nicht unterscheiden. Antworttyp `application/jrd+json`. Abgemeldete Kennungen: 410.
  Ist die Brücke aus, gibt es keinen dieser Pfade.
- **Neutraler Absender:** Abfragen unterschreibt der Server als `/fedi/server` (Art `Application`, Name „LiChat-Server“). Der andere Server erfährt beim Suchen nur, dass von hier jemand fragt.
  Auch dieser Absender ist über WebFinger zu finden, GoToSocial antwortet ihm sonst nicht.
- **Adresse und Server können verschieden sein:** `max@example.org` kann ein Konto auf `social.example.org` sein. Nur bei WebFinger folgt der Server höchstens einer Umleitung, wieder zu einem WebFinger-Pfad und mit derselben Verbindungsprüfung.
  Bei Eingehendem leitet er die Adresse nicht aus dem Server des Kontos ab, sondern fragt WebFinger, und die Domain der Adresse muss auf dasselbe Konto zurückweisen.
- **Eingang** `/fedi/p/<Kennung>/eingang`, höchstens 256 KiB. Geprüft wird in dieser Reihenfolge: Grenzen, Digest über den Inhalt, Zeit (höchstens 5 Minuten Abweichung), Unterschrift über Methode, Pfad, Host, Zeit und Digest.
  Schlüssel, Absender (`actor`), Verfasser (`attributedTo`) und `id` der Nachricht müssen vom selben Server stammen. Passt die Unterschrift nicht zum gemerkten Schlüssel, holt der Server ihn einmal neu,
  je Schlüssel höchstens einmal in 10 Minuten. Angenommen werden die alte Form (draft-cavage) und RFC 9421, gesendet wird die alte.
- Angenommen werden `Create`, `Update` und `Delete` von `Note` und `Question`, die in `to` nur diese eine Person nennen und kein `cc` haben, dazu `Delete` des Kontos. `Follow` wird mit `Reject` beantwortet. Alles andere bestätigt und verwirft der Server, auch die Abmeldung eines Kontos, das er nicht kennt, ohne dafür irgendwo nachzufragen.
  Wen er kennt, steht nur im Arbeitsspeicher. Löscht jemand sein Konto, nachdem der Server neu gestartet wurde und bevor wieder etwas hin- oder herging, erfährt die App es deshalb erst beim nächsten Senden.
  `to`, `cc`, `tag` und `attachment` dürfen einzeln, als Liste oder gar nicht dastehen. Erfolg meldet er erst, wenn die verschlossenen Pakete gespeichert sind. Eine Erwähnung der eigenen Person am Anfang des Textes fällt weg.
- **Umfragen** (`Question`) kommen als gewöhnlicher Text an: Frage, höchstens 20 Antworten zu je 200 Zeichen und der Satz, dass man hier nicht abstimmen kann. Ein `Update` ohne `updated` ist bei Mastodon nur eine neue Stimme und fällt weg.
- **Im Browser** (`Accept` nennt `text/html` und kein JSON) zeigen `/fedi/p/<Kennung>` und `/fedi/server` eine kleine Seite mit Name und Adresse, sonst wie bisher ActivityPub. 404 und 410 bleiben gleich.
- Ausgehend steht die Person in `to` und als `Mention` in `tag`.
- **Grenzen beim Eingang:** Vor der Unterschrift zählt nur die Internetadresse des Absenders (1200 in 10 Minuten, bei IPv6 das /64-Netz). Je Server und je Empfänger zählt er erst, wenn die Unterschrift stimmt, sonst könnte jeder andere aussperren.
  Kopfzeilen für die Unterschrift höchstens 4096 Zeichen, HTML höchstens 80 000 Zeichen, der Rest fällt mit `"gekuerzt": true` weg. Fehlt `content` oder `summary`, gilt die erste Sprache aus `contentMap` oder `summaryMap`.
- **Namen** von anderen: unsichtbare Zeichen fallen weg, damit nicht zwei gleich aussehen. Zwischen zwei Emojis bleibt das Verbindungszeichen.
- Verbindungen: nur öffentliche Adressen, Port 443, gültiges Zertifikat, keine Umleitungen außer der einen bei WebFinger, dieselbe Prüfung wie `CheckedConnection`.
- **In der Datenbank:** je eingeschaltete Person Kennung, Name und Brückenschlüssel (RSA 2048, privater Teil), angemeldete Geräte, Blockierungen, Server mit Kontakt (für die Abmeldung), Kennungen schon angekommener und gelöschter Nachrichten (31 Tage, nur als Prüfsumme),
  die mid eigener Nachrichten (31 Tage, für Doppelte und `antwort_mid`) und welche davon noch warten, ohne Text. Der Brückenschlüssel steht damit in Sicherungen des Servers. Wer eine hat, könnte im Namen der Person ins Fediverse schreiben, aber nichts lesen und nichts in LiChat.
- Fehlerprotokolle nennen wie bisher nur Stellen im Code, nie Adressen oder Inhalte.
