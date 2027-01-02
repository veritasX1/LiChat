"""Karte 0032c287 on Ubuntu: a long conversation (700 invented messages) must stay quick – a new message, the list, the
switch between chats. Measures and checks the real window against a real server in this process; invented people only.

    RT=$(mktemp -d /tmp/m.XXXX); env -u DISPLAY XDG_RUNTIME_DIR=$RT GDK_BACKEND=wayland dbus-run-session -- bash -c "mutter --headless
        --wayland --no-x11 --wayland-display=lng --virtual-monitor 1280x900 & sleep 2; test -S $RT/lng &&
        WAYLAND_DISPLAY=$RT/lng python3 tests/test_gui_lang.py"
    Without mutter (the MacBook): gtk4-broadwayd :7, a headless Firefox on http://127.0.0.1:8087 with its own profile (it
    draws the frames – without a viewer GTK lays nothing out), then
        env -u DISPLAY -u WAYLAND_DISPLAY GDK_BACKEND=broadway BROADWAY_DISPLAY=:7 dbus-run-session -- python3 tests/test_gui_lang.py
    LICHAT_LANG=<n> other lengths, LICHAT_PROFIL=1 where the time goes.
    Measured 19.12. (MacBook, 700 messages, Broadway): a new message in the open chat 2.4–4.3 s → 0.08–0.16 s; the list
    470 → 2 ms; opening 3.7 s → 0.2–0.3 s.
    27.12.: long texts too, and what comes after the build – the standstill until everything is laid out and drawn. 2500
    messages, every other of 520 characters: a tick 1.0 s → 20 ms, after scrolling far up 3.7 s → 20 ms.
"""

import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

SCRATCH = tempfile.mkdtemp(prefix="lichat-lang-")
os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = SCRATCH
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "linux"))
sys.path.insert(0, str(ROOT / "server"))

import nie_echt  # noqa: E402,F401  never the real camera or microphone
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

LONG = int(os.environ.get("LICHAT_LANG", "2500"))


