"""Writes faelle.json. The expected results stand here by hand; the sums are worked out here, not by the app."""
import hashlib
import json
from pathlib import Path

A, B, C = "0123456789abcdef", "1111111111111111", "00000000000000aa"
NOW, DAY = 1_798_700_000_000, 86_400_000
KEY = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="
ONE, TWO = "aa" * 16, "bb" * 16


def n(mid=A, stand=1000, text="Milch", at=100, **more):
    return {"mid": mid, "at": at, "stand": stand, "text": text, **more}


def file(id=ONE, sha="cd" * 32, **more):
    return {"id": id, "schluessel": KEY, "sha256": sha, "name": "Bild.jpg", "mime": "image/jpeg", "groesse": 5, "art": "bild", **more}


CASES = [      # name, here, gone here, comes, gone there, then, gone then
    ("neu", [], {}, [n()], {}, [n()], {}),
    ("doppelt", [n()], {}, [n()], {}, [n()], {}),
    ("höherer Stand gewinnt", [n()], {}, [n(stand=1001, text="Brot")], {}, [n(stand=1001, text="Brot")], {}),
    ("niedrigerer Stand ändert nichts", [n(stand=1001, text="Brot")], {}, [n()], {}, [n(stand=1001, text="Brot")], {}),
    ("die ganze Notiz zählt: hier Text geändert, dort später eine Reaktion", [n(stand=1005, text="Brot")], {}, [n(stand=1006, reaktion="👍")], {}, [n(stand=1006, reaktion="👍")], {}),
    ("Gleichstand: gelöscht gewinnt", [n(text="Zucker")], {}, [n(geloescht=200)], {}, [n(geloescht=200)], {}),
    ("Gleichstand: gelöscht bleibt gelöscht", [n(geloescht=200)], {}, [n(text="Zucker")], {}, [n(geloescht=200)], {}),
    ("Gleichstand: sonst der größere Text nach UTF-8-Bytes", [n(text="Z")], {}, [n(text="ä")], {}, [n(text="ä")], {}),
    ("Gleichstand: UTF-8-Bytes, nicht UTF-16", [n(text="\uff5a")], {}, [n(text="😀")], {}, [n(text="😀")], {}),
    ("gelöscht", [n()], {}, [n(stand=1001, geloescht=200)], {}, [n(stand=1001, geloescht=200)], {}),
    ("zurückgeholt", [n(stand=1001, geloescht=200)], {}, [n(stand=1002)], {}, [n(stand=1002)], {}),
    ("endgültig weg", [n()], {}, [], {A: 1001}, [], {A: 1001}),
    ("endgültig weg mit demselben Stand (30 Tage um)", [n(stand=1001, geloescht=200)], {}, [], {A: 1001}, [], {A: 1001}),
    ("endgültig weg kommt nicht zurück", [], {A: 1001}, [n(stand=1001)], {}, [], {A: 1001}),
    ("nach dem Vermerk geändert: kommt zurück, der Vermerk fällt weg", [], {A: 1001}, [n(stand=1002)], {}, [n(stand=1002)], {}),
    ("älterer Vermerk nimmt nichts weg", [n(stand=1002)], {}, [], {A: 1001}, [n(stand=1002)], {}),
    ("von zwei Vermerken gilt der höhere", [], {A: 1001}, [], {A: 1005}, [], {A: 1005}),
    ("Reihenfolge: at, dann mid", [n(B)], {}, [n(C), n(A, at=50)], {}, [n(A, at=50), n(C), n(B)], {}),
    ("Unbekanntes fällt weg, die Notiz bleibt", [], {}, [n(neu=1, status="wartet", **{"from": "max"})], {}, [n()], {}),
    ("falsche Art eines Feldes: nur das Feld fällt weg", [], {}, [n(reaktion=5, geloescht="ja", bearbeitet=["alt"])], {}, [n()], {}),
    ("keine Notiz: übergangen, die andere gilt", [], {}, [n("kurz"), n("ab" * 33), n(stand=0), n(stand=True), n(stand=1.5), {"mid": A, "at": 1, "stand": 5}, "Milch", None, n(B)],
     {"kurz": 5, A: "1", C: 0}, [n(B)], {}),
    ("stand bis einen Tag voraus gilt, mehr nicht", [], {}, [n(stand=NOW + DAY), n(B, stand=NOW + DAY + 1)], {C: NOW + DAY + 1}, [n(stand=NOW + DAY)], {}),
    ("Anhang ohne Platz auf dem Server", [], {}, [n(anhang=file(""))], {}, [n(anhang=file(""))], {}),
    ("Anhang nicht wohlgeformt: diese Notiz übergehen", [], {}, [n(anhang=file("../x")), n(B, anhang=file(sha="kurz")), n(C, anhang="Bild"), n("aa", anhang={**file(), "schluessel": "AAAA"})], {}, [], {}),
    ("derselbe Anhang behält seine Kennung, er liegt hier", [n(anhang=file())], {}, [n(stand=1001, text="Brot", anhang=file(TWO))], {}, [n(stand=1001, text="Brot", anhang=file())], {}),
    ("die neue Kennung ist leer: die alte bleibt", [n(anhang=file())], {}, [n(stand=1001, anhang=file(""))], {}, [n(stand=1001, anhang=file())], {}),
    ("hier fehlt die Kennung: sie kommt auch bei gleichem Stand dazu", [n(anhang=file(""))], {}, [n(anhang=file(TWO))], {}, [n(anhang=file(TWO))], {}),
]
SUMS = [
    ("leer", [], {}, ""),
    ("eine", [n()], {}, f"{A}|1000|0"),
    ("gelöscht", [n(geloescht=200)], {}, f"{A}|1000|1"),
    ("endgültig weg zählt wie gelöscht", [], {A: 1000}, f"{A}|1000|1"),
    ("nach mid sortiert, Vermerke dazwischen", [n(B), n(C, stand=7)], {A: 1001}, f"{C}|7|0\n{A}|1001|1\n{B}|1000|0"),
]
both = lambda notes, gone: {"messages": notes, "weg": gone}
Path(__file__).with_name("faelle.json").write_text(json.dumps({
    "hinweis": "„Notiz an mich“ (807d3617): beide Systeme lesen diese Datei. einordnen: was hier ist, was kommt, was danach da ist, in dieser Reihenfolge. jetzt: die Uhr in "
               "Millisekunden. Noch einmal dasselbe einordnen ändert nichts. Jeder nicht leere Anhang hier liegt auch als Datei hier. mid: 1 bis 64 Zeichen aus 0-9 und a-f. "
               "summe: SHA-256 (hex) über die Zeilen mid|stand|g, nach mid sortiert, mit Zeilenumbruch verbunden; g = 1 für gelöscht oder endgültig weg.",
    "jetzt": NOW,
    "einordnen": [{"name": name, "hier": both(here, gone), "kommt": both(come, there), "ergebnis": both(then, away)} for name, here, gone, come, there, then, away in CASES],
    "summe": [{"name": name, **both(notes, gone), "summe": hashlib.sha256(lines.encode()).hexdigest()} for name, notes, gone, lines in SUMS],
}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
