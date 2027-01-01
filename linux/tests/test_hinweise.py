"""The words of „Was andere sehen“ (930e680d), and what stays here until the person has chosen: python3 -m unittest test_hinweise. No window, no Bluetooth."""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from wsgiref.simple_server import WSGIRequestHandler, make_server

from lichat import hinweise
from lichat.account import Account
from lichat_server.app import create_app


class Quiet(WSGIRequestHandler):
    def log_message(self, *_):
        pass


class Words(unittest.TestCase):
    def lines(self):
        return [one for part in hinweise.words()["abschnitte"] for one in part["zeilen"]]

    def test_every_line_says_something_here_and_nothing_is_left_open(self):
        self.assertEqual(len(self.lines()), len({one["id"] for one in self.lines()}))
        for one in self.lines():
            for here in (("Erikas Rechner", "02:00:00:00:00:01"), ("", ""), ("Erikas Rechner", "")):
                said = hinweise.text(one["id"], *here)
                self.assertTrue(said, one["id"])
                self.assertNotRegex(said, r"[{}]|„“|  ", one["id"])
            self.assertIn(one["wahl"], ("schalter", "vorhanden", "anrufe", "dateinamen", "keine"))

    def test_real_values_and_another_one_counts_as_new(self):
        here = "Erikas Rechner", "02:00:00:00:00:01"
        self.assertTrue(all(value in hinweise.text("bluetooth", *here) for value in here))
        self.assertNotEqual(hinweise.shown("bluetooth", *here), hinweise.shown("bluetooth", "Rechner", here[1]))
        self.assertEqual(hinweise.shown("meshtastic", *here), "")
        self.assertIn("Mit „Annehmen“ erfahren Max Mustermann und der Server, über den Max Mustermann anruft", hinweise.rings("Max Mustermann"))


class Names(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        app = create_app(str(self.root / "server"))
        self.addCleanup(app.store.finish)
        httpd = make_server("127.0.0.1", 0, app, handler_class=Quiet)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (httpd.shutdown(), httpd.server_close()))
        url = f"http://127.0.0.1:{httpd.server_port}"
        self.erika, self.max = (Account.register(self.root / n, url, app.store.create_invite(), n) for n in ("erika", "max"))
        self.cid = self.erika.start(["max"])
        self.max.fetch()

    def arrives(self, name, mime="application/pdf"):
        self.erika.send_attachment(self.cid, b"%PDF-1.4", name, mime, "datei")
        self.max.fetch()
        return self.max.chats[self.cid]["messages"][-1]["anhang"]["name"]

    def test_a_document_keeps_its_name_only_if_chosen(self):
        self.assertIsNone(self.erika.file_names)
        self.assertEqual(self.arrives("Kündigung Erika Mustermann.PDF"), "Dokument.pdf")
        self.assertEqual([self.arrives(n) for n in ("ohne Endung", "Brief.an die Bank", "a.tar.gz", ".geheim")], ["Dokument", "Dokument", "Dokument.gz", "Dokument.geheim"])
        self.erika.set_file_names(True)
        self.assertEqual(self.arrives("Rezept.pdf"), "Rezept.pdf")
        self.assertIs(Account(self.erika.folder).file_names, True)
        self.erika.set_file_names(False)
        self.assertEqual(self.arrives("Rezept.pdf"), "Dokument.pdf")
        # passed on: here, too, the choice counts
        self.max.set_file_names(False)
        self.erika.set_file_names(True)
        self.arrives("Rezept.pdf")
        other = self.max.start(["erika"], title="Zweites")
        self.max.forward(self.cid, self.max.chats[self.cid]["messages"][-1]["mid"], other)
        self.assertEqual(self.max.chats[other]["messages"][-1]["anhang"]["name"], "Dokument.pdf")

    def test_not_kept_is_not_chosen(self):
        with mock.patch.object(self.erika, "save", side_effect=OSError(28, "voll")), self.assertRaises(OSError):
            self.erika.set_file_names(True)
        self.assertIsNone(self.erika.file_names)


if __name__ == "__main__":
    unittest.main()
