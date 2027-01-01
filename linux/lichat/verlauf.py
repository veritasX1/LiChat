"""The transcript of a long conversation stays quick (0032c287): every message has its own block and only what changed is
built anew, only the part around what is read is drawn, and a text bubble is laid out once instead of a dozen times.

[TranscriptUI] belongs to app.Window. Above and below the drawn part lies empty space as high as the rest probably is. When
earlier messages come in, that space shrinks by exactly their height – what is read stays where it is, also in mid-swing.
"""

import math

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk, Pango  # noqa: E402

PAGE = 24              # messages drawn at once when a conversation opens
STEP = 3               # … and added at a time while scrolling: few enough to be ready between two frames (12: 50 ms, a stutter to be seen)
MOST = 90              # at the end: more than this drawn, and the oldest go again
GUESS = 60             # a message's height before the first one was laid out
SPACING, MARGIN = 2, 8
WIDEST = 48            # characters in a line of a bubble


def way_to(widget, above):
    """Where [widget] is under [above]: the number of the child at each level."""
    way = []
    while widget is not above:
        number, before = 0, widget.get_prev_sibling()
        while before is not None:
            number, before = number + 1, before.get_prev_sibling()
        way.insert(0, number)
        widget = widget.get_parent()
    return way


class SnugLayout(Gtk.LayoutManager):
    """A wrapped label exactly as wide as its longest line. GTK does this too (halign start/end), but tries out a dozen
    line breaks for it, each from scratch – with long messages 15 ms each, a second for a conversation. Here it is a few steps
    from a good guess, in one layout.
    [limited]: never wider than [WIDEST] characters (captions, bubbles with a reaction – what stands with them counts too)."""

    def __init__(self, end, limited):
        super().__init__()
        self.font = None
        self.end, self.limited, self.known, self.of, self.around, self.widest, self.as_high = end, limited, {}, None, (0, 0), 0, {}

    def size(self, holder, width):
        label = holder.get_first_child()
        layout = label.get_layout()
        font = layout.get_context().get_serial()
        if layout is not self.of or font != self.font:      # another text or font („Großer Text“ keeps the layout and changes its font)
            style = label.get_style_context()
            inside, line = style.get_padding(), style.get_border()
            self.around = (inside.left + inside.right + line.left + line.right, inside.top + inside.bottom + line.top + line.bottom)
            if self.limited:
                metrics = label.get_pango_context().get_metrics(None, None)
                self.widest = math.ceil(max(metrics.get_approximate_char_width(), metrics.get_approximate_digit_width()) * WIDEST / Pango.SCALE)
            else:
                self.widest = 0
                self.widest = self.lines(layout.copy(), -1)[0]
            self.of, self.font, self.known, self.as_high = layout, font, {}, {}
        beside, above = self.around
        room = max(1, min(width - beside, self.widest) if width >= 0 else self.widest)
        if room not in self.known:
            trial = layout.copy()
            wide, high = self.lines(trial, room)
            if not self.limited and self.widest > room:
                # as low as with the whole width, and as narrow as that allows: no single word left on the last line
                low = max(1, self.widest // max(1, trial.get_line_count()))
                for _ in range(5):
                    middle = (low + wide) // 2
                    if wide - low < 12:
                        break
                    narrower, higher = self.lines(trial, middle)
                    if higher > high:
                        low = middle
                    else:
                        wide = min(middle, narrower)
            self.known[room] = (min(room, wide) + beside, high + above)
            self.as_high[high + above] = self.known[room][0]
        return self.known[room]

    @staticmethod
    def lines(trial, room):
        """The longest line and the height at this width (-1: unbroken)."""
        trial.set_width(room * Pango.SCALE if room > 0 else -1)
        _ink, size = trial.get_extents()
        return math.ceil(size.width / Pango.SCALE) + 1, math.ceil(size.height / Pango.SCALE)

    def do_get_request_mode(self, _holder):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, holder, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            wide = self.size(holder, -1)[0]
            wide = self.as_high.get(for_size, wide)       # GTK asked for the height first: the width that goes with it
            return min(60, wide), wide, -1, -1
        high = self.size(holder, for_size)[1]
        return high, high, -1, -1

    def do_allocate(self, holder, width, height, _baseline):
        wide = min(width, self.size(holder, width)[0])
        place = Gdk.Rectangle()
        place.x, place.y, place.width, place.height = width - wide if self.end else 0, 0, wide, height
        holder.get_first_child().size_allocate(place, -1)


def snug(label, limited=False):
    """The bubble's label in a holder that lays it out quickly; it stands where the label's halign and margin put it."""
    end = label.get_halign() == Gtk.Align.END
    holder = Adw.Bin(child=label, margin_top=label.get_margin_top(), halign=label.get_halign())      # as wide as the text: clicks beside it are none
    label.set_halign(Gtk.Align.FILL)
    label.set_margin_top(0)
    holder.set_layout_manager(SnugLayout(end, limited))
    return holder


def frozen(value):
    """What a message says now, to compare it later – the message itself is changed in place."""
    if isinstance(value, dict):
        return tuple((k, frozen(v)) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return tuple(frozen(v) for v in value)
    if isinstance(value, set):
        return frozenset(value)
    return value


class TranscriptUI:

    def transcript_setup(self):
        self.blocks = {}            # key → (what it shows, its widget), in the order drawn
        self.above, self.below = Gtk.Box(visible=False), Gtk.Box(visible=False)
        self.bubbles.append(self.above)
        self.bubbles.append(self.below)
        self.start, self.drawn_to = 0, None         # the messages drawn; None: up to the last
        self.typical = GUESS
        self.opened = None          # the message just uncovered
        self.anchor = None          # reading further up: (block, how far below the upper edge it stands)
        self.jump = None            # (block, its place) after a jump into the empty space
        self.placing, self.filling_view = False, 0
        self.space = {self.above: 0, self.below: 0}

    # ------------------------------------------------------------------------------------------ blocks

    def clear_transcript(self):
        self.close_menus("open_menu", "versions_menu", "sticker_menu")
        while (child := self.bubbles.get_first_child()) is not None:
            self.bubbles.remove(child)
        self.blocks, self.bubble_of, self.effect_of, self.inks, self.peek_times = {}, {}, {}, {}, []
        self.bubbles.append(self.above)
        self.bubbles.append(self.below)
        self.set_space(self.above, 0)
        self.set_space(self.below, 0)
        self.anchor = self.jump = None

    def let_go(self, widget):
        """A block goes: first what hangs on it."""
        for name in ("open_menu", "versions_menu", "sticker_menu"):
            menu = getattr(self, name, None)
            parent = menu.get_parent() if menu is not None else None
            if parent is not None and (parent is widget or parent.is_ancestor(widget)):
                self.close_menus(name)
        if widget.mid in self.bubble_of and self.bubble_of[widget.mid] is widget.piece:
            for known in (self.bubble_of, self.effect_of, self.inks):
                known.pop(widget.mid, None)
        self.bubbles.remove(widget)

    def lay_blocks(self, wanted):
        """[wanted]: [(key, what it shows, builder)] in order. Only what is new or shows something else is built."""
        keys = {key for key, _s, _b in wanted}
        focus = self.get_focus()
        focus = focus if focus is not None and focus.is_ancestor(self.bubbles) else None
        for key in [k for k in self.blocks if k not in keys]:
            if focus is not None and focus.is_ancestor(self.blocks[key][1]):
                self.input_again()
            self.let_go(self.blocks.pop(key)[1])
        drawn, last = {}, self.above
        for key, shows, build in wanted:
            old = self.blocks.get(key)
            if old is not None and old[0] == shows:
                widget = old[1]
                if widget.get_prev_sibling() is not last:
                    self.bubbles.reorder_child_after(widget, last)
            else:
                way = None
                if old is not None:
                    if focus is not None and focus.is_ancestor(old[1]):
                        way = way_to(focus, old[1])
                        self.set_focus(None)
                    self.let_go(old[1])
                widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SPACING)
                widget.mid = widget.piece = widget.stamp = None
                build(widget)
                self.bubbles.insert_child_after(widget, last)
                if way is not None:
                    self.focus_again(widget, way)
            drawn[key] = (shows, widget)
            last = widget
        self.blocks = drawn
        self.peek_times = [w.stamp for _s, w in drawn.values() if w.stamp is not None]

    def focus_again(self, block, way):
        """What was clicked is drawn anew: the new one has the focus, else GTK gives it to the first thing up in the transcript and scrolls there
        (Michelle 28.12.). Not scrolled to either: it stands where the old one stood."""
        found = block
        for number in way:
            child = found.get_first_child()
            for _ in range(number):
                child = child.get_next_sibling() if child is not None else None
            if child is None:
                break
            found = child
        while found is not None and found is not block and not (found.get_focusable() and found.get_sensitive()):
            found = found.get_parent()
        view = self.scroller.get_child()
        view.set_scroll_to_focus(False)
        if found is None or found is block or not found.grab_focus():
            self.input_again()
        view.set_scroll_to_focus(True)

    def set_space(self, box, height):
        self.space[box] = height = max(0, round(height))
        box.set_size_request(-1, height)
        box.set_visible(height > 0)

    def places(self):
        """[(key, upper edge, height)] of the drawn blocks, as they are or will be laid out."""
        width = self.bubbles.get_width()
        if width <= 0:
            return []
        found, y = [], MARGIN + (self.space[self.above] + SPACING if self.space[self.above] else 0)
        for key, (_shows, widget) in self.blocks.items():
            height = widget.measure(Gtk.Orientation.VERTICAL, width)[1]
            found.append((key, y, height))
            y += height + SPACING
        return found

    def draw_window(self, wanted, count):
        """The blocks and the empty space around them, so that what is read does not move."""
        end = count if self.drawn_to is None else self.drawn_to
        before = {key: y for key, y, _h in self.places()}
        if self.jump is not None:
            before = dict([self.jump])
        self.lay_blocks(wanted)
        self.jump = None
        after = self.places()
        if after and (len(before) == 0 or self.typical == GUESS):
            self.typical = max(20, sum(h + SPACING for _k, _y, h in after) / max(1, end - self.start))
        had = self.space[self.above]
        first = after[0][1] if after else 0
        kept = self.anchor[0] if self.anchor and self.anchor[0] in before else None
        reference = next(((key, y) for key, y, _h in reversed(after) if key in before and (kept is None or key == kept)), None)
        if not self.start:
            space = 0
        elif reference is not None:
            space = before[reference[0]] - (reference[1] - first) - MARGIN - SPACING
            if space < 1:
                space = self.typical * self.start       # guessed too little: once a small push, hold_place makes up for it
        else:
            space = self.typical * self.start
        if reference is not None and had and abs(before[reference[0]] - (reference[1] - first) - MARGIN - (space + SPACING if space else 0)) > 1:
            self.scroller.set_kinetic_scrolling(False)      # the swing would go back to the old place
            self.scroller.set_kinetic_scrolling(True)
        self.set_space(self.above, space)
        self.set_space(self.below, self.typical * (count - end))
        self.place_soon()
        self.fill_soon()

    # ------------------------------------------------------------------------------------------ the place

    def keep_end(self, adjustment):
        """The content changed size: at the end stay there; further up stay on what was read."""
        self.upper = adjustment.get_upper()
        # Not now: a value set while GTK lays the transcript out is overtaken by that layout – on the next frame.
        self.place_soon()
        self.fill_soon()

    def place_soon(self):
        if not self.end_pending:
            self.end_pending = True
            self.scroller.add_tick_callback(self.hold_place)

    def hold_place(self, *_):
        self.end_pending = False
        adjustment = self.scroller.get_vadjustment()
        end = max(0.0, adjustment.get_upper() - adjustment.get_page_size())
        value = None
        if self.stick:
            value = end
        elif self.anchor is not None:
            y, height = next(((y, h) for key, y, h in self.places() if key == self.anchor[0]), (None, 0))
            if y is not None:
                below = self.anchor[1]
                if self.opened == self.anchor[0]:
                    below = min(below, max(0, adjustment.get_page_size() - height - MARGIN))
                value = min(max(0.0, y - below), end)
        if value is not None and abs(value - adjustment.get_value()) >= 1:
            self.placing = True
            adjustment.set_value(value)
            self.placing = False
        return False

    def followed(self, adjustment):
        if self.placing or adjustment.get_upper() != self.upper:
            return                     # a size change, not the person scrolling
        if self.end_pending and abs(adjustment.get_value() - (adjustment.get_upper() - adjustment.get_page_size())) < 1:
            return                     # shorter than before: GTK moved it to the new end – hold_place decides
        self.stick, self.opened = self.at_end(), None
        self.anchor = None if self.stick else self.anchor_at(adjustment.get_value())
        if self.stick and self.unseen:
            self.unseen = 0
            self.new_pill.set_visible(False)
        if self.first_pill.get_visible() and self.first_unread_seen():
            self.first_pill.set_visible(False)
        self.fill_soon()

    def first_unread_seen(self):
        """Whether one is up at the first unread message by now (300129f8)."""
        value = self.scroller.get_vadjustment().get_value()
        return any(key == self.first_pill.target and y >= value for key, y, _h in self.places())

    def anchor_at(self, value):
        """The first block to be seen, and where it stands."""
        return next(((key, y - value) for key, y, height in self.places() if y + height > value), None)

    # ------------------------------------------------------------------------------------------ drawing on

    def fill_soon(self):
        if not self.filling_view:
            self.filling_view = GLib.idle_add(self.fill_view)      # after the frame: scrolling goes on in between

    def fill_view(self):
        """Draws on towards where one scrolls, a few messages at a time, and lets go of what is far away."""
        self.filling_view = 0
        if self.current is None or self.composing or self.shown != self.current or self.account is None \
                or self.current not in self.account.chats:
            return False
        if self.end_pending:
            GLib.timeout_add(16, lambda: self.fill_soon() and False)       # first let the frame pass
            return False
        places = self.places()
        adjustment = self.scroller.get_vadjustment()
        page, value = adjustment.get_page_size(), adjustment.get_value()
        if not places or page <= 0:
            return False
        count = len(self.listed(self.current))
        end = count if self.drawn_to is None else min(self.drawn_to, count)
        top, bottom = places[0][1], places[-1][1] + places[-1][2]
        if self.start and value + page < top - page or end < count and value > bottom + page:
            self.jump_to(value, top, bottom, count, end)
        elif self.start and value - top < page:
            self.start = max(0, self.start - STEP)
            if bottom - (value + page) > 4 * page and end - self.start > PAGE + STEP:
                self.drawn_to = self.reaches(places, count, value + 4 * page)
        elif end < count and bottom - (value + page) < page:
            self.drawn_to = end + STEP if end + STEP < count else None
            if value - top > 4 * page:
                self.start = self.begins(places, value - 3 * page)
        else:
            return False
        self.show_conversation()
        return False

    def number_of(self, key):
        return next((i for i, m in enumerate(self.listed(self.current)) if m.get("mid") == key), None)

    def reaches(self, places, count, y):
        """The number of the message after which nothing below [y] is drawn."""
        for key, upper, _h in places:
            if upper > y and (number := self.number_of(key)) is not None:
                return max(number, self.start + PAGE) if max(number, self.start + PAGE) < count else None
        return self.drawn_to

    def begins(self, places, y):
        """The number of the first message not wholly above [y]."""
        for key, upper, height in places:
            if upper + height > y and (number := self.number_of(key)) is not None:
                return max(self.start, number)
        return self.start

    def jump_to(self, value, top, bottom, count, end):
        """The scroll bar was drawn far into the empty space: the messages that belong there."""
        if value < top:
            number = int(self.start * max(0.0, value) / max(1, top))
        else:
            number = end + int((count - end) * (value - bottom) / max(1, self.space[self.below]))
        self.draw_around(min(count - 1, max(0, number)), 0, value)

    def draw_around(self, number, below_edge, place=None):
        """Message [number] drawn with some around it, [below_edge] under the upper edge."""
        listed = self.listed(self.current)
        self.start = max(0, min(number - PAGE // 3, len(listed) - PAGE))
        self.drawn_to = self.start + PAGE if self.start + PAGE < len(listed) else None
        key = next((m["mid"] for m in listed[number:] if m.get("mid")), None)
        self.stick, self.anchor = False, (key, below_edge)
        self.jump = (key, self.typical * number if place is None else place + below_edge)

    def go_to(self, mid):
        """To a message, drawn or not (first unread, pinned)."""
        number = self.number_of(mid)
        if number is None:
            return
        if mid not in self.blocks:
            self.draw_around(number, 40)
            self.show_conversation()
        self.stick, self.anchor = False, (mid, 40)
        self.place_soon()
        self.fill_soon()

    def stay_at(self, mid, opens=False):
        """What was clicked in this message opens or closes below: the message stays where it is, also when the end was in view. [opens]: where
        there is no room below, it moves up as far as needed, at most to the upper edge (Michelle 28.12.)."""
        y = next((y for key, y, _h in self.places() if key == mid), None)
        if y is not None:
            self.stick, self.anchor, self.opened = False, (mid, y - self.scroller.get_vadjustment().get_value()), mid if opens else None

    def at_end(self):
        adjustment = self.scroller.get_vadjustment()
        return self.drawn_to is None and adjustment.get_value() >= adjustment.get_upper() - adjustment.get_page_size() - 40

    def to_end(self):
        self.stick, self.anchor, self.unseen = True, None, 0
        self.new_pill.set_visible(False)
        if self.drawn_to is not None and self.current is not None:
            self.start, self.drawn_to = max(0, len(self.listed(self.current)) - PAGE), None
            self.show_conversation()
        self.place_soon()

    def scroll_down(self):
        if self.stick:
            self.to_end()
        return False
