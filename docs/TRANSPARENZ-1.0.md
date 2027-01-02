# Transparenzbericht LiChat

Stand: 2. Januar 2027 (Android, Ubuntu und Server 1.5) · geprüft von Michelle (Test) · Quelltext: github.com/veritasX1/LiChat

Was macht LiChat auf deinem Gerät, was landet auf dem Server, und mit wem verbindet sich die App? Das steht hier, und du kannst es im Quelltext nachprüfen. Als Maßstab dient unser Wertekompass. An erster Stelle kommt dort die Privatsphäre, danach die Kontrolle durch dich. LiChat soll außerdem einfach sein und nie etwas kosten.

## Kurz gesagt

- Deine Nachrichten laufen über **einen** Server: den, den du selbst einträgst. Ab Werk ist keiner eingetragen. Zu Personen auf anderen Servern reicht er deine Nachrichten weiter, wenn sein Betreiber das eingeschaltet hat.
- Bei einem Anruf verbinden sich eure Geräte direkt oder über den Server der Person, die anruft. Vier weitere Verbindungen gibt es, alle in deiner Hand: Meldest du dich mit einem Mastodon-Account an, spricht die App auch mit deinem Mastodon-Server. LiChat fragt lisoftware.de nach Updates (abschaltbar), und ein Signal-Sticker-Paket lädt LiChat nur, wenn du es verlangst. Unter Ubuntu kannst du Vorschauen für deine Links einschalten, ab Werk ist das aus.
- Nachrichten, Fotos, Sprachnachrichten und Dateien sind **Ende-zu-Ende-verschlüsselt** (MLS nach RFC 9420). Der Server bekommt sie nur verschlüsselt. Ausgenommen sind Nachrichten ins Fediverse und über einen Mastodon-Account: Die sind unverschlüsselt, und die beteiligten Server können sie lesen. Auch der Rundruf und das Morsen sind unverschlüsselt. Ab Werk ist nichts davon eingeschaltet.
- Werbung und Tracker gibt es in LiChat nicht. Es schickt auch keine Nutzungsdaten und kommt ohne Google-Dienste aus.
- Zum Anmelden reichen eine Einladung und ein Name, den du dir aussuchst. Nach Telefonnummer oder Adressbuch fragt LiChat nicht.
- Der Server löscht Nachrichten, sobald dein Gerät sie abgeholt hat. Holt es sie nicht ab, löscht er sie nach 30 Tagen. Fotos und Dateien liegen dort verschlüsselt bis zu 30 Tage.

## Verbindungen

| Wohin | Wann | Wozu |
|---|---|---|
| Dein LiChat-Server | solange die App läuft, als wartende Abfrage | Nachrichten senden und abholen, Schlüssel austauschen |
| lisoftware.de (Android: APK von lisoftware.de oder GitHub; Ubuntu: Paket von lisoftware.de) | beim Start der App und danach alle 6 Stunden, abschaltbar (Android: Einstellungen → Updates, Ubuntu: Einstellungen → Softwareupdate), und wenn du selbst suchst | fragen, ob es eine neue Version gibt, und sie laden: im WLAN und am Kabel schon vorab, sonst wenn du auf die Mitteilung tippst. Hast du Vorschau-Versionen eingeschaltet, fragt LiChat dort auch danach |
| cdn.signal.org | nur wenn du einen Signal-Sticker-Link einfügst und das Laden bestätigst | dieses eine Sticker-Paket holen, danach liegt es auf deinem Gerät |
| dein Mastodon-Server und der Rechner, auf dem er Bilder ablegt | nur wenn du dich mit einem Mastodon-Account anmeldest | private Nachrichten senden und abholen, Bilder daraus laden |
| die Seite, deren Link du schreibst (nur Ubuntu) | nur wenn du „Vorschau für Links erstellen“ einschaltest, ab Werk aus | Titel, Beschreibung und Bild für die Vorschau holen, die verschlüsselt mitgeht |
| das Gerät der anderen Person und die Weiterleitung des Servers, bei dem die anrufende Person angemeldet ist | nur bei einem Anruf. Rufst du an, meldet sich dein Gerät bei der Weiterleitung an, während es noch klingelt. Wirst du angerufen, erst wenn du annimmst. Mit dem Gerät der anderen Person verbindet es sich immer erst nach dem Annehmen. | Ton und Bild übertragen |
| sonst nirgendwohin | | |

- Mitteilungen laufen über eine eigene, dauerhafte Verbindung zu deinem Server, nicht über Google-Push.
- Links in Nachrichten werden erkannt, aber erst geöffnet, wenn du sie antippst, im Browser deiner Wahl. Bekommst du einen Link mit Vorschau, lädt LiChat dafür **nichts aus dem Netz**: Sie steckt in der Nachricht.
- Vorschauen erstellt nur das Gerät, das den Link schreibt, und nur, wenn du es unter Ubuntu eingeschaltet hast. Dann fragt es den Rechner, der im Link steht, und zugehörige wie bilder.example.org, sonst niemanden. Er sieht deine Internetadresse, aber keine Kennung und keine Cookies. LiChat nennt dabei seinen Namen nicht.
- Die Update-Suche überträgt keine Kennung und keine Gerätedaten. Wie bei jedem Abruf sieht der Server die IP-Adresse. Installiert wird nur, wenn du es antippst. Vor der Installation prüft LiChat Prüfsumme und Signatur, unter Android auch den Paketnamen. Unter Ubuntu startet es die neue Version erst zur Probe in einem leeren Ordner, und die bisherige läuft weiter, wenn die neue nicht startet. LiChat aus dem Quelltext (Git-Ordner) sucht nicht nach Updates. Eine Grenze gibt es: Hält jemand die Verbindung zu lisoftware.de auf oder liefert dir einen alten Stand aus, erfährt LiChat nichts von neueren Versionen. Eine fremde oder ältere Version einschleusen kann so niemand.
- Keine Karten, keine GIF-Suche, keine Schriftarten aus dem Netz.
- Die App erlaubt nur verschlüsselte Verbindungen (HTTPS). Unverschlüsseltes HTTP ist gesperrt.

