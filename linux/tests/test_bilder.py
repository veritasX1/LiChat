"""Photos before they leave (e3d7d0fd, 4fb76dfd, 607207cd): HEIC as an iPhone writes it – tiles, turned –, marking up, drafts.
The HEIC is made here: x265 through ffmpeg, the boxes around it by hand. Invented pictures only."""
import io
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from lichat import bilder, klartext  # noqa: E402
from lichat.account import Account, LiChatError  # noqa: E402

RED, GREEN, BLUE, YELLOW = (220, 40, 40), (40, 180, 60), (40, 60, 220), (230, 210, 40)


def box(kind, *parts):
    body = b"".join(parts)
    return struct.pack(">I", len(body) + 8) + kind + body


def full(kind, *parts, version=0, flags=0):
    return box(kind, struct.pack(">I", version << 24 | flags), *parts)


def hevc(colour, side):
    """One key frame in one colour: (hvcC box, the frame's bytes)."""
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "a.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=0x%02x%02x%02x:s=%dx%d:r=1:d=1" % (*colour, side, side), "-frames:v", "1",
                        "-c:v", "libx265", "-x265-params", "log-level=none:info=0", "-pix_fmt", "yuv420p", "-tag:v", "hvc1", str(target)], check=True)
        data = target.read_bytes()
    at = data.index(b"hvcC") - 4
    size = struct.unpack(">I", data[at:at + 4])[0]
    start = data.index(b"mdat") + 4
    return data[at:at + size], data[start:start - 8 + struct.unpack(">I", data[start - 8:start - 4])[0]]


def heic(colours, side=128, quarter_turns=0):
    """Tiles side by side as one picture (a grid, like the iPhone's), to be shown turned to the left."""
    tiles = [hevc(c, side) for c in colours]
    n, main = len(tiles), len(tiles) + 1
    grid = struct.pack(">BBBBHH", 0, 0, 0, n - 1, side * n, side)
    items = [full(b"infe", struct.pack(">HH", i + 1, 0), b"hvc1\0", version=2, flags=1) for i in range(n)]
    items.append(full(b"infe", struct.pack(">HH", main, 0), b"grid\0", version=2))
    properties = [t[0] for t in tiles] + [full(b"ispe", struct.pack(">II", side, side)), full(b"ispe", struct.pack(">II", side * n, side)),
                                          box(b"irot", bytes([quarter_turns]))]
    links = b"".join(struct.pack(">HBBB", i + 1, 2, 0x80 | (i + 1), n + 1) for i in range(n)) + struct.pack(">HBBB", main, 2, n + 2, 0x80 | (n + 3))

    def meta(first):
        places, at = b"", first
        for i, body in enumerate([t[1] for t in tiles] + [grid]):
            places += struct.pack(">HHHII", i + 1, 0, 1, at, len(body))
            at += len(body)
        return full(b"meta", full(b"hdlr", b"\0" * 4 + b"pict" + b"\0" * 13), full(b"pitm", struct.pack(">H", main)),
                    full(b"iloc", b"\x44\x00", struct.pack(">H", main), places), full(b"iinf", struct.pack(">H", main), *items),
                    full(b"iref", box(b"dimg", struct.pack(f">HH{n}H", main, n, *range(1, n + 1)))),
                    box(b"iprp", box(b"ipco", *properties), full(b"ipma", struct.pack(">I", main), links)))
    head = box(b"ftyp", b"heic\0\0\0\0mif1heic")
    return head + meta(len(head) + len(meta(0)) + 8) + box(b"mdat", *[t[1] for t in tiles], grid)


def near(a, b, off=30):
    return all(abs(x - y) <= off for x, y in zip(a, b))


def png(picture):
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


