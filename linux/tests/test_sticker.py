"""Card 32c97057: stickers – the same cases as Android's StickerTest (docs/sticker-faelle.json), plus the shelves,
the imports and our own stickers from a photo. Only test data made here."""

import gzip
import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "linux"))

from PIL import Image  # noqa: E402

from lichat import sticker  # noqa: E402

CASES = json.loads((ROOT / "docs" / "sticker-faelle.json").read_text())


def webp(color=(255, 0, 0, 255), size=32):
    out = io.BytesIO()
    Image.new("RGBA", (size, size), color).save(out, "WEBP", lossless=True)
    return out.getvalue()


class SameAsAndroid(unittest.TestCase):
    def test_nothing_else_goes_along(self):
        """b48db666: shared/bilder/faelle.json, byte for byte as on Android."""
        import base64
        cases = json.loads((ROOT / "shared/bilder/faelle.json").read_text())
        for name, case in cases["sticker"].items():
            with self.subTest(name):
                before, after = base64.b64decode(case["vorher"]), base64.b64decode(case["nachher"])
                self.assertIn(cases["wort"].encode(), before)
                self.assertEqual(sticker.clean(before)[0], after)
                self.assertNotIn(cases["wort"].encode(), after)
                self.assertEqual(sticker.clean(after)[0], after)
                with self.assertRaises(sticker.StickerError):
                    sticker.clean(before[:len(before) // 3])
        packed = gzip.compress(json.dumps(cases["tgs"]["vorher"]).encode())
        self.assertEqual(json.loads(gzip.decompress(sticker.clean(packed)[0])), cases["tgs"]["nachher"])
        self.assertNotIn(cases["wort"], json.dumps(cases["tgs"]["nachher"]))
        for name, broken in cases["kaputt"].items():
            with self.subTest(name), self.assertRaises(sticker.StickerError):
                sticker.clean(base64.b64decode(broken))
        for name, picture in cases["bilder"].items():
            self.assertNotIn(cases["wort"].encode(), sticker.as_sticker_picture(base64.b64decode(picture))[0], name)

    def test_what_came_in_has_limits_too(self):
        """Before it is drawn, a sticker somebody sent is held to the same limits as one of one's own."""
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from unittest import mock
        from lichat import sticker_view
        lottie = {"fr": 60, "ip": 0, "op": 60, "w": 512, "h": 512, "layers": []}
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=1)) as drawing:
            sticker_view.tgs_frames(gzip.compress(json.dumps({**lottie, "nm": "Name"}).encode()))
            given = drawing.call_args.kwargs["input"]
            self.assertEqual(json.loads(given)["w"], 512)
            self.assertNotIn(b"Name", given)
            for broken in (gzip.compress(json.dumps({**lottie, "nm": "a" * (4 << 20)}).encode()), gzip.compress(json.dumps(lottie).encode())[:-12], b"\x1f\x8b"):
                self.assertIsNone(sticker_view.tgs_frames(broken))
            self.assertEqual(drawing.call_count, 1)
        out = io.BytesIO()
        Image.new("1", (5000, 5000)).save(out, "PNG")
        with self.assertRaises(ValueError):
            sticker_view.frames(out.getvalue())

    def test_the_still_shows_something(self):
        """Many animations begin empty or with a dot: the drawer shows a frame there is something on."""
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        import subprocess
        from lichat import sticker_view, tgs_zeichnen
        empty, full = Image.new("RGBA", (64, 64), (0, 0, 0, 0)), Image.new("RGBA", (64, 64), (255, 0, 0, 255))
        dot = empty.copy()
        dot.putpixel((5, 5), (255, 0, 0, 255))
        pictures = [dot] * 12 + [full.copy() for _ in range(12)]
        self.assertEqual([tgs_zeichnen.telling(c) for c in ([0, 0, 0, 0], [1, 40, 90, 100], [60, 100, 0, 0], [0, 0, 0, 5])], [0, 2, 0, 3])
        for n, picture in enumerate(pictures[12:]):
            picture.putpixel((0, 0), (0, n, 255, 255))         # Pillow would put equal ones together
        for kind, more in (("WEBP", {"lossless": True}), ("PNG", {})):
            out = io.BytesIO()
            pictures[0].save(out, kind, save_all=True, append_images=pictures[1:], duration=50, **more)
            self.assertEqual(min(sticker_view.still_frame(out.getvalue(), sticker.sniff(out.getvalue()))[0][3::4]), 255, kind)
        out = io.BytesIO()
        empty.save(out, "PNG")
        self.assertEqual(max(sticker_view.still_frame(out.getvalue(), "image/png")[0]), 0, "ganz leer bleibt leer")
        made = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", "64x64", "-r", "20", "-i", "pipe:0", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
                               "-f", "webm", "pipe:1"], input=b"".join(p.tobytes() for p in pictures), capture_output=True, timeout=60)
        self.assertEqual(made.returncode, 0, made.stderr)
        self.assertGreater(min(sticker_view.still_frame(made.stdout, "video/webm")[0][3::4]), 200, "WebM")

    def test_drawing_can_be_ended(self):
        """rlottie draws in a process of its own: it gets its time and its memory and no more, and nothing of it is left."""
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        import os
        import subprocess
        import time
        from unittest import mock
        from lichat import sticker_view, tgs_zeichnen
        packed = gzip.compress(json.dumps({"fr": 60, "ip": 0, "op": 60, "w": 512, "h": 512, "layers": []}).encode())
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "zeichnen.py"

            def draws(code):
                script.write_text(code)
                with mock.patch.object(tgs_zeichnen, "__file__", str(script)), mock.patch.object(sticker_view, "tgs_missing", False):
                    return sticker_view.tgs_frames(packed, box=2, limit=2), sticker_view.tgs_missing
            pictures, _ = draws("import sys; sys.stdin.read(); sys.stdout.buffer.write(b'2 16\\n' + bytes([0, 0, 255, 255]) * 8)")
            self.assertEqual(pictures, [(bytes([255, 0, 0, 255]) * 4, 2, 2, 16)] * 2)
            with mock.patch.object(tgs_zeichnen, "SECONDS", 1):
                began = time.monotonic()
                self.assertEqual(draws(f"import os, time; open({str(folder)!r} + '/nr', 'w').write(str(os.getpid())); time.sleep(60)"), (None, False))
                self.assertLess(time.monotonic() - began, 5)
                self.assertFalse(os.path.exists(f"/proc/{Path(folder, 'nr').read_text()}"))
            self.assertEqual(draws("raise SystemExit(3)"), (None, True))
        greedy = f"import sys; sys.path.insert(0, {str(Path(tgs_zeichnen.__file__).parent)!r}); import tgs_zeichnen as t; t.limits(); bytearray(2 << 30)"
        self.assertIn(b"MemoryError", subprocess.run([sys.executable, "-c", greedy], capture_output=True, timeout=20).stderr)

    def test_cleaning(self):
        for case in CASES["saeubern"]:
            with self.subTest(case["name"]):
                data = bytes.fromhex(case["ein"])
                clean, mime = sticker.clean(data)
                self.assertEqual(mime, case["mime"])
                self.assertEqual(hashlib.sha256(clean).hexdigest(), case["aus_sha256"])
                self.assertEqual(sticker.animated(data), case["animiert"])
                for secret in (b"Testkamera", b"Testort", b"Testperson"):
                    self.assertNotIn(secret, clean)
                Image.open(io.BytesIO(clean)).load()            # still a picture

    def test_tgs(self):
        clean, mime = sticker.clean(bytes.fromhex(CASES["tgs"]["ein"]))
        self.assertEqual(mime, "application/x-tgsticker")
        lottie = json.loads(gzip.decompress(clean))
        self.assertNotIn("meta", lottie)
        for key in CASES["tgs"]["behaelt"]:
            self.assertIn(key, lottie)

    def test_no_sticker(self):
        for raw in CASES["kein_sticker"]:
            with self.assertRaises(sticker.StickerError):
                sticker.clean(bytes.fromhex(raw))

    def test_signal(self):
        case = CASES["signal"]
        self.assertEqual(sticker.signal_decrypt(bytes.fromhex(case["blob"]), case["pack_key"]), bytes.fromhex(case["klartext"]))
        broken = bytearray(bytes.fromhex(case["blob"]))
        broken[20] ^= 1
        with self.assertRaises(sticker.StickerError):
            sticker.signal_decrypt(bytes(broken), case["pack_key"])
        pack = sticker.parse_signal_manifest(bytes.fromhex(case["manifest"]))
        self.assertEqual((pack["name"], pack["autor"]), (case["manifest_name"], case["manifest_autor"]))
        self.assertEqual([list(s) for s in pack["sticker"]], case["manifest_sticker"])
        for link in CASES["signal_links"]:
            found = sticker.signal_link(link["ein"])
            self.assertEqual(list(found) if found else None, link["aus"])

    def test_background(self):
        case = CASES["freistellen"]
        image = Image.new("RGBA", (case["breite"], case["hoehe"]))
        image.putdata([((p >> 16) & 255, (p >> 8) & 255, p & 255, (p >> 24) & 255) for p in case["ein"]])
        out = sticker.remove_background(image, case["toleranz"])
        got = [(a << 24) | (r << 16) | (g << 8) | b for r, g, b, a in out.getdata()]
        self.assertEqual(got, case["aus"])

    def test_checkerboard(self):
        case = CASES["karo"]
        w, h, pixels = case["breite"], case["hoehe"], case["ein"]
        pattern = sticker.learn_checker(pixels, w, h)
        self.assertEqual((pattern["zelle"], pattern["versatz"], list(pattern["hell"]), list(pattern["dunkel"]), pattern["erste_hell"]),
                         (case["zelle"], case["versatz"], case["hell"], case["dunkel"], case["erste_hell"]))
        self.assertEqual("".join(map(str, sticker.checker_mask(pixels, w, h, pattern))), case["weg"])
        image = Image.new("RGBA", (w, h))
        image.putdata([((p >> 16) & 255, (p >> 8) & 255, p & 255, 255) for p in pixels])
        kept = sticker.remove_checkerboard(image, smooth=False).getchannel("A").tobytes()
        self.assertEqual("".join("1" if a else "0" for a in kept), case["behalten"])
        self.assertTrue(sticker.has_checkerboard(pixels, w, h))
        self.assertEqual(case["erkannt"], True)
        other = CASES["kein_karo"]
        self.assertFalse(sticker.has_checkerboard(other["ein"], other["breite"], other["hoehe"]))
        self.assertEqual(other["erkannt"], False)

    def test_archives_same_as_android(self):
        for case in CASES["archive"]:
            data = bytes.fromhex(case["ein"])
            self.assertEqual(sticker.archive_kind(data), case["art"])
            self.assertEqual([[p["name"], len(p["sticker"])] for p in sticker.parse_archive(data, case["archivname"])], case["pakete"])
        kinds = CASES["archiv_art"]
        self.assertEqual([sticker.archive_kind(bytes.fromhex(kinds[k])) for k in ("rar4", "rar5", "7z", "tgs_ist_kein_archiv")],
                         ["rar", "rar", "7z", None])
        for bad, good in CASES["sichere_namen"]:
            self.assertEqual(sticker._safe_name(bad), good)

    def test_keep_times(self):
        for name in ("tag", "woche", "monat", "immer"):
            self.assertEqual(sticker.KEEP[name], CASES["behalten"][name])
        self.assertEqual(sticker.KEEP_DEFAULT, CASES["behalten"]["standard"])


