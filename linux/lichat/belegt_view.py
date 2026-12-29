"""„Speicher“ in the menu (f208): what LiChat takes on this computer. Counted beside the window, a tap on a conversation opens its „Medien“."""
import shutil

from gi.repository import Adw, Gio, GLib, Gtk, Pango

from .belegt import usage
from . import account  # noqa: F401  first: it loads stuecke itself, once it has what that needs
from .stuecke import size_text

ABOUT = "Das zählt nur auf diesem Computer. LiChat löscht hier nichts und meldet niemandem etwas."
MOST = 30            # conversations shown


class SpaceUI:
    """Part of the window."""

    space_dialog = None

    def space_setup(self):
        action = Gio.SimpleAction.new("speicher", None)
        action.connect("activate", lambda *_: self.show_space())
        self.add_action(action)

    def show_space(self):
        account = self.only_lichat()
        if account is None or self.space_dialog is not None:
            return
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_start=20, margin_end=20, margin_top=12, margin_bottom=24)
        wait = Adw.Spinner(width_request=32, height_request=32, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, vexpand=True)
        wait.update_property([Gtk.AccessibleProperty.LABEL], ["Wird gezählt"])
        page.append(wait)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=page, hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar())
        dialog = self.space_dialog = Adw.Dialog(title="Speicher", content_width=480, content_height=600, child=view)
        dialog.connect("closed", lambda *_: setattr(self, "space_dialog", None))
        dialog.present(self)

        def look():
            with account.lock:
                chats = {c: {"messages": list(chat.get("messages") or [])} for c, chat in account.chats.items()}
            return usage(account.folder, chats), shutil.disk_usage(account.folder).free

        def done(found, error):
            if self.space_dialog is dialog:
                page.remove(wait)
                if error:
                    page.append(Gtk.Label(label=error, wrap=True))
                else:
                    self.draw_space(page, *found)
        self.worker.wait(look, done)          # a thread of its own: neither a text nor an upload stands in its way

    def draw_space(self, page, found, free):
        page.append(Gtk.Label(label=size_text(found["gesamt"]), css_classes=["title-1"]))
        page.append(Gtk.Label(label=f"belegt LiChat, {size_text(free)} sind noch frei", css_classes=["lichat-subtitle"], wrap=True))
        kinds = Adw.PreferencesGroup()
        for kind, size in sorted(found["arten"].items(), key=lambda k: -k[1]):
            if size:
                kinds.add(self.space_row(kind, size))
        page.append(kinds)
        there = [x for x in found["gespraeche"] if x[0] in self.account.chats]
        if there:
            chats = Adw.PreferencesGroup(title="Fotos und Dateien je Gespräch")
            for cid, size, count in there[:MOST]:
                row = self.space_row(self.account.title(cid), size, "1 Datei" if count == 1 else f"{count} Dateien")
                row.set_activatable(True)
                row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
                row.connect("activated", lambda _r, c=cid: self.space_open(c))
                chats.add(row)
            page.append(chats)
        page.append(Gtk.Label(label=ABOUT, wrap=True, xalign=0, css_classes=["lichat-subtitle"]))

    @staticmethod
    def space_row(title, size, subtitle=""):
        row = Adw.ActionRow(title=GLib.markup_escape_text(title), subtitle=subtitle, title_lines=1)
        row.add_suffix(Gtk.Label(label=size_text(size), css_classes=["dim-label", "numeric"], ellipsize=Pango.EllipsizeMode.NONE))
        return row

    def space_open(self, cid):
        self.space_dialog.close()
        if cid in self.account.chats:
            self.show_media(cid)
