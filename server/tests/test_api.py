"""Tests of the step-1 server API, without network: requests go straight into the WSGI app.
Run:  cd server && python3 -m unittest discover -s tests -v"""

import concurrent.futures
import base64
import contextlib
import hashlib
import io
import json
import logging
import os
import pathlib
import runpy
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lichat_server.app import REQUEST_BYTES, create_app  # noqa: E402
from lichat_server.store import KEEP_UNFETCHED  # noqa: E402



def b64(data):
    return base64.b64encode(data).decode()


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = Clock()
        self.app = create_app(self.tmp.name, clock=self.clock, public="https://chat.example.org/")

    def tearDown(self):
        with self.app.purging:      # the hourly clean-up may still run beside the last request
            pass
        self.app.store.finish()
        self.app.store.db.close()
        self.tmp.cleanup()

    def call(self, method, path, body=None, token=None, ip="198.51.100.1", query=""):
        raw = json.dumps(body).encode() if body is not None else b""
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "CONTENT_LENGTH": str(len(raw)),
                   "wsgi.input": io.BytesIO(raw), "REMOTE_ADDR": ip, "QUERY_STRING": query}
        if token:
            environ["HTTP_AUTHORIZATION"] = "Bearer " + token
        result = {}

        def start(status, headers):
            result["status"] = int(status.split()[0])
            result["headers"] = dict(headers)
        data = b"".join(self.app(environ, start))
        return result["status"], json.loads(data)

    def raw(self, method, path, data=b"", token=None, length=None):
        path, _, query = path.partition("?")
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "CONTENT_LENGTH": str(len(data) if length is None else length),
                   "wsgi.input": io.BytesIO(data), "REMOTE_ADDR": "198.51.100.1", "QUERY_STRING": query}
        if token:
            environ["HTTP_AUTHORIZATION"] = "Bearer " + token
        result = {}

        def start(status, headers):
            result["status"] = int(status.split()[0])
            result["headers"] = dict(headers)
        body = b"".join(self.app(environ, start))
        return result["status"], result["headers"], body

    def account(self, name):
        invite = self.app.store.create_invite()
        status, data = self.call("POST", "/v1/register", {"invite": invite, "username": name,
                                                          "identity": b64(b"id-" + name.encode() * 8)})
        self.assertEqual(status, 200, data)
        return data["device"], data["token"]

    def test_an_account_goes_for_good(self):
        """Nothing on the server says any more that there was somebody of that name – and nobody gets it again (0dfe02d9)."""
        me, token = self.account("erika.mustermann")
        other, theirs = self.account("max.mustermann")
        second = self.app.store.add_device("erika.mustermann", "k" * 40)[1]
        store, one = self.app.store, self.entry(1, bytes(32), name=b"erika.mustermann")[0]
        self.assertEqual(self.call("POST", "/v1/geraeteliste", {"eintraege": [b64(one)]}, token=token)[0], 200)
        self.call("POST", "/v1/messages", {"to": [me], "blob": b64(b"noch einer")}, token=theirs)
        self.call("POST", "/v1/messages", {"to": [other], "blob": b64(b"ein Gruss")}, token=token)
        store.set_operator("erika.mustermann"), store.set_who_invites("alle")
        code = store.create_invite("von:erika.mustermann")
        for table, columns in {"pins": "'1', 'erika.mustermann', 2e9", "links": None, "zustellschluessel": "'p', 'erika.mustermann', NULL",
                               "anfrageschluessel": "'erika.mustermann', 's', 1", "anfragen_gesperrt": "'erika.mustermann', 'b.example'",
                               "anfragen": "'1', 'erika.mustermann', 'b.example', 'w', NULL, 2e9", "beitritte_offen": "'erika.mustermann'",
                               "beitritte": "'1', 'erika.mustermann', 'b.example', 'w', NULL, 2e9", "invite_used": "'c', 'n', 'erika.mustermann', 2e9",
                               "eingang": "NULL, 'anfrage', 'erika.mustermann', 'b.example', 'w', x'00', 2e9"}.items():
            if columns:
                store.db.execute(f"INSERT INTO {table} VALUES ({columns})")
        file = self.raw("PUT", "/v1/anhaenge", b"x" * 2000, token=token)[1]
        self.assertTrue(list((store.dir / "anhaenge").iterdir()), file)

        ask = lambda name, by: self.call("POST", "/v1/konto/loeschen", {"name": name} if name else {}, token=by)[0]
        self.assertEqual([ask(None, token), ask("max.mustermann", token), ask("erika.mustermann", None)], [400, 400, 401])
        self.assertEqual(ask("erika.mustermann", second), 200, "any of the devices may say so")
        self.assertEqual([self.call("GET", "/v1/messages", token=t)[0] for t in (token, second)], [401, 401])
        self.assertEqual(self.call("GET", "/v1/users/erika.mustermann/devices", token=theirs), self.call("GET", "/v1/users/niemand/devices", token=theirs))
        tables = [r[0] for r in store.db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        left = [(t, row) for t in tables for row in store.db.execute(f"SELECT * FROM {t}") if any("erika" in str(v) for v in row)]
        self.assertEqual(left, [])
        self.assertEqual(list((store.dir / "anhaenge").iterdir()), [])
        self.assertEqual(self.in_files("erika", me), [], "not in the write-ahead log either")
        self.assertEqual([m["blob"] for m in self.call("GET", "/v1/messages", token=theirs)[1]["messages"]], [b64(b"ein Gruss")], "what others have got stays theirs")

        with self.assertRaises(KeyError):
            store.register(code, "moritz", "k" * 40)
        with self.assertRaises(ValueError):
            store.register(store.create_invite(), "erika.mustermann", "k" * 40)
        self.assertEqual(store.free_names(["erika.mustermann", "erika.mustermann2"]), ["erika.mustermann2"])

    def in_files(self, *words):
        """The files of the database in which one of [words] can still be read."""
        return [p.name for p in pathlib.Path(self.tmp.name).glob("lichat.db*") if any(w.encode() in p.read_bytes() for w in words)]

    def test_a_removed_device_is_gone_from_the_files(self):
        store = self.app.store
        device, token = self.account("erika.mustermann")
        self.assertTrue(self.in_files(device))
        self.assertEqual(self.call("GET", "/v1/devices", token=token)[0], 200)
        reader = sqlite3.connect(store.path)                   # somebody reads just then: it does not fail, the hourly purge does it
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM devices").fetchall()
        begun = time.monotonic()
        self.assertTrue(store.remove_own_device("erika.mustermann", device))
        self.assertLess(time.monotonic() - begun, 5)
        self.assertTrue(self.in_files(device))
        reader.rollback()
        reader.close()
        store.purge()
        self.assertEqual(self.in_files(device), [])
        device = store.add_device("erika.mustermann", "k" * 40)[0]
        store.remove_device(device)
        self.assertEqual(self.in_files(device), [])

    def test_relay_access(self):
        """The way into the relay for calls (1ce3a760): only signed in, it runs out by itself and does not say who."""
        import hashlib
        import hmac
        _, token = self.account("erika.mustermann")
        self.assertEqual(self.call("POST", "/v1/anrufe/weiterleitung", {}, token=token)[0], 404)          # none there
        self.app.relay, self.app.relay_secret = "chat.example.org:3478", "g" * 32
        self.assertEqual(self.call("POST", "/v1/anrufe/weiterleitung", {})[0], 401)
        status, answer = self.call("POST", "/v1/anrufe/weiterleitung", {}, token=token)
        self.assertEqual((status, set(answer), answer["server"]), (200, {"server", "name", "wort"}, "chat.example.org:3478"))
        until, rest = answer["name"].split(":")
        self.assertTrue(12 * 3600 <= int(until) - self.clock.now <= 24 * 3600)
        again = lambda token: self.call("POST", "/v1/anrufe/weiterleitung", {}, token=token)[1]["name"]
        self.assertEqual(again(token), answer["name"], "the relay counts its places by name")
        self.assertNotEqual(again(self.account("max")[1]), answer["name"])
        self.assertRegex(rest, "^[0-9a-f]{16}$")
        self.assertEqual(answer["wort"], b64(hmac.new(b"g" * 32, answer["name"].encode(), hashlib.sha1).digest()))
        for _ in range(28):
            self.call("POST", "/v1/anrufe/weiterleitung", {}, token=token)
        self.assertEqual(self.call("POST", "/v1/anrufe/weiterleitung", {}, token=token)[0], 429)
        for bad in (("chat.example.org", "g" * 32), ("chat.example.org:3478", "kurz")):
            with self.assertRaises(SystemExit):
                create_app(self.tmp.name, relay=bad)

    # The signed list of devices ------------------------------------------------------------------

    @staticmethod
    def entry(number, before, name=b"erika", mark=b"1"):
        """An entry as core/src/geraete.rs writes it; the server does not look at the signature."""
        import hashlib
        body = bytes([1]) + number.to_bytes(4, "big") + before + bytes([len(name)]) + name + bytes([1]) + mark * 32 + mark * 32
        return body + bytes(64), hashlib.sha256(b"LiChat-Geraeteliste-1\n" + body).digest()

    def test_device_list_keeps_its_order(self):
        _, erika = self.account("erika")
        _, max_ = self.account("max")
        get = lambda query="", name="erika": self.call("GET", f"/v1/users/{name}/geraeteliste", token=max_, query=query)
        post = lambda *entries, token=erika: self.call("POST", "/v1/geraeteliste", {"eintraege": [b64(e) for e in entries]}, token=token)
        self.assertEqual(get(), (200, {"eintraege": [], "letzter": 0}))
        one, h1 = self.entry(1, bytes(32))
        two, h2 = self.entry(2, h1)
        three, h3 = self.entry(3, h2)
        self.assertEqual(post(two)[0], 409, "no beginning")
        self.assertEqual(post(one), (200, {"letzter": 1}))
        self.assertEqual(post(one), (200, {"letzter": 1}), "the answer had got lost")
        self.assertEqual(post(self.entry(1, bytes(32), mark=b"2")[0])[0], 409, "two at the same moment: the first counts")
        self.assertEqual(post(three)[0], 409, "a gap")
        self.assertEqual(post(self.entry(2, bytes(32))[0])[0], 409, "it does not follow")
        self.assertEqual(post(two, self.entry(3, h1)[0])[0], 409, "all or nothing")
        self.assertEqual(get()[1]["letzter"], 1)
        self.assertEqual(post(one, two, three), (200, {"letzter": 3}), "a server set back gets the missing ones")
        self.assertEqual(get("ab=2"), (200, {"eintraege": [b64(two), b64(three)], "letzter": 3}))
        self.assertEqual(get("ab=9"), (200, {"eintraege": [], "letzter": 3}))
        self.assertEqual(get(name="max")[1]["letzter"], 0, "everybody has their own")
        self.assertEqual(get("ab=-1")[0], 400)
        self.assertEqual(self.call("GET", "/v1/users/erika/geraeteliste")[0], 401)
        self.assertEqual(self.call("POST", "/v1/geraeteliste", {"eintraege": [b64(one)]})[0], 401)

    def test_device_list_takes_only_entries(self):
        _, erika = self.account("erika")
        for body in ({}, {"eintraege": []}, {"eintraege": "x"}, {"eintraege": [b64(b"x" * 200)]}, {"eintraege": [b64(b"\1" * 20)]},
                     {"eintraege": [7]}):
            self.assertEqual(self.call("POST", "/v1/geraeteliste", body, token=erika)[0], 400, body)
        self.assertEqual(self.call("POST", "/v1/geraeteliste", {"eintraege": [b64(bytes([1]) * 2501)]}, token=erika)[0], 413)
        last, entries = bytes(32), []
        for number in range(1, 206):
            entry, last = self.entry(number, last)
            entries.append(entry)
        for part in (entries[:200], entries[200:]):
            self.assertEqual(self.call("POST", "/v1/geraeteliste", {"eintraege": [b64(e) for e in part]}, token=erika)[0], 200)
        first = self.call("GET", "/v1/users/erika/geraeteliste", token=erika)[1]
        self.assertEqual((len(first["eintraege"]), first["letzter"]), (200, 205), "in parts")

    # Registration --------------------------------------------------------------------------------

    def open_link(self, secret):
        import hashlib
        status, opened = self.call("POST", "/v1/kopplung", {"nachweis": hashlib.sha256(secret.encode()).hexdigest()}, ip="198.51.100.9")
        self.assertEqual((status, opened.get("fassung")), (200, 2))
        return opened["code"]

    def linked(self, token, n):
        """→ the status at each of the steps that may refuse, and what is said."""
        secret, identity = "5e" * 32, b64(b"id%06d" % n * 5)
        code = self.call("POST", "/v1/kopplung", {"nachweis": hashlib.sha256(secret.encode()).hexdigest()}, ip=f"198.51.{n // 200}.{n % 200}")[1]["code"]
        status, said = self.call("POST", "/v1/kopplung/annehmen", {"code": code, "fassung": 2}, token=token)
        if status != 200:
            return status, said
        step = lambda name, body, token=None: self.call("POST", f"/v1/kopplung/{code}/{name}", body, token=token)
        step("festlegung", {"geheimnis": secret, "festlegung": "aa" * 32})
        step("zufall", {"zufall": "bb" * 32}, token)
        step("schluessel", {"geheimnis": secret, "identity": identity, "salz": "cc" * 32})
        status, said = step("bestaetigen", {"identity": identity}, token)
        return step("geraet", {"geheimnis": secret}) if status == 200 else (status, said)

    def test_so_many_devices(self):
        """323e61fa: 20 for a person, 10 new ones in a day. Back from a backup stands in for the old one and never fails for want of room."""
        first, erika = self.account("erika")
        for n in range(10):
            self.assertEqual(self.linked(erika, n)[0], 200)
        status, said = self.linked(erika, 10)
        self.assertEqual((status, said["error"]), (429, "Heute sind schon 10 Geräte dazugekommen. Versuche es morgen wieder."))
        self.clock.now += 86401
        for n in range(11, 20):
            self.assertEqual(self.linked(erika, n)[0], 200)
        status, said = self.linked(erika, 20)
        self.assertEqual((status, said["error"]), (409, "Mehr als 20 Geräte gehen nicht. Melde zuerst eines ab."))
        self.clock.now += 86401
        count = lambda: len(self.app.store.devices("erika"))
        back = lambda token, n: self.call("POST", "/v1/devices", {"identity": b64(b"zurueck%d" % n * 5)}, token=token)
        status, new = back(erika, 1)
        self.assertEqual((status, count()), (200, 21))
        self.assertEqual(back(new["token"], 2)[0], 409, "not one after the other")
        status, again = back(erika, 3)
        self.assertEqual((status, count()), (200, 21), "broken off and begun anew")
        self.assertEqual(self.call("DELETE", "/v1/devices/me", token=erika)[0], 200)
        self.assertEqual(count(), 20)
        self.assertEqual(back(again["token"], 4)[0], 200, "later that one comes back as well")

    def test_whoever_has_more_keeps_them(self):
        _, erika = self.account("erika")
        for n in range(25):
            self.app.store.add_device("erika", b"alt%d" % n)
        status, new = self.call("POST", "/v1/devices", {"identity": b64(b"zurueck" * 5)}, token=erika)
        self.assertEqual((status, len(self.app.store.devices("erika"))), (200, 27))
        self.assertEqual(self.linked(erika, 1)[0], 409)

    def test_so_much_sent(self):
        """Counted by the devices it goes to and their bytes, for all devices of a person together; it says how long to wait."""
        from lichat_server.app import Budget
        budget = self.app.send_budget = Budget((10, 1000), 600, self.clock)
        first, erika = self.account("erika")
        second, other = self.app.store.add_device("erika", b"zweites")
        _, bernd = self.account("bernd")
        many = [self.app.store.add_device("bernd", b"b%d" % n)[0] for n in range(12)]
        send = lambda token, to, size=10: self.call("POST", "/v1/messages", {"to": to, "blob": b64(b"x" * size)}, token=token)
        self.assertEqual(send(erika, many[:4] * 3)[0], 200)            # four, each once
        self.clock.now += 100
        status, said = send(erika, many)
        self.assertEqual((status, len(said["delivered"])), (200, 12), "something was left: whole")
        for token in (erika, other):
            status, said = send(token, many[:1])
            self.assertEqual((status, said["warten"]), (429, 600))
        self.assertEqual(send(bernd, [first])[0], 200, "nobody else's matter")
        self.assertEqual([len(self.app.store.fetch(d)) for d in many[3:5]], [2, 1], "nothing of what was refused")
        self.clock.now += 600
        self.assertEqual(send(other, many[:1], 2000)[0], 200)
        self.clock.now += 5
        self.assertEqual(send(erika, many[:1])[1]["warten"], 595, "the bytes")
        self.clock.now += 700
        budget.take("bernd", 1, 1)
        self.assertEqual(set(budget.events), {"bernd"}, "nothing is remembered longer")

    def test_a_device_elsewhere_gets_it_once(self):
        part = {"adresse": "b.example", "schluessel": "aa" * 32, "to": ["0" * 16, "1" * 16, "0" * 16]}
        self.assertEqual(self.app.check_away([part, {**part, "schluessel": "bb" * 32}, {**part, "adresse": "c.example", "to": ["0" * 16]}]),
                         [{**part, "to": ["0" * 16, "1" * 16]}, {**part, "adresse": "c.example", "to": ["0" * 16]}])

    def test_link_rejected_and_old_apps(self):
        """6c9e0340: „Nicht verbinden“ takes the code away; an app from before never links without the confirmation; a
        database with the old table keeps everything else."""
        _, erika = self.account("erika")
        _, bernd = self.account("bernd")
        code = self.open_link("5e" * 32)
        self.assertEqual(self.call("POST", "/v1/kopplung", {}, ip="198.51.100.9")[0], 426)
        status, answer = self.call("POST", "/v1/kopplung/annehmen", {"code": code}, token=erika)
        self.assertEqual(status, 426)
        self.assertIn("aktualisieren", answer["error"])
        self.assertEqual(self.call("GET", f"/v1/kopplung/{code}"), (200, {"fassung": 2}), "nicht angenommen")
        self.call("POST", "/v1/kopplung/annehmen", {"code": code, "fassung": 2}, token=erika)
        self.assertEqual(self.call("POST", f"/v1/kopplung/{code}/ablehnen", {}, token=bernd)[1], {"ok": False})
        self.assertEqual(self.call("POST", f"/v1/kopplung/{code}/ablehnen", {}, token=erika)[1], {"ok": True})
        self.assertEqual(self.call("GET", f"/v1/kopplung/{code}")[0], 404)
        db = self.app.store.db
        db.execute("DROP TABLE links")
        db.execute("CREATE TABLE links (code TEXT PRIMARY KEY, username TEXT, device TEXT, expires REAL NOT NULL)")
        again = type(self.app.store)(self.app.store.dir, self.clock)
        self.assertTrue(again.link_open("aa" * 32))
        self.assertEqual(len(again.devices("erika")), 1)

    def test_link_a_second_device(self):
        """Card da5cbfcb: the new device opens a code, an existing device accepts it, the new one signs in – once, in time,
        with its own key; then it is in the directory with its name, can be claimed alone and signed out from the other."""
        anna_device, erika = self.account("erika")
        _, bernd = self.account("bernd")
        secret, identity = "5e" * 32, b64(b"neu" * 12)
        code = self.open_link(secret)
        step = lambda name, body, token=None: self.call("POST", f"/v1/kopplung/{code}/{name}", body, token=token)[0]
        state = lambda: self.call("GET", f"/v1/kopplung/{code}")[1]
        self.assertEqual(state(), {"fassung": 2})
        self.assertEqual(step("geraet", {"geheimnis": secret}), 409, "erst annehmen")
        self.assertEqual(step("festlegung", {"geheimnis": secret, "festlegung": "aa" * 32}), 409, "erst annehmen")
        self.assertEqual(self.call("POST", "/v1/kopplung/annehmen", {"code": code.lower().replace("-", ""), "fassung": 2}, token=erika)[0], 200)
        self.assertEqual(self.call("POST", "/v1/kopplung/annehmen", {"code": code, "fassung": 2}, token=bernd)[0], 404, "schon vergeben")
        self.assertEqual(state(), {"fassung": 2, "username": "erika"})
        # each step in its order, once, and only by the one it belongs to
        self.assertEqual(step("zufall", {"zufall": "bb" * 32}, erika), 409, "erst die Festlegung")
        self.assertEqual(step("festlegung", {"geheimnis": "00" * 32, "festlegung": "aa" * 32}), 409, "nur das Gerät mit dem Geheimnis")
        self.assertEqual(step("festlegung", {"geheimnis": secret, "festlegung": "aa" * 32}), 200)
        self.assertEqual(step("festlegung", {"geheimnis": secret, "festlegung": "ab" * 32}), 409, "steht fest")
        self.assertEqual(step("schluessel", {"geheimnis": secret, "identity": identity, "salz": "cc" * 32}), 409, "erst der Zufall")
        self.assertEqual(step("zufall", {"zufall": "bb" * 32}, bernd), 409, "nur das annehmende Gerät")
        self.assertEqual(step("zufall", {"zufall": "bb" * 32}, erika), 200)
        self.assertEqual(step("zufall", {"zufall": "b0" * 32}, erika), 409, "einmal")
        self.assertEqual(step("schluessel", {"geheimnis": "00" * 32, "identity": identity, "salz": "cc" * 32}), 409)
        self.assertEqual(step("schluessel", {"geheimnis": secret, "identity": identity, "salz": "cc" * 32}), 200)
        self.assertEqual(step("geraet", {"geheimnis": secret}), 409, "erst bestätigen")
        self.assertEqual(step("bestaetigen", {"identity": identity}, bernd), 409)
        self.assertEqual(step("bestaetigen", {"identity": b64(b"xyz" * 12)}, erika), 409, "nur der verglichene Schlüssel")
        self.assertEqual(step("bestaetigen", {"identity": identity}, erika), 200)
        # 6c9e0340: who only knows the code does not get in before the real device
        self.assertEqual(step("geraet", {"geheimnis": "00" * 32}), 409, "nur das Gerät mit dem Geheimnis")
        self.assertEqual(step("geraet", {"identity": b64(b"boese" * 8)}), 426, "alte Fassung")
        self.assertEqual(len(self.call("GET", "/v1/devices", token=erika)[1]["devices"]), 1)
        self.assertNotIn(secret, str(state()))
        status, signed = self.call("POST", f"/v1/kopplung/{code}/geraet", {"geheimnis": secret, "name": "Erika Laptop"})
        self.assertEqual(status, 200)
        self.assertEqual(signed["username"], "erika")
        self.assertEqual(step("geraet", {"geheimnis": secret}), 409, "nur einmal")
        self.assertEqual(step("ablehnen", {}, erika), 200)
        self.assertNotIn("device", state(), "erst mit Schlüsselpaketen aufnehmbar")
        self.call("PUT", "/v1/key-packages/last-resort", {"key_package": b64(b"lr")}, token=signed["token"])
        self.assertEqual(state()["device"], signed["device"], "angemeldet bleibt angemeldet")
        directory = self.call("GET", "/v1/users/erika", token=bernd)[1]["devices"]
        self.assertEqual([d["device"] for d in directory], [anna_device, signed["device"]])
        own = self.call("GET", "/v1/devices", token=erika)[1]["devices"]
        self.assertEqual([d["device"] for d in own], [anna_device, signed["device"]])
        # Michelle: no device name in plain text on the server – not in the answers, not in the database
        dump = "\n".join(self.app.store.db.iterdump())
        self.assertNotIn("Erika Laptop", dump)
        # claim only the new device's package
        self.call("POST", "/v1/key-packages", {"key_packages": [b64(b"kp-neu")]}, token=signed["token"])
        self.call("POST", "/v1/key-packages", {"key_packages": [b64(b"kp-alt")]}, token=erika)
        claimed = self.call("POST", "/v1/key-packages/erika", {"device": signed["device"]}, token=erika)[1]["key_packages"]
        self.assertEqual([c["device"] for c in claimed], [signed["device"]])
        # sign it out from the first device; not someone else's, not oneself this way
        self.assertEqual(self.call("DELETE", f"/v1/devices/{signed['device']}", token=bernd)[0], 404)
        self.assertEqual(self.call("DELETE", f"/v1/devices/{anna_device}", token=erika)[0], 400)
        self.call("POST", "/v1/messages", {"to": [signed["device"]], "blob": b64(b"M" + b"x" * 40)}, token=bernd)
        self.call("PUT", "/v1/key-packages/last-resort", {"key_package": b64(b"lr")}, token=signed["token"])
        self.assertEqual(self.call("DELETE", f"/v1/devices/{signed['device']}", token=erika)[0], 200)
        # Michelle: everything of the signed-out device is gone at once – mailbox, key packages, last resort
        for table in ("messages", "key_packages", "last_resort"):
            self.assertEqual(self.app.store.db.execute(f"SELECT COUNT(*) FROM {table} WHERE device = ?", (signed["device"],)).fetchone()[0], 0, table)
        self.assertEqual(self.call("GET", "/v1/messages", token=signed["token"])[0], 401)
        # expiry and guessing
        late = self.open_link(secret)
        self.clock.now += 11 * 60
        self.assertEqual(self.call("POST", "/v1/kopplung/annehmen", {"code": late, "fassung": 2}, token=erika)[0], 404)
        self.assertEqual(self.call("GET", f"/v1/kopplung/{late}")[0], 404)
        statuses = [self.call("POST", "/v1/kopplung/annehmen", {"code": f"AAAA-AA{i:02d}", "fassung": 2}, token=erika)[0] for i in range(12)]
        self.assertEqual(statuses[-1], 429)

    def test_register_needs_a_valid_single_use_invite(self):
        status, _ = self.call("POST", "/v1/register", {"invite": "falsch", "username": "erika",
                                                       "identity": b64(b"x" * 32)})
        self.assertEqual(status, 403)
        invite = self.app.store.create_invite()
        body = {"invite": invite, "username": "erika", "identity": b64(b"x" * 32)}
        self.assertEqual(self.call("POST", "/v1/register", body)[0], 200)
        body["username"] = "bernd"
        self.assertEqual(self.call("POST", "/v1/register", body)[0], 403, "Einladung nur einmal")

    def test_expired_invite_and_taken_name(self):
        invite = self.app.store.create_invite(days=1)
        self.clock.now += 2 * 86400
        self.assertEqual(self.call("POST", "/v1/register", {"invite": invite, "username": "erika",
                                                            "identity": b64(b"x" * 32)})[0], 403)
        self.account("erika")
        invite = self.app.store.create_invite()
        self.assertEqual(self.call("POST", "/v1/register", {"invite": invite, "username": "erika",
                                                            "identity": b64(b"y" * 32)})[0], 409)

    def test_username_rules_and_no_phone_number(self):
        for name in ["A", "Erika", "erika bernd", "+491701234567", "x" * 33]:
            invite = self.app.store.create_invite()
            status, _ = self.call("POST", "/v1/register", {"invite": invite, "username": name,
                                                           "identity": b64(b"x" * 32)})
            self.assertEqual(status, 400, name)

    def test_invite_codes_are_easy_to_type(self):
        """Olaf 09.10.: „I“ or „l“? Codes without I, L, O, 0, 1, in groups of four; case, spaces and dashes do not matter."""
        code = self.app.store.create_invite()
        self.assertRegex(code, r"^[A-HJKMNP-Z2-9]{4}(-[A-HJKMNP-Z2-9]{4}){3}$")
        typed = code.replace("-", " ").lower()
        status, data = self.call("POST", "/v1/register", {"invite": typed, "username": "otto", "identity": b64(b"x" * 32)})
        self.assertEqual(status, 200, data)

    def test_taken_name_keeps_the_invite(self):
        self.account("otto")
        code = self.app.store.create_invite()
        status, _ = self.call("POST", "/v1/register", {"invite": code, "username": "otto", "identity": b64(b"x" * 32)})
        self.assertEqual(status, 409)
        status, _ = self.call("POST", "/v1/register", {"invite": code, "username": "erika.mustermann", "identity": b64(b"x" * 32)})
        self.assertEqual(status, 200, "die Einladung gilt nach einem vergebenen Namen noch")

    def test_renewed_token_voids_the_old_one(self):
        """The old one counts until the new one was used: whoever never got the answer is not locked out."""
        _, old = self.account("erika")
        lost = self.call("POST", "/v1/devices/me/token", {}, token=old)[1]["token"]
        self.assertEqual(self.call("GET", "/v1/messages", token=old)[0], 200, "die Antwort kam nie an")
        status, data = self.call("POST", "/v1/devices/me/token", {}, token=old)
        self.assertEqual(status, 200)
        self.assertEqual(self.call("GET", "/v1/messages", token=lost)[0], 401, "nur der letzte zählt")
        self.assertEqual(self.call("GET", "/v1/messages", token=data["token"])[0], 200)
        self.assertEqual(self.call("GET", "/v1/messages", token=old)[0], 401, "die alte Kopie gilt nicht mehr")
        self.assertEqual(self.call("GET", "/v1/messages", token=data["token"])[0], 200)
        _, other = self.account("bernd")
        self.assertEqual(self.call("GET", "/v1/messages", token=other)[0], 200)

    def test_renewed_token_used_by_many_at_once(self):
        """Michelle: a few of a hundred were turned away while the first of them made the new one the only one."""
        device, _ = self.account("erika")
        with concurrent.futures.ThreadPoolExecutor(8) as many:
            for _ in range(150):
                fresh, start = self.app.store.renew_token(device), threading.Barrier(8)
                self.assertNotIn(None, list(many.map(lambda _: (start.wait(), self.app.store.device_for_token(fresh))[1], range(8))))

    def test_taken_name_comes_with_free_suggestions(self):
        """ebc3d629: free alternatives – from the real name first; never without a valid invitation."""
        self.account("erika")
        self.account("erika.mueller")
        status, data = self.call("POST", "/v1/register", {"invite": "falsch", "username": "erika", "identity": b64(b"x" * 32)})
        self.assertEqual((status, data.get("vorschlaege")), (403, None), "ohne gültige Einladung nichts")
        code = self.app.store.create_invite()
        status, data = self.call("POST", "/v1/register", {"invite": code, "username": "erika", "vorname": "Erika", "nachname": "Müller",
                                                          "identity": b64(b"x" * 32)})
        self.assertEqual(status, 409)
        self.assertEqual(data["vorschlaege"], ["erika.m", "e.mueller", "erikamueller"])
        status, data = self.call("POST", "/v1/register", {"invite": code, "username": "erika", "identity": b64(b"x" * 32)})
        self.assertEqual(data["vorschlaege"][:2], ["erika2", "erika3"])
        status, _ = self.call("POST", "/v1/register", {"invite": code, "username": data["vorschlaege"][0], "identity": b64(b"x" * 32)})
        self.assertEqual(status, 200, "ein Vorschlag ist wirklich frei")

    # Order of group changes (5f2fec5e) -----------------------------------------------------------

    def turn(self, token, epoch, access, following, change, path="", name="ab" * 32):
        import hashlib
        return self.call("POST", f"/v1/ordnung/{name}{path}", {
            "epoche": epoch, "zugang": access * 32, "naechster": hashlib.sha256(bytes.fromhex(following * 32)).hexdigest(),
            "aenderung": b64(change)}, token=token)

    def test_only_the_first_change_of_an_epoch_counts(self):
        (_, max_), (_, erika) = self.account("max"), self.account("erika")
        self.assertEqual(self.turn(max_, 4, "04", "05", b"max")[1], {"dran": True, "aenderung": None})
        self.assertEqual(self.turn(max_, 4, "04", "05", b"max")[1]["dran"], True, "die Antwort ging verloren: noch einmal gefragt")
        self.assertEqual(self.turn(erika, 4, "04", "15", b"erika")[1], {"dran": False, "aenderung": b64(b"max")})
        self.assertEqual(self.turn(erika, 5, "05", "06", b"erika")[1]["dran"], True)
        self.assertEqual(self.turn(max_, 4, "04", "00", b"-", "/nachholen")[1], {"aenderung": b64(b"max")}, "wer etwas verpasst hat")
        self.assertEqual(self.turn(max_, 6, "06", "00", b"-", "/nachholen")[1], {"aenderung": None})
        self.assertEqual(self.turn(max_, 4, "04", "05", b"x", name="cd" * 32)[1]["dran"], True, "eine andere Gruppe")

    def test_only_from_inside_the_epoch(self):
        _, token = self.account("max")
        self.turn(token, 4, "04", "05", b"max")
        self.assertEqual(self.turn(token, 5, "04", "06", b"entfernt")[0], 403)      # knows the old access, not the next one
        self.assertEqual(self.turn(token, 4, "99", "05", b"-", "/nachholen")[1], {"aenderung": None})
        # an epoch nobody opened, taken ahead by a stranger: the change before it puts that right
        self.assertEqual(self.turn(token, 6, "99", "98", b"fremd")[1]["dran"], True)
        self.assertEqual(self.turn(token, 5, "05", "06", b"max")[1]["dran"], True)
        self.assertEqual(self.turn(token, 6, "06", "07", b"max")[1]["dran"], True)
        self.assertEqual(self.turn(None, 6, "06", "07", b"max")[0], 401)
        for body in ({}, {"epoche": True, "zugang": "00" * 32}, {"epoche": -1, "zugang": "00" * 32}, {"epoche": 1, "zugang": "x"}):
            self.assertEqual(self.call("POST", "/v1/ordnung/" + "ab" * 32, body, token=token)[0], 400)

    def test_two_at_the_same_moment(self):
        import threading
        tokens = [self.account(n)[1] for n in ("max", "erika", "paul", "carla")]
        for epoch in range(10):
            answers, start = [], threading.Barrier(4)

            def ask(token, me):
                start.wait()
                answers.append((me, self.turn(token, epoch, f"{epoch:02d}", f"{epoch + 1:02d}", me)[1]))
            threads = [threading.Thread(target=ask, args=(t, b"%d" % i)) for i, t in enumerate(tokens)]
            [t.start() for t in threads], [t.join() for t in threads]
            first = [me for me, answer in answers if answer["dran"]]
            self.assertEqual(len(first), 1)
            self.assertEqual({a["aenderung"] for _, a in answers if not a["dran"]}, {b64(first[0])})

    def test_the_list_forgets(self):
        _, token = self.account("max")
        self.turn(token, 4, "04", "05", b"max")
        self.clock.now += 31 * 86400
        self.app.store.purge()
        self.assertEqual(self.turn(token, 4, "04", "05", b"-", "/nachholen")[1], {"aenderung": None})
        self.assertEqual(self.turn(token, 5, "04", "06", b"entfernt")[0], 403, "wer als Nächstes ändern darf, bleibt stehen")

    def test_contact_pin_once_and_short_lived(self):
        _, erika = self.account("erika")
        _, bernd = self.account("bernd")
        pin = self.call("POST", "/v1/pins", {}, token=erika)[1]["pin"]
        self.assertRegex(pin, r"^[A-HJKMNP-Z2-9]{4}-[A-HJKMNP-Z2-9]{4}$")
        self.assertEqual(self.call("POST", "/v1/pins/einloesen", {"pin": pin.lower().replace("-", " ")}, token=bernd)[1], {"username": "erika"})
        self.assertEqual(self.call("POST", "/v1/pins/einloesen", {"pin": pin}, token=bernd)[0], 404, "nur einmal")
        late = self.call("POST", "/v1/pins", {}, token=erika)[1]["pin"]
        self.clock.now += 601
        self.assertEqual(self.call("POST", "/v1/pins/einloesen", {"pin": late}, token=bernd)[0], 404, "nach 10 Minuten weg")
        statuses = [self.call("POST", "/v1/pins/einloesen", {"pin": "AAAA-AAAA"}, token=bernd)[0] for _ in range(12)]
        self.assertIn(429, statuses, "Fehlversuche gebremst")

    def test_no_access_log(self):
        """75a84fd9: paths hold user names and codes – nothing writes them down, not even when something breaks."""
        root = os.path.join(os.path.dirname(__file__), "..", "..")
        with open(os.path.join(root, "deploy", "Dockerfile")) as f:
            docker = f.read()
        self.assertNotIn("access-log", docker)
        self.assertIn("gunicorn.conf.py", docker)
        settings = runpy.run_path(os.path.join(root, "server", "gunicorn.conf.py"))
        self.assertIsNone(settings["accesslog"])
        try:
            raise KeyError("erika.geheim")
        except KeyError:
            record = logging.LogRecord("gunicorn.error", 40, "", 0, "Error handling request %s", ("/v1/users/erika.geheim",), sys.exc_info())
        settings["Nameless"]().filter(record)
        told = logging.Formatter().format(record)
        self.assertIn("KeyError", told)
        self.assertNotIn("erika.geheim", told)
        erika = self.account("erika")[1]

        def broken(*_, **__):
            raise RuntimeError("erika.geheim")
        self.app.store.device_for_token, out = broken, io.StringIO()
        with contextlib.redirect_stderr(out):
            self.assertEqual(self.call("GET", "/v1/users/erika.geheim", token=erika)[0], 500)
        self.assertIn("GET /v1/users/<", out.getvalue())
        self.assertIn("RuntimeError", out.getvalue())
        self.assertNotIn("erika.geheim", out.getvalue())

    def test_people_invite_by_qr_code(self):
        """Olaf 10.10.: someone already here makes an invitation (QR code: server + code); the new person only chooses a
        name and learns who invited them. At most 5 open per person, valid 7 days; strangers cannot make any."""
        self.app.store.set_who_invites("alle")
        erika = self.account("erika")[1]
        self.assertEqual(self.call("POST", "/v1/einladungen", {})[0], 401)
        status, made = self.call("POST", "/v1/einladungen", {}, token=erika)
        self.assertEqual(status, 200)
        self.assertEqual(made["link"], "https://chat.example.org/e/" + made["code"])
        status, data = self.call("POST", "/v1/register", {"invite": made["code"], "username": "tante.erna", "identity": b64(b"e" * 32)})
        self.assertEqual((status, data.get("von")), (200, "erika"))
        for _ in range(5):
            self.assertEqual(self.call("POST", "/v1/einladungen", {}, token=erika)[0], 200)
        self.assertEqual(self.call("POST", "/v1/einladungen", {}, token=erika)[0], 429, "höchstens 5 offen")
        self.clock.now += 8 * 86400
        self.assertEqual(self.call("POST", "/v1/einladungen", {}, token=erika)[0], 200, "abgelaufene zählen nicht")
        admin = self.app.store.create_invite()
        self.assertNotIn("von", self.call("POST", "/v1/register", {"invite": admin, "username": "otto", "identity": b64(b"o" * 32)})[1])

    def test_without_its_own_address_no_invitation(self):
        """Michelle 28.12.: without LICHAT_OEFFENTLICH the links led to somebody else's server."""
        self.app.store.set_who_invites("alle")
        from lichat_server import admin
        code, erika = self.app.store.create_invite(), self.account("erika")[1]
        self.app = create_app(self.tmp.name, clock=self.clock, public="")
        for method, path, body in (("POST", "/v1/einladungen", {}), ("POST", "/v1/einladungen", {"ton": True}), ("GET", "/e/" + code, None)):
            status, said = self.call(method, path, body, token=erika)
            self.assertEqual((status, "LICHAT_OEFFENTLICH" in said["error"]), (503, True), path)
        self.assertEqual(self.app.store.open_invites("von:erika"), 0)
        for public, told in (("", "LICHAT_OEFFENTLICH fehlt"), ("https://chat.example.org/", "https://chat.example.org/e/")):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(admin.main(["invite", "für Erika"], {"LICHAT_DATA": self.tmp.name, "LICHAT_OEFFENTLICH": public}), 0)
            self.assertIn(told, err.getvalue())
            self.assertRegex(out.getvalue(), r"^[A-Z0-9-]+\n$")
        for path in ("server/lichat_server/app.py", "server/lichat_server/admin.py"):
            text = (pathlib.Path(__file__).resolve().parents[2] / path).read_text()
            self.assertEqual(text.count("lisoftware"), text.count('"https://lisoftware.de/lichat/"'))          # only where LiChat itself is to be had

    def admin(self, *argv):
        from lichat_server import admin
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = admin.main(list(argv), {"LICHAT_DATA": self.tmp.name, "LICHAT_OEFFENTLICH": "https://chat.example.org"})
        return code, out.getvalue().strip(), err.getvalue().strip()

    def test_only_the_operator_invites(self):
        """3f187e40: new servers start closed; the operator is chosen at the server, not simply the first; past the app it is the same."""
        code, invite, link = self.admin("betreiber-einladung")
        self.assertEqual((code, link), (0, f"https://chat.example.org/e/{invite}"))
        invite = self.app.store.create_operator_invite()      # by the clock of this test
        erika = self.account("erika")[1]                       # first, and still not the operator
        status, max_ = self.call("POST", "/v1/register", {"invite": invite, "username": "max", "identity": b64(b"x" * 32)})
        self.assertEqual((status, self.app.store.operators()), (200, ["max"]))
        max_ = max_["token"]
        for body in ({}, {"ton": True}):
            status, said = self.call("POST", "/v1/einladungen", body, token=erika)
            self.assertEqual((status, said["grund"]), (403, "betreiber"))
        self.assertEqual(self.call("GET", "/v1/einladungen", token=erika)[1], {"wer": "betreiber", "darf": False, "betreiber": ["max"], "ich": False})
        self.assertEqual(self.call("GET", "/v1/einladungen")[0], 401)
        self.assertEqual(self.call("PUT", "/v1/einladungen", {"wer": "alle"}, token=erika)[0], 403)
        self.assertEqual(self.call("PUT", "/v1/einladungen", {"wer": "alle"}, token=max_)[1], {"beendet": 0})
        theirs = self.call("POST", "/v1/einladungen", {}, token=erika)[1]["code"]
        mine, admins = self.call("POST", "/v1/einladungen", {}, token=max_)[1]["code"], self.app.store.create_invite("für Erika")
        self.assertEqual(self.call("GET", "/v1/einladungen", token=max_)[1]["offen"], 1)
        self.assertEqual(self.call("PUT", "/v1/einladungen", {"wer": "nur ich"}, token=max_)[0], 400)
        self.assertEqual(self.call("PUT", "/v1/einladungen", {"wer": "betreiber"}, token=max_)[1], {"beendet": 1})
        for number, (code, status) in enumerate(((theirs, 403), (mine, 200), (admins, 200))):
            self.assertEqual(self.call("POST", "/v1/register", {"invite": code, "username": f"neu{number}", "identity": b64(b"x" * 32)})[0], status)
        self.assertEqual(self.app.store.operators(), ["max"])
        self.assertEqual(self.admin("betreiber", "niemand")[0], 1)
        self.assertEqual(self.admin("betreiber", "Erika")[0], 0)
        self.assertEqual(self.admin("betreiber")[1], "erika\nmax")
        self.assertEqual(self.admin("betreiber-entfernen", "max")[0], 0)
        self.assertEqual(self.call("POST", "/v1/einladungen", {}, token=max_)[0], 403)
        self.assertEqual(self.admin("einladen", "alle")[0], 0)
        self.assertEqual(self.admin("einladen")[1], "alle")

    def test_a_server_with_people_stays_as_it_was(self):
        self.account("erika")
        self.app.store.db.execute("DROP TABLE einstellungen")          # from before
        for _ in range(2):
            self.app = create_app(self.tmp.name, clock=self.clock, public="https://chat.example.org")
            self.assertEqual(self.app.store.who_invites(), "alle")

    def test_expired_is_said(self):
        late = self.app.store.create_operator_invite()
        self.clock.now += 86400 + 1
        self.app.store.purge()
        ask = lambda code: self.call("POST", "/v1/register", {"invite": code, "username": "max", "identity": b64(b"x" * 32)})
        self.assertEqual((ask(late)[0], ask(late.lower())[1]["grund"]), (403, "abgelaufen"))
        wrong = ask("ABCD-EFGH-JKMN-PQRS")[1]
        self.assertNotIn("grund", wrong)
        self.assertTrue(wrong["error"].startswith("Diese Einladung gilt nicht.") and wrong["error"].endswith("."), wrong)       # a whole sentence: the apps show it as it is
        self.clock.now += KEEP_UNFETCHED
        self.app.store.purge()
        self.assertNotIn("grund", ask(late)[1])
        self.assertEqual(self.app.store.db.execute("SELECT COUNT(*) FROM betreiber_einladung").fetchone()[0], 0)

    def test_the_real_version_only_for_the_operator(self):
        from lichat_server import RELEASE
        apps = (pathlib.Path(__file__).resolve().parents[2] / "linux/lichat/__init__.py").read_text()
        self.assertIn(f'VERSION = "{RELEASE}"', apps)
        self.assertEqual(self.admin("fassung")[1], RELEASE)
        self.assertEqual(self.call("GET", "/v1/health")[1]["version"], "1.0.0")

    def test_played_invitation(self):
        """327fac86: everybody in the room hears it – ten minutes, once, and only its maker sees who signed up."""
        self.app.store.set_who_invites("alle")
        erika, bernd = self.account("erika")[1], self.account("bernd")[1]
        made = self.call("POST", "/v1/einladungen", {"ton": True}, token=erika)[1]
        self.assertEqual(made["gueltig"], 600)
        path = "/v1/einladungen/" + made["code"]
        self.assertEqual(self.call("GET", path, token=erika), (200, {}))
        self.assertEqual(self.call("GET", path, token=bernd)[0], 404)
        self.assertEqual(self.call("GET", path)[0], 401)
        entry = {"invite": made["code"].replace("-", "").lower(), "username": "erika.mustermann", "identity": b64(b"e" * 32)}
        self.assertEqual(self.call("POST", "/v1/register", entry)[1].get("von"), "erika")
        self.assertEqual(self.call("GET", path, token=erika), (200, {"angemeldet": "erika.mustermann"}))
        self.assertEqual(self.call("GET", path, token=bernd)[0], 404)
        self.assertNotEqual(self.call("POST", "/v1/register", {**entry, "username": "zweite"})[0], 200, "nur einmal")
        self.clock.now += 3601
        self.assertEqual(self.call("GET", path, token=erika)[0], 404, "nach einer Stunde vergessen")
        late = self.call("POST", "/v1/einladungen", {"ton": True}, token=erika)[1]["code"]
        self.clock.now += 601
        self.assertNotEqual(self.call("POST", "/v1/register", {**entry, "invite": late, "username": "dritte"})[0], 200, "nach 10 Minuten weg")
        week = self.call("POST", "/v1/einladungen", {}, token=erika)[1]
        self.assertEqual(week["gueltig"], 7 * 86400)
        self.assertEqual(self.call("GET", "/v1/einladungen/" + week["code"], token=erika)[0], 404, "nur für gespielte")

    def test_invite_page_has_link_qr_and_code(self):
        code = self.app.store.create_invite()
        environ = {"REQUEST_METHOD": "GET", "PATH_INFO": f"/e/{code.lower()}", "CONTENT_LENGTH": "0", "wsgi.input": io.BytesIO(b""),
                   "REMOTE_ADDR": "198.51.100.1", "QUERY_STRING": ""}
        result = {}
        page = b"".join(self.app(environ, lambda status, headers: result.update(status=status, headers=dict(headers)))).decode()
        self.assertTrue(result["status"].startswith("200"))
        self.assertIn(f"code={code}", page)
        self.assertIn("data:image/svg+xml", page)
        self.assertIn("default-src 'none'", result["headers"]["Content-Security-Policy"])
        self.assertNotIn("<script", page)
        self.assertIn('href="https://lisoftware.de/lichat/"', page)          # most who get a link have no LiChat yet
        self.assertIn("prefers-color-scheme:dark", page)
        self.assertEqual(result["headers"]["Referrer-Policy"], "no-referrer")          # the code stays out of what the other page is told

    def test_group_page(self):
        result = {}
        page = b"".join(self.app({"REQUEST_METHOD": "GET", "PATH_INFO": "/g", "CONTENT_LENGTH": "0", "wsgi.input": io.BytesIO(b""), "REMOTE_ADDR": "198.51.100.1",
                                  "QUERY_STRING": ""}, lambda status, headers: result.update(status=status, headers=dict(headers)))).decode()
        self.assertTrue(result["status"].startswith("200"))
        script = page[page.index("<script>") + 8:page.index("</script>")]
        allowed = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertTrue(result["headers"]["Content-Security-Policy"].endswith(f"; script-src 'sha256-{allowed}'"), "only this one, and nothing is loaded or sent")
        self.assertIn("Du brauchst dafür LiChat und ein Konto.", page)          # 3f42b407
        self.assertEqual((page.count("<script"), "fetch" in script, "{" + "{" in page), (1, False, False))

    def test_joins(self):
        """May I join a group? (docs/GRUPPEN.md)"""
        erika, max_, lena = [self.account(n)[1] for n in ("erika", "max", "lena")]
        packet = b64(b"p" * REQUEST_BYTES)
        ask = lambda who, once, to="max", paket=packet: self.call("POST", "/v1/beitritte/an", {"name": to, "paket": paket, "zu": once}, who)          # noqa: E731
        mine = lambda: self.call("GET", "/v1/beitritte", token=max_)[1]                                                                               # noqa: E731
        mark = lambda who=max_: self.call("GET", "/v1/messages", token=who)[1].get("beitritte")                                                      # noqa: E731
        self.assertEqual(mine(), {"offen": False, "bitten": []})
        for to in ("max", "niemand"):
            self.assertEqual(ask(erika, "0" * 16, to), (200, {"ok": True}))
        self.assertEqual(mine()["bitten"], [], "no link holds")
        for wrong in ({"offen": 1}, {}):
            self.assertEqual(self.call("PUT", "/v1/beitritte", wrong, max_)[0], 400)
        self.assertEqual(self.call("PUT", "/v1/beitritte", {"offen": True}, max_)[0], 200)
        self.assertIsNone(mark())
        # sent again: one; asked for another group, or anew: two; from somebody else with the same number: three
        ask(erika, "0" * 16), ask(erika, "0" * 16)
        self.assertEqual(len(mine()["bitten"]), 1)
        first = mark()
        self.assertRegex(first, "^[0-9a-f]{16}$")
        ask(erika, "1" * 16), ask(lena, "0" * 16)
        self.assertEqual(len(mine()["bitten"]), 3)
        self.assertNotEqual(mark(), first)
        self.assertIsNone(mark(erika))
        found = mine()["bitten"][0]
        self.assertEqual((sorted(found), found["server"], found["paket"]), (["eingang", "id", "paket", "server"], "", packet))
        self.assertNotIn("erika", json.dumps(mine()))
        # answered: gone, and sent again it does not come back; only by the person it is for
        self.assertEqual(self.call("DELETE", f"/v1/beitritte/{found['id']}", token=lena)[0], 404)
        self.assertEqual([self.call("DELETE", f"/v1/beitritte/{found['id']}", token=max_)[0] for _ in range(2)], [200, 404])
        ask(erika, "0" * 16)
        self.assertEqual(len(mine()["bitten"]), 2)
        for wrong in (ask(erika, "x" * 16), ask(erika, "0" * 15), ask(erika, "2" * 16, paket=b64(b"kurz")), ask(erika, "2" * 16, to="No Name")):
            self.assertEqual(wrong[0], 400)
        # full: whoever asks hears it
        for n in range(48):
            self.assertEqual(ask(lena, f"{n + 100:016x}")[0], 200)
        said = ask(erika, "3" * 16)
        self.assertEqual(said[0], 429)
        self.assertIn("warten gerade zu viele", said[1]["error"])
        # nobody ever fetches: gone after 30 days all the same, with whatever else anybody asks
        now = self.app.store.clock
        self.app.store.clock = lambda: now() + 31 * 86400
        self.app.last_purge = 0
        self.call("GET", "/v1/users/lena", token=lena)
        for _ in range(200):
            if not self.app.store.db.execute("SELECT 1 FROM beitritte").fetchone():
                break
            time.sleep(0.02)
        self.assertEqual(self.app.store.db.execute("SELECT COUNT(*) FROM beitritte").fetchone()[0], 0)
        self.app.store.clock = now
        ask(erika, "4" * 16)
        self.assertEqual(len(mine()["bitten"]), 1)
        # the last link is gone: so is all that waits
        self.call("PUT", "/v1/beitritte", {"offen": False}, max_)
        self.assertEqual(mine(), {"offen": False, "bitten": []})
        self.assertIsNone(mark())
        # the account is gone: so is what waited for it
        self.call("PUT", "/v1/beitritte", {"offen": True}, max_)
        ask(erika, "5" * 16)
        self.assertEqual(len(mine()["bitten"]), 1)
        with self.app.store.db:
            self.app.store.db.execute("DELETE FROM accounts WHERE username = 'max'")
        for table in ("beitritte", "beitritte_offen"):
            self.assertEqual(self.app.store.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)

    def test_no_push_service_is_ever_stored(self):
        """Olaf 09.10.: no ntfy, no Google – a push address sent along is ignored, not kept."""
        invite = self.app.store.create_invite()
        status, _ = self.call("POST", "/v1/register", {"invite": invite, "username": "erika",
                                                       "identity": b64(b"x" * 32), "push": "https://fcm.googleapis.com/x"})
        self.assertEqual(status, 200)
        columns = [r[1] for r in self.app.store.db.execute("PRAGMA table_info(devices)")]
        self.assertNotIn("push", columns)
        self.assertNotIn(b"fcm.googleapis", b"".join(str(r).encode() for r in self.app.store.db.execute("SELECT * FROM devices")))

    def test_old_database_loses_the_push_column(self):
        old = os.path.join(self.tmp.name, "alt")
        os.makedirs(old)
        db = sqlite3.connect(os.path.join(old, "lichat.db"))
        db.executescript("""CREATE TABLE accounts (username TEXT PRIMARY KEY, created REAL NOT NULL);
            CREATE TABLE devices (id TEXT PRIMARY KEY, username TEXT NOT NULL, token TEXT NOT NULL UNIQUE,
                identity TEXT NOT NULL, push TEXT, created REAL NOT NULL);
            INSERT INTO accounts VALUES ('erika', 1); INSERT INTO devices VALUES ('0123456789abcdef', 'erika', 't', 'i', 'https://ntfy.x/geheim', 1);""")
        db.commit()
        db.close()
        store = create_app(old).store
        self.assertEqual([r[1] for r in store.db.execute("PRAGMA table_info(devices)")], ["id", "username", "token", "identity", "created", "token_neu"])
        self.assertEqual(store.devices("erika"), [{"device": "0123456789abcdef", "identity": "i"}])
        store.db.close()

    def test_wrong_token_is_rejected_and_limited(self):
        self.assertEqual(self.call("GET", "/v1/messages")[0], 401)
        codes = [self.call("GET", "/v1/messages", token="falsch")[0] for _ in range(25)]
        self.assertIn(429, codes)

    # Directory and key packages ------------------------------------------------------------------

    def test_directory_shows_devices_and_identity_only(self):
        _, erika = self.account("erika")
        self.account("bernd")
        status, data = self.call("GET", "/v1/users/bernd", token=erika)
        self.assertEqual(status, 200)
        self.assertEqual(set(data["devices"][0]), {"device", "identity"})
        self.assertEqual(self.call("GET", "/v1/users/niemand", token=erika)[0], 404)

    def test_key_packages_are_handed_out_once_per_device(self):
        _, erika = self.account("erika")
        bernd_dev, bernd = self.account("bernd")
        self.call("POST", "/v1/key-packages", {"key_packages": [b64(b"kp1"), b64(b"kp2")]}, token=bernd)
        first = self.call("POST", "/v1/key-packages/bernd", token=erika)[1]["key_packages"]
        second = self.call("POST", "/v1/key-packages/bernd", token=erika)[1]["key_packages"]
        third = self.call("POST", "/v1/key-packages/bernd", token=erika)[1]["key_packages"]
        self.assertEqual([p["key_package"] for p in first + second], [b64(b"kp1"), b64(b"kp2")])
        self.assertEqual(first[0]["device"], bernd_dev)
        self.assertEqual(third, [])

    def test_last_resort_package_and_claim_limit(self):
        """3c7ea47d: an emptied supply still leaves the last-resort package (kept); claiming is limited per claimer."""
        _, erika = self.account("erika")
        _, erna = self.account("erna")
        _, bernd = self.account("bernd")
        self.call("POST", "/v1/key-packages", {"key_packages": [b64(b"kp1")]}, token=bernd)
        self.assertEqual(self.call("PUT", "/v1/key-packages/last-resort", {"key_package": b64(b"reserve")}, token=bernd)[0], 200)
        first = self.call("POST", "/v1/key-packages/bernd", token=erika)[1]["key_packages"]
        self.assertEqual((first[0]["key_package"], first[0]["last_resort"]), (b64(b"kp1"), False))
        for _ in range(9):
            again = self.call("POST", "/v1/key-packages/bernd", token=erika)[1]["key_packages"]
            self.assertEqual((again[0]["key_package"], again[0]["last_resort"]), (b64(b"reserve"), True))
        self.assertEqual(self.call("POST", "/v1/key-packages/bernd", token=erika)[0], 429)
        self.assertEqual(self.call("POST", "/v1/key-packages/bernd", token=erna)[1]["key_packages"][0]["key_package"], b64(b"reserve"))

    def test_real_ip_header_only_from_trusted_proxy(self):
        """ddb9b934: X-Real-IP from anyone else does not dodge the brakes."""
        def wrong(ip, header):
            environ_ip = {"ip": ip}
            raw = b""
            environ = {"REQUEST_METHOD": "GET", "PATH_INFO": "/v1/messages", "CONTENT_LENGTH": "0", "wsgi.input": io.BytesIO(raw),
                       "REMOTE_ADDR": environ_ip["ip"], "HTTP_X_REAL_IP": header, "HTTP_AUTHORIZATION": "Bearer falsch"}
            out = {}
            self.app(environ, lambda status, headers: out.setdefault("status", int(status.split()[0])))
            return out["status"]
        statuses = [wrong("198.51.100.9", f"192.0.2.{i}") for i in range(25)]
        self.assertIn(429, statuses, "fremder X-Real-IP umgeht die Bremse")
        self.app.trusted_proxies = {"127.0.0.1"}
        self.assertEqual(self.app.address({"REMOTE_ADDR": "127.0.0.1", "HTTP_X_REAL_IP": "198.51.100.7"}), "198.51.100.7")
        self.assertEqual(self.app.address({"REMOTE_ADDR": "198.51.100.9", "HTTP_X_REAL_IP": "198.51.100.7"}), "198.51.100.9")

    def test_mailbox_quota(self):
        """4ba8dc07: nobody fills a stranger's mailbox – beyond the quota the device is reported as full."""
        from lichat_server import store as store_module
        _, erika = self.account("erika")
        bernd_dev, _ = self.account("bernd")
        old = store_module.MAILBOX_BYTES
        store_module.MAILBOX_BYTES = 3000
        try:
            results = [self.call("POST", "/v1/messages", {"to": [bernd_dev], "blob": b64(b"x" * 1000)}, token=erika)[1] for _ in range(4)]
        finally:
            store_module.MAILBOX_BYTES = old
        self.assertEqual([r["delivered"] for r in results], [[bernd_dev]] * 3 + [[]])
        self.assertEqual(results[3]["full"], [bernd_dev])

    def test_secure_delete_is_on(self):
        """a255c433: deleted messages are overwritten in the database file."""
        self.assertEqual(self.app.store.db.execute("PRAGMA secure_delete").fetchone()[0], 1)

    def test_a_limit_counts_the_network(self):
        """ddb9b934: with IPv6 one line has 2⁶⁴ addresses."""
        def register(ip):
            return self.call("POST", "/v1/register", {"invite": "falsch", "username": "gast", "identity": b64(bytes(32))}, ip=ip)[0]
        self.assertEqual([register(f"2001:db8:1:1::{n:x}") for n in range(12)], [403] * 10 + [429] * 2)
        self.assertEqual(register("2001:db8:1:2::1"), 403, "das Netz daneben")
        self.assertEqual([register(f"::ffff:192.0.2.{n}") for n in range(12)], [403] * 12, "IPv4, als IPv6 geschrieben: jede für sich")
        self.assertEqual([register(ip) for ip in ("192.0.2.1", "::ffff:192.0.2.1", "64:ff9b::192.0.2.1") * 4][-3:], [429] * 3, "dieselbe, wie auch immer geschrieben")
        self.assertEqual([register(f"fe80::{n:x}%eth{n}") for n in range(12)], [403] * 10 + [429] * 2, "mit Zone")
        self.assertEqual([register(ip) for ip in ("unix:", "", "192.0.2.1:80", "%", "ä", "1.2.3", "::g", "[::1]", "a, b", "2001:db8::1/64", "x", "y")], [403] * 10 + [429] * 2, "Unlesbares zählt zusammen")
        self.app.trusted_proxies = {"127.0.0.1"}
        self.assertEqual(self.app.address({"REMOTE_ADDR": "127.0.0.1", "HTTP_X_REAL_IP": "2001:db8::7"}), "2001:db8::7")

    def test_wrong_keys_of_a_neighbour_do_not_lock_out(self):
        """Who shares the network and has a valid key still gets in."""
        _, erika = self.account("erika")
        self.assertEqual([self.call("GET", "/v1/messages", token="falsch", ip=f"2001:db8::{n}")[0] for n in range(1, 23)], [401] * 20 + [429] * 2)
        self.assertEqual(self.call("GET", "/v1/messages", token=erika, ip="2001:db8::99")[0], 200)

    # What was deleted leaves the write-ahead log too (a255c433) -------------------------------------

    MARK = b"PRUEFTEXT-7f3a"

    def left(self):
        return sum(open(os.path.join(self.tmp.name, n), "rb").read().count(self.MARK) for n in os.listdir(self.tmp.name) if n.startswith("lichat.db"))

    def soon(self, what, seconds=5):
        end = time.monotonic() + seconds
        while not what() and time.monotonic() < end:
            time.sleep(0.02)
        return what()

    def fetched(self):
        """A message fetched and acknowledged."""
        if not hasattr(self, "pair"):
            self.pair = self.account("erika")[1], *self.account("bernd")
        erika, device, bernd = self.pair
        self.call("POST", "/v1/messages", {"to": [device], "blob": b64(self.MARK * 200)}, token=erika)
        self.assertGreater(self.left(), 0)
        ids = [m["id"] for m in self.call("GET", "/v1/messages", token=bernd)[1]["messages"]]
        self.assertEqual(self.call("POST", "/v1/messages/ack", {"ids": ids}, token=bernd)[0], 200)

    def test_nothing_is_left_after_the_ack(self):
        self.fetched()
        self.assertTrue(self.soon(lambda: not self.left()), "ohne dass noch eine Anfrage kommt")

    def test_somebody_reading_holds_up_nothing(self):
        """While a long read goes on: nobody waits for it, and it is tried again by itself."""
        from lichat_server import store as store_module
        with mock.patch.object(store_module, "LOG_RETRY", 0.1):
            self.account("carla")
            reader = sqlite3.connect(os.path.join(self.tmp.name, "lichat.db"), isolation_level=None)
            reader.execute("BEGIN")
            reader.execute("SELECT COUNT(*) FROM messages").fetchone()
            started = time.monotonic()
            self.fetched()
            self.assertFalse(self.app.store.empty_log())
            self.assertLess(time.monotonic() - started, 0.9)
            time.sleep(0.4)
            self.assertGreater(self.left(), 0)
            reader.execute("COMMIT")
            reader.close()
            self.assertTrue(self.soon(lambda: not self.left()), "noch vorgemerkt")

    def test_not_more_than_once_a_minute(self):
        self.fetched()
        self.assertTrue(self.soon(lambda: not self.left() and not self.app.store.log_busy))
        with mock.patch.object(self.app.store, "_empty_log", wraps=self.app.store._empty_log) as emptied:
            for _ in range(5):
                self.fetched()
            time.sleep(0.3)
            self.assertEqual(emptied.call_count, 0, "die Minute läuft noch")
            self.assertGreater(self.left(), 0)
            self.app.store.finish()
        self.assertEqual(self.left(), 0, "beim Beenden sofort")
        self.assertFalse(self.app.store.log_busy)
        self.fetched()
        self.assertTrue(self.soon(lambda: not self.left()), "was danach noch kommt, ohne Pause")

    def test_an_error_does_not_end_it(self):
        """Whatever fails, it goes on – at longer and longer intervals; and should the thread end, the next message begins a new one."""
        from lichat_server import store as store_module
        store, real, tries = self.app.store, sqlite3.connect, []

        def broken(*args, **more):
            if more.get("uri"):
                tries.append(time.monotonic())
                if len(tries) < 5:
                    raise (sqlite3.DatabaseError, OSError)[len(tries) % 2]("kaputt")
            return real(*args, **more)
        with mock.patch.object(store_module, "LOG_RETRY", 0.05), mock.patch.object(store_module.sqlite3, "connect", broken):
            self.fetched()
            self.assertTrue(self.soon(lambda: not self.left()))
        gaps = [b - a for a, b in zip(tries, tries[1:])]
        self.assertTrue(all(gap >= least for gap, least in zip(gaps, (0.05, 0.1, 0.2, 0.4))), gaps)
        self.assertTrue(self.soon(lambda: not store.log_busy))
        store.log_emptied = float("-inf")
        with mock.patch.object(store, "_empty_log", side_effect=ZeroDivisionError), mock.patch.object(threading, "excepthook"):
            self.fetched()
            self.assertTrue(self.soon(lambda: not store.log_busy))
        self.fetched()
        self.assertTrue(self.soon(lambda: not self.left()), "der nächste fängt neu an")

    def test_told_to_stop(self):
        """gunicorn waits for the open fetches; the log is emptied as soon as the signal comes, and what it does itself still happens."""
        import signal
        from types import SimpleNamespace
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        settings, seen, old = runpy.run_path(os.path.join(root, "server", "gunicorn.conf.py")), [], signal.getsignal(signal.SIGTERM)
        try:
            signal.signal(signal.SIGTERM, lambda *_: seen.append("gunicorn"))
            log = logging.getLogger("lichat-test")
            settings["post_worker_init"](SimpleNamespace(log=SimpleNamespace(error_log=log), wsgi=self.app))
            self.app.store.log_emptied = time.monotonic()
            self.fetched()
            self.assertGreater(self.left(), 0)
            os.kill(os.getpid(), signal.SIGTERM)
            self.assertTrue(self.soon(lambda: not self.left()))
            self.assertEqual(seen, ["gunicorn"])
        finally:
            signal.signal(signal.SIGTERM, old)

    # Messages ------------------------------------------------------------------------------------

    def test_message_round_trip_and_deleted_after_ack(self):
        _, erika = self.account("erika")
        bernd_dev, bernd = self.account("bernd")
        status, data = self.call("POST", "/v1/messages", {"to": [bernd_dev], "blob": b64(b"\x00mls")}, token=erika)
        self.assertEqual((status, data["delivered"]), (200, [bernd_dev]))
        box = self.call("GET", "/v1/messages", token=bernd)[1]["messages"]
        self.assertEqual([m["blob"] for m in box], [b64(b"\x00mls")])
        self.call("POST", "/v1/messages/ack", {"ids": [box[0]["id"]]}, token=bernd)
        self.assertEqual(self.call("GET", "/v1/messages", token=bernd)[1]["messages"], [])
        rows = self.app.store.db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        self.assertEqual(rows, 0, "zugestellt = sofort gelöscht (S3)")

    def test_server_does_not_store_the_sender(self):
        """Sealed sender: the messages table has no sender column at all. „art“ only ever says „fediverse“ (fediverse.py)."""
        columns = [r[1] for r in self.app.store.db.execute("PRAGMA table_info(messages)")]
        self.assertEqual(columns, ["id", "device", "blob", "received", "art"])

    def test_tidying_up_goes_on_after_an_error(self):
        """In the server: again in five minutes, not in an hour. In wsgi.py: the thread lives on (323e61fa)."""
        broken = sqlite3.OperationalError("database is locked")
        with contextlib.redirect_stderr(io.StringIO()) as said:
            with mock.patch.object(self.app.store, "purge", side_effect=broken) as tried:
                self.clock.now += 3601
                self.call("GET", "/v1/health")
                self.assertTrue(self.app.purging.acquire(timeout=5))
                self.app.purging.release()
                self.clock.now += 301
                self.call("GET", "/v1/health")
                self.assertTrue(self.app.purging.acquire(timeout=5))
                self.app.purging.release()
                self.assertEqual(tried.call_count, 2)
            self.assertIn("OperationalError", said.getvalue())

            pauses, calls = [], []

            class Enough(BaseException):
                pass

            def purge():
                calls.append(1)
                if len(calls) == 1:
                    raise broken

            def sleep(seconds):
                pauses.append(seconds)
                if len(pauses) == 2:
                    raise Enough()
            path = pathlib.Path(__file__).resolve().parents[1] / "wsgi.py"
            fake = mock.Mock(**{"store.purge": purge, "public": "https://chat.example.org"})
            with mock.patch("lichat_server.app.create_app", return_value=fake), mock.patch("threading.Thread"):
                module = runpy.run_path(str(path), run_name="wsgi_im_test")
            with mock.patch("time.sleep", sleep), self.assertRaises(Enough):
                module["purge_hourly"]()
            self.assertEqual(pauses, [300, 3600])

    def test_waiting_fetch_wakes_up_when_a_message_arrives(self):
        """The apps' standing connection: GET ?warten=… answers as soon as something lands, not only after the time."""
        _, erika = self.account("erika")
        bernd_dev, bernd = self.account("bernd")
        got = {}

        def wait():
            started = time.monotonic()
            got["box"] = self.call("GET", "/v1/messages", token=bernd, query="warten=20")[1]["messages"]
            got["seconds"] = time.monotonic() - started

        waiter = threading.Thread(target=wait)
        waiter.start()
        time.sleep(0.3)
        self.call("POST", "/v1/messages", {"to": [bernd_dev], "blob": b64(b"\x00hallo")}, token=erika)
        waiter.join(5)
        self.assertEqual([m["blob"] for m in got["box"]], [b64(b"\x00hallo")])
        self.assertLess(got["seconds"], 3)

    def test_many_threads_at_once(self):
        """09.10. (Michelle): waiting fetches, sends and acks in parallel broke the one shared SQLite connection (500)."""
        devices = [self.account(name) for name in ("erika", "bernd", "erna", "otto")]
        errors = []

        def hammer(device, token):
            for _ in range(40):
                for method, path, body in (("POST", "/v1/messages", {"to": [d for d, _ in devices], "blob": b64(b"x")}),
                                           ("GET", "/v1/messages", None)):
                    status, data = self.call(method, path, body, token=token)
                    if status != 200:
                        errors.append((status, data))
                box = self.call("GET", "/v1/messages", token=token)[1]["messages"]
                self.call("POST", "/v1/messages/ack", {"ids": [m["id"] for m in box]}, token=token)

        threads = [threading.Thread(target=hammer, args=d) for d in devices]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        self.assertEqual(errors, [])

    def test_waiting_fetch_ends_empty_after_its_time_and_is_capped(self):
        _, bernd = self.account("bernd")
        started = time.monotonic()
        self.assertEqual(self.call("GET", "/v1/messages", token=bernd, query="warten=1")[1]["messages"], [])
        self.assertGreaterEqual(time.monotonic() - started, 0.9)
        self.assertEqual(self.call("GET", "/v1/messages", token=bernd, query="warten=x")[0], 400)

    def waiting(self, token, seconds=20, more="", got=None):
        """A waiting fetch on its own thread, standing at the door when this returns."""
        got = {} if got is None else got

        def wait():
            started = time.monotonic()
            got["said"] = self.call("GET", "/v1/messages", token=token, query=f"warten={seconds}{more}")
            got["seconds"] = time.monotonic() - started
        got["thread"] = threading.Thread(target=wait, daemon=True)
        before = self.standing()
        got["thread"].start()
        for _ in range(100):
            if self.standing() != before or "said" in got:
                break
            time.sleep(0.01)
        return got

    def standing(self):
        with self.app.doorbell.condition:
            return [id(w) for there in self.app.doorbell.waiting.values() for w in there]

    def test_one_device_cannot_hold_every_thread(self):
        """323e61fa: two waiting fetches a device; a third takes the place of the oldest."""
        with mock.patch("lichat_server.app.WAITING_YOUNG_S", 0):
            bernd_dev, bernd = self.account("bernd")
            _, erika = self.account("erika")
            waits = [self.waiting(bernd) for _ in range(5)]
            for w in waits[:3]:
                w["thread"].join(3)
                self.assertEqual((w["said"][0], w["said"][1]["messages"]), (200, []))
            self.assertEqual(len(self.standing()), 2)
            self.call("POST", "/v1/messages", {"to": [bernd_dev], "blob": b64(b"x")}, token=erika)
            for w in waits[3:]:
                w["thread"].join(3)
                self.assertEqual(len(w["said"][1]["messages"]), 1, "the newest are the ones that ring")
            self.assertEqual((self.standing(), self.app.doorbell.waiting), ([], {}))

    def test_no_running_in_circles(self):
        """Three at the same moment: the third is told to pause – an app that does not know the word gets an error, after which it waits by itself."""
        _, bernd = self.account("bernd")
        waits = [self.waiting(bernd, 1) for _ in range(2)]
        self.assertEqual(self.call("GET", "/v1/messages", token=bernd, query="warten=20")[0], 503)
        status, said = self.call("GET", "/v1/messages", token=bernd, query="warten=20&pause=1")
        self.assertEqual((status, said["messages"], said["pause"]), (200, [], 10))
        for w in waits:
            w["thread"].join(3)
            self.assertNotIn("pause", w["said"][1])

    def test_threads_stay_free_for_the_rest(self):
        """All together and per person. Nobody is shut out: without waiting the mailbox answers as ever."""
        accounts = [self.account(name) for name in ("erika", "bernd", "erna", "otto")]
        with mock.patch.multiple("lichat_server.app", WAITING_ALL=3):
            waits = [self.waiting(token) for _, token in accounts[:3]]
            last_dev, last = accounts[3]
            self.assertEqual(self.call("GET", "/v1/messages", token=last, query="warten=20&pause=1")[1]["pause"], 10)
            self.call("POST", "/v1/messages", {"to": [last_dev], "blob": b64(b"x")}, token=accounts[0][1])
            self.assertEqual(len(self.call("GET", "/v1/messages", token=last, query="warten=20")[1]["messages"]), 1, "what is there comes at once")
            self.call("POST", "/v1/messages", {"to": [accounts[0][0]], "blob": b64(b"x")}, token=last)
            waits[0]["thread"].join(3)
            box = self.call("GET", "/v1/messages", token=last)[1]["messages"]
            self.call("POST", "/v1/messages/ack", {"ids": [m["id"] for m in box]}, token=last)
            self.assertNotIn("said", self.waiting(last), "a place is free again")
        self.app.doorbell.ring([d for d, _ in accounts])
        with mock.patch.multiple("lichat_server.app", WAITING_PERSON=1):
            second = self.app.store.add_device("bernd", b"z" * 32)
            time.sleep(0.2)
            self.waiting(accounts[1][1])
            self.assertEqual(self.call("GET", "/v1/messages", token=second[1], query="warten=20&pause=1")[1].get("pause"), 10)
            self.assertNotIn("said", self.waiting(accounts[2][1]))
        self.app.doorbell.ring([d for d, _ in accounts])

    def test_the_server_has_more_threads_than_may_wait(self):
        import re
        from pathlib import Path
        from lichat_server.app import WAITING_ALL
        threads = int(re.search(r'"--threads", "(\d+)"', (Path(__file__).resolve().parents[2] / "deploy/Dockerfile").read_text())[1])
        self.assertGreaterEqual(threads - WAITING_ALL, 32)

    def test_waiting_fetch_answers_at_once_when_something_is_there(self):
        _, erika = self.account("erika")
        bernd_dev, bernd = self.account("bernd")
        self.call("POST", "/v1/messages", {"to": [bernd_dev], "blob": b64(b"x")}, token=erika)
        started = time.monotonic()
        self.assertEqual(len(self.call("GET", "/v1/messages", token=bernd, query="warten=30")[1]["messages"]), 1)
        self.assertLess(time.monotonic() - started, 1)

    def test_ack_cannot_delete_someone_elses_messages(self):
        _, erika = self.account("erika")
        bernd_dev, bernd = self.account("bernd")
        self.call("POST", "/v1/messages", {"to": [bernd_dev], "blob": b64(b"x")}, token=erika)
        msg = self.call("GET", "/v1/messages", token=bernd)[1]["messages"][0]
        self.call("POST", "/v1/messages/ack", {"ids": [msg["id"]]}, token=erika)
        self.assertEqual(len(self.call("GET", "/v1/messages", token=bernd)[1]["messages"]), 1)

    def test_unfetched_messages_go_after_30_days(self):
        _, erika = self.account("erika")
        bernd_dev, bernd = self.account("bernd")
        self.call("POST", "/v1/messages", {"to": [bernd_dev], "blob": b64(b"x")}, token=erika)
        self.clock.now += KEEP_UNFETCHED - 60
        self.assertEqual(self.app.store.purge(), 0)
        self.clock.now += 120
        self.assertEqual(self.app.store.purge(), 1)
        self.assertEqual(self.call("GET", "/v1/messages", token=bernd)[1]["messages"], [])

    def test_server_tidies_up_by_itself(self):
        """1.0: the 30 days hold without anyone running „purge“ – a request after an hour starts the tidy-up."""
        _, erika = self.account("erika")
        bernd_dev, bernd = self.account("bernd")
        self.call("POST", "/v1/messages", {"to": [bernd_dev], "blob": b64(b"x")}, token=erika)
        self.clock.now += KEEP_UNFETCHED + 60
        self.call("GET", "/v1/health")
        for _ in range(100):
            if self.app.purging.acquire(blocking=False):
                self.app.purging.release()
                break
            time.sleep(0.02)
        count = self.app.store.db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        self.assertEqual(count, 0)

    def test_unknown_devices_are_reported(self):
        _, erika = self.account("erika")
        status, data = self.call("POST", "/v1/messages", {"to": ["0123456789abcdef"], "blob": b64(b"x")}, token=erika)
        self.assertEqual((status, data["delivered"], data["unknown"]), (200, [], ["0123456789abcdef"]))

    def test_bad_input(self):
        dev, erika = self.account("erika")
        self.assertEqual(self.call("POST", "/v1/messages", {"to": [dev], "blob": "%%%"}, token=erika)[0], 400)
        big = b64(b"x" * (256 * 1024 + 1))
        self.assertEqual(self.call("POST", "/v1/messages", {"to": [dev], "blob": big}, token=erika)[0], 413)
        self.assertEqual(self.call("POST", "/v1/messages", {"to": ["../x"], "blob": b64(b"x")}, token=erika)[0], 400)
        self.assertEqual(self.call("PUT", "/v1/messages", {}, token=erika)[0], 405)
        self.assertEqual(self.call("GET", "/v1/gibtsnicht")[0], 404)

    # Devices -------------------------------------------------------------------------------------

    def test_second_device_and_sign_out(self):
        _, erika = self.account("erika")
        status, data = self.call("POST", "/v1/devices", {"identity": b64(b"zweites-geraet!!")}, token=erika)
        self.assertEqual(status, 200)
        devices = self.call("GET", "/v1/users/erika", token=erika)[1]["devices"]
        self.assertEqual(len(devices), 2)
        self.call("DELETE", "/v1/devices/me", token=data["token"])
        self.assertEqual(self.call("GET", "/v1/messages", token=data["token"])[0], 401)
        self.assertEqual(len(self.call("GET", "/v1/users/erika", token=erika)[1]["devices"]), 1)

    def test_tokens_are_stored_hashed(self):
        _, token = self.account("erika")
        db = sqlite3.connect(os.path.join(self.tmp.name, "lichat.db"))
        stored = [r[0] for r in db.execute("SELECT token FROM devices")]
        db.close()
        self.assertNotIn(token, stored)


    # Attachments (card 9780f3a0) ----------------------------------------------------------------

    def test_attachment_round_trip_opaque(self):
        _, erika = self.account("erika")
        _, bernd = self.account("bernd")
        secret = os.urandom(300_000)
        status, _, body = self.raw("PUT", "/v1/anhaenge", secret, token=erika)
        self.assertEqual(status, 200, body)
        attachment = json.loads(body)["id"]
        self.assertRegex(attachment, r"^[0-9a-f]{32}$")
        status, headers, got = self.raw("GET", f"/v1/anhaenge/{attachment}", token=bernd)
        self.assertEqual((status, headers["Content-Type"], got), (200, "application/octet-stream", secret))
        columns = [r[1] for r in self.app.store.db.execute("PRAGMA table_info(attachments)")]
        self.assertEqual(columns, ["id", "device", "size", "created"], "kein Name, keine Art")

    def test_attachment_needs_sign_in_and_known_id(self):
        _, erika = self.account("erika")
        self.assertEqual(self.raw("PUT", "/v1/anhaenge", b"x")[0], 401)
        self.assertEqual(self.raw("GET", "/v1/anhaenge/" + "0" * 32, token=erika)[0], 404)
        self.assertEqual(self.raw("GET", "/v1/anhaenge/../lichat.db", token=erika)[0], 404)
        self.assertEqual(self.raw("PUT", "/v1/anhaenge", b"", token=erika)[0], 400)

    def test_attachment_limits(self):
        _, erika = self.account("erika")
        self.assertEqual(self.raw("PUT", "/v1/anhaenge", b"", token=erika, length=101 * 1024 * 1024)[0], 413)
        self.assertEqual(self.raw("PUT", "/v1/anhaenge", b"abc", token=erika, length=10)[0], 400, "abgebrochen")
        self.assertEqual(list((self.app.store.dir / "anhaenge").glob("*.teil")), [], "Rest weg")
        self.app.store.pieces.limits.device = 1000
        self.assertEqual(self.raw("PUT", "/v1/anhaenge", b"x" * 800, token=erika)[0], 200)
        self.assertEqual(self.raw("PUT", "/v1/anhaenge", b"x" * 300, token=erika)[0], 413)

    def test_once_gone_when_every_other_person_opened_it(self):
        """fe9f2029: a one-time picture for two people – each may fetch it until they opened it, then it is deleted."""
        _, erika = self.account("erika")
        _, bernd = self.account("bernd")
        _, erna = self.account("erna")
        once = json.loads(self.raw("PUT", "/v1/anhaenge?einmal=2", b"geheim", token=erika)[2])["id"]
        self.assertEqual(self.raw("GET", f"/v1/anhaenge/{once}", token=bernd)[2], b"geheim")
        self.assertEqual(self.call("POST", f"/v1/anhaenge/{once}/gesehen", {}, token=bernd)[0], 200)
        self.assertEqual(self.raw("GET", f"/v1/anhaenge/{once}", token=bernd)[0], 410, "Bernd hat es gesehen")
        self.assertEqual(self.raw("GET", f"/v1/anhaenge/{once}", token=erna)[2], b"geheim")
        self.call("POST", f"/v1/anhaenge/{once}/gesehen", {}, token=erna)
        self.assertEqual(self.raw("GET", f"/v1/anhaenge/{once}", token=erna)[0], 404)
        self.assertFalse(self.app.store.attachment_path(once).exists(), "vom Server gelöscht")
        # unopened: gone after 14 days; a normal attachment stays
        later = json.loads(self.raw("PUT", "/v1/anhaenge?einmal=1", b"x", token=erika)[2])["id"]
        normal = json.loads(self.raw("PUT", "/v1/anhaenge", b"y", token=erika)[2])["id"]
        self.assertEqual(self.call("POST", f"/v1/anhaenge/{normal}/gesehen", {}, token=bernd)[0], 404)
        self.clock.now += 15 * 24 * 3600
        self.app.store.purge()
        self.assertEqual(self.raw("GET", f"/v1/anhaenge/{later}", token=bernd)[0], 404)
        self.assertEqual(self.raw("GET", f"/v1/anhaenge/{normal}", token=bernd)[2], b"y")

    def test_clean_up_leaves_uploads_alone(self):
        """The clean-up beside running uploads: every finished one is still there."""
        store = self.app.store
        device = self.account("erika")[0]
        stop, broken = threading.Event(), []

        def clean():
            try:
                while not stop.is_set():
                    store.forget_orphans()
            except OSError as e:
                broken.append(e)
        cleaner = threading.Thread(target=clean)
        cleaner.start()
        try:
            for _ in range(150):
                kept = store.keep_attachment(device, io.BytesIO(b"Bild"), 4)
                if store.attachment(kept) is None:
                    broken.append(kept)
        finally:
            stop.set()
            cleaner.join()
        self.assertEqual(broken, [])

    def test_uploads_at_the_same_moment(self):
        """All of them see an empty box before the first byte (323e61fa): together they get no more in than one after the other."""
        store = self.app.store
        device = self.account("erika")[0]
        store.pieces.limits.device = 1500
        together, ended = threading.Barrier(5), []

        class Slow(io.BytesIO):
            def read(self, *size):
                together.wait(10)
                return super().read(*size)

        def upload():
            try:
                store.keep_attachment(device, Slow(b"x" * 1000), 1000)
                ended.append("da")
            except ValueError as error:
                ended.append(getattr(error, "why", error))
        uploads = [threading.Thread(target=upload) for _ in range(5)]
        for each in uploads:
            each.start()
        for each in uploads:
            each.join()
        self.assertEqual(sorted(ended), ["da"] + ["kontingent"] * 4)
        self.assertEqual(store.pieces.used(device), 1000)
        self.assertEqual(len(list((store.dir / "anhaenge").iterdir())), 1, "nothing left of the others")

    def test_status_ends_after_a_day(self):
        """7fb41993: not a second longer, counted by this server's clock; the file goes with the next clean-up."""
        _, erika = self.account("erika")
        _, bernd = self.account("bernd")
        self.assertEqual(self.call("GET", "/v1/server")[1]["status"], 1)
        put = lambda data=b"zu", token=erika: self.raw("PUT", "/v1/anhaenge?status=1", data, token=token)          # noqa: E731
        answer = json.loads(put()[2])
        self.assertEqual(answer["zeit"], int(self.clock.now))
        path, stays = f"/v1/anhaenge/{answer['id']}", json.loads(self.raw("PUT", "/v1/anhaenge", b"Foto", token=erika)[2])["id"]
        self.clock.now += 86399
        self.assertEqual(self.raw("GET", path, token=bernd)[2], b"zu")
        self.clock.now += 1
        self.assertEqual(self.raw("GET", path, token=bernd)[0], 404)
        self.app.store.purge()
        self.assertFalse(self.app.store.attachment_path(answer["id"]).exists())
        self.assertEqual(self.app.store.db.execute("SELECT (SELECT COUNT(*) FROM befristet), (SELECT COUNT(*) FROM attachments)").fetchone(), (0, 1))
        self.assertEqual(self.raw("GET", f"/v1/anhaenge/{stays}", token=bernd)[2], b"Foto")
        self.assertEqual(self.call("GET", "/v1/messages", token=bernd)[1]["zeit"], int(self.clock.now))

    def test_status_deleted_by_its_author_only(self):
        _, erika = self.account("erika")
        _, bernd = self.account("bernd")
        status = json.loads(self.raw("PUT", "/v1/anhaenge?status=1", b"zu", token=erika)[2])["id"]
        path = f"/v1/anhaenge/{status}"
        not_mine, nothing = self.call("DELETE", path, token=bernd)[:2], self.call("DELETE", "/v1/anhaenge/" + "0" * 32, token=bernd)[:2]
        self.assertEqual(not_mine, nothing, "nobody can try ids")
        self.assertEqual(self.raw("GET", path, token=bernd)[2], b"zu")
        self.assertEqual(self.call("DELETE", path, token=erika)[0], 200)
        self.assertEqual(self.raw("GET", path, token=bernd)[0], 404)
        self.assertFalse(self.app.store.attachment_path(status).exists())
        self.assertEqual(self.app.store.db.execute("SELECT COUNT(*) FROM befristet").fetchone()[0], 0)
        self.assertEqual(self.raw("DELETE", path)[0], 401)

    def test_status_has_limits(self):
        from unittest import mock
        from lichat_server import store as store_module
        _, erika = self.account("erika")
        put = lambda data=b"zu": self.raw("PUT", "/v1/anhaenge?status=1", data, token=erika)          # noqa: E731
        self.assertEqual(self.raw("PUT", "/v1/anhaenge?status=1", b"", token=erika, length=30 * 1024 * 1024)[0], 413)
        ids = [json.loads(put()[2])["id"] for _ in range(store_module.STATUS_OPEN)]
        self.assertEqual(put()[0], 413)
        self.assertEqual(self.raw("PUT", "/v1/anhaenge", b"Foto", token=erika)[0], 200, "ordinary attachments go on")
        self.call("DELETE", f"/v1/anhaenge/{ids[0]}", token=erika)
        self.assertEqual(put()[0], 200)
        self.clock.now += 86400
        with mock.patch.object(store_module, "STATUS_ALL", 1000):
            self.assertEqual((put(b"x" * 800)[0], put(b"x" * 300)[0]), (200, 413))
        self.assertEqual(list((self.app.store.dir / "anhaenge").glob("*.teil")), [])

    def test_attachment_gone_after_30_days_and_with_its_device(self):
        _, erika = self.account("erika")
        _, bernd = self.account("bernd")
        first = json.loads(self.raw("PUT", "/v1/anhaenge", b"alt", token=erika)[2])["id"]
        self.clock.now += KEEP_UNFETCHED + 60
        second = json.loads(self.raw("PUT", "/v1/anhaenge", b"neu", token=erika)[2])["id"]
        self.app.store.purge()
        self.assertEqual(self.raw("GET", f"/v1/anhaenge/{first}", token=bernd)[0], 404)
        self.assertFalse(self.app.store.attachment_path(first).exists())
        self.assertEqual(self.raw("GET", f"/v1/anhaenge/{second}", token=bernd)[2], b"neu")
        self.call("DELETE", "/v1/devices/me", token=erika)
        self.app.store.purge()
        self.assertFalse(self.app.store.attachment_path(second).exists(), "abgemeldet = Anhänge weg")



    # 8cfc426b: the address behind the names

    def start(self, address):
        self.app.store.db.close()
        self.app = create_app(self.tmp.name, clock=self.clock, address=address)
        return self.call("GET", "/v1/server")[1]["adresse"]

    def test_none_then_one_for_good(self):
        self.assertIsNone(self.call("GET", "/v1/server")[1]["adresse"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "adresse")))
        self.assertEqual(self.start(" Example.ORG "), "example.org")
        self.assertEqual(self.start(""), "example.org", "vergessen einzutragen: sie gilt weiter")
        with self.assertRaises(SystemExit) as stopped:
            create_app(self.tmp.name, clock=self.clock, address="example.net")
        self.assertIn("heißt schon example.org", str(stopped.exception))
        self.assertEqual(self.start("example.org"), "example.org")

    def test_only_host_names(self):
        for bad in ("example", "https://example.org", "example.org:443", "example.org/x", "a..example", "-a.example", "a-.example", "example.org.",
                    "x@example.org", "bücher.example", "a." * 130 + "org"):
            with self.assertRaises(SystemExit, msg=bad):
                create_app(self.tmp.name, clock=self.clock, address=bad)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "adresse")))

    def test_from_the_environment(self):
        os.environ["LICHAT_ADRESSE"] = "chat.example.org"
        try:
            self.assertEqual(self.start(None), "chat.example.org")
        finally:
            del os.environ["LICHAT_ADRESSE"]

    def test_a_new_supply_in_place_of_the_old(self):
        _, token = self.account("erika")
        self.call("POST", "/v1/key-packages", {"key_packages": [b64(b"alt")] * 60}, token=token)
        status, answer = self.call("POST", "/v1/key-packages", {"key_packages": [b64(b"neu")] * 60, "ersetzen": True}, token=token)
        self.assertEqual((status, answer), (200, {"count": 60}))
        self.assertEqual(self.call("POST", "/v1/key-packages/erika", {}, token=token)[1]["key_packages"][0]["key_package"], b64(b"neu"))
        self.assertEqual(self.call("POST", "/v1/key-packages", {"key_packages": [b64(b"x")] * 101, "ersetzen": True}, token=token)[0], 409)
        self.assertEqual(self.call("POST", "/v1/key-packages", {"key_packages": [b64(b"x")]}, token=token)[1], {"count": 60}, "das Zuviele hat nichts gelöscht")


if __name__ == "__main__":
    unittest.main()
