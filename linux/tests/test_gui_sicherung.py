"""The encrypted backup in the window (f164): set up, made, over the start page back into the account, a conversation that waits and goes on, the question on
one's other device, only the history, and „Blockierte Personen“ (1f800b4f). Invented people, a server in this process, only in an invisible session.
Pictures with --shots <folder>."""
import shutil
import sys
import threading
import time
from pathlib import Path
from unittest import mock
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, texts, until
from test_gui_fotos import shot, walk

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, sicherung_view  # noqa: E402
from lichat.account import Account, b64  # noqa: E402
from lichat.sicherung import USED_TEXT, ListsDiffer, digits, shown_code, used  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def link(url, account, name):
    """Another device of that person."""
    new, done = Account.link_open(url), {}
    waiting = threading.Thread(target=lambda: new.agree(10, 0.05))
    waiting.start()
    request = account.request_link(new.code, 10, 0.05)
    waiting.join()
    new.confirm_number()
    finish = threading.Thread(target=lambda: done.update(a=Account.link_finish(Path(SCRATCH) / name, new, wait=10, poll=0.05)))
    finish.start()
    account.confirm_link(request, 10, 0.05)
    finish.join()
    return done["a"]


def main():
    headless_only()
    now = time.mktime((2026, 12, 28, 14, 0, 0, 0, 0, -1))
    assert [sicherung_view.day(now - s, now) for s in (60, 86400, 5 * 86400, 400 * 86400)] == ["heute, 13:59", "gestern, 14:00", "23.12., 14:00", "23.11.2025, 14:00"]
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    root = Path(SCRATCH)
    max_, erika, lena = (Account.register(root / n, url, server.store.create_invite(), n) for n in ("max", "erika", "lena"))
    erika.set_name("Erika", "Mustermann")
    cid, other = erika.start(["max"]), lena.start(["max"])
    erika.send(cid, "Hallo Max")
    lena.send(other, "Kommst du?")
    max_.fetch(), erika.fetch(), lena.fetch()
    app_module.DEFAULTS["erklaert"] = True
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Sicherung")
    app.register(None)

    def window(account, folder):
        win = app_module.Window(app, account=account, folder=folder, separate=True)
        win.present()
        settle(0.8)
        return win
    win = window(max_, max_.folder)
    items = lambda: [win.main_menu.get_item_attribute_value(i, "label", None).get_string() for i in range(win.main_menu.get_n_items())]

    # Off from the start; the code is shown once and typed back before it goes on
    folder = root / "Sicherungen"
    folder.mkdir()
    assert "Sicherung …" in items() and not max_.backup
    win.backup_look()
    assert not win.backup_doing
    win.lookup_action("sicherung").activate(None)
    settle(0.5)
    shot(win, "sicherung-1-aus.png")
    assert "Jetzt sichern" not in win.backup_ways
    win.backup_ways["Sicherung einrichten …"].emit("activated")
    settle(0.4)
    code = win.backup_new[0]
    assert all(group in texts(win.backup_dialog) for group in shown_code(code).split()) and not win.backup_go.get_sensitive()
    at = 5 * win.backup_group_asked
    win.backup_check.set_text(("00000" if code[at:at + 5] != "00000" else "11111") + code[-5:])          # the last one alone is not enough
    settle(0.2)
    assert "Das stimmt nicht überein." in texts(win.backup_dialog) and not win.backup_go.get_sensitive()
    shot(win, "sicherung-2-code.png")
    win.backup_check.set_text(code[at:at + 5] + code[-5:])
    settle(0.2)
    win.draw_backup()                  # what is typed stays
    settle(0.2)
    assert win.backup_go.get_sensitive() and not max_.backup
    documents = root / "Dokumente"
    documents.mkdir()
    with mock.patch.object(sicherung_view.GLib, "get_user_special_dir", lambda _which: str(documents)):
        assert sicherung_view.first_folder(None) == str(documents) and sicherung_view.first_folder({"ordner": str(folder)}) == str(folder)
        assert sicherung_view.first_folder({"ordner": str(root / "fehlt")}) == str(documents)
    assert sicherung_view.folder_name(Path.home()) == "Persönlicher Ordner" and sicherung_view.folder_name(folder) == "Sicherungen"
    time.sleep(1.001 - time.time() % 1)          # the worst case for the next one, see below
    win.backup_folder_chosen(str(folder))
    until(lambda: win.backup_said[0])
    settle(0.3)
    assert win.backup_said == ("Die Sicherung ist fertig.", False) and win.backup_new is None
    source, = folder.iterdir()
    said = texts(win.backup_dialog)
    assert "Sicherungen" in said and any((w.get_tooltip_text() or "").endswith("/Sicherungen") for w in walk(win.backup_dialog))        # its name, the path when pointing at it
    assert any(t.startswith("heute, ") for t in said) and code not in str(max_.profiles) and code[-5:] not in said
    shot(win, "sicherung-3-an.png")
    # what is not in it, and that another folder leaves the old ones where they are
    max_.profiles["sicherung"]["ohne"] = 3
    win.draw_backup()
    settle(0.3)
    assert "In der letzten Sicherung fehlen 3 Bilder oder Dateien" in " ".join(texts(win.backup_dialog))
    shot(win, "sicherung-3b-fehlt.png")
    max_.profiles["sicherung"]["ohne"] = 0
    elsewhere = root / "Anderswo"
    elsewhere.mkdir()
    win.backup_folder_chosen(str(elsewhere))
    until(lambda: win.backup_said[0])
    assert "bleiben im Ordner, bis du sie selbst löschst" in win.backup_said[0] and source.exists()
    source.unlink()
    win.backup_folder_chosen(str(folder))
    until(lambda: win.backup_said[0])
    settle(0.3)
    source, = folder.iterdir()
    win.backup_switch.set_active(False)
    assert max_.backup["anhaenge"] is False and max_.backup["schluessel"]

    # By itself: not twice a day; the folder is gone: said once, after three days
    win.backup_look()
    assert not win.backup_doing and len(list(folder.iterdir())) == 1
    max_.backup.update(zuletzt=int(time.time()) - 2 * 86400, versucht=0)
    time.sleep(1.001 - time.time() % 1)          # its name says the second: within the same one it would take the place of the first
    win.backup_look()
    until(lambda: not win.backup_doing)
    assert len(list(folder.iterdir())) == 2
    told = []
    win.backup_tell = lambda *what: told.append(what)
    folder.rename(root / "weg")
    max_.backup.update(zuletzt=int(time.time()) - 4 * 86400, versucht=0, fehlt_seit=0)
    win.backup_look()
    until(lambda: not win.backup_doing)
    win.backup_look(), win.backup_look()
    assert len(told) == 1 and told[0][1] == "Keine neue Sicherung" and "Ordner" in told[0][2], told
    win.draw_backup()
    settle(0.3)
    assert "Nicht erreichbar" in texts(win.backup_dialog)
    (root / "weg").rename(folder)
    win.ask_backup_off()
    settle(0.3)
    win.backup_ask.emit("response", "ja")
    win.backup_ask.force_close()
    assert not max_.backup and len(list(folder.iterdir())) == 2
    win.backup_dialog.force_close()
    settle(0.3)

    # Who is blocked: in the menu only while there is somebody
    assert "Blockierte Personen …" not in items()
    max_.block("lena")
    win.fill_list()
    assert "Blockierte Personen …" in items()
    win.show_blocked()
    settle(0.4)
    shot(win, "sicherung-4-blockiert.png")
    next(w for w in walk(win.blocked_rows) if isinstance(w, Gtk.Button)).emit("clicked")
    until(lambda: not max_.blocked)
    until(lambda: "Blockierte Personen …" not in items())
    settle(0.3)

    # The computer is gone, a new one: the wrong code first, then back; the history is there, writing waits
    win.stop()
    win.destroy()
    max_.standing = None
    new_folder = root / "neu"
    win = window(None, new_folder)
    assert "Aus einer Sicherung wiederherstellen" in texts(win)
    win.show_restore()
    settle(0.3)
    assert not win.restore_code.get_visible()
    win.show_restore(str(source))
    settle(0.3)
    win.restore_code.set_text("1" * 30)
    settle(0.2)
    assert win.restore_code.get_text() == shown_code("1" * 30) and digits(win.restore_code.get_text()) == "1" * 30
    win.restore_button.emit("clicked")
    assert win.backup_doing
    until(lambda: not win.backup_doing)
    settle(0.2)
    assert "Der Sicherungscode passt nicht" in win.restore_note.get_label() and win.account is None
    shot(win, "sicherung-5-zurueck.png")
    # the long answer to a file that no longer leads into the account: all of it to be read, and the button below it still there
    with mock.patch.object(Account, "come_back", side_effect=lambda *_a, **_k: (_ for _ in ()).throw(used())):
        win.restore_button.emit("clicked")
        until(lambda: win.restore_note.get_label() == USED_TEXT and not win.backup_doing)
    settle(0.4)
    shot(win, "sicherung-5b-geloescht.png")
    assert not win.restore_note.get_layout().is_ellipsized() and win.restore_note.get_layout().get_pixel_size()[1] <= win.restore_note.get_height()
    for one in (win.restore_note, win.restore_button):
        ok, place = one.compute_bounds(win)
        assert ok and place.get_y() >= 0 and place.get_y() + place.get_height() <= win.get_height(), one
    win.restore_code.set_text(shown_code(code))
    settle(0.2)
    win.restore_button.emit("clicked")
    until(lambda: win.account is not None, 30)
    settle(0.8)
    max_ = win.account
    assert max_.username == "max"
    win.open_chat(cid)
    settle(0.5)
    assert win.waits_bar.get_visible() and not win.input_line.get_visible() and "Erika Mustermann" in win.waits_text.get_label() and "Hallo Max" in " ".join(texts(win.bubbles))
    shot(win, "sicherung-6-wartet.png")
    win.start_composing()
    settle(0.2)
    assert win.input_line.get_visible() and not win.waits_bar.get_visible()
    win.open_chat(cid)

    # Erika is online: it goes on by itself
    erika.fetch()
    until(lambda: win.input_line.get_visible() and not win.waits_bar.get_visible())

    # Lena never comes back: a new conversation, the history goes along
    win.open_chat(other)
    settle(0.3)
    assert win.waits_bar.get_visible() and win.waits_anew.get_visible()
    win.waits_anew.emit("clicked")
    settle(0.3)
    win.anew_dialog.emit("response", "ja")
    win.anew_dialog.force_close()
    until(lambda: win.current != other)
    settle(0.4)
    assert "Kommst du?" in " ".join(texts(win.bubbles)) and win.input_line.get_visible() and other not in max_.chats

    # It goes on in another one while it is open
    went = win.current
    win.backup_news([{"chat": cid, "ersetzt": went}])
    assert win.current == cid
    win.fill_list(), win.show_conversation()

    # Only the history: nothing twice, and what is missing comes
    with max_.lock:
        max_.chats[cid]["messages"][:] = [m for m in max_.chats[cid]["messages"] if m.get("text") != "Hallo Max"]
        max_.save()
    win.show_backup()
    win.backup_file_chosen(str(source))
    settle(0.3)
    assert not win.backup_ways["Wiederherstellen"].get_sensitive()
    win.backup_code.set_text(code)
    settle(0.3)
    shot(win, "sicherung-7-verlauf.png")
    win.backup_ways["Wiederherstellen"].emit("activated")
    until(lambda: not win.backup_doing)
    settle(0.3)
    assert win.backup_said == ("1 Nachricht ist dazugekommen.", False), win.backup_said
    win.backup_dialog.force_close()
    settle(0.3)

    # Another device of mine comes back out of a backup: this one asks, and takes it out
    laptop = link(url, max_, "laptop")
    until(lambda: len(max_.my_devices()) == 2)
    end = time.time() + 20
    while laptop.profiles.get("gegenstueck") or cid not in laptop.chats or not laptop.device.members(bytes.fromhex(cid)):          # taken into the conversations first
        assert time.time() < end
        laptop.fetch()
        settle(0.1)
    new_code, key, salt = Account.new_backup_code()
    laptop.write_backup(root / "l.lichatsicherung", key, salt)
    shutil.rmtree(laptop.folder)
    back = Account.come_back(root / "laptop2", root / "l.lichatsicherung", new_code)
    back.confirm_devices(back.returned()["geraete"])
    until(lambda: win.return_dialog is not None, 30)
    settle(0.4)
    shot(win, "sicherung-8-frage.png")
    assert "heute, " in win.return_dialog.get_body()
    ask = win.return_dialog
    ask.emit("response", "entfernen")
    ask.force_close()
    until(lambda: "wiederhergestellt" not in max_.profiles, 30)
    assert back.device_id not in [d["device"] if isinstance(d, dict) else d for d in max_.directory("max")]

    # This computer comes back while there are two others: nothing is written before the person has looked at them
    laptop, tablet = link(url, max_, "laptop3"), link(url, max_, "tablet")
    until(lambda: len(max_.my_devices()) == 3)
    settle(1)
    third = root / "drei.lichatsicherung"
    max_.write_backup(third, key, salt)
    win.stop()
    win.destroy()
    max_.standing = None
    win = window(None, root / "neu3")
    win.show_restore(str(third))
    settle(0.3)
    win.restore_code.set_text(shown_code(new_code))
    settle(0.2)
    # the server names other devices than the backup: nothing has happened, the person chooses – and has to say „only this one“ twice
    with mock.patch.object(Account, "come_back", side_effect=ListsDiffer(True, True)) as tried:
        win.restore_button.emit("clicked")
        until(lambda: win.differ_dialog is not None)
        settle(0.4)
        shot(win, "sicherung-9-listen.png")
        assert win.account is None and win.restore_button.get_sensitive()
        for answer in ("allein", "nein"):
            ask = win.differ_dialog
            ask.emit("response", answer)
            ask.force_close()
            settle(0.4)
        assert win.differ_dialog is None and tried.call_count == 1 and not tried.call_args.kwargs["alone"]
        win.restore_button.emit("clicked")
        until(lambda: win.differ_dialog is not None)
        for answer in ("allein", "ja"):
            ask = win.differ_dialog
            ask.emit("response", answer)
            ask.force_close()
            settle(0.4)
        until(lambda: tried.call_count == 3 and not win.backup_doing)
        assert tried.call_args.kwargs["alone"]
        until(lambda: win.differ_dialog is not None)
        ask = win.differ_dialog
        ask.emit("response", "nein")
        ask.force_close()
        settle(0.3)
    win.restore_button.emit("clicked")
    until(lambda: win.account is not None, 30)
    until(lambda: win.mine_dialog is not None, 20)
    max_ = win.account
    settle(0.5)
    shot(win, "sicherung-10-geraete.png")
    assert len(win.mine_buttons) == 2
    ask = win.mine_dialog
    ask.emit("response", "spaeter")
    ask.force_close()
    settle(0.3)
    win.open_chat(cid)
    settle(0.4)
    assert win.waits_text.get_label() == Account.RETURN_LOCKED and win.waits_mine.get_visible() and not win.waits_anew.get_visible() and not win.input_line.get_visible()
    shot(win, "sicherung-11-spaeter.png")
    assert len(list(server.store.devices("max"))) == 4          # the old one, this one, and both others: nothing has changed
    win.waits_mine.emit("clicked")
    until(lambda: win.mine_dialog is not None, 20)
    settle(0.3)
    gone = next(k for k in win.mine_buttons if k == b64(tablet.device.identity_key()))
    other_one = next(k for k in win.mine_buttons if k != gone)
    for key_ in (gone, other_one):
        win.mine_buttons[key_].emit("clicked")
    assert win.mine_dialog.get_response_label("meine") == "Weiter"
    win.mine_buttons[other_one].emit("clicked")
    settle(0.3)
    assert win.mine_dialog.get_response_label("meine") == "Das sind meine Geräte" and win.mine_buttons[gone].get_label() == "Behalten"
    shot(win, "sicherung-12-abmelden.png")
    ask = win.mine_dialog
    ask.emit("response", "meine")
    ask.force_close()
    until(lambda: "rueckkehr_offen" not in max_.profiles, 30)
    until(lambda: len(list(server.store.devices("max"))) == 2, 20)
    until(lambda: win.waits_text.get_label() != Account.RETURN_LOCKED, 20)
    assert {b64(k) for k in max_._my_keys()} == {b64(max_.device.identity_key()), other_one}
    erika.fetch()
    until(lambda: win.input_line.get_visible() and not win.waits_bar.get_visible(), 30)
    # The list of my devices is gone: found out with a fetch, and asked then. One that came while it was open: asked once more, not taken for mine.
    other = next(a for a in (laptop, tablet) if b64(a.device.identity_key()) == other_one)
    with max_.lock:
        max_.profiles.pop("geraete_ok")
        max_._confirmed_keys()
    win.mine_asked = None
    until(lambda: win.mine_dialog is not None, 40)
    late = link(url, other, "spaeter")
    ask = win.mine_dialog
    ask.emit("response", "meine")
    ask.force_close()
    until(lambda: win.mine_dialog is not None and win.mine_dialog is not ask, 40)
    settle(0.5)
    shot(win, "sicherung-13-dazugekommen.png")
    assert {k: b.get_label() for k, b in win.mine_buttons.items()} == {other_one: "Abmelden", b64(late.device.identity_key()): "Behalten"}
    ask = win.mine_dialog
    ask.emit("response", "meine")
    ask.force_close()
    until(lambda: "rueckkehr_offen" not in max_.profiles, 30)
    assert {b64(k) for k in max_._my_keys()} == {b64(max_.device.identity_key()), other_one}
    print("ALLES OK", flush=True)
    import os
    os._exit(0)


if __name__ == "__main__":
    main()
