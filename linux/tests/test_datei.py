"""Large attachments (a7f06566): never whole in memory, the format as before. Invented people, a server in this process."""
import hashlib
import os
import subprocess
import tempfile
import time
import tracemalloc
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from test_account import Base

from lichat import account as account_module, datei, stuecke
from lichat.account import LiChatError
from lichat_server import app as server_app

KEY, NONCE, MAGIC = bytes(range(32)), bytes(range(12)), b"LICHATA1"
MB = 1 << 20


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lichat-test-")
        self.addCleanup(self.tmp.cleanup)
        self.at = Path(self.tmp.name)

    def test_same_as_in_memory(self):
        for size in (0, 1, 15, 16, 17, MB - 1, MB, MB + 1, 3 * MB + 5):
            data = os.urandom(size)
            (self.at / "a").write_bytes(data)
            digest, seen = datei.seal(self.at / "a", self.at / "b", KEY, NONCE, MAGIC)
            sealed = (self.at / "b").read_bytes()
            self.assertEqual(sealed, NONCE + AESGCM(KEY).encrypt(NONCE, data, MAGIC))
            self.assertEqual((digest, seen), (hashlib.sha256(sealed).hexdigest(), size))
            datei.unseal(self.at / "b", self.at / "c", KEY, digest, MAGIC)
            self.assertEqual((self.at / "c").read_bytes(), data)
            self.assertEqual((self.at / "b").stat().st_mode & 0o777, 0o600)

    def test_altered_leaves_nothing(self):
        (self.at / "a").write_bytes(os.urandom(MB + 100))
        digest, _ = datei.seal(self.at / "a", self.at / "b", KEY, NONCE, MAGIC)
        good = (self.at / "b").read_bytes()
        for at in (0, 12, MB + 50, len(good) - 1):
            bad = bytearray(good)
            bad[at] ^= 1
            (self.at / "b").write_bytes(bad)
            for said in (digest, hashlib.sha256(bad).hexdigest()):          # even with the checksum of the altered file the key says no
                with self.assertRaises(datei.Altered):
                    datei.unseal(self.at / "b", self.at / "c", KEY, said, MAGIC)
        for short in (good[:20], good[:-1]):
            (self.at / "b").write_bytes(short)
            with self.assertRaises(datei.Altered):
                datei.unseal(self.at / "b", self.at / "c", KEY, digest, MAGIC)
        self.assertEqual(sorted(p.name for p in self.at.iterdir()), ["a", "b"])


