"""Very long texts in the window (198a12be). Invented people, a server in this process, only in an invisible session. --shots FOLDER: pictures."""
import os
import sys
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until
from test_gui_notizen import every, words

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, klartext, langtext  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat.notizen import NOTES  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


def shot(window, name):
    if SHOTS is None:
        return
    SHOTS.mkdir(parents=True, exist_ok=True)
    node, end = None, time.monotonic() + 5
    while node is None and time.monotonic() < end:
        settle(0.3)
        snapshot = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(window).snapshot(snapshot, window.get_width(), window.get_height())
        node = snapshot.to_node()
    window.get_native().get_renderer().render_texture(node, None).save_to_png(str(SHOTS / f"langtext-{name}.png"))


def button(window, label):
    return next((b for b in every(window, Gtk.Button) if b.get_label() == label and b.get_mapped()), None)


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, max_ = [Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("erika", "max")]
    cid = erika.start(["max"], "")
    max_.fetch()
    Adw.init()
    app_module.load_css()
    app_module.DEFAULTS["erklaert"] = True
    app = Adw.Application(application_id="de.example.LiChatLangtext")
    app.register()
    window = app_module.Window(app, account=erika, folder=erika.folder)
    window.present()
    settle(0.5)
    window.open_chat(cid)
    until(lambda: window.current == cid, 5)

    # too long: asked before anything happens, „Abbrechen“ leaves it in the field
    large = "Das ist ein langer Satz über das Wetter.\n" * 6000
    count = len(erika.chats[cid]["messages"])
    window.input.set_text(large)
    window.send()
    settle(0.5)
    dialog = window.get_visible_dialog()
    assert isinstance(dialog, Adw.AlertDialog) and "zu lang" in dialog.get_heading()
    assert len(erika.chats[cid]["messages"]) == count
    shot(window, "frage")
    dialog.emit("response", "abbrechen")
    dialog.force_close()
    settle(0.3)
    assert window.input.get_text().strip() == large.strip()

    # silent or later: a file would go at once and loudly, so none is offered
    window.send(silent=True)
    settle(0.3)
    assert window.get_visible_dialog() is None and window.input.get_text().strip() == large.strip()
    assert len(erika.chats[cid]["messages"]) == count

    # as a file: the very same text arrives
    erika.set_file_names(True)          # asked about elsewhere
    window.send()
    settle(0.5)
    dialog = window.get_visible_dialog()
    dialog.emit("response", "datei")
    dialog.force_close()
    until(lambda: len(erika.chats[cid]["messages"]) > count and erika.chats[cid]["messages"][-1].get("status") == "gesendet", 15)
    assert window.input.get_text() == "" and not window.staged
    max_.fetch()
    info = max_.chats[cid]["messages"][-1]["anhang"]
    there = Path(SCRATCH) / "da.txt"
    max_.fetch_shown(info, there, lambda *_: None)
    assert there.read_text() == large.strip()
    left = [str(p) for p in klartext.private().rglob("*.txt")]
    assert not left, f"unverschlüsselt liegen geblieben: {left}"

    # a long bubble: only its start, quickly, and the page with all of it
    words_ = "Ein Satz mit *fetten* Worten.\n" * 300 + "||Das Geheimnis|| und https://beispiel.test/ganz/hinten"
    long = words_ + "\nNoch eine Zeile über das Wetter." * 3500
    max_.send(cid, long)
    began = time.monotonic()
    erika.fetch()
    window.show_conversation()
    until(lambda: button(window, "Ganzen Text zeigen"), 10)
    settle(0.1)
    took = time.monotonic() - began
    print(f"{len(long)} Zeichen, zu sehen nach {took * 1000:.0f} ms")
    assert took < 2
    most = max(len(label.get_text()) for label in every(window.bubbles, Gtk.Label))          # without the markup
    assert most <= langtext.SHOWN, most
    shot(window, "blase")
    button(window, "Ganzen Text zeigen").emit("clicked")
    settle(0.8)
    dialog = window.get_visible_dialog()
    assert dialog.get_title() == "Ganzer Text"
    assert sum("fetten" in t for t in words(dialog)) >= 1
    shot(window, "seite")
    message = erika.chats[cid]["messages"][-1]
    labels = [b for b in every(dialog, Gtk.Label) if b.get_mapped() and "Geheimnis" in (b.get_label() or "")]
    if labels:
        assert 'fgalpha="1"' in labels[0].get_label()
    assert not window.spoiler_shown(message)
    dialog.force_close()
    settle(0.3)

    # a note may be as long as it likes
    window.open_notes()
    until(lambda: window.current == NOTES, 5)
    window.input.set_text(large)
    window.send()
    until(lambda: erika.chats[NOTES]["messages"] and erika.chats[NOTES]["messages"][-1]["text"] == large.strip(), 15)
    assert window.input.get_text() == ""
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
