"""The account for good (0dfe02d9): invented people, a server in this process, folders of their own. python3 -m unittest test_konto"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_account import Base, test_image

from lichat import konto
from lichat.account import Account, LiChatError


class Ring:
    def __init__(self, broken=False):
        self.gone, self.broken = [], broken

    def delete_all(self, folder):
        if self.broken:
            raise PermissionError("gesperrt")
        self.gone.append(folder)


class Gone(Base):
    def test_for_good(self):
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        alone, group = erika.start(["bernd"]), erika.start(["bernd", "erna"], "Grillabend")
        bernd.fetch(), erna.fetch()
        erika.send(alone, "Bleibt bei dir"), bernd.fetch()
        konto.delete_for_good(erika)
        for other in (bernd, erna):
            for _ in range(3):
                other.fetch()
        self.assertIn("Bleibt bei dir", [m["text"] for m in bernd.chats[alone]["messages"]])
        self.assertNotIn("erika", bernd.members(group))
        self.assertTrue(set((bernd.roles(group) or {"verwalter": ["bernd"]})["verwalter"]) <= {"bernd", "erna"}, "die Gruppe behält einen Verwalter")
        bernd.send(group, "Es geht weiter"), erna.fetch()
        self.assertEqual(erna.chats[group]["messages"][-1]["text"], "Es geht weiter")
        self.assertEqual(self.app.store.devices("erika"), [])
        with self.assertRaises(LiChatError) as caught:
            self.reopen(erika).fetch()
        self.assertEqual(caught.exception.status, 401)
        with self.assertRaises(LiChatError):
            Account.register(self.root / "geraete" / "neu", self.url, self.app.store.create_invite("x"), "erika")

    def calls(self, account, answer):
        """[answer](path, body, real) in place of the server's word on deleting."""
        real = account.server.call
        return mock.patch.object(account.server, "call", side_effect=lambda method, path, body=None, **more:
                                 answer(body, lambda: real(method, path, body, **more)) if path == konto.WAY else real(method, path, body, **more))

    def test_older_server_and_no_way(self):
        """Before anything has happened."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        for status, says in ((404, "Dein Server kann das noch nicht"), (0, "Keine Verbindung")):
            def no(_body, _real, status=status):
                raise LiChatError("Keine Verbindung zum Server. LiChat versucht es gleich wieder." if not status else "nichts", status=status)
            with self.calls(erika, no), self.assertRaisesRegex(LiChatError, says) as caught:
                konto.delete_for_good(erika)
            self.assertIn(str(caught.exception), (konto.TOO_OLD, konto.STILL_THERE))          # nothing goes on by itself
            self.assertFalse(erika.chats[cid].get("removed"))
            self.assertNotIn("konto_loeschen", erika.profiles)

    def test_one_that_cannot_be_left_keeps_nobody(self):
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        broken, fine = erika.start(["bernd"]), erika.start(["erna"])
        real = erika.leave
        with mock.patch.object(erika, "leave", side_effect=lambda cid: (_ for _ in ()).throw(ValueError("kaputt")) if cid == broken else real(cid)):
            konto.delete_for_good(erika)
        self.assertEqual((erika.chats[fine]["removed"], self.app.store.devices("erika")), ("erika", []))

    def test_network_gone_on_the_way(self):
        """Ends there, the account is still there – and the next time goes on."""
        erika, _bernd, _erna = self.person("erika"), self.person("bernd"), self.person("erna")
        one, two = erika.start(["bernd"]), erika.start(["erna"])
        real, asked, away = erika.leave, [], [True]

        def answer(_body, there):
            asked.append(1)
            if len(asked) > 1 and away[0]:
                raise LiChatError("Keine Verbindung zum Server", status=0)
            return there()

        def leave(cid):
            if cid == two and away[0]:
                raise LiChatError("Keine Verbindung zum Server", status=0)
            return real(cid)
        with self.calls(erika, answer), mock.patch.object(erika, "leave", side_effect=leave):
            with self.assertRaisesRegex(LiChatError, konto.PARTLY):
                konto.delete_for_good(erika)
            self.assertEqual(len(self.app.store.devices("erika")), 1)
            self.assertEqual((erika.chats[one].get("removed"), erika.chats[two].get("removed")), ("erika", None))
            away[0] = False
            konto.delete_for_good(erika)
        self.assertEqual(self.app.store.devices("erika"), [])

    def test_only_the_answer_got_lost(self):
        for again_at_once in (True, False):
            with self.subTest(again_at_once):
                name = "erika" if again_at_once else "frieda"
                erika, silent = self.person(name), []

                def answer(body, there):
                    if body.get("name"):
                        there()
                        silent.append(1)
                        raise LiChatError("Keine Verbindung zum Server", status=0)
                    if silent and not again_at_once and len(silent) == 1:
                        silent.append(2)
                        raise LiChatError("Keine Verbindung zum Server", status=0)
                    return there()
                with self.calls(erika, answer):
                    if not again_at_once:
                        with self.assertRaisesRegex(LiChatError, konto.UNCLEAR):
                            konto.delete_for_good(erika)
                    konto.delete_for_good(erika)
                self.assertEqual(self.app.store.devices(name), [])

    def test_only_the_question_got_lost(self):
        """The server never heard the last one, and says so."""
        erika = self.person("erika")

        def answer(body, there):
            if body.get("name"):
                raise LiChatError("Keine Verbindung zum Server", status=0)
            return there()
        with self.calls(erika, answer), self.assertRaisesRegex(LiChatError, konto.STILL_THERE):
            konto.delete_for_good(erika)
        konto.delete_for_good(erika)
        self.assertEqual(self.app.store.devices("erika"), [])

    def test_signed_out_elsewhere_is_no_deleted_account(self):
        erika = self.person("erika")

        def no(_body, _real):
            raise LiChatError("Nicht angemeldet", status=401)
        with self.calls(erika, no), self.assertRaises(LiChatError):
            konto.delete_for_good(erika)


class Wiped(Base):
    def used(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        photo = test_image(self.root / "bild.jpg", size=(300, 200)).read_bytes()
        bernd.fetch(), bernd.send_attachment(cid, photo, "a.jpg", "image/jpeg", "bild")
        erika.fetch()
        erika.open_attachment(erika.chats[cid]["messages"][-1]["anhang"])
        erika.send_attachment(cid, photo, "a.jpg", "image/jpeg", "bild")
        erika.set_draft_photos(cid, [{"data": photo, "name": "a.jpg", "mime": "image/jpeg", "once": False, "secret": False, "marked": False, "as_file": False}])
        for name in ("einstellungen.json", "wartender-link.txt", "chats.bin.neu", "state.bin.tmp"):
            (erika.folder / name).write_text("{}")
        for name in ("mastodon/abc", "beiseite 2026-12-01 10.00.00"):
            (erika.folder / name).mkdir(parents=True)
            (erika.folder / name / "konto.json").write_text("{}")
        return erika.folder

    def test_nothing_of_it_stays(self):
        """Also with the list of names: whatever LiChat writes there has to be on it."""
        folder, ring, beside = self.used(), Ring(), self.root / "daneben"
        (beside / "update").mkdir(parents=True)
        start = self.root / "start.desktop"
        start.write_text("x")
        self.assertGreater(len(list(folder.iterdir())), 10)
        self.assertEqual(konto.wipe(folder, ring, also=(beside, start, self.root / "gibt-es-nicht")), [])
        self.assertEqual((folder.exists(), beside.exists(), start.exists(), ring.gone), (False, False, False, [folder]))

    def test_what_is_not_lichats_stays(self):
        folder, outside = self.used(), self.root / "Fotos"
        outside.mkdir()
        (outside / "urlaub.jpg").write_text("meins")
        (folder / "Steuer.pdf").write_text("meins")
        (folder / "anhaenge" / "verweis").symlink_to(outside)
        (folder / "status").mkdir(exist_ok=True)
        os.symlink(outside, folder / "sticker2")
        self.assertEqual(konto.wipe(folder), [])
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["Steuer.pdf", "sticker2"])
        self.assertEqual((outside / "urlaub.jpg").read_text(), "meins", "einem Verweis wird nicht gefolgt")

    def test_a_backup_stays(self):
        for whole in (True, False):
            with tempfile.TemporaryDirectory() as place:
                folder = Path(place) / "konto"
                (folder / "anhaenge").mkdir(parents=True)
                (folder / "account.json").write_text("{}")
                backup = folder / "LiChat 2026-12-29 10.00.00.lichatsicherung"
                backup.write_text("Sicherung")
                konto.wipe(folder, whole=whole)
                self.assertEqual([p.name for p in folder.iterdir()], [backup.name])

    def test_switched_off_in_the_middle(self):
        """The next start goes on – but never where there is an account again."""
        folder = self.used()
        with mock.patch.object(konto.shutil, "rmtree", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            konto.wipe(folder)
        self.assertFalse((folder / "account.json").exists())
        ring = Ring()
        konto.finish(folder, ring)
        self.assertEqual((folder.exists(), ring.gone), (False, [folder]))
        new = self.person("erika2").folder
        (new / konto.BEGUN).touch()
        konto.finish(new, ring)
        self.assertEqual((ring.gone, (new / konto.BEGUN).exists()), ([folder], False))
        self.reopen(mock.Mock(folder=new)).fetch()

    def test_what_did_not_go_is_said(self):
        folder = self.used()
        with mock.patch.object(konto.shutil, "rmtree", side_effect=OSError("nein")):
            left = konto.wipe(folder, Ring(broken=True))
        self.assertIn("der Schlüssel im Schlüsselbund", left)
        self.assertIn(str(folder / "anhaenge"), left)
        self.assertFalse((folder / "account.json").exists(), "kein Account mehr, das sich nicht öffnet")


if __name__ == "__main__":
    unittest.main()
