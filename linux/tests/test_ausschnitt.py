"""The part of a photo that becomes a profile picture (afaa478e) – shared/ausschnitt/faelle.json, the same as Android."""
import io
import json
import unittest
from pathlib import Path

from PIL import Image

from lichat.account import Account
from lichat.ausschnitt import Crop

CASES = json.loads((Path(__file__).parents[2] / "shared/ausschnitt/faelle.json").read_text())["faelle"]


class AusschnittTest(unittest.TestCase):
    def test_the_same_as_android(self):
        for case in CASES:
            with self.subTest(case["name"]):
                size, crop = (case["breit"], case["hoch"]), Crop()
                for kind, *how in case["schritte"]:
                    crop = (crop.moved if kind == "ziehen" else crop.larger)(*size, *how)
                for want, have in zip([*case["mitte"], case["zoom"]], crop):
                    self.assertAlmostEqual(want, have, 4)
                self.assertEqual(case["quadrat"], list(crop.square(*size)))

    def test_what_is_chosen_is_what_arrives(self):
        # four quarters of their own colour; turned by the camera: what is seen counts, not how it is stored
        photo = Image.new("RGB", (1200, 800))
        for n, colour in enumerate(("red", "lime", "blue", "white")):
            photo.paste(colour, (n % 2 * 600, n // 2 * 400, n % 2 * 600 + 600, n // 2 * 400 + 400))
        for turned in (1, 6):
            exif = Image.Exif()
            exif[0x0112], exif[0x010F] = turned, "Mustermann"
            data = io.BytesIO()
            (photo.transpose(Image.Transpose.ROTATE_90) if turned == 6 else photo).save(data, "JPEG", quality=95, exif=exif)
            for at, want in (((0, 0), (255, 0, 0)), ((1, 0), (0, 255, 0)), ((0, 1), (0, 0, 255)), ((1, 1), (255, 255, 255))):
                made = Image.open(io.BytesIO(Account.prepare_picture(io.BytesIO(data.getvalue()), Crop(*at, 2.5).inside(1200, 800))))
                self.assertEqual(((512, 512), {}), (made.size, dict(made.getexif())))
                for spot in ((20, 20), (490, 490)):
                    self.assertTrue(all(abs(a - b) < 12 for a, b in zip(made.getpixel(spot), want)), (turned, at, made.getpixel(spot)))


if __name__ == "__main__":
    unittest.main()
