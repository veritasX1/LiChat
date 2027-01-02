"""Photos on Ubuntu (c9aeff7c, 607207cd, 4fb76dfd, e3d7d0fd): the viewer, pasting, the strip in the input, marking up, a HEIC.
Invented people and pictures, a server in this process, only in an invisible session. Pictures with --shots <folder>."""
import io
from dataclasses import replace
import os
import sys
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until
from test_bilder import BLUE, RED, heic, near

from PIL import Image, ImageDraw
from gi.repository import Adw, Gdk, GLib, GObject, Graphene, Gtk  # noqa: E402

from lichat import app as app_module, bilder, klartext, photo_view  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
INK = (255, 59, 48)


def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def shot(widget, name):
    if SHOTS is None:
        return
    SHOTS.mkdir(parents=True, exist_ok=True)
    for _ in range(20):
        settle(0.2)
        snap, width, height = Gtk.Snapshot(), widget.get_width(), widget.get_height()
        Gtk.WidgetPaintable.new(widget).snapshot(snap, width, height)
        node = snap.to_node()
        if node is not None:
            widget.get_native().get_renderer().render_texture(node, Graphene.Rect().init(0, 0, width, height)).save_to_png(str(SHOTS / name))
            return


def picture(colour, size=(1200, 800), form="JPEG", **more):
    image = Image.new("RGB", size, colour)
    ImageDraw.Draw(image).rectangle((size[0] // 4, size[1] // 4, size[0] // 2, size[1] // 2), fill="white")
    out = io.BytesIO()
    image.save(out, form, **more)
    return out.getvalue()


def sticker_png():
    out = io.BytesIO()
    image = Image.new("RGBA", (200, 200))
    ImageDraw.Draw(image).ellipse((10, 10, 190, 190), fill=(255, 149, 0, 255))
    image.save(out, "PNG")
    return out.getvalue()


def press(window, key, state=0):
    """A key as the window's own controllers get it."""
    for n in range(window.observe_controllers().get_n_items()):
        c = window.observe_controllers().get_item(n)
        if isinstance(c, Gtk.EventControllerKey) and c.emit("key-pressed", key, 0, Gdk.ModifierType(state)):
            return True
    return False


def longest_wait(job, seconds):
    """[job], then the longest the window did not answer within [seconds]."""
    beats, last = [0.0], [time.monotonic()]

    def beat():
        now = time.monotonic()
        beats.append(now - last[0])
        last[0] = now
        return True
    timer = GLib.timeout_add(5, beat)
    job()
    settle(seconds)
    GLib.source_remove(timer)
    return max(beats)


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, max_ = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("erika", "max.mustermann"))
    cid = erika.start(["max.mustermann"])
    max_.fetch()
    for n, colour in enumerate((RED, (60, 160, 90), BLUE)):
        max_.send_attachment(cid, picture(colour), f"foto{n}.jpg", "image/jpeg", "bild")
    max_.send_attachment(cid, picture((90, 90, 90)), "einmal.jpg", "image/jpeg", "bild", once=True)
    max_.send_attachment(cid, picture((200, 120, 0)), "geheim.jpg", "image/jpeg", "bild", secret=True)
    erika.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatFotos")
    app.register()
    app_module.DEFAULTS["erklaert"] = True
    window = app_module.Window(app, account=erika, folder=erika.folder)
    window.present()
    window.current = cid
    window.show_conversation()
    settle(1)
    launched = []
    Gtk.FileLauncher.launch = lambda self, *_: launched.append(self)
    infos = [m["anhang"] for m in erika.chats[cid]["messages"] if m.get("anhang")]

    # --- the viewer (c9aeff7c): a click on the bubble opens it here
    shown = [m["mid"] for m in erika.chats[cid]["messages"] if (m.get("anhang") or {}).get("art") == "bild" and not m["anhang"].get("einmal") and not m["anhang"].get("geheim")]
    mid = shown[1]
    next(w for w in walk(window.bubble_of[mid]) if isinstance(w, Gtk.Button)).emit("clicked")
    until(lambda: getattr(window, "viewer", None) is not None)
    viewer = window.viewer
    assert not launched and len(shown) == 3 and [m["mid"] for m in viewer.photos] == shown, "Einmal- und Verdecktes Foto gehören nicht dazu"
    until(lambda: not viewer.wait.get_visible())
    assert viewer.picture.paintable.get_width() == 1200
    shot(viewer, "f1-betrachter.png")
    assert press(viewer, Gdk.KEY_Right) and viewer.at == 2 and not viewer.on.get_visible()
    press(viewer, Gdk.KEY_Right)
    assert viewer.at == 2
    press(viewer, Gdk.KEY_Left), press(viewer, Gdk.KEY_Left)
    assert viewer.at == 0 and not viewer.back.get_visible()
    until(lambda: not viewer.wait.get_visible())
    place = viewer.picture
    place.zoom_to(photo_view.CLICK_ZOOM, 300, 200)
    assert place.zoom == photo_view.CLICK_ZOOM
    place.pan_to(99999, 99999)
    reach = (place.fitted()[0] * place.zoom - place.get_width()) / 2
    assert abs(place.dx - max(0, reach)) < 1, "das Foto lässt sich aus dem Fenster schieben"
    shot(viewer, "f2-gezoomt.png")
    press(viewer, Gdk.KEY_0, Gdk.ModifierType.CONTROL_MASK)
    assert place.zoom == 1.0
    target = Path(SCRATCH) / "gesichert.jpg"
    viewer.save_to(target)
    until(target.exists)
    assert target.read_bytes() == erika.open_attachment(viewer.message["anhang"])
    board = Gdk.Clipboard(display=window.get_display())
    viewer.get_clipboard = lambda: board
    viewer.copy()
    until(lambda: board.get_formats().contain_gtype(Gdk.Texture) and board.get_content().ref_formats().union_serialize_mime_types().contain_mime_type("image/png"))
    viewer.answer()
    settle(0.3)
    assert window.viewer is None and window.reply_to["mid"] == shown[0]
    window.end_reply()
    window.view_photo(infos[0])
    window.viewer.forward()
    settle(0.3)
    assert window.viewer is None and window.forward_dialog[0].get_heading() == "Weiterleiten an"
    window.forward_dialog[0].force_close()
    window.view_photo(infos[0])
    press(window.viewer, Gdk.KEY_Escape)
    assert window.viewer is None
    # 9b3b15d0: the space bar opens the photo in its bubble, and closes it unless a button is chosen
    piece = next(w for w in walk(window.bubble_of[mid]) if isinstance(w, Gtk.Button))
    assert piece.grab_focus() and window.get_focus() is piece and piece.activate()
    until(lambda: window.viewer is not None)
    settle(0.3)
    window.viewer.buttons["kopieren"].grab_focus()
    assert not press(window.viewer, Gdk.KEY_space) and window.viewer is not None
    window.viewer.picture.grab_focus()
    assert press(window.viewer, Gdk.KEY_space) and window.viewer is None

    # one-time pictures and what the sender protected stay protected; a pixelated one only closes again
    once, secret = (next(i for i in infos if i.get(k)) for k in ("einmal", "geheim"))
    assert not window.view_photo(once) and window.viewer is None
    photo_view.COVERED_AFTER = 1
    window.view_photo(secret)
    kept = ("sichern", "kopieren", "weiterleiten")
    assert all(window.viewer.buttons[k].get_sensitive() for k in kept)
    window.viewer.message["schutz"] = True
    window.viewer.show_photo()
    assert not any(window.viewer.buttons[k].get_sensitive() for k in kept)
    window.viewer.message.pop("schutz")
    until(lambda: window.viewer is None, 5)

    # --- into the input (607207cd): pasted; text with a picture beside it stays text
    class Field:
        """The input with a clipboard of its own: a session without a keyboard may not fill the real one."""

        def __init__(self, content):
            self.board, self.stopped = Gdk.Clipboard(display=window.get_display()), False
            self.board.set_content(content)

        def get_clipboard(self):
            return self.board

        def stop_emission_by_name(self, _name):
            self.stopped = True

    def paste(content):
        """Whether LiChat took it – otherwise it goes in as text, as always."""
        field = Field(content)
        window.on_paste(field)
        settle(0.5)
        return field.stopped

    def provider(value):
        return Gdk.ContentProvider.new_for_value(GObject.Value(Gdk.Texture, value) if isinstance(value, Gdk.Texture) else value)
    texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(picture(BLUE, form="PNG")))
    assert not paste(Gdk.ContentProvider.new_union([provider("nur Text"), provider(texture)])) and not window.staged, "mit Text dabei ist der Text gemeint"
    assert paste(provider(texture))
    until(lambda: len(window.staged) == 1)
    assert window.input.strip_scroll.get_visible() and not window.mic.get_visible()

    # dropped files: a photo with its place, a HEIC, a large one – and the window goes on answering
    exif = Image.Exif()
    exif[0x010F] = "Testkamera"
    exif.get_ifd(0x8825)[1] = "N"
    files = [Path(SCRATCH) / n for n in ("ort.jpg", "iphone.heic", "gross.jpg")]
    for file, data in zip(files, (picture(RED, exif=exif), heic([RED, BLUE], quarter_turns=1), picture((0, 90, 90), (6000, 4000)))):
        file.write_bytes(data)
    dropped = Gdk.FileList.new_from_list([__import__("gi").repository.Gio.File.new_for_path(str(f)) for f in files])
    stood = longest_wait(lambda: window.on_drop(None, dropped, 0, 0), 4)
    print(f"Hineinziehen: längster Stillstand {stood * 1000:.0f} ms", flush=True)
    until(lambda: len(window.staged) == 4)
    assert stood < 0.25, stood
    assert window.staged[2].mime == "image/jpeg"
    settle(0.3)
    assert window.input.strip_scroll.get_height() < 100, f"die wartenden Fotos sind zu groß: {window.input.strip_scroll.get_height()} px"
    shot(window, "f3-eingabefeld.png")

    # [6216a320] a window that is only being built, and something opened before belongs to no message any more: it is still built to its end
    klartext.shown[str(Path(SCRATCH) / "weg.jpg")] = "gibt-es-nicht"
    second = app_module.Window(app, erika)
    assert second.listener and not klartext.shown.get(str(Path(SCRATCH) / "weg.jpg"))
    second.stop()
    second.destroy()

    # they wait with their conversation, also in a new window
    window.staged_keeper.jobs.join()
    assert [p["name"] for p in erika.draft_photos(cid)] == [s.name for s in window.staged]
    window.switch_staged(None)
    assert not window.staged
    window.switch_staged(cid)
    until(lambda: len(window.staged) == 4)

    # --- the sheet closed, a photo thrown away: the cursor is in the input, Enter sends (Olaf 28.12.: it threw the photo away)
    def tile(name, at=0):
        return [w for w in walk(window.input.strip) if isinstance(w, Gtk.Button) and w.get_tooltip_text() == name][at]
    assert window.send_button.get_visible() and not window.mic.get_visible()
    for pixelate in (False, True):
        tile("Bearbeiten und Optionen").grab_focus()
        tile("Bearbeiten und Optionen").emit("clicked")
        settle(0.4)
        dialog, _once, secret_row, _edit = window.photo_dialog
        secret_row.set_active(pixelate)
        dialog.close()
        settle(0.7)
        assert window.staged[0].secret == pixelate and window.get_focus() is window.input.view, window.get_focus()
    window.set_staged([replace(window.staged[0], secret=False), *window.staged[1:]])
    spare = window.staged[-1]
    window.set_staged([*window.staged, replace(spare)])
    tile("Foto entfernen", -1).grab_focus()
    tile("Foto entfernen", -1).emit("clicked")
    settle(0.4)
    assert len(window.staged) == 4 and window.get_focus() is window.input.view

    # --- marking up (4fb76dfd), after a switch was set in the sheet
    window.photo_options(0)
    settle(0.3)
    shot(window, "f4-optionen.png")
    dialog, _once, secret_row, edit = window.photo_dialog
    secret_row.set_active(True)
    edit.emit("clicked")
    until(lambda: getattr(window, "markup", None) is not None)
    markup = window.markup
    until(lambda: markup.canvas.get_width() > 100)

    def at(x, y):
        scale, left, top = markup.frame()
        return left + x * scale, top + y * scale

    def drag(tool, a, b):
        markup.tool_buttons[tool].set_active(True)
        markup.begin(*at(*a))
        markup.go_on(*at((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
        markup.end(*at(*b))
    drag("stift", (100, 700), (1100, 700))
    drag("marker", (100, 600), (500, 600))
    drag("rechteck", (700, 100), (1100, 300))
    drag("kreis", (700, 350), (1100, 550))
    drag("pfeil", (100, 100), (400, 300))
    markup.tool_buttons["text"].set_active(True)
    markup.begin(*at(300, 450)), markup.end(*at(300, 450))
    settle(0.3)
    question, entry = markup.text_dialog
    assert not press(markup, Gdk.KEY_Escape), "Esc in der Frage schließt die ganze Zeichnung"
    entry.set_text("Schön!")
    question.emit("response", "ok")
    question.force_close()
    assert len(markup.drawing.marks) == 6
    markup.undo()
    assert len(markup.drawing.marks) == 5 and markup.again.get_sensitive()
    markup.redo()
    assert len(markup.drawing.marks) == 6
    settle(0.3)
    shot(markup, "f5-markieren.png")
    # The rest of Apple's tools (4fb76dfd); then all of it back, one by one
    kept = list(markup.drawing.marks)
    drag("bleistift", (100, 760), (600, 760))
    drag("linie", (100, 800), (600, 806))
    drag("sprechblase", (420, 350), (660, 560))
    line = markup.drawing.marks[-2]
    assert markup.drawing.marks[-3].pencil and line.a[1] == line.b[1] and len(markup.drawing.marks) == len(kept) + 3
    drag("radierer", (300, 780), (300, 830))
    assert len(markup.drawing.marks) == len(kept) + 2
    markup.tool_buttons["lupe"].set_active(True)
    settle(0.3)
    lens = markup.chosen_mark()
    assert isinstance(lens, bilder.Lens) and markup.plus.get_label() == "+ Lupe"
    shot(markup, "f5b-lupe.png")
    # by its handle larger and turned; a click beside it only takes the frame away
    x, y = markup.handle()
    markup.begin(x, y), markup.go_on(x + 30, y + 30), markup.end(x + 60, y + 60)
    assert markup.chosen_mark().size > lens.size and markup.chosen_mark().at == lens.at
    count = len(markup.drawing.marks)
    markup.begin(*at(60, 60)), markup.end(*at(60, 60))
    assert markup.chosen_mark() is None and len(markup.drawing.marks) == count
    markup.begin(*at(*lens.at)), markup.end(*at(*lens.at))
    assert markup.chosen_mark() is not None
    assert press(markup, Gdk.KEY_Delete) and len(markup.drawing.marks) == count - 1
    markup.tool_buttons["unterschrift"].set_active(True)
    settle(0.4)
    question, strokes = markup.signature_dialog
    strokes.append([(20, 80), (60, 20), (90, 120), (140, 60), (200, 90)])
    question.emit("response", "ok")
    question.force_close()
    assert isinstance(markup.chosen_mark(), bilder.Signature)
    markup.colour_buttons[5].set_active(True)
    assert markup.chosen_mark().colour == bilder.COLOURS[5]
    settle(0.4)
    shot(markup, "f5c-unterschrift.png")
    window.account.stickers.add_own(sticker_png())
    markup.tool_buttons["sticker"].set_active(True)
    settle(0.6)
    dialog, grid = markup.sticker_dialog
    shot(markup, "f5d-sticker.png")
    next(w for w in walk(grid) if isinstance(w, Gtk.Button)).emit("clicked")
    until(lambda: isinstance(markup.chosen_mark(), bilder.Sticker))
    markup.plus.popup()
    settle(0.5)
    menu = markup.plus.get_popover()
    assert menu.get_mapped() and [w.get_label() for w in walk(menu) if isinstance(w, Gtk.ToggleButton)][:3] == ["Text", "Unterschrift", "Lupe"], (menu.get_mapped(), menu.get_width())
    shot(menu.get_child(), "f5e-hinzufuegen.png")
    markup.plus.popdown()
    markup.colour_buttons[2].set_active(True)
    markup.tool_buttons["stift"].set_active(True)
    while len(markup.drawing.marks) != len(kept) or markup.drawing.marks != kept:
        assert markup.drawing.undo()
    markup.changed()
    markup.tool_buttons["zuschneiden"].set_active(True)
    markup.shape_buttons["Quadrat"].set_active(True)
    settle(0.2)
    shot(markup, "f6-zuschneiden.png")
    markup.undo()                       # the crop only: everything else is there
    drawn = markup.drawing
    markup.finish()
    until(lambda: window.markup is None)
    settle(0.5)
    assert window.get_focus() is window.input.view
    first = window.staged[0]
    assert first.marked and first.secret, "Schalter und Markierung gehören beide zum Foto"
    with Image.open(io.BytesIO(first.data)) as made:
        assert made.size == drawn.picture.size and near(made.getpixel((600, 700)), INK, 40), made.getpixel((600, 700))

    # --- sent: as marked, without place and camera; the HEIC upright
    window.input.set_text("Vom Ausflug")
    shot(window, "f6b-senden.png")
    window.send_button.emit("clicked")
    assert not window.send_button.get_visible() and window.mic.get_visible() and window.get_focus() is window.input.view
    assert not window.staged and not window.input.strip_scroll.get_visible()
    until(lambda: sum(1 for m in erika.chats[cid]["messages"] if m["from"] == "erika" and m.get("status") == "gesendet") == 4, 30)
    window.staged_keeper.jobs.join()
    assert not erika.draft_photos(cid)
    max_.fetch()
    got = [m for m in max_.chats[cid]["messages"] if m["from"] == "erika" and m.get("anhang")]
    assert [m.get("text", "") for m in got] == ["", "", "", "Vom Ausflug"] and got[0]["anhang"]["geheim"], got
    came = [max_.open_attachment(m["anhang"]) for m in got]
    assert all(b"Testkamera" not in c for c in came)
    for c in came:
        with Image.open(io.BytesIO(c)) as image:
            assert image.format == "JPEG" and not dict(image.getexif())
    with Image.open(io.BytesIO(came[0])) as image:
        assert near(image.getpixel((600, 700)), INK, 40)
    with Image.open(io.BytesIO(came[2])) as image:
        assert image.size == (128, 256) and near(image.getpixel((64, 30)), BLUE)
    # „Fotos in hoher Qualität senden“ (e3d7d0fd): on until it is switched off; off saves data
    def as_sent():
        with Image.open(io.BytesIO(came[3])) as image:
            return max(image.size)
    assert window.lookup_action("fotos_hoch").get_state().get_boolean() and as_sent() == 4096, as_sent()
    window.lookup_action("fotos_hoch").change_state(GLib.Variant.new_boolean(False))
    window.stage_paths([files[2]], cid=cid)
    until(lambda: len(window.staged) == 1)
    window.send()
    until(lambda: sum(1 for m in erika.chats[cid]["messages"] if m["from"] == "erika" and m.get("status") == "gesendet") == 5, 30)
    max_.fetch()
    came[3] = max_.open_attachment([m for m in max_.chats[cid]["messages"] if m["from"] == "erika" and m.get("anhang")][-1]["anhang"])
    assert as_sent() == 2048, as_sent()
    window.lookup_action("fotos_hoch").change_state(GLib.Variant.new_boolean(True))
    settle(1)
    for m in [m for m in erika.chats[cid]["messages"] if (m.get("anhang") or {}).get("art") == "bild" and m.get("mid") in window.bubble_of]:
        frame = next((w for w in walk(window.bubble_of[m["mid"]]) if w.has_css_class("lichat-photo")), None)
        assert frame is None or 200 <= frame.get_width() <= 242 and frame.get_height() <= 242, \
            (m["anhang"]["name"], frame.get_width(), frame.get_height())        # an album is as wide as a single photo
    shot(window, "f7-gesendet.png")

    # --- a secret photo is uncovered and covered again: the conversation stays where it is, at its end and further up
    for n in range(25):
        max_.send(cid, f"Zeile {n}")
    max_.send_attachment(cid, picture((20, 120, 200)), "geheim2.jpg", "image/jpeg", "bild", secret=True)
    for n in range(4):
        max_.send(cid, f"Danach {n}")
    until(lambda: window.account.chats[cid]["messages"][-1].get("text") == "Danach 3" or erika.fetch() and False, 20)
    window.show_conversation()
    settle(0.5)
    hidden = [m for m in erika.chats[cid]["messages"] if (m.get("anhang") or {}).get("geheim")][-1]
    place = window.scroller.get_vadjustment()
    cover = lambda: next(w for w in walk(window.bubble_of[hidden["mid"]]) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-attachment"))
    for up in (0, 150):
        window.to_end()
        settle(0.4)
        place.set_value(place.get_value() - up)
        settle(0.4)
        button, stood = cover(), place.get_value()
        assert stood > 300 and button.grab_focus()
        settle(0.2)
        assert abs(place.get_value() - stood) <= 2
        button.emit("clicked")
        settle(0.8)
        assert hidden["anhang"]["id"] in window.revealed and abs(place.get_value() - stood) <= 2, (up, stood, place.get_value())
        until(lambda: hidden["anhang"]["id"] not in window.revealed, 15)
        settle(0.6)
        assert abs(place.get_value() - stood) <= 2, (up, stood, place.get_value())
        assert window.get_focus() is cover(), window.get_focus()
    # deleted while it has the focus: the cursor goes to the input, the place stays
    cover().grab_focus()
    erika.delete_message(cid, hidden["mid"])
    window.show_conversation()
    settle(0.5)
    assert window.get_focus() is window.input.view and place.get_value() > 300
    # what is on it, in words (cc5b47c2): written on the sheet, sent along, read out and shown under the pointer on the other side too
    window.set_staged([])
    window.stage_paths([files[2]], cid=cid)
    until(lambda: len(window.staged) == 1)
    dialog = window.photo_options(0)
    until(lambda: window.photo_words.get_mapped())
    assert window.photo_words.get_max_length() == 1500
    window.photo_words.set_text("Ein hoher blauer Turm")
    settle(0.3)
    shot(window, "f7b-beschreibung.png")
    dialog.close()
    until(lambda: window.staged[0].alt == "Ein hoher blauer Turm")
    window.input.set_text("")
    window.send()
    until(lambda: (erika.chats[cid]["messages"][-1].get("anhang") or {}).get("beschreibung") and erika.chats[cid]["messages"][-1].get("status") == "gesendet")
    told = erika.chats[cid]["messages"][-1]
    max_.fetch()
    assert max_.chats[cid]["messages"][-1]["anhang"]["beschreibung"] == "Ein hoher blauer Turm"
    until(lambda: any(w.get_tooltip_text() == "Ein hoher blauer Turm" for w in walk(window.bubble_of[told["mid"]])) if told["mid"] in window.bubble_of else False)
    window.open_attachment(told["anhang"])
    until(lambda: window.viewer.picture.get_tooltip_text() == "Ein hoher blauer Turm")
    window.viewer.close()
    settle(0.3)
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    window.stage_paths(files[:2])
    until(lambda: len(window.staged) == 2)
    settle(0.5)
    shot(window, "f8-dunkel.png")
    # An answer with two photos (569d76bb): once above the album, on both sides; the line above the input is gone, the next one answers nothing
    window.set_staged([])
    window.open_chat(cid)
    settle(0.3)
    max_.send(cid, "Wie war es am See?")
    until(lambda: any(m.get("text") == "Wie war es am See?" for m in erika.chats[cid]["messages"]))
    asked = next(m for m in erika.chats[cid]["messages"] if m.get("text") == "Wie war es am See?")
    folder = Path(SCRATCH) / "antwort"
    folder.mkdir()
    for n in range(2):
        (folder / f"see{n}.jpg").write_bytes(picture((40, 120, 60 + 90 * n)))
    window.start_reply(asked)
    window.stage_paths(sorted(folder.iterdir()), cid=cid)
    until(lambda: len(window.staged) == 2)
    assert window.reply_line.get_visible()
    window.input.set_text("Schön")
    window.send()
    assert not window.reply_line.get_visible() and window.reply_to is None
    until(lambda: erika.chats[cid]["messages"][-1].get("status") == "gesendet" and erika.chats[cid]["messages"][-1].get("text") == "Schön")
    one, two = erika.chats[cid]["messages"][-2:]
    assert one["antwort"]["mid"] == asked["mid"] and "antwort" not in two and one["album"]["id"] == two["album"]["id"]
    settle(0.5)
    lines = [w.get_label() for w in walk(window.bubbles) if isinstance(w, Gtk.Label) and w.get_label().startswith("↩")]
    assert len(lines) == 1 and "Wie war es am See?" in lines[0], lines
    shot(window, "f9-antwort.png")
    window.input.set_text("ohne")
    window.send()
    until(lambda: erika.chats[cid]["messages"][-1].get("text") == "ohne")
    assert "antwort" not in erika.chats[cid]["messages"][-1]

    # A video waits like a photo (e3d7d0fd): its picture, how long it is, a click plays it, a text goes with it
    import subprocess
    film = folder / "Am See.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=10:d=7", "-pix_fmt", "yuv420p", str(film)], check=True, timeout=60)
    count = len(erika.chats[cid]["messages"])
    window.send_attachment(film)
    until(lambda: len(window.staged) == 1)
    settle(0.4)
    tile = window.input.strip.get_first_child()
    buttons = [w for w in walk(tile) if isinstance(w, Gtk.Button)]
    assert [b.get_tooltip_text() for b in buttons] == ["Ansehen", "Video entfernen"]
    assert "▶ 0:07" in [w.get_label() for w in walk(tile) if isinstance(w, Gtk.Label)] and window.staged[0].small[:2] == b"\xff\xd8"
    assert len(erika.chats[cid]["messages"]) == count, "nothing left yet"
    launched, real = [], Gtk.FileLauncher.launch
    Gtk.FileLauncher.launch = lambda self, *_: launched.append(self.get_file().get_path())
    buttons[0].emit("clicked")
    Gtk.FileLauncher.launch = real
    assert launched == [str(film)]
    shot(window, "f10-video.png")
    # away and back: it still waits; the file gone meanwhile: it does not
    other = erika.start(["max.mustermann"], "Reise")
    window.fill_list()
    window.open_chat(other)
    until(lambda: window.staged == [])
    window.open_chat(cid)
    until(lambda: len(window.staged) == 1 and window.staged[0].path == str(film))
    # with two photos: these are an album, the text belongs to the last one
    window.stage_paths([folder / "see0.jpg", folder / "see1.jpg"], cid=cid)
    until(lambda: len(window.staged) == 3)
    window.set_staged(window.staged[1:] + window.staged[:1])
    window.input.set_text("Mit Wellen")
    window.send()
    until(lambda: len(erika.chats[cid]["messages"]) == count + 3 and all(m.get("status") == "gesendet" for m in erika.chats[cid]["messages"][-3:]))
    one, two, last = erika.chats[cid]["messages"][-3:]
    assert one["album"]["id"] == two["album"]["id"] and "album" not in last and (last["text"], last["anhang"]["art"], round(last["anhang"]["dauer"])) == ("Mit Wellen", "video", 7)
    until(lambda: max_.chats[cid]["messages"][-1].get("text") == "Mit Wellen" or max_.fetch() and False)
    assert max_.chats[cid]["messages"][-1]["anhang"].get("vorschau")
    settle(0.6)
    shot(window, "f11-video-gesendet.png")
    window.stage_paths([film], cid=cid)
    until(lambda: len(window.staged) == 1)
    film.unlink()
    window.input.set_text("")
    window.send()
    until(lambda: "ist nicht mehr da" in window.notice.get_label())
    assert len(erika.chats[cid]["messages"]) == count + 3
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
