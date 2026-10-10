#!/usr/bin/env python3
"""Writes docs/sticker-faelle.json – the cases both twins check (linux/tests/test_sticker.py, Android StickerTest).
Only our own test data: small pictures made here, a Signal test pack encrypted here with a made-up key."""

import gzip
import hashlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "linux"))
from PIL import Image  # noqa: E402

from lichat import sticker  # noqa: E402


def webp_with_metadata():
    image = Image.new("RGBA", (16, 16), (255, 0, 0, 128))
    exif = Image.Exif()
    exif[0x010F] = "Testkamera"
    out = io.BytesIO()
    image.save(out, "WEBP", lossless=True, exif=exif.tobytes(), xmp=b"<x:xmpmeta>Testort</x:xmpmeta>")
    return out.getvalue()


def animated_webp():
    frames = [Image.new("RGBA", (16, 16), (255, 0, 0, 255)), Image.new("RGBA", (16, 16), (0, 0, 255, 128))]
    out = io.BytesIO()
    frames[0].save(out, "WEBP", save_all=True, append_images=frames[1:], duration=100, loop=0, lossless=True)
    return out.getvalue()


def apng_with_text():
    frames = [Image.new("RGBA", (8, 8), (0, 255, 0, 255)), Image.new("RGBA", (8, 8), (0, 0, 0, 0))]
    out = io.BytesIO()
    from PIL import PngImagePlugin
    info = PngImagePlugin.PngInfo()
    info.add_text("Author", "Testperson")
    frames[0].save(out, "PNG", save_all=True, append_images=frames[1:], duration=100, loop=0, pnginfo=info)
    return out.getvalue()


def tgs():
    lottie = {"v": "5.5.2", "fr": 60, "ip": 0, "op": 60, "w": 512, "h": 512, "tgs": 1, "layers": [],
              "meta": {"g": "Testgenerator", "a": "Testautor"}}
    return gzip.compress(json.dumps(lottie).encode(), mtime=0)


def main():
    cases = {"zweck": "Karte 32c97057: Sticker – beide Zwillinge prüfen gegen diese Datei (Werte hex).", "saeubern": []}
    for name, data in (("webp_exif_xmp", webp_with_metadata()), ("webp_animiert", animated_webp()),
                       ("apng_text", apng_with_text())):
        clean, mime = sticker.clean(data)
        cases["saeubern"].append({"name": name, "ein": data.hex(), "mime": mime, "aus_sha256": hashlib.sha256(clean).hexdigest(),
                                  "animiert": sticker.animated(data)})
    cases["tgs"] = {"ein": tgs().hex(), "ohne": "meta", "behaelt": ["layers", "fr", "w"]}
    cases["kein_sticker"] = [b"%PDF-1.7 kein Sticker".hex(), b"\x89PNG\r\n\x1a\n".hex() + "00"]
    key = "11" * 32
    plain = b"Signal-Teststicker"
    cases["signal"] = {
        "pack_key": key,
        "blob": sticker.signal_encrypt(plain, key, iv=b"\x22" * 16).hex(),
        "klartext": plain.hex(),
        "manifest": sticker.signal_manifest("Testpaket", "Testperson", [(0, "😀"), (1, "🎉")]).hex(),
        "manifest_name": "Testpaket", "manifest_autor": "Testperson", "manifest_sticker": [[0, "😀"], [1, "🎉"]],
    }
    cases["signal_links"] = [
        {"ein": "https://signal.art/addstickers/#pack_id=" + "ab" * 16 + "&pack_key=" + "cd" * 32,
         "aus": ["ab" * 16, "cd" * 32]},
        {"ein": "sgnl://addstickers/?pack_key=" + "CD" * 32 + "&pack_id=" + "AB" * 16, "aus": ["ab" * 16, "cd" * 32]},
        {"ein": "https://example.org/#pack_id=" + "ab" * 16 + "&pack_key=" + "cd" * 32, "aus": None},
        {"ein": "https://signal.art/addstickers/#pack_id=zz", "aus": None},
    ]
    # background: a 5×5 picture, white around, a red pixel in the middle and one white pixel inside the red (not
    # touching the edge – it stays). Pixels as 0xAARRGGBB.
    W, R = 0xFFFFFFFF, 0xFFFF0000
    grid = [W, W, W, W, W,
            W, R, R, R, W,
            W, R, W, R, W,
            W, R, R, R, W,
            W, W, W, W, W]
    out = [(0x00FFFFFF if (p == W and not (1 <= i % 5 <= 3 and 1 <= i // 5 <= 3)) else p) for i, p in enumerate(grid)]
    cases["freistellen"] = {"breite": 5, "hoehe": 5, "toleranz": 40, "ein": grid, "aus": out}
    cases["behalten"] = {"tag": 86400, "woche": 604800, "monat": 2592000, "immer": None, "standard": "woche"}
    (ROOT / "docs" / "sticker-faelle.json").write_text(json.dumps(cases, indent=1, ensure_ascii=False) + "\n")
    print("docs/sticker-faelle.json geschrieben")


if __name__ == "__main__":
    main()
