"""What I send is kept before it waits for its turn (ablage.py, 2801e61c).

    cd linux && python3 -m unittest discover -s tests
"""

import os
import shutil
import subprocess
import sys
import threading
import time
from unittest import mock

import test_postfach_voll
from test_account import Base
from test_antwort import photo
from lichat import account as account_module, umfrage
from lichat.account import Account, LiChatError


class Beside:
    """Something hangs in a request while the rest goes on. For a Base."""

    def setUp(self):
        super().setUp()
        self._held, self._beside = [], []

    def tearDown(self):
        """What still hangs goes on and ends while its server and its folder are there; cleanups come only after them."""
        for go in self._held:
            go.set()
        for thread in self._beside:
            thread.join(20)
        try:
            self.assertFalse([t for t in self._beside if t.is_alive()], "läuft noch")
        finally:
            super().tearDown()

    def hold(self, account, method, path):
        """The next such request hangs until the returned event is set; the first event says it began."""
        began, go, real = threading.Event(), threading.Event(), account.server.call

        def call(m, p, *args, **more):
            if (m, p) == (method, path) and not began.is_set():
                began.set()
                go.wait(20)
            return real(m, p, *args, **more)
        patch = mock.patch.object(account.server, "call", call)
        patch.start()
        self.addCleanup(patch.stop)
        self._held.append(go)
        return began, go

    def beside(self, job):
        thread = threading.Thread(target=job, daemon=True)
        thread.start()
        self._beside.append(thread)
        return thread

    def copy(self, account):
        """The computer went off right now: what is on the disk, opened anew."""
        folder = self.root / f"kopie{time.time_ns()}"
        shutil.copytree(account.folder, folder)
        return Account(folder)


