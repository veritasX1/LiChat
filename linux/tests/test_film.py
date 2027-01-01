"""Videos before they are sent (lichat/film.py, e3d7d0fd): picture, length, drafts and what arrives."""
import io
import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

from PIL import Image

from lichat import film
from lichat.account import Account, unb64
from lichat_server.app import create_app


def make(path, *more, size="320x180", seconds=3, before=()):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *before, "-f", "lavfi", "-i", f"color=c=red:s={size}:r=10:d={seconds}", *more, "-pix_fmt", "yuv420p",
                    "-metadata", "location=+50.7+007.1/", str(path)], check=True, timeout=60)
    return path


class Films(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.place = Path(place.name)

    def test_picture_and_length(self):
        for size, wanted in (("320x180", (320, 180)), ("1280x720", (640, 360)), ("360x1280", (180, 640))):
            picture, seconds = film.look(make(self.place / "a b's ü.mp4", size=size))
            image = Image.open(io.BytesIO(picture))
            self.assertEqual((image.size, round(seconds)), (wanted, 3))
            red = image.convert("RGB").getpixel((5, 5))
            self.assertTrue(red[0] > 200 and red[1] < 60, red)
        self.assertEqual(Image.open(io.BytesIO(film.look(self.place / "a b's ü.mp4", 320)[0])).size, (90, 320))

    def test_a_phone_held_upright(self):
        make(self.place / "quer.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", str(self.place / "quer.mp4"), "-c", "copy", str(self.place / "hoch.mp4")], check=True, timeout=60)
        self.assertEqual(Image.open(io.BytesIO(film.look(self.place / "hoch.mp4")[0])).size, (180, 320))

    def test_what_is_none(self):
        (self.place / "x.mp4").write_bytes(b"kein Film")
        self.assertEqual(film.look(self.place / "x.mp4"), (None, None))
        self.assertEqual(film.look(self.place / "fehlt.mp4"), (None, None))
        self.assertIsNotNone(film.look(make(self.place / "kurz.mp4", seconds=0.2))[0])
        # a list of other files, as if it were a video: ffmpeg must not go and fetch them
        (self.place / "liste.mp4").write_text("#EXTM3U\n#EXTINF:1,\nhttp://127.0.0.1:9/x.ts\n")
        self.assertEqual(film.look(self.place / "liste.mp4")[0], None)

    def test_clock(self):
        self.assertEqual([film.clock(s) for s in (0, 7.4, 59.6, 3599, 3600, None)], ["0:00", "0:07", "1:00", "59:59", "1:00:00", "0:00"])
        self.assertEqual([film.is_video(n) for n in ("a.MP4", "b.mov", "c.jpg", "d", "e.webm")], [True, True, False, False, True])

    def test_what_arrives_and_the_draft(self):
        server = create_app(str(self.place / "server"))
        self.addCleanup(server.store.finish)
        quiet = type("Quiet", (WSGIRequestHandler,), {"log_message": lambda *_: None})
        httpd = make_server("127.0.0.1", 0, server, handler_class=quiet)
        threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(httpd.shutdown)
        erika, max_ = (Account.register(self.place / n, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), n) for n in ("erika", "max"))
        cid = erika.start(["max"])
        max_.fetch(), erika.fetch()
        path = make(self.place / "See.mp4")
        for given in (path, path.read_bytes()):
            erika.send_attachment(cid, given, "See.mp4", "video/mp4", "video", caption="Schau")
            max_.fetch()
            message = max_.chats[cid]["messages"][-1]
            info = message["anhang"]
            self.assertEqual((message["text"], info["art"], round(info["dauer"])), ("Schau", "video", 3))
            self.assertEqual(Image.open(io.BytesIO(unb64(info["vorschau"]))).size, (320, 180))
            self.assertNotIn(b"+50.7", max_.open_attachment(info))
        waiting = [{"data": b"", "name": "See.mp4", "mime": "video/mp4", "once": False, "secret": False, "marked": False, "as_file": False, "path": str(path), "seconds": 3.0},
                   {"data": b"foto", "name": "a.jpg", "mime": "image/jpeg", "once": True, "secret": False, "marked": False, "as_file": False}]
        erika.set_draft_photos(cid, waiting)
        self.assertEqual(Account(erika.folder).draft_photos(cid), waiting)
        self.assertNotIn(b"See.mp4", b"".join(p.read_bytes() for p in (erika.folder / "entwuerfe").rglob("*") if p.is_file()), "sealed")
        json.dumps(erika._history())


if __name__ == "__main__":
    unittest.main()
