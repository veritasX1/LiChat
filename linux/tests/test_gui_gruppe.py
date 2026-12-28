"""Groups on Ubuntu: a new one only by ticking people (34cf8ab6); leaving and taking somebody out ask first, and what then stands there is true
(ccc6a90d). Invented people. [--shots <folder>]"""
import os
import sys
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_gui_teilen import picture, walk  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


def until(what, seconds=15):
    for _ in range(int(seconds / 0.2)):
        if what():
            return True
        settle(0.2)
    return False


def drawn():
    from PIL import Image
    path = Path(SCRATCH) / "grill.png"
    Image.new("RGB", (600, 400), "#c86432").save(path)
    return path


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def person(first):
        account = Account.register(Path(SCRATCH) / first, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), f"{first.lower()}.mustermann")
        account.set_name(first, "Mustermann")
        return account
    me, max_, lena = [person(n) for n in ("Erika", "Max", "Lena")]
    for other in (max_, lena):
        two = me.start([other.username])
        for account in (other, me, other):
            account.fetch()
        other.send(two, "Hallo")
        me.fetch()
    cid = me.start([max_.username, lena.username], "Kegeln")
    max_.fetch(), lena.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatGruppe")
    app.register()
    (me.folder / "einstellungen.json").write_text('{"erklaert": true}')
    win = app_module.Window(app, account=me, folder=me.folder)
    win.present()
    settle(1)
    win.open_chat(cid)
    settle(0.5)
    labels = lambda: [w.get_label() for w in walk(win.bubbles) if isinstance(w, Gtk.Label) and w.get_mapped()]

    def press(label):
        win.out_dialog = None
        win.fill_info(win.info)
        next(w for w in walk(win.info.get_popover()) if isinstance(w, Gtk.Button) and w.get_label() == label).emit("clicked")
        assert until(lambda: win.get_visible_dialog() is win.out_dialog is not None)
        settle(0.5)
        assert win.out_dialog.get_default_response() == "nein"

    def answer(what):
        win.out_dialog.emit("response", what)
        win.out_dialog.force_close()
        assert until(lambda: win.get_visible_dialog() is None), (type(win.get_visible_dialog()), getattr(win.get_visible_dialog(), "get_heading", win.get_visible_dialog().get_title)())

    def shot(name):
        if SHOTS:
            picture(win, SHOTS / name)

    # A new group without the keyboard (34cf8ab6)
    win.start_composing()
    settle(0.3)
    assert win.group_button.get_mapped()
    shot("gruppe-4-an.png")
    win.group_button.emit("clicked")
    assert until(lambda: win.get_visible_dialog() is not None)
    dialog, search, rows, chosen = win.people_dialog
    ticks = lambda: {w.get_label(): w for w in walk(rows) if isinstance(w, Gtk.CheckButton)}
    assert set(ticks()) == {"Lena Mustermann (lena.mustermann)", "Max Mustermann (max.mustermann)"}, ticks()
    ticks()["Lena Mustermann (lena.mustermann)"].set_active(True)
    assert not dialog.get_response_enabled("ja"), "einer allein ist keine Gruppe"
    search.set_text("max")
    until(lambda: len(ticks()) == 1)
    ticks()["Max Mustermann (max.mustermann)"].set_active(True)
    assert dialog.get_response_enabled("ja") and any(w.get_label() == "Ausgewählt: Lena Mustermann, Max Mustermann" for w in walk(dialog) if isinstance(w, Gtk.Label))
    search.set_text("")
    until(lambda: len(ticks()) == 2)
    assert all(t.get_active() for t in ticks().values()), "die Suche vergisst niemanden"
    settle(0.5)
    shot("gruppe-5-neu.png")
    dialog.emit("response", "ja")
    dialog.force_close()
    assert until(lambda: win.current not in (None, cid) and not win.composing)
    made = win.current
    assert set(me.chats[made]["roster"]) == {me.username, max_.username, lena.username} and not me.chats[made]["title"]
    win.make_group([max_.username, lena.username], "Grillen", str(drawn()))
    assert until(lambda: win.current != made and me.group_picture(win.current)), win.notice.get_label()
    named = win.current
    max_.fetch()
    assert max_.title(named) == "Grillen" and max_.group_picture(named), "Name und Bild kommen an"
    win.make_group([max_.username, "gibt-es-nicht"], "")
    assert until(lambda: win.notice.get_visible()) and win.current == named
    win.show_notice("")
    win.open_chat(cid)
    settle(0.5)

    press("Entfernen")
    who = win.out_dialog.get_heading()
    assert who in ("Lena Mustermann entfernen?", "Max Mustermann entfernen?"), who
    shot("gruppe-1-entfernen.png")
    answer("nein")
    settle(0.5)
    assert len(me.chats[cid]["roster"]) == 3, "abgebrochen heißt: nichts geschieht"
    press("Entfernen")
    answer("ja")
    assert until(lambda: len(me.chats[cid]["roster"]) == 2)
    out, stays = (lena, max_) if who.startswith("Lena") else (max_, lena)
    assert any("removed" in n for n in out.fetch())

    press("Unterhaltung verlassen")
    shot("gruppe-2-verlassen.png")
    answer("nein")
    settle(0.5)
    assert not me.chats[cid].get("removed")
    press("Unterhaltung verlassen")
    answer("ja")
    assert until(lambda: me.chats[cid].get("removed")) and until(lambda: "Du hast die Unterhaltung verlassen." in labels())
    settle(0.5)
    assert labels().count("Du hast die Unterhaltung verlassen.") == 1 and not any("hat dich aus" in x for x in labels()), labels()
    shot("gruppe-3-danach.png")
    me.chats[cid]["messages"].clear()                 # the history cleared: still said why nothing can be written
    win.show_conversation()
    settle(0.5)
    assert "Du hast die Unterhaltung verlassen." in labels(), labels()

    # The other side, thrown out by somebody else: by the name one knows
    me.chats[cid]["removed"] = stays.username
    win.show_conversation()
    settle(0.5)
    assert f"{me.display(stays.username)} hat dich aus der Unterhaltung entfernt." in labels(), labels()
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
