"""Card 321eebee on Ubuntu: „Meshtastic“ in the real window, the other side is an account in this process, the radios are those
of funkgeraet.py. Invented people, never a real screen. [--shots DIR]"""
import json
import os
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
import gesagt
from test_gui_farben import picture

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, funk, mesh  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from funkgeraet import Radio  # noqa: E402


def main():
    headless_only()
    gesagt.said_before()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    max_ = Account.register(Path(SCRATCH) / "max", url, server.store.create_invite(), "max")
    erika = Account.register(Path(SCRATCH) / "erika", url, server.store.create_invite(), "erika")
    cid = max_.start(["erika"])
    for _ in range(2):
        erika.fetch(), max_.fetch()
    erika.set_sound_on(True)
    air = []
    radios = [Radio(air), Radio(air)]
    talk = funk.Talk(erika, cid, lambda t, busy: None, lambda news: None, lambda why: None, lambda job: job(), mesh.Mesh(radios[1].where, lambda t: None))
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Mesh")
    app.register(None)
    (Path(SCRATCH) / "max" / "einstellungen.json").write_text(json.dumps({"erklaert": True}))
    win = app_module.Window(app, account=max_, folder=Path(SCRATCH) / "max")
    win.present()
    settle(0.8)
    win.open_chat(cid)
    settle(0.5)

    menu = win.attachment_menu(win.attach_button)
    names = [w.get_label() for w in walk(menu) if isinstance(w, Gtk.Label)]
    menu.popdown()
    assert "Per Funkgerät" not in names, "ohne Funkgerät nicht angeboten"
    win.show_radio()
    settle(0.4)
    assert win.radio_choices[""].get_active()
    win.radio_address.set_text(radios[0].where)
    settle(0.5)
    picture(win.radio_address.get_parent(), "mesh-wahl.png")
    win.radio_dialog.emit("response", "ja")
    win.radio_dialog.force_close()
    settle(0.4)
    assert win.settings["funkgeraet"] == radios[0].where
    menu = win.attachment_menu(win.attach_button)
    settle(0.4)
    names = [w.get_label() for w in walk(menu) if isinstance(w, Gtk.Label)]
    assert "Per Funkgerät" in names and "Kilometerweit, verschlüsselt" in names, names
    picture(menu.get_child(), "mesh-menue.png")
    menu.popdown()
    win.talk_by_sound(way="mesh")
    talk.open()
    until(lambda: win.sound_note.get_label().startswith("Bereit") and talk.epoch is not None, 10)
    win.input.set_text("Hallo über Funk")
    settle(0.3)
    picture(win, "mesh.png")
    win.sound_send.emit("clicked")
    until(lambda: win.sound_note.get_label() == "Angekommen.", 10)
    talk.send("Hallo zurück")
    until(lambda: any(m["text"] == "Hallo zurück" for m in max_.chats[cid]["messages"]), 10)
    settle(0.5)
    marks = [w.get_label() for w in walk(win.bubbles) if isinstance(w, Gtk.Label)]
    assert marks.count("Per Funkgerät") == 2, marks
    picture(win, "mesh-gespraech.png")
    win.leave_sound()
    until(lambda: radios[0].client is None, 5)
    talk.close()
    print("OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
