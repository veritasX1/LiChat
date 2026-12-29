"""Words on photos and videos in several fonts (4785b820): python3 -m unittest test_schriften"""
import importlib.util
import json
import subprocess
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path

import cairo
from PIL import Image

from lichat import account, bilder, schriften, status  # noqa: F401 (account first: the two import each other)

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "shared/texte/faelle.json").read_text(encoding="utf-8"))
RED, GREY = (255, 59, 48), (90, 90, 90)


def pixels(mark, size=(600, 200)):
    drawing = bilder.Drawing(Image.new("RGB", size, GREY))
    drawing.add(mark)
    return drawing.flat()


class Fonts(unittest.TestCase):
    def test_shared_cases(self):
        spec = importlib.util.spec_from_file_location("texte_faelle", ROOT / "tools/texte-faelle.py")
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        self.assertEqual(json.loads(json.dumps(tool.made())), CASES)

    def test_a_long_new_text(self):
        """All of it lies on the photo, with its area; changed later it keeps its size."""
        for ground in ("ohne", "voll"):
            drawing = bilder.Drawing(Image.new("RGB", (600, 400), GREY))
            drawing.add(bilder.Text("Ein ziemlich langer Satz für ein kleines Foto", (30, 200), RED, 60, ground=ground))
            wide = bilder.half(drawing.marks[0])[0]
            self.assertLess(drawing.marks[0].size, 60)
            self.assertAlmostEqual(2 * wide / 600, 0.94, delta=0.02)
            self.assertTrue(drawing.marks[0].at[0] - wide >= 0 and drawing.marks[0].at[0] + wide <= 600)
        drawing.add(bilder.Text("kurz", (300, 200), RED, 60))
        self.assertEqual(drawing.marks[1].size, 60)

    def test_every_file_and_its_licence_are_there(self):
        for font in CASES["schriften"]:
            self.assertTrue((ROOT / "shared/schriften" / font["datei"]).stat().st_size > 1000)
            self.assertIn("SIL OPEN FONT LICENSE", (ROOT / f"shared/schriften/{font['schluessel']}-lizenz.txt").read_text(encoding="utf-8"))
        self.assertLess(sum(f.stat().st_size for f in (ROOT / "shared/schriften").iterdir()), 1_000_000)

    def test_the_own_fonts_are_used_also_on_another_thread(self):
        """Pango has fonts for each thread: without adding them there the finished photo would look different from the screen."""
        def used():
            out = []
            cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, 10, 10))
            for _name, font in bilder.FONTS:
                layout, _ = bilder._layout(cr, "Grüße", 40, font)
                out.append(layout.get_line_readonly(0).runs[0].item.analysis.font.describe().get_family())
            return out
        there = []
        thread = threading.Thread(target=lambda: there.append(used()))
        thread.start()
        thread.join()
        self.assertEqual(used(), ["Inter", "Caveat", "Pacifico", "Lora", "Anton", "Courier Prime"])
        self.assertEqual(there, [used()])

    def test_never_an_empty_box(self):
        cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, 10, 10))
        for name, font in bilder.FONTS:
            for text in CASES["fremde_zeichen"]:
                self.assertEqual(bilder._layout(cr, text, 40, font)[0].get_unknown_glyphs_count(), 0, (name, text))

    def test_each_looks_different(self):
        text = bilder.Text("Hallo Welt", (300, 100), (0, 0, 0), 60)
        self.assertEqual(len({pixels(replace(text, font=font)).tobytes() for _n, font in bilder.FONTS}), 6)

    def test_the_area_behind(self):
        text = bilder.Text("Hallo", (300, 100), RED, 60)
        plain, full, half = (pixels(replace(text, ground=g)) for g in ("ohne", "voll", "halb"))
        wide, high = bilder.half(replace(text, ground="voll"))
        inside = round(300 - wide + 5), 100                    # in the area, left of the letters
        self.assertEqual((plain.getpixel(inside), full.getpixel(inside)), (GREY, RED))
        self.assertTrue(all(abs(a - (b + c) / 2) <= 1 for a, b, c in zip(half.getpixel(inside), RED, GREY)), half.getpixel(inside))
        for picture in (full, half):
            self.assertEqual(picture.getpixel((round(300 - wide - 3), 100)), GREY)
            self.assertEqual(picture.getpixel((300, round(100 - high - 3))), GREY)
            self.assertIn((255, 255, 255), {c for _n, c in picture.getcolors(200000)}, "weiße Schrift")
        self.assertGreater(wide, bilder.half(text)[0])
        self.assertTrue(bilder.touches(replace(text, ground="voll"), *inside, 1))

    def test_laid_over_a_film(self):
        """Every picture has it, at the right place; the sound stays, nothing else of the picture changes."""
        with tempfile.TemporaryDirectory() as folder:
            source, target = Path(folder) / "film.mp4", Path(folder) / "clip.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=0x5a5a5a:size=720x1280:rate=30:duration=2", "-f", "lavfi", "-i", "sine=duration=2", "-pix_fmt", "yuv420p", "-c:v", "libx264",
                            "-preset", "ultrafast", str(source)], check=True)
            drawing = bilder.Drawing.of(status.first_picture(source))
            self.assertEqual(drawing.picture.size, (720, 1280))
            drawing.add(bilder.Text("Hallo", (360, 300), RED, 100, ground="voll"))
            target.write_bytes(status.prepare_clip(source, drawing.overlay())[0])
            wide, _high = bilder.half(drawing.marks[0])
            for second in ("0", "1.8"):
                picture = Path(folder) / "bild.png"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", second, "-i", str(target), "-frames:v", "1", str(picture)], check=True)
                seen = Image.open(picture).convert("RGB")
                self.assertEqual(seen.size, (720, 1280))
                for at, colour in (((round(360 - wide + 12), 300), RED), ((360, 900), GREY)):
                    self.assertTrue(all(abs(a - b) < 12 for a, b in zip(seen.getpixel(at), colour)), (second, at, seen.getpixel(at)))
            # half transparent: as dark in the clip as on the screen (Android counted it twice)
            half = bilder.Drawing.of(status.first_picture(source))
            half.add(bilder.Text("Hallo", (360, 300), RED, 100, ground="halb"))
            made = Path(folder) / "halb.mp4"
            made.write_bytes(status.prepare_clip(source, half.overlay())[0])
            at = round(360 - wide + 12), 300
            clip, screen = bilder.Drawing.of(status.first_picture(made)).picture.convert("RGB").getpixel(at), half.flat().convert("RGB").getpixel(at)
            self.assertTrue(all(abs(a - b) < 8 for a, b in zip(clip, screen)), (clip, screen))
            streams = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(target)], capture_output=True, text=True).stdout.split()
            self.assertEqual(sorted(streams), ["audio", "video"])


if __name__ == "__main__":
    unittest.main()
