"""198a12be: very long texts – the limit and the pieces (shared/langtext/faelle.json), nothing covered opens, no address is shortened, and what
a real server takes. Invented people, a server in this process."""
import json
import os
import random
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "linux"), str(ROOT / "server")]
SCRATCH = tempfile.TemporaryDirectory()
os.environ["XDG_DATA_HOME"] = SCRATCH.name

from lichat import langtext  # noqa: E402
from lichat.account import Account, LiChatError  # noqa: E402
from lichat.notizen import NOTES  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

CASES = json.loads((ROOT / "shared/langtext/faelle.json").read_text())


def text(parts):
    return "".join(piece * often for piece, often in parts)


class Quiet(WSGIRequestHandler):
    def log_message(self, *_):
        pass


class Pieces(unittest.TestCase):
    def test_weight(self):
        for case in CASES["gewicht"]:
            self.assertEqual((langtext.weight(text(case["text"])), langtext.fits(text(case["text"]))), (case["gewicht"], case["passt"]), case["name"])

    def test_never_too_light(self):
        some = random.Random(1)
        for _ in range(500):
            made = "".join(some.choice('ab "\\/\n\r\t\b\füß€😀\u2028\x7f\x01') for _ in range(60))
            self.assertGreaterEqual(langtext.weight(made), len(json.dumps(made, ensure_ascii=False).encode()) - 2, repr(made))

    def test_pieces(self):
        for case in CASES["abschnitte"]:
            self.assertEqual([list(p) for p in langtext.pieces(text(case["text"]), case["links"], case["groesse"])], case["erwartet"], case["name"])

    def test_short_stays_whole(self):
        self.assertIsNone(langtext.start("kurz"))
        self.assertIsNone(langtext.start("*" + "a" * langtext.SHOWN + "*"))          # counted is what is seen


class Drawn(unittest.TestCase):
    def setUp(self):
        from lichat.app import bubble_markup
        self.draw = bubble_markup

    def test_covered_stays_covered(self):
        made = "wort " * 590 + "||" + ("geheim " * 100).strip() + "|| ende"
        part = langtext.start(made)
        here = self.draw(made, part=part)
        place = here.index("geheim")
        self.assertGreater(here.rfind('fgalpha="1"', 0, place), here.rfind("</span>", 0, place))
        self.assertNotIn("||", here)
        self.assertIn('fgalpha="1"', self.draw(made, part=langtext.parts(made)[1]))

    def test_address_is_never_shortened(self):
        whole = "https://beispiel.test/" + "x" * 50
        for made in ("wort " * 598 + whole + " ende", "wort " * 598 + f"[Titel der Seite]({whole}) ende" + " wort" * 20):
            self.assertGreater(len(langtext.parts(made)), 1)
            drawn = [self.draw(made, part=p) for p in langtext.parts(made)]
            self.assertEqual(sum(f'href="{whole}"' in d for d in drawn), 1)
            self.assertEqual(sum(d.count("<a ") for d in drawn), 1)


class Sent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = create_app(str(Path(SCRATCH.name) / "server"))
        cls.httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{cls.httpd.server_port}"
        cls.erika, cls.max = [Account.register(Path(SCRATCH.name) / n, url, server.store.create_invite(), n) for n in ("erika", "max")]
        cls.cid = cls.erika.start(["max"], "")
        cls.max.fetch()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_just_below_arrives(self):
        for letter, each in (("a", 1), ("ä", 2), ("😀", 4), ('"', 2), ("x\n", 3)):
            made = (letter * (langtext.MOST // each - 1)).strip()
            self.erika.send(self.cid, made)
            self.max.fetch()
            self.assertEqual(self.max.chats[self.cid]["messages"][-1]["text"], made, letter)

    def test_above_is_said_and_nothing_laid_down(self):
        before = len(self.erika.chats[self.cid]["messages"])
        with self.assertRaises(LiChatError) as said:
            self.erika.send(self.cid, "ä" * (langtext.MOST // 2 + 1), defer=True)
        self.assertEqual(str(said.exception), langtext.TOO_LONG)
        self.assertEqual(len(self.erika.chats[self.cid]["messages"]), before)

    def test_edit(self):
        self.erika.send(self.cid, "kurz")
        mid = self.erika.chats[self.cid]["messages"][-1]["mid"]
        with self.assertRaises(LiChatError):
            self.erika.edit(self.cid, mid, "a" * (langtext.MOST + 1))
        self.assertEqual(self.erika.find_message(self.cid, mid)["text"], "kurz")

    def test_laid_down_before_the_limit(self):
        message = self.erika.send(self.cid, "kurz", defer=True)
        message["text"] = "a" * (langtext.MOST + 1)
        with self.assertRaises(LiChatError) as said:
            self.erika._deliver(self.cid, message, {"t": "text", "text": message["text"], "at": message["at"], "mid": message["mid"]})
        self.assertEqual(str(said.exception), langtext.TOO_LONG)
        self.assertEqual(self.erika.find_message(self.cid, message["mid"])["status"], "fehler")

    def test_a_note_may_be_longer(self):
        self.erika.notes_open()
        self.erika.send(NOTES, "a" * (langtext.MOST + 1))


if __name__ == "__main__":
    unittest.main()
