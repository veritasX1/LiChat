"""The account is there but does not open right now: no start for a new one, it is tried again. Invented person, a server in this process."""
import os
import threading
from pathlib import Path
from unittest import mock
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, texts, until, walk
from test_gui_fotos import shot

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from lichat import app as app_module, fehlertext  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

SAID = "LiChat kann deinen Account gerade nicht öffnen"


class Ring:
    """A keyring in memory."""

    def __init__(self):
        self.key, self.wrong = None, None

    def create(self, _folder):
        self.key = os.urandom(32)
        return self.key

    def load(self, _folder):
        if isinstance(self.wrong, Exception):
            raise self.wrong
        return None if self.wrong == "gesperrt" else self.key


def labels(widget):
    return [w.get_label() for w in walk(widget) if isinstance(w, Gtk.Button)]


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    ring, folder = Ring(), Path(SCRATCH) / "erika"
    Account.register(folder, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), "erika", lambda: ring.create(folder))
    key = ring.key
    Adw.init()
    app_module.load_css()
    app_module.DEFAULTS["erklaert"] = True
    app = Adw.Application(application_id="de.example.LiChatNichtOffen")
    app.register()
    ring.wrong = "gesperrt"
    window = app_module.Window(app, folder=folder, key_store=ring)
    window.present()
    settle(0.4)
    shown = lambda: SAID in texts(window)
    assert shown() and "Er ist noch da." in texts(window) and window.account is None
    # why, and what helps (5c5a0aab), as something a screen reader says
    assert window.open_why.get_label() == fehlertext.RING and window.open_why.get_visible() and window.open_why.get_accessible_role() == Gtk.AccessibleRole.STATUS
    shot(window, "nicht-offen.png")
    # nothing leads from here to a new account
    window.link_from_outside("lichat://einladung?server=http://127.0.0.1:1&code=ABCD")
    settle(0.3)
    assert shown()
    for wrong in (GLib.Error("Schlüsselbund"), OSError(13, "nicht lesbar"), MemoryError()):
        ring.wrong = wrong
        window.open_again.emit("clicked")
        settle(0.1)
        assert shown() and window.open_why.get_label() == (fehlertext.MEMORY if isinstance(wrong, MemoryError) else fehlertext.RING), wrong
    ring.wrong, state = None, (folder / "state.bin").read_bytes()
    (folder / "state.bin").write_bytes(b"kaputt")
    window.open_again.emit("clicked")
    settle(0.1)
    assert shown() and window.open_why.get_label() == fehlertext.DAMAGED
    shot(window, "nicht-offen-datei.png")
    (folder / "state.bin").write_bytes(state)
    with mock.patch.object(ring, "create", side_effect=AssertionError("ein neuer Schlüssel")):
        window.open_again.emit("clicked")
        until(lambda: window.account is not None, 10)
        settle(0.3)
    assert not shown() and window.account.username == "erika" and ring.key == key
    # for good: a new start, asked before; the old one lies aside. Its Mastodon account can be used meanwhile.
    window.stop()
    ring.wrong, ring.moved = "gesperrt", []
    ring.hand_on = lambda _folder, target: ring.moved.append(target)
    with mock.patch.object(app_module.Window, "with_masto", lambda _w, lichat: lichat):
        again = app_module.Window(app, folder=folder, key_store=ring)
        again.present()
        settle(0.3)
        assert "Nur Mastodon öffnen" not in labels(again)
        again.ask_new_setup()
        settle(0.3)
        shot(again, "neu-einrichten.png")
        again.new_setup_dialog.close()
        settle(0.3)
        assert SAID in texts(again) and (folder / "account.json").exists() and not ring.moved
        ring.hand_on = mock.Mock(side_effect=PermissionError("gesperrt"))
        again.ask_new_setup()
        again.new_setup_dialog.emit("response", "ja")
        settle(0.2)
        assert "Das ging gerade nicht. Dein Account ist noch da." in texts(again) and (folder / "account.json").exists()
        ring.hand_on = lambda _folder, target: ring.moved.append(target)
        again.ask_new_setup()
        again.new_setup_dialog.emit("response", "ja")
        settle(0.3)
        assert "Willkommen bei LiChat" in texts(again) and not (folder / "account.json").exists()
        assert (ring.moved[0] / "account.json").exists()
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
