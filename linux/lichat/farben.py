"""Darstellung (card e18e7a37): LiChat's colours. shared/farben/farben.json holds the combinations, the same file as on
Android – LiChat's own seven and the palettes of the terminal Ptyxis (GPL-3+). Blau has no values there: it is the look
LiChat always had. What the file does not name (sidebar, dialogs, quieter text) is mixed here, as in Android's ui/Theme.kt.
style.css only names colours (@lc_…); css() gives them their values."""
import json
from functools import lru_cache
from pathlib import Path

APPEARANCES = (("auto", "Automatisch"), ("hell", "Hell"), ("dunkel", "Dunkel"))
READABLE = 4.5
# a18c028c: my bubbles in the Fediverse, white on it 5.6; the second where a combination's own bubbles look too much like the first.
# The same on Android, and shared/farben/fediverse-faelle.json says for which combinations.
FEDIVERSE, FEDIVERSE_OTHER, APART = (179, 74, 0), (107, 47, 160), 0.15
HERE = Path(__file__).resolve().parent
WHITE, BLACK = (255, 255, 255), (0, 0, 0)
BLUE = {"hell": (0, 122, 255), "dunkel": (10, 132, 255)}

# Blau as in 1.0.18, but light: quieter text and red a little darker than on the iPhone, small letters want 4.5 (Olaf 31.12., f94a5d02)
BLAU = {
    "lc_ground": ("#ffffff", "#1e1e1e"), "lc_side": ("#f2f2f4", "#2a2a2c"), "lc_text": ("#1d1d1f", "#f5f5f7"),
    "lc_mine": ("#0a7aff",) * 2, "lc_on_mine": ("#ffffff",) * 2, "lc_on_mine_quiet": ("rgba(255, 255, 255, 0.85)",) * 2,
    "lc_theirs": ("#e9e9eb", "#3b3b3d"), "lc_on_theirs": ("#000000", "#ffffff"), "lc_suggestion": ("#e9e9eb",) * 2,
    "lc_accent": ("#007aff",) * 2, "lc_action": ("#007aff", "#0a84ff"), "lc_pill": ("#007aff",) * 2, "lc_read": ("#007aff", "#0a84ff"),
    "lc_pinned": ("#0a7aff",) * 2, "lc_unread": ("#0a7aff",) * 2,
    "lc_quiet": ("#6d6d72", "rgba(235, 235, 245, 0.6)"), "lc_quiet_always": ("#6d6d72", "rgba(235, 235, 245, 0.6)"),
    "lc_grey": ("#6d6d72", "#8e8e93"), "lc_tool": ("#6e6e73", "#aeaeb2"), "lc_pin_name": ("#3c3c43", "#ebebf5"),
    "lc_empty": ("#6d6d72", "rgba(235, 235, 245, 0.45)"),
    "lc_placeholder": ("rgba(60, 60, 67, 0.3)", "rgba(235, 235, 245, 0.3)"),
    "lc_field": ("#ffffff", "#1e1e1e"), "lc_raised": ("#ffffff", "#2c2c2e"), "lc_red": ("#d70015", "#ff3b30"),
}


@lru_cache(maxsize=1)
def table():
    """(own, palettes): beside the program when installed, in shared/ when run from the sources."""
    for path in (HERE / "farben.json", HERE.parents[1] / "shared" / "farben" / "farben.json"):
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            return data["kombinationen"], data["paletten"]
    return [{"id": "blau", "name": "Blau"}], []


def find(key):
    own, more = table()
    return next((c for c in own + more if c["id"] == key), own[0])


def is_foreign(combination):
    return combination["id"].startswith("ptyxis-")


def version(combination, dark):
    """(values, is it dark) – with a single version that one, whatever is wanted; Blau: (None, dark)."""
    first, second = ("dunkel", "hell") if dark else ("hell", "dunkel")
    name = first if first in combination else second if second in combination else None
    return (combination[name], name == "dunkel") if name else (None, dark)