@unittest.skipUnless(shutil.which("ffmpeg"), "ohne ffmpeg")
class Heic(unittest.TestCase):

    def test_tiles_and_turn(self):
        flat = bilder.read_heif(heic([RED, BLUE]))
        self.assertEqual(flat.size, (256, 128))
        self.assertTrue(near(flat.getpixel((40, 64)), RED) and near(flat.getpixel((210, 64)), BLUE))
        turned = bilder.read_heif(heic([RED, BLUE], quarter_turns=1))         # to the left: what was right is on top
        self.assertEqual(turned.size, (128, 256))
        self.assertTrue(near(turned.getpixel((64, 40)), BLUE) and near(turned.getpixel((64, 210)), RED))

    def test_leaves_as_jpeg(self):
        data, small = Account.prepare_photo(heic([GREEN, YELLOW]))
        for made in (data, small):
            with Image.open(io.BytesIO(made)) as image:
                self.assertEqual((image.format, image.size, dict(image.getexif())), ("JPEG", (256, 128), {}))

    def test_as_profile_picture(self):
        with Image.open(io.BytesIO(Account.prepare_picture(io.BytesIO(heic([RED, BLUE]))))) as image:
            self.assertEqual((image.format, image.size), ("JPEG", (512, 512)))

    def test_too_large_is_said_before_unpacking(self):
        """Michelle 27.12.: without tiles only Pillow noticed, and with an error nobody expected."""
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "a.avif"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=256x256:d=1", "-frames:v", "1", "-c:v", "libaom-av1", "-cpu-used", "8",
                            str(target)], check=True)
            avif = target.read_bytes()
        self.assertTrue(bilder.is_heif(avif))
        self.assertEqual(bilder.read_heif(avif).size, (256, 256))
        from lichat.app import for_bubble
        for data in (avif, heic([RED, BLUE])):
            with mock.patch.object(Image, "MAX_IMAGE_PIXELS", 10000):
                run = bilder._run
                with mock.patch.object(bilder, "_run", side_effect=lambda c: self.fail("schon ausgepackt") if c[0] == "ffmpeg" else run(c)):
                    with self.assertRaisesRegex(bilder.PictureError, "zu groß"):
                        bilder.read_heif(data)
                with self.assertRaisesRegex(bilder.PictureError, "zu groß"):
                    bilder.read_picture(data)
                self.assertIsNone(for_bubble(data), "die kleine Vorschau bleibt")

    def test_only_this_container(self):
        """A foreign file is read by no other of ffmpeg's many readers."""
        with self.assertRaises(bilder.PictureError):
            bilder.read_heif(png(Image.new("RGB", (64, 64), RED)))

    def test_broken(self):
        with self.assertRaises(LiChatError):
            Account.prepare_photo(heic([RED])[:300])


