"""Card 6c9e0340 on Ubuntu: linking with the number to compare, both sides in the real window – the other side is the core.
Invented people, a server in this process, never a real screen – started like test_gui_lang.py. [--shots DIR]"""
import json
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from test_gui_farben import picture

from gi.repository import Adw, Gtk

from lichat import app as app_module
from lichat.account import Account, LiChatError
from lichat_server.app import create_app


def aside(job):
    """The other device, in its own thread: a dict that gets „result“ or „error“."""
    out = {}

    def run():
        try:
            out["result"] = job()
        except LiChatError as e:
            out["error"] = str(e)
    threading.Thread(target=run, daemon=True).start()
    return out


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, max_ = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("erika", "max"))
    cid = max_.start(["erika"])
    max_.send(cid, "Vor dem Koppeln geschrieben")
    erika.fetch()

    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Koppeln")
    app.register(None)

    # Existing device: this window. First „Nicht verbinden“, then „Verbinden“.
    folder = Path(SCRATCH) / "erika"
    (folder / "einstellungen.json").write_text(json.dumps({"erklaert": True}))
    window = app_module.Window(app, account=erika, folder=folder)
    window.present()
    settle(1)
    for answer in ("nein", "ja"):
        new = Account.link_open(url)
        other = Path(SCRATCH) / f"neu-{answer}"
        shown = []

        def join():
            shown.append(new.agree(20, 0.05))
            return Account.link_finish(other, new, "Test", None, wait=20, poll=0.05)
        far = aside(join)
        window.show_devices()
        entry = next(w for w in walk(window.devices_dialog.get_extra_child()) if isinstance(w, Gtk.Entry))
        entry.set_text(new.code)
        window.link_dialog = None
        entry.emit("activate")
        until(lambda: window.link_dialog is not None, 20)
        settle(0.6)
        assert window.link_dialog.get_extra_child().get_label() == shown[0]
        assert window.link_dialog.get_default_response() == window.link_dialog.get_close_response() == "nein"
        picture(window, f"bestaetigen-{answer}.png")
        assert len(erika.my_devices()) == 1 and not far, "vor der Antwort ist nichts verbunden"
        label = "Verbinden" if answer == "ja" else "Nicht verbinden"
        next(w for w in walk(window.link_dialog) if isinstance(w, Gtk.Button) and w.get_label() == label).emit("clicked")
        until(lambda: far, 20)
        if answer == "nein":
            assert "error" in far and not (other / "account.json").exists() and len(erika.my_devices()) == 1, far
        else:
            until(lambda: len(erika.my_devices()) == 2, 20)
            tablet = far["result"]
            until(lambda: (tablet.fetch(), "Vor dem Koppeln geschrieben" in [m.get("text") for m in tablet.chats.get(cid, {"messages": []})["messages"]])[1], 20)
        settle(1)
        window.devices_dialog.force_close()
        settle(0.5)
    print("ok vorhandenes Gerät")

    # New device: a second window; the core of max_ is the existing one.
    fresh = Path(SCRATCH) / "max-ubuntu"
    second = app_module.Window(app, account=None, folder=fresh)
    second.present()
    settle(0.6)
    second.show_link_setup()
    settle(0.4)
    box = second.link_code.get_parent()
    next(w for w in walk(box) if isinstance(w, Gtk.Entry)).set_text(url)
    next(w for w in walk(box) if isinstance(w, Gtk.Button) and w.get_label() == "Code anzeigen").emit("clicked")
    until(lambda: second.link_code.get_visible(), 20)
    # refused first: said plainly, and a new code is one click away
    code = second.link_code.get_label()
    far = aside(lambda: max_.request_link(code, 20, 0.05))
    until(lambda: far, 20)
    max_.reject_link(far["result"])
    until(lambda: second.link_note.get_label() == Account.LINK_REJECTED, 20)
    picture(second, "neu-abgelehnt.png")
    assert not second.link_code.get_visible()
    next(w for w in walk(box) if isinstance(w, Gtk.Button) and w.get_label() == "Neuen Code anzeigen").emit("clicked")
    until(lambda: second.link_code.get_visible() and second.link_code.get_label() != code, 20)
    code = second.link_code.get_label()
    far = aside(lambda: max_.request_link(code, 20, 0.05))
    until(lambda: far, 20)
    request = far["result"]
    until(lambda: second.link_code.get_label() == request["number"], 20)
    settle(0.3)
    assert "Konto: max" in second.link_note.get_label() and second.account is None
    picture(second, "neu-zahl.png")
    far = aside(lambda: max_.confirm_link(request, 20, 0.05))
    until(lambda: far and second.account is not None, 30)
    assert far["result"] == second.account.device_id and len(max_.my_devices()) == 2
    print("ok neues Gerät")
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    import os
    os._exit(0)
