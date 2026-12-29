"""Pictures from others (b71bb9c5): the size counts before anything is unpacked. python3 -m unittest test_textur"""
import io
import subprocess
import sys
import unittest
from pathlib import Path

from PIL import Image

from lichat import bilder, textur
from lichat.textur import GLib

LINUX = Path(__file__).resolve().parents[1]
MEASURE = """
import io, sys
sys.path.insert(0, sys.argv[1])
from lichat import app, photo_view
from lichat.textur import GLib
data = sys.stdin.buffer.read()
def peak():
    return next(int(l.split()[1]) for l in open("/proc/self/status") if l.startswith("VmHWM")) // 1024
import PIL.PngImagePlugin, PIL.JpegImagePlugin
before = peak()
try:
    done = {"blase": app.for_bubble, "ansicht": photo_view.texture_of, "vorschau": app.picture_texture, "verpixelt": app.Window.pixelated}[sys.argv[2]](data)
except (GLib.Error, OSError, photo_view.bilder.PictureError):
    done = None
print(done is not None, peak() - before)
"""


def png(size, moving=False):
    picture, out = Image.new("P", size), io.BytesIO()
    if moving:
        second = picture.copy()
        second.putpixel((0, 0), 1)
        picture.save(out, "PNG", save_all=True, append_images=[second], duration=100, compress_level=9)
    else:
        picture.save(out, "PNG", compress_level=9)
    return out.getvalue()


def jpeg(size, **more):
    out = io.BytesIO()
    Image.effect_noise((64, 48), 90).convert("RGB").resize(size).save(out, "JPEG", quality=60, **more)
    return out.getvalue()


class Textur(unittest.TestCase):
    def measured(self, how, data):
        done = subprocess.run([sys.executable, "-W", "ignore", "-c", MEASURE, str(LINUX), how], input=data, capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode()[-500:])
        shown, more = done.stdout.split()
        return shown == b"True", int(more)

    def test_a_small_file_never_becomes_a_huge_picture(self):
        moving, still, little = png((9000, 9000), moving=True), png((13000, 13000)), png((8000, 8000))
        self.assertLess(len(little), 64 * 1024, "passt als Vorschau in eine Nachricht")
        for how, data in (("blase", moving), ("blase", still), ("ansicht", still), ("vorschau", little), ("verpixelt", little)):
            with self.subTest(how):
                shown, more = self.measured(how, data)
                self.assertFalse(shown)
                self.assertLess(more, 40, "MB dabei belegt")

    def test_ordinary_pictures_go_on(self):
        photo = jpeg((8160, 6120))                       # 50 megapixels
        self.assertTrue(textur.fits(photo))
        with Image.open(io.BytesIO(textur.smaller(photo, 720))) as image:
            self.assertEqual((image.format, max(image.size)), ("JPEG", 720))
        small = png((300, 200))
        self.assertIs(textur.smaller(small, 720), small)
        shown = textur.texture(small)
        self.assertEqual((shown.get_width(), shown.get_height()), (300, 200))
        with Image.open(io.BytesIO(textur.smaller(png((1500, 900), moving=True), 720))) as image:
            self.assertEqual(image.size, (720, 432), "ein bewegtes steht mit seinem ersten Bild da")
        larger = jpeg((9000, 7000))                      # beyond: a JPEG is made smaller while it is read
        self.assertEqual(max(Image.open(io.BytesIO(textur.smaller(larger, 720))).size), 720)
        self.assertIsNone(textur.smaller(jpeg((9000, 7000), progressive=True), 720), "mehrere Durchgänge lägen ganz im Speicher")

    def test_very_large_photos_open_without_much_memory(self):
        """108 and 200 megapixels, as telephones take them: seen at a fraction, never unpacked whole."""
        for size in ((12000, 9000), (16320, 12240)):
            with self.subTest(size):
                shown, more = self.measured("ansicht", jpeg(size))
                self.assertTrue(shown)
                self.assertLess(more, 280, "MB dabei belegt")

    def test_no_picture(self):
        for data in (b"", b"kein Bild", b"\x89PNG\r\n\x1a\n" + bytes(40), b"\xff\xd8\xff\xe0" + bytes(40)):
            self.assertFalse(textur.fits(data))
            self.assertIsNone(textur.smaller(data, 720))
            with self.assertRaises(GLib.Error):
                textur.texture(data)
        self.assertEqual(bilder.TOO_LARGE, "Dieses Foto ist zu groß")


if __name__ == "__main__":
    unittest.main()
