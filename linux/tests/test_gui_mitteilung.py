"""The buttons under a notification (f133, f134): „Antworten“ and „Als gelesen markieren“. Invented people, a server in this process, only in an
invisible session."""
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until

from gi.repository import Adw, Gio, GLib  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

ANSWER, READ = ("Antworten", "app.antworten"), ("Als gelesen markieren", "app.gelesen")


class Note:
    """What a notification was given."""
    made = []

    def __init__(self, title):
        self.title, self.body, self.buttons, self.opens = title, "", [], None
        Note.made.append(self)

    new = classmethod(lambda cls, title: cls(title))

    def set_title(self, text):
        self.title = text

    def set_body(self, text):
        self.body = text

    def set_priority(self, _priority):
        pass

    def set_default_action_and_target(self, action, target):
        self.opens = (action, target.get_string())

    def add_button_with_target(self, label, action, target):
        self.buttons.append((label, action, target.get_string()))


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika = Account.register(Path(SCRATCH) / "a" / "erika", url, server.store.create_invite(), "erika")
    erika.set_name("Erika", "Mustermann")
    erika.set_read_receipts(True)            # she would see it – they count only where both have them on
    max_ = Account.register(Path(SCRATCH) / "max", url, server.store.create_invite(), "max")
    paul = Account.register(Path(SCRATCH) / "a" / "paul", url, server.store.create_invite(), "paul")
    cid, other = erika.start(["max"]), paul.start(["max"])
    erika.send(cid, "Hallo Max")
    paul.send(other, "Hallo")
    max_.fetch()
    for c in (cid, other):
        max_.mark_read(c)
    erika.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Mitteilung")
    app.register(None)
    app_module.DEFAULTS["erklaert"] = True            # no question of the first start over it
    win = app_module.Window(app, account=max_, folder=Path(SCRATCH) / "max")
    win.present()
    settle(0.8)
    win.open_chat(other)
    settle(0.3)
    sent, gone = [], []
    app.send_notification, app.withdraw_notification = lambda name, note: sent.append((name, note)), gone.append
    real, win.is_active = win.is_active, lambda: False

    class Gio_:                       # app.py's Gio, only the notification is ours
        Notification = Note

        def __getattr__(self, name):
            return getattr(Gio, name)
    app_module.Gio = Gio_()

    def tick():
        erika.fetch()
        return erika.tick(cid, erika.chats[cid]["messages"][-1])[0]

    # without the preview neither name nor text, with buttons either
    erika.send(cid, "Streng geheim")
    until(lambda: sent)
    note = sent[-1][1]
    assert note.buttons == [(*ANSWER, cid), (*READ, cid)] and note.opens == ("app.oeffnen", cid)
    assert (note.title, note.body) == ("LiChat", "Neue Nachricht"), (note.title, note.body)

    # „Als gelesen markieren“: read without the window, and nobody learns of it while receipts are off
    assert max_.unread(cid) == 1 and not max_.receipts_for(cid)
    gone.clear()
    win.read_from_note(cid)
    until(lambda: max_.unread(cid) == 0)
    settle(0.5)
    assert gone[0] == f"lichat-{cid}" and win.current == other
    assert tick() == "zugestellt", tick()
    max_.set_read_receipts(True)
    erika.send(cid, "Noch eins")
    until(lambda: max_.unread(cid) == 1)
    win.read_from_note(cid)
    until(lambda: tick() == "gelesen")

    # „Antworten“: the conversation, ready to type
    win.search.grab_focus()
    win.answer_from_note(cid)
    settle(0.4)
    focus = win.get_focus()
    assert win.current == cid and focus is not None and (focus is win.input or focus.is_ancestor(win.input)), focus

    # nobody to answer: only read; a request or something to decide first: no buttons at all; gone: nothing happens
    max_.chats[other]["removed"] = "raus"
    assert win.note_buttons(other) == [READ]
    max_.chats[other].pop("removed")
    max_.chats[other]["anfrage"] = True
    assert win.note_buttons(other) == []
    max_.chats[other].pop("anfrage")
    question, max_.question = max_.question, lambda c: {"art": "angehalten", "text": "?"}
    assert win.note_buttons(other) == []
    max_.question = question
    assert win.note_buttons("ff" * 16) == []
    win.read_from_note("ff" * 16)
    win.answer_from_note("ff" * 16)
    assert win.current == cid

    # 8db81f59: read on the phone before this computer heard of it – both come in with one fetch: neither banner nor tone; what comes after is told
    new = Account.link_open(url)
    scanned = threading.Thread(target=lambda: max_.confirm_link(max_.request_link(new.uri, poll=0.05), poll=0.05))
    scanned.start()
    new.agree(poll=0.05, wait=20)
    new.confirm_number()
    phone = Account.link_finish(Path(SCRATCH) / "telefon", new, "Telefon", poll=0.05, wait=20)
    scanned.join(10)
    phone.fetch(), erika.fetch()
    until(lambda: phone.fetch() or cid in phone.chats)
    max_.mark_read(cid)
    settle(0.5)
    held, tell, rung = [], win.tell, []
    win.tell, win.ring_for = held.extend, rung.append
    for text in ("eins", "zwei"):
        erika.send(cid, text)
    until(lambda: phone.fetch() or phone.chats[cid]["messages"][-1].get("text") == "zwei")
    phone.mark_read(cid)
    erika.send(cid, "drei")
    until(lambda: [n.get("text") for n in held if n.get("from") == "erika"] == ["eins", "zwei", "drei"] and max_.unread(cid) == 1)
    win.tell = tell
    sent.clear()
    win.tell(held)
    assert len(sent) == 1 and [n["text"] for n in rung] == ["drei"], (len(sent), rung)

    # the actions are there, by the names the buttons use
    program = app_module.App()
    assert all(program.lookup_action(name) for name in ("oeffnen", "antworten", "gelesen"))
    called = []
    program.window = type("W", (), {"account": True, "read_from_note": lambda self, c: called.append(c)})()
    program.lookup_action("gelesen").activate(GLib.Variant.new_string(cid))
    assert called == [cid]
    win.is_active = real
    print("ALLES OK")
    win.stop()


if __name__ == "__main__":
    main()
