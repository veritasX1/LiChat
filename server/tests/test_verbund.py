"""Two servers that talk to each other (lichat_server/verbund.py, 8cfc426b) – real ones, over HTTP on this computer."""

import base64
import contextlib
import hashlib
import http.client
import io
import json
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from socketserver import ThreadingMixIn
from unittest import mock
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lichat_server import app as app_module, verbund  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


class Threading(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    request_queue_size = 64


class Quiet(WSGIRequestHandler):
    def log_message(self, *_):
        pass


class Clock:
    now = 1_800_000_000.0

    def __call__(self):
        return self.now


def b64(data):
    return base64.b64encode(data).decode()


def sha(key):
    return hashlib.sha256(bytes.fromhex(key)).hexdigest()


class Host:
    """A server that can be switched off and on again on the same port."""

    def __init__(self, address, clock):
        self.address, self.clock, self.dir = address, clock, tempfile.TemporaryDirectory()
        self.app, self.seen, self.http = None, [], None
        self.start(0)
        self.port = self.http.server_port

    def start(self, port=None):
        def front(environ, start):
            raw = environ["wsgi.input"].read(int(environ.get("CONTENT_LENGTH") or 0))
            environ["wsgi.input"] = io.BytesIO(raw)
            self.seen.append((environ["PATH_INFO"], raw, {k: v for k, v in environ.items() if k.startswith("HTTP_")}))
            return self.app(environ, start)
        self.http = make_server("127.0.0.1", self.port if port is None else port, front, server_class=Threading, handler_class=Quiet)
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def stop(self):
        self.http.shutdown()
        self.http.server_close()

    def open(self, places, **more):
        with contextlib.redirect_stderr(io.StringIO()):
            self.app = create_app(self.dir.name, clock=self.clock, address=self.address, federation={
                "LICHAT_VERBUND": "alle", "LICHAT_VERBUND_TESTZIELE": " ".join(f"{a}={u}" for a, u in places.items()), **more})

    def call(self, method, path, body=None, token=None, headers=None):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method, headers=headers or {},
                                         data=json.dumps(body).encode() if body is not None else None)
        if token:
            request.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(request, timeout=30) as answer:
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def person(self, name):
        answer = self.call("POST", "/v1/register", {"invite": self.app.store.create_invite(), "username": name, "identity": b64(name.encode() * 8)})[1]
        key = secrets.token_hex(32)
        assert self.call("PUT", "/v1/zustellschluessel", {"schluessel": sha(key)}, answer["token"])[0] == 200
        return {"name": f"{name}@{self.address}", "device": answer["device"], "token": answer["token"], "key": key, "host": self}


