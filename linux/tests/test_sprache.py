"""Voice and round video messages (ba78f4f4): shared/sprache/faelle.json, and between real accounts on a real server in this process."""
import base64
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import nie_echt  # noqa: E402,F401  never the real camera or microphone
import test_account
from lichat import sprache
from lichat.account import LiChatError

CASES = json.loads((Path(__file__).resolve().parents[2] / "shared/sprache/faelle.json").read_text())


def tone(seconds=1, video=False):
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / ("a.mp4" if video else "a.m4a")
        picture = ["-f", "lavfi", "-i", f"testsrc=size=480x480:rate=10:duration={seconds}", "-c:v", "mpeg4"] if video else []
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"sine=duration={seconds}", *picture, "-c:a", "aac", str(out)], check=True)
        return out.read_bytes()


class Voice(test_account.Base):
    link = test_account.Devices.link

    def setUp(self):
        super().setUp()
        self.erika, self.bernd = self.person("erika"), self.person("bernd")
        self.cid = self.erika.chat_with("bernd")
        self.erika.send(self.cid, "Hallo")
        self.bernd.fetch()

    def arrives(self, packet, me=None):
        """The packet as the core hands it on."""
        me = me or self.bernd
        me._take({"kind": "message", "conversation": bytes.fromhex(self.cid), "sender": "erika", "key": b"", "payload": json.dumps(packet).encode()})
        return me.chats[self.cid]["messages"][-1]

    def test_packets(self):
        self.assertEqual(sprache.ONCE_TEXT, CASES["satz"])
        for case in CASES["pakete"]:
            self.bernd.chats[self.cid]["messages"].clear()
            message = self.arrives(case["paket"])
            self.assertEqual({"text": message["text"], "anhang": message.get("anhang")}, case["nachricht"], case["name"])

    def test_going_out(self):
        for case in CASES["senden"]:
            sent = []
            self.erika._deliver = lambda _cid, message, payload: sent.append(payload)
            self.erika._upload(self.cid, {"mid": "ab" * 8, "at": 1000, "text": "", "anhang": case["anhang"]})
            del self.erika._deliver
            self.assertEqual({k: v for k, v in sent[0].items() if k not in ("mid", "at")}, case["paket"], case["name"])

    def test_expiry(self):
        for case in CASES["verfallen"]:
            self.bernd.set_voice_expires(case["einstellung"])
            sender = "bernd" if case["von"] == "ich" else "erika"
            self.bernd.chats[self.cid]["messages"] = [{"from": sender, "text": "", "at": 900, "mid": "ab" * 8, "anhang": {"id": "ab" * 16, "art": "sprache"}}]
            for at in (case["ende_gehoert"], case.get("noch_einmal_gehoert")):
                if at is not None:
                    self.bernd.heard_out(self.cid, "ab" * 8, at)
            if case.get("behalten"):
                self.bernd.keep_voice(self.cid, "ab" * 8)
            if case.get("danach_aus"):
                self.bernd.set_voice_expires(False)
            again = self.reopen(self.bernd)            # and it lasts over a restart
            again.voices_over(case["jetzt"])
            self.assertEqual(not again.chats[self.cid]["messages"], case["weg"], case["name"])
            self.bernd.voices_over(case["jetzt"])

    def test_expired_is_gone_for_good_but_not_while_it_plays(self):
        self.assertFalse(self.bernd.voice_expires, "off at first")
        self.bernd.set_voice_expires(True)
        self.erika.send_attachment(self.cid, tone(), "Sprachnachricht.m4a", "audio/mp4", "sprache", duration=1.0)
        self.bernd.fetch()
        message = self.bernd.chats[self.cid]["messages"][-1]
        self.bernd.open_attachment(message["anhang"])
        kept = self.bernd.folder / "anhaenge" / message["anhang"]["id"]
        self.assertTrue(kept.exists())
        self.bernd.heard_out(self.cid, message["mid"], 1000)
        self.assertEqual(self.bernd.voices_over(1200, playing=message["mid"]), set())
        self.assertEqual(self.bernd.voices_over(1200), {self.cid})
        self.assertFalse(kept.exists())
        self.assertEqual(self.bernd.deleted_words(self.cid), (0, ""))
        self.assertTrue(any(m.get("anhang") for m in self.erika.chats[self.cid]["messages"]), "only here")

    def test_heard_once(self):
        laptop = self.link(self.bernd)
        for _ in range(3):
            laptop.fetch(), self.bernd.fetch(), self.erika.fetch()
        data = tone()
        self.erika.send_attachment(self.cid, data, "Sprachnachricht.m4a", "audio/mp4", "sprache", duration=1.0, wave=[3, 9], once=True, caption="weg")
        said = self.erika.chats[self.cid]["messages"][-1]
        self.assertEqual(self.erika.describe(self.erika.find_message(self.cid, said["mid"])), "Sprachnachricht · Einmal anhören")
        self.assertEqual([n["text"] for n in self.bernd.fetch() if n.get("text")], ["Sprachnachricht · Einmal anhören"])
        laptop.fetch()
        mid = said["mid"]
        mine = self.bernd.find_message(self.cid, mid)
        self.assertEqual((self.bernd.once_state(mine), mine["anhang"]["welle"], self.bernd.can_forward(mine)), ("neu", [3, 9], False))
        self.assertEqual(self.bernd.media(self.cid)["sprache"], [])
        self.assertEqual(self.bernd.fetch_once(self.cid, mid)[4:8], b"ftyp")
        self.assertEqual(self.bernd.once_state(mine), "neu", "loading is not hearing")
        self.assertTrue(self.bernd.mark_opened(self.cid, mid))
        self.assertFalse(self.bernd.mark_opened(self.cid, mid), "only once")
        self.bernd.once_opened(self.cid, mid)
        with self.assertRaises(LiChatError):
            self.bernd.fetch_once(self.cid, mid)
        laptop.fetch(), self.erika.fetch()
        self.assertEqual(laptop.once_state(laptop.find_message(self.cid, mid)), "geoeffnet")
        self.assertIn("bernd", self.erika.find_message(self.cid, mid)["geoeffnet_von"])
        self.assertFalse(list((self.erika.folder / "anhaenge").glob("*")), "nothing of it is kept by the sender either")

    def test_round_video(self):
        self.erika.send_attachment(self.cid, tone(video=True), "Videonachricht.mp4", "video/mp4", "video", duration=1.0, round_=True)
        self.bernd.fetch()
        self.assertTrue(self.bernd.chats[self.cid]["messages"][-1]["anhang"]["rund"])
        # forwarded it stays round, with its still
        carla = self.person("carla")
        there = self.bernd.chat_with("carla")
        self.erika.send_attachment(self.cid, tone(video=True), "Videonachricht.mp4", "video/mp4", "video", duration=1.0, preview=b"\xff\xd8Bild", round_=True)
        self.bernd.fetch()
        self.bernd.forward(self.cid, self.bernd.chats[self.cid]["messages"][-1]["mid"], there)
        carla.fetch()
        info = carla.chats[there]["messages"][-1]["anhang"]
        self.assertEqual((info["art"], info.get("rund"), info["vorschau"]), ("video", True, base64.b64encode(b"\xff\xd8Bild").decode()))

    def test_sent_again_it_is_still_only_once(self):
        """Up it went, but it was not delivered: what goes out again by itself is the same packet, not an ordinary voice message."""
        real = self.erika._post
        for kind, more in (("sprache", {"once": True, "wave": [3, 9]}), ("sprache", {}), ("video", {"round_": True})):
            with self.subTest(kind, **more):
                self.erika._post = lambda *a, **k: (_ for _ in ()).throw(LiChatError("Keine Verbindung"))
                with self.assertRaises(LiChatError):
                    self.erika.send_attachment(self.cid, tone(), "a.m4a", "audio/mp4", kind, duration=1.0, **more)
                mine = self.erika.chats[self.cid]["messages"][-1]
                self.assertEqual((mine["status"], len(mine["anhang"]["id"])), ("fehler", 32), "it is up")
                self.erika._post = real
                self.assertEqual(self.erika.resend_failed(), 1)
                self.bernd.fetch()
                came = self.bernd.find_message(self.cid, mine["mid"])
                self.assertEqual((came["anhang"].get("einmal", False), came["anhang"].get("rund", False)), ("once" in more, "round_" in more))
                if "once" in more:
                    self.assertEqual((self.bernd.once_state(came), came["anhang"]["welle"]), ("neu", [3, 9]))


if __name__ == "__main__":
    unittest.main()