def rgb(text):
    return tuple(int(text[i:i + 2], 16) for i in (1, 3, 5))


def hexa(color):
    return "#%02x%02x%02x" % tuple(color)


def mixed(a, b, part):
    return tuple(round(x + (y - x) * part) for x, y in zip(a, b))


def luminance(color):
    parts = [v / 255 / 12.92 if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in color]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(a, b):
    a, b = sorted((luminance(a), luminance(b)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def worst(color, grounds):
    return min(contrast(color, g) for g in grounds)


def readable(color, grounds):
    """The colour, moved towards white or black only as far as it takes to be readable on all grounds."""
    pole = max((WHITE, BLACK), key=lambda p: worst(p, grounds))
    return next((c for c in (mixed(color, pole, i / 50) for i in range(51)) if worst(c, grounds) >= READABLE), pole)


def quieter(color, ground, grounds):
    """Secondary text: up to 40 % towards the ground, as far as it stays readable."""
    return next((c for c in (mixed(color, ground, i / 50) for i in range(20, 0, -1)) if worst(c, grounds) >= READABLE), color)


@lru_cache(maxsize=8)
def tones(key, dark):
    """All colours of a combination by name, as (r, g, b); None for Blau."""
    combination = find(key)
    values, dark = version(combination, dark)
    if values is None:
        return None
    ground, theirs, mine, accent = (rgb(values[k]) for k in ("grund", "fremd", "eigen", "akzent"))
    side = mixed(ground, theirs, 0.35 if dark else 0.6)
    dialog = mixed(ground, theirs, 0.7) if dark else WHITE
    solid = [ground, side, dialog, theirs]
    grounds = solid + [mixed(g, (120, 120, 128), 0.14) for g in solid[:3]]     # search field, hovered rows
    text = readable(rgb(values["text"]), grounds)
    quiet = quieter(text, ground, grounds)
    red = rgb(BLAU["lc_red"][dark])
    return {"dark": dark, "ground": ground, "side": side, "dialog": dialog, "theirs": theirs, "text": text, "quiet": quiet,
            "mine": mine, "on_mine": rgb(values["eigentext"]), "accent": accent, "grounds": grounds,
            "read": BLUE["dunkel" if dark else "hell"] if max(accent) - min(accent) < 41 else accent,     # grey would look like „zugestellt“
            "red": readable((255, 59, 48), solid) if is_foreign(combination) else red}


def distance(a, b):
    """How different two colours look (Oklab)."""
    def lab(color):
        r, g, u = ((v / 255 / 12.92) if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in color)
        l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * u) ** (1 / 3)
        m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * u) ** (1 / 3)
        s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * u) ** (1 / 3)
        return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
                0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)
    return sum((x - y) ** 2 for x, y in zip(lab(a), lab(b))) ** 0.5


def fediverse(mine, theirs):
    return FEDIVERSE_OTHER if min(distance(FEDIVERSE, mine), distance(FEDIVERSE, theirs)) < APART else FEDIVERSE


def is_dark(key, dark):
    return version(find(key), dark)[1]


def stronger(colors):
    """High contrast, switched on for the whole computer (cc5b47c2): the same colours, each only as much darker or lighter as 4.5 : 1 takes."""
    ground = rgb(colors["lc_ground"])

    def solid(text):
        if text.startswith("#"):
            return rgb(text)
        *color, alpha = (float(v) for v in text[5:-1].split(","))
        return mixed(ground, color, alpha)
    colors = {**colors, "lc_suggestion": colors["lc_theirs"], "lc_on_mine_quiet": colors["lc_on_mine"]}
    plain = [solid(colors[n]) for n in ("lc_ground", "lc_side", "lc_raised", "lc_field", "lc_theirs")]
    grounds = plain + [mixed(g, (120, 120, 128), 0.14) for g in plain[:3]]          # search field, hovered rows
    for name in ("text", "quiet", "quiet_always", "grey", "tool", "pin_name", "empty", "placeholder", "accent", "action", "read", "pinned", "unread", "red", "fedi_text"):
        colors[f"lc_{name}"] = hexa(readable(solid(colors[f"lc_{name}"]), grounds))
    for name in ("mine", "pill"):
        colors[f"lc_{name}"] = hexa(readable(solid(colors[f"lc_{name}"]), [rgb(colors["lc_on_mine"])]))
    return colors