class Two(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.a, self.b = Host("a.example", self.clock), Host("b.example", self.clock)
        self.places = {h.address: f"http://127.0.0.1:{h.port}" for h in (self.a, self.b)}
        for host in (self.a, self.b):
            host.open(self.places)
        self.erika, self.max = self.a.person("erika"), self.b.person("max")
        # nobody waits three seconds in here
        patch = mock.patch.object(app_module, "AWAY_S", 1)
        patch.start()
        self.addCleanup(patch.stop)

    def tearDown(self):
        for host in (self.a, self.b):
            with contextlib.suppress(Exception):
                host.stop()
            host.app.store.finish()          # its thread for the log may still be at work in the folder
            host.dir.cleanup()

    def write(self, sender, to, text=b"zu", key=None, devices=None):
        return sender["host"].call("POST", "/v1/messages", {"to": [], "blob": b64(text), "fern": [
            {"adresse": to["host"].address, "schluessel": key or to["key"], "to": devices or [to["device"]]}]}, sender["token"])

    def mail(self, person):
        return [base64.b64decode(m["blob"]) for m in person["host"].call("GET", "/v1/messages", token=person["token"])[1]["messages"]]

    def ask(self, what, by, about, **more):
        return by["host"].call("POST", f"/v1/fern/{what}", {"name": about["name"], "schluessel": about["key"], **more}, by["token"])


    def test_joins(self):
        """May I join, from another server: the same answer whether there is such a person, a link that holds, or neither."""
        packet = b64(b"p" * app_module.REQUEST_BYTES)
        ask = lambda name, once: self.a.call("POST", "/v1/fern/beitritt", {"name": f"{name}@b.example", "paket": packet, "zu": once}, self.erika["token"])  # noqa: E731
        mine = lambda: self.b.call("GET", "/v1/beitritte", token=self.max["token"])[1]["bitten"]          # noqa: E731
        self.assertEqual([ask(n, "0" * 16) for n in ("max", "niemand")], [(200, {"ok": True})] * 2)
        time.sleep(0.2)
        self.assertEqual(mine(), [])
        self.b.call("PUT", "/v1/beitritte", {"offen": True}, self.max["token"])
        for once in ("0" * 16, "0" * 16, "1" * 16):
            self.assertEqual(ask("max", once), (200, {"ok": True}))
        for _ in range(100):
            if len(mine()) == 2:
                break
            time.sleep(0.02)
        time.sleep(0.05)
        self.assertEqual([b["server"] for b in mine()], ["a.example"] * 2)
        self.assertFalse([raw for path, raw, _ in self.b.seen if path.startswith("/v1/verbund/") and b"erika" in raw])

    def test_requests(self):
        """May I write to somebody whose code I do not have? From outside nobody sees whether there is such a person, or whether they want that."""
        key, packet = b64(b"k" * 32), b64(b"p" * app_module.REQUEST_BYTES)
        put = lambda **more: self.b.call("PUT", "/v1/anfragen", {"schluessel": key, "offen": True, **more}, self.max["token"])    # noqa: E731
        mine = lambda: self.b.call("GET", "/v1/anfragen", token=self.max["token"])[1]                                             # noqa: E731
        ask = lambda what, name, who=self.erika, **more: self.a.call("POST", f"/v1/fern/{what}", {"name": f"{name}@b.example", **more}, who["token"])  # noqa: E731

        def came(count):
            for _ in range(100):
                if len(mine()["anfragen"]) == count:
                    break
                time.sleep(0.02)
            time.sleep(0.05)
            self.assertEqual(len(mine()["anfragen"]), count)
        self.assertEqual(mine(), {"schluessel": None, "offen": True, "gesperrt": [], "anfragen": []})
        self.assertEqual(put()[0], 200)
        self.assertEqual(put(schluessel=b64(b"x" * 32))[0], 409)
        self.assertEqual(ask("anfrageschluessel", "max"), (200, {"schluessel": key}))
        nobody = ask("anfrageschluessel", "niemand")
        self.assertEqual(nobody, ask("anfrageschluessel", "niemand"))
        self.assertEqual((nobody[0], len(base64.b64decode(nobody[1]["schluessel"]))), (200, 32))
        self.assertNotEqual(nobody, ask("anfrageschluessel", "keiner"))
        # it comes, once per person, and nowhere is said who asks
        for name in ("max", "niemand", "max"):
            self.assertEqual(ask("anfrage", name, paket=packet), (200, {"ok": True}))
        came(1)
        found = mine()["anfragen"][0]
        self.assertEqual((found["server"], found["paket"]), ("a.example", packet))
        mark = lambda: self.b.call("GET", "/v1/messages", token=self.max["token"])[1].get("anfragen")
        first = mark()
        self.assertRegex(first, "^[0-9a-f]{16}$")
        self.assertEqual(mark(), first)
        self.assertFalse([raw for path, raw, _ in self.b.seen if path.startswith("/v1/verbund/") and b"erika" in raw])
        ask("anfrage", "max", self.a.person("moritz"), paket=packet)
        came(2)
        # answered: the same person is not heard again for a month
        self.assertEqual(self.b.call("DELETE", f"/v1/anfragen/{found['id']}", token=self.max["token"])[0], 200)
        self.assertEqual(self.b.call("DELETE", f"/v1/anfragen/{found['id']}", token=self.max["token"])[0], 404)
        self.assertEqual(ask("anfrage", "max", paket=packet), (200, {"ok": True}))
        came(1)
        self.clock.now += 31 * 86400
        self.b.app.store.purge()
        came(0)
        # switched off: the same answers
        self.assertEqual(put(offen=False)[0], 200)
        self.assertEqual(ask("anfrageschluessel", "max"), (200, {"schluessel": key}))
        self.assertEqual(ask("anfrage", "max", paket=packet), (200, {"ok": True}))
        came(0)
        # another key: what was sealed with the old one goes
        put()
        ask("anfrage", "max", paket=packet)
        came(1)
        self.assertEqual(put(schluessel=b64(b"x" * 32), ersetzen=True)[0], 200)
        came(0)
        # nonsense, and too many
        for wrong in ({}, {"paket": b64(b"p" * 9)}, {"paket": 5}, {"paket": b64(b"p" * (app_module.REQUEST_BYTES + 1))}):
            self.assertIn(ask("anfrage", "max", **wrong)[0], (400, 413), wrong)
        self.assertEqual(self.a.call("POST", "/v1/fern/anfrage", {"name": "max@c.example", "paket": packet}, self.erika["token"])[0], 502)
        self.assertEqual([ask("anfrage", f"wer{n}", paket=packet)[0] for n in range(25)][-1], 429)

    def test_no_server_fills_the_list(self):
        store, key = self.b.app.store, b64(b"k" * 32)
        self.b.call("PUT", "/v1/anfragen", {"schluessel": key, "offen": True}, self.max["token"])
        servers = lambda: [r["server"] for r in self.b.call("GET", "/v1/anfragen", token=self.max["token"])[1]["anfragen"]]      # noqa: E731

        def ask(address, who):
            self.clock.now += 1
            store.keep_request("max", address, who, b"p")
        for n in range(130):
            ask("boese.example", f"w{n}")
        self.assertEqual(servers(), ["boese.example"] * 5)
        ask("a.example", "erika")
        self.assertEqual(servers().count("a.example"), 1)
        # answered ones make no room for a whole new flood
        block = lambda address, **more: self.b.call("POST", "/v1/anfragen/server", {"adresse": address, **more}, self.max["token"])[0]  # noqa: E731
        self.assertEqual(block("boese.example"), 200)
        self.assertEqual(servers(), ["a.example"])
        for n in range(200, 330):
            ask("boese.example", f"w{n}")
        self.assertEqual(servers().count("boese.example"), 5)
        block("boese.example")
        ask("boese.example", "w400")
        self.assertEqual(servers(), ["a.example"], "enough for today")
        self.clock.now += 86400
        ask("boese.example", "w401")
        self.assertEqual(servers().count("boese.example"), 1, "tomorrow again")
        # blocked: gone, nothing new, and the app hears of it
        mark = store.requests_mark("max")
        self.assertEqual(block("boese.example", sperren=True), 200)
        self.assertNotEqual(store.requests_mark("max"), mark)
        self.clock.now += 86400
        ask("boese.example", "w402")
        self.assertEqual(servers(), ["a.example"])
        self.assertEqual(self.b.call("GET", "/v1/anfragen", token=self.max["token"])[1]["gesperrt"], ["boese.example"])
        self.assertEqual(block("boese.example", sperren=False), 200)
        ask("boese.example", "w402")
        self.assertEqual(servers().count("boese.example"), 1)
        for wrong in ({}, {"adresse": 5}, {"adresse": "x"}, {"adresse": "c.example", "sperren": "ja"}):
            self.assertEqual(self.b.call("POST", "/v1/anfragen/server", wrong, self.max["token"])[0], 400, wrong)
        # many bad servers together: the list is full, one that has none yet still gets in
        for s in range(40):
            for n in range(5):
                ask(f"boese{s}.example", f"v{n}")
        self.assertEqual(len(servers()), 100)
        ask("c.example", "paula")
        self.assertEqual((len(servers()), servers().count("c.example")), (100, 1))
        self.assertIn("a.example", servers(), "the only one of its server is not pushed out")

    def empty(self):
        """Until nothing waits any more."""
        for _ in range(200):
            if not self.a.app.store.outbox_addresses() + self.b.app.store.outbox_addresses():
                return
            time.sleep(0.02)
        self.fail("still waiting")


class Delivering(Two):
    def test_both_ways_and_nobody_says_who(self):
        for sender, to in ((self.erika, self.max), (self.max, self.erika)):
            self.assertEqual(self.write(sender, to)[1], {"delivered": [], "unknown": [], "full": [], "wartet": [], "abgelehnt": []})
            self.assertEqual(self.mail(to), [b"zu"])
        for path, raw, headers in self.b.seen:
            if path.startswith("/v1/verbund/"):
                self.assertNotIn(b"erika", raw)
                self.assertNotIn(self.erika["device"].encode(), raw)
                self.assertNotIn("erika", json.dumps(headers))
        self.assertEqual(self.a.app.store.outbox_addresses(), [], "nothing is kept once it is there")

    def test_in_order(self):
        for n in range(30):
            self.assertEqual(self.write(self.erika, self.max, b"%d" % n)[0], 200)
        self.assertEqual(self.mail(self.max), [b"%d" % n for n in range(30)])

    def test_the_other_one_is_off_for_an_hour(self):
        self.write(self.erika, self.max, b"vorher")
        self.b.stop()
        for n in range(3):
            self.assertEqual(self.write(self.erika, self.max, b"%d" % n)[1]["wartet"], ["b.example"])
        self.a.open(self.places)          # restarted meanwhile: still there
        self.clock.now += 3600
        for thread in self.a.app.others.outbox.pump():
            thread.join()
        self.assertEqual(self.a.app.others.outbox.pump(), [], "left alone for a while")
        self.b.start()
        self.clock.now += 60
        for thread in self.a.app.others.outbox.pump():
            thread.join()
        self.assertEqual(self.mail(self.max), [b"vorher", b"0", b"1", b"2"])

    def test_it_is_back_and_says_so(self):
        self.write(self.erika, self.max, b"vorher")
        self.b.stop()
        self.assertEqual(self.write(self.erika, self.max, b"nachher")[1]["wartet"], ["b.example"])
        self.b.start()
        self.write(self.max, self.erika)                 # any word from there is enough
        self.empty()
        self.assertEqual(self.mail(self.max), [b"vorher", b"nachher"])

    def test_it_is_back_while_a_try_still_fails(self):
        """Card 7828e935: its word comes while the try begun before is on its way – the next one follows at once, and only one."""
        outbox, tries, there = self.a.app.others.outbox, [], []
        real = outbox.federation.call

        def call(address, what, body, seconds=None):
            if what != "zustellen":
                return real(address, what, body, seconds)
            tries.append(address)
            if len(tries) == 1:
                self.write(self.max, self.erika)         # a word from there, in the middle of it
            if len(tries) == 1 or not there:
                raise verbund.Unreachable()
            return real(address, what, body, seconds)

        def quiet():
            for _ in range(200):
                if not outbox.busy:
                    return
                time.sleep(0.02)
            self.fail("still trying")
        with mock.patch.object(outbox.federation, "call", call):
            self.assertEqual(self.write(self.erika, self.max, b"eins")[1]["wartet"], ["b.example"])
            quiet()
            self.assertEqual(len(tries), 2, "one more, then the pause")
            self.assertEqual(outbox.pump(), [], "left alone for a while")
            self.assertEqual(outbox.pause["b.example"], 2 * verbund.FIRST_WAIT_S, "the pauses still grow")
            # the same again, and this time the second try gets through
            tries.clear(); there.append(True)
            self.clock.now += 3600
            for thread in outbox.pump():
                thread.join()
            self.empty()
            self.assertEqual(len(tries), 2)
        self.assertEqual(self.mail(self.max), [b"eins"])
        self.assertFalse(outbox.heard)

    def test_waits_thirty_days_and_no_longer(self):
        self.b.stop()
        self.write(self.erika, self.max)
        self.clock.now += 29 * 86400
        self.a.app.store.purge()
        self.assertEqual(self.a.app.store.outbox_addresses(), ["b.example"])
        self.clock.now += 2 * 86400
        self.a.app.store.purge()
        self.assertEqual(self.a.app.store.outbox_addresses(), [])

    def test_the_answer_got_lost(self):
        """Delivered, but the sender does not know: sent again, there once."""
        real = self.a.app.others._request

        def lost(base, method, path, *rest, **more):
            answer = real(base, method, path, *rest, **more)
            if path.endswith("zustellen"):
                raise verbund.Unreachable("weg")
            return answer
        with mock.patch.object(self.a.app.others, "_request", lost):
            self.assertEqual(self.write(self.erika, self.max)[1]["wartet"], ["b.example"])
        self.clock.now += 60
        for thread in self.a.app.others.outbox.pump():
            thread.join()
        self.assertEqual(self.a.app.store.outbox_addresses(), [])
        self.assertEqual(self.mail(self.max), [b"zu"])

    def test_only_with_the_key(self):
        self.assertEqual(self.write(self.erika, self.max, key="0" * 64)[1]["abgelehnt"], [f"{self.max['device']}@b.example"])
        moritz = self.b.person("moritz")
        self.assertEqual(self.write(self.erika, self.max, devices=[moritz["device"]])[1]["unknown"], [f"{moritz['device']}@b.example"],
                         "max's key does not open moritz's mailbox")
        self.assertEqual(self.mail(self.max) + self.mail(moritz), [])
        self.assertEqual(self.a.app.store.outbox_addresses(), [], "refused for good: it does not wait")

    def test_a_new_key(self):
        new = secrets.token_hex(32)
        change = lambda key, instead: self.b.call("PUT", "/v1/zustellschluessel", {"schluessel": sha(key), "statt": instead and sha(instead)}, self.max["token"])[0]     # noqa: E731
        self.assertEqual(change(secrets.token_hex(32), None), 409, "there is one already")
        self.assertEqual(change(new, self.max["key"]), 200)
        self.assertEqual(change(new, self.max["key"]), 200, "the answer had got lost")
        self.assertEqual(self.write(self.erika, self.max)[1]["abgelehnt"], [], "the old one for a while: everybody has to hear of the new one")
        self.assertEqual(self.write(self.erika, self.max, key=new)[1]["abgelehnt"], [])
        self.clock.now += 8 * 86400
        self.assertEqual(len(self.write(self.erika, self.max)[1]["abgelehnt"]), 1)
        self.assertEqual(self.write(self.erika, self.max, key=new)[1]["abgelehnt"], [])

    def test_one_that_does_not_suit_them(self):
        """Their server takes smaller packets only: the others do not wait behind that one."""
        self.b.stop()
        for text in (b"eins", b"x" * 5000, b"zwei"):
            self.write(self.erika, self.max, text)
        self.b.start()
        self.clock.now += 3600
        real = self.b.app.delivered_from

        def small(address, body):
            if any(len(p["blob"]) > 4000 for p in body["pakete"]):
                raise app_module.HttpError(400, "zu groß")
            return real(address, body)
        with mock.patch.object(self.b.app, "delivered_from", small):
            for thread in self.a.app.others.outbox.pump():
                thread.join()
        self.empty()
        self.assertEqual(self.mail(self.max), [b"eins", b"zwei"])

    def pumped(self, later=3600):
        self.clock.now += later
        for thread in self.a.app.others.outbox.pump():
            thread.join()

    def test_their_proxy_refuses_everything_for_a_while(self):
        """400 or 413 to whatever comes: that says nothing about a packet. All of it waits (323e61fa)."""
        for status in (400, 413):
            with self.subTest(status=status):
                self.b.stop()
                for n in range(8):
                    self.write(self.erika, self.max, b"%d" % n)
                self.b.start()

                def no(*_):
                    raise app_module.HttpError(status, "nein")
                with mock.patch.object(self.b.app, "delivered_from", no):
                    for _ in range(4):
                        self.pumped()
                        self.assertEqual(self.a.app.store.db.execute("SELECT COUNT(*) FROM ausgang").fetchone()[0], 8)
                    self.assertEqual(self.write(self.erika, self.max, b"8")[1]["wartet"], ["b.example"])
                self.pumped()
                self.empty()
                self.assertEqual(sorted(self.mail(self.max)), [b"%d" % n for n in range(9)])
                messages = self.max["host"].call("GET", "/v1/messages", token=self.max["token"])[1]["messages"]
                self.b.call("POST", "/v1/messages/ack", {"ids": [m["id"] for m in messages]}, self.max["token"])
                self.b.app.store.db.execute("DELETE FROM messages")

    def test_several_that_do_not_suit_them_hold_nobody_up(self):
        self.b.stop()
        for n in range(6):
            self.write(self.erika, self.max, b"x" * 5000)
        for n in range(3):
            self.write(self.erika, self.max, b"%d" % n)
        self.b.start()
        real = self.b.app.delivered_from

        def small(address, body):
            if any(len(p["blob"]) > 4000 for p in body["pakete"]):
                raise app_module.HttpError(400, "zu groß")
            return real(address, body)
        with mock.patch.object(self.b.app, "delivered_from", small):
            for _ in range(6):
                self.pumped()
        self.assertEqual(self.mail(self.max), [b"0", b"1", b"2"])
        self.assertEqual(self.a.app.store.outbox_addresses(), [], "refused although others get through: gone")

    def test_a_full_mailbox(self):
        """Is no end: it waits until there is room, in order, and holds up nobody else (323e61fa)."""
        moritz = self.b.person("moritz")
        with mock.patch("lichat_server.store.MAILBOX_MESSAGES", 1):
            self.assertEqual(self.write(self.erika, self.max, b"0")[1]["wartet"], [])
            for n in (1, 2, 3):
                said = self.write(self.erika, self.max, b"%d" % n)[1]
                self.assertEqual((said["wartet"], said["full"], said["abgelehnt"]), (["b.example"], [], []))
            self.assertEqual(self.write(self.erika, moritz, b"fuer moritz")[1]["wartet"], [])
            self.assertEqual(self.mail(moritz), [b"fuer moritz"])
            asked = len([1 for path, *_ in self.b.seen if path.endswith("zustellen")])
            self.pumped()
            self.assertEqual(len([1 for path, *_ in self.b.seen if path.endswith("zustellen")]) - asked, 1, "one look whether there is room, not all of it")
        self.assertEqual(self.mail(self.max), [b"0"])
        self.a.open(self.places)                 # restarted meanwhile
        self.pumped()
        self.empty()
        self.assertEqual(self.mail(self.max), [b"0", b"1", b"2", b"3"])

    def test_one_full_mailbox_does_not_close_the_way(self):
        """What waits for a forgotten phone counts on its own: everybody else on that server is still reached (323e61fa)."""
        store, moritz = self.b.app.store, self.b.person("moritz")
        second = store.add_device("max", b"x" * 32)[0]
        limits = {"OUTBOX_PACKETS": 6, "FULL_PACKETS": 4, "FULL_PACKETS_ALL": 5}
        with mock.patch.multiple("lichat_server.store", MAILBOX_MESSAGES=1, **limits):
            store.deliver([self.max["device"], second], b"schon da")
            for n in range(4):
                said = self.write(self.erika, self.max, b"%d" % n)[1]
                self.assertEqual((said["wartet"], said["full"]), (["b.example"], []))
            for n in range(3):
                said = self.write(self.erika, self.max, b"zu viel")[1]
                self.assertEqual((said["wartet"], said["full"]), ([], [f"{self.max['device']}@b.example"]), "said, not swallowed")
            other = {**self.max, "device": second}
            self.assertEqual([self.write(self.erika, other, b"%d" % n)[1]["full"] for n in range(3)], [[]] + [[f"{second}@b.example"]] * 2, "all of them together")
            said = self.write(self.erika, moritz, b"kommt an")[1]
            self.assertEqual((said["wartet"], said["full"], self.mail(moritz)), ([], [], [b"kommt an"]))
        self.pumped()
        self.empty()
        self.assertEqual(self.mail(self.max)[-4:], [b"0", b"1", b"2", b"3"])

    def test_one_person_does_not_take_all_the_room(self):
        """That server is off: whoever writes a lot fills a quarter, everybody else still gets something kept."""
        bernd = self.a.person("bernd")
        self.b.stop()
        with mock.patch.multiple("lichat_server.verbund", OUTBOX_PACKETS=16, OUTBOX_BYTES=16000), mock.patch.multiple("lichat_server.store", OUTBOX_PACKETS=16, OUTBOX_BYTES=16000):
            full = [bool(self.write(self.erika, self.max, b"%d" % n)[1]["full"]) for n in range(6)]
            self.assertEqual(full, [False] * 4 + [True] * 2)
            self.assertEqual([bool(self.write(bernd, self.max, bytes(1500))[1]["full"]) for _ in range(3)], [False, False, True], "by size, too")
            self.b.start()
            self.pumped()
            self.empty()
            self.assertFalse(self.write(self.erika, self.max, b"wieder")[1]["full"], "room again as soon as it is gone")
        self.assertIn(b"wieder", self.mail(self.max))

    def test_large_ones_count_by_size(self):
        with mock.patch.multiple("lichat_server.store", MAILBOX_MESSAGES=0, FULL_BYTES=2500):
            self.assertEqual([self.write(self.erika, self.max, bytes(1000))[1]["full"] for _ in range(3)], [[], [], [f"{self.max['device']}@b.example"]])

    def test_full_and_then_sent_again(self):
        """An answer „full“ is not kept as the last word, and whoever had room does not get it twice."""
        store, moritz = self.b.app.store, self.b.person("moritz")
        second = store.add_device("max", b"x" * 32)[0]
        store.deliver([second], b"schon da")
        with mock.patch("lichat_server.store.MAILBOX_MESSAGES", 1):
            both = sorted([self.max["device"], second])
            self.assertEqual(store.deliver_from("a.example", "k", "max", both, b"zu")[0], {"unknown": [], "full": [second]})
        self.assertEqual(store.deliver_from("a.example", "k", "max", both, b"zu"), ({"unknown": [], "full": []}, [second]))
        self.assertEqual(store.deliver_from("a.example", "k", "max", both, b"zu"), ({"unknown": [], "full": []}, []))
        self.assertEqual([len(store.fetch(d)) for d in (self.max["device"], second, moritz["device"])], [1, 2, 0])

    def test_the_same_at_the_same_moment(self):
        store = self.b.app.store
        begun, real = threading.Barrier(2), store.devices

        def slow(name):
            found = real(name)
            with contextlib.suppress(threading.BrokenBarrierError):
                begun.wait(0.5)
            return found
        with mock.patch.object(store, "devices", slow):
            both = [threading.Thread(target=store.deliver_from, args=("a.example", "k", "max", [self.max["device"]], b"zu")) for _ in range(2)]
            [t.start() for t in both], [t.join() for t in both]
        self.assertEqual(self.mail(self.max), [b"zu"])

    def test_too_much_waiting(self):
        self.b.stop()
        with mock.patch("lichat_server.store.OUTBOX_PACKETS", 2):
            answers = [self.write(self.erika, self.max)[1] for _ in range(3)]
        self.assertEqual([a["full"] for a in answers], [[], [], [f"{self.max['device']}@b.example"]])


class Asking(Two):
    def test_what_was_answered_is_kept(self):
        """„ok“ means it is on the disk: the server ends right after it, or cannot write just then (323e61fa)."""
        packet, key = b64(b"p" * app_module.REQUEST_BYTES), b64(b"k" * 32)
        self.assertEqual(self.b.call("PUT", "/v1/anfragen", {"schluessel": key, "offen": True}, self.max["token"])[0], 200)
        self.b.app.store.set_joins("max", True)
        ask = lambda what, name, **more: self.a.call("POST", f"/v1/fern/{what}", {"name": f"{name}@b.example", "paket": packet, **more}, self.erika["token"])  # noqa: E731
        waits = lambda: (len(self.b.app.store.requests("max")), len(self.b.app.store.joins("max")))      # noqa: E731
        broken = sqlite3.OperationalError("database or disk is full")
        with mock.patch.object(self.b.app.store, "keep_request", side_effect=broken), mock.patch.object(self.b.app.store, "keep_join", side_effect=broken), \
                contextlib.redirect_stderr(io.StringIO()) as said:
            for name in ("max", "niemand"):
                self.assertEqual(ask("anfrage", name), (200, {"ok": True}))
                self.assertEqual(ask("beitritt", name, zu="0" * 16), (200, {"ok": True}))
            for _ in range(100):
                if not self.b.app.is_sorting:
                    break
                time.sleep(0.02)
            self.assertEqual(self.b.app.store.db.execute("SELECT COUNT(*) FROM eingang").fetchone()[0], 4, "for a name that is not here, too: the same work")
        self.assertEqual(waits(), (0, 0))
        self.assertNotIn("max", said.getvalue())
        self.b.open(self.places)                 # started again
        for _ in range(100):
            if waits() == (1, 1) and not self.b.app.is_sorting:
                break
            time.sleep(0.02)
        self.assertEqual(waits(), (1, 1))
        self.assertIsNone(self.b.app.store.come_in_next())

    def test_too_much_at_once_is_said(self):
        with mock.patch("lichat_server.store.COME_IN", 0):
            self.assertNotEqual(self.a.call("POST", "/v1/fern/anfrage", {"name": "max@b.example", "paket": b64(b"p" * app_module.REQUEST_BYTES)}, self.erika["token"])[0], 200)

    def test_about_a_person(self):
        self.assertEqual(self.ask("geraete", self.erika, self.max)[1], {"devices": [{"device": self.max["device"], "identity": b64(b"max" * 8)}]})
        self.assertEqual(self.ask("geraeteliste", self.erika, self.max)[1], {"eintraege": [], "letzter": 0})
        packages = lambda *names, **more: self.b.call("POST", "/v1/key-packages", {"key_packages": [b64(n) for n in names], **more}, self.max["token"])  # noqa: E731
        packages(b"kurz")
        packages(b"ganz 1", b"ganz 2", ganz=True)
        self.b.call("PUT", "/v1/key-packages/last-resort", {"key_package": b64(b"ganze Reserve"), "ganz": True}, self.max["token"])
        got = [self.ask("schluesselpakete", self.erika, self.max)[1]["key_packages"][0] for _ in range(3)]
        self.assertEqual([base64.b64decode(g["key_package"]) for g in got], [b"ganz 1", b"ganz 2", b"ganze Reserve"])
        moritz = self.b.person("moritz")
        here = self.b.call("POST", "/v1/key-packages/max", {}, moritz["token"])[1]["key_packages"]
        self.assertEqual(base64.b64decode(here[0]["key_package"]), b"kurz", "two supplies, never mixed")

    def test_unknown_and_wrong_key_look_the_same(self):
        nobody = {**self.max, "name": "niemand@b.example"}
        wrong = {**self.max, "key": "0" * 64}
        for what in ("geraete", "schluesselpakete", "geraeteliste"):
            self.assertEqual(self.ask(what, self.erika, nobody), self.ask(what, self.erika, wrong))
            self.assertEqual(self.ask(what, self.erika, wrong)[0], 404)

    def test_nobody_empties_the_supply(self):
        codes = [self.ask("schluesselpakete", self.erika, self.max)[0] for _ in range(11)]
        self.assertEqual(codes, [200] * 10 + [502])

    def test_the_order_of_changes(self):
        turn = lambda host, who, change: host.call("POST", f"/v1/fern/ordnung/{'1' * 64}", {        # noqa: E731
            "adresse": "b.example", "epoche": 1, "zugang": "2" * 64, "naechster": "3" * 64, "aenderung": b64(change)}, who["token"])
        self.assertEqual(turn(self.a, self.erika, b"eins")[1], {"dran": True, "aenderung": None})
        mine = self.b.call("POST", f"/v1/ordnung/{'1' * 64}", {"epoche": 1, "zugang": "2" * 64, "naechster": "3" * 64, "aenderung": b64(b"zwei")}, self.max["token"])
        self.assertEqual(mine[1], {"dran": False, "aenderung": b64(b"eins")})
        missed = self.a.call("POST", f"/v1/fern/ordnung/{'1' * 64}/nachholen", {"adresse": "b.example", "epoche": 1, "zugang": "2" * 64}, self.erika["token"])
        self.assertEqual(missed[1], {"aenderung": b64(b"eins")})

    def test_off_and_blocked(self):
        about = self.b.call("GET", "/v1/server")[1]
        self.assertEqual((about["adresse"], about["verbund"]), ("b.example", 1))
        self.b.app = create_app(self.b.dir.name, clock=self.clock, address="b.example", federation={})
        self.assertEqual(self.b.call("GET", "/v1/server")[1], {"adresse": "b.example", "status": 1, "anhang": {"groesse": 2 << 30, "stueck": 8 << 20}})
        self.assertEqual(self.b.call("POST", "/v1/verbund/zustellen", {"pakete": []})[0], 404)
        self.assertEqual(self.write(self.max, self.erika)[1]["abgelehnt"], [f"{self.erika['device']}@a.example"])
        self.b.open(self.places, LICHAT_VERBUND_GESPERRT="a.example")
        self.assertEqual(self.write(self.max, self.erika)[1]["abgelehnt"], [f"{self.erika['device']}@a.example"])
        self.assertEqual(self.write(self.erika, self.max)[1]["wartet"], ["b.example"])
        self.b.open(self.places, LICHAT_VERBUND="liste", LICHAT_VERBUND_SERVER="c.example")
        self.assertEqual(self.write(self.max, self.erika)[1]["abgelehnt"], [f"{self.erika['device']}@a.example"])
        self.b.open(self.places, LICHAT_VERBUND="liste", LICHAT_VERBUND_SERVER="a.example")
        self.assertEqual(self.write(self.max, self.erika)[1]["wartet"], [])

    def test_settings(self):
        for wrong in ({"LICHAT_VERBUND": "ja"}, {"LICHAT_VERBUND": "liste", "LICHAT_VERBUND_SERVER": "https://a.example"}):
            with tempfile.TemporaryDirectory() as folder, self.assertRaises(SystemExit):
                create_app(folder, address="c.example", federation=wrong)
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(SystemExit):
            create_app(folder, address="", federation={"LICHAT_VERBUND": "alle"})


class Cheating(Two):
    def captured(self):
        """What erika's server sent to the other one."""
        self.write(self.erika, self.max)
        self.mail(self.max)
        path, raw, headers = next(s for s in self.b.seen if s[0].endswith("zustellen"))
        names = {"HTTP_SIGNATURE_INPUT": "Signature-Input", "HTTP_SIGNATURE": "Signature", "HTTP_CONTENT_DIGEST": "Content-Digest", "HTTP_LICHAT_AN": "LiChat-An"}
        return path, raw, {names[k]: v for k, v in headers.items() if k in names}

    def post(self, host, path, raw, headers):
        request = urllib.request.Request(f"http://127.0.0.1:{host.port}{path}", raw, headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return answer.status
        except urllib.error.HTTPError as error:
            return error.code

    def test_signed_once_for_one_server(self):
        path, raw, headers = self.captured()
        self.assertEqual(self.post(self.b, path, raw, headers), 403, "sent again by somebody who listened")
        self.b.app.others.nonces.clear()
        self.assertEqual(self.post(self.b, path, raw, headers), 200, "(that was the only reason)")
        for change in ({}, {"Signature": "lichat=:" + b64(bytes(64)) + ":"}, {"LiChat-An": "c.example"},
                       {"Signature-Input": headers["Signature-Input"].replace("a.example", "b.example")},
                       {"Signature-Input": headers["Signature-Input"].replace("nonce=\"", "nonce=\"0")}):
            self.b.app.others.nonces.clear()
            self.assertEqual(self.post(self.b, path, raw.replace(b"zustellen", b"") + (b" " if not change else b""), {**headers, **change}), 403, change)
        self.b.app.others.nonces.clear()
        self.assertEqual(self.post(self.b, "/v1/verbund/geraete", raw, headers), 403, "another question under the same signature")
        self.assertEqual(self.post(self.b, path, raw, {}), 403)
        self.clock.now += 301
        self.assertEqual(self.post(self.b, path, raw, headers), 403, "too old")
        self.assertEqual(self.mail(self.max), [b"zu"])

    def test_another_server_under_the_same_address(self):
        self.write(self.erika, self.max)
        self.write(self.max, self.erika)
        (Path(self.a.dir.name) / "serverschluessel").write_bytes(secrets.token_bytes(32))
        self.a.open(self.places)
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            self.assertEqual(self.write(self.erika, self.max)[1]["wartet"], ["b.example"], "not taken from it")
            self.assertEqual(self.write(self.max, self.erika)[1]["wartet"], ["a.example"], "and nothing goes there")
        self.assertEqual(self.mail(self.erika), [b"zu"])
        self.assertEqual(said.getvalue().count("anderen Serverschlüssel"), 1)
        self.assertTrue(self.b.app.store.forget_server("a.example"))
        self.clock.now += 3600
        for host in (self.a, self.b):
            for thread in host.app.others.outbox.pump():
                thread.join()
        self.empty()
        self.assertEqual((len(self.mail(self.erika)), len(self.mail(self.max))), (2, 2))

    def test_who_is_not_who_it_says(self):
        """c.example says it is a.example."""
        liar = Host("a.example", self.clock)
        self.addCleanup(liar.stop)
        liar.open(self.places)
        moritz = liar.person("moritz")
        self.assertEqual(self.write(moritz, self.max)[1]["wartet"], ["b.example"])
        self.assertEqual(self.mail(self.max), [])

    def test_one_that_never_ends(self):
        """Header after header, a byte at a time: cut off."""
        import socket
        trap = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(trap.close)

        def trickle():
            with contextlib.suppress(OSError):
                there, _ = trap.accept()
                there.sendall(b"HTTP/1.1 200 OK\r\nX: ")
                while True:
                    there.sendall(b"x")
                    time.sleep(0.05)
        threading.Thread(target=trickle, daemon=True).start()
        base = f"http://127.0.0.1:{trap.getsockname()[1]}"
        self.a.app.others.places["c.example"] = base
        begun = time.monotonic()
        with mock.patch.object(verbund, "TOTAL_S", 0.5), self.assertRaises(verbund.Unreachable):
            self.a.app.others._request(base, "GET", "/")
        self.assertLess(time.monotonic() - begun, 3)

    def test_one_that_never_ends_with_tls(self):
        """The same before there is anything to read: it takes the connection and never says hello."""
        import socket
        trap, real = socket.create_server(("127.0.0.1", 0)), socket.create_connection
        self.addCleanup(trap.close)

        def trickle():
            with contextlib.suppress(OSError):
                there, _ = trap.accept()
                there.sendall(b"\x16\x03\x03\x40\x00")          # „a long hello follows“
                while True:
                    there.sendall(b"\x02")
                    time.sleep(0.05)
        threading.Thread(target=trickle, daemon=True).start()
        begun = time.monotonic()
        with mock.patch.object(verbund, "TOTAL_S", 0.5), self.assertRaises(verbund.Unreachable), \
                mock.patch("socket.getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("1.1.1.1", 443))]), \
                mock.patch("socket.create_connection", lambda *a, **k: real(trap.getsockname())):
            self.a.app.others._request("https://c.example", "GET", "/")
        self.assertLess(time.monotonic() - begun, 3)

    def test_one_whose_answer_never_ends(self):
        """„Connection: close“, a proper beginning, then a byte at a time."""
        import socket
        trap = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(trap.close)

        def trickle():
            with contextlib.suppress(OSError):
                there, _ = trap.accept()
                there.recv(65536)
                there.sendall(b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 100000\r\n\r\n")
                while True:
                    there.sendall(b" ")
                    time.sleep(0.05)
        threading.Thread(target=trickle, daemon=True).start()
        base = f"http://127.0.0.1:{trap.getsockname()[1]}"
        self.a.app.others.places["c.example"] = base
        begun = time.monotonic()
        with mock.patch.object(verbund, "TOTAL_S", 0.5), self.assertRaises(verbund.Unreachable):
            self.a.app.others._request(base, "GET", "/")
        self.assertLess(time.monotonic() - begun, 3)

    def test_however_many_addresses_it_names(self):
        def slow(_to, seconds):
            time.sleep(seconds)
            raise TimeoutError()
        begun = time.monotonic()
        with mock.patch.object(verbund, "TOTAL_S", 0.5), mock.patch.object(verbund, "CONNECT_S", 0.2), self.assertRaises(verbund.Unreachable), \
                mock.patch("socket.getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (f"1.1.1.{i}", 443)) for i in range(1, 50)]), \
                mock.patch("socket.create_connection", slow):
            self.a.app.others._request("https://c.example", "GET", "/")
        self.assertLess(time.monotonic() - begun, 2)

    def test_strange_bodies(self):
        good = {"kennung": "0" * 32, "schluessel": self.max["key"], "to": [self.max["device"]], "blob": b64(b"x")}
        for body in ({}, {"pakete": []}, {"pakete": [good] * 51}, {"pakete": [None]}, {"pakete": [{**good, "to": []}]}, {"pakete": [{**good, "to": "x"}]},
                     {"pakete": [{**good, "kennung": 5}]}, {"pakete": [{**good, "schluessel": "kurz"}]}, {"pakete": [{**good, "blob": "?"}]}):
            with self.assertRaises(verbund.Refused, msg=body):
                self.a.app.others.call("b.example", "zustellen", body)
        for body in ({}, {"name": ["max"], "schluessel": self.max["key"]}, {"name": "", "schluessel": "0" * 64}):
            with self.assertRaises(verbund.Refused, msg=body):
                self.a.app.others.call("b.example", "geraete", body)


class Attachments(Two):
    def fetch(self, person, attachment, address="b.example", seen=False):
        request = urllib.request.Request(f"http://127.0.0.1:{person['host'].port}/v1/fern/anhaenge/{attachment}{'/gesehen' if seen else ''}?adresse={address}",
                                         data=b"{}" if seen else None, headers={"Authorization": "Bearer " + person["token"]})
        try:
            with urllib.request.urlopen(request, timeout=30) as answer:
                return answer.status, answer.read()
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())["error"]

    def keep(self, person, data, once=""):
        request = urllib.request.Request(f"http://127.0.0.1:{person['host'].port}/v1/anhaenge{once}", data, {"Authorization": "Bearer " + person["token"]}, method="PUT")
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.loads(answer.read())["id"]

    def test_passed_through_and_not_kept(self):
        data = secrets.token_bytes(3 * 1024 * 1024 + 7)
        there = self.keep(self.max, data)
        self.assertEqual(self.fetch(self.erika, there), (200, data))
        folder = Path(self.a.dir.name)
        self.assertFalse([p for p in folder.rglob("*") if p.is_file() and p.stat().st_size > 1024 * 1024 and "lichat.db" not in p.name], "nothing stays here")
        self.assertEqual(self.fetch(self.erika, "0" * 32), (404, "Der Server b.example hat abgelehnt"))
        self.assertEqual(self.fetch(self.erika, there, "c.d")[0], 502)
        self.assertEqual(dict(self.a.app.others.loading.taken), {})
        for path, raw, _ in self.b.seen:
            self.assertNotIn(b"erika", raw, path)

    def test_a_one_time_picture(self):
        paula = self.a.person("paula")
        there = self.keep(self.max, b"einmal", "?einmal=2")
        self.assertEqual(self.fetch(self.erika, there), (200, b"einmal"))
        self.assertEqual(self.fetch(self.erika, there, seen=True)[0], 200)
        self.assertEqual(self.fetch(self.erika, there)[0], 410, "she has seen it")
        self.assertEqual(self.fetch(paula, there), (200, b"einmal"))
        self.assertEqual(self.fetch(paula, there, seen=True)[0], 200)
        self.assertEqual(self.fetch(paula, there)[0], 404, "everybody has: gone")
        asked = {json.loads(raw)["wer"] for path, raw, _ in self.b.seen if path.endswith(("anhang", "gesehen"))}
        self.assertEqual(len(asked), 2)
        self.assertNotEqual(self.a.app.others.who("b.example/1", "erika"), self.a.app.others.who("b.example/2", "erika"), "no two pictures tell that it is the same one")

    def test_in_parts(self):
        """a7f06566: what broke off goes on where it stopped; more than 100 MB only like that."""
        data = secrets.token_bytes(300_000)
        there = self.keep(self.max, data)

        def part(asked):
            request = urllib.request.Request(f"http://127.0.0.1:{self.erika['host'].port}/v1/fern/anhaenge/{there}?adresse=b.example",
                                             headers={"Authorization": "Bearer " + self.erika["token"], "Range": asked})
            with urllib.request.urlopen(request, timeout=30) as answer:
                return answer.status, answer.headers["Content-Range"], answer.read()
        self.assertEqual(part("bytes=200000-"), (206, "bytes 200000-299999/300000", data[200_000:]))
        with mock.patch.object(app_module, "ATTACHMENT_BYTES", 1000):
            self.assertEqual(self.fetch(self.erika, there)[0], 502)
            self.assertEqual(part("bytes=0-")[2], data)
        with mock.patch.object(app_module, "part_of", lambda asked, size: None):           # an older server on the other side
            self.assertEqual(part("bytes=200000-"), (200, None, data))

    def test_off_and_broken_off(self):
        there = self.keep(self.max, b"x" * 200000)
        with mock.patch.object(app_module.Raw, "__iter__", lambda _: iter([b"x" * 1000])), contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises((OSError, http.client.HTTPException)):
            self.fetch(self.erika, there)
        self.assertEqual(self.fetch(self.erika, there)[0], 200)
        self.b.stop()
        self.assertEqual(self.fetch(self.erika, there)[0], 502)
        self.assertEqual(dict(self.a.app.others.loading.taken), {})

    def test_too_slow_and_too_big(self):
        there = self.keep(self.max, b"x" * 200000)

        def trickle(_):
            while True:
                time.sleep(0.05)
                yield b"x"
        begun = time.monotonic()
        with mock.patch.object(app_module.Raw, "__iter__", trickle), mock.patch.object(verbund, "TOTAL_S", 0.3), mock.patch.object(verbund, "SLOWEST", 10 ** 9), \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises((OSError, http.client.HTTPException)):
            self.fetch(self.erika, there)
        self.assertLess(time.monotonic() - begun, 5)
        with mock.patch.object(app_module, "ATTACHMENT_BYTES", 1000):
            self.assertEqual(self.fetch(self.erika, there)[0], 502)
        self.assertEqual(dict(self.a.app.others.loading.taken), {})


class Strange:
    """Another server that says what the test wants: [answers] {what: body}, after [delay] seconds."""

    def __init__(self, test, address):
        self.address, self.answers, self.delay, self.asked = address, {}, 0, 0
        key = b64(secrets.token_bytes(32))

        def app(environ, start):
            environ["wsgi.input"].read(int(environ.get("CONTENT_LENGTH") or 0))
            what = environ["PATH_INFO"].rpartition("/")[2]
            if what == "server":
                said = json.dumps({"adresse": address, "schluessel": key, "verbund": 1})
            else:
                self.asked += 1
                test.over.wait(self.delay)
                said = self.answers.get(what, {})
                said = said if isinstance(said, str) else json.dumps(said)
            start("200 OK", [("Content-Type", "application/json"), ("Content-Length", str(len(said)))])
            return [said.encode()]
        self.http = make_server("127.0.0.1", 0, app, server_class=Threading, handler_class=Quiet)
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        test.addCleanup(self.http.server_close)
        test.addCleanup(self.http.shutdown)
        test.a.app.others.places[address] = f"http://127.0.0.1:{self.http.server_port}"


class Disturbing(Two):
    """3fb44499: slow and broken servers are a matter between them and whoever writes to them."""

    def setUp(self):
        super().setUp()
        self.over = threading.Event()
        self.addCleanup(self.over.set)

    def send(self, sender, *addresses):
        return self.a.call("POST", "/v1/messages", {"to": [], "blob": b64(b"x"), "fern": [
            {"adresse": a, "schluessel": "0" * 64, "to": ["0" * 16]} for a in addresses]}, sender["token"])

    def test_slow_ones(self):
        slow = [Strange(self, f"lahm{i}.example") for i in range(20)]
        for s in slow:
            s.delay = 20
        paula = self.a.person("paula")
        self.send(paula, *[s.address for s in slow])
        self.assertEqual(sum(s.asked for s in slow), verbund.FIRST_EACH)
        for _ in range(2):          # the second time after they are known to be slow, too
            begun = time.monotonic()
            self.assertEqual(self.write(self.erika, self.max)[1]["wartet"], [])
            self.assertEqual(self.ask("geraete", self.erika, self.max)[0], 200)
            self.assertLess(time.monotonic() - begun, 1)
            outbox = self.a.app.others.outbox
            with outbox.condition:
                outbox.pause = {s.address: 1 for s in slow}
            outbox.pump()
        self.assertLessEqual(list(outbox.busy.values()).count(None), verbund.AGAIN)

    def test_slow_ones_asked(self):
        slow = [Strange(self, f"lahm{i}.example") for i in range(8)]
        paula, said = self.a.person("paula"), []
        for s in slow:
            s.delay = 20
        with mock.patch.object(verbund, "PLACE_WAIT_S", 0.3):
            threads = [threading.Thread(target=lambda s=s: said.append(self.a.call(
                "POST", "/v1/fern/geraete", {"name": f"max@{s.address}", "schluessel": "0" * 64}, paula["token"])[0])) for s in slow]
            for t in threads:
                t.start()
            for _ in range(200):
                if len(said) >= len(slow) - verbund.ASKING_EACH:
                    break
                time.sleep(0.02)
            self.assertEqual(said, [503] * (len(slow) - verbund.ASKING_EACH), "one person has only so many places")
            begun = time.monotonic()
            self.assertEqual(self.ask("geraete", self.erika, self.max)[0], 200)
            self.assertLess(time.monotonic() - begun, 1)
            self.over.set()
            for t in threads:
                t.join()
        self.assertEqual(dict(self.a.app.others.asking.taken), {})

    def test_an_answer_in_time(self):
        """The app gives up after twenty seconds; it hears before that."""
        slow = Strange(self, "lahm.example")
        slow.delay = 20
        begun = time.monotonic()
        with mock.patch.object(verbund, "ASK_S", 0.5):
            code = self.a.call("POST", "/v1/fern/geraete", {"name": "max@lahm.example", "schluessel": "0" * 64}, self.erika["token"])[0]
        self.assertEqual(code, 502)
        self.assertLess(time.monotonic() - begun, 3)
        self.assertLess(verbund.ASK_S + verbund.PLACE_WAIT_S, 20)

    def test_a_server_nobody_ever_heard_of(self):
        with mock.patch.object(self.a.app.others.outbox, "go"), mock.patch.object(app_module, "AWAY_S", 0):
            answer = self.send(self.erika, *[f"neu{i}.example" for i in range(25)])[1]
        self.assertEqual((len(answer["wartet"]), len(answer["full"])), (20, 5))

    def test_broken_answers(self):
        odd = Strange(self, "kaputt.example")
        deep = '{"pakete":' + "[" * 200000 + "]" * 200000 + "}"
        for said in ([{"unknown": 5, "full": []}], [{"unknown": [], "full": "x"}], [None], 7, None, [], deep):
            odd.answers["zustellen"] = said if said is deep else {"pakete": said}
            code, answer = self.send(self.erika, "kaputt.example")
            self.assertEqual((code, answer.get("wartet")), (200, ["kaputt.example"]), str(said)[:40])
            self.assertTrue(self.a.app.store.outbox_marks("kaputt.example"), "still there")
        ident, sixteen = b64(b"x"), "0" * 16
        rubbish = {
            "geraete": [{}, {"devices": "quatsch"}, {"devices": [5]}, {"devices": [{"device": sixteen}]}, {"devices": [{"device": 5, "identity": ident}]},
                        {"devices": [{"device": sixteen, "identity": "?"}]}, "[]", "{", "[" * 200000],
            "schluesselpakete": [{"key_packages": 7}, {"key_packages": [{"device": sixteen, "key_package": None}]}],
            "geraeteliste": [{"eintraege": None, "letzter": 1}, {"eintraege": [], "letzter": "1"}, {"eintraege": [5], "letzter": 1}, {"eintraege": [], "letzter": 10 ** 9}]}
        for what, answers in rubbish.items():
            for said in answers:
                odd.answers[what] = said
                self.a.app.asking_limit.events.clear()
                code, answer = self.a.call("POST", f"/v1/fern/{what}", {"name": "max@kaputt.example", "schluessel": "0" * 64}, self.erika["token"])
                self.assertEqual((code, answer["error"]), (502, "Der Server kaputt.example hat unverständlich geantwortet"), str(said)[:60])
        for end, said in (("", {}), ("", {"dran": False, "aenderung": None}), ("", {"dran": 1}), ("/nachholen", {}), ("/nachholen", {"aenderung": 5})):
            odd.answers.update(ordnung=said, nachholen=said)
            body = {"adresse": "kaputt.example", "epoche": 1, "zugang": "1" * 64, "naechster": "2" * 64, "aenderung": ident}
            self.assertEqual(self.a.call("POST", f"/v1/fern/ordnung/{'3' * 64}{end}", body, self.erika["token"])[0], 502, said)


class Addresses(unittest.TestCase):
    def test_only_the_open_internet(self):
        for ip in ("127.0.0.1", "198.51.100.3", "192.0.2.20", "172.16.0.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "255.255.255.255", "::1", "::",
                   "fe80::1", "fd00::1", "ff02::1", "::ffff:127.0.0.1", "::ffff:192.0.2.1", "2002:c0a8:0101::1", "64:ff9b::c0a8:101", "2001:db8::1", "192.0.2.1"):
            self.assertFalse(verbund.public(ip), ip)
        for ip in ("1.1.1.1", "2606:4700:4700::1111", "64:ff9b::101:101"):
            self.assertTrue(verbund.public(ip), ip)

    def test_checked_on_the_connection_itself(self):
        def asks(*ips):
            connection = verbund.CheckedConnection("böse.example".encode("idna").decode(), timeout=1)
            with mock.patch("socket.getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (ip, 443)) for ip in ips]), \
                    mock.patch("socket.create_connection", side_effect=OSError) as connect:
                try:
                    connection.connect()
                except (verbund.Stranger, OSError) as error:
                    return type(error), [c.args[0] for c in connect.call_args_list]
        self.assertEqual(asks("192.0.2.20"), (verbund.Stranger, []))
        self.assertEqual(asks("1.1.1.1", "127.0.0.1"), (verbund.Stranger, []), "one of them is enough to refuse")
        self.assertEqual(asks("1.1.1.1"), (OSError, [("1.1.1.1", 443)]))

    def test_places(self):
        self.assertEqual(verbund.place_of("https://chat.example.org"), "https://chat.example.org")
        self.assertEqual(verbund.place_of("https://chat.example.org/"), "https://chat.example.org")
        for text in ("http://chat.example.org", "https://chat.example.org:8443", "https://u@chat.example.org", "https://chat.example.org/x", "https://127.0.0.1",
                     "https://localhost", "https://[::1]", "https://chat.example.org\n", "file:///etc/passwd", None, 5, ""):
            self.assertIsNone(verbund.place_of(text), text)

    def test_with_real_certificates(self):
        """Two servers behind TLS, one of them not where its address points (.well-known) – and what is wrong with a certificate."""
        import datetime
        import socket
        import ssl
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
        now = datetime.datetime.now(datetime.timezone.utc)

        def certificate(name, signer=None, days=30):
            key = ec.generate_private_key(ec.SECP256R1())
            title = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
            by, by_key = signer or (None, key)
            ski = x509.SubjectKeyIdentifier.from_public_key(key.public_key())
            made = x509.CertificateBuilder().subject_name(title).issuer_name(by.subject if by else title).public_key(key.public_key()) \
                .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=60)).not_valid_after(now + datetime.timedelta(days=days)) \
                .add_extension(x509.BasicConstraints(ca=not by, path_length=None), True).add_extension(ski, False) \
                .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(by_key.public_key()), False)
            if by:
                made = made.add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), False)
            else:
                made = made.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
            return made.sign(by_key, hashes.SHA256()), key

        def pem(made):
            return made[0].public_bytes(serialization.Encoding.PEM) + made[1].private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        root, where, folder = certificate("Prüfstelle"), {}, tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)

        def serve(name, app, made):
            path = f"{folder.name}/{name}.pem"
            with open(path, "wb") as out:
                out.write(pem(made))
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(path)
            http_ = make_server("127.0.0.1", 0, lambda e, s: app(e, s), server_class=Threading, handler_class=Quiet)
            http_.socket = context.wrap_socket(http_.socket, server_side=True, do_handshake_on_connect=False)
            http_.handle_error = lambda *_: None          # whoever does not trust it hangs up
            threading.Thread(target=http_.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
            self.addCleanup(lambda: (http_.shutdown(), http_.server_close()))
            where[name] = http_.server_port

        def page(status, body, *headers):
            return lambda _e, start: (start(status, [("Content-Length", str(len(body))), *headers]), [body])[1]
        apps = {a: create_app(f"{folder.name}/{a}", address=a, federation={"LICHAT_VERBUND": "alle"}) for a in ("a.example", "b.example")}
        serve("a.example", apps["a.example"], certificate("a.example", root))
        serve("b.example", page("200 OK", b'{"fassung": 1, "server": "https://chat.b.example"}'), certificate("b.example", root))
        serve("chat.b.example", apps["b.example"], certificate("chat.b.example", root))
        serve("alt.example", apps["b.example"], certificate("alt.example", root, days=-1))
        serve("falsch.example", apps["b.example"], certificate("chat.b.example", root))
        serve("selbst.example", apps["b.example"], certificate("selbst.example"))
        serve("weiter.example", page("302 Found", b"", ("Location", "https://chat.b.example/")), certificate("weiter.example", root))
        real, look, names = socket.create_connection, socket.getaddrinfo, list(where)
        for app in apps.values():
            app.others.context.load_verify_locations(cadata=root[0].public_bytes(serialization.Encoding.PEM).decode())
        with mock.patch("socket.getaddrinfo", lambda host, *a, **k: look(host, *a, **k) if host == "127.0.0.1" else [
                (2, 1, 6, "", (f"1.1.1.{names.index(host)}", 443))]), \
                mock.patch("socket.create_connection", lambda to, *a: real(("127.0.0.1", where[names[int(to[0].rpartition(".")[2])]]), *a)):
            others = apps["a.example"].others
            self.assertEqual(others.call("b.example", "anfrageschluessel", {"name": "niemand"}), {"schluessel": apps["b.example"].others.nobody("niemand")})
            self.assertEqual(others.store.other_server("b.example")["ort"], "https://chat.b.example")
            self.assertEqual(apps["b.example"].others.call("a.example", "anfrageschluessel", {"name": "niemand"}), {"schluessel": others.nobody("niemand")})
            self.assertEqual(others.check("b.example"), (True, "b.example ist erreichbar unter https://chat.b.example."))
            self.assertTrue(apps["a.example"].others.check()[0] and apps["b.example"].others.check()[0], "as others see them")
            for address in ("alt.example", "falsch.example", "selbst.example"):
                with self.assertRaises(verbund.Unreachable, msg=address):
                    others.server(address)
                well, says = others.check(address)
                self.assertFalse(well)
                self.assertIn("Zertifikat ist ungültig", says, address)
            self.assertFalse(others.check("weiter.example")[0], "no redirects")
            others.store.db.execute("UPDATE andere_server SET schluessel = ? WHERE adresse = 'b.example'", (b64(bytes(32)),))
            self.assertIn("anderen Schlüssel", others.check("b.example")[1])
            self.assertIn("gesperrt", others.check("a b")[1])

    def test_for_the_operator(self):
        from lichat_server import admin
        with tempfile.TemporaryDirectory() as folder:
            def says(*argv, **settings):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = admin.main(list(argv), {"LICHAT_DATA": folder, **settings})
                return code, out.getvalue()
            self.assertEqual(says("verbund")[0], 1)
            self.assertEqual(says("unsinn")[0], 2)
            create_app(folder).store.remember_server("b.example", "https://b.example", "x", 0)
            on = {"LICHAT_VERBUND": "liste", "LICHAT_ADRESSE": "a.example", "LICHAT_VERBUND_SERVER": "c.example", "LICHAT_VERBUND_GESPERRT": "b.example"}
            code, text = says("verbund", **on)
            self.assertEqual(code, 0)
            for line in ("Adresse: a.example", "nur der Liste: c.example", "Gesperrt: b.example", "b.example: nichts wartet, nicht erlaubt"):
                self.assertIn(line, text)
            self.assertEqual(says("verbund-pruefen", "b.example", **on)[0], 1)
            self.assertEqual(says("server-vergessen", "b.example")[1], "vergessen\n")

    def test_where_a_server_is(self):
        with tempfile.TemporaryDirectory() as folder:
            others = create_app(folder, address="a.example", federation={"LICHAT_VERBUND": "alle"}).others
            key, asked, answers = b64(bytes(range(32))), [], {}

            def request(base, method, path, *rest, **more):
                asked.append(base + path)
                return answers.get(base + path, (404, b""))
            others._request = request
            about = lambda address: (200, json.dumps({"adresse": address, "schluessel": key}).encode())      # noqa: E731
            answers["https://b.example/v1/server"] = about("b.example")
            self.assertEqual(others.server("b.example"), ("https://b.example", key), "no .well-known: at the address itself")
            self.assertEqual(others.server("b.example"), ("https://b.example", key))
            self.assertEqual(len(asked), 2, "remembered")
            answers["https://c.example/.well-known/lichat"] = (200, b'{"fassung": 1, "server": "https://chat.c.example"}')
            answers["https://chat.c.example/v1/server"] = about("c.example")
            self.assertEqual(others.server("c.example")[0], "https://chat.c.example")
            for says in ((500, b""), (302, b""), (200, b"[]"), (200, b"{"), (200, b'{"server": "http://chat.d.example"}'), (200, b'{"server": "https://127.0.0.1"}')):
                answers["https://d.example/.well-known/lichat"] = says
                answers["https://d.example/v1/server"] = about("d.example")
                with self.assertRaises(verbund.Unreachable, msg=says):
                    others.server("d.example")
            answers["https://e.example/v1/server"] = about("b.example")
            with self.assertRaises(verbund.Unreachable, msg="a place that is somebody else's"):
                others.server("e.example")
            for address in ("a.example", "localhost", "127.0.0.1", "1.1.1.1", "127.0.0.1:80", "x/y.example", "A.example", ""):
                with self.assertRaises(verbund.Stranger, msg=address):
                    others.server(address)


if __name__ == "__main__":
    unittest.main()
