#!/bin/sh
# LiChat für Ubuntu einrichten: Starter, Eintrag im Programm-Menü und Symbol – nur für dich, ohne sudo.
# Aufruf aus dem entpackten Ordner:  ~/.local/share/lichat/install.sh
set -eu
HIER="$(cd "$(dirname "$0")" && pwd)"
# Zuerst sehen, ob LiChat hier läuft: Bei einer zu alten Ubuntu-Fassung bleibt alles, wie es ist.
# Fehlt nur ein Paket, sagt die Meldung das auch so und nennt nicht Ubuntu oder den Prozessor als Grund.
GRUND=0
(cd "$HIER" && /usr/bin/python3 -c '
import sys
try:
    import gi
    gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
    from gi.repository import Adw
except (ImportError, ValueError):
    sys.exit(3)
Adw.ShortcutsDialog
from lichat import lichat_core
') 2>/dev/null || GRUND=$?
if [ "$GRUND" -ne 0 ]; then
    if [ "$GRUND" -eq 3 ]; then
        echo "Für LiChat fehlt auf diesem Rechner mindestens eines dieser Pakete: python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1." >&2
    else
        echo "LiChat läuft auf diesem Rechner nicht. Es braucht Ubuntu 26.04 oder neuer und einen Prozessor von Intel oder AMD (64 Bit)." >&2
    fi
    echo "Es wurde nichts eingerichtet oder geändert." >&2
    exit 1
fi
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/scalable/apps" "$HOME/.local/share/icons/hicolor/symbolic/apps"
cat > "$HOME/.local/bin/lichat" <<EOT
#!/bin/sh
exec /usr/bin/python3 "$HIER/main.py" "\$@"
EOT
chmod 755 "$HOME/.local/bin/lichat"
cp "$HIER/io.github.veritasx1.LiChat.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/"
cp "$HIER/io.github.veritasx1.LiChat-symbolic.svg" "$HOME/.local/share/icons/hicolor/symbolic/apps/"
cat > "$HOME/.local/share/applications/io.github.veritasx1.LiChat.desktop" <<EOT
[Desktop Entry]
Type=Application
Name=LiChat
GenericName=Messenger
Comment=Ende-zu-Ende-verschlüsselt chatten auf deinem eigenen Server
Exec=$HOME/.local/bin/lichat %u
MimeType=x-scheme-handler/lichat;
Icon=io.github.veritasx1.LiChat
Terminal=false
Categories=Network;InstantMessaging;Chat;GTK;
Keywords=Chat;Nachrichten;Messenger;LiChat;
StartupNotify=true
StartupWMClass=io.github.veritasx1.LiChat
EOT
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
gtk-update-icon-cache -q "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
echo "LiChat ist eingerichtet – im Programm-Menü oder mit „lichat“ im Terminal starten."
