# LiChat – Konzept: Brücke ins Fediverse

Stand: 28. Dezember 2026. **In Erprobung ab 1.0.58, geprüft mit Mastodon (auch im Internet mit mastodon.social) und GoToSocial (eigener Testserver).** Freiwillig und ab Werk aus.

## Das Ziel

Wer möchte, schreibt aus LiChat mit einzelnen Leuten im Fediverse, zum Beispiel auf Mastodon. Wer es nicht einschaltet, merkt davon nichts und
ist dort auch nicht zu finden.

## Der wichtigste Unterschied

Fediverse-Gespräche sind **nicht Ende-zu-Ende verschlüsselt**. Einen fertigen Standard dafür gibt es noch nicht: „MLS über ActivityPub“ ist beim W3C
ein Entwurf, und Mastodon wartet auf die fertige Fassung. Bis dahin können die Betreiber beider Server mitlesen, auch der des eigenen LiChat-Servers.
Das steht vor dem Einschalten in der App und in jedem dieser Gespräche.

## So fühlt es sich an

- Zwei Schalter: Der Betreiber erlaubt die Brücke, danach entscheidet jede Person für sich.
- Vor dem Einschalten steht: „Dein Name und deine Adresse werden öffentlich. Nachrichten ins Fediverse sind nicht Ende-zu-Ende verschlüsselt, die Server
  können sie lesen.“
- Fediverse-Gespräche haben eine eigene Farbe und in der Kopfzeile dauerhaft „Fediverse · unverschlüsselt“. Im Eingabefeld steht „Fediverse-Nachricht“.
- Ein Gespräch ist entweder LiChat oder Fediverse und wechselt nie. Fediverse-Leute kommen in keine LiChat-Gruppe.
- Fremde landen zuerst unter „Anfragen“, ohne Text, mit denselben Grenzen wie bei anderen LiChat-Servern.
- Ausschalten geht jederzeit und ist eine Pause: Man ist nicht mehr zu finden, nach dem Einschalten erreichen einen die Kontakte wieder. Getrennt davon lässt sich das Profil endgültig löschen. Dann meldet der Server es bei allen ab, die es kennen. Was sie schon haben, lässt sich nicht sicher zurückholen, das steht dabei.

## So funktioniert es

- **Adresse:** dieselbe wie in LiChat, zum Beispiel @erna@example.org. Gefunden wird sie über WebFinger unter example.org, und nur solange die Brücke für Erna an ist.
- **Profil:** nur Name und Adresse. Kein Bild, keine Beiträge, keine Listen, nicht für Suche und Empfehlungen freigegeben. Folgen lehnt der Server ab.
- **Senden:** Die App gibt Text und Empfänger an den eigenen Server. Der unterschreibt und stellt zu. Es geht nur an die eine Person, nie öffentlich.
- **Empfangen:** Der Server nimmt nur Nachrichten an, die allein an Erna gerichtet sind, prüft die Unterschrift, verschließt den Inhalt sofort mit einem Schlüssel
  von Ernas Geräten und behält keinen Klartext. Ihre Geräte holen ihn wie jede andere Nachricht ab.
- **Inhalt:** nur Text. HTML wird zu reinem Text, nichts wird nachgeladen. Ein Bild erscheint als Link, den man selbst antippt.
- **Verlauf auf den eigenen Geräten:** Gesendetes gleichen sie wie bisher verschlüsselt untereinander ab.

## Schutz

- Der Server verbindet sich nur mit öffentlichen Internetadressen, Port 443, gültigem Zertifikat, ohne Umleitungen. Dieselbe Prüfung wie im Serververbund.
- Jede Nachricht muss von dem Server unterschrieben sein, von dem sie zu kommen behauptet, und höchstens fünf Minuten alt sein. Doppelte werden verworfen.
- Grenzen für Größe und Menge je Server und je Person. Der Betreiber kann Server sperren, jede Person kann Leute und Server blockieren.
- Der Schlüssel der Brücke ist ein eigener. Mit den Schlüsseln der LiChat-Gespräche hat er nichts zu tun.

## Wer erfährt was

- Der eigene Server: mit wem im Fediverse geschrieben wird, und beim Durchreichen den Inhalt.
- Der andere Server: Name, Adresse, Inhalt und Zeit. Er bewahrt das nach seinen eigenen Regeln auf.
- Alle: ob es das Profil gibt, solange die Brücke an ist.

## Die Schritte

1. Server: WebFinger, Profil, Unterschriften, Senden und Empfangen, Sperren, Abmelden. Geprüft gegen einen nachgebauten zweiten Server und gegen GoToSocial 0.22.6.
2. Apps (Android und Ubuntu): Einschalten mit Hinweis, eigenes Aussehen, Anfragen, Schreiben, Ausschalten, Löschen.
3. Probe mit einem echten Mastodon-Server. Dafür braucht es eine eigene Domain, das entscheidet der Betreiber.
4. Hilfe, Anleitung, Transparenzbericht.

## Offen, vor Schritt 3 zu klären

- Ist ein Profil endgültig gelöscht, bindet GoToSocial 0.22.6 die Adresse für immer an das alte Profil und nimmt sie mit einem neuen nicht wieder an. Mastodon ist nicht
  geprüft. Deshalb ist Ausschalten nur eine Pause mit derselben Kennung, und das Löschen ist ein eigener Punkt mit Warnung.
- Ältere Server erwarten Unterschriften nach dem alten Entwurf, neuere auch RFC 9421. Wir senden zuerst die alte Form und nehmen beide an.
- Wird die Verschlüsselung im Fediverse fertig, bekommt sie Vorrang. Bestehende Gespräche bleiben bis dahin sichtbar unverschlüsselt.

Quellen: [Mastodon-Ankündigung vom 14.04.2026](https://github.com/mastodon/blog/blob/master/content/posts/2026-04-14_sta-funding/index.md),
[MLS in ActivityPub, Entwurf](https://swicg.github.io/activitypub-e2ee/), [Stand der Arbeit im Juli 2026](https://soatok.blog/2026/07/15/the-long-tail-of-work-left-until-activitypub-has-e2ee/),
[Mastodon: Unterschriften](https://docs.joinmastodon.org/spec/security/).
