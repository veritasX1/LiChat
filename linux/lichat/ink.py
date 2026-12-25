"""Invisible ink and ||Spoiler|| (07ecc820, the twin of Android's ui/Ink.kt): many fine grains drift and glitter where the
covered letters would be. A click drives them apart and shows the text; after a while it covers itself again.

The grains are a few small tiles of dots, laid over each other, each wandering and flashing in its own time – the graphics
card draws them, Python only says where the tiles are. So several inked bubbles cost next to nothing, also on a slow machine."""

import math
import random
from functools import lru_cache

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk  # noqa: E402

LAYERS = 12
TILE = 96               # px; a layer repeats after this much, the layers never move together
PER_LAYER = 300         # grains on one tile – together one on about 2.5 px²
SCALE = 2               # drawn for sharp screens
OPENS, CLOSES, FADES = 0.75, 0.55, 0.22     # seconds; the last with „Animationen“ off
HIDDEN = 1              # Pango's fgalpha of covered letters (0 is not allowed), of 65535


def seconds_shown(length):
    """Eight seconds, longer for a text that takes longer to read (as on Android)."""
    return min(60, 8 + max(0, length - 60) * 0.06)


@lru_cache(maxsize=2)
def tiles(dark):
    """The layers' tiles, black or white grains. Drawn by hand: python3-cairo is not among what LiChat asks to install."""
    made, tone, side = [], 0 if dark else 1, TILE * SCALE
    for layer in range(LAYERS):
        r = random.Random(layer)
        cover = [0.0] * (side * side)
        for _ in range(PER_LAYER):
            x, y, size = r.random() * side, r.random() * side, (0.4 + 0.35 * r.random()) * SCALE
            strength, reach = 0.75 + 0.25 * r.random(), math.ceil(size + 0.5)
            for py in range(math.floor(y) - reach, math.floor(y) + reach + 1):
                for px in range(math.floor(x) - reach, math.floor(x) + reach + 1):
                    part = strength * min(1.0, size + 0.5 - math.hypot(px + 0.5 - x, py + 0.5 - y))
                    if part > 0:
                        k = py % side * side + px % side          # a grain over the edge goes on at the other side
                        cover[k] = part + cover[k] * (1 - part)
        pixels = bytearray()
        for part in cover:
            alpha = round(part * 255)
            pixels += bytes((alpha * tone, alpha * tone, alpha * tone, alpha))
        made.append(Gdk.MemoryTexture.new(side, side, Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED, GLib.Bytes.new(bytes(pixels)), side * 4))
    return made


def rect(x, y, w, h):
    return Graphene.Rect().init(x, y, w, h)


class Grains(Gtk.Widget):
    """The drawing over the label; clicks go through."""
    __gtype_name__ = "LiChatInkGrains"

    def __init__(self):
        super().__init__(can_target=False, accessible_role=Gtk.AccessibleRole.PRESENTATION)

    def do_snapshot(self, snapshot):
        bubble = self.get_parent()
        if bubble is not None and bubble.open < 1:
            bubble.draw(snapshot, self)


