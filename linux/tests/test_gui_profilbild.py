"""Which part of a photo becomes the picture (Olaf, afaa478e): moved and enlarged under a circle, for me, a group, a new group and a contact. Drawn test
pictures, invented people, a server in this process. [--shots <folder>]"""
import io
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until

from gi.repository import Adw, Gdk, Gtk  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat.ausschnitt import ZOOM_MAX, Crop  # noqa: E402
from lichat.zuschneiden_view import CANVAS, CIRCLE, LARGER  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_gui_teilen import button, picture, walk  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
COLOURS = {"rot": (220, 30, 30), "gruen": (30, 180, 30), "blau": (30, 30, 220), "gelb": (230, 210, 30)}


def drawn(size):
    """Four quarters in four colours, with white marks along the edge."""
    image = Image.new("RGB", size)
    pen, (w, h) = ImageDraw.Draw(image), size
    for (x, y), colour in zip(((0, 0), (w // 2, 0), (0, h // 2), (w // 2, h // 2)), COLOURS.values()):
        pen.rectangle((x, y, x + w // 2, y + h // 2), fill=colour)
    for n in range(0, max(size), 100):
        pen.rectangle((n, 0, n + 40, 12), fill="white"), pen.rectangle((n, h - 12, n + 40, h), fill="white")
        pen.rectangle((0, n, 12, n + 40), fill="white"), pen.rectangle((w - 12, n, w, n + 40), fill="white")
    return image


def colour_at(data, x, y):
    with Image.open(io.BytesIO(data)) as image:
        assert image.size == (512, 512) and not len(image.getexif())
        got = image.convert("RGB").getpixel((x, y))
    return min(COLOURS, key=lambda name: sum((a - b) ** 2 for a, b in zip(COLOURS[name], got)))


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    me, max_, lena = (Account.register(Path(SCRATCH) / n, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), n) for n in ("erika", "max", "lena"))
    cid, group = me.start(["max"]), me.start(["max", "lena"], "Kegeln")
    max_.fetch(), lena.fetch(), me.fetch()
    wide, turned, broken = (Path(SCRATCH) / n for n in ("quer.jpg", "gedreht.jpg", "kaputt.jpg"))
    drawn((1200, 800)).save(wide, "JPEG", quality=95)
    exif = Image.Exif()
    exif[0x0112], exif[0x010F] = 6, "Testkamera"          # upright only after a quarter turn to the right
    drawn((800, 1200)).transpose(Image.ROTATE_90).save(turned, "JPEG", quality=95, exif=exif.tobytes())
    broken.write_bytes(b"kein Bild")

    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatProfilbild")
    app.register(None)
    app_module.DEFAULTS["erklaert"] = True
    win = app_module.Window(app, account=me, folder=me.folder)
    win.present()
    settle(0.8)
    Gtk.FileDialog.open = lambda *_: None          # the chooser is the system's

    def choose(path, **what):
        win.choose_picture(**what)
        win.on_picture_chosen(SimpleNamespace(open_finish=lambda _r: SimpleNamespace(get_path=lambda: str(path))), None)
        until(lambda: win.cut_dialog is not None and win.cut_dialog.canvas.get_mapped())
        settle(0.5)
        return win.cut_dialog

    def key(canvas, value):
        found = canvas.observe_controllers()
        return any(isinstance(c, Gtk.EventControllerKey) and c.emit("key-pressed", value, 0, Gdk.ModifierType(0)) for c in [found.get_item(n) for n in range(found.get_n_items())])

    def shot(name):
        if SHOTS:
            picture(win, SHOTS / name)
    gone = lambda: until(lambda: win.cut_dialog is None and win.get_visible_dialog() is None)          # noqa: E731

    # mine: begins in the middle; cancelled, nothing changes
    dialog = choose(wide)
    canvas = dialog.canvas
    assert canvas.crop == Crop() and win.get_focus() is canvas and canvas.get_width() == canvas.get_height() == CANVAS, (win.get_focus(), canvas.get_width(), canvas.get_height())
    shot("profilbild-1-anfang.png")
    key(canvas, Gdk.KEY_plus)
    button(dialog, "Abbrechen").emit("clicked")
    gone()
    settle(0.5)
    assert me.picture("erika") is None

    # enlarged about the pointer: what is under it stays; the photo never leaves the circle
    canvas = choose(wide).canvas
    at = lambda x, y: ((x - CANVAS / 2) * 800 / CIRCLE / canvas.crop.zoom + canvas.crop.x * 1200, (y - CANVAS / 2) * 800 / CIRCLE / canvas.crop.zoom + canvas.crop.y * 800)          # noqa: E731
    spot = at(300, 150)
    canvas.larger(2, 300, 150)
    assert all(abs(a - b) < 0.5 for a, b in zip(at(300, 150), spot)) and canvas.crop.zoom == 2
    canvas.dragged = (0, 0)
    canvas.on_drag(None, 9000, 9000)
    assert canvas.crop.square(1200, 800) == (0, 0, 400), canvas.crop
    shot("profilbild-2-ecke.png")
    assert abs(win.cut_dialog.slider.get_value() - 0.43) < 0.01, "der Regler geht mit"
    win.cut_dialog.slider.set_value(1)
    assert abs(canvas.crop.zoom - ZOOM_MAX) < 0.01
    for _ in range(20):
        key(canvas, Gdk.KEY_minus)
    assert canvas.crop.zoom == 1 and win.cut_dialog.slider.get_value() == 0
    steps = {w.get_tooltip_text(): w for w in walk(win.cut_dialog) if isinstance(w, Gtk.Button) and w.get_tooltip_text()}
    steps["Größer"].emit("clicked")
    assert abs(canvas.crop.zoom - LARGER) < 1e-6 and win.cut_dialog.slider.get_value() > 0
    steps["Kleiner"].emit("clicked")
    assert abs(canvas.crop.zoom - 1) < 1e-6
    before = canvas.crop.x
    assert key(canvas, Gdk.KEY_Left) and canvas.crop.x > before, "nach links geht das Bild"
    assert key(canvas, Gdk.KEY_0) and canvas.crop == Crop()
    # bottom right, and done with the Return key: it arrives
    canvas.larger(2)
    canvas.dragged = (0, 0)
    canvas.on_drag(None, -9000, -9000)
    key(canvas, Gdk.KEY_Return)
    gone()
    until(lambda: me.picture("erika") is not None)
    until(lambda: (max_.fetch(), max_.picture("erika"))[1])
    assert {colour_at(max_.picture("erika"), x, y) for x in (100, 400) for y in (100, 400)} == {"gelb"}

    # a photo lying on its side is shown and cut upright: its top left is red
    dialog = choose(turned, cid=group)
    canvas = dialog.canvas
    assert canvas.size == (800, 1200)
    canvas.larger(2)
    canvas.dragged = (0, 0)
    canvas.on_drag(None, 9000, 9000)
    shot("profilbild-3-gedreht.png")
    dialog.done.emit("clicked")
    gone()
    until(lambda: (lena.fetch(), lena.group_picture(group))[1])
    assert colour_at(lena.group_picture(group), 400, 400) == "rot" and b"Testkamera" not in lena.group_picture(group)

    # a contact's picture, only for me
    dialog = choose(wide, person="max")
    dialog.canvas.larger(2)
    dialog.canvas.dragged = (0, 0)
    dialog.canvas.on_drag(None, -9000, 9000)
    dialog.done.emit("clicked")
    gone()
    until(lambda: me.has_contact_picture("max"))
    assert colour_at(me.picture("max"), 100, 400) == "gruen"

    # a new group: chosen now, sent when the group is made
    chosen = []
    dialog = choose(wide, then=lambda *cut: chosen.append(cut))
    dialog.canvas.larger(2)
    dialog.canvas.dragged = (0, 0)
    dialog.canvas.on_drag(None, 9000, -9000)
    dialog.done.emit("clicked")
    gone()
    win.make_group(["max", "lena"], "Grillabend", chosen[0])
    new = lambda: next((c for c in me.chats if me.title(c) == "Grillabend"), None)          # noqa: E731
    until(lambda: new() and me.group_picture(new()))
    assert colour_at(me.group_picture(new()), 400, 100) == "blau"

    # no picture: said, and nothing opens
    before = me.picture("erika")
    win.choose_picture()
    win.on_picture_chosen(SimpleNamespace(open_finish=lambda _r: SimpleNamespace(get_path=lambda: str(broken))), None)
    until(lambda: win.notice.get_visible())
    assert "lässt sich nicht lesen" in win.notice.get_label() and win.cut_dialog is None and me.picture("erika") == before
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
