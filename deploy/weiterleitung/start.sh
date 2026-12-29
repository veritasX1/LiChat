#!/bin/sh
# Setzt die eigene Adresse und das Geheimnis ein, beides steht nur im Arbeitsspeicher des Containers.
set -eu
umask 077
[ "${#LICHAT_WEITERLEITUNG_GEHEIMNIS}" -ge 32 ] || { echo "LICHAT_WEITERLEITUNG_GEHEIMNIS fehlt oder ist kürzer als 32 Zeichen"; exit 1; }
case "$LICHAT_WEITERLEITUNG_GEHEIMNIS" in *[!0-9a-zA-Z]*) echo "LICHAT_WEITERLEITUNG_GEHEIMNIS: nur Buchstaben und Ziffern"; exit 1;; esac
# Wie viel sie sich zusammen nimmt, in MBit/s je Richtung. Ein Anruf braucht meist 4, höchstens die Hälfte dessen, was der Anschluss hochlädt.
mbit=${LICHAT_WEITERLEITUNG_MBIT:-20}
case "$mbit" in ''|*[!0-9]*|0*|?????*) echo "LICHAT_WEITERLEITUNG_MBIT: eine ganze Zahl von 4 bis 1000"; exit 1;; esac
[ "$mbit" -ge 4 ] && [ "$mbit" -le 1000 ] || { echo "LICHAT_WEITERLEITUNG_MBIT: eine ganze Zahl von 4 bis 1000"; exit 1; }
# Für ein Konto höchstens zwei Fünftel davon (8 Adressen, also zwei Anrufe), aber immer genug für einen Anruf. Beim Wechsel des Zugangs gelten kurz zwei.
person=$((mbit * 2 / 5)); [ "$person" -le 8 ] || person=8; [ "$person" -ge 4 ] || person=4
own=$(hostname -i | tr ' ' '\n' | grep -m1 -E '^[0-9]+(\.[0-9]+){3}$')
sed "s/EIGENE/$own/; s/GEHEIM\$/$LICHAT_WEITERLEITUNG_GEHEIMNIS/; s/^bps-capacity=.*/bps-capacity=$((mbit * 125000))/; s/^user-quota=.*/user-quota=$person/" /weiter/turnserver.conf > /tmp/turnserver.conf
unset LICHAT_WEITERLEITUNG_GEHEIMNIS
exec turnserver -c /tmp/turnserver.conf --pidfile /tmp/pid --userdb /tmp/db
