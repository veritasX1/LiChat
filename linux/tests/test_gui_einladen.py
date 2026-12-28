"""Who may invite (3f187e40), in the window: whoever may not reads who can, whoever runs the server finds „Dein Server“ in the menu. Invented people,
a server in this process, only in an invisible session. Pictures with --shots <folder>."""
import sys
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until
from test_gui_fotos import shot, walk

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat.einladen_view import still_open, who_invites  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def main():
    headless_only()
    assert who_invites([]) == "Einladen kann auf diesem Server nur der Betreiber."
    assert who_invites(["Erika"]) == "Einladen kann auf diesem Server nur der Betreiber: Erika"
    assert who_invites(["Erika", "Max", "Paul"]) == "Einladen können auf diesem Server nur die Betreiber: Erika, Max und Paul"
    assert still_open(1).startswith("Eine Einladung") and still_open(2).startswith("2 Einladungen")
    server = create_app(str(Path(SCRATCH) / "server"), public="https://chat.example.org")
    server.store.set_who_invites("alle")
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, max_ = (Account.register(Path(SCRATCH) / name, url, server.store.create_invite(), name) for name in ("erika", "max"))
    max_.send(max_.start(["erika"]), "Hallo")
    erika.fetch()
    server.store.set_operator("erika")
    max_.new_invite(), max_.new_invite()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Einladen")
    app.register(None)
    app_module.DEFAULTS["erklaert"] = True

    def window(account):
        win = app_module.Window(app, account=account, folder=account.folder)
        win.present()
        settle(0.8)
        return win

    def labels(win):
        found = [win.main_menu.get_item_attribute_value(i, "label", None) for i in range(win.main_menu.get_n_items())]
        return [a and a.get_string() for a in found]

    def contact_menu(win):
        win.contact_button.popup()
        settle(0.6)
        popover = win.contact_button.get_popover()
        words = [w for w in walk(popover.get_child()) if isinstance(w, Gtk.Label) and w.get_mapped() and w.get_label().startswith("Einladen k")]
        buttons = [w for w in walk(popover.get_child()) if isinstance(w, Gtk.Button) and w.get_mapped() and w.get_label() == "Jemanden einladen"]
        return popover, bool(buttons), words[0].get_label() if words else None

    # whoever runs it: the menu learns it when it is opened, no restart
    host = window(erika)
    assert "Dein Server …" not in labels(host)
    host.menu_button.popup()
    until(lambda: "Dein Server …" in labels(host))
    host.menu_button.popdown()
    at = labels(host)
    assert at.index("Dein Server …") == at.index("Über LiChat") - 1
    host.activate_action("win.server", None)
    dialog = host.server_dialog
    settle(0.6)
    assert not dialog.server_row.get_active() and "können alle" in dialog.server_foot.get_label()
    shot(host, "server-1-alle.png")

    # two of Max are open: asked first, and „Abbrechen“ leaves everything
    dialog.server_row.set_active(True)
    until(lambda: getattr(host, "server_question", None) is not None)
    settle(0.5)
    assert host.server_question.get_body().startswith("2 Einladungen") and server.store.who_invites() == "alle"
    shot(host, "server-2-frage.png")
    host.server_question.emit("response", "nein")
    host.server_question.force_close()
    settle(0.3)
    assert not dialog.server_row.get_active() and dialog.server_row.get_sensitive() and server.store.who_invites() == "alle"
    host.server_question = None
    dialog.server_row.set_active(True)
    until(lambda: host.server_question is not None)
    host.server_question.emit("response", "ja")
    host.server_question.force_close()
    until(lambda: server.store.who_invites() == "betreiber" and dialog.server_row.get_sensitive())
    assert dialog.server_row.get_active() and "nur mit einer Einladung von dir" in dialog.server_foot.get_label()
    settle(0.4)
    shot(host, "server-3-nur-ich.png")

    # Max reads who can – at once when he opens it, and with the shown name
    erika.set_name("Erika", "Mustermann")
    max_.fetch()
    guest = window(max_)
    popover, may, _words = contact_menu(guest)
    until(lambda: not max_.inviting()["darf"])
    settle(0.3)
    popover.popdown()
    popover, may, words = contact_menu(guest)
    assert not may and words == "Einladen kann auf diesem Server nur der Betreiber: Erika Mustermann", words
    shot(popover, "einladen-nur-betreiber.png")
    popover.popdown()
    guest.menu_button.popup()
    settle(0.5)
    guest.menu_button.popdown()
    assert "Dein Server …" not in labels(guest)

    # the other way there is nothing to ask; Max may again
    host.server_question = None
    dialog.server_row.set_active(False)
    until(lambda: server.store.who_invites() == "alle" and dialog.server_row.get_sensitive())
    assert host.server_question is None
    contact_menu(guest)[0].popdown()
    until(lambda: max_.inviting()["darf"])
    popover, may, words = contact_menu(guest)
    assert may and words is None
    popover.popdown()

    # nobody else's open: switched without a question
    server.store.set_who_invites("betreiber"), server.store.set_who_invites("alle")
    dialog.server_row.set_active(True)
    until(lambda: server.store.who_invites() == "betreiber" and dialog.server_row.get_sensitive())
    assert host.server_question is None

    # closed for Max while his window still thinks he may: the refusal in words, no empty code
    guest.show_invite()
    until(lambda: "nur der Betreiber" in guest.invite_dialog[0].get_body())
    settle(0.4)
    shot(guest, "einladen-abgelehnt.png")
    guest.invite_dialog[0].force_close()

    # out of reach: what the server said last stays, the switch goes back and says why
    httpd.shutdown()
    httpd.server_close()
    dialog.server_row.set_active(False)
    until(lambda: dialog.server_note.get_visible(), 30)
    assert dialog.server_row.get_active() and dialog.server_note.get_label().endswith("Es bleibt, wie es war."), dialog.server_note.get_label()
    shot(host, "server-4-kein-netz.png")
    dialog.force_close()
    popover, may, words = contact_menu(guest)
    assert may == max_.inviting()["darf"]
    popover.popdown()
    print("ALLES OK", flush=True)
    for win in (host, guest):
        win.stop()


if __name__ == "__main__":
    sys.exit(main())