class Threading(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


def headless_only():
    if os.environ.get("GDK_BACKEND") == "broadway" and os.environ.get("BROADWAY_DISPLAY") and not os.environ.get("DISPLAY") \
            and not os.environ.get("WAYLAND_DISPLAY"):
        return            # gtk4-broadwayd: never a real screen either
    socket = os.environ.get("WAYLAND_DISPLAY", "")
    if os.environ.get("DISPLAY") or os.environ.get("GDK_BACKEND") != "wayland" or not os.path.isabs(socket) \
            or not os.path.exists(socket):
        sys.exit("Abbruch: nur headless – WAYLAND_DISPLAY als absoluter Pfad auf den Test-Socket, GDK_BACKEND=wayland, ohne DISPLAY")


def settle(seconds=0.3):
    context = GLib.MainContext.default()
    end = time.time() + seconds
    while time.time() < end:
        while context.pending():
            context.iteration(False)
        time.sleep(0.01)


def until(check, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        settle(0.05)
        if check():
            return True
    raise AssertionError("nicht eingetreten")


def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def texts(widget):
    return [w.get_label() for w in walk(widget) if isinstance(w, Gtk.Label)]


def timed(label, action):
    start = time.perf_counter()
    action()
    ms = (time.perf_counter() - start) * 1000
    print(f"{label:<44} {ms:8.1f} ms")
    return ms


def standstill(label, action):
    """The longest time the window does not answer: the action itself and every piece of work after it."""
    context = GLib.MainContext.default()
    start = quiet = time.perf_counter()
    action()
    worst = time.perf_counter() - start
    while time.perf_counter() - quiet < 0.25 and time.perf_counter() - start < 10:
        begin = time.perf_counter()
        if context.iteration(False):
            worst = max(worst, time.perf_counter() - begin)
            quiet = time.perf_counter()
        else:
            time.sleep(0.001)
    print(f"{label:<44} {worst * 1000:8.1f} ms Stillstand")
    return worst * 1000


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    people = Path(SCRATCH) / "andere"
    erika = Account.register(Path(SCRATCH) / "erika", url, server.store.create_invite(), "erika")
    bernd = Account.register(people / "bernd", url, server.store.create_invite(), "bernd")
    erna = Account.register(people / "erna", url, server.store.create_invite(), "erna")

    cid = bernd.start(["erika"])
    bernd.send(cid, "Hallo Erika!")
    other = erna.start(["erika"])
    erna.send(other, "Hallo von Erna")
    erika.fetch()
    bernd.fetch()
    # 700 invented messages, both ways, as if written over weeks
    now = int(time.time()) - LONG * 600
    with erika.lock:
        messages = erika.chats[cid]["messages"]
        for n in range(LONG):
            mine = n % 3 == 0
            messages.append({"from": "erika" if mine else "bernd", "text": f"Testnachricht Nummer {n} – etwas Text, der umbricht. " * (10 if n % 2 else 1 + n % 3),
                             "at": now + n * 600, "mid": f"test{n:05d}", **({"status": "gesendet"} if mine else {})})
        erika.chats[cid]["gelesen_mid"] = messages[-1]["mid"]
        erika.save()

    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Lang")
    app.register(None)
    window = app_module.Window(app, account=erika, folder=Path(SCRATCH) / "erika")
    window.set_setting("erklaert", True)
    window.present()
    settle(1.0)

    def open_long():
        window.list.select_row(next(r for r in (window.list.get_row_at_index(i) for i in range(5)) if r and r.cid == cid))
        settle(0.0)
    first = timed("Langes Gespräch öffnen", open_long)
    settle(0.5)
    assert any(f"Nummer {LONG - 1} " in t for t in texts(window.bubbles) if t), "letzte Nachricht fehlt"

    timed("Liste füllen", window.fill_list)

    # A new message arrives while the long chat is open – the path from card 0032c287 (fetched → list + bubbles)
    timings = []
    for n in range(5):
        bernd.send(cid, f"Neu {n}")
        start = time.perf_counter()
        until(lambda: any(m.get("text") == f"Neu {n}" for m in erika.chats[cid]["messages"]))
        stored = (time.perf_counter() - start) * 1000
        until(lambda: any(t == f"Neu {n}" for t in texts(window.bubbles) if t))
        timings.append((time.perf_counter() - start) * 1000)
        print(f"  Neu {n}: im Account nach {stored:.0f} ms, sichtbar nach {timings[-1]:.0f} ms")
    print(f"{'Neue Nachricht bis sichtbar (Mittel aus 5)':<44} {sum(timings) / len(timings):8.1f} ms")

    def arrive_direct():
        window.fetched([{"chat": cid, "from": "bernd", "text": "x"}])
    direct = [timed("fetched() direkt", arrive_direct) for _ in range(3)]
    if os.environ.get("LICHAT_PROFIL"):
        import cProfile
        import pstats
        profile = cProfile.Profile()
        profile.runcall(arrive_direct)
        pstats.Stats(profile).sort_stats("cumulative").print_stats(35)

    def switch():
        for target in (other, cid):
            window.list.select_row(next(r for r in (window.list.get_row_at_index(i) for i in range(5)) if r and r.cid == target))
            settle(0.0)
    timed("Hin- und zurückwechseln", switch)
    print(f"Ergebnis: öffnen {first:.0f} ms, fetched {min(direct):.0f} ms")

    # Only what is around the place read is drawn; scrolled up it goes on, and nothing jumps
    settle(0.5)
    adjustment = window.scroller.get_vadjustment()
    rows = window.blocks

    def quick(label, action, limit=100):
        assert min(standstill(label, action) for _ in range(3)) <= limit, label
    news = [{"chat": cid, "receipt": True}]
    count = [0]

    def tick():
        count[0] += 1
        mine = [m for m in erika.chats[cid]["messages"] if m["from"] == "erika"][-1]
        mine["status"] = "gesendet" if count[0] % 2 else "wartet"
        window.fetched(news)

    def message():
        count[0] += 1
        erika.chats[cid]["messages"].append({"from": "bernd", "text": "Noch eine lange Nachricht. " * 20, "at": int(time.time()), "mid": f"lang{count[0]}"})
        window.fetched(news)
    kept = {k: w for k, (_s, w) in rows.items()}
    quick("Ein Haken", tick)
    changed = [k for k, w in kept.items() if k in window.blocks and window.blocks[k][1] is not w]
    assert len(changed) == 1, f"mehr als eine Blase neu gebaut: {changed}"
    quick("Eine neue Nachricht", message)
    assert window.stick and adjustment.get_value() >= adjustment.get_upper() - adjustment.get_page_size() - 2
    settle(0.5)
    assert len(window.blocks) < 150 and not any("Nummer 0 " in t for t in texts(window.bubbles) if t)

    def where():
        """The first block wholly to be seen, and where it stands in the window."""
        for key, (_s, widget) in window.blocks.items():
            ok, bounds = widget.compute_bounds(window.scroller)
            if ok and bounds.get_y() >= 0:
                return key, bounds.get_y()
        raise AssertionError("nichts gezeichnet, wo gelesen wird")
    before = window.start
    for direction in (-1, 1):
        for step in range(120):
            key, y = where()
            adjustment.set_value(adjustment.get_value() + direction * 140)
            settle(0.05)
            assert key in window.blocks, "was gelesen wird, ist weg"
            until(lambda: abs(window.blocks[key][1].compute_bounds(window.scroller)[1].get_y() - y) > 1, 2)          # a busy computer draws the next picture later
            now = window.blocks[key][1].compute_bounds(window.scroller)[1].get_y()
            assert abs(now - (y - direction * 140)) <= 2, f"gesprungen: {step}, {y} → {now}, start {window.start}"
            assert len(window.blocks) < 150, len(window.blocks)
        if direction < 0:
            assert window.start < before - 30, window.start
            key, y = where()
            quick("Hochgescrollt: ein Haken", tick)
            quick("Hochgescrollt: eine neue Nachricht", message)
            assert window.new_pill.get_visible() and not window.stick
            assert key in window.blocks and abs(window.blocks[key][1].compute_bounds(window.scroller)[1].get_y() - y) <= 2, "der Platz ging verloren"
    # a swipe upwards, frame by frame: what is drawn on fits between the frames, and keeps up
    took, real, left, begun = [], window.show_conversation, [150], window.start

    def drawn(*args, **more):
        start = time.perf_counter()
        real(*args, **more)
        took.append((time.perf_counter() - start) * 1000)

    def frame(*_):
        adjustment.set_value(adjustment.get_value() - 60)
        left[0] -= 1
        return left[0] > 0
    window.show_conversation = drawn
    window.scroller.add_tick_callback(frame)
    until(lambda: not left[0])
    del window.show_conversation
    middle = sorted(took)[len(took) // 2]
    print(f"{'Hochwischen: ein Schub':<44} {middle:8.1f} ms (Mitte aus {len(took)}, längster {max(took):.0f})")
    assert window.start < begun and middle < 34, middle
    where()
    # the scroll bar drawn to the very beginning and into the middle
    quick("Leiste an den Anfang", lambda: adjustment.set_value(0), 150)
    until(lambda: window.start == 0 and any("Nummer 0 " in t for t in texts(window.bubbles) if t))
    adjustment.set_value(adjustment.get_upper() / 2)
    until(lambda: LONG * 0.3 < window.start < LONG * 0.7)
    settle(0.5)
    where()
    window.to_end()
    until(lambda: window.stick and window.drawn_to is None and "Noch eine lange" in " ".join(t for t in texts(window.bubbles) if t))
    settle(0.5)
    assert adjustment.get_value() >= adjustment.get_upper() - adjustment.get_page_size() - 2
    # an earlier message pinned: a click on the bar goes there, even if it was not drawn
    window.list.select_row(next(r for r in (window.list.get_row_at_index(i) for i in range(5)) if r and r.cid == other))
    settle(0.3)
    erika.chats[cid]["nachricht_angeheftet"] = "test00010"
    window.list.select_row(next(r for r in (window.list.get_row_at_index(i) for i in range(5)) if r and r.cid == cid))
    settle(0.5)
    assert window.start > 10
    assert erika.pinned_message(cid)
    window.to_pinned()
    until(lambda: "test00010" in window.bubble_of)
    settle(0.5)
    ok, bounds = window.bubble_of["test00010"].compute_bounds(window.scroller)
    assert ok and 0 <= bounds.get_y() < 120, bounds.get_y()
    print("Stückweise laden: in Ordnung")
    window.stop()


if __name__ == "__main__":
    main()
