"""Card 32c97057 on Ubuntu: stickers in the real window against a real server in this process, with invented people and
only test data made here (no pack from the net, never cdn.signal.org – the Signal download is swapped).

    RT=$(mktemp -d); env -u DISPLAY XDG_RUNTIME_DIR=$RT GDK_BACKEND=wayland dbus-run-session -- bash -c "mutter --headless
        --wayland --no-x11 --wayland-display=stk --virtual-monitor 1280x900 & sleep 2; test -S $RT/stk &&
        WAYLAND_DISPLAY=$RT/stk python3 tests/test_gui_sticker.py [--shots DIR] [--dunkel]"
"""

import gzip
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

SCRATCH = tempfile.mkdtemp(prefix="lichat-sticker-gui-")
os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = SCRATCH
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "linux"))
sys.path.insert(0, str(ROOT / "server"))

import nie_echt  # noqa: E402,F401  never the real camera or microphone
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Graphene", "1.0")
from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gtk  # noqa: E402
from PIL import Image  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat import sticker  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


class Threading(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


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
        settle(0.1)
        if check():
            return True
    raise AssertionError("nicht eingetreten")


def shot(widget, name):
    if SHOTS is None:
        return
    SHOTS.mkdir(parents=True, exist_ok=True)
    for _attempt in range(10):
        settle(0.2)
        width, height = widget.get_width(), widget.get_height()
        snapshot = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(widget).snapshot(snapshot, width, height)
        node = snapshot.to_node()
        if node is not None:
            widget.get_native().get_renderer().render_texture(node, Graphene.Rect().init(0, 0, width, height)).save_to_png(str(SHOTS / name))
            return


def dialog_shot(window, name):
    """An Adw.Dialog lies over the window – the window's picture shows it."""
    shot(window, name)


def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def texts(widget):
    return [w.get_label() for w in walk(widget) if isinstance(w, Gtk.Label)]


# ---------------------------------------------------------------------------------------------- test data, made here

def face(color, size=512, frames=1):
    """A round test face on transparency (our own drawing)."""
    from PIL import ImageDraw
    out = []
    for n in range(frames):
        image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((40, 40, size - 40, size - 40), fill=color)
        eye = 30 + 20 * (n % 2)
        draw.ellipse((size * 0.32 - 20, size * 0.38 - eye / 2, size * 0.32 + 20, size * 0.38 + eye / 2), fill=(30, 30, 30, 255))
        draw.ellipse((size * 0.68 - 20, size * 0.38 - eye / 2, size * 0.68 + 20, size * 0.38 + eye / 2), fill=(30, 30, 30, 255))
        draw.arc((size * 0.28, size * 0.45, size * 0.72, size * 0.75), 10, 170, fill=(30, 30, 30, 255), width=14)
        out.append(image)
    return out


def webp(color, animated=False):
    images = face(color, frames=4 if animated else 1)
    out = io.BytesIO()
    if animated:
        images[0].save(out, "WEBP", save_all=True, append_images=images[1:], duration=150, loop=0, lossless=True)
    else:
        images[0].save(out, "WEBP", lossless=True)
    return out.getvalue()


def apng(color):
    images = face(color, frames=3)
    out = io.BytesIO()
    images[0].save(out, "PNG", save_all=True, append_images=images[1:], duration=200, loop=0)
    return out.getvalue()


def tgs():
    lottie = {"v": "5.5.2", "fr": 60, "ip": 0, "op": 60, "w": 512, "h": 512, "layers": [], "meta": {"g": "Testwerkzeug"}}
    return gzip.compress(json.dumps(lottie).encode())


def webm():
    try:
        result = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=0x34c759:s=256x256:d=1:r=10",
                                 "-c:v", "libvpx-vp9", "-b:v", "200k", "-f", "webm", "pipe:1"], capture_output=True, timeout=60)
    except OSError:
        return None
    return result.stdout if result.returncode == 0 else None


def wastickers(name, colors):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("title.txt", name)
        archive.writestr("author.txt", "LiSoftware Test")
        archive.writestr("tray.png", Image.new("RGBA", (96, 96), (255, 0, 0, 255)).tobytes())
        for n, color in enumerate(colors):
            archive.writestr(f"{n + 1:02d}.webp", webp(color, animated=n == 0))
    return out.getvalue()


