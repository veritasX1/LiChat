"""Video calls in the window (1ce3a760): the camera only by a click of one's own, both pictures, the way back to a voice call. The telephone is a stand-in
that notes what is asked of it, the pictures are drawn here – no camera, no microphone, nobody real. [--shots <folder>]"""
import os
import sys
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from wsgiref.simple_server import make_server

import gesagt
from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle

from gi.repository import Adw, Gdk, GLib, GObject, Gtk  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from lichat import app as app_module, leitung, status  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_gui_teilen import walk  # noqa: E402
from test_gui_anruf import until  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


class Moving(GObject.Object, Gdk.Paintable):
    """As the real one: always the same object, empty without a picture."""
    texture = None

    def put(self, texture):
        self.texture = texture
        self.invalidate_size()
        self.invalidate_contents()

    def do_get_intrinsic_width(self):
        return self.texture.get_width() if self.texture else 0

    def do_get_intrinsic_height(self):
        return self.texture.get_height() if self.texture else 0

    def do_get_intrinsic_aspect_ratio(self):
        return self.texture.get_width() / self.texture.get_height() if self.texture else 0

    def do_snapshot(self, snapshot, width, height):
        if self.texture:
            self.texture.snapshot(snapshot, width, height)


def drawn(size, back, front):
    image = Image.new("RGB", size, back)
    pen, (w, h) = ImageDraw.Draw(image), size
    pen.ellipse((w * .32, h * .18, w * .68, h * .18 + w * .36), fill=front)
    pen.ellipse((w * .15, h * .68, w * .85, h * 1.5), fill=front)
    return Gdk.MemoryTexture.new(w, h, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(image.tobytes()), w * 3)


@dataclass
class Call:
    id: str
    chat: str
    name: str
    out: bool
    phase: str
    said: str = ""
    muted: bool = False
    since: float = 0
    offer: bool = False
    video: bool = False
    can: bool = False
    camera: bool = False
    theirs: bool = False


class Phone:
    def __init__(self, show):
        self.show, self.now, self.did, self.mine, self.view = show, None, [], Moving(), Moving()

    @property
    def busy(self):
        return self.now is not None and self.now.phase != "vorbei"

    def be(self, call):
        self.now = call
        self.show(call)

    def call(self, account, cid, video=False):
        self.did.append(("call", video))
        self.be(Call("1", cid, account.display(account.phone_partner(cid)), True, "ruft", "Wird angerufen …", video=video))

    def cameras(self):
        return [("a", "Eingebaute Kamera"), ("b", "USB-Kamera")]

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *a, **k: self.did.append((name, *a, *k.values()))


