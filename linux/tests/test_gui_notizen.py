"""„Notiz an mich“ in the window (807d3617). Invented people, a server in this process, only in an invisible session. --shots FOLDER: pictures."""
import os
import sys
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat.notizen import NOTES  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


def every(widget, kind):
    found = [widget] if isinstance(widget, kind) else []
    child = widget.get_first_child()
    while child is not None:
        found += every(child, kind)
        child = child.get_next_sibling()
    return found


def words(widget):
    return [w.get_label() or "" for w in every(widget, Gtk.Label) if w.get_visible()]


def shot(window, name):
    if SHOTS is None:
        return
    SHOTS.mkdir(parents=True, exist_ok=True)
    node, end = None, time.monotonic() + 5
    while node is None and time.monotonic() < end:
        settle(0.3)
        snapshot = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(window).snapshot(snapshot, window.get_width(), window.get_height())
        node = snapshot.to_node()
    window.get_native().get_renderer().render_texture(node, None).save_to_png(str(SHOTS / f"notiz-{name}.png"))


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, max_, otto = [Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("erika", "max", "otto")]
    fake = max_.start(["erika", "otto"], "Notiz an mich")          # anybody can call a group that
    club = erika.start(["max", "otto"], "Verein")
    for account in (max_, otto, erika, max_, otto, erika):
        account.fetch()
    Adw.init()
    app_module.load_css()
    app_module.DEFAULTS["erklaert"] = True
    app = Adw.Application(application_id="de.example.LiChatNotiz")
    app.register()
    window = app_module.Window(app, account=erika, folder=erika.folder)
    window.present()
    settle(0.5)
    asked, real = [], erika.server.call

    def call(method, path, *args, **more):
        if method == "POST":
            asked.append(path)
        return real(method, path, *args, **more)
    erika.server.call = call

    # „Neue Nachricht“: there it stands
    window.start_composing()
    settle(0.2)
    assert window.to_notes.get_visible()
    shot(window, "neue-nachricht")
    began = time.monotonic()
    window.to_notes.emit("clicked")
    until(lambda: window.current == NOTES and not window.composing, 5)
    assert time.monotonic() - began < 1 and not window.to_notes.get_visible()
    settle(0.3)
    assert any("Hier schreibst du dir selbst" in t for t in words(window.bubbles))
    assert not window.phone_button.get_visible() and not window.video_button.get_visible()
    shot(window, "leer")

    # written: there at once, no tick, nothing waits, nothing goes out
    asked.clear()
    window.input.set_text("Milch und Brot")
    began = time.monotonic()
    window.send()
    held = time.monotonic() - began
    until(lambda: "Milch und Brot" in " ".join(words(window.bubbles)), 5)
    print(f"Klick {held * 1000:.0f} ms, zu sehen nach {(time.monotonic() - began) * 1000:.0f} ms")
    assert held < 0.1
    window.worker.jobs.join()
    window.input.set_text("https://example.org")
    window.send()
    window.worker.jobs.join()
    settle(0.5)
    assert window.input.get_text() == "" and not window.notice.get_visible(), window.notice.get_label()
    note = erika.chats[NOTES]["messages"][0]
    line = window.tick_line(NOTES, note)
    assert len(every(line, Gtk.DrawingArea)) == 0 and not line.get_tooltip_text()
    assert not asked, asked
    preview = [words(row) for row in every(window.list, Gtk.ListBoxRow) if row.cid == NOTES][0]
    assert "https://example.org" in preview and not any(t.startswith("Du:") for t in preview), preview

    # its menus
    window.message_menu(NOTES, note, window.bubbles)
    shown = [b.get_label() for b in every(window.open_menu, Gtk.Button) if b.get_label()]
    assert not {"Anheften", "Info", "Nachricht zurückziehen"} & set(shown) and {"Bearbeiten", "Löschen", "Weiterleiten …", "Markieren"} <= set(shown), shown
    window.open_menu.popdown()
    window.attachment_menu(window.plus if hasattr(window, "plus") else window.input_line)
    plus = words(window.plus_menu)
    assert not {"Umfrage", "Morsen mit Licht", "Per Bluetooth", "Per Ton", "Nur für dieses Gespräch", "Für alle in der Nähe, unverschlüsselt"} & set(plus) and {"Fotos", "Dateien", "Audio"} <= set(plus), plus
    window.plus_menu.popdown()
    assert not window.sending.lookup_action("spaeter").get_enabled()
    window.react(NOTES, note["mid"], "👍")
    window.worker.jobs.join()
    window.start_edit(note)
    window.input.set_text("Milch, Brot, Eier")
    window.send()
    window.worker.jobs.join()
    settle(0.3)
    assert erika.chats[NOTES]["messages"][0]["text"] == "Milch, Brot, Eier" and not window.notice.get_visible(), window.notice.get_label()
    shot(window, "geschrieben")
    window.open_info()
    settle(0.3)
    box = window.info.get_popover().get_child()
    assert any("Nur du siehst" in t for t in words(box)) and "Sicherheitscode" not in words(box) and "Gespräch verlassen" not in words(box)
    if SHOTS is not None:
        window.info.get_popover().set_child(None)
        stand = Adw.Window(content=box, default_width=340, default_height=420)
        stand.add_css_class("lichat")
        stand.present()
        shot(stand, "infos")
        stand.destroy()
    window.info.popdown()
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    Gtk.Settings.get_default().set_property("gtk-xft-dpi", 2 * 96 * 1024)
    shot(window, "dunkel-gross")
    window.start_composing()
    shot(window, "neue-nachricht-dunkel-gross")
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.DEFAULT)
    Gtk.Settings.get_default().set_property("gtk-xft-dpi", 96 * 1024)
    print("schreiben, Menüs, Infos")

    # e882e01f: pinned it keeps its pencil, a group of that name its letters; what opens something has its arrow and its name
    erika.pin(NOTES, True)
    erika.pin(fake, True)
    window.fill_list()
    settle(0.3)
    cells = sorted((b for b in every(window.pins, Gtk.Button) if b.has_css_class("lichat-pin")), key=lambda b: len(words(b)))          # pinned in the same second: either order
    assert [words(b) for b in cells] == [["Notiz an mich"], ["NA", "Notiz an mich"]], [words(b) for b in cells]
    assert [[i.get_icon_name() for i in every(b, Gtk.Image)] for b in cells] == [["document-edit-symbolic"], []]
    shot(window, "angeheftet")
    other = erika.start(["max"])
    for cid, wanted in ((NOTES, {"Fotos, Links und Dokumente …", "Zu Datum springen …"}),
                        (other, {"Fotos, Links und Dokumente …", "Zu Datum springen …", "Kontakt teilen …"}),
                        (club, {"Fotos, Links und Dokumente …", "Zu Datum springen …", "Personen hinzufügen …", "Einladungslink …"})):
        window.open_chat(cid)
        window.open_info()
        settle(0.3)
        box = window.info.get_popover().get_child()
        arrows = [b for b in every(box, Gtk.Button) if "go-next-symbolic" in [i.get_icon_name() for i in every(b, Gtk.Image)]]
        assert wanted <= {words(b)[0] for b in arrows} and all(b.get_focusable() for b in arrows), [words(b) for b in arrows]
        opening = [b for b in every(box, Gtk.Button) if (words(b) or [""])[0].endswith("…")]
        assert opening == arrows, [words(b) for b in opening if b not in arrows]
        window.info.popdown()
    erika.pin(NOTES, False)
    erika.pin(fake, False)
    window.fill_list()

    # „Ich“ in the list of a group; my own name under „An:“
    window.open_chat(club)
    window.open_info()
    settle(0.3)
    me = [b for b in every(window.info.get_popover().get_child(), Gtk.Button) if b.has_css_class("lichat-person") and words(b)[-1] == "Ich"]
    me[0].emit("clicked")
    until(lambda: window.current == NOTES, 5)
    window.start_composing()
    window.to_entry.set_text("Erika")
    window.input.set_text("an mich")
    window.send()
    until(lambda: window.current == NOTES, 5)
    window.worker.jobs.join()
    assert erika.chats[NOTES]["messages"][-1]["text"] == "an mich"

    # forwarded: on top, and not to be mixed up with a group of that name
    window.open_chat(club)
    message = erika.send(club, "für später")
    window.ask_forward(club, erika.chats[club]["messages"][-1])
    dialog, targets = window.forward_dialog
    assert targets[0] == NOTES and targets.count(NOTES) == 1 and fake in targets
    rows = [b for b in every(dialog.get_extra_child(), Gtk.Button)]
    assert [bool(every(b, Gtk.Image)) for b in rows] == [True] + [False] * (len(rows) - 1)
    rows[0].emit("clicked")
    settle(0.3)
    assert not any(m.get("text") == "für später" for m in erika.chats[NOTES]["messages"]), "ein Klick wählt nur aus"
    dialog.emit("response", "senden")
    dialog.force_close()
    until(lambda: erika.chats[NOTES]["messages"][-1]["text"] == "für später", 5)
    pictures = {row.cid: bool([i for i in every(row, Gtk.Image) if i.get_icon_name() == "document-edit-symbolic"]) for row in every(window.list, Gtk.ListBoxRow)}
    assert pictures[NOTES] and not pictures[fake], pictures
    print("Ich, An:, Weiterleiten", message is None)

    # deleted, brought back
    window.open_chat(NOTES)
    erika.delete_chat(NOTES)
    window.after_list_change(NOTES)
    settle(0.2)
    assert window.current is None and NOTES not in [row.cid for row in every(window.list, Gtk.ListBoxRow)]
    window.open_notes()
    until(lambda: window.current == NOTES, 5)
    settle(0.2)
    assert any("Hier schreibst du dir selbst" in t for t in words(window.bubbles))
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
