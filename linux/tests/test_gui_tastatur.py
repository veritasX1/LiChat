"""„Großer Text“ and the menus from the keyboard (Michelle, 27.12.2026): a real window with invented people."""
import os
import sys
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_gui_teilen import SCRATCH, Account, Adw, Gtk, Quiet, Threading, app_module, create_app, headless_only, picture, settle, walk  # noqa: E402,F401
import test_gui_teilen  # noqa: E402
from test_gui_lang import until  # noqa: E402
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

    # LiChat's own text size (9b3b15d0), on top of the system's, and back to it
    keys = {}
    for i in range(win.shortcuts.get_n_items()):
        shortcut = win.shortcuts.get_item(i)
        keys[shortcut.get_trigger().to_string()] = shortcut

    def hit(name):
        trigger = next(t for t in keys if name in t)
        keys[trigger].get_action().activate(Gtk.ShortcutActionFlags(0), win, None)
        settle(0.6)
    sizes = lambda: {mid: (p.get_width(), p.get_height()) for mid, p in win.bubble_of.items()}
    hit("<Control>plus")
    hit("<Control>plus")
    assert win.settings["schrift"] == 125 and settings.get_property("gtk-xft-dpi") == int(96 * 1024 * 1.25)
    assert all(h > before[mid][1] for mid, (_w, h) in sizes().items()), (before, sizes())
    assert win.notice.get_label() == "Schrift 125 %"
    picture(win, "text-strg-plus.png")
    win.text_system.set_double("text-scaling-factor", 1.5)
    settle(0.6)
    assert settings.get_property("gtk-xft-dpi") == int(96 * 1024 * 1.5 * 1.25), "„Großer Text“ zählt weiter mit"
    win.text_system.reset("text-scaling-factor")
    for _ in range(9):
        win.text_smaller()
    assert win.settings["schrift"] == 80
    hit("<Control>0")
    assert win.settings["schrift"] == 100
    settle(0.6)
    now = sizes()
    assert all(abs(h - before[mid][1]) <= 1 for mid, (_w, h) in now.items()), (before, now)

    # Strg+Alt+M, and Entf asks first
    hit("<Control><Alt>m")
    assert max_.chats[cid].get("stumm") and win.notice.get_label() == "Hinweise ausgeblendet"
    hit("<Control><Alt>m")
    assert not max_.chats[cid].get("stumm")
    mid, piece = list(win.bubble_of.items())[-1]
    stop = next(w for w in walk(piece) if w.get_focusable())
    for answer, gone in (("nein", False), ("ja", True)):
        assert press(stop, Gdk.KEY_Delete, none) and win.get_visible_dialog() is win.delete_dialog
        picture(win, "tastatur-loeschen.png")
        win.delete_dialog.emit("response", answer)
        win.delete_dialog.force_close()
        settle(1)
        assert bool(next(m for m in max_.chats[cid]["messages"] if m.get("mid") == mid).get("geloescht")) == gone

    # Strg+T and a number: the reaction at that place, once more takes it back; F10: the menu; Strg+W closes the window
    erika.fetch()
    erika.send(cid, "Bis morgen!")
    max_.fetch()
    win.show_conversation()
    settle(0.6)
    last = win.last_message(False)
    assert last["text"] == "Bis morgen!"
    mark = lambda: (max_.find_message(cid, last["mid"]).get("reaktionen") or {}).get("max")
    for key, wanted in ((Gdk.KEY_4, win.TAPBACKS[3]), (Gdk.KEY_KP_2, win.TAPBACKS[1]), (Gdk.KEY_2, None)):
        hit("<Control>t")
        menu = win.open_menu
        found = [menu.observe_controllers().get_item(k) for k in range(menu.observe_controllers().get_n_items())]
        assert any(isinstance(c, Gtk.EventControllerKey) and c.emit("key-pressed", key, 0, none) for c in found)
        until(lambda: mark() == wanted)
        settle(0.5)
        assert not menu.get_mapped()
    hit("F10")
    assert win.menu_button.get_popover().get_mapped()
    closed(win.menu_button.get_popover())
    hit("<Control>w")
    assert not win.get_visible(), "läuft im Hintergrund weiter"
    win.present()
    settle(0.6)

    # Strg+?: every shortcut of the window is in the list, and the list shows only what there is
    from lichat.kurzbefehle_view import KEYS
    hit("<Control>question")
    assert win.get_visible_dialog() is win.keys_dialog is not None
    settle(0.6)
    picture(win, "tastatur-uebersicht.png")
    caps = lambda: {w.get_label() for w in walk(win.keys_dialog) if isinstance(w, Gtk.Label) and isinstance(w.get_parent().get_parent(), Adw.ShortcutLabel) or
                    isinstance(w, Gtk.Label) and isinstance(w.get_parent(), Adw.ShortcutLabel)}
    assert {"Strg", "Umschalt", "Entf", "Leertaste"} <= caps() and not {"Ctrl", "Shift", "Delete", "Return", "Menu", "␣"} & caps(), caps()
    field = next(w for w in walk(win.keys_dialog) if isinstance(w, Gtk.Editable) and not isinstance(w, Gtk.Text))
    field.set_text("löschen")
    settle(0.8)
    picture(win, "tastatur-suche.png")
    assert not {"Ctrl", "Shift", "Delete", "Return", "Menu", "␣"} & caps(), caps()
    listed = " ".join(k for _t, entries in KEYS for _l, k in entries)
    for trigger in keys:
        first = trigger.split("|")[0].replace("<Shift><Control>", "<Control><Shift>").replace("<Control><Shift>ISO_Left_Tab", "<Control><Shift>Tab").replace("<Control>ISO_Left_Tab", "<Control>Tab")
        assert first in listed or first[:-1] == "<Control>" and first[-1].isdigit(), (trigger, listed)
    win.keys_dialog.force_close()
    settle(0.6)
    assert win.keys_dialog is None
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    if "--shots" in sys.argv:
        test_gui_teilen.SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1])
    main()