## Berechtigungen (Android)

| Berechtigung | Wofür | Wann gefragt |
|---|---|---|
| Internet, Netzwerkstatus | Verbindung zum Server, Neuverbindung bei Netzwechsel | nie gefragt (Systemrecht) |
| Mitteilungen | neue Nachrichten anzeigen | beim ersten Start |
| Vordergrunddienst, Start nach Neustart | die Verbindung halten, auch nach einem Neustart; während eines Anrufs das Mikrofon offen halten, auch wenn du etwas anderes ansiehst | nie gefragt (Systemrecht) |
| Akku-Optimierung ausnehmen | damit Nachrichten im Ruhezustand ankommen | einmal, du kannst ablehnen |
| Mikrofon | Sprach- und Videoanrufe (nur während des Anrufs), Sprachnachrichten, Videonachrichten und Videos für den Status (nur während der Aufnahme), „Per Ton empfangen“ (höchstens 60 Sekunden, ohne Aufnahme), Senden per Ton, Rundruf mit Tönen und Morsen mit Ton (nur solange sie im Gespräch eingeschaltet sind, ohne Aufnahme) | erst beim Tippen darauf |
| Kamera | Videoanrufe (nur eingeschaltet und solange du den Anruf ansiehst), QR-Code scannen, Foto aufnehmen, Videonachricht und Status (nur solange die Aufnahmeansicht offen ist), Lichtkopplung und Morsen mit Licht (nur solange sie im Gespräch eingeschaltet sind, ohne Aufnahme) | erst bei Benutzung, Kamera ist optional |
| Geräte in der Nähe (Android 12+), Bluetooth (bis Android 11) | kurze Nachrichten und Rundrufe per Bluetooth und die Verbindung zu einem Meshtastic-Funkgerät, nur solange es im Gespräch eingeschaltet ist; nie zur Ortsbestimmung | erst beim Tippen darauf |
| Bildschirm steuern (WAKE_LOCK) | den Bildschirm dunkel schalten, solange du eine Sprachnachricht am Ohr anhörst oder telefonierst | nie gefragt (Systemrecht) |
| Vibration | beim Auswählen eines Mitteilungstons sein Vibrieren vorführen | nie gefragt (Systemrecht) |
| Vollbild-Mitteilung, Toneinstellungen ändern | einen Anruf auf dem Sperrbildschirm zeigen, zwischen Hörer, Lautsprecher und Kopfhörer wechseln | nie gefragt (Systemrecht) |
| Bildschirmfoto erkennen (Android 14+) | Hinweis, wenn jemand ein Einmal-Bild abfotografiert | nie gefragt (Systemrecht) |
| Pakete installieren, Updates ohne Rückfrage | eine neue LiChat-Version einspielen, sonst nichts | beim ersten Update fragt Android nach |
| Biometrie | App-Sperre mit Fingerabdruck oder Bildschirmsperre | nur wenn du die App-Sperre einschaltest |

Keine Berechtigung für Kontakte, Standort, Speicher oder Fotos. Fotos wählst du über die Fotoauswahl des Systems aus, LiChat sieht nur die Bilder, die du antippst. Bibliotheken bringen keine weiteren Berechtigungen mit.

## Was auf deinem Gerät liegt

