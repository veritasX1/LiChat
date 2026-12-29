"""The account is there but does not open right now: no start for a new one, it is tried again. Invented person, a server in this process."""
import os
import threading
from pathlib import Path
from unittest import mock
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, texts, until
from test_gui_fotos import shot

from gi.repository import Adw, GLib  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

SAID = "LiChat kann dein Konto gerade nicht öffnen"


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
    assert shown() and "Es ist noch da." in texts(window) and window.account is None
    shot(window, "nicht-offen.png")
    # nothing leads from here to a new account
    window.link_from_outside("lichat://einladung?server=http://127.0.0.1:1&code=ABCD")
    settle(0.3)
    assert shown()
    for wrong in (GLib.Error("Schlüsselbund"), OSError(13, "nicht lesbar"), MemoryError()):
        ring.wrong = wrong
        window.open_again.emit("clicked")
        settle(0.1)
        assert shown(), wrong
    ring.wrong, state = None, (folder / "state.bin").read_bytes()
    (folder / "state.bin").write_bytes(b"kaputt")
    window.open_again.emit("clicked")
    settle(0.1)
    assert shown()
    (folder / "state.bin").write_bytes(state)
    with mock.patch.object(ring, "create", side_effect=AssertionError("ein neuer Schlüssel")):
        window.open_again.emit("clicked")
        until(lambda: window.account is not None, 10)
        settle(0.3)
    assert not shown() and window.account.username == "erika" and ring.key == key
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