class Marks(unittest.TestCase):

    def drawing(self, size=(400, 200)):
        return bilder.Drawing.of(png(Image.new("RGB", size, "white")))

    def test_marks_are_in_the_sent_picture(self):
        d = self.drawing()
        d.add(bilder.Stroke([(20, 20), (120, 20)], (255, 0, 0), 8))
        d.add(bilder.Shape("pfeil", (20, 100), (120, 100), (0, 0, 255), 6))
        d.add(bilder.Shape("rechteck", (200, 40), (300, 140), (0, 128, 0), 6))
        with Image.open(io.BytesIO(d.finish())) as sent:
            self.assertEqual(sent.size, (400, 200))
            for at, colour in (((70, 20), (255, 0, 0)), ((70, 100), (0, 0, 255)), ((250, 40), (0, 128, 0)), ((250, 90), (255, 255, 255))):
                self.assertTrue(near(sent.getpixel(at), colour, 45), (at, sent.getpixel(at)))

    def pixel(self, d, *places):
        flat = d.flat()
        return [flat.getpixel(p) for p in places]

    def test_more_shapes(self):
        d = self.drawing()
        d.add(bilder.Shape("linie", (20, 20), (380, 20), (255, 0, 0), 6))
        d.add(bilder.Shape("sprechblase", (100, 60), (300, 180), (0, 0, 255), 6))
        line, top, middle, tip = self.pixel(d, (200, 20), (200, 60), (200, 100), (126, 176))
        self.assertTrue(near(line, (255, 0, 0)) and near(top, (0, 0, 255)) and near(middle, (255, 255, 255)) and not near(tip, (255, 255, 255)), (line, top, middle, tip))
        d.add(bilder.Stroke([(20, 40), (380, 40)], (0, 0, 0), 4, pencil=True))
        self.assertTrue(near(self.pixel(d, (200, 40))[0], (77, 77, 77), 12), self.pixel(d, (200, 40)))
        self.assertEqual((bilder.straight((0, 0), (100, 4)), bilder.straight((0, 0), (3, -100)), bilder.straight((0, 0), (50, 40))), ((100, 0), (0, -100), (50, 40)))

    def test_rubber(self):
        """Whole marks, only where their line is; one step back for one stroke of the rubber."""
        d = self.drawing()
        d.add(bilder.Shape("rechteck", (100, 40), (300, 160), (0, 0, 255), 4))
        d.add(bilder.Stroke([(20, 20), (380, 20)], (255, 0, 0), 4))
        d.add(bilder.Shape("kreis", (150, 60), (250, 140), (0, 0, 0), 4))
        marks = list(d.marks)
        self.assertFalse(d.rub(200, 100) or d.rub(50, 100))
        self.assertTrue(d.rub(200, 21) and d.rub(100, 100, False) and d.rub(150, 100, False))
        self.assertEqual(d.marks, [])
        self.assertTrue(d.undo())
        self.assertEqual(d.marks, marks)

    def test_placed_moved_turned(self):
        d = self.drawing()
        d.add(bilder.Sticker(Image.new("RGBA", (40, 20), (0, 128, 0, 255)), (200, 100), 100))
        inside, above = self.pixel(d, (240, 100), (200, 140))
        self.assertTrue(near(inside, (0, 128, 0)) and near(above, (255, 255, 255)))
        self.assertEqual((d.movable(245, 100), d.movable(200, 140)), (0, None))
        d.begin_move()
        before = d.marks[0]
        d.reshape(0, before, 1, math.pi / 2)
        beside, below = self.pixel(d, (240, 100), (200, 140))
        self.assertTrue(near(beside, (255, 255, 255)) and near(below, (0, 128, 0)), (beside, below))
        self.assertEqual((d.movable(245, 100), d.movable(200, 140)), (None, 0))
        d.reshape(0, before, 1e9, 0), self.assertEqual(d.marks[0].size, 800)
        d.reshape(0, before, 0, 0), self.assertGreater(d.marks[0].size, 4)
        d.undo()
        self.assertEqual((d.marks[0].size, d.marks[0].angle), (100, 0))
        d.remove(0)
        self.assertEqual(d.marks, [])
        half_there = self.drawing()
        half_there.add(bilder.Sticker(Image.new("RGBA", (10, 10), (255, 0, 0, 128)), (100, 100), 50))
        self.assertTrue(near(self.pixel(half_there, (100, 100))[0], (255, 127, 127), 6), "halb durchsichtig bleibt es")

    def test_lens_and_signature(self):
        picture = Image.new("RGB", (400, 200), "white")
        picture.paste((255, 0, 0), (190, 90, 210, 110))
        d = bilder.Drawing.of(png(picture))
        self.assertTrue(near(self.pixel(d, (217, 100))[0], (255, 255, 255)))
        d.add(bilder.Lens((200, 100), 120))
        self.assertTrue(near(self.pixel(d, (217, 100))[0], (255, 0, 0)) and near(self.pixel(d, (225, 100))[0], (255, 255, 255)))
        d.marks = [bilder.Lens((0, 0), 120), bilder.Lens((400, 200), 500)]          # over the edge
        d.flat()
        self.assertIsNone(bilder.signature([], (0, 0), (0, 0, 0), 40))
        self.assertIsNone(bilder.signature([[(5, 5)]], (0, 0), (0, 0, 0), 40))
        made = bilder.signature([[(10, 10), (110, 60)], [(110, 10), (10, 60)]], (100, 150), (0, 0, 255), 40)
        self.assertEqual((made.wide, bilder.half(made)), (2, (40, 20)))
        d = self.drawing()
        d.add(made)
        self.assertTrue(near(self.pixel(d, (100, 150))[0], (0, 0, 255), 20))
        flat = bilder.signature([[(10, 10), (210, 10)]], (100, 150), (0, 0, 255), 40)
        self.assertEqual(flat.wide, 12)
        d.add(bilder.Text("Schön", (300, 50), (0, 0, 0), 30, 0.5, "Serif Bold"))
        self.assertEqual(d.movable(300, 50), 1)

    def every(self):
        return [bilder.Stroke([(60, 60), (100, 90), (160, 70)], (255, 0, 0), 6), bilder.Stroke([(60, 60), (160, 60)], (255, 0, 0), 12, marker=True),
                *(bilder.Shape(kind, (60, 50), (180, 110), (0, 0, 255), 6) for kind in ("rechteck", "kreis", "sprechblase", "pfeil", "linie")),
                bilder.Text("Schön", (120, 80), (0, 0, 0), 30), bilder.Emoji("🙂", (120, 80), 40), bilder.Sticker(Image.new("RGBA", (40, 20), (0, 128, 0, 255)), (120, 80), 60),
                bilder.Lens((120, 80), 60), bilder.signature([[(10, 10), (110, 60)], [(110, 10), (10, 60)]], (120, 80), (0, 0, 255), 40)]

    def test_everything_can_be_changed_again(self):
        """dfac119b: whatever it is – taken hold of, moved, made larger, turned, sent behind, removed; one step back for each."""
        for mark in self.every():
            with self.subTest(getattr(mark, "kind", type(mark).__name__)):
                d = self.drawing()
                d.add(mark)
                on = mark.points[0] if isinstance(mark, bilder.Stroke) else mark.a if bilder.two_ends(mark) else bilder.middle(mark)
                self.assertEqual((d.movable(*on), d.movable(390, 190)), (0, None))
                centre, size = bilder.middle(mark), bilder.half(mark)
                d.begin_move()
                now = d.move(0, 30, 20)
                self.assertEqual(tuple(round(v, 6) for v in bilder.middle(now)), (centre[0] + 30, centre[1] + 20))
                d.begin_move()
                larger = d.reshape(0, now, 1.5, 0)
                for a, b in zip(bilder.half(larger), size):
                    self.assertAlmostEqual(a, b * 1.5, delta=3 if isinstance(mark, (bilder.Shape, bilder.Text, bilder.Emoji)) else 0.01)
                self.assertEqual([round(v, 6) for v in bilder.middle(larger)], [round(v, 6) for v in bilder.middle(now)], "die Mitte bleibt")
                d.begin_move()
                turned = d.reshape(0, larger, 1, math.pi / 2)
                if bilder.two_ends(mark):
                    self.assertAlmostEqual(turned.b[1] - turned.a[1], larger.b[0] - larger.a[0])
                else:
                    self.assertAlmostEqual(turned.angle, math.pi / 2)
                d.add(bilder.Emoji("🙂", (350, 150), 20))
                self.assertEqual(d.layer(0, True), 1)
                self.assertIs(d.marks[1], turned)
                self.assertEqual(d.layer(1, False), 0)
                d.remove(0)
                self.assertEqual(len(d.marks), 1)
                for _ in range(7):
                    self.assertTrue(d.undo())
                self.assertEqual(d.marks, [mark])

    def test_turning_and_cropping_the_photo_keeps_the_marks(self):
        """dfac119b: they are not burnt in any more – and it looks as if they were."""
        from PIL import ImageChops
        for mark in self.every():
            if isinstance(mark, bilder.Lens):
                continue
            with self.subTest(getattr(mark, "kind", type(mark).__name__)):
                d = self.drawing()
                d.add(mark)
                d.reshape(0, mark, 1, 0.4)
                want = d.flat().transpose(Image.ROTATE_270).crop((20, 40, 190, 300))
                d.turn()
                d.begin_crop()
                d.crop = (20, 40, 190, 300)
                d.apply_crop()
                self.assertEqual((len(d.marks), d.picture.size), (1, (170, 260)))
                off = ImageChops.difference(want, d.flat()).convert("L").histogram()
                self.assertLess(sum(off[90:]), 60, "bis auf die Glättung an den Kanten dasselbe Bild")

    def test_shared_cases(self):
        """shared/markieren/faelle.json, the same numbers as on Android; written anew with tools/markieren-faelle.py."""
        import importlib.util
        import json
        root = Path(__file__).resolve().parents[2]
        spec = importlib.util.spec_from_file_location("markieren_faelle", root / "tools/markieren-faelle.py")
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        cases = json.loads((root / "shared/markieren/faelle.json").read_text(encoding="utf-8"))
        self.assertGreater(len(cases["griffe"]), 20)
        self.assertEqual(json.loads(json.dumps(tool.made())), cases)
        for case in cases["einruecken"]:
            self.assertEqual(list(bilder.onto_photo(case["bei"], case["halb"], cases["foto"])), case["danach"], case)

    def test_new_lies_on_the_photo(self):
        d = self.drawing()
        d.add(bilder.Text("Hallo", (390, -5), (255, 0, 0), 20))
        (x, y), (wide, high) = d.marks[0].at, bilder.half(d.marks[0])
        self.assertAlmostEqual(x + wide, 400)
        self.assertAlmostEqual(y - high, 0)
        d.add(bilder.Lens((-30, 100), 60))
        self.assertEqual(d.marks[1].at, (30, 100))
        d.add(bilder.Stroke([(-5, 10), (20, 10)], (255, 0, 0), 4))
        self.assertEqual(d.marks[2].points[0], (-5, 10), "ein Strich bleibt, wo er gezogen wurde")
        d.undo(), d.undo(), d.undo()
        self.assertEqual(d.marks, [], "ein Schritt für jedes")

    def test_what_a_click_means(self):
        d = self.drawing()
        d.add(bilder.Shape("rechteck", (100, 40), (300, 160), (0, 0, 255), 4))
        d.add(bilder.Stroke([(120, 100), (160, 100)], (255, 0, 0), 4))
        quick = (bilder.Shape,) + bilder.PLACED
        self.assertEqual((d.movable(200, 60), d.movable(140, 100), d.movable(20, 20)), (0, 1, None), "auch die leere Mitte einer Form, aber der Strich darin zuerst")
        self.assertEqual((d.movable(200, 60, quick, False), d.movable(140, 100, quick, False), d.movable(100, 60, quick, False)), (None, None, 0))
        self.assertIsNone(d.movable(200, 60, bilder.PLACED), "ein Text kommt in den Rahmen")

    def test_pulled_wider(self):
        d = self.drawing()
        d.add(bilder.Shape("rechteck", (100, 50), (200, 100), (0, 0, 255), 4, math.pi / 2))          # stands upright: 125…175 × 25…125
        d.begin_move()
        wide = d.pull(0, d.marks[0], "rechts", None, (150, 185))
        corners = sorted(tuple(round(v) for v in bilder.around(p, bilder.middle(wide), wide.angle)) for p in (wide.a, wide.b))
        self.assertEqual(corners, [(125, 185), (175, 25)], "nur die gezogene Seite bewegt sich")
        flat = d.pull(0, wide, "unten", None, (1000, 100))
        self.assertGreater(bilder.half(flat)[1], 2, "nie weniger als nichts")

    def test_undo_and_redo(self):
        d = self.drawing()
        d.add(bilder.Stroke([(20, 20)], (255, 0, 0), 8))
        d.turn()
        self.assertEqual(d.picture.size, (200, 400))
        self.assertTrue(d.undo() and d.undo() and not d.undo())
        self.assertEqual((d.picture.size, d.marks), ((400, 200), []))
        self.assertTrue(d.redo() and d.redo() and not d.redo())
        self.assertEqual(d.picture.size, (200, 400))
        d.undo()
        d.add(bilder.Stroke([(30, 30)], (0, 0, 0), 8))
        self.assertFalse(d.redo(), "nach etwas Neuem gibt es nichts zu wiederholen")

    def test_crop_shapes(self):
        d = self.drawing()
        d.begin_crop(1.0)
        self.assertEqual(d.crop, (100, 0, 300, 200))
        d.drag_crop(3, 250, 190)
        left, top, right, bottom = d.crop
        self.assertEqual((left, top), (100, 0))
        self.assertAlmostEqual(right - left, bottom - top)
        d.apply_crop()
        self.assertEqual(d.picture.size, (150, 150))
        d = self.drawing((200, 400))
        d.begin_crop(16 / 9)            # upright on an upright picture
        self.assertAlmostEqual((d.crop[3] - d.crop[1]) / (d.crop[2] - d.crop[0]), 16 / 9)

    def test_transparent_on_white(self):
        self.assertEqual(bilder.read_picture(png(Image.new("RGBA", (9, 9), (0, 0, 0, 0)))).getpixel((4, 4)), (255, 255, 255))

    def test_place_and_camera_stay_here(self):
        out, exif = io.BytesIO(), Image.Exif()
        exif[0x010F] = "Testkamera"
        exif.get_ifd(0x8825)[1] = "N"
        Image.new("RGB", (60, 40)).save(out, "JPEG", exif=exif)
        self.assertIn(b"Testkamera", out.getvalue())
        self.assertNotIn(b"Testkamera", bilder.Drawing.of(out.getvalue()).finish())

    def test_words_in_the_file_stay_here(self):
        """Pillow writes a picture's comment into every JPEG made from it, unasked (Michelle 28.12.)."""
        from lichat import sticker
        from PIL.PngImagePlugin import PngInfo
        secret, text = b"Zuhause bei Erika", PngInfo()
        text.add_text("Comment", secret.decode())
        text.add_text("comment", secret.decode())
        image = Image.new("RGB", (3000, 2000), "orange")
        ways = {"Foto": lambda d: b"".join(Account.prepare_photo(d)), "hohe Qualität": lambda d: b"".join(Account.prepare_photo(d, high=True)),
                "Profilbild": lambda d: Account.prepare_picture(io.BytesIO(d)), "ohne Metadaten": Account.picture_without_metadata,
                "Markieren": lambda d: bilder.Drawing.of(d).finish(), "jpeg": lambda d: bilder.jpeg(Image.open(io.BytesIO(d)).convert("RGB")),
                "Sticker": sticker.as_sticker_picture, "Sticker aus Foto": sticker.from_photo}
        for kind, more in (("JPEG", {"comment": secret}), ("GIF", {"comment": secret}), ("PNG", {"pnginfo": text})):
            out = io.BytesIO()
            image.save(out, kind, **more)
            self.assertIn(secret, out.getvalue())
            for name, way in ways.items():
                with self.subTest(kind=kind, way=name):
                    self.assertNotIn(secret, way(out.getvalue()))


