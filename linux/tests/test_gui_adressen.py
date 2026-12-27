"""Whole names on Ubuntu (8cfc426b): under the person's name in the info, for a group's members, in „Mein Kontakt“, in a contact card.
Invented people, a server in this process. Started like test_gui_lang.py; [--shots <folder>]"""
import os
import sys
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_gui_teilen import picture, walk  # noqa: E402


def texts(root):
    return [w.get_label() for w in walk(root) if isinstance(w, Gtk.Label)]


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"), address="example.org")
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def person(name, first):
        return Account.register(Path(SCRATCH) / name, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), name, first=first, last="Mustermann")
    erika, max_, moritz = person("erika.mustermann", "Erika"), person("max.mustermann", "Max"), person("moritz.mustermann", "Moritz")
    for account, first in ((erika, "Erika"), (max_, "Max"), (moritz, "Moritz")):
        account.set_name(first, "Mustermann")
    pair, group = erika.start(["max.mustermann"]), erika.start(["max.mustermann", "moritz.mustermann"], "Kegeln")
    max_.fetch(), max_.send(pair, "Hallo Erika!")
    max_.send(pair, moritz.contact_link())
    max_.send(pair, moritz.contact_link().replace("adresse=example.org", "adresse=example.net"))
    for _ in range(3):
        for account in (erika, max_, moritz):
            account.fetch()
            account._addresses_taken = 0
    assert not erika.device.without_address(bytes.fromhex(pair)) and not erika.device.without_address(bytes.fromhex(group))
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatAdressen")
    app.register()
    win = app_module.Window(app, account=erika, folder=erika.folder)
    win.present()
    settle(1)
    if win.get_visible_dialog():          # the first start's question about the background
        win.get_visible_dialog().force_close()
        settle(0.5)

    def info(cid):
        win.current = cid
        win.show_conversation()
        settle(0.6)
        win.fill_info(win.info)
        win.info.popup()
        settle(0.8)
        return win.info.get_popover()
    shown = info(pair)
    assert "max.mustermann@example.org" in texts(shown), texts(shown)
    picture(win, "info-person.png")
    if app_module_shots():
        shoot(shown, "info-person-blatt.png")
    win.info.popdown()
    cards = [t for t in texts(win.bubbles) if t.startswith("Kontakt")]
    assert cards == ["Kontakt · moritz.mustermann@example.org", "Kontakt"], cards       # the second is somebody else's Moritz: his whole name on top
    assert "moritz.mustermann@example.net" in texts(win.bubbles)
    shown = info(group)
    tips = [w.get_tooltip_text() for w in walk(shown) if isinstance(w, Gtk.Label) and w.get_tooltip_text()]
    assert tips == ["erika.mustermann@example.org", "max.mustermann@example.org", "moritz.mustermann@example.org"], tips
    win.info.popdown()
    settle(0.3)
    win.show_contact()
    settle(1)
    dialog, link, _pin = win.code_dialog
    assert dialog.get_body().startswith("erika.mustermann@example.org – ") and link.get_label().endswith("&adresse=example.org")
    picture(win, "mein-kontakt.png")
    dialog.force_close()
    win.edit_name()
    settle(0.6)
    assert "„erika.mustermann@example.org“" in win.name_dialog.get_body()
    picture(win, "dein-name.png")
    print("ALLES OK", flush=True)


def app_module_shots():
    from test_gui_teilen import SHOTS
    return SHOTS


def shoot(widget, name):
    snap = Gtk.Snapshot()
    child = widget.get_child()
    Gtk.WidgetPaintable(widget=child).snapshot(snap, child.get_width(), child.get_height())
    node = snap.to_node()
    if node:
        widget.get_native().get_renderer().render_texture(node, None).save_to_png(str(app_module_shots() / name))


if __name__ == "__main__":
    main()
    os._exit(0)