class Imports(unittest.TestCase):
    def zipped(self, files):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        return out.getvalue()

    def test_wastickers_title_author(self):
        data = self.zipped({"title.txt": "Testpaket", "author.txt": "Testperson", "tray.png": webp(),
                            "1.webp": webp((255, 0, 0, 255)), "2.webp": webp((0, 255, 0, 255)), "notiz.pdf": b"%PDF"})
        pack = sticker.parse_wastickers(data)
        self.assertEqual((pack["name"], pack["autor"], len(pack["sticker"])), ("Testpaket", "Testperson", 2))

    def test_wastickers_contents_json(self):
        contents = {"sticker_packs": [{"name": "Sample", "publisher": "Test", "tray_image_file": "tray.png",
                                       "stickers": [{"image_file": "a.webp", "emojis": ["😀", "🎉"]}]}]}
        pack = sticker.parse_wastickers(self.zipped({"contents.json": json.dumps(contents), "tray.png": webp(),
                                                     "a.webp": webp()}))
        self.assertEqual(pack["name"], "Sample")
        self.assertEqual(pack["sticker"][0][2], "😀🎉")

    def test_telegram_files_and_zip(self):
        tgs = bytes.fromhex(CASES["tgs"]["ein"])
        pack = sticker.parse_files([("a.webp", webp()), ("b.tgs", tgs), ("c.zip", self.zipped({"d.webp": webp((1, 2, 3, 255))}))],
                                   name="Telegram", source="telegram")
        self.assertEqual(len(pack["sticker"]), 3)
        with self.assertRaises(sticker.StickerError):
            sticker.parse_files([("x.txt", b"nichts")])

    def test_archives_folders_become_packs(self):
        # Olaf: .zip/.rar/.7z/.tar.gz – the archive's own files one pack, every folder another (Michelle: Unterordner)
        data = self.zipped({"a.webp": webp((1, 0, 0, 255)), "pepe/happy.webp": webp((0, 1, 0, 255)),
                            "pepe/sad.webp": webp((0, 0, 1, 255)), "../../boese.webp": webp((2, 2, 2, 255)),
                            "__MACOSX/pepe/._happy.webp": b"x", "pepe/notiz.txt": b"kein Bild"})
        packs = sticker.parse_archive(data, "Olafs Archiv")
        self.assertEqual([(p["name"], len(p["sticker"])) for p in packs], [("Olafs Archiv", 2), ("pepe", 2)])
        self.assertEqual(sticker._safe_name("../../etc/passwd"), "etc/passwd")
        self.assertEqual(sticker._safe_name("C:\\temp\\x.png"), "temp/x.png")

    def test_tar_gz_and_7z(self):
        import shutil
        import subprocess
        import tarfile
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Tiere"
            (folder / "Katzen").mkdir(parents=True)
            (folder / "eins.webp").write_bytes(webp((5, 5, 5, 255)))
            (folder / "Katzen" / "zwei.webp").write_bytes(webp((6, 6, 6, 255)))
            out = io.BytesIO()
            with tarfile.open(fileobj=out, mode="w:gz") as archive:
                archive.add(folder, arcname="Tiere")
            self.assertEqual(sticker.archive_kind(out.getvalue()), "tar.gz")
            self.assertEqual([(p["name"], len(p["sticker"])) for p in sticker.parse_archive(out.getvalue(), "Tiere")],
                             [("Tiere", 1), ("Katzen", 1)])
            if shutil.which("7z"):
                target = Path(tmp) / "tiere.7z"
                subprocess.run(["7z", "a", "-bd", str(target), str(folder)], check=True, capture_output=True)
                packs = sticker.parse_archive(target.read_bytes(), "tiere")
                self.assertEqual(sorted(len(p["sticker"]) for p in packs), [1, 1])
                locked = Path(tmp) / "geheim.7z"
                subprocess.run(["7z", "a", "-bd", "-pTestpasswort", "-mhe=on", str(locked), str(folder)], check=True, capture_output=True)
                with self.assertRaises(sticker.StickerError):
                    sticker.parse_archive(locked.read_bytes())
                locked_zip = Path(tmp) / "geheim.zip"
                subprocess.run(["7z", "a", "-bd", "-tzip", "-pTestpasswort", str(locked_zip), str(folder)], check=True, capture_output=True)
                with self.assertRaisesRegex(sticker.StickerError, "verschlüsselt"):
                    sticker.read_archive(locked_zip.read_bytes())

    def test_archive_bomb_refused(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("leer.webp", b"\0" * (12 * 1024 * 1024))       # 12 MB that pack to a few KB
        bomb = out.getvalue()
        with self.assertRaises(sticker.ArchiveError):
            sticker.read_archive(bomb)

    def test_signal_pack_with_our_own_test_pack(self):
        key = "42" * 32
        pack_id = "ab" * 16
        stickers = {0: webp((255, 0, 0, 255)), 1: webp((0, 0, 255, 255))}
        served = {f"{sticker.SIGNAL_CDN}/{pack_id}/manifest.proto":
                  sticker.signal_encrypt(sticker.signal_manifest("Eigenes Testpaket", "Test", [(0, "😀"), (1, "🎉")]), key)}
        for number, data in stickers.items():
            served[f"{sticker.SIGNAL_CDN}/{pack_id}/full/{number}"] = sticker.signal_encrypt(data, key)
        asked = []
        pack = sticker.fetch_signal_pack(pack_id, key, get=lambda url: (asked.append(url), served[url])[1])
        self.assertEqual(pack["name"], "Eigenes Testpaket")
        self.assertEqual([item[2] for item in pack["sticker"]], ["😀", "🎉"])
        self.assertEqual(pack["signal"], {"id": pack_id, "key": key})
        self.assertTrue(all(url.startswith("https://cdn.signal.org/") for url in asked))


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = [1_000_000.0]
        self.store = sticker.StickerStore(Path(self.tmp.name) / "sticker", b"k" * 32, now=lambda: self.clock[0])

    def tearDown(self):
        self.tmp.cleanup()

    def reopened(self):
        return sticker.StickerStore(self.store.folder, b"k" * 32, now=lambda: self.clock[0])

    def test_sealed_on_disk(self):
        data = webp()
        sid = self.store.add_own(data)
        for path in self.store.folder.iterdir():
            self.assertNotIn(data[12:40], path.read_bytes())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.reopened().data(sid), sticker.clean(data)[0])

    def test_own_stickers_expire_unless_pinned_packs_stay(self):
        pid = self.store.add_pack(sticker.parse_files([("a.webp", webp((9, 9, 9, 255)))], name="Paket"))
        kept = self.store.keep(webp((7, 7, 7, 255)))
        old = self.store.add_own(webp((1, 1, 1, 255)))
        pinned = self.store.add_own(webp((2, 2, 2, 255)))
        self.store.pin(pinned)
        self.clock[0] += 6 * 86400
        fresh = self.store.add_own(webp((3, 3, 3, 255)))
        self.store.used(old)                                   # used again: counts from now
        self.clock[0] += 7 * 86400 + 1
        self.assertEqual(self.store.tidy(), 2)                 # old (used 7 days ago) and fresh – not the pinned one
        index = self.reopened().index()
        self.assertEqual([s["id"] for s in index["verlauf"]], [pinned])
        self.assertEqual([s["id"] for s in index["meine"]], [kept])
        self.assertEqual([p["id"] for p in index["pakete"]], [pid])
        self.assertFalse((self.store.folder / (fresh + ".bin")).exists())

    def test_keep_setting(self):
        own = self.store.add_own(webp())
        self.store.set_keep("immer")
        self.clock[0] += 400 * 86400
        self.assertEqual(self.store.tidy(), 0)
        self.store.set_keep("tag")                              # tidies right away
        self.assertEqual(self.store.index()["verlauf"], [])
        self.assertEqual(self.store.find(own), (None, None))

    def test_remove_single_and_pack(self):
        pid = self.store.add_pack(sticker.parse_files([("a.webp", webp((5, 0, 0, 255))), ("b.webp", webp((0, 5, 0, 255)))],
                                                      name="Paket"))
        first = self.store.index()["pakete"][0]["sticker"][0]["id"]
        self.store.remove(first)
        self.assertEqual(len(self.store.index()["pakete"][0]["sticker"]), 1)
        self.store.remove_pack(pid)
        self.assertEqual(self.store.index()["pakete"], [])
        self.assertEqual([p.name for p in self.store.folder.iterdir()], ["index.bin"])

    def test_same_files_other_name_stay_two_packs(self):
        # Michelle: a second import of the same files under another name pushed the first one out
        files = [("a.webp", webp((8, 8, 8, 255))), ("b.webp", webp((9, 9, 9, 255)))]
        first = self.store.add_pack(sticker.parse_files(files, name="Olafs Sticker"))
        second = self.store.add_pack(sticker.parse_files(files, name="Kopie"))
        self.assertNotEqual(first, second)
        self.assertEqual([p["name"] for p in self.store.index()["pakete"]], ["Olafs Sticker", "Kopie"])
        self.assertEqual(self.store.add_pack(sticker.parse_files(files, name="Kopie")), second)     # same name again: replaced
        self.assertEqual(len(self.store.index()["pakete"]), 2)

    def test_recent_has_pack_stickers_and_names(self):
        # Michelle: „Zuletzt“ stayed empty after sending a pack sticker; screen readers only heard numbers
        self.store.add_pack(sticker.parse_files([("pepe_happy-02.webp", webp((1, 2, 3, 255)))], name="Pepe"))
        entry = self.store.index()["pakete"][0]["sticker"][0]
        self.assertEqual(entry["name"], "pepe happy 02")
        own = self.store.add_own(webp((4, 5, 6, 255)))
        self.store.used(entry["id"])
        self.assertEqual([s["id"] for s in self.store.recent()], [entry["id"], own])
        self.store.remove(entry["id"])
        self.assertEqual([s["id"] for s in self.store.recent()], [own])

    def test_keep_received_once(self):
        data = webp((4, 4, 4, 255))
        self.assertEqual(self.store.keep(data, pack={"id": "x", "name": "Testpaket"}), self.store.keep(data))
        self.assertEqual(len(self.store.index()["meine"]), 1)
        self.assertEqual(self.store.index()["meine"][0]["paket"]["name"], "Testpaket")


