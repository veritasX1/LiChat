# LiChat – mit dem eigenen Mastodon-Konto: Schnittstelle für Android und Ubuntu

Stand: 28. Dezember 2026, Fassung 1, abgestimmt mit Jean-Marie und Michelle. Für beide Apps verbindlich. Der LiChat-Server ist nicht beteiligt.
Belege: Quelltext von Mastodon 4.5.0 und die Dokumentation. Was mit **(Probe)** markiert ist, klärt erst der lokale Testserver.

## 1. Grundregeln

- Die App spricht nur mit dem Anbieter, den der Mensch eingibt. Kein LiChat-Server und kein lisoftware.de dazwischen.
- Alles hier ist **unverschlüsselt** und wird so gezeigt, wie bei der Brücke. Ein Gespräch wechselt nie das Netz, und nichts wird im anderen Netz nachgesendet.
- LiChat zeigt und sendet ausschließlich `visibility: direct`. Alles andere, was der Anbieter liefert, wird verworfen.
- Das Mastodon-Konto steht neben dem LiChat-Konto, nicht darin. Es geht mit LiChat-Konto, ohne, und später dazu. Es wird nicht zwischen eigenen Geräten abgeglichen: Jedes Gerät meldet sich selbst an, der gemeinsame Stand liegt beim Anbieter.
- Zuerst ein Mastodon-Konto je Gerät. Der Ordner trägt trotzdem eine Kennung, damit später mehrere gehen.

## 2. Anmelden

1. **Eingabe lesen** (`parse`): `@erika@m.example`, `erika@m.example`, `m.example`, `https://m.example/@erika` → `(server, name oder leer)`. Alles klein, Leerraum weg. Nur `https`, kein Pfad, kein Benutzer in der Adresse. Vorschläge nur aus der mitgelieferten Liste `shared/mastodon/vorschlaege/mastodon-server.json`.
2. **Server finden:** `GET /api/v2/instance`. Kommt dort nichts Brauchbares und ist ein Name bekannt, fragt die App einmal `/.well-known/webfinger?resource=acct:name@server` und nimmt den Rechner aus dem Verweis `self` (Adresse und Rechner können verschieden sein).
3. **App anmelden:** `POST /api/v1/apps` mit `client_name=LiChat`, `redirect_uris`, `scopes`. Bei jeder Anmeldung neu, das Geheimnis bleibt auf dem Gerät. Grenze beim Anbieter: 5 in 10 Minuten je Internetadresse, bei 429 ein eigener Satz.
4. **Vor dem Browser** steht der Satz aus Abschnitt 3 auf dem Bildschirm.
5. **Browser:** `GET /oauth/authorize` mit `response_type=code`, `client_id`, `redirect_uri`, `scope`, `state` (32 zufällige Byte) und PKCE `S256`. PKCE geht immer mit. Server vor 4.3 beachten es nicht, dort schützen `state` und das örtliche Geheimnis.
6. **Zurück:** Android `lichat://mastodon`, Ubuntu `http://127.0.0.1:<freier Port>/` (nur an 127.0.0.1, nach 10 Minuten zu). Der Port ist offen, bevor sich die App in Schritt 3 anmeldet, denn er steht in `redirect_uris`. Nur eine Antwort mit richtigem `state` zählt und schließt ihn, alles andere bekommt 404 (Browser fragen auch nach `/favicon.ico`, und ein fremdes Programm soll nichts abbrechen können). Die Seite danach sagt „Fertig. In LiChat geht es weiter, dieses Fenster kannst du schließen.“ (eingelöst wird der Code erst danach), nach einer Ablehnung „Die Anmeldung wurde abgelehnt. Du kannst dieses Fenster schließen.“, mit `Referrer-Policy: no-referrer` und `Cache-Control: no-store`, ohne Skript und ohne fremde Inhalte. Falsches oder fehlendes `state`: verwerfen, ohne den Code zu benutzen. Android legt `state`, Prüfwert und Geheimnis versiegelt ab, denn das System darf LiChat inzwischen beenden. **(Probe: beide Rückwege bei Mastodon und GoToSocial, unter Ubuntu auch aus einem Flatpak)**
7. **Schlüssel holen:** `POST /oauth/token`, dann `GET /api/v1/accounts/verify_credentials`. Steht dort ein anderer Name als eingegeben, sagt die App, wer angemeldet ist, und fragt. Bei „Nein“ gibt sie den Schlüssel sofort zurück (`revoke`).