- Account, Schlüssel, Gespräche und Profil, verschlüsselt mit AES-256-GCM. Der Schlüssel liegt auf Android im Keystore, unter Ubuntu im GNOME-Schlüsselbund.
- Android braucht zum Senden, Weiterleiten und Öffnen von Dateien kurz unverschlüsselte Kopien. Sie liegen nur in LiChats eigenem Speicher und werden danach gelöscht, nach einem Absturz beim nächsten Start. Dateien, die du in einer anderen App geöffnet oder dorthin geteilt hast, bleiben in LiChats Speicher, bis die Nachricht gelöscht wird, spätestens bis du LiChat das nächste Mal startest. Was die andere App selbst speichert, kann LiChat nicht löschen.
- Ubuntu legt Fotos (HEIC), Videos, Aufnahmen und Tondateien beim Verarbeiten sowie zum Ansehen geöffnete Dateien kurz unverschlüsselt in einem Ordner ab, den nur du lesen kannst. Er liegt im Arbeitsspeicher und verschwindet spätestens beim Abmelden. Reicht der Platz dort nicht, etwa bei großen Videos, nimmt LiChat seinen eigenen Datenordner auf der Festplatte. Zwischenkopien löscht LiChat nach Gebrauch. Geöffnete Dateien löscht es zusammen mit ihrer Nachricht, spätestens beim nächsten Start, ebenso, was nach einem Absturz liegen bleibt.
- Keine Sicherung in eine Cloud (Android-Backup ist ausgeschaltet).
- **Sicherung** (ab Werk aus): Eine Datei in dem Ordner, den du auswählst, verschlüsselt mit AES-256-GCM. Der Schlüssel entsteht aus einem Code von 30 zufälligen Ziffern, den LiChat einmal zeigt und nicht speichert. Für die nächste Sicherung hebt LiChat den daraus berechneten Schlüssel auf dem Gerät auf, so geschützt wie die Gespräche. In der Datei stehen Verlauf, Anhänge, Einstellungen und der Zugang zu deinem Account, aber keine Schlüssel der Gespräche: Mit Datei und Code kann jemand den gesicherten Verlauf lesen und deinen Account übernehmen, aber keine verschlüsselten Pakete von früher oder später entschlüsseln. Der Dateiname enthält Tag und Uhrzeit, keinen Namen. Wählst du einen Ordner, den eine andere App in eine Cloud überträgt, liegt die verschlüsselte Datei auch dort.
- Kommt ein Gerät aus einer Sicherung zurück, bekommt es neue Schlüssel, und das alte wird abgemeldet. Es bittet die Geräte deiner Gesprächspartner, es wieder aufzunehmen. Der Server sieht dabei, dass ein Gerät ein anderes ersetzt und an welche Geräte die Bitte geht, aber keine Inhalte. Deine Gesprächspartner lesen es im Gespräch, deine anderen Geräte melden es dir.
- Beim Senden entfernt LiChat aus Fotos die Ortsangabe, Kameradaten und Zeitstempel (EXIF). Auch aus Videos, Sprachnachrichten, GIFs und Stickern werden Zusatzdaten entfernt. Bis 1.0.59 galt das für in LiChat aufgenommene Sprachnachrichten von Android nicht: Darin standen Hersteller, Modell, Android-Version und Aufnahmezeit. Lesen konnten das nur die Empfänger. Bis 1.0.62 blieben Textkommentare aus der Datei erhalten, bei Fotos und Profilbildern von Ubuntu. In animierten Stickern (GIF, WebM, TGS) von beiden Systemen konnten außerdem Titel, Datum und Namen stehen bleiben. Auch das konnten nur die Empfänger lesen. Bis 1.0.72 ging der Dateiname mit, und der enthält oft Datum und Uhrzeit. Bei Videos blieben außerdem Angaben erhalten, die manche Kameras zwischen die einzelnen Bilder schreiben, und unter Android Zusatzdaten, wenn eine andere App ein Foto oder Video ohne richtigen Dateityp übergab. Seit 1.0.73 heißen Fotos, Videos und Tondateien neutral, und es zählt der Inhalt der Datei. Kann LiChat etwas nicht sicher entfernen, fragt es vor dem Senden. Dokumente behalten ihren Namen und werden nicht verändert.
- Bis 1.0.62 galt auf Android eine neue Nachricht schon als gelesen, wenn das Gespräch noch offen war, LiChat aber im Hintergrund lag. War die Lesebestätigung an, ging sie zu früh hinaus.
- Bricht das Laden einer großen Datei ab, bleibt der angefangene Teil verschlüsselt liegen, damit es dort weitergeht. Fragst du nicht mehr danach, löscht ihn LiChat nach sieben Tagen beim nächsten Start.
- **„Zuletzt gelöscht“** (seit 1.4): Was du löschst, liegt noch 30 Tage auf deinem Gerät. Danach löscht LiChat es dort endgültig, samt den Fotos und Dateien, die keine andere Nachricht mehr braucht. Bis 1.1 geschah das nicht von selbst, sondern nur, wenn du „Endgültig löschen“ gewählt hast. Die Dateien blieben auch dann liegen.
- **Notiz an mich** (seit 1.4): Hast du nur ein Gerät, bleiben die Notizen dort. Bei mehreren gehen sie Ende-zu-Ende-verschlüsselt an deine anderen Geräte. Sie stehen auch in der Sicherung.
- Entwürfe bleiben nur auf diesem Gerät.

## Was der Server sieht und speichert

**Nur verschlüsselt bekommt er:** Inhalte von Nachrichten und Anhängen, Umfragen und Stimmen, Gruppennamen, Gruppenbilder, Profilbilder.

**Er speichert nicht,** wer eine Nachricht geschickt hat. Beim Senden meldet sich dein Gerät aber mit seinem Zugangs-Token an, in diesem Moment könnte er es also wissen.

**Er sieht:** an welche Geräte ein Paket geht, wie groß es ist und wann es kommt, die Benutzernamen und die Anzahl der Geräte je Account. IP-Adressen nutzt er nur kurz im Speicher, um Missbrauch zu bremsen. Als Programm nennt sich die App nur „LiChat“, bei der Suche nach Updates unter Ubuntu „LiUpdate“. Handymodell, Android-Version und Python-Version stehen seit 1.5 nicht mehr dabei. Ein Zugriffsprotokoll führt der Server nicht (seit 1.0.20; davor schrieb er Pfade mit Benutzernamen und Codes in ein kleines, sich selbst überschreibendes Protokoll, ohne IP-Adressen und Inhalte). Bei einem Fehler notiert er nur die Art der Anfrage und die Stelle im Programm.

**Akustikkopplung** (Mikrofon und Töne erst nach deinem Tippen darauf): Die Nachrichten sind auch als Ton Ende-zu-Ende-verschlüsselt. Alle in Hörweite können die Töne aufnehmen, aber nicht lesen. Eine abgespielte Aufnahme erkennt LiChat und verwirft sie. Der Schlüssel wechselt mit jeder Änderung des Gesprächs, nicht mit jeder Nachricht: Wer später dein entsperrtes Gerät in die Hand bekommt, könnte Aufnahmen aus dieser Zeit entschlüsseln. Ändert sich ein Gespräch, zum Beispiel durch ein neues Gerät, hebt LiChat den vorigen Schlüssel bis zu einer Woche auf dem Gerät auf, höchstens drei davon. Sonst könnten sich zwei Geräte ohne Netz nicht verstehen, wenn nur eines von der Änderung weiß. Wird ein Gerät entfernt, löscht LiChat die alten Schlüssel, sobald es davon erfährt. Danach geht die Nachricht auch über den Server, wie jede andere. In Gruppen bis 8 Personen unterschreibt das Gerät jede Nachricht zusätzlich, verschlüsselt mitgesendet. So erkennt LiChat, von welchem Gerät sie kommt. Die Bestätigungen sind nicht unterschrieben: Ein Mitglied könnte eine für ein anderes vortäuschen. Darum steht dort nur „Bestätigung gehört“, und Häkchen gibt es dafür nicht.

**Hinweis vor Tönen, Licht und Morsen** (seit 1.0.66, abschaltbar): Bevor es losgeht, erfährt die andere Person über das Netz, dass du gleich sendest und auf welchem Weg. Der Hinweis ist Ende-zu-Ende-verschlüsselt, enthält kein Wort der Nachricht und wird nirgends gespeichert. Tippt sie auf „Zuhören“, erfährst du das. Der Server sieht nur, dass ein Paket unterwegs war. Beim Rundruf, in Gruppen, im Fediverse und bei Mastodon gibt es den Hinweis nicht.