class OwnFromPhoto(unittest.TestCase):
    def photo(self):
        image = Image.new("RGB", (800, 600), (250, 250, 250))
        for x in range(300, 500):
            for y in range(200, 400):
                image.putpixel((x, y), (200, 30, 30))
        exif = Image.Exif()
        exif[0x010F] = "Testkamera"
        out = io.BytesIO()
        image.save(out, "JPEG", exif=exif.tobytes())
        return out.getvalue()

    def test_saved_pictures_become_stickers(self):
        # Olaf: saved PNGs (and JPEGs) as stickers – 512 px, WebP, transparency kept, no metadata
        big = Image.new("RGBA", (1400, 900), (0, 0, 0, 0))
        for x in range(500, 900):
            for y in range(300, 600):
                big.putpixel((x, y), (30, 160, 60, 255))
        png = io.BytesIO()
        big.save(png, "PNG")
        jpeg = io.BytesIO()
        exif = Image.Exif()
        exif[0x010F] = "Testkamera"
        Image.new("RGB", (900, 700), (200, 30, 30)).save(jpeg, "JPEG", exif=exif.tobytes())
        pack = sticker.parse_files([("bild.png", png.getvalue()), ("foto.jpg", jpeg.getvalue())], name="Gespeichert")
        self.assertEqual([item[1] for item in pack["sticker"]], ["image/webp", "image/webp"])
        first = Image.open(io.BytesIO(pack["sticker"][0][0]))
        self.assertLessEqual(max(first.size), 512)
        self.assertEqual(first.convert("RGBA").getpixel((0, 0))[3], 0)               # transparency kept
        self.assertNotIn(b"Testkamera", pack["sticker"][1][0])

    def test_shapes(self):
        for shape in ("quadrat", "kreis", "freistellen", "karo"):
            with self.subTest(shape):
                data = sticker.from_photo(self.photo(), shape)
                self.assertEqual(sticker.sniff(data), "image/webp")
                self.assertNotIn(b"Testkamera", data)
                image = Image.open(io.BytesIO(data)).convert("RGBA")
                self.assertEqual(image.size, (512, 512))
                corner = image.getpixel((2, 2))[3]
                self.assertEqual(corner, 255 if shape in ("quadrat", "karo") else 0)
                self.assertEqual(image.getpixel((256, 256))[3], 255)


