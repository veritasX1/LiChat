"""Requests on Ubuntu (8cfc426b, step 6): the line above the list, the dialog with annehmen/löschen/blockieren, asking somebody by
address, the switch in the menu. Invented people, two servers in this process. Started like test_gui_lang.py; [--shots <folder>]"""
import os
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_gui_teilen import picture, walk  # noqa: E402


def texts(root):
    return [w.get_label() for w in walk(root) if isinstance(w, Gtk.Label)]


def press(root, label):
    next(w for w in walk(root) if isinstance(w, Gtk.Button) and w.get_label() == label).emit("clicked")
    settle(1.5)


def main():
    headless_only()
    apps, https = {}, {}
    for address in ("example.org", "example.net"):
        https[address] = make_server("127.0.0.1", 0, lambda e, s, a=address: apps[a](e, s), handler_class=Quiet, server_class=Threading)
        threading.Thread(target=https[address].serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    places = " ".join(f"{a}=http://127.0.0.1:{h.server_port}" for a, h in https.items())
    for address in https:
        apps[address] = create_app(str(Path(SCRATCH) / address), address=address, federation={"LICHAT_VERBUND": "alle", "LICHAT_VERBUND_TESTZIELE": places})

    def person(address, name, first):
        account = Account.register(Path(SCRATCH) / name, f"http://127.0.0.1:{https[address].server_port}", apps[address].store.create_invite(), name)
        account.set_name(first, "Mustermann")
        account.fetch()
        return account
    max_ = person("example.net", "max.mustermann", "Max")
    asking = [person("example.org", f"{n.lower()}.mustermann", n) for n in ("Erika", "Moritz", "Paula")]
    for account in asking:
        account.ask_to_write("max.mustermann@example.net")
        time.sleep(0.5)
    max_.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatAnfragen")
    app.register()
    win = app_module.Window(app, account=max_, folder=max_.folder)
    win.present()
    settle(1)
    if win.get_visible_dialog():          # the first start's question about the background
        win.get_visible_dialog().force_close()
        settle(0.5)
    assert win.requests_button.get_visible() and win.requests_button.get_label() == "3 Anfragen"
    picture(win, "liste.png")
    win.requests_button.emit("clicked")
    settle(1)
    dialog = win.requests_dialog
    settle(1)
    shown = texts(dialog)
    assert "Erika Mustermann" in shown and "erika.mustermann@example.org" in shown, shown
    dialog.queue_resize(), win.queue_draw()
    settle(2)
    picture(win, "anfragen.png")
    press(dialog, "Löschen")
    assert "erika.mustermann@example.org" not in texts(dialog) and win.requests_button.get_label() == "2 Anfragen"
    press(dialog, "Blockieren")
    assert "moritz.mustermann@example.org" in max_.blocked and win.requests_button.get_label() == "1 Anfrage"
    press(dialog, "Annehmen")
    settle(1.5)
    assert win.current and max_.person_of(win.current) == "paula.mustermann@example.org", win.notice.get_label()
    assert not win.requests_button.get_visible()
    picture(win, "angenommen.png")
    # asking somebody myself
    win.start_composing()
    win.to_entry.set_text("niemand@example.org")
    win.input.set_text("Hallo!")
    win.send()
    settle(2)
    assert win.ask_dialog.get_heading() == "Anfrage senden?" and "niemand@example.org" in win.ask_dialog.get_body()
    picture(win, "fragen.png")
    win.ask_dialog.emit("response", "ja")
    win.ask_dialog.force_close()
    settle(2)
    assert win.notice.get_label().startswith("Anfrage gesendet."), win.notice.get_label()
    assert win.input.get_text() == "Hallo!"
    picture(win, "gefragt.png")
    # the switch
    labels = [win.main_menu.get_item_attribute_value(i, "label").get_string() for i in range(win.main_menu.get_n_items())]
    assert labels[labels.index("Tipp-Anzeige senden") + 1] == "Anfragen von anderen Servern annehmen", labels
    win.lookup_action("anfragen").change_state(GLib.Variant.new_boolean(False))
    settle(1)
    assert max_.server.call("GET", "/v1/anfragen")["offen"] is False
    max_.set_requests_wanted(True)
    # none from a whole server, and again
    late = [person("example.org", f"{n.lower()}.mustermann", n) for n in ("Lena", "Jonas")]
    for account in late:
        account.ask_to_write("max.mustermann@example.net")
        time.sleep(0.5)
    max_.fetch()
    win.lookup_action("anfragenliste").activate(None)
    settle(2)
    dialog = win.requests_dialog
    assert any(isinstance(w, Gtk.Button) and w.get_label() == "Alle 2 von example.org löschen" for w in walk(dialog))
    dialog.queue_resize(), win.queue_draw()
    settle(2)
    picture(win, "server.png")
    press(dialog, "Keine Anfragen mehr von example.org")
    assert max_.request_blocks == ["example.org"] and "Keine Anfragen von example.org" in texts(dialog), texts(dialog)
    settle(1)
    picture(win, "gesperrt.png")
    press(dialog, "example.org wieder zulassen")
    assert max_.request_blocks == [] and "Keine Anfragen von example.org" not in texts(dialog)
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