**Bluetooth ohne Netz** (erst nach deinem Tippen darauf): Die Nachrichten sind genauso verschlüsselt wie bei der Akustikkopplung, mit denselben Schlüsseln. Dein Handy sendet dabei nur eine Zufallskennung aus, die aus dem Schlüssel des Gesprächs entsteht und alle 15 Minuten wechselt. Einen Namen sendet es nicht mit, und Android wechselt die Funkadresse von selbst. Trotzdem gilt: Wer in Reichweite ist, sieht, dass ein Gerät funkt. Wer sich gezielt damit verbindet, kann den Bluetooth-Namen deines Handys auslesen, den Android jedem verbundenen Gerät nennt. Ein Rechner mit Ubuntu sucht nur und kündigt sich nie an, zeigt beim Verbinden aber seine feste Bluetooth-Adresse. Nach „Fertig“ ist der Funk von LiChat aus.

**Lichtkopplung und Morsen** (erst nach deinem Tippen darauf): Bei der Lichtkopplung sind die Nachrichten verschlüsselt wie bei der Akustikkopplung, mit denselben Schlüsseln. Jeder in Sichtweite sieht, dass es blinkt, lesen kann es nur dieses Gespräch. Morsen ist unverschlüsselt, darauf weisen die Leiste und jede gemorste Nachricht hin. Die Kamera ist nur an, solange Lichtkopplung oder Morsen im Gespräch eingeschaltet ist. LiChat speichert keine Kamerabilder und schickt keine weg: Jedes Bild wird auf dem Gerät auf ein Raster aus 192 Helligkeitswerten verkleinert und verworfen, das Raster bleibt knapp drei Sekunden im Arbeitsspeicher. Beim Morsen mit Ton hört stattdessen das Mikrofon zu, aufgenommen wird nichts: Der Klang wird auf dem Gerät in Lautstärken je Tonhöhe umgerechnet, die höchstens acht Sekunden im Arbeitsspeicher bleiben. Alle in Hörweite können mitlesen. Gemorste Texte stehen im Gespräch, verschlüsselt gespeichert wie die anderen Nachrichten, aber nur auf diesem Gerät. Sie gehen weder an den Server noch an deine anderen Geräte.

**Meshtastic** (Versuch, erst nach Auswahl eines Funkgeräts und deinem Tippen darauf): Die Nachrichten sind verschlüsselt wie bei der Akustikkopplung, mit denselben Schlüsseln. Fremde Funkgeräte leiten sie weiter, auch über Kilometer, und manche geben sie ins Internet weiter. Lesen kann sie nur dieses Gespräch. Sichtbar sind die feste Nummer deines Funkgeräts, die Länge und der Zeitpunkt, und wer dein Funkgerät kennt, weiß damit, dass du funkst. LiChat speichert nur, welches Funkgerät du gewählt hast. Dein Funkgerät kann unabhängig von LiChat noch mehr aussenden, zum Beispiel seinen Namen und seinen Standort. Das stellst du in der Meshtastic-App ein.

**Rundruf** (erst nach deinem Tippen darauf): Ein Rundruf ist unverschlüsselt und für alle in der Nähe gedacht. Er enthält nur den Text, eine Zufallszahl gegen doppelte Anzeige und eine Prüfsumme, aber keinen Benutzernamen, keinen Account und keinen Schlüssel. Deshalb kann niemand prüfen, wer ruft, und auch dein Name im Text wäre kein Beweis. Er geht nicht über den Server und nicht an deine anderen Geräte. Mit „Zuhören“ hört LiChat auf alle erlaubten Wege zugleich: Mikrofon für Töne und Morsetöne, dazu Bluetooth und ein eingerichtetes Meshtastic-Funkgerät. Aufgenommen wird nichts. LiChat empfängt nur, solange die Leiste im Rundruf zu sehen ist, nie im Hintergrund, und hört nach zehn ruhigen Minuten auf. Über Meshtastic können fremde Funkgeräte einen Rundruf weitergeben, auch weit über die Nähe hinaus. Per Bluetooth sendet dein Handy dabei eine feste Kennung aus, an der jeder in Reichweite erkennt, dass hier jemand mit LiChat auf Empfang ist. Wer sich damit verbindet, kann den Bluetooth-Namen deines Handys auslesen. Ein Rechner kündigt sich nicht an, zeigt beim Verbinden aber seine feste Bluetooth-Adresse. Gespeichert werden Rundrufe verschlüsselt wie andere Nachrichten.

**Sprachanrufe:** Der Ton geht direkt von Gerät zu Gerät und ist Ende-zu-Ende-verschlüsselt (DTLS-SRTP). Der Fingerabdruck des Schlüssels kommt in der verschlüsselten Nachricht, mit der der Anruf beginnt. Der Server kann ihn deshalb nicht austauschen. Er sieht nur verschlüsselte Pakete, kann aber an Zahl und Zeitpunkt erkennen, dass wahrscheinlich telefoniert wird. Die andere Person erfährt die Netzadressen deines Geräts, aber erst, wenn der Anruf angenommen ist. Wer im selben Netz mitliest, sieht, welche beiden Geräte verbunden sind und wie lange, aber nicht, was gesagt wird. Erreichen sich die Geräte nicht direkt, läuft der Ton über die Weiterleitung des Servers, bei dem die anrufende Person angemeldet ist, falls es dort eine gibt. Sie kann nichts mithören, sieht aber die Internetadressen beider Seiten, wann und wie lange. Welche Anrufe innerhalb eines Tages vom selben Account ausgehen, erkennt sie an einer Kennung, die keinen Namen enthält. Das Gerät, das anruft, meldet sich dort schon an, während es klingelt. Das andere tut es beim Annehmen. Beides geschieht auch dann, wenn der direkte Weg am Ende genügt. LiChat fragt dafür keine fremden Server und nimmt nichts auf. Im Verlauf steht auf beiden Geräten, wann angerufen wurde und wie lange es dauerte.

