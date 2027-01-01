"""A click on somebody in the list of a group leads to them alone (b8779b32): the conversation there is, else an empty page, and nothing goes to the
server before the first message. Invented people, a server in this process, only in an invisible session. --shots FOLDER: pictures of it."""
import os
import sys
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import NO_WAY, Account, LiChatError  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
SENTENCE, HINT = "Das Gespräch beginnt mit deiner ersten Nachricht.", "Klicke auf eine Person, um ihr allein zu schreiben."


def every(widget, kind):
    found = [widget] if isinstance(widget, kind) else []
    child = widget.get_first_child()
    while child is not None:
        found += every(child, kind)
        child = child.get_next_sibling()
    return found


def words(widget):
    return [w.get_label() or "" for w in every(widget, Gtk.Label)]


def shot(window, name):
    if SHOTS is None:
        return
    SHOTS.mkdir(parents=True, exist_ok=True)
    snapshot, node, until_ = Gtk.Snapshot(), None, time.monotonic() + 5
    while node is None and time.monotonic() < until_:          # nothing to see before it was drawn once
        settle(0.2)
        Gtk.WidgetPaintable.new(window).snapshot(snapshot, window.get_width(), window.get_height())
        node = snapshot.to_node()
        snapshot = Gtk.Snapshot()
    window.get_native().get_renderer().render_texture(node, None).save_to_png(str(SHOTS / f"person-{name}.png"))


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    names = ("erika", "max", "otto", "paula", "quirin", "rosa")
    erika, max_, otto, paula, quirin, rosa = everybody = [Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in names]
    club = erika.start(list(names[1:]), "Verein")
    for account in everybody[1:] + everybody:
        account.fetch()
    alone = erika.start(["max"])
    erika.send(alone, "bis morgen")
    max_.fetch()
    erika.block("paula", True)
    Adw.init()
    app_module.load_css()
    app_module.DEFAULTS["erklaert"] = True
    app = Adw.Application(application_id="de.example.LiChatPerson")
    app.register()
    window = app_module.Window(app, account=erika, folder=erika.folder)
    window.present()
    window.open_chat(club)
    settle(0.5)

    asked, broken, real = [], [None], erika.server.call

    def call(method, path, *args, **more):
        if method == "POST" and path != "/v1/key-packages":
            asked.append(path)
            if broken[0] and path.startswith(broken[0]):
                raise LiChatError(NO_WAY)
        return real(method, path, *args, **more)
    erika.server.call = call

    def people():
        """The list of the group, opened: {name: its button}."""
        window.open_chat(club)
        window.open_info()
        settle(0.3)
        box = window.info.get_popover().get_child()
        return box, {words(b)[-1]: b for b in every(box, Gtk.Button) if b.has_css_class("lichat-person")
                     and not words(b)[-1].endswith("…")}          # those with an arrow open something else (e882e01f)

    def click(name):
        _box, rows = people()
        asked.clear()
        started = time.monotonic()
        rows[name].emit("clicked")
        took = time.monotonic() - started
        assert took < 0.1, took

    def quiet():
        window.worker.jobs.join()
        settle(0.3)
        assert not [p for p in asked if "messages" in p or "key-packages/" in p], asked

    # the list: everybody is a button, I am the way to „Notiz an mich“ (807d3617), „Entfernen“ is another one
    box, rows = people()
    assert sorted(rows) == sorted(["Ich", *(erika.display(n) for n in names[1:])]), rows
    assert HINT in words(box) and "Ich" in words(box)
    removes = [b for b in every(box, Gtk.Button) if b.get_label() == "Entfernen"]
    assert not any(b.is_ancestor(r) for b in removes for r in rows.values())
    if SHOTS is not None:          # the invisible session draws no popover: the same in a window of its own
        window.info.get_popover().set_child(None)
        stand = Adw.Window(content=box, default_width=320, default_height=600)
        stand.add_css_class("lichat")
        stand.present()
        shot(stand, "liste")
        stand.destroy()
    shown = {n: erika.display(n) for n in names}
    window.info.popdown()

    # the one there is
    click(shown["max"])
    until(lambda: window.current == alone and not window.composing, 5)
    quiet()
    assert "bis morgen" in " ".join(words(window.bubbles))
    print("das vorhandene geht auf")

    # nobody yet: an empty page, and going back leaves nothing on either side
    before = len(erika.chats), len(otto.chats)
    window.open_chat(club)
    window.input.set_text("angefangen in der Gruppe")
    click(shown["otto"])
    until(lambda: window.composing and SENTENCE in words(window.bubbles), 5)
    assert window.typed_people() == ["otto"] and not window.to_line.get_visible() and window.input_line.get_visible()
    assert shown["otto"] in words(window.title_box) and window.input.get_text() == ""
    shot(window, "leer")
    if SHOTS is not None:
        settings, manager = Gtk.Settings.get_default(), Adw.StyleManager.get_default()
        dpi = settings.get_property("gtk-xft-dpi")
        settings.set_property("gtk-xft-dpi", 2 * 96 * 1024)
        manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        shot(window, "leer-dunkel-gross")
        manager.set_color_scheme(Adw.ColorScheme.DEFAULT)
        settings.set_property("gtk-xft-dpi", dpi)
    quiet()
    window.open_chat(club)
    settle(0.3)
    otto.fetch()
    assert (len(erika.chats), len(otto.chats)) == before
    assert window.input.get_text() == "angefangen in der Gruppe" and SENTENCE not in words(window.bubbles)
    window.input.set_text("")
    print("antippen und zurück hinterlässt nichts")

    # it cannot begin: the words stay
    click(shown["otto"])
    until(lambda: window.composing, 5)
    broken[0] = "/v1/key-packages/"
    window.input.set_text("Hallo Otto")
    window.send()
    until(lambda: window.notice.get_visible() and window.input.get_sensitive(), 10)
    assert window.input.get_text() == "Hallo Otto" and window.composing and len(erika.chats) == before[0]
    # it begins, the message does not get out: it goes on in there, sending once more begins nothing
    broken[0] = None
    send = erika.send

    def fail(cid, text, **more):
        broken[0] = "/v1/messages"
        try:
            return send(cid, text, **more)
        finally:
            broken[0] = None
    erika.send = fail
    window.send()
    window.send()
    until(lambda: not window.composing, 10)
    erika.send = send
    new = window.current
    assert len(erika.chats) == before[0] + 1 and [m["status"] for m in erika.chats[new]["messages"] if m.get("mid")] == ["fehler"], erika.chats[new]["messages"]
    assert window.input.get_text() == "" and window.notice.get_visible()
    assert erika.resend_failed() == 1
    otto.fetch()
    assert [m["text"] for m in otto.chats[new]["messages"] if m.get("mid")] == ["Hallo Otto"] and len(otto.chats) == before[1] + 1
    print("die erste Nachricht beginnt es, einmal")

    # they write while the empty page is open: mine goes there
    click(shown["quirin"])
    until(lambda: window.composing, 5)
    theirs = quirin.start(["erika"])
    quirin.send(theirs, "zuerst")
    erika.fetch()
    window.input.set_text("danach")
    window.send()
    until(lambda: not window.composing, 10)
    assert window.current == theirs
    print("wer inzwischen selbst geschrieben hat, bekommt sie dort")

    # blocked, and no conversation: asked first
    click(shown["paula"])
    until(lambda: getattr(window, "unblock_dialog", None) is not None, 5)
    settle(0.3)
    assert window.unblock_dialog.get_heading() == f"Du hast {shown['paula']} blockiert" and not window.composing
    shot(window, "blockiert")
    window.unblock_dialog.emit("response", "nein")
    settle(0.3)
    assert "paula" in erika.blocked and not window.composing
    window.unblock_dialog = None
    click(shown["paula"])
    until(lambda: window.unblock_dialog is not None, 5)
    tell = erika._tell_own_devices

    def untold(*_args):
        raise LiChatError(NO_WAY)
    erika._tell_own_devices = untold          # here it is lifted all the same
    window.unblock_dialog.emit("response", "ja")
    until(lambda: window.composing and window.typed_people() == ["paula"], 10)
    erika._tell_own_devices = tell
    assert "paula" not in erika.blocked and window.notice.get_visible() and window.notice.get_label() == NO_WAY
    print("blockiert: erst gefragt")

    # „Neue Nachricht“ is as before – and to one person goes where we write already
    window.start_composing()
    assert window.to_line.get_visible() and window.typed_people() == [] and "Neue Nachricht" in words(window.title_box) and SENTENCE not in words(window.bubbles)
    count = len(erika.chats)
    window.to_entry.set_text("max")
    window.input.set_text("noch etwas")
    window.send()
    until(lambda: not window.composing, 10)
    assert window.current == alone and len(erika.chats) == count, "ein zweites Gespräch mit Max"
    print("„Neue Nachricht“ legt kein zweites an")

    # somewhere else by the time it began: what is typed there stays
    click(shown["rosa"])
    until(lambda: window.composing, 5)
    window.input.set_text("Hallo Rosa")
    window.send()
    window.open_chat(club)
    window.input.set_text("bleibt")
    window.worker.jobs.join()
    settle(0.5)
    assert window.current == club and window.input.get_text() == "bleibt" and window.input.get_sensitive()
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
