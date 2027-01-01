"""Card b29a8fec on Ubuntu: nothing goes out by a single click. Any file waits in the input; „Weiterleiten an“ only chooses, „Senden“ sends;
what could not be laid down lies there again with its text; „Endgültig löschen“ asks. Invented people, a server in this process."""
import os
import sys
import threading
import time
from pathlib import Path
from unittest import mock
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle
from test_gui_teilen import walk

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account, LiChatError  # noqa: E402
from lichat.notizen import NOTES  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


def until(what, seconds=10):
    end = time.time() + seconds
    while not what():
        assert time.time() < end, "nicht eingetreten"
        settle(0.1)


def picture(win, name):
    if SHOTS is None:
        return
    settle(0.6)
    snap = Gtk.Snapshot()
    Gtk.WidgetPaintable(widget=win).snapshot(snap, win.get_width(), win.get_height())
    win.get_renderer().render_texture(snap.to_node(), None).save_to_png(str(SHOTS / name))


def texts(root):
    return [w.get_label() for w in walk(root) if isinstance(w, Gtk.Label) and w.get_label()]


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    max_, erika, paul = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("max", "erika", "paul"))
    with_erika, with_paul = max_.chat_with("erika"), max_.chat_with("paul")
    trip, trip_again = max_.start(["erika"], "Reise"), max_.start(["erika", "paul"], "Reise")
    max_.send(with_erika, "Hallo Erika"), max_.send(with_paul, "Hallo Paul")
    max_.set_file_names(True)
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatWarten")
    app.register()
    win = app_module.Window(app, account=max_, folder=max_.folder)
    win.present()
    settle(1)
    win.open_chat(with_erika)

    def sent():
        return [m for m in max_.chats[with_erika]["messages"] if m.get("anhang")]

    # a file and a sound wait: name, size, ✕; the text belongs to the last one
    files = Path(SCRATCH) / "dateien"
    files.mkdir()
    paper, plan = files / "Packliste.txt", files / "Plan.pdf"
    paper.write_text("Zelt\n" * 200)
    plan.write_bytes(b"%PDF-1.4 Muster")
    assert win.staged_words() == "LiChat"
    win.stage_paths([paper, plan])
    until(lambda: len(win.staged) == 2)
    settle(0.4)
    assert not sent() and win.input.placeholder.get_label() == "Text zur Datei"
    said = texts(win.input.strip)
    assert "Packliste.txt" in said and "Plan.pdf" in said and sum(t.startswith("Datei · ") for t in said) == 2, said
    picture(win, "b29-wartet.png")
    away = [w for w in walk(win.input.strip) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-staged-away")]
    assert [b.get_tooltip_text() for b in away] == ["Packliste.txt entfernen", "Plan.pdf entfernen"]
    away[0].emit("clicked")
    settle(0.2)
    assert [s.name for s in win.staged] == ["Plan.pdf"]
    # away and back
    win.open_chat(with_paul)
    until(lambda: not win.staged and win.input.placeholder.get_label() == "LiChat")
    win.open_chat(with_erika)
    until(lambda: [s.name for s in win.staged] == ["Plan.pdf"])

    # no room for it: it lies there again, with its text
    win.input.set_text("Seite 2 ist wichtig")
    with mock.patch.object(type(max_), "send_attachment", side_effect=LiChatError("Kein Platz")):
        win.send()
        until(lambda: win.notice.get_label() == "Kein Platz")
        settle(0.5)
    assert [s.name for s in win.staged] == ["Plan.pdf"] and win.input.get_text() == "Seite 2 ist wichtig" and not sent()
    win.send()
    until(lambda: len(sent()) == 1 and sent()[0].get("status") == "gesendet")
    assert sent()[0]["text"] == "Seite 2 ist wichtig" and sent()[0]["anhang"]["art"] == "datei" and not win.staged and not win.input.get_text()

    # „Weiterleiten an“: a click chooses, the last one counts, „Senden“ sends once
    chosen = []
    win.pick_chat("Weiterleiten an", chosen.append)
    dialog, targets = win.forward_dialog
    settle(0.4)
    box = dialog.get_extra_child()

    def rows():
        return {b.target: b for b in walk(box) if getattr(b, "target", None)}
    assert targets[0] == NOTES and set(rows()) == set(targets) and not dialog.get_response_enabled("senden")
    assert {"Gruppe, 2 Personen", "Gruppe, 3 Personen"} <= set(texts(box)), texts(box)
    rows()[with_erika].emit("clicked")
    rows()[with_paul].emit("clicked")
    settle(0.2)
    assert not chosen and dialog.get_response_enabled("senden") and "An: paul" in texts(box)
    marks = {t: next(w for w in walk(b) if isinstance(w, Gtk.Label) and w.get_label() == "✓").get_opacity() for t, b in rows().items()}
    assert [t for t, seen in marks.items() if seen] == [with_paul], marks
    picture(win, "b29-weiterleiten.png")
    search = next(w for w in walk(box) if isinstance(w, Gtk.SearchEntry))
    for typed, there in (("reise", {trip, trip_again}), ("@paul", {with_paul, trip_again}), ("reise pau", {trip_again}), ("zzz", set())):
        search.set_text(typed)
        until(lambda: set(rows()) == there, 5)
    assert "Nichts gefunden" in texts(box) and "An: paul" in texts(box), "die Auswahl bleibt"
    dialog.emit("response", "senden")
    dialog.force_close()
    assert chosen == [with_paul]
    win.pick_chat("Weiterleiten an", chosen.append)
    dialog, _targets = win.forward_dialog
    dialog.emit("response", "abbrechen")
    dialog.force_close()
    assert chosen == [with_paul]

    # „Endgültig löschen“ asks first
    max_.delete_chat(with_paul)
    purged = []
    win.ask_purge(with_paul, lambda: purged.append(1))
    settle(0.4)
    assert win.purge_dialog.get_heading() == "Endgültig löschen?" and win.purge_dialog.get_body() == "„paul“ lässt sich danach nicht wiederherstellen."
    picture(win, "b29-endgueltig.png")
    win.purge_dialog.emit("response", "abbrechen")
    win.purge_dialog.force_close()
    settle(0.3)
    assert not purged
    win.ask_purge(with_paul, lambda: purged.append(1))
    win.purge_dialog.emit("response", "ja")
    win.purge_dialog.force_close()
    until(lambda: purged == [1])
    win.stop()
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
