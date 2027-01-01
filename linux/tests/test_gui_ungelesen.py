"""„↑ 24 ungelesene Nachrichten“ (300129f8) in the real window: it is there when the first of them is above what is shown, stays while others come
in and the conversation is drawn anew, and goes once one is up there. Invented people, own server; only without a screen (test_gui_lang.py)."""
import json
import os
import sys
import threading
import traceback
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until
from gi.repository import Adw, Graphene, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def shot(window, name):
    if "--shots" in sys.argv:
        snapshot, size = Gtk.Snapshot(), (window.get_width(), window.get_height())
        Gtk.WidgetPaintable.new(window).snapshot(snapshot, *size)
        window.get_native().get_renderer().render_texture(snapshot.to_node(), Graphene.Rect().init(0, 0, *size)).save_to_png(f"{sys.argv[-1]}/{name}.png")


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    erika, max_, paula = (Account.register(Path(SCRATCH) / n, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), n) for n in ("erika", "max", "paula"))
    cid, other = max_.start(["erika"]), paula.start(["erika"])
    for n in range(28):
        max_.send(cid, f"Alte Zeile {n}")
    paula.send(other, "Hallo")
    erika.fetch()
    erika.mark_read(cid), erika.mark_read(other)
    (erika.folder / "einstellungen.json").write_text(json.dumps({"erklaert": True, "updates": False, "updates_gefragt": True}))
    app_module.DEFAULTS["erklaert"] = True
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Ungelesen")
    app.register(None)
    window = app_module.Window(app, account=erika, folder=erika.folder, separate=True)
    window.set_default_size(900, 640)
    window.present()
    window.open_chat(other)
    settle(0.8)
    pill, scroll = window.first_pill, window.scroller.get_vadjustment()
    seen = []
    pill.connect("notify::visible", lambda *_: seen.append(pill.get_visible()))

    def unread(count, word):
        """[count] come while another conversation is open; then theirs is opened."""
        window.open_chat(other)
        settle(0.4)
        assert not pill.get_visible(), "im anderen Gespräch"
        erika.mark_read(cid)                # the window by itself only does while it is in front, and here nothing ever is
        for n in range(count):
            max_.send(cid, f"{word} {n}")
        try:
            until(lambda: erika.unread(cid) == count)
        except AssertionError:
            raise AssertionError(f"{word}: {erika.unread(cid)} statt {count} ungelesen, zuletzt {erika.chats[cid]['messages'][-1].get('text')}, {window.notice.get_label()}") from None
        settle(0.3)
        seen.clear()
        window.open_chat(cid)

    def up():
        """The first of them, as far as it is below the upper edge."""
        return next((y - scroll.get_value() for key, y, _h in window.places() if key == pill.target), None)

    unread(24, "Neu")
    until(pill.get_visible)
    settle(2)
    assert pill.get_visible() and pill.get_label() == "↑ 24 ungelesene Nachrichten" and seen == [True], (seen, pill.get_label())
    assert (up() or -1) < 0 and window.at_end()
    shot(window, "300-knopf")

    max_.send(cid, "Noch eine")
    until(lambda: erika.chats[cid]["messages"][-1].get("text") == "Noch eine")
    settle(1)
    assert pill.get_visible() and pill.get_label() == "↑ 24 ungelesene Nachrichten", "eine neue nimmt ihn nicht weg"
    erika.send(cid, "Meine")
    settle(1)
    assert pill.get_visible(), "eine eigene auch nicht"
    first = pill.target
    erika.delete_message(cid, first)
    window.show_conversation()
    settle(0.5)
    assert pill.get_visible() and pill.get_label() == "↑ 23 ungelesene Nachrichten" and pill.target != first, "Gelöschtes zählt nicht mit"

    scroll.set_value(scroll.get_value() - 60)
    settle(0.5)
    assert pill.get_visible(), "ein Stück hoch: noch nicht da"
    for _ in range(200):
        if not pill.get_visible():
            break
        scroll.set_value(max(0, scroll.get_value() - 60))
        settle(0.03)
    assert not pill.get_visible() and 0 <= up() < 120, up()
    window.to_end()
    window.show_conversation()
    settle(1)
    assert not pill.get_visible(), "gesehen ist gesehen"

    unread(24, "Zweite")
    until(pill.get_visible)
    pill.emit("clicked")
    settle(1)
    assert not pill.get_visible() and 0 <= up() < 120, up()
    shot(window, "300-oben")

    unread(2, "Kurz")
    settle(1.5)
    assert not pill.get_visible() and seen == [], "beide sind zu sehen: er blitzt auch nicht auf"

    unread(120, "Viele")                    # more than are drawn at first
    until(pill.get_visible)
    assert pill.get_label() == "↑ 120 ungelesene Nachrichten" and pill.target not in window.blocks
    pill.emit("clicked")
    settle(1.5)
    assert not pill.get_visible() and 0 <= up() < 120, up()

    unread(24, "Dritte")
    until(pill.get_visible)
    window.start_composing()
    settle(0.5)
    assert not pill.get_visible(), "nicht in „Neue Nachricht“"
    erika.mark_read(cid)
    window.open_chat(cid)
    settle(1)
    assert not pill.get_visible(), "gelesen sind sie jetzt"
    window.open_chat(other)
    settle(0.5)
    assert not pill.get_visible()
    print("ALLES OK", flush=True)


try:
    main()
except BaseException:
    traceback.print_exc()
    os._exit(1)
os._exit(0)
