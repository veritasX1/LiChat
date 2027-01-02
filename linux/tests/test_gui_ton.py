"""Card 327fac86 on Ubuntu: pairing by sound in the real windows. Loudspeaker and microphone are files – never the real ones.
Invented people, a server in this process, never a real screen – started like test_gui_lang.py. [--shots DIR]"""
import json
import os
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from test_gui_farben import picture

ROOM = str(Path(SCRATCH) / "raum.wav")
os.environ["LICHAT_LAUTSPRECHER"] = f"wavenc ! filesink location={ROOM}"
os.environ["LICHAT_MIKROFON"] = f"filesrc location={ROOM} ! wavparse ! identity sync=true"

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, ton  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def button(root, label):
    return next(w for w in walk(root) if isinstance(w, Gtk.Button) and w.get_label() == label)


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"), public="https://chat.example.org")
    server.store.set_who_invites("alle")
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    max_ = Account.register(Path(SCRATCH) / "max", url, server.store.create_invite(), "max")
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Ton")
    app.register(None)

    def window(name, account=None):
        folder = Path(SCRATCH) / name
        folder.mkdir(exist_ok=True)
        (folder / "einstellungen.json").write_text(json.dumps({"erklaert": True}))
        made = app_module.Window(app, account=account, folder=folder)
        made.present()
        settle(0.8)
        return made

    def play(tone):
        """A click, the sound to its end, silence behind it."""
        before = tone.button.get_label()
        assert not os.path.exists(ROOM), "vor dem Klick kommt kein Ton"
        tone.button.emit("clicked")
        until(lambda: tone.button.get_sensitive() and tone.button.get_label() != before, 30)
        assert tone.button.get_label().startswith("Noch einmal per Ton "), tone.note.get_label()
        size = os.path.getsize(ROOM)
        assert size > 96000, tone.note.get_label()
        import wave
        with wave.open(ROOM, "rb") as w:
            params, frames = w.getparams(), w.readframes(w.getnframes())
        with wave.open(ROOM, "wb") as w:
            w.setparams(params)
            w.writeframes(frames + bytes(params.framerate * params.nchannels * params.sampwidth))

    def hear(win):
        until(lambda: getattr(win, "heard_dialog", None) is not None, 40)
        settle(0.5)
        assert win.listen_ear.pipeline is None, "nach dem Treffer ist das Mikrofon zu"
        os.remove(ROOM)
        ask, win.heard_dialog = win.heard_dialog, None
        assert ask.get_default_response() == ask.get_close_response() == "nein"
        return ask

    # 1. An invitation, from Max to somebody new.
    host = window("max", max_)
    host.show_invite()
    until(lambda: host.invite_dialog[2].get_label(), 20)
    play(host.invite_tone)
    picture(host, "einladen.png")
    new = window("erika")
    new.show_invitation()
    button(new.get_content(), "Einladung per Ton empfangen").emit("clicked")
    settle(1)
    picture(new, "hoert.png")
    ask = hear(new)
    assert url.removeprefix("https://") in ask.get_body() and new.f_server.get_text() == "", "erst nach „Übernehmen“"
    picture(new, "einladung-gehoert.png")
    button(ask, "Übernehmen").emit("clicked")
    settle(0.5)
    assert new.f_server.get_text() == url and new.f_invite.get_text(), new.f_server.get_text()
    new.f_name.set_text("erika")
    new.sign_in()
    until(lambda: new.account is not None, 30)
    until(lambda: host.invite_came.get_visible(), 15)
    assert host.invite_came.get_label().startswith("erika hat sich"), host.invite_came.get_label()
    picture(host, "angemeldet.png")
    host.invite_dialog[0].force_close()
    settle(0.5)
    print("ok Einladung")

    # 2. A contact: first no, then yes – never verified.
    paul = window("paul", Account.register(Path(SCRATCH) / "paul", url, server.store.create_invite(), "paul"))
    for answer in ("Abbrechen", "Hinzufügen und schreiben"):
        host.show_my_code()
        settle(0.5)
        play(host.contact_tone)
        paul.listen("kontakt", paul, lambda link: paul.open_chat_with(lambda: paul.account.add_contact_link(link, seen=False)[0]))
        ask = hear(paul)
        assert "max" in ask.get_body()
        picture(paul, "kontakt-gehoert.png")
        button(ask, answer).emit("clicked")
        settle(1)
        if answer == "Abbrechen":
            assert "max" not in paul.account.contacts and not paul.account.chats
        next(d for d in [host.get_visible_dialog()] if d).force_close()
        settle(0.4)
    until(lambda: paul.current, 20)
    assert paul.account.contacts["max"]["verifiziert"] is False
    print("ok Kontakt")

    # 3. A new device; an invitation in between is not taken for one.
    second = window("max-neu")
    second.show_link_setup()
    settle(0.4)
    box = second.link_code.get_parent()
    next(w for w in walk(box) if isinstance(w, Gtk.Entry)).set_text(url)
    button(box, "Code anzeigen").emit("clicked")
    until(lambda: second.link_code.get_visible(), 20)
    play(second.link_tone)
    picture(second, "geraet-senden.png")
    paul.listen("kontakt", paul, lambda _l: (_ for _ in ()).throw(AssertionError("falsche Art angenommen")))
    until(lambda: "neues Gerät" in paul.listen_note.get_label(), 40)
    paul.listen_dialog.force_close()
    settle(0.5)
    assert paul.listen_ear.pipeline is None and getattr(paul, "heard_dialog", None) is None, "Abbrechen schließt das Mikrofon"
    host.show_devices()
    settle(0.4)
    host.link_dialog = None
    button(host.devices_dialog.get_extra_child(), "Per Ton empfangen").emit("clicked")
    button(hear(host), "Weiter").emit("clicked")
    until(lambda: host.link_dialog is not None, 30)
    settle(0.6)
    assert host.link_dialog.get_extra_child().get_label() == second.link_code.get_label(), "beide zeigen dieselbe Zahl"
    assert len(max_.my_devices()) == 1 and second.account is None
    button(host.link_dialog, "Ja, gleiche Zahl").emit("clicked")
    until(lambda: second.link_ok.get_visible(), 20)
    second.link_ok.emit("clicked")          # on the new one too
    until(lambda: second.account is not None, 40)
    print("ok Gerät")

    # 4. Again and again: the core's four places are given back. Nothing there: it ends by itself.
    ends = []
    ton.SOURCE = "audiotestsrc is-live=true wave=pink-noise"
    for _ in range(6):
        ear = ton.Listener()
        ear.start(lambda _l: None, ends.append)
        settle(0.2)
        ear.stop()
    assert not ends, ends
    ear = ton.Listener()
    ear.start(lambda _l: ends.append("gehört"), lambda e: ends.append(e), seconds=2)
    until(lambda: ends, 10)
    assert ends == [None] and ear.pipeline is None, ends
    ton.SOURCE = "gibtesnicht"
    ear.start(lambda _l: None, lambda e: ends.append(e))
    until(lambda: len(ends) == 2, 10)
    assert "Mikrofon" in ends[1]
    print("ok Ende von selbst")
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
