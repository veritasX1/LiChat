#!/bin/bash
# Alle Testreihen nacheinander. Bei der ersten roten ist Schluss, und das Skript endet mit einem Fehler.
#   tools/alle-tests.sh                    Kern, Server, Ubuntu ohne Fenster, Android
#   tools/alle-tests.sh server ubuntu      nur diese
#   tools/alle-tests.sh fenster            die Abläufe in echten Fenstern. Sie laufen nur in einer unsichtbaren GNOME-Sitzung: WAYLAND_DISPLAY als
#                                          absoluter Pfad auf ihren Socket, GDK_BACKEND=wayland, kein DISPLAY
set -euo pipefail
cd "$(dirname "$0")/.."
teile=("$@"); [ $# -gt 0 ] || teile=(kern server ubuntu android)

# Die Ubuntu-Tests speichern tausendfach: im Arbeitsspeicher dauert das Minuten, auf der Platte eine Viertelstunde
[ -w /dev/shm ] && { ablage=$(mktemp -d /dev/shm/lichat-tests.XXXXXX); trap 'rm -rf "$ablage"' EXIT; }

python() {        # eine Datei; mit unittest, wenn sie Testklassen hat, sonst als Ablauf für sich
  echo "  $1"
  if grep -q "unittest" "$1"; then TMPDIR=${ablage:-${TMPDIR:-/tmp}} PYTHONPATH=..:../../server python3 -W ignore -m unittest "${1%.py}"; else TMPDIR=${ablage:-${TMPDIR:-/tmp}} PYTHONPATH=..:../../server python3 -W ignore "$1"; fi
}

for teil in "${teile[@]}"; do
  echo "== $teil"
  case $teil in
    kern)    (cd core; cargo test --locked --release --lib --tests) ;;
    server)  (cd server; python3 -W ignore -m unittest discover -s tests) ;;
    ubuntu)  (cd linux/tests; for f in test_*.py; do case $f in test_gui*) ;; *) python "$f" ;; esac; done) ;;
    fenster) (cd linux/tests; for f in test_gui*.py; do python "$f"; done) ;;
    android) (cd android; ./gradlew testDebugUnitTest; ./gradlew --stop >/dev/null) ;;
    *) echo "Unbekannt: $teil (kern server ubuntu fenster android)"; exit 2 ;;
  esac
done
echo "Alles grün: ${teile[*]}"
