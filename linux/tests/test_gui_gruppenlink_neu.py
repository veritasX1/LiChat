"""A link into a group, but no LiChat account yet (3f42b407): the start page says which group and what is missing, the link is kept, and once signed in the
group is offered. Invented people, a server in this process. [--shots <folder>]"""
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
from lichat.gruppenlink_view import AFTERWARDS, KEEP_S, NO_INVITATION, UNKNOWN  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_gui_teilen import button, picture, walk  # noqa: E402

SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    max_, lena = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("max", "lena"))
    cid = max_.start(["lena"], "Grillabend")
    lena.fetch(), max_.fetch()
    link = max_.make_group_link(cid)

    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatGruppenlinkNeu")
    app.register(None)
    folder = Path(SCRATCH) / "erika"
    kept = folder / "wartender-link.txt"
    fresh = lambda: app_module.Window(app, folder=folder, separate=True)          # noqa: E731
    texts = lambda root: [w.get_label() for w in walk(root) if isinstance(w, Gtk.Label) and w.get_mapped() and w.get_label()]          # noqa: E731

    def shot(name):
        if SHOTS:
            picture(win, SHOTS / name)
    win = fresh()
    win.present()
    settle(0.6)
    assert not kept.exists() and "Link verwerfen" not in texts(win)

    # half a link: said, not kept
    win.link_from_outside("lichat://gruppe?d=abc")
    settle(0.4)
    assert UNKNOWN in texts(win) and not kept.exists()

    # the link out of the web page
    win.link_from_outside(link["uri"])
    settle(0.5)
    assert "Einladung in die Gruppe „Grillabend“" in texts(win) and UNKNOWN not in texts(win), texts(win)
    assert kept.stat().st_mode & 0o777 == 0o600 and not (folder / "account.json").exists()
    shot("glink-neu-1-start.png")
    button(win, "Link verwerfen").emit("clicked")
    settle(0.4)
    assert not kept.exists() and "Einladung in die Gruppe „Grillabend“" not in texts(win)

    # the same link where the invitation belongs
    win.show_invitation()
    settle(0.4)
    win.f_invite.set_text(link["link"])
    settle(0.4)
    assert win.f_invite.get_text() == "" and win.invite_note.get_mapped() and win.invite_note.get_label().startswith(NO_INVITATION["gruppe"]) and kept.exists()
    shot("glink-neu-2-einladung.png")

    # a contact: the same, and the last link is the one that waits
    win.link_from_outside(lena.contact_link())
    settle(0.4)
    assert "Kontakt „lena“" in texts(win) and AFTERWARDS["kontakt"] in " ".join(texts(win)) and "Einladung in die Gruppe „Grillabend“" not in texts(win), texts(win)
    shot("glink-neu-2b-kontakt.png")
    win.link_from_outside("lichat://kontakt?name=ein%20Satz%20mit%20Leerzeichen")
    settle(0.4)
    assert UNKNOWN in texts(win) and "Kontakt „lena“" in texts(win)
    win.link_from_outside(link["uri"])

    # LiChat was closed meanwhile; after a month it is forgotten
    win.destroy()
    win = fresh()
    win.present()
    settle(0.6)
    assert "Einladung in die Gruppe „Grillabend“" in texts(win)
    old = time.time() - KEEP_S - 60
    os.utime(kept, (old, old))
    win.show_setup()
    settle(0.4)
    assert "Link verwerfen" not in texts(win) and not kept.exists()
    win.link_from_outside(link["uri"])

    # signed in: first what is explained, then the group; nobody was asked before „Um Beitritt bitten“
    win.f_server.set_text(url)
    win.f_invite.set_text(server.store.create_invite())
    win.f_first.set_text("Erika")
    win.f_name.set_text("erika")
    win.sign_in()
    until(lambda: getattr(win, "explained", None) is not None)
    settle(1.2)
    assert win.get_visible_dialog() is win.explained and kept.exists(), (win.get_visible_dialog(), win.explained, kept.exists(), win.settings, texts(win))
    win.explained.emit("response", "aus")
    win.explained.force_close()
    until(lambda: getattr(win, "group_dialog", None) is not None and win.get_visible_dialog() is win.group_dialog)
    settle(0.5)
    shot("glink-neu-3-danach.png")
    max_.fetch()
    assert win.group_dialog.get_heading() == "In die Gruppe „Grillabend“?" and not kept.exists() and not max_.joins()
    win.group_dialog.emit("response", "ja")
    win.group_dialog.force_close()
    until(lambda: win.account.joining)
    until(lambda: (max_.fetch(), max_.joins())[1])
    max_.accept_join(max_.joins()[0]["id"])
    until(lambda: cid in win.account.chats)
    assert win.account.title(cid) == "Grillabend"

    # the contact, offered the same way; who invited me is not offered once more
    for name, wanted in (("lena", True), ("max", False)):
        win.keep_link(f"lichat://kontakt?server={url}&name={name}&weiter={'0' * 64}")
        win.account.invited_by = "max"
        offered = []
        win.offer_contact = offered.append
        win.link_later()
        settle(1)
        assert bool(offered) == wanted and not kept.exists(), (name, offered)
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
