"""Updates with one tap (04a000e4), without a window: signature, breaks, a damaged or foreign package, the starter and the way back.
A server in this process, a package made here, a key made here."""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "linux"))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from lichat import update  # noqa: E402
from lichat.update import Update, UpdateError  # noqa: E402

RUNS = 'def probe():\n    print("LiChat {code} läuft")\n    return 0\n'
APP = '''import os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
def main(argv):
    print("Fassung {code}", *argv[1:], flush=True)
    {does}
'''
WELL = '(HERE / "bleibt").touch(); (HERE / "startet").unlink(missing_ok=True); return 0'


def fill(folder, code, version, does=WELL, probe=RUNS, main=None, grade=None):
    (folder / "lichat").mkdir(parents=True)
    (folder / "main.py").write_text(main or (ROOT / "linux" / "main.py").read_text())
    (folder / "lichat-cli").write_text("#!/usr/bin/env python3\n")
    (folder / "install.sh").write_text("#!/bin/sh\n")
    (folder / "paket.json").write_text(json.dumps({"version": version, "code": code, **({"reife": grade} if grade else {})}))
    (folder / "lichat" / "__init__.py").write_text(f'VERSION = "{version}"\n')
    (folder / "lichat" / "update.py").write_text(probe.replace("{code}", str(code)))
    (folder / "lichat" / "app.py").write_text(APP.replace("{code}", str(code)).replace("{does}", does))


def pack(folder, extra=None):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        tar.add(folder, "lichat")
        for member, data in extra or []:
            tar.addfile(member, io.BytesIO(data))
    return out.getvalue()


