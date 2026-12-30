# LiChat – Fahrplan

Stand: 29. Dezember 2026

Hier steht, woran wir arbeiten und was wir vorhaben. Termine und Meilensteine stehen im [Projektplan](https://lisoftware.de/projektplan/lichat/). Beides kann sich ändern. Fehler, durch die Nachrichten verloren gehen oder LiChat abstürzt, kommen immer zuerst dran.

## In Arbeit: Schreiben ohne Internet

### Sichere Direktverbindung

Ihr sitzt zusammen und wollt etwas austauschen, das den Raum nicht verlassen soll. Dafür sollen sich eure Geräte direkt per Funk verbinden, ohne Internet und ohne Server, zu zweit oder als Konferenz. Texte, Bilder und Dateien sollen in diesem vorübergehenden Raum bleiben, bis ihr ihn schließt.

*Stand: Ein erster Teil ist gebaut, auf Android und Ubuntu. Als Nächstes probieren wir die Funkverbindung mit echten Geräten aus.*

### Nachrichten, die mit Menschen reisen

Du schreibst jemandem in einer anderen Stadt, und das Internet ist ausgefallen. Geplant ist: Wer mitmacht, trägt deine verschlüsselte Nachricht im Handy mit und gibt sie unterwegs per Bluetooth weiter, bis sie ankommt. Lesen können die Mitmachenden sie nicht.

- Das Mittragen ist freiwillig und ab Werk aus.
- Es reisen nur Texte, keine Fotos oder Dateien.
- Nach 40 Tagen wird eine Nachricht überall gelöscht.

Das kann Tage oder Wochen dauern. Ob eine Nachricht ankommt, lässt sich nicht versprechen. Für Notrufe ist es nicht gedacht.

*Stand: Unter Ubuntu ist der innere Teil gebaut. Es fehlen die Übergabe per Bluetooth und die Android-Fassung.*

### Funkgeräte

Kurze Texte über Meshtastic-Funkgeräte gibt es schon als Versuch. Mit echten Geräten müssen wir das noch erproben.

## Was noch „in Erprobung“ heißt

Diese Funktionen gibt es schon, sie sind ab Werk aus. „In Erprobung“ fällt weg, wenn alle Punkte erfüllt sind:

- **Verbindung zwischen Servern:** Zwei Server von verschiedenen Leuten laufen vier Wochen lang miteinander, ohne dass eine Nachricht verloren geht. Fällt einer davon aus, kommt danach alles von selbst an.
- **Fediverse:** Dasselbe gilt für einen Monat im echten Betrieb, mit Mastodon und mindestens einer anderen Software. Löschen, Blockieren und Abschalten wirken auch auf der anderen Seite.
- **Meshtastic:** Zwei echte Funkgeräte tauschen Nachrichten aus, auch über ein drittes dazwischen, und halten dabei die erlaubte Sendezeit ein.

## Später

Diese Wünsche sind vorgemerkt. Die Reihenfolge steht noch nicht fest.

- **Einzelne Gespräche sperren,** zusätzlich zur Sperre der ganzen App
- **Standort senden,** nur wenn du es antippst
- **An eine Nachricht erinnern** lassen
- **Spitznamen** für deine Kontakte
- **Eigener Hintergrund** je Gespräch
- **Beschreibung für Gruppen**
- **Gespräche exportieren,** zum Beispiel zum Ausdrucken

## Zurückgestellt

**Signal in LiChat:** Einen ersten Versuch gab es. Er ruht, weil uns die Verbindung zu Mastodon und dem Fediverse wichtiger war.

## Was es nicht geben wird

Werbung, Käufe, Abos, Datensammlung, eine Pflicht zur Telefonnummer oder eine eingebaute KI.

## Mitreden

Fehlt dir etwas? Schreib deinen Wunsch auf [GitHub](https://github.com/veritasX1/LiChat/issues). Was LiChat heute schon kann, steht unter [Im Detail](https://lisoftware.de/lichat/rundgang.html).
