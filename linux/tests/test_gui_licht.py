"""Card 9dc45951 on Ubuntu: „Lichtkopplung“ and „Morsen mit Licht“ in the real window. The cameras are those of test_funk.py: no real camera is
opened, no real screen blinks. Invented people. [--shots DIR]"""
import json
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from test_gui_farben import picture

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, funk, licht  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_funk import Sight  # noqa: E402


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
    erika.set_sound_on(True)
    max_.set_coupling_hints(False)            # nobody is waited for here: test_gui_hinweis.py
    licht.PAUSE_MS = 300
    sight = Sight()
    talk = funk.Talk(erika, cid, lambda t, busy: None, lambda news: None, lambda why: None, lambda job: job(), licht.Licht(sight.device(), lambda t: None, lambda on: None))
    here = sight.device()
    lit = []

    def eye(show, surface):
        blink, dark = here.blink, here.dark
        here.blink = lambda times, done: (surface(False), surface(True), lit.append(len(times)), blink(times, lambda e: (surface(None), done(e))))
        here.dark = lambda: (dark(), surface(None))
        return here
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Licht")
    app.register(None)
    (Path(SCRATCH) / "max" / "einstellungen.json").write_text(json.dumps({"erklaert": True}))
    win = app_module.Window(app, account=max_, folder=Path(SCRATCH) / "max")
    win.eye = eye
    win.present()
    settle(0.8)
    win.open_chat(cid)
    settle(0.5)
    win.talk_by_sound(way="licht")
    talk.open()
    settle(0.4)
    assert win.sound_note.get_label() == licht.READY
    picture(win, "licht-bereit.png")
    win.input.set_text("x" * 41)
    win.sound_send.emit("clicked")
    assert "Zu lang für Licht" in win.sound_note.get_label()
    win.input.set_text("Hallo")
    win.sound_send.emit("clicked")
    settle(0.6)
    assert not lit, "blinkt nicht ohne Bestätigung"
    assert "54 Sekunden" in win.light_ask.get_body() or "55 Sekunden" in win.light_ask.get_body(), win.light_ask.get_body()
    picture(win, "licht-frage.png")
    win.light_ask.emit("response", "nein")
    settle(0.2)
    assert not lit and win.input.get_text() == "Hallo"
    win.light_ask.emit("response", "ja")
    win.light_ask.force_close()
    until(lambda: win.sound_note.get_label() == "Angekommen.", 15)
    talk.send("Ja")
    until(lambda: any(m.get("text") == "Ja" for m in max_.chats[cid]["messages"]), 15)          # „Empfangen …“ is gone in a moment here
    until(lambda: win.sound_note.get_label() == licht.READY, 15)
    settle(0.4)
    assert [m["text"] for m in max_.chats[cid]["messages"] if m.get("text")] == ["Hallo", "Ja"]
    assert len([w for w in walk(win) if isinstance(w, Gtk.Label) and w.get_label() == "Per Licht" and w.has_css_class("lichat-forwarded")]) == 2          # at the messages; the bar has that name too
    picture(win, "licht-gespraech.png")
    win.leave_sound()
    settle(0.2)
    assert here.seen is None and not win.sound_send.get_visible()
    talk.close()

    popover = win.attachment_menu(win.attach_button)
    settle(0.6)
    picture(popover, "licht-menue.png")
    popover.popdown()
    settle(0.3)
    posted = []
    call = max_.server.call
    max_.server.call = lambda method, path, *a, **k: (posted.append(path) if method == "POST" else None, call(method, path, *a, **k))[1]
    win.talk_by_sound(way="morse")
    settle(0.5)
    win.input.set_text("Komme gleich")
    assert "Morst etwa" in win.morse_length.get_label(), win.morse_length.get_label()
    for event in (("licht", True), ("text", "S"), ("text", "O")):
        here.seen(event)
    texts = lambda: [(m["from"], m["text"]) for m in max_.chats[cid]["messages"] if m.get("morse") and not m.get("geloescht")]
    assert texts() == [("", "SO")]
    for event in (("text", "S"), ("text", " "), ("licht", False), ("licht", True), ("text", "T"), ("text", " "), ("text", "□"), ("licht", False), ("licht", True), ("text", "JA"), ("text", " "), ("text", "□"), ("licht", False)):
        here.seen(event)
    assert texts() == [("", "SOS"), ("", "JA")], "Einzelzeichen geben keine Blase"
    settle(0.4)
    picture(win, "morsen.png")
    before = len(lit)
    win.sound_send.emit("clicked")
    assert texts()[2:] == [("max", "Komme gleich")] and len(lit) > before and not win.input.get_text()
    settle(0.4)
    marks = [w.get_label() for w in walk(win) if isinstance(w, Gtk.Label) and w.get_label().startswith("Gemorst")]
    assert marks == ["Gemorst, unverschlüsselt · Absender nicht geprüft"] * 2 + ["Gemorst, unverschlüsselt"], marks
    until(lambda: win.sound_note.get_label() == licht.Morsen.READY, 15)
    here.blink = lambda times, done: None          # goes on for ever
    win.input.set_text("Ende")
    win.sound_send.emit("clicked")
    win.sound_talk.abort()
    settle(0.3)
    assert max_.chats[cid]["messages"][-1].get("abgebrochen") and here.seen is not None
    picture(win, "morsen-gespraech.png")
    win.resize(420, 560) if hasattr(win, "resize") else win.set_default_size(420, 560)
    settle(0.5)
    picture(win, "morsen-schmal.png")
    win.leave_sound()
    settle(0.4)
    max_.mark_read(cid)
    assert here.seen is None, "Kamera aus"
    assert not [p for p in posted if "nachrichten" in p or "messages" in p], posted
    assert max_.unread(cid) == 0
    class Room:          # no loudspeaker, no microphone
        tone, seen, done = True, None, None
        def look(self, _morse, seen, _failed): self.seen = seen
        def blink(self, times, done): self.seen, self.done = None, done
        def dark(self): self.done = None
        def stop(self): self.seen = None
    room = Room()
    win.morse_ear = lambda level: room
    win.talk_by_sound(way="morseton")
    settle(0.3)
    win.input.set_text("SOS")
    assert "Morst etwa 3 Sekunden" in win.morse_length.get_label(), win.morse_length.get_label()
    for event in (("licht", True), ("text", "J"), ("text", "A"), ("text", " ")):
        room.seen(event)
    assert texts()[-1] == ("", "JA") and "Morsezeichen erkannt" in win.sound_note.get_label()
    settle(0.3)
    picture(win, "morseton.png")
    win.sound_send.emit("clicked")
    assert room.done and room.seen is None and texts()[-1] == ("max", "SOS")
    settle(0.3)
    picture(win, "morseton-sendet.png")
    room.done(None)
    assert room.seen and win.sound_note.get_label() == "Hört zu …"
    win.leave_sound()
    assert room.seen is None
    lamp = app_module.Lamp(win, lambda: lamp.shine(None))
    lamp.say("Morst, noch 21 s.")
    lamp.shine(True)
    settle(0.5)
    assert lamp.window.has_css_class("lit")
    picture(lamp.window, "lampe.png")
    lamp.stop()
    assert lamp.window is None
    print("OK")


main()
