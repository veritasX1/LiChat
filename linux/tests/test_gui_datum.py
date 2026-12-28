"""„Zu Datum springen“ (Strg+G): invented messages, a server in this process, only in an invisible session."""
import os
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, texts, timed, until, walk
from test_gui_farben import picture

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from lichat import app as app_module, datum_view  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    max_, erika = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("max", "erika"))
    cid = erika.start(["max"])
    erika.send(cid, "Hallo")
    max_.fetch()
    # Every other day of 2025 five messages, the last of a day just before midnight
    at = lambda day, hour, minute: int(time.mktime((2025, 1, 1 + day, hour, minute, 0, 0, 0, -1)))
    with max_.lock:
        messages = max_.chats[cid]["messages"]
        messages[:] = [{"from": ("erika", "max")[n % 2], "text": f"Tag {day} Nummer {n} " + "mit etwas mehr Text " * (n * 3), "at": at(day, *((0, 0), (9, 5), (12, 0), (18, 30), (23, 59))[n]),
                        "mid": f"t{day:03d}{n}", **({"status": "gesendet"} if n % 2 else {})} for day in range(0, 364, 2) for n in range(5)]
        max_.chats[cid]["gelesen_mid"] = messages[-1]["mid"]
        max_.save()
    days = datum_view.days_of(messages)
    assert len(days) == 182 and days[2025, 1, 1] == ("t0000", 5) and datum_view.nearest(days, (2025, 1, 2)) == (2025, 1, 3)
    app_module.DEFAULTS["erklaert"] = True
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Datum")
    app.register(None)
    win = app_module.Window(app, account=max_, folder=max_.folder)
    win.present()
    settle(0.8)
    win.open_chat(cid)
    settle(0.5)
    pick = lambda *day: win.date_dialog.calendar.select_day(GLib.DateTime.new_local(*day, 0, 0, 0))
    top = lambda mid: next((y - win.scroller.get_vadjustment().get_value() for key, y, _h in win.places() if key == mid), None)

    # It opens on the day that is in view
    assert win.day_in_view() in ((2025, 12, 27), (2025, 12, 29)), win.day_in_view()          # as much as fits in the window
    begun = time.process_time()
    win.ask_date()
    assert time.process_time() - begun < 0.1
    settle(0.6)
    assert win.date_dialog.found.get_label() == "5 Nachrichten an diesem Tag"
    assert win.date_dialog.calendar.get_day_is_marked(29) and not win.date_dialog.calendar.get_day_is_marked(28)

    # Far up, not drawn yet: the first message of that day at the upper edge, with its date
    pick(2025, 3, 2)
    settle(0.2)
    assert win.date_dialog.calendar.get_day_is_marked(2) and not win.date_dialog.calendar.get_day_is_marked(1)
    picture(win, "datum-1-kalender.png")
    timed("Springen", lambda: win.date_dialog.show_it.emit("clicked"))
    until(lambda: win.date_dialog is None and top("t0600") is not None and -5 <= top("t0600") <= 60)
    settle(0.6)
    assert -5 <= top("t0600") <= 60, "bleibt dort"
    assert win.day_in_view() == (2025, 3, 2)
    picture(win, "datum-2-dort.png")

    # A day without: the next one; after the end: the last; and the beginning
    win.ask_date()
    settle(0.5)
    pick(2025, 3, 3)
    assert "die nächste ist vom 04.03.2025" in win.date_dialog.found.get_label(), win.date_dialog.found.get_label()
    win.date_dialog.show_it.emit("clicked")
    until(lambda: win.date_dialog is None and top("t0620") is not None and -5 <= top("t0620") <= 60)
    win.ask_date()
    settle(0.5)
    pick(2026, 5, 1)
    assert "die letzte ist vom 29.12.2025" in win.date_dialog.found.get_label(), win.date_dialog.found.get_label()
    win.date_dialog.show_it.emit("clicked")
    until(lambda: win.date_dialog is None and top("t3620") is not None)
    win.ask_date()
    settle(0.5)
    # The arrows beside the month only turn the page
    for arrow in [b for b in walk(win.date_dialog.calendar) if isinstance(b, Gtk.Button)]:
        arrow.emit("clicked")
        settle(0.1)
        assert win.date_dialog is not None
    win.date_dialog.begin.emit("clicked")
    until(lambda: win.date_dialog is None and top("t0000") is not None and top("t0000") >= -5)

    # Offered in the information, and nothing happens where nothing is written
    win.info.popup()
    settle(0.5)
    assert "Zu Datum springen …" in texts(win.info.get_popover())
    win.info.popdown()
    with max_.lock:
        messages.clear()
    win.ask_date()
    assert win.date_dialog is None and win.notice.get_label() == "Hier steht noch keine Nachricht."
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