**Abgebrochen:** Browser geschlossen, dort abgelehnt (`error=access_denied`) oder LiChat inzwischen beendet: Die App steht wieder auf derselben Seite, die eingegebene Adresse ist noch da, der Knopf „Im Browser anmelden“ auch.
Abgelehnt: „Du hast LiChat den Zugriff nicht erlaubt. Du kannst es jederzeit noch einmal versuchen.“ Ohne Rückmeldung: „Die Anmeldung ist noch nicht fertig.“ Ein neuer Versuch macht den alten ungültig. Liegt eine angefangene Anmeldung länger als eine Stunde, wird sie gelöscht. Unter Ubuntu ist mit LiChat auch der Port weg, dort bleibt nur die Eingabe.

**Erste Anmeldung:** LiChat holt die Gesprächsliste, den Verlauf erst beim Öffnen. Für alles, was vor der Anmeldung geschrieben wurde, gibt es keine Mitteilung und keinen Ton. Ungelesenes bleibt als ungelesen sichtbar. Dasselbe gilt für Anfragen, die schon da waren.

**Abmelden:** `POST /oauth/revoke`, danach Schlüssel und Gespräche von diesem Gerät löschen, vorher nachfragen. Ist der Anbieter nicht erreichbar, bietet die App „Später noch einmal“ oder „Nur hier abmelden“ an und nennt den Ort, an dem man den Zugriff beim Anbieter selbst entzieht. Antwortet er irgendwann mit 401, fragt LiChat einmal `verify_credentials`. Erst wenn auch das 401 sagt, gilt das Gerät als abgemeldet: Verlauf bleibt lesbar, oben steht „Neu anmelden“. Mit derselben Kontonummer geht es mit demselben Verlauf weiter, mit einer anderen ist es ein anderes Konto, und LiChat fragt vorher.

Schlüssel laufen bei Mastodon nicht ab. Kommt trotzdem `expires_in`, wird nach Ablauf neu angemeldet.

## 3. Rechte

`profile read:statuses read:search read:notifications write:statuses write:conversations write:notifications write:blocks write:media`.
Kennt der Server `profile` nicht (vor 4.3), stattdessen `read:accounts`. Nie `read` oder `write` im Ganzen.

| Recht | wofür |
|---|---|
| `profile` | wer angemeldet ist |
| `read:statuses`, `write:statuses` | private Nachrichten lesen, senden, bearbeiten, löschen |
| `read:search` | eine Adresse nachschlagen (`resolve`) |
| `write:conversations` | „gelesen“ beim Anbieter setzen |
| `read:notifications`, `write:notifications` | gefilterte Anfragen zeigen, annehmen, ablehnen |
| `write:blocks` | blockieren |

Satz vor der Anmeldung: „Mastodon kennt kein Recht nur für private Nachrichten. LiChat darf deshalb alle deine Beiträge und Mitteilungen lesen, in deinem Namen schreiben, Bilder hochladen und Konten blockieren. Es nutzt das nur für private Nachrichten.“

## 4. Gespräche

- Mastodon führt je **Beitragsfaden und Teilnehmerkreis** ein eigenes Gespräch. LiChat fasst nach dem **Teilnehmerkreis** zusammen: `cid = "masto:" + sha256(eigene Kontonummer@Server + "\n" + sortierte Kontonummern der anderen)[:16]` (Nummern als Text sortiert, mit Komma verbunden). Mehrere andere = Gruppe, der Kreis ist fest. Eine Nachricht mit anderem Kreis gehört in ein anderes Gespräch. Lässt jemand in einer Gruppe eine Person weg, steht im alten Gespräch eine graue Zeile: „Max hat ohne Lena geantwortet. Die Nachricht steht in einem eigenen Gespräch.“ Kommt jemand dazu: „Max hat mit Lena weitergeschrieben. …“ Erkannt am Bezug (`in_reply_to_id`), je Antwort höchstens eine Zeile.
- **Adressen:** `acct` ohne `@` gehört zum eigenen Anbieter und bekommt dessen `domain` aus `/api/v2/instance`.
- Teilnehmer = Verfasser und alle in `mentions`, ohne mich. Beiträge nur an mich selbst werden nicht gezeigt.
- **Liste:** `GET /api/v1/conversations`, geblättert nur über den `Link`-Kopf (die Nummern darin sind Beitragsnummern, nicht Gesprächsnummern). `last_status` kann fehlen.
- **Verlauf:** Mastodon liefert nur die letzte Nachricht je Faden. Beim Öffnen holt LiChat `GET /api/v1/statuses/:id/context`, behält nur `direct` mit demselben Kreis und ordnet nach `created_at`.
- **Gelesen:** `POST /api/v1/conversations/:id/read` für alle Fäden. Das sieht nur der eigene Anbieter, die andere Seite nicht.
- **Bearbeitet, gelöscht:** erkennt LiChat beim Öffnen über den Verlauf (`edited_at`). Fehlt eine Nachricht dort, gilt sie erst als gelöscht, wenn `GET /api/v1/statuses/:id` 404 sagt. Sofort erfährt man beides nicht. **(Probe)**

