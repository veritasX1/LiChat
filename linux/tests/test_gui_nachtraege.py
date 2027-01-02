"""Called back, corrected, a reaction while the server does not answer: shown at once, and it says that the others do not have it yet (4332da11).
Invented people, a server in this process, only in an invisible session."""
import os
import shutil
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until

from gi.repository import Adw, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import NO_WAY, Account, LiChatError  # noqa: E402
from lichat.nachtraege import STILL_HERE  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

CALLED_BACK, CORRECTED = "Noch nicht bei allen zurückgezogen.", "Bearbeitet, noch nicht bei den anderen"


def words(widget):
    found = [widget.get_label() or ""] if isinstance(widget, (Gtk.Label, Gtk.Button)) else []
    child = widget.get_first_child()
    while child is not None:
        found += words(child)
        child = child.get_next_sibling()
    return found


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, max_ = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("erika", "max"))
    cid = erika.start(["max"])
    max_.fetch()
    mids = []
    for text in ("eins", "zwei", "drei"):
        erika.send(cid, text)
        mids.append(erika.chats[cid]["messages"][-1]["mid"])
    max_.fetch()
    Adw.init()
    app_module.load_css()
    app_module.DEFAULTS["erklaert"] = True
    app = Adw.Application(application_id="de.example.LiChatNachtraege")
    app.register()
    window = app_module.Window(app, account=erika, folder=erika.folder)
    window.present()
    window.open_chat(cid)
    settle(0.5)

    # a text hangs at the server, and everything after it waits
    hang, go, began, real = [True], threading.Event(), threading.Event(), erika.server.call

    def call(method, path, *args, **more):
        if hang[0] and (method, path) == ("POST", "/v1/messages"):
            began.set()
            go.wait(60)
            raise LiChatError(NO_WAY)
        return real(method, path, *args, **more)
    erika.server.call = call
    window.input.set_text("hängt")
    window.send()
    until(began.is_set, 20)

    started = time.monotonic()
    window.unsend(cid, mids[0])
    window.start_edit(erika.find_message(cid, mids[1]))
    window.input.set_text("NEU")
    window.send()
    window.react(cid, mids[2], "👍")
    took = time.monotonic() - started
    assert window.input.get_text() == "", "Das Feld ist nicht leer"
    until(lambda: {CALLED_BACK, CORRECTED} <= set(words(window.bubbles)), 5)
    there = words(window.bubbles)
    assert "Du hast eine Nachricht zurückgezogen." not in there and "eins" not in there, there
    print(f"gezeigt, während davor etwas hängt; der Klick selbst dauert {took / 3 * 1000:.0f} ms")
    assert took / 3 < 0.1, took

    copy = Path(SCRATCH) / "kopie"
    shutil.copytree(erika.folder, copy)
    again = Account(copy)
    assert [again.still_here(cid, m) for m in mids] == [{"zurueckrufen"}, {"bearbeiten"}, {"reaktion"}]
    print("steht da schon auf der Platte")

    go.set()
    until(lambda: window.notice.get_visible() and window.notice.get_label() == STILL_HERE, 20)
    print("sagt, dass es noch nicht bei den anderen ist")

    hang[0] = False
    assert erika.resend_failed() == 4
    window.resent()
    settle(0.3)
    there = words(window.bubbles)
    assert "Du hast eine Nachricht zurückgezogen." in there and "Bearbeitet" in there and not {CALLED_BACK, CORRECTED} & set(there), there
    assert not window.notice.get_visible(), window.notice.get_label()
    max_.fetch()
    one, two, three = (max_.find_message(cid, m) for m in mids)
    assert one["zurueckgerufen"] and two["text"] == "NEU" and three["reaktionen"] == {"erika": "👍"}, (one, two, three)
    print("alles angekommen, und das Fenster sagt es")
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
