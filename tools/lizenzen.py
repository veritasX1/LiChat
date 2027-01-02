#!/usr/bin/env python3
"""Baut shared/lizenzen/LIZENZEN-DRITTER.txt: was LiChat an fremden Bestandteilen mitliefert, je mit Lizenz und Text. Die App zeigt diese Datei unter Einstellungen › Lizenzen (Lizenzen.kt), Ubuntu unter „Über LiChat“ (161e53c3).

    python3 tools/lizenzen.py

Kern: aus core/Cargo.lock, die Texte aus den Paketen selbst (~/.cargo/registry). Android: tools/lizenzen/android.txt, die Liste
der Release-Fassung (release-artifact-dependencies.xml nach assembleRelease). Was seinen Text nicht mitbringt, liegt in tools/lizenzen.
Unbekanntes bricht ab: eine neue Bibliothek soll nicht still fehlen."""

import html
import json
import os
import re
import subprocess
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "tools" / "lizenzen"
LINE = "=" * 78
ANDROID = [          # Anfang des Namens, Lizenz, Text
    ("androidx.", "Apache-2.0", "apache-2.0.txt"), ("com.airbnb.android:lottie", "Apache-2.0", "apache-2.0.txt"),
    ("com.google.auto.value:", "Apache-2.0", "apache-2.0.txt"), ("com.google.guava:", "Apache-2.0", "apache-2.0.txt"),
    ("com.google.zxing:", "Apache-2.0", "apache-2.0.txt"), ("com.squareup.okio:", "Apache-2.0", "apache-2.0.txt"),
    ("net.java.dev.jna:", "Apache-2.0 (wahlweise LGPL-2.1-or-later)", "apache-2.0.txt"),
    ("org.jetbrains", "Apache-2.0", "apache-2.0.txt"), ("org.jspecify:", "Apache-2.0", "apache-2.0.txt"), ("io.github.webrtc-sdk:android", "BSD-3-Clause, SDK: MIT", "WebRTC"),
]
OWN = {"openmls": "openmls.txt", "hpke-rs": "mpl-2.0.txt", "uniffi": "mpl-2.0.txt", "libcrux": "apache-2.0.txt", "hax-lib": "apache-2.0.txt"}          # ohne Text im Paket


def crates():
    """Was in den Kern hineinkommt, für Android und Ubuntu zusammen; nur zum Bauen Gebrauchtes nicht."""
    found = {}
    for target, feature in (("aarch64-linux-android", "mobile"), ("x86_64-unknown-linux-gnu", "python")):
        said = json.loads(subprocess.run(["cargo", "metadata", "--offline", "--locked", "--features", feature, "--format-version", "1", "--filter-platform", target,
                                          "--manifest-path", str(ROOT / "core" / "Cargo.toml")], check=True, capture_output=True, text=True).stdout)
        packages, nodes = {p["id"]: p for p in said["packages"]}, {n["id"]: n for n in said["resolve"]["nodes"]}
        open_, seen = [said["resolve"]["root"]], set()
        while open_:
            at = open_.pop()
            if at in seen:
                continue
            seen.add(at)
            open_ += [d["pkg"] for d in nodes[at]["deps"] if any(k["kind"] is None for k in d["dep_kinds"])]
        found.update({(packages[i]["name"], packages[i]["version"]): packages[i] for i in seen if i != said["resolve"]["root"]})
    return [found[k] for k in sorted(found)]


def texts_of(crate):
    folder = Path(crate["manifest_path"]).parent
    own = [folder / f for f in sorted(os.listdir(folder)) if re.match(r"(LICEN[SC]E|COPYING|NOTICE|UNLICENSE|COPYRIGHT)", f, re.I) and (folder / f).is_file()]
    if own:
        return [f.read_text("utf-8", "replace") for f in own]
    for start, text in OWN.items():
        if crate["name"].startswith(start):
            return [(HERE / text).read_text("utf-8")]
    raise SystemExit(f"Kein Lizenztext: {crate['name']} {crate['version']} ({crate['license']})")


