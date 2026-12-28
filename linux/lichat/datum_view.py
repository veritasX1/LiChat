"""„Zu Datum springen“: a calendar with the days on which something was written; the conversation then shows the first message of that day."""
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402


STRIP = 64                 # px


def days_of(messages):
    """{(year, month, day): (mid of the first message shown for that day, how many)}, in the time of this computer."""
    found = {}
    for m in messages:
        if m.get("mid") and m.get("at"):
            day = time.localtime(m["at"])[:3]
            mid, many = found.get(day, (m["mid"], 0))
            found[day] = mid, many + 1
    return found


def nearest(days, day):
    """That day, the next one after it with a message, or the last there is; None: nothing written at all."""
    return min((d for d in days if d >= day), default=max(days, default=None))


def in_words(day):
    return f"{day[2]:02d}.{day[1]:02d}.{day[0]}"


class DateUI:
    """Part of the window."""

    date_dialog = None

    def date_button(self, popdown):
        button = Gtk.Button(label="Zu Datum springen …", css_classes=["flat"])
        button.connect("clicked", lambda *_: (popdown(), self.ask_date()))
        return button

    def day_in_view(self):
        """Of the uppermost message that can be seen; a strip of the one before, as a jump leaves it, does not count."""
        top = self.scroller.get_vadjustment().get_value()
        key = next((key for key, y, height in self.places() if y + height > top + STRIP), None)
        at = next((m["at"] for m in self.listed(self.current) if key and m.get("mid") == key), None)
        return time.localtime(at)[:3]                 # None: today

    def ask_date(self):
        cid = self.current
        if cid is None or self.composing or self.date_dialog is not None:
            return False
        days = days_of(self.listed(cid))
        if not days:
            self.show_notice("Hier steht noch keine Nachricht.")
            return True
        calendar = Gtk.Calendar(css_classes=["lichat-calendar"])
        found = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=34, css_classes=["lichat-subtitle"])
        begin = Gtk.Button(label="Zum Anfang", hexpand=True)
        show = Gtk.Button(label="Anzeigen", hexpand=True, css_classes=["suggested-action"])
        buttons = Gtk.Box(spacing=8, homogeneous=True)
        buttons.append(begin)
        buttons.append(show)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=16, margin_end=16, margin_top=4, margin_bottom=16)
        for part in (calendar, found, buttons):
            box.append(part)
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar())
        dialog = self.date_dialog = Adw.Dialog(title="Zu Datum springen", child=view, content_width=340, default_widget=show)

        def chosen():
            date = calendar.get_date()
            return date.get_year(), date.get_month(), date.get_day_of_month()

        def look(*_):
            year, month, day = chosen()
            calendar.clear_marks()
            for y, m, d in days:
                if (y, m) == (year, month):
                    calendar.mark_day(d)
            there = nearest(days, (year, month, day))
            if there == (year, month, day):
                many = days[there][1]
                found.set_label("1 Nachricht an diesem Tag" if many == 1 else f"{many} Nachrichten an diesem Tag")
            elif there > (year, month, day):
                found.set_label(f"Keine Nachricht an diesem Tag, die nächste ist vom {in_words(there)}")
            else:
                found.set_label(f"Danach kam keine Nachricht mehr, die letzte ist vom {in_words(there)}")

        def go(day):
            dialog.close()
            if self.current == cid:                # another one may have been opened from a notification meanwhile
                self.go_to(days[day][0])
        for signal in ("day-selected", "notify::month", "notify::year"):
            calendar.connect(signal, look)
        begin.connect("clicked", lambda *_: go(min(days)))
        show.connect("clicked", lambda *_: go(nearest(days, chosen())))
        dialog.connect("closed", lambda *_: setattr(self, "date_dialog", None))
        calendar.select_day(GLib.DateTime.new_local(*(self.day_in_view()), 0, 0, 0))
        look()
        dialog.calendar, dialog.found, dialog.begin, dialog.show_it = calendar, found, begin, show
        dialog.present(self)
        calendar.grab_focus()
        return True
