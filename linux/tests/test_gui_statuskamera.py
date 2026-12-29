"""Status (4785b820): a photo and a clip straight from the camera, words in several fonts on both, changed again before sharing. Never the real
camera or microphone. Invented people, a server in this process, only in an invisible session. Pictures with --shots <folder>."""
import io
import os
import subprocess
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

os.environ["LICHAT_KAMERA"] = "videotestsrc is-live=true pattern=smpte ! video/x-raw,width=1280,height=720,framerate=30/1"
os.environ["LICHAT_MIKROFON"] = "audiotestsrc is-live=true wave=sine volume=0.3"

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until
from test_gui_fotos import shot, walk

from gi.repository import Adw, Gtk  # noqa: E402
from PIL import Image  # noqa: E402

from lichat import app as app_module, bilder, photo_view, status_kamera  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

RED = bilder.COLOURS[2]


def near(a, b, much=40):
    return all(abs(x - y) < much for x, y in zip(a, b))


def frame(clip, second="0"):
    file = Path(SCRATCH) / "sehen.mp4"
    file.write_bytes(clip)
    made = subprocess.run(["ffmpeg", "-v", "error", "-ss", second, "-i", str(file), "-frames:v", "1", "-c:v", "png", "-f", "image2pipe", "-"], capture_output=True, check=True)
    return Image.open(io.BytesIO(made.stdout)).convert("RGB")


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika = Account.register(Path(SCRATCH) / "a" / "erika", url, server.store.create_invite(), "erika")
    max_ = Account.register(Path(SCRATCH) / "max", url, server.store.create_invite(), "max")
    cid = erika.start(["max"])
    max_.fetch(), erika.fetch()
    erika.send(cid, "Hallo"), max_.fetch(), max_.send(cid, "Hallo"), erika.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Statuskamera")
    app.register(None)
    app_module.DEFAULTS["erklaert"] = True
    win = app_module.Window(app, account=max_, folder=Path(SCRATCH) / "max")
    win.present()
    settle(0.8)

    def left():
        return [f.name for f in win.private_folder().iterdir() if f.suffix in (".mkv", ".mp4", ".png")]

    def camera():
        maker.camera.emit("clicked")
        until(lambda: win.status_camera is not None and win.status_camera.picture.get_paintable() is not None)
        return win.status_camera

    def write(text, font, ground, at=(0.5, 0.5)):
        """Through the editor's own buttons."""
        maker.mark.emit("clicked")
        until(lambda: getattr(maker, "markup", None) is not None and maker.markup.get_mapped())
        editor = maker.markup
        settle(0.5)
        editor.tool_buttons["text"].set_active(True)
        editor.colour_buttons[2].set_active(True)
        next(b for b in photo_view.children(editor.fonts) if b.value == dict(bilder.FONTS)[font]).set_active(True)
        next(b for b in photo_view.children(editor.grounds) if b.value == ground).set_active(True)
        wide, high = editor.drawing.picture.size
        editor.ask_text((wide * at[0], high * at[1]))
        dialog, entry = editor.text_dialog
        entry.set_text(text)
        dialog.emit("response", "ok")
        dialog.force_close()
        settle(0.5)
        return editor

    def finish(editor):
        before = maker.data
        editor.finish()
        until(lambda: maker.data is not before, 60)
        maker.markup = None
        settle(0.4)

    # a photo: looking has nothing to do with the microphone
    win.make_status()
    maker = win.status_maker
    settle(0.6)
    look = camera()
    assert look.camera.pipeline.get_by_name("mux") is None and look.photo.get_visible() and look.film.get_label() == "Video aufnehmen"
    settle(0.3)
    shot(win, "statuskamera-1-schauen.png")
    look.photo.emit("clicked")
    until(lambda: maker.data is not None)
    assert win.status_camera is None and look.camera.pipeline is None and maker.kind == "bild"
    assert Image.open(io.BytesIO(maker.data)).size == (1280, 720)
    settle(0.3)

    # words on it, in two fonts; and they can still be changed afterwards
    plain = maker.data
    editor = write("Grüße vom Meer", "Handschrift", "ohne", (0.5, 0.25))
    assert editor.fonts.get_mapped() and [b.get_child().get_label() for b in photo_view.children(editor.fonts)] == [n for n, _ in bilder.FONTS]
    editor.ask_text((640, 480))
    dialog, entry = editor.text_dialog
    entry.set_text("Heute")
    dialog.emit("response", "ok")
    dialog.force_close()
    next(b for b in photo_view.children(editor.fonts) if b.value == dict(bilder.FONTS)["Plakat"]).set_active(True)
    next(b for b in photo_view.children(editor.grounds) if b.value == "voll").set_active(True)
    settle(0.4)
    assert [(m.text, m.font, m.ground) for m in editor.drawing.marks] == [("Grüße vom Meer", "Caveat Bold", "ohne"), ("Heute", "Anton", "voll")]
    shot(editor, "statuskamera-2-texte.png")
    finish(editor)
    assert maker.data != plain and maker.plain == plain and len(maker.drawing.marks) == 2
    shot(win, "statuskamera-3-foto.png")
    maker.mark.emit("clicked")
    until(lambda: maker.markup is not None and maker.markup.get_mapped())
    editor, was = maker.markup, maker.data
    assert len(editor.drawing.marks) == 2, "noch einzeln änderbar"
    editor.take_hold(1)
    editor.remove()
    editor.close()
    settle(0.3)
    assert len(maker.drawing.marks) == 2 and maker.data == was, "Abbrechen lässt alles, wie es war"
    maker.markup = None
    maker.drop.emit("clicked")
    assert maker.data is None and maker.drawing is None and maker.camera.get_visible()

    # a clip: the microphone only now, it ends by itself at the limit
    look = camera()
    status_kamera.CLIP_S = 3
    look.film.emit("clicked")
    until(lambda: look.camera.seconds > 1.2)
    assert look.camera.recording and not look.photo.get_visible() and look.film.get_label() == "Beenden" and " von 0:03" in look.line.get_label(), look.line.get_label()
    shot(win, "statuskamera-4-aufnahme.png")
    until(lambda: maker.kind == "clip", 60)
    assert win.status_camera is None and look.camera.pipeline is None and 2.5 < maker.seconds < 3.8, maker.seconds
    assert not [f for f in left() if f.endswith(".mkv")], left()
    seen = frame(maker.data)
    assert seen.size == (1280, 720) and near(seen.getpixel((60, 200)), (255, 255, 255), 6) and near(seen.getpixel((690, 620)), (0, 0, 0), 6), ("Weiß bleibt weiß, Schwarz schwarz", seen.getpixel((60, 200)), seen.getpixel((690, 620)))

    # words on the clip: on every picture, and what other people get
    before = frame(maker.data, "1")
    editor = write("Ahoi 😀", "Schwungvoll", "voll")
    assert editor.film and "lupe" not in editor.tool_buttons and "zuschneiden" not in editor.tool_buttons
    shot(editor, "statuskamera-5-clip.png")
    wide, _high = bilder.half(editor.drawing.marks[0])
    finish(editor)
    settle(0.5)
    shot(win, "statuskamera-6-clip.png")
    edge = round(640 - wide + 8), 360
    for second in ("0", "1", "2"):
        assert near(frame(maker.data, second).getpixel(edge), RED), (second, frame(maker.data, second).getpixel(edge))
    assert near(frame(maker.data, "1").getpixel((60, 200)), before.getpixel((60, 200)))
    maker.publish()
    settle(0.8)
    if getattr(win, "audience_dialog", None):
        dialog, ways, _checks = win.audience_dialog
        ways["alle"].set_active(True)
        dialog.emit("response", "ok")
        dialog.force_close()
    until(lambda: win.status_maker is None, 40)
    erika.fetch()
    came = erika.open_status(max_.username, max_.my_statuses()[0]["id"])
    assert came["art"] == "clip" and near(frame(came["daten"], "1").getpixel(edge), RED)

    # a locked screen: camera off, back with it; closing the window: everything off, nothing left
    win.make_status()
    maker = win.status_maker
    settle(0.5)
    look = camera()
    win.screen_is(True)
    assert look.camera.pipeline is None and not look.film.get_sensitive()
    win.screen_is(False)
    assert look.camera.pipeline is not None and look.film.get_sensitive()
    look.film.emit("clicked")
    until(lambda: look.camera.seconds > 0.5)
    look.dialog.force_close()
    settle(0.5)
    assert look.camera.pipeline is None and win.status_camera is None and maker.data is None
    look = camera()
    look.camera.drop()
    look.no_camera()
    assert not look.film.get_sensitive() and "Keine Kamera" in look.line.get_label()
    look.dialog.force_close()
    maker.dialog.force_close()
    settle(0.5)
    assert left() == [], left()
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