class Plain(unittest.TestCase):
    """Unencrypted copies: in the session's folder in memory, and nothing stays when LiChat was ended in between."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        for name in ("lauf", "daten", "tmp"):
            (self.root / name).mkdir()
        self.memory, self.disk = self.root / "lauf/lichat", self.root / "daten/lichat/klartext"
        self.env = {"XDG_RUNTIME_DIR": str(self.root / "lauf"), "XDG_DATA_HOME": str(self.root / "daten")}
        for patch in (mock.patch.dict(os.environ, self.env), mock.patch.object(tempfile, "tempdir", str(self.root / "tmp")), mock.patch.dict(klartext._mine, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def files(self):
        return sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file())

    def other(self, then="input()"):
        """A second LiChat with a copy lying there."""
        code = f"from lichat import klartext\nopen(klartext.private() / 'foto.jpg', 'w').write('x')\nprint('da', flush=True)\n{then}"
        run = subprocess.Popen([sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": str(Path(klartext.__file__).parent.parent)},
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(lambda: (run.kill(), run.wait(), run.stdin.close(), run.stdout.close()))
        self.assertEqual(run.stdout.readline(), b"da\n")
        return run

    def test_place(self):
        with klartext.folder() as folder:
            self.assertEqual((Path(folder).parent.parent, os.stat(folder).st_mode & 0o777), (self.memory, 0o700))
        self.assertFalse(os.path.exists(folder))
        fd, name = klartext.file(".m4a")
        os.close(fd)
        self.assertEqual((Path(name).parent, os.stat(name).st_mode & 0o777), (klartext.private(), 0o600))

    def test_without_room(self):
        """The session's folder is small: a large video goes to LiChat's data folder, and without room there it is said."""
        def free(in_memory, on_disk):
            return mock.patch.object(klartext.shutil, "disk_usage", side_effect=lambda p: mock.Mock(free=in_memory if self.memory in Path(p).parents else on_disk))
        with free(100 << 20, 1 << 40):
            self.assertEqual(klartext.private(1000).parent, self.memory)
            self.assertEqual(klartext.private(200 << 20).parent, self.disk)
        with free(0, 0):
            with self.assertRaisesRegex(LiChatError, "Platz"):
                Account.clean_media(b"x", "mp4")
            with self.assertRaisesRegex(bilder.PictureError, "Platz"):
                bilder.read_heif(b"x")

    @unittest.skipUnless(shutil.which("ffmpeg"), "ohne ffmpeg")
    def test_heic_and_clips_use_it(self):
        used, really = [], klartext.folder
        with mock.patch.object(klartext, "folder", side_effect=lambda size=0: used.append(size) or really(size)):
            bilder.read_heif(heic([RED]))
            with self.assertRaises(LiChatError):
                Account.clean_media(b"kein Video", "mp4")
        self.assertEqual((len(used), self.files()), (2, []))

    def test_left_overs_go(self):
        ended = self.other()
        ended.kill()
        ended.wait()
        running = self.other()
        (klartext.private() / "eigen.jpg").write_bytes(b"x")
        self.assertEqual(len(self.files()), 3)
        klartext.tidy()
        self.assertEqual([Path(f).name for f in self.files()], sorted(["foto.jpg", "eigen.jpg"], key=lambda n: next(f for f in self.files() if f.endswith(n))),
                         "nur die Kopie des beendeten LiChat ist weg")
        running.kill()
        running.wait()
        klartext.tidy()
        self.assertEqual([Path(f).name for f in self.files()], ["eigen.jpg"])

    def test_own_left_overs_after_starting_again(self):
        """After an update LiChat starts again as the same process."""
        again = self.other("import os, sys\nos.execv(sys.executable, [sys.executable, '-c', 'from lichat import klartext; klartext.tidy()'])")
        self.assertEqual(again.wait(), 0)
        self.assertEqual(self.files(), [])

    def test_left_overs_of_older_versions(self):
        tmp = self.root / "tmp"
        self.memory.mkdir()
        for name in ("tmp/lichat-abcd1234/ein.mp4", "tmp/lichat-abcd5678/urlaub.jpg", "tmp/fremd/ein.mp4", "tmp/lichat-vorhoeren-abc.m4a", "tmp/lichat-aufnahme-neu.m4a", "lauf/lichat/brief.pdf"):
            (self.root / name).parent.mkdir(exist_ok=True)
            (self.root / name).write_bytes(b"x")
        for entry in [*tmp.iterdir(), *self.memory.iterdir()]:
            if entry.name != "lichat-aufnahme-neu.m4a":            # may belong to a running one
                os.utime(entry, (time.time() - 7200,) * 2)
        klartext.tidy()
        self.assertEqual(self.files(), ["tmp/fremd/ein.mp4", "tmp/lichat-abcd5678/urlaub.jpg", "tmp/lichat-aufnahme-neu.m4a"])


class Drafts(unittest.TestCase):

    def test_waiting_photos_are_sealed_and_go(self):
        with tempfile.TemporaryDirectory() as folder:
            account = Account.__new__(Account)
            account.folder, account.key = Path(folder), b"k" * 32
            photo = {"data": b"BILDINHALT" * 9, "name": "Erika.jpg", "mime": "image/jpeg", "once": True, "secret": False, "marked": False, "as_file": False}
            account.set_draft_photos("ab", [photo])
            self.assertEqual(account.draft_photos("ab"), [photo])
            files = [p for p in Path(folder).rglob("*") if p.is_file()]
            self.assertTrue(files and not any(b"BILDINHALT" in p.read_bytes() or b"Erika" in p.read_bytes() for p in files))
            account.set_draft_photos("ab", [])
            self.assertEqual((account.draft_photos("ab"), [p for p in Path(folder).rglob("*") if p.is_file()]), ([], []))


if __name__ == "__main__":
    unittest.main()
