"""Previews of links (569d76bb): the rules, held to shared/vorschau/faelle.json like Android's, making one from a page on 127.0.0.1, and the way
through the encrypted message."""

import base64
import http.server
import io
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent.parent / "server")]

from PIL import Image  # noqa: E402

from lichat import account, masto_bilder, vorschau  # noqa: E402

CASES = json.loads((HERE.parent.parent / "shared/vorschau/faelle.json").read_text())["faelle"]
URL = "https://www.example.org/see"


def photo(kind="PNG", size=(1200, 900)):
    out = io.BytesIO()
    Image.effect_noise(size, 90).convert("RGB").save(out, kind)
    return out.getvalue()


class Rules(unittest.TestCase):
    def test_received(self):
        for case in CASES:
            with self.subTest(case["name"]):
                self.assertEqual(vorschau.received(case["vorschau"], case["text"]), case["gezeigt"])

    def test_same_site(self):
        for one, other, same in (("www.example.org", "example.org", True), ("example.org", "bilder.example.org", True), ("example.org", "badexample.org", False),
                                 ("a.example.org", "b.example.org", False), ("example.org", "example.com", False)):
            self.assertIs(vorschau.same_site(one, other), same, (one, other))

    def test_left_alone(self):
        for address in ("https://chat.example.org/e/AB2C-DE3F-GH4J-KM5N", "https://example.org/login", "https://example.org/Abmelden/", "https://example.org/newsletter/unsubscribe?id=5",
                        "https://example.org/x?token=abc", "https://example.org/x?action=confirm", "https://example.org/reset-password.php?u=1", "https://example.org/x?SID=9",
                        "https://example.org/m/a8Fk20dLq93nXz71bTqY", "https://example.org/#a8Fk20dLq93nXz71bTqY",
                        "https://example.org/d/3F2A9c10-7b4e-4d21-9a55-0c1de8f7b632", "https://example.org/x?id=3f2a9c10-7b4e-4d21-9a55-0c1de8f7b632"):
            self.assertTrue(vorschau.leave_alone(address), address)
            with mock.patch.object(vorschau, "load", side_effect=AssertionError("ruft ab")):
                self.assertIsNone(vorschau.made(address))
        for address in (URL, "https://example.org/", "https://example.org/2026/12/28/login-probleme-bei-der-bahn-was-jetzt-hilft", "https://www.example.org/watch?v=dQw4w9WgXcQ&t=20",
                        "https://example.org/wiki/Bodensee#Geschichte", "https://example.org/Donaudampfschifffahrtsgesellschaft"):
            self.assertFalse(vorschau.leave_alone(address), address)

    def test_what_a_page_says(self):
        for kind, data, said in (
                ("text/html", b"<title>Der\n See</title>", ("Der See", "", "")),
                ("text/html", b'<title>x</title><meta property="og:title" content="A &amp; B"><meta name=description content=Hallo><meta property="og:image" content="/b.png"></head><body><meta property="og:description" content="nein">', ("A & B", "Hallo", "/b.png")),
                ("text/html; charset=iso-8859-1", "<title>Größe</title>".encode("latin-1"), ("Größe", "", "")),
                ("text/html", '<meta charset="windows-1252"><title>Größe</title>'.encode("cp1252"), ("Größe", "", "")),
                ("text/html; charset=gibtesnicht", "<title>Größe</title>".encode(), ("Größe", "", "")),
                ("text/html", b"\xff\xfe\x00<<<!-- ", ("", "", ""))):
            self.assertEqual(vorschau.read(kind, data), said)

    def test_nobody_keeps_it_busy(self):
        for part in (b"<!--", b"<a ", b"<", b"<meta charset", b"&#", b"<![CDATA[", b'<meta content="'):
            begun = time.process_time()
            vorschau.read("text/html", part * ((1 << 20) // len(part)))
            self.assertLess(time.process_time() - begun, 3, part)


class Page(http.server.BaseHTTPRequestHandler):
    pages, asked = {}, []

    def do_GET(self):
        Page.asked.append((self.path, dict(self.headers)))
        code, kind, body, more = Page.pages.get(self.path, (404, "text/html", b"", {}))
        self.send_response(code)
        self.send_header("Content-Type", kind)
        for name, value in more.items():
            self.send_header(name, value)
        self.end_headers()
        try:
            for part in body if isinstance(body, list) else [body]:
                self.wfile.write(part)
                self.wfile.flush()
                if isinstance(body, list):
                    time.sleep(0.2)
        except OSError:
            pass

    def log_message(self, *_):
        pass


class Making(unittest.TestCase):
    def setUp(self):
        Page.pages, Page.asked = {}, []
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.hosts = []

        def where(url):
            parts = urllib.parse.urlsplit(url)
            self.hosts.append(parts.hostname)
            return f"http://127.0.0.1:{server.server_port}{parts.path}"
        patch = mock.patch.object(masto_bilder, "where", where)
        patch.start()
        self.addCleanup(patch.stop)

    def page(self, head, path="/see", code=200, kind="text/html; charset=utf-8", **more):
        Page.pages[path] = (code, kind, head if isinstance(head, (bytes, list)) else head.encode(), more)

    def test_whole(self):
        self.page('<title>x</title><meta property="og:title" content="Der See"><meta property="og:description" content="Baden erlaubt"><meta property="og:image" content="https://bilder.example.org/b.png">')
        Page.pages["/b.png"] = (200, "image/png", photo("JPEG"), {})             # whatever it calls itself
        made = vorschau.made(URL)
        self.assertEqual((made["url"], made["titel"], made["text"]), (URL, "Der See", "Baden erlaubt"))
        data = base64.b64decode(made["bild"])
        self.assertLessEqual(len(data), vorschau.PICTURE_MAX)
        with Image.open(io.BytesIO(data)) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(vorschau.jpeg_size(data), image.size)
        for _path, headers in Page.asked:
            self.assertEqual({k.lower() for k in headers} - {"host", "connection", "accept-encoding"}, {"user-agent", "accept"})
            self.assertNotIn("lichat", str(headers).lower())

    def test_goes_nowhere_else(self):
        self.page('<title>Der See</title><meta property="og:image" content="https://zaehler.example.com/b.png">')
        self.assertEqual(vorschau.made(URL), {"url": URL, "titel": "Der See"})
        for onward in ("https://other.example.com/see", "http://www.example.org/a", "https://127.0.0.1/", "https://fritz.box/", "//["):
            self.page("", code=302, Location=onward)
            self.assertIsNone(vorschau.made(URL), onward)
        self.assertEqual(set(self.hosts), {"www.example.org"})
        self.page("", code=301, Location="https://example.org/neu")
        self.page("<title>Neu</title>", path="/neu")
        self.assertEqual(vorschau.made(URL), {"url": URL, "titel": "Neu"})
        self.page("", code=302, Location="/see")
        self.hosts.clear()
        self.assertIsNone(vorschau.made(URL))
        self.assertEqual(len(self.hosts), vorschau.STEPS)
        self.hosts.clear()
        for address in ("http://www.example.org/see", "https://192.0.2.1/", "https://nas.local/"):
            self.assertIsNone(vorschau.made(address))
        self.assertEqual(self.hosts, [])

    def test_names_that_lead_home(self):
        """The name is one in the internet, its address is not."""
        with mock.patch.object(masto_bilder, "where", lambda url: url), \
                mock.patch.object(masto_bilder.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("192.0.2.1", 443))]), \
                mock.patch.object(masto_bilder.socket, "socket", side_effect=AssertionError("verbindet sich")):
            self.assertIsNone(vorschau.made(URL))

    def test_nothing_to_show(self):
        for head, more in (("", {}), ("<title> </title>", {}), ("<title>x</title>", {"kind": "application/pdf"}), ("<title>x</title>", {"code": 404})):
            self.page(head, **more)
            self.assertIsNone(vorschau.made(URL))

    def test_long_and_slow(self):
        self.page(b"<title>Lang</title></head>" + b"x" * (3 << 20))
        self.assertEqual(vorschau.made(URL)["titel"], "Lang")
        self.page('<title>Bild</title><meta property="og:image" content="/b.png">')
        for body in (b"\x89PNG" + b"x" * (2 << 20), b"kein Bild"):
            Page.pages["/b.png"] = (200, "image/png", body, {})
            self.assertEqual(vorschau.made(URL), {"url": URL, "titel": "Bild"})
        self.page([b" "] * 40)
        with mock.patch.object(vorschau, "LOAD_S", 1):
            begun = time.monotonic()
            self.assertIsNone(vorschau.made(URL))
            self.assertLess(time.monotonic() - begun, 2)


