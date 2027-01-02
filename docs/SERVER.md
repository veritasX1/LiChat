# Einen eigenen LiChat-Server betreiben

Zwischen euren Geräten sitzt ein Server, der die verschlüsselten Nachrichten weiterreicht.
Er bekommt nur Pakete, die schon auf den Geräten verschlüsselt wurden. Diese Anleitung richtet ihn auf einem Raspberry Pi
oder einem anderen Rechner mit Debian, Ubuntu oder Raspberry Pi OS ein.

Es gibt zwei Wege: den einfachen mit einem einzigen Befehl und den von Hand, wenn auf dem Rechner schon Webseiten laufen oder du alles selbst
festlegen willst.

## Was du brauchst

- Einen Rechner, der dauerhaft läuft, z. B. einen Raspberry Pi 4 mit einer externen Festplatte oder SSD.
  Die Daten sollen nicht auf der SD-Karte liegen.
- Eine eigene Adresse im Internet, z. B. `chat.example.org`, die auf deinen Anschluss zeigt.
  Bei wechselnder IP hilft ein DynDNS-Dienst (deSEC, DuckDNS, der eigene Router).
- Im Router die Ports **80** und **443** auf diesen Rechner weitergeleitet, für Anrufe unterwegs auch **3478** (UDP und TCP).
- Zugang per Terminal mit `sudo`.

## Der einfache Weg

Eine Zeile im Terminal:

```
sudo apt install -y git && git clone https://github.com/veritasX1/LiChat.git && sudo LiChat/lichat-server einrichten
```

Der Befehl fragt nach deiner Adresse, prüft den Rechner und sagt, was er vorhat. Erst nach deinem Ja ändert er etwas: Er installiert Docker, startet
LiChat, holt das Zertifikat für HTTPS und richtet eine tägliche Sicherung ein. Fehlt etwas, sagt er, was zu tun ist. Danach startest du ihn einfach
noch einmal.

Am Ende zeigt er einen QR-Code. Scanne ihn mit LiChat auf deinem Handy und gib deinen Namen ein: Damit bist du Betreiber deines Servers.

Diese Befehle brauchst du später:

| Befehl | Was er tut |
|---|---|
| `sudo lichat-server status` | zeigt, ob alles läuft, und sonst, was zu tun ist |
| `sudo lichat-server einladen` | macht eine Einladung mit Link und QR-Code |
| `sudo lichat-server aktualisieren` | holt die neue Fassung. Startet sie nicht, läuft die alte weiter |
| `sudo lichat-server aktualisieren --zurueck` | geht zur vorigen Fassung zurück |
| `sudo lichat-server sichern --nach /media/…` | sichert auf einen USB-Stick, mit Kennwort verschlossen |
| `sudo lichat-server zurueckspielen` | holt eine Sicherung zurück |
| `sudo lichat-server anrufe an` | hilft bei Anrufen, wenn die Geräte sich unterwegs nicht direkt erreichen |
| `sudo lichat-server fediverse an` | erlaubt Gespräche mit Mastodon und ähnlichen Diensten |

**Anrufe unterwegs.** Im selben WLAN sprechen die Geräte direkt miteinander. Unterwegs klappt das oft nur, wenn dein Server den Ton weitergibt. Der
Befehl fragt beim Einrichten danach und stellt alles selbst ein. Du gibst nur im Router zusätzlich 3478 frei. Mithören kann dein Server nicht. Er sieht
aber, von welchen Internetadressen wann und wie lange gesprochen wird, und zeichnet das nicht auf. Ausschalten: `sudo lichat-server anrufe aus`

Alle Anrufe zusammen nehmen sich höchstens 20 MBit/s, das reicht für etwa fünf zugleich. Lädt dein Anschluss langsamer als 40 MBit/s hoch, sag es dem
Server. Die Zahl steht in deinem Vertrag, zum Beispiel 10: `sudo lichat-server anrufe an --hochladen 10`. Er nimmt sich davon die Hälfte, mindestens aber 4 MBit/s, weil
ein Anruf so viel braucht. Unter 8 MBit/s ist das mehr als die Hälfte, dann kann während eines Anrufs anderes langsamer werden.