class BetweenTwo(unittest.TestCase):
    """End to end over a real (test) server: a sticker from a pack arrives as it was, can be taken over."""

    def test_send_receive_keep(self):
        sys.path.insert(0, str(ROOT / "linux" / "tests"))
        from test_account import Base
        base = Base()
        base.setUp()
        try:
            erika, bernd = base.person("erika"), base.person("bernd")
            cid = erika.start(["bernd"])
            bernd.fetch()
            frames = bytes.fromhex(CASES["saeubern"][1]["ein"])          # animated WebP
            pack = sticker.parse_files([("a.webp", frames)], name="Testpaket")
            pack["signal"] = {"id": "ab" * 16, "key": "cd" * 32}
            erika.stickers.add_pack(pack)
            sid = erika.stickers.index()["pakete"][0]["sticker"][0]["id"]
            erika.send_sticker(cid, sid)
            news = [n for n in bernd.fetch() if n.get("anhang")]
            info = news[0]["anhang"]
            self.assertEqual((info["art"], info["mime"]), ("sticker", "image/webp"))
            self.assertEqual(info["paket"]["name"], "Testpaket")
            self.assertEqual(info["paket"]["signal"]["id"], "ab" * 16)
            self.assertEqual(bernd.describe(bernd.chats[cid]["messages"][-1]), "Sticker")
            got = bernd.open_attachment(info)
            self.assertTrue(sticker.animated(got))                       # the animation is still there
            # version 2: an own sticker with an effect – only its name travels; an unknown one is dropped
            own = erika.stickers.add_own(bytes.fromhex(CASES["saeubern"][0]["ein"]), effect="glaenzend")
            erika.send_sticker(cid, own)
            shiny = [n for n in bernd.fetch() if n.get("anhang")][0]["anhang"]
            self.assertEqual(shiny["effekt"], "glaenzend")
            with self.assertRaises(Exception):
                erika.send_sticker(cid, own, effect="feuerwerk")
            erika.send_sticker(cid, own, effect="")
            plain = [n for n in bernd.fetch() if n.get("anhang")][0]["anhang"]
            self.assertNotIn("effekt", plain)
            kept = bernd.keep_sticker(info)
            self.assertEqual(bernd.stickers.index()["meine"][0]["id"], kept)
            self.assertEqual(bernd.stickers.index()["meine"][0]["paket"]["name"], "Testpaket")
        finally:
            base.tearDown()


if __name__ == "__main__":
    unittest.main()