def headless_only():
    """Never on a real screen (Michelle 10.10.: test windows opened on Olaf's desktop when the socket was not found):
    only a Wayland socket given as an absolute path, GDK_BACKEND=wayland, no X display to fall back to."""
    if os.environ.get("GDK_BACKEND") == "broadway" and os.environ.get("BROADWAY_DISPLAY") and not os.environ.get("DISPLAY") \
            and not os.environ.get("WAYLAND_DISPLAY"):
        return            # gtk4-broadwayd: never a real screen either
    socket = os.environ.get("WAYLAND_DISPLAY", "")
    if os.environ.get("DISPLAY") or os.environ.get("GDK_BACKEND") != "wayland" or not os.path.isabs(socket) \
            or not os.path.exists(socket):
        sys.exit("Abbruch: nur headless – WAYLAND_DISPLAY als absoluter Pfad auf den Test-Socket, GDK_BACKEND=wayland, ohne DISPLAY")


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    people = Path(SCRATCH) / "andere"
    bernd = Account.register(people / "bernd", url, server.store.create_invite(), "bernd")
    folder = Path(SCRATCH) / "erika"
    erika = Account.register(folder, url, server.store.create_invite(), "erika")
    (folder / "einstellungen.json").write_text(json.dumps({"erklaert": True, "hintergrund": False}))
    files = Path(SCRATCH) / "dateien"
    files.mkdir()

    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.StickerTest")
    app.register(None)
    if "--dunkel" in sys.argv:
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    dark = "-dunkel" if "--dunkel" in sys.argv else ""
    window = app_module.Window(app, account=erika, folder=folder)
    window.set_default_size(1100, 820)
    window.present()
    settle(0.5)

    cid = bernd.start(["erika"])
    bernd.send(cid, "Hast du die neuen Sticker gesehen?")
    until(lambda: cid in erika.chats and erika.chats[cid]["messages"])
    window.open_chat(cid)
    settle(0.3)
    animated_by_default = Gtk.Settings.get_default().get_property("gtk-enable-animations")

    # 1. Bernd sends an animated WebP from a Signal pack, a TGS and an APNG – no bubble, moving, the TGS honestly still.
    bstore = bernd.stickers
    signal_key = "ab" * 32
    signal_id = "cd" * 16
    pid = bstore.add_pack({"name": "Testgesichter", "autor": "Test", "quelle": "signal",
                           "sticker": [(webp((255, 200, 0, 255), animated=True), "image/webp", "😀")],
                           "signal": {"id": signal_id, "key": signal_key}})
    first = bstore.index()["pakete"][0]["sticker"][0]["id"]
    bernd.send_sticker(cid, first)
    tgs_pack = sticker.parse_files([("hallo.tgs", tgs()), ("winken.png", apng((90, 160, 255, 255)))], "Telegram-Test")
    bstore.add_pack(tgs_pack)
    for entry in bstore.index()["pakete"][-1]["sticker"]:
        bernd.send_sticker(cid, entry["id"])
    until(lambda: sum(1 for m in erika.chats[cid]["messages"] if (m.get("anhang") or {}).get("art") == "sticker") == 3)
    until(lambda: len([k for k in window.sticker_shown]) >= 3)
    window.show_conversation()
    settle(0.6)
    stickers = [w for w in walk(window.bubbles) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-sticker-button")]
    assert len(stickers) == 3, len(stickers)
    for button in stickers:
        assert not any(w.has_css_class("lichat-bubble") for w in walk(button)), "Sticker ohne Blase"
    kinds = [v[0] for v in window.sticker_shown.values()]
    assert sorted(kinds) == ["frames", "frames", "tgs"], kinds
    moving = [v for v in window.sticker_shown.values() if v[0] == "frames" and len(v[2]) > 1]
    if animated_by_default:
        assert len(moving) == 2, "WebP und APNG laufen in Schleife"
        seen = set()
        for _ in range(10):          # the transcript may be rebuilt meanwhile – always the bubble that is there now
            first_sticker = [w for w in walk(window.bubbles) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-sticker-button")][0]
            seen.add(id([w for w in walk(first_sticker) if isinstance(w, Gtk.Image)][0].get_paintable()))
            settle(0.1)
        assert len(seen) > 1, "Bild wechselt nicht"
    assert "Animierter Sticker" in texts(window.bubbles)
    label = stickers[0].get_property("tooltip-text")
    assert label == "Sticker aus „Testgesichter“", label
    assert "Sticker" in erika.describe(erika.chats[cid]["messages"][-1])
    shot(window, f"s01-verlauf{dark}.png")
    for button in [w for w in walk(window.bubbles) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-sticker-button")]:
        assert button.get_width() == 160 and button.get_height() == 160, (button.get_width(), button.get_height())

    # Reduced motion: only the first frame.
    settings = Gtk.Settings.get_default()
    settings.set_property("gtk-enable-animations", False)
    window.sticker_shown.clear()
    window.show_conversation()
    until(lambda: len(window.sticker_shown) >= 3)
    assert all(len(v[2]) == 1 for v in window.sticker_shown.values() if v[0] == "frames"), "Standbild bei reduzierter Bewegung"
    settings.set_property("gtk-enable-animations", animated_by_default)
    window.sticker_shown.clear()
    window.show_conversation()
    until(lambda: len(window.sticker_shown) >= 3)

    # 4. A received sticker: „Zu meinen Stickern“ and „Paket „Testgesichter“ übernehmen …“ (asks first, names the server).
    received = [m for m in erika.chats[cid]["messages"] if (m.get("anhang") or {}).get("art") == "sticker"][0]
    stickers = [w for w in walk(window.bubbles) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-sticker-button")]
    stickers[0].emit("clicked")
    settle(0.3)
    labels = [w.get_label() for w in walk(window.sticker_menu.get_child()) if isinstance(w, Gtk.Button)]
    assert labels == ["Zu meinen Stickern", "Paket „Testgesichter“ übernehmen …"], labels
    shot(window.sticker_menu, f"s02-empfangen-menue{dark}.png")
    [w for w in walk(window.sticker_menu.get_child()) if isinstance(w, Gtk.Button)][0].emit("clicked")
    until(lambda: len(erika.stickers.index()["meine"]) == 1)
    assert erika.stickers.index()["meine"][0]["paket"]["name"] == "Testgesichter"
    # the message menu (right click) has them too
    window.message_menu(cid, received, window.bubble_of[received["mid"]])
    assert "Zu meinen Stickern" in [w.get_label() for w in walk(window.open_menu.get_child()) if isinstance(w, Gtk.Button)]
    settle(0.2)
    window.open_menu.popdown()
    # the Signal pack: nothing loaded before „Laden“; a test pack from our own encryption instead of cdn.signal.org
    asked = []

    def fake_get(address):
        asked.append(address)
        assert address.startswith(sticker.SIGNAL_CDN + "/" + signal_id)
        if address.endswith("manifest.proto"):
            return sticker.signal_encrypt(sticker.signal_manifest("Testgesichter", "Test", [(0, "😀"), (1, "🙂")]), signal_key)
        return sticker.signal_encrypt(webp((255, 120 * int(address[-1]), 0, 255)), signal_key)
    window.signal_get = fake_get
    window.sticker_actions(received["anhang"])[1][1]()
    settle(0.3)
    assert window.signal_question.get_body() == "Signal (cdn.signal.org) sieht deine Internetadresse und welches Paket du lädst. Danach bleibt alles auf diesem Gerät."
    dialog_shot(window, f"s03-signal-rueckfrage{dark}.png")
    assert asked == []
    window.signal_question.emit("response", "abbrechen")
    window.signal_question.force_close()
    settle(0.3)
    assert asked == [], "ohne „Laden“ kein Netz"
    window.sticker_actions(received["anhang"])[1][1]()
    settle(0.2)
    window.signal_question.emit("response", "laden")
    window.signal_question.force_close()
    until(lambda: getattr(window, "pack_dialog", None) is not None)
    dialog, name = window.pack_dialog
    assert name.get_text() == "Testgesichter" and "2 Sticker" in dialog.get_body(), dialog.get_body()
    settle(0.5)
    dialog_shot(window, f"s04-paket-vorschau{dark}.png")
    dialog.emit("response", "hinzufuegen")
    dialog.force_close()
    assert [p["name"] for p in erika.stickers.index()["pakete"]] == ["Testgesichter"]
    window.pack_dialog = None
    if window.sticker_drawer_popover is not None:
        window.sticker_drawer_popover.popdown()
    settle(0.3)

    # 2./3. The drawer at ⊕: Zuletzt (empty, friendly), Meine, the pack; own sticker from a test photo; import a .wastickers.
    menu = window.attachment_menu(window.attach_button)
    settle(0.2)
    entries = [c.get_child().get_last_child().get_first_child().get_label() for c in walk(menu.get_child()) if isinstance(c, Gtk.Button)]
    assert entries[1:5] == ["Fotos", "Sticker", "Audio", "Dateien"], entries        # then the ways without a network
    shot(menu, f"s05-plus-menue{dark}.png")
    menu.popdown()
    settle(0.2)
    drawer = window.sticker_drawer(window.attach_button, "zuletzt")
    settle(0.4)
    assert list(window.drawer_tabs) == ["zuletzt", "meine", "paket:" + signal_id], list(window.drawer_tabs)
    assert any("Noch keine eigenen Sticker" in (t or "") for t in texts(drawer.get_child()))
    shot(drawer, f"s06-ablage-leer{dark}.png")
    window.drawer_tabs["paket:" + signal_id].set_active(True)
    settle(0.6)
    assert window.drawer_stack.get_visible_child_name() == "paket:" + signal_id
    shot(drawer, f"s07-ablage-paket{dark}.png")
    drawer.popdown()
    settle(0.2)

    photo = files / "testfoto.jpg"
    test_photo = Image.new("RGB", (1200, 900), (250, 250, 250))
    from PIL import ImageDraw
    ImageDraw.Draw(test_photo).ellipse((350, 200, 850, 700), fill=(230, 80, 60))
    test_photo.save(photo)
    dialog = window.photo_sticker(photo)
    _dialog, made, shapes, grounds, backdrop = window.photo_sticker_dialog
    until(lambda: "quadrat" in made)
    toggles = [w for w in walk(shapes) if isinstance(w, Gtk.ToggleButton)]
    assert [t.get_label() for t in toggles][:3] == ["Quadratisch", "Rund", "Freigestellt"]
    toggles[2].set_active(True)
    until(lambda: "freistellen" in made, 30)
    settle(0.3)
    assert dialog.get_body() != "Das Karomuster gehört zum Bild. Mit „Ohne Karomuster“ verschwindet es, das ist schon gewählt."
    dialog_shot(window, f"s08-aus-foto{dark}.png")
    [w for w in walk(grounds) if isinstance(w, Gtk.ToggleButton)][2].set_active(True)
    assert backdrop.has_css_class("lichat-sticker-bg-dunkel")
    dialog_shot(window, f"s08b-aus-foto-dunkel{dark}.png")
    cut = Image.open(io.BytesIO(made["freistellen"]))
    assert cut.size == (512, 512) and cut.getpixel((2, 2))[3] == 0, "freigestellt"
    dialog.emit("response", "hinzufuegen")
    dialog.force_close()
    settle(0.4)
    assert len(erika.stickers.index()["verlauf"]) == 1
    drawer = window.sticker_drawer_popover
    assert window.sticker_page == "zuletzt" and drawer.get_visible()
    settle(0.5)
    shot(drawer, f"s09-ablage-zuletzt{dark}.png")
    own = erika.stickers.index()["verlauf"][0]["id"]
    # right click: Anheften, then Lösen
    cell = [w for w in walk(window.drawer_stack.get_visible_child()) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-sticker-cell")][0]
    cell.show_sticker_menu()
    settle(0.2)
    popover, group = window.sticker_context
    assert group.lookup_action("anheften") and group.lookup_action("entfernen")
    group.activate_action("anheften", None)
    popover.popdown()
    settle(0.3)
    assert erika.stickers.index()["verlauf"][0]["angeheftet"] is True
    assert "★" in texts(window.drawer_stack.get_visible_child())
    # a click sends it – into the chat, Bernd gets a sticker
    bernd.fetch()
    cell = [w for w in walk(window.drawer_stack.get_visible_child()) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-sticker-cell")][0]
    cell.emit("clicked")
    until(lambda: erika.chats[cid]["messages"][-1].get("from") == "erika"
          and erika.tick(cid, erika.chats[cid]["messages"][-1])[0] != "wartet")
    got = [n for n in bernd.fetch() if n.get("anhang")]
    assert got and got[-1]["anhang"]["art"] == "sticker" and got[-1]["anhang"]["mime"] == "image/webp"
    until(lambda: any(m.get("from") == "erika" for m in erika.chats[cid]["messages"] if (m.get("anhang") or {}).get("id") in window.sticker_shown))
    settle(0.4)
    shot(window, f"s10-gesendet{dark}.png")

    # a saved picture with a burnt-in checkerboard: found, „Ohne Karomuster“ chosen by itself
    if any(t.get_label() == "Ohne Karomuster" for t in toggles):
        fake = Image.new("RGB", (640, 640))
        cells = ImageDraw.Draw(fake)
        for y in range(0, 640, 16):
            for x in range(0, 640, 16):
                cells.rectangle((x, y, x + 15, y + 15), fill=(255, 255, 255) if (x // 16 + y // 16) % 2 else (204, 204, 204))
        cells.ellipse((170, 170, 470, 470), fill=(40, 120, 230))
        fake.save(files / "karo.png")
        karo_dialog = window.photo_sticker(files / "karo.png")
        _d, karo_made, _s, _g, _b = window.photo_sticker_dialog
        until(lambda: "karo" in karo_made, 60)
        assert karo_dialog.get_body() == "Das Karomuster gehört zum Bild. Mit „Ohne Karomuster“ verschwindet es, das ist schon gewählt."
        settle(0.3)
        dialog_shot(window, f"s08c-karo-erkannt{dark}.png")
        assert Image.open(io.BytesIO(karo_made["karo"])).getpixel((30, 30))[3] == 0, "Karo durchsichtig"
        karo_dialog.force_close()
        settle(0.2)

    # import a .wastickers (our own pack) through the same way the file dialog takes
    pack_file = files / "Testtiere.wastickers"
    pack_file.write_bytes(wastickers("Testtiere", [(255, 150, 0, 255), (0, 170, 255, 255), (120, 200, 80, 255)]))
    window.import_files([pack_file])
    until(lambda: getattr(window, "pack_dialog", None) is not None)
    dialog, name = window.pack_dialog
    assert name.get_text() == "Testtiere" and "3 Sticker von LiSoftware Test" == dialog.get_body(), dialog.get_body()
    name.set_text("Tiere (Test)")
    dialog.emit("response", "hinzufuegen")
    dialog.force_close()
    settle(0.5)
    assert [p["name"] for p in erika.stickers.index()["pakete"]][-1] == "Tiere (Test)"
    assert window.sticker_page.startswith("paket:")
    shot(window.sticker_drawer_popover, f"s11-ablage-importiert{dark}.png")
    # move the pack to the front, then remove it (asks first)
    new_tab = window.drawer_tabs[window.sticker_page]
    new_tab.show_sticker_menu()
    settle(0.2)
    popover, group = window.sticker_context
    assert group.lookup_action("vor") and group.lookup_action("paket") and not group.lookup_action("zurueck")
    group.activate_action("vor", None)
    popover.popdown()
    settle(0.3)
    assert [p["name"] for p in erika.stickers.index()["pakete"]][0] == "Tiere (Test)"
    window.remove_pack(erika.stickers.index()["pakete"][0])
    settle(0.2)
    dialog_shot(window, f"s12-paket-entfernen{dark}.png")
    assert window.sticker_dialog.get_default_response() == "abbrechen"
    assert window.sticker_dialog.get_body().startswith(("LiChat löscht den Sticker darin", "LiChat löscht alle ")), window.sticker_dialog.get_body()
    window.sticker_dialog.emit("response", "ja")
    window.sticker_dialog.force_close()
    settle(0.3)
    assert [p["name"] for p in erika.stickers.index()["pakete"]] == ["Testgesichter"]
    if window.sticker_drawer_popover is not None:
        window.sticker_drawer_popover.popdown()
    settle(0.2)

    # „Ordner …“ (Olaf 10.10.): saved PNG/WebP files in a folder (and one level below) become a pack named after it
    saved = files / "Gespeicherte Sticker"
    (saved / "mehr").mkdir(parents=True)
    (saved / "eins.webp").write_bytes(webp((200, 60, 200, 255)))
    Image.new("RGBA", (512, 512), (0, 0, 0, 0)).save(saved / "zwei.png")
    (saved / "mehr" / "drei.webp").write_bytes(webp((60, 200, 200, 255)))
    (saved / "mehr" / "tiefer").mkdir()
    (saved / "mehr" / "tiefer" / "vier.webp").write_bytes(webp((10, 10, 10, 255)))
    (saved / "notiz.txt").write_text("kein Sticker")
    # its own files one pack, the subfolder „mehr“ another (Michelle: Unterordner = eigene Pakete), deeper ones not
    window.packs_dialog = None
    window.import_folder(saved)
    until(lambda: getattr(window, "packs_dialog", None) is not None)
    dialog = window.packs_dialog
    assert dialog.get_heading() == "2 Sticker-Pakete hinzufügen?", dialog.get_heading()
    assert "„Gespeicherte Sticker“ – 2 Sticker" in dialog.get_body() and "„mehr“ – 1 Sticker" in dialog.get_body(), dialog.get_body()
    dialog.emit("response", "add")
    dialog.force_close()
    settle(0.5)
    assert [p["name"] for p in erika.stickers.index()["pakete"]][-2:] == ["Gespeicherte Sticker", "mehr"]
    tools = [w.get_label() for w in walk(window.sticker_drawer_popover.get_child()) if isinstance(w, Gtk.Button)
             and w.has_css_class("lichat-sticker-action")]
    assert tools == ["Aus Foto …", "Paket importieren …", "Ordner …", "Signal-Link …"], tools
    window.sticker_drawer_popover.popdown()
    settle(0.2)

    # Signal-Link …: a Telegram link gets the hint, a Signal link enables „Weiter“
    window.sticker_signal()
    dialog, entry, hint = window.signal_dialog
    entry.set_text("https://t.me/addstickers/Testpaket")
    settle(0.1)
    assert hint.get_visible() and hint.get_label().startswith("Telegram-Pakete bitte als Dateien importieren")
    assert not dialog.get_response_enabled("weiter")
    dialog_shot(window, f"s13-telegram-hinweis{dark}.png")
    entry.set_text(f"https://signal.art/addstickers/#pack_id={signal_id}&pack_key={signal_key}")
    settle(0.1)
    assert dialog.get_response_enabled("weiter") and not hint.get_visible()
    dialog.force_close()
    settle(0.2)

    # 6. Dropped files: a TGS asks „Als Sticker senden?“, a .wastickers opens the preview, a photo stays a photo.
    hello = files / "hallo.tgs"
    hello.write_bytes(tgs())
    window.take_files([hello])
    settle(0.2)
    assert window.as_sticker_dialog.get_heading() == "Als Sticker senden?"
    dialog_shot(window, f"s14-als-sticker{dark}.png")
    bernd.fetch()
    window.as_sticker_dialog.emit("response", "sticker")
    window.as_sticker_dialog.force_close()
    until(lambda: any(n.get("anhang", {}).get("mime") == "application/x-tgsticker" for n in bernd.fetch()) or False, 15)
    window.pack_dialog = None
    window.take_files([pack_file])
    until(lambda: getattr(window, "pack_dialog", None) is not None)
    window.pack_dialog[0].force_close()
    window.take_files([photo])
    until(lambda: window.staged)
    assert window.staged[0].data == photo.read_bytes(), "ein Foto bleibt ein Foto"
    window.set_staged([])
    video = webm()
    if video:
        clip = files / "gruen.webm"
        clip.write_bytes(video)
        assert app_module.StickerUI and __import__("lichat.sticker_view", fromlist=["dropped"]).dropped(clip.name, video) == "sticker"
        window.take_files([clip])
        settle(0.2)
        window.as_sticker_dialog.emit("response", "sticker")
        window.as_sticker_dialog.force_close()
        until(lambda: any(v[0] == "webm" for v in window.sticker_shown.values()), 20)
        settle(0.5)
        shot(window, f"s15-webm-tgs{dark}.png")

    # 5. Settings: „Eigene Sticker behalten“ – 1 Tag … Immer, written to the store
    model = window.main_menu
    titles = [model.get_item_attribute_value(i, "label", None).get_string() for i in range(model.get_n_items())]
    assert "Eigene Sticker behalten" in titles, titles
    window.activate_action("win.behalten", GLib.Variant.new_string("tag"))
    settle(0.1)
    assert erika.stickers.index()["behalten"] == "tag"
    window.activate_action("win.behalten", GLib.Variant.new_string("woche"))
    window.menu_button.popup()
    settle(0.3)
    shot(window.menu_button.get_popover(), f"s16-einstellungen{dark}.png")
    for button in [w for w in walk(window.bubbles) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-sticker-button")]:
        assert button.get_width() == 160, button.get_width()          # every sticker the same 160 px
    window.menu_button.popdown()

    window.quit_all()
    httpd.shutdown()
    print("ok – Sticker auf Ubuntu")


if __name__ == "__main__":
    main()
