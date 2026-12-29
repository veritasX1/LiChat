"""The fonts for words on a photo or video (4785b820): the same six in the picture editor and the status, on Ubuntu and Android. They come with
LiChat (shared/schriften), nothing is loaded from the net. A letter one of them lacks is drawn with the system's font."""

import threading
from pathlib import Path

# the key both apps use, its name, the file, how Pango calls it
ALL = (("klassisch", "Klassisch", "klassisch.otf", "Inter Bold"), ("handschrift", "Handschrift", "handschrift.ttf", "Caveat Bold"), ("schwungvoll", "Schwungvoll", "schwungvoll.ttf", "Pacifico"),
       ("buch", "Buch", "buch.ttf", "Lora Bold"), ("plakat", "Plakat", "plakat.ttf", "Anton"), ("schreibmaschine", "Schreibmaschine", "schreibmaschine.ttf", "Courier Prime Bold"))
HERE = Path(__file__).resolve().parent
_done = threading.local()


def folder():
    return next((p for p in (HERE / "schriften", HERE.parents[1] / "shared" / "schriften") if (p / ALL[0][2]).exists()), None)


def ready():
    """Pango knows them, on this thread: each has a font map of its own. An old Pango does without, it takes what the system has."""
    if getattr(_done, "here", False):
        return
    _done.here = True
    import gi
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import GLib, PangoCairo
    place, fonts = folder(), PangoCairo.FontMap.get_default()
    for _key, _name, file, _font in ALL if place is not None and hasattr(fonts, "add_font_file") else ():
        try:
            fonts.add_font_file(str(place / file))
        except GLib.Error:
            pass


def written_on(colour):
    """White or black on this colour: white, as long as it can be read well there (contrast 3 : 1, as for all large letters)."""
    def light(value):
        value /= 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
    red, green, blue = (light(v) for v in colour)
    return (255, 255, 255) if 1.05 / (0.2126 * red + 0.7152 * green + 0.0722 * blue + 0.05) >= 3 else (0, 0, 0)