class Large(Base):
    def pair(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.set_file_names(True)
        return cid, erika, bernd

    def big(self, size):
        path = self.root / "Messung.bin"
        with open(path, "wb") as out:
            for _ in range(size // MB):
                out.write(os.urandom(MB))
        return path

    def test_through_files_there_and_back(self):
        cid, erika, bernd = self.pair()
        path = self.big(60 * MB)
        steps = []
        tracemalloc.start()
        erika.send_attachment(cid, path, "Messung.bin", "application/octet-stream", "datei", changed=lambda: steps.extend(erika.uploads.values()))
        bernd.fetch()
        info = bernd.chats[cid]["messages"][-1]["anhang"]
        got = []
        opened = bernd.open_into(info, self.root / "da", progress=lambda n, all_: got.append((n, all_)))
        most = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        self.assertLess(most, 20 * MB, "nie die ganze Datei im Speicher")
        self.assertEqual(datei.digest_of(opened), datei.digest_of(path))
        self.assertEqual((info["groesse"], info["name"]), (60 * MB, "Messung.bin"))
        self.assertTrue(steps and max(steps) == 1.0 and got[-1][0] == got[-1][1])
        self.assertEqual(bernd.open_attachment(info)[:MB], path.read_bytes()[:MB], "der alte Weg liest dasselbe")
        there = self.person("erna")
        other = bernd.start(["erna"])
        there.fetch()
        bernd.forward(cid, bernd.chats[cid]["messages"][-1]["mid"], other)
        there.fetch()
        again = there.chats[other]["messages"][-1]["anhang"]
        self.assertNotEqual(again["schluessel"], info["schluessel"])
        self.assertEqual(datei.digest_of(there.open_into(again, self.root / "weiter")), datei.digest_of(path))
        for person in (erika, bernd, there):
            self.assertFalse([p for p in (person.folder / "anhaenge").iterdir() if ".tmp" in p.name])

    def test_a_video_from_a_file_loses_its_place(self):
        cid, erika, bernd = self.pair()
        clip = self.root / "clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=5:duration=1", "-metadata", "location=+48.1+11.5/",
                        "-metadata", "title=Geheim", str(clip)], check=True)
        self.assertIn(b"Geheim", clip.read_bytes())
        erika.send_attachment(cid, clip, "clip.mov", "video/quicktime", "video")
        bernd.fetch()
        info = bernd.chats[cid]["messages"][-1]["anhang"]
        data = bernd.open_into(info, self.root / "da").read_bytes()
        self.assertEqual((info["mime"], info["name"]), ("video/mp4", "Video.mp4"))
        self.assertTrue(b"ftyp" in data[:16] and b"Geheim" not in data and b"+48.1" not in data)
        self.assertIn(b"Geheim", clip.read_bytes(), "das Original bleibt, wie es ist")

    def test_broken_off_or_altered_leaves_nothing(self):
        cid, erika, bernd = self.pair()
        erika.send_attachment(cid, self.big(3 * MB), "Messung.bin", "application/octet-stream", "datei")
        bernd.fetch()
        info = bernd.chats[cid]["messages"][-1]["anhang"]
        folder = bernd.folder / "anhaenge"
        here = lambda: [p.name for p in folder.iterdir()] if folder.exists() else []
        with self.assertRaises(account_module.UploadCancelled):
            bernd.open_into(info, self.root / "da", cancelled=lambda: True)
        self.assertEqual((here(), (self.root / "da").exists()), ([info["id"] + ".teil"], False))
        kept = next((self.root / "server" / "anhaenge").iterdir())
        good = kept.read_bytes()
        kept.write_bytes(good[:-1] + bytes([good[-1] ^ 1]))
        with self.assertRaises(LiChatError):
            bernd.open_into(info, self.root / "da")
        self.assertEqual((here(), (self.root / "da").exists()), ([], False))
        kept.write_bytes(good)
        bernd.open_into(info, self.root / "da")
        self.assertEqual(here(), [info["id"]])

    def test_no_room_and_too_large_say_so_before_anything_is_written(self):
        cid, erika, _ = self.pair()
        path = self.big(2 * MB)
        old = account_module.DISK_SPARE
        self.addCleanup(setattr, account_module, "DISK_SPARE", old)
        account_module.DISK_SPARE = 1 << 60
        with self.assertRaisesRegex(LiChatError, "nicht genug Platz"):
            erika.send_attachment(cid, path, "a.bin", "application/octet-stream", "datei")
        account_module.DISK_SPARE = old
        with open(path, "r+b") as grow:
            grow.truncate(3 << 30)
        with self.assertRaisesRegex(LiChatError, "Dein Server nimmt höchstens 2 GB"):
            erika.send_attachment(cid, path, "a.bin", "application/octet-stream", "datei")
        self.assertFalse(erika.chats[cid]["messages"])

    # ------------------------------------------------------------------ a7f06566: it goes on where it stopped

    def quick(self):
        self.addCleanup(setattr, stuecke, "AGAIN_S", stuecke.AGAIN_S)
        stuecke.AGAIN_S = (0.01,) * 3

    def pieces_seen(self, account, fail=lambda number: False):
        """Counts the bytes that really go up; [fail](nr of the piece): the line breaks in its middle."""
        real, seen = account.server._raw, []

        def raw(method, path, data, *args, **more):
            if method == "PUT" and "/teil" in path:
                seen.append((data.start, data.length))
                if fail(len(seen)):
                    real(method, path, data._replace(length=data.length // 2), *args, **more).close()
                    raise account_module.unreachable(OSError("weg"))
            return real(method, path, data, *args, **more)
        account.server._raw = raw
        self.addCleanup(account.server.__dict__.pop, "_raw", None)
        return seen

    def test_up_with_breaks(self):
        self.quick()
        cid, erika, bernd = self.pair()
        path = self.big(40 * MB)
        seen = self.pieces_seen(erika, lambda number: number in (2, 4, 5))
        shares = []
        erika.send_attachment(cid, path, "Messung.bin", "application/octet-stream", "datei", changed=lambda: shares.extend(erika.uploads.values()))
        self.assertEqual(seen[:4], [(0, 8 * MB), (8 * MB, 8 * MB), (12 * MB, 8 * MB), (20 * MB, 8 * MB)], "nur das Fehlende noch einmal")
        self.assertNotIn("hoch", erika.chats[cid]["messages"][-1])
        self.assertGreater(len(shares), 5)
        bernd.fetch()
        info = bernd.chats[cid]["messages"][-1]["anhang"]
        self.assertNotIn("hoch", bernd.chats[cid]["messages"][-1])
        self.assertEqual(datei.digest_of(bernd.open_into(info, self.root / "da")), datei.digest_of(path))

    def test_up_goes_on_after_a_restart(self):
        self.quick()
        cid, erika, bernd = self.pair()
        path = self.big(40 * MB)
        self.pieces_seen(erika, lambda number: number >= 3)
        with self.assertRaises(LiChatError):
            erika.send_attachment(cid, path, "Messung.bin", "application/octet-stream", "datei")
        mine = erika.chats[cid]["messages"][-1]
        self.assertEqual(mine["status"], "fehler")
        there = next(p for p in (self.root / "server" / "anhaenge").iterdir()).stat().st_size
        self.assertGreater(there, 16 * MB)
        path.unlink()                              # the sealed copy is all it needs
        erika = self.reopen(erika)
        moved = []
        erika.moved = lambda: moved.append(1)
        seen = self.pieces_seen(erika)
        self.assertEqual(erika.resend_failed(), 1)
        self.assertEqual(seen[0][0], there)
        self.assertTrue(moved, "das Fenster erfährt es")
        bernd.fetch()
        self.assertEqual(bernd.open_into(bernd.chats[cid]["messages"][-1]["anhang"], self.root / "da").stat().st_size, 40 * MB)

    def test_up_when_the_server_forgot_it(self):
        self.quick()
        cid, erika, bernd = self.pair()

        def forget(number):
            if number == 3:
                self.app.store.pieces.give_up("erika", erika.chats[cid]["messages"][-1]["hoch"])
        seen = self.pieces_seen(erika, forget)
        erika.send_attachment(cid, self.big(20 * MB), "Messung.bin", "application/octet-stream", "datei")
        self.assertEqual([at for at, _ in seen], [0, 8 * MB, 16 * MB, 0, 8 * MB, 16 * MB])
        self.assertEqual(len(list((self.root / "server" / "anhaenge").iterdir())), 1)

    def test_cancelled_up_frees_the_place(self):
        cid, erika, _ = self.pair()

        def stop():
            if any(v > 0.4 for v in erika.uploads.values()):
                erika.cancel_upload(next(iter(erika.uploads)))
        self.assertEqual(erika.send_attachment(cid, self.big(40 * MB), "Messung.bin", "application/octet-stream", "datei", changed=stop), {})
        self.assertFalse(erika.chats[cid]["messages"])
        until = time.time() + 5
        while list((self.root / "server" / "anhaenge").iterdir()) and time.time() < until:
            time.sleep(0.05)
        self.assertEqual(list((self.root / "server" / "anhaenge").iterdir()), [])
        self.assertEqual(list((erika.folder / "anhaenge").iterdir()), [])

    def test_down_with_breaks_and_stopped(self):
        self.quick()
        cid, erika, bernd = self.pair()
        path = self.big(40 * MB)
        erika.send_attachment(cid, path, "Messung.bin", "application/octet-stream", "datei")
        bernd.fetch()
        info = bernd.chats[cid]["messages"][-1]["anhang"]

        def stop():
            if bernd.downloads.get(info["id"], 0) > 0.5:
                bernd.cancel_download(info["id"])
        self.assertIsNone(bernd.fetch_shown(info, self.root / "da", stop))
        self.assertEqual((bernd.downloads, (self.root / "da").exists()), ({}, False))
        part = bernd.folder / "anhaenge" / (info["id"] + ".teil")
        half = part.stat().st_size
        self.assertGreater(half, 20 * MB)
        real, asked, sent = bernd.server._raw, [], []

        def raw(method, path_, *args, start=None, **more):
            answer = real(method, path_, *args, start=start, **more)
            if start is not None:
                asked.append(start)
                if len(asked) < 3:                    # the line breaks twice more
                    read, left = answer.read, [2 * MB]

                    def short(size=-1):
                        if left[0] <= 0:
                            raise OSError("weg")
                        data = read(size)
                        left[0] -= len(data)
                        return data
                    answer.read = short
            return answer
        bernd.server._raw = raw
        opened = bernd.fetch_shown(info, self.root / "da", lambda: sent.append(dict(bernd.downloads)))
        self.assertEqual(asked, [half, half + 2 * MB, half + 4 * MB])
        self.assertEqual(datei.digest_of(opened), datei.digest_of(path))
        self.assertFalse(part.exists())

    def test_down_the_rest_is_wrong(self):
        """What lies here from before does not belong to it: thrown away, the next try gets it."""
        cid, erika, bernd = self.pair()
        path = self.big(3 * MB)
        erika.send_attachment(cid, path, "Messung.bin", "application/octet-stream", "datei")
        bernd.fetch()
        info = bernd.chats[cid]["messages"][-1]["anhang"]
        folder = bernd.folder / "anhaenge"
        folder.mkdir(exist_ok=True)
        for wrong in (b"x" * MB, b"x" * 4 * MB):
            (folder / (info["id"] + ".teil")).write_bytes(wrong)
            try:
                bernd.open_into(info, self.root / "da")
            except LiChatError:
                bernd.open_into(info, self.root / "da")
            self.assertEqual(datei.digest_of(self.root / "da"), datei.digest_of(path))
            (folder / info["id"]).unlink()
            (self.root / "da").unlink()

    def test_an_older_server(self):
        """No pieces, no Range: as before, up to 100 MB."""
        cid, erika, bernd = self.pair()
        about = self.app.about
        self.app.routes = [(verb, pattern, (lambda env, body, me: {k: v for k, v in about(env, body, me).items() if k != "anhang"}) if pattern == "/v1/server" else handler, signed)
                           for verb, pattern, handler, signed in self.app.routes if "teil" not in pattern]
        path = self.big(20 * MB)
        erika.send_attachment(cid, path, "Messung.bin", "application/octet-stream", "datei")
        bernd.fetch()
        info = bernd.chats[cid]["messages"][-1]["anhang"]
        folder = bernd.folder / "anhaenge"
        folder.mkdir(exist_ok=True)
        (folder / (info["id"] + ".teil")).write_bytes(b"x" * MB)
        with mock.patch.object(server_app, "part_of", lambda asked, size: None):
            self.assertEqual(datei.digest_of(bernd.open_into(info, self.root / "da")), datei.digest_of(path))
        with open(path, "r+b") as grow:
            grow.truncate(101 * MB)
        with self.assertRaisesRegex(LiChatError, "höchstens 100"):
            erika.send_attachment(cid, path, "a.bin", "application/octet-stream", "datei")

    def test_more_than_was_announced(self):
        """Michelle 28.12.: 1 KB announced, 2 GB sent – and all of it went into the folder in memory."""
        self.quick()
        cid, erika, bernd = self.pair()
        path = self.big(20 * MB)
        erika.send_attachment(cid, path, "Messung.bin", "application/octet-stream", "datei")
        bernd.fetch()
        info = bernd.chats[cid]["messages"][-1]["anhang"]
        folder = bernd.folder / "anhaenge"
        real, read = bernd.server._raw, []

        def raw(*args, **more):
            answer = real(*args, **more)
            whole = answer.read
            answer.read = lambda *size: (data := whole(*size), read.append(len(data)))[0]
            if hides:
                answer.headers = {}
            return answer
        bernd.server._raw = raw
        for hides in (False, True):                       # the server says how much comes, or it does not
            for size in (1000, 20 * MB - 1):
                read.clear()
                began = time.time()
                with self.assertRaisesRegex(LiChatError, "beschädigt"):
                    bernd.open_into({**info, "groesse": size}, self.root / "da")
                self.assertLess(time.time() - began, 5, "kein Warten, das nichts ändert")
                self.assertLessEqual(sum(read), size + 28 + 256 * 1024)
                self.assertEqual(sum(p.stat().st_size for p in folder.iterdir()), 0)
                if size == 1000:
                    with self.assertRaisesRegex(LiChatError, "beschädigt"):
                        bernd.open_attachment({**info, "groesse": size})
        hides = False
        with self.assertRaisesRegex(LiChatError, "beschädigt"):
            bernd.open_into({**info, "groesse": 20 * MB + 5}, self.root / "da")
        self.assertFalse((self.root / "da").exists())
        self.assertEqual(datei.digest_of(bernd.open_into(info, self.root / "da")), datei.digest_of(path))
        without = {k: v for k, v in info.items() if k != "groesse"}
        self.assertEqual(datei.digest_of(bernd.open_into(without, self.root / "da")), datei.digest_of(path))

    def test_left_over_goes_at_the_start(self):
        folder = self.root / "anhaenge"
        folder.mkdir()
        for name, age in (("a.tmp", 7200), ("b.tmp", 60), ("c.teil", 8 * 86400), ("d.teil", 86400), ("e" * 32, 90 * 86400)):
            (folder / name).write_bytes(b"x")
            os.utime(folder / name, (time.time() - age,) * 2)
        stuecke.tidy(folder)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["b.tmp", "d.teil", "e" * 32])


if __name__ == "__main__":
    unittest.main()
