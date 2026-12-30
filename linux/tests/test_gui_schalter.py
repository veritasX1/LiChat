"""The switches in the menu show what counts (e1a70e45): does turning one not work, that is said, and it goes back.
Invented people, a server in this process, only in an invisible session."""
import os
import threading
from pathlib import Path
from unittest import mock
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until

from gi.repository import Adw, GLib  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat.fehlertext import NO_ROOM  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

SWITCHES = {"lesebestaetigungen": "read_receipts", "tippanzeige": "typing_indicator", "kopplungshinweise": "coupling_hints", "anfragen": "requests_wanted"}


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    erika = Account.register(Path(SCRATCH) / "erika", f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), "erika")
    Adw.init()
    app_module.load_css()
    app_module.DEFAULTS["erklaert"] = True
    app = Adw.Application(application_id="de.example.LiChatSchalter")
    app.register()
    window = app_module.Window(app, account=erika, folder=erika.folder)
    window.present()
    settle(0.5)
    for name, field in SWITCHES.items():
        action, before = window.lookup_action(name), getattr(erika, field)
        shown = lambda: action.get_state().get_boolean()
        with mock.patch.object(erika, "save", side_effect=OSError(28, "No space left on device")):
            action.change_state(GLib.Variant.new_boolean(not before))
            until(lambda: window.notice.get_visible() and window.notice.get_label() == NO_ROOM, 10)
        assert (shown(), getattr(erika, field)) == (before, before), name
        window.show_notice(None)
        action.change_state(GLib.Variant.new_boolean(not before))
        until(lambda: getattr(erika, field) is not before, 10)
        settle(0.3)
        assert shown() is not before and getattr(Account(erika.folder), field) is not before, name
    # A device of mine the server does not name any more: asked, and closing it keeps it (715c1e55)
    erika.profiles["geraete_fehlen"] = {"a": {"seit": 1}}
    with mock.patch.object(erika, "remove_missing") as removed:
        window.ask_missing()
        settle(0.3)
        assert window.missing_dialog.get_heading() == "Hast du eines deiner Geräte abgemeldet?"
        window.missing_dialog.close()                                  # as Esc does
        until(lambda: not erika.missing_devices() and window.missing_dialog is None, 10)
        assert erika.profiles["geraete_fehlen"]["a"]["behalten"] and not removed.called
        removed.side_effect = lambda keys: [erika.profiles["geraete_fehlen"].pop(k) for k in keys]
        erika.profiles["geraete_fehlen"].update(b={"seit": 1}, c={"seit": 1})
        window.ask_missing()
        settle(0.3)
        assert window.missing_dialog.get_heading() == "Hast du mehrere deiner Geräte abgemeldet?"
        window.missing_dialog.emit("response", "entfernen")
        until(lambda: removed.called, 10)
        settle(0.3)
        removed.assert_called_once_with(["b", "c"])
        assert window.missing_dialog is None and set(erika.profiles["geraete_fehlen"]) == {"a"}
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
