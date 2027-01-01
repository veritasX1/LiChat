"""The switches in the menu show what counts (e1a70e45): does turning one not work, that is said, and it goes back.
Invented people, a server in this process, only in an invisible session."""
import os
import sys
import threading
from pathlib import Path
from unittest import mock
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat.fehlertext import NO_ROOM  # noqa: E402
from lichat.geraeteliste import MINE, UNCONFIRMED  # noqa: E402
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
    # A device nobody confirmed, a list not of my devices: said until it is closed, one after the other
    erika.profiles.update(geraete_unbestaetigt_offen=["AAAA"], liste_fremd=5)
    window.tell([{"chat": None, "problem": UNCONFIRMED, "geraete_hinweis": True}, {"chat": None, "problem": "unbekanntes Paket"}])
    settle(0.3)
    first = window.warning_dialog
    assert (first.get_heading(), first.get_body()) == ("Nicht bestätigtes Gerät", UNCONFIRMED) and "„Meine Geräte“" in UNCONFIRMED
    assert not window.notice.get_visible()                             # nothing for people
    first.close()
    until(lambda: window.warning_dialog not in (None, first), 10)
    assert (window.warning_dialog.get_heading(), window.warning_dialog.get_body()) == ("Fremde Geräteliste", MINE)
    window.warning_dialog.close()
    until(lambda: window.warning_dialog is None and not erika.device_warnings(), 10)
    assert not Account(erika.folder).device_warnings()
    window.tell([{"chat": None, "problem": "Der Verlauf ist zu groß für eine Übertragung", "zeigen": True}])
    assert window.notice.get_visible() and "zu groß" in window.notice.get_label()
    window.show_notice(None)
    listed = [{"device": "a", "since": 1, "this": True, "name": "", "bestaetigt": True}, {"device": "b", "since": 1, "this": False, "name": "", "bestaetigt": False}]
    with mock.patch.object(erika, "my_devices", return_value=listed):
        window.show_devices()
        labels = lambda: [w.get_label() for w in walk(window) if isinstance(w, Gtk.Label)]
        until(lambda: labels().count("Nicht bestätigt") == 1, 10)
    settle(0.5)
    if "--shots" in sys.argv:
        shown = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(window).snapshot(shown, window.get_width(), window.get_height())
        folder = Path(sys.argv[sys.argv.index("--shots") + 1])
        window.get_native().get_renderer().render_texture(shown.to_node(), None).save_to_png(str(folder / "geraete-nicht-bestaetigt.png"))
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
