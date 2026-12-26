"""Card 9794eef5 on Ubuntu: „Rundruf“ in the real window. The tones go to another listener in this process, no loudspeaker sounds. Invented people, never a real screen. [--shots DIR]"""
import json
import os
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from test_gui_farben import picture

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, lichat_core, rundruf  # noqa: E402
from lichat.account import CALLS, Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_funk import CallBus, Hall  # noqa: E402


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    max_ = Account.register(Path(SCRATCH) / "max", url, server.store.create_invite(), "max")
    erika = Account.register(Path(SCRATCH) / "erika", url, server.store.create_invite(), "erika")
    cid = max_.start(["erika"])
    for _ in range(2):
        erika.fetch(), max_.fetch()
    sides = Hall()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Ruf")
    app.register(None)
    (Path(SCRATCH) / "max" / "einstellungen.json").write_text(json.dumps({"erklaert": True}))
    win = app_module.Window(app, account=max_, folder=Path(SCRATCH) / "max")
    win.present()
    settle(0.8)
    win.activate_action("win.rundruf", None)
    settle(0.6)
    assert win.current == CALLS and win.input_line.get_visible() and not win.info.get_visible() and not win.mic.get_visible()
    picture(win, "ruf-leer.png")
    menu = win.attachment_menu(win.attach_button)
    settle(0.4)
    names = [w.get_label() for w in walk(menu) if isinstance(w, Gtk.Label) and w.get_label()]
    assert names == ["Rundruf per Bluetooth", "Für alle in der Nähe", "Rundruf mit Tönen", "Für alle hörbar", "Morsen mit Licht", "Für alle sichtbar", "Morsen mit Ton", "Für alle hörbar"], names
    picture(menu.get_child(), "ruf-menue.png")
    menu.popdown()
    win.input.set_text("Ohne Weg")
    win.send()
    settle(0.3)
    assert win.plus_menu.get_visible() and win.input.get_text() == "Ohne Weg", "erst den Weg wählen"
    win.plus_menu.popdown()

    here, there = sides.side(), sides.side()
    real = rundruf.Toene
    rundruf.Toene = lambda level: real(level, here, here)
    heard = lichat_core.Rundruf(True)
    got = []
    there.start(got.extend, None, None, ear=heard)
    win.talk_by_sound(way="ruf-ton")
    win.input.set_text("x" * 200)
    settle(0.2)
    assert win.morse_length.get_visible() and "höchstens 132" in win.morse_length.get_label()
    win.sound_send.emit("clicked")
    assert win.input.get_text() == "x" * 200 and not got
    win.input.set_text("Wer kommt mit zum Grillen?")
    settle(0.3)
    picture(win, "ruf-ton.png")
    win.sound_send.emit("clicked")
    until(lambda: win.sound_note.get_label().startswith("Gerufen"), 10)
    assert ("ruf", "Wer kommt mit zum Grillen?") in got, got
    there.play(lichat_core.Rundruf.klang(lichat_core.Rundruf(False).senden("Ich bringe Salat mit", 5)), lambda _e: None)
    until(lambda: len(max_.chats[CALLS]["messages"]) == 2, 5)
    settle(0.5)
    marks = [w.get_label() for w in walk(win.bubbles) if isinstance(w, Gtk.Label)]
    assert "Rundruf mit Tönen, unverschlüsselt" in marks and "Rundruf mit Tönen, unverschlüsselt · Absender nicht geprüft" in marks, marks
    picture(win, "ruf-gespraech.png")
    win.leave_sound()
    assert here.ear is None

    bus = CallBus({"/org/bluez/hci0/dev_a": lichat_core.Rundruf(False).senden("Hallo per Funk", 6)})
    funk = rundruf.Funk
    rundruf.Funk = lambda: funk(bus)
    win.talk_by_sound(way="ruf-funk")
    until(lambda: len(max_.chats[CALLS]["messages"]) == 3, 5)
    settle(0.4)
    picture(win, "ruf-funk.png")
    win.leave_sound()
    assert not bus.signals and win.input.placeholder.get_label() == "LiChat"
    print("OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