def main():
    texts = OrderedDict()          # ohne Umbrüche verglichen -> (Text, wer)

    def add(text, who):
        texts.setdefault(re.sub(r"\W+", " ", text).strip().lower(), (text.strip("\n"), []))[1].append(who)

    rows = []
    for c in crates():
        rows.append(f"  {c['name']} {c['version']} – {c['license']}" + (f" – {c['repository']}" if c.get("repository") else ""))
        for t in texts_of(c):
            add(t, f"{c['name']} {c['version']}")
    android = []
    for line in (HERE / "android.txt").read_text().split():
        name, version = line.rsplit(":", 1)
        kind = next((k for k in ANDROID if name.startswith(k[0])), None) or exit(f"Keine Lizenz eingetragen: {line}")
        android.append(f"  {name} {version} – {kind[1]}")
        if kind[2] != "WebRTC":
            add((HERE / kind[2]).read_text("utf-8"), f"{name} {version}")
    add((HERE / "libyuv.txt").read_text("utf-8"), "libyuv (in androidx.camera:camera-core)")
    add((ROOT / "core" / "ggwave" / "LICENSE").read_text("utf-8"), "ggwave")
    add((ROOT / "core" / "ggwave" / "src" / "reed-solomon" / "LICENSE").read_text("utf-8"), "Reed-Solomon (in ggwave)")
    code = (ROOT / "linux" / "lichat" / "qrcodegen.py").read_text("utf-8")
    add("\n".join(z[2:] for z in code.split("\nfrom ")[0].splitlines()), "QR Code generator library (Ubuntu)")
    std = json.loads((HERE / "rust" / "standardbibliothek.json").read_text("utf-8"))          # aus share/doc/rust/COPYRIGHT-library.html
    add("Copyright:\n" + "\n".join("  " + n for n in std["urheber"]) + "\n\n" + std["mit"], "Rust-Standardbibliothek")
    for text, who in std["texte"]:
        for w in who:
            add(text, f"{w} (Rust-Standardbibliothek)")
    fonts = []
    for f in sorted((ROOT / "shared" / "schriften").glob("*-lizenz.txt")):
        t = f.read_text("utf-8")
        fonts.append(f"  {f.name.removesuffix('-lizenz.txt')} – OFL-1.1 – {t.strip().splitlines()[0]}")
        add(t, f"Schrift {f.name.removesuffix('-lizenz.txt')}")
    material = (ROOT.parent / "LiMaterial" / "NOTICE").read_text("utf-8")
    webrtc = next(HERE.glob("webrtc-*.md"))

    out = ["LiChat – fremde Bestandteile und ihre Lizenzen", "",
           "LiChat selbst steht unter der GNU General Public License, Version 3 (Datei LICENSE). Es enthält die unten genannten Bestandteile.",
           "Erst kommt die Übersicht, danach stehen die Lizenztexte im Wortlaut. Die Texte sind meist englisch, so wie ihre Urheber sie veröffentlicht haben.",
           "Unter Ubuntu benutzt LiChat außerdem Pakete des Systems (Python, GTK, libadwaita, GStreamer). Sie werden nicht mitgeliefert.", "",
           "ANDROID-APP", *android, "", "SCHRIFTEN (Android und Ubuntu)", *fonts, "", "OBERFLÄCHE (Android)", "  LiMaterial – GPL-3.0-or-later, mit Teilen unter MIT und Apache-2.0 (Text unten)", "",
           "NUR UBUNTU", "  QR Code generator library, Project Nayuki – MIT – https://www.nayuki.io/page/qr-code-generator-library", "",
           "KERN (Android und Ubuntu)", "  Rust-Standardbibliothek – MIT OR Apache-2.0 – https://github.com/rust-lang/rust",
           "  ggwave – MIT – https://github.com/ggerganov/ggwave", "  Reed-Solomon (in ggwave) – MIT – https://github.com/mersinvald/Reed-Solomon", *rows, "", LINE, "LIZENZTEXTE", LINE, ""]
    for text, who in texts.values():
        out += ["Gilt für: " + ", ".join(dict.fromkeys(who)), "", text, "", LINE, ""]
    out += ["Gilt für: LiMaterial", "", material.strip("\n"), "", LINE, "",
            "Gilt für: WebRTC in io.github.webrtc-sdk:android. Zuerst das SDK, dann die Patentzusage, dann WebRTC mit allen Bestandteilen.", "",
            (HERE / "webrtcsdk.txt").read_text("utf-8").strip("\n"), "", LINE, "", (HERE / "webrtc-patents.txt").read_text("utf-8").strip("\n"), "", LINE, "",
            html.unescape(webrtc.read_text("utf-8")).strip("\n"), ""]
    (ROOT / "shared" / "lizenzen" / "LIZENZEN-DRITTER.txt").write_text("\n".join(out), "utf-8")
    print(f"{len(rows)} Rust-Pakete, {len(android)} Android-Bibliotheken, {len(fonts)} Schriften, {len(texts)} verschiedene Texte")


main()
