"""LiChat for Ubuntu – end-to-end encrypted chats in the look of Messages on the Mac (macOS 15).

    python3 main.py            the window (first start: sign in with an invitation)

Sending and starting run in one worker thread; a listener thread keeps one waiting fetch open at the server (no push
service – Olaf 09.10.: „wie bei einem echten Messenger“). The window gets results through GLib.idle_add. Closing the
window keeps LiChat running in the background (GNOME notifications); it starts after login unless switched off.

    python3 main.py --hintergrund   start without the window (the autostart entry)
    LICHAT_ORDNER=/pfad python3 main.py   a second, separate LiChat (tests, a team account): its own folder, its key as a
                                          file there instead of the keyring, its own app id – Olaf's LiChat stays untouched
"""

import ctypes
import json
import math
import io
import os
import re
import queue
import random
import subprocess
import sys
import threading
import urllib.parse
import time
import traceback
import types
from functools import lru_cache
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Graphene, Gtk, Pango, PangoCairo  # noqa: E402

from . import VERSION, farben, klartext, textur, update, verschwinden  # noqa: E402
from .belegt_view import SpaceUI  # noqa: E402
from .bilder import PictureError, is_heif, jpeg, read_heif  # noqa: E402
from .calc import suggestion  # noqa: E402
from .formatting import contact_name, formatted, group_invited, preview_text  # noqa: E402
from .ink import InkBubble, seconds_shown  # noqa: E402
from .photo_view import PhotoUI, in_size, or_not_clean  # noqa: E402
from .einladen_view import InviteUI  # noqa: E402
from .fedi_view import FediUI, OPEN_LINE  # noqa: E402
from . import fehlertext, fehlt, gruppenlink, oeffnen, rundruf_view  # noqa: E402
from .hinweis_view import WAYS as HINT_WAYS, HintUI  # noqa: E402
from .konten import is_masto  # noqa: E402
from .nachtraege import STILL_HERE  # noqa: E402
from .masto_view import MastoUI  # noqa: E402
from .start_view import StartUI  # noqa: E402
from .umfrage_view import SIGN as POLL_SIGN, PollUI  # noqa: E402
from .player import NO_SOUND, Player, get_ready  # noqa: E402
from .verlauf import MOST, PAGE, TranscriptUI, frozen, snug  # noqa: E402
from .kamera_view import CameraUI  # noqa: E402
from .rund_view import RoundUI  # noqa: E402
from .sprache_view import VoiceUI  # noqa: E402
from .status_view import StatusUI  # noqa: E402
from .update_view import Command, UpdateUI  # noqa: E402
from .anruf_view import PhoneUI  # noqa: E402
from .ausschnitt import Crop  # noqa: E402
from .zuschneiden_view import CutUI  # noqa: E402
from .einstellungen_view import SettingsUI  # noqa: E402
from .kurzbefehle_view import KeysUI, number_keys  # noqa: E402
from .toene_view import TonesUI  # noqa: E402
from .datum_view import DateUI  # noqa: E402
from .vorschau_view import PreviewUI  # noqa: E402
from . import warnung_view  # noqa: E402
from .warnung_view import WarnUI  # noqa: E402
from .geraeteliste import anyway_text, take_out_text  # noqa: E402
from .gruppenlink_view import GroupLinkUI  # noqa: E402
from .rollen_view import RolesUI  # noqa: E402
from .verschwinden_view import VanishUI  # noqa: E402
from .hinweise_view import SeenUI  # noqa: E402
from .sicherung_view import BackupUI  # noqa: E402
from .konto_view import AccountEndUI  # noqa: E402
from .sticker_view import StickerUI, hang, menu_key, reachable  # noqa: E402

from .eintrag_view import info_entry  # noqa: E402
from . import langtext  # noqa: E402
from .langtext_view import LongTextUI  # noqa: E402
from .notizen import NOTES, NOTES_TITLE  # noqa: E402
from .notizen_view import EMPTY as NOTES_EMPTY, NotesUI, notes_picture  # noqa: E402
from .account import (CALLS, EFFECTS, MENTION, SCREEN_EFFECTS, TEXT_EFFECTS, TROUBLE, TYPING_FRESH, UNREACHABLE, Account, LiChatError, NotClean,  # noqa: E402
                      complete_server, emoji_only, find_links, short, unb64)
from .fern import CodeNeeded  # noqa: E402
from .stuecke import size_text  # noqa: E402 – after account.py, they need each other

APP_ID = "io.github.veritasx1.LiChat"
HERE = Path(__file__).resolve().parent
WAIT_SECONDS = 50     # one waiting fetch; the server answers at once when something arrives
AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / f"{APP_ID}.desktop"
# One-time pictures (fe9f2029): under Wayland nothing can block or even notice a screenshot, so they open only on the
# phone (Olaf 09.10. 19:16: „einverstanden“). True opens them here too, in memory only, never as a file.
ONCE_ON_DESKTOP = False

DEFAULTS = {"hintergrund": True, "vorschau": False, "erklaert": False, "erscheinungsbild": "auto", "farben": "blau", "funkgeraet": "", "rundrufweg": "ton",
            "fotos_hoch": True, "updates": None, "updates_vorschau": False, "updates_gefragt": False, "anrufe": None, "schrift": 100, "nachrichtenton": "zweiklang", "gruppenton": "zweiklang",
            "linkvorschau": False}
GAP = 15 * 60          # a time stamp over the bubbles after this much quiet (like Messages)
BUBBLE_PIXELS = 720    # the longer side of a photo kept for its bubble
IMAGES_KEPT = 40       # photos of other chats that stay ready after a switch


def data_folder():
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / "lichat" / "konto"


quote_alpha = 70       # quotes in a bubble are a little paler; outside of Blau not, or they fall below 4.5:1
colors_css = None       # the provider with the values of style.css's colours (farben.py)


def load_css():
    global colors_css
    colors_css = Gtk.CssProvider()
    show_colors("blau", Adw.StyleManager.get_default().get_dark())
    Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(str(HERE / "icons"))
    provider = Gtk.CssProvider()
    provider.load_from_path(str(HERE / "style.css"))
    for p in (colors_css, provider):
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def strong():
    """High contrast is on for the whole computer."""
    return Adw.StyleManager.get_default().get_high_contrast()


def show_colors(key, dark):
    """The chosen combination, at once and for LiChat only."""
    global quote_alpha
    quote_alpha = 70 if farben.tones(key, dark) is None and not strong() else 100
    css = farben.css(key, dark, variables=(Adw.get_major_version(), Adw.get_minor_version()) >= (1, 6), strong=strong())
    colors_css.load_from_data(css, -1) if Gtk.get_minor_version() < 12 else colors_css.load_from_string(css)


def lc(widget, name):
    """A named colour of style.css, for what is drawn by hand."""
    found, color = widget.get_style_context().lookup_color(name)
    return (color.red, color.green, color.blue) if found else (0.0, 0.48, 1.0)


def initials(name):
    """„EM“ for „Erika Mustermann“ and „erika.mustermann@example.org“ – the server is no part of the name."""
    parts = [p for p in name.partition("@")[0].replace(".", " ").replace("_", " ").replace("-", " ").split() if p]
    return ("".join(p[0] for p in parts[:2]) or "?").upper()


@lru_cache(maxsize=64)
def picture_texture(picture):
    """A profile picture decoded once, not for every row and bubble again."""
    return textur.texture(picture)


def for_bubble(data):
    """A photo no larger than its bubble needs (240 px, up to threefold on a sharp screen): a 12 megapixel photo takes 48 MB
    once decoded. None: too large to unpack or unreadable, the small preview stays (b71bb9c5)."""
    if not is_heif(data):
        return textur.smaller(data, BUBBLE_PIXELS)
    try:
        picture = read_heif(data)               # e3d7d0fd: a HEIC that came as it was
    except PictureError:
        return None
    picture.thumbnail((BUBBLE_PIXELS, BUBBLE_PIXELS))
    return jpeg(picture, 92)


def avatar(name, size, picture=None):
    """A round picture – the person's profile picture (end-to-end, account.picture) or their initials."""
    if picture:
        try:
            texture = picture_texture(bytes(picture))
        except GLib.Error:
            texture = None
        if texture is not None:
            image = Gtk.Image.new_from_paintable(texture)   # pixel_size keeps it at [size] (a Picture asks for 512 px)
            image.set_pixel_size(size)
            frame = Gtk.Box(css_classes=["lichat-avatar-picture"], overflow=Gtk.Overflow.HIDDEN,
                            valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
            frame.set_size_request(size, size)
            frame.append(image)
            return frame
    label = Gtk.Label(label=initials(name), css_classes=["lichat-avatar", "lichat-avatar-big" if size > 36 else "lichat-avatar-small"])
    label.set_size_request(size, size)
    label.set_valign(Gtk.Align.CENTER)
    return label


def when_short(at):
    """Like Messages' list: the time today, „Gestern“, the weekday this week, else the date."""
    then, now = time.localtime(at), time.localtime()
    days = (time.mktime(now[:3] + (0, 0, 0) + now[6:]) - time.mktime(then[:3] + (0, 0, 0) + then[6:])) / 86400
    if days < 1:
        return time.strftime("%H:%M", then)
    if days < 2:
        return "Gestern"
    if days < 7:
        return ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")[then.tm_wday]
    return time.strftime("%d.%m.%y", then)


def when_long(at):
    then = time.localtime(at)
    day = when_short(at)
    return f"Heute {time.strftime('%H:%M', then)}" if ":" in day else f"{day}, {time.strftime('%H:%M', then)}"


def locked(method):
    """Reads the account under its lock – the worker may be changing it at the same moment."""
    def run(self, *args):
        with self.account.lock:
            return method(self, *args)
    return run


def plainly(error):
    """What the window shows for an error in a background thread. One nobody expected gets a plain sentence, its place goes to
    the log – kind and lines only, never contents. The thread goes on either way (456c2825)."""
    words = fehlertext.known(error)
    if words:
        return words
    print("LiChat: unerwarteter Fehler", type(error).__name__, *(f"{Path(f.filename).name}:{f.lineno}" for f in traceback.extract_tb(error.__traceback__)),
          file=sys.stderr, flush=True)
    return fehlertext.UNKNOWN


class Listener:
    """The standing connection: one waiting fetch after the other. After an error it tries again, waiting longer each
    time (2 s … 60 s) – no network, server restarting. While someone looks at LiChat never longer than 5 s, and when it
    is opened or something is sent: at once ([soon]). Once the server has said twice that this device is signed out, every 15 minutes (81ffc9ff)."""
    SEEN_PAUSE, HIDDEN_PAUSE, OUT_PAUSE = 5, 60, 900

    def __init__(self, account, on_news, on_error, on_resent=None, seen=lambda: True):
        self.account, self.on_news, self.on_error, self.on_resent, self.seen = account, on_news, on_error, on_resent, seen
        self.running, self.back, self.waiting, self.connected = True, threading.Event(), False, False
        account.standing = self.back.set        # someone got through while this waits: go on at once
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        pause, out = 2, 0
        while self.running:
            waiting = self.connected
            try:
                # First without waiting: connected at once, and what was left lying goes out now – not after the server's
                # 50 s without news (Michelle 27.12.).
                news = self.account.fetch(wait=WAIT_SECONDS if self.connected else 0, tell=lambda news: GLib.idle_add(self.on_news, news))
            except Exception as error:
                self.connected = False
                status = getattr(error, "status", 0)
                out = out + 1 if status == 401 else out if out > 1 and status == 429 else 0          # 429: asked too often, still signed out
                if out != 1:                  # once can be a mistake, it is asked again before anything is said
                    GLib.idle_add(self.on_error, fehlertext.SIGNED_OUT if out else plainly(error))
                self.waiting = True
                self.back.wait(self.OUT_PAUSE if out > 1 else min(pause, self.SEEN_PAUSE) if self.seen() else pause)
                self.waiting = False
                self.back.clear()
                pause = min(pause * 2, self.HIDDEN_PAUSE)
                continue
            out = 0
            if waiting:                  # only now it is all right again: a server that takes no waiting fetch still answers the others
                pause = 2
            if not self.connected:
                self.connected = True
                # What failed while the server was out of reach goes now – beside the fetch, never holding it up (Android 72c8a716).
                threading.Thread(target=self.resend, args=(self.account.resend_failed,), daemon=True).start()
            GLib.idle_add(self.on_news, news)
            crowded = getattr(self.account, "crowded", 0)
            if waiting and crowded:      # the server has no room for one more that waits: connected all the same, only looking now and then
                self.waiting = True
                self.back.wait(crowded)
                self.waiting = False
                self.back.clear()

    def soon(self):
        """No pause now: LiChat was opened, something is sent."""
        if self.waiting:
            self.back.set()

    def look_after(self):
        """Every 15 s: what failed although the connection stands (Michelle 27.12.)."""
        if self.connected and self.running:
            threading.Thread(target=self.resend, args=(self.account.resend_now,), daemon=True).start()

    def resend(self, how):
        try:
            sent = how()
        except Exception as error:
            plainly(error)
            sent = 0
        if sent and self.on_resent:
            GLib.idle_add(self.on_resent)


def autostart(on):
    """The entry in ~/.config/autostart: LiChat starts after login without its window (Michelle Z7: can be switched off)."""
    if on:
        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        main = update.base() / "main.py"             # not the version of today: main.py there takes the newest
        AUTOSTART.write_text("[Desktop Entry]\nType=Application\nName=LiChat\nComment=Nachrichten im Hintergrund empfangen\n"
                             f"Exec={sys.executable} {main} --hintergrund\nIcon={APP_ID}\nX-GNOME-Autostart-enabled=true\n")
    elif AUTOSTART.exists():
        AUTOSTART.unlink()


def tidy_autostart():
    """Entries from before 1.0.24 show an envelope instead of LiChat's symbol."""
    try:
        text = AUTOSTART.read_text()
        if "Icon=mail-message-new\n" in text:
            AUTOSTART.write_text(text.replace("Icon=mail-message-new\n", f"Icon={APP_ID}\n"))
    except OSError:
        pass


def tell_desktop_links(entry=None):
    """lichat:// links from web pages come here. An update leaves the starter's entry as install.sh once wrote it: only that line of its is
    completed, once – an entry somebody made or changed themselves stays as it is."""
    entry = entry or Path.home() / ".local/share/applications" / f"{APP_ID}.desktop"
    try:
        text, line = entry.read_text(), f"Exec={Path.home()}/.local/bin/lichat\n"
        if entry.is_symlink() or text.count(line) != 1 or "MimeType=" in text:
            return False
        new = entry.with_suffix(".neu")
        new.write_text(text.replace(line, line[:-1] + " %u\nMimeType=x-scheme-handler/lichat;\n"))
        new.chmod(entry.stat().st_mode & 0o777)
        new.replace(entry)
        subprocess.run(["update-desktop-database", str(entry.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    except (OSError, UnicodeDecodeError, subprocess.SubprocessError):
        return False
    return True


def newer_here(running=VERSION, file=Path(__file__).with_name("__init__.py")):
    """An update was put in place while this LiChat went on running in the background."""
    def number(text):
        return tuple(int(n) for n in text.split("."))
    try:
        found = re.search(r'^VERSION = "([0-9.]+)"', file.read_text(), re.M)
        return bool(found) and number(found[1]) > number(running)
    except (OSError, ValueError):
        return False


def album_runs(messages):
    """Photos picked together (5749ebd0): {leader mid: its photos in order} and the mids drawn inside a leader. Only
    neighbours from the same sender with the same album id belong together; the last one draws the album."""
    leaders, hidden, k = {}, set(), 0
    while k < len(messages):
        album = (messages[k].get("album") or {}).get("id")
        end = k
        if album and not messages[k].get("zurueckgerufen"):
            while end + 1 < len(messages) and (messages[end + 1].get("album") or {}).get("id") == album \
                    and messages[end + 1].get("from") == messages[k].get("from") and not messages[end + 1].get("zurueckgerufen"):
                end += 1
        if end > k:
            leaders[messages[end].get("mid")] = sorted(messages[k:end + 1], key=lambda m: m["album"].get("nr", 0))
            hidden.update(m.get("mid") for m in messages[k:end])
        k = end + 1
    return leaders, hidden


def answer_of(messages):
    """What these answer – of an album one photo says it for all."""
    return next((m["antwort"] for m in messages if m.get("antwort")), None)


SPOILER = "lichat-spoiler:"      # a covered spoiler is a link of its own – a click uncovers it (f009)


def bubble_markup(text, revealed=False, covered=False, alpha=1, part=None):
    """The bubble's text: its formatting (f005–f011, formatting.py) – *fett*, _kursiv_, __unter__, ~durch~, `Code`,
    ||Spoiler|| covered until clicked, [Titel](Link), „> “ quotes –, links (web, mail, phone – 22c918ce) clickable,
    „@name“ bold (d54175ed); everything escaped. Covered letters are drawn with `alpha` of 65535 – 1 is not to be seen,
    the glittering grains lie in their place (ink.py, 07ecc820). [part]: only these letters of it (198a12be); looked for links
    and covered places is the whole text, so that nothing covered opens and no address is shortened."""
    plain, spans = formatted(text)
    if covered:                           # f012 „Unsichtbare Tinte“: the whole message is one spoiler
        spans = spans + [(0, len(plain), "spoiler", None)]
    covered = [(a, b) for a, b, kind, _t in spans if kind in ("link", "code") or (kind == "spoiler" and not revealed)]
    links = [(a, b, t) for a, b, t in find_links(plain) if not any(a < e and s < b for s, e in covered)]
    links += [(a, b, t) for a, b, kind, t in spans if kind == "link"]
    if not revealed:
        links += [(a, b, f"{SPOILER}{a}") for a, b, kind, _t in spans if kind == "spoiler"]
    mentions = [(m.start(), m.end()) for m in MENTION.finditer(plain)]
    if part:
        links = langtext.within([link for link in links if link[2].startswith(SPOILER) or part[0] <= link[0] and link[1] <= part[1]], *part)
        spans, mentions, plain = langtext.within(spans, *part), langtext.within(mentions, *part), plain[part[0]:part[1]].rstrip("\n")
        cut = len(plain)
        links, spans, mentions = ([(a, min(b, cut), *more) for a, b, *more in found if a < cut] for found in (links, spans, mentions))
    kinds = [set() for _ in plain]
    for a, b, kind, _t in spans:
        for k in range(a, b):
            kinds[k].add(kind)
    for a, b in mentions:
        for k in range(a, b):
            kinds[k].add("erwaehnt")
    link_at = {}
    for a, b, target in links:
        for k in range(a, b):
            link_at.setdefault(k, (a, target))
    out, k = [], 0
    while k < len(plain):
        here, link = kinds[k], link_at.get(k)
        end = k + 1
        while end < len(plain) and kinds[end] == here and link_at.get(end) == link:
            end += 1
        piece = GLib.markup_escape_text(plain[k:end])
        tags = []
        if "fett" in here or ("erwaehnt" in here and link is None):
            tags.append("b")
        if "kursiv" in here or "zitat" in here:
            tags.append("i")
        if "unter" in here:
            tags.append("u")
        if "durch" in here:
            tags.append("s")
        if "code" in here:
            tags.append("tt")
        for tag in tags:
            piece = f"<{tag}>{piece}</{tag}>"
        if "zitat" in here:
            piece = f'<span alpha="{quote_alpha}%">{piece}</span>'
        if "spoiler" in here and not revealed:
            piece = f'<span fgalpha="{alpha}" underline="none">{piece}</span>'
        if link is not None:
            target = link[1]
            piece = f'<a href="{GLib.markup_escape_text(target)}" title="{GLib.markup_escape_text("Aufdecken" if target.startswith(SPOILER) else target)}">{piece}</a>'
        out.append(piece)
        k = end
    return "".join(out)


def redraw(widget):
    """What is drawn by hand (ticks, waves, dots) does not notice new colours by itself."""
    if isinstance(widget, Gtk.DrawingArea):
        widget.queue_draw()
    child = widget.get_first_child()
    while child is not None:
        redraw(child)
        child = child.get_next_sibling()


class LookCard(Gtk.Button):
    """Darstellung (e18e7a37): a small conversation in a combination's own colours, its name below, the chosen one checked."""

    def __init__(self, on_choose):
        super().__init__(css_classes=["flat", "lichat-look-card"])
        self.key, self.colors = "blau", None
        self.chosen = False
        self.area = Gtk.DrawingArea(content_width=92, content_height=62, hexpand=True)
        self.area.set_draw_func(self.draw)
        self.name = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, max_width_chars=16)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        box.append(self.area)
        box.append(self.name)
        self.set_child(box)
        self.connect("clicked", lambda *_: on_choose(self.key))

    def show(self, key, chosen, dark):
        self.key = key
        self.mark(chosen, dark)

    def mark(self, chosen, dark):
        combination = farben.find(self.key)
        self.chosen, self.colors = self.key == chosen, farben.preview(combination, dark)
        self.name.set_label(("✓ " if self.chosen else "") + combination["name"])
        self.set_tooltip_text(combination["name"])
        self.update_property([Gtk.AccessibleProperty.LABEL], [combination["name"] + (", ausgewählt" if self.chosen else "")])
        (self.add_css_class if self.chosen else self.remove_css_class)("lichat-look-on")
        self.area.queue_draw()

    def draw(self, area, cr, w, h):
        ground, text, theirs, mine, on_mine = (tuple(v / 255 for v in c) for c in self.colors)

        def plate(x, y, width, height, radius):
            cr.new_sub_path()
            for cx, cy, turn in ((x + width - radius, y + radius, -1), (x + width - radius, y + height - radius, 0),
                                 (x + radius, y + height - radius, 1), (x + radius, y + radius, 2)):
                cr.arc(cx, cy, radius, turn * math.pi / 2, (turn + 1) * math.pi / 2)
            cr.close_path()
        plate(1, 1, w - 2, h - 2, 9)
        cr.set_source_rgb(*ground)
        cr.fill_preserve()
        cr.set_source_rgba(*(lc(area, "lc_accent") if self.chosen else (0.5, 0.5, 0.5)), 1 if self.chosen else 0.35)
        cr.set_line_width(2 if self.chosen else 1)
        cr.stroke()
        for words, back, fore, right, y in (("Kommst du?", theirs, text, False, 8), ("Ja, gleich!", mine, on_mine, True, 33)):
            layout = area.create_pango_layout(words)
            small = Pango.FontDescription("Inter")
            small.set_absolute_size(10.7 * Pango.SCALE)          # a picture of fixed size: „Großer Text“ leaves it as it is
            layout.set_font_description(small)
            wide, tall = layout.get_pixel_size()
            x = w - wide - 24 if right else 8
            plate(x, y, wide + 16, 21, 10)
            cr.set_source_rgb(*back)
            cr.fill()
            cr.set_source_rgb(*fore)
            cr.move_to(x + 8, y + (21 - tall) / 2)
            PangoCairo.show_layout(cr, layout)


def typing_dots(dark=False, group=False, tones=None):
    """„… tippt“ as Olaf chose it (884f7c8a): alone a thought bubble – the wave in a grey capsule with two small circles at
    its lower left; in a group a smaller wave (the line „X schreibt …“ above it comes from the window). The wave: each dot
    in turn darker (#B0B2B4 → #606060) and ~38 % bigger, peaks at 380/580/760 ms, a cycle of 1.84 s with a rest. Without
    animations (GNOME „Animationen“ off) the dots breathe together – lighter and darker, no movement."""
    width, height = (44, 24) if group else (66, 46)
    area = Gtk.DrawingArea(content_width=width, content_height=height, halign=Gtk.Align.START, margin_top=2)
    capsule = (0.15, 0.145, 0.165) if dark else (0.925, 0.925, 0.925)
    rest = (0.42, 0.42, 0.45) if dark else (0.69, 0.70, 0.71)
    peak = (0.90, 0.90, 0.92) if dark else (0.376, 0.376, 0.376)
    if tones:      # another combination than Blau (e18e7a37): the others' bubble and its text
        capsule, text = (tuple(v / 255 for v in tones[k]) for k in ("theirs", "text"))
        rest, peak = (tuple(c + (t - c) * part for c, t in zip(capsule, text)) for part in (0.35, 0.8))
    moving = Gtk.Settings.get_default().get_property("gtk-enable-animations")
    start = GLib.get_monotonic_time()

    def draw(_area, cr, w, h):
        tall = 24 if group else 34
        left = 0 if group else 8
        radius = tall / 2
        cr.set_source_rgb(*capsule)
        cr.new_sub_path()
        cr.arc(left + radius, radius, radius, math.pi / 2, 3 * math.pi / 2)
        cr.arc(w - radius, radius, radius, 3 * math.pi / 2, math.pi / 2)
        cr.close_path()
        cr.fill()
        if not group:          # the thought bubble's two little circles
            cr.arc(7, tall + 2, 6, 0, 2 * math.pi)
            cr.fill()
            cr.arc(2.5, tall + 9, 3, 0, 2 * math.pi)
            cr.fill()
        t = ((GLib.get_monotonic_time() - start) / 1000) % 1840
        size, gap = (3.0, 10) if group else (4.5, 14)
        for i, top in enumerate((380, 580, 760)):
            strength = max(0.0, 1 - abs(t - top) / 200) if moving else 0.5 - 0.5 * math.cos(2 * math.pi * t / 1840)
            color = tuple(r + (p - r) * strength for r, p in zip(rest, peak))
            cr.set_source_rgb(*color)
            cr.arc(left + (12 if group else 15) + i * gap, radius, size * (1 + 0.38 * strength if moving else 1), 0, 2 * math.pi)
            cr.fill()
    area.set_draw_func(draw)
    area.add_tick_callback(lambda widget, _clock: (widget.queue_draw(), True)[1])   # breathing needs frames too
    return area


def list_typing(label):
    """„schreibt …“ in the left column (Olaf zu 884f7c8a): three small dots in the accent blue as a wave, breathing when
    GNOME's animations are off; it stands in for the preview line."""
    row = Gtk.Box(spacing=6)
    area = Gtk.DrawingArea(content_width=26, content_height=14, valign=Gtk.Align.CENTER)
    moving = Gtk.Settings.get_default().get_property("gtk-enable-animations")
    start = GLib.get_monotonic_time()

    def draw(_area, cr, _w, h):
        t = ((GLib.get_monotonic_time() - start) / 1000) % 1840
        selected = (row_of := area.get_ancestor(Gtk.ListBoxRow)) is not None and row_of.is_selected()
        for i, top in enumerate((380, 580, 760)):
            strength = max(0.0, 1 - abs(t - top) / 200) if moving else 0.5 - 0.5 * math.cos(2 * math.pi * t / 1840)
            cr.set_source_rgba(*lc(area, "lc_on_mine" if selected else "lc_accent"), 0.45 + 0.55 * strength)
            cr.arc(4 + i * 9, h / 2 - (3 * strength if moving else 0), 3, 0, 2 * math.pi)
            cr.fill()
    area.set_draw_func(draw)
    area.add_tick_callback(lambda widget, _clock: (widget.queue_draw(), True)[1])
    row.append(area)
    row.append(Gtk.Label(label=label, css_classes=["lichat-preview", "lichat-list-typing"], xalign=0, ellipsize=Pango.EllipsizeMode.END))
    row.update_property([Gtk.AccessibleProperty.LABEL], [label])
    return row


def planned_when(at):
    """f020: when a planned message goes – „heute 20:00“, „morgen 09:00“, „Mo., 13.10. 09:00“."""
    then, today = time.localtime(at), time.localtime()
    days = (time.mktime(time.strptime(time.strftime("%Y-%m-%d", then), "%Y-%m-%d"))
            - time.mktime(time.strptime(time.strftime("%Y-%m-%d", today), "%Y-%m-%d"))) // 86400
    clock = time.strftime("%H:%M", then)
    if days == 0:
        return f"heute {clock}"
    if days == 1:
        return f"morgen {clock}"
    return f"{('Mo.', 'Di.', 'Mi.', 'Do.', 'Fr.', 'Sa.', 'So.')[then.tm_wday]}, {time.strftime('%d.%m.', then)} {clock}"


def typing_label(names):
    """„Erika schreibt …“, „Erika und Bernd schreiben …“, „Erika, Bernd und Erna schreiben …“"""
    if not names:
        return ""
    if len(names) == 1:
        return f"{names[0]} schreibt …"
    return ", ".join(names[:-1]) + f" und {names[-1]} schreiben …"


class Composer(Gtk.Overlay):
    """f024/f025, the input like Messages on the Mac: it grows with the text up to six lines and then scrolls; Enter sends,
    Shift+Enter starts a new line. Speaks like a Gtk.Entry (get_text, set_text, set_position, „changed“, „activate“)."""

    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
                    "activate": (GObject.SignalFlags.RUN_FIRST, None, ())}
    LINES = 6
    FORMATS = (("fett", "Fett", "*"), ("kursiv", "Kursiv", "_"), ("unter", "Unterstrichen", "__"),
               ("durch", "Durchgestrichen", "~"), ("code", "Code", "`"), ("spoiler", "Verdeckt", "||"))
    KEYS = {Gdk.KEY_b: "*", Gdk.KEY_i: "_", Gdk.KEY_u: "__"}

    def __init__(self, placeholder, css_classes, input_hints):
        super().__init__(hexpand=True, css_classes=css_classes)
        self.view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, input_hints=input_hints,
                                 top_margin=6, bottom_margin=6, css_classes=["lichat-input-view"])
        self.view.update_property([Gtk.AccessibleProperty.LABEL], ["Nachricht"])
        try:
            line = self.view.get_pango_context().get_metrics(None, None).get_height() / Pango.SCALE or 20
        except (AttributeError, TypeError):
            line = 20
        # no scrollbar of its own (its minimum height made one empty line 58 px tall) – it scrolls with the cursor and the wheel
        self.scroll = Gtk.ScrolledWindow(child=self.view, hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                         propagate_natural_height=True,
                                         max_content_height=int(line * self.LINES + 12), valign=Gtk.Align.CENTER)
        # photos waiting to be sent lie in the capsule above the text (607207cd, like Messages)
        self.strip = Gtk.Box(spacing=8, margin_top=8, margin_bottom=4)
        self.strip_scroll = Gtk.ScrolledWindow(child=self.strip, vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, visible=False)
        inside = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        words = Gtk.Overlay(child=self.scroll)
        inside.append(self.strip_scroll)
        inside.append(words)
        self.set_child(inside)
        self.placeholder = Gtk.Label(label=placeholder, xalign=0, css_classes=["lichat-placeholder"], can_target=False,
                                     valign=Gtk.Align.CENTER, halign=Gtk.Align.START)
        words.add_overlay(self.placeholder)
        self.buffer = self.view.get_buffer()
        self.buffer.connect("changed", self._changed)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        self.view.add_controller(keys)
        # f005–f011: select and format – right click „Format“ or Strg+B/I/U; the signs go into the text (formatting.py)
        actions = Gio.SimpleActionGroup()
        menu, formats = Gio.Menu(), Gio.Menu()
        for name, label, sign in self.FORMATS:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, sg=sign: self.wrap(sg))
            actions.add_action(action)
            formats.append(label, f"format.{name}")
        self.view.insert_action_group("format", actions)
        menu.append_submenu("Format", formats)
        self.extra = menu                 # the window adds „Lautlos senden“ / „Später senden“ (f020/f021)
        self.plain = False                # the Fediverse knows no formatting (fedi_view.py)
        self.on_tab = None                # the window: Tab takes a suggested result (f028)
        self.view.set_extra_menu(menu)

    def _changed(self, _buffer):
        self.placeholder.set_visible(not self.get_text())
        self.emit("changed")

    def wrap(self, sign):
        """The selection between the signs – or the signs with the cursor between them, ready to type."""
        if self.plain:
            return
        bounds = self.buffer.get_selection_bounds()
        if bounds:
            start, end = bounds
            inner = self.buffer.get_text(start, end, False)
            self.buffer.begin_user_action()
            self.buffer.delete(start, end)
            self.buffer.insert_at_cursor(f"{sign}{inner}{sign}")
            self.buffer.end_user_action()
        else:
            self.buffer.insert_at_cursor(sign + sign)
            cursor = self.buffer.get_iter_at_mark(self.buffer.get_insert())
            cursor.backward_chars(len(sign))
            self.buffer.place_cursor(cursor)

    def _key(self, _controller, keyval, _keycode, state):
        if keyval == Gdk.KEY_Tab and self.on_tab is not None and self.on_tab():
            return True
        if state & Gdk.ModifierType.CONTROL_MASK and keyval in self.KEYS:
            self.wrap(self.KEYS[keyval])
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter) and not state & Gdk.ModifierType.SHIFT_MASK:
            self.emit("activate")
            return True
        return False

    def get_text(self):
        return self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(), False)

    def set_text(self, text):
        self.buffer.set_text(text)

    def set_position(self, position):
        self.buffer.place_cursor(self.buffer.get_end_iter() if position < 0 else self.buffer.get_iter_at_offset(position))

    def get_position(self):
        return self.buffer.get_iter_at_mark(self.buffer.get_insert()).get_offset()

    def grab_focus(self):
        return self.view.grab_focus()


WAYS_HERE, WAYS_ALL = "Nur für dieses Gespräch", "Für alle in der Nähe, unverschlüsselt"          # the same as on Android (56ed8ad4)
SHARE_WAYS = (("Kontakt per Ton teilen", True), ("Kontakt teilen …", False))


class Worker:
    """One thread for a kind of work that talks to the server or changes the account – texts and attachments each have
    their own (a photo going up must never hold up a text, Olaf 10.10.)."""

    def __init__(self):
        self.jobs = queue.Queue()
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            job, done = self.jobs.get()
            try:
                result, error = job(), None
            except Exception as e:
                result, error = None, plainly(e)
            if done:
                GLib.idle_add(done, result, error)
            self.jobs.task_done()

    @property
    def busy(self):
        return self.jobs.unfinished_tasks > 0

    def do(self, job, done=None):
        self.jobs.put((job, done))

    @staticmethod
    def wait(job, done=None):
        """A long wait (a device to link, up to 10 minutes) on its own thread – sending must not queue behind it."""
        def run():
            try:
                result, error = job(), None
            except Exception as e:
                result, error = None, plainly(e)
            if done:
                GLib.idle_add(done, result, error)
        threading.Thread(target=run, daemon=True).start()


