#!/bin/bash
# Das Ubuntu-Paket für die Homepage: lichat-ubuntu-<version>.tar.gz mit App, lichat-cli, Kern (x86_64) und install.sh.
# LICHAT_REIFE=vorschau: eine Vorschau, lichat-ubuntu-<version>-vorschau.tar.gz (486923f5).
# Vorher den Kern bauen: tools/kern-python.sh (legt linux/lichat/lichat_core.abi3.so ab).
set -euo pipefail
HIER="$(cd "$(dirname "$0")/.." && pwd)"
VERSION=$(python3 -c "import sys; sys.path.insert(0, '$HIER/linux'); from lichat import VERSION; print(VERSION)")
ZIEL="${1:-$HIER/homepage/download}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/lichat/lichat" "$ZIEL"
REIFE="${LICHAT_REIFE:-stabil}"
case "$REIFE" in stabil) ENDE="" ;; vorschau) ENDE="-vorschau" ;; *) echo "LICHAT_REIFE ist stabil oder vorschau"; exit 1 ;; esac
# paket.json: an ihr erkennt LiChat, dass es ein Paket ist und sich aktualisieren darf (04a000e4). Die Nummer ist die von Android.
CODE="${LICHAT_CODE:-$(sed -nE 's/^ *versionCode = .*\?: ([0-9]+).*/\1/p' "$HIER/android/app/build.gradle.kts")}"
test -n "$CODE" || { echo "versionCode nicht gefunden"; exit 1; }
echo "{\"version\": \"$VERSION\", \"code\": $CODE, \"reife\": \"$REIFE\"}" > "$TMP/lichat/paket.json"
test -f "$HIER/linux/lichat/lichat_core.abi3.so" || { echo "Kern fehlt – erst tools/kern-python.sh"; exit 1; }
cp "$HIER"/linux/lichat/*.py "$HIER/linux/lichat/style.css" "$HIER/linux/lichat/lichat_core.abi3.so" "$HIER/shared/farben/farben.json" "$HIER/shared/mastodon/vorschlaege/mastodon-server.json" "$HIER/shared/hinweise/hinweise.json" "$TMP/lichat/lichat/"
cp "$HIER/linux/main.py" "$HIER/linux/lichat-cli" "$HIER/linux/install.sh" "$HIER/linux/io.github.veritasx1.LiChat.svg" "$HIER/linux/io.github.veritasx1.LiChat-symbolic.svg" "$HIER/LICENSE" "$HIER/shared/lizenzen/LIZENZEN-DRITTER.txt" "$TMP/lichat/"
cp -r "$HIER/linux/lichat/icons" "$TMP/lichat/lichat/"
cp -r "$HIER/shared/toene/raw" "$TMP/lichat/lichat/toene"
cp -r "$HIER/shared/schriften" "$TMP/lichat/lichat/schriften"
tar -C "$TMP" --owner=0 --group=0 -czf "$ZIEL/lichat-ubuntu-$VERSION$ENDE.tar.gz" lichat
echo "$ZIEL/lichat-ubuntu-$VERSION$ENDE.tar.gz"
