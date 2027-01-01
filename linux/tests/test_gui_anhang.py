"""Card a7f06566 on Ubuntu: a large file comes down and goes up in the window – how far, „Abbrechen“, a tap goes on from there, and texts are
not held up. Invented people, a server in this process, never a real screen. [--shots DIR]"""
import json
import os
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until
from test_gui_farben import picture

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, datei  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server import app as server_app  # noqa: E402

MB = 1 << 20


def inside(widget, kind, wanted=lambda w: True):
    found, child = [], widget.get_first_child()
    while child:
        if isinstance(child, kind) and wanted(child):
            found.append(child)
        found += inside(child, kind, wanted)
        child = child.get_next_sibling()
    return found


def main():
    headless_only()
    server = server_app.create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    max_, erika = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("max", "erika"))
    max_.set_name("Max", "Mustermann"), erika.set_name("Erika", "Mustermann")
    max_.set_file_names(True), erika.set_file_names(True)
    cid = max_.start(["erika"])
    for _ in range(3):
        erika.fetch(), max_.fetch()
    film = Path(SCRATCH) / "Messung.bin"
    with open(film, "wb") as out:
        for _ in range(48):
            out.write(os.urandom(MB))
    want = datei.digest_of(film)
    max_.send_attachment(cid, film, "Messung.bin", "application/octet-stream", "datei")

    slow, sent = threading.Event(), []
    slow.set()
    whole = server_app.Raw.__iter__

    def slowly(self):
        for piece in whole(self):
            sent.append(len(piece))
            if slow.is_set():
                time.sleep(0.03)
            yield piece
    server_app.Raw.__iter__ = slowly
    launched = []

    class Launcher:
        new = staticmethod(lambda file: launched.append(file.get_path()) or Launcher())
        launch = lambda *_: None
    app_module.Gtk.FileLauncher = Launcher

    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatAnhang")
    app.register(None)
    app.send_notification = lambda *_: None
    (erika.folder / "einstellungen.json").write_text(json.dumps({"erklaert": True}))
    win = app_module.Window(app, account=erika, folder=erika.folder)
    win.present()
    settle(0.5)
    win.open_chat(cid)
    labels = lambda text: inside(win, Gtk.Label, lambda w: text in w.get_label())
    button = lambda text: next(iter(inside(win, Gtk.Button, lambda b: b.get_label() == text and b.get_mapped())), None)
    bars = lambda: inside(win, Gtk.ProgressBar, lambda b: b.get_mapped() and b.get_width() >= 100)
    tap = lambda: next(b for b in inside(win, Gtk.Button) if b.has_css_class("lichat-attachment")).emit("clicked")
    until(lambda: labels("Messung.bin"), 15)
    assert labels("48,0 MB")

    # Down: a bar, in numbers too, „Abbrechen“
    tap()
    until(lambda: labels(" von 48,0 MB") and bars() and bars()[0].get_fraction() > 0.2, 20)
    assert "geladen" in bars()[0].get_tooltip_text()
    tap()                            # impatient: no second download
    picture(win, "anhang-laden.png")
    button("Abbrechen").emit("clicked")
    until(lambda: not bars(), 10)
    assert not launched and not win.notice.get_visible()
    part = next(p for p in (erika.folder / "anhaenge").iterdir() if p.suffix == ".teil").stat().st_size
    assert part > 8 * MB, part
    settle(0.5)
    sent.clear()
    slow.clear()
    tap()
    until(lambda: launched, 20)
    assert sum(sent) == 48 * MB + 28 - part, "only what was missing"
    assert datei.digest_of(launched[0]) == want
    until(lambda: not bars(), 10)

    # Up: a large one beside everything else – a text written meanwhile is there first
    real = erika.server._raw

    def raw(method, path, data, *args, **more):
        if method == "PUT" and "/teil" in path:
            time.sleep(0.8)
        return real(method, path, data, *args, **more)
    erika.server._raw = raw
    win.send_attachment(film)
    until(lambda: win.staged, 20)
    win.send()
    until(lambda: bars() and "gesendet" in bars()[0].get_tooltip_text() and bars()[0].get_fraction() > 0.1, 20)
    assert win.uploader is not None and not win.uploader.busy, "photos have their thread"
    win.input.set_text("Kommt gleich")
    win.send()
    until(lambda: any(m.get("text") == "Kommt gleich" and m.get("status") == "gesendet" for m in erika.chats[cid]["messages"]), 5)
    assert erika.uploads, "the file is still on its way"
    picture(win, "anhang-senden.png")
    until(lambda: not erika.uploads and not bars(), 30)
    max_.fetch()
    got = [m["anhang"] for m in max_.chats[cid]["messages"] if m.get("anhang")][-1]
    assert datei.digest_of(max_.open_into(got, Path(SCRATCH) / "da")) == want

    # Stopped on the way up: the bubble goes
    count = len(erika.chats[cid]["messages"])
    win.send_attachment(film)
    until(lambda: win.staged, 20)
    win.send()
    until(lambda: button("Abbrechen"), 20)
    button("Abbrechen").emit("clicked")
    until(lambda: len(erika.chats[cid]["messages"]) == count and not bars(), 20)
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
