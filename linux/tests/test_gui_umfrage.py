"""Polls on Ubuntu (f076): making one from „+“, choosing in the card, who chose what, ending it, light and dark. Invented people.
Started like test_gui_lang.py; [--shots <folder>]"""
import os
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat import umfrage  # noqa: E402
from lichat.account import NO_WAY, Account, LiChatError  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_gui_status import labels, until  # noqa: E402
from test_gui_teilen import picture, walk  # noqa: E402


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def person(first):
        account = Account.register(Path(SCRATCH) / first, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), f"{first.lower()}.mustermann")
        account.set_name(first, "Mustermann")
        account.fetch()
        return account
    me, max_, lena = [person(n) for n in ("Erika", "Max", "Lena")]
    cid = me.start([max_.username, lena.username], "Grillabend")
    for _ in range(2):
        max_.fetch(), lena.fetch(), me.fetch()
    max_.send(cid, "Wann passt es euch?"), lena.send(cid, "Lasst uns abstimmen")
    me.fetch(), max_.fetch(), lena.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatUmfrage")
    app.register()
    win = app_module.Window(app, account=me, folder=me.folder)
    win.present()
    settle(1)
    if win.get_visible_dialog():
        win.get_visible_dialog().force_close()
    win.open_chat(cid)
    settle(1)

    def last(account=me):
        return account.chats[cid]["messages"][-1]

    def card():
        return next((w for w in walk(win.bubble_of[last()["mid"]]) if w.has_css_class("lichat-poll")), None)

    # making one
    menu = win.attachment_menu(win.mic)
    assert "Umfrage" in labels(menu) or until(lambda: "Umfrage" in labels(menu)), labels(menu)
    picture(win, "u0-menue.png")
    menu.popdown()
    win.make_poll()
    maker = win.poll_maker
    settle(0.7)
    assert not maker.send.get_sensitive() and len(maker.rows) == 2
    maker.question.set_text("Wann grillen wir?")
    maker.rows[0].set_text("Samstag")
    maker.rows[1].set_text("Samstag")
    assert len(maker.rows) == 3 and not maker.send.get_sensitive() and "gleich" in maker.note.get_label()
    maker.dialog.close()
    assert until(lambda: win.poll_maker is None)
    win.make_poll()
    maker = win.poll_maker
    settle(0.7)
    assert maker.question.get_text() == "Wann grillen wir?" and maker.rows[0].get_text() == "Samstag", "nothing typed is lost"
    maker.rows[1].set_text("Sonntag\nab Mittag")
    maker.rows[2].set_text("An einem anderen Wochenende, wenn das Wetter besser ist")
    maker.several.set_active(True)
    settle(0.5)
    assert maker.send.get_sensitive(), maker.note.get_label()
    picture(win, "u1-neu.png")
    maker.send.emit("clicked")
    assert until(lambda: last().get("umfrage") and last().get("status") == "gesendet"), last()
    assert last()["umfrage"] == {"frage": "Wann grillen wir?", "antworten": ["Samstag", "Sonntag ab Mittag", "An einem anderen Wochenende, wenn das Wetter besser ist"], "mehrfach": True}
    assert until(lambda: card() and card().options[0].get_sensitive())
    assert not win.poll_drafts.get(cid)
    mid = last()["mid"]

    # choosing: shows at once, the keyboard stays there
    card().options[0].grab_focus()
    begun = time.monotonic()
    card().options[0].emit("clicked")
    took = time.monotonic() - begun
    assert umfrage.counted(last()) == {me.username: [0]} and took < 0.1, took
    card().options[1].emit("clicked")
    assert umfrage.counted(last()) == {me.username: [0, 1]}, "two quick clicks both count"
    settle(0.7)
    focus = win.get_focus()
    assert focus is card().options[1], focus
    max_.fetch(), lena.fetch()
    assert umfrage.counted(last(max_)) == {me.username: [0, 1]}
    for who, number in ((max_, 0), (lena, 0), (lena, 2)):
        who.send_vote(cid, mid, who.choose(cid, mid, number))
    assert until(lambda: len(umfrage.counted(last())) == 3)
    settle(0.7)
    assert "3 Personen haben abgestimmt" in labels(card()), labels(card())
    width = card().get_width()
    assert 250 <= width <= 330, width
    picture(win, "u2-karte.png")

    # who chose what, also while it is open
    win.show_votes(cid, mid)
    settle(0.7)
    assert {"Du", "Max Mustermann", "Lena Mustermann", "3 Stimmen"} <= set(labels(win.poll_votes[3])), labels(win.poll_votes[3])
    picture(win, "u3-stimmen.png")
    max_.send_vote(cid, mid, max_.choose(cid, mid, 0))
    assert until(lambda: "3 Stimmen" not in labels(win.poll_votes[3]))
    win.poll_votes[3].close()
    assert until(lambda: win.poll_votes is None)

    # theirs, only one answer; the list shows the question
    lena.send_poll(cid, umfrage.made("Wer bringt Salat mit?", ["Ich", "Ich nicht"], False))
    assert until(lambda: last()["from"] == lena.username and last()["mid"] in win.bubble_of)
    settle(0.5)
    for n in (0, 1):
        card().options[n].emit("clicked")
    assert umfrage.counted(last()) == {me.username: [1]}
    assert any("Umfrage: Wer bringt Salat mit?" in t for t in labels(win)), labels(win)
    assert not me.can_end_poll(cid, last())

    # without a connection (41729119): it stays, the card says so, and it is no longer said once it went out
    untold, real = "Deine Stimme ist noch nicht bei den anderen.", me.server.call

    def away(method, path, *args, **more):
        if (method, path) == ("POST", "/v1/messages"):
            raise LiChatError(NO_WAY)
        return real(method, path, *args, **more)
    settle(0.7)
    assert untold not in labels(card()), labels(card())
    me.server.call = away
    card().options[0].emit("clicked")
    assert until(lambda: untold in labels(card())), labels(card())
    assert umfrage.counted(last()) == {me.username: [0]} and win.notice.get_visible()
    picture(win, "u5-ohne-verbindung.png")
    me.server.call = real
    win.worker.do(me.resend_failed, lambda *_: win.show_conversation())
    assert until(lambda: untold not in labels(card())), labels(card())
    lena.fetch()
    assert umfrage.counted(last(lena)) == {me.username: [0]}

    # ending mine
    mine = me.find_message(cid, mid)
    win.ask_end_poll(cid, mine)
    settle(0.5)
    win.poll_ending.emit("response", "ok")
    win.poll_ending.force_close()
    assert until(lambda: mine.get("umfrage_ende"))
    settle(0.7)
    over = next(w for w in walk(win.bubble_of[mid]) if w.has_css_class("lichat-poll"))
    assert "Umfrage beendet" in labels(over) and not any(o.get_sensitive() for o in over.options)
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    settle(1)
    picture(win, "u4-dunkel.png")
    max_.fetch()
    assert max_.find_message(cid, mid)["umfrage_ende"] == mine["umfrage_ende"]
    print("ALLES OK", f"Klick {took * 1000:.0f} ms", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
