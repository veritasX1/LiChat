"""Messages that vanish, in the window (f145, 8725fd42): the setting, the clock, that they go – also their quotes, photos and a notification.
Invented people, a server in this process, only in an invisible session. [--shots <folder>]"""
import io
import os
import threading
import time
import types
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until
from test_gui_fotos import picture as photo, shot, walk

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, verschwinden  # noqa: E402
from lichat.account import NO_WAY, Account, LiChatError  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

HOUR = 3600


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def person(first):
        account = Account.register(Path(SCRATCH) / first, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), f"{first.lower()}.mustermann")
        account.set_name(first, "Mustermann")
        return account
    me, max_, lena = everybody = [person(n) for n in ("Erika", "Max", "Lena")]
    max_.set_file_names(True)

    def round_trip():
        for _ in range(3):
            for account in everybody:
                account.fetch()
    two = me.start([max_.username])
    lenas = me.start([lena.username])
    group = me.start([max_.username, lena.username], "Kegeln")
    round_trip()
    max_.send(two, "Vorher"), lena.send(lenas, "Hallo"), max_.send(group, "Hallo zusammen")
    round_trip()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatVerschwinden")
    app.register()
    app_module.DEFAULTS["erklaert"] = True
    win = app_module.Window(app, account=me, folder=me.folder)
    win.present()
    settle(1)

    def no_way(*_a, **_k):
        raise LiChatError(NO_WAY)

    def labels(root):
        return [w.get_label() for w in walk(root) if isinstance(w, Gtk.Label)]

    def shown():
        return labels(win.bubbles)

    def turn(seconds):
        """The clock of all these messages goes on by so much."""
        with me.lock:
            for chat in me.chats.values():
                for m in chat["messages"]:
                    if "weg_um" in m:
                        m["weg_um"] -= seconds
        win.look_for_expired()

    def copies_go():
        """6216a320: what another program was given of an attachment goes with its message, however that goes – and only that."""
        given = []
        Gtk.FileLauncher.new = lambda file: types.SimpleNamespace(launch=lambda *_: given.append(Path(file.get_path())))

        def opened(name):
            max_.send_attachment(two, os.urandom(3000), name, "application/pdf", "datei")
            win.worker.do(me.fetch, lambda news, error: win.tell(news))
            until(lambda: (me.chats[two]["messages"][-1].get("anhang") or {}).get("name") == name)
            message = me.chats[two]["messages"][-1]
            count = len(given)
            win.open_attachment(message["anhang"])
            until(lambda: len(given) > count)
            assert given[-1].stat().st_size == 3000 and given[-1].stat().st_mode & 0o777 == 0o600
            return message, given[-1]

        def over(message):
            with me.lock:
                message["weg_um"] = int(time.time())
            win.look_for_expired()

        def called_back(message):
            max_.unsend(two, message["mid"])
            win.worker.do(me.fetch, lambda news, error: win.tell(news))
        _message, stays = opened("bleibt.pdf")
        ways = {"verschwunden": over, "zurückgerufen": called_back,
                "gelöscht": lambda message: win.worker.do(lambda: me.delete_message(two, message["mid"]), lambda *_: win.show_conversation())}
        for way, go in ways.items():
            message, copy = opened(f"{way}.pdf")
            settle(0.3)
            assert copy.exists(), "solange die Nachricht da ist, bleibt sie offen"
            go(message)
            until(lambda: not copy.exists())
        assert stays.exists(), "nur die Kopie der eigenen Nachricht"

        # the message goes while its file is still being fetched: nobody is given it
        message, copy = opened("spät.pdf")
        copy.unlink()
        fetch, count = me.fetch_shown, len(given)

        def slow(info, target, changed=None):
            path = fetch(info, target, changed)
            with me.lock:
                me.chats[two]["messages"].remove(message)
            return path
        me.fetch_shown = slow
        win.open_attachment(message["anhang"])
        until(lambda: message not in me.chats[two]["messages"])
        until(lambda: win.notice.get_visible() and "Diese Nachricht ist nicht mehr da" in labels(win))
        me.fetch_shown = fetch
        assert not copy.exists() and len(given) == count
        me.delete_chat(two)                           # the whole conversation
        win.fill_list()
        assert not stays.exists()
        me.restore(two)
        win.fill_list()
        win.open_chat(two)

    # the setting: what it means, chosen with one click, the clock beside the name
    win.open_chat(two)
    settle(0.5)
    assert not [w for w in walk(win.title_box) if isinstance(w, Gtk.Image)]
    entry = win.vanish_entry(two, lambda: None)
    assert "Nachrichten automatisch löschen: Aus …" in [w.get_label() for w in walk(entry) if isinstance(w, Gtk.Label)]
    win.show_vanish(two)
    settle(0.6)
    assert list(win.vanish_choices) == list(verschwinden.CHOICES) and win.vanish_choices[0].get_active()
    win.vanish_choices[HOUR].set_active(True)
    until(lambda: not win.vanish_waits and me.vanish_after(two) == HOUR)
    settle(0.3)
    said = labels(win.vanish_page)
    assert "Bei Max Mustermann verschwinden sie noch nicht, Max Mustermann muss LiChat erst aktualisieren." in said, said
    older = "Max Mustermann hat vielleicht noch eine ältere Version von LiChat. Dann bleiben die Nachrichten dort stehen."
    until(lambda: older in shown())
    line = me.vanish_older(two)[0]          # written before 1.5, in the words of then: known all the same
    line["text"], now = "Du hast verschwindende Nachrichten eingeschaltet: 1 Stunde.", line["text"]
    assert win.vanish_older_words(two, line) == older
    line["text"] = now
    shot(win, "verschwinden-1-einstellung.png")
    max_.fetch()
    max_.fetch()
    win.worker.do(me.fetch, lambda news, error: win.tell(news))
    until(lambda: not me.not_vanishing(two))
    until(lambda: not any("noch nicht" in t for t in labels(win.vanish_page)))
    until(lambda: older not in shown())
    win.vanish_dialog.force_close()
    settle(0.4)
    clock = next(w for w in walk(win.title_box) if isinstance(w, Gtk.Image))
    assert clock.get_parent().get_tooltip_text() == "Nachrichten automatisch löschen: 1 Stunde"
    assert "Du hast das automatische Löschen eingeschaltet: 1 Stunde." in shown()

    # chosen without a connection: it says so, and with the connection the others hear of it by themselves
    win.show_vanish(two)
    settle(0.4)
    post, me.server.call = me.server.call, no_way
    win.vanish_choices[86400].set_active(True)
    until(lambda: not win.vanish_waits and me.vanish_after(two) == 86400)
    settle(0.3)
    assert verschwinden.LATER in labels(win.vanish_page), labels(win.vanish_page)
    shot(win, "verschwinden-5-ohne-netz.png")
    me.server.call = post
    win.worker.do(me.fetch, lambda news, error: win.tell(news))
    until(lambda: not me.chats[two].get("verschwinden_schuldig"))
    until(lambda: verschwinden.LATER not in labels(win.vanish_page))
    max_.fetch()
    assert max_.vanish_after(two) == 86400
    win.vanish_choices[HOUR].set_active(True)
    until(lambda: not win.vanish_waits and me.vanish_after(two) == HOUR and not me.chats[two].get("verschwinden_schuldig"))
    win.vanish_dialog.force_close()
    settle(0.4)
    max_.fetch()

    # written and read: each says how long it stays; what stood there before does not go
    win.input.set_text("Schlüssel liegt unter der Matte")
    win.send()
    until(lambda: any(t.startswith("noch 1 Stunde") for t in shown()))
    max_.fetch()
    max_.send(two, "Danke dir", reply_to=me.chats[two]["messages"][-1]["mid"])
    max_.send_attachment(two, photo("#4a8fd0"), "Garten.jpg", "image/jpeg", "bild")
    win.worker.do(me.fetch, lambda news, error: win.tell(news))
    win.is_active = lambda: True
    until(lambda: "Danke dir" in shown() and sum("weg_um" in m for m in me.chats[two]["messages"]) == 3)
    settle(0.6)
    shot(win, "verschwinden-2-gespraech.png")
    assert win.expiry_timer
    blocks = {k: v[1] for k, v in win.blocks.items()}
    turn(HOUR - 600)
    until(lambda: any(t in ("noch 10 Minuten", "noch 9 Minuten") for t in shown()))
    assert "Schlüssel liegt unter der Matte" in shown()

    # over: gone from the window and from the disk, the answer to it stays without its words; whoever was answering to it stops
    mine, answer, picture = [m for m in me.chats[two]["messages"] if m.get("frist")]
    key = picture["anhang"]["id"]
    until(lambda: key in win.full_images)
    assert win.view_photo(picture["anhang"])
    settle(0.5)
    win.show_reply(mine)
    with me.lock:
        mine["weg_um"] = picture["weg_um"] = int(time.time()) + 2
    win.look_for_expired()
    until(lambda: "Schlüssel liegt unter der Matte" not in shown(), 8)
    settle(0.5)
    assert any(verschwinden.GONE in t for t in shown()) and "Danke dir" in shown() and "Vorher" in shown(), shown()
    assert win.reply_to is None and key not in win.full_images and win.viewer is None
    assert [m["mid"] for m in me.chats[two]["messages"] if m.get("frist")] == [answer["mid"]]
    assert me.unread(two) == 0
    shot(win, "verschwinden-3-weg.png")
    with me.lock:
        answer["weg_um"] = int(time.time())
    win.look_for_expired()
    until(lambda: "Danke dir" not in shown())
    until(lambda: not win.vanish_busy)
    assert not win.expiry_timer, "ohne eine Frist läuft keine Uhr"

    copies_go()

    # nothing turns in circles while one waits to be read
    calls = []
    due = me.vanish_due
    me.vanish_due = lambda **k: (calls.append(1), due(**k))[1]
    win.open_chat(lenas)
    settle(0.4)
    max_.send(two, "Noch ungelesen")
    win.worker.do(me.fetch, lambda news, error: win.tell(news))
    until(lambda: me.unread(two) == 1)
    settle(0.5)
    calls.clear()
    settle(2)
    assert len(calls) <= 1 and "weg_um" not in me.chats[two]["messages"][-1], calls
    me.vanish_due = due

    # quoted into another conversation: not its words
    win.current = group
    win.show_conversation()
    me.set_vanish(group, HOUR)
    round_trip()
    max_.send(group, "Nur für diese Runde")
    round_trip()
    win.open_chat(group)
    settle(0.4)
    win.private_reply(group, me.chats[group]["messages"][-1])
    until(lambda: win.current == two and me.draft_quote(two))
    assert me.draft_quote(two)["text"] == verschwinden.WILL_GO
    win.end_reply()

    # only administrators may: said, and nothing to click
    win.open_chat(group)
    win.show_vanish(group)
    settle(0.5)
    may = me.may
    me.may = lambda cid, what, *more: False
    win.vanish_drawn = None
    win.vanish_look()
    settle(0.3)
    assert "Ändern dürfen das in dieser Gruppe nur die Verwalter." in labels(win.vanish_page) and not win.vanish_choices[0].is_sensitive()
    shot(win, "verschwinden-4-ohne-recht.png")
    scroll = win.vanish_page.get_ancestor(Gtk.ScrolledWindow).get_vadjustment()
    assert scroll.get_upper() <= scroll.get_page_size() + 1, "alles ohne Rollen zu sehen"
    me.may = may

    # without a connection it says so and shows what is true
    win.draw_vanish()
    httpd.shutdown()
    httpd.server_close()
    before = me.vanish_after(group)
    win.vanish_choices[86400].set_active(True)
    until(lambda: not win.vanish_waits, 40)
    settle(0.3)
    active = [s for s, check in win.vanish_choices.items() if check.get_active()]
    assert active == [me.vanish_after(group)], (active, before, me.vanish_after(group))
    win.vanish_dialog.force_close()
    settle(0.3)
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