**IPv6:** Zeigt deine Adresse auch oder nur auf IPv6, gib 3478 im Router dort ebenso frei. Sonst versucht es ein Handy unter Umständen über IPv6 und kommt
nicht durch. Docker nimmt IPv6 ab Werk an und reicht es an die Weiterleitung weiter. Hast du in Docker `userland-proxy` ausgeschaltet, geht das nicht,
dann trag für die Adresse nur IPv4 ein.

**Große Anhänge** gehen ohne weitere Einstellung: bis 2 GB je Datei und zusammen 10 GB je Gerät. Ist weniger als ein Zehntel der Platte frei, nimmt der
Server keine großen Anhänge mehr an. `sudo lichat-server status` sagt es dir.

**Die Sicherung** läuft jeden Tag um 3 Uhr, sieben werden aufgehoben. Darin sind Accounts, Geräte, Einstellungen und die Schlüssel des Servers, aber keine
Nachrichten oder Anhänge, die noch auf Abholung warten. Sie liegt auf derselben Platte wie der Server. Sichere deshalb ab und zu auch auf einen USB-Stick.

Beim Zurückspielen auf demselben Rechner bleiben entfernte Geräte entfernt und gelöschte Accounts gelöscht, ihre Namen bekommt niemand neu.
Benutzte Einladungen gelten nicht noch einmal, und Betreiber bleibt, wer es zuletzt war.

**Neuer Rechner?** Steck den USB-Stick an und starte `sudo LiChat/lichat-server einrichten --aus /media/…/lichat-sicherung-…`, mit dem Datum aus dem Dateinamen.

**Läuft schon ein Webserver**, ändert der Befehl daran nichts. Er legt die passende Einstellung für nginx bereit und sagt dir, wo sie liegt.

**Daten auf einer USB-Platte?** Beim Raspberry Pi sollen sie nicht auf der SD-Karte liegen. Schließ die Platte an und nenn ihren Ordner:
`sudo LiChat/lichat-server einrichten --ordner /mnt/platte/lichat`

`aktualisieren` holt auch Sicherheitskorrekturen für die Programme, auf denen LiChat läuft, selbst wenn es keine neue Fassung von LiChat gibt. Starte es am
besten einmal im Monat, `status` erinnert dich daran. Startet etwas danach nicht, läuft das Vorige weiter.

Aktualisiert wird nur, wenn du es startest. Verbindungen baut der Befehl nur zu den Stellen auf, von denen er etwas holt: GitHub, Docker Hub, PyPI, die
Paketquellen deines Systems und Let’s Encrypt für das Zertifikat. Außerdem ruft er deine eigene Adresse auf, um zu prüfen, ob sie erreichbar ist.

# Von Hand einrichten

Diesen Teil brauchst du nur, wenn du den einfachen Weg nicht nimmst. Rechne mit einer halben Stunde, beim ersten Mal vielleicht etwas mehr.

## 1 · Programme installieren

```
sudo apt update
sudo apt install -y git docker.io docker-compose-v2 nginx certbot python3-certbot-nginx sqlite3
```

Auf Raspberry Pi OS und Debian 12 heißt das Compose-Paket anders. Dort installierst du Docker am einfachsten nach der
Anleitung auf docs.docker.com (Paket `docker-compose-plugin`) und lässt `docker.io docker-compose-v2` oben weg.

## 2 · LiChat holen und einstellen

```
git clone https://github.com/veritasX1/LiChat.git
cd LiChat
cp deploy/env.beispiel deploy/.env
nano deploy/.env
```

In `deploy/.env` stehen zwei Zeilen, die jeder Server braucht:

```
# deine Adresse, ohne https://
LICHAT_DOMAIN=chat.example.org
# wo die Datenbank liegt
LICHAT_DATEN=/srv/lichat/daten
```

Dazu kommt auf Wunsch eine dritte Zeile, die Adresse hinter den Namen:

```
LICHAT_ADRESSE=example.org
```

