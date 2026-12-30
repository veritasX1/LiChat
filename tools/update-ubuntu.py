#!/usr/bin/env python3
"""Updates für Ubuntu bekannt machen (04a000e4): ubuntu.json und ihre Signatur ubuntu.json.sig neben das Paket legen.

    python3 tools/update-ubuntu.py schluessel <datei>                         einmalig: neues Schlüsselpaar, der geheime Teil in die Datei (0600)
    python3 tools/update-ubuntu.py signieren <paket.tar.gz> <datei> <Satz …>  <Satz …>: was neu ist, je ein Satz

Eine Vorschau (486923f5) erkennt das Werkzeug an „reife“ im Paket: Sie kommt nach ubuntu-vorschau.json, nie nach ubuntu.json.

Der geheime Schlüssel gehört nie ins Repo und nie auf den Server. Der öffentliche steht in linux/lichat/update.py (KEYS). Das Paket muss im
selben Ordner bleiben. Erst das Paket hochladen, dann die .sig und die .json zuletzt."""
import hashlib
import json
import os
import re
import sys
import tarfile
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

# Was LiChat unter Ubuntu braucht, wie auf der Homepage.
PAKETE = ("python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-secret-1 python3-cryptography python3-pil gir1.2-gstreamer-1.0 "
          "gstreamer1.0-plugins-good gstreamer1.0-plugins-bad ffmpeg").split()


def main(args):
    if args[:1] == ["schluessel"] and len(args) == 2:
        key = Ed25519PrivateKey.generate()
        with os.fdopen(os.open(args[1], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(key.private_bytes_raw())
        print("Öffentlicher Schlüssel für KEYS in linux/lichat/update.py:", key.public_key().public_bytes_raw().hex())
        return 0
    if args[:1] != ["signieren"] or len(args) < 4:
        print(__doc__)
        return 2
    package, key = Path(args[1]), Ed25519PrivateKey.from_private_bytes(Path(args[2]).read_bytes())
    with tarfile.open(package) as tar:
        said = json.load(tar.extractfile("lichat/paket.json"))
    grade = said.get("reife", "stabil")
    if grade not in ("stabil", "vorschau"):
        print(f"Im Paket steht der Reifegrad „{grade}“. Veröffentlicht wird nur „stabil“ oder „vorschau“.")
        return 1
    preview = grade == "vorschau"
    if package.name != f"lichat-ubuntu-{said['version']}{'-vorschau' if preview else ''}.tar.gz":
        print(f"Im Paket steht {said['version']} ({grade}), die Datei heißt {package.name}")
        return 1
    known = re.search(r"^KEYS = (\([^)]*\))", (Path(__file__).resolve().parent.parent / "linux/lichat/update.py").read_text(), re.M)[1]
    if key.public_key().public_bytes_raw().hex() not in known:
        print("Achtung: Der öffentliche Schlüssel dazu steht nicht in linux/lichat/update.py. LiChat nimmt dieses Update nicht an.", file=sys.stderr)
    data = package.read_bytes()
    raw = json.dumps({"version": said["version"], "code": said["code"], "reife": grade, "datei": package.name, "groesse": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                      "neu": args[3:], "pakete": PAKETE}, ensure_ascii=False, indent=1).encode()
    name = "ubuntu-vorschau.json" if preview else "ubuntu.json"
    package.with_name(name).write_bytes(raw)
    package.with_name(name + ".sig").write_bytes(key.sign(raw))
    print(f"{name} und {name}.sig für LiChat {said['version']} ({said['code']}) in {package.parent}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
