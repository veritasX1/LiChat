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

from lichat import app as app_module, fehlt  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat.fehlertext import NO_ROOM  # noqa: E402
from lichat.geraeteliste import ASIDE_FULL, LOOK_FIRST, MINE, UNCONFIRMED  # noqa: E402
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
    assert (first.get_heading(), first.get_body()) == ("Nicht bestätigtes Gerät", UNCONFIRMED) and "im Menü unter „Geräte“" in UNCONFIRMED
    assert not window.notice.get_visible()                             # nothing for people
    first.close()
    until(lambda: window.warning_dialog not in (None, first), 10)
    assert (window.warning_dialog.get_heading(), window.warning_dialog.get_body()) == ("Fremde Geräteliste", MINE)
    window.warning_dialog.close()
    until(lambda: window.warning_dialog is None and not erika.device_warnings(), 10)
    assert not Account(erika.folder).device_warnings()
    # Nothing comes in any more: said as long as it lasts, and the button leads to the question about the devices
    for text, asks in ((ASIDE_FULL, False), (LOOK_FIRST, True)):
        with mock.patch.object(erika, "_aside_full", return_value=True), mock.patch.object(erika, "_full_text", return_value=text), mock.patch.object(window, "ask_mine") as asked:
            erika._full_read = False
            window.tell([{"chat": None, "problem": text, "geraete_hinweis": True}])
            settle(0.3)
            dialog = window.warning_dialog
            assert (dialog.get_heading(), dialog.get_body(), dialog.has_response("geraete")) == ("Keine neuen Nachrichten", text, asks)
            if asks:
                dialog.emit("response", "geraete")
            else:
                dialog.close()
            until(lambda: window.warning_dialog is None and not erika.device_warnings(), 10)
            assert asked.called == asks
    window.tell([{"chat": None, "problem": "Der Verlauf ist zu groß für eine Übertragung", "zeigen": True}])
    assert window.notice.get_visible() and "zu groß" in window.notice.get_label()
    window.show_notice(None)
    listed = [{"device": "a", "since": 1, "this": True, "name": "", "bestaetigt": True}, {"device": "b", "since": 1, "this": False, "name": "", "bestaetigt": False}]
    with mock.patch.object(erika, "my_devices", return_value=listed):
        window.show_devices()
        labels = lambda: [w.get_label() for w in walk(window) if isinstance(w, Gtk.Label)]
        until(lambda: labels().count("Nicht bestätigt") == 1, 10)
        out = next(w for w in walk(window) if isinstance(w, Gtk.Button) and w.get_label() == "Abmelden" and w.get_mapped())
        out.emit("clicked")
        assert out.get_label() == "Wirklich abmelden?" and "Es bekommt nichts Neues mehr. Was schon darauf ist, bleibt dort lesbar." in labels(), labels()
        settle(0.3)
    settle(0.5)
    picture("geraete-nicht-bestaetigt.png")
    # Something missing on this computer: said, and the command to copy; once, however often it is said
    window.get_visible_dialog().force_close()
    settle(0.3)
    for text in fehlt.HELP:
        window.show_notice(text)
        window.show_notice(text)
        shown = window.offered
        assert shown.get_body().startswith(text) and fehlt.HELP[text][2] in labels(), labels()
        settle(0.5)
        picture(f"fehlt-{'ffmpeg' if text == fehlt.FFMPEG else 'funk'}.png")
        shown.close()
        until(lambda: window.offered is None, 10)
    window.show_notice("Etwas anderes")
    assert window.offered is None
    print("ALLES OK", flush=True)
    os._exit(0)


def picture(name):
    window = next(w for w in Gtk.Window.list_toplevels() if w.get_mapped() and isinstance(w, Gtk.ApplicationWindow))
    if "--shots" in sys.argv:
        shown = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(window).snapshot(shown, window.get_width(), window.get_height())
        folder = Path(sys.argv[sys.argv.index("--shots") + 1])
        window.get_native().get_renderer().render_texture(shown.to_node(), None).save_to_png(str(folder / name))


if __name__ == "__main__":
    main()