Aus „erika“ wird damit „erika@example.org“, so wie bei einer E-Mail-Adresse. Die Adresse darf kürzer sein als
`LICHAT_DOMAIN`: Der Server kann unter `chat.example.org` laufen und die Namen trotzdem auf `example.org` enden. Nimm
eine Domain, die dir dauerhaft gehört. **Sie lässt sich nach dem ersten Start damit nicht mehr ändern**, weil sie in den
Gesprächen aller Geräte steht. Der Server merkt sie sich im Datenordner und startet mit einer anderen nicht. Ohne diese
Zeile bleibt alles bei den kurzen Namen, und du kannst die Adresse später nachtragen. Eure Gespräche laufen dabei weiter.

Den Datenordner anlegen. Er gehört dem Benutzer 1000, mit dem der Server im Container läuft:

```
sudo install -d -o 1000 -g 1000 -m 700 /srv/lichat/daten
```

## 3 · Server starten

```
sudo docker compose -f deploy/docker-compose.yml up -d --build
curl http://127.0.0.1:8440/v1/health
```

Die Antwort sieht so aus: `{"ok": true, "version": "1.0.0"}`. Der Server lauscht nur auf `127.0.0.1`. Von außen
erreicht man ihn erst über nginx. Er startet nach einem Neustart des Rechners von selbst.

## 4 · nginx und HTTPS

```
sudo cp deploy/nginx-lichat.conf /etc/nginx/sites-available/lichat
sudo sed -i 's/DEINE-DOMAIN/chat.example.org/g' /etc/nginx/sites-available/lichat
sudo ln -s ../sites-available/lichat /etc/nginx/sites-enabled/lichat
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d chat.example.org
```

certbot holt ein kostenloses Zertifikat von Let's Encrypt und erneuert es später von selbst. Danach prüfen, diesmal
von außen:

```
curl https://chat.example.org/v1/health
```

nginx schreibt für LiChat kein Zugriffsprotokoll (`access_log off`). Der Server selbst führt
auch keins. Geht etwas schief, notiert er nur, welche Art von Anfrage es war und an welcher Stelle im Programm es
passierte, ohne Benutzernamen, Codes oder IP-Adressen.

## 5 · Einladen

Registrieren kann sich nur, wer eine Einladung hat. Die erste ist für dich selbst:

```
sudo docker exec lichat-server python3 -m lichat_server.admin betreiber-einladung
```

Wer sich damit anmeldet, ist Betreiber dieses Servers. Sie gilt einmal und einen Tag. Hast du schon einen Account, geht es
auch nachträglich: `… admin betreiber dein.name`

**Wer darf einladen?** Auf einem neuen Server nur der Betreiber, in der App unter „Neue Nachricht“ > „Jemanden einladen“. In seinen
Einstellungen steht unter „Dein Server“ der Schalter „Nur der Betreiber lädt ein“. Ist er aus, können alle einladen, die den
Server nutzen. Hatte dein Server schon Accounts, als diese Funktion dazukam, bleibt es dort dabei, dass alle einladen können, bis du umstellst. Beim Umstellen
gelten Einladungen nicht mehr, die andere verschickt haben und die noch offen sind.

Du kannst Einladungen auch am Server erzeugen:

```
sudo docker exec lichat-server python3 -m lichat_server.admin invite "für Bernd"
```

Ausgegeben werden der Code und ein Link wie `https://chat.example.org/e/…`. Die Seite hinter dem Link zeigt einen
QR-Code und für alle, die LiChat noch nicht haben, einen Link zum Herunterladen. Wer LiChat installiert hat, scannt ihn beim Einrichten, gibt nur noch einen Namen ein und ist drin. Ohne Kamera
gehen auch Serveradresse und Code von Hand.

Unter `/g` liegt die Seite für Einladungslinks in Gruppen. Betreibst du einen eigenen Proxy mit einzeln eingetragenen Pfaden, muss er auch `/g` an LiChat weitergeben,
so wie `/e/`. In den mitgelieferten Vorlagen steht das schon.

In der App sind pro Person höchstens fünf offene Einladungen möglich, jede gilt sieben Tage. Per Ton gesendete gelten nur zehn Minuten.

## Sicherung

