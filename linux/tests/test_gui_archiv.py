"""Archive and tones of notifications on Ubuntu (c7726964). Invented people, a server in this process, no loudspeaker, only in an invisible session."""
import os
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from test_gui_farben import picture

os.environ["LICHAT_LAUTSPRECHER"] = "fakesink sync=true"

from gi.repository import Adw, Gdk, Gio, Gtk  # noqa: E402

from lichat import app as app_module, toene_view  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    make = lambda name, first: (lambda a: (a.set_name(first, "Mustermann"), a)[1])(Account.register(Path(SCRATCH) / name, url, server.store.create_invite(), name))
    max_, erika, lena = make("max", "Max"), make("erika", "Erika"), make("lena", "Lena")
    cid, other = erika.start(["max"]), lena.start(["max"])
    erika.send(cid, "Treffen wir uns am See?")
    lena.send(other, "Hallo")
    max_.fetch()
    group = max_.start(["erika", "lena"], "Kegeln")
    for a in (erika, lena):
        a.fetch()
    for c in (cid, other):
        max_.mark_read(c)
    app_module.DEFAULTS["erklaert"] = True
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Archiv")
    app.register(None)
    sent, played = [], []
    app.send_notification, app.withdraw_notification = lambda name, note: sent.append(name), lambda name: None
    win = app_module.Window(app, account=max_, folder=max_.folder)
    win.present()
    settle(0.8)
    win.open_chat(group)
    settle(0.3)
    rows = lambda: [win.list.get_row_at_index(i).cid for i in range(99) if win.list.get_row_at_index(i)]
    labels = lambda w: [x.get_label() for x in walk(w) if isinstance(x, Gtk.Label)]

    def menu(chat):
        """Right click, as the menu key does it."""
        row = next(win.list.get_row_at_index(i) for i in range(99) if win.list.get_row_at_index(i).cid == chat)
        keys = row.observe_controllers()
        next(c for c in [keys.get_item(k) for k in range(keys.get_n_items())] if isinstance(c, Gtk.EventControllerKey)).emit("key-pressed", Gdk.KEY_Menu, 0, Gdk.ModifierType(0))
        settle(0.3)
        return {b.get_label(): b for b in walk(win.row_menu) if isinstance(b, Gtk.Button)}

    # Into the archive: out of the list, a line says where it is
    max_.pin(cid, True)
    max_.pin(cid, False)
    win.fill_list()
    assert not win.archive_button.get_visible()
    menu(cid)["Archivieren"].emit("clicked")
    until(lambda: cid not in rows())
    assert win.archive_button.get_visible() and win.archive_words.get_label() == "Archiviert" and win.archive_count.get_label() == ""
    assert set(rows()) == {other, group}
    assert win.list.get_width() <= 300, "die Zeile macht die Seitenleiste nicht breiter"

    # Something new there: no notification, it stays there, the number says so; a mention in an archived group comes through
    win.bell = type("Bell", (), {"play": lambda self, tone, over=None: played.append(tone), "stop": lambda self: None})()
    real = win.is_active
    win.is_active = lambda: False
    erika.send(cid, "Noch da?")
    until(lambda: win.archive_count.get_label() == "1")
    settle(0.3)
    assert not sent and not played and cid not in rows()
    lena.send(other, "Kommst du?")
    until(lambda: sent)
    assert sent == [f"lichat-{other}"] and played == ["zweiklang"]
    settle(0.6)
    picture(win, "archiv-1-zeile.png")
    max_.archive(group, True)
    win.rang_at = 0
    erika.send(group, "Wer kommt?")
    until(lambda: max_.chats[group]["messages"][-1]["text"] == "Wer kommt?")
    settle(0.3)
    assert len(sent) == 1
    erika.send(group, "@max kommst du?")
    until(lambda: len(sent) == 2)
    assert sent[-1] == f"lichat-{group}"
    max_.archive(group, False)
    win.fill_list()

    # A search under „Alle“ finds it; and the way in and back
    win.search.set_text("am see")
    until(lambda: rows() == [cid])
    assert not win.archive_button.get_visible()
    win.search.set_text("")
    until(lambda: cid not in rows() and win.archive_button.get_visible())
    win.archive_button.emit("clicked")
    until(lambda: rows() == [cid])
    assert win.archive_words.get_label() == "‹ Alle Gespräche"
    settle(0.3)
    picture(win, "archiv-2-darin.png")
    entries = menu(cid)
    assert "Anheften" not in entries and "Aus dem Archiv holen" in entries
    entries["Aus dem Archiv holen"].emit("clicked")
    until(lambda: rows() == [])
    win.archive_button.emit("clicked")
    until(lambda: cid in rows())
    assert not win.archive_button.get_visible()

    # Tones: one for people, one for groups, one of its own; what this computer does not know is the general one
    lines = lambda: {r.tone: r for r in walk(win.tones_dialog) if hasattr(r, "tone")}
    begun = time.process_time()                 # not the clock: others work on this computer, too
    win.lookup_action("toene").activate(None)
    built = time.process_time() - begun
    settle(1)
    assert built < 0.25, built
    stack = next(w for w in walk(win.tones_dialog) if isinstance(w, Gtk.Stack) and w.get_child_by_name("gruppenton"))
    assert len(toene_view.tones()) == 24 and not played[2:], "öffnen spielt nichts"
    del played[:]
    stack.set_visible_child_name("gruppenton")
    settle(0.8)
    picture(win, "toene-1-alle.png")
    pages = [{r.tone: r for r in walk(stack.get_child_by_name(n)) if hasattr(r, "tone")} for n in ("nachrichtenton", "gruppenton")]
    assert set(pages[0]) == {"keiner", *toene_view.tones()} and pages[0]["zweiklang"].get_activatable_widget().get_active()
    pages[0]["kiesel"].get_activatable_widget().set_active(True)
    pages[1]["keiner"].get_activatable_widget().set_active(True)
    assert (win.settings["nachrichtenton"], win.settings["gruppenton"], played) == ("kiesel", "keiner", []), "auswählen stellt nur ein"
    win.tones_dialog.force_close()
    settle(0.4)
    assert (win.tone_for(cid), win.tone_for(group)) == ("kiesel", "keiner")
    # 985e58ed: heard before it is chosen; one at a time, once more is quiet, and so is closing
    recorder, win.bell = win.bell, toene_view.Bell()
    win.show_tones_of(cid)
    settle(0.6)
    row, other = lines()["vogel"], lines()["glocke"] if "glocke" in lines() else next(r for t, r in lines().items() if t not in (None, "keiner", "vogel"))
    icon, tip = lambda r: r.listen.get_icon_name(), lambda r: r.listen.get_tooltip_text()
    assert lines()["keiner"].listen is None and tip(row) == "„Vogel“ anhören" and icon(row) == "media-playback-start-symbolic"
    row.listen.emit("clicked")
    first = win.bell.pipeline
    assert first is not None and row.listen.get_active() and tip(row) == "„Vogel“ anhalten" and icon(row) == "media-playback-stop-symbolic"
    settle(0.15)
    picture(win, "toene-3-hoeren.png")
    other.listen.emit("clicked")
    assert win.bell.pipeline not in (None, first) and other.listen.get_active() and not row.listen.get_active()
    other.listen.emit("clicked")
    assert win.bell.pipeline is None and not other.listen.get_active(), "nochmals klicken hält an"
    row.listen.emit("clicked")
    until(lambda: win.bell.pipeline is None, 6)
    assert not row.listen.get_active() and icon(row) == "media-playback-start-symbolic", "zu Ende gespielt"
    assert lines()[None].get_activatable_widget().get_active() and erika.tone(cid) is None, "anhören stellt nichts ein"
    lines()[None].listen.emit("clicked")
    assert win.bell.pipeline is not None, "„Standard“ spielt, was allgemein gilt"
    bell = win.bell
    win.tones_dialog.force_close()
    settle(0.4)
    assert bell.pipeline is None
    win.bell = recorder
    win.show_tones_of(cid)
    settle(0.6)
    picture(win, "toene-2-gespraech.png")
    assert lines()[None].get_activatable_widget().get_active() and "Kiesel" in lines()[None].get_subtitle()
    lines()["vogel"].get_activatable_widget().set_active(True)
    until(lambda: max_.tone(cid) == "vogel")
    win.tones_dialog.force_close()
    settle(0.4)
    win.open_chat(cid)
    win.info.popup()
    settle(0.5)
    assert any(x == "Mitteilungston: Vogel …" for x in labels(win.info.get_popover())), labels(win.info.get_popover())
    win.info.popdown()
    for unknown in ("android", "erst-spaeter-erfunden"):
        max_.set_tone(cid, unknown)
        assert win.tone_for(cid) == "kiesel"

    # When it stays quiet
    def rings(**more):
        del played[:]
        win.rang_at = 0
        win.ring_for({"chat": cid, **more})
        return list(played)
    assert rings() == ["kiesel"] and rings(lautlos=True) == [] and rings(lautlos=True, mention=True) == ["kiesel"]
    del played[:]
    win.ring_for({"chat": cid})
    assert not played, "mehrere zugleich, ein Ton"
    win.recorder_running = lambda: True
    assert rings() == []
    del win.recorder_running
    bother = Gio.Settings.new("org.gnome.desktop.notifications")
    bother.set_boolean("show-banners", False)
    settle(0.2)
    assert rings() == []
    bother.reset("show-banners")
    mine = Gio.Settings.new_with_path("org.gnome.desktop.notifications.application", "/org/gnome/desktop/notifications/application/io-github-veritasx1-lichat/")
    for key in ("enable", "show-banners", "enable-sound-alerts"):       # LiChat's switches in the system settings
        mine.set_boolean(key, False)
        settle(0.2)
        assert rings() == [], key
        mine.reset(key)
        settle(0.2)
    assert rings() == ["kiesel"]

    # And every one of the files plays to its end
    win.is_active = real
    bell = toene_view.Bell()
    for tone in toene_view.tones():
        bell.play(tone)
        pipeline = bell.pipeline
        assert pipeline is not None, tone
        until(lambda: bell.pipeline is None, 6)
    for silent in ("keiner", "gibt-es-nicht"):
        bell.play(silent)
        assert bell.pipeline is None
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