**Videoanrufe:** Das Bild nimmt denselben Weg wie der Ton und ist genauso Ende-zu-Ende-verschlüsselt. LiChat nimmt nichts auf. Deine Kamera geht nur an, wenn du einen Videoanruf beginnst, ihn mit Kamera annimmst oder im Anruf auf „Kamera“ tippst. Ein Bild braucht viel mehr Daten als der Ton. Wer die Verbindung beobachtet, kann deshalb erkennen, dass eine Kamera an ist, aber nicht, was sie zeigt.

**Kontakte teilen:** Wer deinen Kontakt hat, kann ihn an andere weitergeben: Benutzername, Server und den Fingerabdruck deiner Schlüssel, nie deinen Namen oder dein Bild. Schreibt dein Server mit anderen Servern, steht in deinem eigenen Kontakt auch der Schlüssel, mit dem dir Personen von dort schreiben können. Gibt jemand deinen Kontakt in LiChat weiter, fehlt dieser Schlüssel. Du erfährst davon nichts. Beim Empfänger gilt er immer als ungeprüft.

**Der Server ordnet Gruppenänderungen** (seit 1.0.23): Nimmst du jemanden auf oder entfernst jemanden, fragt dein Gerät den Server, ob gerade jemand anderes schneller war. So kann sich eine Gruppe nicht mehr spalten. Der Server erfährt dabei, dass dein Gerät eine Gruppe mit dieser Kennung ändert, aber nicht, was sich ändert oder wie die Gruppe heißt. Wer die Gruppe geändert hat, speichert er nicht.

**Fehlende Gruppenänderungen** (seit 1.1): War dein Gerät eine Weile nicht verbunden und will in einer Gruppe wieder etwas senden, fragt es den Server, ob ihm dort Änderungen fehlen, und holt sie. Das betrifft auch, was LiChat von selbst sendet, etwa die Haken. Der Server sieht dabei, für welche Gruppe dein Gerät fragt, aber keine Inhalte. Führt ein anderer Server die Gruppe, sieht das auch er.

**Unlesbare Nachrichten noch einmal anfordern** (seit 1.4): Kommt eine Nachricht zu spät an, sind ihre Schlüssel manchmal schon gelöscht. LiChat bittet dann in der Gruppe darum, sie noch einmal zu schicken. Diese Bitte ist verschlüsselt. Der Server sieht wie bei jeder Nachricht nur, dass ein Paket kommt, und wie groß es ist. Die Geräte der anderen in der Gruppe erfahren, dass bei dir etwas fehlte, zeigen es aber nicht an. Damit das geht, merkt sich dein Gerät zu den letzten 300 gesendeten Paketen und den letzten 300 Bestätigungen höchstens sieben Tage lang, welche Nachricht darin war und wer sie lesen konnte, nicht noch einmal den Text. Ist inzwischen jemand neu in die Gruppe gekommen oder hattest du die Nachricht schon, wird nichts nachgeschickt. Was man nur einmal ansehen kann, schickt LiChat nie noch einmal.

**Notiz an mich** (seit 1.4): Der Server sieht, dass dein Gerät ein verschlüsseltes Paket an deine anderen Geräte schickt, wann und wie groß. Dass es eine Notiz ist, steht nicht daran. Aus Größe und Häufigkeit könnte ein Betreiber es vermuten. Fotos und Dateien darin liegen dort verschlüsselt wie in jedem Gespräch. Mit nur einem Gerät erfährt der Server nichts davon.

**Der Server bewahrt deine Geräteliste auf** (seit 1.0.45): Deine eigenen Geräte unterschreiben, welche Geräte zu dir gehören. Die Liste enthält deinen Benutzernamen, die öffentlichen Schlüssel deiner Geräte und welches Gerät den Eintrag unterschrieben hat, aber keine Gerätenamen und keine Uhrzeit. LiChat prüft die Unterschriften. Frühere Einträge bleiben stehen, auch die Schlüssel abgemeldeter Geräte. Abrufen kann die Liste jeder angemeldete Account auf deinem Server. An deine Gesprächspartner schickt LiChat sie außerdem verschlüsselt im Gespräch.

Dein Gerät fragt die Listen der Personen ab, mit denen du schreibst: nach dem Start der App, danach höchstens einmal am Tag, und wenn sich in einem Gespräch etwas ändert. In diesem Moment kann der Server sehen, nach wem es fragt. Er speichert das nicht.

**Adresse des Servers** (seit 1.0.47): Dein Gerät fragt deinen LiChat-Server nach dem Einrichten, nach dem Start der App und danach höchstens einmal am Tag nach seiner Adresse, zum Beispiel example.org. Es schickt dabei nichts über dich mit außer deiner normalen Anmeldung am Server. Hat der Server eine Adresse, steht sie danach in deinen Gesprächen hinter den Namen.

**Andere Server** (seit 1.0.53, in Erprobung, nur wenn der Betreiber deines Servers das eingeschaltet hat, ab Werk ist es aus): Du kannst dann auch mit Personen auf anderen LiChat-Servern schreiben. Deine App spricht weiter nur mit deinem eigenen Server, und der reicht die verschlüsselten Pakete weiter. Auch der andere Server bekommt sie nur verschlüsselt.