Alles Wichtige liegt in dem Ordner aus `LICHAT_DATEN`: die Datenbank und die verschlüsselten Anhänge. Darin stehen nur
Benutzernamen, Geräte-IDs, öffentliche Schlüssel und noch nicht abgeholte, verschlüsselte Pakete. Die Gespräche selbst
liegen auf den Geräten, nicht auf dem Server.

Eine Sicherung im laufenden Betrieb:

```
sudo sqlite3 /srv/lichat/daten/lichat.db ".backup '/srv/lichat/sicherung-$(date +%F).db'"
```

Hast du den Server mit anderen verbunden, gehören auch seine Schlüssel dazu, also die Dateien `serverschluessel` und `fediverseschluessel` im Datenordner.
Fehlen sie nach einer Wiederherstellung, lehnen andere Server deinen ab. Bewahre sie getrennt von der Datenbank auf: Mit beidem zusammen
lässt sich herausfinden, wer im Fediverse mit wem schreibt.

```
sudo sh -c 'cp -p /srv/lichat/daten/*schluessel /pfad/zu/einem/anderen/ort/'
```

## Aktualisieren

```
cd LiChat
git pull
sudo docker compose -f deploy/docker-compose.yml up -d --build
```

Von 1.0.23 auf 1.0.45 kommt nur die Tabelle für die Gerätelisten dazu, sie entsteht beim Start von selbst. In welcher Reihenfolge
du Server und Apps aktualisierst, ist dabei egal. Die Gerätelisten gibt es aber erst, wenn der Server aktualisiert ist.

Mit 1.0.47 kann der Server eine Adresse hinter den Namen bekommen (Schritt 2). Ohne `LICHAT_ADRESSE` ändert sich nichts. Trag sie am besten
erst ein, wenn alle ihre Apps aktualisiert haben: Ein Gerät mit einer älteren App kommt in umgestellte Gespräche erst nach dem Update hinein.

Mit 1.0.53 kommen Tabellen für die Verbindung zu anderen Servern dazu, auch sie entstehen beim Start von selbst. Die Verbindung bleibt aus, bis
du sie einschaltest. Das Abbild enthält dafür zusätzlich das Python-Paket cryptography.

Mit 1.0.55 kommt eine Tabelle für den Status dazu (Dateien, die nach 24 Stunden gelöscht werden), auch sie entsteht beim Start von selbst.
Die Apps zeigen den Status erst, wenn der Server aktualisiert ist.

Die Apps verbinden sich danach von selbst neu. Was in der kurzen Pause gesendet wurde, geht automatisch nach.

## Wie viele Geräte ein Server schafft

Jede offene App hält eine wartende Verbindung zum Server, damit Nachrichten sofort ankommen. Der Container hat dafür 128 Plätze. Einen Teil hält der
Server für alles andere frei. Sind keine mehr frei, kommen Nachrichten trotzdem an, aber etwas später, weil die App dann in Abständen nachfragt. Die Zahl
steht in `deploy/Dockerfile` hinter `--threads`. Es darf nur einen Worker geben, denn die wartenden Verbindungen liegen im Speicher dieses einen Prozesses.

## Mit anderen Servern verbinden (in Erprobung)

Ab Werk aus, ab 1.0.53 möglich. Bisher ist das nur mit Testservern geprüft, noch nicht zwischen zwei Servern im Internet. Eingeschaltet können eure Leute mit Personen auf anderen LiChat-Servern schreiben, auch in Gruppen und mit Fotos, Sprachnachrichten und Dateien.
Voraussetzung ist eine `LICHAT_ADRESSE`. In `deploy/.env`:

```
# „liste“: nur Server auf der Liste
# „alle“: jeder außer den gesperrten
LICHAT_VERBUND=liste
LICHAT_VERBUND_SERVER=example.net
LICHAT_VERBUND_GESPERRT=
```

Läuft der Server unter einem anderen Namen als seine Adresse, zum Beispiel unter `chat.example.org` mit der Adresse `example.org`, muss
`https://example.org/.well-known/lichat` sagen, wo er steht:

```
{"fassung": 1, "server": "https://chat.example.org"}
```

Mit nginx geht das im `server`-Block von `example.org` so:

