"""Stickers on Ubuntu (card 32c97057) – the window's part: shown without a bubble in the transcript, the drawer at ⊕ with
„Zuletzt“, „Meine“ and each pack, own stickers from a photo, importing packs (files, a Signal link after asking), taking a
received sticker over, the keeping time, and sticker files dragged or pasted into the input. The core is sticker.py.

Moving stickers (animated WebP, APNG, GIF) run here frame by frame from Pillow as Gdk.MemoryTextures, a WebM through
player.py (without sound, in a loop); with GNOME's animations off only the first frame. TGS (Lottie) cannot be drawn on
Ubuntu – a calm stand-in says so. Network only for a Signal pack, and only after a question that names the server."""

import gzip
import io
import re
import subprocess
import sys
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango

from .player import Player
from . import fehlertext, hinweise, klartext, sticker as core, tgs_zeichnen
from .fedi_view import NOT_HERE as FEDI_NOT
from .konten import is_masto

SIZE = 160              # in the transcript (about 160 pt on the iPhone)
PNG = b"\x89PNG\r\n\x1a\n"
THUMB = 64              # in the drawer
PIXELS_MAX = 4096 * 4096   # what a sticker may unpack to; one is at most 512 px, others' programs may make larger ones
FRAMES_MAX = 120        # a long animation is cut there (memory: 320 × 320 × 4 bytes a frame)
CACHE_MAX = 40          # stickers kept ready while LiChat runs
PHOTO_MAX = 1024        # a photo is made this small before „Freistellen“ (the result is 512 anyway)
BACKGROUNDS = (("karo", "Karo"), ("hell", "Hell"), ("dunkel", "Dunkel"))      # behind the preview, to see transparency
KARO_HINT = "Das Karomuster gehört zum Bild. Mit „Ohne Karomuster“ verschwindet es, das ist schon gewählt."
TELEGRAM = re.compile(r"(?:t\.me|telegram\.me|telegram\.dog)/addstickers/", re.IGNORECASE)
KEEP_LABELS = (("tag", "1 Tag"), ("woche", "1 Woche"), ("monat", "1 Monat"), ("immer", "Immer"))
SHAPES = (("quadrat", "Quadratisch"), ("kreis", "Rund"), ("freistellen", "Freigestellt"), ("karo", "Ohne Karomuster"))
FOLDER_FILES = 400      # at most this many files are read from a chosen folder
IMPORT_PATTERNS = ("*.wastickers", "*.zip", "*.rar", "*.7z", "*.tar.gz", "*.tgz", "*.tar", "*.webp", "*.png", "*.jpg",
                   "*.jpeg", "*.tgs", "*.webm", "*.gif")
SIGNAL_QUESTION = hinweise.say("signal") + " Danach bleibt alles auf diesem Gerät."


# ---------------------------------------------------------------------------------------------- without a display

tgs_missing = False        # no rlottie here: not asked again until LiChat starts anew


def covers(image, number=0):
    """How much of this frame is not see-through, 0 to 1."""
    image.seek(number)
    return 1 - image.convert("RGBA").getchannel("A").histogram()[0] / (image.width * image.height)


