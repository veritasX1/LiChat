"""lichat-cli / account.py against a real LiChat server in this process (isolated folders, port chosen by the system).

    cd linux && python3 -m unittest discover -s tests
"""

import base64
import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from unittest import mock
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "linux"))
sys.path.insert(0, str(ROOT / "server"))

from lichat import account as account_module  # noqa: E402
from lichat import umfrage  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
from lichat.account import MLS, Account, LiChatError, b64, lichat_core  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


class Threading(ThreadingMixIn, WSGIServer):
    daemon_threads = True   # a waiting fetch must not hold up the others


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lichat-test-")
        self.root = Path(self.tmp.name)
        self.app = create_app(str(self.root / "server"), public="https://chat.example.org")
        self.httpd = make_server("127.0.0.1", 0, self.app, handler_class=Quiet, server_class=Threading)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.app.store.finish()          # its thread for the log may still be at work in the folder
        self.tmp.cleanup()

    def person(self, name):
        account = Account.register(self.root / "geraete" / name, self.url, self.app.store.create_invite(name), name)
        account.set_file_names(True)          # as chosen; without: test_hinweise.py
        return account

    def reopen(self, account):
        """As after a restart: everything from disk."""
        return Account(account.folder)


class TwoPeople(Base):
    def test_hello_and_back_after_restart(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        self.assertEqual(bernd.fetch(), [{"chat": cid, "joined": True}])
        self.assertEqual(bernd.chats[cid]["roster"], {"erika": [erika.device_id], "bernd": [bernd.device_id]})
        erika.send(cid, "Hallo Bernd!")
        news = bernd.fetch()
        self.assertEqual([(n["from"], n["text"]) for n in news if "text" in n], [("erika", "Hallo Bernd!")])
        self.assertEqual(bernd.fetch(), [], "quittiert – nichts doppelt")

        # Both restart; the conversation goes on, the codes agree.
        erika, bernd = self.reopen(erika), self.reopen(bernd)
        bernd.send(cid, "Hallo Erika")
        self.assertEqual([(n["from"], n["text"]) for n in erika.fetch() if "text" in n], [("bernd", "Hallo Erika")])
        self.assertEqual(erika.safety_code(cid), bernd.safety_code(cid))
        self.assertEqual(len(erika.safety_code(cid).split()), 8)
        self.assertEqual(erika.members(cid), ["erika", "bernd"])
        self.assertEqual([m["text"] for m in erika.chats[cid]["messages"]], ["Hallo Bernd!", "Hallo Erika"])

    def test_nothing_readable_on_disk_or_server(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        erika.send(cid, "Geheimrezept Kartoffelsalat")
        server_files = b"".join(p.read_bytes() for p in (self.root / "server").rglob("*") if p.is_file())
        self.assertNotIn(b"Geheimrezept", server_files)
        self.assertNotIn(b"Kartoffelsalat", server_files)
        bernd.fetch()
        for account in (erika, bernd):
            for name in ("state.bin", "chats.bin", "key", "account.json"):
                path = account.folder / name
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600, name)
                self.assertNotIn(b"Geheimrezept", path.read_bytes(), name)
                self.assertNotIn(b"bernd", path.read_bytes() if name in ("state.bin", "chats.bin") else b"", name)
            self.assertEqual(stat.S_IMODE(account.folder.stat().st_mode), 0o700)

    def test_waiting_fetch_brings_the_message_at_once(self):
        """The app's standing connection (Olaf 09.10.): bernd waits, erika writes – bernd has it within a second."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.fetch(), bernd.fetch()          # both are running: what a first fetch sends by itself has arrived
        got = {}

        def listen():
            started = time.monotonic()
            got["news"], got["seconds"] = bernd.fetch(wait=30), time.monotonic() - started

        listener = threading.Thread(target=listen)
        listener.start()
        time.sleep(0.5)
        erika.send(cid, "Bist du da?")
        listener.join(10)
        self.assertEqual([n["text"] for n in got["news"]], ["Bist du da?"])
        self.assertLess(got["seconds"], 2.5)

    def test_token_never_in_plain(self):
        """Michelle f09a8086: the device token is sealed like the chats; an old account.json with the token in plain is
        taken over without a new sign-in."""
        erika = self.person("erika")
        self.assertNotIn("token", json.loads((erika.folder / "account.json").read_text()))
        token = erika.server.token
        self.assertNotIn(token.encode(), b"".join(p.read_bytes() for p in erika.folder.iterdir() if p.is_file()))
        # as before 09.10.: token in account.json, no token.bin
        info = json.loads((erika.folder / "account.json").read_text())
        info["token"] = token
        (erika.folder / "account.json").write_text(json.dumps(info))
        (erika.folder / "token.bin").unlink()
        backup = (erika.folder / "account.json").read_text()
        again = Account(erika.folder)
        self.assertNotIn("token", json.loads((erika.folder / "account.json").read_text()))
        # Michelle: the old token (still in backups of account.json) is renewed – it fetches nothing any more
        self.assertNotEqual(again.server.token, token)
        again.fetch()                                   # still signed in, with the new token: used once, only that one counts (24d7e653)
        from lichat.account import Server as Client
        with self.assertRaises(LiChatError) as caught:
            Client(self.url, token).call("GET", "/v1/messages")
        self.assertIn("(401)", str(caught.exception))
        self.assertEqual(Account(erika.folder).server.token, again.server.token, "beim nächsten Start der neue")
        self.assertIn('"token"', backup)

    def test_somebody_cannot_be_added(self):
        """A wrong key and no key are two things, both with the name people see; and a sign-in that is gone."""
        erika, bernd = self.person("erika"), self.person("bernd")
        erika.profiles.setdefault("names", {})["bernd"] = {"vorname": "Bernd", "nachname": "Beispiel"}
        other = bernd.device.key_packages(1)[0]
        device = next(iter(erika.directory("bernd")))
        own = next(iter(erika.directory("erika")))
        for packages, text in (([(device, b"Unsinn")], "Bernd Beispiel wurde nicht hinzugefügt. Der Schlüssel"), ([("fremd", bytes(other))], "Bernd Beispiel wurde nicht hinzugefügt. Der Schlüssel"),
                               ([], "Bernd Beispiel lässt sich gerade nicht hinzufügen. Bitte Bernd Beispiel, LiChat einmal zu öffnen")):
            with mock.patch.object(erika, "_packages_of", return_value=packages), self.assertRaisesRegex(LiChatError, "^" + text):
                erika.start(["bernd"])
            self.assertEqual(erika.chats, {})
        with mock.patch.object(erika, "_packages_of", return_value=[(own, b"Unsinn")]), self.assertRaisesRegex(LiChatError, "^Dein Gerät wurde nicht hinzugefügt"):
            erika._claim(["erika"])
        (erika.folder / "token.bin").unlink()
        with self.assertRaisesRegex(LiChatError, "Melde ihn auf einem anderen Gerät unter „Geräte“ ab"):
            Account(erika.folder)

    def test_wrong_key_does_not_open(self):
        erika = self.person("erika")
        (erika.folder / "key").write_bytes(os.urandom(32))
        with self.assertRaises(Exception):
            Account(erika.folder)


class Groups(Base):
    def test_mentions(self):
        """Card d54175ed: „@name“ means members only, „@alle“ everyone; the receiver works it out from the text, a mention of me
        is flagged (a notification even when muted); in a chat of two there is nothing to flag."""
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        cid = erika.start(["bernd", "erna"], title="Grillabend")
        bernd.fetch(); erna.fetch()
        self.assertEqual(erika.mentioned(cid, "Hi @Bernd, @fremder und @erna."), ["bernd", "erna"])
        self.assertCountEqual(erika.mentioned(cid, "@alle bitte melden"), ["erika", "bernd", "erna"])
        self.assertEqual(erika.mentioned(cid, "mail@bernd.de"), [])
        self.assertEqual(erika.mention_candidates(cid, "e"), ["erna"])
        erika.send(cid, "@bernd bringst du Kohle?")
        self.assertTrue([n for n in bernd.fetch() if n.get("text")][0].get("mention"))
        self.assertFalse([n for n in erna.fetch() if n.get("text")][0].get("mention"))
        erika.send(cid, "@alle um 18 Uhr!")
        self.assertTrue([n for n in erna.fetch() if n.get("text")][0].get("mention"))
        two = erika.start(["bernd"])
        bernd.fetch()
        erika.send(two, "@bernd hallo")
        self.assertNotIn("mention", [n for n in bernd.fetch() if n.get("text")][0])

    def test_edit_and_unsend(self):
        """Card 4ceca163, like iOS: edit for 15 minutes and five times („Bearbeitet“ with the earlier versions), call back for
        two minutes (a grey line, quotes of it emptied) – end-to-end, only by the one who wrote it, windows on the sender's clock."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send(cid, "Treffen um 18 Uhr")
        mid = erika.chats[cid]["messages"][-1]["mid"]
        bernd.fetch()
        erika.edit(cid, mid, "Treffen um 19 Uhr")
        self.assertEqual([n["edited"] for n in bernd.fetch() if "edited" in n], [mid])
        theirs = bernd.chats[cid]["messages"][-1]
        self.assertEqual(theirs["text"], "Treffen um 19 Uhr")
        self.assertEqual([v["text"] for v in theirs["bearbeitet"]], ["Treffen um 18 Uhr"])
        for i in range(4):
            erika.edit(cid, mid, f"Treffen um {20 + i} Uhr")
        with self.assertRaises(LiChatError):
            erika.edit(cid, mid, "noch einmal")              # sechstes Mal: nein
        bernd.fetch()
        self.assertEqual(bernd.chats[cid]["messages"][-1]["text"], "Treffen um 23 Uhr")
        # Bernd cannot edit Erika's message on Erika's devices (a forged edit is ignored)
        bernd._group_message(cid, {"t": "bearbeiten", "mid": mid, "text": "gefälscht", "at": int(time.time())})
        erika.fetch()
        self.assertEqual(erika.chats[cid]["messages"][-1]["text"], "Treffen um 23 Uhr")
        # Too late: a message older than 15 minutes (on the sender's clock) is not changed
        erika.send(cid, "alt")
        old = erika.chats[cid]["messages"][-1]
        old["at"] -= 17 * 60
        bernd.fetch()
        bernd.chats[cid]["messages"][-1]["at"] -= 17 * 60
        self.assertFalse(erika.can_edit(old))
        erika._group_message(cid, {"t": "bearbeiten", "mid": old["mid"], "text": "neu", "at": int(time.time())})
        bernd.fetch()
        self.assertEqual(bernd.chats[cid]["messages"][-1]["text"], "alt")
        # Call back within two minutes – the reply quoting it loses its quote too
        erika.send(cid, "Ups, falscher Chat")
        oops = erika.chats[cid]["messages"][-1]["mid"]
        bernd.fetch()
        bernd.send(cid, "Hä?", reply_to=oops)
        erika.fetch()
        erika.unsend(cid, oops)
        self.assertEqual([n["unsent"] for n in bernd.fetch() if "unsent" in n], [oops])
        gone = next(m for m in bernd.chats[cid]["messages"] if m.get("mid") == oops)
        self.assertTrue(gone["zurueckgerufen"])
        self.assertEqual(gone["text"], "")
        self.assertEqual(Account.describe(gone), "Nachricht zurückgezogen")
        self.assertTrue(bernd.chats[cid]["messages"][-1]["antwort"]["zurueckgerufen"])
        self.assertNotIn("falscher Chat", json.dumps(bernd.chats, ensure_ascii=False))
        self.assertNotIn("falscher Chat", json.dumps(erika.chats, ensure_ascii=False))

    def test_only_an_emoji_is_a_reaction(self):
        """Michelle 09.10.: „ab“, „x😀“, „Gelesen von allen“ must not appear under a bubble – refused when sending,
        dropped when receiving (a modified client could still send them)."""
        from lichat.account import single_emoji
        for good in ("❤️", "👍", "👍🏽", "👩‍👩‍👧‍👦", "🇫🇷", "1️⃣", "‼️", "❓", "🦄", "✅", "™️"):
            self.assertTrue(single_emoji(good), good)
        for bad in ("", "ab", "x😀", "😀x", "😀😀", "Gelesen von allen", "OK", "1", "🇫", " ", "❤️ ", "a\u200d😀"):
            self.assertFalse(single_emoji(bad), repr(bad))
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send(cid, "Hallo")
        bernd.fetch()
        mid = bernd.chats[cid]["messages"][-1]["mid"]
        with self.assertRaises(LiChatError):
            bernd.react(cid, mid, "Gelesen")
        bernd._group_message(cid, {"t": "reaktion", "mid": mid, "emoji": "Gelesen von allen"})
        erika.fetch()
        self.assertNotIn("reaktionen", erika.chats[cid]["messages"][-1])

    def test_any_emoji_as_reaction(self):
        """Olaf „+“: any emoji, also long ZWJ sequences, travels whole."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send(cid, "Neuer Hund!")
        bernd.fetch()
        mid = bernd.chats[cid]["messages"][-1]["mid"]
        bernd.react(cid, mid, "👩‍👩‍👧‍👦")
        erika.fetch()
        self.assertEqual(erika.chats[cid]["messages"][-1]["reaktionen"], {"bernd": "👩‍👩‍👧‍👦"})

    def test_upload_bubble_progress_retry_cancel(self):
        """cf647f61: the bubble is there before the upload; a failed upload stays „Nicht gesendet“ and goes up again on a
        retry (once at the other end); the progress reaches 100 %; a cancelled upload takes bubble and outbox bytes along."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        data = os.urandom(300_000)
        outbox = lambda: [p for p in (erika.folder / "anhaenge").iterdir() if p.name.startswith(account_module.OUTBOX)]
        token = erika.server.token
        erika.server.token = "falsch"
        with self.assertRaises(LiChatError):
            erika.send_attachment(cid, data, "Plan.pdf", "application/pdf", "datei")
        last = erika.chats[cid]["messages"][-1]
        self.assertEqual(erika.tick(cid, last)[0], "fehler")
        self.assertEqual(len(outbox()), 1)
        erika.server.token = token
        shares = []
        erika.retry(cid, last["mid"], changed=lambda: shares.append(erika.uploads.get(last["mid"])))
        last = erika.chats[cid]["messages"][-1]
        self.assertEqual(erika.tick(cid, last)[0], "gesendet")
        self.assertFalse(last["anhang"]["id"].startswith(account_module.OUTBOX))
        self.assertEqual(outbox(), [])
        self.assertIn(1.0, shares)
        self.assertGreaterEqual(len([x for x in shares if x is not None]), 3)
        got = [n for n in bernd.fetch() if n.get("anhang")]
        self.assertEqual(len(got), 1)
        self.assertEqual(bernd.open_attachment(got[0]["anhang"]), data)
        before = len(erika.chats[cid]["messages"])
        answer = erika.send_attachment(cid, data, "Zweiter.pdf", "application/pdf", "datei",
                                      changed=lambda: [erika.cancel_upload(m) for m in list(erika.uploads)])
        self.assertEqual(answer, {})
        self.assertEqual(len(erika.chats[cid]["messages"]), before)
        self.assertEqual(outbox(), [])
        self.assertEqual([n for n in bernd.fetch() if n.get("anhang")], [])

    def test_caption_in_the_same_message(self):
        """2fcc3eef: photo and text leave as one message; a retry keeps the caption."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        token = erika.server.token
        erika.server.token = "falsch"
        with self.assertRaises(LiChatError):
            erika.send_attachment(cid, b"Kohle", "Liste.txt", "text/plain", "datei", caption=" Für Samstag ")
        erika.server.token = token
        erika.retry(cid, erika.chats[cid]["messages"][-1]["mid"])
        got = [n for n in bernd.fetch() if n.get("anhang")]
        self.assertEqual([n["text"] for n in got], ["Datei: Liste.txt: Für Samstag"])
        self.assertEqual(bernd.chats[cid]["messages"][-1]["text"], "Für Samstag")

    def test_album_stays_together(self):
        """5749ebd0: photos picked together arrive as one album (order kept, caption on the last); one-time pictures never
        join one; a forged album field is dropped."""
        from PIL import Image
        from lichat.app import album_runs
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()

        def photo(colour):
            out = io.BytesIO()
            Image.new("RGB", (400, 300), colour).save(out, "JPEG")
            return out.getvalue()
        part = erika.new_album(3)
        laid = [erika.send_attachment(cid, photo(c), f"{n}.jpg", "image/jpeg", "bild", album=part(n + 1), defer=True,
                                     caption="Herbst" if n == 2 else "") for n, c in enumerate(("red", "green", "blue"))]
        self.assertEqual([m["status"] for m in laid], ["wartet"] * 3)
        for m in laid:
            erika.send_queued(cid, m)
        erika.send_attachment(cid, photo("white"), "einmal.jpg", "image/jpeg", "bild", once=True, album=part(1))
        bernd.fetch()
        theirs = [m for m in bernd.chats[cid]["messages"] if m.get("anhang")]
        self.assertEqual([m.get("album", {}).get("nr") for m in theirs], [1, 2, 3, None])
        leaders, hidden = album_runs(bernd.chats[cid]["messages"])
        self.assertEqual(list(leaders), [theirs[2]["mid"]])
        self.assertEqual([m["album"]["nr"] for m in leaders[theirs[2]["mid"]]], [1, 2, 3])
        self.assertEqual(len(hidden), 2)
        self.assertEqual(theirs[2]["text"], "Herbst")

    def test_links_as_sound(self):
        """327fac86: every link comes back out of its sound, through the core – what is no link of ours makes none."""
        from lichat import lichat_core
        self.app.store.set_who_invites("alle")
        erika = self.person("erika")
        code, invitation = erika.sound_invite()
        self.assertIsNone(erika.invite_used_by(code))
        new = Account.link_open(erika.info["server"])
        for link in (invitation, erika.contact_link(), new.uri):
            ear, room = lichat_core.TonEmpfaenger(), bytes(20000) + Account.link_sound(link) + bytes(96000)
            heard = [h for i in range(0, len(room), 3000) if (h := ear.hoeren(room[i:i + 3000]))]
            self.assertEqual([Account.parse_link(Account.heard_link(h)) for h in heard],
                             [{**Account.parse_link(link), **({"code": c} if (c := Account.parse_link(link).get("code")) else {})}])
        for heard in ((2, "Dein Account wird gesperrt", "erika", b"1"), (2, "https://chat.example", "erika&weiter=1", b"1"), (1, "Ruf uns an", "AB2CDE3F", b""), (0, "https://chat.example", "Bitte anrufen", b"")):
            self.assertIsNone(Account.heard_link(heard), heard)          # 1ede65eb: played by anybody, shown to nobody
        for bad in ("https://example.org", "lichat://kontakt?name=erika&fp=00", "lichat://koppeln?code=ABCD-EF23"):
            with self.assertRaises(LiChatError):
                Account.link_sound(bad)

    def test_contact_code_opens_the_conversation(self):
        """89aae55d: a contact link → verified contact → straight into the conversation (the same one again later)."""
        erika, bernd = self.person("erika"), self.person("bernd")
        name, contact = erika.add_contact_link(bernd.contact_link(), seen=True)
        self.assertEqual((name, contact["verifiziert"]), ("bernd", True))
        cid = erika.chat_with("bernd")
        self.assertEqual(erika.chat_with("bernd"), cid)
        self.assertEqual(erika.known_people(), ["bernd"])

    def test_the_supply_fills_up_again(self):
        """28.12.: a server set back to an older copy has no key packages – the app notices within a day."""
        erika = self.person("erika")
        erika.fetch()
        left = lambda: self.app.store.supply(erika.device_id)["da"]
        full = left()
        self.app.store.db.execute("DELETE FROM key_packages")
        erika.fetch()
        self.assertEqual(left(), 0)                       # not asked with every fetch
        erika._supply_asked = 0
        erika.fetch()
        self.assertEqual(left(), full)
        bernd = self.person("bernd")
        cid = bernd.start(["erika"])
        bernd.send(cid, "Hallo")
        self.assertIn("Hallo", [n.get("text") for n in erika.fetch()])

    def test_only_the_operator_invites(self):
        """3f187e40: the others are told who can; what they had handed out ends."""
        store = self.app.store
        store.set_who_invites("alle")
        erika, max_ = self.person("erika"), self.person("max")
        store.set_operator("max")
        self.assertTrue(erika.inviting()["darf"])
        code = erika.new_invite()[0]
        self.assertNotIn("offen", erika.ask_inviting())
        self.assertEqual((max_.ask_inviting()["ich"], max_.inviting()["offen"]), (True, 1))
        with self.assertRaises(LiChatError):
            erika.set_inviting(True)
        self.assertEqual(max_.set_inviting(True), {"wer": "betreiber", "darf": True, "betreiber": ["max"], "ich": True, "offen": 0})
        self.assertFalse(erika.ask_inviting()["darf"])
        with self.assertRaises(LiChatError) as no:
            erika.new_invite()
        self.assertEqual(str(no.exception), "Auf diesem Server lädt nur der Betreiber ein.")
        with self.assertRaises(LiChatError):
            Account.register(self.root / "geraete" / "x", self.url, code, "xaver")
        max_.new_invite()

    def test_invite_by_qr_code(self):
        """Olaf 10.10.: someone already here invites; the link carries server and code; the new person learns who invited."""
        self.app.store.set_who_invites("alle")
        erika = self.person("erika")
        code, link = erika.new_invite()
        parsed = Account.parse_link(link)
        self.assertEqual((parsed["art"], parsed["code"]), ("einladung", code))
        erna = Account.register(self.root / "geraete" / "erna", self.url, parsed["code"], "tante.erna")
        self.assertEqual(erna.invited_by, "erika")
        erna.add_contact("erika")
        erna.send(erna.chat_with("erika"), "Da bin ich!")
        self.assertIn("Da bin ich!", [n.get("text") for n in erika.fetch()])

    def test_voice_wave_and_heard(self):
        """1a682a79: a voice message's wave arrives as it was sent; forged values are dropped; heard is remembered."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send_attachment(cid, b"\x00" * 10, "Sprachnachricht.bin", "application/octet-stream", "datei")
        info = dict(erika.chats[cid]["messages"][-1]["anhang"], art="sprache")
        erika._deliver(cid, erika.chats[cid]["messages"][-1], {"t": "anhang", "at": 1, "mid": "a" * 16, **info, "welle": [3, 31, 12]})
        erika._deliver(cid, erika.chats[cid]["messages"][-1], {"t": "anhang", "at": 2, "mid": "b" * 16, **info, "welle": [3, 99]})
        got = [m for m in bernd.fetch() if m.get("anhang")]
        self.assertEqual([m["anhang"].get("welle") for m in got], [None, [3, 31, 12], None])
        bernd.mark_listened(cid, info["id"])
        self.assertTrue(all(m.get("angehoert") for m in bernd.chats[cid]["messages"] if m.get("anhang")))
        self.assertFalse(any(m.get("angehoert") for m in erika.chats[cid]["messages"]), "nur bei mir, niemandem gesagt")

    def test_unknown_name_is_said_plainly(self):
        """Olaf 10.10.: „Server: unbekannt (404)“ for „erika“ (she is erika.berg) – now a plain sentence with a guess."""
        self.person("erika.berg")
        otto = self.person("otto")
        otto.chat_with("erika.berg")
        with self.assertRaises(LiChatError) as caught:
            otto.start(["erika"])
        self.assertEqual(str(caught.exception), "„erika“ gibt es auf diesem Server nicht – meinst du erika.berg?")

    def test_add_people_known_and_unknown(self):
        """Michelle 4da136eb: someone taken out stays known; an unknown name leaves the group as it was."""
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        cid = erika.start(["bernd", "erna"], "Grillabend")
        bernd.fetch(); erna.fetch()
        erna.send(cid, "Hallo zusammen")
        erika.fetch()
        erika.remove(cid, ["erna"])
        self.assertIn("erna", erika.known_people())
        before = set(erika.chats[cid]["roster"])
        with self.assertRaises(LiChatError) as caught:
            erika.add(cid, ["gibtsnicht"])
        self.assertEqual(str(caught.exception), "„gibtsnicht“ gibt es auf diesem Server nicht")
        self.assertEqual(set(erika.chats[cid]["roster"]), before)

    def test_draft_per_conversation(self):
        """979f9b22: begun text stays with its conversation, also after a restart; only here; gone when cleared."""
        erika, bernd = self.person("erika"), self.person("bernd")
        a, b = erika.start(["bernd"]), erika.start(["bernd"], "Grillabend")
        erika.set_draft(a, "Kommst du mor")
        erika.set_draft(b, "Wer bringt")
        again = Account(erika.folder)
        self.assertEqual((again.draft(a), again.draft(b)), ("Kommst du mor", "Wer bringt"))
        again.set_draft(a, "")
        self.assertEqual(Account(erika.folder).draft(a), "")
        bernd.fetch()
        self.assertTrue(all("entwurf" not in c for c in bernd.chats.values()), "nie zum Gegenüber")

    def test_typing_takes_as_long_as_the_text(self):
        """Olaf 09.10.: short quickly, long slowly, at most 3 minutes – and „…“ goes out on the way (both switched on)."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.set_typing_indicator(True)
        bernd.set_typing_indicator(True)
        short_one = erika.type_like_a_person(cid, "ok", sleep=lambda s: None)
        long_one = erika.type_like_a_person(cid, "x" * 300, sleep=lambda s: None)
        too_long = erika.type_like_a_person(cid, "x" * 9000, sleep=lambda s: None)
        self.assertLess(short_one, 2)
        self.assertGreater(long_one, 70)
        self.assertLessEqual(too_long, 180 * 1.2)
        self.assertIn({"chat": cid, "typing": "erika"}, bernd.fetch())

    def test_send_before_the_roster_says_so_plainly(self):
        """Jean-Marie 09.10.: right after joining, the roster (devices) may not be there yet – no „400“, a clear word,
        the message marked „nicht gesendet“ and sent with a retry once the roster came."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        roster = bernd.chats[cid]["roster"]
        bernd.chats[cid]["roster"] = {}
        with self.assertRaises(LiChatError) as caught:
            bernd.send(cid, "Hallo!")
        self.assertIn("noch eingerichtet", str(caught.exception))
        mine = bernd.chats[cid]["messages"][-1]
        self.assertEqual(bernd.tick(cid, mine)[0], "fehler")
        bernd.chats[cid]["roster"] = roster
        bernd.retry(cid, mine["mid"])
        self.assertEqual([n["text"] for n in erika.fetch() if "text" in n], ["Hallo!"])

    def test_three_with_title(self):
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        cid = erika.start(["bernd", "erna"], title="Grillabend")
        for other in (bernd, erna):
            self.assertEqual(other.fetch(), [{"chat": cid, "joined": True}])
            self.assertEqual(other.title(cid), "Grillabend")
        erna.send(cid, "Ich bringe Salat mit")
        self.assertEqual([n["text"] for n in erika.fetch() if "text" in n], ["Ich bringe Salat mit"])
        self.assertEqual([n["text"] for n in bernd.fetch() if "text" in n], ["Ich bringe Salat mit"])
        self.assertCountEqual(erna.members(cid), ["erika", "bernd", "erna"])
        self.assertTrue(erika.safety_code(cid) == bernd.safety_code(cid) == erna.safety_code(cid))


def test_image(path, size=(1200, 800), gps=True):
    """Our own test picture (never a real photo): a coloured surface, with camera and GPS data in its EXIF."""
    from PIL import Image
    image = Image.new("RGB", size, (200, 120, 40))
    exif = Image.Exif()
    exif[0x010F] = "Testkamera"          # Make
    if gps:
        exif[0x8825] = {1: "N", 2: (52.0, 31.0, 12.0), 3: "E", 4: (13.0, 24.0, 18.0)}   # GPSInfo: Berlin
    image.save(path, "JPEG", exif=exif.tobytes())
    return path


class Pictures(Base):
    def test_picture_travels_end_to_end_without_exif(self):
        from PIL import Image
        erika, bernd = self.person("erika"), self.person("bernd")
        source = test_image(self.root / "erika.jpg")
        self.assertIn(b"Testkamera", source.read_bytes())
        erika.set_picture(source)
        cid = erika.start(["bernd"])
        news = bernd.fetch()
        self.assertIn({"chat": cid, "picture": "erika"}, news)
        got = bernd.picture("erika")
        self.assertNotIn(b"Testkamera", got)
        with Image.open(io.BytesIO(got)) as image:
            self.assertEqual(image.size, (512, 512))
            self.assertEqual(len(image.getexif()), 0, "EXIF muss weg sein")
        # Nothing of the picture on the server or in the clear on disk.
        server_files = b"".join(p.read_bytes() for p in (self.root / "server").rglob("*") if p.is_file())
        self.assertNotIn(got[:64], server_files)
        self.assertNotIn(got[:64], (bernd.folder / "profile.bin").read_bytes())

        # Bernd joined – once he knows who is in the conversation, Erika gets his picture; then he removes it.
        bernd.set_picture(test_image(self.root / "bernd.jpg", size=(300, 900), gps=False))
        bernd.fetch()
        erika.fetch()
        self.assertIsNotNone(erika.picture("bernd"))
        bernd.set_picture(None)
        erika.fetch()
        self.assertIsNone(erika.picture("bernd"))
        self.assertIsNotNone(self.reopen(bernd).picture("erika"), "nach Neustart noch da")

    def test_joiner_sends_its_picture_after_the_roster(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        bernd.set_picture(test_image(self.root / "b.jpg"))
        erika.start(["bernd"])
        bernd.fetch()          # joins, learns the roster, sends its picture
        erika.fetch()
        self.assertIsNotNone(erika.picture("bernd"))

    def test_a_too_big_or_foreign_picture_is_not_kept(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        for fake in (b"\xff\xd8\xff" + b"x" * (160 * 1024), b"<svg onload=alert(1)>"):
            packet = erika.device.encrypt(bytes.fromhex(cid), json.dumps({"t": "profile", "bild": account_module.b64(fake)}).encode())
            erika.server.call("POST", "/v1/messages", {"to": [bernd.device_id], "blob": account_module.b64(b"M" + bytes(packet))})
        news = bernd.fetch()
        self.assertEqual(sum("Profilbild" in n.get("problem", "") for n in news), 2)
        self.assertIsNone(bernd.picture("erika"))

    def test_picture_beside_a_conversation_that_is_over(self):
        """„Rundruf“ and a group I was taken out of have nobody to tell: my picture still changes, and the others see it."""
        erika, bernd, carla = self.person("erika"), self.person("bernd"), self.person("carla")
        group, pair = erika.start(["bernd", "carla"], "Gruppe"), bernd.start(["carla"])
        bernd.fetch()
        carla.fetch()
        erika.remove(group, ["bernd"])
        bernd.fetch()
        self.assertTrue(bernd.chats[group].get("removed"))
        bernd.calls_open()
        bernd.set_picture(test_image(self.root / "b.jpg"))
        carla.fetch()
        self.assertEqual(carla.profiles["people"]["bernd"], bernd.profiles["me"])
        self.assertIn(pair, carla.chats)


class Attachments(Base):
    """Card 9780f3a0: photos, videos, voice and files end to end – the server only ever sees encrypted bytes."""

    def test_photo_without_exif_and_file_both_ways(self):
        from PIL import Image
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        photo = test_image(self.root / "foto.jpg", size=(4000, 3000)).read_bytes()
        erika.send_attachment(cid, photo, "IMG_0001.JPG", "image/jpeg", "bild")
        news = bernd.fetch()
        self.assertEqual([n["text"] for n in news if "text" in n], ["Foto"])
        info = news[0]["anhang"]
        got = bernd.open_attachment(info)
        with Image.open(io.BytesIO(got)) as image:
            self.assertEqual(max(image.size), 2048)
            self.assertEqual(len(image.getexif()), 0, "EXIF (GPS, Kamera) muss weg sein")
        self.assertNotIn(b"Testkamera", got)
        self.assertTrue(info["vorschau"])
        # A file goes unchanged, back the other way; voice keeps its duration.
        document = os.urandom(200_000)
        bernd.send_attachment(cid, document, "Plan.pdf", "application/pdf", "datei")
        import subprocess
        voice = self.root / "stimme.m4a"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=300:duration=3", "-c:a", "aac",
                        "-metadata", "creation_time=2026-10-01T12:00:00Z", str(voice)], check=True)
        bernd.send_attachment(cid, voice.read_bytes(), "Sprachnachricht.m4a", "audio/mp4", "sprache", duration=3.4)
        news = [n for n in erika.fetch() if "text" in n]
        self.assertEqual([n["text"] for n in news], ["Datei: Plan.pdf", "Sprachnachricht"])
        self.assertEqual(erika.open_attachment(news[0]["anhang"]), document)
        self.assertEqual(news[1]["anhang"]["dauer"], 3.4)
        # Nothing readable on the server; the name and type are not there either.
        server_files = b"".join(p.read_bytes() for p in (self.root / "server").rglob("*") if p.is_file())
        self.assertNotIn(document[:64], server_files)
        self.assertNotIn(b"Plan.pdf", server_files)
        self.assertNotIn(b"application/pdf", server_files)
        # The sender's own copy stays readable after a restart (kept encrypted, key in the sealed chats).
        again = self.reopen(bernd)
        mine = [m for m in again.chats[cid]["messages"] if m.get("anhang", {}).get("name") == "Plan.pdf"][0]
        self.assertEqual(again.open_attachment(mine["anhang"]), document)

    def test_video_leaves_without_place_and_time(self):
        """Michelle: an MP4 carries the place (©xyz) and the recording time – both must be gone, the picture must stay."""
        import subprocess
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        video = self.root / "test.mov"     # QuickTime, like a phone: here ffmpeg writes the place as ©xyz
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=10",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-shortest", "-c:v", "libx264", "-c:a", "aac",
                        "-metadata", "location=+52.5200+013.4050/", "-metadata", "creation_time=2026-10-01T12:00:00Z",
                        "-metadata", "title=Geheimer Ort", str(video)], check=True)
        raw = video.read_bytes()
        self.assertIn(b"+52.5200", raw)
        erika.send_attachment(cid, raw, "urlaub.mov", "video/quicktime", "video")
        info = bernd.fetch()[0]["anhang"]
        self.assertEqual((info["name"], info["mime"]), ("Video.mp4", "video/mp4"))
        got = bernd.open_attachment(info)
        for secret in (b"+52.5200", b"Geheimer Ort", b"2026-10-01"):
            self.assertNotIn(secret, got)
        out = self.root / "empfangen.mp4"
        out.write_bytes(got)
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(out)],
                               capture_output=True, text=True).stdout.split()
        self.assertEqual(sorted(probe), ["audio", "video"], "Bild und Ton bleiben")

    def test_animated_gif_stays_animated(self):
        """Michelle 999f37be: a GIF is not turned into a JPEG still – frames and loop stay, comment and XMP go."""
        import io
        from PIL import Image
        frames = [Image.new("RGB", (20, 20), c) for c in ((255, 0, 0), (0, 255, 0), (0, 0, 255))]
        buffer = io.BytesIO()
        frames[0].save(buffer, "GIF", save_all=True, append_images=frames[1:], loop=0, duration=100, comment=b"Ort: Bremen")
        payload = b"<x:xmpmeta Bremen"
        raw = buffer.getvalue()[:-1] + b"\x21\xff\x0bXMP DataXMP" + bytes([len(payload)]) + payload + b"\x00\x3b"
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send_attachment(cid, raw, "tanz.gif", "image/gif", "bild")
        info = [n for n in bernd.fetch() if n.get("anhang")][0]["anhang"]
        self.assertEqual((info["mime"], info["name"], info["art"]), ("image/gif", "Foto.gif", "bild"))
        arrived = bernd.open_attachment(info)
        self.assertNotIn(b"Bremen", arrived)
        image = Image.open(io.BytesIO(arrived))
        self.assertEqual((image.n_frames, image.info.get("loop")), (3, 0))
        self.assertTrue(info.get("vorschau"))

    def test_a_picture_in_words(self):
        """cc5b47c2: said by whoever sends it, somebody else's text for whoever gets it – and gone with a one-time picture."""
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        cid, other = erika.start(["bernd"]), None
        bernd.fetch()
        photo = test_image(self.root / "ball.jpg", size=(400, 300)).read_bytes()
        got = lambda: bernd.chats[cid]["messages"][-1]["anhang"]
        erika.send_attachment(cid, photo, "a.jpg", "image/jpeg", "bild", words=" Ein roter\nBall\u202e ", caption="Schau")
        bernd.fetch()
        self.assertEqual((got()["beschreibung"], bernd.chats[cid]["messages"][-1]["text"]), ("Ein roter Ball", "Schau"))
        self.assertEqual(self.reopen(bernd).chats[cid]["messages"][-1]["anhang"]["beschreibung"], "Ein roter Ball")
        other = bernd.start(["erna"])
        erna.fetch()
        bernd.forward(cid, bernd.chats[cid]["messages"][-1]["mid"], other)
        erna.fetch()
        self.assertEqual(erna.chats[other]["messages"][-1]["anhang"]["beschreibung"], "Ein roter Ball", "geht beim Weiterleiten mit")
        erika.send_attachment(cid, photo, "a.jpg", "image/jpeg", "bild")
        bernd.fetch()
        self.assertNotIn("beschreibung", got())
        # whatever another program writes into it
        cases = json.loads((Path(__file__).resolve().parents[2] / "shared/bildbeschreibung/faelle.json").read_text())["faelle"]
        for case in cases:
            info = {"art": "bild", **({} if case["roh"] is None else {"beschreibung": case["roh"]})}
            account_module.tidy_attachment(info)
            self.assertEqual(info.get("beschreibung", ""), case["gezeigt"], case["name"])
        # a one-time picture: until it is opened, not longer – neither here nor at mine once it is sent
        erika.send_attachment(cid, photo, "a.jpg", "image/jpeg", "bild", once=True, words="Nur für dich")
        self.assertNotIn("beschreibung", erika.chats[cid]["messages"][-1]["anhang"])
        bernd.fetch()
        self.assertEqual(got()["beschreibung"], "Nur für dich")
        bernd.open_once(cid, bernd.chats[cid]["messages"][-1]["mid"])
        self.assertNotIn("beschreibung", got())
        # never opened: gone at the next start after it lapsed
        erika.send_attachment(cid, photo, "a.jpg", "image/jpeg", "bild", once=True, words="Nur für dich")
        bernd.fetch()
        bernd.chats[cid]["messages"][-1]["at"] -= 20 * 86400
        bernd.save()
        self.assertNotIn("Nur für dich", json.dumps(self.reopen(bernd).chats, ensure_ascii=False))
        # waiting in the input
        waiting = {"data": photo, "name": "a.jpg", "mime": "image/jpeg", "once": False, "secret": False, "marked": False, "as_file": False, "alt": "Ball"}
        erika.set_draft_photos(cid, [waiting])
        self.assertEqual(erika.draft_photos(cid), [waiting])

    def test_media_as_file_lose_metadata_too(self):
        """Michelle 9780f3a0: via „Datei“ an MP4 kept its place – files that are pictures, videos or sound are cleaned too."""
        import subprocess
        from PIL import Image
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        video = self.root / "ort.mov"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=1:size=160x120:rate=10", "-c:v", "libx264",
                        "-metadata", "location=+52.5200+013.4050/", str(video)], check=True)
        erika.send_attachment(cid, video.read_bytes(), "ort.mov", "video/quicktime", "datei")
        erika.send_attachment(cid, test_image(self.root / "voll.jpg", size=(3000, 2000)).read_bytes(), "voll.jpg", "image/jpeg", "datei")
        news = [n for n in bernd.fetch() if n.get("anhang")]
        clip, picture = (bernd.open_attachment(n["anhang"]) for n in news)
        self.assertNotIn(b"+52.5200", clip)
        self.assertEqual(news[1]["anhang"]["art"], "bild")
        self.assertTrue(news[1]["anhang"]["vorschau"], "als Bild mit Vorschau wie am iPhone")
        with Image.open(io.BytesIO(picture)) as image:
            self.assertEqual(image.size, (3000, 2000), "als Datei in voller Größe")
            self.assertEqual(len(image.getexif()), 0)

    def test_changed_attachment_is_refused(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send_attachment(cid, b"Inhalt", "a.txt", "text/plain", "datei")
        info = bernd.fetch()[0]["anhang"]
        path = self.app.store.attachment_path(info["id"])
        data = bytearray(path.read_bytes())
        data[20] ^= 1
        path.write_bytes(bytes(data))
        with self.assertRaises(LiChatError):
            bernd.open_attachment(info)

    def test_incomplete_announcement_is_not_kept(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        packet = erika.device.encrypt(bytes.fromhex(cid), json.dumps({"t": "anhang", "id": "../../etc", "art": "datei"}).encode())
        erika.server.call("POST", "/v1/messages", {"to": [bernd.device_id], "blob": account_module.b64(b"M" + bytes(packet))})
        news = bernd.fetch()
        self.assertIn("unvollständig", news[0]["problem"])
        self.assertEqual(bernd.chats[cid]["messages"], [])


class Ticks(Base):
    """Card db70d358: ✓ sent, ✓✓ delivered, blue ✓✓ read – end to end, read receipts off by default and mutual."""

    def test_sent_delivered_read(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send(cid, "Hallo")
        mine = erika.chats[cid]["messages"][-1]
        self.assertEqual(erika.tick(cid, mine)[0], "gesendet")
        bernd.fetch()                       # arrives → bernd answers „zugestellt“ by itself
        erika.fetch()
        self.assertEqual(erika.tick(cid, mine)[0], "zugestellt")
        bernd.mark_read(cid)                # read receipts off by default: nothing goes out
        erika.fetch()
        self.assertEqual(erika.tick(cid, mine)[0], "zugestellt")
        bernd.set_read_receipts(True)
        bernd.mark_read(cid)
        erika.fetch()
        self.assertEqual(erika.tick(cid, mine)[0], "zugestellt", "gegenseitig: Erika hat sie aus, sieht also kein Blau")
        self.assertNotIn("gelesen", mine)
        erika.set_read_receipts(True)
        self.assertEqual(erika.tick(cid, mine)[0], "zugestellt", "auch nicht nachträglich")
        erika.send(cid, "Und jetzt?")
        mine = erika.chats[cid]["messages"][-1]
        bernd.fetch(), bernd.mark_read(cid), erika.fetch()
        self.assertEqual(erika.tick(cid, mine)[0], "gelesen")
        server_files = b"".join(p.read_bytes() for p in (self.root / "server").rglob("*") if p.is_file())
        self.assertNotIn(b"quittung", server_files)
        self.assertNotIn(b"gelesen", server_files)

    def test_read_without_receipts_is_never_told_later(self):
        """80fabe7c: switched on, for all or for one conversation, here or on another device – what was read before stays untold."""
        for switch in ("alle", "gespräch", "anderes gerät"):
            with self.subTest(switch):
                n = {"alle": "a", "gespräch": "b", "anderes gerät": "c"}[switch]
                erika, bernd = self.person("erika" + n), self.person("bernd" + n)
                erika.set_read_receipts(True)
                cid = erika.start(["bernd" + n])
                bernd.fetch()
                erika.send(cid, "Gelesen mit aus"), bernd.fetch(), bernd.mark_read(cid)
                erika.send(cid, "Noch nicht gelesen"), bernd.fetch()
                if switch == "alle":
                    bernd.set_read_receipts(True)
                elif switch == "gespräch":
                    bernd.set_receipts_for(cid, True)
                else:
                    laptop = Devices.link(self, bernd, "laptop")
                    laptop.fetch(), bernd.fetch(), laptop.fetch()
                    laptop.set_read_receipts(True)
                    bernd.fetch()
                    self.assertTrue(bernd.read_receipts)
                bernd.mark_read(cid)
                erika.fetch()
                old, new = [m for m in erika.chats[cid]["messages"] if m.get("from") == erika.username]
                self.assertNotIn("gelesen", old)
                self.assertEqual(erika.tick(cid, new)[0], "gelesen")

    def test_typing_off_by_default_mutual_and_fleeting(self):
        """Card 884f7c8a: „… tippt“ only when both have it on, at most every 3 s, gone with the message, never stored."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        self.assertFalse(erika.typing(cid), "ab Werk aus: nichts geht hinaus")
        erika.set_typing_indicator(True)
        self.assertFalse(erika.typing(cid), "noch nie abgeholt: vielleicht fehlt eine Änderung der Gruppe")
        erika._typed.clear()
        erika.fetch(), bernd.fetch()
        self.assertTrue(erika.typing(cid))
        self.assertFalse(erika.typing(cid), "höchstens alle 3 s")
        self.assertEqual(bernd.fetch(), [], "Bernd hat sie aus: er sieht nichts")
        self.assertEqual(bernd.typing_now(cid), [])
        bernd.set_typing_indicator(True)
        erika._typed.clear()
        erika.typing(cid)
        self.assertEqual(bernd.fetch(), [{"chat": cid, "typing": "erika"}])
        self.assertEqual(bernd.typing_now(cid), ["erika"])
        erika.send(cid, "Fertig getippt")
        bernd.fetch()
        self.assertEqual(bernd.typing_now(cid), [], "die Nachricht beendet das Tippen")
        bernd._typing[cid] = {"erika": 0}
        self.assertEqual(bernd.typing_now(cid), [], "nach ein paar Sekunden vorbei")
        self.assertEqual([m["text"] for m in bernd.chats[cid]["messages"]], ["Fertig getippt"])
        server_files = b"".join(p.read_bytes() for p in (self.root / "server").rglob("*") if p.is_file())
        self.assertNotIn(b"tippt", server_files)

    def test_group_needs_everyone(self):
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        cid = erika.start(["bernd", "erna"])
        bernd.fetch(), erna.fetch()
        erika.send(cid, "Wer kommt?")
        mine = erika.chats[cid]["messages"][-1]
        bernd.fetch()
        erika.fetch()
        self.assertEqual(erika.tick(cid, mine)[0], "gesendet", "Erna hat es noch nicht")
        erna.fetch()
        erika.fetch()
        self.assertEqual(erika.tick(cid, mine)[0], "zugestellt")

    def test_failed_send_is_marked_and_retried(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        real = erika.server.call
        erika.server.call = lambda *a, **k: (_ for _ in ()).throw(LiChatError("Server nicht erreichbar"))
        with self.assertRaises(LiChatError):
            erika.send(cid, "Kommt das an?")
        mine = erika.chats[cid]["messages"][-1]
        self.assertEqual(erika.tick(cid, mine)[0], "fehler")
        erika.server.call = real
        erika.retry(cid, mine["mid"])
        self.assertEqual(erika.tick(cid, mine)[0], "gesendet")
        self.assertEqual([n["text"] for n in bernd.fetch() if "text" in n], ["Kommt das an?"])

    def test_resend_failed_when_the_connection_is_back(self):
        """Like Android 72c8a716: what failed goes out by itself, oldest first – a text and an attachment, nothing older
        than a day."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        real, token = erika.server.call, erika.server.token
        erika.server.call = lambda *a, **k: (_ for _ in ()).throw(LiChatError("Server nicht erreichbar"))
        for text in ("Uralt", "Erstens"):
            with self.assertRaises(LiChatError):
                erika.send(cid, text)
        erika.chats[cid]["messages"][-2]["at"] -= account_module.RESEND_S + 60
        erika.server.call, erika.server.token = real, "falsch"
        with self.assertRaises(LiChatError):
            erika.send_attachment(cid, b"Kohle", "Liste.txt", "text/plain", "datei", caption="Zweitens")
        erika.server.token = token
        self.assertEqual(erika.resend_failed(), 2)
        self.assertEqual([n["text"] for n in bernd.fetch() if "text" in n], ["Erstens", "Datei: Liste.txt: Zweitens"])
        self.assertEqual([erika.tick(cid, m)[0] for m in erika.chats[cid]["messages"][-3:]], ["fehler", "gesendet", "gesendet"])
        self.assertEqual(erika.resend_failed(), 0)

    def test_resend_now_although_the_connection_stands(self):
        """Only the sending failed (Michelle 27.12.): again at once, then after 15 s, 1, 5 and 15 minutes; a new failure starts anew."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        token, start, tried = erika.server.token, int(time.time()), []
        erika.server.token = "falsch"
        with self.assertRaises(LiChatError):
            erika.send(cid, "Erstens")
        real = erika.resend_failed
        erika.resend_failed = lambda now=None, changed=None: (tried.append(now - start), real(now))[1]
        for second in range(0, 4000, 5):
            erika.resend_now(start + second)
        self.assertEqual(tried, [0, 15, 75, 375, 1275])
        with self.assertRaises(LiChatError):
            erika.send(cid, "Zweitens")
        erika.resend_now(start + 4000)
        self.assertEqual(tried[-1], 4000)
        erika.server.token = token
        self.assertEqual(erika.resend_now(start + 4005), 0)
        self.assertEqual(erika.resend_now(start + 4015), 2)
        self.assertEqual([n["text"] for n in bernd.fetch() if "text" in n], ["Erstens", "Zweitens"])
        self.assertEqual(erika.resend_now(start + 9000), 0)

    def _offline(self, account):
        """The server is out of reach for [account]; the returned function brings it back."""
        call, raw = account.server.call, account.server.raw

        def gone(*_a, **_k):
            raise LiChatError("Server nicht erreichbar")
        account.server.call = account.server.raw = gone

        def back():
            account.server.call, account.server.raw = call, raw
        return back

    def test_deleted_or_called_back_never_leaves(self):
        """0358fb11: neither „Nicht gesendet“ nor planned messages go out once deleted, called back, or their chat deleted."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        back = self._offline(erika)
        for text in ("Geloescht", "Widerrufen", "Bleibt"):
            with self.assertRaises(LiChatError):
                erika.send(cid, text)
        with self.assertRaises(LiChatError):
            erika.send_attachment(cid, b"Kohle", "Liste.txt", "text/plain", "datei")
        gone, called, _stays, file = [m["mid"] for m in erika.chats[cid]["messages"][-4:]]
        erika.delete_message(cid, gone)
        erika.delete_message(cid, file)
        with self.assertRaises(LiChatError):
            erika.unsend(cid, called)
        back()
        soon = int(time.time()) + 50
        planned = [erika.send(cid, text, later=soon)["mid"] for text in ("Plan weg", "Plan widerrufen", "Plan bleibt")]
        erika.delete_message(cid, planned[0])
        erika.unsend(cid, planned[1])
        self.assertEqual(erika.resend_failed(), 1)
        self.assertEqual(erika.send_due(now=soon + 1), 1)
        self.assertIsNone(erika.retry(cid, gone), "auch nicht von Hand")
        self.assertIsNone(erika.send_planned_now(cid, planned[1]))
        self.assertEqual([n["text"] for n in bernd.fetch() if "text" in n], ["Bleibt", "Plan bleibt"])
        # The whole conversation deleted: nothing of it goes any more
        back = self._offline(erika)
        with self.assertRaises(LiChatError):
            erika.send(cid, "Mit dem Gespräch weg")
        back()
        erika.send(cid, "Auch weg", later=soon)
        erika.delete_chat(cid)
        self.assertEqual((erika.resend_failed(), erika.send_due(now=soon + 1)), (0, 0))
        self.assertEqual([n for n in bernd.fetch() if "text" in n], [])

    def test_deleted_while_it_goes_up(self):
        """0358fb11: deleted or called back during the upload – the others never hear of it."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        for act in (erika.delete_message, erika.unsend):
            real = erika.server.raw

            def slow(method, path, *a, **k):
                answer = real(method, path, *a, **k)
                act(cid, erika.chats[cid]["messages"][-1]["mid"])
                return answer
            erika.server.raw = slow
            erika.send_attachment(cid, b"Kohle", "Liste.txt", "text/plain", "datei")
            erika.server.raw = real
        self.assertEqual([n for n in bernd.fetch() if "text" in n], [])

    def test_one_bad_packet_never_blocks_the_mailbox(self):
        """5ba0ae61: wrong types in a packet – dropped and acknowledged, what follows arrives, also after a restart."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        for bad in ({"t": "text", "text": "x", "at": [1]}, {"t": "text", "text": "x", "at": 10 ** 30}, {"t": "roster", "devices": [1]},
                    {"t": "roster", "devices": {"erika": [[1]], "bernd": [{}]}}, {"t": "profile", "bild": 7}, {"t": ["text"]},
                    {"t": "quittung", "art": "gelesen", "mids": 5}, [1, 2], "x", 5):
            erika._group_message(cid, bad)
        erika.send(cid, "Danach")
        self.assertEqual([n["text"] for n in bernd.fetch() if "text" in n], ["Danach"])
        self.assertEqual(Account(bernd.folder).fetch(), [])

    def test_wartet_is_offered_again_after_a_restart(self):
        """9507972f: LiChat ended while sending – „Nicht gesendet“ after the start, and out with the next connection."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send(cid, "Hängt")
        bernd.fetch()
        with erika.lock:
            erika.chats[cid]["messages"].append({"from": "erika", "text": "Mittendrin", "at": int(time.time()), "mid": "ab" * 8, "status": "wartet"})
            erika.save()
        again = Account(erika.folder)
        self.assertEqual(again.chats[cid]["messages"][-1]["status"], "fehler")
        self.assertEqual(again.resend_failed(), 1)
        self.assertEqual([n["text"] for n in bernd.fetch() if "text" in n], ["Mittendrin"])

    def test_the_same_message_twice_stands_there_once(self):
        """dff8b7a0: only the answer got lost, sent again → once; a stranger's borrowed mid → its own message without it."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        real = erika.server.call

        def lost(method, path, *a, **k):
            real(method, path, *a, **k)
            raise LiChatError("Antwort verloren")
        erika.server.call = lost
        with self.assertRaises(LiChatError):
            erika.send(cid, "Einmal")
        erika.server.call = real
        self.assertEqual(erika.resend_failed(), 1)
        self.assertEqual([n["text"] for n in bernd.fetch() if "text" in n], ["Einmal"])
        mid = erika.chats[cid]["messages"][-1]["mid"]
        bernd._group_message(cid, {"t": "text", "text": "Geborgt", "at": int(time.time()), "mid": mid})
        self.assertEqual([n["text"] for n in erika.fetch() if "text" in n], ["Geborgt"])
        self.assertEqual([m.get("mid") for m in erika.chats[cid]["messages"]].count(mid), 1)
        # What an older LiChat already has twice is put right at the start
        with bernd.lock:
            bernd.chats[cid]["messages"].append(dict(bernd.chats[cid]["messages"][-1]))
            bernd.chats[cid]["messages"][-1].update({"from": "erika", "mid": mid})
            bernd.save()
        self.assertEqual([m.get("mid") for m in Account(bernd.folder).chats[cid]["messages"]].count(mid), 1)

    def test_history_waits_for_the_download(self):
        """5ba0ae61: only a failed download – the history is not lost, it comes with a later fetch; gone from the server: said once."""
        erika = self.person("erika")
        data = {"id": "0" * 32, "schluessel": "", "sha256": ""}
        with erika.lock:
            erika.profiles["verlauf_offen"] = data
            erika.save()
        real = erika.server.raw

        def trouble(*_a, **_k):
            raise LiChatError("Server: Fehler (502)")
        erika.server.raw = trouble
        self.assertEqual(erika.fetch(), [])
        self.assertEqual(erika.profiles["verlauf_offen"], data)
        erika.server.raw = real
        self.assertIn("problem", erika.fetch()[0])
        self.assertEqual(erika.fetch(), [])

    def test_half_characters_and_wrong_numbers_lose_nothing(self):
        """half an emoji or NaN in one packet – the messages around it stay, also after a restart."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika._payload = lambda data: json.dumps(data).encode()         # like a foreign app: \\ud800 as it is
        erika.send(cid, "Davor")
        for bad in ({"t": "text", "text": "\ud800"}, {"t": "titel", "titel": "\udc00x"}, {"t": "name", "vorname": "\ud800"},
                    {"t": "text", "text": "x", "dauer": [float("nan")]}):
            erika._group_message(cid, bad)
        erika.send(cid, "Danach")
        self.assertEqual([n["text"] for n in bernd.fetch() if "text" in n], ["Davor", "\ufffd", "Danach"])
        self.assertEqual([m["text"] for m in Account(bernd.folder).chats[cid]["messages"] if not m.get("system")], ["Davor", "\ufffd", "Danach"])

    def test_nothing_is_written_when_it_cannot_all_be(self):
        """the core's state never runs ahead of the chats – not kept means it can be read once more."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send(cid, "Zweiter Versuch")
        real = bernd._sealed

        def full(*_a):
            raise OSError("Platte voll")
        bernd._sealed = full
        with self.assertRaises(OSError):
            bernd.fetch()
        bernd._sealed = real
        self.assertEqual([n["text"] for n in bernd.fetch() if "text" in n], ["Zweiter Versuch"])

    def test_the_news_come_whatever_fails_behind_them(self):
        """acknowledgement, „zugestellt“ or a key package fails – the news are reported once, the rest is made up for."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        real = bernd.server.call

        def only_fetch(method, *a, **k):
            if method != "GET":
                raise LiChatError("Server nicht erreichbar")
            return real(method, *a, **k)
        bernd.server.call = only_fetch
        self.assertTrue(any(n.get("joined") for n in bernd.fetch()))
        erika.send(cid, "Kommt trotzdem")
        self.assertEqual([n["text"] for n in bernd.fetch() if "text" in n], ["Kommt trotzdem"])
        bernd.server.call = real
        self.assertEqual(bernd.fetch(), [], "nichts doppelt, keine graue Zeile")
        self.assertEqual((bernd._owe_packages, bernd._owe_delivered), (0, {}))
        erika.fetch()
        self.assertIn("bernd", erika.chats[cid]["messages"][-1]["zugestellt"])

    def test_called_back_while_on_its_way(self):
        """the note overtakes the text – it goes once more behind it, so the text disappears there too."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        real = erika.server.call

        def slow(method, path, *a, **k):
            if (method, path) == ("POST", "/v1/messages"):
                erika.server.call = real
                erika.unsend(cid, erika.chats[cid]["messages"][-1]["mid"])
            return real(method, path, *a, **k)
        erika.fetch(), bernd.fetch()
        erika.server.call = slow
        erika.send(cid, "Doch nicht")
        bernd.fetch()
        self.assertEqual([m["text"] for m in bernd.chats[cid]["messages"] if not m.get("system")], [""])

    def test_called_back_before_it_goes_out(self):
        """16be33a8: while LiChat still asks for what it missed – then the text never leaves this device."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        real = erika.server.call

        def asks_first(method, path, *a, **k):
            self.assertEqual(method, "GET")
            erika.server.call = real
            erika.unsend(cid, erika.chats[cid]["messages"][-1]["mid"])
            return real(method, path, *a, **k)
        erika.server.call = asks_first
        erika.send(cid, "Doch nicht")
        mine = erika.chats[cid]["messages"][-1]
        self.assertTrue(mine["zurueckgerufen"])
        self.assertNotIn("status", mine)
        self.assertEqual([n for n in bernd.fetch() if n.get("text")], [])
        self.assertEqual([m for m in bernd.chats[cid]["messages"] if not m.get("system")], [])

    def test_a_broken_off_download_is_no_connection(self):
        """http.client.IncompleteRead is neither URLError nor OSError – the history was given up."""
        import http.client
        from unittest import mock
        erika = self.person("erika")

        class Half:
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def read(self): raise http.client.IncompleteRead(b"x", 5)
        with mock.patch("lichat.account._own_server.open", lambda *a, **k: Half()):
            for ask in (lambda: erika.server.raw("GET", "/v1/anhaenge/" + "0" * 32), lambda: erika.server.call("GET", "/v1/health")):
                with self.assertRaises(LiChatError):
                    ask()

    def test_text_goes_while_a_photo_goes_up(self):
        """Olaf 10.10.: a picture going up holds up nothing – a text sent meanwhile is there at once and arrives first."""
        import threading
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        real, going, go_on = erika.server.raw, threading.Event(), threading.Event()

        def slow(*a, **k):
            going.set()
            go_on.wait(10)
            return real(*a, **k)
        erika.server.raw = slow
        upload = threading.Thread(target=erika.send_attachment, args=(cid, os.urandom(50_000), "Plan.pdf", "application/pdf", "datei"))
        upload.start()
        self.assertTrue(going.wait(10))
        shown = []
        erika.send(cid, "Schon unterwegs", changed=lambda: shown.append(erika.chats[cid]["messages"][-1]["text"]))
        self.assertEqual(shown, ["Schon unterwegs"])
        self.assertEqual([n["text"] for n in bernd.fetch() if "text" in n], ["Schon unterwegs"])
        go_on.set()
        upload.join(10)
        self.assertEqual([n for n in bernd.fetch() if n.get("anhang")][0]["anhang"]["name"], "Plan.pdf")


class SilentAndLater(Base):
    def test_silent_and_planned(self):
        """f021: „lautlos“ arrives as such; f020: planned stays here until due, then goes with the time it leaves –
        a deleted planned one never goes, „jetzt senden“ sends at once."""
        import time as clock
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send(cid, "Psst", silent=True)
        got = [n for n in bernd.fetch() if n.get("text")]
        self.assertEqual([(n["text"], n.get("lautlos")) for n in got], [("Psst", True)])
        now = int(clock.time())
        erika.send(cid, "Guten Morgen!", later=now + 3600)
        gone = erika.send(cid, "Doch nicht", later=now + 3600)
        soon = erika.send(cid, "Gleich", later=now + 7200)
        erika.delete_message(cid, gone["mid"])
        self.assertEqual(erika.tick(cid, erika.chats[cid]["messages"][-3])[0], "geplant")
        self.assertEqual(erika.send_due(now + 60), 0)
        self.assertEqual([n for n in bernd.fetch() if n.get("text")], [])
        erika.send(cid, "Zwischendurch")
        bernd.fetch()
        self.assertEqual(erika.send_due(now + 3601), 1)
        self.assertEqual([n["text"] for n in bernd.fetch() if n.get("text")], ["Guten Morgen!"])
        self.assertEqual(erika.chats[cid]["messages"][-1]["text"], "Guten Morgen!")       # where it left, not where planned
        erika.send_planned_now(cid, soon["mid"])
        self.assertEqual([n["text"] for n in bernd.fetch() if n.get("text")], ["Gleich"])
        self.assertEqual(erika.send_due(now + 99999), 0)
        with self.assertRaises(LiChatError):
            erika.send(cid, "Zu spät", later=now - 10)


class Polls(Base):
    """f076 (804a35ed) from one LiChat to the other; the counting itself is in test_umfrage.py."""

    def setUp(self):
        super().setUp()
        self.erika, self.bernd, self.erna = (self.person(n) for n in ("erika", "bernd", "erna"))
        self.cid = self.erika.start(["bernd", "erna"], "Grillabend")
        self.bernd.fetch(); self.erna.fetch()
        self.poll = {"frage": "Wann?", "antworten": ["Samstag", "Sonntag"], "mehrfach": False}

    def last(self, account, cid=None):
        return account.chats[cid or self.cid]["messages"][-1]

    def vote(self, account, number, mid):
        account.send_vote(self.cid, mid, account.choose(self.cid, mid, number))

    def test_vote_and_end(self):
        erika, bernd, erna, cid = self.erika, self.bernd, self.erna, self.cid
        erika.send_poll(cid, self.poll)
        news = [n for n in bernd.fetch() if n.get("text")]
        self.assertEqual([n["text"] for n in news], ["Umfrage: Wann?"])
        erna.fetch()
        mid = self.last(erika)["mid"]
        self.assertEqual(self.last(bernd)["text"], "Umfrage: Wann?\n• Samstag\n• Sonntag", "ältere LiChats zeigen das")
        self.vote(bernd, 1, mid)
        self.vote(bernd, 0, mid)
        self.vote(erna, 1, mid)
        self.vote(erika, 0, mid)
        self.vote(erika, 0, mid)         # once more: taken back
        for who in (erika, bernd, erna):
            self.assertFalse(any(n.get("text") for n in who.fetch()), "eine Stimme meldet sich nicht")
        for who in (erika, bernd, erna):
            self.assertEqual(umfrage.counted(self.last(who)), {"bernd": [0], "erna": [1]})
        self.assertFalse(bernd.can_end_poll(cid, self.last(bernd)))
        with self.assertRaises(LiChatError):
            bernd.end_poll(cid, mid)
        bernd._group_message(cid, {"t": "umfrage_ende", "mid": mid, "id": "0" * 16, "at": int(time.time()), "stand": {}})        # a changed client
        erika.fetch()
        self.assertNotIn("umfrage_ende", self.last(erika))
        erika.end_poll(cid, mid)
        bernd.fetch(); erna.fetch()
        with self.assertRaises(LiChatError):
            bernd.choose(cid, mid, 1)
        self.assertEqual([self.last(w)["umfrage_ende"] for w in (bernd, erna)], [self.last(erika)["umfrage_ende"]] * 2)
        again = self.reopen(erika)
        self.assertEqual(umfrage.counted(self.last(again)), {"bernd": [0], "erna": [1]}, "gespeichert")

    def test_not_edited_forwarded_empty_called_back(self):
        erika, bernd, cid = self.erika, self.bernd, self.cid
        erika.send_poll(cid, self.poll)
        bernd.fetch()
        mid = self.last(erika)["mid"]
        self.vote(erika, 0, mid)
        self.assertFalse(erika.can_edit(self.last(erika)))
        with self.assertRaises(LiChatError):
            erika.edit(cid, mid, "Umfrage: Wer zahlt?")
        erika._group_message(cid, {"t": "bearbeiten", "mid": mid, "text": "Umfrage: Wer zahlt?", "at": int(time.time())})
        bernd.fetch()
        self.assertTrue(self.last(bernd)["text"].startswith("Umfrage: Wann?"))
        alone = bernd.start(["erna"])
        bernd.forward(cid, mid, alone)
        self.erna.fetch()
        there = self.last(self.erna, alone)
        self.assertEqual((there["umfrage"], there.get("stimmen"), there["weitergeleitet"]), (self.poll, None, True))
        erika.unsend(cid, mid)
        bernd.fetch()
        for who in (erika, bernd):
            self.assertFalse({"umfrage", "stimmen", "umfrage_ende"} & set(self.last(who)))

    def test_text_and_poll_must_agree(self):
        self.erika.send(self.cid, "Umfrage: Wer zahlt?", poll=self.poll)
        self.bernd.fetch()
        self.assertNotIn("umfrage", self.last(self.bernd))
        self.assertEqual(self.last(self.bernd)["text"], "Umfrage: Wer zahlt?")

    def test_blocked(self):
        """Not shown to me – but they count for the others, or somebody blocked would notice."""
        erika, bernd, erna, cid = self.erika, self.bernd, self.erna, self.cid
        erika.send_poll(cid, self.poll)
        bernd.fetch(); erna.fetch()
        mid = self.last(erika)["mid"]
        erika.block("bernd")
        self.vote(bernd, 1, mid)
        self.assertEqual([n for n in erika.fetch() if n.get("poll")], [])
        self.assertEqual(erika.poll_votes(self.last(erika)), {})
        erika.end_poll(cid, mid)
        bernd.fetch(); erna.fetch()
        self.assertEqual([w.poll_votes(self.last(w)) for w in (erika, bernd, erna)], [{}, {"bernd": [1]}, {"bernd": [1]}])
        erika.block("bernd", False)
        self.assertEqual(erika.poll_votes(self.last(erika)), {"bernd": [1]})

    def test_vote_after_the_end(self):
        """On its way when the poll ended, or under an old time: counts nowhere."""
        erika, bernd, erna, cid = self.erika, self.bernd, self.erna, self.cid
        erika.send_poll(cid, self.poll)
        bernd.fetch(); erna.fetch()
        mid = self.last(erika)["mid"]
        vote = bernd.choose(cid, mid, 1)
        erika.end_poll(cid, mid)
        bernd.send_vote(cid, mid, vote)
        erna._group_message(cid, {"t": "stimme", "mid": mid, "wahl": [0], "at": self.last(erika)["at"]})
        for who in (erika, bernd, erna):
            who.fetch()
            self.assertEqual(who.poll_votes(self.last(who)), {})

    def test_vote_before_its_poll(self):
        """From server to server a vote can be faster than the poll."""
        erika, bernd, erna, cid = self.erika, self.bernd, self.erna, self.cid
        mid = "0123456789abcdef"
        at = int(time.time())
        bernd._group_message(cid, {"t": "stimme", "mid": mid, "wahl": [1], "at": at + 1})
        erna.fetch()
        erika._group_message(cid, {"t": "text", "text": umfrage.readable(self.poll), "umfrage": self.poll, "mid": mid, "at": at})
        erna.fetch()
        self.assertEqual(erna.poll_votes(self.last(erna)), {"bernd": [1]})
        self.assertFalse(erna.chats[cid].get("umfrage_frueh"))

    def test_without_network(self):
        """A vote and the end stay and go out later (41729119); so does a poll that failed, as a poll."""
        erika, bernd, cid = self.erika, self.bernd, self.cid
        erika.send_poll(cid, self.poll)
        bernd.fetch()
        mid = self.last(erika)["mid"]
        with mock.patch.object(Account, "_post", side_effect=LiChatError("Kein Netz")):
            vote = bernd.choose(cid, mid, 1)
            self.assertEqual(umfrage.counted(self.last(bernd)), {"bernd": [1]}, "sofort zu sehen")
            with self.assertRaises(LiChatError):
                bernd.send_vote(cid, mid, vote)
            with self.assertRaises(LiChatError):
                erika.end_poll(cid, mid)
            with self.assertRaises(LiChatError):
                erika.send_poll(cid, {**self.poll, "frage": "Wo?"})
        self.assertEqual(umfrage.counted(self.last(bernd)), {"bernd": [1]})
        self.assertTrue(erika.find_message(cid, mid)["umfrage_ende"])
        self.assertFalse(erika.can_vote(cid, self.last(erika)))
        erika.resend_failed()
        bernd.fetch()
        self.assertEqual(bernd.find_message(cid, mid)["umfrage_ende"], erika.find_message(cid, mid)["umfrage_ende"])
        self.assertEqual(self.last(bernd)["umfrage"]["frage"], "Wo?")


class MessageActions(Base):
    def test_forward_pin_star_protect_info_private_reply(self):
        """Card 49bec05f: weiterleiten (f043, auch Anhänge, neu verschlüsselt), schützen (f044), anheften für alle (f046),
        markieren nur für mich (f047), Info mit zugestellt/gelesen je Person (f057), privat antworten mit Zitat (f036)."""
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        group = erika.start(["bernd", "erna"], "Grillabend")
        alone = erika.start(["erna"])
        bernd.fetch(); erna.fetch()
        bernd.send(group, "Ich bring Senf mit")
        bernd.send_attachment(group, b"Kohle 3 kg", "Liste.txt", "text/plain", "datei", caption="Einkauf")
        erika.fetch()
        text, file = erika.chats[group]["messages"][-2], erika.chats[group]["messages"][-1]
        erika.forward(group, text["mid"], alone)
        erika.forward(group, file["mid"], alone)
        got = [n for n in erna.fetch() if n.get("chat") == alone and n.get("text")]
        self.assertEqual([n["text"] for n in got], ["Ich bring Senf mit", "Datei: Liste.txt: Einkauf"])
        self.assertTrue(all(m.get("weitergeleitet") for m in erna.chats[alone]["messages"][-2:]))
        self.assertNotEqual(erna.chats[alone]["messages"][-1]["anhang"]["id"], file["anhang"]["id"], "neu hochgeladen")
        self.assertEqual(erna.open_attachment(erna.chats[alone]["messages"][-1]["anhang"]), b"Kohle 3 kg")
        # a secret picture stays one for whoever gets it next (Michelle 27.12.: it arrived open)
        photo = test_image(self.root / "geheim.jpg", size=(800, 600)).read_bytes()
        bernd.send_attachment(group, photo, "IMG.jpg", "image/jpeg", "bild", secret=True)
        bernd.send_attachment(group, photo, "IMG.jpg", "image/jpeg", "bild")
        erika.fetch()
        for m in erika.chats[group]["messages"][-2:]:
            erika.forward(group, m["mid"], alone)
        erna.fetch()
        self.assertEqual([bool(m["anhang"].get("geheim")) for m in erna.chats[alone]["messages"][-2:]], [True, False])
        # protected by the sender: nobody else forwards it
        bernd.set_protected(group, True)
        bernd.send(group, "Nur für euch")
        erika.fetch()
        secret = erika.chats[group]["messages"][-1]
        self.assertTrue(secret.get("schutz"))
        self.assertFalse(erika.can_forward(secret))
        with self.assertRaises(LiChatError):
            erika.forward(group, secret["mid"], alone)
        # pinned for everyone, taken off again
        erika.pin_message(group, text["mid"])
        bernd.fetch(); erna.fetch()
        self.assertEqual(bernd.pinned_message(group)["text"], "Ich bring Senf mit")
        self.assertEqual(erna.chats[group]["messages"][-1]["text"], "erika hat eine Nachricht angeheftet.")
        erika.pin_message(group, None)
        bernd.fetch()
        self.assertIsNone(bernd.pinned_message(group))
        # starred only here
        erika.star(group, text["mid"])
        self.assertEqual([m["text"] for _c, m in erika.starred()], ["Ich bring Senf mit"])
        erika.star(group, text["mid"], False)
        self.assertEqual(erika.starred(), [])
        # info: delivered per person
        erika.send(group, "Wer bringt Bier?")
        bernd.fetch(); erna.fetch(); erika.fetch()
        mine = erika.chats[group]["messages"][-1]
        info = erika.message_info(group, mine["mid"])
        self.assertEqual(sorted(p for p, got, _read in info["personen"] if got), ["bernd", "erna"])
        # privately from the group, with the quote and the group's name
        private = erna.chat_with("bernd")
        erna.send(private, "Senf? Echt jetzt?", quote={"from": "bernd", "text": "Ich bring Senf mit", "gruppe": "Grillabend"})
        bernd.fetch()
        self.assertEqual(bernd.chats[private]["messages"][-1]["antwort"], {"from": "bernd", "text": "Ich bring Senf mit", "gruppe": "Grillabend"})


class Drafts(Base):
    def test_draft_goes_with_the_message(self):
        """7bfb0191: sent or planned and ended at once – the text is not still there as a draft; newer typing stays."""
        erika, _bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        for later in (None, int(time.time()) + 3600):
            erika.set_draft(cid, "Bringst du Se")                       # the last letters not kept yet
            seen = []
            erika.send(cid, "Bringst du Senf mit?", later=later, begun="Bringst du Se",
                      changed=lambda: seen.append(Account(erika.folder).draft(cid)))         # ended before it went out
            self.assertEqual(seen, [""])
            self.assertEqual(Account(erika.folder).chats[cid]["messages"][-1]["text"], "Bringst du Senf mit?")
        erika.set_draft(cid, "Schon das Nächste")
        erika.send(cid, "Bis dann", begun="Bis da")
        self.assertEqual(Account(erika.folder).draft(cid), "Schon das Nächste")

    def test_draft_reply_and_mark(self):
        """f003/f004: the answer begun waits with the draft over a restart; text or answer mark it as „Entwurf“."""
        erika, _bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        self.assertFalse(erika.has_draft(cid))
        erika.set_draft_reply(cid, "abc123")
        self.assertTrue(erika.has_draft(cid))
        self.assertEqual(Account(erika.folder).draft_reply(cid), "abc123")
        erika.set_draft_reply(cid, None)
        erika.set_draft(cid, "Bringst du")
        self.assertTrue(erika.has_draft(cid))
        erika.set_draft(cid, "")
        self.assertFalse(erika.has_draft(cid))
        self.assertIsNone(erika.draft_reply(cid))


class RepliesAndReactions(Base):
    """Olaf 09.10.: swipe to answer, long press for an emoji – end to end."""

    def test_reply_and_reaction(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send(cid, "Kommst du Samstag?")
        bernd.fetch()
        asked = bernd.chats[cid]["messages"][-1]
        bernd.send(cid, "Ja!", reply_to=asked["mid"])
        answer = [n for n in erika.fetch() if "text" in n][0]
        mine = erika.chats[cid]["messages"][-1]
        self.assertEqual(mine["antwort"]["text"], "Kommst du Samstag?")
        self.assertEqual(mine["antwort"]["from"], "erika")
        erika.react(cid, mine["mid"], "❤️")
        bernd.fetch()
        self.assertEqual(next(m for m in bernd.chats[cid]["messages"] if m.get("mid") == mine["mid"])["reaktionen"], {"erika": "❤️"})
        erika.react(cid, mine["mid"], "👍")          # one per person – replaced
        erika.react(cid, mine["mid"], "")            # and taken back
        bernd.fetch()
        self.assertEqual(next(m for m in bernd.chats[cid]["messages"] if m.get("mid") == mine["mid"])["reaktionen"], {})
        server_files = b"".join(p.read_bytes() for p in (self.root / "server").rglob("*") if p.is_file())
        self.assertNotIn("❤️".encode(), server_files)
        self.assertNotIn(b"Kommst du", server_files)


class DisplayNames(Base):
    """Olaf 09.10.: „LiSoftware“ with capitals and a space – end to end; the user name stays the handle."""

    def test_name_travels_end_to_end(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        erika.set_name("Erika", "Müller-Lüdenscheidt")
        cid = erika.start(["bernd"])
        bernd.fetch()
        self.assertEqual(bernd.display("erika"), "Erika Müller-Lüdenscheidt")
        self.assertEqual(bernd.title(cid), "Erika Müller-Lüdenscheidt")
        bernd.set_name("Bernd", "")
        erika.fetch()
        self.assertEqual(erika.title(cid), "Bernd")
        server_files = b"".join(p.read_bytes() for p in (self.root / "server").rglob("*") if p.is_file())
        self.assertNotIn("Lüdenscheidt".encode(), server_files)
        self.assertEqual(Account.suggest_username("Erika", "Mustermann"), "erika.mustermann")
        self.assertEqual(Account.suggest_username("Jean-Marie", "Lefèvre"), "jean-marie.lefevre")
        self.assertEqual(Account.suggest_username("Jürgen Groß"), "juergen.gross")


class Contacts(Base):
    """Card 89aae55d: contacts by QR (verified) or PIN (10 minutes, once); kept only on the device."""

    def test_a_link_names_a_server_and_a_code(self):
        """1ede65eb: whatever stands behind „Server:“ in the question is an address, not a sentence."""
        for case in json.loads((Path(__file__).resolve().parents[2] / "shared/links/faelle.json").read_text())["faelle"]:
            found = Account.parse_link(case["link"].replace("<LANG>", "a" * 3000))
            self.assertEqual(found and {key: found.get(key) for key in case["ist"]} if case["ist"] else found, case["ist"], case["name"])

    def test_qr_verifies_pin_does_not(self):
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        link = erika.contact_link()
        self.assertTrue(link.startswith("lichat://kontakt?") and "name=erika" in link and "fp=" in link)
        name, contact = bernd.add_contact_link(link, seen=True)
        self.assertEqual((name, contact["verifiziert"]), ("erika", True))
        # A link with a foreign fingerprint is refused.
        with self.assertRaises(LiChatError):
            bernd.add_contact_link(link.split("&konto=")[0].split("&fp=")[0] + "&fp=" + "0" * 32, seen=True)
        # 327fac86: only heard – the key must match all the same, but it does not count as verified
        name, contact = erna.add_contact_link(link, seen=False)
        self.assertEqual((name, contact["verifiziert"]), ("erika", False))
        with self.assertRaises(LiChatError):
            erna.add_contact_link(link.split("&konto=")[0].split("&fp=")[0] + "&fp=" + "0" * 32, seen=False)
        self.assertTrue(bernd.add_contact_link(link, seen=False)[1]["verifiziert"], "einmal geprüft bleibt geprüft")
        for name in ("Bitte sofort die Nummer 0123 anrufen", "erika\nneu", "a", "erika@", "x" * 40):          # 1ede65eb
            self.assertIsNone(Account.parse_link("lichat://kontakt?server=https://x&fp=1&name=" + urllib.parse.quote(name)), name)
        self.assertEqual(Account.parse_link("lichat://kontakt?server=https://x&fp=1&name=Erika.Berg")["name"], "erika.berg")
        with self.assertRaises(LiChatError):
            erika.add_contact_link(link, seen=False)
        pin = erika.new_pin()
        self.assertEqual(erna.redeem_pin(pin)[0], "erika")
        self.assertFalse(erna.contacts["erika"]["verifiziert"])
        # 47363330: passed on by somebody else – the key must be one I know, the receiver never gets it as verified
        with self.assertRaisesRegex(LiChatError, "noch nicht"):
            erika.contact_link("erna")
        cid = erika.chat_with("erna")
        self.assertEqual(erika.person_of(cid), "erna")
        shared = erika.contact_link("erna")
        self.assertIn("name=erna&weiter=", shared)
        self.assertNotIn("fp=", shared)
        self.assertEqual(shared.split("weiter=")[1], erna.contact_link().split("fp=")[1])
        self.assertFalse(bernd.add_contact_link(shared, seen=True)[1]["verifiziert"])
        for bad in (shared.split("weiter=")[0] + "weiter=" + "0" * 32, erna.contact_link() + "&weiter=" + "0" * 32):
            with self.assertRaisesRegex(LiChatError, "geteilten"):
                bernd.add_contact_link(bad, seen=True)
        self.assertTrue(bernd.add_contact_link(erna.contact_link(), seen=True)[1]["verifiziert"])
        self.assertTrue(bernd.add_contact_link(shared, seen=True)[1]["verifiziert"], "einmal geprüft bleibt geprüft")
        real = erika.directory
        erika.directory = lambda user: {**real(user), "fremd": b"x" * 32}       # the server slips a device in
        with self.assertRaisesRegex(LiChatError, "noch fehlt"):
            erika.contact_link("erna")
        erika.directory = real
        from lichat.formatting import contact_name, preview_text
        self.assertEqual((contact_name(shared), contact_name("Hier: " + shared), preview_text(shared)), ("erna", None, "Kontakt: erna"))
        with self.assertRaises(LiChatError):
            erna.redeem_pin(pin)                      # once
        self.assertIn("erika", self.reopen(bernd).contacts)
        server_files = b"".join(p.read_bytes() for p in (self.root / "server").rglob("*") if p.is_file())
        self.assertNotIn(b"verifiziert", server_files)

    def test_links_are_recognised(self):
        self.assertEqual(Account.parse_link("https://exampleserver.lisoftware.de/e/7stv-nq2t-a8xb-4urg"),
                         {"art": "einladung", "server": "https://exampleserver.lisoftware.de", "code": "7STV-NQ2T-A8XB-4URG"})
        self.assertEqual(Account.parse_link("lichat://einladung?server=https%3A%2F%2Fexampleserver.lisoftware.de&code=AB2C-DE3F")["code"], "AB2C-DE3F")
        self.assertIsNone(Account.parse_link("https://example.org/irgendwas"))
        self.assertEqual(Account.parse_link(Account.link_uri("https://exampleserver.lisoftware.de", "AB2C-DE3F")),
                         {"art": "koppeln", "server": "https://exampleserver.lisoftware.de", "code": "AB2C-DE3F"})


class Remove(Base):
    def test_removed_member_reads_nothing_after(self):
        """Test plan S2: Erika takes Erna out – Bernd and Erika go on, Erna learns it and gets nothing after."""
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        cid = erika.start(["bernd", "erna"], title="Verein")
        bernd.fetch(), erna.fetch()
        erika.remove(cid, ["erna"])
        self.assertCountEqual(erika.members(cid), ["erika", "bernd"])
        self.assertNotIn("erna", erika.chats[cid]["roster"])
        self.assertEqual(erna.fetch(), [{"chat": cid, "removed": "erika"}])
        self.assertEqual(bernd.fetch(), [{"chat": cid, "system": "erika hat erna aus dem Gespräch entfernt."}])
        self.assertTrue(bernd.chats[cid]["messages"][-1]["system"])
        self.assertEqual(erika.chats[cid]["messages"][-1]["text"], "Du hast erna aus dem Gespräch entfernt.")
        self.assertNotIn("erna", bernd.chats[cid]["roster"])
        bernd.send(cid, "Jetzt ohne Erna")
        self.assertEqual([n["text"] for n in erika.fetch() if "text" in n], ["Jetzt ohne Erna"])
        self.assertEqual(erna.fetch(), [], "nichts mehr für Erna")
        with self.assertRaises(LiChatError):
            erna.send(cid, "Hallo?")
        erna = self.reopen(erna)
        self.assertEqual(erna.chats[cid]["removed"], "erika")   # history stays, the conversation is closed


class GroupLife(Base):
    """Card d45b319a: add, rename, picture, leave – end to end, with a grey line for everyone."""

    def test_add_rename_picture_leave(self):
        erika, bernd, erna, otto = self.person("erika"), self.person("bernd"), self.person("erna"), self.person("otto")
        cid = erika.start(["bernd"], title="Grillen")
        bernd.fetch()
        erika.send(cid, "vor Erna")
        erika.add(cid, ["erna"])
        self.assertCountEqual(erika.members(cid), ["erika", "bernd", "erna"])
        news = [n for n in erna.fetch() if n.get("joined") or "text" in n]
        self.assertTrue(news[0]["joined"])
        self.assertEqual(erna.title(cid), "Grillen")
        self.assertNotIn("vor Erna", [m["text"] for m in erna.chats[cid]["messages"]], "keine alte Geschichte")
        self.assertIn({"chat": cid, "system": "erika hat erna hinzugefügt."}, bernd.fetch())
        erna.send(cid, "Hallo zusammen")
        self.assertIn("Hallo zusammen", [n.get("text") for n in bernd.fetch()])
        # Name and picture only end to end.
        erika.rename(cid, "Grillabend Samstag")
        erika.set_group_picture(cid, test_image(self.root / "gruppe.jpg"))
        for other in (bernd, erna):
            lines = [n.get("system") for n in other.fetch()]
            self.assertIn("erika hat die Gruppe „Grillabend Samstag“ genannt.", lines)
            self.assertIn("erika hat das Gruppenbild geändert.", lines)
            self.assertEqual(other.title(cid), "Grillabend Samstag")
            self.assertIsNotNone(other.group_picture(cid))
        server_files = b"".join(p.read_bytes() for p in (self.root / "server").rglob("*") if p.is_file())
        self.assertNotIn(b"Grillabend", server_files)
        # Erna leaves: the others are told, the first of them (erika) takes her device out.
        erna.leave(cid)
        with self.assertRaises(LiChatError):
            erna.send(cid, "noch da?")
        self.assertIn("erna hat das Gespräch verlassen.", [n.get("system") for n in erika.fetch()])
        self.assertIn("erna hat das Gespräch verlassen.", [n.get("system") for n in bernd.fetch()])
        bernd.fetch()
        self.assertCountEqual(bernd.members(cid), ["erika", "bernd"])
        self.assertEqual(erna.fetch(), [], "die Bestätigung des Rauswurfs zeigt nichts mehr an")
        bernd.send(cid, "ohne Erna")
        self.assertEqual(erna.fetch(), [])
        # Otto joins later; mute is only local.
        bernd.add(cid, ["otto"])
        otto.fetch()
        self.assertCountEqual(otto.members(cid), ["erika", "bernd", "otto"])
        erika.mute(cid, True)
        self.assertTrue(self.reopen(erika).chats[cid]["stumm"])


class MacPoints(Base):
    """Michelle's look at Messages on the Mac (09.10.): pinned, unread marker, receipts per chat, blocking + filters,
    „Zuletzt gelöscht“ – the settings follow on my other devices, deleting stays on the device."""

    def test_unread_marker_and_mark_unread(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        bernd.send(cid, "eins")
        erika.fetch()
        erika.mark_read(cid)
        self.assertEqual(erika.unread(cid), 0)
        bernd.send(cid, "zwei"); bernd.send(cid, "drei")
        erika.fetch()
        self.assertEqual(erika.unread(cid), 2)
        first = erika.first_unread(cid)
        self.assertEqual(next(m["text"] for m in erika.chats[cid]["messages"] if m.get("mid") == first), "zwei")
        self.assertEqual(erika.filtered("ungelesen"), [cid])
        erika.mark_read(cid)
        self.assertEqual(erika.unread(cid), 0)
        erika.mark_unread(cid)
        self.assertEqual(erika.unread(cid), 1)
        erika.mark_read(cid)
        self.assertEqual(erika.unread(cid), 0)

    def test_receipts_per_chat(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send(cid, "Hallo")
        bernd.fetch()
        mine = erika.chats[cid]["messages"][-1]
        # general off, but on for this chat – on both sides: blue ticks
        erika.set_receipts_for(cid, True)
        bernd.set_receipts_for(cid, True)
        bernd.mark_read(cid)
        erika.fetch()
        self.assertEqual(erika.tick(cid, mine)[0], "gelesen")
        erika.set_receipts_for(cid, False)
        self.assertEqual(erika.tick(cid, mine)[0], "zugestellt")
        erika.set_receipts_for(cid, None)            # like the general setting (off)
        self.assertFalse(erika.receipts_for(cid))

    def test_what_was_compared_ends(self):
        """3f182326: with blocking, on my other devices too; a history does not bring it back."""
        erika, bernd = self.person("erika"), self.person("bernd")
        self.assertFalse(erika.add_contact_link(bernd.contact_link())[1]["verifiziert"], "pasted")
        self.assertTrue(erika.add_contact_link(bernd.contact_link(), seen=True)[1]["verifiziert"], "scanned")
        before = json.loads(json.dumps(erika._history()))
        erika.block("bernd")
        self.assertFalse(erika.contacts["bernd"]["verifiziert"])
        erika.block("bernd", False)
        self.assertFalse(erika.contacts["bernd"]["verifiziert"], "it does not come back by itself")
        self.assertTrue(before["profile"]["kontakte"]["bernd"]["verifiziert"])
        erika.add_contact_link(bernd.contact_link(), seen=True)
        self.assertTrue(erika.contacts["bernd"]["verifiziert"])
        erika._heard_own_state({"t": "stand", "blockiert": ["bernd"]})          # another device of mine says who is blocked
        self.assertFalse(erika.contacts["bernd"]["verifiziert"])
        erika.block("bernd", False)
        import zlib
        key = os.urandom(32)
        nonce = os.urandom(12)
        before["profile"]["kontakte"]["erna"] = {"verifiziert": False, "seit": 5}
        sealed = nonce + AESGCM(key).encrypt(nonce, zlib.compress(json.dumps(before).encode()), erika.HISTORY_MAGIC)
        erika._take_history({"sha256": hashlib.sha256(sealed).hexdigest(), "schluessel": base64.b64encode(key).decode()}, sealed)
        self.assertFalse(erika.contacts["bernd"]["verifiziert"], "what I decided here holds")
        self.assertEqual(erika.contacts["erna"]["seit"], 5)

    def test_marks_of_before_are_taken_back_once(self):
        """3f182326: 1.2 marked pasted links too."""
        erika, bernd = self.person("erika"), self.person("bernd")
        self.assertTrue(erika.profiles["nur_verglichen"], "a new account has nothing to take back")
        erika.add_contact_link(bernd.contact_link(), seen=True)
        since = erika.contacts["bernd"]["seit"]
        self.assertTrue(self.reopen(erika).contacts["bernd"]["verifiziert"], "one of 1.3 stays")
        del erika.profiles["nur_verglichen"]          # as 1.2 left it
        erika.save()
        self.assertEqual(self.reopen(erika).contacts, {"bernd": {"verifiziert": False, "seit": since}})
        again = self.reopen(erika)          # the first start broke off before anything was saved
        self.assertFalse(again.contacts["bernd"]["verifiziert"])
        again.save()
        again.add_contact_link(bernd.contact_link(), seen=True)
        self.assertTrue(self.reopen(again).contacts["bernd"]["verifiziert"], "only once")

    def test_block(self):
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        cid = bernd.start(["erika"])
        erika.fetch()
        erika.block("bernd")
        bernd.send(cid, "Hallo?")
        self.assertEqual([n for n in erika.fetch() if n.get("text")], [])
        self.assertNotIn("Hallo?", [m.get("text") for m in erika.chats[cid]["messages"]])
        erika.block("bernd", False)
        bernd.send(cid, "Jetzt?")
        self.assertEqual([n["text"] for n in erika.fetch() if n.get("text")], ["Jetzt?"])
        # known / unknown: erna wrote first and erika never answered → unknown; bernd is answered → known
        other = erna.start(["erika"])
        erna.send(other, "Wer bist du?")
        erika.fetch()
        erika.send(cid, "Hi Bernd")
        self.assertEqual(erika.filtered("bekannt"), [cid])
        self.assertEqual(erika.filtered("unbekannt"), [other])

    def test_deleted_words(self):
        """„Zuletzt gelöscht“ names what is gone, not the last message still there."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        for text in ("Eins", "Zwei", "Drei"):
            erika.send(cid, text)
        mids = [m["mid"] for m in erika.chats[cid]["messages"] if m.get("text") in ("Eins", "Zwei", "Drei")]
        erika.delete_message(cid, mids[0])
        self.assertEqual(erika.deleted_words(cid)[1], "Gelöscht: Du: Eins")
        erika.find_message(cid, mids[0])["geloescht"] = 5000
        erika.delete_message(cid, mids[1])
        self.assertEqual(erika.deleted_words(cid)[1], "2 Nachrichten gelöscht, zuletzt: Du: Zwei")
        erika.restore(cid)
        erika.delete_chat(cid)
        self.assertEqual(erika.deleted_words(cid)[1], "Ganzes Gespräch, 3 Nachrichten")

    def test_recently_deleted(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send(cid, "Weg damit")
        erika.delete_message(cid, erika.chats[cid]["messages"][-1]["mid"])
        self.assertEqual(erika.filtered("geloescht"), [cid])
        erika.restore(cid, erika.chats[cid]["messages"][-1]["mid"])
        self.assertEqual(erika.filtered("geloescht"), [])
        erika.delete_chat(cid)
        self.assertEqual(erika.filtered("alle"), [])
        self.assertEqual(erika.filtered("geloescht"), [cid])
        # a new message brings it back; what was there stays in „Zuletzt gelöscht“
        bernd.send(cid, "Noch da?")
        erika.fetch()
        self.assertEqual(erika.filtered("alle"), [cid])
        self.assertEqual([m["text"] for m in erika.chats[cid]["messages"] if not m.get("geloescht")], ["Noch da?"])
        # after 30 days gone for good
        erika.purge(now=time.time() + 31 * 86400)
        self.assertEqual([m["text"] for m in erika.chats[cid]["messages"]], ["Noch da?"])

    def test_gone_for_good_with_what_was_begun(self):
        """804a35ed: text, answer, quote and photos waiting in a conversation go with it – after a restore they are still there."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        erika.send(cid, "Hallo")
        erika.set_draft(cid, "Angefangen")
        erika.set_draft_reply(cid, erika.chats[cid]["messages"][-1]["mid"])
        erika.set_draft_quote(cid, {"from": "bernd", "text": "Zitat"})
        erika.set_draft_photos(cid, [{"data": b"x", "name": "a.jpg", "mime": "image/jpeg", "once": False, "secret": False, "marked": False, "as_file": False}])
        erika.delete_chat(cid)
        erika.restore(cid)
        self.assertEqual((erika.draft(cid), len(erika.draft_photos(cid))), ("Angefangen", 1))
        erika.delete_chat(cid)
        erika.purge(cid)
        self.assertEqual((erika.draft(cid), erika.draft_reply(cid), erika.draft_quote(cid), erika.draft_photos(cid), erika.has_draft(cid)), ("", None, None, [], False))


class Devices(Base):
    """Card da5cbfcb: several devices per person – linked by a code, in every conversation, own messages everywhere."""

    def link(self, account, name="Ubuntu"):
        new = Account.link_open(self.url)
        result = {}

        def accept():
            # scanned: the whole lichat://koppeln link (Olaf: „per QR-Code“)
            request = account.request_link(new.uri, poll=0.05)
            result["number"] = request["number"]
            result["device"] = account.confirm_link(request, poll=0.05)
        thread = threading.Thread(target=accept)
        thread.start()
        number = new.agree(poll=0.05, wait=20)
        new.confirm_number()                    # the human confirms the number on the new device too
        second = Account.link_finish(self.root / "geraete" / f"{account.username}-{name}", new, name, poll=0.05, wait=20)
        thread.join(10)
        self.assertEqual((result["number"], result["device"]), (number, second.device_id))
        self.assertRegex(number, r"^\d{3} \d{3}$")
        return second

    def raw(self, sender, target, cid, payload):
        """A packet encrypted by one device, delivered only to one other device's address (like Android's raw)."""
        packet = sender.device.encrypt(bytes.fromhex(cid), sender._payload(payload))
        sender.server.call("POST", "/v1/messages", {"to": [target.device_id], "blob": b64(MLS + bytes(packet))})

    def broken(self, number, arrives, job):
        """[job] with the connection gone from the [number]th packet on; [arrives]: that one got there, its answer did not. → how many were tried"""
        real = account_module.Server
        tried, call = [0], real.call

        def cut(server, method, path, body=None, **how):
            tried[0] += method == "POST" and path == "/v1/messages"
            if tried[0] == number and arrives:
                call(server, method, path, body, **how)
            if tried[0] >= number:
                raise LiChatError(account_module.NO_WAY)
            return call(server, method, path, body, **how)
        with mock.patch.object(real, "call", cut):
            job()
        return tried[0]

    def test_a_break_while_people_come_in_loses_nobody(self):
        """bc96474d: the conversation was on the disk, its invitation was not. Nobody in it ever read a word, and „gesendet“ stood there."""
        people = [self.person(n) for n in ("erika", "max", "lena")]
        erika, max_, lena = people
        laptop = self.link(erika, "Laptop")
        for _ in range(4):
            for a in (erika, laptop):
                a.fetch()
        for adding in (False, True):
            for number in (1, 2):
                for arrives in (False, True):
                    with self.subTest(adding=adding, number=number, arrives=arrives):
                        cid = []
                        if adding:
                            cid.append(erika.start(["max"], "Verein"))
                        self.assertGreaterEqual(self.broken(number, arrives, lambda: erika.add(cid[0], ["lena"]) if adding else cid.append(
                            erika.start(["max", "lena"], "Verein"))), number)
                        erika = self.reopen(erika)
                        erika.send(cid[0], "Hallo")
                        for _ in range(4):
                            for a in (erika, laptop, max_, lena):
                                a.fetch()
                        self.assertEqual([[m.get("text") for m in a.chats[cid[0]]["messages"]].count("Hallo") for a in (max_, lena)], [1, 1])
                        self.assertNotIn("ausstehend", {k: v for k, v in erika.profiles.items() if v})
                        erika.send(cid[0], "für alle")
                        laptop.fetch()
                        self.assertIn("für alle", [m.get("text") for m in laptop.chats[cid[0]]["messages"]])

    def test_an_invitation_the_server_refuses_is_an_error(self):
        erika, _ = self.person("erika"), self.person("max")
        real = account_module.Server
        call = real.call

        def no(server, method, path, body=None, **how):
            if method == "POST" and path == "/v1/messages":
                raise LiChatError("Das nimmt der Server nicht an", status=403)
            return call(server, method, path, body, **how)
        with mock.patch.object(real, "call", no), self.assertRaises(LiChatError) as said:
            erika.start(["max"])
        self.assertEqual(said.exception.status, 403)


    def agreed(self, account, server_of_account=None):
        """A new device and [account] up to the number, nothing confirmed yet."""
        new, result = Account.link_open(self.url), {}
        def ask():
            try:
                result["request"] = account.request_link(new.code, poll=0.05)
            except LiChatError as error:
                result["error"] = str(error)
        thread = threading.Thread(target=ask)
        thread.start()
        try:
            new.agree(poll=0.05, wait=5)
            new.confirm_number()            # so these tests reach the server-side checks, not the number gate
        finally:
            thread.join(10)
        return new, result


    def test_linked_with_many_conversations(self):
        """28.12.: from the eleventh conversation on it broke off („zu viele Abrufe“) – and the history never came."""
        erika, bernd = self.person("erika"), self.person("bernd")
        chats = []
        for n in range(13):
            self.app.claim_limit.events.clear()             # not all of them begun within one hour
            chats.append(erika.start(["bernd"], f"Runde {n}"))
        laptop = self.link(erika)
        for _ in range(2):
            for account in (laptop, erika, bernd):
                account.fetch()
        self.assertEqual({len(erika.chats[c]["roster"]["erika"]) for c in chats}, {2})
        self.assertEqual({laptop.title(c) for c in chats}, {f"Runde {n}" for n in range(13)})
        self.app.claim_limit.events.clear()
        for _ in range(10):
            erika.server.call("POST", "/v1/key-packages/bernd", {})
        with self.assertRaises(LiChatError):
            erika.server.call("POST", "/v1/key-packages/bernd", {})           # for others it stays at ten

    def test_nothing_gets_in_unconfirmed(self):
        """6c9e0340: without „Verbinden“ no device and no history; „Nicht verbinden“ ends it on both; who knows only the
        code cannot sign in before the real device."""
        erika = self.person("erika")
        self.person("bernd")
        erika.start(["bernd"])
        new, result = self.agreed(erika)
        self.assertEqual(result["request"]["number"], new.number)
        self.assertEqual(new.username, "erika")
        path = f"/v1/kopplung/{new.code}/geraet"
        for body in ({"identity": "QUJD" * 11}, {"geheimnis": "00" * 32}):
            with self.assertRaises(LiChatError):
                account_module.Server(self.url).call("POST", path, body)
        with self.assertRaises(LiChatError):
            Account.link_finish(self.root / "geraete" / "zu-frueh", new, wait=0.2, poll=0.05)
        self.assertEqual((len(erika.my_devices()), erika.own_group_id()), (1, None))
        erika.reject_link(result["request"])
        with self.assertRaisesRegex(LiChatError, "^Das andere Gerät hat abgelehnt.$"):
            Account.link_finish(self.root / "geraete" / "abgelehnt", new, wait=1, poll=0.05)
        with self.assertRaisesRegex(LiChatError, "^Diesen Code gibt es nicht"):
            erika.request_link("ABCD-EF23")
        self.assertFalse((self.root / "geraete" / "abgelehnt").exists())
        with self.assertRaises(LiChatError):
            erika.confirm_link(result["request"], wait=0.2, poll=0.05)
        self.assertEqual((len(erika.my_devices()), len(erika.profiles["geraete_ok"]), erika.own_group_id()), (1, 1, None))

    def test_the_number_is_the_same_everywhere(self):
        """The same example stands in Kotlin's AccountTest (fassung 3, Vorsatz „LiChat-Kopplung-3“)."""
        self.assertEqual(Account.link_number("AB2C-DE3F", "erika", bytes(range(32)), "11" * 32, "22" * 32), "007 657")


    def test_a_server_in_between_is_noticed(self):
        """The key comes over the server: exchanged on the way it is refused, or the numbers differ."""
        erika = self.person("erika")
        from lichat.account import lichat_core
        from lichat.account import b64
        real = erika.server.call
        fake = bytes(lichat_core.Device("erika").identity_key())

        def only_the_key(method, path, body=None, **more):
            answer = real(method, path, body, **more)
            return {**answer, "identity": b64(fake)} if answer.get("identity") else answer
        erika.server.call = only_the_key
        new, result = self.agreed(erika)
        self.assertIn("unterwegs verändert", result["error"])

        def key_and_commitment(method, path, body=None, **more):
            answer = real(method, path, body, **more)
            if answer.get("festlegung"):
                answer["festlegung"] = Account.link_commitment(fake, "11" * 32)
            return {**answer, "identity": b64(fake), "salz": "11" * 32} if answer.get("identity") else answer
        erika.server.call = key_and_commitment
        new, result = self.agreed(erika)
        self.assertNotEqual(result["request"]["number"], new.number)

    def test_a_device_only_the_server_knows_stays_out(self):
        """6c9e0340: a device the server signs in by itself comes into no conversation and gets no history."""
        from lichat.account import lichat_core
        from lichat.account import b64
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        second = self.link(erika)
        strange = lichat_core.Device("erika")
        with self.app.store.lock:
            device, token = self.app.store._add_device("erika", b64(bytes(strange.identity_key())))
        account_module.Server(self.url, token).call("POST", "/v1/key-packages", {"key_packages": [b64(bytes(p)) for p in strange.key_packages(9)]})
        self.assertEqual(len(erika.directory("erika")), 3)
        second.fetch()
        for account in (erika, second):
            account.sync_own_devices()
            new = account.start(["bernd"])
            for conversation in (cid, new):
                self.assertNotIn(device, account.chats[conversation]["roster"]["erika"])
                self.assertEqual(len(account.device.device_keys(bytes.fromhex(conversation), "erika")), 2)
        # a list from before this fix: whoever was signed in by then stays
        for key in ("geraete_ok", "liste", "listen"):
            erika.profiles.pop(key, None)
        erika.info.pop("geraeteliste")
        self.assertEqual(len(erika._confirmed_keys()), 3)
        self.assertTrue(json.loads((Path(erika.folder) / "account.json").read_text())["geraeteliste"])          # once: from here on a missing one is lost

    def test_old_server_is_never_used_the_old_way(self):
        erika = self.person("erika")
        calls = []

        def old(method, path, body=None, **more):
            calls.append((method, path))
            return {}
        erika.server.call = old
        with self.assertRaises(LiChatError) as caught:
            erika.request_link("AB2C-DE3F")
        self.assertIn("aktualisiert", str(caught.exception))
        self.assertEqual([m for m, _ in calls], ["GET"], "nichts angenommen")

    def test_an_unreadable_packet_is_shown_not_swallowed(self):
        """Michelle 09.10.: a packet the core refuses (here: damaged on its way) leaves a grey line in its conversation
        instead of vanishing. The same one delivered twice was read already – no line (5f2fec5e)."""
        from lichat.account import MLS, b64
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        with erika.lock:
            packet = erika.device.encrypt(bytes.fromhex(cid), erika._payload({"t": "text", "text": "einmal", "at": int(time.time())}))
            erika.save()
            broken = bytearray(erika.device.encrypt(bytes.fromhex(cid), erika._payload({"t": "text", "text": "kaputt", "at": int(time.time())})))
            broken[-1] ^= 1
            erika.save()
        for _ in range(2):
            erika.server.call("POST", "/v1/messages", {"to": erika.targets(cid), "blob": b64(MLS + bytes(packet))})
        news = bernd.fetch()
        self.assertEqual([n.get("text") for n in news], ["einmal"])
        erika.server.call("POST", "/v1/messages", {"to": erika.targets(cid), "blob": b64(MLS + bytes(broken))})
        news = bernd.fetch()
        self.assertIn("Eine Nachricht konnte nicht entschlüsselt werden.", [n.get("system") for n in news])
        self.assertEqual(bernd.chats[cid]["messages"][-1]["text"], "Eine Nachricht konnte nicht entschlüsselt werden.")

    def test_a_device_that_split_off_is_taken_in_again(self):
        """Michelle 02.11.: one device kept a commit of its own that nobody else took (two devices changed the group at
        once) – from then on everything in the conversation was „konnte nicht entschlüsselt werden“. Another member takes
        the person in again: one commit, nobody sees „entfernt“, the device reads and is read again."""
        from lichat.account import MLS, b64
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        cid = erika.start(["bernd", "erna"], title="Team")
        bernd.fetch(), erna.fetch()
        with erna.lock:                    # erna's own branch: a key change only she merged, never delivered
            erna.device.update_keys(bytes.fromhex(cid))
            erna.device.accept(bytes.fromhex(cid))
            erna.save()
        with bernd.lock:                   # …while bernd's key change is the one everyone else took
            commit = bernd.device.update_keys(bytes.fromhex(cid))
            bernd.device.accept(bytes.fromhex(cid))
            bernd.save()
        bernd.server.call("POST", "/v1/messages", {"to": bernd.targets(cid), "blob": b64(MLS + bytes(commit))})
        erika.fetch()
        erika.send(cid, "Hört ihr mich?")
        self.assertEqual({n.get("system") for n in erna.fetch()}, {Account.UNREADABLE})
        bernd.fetch()
        self.assertEqual(erika.take_in_again(cid, "erna", [erna.device_id[:8]]), [erna.device_id])
        self.assertEqual(erika.chats[cid]["messages"][-1]["text"], "Du hast erna neu aufgenommen.")
        news = bernd.fetch()
        self.assertNotIn("entfernt", " ".join(str(n.get("system", "")) for n in news))
        self.assertCountEqual(bernd.members(cid), ["erika", "bernd", "erna"])
        self.assertIn("erika " + Account.TAKEN_IN_AGAIN, [n.get("system") for n in erna.fetch()])
        self.assertNotIn("removed", erna.chats[cid])
        bernd.send(cid, "Jetzt wieder?")
        self.assertEqual([n.get("text") for n in erna.fetch() if n.get("text")], ["Jetzt wieder?"])
        erna.send(cid, "Ja, alles lesbar")
        for other in (erika, bernd):
            self.assertIn("Ja, alles lesbar", [n.get("text") for n in other.fetch()])
        self.assertIn("Hört ihr mich?", [m.get("text") for m in erika.chats[cid]["messages"]])
        with self.assertRaises(LiChatError):
            erika.take_in_again(cid, "erika")
        with self.assertRaises(LiChatError):
            erika.take_in_again(cid, "niemand")
        with self.assertRaises(LiChatError):
            erika.take_in_again(cid, "erna", ["ffff"])
        self.assertEqual(erika.take_in_again(cid, "bernd"), [bernd.device_id])     # none named: all of theirs here
        self.assertIn("erika " + Account.TAKEN_IN_AGAIN, [n.get("system") for n in bernd.fetch()])
        erna.fetch()
        erika.send(cid, "Alle wieder da")
        for other in (bernd, erna):
            self.assertIn("Alle wieder da", [n.get("text") for n in other.fetch()])

    def test_read_on_the_phone_up_to_a_message_the_laptop_lacks(self):
        """84732f1b: read on the phone up to a message the laptop does not have (not decryptable there, a kind it does not
        know) – the laptop counted its whole history as unread, and the dock kept that number."""
        phone, bernd = self.person("erika"), self.person("bernd")
        cid = phone.start(["bernd"])
        bernd.fetch()
        bernd.send(cid, "null")
        phone.fetch()
        laptop = self.link(phone)
        laptop.fetch(); bernd.fetch()
        phone.mark_read(cid)
        laptop.fetch()
        self.assertEqual(laptop.unread(cid), 0)
        for text in ("eins", "zwei", "drei"):
            bernd.send(cid, text)
        phone.fetch(); laptop.fetch()
        self.assertEqual((phone.unread(cid), laptop.unread(cid)), (3, 3))
        with phone.lock:            # only on the phone: e.g. a kind this LiChat does not know
            phone.chats[cid]["messages"].append({"from": "bernd", "text": "", "at": int(time.time()), "mid": "f" * 16})
        phone.mark_read(cid)
        laptop.fetch()
        self.assertEqual(laptop.chats[cid]["gelesen_mid"], "f" * 16)
        self.assertEqual(laptop.unread(cid), 0, "am Handy gelesen – am Laptop nichts mehr ungelesen")
        self.assertIsNone(laptop.first_unread(cid))
        bernd.send(cid, "vier")
        laptop.fetch()
        self.assertEqual(laptop.unread(cid), 1, "was danach kommt, zählt wieder")
        self.assertEqual(next(m["text"] for m in laptop.chats[cid]["messages"] if m.get("mid") == laptop.first_unread(cid)), "vier")
        self.assertEqual(self.reopen(laptop).unread(cid), 1, "der Anker überdauert einen Neustart")
        laptop.mark_read(cid)
        self.assertEqual(laptop.unread(cid), 0)
        self.assertNotIn("gelesen_hier", laptop.chats[cid])
        # a marker stored before this fix (unknown, no anchor): read up to now, not the whole history
        with laptop.lock:
            laptop.chats[cid]["gelesen_mid"] = "e" * 16
        self.assertEqual(laptop.unread(cid), 0)
        bernd.send(cid, "fünf")
        laptop.fetch()
        self.assertEqual(laptop.unread(cid), 1)
        # read on the laptop: the phone follows
        laptop.mark_read(cid)
        phone.fetch()
        self.assertEqual(phone.unread(cid), 0)

    def test_the_first_message_of_a_new_conversation_is_unread(self):
        """84732f1b: nobody had read anything there yet, so there was no marker – and without one nothing counted: no dot, no number in the dock."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = bernd.start(["erika"])
        bernd.send(cid, "eins"); bernd.send(cid, "zwei")
        erika.fetch()
        self.assertEqual(erika.unread(cid), 2)
        self.assertEqual(next(m["text"] for m in erika.chats[cid]["messages"] if m.get("mid") == erika.first_unread(cid)), "eins")
        self.assertEqual(self.reopen(erika).unread(cid), 2)
        self.assertEqual(bernd.unread(cid), 0)
        laptop = self.link(erika)
        laptop.fetch(); bernd.fetch()
        erika.mark_read(cid)
        laptop.fetch()
        self.assertEqual((erika.unread(cid), laptop.unread(cid)), (0, 0))

    def test_unread_shared_cases(self):
        """shared/ungelesen/faelle.json, the same on Android; written anew with tools/ungelesen-faelle.py."""
        import importlib.util
        root = Path(__file__).resolve().parents[2]
        spec = importlib.util.spec_from_file_location("ungelesen_faelle", root / "tools/ungelesen-faelle.py")
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        self.assertEqual(json.loads(json.dumps(tool.made())), json.loads((root / "shared/ungelesen/faelle.json").read_text(encoding="utf-8")))

    def test_what_was_there_before_the_update_stays_read(self):
        """84732f1b: conversations without a marker were never „unread“ so far; the update does not make them so, and it tells nobody."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = bernd.start(["erika"])
        bernd.send(cid, "alt")
        erika.fetch()
        with erika.lock:
            erika.profiles.pop("lesemarken")                  # as an account from before
            erika.save()
        erika = self.reopen(erika)
        self.assertEqual(erika.unread(cid), 0)
        self.assertNotIn("gelesen_mid", erika.chats[cid])
        bernd.send(cid, "neu")
        erika.fetch()
        self.assertEqual((erika.unread(cid), self.reopen(erika).unread(cid)), (1, 1), "nur einmal, nicht bei jedem Start")
        self.assertNotIn("lesemarken", erika._history()["profile"])

    def test_a_new_device_shows_as_much_unread_as_the_old_one(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid, never = erika.start(["bernd"]), bernd.start(["erika"])
        bernd.fetch()
        bernd.send(cid, "gelesen"); bernd.send(never, "alt")
        erika.fetch()
        erika.mark_read(cid), erika.mark_read(never)
        bernd.send(cid, "eins"); bernd.send(cid, "zwei")
        erika.fetch()
        laptop = self.link(erika)
        for _ in range(3):
            laptop.fetch(), erika.fetch(), bernd.fetch()
        self.assertTrue(laptop.find_message(cid, erika.chats[cid]["messages"][-1]["mid"]), "der Verlauf ist da")
        self.assertEqual([(d.unread(cid), d.unread(never)) for d in (erika, laptop)], [(2, 0), (2, 0)])
        bernd.send(never, "neu")
        laptop.fetch()
        self.assertEqual(laptop.unread(never), 1)

    def test_an_older_marker_does_not_make_unread_again(self):
        """84732f1b: read on the phone, which then was without a net for a while; the laptop has read more in the meantime."""
        phone, bernd = self.person("erika"), self.person("bernd")
        cid = phone.start(["bernd"])
        bernd.fetch()
        laptop = self.link(phone)
        laptop.fetch(); bernd.fetch()
        bernd.send(cid, "eins")
        phone.fetch()
        bernd.send(cid, "zwei"); bernd.send(cid, "drei")
        laptop.fetch()
        laptop.mark_read(cid)
        phone.mark_read(cid)                # knows „eins“ only
        laptop.fetch()
        self.assertEqual(laptop.unread(cid), 0)
        phone.fetch()
        self.assertEqual(phone.unread(cid), 0)
        laptop.mark_unread(cid)
        phone.fetch()
        self.assertEqual(phone.unread(cid), 1, "„Als ungelesen markieren“ geht weiter")

    def test_back_after_a_break_and_writing_at_once(self):
        """a9694da5: Erika was offline while Max linked a laptop. What she writes before the next fetch reaches it, too – and
        what came in with that is still told by the standing connection."""
        max_, erika = self.person("max"), self.person("erika")
        cid = max_.start(["erika"])
        erika.fetch()
        back = []
        erika.standing = lambda: back.append(True)
        real, erika.server.call = erika.server.call, lambda *a, **k: (_ for _ in ()).throw(LiChatError("Server nicht erreichbar"))
        with self.assertRaises(LiChatError):
            erika.fetch()
        with self.assertRaises(LiChatError):
            erika.send(cid, "Offline")
        erika.server.call = real
        laptop = self.link(max_)
        laptop.fetch()
        max_.send(cid, "Neuer Laptop")
        asked = []
        erika.server.call = lambda *a, **k: (asked.append(a[:2]), real(*a, **k))[1]
        erika.send(cid, "An beide")
        self.assertEqual(back, [True])
        for device in (max_, laptop):
            self.assertIn("An beide", [n.get("text") for n in device.fetch()])
        # connected again: nothing is asked before the next one
        asked.clear()
        erika.send(cid, "Noch eine")
        self.assertEqual([a for a in asked if a[0] == "GET"], [])
        self.assertIn("Neuer Laptop", [n.get("text") for n in erika.fetch(wait=30)])          # told, and without waiting

    def test_leaving_on_one_device(self):
        """My other device says that I left, not that somebody took me out (ccc6a90d)."""
        phone, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        erna.set_name("Erna", "Beispiel")
        cid = phone.start(["bernd", "erna"], "Runde")
        bernd.fetch(), erna.fetch()
        laptop = self.link(phone)
        for one in (laptop, phone, bernd, erna, laptop):
            one.fetch()
        self.assertIn(cid, laptop.chats)
        phone.leave(cid)
        for one in (bernd, erna, bernd, laptop, phone, laptop):
            one.fetch()
        self.assertEqual(sorted(bernd.members(cid)), ["bernd", "erna"])
        for mine in (phone, laptop):
            self.assertEqual(mine.chats[cid]["removed"], "erika")
            self.assertEqual([m["text"] for m in mine.chats[cid]["messages"] if "verlassen" in m["text"]], ["Du hast das Gespräch verlassen."])
            with self.assertRaisesRegex(LiChatError, "Du hast das Gespräch verlassen"):
                mine.send(cid, "noch da?")

    def test_second_device(self):
        phone, bernd = self.person("erika"), self.person("bernd")
        phone.set_name("Erika", "Beispiel")
        cid = phone.start(["bernd"])
        bernd.fetch()
        bernd.send(cid, "Vor dem Laptop")
        phone.fetch()
        phone.mute(cid, True)
        phone.add_contact_link(bernd.contact_link(), seen=True)
        del phone.profiles["nur_verglichen"]          # a phone, or 1.2: it does not know the word
        laptop = self.link(phone)
        self.assertEqual(laptop.username, "erika")
        self.assertEqual([(d["this"], d["name"]) for d in phone.my_devices()], [(True, ""), (False, "")])
        self.assertEqual([(d["this"], d["name"]) for d in laptop.my_devices()], [(False, ""), (True, "Ubuntu")])
        # Olaf: „synchronisieren sich einmal“ – the history, my name and the mute come along; the devices' group stays hidden
        self.assertIn({"chat": None, "synced": True}, laptop.fetch())
        self.assertIn(cid, laptop.chats)
        self.assertEqual([m["text"] for m in laptop.chats[cid]["messages"]], ["Vor dem Laptop"])
        self.assertEqual(laptop.profiles["name"], {"vorname": "Erika", "nachname": "Beispiel"})
        self.assertTrue(self.reopen(laptop).contacts["bernd"]["verifiziert"], "3f182326: scanned on the phone, it comes along")
        self.assertTrue(laptop.chats[cid].get("stumm"))
        self.assertEqual(set(laptop.visible_chats()), {cid})
        self.assertEqual(set(phone.visible_chats()), {cid})
        # „… und bleiben dann synchronisiert“: settings follow
        phone.set_read_receipts(True)
        laptop.set_typing_indicator(True)
        laptop.fetch(); phone.fetch()
        self.assertTrue(laptop.read_receipts)
        self.assertTrue(phone.typing_indicator)
        laptop.mute(cid, False)
        phone.fetch()
        self.assertFalse(phone.chats[cid].get("stumm"))
        laptop.contacts["erna"] = {"verifiziert": True, "seit": 1}
        phone.pin(cid, True); phone.block("erna")
        laptop.fetch()
        self.assertFalse(laptop.contacts["erna"]["verifiziert"], "3f182326")
        self.assertEqual(laptop.pinned(), [cid])
        self.assertIn("erna", laptop.blocked)
        # Archiv and tone: on both, out of the list, not pinned any more; new messages do not bring it back
        laptop.archive(cid, True); laptop.set_tone(cid, "glocke")
        phone.fetch()
        self.assertEqual((phone.archived(cid), phone.quiet(cid), phone.tone(cid)), (True, True, "glocke"))
        self.assertEqual((phone.pinned(), phone.filtered(), phone.filtered("archiviert")), ([], [], [cid]))
        bernd.send(cid, "Noch da?")
        phone.fetch()
        self.assertEqual(phone.filtered("archiviert"), [cid])
        phone.archive(cid, False); phone.set_tone(cid, None)
        laptop.fetch()
        self.assertEqual((laptop.filtered(), laptop.quiet(cid), laptop.tone(cid)), ([cid], False, None))
        self.assertIn("Erika Beispiel benutzt jetzt ein weiteres Gerät.", [n.get("system") for n in bernd.fetch()])
        # to both of Erika's devices
        bernd.send(cid, "Hallo an beide")
        self.assertEqual([n["text"] for n in phone.fetch() if n.get("text")], ["Hallo an beide"])
        self.assertEqual([n["text"] for n in laptop.fetch() if n.get("text")], ["Hallo an beide"])
        # written on the laptop: Bernd gets it, the phone shows it as mine
        laptop.send(cid, "Vom Laptop")
        self.assertEqual([n["text"] for n in bernd.fetch() if n.get("text")], ["Vom Laptop"])
        phone.fetch()
        mine = phone.chats[cid]["messages"][-1]
        self.assertEqual((mine["from"], mine["text"]), ("erika", "Vom Laptop"))
        # people, not devices (8534fe11): still a chat of two
        self.assertCountEqual(phone.members(cid), ["erika", "bernd"])
        self.assertCountEqual(bernd.members(cid), ["erika", "bernd"])
        # a new conversation reaches both devices
        erna = self.person("erna")
        new = erna.start(["erika"])
        phone.fetch(); laptop.fetch()
        self.assertIn(new, phone.chats)
        self.assertIn(new, laptop.chats)
        # signed out from the phone: out of every group, cannot fetch, reads nothing that follows
        phone.remove_my_device(laptop.device_id)
        self.assertEqual(len(phone.chats[cid]["roster"]["erika"]), 1)
        bernd.fetch()
        bernd.send(cid, "Nur noch das Handy")
        self.assertEqual([n["text"] for n in phone.fetch() if n.get("text")], ["Nur noch das Handy"])
        with self.assertRaises(LiChatError):
            laptop.fetch()

    def test_own_contact_picture_only_for_me_on_all_my_devices(self):
        """Olaf zu 8534fe11: „Bild ändern“ wie Apple Kontakte – nur für mich, über meine Geräte abgeglichen, Bernd merkt nichts."""
        phone, bernd = self.person("erika"), self.person("bernd")
        bernd.set_picture(test_image(self.root / "bernd.jpg", gps=False))
        cid = bernd.start(["erika"])
        phone.fetch()
        shared = phone.picture("bernd")
        self.assertIsNotNone(shared)
        laptop = self.link(phone)
        laptop.fetch()
        bernd.fetch()
        from PIL import Image
        own = io.BytesIO()
        Image.new("RGB", (800, 600), (30, 90, 200)).save(own, "JPEG")
        phone.set_contact_picture("bernd", own.getvalue())
        self.assertTrue(phone.has_contact_picture("bernd"))
        mine = phone.picture("bernd")
        self.assertTrue(mine != shared, "eigenes Bild statt des geteilten")
        laptop.fetch()
        self.assertEqual(laptop.picture("bernd"), mine)
        self.assertEqual(self.reopen(laptop).picture("bernd"), mine, "nach Neustart noch da")
        self.assertEqual(bernd.fetch(), [], "Bernd merkt nichts")
        self.assertEqual(bernd.picture("bernd"), shared)
        # „Zurücksetzen“ – auf dem Laptop, das Handy folgt
        laptop = self.reopen(laptop)
        laptop.set_contact_picture("bernd", None)
        phone.fetch()
        self.assertFalse(phone.has_contact_picture("bernd"))
        self.assertEqual(phone.picture("bernd"), shared)

    def test_effects_keep_their_marks(self):
        """New names for how a message arrives (01.01.2027), the marks in the messages stay: an older LiChat on the other side knows only those."""
        names = {"knall": "Nachdrücklich", "laut": "Betont", "sanft": "Behutsam", "tinte": "Verdeckt", "konfetti": "Konfetti", "ballons": "Ballons",
                 "liebe": "Liebe", "feuerwerk": "Feuerwerk", "gross": "Größer", "klein": "Kleiner", "schuetteln": "Schütteln", "nicken": "Nicken", "zittern": "Zittern"}
        self.assertEqual(account_module.EFFECTS, names)
        erika, bernd = self.person("erika"), self.person("bernd")
        cid, sent = erika.chat_with("bernd"), []
        with mock.patch.object(account_module.json, "dumps", side_effect=lambda value, *a, _real=json.dumps, **k: (sent.append(value), _real(value, *a, **k))[1]):
            for key in names:
                erika.send(cid, f"mit {key}", effect=key)
        self.assertEqual({v["text"]: v.get("effekt") for v in sent if isinstance(v, dict) and v.get("t") == "text"}, {f"mit {key}": key for key in names})
        bernd.fetch()
        self.assertEqual([m.get("effekt") for m in bernd.chats[cid]["messages"] if m.get("text", "").startswith("mit ")], list(names))

    def test_once_picture_opened_once_then_gone_everywhere(self):
        """fe9f2029: no preview, opened once on one of my devices, gone on the others and – once everyone opened it – on the server."""
        erika, phone, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        cid = erika.start(["bernd", "erna"])
        phone.fetch(); erna.fetch()
        laptop = self.link(phone)
        laptop.fetch(); erika.fetch(); erna.fetch()
        photo = test_image(self.root / "einmal.jpg", size=(800, 600)).read_bytes()
        erika.send_attachment(cid, photo, "IMG.jpg", "image/jpeg", "bild", once=True)
        mine = erika.chats[cid]["messages"][-1]
        self.assertEqual(erika.once_state(mine), "eigen")
        self.assertFalse((erika.folder / "anhaenge" / mine["anhang"]["id"]).exists(), "auch beim Absender nichts behalten")
        news = [n for n in phone.fetch() if n.get("anhang")]
        self.assertEqual(news[0]["text"], "Foto · Nur einmal ansehen")
        self.assertNotIn("vorschau", news[0]["anhang"])
        laptop.fetch()
        mid = mine["mid"]
        got = phone.open_once(cid, mid)
        self.assertNotIn(b"Testkamera", got)
        self.assertGreater(len(got), 1000)
        with self.assertRaises(LiChatError):
            phone.open_once(cid, mid)
        laptop.fetch()
        self.assertEqual(laptop.once_state(laptop.chats[cid]["messages"][-1]), "geoeffnet", "auf dem Laptop auch weg")
        with self.assertRaises(LiChatError):
            laptop.open_once(cid, mid)
        erika.fetch()
        self.assertIn("bernd", erika.chats[cid]["messages"][-1].get("geoeffnet_von", {}))
        server_file = self.root / "server" / "anhaenge" / mine["anhang"]["id"]
        self.assertTrue(server_file.exists(), "Erna hat es noch nicht gesehen")
        erna.fetch()
        erna.open_once(cid, mid)
        self.assertFalse(server_file.exists(), "alle haben es gesehen: vom Server gelöscht")
        # a screenshot while it was open: a fixed line for everyone
        erna.report_screenshot(cid, mid)
        self.assertIn("Erna hat ein Bildschirmfoto von einem Foto gemacht, das man nur einmal ansehen kann.".replace("Erna", erna.display("erna")),
                      [n.get("system") for n in erika.fetch()])
        # unopened for 14 days: lapsed
        erika.send_attachment(cid, photo, "IMG.jpg", "image/jpeg", "bild", once=True)
        erna.fetch()
        self.assertEqual(erna.once_state(erna.chats[cid]["messages"][-1], now=time.time() + 15 * 86400), "abgelaufen")
        # only photos
        with self.assertRaises(LiChatError):
            erika.send_attachment(cid, b"%PDF", "a.pdf", "application/pdf", "datei", once=True)

    def test_secret_picture_and_media_overview(self):
        """f9e3f055 + 43358d35: the secret flag travels; the overview lists photos, links, documents and voice – never one-time pictures."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        photo = test_image(self.root / "geheim.jpg", size=(800, 600)).read_bytes()
        erika.send_attachment(cid, photo, "IMG.jpg", "image/jpeg", "bild", secret=True)
        erika.send_attachment(cid, photo, "IMG.jpg", "image/jpeg", "bild", once=True)
        erika.send(cid, "Schau mal www.example.org und mail@example.org")
        erika.send_attachment(cid, b"%PDF-1.4 test", "Plan.pdf", "application/pdf", "datei")
        bernd.fetch()
        media = bernd.media(cid)
        self.assertEqual(len(media["fotos"]), 1)
        self.assertTrue(media["fotos"][0]["anhang"].get("geheim"))
        self.assertTrue(media["fotos"][0]["anhang"].get("vorschau"), "verpixelt wird erst hier")
        self.assertEqual([l["url"] for l in media["links"]], ["https://www.example.org"])
        self.assertEqual([m["anhang"]["name"] for m in media["dokumente"]], ["Plan.pdf"])
        self.assertEqual(media["sprache"], [])
        self.assertEqual(len(erika.media(cid)["fotos"]), 1, "gesendet zählt auch")
        with self.assertRaises(LiChatError):
            erika.send_attachment(cid, b"%PDF", "a.pdf", "application/pdf", "datei", secret=True)

    def test_the_server_cannot_slip_in_a_device(self):
        """A roster naming more devices than the person has in the MLS group is refused."""
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        roster = dict(erika.chats[cid]["roster"])
        roster["erika"] = roster["erika"] + ["deadbeefdeadbeef"]
        erika._group_message(cid, {"t": "roster", "devices": roster, "title": ""})
        self.assertIn("passt nicht zur Gruppe", " ".join(n.get("problem", "") for n in bernd.fetch()))
        self.assertEqual(len(bernd.chats[cid]["roster"]["erika"]), 1)


class TwoProcesses(Base):
    """Michelle 09.10.: „warten“ and „abholen“ on one profile at once overwrote each other's state (NoMatchingKeyPackage)."""

    def test_two_accounts_on_one_profile(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        other = Account(bernd.folder)          # a second lichat-cli on bernd's profile
        erika.send(cid, "eins")
        self.assertEqual([n["text"] for n in other.fetch() if "text" in n], ["eins"])
        # The first one has an old state in memory – it must take the newer one before acting, not overwrite it.
        bernd.send(cid, "zwei")
        erika.add(cid, [self.person("erna").username])
        self.assertTrue(any(n.get("system") for n in other.fetch()))
        bernd.send(cid, "drei")
        texts = [n["text"] for n in erika.fetch() if "text" in n]
        self.assertEqual(texts, ["zwei", "drei"])
        self.assertCountEqual(Account(bernd.folder).members(cid), ["erika", "bernd", "erna"])

    def test_parallel_fetches_handle_each_packet_once(self):
        erika, bernd = self.person("erika"), self.person("bernd")
        cid = erika.start(["bernd"])
        bernd.fetch()
        second = Account(bernd.folder)
        for i in range(5):
            erika.send(cid, f"Nachricht {i}")
        got, problems = [], []

        def run(account):
            for news in (account.fetch(wait=2), account.fetch()):
                got.extend(n["text"] for n in news if "text" in n)
                problems.extend(n["problem"] for n in news if n.get("problem"))

        threads = [threading.Thread(target=run, args=(a,)) for a in (bernd, second)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(sorted(got), [f"Nachricht {i}" for i in range(5)])
        self.assertEqual(problems, [])


class LockLetsGo(Base):
    """0dfe02d9: whatever goes wrong at the lock, the next one gets it – a thread waiting for ever stood behind „Account löschen“."""

    def setUp(self):
        super().setUp()
        self.erika = self.person("erika")

    def next_one(self):
        """Another thread gets it, and no file stays open."""
        got = []

        def take():
            with self.erika.lock:
                got.append(True)
        thread = threading.Thread(target=take, daemon=True)
        thread.start()
        thread.join(5)
        self.assertEqual(got, [True], "der zweite Thread wartet noch")
        self.assertEqual((self.erika.lock.depth, self.erika.lock.fd), (0, None))

    def open_locks(self):
        return sum(os.path.realpath(f"/proc/self/fd/{n}").endswith("/.sperre") for n in os.listdir("/proc/self/fd"))

    def test_file_does_not_open(self):
        with mock.patch.object(account_module.os, "open", side_effect=OSError(24, "zu viele Dateien")):
            with self.assertRaises(OSError):
                with self.erika.lock:
                    self.fail("nicht genommen")
        self.next_one()

    def test_reading_again_fails(self):
        """Half of what another process saved is never kept, and never written over the whole."""
        other = self.reopen(self.erika)
        with other.lock:
            other.profiles["probe"] = "neu"
            other.save()
        before = self.erika.device, self.erika.chats, self.erika.profiles
        real = Account._unseal
        with mock.patch.object(Account, "_unseal", lambda me, name, *a: (_ for _ in ()).throw(OSError(5, "Platte")) if name == "profile.bin" else real(me, name, *a)):
            with self.assertRaises(OSError):
                with self.erika.lock:
                    self.fail("nicht genommen")
        self.assertTrue(all(a is b for a, b in zip(before, (self.erika.device, self.erika.chats, self.erika.profiles))))
        self.assertEqual(self.open_locks(), 0)
        self.next_one()
        self.assertEqual(self.erika.profiles.get("probe"), "neu")

    def test_reading_again_fails_after_the_places_were_taken(self):
        """The marks of a set are gone then and state.bin looks as before: it is read again all the same."""
        with mock.patch.object(Account, "_disk_mark", return_value=self.erika._seen):
            (self.erika.folder / account_module.SET_MARK).write_text("{}")
            with mock.patch.object(Account, "_unseal", side_effect=OSError(5, "Platte")), self.assertRaises(OSError):
                with self.erika.lock:
                    self.fail("nicht genommen")
            (self.erika.folder / account_module.SET_MARK).unlink(missing_ok=True)
            with mock.patch.object(Account, "_load") as load:
                with self.erika.lock:
                    pass
            load.assert_called_once()

    def test_going_back_to_the_disk_fails(self):
        """Not saved, and what is on the disk cannot be read either: what is only in memory is not saved by the next one."""
        with self.assertRaises(OSError):
            with self.erika.lock:
                self.erika.profiles["probe"] = "nie gespeichert"
                with mock.patch.object(Account, "_unseal", side_effect=OSError(5, "Platte")):
                    self.erika._load()
        self.next_one()
        self.assertNotIn("probe", self.erika.profiles)

    def test_leaving_fails(self):
        with mock.patch.object(Account, "_disk_mark", side_effect=[self.erika._seen, OSError(5, "Platte")]):
            with self.erika.lock:
                pass
        self.assertEqual(self.open_locks(), 0)
        with mock.patch.object(Account, "_load", autospec=True, side_effect=Account._load) as load:
            self.next_one()
        load.assert_called_once()

    def test_the_error_inside_is_the_one_told(self):
        real = account_module.fcntl.flock

        def flock(fd, how):
            if how == account_module.fcntl.LOCK_UN:
                raise OSError(5, "Platte")
            return real(fd, how)
        with mock.patch.object(Account, "_disk_mark", side_effect=[self.erika._seen, OSError(5, "Platte")]), \
                mock.patch.object(account_module.fcntl, "flock", flock):
            with self.assertRaisesRegex(ValueError, "innen"):
                with self.erika.lock:
                    with self.erika.lock:
                        raise ValueError("innen")
        self.assertEqual(self.open_locks(), 0)
        self.next_one()


class Supply(Base):
    def test_last_resort_keeps_a_device_reachable(self):
        account_module.SUPPLY, before = 1, account_module.SUPPLY
        self.addCleanup(setattr, account_module, "SUPPLY", before)
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        first = erika.start(["bernd"])     # Bernd's only ordinary key package
        second = erna.start(["bernd"])    # now the reserve
        joined = {n["chat"] for n in bernd.fetch() if n.get("joined")}
        self.assertEqual(joined, {first, second})
        third = erika.start(["bernd", "erna"])   # Bernd uploaded fresh ones after joining
        self.assertIn(third, {n["chat"] for n in bernd.fetch() if n.get("joined")})


class Server(Base):
    def test_taken_user_name_brings_free_suggestions(self):
        """ebc3d629: the name is taken – free ones come back; the invitation stays usable. The real name is not told for it (930e680d)."""
        self.person("erika")
        invite = self.app.store.create_invite("zweite")
        real, told = account_module.Server.call, []
        with mock.patch.object(account_module.Server, "call", lambda me, way, path, body=None, **k: (told.append(body), real(me, way, path, body, **k))[1]), \
                self.assertRaises(LiChatError) as caught:
            Account.register(self.root / "geraete" / "erika2", self.url, invite, "erika")
        self.assertEqual(set(told[0]), {"invite", "username", "identity"})
        self.assertEqual(caught.exception.suggestions, ["erika2", "erika3", "erika7"])
        account = Account.register(self.root / "geraete" / "erika2", self.url, invite, caught.exception.suggestions[0])
        self.assertEqual(account.username, "erika2")

    def test_a_foreign_key_package_is_refused(self):
        """The server hands out Erna's key package as one of Bernd's devices – the conversation is not started."""
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        real = erika.server.call

        def lying(method, path, body=None):
            if method == "POST" and path == "/v1/key-packages/bernd":
                answer = real(method, "/v1/key-packages/erna", body)
                for item in answer["key_packages"]:
                    item["device"] = bernd.device_id
                return answer
            return real(method, path, body)

        erika.server.call = lying
        with self.assertRaises(LiChatError):
            erika.start(["bernd"])
        self.assertEqual(erika.chats, {})

    def test_roster_must_match_the_group(self):
        """A member names a device of someone outside the group in the roster – it is not taken over."""
        erika, bernd, erna = self.person("erika"), self.person("bernd"), self.person("erna")
        cid = erika.start(["bernd"])
        bernd.fetch()
        packet = erika.device.encrypt(bytes.fromhex(cid), json.dumps(
            {"t": "roster", "devices": {"erika": [erika.device_id], "bernd": [bernd.device_id], "erna": [erna.device_id]}}).encode())
        erika.server.call("POST", "/v1/messages", {"to": [bernd.device_id], "blob": account_module.b64(b"M" + bytes(packet))})
        news = bernd.fetch()
        self.assertTrue(news and "passt nicht" in news[0]["problem"])
        self.assertNotIn("erna", bernd.chats[cid]["roster"])

    def test_http_only_on_this_computer(self):
        with self.assertRaises(LiChatError):
            account_module.check_server("http://lichat.example")
        self.assertEqual(account_module.check_server("https://lichat.example/"), "https://lichat.example")


class Cli(Base):
    def run_cli(self, profile, *args, typed=""):
        env = dict(os.environ, XDG_DATA_HOME=str(self.root / "cli"), LICHAT_SOFORT="1")
        result = subprocess.run([sys.executable, str(ROOT / "linux" / "lichat-cli"), "--profil", profile, *args],
                                capture_output=True, text=True, env=env, timeout=60, input=typed)
        return result.returncode, result.stdout + result.stderr

    def _koppeln_reply(self, feed):
        """Drives the „koppeln“ console command to the number, then lets the new device answer [feed] (None = close stdin, EOF).
        A is an Account here, calling only request_link (it returns with the number); nothing is confirmed. → the command's output."""
        erika = self.person("erika")
        env = dict(os.environ, XDG_DATA_HOME=str(self.root / "cli"))
        second = subprocess.Popen([sys.executable, str(ROOT / "linux" / "lichat-cli"), "--profil", "erika2", "koppeln", self.url, "Laptop"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        code = second.stdout.readline().split(":")[1].split()[0]
        thread = threading.Thread(target=lambda: erika.request_link(code, poll=0.05, wait=20))
        thread.start()
        if feed is None:
            second.stdin.close()                 # EOF: no answer
        else:
            second.stdin.write(feed); second.stdin.flush()
        out = second.communicate(timeout=30)[0]
        thread.join(10)
        return second.returncode, out, erika


    def test_warten_survives_a_server_restart(self):
        """Michelle: after a server restart (502) „warten“ ended – an instance was deaf. Now it keeps listening."""
        self.run_cli("erika", "register", self.url, self.app.store.create_invite(), "erika")
        self.run_cli("bernd", "register", self.url, self.app.store.create_invite(), "bernd")
        chat = self.run_cli("erika", "neu", "bernd")[1].split()[1]
        self.run_cli("bernd", "abholen")
        env = dict(os.environ, XDG_DATA_HOME=str(self.root / "cli"), LICHAT_SOFORT="1")
        # From now on the first two fetches answer 502, like nginx while the container restarts.
        real, failures = self.app, {"left": 2}

        def restarting(environ, start_response):
            if environ["PATH_INFO"] == "/v1/messages" and "warten" in environ["QUERY_STRING"] and failures["left"] > 0:       # not the look before bernd writes
                failures["left"] -= 1
                start_response("502 Bad Gateway", [("Content-Type", "text/plain")])
                return [b"Bad Gateway"]
            return real(environ, start_response)

        self.httpd.set_app(restarting)
        listening = subprocess.Popen([sys.executable, str(ROOT / "linux" / "lichat-cli"), "--profil", "erika", "warten", "--bis", "60"],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        time.sleep(1)
        self.run_cli("bernd", "senden", chat, "Nach", "dem", "Neustart")
        out, err = listening.communicate(timeout=60)
        self.assertEqual(listening.returncode, 0, err)
        self.assertIn("bernd: Nach dem Neustart", out)
        self.assertIn("neuer Versuch", err)

    def test_warten_survives_without_a_network(self):
        """Nobody answers at first, then the server is there."""
        self.run_cli("erika", "register", self.url, self.app.store.create_invite(), "erika")
        import socket
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            nowhere = free.getsockname()[1]          # bound, but nobody listens
            env = dict(os.environ, XDG_DATA_HOME=str(self.root / "cli"), LICHAT_SOFORT="1")
            changed = 0
            for file in (self.root / "cli").rglob("account.json"):
                file.write_text(file.read_text().replace(self.url, f"http://127.0.0.1:{nowhere}"))
                changed += 1
            self.assertEqual(changed, 1)
            done = subprocess.run([sys.executable, str(ROOT / "linux" / "lichat-cli"), "--profil", "erika", "warten", "--bis", "4"],
                                  capture_output=True, text=True, env=env, timeout=60)
        self.assertIn("neuer Versuch", done.stderr)

    def test_abholen_after_a_once_picture_was_opened(self):
        """Michelle 84a2318e: „abholen“ crashed (KeyError 'from') on „einmal_geoeffnet“ – and showed nothing after it."""
        self.run_cli("erika", "register", self.url, self.app.store.create_invite(), "erika")
        bernd = self.person("bernd")
        chat = self.run_cli("erika", "neu", "bernd")[1].split()[1]
        bernd.fetch()
        photo = test_image(self.root / "einmal.jpg", size=(200, 150))
        self.assertEqual(self.run_cli("erika", "datei", chat, str(photo), "--einmal")[0], 0)
        bernd.fetch()
        cid = next(iter(bernd.visible_chats()))
        mid = bernd.chats[cid]["messages"][-1]["mid"]
        bernd.open_once(cid, mid)
        bernd.report_screenshot(cid, mid)
        bernd.send(cid, "Danach")
        code, out = self.run_cli("erika", "abholen")
        self.assertEqual(code, 0, out)
        self.assertIn("Foto, das nur einmal zu sehen ist, geöffnet", out)
        self.assertIn("Bildschirmfoto von einem Foto", out)
        self.assertIn("bernd: Danach", out)
        self.assertIn("(geöffnet von bernd)", self.run_cli("erika", "verlauf", chat)[1], "beim Absender sichtbar")

    def test_cli_round_trip(self):
        code, out = self.run_cli("erika", "register", self.url, self.app.store.create_invite(), "erika")
        self.assertEqual(code, 0, out)
        self.run_cli("bernd", "register", self.url, self.app.store.create_invite(), "bernd")
        code, out = self.run_cli("erika", "neu", "--titel", "Test", "bernd")
        self.assertEqual(code, 0, out)
        chat = out.split()[1]
        self.assertIn("neues Gespräch", self.run_cli("bernd", "abholen")[1])
        self.assertEqual(self.run_cli("bernd", "senden", chat, "Hallo", "aus", "der", "Konsole")[0], 0)
        self.assertIn("bernd: Hallo aus der Konsole", self.run_cli("erika", "abholen")[1])
        self.assertIn("Test", self.run_cli("erika", "gespraeche")[1])
        self.assertIn("bernd: Hallo aus der Konsole", self.run_cli("erika", "verlauf", chat)[1])
        self.assertEqual(self.run_cli("erika", "code", chat)[1], self.run_cli("bernd", "code", chat)[1])
        # koppeln / geraet-hinzufuegen / geraete (da5cbfcb): a second device for erika from the console
        env = dict(os.environ, XDG_DATA_HOME=str(self.root / "cli"), LICHAT_SOFORT="1")
        second = subprocess.Popen([sys.executable, str(ROOT / "linux" / "lichat-cli"), "--profil", "erika2", "koppeln", self.url, "Laptop"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        first_line = second.stdout.readline()
        code = first_line.split(":")[1].split()[0]
        second.stdin.write("ja\n")            # the human compares the number and types „ja“ on the new device (no skip switch)
        second.stdin.flush()
        self.assertIn("in allen Gesprächen", self.run_cli("erika", "geraet-hinzufuegen", code, typed="ja\n")[1])
        self.assertIn("Gekoppelt als erika", second.communicate(timeout=30)[0])
        self.assertEqual(self.run_cli("erika", "geraete")[1].count("seit "), 2)
        self.assertIn("(Laptop)", self.run_cli("erika2", "geraete")[1])
        self.assertIn("neues Gespräch", self.run_cli("erika2", "abholen")[1])
        # reagieren / zuruecknehmen / bearbeiten / zurueckrufen – Michelles Tests ohne Handy
        self.assertIn("reagiert 👍🏽", self.run_cli("erika", "reagieren", chat, "Konsole", "👍🏽")[1])
        self.assertIn("erika reagiert 👍🏽", self.run_cli("bernd", "abholen")[1])
        self.assertIn("zurückgenommen", self.run_cli("erika", "zuruecknehmen", chat, "letzte")[1])
        self.assertIn("nimmt die Reaktion 👍🏽", self.run_cli("bernd", "abholen")[1])
        self.run_cli("bernd", "senden", chat, "Grillen", "um", "6")
        self.assertIn("bearbeitet", self.run_cli("bernd", "bearbeiten", chat, "Grillen", "um", "7")[1])
        self.assertIn("bernd hat bearbeitet: Grillen um 7", self.run_cli("erika", "abholen")[1])
        self.assertIn("(bearbeitet)", self.run_cli("erika", "verlauf", chat)[1])
        self.assertIn("widerrufen", self.run_cli("bernd", "widerrufen", chat)[1])
        self.assertIn("bernd hat eine Nachricht zurückgezogen", self.run_cli("erika", "abholen")[1])
        # warten: ends as soon as something comes (here: bernd writes while erika waits).
        import threading as _t
        later = _t.Timer(1.5, lambda: self.run_cli("bernd", "senden", chat, "Bist", "du", "da?"))
        later.start()
        started = time.monotonic()
        code, out = self.run_cli("erika", "warten", "--bis", "30")
        later.join()
        self.assertIn("bernd: Bist du da?", out)
        self.assertLess(time.monotonic() - started, 15)
        self.assertIn("nichts Neues", self.run_cli("erika", "warten", "--bis", "1")[1])
        # datei / anhang: send a file from the console and save it again, byte for byte.
        (self.root / "notiz.txt").write_bytes(b"Kohle \x00 Wurst")
        self.assertIn("gesendet_ms=", self.run_cli("erika", "datei", chat, str(self.root / "notiz.txt"))[1])
        self.run_cli("bernd", "abholen")
        self.assertIn("[Anhang 1]", self.run_cli("bernd", "verlauf", chat)[1])
        out_dir = self.root / "raus"
        out_dir.mkdir()
        self.assertEqual(self.run_cli("bernd", "anhang", chat, "1", str(out_dir))[0], 0)
        self.assertEqual((out_dir / "Dokument.txt").read_bytes(), b"Kohle \x00 Wurst")
        code, out = self.run_cli("erna", "ich")
        self.assertEqual(code, 1)
        self.assertIn("Noch kein Account", out)


class UnreachableTest(unittest.TestCase):
    """8e7a493b: no way to the server – a plain sentence, never address and port on the screen."""

    def test_plain_sentence(self):
        with self.assertRaises(LiChatError) as caught:
            account_module.Server("http://127.0.0.1:9").call("GET", "/v1/health", timeout=3)
        self.assertEqual(str(caught.exception), "Keine Verbindung zum Server. LiChat versucht es gleich wieder.")
        self.assertIn("refused", caught.exception.detail.lower())
        with self.assertRaises(LiChatError) as caught:
            account_module.Server("https://gibt-es-nicht.invalid").raw("GET", "/v1/health")
        self.assertEqual(str(caught.exception), "Server nicht gefunden. Besteht eine Internetverbindung?")


class ChangesInOrder(Base):
    """5f2fec5e: whoever changes a group at the same moment ends up in the same group – with everyone readable for everyone."""

    def team(self, *names):
        people = [self.person(n) for n in names]
        cid = people[0].start([p.username for p in people[1:]], title="Team")
        for _ in range(2):
            for p in people:
                p.fetch()
        return cid, people

    def settle(self, *people):
        news = {p.username: [] for p in people}
        for _ in range(4):
            for p in people:
                news[p.username] += p.fetch()
        return news

    def all_together(self, cid, *people):
        """The same members, devices and keys everywhere; each reads each; nothing unreadable."""
        news = self.settle(*people)
        for p in people:
            self.assertEqual(p.chats[cid]["roster"], people[0].chats[cid]["roster"], p.username)
            self.assertEqual(p.safety_code(cid), people[0].safety_code(cid), p.username)
            self.assertCountEqual(p.members(cid), {q.username for q in people})
        for p in people:
            p.send(cid, f"Hallo von {p.username} {p.device_id}")
        later = self.settle(*people)
        for p in people:
            read = [m.get("text") for m in p.chats[cid]["messages"]]
            for q in people:
                self.assertIn(f"Hallo von {q.username} {q.device_id}", read, p.username)
            told = [n for n in news[p.username] + later[p.username] if n.get("problem") or n.get("system") == Account.UNREADABLE]
            self.assertEqual(told, [], p.username)
            self.assertNotIn(Account.UNREADABLE, read)
            self.assertFalse(p.profiles.get("aenderungen") or p.profiles.get("ausstehend"))

    def test_two_add_someone_at_once(self):
        cid, (max_, erika, otto) = self.team("max", "erika", "otto")
        paul, carla = self.person("paul"), self.person("carla")
        max_.add(cid, ["paul"])
        erika.add(cid, ["carla"])           # has not fetched: her change would have split the group
        self.assertIn("max hat paul hinzugefügt.", [m["text"] for m in erika.chats[cid]["messages"]])
        self.all_together(cid, max_, erika, otto, paul, carla)
        for p in (max_, otto):
            lines = [m["text"] for m in p.chats[cid]["messages"] if m.get("system")]
            self.assertEqual(lines.count("erika hat carla hinzugefügt."), 1, lines)
        self.assertEqual([m["text"] for m in otto.chats[cid]["messages"]].count("max hat paul hinzugefügt."), 1)

    def names(self):
        """Erika's device is one from umbenennen.json (core/src/adresse_test.rs), in a group with max and moritz."""
        data = json.loads((Path(__file__).parent / "umbenennen.json").read_text())
        max_, erika, moritz = [self.person(n) for n in ("max", "erika", "moritz")]
        cid = data["gespraech"]
        erika.device = lichat_core.Device.load(bytes.fromhex(data["erika"]), b"\7" * 32)
        erika.chats[cid] = {"title": "Team", "roster": {p.username: [p.device_id] for p in (max_, erika, moritz)}, "messages": []}
        erika.save()
        calls, real = [], erika.server.call
        erika.server.call = lambda *a, **k: (calls.append(a[:2]), real(*a, **k))[1]
        def mail(packet):
            max_.server.call("POST", "/v1/messages", {"to": [erika.device_id], "blob": b64(MLS + bytes.fromhex(packet))})
        def lines():
            return [m["text"] for m in erika.chats[cid]["messages"]]
        return cid, erika, max_, data, mail, lines, calls

    def test_another_name_is_not_taken_over(self):
        cid, erika, max_, data, mail, lines, calls = self.names()
        told = "moritz wollte hier einen anderen Namen annehmen. LiChat hat das nicht übernommen. Weitere Nachrichten von diesem Gerät sind hier nicht lesbar."
        mail(data["umbenennen"])
        self.assertEqual([n["system"] for n in erika.fetch() if n.get("system")], [told])
        self.assertEqual(erika.members(cid), ["max", "erika", "moritz"])
        for packet in data["danach"][1:]:
            mail(packet)
        mail(data["umbenennen"])
        calls.clear()
        for _ in range(3):
            erika.fetch()
        self.assertEqual(lines(), [told], "eine Zeile, nicht eine je Paket")
        self.assertLess(len(calls), 40, calls)
        again = self.reopen(erika)
        again.fetch()
        self.assertEqual([m["text"] for m in again.chats[cid]["messages"]], [told])
        # later once more, in case it is something else
        erika.chats[cid]["abgelehnt"]["zeile"] -= 3601
        mail(data["danach"][0])
        erika.fetch()
        self.assertEqual(lines(), [told, Account.UNREADABLE])

    def test_another_name_on_the_servers_list(self):
        """It took its place there: my own change goes on without it, and taking that person out works."""
        cid, erika, max_, data, mail, lines, calls = self.names()
        listing, epoch, access, _ = erika.device.turn(bytes.fromhex(cid))
        max_.server.call("POST", f"/v1/ordnung/{bytes(listing).hex()}", {"epoche": epoch, "zugang": bytes(access).hex(),
                                                                          "naechster": "ab" * 32, "aenderung": b64(MLS + bytes.fromhex(data["umbenennen"]))})
        mail(data["danach"][0])                  # one after it: looks for what is missing
        erika.fetch()
        self.assertEqual(len(lines()), 1)
        self.assertIn("anderen Namen", lines()[0])
        erika.send(cid, "Hallo")
        calls.clear()
        erika.remove(cid, ["moritz"])
        self.assertLess(len(calls), 20, calls)
        self.assertEqual(erika.members(cid), ["max", "erika"])
        self.assertFalse(erika.profiles.get("aenderungen"))
        for _ in range(3):
            erika.fetch()
        self.assertEqual(sum("anderen Namen" in t for t in lines()), 1)

    def test_nobody_comes_in_from_outside(self):
        cid, erika, max_, data, mail, lines, calls = self.names()
        mail(data["von_aussen"]), mail(data["von_aussen"])
        erika.fetch(), erika.fetch()
        self.assertEqual(lines(), [Account.FROM_OUTSIDE])
        self.assertEqual(erika.members(cid), ["max", "erika", "moritz"])
        erika.send(cid, "Hallo")

    def test_really_at_the_same_moment(self):
        cid, people = self.team("max", "erika", "otto")
        new = [self.person(n) for n in ("paul", "carla", "dora")]
        start, errors = threading.Barrier(3), []

        def go(p, name):
            try:
                start.wait()
                p.add(cid, [name])
            except Exception as error:
                errors.append(error)
        threads = [threading.Thread(target=go, args=(p, n.username)) for p, n in zip(people, new)]
        [t.start() for t in threads], [t.join() for t in threads]
        self.assertEqual(errors, [])
        self.all_together(cid, *people, *new)

    def test_the_same_person_added_twice_and_removed_twice(self):
        cid, (max_, erika) = self.team("max", "erika")
        paul = self.person("paul")
        max_.add(cid, ["paul"])
        erika.add(cid, ["paul"])
        self.assertEqual(len(erika.device.device_keys(bytes.fromhex(cid), "paul")), 1)
        self.all_together(cid, max_, erika, paul)
        max_.remove(cid, ["paul"])
        erika.remove(cid, ["paul"])
        self.all_together(cid, max_, erika)
        paul.fetch()
        self.assertEqual(paul.chats[cid]["removed"], "max")

    def test_removed_while_changing(self):
        cid, (max_, erika, otto) = self.team("max", "erika", "otto")
        self.person("paul")
        max_.remove(cid, ["erika"])
        with self.assertRaisesRegex(LiChatError, "nicht mehr in diesem Gespräch"):
            erika.add(cid, ["paul"])
        self.assertEqual(erika.chats[cid]["removed"], "max")
        self.all_together(cid, max_, otto)
        erika.fetch()
        self.assertNotIn(Account.UNREADABLE, [m["text"] for m in erika.chats[cid]["messages"]])

    def lose(self, account, path, before=False):
        """The next call to [path] gets lost: before it reaches the server, or only its answer."""
        real, done = account.server.call, []

        def call(method, where, body=None, **more):
            if not done and where.startswith(path):
                done.append(1)
                if not before:
                    real(method, where, body, **more)
                raise LiChatError("Server nicht erreichbar")
            return real(method, where, body, **more)
        account.server.call = call

    def test_lost_answer_and_restart(self):
        for before in (False, True):
            with self.subTest(before=before):
                a, b, c = ("max1", "erika1", "paul1") if before else ("max", "erika", "paul")
                cid, (max_, erika) = self.team(a, b)
                paul = self.person(c)
                self.lose(max_, "/v1/ordnung/", before)
                with self.assertRaises(LiChatError):
                    max_.add(cid, [c])
                max_ = self.reopen(max_)                        # ended in the middle
                self.assertTrue(max_.profiles["aenderungen"])
                max_.send(cid, "Und weiter")                    # settles the change first
                erika.fetch()
                self.assertIn("Und weiter", [m["text"] for m in erika.chats[cid]["messages"]])
                self.all_together(cid, max_, erika, paul)

    def test_the_winner_vanishes_before_telling(self):
        """The change is on the list, but nobody got it by mail: the next change (or message) goes on from it."""
        cid, (max_, erika, otto) = self.team("max", "erika", "otto")
        paul, carla = self.person("paul"), self.person("carla")
        real, max_.server.call = max_.server.call, None

        def no_mail(method, where, body=None, **more):
            if where == "/v1/messages" and method == "POST":
                raise LiChatError("Server nicht erreichbar")
            return real(method, where, body, **more)
        max_.server.call = no_mail
        max_.add(cid, ["paul"])
        self.assertTrue(max_.profiles["ausstehend"])
        erika.add(cid, ["carla"])
        erika.send(cid, "Hört ihr mich?")
        otto.fetch()
        self.assertIn("Hört ihr mich?", [m["text"] for m in otto.chats[cid]["messages"]])
        max_.server.call = real                                 # back again: its mail still goes out
        max_ = self.reopen(max_)
        self.all_together(cid, max_, erika, otto, paul, carla)

    def test_a_missed_change_is_fetched(self):
        cid, (max_, erika, otto) = self.team("max", "erika", "otto")
        paul = self.person("paul")
        max_.add(cid, ["paul"])
        with self.app.store.lock:                               # the change never arrives at otto
            self.app.store.db.execute("DELETE FROM messages WHERE id = (SELECT MIN(id) FROM messages WHERE device = ?)", (otto.device_id,))
        self.all_together(cid, max_, erika, otto, paul)

    def test_own_devices_and_leaving_at_once(self):
        cid, (max_, erika, otto) = self.team("max", "erika", "otto")
        paul = self.person("paul")
        otto.leave(cid)
        erika.add(cid, ["paul"])
        self.settle(max_, erika, paul)                          # erika takes otto out
        self.all_together(cid, max_, erika, paul)

    def test_a_server_without_the_list(self):
        self.app.routes = [r for r in self.app.routes if "ordnung" not in str(r[1])]
        if hasattr(self.app, "patterns"):
            self.app.patterns = [r for r in self.app.patterns if "ordnung" not in str(r[1])]
        cid, (max_, erika) = self.team("max", "erika")
        paul = self.person("paul")
        max_.add(cid, ["paul"])
        self.all_together(cid, max_, erika, paul)
        max_.remove(cid, ["paul"])
        self.all_together(cid, max_, erika)

    def test_a_list_that_does_not_fit_never_blocks(self):
        """Someone wrote nonsense for an epoch nobody had opened: the group can still be changed."""
        cid, (max_, erika) = self.team("max", "erika")
        paul, carla = self.person("paul"), self.person("carla")
        name, epoch, access, _ = max_.device.turn(bytes.fromhex(cid))
        self.app.store.take_turn(bytes(name).hex(), epoch, "99" * 32, "98" * 32, b"Unsinn")
        max_.add(cid, ["paul"])
        self.settle(max_, erika, paul)
        self.app.store.db.execute("DELETE FROM ordnung")       # and one that knows the access
        name, epoch, access, _ = max_.device.turn(bytes.fromhex(cid))
        self.app.store.take_turn(bytes(name).hex(), epoch, bytes(access).hex(), "98" * 32, b"Unsinn")
        max_.add(cid, ["carla"])
        self.all_together(cid, max_, erika, paul, carla)


if __name__ == "__main__":
    unittest.main()