- Dein Server sieht, an welchen Server und an welche Geräte dort etwas geht. Fragt deine App nach den Geräten oder Schlüsseln einer Person, sieht er deren Namen.
- Der andere Server sieht, von welchem Server etwas kommt, für welche Geräte, wann und wie groß. Deinen Namen und deine IP-Adresse nennt ihm dein Server nicht. Auf einem Server mit sehr wenigen Leuten lässt sich trotzdem erraten, wer schreibt. Hat ein Server nur einen Nutzer, ist es immer derselbe.
- Fotos und Dateien bleiben verschlüsselt auf dem Server der Person, die sie gesendet hat. Öffnest du eine, holt dein Server sie dort ab und behält keine Kopie. Der andere Server sieht dabei ein Kennzeichen, das für dich und diese eine Datei gilt, damit er weiß, wann alle sie haben.
- In einer Gruppe mit Personen auf anderen Servern erfahren alle Mitglieder die ganzen Adressen der anderen. Die Reihenfolge der Änderungen führt der Server der Person, die das Gespräch begonnen hat.
- Dein Kontakt-Code enthält einen Zustellschlüssel. Wer ihn hat, darf dir von einem anderen Server aus schreiben. In einer Gruppe mit Personen auf anderen Servern geben die Apps die Zustellschlüssel verschlüsselt an die Mitglieder weiter. Wer mit dir in so einer Gruppe ist, kann dir deshalb auch einzeln schreiben, ohne Kontakt-Code und ohne Anfrage. Dein eigener Server speichert davon nur eine Prüfsumme. Der Server des Absenders bekommt ihn beim Senden und hebt ihn mit dem Paket auf, solange dein Server nicht erreichbar ist. Blockierst du jemanden auf einem anderen Server, macht LiChat einen neuen und teilt ihn deinen Gesprächspartnern verschlüsselt mit. Der alte gilt noch sieben Tage.

**Anfragen:** Wer nur deine Adresse kennt, kann von einem anderen Server aus anfragen, ob er dir schreiben darf. Fragst du selbst jemanden, gehen deine Adresse, dein angezeigter Name, der Fingerabdruck deiner Schlüssel und dein Zustellschlüssel mit, aber keine Nachricht. Das Paket ist für die andere Person verschlossen und immer gleich groß. Dein Server sieht, wen du fragst. Der andere Server sieht, für wen die Anfrage ist und von welchem Server sie kommt, aber nicht, von wem. Er bekommt dazu ein Kennzeichen, das nur für dich und diese eine Person gilt. Daran erkennt er, wenn du dieselbe Person noch einmal fragst. Ob es eine Person gibt, ob sie Anfragen abgeschaltet hat oder dich blockiert, sagt er nicht. Eine Ausnahme bleibt: Wer einen Namen regelmäßig abfragt, sieht an der geänderten Antwort, wann sich jemand mit diesem Namen anmeldet oder einen neuen Anfrageschlüssel bekommt. Den Schlüssel zum Verschließen liefern die Server. Ein Server, der ihn heimlich austauscht, könnte lesen, was in einer Anfrage steht. In Gespräche käme er damit nicht. Lass dir für eine Person, bei der es darauf ankommt, den Kontakt-Code geben.

**Einladungslink für Gruppen:** Im Link stehen der Name der Gruppe, dein Benutzername, dein Server, der Fingerabdruck deiner Geräte und ein Schlüssel nur für diesen Link. Wer um Aufnahme bittet, schickt dir verschlossen Namen, Adresse und Fingerabdruck. Die Server sehen, dass jemand eine Bitte schickt und an wen, aber nicht, um welche Gruppe es geht. Den Teil des Links hinter „#“ schickt der Browser nicht mit. Das Skript auf der Seite kommt aber vom Server und könnte ihn lesen.

**Fediverse** (seit 1.0.58, in Erprobung, nur wenn der Betreiber deines Servers die Brücke eingeschaltet hat und du sie in deiner App einschaltest, ab Werk ist beides aus): Du kannst dann mit einzelnen Personen im Fediverse schreiben, zum Beispiel auf Mastodon. **Diese Nachrichten sind nicht Ende-zu-Ende-verschlüsselt, dein Server und der andere können sie lesen.** Das steht vor dem Einschalten und in jedem dieser Gespräche.

- Dein Server und der andere Server können diese Nachrichten lesen. Dein Server speichert ihren Text nicht: Empfangenes verschließt er sofort für deine Geräte, Gesendetes wartet höchstens eine Stunde im Arbeitsspeicher. Was der andere Server speichert, wissen wir nicht. „Zugestellt“ heißt hier nur, dass er die Nachricht angenommen hat. Er kann sie danach noch verwerfen.
- Dein öffentlicher Name und deine Adresse sind für jeden abrufbar, solange es eingeschaltet ist. Ein Bild oder Beiträge gibt es dort nicht. Deine IP-Adresse erfährt der andere Server nicht.
- Damit dein Server dich abmelden kann, wenn du dein Profil endgültig löschst, merkt er sich die Eingänge, mit denen du zu tun hattest. Hat der andere Server keinen gemeinsamen Eingang, gehört dieser zu einer einzelnen Person. Die Eingänge liegen verschlüsselt in der Datenbank, der Schlüssel in einer eigenen Datei. Die Datenbank allein verrät also nicht, mit wem du schreibst. Dein Server könnte es aber herausfinden.
- Wen du im Fediverse blockierst, steht lesbar in der Datenbank deines Servers, damit er dessen Nachrichten abweisen kann.
- Bilder und Links von dort lädt LiChat nicht. Tippst du darauf, öffnet dein Browser sie, und der andere Server erfährt deine IP-Adresse. Bei Bildern fragt LiChat vorher.
- Schaltest du es aus, bist du dort nicht mehr zu finden, und es kommt nichts mehr an. Dein Server behält deinen öffentlichen Namen, deinen Schlüssel und die verschlüsselten Eingänge, damit deine Kontakte dich nach dem Einschalten wieder erreichen.
- Willst du das nicht, lösch dein Profil endgültig. Dann bittet dein Server die anderen, es zu löschen. Auf manchen Servern erreichst du unter deiner Adresse danach niemanden mehr. Was andere Server schon haben, lässt sich nicht sicher zurückholen.
- Deine Gespräche in LiChat bleiben Ende-zu-Ende-verschlüsselt und getrennt davon. Nichts lässt sich von einem Netz ins andere weiterleiten.

**Verschwindende Nachrichten** (ab Werk aus, ab 1.0.71): Du stellst für ein Gespräch ein, nach welcher Zeit neue Nachrichten verschwinden.

