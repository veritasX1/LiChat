# LiChat – Sicherheitshinweise

Behobene Sicherheitslücken stehen hier offen, sobald es eine Fassung mit der Behebung gibt. Brauchen alle etwas Zeit zum
Aktualisieren, steht hier zuerst nur ein kurzer Hinweis, die Einzelheiten folgen danach.

## 1.4: Gekoppelte Geräte

LiChat 1.4 schließt eine Sicherheitslücke bei gekoppelten Geräten, also deinen anderen Handys und Rechnern mit LiChat. Bitte aktualisiere sie alle bald. Sieh danach in den Einstellungen unter „Geräte“ nach. Steht dort eines, das du nicht kennst oder schon abgemeldet hattest, melde es ab. Die anderen lässt du stehen. Nach dem Aktualisieren wird in seltenen Fällen ein Gruppenlink ungültig, oder du musst eine Kontaktanfrage noch einmal stellen. Uns ist kein Fall bekannt, in dem die Lücke ausgenutzt wurde. Wir haben sie selbst gefunden. Einzelheiten stehen hier, sobald alle Zeit zum Aktualisieren hatten.

## 1.0.75: Nicht bestätigte Geräte

1.0.75 behebt eine Sicherheitslücke bei nicht bestätigten Geräten in Gesprächen. Uns ist kein Fall bekannt, in dem sie ausgenutzt wurde. Wir
haben sie selbst gefunden. Einzelheiten stehen hier, sobald alle Zeit zum Aktualisieren hatten.

**Was zu tun ist:** LiChat auf allen Geräten aktualisieren. Steht in einem Gespräch eine Frage zu einem oder mehreren Geräten, sprich vor
„Trotzdem senden“ mit der Person, der sie gehören sollen, am besten am Telefon.

## 1.0.74: Server und Apps

1.0.74 behebt Sicherheitslücken im Server und in den Apps. Uns ist kein Fall bekannt, in dem sie ausgenutzt wurden. Wir haben sie selbst
gefunden. Einzelheiten stehen hier, sobald alle Zeit zum Aktualisieren hatten.

**Was zu tun ist:** LiChat auf allen Geräten aktualisieren. Wer einen Server betreibt, aktualisiert auch ihn, die Reihenfolge ist egal.

## 1.0.47: Gespräche

1.0.47 behebt Sicherheitslücken, durch die jemand Gespräche stören konnte. Uns ist kein Fall bekannt, in dem sie ausgenutzt wurden. Wir
haben sie selbst gefunden. Einzelheiten stehen hier, sobald alle Zeit zum Aktualisieren hatten.

**Was zu tun ist:** LiChat auf allen Geräten aktualisieren.

## 1.0.45: Geräte in Gesprächen

1.0.45 behebt eine Sicherheitslücke bei den Geräten in Gesprächen. Uns ist kein Fall bekannt, in dem sie ausgenutzt wurde. Wir haben sie
selbst gefunden. Einzelheiten stehen hier, sobald alle Zeit zum Aktualisieren hatten.

**Was zu tun ist:** LiChat auf allen Geräten aktualisieren. Wer einen Server betreibt, aktualisiert auch ihn, die Reihenfolge ist egal.

## 26. Dezember 2026: Koppeln eines weiteren Geräts (behoben in 1.0.20)

**Betroffen:** Server, Android- und Ubuntu-App bis einschließlich 1.0.19, nur beim Koppeln eines weiteren Geräts.

**Was möglich war**

1. Der angezeigte Code war nicht an das neue Gerät gebunden. Wer ihn kannte, zum Beispiel weil er auf den Bildschirm
   schauen konnte, konnte sich in dem kurzen Moment nach dem Annehmen vor dem echten Gerät anmelden.
2. Das vorhandene Gerät nahm ein neues ohne Rückfrage auf und schickte ihm den Verlauf. Wer jemanden dazu brachte, einen
   fremden Code zu scannen oder einzugeben, bekam damit Zugriff auf das Konto.
3. Meldete der Server ein weiteres eigenes Gerät, nahmen die Apps es ungefragt in die Gespräche auf. Ein manipulierter
   Server hätte so ein Gerät unterschieben können.

Der Code galt zehn Minuten und nur einmal. Uns ist kein Fall bekannt, in dem das ausgenutzt wurde. Wir haben die Lücke
selbst gefunden.

**Was sich geändert hat**

- Nur das Gerät, das den Code angefordert hat, kann sich damit anmelden.
- Beide Geräte zeigen dieselbe sechsstellige Prüfzahl, gebildet aus dem Schlüssel des neuen Geräts. Erst „Verbinden“ auf dem
  vorhandenen Gerät nimmt es auf, erst danach geht der Verlauf hinaus.
- Deine Geräte nehmen eigene Geräte, die nicht so bestätigt wurden, nicht mehr in Gespräche auf.

**Was zu tun ist**

- Wer einen Server betreibt: zuerst den Server auf 1.0.20 bringen, danach die Apps. Bis dahin lassen sich keine neuen Geräte
  koppeln, Schreiben geht weiter.
- Alle anderen: LiChat aktualisieren und unter Einstellungen › Geräte nachsehen, ob dort nur eigene Geräte stehen. Fremde
  dort abmelden.
- Geräte, die schon vor dem Update gekoppelt waren, gelten weiter als bestätigt.

## Eine Lücke melden

Bitte keine Einzelheiten in ein öffentliches Issue schreiben, sondern die
[Lücke vertraulich melden](https://github.com/veritasX1/LiChat/security/advisories/new). Das sehen nur wir. Du brauchst dafür ein
GitHub-Konto.