def named(key, dark, strong=False):
    """What style.css calls @lc_…, for the chosen combination."""
    return stronger(_named(key, dark)) if strong else _named(key, dark)


def _named(key, dark):
    t = tones(key, dark)
    grounds = [rgb(BLAU[n][dark]) for n in ("lc_ground", "lc_side", "lc_raised")] if t is None else t["grounds"]
    there = fediverse(*(rgb(BLAU[n][dark]) for n in ("lc_mine", "lc_theirs"))) if t is None else fediverse(t["mine"], t["theirs"])
    there = {"lc_fedi": hexa(there), "lc_fedi_text": hexa(readable(there, grounds))}
    if t is None:
        return {**{name: pair[dark] for name, pair in BLAU.items()}, **there}
    colors = {"ground": "ground", "side": "side", "text": "text", "mine": "mine", "on_mine": "on_mine", "on_mine_quiet": "on_mine",
              "theirs": "theirs", "on_theirs": "text", "suggestion": "theirs", "accent": "accent", "action": "accent", "pill": "mine",
              "read": "read", "pinned": "accent", "unread": "accent", "quiet": "quiet", "quiet_always": "quiet", "grey": "quiet",
              "tool": "quiet", "pin_name": "text", "empty": "quiet", "placeholder": "quiet", "field": "ground", "raised": "dialog", "red": "red"}
    return {**{f"lc_{name}": hexa(t[value]) for name, value in colors.items()}, **there}


def css(key, dark, variables=True, strong=False):
    """The colours as CSS: style.css's names, and outside of Blau also libadwaita's (dialogs, menus, switches, selection)."""
    colors = named(key, dark, strong)
    out = [f"@define-color {name} {value};" for name, value in colors.items()]
    t = tones(key, dark)
    if t is None:            # the buttons in LiChat's blue too, not in the system's accent colour (Michelle 27.12.: white on Ubuntu's orange is 3.4)
        theme = {"accent_color": colors["lc_action"], "accent_bg_color": colors["lc_mine"], "accent_fg_color": colors["lc_on_mine"]}
        out += [f"@define-color {name} {value};" for name, value in theme.items()]
        if variables:
            out.append(":root { " + " ".join(f"--{n.replace('_', '-')}: {v};" for n, v in theme.items()) + " }")
    else:
        theme = {"accent_color": "accent", "accent_bg_color": "mine", "accent_fg_color": "on_mine", "window_bg_color": "ground",
                 "window_fg_color": "text", "view_bg_color": "ground", "view_fg_color": "text", "headerbar_bg_color": "side",
                 "headerbar_fg_color": "text", "dialog_bg_color": "dialog", "dialog_fg_color": "text", "popover_bg_color": "dialog",
                 "popover_fg_color": "text", "card_fg_color": "text"}
        out += [f"@define-color {name} {hexa(t[value])};" for name, value in theme.items()]
        if variables:      # libadwaita 1.6+ reads variables
            out.append(":root { " + " ".join(f"--{n.replace('_', '-')}: {hexa(t[v])};" for n, v in theme.items()) + " }")
    return "\n".join(out)


def preview(combination, dark):
    """(ground, text, theirs, mine, on mine) of a preview card."""
    values, _dark = version(combination, dark)
    if values is None:
        return tuple(rgb(BLAU[n][dark]) for n in ("lc_ground", "lc_on_theirs", "lc_theirs", "lc_mine", "lc_on_mine"))
    return tuple(rgb(values[k]) for k in ("grund", "text", "fremd", "eigen", "eigentext"))


def search(words):
    words = words.strip().casefold()
    return [c for c in table()[1] if words in c["name"].casefold()]