- Die Einstellung und die Zeit jeder Nachricht reisen Ende-zu-Ende-verschlüsselt mit. Der Server erfährt nicht, dass eine Nachricht verschwinden soll.
- Gelöscht wird auf jedem Gerät von LiChat selbst: Text, Anhang und was in Antworten daraus zitiert wurde. Bei dir läuft die Zeit ab dem Senden, bei den anderen ab dem Lesen.
- In eine Sicherung kommen solche Nachrichten nicht.
- Eine Garantie ist das nicht. Ein älteres oder verändertes LiChat behält die Nachricht, und jeder kann sie vorher abfotografieren oder kopieren. Bei wem noch ein älteres LiChat läuft, zeigt dir die Einstellung, soweit LiChat es weiß.

**Status für 24 Stunden** (ab 1.0.55): Stellst du einen Status ein, liegt er verschlüsselt auf deinem Server. Den Schlüssel bekommt jede Person, die du ausgewählt hast, einzeln in eurem Gespräch. Keine erfährt von LiChat, wer ihn sonst sehen darf.

- Der Server sieht, dass du einen Status einstellst, wann und ungefähr wie groß er ist, aber nicht, was darin steht oder ob es Text, Foto oder Clip ist. Weil gleich danach Pakete an die Geräte der Ausgewählten gehen, kann er auch erraten, wer ihn sehen darf.
- Wer den Status öffnet, holt ihn beim Server ab. In diesem Moment sieht der Server, wer das ist. Er speichert es nicht.
- Nach 24 Stunden gibt der Server die Datei nicht mehr heraus und löscht sie beim nächsten Aufräumen. Löschst du früher, ist sie auf dem Server sofort weg, bei den anderen, sobald ihr LiChat sich wieder meldet. Ein nicht abgeholter Schlüssel kann bis zu 30 Tage im Postfach liegen, öffnet dann aber nichts mehr. In Sicherungskopien des Betreibers kann die verschlüsselte Datei länger stehen.
- „Gesehen“ erfährst nur du, und nur wenn ihr beide Lesebestätigungen eingeschaltet habt.
- Blockierst du jemanden, verschwindet dein Status dort. Mit einer veränderten App könnte die Person ihn bis zum Ablauf trotzdem behalten oder abrufen. Bildschirmfotos kann LiChat nicht verhindern.
- Schaltest du Status aus, lädt LiChat keinen mehr und löscht die gespeicherten. Schlüssel von anderen kommen weiter an, weil sie von deiner Einstellung nichts erfahren. LiChat wirft sie weg.

Zwei Grenzen gibt es bei der Geräteliste: Hat jemand noch eine ältere Fassung, gibt es für diese Person keine Liste, und LiChat arbeitet wie bisher. Und beim allerersten Kontakt kann LiChat eine Liste noch mit nichts vergleichen. Sicher bist du, wenn du den Kontakt-Code der Person selbst scannst.

**Was der Server speichert und wann er es löscht:**

| Was | wie lange |
|---|---|
| Nachrichten | bis dein Gerät sie abgeholt hat, sonst höchstens 30 Tage |
| Anhänge (verschlüsselt), dazu die Kennung des Geräts, das sie hochgeladen hat, Größe und Zeit | 30 Tage |
| Angefangene große Anhänge (seit 1.0.67, verschlüsselt), dieselben Angaben | bis sie fertig sind, sonst 2 Tage, nachdem das letzte Stück kam |
| Status (verschlüsselt), dazu dieselben Angaben und die Ablaufzeit | 24 Stunden oder bis du ihn löschst; danach höchstens eine weitere Stunde bis zum Aufräumen, solange der Server benutzt wird |
| Einmal-Bilder | bis alle sie geöffnet haben, sonst 14 Tage |
| Einladungen | 7 Tage (aus der App), 14 Tage (am Server erzeugt), 1 Tag (für den Betreiber), 10 Minuten (per Ton). Nicht genutzte bleiben danach noch 30 Tage gespeichert, damit der Server „abgelaufen“ sagen kann |
| Welche Accounts Betreiber sind. Alle Accounts auf diesem Server können das abfragen, damit sie wissen, wer einladen darf | bis es am Server geändert wird |
| Wer sich mit einer Einladung per Ton angemeldet hat | 1 Stunde, nur für den Einladenden abrufbar |
| Reihenfolge der Änderungen je Gruppe: eine Kennung ohne Namen, eine laufende Nummer, die verschlüsselte Änderung | 30 Tage, die letzte Nummer ohne Inhalt bis zu 1 Jahr |
| Geräteliste mit allen früheren Einträgen | solange der Account besteht |
| Pakete für andere Server, die gerade nicht erreichbar sind, samt dem Zustellschlüssel der Empfänger | bis sie zugestellt sind, sonst höchstens 30 Tage |
| Kennungen schon angekommener Pakete von anderen Servern, damit keines doppelt ankommt | 31 Tage |
| Prüfsumme deines Zustellschlüssels | solange der Account besteht, die eines ersetzten 7 Tage |
| Adresse und öffentlicher Schlüssel anderer Server | auf Dauer |
| Anfragen an dich (verschlossen) | bis du antwortest, sonst höchstens 30 Tage; dass schon gefragt wurde, bis zu 30 Tage |
| Bitten um Aufnahme in deine Gruppen (verschlossen), und ob du gerade einen Einladungslink hast | bis du antwortest oder den Link zurückziehst, sonst höchstens 30 Tage; dass schon gebeten wurde, bis zu 30 Tage |
| dein öffentlicher Schlüssel für Anfragen, ob du welche willst und von welchen Servern nicht | solange der Account besteht |
| Fediverse, wenn du es eingeschaltet hast: dein öffentlicher Name, dein Schlüssel zum Unterschreiben, wen du blockierst | auch ausgeschaltet, bis du dein Profil endgültig löschst, der Schlüssel höchstens einen Tag länger, die Blockierten bis du sie zulässt. Hat dein Account kein Gerät mehr, löscht der Server das Profil nach 30 Tagen |
| Fediverse: Prüfsummen empfangener und Kennungen gesendeter Nachrichten | 31 Tage oder bis du dein Profil endgültig löschst |
| Fediverse: die Eingänge anderer Server für die Abmeldung (verschlüsselt) | auch ausgeschaltet, bis du dein Profil endgültig löschst, danach höchstens ein Tag |
| Fediverse: dass es das gelöschte Profil gab, eine Zufallskennung | 1 Jahr |
| Kontakt-PIN, Kopplungscode | 10 Minuten |
| Anmeldeschlüssel der Geräte | nur als Prüfsumme |

