"""„Großer Text“ and the menus from the keyboard (Michelle, 27.12.2026): a real window with invented people."""
import os
import sys
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_gui_teilen import SCRATCH, Account, Adw, Gtk, Quiet, Threading, app_module, create_app, headless_only, picture, settle, walk  # noqa: E402,F401
import test_gui_teilen  # noqa: E402
from gi.repository import Gdk  # noqa: E402
from lichat.sticker_view import reachable  # noqa: E402


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    max_, erika = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("max", "erika"))
    cid = max_.chat_with("erika")
    max_.send(cid, "Hallo Erika, wie war dein Tag am See?")
    erika.fetch()
    erika.send(cid, "Sehr schön, danke!")
    max_.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatTastatur")
    app.register()
    win = app_module.Window(app, account=max_, folder=max_.folder)
    win.present()
    win.open_chat(cid)
    settle(1.5)

    def press(widget, key, state):
        """The key as GTK brings it: from the window down to the widget that has the focus."""
        widget.grab_focus()
        settle(0.2)
        assert win.get_focus() is widget, (widget, win.get_focus(), widget.get_mapped())
        focus, way = win.get_focus(), []
        while focus is not None:
            way.insert(0, focus)
            focus = focus.get_parent()
        for w in way:
            found = w.observe_controllers()
            for c in [found.get_item(k) for k in range(found.get_n_items())]:
                if isinstance(c, Gtk.EventControllerKey) and c.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE \
                        and c.emit("key-pressed", key, 0, state):
                    settle(0.6)
                    return True
        return False

    def closed(popover):
        popover.popdown()
        settle(0.5)

    dialog = win.get_visible_dialog()
    if dialog is not None:
        dialog.force_close()            # „Nachrichten auch bei geschlossenem Fenster“, asked once
        settle(0.6)
    none, shift = Gdk.ModifierType(0), Gdk.ModifierType.SHIFT_MASK
    for mid, piece in list(win.bubble_of.items()):
        assert reachable(piece), "Tab stops at every message"
        stop = next(w for w in walk(piece) if w.get_focusable())
        for key, state in ((Gdk.KEY_Menu, none), (Gdk.KEY_F10, shift)):
            win.open_menu = None
            assert press(stop, key, state)
            assert win.open_menu.get_mapped() and win.open_menu.get_parent() is piece
            assert win.get_focus().is_ancestor(win.open_menu), "the arrows and Return go on in the menu"
            closed(win.open_menu)
        assert not press(stop, Gdk.KEY_F10, none), "F10 alone is not ours"
    row = win.list.get_row_at_index(0)
    assert press(row, Gdk.KEY_Menu, none) and win.row_menu.get_mapped() and win.row_menu.get_parent() is row
    closed(win.row_menu)

    # the buttons in LiChat's blue, whatever Ubuntu's accent colour is
    assert win.get_style_context().lookup_color("accent_bg_color")[1].to_string() == win.get_style_context().lookup_color("lc_mine")[1].to_string()

    # „Großer Text“ while LiChat is open, and back
    settings = Gtk.Settings.get_default()
    before = {mid: (p.get_width(), p.get_height()) for mid, p in win.bubble_of.items()}
    picture(win, "text-100.png")
    for part in (1.25, 1.5, 2):
        settings.set_property("gtk-xft-dpi", int(96 * 1024 * part))
        settle(1)
        for mid, p in win.bubble_of.items():
            label = p.get_first_child()
            need = label.get_layout().get_pixel_size()
            assert p.get_height() > before[mid][1] and p.get_height() >= need[1] and p.get_width() >= need[0], (part, before[mid], p.get_width(), p.get_height(), need)
        assert win.get_width() <= 1400
        picture(win, f"text-{int(part * 100)}.png")
    settings.set_property("gtk-xft-dpi", 96 * 1024)
    settle(1)
    assert {mid: (p.get_width(), p.get_height()) for mid, p in win.bubble_of.items()} == before
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    if "--shots" in sys.argv:
        test_gui_teilen.SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1])
    main()
