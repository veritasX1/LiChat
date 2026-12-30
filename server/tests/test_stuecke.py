"""Large attachments in pieces (a7f06566), straight into the WSGI app.  Run:  python3 tests/test_stuecke.py"""

import io
import json
import os
import sys
import threading
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

import test_api  # noqa: E402
from lichat_server import app as app_module, stuecke  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

M = 1024 * 1024

class Pieces(unittest.TestCase):
    # Not a subclass: its tests would run here again.
    tearDown, call = test_api.ApiTest.tearDown, test_api.ApiTest.call
    raw, account = test_api.ApiTest.raw, test_api.ApiTest.account

    def setUp(self):
        test_api.ApiTest.setUp(self)
        room = mock.patch.object(stuecke.shutil, "disk_usage", lambda _: types.SimpleNamespace(total=100 * 1024 * M, free=50 * 1024 * M))
        room.start()                       # not the disk of whoever runs the tests (be68d914)
        self.addCleanup(room.stop)
        self.device, self.erika = self.account("erika")
        _, self.bernd = self.account("bernd")

    def begin(self, size, token=None, **more):
        return self.call("POST", "/v1/anhaenge/teile", {"groesse": size, **more}, token=token or self.erika)

    def piece(self, there, start, data, token=None, length=None):
        status, _, body = self.raw("PUT", f"/v1/anhaenge/{there}/teil?ab={start}", data, token=token or self.erika, length=length)
        return status, json.loads(body)

    def get(self, there, part=None, token=None):
        environ = {"REQUEST_METHOD": "GET", "PATH_INFO": f"/v1/anhaenge/{there}", "wsgi.input": io.BytesIO(), "REMOTE_ADDR": "198.51.100.1",
                   "HTTP_AUTHORIZATION": "Bearer " + (token or self.bernd)}
        if part:
            environ["HTTP_RANGE"] = part
        said = {}
        body = b"".join(self.app(environ, lambda status, headers: said.update(status=int(status[:3]), headers=dict(headers))))
        return said["status"], said["headers"], body

    def how_far(self, there, token=None):
        return self.call("GET", f"/v1/anhaenge/{there}/teil", token=token or self.erika)

    def files(self):
        return sorted(p.name for p in (self.app.store.dir / "anhaenge").iterdir())

    def again(self):
        """The server starts anew on the same data."""
        self.app.store.db.close()
        self.app = create_app(self.tmp.name, clock=self.clock, public="https://chat.example.org/")

    def test_there_and_back(self):
        data = os.urandom(300_000)
        status, begun = self.begin(len(data))
        self.assertEqual((status, begun["da"], begun["stueck"]), (200, 0, stuecke.PIECE_BYTES))
        there = begun["id"]
        self.assertEqual(self.piece(there, 0, data[:100_000]), (200, {"id": there, "da": 100_000}))
        self.assertEqual(self.get(there)[0], 404, "nobody gets half of it")
        self.assertEqual(self.piece(there, 50_000, b"x" * 10), (409, {"error": "Es geht an anderer Stelle weiter", "da": 100_000}))
        self.assertEqual(self.piece(there, 100_000, data[100_000:] + b"x")[0], 409, "more than was said")
        self.assertEqual(self.piece(there, 100_000, data[100_000:]), (200, {"id": there, "da": len(data)}))
        for _ in range(2):                                    # the answer was lost: the same once more
            self.assertEqual(self.piece(there, 100_000, data[100_000:]), (200, {"id": there, "da": len(data)}))
        self.assertEqual(self.how_far(there), (200, {"id": there, "da": len(data)}))
        self.assertEqual(self.files(), [there])
        self.assertEqual(self.app.store.db.execute("SELECT COUNT(*) FROM attachments").fetchone()[0], 1)
        self.assertEqual(self.get(there)[::2], (200, data))
        status, headers, body = self.get(there, "bytes=299000-")
        self.assertEqual((status, body, headers["Content-Range"], headers["Content-Length"]), (206, data[299_000:], "bytes 299000-299999/300000", "1000"))
        self.assertEqual(self.get(there, "bytes=10-19")[2], data[10:20])
        self.assertEqual(self.get(there, "bytes=300000-")[0], 416)

    def test_only_whoever_began_it(self):
        there = self.begin(100)[1]["id"]
        self.assertEqual(self.piece(there, 0, b"x" * 10, token=self.bernd)[0], 404)
        self.assertEqual(self.how_far(there, token=self.bernd)[0], 404)
        self.call("DELETE", f"/v1/anhaenge/{there}", token=self.bernd)
        self.assertEqual(self.how_far(there), (200, {"id": there, "da": 0}))
        self.assertEqual(self.piece("0" * 32, 0, b"x")[0], 404)
        self.assertEqual(self.raw("PUT", f"/v1/anhaenge/{there}/teil", b"x", token=self.erika)[0], 400)
        self.assertEqual(self.piece(there, 0, b"", length=stuecke.PIECE_BYTES + 1)[0], 413)
        for size in (0, -1, "5", True, None):
            self.assertEqual(self.begin(size)[0], 400, size)

    def test_broken_off_and_restarted(self):
        data = os.urandom(600_000)
        there = self.begin(len(data))[1]["id"]
        self.assertEqual(self.piece(there, 0, data[:400_000], length=500_000), (400, {"error": "Stück unvollständig", "da": 400_000}))
        with open(self.app.store.pieces.path(there), "ab") as f:
            f.write(b"left behind by a crash")
        self.again()
        self.assertEqual(self.how_far(there)[1]["da"], 400_000)
        self.assertEqual(self.piece(there, 400_000, data[400_000:])[0], 200)
        self.assertEqual(self.get(there)[2], data)

    def test_the_server_ends_in_the_last_step(self):
        """Michelle 28.12.: all bytes were there, „da“ said so, and it never became an attachment."""
        def before(_pieces, _attachment):
            raise SystemExit
        def halfway(pieces, attachment):
            pieces.path(attachment).rename(pieces.store.attachment_path(attachment))
            raise SystemExit
        for ends in (before, halfway):
            for restarted in (True, False):
                for tidied in (True, False):
                    data = os.urandom(300_000)
                    there = self.begin(len(data), einmal=1)[1]["id"]
                    self.piece(there, 0, data[:200_000])
                    with mock.patch.object(stuecke.Pieces, "_finish", ends), self.assertRaises(SystemExit):
                        self.piece(there, 200_000, data[200_000:])
                    if tidied:
                        with mock.patch.object(stuecke.Pieces, "purge"):
                            self.app.store.forget_orphans()
                    if restarted:
                        self.again()
                        self.assertEqual(self.get(there)[::2], (200, data), "auch wenn niemand nachfragt")
                    self.assertEqual(self.how_far(there)[1]["da"], len(data))
                    self.assertEqual(self.piece(there, 200_000, data[200_000:])[1], {"id": there, "da": len(data)})
                    self.assertEqual(self.get(there)[::2], (200, data))
                    self.assertEqual(self.app.store.db.execute("SELECT COUNT(*) FROM teile").fetchone()[0], 0)
                    self.assertEqual(self.app.store.db.execute("SELECT people FROM once WHERE id = ?", (there,)).fetchone(), (1,))

    def test_the_file_is_gone(self):
        there = self.begin(1000)[1]["id"]
        with mock.patch.object(stuecke.Pieces, "_finish", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.piece(there, 0, b"x" * 1000)
        self.app.store.pieces.path(there).unlink()
        self.again()
        self.assertEqual(self.how_far(there)[0], 404, "die App beginnt neu")

    def test_two_at_once_do_not_mix(self):
        data = os.urandom(M)
        there = self.begin(len(data))[1]["id"]
        reached, go_on = threading.Event(), threading.Event()

        class Stuck(io.BytesIO):               # a connection that hangs in the middle of a piece
            def read(self, size=-1):
                if self.tell():
                    reached.set()
                    go_on.wait(10)
                    return b"\0" * size
                return super().read(size)
        outcome = []

        def first():
            try:
                self.app.store.pieces.add(self.device, there, 0, Stuck(data), len(data))
            except stuecke.Elsewhere as error:
                outcome.append(error.there)
            self.app.store.db.close()
        old = threading.Thread(target=first)
        old.start()
        self.assertTrue(reached.wait(10))
        status, said = self.piece(there, 0, data)
        self.assertEqual(status, 409)
        self.assertEqual(self.how_far(there)[1]["da"], said["da"])
        self.assertEqual(self.piece(there, said["da"], data[said["da"]:said["da"] + 1000])[0], 200)
        go_on.set()
        old.join(10)
        self.assertEqual(outcome, [said["da"] + 1000], "the old one may not write any more")
        self.assertEqual(self.piece(there, said["da"] + 1000, data[said["da"] + 1000:])[0], 200)
        self.assertEqual(self.get(there)[2], data)

    def test_an_older_try_cuts_nothing_off(self):
        """The same piece twice; the older connection gets to the file only when the newer one is through (323e61fa)."""
        data, half = os.urandom(5000), 2500
        for whole in (False, True):               # the newer one brings half of it, or all
            with self.subTest(whole=whole):
                there = self.begin(len(data))[1]["id"]
                pieces, inside, go_on, outcome, real = self.app.store.pieces, threading.Event(), threading.Event(), [], open

                def late(path, mode="r", *more, **named):
                    file = real(path, mode, *more, **named)
                    if threading.current_thread() is old:
                        inside.set()
                        go_on.wait(10)
                    return file

                def first():
                    try:
                        outcome.append(pieces.add(self.device, there, 0, io.BytesIO(data[:half]), half))
                    except stuecke.Elsewhere as error:
                        outcome.append(("Elsewhere", error.there))
                    self.app.store.db.close()
                old = threading.Thread(target=first)
                with mock.patch.object(stuecke, "open", late, create=True):
                    old.start()
                    self.assertTrue(inside.wait(10))
                    self.assertEqual(self.piece(there, 0, data if whole else data[:half])[0], 200)
                    go_on.set()
                    old.join(10)
                self.assertEqual(outcome, [("Elsewhere", len(data) if whole else half)])
                if not whole:
                    self.assertEqual(self.piece(there, half, data[half:])[0], 200)
                self.assertEqual(self.get(there)[2], data)

    def test_a_file_shorter_than_it_should_be_is_no_attachment(self):
        """Cut off by whatever: it goes on where the file really ends."""
        data = os.urandom(5000)
        there = self.begin(len(data))[1]["id"]
        self.assertEqual(self.piece(there, 0, data[:3000])[0], 200)
        os.truncate(self.app.store.pieces.path(there), 1000)
        status, said = self.piece(there, 3000, data[3000:])
        self.assertEqual((status, said["da"]), (409, 1000))
        self.assertEqual(self.how_far(there)[1]["da"], 1000)
        self.assertEqual(self.piece(there, 1000, data[1000:])[0], 200)
        self.assertEqual(self.get(there)[2], data)

    def test_room_is_set_aside(self):
        limits = self.app.store.pieces.limits
        limits.one, limits.device = 1000, 1500
        status, said = self.begin(1001)
        self.assertEqual((status, said["error"]), (413, "Dieser Server nimmt Anhänge bis 1 MB."))
        there = self.begin(1000)[1]["id"]
        self.assertEqual(self.begin(600)[0], 413, "nothing of the first is here yet, but its place is taken")
        self.assertEqual(self.raw("PUT", "/v1/anhaenge", b"x" * 600, token=self.erika)[0], 413)
        self.assertEqual(self.begin(600, token=self.bernd)[0], 200)
        self.call("DELETE", f"/v1/anhaenge/{there}", token=self.erika)
        self.assertEqual(self.how_far(there)[0], 404)
        self.assertFalse(self.app.store.pieces.path(there).exists())
        self.assertEqual(self.begin(1000)[0], 200, "given up: free at once")
        limits.device = 10 ** 9
        for _ in range(stuecke.UNFINISHED_OPEN - 1):
            self.assertEqual(self.begin(1)[0], 200)
        self.assertEqual(self.begin(1)[0], 429)

    def test_the_disk_keeps_its_share(self):
        disk = types.SimpleNamespace(total=100 * 1024 * M, free=11 * 1024 * M)
        with mock.patch.object(stuecke.shutil, "disk_usage", lambda _: disk):
            self.assertEqual(self.begin(600 * M)[0], 200)
            status, said = self.begin(600 * M)
            self.assertEqual((status, said["error"]), (507, "Auf dem Server ist gerade nicht genug Platz für diesen Anhang."))
            disk.free = 5 * 1024 * M
            self.assertEqual(self.raw("PUT", "/v1/anhaenge", b"photo", token=self.erika)[0], 200, "a photo still goes")
            disk.free = 1024 * M
            self.assertEqual(self.raw("PUT", "/v1/anhaenge", b"photo", token=self.erika)[0], 507)

    def test_left_alone_it_goes_after_two_days(self):
        there, other = self.begin(1000)[1]["id"], self.begin(1000)[1]["id"]
        self.clock.now += 47 * 3600
        self.piece(there, 0, b"x" * 10)
        os.utime(self.app.store.pieces.path(there), (1, 1))
        self.clock.now += 2 * 3600
        self.app.store.purge()
        self.assertEqual(self.how_far(there)[1]["da"], 10)
        self.assertEqual(self.how_far(other)[0], 404)
        self.assertEqual(self.files(), [there + ".teil"])

    def test_signed_out(self):
        there = self.begin(1000)[1]["id"]
        with self.app.store.lock:
            self.app.store._forget_device(self.device)
        os.utime(self.app.store.pieces.path(there), (1, 1))
        self.app.store.purge()
        self.assertEqual(self.files(), [])

    def test_once(self):
        there = self.begin(1000, einmal=1)[1]["id"]
        self.piece(there, 0, b"x" * 1000)
        self.assertEqual(len(self.get(there, "bytes=0-99")[2]), 100)
        self.assertEqual(len(self.get(there, "bytes=100-")[2]), 900, "fetching it, in whatever parts, deletes nothing")
        self.assertEqual(self.call("POST", f"/v1/anhaenge/{there}/gesehen", {}, token=self.bernd)[0], 200)
        self.assertEqual(self.get(there, "bytes=0-99")[0], 404)

    def test_an_older_app_is_told(self):
        there = self.begin(1000)[1]["id"]
        self.piece(there, 0, b"x" * 1000)
        with mock.patch.object(app_module, "ATTACHMENT_BYTES", 999):
            status, _, body = self.get(there)
            self.assertEqual(status, 426)
            self.assertIn("aktualisiere LiChat", json.loads(body)["error"])
            self.assertEqual(self.get(there, "bytes=0-")[0], 206)

    def test_the_operator_decides(self):
        said = self.call("GET", "/v1/server")[1]["anhang"]
        self.assertEqual(said, {"groesse": 2 * 1024 * M, "stueck": 8 * M})
        limits = stuecke.Limits.from_settings({"LICHAT_ANHANG_GROESSE": "500 MB", "LICHAT_ANHANG_JE_GERAET": "1,5G", "LICHAT_PLATTE_FREI": "20 %"})
        self.assertEqual((limits.one, limits.device, limits.free), (500 * M, 1536 * M, 20))
        for wrong in ({"LICHAT_ANHANG_GROESSE": "viel"}, {"LICHAT_PLATTE_FREI": "95"}):
            with self.assertRaises(SystemExit):
                stuecke.Limits.from_settings(wrong)


if __name__ == "__main__":
    unittest.main()
