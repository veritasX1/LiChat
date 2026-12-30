#!/usr/bin/env python3
"""Writes shared/texte/faelle.json (4785b820): the fonts for words on a photo or video, and what an area behind them looks like – the same on Ubuntu
and Android. Look at every difference before it is checked in."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "linux"))
from lichat import bilder, schriften  # noqa: E402

ABOUT = ("Texte auf einem Foto oder Video. schriften: in dieser Reihenfolge, die erste gilt am Anfang; datei in shared/schriften mit SHA-256. "
         "flaechen: ohne; voll: in der Farbe des Texts; halb: dieselbe, halb durchsichtig. Mit Fläche sind die Buchstaben weiß oder schwarz (schrift_auf), ohne haben sie die Farbe selbst. "
         "rand: So viel ragt die Fläche an jeder Seite über den Text, als Teil der Schriftgröße; ecke: ihr Radius. Der Rahmen zum Anfassen liegt um die Fläche. "
         "fremde_zeichen: Diese Texte hat nicht jede Schrift, dann zeichnet das System die fehlenden Buchstaben, nie ein leeres Kästchen. "
         "neuer_text: Ein neuer Text, mit seiner Fläche so breit wie „text“, wird auf einem Foto der Breite „foto“ um diesen Faktor kleiner (auf vier Stellen). Wird er später geändert, bleibt die Größe. "
         "Auf ein Video kommt ein durchsichtiges Bild in der Größe des Videos, über jedes Einzelbild gelegt.")

BOARD = ("Text-Status ohne Foto (048a8652). Fläche in Punkten; einheit = kürzere Seite / 160. umbruch: Zeilen höchstens so breit wie dieser Teil der Fläche, an Leerzeichen, "
         "ein zu langes Wort wird geteilt. ausgang: Schriftgröße in Einheiten. Solange der Text höher ist als hoechstens × Höhe, wird er um stufe kleiner. Ohne Rand um die Buchstaben, "
         "anders als auf Fotos. Nur Klassisch, weiß, ohne Fläche, zentriert, in der Mitte und in Ausgangsgröße bleibt es ein Text-Status, alles andere ist ein Bild mit beschreibung.")


def made():
    colours = [*bilder.COLOURS, (255, 149, 0), (175, 82, 222), (128, 128, 128), (148, 148, 148), (150, 150, 150), (0, 255, 255)]
    return {"hinweis": ABOUT,
            "schriften": [{"schluessel": key, "name": name, "datei": file, "sha256": hashlib.sha256((ROOT / "shared/schriften" / file).read_bytes()).hexdigest()} for key, name, file, _ in schriften.ALL],
            "flaechen": [{"schluessel": key, "name": name} for name, key in bilder.GROUNDS], "deckkraft": {"voll": 1, "halb": 0.5},
            "rand": {"seite": 0.35, "oben": 0.1, "ecke": 0.25},
            "schrift_auf": [{"farbe": c, "schrift": schriften.written_on(c)} for c in colours],
            "neuer_text": [{"foto": photo, "text": wide, "faktor": round(bilder.text_factor(wide, photo), 4)} for photo, wide in ((1000, 200), (1000, 940), (1000, 941), (1000, 1880), (720, 3000))],
            "fremde_zeichen": ["Привет, как дела?", "Καλημέρα", "STRAẞE", "Schön 😀", "ÄÖÜ äöü ß é € „so“ – …"],
            "schreibflaeche": {"hinweis": BOARD, "breite": bilder.BOARD[0], "hoehe": bilder.BOARD[1], "umbruch": bilder.BOARD_WIDE, "ausgang": bilder.BOARD_WORDS,
                               "hoechstens": bilder.BOARD_HIGH, "stufe": bilder.SMALLER, "ausrichtungen": [name for name, _key in bilder.ALIGNS]}}


if __name__ == "__main__":
    (ROOT / "shared/texte/faelle.json").write_text(json.dumps(made(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