def frames(data, box=SIZE * 2, still=False, limit=FRAMES_MAX):
    """[(RGBA bytes, width, height, milliseconds)] – every frame of a WebP/APNG/GIF (Pillow puts them together), or only
    the first. Made at twice the size for sharp HiDPI screens."""
    from PIL import Image
    image = Image.open(io.BytesIO(data))
    if image.width * image.height > PIXELS_MAX:
        raise fehlertext.Told("Bild zu groß")
    there = getattr(image, "n_frames", 1)
    if still and there > 1:                # one for all
        numbers = sorted({there * part // 4 for part in range(4)})
        numbers = [numbers[tgs_zeichnen.telling([covers(image, n) for n in numbers])]]
        image = Image.open(io.BytesIO(data))         # Pillow does not find its way back in every APNG
    else:
        numbers = range(1 if still else max(1, min(there, limit)))
    out = []
    for number in numbers:
        image.seek(number)
        frame = image.convert("RGBA")
        frame.thumbnail((box, box))
        out.append((frame.tobytes(), frame.width, frame.height, max(20, int(image.info.get("duration") or 100))))
    return out


def tgs_frames(data, box=SIZE * 2, still=False, limit=180):
    """A TGS (Lottie) sticker as frames through the system's rlottie (package librlottie0-1, LGPL) – or None when it is not installed, or cannot
    draw it in time; then the calm stand-in stays. Frames as (RGBA, w, h, ms) like frames(). Drawn by tgs_zeichnen.py, in a process of its own."""
    global tgs_missing
    if tgs_missing:
        return None
    from PIL import Image
    try:
        json_text = gzip.decompress(core.clean(data)[0])          # what came in is held to the same limits as what goes out (b48db666)
        drawn = subprocess.run([sys.executable, "-I", str(Path(tgs_zeichnen.__file__)), str(box), "1" if still else str(limit)],
                               input=json_text, capture_output=True, timeout=tgs_zeichnen.SECONDS)
    except (core.StickerError, OSError, subprocess.TimeoutExpired):
        return None
    if drawn.returncode:
        tgs_missing = drawn.returncode == tgs_zeichnen.NO_LIBRARY
        return None
    head, _, pictures = drawn.stdout.partition(b"\n")
    count, pause = map(int, head.split())
    size = box * box * 4
    # rlottie draws premultiplied ARGB32 (BGRA in memory) – Pillow turns it into plain RGBA
    return [(Image.frombuffer("RGBA", (box, box), pictures[n * size:(n + 1) * size], "raw", "BGRa", 0, 1).tobytes(), box, box, pause) for n in range(count)]


def webm_still(data, box=SIZE * 2):
    """The first frame of a WebM sticker that covers at least 2 %, else the fullest (as on Android), as PNG (ffmpeg through pipes, nothing on disk) – or None. libvpx keeps
    the transparency that ffmpeg's own VP8/VP9 decoder drops."""
    from PIL import Image
    empty = None
    for decoder in (["-c:v", "libvpx-vp9"], ["-c:v", "libvpx"], []):
        try:
            result = subprocess.run(["ffmpeg", "-v", "error", "-protocol_whitelist", "pipe", *decoder, "-i", "pipe:0", "-frames:v", "8",
                                     "-vf", f"framestep=10,scale={box}:{box}:force_original_aspect_ratio=decrease",
                                     "-f", "image2pipe", "-c:v", "png", "pipe:1"],
                                    input=data, capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode == 0 and result.stdout[:8] == PNG:
            pictures = [PNG + part for part in result.stdout.split(PNG)[1:]]
            covered = [covers(Image.open(io.BytesIO(png))) for png in pictures]
            if max(covered):
                return pictures[next((n for n, much in enumerate(covered) if much >= 0.02), covered.index(max(covered)))]
            empty = empty or pictures[0]
    return empty


def still_frame(data, mime, box=THUMB * 2):
    """One still picture for the drawer and previews: (RGBA, w, h, ms) or None (TGS)."""
    try:
        if mime == "video/webm":
            png = webm_still(data, box)
            return frames(png, box, still=True)[0] if png else None
        if mime == "application/x-tgsticker":
            drawn = tgs_frames(data, box, still=True)
            return drawn[0] if drawn else None
        return frames(data, box, still=True)[0]
    except Exception:           # a broken picture: the stand-in instead
        return None


def dropped(name, data):
    """What a file dragged or pasted into the input is: "paket" (.wastickers), "sticker" (a TGS, a WebM up to 1 MB, an
    animated WebP) or None – a photo, a video or a file as before."""
    if name.lower().endswith(".wastickers"):
        return "paket"
    if len(data) > core.STICKER_MAX:
        return None
    mime = core.sniff(data)
    if mime in ("application/x-tgsticker", "video/webm") or (mime == "image/webp" and core.animated(data)):
        return "sticker"
    return None


def read_packs(files):
    """[(name, bytes)] from „Paket importieren …“ → [packs]. An archive (ZIP, .wastickers, RAR, 7z, tar.gz – Olaf
    10.10.) gives one pack per folder inside, named after the archive or the folder; loose pictures one pack."""
    packs, loose = [], []
    for name, data in files:
        stem = Path(name).name.split(".")[0] or "Sticker"
        if core.archive_kind(data):
            if name.lower().endswith(".wastickers"):
                packs.append(core.parse_wastickers(data, fallback=stem))
            else:
                packs += core.parse_archive(data, stem)
        else:
            loose.append((name, data))
    if loose:
        packs.append(core.parse_files(loose, Path(loose[0][0]).stem if len(loose) == 1 else "Importierte Sticker"))
    return packs


def read_pack(files):
    """The first pack of read_packs (for single-pack callers)."""
    return read_packs(files)[0]


def photo_shapes():
    """The shapes from_photo knows. „Ohne Karomuster“ (a burnt-in chequerboard, Olaf 10.10.) shows only once the core has
    it – sticker.PHOTO_SHAPES, or "karo" handled in from_photo."""
    known = getattr(core, "PHOTO_SHAPES", None)
    if known is None:
        import inspect
        try:
            source = inspect.getsource(core.from_photo)
        except (OSError, TypeError):
            source = ""
        known = [key for key, _label in SHAPES if key != "karo" or '"karo"' in source]
    return [(key, label) for key, label in SHAPES if key in known]


def folder_files(folder, limit=FOLDER_FILES):
    """[(name, bytes)] of a chosen folder: its files and those one level below (no deeper), hidden ones left out, in name
    order – parse_files keeps only real stickers."""
    folder = Path(folder)
    found = []
    for path in sorted(folder.iterdir()):
        if path.name.startswith("."):
            continue
        inner = sorted(p for p in path.iterdir() if not p.name.startswith(".")) if path.is_dir() else [path]
        for item in inner:
            if item.is_file() and item.stat().st_size <= max(core.STICKER_MAX, 50 * 1024 * 1024 if item.suffix.lower() in
                                                             (".zip", ".wastickers") else 0):
                found.append((item.name, item.read_bytes()))
                if len(found) >= limit:
                    return found
    return found


def folder_packs(folder, limit=FOLDER_FILES):
    """Olaf/Michelle: a folder's own files are one pack (named like the folder), every subfolder another pack of its own
    (named like the subfolder) – one level deep. [(name, [(file name, bytes)])], empty packs left out."""
    folder = Path(folder)
    groups = [(folder.name or "Sticker", sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")))]
    groups += [(sub.name, sorted(p for p in sub.iterdir() if p.is_file() and not p.name.startswith(".")))
               for sub in sorted(folder.iterdir()) if sub.is_dir() and not sub.name.startswith(".")]
    packs, total = [], 0
    for name, paths in groups:
        files = []
        for path in paths:
            if path.stat().st_size <= max(core.STICKER_MAX * 20, 50 * 1024 * 1024 if path.suffix.lower() in (".zip", ".wastickers") else 0):
                files.append((path.name, path.read_bytes()))
                total += 1
            if total >= limit:
                break
        if files:
            packs.append((name, files))
    return packs


def telegram_link(text):
    return bool(TELEGRAM.search(text or ""))


def drawer_order(entries):
    """„Zuletzt“: pinned ones first, then the last used first."""
    return sorted(entries, key=lambda s: (not s.get("angeheftet"), -s.get("zuletzt", 0)))


def spoken(emoji="", name="", pack=""):
    """What a screen reader says for a sticker: its name (from the file) or emoji, and its pack (Michelle: only numbers)."""
    words = "Sticker " + " ".join(w for w in (f"„{name}“" if name else "", emoji) if w)
    return (words.strip() + (f" aus {pack}" if pack else "")).strip()


def texture(frame):
    data, width, height, _ms = frame
    return Gdk.MemoryTexture.new(width, height, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(data), width * 4)


def reachable(widget):
    """Whether Tab stops at it or at something in it."""
    child = widget.get_first_child()
    while child is not None:
        if reachable(child):
            return True
        child = child.get_next_sibling()
    return widget.get_focusable()


def menu_key(widget, show, delete=None):
    """What a right click opens, from the keyboard too: the menu key or Shift+F10 while [widget] or something in it has the focus.
    [delete]: what Entf does there."""
    def pressed(controller, key, _code, state):
        if delete and key in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete) and not state & Gtk.accelerator_get_default_mod_mask():
            delete()
            return True
        if key != Gdk.KEY_Menu and not (key == Gdk.KEY_F10 and state & Gdk.ModifierType.SHIFT_MASK):
            return False
        show(controller)
        return True
    keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)      # before the text's own „Kopieren“ menu
    keys.connect("key-pressed", pressed)
    widget.add_controller(keys)


def hang(popover, widget):
    """A popover at [widget]; once closed it lets go of the widget and of its own content. Its buttons call the popover and the
    popover holds the buttons – without this neither ever goes, nor the bubble it hung on (1ad92bf0, 6f90a68c)."""
    def closed(p):
        def let_go():
            if p.get_parent() is not None:
                p.unparent()
            if not isinstance(p, Gtk.PopoverMenu):
                p.set_child(None)
            return False
        GLib.idle_add(let_go)
    popover.set_parent(widget)
    popover.connect("closed", closed)


def quietly(job):
    """For Worker.wait: any failure (a broken file, a wrong key) becomes a sentence the window can show."""
    def run():
        try:
            return job()
        except (ValueError, OSError):
            raise
        except Exception as error:
            raise fehlertext.Told(fehlertext.said(error)) from None
    return run


def wait(job, done):
    """Worker.wait for this module: [job] on its own thread, failures as text, and [done] runs exactly ONCE – GLib.idle_add
    would repeat a callback that returns something true (a dialog, a tuple) and open it again and again."""
    from .app import Worker

    def finished(result, error):
        done(result, error)
        return False
    Worker.wait(quietly(job), finished)


def animations_on():
    return bool(Gtk.Settings.get_default().get_property("gtk-enable-animations"))


# ---------------------------------------------------------------------------------------------- the window's part

class StickerUI:
    """Mixed into app.Window – uses its account, worker/uploader, show_notice, show_conversation, private_folder."""

    # -------------------------------------------------------------------------- setup

    def forget_sticker(self, key):
        """Its message is gone. The list fills before sticker_setup: nothing is shown then."""
        getattr(self, "sticker_shown", {}).pop(key, None)

    def sticker_setup(self, menu):
        """From show_main: „Eigene Sticker behalten“ in the settings, tidying now and every hour, drop and paste."""
        self.sticker_shown = {}         # attachment id → ("frames", textures, delays) | ("webm", path, still) | ("tgs",)
        self.sticker_loading = set()
        self.sticker_thumbs = {}        # sticker id → texture (or None: a TGS)
        self.sticker_drawer_popover = None
        self.signal_get = None          # tests swap the download (never cdn.signal.org in a test)
        keep = Gio.Menu()
        for value, label in KEEP_LABELS:
            keep.append(label, f"win.behalten::{value}")
        menu.insert_submenu(4, "Eigene Sticker behalten", keep)
        try:
            chosen = self.account.stickers.index().get("behalten", core.KEEP_DEFAULT)
        except Exception:
            chosen = core.KEEP_DEFAULT
        action = Gio.SimpleAction.new_stateful("behalten", GLib.VariantType.new("s"), GLib.Variant.new_string(chosen))
        action.connect("change-state", self.on_keep_setting)
        self.add_action(action)
        self.tidy_stickers()
        if not getattr(self, "sticker_timer", 0):
            self.sticker_timer = GLib.timeout_add_seconds(3600, self.tidy_stickers)
        drop = Gtk.DropTarget(actions=Gdk.DragAction.COPY)
        drop.set_gtypes([Gdk.FileList, Gdk.Texture])
        drop.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)       # before the text field, which would write the file's path
        drop.connect("enter", lambda *_: self.input.add_css_class("lichat-drop") or Gdk.DragAction.COPY)
        drop.connect("leave", lambda *_: self.input.remove_css_class("lichat-drop"))
        drop.connect("drop", self.on_drop)
        self.pane.add_controller(drop)
        self.input.view.connect("paste-clipboard", self.on_paste)

    def show_info(self, text, seconds=4):
        """A calm grey line over the input (not the red of a problem) that goes by itself."""
        self.notice.announce(text, Gtk.AccessibleAnnouncementPriority.LOW)
        self.notice.add_css_class("lichat-notice-info")
        self.notice.set_label(text)
        self.notice.set_visible(True)

        def gone():
            if self.notice.get_label() == text and self.notice.has_css_class("lichat-notice-info"):
                self.show_notice(None)
            return False
        GLib.timeout_add_seconds(seconds, gone)

    def tidy_stickers(self):
        try:
            self.account.stickers.tidy()
        except Exception:
            pass
        return True

    def on_keep_setting(self, action, value):
        try:
            self.account.stickers.set_keep(value.get_string())
        except (core.StickerError, OSError) as error:
            self.show_notice(fehlertext.said(error))
            return
        action.set_state(value)

    # -------------------------------------------------------------------------- in the transcript

    def sticker_bubble(self, info, mine, message, box):
        """No bubble, about 160 px, transparent – moving in a loop, still when animations are off."""
        holder = Gtk.Box(width_request=SIZE, height_request=SIZE, css_classes=["lichat-sticker"],
                         halign=Gtk.Align.END if mine else Gtk.Align.START)
        button = Gtk.Button(child=holder, css_classes=["lichat-attachment", "flat", "lichat-sticker-button"],
                            halign=Gtk.Align.END if mine else Gtk.Align.START, margin_top=2)
        button.update_property([Gtk.AccessibleProperty.LABEL], [spoken()])
        pack = info.get("paket") or {}
        button.set_tooltip_text(f"Sticker aus „{pack['name']}“" if pack.get("name") else "Sticker")
        if not mine:
            button.connect("clicked", lambda b: self.received_sticker_menu(info, b))
        key = info.get("id")
        if key in self.sticker_shown:
            self.fill_sticker(holder, self.sticker_shown[key], button)
        elif key not in self.sticker_loading:
            self.sticker_loading.add(key)
            account, folder, still = self.account, self.private_folder(), not animations_on()

            def job():
                data = account.open_attachment(info)
                mime = core.sniff(data) or info.get("mime")
                emoji = ""
                try:
                    entry, _pack = account.stickers.find(core.sticker_id(data))
                    emoji = (entry or {}).get("emoji", "")
                except Exception:
                    pass
                if mime == "application/x-tgsticker":
                    drawn = tgs_frames(data, still=still)            # with rlottie installed it moves here too
                    return ("frames", emoji, drawn) if drawn else ("tgs", emoji)
                if mime == "video/webm":
                    path = folder / f"{key[:8]}-sticker.webm"
                    import os
                    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                    with os.fdopen(fd, "wb") as f:
                        f.write(data)
                    return ("webm", emoji, path, webm_still(data))
                return ("frames", emoji, frames(data, still=still))

            def loaded(result, error):
                self.sticker_loading.discard(key)
                if result is None:
                    return
                if result[0] == "webm":
                    klartext.shown[result[2]] = key
                shown = self.prepare_sticker(result)
                self.sticker_shown[key] = shown
                while len(self.sticker_shown) > CACHE_MAX:
                    self.sticker_shown.pop(next(iter(self.sticker_shown)))
                if holder.get_root() is not None:
                    self.fill_sticker(holder, shown, button)
                elif hasattr(self, "upload_moved"):
                    self.upload_moved()         # the bubble was rebuilt meanwhile – draw once more
            wait(job, loaded)
        box.append(button)
        return box

    @staticmethod
    def prepare_sticker(result):
        """Worker result → what fill_sticker shows (textures are made on the main thread)."""
        kind, emoji = result[0], result[1]
        if kind == "frames":
            return ("frames", emoji, [texture(f) for f in result[2]], [f[3] for f in result[2]])
        if kind == "webm":
            still = None
            if result[3]:
                try:
                    still = Gdk.Texture.new_from_bytes(GLib.Bytes.new(result[3]))
                except GLib.Error:
                    still = None
            return ("webm", emoji, result[2], still)
        return ("tgs", emoji)

    def fill_sticker(self, holder, shown, button=None):
        while (child := holder.get_first_child()) is not None:
            holder.remove(child)
        kind, emoji = shown[0], shown[1]
        if button is not None:
            button.update_property([Gtk.AccessibleProperty.LABEL], [spoken(emoji)])
        if kind == "tgs":
            # Lottie needs a renderer Ubuntu does not have – said plainly instead of a broken picture
            stand_in = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER,
                               css_classes=["lichat-sticker-standin"], width_request=SIZE, height_request=SIZE)
            stand_in.append(Gtk.Label(label=emoji or "✨", css_classes=["lichat-sticker-standin-sign"], vexpand=True,
                                      valign=Gtk.Align.END))
            stand_in.append(Gtk.Label(label="Animierter Sticker", css_classes=["lichat-sticker-standin-text"]))
            stand_in.append(Gtk.Label(label="Bewegt nur auf dem Handy", css_classes=["lichat-sticker-standin-note"],
                                      vexpand=True, valign=Gtk.Align.START))
            holder.append(stand_in)
            return
        # Gtk.Image draws any paintable at exactly SIZE (a Gtk.Picture would grow to the texture's own size)
        picture = Gtk.Image(pixel_size=SIZE, css_classes=["lichat-sticker-image"])
        holder.append(picture)
        if kind == "webm":
            path, still = shown[2], shown[3]
            if animations_on() or still is None:
                if still is not None:
                    picture.set_from_paintable(still)
                weak = picture.weak_ref()                       # the pictures come to it, but do not keep it
                Player(path, lambda paint: weak() is not None and weak().set_from_paintable(paint), sound=False, loop=True, owner=picture).play()
            else:
                picture.set_from_paintable(still)
            return
        textures, delays = shown[2], shown[3]
        picture.set_from_paintable(textures[0])
        if len(textures) > 1 and animations_on():
            self.run_frames(picture, textures, delays)

    @staticmethod
    def run_frames(picture, textures, delays):
        """One frame after the other on a GLib timer, in a loop – it ends with its bubble (rebuilt or gone)."""
        state = {"at": 0}

        def step():
            if picture.get_root() is None:
                return False
            if picture.get_mapped():
                state["at"] = (state["at"] + 1) % len(textures)
                picture.set_from_paintable(textures[state["at"]])
            GLib.timeout_add(delays[state["at"]], step)
            return False
        GLib.timeout_add(delays[0], step)

    # -------------------------------------------------------------------------- a received sticker

    def sticker_actions(self, info):
        """[(label, action)] for a received sticker – in its own menu and in the message menu."""
        actions = [("Zu meinen Stickern", lambda: self.keep_received(info))]
        pack = info.get("paket") or {}
        signal = pack.get("signal")
        if signal:
            name = pack.get("name") or "Signal-Paket"
            actions.append((f"Paket „{name}“ übernehmen …", lambda: self.ask_signal(signal["id"], signal["key"], name)))
        return actions

    def received_sticker_menu(self, info, widget):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_start=6, margin_end=6, margin_top=6, margin_bottom=6)
        popover = Gtk.Popover(child=box, has_arrow=True)
        for label, action in self.sticker_actions(info):
            button = Gtk.Button(label=label, css_classes=["flat"])
            button.get_child().set_xalign(0)
            button.connect("clicked", lambda _b, a=action: (popover.popdown(), a()))
            box.append(button)
        hang(popover, widget)
        popover.popup()
        self.sticker_menu = popover          # for the GUI test
        return popover

    def keep_received(self, info):
        account = self.account

        def done(_sid, error):
            self.show_notice(error) if error else self.show_info("Sticker liegt jetzt in „Meine“.")
        self.worker.do(lambda: account.keep_sticker(info), done)

    # -------------------------------------------------------------------------- the drawer at ⊕

    def sticker_drawer(self, button, page=None):
        """Like the sticker drawer in Messages: tabs „Zuletzt“, „Meine“, one per pack; a click sends, a right click
        pins, removes, moves a pack. Below: „Aus Foto …“, „Paket importieren …“, „Signal-Link …“."""
        if self.current is None and (not self.composing or self.fedi_here() or not self.typed_people()):
            if self.composing:
                self.begin_with(None)               # says what is missing
            return None
        popover = Gtk.Popover(position=Gtk.PositionType.TOP, css_classes=["lichat-sticker-drawer"])
        hang(popover, button)
        self.sticker_drawer_popover = popover
        self.sticker_drawer_button = button
        self.fill_drawer(page or getattr(self, "sticker_page", "zuletzt"))
        popover.popup()
        return popover

    def drawer_pages(self):
        """[(key, title, [(entry, pack)])] – Zuletzt, Meine, then the packs in their order."""
        index = self.account.stickers.index()
        # „Zuletzt“: what was sent lately (any sticker), then own ones not yet sent – pinned first (Michelle: stayed empty)
        pages = [("zuletzt", "Zuletzt", [(s, self.account.stickers.find(s["id"])[1]) for s in self.account.stickers.recent()]),
                 ("meine", "Meine", [(s, None) for s in reversed(index["meine"])])]
        for pack in index["pakete"]:
            pages.append(("paket:" + pack["id"], pack["name"] or "Paket", [(s, pack) for s in pack["sticker"]]))
        return pages

    def fill_drawer(self, page):
        popover = self.sticker_drawer_popover
        if popover is None:
            return
        pages = self.drawer_pages()
        if page not in [p[0] for p in pages]:
            page = "zuletzt"
        self.sticker_page = page
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=392)
        tabs = Gtk.Box(spacing=4, margin_start=8, margin_end=8, margin_top=8, margin_bottom=6)
        tab_scroll = Gtk.ScrolledWindow(child=tabs, vscrollbar_policy=Gtk.PolicyType.NEVER,
                                        hscrollbar_policy=Gtk.PolicyType.AUTOMATIC, propagate_natural_height=True)
        stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=130, vhomogeneous=True)
        first = None
        self.drawer_tabs = {}
        for key, title, entries in pages:
            tab = Gtk.ToggleButton(label=title, css_classes=["flat", "lichat-sticker-tab"], tooltip_text=title)
            tab.get_child().set_ellipsize(Pango.EllipsizeMode.END)
            tab.get_child().set_max_width_chars(14)
            if first is None:
                first = tab
            else:
                tab.set_group(first)
            tab.connect("toggled", lambda t, k=key: t.get_active() and (stack.set_visible_child_name(k),
                                                                         setattr(self, "sticker_page", k)))
            if key.startswith("paket:"):
                self.add_sticker_menu(tab, None, entries[0][1] if entries else None, tab=True)
            tabs.append(tab)
            self.drawer_tabs[key] = tab
            stack.add_named(self.drawer_page(key, entries), key)
        content.append(tab_scroll)
        content.append(Gtk.Box(css_classes=["lichat-hairline"]))
        content.append(stack)
        content.append(Gtk.Box(css_classes=["lichat-hairline"]))
        tools = Gtk.Box(spacing=2, margin_start=6, margin_end=6, margin_top=4, margin_bottom=4, homogeneous=True)
        for label, action in (("Aus Foto …", self.sticker_from_photo), ("Paket importieren …", self.sticker_import),
                              ("Ordner …", self.sticker_folder), ("Signal-Link …", self.sticker_signal)):
            tool = Gtk.Button(label=label, css_classes=["flat", "lichat-sticker-action"])
            tool.connect("clicked", lambda _b, a=action: (popover.popdown(), a()))
            tools.append(tool)
        content.append(tools)
        popover.set_child(content)
        stack.set_visible_child_name(page)
        self.drawer_tabs[page].set_active(True)
        self.drawer_stack = stack           # for the GUI test

    def drawer_page(self, key, entries):
        if not entries:
            if key == "zuletzt":
                text = "Noch keine eigenen Sticker.\nMit „Aus Foto …“ wird aus einem Foto ein Sticker."
            elif key == "meine":
                text = "Noch keine Sticker übernommen.\nEin Klick auf einen empfangenen Sticker legt ihn hier ab."
            else:
                text = "Dieses Paket ist leer."
            return Gtk.Label(label=text, css_classes=["lichat-sticker-empty"], justify=Gtk.Justification.CENTER, wrap=True,
                             height_request=264, valign=Gtk.Align.CENTER, margin_start=24, margin_end=24)
        grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=5, min_children_per_line=5,
                           homogeneous=True, row_spacing=4, column_spacing=4, margin_start=8, margin_end=8,
                           margin_top=8, margin_bottom=8, valign=Gtk.Align.START)
        missing = []
        for entry, pack in entries:
            sid = entry["id"]
            cell = Gtk.Overlay()
            if sid in self.sticker_thumbs:
                cell.set_child(self.thumb_widget(self.sticker_thumbs[sid], entry))
            else:
                cell.set_child(Gtk.Box(width_request=THUMB, height_request=THUMB))
                missing.append((sid, entry.get("mime"), cell, entry))
            if entry.get("angeheftet"):
                cell.add_overlay(Gtk.Label(label="★", css_classes=["lichat-sticker-pin"], halign=Gtk.Align.END,
                                           valign=Gtk.Align.START, can_target=False))
            button = Gtk.Button(child=cell, css_classes=["flat", "lichat-sticker-cell"],
                                tooltip_text=entry.get("name") or entry.get("emoji") or None)
            button.update_property([Gtk.AccessibleProperty.LABEL],
                                   [spoken(entry.get("emoji", ""), entry.get("name", ""), (pack or {}).get("name", ""))])
            button.connect("clicked", lambda _b, s=sid: self.send_sticker(s))
            self.add_sticker_menu(button, entry, pack, verlauf=key == "zuletzt")
            grid.append(button)
        if missing:
            self.load_thumbs(missing)
        return Gtk.ScrolledWindow(child=grid, height_request=264, hscrollbar_policy=Gtk.PolicyType.NEVER)

    @staticmethod
    def thumb_widget(tex, entry, size=THUMB):
        if tex is None:         # TGS: its emoji, or a calm sign
            return Gtk.Label(label=entry.get("emoji") or "✨", css_classes=["lichat-sticker-thumb-sign"],
                             width_request=size, height_request=size)
        return Gtk.Picture(paintable=tex, can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN,
                           width_request=size, height_request=size)

    def load_thumbs(self, missing):
        store = self.account.stickers

        def job():
            out = []
            for sid, mime, _cell, _entry in missing:
                try:
                    data = store.data(sid)
                except Exception:
                    out.append(None)
                    continue
                out.append(still_frame(data, mime or core.sniff(data)))
            return out

        def done(result, _error):
            for (sid, _mime, cell, entry), frame in zip(missing, result or []):
                tex = texture(frame) if frame else None
                self.sticker_thumbs[sid] = tex
                cell.set_child(self.thumb_widget(tex, entry))
        wait(job, done)

    def add_sticker_menu(self, widget, entry, pack, verlauf=False, tab=False):
        """Right click (or a long press): Anheften/Lösen (Zuletzt), Entfernen, and for packs moving and „Paket entfernen …“."""
        weak = widget.weak_ref()        # the widget holds the gestures, so they must not hold the widget

        def show(*_):
            widget = weak()
            if widget is None:
                return
            menu = Gio.Menu()
            group = Gio.SimpleActionGroup()

            def add(name, label, action):
                item = Gio.SimpleAction.new(name, None)
                item.connect("activate", lambda *_: action())
                group.add_action(item)
                menu.append(label, f"ablage.{name}")
            if entry is not None and verlauf:
                pinned = bool(entry.get("angeheftet"))
                add("anheften", "Nicht mehr anheften" if pinned else "Anheften", lambda: self.pin_sticker(entry["id"], not pinned))
            if entry is not None:
                add("entfernen", "Entfernen …", lambda: self.remove_sticker(entry["id"]))
            if pack is not None:
                position = [p["id"] for p in self.account.stickers.index()["pakete"]].index(pack["id"])
                if position > 0:
                    add("vor", "Paket nach vorn", lambda: self.move_pack(pack["id"], position - 1))
                if position < len(self.account.stickers.index()["pakete"]) - 1:
                    add("zurueck", "Paket nach hinten", lambda: self.move_pack(pack["id"], position + 1))
                add("paket", "Paket entfernen …", lambda: self.remove_pack(pack))
            widget.insert_action_group("ablage", group)
            popover = Gtk.PopoverMenu(menu_model=menu, has_arrow=True)
            hang(popover, widget)
            popover.popup()
            self.sticker_context = (popover, group)          # for the GUI test
        for gesture in (Gtk.GestureClick(button=3), Gtk.GestureLongPress()):
            gesture.connect("pressed", show)
            widget.add_controller(gesture)
        menu_key(widget, show)
        widget.show_sticker_menu = show

    def pin_sticker(self, sid, on):
        self.account.stickers.pin(sid, on)
        self.fill_drawer(self.sticker_page)

    def move_pack(self, pid, to):
        self.account.stickers.move_pack(pid, to)
        self.fill_drawer(self.sticker_page)

    def confirm(self, heading, body, label, action):
        """Removing goes only after a question – red, like everywhere in the Li apps."""
        dialog = Adw.AlertDialog(heading=heading, body=body)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("ja", label)
        dialog.set_response_appearance("ja", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("abbrechen")
        dialog.set_default_response("abbrechen")          # Enter never removes anything
        dialog.connect("response", lambda _d, answer: answer == "ja" and action())
        dialog.present(self)
        self.sticker_dialog = dialog          # for the GUI test
        return dialog

    def remove_sticker(self, sid):
        def gone():
            self.account.stickers.remove(sid)
            self.sticker_thumbs.pop(sid, None)
            self.reopen_drawer()
        return self.confirm("Sticker entfernen?", "LiChat löscht ihn von diesem Gerät. Zurückholen lässt er sich nicht.", "Entfernen", gone)

    def remove_pack(self, pack):
        def gone():
            self.account.stickers.remove_pack(pack["id"])
            self.sticker_page = "zuletzt"
            self.reopen_drawer()
        many = len(pack["sticker"])
        return self.confirm(f"Paket „{pack['name']}“ entfernen?" if pack.get("name") else "Paket entfernen?",
                            f"LiChat löscht {'den Sticker' if many == 1 else f'alle {many} Sticker'} darin von diesem Gerät. Zurückholen lässt sich das Paket nicht.",
                            "Entfernen", gone)

    def reopen_drawer(self, page=None):
        button = getattr(self, "sticker_drawer_button", None) or getattr(self, "attach_button", None)
        if button is not None and button.get_root() is not None and (self.current is not None or self.composing):
            self.sticker_drawer(button, page)

    def send_sticker(self, sid, cid=None):
        if self.sticker_drawer_popover is not None:
            self.sticker_drawer_popover.popdown()
        account, cid = self.account, cid or self.current
        if cid is None:
            if self.composing:
                self.begin_with(lambda new: self.send_sticker(sid, new))
            return
        answer = self.take_reply(cid)

        def done(_cid, error):
            self.show_notice(error)
            self.fill_list()
            self.show_conversation()
        self.keep_and_send(cid, lambda: account.send_sticker(cid, sid, changed=self.upload_moved, defer=True, **answer), done, attachment=True)

    # -------------------------------------------------------------------------- own sticker from a photo

    def sticker_from_photo(self):
        dialog = Gtk.FileDialog(title="Foto für den Sticker wählen")
        only = Gtk.FileFilter(name="Fotos")
        only.add_mime_type("image/*")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(only)
        dialog.set_filters(filters)

        def chosen(d, result):
            try:
                path = Path(d.open_finish(result).get_path())
            except GLib.Error:
                return
            self.photo_sticker(path)
        dialog.open(self, None, chosen)

    def photo_sticker(self, path):
        """Quadrat, Kreis or Freistellen with a preview – „Hinzufügen“ puts it into „Zuletzt“."""
        try:
            photo = small_photo(Path(path).read_bytes())
        except Exception:
            self.show_notice("Dieses Foto lässt sich nicht öffnen.")
            return None
        dialog = Adw.AlertDialog(heading="Sticker aus Foto", body="Form wählen – der Sticker bleibt nur auf diesem Gerät.")
        area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        preview = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN, width_request=200, height_request=200)
        backdrop = Gtk.Box(halign=Gtk.Align.CENTER, css_classes=["lichat-sticker-preview", "lichat-sticker-bg-karo"],
                           overflow=Gtk.Overflow.HIDDEN)
        backdrop.append(preview)
        area.append(backdrop)
        # light, dark or a checkerboard behind it – so the transparency shows (Olaf 10.10.)
        grounds = Gtk.Box(css_classes=["linked"], halign=Gtk.Align.CENTER)
        lead = None
        for key, label in BACKGROUNDS:
            ground = Gtk.ToggleButton(label=label, css_classes=["lichat-sticker-bg-choice"], tooltip_text=f"Hintergrund {label}")
            if lead is None:
                lead = ground
                ground.set_active(True)
            else:
                ground.set_group(lead)

            def chosen(t, k=key):
                if t.get_active():
                    for other, _l in BACKGROUNDS:
                        backdrop.remove_css_class(f"lichat-sticker-bg-{other}")
                    backdrop.add_css_class(f"lichat-sticker-bg-{k}")
            ground.connect("toggled", chosen)
            grounds.append(ground)
        shapes = Gtk.Box(css_classes=["linked"], halign=Gtk.Align.CENTER)
        made, state, first = {}, {"shape": "quadrat"}, None

        def show(shape):
            state["shape"] = shape
            if shape in made:
                preview.set_paintable(texture(frames(made[shape], 400, still=True)[0]))
                dialog.set_response_enabled("hinzufuegen", True)
                return
            dialog.set_response_enabled("hinzufuegen", False)
            def made_one(data, error, s=shape):
                if data is None:
                    self.show_notice(error)
                    return
                made[s] = data
                if state["shape"] == s:
                    show(s)
            wait(lambda: core.from_photo(photo, shape), made_one)
        toggles = {}
        for key, label in photo_shapes():
            toggle = Gtk.ToggleButton(label=label)
            if first is None:
                first = toggle
            else:
                toggle.set_group(first)
            toggle.connect("toggled", lambda t, k=key: t.get_active() and show(k))
            shapes.append(toggle)
            toggles[key] = toggle
        area.append(shapes)
        area.append(grounds)
        dialog.set_extra_child(area)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("hinzufuegen", "Hinzufügen")
        dialog.set_response_appearance("hinzufuegen", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("hinzufuegen")
        dialog.set_close_response("abbrechen")

        def answered(_d, answer):
            if answer != "hinzufuegen" or state["shape"] not in made:
                return
            try:
                self.account.stickers.add_own(made[state["shape"]])
            except (core.StickerError, OSError) as error:
                self.show_notice(fehlertext.said(error))
                return
            self.reopen_drawer("zuletzt")
        dialog.connect("response", answered)
        first.set_active(True)

        def checked(fake, _error):
            # a burnt-in checkerboard: say so and choose „Ohne Karomuster“ (one click back to another shape)
            if fake and "karo" in toggles:
                dialog.set_body(KARO_HINT)
                toggles["karo"].set_active(True)
        wait(lambda: fake_checkerboard(photo), checked)
        dialog.present(self)
        self.photo_sticker_dialog = (dialog, made, shapes, grounds, backdrop)       # for the GUI test
        return dialog

    # -------------------------------------------------------------------------- packs

    def sticker_import(self):
        dialog = Gtk.FileDialog(title="Sticker-Paket wählen")
        only = Gtk.FileFilter(name="Sticker und Pakete (WhatsApp, Telegram)")
        for pattern in IMPORT_PATTERNS:
            only.add_pattern(pattern)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(only)
        dialog.set_filters(filters)

        def chosen(d, result):
            try:
                files = d.open_multiple_finish(result)
            except GLib.Error:
                return
            self.import_files([Path(files.get_item(i).get_path()) for i in range(files.get_n_items())])
        dialog.open_multiple(self, None, chosen)

    def sticker_folder(self):
        """„Ordner …“ (Olaf 10.10.): a folder of saved stickers (PNG, WebP …) becomes one pack named after the folder."""
        dialog = Gtk.FileDialog(title="Ordner mit Stickern wählen")

        def chosen(d, result):
            try:
                path = Path(d.select_folder_finish(result).get_path())
            except GLib.Error:
                return
            self.import_folder(path)
        dialog.select_folder(self, None, chosen)

    def import_folder(self, folder):
        def job():
            packs = []
            for name, files in folder_packs(folder):
                try:
                    packs.append(core.parse_files(files, name))
                except core.StickerError:
                    continue                      # a folder without pictures is no pack
            if not packs:
                raise fehlertext.Told("In diesem Ordner sind keine Bilder oder Sticker")
            return packs

        def done(packs, error):
            if packs is None:
                self.show_notice(error)
            elif len(packs) == 1:
                self.pack_preview(packs[0])
            else:
                self.packs_question(packs)
        wait(job, done)

    def packs_question(self, packs):
        """Several packs from one folder (its subfolders): name them, add them all on one „Hinzufügen“."""
        dialog = Adw.AlertDialog(heading=f"{len(packs)} Sticker-Pakete hinzufügen?",
                                 body="\n".join(f"„{p['name']}“ – {len(p['sticker'])} Sticker" for p in packs))
        dialog.add_response("cancel", "Abbrechen")
        dialog.add_response("add", "Hinzufügen")
        dialog.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("add")

        def answered(_dialog, response):
            if response != "add":
                return
            def job():
                return [self.account.stickers.add_pack(p) for p in packs]
            wait(job, lambda ids, error: self.show_notice(error) if ids is None else (
                self.show_info(f"{len(ids)} Sticker-Pakete hinzugefügt"), self.reopen_drawer("paket:" + ids[0])))
        dialog.connect("response", answered)
        dialog.present(self)
        self.packs_dialog = dialog                 # for the GUI test
        return dialog

    def import_files(self, paths):
        def job():
            files = []
            for path in paths:
                if path.stat().st_size > 50 * 1024 * 1024:
                    raise fehlertext.Told(f"{path.name} ist zu groß für ein Sticker-Paket")
                files.append((path.name, path.read_bytes()))
            try:
                return read_packs(files)
            except core.StickerError as error:
                raise fehlertext.Told(str(error)) from None
        wait(job, lambda packs, error: self.show_notice(error) if packs is None else
             self.pack_preview(packs[0]) if len(packs) == 1 else self.packs_question(packs))

    def pack_preview(self, pack):
        """Before anything is kept: name, how many, the first pictures – „Hinzufügen“ installs it."""
        count = len(pack["sticker"])
        body = f"{count} Sticker" + (f" von {pack['autor']}" if pack.get("autor") else "")
        if pack.get("signal"):
            body += " · von Signal geladen"
        dialog = Adw.AlertDialog(heading="Paket hinzufügen", body=body)
        area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        name = Gtk.Entry(text=pack["name"], placeholder_text="Name des Pakets")
        name.update_property([Gtk.AccessibleProperty.LABEL], ["Name des Pakets"])
        area.append(name)
        thumbs = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=5, min_children_per_line=5,
                             homogeneous=True, column_spacing=4, row_spacing=4)
        shown = pack["sticker"]                 # all of them, like iOS (Michelle: not only the first few)
        for _item in shown:
            thumbs.append(Gtk.Box(width_request=56, height_request=56))
        area.append(thumbs)
        if count > len(shown):
            area.append(Gtk.Label(label=f"und {count - len(shown)} weitere", css_classes=["lichat-sticker-empty"]))

        def job():
            return [still_frame(item[0], item[1], 112) for item in shown]

        def done(result, _error):
            for n, frame in enumerate(result or []):
                child = thumbs.get_child_at_index(n)
                if child is not None:
                    child.set_child(self.thumb_widget(texture(frame) if frame else None, {"emoji": shown[n][2]}, 56))
        wait(job, done)
        dialog.set_extra_child(area)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("hinzufuegen", "Hinzufügen")
        dialog.set_response_appearance("hinzufuegen", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("hinzufuegen")
        dialog.set_close_response("abbrechen")

        def answered(_d, answer):
            if answer != "hinzufuegen":
                return
            pack["name"] = name.get_text().strip()[:80] or pack["name"]
            try:
                pid = self.account.stickers.add_pack(pack)
            except (core.StickerError, OSError) as error:
                self.show_notice(fehlertext.said(error))
                return
            self.show_info(f"Paket „{pack['name']}“ hinzugefügt – {count} Sticker.")
            self.reopen_drawer("paket:" + pid)
        dialog.connect("response", answered)
        dialog.present(self)
        self.pack_dialog = (dialog, name)          # for the GUI test
        return dialog

    def sticker_signal(self):
        """„Signal-Link …“: a signal.art/addstickers link – a t.me/addstickers link gets a hint instead (it would need the
        Telegram bot API of a third party)."""
        dialog = Adw.AlertDialog(heading="Signal-Paket", body="Link aus Signal einfügen (signal.art/addstickers/…).")
        area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        entry = Gtk.Entry(placeholder_text="https://signal.art/addstickers/#pack_id=…", input_hints=Gtk.InputHints.NO_SPELLCHECK)
        entry.update_property([Gtk.AccessibleProperty.LABEL], ["Signal-Link"])
        hint = Gtk.Label(css_classes=["lichat-sticker-hint"], wrap=True, xalign=0, visible=False)
        area.append(entry)
        area.append(hint)
        dialog.set_extra_child(area)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("weiter", "Weiter")
        dialog.set_response_appearance("weiter", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_response_enabled("weiter", False)
        dialog.set_default_response("weiter")
        dialog.set_close_response("abbrechen")

        def changed(*_):
            text = entry.get_text()
            found = core.signal_link(text)
            dialog.set_response_enabled("weiter", found is not None)
            if telegram_link(text):
                hint.set_label("Telegram-Pakete bitte als Dateien importieren (.webp, .tgs, .webm oder ZIP) – "
                               "über „Paket importieren …“.")
            elif text.strip() and found is None:
                hint.set_label("Kein vollständiger Signal-Link (pack_id und pack_key fehlen).")
            else:
                hint.set_label("")
            hint.set_visible(bool(hint.get_label()))
        entry.connect("changed", changed)

        def entered(*_):
            found = core.signal_link(entry.get_text())
            if found:
                dialog.close()
                self.ask_signal(*found)
        entry.connect("activate", entered)

        def answered(_d, answer):
            found = core.signal_link(entry.get_text())
            if answer == "weiter" and found:
                self.ask_signal(*found)
        dialog.connect("response", answered)
        dialog.present(self)
        self.signal_dialog = (dialog, entry, hint)          # for the GUI test
        return dialog

    def ask_signal(self, pack_id, pack_key, name=None):
        """The one question before the network: it names the server. Only „Laden“ fetches, then the preview."""
        dialog = Adw.AlertDialog(heading=f"Paket „{name}“ von Signal laden?" if name else "Paket von Signal laden?",
                                 body=SIGNAL_QUESTION)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("laden", "Laden")
        dialog.set_response_appearance("laden", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_close_response("abbrechen")
        get = self.signal_get

        def answered(_d, answer):
            if answer != "laden":
                return
            self.show_info("Lädt das Paket von Signal …", 20)

            def job():
                try:
                    return core.fetch_signal_pack(pack_id, pack_key, get=get)
                except core.StickerError as error:
                    raise fehlertext.Told(str(error)) from None
                except Exception as error:          # no network, 404 …
                    raise fehlertext.Told("Das Paket von Signal ließ sich nicht laden. Besteht eine Internetverbindung, und stimmt der Link?") from None

            def done(pack, error):
                self.show_notice(error)
                if pack is not None:
                    self.pack_preview(pack)
            wait(job, done)
        dialog.connect("response", answered)
        dialog.present(self)
        self.signal_question = dialog          # for the GUI test
        return dialog

    # -------------------------------------------------------------------------- dragged or pasted into the input

    def on_drop(self, _target, value, _x, _y):
        self.input.remove_css_class("lichat-drop")
        if self.fedi_here() and not self.masto_photos():
            self.show_notice(FEDI_NOT)
            return True
        if isinstance(value, Gdk.Texture):          # a picture out of a web page (607207cd)
            self.take_picture(value)
            return True
        files = value.get_files() if value is not None else []
        paths = [Path(f.get_path()) for f in files if f.get_path()]
        if not paths:
            return False
        self.take_files(paths)
        return True

    def on_paste(self, view):
        clipboard, cid = view.get_clipboard(), self.current            # the other program may take its time: it stays with this conversation
        formats = clipboard.get_formats()
        if self.fedi_here() and not self.masto_photos() and (formats.contain_gtype(Gdk.FileList) or formats.contain_gtype(Gdk.Texture) and not formats.contain_gtype(GObject.TYPE_STRING)):
            view.stop_emission_by_name("paste-clipboard")
            self.show_notice(FEDI_NOT)
            return
        if not formats.contain_gtype(Gdk.FileList):
            # A picture itself – a screenshot, „Bild kopieren“ in the browser. With text beside it the text is meant.
            if formats.contain_gtype(Gdk.Texture) and not formats.contain_gtype(GObject.TYPE_STRING):
                view.stop_emission_by_name("paste-clipboard")

                def picture(c, result):
                    try:
                        texture = c.read_texture_finish(result)
                    except GLib.Error:
                        texture = None
                    if texture is None:
                        self.show_notice("Dieses Bild lässt sich nicht einfügen")
                    else:
                        self.take_picture(texture, cid)
                clipboard.read_texture_async(None, picture)
            return              # text: as always
        view.stop_emission_by_name("paste-clipboard")

        def read(c, result):
            try:
                files = c.read_value_finish(result)
            except GLib.Error:
                return
            paths = [Path(f.get_path()) for f in files.get_files() if f.get_path()]
            if paths:
                self.take_files(paths, cid)
        clipboard.read_value_async(Gdk.FileList, GLib.PRIORITY_DEFAULT, None, read)

    def take_files(self, paths, cid=None):
        """A .wastickers → the import preview; a TGS/WebM/animated WebP → „Als Sticker senden?“; the rest as before."""
        cid = cid or self.current
        if cid is None:
            if self.composing:
                self.begin_with(lambda new: self.take_files(paths, new))
            return
        if is_masto(cid):
            self.masto_files(paths, cid)
            return
        plain = []
        for path in paths:
            try:
                head = path.read_bytes() if path.stat().st_size <= core.STICKER_MAX else b""
            except OSError:
                continue
            kind = "paket" if path.name.lower().endswith(".wastickers") else dropped(path.name, head) if head else None
            if kind == "paket":
                self.import_files([path])
            elif kind == "sticker":
                self.ask_as_sticker(path, head, cid)
            else:
                plain.append(path)
        if plain:
            self.stage_paths(plain, cid=cid)

    def ask_as_sticker(self, path, data, cid=None):
        """[cid]: another conversation may be open by the time of the answer."""
        cid = cid or self.current
        dialog = Adw.AlertDialog(heading="Als Sticker senden?",
                                 body=f"{path.name} – als Sticker ohne Blase und ohne Metadaten, oder als Datei.")
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("datei", "Als Datei")
        dialog.add_response("sticker", "Als Sticker")
        dialog.set_response_appearance("sticker", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("sticker")
        dialog.set_close_response("abbrechen")

        def answered(_d, answer):
            if answer == "datei":
                self.send_attachment(path, cid=cid)
            elif answer == "sticker":
                try:
                    sid = self.account.stickers.add_own(data)        # an own sticker: into „Zuletzt“ like one from a photo
                except core.StickerError as error:
                    self.show_notice(str(error))
                    return
                self.send_sticker(sid, cid)
        dialog.connect("response", answered)
        dialog.present(self)
        self.as_sticker_dialog = dialog          # for the GUI test
        return dialog


def fake_checkerboard(photo):
    """Does the (small) photo show a burnt-in checkerboard instead of transparency? (sticker.has_checkerboard)"""
    if not hasattr(core, "has_checkerboard"):
        return False
    from PIL import Image
    image = Image.open(io.BytesIO(photo)).convert("RGBA")
    pixels = [(a << 24) | (r << 16) | (g << 8) | b for r, g, b, a in image.getdata()]
    return bool(core.has_checkerboard(pixels, image.width, image.height))


def small_photo(photo):
    """The photo turned upright and at most PHOTO_MAX on its long side, as PNG – „Freistellen“ walks every pixel."""
    from PIL import Image, ImageOps
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(photo)))
    image = image.convert("RGBA")
    # NEAREST keeps a burnt-in checkerboard's cells sharp, so „Ohne Karomuster“ still finds it
    image.thumbnail((PHOTO_MAX, PHOTO_MAX), Image.NEAREST)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