```
location = /.well-known/lichat {
    default_type application/json;
    return 200 '{"fassung": 1, "server": "https://chat.example.org"}';
}
```

Beide Namen brauchen ein gültiges Zertifikat, und der Server muss über Port 443 erreichbar sein. Umleitungen nimmt LiChat nicht an, auch
nicht von `example.org` auf `www.example.org`. Nach jeder Änderung an `deploy/.env` den Container neu starten:

```
sudo docker compose -f deploy/docker-compose.yml up -d
```

Ob alles stimmt, sagen diese Befehle:

```
# Einstellungen, bekannte Server, was noch wartet
sudo docker exec lichat-server python3 -m lichat_server.admin verbund
# Finden andere diesen Server?
sudo docker exec lichat-server python3 -m lichat_server.admin verbund-pruefen
# Ist der andere erreichbar?
sudo docker exec lichat-server python3 -m lichat_server.admin verbund-pruefen example.net
```

Manche Router lassen Anfragen aus dem eigenen Netz an die eigene öffentliche Adresse nicht zu. Dann schlägt der zweite Befehl fehl, obwohl von
außen alles geht. Bitte in dem Fall jemanden mit einem anderen Server, deinen zu prüfen.

**Einen Server sperren.** Trag ihn bei `LICHAT_VERBUND_GESPERRT` ein, mehrere mit Komma getrennt, und starte neu. Danach geht nichts mehr dorthin,
und von dort wird nichts mehr angenommen. Die Sperre gilt auch, wenn der Server auf deiner Liste steht.

**Wer darf eure Leute anschreiben?** Von außen nur, wer ihren Kontakt hat (gescannt oder als Link) oder mit ihnen in einer Gruppe ist. Alle anderen können über die Adresse eine Anfrage stellen. Sie
enthält keinen Text und keinen Link, und jeder kann Anfragen in seiner App abschalten. Je Person sind 20 Anfragen am Tag möglich, von einem
anderen Server zusammen 200. Eine Person bekommt von einem Server höchstens 10 am Tag und hat höchstens 5 offene von dort. In der App kann sie
alle von einem Server löschen oder keine mehr von dort annehmen.

Der Server erzeugt beim ersten Start damit einen eigenen Schlüssel (`serverschluessel` im Datenordner) und unterschreibt damit seine
Anfragen. Die Datei gehört in die Sicherung: Mit einem neuen Schlüssel nehmen die anderen nichts mehr von ihm an. Meldet dein
Server im Protokoll, dass ein anderer einen neuen Schlüssel hat, frag dort nach. Stimmt es, hilft
`sudo docker exec lichat-server python3 -m lichat_server.admin server-vergessen example.net`.

## Brücke ins Fediverse (in Erprobung)

Ab Werk aus. Eingeschaltet können eure Leute mit einzelnen Personen im Fediverse schreiben, zum Beispiel auf Mastodon. Geprüft ist das mit
Mastodon (auch im Internet mit mastodon.social) und GoToSocial, dort bisher nur mit eigenen Testservern.

**Das solltest du vorher wissen:** Diese Nachrichten sind **nicht Ende-zu-Ende verschlüsselt**. Dein Server und der andere können sie lesen. Dein Server
speichert keinen Text im Klartext: Empfangenes verschließt er sofort für die Geräte der Person, Gesendetes wartet höchstens eine Stunde im
Arbeitsspeicher. Als Betreiber könntest du trotzdem mitlesen. Sag das den Leuten, die deinen Server nutzen.

Voraussetzung ist eine `LICHAT_ADRESSE`. In `deploy/.env`:

```
# „liste“: nur Server auf der Liste
# „alle“: jeder außer den gesperrten
LICHAT_FEDIVERSE=liste
LICHAT_FEDIVERSE_SERVER=example.net
LICHAT_FEDIVERSE_GESPERRT=
```

Danach entscheidet jede Person in der App selbst. Wer es nicht einschaltet, ist dort nicht zu finden.

