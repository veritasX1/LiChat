"""The Fediverse on Ubuntu (a18c028c): switching it on, the net of a new conversation, what always says „unverschlüsselt“, requests, what is not
offered there. Invented people, the bridge of test_fedi.py, no net. Started like test_gui_lang.py; [--shots <folder>]"""
import os
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat import farben  # noqa: E402
from lichat.account import Account, LiChatError, unreachable  # noqa: E402
from lichat.fedi_view import NOT_HERE, OPEN_LINE  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_fedi import MAX, OTHER, Bridge, note  # noqa: E402
from test_gui_teilen import picture, walk  # noqa: E402


def labels(root):
    return [w.get_label() for w in walk(root) if isinstance(w, Gtk.Label) and w.get_mapped()]


def button(root, text):
    return next(w for w in walk(root) if isinstance(w, Gtk.Button) and w.get_mapped() and (w.get_label() == text or text in labels(w)))


def until(what, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if what():
            return True
        settle(0.1)
    return False


def main():
    headless_only()
    store = {}
    httpd = make_server("127.0.0.1", 0, lambda e, s: store["app"](e, s), handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    store["app"] = create_app(str(Path(SCRATCH) / "server"))
    url = f"http://127.0.0.1:{httpd.server_port}"

    def person(name, first):
        account = Account.register(Path(SCRATCH) / name, url, store["app"].store.create_invite(), name)
        account.set_name(first, "Mustermann")
        return account
    me, paul = person("erika", "Erika"), person("paul", "Paul")
    pair = me.start(["paul"])
    paul.fetch(), me.fetch()
    bridge = Bridge()
    bridge.on(me)
    real = me.server.call

    def call(method, path, body=None, timeout=15):         # the fake cannot wake a waiting fetch
        return real(method, path.replace("warten=50", "warten=1").replace("warten=25", "warten=1"), body, timeout)
    me.server.call = call

    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatFediverse")
    app.register()
    win = app_module.Window(app, account=me, folder=me.folder)
    win.present()
    settle(1)
    if win.get_visible_dialog():
        win.get_visible_dialog().force_close()
        settle(0.5)

    # not on yet: a new conversation has no choice, the menu offers it
    win.start_composing()
    settle(0.5)
    assert not win.net_line.get_visible() and not win.fedi_here()
    named = [win.main_menu.get_item_attribute_value(i, "label", None) for i in range(win.main_menu.get_n_items())]
    assert "Fediverse …" in [v.get_string() for v in named if v]
    win.lookup_action("fediverse").activate(None)
    settle(0.7)
    assert "nicht Ende-zu-Ende-verschlüsselt" in win.fedi_dialog.get_body() and "öffentlich" in win.fedi_dialog.get_body()
    assert win.fedi_dialog.fedi_name.get_text() == "Erika Mustermann"
    picture(win, "f1-einschalten.png")
    assert not bridge.name, "nothing before the tap"
    win.fedi_dialog.emit("response", "ja")
    win.fedi_dialog.force_close()
    assert until(lambda: win.fedi_dialog and "erika@a.example" in labels(win.fedi_dialog)), bridge.calls
    picture(win, "f2-einstellungen.png")
    win.fedi_dialog.force_close()
    settle(0.5)

    # the net is chosen, an address does not decide it
    win.start_composing()
    settle(0.3)
    assert win.net_line.get_visible() and win.net == "lichat"
    win.to_entry.set_text("max@b.example")
    assert not win.fedi_here() and win.input.placeholder.get_label() == "LiChat"
    first = {"Dein Server und der andere Server können diese Nachrichten lesen.",
             "Wer dir auf Mastodon nicht folgt, findet deine Nachricht dort oft nur unter „Gefilterte Benachrichtigungen“."}
    assert not first & set(labels(win)), "only for the Fediverse"
    win.net_fedi.set_active(True)
    settle(0.3)
    assert win.fedi_here() and OPEN_LINE in labels(win.title_box) and win.input.placeholder.get_label() == "Fediverse-Nachricht"
    assert first <= set(labels(win)), "who can read it, and where Mastodon puts it"
    assert not win.attach_button.get_visible() and not win.contact_button.get_visible() and not win.mic.get_visible()
    win.to_entry.set_text("niemand@b.example")
    win.input.set_text("Guten Tag")
    picture(win, "f3-neu.png")
    win.send()
    assert until(lambda: "gibt es dort nicht" in win.notice.get_label())
    win.fetched([])
    assert win.notice.get_visible(), "a fetch right after it does not wipe it away"
    win.notice_at -= 9
    win.fetched([])
    assert not win.notice.get_visible()
    win.no_way("Keine Verbindung")
    win.fetched([])
    assert not win.notice.get_visible(), "the connection is back"
    # the sending itself found no way: the line goes as soon as it went out after all, not after the next fetch
    win.show_notice(app_module.plainly(unreachable(ConnectionRefusedError())))
    assert win.notice.get_visible() and "Keine Verbindung" in win.notice.get_label()
    win.resent()
    assert not win.notice.get_visible(), "it went out"
    win.show_notice("Etwas anderes")
    win.resent()
    assert win.notice.get_visible(), "only that one"
    win.show_notice("")
    assert win.input.get_text() == "Guten Tag" and bridge.sent == []
    win.to_entry.set_text("@max@b.example")
    win.send()
    assert until(lambda: bridge.sent), win.notice.get_label()
    cid = "fedi:max@b.example"
    assert until(lambda: win.current == cid and me.chats[cid]["messages"][0]["status"] == "gesendet")
    settle(0.5)
    assert win.input.get_text() == "" and win.net == "lichat"
    head = labels(win.title_box)
    assert OPEN_LINE in head and "max@b.example" in head, head
    assert "Fediverse" in labels(win.list_rows[cid]) and "Fediverse" not in labels(win.list_rows[pair])

    # what comes in
    bridge.put(note(1, "Hallo Erika, schön von dir zu hören! *Kein* fetter Text, aber https://b.example/seite", at=int(time.time())))
    bridge.put(note(2, "Das Ende verrate ich hier.", hinweis="Spoiler zum Film", at=int(time.time())))
    bridge.put(note(3, "", anhaenge=[{"art": "bild", "url": "https://bilder.example/1.jpg", "alt": "Ein See am Abend"}], at=int(time.time())))
    assert until(lambda: len(me.chats[cid]["messages"]) == 4)
    settle(0.7)
    shown = labels(win.bubbles)
    assert any("*Kein* fetter Text" in t for t in shown), shown
    assert "Inhaltswarnung: Spoiler zum Film" in shown and "Das Ende verrate ich hier." not in shown + labels(win.list)
    assert any("bilder.example" in t for t in shown) and "Ein See am Abend" in shown
    button(win.bubbles, "Anzeigen").emit("clicked")
    settle(0.5)
    assert "Das Ende verrate ich hier." in labels(win.bubbles)
    begun = time.monotonic()
    win.input.set_text("Bis bald!")
    win.send()
    assert time.monotonic() - begun < 0.1
    assert until(lambda: len(bridge.sent) == 2) and bridge.sent[1]["antwort_auf"].endswith("/notes/3")
    bridge.put({"t": "zustellung", "id": bridge.sent[0]["id"], "stand": "zugestellt"})
    bridge.put({"t": "zustellung", "id": bridge.sent[1]["id"], "stand": "gescheitert", "grund": "nicht_erreichbar"})
    assert until(lambda: me.chats[cid]["messages"][-1].get("gescheitert"))
    settle(0.7)
    assert any(t.startswith("Nicht zugestellt: Der andere Server ist nicht erreichbar.") for t in labels(win.bubbles)), labels(win.bubbles)
    picture(win, "f4-gespraech.png")
    next(w for w in walk(win.bubbles) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-failed")).emit("clicked")
    assert until(lambda: len(bridge.sent) == 3) and bridge.sent[2]["id"] != bridge.sent[1]["id"]
    settle(0.5)
    button(win.bubbles, "Bild auf bilder.example öffnen …").emit("clicked")
    settle(0.5)
    assert "https://bilder.example/1.jpg" in win.fedi_dialog.get_body()
    win.fedi_dialog.force_close()

    # what is not there is not offered, and refused when it comes another way
    message = me.chats[cid]["messages"][1]
    win.message_menu(cid, message, win.bubble_of[message["mid"]])
    settle(0.4)
    offered = [w.get_label() for w in walk(win.open_menu) if isinstance(w, Gtk.Button)]
    assert offered == ["Kopieren", "Löschen"], offered
    win.open_menu.popdown()
    win.reply_last()
    assert win.reply_to is None
    count = len(bridge.sent)
    texture = Gdk.MemoryTexture.new(1, 1, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(b"\xff" * 4), 4)
    for value in (texture, Gdk.FileList.new_from_list([Gio.File.new_for_path(__file__)])):
        win.show_notice("")
        assert win.on_drop(None, value, 0, 0) and win.notice.get_label() == NOT_HERE and not win.staged
    win.get_clipboard().set_content(Gdk.ContentProvider.new_for_value(GObject.Value(Gdk.Texture, texture)))
    win.show_notice("")
    formats = win.get_clipboard().get_formats()
    assert formats.contain_gtype(Gdk.Texture), formats.to_string()
    win.input.view.emit("paste-clipboard")          # looked at at once: the next fetch takes the notice away
    assert win.notice.get_label() == NOT_HERE and not win.staged
    win.input.set_text("still")
    for how in ({"silent": True}, {"effect": "knall"}, {"later": time.time() + 999}):
        win.send(**how)
    settle(0.5)
    assert len(bridge.sent) == count and win.input.get_text() == "still"
    win.input.buffer.select_range(*win.input.buffer.get_bounds())
    win.input.wrap("*")
    assert win.input.get_text() == "still", "no signs that only LiChat understands"
    win.ask_forward(pair, {"text": "x"})
    assert cid not in win.forward_dialog[1]
    win.forward_dialog[0].force_close()
    win.info.popup()
    settle(0.5)
    assert OPEN_LINE in labels(win.info.get_popover()) and not any("Sicherheitscode" in t for t in labels(win.info.get_popover()))
    info = win.info.get_popover()
    assert info.get_mapped() and info.get_width() > 200, "it is open"
    win.info.popdown()
    content = info.get_child()              # the invisible screen draws no popovers: its content in a plain window, only for the picture
    info.set_child(None)
    frame = Gtk.Window(child=content, css_classes=["lichat"], decorated=False)
    frame.present()
    picture(frame, "f5-info.png")
    frame.destroy()

    # the two nets keep their looks and their drafts
    win.open_chat(pair)
    settle(0.5)
    assert not win.pane.has_css_class("lichat-fedi") and OPEN_LINE not in labels(win) and win.attach_button.get_visible()
    assert win.input.placeholder.get_label() == "LiChat" and win.input.get_text() == ""
    paul.send(paul.chat(pair)[0] if isinstance(paul.chat(pair), tuple) else pair, "Hallo")
    win.open_chat(cid)
    settle(0.5)
    assert win.input.get_text() == "still"

    # somebody new: name and whole address, not what they say
    bridge.put(note(9, "Streng geheimer Text", who={"adresse": "moritz@c.example", "wer": "https://social.c.example/moritz"}, name="Moritz Mustermann", at=int(time.time())))
    assert until(lambda: win.requests_button.get_visible())
    assert win.requests_button.get_label() == "1 Anfrage"
    win.requests_button.emit("clicked")
    settle(0.8)
    seen = labels(win.requests_dialog)
    assert "Moritz Mustermann" in seen and "moritz@c.example" in seen and not any("geheim" in t for t in seen + labels(win)), seen
    picture(win, "f6-anfrage.png")
    button(win.requests_dialog, "Annehmen").emit("clicked")
    assert until(lambda: win.current == "fedi:moritz@c.example")
    settle(0.5)
    assert "Streng geheimer Text" in labels(win.bubbles)

    # another account behind the address, notifications, off
    noted = []
    win.get_application().send_notification = lambda _id, n: noted.append(n)
    win.settings["vorschau"] = True
    bridge.put(note(10, "Ich bin es", who=OTHER, at=int(time.time())))
    assert until(lambda: me.chats[cid].get("weg"))
    win.open_chat(cid)
    settle(0.5)
    assert not win.input_line.get_visible() and any("ein anderer Account" in t for t in labels(win.bubbles))
    win.notify({"chat": cid, "from": "fedi:max@b.example", "text": "Hallo"})
    win.ask_fedi_off()
    settle(0.5)
    assert "erreichen dich deine Kontakte wie vorher" in win.fedi_dialog.get_body()
    picture(win, "f7-ausschalten.png")
    win.fedi_dialog.emit("response", "ja")
    win.fedi_dialog.force_close()
    assert until(lambda: not bridge.name)
    win.open_chat("fedi:moritz@c.example")
    settle(0.5)
    assert not win.input_line.get_visible() and any("ausgeschaltet" in t for t in labels(win.bubbles))
    assert len(me.fedi_requests) == 1 and not win.requests_button.get_visible(), "nobody can be answered now"
    picture(win, "f8-aus.png")
    # a pause: the way back suggests the name of before, deleting for good is there too and stands apart
    win.show_fedi()
    settle(0.5)
    assert any("Dein Server hebt dein Profil auf" in t for t in labels(win.fedi_dialog))
    picture(win, "f8b-pause.png")
    button(win.fedi_dialog, "Profil endgültig löschen …").emit("clicked")
    settle(0.5)
    assert win.fedi_dialog.get_heading() == "Profil endgültig löschen?" and \
        "Auf manchen Servern kannst du als erika@a.example danach niemanden mehr erreichen, auch wenn du das Fediverse wieder einschaltest." in win.fedi_dialog.get_body()
    picture(win, "f8c-loeschen.png")
    win.fedi_dialog.emit("response", "nein")
    win.fedi_dialog.force_close()
    assert me.fedi["pause"]
    win.show_fedi()
    settle(0.3)
    button(win.fedi_dialog, "Einschalten …").emit("clicked")
    settle(0.3)
    assert win.fedi_dialog.fedi_name.get_text() == me.fedi["name"] != ""
    win.fedi_dialog.force_close()
    me.fedi_on("Erika Mustermann")
    win.fill_list()
    assert win.requests_button.get_visible() and win.requests_button.get_label() == "1 Anfrage", "still there"

    # dark, and the colour in every combination
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    win.settings["darstellung"] = "dunkel"
    win.follow_appearance()
    win.open_chat(cid)
    settle(0.7)
    picture(win, "f9-dunkel.png")
    own, more = farben.table()
    for combination in own + more:
        for dark in (False, True):
            named = farben.named(combination["id"], dark)
            assert farben.contrast(farben.rgb(named["lc_fedi"]), farben.WHITE) >= 4.5
            assert farben.contrast(farben.rgb(named["lc_fedi_text"]), farben.rgb(named["lc_ground"])) >= 4.5, combination["id"]
    win.stop()
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