class InkBubble(Gtk.Overlay):
    """A text bubble with something covered. `markup(alpha)` gives its text with the covered letters that visible
    (HIDDEN … 65535, None: fully shown); `ranges` are the covered places in the shown text (characters); `white()`: light grains?"""
    __gtype_name__ = "LiChatInkBubble"

    def __init__(self, label, markup, ranges, shown, white):
        super().__init__(child=label, halign=label.get_halign(), margin_top=label.get_margin_top())
        label.set_margin_top(0)
        label.set_halign(Gtk.Align.FILL)
        self.label, self.markup, self.ranges, self.white = label, markup, ranges, white
        self.shown, self.open, self.time, self.tap = shown, 1.0 if shown else 0.0, random.random() * 60, None
        self.last, self.ticking, self.waiting, self.alpha = None, 0, 0, None
        self.grains = Grains()
        self.add_overlay(self.grains)
        self.set_letters()
        where = Gtk.GestureClick(button=1, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        where.connect("pressed", lambda g, _n, x, y: setattr(g.get_widget(), "tap", (x, y)))
        self.add_controller(where)
        self.connect("map", lambda w: w.run())
        self.connect("unmap", lambda w: w.rest())

    def set_letters(self):
        """The letters come late and fade in; as long as they are covered they are not to be seen at all."""
        share = min(1.0, max(0.0, (self.open - 0.15) / 0.7))
        alpha = None if share >= 1 else max(HIDDEN, round(share * 16) * 4095)
        if alpha != self.alpha or self.alpha is None and self.open == 0:
            self.alpha = alpha
            self.label.set_markup(self.markup(alpha))

    def reveal(self, shown):
        self.shown = shown
        if not shown:
            self.label.select_region(0, 0)
        if self.get_mapped():
            self.run()
        else:
            self.open = 1.0 if shown else 0.0
            self.set_letters()

    # -------------------------------------------------------------------------------------- the clock

    def moving(self):
        return Gtk.Settings.get_default().get_property("gtk-enable-animations")

    def busy(self):
        """Something to move: the grains are there and to be seen, or the text is just being (un)covered."""
        if self.open != (1.0 if self.shown else 0.0):
            return True
        if self.shown or not self.moving():
            return False
        window = self.get_root()
        if not isinstance(window, Gtk.Window) or not window.is_active():
            return False
        view = self.get_ancestor(Gtk.ScrolledWindow)
        if view is None:
            return True
        found, at = self.compute_bounds(view)
        return found and at.get_y() < view.get_height() and at.get_y() + at.get_height() > 0

    def run(self):
        if self.waiting:
            GLib.source_remove(self.waiting)
            self.waiting = 0
        if not self.ticking:
            self.last = None
            self.ticking = self.add_tick_callback(InkBubble.tick)

    def rest(self):
        if self.ticking:
            self.remove_tick_callback(self.ticking)
        if self.waiting:
            GLib.source_remove(self.waiting)
        self.ticking = self.waiting = 0

    def look(self):
        """Out of sight or behind another window nothing is drawn; now and then a look whether that has changed."""
        if not self.busy():
            return True
        self.waiting = 0
        self.run()
        return False

    def tick(self, clock):
        now = clock.get_frame_time() / 1e6
        step = min(0.1, now - self.last) if self.last is not None else 0.0
        self.last = now
        if not self.busy():
            self.ticking = 0
            if not self.shown and self.moving():
                self.waiting = GLib.timeout_add(400, self.look)
            return False
        goal = 1.0 if self.shown else 0.0
        if self.open != goal:
            takes = FADES if not self.moving() else OPENS if self.shown else CLOSES
            self.open = min(goal, self.open + step / takes) if goal else max(goal, self.open - step / takes)
            self.set_letters()
        if self.moving():
            self.time += step
        self.grains.queue_draw()
        return True

    # -------------------------------------------------------------------------------------- drawing

    def areas(self, onto):
        """The covered letters line by line, in the coordinates of `onto`."""
        layout = self.label.get_layout()
        left, top = self.label.get_layout_offsets()
        found, origin = self.label.compute_point(onto, Graphene.Point().init(left, top))
        if not found:
            return []
        text, out = layout.get_text(), []
        spots = [(len(text[:a].encode()), len(text[:b].encode())) for a, b in self.ranges]
        rows = layout.get_iter()
        while True:
            line, (_ink, box) = rows.get_line_readonly(), rows.get_line_extents()
            first, last = line.get_start_index(), line.get_start_index() + line.get_length()
            for a, b in spots:
                a, b = max(a, first), min(b, last)
                if a < b:
                    x1, x2 = sorted((line.index_to_x(a, False), line.index_to_x(b, False)))
                    out.append(rect(origin.x + (box.x + x1) / 1024, origin.y + box.y / 1024, (x2 - x1) / 1024, box.height / 1024))
            if not rows.next_line():
                return out

    def draw(self, snapshot, onto):
        areas = self.areas(onto)
        if not areas:
            return
        width, height = onto.get_width(), onto.get_height()
        flight = 1 - (1 - self.open) ** 2 if self.moving() else 0.0
        first = areas[0]
        x, y = self.tap or (first.get_x() + first.get_width() / 2, first.get_y() + first.get_height() / 2)
        bubble = Gsk.RoundedRect()
        bubble.init_from_rect(rect(0, 0, width, height), 18)
        snapshot.push_rounded_clip(bubble)
        for k, tile in enumerate(tiles(not self.white())):
            turn, pace = k * 2.399, 0.7 + 0.6 * ((k * 7) % LAYERS) / LAYERS          # golden angle: no two in step
            wave = 0.5 + 0.5 * math.sin(self.time * pace * 3.0 + turn)
            snapshot.push_opacity((0.3 + 0.7 * wave ** 2) * (1 - self.open))
            dx = 5 * math.sin(self.time * pace * 0.55 + turn) + 3 * math.sin(self.time * pace * 0.9 + 2 * turn)
            dy = 5 * math.cos(self.time * pace * 0.5 + 3 * turn) + 3 * math.sin(self.time * pace * 0.8 + turn)
            snapshot.save()
            if flight:
                grow = 1 + flight * (0.6 + 1.6 * k / LAYERS)
                snapshot.translate(Graphene.Point().init(x, y))
                snapshot.scale(grow, grow)
                snapshot.translate(Graphene.Point().init(-x, -y))
            at = rect(dx, dy, TILE, TILE)
            for area in areas:
                snapshot.push_repeat(area, at)
                snapshot.append_texture(tile, at)
                snapshot.pop()
            snapshot.restore()
            snapshot.pop()
        snapshot.pop()
