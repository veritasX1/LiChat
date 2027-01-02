"""Card c462840c: before the Fediverse is switched on, both apps say the same – that one's own server can read along, too.
Run: python3 tests/test_fedi_hinweis.py"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAID = "Nachrichten ins Fediverse sind nicht Ende-zu-Ende-verschlüsselt. Dein Server und der andere Server können sie lesen."


def paragraph(path):
    """The paragraph about being public, as the app shows it."""
    found = re.findall(r"Dein Name und deine Adresse werden öffentlich\.[^\"\\]*", (ROOT / path).read_text(encoding="utf-8"))
    assert len(found) == 1, (path, found)
    return found[0]


ubuntu = paragraph("linux/lichat/fedi_view.py")
android = paragraph("android/app/src/main/java/io/github/veritasx1/lichat/ui/FediView.kt")
assert ubuntu == android, (ubuntu, android)
assert ubuntu.endswith(SAID), ubuntu
print("ok – Fediverse-Hinweis auf beiden Plattformen gleich")
