"""Card d5424131 on Ubuntu: one settings window with the groups and names of the phone, backup and devices in sight, funk and other nets on a page of
their own, a search that knows „Backup“. Invented people, a server in this process."""
import os
import sys
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle
from test_gui_teilen import walk

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, einstellungen_view  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


def until(what, seconds=10):
    end = time.time() + seconds
    while not what():
        assert time.time() < end, "nicht eingetreten"
        settle(0.1)


def picture(win, name):
    if SHOTS is None:
        return
    settle(0.6)
    snap = Gtk.Snapshot()
    Gtk.WidgetPaintable(widget=win).snapshot(snap, win.get_width(), win.get_height())
    win.get_renderer().render_texture(snap.to_node(), None).save_to_png(str(SHOTS / name))


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    max_, erika = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("max", "erika"))
    max_.send(max_.chat_with("erika"), "Hallo Erika")
    Adw.init()
    app_module.load_css()
    app_module.DEFAULTS["erklaert"] = True
    app = Adw.Application(application_id="de.example.LiChatEinstellungen")
    app.register()
    win = app_module.Window(app, account=max_, folder=max_.folder, separate=True)
    win.set_default_size(980, 760)
    win.present()
    settle(1)

    # the menu is short; the settings are its first entry
    small = win.menu_button.get_menu_model()
    said = [small.get_item_attribute_value(i, "label", None).get_string() for i in range(small.get_n_items())]
    assert said == ["Einstellungen …", "Rundruf an alle, die zuhören …", "Tastaturkurzbefehle", "Über LiChat", "LiChat beenden"], said
    win.activate_action("win.einstellungen", None)
    settle(0.6)
    dialog = win.settings_dialog

    def rows(root=None):
        return {r.action: r for r in walk(root or dialog.hold) if getattr(r, "action", None)}
    # everything LiChat offers is there exactly once: here or on the page of the other nets
    here, below = rows(), rows(dialog.below)
    offered = set(win.settings_there()) - set(einstellungen_view.IN_MENU)
    assert set(here) | set(below) == offered and not set(here) & set(below), (offered - set(here) - set(below), set(here) & set(below))
    assert {"koppler", "funkgeraet", "kopplungshinweise", "mastodon"} <= set(below)
    order = [a for a in here]
    assert order[:7] == ["name", "bild", "vorschau", "toene", "geraete", "sicherung", "darstellung"] and order[-1] == "kontoloeschen", order
    picture(win, "d54-einstellungen.png")
    page = next(w for w in walk(dialog.hold) if isinstance(w, Gtk.ScrolledWindow))
    for action in ("geraete", "sicherung"):               # in sight without scrolling
        fine, box = here[action].compute_bounds(page)
        assert fine and box.get_y() + box.get_height() <= page.get_height(), (action, box.get_y(), page.get_height())

    # a switch works both ways
    assert not here["lesebestaetigungen"].get_active()
    here["lesebestaetigungen"].set_active(True)
    until(lambda: max_.read_receipts)
    assert here["lesebestaetigungen"].get_active()
    before = here["fotos_hoch"].get_active()
    win.lookup_action("fotos_hoch").activate(None)
    settle(0.2)
    assert here["fotos_hoch"].get_active() == win.settings["fotos_hoch"] == (not before)
    here["behalten"].set_selected(0)
    settle(0.2)
    assert max_.stickers.index()["behalten"] == "tag"

    # what opens more lies over it; closed again, the settings are still there
    here["geraete"].emit("activated")
    settle(0.5)
    assert win.devices_dialog.get_mapped() and win.devices_dialog.get_heading() == "Geräte"
    win.devices_dialog.force_close()
    settle(0.4)
    assert win.settings_dialog is dialog and dialog.get_mapped()

    # the other nets
    next(w for w in walk(dialog.hold) if isinstance(w, Adw.ActionRow) and w.get_title() == einstellungen_view.OTHER).emit("activated")
    settle(0.6)
    assert dialog.pages.get_visible_page().get_tag() == "andere"
    picture(win, "d54-andere-netze.png")
    dialog.pages.pop()
    settle(0.5)

    # the search
    dialog.search.set_text("Backup")
    until(lambda: list(rows()) == ["sicherung"])
    picture(win, "d54-suche.png")
    dialog.search.set_text("funkgeraet")
    until(lambda: list(rows()) == ["koppler", "funkgeraet"])          # „Ohne Netz“ has that word too, as on the phone
    dialog.search.set_text("Fingerabdruck")               # only on the phone
    until(lambda: not rows() and any(isinstance(w, Gtk.Label) and w.get_label() == "Nichts gefunden" for w in walk(dialog.hold)))
    dialog.search.set_text("")
    until(lambda: "sicherung" in rows() and len(rows()) > 10)

    # an entry comes while it is open
    max_.block("erika")
    win.show_blocked_item()
    until(lambda: "blockierte" in rows())
    dialog.close()
    until(lambda: win.settings_dialog is None)
    win.show_settings()
    settle(0.3)
    win.show_main()                        # the window is built anew: they go
    until(lambda: win.settings_dialog is None)
    win.stop()
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