LIGHT_SIGN = "lichat-licht-symbolic"
MORSE_SIGN = "lichat-morse-symbolic"
MESH_SIGN = "lichat-mesh-symbolic"


class Lamp:
    """The whole screen as a torch (9dc45951). A click or Escape ends it."""

    def __init__(self, parent, stop):
        self.parent, self.stop, self.window, self.text = parent, stop, None, ""

    def say(self, text):
        self.text = text
        if self.window:
            self.label.set_label(text + "\nEsc oder ein Klick bricht ab.")

    def shine(self, on):
        """Light, dark, or None: over."""
        if on is None:
            window, self.window = self.window, None
            if window:
                window.destroy()
            return
        if self.window is None:
            self.label = Gtk.Label(justify=Gtk.Justification.CENTER, valign=Gtk.Align.END, margin_bottom=24, wrap=True)
            window = self.window = Gtk.Window(transient_for=self.parent, title="LiChat blinkt", decorated=False, child=self.label, css_classes=["lichat-lamp"])
            keys = Gtk.EventControllerKey()
            keys.connect("key-pressed", lambda _k, key, *_: key == Gdk.KEY_Escape and (self.stop(), True)[1])
            click = Gtk.GestureClick()
            click.connect("pressed", lambda *_: self.stop())
            window.add_controller(keys)
            window.add_controller(click)
            window.connect("close-request", lambda *_: (self.stop(), True)[1])
            self.say(self.text)
            window.fullscreen()
            window.present()
        if on:
            self.window.add_css_class("lit")
        else:
            self.window.remove_css_class("lit")


