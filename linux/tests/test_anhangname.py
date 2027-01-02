"""What an attachment is called in the folder from which another program opens it."""
import tempfile
import unittest
from pathlib import Path

from lichat import klartext

KEY = "0123456789abcdef"


class Names(unittest.TestCase):
    def test_ordinary_names_stay(self):
        for said in ("Rechnung Mai.pdf", "Grüße aus Köln (2).jpg", "写真.png", "archiv.tar.gz", "Größe+Gewicht, neu_1.ods", "README", "写真"):
            self.assertEqual(klartext.name(said, KEY), "01234567-" + said)
        self.assertEqual(klartext.name("Gru\u0308ße.txt", KEY), "01234567-Grüße.txt")

    def test_only_harmless_signs(self):
        for said, kept in (("../../x.pdf", "x.pdf"), ("a/b\\c.pdf", "a_b_c.pdf"), ("a\nb\x00c.pdf", "a_b_c.pdf"), ("foto\u202egpj.exe", "foto_gpj.exe"),
                           ("-rf.txt", "rf.txt"), (".versteckt", "versteckt"), ("😀.pdf", "anhang.pdf"), ("$(ls)`x`;&|.txt", "(ls)_x.txt"), ("a%20b'\".txt", "a_20b.txt")):
            self.assertEqual(klartext.name(said, KEY), "01234567-" + kept)
        for nothing in ("", None, "...", "/", 5):
            self.assertRegex(klartext.name(nothing, KEY), r"^01234567-(anhang|5)$")
        self.assertEqual(klartext.name("x.txt", "../../../etc"), "________-x.txt")

    def test_not_too_long(self):
        with tempfile.TemporaryDirectory() as folder:
            for sign in ("a", "ü", "写", "😀", "𒀀"):
                got = klartext.name(sign * 500 + ".pdf", KEY)
                self.assertTrue(got.endswith(".pdf"))
                (Path(folder) / got).write_bytes(b"")
            self.assertLess(len(klartext.name("a." + "b" * 500, KEY)), 100)


if __name__ == "__main__":
    unittest.main()