class Sending(unittest.TestCase):
    def test_through_the_message(self):
        from wsgiref.simple_server import WSGIRequestHandler, make_server
        from lichat_server.app import create_app
        with tempfile.TemporaryDirectory() as folder:
            server = create_app(str(Path(folder) / "server"))
            httpd = make_server("127.0.0.1", 0, server, handler_class=type("Quiet", (WSGIRequestHandler,), {"log_message": lambda *_: None}))
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            self.addCleanup(httpd.server_close)
            self.addCleanup(httpd.shutdown)
            erika, max_ = (account.Account.register(Path(folder) / n, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), n) for n in ("erika", "max"))
            cid = erika.start(["max"])
            shown = {"url": URL, "titel": "Der See", "bild": base64.b64encode(vorschau.small(photo())).decode()}
            erika.send(cid, f"Schau: {URL}", preview={**shown, "fremd": 1})
            sent = erika.chats[cid]["messages"][-1]
            max_.fetch()
            got = max_.chats[cid]["messages"][-1]
            self.assertEqual((got["text"], got["vorschau"]), (f"Schau: {URL}", shown))
            # once more after „Nicht gesendet“, and forwarded
            with mock.patch.object(erika, "_group_message", side_effect=account.LiChatError("Kein Netz")), mock.patch.object(erika, "_deliver", side_effect=lambda *a: a[2]):
                self.assertEqual(erika.send(cid, f"Noch mal {URL}", preview=shown)["vorschau"], shown)
                mine = erika.chats[cid]["messages"][-1]
                mine["status"] = "fehler"
                self.assertEqual(erika.retry(cid, mine["mid"])["vorschau"], shown)
            max_.forward(cid, got["mid"], cid)
            erika.fetch()
            self.assertEqual(erika.chats[cid]["messages"][-1]["vorschau"], shown)
            # what does not belong to the text is not even sent
            erika.send(cid, "Ohne Link", preview=shown)
            max_.fetch()
            self.assertNotIn("vorschau", max_.chats[cid]["messages"][-1])
            self.assertNotIn("vorschau", erika.chats[cid]["messages"][-1])
            erika.send(cid, URL, preview=shown, effect="tinte")
            max_.fetch()
            self.assertNotIn("vorschau", max_.chats[cid]["messages"][-1])
            # edited or called back: gone on both sides
            erika.edit(cid, sent["mid"], "Doch nicht")
            max_.fetch()
            for one in (erika, max_):
                self.assertNotIn("vorschau", one.find_message(cid, sent["mid"]))
            erika.send(cid, URL, preview=shown)
            again = erika.chats[cid]["messages"][-1]
            erika.unsend(cid, again["mid"])
            max_.fetch()
            for one in (erika, max_):
                self.assertNotIn("vorschau", one.find_message(cid, again["mid"]))


if __name__ == "__main__":
    unittest.main()