class Window(TranscriptUI, PhotoUI, StickerUI, StatusUI, PollUI, FediUI, VoiceUI, RoundUI, CameraUI, StartUI, MastoUI, InviteUI, HintUI, rundruf_view.CallUI, UpdateUI, PhoneUI, CutUI, KeysUI, TonesUI, DateUI, PreviewUI, BackupUI, RolesUI, VanishUI, SpaceUI, GroupLinkUI, SeenUI, WarnUI, AccountEndUI, NotesUI, SettingsUI, LongTextUI, Adw.ApplicationWindow):
    def __init__(self, app, account=None, folder=None, key_store=None, separate=False):
        super().__init__(application=app, title="LiChat", default_width=980, default_height=640)
        self.add_css_class("lichat")
        self.folder = Path(folder or data_folder())
        self.key_store = key_store
        self.separate = separate      # LICHAT_ORDNER: a second LiChat – no autostart entry of its own
        self.worker = Worker()
        self.uploader = Worker()          # attachments: up one after the other, beside the texts
        self.keeper, self.packer = Worker(), Worker()          # what is sent is kept there before it waits for its turn: texts, attachments (2801e61c)
        self.offered = None               # a command for what is missing here, being shown
        self.account = account
        self.current = None        # the chosen conversation (hex id)
        self.spoilers, self.spoilers_in, self.inks = {}, None, {}      # uncovered now: message id → its timer; in this chat
        self.composing = False     # „Neue Nachricht“: the An: line instead of a transcript
        self.partner = None        # … or an empty page for this person, picked in a group (b8779b32)
        self.partner_quote = None  # … what of the group it answers („Privat antworten“, cc59e60b)
        self.beginning = False     # begin_with() is at it
        self.seen = {}             # chat → number of messages already looked at (the blue dot)
        self.notified = None       # chats with a notification up (None: not known yet – after a start all read ones go)
        self.dock_count = None     # what the dock was last told (8db81f59)
        self.full_images = {}      # attachment id → the photo itself (sharp in the bubble, ed0686a1)
        self.loading_images = set()
        self.revealed = set()      # secret pictures tapped open – covered again after 10 s or on leaving the chat (f9e3f055)
        self.gif_data = {}         # attachment id → GIF bytes (to run on in a rebuilt bubble)
        self.listener = None
        self.settings = self.load_settings()
        self.following = self.forced = self.wanted = False
        self.tones = None
        self.connect("close-request", self.on_close)
        self.in_sight = False
        self.connect("map", lambda *_: (setattr(self, "in_sight", True), self.look_again()))
        self.connect("unmap", lambda *_: setattr(self, "in_sight", False))
        self.connect("notify::is-active", lambda *_: self.is_active() and (self.look_again(), self.seen_now()))
        manager = Adw.StyleManager.get_default()
        manager.connect("notify::dark", lambda *_: self.follow_appearance())
        manager.connect("notify::high-contrast", lambda *_: self.look_changed())
        self.follow_appearance()
        self.unopened = None          # why the account that is there cannot be opened
        if self.account is None:
            self.begin()
        else:
            self.show_main()

    def begin(self):
        """The account of this folder. Is there one that cannot be opened, nothing leads to a new one: it would take its place."""
        self.finish_account_end()
        lichat = self.open_existing()
        self.account = None if self.unopened else self.with_masto(lichat)
        if self.account is None:
            self.show_setup()             # or that it cannot be opened
        else:
            self.show_main()

    def load_settings(self):
        try:
            return {**DEFAULTS, **json.loads((self.folder / "einstellungen.json").read_text())}
        except (OSError, ValueError):
            return dict(DEFAULTS)

    def set_setting(self, name, value):
        self.settings[name] = value
        if self.folder.exists():
            (self.folder / "einstellungen.json").write_text(json.dumps(self.settings))

    def on_close(self, *_):
        """Closing keeps LiChat listening (like Messages on the Mac keeps receiving); „LiChat beenden“ ends it."""
        self.leave_sound()
        for maker in self.camera_dialogs():
            maker.dialog.force_close()            # no camera without a window
        self.pause_voice()            # nothing plays on without a window to stop it in
        if self.recorder_running():   # cb527b9b: no window, no microphone – stop recording like ■ does and keep what was captured
            self.recording_pressed()
        if self.account is not None and self.settings["hintergrund"]:
            self.set_visible(False)
            self.give_back()
            return True
        self.stop()
        return False

    def give_back(self):
        """Without its window LiChat runs on for days: what it needed for drawing and loading goes back to the system a moment later (1ad92bf0). About
        50 MB, which glibc else keeps for the next time."""
        def now():
            if not self.get_visible() and not self.phone_busy:
                try:
                    ctypes.CDLL(None).malloc_trim(0)
                except (AttributeError, OSError):
                    pass                         # another C library: it keeps what it likes
            return False
        GLib.timeout_add_seconds(3, now)

    def stop(self):
        if self.phone_busy:
            self.telefon.hang_up()
        if self.listener:
            self.listener.running = False
        if self.masto_listener:
            self.masto_listener.end()

    def wants_dark(self):
        """Dark as chosen, or as the system has it – a palette with one version may still show the other."""
        return self.wanted

    def light_text(self, mine):
        """Is the text in this bubble light? (What is drawn by hand there follows it.)"""
        if self.tones is None:
            return mine or self.has_css_class("lichat-dark")
        return farben.luminance(self.tones["on_mine" if mine else "text"]) > 0.18

    def follow_appearance(self):
        """Darstellung (e18e7a37): the appearance is forced for LiChat alone, the system's setting is never touched."""
        manager, mode, key = Adw.StyleManager.get_default(), self.settings["erscheinungsbild"], self.settings["farben"]
        if self.following:
            return            # our own set_color_scheme below
        self.following = True
        if mode == "auto" and self.forced:
            manager.set_color_scheme(Adw.ColorScheme.DEFAULT)      # first the system's own answer
        self.wanted = wanted = manager.get_dark() if mode == "auto" else mode == "dunkel"
        dark = farben.is_dark(key, wanted)
        # A palette with one version decides itself; „Automatisch“ stays open to the system otherwise.
        self.forced = mode != "auto" or dark != wanted
        if self.forced:
            manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK if dark else Adw.ColorScheme.FORCE_LIGHT)
        self.following = False
        (self.add_css_class if dark else self.remove_css_class)("lichat-dark")
        (self.add_css_class if strong() else self.remove_css_class)("lichat-strong")
        self.tones = farben.tones(key, wanted)
        show_colors(key, wanted)
        if getattr(self, "list", None) is not None and self.account is not None:
            self.fill_list()                 # „Entwurf:“ and „Angeheftet“ carry their colour in the text
            self.show_pinned()
        redraw(self)

    def choose_look(self, name, value):
        self.set_setting(name, value)
        self.look_changed()

    def look_changed(self):
        before = quote_alpha
        self.follow_appearance()
        if quote_alpha != before and self.account is not None and self.current:
            self.show_conversation()         # the quotes' paleness is part of the text

    def show_look(self):
        """Einstellungen › Darstellung: appearance, LiChat's own combinations, the many palettes with a search."""
        dialog = Adw.Dialog(title="Darstellung", content_width=780, content_height=620)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_start=18, margin_end=18, margin_top=6, margin_bottom=18)
        modes = Gtk.Box(css_classes=["linked"], halign=Gtk.Align.CENTER)
        first = None
        for key, name in farben.APPEARANCES:
            button = Gtk.ToggleButton(label=name, active=self.settings["erscheinungsbild"] == key, group=first, width_request=120)
            first = first or button
            button.connect("toggled", lambda b, k=key: b.get_active() and (self.choose_look("erscheinungsbild", k), refresh()))
            modes.append(button)
        page.append(modes)
        note = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, css_classes=["lichat-subtitle"])
        page.append(note)
        cards = []

        def refresh():
            chosen = farben.find(self.settings["farben"])
            single = farben.is_foreign(chosen) and not ("hell" in chosen and "dunkel" in chosen)
            note.set_label(f"„{chosen['name']}“ gibt es nur in einer Fassung – sie gilt in Hell und Dunkel." if single
                           else "Gilt nur für LiChat auf diesem Rechner. Automatisch folgt dem System.")
            for card in cards:
                card.mark(self.settings["farben"], self.wants_dark())

        def grid(model):
            factory = Gtk.SignalListItemFactory()

            def setup(_factory, item):
                card = LookCard(lambda key: (self.choose_look("farben", key), refresh()))
                cards.append(card)
                item.set_child(card)
                item.set_activatable(False)
                item.set_selectable(False)
                item.set_focusable(False)

            factory.connect("setup", setup)
            factory.connect("bind", lambda _f, item: item.get_child().show(item.get_item().get_string(), self.settings["farben"], self.wants_dark()))
            factory.connect("teardown", lambda _f, item: item.get_child() in cards and cards.remove(item.get_child()))
            return Gtk.GridView(model=Gtk.NoSelection(model=model), factory=factory, min_columns=2, max_columns=6, css_classes=["lichat-look-grid"])

        own, more = farben.table()
        flow = Gtk.FlowBox(min_children_per_line=3, max_children_per_line=7, homogeneous=True, selection_mode=Gtk.SelectionMode.NONE)
        for combination in own:
            card = LookCard(lambda key: (self.choose_look("farben", key), refresh()))
            card.show(combination["id"], self.settings["farben"], self.wants_dark())
            cards.append(card)
            flow.append(card)
            card.get_parent().set_focusable(False)
        page.append(flow)
        shown = Gtk.StringList.new([c["id"] for c in more])
        search = Gtk.SearchEntry(placeholder_text="Palette suchen")
        search.connect("search-changed", lambda e: shown.splice(0, shown.get_n_items(), [c["id"] for c in farben.search(e.get_text())]))
        # only this list scrolls: its cards are built as they come into view
        scroller = Gtk.ScrolledWindow(child=grid(shown), vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        many = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=farben.is_foreign(farben.find(self.settings["farben"])))
        many.append(search)
        many.append(scroller)
        many.append(Gtk.Label(label=f"{len(more)} Paletten aus dem GNOME-Terminal Ptyxis (GPL-3)", css_classes=["lichat-subtitle"]))
        toggle = Gtk.Button(css_classes=["flat", "lichat-link"], halign=Gtk.Align.CENTER)

        def label():
            toggle.set_label("Weitere Farben ausblenden" if many.get_visible() else "Weitere Farben anzeigen")

        def open_many(*_):
            many.set_visible(not many.get_visible())
            label()
        toggle.connect("clicked", open_many)
        label()
        if more:
            page.append(toggle)
            page.append(many)
        view = Adw.ToolbarView(content=page)
        view.add_top_bar(Adw.HeaderBar())
        dialog.set_child(view)
        dialog.many, dialog.palette_search, dialog.palettes, dialog.cards, dialog.more_button = many, search, shown, cards, toggle
        manager = Adw.StyleManager.get_default()
        handler = manager.connect_after("notify::dark", lambda *_: refresh())
        dialog.connect("closed", lambda *_: manager.disconnect(handler))
        refresh()
        self.look_dialog = dialog
        dialog.present(self)

    # ------------------------------------------------------------------------------------------ account

    def open_existing(self):
        self.unopened = None
        if not (self.folder / "account.json").exists():
            return None
        try:
            try:
                key = self.key_store.load(self.folder) if self.key_store else None
            except MemoryError:
                raise
            except Exception as error:
                self.unopened = fehlertext.RING
                print(f"Fehler: Schlüsselbund – {type(error).__name__}", file=sys.stderr, flush=True)
                return None
            if self.key_store and not key and not (self.folder / "key").exists():
                self.unopened = fehlertext.RING
                return None
            return Account(self.folder, key)
        except Exception as error:           # whatever it is (a file, the memory, the keyring): the account is still there
            self.unopened = fehlertext.not_opened(error)
            print(f"Fehler: Account öffnen – {type(error).__name__}", file=sys.stderr, flush=True)
            return None

    def show_link_setup(self):
        """A second device (card da5cbfcb), like Signal: this one shows a code, the existing device accepts it."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, css_classes=["lichat-setup"],
                      halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, width_request=360)
        logo = avatar("Li Chat", 72)
        logo.set_halign(Gtk.Align.CENTER)
        box.append(logo)
        box.append(Gtk.Label(label="Mit vorhandenem Gerät verbinden", css_classes=["lichat-big"], margin_top=8))
        server = Gtk.Entry(text=self.f_server.get_text() if hasattr(self, "f_server") else "",
                           placeholder_text="Server (https://…)", css_classes=["lichat-field"])
        box.append(server)
        box.append(Gtk.Label(label="Dieselbe Adresse wie auf deinem anderen Gerät. Auf dem Handy steht sie in den Einstellungen unter „Verbindung“, am Rechner auch dort oder unter „Geräte“.", wrap=True, max_width_chars=44,
                             css_classes=["lichat-subtitle"], xalign=0))
        self.link_code = Gtk.Label(css_classes=["lichat-code"], visible=False)
        box.append(self.link_code)
        self.link_note = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=44, css_classes=["lichat-subtitle"])
        box.append(self.link_note)
        show = Gtk.Button(label="Code anzeigen", css_classes=["lichat-blue"], halign=Gtk.Align.CENTER)
        box.append(show)
        # the human confirms the number on this device too, before it signs in.
        self.link_ok = Gtk.Button(label="Ja, gleiche Zahl", css_classes=["lichat-blue"], halign=Gtk.Align.CENTER, visible=False)
        box.append(self.link_ok)
        back = Gtk.Button(label="Abbrechen", css_classes=["flat", "lichat-link"], halign=Gtk.Align.CENTER)
        back.connect("clicked", lambda *_: (setattr(self, "linking", None), hasattr(self, "link_tone") and self.link_tone.quiet(), self.show_setup()))
        box.append(back)
        folder, store = self.folder, self.key_store

        def opened(result, error):
            if error:
                self.link_note.set_label(error)
                show.set_sensitive(True)
                return
            link, code = result, result.code
            self.linking = code
            server.set_visible(False)
            show.set_visible(False)
            self.link_code.set_label(code)
            self.link_code.set_visible(True)
            # The QR code for the phone's camera (Olaf: „per QR-Code koppeln“) – the code below it to type instead.
            from .qrcodegen import QrCode
            qr = QrCode.encode_text(link.uri, QrCode.Ecc.MEDIUM)
            self.link_qr = qr

            def draw(_area, cr, width, height):
                size = qr.get_size() + 8
                scale = min(width, height) / size
                cr.set_source_rgb(1, 1, 1)
                cr.paint()
                cr.set_source_rgb(0, 0, 0)
                for y in range(qr.get_size()):
                    for x in range(qr.get_size()):
                        if qr.get_module(x, y):
                            cr.rectangle((x + 4) * scale, (y + 4) * scale, scale + 0.5, scale + 0.5)
                cr.fill()
            area = Gtk.DrawingArea(content_width=220, content_height=220, halign=Gtk.Align.CENTER, css_classes=["lichat-qr"])
            area.set_draw_func(draw)
            area.update_property([Gtk.AccessibleProperty.LABEL], [f"QR-Code zum Koppeln, Code {code}"])
            box.insert_child_after(area, self.link_code.get_prev_sibling())
            self.link_tone = self.tone_button(lambda: link.uri)
            box.insert_child_after(self.link_tone, self.link_code)
            self.link_note.set_label("Auf deinem Handy: Einstellungen › Geräte › „Gerät hinzufügen …“ und den QR-Code scannen "
                                     "oder den Code eingeben. Er gilt 10 Minuten.\n\nWarte auf dein anderes Gerät …")

            def stopped():
                return getattr(self, "linking", None) != code

            def compare(number, error):
                """both devices show the same number; the human confirms it here („Ja, gleiche Zahl“) and there too."""
                if stopped():
                    return
                if error:
                    finished(None, error)
                    return
                area.set_visible(False)
                self.link_tone.quiet()
                self.link_tone.set_visible(False)
                self.link_code.set_label(number)
                self.link_code.update_property([Gtk.AccessibleProperty.LABEL], [f"Prüfzahl {number}"])
                self.link_note.set_label(f"Account: {link.username}\n\nSteht diese Zahl auch auf deinem anderen Gerät? "
                                         "Ist die Zahl anders oder der Account nicht deiner, brich hier ab.")
                go = threading.Event()

                def run():
                    # Wait for „Ja, gleiche Zahl“ here; meanwhile notice if the other device said no or the code ran out.
                    while getattr(self, "linking", None) == code:
                        if go.wait(0.4):
                            return Account.link_finish(folder, link, "Ubuntu", (lambda: store.create(folder)) if store else None, stopped=stopped)
                        Account.link_state(link.server, link.code, link.gone)       # raises if the code is gone
                    return None

                def confirmed(*_):
                    self.link_ok.set_visible(False)
                    self.link_ok.set_sensitive(False)
                    link.confirm_number()
                    self.link_note.set_label(f"Account: {link.username}\n\nTipp jetzt auch auf deinem anderen Gerät auf „Ja, gleiche Zahl“.")
                    go.set()
                if getattr(self, "_link_ok_handler", None):
                    self.link_ok.disconnect(self._link_ok_handler)
                self._link_ok_handler = self.link_ok.connect("clicked", confirmed)
                self.link_ok.set_sensitive(True)
                self.link_ok.set_visible(True)
                Worker.wait(run, finished)

            def finished(account, error):
                if getattr(self, "linking", None) != code:
                    return
                self.linking = None
                self.link_ok.set_visible(False)
                if error:                       # used up, however it ended – a new one is one click away
                    self.link_tone.quiet()
                    box.remove(self.link_tone)
                    box.remove(area)
                    self.link_code.set_visible(False)
                    self.link_note.set_label(error)
                    server.set_visible(True)
                    show.set_label("Neuen Code anzeigen")
                    show.set_visible(True)
                    show.set_sensitive(True)
                    return
                self.account = account
                if self.settings["hintergrund"] and not self.separate:
                    autostart(True)
                self.show_main()
            Worker.wait(lambda: link.agree(stopped=stopped), compare)

        def start(*_):
            show.set_sensitive(False)
            self.link_note.set_label("")
            url = complete_server(server.get_text())
            if not url:
                self.link_note.set_label("Bitte die Server-Adresse eintragen.")
                show.set_sensitive(True)
                return
            server.set_text(url)
            self.worker.do(lambda: Account.link_open(url), opened)
        show.connect("clicked", start)
        page = Gtk.WindowHandle(child=box)
        page.add_css_class("lichat-setup")
        self.set_content(Adw.ToolbarView(content=page, top_bar_style=Adw.ToolbarStyle.FLAT))
        self.get_content().add_top_bar(Adw.HeaderBar(show_title=False, css_classes=["lichat-bar"]))

    def show_radio(self):
        """Which Meshtastic radio is mine (321eebee). Until one is chosen the way is not offered; nothing is opened here."""
        from . import mesh
        dialog = Adw.AlertDialog(heading="Meshtastic-Funkgerät", body="Mit einem Funkgerät schreibst du ohne Handynetz und Internet, je nach Gelände über "
                                 "Kilometer. Die andere Seite braucht auch eins. Das ist ein Versuch: Mit einem echten Gerät ist es noch nicht geprüft.")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        now, first, self.radio_choices = self.settings["funkgeraet"], None, {}
        found = [("Keins", "")] + mesh.ports()
        if now.startswith("/dev/") and now not in [path for _, path in found]:
            found.append(("Zurzeit nicht angesteckt", now))
        for label, value in found + [("Im Heimnetz, Adresse:", None)]:
            choice = Gtk.CheckButton(label=label, group=first)
            first = first or choice
            choice.set_active(value == now or value is None and bool(now) and not now.startswith("/dev/"))
            self.radio_choices[value] = choice
            box.append(choice)
        self.radio_address = Gtk.Entry(placeholder_text="zum Beispiel 192.0.2.50", text="" if now.startswith("/dev/") else now)
        self.radio_address.connect("changed", lambda e: e.get_text() and self.radio_choices[None].set_active(True))
        box.append(self.radio_address)
        dialog.set_extra_child(box)
        dialog.add_response("nein", "Abbrechen")
        dialog.add_response("ja", "Übernehmen")
        dialog.set_response_appearance("ja", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_close_response("nein")

        def chosen(_dialog, answer):
            if answer == "ja":
                value = next(v for v, c in self.radio_choices.items() if c.get_active())
                self.set_setting("funkgeraet", self.radio_address.get_text().strip() if value is None else value)
        dialog.connect("response", chosen)
        self.radio_dialog = dialog          # for the GUI test
        dialog.present(self)

    def show_devices(self):
        """My devices (card da5cbfcb): this one, the others with „Abmelden“ (asked twice), „Gerät hinzufügen“ with the code
        the new device shows."""
        dialog = Adw.AlertDialog(heading="Geräte",
                                 body="Ein neues Gerät bekommt deinen Verlauf und liest mit, was danach kommt. "
                                      "Gerätenamen bleiben auf dem Gerät, der Server kennt sie nicht. "
                                      "Wie viele Geräte du hast und hattest, kann jeder Account auf deinem Server abrufen.")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(rows)
        # 86741e56: the new device asks for it
        box.append(Gtk.Label(label=f"Dein Server: {self.account.info['server']}", selectable=True, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, margin_top=8,
                             css_classes=["lichat-subtitle"]))
        code = Gtk.Entry(placeholder_text="Code vom neuen Gerät", margin_top=8)
        add = Gtk.Button(label="Gerät hinzufügen", css_classes=["suggested-action"])
        note = Gtk.Label(wrap=True, xalign=0, css_classes=["lichat-subtitle"])
        hear = Gtk.Button(label="Per Ton empfangen", css_classes=["flat"])
        hear.connect("clicked", lambda *_: self.listen("koppeln", dialog, lambda uri: (code.set_text(uri), link())))
        box.append(code)
        box.append(add)
        box.append(hear)
        box.append(note)
        dialog.set_extra_child(box)
        dialog.add_response("fertig", "Fertig")
        account = self.account

        def show(devices, error=None):
            while (child := rows.get_first_child()) is not None:
                rows.remove(child)
            note.set_label(error or "")
            for d in devices or []:
                line = Gtk.Box(spacing=8)
                since = time.strftime("%d.%m.%Y, %H:%M", time.localtime(d["since"])) if d["since"] else "?"
                title = ("Dieses Gerät" + (f" ({d['name']})" if d["name"] else "")) if d["this"] else "Gerät"
                about = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
                about.append(Gtk.Label(label=f"{title} – seit {since}", xalign=0))
                if not d["bestaetigt"]:
                    about.append(Gtk.Label(label="Nicht bestätigt", xalign=0, css_classes=["lichat-subtitle", "lichat-destructive"]))
                line.append(about)
                if not d["this"]:
                    out = Gtk.Button(label="Abmelden", css_classes=["flat", "lichat-destructive"])

                    def ask(button, device=d["device"], about=about):
                        if button.get_label() == "Abmelden":
                            button.set_label("Wirklich abmelden?")
                            about.append(Gtk.Label(label="Es bekommt nichts Neues mehr. Was schon darauf ist, bleibt dort lesbar.", xalign=0, wrap=True, css_classes=["lichat-subtitle"]))
                            return
                        self.worker.do(lambda: (account.remove_my_device(device), account.my_devices())[1], show)
                    out.connect("clicked", ask)
                    line.append(out)
                rows.append(line)

        def link(*_):
            typed = code.get_text().strip()
            if len(typed.replace("-", "")) < 8:
                note.set_label("Den 8-stelligen Code vom neuen Gerät eingeben.")
                return
            add.set_sensitive(False)
            note.set_label("Warte auf das neue Gerät …")

            def done(result, error):
                add.set_sensitive(True)
                code.set_text("")
                if error:
                    note.set_label(error)
                else:
                    show(*result)
                self.fill_list()
                self.show_conversation()

            def linked(request):
                """a7b6ed98: it is in, even if the history only follows."""
                device = account.confirm_link(request)
                later = "Das Gerät ist verbunden. Der Verlauf kommt nach, sobald es geht." if account.history_owed(device) else None
                return account.my_devices(), later

            def compare(request, error):
                """6c9e0340: nothing is let in before the number was compared."""
                if error:
                    done(None, error)
                    return
                self.ask_link(request, dialog, lambda yes: (
                    note.set_label("Verbinde …"),
                    Worker.wait(lambda: linked(request), done)) if yes else
                    (Worker.wait(lambda: account.reject_link(request), lambda *_: None), done(None, "Nicht verbunden.")))
            Worker.wait(lambda: account.request_link(typed), compare)
        add.connect("clicked", link)
        code.connect("activate", link)
        self.worker.do(account.my_devices, show)
        dialog.present(self)
        self.devices_dialog = dialog

    def tone_button(self, make_link, hint="Alle in Hörweite können mithören.", label="Per Ton senden"):
        """„Per Ton senden“ (327fac86): plays once per click, never by itself. [make_link] runs in the worker."""
        from .ton import Player
        player = Player()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, halign=Gtk.Align.CENTER)
        button = Gtk.Button(label=label, css_classes=["flat"], halign=Gtk.Align.CENTER)
        note = Gtk.Label(label=hint, wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=40, css_classes=["lichat-subtitle"])
        box.append(button)
        box.append(note)
        going = {"an": True}

        def finished(error):
            button.set_sensitive(True)
            button.set_label(f"Noch einmal {label[0].lower()}{label[1:]}")
            note.set_label(error or hint)

        def ready(pcm, error):
            if not going["an"]:
                return
            if error:
                finished(error)
                return
            note.set_label(f"Töne laufen, etwa {max(1, round(len(pcm) / 96000))} Sekunden …")
            player.play(pcm, finished)

        def clicked(*_):
            button.set_sensitive(False)
            button.set_label("Wird gesendet …")
            self.worker.do(lambda: Account.link_sound(make_link()), ready)
        button.connect("clicked", clicked)
        box.quiet = lambda: (going.update(an=False), player.stop())
        box.button, box.note = button, note
        return box

    def listen(self, kind, parent, accept):
        """„Per Ton empfangen“ (327fac86): the microphone until a link was heard, at most a minute. What was heard is only
        shown – accept(link) comes after a click, whoever played it."""
        from .ton import LISTEN_S, Listener
        if self.phone_holds_mic():
            return
        ear = Listener()
        dialog = Adw.AlertDialog(heading="Kontakt per Ton empfangen" if kind == "kontakt" else "Per Ton empfangen", body="Halte die Geräte nah aneinander und tippe auf dem anderen Gerät auf "
                                 f"„{'Per Ton teilen' if kind == 'kontakt' else 'Per Ton senden'}“. Das Mikrofon ist höchstens {LISTEN_S} Sekunden an, nichts wird aufgenommen.")
        level = Gtk.LevelBar(max_value=1.0, css_classes=["lichat-level"], margin_top=6, margin_bottom=6)
        for name in (Gtk.LEVEL_BAR_OFFSET_LOW, Gtk.LEVEL_BAR_OFFSET_HIGH, Gtk.LEVEL_BAR_OFFSET_FULL):
            level.remove_offset_value(name)
        note = Gtk.Label(label="Hört zu …", wrap=True, css_classes=["lichat-subtitle"])
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.append(level)
        box.append(note)
        dialog.set_extra_child(box)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.set_close_response("abbrechen")
        dialog.connect("closed", lambda *_: ear.stop())
        wanted = {"einladung": "eine Einladung", "kontakt": "ein Kontakt", "koppeln": "ein neues Gerät"}

        def heard(found):
            link = Account.heard_link(found)
            if not link:
                note.set_label("Gehört, aber das ist kein gültiger Code von LiChat. Hört weiter zu …")
                return
            what = Account.parse_link(link)
            if what["art"] != kind:
                note.set_label(f"Gehört: {wanted[what['art']]}. Hier wird {wanted[kind]} gebraucht. Hört weiter zu …")
                return
            ear.stop()
            dialog.force_close()
            self.confirm_heard(what, link, parent, accept)

        def over(error):
            level.set_value(0)
            note.set_label(error or "Nichts gehört. Lauter stellen, näher heran und noch einmal versuchen.")
        dialog.present(parent)
        ear.start(heard, over, lambda loud: level.set_value(loud ** 0.5))
        self.listen_dialog, self.listen_note, self.listen_ear = dialog, note, ear

    def confirm_heard(self, what, link, parent, accept, by_sound=True):
        server = what["server"].removeprefix("https://")
        heading, body, yes = {
            "einladung": ("Einladung gehört", f"Server: {server}\n\nStimmt der Server? Danach gibst du deinen Namen ein.", "Übernehmen"),
            "kontakt": ("Kontakt gehört", f"Benutzername: {what.get('name')}{'@' + what['adresse'] if what.get('adresse') else ''}\nServer: {server}\n\nEin per Ton empfangener Kontakt gilt noch nicht als geprüft. "
                                          "Vergleicht dafür im Gespräch den Sicherheitscode.", "Hinzufügen und schreiben"),
            "koppeln": ("Neues Gerät gehört", f"Server: {server}\n\nEin Gerät möchte sich mit deinem Account verbinden. Als Nächstes vergleichst du eine Zahl.", "Weiter"),
        }[what["art"]]
        if not by_sound:
            heading, body = "Kontakt hinzufügen?", body.replace("Ein per Ton empfangener Kontakt gilt", "Ein weitergegebener Kontakt gilt")
        ask = Adw.AlertDialog(heading=heading, body=body)
        ask.add_response("nein", "Abbrechen")
        ask.add_response("ja", yes)
        ask.set_response_appearance("ja", Adw.ResponseAppearance.SUGGESTED)
        ask.set_close_response("nein")
        ask.set_default_response("nein")
        ask.connect("response", lambda _d, response: response == "ja" and accept(link))
        ask.present(parent)
        self.heard_dialog = ask

    def ask_link(self, request, parent, answer):
        """The number both devices show, „Ja, gleiche Zahl“ (as on the new one, and on Android) only by hand – Enter and closing mean no."""
        ask = Adw.AlertDialog(heading="Neues Gerät verbinden?",
                              body="Vergleiche die Zahl mit der auf dem neuen Gerät. Stimmt sie überein, bekommt es deinen ganzen Verlauf. "
                                   "Zeigt es eine andere oder keine Zahl, gehört der Code nicht zu deinem Gerät.")
        ask.set_extra_child(Gtk.Label(label=request["number"], css_classes=["lichat-code"], selectable=False))
        ask.add_response("nein", "Nein")
        ask.add_response("ja", "Ja, gleiche Zahl")
        ask.set_response_appearance("ja", Adw.ResponseAppearance.SUGGESTED)
        ask.set_close_response("nein")
        ask.set_default_response("nein")
        ask.connect("response", lambda _dialog, response: answer(response == "ja"))
        ask.present(parent)
        self.link_dialog = ask

    # ------------------------------------------------------------------------------------------ main window

    SHORTCUTS = (
        # Like Messages on the Mac, with Strg for ⌘ (Michelle 9b3b15d0)
        ("<Control>n", "start_composing"), ("<Control>f", "focus_search"), ("<Control>e", "edit_last"),
        ("<Control>r", "reply_last"), ("<Control>t", "tapback_last"), ("<Control><Shift>u", "toggle_unread"),
        ("<Control><Alt>i", "open_info"), ("<Control>g", "ask_date"), ("<Control>Tab", "next_chat"), ("<Control><Shift>Tab", "previous_chat"),
        ("<Control>ISO_Left_Tab", "previous_chat"), ("<Control><Alt>m", "mute_here"), ("<Control>w", "close"), ("F10", "open_menu_bar"), ("<Control>comma", "show_settings"),
        ("<Control>plus|<Control><Shift>plus|<Control>KP_Add", "text_bigger"), ("<Control>minus|<Control>KP_Subtract", "text_smaller"), ("<Control>0|<Control>KP_0", "text_normal"),
        ("<Control>question|<Control><Shift>question|<Control>F1", "show_shortcuts"),
    ) + tuple((f"<Control>{n}", f"pinned_{n}") for n in range(1, 10))

    def add_shortcuts(self):
        controller = Gtk.ShortcutController(propagation_phase=Gtk.PropagationPhase.CAPTURE, scope=Gtk.ShortcutScope.GLOBAL)
        for trigger, name in self.SHORTCUTS:
            if name.startswith("pinned_"):
                job = lambda *_a, n=int(name[-1]): self.open_number(n)  # noqa: E731
            else:
                job = lambda *_a, m=getattr(self, name): (m(), True)[1]  # noqa: E731
            controller.add_shortcut(Gtk.Shortcut(trigger=Gtk.ShortcutTrigger.parse_string(trigger), action=Gtk.CallbackAction.new(job)))
        self.add_controller(controller)
        self.shortcuts = controller

    def focus_search(self):
        self.search.grab_focus()

    def last_message(self, mine):
        if not self.current:
            return None
        return next((m for m in reversed(self.account.chats[self.current]["messages"]) if m.get("mid") and not m.get("geloescht") and not m.get("morse")
                     and not m.get("zurueckgerufen") and (m.get("from") == self.account.username) == mine), None)

    def edit_last(self):
        message = self.last_message(True)
        if message and self.account.can_edit(message):
            self.start_edit(message)

    def reply_last(self):
        message = self.last_message(False)
        if message:
            self.start_reply(message)

    def tapback_last(self):
        message = self.last_message(False)
        if message and message.get("mid") in getattr(self, "bubble_of", {}):
            self.message_menu(self.current, message, self.bubble_of[message["mid"]])

    def toggle_unread(self):
        if self.current:
            job = self.account.mark_read if self.account.unread(self.current) else self.account.mark_unread
            cid = self.current
            self.worker.do(lambda: job(cid), lambda *_: self.fill_list())

    def open_info(self):
        if self.current and self.info.get_visible():
            self.info.popup()

    def step_chat(self, step):
        order = self.account.pinned() + self.ordered()
        if not order:
            return
        index = order.index(self.current) if self.current in order else -1
        self.open_chat(order[(index + step) % len(order)])

    def next_chat(self):
        self.step_chat(1)

    def previous_chat(self):
        self.step_chat(-1)

    def open_number(self, n):
        """Strg+1…9: the pinned conversations first (like ⌘1…9 on the Mac), then the list."""
        order = self.account.pinned() + self.ordered()
        if len(order) >= n:
            self.open_chat(order[n - 1])
        return True

    def show_main(self):
        get_ready()
        self.close_settings()
        # Sidebar: search and „Neue Nachricht“ on top, the conversations below.
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["lichat-sidebar"], width_request=300)
        bar = Adw.HeaderBar(show_title=False, show_end_title_buttons=False, css_classes=["lichat-bar"])
        new = Gtk.Button(icon_name="document-edit-symbolic", css_classes=["lichat-tool"], tooltip_text="Neue Nachricht")
        new.connect("clicked", lambda *_: self.start_composing())
        self.share_menu(new)
        bar.pack_end(new)
        menu = Gio.Menu()                 # all there is to set; how it is shown: einstellungen_view.py (d5424131)
        menu.append("Im Hintergrund empfangen und beim Anmelden starten", "win.hintergrund")
        menu.append("Absender und Text in Mitteilungen zeigen", "win.vorschau")
        menu.append("Mitteilungstöne …", "win.toene")
        menu.append("Darstellung …", "win.darstellung")
        menu.append("Fotos in hoher Qualität senden", "win.fotos_hoch")
        menu.append("Vorschau für Links erstellen", "win.linkvorschau")
        menu.append("Lesebestätigungen senden", "win.lesebestaetigungen")
        menu.append("Sprachnachrichten 2 Minuten nach dem Anhören löschen", "win.sprache_verfaellt")
        menu.append("Tipp-Anzeige senden", "win.tippanzeige")
        self.main_menu = menu
        menu.append("Wege ohne Netz unter „+“ anbieten", "win.koppler")
        menu.append("Hinweis vor dem Senden", "win.kopplungshinweise")
        call = Gio.MenuItem.new("Rundruf an alle, die zuhören …", "win.rundruf")
        call.set_attribute_value("hidden-when", GLib.Variant.new_string("action-disabled"))          # „Wege ohne Netz“ switched off: this one, too
        menu.append_item(call)
        menu.append("Meshtastic-Funkgerät (Versuch) …", "win.funkgeraet")
        menu.append("Name ändern …", "win.name")
        menu.append("Geräte …", "win.geraete")
        menu.append("Sicherung …", "win.sicherung")
        menu.append("Speicher …", "win.speicher")
        menu.append("Profilbild wählen …", "win.bild")
        menu.append("Was andere sehen …", "win.sehen")
        menu.append("Tastaturkurzbefehle", "win.kurzbefehle")
        menu.append("Über LiChat", "win.ueber")
        menu.append("LiChat beenden", "win.beenden")
        menu.append("Account löschen …", "win.kontoloeschen")
        for name in ("hintergrund", "vorschau", "fotos_hoch"):
            action = Gio.SimpleAction.new_stateful(name, None, GLib.Variant.new_boolean(self.settings[name]))
            action.connect("change-state", self.on_setting)
            self.add_action(action)
        # Read receipts (Olaf: off by default like the iPhone, on with a tap) – mutual: off means no blue ticks either.
        receipts = Gio.SimpleAction.new_stateful("lesebestaetigungen", None, GLib.Variant.new_boolean(self.account.read_receipts))
        receipts.connect("change-state", self.on_receipts)
        self.add_action(receipts)
        # „… tippt“ (Olaf 09.10.): off by default, mutual like the read receipts.
        typing = Gio.SimpleAction.new_stateful("tippanzeige", None, GLib.Variant.new_boolean(self.account.typing_indicator))
        typing.connect("change-state", self.on_typing_setting)
        self.add_action(typing)
        hints = Gio.SimpleAction.new_stateful("kopplungshinweise", None, GLib.Variant.new_boolean(self.account.coupling_hints))
        hints.connect("change-state", self.on_hint_setting)
        self.add_action(hints)
        expires = Gio.SimpleAction.new_stateful("sprache_verfaellt", None, GLib.Variant.new_boolean(self.account.voice_expires))
        expires.connect("change-state", self.on_expiry_setting)
        self.add_action(expires)
        # Requests from other servers (8cfc426b): on by default; in the menu once my server is connected with others.
        wanted = Gio.SimpleAction.new_stateful("anfragen", None, GLib.Variant.new_boolean(self.account.requests_wanted))
        wanted.connect("change-state", self.on_requests_setting)
        self.add_action(wanted)
        waiting = Gio.SimpleAction.new("anfragenliste", None)
        waiting.connect("activate", lambda *_: self.show_requests())
        self.add_action(waiting)
        fediverse = Gio.SimpleAction.new("fediverse", None)
        fediverse.connect("activate", lambda *_: self.show_fedi())
        self.add_action(fediverse)
        self.requests_in_menu = False
        # Messages by sound (f0e9923d, 68425a40): offered from the start, only this device can hide it – nothing sounds or listens before a tap there.
        sound = Gio.SimpleAction.new_stateful("koppler", None, GLib.Variant.new_boolean(self.account.sound_on))
        sound.connect("change-state", self.on_sound_setting)
        self.add_action(sound)
        devices_action = Gio.SimpleAction.new("geraete", None)
        devices_action.connect("activate", lambda *_: self.show_devices())
        self.add_action(devices_action)
        radio = Gio.SimpleAction.new("funkgeraet", None)
        radio.connect("activate", lambda *_: self.show_radio())
        self.add_action(radio)
        calls = Gio.SimpleAction.new("rundruf", None)
        calls.set_enabled(self.account.sound_on)
        sound.connect("notify::state", lambda *_: calls.set_enabled(sound.get_state().get_boolean()))
        calls.connect("activate", lambda *_: self.open_calls())
        self.add_action(calls)
        look = Gio.SimpleAction.new("darstellung", None)
        look.connect("activate", lambda *_: self.show_look())
        self.add_action(look)
        name_action = Gio.SimpleAction.new("name", None)
        name_action.connect("activate", lambda *_: self.edit_name())
        self.add_action(name_action)
        picture_action = Gio.SimpleAction.new("bild", None)
        picture_action.connect("activate", lambda *_: self.choose_picture())
        self.add_action(picture_action)
        previews = Gio.SimpleAction.new_stateful("linkvorschau", None, GLib.Variant.new_boolean(self.settings["linkvorschau"]))
        previews.connect("change-state", self.on_link_previews)
        self.add_action(previews)
        tones_action = Gio.SimpleAction.new("toene", None)
        tones_action.connect("activate", lambda *_: self.show_general_tones())
        self.add_action(tones_action)
        seen_action = Gio.SimpleAction.new("sehen", None)
        seen_action.connect("activate", lambda *_: self.show_seen())
        self.add_action(seen_action)
        keys_action = Gio.SimpleAction.new("kurzbefehle", None)
        keys_action.connect("activate", lambda *_: self.show_shortcuts())
        self.add_action(keys_action)
        about = Gio.SimpleAction.new("ueber", None)
        about.connect("activate", lambda *_: self.show_about())
        self.add_action(about)
        end_action = Gio.SimpleAction.new("kontoloeschen", None)
        end_action.connect("activate", lambda *_: self.ask_account_end())
        self.add_action(end_action)
        quit_action = Gio.SimpleAction.new("beenden", None)
        quit_action.connect("activate", lambda *_: self.quit_all())
        self.add_action(quit_action)
        self.menu_button = Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=self.small_menu(), css_classes=["lichat-tool"], tooltip_text="Menü")
        bar.pack_start(self.menu_button)
        self.invite_setup()
        # Filter like the Mac's „Darstellung › Filter“ (1f800b4f, a0ceee6e).
        self.filter = "alle"
        filters = Gio.Menu()
        for key, label in (("alle", "Alle"), ("bekannt", "Bekannte"), ("unbekannt", "Unbekannte"),
                           ("ungelesen", "Ungelesen"), ("archiviert", "Archiviert"), ("geloescht", "Zuletzt gelöscht")):
            filters.append(label, f"win.filter::{key}")
        filter_action = Gio.SimpleAction.new_stateful("filter", GLib.VariantType.new("s"), GLib.Variant.new_string("alle"))
        filter_action.connect("change-state", self.on_filter)
        self.add_action(filter_action)
        self.filter_button = Gtk.MenuButton(icon_name="view-list-symbolic", menu_model=filters, css_classes=["lichat-tool"],
                                            tooltip_text="Filter")
        bar.pack_end(self.filter_button)
        sidebar.append(Gtk.WindowHandle(child=bar))
        self.search = Gtk.SearchEntry(placeholder_text="Suchen", css_classes=["lichat-search"])
        self.search.connect("search-changed", lambda *_: self.fill_list())
        sidebar.append(self.search)
        sidebar.append(self.make_status_row())
        # Pinned conversations as big round pictures on top, three in a row (206118bf).
        self.pins = Gtk.FlowBox(max_children_per_line=3, min_children_per_line=3, selection_mode=Gtk.SelectionMode.NONE,
                                homogeneous=True, css_classes=["lichat-pins"], margin_start=8, margin_end=8, visible=False)
        sidebar.append(self.pins)
        self.filter_label = Gtk.Label(css_classes=["lichat-filter"], xalign=0, margin_start=16, visible=False)
        sidebar.append(self.filter_label)
        self.requests_button = Gtk.Button(css_classes=["flat", "lichat-requests"], margin_start=8, margin_end=8, visible=False)
        self.requests_button.connect("clicked", lambda *_: self.show_requests())
        sidebar.append(self.requests_button)
        self.joining_button = Gtk.Button(css_classes=["flat", "lichat-requests"], margin_start=8, margin_end=8, visible=False)
        self.joining_button.connect("clicked", lambda *_: self.show_joining())
        sidebar.append(self.joining_button)
        sidebar.append(self.archive_row())
        self.list = Gtk.ListBox(css_classes=["lichat-list"], selection_mode=Gtk.SelectionMode.SINGLE)
        self.list.set_tab_behavior(Gtk.ListTabBehavior.ITEM)          # Tab goes on to what comes next; the arrow keys open another conversation (c3946af2)
        self.list.connect("row-selected", self.on_row)
        self.list.connect("row-activated", lambda *_: self.write_here())          # a click or Return; the arrow keys stay in the list
        self.list_rows = {}               # built anew with another account: the rows of the old list are none of this one
        sidebar.append(Gtk.ScrolledWindow(child=self.list, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))

        # The conversation: name on top, the bubbles, the input line.
        self.pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["lichat-pane"], hexpand=True)
        top = Adw.HeaderBar(css_classes=["lichat-bar"], show_start_title_buttons=False)
        self.title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        top.set_title_widget(self.title_box)
        self.info = Gtk.MenuButton(icon_name="dialog-information-symbolic", css_classes=["lichat-tool"], tooltip_text="Informationen",
                                   visible=False)
        self.info.set_create_popup_func(self.fill_info)
        top.pack_end(self.info)
        top.pack_end(self.phone_receiver())
        top.pack_end(self.phone_camera())
        self.pane.append(Gtk.WindowHandle(child=top))
        self.pane.append(Gtk.Box(css_classes=["lichat-hairline"]))
        # f046: the pinned message under the title, for everyone – a click jumps to it, ✕ takes it off
        self.pin_bar = Gtk.Box(spacing=8, css_classes=["lichat-pinbar"], visible=False)
        self.pin_label = Gtk.Button(css_classes=["flat"], hexpand=True)
        self.pin_label.connect("clicked", lambda *_: self.to_pinned())
        unpin = Gtk.Button(icon_name="window-close-symbolic", css_classes=["flat", "circular"], tooltip_text="Nicht mehr anheften")
        unpin.connect("clicked", lambda *_: self.pin(self.current, None))
        self.pin_bar.append(self.pin_label)
        self.pin_bar.append(unpin)
        self.pane.append(self.pin_bar)
        self.to_line = Gtk.Box(spacing=6, margin_start=16, margin_end=16, margin_top=8, margin_bottom=8, visible=False)
        self.to_line.append(Gtk.Label(label="An:", css_classes=["lichat-to"]))
        self.to_entry = Gtk.Entry(placeholder_text="Benutzernamen, durch Komma getrennt", hexpand=True, css_classes=["lichat-to-entry"],
                                  input_hints=Gtk.InputHints.NO_SPELLCHECK | Gtk.InputHints.LOWERCASE)
        self.to_entry.connect("activate", lambda *_: self.input.grab_focus())
        self.to_line.append(self.to_entry)
        # 89aae55d (Olaf 10.10.): nobody has to type an exact user name – my code, someone's code or PIN, people I know
        self.contact_button = Gtk.MenuButton(label="Kontakt", css_classes=["flat"], tooltip_text="QR-Code, PIN oder bekannte Personen")
        self.contact_button.set_create_popup_func(self.fill_contact_menu)
        self.to_line.append(self.contact_button)
        group = self.group_button = Gtk.Button(label="Neue Gruppe", css_classes=["flat"], tooltip_text="Personen auswählen, ohne etwas einzutippen")
        group.connect("clicked", lambda *_: self.new_group())
        self.contact_button.bind_property("visible", group, "visible", GObject.BindingFlags.SYNC_CREATE)
        self.to_line.append(group)
        self.pane.append(self.to_line)
        self.fedi_setup()
        self.to_hairline = Gtk.Box(css_classes=["lichat-hairline"], visible=False)
        self.pane.append(self.to_hairline)
        self.to_notes = self.notes_entry(self.open_notes, 10)          # „Notiz an mich“ (807d3617)
        self.to_notes.set_visible(False)
        self.pane.append(self.to_notes)
        self.pane.append(self.fedi_words)
        self.bubbles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_start=16, margin_end=16,
                               margin_top=8, margin_bottom=8, valign=Gtk.Align.END)
        self.transcript_setup()
        self.scroller = Gtk.ScrolledWindow(child=self.bubbles, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           css_classes=["lichat-transcript"])
        # f0-07, like Messages on the Mac: two fingers to the left on the touchpad show every message's time at the right,
        # letting go hides them; two fingers to the right on a bubble answer it.
        self.peek_times, self.peek_dx, self.peek_timer = [], 0.0, 0
        swipe = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.HORIZONTAL)
        swipe.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        swipe.connect("scroll", self.peek_scrolled)
        swipe.connect("scroll-end", lambda *_: self.peek(False))
        self.scroller.add_controller(swipe)
        self.peek_swipe = swipe
        # The end stays in view – new bubbles, „•••“, a narrower window (cards 0c01f599, be8f93c3). Reading further up,
        # a new message shows „↓ Neue Nachricht“ instead of pulling the view away.
        self.stick, self.upper, self.unseen, self.shown, self.end_pending = True, 0.0, 0, None, False
        adjustment = self.scroller.get_vadjustment()
        adjustment.connect("changed", self.keep_end)
        adjustment.connect("value-changed", self.followed)
        self.new_pill = Gtk.Button(label="↓ Neue Nachricht", css_classes=["lichat-new-pill"], halign=Gtk.Align.CENTER,
                                   valign=Gtk.Align.END, margin_bottom=10, visible=False)
        self.new_pill.connect("clicked", lambda *_: self.to_end())
        overlay = Gtk.Overlay(child=self.scroller, vexpand=True)
        # f014: Konfetti, Ballons, Liebe, Feuerwerk over the conversation – drawn here, clicks go through
        self.effect_area = Gtk.DrawingArea(can_target=False, visible=False)
        self.effect_area.set_draw_func(self.draw_screen_effect)
        overlay.add_overlay(self.effect_area)
        overlay.add_overlay(self.new_pill)
        self.first_pill = Gtk.Button(css_classes=["lichat-new-pill"], halign=Gtk.Align.CENTER, valign=Gtk.Align.START, margin_top=10, visible=False)
        self.first_pill.connect("clicked", lambda *_: self.to_first_unread())
        overlay.add_overlay(self.first_pill)
        overlay.add_overlay(self.voice_bar())
        self.shown_unread_for, self.unread_then = None, []
        self.pane.append(overlay)
        self.notice = Gtk.Label(accessible_role=Gtk.AccessibleRole.STATUS, css_classes=["lichat-notice"], visible=False, margin_bottom=4, margin_start=16, margin_end=16, wrap=True, justify=Gtk.Justification.CENTER)
        self.pane.append(self.notice)
        self.offline = False
        self.sound_offer = Gtk.Box(spacing=10, margin_start=16, margin_end=16, margin_top=4, margin_bottom=2, visible=False, css_classes=["lichat-sound-bar"])
        self.sound_offer.append(Gtk.Image(icon_name="lichat-akustik-symbolic", pixel_size=20, css_classes=["lichat-sound-sign"]))
        self.sound_offer_text = Gtk.Label(xalign=0, hexpand=True, wrap=True, accessible_role=Gtk.AccessibleRole.STATUS)
        self.sound_offer.append(self.sound_offer_text)
        by_radio = Gtk.Button(label="Per Bluetooth", css_classes=["flat", "lichat-sound-sign"], valign=Gtk.Align.CENTER)
        by_radio.connect("clicked", lambda *_: self.talk_by_sound(True))
        self.sound_offer.append(by_radio)
        self.sound_offer_radio = by_radio          # not in groups
        offer = Gtk.Button(label="Per Ton", css_classes=["flat", "lichat-sound-sign"], valign=Gtk.Align.CENTER)
        offer.connect("clicked", lambda *_: self.talk_by_sound())
        self.sound_offer.append(offer)
        self.pane.append(self.sound_offer)
        self.pane.append(self.hint_card())
        self.pane.append(self.call_offer())
        # A device nobody confirmed, or other devices than before (geraeteliste.py): what it is, and the ways out
        self.question_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=16, margin_end=16, margin_top=4, margin_bottom=2,
                                    visible=False, css_classes=["lichat-sound-bar"])
        self.question_text = Gtk.Label(xalign=0, wrap=True, accessible_role=Gtk.AccessibleRole.STATUS)
        # several devices and long names: scrolled, never cut off – and the bar for it stays in sight
        self.question_bar.append(Gtk.ScrolledWindow(child=self.question_text, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=160,
                                                    overlay_scrolling=False))
        self.question_ways = Adw.WrapBox(child_spacing=8, line_spacing=4, align=1)
        self.question_bar.append(self.question_ways)
        self.pane.append(self.question_bar)
        self.reply_to = None
        self.editing = None
        self.reply_line = Gtk.Box(spacing=8, margin_start=16, margin_end=16, margin_top=4, visible=False, css_classes=["lichat-replying"])
        self.reply_label = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, css_classes=["lichat-quote"])
        self.reply_line.append(self.reply_label)
        cancel = Gtk.Button(icon_name="window-close-symbolic", css_classes=["flat", "circular"], tooltip_text="Antwort aufheben")
        cancel.connect("clicked", lambda *_: self.end_reply())
        self.reply_line.append(cancel)
        self.pane.append(self.reply_line)
        self.pane.append(self.preview_line())
        line = Gtk.Box(spacing=8, margin_start=16, margin_end=16, margin_bottom=12, margin_top=4)
        # ⊕ like Messages on the Mac: a photo, a video, a voice recording or any file (card 9780f3a0).
        attach = Gtk.Button(icon_name="list-add-symbolic", css_classes=["lichat-tool", "lichat-attach"], tooltip_text="Anhang …",
                            valign=Gtk.Align.CENTER)
        attach.connect("clicked", lambda button: self.attachment_menu(button))
        self.attach_button = attach
        line.append(attach)
        # Capital letters at the start of a sentence, spelling checked (Olaf c81920e8: the keyboard wrote everything small).
        self.input = Composer("LiChat", ["lichat-input"],
                              Gtk.InputHints.UPPERCASE_SENTENCES | Gtk.InputHints.SPELLCHECK | Gtk.InputHints.EMOJI)
        self.input.connect("activate", lambda *_: self.send())
        self.input.connect("changed", self.typed)
        self.input.connect("changed", self.show_morse_length)
        self.input.connect("changed", self.keep_draft)
        self.input.connect("changed", lambda *_: getattr(self, "sound_bar", None) is not None and self.sound_talk.rest())
        self.input.connect("changed", self.suggest_mentions)
        self.input.connect("changed", self.preview_typed)
        self.input.on_tab = lambda: getattr(self, "sum_result", None) is not None and (self.insert_result(self.sum_result) or True)
        self.typing_timer = 0
        line.append(self.input)
        # f0-05/f0-12, like Messages on the Mac: with the field empty a microphone at its end – a click records, Enter sends text.
        self.mic = Gtk.Button(icon_name="audio-input-microphone-symbolic", css_classes=["lichat-tool"], valign=Gtk.Align.CENTER,
                              tooltip_text="Sprachnachricht aufnehmen")
        self.mic.update_property([Gtk.AccessibleProperty.LABEL], ["Sprachnachricht aufnehmen"])
        self.mic.connect("clicked", lambda *_: self.record())
        self.mic_held()
        self.input.connect("changed", lambda *_: self.show_mic())
        line.append(self.recording_line())          # before the microphone, so it stays under the finger while it is held
        line.append(self.mic)
        self.send_button = Gtk.Button(label="↑", css_classes=["circular", "lichat-send"], tooltip_text="Senden", valign=Gtk.Align.CENTER, visible=False,
                                      focus_on_click=False)           # in the microphone's place as soon as something waits (Olaf 28.12.)
        self.send_button.update_property([Gtk.AccessibleProperty.LABEL], ["Senden"])
        self.send_button.connect("clicked", lambda *_: (self.send(), self.input_again()))
        line.append(self.send_button)
        self.sound_send = Gtk.Button(icon_name="lichat-akustik-symbolic", css_classes=["lichat-sound-send", "circular"], valign=Gtk.Align.CENTER,
                                     tooltip_text="Als Ton senden", visible=False)           # f0e9923d: only while this chat sounds
        self.sound_send.update_property([Gtk.AccessibleProperty.LABEL], ["Als Ton senden"])
        self.sound_send.connect("clicked", lambda *_: self.send_by_sound())
        line.append(self.sound_send)
        self.input_line = line
        # „@…“ in a group: the members that fit, as buttons above the input; a click writes „@name “ (card d54175ed).
        self.suggestions = Gtk.Box(spacing=6, margin_start=16, margin_end=16, margin_top=4, visible=False)
        self.pane.append(self.suggestions)
        self.pane.append(line)
        self.pane.append(self.waits_box())

        split = Gtk.Box()
        split.append(sidebar)
        split.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, css_classes=["lichat-hairline"]))
        split.append(self.pane)
        self.set_content(self.update_over(self.phone_over(split)))
        self.text_setup()
        self.updates_setup()
        self.backup_setup()
        self.warn_setup()
        self.space_setup()

        if getattr(self, "shortcuts", None) is None:
            self.add_shortcuts()
        self.photos_setup()               # before the first conversation shows: its waiting photos come with it
        self.fill_list()
        self.show_conversation()
        getattr(self.account, "lichat", self.account).moved = self.upload_moved      # an attachment that goes on by itself shows it too
        self.listener = None if self.alone else Listener(getattr(self.account, "lichat", self.account), self.fetched, self.no_way, self.resent, seen=lambda: self.in_sight)
        # f020/f021: right click in the input – „Lautlos senden“, „Später senden …“
        sending = Gio.SimpleActionGroup()
        for name, action in (("lautlos", lambda *_: self.send(silent=True)), ("spaeter", lambda *_: self.ask_later())):
            item = Gio.SimpleAction.new(name, None)
            item.connect("activate", action)
            sending.add_action(item)
        self.input.view.insert_action_group("senden", sending)
        self.sending = sending
        options = Gio.Menu()
        effects = Gio.Menu()
        # grouped like the iPhone: Blase, Bildschirm, Text
        for title, keys in (("Blase", ("knall", "laut", "sanft", "tinte")), ("Bildschirm", sorted(SCREEN_EFFECTS, key=list(EFFECTS).index)),
                            ("Text", sorted(TEXT_EFFECTS, key=list(EFFECTS).index))):
            section = Gio.Menu()
            for key in keys:
                section.append(EFFECTS[key], f"senden.effekt::{key}")
            effects.append_section(title, section)
        effect = Gio.SimpleAction.new("effekt", GLib.VariantType.new("s"))
        effect.connect("activate", lambda _a, value: self.send(effect=value.get_string()))
        sending.add_action(effect)
        options.append_submenu("Mit Effekt senden", effects)
        options.append("Lautlos senden", "senden.lautlos")
        options.append("Später senden …", "senden.spaeter")
        self.input.extra.append_section(None, options)
        self.masto_setup()
        self.sticker_setup(menu)          # 32c97057: keeping time in the settings, tidying, drop and paste
        if not getattr(self, "due_timer", 0):
            self.due_timer = GLib.timeout_add_seconds(15, self.send_due)
        GLib.idle_add(self.look_for_expired)
        if not self.settings["erklaert"]:
            GLib.idle_add(self.explain_background)
        else:
            GLib.idle_add(self.ask_updates)
        self.link_later()

    # ------------------------------------------------------------------------------------------ list

    def ordered(self, everywhere=False):
        """[everywhere]: a search under „Alle“ finds what is archived, too."""
        def last(cid):
            messages = self.account.chats[cid]["messages"]
            return messages[-1]["at"] if messages else 0
        shown = self.account.filtered(getattr(self, "filter", "alle"))
        if everywhere and self.filter == "alle":
            shown = shown + self.account.filtered("archiviert")
        if getattr(self, "filter", "alle") == "alle":
            shown = [c for c in shown if not self.account.chats[c].get("angeheftet")]    # those are on top
        return sorted(shown, key=last, reverse=True)

    @locked
    def on_filter(self, action, value):
        action.set_state(value)
        self.filter = value.get_string()
        labels = {"bekannt": "Bekannte", "unbekannt": "Unbekannte", "ungelesen": "Ungelesen", "archiviert": "Archiviert", "geloescht": "Zuletzt gelöscht"}
        self.filter_label.set_label(labels.get(self.filter, ""))
        self.filter_label.set_visible(self.filter != "alle")
        self.fill_list()

    def fill_pins(self):
        while (child := self.pins.get_first_child()) is not None:
            self.pins.remove(child)
        pinned = self.account.pinned() if self.filter == "alle" else []
        for cid in pinned:
            chat = self.account.chats[cid]
            others = [u for u in chat["roster"] if u != self.account.username]
            title = self.account.title(cid)
            cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=6, margin_bottom=6)
            face = notes_picture(56) if cid == NOTES else avatar(      # by its id, as in the list
                title, 56, self.account.picture(others[0]) if len(others) == 1 else self.account.group_picture(cid))
            face.set_halign(Gtk.Align.CENTER)
            overlay = Gtk.Overlay(child=face, halign=Gtk.Align.CENTER)
            if self.account.unread(cid) and cid != self.current:
                overlay.add_overlay(Gtk.Box(css_classes=["lichat-unread"], halign=Gtk.Align.START, valign=Gtk.Align.START))
            if self.account.question(cid):
                overlay.add_overlay(warnung_view.sign(halign=Gtk.Align.END, valign=Gtk.Align.END))
            cell.append(overlay)
            cell.append(Gtk.Label(label=title, ellipsize=Pango.EllipsizeMode.END, max_width_chars=10, css_classes=["lichat-pin-name"]))
            if self.account.is_fedi(cid):
                cell.append(Gtk.Label(label="Fediverse", css_classes=["lichat-fedi-sign"], halign=Gtk.Align.CENTER, tooltip_text=OPEN_LINE))
            button = Gtk.Button(child=cell, css_classes=["flat", "lichat-pin"] + (["lichat-pin-on"] if cid == self.current else []),
                                tooltip_text=title)
            button.connect("clicked", lambda _b, c=cid: self.open_chat(c))
            self.add_row_menu(button, cid)
            self.pins.append(button)
        self.pins.set_visible(bool(pinned))

    def ask_purge(self, cid, job):
        dialog = Adw.AlertDialog(heading="Endgültig löschen?", body=f"„{self.account.title(cid)}“ lässt sich danach nicht wiederherstellen.")
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("ja", "Endgültig löschen")
        dialog.set_response_appearance("ja", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("abbrechen")
        dialog.set_default_response("abbrechen")          # Enter never removes anything
        dialog.connect("response", lambda _d, answer: self.worker.do(job, lambda *_: self.after_list_change(cid)) if answer == "ja" else None)
        self.purge_dialog = dialog          # for the GUI test
        dialog.present(self)

    def add_row_menu(self, widget, cid):
        """Right click on a conversation (list or pinned): anheften, (un)gelesen, stumm, löschen – or, in „Zuletzt
        gelöscht“, wiederherstellen / endgültig löschen."""
        def show(gesture, *_):
            widget = gesture.get_widget()        # not from outside: the widget holds this gesture and would never go
            if widget is None or cid not in self.account.chats:
                return
            chat = self.account.chats[cid]
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_start=6, margin_end=6, margin_top=6, margin_bottom=6)
            popover = Gtk.Popover(child=box)
            entries = []
            if self.filter == "geloescht":
                entries = [("Wiederherstellen", lambda: self.account.restore(cid)),
                           ("Endgültig löschen …", lambda: self.account.purge(cid))]
            else:
                archived = self.account.archived(cid)
                entries = ([] if archived else [("Nicht mehr anheften" if chat.get("angeheftet") else "Anheften", lambda: self.account.pin(cid, not chat.get("angeheftet")))]) + [
                           ("Als gelesen markieren" if self.account.unread(cid) else "Als ungelesen markieren",
                            lambda: self.account.mark_read(cid) if self.account.unread(cid) else self.account.mark_unread(cid)),
                           ("Hinweise einblenden" if chat.get("stumm") else "Hinweise ausblenden", lambda: self.account.mute(cid, not chat.get("stumm"))),
                           ("Aus dem Archiv holen" if archived else "Archivieren", lambda: self.account.archive(cid, not archived)),
                           ("Gespräch löschen …", lambda: self.account.delete_chat(cid))]
                if cid == NOTES:
                    entries = [e for e in entries if not e[0].startswith(("Als ", "Hinweise "))]
            for label, job in entries:
                item = Gtk.Button(label=label, css_classes=["flat"] + (["lichat-destructive"] if "löschen" in label else []))
                if is_masto(cid) and "löschen" in label:           # asked first: it goes only from this device
                    item.connect("clicked", lambda *_: (popover.popdown(), self.masto_delete_chat(cid)))
                elif label.startswith("Endgültig"):                # this cannot be undone (b29a8fec)
                    item.connect("clicked", lambda _b, j=job: (popover.popdown(), self.ask_purge(cid, j)))
                else:
                    item.connect("clicked", lambda _b, j=job: (popover.popdown(), self.worker.do(j, lambda *_: self.after_list_change(cid))))
                box.append(item)
            person = self.account.person_of(cid)
            if person and self.filter != "geloescht":
                for label, play in SHARE_WAYS:
                    item = Gtk.Button(label=label, css_classes=["flat"])
                    item.connect("clicked", lambda _b, p=play: (popover.popdown(), self.show_contact(person, p)))
                    box.insert_child_after(item, box.get_last_child().get_prev_sibling())      # „löschen“ stays the last
            hang(popover, widget)
            popover.popup()
            self.row_menu = popover
        click = Gtk.GestureClick(button=3)
        click.connect("pressed", show)
        widget.add_controller(click)
        menu_key(widget, show)

    def after_list_change(self, cid):
        if self.current == cid and (cid not in self.account.chats or self.account.chats[cid].get("geloescht")):
            self.current = None
        self.fill_list()
        self.show_conversation()

    def update_dock(self):
        """Karte 8db81f59: the dock shows the unread messages (com.canonical.Unity.LauncherEntry – Olaf's dock counts
        nothing else), and a chat's notification goes once the chat is read – also when that happened on the phone."""
        app = self.get_application()
        if app is None or self.account is None or app.get_application_id() != APP_ID:
            return False
        if self.notified is None:
            self.notified = set(self.account.chats)
        try:
            total = 0
            for cid in list(self.account.chats):
                n = self.account.unread(cid)
                if n == 0:
                    if cid in self.notified:
                        app.withdraw_notification(f"lichat-{cid}")
                        app.withdraw_notification(f"lichat-anruf-{cid}")
                        self.notified.discard(cid)
                elif cid in self.account.filtered("alle"):
                    total += n
        except (KeyError, RuntimeError):
            return False    # chats changing on the worker – the next fill comes
        if total != self.dock_count:
            conn = app.get_dbus_connection()
            if conn is not None:
                props = {"count": GLib.Variant("x", total), "count-visible": GLib.Variant("b", total > 0)}
                conn.emit_signal(None, "/io/github/veritasx1/LiChat/dock", "com.canonical.Unity.LauncherEntry", "Update",
                                 GLib.Variant("(sa{sv})", ("application://" + APP_ID + ".desktop", props)))
                self.dock_count = total
        return False

    def fill_list(self):
        self.drop_copies()
        GLib.idle_add(self.update_dock)
        self.roles_look()
        self.vanish_look()
        if hasattr(self, "blocked_in_menu"):
            self.show_blocked_item()
        wanted = self.search.get_text().strip().lower() if hasattr(self, "search") else ""
        if hasattr(self, "pins"):
            self.fill_pins()
            self.offer_requests()
            self.offer_archive()
            self.fill_status_row()
        self.filling = True
        kept, place = {}, 0
        for cid in self.ordered(bool(wanted)):
            chat = self.account.chats[cid]
            title = self.account.title(cid)
            # 0032c287: the texts only while searching – and the first hit is enough
            if wanted and wanted not in title.lower() and not any(wanted in Account.describe(m).lower() for m in chat["messages"]):
                continue
            shows = self.row_shows(cid, chat, title)
            old = getattr(self, "list_rows", {}).get(cid)
            row = old if old is not None and old.shows == shows else self.list_row(cid, *shows)
            row.shows = shows
            kept[cid] = row
            if self.list.get_row_at_index(place) is not row:
                if row.get_parent() is not None:
                    self.leave_list(row)
                self.list.insert(row, place)
            place += 1
        while (row := self.list.get_row_at_index(place)) is not None:
            self.leave_list(row)
        self.list_rows = kept
        if any(r.shows[6] for r in kept.values()) and not getattr(self, "list_typing_timer", 0):
            self.list_typing_timer = GLib.timeout_add(TYPING_FRESH * 1000 + 100, self.list_typing_over)
        if self.current in kept:
            self.list.select_row(kept[self.current])
        else:
            self.list.unselect_all()
        self.filling = False

    def leave_list(self, row):
        menu = getattr(self, "row_menu", None)
        if menu is not None and menu.get_parent() is row:
            self.close_menus("row_menu")
        self.list.remove(row)

    def row_shows(self, cid, chat, title):
        """Everything a conversation's row shows – the same again: the row stays."""
        account = self.account
        others = [u for u in chat["roster"] if u != account.username]
        last = next((m for m in reversed(chat["messages"]) if not m.get("geloescht")), None)
        typists = tuple(account.typing_now(cid))
        when, preview, draft = when_short(last["at"]) if last else "", "Noch keine Nachrichten", None
        if self.filter == "geloescht":
            at, preview = account.deleted_words(cid)
            when = when_short(at) if at > 1 else when
        elif last:
            preview = ("Videoanruf" if last["anruf"].get("art") == "bild" else "Sprachanruf") if last.get("anruf") and self.phone_rings(last) else last["text"] if last.get("system") else ("Du: " if cid != NOTES and last["from"] == account.username else "") + Account.describe(last)
        # f003: something begun there – „Entwurf:“ in red and what it says, like WhatsApp and Telegram (not while open)
        if cid != self.current and self.filter != "geloescht" and account.has_draft(cid):
            draft = " ".join(account.draft(cid).split())          # one line, breaks as spaces
        writing = None
        if typists:
            group = len(account.members(cid)) > 2 or bool(chat.get("title"))
            writing = ("schreibt …" if not group else f"{account.display(typists[0])} schreibt …" if len(typists) == 1
                       else f"{len(typists)} Personen schreiben …")
        if is_masto(cid) and len(chat["teilnehmer"]) > 1:          # „Max, Lena“ fits, the full names do not; they stand above the conversation
            title = ", ".join((p["name"] or p["adresse"]).split()[0] for p in chat["teilnehmer"])
        return (title, account.picture(others[0]) if len(others) == 1 else account.group_picture(cid),
                bool(account.unread(cid)) and cid != self.current, when, preview, draft, writing,
                farben.named(self.settings["farben"], self.wants_dark(), strong())["lc_red"], self.has_css_class("lichat-dark"), account.is_fedi(cid),
                self.filter != "geloescht" and account.question(cid) is not None)

    def list_row(self, cid, title, picture, unread, when, preview, draft, writing, red, _dark, fedi, asked):
        row = Gtk.ListBoxRow()
        row.cid = cid
        box = Gtk.Box(spacing=10, margin_start=8, margin_end=10, margin_top=8, margin_bottom=8)
        box.append(Gtk.Box(css_classes=["lichat-unread"], valign=Gtk.Align.CENTER, opacity=1 if unread else 0))
        box.append(notes_picture(40) if cid == NOTES else avatar(title, 40, picture))          # by its id: anybody can give a group that name
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, spacing=1)
        head = Gtk.Box()
        head.append(Gtk.Label(label=title, css_classes=["lichat-name"], xalign=0, hexpand=not fedi, ellipsize=Pango.EllipsizeMode.END))
        if fedi:            # beside the name: this one is not encrypted (a18c028c)
            sign = Gtk.Label(label="Fediverse", css_classes=["lichat-fedi-sign"], valign=Gtk.Align.CENTER, tooltip_text=OPEN_LINE)
            sign.update_property([Gtk.AccessibleProperty.LABEL], [OPEN_LINE])
            head.append(sign)
            head.append(Gtk.Box(hexpand=True))
        if asked:
            head.append(warnung_view.sign(margin_end=6))
        if when:
            head.append(Gtk.Label(label=when, css_classes=["lichat-time"]))
        text.append(head)
        if writing:
            text.append(list_typing(writing))
        else:
            line = Gtk.Label(label=preview, css_classes=["lichat-preview"], xalign=0, wrap=True, lines=2,
                             ellipsize=Pango.EllipsizeMode.END, max_width_chars=30, natural_wrap_mode=Gtk.NaturalWrapMode.WORD)
            if draft is not None:
                line.set_markup(f'<span foreground="{red}">Entwurf:</span> {GLib.markup_escape_text(draft)}')
            text.append(line)
        box.append(text)
        row.set_child(box)
        self.add_row_menu(row, cid)
        return row

    def list_typing_over(self):
        self.list_typing_timer = 0
        self.fill_list()          # the preview comes back (or the wave stays while it is still fresh)
        return False

    def reveal(self, key):
        """A secret picture sharp for 10 seconds, like on the iPhone – then covered again (Michelle: it stayed sharp)."""
        self.revealed.add(key)
        self.show_conversation()

        def cover():
            if key in self.revealed:
                self.revealed.discard(key)
                self.show_conversation()
            return False
        GLib.timeout_add_seconds(10, cover)

    def on_row(self, listbox, row):
        if getattr(self, "filling", False) or row is None:
            return
        if row.cid != self.current:
            self.revealed.clear()          # leaving a chat covers its secret pictures again
        self.composing = False
        self.current = row.cid
        self.show_conversation()
        self.fill_list()

    # ------------------------------------------------------------------------------------------ conversation

    @locked
    def keep_draft(self, *_):
        """979f9b22: the text begun here stays with this conversation – kept a moment after typing stops."""
        if getattr(self, "_draft_loading", False) or self.composing or self.current is None or getattr(self, "editing", None):
            return
        if getattr(self, "_draft_timer", None):
            GLib.source_remove(self._draft_timer)
        cid, text = self.current, self.input.get_text()

        def save():
            self._draft_timer = None
            self.account.set_draft(cid, text)
            return False
        self._draft_timer = GLib.timeout_add(400, save)

    def switch_draft(self):
        """Another conversation shown: keep what was typed in the old one, bring back what waits in the new one."""
        self.preview_elsewhere()
        old = getattr(self, "_draft_cid", None)
        new = None if self.composing else self.current
        if self.account is not None:
            self.switch_staged(new)
        if old == new or self.account is None:
            return
        if getattr(self, "_draft_timer", None):
            GLib.source_remove(self._draft_timer)
            self._draft_timer = None
        if old is not None and old in self.account.chats and not getattr(self, "editing", None):
            if self.account.draft(old) != self.input.get_text():
                self.account.set_draft(old, self.input.get_text())
                GLib.idle_add(lambda: self.fill_list() and False)      # its row shows „Entwurf:“ now (f003)
        self._draft_cid = new
        self._draft_loading = True
        self.input.set_text(self.account.draft(new) if new else "")
        self.input.set_position(-1)
        # f004: the answer begun there comes back with it – the old one stays where it was
        self.reply_to = self.editing = None
        self.reply_line.set_visible(False)
        mid = self.account.draft_reply(new) if new else None
        message = next((m for m in self.account.chats[new]["messages"] if m.get("mid") == mid), None) if mid else None
        if message is not None and not message.get("zurueckgerufen"):
            self.show_reply(message)
        self._draft_loading = False

    def show_question(self):
        """The bar above the input when something has to be decided first (geraeteliste.py)."""
        cid, account = self.current, self.account
        question = account.question(cid) if account and cid and not self.composing else None
        self.question_bar.set_visible(question is not None)
        self.warned_seen(cid, question)
        while (child := self.question_ways.get_first_child()) is not None:
            self.question_ways.remove(child)
        if question is None:
            return
        self.question_text.set_label(question["text"])
        name = account.display(question["name"])

        def way(label, clicked, css="lichat-sound-sign"):
            button = Gtk.Button(label=label, css_classes=["flat", css])
            button.connect("clicked", lambda *_: clicked())
            self.question_ways.append(button)

        def decided(step):
            def job(a):
                step(a)
                a.resend_failed()          # what was written meanwhile stands there as „Nicht gesendet“
            self.group_job(job)
        if question["art"] == "andere":
            def ask():
                dialog = Adw.AlertDialog(heading=f"{name} neu bestätigen?", body=(
                    f"Frag {name} vorher selbst, zum Beispiel am Telefon, ob LiChat neu eingerichtet wurde. "
                    f"Vergleicht danach im Gespräch den Sicherheitscode, am Telefon oder wenn ihr euch trefft."))
                dialog.add_response("nein", "Abbrechen")
                dialog.add_response("ja", "Neu bestätigen")
                dialog.connect("response", lambda _d, answer: answer == "ja" and decided(lambda a: a.confirm_again(question["name"])))
                dialog.present(self)
                self.question_dialog = dialog          # for the GUI test
            way("Neu bestätigen …", ask)
            return
        held = question["geraete"]
        for by in [b for b in dict.fromkeys(b for _, b in held.values()) if b and b != account.username][:2]:          # more: when these are gone
            way(f"{account.display(by)} entfernen", lambda by=by: decided(lambda a: a.remove(cid, [by])), "lichat-destructive")
        if question["allein"]:
            way("Neues Gespräch", lambda: self.open_chat_with(lambda: question["name"]))
        elif out := take_out_text([b for _, b in held.values()]):
            way(out, lambda: decided(lambda a: a.take_out(cid)), "lichat-destructive")

        def ask_anyway():
            dialog = Adw.AlertDialog(heading="Trotzdem senden?", body=anyway_text([account.display(n) for n, _ in held.values()]))
            dialog.add_response("nein", "Abbrechen")
            dialog.add_response("ja", "Trotzdem senden")
            dialog.set_response_appearance("ja", Adw.ResponseAppearance.DESTRUCTIVE)
            dialog.set_default_response("nein")
            dialog.set_close_response("nein")
            dialog.connect("response", lambda _d, answer: answer == "ja" and decided(lambda a: a.send_anyway(cid, set(held))))
            dialog.present(self)
            self.question_dialog = dialog
        way("Trotzdem senden …", ask_anyway)

    def show_conversation(self):
        self.drop_copies()
        if getattr(self, "sound_bar", None) is not None and (self.composing or self.current != self.sound_talk.cid):
            self.leave_sound()
        if getattr(self, "mic", None) is not None:
            self.show_mic()
            if self.record_box.get_visible():
                self.record_says()
        if getattr(self, "notice_in", None) not in (None, (self.current, self.composing)):
            if self.notice_net and self.notice.get_visible():
                self.notice_in = (self.current, self.composing)          # no connection is so everywhere, until there is one again (5c5a0aab)
            else:
                self.show_notice(None)          # belongs where it happened, never to the conversation opened next (3fb44499)
        self.offer_sound()
        self.show_hint()
        self.show_call_offer()
        self.show_question()
        self.switch_draft()
        self.show_net()
        if self.composing or self.current != self.spoilers_in:
            self.close_menus("plus_menu", "sticker_drawer_popover")         # opened for the other one: a click there would send here
            self.cover_all()         # the conversation is left – everything uncovered in it is covered again (07ecc820)
            self.spoilers_in = None if self.composing else self.current
        if self.composing or self.current != self.shown_unread_for:
            self.shown_unread_for, self.unread_then, self.first_pill.target = None, [], None
            self.first_pill.set_visible(False)
        if self.composing or self.current is None or self.shown != self.current:
            self.clear_transcript()
            self.shown = None
        while (child := self.title_box.get_first_child()) is not None:
            self.title_box.remove(child)
        self.to_line.set_visible(self.composing and self.partner is None)
        self.to_hairline.set_visible(self.composing and self.partner is None)
        self.to_notes.set_visible(self.composing and self.partner is None and not self.fedi_here() and not self.alone)
        for name in ("lautlos", "spaeter", "effekt"):
            if getattr(self, "sending", None) is not None:
                self.sending.lookup_action(name).set_enabled(not self.in_notes)          # nobody is there to notice
        self.info.set_visible(self.current is not None and not self.composing)
        self.phone_visible()
        self.input_line.set_visible(self.composing or self.current is not None)
        self.show_waits()
        if self.composing and self.partner is not None:
            self.title_box.append(Gtk.Label(label=self.account.display(self.partner), css_classes=["lichat-title"]))
            self.bubbles.set_valign(Gtk.Align.CENTER)
            self.bubbles.insert_child_after(self.first_page(self.partner), self.above)
            self.show_quote(self.partner_quote)
            return
        if self.composing:
            self.title_box.append(Gtk.Label(label="Neue Nachricht", css_classes=["lichat-title"]))
            if self.fedi_here():
                self.fedi_title(None)
            return
        if self.current is None:
            self.bubbles.set_valign(Gtk.Align.CENTER)
            self.bubbles.insert_child_after(Gtk.Label(label="Kein Gespräch ausgewählt", css_classes=["lichat-empty"]), self.above)
            return
        self.bubbles.set_valign(Gtk.Align.END)
        cid = self.current
        chat = self.account.chats[cid]
        count = len(chat["messages"])
        listed = self.listed(cid)
        if self.shown != cid:
            self.shown, self.unseen = cid, 0
            self.trim_images(listed)
            self.stick, self.anchor = True, None
            self.new_pill.set_visible(False)
            self.start, self.drawn_to = max(0, len(listed) - PAGE), None
        elif count > self.seen.get(cid, count):
            if chat["messages"][-1]["from"] == self.account.username or not self.stick and self.at_end():
                self.stick, self.anchor = True, None      # what I sent myself is always shown; so is what comes while the end is in view
            elif not self.stick:
                self.unseen += count - self.seen[cid]
                self.new_pill.set_label("↓ Neue Nachricht" if self.unseen == 1 else f"↓ {self.unseen} neue Nachrichten")
                self.new_pill.set_visible(True)
        if self.stick and (self.drawn_to is not None or len(listed) - self.start > MOST):
            self.start, self.drawn_to = max(0, len(listed) - PAGE), None
        if self.drawn_to is not None and self.drawn_to >= len(listed):
            self.drawn_to = None
        self.start = min(self.start, max(0, len(listed) - PAGE))     # never fewer than a page
        title = self.account.title(cid)
        self.title_box.append(self.vanish_title(Gtk.Label(label=title, css_classes=["lichat-title"]), cid))
        fedi = self.account.is_fedi(cid)
        if fedi:
            self.fedi_title(cid)
        others = [u for u in chat["roster"] if u != self.account.username]
        if len(others) > 1:
            self.title_box.append(Gtk.Label(label=f"{len(others) + 1} Personen", css_classes=["lichat-subtitle"]))
        group = len(chat["teilnehmer"]) > 1 if is_masto(cid) else not fedi and (len(others) > 1 or bool(chat.get("title")))     # a chat with a name is a group too
        previous = None
        # „↑ Zur ersten ungelesenen“ (300129f8): worked out before this view counts as read.
        opened = self.shown_unread_for != cid
        if opened:
            self.shown_unread_for, self.unread_then = cid, self.account.unread_mids(cid)
        still = {m.get("mid") for m in listed} if self.unread_then else ()          # what has vanished or was deleted since does not count
        unread = [mid for mid in self.unread_then if mid in still]
        if self.start:
            previous = listed[self.start - 1]
        leaders, hidden = album_runs(listed)
        look = (group, self.has_css_class("lichat-dark"), self.settings["farben"], quote_alpha, time.localtime()[:3], self.account.device.home,
                Gtk.Settings.get_default().get_property("gtk-enable-animations"))
        wanted, faces = [], {}

        def face(user):
            if user not in faces:
                faces[user] = (self.account.display(user), self.account.picture(user))
            return faces[user]
        for m in listed[self.start:self.drawn_to]:
            if m.get("mid") in hidden:
                continue        # drawn inside its album's last photo (5749ebd0)
            system = bool(m.get("system"))
            stamp = None if system and not m.get("anruf") or previous is not None and m["at"] - previous["at"] <= GAP else when_long(m["at"])
            named = group and not system and not m.get("morse") and m["from"] != self.account.username \
                and (previous is None or previous["from"] != m["from"])     # after a system line it names its sender again
            photos = leaders.get(m.get("mid"))
            key = m.get("mid") or ("ohne", m["at"], m.get("text"), len(wanted))
            wanted.append((key, (look, stamp, named, self.shows(cid, m, photos, face)),
                           lambda block, m=m, stamp=stamp, named=named, photos=photos: self.build_message(block, cid, m, group, stamp, named, photos)))
            previous = m
        wanted += self.tail_blocks(cid, chat, listed, group, look)
        self.draw_window(wanted, len(listed))
        self.fresh_effect()
        self.show_pinned()
        quote = self.account.draft_quote(cid) if self.reply_to is None and not self.composing else None
        self.show_quote(quote)
        if unread:
            self.first_pill.set_label("↑ 1 ungelesene Nachricht" if len(unread) == 1 else f"↑ {len(unread)} ungelesene Nachrichten")
            self.first_pill.target = unread[0]
            if opened:
                GLib.timeout_add(250, self.offer_first_unread, cid)
        else:
            self.first_pill.set_visible(False)
        self.seen[cid] = len(chat["messages"])
        self.seen_now()
        self.vanish_soon()               # also in a window that is not in front: the time of what I sent begins
        if cid == CALLS:
            self.info.set_visible(False)
        elif fedi:
            self.input_line.set_visible(self.account.fedi_can_write(cid))
        elif chat.get("removed"):
            self.input_line.set_visible(False)
            self.info.set_visible(False)
        GLib.idle_add(self.scroll_down)

    def shows(self, cid, m, photos, face):
        """Everything a message's block depends on besides its neighbours: the same again – nothing to build."""
        account, mine = self.account, m["from"] == self.account.username
        quoted, text = answer_of(photos or [m]) or {}, m.get("text") or ""
        files = []
        for part in photos or [m]:
            info = part.get("anhang") or {}
            key = info.get("id")
            files.append((key in self.revealed, key in self.full_images, account.uploads.get(part.get("mid")), account.downloads.get(key)) if info else None)
        contact = contact_name(text) if not m.get("anhang") else None
        return (id(m), self.poll_untold(cid, m) if m.get("umfrage") and not m.get("zurueckgerufen") else None, account.still_here(cid, m["mid"]) if mine and m.get("mid") else None, bool(m.get("anruf")) and self.phone_rings(m) or self.vanish_older_words(cid, m), [frozen(p) for p in photos] if photos else frozen(m), files, face(m["from"]) if not m.get("system") else None,
                face(quoted["from"]) if quoted.get("from") else None, tuple(face(u)[0] for u in m.get("reaktionen") or {}),
                (face(contact), account.full_name(contact)) if contact else None,
                account.once_state(m) if (m.get("anhang") or {}).get("einmal") else None,
                account.tick(cid, m) if mine and not m.get("morse") and not m.get("system") else None,
                (m.get("mid") in self.fedi_open, account.fedi_can_write(cid)) if m.get("netz") else None)

    def tail_blocks(self, cid, chat, listed, group, look):
        """Below the last message: who is typing, what there is to say about this conversation."""
        found = []
        typing = self.account.typing_now(cid)
        if typing and not chat.get("removed"):
            # „…“ in a grey bubble, in a group with who it is (card 884f7c8a); gone a few seconds after the last sign.
            names = [self.account.display(u) for u in typing]

            def write(block):
                if group:
                    block.append(Gtk.Label(label=typing_label(names), css_classes=["lichat-sender"], xalign=0))
                dots = typing_dots(self.has_css_class("lichat-dark"), group, self.tones)
                dots.update_property([Gtk.AccessibleProperty.LABEL], [f"{', '.join(names)} tippt"])
                block.append(dots)
            found.append((("tippt",), (look, names), write))
            if self.typing_timer:
                GLib.source_remove(self.typing_timer)
            self.typing_timer = GLib.timeout_add(TYPING_FRESH * 1000 + 100, self.typing_over, cid)
        text = None
        if cid == CALLS:
            text = None if listed else f"{rundruf_view.WARNING} {rundruf_view.HOW}"
        elif cid == NOTES:
            text = None if listed else NOTES_EMPTY
        elif self.account.is_fedi(cid):
            text = self.fedi_note(cid)
        elif chat.get("removed"):
            # Taken out of the group: the history stays readable, nothing more can be written.
            by = chat["removed"]
            text = self.account.out_of(by)
            if by == self.account.username and any(m.get("system") and m.get("text") == text for m in chat["messages"]):
                text = None                          # ccc6a90d: the line itself is in the history, unless that was cleared
        if text:
            found.append((("hinweis",), text, lambda block: block.append(
                Gtk.Label(label=text, wrap=True, max_width_chars=44, justify=Gtk.Justification.CENTER, css_classes=["lichat-stamp"]))))
        return found

    def build_message(self, block, cid, m, group, stamp, named, photos):
        if m.get("anruf"):
            block.append(self.phone_line(cid, m, stamp))
            return
        if m.get("system"):
            block.append(Gtk.Label(label=m["text"], css_classes=["lichat-stamp"], wrap=True))
            if older := self.vanish_older_words(cid, m):
                block.append(Gtk.Label(label=older, css_classes=["lichat-stamp"], wrap=True, max_width_chars=44, justify=Gtk.Justification.CENTER))
            return
        mine = m["from"] == self.account.username
        if stamp:
            block.append(Gtk.Label(label=stamp, css_classes=["lichat-stamp"]))
        if m.get("zurueckgerufen"):
            # Called back (iOS „Undo Send“): a grey line where the bubble was.
            who = "Du hast" if mine else f"{self.account.display(m['from'])} hat"
            said = "Nachricht gelöscht" if m.get("netz") else f"{who} eine Nachricht zurückgezogen."
            if mine and "zurueckrufen" in self.account.still_here(cid, m["mid"]):
                said = "Noch nicht bei allen zurückgezogen."          # they can still read it (4332da11)
            block.append(Gtk.Label(label=said, css_classes=["lichat-unsent"],
                                          halign=Gtk.Align.END if mine else Gtk.Align.START))
            return
        if named:
            block.append(Gtk.Label(label=self.account.display(m["from"]), css_classes=["lichat-sender"], xalign=0))
        quoted = answer_of(photos or [m])
        if quoted:
            # The message this answers, small above the bubble (Olaf 09.10., card a7d9d987).
            who = "Du" if quoted.get("from") == self.account.username else self.account.display(quoted.get("from", ""))
            said = "Nachricht zurückgezogen" if quoted.get("zurueckgerufen") else quoted.get("text", "") or (verschwinden.GONE if quoted.get("verschwindet") else "")
            where = f" in „{quoted['gruppe']}“" if quoted.get("gruppe") else ""
            block.append(Gtk.Label(label=f"↩ {who}{where}: {said}", css_classes=["lichat-quote"], wrap=True,
                                          max_width_chars=44, lines=2, ellipsize=Pango.EllipsizeMode.END, xalign=0,
                                          halign=Gtk.Align.END if mine else Gtk.Align.START))
        if m.get("ton") or m.get("funk") or m.get("licht") or m.get("mesh"):
            block.append(Gtk.Label(label="∿ Per Ton" if m.get("ton") else "Per Bluetooth" if m.get("funk") else "Per Funkgerät" if m.get("mesh") else "Per Licht", css_classes=["lichat-forwarded"],
                                          halign=Gtk.Align.END if mine else Gtk.Align.START))
        if m.get("morse"):
            block.append(Gtk.Label(label=(rundruf_view.MARKS.get(m.get("rundruf")) or "Gemorst") + ", unverschlüsselt" + (", abgebrochen" if m.get("abgebrochen") else "" if mine else " · Absender nicht geprüft"),
                                          css_classes=["lichat-forwarded"], halign=Gtk.Align.END if mine else Gtk.Align.START))
        if m.get("weitergeleitet"):
            block.append(Gtk.Label(label="↪ Weitergeleitet", css_classes=["lichat-forwarded"],
                                          halign=Gtk.Align.END if mine else Gtk.Align.START))
        if m.get("netz"):
            piece = self.fedi_bubble(m, mine)
        elif m.get("anhang"):
            # an album (5749ebd0) or one attachment – the caption under it either way (Michelle: missing under albums)
            piece = self.album_bubble(photos, mine) if photos else self.attachment_bubble(m["anhang"], mine, m)
            if (m.get("text") or "").strip():
                # 2fcc3eef: the caption under the picture, in the same message – like Messages
                caption = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, selectable=True, max_width_chars=48,
                                    css_classes=["lichat-bubble", "lichat-mine" if mine else "lichat-theirs"],
                                    halign=Gtk.Align.END if mine else Gtk.Align.START, margin_top=2)
                caption.set_markup(bubble_markup(m["text"], self.spoiler_shown(m), m.get("effekt") == "tinte", part=langtext.start(m["text"])))
                self.cover_for_reader(caption, m)
                caption.connect("activate-link", lambda label, uri, msg=m: self.bubble_link(label, uri, msg))
                bubble = self.inked(caption, m, mine)
                piece.append(snug(bubble, limited=True) if bubble is caption else bubble)
                self.add_whole_text(piece, m, mine)
        elif m.get("umfrage"):
            piece = self.poll_card(cid, m, mine)
        elif contact_name(m["text"]):
            piece = self.contact_card(m, mine)
        elif group_invited(m["text"]) is not None:
            piece = self.group_card(m, mine)
        elif 1 <= emoji_only(m["text"]) <= 3:
            # f015, like Messages: one to three emoji alone – big, without a bubble
            piece = Gtk.Label(label=m["text"].strip(), selectable=True, margin_top=2,
                              css_classes=["lichat-big-emoji", f"lichat-big-emoji-{emoji_only(m['text'])}"],
                              halign=Gtk.Align.END if mine else Gtk.Align.START)
        else:
            piece = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, selectable=True,
                              max_width_chars=48, css_classes=["lichat-bubble", "lichat-mine" if mine else "lichat-theirs"],
                              halign=Gtk.Align.END if mine else Gtk.Align.START, margin_top=2)
            # „@name“ bold (card d54175ed)
            piece.set_markup(bubble_markup(m["text"], self.spoiler_shown(m), m.get("effekt") == "tinte", part=langtext.start(m["text"])))
            self.cover_for_reader(piece, m)
            piece.connect("activate-link", lambda label, uri, msg=m: self.bubble_link(label, uri, msg))
            bubble = self.inked(piece, m, mine)
            piece = snug(bubble, limited=bool(m.get("reaktionen"))) if bubble is piece else bubble
            if langtext.start(m["text"]):
                both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.END if mine else Gtk.Align.START)
                both.append(piece)
                self.add_whole_text(both, m, mine)
                piece = both
            if m.get("vorschau"):
                both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.END if mine else Gtk.Align.START)
                both.append(piece)
                both.append(self.preview_card(m, mine))
                piece = both
        if group and not mine and not m.get("morse"):
            # In a group: the sender's picture next to the bubble, like Messages (card d45b319a).
            row = Gtk.Box(spacing=6, halign=Gtk.Align.START)
            face = avatar(self.account.display(m["from"]), 24, self.account.picture(m["from"]))
            face.set_valign(Gtk.Align.END)
            row.append(face)
            row.append(piece)
            piece = row
        # the time beside it, hidden until a swipe to the left (f0-07)
        stamp = Gtk.Label(label=time.strftime("%H:%M", time.localtime(m["at"])), css_classes=["lichat-peek-time"],
                          valign=Gtk.Align.CENTER, visible=False)
        block.stamp = stamp
        if m.get("mid") and not m.get("morse") and not m.get("netz"):
            answer = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.HORIZONTAL)
            answer.connect("scroll", lambda c, dx, _dy, msg=m: self.answer_scrolled(c, dx, msg))
            answer.connect("scroll-end", lambda c, msg=m: self.answer_scrolled(c, None, msg))
            piece.add_controller(answer)
        if m.get("mid"):
            self.bubble_of[m["mid"]] = block.piece = piece
            block.mid = m["mid"]
            # Right click (or a long press on a touch screen): tapbacks, Antworten, Kopieren – like Messages on the Mac.
            for gesture in (Gtk.GestureClick(button=3), Gtk.GestureLongPress()):
                gesture.connect("pressed" if isinstance(gesture, Gtk.GestureClick) else "pressed",
                                lambda g, *a, msg=m: self.message_menu(cid, msg, g.get_widget()))
                piece.add_controller(gesture)
            if not reachable(piece):
                piece.set_focusable(True)            # a picture or a card without a button: Tab stops here as well, for the menu key
            menu_key(piece, lambda keys, msg=m: self.message_menu(cid, msg, keys.get_widget()),
                     None if m.get("netz") else lambda msg=m: self.ask_delete_message(cid, msg))
            double = Gtk.GestureClick(button=1)          # f038: a double click – the tapbacks, like a double tap on iOS
            double.connect("pressed", lambda g, n, *a, msg=m: n == 2 and self.message_menu(cid, msg, g.get_widget()))
            piece.add_controller(double)
        reactions = m.get("reaktionen") or {}
        if reactions:
            # At the bubble's lower right, for mine and theirs (Olaf „unten rechts“, Michelle a7d9d987).
            counts = {}
            for emoji in reactions.values():
                counts[emoji] = counts.get(emoji, 0) + 1
            badge = Gtk.Label(label=" ".join(f"{e} {n}" if n > 1 else e for e, n in counts.items()), css_classes=["lichat-reactions"],
                              halign=Gtk.Align.END,
                              tooltip_text=", ".join(f"{'Du' if u == self.account.username else self.account.display(u)} {e}"
                                                     for u, e in reactions.items()))
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=piece.get_halign())
            column.append(piece)
            column.append(badge)
            piece = column
        line = Gtk.Box(spacing=8)
        piece.set_hexpand(True)
        line.append(piece)
        line.append(stamp)
        block.append(line)
        if m.get("verfaellt_um"):
            block.append(self.expiry_line(m, mine))
        block.vanishes = self.vanish_line(m, mine, group and not m.get("morse")) if m.get("frist") else None          # f145
        if block.vanishes is not None:
            block.append(block.vanishes)
        if m.get("markiert"):
            block.append(Gtk.Label(label="★ Markiert", css_classes=["lichat-starred"], halign=Gtk.Align.END if mine else Gtk.Align.START))
        effect = m.get("effekt") if m.get("effekt") in EFFECTS else None
        if effect in TEXT_EFFECTS:
            piece.add_css_class(f"lichat-effekt-{effect}")          # in a loop, like the iPhone
        if effect and m.get("mid"):
            self.effect_of[m["mid"]] = (piece, effect)
            if effect not in TEXT_EFFECTS and effect != "tinte":
                again = Gtk.Button(label="↻ Wiedergeben", css_classes=["flat", "lichat-edited"], halign=Gtk.Align.END if mine else Gtk.Align.START,
                                   tooltip_text=f"Effekt {EFFECTS[effect]} noch einmal")
                again.connect("clicked", lambda _b, mid=m["mid"]: self.play_effect(mid))
                block.append(again)
        if m.get("bearbeitet"):
            # „Bearbeitet“ (iOS): a click shows the earlier versions.
            waits = mine and "bearbeiten" in self.account.still_here(cid, m["mid"])
            edited = Gtk.Button(label="Bearbeitet, noch nicht bei den anderen" if waits else "Bearbeitet", css_classes=["flat", "lichat-edited"], halign=Gtk.Align.END if mine else Gtk.Align.START,
                                tooltip_text="Frühere Versionen zeigen")
            edited.connect("clicked", lambda b, msg=m: self.show_versions(b, msg))
            block.append(edited)
        elif m.get("bearbeitet_am") and is_masto(cid):          # Mastodon keeps no earlier versions here: nothing to click (0801ea2f)
            block.append(Gtk.Label(label="Bearbeitet", css_classes=["lichat-edited-plain"], halign=Gtk.Align.END if mine else Gtk.Align.START))
        if mine and not m.get("morse"):
            block.append(self.tick_line(cid, m))

    def typing_over(self, cid):
        self.typing_timer = 0
        if self.current == cid and not self.composing:
            self.show_conversation()
        return False

    def suggest_mentions(self, entry):
        while (child := self.suggestions.get_first_child()) is not None:
            self.suggestions.remove(child)
        cid = self.current
        found = re.search(r"(?:^|\s)@([\w.-]*)$", entry.get_text())
        chat = self.account.chats.get(cid, {}) if cid else {}
        group = cid and not self.composing and (len(chat.get("roster", {})) > 2 or bool(chat.get("title")))
        names = self.account.mention_candidates(cid, found.group(1)) if group and found else []
        for user in names:
            button = Gtk.Button(label=self.account.display(user), css_classes=["lichat-suggestion"], tooltip_text=f"@{user}")
            button.connect("clicked", lambda _b, u=user: self.insert_mention(u))
            self.suggestions.append(button)
        # f028, like Math Notes: „87,60/4 =“ at the end – the result offered, a click (or Tab) puts it in
        result = suggestion(entry.get_text()) if not names else None
        if result is not None:
            button = Gtk.Button(label=f"= {result}", css_classes=["lichat-suggestion"], tooltip_text="Ergebnis einsetzen (Tab)")
            button.connect("clicked", lambda _b, r=result: self.insert_result(r))
            self.suggestions.append(button)
        self.sum_result = result
        self.suggestions.set_visible(bool(names) or result is not None)

    def insert_result(self, result):
        self.input.set_text(self.input.get_text().rstrip() + " " + result)
        self.input.grab_focus()
        self.input.set_position(-1)

    def insert_mention(self, user):
        text = self.input.get_text()
        self.input.set_text(text[:text.rfind("@")] + f"@{user} ")
        self.input.grab_focus()
        self.input.set_position(-1)

    def typed(self, entry):
        """Something typed in a conversation: with the switch on, the others see „…“ (rate-limited in the account)."""
        cid = self.current
        if cid is None or self.composing or not entry.get_text() or not self.account.typing_indicator \
                or getattr(self, "sound_bar", None) is not None:
            return
        account = self.account
        self.worker.do(lambda: account.typing(cid))

    def listed(self, cid):
        """What the conversation shows: without what is in „Zuletzt gelöscht“, and without the grey line for what the bar asks."""
        asked = self.account.question(cid) is not None
        return [m for m in self.account.chats[cid]["messages"] if not m.get("geloescht") and not (asked and m.get("frage"))]

    def offer_first_unread(self, cid):
        """Like the Mac: the pill only when the first unread message is above what is shown – looked at once everything stands where it belongs."""
        if self.shown_unread_for != cid or self.first_pill.target is None:
            return False
        if self.end_pending or self.stick and not self.at_end():
            return True
        self.first_pill.set_visible(not self.first_unread_seen())
        return False

    def to_first_unread(self):
        self.first_pill.set_visible(False)
        if self.first_pill.target is not None:
            self.go_to(self.first_pill.target)

    @locked
    def fill_info(self, button):
        cid = self.current
        if self.account.is_fedi(cid):
            self.fedi_info(button)
            return
        if cid == NOTES:
            self.notes_info(button)
            return
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=14, margin_end=14, margin_top=12, margin_bottom=12)
        members = self.account.members(cid)
        group = len(members) > 2 or bool(self.account.chats[cid].get("title"))
        others = [m for m in members if m != self.account.username]
        person = others[0] if not group and len(others) == 1 else None
        shown = self.account.picture(person) if person else self.account.group_picture(cid) if group else None
        top = avatar(self.account.title(cid), 64, shown)
        if shown:
            # Olaf zu 8534fe11: a click shows the picture big and whole
            top = Gtk.Button(child=top, css_classes=["flat", "circular"], tooltip_text="Bild groß zeigen")
            top.connect("clicked", lambda *_: (button.popdown(), self.show_picture(shown, self.account.title(cid))))
        top.set_halign(Gtk.Align.CENTER)
        box.append(top)
        media = info_entry("Fotos, Links und Dokumente …", lambda: (button.popdown(), self.show_media(cid)))
        if person:
            # Like Apple Contacts: my own picture of this person, only for me (on my devices) – „Zurücksetzen“ brings theirs back
            row = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
            change = Gtk.Button(label="Bild ändern", css_classes=["flat"])
            change.connect("clicked", lambda *_: (button.popdown(), self.choose_picture(person=person)))
            row.append(change)
            if self.account.has_contact_picture(person):
                reset = Gtk.Button(label="Zurücksetzen", css_classes=["flat"])
                reset.connect("clicked", lambda *_: (button.popdown(), self.group_job(lambda a: a.set_contact_picture(person, None))))
                row.append(reset)
            box.append(row)
        inside = group and not self.account.chats[cid].get("removed")
        roles = self.account.roles(cid) if inside else None          # 34cf8ab6: what I may not do is not offered
        if inside and self.account.may(cid, "benennen"):
            # Name and picture of the group (card d45b319a) – end to end, never on the server.
            name = Gtk.Entry(text=self.account.chats[cid].get("title", ""), placeholder_text="Gruppenname", css_classes=["lichat-field"],
                             input_hints=Gtk.InputHints.UPPERCASE_WORDS)
            name.connect("activate", lambda e: (button.popdown(), self.group_job(lambda a: a.rename(cid, e.get_text()))))
            box.append(name)
            box.append(info_entry("Gruppenbild wählen …", lambda: (button.popdown(), self.choose_picture(cid))))
        else:
            box.append(Gtk.Label(label=self.account.title(cid), css_classes=["lichat-title"]))
            if person and self.account.full_name(person) != self.account.title(cid):
                # 8cfc426b: what to tell somebody who asks how to reach this person – to select and copy
                box.append(Gtk.Label(label=self.account.full_name(person), css_classes=["lichat-subtitle"], selectable=True, wrap=True,
                                     wrap_mode=Pango.WrapMode.CHAR, max_width_chars=34, justify=Gtk.Justification.CENTER))
        # Members only in a group – a single chat shows the person on top (Michelle zu 8534fe11)
        for name in members if group else []:
            row = Gtk.Box(spacing=8)
            me = name == self.account.username
            who = Gtk.Box(spacing=8, hexpand=True)
            who.append(avatar(self.account.display(name), 24, self.account.picture(name)))
            who.append(Gtk.Label(label="Ich" if me else self.account.display(name),
                                 tooltip_text=self.account.full_name(name), xalign=0, hexpand=True))
            if me:              # to „Notiz an mich“
                who = Gtk.Button(child=who, css_classes=["flat", "lichat-person"], hexpand=True)
                who.update_property([Gtk.AccessibleProperty.LABEL], ["Ich, zu „Notiz an mich“"])
                who.connect("clicked", lambda *_: (button.popdown(), self.open_notes()))
            else:               # b8779b32: a click leads to them alone
                who = Gtk.Button(child=who, css_classes=["flat", "lichat-person"], hexpand=True)
                who.update_property([Gtk.AccessibleProperty.LABEL], [f"{self.account.display(name)} allein schreiben"])
                who.connect("clicked", lambda _b, to=name: (button.popdown(), self.write_to(to)))
            row.append(who)
            # In a group, someone can be taken out (test plan S2); a conversation of two is simply left alone.
            if roles and name in roles["verwalter"]:
                row.append(Gtk.Label(label="Verwalter", css_classes=["lichat-subtitle"]))
            if len(members) > 2 and name != self.account.username and self.account.may(cid, "verwalten"):
                out = Gtk.Button(label="Entfernen", css_classes=["flat", "lichat-remove"])
                out.connect("clicked", lambda _b, who=name: (button.popdown(), self.ask_remove(cid, who)))
                row.append(out)
            box.append(row)
        if group and others:
            box.append(Gtk.Label(label="Klicke auf eine Person, um ihr allein zu schreiben.", wrap=True, max_width_chars=34, xalign=0, css_classes=["lichat-subtitle"]))
        if not self.account.chats[cid].get("removed"):
            if group:
                # 4da136eb (Olaf 10.10.): pick from my contacts like Messages instead of typing an exact name
                adding = info_entry("Personen hinzufügen …", lambda: (button.popdown(), self.add_people(cid, set(members))))
                if self.account.may(cid, "hinzufuegen"):
                    box.append(adding)
                    box.append(info_entry("Einladungslink …", lambda: (button.popdown(), self.show_group_link(cid))))
                box.append(info_entry("Verwalter und Rechte …" if roles else "Selbst Verwalter werden …", lambda: (button.popdown(), self.show_roles(cid))))
            # In a group a muted chat still notifies for @me / @alle (iOS, card d54175ed).
            mute = Gtk.CheckButton(label="Nur bei Erwähnung benachrichtigen" if group else "Mitteilungen stummschalten",
                                   active=bool(self.account.chats[cid].get("stumm")))
            mute.connect("toggled", lambda c: self.account.mute(cid, c.get_active()))
            box.append(mute)
            box.append(self.tone_choice(cid, button.popdown))
            # Read receipts for this conversation (3c0400ad) – otherwise the general setting applies.
            receipts = Gtk.CheckButton(label="Lesebestätigungen senden", active=self.account.receipts_for(cid))
            receipts.connect("toggled", lambda c: self.worker.do(lambda: self.account.set_receipts_for(cid, c.get_active()),
                                                                 lambda _r, error: (self.show_notice(error), self.show_conversation())))
            box.append(receipts)
            box.append(self.vanish_entry(cid, button.popdown))
            if not group:
                person = next((u for u in self.account.chats[cid]["roster"] if u != self.account.username), None)
                if person:
                    box.append(info_entry("Kontakt teilen …", lambda: (button.popdown(), self.show_contact(person))))
                    blocked = person in self.account.blocked
                    block = Gtk.Button(label=f"{self.account.display(person)} {'nicht mehr blockieren' if blocked else 'blockieren'}",
                                       css_classes=["flat", "lichat-remove"], halign=Gtk.Align.START)
                    block.connect("clicked", lambda *_: (button.popdown(), self.worker.do(lambda: self.account.block(person, not blocked),
                                                                                           lambda *_: self.fill_list())))
                    box.append(block)
            if group:
                leave = Gtk.Button(label="Gespräch verlassen", css_classes=["flat", "lichat-remove"], halign=Gtk.Align.START)
                leave.connect("clicked", lambda *_: (button.popdown(), self.ask_leave(cid)))
                box.append(leave)
        box.append(media)
        box.append(self.date_button(button.popdown))
        box.append(Gtk.Label(label="Sicherheitscode", css_classes=["lichat-subtitle"], xalign=0, margin_top=8))
        code = self.account.safety_code(cid).split()
        box.append(Gtk.Label(label=" ".join(code[:4]) + "\n" + " ".join(code[4:]), css_classes=["lichat-code"], selectable=True))
        box.append(Gtk.Label(label="Vergleicht den Sicherheitscode auf allen Geräten. Ist er überall gleich, liest niemand mit.", wrap=True,
                             max_width_chars=34, css_classes=["lichat-subtitle"], xalign=0))
        button.set_popover(Gtk.Popover(child=box))

    def fill_contact_menu(self, button):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8)
        mine = Gtk.Button(label="Mein Kontakt", css_classes=["flat"])
        mine.connect("clicked", lambda *_: (button.popdown(), self.show_my_code()))
        box.append(mine)
        box.append(self.invite_entry(lambda: (button.popdown(), self.show_invite())))
        hear = Gtk.Button(label="Kontakt per Ton empfangen", css_classes=["flat"])
        hear.connect("clicked", lambda *_: (button.popdown(), self.listen("kontakt", self, lambda link: self.open_chat_with(
            lambda: self.account.add_contact_link(link, seen=False, source="zum Ton")[0]))))
        box.append(hear)
        entry = Gtk.Entry(placeholder_text="Link, PIN oder Adresse (max@example.org)", width_chars=36)
        box.append(entry)

        def add(*_):
            text = entry.get_text().strip()
            if not text:
                return
            button.popdown()
            account = self.account
            if re.match(r"lichat://gruppe\b|https?://[^/\s]+/g#", text):
                self.offer_group(text)
            elif "@" in text and not text.startswith("lichat://"):
                self.open_chat_with(lambda: account.name_of_address(text))
            elif text.startswith("lichat://"):
                if (Account.parse_link(text) or {}).get("weiter"):
                    self.offer_contact(text)
                else:
                    self.open_chat_with(lambda: account.add_contact_link(text, seen=False)[0])
            else:
                self.open_chat_with(lambda: account.redeem_pin(text)[0])
        entry.connect("activate", add)
        go = Gtk.Button(label="Hinzufügen und schreiben", css_classes=["suggested-action"])
        go.connect("clicked", add)
        box.append(go)
        people = self.account.known_people() if self.account else []
        if people:
            box.append(Gtk.Label(label="KONTAKTE", css_classes=["lichat-subtitle"], xalign=0, margin_top=6))
            for user in people[:30]:
                name = self.account.display(user)
                row = Gtk.Button(label=name if name == user else f"{name} ({user})", css_classes=["flat"])
                row.connect("clicked", lambda _b, u=user: (button.popdown(), self.open_chat_with(lambda: u)))
                self.share_menu(row, user)
                box.append(row)
        button.set_popover(Gtk.Popover(child=Gtk.ScrolledWindow(child=box, propagate_natural_height=True, max_content_height=480,
                                                               hscrollbar_policy=Gtk.PolicyType.NEVER)))

    def open_chat_with(self, find_user):
        """Someone found by code, PIN, address or a tap: into my contacts and straight into the conversation with them."""
        account = self.account

        def done(cid, error):
            self.show_notice(error)
            if cid:
                self.composing = False
                self.current = cid
                self.fill_list()
                self.show_conversation()

        def job():
            try:
                return account.chat_with(find_user())
            except CodeNeeded as error:
                GLib.idle_add(self.offer_to_ask, error.name)
                raise
        self.worker.do(job, done)

    def offer_to_ask(self, name):
        """Somebody on another server whose code I do not have: they can be asked (anfragen.py)."""
        dialog = Adw.AlertDialog(heading="Anfrage senden?",
                                 body=f"Du hast den Kontakt von {name} noch nicht. Du kannst fragen, ob ihr euch schreiben könnt.\n\n"
                                      "Mit der Anfrage gehen deine Adresse und dein Name mit, aber keine Nachricht. Du erfährst nur etwas, wenn sie angenommen wird.")
        dialog.add_response("nein", "Abbrechen")
        dialog.add_response("ja", "Anfrage senden")
        dialog.set_response_appearance("ja", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("ja")
        account = self.account

        def sent(_name, error):
            if error:
                self.show_notice(error)
            else:
                self.show_info(f"Anfrage gesendet. Nimmt {name} sie an, erscheint das Gespräch in deiner Liste.", 10)
        dialog.connect("response", lambda _d, answer: answer == "ja" and self.worker.do(lambda: account.ask_to_write(name), sent))
        self.ask_dialog = dialog
        dialog.present(self)
        return False

    def offer_requests(self):
        """The line above the conversations while somebody waits for an answer – no sound, no notification."""
        self.offer_fedi()
        if self.account.connected and not self.requests_in_menu:
            before = next(i for i in range(self.main_menu.get_n_items())          # the menu „Eigene Sticker behalten“ has no action
                          if (a := self.main_menu.get_item_attribute_value(i, "action", None)) and a.get_string() == "win.koppler")
            self.main_menu.insert(before, "Anfragen von anderen Servern annehmen", "win.anfragen")
            self.main_menu.insert(before + 1, "Anfragen und gesperrte Server …", "win.anfragenliste")
            self.requests_in_menu = True
        self.lookup_action("anfragen").set_state(GLib.Variant.new_boolean(self.account.requests_wanted))
        self.offer_joining()
        count = len(self.account.requests) + len(self.fedi_waiting()) + len(self.account.joins())
        self.requests_button.set_label("1 Anfrage" if count == 1 else f"{count} Anfragen")
        self.requests_button.set_visible(count > 0 and self.filter == "alle")

    def show_requests(self):
        """Who asks: name, whole address, since when – annehmen, löschen, blockieren."""
        account = self.account
        dialog = Adw.AlertDialog(heading="Anfragen")
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        note = Gtk.Label(wrap=True, xalign=0, css_classes=["lichat-notice"], visible=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.append(Gtk.ScrolledWindow(child=rows, max_content_height=360, propagate_natural_height=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        box.append(note)
        dialog.set_extra_child(box)
        dialog.add_response("fertig", "Fertig")

        def show(cid=None, error=None):
            dialog.set_body("Diese Personen möchten dir schreiben. Den Namen wählt jeder selbst, verlass dich auf die Adresse darunter. "
                            "Wer abgelehnt wird, erfährt davon nichts." if account.requests or self.fedi_waiting() else "")
            note.set_label(error or "")
            note.set_visible(bool(error))
            self.fill_list()
            if isinstance(cid, str):             # accepted: straight into the conversation
                dialog.force_close()
                self.composing, self.current = False, cid
                self.fill_list()
                self.show_conversation()
                return
            rows.set_sensitive(True)
            while (child := rows.get_first_child()) is not None:
                rows.remove(child)

            def doing(label, look, job):
                button = Gtk.Button(label=label, css_classes=look, halign=Gtk.Align.START)
                button.connect("clicked", lambda *_: (rows.set_sensitive(False), self.worker.do(job, show)))
                rows.append(button)
            waiting = sorted(account.requests, key=lambda r: r["name"].partition("@")[2])          # by server, the oldest first
            for n, request in enumerate(waiting):
                one = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                one.append(Gtk.Label(label=request["anzeige"] or request["name"].partition("@")[0], xalign=0, css_classes=["lichat-name"], wrap=True))
                one.append(Gtk.Label(label=request["name"], xalign=0, css_classes=["lichat-subtitle"], wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR))
                one.append(Gtk.Label(label=f"seit {time.strftime('%d.%m.%Y, %H:%M', time.localtime(request['eingang']))}", xalign=0, css_classes=["lichat-subtitle"]))
                line = Gtk.Box(spacing=6, margin_top=4)
                for label, look, job in (("Annehmen", "suggested-action", lambda r=request["id"]: account.accept_request(r)),
                                         ("Löschen", "flat", lambda r=request["id"]: account.decline_request(r)),
                                         ("Blockieren", "lichat-remove", lambda r=request["id"]: account.decline_request(r, block=True))):
                    button = Gtk.Button(label=label, css_classes=[look] if look != "lichat-remove" else ["flat", look])

                    def go(_b, job=job, line=line):
                        line.set_sensitive(False)
                        self.worker.do(job, show)
                    button.connect("clicked", go)
                    line.append(button)
                one.append(line)
                rows.append(one)
                address = request["name"].partition("@")[2]
                if n + 1 == len(waiting) or waiting[n + 1]["name"].partition("@")[2] != address:
                    count = sum(r["name"].partition("@")[2] == address for r in waiting)
                    if count > 1:
                        doing(f"Alle {count} von {address} löschen", ["flat"], lambda a=address: account.answer_server(a))
                    doing(f"Keine Anfragen mehr von {address}", ["flat", "lichat-remove"], lambda a=address: account.answer_server(a, True))
            self.fedi_request_rows(rows, show)
            self.join_rows(rows, show)
            if not account.requests and not self.fedi_waiting() and not account.joins():
                rows.append(Gtk.Label(label="Keine offenen Anfragen", css_classes=["lichat-subtitle"]))
            for address in account.request_blocks:
                rows.append(Gtk.Label(label=f"Keine Anfragen von {address}", xalign=0, css_classes=["lichat-subtitle"], wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR))
                doing(f"{address} wieder zulassen", ["flat"], lambda a=address: account.answer_server(a, False))
        show()
        self.requests_dialog = dialog
        dialog.present(self)

    def add_people(self, cid, members):
        """Add people to a group (4da136eb); new members see the messages from now on."""
        dialog, chosen = self.pick_people("Personen hinzufügen", "Neue Mitglieder sehen die Nachrichten ab jetzt – frühere bleiben für sie verborgen.", "Hinzufügen", members)
        dialog.connect("response", lambda _d, answer: answer == "ja" and chosen and self.group_job(lambda a: a.add(cid, sorted({a.name_of_address(n) if "@" in n else n for n in chosen}))))
        dialog.present(self)

    # Somebody clicked in the list of a group (b8779b32): the conversation there is, else an empty page. Nothing goes to the server and nobody
    # hears of it before the first message.

    def write_to(self, name, quote=None):
        """[quote]: what of the group this answers. It waits in the conversation there is, or on the empty page – so nobody hears of it either (cc59e60b)."""
        account = self.account

        def job():
            cid = account.chat_there(name)
            if cid and quote:
                account.set_draft_quote(cid, quote)
            return cid

        def done(cid, error):
            if self.account is not account:
                return
            if error:
                self.show_notice(error)
            elif cid:
                self.open_chat(cid)
                self.worker.do(lambda: account.chat_with(name))          # looks whether they set LiChat up anew
            elif name in account.blocked:
                self.ask_unblock(name, quote)
            else:
                self.show_first_page(name, quote)
        Worker.wait(job, done)

    def ask_unblock(self, name, quote=None):
        account = self.account
        dialog = self.unblock_dialog = Adw.AlertDialog(heading=f"Du hast {account.display(name)} blockiert", body="Solange kommt keine Antwort bei dir an.")
        dialog.add_response("nein", "Abbrechen")
        dialog.add_response("ja", "Nicht mehr blockieren")

        def done(_r, error):
            if self.account is account and name not in account.blocked:          # also when only my other devices could not be told
                self.show_first_page(name, quote)
            self.show_notice(error)
        dialog.connect("response", lambda _d, answer: answer == "ja" and self.worker.do(lambda: account.block(name, False), done))
        dialog.present(self)

    def show_first_page(self, name, quote=None):
        self.start_composing(name)
        self.partner_quote = quote
        self.show_quote(quote)
        self.input.grab_focus()

    def first_page(self, name):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        picture = avatar(self.account.display(name), 64, self.account.picture(name))
        picture.set_halign(Gtk.Align.CENTER)
        page.append(picture)
        page.append(Gtk.Label(label=self.account.display(name), css_classes=["lichat-title"], wrap=True, justify=Gtk.Justification.CENTER))
        page.append(Gtk.Label(label="Das Gespräch beginnt mit deiner ersten Nachricht.", css_classes=["lichat-subtitle"], wrap=True, justify=Gtk.Justification.CENTER))
        return page

    def typed_people(self):
        """Who stands in „An:“, or whose empty page this is."""
        if self.composing and self.partner is not None:
            return [self.partner]
        return [n.strip().lower() for n in self.to_entry.get_text().replace(";", ",").split(",") if n.strip()]

    def begin_with(self, then, names=None):
        """A photo, a file or a sticker as the very first message: the conversation with [names] (else: who stands in „An:“) begins, then it goes on
        with then(its id). What was typed waits there."""
        names = self.typed_people() if names is None else names
        if self.fedi_here():
            self.show_notice("Schreib zuerst eine Nachricht. Danach kannst du auch etwas anhängen.")
            return
        if not names:
            self.show_notice("An wen? Benutzernamen eintragen.")
            return
        if self.beginning:
            self.show_notice("Das Gespräch wird gerade begonnen.")
            return
        self.beginning, account, quote = True, self.account, self.partner_quote if self.composing and names == self.typed_people() else None

        def job():
            try:
                cid = account.chat_with_all(names)
                if quote:
                    account.set_draft_quote(cid, quote)          # goes with what is attached (take_reply)
                return cid
            except CodeNeeded as error:
                GLib.idle_add(self.offer_to_ask, error.name)
                raise

        def done(cid, error):
            self.beginning = False
            if self.account is not account:
                return
            self.show_notice(error)
            if error:
                return
            if self.composing and self.typed_people() == names:
                typed = "\n".join(t for t in (account.draft(cid), self.input.get_text()) if t.strip())
                account.set_draft(cid, typed)
                self.composing, self.current = False, cid
                self.show_conversation()
            self.fill_list()
            then(cid)
        self.worker.do(job, done)

    def new_group(self):
        """A group without typing one user name (34cf8ab6): tick who is in it; a name and a picture if one likes."""
        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        name = Gtk.Entry(placeholder_text="Gruppenname (freiwillig)", max_length=80, input_hints=Gtk.InputHints.UPPERCASE_WORDS)
        top.append(name)
        picture, path = Gtk.Button(label="Gruppenbild wählen …", css_classes=["flat"], halign=Gtk.Align.START), []
        picture.connect("clicked", lambda *_: self.choose_picture(then=lambda *cut: (path.__setitem__(slice(None), [cut]), picture.set_label("Gruppenbild ausgewählt"))))
        top.append(picture)
        dialog, chosen = self.pick_people("Neue Gruppe", "Wähle mindestens zwei Personen aus.", "Gruppe anlegen", (), top, least=2)
        dialog.connect("response", lambda _d, answer: answer == "ja" and len(chosen) > 1 and self.make_group(sorted(chosen), name.get_text().strip(), path[0] if path else None))
        dialog.present(self)
        self.group_name = name                 # for the GUI test

    def make_group(self, people, title, picture=None):
        """[picture]: (file, crop) as from choose_picture."""
        account = self.account

        def job():
            try:
                cid = account.start([account.name_of_address(n) if "@" in n else n for n in people], title)
            except CodeNeeded as error:
                GLib.idle_add(self.offer_to_ask, error.name)
                raise
            problem = None
            if picture:
                try:
                    account.set_group_picture(cid, *picture)
                except (LiChatError, ValueError, OSError) as error:
                    problem = plainly(error)              # the group is there all the same
            return cid, problem

        def done(made, error):
            if error:
                self.show_notice(error)
                return
            self.composing = False
            self.fill_list()
            self.open_chat(made[0])
            self.show_notice(made[1])
            self.input.grab_focus()
        self.worker.do(job, done)

    def pick_people(self, heading, body, yes, members, top=None, least=1):
        """Search, my contacts with check boxes, who is in already greyed out, an exact user name typed as its own entry. → (dialog, who is chosen);
        its answer is „ja“ with at least [least] of them. [top]: what stands above."""
        account = self.account
        people = [(u, account.display(u)) for u in account.known_people()]
        dialog = Adw.AlertDialog(heading=heading, body=body)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        if top is not None:
            box.append(top)
        search = Gtk.SearchEntry(placeholder_text="Name oder Benutzername")
        box.append(search)
        count = Gtk.Label(css_classes=["lichat-subtitle"], xalign=0, wrap=True, max_width_chars=36, visible=False)
        box.append(count)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.append(Gtk.ScrolledWindow(child=rows, min_content_height=220 if top is None else 150, max_content_height=360, propagate_natural_height=True,
                                      hscrollbar_policy=Gtk.PolicyType.NEVER))
        chosen = set()

        def choose(user, on):
            chosen.add(user) if on else chosen.discard(user)
            dialog.set_response_enabled("ja", len(chosen) >= least)
            count.set_label("Ausgewählt: " + ", ".join(sorted(map(account.display, chosen))))          # the search may hide them
            count.set_visible(bool(chosen))

        def fill(*_):
            while (child := rows.get_first_child()) is not None:
                rows.remove(child)
            typed = search.get_text().strip().lower().lstrip("@")
            if "@" in typed and typed.partition("@")[2] == account.device.home:
                typed = typed.partition("@")[0]              # „max@…“ of my own server is max
            shown = [(u, n) for u, n in people if not typed or typed in u or typed in n.lower()]
            shown += [(u, u) for u in sorted(chosen) if all(u != p for p, _ in people) and typed in u and u != typed]
            if typed and gruppenlink.NAME.fullmatch(typed) and typed not in members and all(u != typed for u, _ in people):
                shown.insert(0, (typed, typed))
            for user, name in shown:
                inside = user in members
                check = Gtk.CheckButton(label=name if name == user else f"{name} ({user})", active=user in chosen or inside,
                                        sensitive=not inside, tooltip_text="Schon in der Gruppe" if inside else None)
                check.connect("toggled", lambda c, u=user: choose(u, c.get_active()))
                rows.append(check)
            if not shown:
                rows.append(Gtk.Label(label="Niemand gefunden" if people else "Noch keine Kontakte – Benutzernamen eintippen", css_classes=["dim-label"]))
        search.connect("search-changed", fill)
        fill()
        dialog.set_extra_child(box)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("ja", yes)
        dialog.set_response_appearance("ja", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_response_enabled("ja", False)
        self.people_dialog = (dialog, search, rows, chosen)       # for the GUI test
        return dialog, chosen

    def show_invite(self):
        """An invitation for someone new (Olaf 10.10.): its QR code – any phone camera opens the invitation page, LiChat
        takes server and code from it – the code, and the link to copy."""
        from .qrcodegen import QrCode
        account = self.account
        dialog = Adw.AlertDialog(heading="Jemanden einladen",
                                 body="Die andere Person installiert LiChat und scannt den Code – sie gibt nur noch ihren Namen ein "
                                      "und landet direkt im Gespräch mit dir. 7 Tage gültig, einmal.")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        area = Gtk.DrawingArea(content_width=220, content_height=220, halign=Gtk.Align.CENTER, css_classes=["lichat-qr"])
        code_label = Gtk.Label(label="…", css_classes=["title-2"], selectable=True)
        link_label = Gtk.Label(label="", selectable=True, wrap=True, wrap_mode=Pango.WrapMode.CHAR, max_width_chars=40, css_classes=["dim-label"])
        box.append(area)
        box.append(code_label)
        box.append(link_label)
        # 327fac86: played, everybody in the room hears it – so its own code, ten minutes, and here stands who came with it
        played, came = {}, Gtk.Label(wrap=True, visible=False, css_classes=["heading"])

        def link_to_play():
            if played.get("bis", 0) < time.time() + 30:
                played["code"], played["link"] = account.sound_invite()
                played["bis"] = time.time() + 600
            return played["link"]

        def look():
            if not came.get_mapped() and not dialog.get_mapped():
                return False
            if played.get("code") and not came.get_visible():
                def told(name, _error):
                    if name:
                        came.set_label(f"{name} hat sich mit deiner Einladung angemeldet.")
                        came.set_visible(True)
                Worker.wait(lambda: account.invite_used_by(played["code"]), told)
            return not came.get_visible()
        tone = self.tone_button(link_to_play, "Per Ton gilt die Einladung nur 10 Minuten. Alle in Hörweite können sie mithören.")
        box.append(tone)
        box.append(came)
        self.invite_tone, self.invite_came = tone, came
        dialog.connect("map", lambda *_: GLib.timeout_add_seconds(3, look))
        dialog.connect("closed", lambda *_: tone.quiet())
        dialog.set_extra_child(box)
        dialog.add_response("fertig", "Fertig")

        def made(result, error):
            if error:
                dialog.set_body(error)
                box.set_visible(False)
                return
            code, link = result
            qr = QrCode.encode_text(link, QrCode.Ecc.MEDIUM)

            def draw(_area, cr, width, height):
                size = qr.get_size() + 8
                scale = min(width, height) / size
                cr.set_source_rgb(1, 1, 1)
                cr.paint()
                cr.set_source_rgb(0, 0, 0)
                for y in range(qr.get_size()):
                    for x in range(qr.get_size()):
                        if qr.get_module(x, y):
                            cr.rectangle((x + 4) * scale, (y + 4) * scale, scale + 0.5, scale + 0.5)
                cr.fill()
            area.set_draw_func(draw)
            area.queue_draw()
            area.update_property([Gtk.AccessibleProperty.LABEL], ["QR-Code der Einladung"])
            code_label.set_label(code)
            link_label.set_label(link)
        self.worker.do(account.new_invite, made)
        dialog.present(self)
        self.invite_dialog = (dialog, code_label, link_label)       # for the GUI test

    def show_my_code(self):
        self.show_contact()

    def show_contact(self, user=None, play=False):
        """A contact on every way (89aae55d, 47363330): the QR code a phone scans, into a conversation here, as sound, as a
        link – mine with a PIN on request, or [user]'s. [play]: „Kontakt per Ton teilen“ was the click, the tones start."""
        from .qrcodegen import QrCode
        account = self.account

        def make():
            return account.contact_link(user)
        name = account.display(user) if user else ""
        dialog = Adw.AlertDialog(heading=f"Kontakt von {name}" if user else "Mein Kontakt", body=(
            f"Geteilt werden nur Benutzername ({account.full_name(user)}), Server und Fingerabdruck. Beim Empfänger gilt der Kontakt als ungeprüft."
            if user else f"{account.full_name(account.username)} – wer deinen Kontakt mit LiChat scannt, landet direkt im Gespräch mit dir. Er enthält deinen Benutzernamen, den Server und "
                 "Prüfsummen deiner Schlüssel. Schreibt dein Server mit anderen Servern, steht auch der Schlüssel darin, mit dem dir Personen von dort schreiben können."))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        area = Gtk.DrawingArea(content_width=220, content_height=220, halign=Gtk.Align.CENTER, css_classes=["lichat-qr"])
        pin_label = Gtk.Label(label="", css_classes=["title-1"], selectable=True)
        pin_button = Gtk.Button(label="PIN erzeugen", css_classes=["flat"], halign=Gtk.Align.CENTER)
        link_label = Gtk.Label(label="", selectable=True, wrap=True, wrap_mode=Pango.WrapMode.CHAR, max_width_chars=40, css_classes=["dim-label"])
        send = Gtk.Button(label="In LiChat senden …", css_classes=["flat"], halign=Gtk.Align.CENTER, sensitive=False)
        copy = Gtk.Button(label="Link kopieren", css_classes=["flat"], halign=Gtk.Align.CENTER, sensitive=False)
        send.connect("clicked", lambda b: (dialog.close(), self.pick_chat("Kontakt senden an", lambda cid: self.keep_and_send(
            cid, lambda: account.send(cid, b.link, defer=True), lambda _r, error: (self.show_notice(error), self.fill_list(), self.show_conversation())), without=user)))
        copy.connect("clicked", lambda b: (self.get_clipboard().set(b.link), b.set_label("Link kopiert")))
        tone = self.tone_button(make, label="Per Ton teilen")
        box.append(area)
        box.append(link_label)
        box.append(send)
        box.append(tone)
        box.append(copy)
        if not user:
            box.append(pin_button)
            box.append(pin_label)
        self.contact_tone = tone
        dialog.connect("closed", lambda *_: tone.quiet())
        dialog.set_extra_child(box)
        dialog.add_response("fertig", "Fertig")

        def drawn(link, error):
            if error:
                link_label.set_label(error)
                return
            qr = QrCode.encode_text(link, QrCode.Ecc.MEDIUM)

            def draw(_area, cr, width, height):
                size = qr.get_size() + 8
                scale = min(width, height) / size
                cr.set_source_rgb(1, 1, 1)
                cr.paint()
                cr.set_source_rgb(0, 0, 0)
                for y in range(qr.get_size()):
                    for x in range(qr.get_size()):
                        if qr.get_module(x, y):
                            cr.rectangle((x + 4) * scale, (y + 4) * scale, scale + 0.5, scale + 0.5)
                cr.fill()
            area.set_draw_func(draw)
            area.update_property([Gtk.AccessibleProperty.LABEL], [f"QR-Code zum Hinzufügen von {user or account.username}"])
            link_label.set_label(link)
            for one in (send, copy):
                one.set_sensitive(True)
                one.link = link
        self.worker.do(make, drawn)

        def pin_made(pin, error):
            pin_label.set_label(f"{pin}  · 10 Minuten gültig, einmal" if pin else (error or ""))
        pin_button.connect("clicked", lambda *_: self.worker.do(account.new_pin, pin_made))
        dialog.present(self)
        if play:
            tone.button.emit("clicked")
        self.share_buttons = (send, copy)
        self.code_dialog = (dialog, link_label, pin_label)       # for the GUI test

    def share_menu(self, widget, user=None):
        """Right click (or a long press) on a person or on „Neue Nachricht“ (47363330): straight to the tones, or every way."""
        def show(gesture, *_):
            widget = gesture.get_widget()
            if widget is None or self.account is None:
                return
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_start=6, margin_end=6, margin_top=6, margin_bottom=6)
            popover = Gtk.Popover(child=box)
            box.append(Gtk.Label(label=self.account.display(user) if user else "Mein Kontakt", css_classes=["lichat-name"]))
            for label, play in SHARE_WAYS:
                item = Gtk.Button(label=label, css_classes=["flat"])
                item.connect("clicked", lambda _b, p=play: (popover.popdown(), self.close_contact_menu(), self.show_contact(user, p)))
                box.append(item)
            hang(popover, widget)
            popover.popup()
            self.person_menu = popover
        for gesture, signal in ((Gtk.GestureClick(button=3), "pressed"), (Gtk.GestureLongPress(), "pressed")):
            gesture.connect(signal, show)
            widget.add_controller(gesture)
        menu_key(widget, show)

    def close_contact_menu(self):
        if getattr(self, "contact_button", None) is not None:
            self.contact_button.popdown()

    def offer_contact(self, link):
        """A contact somebody passed on – a card, a link, a passed-on code: shown first, added only by hand, never verified."""
        what = Account.parse_link(link)
        if not what or what["art"] != "kontakt":
            self.show_notice("Das ist kein LiChat-Kontakt")
            return
        account = self.account
        self.confirm_heard(what, link, self, lambda text: self.open_chat_with(
            lambda: account.add_contact_link(text, seen=False, source="zum geteilten Kontakt")[0]), by_sound=False)

    def contact_card(self, message, mine):
        """A message that is only a contact link (47363330): whose contact, and „Hinzufügen“ for the others."""
        name, address = contact_name(message["text"]), (Account.parse_link(message["text"]) or {}).get("adresse")
        # „erika“ of another server is not the one from here
        elsewhere = bool(address and self.account.device.home and address != self.account.device.home)
        full = f"{name}@{address}" if elsewhere else self.account.full_name(name)
        name = full if elsewhere else name
        shown = self.account.display(name)
        card = Gtk.Box(spacing=10, css_classes=["lichat-bubble", "lichat-mine" if mine else "lichat-theirs", "lichat-contact"],
                       halign=Gtk.Align.END if mine else Gtk.Align.START, margin_top=2)
        card.append(avatar(shown, 40, self.account.picture(name)))
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        text.append(Gtk.Label(label=shown, xalign=0, css_classes=["lichat-name"]))
        text.append(Gtk.Label(label=f"Kontakt · {full}" if full != shown else "Kontakt", xalign=0, css_classes=["lichat-contact-kind"]))
        card.append(text)
        if name != self.account.username and not mine:
            add = Gtk.Button(label="Hinzufügen", valign=Gtk.Align.CENTER, tooltip_text=f"{shown} zu deinen Kontakten hinzufügen")
            add.connect("clicked", lambda *_: self.offer_contact(message["text"].strip()))
            card.append(add)
            card.add = add
        return card

    def start_composing(self, partner=None):
        self.composing, self.partner, self.partner_quote = True, partner, None
        self.current = None
        self.list.unselect_all()
        self.to_entry.set_text("")
        self.show_conversation()
        self.to_entry.grab_focus()

    def show_notice(self, text):
        if text and self.account and self.current and not self.composing and text == (self.account.question(self.current) or {}).get("text"):
            text = None                 # the bar says it already
        if text and not (self.notice.get_visible() and self.notice.get_label() == text):           # the same one again and again is said once
            self.notice.announce(text, Gtk.AccessibleAnnouncementPriority.MEDIUM)
        self.notice.remove_css_class("lichat-notice-info")       # a problem is red again (show_info makes it grey)
        self.notice.set_label(text or "")
        self.notice.set_visible(bool(text))
        self.offer(text)
        self.notice_in, self.notice_at, self.notice_net = (self.current, self.composing), time.monotonic(), text in UNREACHABLE

    def offer(self, text):
        """What was said is something missing on this computer: the command for it, to copy, as for phone calls."""
        if text not in fehlt.HELP or self.offered is not None:
            return
        heading, body, command = fehlt.HELP[text]
        self.offered = Adw.AlertDialog(heading=heading, body=f"{text} {body}")
        self.offered.set_extra_child(Command(command))
        self.offered.add_response("zu", "Schließen")
        self.offered.connect("closed", lambda *_: setattr(self, "offered", None))
        self.offered.present(self)

    # ------------------------------------------------------------------------------------------ server work

    def seen_now(self):
        """The open conversation is before someone's eyes: read, and its notification goes (2e35e6a3) – also when it came in while
        another window was in front (Michelle 27.12.)."""
        cid, account = self.current, self.account
        if cid is None or account is None or cid not in account.chats or self.composing or not (self.is_active() and self.get_visible()):
            return
        if self.get_application():
            self.get_application().withdraw_notification(f"lichat-{cid}")
        new = account.unread(cid)
        self.worker.do(lambda: account.mark_read(cid), lambda *_: (self.update_dock(), new and self.fill_list(), self.look_for_expired()))          # f145: with reading, their time begins

    def look_again(self, *_):
        """LiChat was opened or something is sent: a pause after an error ends now, not after up to a minute."""
        if getattr(self, "listener", None) is not None:
            self.listener.soon()
        if self.masto_listener:
            self.masto_listener.soon()

    def send(self, silent=False, later=None, effect=None):
        """[silent] (f021): without sound for the others; [later] (f020): planned, sent at that time (unix seconds)."""
        self.look_again()
        if self.fedi_here():
            self.fedi_send(silent, later, effect)
            return
        if getattr(self, "sound_bar", None) is not None:
            if silent or later or effect:
                self.sound_note.set_label("Das geht nur über das Netz. „Fertig“ beendet die Töne.")
            else:
                self.send_by_sound()
            return
        text = self.input.get_text().strip()
        if self.too_long(text, silent or later or effect):
            return
        if self.staged and not self.composing and not getattr(self, "editing", None) and self.current is not None:
            if silent or later or effect:
                self.show_notice("Anhänge gehen sofort und ohne Effekt – einfach Enter drücken.")
                return
            if self.account.file_names is None and any(i.names for i in self.staged):          # until it is decided everything stays where it is
                cid = self.current
                self.before_document(lambda: self.current == cid and not self.composing and self.send())
                return
            self.input.set_text("")
            self.input.grab_focus()
            self.send_staged(text)
            return
        if not text:
            return
        account, keep = self.account, None
        if self.current == CALLS and not self.composing:          # listening first, then it says how long it will take
            self.listen_to_all()
            return
        if self.composing:
            names = self.typed_people()
            if not names:
                self.show_notice("An wen? Benutzernamen eintragen.")
                return
            if self.beginning:                  # „Senden“ twice: it is on its way
                return
            self.beginning, about = True, self.partner_quote

            def job():
                try:
                    cid = account.chat_with_all(names)
                except CodeNeeded as error:
                    GLib.idle_add(self.offer_to_ask, error.name)
                    raise
                before = len(account.chats[cid]["messages"])
                try:
                    account.send(cid, text, quote=about)
                except Exception as error:          # the conversation is there: it goes on in there, sending again must not begin anything
                    if not any(m.get("from") == account.username and m.get("text") == text for m in account.chats[cid]["messages"][before:]):
                        account.set_draft(cid, text)
                        if about:
                            account.set_draft_quote(cid, about)
                    return cid, plainly(error)
                return cid, None
        elif getattr(self, "editing", None):
            cid, mid = self.current, self.editing["mid"]
            self.end_reply()

            self.input.set_text("")
            self.input.grab_focus()
            self.change_and_tell(cid, mid, "edit", text)
            return
        else:
            cid = self.current
            reply = self.reply_to["mid"] if getattr(self, "reply_to", None) else None
            quote = account.draft_quote(cid) if not reply else None
            begun = account.draft(cid)              # 7bfb0191: goes together with the message
            preview = self.take_preview()

            def keep():
                return account.send(cid, text, reply_to=reply, changed=self.upload_moved, silent=silent, later=later, effect=effect, quote=quote,
                                    begun=begun, preview=preview, defer=True)
        if not self.composing:
            # Straight on writing (Olaf 10.10.): the field is empty at once, the bubble comes with „wartet“ – nothing
            # locks, not even a photo going up beside it.
            self.input.set_text("")
            self.input.grab_focus()
        else:
            self.input.set_sensitive(False)     # a new chat: its first message decides where the next ones go

        composing = self.composing

        def done(cid, error):
            if composing:
                self.beginning = False
                cid, error = cid or (None, error)
            self.show_notice(error)
            if not composing:
                # The field was emptied at sending – what is typed there now is the next message, it stays. A failure
                # keeps the bubble with „Nicht gesendet“ under it: a click sends it again, the connection coming back too.
                self.fill_list()
                self.show_conversation()
                return
            self.input.set_sensitive(True)
            if self.account is not account or not self.composing or self.typed_people() != names:          # somewhere else by now
                self.fill_list()
                return
            self.input.grab_focus()
            if not cid:
                return
            self.input.set_text("")
            self.composing = False
            self.current = cid
            self.fill_list()
            self.show_conversation()
            self.show_notice(error)

        if keep is None:
            self.worker.do(job, done)
            return
        self.keep_and_send(cid, keep, done)          # on its way to the disk before anything here may have to wait
        self._sending_quote = True              # end_reply must not drop the quote that is about to go
        self.end_reply()
        self._sending_quote = False

    def resent(self):
        if self.notice_net or self.notice.get_label() == STILL_HERE:                # „Keine Verbindung“ is over: something went out
            self.show_notice("")
        self.fill_list()
        self.show_conversation()
        return False

    NOTICE_S = 8

    def no_way(self, text):
        self.show_notice(text)
        self.notice_net = True
        self.offline = text not in (TROUBLE, fehlertext.SIGNED_OUT) and not re.search(r"\(\d{3}\)$", text)          # a server that answers is not „kein Netz“
        self.offer_sound()

    def offer_sound(self):
        """Without a network the conversation offers the acoustic way – only offers, a tap starts it (Olaf 26.12., 68425a40)."""
        cid = self.current
        on = self.offline and not self.composing and cid is not None and getattr(self, "sound_bar", None) is None and self.account.sound_possible(cid)
        if on:
            self.sound_offer_text.set_label(f"Ist jemand aus „{self.account.title(cid)}“ in der Nähe?" if len(self.account.members(cid)) > 2
                                            else f"Ist {self.account.title(cid)} in der Nähe?")
            self.sound_offer_radio.set_visible(self.account.sound_possible(cid, "funk"))
        self.sound_offer.set_visible(on)

    def fetched(self, news):
        # „Keine Verbindung“ is over at once; anything else stays long enough to be read – a fetch can end right after it appeared
        if self.notice.get_visible() and (self.notice_net or time.monotonic() - self.notice_at > self.NOTICE_S):
            self.show_notice("")
        if self.offline:
            self.offline = False
            self.offer_sound()
        self.ask_mine_once()
        self.tell(news)

    def tell(self, news):
        if not news:
            return
        self.phone_news(news)
        self.hint_news(news)
        self.backup_news(news)
        self.warn()
        self.fill_list()
        # new bubbles, or ticks that moved; from another device of mine: names, pictures, who is blocked (2b67751e) – only what differs is built
        if self.current and any(n.get("chat") == self.current or n.get("settings") and not n.get("status") for n in news):
            self.show_conversation()
        read = self.read_already(news)
        for item in news:
            if item.get("text") is None or item.get("system") or item.get("from") in (None, self.account.username):
                continue
            read[item["chat"]] = read.get(item["chat"], 0) - 1
            if read[item["chat"]] >= 0:
                continue     # nothing to tell any more: neither banner nor tone
            if self.is_active() and self.get_visible() and item["chat"] == self.current:
                continue
            if self.account.quiet(item["chat"]) and not item.get("mention"):
                continue     # muted (card d45b319a) or archived – a mention still comes through (d54175ed)
            self.notify(item)

    def read_already(self, news):
        """8db81f59: {chat: how many of the first messages here came in together with the word that I read them on the phone}"""
        came = {}
        for item in news:
            if item.get("text") is not None and not item.get("system") and item.get("from") not in (None, self.account.username):
                came[item["chat"]] = came.get(item["chat"], 0) + 1
        return {cid: n - self.account.unread(cid) for cid, n in came.items() if (self.account.chats.get(cid) or {}).get("gelesen_mid")}

    def notify(self, item):
        """A GNOME notification. By default only „Neue Nachricht“ (Michelle S4) – sender and text only when switched on."""
        note = Gio.Notification.new("LiChat")
        if self.settings["vorschau"]:
            who = self.account.display(item["from"])     # the display name, not the user name
            if self.account.is_fedi(item["chat"]):
                who = f"{self.account.title(item['chat'])} ({who})"        # anybody can call themselves what they like
            shown = preview_text(item["text"])         # no signs, a spoiler stays covered (f009)
            note.set_body(f"{who} hat dich erwähnt: {shown}" if item.get("mention") else f"{who}: {shown}")
        else:
            note.set_body("Neue Erwähnung" if item.get("mention") else "Neue Nachricht")
        if self.account.is_fedi(item["chat"]):
            note.set_title(f"LiChat: {OPEN_LINE}")
        target = GLib.Variant.new_string(item["chat"])
        note.set_default_action_and_target("app.oeffnen", target)
        for label, action in self.note_buttons(item["chat"]):
            note.add_button_with_target(label, action, target)
        if item.get("lautlos") and not item.get("mention"):
            note.set_priority(Gio.NotificationPriority.LOW)        # f021: sent „lautlos“ – no sound
        self.last_notification = note
        self.get_application().send_notification(f"lichat-{item['chat']}", note)
        self.ring_for(item)
        if self.notified is not None:
            self.notified.add(item["chat"])

    def note_buttons(self, cid):
        """f133, f134: [(label, action)] under a notification – none for a request, no „Antworten“ where nobody can write. GNOME has no
        text field there, so „Antworten“ opens the conversation, ready to type."""
        account = self.account
        chat = account.chats.get(cid)
        if chat is None or chat.get("anfrage") or account.question(cid):
            return []
        fedi = account.is_fedi(cid)
        can = account.fedi_can_write(cid) if fedi else cid != CALLS and not chat.get("removed")
        return ([("Antworten", "app.antworten")] if can else []) + [("Als gelesen markieren", "app.gelesen")]

    def answer_from_note(self, cid):
        self.open_chat(cid)
        if cid == self.current:
            self.input.grab_focus()

    def read_from_note(self, cid):
        """Without opening LiChat. The others learn of it only where read receipts are on, as always (mark_read)."""
        account = self.account
        if account is None or cid not in account.chats:
            return
        self.get_application().withdraw_notification(f"lichat-{cid}")

        def done(*_):
            self.update_dock()
            self.fill_list()
            if cid == self.current:
                self.show_conversation()
        self.worker.do(lambda: account.mark_read(cid), done)

    def open_chat(self, cid):
        if cid in self.account.chats:
            self.composing = False
            self.current = cid
            self.fill_list()
            self.show_conversation()
            self.write_here()
        self.present()

    def write_here(self):
        """Opened to write: the next key goes into the input (5a2f1570), but never past an open dialog."""
        def go():
            if self.get_visible_dialog() is None and self.input.get_mapped() and self.input.is_sensitive():
                self.input.grab_focus()
            return False
        GLib.idle_add(go)          # the click itself puts the focus on the row

    def on_setting(self, action, value):
        action.set_state(value)
        self.set_setting(action.get_name(), value.get_boolean())
        if action.get_name() == "hintergrund" and not self.separate:   # a LICHAT_ORDNER LiChat never touches autostart
            autostart(value.get_boolean())
        if action.get_name() == "vorschau" and not value.get_boolean() and self.account is not None:          # those already up would go on showing it
            for cid in self.account.chats:
                for name in ("lichat", "lichat-anruf", "lichat-ton", warnung_view.NOTE):
                    self.get_application().withdraw_notification(f"{name}-{cid}")

    def explain_background(self):
        """Once, at the first start (Michelle Z6/Z7): what „im Hintergrund“ means, and that it can be switched off."""
        self.explained = Adw.AlertDialog(
            heading="Nachrichten auch bei geschlossenem Fenster",
            body="LiChat bleibt nach dem Schließen des Fensters verbunden und startet nach der Anmeldung am Rechner mit, "
                 "damit neue Nachrichten sofort ankommen. Sie kommen direkt von "
                 + ("deinem Mastodon-Anbieter" if self.alone else "deinem LiChat-Server und deinem Mastodon-Anbieter" if self.masto else "deinem LiChat-Server")
                 + ". Ohne Hintergrund kommen Nachrichten erst, wenn du LiChat öffnest.\n\n"
                 "Du kannst das jederzeit in den Einstellungen ändern.")
        self.explained.add_response("aus", "Ausschalten")
        self.explained.add_response("an", "Eingeschaltet lassen")
        self.explained.set_default_response("an")
        self.explained.connect("response", self.on_explained)
        self.explained.present(self)
        return False

    def on_explained(self, _dialog, response):
        self.set_setting("erklaert", True)
        self.ask_updates()
        if response == "aus":
            self.activate_action("win.hintergrund", None)

    # ------------------------------------------------------------------------------------------ ticks (card db70d358)

    TAPBACKS = ("❤️", "👍", "👎", "😂", "‼️", "❓")

    def message_menu(self, cid, message, widget):
        self.close_menus("open_menu")
        mine = (message.get("reaktionen") or {}).get(self.account.username, "")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=8, margin_end=8, margin_top=8, margin_bottom=8)
        row = Gtk.Box(spacing=2)
        popover = Gtk.Popover(child=box, has_arrow=True)
        if message.get("netz"):
            self.fedi_message_menu(cid, message, box, popover)
            hang(popover, widget)
            popover.popup()
            self.open_menu = popover
            return
        if message.get("morse"):          # nobody else has it: no answer, no reaction, nothing over the network
            for label, action in (("Kopieren", lambda: self.get_clipboard().set(message["text"])),
                                  ("Löschen", lambda: self.worker.do(lambda: self.account.delete_message(cid, message["mid"]), lambda *_: self.show_conversation()))):
                button = Gtk.Button(label=label, css_classes=["flat"] + (["lichat-destructive"] if label == "Löschen" else []))
                button.connect("clicked", lambda _b, act=action: (popover.popdown(), act()))
                box.append(button)
            hang(popover, widget)
            popover.popup()
            self.open_menu = popover
            return
        for emoji in self.TAPBACKS:
            button = Gtk.Button(label=emoji, css_classes=["flat", "lichat-tapback"] + (["lichat-tapback-on"] if emoji == mine else []),
                                tooltip_text="Zurücknehmen" if emoji == mine else "Reagieren")
            button.connect("clicked", lambda _b, e=emoji: (popover.popdown(), self.react(cid, message["mid"], "" if e == mine else e)))
            row.append(button)
        if mine and mine not in self.TAPBACKS:
            # My own emoji from „+“ – shown chosen, a click takes it back.
            chosen = Gtk.Button(label=mine, css_classes=["flat", "lichat-tapback", "lichat-tapback-on"], tooltip_text="Zurücknehmen")
            chosen.connect("clicked", lambda *_: (popover.popdown(), self.react(cid, message["mid"], "")))
            row.append(chosen)
        # „+“: any emoji (Olaf 09.10., card a7d9d987) – GTK's own emoji chooser, like the Mac's.
        more = Gtk.MenuButton(label="+", css_classes=["flat", "lichat-tapback"], tooltip_text="Anderes Emoji")
        chooser = Gtk.EmojiChooser()
        chooser.connect("emoji-picked", lambda _c, e: (popover.popdown(), self.react(cid, message["mid"], e)))
        more.set_popover(chooser)
        row.append(more)
        number_keys(popover, row)
        box.append(row)
        answer = Gtk.Button(label="Antworten", css_classes=["flat"])
        answer.connect("clicked", lambda *_: (popover.popdown(), self.start_reply(message)))
        box.append(answer)
        chat = self.account.chats[cid]
        group = len(chat.get("roster", {})) > 2 or bool(chat.get("title"))

        def item(label, action, destructive=False):
            button = Gtk.Button(label=label, css_classes=["flat"] + (["lichat-destructive"] if destructive else []))
            button.connect("clicked", lambda *_: (popover.popdown(), action()))
            box.append(button)
        if (message.get("anhang") or {}).get("art") == "sticker" and message.get("from") != self.account.username:
            for label, action in self.sticker_actions(message["anhang"]):         # 32c97057: „Zu meinen Stickern“
                item(label, action)
        if group and message.get("from") != self.account.username:
            item("Privat antworten", lambda: self.private_reply(cid, message))
        if self.account.can_forward(message):
            item("Weiterleiten …", lambda: self.ask_forward(cid, message))
        pinned = (self.account.pinned_message(cid) or {}).get("mid") == message.get("mid")
        if cid != NOTES:
            item("Nicht mehr anheften" if pinned else "Anheften", lambda: self.pin(cid, None if pinned else message["mid"]))
        starred = bool(message.get("markiert"))
        item("Markierung entfernen" if starred else "Markieren",
             lambda: self.worker.do(lambda: self.account.star(cid, message["mid"], not starred), lambda *_: self.show_conversation()))
        if message.get("from") == self.account.username and cid != NOTES:
            item("Info", lambda: self.show_message_info(cid, message))
        if message.get("text"):
            copy = Gtk.Button(label="Kopieren", css_classes=["flat"])
            copy.connect("clicked", lambda *_: (popover.popdown(), self.get_clipboard().set(message["text"])))
            box.append(copy)
        delete = Gtk.Button(label="Löschen", css_classes=["flat", "lichat-destructive"])
        delete.connect("clicked", lambda *_: (popover.popdown(), self.worker.do(lambda: self.account.delete_message(cid, message["mid"]),
                                                                                 lambda *_: self.show_conversation())))
        box.append(delete)
        if self.account.can_end_poll(cid, message):
            item("Umfrage beenden …", lambda: self.ask_end_poll(cid, message), destructive=True)
        if self.account.can_edit(message):
            change = Gtk.Button(label="Bearbeiten", css_classes=["flat"])
            change.connect("clicked", lambda *_: (popover.popdown(), self.start_edit(message)))
            box.append(change)
        if self.account.can_unsend(message):
            back = Gtk.Button(label="Nachricht zurückziehen", css_classes=["flat", "lichat-destructive"])
            back.connect("clicked", lambda *_: (popover.popdown(), self.unsend(cid, message["mid"])))
            box.append(back)
        hang(popover, widget)
        popover.popup()
        self.open_menu = popover

    def show_versions(self, button, message):
        versions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=10, margin_end=10, margin_top=8, margin_bottom=8)
        for old in message["bearbeitet"]:
            versions.append(Gtk.Label(label=old.get("text", ""), wrap=True, max_width_chars=40, xalign=0, css_classes=["lichat-version"]))
        versions.append(Gtk.Label(label=message["text"], wrap=True, max_width_chars=40, xalign=0))
        self.versions_menu = Gtk.Popover(child=versions)
        hang(self.versions_menu, button)
        self.versions_menu.popup()

    def close_menus(self, *names):
        """Before the widgets go that they hang on."""
        for name in names:
            menu = getattr(self, name, None)
            setattr(self, name, None)
            if menu is not None and menu.get_parent() is not None:
                menu.popdown()
                menu.unparent()

    def trim_images(self, messages):
        """After a switch: the photos of this chat and the last few others stay, the rest is loaded again when needed."""
        here = {(m.get("anhang") or {}).get("id") for m in messages}
        for key in [k for k in self.full_images if k not in here][:-IMAGES_KEPT]:
            self.full_images.pop(key)
            self.gif_data.pop(key, None)
            self.loading_images.discard(key)

    def react(self, cid, mid, emoji):
        self.change_and_tell(cid, mid, "react", emoji)

    def start_edit(self, message):
        """Correcting one of my messages (card 4ceca163): its text in the input line, „Nachricht bearbeiten“ above it."""
        self.leave_sound()              # an answer or a correction goes over the network
        self.reply_to = None
        self.editing = message
        self.reply_label.set_label(f"Nachricht bearbeiten: {message.get('text', '')}")
        self.reply_line.set_visible(True)
        self.input.set_text(message.get("text", ""))
        self.input.grab_focus()
        self.input.set_position(-1)

    def unsend(self, cid, mid):
        self.change_and_tell(cid, mid, "unsend")

    def change_and_tell(self, cid, mid, what, *words):
        """Something about a message: kept and shown at once, whatever is under way before it (4332da11). Then it waits for its turn."""
        account = self.account

        def done(_r, error):
            self.show_notice(error)
            self.show_conversation()
            self.fill_list()
        if account.is_fedi(cid):
            self.worker.do(lambda: getattr(account, what)(cid, mid, *words), done)
            return

        def job():
            getattr(account, what)(cid, mid, *words, defer=True)
            self.worker.do(lambda: account.send_addenda(cid, mid), done)
        self.keeper.do(job, done)

    def send_due(self):
        """f020: every 15 s whatever was planned and is due goes out."""
        account = self.account
        if account is not None:
            self.worker.do(account.send_due, lambda sent, _e: sent and (self.fill_list(), self.show_conversation()))
            if self.listener is not None:
                self.listener.look_after()
            self.backup_look()
        return True

    def later_choices(self, now=None):
        """The quick times – in an hour, this evening at 20:00 (while it is still ahead), tomorrow 09:00 – like Android."""
        now = time.time() if now is None else now
        day = time.localtime(now)

        def at(days, hour):
            return int(time.mktime((day.tm_year, day.tm_mon, day.tm_mday + days, hour, 0, 0, 0, 0, -1)))
        hour = int(now) + 3600
        return [("In einer Stunde", hour)] + ([("Heute 20:00", at(0, 20))] if at(0, 20) > hour else []) + [("Morgen 09:00", at(1, 9))]

    def ask_later(self):
        """„Später senden …“: a quick time or one typed in („24.12. 18:00“)."""
        if not self.input.get_text().strip() or self.composing or self.current is None:
            return
        if self.editing:
            self.show_notice("Eine Änderung geht sofort – einfach Enter drücken.")
            return
        if self.staged or self.current == CALLS or getattr(self, "sound_bar", None) is not None or self.fedi_here():
            self.send(later=1)          # not from here – send() says why, before anybody picks a time
            return
        account, cid, text = self.account, self.current, self.input.get_text().strip()
        reply = self.reply_to["mid"] if self.reply_to else None

        def plan(when):
            if self.current == cid and not self.composing:
                self.send(later=when)
                return
            # Another conversation was opened meanwhile, the field holds what belongs there: this one from its draft.
            quote, begun = account.draft_quote(cid) if not reply else None, account.draft(cid)

            self.keep_and_send(cid, lambda: account.send(cid, text, reply_to=reply, changed=self.upload_moved, later=when, quote=quote, begun=begun, defer=True), lambda _r, error: (self.show_notice(error), self.fill_list(), self.show_conversation()))
        dialog = Adw.AlertDialog(heading="Später senden", body="Wann soll die Nachricht rausgehen? Dein Rechner muss dann an sein.")
        typed = Gtk.Entry(placeholder_text="oder eigene Zeit, z. B. 24.12. 18:00")
        dialog.set_extra_child(typed)
        choices = self.later_choices()
        dialog.add_response("abbrechen", "Abbrechen")
        for k, (label, _at) in enumerate(choices):
            dialog.add_response(f"zeit{k}", label)
        dialog.add_response("eigene", "Eigene Zeit")

        def chosen(_dialog, answer):
            if answer.startswith("zeit"):
                plan(choices[int(answer[4:])][1])
            elif answer == "eigene":
                found = re.fullmatch(r"\s*(\d{1,2})\.(\d{1,2})\.(\d{4})?\s+(\d{1,2})[:.](\d{2})\s*", typed.get_text())
                if not found:
                    self.show_notice("Zeit so eingeben: 24.12. 18:00")
                    return
                d, mo, y, h, mi = found.groups()
                when = int(time.mktime((int(y or time.localtime().tm_year), int(mo), int(d), int(h), int(mi), 0, 0, 0, -1)))
                if when <= time.time():
                    self.show_notice("Der Zeitpunkt ist schon vorbei")
                    return
                plan(when)
        dialog.connect("response", chosen)
        self.later_dialog = (dialog, typed, chosen)         # for the GUI test
        dialog.present(self)

    # ------------------------------------------------------------------------------------------ effects (f012–f014)
    # Like Messages: an effect plays once when the message is new to me (arrives, or I send it) and on „Wiedergeben“;
    # text effects run in a loop (CSS). Without animations (GNOME „Animationen“ off) nothing moves.

    def fresh_effect(self):
        played = self.__dict__.setdefault("effects_played", set())
        now = time.time()
        found = [(mid, kind) for mid, (_w, kind) in self.effect_of.items() if mid not in played]
        fresh = None
        for mid, kind in found:
            message = next((m for m in self.account.chats[self.current]["messages"] if m.get("mid") == mid), {})
            if now - message.get("at", 0) <= 600:
                fresh = mid
        for mid, _kind in found:
            played.add(mid)
        if fresh is not None:
            GLib.idle_add(lambda: self.play_effect(fresh) and False)

    def play_effect(self, mid):
        if mid not in self.effect_of or not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            return False
        widget, kind = self.effect_of[mid]
        if kind in SCREEN_EFFECTS:
            self.screen_effect = (kind, GLib.get_monotonic_time(), random.Random(mid))
            self.effect_area.set_visible(True)
            self.effect_area.add_tick_callback(self.effect_tick)
        elif kind in ("knall", "laut", "sanft"):
            widget.remove_css_class(f"lichat-effekt-{kind}")
            GLib.idle_add(lambda: widget.add_css_class(f"lichat-effekt-{kind}") and False)     # again from the start
        return True

    SCREEN_SECONDS = 3.2

    def effect_tick(self, area, _clock):
        kind, start, _r = self.screen_effect
        if (GLib.get_monotonic_time() - start) / 1e6 > self.SCREEN_SECONDS:
            area.set_visible(False)
            self.screen_effect = None
            return False
        area.queue_draw()
        return True

    def draw_screen_effect(self, _area, cr, w, h):
        if not getattr(self, "screen_effect", None):
            return
        kind, start, _r = self.screen_effect
        t = min(1.0, (GLib.get_monotonic_time() - start) / 1e6 / self.SCREEN_SECONDS)
        r = random.Random(start)
        palette = [(1, .23, .19), (1, .58, 0), (1, .8, 0), (.2, .78, .35), (.04, .52, 1), (.69, .32, .87), (1, .18, .33)]
        fade = (1 - t) / 0.2 if t > 0.8 else 1.0
        if kind == "konfetti":
            for _ in range(140):
                x, y, vx, vy = r.random(), -0.1 - r.random() * 0.4, (r.random() - .5) * .15, .45 + r.random() * .5
                c, size, spin = r.choice(palette), 4 + r.random() * 5, r.random() * 12
                cr.save()
                cr.translate((x + vx * t * 3) * w, (y + vy * t * 2.2) * h)
                cr.rotate(spin * t)
                cr.set_source_rgba(*c, fade)
                cr.rectangle(-size, -size / 2, size * 2, size)
                cr.fill()
                cr.restore()
        elif kind == "ballons":
            for _ in range(16):
                x, y, vy, c, size, delay = r.random(), 1.15 + r.random() * .3, -(.45 + r.random() * .35), r.choice(palette), 22 + r.random() * 12, r.random() * .25
                life = max(0.0, (t - delay) / (1 - delay))
                px, py = (x + 0.02 * math.sin(life * 10 + x * 6)) * w, (y + vy * life * 2.4) * h
                cr.set_source_rgba(*c, 0.9 * fade)
                cr.save()
                cr.translate(px, py)
                cr.scale(0.8, 1.0)
                cr.arc(0, 0, size, 0, 2 * math.pi)
                cr.restore()
                cr.fill()
                cr.set_source_rgba(0.5, 0.5, 0.5, 0.6 * fade)
                cr.move_to(px, py + size)
                cr.line_to(px, py + size * 3.2)
                cr.stroke()
        elif kind == "liebe":
            for _ in range(26):
                x, vx, vy, size, delay = .5 + (r.random() - .5) * .5, (r.random() - .5) * .35, -(.25 + r.random() * .45), 10 + r.random() * 14, r.random() * .4
                life = max(0.0, (t - delay) / (1 - delay))
                if life <= 0:
                    continue
                px, py, s = (x + vx * life) * w, (.75 + vy * life) * h, size * (.6 + .6 * life)
                cr.set_source_rgba(1, .18, .33, fade)
                cr.move_to(px, py + s * .35)
                cr.curve_to(px - s * 1.1, py - s * .3, px - s * .45, py - s * .95, px, py - s * .4)
                cr.curve_to(px + s * .45, py - s * .95, px + s * 1.1, py - s * .3, px, py + s * .35)
                cr.fill()
        else:                                     # feuerwerk
            for burst in range(4):
                x, y, c, delay = .2 + r.random() * .6, .15 + r.random() * .35, r.choice(palette), burst * .18
                life = max(0.0, (t - delay) / (1 - delay))
                if life <= 0:
                    continue
                reach = 0.22 * w * (1 - (1 - life) ** 2)
                cr.set_source_rgba(*c, fade)
                for k in range(26):
                    angle = 2 * math.pi * k / 26
                    cr.arc(x * w + math.cos(angle) * reach, y * h + math.sin(angle) * reach + 0.08 * h * life * life, 2.4, 0, 2 * math.pi)
                    cr.fill()

    # ------------------------------------------------------------------------------------------ message actions (49bec05f)

    def pin(self, cid, mid):
        account = self.account
        self.worker.do(lambda: account.pin_message(cid, mid), lambda _r, error: (self.show_notice(error), self.show_conversation()))

    def show_pinned(self):
        pinned = self.account.pinned_message(self.current) if self.current and not self.composing else None
        self.pin_bar.set_visible(pinned is not None)
        if pinned is not None:
            label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["lichat-pin-text"])
            label.set_markup(f'<span foreground="{farben.named(self.settings["farben"], self.wants_dark(), strong())["lc_pinned"]}" weight="bold">Angeheftet</span>  {GLib.markup_escape_text(Account.describe(pinned))}')
            self.pin_label.set_child(label)
            self.pin_label.update_property([Gtk.AccessibleProperty.LABEL], [f"Angeheftet: {Account.describe(pinned)}"])

    def to_pinned(self):
        pinned = self.account.pinned_message(self.current)
        if pinned and pinned.get("mid"):
            self.go_to(pinned["mid"])

    def ask_forward(self, cid, message):
        """f043: to which of my other chats."""
        self.pick_chat("Weiterleiten an", lambda target: self.forward(cid, message, target), cid)

    def pick_chat(self, heading, chosen, cid=None, without=None):
        """A click only chooses, „Senden“ sends (b29a8fec). [without]: a contact is not offered to the person it is."""
        account = self.account
        dialog = Adw.AlertDialog(heading=heading)
        targets = [c for c in account.visible_chats() if c != cid and (without is None or account.person_of(c) != without)
                   and not account.chats[c].get("geloescht") and not account.chats[c].get("removed")]
        if cid != NOTES and not self.alone:               # always there, also before the first one (807d3617)
            targets = [NOTES] + [c for c in targets if c != NOTES]
        titles = {c: NOTES_TITLE if c == NOTES else account.title(c) for c in targets}
        others = {c: [u for u in account.chats[c]["roster"] if u != account.username] if c in account.chats else [] for c in targets}
        words = {c: " ".join([titles[c], *others[c], *(account.display(u) for u in others[c])]).casefold() for c in targets}
        names, picked, marks = list(titles.values()), [], {}
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        search = Gtk.SearchEntry(placeholder_text="Suchen")
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        to = Gtk.Label(css_classes=["lichat-subtitle"], xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=36)

        def choose(target):
            picked[:] = [target]
            to.set_label(f"An: {titles[target]}")
            dialog.set_response_enabled("senden", True)
            for c, (button, mark) in marks.items():
                mark.set_opacity(c == target)
                button.update_state([Gtk.AccessibleState.SELECTED], [c == target])

        def row(target):
            line = self.notes_line() if target == NOTES else Gtk.Box(spacing=10)
            if target != NOTES:
                said = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
                said.append(Gtk.Label(label=titles[target], xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=30))
                if names.count(titles[target]) > 1:                 # which of the two
                    person = account.person_of(target)
                    said.append(Gtk.Label(label=f"@{person}" if person else f"Gruppe, {len(others[target]) + 1} Personen", xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                          css_classes=["lichat-subtitle"]))
                line.append(said)
            mark = Gtk.Label(label="✓", css_classes=["lichat-picked"], opacity=target in picked)
            line.append(mark)
            button = Gtk.Button(child=line, css_classes=["flat", "lichat-person"], accessible_role=Gtk.AccessibleRole.OPTION)
            button.update_state([Gtk.AccessibleState.SELECTED], [target in picked])
            button.connect("clicked", lambda *_: choose(target))
            button.target = target                                  # for the GUI test
            marks[target] = button, mark
            return button

        def fill(*_):
            while (child := rows.get_first_child()) is not None:
                rows.remove(child)
            marks.clear()
            typed = search.get_text().strip().casefold().lstrip("@")
            shown = [c for c in targets if all(part in words[c] for part in typed.split())]
            for target in shown:
                rows.append(row(target))
            if not shown:
                rows.append(Gtk.Label(label="Nichts gefunden" if targets else "Keine anderen Gespräche", margin_top=8, margin_bottom=8, css_classes=["dim-label"]))
        search.connect("search-changed", fill)
        search.set_visible(bool(targets))
        fill()
        for part in (search, Gtk.ScrolledWindow(child=rows, min_content_height=min(300, 44 * max(1, len(targets))), hscrollbar_policy=Gtk.PolicyType.NEVER), to):
            box.append(part)
        dialog.set_extra_child(box)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("senden", "Senden")
        dialog.set_response_appearance("senden", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_response_enabled("senden", False)
        dialog.set_default_response("senden")
        dialog.set_close_response("abbrechen")

        def answered(_d, answer):
            if answer != "senden" or not picked:
                return
            if picked[0] == NOTES:
                account.notes_open()
            chosen(picked[0])
        dialog.connect("response", answered)
        self.forward_dialog = (dialog, targets)          # for the GUI test
        dialog.present(self)

    def forward(self, cid, message, target):
        account, info = self.account, message.get("anhang") or {}
        if info.get("art") == "datei" and not str(info.get("mime")).startswith(("image/", "video/", "audio/")) and account.file_names is None:
            return self.before_document(lambda: self.forward(cid, message, target))
        def go(anyway=False):
            if info and ((info.get("groesse") or 0) > 20 << 20 or not (account.folder / "anhaenge" / str(info.get("id"))).exists()):          # fetched first, or large: holds up nothing
                self.uploader.do(lambda: or_not_clean(lambda: account.forward(cid, message["mid"], target, changed=self.upload_moved, anyway=anyway)), done)
            else:
                self.keep_and_send(target, lambda: or_not_clean(lambda: account.forward(cid, message["mid"], target, changed=self.upload_moved, anyway=anyway, defer=True)),
                                   done, attachment=bool(info))

        def done(result, error):
            if isinstance(result, NotClean):
                return self.ask_unclean([(result.thing, lambda: go(True))], target)
            self.show_notice(error)
            self.fill_list()
            self.show_conversation()
        go()

    def private_reply(self, cid, message):
        """f036: out of the group into the 1:1 chat with the sender – the group message waits there as the quote."""
        self.write_to(message["from"], {"from": message["from"], "text": verschwinden.WILL_GO if message.get("frist") else Account.describe(message)[:120],
                                        "gruppe": self.account.title(cid)})

    def show_message_info(self, cid, message):
        """f057/f032/f033: when it went, and per person delivered / read."""
        info = self.account.message_info(cid, message["mid"])

        def when(at):
            return time.strftime("%d.%m. %H:%M", time.localtime(at)) if at else "–"
        lines = [f"Gesendet  {when(info['gesendet'])}"] + ([f"Bearbeitet  {when(info['bearbeitet'])}"] if info.get("bearbeitet") else [])
        receipts = self.account.receipts_for(cid)
        for person, got, read in info["personen"]:
            lines.append(f"\n{self.account.display(person)}\n  Zugestellt  {when(got)}\n  Gelesen  "
                         + (when(read) if receipts else "(Lesebestätigungen aus)"))
        dialog = Adw.AlertDialog(heading="Info", body="\n".join(lines))
        dialog.add_response("ok", "Fertig")
        self.info_dialog = dialog
        dialog.present(self)

    def show_about(self):
        about = Adw.AboutDialog(application_name="LiChat", version=VERSION, developer_name="LiSoftware",
                                website="https://lisoftware.de/lichat/", license_type=Gtk.License.GPL_3_0_ONLY,
                                comments="Ende-zu-Ende-verschlüsselt (MLS), auf deinem eigenen Server.",
                                application_icon="io.github.veritasx1.LiChat")
        here = Path(__file__).resolve().parents
        for file in (here[1] / "LIZENZEN-DRITTER.txt", here[2] / "shared" / "lizenzen" / "LIZENZEN-DRITTER.txt"):          # installed; from the sources (161e53c3)
            if file.is_file():
                about.add_link("Lizenzen der enthaltenen Bestandteile", file.as_uri())
                break
        self.about_dialog = about
        about.present(self)

    INK_WORDS = "verdeckt, zum Aufdecken anklicken"

    def cover_for_reader(self, label, message):
        """Michelle: a covered spoiler must not be read aloud – until uncovered the screen reader hears what it is."""
        if self.spoiler_shown(message):
            return
        if message.get("effekt") == "tinte":
            label.update_property([Gtk.AccessibleProperty.LABEL], [self.INK_WORDS])
            return
        plain, spans = formatted(message.get("text", ""))
        if part := langtext.start(message.get("text", "")):
            plain, spans = plain[part[0]:part[1]], langtext.within(spans, *part)
        covered = sorted((s for s in spans if s[2] == "spoiler"), reverse=True)
        for start, end, _k, _t in covered:
            plain = plain[:start] + f"({self.INK_WORDS})" + plain[end:]
        if covered:
            label.update_property([Gtk.AccessibleProperty.LABEL], [plain])

    def spoiler_shown(self, message):
        return message.get("mid") in self.spoilers

    def inked(self, label, message, mine):
        """The label itself, or with something covered in it the bubble with the glittering grains (07ecc820)."""
        text, whole = message.get("text", ""), message.get("effekt") == "tinte"
        plain, spans = formatted(text)
        part = langtext.start(text)
        if part:
            plain, spans = plain[part[0]:part[1]].rstrip("\n"), langtext.within(spans, *part)
        ranges = [(0, len(plain))] if whole else [(a, min(b, len(plain))) for a, b, kind, _t in spans if kind == "spoiler" and a < len(plain)]
        if not ranges:
            return label
        ink = InkBubble(label, lambda alpha: bubble_markup(text, alpha is None, whole, alpha or 1, part), ranges,
                        self.spoiler_shown(message), lambda: self.light_text(mine))
        self.inks[message.get("mid")] = ink
        return ink

    def cover(self, mid, message):
        """The time is over: covered again, for the screen reader too."""
        self.spoilers.pop(mid, None)
        ink = self.inks.get(mid)
        if ink is not None:
            ink.reveal(False)
            self.cover_for_reader(ink.label, message)
        return False

    def cover_all(self):
        for timer in self.spoilers.values():
            GLib.source_remove(timer)
        self.spoilers = {}

    def bubble_link(self, label, uri, message):
        """A click on a link in a bubble: a spoiler uncovers (f009); a link with a title shows its real address first
        (f011, a title can say anything); every other link opens as before."""
        if uri.startswith(SPOILER):
            mid = message.get("mid")
            if mid in self.spoilers:
                return True
            self.spoilers[mid] = GLib.timeout_add(int(seconds_shown(len(message["text"])) * 1000), self.cover, mid, message)
            self.inks[mid].reveal(True)
            label.reset_property(Gtk.AccessibleProperty.LABEL)
            return True
        if (Account.parse_link(uri) or {}).get("art") == "gruppe":
            self.offer_group(uri)            # stays in LiChat: the browser would only hand it back
            return True
        titled = [t for _a, _b, kind, t in formatted(message.get("text", ""))[1] if kind == "link"]
        if uri in titled:
            self.ask_open(uri)
            return True
        return False

    def ask_open(self, uri):
        dialog = Adw.AlertDialog(heading="Link öffnen?", body=uri)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("oeffnen", "Öffnen")
        dialog.set_response_appearance("oeffnen", Adw.ResponseAppearance.SUGGESTED)
        dialog.connect("response", lambda _d, answer: answer == "oeffnen" and oeffnen.link(uri, self, self.show_notice))
        self.link_dialog = dialog          # for the GUI test
        dialog.present(self)

    def peek_scrolled(self, _controller, dx, _dy):
        """Two fingers to the left (dx > 0): the times show; to the right it is the bubble's (answer)."""
        if dx <= 0 and not self.peek_dx:
            return False
        self.peek_dx = max(0.0, self.peek_dx + dx)
        self.peek(self.peek_dx > 20)
        if self.peek_timer:
            GLib.source_remove(self.peek_timer)
        # a mouse with a side wheel never says „end“ – the times go after a moment without scrolling
        self.peek_timer = GLib.timeout_add(700, lambda: self.peek(False))
        return True

    def peek(self, show):
        if not show:
            self.peek_dx = 0.0
            if self.peek_timer:
                GLib.source_remove(self.peek_timer)
                self.peek_timer = 0
        for stamp in self.peek_times:
            stamp.set_visible(show)
        return False

    def answer_scrolled(self, controller, dx, message):
        """Two fingers to the right on a bubble: far enough and let go – answer it (like swiping on the iPhone)."""
        if dx is None:
            if getattr(controller, "pulled", 0) > 60:
                self.start_reply(message)
            controller.pulled = 0
            return False
        if dx >= 0:
            return False
        controller.pulled = getattr(controller, "pulled", 0) - dx
        return True

    def start_reply(self, message):
        """Answering: a line above the input with the quote, ✕ takes it back. It waits with the draft (f004)."""
        if message.get("netz") and not is_masto(self.current):
            return                 # over the bridge, a message always answers the last one
        self.show_reply(message)
        if self.current is not None and not self.composing and message.get("mid"):
            self.account.set_draft_reply(self.current, message["mid"])
        self.input.grab_focus()

    def show_reply(self, message):
        self.leave_sound()              # an answer or a correction goes over the network
        self.editing = None
        self.reply_to = message
        who = "dich" if message["from"] == self.account.username else self.account.display(message["from"])
        self.reply_label.set_label(f"Antwort an {who}: {Account.describe(message) or message.get('text', '')}")
        self.reply_line.set_visible(True)

    def show_quote(self, quote):
        """f036: privately from a group – the quote above the input until sent or ✕"""
        if quote:
            self.reply_label.set_label(f"Privat an {self.account.display(quote.get('from', ''))} aus „{quote.get('gruppe', '')}“: {quote.get('text', '')}")
            self.reply_line.set_visible(True)

    def take_reply(self, cid):
        """What the attachment leaving now answers – for send_attachment. The line above the input goes; a second one answers nothing."""
        if cid != self.current or self.composing or self.editing:
            return {}
        reply = self.reply_to["mid"] if self.reply_to else None
        quote = None if reply else self.account.draft_quote(cid)
        if reply or quote:
            self.end_reply()
        return {"reply_to": reply, "quote": quote}

    def end_reply(self):
        if self.reply_to is not None and self.current is not None and not self.composing:
            self.account.set_draft_reply(self.current, None)
        if self.reply_to is None and self.current is not None and not self.composing and self.account.draft_quote(self.current) \
                and not getattr(self, "_sending_quote", False):
            self.account.set_draft_quote(self.current, None)
        self.reply_to = None
        self.editing = None
        self.partner_quote = None
        self.reply_line.set_visible(False)

    def tick_line(self, cid, message):
        """Under my bubble, grey: the time and ◷ / ✓ / ✓✓ / blue ✓✓ (17 × 11, line 1.6, round ends – Olaf's scheme with
        Jaques). Not sent: a red line, a click sends it again."""
        state, at = self.account.tick(cid, message)
        if state == "geplant":
            # f020: planned – when it goes, and a click sends it now
            now = Gtk.Button(label=f"Geplant: {planned_when(message['at'])} – jetzt senden", css_classes=["flat", "lichat-planned"],
                             halign=Gtk.Align.END)
            now.connect("clicked", lambda *_: self.worker.do(lambda: self.account.send_planned_now(cid, message["mid"]),
                                                              lambda _r, error: (self.show_notice(error), self.show_conversation())))
            return now
        if state == "fehler" and message.get("netz"):
            return self.masto_failed(cid, message) if is_masto(cid) else self.fedi_failed(cid, message)
        if state == "fehler":
            retry = Gtk.Button(label="Nicht gesendet – klicken zum Wiederholen", css_classes=["flat", "lichat-failed"], halign=Gtk.Align.END)
            retry.connect("clicked", lambda *_: self.retry(cid, message["mid"]))
            return retry
        line = Gtk.Box(spacing=3, halign=Gtk.Align.END, css_classes=["lichat-meta"])
        clock = time.strftime("%H:%M", time.localtime(message["at"]))
        line.append(Gtk.Label(label=f"Wartet · {clock}" if state == "unterwegs" else clock, css_classes=["lichat-meta"]))
        if message.get("stand"):          # a note: nobody has to get it
            return line
        mark = Gtk.DrawingArea(content_width=17, content_height=11)
        mark.set_draw_func(self.draw_tick, state)
        line.append(mark)
        words = {"wartet": "Wird gesendet", "unterwegs": "Wartet auf Zustellung seit", "gesendet": "Gesendet", "zugestellt": "Zugestellt", "gelesen": "Gelesen"}[state]
        line.set_tooltip_text(f"{words} {time.strftime('%H:%M', time.localtime(at))}")
        line.update_property([Gtk.AccessibleProperty.LABEL], [f"{words} {time.strftime('%H:%M', time.localtime(at))}"])
        return line

    def draw_tick(self, area, cr, width, height, state):
        dark = self.has_css_class("lichat-dark")
        if state == "gelesen":
            cr.set_source_rgb(*lc(area, "lc_read"))
        elif self.tones or strong():
            cr.set_source_rgb(*lc(area, "lc_quiet"))
        else:
            cr.set_source_rgba(*((0.92, 0.92, 0.96, 0.6) if dark else (0.24, 0.24, 0.26, 0.6)))
        cr.set_line_cap(1)   # round
        cr.set_line_join(1)
        cr.set_line_width(1.3 if state in ("wartet", "unterwegs") else 1.6)
        if state in ("wartet", "unterwegs"):            # a small clock
            cr.arc(8.5, 5.5, 4.3, 0, 6.2832)
            cr.move_to(8.5, 3.2); cr.line_to(8.5, 5.7); cr.line_to(10.1, 6.7)
        elif state == "gesendet":        # one tick
            cr.move_to(4, 5.8); cr.line_to(6.6, 8.4); cr.line_to(12.6, 2.4)
        else:                            # two ticks
            cr.move_to(1.2, 5.8); cr.line_to(3.8, 8.4); cr.line_to(9.8, 2.4)
            cr.move_to(7.4, 8.1); cr.line_to(7.7, 8.4); cr.line_to(13.7, 2.4)
        cr.stroke()

    def beside(self, size):
        """Where an attachment goes up: one after the other – a large one beside them, else it would hold up every photo (a7f06566)."""
        return types.SimpleNamespace(do=Worker.wait) if size > 20 << 20 else self.uploader

    def keep_and_send(self, cid, keep, done, attachment=False):
        """[keep] lays it down, with defer=True: on the disk and a bubble at once, whatever is under way before it (2801e61c). Then it waits for its
        turn, and [done] hears how it went – or gets what [keep] gave instead of a message (NotClean)."""
        account = self.account

        def job():
            message = keep()
            if isinstance(message, dict):
                (self.uploader if attachment else self.worker).do(lambda: account.send_queued(cid, message, changed=self.upload_moved), done)
                return True
            GLib.idle_add(done, message, None)

        def kept(there, error):
            if error:
                done(None, error)
            elif there:
                self.fill_list()
                self.show_conversation()
        (self.packer if attachment else self.keeper).do(job, kept)

    def retry(self, cid, mid):
        account = self.account

        def done(_r, error):
            self.show_notice(error)
            self.show_conversation()

        message = next((m for m in account.chats[cid]["messages"] if m.get("mid") == mid), {})
        busy = self.beside(message["anhang"].get("groesse") or 0) if message.get("anhang") else self.worker
        busy.do(lambda: account.retry(cid, mid, changed=self.upload_moved), done)

    def upload_moved(self):
        """From the worker thread while an attachment goes up: redraw the conversation once, not for every piece."""
        if not getattr(self, "_redraw_waiting", False):
            self._redraw_waiting = True

            def redraw():
                self._redraw_waiting = False
                self.show_conversation()
                return False
            GLib.idle_add(redraw)

    def with_upload(self, box, message):
        """Under a bubble while it goes up or comes down: how far, and „Abbrechen“ (cf647f61, like the ring in Messages)."""
        account, info = self.account, (message or {}).get("anhang") or {}
        share, up = account.uploads.get((message or {}).get("mid")), True
        if share is None:
            share, up = account.downloads.get(info.get("id")), False
        if share is None:
            return box
        row = Gtk.Box(spacing=6, halign=Gtk.Align.END if message.get("from") == account.username else Gtk.Align.START, margin_top=4)
        if box.get_first_child() is not None:
            box.get_first_child().set_halign(row.get_halign())         # the bubble keeps its width
        size = max(0, info.get("groesse") or 0)
        says = f"{self.size_text(share * size)} von {self.size_text(size)}"
        bar = Gtk.ProgressBar(fraction=share, valign=Gtk.Align.CENTER, width_request=140,
                              tooltip_text=f"Wird {'gesendet' if up else 'geladen'}, {int(share * 100)} %")
        cancel = Gtk.Button(label="Abbrechen", css_classes=["flat"])
        cancel.connect("clicked", lambda *_: account.cancel_upload(message.get("mid")) if up else account.cancel_download(info.get("id")))
        row.append(bar)
        row.append(cancel)
        box.append(row)
        if size > 20 << 20:              # it takes a while: in numbers too (a7f06566)
            box.append(Gtk.Label(label=says, halign=row.get_halign(), css_classes=["caption", "dim-label"]))
        return box

    # ------------------------------------------------------------------------------------------ attachments

    def once_bubble(self, message, mine, box):
        """A one-time picture: never a preview, only what it is and where it stands (fe9f2029)."""
        if message["anhang"].get("art") == "sprache":
            return self.once_voice_bubble(message, mine, box)
        state = self.account.once_state(message)
        if state == "eigen":
            seen = message.get("geoeffnet_von") or {}
            note = "Geöffnet" if seen else "Nur einmal ansehen"
        else:
            note = {"neu": "Zum Ansehen antippen" if ONCE_ON_DESKTOP else "Nur auf dem Handy ansehen",
                    "geoeffnet": "Geöffnet", "abgelaufen": "Abgelaufen"}[state]
        label = Gtk.Label(label=f"◉  Foto\n{note}", xalign=0, css_classes=["lichat-bubble", "lichat-mine" if mine else "lichat-theirs"])
        button = Gtk.Button(child=label, css_classes=["lichat-attachment", "flat"])
        cid, mid = self.current, message.get("mid")
        words = message["anhang"].get("beschreibung", "")          # goes with the picture once it is opened

        def opened(data, error):
            self.show_notice(error)
            self.show_conversation()
            if data:
                self.show_picture(data, "Foto", words)     # in memory only; gone with the window
        account = self.account

        def clicked(*_):
            if state != "neu":
                return
            if not ONCE_ON_DESKTOP:
                self.show_notice("Dieses Foto kannst du nur einmal ansehen, und nur auf dem Handy. Hier könnte LiChat Bildschirmfotos nicht verhindern.")
                return
            self.worker.do(lambda: account.open_once(cid, mid), opened)
        button.connect("clicked", clicked)
        box.append(button)
        return box

    @staticmethod
    def pixelated(data):
        """A secret picture (f9e3f055): made coarse here, from the picture itself – 6 blocks on the short side, then frosted
        grey (Michelle c5efaa9: with 14 blocks stripes and colours still showed)."""
        import io
        from PIL import Image
        if not textur.fits(data, textur.SMALL):
            raise OSError("zu groß")
        with Image.open(io.BytesIO(data)) as image:
            image = image.convert("RGB")
            block = max(1, min(image.size) // 6)
            small = image.resize((max(1, image.width // block), max(1, image.height // block)), Image.BILINEAR)
            coarse = Image.blend(small.resize(image.size, Image.NEAREST), Image.new("RGB", image.size, (142, 142, 147)), 0.55)
            out = io.BytesIO()
            coarse.save(out, "PNG")
        return Gdk.Texture.new_from_bytes(GLib.Bytes.new(out.getvalue()))

    def attachment_bubble(self, info, mine, message=None):
        """A photo or video as its small picture, a voice message with ▶ and its length, a file with its name."""
        kind = info.get("art")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.END if mine else Gtk.Align.START, margin_top=2)
        if info.get("einmal") and message is not None:
            return self.once_bubble(message, mine, box)
        if kind == "sticker":
            return self.with_upload(self.sticker_bubble(info, mine, message, box), message)     # 32c97057: no bubble
        if info.get("rund") and message is not None:
            return self.round_bubble(message, mine, box)
        hidden = info.get("geheim") and info.get("id") not in self.revealed
        button = Gtk.Button(css_classes=["lichat-attachment", "flat"], tooltip_text="Zum Aufdecken antippen" if hidden else info.get("name"))
        if kind in ("bild", "video") and info.get("vorschau") and hidden:
            try:
                texture = self.pixelated(unb64(info["vorschau"]))
                picture = Gtk.Picture(paintable=texture, can_shrink=True, content_fit=Gtk.ContentFit.COVER)
                scale = min(240 / max(texture.get_width(), 1), 240 / max(texture.get_height(), 1))
                picture.set_size_request(int(texture.get_width() * scale), int(texture.get_height() * scale))
                frame = Gtk.Overlay(child=picture, css_classes=["lichat-photo"], overflow=Gtk.Overflow.HIDDEN)
                frame.add_overlay(Gtk.Label(label="Verdecktes Video" if kind == "video" else "Verdecktes Foto", css_classes=["lichat-play"], halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER))
                button.set_child(frame)
                button.update_property([Gtk.AccessibleProperty.LABEL], ["Verdecktes Video anzeigen" if kind == "video" else "Verdecktes Foto anzeigen"])          # in words only once it shows
                button.connect("clicked", lambda *_: self.reveal(info.get("id")))
                box.append(button)
                return box
            except (GLib.Error, OSError):
                pass
        if kind in ("bild", "video") and info.get("vorschau"):
            try:
                texture = self.full_images.get(info.get("id")) or textur.texture(unb64(info["vorschau"]))
                picture = Gtk.Picture(paintable=texture, can_shrink=True, content_fit=Gtk.ContentFit.COVER)
                if info.get("id") in self.gif_data and Gtk.Settings.get_default().get_property("gtk-enable-animations"):
                    self.animate_gif(picture, self.gif_data[info["id"]], info["id"])      # rebuilt bubble: run on
                elif (kind == "bild" and info.get("id") not in self.full_images and info.get("id") not in self.loading_images
                        and (info.get("groesse") or 0) <= 15 * 1024 * 1024):
                    self.loading_images.add(info.get("id"))
                    # The photo itself replaces the 320 px preview (Olaf ed0686a1: blurry) – loaded once, kept while LiChat runs.
                    account = self.account

                    def loaded(data, error, p=picture, key=info.get("id"), gif=info.get("mime") == "image/gif"):
                        if data and gif and Gtk.Settings.get_default().get_property("gtk-enable-animations"):
                            # A GIF runs in the bubble like in Messages (999f37be) – still when animations are off.
                            self.gif_data[key] = data
                            self.animate_gif(p, data, key)
                            return
                        if data:
                            try:
                                sharp = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
                            except GLib.Error:
                                return
                            self.full_images[key] = sharp
                            p.set_paintable(sharp)
                            self.show_conversation()     # every bubble of it sharp (the widget may have been rebuilt)
                    def fetch(i=info):
                        data = account.open_attachment(i)
                        return (data if textur.fits(data, textur.MOVING) else None) if i.get("mime") == "image/gif" else for_bubble(data)
                    Worker.wait(fetch, loaded)
                width, height = texture.get_width(), texture.get_height()
                scale = min(240 / max(width, 1), 240 / max(height, 1))
                picture.set_size_request(int(width * scale), int(height * scale))
                frame = Gtk.Overlay(child=picture, css_classes=["lichat-photo"], overflow=Gtk.Overflow.HIDDEN)
                if kind == "video":
                    frame.add_overlay(Gtk.Label(label="▶", css_classes=["lichat-play"], halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER))
                button.set_child(frame)
                self.say_picture(button, info)
            except GLib.Error:
                kind = "datei"
        if kind == "sprache":
            return self.with_upload(self.voice_bubble(info, mine, box, message), message)
        if button.get_child() is None:
            if kind == "sprache":
                seconds = int(round(info.get("dauer") or 0))
                text = f"▶  Sprachnachricht  {seconds // 60}:{seconds % 60:02d}"
            elif kind == "video":
                text = "▶  Video"
            else:
                text = f"📄  {info.get('name', 'Datei')}  ·  {self.size_text(info.get('groesse', 0))}"
            button.set_child(Gtk.Label(label=text, css_classes=["lichat-bubble", "lichat-mine" if mine else "lichat-theirs"]))
        button.connect("clicked", lambda *_: self.open_attachment(info))
        box.append(button)
        return self.with_upload(box, message)

    @staticmethod
    def say_picture(button, info):
        """What is on it, in the sender's words (cc5b47c2): read out, and shown under the pointer – nothing goes along unseen."""
        words = info.get("beschreibung")
        what = "Video" if info.get("art") == "video" else "Foto"
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"{what}: {words}" if words else f"{what} ohne Beschreibung" if what == "Foto" else what])
        if words:
            button.set_tooltip_text(words)

    def album_bubble(self, photos, mine):
        """Like Messages: 2 photos side by side, 3 as one large and two small, from 4 a stack to page through (5749ebd0)."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.END if mine else Gtk.Align.START, margin_top=2)

        def tile(m, width, height):
            info = m["anhang"]
            try:
                texture = self.full_images.get(info.get("id")) or textur.texture(unb64(info.get("vorschau", "")))
                picture = Gtk.Picture(paintable=texture, can_shrink=True, content_fit=Gtk.ContentFit.COVER)
            except (GLib.Error, ValueError):
                picture = Gtk.Label(label="Foto")
            button = Gtk.Button(child=in_size(picture, width, height), css_classes=["lichat-attachment", "flat"], tooltip_text=info.get("name"))
            self.say_picture(button, info)
            button.connect("clicked", lambda *_: self.open_attachment(info))
            return self.with_upload(self._boxed(button), m)

        frame = Gtk.Box(spacing=2, css_classes=["lichat-photo"], overflow=Gtk.Overflow.HIDDEN)
        if len(photos) == 2:
            for m in photos:
                frame.append(tile(m, 119, 150))
        elif len(photos) == 3:
            frame.append(tile(photos[0], 140, 240))
            right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            right.append(tile(photos[1], 98, 119))
            right.append(tile(photos[2], 98, 119))
            frame.append(right)
        else:
            carousel = Adw.Carousel(spacing=8, allow_scroll_wheel=True)
            for m in photos:
                carousel.append(tile(m, 240, 240))
            stack = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            stack.append(carousel)
            stack.append(Adw.CarouselIndicatorDots(carousel=carousel))
            stack.set_tooltip_text(f"Stapel mit {len(photos)} Fotos – wischen oder scrollen zum Blättern")
            frame.append(stack)
        box.append(frame)
        return box

    @staticmethod
    def _boxed(widget):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(widget)
        return box

    def animate_gif(self, picture, data, key):
        try:
            from gi.repository import GdkPixbuf
            loader = GdkPixbuf.PixbufLoader.new_with_type("gif")
            loader.write(data)
            loader.close()
            animation = loader.get_animation()
        except GLib.Error:
            return
        if animation.is_static_image():
            texture = Gdk.Texture.new_for_pixbuf(animation.get_static_image())
            self.full_images[key] = texture
            picture.set_paintable(texture)
            return
        frames = animation.get_iter(None)
        self.full_images[key] = Gdk.Texture.new_for_pixbuf(frames.get_pixbuf())

        def step():
            if picture.get_root() is None:
                return False                  # the bubble was rebuilt – its successor runs its own GIF
            frames.advance(None)
            picture.set_paintable(Gdk.Texture.new_for_pixbuf(frames.get_pixbuf()))
            GLib.timeout_add(max(20, frames.get_delay_time()), step)
            return False
        picture.set_paintable(self.full_images[key])
        GLib.timeout_add(max(20, frames.get_delay_time()), step)

    @staticmethod
    def size_text(size):
        return size_text(size)

    def private_folder(self):
        """Plain copies only for showing them: in the session's private folder in memory, gone with their message (drop_copies), at logout or the next start."""
        return klartext.private()

    def drop_copies(self):
        """6216a320: a message vanished, was deleted or called back – what was opened of it must not stay behind. Whatever changes messages comes by here."""
        if klartext.shown and self.account is not None:
            alive = {m["anhang"].get("id") for chat in list(self.account.chats.values()) if not chat.get("geloescht")
                     for m in list(chat["messages"]) if m.get("anhang") and not m.get("geloescht")}
            for key in klartext.only(alive):
                self.forget_sticker(key)

    def open_attachment(self, info):
        if info.get("art") == "bild" and self.view_photo(info):
            return              # c9aeff7c: here, not in another program
        account = self.account

        def job():
            size = max(0, info["groesse"]) if type(info.get("groesse")) is int else 0
            return account.fetch_shown(info, klartext.private(size) / klartext.name(info.get('name'), info['id']), self.upload_moved)

        def done(path, error):
            self.show_notice(error)
            if path is not None:
                klartext.shown[path] = info["id"]
                self.drop_copies()                    # it may have gone while this was fetched
                if not path.exists():
                    self.show_notice("Diese Nachricht ist nicht mehr da")
                    return
                self.last_opened = path
                oeffnen.file(path, self, self.show_notice)

        Worker.wait(job, done)        # a download on its own – it holds up neither texts nor uploads

    def open_calls(self):
        """„Rundruf“ (9794eef5): the conversation with everybody nearby. Nothing sounds, sends or listens before a way is chosen there."""
        cid = self.account.calls_open()
        self.fill_list()
        self.open_chat(cid)

    def attachment_menu(self, button):
        """f0-01/30a02f81, like Messages: round coloured symbols with their names – Fotos, Audio, Dateien."""
        if self.current is None and not self.composing:
            return
        entries = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        popover = Gtk.Popover(child=entries, position=Gtk.PositionType.TOP, css_classes=["lichat-plus-menu"])
        hang(popover, button)

        def entry(label, icon, colour, action, about=None):
            row = Gtk.Button(css_classes=["flat", "lichat-plus-entry"])
            line = Gtk.Box(spacing=12)
            line.append(Gtk.Image(icon_name=icon, pixel_size=18, css_classes=["lichat-plus-icon", f"lichat-plus-{colour}"]))
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            words.append(Gtk.Label(label=label, xalign=0))
            if about:
                words.append(Gtk.Label(label=about, xalign=0, css_classes=["lichat-plus-about"]))
            line.append(words)
            row.set_child(line)
            row.update_property([Gtk.AccessibleProperty.LABEL], [f"{label}, {about}" if about else label])
            row.connect("clicked", lambda *_: (popover.popdown(), action()))
            entries.append(row)
            return row

        def heading(text):
            entries.append(Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=30, margin_top=8, margin_start=6, css_classes=["lichat-plus-about"],
                                     accessible_role=Gtk.AccessibleRole.HEADING))
        if self.current == CALLS and not self.composing:
            entry("Zuhören und rufen", rundruf_view.SIGN, "teal", self.listen_to_all, "Töne, Morsen und Bluetooth zugleich")
            entry("Morsen mit Licht", MORSE_SIGN, "orange", lambda: self.talk_by_sound(way="morse"), "Für alle sichtbar")
            self.plus_menu = popover
            popover.popup()
            return popover
        if not self.composing and is_masto(self.current):
            entry("Kamera", "camera-photo-symbolic", "gray", self.make_photo)
            entry("Fotos", "image-x-generic-symbolic", "blue", lambda: self.choose_attachment(photos=True))
            self.plus_menu = popover
            popover.popup()
            return popover
        if not self.composing:
            entry("Kamera", "camera-photo-symbolic", "gray", self.make_photo)          # f082
        entry("Fotos", "image-x-generic-symbolic", "blue", lambda: self.choose_attachment(photos=True))
        entry("Sticker", "emoji-people-symbolic", "green", lambda: self.sticker_drawer(button))     # 32c97057
        if not self.composing:
            entry("Audio", "audio-input-microphone-symbolic", "orange", self.record)
        entry("Dateien", "x-office-document-symbolic", "indigo", self.choose_attachment)
        if not self.composing:
            entry("Videonachricht", "camera-video-symbolic", "teal", self.make_round)          # f097
        if not self.composing and not self.in_notes and getattr(self, "sound_bar", None) is None:            # the ways without a network carry only text
            entry("Umfrage", POLL_SIGN, "orange", self.make_poll)          # f076
        two = not self.composing and self.account.sound_possible(self.current, "funk")          # the other ways only link two
        sound = not self.composing and self.account.sound_possible(self.current)
        crowd = not sound and not self.composing and self.account.sound_too_many(self.current)
        if two or sound or crowd:
            heading(WAYS_HERE)
        if two:
            entry("Per Bluetooth", "bluetooth-active-symbolic", "blue", lambda: self.talk_by_sound(True), "Schnell, verschlüsselt")          # 9dc45951
        if sound:
            entry("Per Ton", "lichat-akustik-symbolic", "teal", self.talk_by_sound, "Mit Tönen, verschlüsselt")        # f0e9923d
        elif crowd:
            entry("Per Ton", "lichat-akustik-symbolic", "teal", lambda: None, f"Geht bis {self.account.SOUND_PEOPLE} Personen").set_sensitive(False)
        if two:
            entry("Per Licht", LIGHT_SIGN, "orange", lambda: self.talk_by_sound(way="licht"), "Mit Lichtblitzen, verschlüsselt")
        if two and self.settings["funkgeraet"]:
            entry("Per Funkgerät", MESH_SIGN, "green", lambda: self.talk_by_sound(way="mesh"), "Kilometerweit, verschlüsselt")
        if not self.composing and not self.in_notes and self.account.sound_on:
            heading(WAYS_ALL)
            entry("Morsen mit Licht", MORSE_SIGN, "orange", lambda: self.talk_by_sound(way="morse"), "Für alle sichtbar")
            entry("Morsen mit Ton", MORSE_SIGN, "teal", lambda: self.talk_by_sound(way="morseton"), "Für alle hörbar")
        self.plus_menu = popover          # for the GUI test
        popover.popup()
        return popover

    def talk_by_sound(self, radio=False, way=None, said=False):
        """„Akustikkoppler“ (f0e9923d): this conversation sounds instead of using the network (Olaf 26.12.: transcript and input
        stay as they are, sending plays it). A bar says so all the time. Microphone and tones run only until leave_sound().
        [radio]: by Bluetooth instead (9dc45951); [way] „licht“: this screen and the camera; „morse“: the same, but real Morse that everybody can read;
        „morseton“: that as a tone; „mesh“: by a Meshtastic radio. A call to everybody: rundruf_view.py. [said]: what others see of it (930e680d)."""
        from . import bluetooth, funk, licht, mesh
        far = way == "mesh"
        if (radio or far) and not said:
            return (self.before_radio if far else self.before_bluetooth)(lambda: self.talk_by_sound(radio, way, True))
        light, tone, morse = way == "licht", way == "morseton", way in ("morse", "morseton")
        camera = light or way == "morse"
        sign, name = (MESH_SIGN, "Per Funkgerät (Versuch)") if far else (LIGHT_SIGN, "Per Licht") if light else (MORSE_SIGN, "Morsen mit Ton" if tone else "Morsen mit Licht") if morse else ("bluetooth-active-symbolic", "Per Bluetooth") if radio else ("lichat-akustik-symbolic", "Per Ton")
        tall = camera or tone or far
        from .koppler import Talk
        if self.phone_holds_mic():
            return
        self.leave_sound()
        self.sound_way, self.sound_open_now, self.sound_met = None if radio or far else HINT_WAYS[way], False, False
        account, cid = self.account, self.current
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=16, margin_end=16, margin_top=4, margin_bottom=6, css_classes=["lichat-sound-bar"])
        head = Gtk.Box(spacing=10)
        picture = Gtk.Picture(width_request=128, height_request=96, can_shrink=True, visible=camera, valign=Gtk.Align.START, css_classes=["lichat-eye"])
        picture.update_property([Gtk.AccessibleProperty.LABEL], ["Bild der Kamera"])
        if camera:
            head.append(picture)          # small, beside the words: the transcript stays readable
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if tall else Gtk.Orientation.HORIZONTAL, spacing=2 if tall else 10, hexpand=True)
        title = Gtk.Box(spacing=10)
        title.append(Gtk.Image(icon_name=sign, pixel_size=22, css_classes=["lichat-sound-sign"]))
        title.append(Gtk.Label(label=name, css_classes=["lichat-name", "lichat-sound-sign"]))
        words.append(title)
        note = Gtk.Label(wrap=True, xalign=0, hexpand=True, accessible_role=Gtk.AccessibleRole.STATUS)
        done = Gtk.Button(label="Fertig", css_classes=["flat"], valign=Gtk.Align.START)
        done.connect("clicked", lambda *_: self.listen_to_all() if cid == CALLS else self.leave_sound())          # from there it goes back to listening
        words.append(note)
        head.append(words)
        head.append(done)
        box.append(head)
        explain = Gtk.Label(label=f"Schaltet das Funkgerät auch im Gespräch auf dem Gerät von {account.title(cid)} ein. Lesen könnt es nur ihr beide. Fremde "
                            "Funkgeräte leiten es weiter und sehen dabei die Nummer deines Funkgeräts." if far
                            else "Unverschlüsselt: Alle in Hörweite können mitlesen, und niemand kann sicher sagen, wer morst." if tone
                            else "Unverschlüsselt: Jeder, der das Licht sieht, kann mitlesen, und niemand kann sicher sagen, wer blinkt. " + licht.FLASHES if morse
                            else f"Schaltet das Senden per Licht auch auf dem Gerät von {account.title(cid)} ein. Dein Bildschirm blinkt, alle sehen es, lesen könnt es nur "
                            "ihr beide." if light else f"Schaltet Bluetooth auch im Gespräch auf dem Handy von {account.title(cid)} ein. Ihr müsst nichts koppeln, und lesen könnt es nur "
                            "ihr beide. Zwei Rechner finden sich so nicht." if radio else "Schaltet das Senden per Ton auch auf den anderen Geräten in dieser Gruppe ein. "
                            "Alle in Hörweite hören die Töne, lesen kann sie nur diese Gruppe. Die Geräte bestätigen nacheinander." if len(account.members(cid)) > 2
                            else f"Schaltet das Senden per Ton auch auf dem Gerät von {account.title(cid)} ein. Alle in Hörweite hören die Töne, "
                            "lesen könnt sie nur ihr beide.", wrap=True, xalign=0, css_classes=["lichat-subtitle"])
        box.append(self.hint_line())
        box.append(explain)
        level = Gtk.LevelBar(max_value=1.0, css_classes=["lichat-level"], visible=not radio and not camera and not far)
        for offset in (Gtk.LEVEL_BAR_OFFSET_LOW, Gtk.LEVEL_BAR_OFFSET_HIGH, Gtk.LEVEL_BAR_OFFSET_FULL):
            level.remove_offset_value(offset)
        box.append(level)
        length = Gtk.Label(wrap=True, xalign=0, visible=False, css_classes=["lichat-subtitle"])
        (words if morse else box).append(length)

        def show(what, busy):
            note.set_label(what)
            self.sound_send.set_sensitive(not busy)

        def hears(loud):
            level.set_value(loud ** 0.5)
            if not talk.sending:                    # while it sounds itself nobody listens
                self.ear_open(talk)

        def sees(shown):
            picture.set_paintable(shown)
            if shown is not None:
                self.ear_open(talk)

        def news(came):
            self.sound_met = self.sound_met or bool(came)          # heard once: nobody needs to be told any more
            if self.sound_talk is talk and self.sound_bar is box:
                explain.set_visible(morse)          # something went through; that everybody reads it stays there
            self.fill_list()
            if self.current == cid:
                self.show_conversation()

        def over(reason):
            self.sound_open_now = False
            self.end_hint()
            note.set_label(reason or "")
            self.offer(reason)
            level.set_value(0)
            picture.set_visible(False)
            self.sound_send.set_sensitive(False)
            again.set_visible(True)
        def job(what):
            Worker.wait(what, lambda *_: news([]))
        stop = Gtk.Button(label="Morsen abbrechen", halign=Gtk.Align.START, visible=False, css_classes=["flat", "lichat-destructive"])
        stop.connect("clicked", lambda *_: talk.abort())
        box.append(stop)
        if tone:
            eye, tell = self.morse_ear(hears), note.set_label

            def blinking(on):
                stop.set_visible(on)
                self.sound_send.set_sensitive(not on)
        elif camera:
            def blinking(on):
                picture.set_visible(not on)
                self.sound_send.set_sensitive(not on)
            lamp = Lamp(self, lambda: (light and carrier.abort(), talk.abort()))

            def tell(what):
                note.set_label(what)
                lamp.say(what)
            eye = self.eye(sees, lamp.shine)
        if light:
            carrier = licht.Licht(eye, tell, blinking)
        if far:
            carrier = mesh.Mesh(self.settings["funkgeraet"], note.set_label)
        talk = licht.Morsen(account, cid, eye, tell, lambda: news([]), blinking, over) if morse else funk.Talk(account, cid, show, news, over, job, carrier) if light or far else funk.Talk(account, cid, show, news, over, job, bluetooth.Bluetooth()) if radio \
            else Talk(account, cid, show, news, over, job, hears)

        def listen_again(*_):
            try:
                again.set_visible(False)
                picture.set_visible(camera)
                self.sound_send.set_sensitive(True)
                talk.open()
            except LiChatError as error:
                note.set_label(str(error))
        again = Gtk.Button(label="Noch einmal" if camera or far else "Noch einmal suchen" if radio else "Wieder zuhören", halign=Gtk.Align.START, visible=False)
        again.connect("clicked", listen_again)
        box.append(again)
        try:
            talk.open()
        except LiChatError as error:
            self.show_notice(str(error))
            return
        self.end_reply()
        self.sound_by_light = light
        self.morse_length = length if morse else None
        self.sound_talk, self.sound_note, self.sound_again, self.sound_bar = talk, note, again, box
        self.pane.insert_child_after(box, self.reply_line)
        self.sound_look(True, radio, light, morse, far)
        self.show_morse_length()
        self.input.grab_focus()

    def sound_look(self, on, radio=False, light=False, morse=False, far=False, call=False):
        """The input while a conversation sounds: a loudspeaker to send with, no attachment and no recording."""
        self.sound_send.set_visible(on)
        self.sound_send.set_icon_name(rundruf_view.SIGN if call else MESH_SIGN if far else LIGHT_SIGN if light else MORSE_SIGN if morse else "bluetooth-active-symbolic" if radio else "lichat-akustik-symbolic")
        self.sound_send.update_property([Gtk.AccessibleProperty.LABEL], ["Rundruf an alle senden" if call else "Per Funkgerät senden" if far else "Per Licht senden" if light else "Morsen" if morse else "Per Bluetooth senden" if radio else "Als Ton senden"])
        self.input.placeholder.set_label("LiChat" if not on else "Rundruf an alle, unverschlüsselt" if call else "Nachricht per Funkgerät" if far else "Nachricht per Licht" if light else "Text zum Morsen, unverschlüsselt" if morse else "Nachricht per Bluetooth" if radio else "Nachricht als Ton")
        self.attach_button.set_visible(not on)
        self.offer_sound()
        self.show_hint()
        self.show_call_offer()
        self.show_mic()

    def show_morse_length(self, *_):
        """How long it will blink, before anything does."""
        from .licht import words
        talk = getattr(self, "sound_talk", None)
        label = getattr(self, "morse_length", None)
        if label is None or getattr(self, "sound_bar", None) is None:
            return
        text = self.input.get_text().strip()
        if hasattr(talk, "problem"):          # rundruf.Ruf
            self.show_call_length()
            return
        seconds = talk.seconds(text) if text else 0
        label.set_label(f"Zu lang: {len(text)} von höchstens {talk.CHARS} Zeichen." if len(text) > talk.CHARS else f"Morst etwa {words(seconds)}." if seconds
                        else "Daran gibt es nichts zu morsen.")
        label.set_visible(bool(text))

    def send_by_sound(self):
        talk, text = self.sound_talk, self.input.get_text().strip()
        if not text or talk.core is None or self.hint_going and not self.hint_going["started"]:
            return
        if hasattr(talk, "problem"):
            self.call_out()
            return
        if self.morse_length is not None:
            if len(text) <= talk.CHARS and not talk.sending and talk.seconds(text):
                self.tell_first(talk.seconds(text), self.sound_away)
            return
        if len(text) > self.account.SOUND_CHARS:
            self.sound_note.set_label(f"Zu lang: {len(text)} von höchstens {self.account.SOUND_CHARS} Zeichen.")
            return
        if not self.sound_by_light:
            self.tell_first(3 + len(text.encode()) / 12, self.sound_away)
            return
        from . import licht
        if len(text) > licht.CHARS or len(text.encode()) > 100:
            self.sound_note.set_label(f"Zu lang für Licht: {len(text)} von höchstens {licht.CHARS} Zeichen.")
            return
        ask = Adw.AlertDialog(heading="Bildschirm blinken lassen?", body=f"Blinkt etwa {licht.words(licht.seconds(text))}, die Bestätigung danach noch einmal "
                              f"{licht.ANSWER_S}. Kommt keine, blinkt es ein zweites Mal. {licht.FLASHES}")
        ask.add_response("nein", "Doch nicht")
        ask.add_response("ja", "Blinken")
        ask.set_response_appearance("ja", Adw.ResponseAppearance.SUGGESTED)
        ask.set_close_response("nein")
        ask.connect("response", lambda _d, answer: self.tell_first(licht.seconds(text), self.sound_away) if answer == "ja" and self.sound_talk is talk and talk.core is not None else None)
        self.light_ask = ask          # for the GUI test
        ask.present(self)

    def sound_away(self):
        """What stands in the input now goes out – after a wait it may have been changed."""
        talk, text = self.sound_talk, self.input.get_text().strip()
        if not text or talk.core is None:
            return
        if self.morse_length is not None and (len(text) > talk.CHARS or not talk.seconds(text)):          # the bar says so already
            return
        try:
            if self.sound_by_light:
                from . import licht
                if len(text) > licht.CHARS or len(text.encode()) > 100:
                    raise LiChatError(f"Zu lang für Licht: {len(text)} von höchstens {licht.CHARS} Zeichen.")
            talk.send(text)
            self.input.set_text("")
        except LiChatError as error:
            self.sound_note.set_label(str(error))

    def morse_ear(self, level):
        from . import ton
        return ton.MorseTon(level)

    def eye(self, show, surface):
        from . import licht
        return licht.Rechner(show, surface)

    def leave_sound(self):
        """„Fertig“, another conversation, an answer, the window closed: quiet at once, microphone shut."""
        box, self.sound_bar = getattr(self, "sound_bar", None), None
        if box is None:
            return
        self.end_hint()
        self.sound_talk.close()
        self.pane.remove(box)
        self.sound_look(False)

    def choose_attachment(self, photos=False):
        if self.current is None and not self.composing:
            return
        names = self.typed_people() if self.composing else None
        if self.composing and (self.fedi_here() or not names):
            self.begin_with(None)               # says what is missing, before anything is chosen
            return
        dialog = Gtk.FileDialog(title="Fotos wählen" if is_masto(self.current) else "Fotos und Videos wählen" if photos else "Dateien wählen")
        if photos:
            only = Gtk.FileFilter(name="Fotos" if is_masto(self.current) else "Fotos und Videos")
            only.add_mime_type("image/*")
            if not is_masto(self.current):
                only.add_mime_type("video/*")
            filters = Gio.ListStore.new(Gtk.FileFilter)
            filters.append(only)
            dialog.set_filters(filters)
        dialog.open_multiple(self, None, lambda d, r, cid=None if self.composing else self.current: self.on_attachment_chosen(d, r, cid, not photos, names))       # several at once (5749ebd0)

    def on_attachment_chosen(self, dialog, result, cid, as_file=False, names=None):
        """[cid]: the conversation the chooser was opened in – another one may be open by now, and files leave at once. [names]: or for whom, when it is yet to begin."""
        try:
            files = dialog.open_multiple_finish(result)
        except GLib.Error:
            return
        paths = [Path(files.get_item(i).get_path()) for i in range(files.get_n_items())]
        if cid is None and names:
            self.begin_with(lambda new: self.attach(paths, new, as_file), names)
        else:
            self.attach(paths, cid, as_file)

    def attach(self, paths, cid, as_file):
        if cid not in self.account.chats:
            self.show_notice("Erst das Gespräch beginnen, dann den Anhang schicken.")
            return
        if is_masto(cid):
            self.masto_files(paths, cid)
            return
        self.stage_paths(paths, as_file, cid)

    def send_attachment(self, path, cid=None):
        """Whatever it is, it waits in the input first (photo_view.py, b29a8fec)."""
        self.stage_paths([path], cid=cid)

    def show_media(self, cid):
        """Fotos, Links, Dokumente, Sprachnachrichten of this chat, sent and received (43358d35) – one-time pictures never,
        secret ones only pixelated."""
        media = self.account.media(cid)
        window = Adw.Window(title="Medien", transient_for=self, modal=True, default_width=640, default_height=560)
        stack = Adw.ViewStack()
        photos = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=3, max_children_per_line=4,
                             homogeneous=True, column_spacing=2, row_spacing=2, valign=Gtk.Align.START)
        for message in media["fotos"]:
            info = message["anhang"]
            try:
                data = unb64(info.get("vorschau", ""))
                texture = self.pixelated(data) if info.get("geheim") else textur.texture(data)
            except (GLib.Error, OSError, ValueError):
                continue
            picture = Gtk.Picture(paintable=texture, content_fit=Gtk.ContentFit.COVER, can_shrink=True)
            picture.set_size_request(110, 110)
            tile = Gtk.Button(child=picture, css_classes=["flat"], tooltip_text="Verdeckt" if info.get("geheim") else info.get("name"))
            if info.get("geheim"):
                tile.update_property([Gtk.AccessibleProperty.LABEL], ["Verdecktes Video" if info.get("art") == "video" else "Verdecktes Foto"])
            else:
                self.say_picture(tile, info)
            tile.connect("clicked", lambda *_, i=info: self.open_attachment(i))
            photos.append(tile)

        def page(widget, name, title, icon, empty):
            if isinstance(widget, Gtk.FlowBox) and widget.get_first_child() is None or isinstance(widget, Gtk.ListBox) and widget.get_row_at_index(0) is None:
                widget = Adw.StatusPage(title=empty, icon_name=icon)
            stack.add_titled_with_icon(Gtk.ScrolledWindow(child=widget, vexpand=True), name, title, icon)

        def rows(items, line, action):
            box = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE, margin_start=12, margin_end=12, margin_top=12, valign=Gtk.Align.START)
            for item in items:
                title, sub = line(item)
                row = Adw.ActionRow(title=GLib.markup_escape_text(title), subtitle=sub, activatable=True)
                row.connect("activated", lambda *_, i=item: action(i))
                box.append(row)
            return box
        when = lambda m: time.strftime("%d.%m.%Y", time.localtime(m.get("at", 0)))
        who = lambda m: "Du" if m.get("from") == self.account.username else self.account.display(m.get("from", ""))
        page(photos, "fotos", "Fotos", "image-x-generic-symbolic", "Keine Fotos")
        page(rows(media["links"], lambda l: (l["url"], f"{who(l['message'])} · {when(l['message'])}"),
                  lambda l: oeffnen.link(l["url"], self, self.show_notice)), "links", "Links", "web-browser-symbolic", "Keine Links")
        page(rows(media["dokumente"], lambda m: (m["anhang"].get("name", "Datei"), f"{self.size_text(m['anhang'].get('groesse', 0))} · {who(m)} · {when(m)}"),
                  lambda m: self.open_attachment(m["anhang"])), "dokumente", "Dokumente", "x-office-document-symbolic", "Keine Dokumente")
        page(rows(media["sprache"], lambda m: (f"Sprachnachricht · {int(round(m['anhang'].get('dauer') or 0)) // 60}:{int(round(m['anhang'].get('dauer') or 0)) % 60:02d}", f"{who(m)} · {when(m)}"),
                  lambda m: self.open_attachment(m["anhang"])), "sprache", "Sprache", "audio-x-generic-symbolic", "Keine Sprachnachrichten")
        header = Adw.HeaderBar(title_widget=Adw.ViewSwitcher(stack=stack, policy=Adw.ViewSwitcherPolicy.WIDE))
        view = Adw.ToolbarView(content=stack)
        view.add_top_bar(header)
        window.set_content(view)
        window.present()
        return window

    def group_job(self, job):
        """Adding, renaming, leaving: in the worker, then everything drawn again."""
        account = self.account

        def done(_r, error):
            self.show_notice(error)
            self.fill_list()
            self.show_conversation()

        self.worker.do(lambda: job(account), done)

    def ask_out(self, heading, body, yes, job, extra=None):
        """ccc6a90d: nobody comes back into a group alone, so one tap is not enough."""
        ask = self.out_dialog = Adw.AlertDialog(heading=heading, body=body)
        ask.add_response("nein", "Abbrechen")
        ask.add_response("ja", yes)
        if extra is not None:
            ask.set_extra_child(extra)
        ask.set_response_appearance("ja", Adw.ResponseAppearance.DESTRUCTIVE)
        ask.set_close_response("nein")
        ask.set_default_response("nein")
        ask.connect("response", lambda _d, answer: answer == "ja" and job())
        ask.present(self)

    def ask_remove(self, cid, name):
        who = self.account.display(name)
        self.ask_out(f"{who} entfernen?", f"{who} bekommt keine neuen Nachrichten mehr aus „{self.account.title(cid)}“ und wird darüber informiert. "
                     "Du kannst die Person später wieder hinzufügen.", "Entfernen", lambda: self.remove_member(cid, name))

    def ask_leave(self, cid):
        extra, heir = self.heir_choice(cid) or (None, lambda: None)          # the only administrator: to whom it goes

        def leave():
            who = heir()
            self.group_job(lambda a: a.leave(cid, who))
        self.ask_out("Gespräch verlassen?", f"Du bekommst keine neuen Nachrichten mehr aus „{self.account.title(cid)}“. Der Verlauf bleibt hier. "
                     "Zurück kommst du nur, wenn dich jemand wieder hinzufügt.", "Verlassen", leave, extra)

    def remove_member(self, cid, name):
        account = self.account

        def done(_result, error):
            self.show_notice(error)
            self.fill_list()
            self.show_conversation()

        self.worker.do(lambda: account.remove(cid, [name]), done)

    def turn_setting(self, action, value, turn, now, then=lambda: None):
        """[turn](on) beside the window. The switch moves at once; does it not work, that is said and it shows [now](), what really counts (e1a70e45)."""
        action.set_state(value)

        def done(_r, error):
            if error:
                self.show_notice(error)
                action.set_state(GLib.Variant.new_boolean(now()))
            then()
        self.worker.do(lambda: turn(value.get_boolean()), done)

    def on_receipts(self, action, value):
        account = self.account
        self.turn_setting(action, value, account.set_read_receipts, lambda: account.read_receipts, self.show_conversation)

    def on_typing_setting(self, action, value):
        account = self.account
        self.turn_setting(action, value, account.set_typing_indicator, lambda: account.typing_indicator, self.show_conversation)

    def on_hint_setting(self, action, value):
        """d013c546: on by default, mutual – off means none goes out and none is shown."""
        account = self.account
        self.turn_setting(action, value, account.set_coupling_hints, lambda: account.coupling_hints, self.show_hint)

    def on_requests_setting(self, action, value):
        account = self.account
        self.turn_setting(action, value, account.set_requests_wanted, lambda: account.requests_wanted)

    def on_sound_setting(self, action, value):
        account = self.account
        self.turn_setting(action, value, account.set_sound_on, lambda: account.sound_on, self.offer_sound)

    def edit_name(self):
        """Vorname and Nachname as they should be shown – sent end-to-end into every conversation."""
        mine = self.account.profiles.get("name") or {}
        dialog = Adw.AlertDialog(heading="Dein Name", body=f"So sehen dich deine Gesprächspartner. Dein Benutzername bleibt „{self.account.full_name(self.account.username)}“.")
        fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        first = Gtk.Entry(text=mine.get("vorname", ""), placeholder_text="Vorname", input_hints=Gtk.InputHints.UPPERCASE_WORDS)
        last = Gtk.Entry(text=mine.get("nachname", ""), placeholder_text="Nachname", input_hints=Gtk.InputHints.UPPERCASE_WORDS)
        fields.append(first)
        fields.append(last)
        dialog.set_extra_child(fields)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("sichern", "Sichern")
        dialog.set_response_appearance("sichern", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("sichern")
        account = self.account

        def chosen(_d, response):
            if response == "sichern":
                self.worker.do(lambda: account.set_name(first.get_text(), last.get_text()), lambda *_: self.fill_list())
        dialog.connect("response", chosen)
        dialog.present(self)
        self.name_dialog = dialog

    def choose_picture(self, cid=None, person=None, then=None):
        """[then](picture, crop): only chosen, the caller goes on with it."""
        self.picture_then = then
        self.picture_for = cid      # None: my profile picture; a chat: that group's picture
        self.contact_picture_for = person      # a person: my own picture of them, only for me
        dialog = Gtk.FileDialog(title="Kontaktbild wählen" if person else "Gruppenbild wählen" if cid or then else "Profilbild wählen")
        images = Gtk.FileFilter(name="Bilder")
        images.add_mime_type("image/*")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(images)
        dialog.set_filters(filters)
        dialog.open(self, None, self.on_picture_chosen)

    def on_picture_chosen(self, dialog, result):
        try:
            file = dialog.open_finish(result)
        except GLib.Error:
            return   # cancelled
        then, person, cid = self.picture_then, self.contact_picture_for, self.picture_for

        def cut(data, crop):
            if then:
                then(io.BytesIO(data), crop)
            elif person:
                self.group_job(lambda a: a.set_contact_picture(person, data, crop))
            elif cid:
                self.group_job(lambda a: a.set_group_picture(cid, io.BytesIO(data), crop))
            else:
                self.set_picture(io.BytesIO(data), crop)
        self.cut_picture(file.get_path(), cut)

    def show_picture(self, data, title, words=""):
        """A picture big and whole in its own window (Esc or a click closes it)."""
        window = Gtk.Window(title=title, transient_for=self, modal=True, default_width=560, default_height=560)
        picture = Gtk.Picture.new_for_paintable(textur.texture(data, textur.WHOLE))
        picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        window.set_child(picture)
        picture.update_property([Gtk.AccessibleProperty.LABEL], [f"{title}: {words}" if words else title])
        picture.set_tooltip_text(words or None)
        click = Gtk.GestureClick()
        click.connect("released", lambda *_: window.close())
        picture.add_controller(click)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, key, *_: key == Gdk.KEY_Escape and (window.close() or True))
        window.add_controller(keys)
        window.present()
        return window

    def set_picture(self, path, crop=Crop()):
        """Made small and without EXIF, then sent end-to-end into every conversation (account.set_picture)."""
        account = self.account

        def done(_result, error):
            self.show_notice(error)
            self.fill_list()

        self.worker.do(lambda: account.set_picture(path, crop), done)

    @property
    def in_the_middle(self):
        """Something a restart would break off: sending, recording, tones, an open dialog, signing in."""
        return self.busy_with_something() or self.get_visible_dialog() is not None

    def busy_with_something(self):
        talk = getattr(self, "sound_talk", None)
        return bool(self.account is None or self.worker.busy or self.uploader.busy or self.keeper.busy or self.packer.busy or self.phone_busy or self.recorder_running() or getattr(self, "recorded", None)
                    or (talk is not None and talk.core is not None) or self.composing
                    or getattr(self, "markup", None) is not None or getattr(self, "viewer", None) is not None)

    def quit_all(self):
        self.phone_end()
        self.stop()
        self.get_application().quit()


