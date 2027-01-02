"""An account against the real server with its bridge, and the made-up other server of server/tests/test_fediverse.py: https on this computer, names on
.test. What test_fedi.py says about the bridge has to be true here."""
import io
import json
import sys
import threading
import unittest
import urllib.parse
from pathlib import Path
from wsgiref.simple_server import make_server

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[1] / "server"), str(HERE.parents[1] / "server/tests")]

import test_account  # noqa: E402
import test_fediverse as bridge  # noqa: E402
from lichat.account import Account, LiChatError  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

MAX = "https://b.test/users/max"


class RealServer(unittest.TestCase):
    call, note, post, modern, until = (vars(bridge.FediverseTest)[n] for n in ("call", "note", "post", "modern", "until"))
    link = test_account.Devices.link

    def setUp(self):
        import tempfile
        self.folder = tempfile.TemporaryDirectory(prefix="lichat-test-")
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.clock, self.log, self.other = bridge.Clock(), io.StringIO(), bridge.Other(self.root)
        self.app = create_app(str(self.root / "server"), address="lichat.test", federation={}, bridge={
            "LICHAT_FEDIVERSE": "alle", "LICHAT_OEFFENTLICH": "https://chat.lichat.test", "LICHAT_FEDIVERSE_TESTNETZ": str(self.other.ca),
            "LICHAT_FEDIVERSE_TESTZIELE": ",".join(f"{h}=127.0.0.1:{self.other.http.server_port}" for h in bridge.HOSTS)})
        self.addCleanup(lambda: self.app.store.finish())
        self.httpd = make_server("127.0.0.1", 0, self.app, handler_class=test_account.Quiet, server_class=test_account.Threading)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        for stop in (self.other.http.server_close, self.other.http.shutdown, self.httpd.server_close, self.httpd.shutdown):
            self.addCleanup(stop)
        self.erika = Account.register(self.root / "geraete/erika", self.url, self.app.store.create_invite(), "erika")
        self.erika.fetch()
        self.assertTrue(self.erika.fedi_possible)
        self.assertFalse(self.erika.fedi_ready())
        self.erika.fedi_on("Erika Mustermann")
        self.actor = self.app.bridge.actor_id(self.app.bridge.person("erika")["kennung"])
        self.other.person("max")

    def comes(self, activity):
        self.assertIn(self.post(self.actor, activity), (200, 202))

    def why(self, job):
        with self.assertRaises(LiChatError) as caught:
            job()
        return caught.exception.grund

    def test_a_conversation(self):
        me = self.erika
        self.assertEqual(me.fedi["adresse"], "erika@lichat.test")
        person = me.fedi_search("@Max@b.test")
        self.assertEqual(person, {"adresse": "max@b.test", "wer": MAX, "name": "Max Mustermann"})
        cid = me.fedi_start(person)
        mid = me.fedi_send(cid, "Guten Tag & <hallo>")["mid"]
        self.until(lambda: self.other.got)
        self.until(lambda: me.fetch() is not None and me.find_message(cid, mid)["status"] == "zugestellt")
        self.comes(self.note(self.actor, "Hallo Erika"))
        self.assertEqual([n["text"] for n in me.fetch() if n.get("text")], ["Hallo Erika"])
        theirs = me.chats[cid]["messages"][-1]
        self.comes(self.note(self.actor, "Hallo liebe Erika", kind="Update", updated="2026-12-27T21:58:06+01:00"))
        me.fetch()
        self.assertEqual((me.find_message(cid, theirs["mid"])["text"], len(me.chats[cid]["messages"])), ("Hallo liebe Erika", 2))
        self.comes({"id": MAX + "#weg", "type": "Delete", "actor": MAX, "to": self.actor, "object": {"id": theirs["fedi_id"], "type": "Tombstone"}})
        me.fetch()
        self.assertTrue(me.find_message(cid, theirs["mid"])["zurueckgerufen"])

    def cli(self, *args):
        import os
        import subprocess
        made = subprocess.run([sys.executable, str(HERE.parent / "lichat-cli"), "--profil", "erika", *args], capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, XDG_DATA_HOME=str(self.root / "cli"), LICHAT_SOFORT="1"))
        return made.returncode, made.stdout + made.stderr

    def test_the_console(self):
        """Michelle 28.12.: „warten“ broke off at the first message, and showed nothing that came after it."""
        (self.root / "cli/lichat-cli").mkdir(parents=True)
        (self.root / "cli/lichat-cli/erika").symlink_to(self.root / "geraete/erika")
        max_ = "fedi:max@b.test"
        self.comes(self.note(self.actor, "Darf ich?"))
        code, said = self.cli("warten", "--bis", "20")
        self.assertEqual((code, f"[{max_}] Anfrage aus dem Fediverse von" in said, "Darf ich?" in said), (0, True, False), said)
        self.assertIn("Nimm zuerst die Anfrage an.", self.cli("senden", "max@b.test", "Ja")[1])
        self.assertEqual(self.cli("annehmen", "max@b.test"), (0, "angenommen\n"))
        self.assertEqual(self.cli("annehmen", max_)[0], 1)
        self.comes(self.note(self.actor, "Zweite", number=2))
        self.comes(self.note(self.actor, "Dritte", number=3, summary="Vorsicht"))
        self.comes(self.note(self.actor, "Zweite, neu", number=2, kind="Update", updated="2026-12-27T21:58:06+01:00"))
        self.comes({"id": MAX + "#weg", "type": "Delete", "actor": MAX, "to": self.actor, "object": MAX + "/statuses/3"})
        code, said = self.cli("abholen")
        self.assertEqual(code, 0, said)
        for part in ("max@b.test: Zweite\n", "max@b.test: Vorsicht", "max@b.test hat bearbeitet: Zweite, neu", "max@b.test hat eine Nachricht zurückgezogen"):
            self.assertIn(part, said)
        code, said = self.cli("senden", "@Max@b.test", "Hallo", "Max")
        self.assertEqual((code, said.split(" · ")[0]), (0, "an deinen Server übergeben (Fediverse, unverschlüsselt)"), said)
        self.until(lambda: self.other.got)
        self.assertIn(b"Hallo Max", self.other.got[0][3])
        self.until(lambda: self.cli("abholen") and "ich: Hallo Max  ✓✓" in self.cli("verlauf", max_)[1], 20)
        self.assertIn("Fediverse, unverschlüsselt", self.cli("verlauf", max_)[1])
        self.assertTrue(self.cli("gespraeche")[1].startswith(max_ + "  "), self.cli("gespraeche"))
        self.assertEqual(self.cli("mitglieder", max_), (0, "erika\nmax@b.test\n"))
        for command in (("code", max_), ("verlassen", max_), ("umbenennen", max_, "x"), ("hinzufuegen", max_, "hans"), ("bearbeiten", max_, "x"), ("widerrufen", max_), ("reagieren", max_, "letzte", "👍")):
            self.assertEqual(self.cli(*command), (1, "lichat-cli: Das gibt es nur in LiChat, nicht im Fediverse.\n"), command)

    def test_one_conversation_over_there(self):
        me = self.erika
        cid = me.fedi_start(me.fedi_search("max@b.test"))
        one, two = (me.fedi_send(cid, text)["mid"] for text in ("eins", "zwei"))
        self.until(lambda: me.fetch() is not None and me.find_message(cid, two)["status"] == "zugestellt")
        self.comes(self.note(self.actor, "drei"))
        me.fetch()
        theirs = me.chats[cid]["messages"][-1]
        # Whatever their clock says, and however long mine took to go out: what came in last counts.
        mine = me.find_message(cid, two)
        theirs["at"] = mine["at"] - 60
        mine["raus_um"] = theirs.get("da_um", mine["at"] + 1)
        me.fedi_send(cid, "vier")
        self.until(lambda: len(self.other.got) == 3)
        said = [json.loads(got[3])["object"].get("inReplyTo") for got in self.other.got]
        self.assertEqual(said, [None, f"{self.actor}/n/{one}", theirs["fedi_id"]])

    def test_request_and_block(self):
        me = self.erika
        self.comes(self.note(self.actor))
        me.fetch()
        self.assertEqual(me.fedi_requests, ["fedi:max@b.test"])
        chat = me.chats["fedi:max@b.test"]
        me.fedi_block(chat["adresse"], who=chat["wer"])
        self.assertEqual((me.fedi_requests, me.fedi_blocked), ([], ["max@b.test"]))
        cid = me.fedi_start(me.fedi_search("max@b.test"))            # looking is allowed, writing is not
        self.assertFalse(me.fedi_can_write(cid))
        me.profiles["fedi"]["gesperrt"] = []                          # a device that has not heard of it yet
        self.assertEqual(self.why(lambda: me.fedi_send(cid, "eins")), "selbst_gesperrt")
        self.assertEqual(me.chats[cid]["messages"][-1]["gescheitert"], "selbst_gesperrt")
        self.comes(self.note(self.actor, number=2))
        me.fetch()
        self.assertEqual((me.fedi_requests, len(me.chats[cid]["messages"])), ([], 1))
        me.fedi_block("max@b.test", False)
        self.assertEqual(me.fedi_blocked, [])

    def test_reasons(self):
        me = self.erika
        self.assertEqual(self.why(lambda: me.fedi_search("niemand@b.test")), "unbekannt")
        self.assertEqual(self.why(lambda: me.fedi_search("erika@lichat.test")), "eigener_server")
        cid = me.fedi_start(me.fedi_search("max@b.test"))
        self.other.answer = 403
        mid = me.fedi_send(cid, "eins")["mid"]
        self.until(lambda: me.fetch() is not None and me.find_message(cid, mid).get("gescheitert") == "abgelehnt")
        self.other.answer = 202
        new = me.fedi_retry(cid, mid)["mid"]
        self.until(lambda: me.fetch() is not None and me.find_message(cid, new)["status"] == "zugestellt")

    def test_second_device_and_off(self):
        me = self.erika
        cid = me.fedi_start(me.fedi_search("max@b.test"))
        me.fedi_send(cid, "vorher")
        laptop = self.link(me)
        for _ in range(3):
            laptop.fetch(), me.fetch()
        self.assertTrue(laptop.fedi_ready())
        self.comes(self.note(self.actor, "an beide"))
        said = me.fedi_send(cid, "nachher")["mid"]
        self.until(lambda: me.fetch() is not None and laptop.fetch() is not None and (laptop.find_message(cid, said) or {}).get("status") == "zugestellt")
        self.assertEqual([m["text"] for m in laptop.chats[cid]["messages"]], ["vorher", "an beide", "nachher"])
        self.assertEqual(sorted(m["text"] for m in me.chats[cid]["messages"]), ["an beide", "nachher", "vorher"])
        laptop.fedi_off()
        for _ in range(2):
            me.fetch()
        self.assertFalse(me.fedi_ready() or laptop.fedi_ready())
        path = urllib.parse.urlsplit(self.actor).path
        self.assertEqual(self.call("GET", path)[0], 404, "a pause")
        self.assertTrue(me.fedi["pause"] and laptop.fedi["pause"])
        me.fedi_on(me.fedi["name"])
        self.assertEqual(self.call("GET", path)[0], 200, "the same as before: who knew me still reaches me")
        me.fedi_send(cid, "wieder da")
        me.fedi_off()
        me.fedi_delete()
        self.assertFalse(me.fedi["an"] or me.fedi["pause"])
        self.assertEqual(self.call("GET", path)[0], 410)


def setUpModule():
    bridge.setUpModule()


if __name__ == "__main__":
    unittest.main()
