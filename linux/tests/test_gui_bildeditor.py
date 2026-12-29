"""Everything on a photo can be changed again (dfac119b): chosen, moved, larger, turned, wider, other words, colour, font and line, to the front and behind,
removed; one step back for each, and also after the photo itself was turned or cropped. A drawn photo, no account's. [--shots <folder>]"""
import io
import math
import os
import sys
import time
from pathlib import Path

from test_gui_lang import headless_only, settle

from gi.repository import Adw, Gdk, Gtk  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from lichat import app as app_module, bilder  # noqa: E402
from lichat.photo_view import MarkupWindow  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


def main():
    headless_only()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatBildeditor")
    app.register()
    parent = Adw.ApplicationWindow(application=app, default_width=1000, default_height=760)
    parent.present()
    photo = Image.new("RGB", (1200, 800), "#a9c8e8")
    pen = ImageDraw.Draw(photo)
    pen.rectangle((0, 520, 1200, 800), fill="#7fa86b")
    pen.ellipse((900, 80, 1040, 220), fill="#f7e08a")
    results = []
    markup = MarkupWindow(parent, bilder.Drawing(photo), results.append, lambda data: data)
    markup.present()
    settle(1)
    drawing = markup.drawing

    def on(x, y):
        scale, left, top = markup.frame()
        return left + x * scale, top + y * scale

    def drag(a, b, screen=False):
        a, b = (a, b) if screen else (on(*a), on(*b))
        markup.begin(*a), markup.go_on((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), markup.go_on(*b), markup.end(*b)

    def click(x, y):
        markup.begin(*on(x, y)), markup.end(*on(x, y))
    tool = lambda name: markup.tool_buttons[name].set_active(True)
    mark = markup.chosen_mark
    middle = lambda: tuple(round(v) for v in bilder.middle(mark()))
    shown = lambda: [k for k, b in markup.action.items() if b.get_mapped()]

    def one_step(what, say):
        """One „Rückgängig“ takes back all of it, „Wiederholen“ brings it again."""
        before = list(drawing.marks)
        what()
        after = list(drawing.marks)
        assert after != before, say
        markup.undo()
        assert drawing.marks == before, f"{say}: ein Schritt zurück"
        markup.redo()
        assert drawing.marks == after, f"{say}: und wieder vor"

    def shot(name):
        if SHOTS:
            settle(0.5)
            snap = Gtk.Snapshot()
            Gtk.WidgetPaintable(widget=markup).snapshot(snap, markup.get_width(), markup.get_height())
            markup.get_renderer().render_texture(snap.to_node(), None).save_to_png(str(SHOTS / name))
    assert markup.tool == "stift" and not shown() and not markup.hint.get_label()
    height = markup.canvas.get_height()

    # two strokes, each one of its own; a dot beside is a dot; the pen never takes hold of a stroke
    drag((100, 100), (400, 160))
    drag((100, 300), (400, 360))
    click(250, 330)
    assert len(drawing.marks) == 3 and mark() is None
    markup.undo()
    tool("auswahl")
    settle(0.2)
    assert "Klick auf ein Element" in markup.hint.get_label()
    click(250, 130)
    settle(0.3)
    assert mark() is drawing.marks[0] and shown() == ["kleiner", "groesser", "vorne", "hinten", "loeschen"], shown()
    assert markup.canvas.get_height() == height, "das Foto springt nicht, wenn die Knöpfe kommen"
    assert not markup.action["hinten"].get_sensitive() and markup.action["vorne"].get_sensitive()
    one_step(lambda: drag((250, 130), (650, 180)), "Strich verschieben")
    assert middle() == (650, 180)
    one_step(lambda: markup.colour_buttons[5].set_active(True), "Strich färben")
    one_step(lambda: markup.widths.get_last_child().set_active(True), "Strich dicker")
    x, y = markup.handle()
    one_step(lambda: drag((x, y), (x + 40, y + 50), True), "Strich größer und gedreht")
    assert middle() == (650, 180) and mark().angle
    one_step(lambda: markup.action["vorne"].emit("clicked"), "nach vorne")
    assert drawing.marks[1] is mark() and not markup.action["vorne"].get_sensitive()
    click(1150, 760)
    settle(0.2)
    assert mark() is None and not shown()
    click(250, 330)
    one_step(lambda: markup.action["loeschen"].emit("clicked"), "einen Strich löschen")
    assert len(drawing.marks) == 1

    # shapes: chosen as soon as they are drawn, pulled wider, and a click with the pen finds them again
    tool("rechteck")
    drag((100, 420), (400, 620))
    assert mark().kind == "rechteck"
    one_step(lambda: drag((250, 520), (300, 560)), "gleich zurechtrücken, mitten in der Form")
    assert middle() == (300, 560) and len(drawing.marks) == 2
    right = markup.handles()["rechts"]
    one_step(lambda: drag(right, (right[0] + 60, right[1]), True), "breiter")
    assert min(mark().a[0], mark().b[0]) == 150 and round(bilder.half(mark())[1] * 2 - mark().width) == 200, "links und Höhe bleiben"
    drag((700, 450), (900, 700))
    assert len(drawing.marks) == 3, "daneben entsteht die nächste"
    tool("pfeil")
    drag((500, 700), (650, 480))
    assert set(markup.handles()) == {"a", "b"}
    end = markup.handles()["b"]
    one_step(lambda: drag(end, on(660, 400), True), "Pfeilspitze versetzen")
    assert mark().a == (500, 700) and tuple(round(v) for v in mark().b) == (660, 400)
    tool("stift")
    click(700, 560)                        # on the line of the second frame
    assert markup.tool == "auswahl" and mark().kind == "rechteck" and len(drawing.marks) == 4
    tool("stift")
    click(800, 600)                        # in its empty middle: a dot
    assert len(drawing.marks) == 5 and isinstance(drawing.marks[-1], bilder.Stroke)
    markup.undo()

    # a text into a frame; afterwards other words, font, colour, size
    tool("text")
    click(300, 560)
    settle(0.3)
    question, entry = markup.text_dialog
    assert question.get_heading() == "Text auf dem Foto"
    entry.set_text("Herbstfest")
    question.emit("response", "ok"), question.force_close()
    settle(0.4)
    assert mark().text == "Herbstfest" and markup.fonts.get_mapped() and not markup.widths.get_visible() and "aendern" in shown()
    was = mark()
    tool("auswahl")
    click(300, 560)
    assert mark() is was, "der Text liegt vor dem Rahmen"
    markup.open_text(*on(300, 560))
    settle(0.4)
    question, entry = markup.text_dialog
    assert question.get_heading() == "Text ändern" and entry.get_text() == "Herbstfest"
    entry.set_text("Sommerfest")
    one_step(lambda: (question.emit("response", "ok"), question.force_close()), "andere Worte")
    settle(0.4)
    assert (mark().text, mark().at, mark().size, mark().colour) == ("Sommerfest", was.at, was.size, was.colour)
    one_step(lambda: markup.fonts.get_first_child().get_next_sibling().set_active(True), "andere Schrift")
    assert mark().font == bilder.FONTS[1][1]
    one_step(lambda: markup.colour_buttons[1].set_active(True), "andere Farbe")
    one_step(lambda: markup.action["groesser"].emit("clicked"), "größer")
    assert abs(mark().size / was.size - 1.2) < 0.01
    one_step(lambda: markup.on_key(None, Gdk.KEY_Right, 0, Gdk.ModifierType(0)), "Pfeiltaste")
    shot("editor-1-text.png")
    one_step(lambda: markup.action["hinten"].emit("clicked"), "nach hinten")
    assert drawing.marks[0] is mark()
    # the buttons say what the chosen one is like – and choosing changes nothing
    steps = len(drawing.before)
    click(700, 560)
    assert mark().kind == "rechteck" and markup.colour_buttons[bilder.COLOURS.index(mark().colour)].get_active() and not markup.fonts.get_visible()
    click(300, 560)
    assert len(drawing.before) == steps and mark().text == "Sommerfest", "nur ausgewählt"
    # no words left: gone
    markup.ask_text(None, mark())
    question, entry = markup.text_dialog
    entry.set_text(" ")
    one_step(lambda: (question.emit("response", "ok"), question.force_close()), "leerer Text")
    settle(0.3)
    markup.undo()

    # set just beside the photo: all of it lies on it – later it may be pulled over the edge
    tool("text")
    click(1195, -4)
    settle(0.3)
    question, entry = markup.text_dialog
    entry.set_text("Am Rand")
    question.emit("response", "ok"), question.force_close()
    settle(0.4)
    (x, y), (wide, high) = mark().at, bilder.half(mark())
    assert mark().text == "Am Rand" and abs(x + wide - 1200) < 0.01 and abs(y - high) < 0.01, (x, y, wide, high)
    shot("editor-1b-am-rand.png")
    markup.on_key(None, Gdk.KEY_Right, 0, Gdk.ModifierType(0))
    assert mark().at[0] > x
    markup.undo(), markup.undo()

    # the photo turned and cropped: everything on it still is what it was, in its place
    tool("auswahl")
    count = len(drawing.marks)
    markup.turn()
    assert drawing.picture.size == (800, 1200) and len(drawing.marks) == count
    click(800 - 560, 300)
    assert mark().text == "Sommerfest" and round(mark().angle, 3) == round(math.pi / 2, 3)
    tool("zuschneiden")
    settle(0.2)
    drag((0, 0), (100, 150))
    tool("auswahl")
    settle(0.3)
    assert drawing.picture.size == (700, 1050) and len(drawing.marks) == count
    click(800 - 560 - 100, 300 - 150)
    assert mark().text == "Sommerfest"
    shot("editor-2-gedreht.png")
    markup.on_key(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0))
    assert mark() is None and markup.get_visible(), "Esc nimmt zuerst nur die Auswahl weg"

    # quick, with a long drawing on it: a step of the pointer costs little
    for n in range(60):
        drawing.add(bilder.Stroke([(20 + (n * 7 + k * 3) % 660, 20 + (n * 13 + k * 5) % 1000) for k in range(300)], (0, 0, 0), 3))
    began = time.monotonic()
    for k in range(50):
        click(10 + k, 1040)
    took = (time.monotonic() - began) * 1000 / 50
    print(f"Ein Klick bei 60 langen Strichen: {took:.1f} ms", flush=True)
    assert took < 60
    while len(drawing.marks) > count:
        drawing.marks = drawing.marks[:-1]
    # and it leaves without frame and handles
    click(800 - 560 - 100, 300 - 150)
    want = bilder.jpeg(drawing.flat())
    markup.finish()
    for _ in range(50):
        settle(0.1)
        if results:
            break
    assert results == [want]
    # closed right after „Fertig“, before the thread has begun: it is still this photo that leaves
    real, late = app_module.Worker.wait, []
    app_module.Worker.wait = lambda job, done=None: late.append((job, done))
    second = MarkupWindow(parent, bilder.Drawing(photo), results.append, lambda data: data)
    second.present()
    settle(0.5)
    second.finish()
    second.close()
    settle(0.4)
    app_module.Worker.wait = real
    (job, done), = late
    done(job(), None)
    assert Image.open(io.BytesIO(results[-1])).size == (1200, 800), "das leere Bild statt des Fotos"
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
