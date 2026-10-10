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


def webp_small(color):
    out = io.BytesIO()
    Image.new("RGBA", (16, 16), color).save(out, "WEBP", lossless=True)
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
    # checkerboard (Olaf 10.10.): 48×40, cells of 8 that start 3 px in (cut cell at the edge), white/light grey, a
    # white square motif with a dark outline on one side only – the flood bites into it, closing fills the bites.
    width, height, cell, start = 48, 40, 8, 5
    light, dark = 0xFFFFFFFF, 0xFFCCCCCC
    karo = []
    for y in range(height):
        for x in range(width):
            colour = light if (((x + start) // cell + (y + start) // cell) % 2 == 0) else dark
            if 14 <= x < 34 and 10 <= y < 30:
                colour = 0xFF202020 if x == 14 else 0xFFFFFFFF
            karo.append(colour)
    pattern = sticker.learn_checker(karo, width, height)
    gone = sticker.checker_mask(karo, width, height, pattern)
    image = Image.new("RGBA", (width, height))
    image.putdata([((p >> 16) & 255, (p >> 8) & 255, p & 255, 255) for p in karo])
    kept = sticker.remove_checkerboard(image, smooth=False).getchannel("A")
    cases["karo"] = {"breite": width, "hoehe": height, "ein": karo, "zelle": pattern["zelle"], "versatz": pattern["versatz"],
                     "hell": list(pattern["hell"]), "dunkel": list(pattern["dunkel"]), "erste_hell": pattern["erste_hell"],
                     "weg": "".join(str(g) for g in gone), "behalten": "".join("1" if a else "0" for a in kept.tobytes()),
                     "erkannt": sticker.has_checkerboard(karo, width, height)}
    noise = [0xFF000000 | ((x * 37 + y * 91) % 256) << 16 | ((x * 13) % 256) << 8 | (y * 7) % 256 for y in range(40) for x in range(48)]
    cases["kein_karo"] = {"breite": 48, "hoehe": 40, "ein": noise, "erkannt": sticker.has_checkerboard(noise, 48, 40)}
    # archives (Olaf 10.10.): the archive's own files one pack, every folder another; bad names only group, never paths
    import tarfile
    import zipfile as zf
    small = {"a.webp": webp_small((1, 0, 0, 255)), "pepe/happy.webp": webp_small((0, 1, 0, 255)),
             "pepe/sad.webp": webp_small((0, 0, 1, 255)), "../../boese.webp": webp_small((2, 2, 2, 255)),
             "__MACOSX/pepe/._happy.webp": b"x", "pepe/notiz.txt": b"kein Bild"}
    out = io.BytesIO()
    with zf.ZipFile(out, "w", zf.ZIP_DEFLATED) as archive:
        for name, data in small.items():
            archive.writestr(name, data)
    zipped = out.getvalue()
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for name, data in (("Tiere/eins.webp", small["a.webp"]), ("Tiere/Katzen/zwei.webp", small["pepe/sad.webp"])):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    tgz = out.getvalue()
    cases["archive"] = [
        {"name": "zip_ordner", "ein": zipped.hex(), "art": "zip", "archivname": "Olafs Archiv",
         "pakete": [[p["name"], len(p["sticker"])] for p in sticker.parse_archive(zipped, "Olafs Archiv")]},
        {"name": "tar_gz", "ein": tgz.hex(), "art": "tar.gz", "archivname": "Tiere",
         "pakete": [[p["name"], len(p["sticker"])] for p in sticker.parse_archive(tgz, "Tiere")]},
    ]
    cases["archiv_art"] = {"rar4": "526172211a0700cf", "rar5": "526172211a07010000", "7z": "377abcaf271c0004",
                           "tgs_ist_kein_archiv": tgs().hex()}
    cases["sichere_namen"] = [["../../etc/passwd", "etc/passwd"], ["C:\\temp\\x.png", "temp/x.png"], ["/abs/a.webp", "abs/a.webp"],
                              ["pepe/./happy.webp", "pepe/happy.webp"]]
    cases["behalten"] = {"tag": 86400, "woche": 604800, "monat": 2592000, "immer": None, "standard": "woche"}
    (ROOT / "docs" / "sticker-faelle.json").write_text(json.dumps(cases, indent=1, ensure_ascii=False) + "\n")
    print("docs/sticker-faelle.json geschrieben")


if __name__ == "__main__":
    main()
