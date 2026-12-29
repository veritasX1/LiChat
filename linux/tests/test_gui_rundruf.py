"""Card 9794eef5 on Ubuntu: „Rundruf“ in the real window. The tones go to another listener in this process, no loudspeaker sounds. Invented people, never a real screen. [--shots DIR]"""
import json
import os
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
import gesagt
from test_gui_farben import picture

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, bluetooth, lichat_core, rundruf  # noqa: E402
from lichat.account import CALLS, Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_funk import CallBus, Hall  # noqa: E402


class Eye:
    """A camera that sees nothing."""
    look = blink = lambda *_: None
    dark = stop = lambda _self: None


class Speaker:
    """The same side of the hall, but silencing it does not close its ear."""

    def __init__(self, side):
        self.play = side.play

    def stop(self): pass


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
    assert names == ["Zuhören und rufen", "Töne, Morsen und Bluetooth zugleich", "Morsen mit Licht", "Für alle sichtbar"], names
    picture(menu.get_child(), "ruf-menue.png")
    menu.popdown()

    here, there = sides.side(), sides.side()
    bus = CallBus({"/org/bluez/hci0/dev_a": lichat_core.Rundruf(False).senden("Hallo per Funk", 6)})
    win.call_carriers = lambda level, on: [rundruf.Toene(level, Speaker(here), here), rundruf.Funk(bus, call_s=1.5)]
    heard = rundruf.Kern(True)
    got = []
    there.start(got.extend, None, None, ear=heard)
    assert win.call_button.get_visible() and win.call_button.get_label() == "Zuhören" and here.ear is None, "noch hört niemand"
    win.input.set_text("Wer kommt mit zum Grillen?")
    win.send()
    settle(0.4)
    assert here.ear and win.input.get_text() == "Wer kommt mit zum Grillen?" and not got, "erst zuhören und sagen, wie lange es dauert"
    assert not win.call_button.get_visible() and not win.attach_button.get_visible()
    until(lambda: any(m["text"] == "Hallo per Funk" for m in max_.chats[CALLS]["messages"]), 5)

    def ways():
        model = win.call_choice.get_model()
        return [model.get_string(i) for i in range(model.get_n_items())]
    assert ways() == ["Töne", "Morsen", "Bluetooth", "Alle Wege"], ways()
    assert win.morse_length.get_label().startswith("Dauert etwa") and win.sound_send.get_sensitive()
    win.input.set_text("x" * 133)
    settle(0.2)
    assert "höchstens 132" in win.morse_length.get_label() and not win.sound_send.get_sensitive()
    win.input.set_text("Wer kommt mit zum Grillen?")
    win.call_choice.set_selected(3)
    settle(0.3)
    assert win.settings["rundrufweg"] == "alle" and "Morsen" in win.morse_length.get_label() and "Bluetooth 30 s" in win.morse_length.get_label()
    picture(win, "ruf-bereit.png")
    win.set_default_size(660, 600)
    settle(0.4)
    picture(win, "ruf-schmal.png")

    win.sound_send.emit("clicked")
    settle(0.3)
    stop = next(w for w in walk(win.sound_bar) if isinstance(w, Gtk.Button) and w.get_label() == "Rundruf abbrechen")
    assert stop.get_visible() and not win.call_line.get_visible() and not win.sound_send.get_sensitive() and win.input.get_text() == ""
    picture(win, "ruf-laeuft.png")
    until(lambda: win.sound_note.get_label().startswith("Gerufen"), 10)
    assert ("ruf", "Wer kommt mit zum Grillen?") in got and any(e[0] == "text" for e in got), got
    assert not stop.get_visible() and win.call_line.get_visible()
    win.input.set_text("Doch nicht")
    win.sound_send.emit("clicked")
    settle(0.1)
    stop.emit("clicked")
    settle(0.2)
    assert max_.chats[CALLS]["messages"][-1]["abgebrochen"] and win.sound_note.get_label().startswith("Abgebrochen")

    there.play(lichat_core.Rundruf.klang(lichat_core.Rundruf(False).senden("Ich bringe Salat mit", 5)), lambda _e: None)
    there.play(lichat_core.morse_klang(lichat_core.morse_zeiten("BIN DABEI")), lambda _e: None)
    until(lambda: any("DABEI" in m["text"].upper() for m in max_.chats[CALLS]["messages"]), 5)
    settle(0.6)
    marks = [w.get_label() for w in walk(win.bubbles) if isinstance(w, Gtk.Label)]
    for mark in ("Rundruf mit Tönen, unverschlüsselt · Absender nicht geprüft", "Gemorst, unverschlüsselt · Absender nicht geprüft",
                 "Rundruf per Bluetooth, unverschlüsselt · Absender nicht geprüft", "Rundruf auf allen Wegen, unverschlüsselt", "Rundruf auf allen Wegen, unverschlüsselt, abgebrochen"):
        assert mark in marks, (mark, marks)
    picture(win, "ruf-gespraech.png")

    # light: from there back to listening
    win.eye = lambda _show, _surface: Eye()
    next(w for w in walk(win.call_line) if isinstance(w, Gtk.Button) and w.get_label() == "Licht …").emit("clicked")
    settle(0.3)
    assert here.ear is None and win.sound_talk.__class__.__name__ == "Morsen"
    next(w for w in walk(win.sound_bar) if isinstance(w, Gtk.Button) and w.get_label() == "Fertig").emit("clicked")
    settle(0.3)
    assert here.ear and isinstance(win.sound_talk, rundruf.Ruf)
    settle(1.5)          # the bus still has the call by Bluetooth: opened again, it stands there once (Michelle 28.12.)
    assert sum(m["text"] == "Hallo per Funk" for m in max_.chats[CALLS]["messages"]) == 1

    # Bluetooth is switched off: the others go on, and the bar says so
    win.sound_talk.carriers[1]._fail(bluetooth.OFF)
    settle(0.3)
    assert ways() == ["Töne", "Morsen", "Alle Wege"] and win.call_without.get_label().startswith("Ohne Bluetooth: Es ist ausgeschaltet")
    assert win.settings["rundrufweg"] == "alle"
    picture(win, "ruf-ohne.png")
    win.sound_talk._lost(win.sound_talk.carriers[0], "Das Mikrofon ist wieder aus.")
    settle(0.3)
    assert win.sound_again.get_visible() and not win.call_line.get_visible() and here.ear is None
    win.sound_again.emit("clicked")
    until(lambda: here.ear and "Bluetooth" in ways(), 5)
    win.open_chat(cid)
    settle(0.4)
    assert [m["text"] for m in max_.chats[CALLS]["messages"]].count("Hallo per Funk") == 1, "derselbe Ruf nur einmal, auch nach dem Wiederöffnen"
    assert here.ear is None and not bus.signals and win.input.placeholder.get_label() == "LiChat" and not win.call_button.get_visible(), "verlassen heißt aus"
    print("OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