- **Hier löschen:** löscht nichts beim Anbieter, sondern blendet das Gespräch auf diesem Gerät aus und merkt sich die letzte Beitragsnummer. Kommt etwas Neueres, erscheint es wieder, ohne das Alte. Das steht in der Rückfrage: „Bei deinem Anbieter und bei den anderen bleibt es bestehen.“
- Entwurf, stumm und angeheftet gelten nur auf diesem Gerät.

### Anfragen
Mastodon filtert private Nachrichten von Leuten, denen man nicht folgt, ab Werk heraus. Sie stehen dann **nicht** in `/conversations`, und niemand wird benachrichtigt. Deshalb fragt LiChat zusätzlich `GET /api/v1/notifications/requests` (ab 4.3) und zeigt sie als Anfragen.
Annehmen: `POST …/:id/accept`, danach erscheint das Gespräch. **(Probe)** Ablehnen: `POST …/:id/dismiss`. Die Liste enthält auch öffentliche Erwähnungen: Nur wenn `last_status.visibility` `direct` ist, ist es eine Anfrage. Steht beim Anbieter „verwerfen“, erfährt LiChat nichts davon.
404 oder 403 heißt: gibt es dort nicht (GoToSocial, ältere Server), dann ohne Anfragen weiter.

## 5. Senden

`POST /api/v1/statuses`, Kopf `Idempotency-Key: <mid>`:
`{"status": "@max@b.example Text", "visibility": "direct", "in_reply_to_id": …, "allowed_mentions": [Kontonummern]}`

- Vorn stehen die Adressen **aller** anderen, sonst bekommt es niemand. In der Anzeige fallen führende Erwähnungen der Teilnehmer weg.
- **Niemand Fremdes bekommt etwas:** Steht im Text eine Erwähnung (`@name` oder `@name@server`, nicht hinter Buchstabe, Ziffer oder `/`), die nicht zum Kreis gehört (ein bloßes `@name` meint jemanden beim eigenen Anbieter), sendet LiChat nicht: „Mit „@lena“ ginge die Nachricht auch an diese Person. Nimm das @ weg.“ Die App bietet an, es ohne @ zu senden. Geprüft wird der ganze Text, der hinausgeht, auch Eingefügtes und Zitiertes, und beim Bearbeiten genauso wie beim Senden. `allowed_mentions` sichert es zusätzlich beim Anbieter, ältere Server beachten es nicht.
- Bezug wie bei der Brücke: beantwortete Nachricht, sonst die letzte im Gespräch, sonst keiner.
- Ist die Antwort nicht `visibility: direct`, löscht LiChat den Beitrag sofort wieder. Sicher zurückholen lässt er sich nicht, das sagt die Meldung: „Dein Server hat diese Nachricht nicht als private angenommen. LiChat hat sie gleich gelöscht, sie war aber möglicherweise öffentlich zu sehen.“ Danach sendet LiChat über diesen Server nichts mehr, bis der Mensch es ausdrücklich will.
- **Länge:** `configuration.statuses.max_characters`, sonst 500. Die Adressen zählen mit (bei Mastodon nur der Name ohne Server, LiChat rechnet vorsichtig die ganze Adresse), jeder Link so viel wie `characters_reserved_per_url`. Zu lang: wird nicht gesendet und nicht geteilt, die App zeigt, wie viel zu viel ist.
- **Noch einmal:** Derselbe `Idempotency-Key` gilt eine Stunde. So lange sendet LiChat von selbst neu, danach fragt es, denn sonst käme es vielleicht doppelt an.
- Kommt meine Nachricht über den Datenstrom, bevor die Antwort da ist, wartet sie, bis die Antwort ihre Nummer nennt. Erkannt wird immer an `masto_id`, nie am Text.
- `mid` eigener Nachrichten ist zufällig, bei allen anderen `sha256(Server + "\n" + Beitragsnummer)[:16]`.
- Stand: „Gesendet“, sobald der Anbieter sie angenommen hat. Mehr erfährt man nicht. Die Info zur Nachricht erklärt es: „Mastodon meldet nicht, ob eine Nachricht angekommen ist oder gelesen wurde. Deshalb steht hier nur „Gesendet“.“
- Bearbeiten `PUT`, Löschen `DELETE /api/v1/statuses/:id` (Löschen höchstens 30-mal in 30 Minuten). Beides nur für eigene.

