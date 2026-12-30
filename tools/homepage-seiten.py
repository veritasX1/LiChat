#!/usr/bin/env python3
"""Hilfe, Server-Anleitung und Transparenzbericht für die Homepage – aus docs/*.md erzeugt (eine Quelle für Repo und
Seite): homepage/hilfe.html, server.html, transparenz.html, pruefbericht.html, sicherheit.html. Links zwischen den Dokumenten zeigen auf die Seiten."""

import html
import re
from pathlib import Path

import markdown

HIER = Path(__file__).resolve().parent.parent
SEITEN = [("HILFE.md", "hilfe.html", "LiChat – Hilfe", "Hilfe"),
          ("SERVER.md", "server.html", "Eigener LiChat-Server – Schritt für Schritt", "Eigener Server"),
          ("TRANSPARENZ-1.0.md", "transparenz.html", "LiChat 1.0 – Transparenzbericht", "Transparenzbericht"),
          ("PRUEFBERICHT.md", "pruefbericht.html", "LiChat – Prüfbericht", "Prüfbericht"),
          ("SICHERHEITSHINWEISE.md", "sicherheit.html", "LiChat – Sicherheit", "Sicherheit")]
MELDEN = "https://github.com/veritasX1/LiChat/security/advisories/new"
LINKS = {"HILFE.md": "hilfe.html", "SERVER.md": "server.html", "TRANSPARENZ-1.0.md": "transparenz.html",
         "PRUEFBERICHT.md": "pruefbericht.html", "SICHERHEITSHINWEISE.md": "sicherheit.html",
         "ARCHITEKTUR.md": "https://github.com/veritasX1/LiChat/blob/main/docs/ARCHITEKTUR.md"}

KOPF = """<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{titel}</title>
<link rel="icon" href="lichat.svg" type="image/svg+xml">
<link rel="stylesheet" href="site.css">
</head>
<body>
<header class="nav">
  <div class="wrap">
    <a class="brand" href="./"><img src="lichat.svg" alt="">LiChat</a>
    <nav class="links">
      <a href="./">Start</a>
      <a href="rundgang.html">Im Detail</a>
      <a href="hilfe.html"{h}>Hilfe</a>
      <a href="server.html"{s}>Eigener Server</a>
      <a href="transparenz.html"{t}>Transparenz</a>
      <a href="pruefbericht.html"{p}>Prüfbericht</a>
      <a href="sicherheit.html"{m}>Sicherheit</a>
      <a href="fahrplan.html">Fahrplan</a>
      <a href="https://github.com/veritasX1/LiChat">GitHub</a>
    </nav>
    <a class="btn small cta" href="./#laden">Laden</a>
  </div>
</header>
<main>
<div class="wrap docs">
  <nav class="toc">
{inhalt}
  </nav>
  <article>
{text}
  </article>
</div>
</main>
<footer>
  <div class="wrap made">
    <img src="lichat.svg" alt="" width="34" height="34">
    <p>Ein privates, nichtkommerzielles Projekt von LiSoftware aus Schleswig-Holstein.</p>
  </div>
</footer>
<script src="site.js"></script>
</body>
</html>
"""


def ersetzt(text, alt, neu):
    assert text.count(alt) == 1, (alt, text.count(alt))
    return text.replace(alt, neu)


def sicherheit(hinweise):
    """Die Seite „Sicherheit“: die Hinweise, dahinter der Meldeweg aus SECURITY.md statt des kurzen Absatzes."""
    weg = (HIER / "SECURITY.md").read_text().partition("## So meldest du sie\n")[2]
    assert weg
    weg = ersetzt(weg, MELDEN, f"[{MELDEN.removeprefix('https://')}]({MELDEN})")
    weg = ersetzt(weg, "Danach steht sie in den [Sicherheitshinweisen](docs/SICHERHEITSHINWEISE.md).", "Danach steht sie oben auf dieser Seite.")
    weg = ersetzt(ersetzt(weg, "stehen dort zuerst", "stehen hier zuerst"), "nennen wir dort deinen Namen", "nennen wir hier deinen Namen")
    weg = ersetzt(weg, "[SERVER.md](docs/SERVER.md)", "[Eigener Server](server.html)").replace("\n## ", "\n### ")
    vorn = ersetzt(hinweise, "# LiChat – Sicherheitshinweise", "# LiChat – Sicherheit").partition("## Eine Lücke melden")[0]
    return vorn + "## Eine Lücke melden\n\nDu hast eine Sicherheitslücke in LiChat gefunden? Danke, dass du sie uns meldest.\n\n" + weg


def seite(quelle, ziel, titel, name):
    md = (HIER / "docs" / quelle).read_text()
    if ziel == "sicherheit.html":
        md = sicherheit(md)
    if ziel == "pruefbericht.html":
        md = ersetzt(md, f"[Melde sie vertraulich]({MELDEN}).", "[So meldest du sie vertraulich](sicherheit.html#eine-lucke-melden).")
    for alt, neu in LINKS.items():
        md = md.replace(f"({alt})", f"({neu})")
    text = markdown.markdown(md, extensions=["tables", "fenced_code", "toc"])
    # sections between the h2 headings, like the other Li pages
    teile = re.split(r"(?=<h2 id=)", text)
    text = teile[0] + "".join(f"<section>{t}</section>" for t in teile[1:])
    inhalt = "\n".join(f'    <a href="#{a}">{re.sub("<[^>]+>", "", b)}</a>' for a, b in re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', text))
    aktiv = ' aria-current="page"'
    (HIER / "homepage" / ziel).write_text(KOPF.format(titel=html.escape(titel), inhalt=inhalt, text=text,
                                                     h=aktiv if ziel == "hilfe.html" else "", s=aktiv if ziel == "server.html" else "",
                                                     t=aktiv if ziel == "transparenz.html" else "",
                                                     p=aktiv if ziel == "pruefbericht.html" else "", m=aktiv if ziel == "sicherheit.html" else ""))
    print(ziel)


for args in SEITEN:
    seite(*args)