„Solange der Account besteht“ heißt: bis du es löschst (Einstellungen → „Account löschen …“, ab 1.0.75). Dann löscht der Server alles aus dieser Liste, was zu deinem Account gehört, auch was für deine Geräte noch bereitliegt. Übrig bleibt eine Prüfsumme deines Benutzernamens, damit ihn niemand neu bekommt und für dich gehalten wird. Wer die Datenbank hat und einen Namen vermutet, kann damit prüfen, ob es ihn gab. Nachrichten, die du schon verschickt hast und die noch auf andere warten, werden ihnen zugestellt. Andere Server erfahren von der Löschung nur, dass du die gemeinsamen Gespräche verlassen hast. In Sicherungen, die der Betreiber vorher gemacht hat, steht dein Account weiter.

**Eigener Mastodon-Account** (seit 1.0.64, nur wenn du dich damit anmeldest): LiChat zeigt dann deine privaten Nachrichten von Mastodon und schickt welche in deinem Namen. **Auch sie sind nicht Ende-zu-Ende-verschlüsselt, dein Mastodon-Server und der andere können sie lesen.** Dein LiChat-Server ist daran nicht beteiligt.

- Anmelden kannst du dich nur im Browser bei deinem Anbieter. LiChat bekommt kein Passwort, sondern einen Zugriff, den du jederzeit zurücknehmen kannst. Er liegt verschlüsselt auf deinem Gerät.
- Der Zugriff reicht weiter, als LiChat braucht: Mastodon kennt kein Recht nur für private Nachrichten. LiChat dürfte alle deine Beiträge und Mitteilungen lesen, in deinem Namen schreiben, Bilder hochladen und Accounts blockieren. Es nutzt das nur für private Nachrichten. Das steht vor dem Anmelden da.
- LiChat verschickt nur Nachrichten, die Mastodon als privat behandelt. Nimmt dein Server eine nicht als privat an, löscht LiChat sie sofort und sagt es dir.
- Bilder lädt LiChat nur unter der Adresse, die dein eigener Anbieter dafür nennt, nie vom Server der anderen Person. Als heikel gekennzeichnete lädt es erst, wenn du sie antippst. Eigene Fotos gehen ohne Ort, Kamera und Uhrzeit hinaus.
- Nachrichten und Bilder liegen verschlüsselt auf deinem Gerät. Beim Abmelden löscht LiChat sie dort.

## Bibliotheken

- **Android:** AndroidX (Core, Activity, Lifecycle, Compose, ExifInterface, CameraX, ab 1.0.55 Media3 zum Verkleinern der Clips für den Status), Lottie (bewegte Sticker), WebRTC (ab 1.0.67 für Anrufe, ohne Google-Dienste), ZXing (nur die QR-Code-Berechnung, ohne Google-Dienste), JNA.
- **Verschlüsselung (Rust-Kern):** OpenMLS mit RustCrypto, AES-GCM (ab 1.0.56 für große Dateien stückweise mit den RustCrypto-Bausteinen aes, ctr und ghash; ab 1.0.68 hmac und sha2 für den Schlüssel der Sicherung).
- **Koppeln und Nachrichten per Ton (Rust-Kern):** ggwave mit Reed-Solomon von Mike Lubinets (beide MIT).
- **Ubuntu:** GTK 4, libadwaita, GStreamer (Sprachaufnahme, Koppeln per Ton, Anrufe mit libnice), libsecret (Schlüsselbund), Python cryptography.
- **Server:** die Python-Standardbibliothek, im Docker-Abbild zusätzlich gunicorn und für die Verbindung zu anderen Servern Python cryptography.
- Keine Werbe-, Analyse- oder Absturz-Bibliotheken.

## Unser Wertekompass

| Grundsatz | Stand in 1.5 |
|---|---|
| Privatsphäre zuerst | Ende-zu-Ende-verschlüsselt, keine Telefonnummer, Zusatzdaten aus Fotos und Videos entfernt, Server löscht Nachrichten nach dem Abholen. ✔ |
| Kontrolle beim Menschen | eigener Server möglich, Lesebestätigungen und Tipp-Anzeige ab Werk aus, Mitteilungsvorschau ab Werk aus, App-Sperre wählbar. ✔ |
| Netz nur, wenn nötig | Nachrichten laufen nur über deinen eigenen Server, Update-Suche abschaltbar, Link-Vorschauen und Mastodon nur, wenn du sie einschaltest. ✔ |
| Keine KI | LiChat enthält keine KI. ✔ |
| Kostenlos für immer | keine Käufe, keine Abos, keine Werbung. Quelltext unter GPL-3.0. ✔ |

## Was wir noch verbessern wollen

- Die Anmeldung am Server nutzt einen geheimen Geräteschlüssel (Bearer-Token über HTTPS). Geplant ist, dass jedes Gerät seine Anfragen zusätzlich selbst signiert.
- Der Server kann sehen, welche Pakete zum selben Gespräch gehören (die MLS-Gruppenkennung ist ein zufälliger Wert, aber sie wiederholt sich).
- Neue Gruppenmitglieder und neue Geräte sehen ältere Nachrichten nicht (außer der einmaligen Übertragung beim Koppeln). Das ist so gewollt, kann aber überraschen.

Fragen oder Fehler? Trag sie auf GitHub in die [Fehlerliste](https://github.com/veritasX1/LiChat/issues) ein. Eine Sicherheitslücke [melde bitte vertraulich](https://github.com/veritasX1/LiChat/security/advisories/new).
