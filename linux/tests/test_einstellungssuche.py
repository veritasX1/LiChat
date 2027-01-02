"""d5424131: the settings are found by what people call them (twin of EinstellungssucheTest.kt), and every setting has its place."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lichat.einstellungssuche import ALL, ONLY_HERE, find  # noqa: E402


class Search(unittest.TestCase):
    def test_what_people_call_it(self):
        for query, key in (("Backup", "sicherung"), ("gerät", "geraete"), ("geraet", "geraete"), ("Dunkelmodus", "darstellung"), ("Fingerabdruck", "sperre"), ("mast", "mastodon"),
                           ("Account löschen", "konto"), ("  bluetooth ", "ohnenetz"), ("Töne", "toene"), ("gelesen", "nachrichten"), ("HD", "fotos")):
            self.assertEqual(find(query)[0].key, key, query)
        for none in ("", "  ", "…", "xyz", "backup xyz"):
            self.assertEqual(find(none), [], none)

    def test_only_what_is_there(self):
        self.assertNotIn("mastodon", [p.key for p in find("Mastodon", lambda p: p.key != "mastodon")])
        keys = [p.key for p in ALL + ONLY_HERE]
        self.assertEqual(len(keys), len(set(keys)))


if __name__ == "__main__":
    unittest.main()
