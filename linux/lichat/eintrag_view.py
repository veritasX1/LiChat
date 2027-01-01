"""One entry of a conversation's info that opens something (e882e01f): like a row in the settings, with the arrow at its end."""

from gi.repository import Gtk, Pango


def info_entry(words, clicked):
    line = Gtk.Box(spacing=8)
    line.append(Gtk.Label(label=words, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, max_width_chars=36))
    line.append(Gtk.Image(icon_name="go-next-symbolic", css_classes=["dim-label"], accessible_role=Gtk.AccessibleRole.PRESENTATION))
    button = Gtk.Button(child=line, css_classes=["flat", "lichat-person"])
    button.update_property([Gtk.AccessibleProperty.LABEL], [words])
    button.connect("clicked", lambda *_: clicked())
    return button