Die mitgelieferte nginx-Vorlage leitet `/fedi/` und `/.well-known/webfinger` schon weiter. Hast du sie vor dieser Fassung eingerichtet, übernimm die
beiden Abschnitte aus `deploy/nginx-lichat.conf`. Läuft der Server unter einem anderen Namen als seine Adresse, fragen andere Server bei der Adresse
nach. Dann gehört im `server`-Block von `example.org` dazu:

```
location = /.well-known/webfinger {
    proxy_pass https://chat.example.org;
    proxy_ssl_server_name on;
}
```

Der Server erzeugt beim ersten Start damit den Schlüssel `fediverseschluessel` im Datenordner. Er gehört in die Sicherung (siehe oben).

**Einen Server sperren.** Trag ihn bei `LICHAT_FEDIVERSE_GESPERRT` ein und starte neu. Unabhängig davon kann jede Person einzelne Leute und ganze
Server blockieren.

**Ausschalten.** Nimmst du die Einstellung heraus, antwortet dein Server dort nicht mehr. Die Profile bleiben gespeichert,
gelöscht werden sie dabei nicht. Soll es für immer sein, bitte eure Leute, vorher in der App „Profil endgültig löschen …“ zu wählen: Dann sagt dein
Server den anderen Bescheid und versucht es einen Tag lang.

## Anrufe zwischen verschiedenen Netzen

Ab Werk aus. Im selben WLAN sprechen zwei Geräte direkt miteinander, dafür braucht ihr nichts. Unterwegs lassen viele Netze keine direkte
Verbindung zu. Dann hilft eine Weiterleitung: ein eigener kleiner Dienst (coturn) neben dem LiChat-Server, über den Ton und Bild laufen.

Hast du den einfachen Weg genommen, genügt `sudo lichat-server anrufe an`. Von Hand geht es so:

**Das solltest du vorher wissen:** Ton und Bild sind Ende-zu-Ende verschlüsselt, die Weiterleitung kann nichts mithören. Sie sieht aber, von
welchen Internetadressen gesprochen wird, wann und wie lange. Aufgezeichnet wird davon nichts. Ein Sprachanruf belastet
den Anschluss deines Servers mit rund 0,1 MBit/s in jede Richtung. Ein Videoanruf
braucht viel mehr. Die Weiterleitung lässt je Verbindung höchstens 1 MBit/s zu, das Bild wird dann von selbst kleiner.

In `deploy/.env` (das Geheimnis erzeugt `openssl rand -hex 32`):

```
LICHAT_WEITERLEITUNG=chat.example.org:3478
LICHAT_WEITERLEITUNG_GEHEIMNIS=…
```

```
sudo docker compose -f deploy/docker-compose.yml --profile weiterleitung up -d --build
```

Im Router und in der Firewall gibst du dafür **nur den Port 3478** frei, UDP und TCP. Weitere Ports sind nicht nötig, weil sich beide Seiten
innerhalb der Weiterleitung treffen.

**Wer sie nutzen darf:** Nur wer auf deinem Server angemeldet ist, bekommt Zugangsdaten. Sie gelten zwölf Stunden, die App schickt sie der
angerufenen Person verschlüsselt mit. Weitergeleitet wird nur zwischen den beiden Seiten eines Anrufs, nicht in dein Heimnetz, nicht auf den
Server und nicht ins übrige Internet. Zusammen nimmt sich die Weiterleitung höchstens 20 MBit/s, das reicht für etwa fünf Anrufe zugleich. Ist dein
Anschluss langsamer, setz in `.env` den Wert `LICHAT_WEITERLEITUNG_MBIT` herunter, mindestens auf 4.

**Prüfen, bevor du den Port öffnest.** Das Geheimnis fragt das Programm ab, es steht nirgends im Klartext auf dem Bildschirm:

```
python3 tools/weiterleitung/sperren.py --gegen 127.0.0.1 --eigene "$(sudo docker exec lichat-weiterleitung hostname -i)"
```

Hast du `LICHAT_WEITERLEITUNG_MBIT` unter 20 gesetzt, häng `--mbit` mit deinem Wert an.

## Was der Server von allein tut

- Abgeholte Nachrichten löscht er sofort. Bis ihre verschlüsselten Reste auch aus dem Schreibprotokoll der Datenbank verschwunden sind, dauert es
  meist höchstens eine Minute.
