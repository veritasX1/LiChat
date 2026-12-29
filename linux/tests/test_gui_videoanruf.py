"""A video call from one LiChat to the other (1ce3a760): the window with the real telephone and the real line. Two invented people on this computer, a test
picture instead of the camera, test tones instead of microphone and loudspeaker. [--shots <folder>]"""
import os
import sys
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

os.environ["LICHAT_KAMERA"] = "videotestsrc is-live=true pattern=smpte ! video/x-raw,width=1280,height=720,framerate=30/1"          # never the real one
os.environ["LICHAT_MIKROFON"] = "audiotestsrc is-live=true wave=sine freq=440 volume=0.3"
os.environ["LICHAT_LAUTSPRECHER"] = "fakesink sync=true"

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle
import gesagt

from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from lichat import app as app_module, anrufbild, telefon  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_gui_anruf import until  # noqa: E402
from test_gui_teilen import walk  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


def main():
    headless_only()
    gesagt.said_before()
    assert anrufbild.CAMERA.startswith("videotestsrc"), "nie die echte Kamera"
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
    there = telefon.Telefon(lambda _call: None)

    def listen():
        while True:
            for item in max_.fetch(wait=5):
                if item.get("phone") and item["phone"] != "verpasst":
                    there.heard(max_, item)
    threading.Thread(target=listen, daemon=True).start()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatVideoanruf")
    app.register()
    (me.folder / "einstellungen.json").write_text('{"erklaert": true, "vorschau": true}')
    win = app_module.Window(app, account=me, folder=me.folder)
    win.present()
    settle(1)
    win.open_chat(cid)
    settle(0.3)
    now = lambda: win.telefon.now
    inside = lambda root, kind: [w for w in walk(root) if isinstance(w, kind) and w.get_mapped()]
    labels = lambda root: [w.get_label() for w in inside(root, Gtk.Label)]

    def press(word):
        next(b for b in inside(win.phone_window, Gtk.Button) if word in labels(b)).emit("clicked")

    def shot(name):
        if SHOTS:
            root = win.phone_window
            for _ in range(20):            # no node in the moment the next picture of the video is drawn
                settle(0.5)
                snap = Gtk.Snapshot()
                Gtk.WidgetPaintable(widget=root).snapshot(snap, root.get_width(), root.get_height())
                if (node := snap.to_node()) is not None:
                    break
            root.get_renderer().render_texture(node, None).save_to_png(str(SHOTS / name))

    # I call with a picture, there it is taken with one
    win.video_button.emit("clicked")
    assert until(lambda: now() and now().camera), now()
    assert until(lambda: win.telefon.mine.texture is not None) and win.phone_window.corner.get_mapped()
    assert until(lambda: there.now and there.now.phase == "klingelt") and there.now.video and not there.now.camera, there.now
    there.accept(video=True)
    assert until(lambda: now().phase == "spricht" and now().theirs, 25), now()
    assert until(lambda: win.telefon.view.texture is not None, 25), "ein Bild kommt an"
    settle(1)
    assert win.phone_window.view.get_mapped() and win.phone_window.below.get_mapped()
    first = win.telefon.view.texture
    assert until(lambda: win.telefon.view.texture is not first), "es bewegt sich"
    # what arrives is the test picture and no black surface: its seven bars, from grey to blue
    seen = win.telefon.view.texture
    wide, high = seen.get_width(), seen.get_height()
    down = Gdk.TextureDownloader.new(seen)
    down.set_format(Gdk.MemoryFormat.R8G8B8A8)
    data, stride = down.download_bytes()
    data = data.get_data()
    bars = [tuple(data[high // 3 * stride + int((n + 0.5) * wide / 7) * 4 + c] > 95 for c in range(3)) for n in range(7)]
    print("Angekommen:", wide, "x", high, bars, flush=True)
    assert bars == [(True, True, True), (True, True, False), (False, True, True), (False, True, False), (True, False, True), (True, False, False), (False, False, True)], bars
    shot("videoanruf-1.png")

    # off and on again in the middle of it, on both sides
    for _ in range(2):
        press("Kamera")
        assert until(lambda: not now().camera and win.phone_window.eye.get_sensitive()), now()
        assert until(lambda: not there.now.theirs), there.now
        press("Kamera")
        assert until(lambda: now().camera and win.phone_window.eye.get_sensitive()), now()
        assert until(lambda: there.now.theirs), there.now
    # the screen is locked and unlocked, told by the desktop itself: my camera off and on, the window minimized or not changes nothing
    lock = lambda on: win.screen_watch[0].call_sync("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver", "org.gnome.ScreenSaver", "SetActive", GLib.Variant("(b)", (on,)), None, 0, 5000, None)
    win.phone_window.minimize()
    settle(1)
    assert now().camera and there.now.theirs, "verkleinert ändert nichts"
    lock(True)
    assert until(lambda: win.screen_locked and not now().camera and win.telefon.mine.texture is None), (win.screen_locked, now())
    assert until(lambda: not there.now.theirs) and now().phase == "spricht" and now().theirs
    lock(False)
    assert until(lambda: not win.screen_locked and now().camera and there.now.theirs), (win.screen_locked, now())
    there.camera(False)
    assert until(lambda: not now().theirs) and until(lambda: not win.phone_window.view.get_visible())
    press("Auflegen")
    assert until(lambda: now() is None or now().phase == "vorbei")
    assert until(lambda: win.telefon.mine.texture is None), "die Kamera ist aus"
    assert until(lambda: any(x.startswith("Videoanruf, 0:") for x in labels(win.bubbles))), labels(win.bubbles)
    assert until(lambda: now() is None and there.now is None, 10)

    # called with a picture, taken with sound only; the camera stays shut until I press it
    there.call(max_, cid, video=True)
    assert until(lambda: now() and now().phase == "klingelt") and "Nur Ton" in labels(win.phone_window)
    assert "Videoanruf" in labels(win.list), labels(win.list)
    press("Nur Ton")
    assert until(lambda: now().phase == "spricht" and now().theirs, 25), now()
    settle(1)
    assert not now().camera and win.telefon.mine.texture is None and not there.now.theirs
    win.phone_window.close()
    assert until(lambda: now() is None and (there.now is None or there.now.phase == "vorbei"), 10)

    # an ordinary call: a picture can be added
    win.phone_button.emit("clicked")
    assert until(lambda: there.now and there.now.phase == "klingelt" and not there.now.video)
    there.accept()
    assert until(lambda: now().phase == "spricht", 25)
    assert not now().camera and not win.phone_window.get_resizable()
    press("Kamera")
    assert until(lambda: there.now.theirs) and until(lambda: there.view.texture is not None), "aus Ton wird Bild"
    win.phone_end()
    assert until(lambda: there.now is None or there.now.phase == "vorbei")
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
