"""„Speicher …“ in the window (f208): the sum, the kinds, a tap on a conversation. Invented people, a server in this process, only in an invisible session."""
import os
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from test_gui_fotos import picture as photo, shot

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, belegt_view  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    make = lambda name, first: (lambda a: (a.set_name(first, "Mustermann"), a)[1])(Account.register(Path(SCRATCH) / name, url, server.store.create_invite(), name))
    max_, erika, lena = make("max", "Max"), make("erika", "Erika"), make("lena", "Lena <3")
    cid, other = max_.start(["erika"]), max_.start(["lena"])
    max_.send(other, "nur Text")
    max_.send_attachment(cid, photo("#4a8fd0"), "Garten.jpg", "image/jpeg", "bild")
    max_.send_attachment(cid, os.urandom(3_000_000), "Plan & Skizze.pdf", "application/pdf", "datei")
    max_.send_attachment(other, os.urandom(700_000), "Brief.pdf", "application/pdf", "datei")
    for one in (lena, erika):
        one.fetch()
        one.send(other if one is lena else cid, "Danke")          # now max knows the name
    max_.fetch()
    app_module.DEFAULTS["erklaert"] = True
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Belegt")
    app.register(None)
    win = app_module.Window(app, account=max_, folder=max_.folder)
    win.present()
    settle(0.8)
    labels = lambda: [w.get_label() for w in walk(win.space_dialog) if isinstance(w, Gtk.Label) and w.get_mapped()]
    win.activate_action("win.speicher", None)
    until(lambda: win.space_dialog is not None and belegt_view.ABOUT in labels())
    settle(0.5)
    said = labels()
    assert any("sind noch frei" in t for t in said) and {"Dateien", "Fotos", "Nachrichten", "2 Dateien", "1 Datei", "3,5 MB", "2,9 MB"} <= set(said), said
    assert "Videos" not in said, "nothing there, no row"
    rows = [w for w in walk(win.space_dialog) if isinstance(w, Adw.ActionRow) and w.get_activatable()]
    assert [r.get_title() for r in rows] == ["Erika Mustermann", "Lena &lt;3 Mustermann"], [r.get_title() for r in rows]
    shot(win, "belegt-1.png")
    opened = []
    win.show_media, media = lambda c: opened.append(c), win.show_media
    rows[0].emit("activated")
    settle(0.5)
    assert opened == [cid] and win.space_dialog is None
    win.show_media = media

    # closed while it still counts: nothing is drawn into a dialog that is gone
    win.show_space()
    win.space_dialog.force_close()
    settle(0.8)
    assert win.space_dialog is None
    win.stop()
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
