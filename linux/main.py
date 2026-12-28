#!/usr/bin/env python3
"""LiChat für Ubuntu starten:  python3 main.py

Updates (04a000e4) kommen je in einen eigenen Ordner daneben, „fassungen/<Nummer>“. Hier wird die neueste genommen, die läuft: Startet eine
nicht, gilt wieder die davor. Nur die Standardbibliothek, denn diese Datei muss auch dann laufen, wenn eine neue Fassung kaputt ist.

Was zwischen ihr und den Fassungen (lichat/update.py) fest bleibt, in jedem Ordner einer Fassung:
    paket.json   {"version", "code"}; die höchste code gilt, die hier ausgepackte eingeschlossen
    startet      ein Zeichen je Start, der noch nicht bis zum Fenster kam; die Fassung löscht es, sobald das Fenster steht
    kaputt       startet nicht, wird nicht mehr genommen
    bleibt       lief schon einmal oder hat das Konto umgeschrieben: ab da nie mehr zurück zu einer älteren"""

import json
import os
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRIES = 2            # so often a version may begin without getting as far as its window (the computer was switched off just then)


def number(folder):
    """The version's number in paket.json; 0: not a package (the Git folder)."""
    try:
        code = json.loads((folder / "paket.json").read_text())["code"]
        return code if type(code) is int else 0
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def begun(folder):
    try:
        return (folder / "startet").stat().st_size
    except OSError:
        return 0


def choose(here=HERE):
    """The folder with the newest version that works."""
    best = here
    if here.parent.name == "fassungen":
        return here
    try:
        others = [f for f in (here / "fassungen").iterdir() if f.name.isdigit()]
    except OSError:
        return here
    for folder in others:
        if number(folder) == int(folder.name) > number(best):
            if (folder / "bleibt").exists():
                best = folder
            elif (folder / "kaputt").exists():
                continue
            elif begun(folder) >= TRIES:
                broken(folder)
            else:
                best = folder
    return best


def broken(folder):
    try:
        (folder / "kaputt").write_text("neu")
    except OSError:
        pass


def main():
    if "--probe" in sys.argv:
        from lichat.update import probe
        return probe()
    folder = choose()
    if folder == HERE or (folder / "bleibt").exists() or not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        sys.path.insert(0, str(folder))
        from lichat.app import main as run
        return run(sys.argv)
    # „startet“ goes as soon as the window stands (update.well)
    try:
        with open(folder / "startet", "ab") as mark:
            mark.write(b".")
    except OSError:
        pass
    sys.path.insert(0, str(folder))
    code = 1
    try:
        from lichat.app import main as run
        code = run(sys.argv)
    except Exception:
        traceback.print_exc()
        if not begun(folder) or (folder / "bleibt").exists():
            raise
    if begun(folder) and not (folder / "bleibt").exists():
        broken(folder)
        os.execv(sys.executable, [sys.executable, str(HERE / "main.py"), *sys.argv[1:]])
    return code


if __name__ == "__main__":
    sys.exit(main())
