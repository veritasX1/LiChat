"""Card 07ecc820 on Ubuntu: invisible ink and spoilers – glittering grains instead of letters, a click uncovers, after a while
and on leaving the conversation it is covered again; still and only fading with „Animationen“ off; nothing drawn out of sight.
Invented people, a server in this process, never a real screen – started like test_gui_lang.py. [--shots DIR]"""
import os
import sys
import threading
import time
from pathlib import Path

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from wsgiref.simple_server import make_server

import gi

gi.require_version("Graphene", "1.0")
from gi.repository import Adw, Graphene, Gtk

from lichat import app as app_module
from lichat import ink as ink_module
from lichat.account import Account
from lichat_server.app import create_app

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else Path(SCRATCH) / "bilder"


def picture(widget, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    width, height = widget.get_width(), widget.get_height()
    snapshot = Gtk.Snapshot()
    snapshot.scale(2, 2)
    Gtk.WidgetPaintable.new(widget).snapshot(snapshot, width, height)
    texture = widget.get_native().get_renderer().render_texture(snapshot.to_node(), Graphene.Rect().init(0, 0, width * 2, height * 2))
    texture.save_to_png(str(SHOTS / name))


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, bernd = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("erika", "bernd"))
    cid = bernd.start(["erika"])
    bernd.send(cid, "Wir schenken Erika die Karten fürs Konzert 🎁, aber psst, davon weiß bis zum Wochenende wirklich noch niemand etwas!", effect="tinte")
    bernd.send(cid, "Der Mörder ist ||immer der Gärtner||, wetten?")
    erika.fetch()
    erika.send(cid, "Ich bringe die Torte mit", effect="tinte")

    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Tinte")
    app.register(None)
    window = app_module.Window(app, account=erika, folder=Path(SCRATCH) / "erika")
    window.set_setting("erklaert", True)
    window.present()
    settle(1)
    window.open_chat(cid)
    settle(1)
    messages = erika.chats[cid]["messages"]
    inks = [window.inks[m["mid"]] for m in messages if m.get("text")]
    assert len(inks) == 3 and all(i.open == 0 and 'fgalpha="1"' in i.label.get_label() for i in inks)
    manager = Adw.StyleManager.get_default()
    for scheme, name in ((Adw.ColorScheme.FORCE_LIGHT, "hell"), (Adw.ColorScheme.FORCE_DARK, "dunkel")):
        manager.set_color_scheme(scheme)
        until(lambda: window.has_css_class("lichat-dark") == (name == "dunkel"))
        settle(0.8)
        picture(window.scroller, f"tinte-{name}.png")
    inks = [window.inks[m["mid"]] for m in messages if m.get("text")]

    # the covered places: every line of the long one, only the spoiler's part of the second
    long, spoiler, mine = inks
    assert len(long.areas(long)) >= 2 and len(spoiler.areas(spoiler)) == 1
    assert 20 < spoiler.areas(spoiler)[0].get_x() and spoiler.areas(spoiler)[0].get_width() < spoiler.get_width() * 0.6

    # marking everything must not bring the letters out
    long.label.grab_focus()
    long.label.select_region(0, -1)
    settle(0.3)
    picture(window.scroller, "tinte-markiert.png")
    long.label.select_region(0, 0)

    print("aktiv", window.is_active(), "Animationen", mine.moving())
    assert mine.moving()
    if window.is_active():
        before = mine.time
        settle(0.6)
        assert mine.time > before, "bewegt sich nicht"
    # what one picture costs in Python with all three
    start = time.perf_counter()
    for _ in range(100):
        for i in inks:
            i.draw(Gtk.Snapshot(), i)
    print(f"ein Bild, drei Blasen: {(time.perf_counter() - start) * 10:.2f} ms")

    # a click: the grains fly apart, the text comes – and after its time it is covered again
    ink_module.OPENS, seconds = 3.0, app_module.seconds_shown
    app_module.seconds_shown = lambda _n: 5
    mine.tap = (40, 12)
    assert window.bubble_link(mine.label, "lichat-spoiler:0", messages[-1]) is True
    for k in (1, 2, 3):
        until(lambda: mine.open > 0.22 * k)
        picture(window.scroller, f"tinte-stiebt-{k}.png")
    ink_module.OPENS = 0.75
    until(lambda: mine.open == 1 and "fgalpha" not in mine.label.get_label())
    settle(0.3)
    assert not mine.ticking and not mine.waiting, "die Uhr läuft weiter"
    picture(window.scroller, "tinte-offen.png")
    until(lambda: mine.open == 0 and 'fgalpha="1"' in mine.label.get_label())
    assert not window.spoilers

    # leaving the conversation covers at once
    app_module.seconds_shown = seconds
    window.bubble_link(mine.label, "lichat-spoiler:0", messages[-1])
    until(lambda: mine.open == 1)
    window.show_conversation()                                   # drawn anew in between: stays uncovered
    assert "fgalpha" not in window.inks[messages[-1]["mid"]].label.get_label()
    window.current = None
    window.show_conversation()
    assert not window.spoilers
    window.open_chat(cid)
    settle(0.5)
    mine = window.inks[messages[-1]["mid"]]
    assert 'fgalpha="1"' in mine.label.get_label()

    # „Animationen“ off: the grains stand still, uncovering only fades
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    settle(0.6)
    before = mine.time
    settle(0.6)
    assert mine.time == before and not mine.ticking
    window.bubble_link(mine.label, "lichat-spoiler:0", messages[-1])
    until(lambda: mine.open == 1)
    assert mine.time == before
    Gtk.Settings.get_default().set_property("gtk-enable-animations", True)
    settle(0.6)

    # scrolled out of sight it rests
    for n in range(40):
        erika.chats[cid]["messages"].append({"from": "bernd", "text": f"Zeile {n}", "at": int(time.time()), "mid": f"{n:016x}"})
    window.show_conversation()
    settle(1.2)
    first = window.inks[messages[0]["mid"] if messages[0].get("text") else messages[1]["mid"]]
    assert not first.busy() and not first.ticking
    settle(0.5)
    window.current = None
    window.show_conversation()
    assert not first.ticking and not first.waiting
    print("Tinte: bestanden, Bilder in", SHOTS)


if __name__ == "__main__":
    code = 1
    try:
        main()
        code = 0
    except BaseException:
        import traceback
        traceback.print_exc()
    sys.stdout.flush()
    os._exit(code)
