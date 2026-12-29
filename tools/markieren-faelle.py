#!/usr/bin/env python3
"""Writes shared/markieren/faelle.json (dfac119b): how marks on a photo are met, taken by their handles, turned and cropped – the same on Ubuntu and
Android. Look at every difference before it is checked in."""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "linux"))
from PIL import Image  # noqa: E402

from lichat import bilder  # noqa: E402

COLOUR = (0, 0, 0)
STICKER = Image.new("RGBA", (40, 20))
ABOUT = ("Elemente auf einem Foto, in Punkten des Fotos, Winkel im Bogenmaß im Uhrzeigersinn, Zahlen auf drei Stellen gerundet. Foto: 1200 × 800, „einheit“ ist eine "
         "Linienbreite. strich: punkte, breite. form: art, a, b, breite. platz: steht für alles, was gesetzt wird (Text, Emoji, Sticker, Unterschrift): mitte, groesse; "
         "in diesen Fällen halb so hoch wie breit. lupe: mitte, groesse, rund. elemente: für alle Fälle, spätere liegen weiter vorne. "
         "treffer: Nummer des Elements beim Auswählen an dieser Stelle; schnell: beim kurzen Tipp mit einem Stift (keine Striche, keine leere Mitte); gesetzt: mit einem "
         "Werkzeug, das etwas setzt. griffe: Ein Griff wird bei „von“ gefasst und nach „nach“ gezogen, gerechnet wird immer vom Element vor dem Ziehen. "
         "klein und gross: Grenzen für die längere Seite. schritt: Knopf „Größer“ oder „Kleiner“. foto_drehen: eine Vierteldrehung nach rechts. "
         "einruecken: Ein neuer Text, ein Emoji oder eine Lupe wird „bei“ gesetzt, halb: halbe Breite und Höhe; danach: die Mitte, bei der alles auf dem Foto liegt. "
         "zuschneiden: links, oben, rechts, unten; danach zählen die Punkte vom neuen Rand.")


def marks():
    return [bilder.Shape("rechteck", (100, 100), (500, 400), COLOUR, 8), bilder.Stroke([(150, 200), (300, 250), (450, 200)], COLOUR, 10),
            bilder.Shape("kreis", (600, 100), (1000, 300), COLOUR, 8, 0.5), bilder.Shape("pfeil", (600, 700), (900, 500), COLOUR, 8),
            bilder.Shape("linie", (100, 700), (500, 700), COLOUR, 8), bilder.Shape("sprechblase", (950, 450), (1150, 600), COLOUR, 8),
            bilder.Sticker(STICKER, (300, 550), 200, 0.3), bilder.Lens((800, 200), 160), bilder.Stroke([(700, 420), (780, 380)], COLOUR, 12, angle=1.0)]


def told(mark):
    if isinstance(mark, bilder.Stroke):
        out = {"typ": "strich", "punkte": mark.points, "breite": mark.width}
    elif isinstance(mark, bilder.Shape):
        out = {"typ": "form", "art": mark.kind, "a": mark.a, "b": mark.b, "breite": mark.width}
    else:
        out = {"typ": "lupe" if isinstance(mark, bilder.Lens) else "platz", "mitte": mark.at, "groesse": mark.size}
    return rounded({**out, "winkel": mark.angle})


def rounded(value):
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [rounded(v) for v in value]
    return round(float(value), 3) + 0.0 if isinstance(value, (int, float)) and not isinstance(value, bool) else value


def made():
    d = bilder.Drawing(Image.new("RGB", (1200, 800), "white"))
    d.marks = every = marks()
    small, large = d.unit * 4, 2 * max(d.picture.size)
    quick = (bilder.Shape,) + bilder.PLACED
    places = [(300, 250), (300, 102), (300, 330), (110, 90), (80, 80), (800, 200), (650, 100), (750, 600), (780, 640), (300, 705), (300, 740), (1050, 520), (948, 520), (300, 550),
              (390, 590), (390, 505), (740, 400), (700, 420), (1190, 10)]
    hits = [{"bei": rounded(p), "treffer": d.movable(*p), "schnell": d.movable(*p, kinds=quick, hollow=False), "gesetzt": d.movable(*p, kinds=bilder.PLACED)} for p in places]
    pulls = []
    for index, mark in enumerate(every):
        for name, first in bilder.handles(mark).items():
            (x, y), way = bilder.middle(mark), [(first[0] + 60, first[1] + 25), (first[0] - 1000, first[1] - 900)]
            if name == "ecke":
                level = round(mark.angle / (math.pi / 2)) * math.pi / 2 - mark.angle
                way += [bilder.around(first, (x, y), level + off, 1.25) for off in (0.05, -0.05, 0.07, math.pi / 2 + 0.03)] + [bilder.around(first, (x, y), 0.4, 40)]
            elif mark.kind == "linie":
                way += [(first[0] + 40, first[1] + 5)]
            for point in way:
                first, point = tuple(rounded(first)), tuple(rounded(point))
                pulls.append({"element": index, "griff": name, "von": rounded(first), "nach": rounded(point), "danach": told(bilder.pulled(mark, name, first, point, small, large))})
    area = (120, 80, 1000, 640)
    return {"hinweis": ABOUT, "foto": [1200, 800], "einheit": rounded(d.unit), "klein": rounded(small), "gross": rounded(large), "einrasten": bilder.SNAP, "elemente": [told(m) for m in every],
            "treffer": hits, "griffstellen": [rounded(bilder.handles(m)) for m in every], "griffe": pulls,
            "schritt": [{"element": n, "faktor": f, "danach": told(bilder.reshaped(m, f, 0, small, large))} for n, m in enumerate(every) for f in (1.2, 1 / 1.2)],
            "foto_drehen": [told(bilder.with_the_photo(m, 800)) for m in every],
            "einruecken": [{"bei": bei, "halb": halb, "danach": danach} for bei, halb, danach in (
                ([600, 400], [100, 40], [600, 400]), ([600, -10], [100, 40], [600, 40]), ([20, 795], [100, 40], [100, 760]), ([1190, 400], [100, 40], [1100, 400]),
                ([300, 200], [700, 40], [600, 200]), ([300, 20], [700, 500], [600, 400]), ([100, 40], [100, 40], [100, 40]))],
            "zuschneiden": {"bereich": rounded(area), "danach": [told(bilder.moved(m, -area[0], -area[1])) for m in every]}}


if __name__ == "__main__":
    # one case per line, so that a difference can be read
    lines = [f' "{key}": ' + ("[\n  " + ",\n  ".join(json.dumps(v, ensure_ascii=False) for v in value) + "]" if isinstance(value, list) and value and isinstance(value[0], dict)
                              else json.dumps(value, ensure_ascii=False)) for key, value in made().items()]
    (ROOT / "shared/markieren").mkdir(exist_ok=True)
    (ROOT / "shared/markieren/faelle.json").write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")
