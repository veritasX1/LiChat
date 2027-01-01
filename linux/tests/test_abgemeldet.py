"""81ffc9ff: the server does not know this device any more (a backup was restored elsewhere). It says so in plain words, and nothing is lost."""
import unittest

import test_account as G
from lichat import fehlertext


class SignedOut(G.Base):
    def test_says_it_and_keeps_everything(self):
        max_, erika = self.person("max"), self.person("erika")
        cid = max_.start(["erika"])
        max_.send(cid, "Hallo")
        erika.fetch()
        files = {p.relative_to(max_.folder) for p in max_.folder.rglob("*")}
        self.app.store.remove_device(max_.device_id)
        for job in (max_.fetch, lambda: max_.send(cid, "Noch da?")):
            with self.assertRaises(G.LiChatError) as caught:
                job()
            self.assertEqual(caught.exception.status, 401, "wer den Status auswertet, bekommt ihn weiter")
            self.assertEqual(fehlertext.known(caught.exception), fehlertext.SIGNED_OUT)
        self.assertNotRegex(fehlertext.SIGNED_OUT, r"\d")
        self.assertEqual([m["text"] for m in max_.chats[cid]["messages"] if m.get("text")], ["Hallo", "Noch da?"])
        self.assertLessEqual(files, {p.relative_to(max_.folder) for p in max_.folder.rglob("*")}, "keine Datei fehlt")
        self.assertEqual(G.Account(max_.folder).chats[cid]["messages"][0]["text"], "Hallo")


if __name__ == "__main__":
    unittest.main()
