"""„Was andere sehen“ (930e680d) in the real window: before a way is used for the first time it says what others see, nothing happens before the answer, and the page
switches each way on and off. Invented people and an invented name of this computer, only in an invisible session. [--shots DIR]"""
import json
import os
import threading
from pathlib import Path
from unittest import mock
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from test_gui_fotos import shot
import gesagt

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, hinweise, hinweise_view  # noqa: E402
from lichat.account import CALLS, Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def main():
    headless_only()
    gesagt.no_real_name()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, max_ = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("erika", "max"))
    cid = erika.start(["max"])
    max_.fetch(), erika.fetch()
    erika.set_sound_on(True)
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatSehen")
    app.register(None)
    settings = Path(SCRATCH) / "erika" / "einstellungen.json"
    settings.write_text(json.dumps({"erklaert": True, "funkgeraet": "127.0.0.1:9"}))
    win = app_module.Window(app, account=erika, folder=Path(SCRATCH) / "erika")
    win.present()
    settle(0.6)
    win.open_chat(cid)
    settle(0.4)
    kept = lambda: json.loads(settings.read_text()).get("sichtbar") or {}

    def asked(*parts):
        until(lambda: win.seen_question is not None, 5)
        body = win.seen_question.get_body()
        assert all(p in body for p in parts), body
        return win.seen_question

    def answer(what):
        win.seen_question.emit("response", what)
        settle(0.2)
        [d.force_close() for d in [win.get_visible_dialog()] if isinstance(d, Adw.AlertDialog) and win.seen_question is None]
        settle(0.2)

    def closed(ask):
        """As Esc does."""
        ask.close()
        settle(0.4)

    # Bluetooth in a conversation: the real name and address; „Abbrechen“ and Esc begin nothing, and it is asked again
    from lichat import bluetooth
    begun = []
    with mock.patch.object(bluetooth, "Bluetooth", side_effect=lambda *a, **k: begun.append("bluetooth") or mock.MagicMock()), \
            mock.patch.object(type(win), "leave_sound", autospec=True, side_effect=type(win).leave_sound):
        win.talk_by_sound(True)
        ask = asked(gesagt.NAME, gesagt.ADDRESS, "wiedererkennen")
        assert ask.get_heading() == "Was andere dabei sehen"
        settle(0.4)
        shot(win, "sehen-bluetooth.png")
        win.talk_by_sound(True)
        assert win.seen_question is ask, "zweimal gedrückt, einmal gefragt"
        answer("nein")
        assert getattr(win, "sound_bar", None) is None and not begun and not kept()
        win.talk_by_sound(True)
        closed(asked("wiedererkennen"))
        assert win.seen_question is None and getattr(win, "sound_bar", None) is None and not kept()

    # on, and then it goes without a question; another name of the computer: asked again
    went = []
    win.before_bluetooth(lambda: went.append(1))
    asked()
    answer("ja")
    assert went == [1] and win.way_on("bluetooth", gesagt.NAME, gesagt.ADDRESS) and kept()["bluetooth"].startswith("an:")
    win.before_bluetooth(lambda: went.append(2))
    assert went == [1, 2] and win.seen_question is None
    hinweise_view.bluetooth_here = lambda then, bus=None: then("Neuer Name", gesagt.ADDRESS)
    win.before_bluetooth(lambda: went.append(3))
    asked("Neuer Name")
    answer("nein")
    assert went == [1, 2]
    gesagt.no_real_name()

    # „Rundruf“: each way by itself; without one it goes on with the others and does not ask every time; put away: nothing
    ways = []
    win.open_chat(CALLS) if CALLS in erika.chats else None
    win.before_listening(ways.append)
    closed(asked("Jedes Gerät in der Nähe"))
    assert not ways and "rundruf_bluetooth" not in kept()
    win.before_listening(ways.append)
    ask = asked("Jedes Gerät in der Nähe", gesagt.NAME, "Einen Rundruf können alle lesen.")
    assert ask.get_response_label("nein") == "Ohne Bluetooth"
    answer("nein")
    ask = asked("Alle Funkgeräte in Reichweite")
    assert ask.get_response_label("nein") == "Ohne Meshtastic" and not ways
    answer("ja")
    assert ways == [["rundruf_meshtastic"]], ways
    win.before_listening(ways.append)
    assert ways[1:] == [["rundruf_meshtastic"]] and win.seen_question is None
    carriers = [type(c).__name__ for c in win.call_carriers(lambda _l: None, ["rundruf_meshtastic"])]
    assert carriers == ["Toene", "Meshtastic"], carriers

    # a document: one question for all, nothing leaves before; then without its name
    win.open_chat(cid)
    settle(0.3)
    papers = [Path(SCRATCH) / "Kündigung Erika.pdf", Path(SCRATCH) / "Befund Erika.pdf"]
    for paper in papers:
        paper.write_bytes(b"%PDF-1.4 Muster")
    win.stage_paths(papers, cid=cid)
    until(lambda: len(win.staged) == 2, 10)
    assert win.seen_question is None, "gefragt wird erst beim Senden"
    win.input.set_text("Zur Durchsicht")
    win.send()
    asked("wer sie verfasst hat", "Dokument.pdf")
    settle(0.4)
    shot(win, "sehen-dateiname.png")
    answer("nein")
    assert erika.file_names is None and not [m for m in erika.chats[cid]["messages"] if m.get("anhang")]
    assert len(win.staged) == 2 and win.input.get_text() == "Zur Durchsicht", "abgebrochen: alles liegt noch da"
    win.send()
    asked()
    answer("ohne")
    until(lambda: len([m for m in erika.chats[cid]["messages"] if m.get("anhang")]) == 2, 10)
    until(lambda: not win.uploader.busy if hasattr(win.uploader, "busy") else True, 5)
    settle(0.5)
    max_.fetch()
    assert [m["anhang"]["name"] for m in max_.chats[cid]["messages"] if m.get("anhang")] == ["Dokument.pdf"] * 2
    assert [m.get("text") or "" for m in max_.chats[cid]["messages"] if m.get("anhang")] == ["", "Zur Durchsicht"] and not win.staged and not win.input.get_text()

    # calls: what they learn before the first of one's own; „Mehr dazu“; off says so
    went.clear()
    win.before_call(lambda: went.append("ruft"))
    ask = asked("Die andere Person erfährt deine Internetadresse.")
    settle(0.4)
    shot(win, "sehen-anruf.png")
    next(w for w in walk(ask) if isinstance(w, Gtk.Button) and w.get_label() == "Mehr dazu").emit("clicked")
    assert "Weiterleitung" in ask.get_body()
    answer("nein")
    assert not went and win.settings["anrufe"] is None
    win.ask_calls()
    asked("Aus: Es klingelt nicht")
    settle(0.3)
    shot(win, "sehen-anruf-danach.png")
    answer("aus")
    assert win.settings["anrufe"] == "aus"
    win.before_call(lambda: went.append("ruft"))
    assert asked().get_heading() == "Anrufe sind ausgeschaltet"
    answer("ja")
    assert went == ["ruft"] and win.settings["anrufe"] == "direkt"

    # the page: every line of the file, each switch as it stands, and turning one does it
    win.show_seen()
    settle(0.8)
    page = win.seen_page
    there = [one["id"] for part in hinweise.words()["abschnitte"] for one in part["zeilen"] if one["id"] != "updates"]
    assert list(page.rows) == there, set(there) ^ set(page.rows)
    for id, row in page.rows.items():
        assert "{" not in row.get_subtitle() and row.get_subtitle(), id
    on = {id: row.get_active() for id, row in page.rows.items() if isinstance(row, Adw.SwitchRow)}
    assert on == {"bluetooth": True, "rundruf_bluetooth": False, "meshtastic": False, "rundruf_meshtastic": True, "hinweis_vorher": erika.coupling_hints,
                  "linkvorschau": False, "lesebestaetigung": False, "tippen": False}, on
    shot(win, "sehen-seite.png")
    for id in ("anrufe", "dateien"):          # what is chosen stands there in full
        chosen = page.rows[id].get_selected_item().get_string()
        shown = [w for w in walk(page.rows[id]) if isinstance(w, Gtk.Label) and w.get_label() == chosen and w.get_mapped()]
        assert shown and not shown[0].get_layout().is_ellipsized(), (id, chosen)
    for id in ("dateien", "server"):
        page.rows[id].grab_focus()
        settle(0.5)
        shot(win, f"sehen-seite-{id}.png")
    page.rows["bluetooth"].set_active(False)
    assert win.way_off("bluetooth") and not win.way_on("bluetooth", gesagt.NAME, gesagt.ADDRESS)
    page.rows["lesebestaetigung"].set_active(True)
    until(lambda: erika.read_receipts, 10)
    win.lookup_action("tippanzeige").change_state(app_module.GLib.Variant.new_boolean(True))          # in the menu: the page follows
    until(lambda: erika.typing_indicator and page.rows["tippen"].get_active(), 10)
    page.rows["linkvorschau"].set_active(True)                                                        # it has its own question
    settle(0.4)
    assert not win.settings["linkvorschau"] and not page.rows["linkvorschau"].get_active()
    win.link_preview_dialog.emit("response", "ja")
    settle(0.2)
    assert win.settings["linkvorschau"] and page.rows["linkvorschau"].get_active()
    win.link_preview_dialog.force_close()
    page.rows["anrufe"].set_selected(1)
    assert win.settings["anrufe"] == "aus" and "Keine Antwort" in page.rows["anrufe"].get_subtitle()
    page.rows["dateien"].set_selected(0)
    until(lambda: erika.file_names is True, 10)
    page.force_close()
    settle(0.3)
    assert win.seen_page is None
    win.open_chat(cid)
    win.talk_by_sound(True)
    asked("wiedererkennen")
    answer("nein")

    # updates: until the answer nobody is asked
    assert app_module.DEFAULTS["updates"] is None
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
