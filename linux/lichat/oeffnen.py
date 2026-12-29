"""A link or a file in another program. That it did not work is said: before, a click then simply did nothing."""
from gi.repository import Gio, GLib, Gtk

NO_LINK = "Der Link ließ sich nicht öffnen. Auf diesem Rechner fehlt dafür vielleicht ein Browser."
NO_FILE = "Die Datei ließ sich nicht öffnen. Auf diesem Rechner fehlt dafür vielleicht ein passendes Programm."


def _start(launcher, window, say, words):
    def tried(it, result):
        try:
            it.launch_finish(result)
        except GLib.Error as error:
            if not error.matches(Gtk.DialogError.quark(), Gtk.DialogError.DISMISSED) and not error.matches(Gtk.DialogError.quark(), Gtk.DialogError.CANCELLED):
                say(words)
    launcher.launch(window, None, tried)


def link(uri, window, say):
    _start(Gtk.UriLauncher.new(uri), window, say, NO_LINK)


def file(path, window, say):
    _start(Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))), window, say, NO_FILE)
