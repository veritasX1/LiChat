#!/usr/bin/env python3
"""Makes shared/schriften/ (4785b820): the fonts for words on photos and videos, only their Latin letters, so that the app stays small.
What is missing (Greek, Cyrillic, emoji) the system draws with its own font. Needs libharfbuzz-subset, nothing from the net.

    tools/schriften.py <folder with the original files>

Lora is taken over unchanged: its licence reserves the name for the unchanged font. The others reserve none."""
import ctypes
import shutil
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "shared/schriften"
FONTS = {"klassisch": ("Inter-Bold.otf", "inter-OFL.txt", True), "handschrift": ("Caveat-Bold.ttf", "caveat-OFL.txt", True), "schwungvoll": ("pacifico.ttf", "pacifico-OFL.txt", True),
         "buch": ("Lora-Bold.ttf", "lora-OFL.txt", False), "plakat": ("anton.ttf", "anton-OFL.txt", True), "schreibmaschine": ("courierprime.ttf", "courierprime-OFL.txt", True)}
LETTERS = ((0x20, 0x7E), (0xA0, 0x17F), (0x18F, 0x18F), (0x192, 0x192), (0x1E6, 0x1E7), (0x218, 0x21B), (0x259, 0x259), (0x2C6, 0x2DD), (0x300, 0x304), (0x306, 0x30C), (0x326, 0x328),
           (0x1E80, 0x1E85), (0x1E9E, 0x1E9E), (0x1EF2, 0x1EF3), (0x2010, 0x2026), (0x2030, 0x2030), (0x2032, 0x2033), (0x2039, 0x203A), (0x2044, 0x2044), (0x20AC, 0x20AC),
           (0x2122, 0x2122), (0x2190, 0x2193), (0x2212, 0x2212), (0x2260, 0x2265))
NAME_ID, LICENCE = 4, (13, 14)

P, U = ctypes.c_void_p, ctypes.c_uint


def shrink(source, target):
    base, sub = ctypes.CDLL("libharfbuzz.so.0"), ctypes.CDLL("libharfbuzz-subset.so.0")

    def call(lib, name, result, *values):
        function = getattr(lib, name)
        function.restype, function.argtypes = result, [type(v) for v in values]
        return function(*values)
    face = P(call(base, "hb_face_create", P, P(call(base, "hb_blob_create_from_file_or_fail", P, ctypes.c_char_p(str(source).encode()))), U(0)))
    wanted = P(call(sub, "hb_subset_input_create_or_fail", P))
    letters = P(call(sub, "hb_subset_input_unicode_set", P, wanted))
    for first, last in LETTERS:
        call(base, "hb_set_add_range", None, letters, U(first), U(last))
    names = P(call(sub, "hb_subset_input_set", P, wanted, U(NAME_ID)))
    for number in LICENCE:
        call(base, "hb_set_add", None, names, U(number))
    small = call(sub, "hb_subset_or_fail", P, face, wanted)
    if not small:
        raise SystemExit(f"{source}: ließ sich nicht kürzen")
    blob, length = P(call(base, "hb_face_reference_blob", P, P(small))), U()
    data = call(base, "hb_blob_get_data", P, blob, ctypes.pointer(length))
    target.write_bytes(ctypes.string_at(data, length.value))


def main():
    folder = Path(sys.argv[1])
    OUT.mkdir(exist_ok=True)
    for key, (font, licence, less) in FONTS.items():
        target = OUT / (key + Path(font).suffix)
        shrink(folder / font, target) if less else shutil.copyfile(folder / font, target)
        shutil.copyfile(folder / licence, OUT / f"{key}-lizenz.txt")
        print(f"{target.name}: {target.stat().st_size / 1000:.0f} kB")


if __name__ == "__main__":
    main()
