#!/usr/bin/env python3
"""Das App-Symbol (6b7128dc): zwei verschränkte Sprechblasen, Entwurf 2 von Michelle, von Olaf am 26.12.2026 gewählt.
Erzeugt alle Fassungen für Android, Ubuntu, README und Homepage aus denselben Maßen:

    python3 tools/symbol.py

Oben liegt die helle Blase über der orangen, unten umgekehrt. Die schmale Fuge an den Kreuzungen ist wirklich ausgespart
(kein Strich in der Grundfarbe): Vorder- und Hintergrund des Android-Symbols dürfen sich gegeneinander verschieben."""

import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "android/app/src/main/res"
KORALLE, CREME, PFLAUME, BEERE = "#FF7A59", "#FFE3C2", "#3B1F47", "#5A2A6B"        # Android: hell Beere, dunkel Pflaume
R, HALB = 16, 3.5                      # Kreis der Blase, halbe Strichbreite
AX, BX, Y = 43.8, 64.2, 53.6           # Mitten im 108er Raster
ZIPFEL_A = "M31.4,63.1L28.4,76.2L42.6,71.2Z"
ZIPFEL_B = "M76.6,63.1L79.6,76.2L65.4,71.2Z"


def schnitt(ra, rb, oben):
    """Der Schnittpunkt der Kreise um A (Radius ra) und um B (Radius rb), oben oder unten."""
    d = BX - AX
    x = (d * d + ra * ra - rb * rb) / (2 * d)
    h = math.sqrt(ra * ra - x * x)
    return AX + x, Y - h if oben else Y + h


def ring(oben, luft):
    """Der Umriss des Rings, der an der oberen (A) bzw. unteren (B) Kreuzung ausgespart ist. B ist A um die Mitte gedreht."""
    aussen, innen, nah, fern = R + HALB, R - HALB, R - HALB - luft, R + HALB + luft
    ecken = [schnitt(aussen, nah, True), schnitt(innen, nah, True), schnitt(innen, fern, True), schnitt(aussen, fern, True)]
    if not oben:
        ecken = [(AX + BX - x, 2 * Y - y) for x, y in ecken]
    p = [f"{x:.2f},{y:.2f}" for x, y in ecken]
    return (f"M{p[0]}A{aussen:g},{aussen:g} 0 1 1 {p[3]}A{fern:g},{fern:g} 0 0 0 {p[2]}"
            f"A{innen:g},{innen:g} 0 1 0 {p[1]}A{nah:g},{nah:g} 0 0 1 {p[0]}Z")


def formen(luft, a, b):
    return [(ring(True, luft), a, False), (ZIPFEL_A, a, True), (ring(False, luft), b, False), (ZIPFEL_B, b, True)]


def svg_formen(teile):
    return "".join(f'<path fill="{f}" d="{d}"' + (f' stroke="{f}" stroke-width="1.6" stroke-linejoin="round"' if z else "") + "/>"
                   for d, f, z in teile)


def android(teile, groesse="108dp", gruppe=""):
    zeilen = [f'    <path android:fillColor="{f}" android:pathData="{d}"'
              + (f' android:strokeColor="{f}" android:strokeWidth="1.6" android:strokeLineJoin="round"' if z else "") + " />"
              for d, f, z in teile]
    if gruppe:
        zeilen = [f"    <group {gruppe}>"] + ["    " + z for z in zeilen] + ["    </group>"]
    return (f'<!-- erzeugt von tools/symbol.py -->\n<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="{groesse}"'
            f' android:height="{groesse}"\n    android:viewportWidth="108" android:viewportHeight="108">\n' + "\n".join(zeilen) + "\n</vector>\n")


def main():
    farbig, einfarbig = formen(1.5, KORALLE, CREME), formen(2, "#FFFFFF", "#FFFFFF")
    (RES / "drawable/ic_launcher_foreground.xml").write_text(android(farbig))
    (RES / "drawable/ic_launcher_monochrome.xml").write_text(android(einfarbig))
    # 24 dp in der Statuszeile: das Motiv füllt die Fläche, breitere Fugen
    (RES / "drawable/ic_stat_lichat.xml").write_text(android(formen(2.4, "#FFFFFF", "#FFFFFF"), "24dp",
        'android:scaleX="1.75" android:scaleY="1.75" android:pivotX="54" android:pivotY="54.5"'))
    kopf = '<?xml version="1.0" encoding="utf-8"?>\n<!-- erzeugt von tools/symbol.py -->\n<resources>\n'
    (RES / "values/ic_launcher_background.xml").write_text(
        kopf + f'    <color name="symbol_beere">{BEERE}</color>\n    <color name="symbol_pflaume">{PFLAUME}</color>\n'
        '    <color name="ic_launcher_background">@color/symbol_beere</color>\n</resources>\n')
    (RES / "values-night/ic_launcher_background.xml").write_text(kopf + '    <color name="ic_launcher_background">@color/symbol_pflaume</color>\n</resources>\n')
    symbol = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="14 14 80 80" width="128" height="128">\n  <!-- LiChat, erzeugt von tools/symbol.py -->\n'
              f'  <rect x="18" y="18" width="72" height="72" rx="16" fill="{PFLAUME}"/>\n  {svg_formen(farbig)}\n</svg>\n')
    for ziel in ("linux/io.github.veritasx1.LiChat.svg", "docs/bilder/symbol.svg", "homepage/lichat.svg"):
        (ROOT / ziel).write_text(symbol)
    (ROOT / "linux/io.github.veritasx1.LiChat-symbolic.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="21 21 66 66" width="16" height="16">{svg_formen(formen(2.4, "#241f31", "#241f31"))}</svg>\n')


if __name__ == "__main__":
    main()
