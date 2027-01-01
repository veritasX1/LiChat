"""„Privat antworten“ (cc59e60b): the other one hears of it with the first message, not with the click. What it answers waits above the input. Invented
people, a server in this process, only in an invisible session. --shots FOLDER: pictures of it."""
import os
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until
from test_gui_person import SENTENCE, shot, words

from gi.repository import Adw  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import NO_WAY, Account, LiChatError  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    names = ("erika", "max", "otto", "paula", "rosa", "sven")
    erika, max_, otto, paula, rosa, sven = everybody = [Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in names]
    club = erika.start(list(names[1:]), "Verein")
    for account in everybody[1:] + everybody:
        account.fetch()
    alone = erika.start(["max"])
    erika.send(alone, "bis morgen")
    for account in (max_, otto, paula, rosa, sven):
        account.fetch()
        account.send(club, f"Frage von {account.username}")
    erika.fetch()
    said = {m["from"]: m for m in erika.chats[club]["messages"] if m.get("mid")}
    Adw.init()
    app_module.load_css()
    app_module.DEFAULTS["erklaert"] = True
    app = Adw.Application(application_id="de.example.LiChatPrivat")
    app.register()
    window = app_module.Window(app, account=erika, folder=erika.folder)
    window.present()
    window.open_chat(club)
    settle(0.5)
    asked, real = [], erika.server.call

    def call(method, path, *args, **more):
        asked.append((method, path))
        return real(method, path, *args, **more)
    erika.server.call = call

    def answers(name):
        window.open_chat(club)
        settle(0.2)
        window.private_reply(club, said[name])
        until(lambda: window.composing or window.current != club, 5)
        settle(0.2)
        return window.reply_line.get_visible() and window.reply_label.get_label()

    # nobody yet: an empty page with the quote; going back leaves nothing on either side
    window.worker.jobs.join()          # „gelesen“ for the group is out: that one is meant for them
    settle(0.5)
    print("beim Öffnen der Gruppe:", asked)
    asked.clear()
    before = len(erika.chats), len(otto.chats)
    line = answers("otto")
    assert window.composing and SENTENCE in words(window.bubbles) and line == "Privat an otto aus „Verein“: Frage von otto", line
    window.show_conversation()          # something came in elsewhere: drawn anew
    assert window.partner_quote and window.reply_line.get_visible()
    shot(window, "privat")
    window.open_chat(club)
    settle(0.3)
    assert not window.reply_line.get_visible() and not window.composing
    otto.fetch()
    assert (len(erika.chats), len(otto.chats)) == before, (len(erika.chats), len(otto.chats), before)
    window.worker.jobs.join()
    sent = [(m, p) for m, p in asked if "key-packages/" in p or (m, p) == ("POST", "/v1/messages")]
    assert not sent, sent
    print("abgebrochen: niemand erfährt davon")

    # taken off with ✕: then it begins without it
    answers("paula")
    window.end_reply()
    assert window.composing and not window.reply_line.get_visible()
    window.input.set_text("Ohne Zitat")
    window.send()
    until(lambda: not window.composing, 10)
    assert "antwort" not in erika.chats[window.current]["messages"][-1]

    # sent: the conversation and the quote in it
    answers("otto")
    window.input.set_text("Antwort nur für dich")
    window.send()
    until(lambda: not window.composing, 10)
    new = window.current
    settle(0.3)
    assert not window.reply_line.get_visible() and erika.draft_quote(new) is None and len(erika.chats) == before[0] + 2
    otto.fetch()
    got = otto.chats[new]["messages"][-1]
    assert (got["text"], got["antwort"]["text"], got["antwort"]["from"]) == ("Antwort nur für dich", "Frage von otto", "otto"), got
    print("gesendet: mit dem Zitat")

    # the conversation there is: the quote waits in it
    line = answers("max")
    assert window.current == alone and not window.composing and line == "Privat an max aus „Verein“: Frage von max", line
    window.input.set_text("auch hier")
    window.send()
    until(lambda: erika.chats[alone]["messages"][-1]["text"] == "auch hier", 10)
    settle(0.3)
    assert erika.chats[alone]["messages"][-1]["antwort"]["text"] == "Frage von max" and erika.draft_quote(alone) is None

    # it cannot be kept at all: the words and what they answer wait in there, and a quote that waits already is not lost
    send = erika.send

    def fail(*_args, **_more):
        raise LiChatError(NO_WAY)
    quote = {"from": "max", "text": "wartet schon", "gruppe": "Verein"}
    erika.set_draft_quote(alone, quote)
    erika.send = fail
    window.start_composing()
    window.to_entry.set_text("max")
    window.input.set_text("geht nicht hinaus")
    window.send()
    until(lambda: not window.composing, 10)
    erika.send = send
    assert window.current == alone and erika.draft(alone) == "geht nicht hinaus" and erika.draft_quote(alone) == quote, erika.draft_quote(alone)
    print("nicht gesendet: nichts geht verloren")

    # a file first: the quote goes with it
    answers("rosa")
    assert window.composing
    begun = []
    window.begin_with(begun.append)
    until(lambda: begun, 10)
    settle(0.3)
    assert erika.draft_quote(begun[0])["text"] == "Frage von rosa" and window.current == begun[0] and window.reply_line.get_visible()
    assert window.take_reply(begun[0])["quote"]["text"] == "Frage von rosa" and not window.reply_line.get_visible()
    print("mit einem Anhang zuerst: das Zitat geht mit")

    # blocked, and no conversation: asked first, and the quote is still there after it
    erika.block("sven", True)
    window.unblock_dialog = None
    window.open_chat(club)
    window.private_reply(club, said["sven"])
    until(lambda: window.unblock_dialog is not None, 5)
    settle(0.3)
    assert not window.composing
    window.unblock_dialog.emit("response", "ja")
    until(lambda: window.composing and window.typed_people() == ["sven"], 10)
    settle(0.2)
    assert window.partner_quote["text"] == "Frage von sven" and window.reply_line.get_visible() and "sven" not in erika.blocked
    print("blockiert: erst gefragt, das Zitat bleibt")
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
