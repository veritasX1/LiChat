"""Errors are said by a screen reader and stay while they are true (5c5a0aab); 44 px to hit, looking as before (2152b684). Invented people."""
import io
import threading
from pathlib import Path
from unittest import mock
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from test_gui_fotos import shot

from gi.repository import Adw, GLib, Gtk  # noqa: E402
from PIL import Image  # noqa: E402

from lichat import app as app_module, photo_view  # noqa: E402
from lichat.account import NO_WAY, Account  # noqa: E402
from lichat.fehlertext import NO_ROOM, UNKNOWN  # noqa: E402
from lichat.sticker import StickerError  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def reach(window, button):
    """How far from its middle a click still lands on that button: up, down, left, right."""
    ok, place = button.compute_bounds(window)
    assert ok
    x, y = place.get_x() + place.get_width() / 2, place.get_y() + place.get_height() / 2

    def hit(dx, dy):
        found = window.pick(x + dx, y + dy, Gtk.PickFlags.DEFAULT)
        return found is not None and (found is button or found.is_ancestor(button))
    return [next((n for n in range(60) if not hit(dx * n, dy * n)), 60) for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0))]


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, max_, eva = (Account.register(Path(SCRATCH) / name, url, server.store.create_invite(), name) for name in ("erika", "max", "eva"))
    cid, other = erika.start(["max"]), erika.start(["eva"])
    Adw.init()
    app_module.load_css()
    app_module.DEFAULTS["erklaert"] = True
    app = Adw.Application(application_id="de.example.LiChatBedienung")
    app.register()
    window = app_module.Window(app, folder=Path(SCRATCH) / "erika")
    window.present()
    until(lambda: window.account is not None, 10)
    window.open_chat(cid)
    settle(0.6)
    account = window.account

    # --- said, once; „no connection“ goes along into the next conversation, anything else does not
    assert window.notice.get_accessible_role() == Gtk.AccessibleRole.STATUS
    with mock.patch.object(Gtk.Label, "announce", autospec=True) as said:
        window.show_notice("Etwas ging nicht")
        window.show_notice("Etwas ging nicht")
        assert [call.args[-2] for call in said.call_args_list] == ["Etwas ging nicht"], said.call_args_list
    window.open_chat(other)
    settle(0.2)
    assert not window.notice.get_visible()
    window.no_way(NO_WAY)
    window.open_chat(cid)
    assert window.notice.get_visible() and window.notice.get_label() == NO_WAY
    window.fetched([])
    assert not window.notice.get_visible()

    # what is wrong with a sticker is still said (Michelle 30.12.), and a full disk in words of its own
    for error, words in ((StickerError("Sticker zu groß (höchstens 1 MB)"), "Sticker zu groß (höchstens 1 MB)"), (OSError(28, "No space left on device"), NO_ROOM), (StickerError(), UNKNOWN)):
        with mock.patch.object(account.stickers, "set_keep", side_effect=error):
            window.on_keep_setting(mock.Mock(), GLib.Variant.new_string("tag"))
        assert window.notice.get_visible() and window.notice.get_label() == words, (error, window.notice.get_label())
    window.show_notice(None)

    # --- to hit: 44 high each, as wide as there is room
    window.input.set_text("")
    settle(0.3)
    for name, button, wide in (("Anhang", window.attach_button, 44), ("Mikrofon", window.mic, 44), ("Menü", window.menu_button, 36), ("Filter", window.filter_button, 36),
                               ("Information", window.info, 36)):
        up, down, left, right = reach(window, button)
        print(name, up, down, left, right, flush=True)
        assert up + down >= 44 and left + right >= wide, name
    # a waiting photo: „entfernen“ in its corner, the rest of it still opens the options
    raw = io.BytesIO()
    Image.new("RGB", (300, 300), "#3a7d44").save(raw, "JPEG")
    window.set_staged([photo_view.Staged(raw.getvalue()).ready()])
    settle(0.5)
    away = next(w for w in walk(window.pane) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-staged-away"))
    photo = next(w for w in walk(window.pane) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-staged"))
    up, down, left, right = reach(window, away)
    print("Foto entfernen", up, down, left, right, flush=True)
    assert up + down >= 44 and left + right >= 44
    ok, place = photo.compute_bounds(window)
    found = window.pick(place.get_x() + 20, place.get_y() + place.get_height() - 20, Gtk.PickFlags.DEFAULT)
    assert found is photo or found.is_ancestor(photo)
    shot(window, "bedienung-0-foto.png")
    window.set_staged([])
    settle(0.3)

    window.input.set_text("Hallo")
    settle(0.3)
    print("Senden", *reach(window, window.send_button), flush=True)
    up, down, left, right = reach(window, window.send_button)
    assert up + down >= 44 and left + right >= 42
    shot(window, "bedienung-1-senden.png")
    with mock.patch.object(account.server, "call", side_effect=app_module.LiChatError(NO_WAY)):
        window.send()
        until(lambda: any(isinstance(w, Gtk.Button) and w.has_css_class("lichat-failed") for w in walk(window.bubbles)), 15)
        settle(0.4)
        failed = next(w for w in walk(window.bubbles) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-failed"))
        print("Nicht gesendet", *reach(window, failed), flush=True)
        up, down, left, right = reach(window, failed)
        assert up + down >= 40 and failed.get_accessible_role() == Gtk.AccessibleRole.BUTTON
        shot(window, "bedienung-2-nicht-gesendet.png")
    assert dict(photo_view.MarkupWindow.TOOLS)["linie"] == "Linie"          # 464e5feb
    print("ALLES OK", flush=True)
    import os
    os._exit(0)


if __name__ == "__main__":
    main()
