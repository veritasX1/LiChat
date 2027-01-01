"""„Zuletzt gelöscht“ empties itself after 30 days, without anybody asking for it – with the files that hung on it.

    cd linux && python3 -m unittest discover -s tests
"""

import time
from unittest import mock

import test_account
from test_account import Base
from lichat.account import Account
from lichat.notizen import NOTES

DAY = 86400


class ThirtyDays(Base):
    def setUp(self):
        super().setUp()
        self.erika, self.bernd = self.person("erika"), self.person("bernd")
        self.cid = self.erika.start(["bernd"])
        self.bernd.fetch()
        for text in ("alt", "neu", "bleibt"):
            self.erika.send(self.cid, text)
        photo = test_account.test_image(self.root / "g.jpg").read_bytes()
        self.erika.send_attachment(self.cid, photo, "g.jpg", "image/jpeg", "bild")
        self.photo = self.erika.chats[self.cid]["messages"][-1]

    def message(self, text):
        return next(m for m in self.erika.chats[self.cid]["messages"] if m.get("text") == text)

    def deleted(self, message, days):
        self.erika.delete_message(self.cid, message["mid"])
        self.erika.find_message(self.cid, message["mid"])["geloescht"] -= int(days * DAY)
        with self.erika.lock:          # the thread of the notes keeps things as well
            self.erika.save()

    def reopened(self):
        self.erika = Account(self.erika.folder)
        self.erika.fetch()
        return [m.get("text") for m in self.erika.chats[self.cid]["messages"] if not m.get("system")]

    def file(self, account=None):
        return ((account or self.erika).folder / "anhaenge" / self.photo["anhang"]["id"]).exists()

    def test_after_a_start(self):
        self.deleted(self.message("alt"), 31)
        self.deleted(self.message("neu"), 29)
        self.deleted(self.photo, 31)
        self.assertTrue(self.file())
        self.assertEqual(self.reopened(), ["neu", "bleibt"])
        self.assertEqual(Account(self.erika.folder).deleted_words(self.cid)[1], "Gelöscht: Du: neu")
        self.assertFalse(self.file(), "auch die Datei")

    def test_the_day_itself(self):
        """29 and 30 days: still there. 31 and 40: gone."""
        mids = {}
        for days in (29, 30, 31, 40):
            self.erika.send(self.cid, f"{days} Tage")
            mids[days] = self.erika.chats[self.cid]["messages"][-1]
        for days, message in mids.items():
            self.deleted(message, days - 0.01 if days == 30 else days)
        self.assertEqual(self.reopened()[-2:], ["29 Tage", "30 Tage"])

    def test_while_it_runs(self):
        """Never closed: once a day is enough, and nothing is written when nothing goes."""
        self.erika.fetch()
        self.erika._purged -= 60          # the clock of the server may just have been set right by a moment, backwards
        self.deleted(self.message("alt"), 31)
        self.erika.fetch()
        self.message("alt")
        with mock.patch.object(self.erika, "save", side_effect=AssertionError("nichts zu schreiben")):
            self.erika.purge_due(self.erika._purged + 3600)
            self.erika.purge_due(self.erika._purged - 0.3)          # the clock of the server says it a little differently each time
            self.erika.purge(now=time.time() - 10 * DAY)
        self.erika.purge_due(self.erika._purged + DAY)
        self.assertEqual([m["text"] for m in self.erika.chats[self.cid]["messages"][-3:-1]], ["neu", "bleibt"])

    def test_a_whole_conversation(self):
        self.erika.delete_chat(self.cid)
        self.erika.set_draft(self.cid, "Angefangen")
        self.erika.chats[self.cid]["geloescht"] -= 31 * DAY
        with self.erika.lock:          # the thread of the notes keeps things as well
            self.erika.save()
        self.assertEqual(self.reopened(), [])
        self.assertEqual((self.erika.draft(self.cid), self.file()), ("", False))
        with mock.patch.object(self.erika, "save", side_effect=AssertionError("schon leer")):
            self.erika.purge(now=time.time())
        self.bernd.send(self.cid, "Noch da?")
        self.erika.fetch()
        self.assertEqual((self.erika.filtered("alle"), self.erika.unread(self.cid)), ([self.cid], 1))

    def test_the_clock_here_is_wrong(self):
        self.deleted(self.message("alt"), 1)
        self.erika.fetch()
        self.erika._purged = None
        with mock.patch("time.time", return_value=time.time() + 400 * DAY):
            self.erika.purge_due()
        self.message("alt")

    def test_a_file_somebody_still_has(self):
        """The same file in another message: it stays."""
        with self.erika.lock:
            self.erika.chats[self.cid]["messages"].append({**self.photo, "mid": "f" * 16})
        self.deleted(self.photo, 31)
        self.reopened()
        self.assertTrue(self.file())

    def test_asked_for(self):
        self.deleted(self.photo, 0)
        self.erika.purge(self.cid, self.photo["mid"])
        self.assertFalse(self.file())

    def test_where_i_had_read_up_to(self):
        """The last one I had read goes: what came before it does not count as unread again."""
        for text in ("eins", "zwei"):
            self.bernd.send(self.cid, text)
        self.erika.fetch()
        self.erika.mark_read(self.cid)
        self.assertEqual(self.erika.unread(self.cid), 0)
        self.deleted(self.message("zwei"), 31)
        self.reopened()
        self.assertEqual(self.erika.unread(self.cid), 0)

    def test_notes(self):
        self.erika.notes_open()
        self.erika.send(NOTES, "Milch")
        self.erika.delete_message(NOTES, self.erika.chats[NOTES]["messages"][-1]["mid"])
        with self.erika.lock:          # what was written goes out beside it, and is saved there
            self.erika.chats[NOTES]["messages"][-1]["geloescht"] -= 31 * DAY
            self.erika.save()
        self.reopened()
        self.assertEqual((self.erika.chats[NOTES]["messages"], len(self.erika.chats[NOTES]["weg"])), ([], 1))

    link = test_account.Devices.link

    def test_a_note_on_two_devices(self):
        """Each does it by itself, and none brings it back to the other."""
        two = self.link(self.erika)
        for account in (two, self.erika, two, self.erika):
            account.fetch()
        self.erika.notes_open()
        self.erika.send(NOTES, "Milch")
        mid = self.erika.chats[NOTES]["messages"][-1]["mid"]
        two.fetch()
        self.erika.delete_message(NOTES, mid)
        self.erika.send_notes(quiet=True)
        two.fetch()
        self.assertTrue(two.find_message(NOTES, mid)["geloescht"])
        for account in (self.erika, two):
            account.find_message(NOTES, mid)["geloescht"] -= 31 * DAY
            with account.lock:          # the thread of the notes keeps things as well
                account.save()
        self.erika = Account(self.erika.folder)
        for account in (self.erika, two, self.erika):
            account.resend_failed()
            account.fetch()
        self.assertEqual(self.erika.chats[NOTES]["messages"], [])
        two = Account(two.folder)
        for account in (two, self.erika, two, self.erika):
            account.resend_failed()
            account.fetch()
        self.assertEqual([a.chats[NOTES]["messages"] for a in (self.erika, two)], [[], []])


if __name__ == "__main__":
    import unittest
    unittest.main()
