"""A link into a group on Ubuntu (34cf8ab6): made in the group's info, opened by somebody else, answered under „Anfragen“. Invented people, a server
in this process. [--shots <folder>]"""
import os
import sys
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle

from gi.repository import Adw, Gio, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_gui_teilen import button, picture, walk  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


def until(what, seconds=15):
    for _ in range(int(seconds / 0.2)):
        if what():
            return True
        settle(0.2)
    return False


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def person(first):
        account = Account.register(Path(SCRATCH) / first, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), f"{first.lower()}.mustermann")
        account.set_name(first, "Mustermann")
        return account
    me, max_, lena, moritz = [person(n) for n in ("Erika", "Max", "Lena", "Moritz")]
    cid = me.start([max_.username], "Kegeln")
    max_.fetch(), me.fetch()
    other = max_.start([lena.username], "Grillabend")
    lena.fetch(), max_.fetch()
    Adw.init()
    app_module.load_css()
    app = app_module.App(account=me, folder=me.folder)
    app.set_application_id("de.example.LiChatGruppenlink")
    (me.folder / "einstellungen.json").write_text('{"erklaert": true}')
    app.register()
    app.activate()
    win = app.window
    settle(1)
    win.open_chat(cid)
    settle(0.5)

    def shot(name):
        if SHOTS:
            picture(win, SHOTS / name)
    texts = lambda root: [w.get_label() for w in walk(root) if isinstance(w, Gtk.Label) and w.get_label()]
    closed = lambda: until(lambda: win.get_visible_dialog() is None)

    # my link: explained first, then made; the way to take it back is there without looking for it
    win.fill_info(win.info)
    button(win.info.get_popover(), "Einladungslink …").emit("clicked")
    assert until(lambda: win.get_visible_dialog() is win.glink_dialog is not None)
    settle(0.5)
    make = button(win.glink_page, "Link erstellen")
    ok, bounds = make.compute_bounds(win.glink_dialog)
    assert ok and 0 < bounds.get_y() and bounds.get_y() + bounds.get_height() <= win.glink_dialog.get_height(), "alles zu sehen"
    shot("glink-1-neu.png")
    button(win.glink_page, "Link erstellen").emit("clicked")
    assert until(lambda: "Link kopieren" in texts(win.glink_page)), texts(win.glink_page)
    settle(0.6)
    shot("glink-2-link.png")
    link = me.group_link(cid)
    assert link["bestaetigen"] and link["bis"] == 0 and any(isinstance(w, Gtk.DrawingArea) for w in walk(win.glink_page))
    button(win.glink_page, "Link kopieren").emit("clicked")
    got = []
    win.get_clipboard().read_text_async(None, lambda c, r: got.append(c.read_text_finish(r)))
    assert until(lambda: got) and got == [link["link"]]
    switch = next(w for w in walk(win.glink_page) if isinstance(w, Adw.SwitchRow))
    switch.set_active(False)
    assert until(lambda: not win.glink_busy) and me.group_link(cid)["bestaetigen"] is False
    next(w for w in walk(win.glink_page) if isinstance(w, Adw.SwitchRow)).set_active(True)
    assert until(lambda: not win.glink_busy) and me.group_link(cid)["bestaetigen"] is True
    win.glink_dialog.close()
    assert closed()

    # somebody asks: the line above the list, no sound; taken in from there
    lena.ask_to_join(link["link"]), moritz.ask_to_join(link["uri"])
    assert until(lambda: win.requests_button.get_visible() and win.requests_button.get_label() == "2 Anfragen"), win.requests_button.get_label()
    win.requests_button.emit("clicked")
    assert until(lambda: win.get_visible_dialog() is not None)
    settle(0.5)
    shot("glink-3-anfragen.png")
    said = texts(win.requests_dialog)
    assert "Lena Mustermann" in said and "lena.mustermann" in said and said.count("möchte in die Gruppe „Kegeln“") == 2, said
    button(win.requests_dialog, "Zustimmen").emit("clicked")
    assert until(lambda: len(me.members(cid)) == 3 and len(me.joins()) == 1)
    assert until(lambda: any(isinstance(w, Gtk.Button) and w.get_label() == "Löschen" and w.is_sensitive() for w in walk(win.requests_dialog)))
    button(win.requests_dialog, "Löschen").emit("clicked")
    assert until(lambda: not me.joins()) and until(lambda: "Keine offenen Anfragen" in texts(win.requests_dialog)), texts(win.requests_dialog)
    win.requests_dialog.force_close()
    assert closed() and until(lambda: not win.requests_button.get_visible())
    lena.fetch()
    assert lena.title(cid) == "Kegeln"

    # a link from somebody else in a message: a click asks here, not in the browser
    theirs = max_.make_group_link(other)
    max_.send(cid, theirs["link"])
    assert until(lambda: me.chats[cid]["messages"][-1].get("text") == theirs["link"])
    settle(0.3)
    assert "Einladung in eine Gruppe" in texts(win.bubbles) and not any("/g#" in t for t in texts(win.bubbles)), "eine Karte, keine sechs Zeilen Zeichen"
    assert any("Einladung in die Gruppe „Grillabend“" in t for t in texts(win.list)), texts(win.list)
    button(win.bubbles, "Ansehen").emit("clicked")
    assert until(lambda: win.get_visible_dialog() is getattr(win, "group_dialog", None) is not None)
    assert win.group_dialog.get_heading() == "In die Gruppe „Grillabend“?" and "Als einladende Person steht Max Mustermann (max.mustermann) im Link. Das kann LiChat nicht prüfen." in win.group_dialog.get_body()
    assert win.group_dialog.get_default_response() == "nein" and not me.joining
    settle(0.5)
    shot("glink-4-bitten.png")
    win.group_dialog.emit("response", "nein")
    win.group_dialog.force_close()
    assert closed()
    # with words around it, it is a link like any other – and asks here all the same
    max_.send(cid, "Komm dazu: " + theirs["link"])
    assert until(lambda: any(t.startswith("Komm dazu") for t in texts(win.bubbles)))
    assert any("Einladung in die Gruppe „Grillabend“" in t for t in texts(win.bubbles) if t.startswith("Komm dazu"))
    win.group_dialog = None
    assert win.bubble_link(None, theirs["link"], me.chats[cid]["messages"][-1]) is True
    assert until(lambda: win.group_dialog is not None and win.get_visible_dialog() is win.group_dialog)
    win.group_dialog.emit("response", "nein")
    win.group_dialog.force_close()
    assert closed()
    max_.fetch()
    assert not me.joining and not max_.joins(), "nichts geht hinaus, bevor man zustimmt"

    # the same out of a web page, as the desktop hands it on
    win.group_dialog = None
    app.open([Gio.File.new_for_commandline_arg(theirs["uri"])], "")
    assert until(lambda: win.group_dialog is not None and win.get_visible_dialog() is win.group_dialog)
    win.group_dialog.emit("response", "ja")
    win.group_dialog.force_close()
    assert closed() and until(lambda: win.joining_button.get_visible())
    assert win.joining_button.get_label() == "Wartet auf Zustimmung: Grillabend"
    assert until(lambda: button(win.bubbles, "Bitte gesendet") is not None), "die Karte im Gespräch weiß es auch"
    settle(0.4)
    win.joining_button.emit("clicked")
    assert until(lambda: win.get_visible_dialog() is not None)
    settle(0.5)
    shot("glink-5-wartet.png")
    win.joining_dialog.force_close()
    assert closed()
    max_.fetch()
    max_.accept_join(max_.joins()[0]["id"])
    assert until(lambda: other in me.chats and not win.joining_button.get_visible()), "die Zeile geht von selbst"
    assert until(lambda: me.title(other) == "Grillabend")
    # in it already: the link opens the conversation
    win.link_from_outside(theirs["uri"])
    assert until(lambda: win.current == other) and win.get_visible_dialog() is None
    # rubbish says so
    win.link_from_outside("lichat://gruppe?d=abc")
    assert until(lambda: win.notice.get_visible()) and "unvollständig" in win.notice.get_label()
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