def main():
    headless_only()
    gesagt.said_before()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def person(first):
        account = Account.register(Path(SCRATCH) / first, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), f"{first.lower()}.mustermann")
        account.set_name(first, "Mustermann")
        return account
    me, max_ = person("Erika"), person("Max")
    cid = me.start([max_.username])
    for account in (max_, me):
        account.fetch()
    max_.send(cid, "Hallo"), me.send(cid, "Hallo")
    me.fetch(), max_.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatVideo")
    app.register()
    (me.folder / "einstellungen.json").write_text('{"erklaert": true, "vorschau": true}')
    leitung.possible = lambda: ""
    win = app_module.Window(app, account=me, folder=me.folder)
    phone = win.telefon = Phone(win.phone_show)
    win.present()
    settle(1)
    win.open_chat(cid)
    settle(0.5)
    inside = lambda kind: [w for w in walk(win.phone_window) if isinstance(w, kind) and w.get_mapped()]
    labels = lambda: [w.get_label() for w in inside(Gtk.Label)]
    find = lambda word: next(b for b in inside(Gtk.Button) if word in [w.get_label() for w in walk(b) if isinstance(w, Gtk.Label)])

    def shot(root, name):
        if SHOTS:
            settle(0.6)
            snap = Gtk.Snapshot()
            Gtk.WidgetPaintable(widget=root).snapshot(snap, root.get_width(), root.get_height())
            root.get_renderer().render_texture(snap.to_node(), None).save_to_png(str(SHOTS / name))
    assert win.video_button.get_visible() and win.phone_button.get_visible()
    shot(win, "video-1-knopf.png")

    # calling with a picture: mine shows while it rings there, once the telephone says the camera is on
    win.video_button.emit("clicked")
    assert until(lambda: win.phone_window.get_mapped()) and phone.did == [("call", True)] and win.phone_window.get_title() == "Videoanruf"
    settle(0.5)
    assert not win.phone_window.corner.get_visible() and not win.phone_window.get_resizable()
    phone.mine.put(drawn((640, 480), "#3b6ea5", "#f3d9c0"))
    phone.be(replace(phone.now, camera=True, can=True))
    settle(0.5)
    assert win.phone_window.corner.get_mapped() and "Max Mustermann" in labels() and "Wird angerufen …" in labels()
    corner, name = (x.compute_bounds(win.phone_window)[1] for x in (win.phone_window.corner, win.phone_window.name))
    assert corner.get_width() < 200 and corner.get_height() < 150 and not corner.intersection(name)[0], "klein in der Ecke, der Name bleibt frei"
    shot(win.phone_window, "video-2-ruft.png")

    # talking, both pictures; the one from a phone stands upright and is shown whole
    phone.view.put(drawn((480, 854), "#5a8f5a", "#e8c39e"))
    phone.be(replace(phone.now, phase="spricht", said="", since=status.running() - 42, theirs=True))
    settle(0.6)
    w = win.phone_window
    assert w.view.get_mapped() and w.get_resizable() and any(x.startswith("Max Mustermann · 0:4") for x in labels()), labels()
    ok, corner = w.corner.compute_bounds(w)
    ok2, view = w.view.compute_bounds(w)
    assert ok and ok2 and view.contains_rect(corner), "mein Bild liegt ganz in ihrem"
    assert corner.get_width() * corner.get_height() < view.get_width() * view.get_height() / 8, "und verdeckt niemanden"
    for b in inside(Gtk.Button):
        ok, there = b.compute_bounds(w)
        assert there.get_y() >= view.get_y() + view.get_height() or there.get_y() < view.get_y(), "kein Knopf auf einem Gesicht"
    shot(w, "video-3-beide.png")

    # off and on: one press is one press, until the telephone answers
    phone.did.clear()
    find("Kamera").emit("clicked")
    settle(0.2)
    assert phone.did == [("camera", False)] and not w.eye.get_sensitive()
    phone.mine.put(None)
    phone.be(replace(phone.now, camera=False))
    settle(0.3)
    assert w.eye.get_sensitive() and not w.corner.get_visible() and w.view.get_mapped()
    find("Kamera").emit("clicked")
    phone.be(replace(phone.now, said="Die Kamera ist gerade in Benutzung."))
    settle(0.4)
    assert w.eye.get_sensitive() and any("in Benutzung" in x and "0:4" in x for x in labels()), labels()
    shot(w, "video-4-geht-nicht.png")
    assert until(lambda: len(w.cameras) == 2)
    find("Kamera").emit("clicked")
    phone.mine.put(drawn((640, 480), "#3b6ea5", "#f3d9c0"))
    phone.be(replace(phone.now, camera=True, said=""))
    settle(0.5)
    assert "Andere Kamera" in labels()
    win.make_photo()
    assert win.photo_maker is None and "gehört gerade dem Anruf" in win.notice.get_label()
    phone.did.clear()
    pick = next(m for m in inside(Gtk.MenuButton))
    pick.popup()
    settle(0.5)
    next(b for b in walk(pick.get_popover()) if isinstance(b, Gtk.Button) and b.get_label() == "USB-Kamera").emit("clicked")
    assert phone.did == [("choose_camera", "b")]
    settle(0.3)

    # theirs goes: the name and face are back, mine stays in the corner; both off: the little window
    phone.view.put(None)
    phone.be(replace(phone.now, theirs=False))
    settle(0.5)
    assert not w.view.get_visible() and w.corner.get_mapped() and w.who.get_mapped()
    shot(w, "video-5-nur-ich.png")
    phone.be(replace(phone.now, camera=False))
    settle(0.5)
    assert not w.get_resizable() and "Andere Kamera" not in labels()
    phone.be(replace(phone.now, phase="vorbei", said="Beendet", theirs=True, camera=True))
    settle(0.3)
    assert not w.view.get_visible() and not w.corner.get_visible(), "kein stehen gebliebenes Bild"
    phone.be(None)
    settle(0.3)

    # an older LiChat over there: a voice call as it always was
    phone.be(Call("2", cid, "Max Mustermann", True, "spricht", since=status.running()))
    settle(0.4)
    assert w.eye is None and "Kamera" not in labels() and w.get_title() == "Sprachanruf"
    phone.be(None)

    # being called: nothing but „Annehmen“ in the window opens the camera
    phone.did.clear()
    phone.be(Call("3", cid, "Max Mustermann", False, "klingelt", "Videoanruf", video=True, can=True))
    settle(0.6)
    assert {"Ablehnen", "Nur Ton", "Annehmen", "Mit „Annehmen“ geht deine Kamera an."} <= set(labels())
    assert not isinstance(w.get_focus(), Gtk.Button)
    shot(w, "video-6-klingelt.png")
    win.phone_from_note("annehmen")
    assert phone.did == [("accept", False)], "aus der Mitteilung nur Ton"
    find("Nur Ton").emit("clicked")
    find("Annehmen").emit("clicked")
    assert phone.did == [("accept", False), ("accept", False), ("accept", True)]
    phone.be(None)
    win.phone_missed("x", "Max Mustermann", True)
    assert win.last_notification is not None
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
