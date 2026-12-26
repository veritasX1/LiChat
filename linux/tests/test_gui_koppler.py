"""Card f0e9923d on Ubuntu: „Per Ton“ in the real window, the other side is an account in this process. Loudspeaker and
microphone are the room of test_koppler.py. Invented people, never a real screen. [--shots DIR]"""
import json
import os
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from test_gui_farben import picture

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, koppler, ton  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_koppler import Room  # noqa: E402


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
    room = Room()
    sides = {}
    ton.Player = lambda: sides.setdefault("max", room.side())
    ton.Listener = lambda: sides.setdefault("max", room.side())
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Koppler")
    app.register(None)
    (Path(SCRATCH) / "max" / "einstellungen.json").write_text(json.dumps({"erklaert": True}))
    win = app_module.Window(app, account=max_, folder=Path(SCRATCH) / "max")
    win.present()
    settle(0.8)
    win.open_chat(cid)
    settle(0.5)

    def entries():
        menu = win.attachment_menu(win.mic)
        settle(0.4)
        found = {w.get_label(): w for w in walk(menu) if isinstance(w, Gtk.Label)}
        return menu, found
    menu, found = entries()
    assert "Akustikkopplung" in found, "ab Werk angeboten"
    menu.popdown()
    win.no_way("Server: gerade beschäftigt (503)")
    assert not win.sound_offer.get_visible()
    win.no_way("Keine Verbindung zum Server. LiChat versucht es gleich wieder.")
    settle(0.4)
    assert win.sound_offer.get_mapped() and "erika" in win.sound_offer_text.get_label() and getattr(win, "sound_bar", None) is None
    picture(win, "koppler-angebot.png")
    win.lookup_action("koppler").change_state(app_module.GLib.Variant.new_boolean(False))
    until(lambda: not win.sound_offer.get_visible(), 10)
    menu, found = entries()
    assert "Akustikkopplung" not in found
    menu.popdown()
    win.lookup_action("koppler").change_state(app_module.GLib.Variant.new_boolean(True))
    until(lambda: win.sound_offer.get_visible(), 10)
    win.fetched([])
    assert not win.sound_offer.get_visible()
    menu, found = entries()
    assert "Akustikkopplung" in found
    picture(win, "koppler-menue.png")
    found["Akustikkopplung"].get_ancestor(Gtk.Button).emit("clicked")
    settle(0.8)
    assert not room.played, "Öffnen macht keinen Ton"
    picture(win, "koppler-offen.png")

    side = room.side()
    got = []
    other = koppler.Talk(erika, cid, lambda *_: None, got.extend, lambda *_: None, lambda job: job(), player=side, ear=side)
    other.open()
    assert win.sound_send.get_mapped() and not win.attach_button.get_visible() and not win.mic.get_visible() and win.input_line.get_visible()
    win.input.set_text("x" * 301)
    win.send()
    assert "Zu lang" in win.sound_note.get_label() and not room.played and win.input.get_text(), "bleibt stehen"
    win.input.set_text("Lautlos")
    win.send(silent=True)
    assert "nur über das Netz" in win.sound_note.get_label() and win.input.get_text() == "Lautlos"
    win.input.set_text("Treffen wir uns um acht?")
    win.sound_send.emit("clicked")
    until(lambda: win.sound_note.get_label() == "Angekommen.", 20)
    assert [n["text"] for n in got] == ["Treffen wir uns um acht?"] and win.input.get_text() == ""
    other.send("Ja, am Bahnhof!")
    def bubbles():
        return [w.get_label() for w in walk(win.bubbles) if isinstance(w, Gtk.Label)]
    until(lambda: "Ja, am Bahnhof!" in bubbles(), 20)
    assert win.sound_bar.get_mapped() and win.input_line.get_visible() and "Treffen wir uns um acht?" in bubbles(), "der Verlauf bleibt zu sehen"
    until(lambda: not win.sound_talk.busy, 20)
    picture(win, "koppler-empfangen.png")
    win.sound_talk._ended("Zwei Minuten Ruhe")
    assert win.sound_again.get_visible() and sides["max"].core is None
    win.sound_again.emit("clicked")
    until(lambda: win.sound_note.get_label() == "Hört zu …", 5)
    assert not win.sound_again.get_visible() and sides["max"].core is not None
    win.input.set_text("angefangen")
    button = next(w for w in walk(win.sound_bar) if isinstance(w, Gtk.Button) and w.get_label() == "Fertig")
    button.emit("clicked")
    assert win.sound_bar is None and win.input_line.get_visible() and win.input.get_text() == "angefangen"
    settle(0.6)
    assert win.sound_talk.core is None and sides["max"].core is None, "zu heißt zu"
    marks = [w for w in walk(win) if isinstance(w, Gtk.Label) and w.get_label() == "∿ Akustikkopplung"]
    assert len(marks) == 2, len(marks)
    picture(win, "koppler-verlauf.png")
    win.talk_by_sound()
    settle(0.3)
    assert win.input.get_text() == "angefangen" and win.sound_bar.get_mapped() and win.sound_talk.core is not None
    win.start_composing()
    settle(0.3)
    assert win.sound_bar is None and win.sound_talk.core is None and max_.draft(cid) == "angefangen", "ein anderes Fenster beendet es"
    win.current, win.composing = cid, False
    win.show_conversation()
    assert win.attach_button.get_visible() and not win.sound_send.get_visible()
    win.talk_by_sound()
    win.start_reply(max_.chats[cid]["messages"][-1])
    assert win.sound_bar is None and win.reply_to, "eine Antwort geht über das Netz"
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