class App(Adw.Application):
    def __init__(self, account=None, folder=None, key_store=None, background=False, separate=False):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.options = (account, folder, key_store, separate)
        self.background = background
        self.again = False
        self.window = None
        for name, what in (("oeffnen", "open_chat"), ("antworten", "answer_from_note"), ("gelesen", "read_from_note")):          # from a notification
            action = Gio.SimpleAction.new(name, GLib.VariantType.new("s"))
            action.connect("activate", lambda _a, cid, what=what: self.window and self.window.account and getattr(self.window, what)(cid.get_string()))
            self.add_action(action)
        for what in ("zeigen", "annehmen", "ablehnen"):               # from „Sprachanruf“
            action = Gio.SimpleAction.new(f"anruf-{what}", None)
            action.connect("activate", lambda *_, what=what: self.window and self.window.account and self.window.phone_from_note(what))
            self.add_action(action)
        action = Gio.SimpleAction.new("update", None)            # the tap on „LiChat 1.0.x ist bereit“
        action.connect("activate", lambda *_: self.window and self.window.update_from_note())
        self.add_action(action)

    def do_open(self, files, _count, _hint):
        """A lichat:// link, out of a web page (install.sh)."""
        self.background = False
        self.do_activate()
        links = [f.get_uri() for f in files if f.get_uri().startswith("lichat://")]
        if links and not self.again:
            GLib.idle_add(lambda: self.window.link_from_outside(links[0]) and False)

    def do_activate(self):
        if self.window is None:
            load_css()
            self.window = Window(self, *self.options)
            self.hold()     # stays alive with the window hidden (background); „LiChat beenden“ releases it
            GLib.idle_add(lambda: (update.well(), self.window.account and self.window.update_done()) and False)
            if self.background and self.window.account is not None:
                self.background = False
                return
        elif not self.window.get_visible() and newer_here() and not self.window.in_the_middle:
            # Opened again after an update: the process in the background is still the old LiChat (Olaf 26.12.). main() starts
            # the new one as soon as this one has let go of everything.
            self.again = True
            self.window.quit_all()
            return
        self.window.present()


def main(argv=None):
    from . import keys
    argv = list(argv or sys.argv)
    background = "--hintergrund" in argv
    argv = [a for a in argv if a != "--hintergrund"]
    folder = os.environ.get("LICHAT_ORDNER")
    if folder:
        # Michelle: an own LiChat beside Olaf's – no keyring, no shared app id, no autostart entry.
        app = App(folder=Path(folder), key_store=None, background=background, separate=True)
        import hashlib
        app.set_application_id(APP_ID + ".Ordner" + hashlib.sha256(str(Path(folder).resolve()).encode()).hexdigest()[:8])
        code = app.run(argv)
        if app.get_is_remote():
            update.well()            # only woke the one that runs
        if app.again:
            start_again(argv)
        return code
    tidy_autostart()
    tell_desktop_links()
    app = App(key_store=keys, background=background)
    code = app.run(argv)
    if app.get_is_remote():
        update.well()
    if app.again:
        start_again(argv)
    return code


def start_again(argv):
    os.execv(sys.executable, [sys.executable, str(update.base() / "main.py"), *(a for a in argv[1:] if not a.startswith("lichat://"))])
