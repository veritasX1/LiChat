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
    search.set_text("@frieda@chat.example.org")          # f7ee5e73: a whole address, too
    assert until(lambda: "frieda@chat.example.org" in ticks()), ticks()
    search.set_text("")
    until(lambda: len(ticks()) == 2)
    dialog.emit("response", "ja")
    dialog.force_close()
    assert until(lambda: win.current not in (None, cid) and not win.composing)
    made = win.current
    assert set(me.chats[made]["roster"]) == {me.username, max_.username, lena.username} and not me.chats[made]["title"]
    win.make_group([max_.username, lena.username], "Grillen", (str(drawn()),))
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

    # Administrators (34cf8ab6)
    others = [stays, out]
    me.add(cid, [out.username])
    for _ in range(3):
        for account in (*others, me):
            account.fetch()

    def info():
        win.fill_info(win.info)
        return [w.get_label() for w in walk(win.info.get_popover()) if isinstance(w, (Gtk.Button, Gtk.Label)) and w.get_label() and not isinstance(w.get_parent(), Gtk.Button)]

    def page(kind=Gtk.Button):
        return {w.get_label() if kind is Gtk.Button else w.get_title(): w for w in walk(win.roles_page) if isinstance(w, kind) and (kind is not Gtk.Button or w.get_label())}

    def roles_of(account):
        account.fetch()
        return account.roles(cid)
    seen = info()
    assert "Selbst Verwalter werden …" in seen and "Verwalter" not in seen and seen.count("Entfernen") == 2, (seen, me.members(cid), me.too_old_for_roles(cid))
    win.show_roles(cid)
    settle(0.6)
    first = next(w for w in walk(win.roles_page) if isinstance(w, Gtk.Label) and w.get_label().startswith("Zurzeit dürfen"))
    for w in (first, page()["Selbst Verwalter werden"]):
        ok, bounds = w.compute_bounds(win.roles_dialog)
        assert ok and bounds.get_y() >= 40 and bounds.get_y() + bounds.get_height() <= win.roles_dialog.get_height(), "Erklärung und Knopf zugleich zu sehen"
    shot("gruppe-6-einsetzen.png")
    page()["Selbst Verwalter werden"].emit("clicked")
    assert not win.roles_page.get_sensitive(), "ein zweites Tippen geht nicht"
    assert until(lambda: "Gruppe ohne Verwalter …" in page()) and me.roles(cid) == {"verwalter": [me.username], "hinzufuegen": True, "benennen": True}
    assert list(page()).count("Zum Verwalter machen") == 1 and "Verwaltung abgeben" not in page(), "der einzige gibt es nicht ab"
    settle(0.5)
    end = page()["Gruppe ohne Verwalter …"]
    ok, bounds = end.compute_bounds(win.roles_dialog)
    assert ok and bounds.get_y() + bounds.get_height() <= win.roles_dialog.get_height(), "bei drei Personen ist alles zu sehen"
    shot("gruppe-7-allein.png")
    page(Adw.SwitchRow)["Alle dürfen Personen hinzufügen"].set_active(False)
    assert until(lambda: not win.roles_busy) and me.roles(cid)["hinzufuegen"] is False
    page(Adw.SwitchRow)["Alle dürfen Name und Bild ändern"].set_active(False)
    assert until(lambda: not win.roles_busy) and me.roles(cid)["benennen"] is False
    make = lambda who: next(b for r in walk(win.roles_page) if isinstance(r, Adw.ActionRow) and r.get_title() == me.display(who.username)
                            for b in walk(r) if isinstance(b, Gtk.Button))
    make(stays).emit("clicked")
    assert until(lambda: not win.roles_busy) and me.roles(cid)["verwalter"] == sorted([me.username, stays.username])
    settle(0.4)
    shot("gruppe-8-zwei.png")
    # somebody else changes it while the page is open: it follows by itself
    assert roles_of(stays) == me.roles(cid)
    stays.no_admin(cid, me.username)
    assert until(lambda: "Gruppe ohne Verwalter …" not in page()), "die Seite bleibt nicht stehen"
    assert not page() and not page(Adw.SwitchRow), "nichts zum Umlegen, was nicht geht"
    rule = lambda title: next(w.get_label() for r in walk(win.roles_page) if isinstance(r, Adw.ActionRow) and r.get_title() == title
                              for w in walk(r) if isinstance(w, Gtk.Label) and w.get_label() != title and w.get_label())
    assert (rule("Personen hinzufügen"), rule("Name und Bild ändern")) == ("Nur Verwalter", "Nur Verwalter")
    settle(0.4)
    shot("gruppe-9-nur-lesen.png")
    win.roles_dialog.close()
    assert until(lambda: win.roles_dialog is None and win.get_visible_dialog() is None)
    seen = info()
    assert "Entfernen" not in seen and "Personen hinzufügen …" not in seen and "Gruppenbild wählen …" not in seen and "Verwalter und Rechte …" in seen and "Verwalter" in seen, seen
    # what goes wrong is said on the page itself
    win.show_roles(cid)
    win.roles_job(lambda a, c: a.end_roles(c))
    assert until(lambda: any("nur die Verwalter" in w.get_label() for w in walk(win.roles_page) if isinstance(w, Gtk.Label) and w.has_css_class("error")))
    win.roles_dialog.close()
    stays.make_admin(cid, me.username)
    stays.no_admin(cid, stays.username)
    assert until(lambda: me.roles(cid)["verwalter"] == [me.username])
    assert until(lambda: win.roles_dialog is None and win.get_visible_dialog() is None)

    press("Gespräch verlassen")
    choice = next(w for w in walk(win.out_dialog.get_extra_child()) if isinstance(w, Gtk.DropDown))
    assert choice.get_model().get_string(choice.get_selected()) == me.display(me.successor(cid))
    names = [choice.get_model().get_string(n) for n in range(choice.get_model().get_n_items())]
    assert sorted(names) == sorted(me.display(a.username) for a in others)
    choice.set_selected(names.index(me.display(out.username)))
    heir = out
    shot("gruppe-2-verlassen.png")
    answer("nein")
    settle(0.5)
    assert not me.chats[cid].get("removed")
    press("Gespräch verlassen")
    choice = next(w for w in walk(win.out_dialog.get_extra_child()) if isinstance(w, Gtk.DropDown))
    choice.set_selected(names.index(me.display(heir.username)))
    answer("ja")
    assert until(lambda: me.chats[cid].get("removed")) and until(lambda: "Du hast das Gespräch verlassen." in labels())
    settle(0.5)
    assert roles_of(heir)["verwalter"] == [heir.username], "an die Person, die ausgesucht ist"
    assert labels().count("Du hast das Gespräch verlassen.") == 1 and not any("hat dich aus" in x for x in labels()), labels()
    shot("gruppe-3-danach.png")
    me.chats[cid]["messages"].clear()                 # the history cleared: still said why nothing can be written
    win.show_conversation()
    settle(0.5)
    assert "Du hast das Gespräch verlassen." in labels(), labels()

    # The other side, thrown out by somebody else: by the name one knows
    me.chats[cid]["removed"] = stays.username
    win.show_conversation()
    settle(0.5)
    assert f"{me.display(stays.username)} hat dich aus dem Gespräch entfernt." in labels(), labels()
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