class Laid(Beside, Base):
    def setUp(self):
        super().setUp()
        self.erika, self.bernd = self.person("erika"), self.person("bernd")
        self.cid = self.erika.start(["bernd"])
        for account in (self.bernd, self.erika, self.bernd):
            account.fetch()

    def texts(self, account, cid=None):
        return [m["text"] for m in account.chats[cid or self.cid]["messages"] if m.get("mid")]

    def files(self, account):
        folder = account.folder / "ausgang"
        return sorted(p.name for p in folder.iterdir()) if folder.exists() else []

    def ended_while(self, method, path):
        """The first hangs in that request, two more are written, LiChat ends → the reopened account."""
        self.erika._pause.away()
        began, go = self.hold(self.erika, method, path)
        first = self.erika.send(self.cid, "eins", defer=True)
        self.beside(lambda: self.erika.send_queued(self.cid, first))
        self.assertTrue(began.wait(10))
        started = time.monotonic()
        for text in ("zwei", "drei"):
            self.erika.send(self.cid, text, defer=True)
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual(self.texts(self.erika), ["eins", "zwei", "drei"])
        return self.copy(self.erika)

    def test_ended_while_the_first_is_under_way(self):
        for request in (("GET", "/v1/messages"), ("POST", "/v1/messages")):          # under the profile's lock, and without it
            with self.subTest(request):
                if request[0] == "POST":
                    self.tearDown()          # the first round ends before its folder goes
                    self.setUp()
                again = self.ended_while(*request)
                self.assertEqual([(m["text"], m["status"]) for m in again.chats[self.cid]["messages"]], [("eins", "fehler"), ("zwei", "fehler"), ("drei", "fehler")])
                self.assertEqual(self.files(again), [])
                again.resend_failed()
                self.bernd.fetch()
                self.assertEqual(self.texts(self.bernd), ["eins", "zwei", "drei"])
                again.resend_failed()
                self.bernd.fetch()
                self.assertEqual(self.texts(self.bernd), ["eins", "zwei", "drei"])

    def test_one_after_the_other(self):
        laid = [self.erika.send(self.cid, str(i), defer=True) for i in range(12)]
        self.assertEqual(len(self.files(self.erika)), 12)
        for message in laid:
            self.assertIsNotNone(self.erika.send_queued(self.cid, message))
        self.bernd.fetch()
        self.assertEqual(self.texts(self.bernd), [str(i) for i in range(12)])
        self.assertEqual({m["status"] for m in self.erika.chats[self.cid]["messages"]}, {"gesendet"})
        self.assertEqual(self.files(self.erika), [])

    def test_the_same_on_both_ways(self):
        """What is built from the kept message is what send says at once."""
        poll = umfrage.made("Wann?", ["Heute", "Morgen"], False)
        self.erika.set_protected(self.cid, True)
        self.bernd.send(self.cid, "Frage")
        self.erika.fetch()
        asked = self.erika.chats[self.cid]["messages"][-1]["mid"]
        said, real = [], Account._encrypted
        ways = ({}, {"silent": True}, {"effect": "konfetti"}, {"reply_to": asked}, {"forwarded": True}, {"poll": poll}, {"quote": {"from": "erna", "text": "x", "gruppe": "Verein"}})
        with mock.patch.object(Account, "_encrypted", lambda a, cid, what: (said.append(dict(what)), real(a, cid, what))[1]):
            for more in ways:
                self.erika.send(self.cid, "Hallo", **more)
                self.erika.send_queued(self.cid, self.erika.send(self.cid, "Hallo", defer=True, **more))
        said = [{k: v for k, v in s.items() if k not in ("mid", "at")} for s in said if s["t"] == "text"]
        self.assertEqual(len(said), 2 * len(ways))
        for i, more in enumerate(ways):
            self.assertEqual(said[2 * i], said[2 * i + 1], more)

    def test_called_back_or_deleted_while_it_waits(self):
        back, gone, stays = (self.erika.send(self.cid, t, defer=True) for t in ("zurück", "weg", "bleibt"))
        self.erika.unsend(self.cid, back["mid"])
        self.erika.delete_message(self.cid, gone["mid"])
        self.assertIsNone(self.erika.send_queued(self.cid, back))
        self.assertIsNone(self.erika.send_queued(self.cid, gone))
        self.assertIsNotNone(self.erika.send_queued(self.cid, stays))
        self.bernd.fetch()
        self.assertEqual([t for t in self.texts(self.bernd) if t], ["bleibt"])

    def test_never_twice(self):
        """Another process opens the profile: „Nicht gesendet“ there, and what failed goes out again before the turn comes."""
        laid = [self.erika.send(self.cid, t, defer=True) for t in ("a", "b")]
        Account(self.erika.folder)
        self.assertEqual(self.erika.resend_failed(), 2)
        sent, real = [], self.erika.server.call
        with mock.patch.object(self.erika.server, "call", lambda m, p, *a, **k: (sent.append((m, p)), real(m, p, *a, **k))[1]):
            self.assertEqual([self.erika.send_queued(self.cid, m) for m in laid], [None, None])
        self.assertNotIn(("POST", "/v1/messages"), sent)
        self.bernd.fetch()
        self.assertEqual(self.texts(self.bernd), ["a", "b"])

    def test_another_process_opened_it_and_nothing_else(self):
        message = self.erika.send(self.cid, "trotzdem", defer=True)
        Account(self.erika.folder)
        self.assertIsNotNone(self.erika.send_queued(self.cid, message))
        self.bernd.fetch()
        self.assertEqual(self.texts(self.bernd), ["trotzdem"])

    def test_one_fails_the_others_go_on(self):
        laid, real = [self.erika.send(self.cid, t, defer=True) for t in ("a", "b")], self.erika.server.call

        def broken(m, p, *args, **more):
            if (m, p) == ("POST", "/v1/messages"):
                raise LiChatError("Server nicht erreichbar")
            return real(m, p, *args, **more)
        with mock.patch.object(self.erika.server, "call", broken), self.assertRaises(LiChatError):
            self.erika.send_queued(self.cid, laid[0])
        self.erika.send_queued(self.cid, laid[1])
        self.assertEqual([m["status"] for m in self.erika.chats[self.cid]["messages"]], ["fehler", "gesendet"])

    def test_the_draft_goes_with_it(self):
        self.erika.set_draft(self.cid, "Hallo")
        self.erika.set_draft_quote(self.cid, {"from": "erna", "text": "x", "gruppe": "Verein"})
        message = self.erika.send(self.cid, "Hallo", begun="Hallo", quote=self.erika.draft_quote(self.cid), defer=True)
        self.assertEqual(self.erika.draft(self.cid), "")
        again = self.copy(self.erika)
        self.assertEqual((again.draft(self.cid), again.draft_quote(self.cid)), ("", None))
        self.erika.set_draft(self.cid, "das Nächste")
        self.erika.send_queued(self.cid, message)
        self.assertEqual(self.erika.draft(self.cid), "das Nächste")

    def test_planned_poll_and_photo(self):
        began, go = self.hold(self.erika, "GET", "/v1/messages")
        self.erika._pause.away()
        fetching = self.beside(self.erika.fetch)
        self.assertTrue(began.wait(10))
        started = time.monotonic()
        planned = self.erika.send(self.cid, "später", later=int(time.time()) + 3600, defer=True)
        poll = self.erika.send_poll(self.cid, umfrage.made("Wann?", ["Heute", "Morgen"], False), defer=True)
        picture = self.erika.send_attachment(self.cid, photo(), "a.jpg", "image/jpeg", "bild", caption="Bild", defer=True)
        self.assertLess(time.monotonic() - started, 3)
        self.assertTrue(fetching.is_alive())
        again = self.copy(self.erika)
        self.assertEqual([m["status"] for m in again.chats[self.cid]["messages"]], ["geplant", "fehler", "fehler"])
        again.resend_failed()
        self.bernd.fetch()
        self.assertEqual([m["text"] for m in self.bernd.chats[self.cid]["messages"]][1:], ["Bild"])
        self.assertTrue(self.bernd.open_attachment(self.bernd.chats[self.cid]["messages"][-1]["anhang"]))
        go.set()
        fetching.join(10)
        self.assertIsNone(self.erika.send_queued(self.cid, planned))
        self.assertEqual(self.erika.find_message(self.cid, planned["mid"])["status"], "geplant")
        self.assertIsNotNone(self.erika.send_queued(self.cid, poll))
        self.assertIsNotNone(self.erika.send_queued(self.cid, picture))

    def test_nothing_readable_and_nothing_in_the_way(self):
        self.erika.send(self.cid, "Geheimes Wort", defer=True)
        folder = self.erika.folder / "ausgang"
        path = next(folder.iterdir())
        self.assertNotIn(b"Geheimes", path.read_bytes())
        self.assertEqual((path.stat().st_mode & 0o777, folder.stat().st_mode & 0o777), (0o600, 0o700))
        (folder / "00000000000000000001-kaputt").write_bytes(b"nichts")
        again = self.copy(self.erika)
        self.assertEqual((self.texts(again), self.files(again)), (["Geheimes Wort"], []))

    def test_no_room_on_the_disk(self):
        with mock.patch.object(account_module, "write_down", side_effect=OSError(28, "voll")), self.assertRaises(OSError):
            self.erika.send(self.cid, "passt nicht", defer=True)
        self.assertEqual(self.texts(self.erika), [])

    def test_photo_file_and_answer_while_the_first_hangs(self):
        """Ended then: all of it is there, and arrives once."""
        began, go = self.hold(self.erika, "POST", "/v1/messages")
        first = self.erika.send(self.cid, "eins", defer=True)
        self.beside(lambda: self.erika.send_queued(self.cid, first))
        self.assertTrue(began.wait(10))
        self.erika.send(self.cid, "Antwort", reply_to=first["mid"], defer=True)
        self.erika.send_attachment(self.cid, photo(), "a.jpg", "image/jpeg", "bild", caption="Bild", reply_to=first["mid"], defer=True)
        self.erika.send_attachment(self.cid, b"Brot, Milch", "Liste.txt", "text/plain", "datei", caption="Datei", defer=True)
        again = self.copy(self.erika)
        self.assertEqual(self.texts(again), ["eins", "Antwort", "Bild", "Datei"])
        again.resend_failed()
        again.resend_failed()
        self.bernd.fetch()
        theirs = self.bernd.chats[self.cid]["messages"]
        self.assertEqual([m["text"] for m in theirs], ["eins", "Antwort", "Bild", "Datei"])
        self.assertEqual([bool(m.get("antwort")) for m in theirs], [False, True, True, False])
        self.assertEqual(self.bernd.open_attachment(theirs[3]["anhang"]), b"Brot, Milch")

    def test_edited_while_it_waits(self):
        """Kept with the new words, and these arrive – also when LiChat ends in between."""
        one, two = (self.erika.send(self.cid, t, defer=True) for t in ("eins", "zwo"))
        self.erika.edit(self.cid, two["mid"], "zwei")
        again = self.copy(self.erika)
        self.assertEqual(self.texts(again), ["eins", "zwei"])
        for message in (one, two):
            self.erika.send_queued(self.cid, message)
        self.bernd.fetch()
        self.assertEqual(self.texts(self.bernd), ["eins", "zwei"])

    def test_two_processes_send_the_same(self):
        """Another process sends it again while its turn comes here: it may go out twice, and stands there once."""
        message = self.erika.send(self.cid, "einmal", defer=True)
        other = subprocess.Popen([sys.executable, "-W", "ignore", "-c", SECOND, str(self.erika.folder)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                 env={**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)})
        self.addCleanup(other.communicate)
        self.addCleanup(other.kill)
        self.assertEqual(other.stdout.readline(), "gleich\n")          # encrypted there, just before the server
        posted, real = [], self.erika.server.call
        with mock.patch.object(self.erika.server, "call", lambda m, p, *a, **k: (posted.append((m, p)), real(m, p, *a, **k))[1]):
            self.erika.send_queued(self.cid, message)
        self.assertIn(("POST", "/v1/messages"), posted, "sonst prüft das hier nichts")
        other.stdin.write("los\n")
        other.stdin.flush()
        self.assertEqual(other.stdout.readline(), "gesendet 1\n")
        self.assertEqual(other.wait(20), 0)
        news = self.bernd.fetch()
        self.assertEqual([n["text"] for n in news if "text" in n], ["einmal"])
        self.assertEqual(self.texts(self.bernd), ["einmal"])
        self.erika.send(self.cid, "danach")
        self.bernd.fetch()
        self.assertEqual(self.texts(self.bernd), ["einmal", "danach"], "und es geht weiter")
        self.assertEqual([m["status"] for m in Account(self.erika.folder).chats[self.cid]["messages"]], ["gesendet", "gesendet"])


SECOND = """
import sys
from lichat.account import Account
account = Account(sys.argv[1])
real = account.server.call
def call(method, path, *args, **more):
    if (method, path) == ("POST", "/v1/messages"):
        print("gleich", flush=True)
        sys.stdin.readline()
    return real(method, path, *args, **more)
account.server.call = call
print("gesendet", account.resend_failed(), flush=True)
"""


def laid_first(real):
    def send(self, cid, *args, **more):
        if more.get("later") or more.get("defer"):
            return real(self, cid, *args, **more)
        return self.send_queued(cid, real(self, cid, *args, **more, defer=True))
    return send


class LaidFirst:
    """Every message goes the window's way: laid down, then its turn."""

    def setUp(self):
        patch = mock.patch.object(Account, "send", laid_first(Account.send))
        patch.start()
        self.addCleanup(patch.stop)
        super().setUp()


for case in (test_postfach_voll.Full, test_postfach_voll.TooMuch):          # no room in a mailbox: the same as before
    globals()[f"{case.__name__}Laid"] = type(f"{case.__name__}Laid", (LaidFirst, case), {"__module__": __name__})
del case
