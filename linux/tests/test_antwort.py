"""An answer with a photo, a file, a recording, a sticker (569d76bb): shared/antwort/faelle.json, and between real accounts on a real server in this process."""
import io
import json
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import test_account
from test_sprache import tone
from lichat.account import LiChatError

CASES = json.loads((Path(__file__).resolve().parents[2] / "shared/antwort/faelle.json").read_text())["faelle"]
MB = 1 << 20


def photo(form="JPEG", colour="teal"):
    out = io.BytesIO()
    Image.new("RGB", (120, 90), colour).save(out, form)
    return out.getvalue()


class Answers(test_account.Base):
    def setUp(self):
        super().setUp()
        self.erika, self.bernd = self.person("erika"), self.person("bernd")
        self.cid = self.erika.chat_with("bernd")
        self.erika.send(self.cid, "Wie sieht es ||geheim|| aus?")
        self.asked = self.last(self.erika)
        self.bernd.fetch()
        self.quote = {"mid": self.asked["mid"], "from": "erika", "text": self.erika.describe(self.asked)}

    def last(self, who):
        return who.chats[self.cid]["messages"][-1]

    def arrived(self, who=None, many=1):
        (who or self.erika).fetch()
        return (who or self.erika).chats[self.cid]["messages"][-many:]

    def sent(self, data=None, name="foto.jpg", mime="image/jpeg", kind="bild", **how):
        self.bernd.send_attachment(self.cid, photo() if data is None else data, name, mime, kind, reply_to=self.asked["mid"], **how)
        return self.last(self.bernd)

    def packet(self, **more):
        return {"t": "anhang", "mid": "ab" * 8, "at": 1000, "id": "cd" * 16, "schluessel": "A" * 43 + "=", "sha256": "0" * 64, "name": "a.jpg", "mime": "image/jpeg",
                "groesse": 5, "art": "bild", **more}

    def test_no_part_hides_another(self):
        """Account is put together from many files: the same name twice, and one of them quietly stops working."""
        seen = {}
        for part in type(self.erika).__mro__[:-1]:
            for name in vars(part):
                if not name.startswith("__"):
                    seen.setdefault(name, []).append(part.__name__)
        self.assertEqual({name: parts for name, parts in seen.items() if len(parts) > 1}, {})

    def test_shared_cases(self):
        """With text and with an attachment the same, and the message itself comes always."""
        for case in CASES:
            for packet in ({"t": "text", "text": "ja", "mid": "ab" * 8, "at": 1000}, self.packet()):
                messages = self.erika.chats[self.cid]["messages"]
                before = len(messages)
                packet["antwort"] = case["antwort"]
                self.erika._take({"kind": "message", "conversation": bytes.fromhex(self.cid), "sender": "bernd", "key": b"", "payload": json.dumps(packet).encode()})
                self.assertEqual(len(messages), before + 1, case["name"])
                self.assertEqual(messages[-1].get("antwort"), case["gezeigt"], case["name"])
                self.assertNotIn("antwort", messages[-1].get("anhang") or {})
                del messages[before:]

    def test_every_kind(self):
        self.assertNotIn("geheim", self.quote["text"])
        for name, how in (("photo", {}), ("once", {"once": True}), ("pixelated", {"secret": True, "caption": "sieh"}),
                          ("file", {"data": b"%PDF", "name": "a.pdf", "mime": "application/pdf", "kind": "datei"}),
                          ("voice", {"data": tone(), "name": "a.m4a", "mime": "audio/mp4", "kind": "sprache"}),
                          ("voice once", {"data": tone(), "name": "a.m4a", "mime": "audio/mp4", "kind": "sprache", "duration": 1.0, "once": True}),
                          ("round", {"data": tone(video=True), "name": "a.mp4", "mime": "video/mp4", "kind": "video", "round_": True})):
            with self.subTest(name):
                mine = self.sent(**how)
                got, = self.arrived()
                self.assertEqual((mine["antwort"], got["antwort"]), (self.quote, self.quote))
                self.assertEqual(got["anhang"]["art"], how.get("kind", "bild"))
        sticker = self.bernd.stickers.add_own(photo("PNG"))
        sid = sticker["id"] if isinstance(sticker, dict) else sticker
        self.bernd.send_sticker(self.cid, sid, reply_to=self.asked["mid"])
        self.assertEqual(self.arrived()[0]["antwort"], self.quote)

    def test_privately_out_of_a_group(self):
        quote = {"from": "erika", "text": "Ich bring Senf mit", "gruppe": "Grillabend"}
        self.bernd.send_attachment(self.cid, photo(), "a.jpg", "image/jpeg", "bild", quote=quote)
        self.assertEqual(self.arrived()[0]["antwort"], quote)

    def test_what_is_seen_once_stays_hidden(self):
        """Quoted is only what the list says, too."""
        self.erika.send_attachment(self.cid, photo(), "a.jpg", "image/jpeg", "bild", once=True, caption="Kennwort 1234")
        once = self.last(self.erika)
        self.bernd.fetch()
        self.bernd.send_attachment(self.cid, photo(), "b.jpg", "image/jpeg", "bild", reply_to=once["mid"])
        self.assertEqual(self.arrived()[0]["antwort"]["text"], "Foto · Nur einmal ansehen")

    def test_sent_again(self):
        """Not sent, LiChat closed: the answer is still with it, whether the bytes are up already or not."""
        for path in ("/v1/attachments", "/v1/messages"):
            with self.subTest(path):
                refuse = mock.Mock(side_effect=LiChatError("Server nicht erreichbar"))
                where = (self.bernd, "_send_up") if "attach" in path else (self.bernd, "_post")
                with mock.patch.object(*where, refuse), self.assertRaises(LiChatError):
                    self.sent(caption="hier")
                self.assertTrue(refuse.called)
                message = self.last(self.bernd)
                self.assertEqual((message["status"], message["antwort"]), ("fehler", self.quote))
                self.bernd.retry(self.cid, message["mid"])
                got, = self.arrived()
                self.assertEqual((got["text"], got["antwort"]), ("hier", self.quote))

    def test_in_pieces(self):
        """More than one request takes: up in pieces."""
        path = self.root / "Messung.bin"
        path.write_bytes(bytes(9 * MB))
        ways, real = [], self.bernd.server.raw
        with mock.patch.object(self.bernd, "attachment_limits", lambda: (64 * MB, 4 * MB)):
            with mock.patch.object(self.bernd.server, "raw", lambda *a, **k: ways.append(a[1]) or real(*a, **k)):
                self.sent(path, path.name, "application/octet-stream", "datei")
        self.assertEqual(len([w for w in ways if "/teil?ab=" in w]), 3)
        got, = self.arrived()
        self.assertEqual((got["antwort"], got["anhang"]["groesse"]), (self.quote, 9 * MB))

    def test_called_back_and_forwarded(self):
        self.sent(caption="sieh")
        got, = self.arrived()
        other = self.erika.start(["bernd"], "Zweites")
        self.erika.forward(self.cid, got["mid"], other)
        self.assertNotIn("antwort", self.erika.chats[other]["messages"][-1])
        self.erika.unsend(self.cid, self.asked["mid"])
        self.bernd.fetch()
        for who in (self.erika, self.bernd):
            answer = who.find_message(self.cid, got["mid"])["antwort"]
            self.assertEqual((answer["text"], answer["zurueckgerufen"]), ("", True))

    def test_draft_goes_with_it(self):
        self.bernd.set_draft_reply(self.cid, self.asked["mid"])
        self.sent()
        self.assertIsNone(self.bernd.draft_reply(self.cid))


del test_account

if __name__ == "__main__":
    unittest.main()