**Neues Gespräch:** `GET /api/v2/search?type=accounts&resolve=true&limit=5&q=@max@b.example`. Nur der Treffer mit genau dieser Adresse zählt.
**Blockieren:** `POST /api/v1/accounts/:id/block` und `/unblock`. Vor dem Bestätigen steht dort: „Das gilt in deinem ganzen Mastodon-Konto, nicht nur in LiChat.“

## 6. Was hereinkommt, ist fremd

- `content` ist HTML von einem fremden Server. Es wird nie dargestellt, sondern in Text und Verweise übersetzt, nach denselben Regeln wie auf dem Server der Brücke. `spoiler_text` wird der `hinweis`, `poll` und `quote` nur als Verweis zum Öffnen im Browser.
- Anzeigenamen reinigen wie bei der Brücke: eine Zeile, höchstens 40 Codepoints, keine Richtungszeichen.
- Videos, Ton und Dateien sind Verweise (`anhaenge`). Bilder zeigt LiChat selbst, siehe Abschnitt 12. Profilbilder zeigt es nicht.
- Antworten höchstens 4 MB, 20 Sekunden. Umleitungen folgt LiChat nie, wenn der Schlüssel mitgeht. Der Schlüssel steht nur im Kopf `Authorization`, nie in Adresse oder Protokoll, und geht nur an den Rechner der Anmeldung und den Datenstrom, den dieser nennt.
- Datenstrom nur `wss://` oder `https://` und nur derselbe Rechner oder eine Unterdomain derselben Adresse, sonst ohne Datenstrom.

## 7. Neues erfahren

- **Datenstrom** `GET /api/v1/streaming/direct` (SSE) am Rechner aus `configuration.urls.streaming`. Ereignis `conversation` ist nur ein Weckruf mit Inhalt, verbindlich ist die Liste.
- Beim Start, nach jeder Trennung und alle 15 Minuten: Liste bis zum letzten bekannten Stand nachholen und Anfragen abfragen.
- Ohne SSE (GoToSocial spricht nur WebSocket): abfragen, bei offener App alle 15 Sekunden, sonst alle 2 Minuten. Alles über das Netz des Geräts, ohne Google.
- 429: warten bis `X-RateLimit-Reset`, mindestens eine Minute. Allgemeine Grenze: 300 Aufrufe in 5 Minuten.

## 8. Auf dem Gerät

Ordner `mastodon/<Kennung>/` neben dem LiChat-Konto: `konto.json` (Server, Adresse, Kontonummer, Client-Nummer, Grenzen), `schluessel.bin` (Token und Client-Geheimnis) und `gespraeche.bin`, beide versiegelt mit demselben Verfahren wie beim LiChat-Konto (Keystore, Schlüsselbund), aber mit eigenem Schlüssel.

Gespräch und Nachricht haben dieselben Felder wie bei der Brücke, damit die Anzeige sie ohne Sonderweg zeichnet:

- Gespräch: `netz: "mastodon"`, `name`, `teilnehmer: [{id, adresse, name}]`, `faeden: [Gesprächsnummern]`, `ungelesen`, `anfrage`, `messages`
- Nachricht: `mid`, `from` (`masto:<adresse>` oder meine), `at`, `text`, `hinweis`, `anhaenge`, `antwort`, `status`, `bearbeitet_am`, `zurueckgerufen`, `masto_id`, `netz: "mastodon"`

## 9. Aufrufe für die Oberfläche

Kotlin `core/Masto.kt`, Klasse `Masto`; Python `linux/lichat/masto.py`, Klasse `Masto`. Keine kennt `Account`.

