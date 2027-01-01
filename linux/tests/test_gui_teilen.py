"""Card 47363330 on Ubuntu: right click on a person – „Kontakt akustisch teilen“ / „Kontakt teilen …“; the contact as a card in a
conversation, added only after a question and never verified. Invented people, a server in this process, no sound comes out."""
import os
import sys
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module, ton  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat.notizen import NOTES, NOTES_TITLE  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def button(root, label):
    return next(w for w in walk(root) if isinstance(w, Gtk.Button) and (w.get_label() == label or any(isinstance(c, Gtk.Label) and c.get_label() == label for c in walk(w))))


def picture(win, name):
    if SHOTS is None:
        return
    for _ in range(20):            # nothing drawn yet: there is no node (Broadway, Michelle)
        settle(0.5)
        snap = Gtk.Snapshot()
        Gtk.WidgetPaintable(widget=win).snapshot(snap, win.get_width(), win.get_height())
        node = snap.to_node()
        if node is not None:
            break
    win.get_renderer().render_texture(node, None).save_to_png(str(SHOTS / name))


def main():
    headless_only()
    played = []
    ton.Player.play = lambda self, pcm, done: played.append(pcm)
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"

    def person(name):
        return Account.register(Path(SCRATCH) / name, url, server.store.create_invite(), name)
    max_, erika, paul = person("max"), person("erika"), person("paul")
    with_erika, with_paul = max_.chat_with("erika"), max_.chat_with("paul")
    max_.send(with_erika, "Hallo Erika"), max_.send(with_paul, "Hallo Paul")
    erika.fetch(), paul.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatTeilen")
    app.register()

    def window(account):
        win = app_module.Window(app, account=account, folder=account.folder)
        win.present()
        settle(1)
        return win
    host = window(max_)

    # right click on Erika's row: her name's menu, straight to the tones
    row = next(host.list.get_row_at_index(i) for i in range(2) if host.list.get_row_at_index(i).cid == with_erika)
    for w in walk(row):
        for k in range(w.observe_controllers().get_n_items()):
            c = w.observe_controllers().get_item(k)
            if isinstance(c, Gtk.GestureClick) and c.get_button() == 3:
                c.emit("pressed", 1, 5.0, 5.0)
    settle(0.5)
    picture(host, "menue.png")
    labels = [w.get_label() for w in walk(host.row_menu) if isinstance(w, Gtk.Button)]
    assert labels[-3:] == ["Kontakt akustisch teilen", "Kontakt teilen …", "Gespräch löschen …"], labels
    button(host.row_menu, "Kontakt akustisch teilen").emit("clicked")
    settle(1.5)
    assert len(played) == 1, "die Töne laufen gleich"
    dialog, link_label, _pin = host.code_dialog
    link = link_label.get_label()
    assert dialog.get_heading() == "Kontakt von erika" and "name=erika&weiter=" in link, link
    assert not any(isinstance(w, Gtk.Button) and w.get_label() == "PIN erzeugen" for w in walk(dialog.get_extra_child()))
    picture(host, "teilen.png")

    # into the conversation with Paul
    host.share_buttons[0].emit("clicked")
    settle(0.6)
    chooser, targets = host.forward_dialog
    assert chooser.get_heading() == "Kontakt senden an" and targets == [NOTES, with_paul], targets      # „Notiz an mich“ on top (807d3617), not to erika herself
    picture(host, "auswahl.png")
    next(b for b in walk(chooser.get_extra_child()) if getattr(b, "target", None) == with_paul).emit("clicked")
    settle(0.3)
    assert not any(m.get("text") == link for m in max_.chats[with_paul]["messages"])
    picture(host, "auswahl-gewaehlt.png")
    chooser.emit("response", "senden")
    chooser.force_close()
    settle(1.5)
    assert max_.chats[with_paul]["messages"][-1]["text"] == link

    # and to myself: it lies there, nobody else gets it
    host.show_contact("erika", False)
    settle(0.8)
    host.share_buttons[0].emit("clicked")
    settle(0.6)
    chooser, _targets = host.forward_dialog
    next(b for b in walk(chooser.get_extra_child()) if isinstance(b, Gtk.Button)
         and any(isinstance(w, Gtk.Label) and w.get_label() == NOTES_TITLE for w in walk(b))).emit("clicked")
    chooser.emit("response", "senden")
    chooser.force_close()
    settle(1.5)
    assert [m["text"] for m in max_.chats[NOTES]["messages"]] == [link]
    assert [m["text"] for m in max_.chats[with_paul]["messages"]].count(link) == 1
    host.current = with_paul
    host.show_conversation()
    picture(host, "karte-gesendet.png")
    assert not any(hasattr(w, "add") for w in walk(host.bubbles) if "lichat-contact" in w.get_css_classes()), "auf der eigenen kein Knopf"

    paul.fetch()
    guest = window(paul)
    guest.current = with_paul
    guest.fill_list()
    guest.show_conversation()
    settle(0.6)
    picture(guest, "karte.png")
    add = next(w for w in walk(guest.bubbles) if isinstance(w, Gtk.Button) and w.get_label() == "Hinzufügen")
    for answer in ("Abbrechen", "Hinzufügen und schreiben"):
        add.emit("clicked")
        settle(0.5)
        ask = guest.heard_dialog
        assert ask.get_heading() == "Kontakt hinzufügen?" and "erika" in ask.get_body() and "weitergegebener" in ask.get_body()
        picture(guest, "frage.png")
        button(ask, answer).emit("clicked")
        settle(1.5)
        assert ("erika" in paul.contacts) == (answer != "Abbrechen")
    assert paul.contacts["erika"]["verifiziert"] is False and paul.person_of(guest.current) == "erika"

    # my own, by the menu on „Neue Nachricht“
    host.show_contact(None, False)
    settle(0.8)
    assert host.code_dialog[0].get_heading() == "Mein Kontakt" and "&fp=" in host.code_dialog[1].get_label() and len(played) == 1
    picture(host, "mein-kontakt.png")
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
