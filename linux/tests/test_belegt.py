"""What LiChat takes on this computer (lichat/belegt.py, f208)."""
import tempfile
import unittest
from pathlib import Path

import nie_echt  # noqa: E402,F401  never the real camera or microphone
from lichat.belegt import KINDS, kind_of, usage


class Usage(unittest.TestCase):
    def test_kinds(self):
        for info, kind in (({"art": "bild"}, "Fotos"), ({"art": "datei", "mime": "image/svg+xml"}, "Fotos"), ({"art": "datei", "mime": "video/mp4"}, "Videos"),
                           ({"art": "video", "rund": True}, "Videos"), ({"art": "sprache", "mime": "audio/mp4"}, "Sprachnachrichten"),
                           ({"art": "sticker", "mime": "image/webp"}, "Sticker"), ({"art": "datei", "mime": None}, "Dateien"), ({}, "Dateien")):
            self.assertEqual(kind_of(info), kind, info)

    def test_by_kind_and_conversation(self):
        with tempfile.TemporaryDirectory() as place:
            folder = Path(place)
            sizes = {"anhaenge/foto": 50, "anhaenge/film": 300, "anhaenge/film2.teil": 40, "anhaenge/brief": 20, "anhaenge/vergessen": 10, "chats.bin": 30, "sticker/a/b": 12,
                     "status/x": 8, "mastodon/bilder/y.bin": 16, "state.bin": 4}
            for name, size in sizes.items():
                path = folder / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"x" * size * 4096)
            (folder / "anderswo").symlink_to(folder / "anhaenge/film")          # not twice
            real = {n: (folder / n).lstat().st_blocks * 512 for n in sizes}
            shared = {"anhang": {"id": "foto", "art": "bild"}}
            chats = {"a": {"messages": [shared, shared, {"text": "ohne"}, {"anhang": None}, {"anhang": {"id": 5}}]},
                     "b": {"messages": [shared, {"anhang": {"id": "film", "mime": "video/mp4"}}, {"anhang": {"id": "film2", "mime": "video/mp4"}}, {"anhang": {"id": "nie", "art": "bild"}}]},
                     "c": {"messages": [{"anhang": {"id": "brief", "art": "datei"}}]}, "leer": {"messages": []}}
            found = usage(folder, chats)
            self.assertEqual(found["gespraeche"], [("b", real["anhaenge/foto"] + real["anhaenge/film"] + real["anhaenge/film2.teil"], 3), ("a", real["anhaenge/foto"], 1),
                                                   ("c", real["anhaenge/brief"], 1)])
            link = (folder / "anderswo").lstat().st_blocks * 512
            self.assertEqual(found["arten"], {"Fotos": real["anhaenge/foto"], "Videos": real["anhaenge/film"] + real["anhaenge/film2.teil"], "Sprachnachrichten": 0,
                                              "Dateien": real["anhaenge/brief"], "Nachrichten": real["chats.bin"], "Sticker": real["sticker/a/b"], "Status": real["status/x"],
                                              "Mastodon": real["mastodon/bilder/y.bin"], "Sonstiges": real["anhaenge/vergessen"] + real["state.bin"] + link})
            self.assertEqual((found["gesamt"], tuple(found["arten"])), (sum(real.values()) + link, KINDS))

    def test_nothing_there(self):
        self.assertEqual(usage("/gibt/es/nicht", {})["gesamt"], 0)


if __name__ == "__main__":
    unittest.main()