- Was für einen anderen Server bestimmt ist, der gerade aus ist, bewahrt er höchstens 30 Tage auf und versucht es immer wieder.
- Fotos und Dateien von anderen Servern reicht er nur durch. Gespeichert sind sie auf dem Server der Person, die sie gesendet hat.
- Anfragen von anderen Servern bewahrt er verschlossen auf, bis sie beantwortet sind, höchstens 30 Tage. Danach merkt er sich bis zum Ende dieser
  Zeit nur, dass schon gefragt wurde.
- Nicht abgeholte Nachrichten und Anhänge löscht er nach 30 Tagen. Ein Foto, das man nur einmal ansehen kann, ist weg, sobald alle es geöffnet
  haben, ungeöffnet nach 14 Tagen. Abgelaufene Einladungen und PINs fallen ebenfalls weg. Der Aufräumlauf startet höchstens einmal
  pro Stunde von selbst.
- Gegen Missbrauch begrenzt er Registrierungen, Anmeldeversuche, Einladungen, PINs, das Abholen von Schlüsseln und die
  Größe der Anhänge. Bei IPv4 zählt er je Adresse, bei IPv6 je Anschluss (/64).
- Ein Anhang darf ab Werk bis 2 GB groß sein. Alle Anhänge eines Geräts zusammen dürfen 10 GB belegen, und 10 % der Platte bleiben für große
  Anhänge gesperrt. Ändern lässt sich das in `deploy/.env`, danach neu starten:

  ```
  LICHAT_ANHANG_GROESSE=500M      # ein einzelner Anhang
  LICHAT_ANHANG_JE_GERAET=5G      # alle Anhänge eines Geräts zusammen
  LICHAT_PLATTE_FREI=20           # Prozent der Platte, die frei bleiben
  ```

  Große Anhänge kommen in Stücken von 8 MB. Bricht die Verbindung ab, geht es dort weiter. Was zwei Tage liegen bleibt, löscht der Server.

## Wenn etwas hakt

**`sudo docker logs lichat-server` meldet „dieser Server heißt schon …“.**
In `deploy/.env` steht eine andere `LICHAT_ADRESSE` als beim ersten Start. Die alte wieder eintragen und neu starten.

**`curl http://127.0.0.1:8440/v1/health` antwortet nicht.**
`sudo docker logs lichat-server` zeigt den Grund. Meist gehört der Datenordner nicht dem Benutzer 1000 (Schritt 2).

**certbot meldet einen Fehler.**
Die Adresse zeigt noch nicht auf deinen Anschluss, oder Port 80 ist im Router nicht weitergeleitet. Mit
`dig +short chat.example.org` prüfen, ob die richtige IP herauskommt.

**Zu Hause geht es, unterwegs nicht.**
Port 443 ist nicht weitergeleitet, oder der Anbieter vergibt keine öffentliche IPv4-Adresse (DS-Lite). Dann hilft IPv6
oder ein Tunnel; dein Anbieter kann dir sagen, was bei dir geht.

**Die App sagt „Keine Verbindung zum Server“.**
Ist der Server erreichbar (`curl https://chat.example.org/v1/health`)? Die App versucht es von selbst weiter. Nicht
gesendete Nachrichten gehen raus, sobald die Verbindung zurück ist.

## Bekannte Grenzen

- Geräte melden sich mit einem Zugangs-Token an, über HTTPS. In der Datenbank liegt nur dessen Prüfsumme, auf dem
  Gerät ist es verschlüsselt. Signierte Anfragen kommen in einer späteren Version.
- Der Server sieht, welches Gerät wann Nachrichten abholt und an welche Geräte gesendet wird. Was in den Nachrichten
  steht, wer in einer Gruppe ist und wie sie heißt, sieht er nicht.

Den Server darüber hinaus härten (Firewall, SSH, Updates, Wächter): [lisoftware.de/sicherheit](https://lisoftware.de/sicherheit/).

Mehr dazu: [Architektur](ARCHITEKTUR.md) · [Transparenzbericht](TRANSPARENZ-1.0.md)
