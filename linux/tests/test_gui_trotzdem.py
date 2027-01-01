"""„Trotzdem senden?“ (930e680d): place and camera do not come out of a file – asked first, before that nothing leaves.
Invented people and files, a server in this process, only in an invisible session. Pictures with --shots <folder>."""
import os
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until
from test_gui_fotos import BLUE, picture, shot, walk

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, max_ = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("erika", "max"))
    cid = erika.start(["max"])
    max_.fetch()
    Adw.init()
    app_module.load_css()
    app_module.DEFAULTS["erklaert"] = True
    app = Adw.Application(application_id="de.example.LiChatTrotzdem")
    app.register()
    window = app_module.Window(app, account=erika, folder=erika.folder)
    window.present()
    window.open_chat(cid)
    settle(0.5)

    def file(name, data):
        path = Path(SCRATCH) / name
        path.write_bytes(data)
        return path
    film = file("Urlaub Musterweg.mov", b"\0\0\0\x18ftypqt  " + os.urandom(5000))
    photo = file("IMG_20261229_142233.jpg", b"\xff\xd8\xff\xe0" + os.urandom(5000))
    sound = file("Geburtstag.mp3", b"ID3" + bytes(5000))
    good = file("gut.jpg", picture(BLUE))
    sent = lambda: [m["anhang"]["name"] for m in erika.chats[cid]["messages"] if m.get("anhang")]

    def question():
        until(lambda: isinstance(window.get_visible_dialog(), Adw.AlertDialog), 20)
        dialog = window.get_visible_dialog()
        assert dialog.get_heading() == f"Trotzdem an „{erika.title(cid)}“ senden?" and (dialog.get_default_response(), dialog.get_close_response()) == ("nicht", "nicht")
        assert (dialog.get_response_label("senden"), dialog.get_response_label("nicht")) == ("Trotzdem senden", "Nicht senden")
        return dialog

    def answer(dialog, what):
        if what is None:
            dialog.close()                                  # Escape
        else:
            next(b for b in walk(dialog) if isinstance(b, Gtk.Button) and b.get_label() == what).emit("clicked")
        until(lambda: window.get_visible_dialog() is not dialog, 10)

    # a sound file: at once in the question; no, Escape, yes
    for what, there in (("Nicht senden", []), (None, []), ("Trotzdem senden", ["Aufnahme.mp3"])):
        if not window.staged:
            window.send_attachment(sound)
            until(lambda: window.staged, 10)
        window.send_staged("")
        dialog = question()
        assert dialog.get_body() == "LiChat kann Ort, Kamera und Uhrzeit nicht sicher aus dieser Aufnahme entfernen." and sent() == []
        answer(dialog, what)
        until(lambda: sent() == there and not window.uploader.busy, 10)
        settle(0.5)
        assert sent() == there, (what, sent())

    # a photo nobody can read asks as soon as it is chosen; the good one beside it waits in the input
    window.stage_paths([photo, good])
    dialog = question()
    assert "diesem Foto" in dialog.get_body() and [s.name for s in window.staged] == ["gut.jpg"]
    shot(window, "trotzdem-foto.png")
    answer(dialog, "Trotzdem senden")
    until(lambda: sent() == ["Aufnahme.mp3", "Foto.jpg"], 10)

    # with a film: the good one goes, the film is asked about and keeps its words
    window.stage_paths([film])
    until(lambda: len(window.staged) == 2, 20)
    window.send_staged("vom See")
    dialog = question()
    assert "diesem Video" in dialog.get_body()
    assert sent() == ["Aufnahme.mp3", "Foto.jpg", "Foto.jpg"] and not any(m.get("text") == "vom See" for m in erika.chats[cid]["messages"])
    answer(dialog, "Trotzdem senden")
    until(lambda: sent()[-1] == "Video.mov" and erika.chats[cid]["messages"][-1]["text"] == "vom See", 10)
    until(lambda: not erika.uploads and not window.uploader.busy, 20)
    settle(0.5)

    # what arrives: the file as it was, and no word of its name
    max_.fetch()
    last = max_.chats[cid]["messages"][-1]
    assert max_.open_attachment(last["anhang"]) == film.read_bytes() and "Musterweg" not in repr(max_.chats[cid]["messages"])

    # handed on: asked again
    window.forward(cid, erika.chats[cid]["messages"][-1], cid)
    dialog = question()
    count = len(sent())
    answer(dialog, "Nicht senden")
    settle(0.5)
    assert len(sent()) == count
    window.forward(cid, erika.chats[cid]["messages"][-1], cid)
    answer(question(), "Trotzdem senden")
    until(lambda: len(sent()) == count + 1, 10)
    until(lambda: not erika.uploads and not window.uploader.busy, 20)

    # a film with a picture's ending is cleaned like any other: no question
    import subprocess
    named = Path(SCRATCH) / "urlaub.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=10:d=1", "-pix_fmt", "yuv420p", "-metadata", "location=+52.5200+013.4050/", str(named)], check=True, timeout=60)
    named = named.rename(named.with_suffix(".jpg"))
    window.set_staged([])
    window.stage_paths([named])
    until(lambda: len(window.staged) == 1, 20)
    assert window.staged[0].path == str(named) and window.staged[0].mime == "video/mp4" and not isinstance(window.get_visible_dialog(), Adw.AlertDialog)
    window.send_staged("")
    until(lambda: len(sent()) == count + 2 and sent()[-1] == "Video.mp4", 20)
    until(lambda: not erika.uploads and not window.uploader.busy, 20)
    max_.fetch()
    assert b"+52.5200" not in max_.open_attachment(max_.chats[cid]["messages"][-1]["anhang"])
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
