"""„Konto löschen …“ (0dfe02d9) in the real window: the name has to be typed, a problem is said there, then nothing of LiChat is left – and nothing else is gone.
Invented people, a server in this process, folders of its own, only in an invisible session."""
import os
import shutil
import threading
from pathlib import Path
from unittest import mock
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, texts, until, walk
from test_gui_fotos import shot

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, konto, konto_view  # noqa: E402
from lichat.account import Account, LiChatError  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


class Ring:
    """A keyring in memory."""

    def __init__(self, key):
        self.key = key

    def load(self, _folder):
        return self.key

    def delete_all(self, _folder):
        self.key = None


def main():
    headless_only()
    base = Path(SCRATCH)
    folder, cache, start = base / "lichat" / "konto", base / "cache", base / "autostart" / "lichat.desktop"
    server = create_app(str(base / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    register = lambda place, name, key=None: Account.register(place, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), name, key)
    ring = Ring(os.urandom(32))
    folder.parent.mkdir()
    erika, max_ = register(folder, "erika.mustermann", ring.key), register(base / "max", "max")
    cid = erika.start(["max"])
    max_.fetch(), erika.send(cid, "Hallo Max"), max_.fetch()
    (cache / "lichat" / "update").mkdir(parents=True), (cache / "anderes").mkdir(), start.parent.mkdir()
    start.write_text("[Desktop Entry]\n")
    (folder.parent / "main.py").write_text("das Programm")
    server.store.set_operator("erika.mustermann")
    os.environ["XDG_CACHE_HOME"] = str(cache)
    app_module.data_folder, app_module.AUTOSTART = lambda: folder, start
    Adw.init()
    app_module.load_css()
    app_module.DEFAULTS["erklaert"] = True
    app_module.DEFAULTS["hintergrund"] = False
    app = Adw.Application(application_id="de.example.LiChatKonto")
    app.register()
    window = app_module.Window(app, account=erika, folder=folder, key_store=ring)
    window.present()
    settle(0.5)
    menu = window.main_menu
    last = menu.get_n_items() - 1
    assert menu.get_item_attribute_value(last, "label", None).get_string() == "Konto löschen …" and window.lookup_action("kontoloeschen")
    window.lookup_action("kontoloeschen").activate(None)
    settle(0.5)
    dialog, typed, no, yes, problem = window.account_end_dialog
    until(lambda: any(isinstance(w, Gtk.Label) and w.get_label() == konto_view.OPERATOR and w.get_visible() for w in walk(dialog)), 10)
    settle(0.3)
    said = " ".join(texts(dialog))
    assert konto_view.ALL in said and konto_view.NAME in said and konto_view.MASTODON not in said
    shot(window, "konto-loeschen.png")
    for wrong in ("", "erika", "max", "erika.mustermann2"):
        typed.set_text(wrong)
        assert not yes.get_sensitive(), wrong
    typed.set_text(" Erika.Mustermann ")
    assert yes.get_sensitive()

    # an older server: said there, nothing has happened
    with mock.patch.object(konto, "delete_for_good", side_effect=LiChatError(konto.TOO_OLD)):
        yes.emit("clicked")
        assert not yes.get_sensitive() and not dialog.get_can_close()
        until(lambda: problem.get_visible(), 10)
    assert problem.get_label() == konto.TOO_OLD and yes.get_sensitive() and dialog.get_can_close()
    assert (folder / "account.json").exists() and ring.key and not erika.chats[cid].get("removed")
    settle(0.3)
    shot(window, "konto-loeschen-alt.png")
    for one in (typed, problem, no, yes):
        ok, place = one.compute_bounds(dialog.get_child())
        assert ok and place.get_y() + place.get_height() <= dialog.get_child().get_height(), "Feld, Meldung und Knöpfe bleiben zu sehen"

    # no connection: what has become of it can be read in full, also in a small window
    window.set_default_size(360, 400)
    settle(0.5)
    for number, words in enumerate((konto.STILL_THERE, konto.PARTLY, konto.UNCLEAR)):
        with mock.patch.object(konto, "delete_for_good", side_effect=LiChatError(words)):
            yes.emit("clicked")
            until(lambda: problem.get_label() == words and problem.get_visible() and yes.get_sensitive(), 10)
        settle(0.4)
        shot(window, f"konto-ohne-verbindung-{number + 1}.png")
        for one in (typed, problem, no, yes):
            ok, place = one.compute_bounds(window)               # not in the dialog: that one may be higher than the window, and is cut off
            assert ok and place.get_y() >= 0 and place.get_y() + place.get_height() <= window.get_height(), (words, one, window.get_height())
        assert not problem.get_layout().is_ellipsized() and problem.get_layout().get_pixel_size()[1] <= problem.get_height(), words
    window.set_default_size(980, 640)
    settle(0.4)

    with mock.patch.object(window, "quit_all") as ended:
        yes.emit("clicked")
        until(lambda: ended.called, 30)
    assert server.store.devices("erika.mustermann") == [] and ring.key is None
    assert not folder.exists() and not (cache / "lichat").exists() and not start.exists()
    assert (folder.parent / "main.py").exists() and (cache / "anderes").exists(), "nur, was LiChat gehört, und nicht das Programm"
    max_.fetch()
    assert any(m.get("text") == "Hallo Max" for m in max_.chats[cid]["messages"])
    settle(1.5)
    assert not folder.exists(), "nichts schreibt danach noch einmal hinein"

    # something would not go: it says what, and ends only then
    with mock.patch.object(window, "quit_all") as ended, mock.patch.object(konto, "wipe", return_value=["/dort/drüben"]):
        folder.mkdir()
        window.account_is_gone(dialog)
        until(lambda: len(window.account_end_dialog) == 1, 10)
        settle(0.4)
        last = window.account_end_dialog[0]
        assert "/dort/drüben" in last.get_body() and not ended.called, (last.get_body(), ended.called)
        shot(window, "konto-rest.png")
        next(b for b in walk(last) if isinstance(b, Gtk.Button) and b.get_label() == "LiChat beenden").emit("clicked")
        until(lambda: ended.called, 5)
    shutil.rmtree(folder)                    # only the lock of the mocked end
    # switched off in the middle: the next start finishes it and begins like the first time
    (folder / "anhaenge").mkdir(parents=True), (folder / konto.BEGUN).touch()
    ring.key = b"x" * 32
    fresh = app_module.Window(app, folder=folder, key_store=ring)
    assert not folder.exists() and ring.key is None and fresh.account is None and fresh.unopened is None
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
