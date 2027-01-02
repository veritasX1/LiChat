"""A conversation with somebody on another server on Ubuntu (8cfc426b, step 4): whole name in the info, „Wartet“ while their server is
off, the „+“ menu offers everything. Invented people, two servers in this process.
Started like test_gui_lang.py; [--shots <folder>]"""
import os
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_gui_teilen import picture, walk  # noqa: E402


def main():
    headless_only()
    apps, https = {}, {}
    for address in ("example.org", "example.net"):
        https[address] = make_server("127.0.0.1", 0, lambda e, s, a=address: apps[a](e, s), handler_class=Quiet, server_class=Threading)
        threading.Thread(target=https[address].serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    places = " ".join(f"{a}=http://127.0.0.1:{h.server_port}" for a, h in https.items())
    for address in https:
        apps[address] = create_app(str(Path(SCRATCH) / address), address=address, federation={"LICHAT_VERBUND": "alle", "LICHAT_VERBUND_TESTZIELE": places})

    def person(address, name, first):
        account = Account.register(Path(SCRATCH) / name, f"http://127.0.0.1:{https[address].server_port}", apps[address].store.create_invite(), name)
        account.set_name(first, "Mustermann")
        account.fetch()
        return account
    erika, max_ = person("example.org", "erika.mustermann", "Erika"), person("example.net", "max.mustermann", "Max")
    cid = erika.chat_with(erika.add_contact_link(max_.contact_link(), seen=True)[0])
    for _ in range(3):
        max_.fetch(), erika.fetch()
    max_.send(cid, "Hallo Erika! Ich schreibe dir von example.net."), erika.fetch()
    erika.send(cid, "Hallo Max, das klappt ja."), max_.fetch(), erika.fetch()
    https["example.net"].shutdown(), https["example.net"].server_close()
    erika.send(cid, "Bist du noch da?")
    paula = person("example.org", "paula.beispiel", "Paula")
    other = erika.chat_with(erika.add_contact_link(paula.contact_link(), seen=True)[0])
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatFern")
    app.register()
    win = app_module.Window(app, account=erika, folder=erika.folder)
    win.present()
    settle(1)
    if win.get_visible_dialog():          # the first start's question about the background
        win.get_visible_dialog().force_close()
        settle(0.5)
    win.open_chat(cid)
    settle(0.8)
    tips = [w.get_tooltip_text() for w in walk(win.bubbles) if (w.get_tooltip_text() or "").startswith(("Wartet", "Zugestellt"))]
    assert [t.split(" ")[0] for t in tips] == ["Zugestellt", "Wartet"], tips
    assert any((w.get_label() or "").startswith("Wartet · ") for w in walk(win.bubbles) if isinstance(w, Gtk.Label))
    picture(win, "gespraech.png")
    menu = win.attachment_menu(win.attach_button)
    settle(0.8)
    entries = [(w.get_label(), b.get_sensitive()) for b in walk(menu) if isinstance(b, Gtk.Button) for w in list(walk(b))[-2:] if isinstance(w, Gtk.Label)]
    words = [w for w, _ in entries]
    assert all(dict(entries).get(w) for w in ("Fotos", "Sticker", "Audio", "Dateien")), entries
    menu.popdown()
    settle(0.3)
    win.fill_info(win.info)
    win.info.popup()
    settle(0.8)
    shown = [w.get_label() for w in walk(win.info.get_popover()) if isinstance(w, Gtk.Label)]
    assert "max.mustermann@example.net" in shown, shown
    win.info.popdown()
    picture(win, "hinweis.png")
    # 3fb44499: a hint stays where it happened
    win.open_chat_with(lambda: erika.add_contact_link(max_.contact_link().replace("zustell=", "alt="), seen=True)[0])
    settle(1)
    assert "Mein Kontakt" in win.notice.get_label() and win.notice.get_visible(), win.notice.get_label()
    win.open_chat(other)
    settle(0.5)
    assert not win.notice.get_visible(), win.notice.get_label()
    assert [app_module.initials(n) for n in ("max@b.example", "max.mustermann@b.example", "Erika Mustermann", "")] == ["M", "MM", "EM", "?"]
    print("OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