| Kotlin | Python | |
|---|---|---|
| `Masto.parse(text)` | `Masto.parse(text)` | `(server, name)`, oder Fehler mit Satz |
| `Masto.begin(folder, text, back)` | `Masto.begin(folder, text, back)` | `Login` mit `url` für den Browser; Ubuntu dazu `wait(stop)` und `cancel()` |
| `Masto.finish(folder, address)` | `Masto.finish(folder, address)` | Rückruf → fertiges `Masto` |
| `Masto.pending(folder)` | `Masto.pending(folder)` | angefangene Anmeldung (Eingabe) oder nichts |
| `Masto.all(folder)` | `Masto.all(folder)` | angemeldete Konten |
| `me`, `server`, `signedOut` | `me`, `server`, `signed_out` | |
| `chats`, `messages(cid)`, `requests` | ebenso | wie bei `Account` |
| `search(address)` → `start(people)` | ebenso | Gespräch anlegen |
| `room(cid, text)` | ebenso | noch freie Zeichen, negativ = zu lang |
| `send(cid, text, replyTo)` | `send(cid, text, reply_to)` | |
| `retry`, `edit`, `unsend` | ebenso | |
| `read(cid)`, `load(cid)` | ebenso | gelesen setzen, Verlauf holen |
| `lookOver(cid)` | `look_over(cid)` | Abgleich, solange das Gespräch zu sehen ist (Abschnitt 13) |
| `accept(cid)`, `decline(cid)`, `block(address, on)`, `blocked` | ebenso | `blocked`: von diesem Gerät aus blockiert |
| `title(cid)`, `display(from)`, `unread(cid)` | ebenso | wie bei `Account` |
| `draft`, `setDraft`, `draftReply`, `setDraftReply` | `draft`, `set_draft`, … | wie bei `Account` |
| `mute(cid, on)`, `muted(cid)`, `pin(cid, on)`, `pinned()`, `deleteChat(cid)` | ebenso, `delete_chat` | wie bei `Account` |
| `link(cid, mid)` | ebenso | Adresse für „Im Browser öffnen“, sonst nichts |
| `Masto.servers()` | `Masto.servers()` | mitgelieferte Vorschläge |
| `fetch()` | `fetch()` | nachholen → Neuigkeiten wie `Account.fetch` |
| `listen(stop)` | `listen(stop)` | hält den Datenstrom, ruft `onChange` / `on_change` |
| `leave(onlyHere)` | `leave(only_here)` | abmelden |

Fehler sind `LiChatException` / `LiChatError` mit einem ganzen Satz und einer Kennung: `adresse`, `kein_mastodon`, `nicht_erreichbar`, `abgelehnt`, `nicht_erlaubt`, `nicht_privat`, `zu_oft`, `abgemeldet`, `unbekannt`, `zu_lang`, `fremde_erwaehnung`, `gesperrt`.

## 10. Gemeinsame Fälle und Probe

`shared/mastodon/faelle.json`: Eingaben lesen, HTML zu Text, führende Erwähnungen, fremde Erwähnungen, Längen, Teilnehmerkreis und `cid`, Antworten der Anbieter. Beide Apps prüfen gegen dieselbe Datei.
Probe nur gegen Mastodon und GoToSocial auf dem eigenen Rechner, mit Netzmitschnitt: Verbindungen gibt es nur zum eigenen Anbieter.

## 11. Aufteilung

1. Claude: gemeinsame Fälle, `Masto.kt`, Android-Oberfläche. Jean-Marie: `masto.py`, Ubuntu-Oberfläche mit dem neuen ersten Start.
2. Stufe 1: anmelden, Text, Anfragen, Benachrichtigung. Stufe 2, noch vor der Veröffentlichung: Bilder senden und zeigen.

## 12. Bilder

**Senden:** nur Fotos, so viele wie `configuration.statuses.max_media_attachments`, sonst vier. Verkleinert auf höchstens 2048 Pixel und ohne Ort, Kamera, Uhrzeit und Kommentar der Datei. `POST /api/v2/media` mit `file` und freiwilliger `description` (Länge `configuration.media_attachments.description_limit`, sonst 1500), danach die Kennungen als `media_ids`.

- 202 heißt: noch in Arbeit. `GET /api/v1/media/:id` fragen, bis `url` da ist, höchstens 60 Sekunden. Dauert es länger, bleibt die Nachricht auf „wartet“, und das nächste Nachholen macht weiter.
- Die Kennungen stehen an der wartenden Nachricht, ein zweiter Versuch lädt nichts doppelt hoch. Kennt der Anbieter sie nicht mehr (404, oder 422 beim Senden), einmal neu hochladen.
- 403 beim Hochladen: Das Recht `write:media` fehlt, Kennung `recht_fehlt`.
- Beim Bearbeiten alle vorhandenen `media_ids` und `sensitive` mitschicken, sonst nimmt der Anbieter die Bilder weg.

