#!/usr/bin/env python3
"""Writes shared/gruppenlink/faelle.json (34cf8ab6): links into a group and requests to be let in, good and broken ones. Invented people."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "linux"))
from lichat.account import Account, b64  # noqa: E402
from lichat.gruppenlink import asked, pack  # noqa: E402

KEY, VALUE = b64(bytes(range(32))), b64(bytes(range(16)))
LINK = {"v": 1, "id": "0123456789abcdef", "gruppe": "Kegeln", "von": "erika@a.example", "server": "https://a.example", "fp": "a" * 32, "konto": "b" * 32,
        "zustell": "c" * 64, "key": KEY, "wert": VALUE}
ASK = {"t": "beitritt", "wert": VALUE, "name": "lena@b.example", "anzeige": "Lena Mustermann", "fp": "a" * 32, "konto": "b" * 32, "zustell": "c" * 64, "siegel": b64(bytes(96))}
PAGE = "https://a.example/g#"


def without(what, *keys):
    return {k: v for k, v in what.items() if k not in keys}


def link(**more):
    return PAGE + pack({**LINK, **more})


LINKS = [
    ("ganz", link()), ("aus dem QR-Code", "lichat://gruppe?d=" + pack(LINK)), ("Server ohne Verbund", PAGE + pack({**without(LINK, "zustell", "konto"), "von": "erika"})),
    ("Unbekanntes bleibt weg", link(neu=1)), ("Gruppenname in einer Zeile, ohne Zeichen, die die Schrift umdrehen", link(gruppe="Kegeln\n\u202eabend  heute")),
    ("Gruppenname zu lang", link(gruppe="g" * 100)), ("ohne Gruppennamen", link(gruppe="")), ("Leerzeichen außen", "  " + link() + "\n"),
    ("neuere Fassung", link(v=2)), ("Fassung ist ein Wahrheitswert", link(v=True)), ("abgeschnitten", link()[:-9]), ("ohne Schlüssel", PAGE + pack(without(LINK, "key"))),
    ("Schlüssel zu kurz", link(key=VALUE)), ("Wert zu lang", link(wert=KEY)), ("Fingerabdruck groß geschrieben", link(fp="A" * 32)), ("Konto kaputt", link(konto="x")),
    ("Name mit Leerzeichen", link(von="erika m")), ("Server ohne http", link(server="file:///etc")), ("Gruppenname ist eine Zahl", link(gruppe=5)),
    ("eine Liste", PAGE + pack([LINK, LINK])), ("fremdes Zeichen", link() + "%20"), ("leer", PAGE)]
ASKED = [
    ("ganz", ASK), ("Server ohne Verbund", {**without(ASK, "zustell", "konto"), "name": "lena"}), ("ohne Anzeigenamen", without(ASK, "anzeige")),
    ("Anzeigename mit @ und Zeilenende", {**ASK, "anzeige": "max@b.example\nLena"}), ("Anzeigename zu lang, kein Emoji zerschnitten", {**ASK, "anzeige": "😀" * 50}),
    ("Anzeigename ist eine Zahl", {**ASK, "anzeige": 5}), ("Unbekanntes bleibt weg", {**ASK, "neu": 1}), ("ohne Unterschrift", without(ASK, "siegel")),
    ("ohne Wert", without(ASK, "wert")), ("andere Art", {**ASK, "t": "anfrage"}), ("Name groß geschrieben", {**ASK, "name": "Lena"}),
    ("Zustellschlüssel groß geschrieben", {**ASK, "zustell": "C" * 64}), ("ohne Fingerabdruck", without(ASK, "fp")), ("eine Liste", [ASK]), ("null", None)]


def read(text):
    found = Account.parse_link(text)
    return found and without(found, "art")


NOTE = ("Link in eine Gruppe (34cf8ab6, docs/GRUPPEN.md), beide Systeme lesen diese Datei. links: steht_drin ist, was LiChat daraus liest, null heißt: kein Link. "
        "bitten: der Inhalt der verschlossenen Bitte, gelesen: null heißt, LiChat übergeht sie. Längen in Zeichen (Codepoints): Gruppenname 80, Anzeigename 40. "
        "Erzeugt mit tools/gruppenlink-faelle.py.")
(ROOT / "shared/gruppenlink").mkdir(exist_ok=True)
(ROOT / "shared/gruppenlink/faelle.json").write_text(json.dumps(
    {"hinweis": NOTE, "links": [{"name": n, "link": t, "steht_drin": read(t)} for n, t in LINKS],
     "bitten": [{"name": n, "bitte": a, "gelesen": asked(a)} for n, a in ASKED]}, ensure_ascii=False, indent=1) + "\n")
