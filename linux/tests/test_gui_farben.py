"""Card e18e7a37 on Ubuntu: Einstellungen › Darstellung – every own combination and a sample of the palettes, light and dark,
measured in the real window; the choice works at once, is kept, and never touches the system's setting.
Invented people, a server in this process, never a real screen – started like test_gui_lang.py. [--shots DIR]"""
import json
import sys
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk

import gi

gi.require_version("Graphene", "1.0")
from gi.repository import Adw, Graphene, Gtk

from lichat import app as app_module
from lichat import farben
from lichat.account import Account
from lichat_server.app import create_app

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


def picture(widget, name=None):
    """The widget as drawn: a function giving the colour at a point, and on wish a file."""
    width, height = widget.get_width(), widget.get_height()
    snapshot = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(widget).snapshot(snapshot, width, height)
    node = snapshot.to_node()
    if node is None:
        return None            # nothing drawn yet
    texture = widget.get_native().get_renderer().render_texture(node, Graphene.Rect().init(0, 0, width, height))
    if name and SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        texture.save_to_png(str(SHOTS / name))
    import io
    from PIL import Image
    image = Image.open(io.BytesIO(texture.save_to_png_bytes().get_data())).convert("RGB")
    return lambda x, y: image.getpixel((int(x), int(y)))


def near(a, b):
    return all(abs(x - y) <= 3 for x, y in zip(a, b))


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, max_ = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("erika", "max"))
    cid = max_.start(["erika"])
    max_.send(cid, "Kommst du am Samstag zum Grillen? Mehr auf https://example.org")
    max_.send(cid, "> Bring Salat mit\nmit `Rezept` bitte")
    max_.send(cid, "Das bleibt ||geheim||")
    erika.fetch()
    erika.send(cid, "Ja, gleich! https://example.org")
    erika.send(cid, "> Bring Salat mit\nmit `Rezept`, ||pssst||")
    max_.fetch()
    erika.fetch()

    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Farben")
    app.register(None)
    folder = Path(SCRATCH) / "erika"
    (folder / "einstellungen.json").write_text(json.dumps({"erklaert": True}))
    window = app_module.Window(app, account=erika, folder=folder)
    window.present()
    settle(1)
    window.open_chat(cid)
    until(lambda: picture(window) is not None, 30)
    settle(0.6)
    manager = Adw.StyleManager.get_default()
    was_dark = manager.get_dark()       # whatever this computer is set to
    system = Gtk.Settings.get_default().get_property("gtk-theme-name")

    def bubbles():
        return [w for w in walk(window.scroller) if w.has_css_class("lichat-bubble") and w.get_mapped()]

    def measure(key, dark, name=None):
        """Ground and both bubbles in the picture against the values of the file."""
        at = picture(window, name)
        values = {n: farben.rgb(v) for n, v in farben.named(key, dark).items() if v.startswith("#")}
        for b in bubbles():
            ok, box = b.compute_bounds(window)
            expected = values["lc_mine" if b.has_css_class("lichat-mine") else "lc_theirs"]
            assert near(at(box.get_x() + 5, box.get_y() + box.get_height() / 2), expected), (key, dark, b.get_css_classes(), at(box.get_x() + 5, box.get_y() + box.get_height() / 2), expected)
        ok, box = window.scroller.compute_bounds(window)
        got = at(box.get_x() + box.get_width() / 2, box.get_y() + 3)
        assert near(got, values["lc_ground"]), (key, dark, "Grund", got, values["lc_ground"])
        assert near(at(4, window.get_height() / 2), values["lc_side"]), (key, dark, "Seite", at(4, window.get_height() / 2))

    own, more = farben.table()
    step = max(1, len(more) // 20)
    for combination in own + more[::step][:20]:
        for mode in ("hell", "dunkel"):
            window.choose_look("erscheinungsbild", mode)
            window.choose_look("farben", combination["id"])
            settle(0.15)
            dark = mode == "dunkel"
            assert window.has_css_class("lichat-dark") == manager.get_dark() == farben.is_dark(combination["id"], dark)
            measure(combination["id"], dark, f"{combination['id']}-{mode}.png")

    # high contrast, switched on for the whole computer while LiChat runs (cc5b47c2)
    window.choose_look("farben", "blau")
    real, app_module.strong = app_module.strong, lambda: True
    for mode in ("hell", "dunkel"):
        window.choose_look("erscheinungsbild", mode)
        manager.notify("high-contrast")
        settle(0.3)
        at, values = picture(window, f"kontrast-{mode}.png"), farben.named("blau", mode == "dunkel", True)
        mine = next(b for b in bubbles() if b.has_css_class("lichat-mine"))
        ok, box = mine.compute_bounds(window)
        assert near(at(box.get_x() + 5, box.get_y() + box.get_height() / 2), farben.rgb(values["lc_mine"])) and window.has_css_class("lichat-strong")
    app_module.strong = real
    manager.notify("high-contrast")
    settle(0.3)
    assert not window.has_css_class("lichat-strong")
    measure("blau", True)

    # „Automatisch“: a one-sided palette forces its side, afterwards the system decides again
    one = next(c for c in more if ("hell" if was_dark else "dunkel") in c and len(c) == 3)
    window.choose_look("erscheinungsbild", "auto")
    window.choose_look("farben", "blau")
    assert manager.get_color_scheme() == Adw.ColorScheme.DEFAULT and manager.get_dark() == was_dark, (manager.get_color_scheme(), manager.get_dark(), was_dark)
    window.choose_look("farben", one["id"])
    assert manager.get_dark() == window.has_css_class("lichat-dark") == (not was_dark)
    window.choose_look("farben", "petrol")
    assert manager.get_color_scheme() == Adw.ColorScheme.DEFAULT and window.has_css_class("lichat-dark") == was_dark
    assert Gtk.Settings.get_default().get_property("gtk-theme-name") == system
    kept = json.loads((folder / "einstellungen.json").read_text())
    assert kept["farben"] == "petrol" and kept["erscheinungsbild"] == "auto"

    # the page: a click works at once, the search finds, only the cards in view are built
    window.show_look()
    dialog = window.look_dialog
    settle(0.8)
    picture(window, "seite.png")
    card = next(c for c in dialog.cards if c.key == "beere")
    card.emit("clicked")
    settle(0.3)
    assert window.settings["farben"] == "beere" and card.chosen and card.has_css_class("lichat-look-on")
    dialog.more_button.emit("clicked")
    settle(0.8)
    picture(window, "seite-weitere.png")
    assert dialog.palettes.get_n_items() == 244 and len(dialog.cards) < 244
    dialog.palette_search.set_text("dracula")
    until(lambda: dialog.palettes.get_n_items() < 10)
    settle(0.5)
    picture(window, "seite-suche.png")
    next(c for c in dialog.cards if c.key == "ptyxis-dracula" and c.get_mapped()).emit("clicked")
    settle(0.3)
    assert window.settings["farben"] == "ptyxis-dracula"
    dialog.close()
    settle(0.5)

    # after a restart the choice is still there
    again = app_module.Window(app, account=erika, folder=folder)
    assert again.settings["farben"] == "ptyxis-dracula" and again.tones == farben.tones("ptyxis-dracula", again.wanted)
    print("Farben im Fenster: alles in Ordnung")


if __name__ == "__main__":
    import os
    code = 1
    try:
        main()
        code = 0
    except BaseException:
        import traceback
        traceback.print_exc()
    sys.stdout.flush()
    os._exit(code)