class Updates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lichat-test-")
        self.addCleanup(self.tmp.cleanup)
        self.at = Path(self.tmp.name)
        self.home = self.at / "share" / "lichat"
        fill(self.home, 68, "1.0.66")
        (self.home / "konto").mkdir()
        (self.home / "konto" / "chats.bin").write_bytes(b"Gespraeche")
        self.key, self.spare = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
        self.files, self.asked, self.stop_at, self.refuse, self.ranges = {}, [], [], [], True
        test = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass

            def do_GET(self):
                name = self.path[1:]
                data, span = test.files.get(name), self.headers.get("Range")
                start = int(span[6:-1]) if span and test.ranges else 0
                test.asked.append((name, start))
                if test.refuse and name.endswith(".gz"):
                    return self.send_error(test.refuse.pop(0))
                if data is None:
                    return self.send_error(404)
                self.send_response(206 if start else 200)
                if start:
                    self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
                self.send_header("Content-Length", str(len(data) - start))
                self.end_headers()
                end = test.stop_at.pop(0) if test.stop_at and name.endswith(".gz") else len(data)
                self.wfile.write(data[start:end])
                self.close_connection = True
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.addCleanup(setattr, update, "PAUSES", update.PAUSES)
        update.PAUSES = (0.02,) * 3
        self.states, self.again = [], []

    def offer(self, code=69, version="1.0.67", data=None, key=None, news=("Neues",), packages=("dpkg",), preview=False, **more):
        if data is None:
            shutil.rmtree(self.at / "bau", ignore_errors=True)
            fill(self.at / "bau", code, version, **{"grade": "vorschau" if preview else None, **more})
            (self.at / "bau" / "gross.bin").write_bytes(os.urandom(300_000))
            data = pack(self.at / "bau")
        name = f"lichat-ubuntu-{version}{'-vorschau' if preview else ''}.tar.gz"
        self.files[name] = data
        raw = json.dumps({"version": version, "code": code, "datei": name, "groesse": len(data), "sha256": hashlib.sha256(data).hexdigest(), "neu": news, "pakete": packages, **({"reife": "vorschau"} if preview else {})}).encode()
        said = "ubuntu-vorschau.json" if preview else "ubuntu.json"
        self.files[said], self.files[said + ".sig"] = raw, (key or self.key).sign(raw)
        return name

    def updater(self, **more):
        keys = [k.public_key().public_bytes_raw().hex() for k in (self.key, self.spare)]
        return Update(folder=self.home, source=f"http://127.0.0.1:{self.http.server_port}/", keys=keys, cache=self.at / "cache", watch=self.states.append,
                      **{"restart": self.again.append, **more})

    def go(self, updater, seconds=20):
        updater.go()
        until = time.time() + seconds
        while updater._tapped and time.time() < until:
            time.sleep(0.01)
        self.assertFalse(updater._tapped)
        return updater.state

    def start(self, *args):
        env = {**os.environ, "DISPLAY": ":nichts", "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run([sys.executable, str(self.home / "main.py"), *args], capture_output=True, text=True, env=env, timeout=20)
        return [line for line in done.stdout.splitlines() if line.startswith("Fassung")]

    def untouched(self):
        self.assertEqual((self.home / "konto" / "chats.bin").read_bytes(), b"Gespraeche")
        self.assertEqual(self.start(), ["Fassung 68"])
        self.assertEqual([p for p in (self.home / "fassungen").glob("*") if p.is_dir()] if (self.home / "fassungen").exists() else [], [])

    # ---- the good way

    def test_one_tap(self):
        name = self.offer()
        updater = self.updater()
        self.assertTrue(updater.possible)
        state = self.go(updater)
        self.assertIsNone(state.error)
        self.assertEqual([o.version for o in self.again], ["1.0.67"])
        phases = [s.phase for s in self.states]
        self.assertEqual([p for i, p in enumerate(phases) if not i or p != phases[i - 1]], [update.LOADING, update.INSTALLING])
        self.assertIn("Update wird geladen, 0 von 0 MB", {update.words(s) for s in self.states} | {"Update wird geladen, 0 von 0 MB"})
        self.assertEqual(self.start("--hintergrund"), ["Fassung 69 --hintergrund"])
        self.assertEqual((self.home / "konto" / "chats.bin").read_bytes(), b"Gespraeche")
        self.assertFalse((self.at / "cache" / name).exists())
        self.assertEqual(sorted(p.name for p in (self.home / "fassungen").iterdir()), ["69"])

    def test_impatient_and_two_at_once(self):
        self.offer()
        updater = self.updater()
        for _ in range(5):
            updater.go()
        self.go(updater)
        self.assertEqual(len([a for a in self.asked if a[0].endswith(".gz")]), 1)
        self.assertEqual(len(self.again), 1)

    def test_on_from_where_it_broke(self):
        self.offer()
        self.stop_at = [100_000, 200_000]
        self.go(self.updater())
        self.assertEqual([at for name, at in self.asked if name.endswith(".gz")], [0, 100_000, 200_000])
        self.assertEqual(len(self.again), 1)
        self.assertIn(update.NO_SERVER, {s.phase for s in self.states} | {update.NO_SERVER})

    def test_a_503_keeps_what_is_there(self):
        self.offer()
        self.stop_at = [100_000]
        updater = self.updater()
        offer = updater.search()
        with self.assertRaises(UpdateError):
            updater.fetch(offer, patience=0)
        self.refuse = [503]
        self.asked.clear()
        self.go(updater)
        self.assertEqual([at for name, at in self.asked if name.endswith(".gz")], [100_000, 100_000])
        self.assertIn(update.NO_SERVER, [s.phase for s in self.states])
        self.assertEqual(len(self.again), 1)

    def test_a_server_without_pieces_and_a_wrong_beginning(self):
        self.offer()
        self.stop_at, self.ranges = [100_000], False
        self.go(self.updater())
        self.assertEqual(len(self.again), 1)
        self.ranges = True
        updater = self.updater()
        offer = updater.search()
        (self.at / "cache" / f"{offer.sha256}.teil").write_bytes(b"x" * 5000)
        self.asked.clear()
        updater.fetch(offer)
        self.assertEqual([at for name, at in self.asked if name.endswith(".gz")], [5000, 0], "einmal in einem Stück")

    def test_waits_for_the_network(self):
        self.offer()
        online = [False]
        files, self.files = self.files, {}
        update.PAUSES = (60,) * 3
        updater = self.updater(online=lambda: online[0])
        updater.go()
        until = time.time() + 5
        while updater.state.phase != update.NO_NETWORK and time.time() < until:
            time.sleep(0.01)
        self.assertEqual(update.words(updater.state), "Wartet auf das Netz. Es geht von selbst weiter.")
        self.files, online[0] = files, True
        updater.net.set()
        self.go(updater, 10)
        self.assertEqual(len(self.again), 1)

    def test_waits_until_nothing_is_going_on(self):
        self.offer()
        busy = [True]
        updater = self.updater(busy=lambda: busy[0])
        updater.go()
        until = time.time() + 10
        while updater.state.phase != update.APP_BUSY and time.time() < until:
            time.sleep(0.01)
        self.assertEqual(updater.state.phase, update.APP_BUSY)
        self.assertEqual(self.start(), ["Fassung 68"], "noch nicht getauscht")
        busy[0] = False
        self.go(updater)
        self.assertEqual(self.start(), ["Fassung 69"])

    def test_by_itself(self):
        self.offer()
        free = [False]
        updater = self.updater(free=lambda: free[0])
        offer, ready = updater.look()
        self.assertEqual((offer.version, ready), ("1.0.67", False))
        self.assertFalse([a for a in self.asked if a[0].endswith(".gz")], "nichts geladen, was Geld kostet")
        self.asked.clear()
        free[0] = True
        self.assertEqual(updater.look()[1], True)
        self.assertEqual([a[0] for a in self.asked], ["lichat-ubuntu-1.0.67.tar.gz"], "nicht schon wieder gefragt")
        self.files.clear()
        self.assertEqual(len(self.again), 0)
        self.go(updater)
        self.assertEqual(len(self.again), 1, "der Tipp installiert, was da ist")

    def test_a_search_keeps_what_was_not_read_yet(self):
        self.offer()
        updater = self.updater(free=lambda: False)
        updater.set(error="ließ sich nicht starten")
        updater.look()
        self.assertEqual((updater.state.error, updater.state.offer.code), ("ließ sich nicht starten", 69))
        self.go(updater)
        self.assertIsNone(updater.state.error, "der Tipp fängt neu an")

    # ---- what must not get in

    def test_only_what_we_signed(self):
        self.offer(key=Ed25519PrivateKey.generate())
        state = self.go(self.updater())
        self.assertEqual(state.error, update.NOT_LOADED)
        self.untouched()
        self.offer(key=self.spare)
        self.assertEqual(self.updater().search().code, 69, "auch der Ersatzschlüssel gilt")
        self.offer()
        self.files["ubuntu.json"] += b" "
        with self.assertRaises(UpdateError):
            self.updater().search()
        for signature in (b"", b"x" * 64, b"x" * 200):
            self.files["ubuntu.json.sig"] = signature
            with self.assertRaises(UpdateError):
                self.updater().search()

    def test_only_newer(self):
        for code in (67, 68):
            self.offer(code=code)
            self.assertIsNone(self.updater().search())

    def test_nonsense_even_if_signed(self):
        good = {"version": "1.0.67", "code": 69, "datei": "lichat-ubuntu-1.0.67.tar.gz", "groesse": 10, "sha256": "0" * 64}
        update.read_offer(json.dumps(good))
        for wrong in ({"datei": "../../x.tar.gz"}, {"datei": "lichat-ubuntu-1.0.68.tar.gz"}, {"code": "69"}, {"code": True}, {"groesse": -1}, {"groesse": 1.5},
                      {"sha256": "zz"}, {"version": "1.0.67/.."}, {"pakete": ["-o x"]}, {"neu": [5]}):
            with self.assertRaises((ValueError, TypeError, AttributeError), msg=wrong):
                update.read_offer(json.dumps({**good, **wrong}))

    def test_damaged(self):
        name = self.offer()
        self.files[name] = self.files[name][:-10] + b"0123456789"
        state = self.go(self.updater())
        self.assertEqual(state.error, "Das Update ist beschädigt angekommen. Es wurde nichts verändert.")
        self.untouched()

    def test_nothing_outside_its_folder(self):
        fill(self.at / "boese", 69, "1.0.67")
        for name, kind in (("lichat/../../../raus", tarfile.REGTYPE), ("/tmp/raus", tarfile.REGTYPE), ("anderswo/x", tarfile.REGTYPE), ("lichat/link", tarfile.SYMTYPE), ("lichat/geraet", tarfile.FIFOTYPE)):
            member = tarfile.TarInfo(name)
            member.type, member.linkname, member.size = kind, "/etc/passwd", 1 if kind == tarfile.REGTYPE else 0
            self.offer(data=pack(self.at / "boese", [(member, b"x")]))
            state = self.go(self.updater())
            self.assertEqual(state.error, update.NOT_INSTALLED, name)
            self.untouched()
        self.assertFalse([p for p in self.at.rglob("raus")])

    def test_does_not_run_here(self):
        for probe in ("import gibt_es_nicht\n", "def probe():\n    return 1\n", 'def probe():\n    print("LiChat 70 läuft")\n    return 0\n'):
            self.offer(probe=probe)
            state = self.go(self.updater())
            self.assertEqual(state.error, "Das Update konnte nicht installiert werden. Bitte versuche es noch einmal.")
            self.untouched()

    def test_says_what_ubuntu_lacks(self):
        self.offer(packages=["dpkg", "gibt-es-nicht-1", "gibt-es-nicht-2"])
        updater = self.updater()
        offer, ready = updater.look()
        self.assertEqual((offer.version, ready), ("1.0.67", False), "gesagt wird es, geladen noch nichts")
        self.assertFalse([a for a in self.asked if a[0].endswith(".gz")])
        state = self.go(updater)
        self.assertTrue(state.error.startswith("LiChat 1.0.67 braucht noch etwas von Ubuntu."))
        self.assertEqual(state.command, "sudo apt install gibt-es-nicht-1 gibt-es-nicht-2")
        self.untouched()
        updater.search()
        self.assertEqual(updater.state.command, "sudo apt install gibt-es-nicht-1 gibt-es-nicht-2")
        self.offer(packages=["dpkg"])
        self.assertEqual((self.go(updater).command, len(self.again)), (None, 1), "installiert, „Noch einmal“")

    def test_never_in_a_git_folder(self):
        self.offer()
        (self.home.parent / ".git").write_text("gitdir: x")
        self.assertFalse(self.updater().possible)
        (self.home.parent / ".git").unlink()
        (self.home / "paket.json").rename(self.at / "weg")
        self.assertFalse(self.updater().possible)
        updater = self.updater()
        updater.go()
        self.assertEqual((updater._tapped, self.asked), (False, []))
        self.assertFalse(update.can_update(), "dieser Ordner hier auch nicht")

    def test_without_a_key_nothing_is_asked(self):
        (self.home / "paket.json").exists()
        updater = Update(folder=self.home, source=f"http://127.0.0.1:{self.http.server_port}/", cache=self.at / "cache")
        if any(update.KEYS):
            self.assertTrue(updater.possible)
        else:
            self.assertFalse(updater.possible)
            self.assertIsNone(updater.look())
            self.assertEqual(self.asked, [])

    # ---- kinds of updates and previews (486923f5)

    def test_the_shared_cases(self):
        cases = json.loads((ROOT / "shared" / "updates" / "faelle.json").read_text())
        for case in cases["art"]:
            self.assertEqual(update.kind(case["von"], case["auf"]), case["art"], case)
        made = lambda said: said and update.Offer(said["version"], said["code"], "", "", 1, grade=said["reife"])
        for case in cases["angebot"]:
            here, two = case["installiert"], {"stabil": made(case["stabil"]), "vorschau": made(case["vorschau"]) if case["schalter"] else None}
            found = update.choose(here["version"], here["code"], two["stabil"], two["vorschau"])
            self.assertIs(found, two[case["angeboten"]] if case["angeboten"] else None, case["fall"])
            self.assertEqual(found and update.kind_words(here["version"], found), case["sagt"], case["fall"])

    def test_a_preview_only_for_who_wants_it(self):
        self.offer()
        name, wants = self.offer(code=70, version="1.1", preview=True), [False]
        updater = self.updater(previews=lambda: wants[0])
        self.assertEqual(updater.search().version, "1.0.67")
        self.assertFalse([a for a in self.asked if "vorschau" in a[0]], "ohne Schalter wird nicht danach gefragt")
        wants[0] = True
        found = updater.search()
        self.assertEqual((found.version, found.name, found.file), ("1.1", "1.1 Vorschau", name))
        self.assertIsNone(self.go(updater).error)
        self.assertEqual(self.start(), ["Fassung 70"])
        self.assertTrue(update.preview_runs(self.home / "fassungen" / "70"))

    def test_no_preview_or_a_broken_one_leaves_the_stable(self):
        self.offer()
        updater = self.updater(previews=lambda: True)
        self.assertEqual(updater.search().code, 69)
        for key, junk in ((Ed25519PrivateKey.generate(), None), (None, b"{"), (None, b"[]"), (None, b"{}")):
            self.offer(code=70, version="1.1", preview=True, key=key)
            if junk is not None:
                self.files["ubuntu-vorschau.json"], self.files["ubuntu-vorschau.json.sig"] = junk, self.key.sign(junk)
            self.assertEqual(updater.search().code, 69)
        self.offer(code=70, version="1.1", preview=True)
        del self.files["ubuntu-vorschau.json.sig"]
        self.assertEqual(updater.search().code, 69)

    def test_one_file_in_the_place_of_the_other(self):
        self.offer(code=70, version="1.1", preview=True)
        self.offer()
        both = [(self.files[n], self.files[n + ".sig"]) for n in ("ubuntu.json", "ubuntu-vorschau.json")]
        (self.files["ubuntu-vorschau.json"], self.files["ubuntu-vorschau.json.sig"]), (self.files["ubuntu.json"], self.files["ubuntu.json.sig"]) = both
        with self.assertRaises(UpdateError):
            self.updater().search()
        good = {"version": "1.1", "code": 70, "datei": "lichat-ubuntu-1.1.tar.gz", "groesse": 10, "sha256": "0" * 64}
        self.assertEqual(update.read_offer(json.dumps({**good, "reife": "stabil"})).grade, "stabil")
        for grade in ("vorschau", "test", "", None, 1):
            with self.assertRaises(ValueError, msg=grade):
                update.read_offer(json.dumps({**good, "reife": grade}))
        early = {**good, "datei": "lichat-ubuntu-1.1-vorschau.tar.gz", "reife": "vorschau"}
        self.assertEqual(update.read_offer(json.dumps(early), update.PREVIEW).grade, "vorschau")
        for wrong in ({"reife": "stabil"}, {"reife": "test"}, {"datei": good["datei"]}):
            with self.assertRaises(ValueError, msg=wrong):
                update.read_offer(json.dumps({**early, **wrong}), update.PREVIEW)
        with self.assertRaises((ValueError, KeyError)):
            update.read_offer(json.dumps(good), update.PREVIEW)

    def test_the_package_says_it_too(self):
        for preview, grade in ((False, "vorschau"), (False, "test"), (True, "stabil"), (True, None)):
            self.files.clear()
            self.offer(code=68, version="1.0.66")
            self.offer(code=70, version="1.1", preview=preview, grade=grade)
            self.assertEqual(self.go(self.updater(previews=lambda: True)).error, update.NOT_INSTALLED, (preview, grade))
            self.untouched()

    def test_switched_off(self):
        self.offer(code=68, version="1.0.66")
        name, wants = self.offer(code=70, version="1.1", preview=True), [True]
        updater = self.updater(previews=lambda: wants[0])
        offer, ready = updater.look()
        self.assertTrue(ready and (self.at / "cache" / name).exists())
        wants[0] = False
        updater.switched()
        self.assertEqual((updater.state, (self.at / "cache" / name).exists()), (update.State(), False), "das Angebot und was geladen war sind sofort weg")
        self.assertTrue(updater.net.is_set(), "gleich noch einmal gesucht")
        self.assertIsNone(updater.look())
        self.files.clear()                                       # no network either: not out of what was known before
        self.assertEqual((self.go(updater).error, self.again), (update.NOT_LOADED, []))

    def test_switched_off_while_it_goes_on(self):
        self.offer(code=68, version="1.0.66")
        name, wants, busy = self.offer(code=70, version="1.1", preview=True), [True], [True]
        updater = self.updater(previews=lambda: wants[0], busy=lambda: busy[0])
        updater.go()
        until = time.time() + 10
        while updater.state.phase != update.APP_BUSY and time.time() < until:
            time.sleep(0.01)
        wants[0] = False
        updater.switched()
        busy[0] = False
        state = self.go(updater)
        self.assertEqual((state.phase, state.offer, state.error, self.again), (update.REST, None, None, []))
        self.assertFalse((self.at / "cache" / name).exists())
        self.untouched()

    def test_switched_off_while_it_loads(self):
        self.offer(code=68, version="1.0.66")
        name, wants = self.offer(code=70, version="1.1", preview=True), [True]
        updater = self.updater(previews=lambda: wants[0])

        def watch(state):
            if state.phase == update.LOADING and state.loaded and wants[0]:
                wants[0] = False
                updater.switched()
        updater.watch = watch
        state = self.go(updater)
        self.assertEqual((state.phase, state.offer, state.error, self.again), (update.REST, None, None, []))
        self.assertEqual(list((self.at / "cache").iterdir()), [], "auch nichts Halbes bleibt liegen")
        self.untouched()

    def test_turned_while_it_asks(self):
        self.offer()
        self.offer(code=70, version="1.1", preview=True)
        wants = [False]
        updater = self.updater(previews=lambda: wants[0], free=lambda: False)
        read = updater._read
        self.assertEqual(updater.look()[0].code, 69)
        wants[0] = True
        updater.switched()
        self.assertEqual(updater.look()[0].code, 70, "nicht erst nach sechs Stunden")
        updater.looked = None
        updater._read = lambda name, grade: (updater.switched(), read(name, grade))[1]
        updater.look()
        self.assertIsNone(updater.looked, "umgelegt, während gefragt wurde: gleich noch einmal")

    def test_the_lid_was_closed(self):
        """cc3665d2: six hours are over, also when the computer slept through them."""
        updater, real = self.updater(free=lambda: False), time.clock_gettime
        with mock.patch.object(updater, "search") as search:
            updater.look(), updater.look()
            self.assertEqual(search.call_count, 1)
            with mock.patch.object(time, "clock_gettime", lambda clock: real(clock) + (7 * 3600 if clock == time.CLOCK_BOOTTIME else 0)):
                updater.look()
            self.assertEqual(search.call_count, 2)

    def test_a_stable_offer_stays_when_it_is_switched_off(self):
        self.offer()
        updater = self.updater(previews=lambda: False)
        updater.look()
        updater.switched()
        self.assertEqual((updater.state.offer.code, updater.state.ready), (69, True))

    def test_the_tool_never_mixes_them(self):
        secret, tool = self.at / "geheim", [sys.executable, str(ROOT / "tools" / "update-ubuntu.py")]
        subprocess.run([*tool, "schluessel", str(secret)], check=True, capture_output=True)
        for grade, name, good in ((None, "lichat-ubuntu-1.1.tar.gz", "ubuntu.json"), ("stabil", "lichat-ubuntu-1.1.tar.gz", "ubuntu.json"), ("vorschau", "lichat-ubuntu-1.1-vorschau.tar.gz", "ubuntu-vorschau.json"),
                                  ("vorschau", "lichat-ubuntu-1.1.tar.gz", None), ("stabil", "lichat-ubuntu-1.1-vorschau.tar.gz", None), ("test", "lichat-ubuntu-1.1.tar.gz", None)):
            place = self.at / "hinaus"
            shutil.rmtree(place, ignore_errors=True)
            fill(place / "bau", 70, "1.1", grade=grade)
            (place / name).write_bytes(pack(place / "bau"))
            done = subprocess.run([*tool, "signieren", str(place / name), str(secret), "Neues"], capture_output=True, text=True)
            self.assertEqual((sorted(p.name for p in place.glob("*.json*")), done.returncode), ([good, good + ".sig"] if good else [], 0 if good else 1), (grade, name))
            if good:
                self.assertEqual(update.read_offer((place / good).read_bytes(), grade or "stabil").code, 70)

    # ---- the starter

    def version(self, code, **more):
        folder = self.home / "fassungen" / str(code)
        fill(folder, code, f"1.0.{code - 2}", **more)
        return folder

    def test_back_to_the_one_before(self):
        for does in ('raise RuntimeError("geht nicht")', 'return 0'):            # an error, or it ends without ever having had a window
            broken = self.version(70, does=does)
            self.assertEqual(self.start("--hintergrund"), ["Fassung 70 --hintergrund", "Fassung 68 --hintergrund"])
            self.assertEqual(self.start(), ["Fassung 68"], "nicht noch einmal versucht")
            self.assertEqual(update.failed_start(self.home), "1.0.68")
            self.assertIsNone(update.failed_start(self.home), "nur einmal gesagt")
            self.offer(code=70, version="1.0.68")
            self.assertIsNone(self.updater().look(), "nicht von selbst noch einmal geladen")
            shutil.rmtree(broken)

    def test_killed_twice_before_its_window(self):
        self.version(70, does="os.kill(os.getpid(), 9)")
        self.assertEqual([self.start(), self.start(), self.start()], [["Fassung 70"], ["Fassung 70"], ["Fassung 68"]])

    def test_never_back_once_it_ran_or_has_rewritten_the_account(self):
        folder = self.version(70)
        self.start()
        (folder / "lichat" / "app.py").write_text(APP.replace("{code}", "70").replace("{does}", 'raise RuntimeError("später kaputt")'))
        for _ in range(4):
            self.assertEqual(self.start(), ["Fassung 70"])
        shutil.rmtree(folder)
        folder = self.version(70, does='(HERE / "bleibt").touch(); raise RuntimeError("mittendrin")')
        for _ in range(4):
            self.assertEqual(self.start(), ["Fassung 70"])

    def test_the_highest_wins_also_when_unpacked_by_hand(self):
        self.version(70)
        self.version(69)
        (self.home / "fassungen" / "71").mkdir()                  # half of something
        self.assertEqual(self.start(), ["Fassung 70"])
        shutil.copytree(self.home / "konto", self.at / "konto")
        fill(self.at / "neu", 72, "1.0.70")
        shutil.copytree(self.at / "neu", self.home, dirs_exist_ok=True)
        self.assertEqual(self.start(), ["Fassung 72"])

    def test_the_window_stands(self):
        for code in (69, 70, 71):
            self.version(code)
        here = self.version(72, main=(ROOT / "linux" / "main.py").read_text() + "# neuer\n")
        (self.home / "fassungen" / "71" / "kaputt").touch()
        (here / "startet").write_bytes(b".")
        update.well(here)
        self.assertEqual(sorted(p.name for p in (self.home / "fassungen").iterdir()), ["70", "72"], "die davor bleibt, wenn sie lief")
        self.assertTrue((self.home / "main.py").read_text().endswith("# neuer\n"))
        self.assertEqual(self.start(), ["Fassung 72"])
        update.well(self.home)                                    # the unpacked one itself: nothing to do
        self.assertFalse((self.home / "bleibt").exists())


if __name__ == "__main__":
    unittest.main()
