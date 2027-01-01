#!/usr/bin/env python3
"""docs/NEUIGKEITEN.md out of what each release said (7bf2ecb0): python3 tools/neuigkeiten.py [new version, its text file, YYYY-MM-DD]

Without arguments: the releases on GitHub, word for word. With them: also the one that is about to come out, before it is there.
Only headings are made here; where to download and the checksums stay with the release.
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

MONTHS = "Januar Februar März April Mai Juni Juli August September Oktober November Dezember".split()
TARGET = Path(__file__).resolve().parent.parent / "docs" / "NEUIGKEITEN.md"
PLACES = re.compile(r"SHA-?256|^Dateien:$|^- `[^`]*\.(apk|tar\.gz)`|^Auch zum Herunterladen|gebaut aus Commit")          # where to get it
HEAD = """# LiChat – Neuigkeiten je Fassung

Hier steht zu jeder veröffentlichten Fassung, was neu war und was behoben wurde, das Neueste zuerst. Es sind die Texte, die auch bei der Fassung selbst auf [GitHub](https://github.com/veritasX1/LiChat/releases) stehen. Fassungsnummern, die fehlen, haben wir nur intern gebaut.
"""


def day(date):
    year, month, number = date.split("-")
    return f"{int(number)}. {MONTHS[int(month) - 1]} {year}"


def body(text):
    """Without downloads and checksums; headings one below ours."""
    parts = re.split(r"\n(?=\*\*[^*\n]+\*\*\s*\n|#+ )", "\n" + text.replace("\r\n", "\n"))
    kept = [p for p in parts if not re.match(r"\s*(\*\*|#+ )(Downloads?|Dateien zum Laden|Prüfsummen?|Laden)\b", p)]
    lines = [re.sub(r"^#+ ", "### ", line).rstrip() for line in "\n".join(kept).strip().split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line for line in lines if not PLACES.search(line))).strip()


def page(releases):
    """[(version, date, text)], the newest first."""
    return HEAD + "".join(f"\n## {version} – {day(date)}\n\n{body(text) or 'Zu dieser Fassung gibt es keine Beschreibung.'}\n" for version, date, text in releases)


def number(version):
    return [int(n) for n in version.split(".")]


def main(args):
    with urllib.request.urlopen("https://api.github.com/repos/veritasX1/LiChat/releases?per_page=100", timeout=30) as answer:
        found = [(r["tag_name"].lstrip("v"), r["published_at"][:10], r["body"] or "") for r in json.load(answer) if not r["draft"]]
    if args:
        version, file, date = args
        found = [r for r in found if r[0] != version] + [(version, date, Path(file).read_text())]
    TARGET.write_text(page(sorted(found, key=lambda r: number(r[0]), reverse=True)))
    print(len(found), "Fassungen →", TARGET)


if __name__ == "__main__":
    main(sys.argv[1:])
