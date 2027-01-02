# LiChat – Neuigkeiten je Fassung

Hier steht zu jeder veröffentlichten Fassung, was neu war und was behoben wurde, das Neueste zuerst. Es sind die Texte, die auch bei der Fassung selbst auf [GitHub](https://github.com/veritasX1/LiChat/releases) stehen. Fassungsnummern, die fehlen, haben wir nur intern gebaut.

## 1.5 – Januar 2027

**Sicherheit**
- Verbindest du zwei Geräte, vergleichst du auf beiden eine Zahl und bestätigst sie auf beiden. Erst dann gleichen sie deine Nachrichten ab. Beide Geräte brauchen dafür LiChat 1.5.
- Stellst du LiChat aus einer Sicherung wieder her, fragt es zuerst, welche der angemeldeten Geräte deine sind. Bis du geantwortet hast, kannst du lesen, aber nichts senden.

**Vor dem Update**
- Mach eine Sicherung. Unter Android: Einstellungen › Sicherung, unter Ubuntu: Menü › Sicherung.
- Hast du gerade erst ein Gerät verbunden, lass beide Geräte vorher einmal online sein, bis der Verlauf da ist.
- Betreibst du einen eigenen Server? Er kann auf 1.4 bleiben. Am Server hat sich in 1.5 nichts geändert.

**Neu**
- Android: „Notiz an mich“ kann jetzt alles, was andere Gespräche auch können. Du kannst zum Beispiel antworten, Umfragen anlegen und dich später an eine Notiz erinnern lassen.
- Android: Nachrichteneffekte wie Konfetti gehen auch mit Fotos und Stickern.
- Android: Halte einen Sticker gedrückt, den du bekommen hast, um ihn zu deinen zu legen.
- Android: Sendest du einen Sticker mit Effekt, siehst du vorher, wie er aussieht. „Wackelpudding“ zittert schneller.
- Android: Hast du eine ganze Nachricht mit einem Einladungslink kopiert, findet LiChat den Link darin.

**Behoben**
- Android: Selfies stehen nicht mehr auf dem Kopf, und Fotos liegen in der Vorschau nicht mehr quer.
- Bricht die Verbindung ab, während du ein Gespräch anlegst, kommt die Einladung trotzdem an. Bisher konnten die anderen deine Nachrichten in diesem Gespräch dann nicht lesen.
- Android: Ist der Speicher voll, geht beim Senden kein Text und keine Aufnahme mehr verloren.
- Android: Bearbeitest du eine ältere Nachricht, bleibt der Text erhalten, den du gerade angefangen hattest.
- Android: Geht LiChat während einer Sprachaufnahme in den Hintergrund oder kommt ein Anruf, endet die Aufnahme und wartet im Gespräch.
- Ubuntu: Schließt du das Fenster während einer Sprachaufnahme, endet sie.
- Viele Sätze in der App und in der Hilfe sind kürzer und klarer.

**Gut zu wissen**
- Hast du mit 1.4 ein Gespräch angelegt, in dem die anderen nichts von dir bekommen, leg es neu an. LiChat kann solche Gespräche nicht sicher erkennen.

## 1.4 – Januar 2027

Die Fassungen 1.2 und 1.3 sind nicht erschienen. Was darin neu war, steht hier mit.

**Sicherheit**
- LiChat 1.4 schließt eine Sicherheitslücke bei gekoppelten Geräten, also deinen anderen Handys und Rechnern mit LiChat. Bitte aktualisiere sie alle bald. Sieh danach in den Einstellungen unter „Geräte“ nach. Steht dort eines, das du nicht kennst oder schon abgemeldet hattest, melde es ab. Die anderen lässt du stehen. Nach dem Aktualisieren wird in seltenen Fällen ein Gruppenlink ungültig, oder du musst eine Kontaktanfrage noch einmal stellen.

**Vor dem Update**
- Mach eine Sicherung. Unter Android: Einstellungen › Sicherung, unter Ubuntu: Menü › Sicherung.
- Sieh in „Zuletzt gelöscht“ nach. Was dort länger als 30 Tage liegt, löscht LiChat beim ersten Start nach dem Update endgültig. Möchtest du etwas behalten, stell es vorher wieder her.

**Neu**
- In „Notiz an mich“ schreibst du dir selbst auf, was du behalten willst, auch mit Fotos und Dateien. Die Notizen stehen auf allen deinen Geräten und sind Ende-zu-Ende-verschlüsselt.
- Tippe in den Infos einer Gruppe auf eine Person, um ihr allein zu schreiben.
- Ein Knopf bringt dich im Gespräch zur ersten ungelesenen Nachricht. Gespräche lassen sich als ungelesen markieren.
- Die Einstellungen sind neu geordnet und haben eine Suche. Unter Ubuntu gibt es dafür ein eigenes Fenster, es öffnet sich mit Strg+Komma.
- Weiterleiten geht jetzt in zwei Schritten: erst auswählen, dann „Senden“. Videos und Dateien warten wie Fotos im Eingabefeld, bis du sie abschickst.
- Tonaufnahmen in MP3, Ogg, Opus, WAV und FLAC behalten beim Senden ihr Format. Zusatzangaben wie Titel oder Aufnahmegerät entfernt LiChat.
- Ist ein Text zu lang für eine Nachricht, bietet LiChat an, ihn als Datei zu senden. Lange Nachrichten zeigen erst den Anfang.
- Unter „Lizenzen“ steht, welche Software von anderen in LiChat steckt, mit dem ganzen Lizenztext.

**Behoben**
- „Zuletzt gelöscht“ leert sich jetzt wirklich nach 30 Tagen. Auch die gespeicherten Fotos und Dateien werden dann vom Gerät gelöscht.
- Android: War die Suche nach Updates ausgeschaltet, arbeitete LiChat ständig im Hintergrund und verbrauchte viel Akku.
- Gruppenname, Gruppenbild, Anheften und Stimmen in Umfragen kommen auch nach einer Unterbrechung bei den anderen an.
- Kommt eine Reaktion vor der Nachricht an, zu der sie gehört, geht sie nicht mehr verloren.
- Ein neues Gerät bekommt den Verlauf auch dann, wenn die Übertragung beim ersten Mal scheitert.
- „Privat antworten“ legt beim anderen kein leeres Gespräch mehr an.
- In den Fehlermeldungen steht jetzt, ob dein Gerät abgemeldet ist, der Server gestört ist oder eine Datei sich nicht lesen lässt.
- Kleine graue und rote Texte sind im hellen Aussehen besser zu lesen.
- Ubuntu: War der Rechner während eines Videoanrufs kurz überlastet, blieb der Ton danach lückenhaft.
- Ubuntu: Mit der Tabulatortaste kommst du wieder aus der Gesprächsliste heraus.

**Gut zu wissen**
- Widerrufst du eine Nachricht, die du über dein Mastodon-Konto geschickt hast, löscht LiChat sie dort sofort und ohne Nachfrage.

## 1.1 – 30. Dezember 2026

**Neu**
- Text-Status gestalten: direkt auf der Fläche schreiben, mit Schrift, Farbe, Hintergrund, Emoji und Stift.
- Fotos markieren (Android): übersichtlichere Werkzeuge, freie Farbwahl und Strichdicke.
- Updates zeigen, ob sie groß, eine neue Funktion oder eine Korrektur sind. Wer möchte, bekommt Vorschau-Versionen.

**Behoben**
- War ein Postfach lange voll, kommen die wartenden Nachrichten jetzt auch nach vielen Änderungen der Gruppe lesbar an, ebenso ein Widerruf.
- Was du nach einer langen Pause schreibst, können die anderen jetzt lesen.
- Schreibst du mehrere Nachrichten hintereinander und beendest LiChat gleich danach, bleiben sie erhalten. Das gilt für Texte, Fotos, Sprachnachrichten und Sticker, noch nicht für Videos, Dateien und die erste Nachricht eines neuen Gesprächs.
- Widerrufst oder bearbeitest du eine Nachricht ohne Verbindung oder reagierst darauf, holt LiChat das jetzt nach. Bisher sah es bei dir erledigt aus, und die anderen erfuhren nichts davon.
- „Wartet“ verschwindet, sobald nichts mehr wartet.
- Die Haken alter Nachrichten bleiben, wenn jemand neu in die Gruppe kommt.
- Viele Fehlermeldungen nennen jetzt den Grund und was du tun kannst. Viele Knöpfe sind leichter zu treffen.
- Ubuntu: Das Löschen des Kontos konnte in seltenen Fällen hängen bleiben. Alle Knöpfe dazu sind jetzt auch in niedrigen Fenstern erreichbar.

**Gut zu wissen**
- Aktualisiert bitte alle Geräte. Hat sich eine Gruppe während einer langen Pause oft geändert und hat jemand dort noch eine ältere Version, können der zurückkehrenden Person Nachrichten fehlen. Schreibt sie sofort selbst, können es deutlich mehr sein als bisher. Beim Absender steht trotzdem „Gesendet“.
- War LiChat nur kurz ohne Verbindung und hat sich die Gruppe in dieser Zeit oft geändert, kann beim sofortigen Schreiben noch etwas fehlen.
- Nach einer langen Pause braucht deine erste Nachricht in einer Gruppe etwas länger, bei vielen Änderungen einige Sekunden.
- Nach einem vollen Postfach kann in seltenen Fällen eine ältere Nachricht unlesbar bleiben.
- Was schon vor dem Update auf ein volles Postfach gewartet hat, kann unlesbar bleiben.
- Kommt eine Reaktion vor der Nachricht an, zu der sie gehört, geht sie verloren.
- Widerrufe, Bearbeitungen und Reaktionen, die vor dem Update ohne Verbindung verloren gingen, werden nicht nachgeholt.
- Änderst du ohne Verbindung den Gruppennamen oder das Gruppenbild oder heftest du eine Nachricht an, erfahren die anderen davon noch nichts. Wiederhole es, sobald die Verbindung wieder da ist.
- Ist die Verbindung gestört, kann es nach ihrer Rückkehr bis zu 15 Minuten dauern, bis ein Widerruf bei den anderen ankommt. LiChat zeigt an, solange er noch nicht dort ist.
- In Gesprächen über zwei Server können nach einem vollen Postfach weiterhin Nachrichten fehlen.
- Kam jemand schon vor dem Update in eine Gruppe, stehen ältere Nachrichten dort weiter auf „Gesendet“.

**Für Betreiber:** Am Server ändert sich nichts, er bleibt bei 1.0.75.

## 1.0.75 – 30. Dezember 2026

**Behebt einen Absturz auf Android. Und du kannst dein Konto jetzt selbst löschen, Fotos beschreiben und ein neues Gespräch mit einem Foto anfangen.**

**Behoben (Android)**

- LiChat stürzt nicht mehr ab, wenn du in einem Gespräch mit Anrufen scrollst.
- Nach „Fertig“ beim Markieren startet nicht mehr aus Versehen ein Anruf.
- „Einmal-Ansicht“ und „Verpixeln“ bleiben eingeschaltet, wenn du das Foto danach noch markierst.

**Konto löschen (Android und Ubuntu)**

- Einstellungen, ganz unten „Konto löschen …“: LiChat verlässt alle Gespräche, der Server löscht dein Konto, und auf diesem Gerät wird alles gelöscht.
- Zurückholen lässt es sich nicht, auch nicht mit einer Sicherung. Deinen Benutzernamen bekommt niemand neu.
- Was du anderen geschickt hast, bleibt bei ihnen. Auf deinen weiteren Geräten bleibt der Verlauf, bis du LiChat dort entfernst.
- Der Server muss dafür auf 1.0.75 sein.

**Fotos (Android und Ubuntu)**

- Du kannst in Worten sagen, was auf einem Foto ist. Das Vorleseprogramm der anderen liest es vor.
- Ein Foto oder eine Datei kann die erste Nachricht sein: „Neue Nachricht“, Person eintragen, „+“.

**Verständlicher (Android und Ubuntu)**

- Wartet ein Gespräch auf eine Entscheidung von dir, meldet LiChat das und zeigt es in der Liste.
- Vor „Trotzdem senden“ fragt LiChat noch einmal nach und nennt das Gespräch.
- Bei mehreren nicht bestätigten Geräten nennt LiChat jetzt alle, bevor du entscheidest.
- Es heißt jetzt überall „Gespräch“.

**Außerdem**

- Ist ein Postfach voll, warten Nachrichten auf deinem Gerät und gehen später in der richtigen Reihenfolge hinaus. Werden es zu viele, steht „Nicht gesendet“ darunter. LiChat holt auch diese nach. Ausnahme: Ändert sich die Gruppe in dieser Zeit fünfmal oder öfter, zum Beispiel durch neue Personen oder Geräte, können bei dieser Person die ältesten Nachrichten fehlen. Bei dir steht trotzdem „Gesendet“. Das beheben wir in 1.1.
- Android: Bevor Markierungen auf einem Foto verloren gehen, fragt LiChat nach.
- Android: Senden, Mikrofon und „+“ sind leichter zu treffen. Fehlermeldungen werden vorgelesen.
- Android: Im Benutzernamen lassen sich bei der Anmeldung Punkt, Bindestrich und Unterstrich tippen.
- Android: Bei einem ungültigen Kontakt-Link sagt LiChat, dass es ihn nicht kennt.

**Für Betreiber:** Bitte aktualisiert auch den Server auf 1.0.75, die Reihenfolge ist egal. Spielst du eine Sicherung zurück, bleiben gelöschte Konten gelöscht. Gehst du mit dem Server auf 1.0.74 zurück, kann ein gelöschter Benutzername dort neu vergeben werden.

## 1.0.74 – 29. Dezember 2026

**LiChat sagt dir jetzt, was andere sehen, und behebt mehrere Sicherheitslücken.**

**Was andere sehen (Android und Ubuntu)**

- Neue Seite „Was andere sehen“ in den Einstellungen: Manches lässt sich nicht verbergen. Dort steht es, und du schaltest jede Funktion einzeln ein.
- Vor dem ersten Benutzen sagt LiChat, was andere dabei erfahren.
- Bei der Anmeldung erfährt der Server deinen Vor- und Nachnamen nicht mehr.
- Weitergeleitete Fotos und Videos werden vorher bereinigt.

**Zuverlässiger (Android und Ubuntu)**

- Bestätigungen und Nachrichten überstehen Verbindungsabbrüche und einen plötzlichen Abbruch besser.
- Führt der Server eines deiner Geräte nicht mehr auf, fragt LiChat, ob es bleiben soll.
- Die Sicherung sagt, welche Fotos und Dateien fehlen.
- Die Zeilen von Anrufen verschwinden mit der Zeit, die im Gespräch eingestellt ist.
- Hoher Kontrast des Geräts gilt auch in LiChat.

**Android**

- Vor einem Sicherungscode und dem Koppeln fragt LiChat nach der Displaysperre.
- Sehr große Fotos beenden LiChat nicht mehr.
- Titelzeilen bleiben bei großer Schrift lesbar.

**Sicherheit**

1.0.74 behebt Sicherheitslücken im Server und in den Apps. Uns ist kein Fall bekannt, in dem sie ausgenutzt wurden. Einzelheiten stehen in den [Sicherheitshinweisen](https://github.com/veritasX1/LiChat/blob/main/docs/SICHERHEITSHINWEISE.md), sobald alle Zeit zum Aktualisieren hatten.

Wie wir prüfen, steht neu im [Prüfbericht](https://github.com/veritasX1/LiChat/blob/main/docs/PRUEFBERICHT.md).

Wir empfehlen allen, auf 1.0.74 zu aktualisieren.

**Für Betreiber:** Bitte aktualisiere auch den Server. Die Reihenfolge ist egal.

## 1.0.73 – 29. Dezember 2026

**Fotos und Videos verraten weniger, und Nachrichten gehen beim Speichern nicht mehr verloren.**

**Fotos, Videos und Tondateien (Android und Ubuntu)**

- Der Dateiname geht nicht mehr mit, denn er enthält oft Datum und Uhrzeit. Bei den anderen heißen sie „Foto.jpg“, „Video.mp4“ oder „Aufnahme.m4a“. Dokumente behalten ihren Namen.
- Manche Kameras schreiben Angaben zwischen die einzelnen Bilder eines Videos. Auch die entfernt LiChat jetzt.
- Kann LiChat Ort, Kamera und Uhrzeit einmal nicht sicher entfernen, fragt es dich vorher: „Trotzdem senden?“

**Zuverlässiger (Android und Ubuntu)**

- Endet LiChat mitten im Speichern, bleiben alle Nachrichten erhalten.
- Ist ein anderer Server gerade nicht erreichbar, warten Nachrichten auf deinem Gerät, statt verloren zu gehen.
- Mitteilungen kommen früher, auch wenn ein anderer Server langsam antwortet.
- Lässt sich dein Konto beim Start nicht öffnen, sagt LiChat das und versucht es noch einmal.

**Außerdem**

- Android: Ein Anruf klingelt nicht weiter, wenn LiChat dabei beendet wurde.
- Android: Fotos, die nicht weitergegeben werden sollen, lassen sich auch nicht mehr in „Fotos“ sichern.

Wir empfehlen allen, auf 1.0.73 zu aktualisieren.

**Für Betreiber:** Den Server musst du dafür nicht aktualisieren.

## 1.0.72 – 29. Dezember 2026

**Zwei Korrekturen für Ubuntu**

- **Behoben:** Wurde eine geöffnete Datei gelöscht, konnte sich danach ein neues LiChat-Fenster unvollständig aufbauen.
- „Geplant: … – jetzt senden“ steht klein und grau unter der Nachricht.

Diese Fassung gibt es nur für Ubuntu. Für Android bleibt [1.0.71](https://github.com/veritasX1/LiChat/releases/tag/v1.0.71) aktuell, auch am Server ändert sich nichts.

## 1.0.71 – 29. Dezember 2026

**Nachrichten können jetzt von selbst verschwinden, und den Status nimmst du direkt in LiChat auf.**

**Verschwindende Nachrichten (Android und Ubuntu)**

- Öffne im Gespräch die Informationen und dann „Verschwindende Nachrichten“. Du wählst eine Stunde, einen Tag, eine Woche oder vier Wochen. Ab Werk ist es aus.
- Das gilt für alle im Gespräch und nur für neue Nachrichten. Die Zeit läuft bei dir ab dem Senden, bei den anderen ab dem Lesen.
- Alle brauchen 1.0.71. Wer ein älteres LiChat hat, behält die Nachrichten. LiChat zeigt dir, bei wem das so sein kann.
- Niemand kann verhindern, dass jemand eine Nachricht vorher abfotografiert oder kopiert.

**Status (Android und Ubuntu)**

- Fotos und Videos bis 30 Sekunden nimmst du direkt mit der Kamera auf.
- Auf Fotos und Videos schreibst du Texte in sechs Schriften, auf Wunsch mit einer Fläche dahinter. Dieselben Schriften gibt es auch beim Bearbeiten von Fotos.

**Außerdem**

- Wird eine Nachricht gelöscht, zurückgerufen oder verschwindet sie, löscht LiChat auch seine Kopie der Datei, die du daraus in einer anderen App geöffnet hast. Was die andere App selbst gespeichert hat, bleibt.
- Android: Solange es noch klingelt, steht in der Liste nicht mehr „Verpasster Anruf“.
- Ubuntu: Videos warten wie Fotos im Eingabefeld, bis du sie abschickst.
- Ubuntu: „Speicher …“ zeigt, wie viel Platz LiChat belegt.
- Ubuntu: Angesehene und bearbeitete Fotos geben ihren Arbeitsspeicher wieder frei.

**Für Betreiber:** Den Server musst du dafür nicht aktualisieren.

## 1.0.70 – 29. Dezember 2026

**LiChat braucht unter Ubuntu nach dem Öffnen des Nachrichtenmenüs nicht mehr immer mehr Arbeitsspeicher.**

Diese Fassung gibt es nur für Ubuntu. Für Android bleibt [1.0.69](https://github.com/veritasX1/LiChat/releases/tag/v1.0.69) aktuell, auch am Server ändert sich nichts.

## 1.0.69 – 29. Dezember 2026

**Jetzt siehst du dich beim Anrufen, und auf Fotos lässt sich alles nachträglich ändern.**

**Videoanrufe (Android und Ubuntu)**

- Tippe im Gespräch mit einer Person oben auf das Kamerasymbol. Bild und Ton sind Ende-zu-Ende-verschlüsselt, aufgenommen wird nichts.
- Du kannst die Kamera im Anruf jederzeit ein- und ausschalten und am Handy zwischen vorderer und hinterer Kamera wechseln.
- Beide brauchen 1.0.69. Mit 1.0.67 und 1.0.68 wird daraus ein Sprachanruf.

**Fotos bearbeiten (Android und Ubuntu)**

- Texte, Formen, Striche und Sticker kannst du wieder auswählen, verschieben, größer machen, drehen, ändern und löschen.
- Auf Android gibt es jetzt dieselben Werkzeuge wie unter Ubuntu, zum Beispiel Lineal, Lupe, Sprechblase und Unterschrift.

**Profilbild (Android und Ubuntu)**

- Profil-, Gruppen- und Kontaktbild verschiebst und vergrößerst du unter einem Kreis, bevor du sie übernimmst.

**Außerdem**

- Töne anhören, ohne sie gleich einzustellen.
- Öffnest du einen Gruppen- oder Kontakt-Link, bevor du ein Konto hast, wartet er, bis du angemeldet bist.
- Ungelesene Nachrichten werden auch in neuen Gesprächen richtig gezählt.
- Ubuntu: mehr Tastenkürzel, zum Beispiel Strg+T und 1 bis 6 für eine Reaktion. Was du am Handy schon gelesen hast, wird am Rechner nicht mehr gemeldet.

**Für Betreiber:** Der Server 1.0.69 ist nicht nötig, 1.0.68 genügt. Neu ist dort nur ein Hinweis auf der Seite für Gruppenlinks. Läuft ein Videoanruf über eure Weiterleitung, braucht er deutlich mehr Leitung als ein Sprachanruf.

## 1.0.68 – 28. Dezember 2026

**Jetzt kannst du deine Gespräche sichern, Gruppen verwalten und per Link in eine Gruppe einladen.**

**Sicherung (Android und Ubuntu)**

- In den Einstellungen unter „Sicherung“ (unter Ubuntu im Menü) wählst du einen Ordner. LiChat legt dort jeden Tag eine verschlüsselte Datei ab. Ab Werk ist das aus.
- Beim Einschalten zeigt LiChat einmal einen Code mit 30 Ziffern. Schreib ihn auf: Ohne ihn lässt sich die Sicherung nicht öffnen, auch nicht von uns.
- Auf einem neuen Gerät spielst du Verlauf, Fotos und Einstellungen damit zurück. Rundrufe sind nicht dabei.

**Gruppen (Android und Ubuntu)**

- Verwalter: In den Infos der Gruppe auf „Verwalter einsetzen …“. Danach entfernen nur noch Verwalter Personen, und sie legen fest, wer hinzufügen und wer Name und Bild ändern darf. Alle in der Gruppe brauchen dafür 1.0.68. Ohne Verwalter bleibt alles wie bisher.
- Einladungslink: Wer den Link öffnet oder den QR-Code scannt, bittet um Aufnahme. Du entscheidest bei jeder Person. Das geht erst, wenn euer Server auf 1.0.68 ist.

**Archiv und Töne (Android und Ubuntu)**

- Lege Gespräche ins Archiv, die du gerade nicht brauchst.
- Wähle unter 24 neuen Tönen, auch für jedes Gespräch einen eigenen.

**Sicherheit (Android und Ubuntu)**

- Blockierte Personen findest du jetzt in den Einstellungen, unter Ubuntu im Menü, und kannst sie dort wieder freigeben.
- Entfernt jemand ein bestätigtes Gerät einer anderen Person aus einem Gespräch, steht das dort.

**Ubuntu**

- Zu einem Datum im Gespräch springen.
- Mit Fotos, Dateien, Sprachnachrichten und Stickern antworten.
- Vorschau für Links, ab Werk aus. Sie entsteht auf deinem Rechner und geht verschlüsselt mit.
- Mehr Werkzeuge beim Markieren von Fotos, zum Beispiel Lineal, Lupe, Sprechblase und Unterschrift.

**Für Betreiber:** Für den Einladungslink brauchst du den Server 1.0.68, alles andere geht mit dem alten weiter wie bisher. Einen eigenen Server richtest du jetzt mit einem Befehl ein, das Programm `lichat-server` sichert und aktualisiert ihn auch. Wer nginx benutzt, muss die Seite `/g` durchlassen. Die Anleitung steht unter lisoftware.de/lichat/server.html.

## 1.0.67 – 28. Dezember 2026

**Jetzt kannst du mit LiChat telefonieren und Dateien bis 2 GB verschicken.**

**Wichtig unter Ubuntu:** Hast du 1.0.66 oder älter, lade 1.0.67 bitte noch einmal von Hand. Ab dann kommen Updates mit einem Tipp.

**Sprachanrufe (Android und Ubuntu)**

- Tippe im Einzelgespräch oben rechts auf den Hörer. Der Ton ist Ende-zu-Ende-verschlüsselt.
- Seid ihr beide im selben WLAN, sprechen eure Geräte direkt miteinander. Unterwegs klappt es zuverlässig nur, wenn auf eurem Server die Weiterleitung für Anrufe eingerichtet ist.
- Beide brauchen 1.0.67. Unter Ubuntu fehlen dafür vielleicht zwei Pakete, LiChat zeigt dann den fertigen Befehl.
- Gruppenanrufe und Videoanrufe gibt es noch nicht.

**Große Dateien (Android und Ubuntu)**

- Bis 2 GB, wenn euer Server auf 1.0.67 ist. Mit einem älteren Server bleibt es bei 100 MB.
- Bricht die Verbindung ab oder schließt du LiChat, geht es später an derselben Stelle weiter. Texte und Fotos warten nicht darauf.

**Gruppen (Android und Ubuntu)**

- Eine neue Gruppe legst du an, indem du die Personen ankreuzt.
- Bevor du jemanden entfernst oder die Gruppe verlässt, fragt LiChat nach.

**Android**

- Antworte direkt in der Mitteilung oder tippe dort auf „Gelesen“.

**Ubuntu**

- Updates mit einem Tipp: LiChat lädt, prüft und startet neu. Dein angefangener Text bleibt stehen.
- Alle Tastaturkurzbefehle zeigt Strg+?. Mit Strg+Plus und Strg+Minus änderst du die Schriftgröße.

**Rundruf**

- Behoben: Nach dem Schließen und Öffnen stand derselbe Ruf manchmal zweimal da.

**Für Betreiber:** Für große Dateien und die Weiterleitung von Anrufen brauchst du den Server 1.0.67. Beides steht in der Anleitung unter lisoftware.de/lichat/server.html. Alles andere geht mit dem alten Server weiter wie bisher.

## 1.0.66 – 28. Dezember 2026

**Wer dir etwas mit Tönen oder Licht schickt, sagt dir jetzt vorher Bescheid. Und Updates laufen auf Android mit einem Tipp.**

**Akustikkopplung, Licht und Morsen (Android und Ubuntu)**

- Habt ihr beide Netz, steht im Gespräch „Max sendet mit Tönen“ mit dem Knopf „Zuhören“. Mikrofon oder Kamera gehen erst nach deinem Tipp an.
- Sobald du zuhörst, geht es los, sonst nach 5 Sekunden oder mit „Jetzt senden“. Wollt ihr beide zugleich senden, geht einer vor, und der andere folgt von selbst.
- Dafür brauchen beide 1.0.66. In den Einstellungen lässt sich der Hinweis ausschalten.

**Rundruf an alle in der Nähe (Android und Ubuntu)**

- Ein Tipp auf „Zuhören“ hört auf Töne, Morsezeichen und Bluetooth zugleich, mit einem Funkgerät auch auf Meshtastic. Rufen kannst du über einen Weg oder über alle.
- Mit Meshtastic-Funkgeräten ist der Rundruf noch nicht erprobt.
- Bekannter Fehler: Schließt du den Rundruf und öffnest ihn gleich wieder, während ein Computer noch per Bluetooth ruft, steht derselbe Ruf zweimal da.

**Updates (Android)**

- Im WLAN lädt LiChat ein Update schon vorab. Dann genügt ein Tipp.
- Bricht die Verbindung ab, geht es von selbst an derselben Stelle weiter. Einen Ladebalken siehst du in jeder Ansicht.
- Das Update auf 1.0.66 lädt noch die alte Fassung. All das gilt also erst ab dem nächsten Update.

**Sticker (Android)**

- Animierte Sticker (WebM) brauchen nach dem ersten Durchlauf weniger Leistung.

**Für Betreiber:** Der Server verhält sich wie in 1.0.65, ein Update ist nicht nötig.

## 1.0.65 – 28. Dezember 2026

**Profilbild und Status kommen jetzt zuverlässig auf alle deine Geräte.**

**Mehrere Geräte (Android und Ubuntu)**

- Wurde das Koppeln unterbrochen, fehlten auf dem neuen Gerät manchmal Profilbild, Name, Status oder Kontaktbilder. LiChat holt sie jetzt von selbst nach. Vorhandenes wird nicht überschrieben.
- Dafür brauchen alle deine Geräte 1.0.65. Direkt nach dem Koppeln kann es bis zu 10 Minuten dauern.

**Mastodon-Konto (Android und Ubuntu)**

- Ändert oder löscht jemand eine Nachricht, während du das Gespräch offen hast, siehst du das spätestens nach etwa einer Minute.

**Ubuntu**

- Unter geänderten Mastodon-Nachrichten steht jetzt „Bearbeitet“.
- Ein neues Kontaktbild erscheint sofort im offenen Gruppengespräch.

**Hilfe**

- Neu beschrieben: Suchen, Filtern und Sticker.

**Für Betreiber:** Der Server verhält sich wie in 1.0.64, ein Update ist nicht nötig.

## 1.0.64 – 28. Dezember 2026

**Neu: Private Nachrichten mit deinem eigenen Mastodon-Konto.**

**Mastodon-Konto in LiChat (Android und Ubuntu)**

- Melde dich mit deinem Mastodon-Konto an und lies und schreib deine privaten Nachrichten in LiChat. Das geht auch ohne LiChat-Konto und ohne eigenen Server.
- Fotos mit Bildbeschreibung senden und empfangen. Ort, Kamera und Uhrzeit entfernt LiChat vorher. Heikle Bilder lädt es erst, wenn du sie antippst.
- Dein Passwort gibst du nur im Browser bei deinem Anbieter ein, LiChat sieht es nicht.
- **Wichtig:** Diese Nachrichten sind unverschlüsselt. Dein Mastodon-Server und der andere Server können sie lesen. LiChat kennzeichnet sie deutlich. Nachrichten zwischen LiChat-Konten bleiben Ende-zu-Ende verschlüsselt.
- Geprüft mit Mastodon. Andere Dienste mit derselben Schnittstelle haben wir noch nicht getestet.

**Erster Start**

- Drei Wege zur Auswahl: Einladung, eigener Server oder Mastodon-Konto.

**Sticker**

- Android: Durchsichtige Video-Sticker (WebM) haben keinen farbigen Hintergrund mehr und halten das Gespräch beim Öffnen nicht mehr auf.
- Auswahl und Vorschau zeigen bei Animationen kein leeres Bild mehr.

**Ubuntu**

- Nach dem Bearbeiten eines Fotos sendet Enter, statt das Foto zu entfernen.
- Das Gespräch springt beim Aufdecken eines Geheimbilds nicht mehr.
- Die Kameravorschau ist nicht mehr gespiegelt.
- Ein blauer Knopf zum Senden erscheint, sobald Text oder ein Foto wartet.

**Für Betreiber:** Der Server verhält sich wie in 1.0.63, ein Update ist nicht nötig.

## 1.0.63 – 28. Dezember 2026

**Behoben: „Gelesen“ erst beim Ansehen, und keine Zusatzdaten mehr in Fotos und Stickern.**

**Android**

- Eine neue Nachricht gilt erst als gelesen, wenn das Gespräch wirklich zu sehen ist. Bisher ging die Lesebestätigung auch hinaus, wenn LiChat mit geöffnetem Gespräch im Hintergrund lag.

**Ubuntu**

- Textkommentare in Fotos und Profilbildern werden vor dem Senden entfernt. Ort, Kamera und Uhrzeit hat LiChat schon immer entfernt.

**Sticker auf Android und Ubuntu**

- Kommentare, Namen und andere Zusatzdaten werden vor dem Senden entfernt. Das betrifft animierte Sticker (GIF, WebM, TGS). Der Ton einer WebM-Datei fällt ebenfalls weg, Sticker sind ohnehin stumm.

**Android und Ubuntu**

- Defekte Sticker und sehr große Bilder werden vor dem Anzeigen abgefangen.

Für die Behebungen brauchst du nur die neue Fassung. Was du vorher verschickt hast, ändert sie nicht. Lesen konnten die Zusatzdaten nur die Empfänger, nicht der Server.

**Für Betreiber:** Der Server verhält sich wie in 1.0.62, ein Update ist nicht nötig.

Wir empfehlen das Update allen.

## 1.0.62 – 28. Dezember 2026

**Deine Webcam unter Ubuntu, Videonachrichten und bessere Sprachnachrichten.**

**Kamera unter Ubuntu**

- „+“, dann „Kamera“: Foto mit der Webcam aufnehmen, ansehen, bei Bedarf neu aufnehmen. Danach wartet es über dem Eingabefeld.
- Die Kamera ist nur an, solange du hineinschaust. Das Mikrofon bleibt dabei aus. Verworfene Fotos sind sofort weg.

**Videonachrichten auf Android und Ubuntu**

- „+“, dann „Videonachricht“: ein rundes Video von dir, höchstens 60 Sekunden. Vor dem Senden siehst du es dir an.
- Kamera und Mikrofon sind aus, sobald du die Aufnahme schließt.

**Sprachnachrichten**

- Sie laufen weiter, wenn du das Gespräch verlässt. Eine kleine Leiste hält sie an und führt zurück. Danach folgt die nächste, die du von dieser Person noch nicht gehört hast.
- ① vor dem Senden: Die andere Person kann die Nachricht genau einmal anhören. Mit einem älteren LiChat sieht sie nur einen Hinweis.
- Die Aufnahme lässt sich pausieren. Hältst du das Mikrofon gedrückt, beendet Loslassen die Aufnahme, nach links ziehen verwirft sie.
- Android: Hältst du das Handy ans Ohr, läuft die Nachricht leise über den Hörer weiter.
- Auf Wunsch löscht LiChat empfangene Nachrichten auf diesem Gerät 2 Minuten nach dem Anhören. Ab Werk ist das aus.

**Außerdem**

- Ubuntu: Mitteilungen haben jetzt die Knöpfe „Antworten“ und „Als gelesen markieren“.
- Ubuntu: LiChat sagt beim Aufnehmen Bescheid, wenn das Mikrofon übersteuert.
- Fotos, Dateien und Aufnahmen bleiben bei dem Gespräch, in dem du sie begonnen hast.

**Behoben**

- Android: Reagierte der Tondienst des Handys nicht, zum Beispiel wegen eines hängenden Bluetooth-Geräts, fror LiChat beim Aufnehmen ein. Jetzt läuft die Aufnahme getrennt von der Anzeige.

**Für Betreiber:** Der Server verhält sich wie in 1.0.61, ein Update ist nicht nötig. Das Docker-Abbild ist jetzt auf einem echten Server gebaut und geprüft.

**Neues Recht unter Android:** „Bildschirm steuern“ (WAKE_LOCK). Damit wird der Bildschirm dunkel, solange du eine Sprachnachricht am Ohr anhörst. Android fragt danach nicht.

## 1.0.61 – 28. Dezember 2026

**Du bestimmst, wer auf deinem Server einladen darf.**

**Nur der Betreiber lädt ein**

- In den Einstellungen des Betreibers steht jetzt unter „Dein Server“ der Schalter „Nur der Betreiber lädt ein“, auf Android und Ubuntu. Alle anderen sehen dann bei „Jemanden einladen“, wer sie einladen kann.
- Neue Server beginnen mit eingeschaltetem Schalter. Auf Servern, die schon Konten haben, können weiterhin alle einladen, bis du ihn umlegst.
- Beim Einschalten gelten offene Einladungen von anderen nicht mehr. Wer schon dabei ist, bleibt dabei.
- Als Betreiber trägst du dich einmal am Server ein. Den Befehl findest du in der [Anleitung](https://lisoftware.de/lichat/server.html).
- Ist eine Einladung abgelaufen, sagt LiChat das jetzt. Bisher hieß es nur „ungültig“.

**Behoben**

- Fediverse: Ging die Uhr des anderen Servers nach, bezog sich deine nächste Nachricht manchmal auf eine ältere eigene. Auf der anderen Seite zerfiel das Gespräch dann in zwei.
- Android: Wer bei „Senden an“ oder „Weiterleiten an“ neben die Zeilen tippte, traf manchmal etwas dahinter.
- Android: Beim Bearbeiten eines Fotos bleiben deine Markierungen beim richtigen Gespräch, auch wenn du zwischendurch ein anderes öffnest.

**Für Betreiber:** Den Schalter gibt es erst, wenn auch der Server auf 1.0.61 ist. Mit einem älteren Server läuft die App wie bisher.

## 1.0.60 – 28. Dezember 2026

**Diese Fassung behebt zwei Datenschutzfehler. Bitte aktualisiere LiChat auf allen deinen Geräten.**

**Android: Sprachnachrichten verrieten dein Handy**

- In Sprachnachrichten, die du mit LiChat für Android aufgenommen hast, standen Hersteller und Modell deines Handys, die Android-Version und die Aufnahmezeit. Lesen konnten das nur die Empfänger, denn auch Sprachnachrichten sind Ende-zu-Ende-verschlüsselt. Der Server konnte es nicht.
- Diese Angaben entfernt LiChat jetzt vor dem Senden. Aus Videos verschwindet nun auch die Zeit, die das Handy beim Umpacken selbst hineingeschrieben hat.
- Schon verschickte Sprachnachrichten enthalten die Angaben weiterhin.

**Dateien konnten beim falschen Gespräch landen**

- Wer eine Datei auswählen wollte und währenddessen ein anderes Gespräch öffnete, etwa über eine Mitteilung, schickte sie unter Ubuntu an dieses andere Gespräch. Dateien, Videos und Aufnahmen gingen dabei sofort hinaus, Fotos lagen dort im Eingabefeld.
- Unter Android steckte derselbe Fehler im Programm. Am Handy konnten wir ihn mit der Dateiauswahl nicht auslösen, weil sie sich beim Wechsel schloss.
- Jetzt bleibt alles bei dem Gespräch, für das du es ausgewählt hast. Eine Sprachaufnahme auf Android endet beim Wechsel und wartet im ersten Gespräch.

Der Server hat sich nicht geändert.

## 1.0.59 – 28. Dezember 2026

**Fediverse (in Erprobung, ab Werk aus)**

- **Mit Mastodon geprüft:** Die Brücke läuft jetzt auch mit Mastodon, im Internet erprobt mit mastodon.social. Nachrichten dorthin sind unverschlüsselt: Dein Server und der andere Server können sie lesen.
- **Umfragen von dort** kommen als Text an, mit allen Antworten. Abstimmen geht in LiChat nicht, zurückschreiben schon.
- **Dein Profil im Browser** ist eine lesbare Seite mit Name und Adresse.
- **Erste Nachricht:** Wer dir auf Mastodon nicht folgt, findet sie dort oft nur unter „Gefilterte Benachrichtigungen“. LiChat sagt das jetzt beim Schreiben.

**Behoben**

- **Neues Gerät:** Ein frisch gekoppeltes Gerät konnte auf Servern mit eigener Adresse bis zu einer Stunde lang in einzelnen Gesprächen fehlen.
- **Koppeln mit vielen Gesprächen:** Wer mehr als zehn Gespräche hatte, konnte kein neues Gerät koppeln, und der Verlauf kam dort nicht an. Dafür muss der Betreiber den Server auf 1.0.59 aktualisieren.
- **Ubuntu:** Hochwischen in langen Gesprächen ruckelt nicht mehr.
- **lichat-cli:** „warten“ und „abholen“ brachen bei Nachrichten aus dem Fediverse ab. Jetzt zeigt es sie an, und du kannst antworten.

**Für Server-Betreiber**

- Ohne `LICHAT_OEFFENTLICH` zeigten Einladungslinks auf einen falschen Server. Jetzt sagt dein Server beim Start und beim Einladen, dass die Einstellung fehlt. Wer nach Anleitung mit `docker compose` eingerichtet hat, ist nicht betroffen.

## 1.0.58 – 27. Dezember 2026

**Neu, in Erprobung**

- **Brücke ins Fediverse:** Damit schreibst du aus LiChat heraus mit Leuten auf anderen Servern, die nicht LiChat benutzen. Sie ist ab Werk aus. Zuerst muss der Betreiber deines Servers sie erlauben, danach schaltest du sie selbst ein. Nachrichten dorthin sind unverschlüsselt: Dein Server und der andere Server können sie lesen. LiChat kennzeichnet diese Gespräche mit eigener Farbe und Hinweis. Es geht nur Text. Geprüft ist die Brücke bisher nur mit Testservern (GoToSocial), nicht mit Mastodon.

**Behoben**

- „Nicht gesendet“ wird bei bestehender Verbindung von selbst wiederholt, und der rote Hinweis verschwindet danach.
- Mitteilungen verschwinden, wenn du in das offene Gespräch zurückkehrst.
- **Android:** Gespräche mit ungelesenen Nachrichten zeichneten sich endlos neu und brauchten unnötig Strom.

**Verbessert**

- Bei großer Schrift werden Kopfzeilen und Knöpfe nicht mehr abgeschnitten.
- **Umfragen:** „Umfrage beenden“ steht weiter oben, bei mehreren möglichen Antworten gibt es Kästchen.

**Für Server-Betreiber**

- Die Brücke bleibt aus, bis du sie einschaltest. Wie das geht und was dabei öffentlich wird, steht in der Server-Anleitung.

## 1.0.57 – 27. Dezember 2026

**Neu**

- **Umfragen:** Unter „+“ auf „Umfrage“ tippen, Frage und zwei bis zwölf Antworten schreiben, auf Wunsch mit mehreren Antworten zur Auswahl. Alle im Gespräch sehen, wer was gewählt hat, und können sich bis zum Ende umentscheiden. Umfragen und Stimmen sind Ende-zu-Ende verschlüsselt wie jede Nachricht. Wer ein älteres LiChat hat, sieht Frage und Antworten als Text.
- **Fotos unter Ubuntu:** Ein Klick öffnet Fotos direkt in LiChat, mit Zoom und Blättern. Neue Fotos fügst du mit Strg+V ein oder ziehst sie ins Gespräch, und du kannst sie vor dem Senden markieren und zuschneiden. HEIC-Fotos vom iPhone wandelt LiChat auf deinem Rechner in JPEG um.

**Verbessert**

- **Ubuntu:** Unverschlüsselte Zwischenkopien liegen nur noch an einem Ort, in der Regel im Arbeitsspeicher. LiChat löscht sie nach Gebrauch und spätestens beim nächsten Start.

**Für Server-Betreiber**

- Am Server hat sich nichts geändert.

## 1.0.56 – 27. Dezember 2026

**Verbessert**

- **Ubuntu:** Lange Gespräche bremsen das Fenster nicht mehr. Ältere Nachrichten erscheinen beim Hochscrollen von selbst, ohne Knopf und ohne Sprung.
- **Android:** Große Dateien bis 100 MB lassen sich zuverlässig senden, öffnen und weiterleiten. Der Fortschritt ist ab dem ersten Tipp zu sehen.
- **Verbindung:** Nach einem Ausfall ist LiChat schneller wieder da, solange es sichtbar ist nach höchstens etwa 5 Sekunden. Liegengebliebene Nachrichten gehen dann sofort hinaus.

**Neu**

- **Aus anderen Apps teilen (Android):** In der Galerie oder im Browser auf „Teilen“ und dann auf LiChat tippen und das Gespräch wählen. Fotos und Text liegen danach im Eingabefeld bereit, Videos und andere Dateien gehen sofort raus.
- **Fotobetrachter (Android):** Weiterleiten und Antworten direkt aus dem Bild.

**Behoben**

- „Zurück“ schließt auf Android erst das Nachrichtenmenü und verlässt nicht gleich das Gespräch.
- Ein Geheimbild bleibt beim Weiterleiten ein Geheimbild.
- Was der Absender geschützt hat, lässt sich auch im Fotobetrachter nicht mehr teilen.
- „Zuletzt gelöscht“ zeigt, welche Nachrichten gelöscht wurden.
- Bricht LiChat auf Android mitten im Senden oder Öffnen ab, räumt es unverschlüsselte Zwischenkopien beim nächsten Start weg.

**Für Server-Betreiber**

- Am Server hat sich nichts geändert.

## 1.0.55 – 27. Dezember 2026

**Neu: Status für 24 Stunden**

- Text, Foto oder ein kurzer Clip (bis 30 Sekunden) für deine Kontakte. Nach 24 Stunden verschwindet er bei allen, löschen kannst du ihn jederzeit vorher.
- **Du wählst, wer ihn sieht:** alle Kontakte, alle außer einigen oder nur bestimmte. Die anderen erfahren nicht, wer ihn sonst noch bekommt.
- Ende-zu-Ende verschlüsselt wie Nachrichten. Der Server bewahrt nur die verschlüsselte Datei auf und löscht sie nach 24 Stunden.
- „Gesehen“ gibt es nur, wenn beide Lesebestätigungen eingeschaltet haben. Mitteilungen gibt es für Status nicht.
- Wer keinen Status möchte, schaltet den Bereich in den Einstellungen ab.
- **Es geht, sobald auch dein Server auf 1.0.55 ist.** Vorher zeigt LiChat den Bereich nicht an.
- **Android:** Manche Handys können Videos in HDR oder mit 10 Bit nicht umrechnen. LiChat sagt dann, welches Video stattdessen geht.

**Verbessert**

- **Ubuntu:** Clips, Sprachnachrichten und bewegte Sticker laufen über einen neuen, eigenen Abspieler.

**Für Server-Betreiber**

- Beim Aktualisieren kommt eine Tabelle für den Status dazu, sie entsteht von selbst. Alte und neue Apps funktionieren mit altem und neuem Server.
- Was der Server beim Status sieht und was nicht, steht im Transparenzbericht.

## 1.0.53 – 27. Dezember 2026

**Neu, in Erprobung: Leute auf anderen LiChat-Servern erreichen**

- Mit Personen auf anderen LiChat-Servern schreiben, auch in Gruppen und mit Fotos, Sprachnachrichten und Dateien. Ende-zu-Ende verschlüsselt wie bisher.
- **Ab Werk ist das aus.** Es geht nur, wenn die Betreiber beider Server es einschalten. Geprüft haben wir es bisher mit Testservern, noch nicht zwischen zwei Servern im Internet.
- **Anfragen:** Wer nur deine Adresse kennt, kann fragen, ob er dir schreiben darf. Du kannst annehmen, löschen, blockieren, keine Anfragen mehr von einem bestimmten Server annehmen oder Anfragen ganz abschalten.

**Verbessert**

- **Android:** Langes Drücken auf Fotos, Dateien, Sticker und Sprachnachrichten öffnet das Menü statt der Ansicht.

**Für Server-Betreiber**

- Beim Aktualisieren kommen neue Tabellen dazu, sie entstehen von selbst. Alte und neue Apps funktionieren mit altem und neuem Server.
- Die Verbindung zu anderen Servern braucht eine `LICHAT_ADRESSE` und `LICHAT_VERBUND`. Wie das geht, steht in der Server-Anleitung. `verbund` und `verbund-pruefen` zeigen, ob alles stimmt.
- Was andere Server erfahren, steht im Transparenzbericht.

## 1.0.47 – 27. Dezember 2026

**Sicherheit**

1.0.47 behebt Sicherheitslücken, durch die jemand Gespräche stören konnte. **Bitte aktualisiert LiChat auf allen Geräten.** Uns ist kein Fall bekannt, in dem sie ausgenutzt wurden. Einzelheiten veröffentlichen wir, sobald alle Zeit zum Aktualisieren hatten.

**Verbessert**

- **Neu gekoppelte Geräte** kommen zuverlässig in alle Gespräche.

**Vorbereitet: ganze Adressen**

- Hinter den Namen kann künftig die Adresse des Servers stehen, zum Beispiel „erika@example.org“. Das ist die Vorbereitung darauf, später auch Leute auf anderen Servern zu erreichen. Das geht noch nicht.
- Zu sehen ist die Adresse erst, wenn euer Server eine eingetragen hat. Bis dahin bleibt alles wie bisher.

**Für Server-Betreiber**

- Die Adresse ist freiwillig (`LICHAT_ADRESSE`, siehe Server-Anleitung). **Sie lässt sich später nicht mehr ändern.** Tragt sie am besten erst ein, wenn alle ihre Apps aktualisiert haben.

## 1.0.45 – 26. Dezember 2026

**Sicherheit**

1.0.45 behebt eine Sicherheitslücke bei den Geräten in Gesprächen. **Bitte aktualisiert LiChat auf allen Geräten.** Uns ist kein Fall bekannt, in dem sie ausgenutzt wurde. Einzelheiten veröffentlichen wir, sobald alle Zeit zum Aktualisieren hatten.

**Neu in 1.0.45**

- **LiChat prüft, welche Geräte zu wem gehören.** Deine Geräte unterschreiben gemeinsam, welche zu dir gehören, und LiChat prüft das bei allen, mit denen du schreibst. Meistens merkst du davon nichts.
- **LiChat fragt nach**, zum Beispiel wenn jemand LiChat neu eingerichtet hat. Die Frage steht über dem Eingabefeld. Bis du entscheidest, bleibt deine Nachricht als „Nicht gesendet“ stehen. Am sichersten scannst du dann den neuen Kontakt-Code der Person.

**Für Server-Betreiber**

- Bitte aktualisiert auch den Server, erst dann wirken die Gerätelisten. Die Reihenfolge von Server und Apps ist egal.

**Gut zu wissen**

- Der Schutz wirkt vollständig, wenn alle in einem Gespräch und der Server 1.0.45 haben. Mit älteren Fassungen schreibt ihr weiter wie bisher.
- Was der Server dafür speichert, steht im Transparenzbericht.

## 1.0.39 – 26. Dezember 2026

**Neu in 1.0.39**

- **Akustikkopplung in Gruppen:** Kurze Texte gehen jetzt auch in Gruppen bis 8 Personen als verschlüsselte Töne an alle in der Nähe, ganz ohne Netz. Alle tippen in der Gruppe unter „+“ auf „Akustikkopplung“. Vor dem Senden steht in der Leiste, wie lange es höchstens dauert, danach, wessen Bestätigung gehört wurde. Wer nicht in der Nähe ist, bekommt die Nachricht über das Netz.

**Sicherheit**

- Namensänderungen in Gruppen werden jetzt geprüft. Bitte aktualisiert deshalb auf allen Geräten in einer Gruppe.

**Gut zu wissen**

- In Gruppen geht es nur mit Tönen, nicht per Bluetooth oder Licht.
- Geprüft mit einer Dreiergruppe auf einem Handy und einem Rechner. Drei getrennte Geräte und größere Entfernungen sind noch nicht geprüft.

Der Server ist unverändert.

## 1.0.37 – 26. Dezember 2026

**Neu in 1.0.37**

- **Lichtkopplung:** Sehr kurze Texte bis 40 Zeichen gehen verschlüsselt als Lichtblitze an das Gerät gegenüber. Das Handy blinkt mit der Leuchte, der Rechner mit dem Bildschirm, die Kamera der anderen Seite liest mit. Das ist langsam: „Hallo“ dauert knapp eine Minute.
- **Morsen mit Licht oder Ton:** LiChat morst deinen Text und liest, was andere morsen. Morsen ist nicht verschlüsselt, jeder in der Nähe kann mitlesen.
- **Rundruf:** Ein kurzer Text an alle in der Nähe, die gerade ihren Rundruf offen haben, auch ohne gemeinsames Gespräch. Er geht per Bluetooth, mit Tönen oder gemorst. Rundrufe sind nicht verschlüsselt, und niemand kann sicher sagen, wer ruft. Du findest ihn auf dem Handy unter „Neue Nachricht“, unter Ubuntu im Menü.
- **Meshtastic (Versuch):** Verschlüsselte Texte über kleine Funkgeräte, ganz ohne Handynetz. Noch nicht mit echten Funkgeräten geprüft.
- **App-Symbol:** Auf Android folgt der Hintergrund jetzt dem hellen und dunklen Modus.

**Behoben**

- Wer nach einer Unterbrechung sofort schrieb, erreichte ein inzwischen neu gekoppeltes Gerät der anderen Seite nicht. Jetzt holt LiChat erst ab und sendet dann.
- Unter Ubuntu brach die Bluetooth-Suche nach einer Minute ab.
- Auf Android steht der Cursor nach „Weiter“ am Ende des nächsten Feldes.

**Gut zu wissen**

- Lichtkopplung und Morsen mit Licht blinken höchstens dreimal je Sekunde. Wer empfindlich auf flackerndes Licht reagiert, sollte nicht hinsehen.
- Kamera, Mikrofon und Bluetooth sind dafür nur an, solange du den jeweiligen Weg im Gespräch eingeschaltet hast. Aufgenommen wird nichts.
- Reichweite und Akkuverbrauch sind noch nicht gemessen.
- Zwei Rechner finden sich nicht per Bluetooth, ebenso zwei Handys mit Android 11 oder älter.

Der Server ist unverändert.

## 1.0.31 – 26. Dezember 2026

**Neu in 1.0.31**

- **Bluetooth ohne Netz:** Kurze Texte bis 300 Zeichen gehen jetzt auch lautlos per Bluetooth an ein Gerät in der Nähe. Tippt beide im selben Gespräch unter „+“ auf „Bluetooth“. Koppeln ist nicht nötig, und verschlüsselt ist es wie jede andere Nachricht. „Fertig“ schaltet den Funk von LiChat wieder aus.
- **Neue Berechtigung auf Android:** Beim ersten Tippen auf „Bluetooth“ fragt Android, ob LiChat Geräte in der Nähe finden darf. Den Standort braucht LiChat nicht.
- **Behoben:** Hinweise auf eine fehlende Berechtigung blieben stehen, obwohl sie längst erteilt war.

**Gut zu wissen**

- Geprüft mit echtem Funk zwischen einem Android-Handy und einem Rechner mit Ubuntu. Zwei Handys miteinander haben wir bisher nur im Emulator geprüft.
- Reichweite und Akkuverbrauch sind noch nicht gemessen.
- Zwei Rechner finden sich nicht per Bluetooth, ebenso zwei Handys mit Android 11 oder älter. Dafür gibt es die Akustikkopplung.
- Ein Rechner zeigt beim Verbinden seine feste Bluetooth-Adresse, und wer sich gezielt mit dem Handy verbindet, kann dessen Bluetooth-Namen auslesen. Mehr dazu im Transparenzbericht.

Der Server ist unverändert.

## 1.0.29 – 26. Dezember 2026

**Neu in 1.0.29**

- **Akustikkopplung ohne Vorbereitung:** Der Eintrag steht jetzt in jedem Gespräch zu zweit unter „+“. Hat dein Gerät kein Netz, bietet das Gespräch sie von selbst an. Mikrofon und Töne gibt es weiter erst nach deinem Tippen. Ausblenden lässt sie sich in den Einstellungen (Ubuntu: Menü ⋮).
- **Töne kommen auch an,** wenn ein Gerät ohne Netz eine Änderung im Gespräch verpasst hat, zum Beispiel ein neu gekoppeltes Gerät.
- **Sicherheit:** In 1.0.28 hätte ein entferntes Gerät in Hörweite die Akustikkopplung noch mitlesen und selbst senden können, wenn sie eingeschaltet war. Das ist behoben. Nachrichten über das Netz waren nicht betroffen.

Der Server ist unverändert.

## 1.0.28 – 26. Dezember 2026

**Neu in 1.0.28**

- **Akustikkopplung:** kurze Texte als verschlüsselte Töne an ein Gerät daneben, auch ganz ohne Netz. Ab Werk aus, einschalten in den Einstellungen (Ubuntu: Menü ⋮).
- **Kontakte teilen:** als Karte in ein Gespräch, per QR-Code, Link oder akustisch. Beim Empfänger immer erst nach einer Rückfrage, und der Kontakt gilt dort als ungeprüft.
- **Töne werden zuverlässiger erkannt**, auch beim Koppeln und Einladen.

Der Server ist gegenüber 1.0.23 unverändert.

## 1.0.23 – 26. Dezember 2026

Neu:
- **Gruppen bleiben zusammen:** Ändern zwei Geräte eine Gruppe gleichzeitig, konnte sie sich bisher spalten. Jetzt gilt eine Änderung nach der anderen.
- Verpasste Gruppenänderungen und zu früh eingetroffene Nachrichten holt LiChat nach.
- **Neues App-Symbol:** zwei verschränkte Sprechblasen.

Wichtig: Der Schutz wirkt erst vollständig, wenn der Server und alle Geräte einer Gruppe 1.0.23 haben. Wer einen eigenen Server betreibt, aktualisiert bitte zuerst den Server, dann die Apps. Eine Gruppe, die sich schon früher gespalten hat, repariert das Update nicht.

Die vollständige Installationszeile für Ubuntu steht auf https://lisoftware.de/lichat/.

## 1.0.21 – 26. Dezember 2026

Neu:
- **Koppeln per Ton:** Einladung, Kontakt oder neues Gerät lassen sich als kurze, hörbare Töne übertragen, zusätzlich zu QR-Code und Code. „Per Ton senden“ auf dem einen Gerät, „Per Ton empfangen“ auf dem anderen.
- Ton und Mikrofon starten nur, wenn du darauf tippst. Nichts wird aufgenommen, und Gehörtes wird erst übernommen, wenn du zustimmst.
- Alle in Hörweite können mithören. Deshalb gilt eine Einladung per Ton nur 10 Minuten und nur einmal, und ein Kontakt per Ton gilt erst als geprüft, wenn ihr den Sicherheitscode verglichen habt.

Wer einen eigenen Server betreibt: Die Einladung per Ton braucht den Server 1.0.21. Alles andere läuft auch mit 1.0.20.

Die vollständige Installationszeile für Ubuntu steht auf https://lisoftware.de/lichat/.

## 1.0.20 – 26. Dezember 2026

**Wichtig:** Dieses Update schließt eine Sicherheitslücke beim Koppeln eines weiteren Geräts. Was möglich war und was zu tun ist, steht im [Sicherheitshinweis](https://github.com/veritasX1/LiChat/blob/main/docs/SICHERHEITSHINWEISE.md). Wer einen eigenen Server betreibt, aktualisiert bitte zuerst den Server, dann die Apps.

Neu:
- Neues Gerät koppeln: Beide Geräte zeigen dieselbe Zahl. Erst „Verbinden“ nimmt das neue Gerät auf.
- Fehler beim Koppeln stehen direkt unter dem Codefeld, und das Feld bleibt über der Tastatur sichtbar.
- Der Server führt kein Zugriffsprotokoll mehr. Bisher standen dort Benutzernamen und Codes, anders als im Transparenzbericht beschrieben.
- [Fahrplan](https://github.com/veritasX1/LiChat/blob/main/docs/FAHRPLAN.md) und [Konzept für verbundene Server](https://github.com/veritasX1/LiChat/blob/main/docs/SERVERVERBUND.md) sind jetzt öffentlich.

Die vollständige Installationszeile für Ubuntu steht auf https://lisoftware.de/lichat/.

## 1.0.19 – 26. Dezember 2026

Neu:
- Einstellungen › Darstellung: Automatisch, Hell oder Dunkel nur für LiChat.
- Sieben eigene Farbkombinationen, dazu 244 Paletten aus dem GNOME-Terminal Ptyxis mit Suche.
- Eigener Name und Gruppenname bleiben erhalten, wenn man Feld, Seite oder App verlässt.

Die vollständige Installationszeile für Ubuntu steht auf https://lisoftware.de/lichat/.

## 1.0.18 – 25. Dezember 2026

Neu seit 1.0.12 (Android) und 1.0.4 (Ubuntu):
- Unsichtbare Tinte und Spoiler: glitzernde Punkte statt grauer Fläche. Beim Antippen stieben sie auseinander, danach deckt sich der Text wieder zu.
- „Mit Effekt senden“: Alle Knöpfe sind wieder ganz zu sehen, auch bei großer Schrift.
- Senden und Empfangen: Gelöschtes geht nicht mehr hinaus, und ein beschädigtes Paket hält keine anderen Nachrichten auf.
- Gesendeter Text bleibt nicht mehr im Eingabefeld stehen, wenn die App sofort beendet wird.
- Auf einem Gerät gelesen gilt auch auf den anderen.
- Ubuntu: Lange Gespräche bleiben flüssig, und LiChat braucht weniger Speicher.

Für Ubuntu wird zusätzlich `python3-gi-cairo` gebraucht, die vollständige Installationszeile steht auf https://lisoftware.de/lichat/.

## 1.0.12 – 18. Dezember 2026

Neu seit 1.0.11:
- „Jetzt nach Update suchen“ zeigt das Ergebnis direkt in den Einstellungen („Suche nach Update …“, dann „ist aktuell“ oder „ist verfügbar“)

Das Ubuntu-Paket bleibt bei 1.0.4 (Release v1.0.4). Auch zum Herunterladen auf https://lisoftware.de.

## 1.0.11 – 18. Dezember 2026

Neu seit 1.0.8:
- Updates mit einem Tipp auf die Mitteilung, ab dieser Fassung ohne weitere Rückfrage von Android; danach meldet LiChat „wurde aktualisiert“
- Fehlt die Erlaubnis „Unbekannte Apps installieren“, geht es nach dem Erlauben von selbst weiter

Aus 1.0.8: Fotos wie in iOS Nachrichten (Zoom, Wischen, Teilen/Sichern), Fotos in hoher Qualität (bis 4096 Pixel).

Das Ubuntu-Paket bleibt bei 1.0.4 (Release v1.0.4). Auch zum Herunterladen auf https://lisoftware.de.

## 1.0.8 – 18. Dezember 2026

Neu:
- Fotos wie in iOS Nachrichten: aufziehen und doppelt tippen zum Zoomen, durch alle Fotos eines Gesprächs wischen, nach unten wischen zum Schließen, Teilen und Sichern
- Fotos in hoher Qualität (bis 4096 Pixel, abschaltbar); Ort, Kamera und Aufnahmezeit werden weiter entfernt
- Updates mit einem Tipp auf die Mitteilung „Update verfügbar“ (Einstellungen → Updates; prüft Prüfsumme und Signatur)

Das Ubuntu-Paket bleibt bei 1.0.4 (Release v1.0.4). Auch zum Herunterladen auf https://lisoftware.de.

## 1.0.4 – 17. Dezember 2026

Zu dieser Fassung gibt es keine Beschreibung.

## 1.0.0 – 10. Oktober 2026

LiChat 1.0 – ein Messenger für Android und Ubuntu, Ende-zu-Ende verschlüsselt (MLS, RFC 9420), auf deinem eigenen Server.

**Was drin ist**
Einzel- und Gruppengespräche, Einladen per QR-Code, Fotos und Alben ohne Ortsangaben, Einmal-Ansicht, Sprachnachrichten,
Formatierung und Spoiler, Effekte, später und lautlos senden, weiterleiten, anheften, markieren, Info zur Nachricht,
mehrere Geräte, App-Sperre. Lesebestätigungen und Tipp-Anzeige sind ab Werk aus.

**Eigener Server:** [docs/SERVER.md](https://github.com/veritasX1/LiChat/blob/main/docs/SERVER.md) ·
**Hilfe:** [docs/HILFE.md](https://github.com/veritasX1/LiChat/blob/main/docs/HILFE.md) ·
**Transparenzbericht:** [docs/TRANSPARENZ-1.0.md](https://github.com/veritasX1/LiChat/blob/main/docs/TRANSPARENZ-1.0.md)

Lizenz: GPL-3.0.
