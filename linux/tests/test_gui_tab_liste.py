"""Tab goes past the list of conversations, it does not open one after the other (Michelle, 31.12.2026): a real window, invented people."""
import os
import sys
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gi.repository import Gdk, Gio, GLib  # noqa: E402

from test_gui_teilen import SCRATCH, Account, Adw, Gtk, Quiet, Threading, app_module, create_app, headless_only, settle  # noqa: E402


def keyboard(win):
    """Real keys, only ever in the invisible session: what Tab does to the list cannot be seen by moving the focus from within."""
    assert os.environ["XDG_RUNTIME_DIR"].startswith("/dev/shm/")
    bus, name = Gio.bus_get_sync(Gio.BusType.SESSION), "org.gnome.Mutter.RemoteDesktop"
    session = bus.call_sync(name, "/org/gnome/Mutter/RemoteDesktop", name, "CreateSession", None, None, 0, -1, None).unpack()[0]

    def send(method, value=None):
        bus.call_sync(name, session, name + ".Session", method, value, None, 0, -1, None)

    def press(key, shift=False, ctrl=False):
        keys = [Gdk.KEY_Shift_L] * shift + [Gdk.KEY_Control_L] * ctrl + [key]
        for k, down in [(k, True) for k in keys] + [(k, False) for k in keys[::-1]]:
            send("NotifyKeyboardKeysym", GLib.Variant("(ub)", (k, down)))
            settle(0.05)
        settle(0.3)
    send("Start")
    settle(0.5)
    if not Gtk.Window.is_active(win):
        press(Gdk.KEY_Escape)                  # GNOME begins with the overview, and the keys are its own
        settle(1)
    assert Gtk.Window.is_active(win), "das Fenster bekommt keine Tasten"
    return press


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    names = ("max", "erika", "erika", "bernd")
    max_, *others = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in names)
    chats = [max_.chat_with(n) for n in names[1:]]
    for other, cid in zip(others, chats):
        max_.send(cid, "Hallo")
        other.fetch()
        other.send(cid, f"Hier ist {other.username}")
        max_.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatTabListe")
    app.register()
    win = app_module.Window(app, account=max_, folder=max_.folder)
    win.is_active = lambda: True             # the invisible session gives it no focus, and only what is looked at is read
    win.present()
    settle(1)
    while dialog := win.get_visible_dialog():             # what LiChat asks at the first start
        dialog.force_close()
        settle(0.5)
    middle = win.list.get_row_at_index(1).cid
    win.open_chat(middle)
    settle(1.5)
    unread = {c: max_.unread(c) for c in chats}
    assert sum(map(bool, unread.values())) == 2 and not unread[middle], unread

    press = keyboard(win)
    in_list = lambda: isinstance(win.get_focus(), Gtk.ListBoxRow) and win.get_focus().is_ancestor(win.list)
    for shift in (False, True):
        win.list.get_selected_row().grab_focus()
        settle(0.3)
        ways = 0
        for _ in range(40):
            was = in_list()
            press(Gdk.KEY_Tab, shift)
            assert win.current == middle, "Tab hat ein anderes Gespräch geöffnet"
            assert not (was and in_list()), "Tab bleibt in der Liste"
            ways += in_list()
            if in_list():
                assert win.get_focus().cid == middle, "Tab kommt zu einem anderen Gespräch als dem offenen"
                break
        assert ways, "die Liste ist mit Tab nicht zu erreichen"
    assert {c: max_.unread(c) for c in chats} == unread, "Tab hat etwas als gelesen gemeldet"
    # the arrow keys still go from one to the next
    below = win.list.get_row_at_index(2).cid
    press(Gdk.KEY_Down)
    assert win.current == below != middle, "Pfeil nach unten"
    # 5a2f1570: opened to write – the next key is for the input, in the right conversation
    writing = lambda: win.get_focus() is win.input.view
    assert in_list() and not writing(), "die Pfeiltasten bleiben in der Liste"
    press(Gdk.KEY_Return)
    assert writing(), win.get_focus()
    press(Gdk.KEY_x)
    assert win.input.get_text() == "x" and win.current == below
    win.list.get_row_at_index(0).grab_focus()
    win.list.emit("row-activated", win.list.get_row_at_index(0))          # what a click ends with
    settle(0.3)
    assert writing(), win.get_focus()
    win.search.grab_focus()
    press(Gdk.KEY_Tab, ctrl=True)
    assert writing(), ("Strg+Tab", win.get_focus())
    dialog = Adw.AlertDialog(heading="Frage")
    dialog.add_response("ja", "Ja")
    dialog.present(win)
    settle(0.5)
    win.open_chat(middle)
    settle(0.5)
    assert not writing(), "ein offener Dialog behält die Tasten"
    dialog.force_close()
    win.destroy()
    print("ALLES OK")


if __name__ == "__main__":
    main()
