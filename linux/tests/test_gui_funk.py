"""Card 9dc45951 on Ubuntu: „Bluetooth“ in the real window, the other side is an account in this process. The radio is the
air of test_funk.py. Invented people, never a real screen. [--shots DIR]"""
import json
import os
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

import gesagt
from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from test_gui_farben import picture

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, bluetooth, funk  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_funk import Air  # noqa: E402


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
    air = Air()
    bluetooth.Bluetooth = air.side
    talk = funk.Talk(erika, cid, lambda t, busy: None, lambda news: None, lambda why: None, lambda job: job(), air.side())
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Funk")
    app.register(None)
    (Path(SCRATCH) / "max" / "einstellungen.json").write_text(json.dumps({"erklaert": True}))
    win = app_module.Window(app, account=max_, folder=Path(SCRATCH) / "max")
    win.present()
    settle(0.8)
    win.open_chat(cid)
    settle(0.5)

    win.no_way("Keine Verbindung zum Server. LiChat versucht es gleich wieder.")
    settle(0.4)
    picture(win, "funk-angebot.png")
    next(w for w in walk(win.sound_offer) if isinstance(w, Gtk.Button) and w.get_label() == "Per Bluetooth").emit("clicked")
    settle(0.5)
    assert win.sound_talk.core and "Sucht" in win.sound_note.get_label() and not win.sound_offer.get_visible()
    picture(win, "funk-sucht.png")
    talk.open()
    air.meet()
    win.input.set_text("Hallo ohne Netz")
    assert win.sound_send.get_sensitive()
    win.sound_send.emit("clicked")
    until(lambda: win.sound_note.get_label() == "Angekommen.", 10)
    talk.send("Hallo zurück")
    until(lambda: "empfangen" in win.sound_note.get_label(), 10)
    settle(0.6)
    texts = [m["text"] for m in max_.chats[cid]["messages"] if m.get("text")]
    assert texts == ["Hallo ohne Netz", "Hallo zurück"], texts
    assert len([w for w in walk(win) if isinstance(w, Gtk.Label) and w.get_label() == "Per Bluetooth" and w.has_css_class("lichat-forwarded")]) == 2          # at the messages; the bar has that name too
    picture(win, "funk-gespraech.png")
    talk_here = win.sound_talk
    win.leave_sound()
    settle(0.3)
    assert talk_here.core is None and talk_here.carrier.core is None, "Funk aus"
    assert not win.sound_send.get_visible() and win.attach_button.get_visible()
    talk.close()
    print("OK")


main()
