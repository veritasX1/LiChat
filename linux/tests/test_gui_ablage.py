"""What is sent is on the disk while the one before it still hangs at the server (2801e61c) – the window's ways.
Invented people, a server in this process, only in an invisible session."""
import os
import shutil
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until
from test_gui_fotos import BLUE, picture

from gi.repository import Adw  # noqa: E402

from lichat import app as app_module, umfrage  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, max_ = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("erika", "max"))
    cid = erika.start(["max"])
    max_.fetch()
    Adw.init()
    app_module.load_css()
    app_module.DEFAULTS["erklaert"] = True
    app = Adw.Application(application_id="de.example.LiChatAblage")
    app.register()
    window = app_module.Window(app, account=erika, folder=erika.folder)
    window.present()
    window.open_chat(cid)
    settle(0.5)

    def said(account):
        return [m["text"] or m["anhang"]["art"] for m in account.chats[cid]["messages"] if m.get("mid")]

    # every sending hangs from here on
    go, began, real = threading.Event(), threading.Event(), erika.server.call

    def call(method, path, *args, **more):
        if (method, path) == ("POST", "/v1/messages"):
            began.set()
            go.wait(60)
        return real(method, path, *args, **more)
    erika.server.call = call

    def write(text, **more):
        window.input.set_text(text)
        started = time.monotonic()
        window.send(**more)
        took = time.monotonic() - started
        assert window.input.get_text() == "", text
        return took
    write("eins")
    until(began.is_set, 20)
    took = [write("zwei"), write("lautlos", silent=True)]
    window.reply_to = erika.chats[cid]["messages"][0]
    took.append(write("Antwort"))
    until(lambda: len(said(erika)) == 4, 5)
    photo = Path(SCRATCH) / "gut.jpg"
    photo.write_bytes(picture(BLUE))
    window.stage_paths([photo])
    until(lambda: len(window.staged) == 1, 20)
    window.send_staged("vom See")
    until(lambda: len(said(erika)) == 5, 10)
    window.keep_and_send(cid, lambda: erika.send_poll(cid, umfrage.made("Wann?", ["Heute", "Morgen"], False), defer=True), lambda *_: None)
    until(lambda: len(said(erika)) == 6, 5)
    assert not go.is_set() and window.busy_with_something()
    print("abgeschickt in ms:", [round(t * 1000) for t in took], flush=True)
    assert max(took) < 0.1, took

    # the computer goes off: all of it is there, in this order
    shutil.copytree(erika.folder, Path(SCRATCH) / "kopie")
    copy = Account(Path(SCRATCH) / "kopie")
    assert said(copy) == said(erika) and said(copy)[:5] == ["eins", "zwei", "lautlos", "Antwort", "vom See"], said(copy)
    assert copy.chats[cid]["messages"][3].get("antwort") and {m["status"] for m in copy.chats[cid]["messages"]} == {"fehler"}

    # the server answers again: everything goes, once
    go.set()
    until(lambda: {m["status"] for m in erika.chats[cid]["messages"]} == {"gesendet"} and not window.busy_with_something(), 30)
    max_.fetch()
    assert sorted(said(max_)) == sorted(said(erika)), (said(max_), said(erika))
    assert [t for t in said(max_) if t in ("eins", "zwei", "lautlos", "Antwort")] == ["eins", "zwei", "lautlos", "Antwort"]
    assert not list((erika.folder / "ausgang").iterdir())
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