**Zeigen:** Im Gespräch wird nur das kleine Bild geladen (`preview_url`, sonst `url`), das große erst beim Öffnen. `url` und `preview_url` müssen beide erlaubt sein, sonst bleibt es ein Verweis:

- nur `https`, kein anderer Port als 443, keine Zugangsdaten in der Adresse, ein Name und keine Zahlenadresse, kein Name aus dem eigenen Netz (`localhost`, `.local`, `.lan`, `.internal`, `.home.arpa`, `fritz.box` und ähnliche)
- nicht derselbe Rechner wie in `remote_url`, denn sonst erführe der andere Anbieter, wer das Bild ansieht. Ein eigener Bilderrechner des Anbieters ist erlaubt.
- Erst beim Verbinden zeigt sich, wohin ein Name führt: Adressen im eigenen Netz und auf dem Gerät selbst lehnt LiChat ab.
- ohne Schlüssel, ohne Umleitung, höchstens 16 MB, 60 Sekunden im Ganzen (auch wenn der Server Byte für Byte schickt) und 40 Millionen Pixel. Die Art zählt nach dem Inhalt (JPEG, PNG, WebP, GIF), nicht nach dem Kopf der Antwort. Gezeigt und abgelegt wird nur ein neu geschriebenes JPEG.
- `sensitive`: verdeckt, geladen erst beim Antippen. Mit Inhaltswarnung (`hinweis`) deckt „Anzeigen“ Text und alle Bilder auf einmal auf, einzeln gefragt wird nicht noch einmal. „Verbergen“ verdeckt alles wieder. Dabei bleibt die Warnung an ihrer Stelle stehen, auch wenn man am Ende des Gesprächs war: Aufgeklappt wird nach unten. Ist darunter zu wenig Platz, rückt sie so weit nach oben, dass der Inhalt zu sehen ist, höchstens bis an den oberen Rand. Beim Verbergen bleibt sie stehen. Bilder in Anfragen erst nach dem Annehmen.

**Felder** in `anhaenge`: wie bisher `art`, `url`, `alt`. Nur bei Bildern, die LiChat selbst zeigt, dazu `id`, `vorschau_url`, `breite` und `hoehe` (aus `meta.original`, wenn bekannt), `heikel` (nur wenn wahr).

**Ablage:** `bilder/` im Ordner des Kontos, jedes Bild einzeln versiegelt, zusammen höchstens 200 MB, älteste zuerst weg. Beim Löschen der Nachricht oder des Gesprächs und beim Abmelden sind sie weg.

Gemeinsame Fälle: `bilder` in `faelle.json`.

## 13. Abgleich, solange ein Gespräch zu sehen ist (ab 1.0.65)

Löscht oder ändert die andere Seite eine Nachricht, meldet der Datenstrom das für private Nachrichten nicht verlässlich. `load` beim Öffnen fängt es auf, dazwischen `lookOver(cid)` / `look_over(cid)` → hat sich etwas geändert?

- **Wann:** jede Minute, nur solange das Gespräch wirklich vor Augen ist (Fenster vorn, App sichtbar), nie zwei zugleich, nicht bei Anfragen und nicht, wenn das Gerät abgemeldet ist.
- **Was:** die letzten 20 Nachrichten mit `masto_id`, ohne gelöschte und zurückgezogene, eigene eingeschlossen. Eine einzige Frage: `GET /api/v1/statuses?id[]=…&id[]=…` (Mastodon ab 4.3.0).
- **Fehlt eine in der Antwort,** einzeln fragen (`GET /api/v1/statuses/:id`), höchstens die letzten fünf je Durchgang. Nur ein 404 dort heißt zurückgezogen. Bei jedem anderen Fehler bleibt sie stehen.
- **Kennt der Anbieter die Sammelfrage nicht** (400, 404, 405, 422 oder keine Liste), nur die letzten fünf einzeln fragen. Das gilt je Anbieter bis zum nächsten Start von LiChat, dann wird neu probiert.
- **Geändertes** wie beim Laden übernehmen (`edited_at` neuer), ohne Meldung und ohne „ungelesen“. Neue Nachrichten kommen weiter nur über Datenstrom und Nachholen.
- Es wird nur neu gezeichnet, wenn sich etwas geändert hat. Die Stelle im Gespräch bleibt.
