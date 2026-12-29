"""Voice calls in the window (1ce3a760): calling, being called with LiChat closed, declining, missing, muting, closing the little window. Two invented
people on this computer, the real line between them, test tones instead of microphone and loudspeaker. [--shots <folder>]"""
import os
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from unittest import mock
from wsgiref.simple_server import make_server

os.environ["LICHAT_MIKROFON"] = "audiotestsrc is-live=true wave=sine freq=440 volume=0.3"
os.environ["LICHAT_LAUTSPRECHER"] = "fakesink sync=true"

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle
import gesagt

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat import anruf_view, leitung, telefon  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_gui_teilen import walk  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


def until(what, seconds=15):
    for _ in range(int(seconds / 0.1)):
        if what():
            return True
        settle(0.1)
    return False


def main():
    headless_only()
    gesagt.said_before()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def person(first):
        account = Account.register(Path(SCRATCH) / first, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), f"{first.lower()}.mustermann")
        account.set_name(first, "Mustermann")
        return account
    me, max_, lena = [person(n) for n in ("Erika", "Max", "Lena")]
    cids = {}
    for other in (max_, lena):
        cids[other] = me.start([other.username])
        for account in (other, me, other):
            account.fetch()
        other.send(cids[other], "Hallo"), me.send(cids[other], "Hallo")
        me.fetch(), other.fetch()
    cid = cids[max_]
    group = me.start([max_.username, lena.username], "Kegeln")
    max_.fetch()
    there = telefon.Telefon(lambda _call: None)

    def listen():
        while True:
            for item in max_.fetch(wait=5):
                if item.get("phone") and item["phone"] != "verpasst":
                    there.heard(max_, item)
    threading.Thread(target=listen, daemon=True).start()

    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatAnruf")
    app.register()
    (me.folder / "einstellungen.json").write_text('{"erklaert": true, "vorschau": true}')
    win = app_module.Window(app, account=me, folder=me.folder)
    win.present()
    settle(1)
    phase = lambda: win.telefon.now and win.telefon.now.phase
    inside = lambda root, kind: [w for w in walk(root) if isinstance(w, kind) and w.get_mapped()]
    labels = lambda root: [w.get_label() for w in inside(root, Gtk.Label)]

    def press(word):
        next(b for b in inside(win.phone_window, Gtk.Button) if word in labels(b)).emit("clicked")

    def shot(root, name):
        if SHOTS:
            settle(0.5)
            snap = Gtk.Snapshot()
            Gtk.WidgetPaintable(widget=root).snapshot(snap, root.get_width(), root.get_height())
            root.get_renderer().render_texture(snap.to_node(), None).save_to_png(str(SHOTS / name))

    # Where the receiver is
    win.open_chat(group)
    settle(0.3)
    assert not win.phone_button.get_visible(), "in der Gruppe geht es nicht"
    win.open_chat(cid)
    settle(0.3)
    assert win.phone_button.get_visible() and win.telefon is None and not win.phone_bar.get_visible()
    shot(win, "anruf-1-hoerer.png")

    # Calling
    win.phone_ready()
    shown = win.telefon.show
    win.telefon.show = lambda call: (t := time.monotonic(), shown(call), print(f"  {call and call.phase}: gezeichnet in {(time.monotonic() - t) * 1000:.0f} ms, {(t - began) * 1000:.0f} ms nach dem Klick", flush=True))
    began = time.monotonic()
    win.phone_button.emit("clicked")
    print(f"Der Klick selbst: {(time.monotonic() - began) * 1000:.0f} ms", flush=True)
    assert until(lambda: win.phone_window and win.phone_window.get_mapped() and "Wird angerufen …" in labels(win.phone_window), 5)
    print(f"Fenster da nach {(time.monotonic() - began) * 1000:.0f} ms", flush=True)
    assert "Max Mustermann" in labels(win.phone_window) and win.busy_with_something()
    shot(win.phone_window, "anruf-2-ruft.png")
    assert until(lambda: there.now and there.now.phase == "klingelt")
    there.accept()
    assert until(lambda: phase() == "spricht"), win.telefon.now
    settle(1.5)
    said = labels(win.phone_window)
    assert "Ende-zu-Ende-verschlüsselt" in said and any(x.startswith("0:0") for x in said), said
    assert win.phone_bar.get_visible() and win.phone_bar.get_label().startswith("Zurück zum Anruf · 0:0"), win.phone_bar.get_label()
    assert win.phone_keeps, "der Rechner schläft nicht ein"
    press("Stumm")
    assert until(lambda: win.telefon.now.muted)
    settle(0.3)
    shot(win.phone_window, "anruf-3-stumm.png")
    shot(win, "anruf-4-leiste.png")
    win.record()
    assert not win.recorder_running() and win.notice.get_label() == anruf_view.NOT_NOW, "das Mikrofon gehört dem Anruf"
    win.make_round()
    assert win.round_maker is None
    talk = win.telefon.now
    win.phone_show(replace(talk, phase="weg", said="Verbindung unterbrochen …"))
    assert win.phone_bar.get_label() == "Verbindung unterbrochen"
    win.phone_show(talk)
    press("Auflegen")
    assert until(lambda: phase() == "vorbei", 2) and until(lambda: there.now is None or there.now.phase == "vorbei")
    assert not win.phone_bar.get_visible() and not win.phone_keeps
    assert until(lambda: not win.phone_window.get_visible(), 6), "das Fenster geht von selbst"
    assert until(lambda: any(x.startswith("Sprachanruf, 0:0") for x in labels(win.bubbles))), labels(win.bubbles)
    assert until(lambda: not there.busy and there.now is None)

    # Being called while LiChat is closed, and no from the notification
    win.set_visible(False)
    there.call(max_, cid)
    assert until(lambda: phase() == "klingelt")
    settle(0.5)
    assert win.last_notification is not None and win.phone_again and win.phone_window.get_visible()
    assert not isinstance(win.phone_window.get_focus(), Gtk.Button), "die Leertaste gilt niemandem"
    shot(win.phone_window, "anruf-5-klingelt.png")
    win.present()
    win.show_conversation()
    settle(0.5)
    assert "Sprachanruf" in labels(win.bubbles) and "Zurückrufen" not in labels(win.bubbles) and not any("Verpasst" in x for x in labels(win.bubbles)), labels(win.bubbles)
    assert "Sprachanruf" in labels(win.list) and not any("Verpasst" in x for x in labels(win.list)), labels(win.list)
    win.phone_from_note("ablehnen")
    assert until(lambda: there.now and there.now.said == "Abgelehnt")
    assert until(lambda: not win.phone_window.get_visible()) and not win.phone_again and win.phone_player is None, "still"
    there.away()
    assert until(lambda: "Abgelehnter Sprachanruf" in labels(win.bubbles)), labels(win.bubbles)

    # Missed: said once, red in the history, one tap calls back
    me.mark_read(cid)                      # nobody looks at an invisible window
    win.open_chat(group)
    win.last_notification = None
    there.call(max_, cid)
    assert until(lambda: phase() == "klingelt") and until(lambda: there.now and there.now.id)
    ringing = win.last_notification
    settle(0.5)
    assert win.current == group and "Sprachanruf" in labels(win.list) and "Verpasster Sprachanruf" not in labels(win.list), labels(win.list)
    there.hang_up()
    assert until(lambda: win.last_notification not in (None, ringing)) and until(lambda: win.telefon.now is None)
    assert me.unread(cid) == 1 and not win.phone_window.get_visible()
    assert until(lambda: "Verpasster Sprachanruf" in labels(win.list)), labels(win.list)
    win.open_chat(cid)
    settle(0.5)
    assert "Verpasster Sprachanruf" in labels(win.bubbles) and "Zurückrufen" in labels(win.bubbles)
    assert win.first_pill.target == me.chats[cid]["messages"][-1]["mid"] and not win.first_pill.get_visible(), "2e8ca0b5: er steht schon da"
    shot(win, "anruf-6-verpasst.png")
    def middle(widget):
        return widget.compute_bounds(win)[1].get_center().y
    assert abs(middle(win.title_box.get_first_child()) - middle(win.phone_button)) <= 1.5, "ein Titel ohne zweite Zeile steht auf der Höhe der Knöpfe"
    assert until(lambda: there.now is None)

    # Calling back, and the other one does not want to
    next(b for b in inside(win.bubbles, Gtk.Button) if b.get_label() == "Zurückrufen").emit("clicked")
    assert until(lambda: there.now and there.now.phase == "klingelt")
    there.decline()
    assert until(lambda: phase() == "vorbei") and until(lambda: "Schreiben" in labels(win.phone_window))
    assert "Abgelehnt" in labels(win.phone_window)
    shot(win.phone_window, "anruf-7-abgelehnt.png")
    press("Schreiben")
    assert until(lambda: not win.phone_window.get_visible()) and win.current == cid

    # Taken, with a recording begun: it waits; and closing the little window hangs up
    there.call(max_, cid)
    assert until(lambda: phase() == "klingelt")
    pressed = []
    win.recorder_running, win.recording_pressed = lambda: not pressed, lambda: pressed.append(1)
    win.phone_from_note("annehmen")
    del win.recorder_running, win.recording_pressed
    assert pressed and until(lambda: phase() == "spricht")
    win.phone_window.close()
    assert until(lambda: there.now is None or there.now.phase == "vorbei") and not win.phone_window.get_visible()
    assert until(lambda: win.telefon.now is None, 6)

    # „Nicht stören“: only the notification, in GNOME's list; nothing rings and nothing comes up
    from gi.repository import Gio
    bother = Gio.Settings.new("org.gnome.desktop.notifications")
    bother.set_boolean("show-banners", False)
    win.last_notification = None
    there.call(max_, cid)
    assert until(lambda: phase() == "klingelt") and until(lambda: win.last_notification is not None)
    settle(0.5)
    assert not win.phone_window.get_visible() and not win.phone_again and win.phone_player is None
    win.phone_from_note("zeigen")
    assert win.phone_window.get_visible(), "ein Klick auf die Mitteilung zeigt ihn"
    win.phone_window.close()
    assert until(lambda: there.now and there.now.said == "Abgelehnt"), "schließen heißt ablehnen"
    there.away()
    bother.reset("show-banners")

    # 930e680d: nothing chosen yet. It rings and says over „Annehmen“ what they learn; the notification alone takes no call; afterwards it asks
    win.set_setting("anrufe", None)
    there.call(max_, cid)
    assert until(lambda: phase() == "klingelt" and win.phone_window.get_mapped())
    settle(0.4)
    said = next(x for x in labels(win.phone_window) if x.startswith("Mit „Annehmen“ erfahren"))
    assert "Max Mustermann" in said and said.endswith("Das gilt nur für diesen Anruf."), said
    shot(win.phone_window, "anruf-9-noch-offen.png")
    win.phone_from_note("annehmen")
    settle(0.5)
    assert phase() == "klingelt", "erst lesen, dann annehmen"
    press("Annehmen")
    assert until(lambda: phase() == "spricht")
    settle(0.3)
    assert win.seen_question is None
    there.hang_up()
    assert until(lambda: win.seen_question is not None)
    assert win.seen_question.get_heading() == "Wie möchtest du künftig telefonieren?"
    win.seen_question.emit("response", "aus")
    win.get_visible_dialog().force_close()
    win.telefon.away(), there.away()
    assert until(lambda: win.telefon.now is None and there.now is None)

    # Switched off: nothing rings, nothing goes back, they see „Keine Antwort“; here it is a missed call
    from lichat import anrufe
    usual, anrufe.RING, telefon.RING, win.last_notification = anrufe.RING, 4, 4, None
    before, calls = len(me.chats[cid]["messages"]), []
    with mock.patch.object(me, "phone_decline", side_effect=calls.append):
        there.call(max_, cid)
        assert until(lambda: there.now and there.now.phase == "ruft" and len(me.chats[cid]["messages"]) > before)
        settle(1)
        assert win.telefon.now is None and not win.phone_window.get_visible() and not win.phone_again and win.last_notification is None
        assert until(lambda: there.now and there.now.said == "Keine Antwort"), there.now
    assert not calls and me.chats[cid]["messages"][-1]["text"].startswith("Verpasst"), me.chats[cid]["messages"][-1]
    anrufe.RING = telefon.RING = usual
    there.away()
    win.set_setting("anrufe", "direkt")

    # Ubuntu lacks something
    leitung.possible, fine = lambda: "Zum Telefonieren fehlt das Paket gstreamer1.0-nice.", leitung.possible
    win.phone_start(cid)
    settle(0.5)
    assert any(x.startswith("sudo apt install gstreamer1.0-nice gir1.2-") for x in labels(win.phone_dialog)), labels(win.phone_dialog)
    assert win.telefon.now is None
    shot(win, "anruf-8-fehlt.png")
    win.phone_dialog.force_close()
    leitung.possible = fine

    # LiChat ends in the middle of it
    win.phone_start(cid)
    assert until(lambda: there.now and there.now.phase == "klingelt")
    win.phone_end()
    assert until(lambda: there.now is None), "die andere Seite klingelt nicht weiter"
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
