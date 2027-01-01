"""The camera in the conversation (f082) – never the real one: a test picture. Invented people, a server in this process, only in an
invisible session. Pictures with --shots <folder>."""
import io
import os
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

os.environ["LICHAT_KAMERA"] = "videotestsrc is-live=true pattern=smpte ! video/x-raw,width=1280,height=720,framerate=30/1"

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until
from test_gui_fotos import shot, walk

from gi.repository import Adw, Gio, Gtk  # noqa: E402
from PIL import Image  # noqa: E402

from lichat import app as app_module, klartext, rund  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

WHITE, BLUE = (255, 255, 255), (0, 0, 255)            # the test picture's left and right bar


def near(a, b):
    return all(abs(x - y) < 30 for x, y in zip(a, b))


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika = Account.register(Path(SCRATCH) / "a" / "erika", url, server.store.create_invite(), "erika")
    max_ = Account.register(Path(SCRATCH) / "max", url, server.store.create_invite(), "max")
    max_.set_file_names(True)
    cid = erika.start(["max"])
    erika.send(cid, "Hallo Max")
    max_.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Kamera")
    app.register(None)
    app_module.DEFAULTS["erklaert"] = True            # no question of the first start over it
    win = app_module.Window(app, account=max_, folder=Path(SCRATCH) / "max")
    win.present()
    settle(0.8)
    win.open_chat(cid)
    settle(0.3)

    menu = win.attachment_menu(win.attach_button)
    names = [w.get_label() for w in walk(menu) if isinstance(w, Gtk.Label)]
    assert names[:2] == ["Kamera", "Fotos"], names
    menu.popdown()

    # look: the same way round as the photo (Olaf 28.12.), and the microphone has nothing to do with it
    win.make_photo()
    maker = win.photo_maker
    until(lambda: maker.picture.get_paintable() is not None)
    assert maker.camera.pipeline.get_by_name("mux") is None and not any("pulse" in e.get_factory().get_name() for e in maker.camera.pipeline.children)
    seen = Image.open(io.BytesIO(bytes(maker.picture.get_paintable().save_to_png_bytes().get_data()))).convert("RGB")
    assert seen.size == (960, 540) and near(seen.getpixel((40, 100)), WHITE) and near(seen.getpixel((920, 100)), BLUE), "Vorschau und Foto gleich herum"
    shot(win, "kamera-1-schauen.png")

    # take it: camera off, all its pixels, as the others see it, nothing else in the file
    maker.main.emit("clicked")
    assert maker.photo and maker.camera.pipeline is None and maker.again.get_visible()
    photo = Image.open(io.BytesIO(maker.photo))
    assert photo.size == (1280, 720) and near(photo.getpixel((50, 100)), WHITE) and near(photo.getpixel((1230, 100)), BLUE)
    assert not photo.getexif() and set(photo.info) <= {"jfif", "jfif_version", "jfif_unit", "jfif_density", "dpi"}, photo.info
    settle(0.3)
    shot(win, "kamera-2-foto.png")
    maker.again.emit("clicked")
    assert maker.photo is None and maker.camera.pipeline is not None
    until(lambda: maker.picture.get_paintable() is not None)
    settle(0.3)
    maker.main.emit("clicked")

    # use it: it waits in the input, and arrives
    maker.main.emit("clicked")
    until(lambda: len(win.staged) == 1)
    settle(0.3)
    assert win.photo_maker is None
    shot(win, "kamera-3-eingabe.png")
    win.input.set_text("Mein Bild")
    win.send()
    until(lambda: (max_.chats[cid]["messages"][-1].get("anhang") or {}).get("art") == "bild" and max_.chats[cid]["messages"][-1]["status"] == "gesendet")
    erika.fetch()
    came = erika.chats[cid]["messages"][-1]
    assert came["text"] == "Mein Bild" and Image.open(io.BytesIO(erika.open_attachment(came["anhang"]))).size == (1280, 720)

    # another conversation opened meanwhile („Antworten“ in a notification): everything stays with the one it was opened in
    paul = Account.register(Path(SCRATCH) / "a" / "paul", url, server.store.create_invite(), "paul")
    other = paul.start(["max"])
    paul.send(other, "Hallo von Paul")
    until(lambda: other in max_.chats)
    win.open_chat(cid)
    win.make_photo()
    maker = win.photo_maker
    until(lambda: maker.picture.get_paintable() is not None)
    maker.main.emit("clicked")
    win.answer_from_note(other)
    settle(0.3)
    assert win.current == other and win.photo_maker is maker
    shot(win, "kamera-5-fuer-wen.png")
    maker.main.emit("clicked")
    until(lambda: len(max_.draft_photos(cid)) == 1)
    settle(0.5)
    assert not win.staged and not max_.draft_photos(other)
    assert "wartet im Gespräch" in win.notice.get_label() and win.notice.has_css_class("lichat-notice-info")
    shot(win, "kamera-6-wartet.png")

    class Chosen:                   # the file chooser, answered after the change
        def __init__(self, paths): self.paths = paths
        def open_multiple_finish(self, _result): return self
        def get_n_items(self): return len(self.paths)
        def get_item(self, i): return Gio.File.new_for_path(str(self.paths[i]))
    note, picture = Path(SCRATCH) / "notiz.txt", Path(SCRATCH) / "bild.png"
    note.write_text("nur für Erika")
    Image.new("RGB", (60, 40), BLUE).save(picture)
    asked, real = {}, Gtk.FileDialog.open_multiple
    Gtk.FileDialog.open_multiple = lambda _d, _parent, _cancel, answer: asked.update(answer=answer)
    try:
        win.open_chat(cid)
        until(lambda: len(win.staged) == 1)          # the photo is there again
        win.choose_attachment()
    finally:
        Gtk.FileDialog.open_multiple = real
    win.answer_from_note(other)
    settle(0.3)
    asked["answer"](Chosen([note, picture]), None)
    names = lambda c: [(m.get("anhang") or {}).get("name") for m in max_.chats[c]["messages"]]
    until(lambda: len(max_.draft_photos(cid)) == 3 and "notiz.txt" in [p["name"] for p in max_.draft_photos(cid)])
    settle(0.3)
    assert "notiz.txt" not in names(other) + names(cid) and not win.staged and not max_.draft_photos(other)
    win.open_chat(cid)
    until(lambda: len(win.staged) == 3)
    win.set_staged([])
    settle(0.3)

    # the screen is locked: camera off, on again when it is unlocked; what was taken stays; opened while locked it waits
    win.make_photo()
    maker = win.photo_maker
    until(lambda: maker.picture.get_paintable() is not None)
    win.screen_is(True)
    assert maker.camera.pipeline is None and maker.picture.get_paintable() is None and win.photo_maker is maker
    win.screen_is(False)
    until(lambda: maker.picture.get_paintable() is not None)
    maker.main.emit("clicked")
    taken = maker.photo
    win.screen_is(True)
    win.screen_is(False)
    assert taken and maker.photo is taken and maker.camera.pipeline is None
    win.screen_is(True)
    maker.again.emit("clicked")
    assert maker.camera.pipeline is None
    win.screen_is(False)
    assert maker.camera.pipeline is not None
    maker.dialog.force_close()
    settle(0.3)

    # given up: off, nothing kept; the same when the window goes, and one at a time
    win.make_photo()
    until(lambda: win.photo_maker.picture.get_paintable() is not None)
    win.make_round()
    assert win.round_maker is None, "the camera is taken"
    camera = win.photo_maker.camera
    win.photo_maker.main.emit("clicked")
    win.photo_maker.dialog.force_close()
    settle(0.2)
    assert camera.pipeline is None and win.photo_maker is None and not win.staged
    win.make_photo()
    camera = win.photo_maker.camera
    win.close()
    settle(0.3)
    assert camera.pipeline is None and win.photo_maker is None
    win.present()
    assert not list(klartext.private().glob("*")), "never a file"
    rund.CAMERA = "v4l2src device=/dev/gibt-es-nicht"
    win.make_photo()
    until(lambda: "Keine Kamera" in win.photo_maker.line.get_label())
    assert not win.photo_maker.main.get_sensitive()
    shot(win, "kamera-4-keine.png")
    win.photo_maker.dialog.force_close()
    print("ALLES OK")
    win.stop()


if __name__ == "__main__":
    main()
