"""One's own Mastodon account (3f187e40): the shared cases, and masto.py against a provider in this process. Only 127.0.0.1, only invented people."""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mastodon_anbieter import PEOPLE, Provider  # noqa: E402

from lichat import masto, masto_bilder  # noqa: E402
from lichat.account import LiChatError  # noqa: E402
from lichat.fremdtext import plain  # noqa: E402
from lichat.masto import Masto, read_status, room_for, strangers, without_circle  # noqa: E402

CASES = json.loads((Path(__file__).resolve().parents[2] / "shared/mastodon/faelle.json").read_text())


class Shared(unittest.TestCase):
    def test_typed(self):
        for case in CASES["eingaben"]:
            with self.subTest(case["getippt"]):
                if case["server"] is None:
                    with self.assertRaises(LiChatError) as no:
                        Masto.parse(case["getippt"])
                    self.assertEqual(no.exception.grund, "adresse")
                else:
                    self.assertEqual(Masto.parse(case["getippt"]), (case["server"], case["name"]))

    def test_texts(self):
        for case in CASES["html"]:
            self.assertEqual(plain(case["html"]), case["text"])
        for case in CASES["vorn"]:
            self.assertEqual(without_circle(case["text"], case["kreis"]), case["gezeigt"], case)
        for case in CASES["fremd"]:
            self.assertEqual(strangers(case["text"], ["max@b.example"], "erika@m.example"), case["fremde"], case)
        for case in CASES["frei"]:
            self.assertEqual(room_for(case["text"], case["grenze"], case["je_link"], case["an"]), case["frei"], case)

    def test_posts(self):
        for case in CASES["beitraege"]:
            told = read_status(case["status"], "1", "m.example", "m.example")
            if case["cid"] is None:
                self.assertIsNone(told)
                continue
            here = {k: v for k, v in told["nachricht"].items() if k not in ("netz", "status", "seite")}       # what only this device adds
            wanted = dict(case["nachricht"])
            if wanted["from"] == "ich":
                wanted["from"] = "masto:erika@m.example"
            self.assertEqual((told["cid"], here), (case["cid"], wanted))

    def test_where_pictures_may_come_from(self):
        for case in CASES["bilder"]:
            self.assertEqual(masto_bilder.loadable(case), case["laden"], case)
        for address in ("127.0.0.1", "192.0.2.20", "::1", "169.254.1.1", "fd00::1"):         # whatever name led there
            with self.assertRaises(OSError):
                masto_bilder._public((address, 443))

    def test_broken_posts_are_dropped(self):
        good = next(c["status"] for c in CASES["beitraege"] if c["cid"])
        for key in ("id", "account", "mentions", "created_at", "visibility"):
            for bad in (None, 5, [], {}, "../../x", [None], {"id": 3}):
                self.assertIsNone(read_status({**good, key: bad}, "1", "m.example", "m.example") if not (key == "mentions" and bad == []) else None, (key, bad))


class Account(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder, self.p = Path(self.tmp.name), Provider()
        self.old, masto.base_of = masto.base_of, lambda server: self.p.url
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(setattr, masto, "base_of", self.old)
        self.addCleanup(self.p.close)

    def sign_in(self, typed="@erika@m.example", fetch=True):
        login = Masto.begin(self.folder, typed)
        self.browser(self.p.allow(login.url))
        me = Masto.finish(self.folder, login.wait())
        if fetch and not me.asks:
            me.fetch()
        return me

    @staticmethod
    def browser(address):
        with urllib.request.urlopen(address, timeout=5) as page:
            return page.read().decode(), page.headers

    def fails(self, grund, job, *args):
        with self.assertRaises(LiChatError) as no:
            job(*args)
        self.assertEqual(no.exception.grund, grund, no.exception)
        return str(no.exception)

    def asked(self, path):
        return [c for c in self.p.calls if c[1].startswith(path)]

    # signing in --------------------------------------------------------------------------------------------------

    def test_sign_in(self):
        login = Masto.begin(self.folder, "@erika@m.example")
        self.assertEqual(Masto.pending(self.folder), "@erika@m.example")
        self.assertTrue(login.back.startswith("http://127.0.0.1:"))
        there = self.p.allow(login.url)
        for wrong in ("favicon.ico", "?code=x", "?code=x&state=falsch", "?error=access_denied&state=falsch", "x" + there[len(login.back):]):
            with self.assertRaises(urllib.error.HTTPError) as no:
                self.browser(login.back + wrong)
            self.assertEqual(no.exception.code, 404)
            no.exception.close()
        words, headers = self.browser(there)
        self.assertIn("Fertig. In LiChat geht es weiter, dieses Fenster kannst du schließen.", words)
        self.assertEqual((headers["Referrer-Policy"], headers["Cache-Control"]), ("no-referrer", "no-store"))
        address = login.wait()
        with self.assertRaises(OSError):
            self.browser(login.back)                 # the port is closed
        me = Masto.finish(self.folder, address)
        self.assertEqual((me.me, me.server, me.asks, me.display(me.me)), ("erika@m.example", "m.example", "", "Erika Mustermann"))
        self.assertIsNone(Masto.pending(self.folder))
        scopes = self.asked("/api/v1/apps")[0][3]["scopes"].split()
        self.assertIn("profile", scopes)
        self.assertFalse({"read", "write"} & set(scopes))
        again, = Masto.all(self.folder)
        self.assertEqual(again.secret["token"], me.secret["token"])
        for file in self.folder.rglob("*"):
            if file.is_file():
                self.assertNotIn(me.secret["token"].encode(), file.read_bytes(), file)
                self.assertEqual(file.stat().st_mode & 0o77, 0, file)

    def test_older_server_and_other_computer(self):
        self.p.version = "4.2.10"
        login = Masto.begin(self.folder, "m.example")
        self.assertIn("read:accounts", self.asked("/api/v1/apps")[0][3]["scopes"])
        login.cancel()
        self.p.unknown = True
        self.assertIn("kein Mastodon", self.fails("kein_mastodon", Masto.begin, self.folder, "erika@m.example"))
        self.p.other = "social.m.example"
        real, asked = Masto._instance, []

        def instance(server):
            asked.append(server)
            self.p.unknown = server == "m.example"
            return real(server)
        Masto._instance = staticmethod(instance)
        self.addCleanup(setattr, Masto, "_instance", staticmethod(real))
        self.assertEqual(Masto.begin(self.folder, "erika@m.example").server, "social.m.example")
        self.assertEqual(asked, ["m.example", "social.m.example"])

    def test_sign_in_refused_stopped_or_crowded(self):
        login = Masto.begin(self.folder, "@erika@m.example")
        self.assertIn("abgelehnt", self.browser(self.p.allow(login.url, yes=False))[0])
        self.fails("nicht_erlaubt", Masto.finish, self.folder, login.wait())
        self.assertEqual(Masto.pending(self.folder), "@erika@m.example")
        first = Masto.begin(self.folder, "@erika@m.example")
        there = self.p.allow(first.url)
        second = Masto.begin(self.folder, "@erika@m.example")
        with self.assertRaises(OSError):
            self.browser(there)                      # a new attempt ends the old one
        self.assertIsNone(second.wait(stop=lambda: True))
        self.fails("nicht_erlaubt", Masto.finish, self.folder, there)
        self.assertEqual(Masto.all(self.folder), [])
        self.p.fail["/api/v1/apps"] = 429
        self.assertIn("zehn Minuten", self.fails("zu_oft", Masto.begin, self.folder, "@erika@m.example"))

    def test_somebody_else_is_asked_about(self):
        self.p.login_as = "5"
        me = self.sign_in()
        self.assertEqual((me.asks, me.me), ("anderer_name", "paul@m.example"))
        self.assertEqual(Masto.all(self.folder), [])
        self.assertTrue(me.refuse())
        self.assertEqual(self.p.tokens, {})
        self.p.login_as = "1"
        old = self.sign_in()
        self.p.login_as = "5"
        new = self.sign_in("@paul@m.example")
        self.assertEqual(new.asks, "anderes_konto")
        self.assertEqual([m.me for m in Masto.all(self.folder)], [old.me])
        new.keep()
        self.assertEqual([m.me for m in Masto.all(self.folder)], ["paul@m.example"])
        self.assertEqual(list(self.p.tokens.values()), ["5"])

    def test_leave_and_signed_out(self):
        self.p.write("22", ["1"], "Hallo")
        me = self.sign_in()
        cid, = me.chats
        self.p.fail["/api/v1/conversations"] = 401
        self.fails("abgelehnt", me.fetch)
        self.assertFalse(me.signed_out)              # one 401 alone is none
        self.p.fail.clear()
        self.p.tokens.clear()
        self.fails("abgemeldet", me.fetch)
        self.assertTrue(Masto.all(self.folder)[0].signed_out)
        self.assertEqual(me.messages(cid)[0]["text"], "Hallo")
        me = self.sign_in()
        self.assertEqual((me.asks, me.signed_out, len(me.messages(cid))), ("", False, 1))
        self.p.fail["/oauth/revoke"] = 503
        self.assertIn("Autorisierte Anwendungen", self.fails("nicht_erreichbar", me.leave))
        self.assertTrue(me.folder.exists())
        self.p.fail.clear()
        me.leave()
        self.assertEqual((self.p.tokens, Masto.all(self.folder), me.folder.exists()), ({}, [], False))

    # reading -----------------------------------------------------------------------------------------------------

    def test_first_time_is_silent(self):
        self.p.write("22", ["1"], "Alt und gelesen", at=time.time() - 500, unread=False)
        self.p.write("9", ["1"], "Alt und neu", at=time.time() - 400)
        self.p.write("5", ["1"], "Fremd", at=time.time() - 300, asks=True)
        self.p.write("5", ["1"], "Öffentlich", visibility="public")
        me = self.sign_in(fetch=False)
        self.assertEqual(me.fetch(), [])
        self.assertEqual(sorted((me.title(c), me.unread(c)) for c in me.visible_chats()), [("Lena Beispiel", 1), ("Max Mustermann", 0)])
        self.assertEqual([me.title(c) for c in me.requests], ["Paul Muster"])

    def test_news_and_what_came_between(self):
        me = self.sign_in()
        now = time.time() + 5
        first = self.p.write("22", ["1"], "Eins", at=now)
        second = self.p.write("22", ["1"], "Zwei", first, at=now + 1)
        self.p.write("22", ["1"], "Drei", second, at=now + 2)
        news = me.fetch()
        self.assertEqual([n["text"] for n in news], ["Eins", "Zwei", "Drei"])
        cid = news[0]["chat"]
        self.assertEqual((me.unread(cid), me.fetch(), "antwort" in me.messages(cid)[2]), (3, [], False))
        self.p.write("22", ["1"], "Vier", first, at=now + 3)
        me.fetch()
        self.assertEqual(me.messages(cid)[3]["antwort"]["text"], "Eins")
        me.read(cid)
        self.assertEqual((me.unread(cid), [t["unread"] for t in self.p.threads.values()]), (0, [False]))
        # read somewhere else
        self.p.write("22", ["1"], "Fünf", first, at=now + 4)
        me.fetch()
        self.assertEqual(me.unread(cid), 1)
        for thread in self.p.threads.values():
            thread["unread"] = False
        me.fetch()
        self.assertEqual(me.unread(cid), 0)
        self.assertEqual(Masto.all(self.folder)[0].messages(cid)[4]["text"], "Fünf")

    def late(self, number, before):
        """The provider has the post already, but its list still shows the one before (Mastodon 5.0.4 under load, Michelle 28.12.). → makes it catch up"""
        thread = next(t for t in self.p.threads.values() if t["last"] == number)
        thread.update(last=before, unread=False)
        return lambda: thread.update(last=number, unread=True)

    def test_a_quick_answer_counts(self):
        me = self.sign_in()
        cid = me.start([me.search("@max@b.example")])
        for opened in (False, True):
            mine = me.send(cid, f"Kommst du? {opened}")["masto_id"]
            theirs = self.p.write("22", ["1"], f"Ja! {opened}", mine)
            catch_up = self.late(theirs, mine)
            news = me.fetch()
            if opened:
                me.load(cid)
            self.assertEqual(news, [])
            catch_up()
            self.assertEqual([n["text"] for n in me.fetch()], [f"Ja! {opened}"])
            self.assertEqual((me.unread(cid), me.messages(cid)[-1].get("neu")), (1, True))
            self.assertEqual(me.fetch(), [])
            me.read(cid)

    def test_what_comes_while_i_send_counts(self):
        """Mastodon takes a thread for read as soon as I write there – I had not seen what came just before."""
        me = self.sign_in()
        cid = me.start([me.search("@max@b.example")])
        first = me.send(cid, "Kommst du?")["masto_id"]
        me.fetch()
        self.p.write("22", ["1"], "Nein, krank", first)
        me.send(cid, "Bring Kuchen mit")
        self.assertEqual([n.get("text") for n in me.fetch()], ["Nein, krank"])
        self.assertEqual(me.unread(cid), 1)
        me.read(cid)
        self.assertEqual((me.unread(cid), me.fetch()), (0, []))

    def test_many_pages_stay_at_the_provider(self):
        for n in range(90):
            self.p.write("22", ["1"], f"Nr. {n}", at=time.time() - 1000 + n, unread=False)
        self.p.link_to = "https://boese.example"
        me = self.sign_in()
        self.assertEqual(len(me.messages(next(iter(me.chats)))), 90)
        before = len(self.asked("/api/v1/conversations"))
        me.fetch()
        self.assertEqual(len(self.asked("/api/v1/conversations")) - before, 1)

    def test_changed_and_deleted_there(self):
        first = self.p.write("22", ["1"], "Erste")
        self.p.write("22", ["1"], "Zweite", first)
        me = self.sign_in()
        cid, = me.chats
        self.assertEqual(len(me.messages(cid)), 1)       # the history comes when it is opened
        self.assertTrue(me.load(cid))
        self.assertEqual([m["text"] for m in me.messages(cid)], ["Erste", "Zweite"])
        self.p.posts[first].update(content="<p>Geändert</p>", edited_at="2099-01-01T00:00:00.000Z")
        self.assertTrue(me.load(cid))
        self.assertEqual(me.messages(cid)[0]["text"], "Geändert")
        del self.p.posts[first]
        self.assertTrue(me.load(cid))
        self.assertTrue(me.messages(cid)[0]["zurueckgerufen"])
        self.assertFalse(me.load(cid))

    def test_looked_over_while_open(self):
        """What the other side takes back or changes is seen while the conversation is open: one question for all of it."""
        for at, many in ((time.time() + 1, True), (time.time() + 60, False)):
            with self.subTest(many=many):
                self.p.many, self.p.hidden = many, set()
                me = self.sign_in()
                last = first = self.p.write("22", ["1"], "Eins", at=at)
                for n, text in enumerate(("Zwei", "Drei"), 1):
                    last = self.p.write("22", ["1"], text, last, at=at + n)
                me.fetch()
                cid = me.start([me.search("@max@b.example")])
                me.load(cid)
                three = lambda: me.messages(cid)[-3:]
                self.assertEqual([m["text"] for m in three()], ["Eins", "Zwei", "Drei"])
                me.look_over(cid)
                asked = lambda: [c for c in self.p.calls if c[0] == "GET" and c[1].startswith("/api/v1/statuses")]
                before = len(asked())
                self.assertFalse(me.look_over(cid))
                self.assertEqual(len(asked()) - before, 1 if many else min(5, len([m for m in me.messages(cid) if not m.get("zurueckgerufen")])))
                self.p.posts[last].update(content="<p>Drei geändert</p>", edited_at="2099-01-01T00:00:00.000Z")
                del self.p.posts[first]
                self.p.hidden = {last} if many else set()             # left out, but there: it stays
                self.assertTrue(me.look_over(cid))
                self.assertTrue(three()[0]["zurueckgerufen"])
                self.assertEqual([three()[1]["text"], three()[2]["text"]], ["Zwei", "Drei geändert"])
                self.p.fail["/api/v1/statuses"] = 503                   # no answer says nothing about a post
                with self.assertRaises(LiChatError):
                    me.look_over(cid)
                self.p.fail.clear()
                self.assertFalse(any(m.get("zurueckgerufen") for m in three()[1:]))
                self.assertEqual(me._many, many)

    def test_groups(self):
        me = self.sign_in()
        now = time.time() + 5
        root = self.p.write("22", ["1", "9"], "Zu dritt", at=now)
        news = me.fetch()
        group = news[0]["chat"]
        self.assertEqual(me.members(group), ["max@b.example", "lena@c.example"])
        self.p.write("22", ["1"], "Nur dir", root, at=now + 1)
        alone = [n for n in me.fetch() if n.get("text") == "Nur dir"][0]["chat"]
        self.assertNotEqual(alone, group)
        lines = [m["text"] for m in me.messages(group) if m.get("system")]
        self.assertEqual(lines, ["Max Mustermann hat ohne Lena Beispiel geantwortet. Die Nachricht steht in einem eigenen Gespräch."])
        me.fetch()
        self.assertEqual(sum(1 for m in me.messages(group) if m.get("system")), 1)

    def test_delete_only_here(self):
        first = self.p.write("22", ["1"], "Alt")
        me = self.sign_in()
        cid, = me.chats
        me.delete_chat(cid)
        me.fetch()
        self.assertEqual((me.chats, first in self.p.posts), ({}, True))
        self.p.write("22", ["1"], "Neu", first, at=time.time() + 5)
        self.assertEqual([n["text"] for n in me.fetch()], ["Neu"])
        me.load(cid)
        self.assertEqual([m["text"] for m in me.messages(cid)], ["Neu"])

    def test_requests(self):
        me = self.sign_in()
        self.p.write("5", ["1"], "Kennst du mich?", at=time.time() + 5, asks=True)
        self.assertEqual([n.get("fedi_anfrage") for n in me.fetch()], [True])
        cid, = me.requests
        self.assertEqual((me.visible_chats(), me.can_write(cid)), ({}, False))
        me.accept(cid)
        me.fetch()
        self.assertEqual((me.requests, list(me.visible_chats()), me.can_write(cid)), ([], [cid], True))
        self.p.write("9", ["1"], "Werbung", at=time.time() + 6, asks=True)
        me.fetch()
        me.decline(me.requests[0])
        me.fetch()
        self.assertEqual((me.requests, len(me.chats), self.p.requests), ([], 1, {}))
        self.p.has_requests = False
        me.fetch()

    # writing -----------------------------------------------------------------------------------------------------

    def test_send_answer_edit_unsend(self):
        me = self.sign_in()
        self.fails("unbekannt", me.search, "@maxx@b.example")
        person = me.search("@max@b.example")
        cid = me.start([person])
        self.assertEqual(me.title(cid), "Max Mustermann")
        me.set_draft(cid, "Hallo Max")
        one = me.send(cid, "Hallo Max")
        self.assertEqual((one["status"], one["text"], me.draft(cid)), ("gesendet", "Hallo Max", ""))
        body = self.asked("/api/v1/statuses")[0][3]
        self.assertEqual((body["status"], body["visibility"], body["allowed_mentions"]), ("@max@b.example Hallo Max", "direct", ["22"]))
        two = me.send(cid, "Noch etwas")
        three = me.send(cid, "Zum ersten", reply_to=one["mid"])
        sent = [c[3] for c in self.asked("/api/v1/statuses")]
        self.assertEqual([b.get("in_reply_to_id") for b in sent], [None, one["masto_id"], one["masto_id"]])
        me.fetch()
        self.assertEqual([m["text"] for m in me.messages(cid)], ["Hallo Max", "Noch etwas", "Zum ersten"])
        me.edit(cid, two["mid"], "Noch mehr")
        self.assertIn("Noch mehr", self.p.posts[two["masto_id"]]["content"])
        self.fails("fremde_erwaehnung", me.edit, cid, two["mid"], "Frag @lena")
        me.unsend(cid, three["mid"])
        self.assertNotIn(three["masto_id"], self.p.posts)
        self.assertTrue(me.find_message(cid, three["mid"])["zurueckgerufen"])

    def test_an_edit_keeps_the_pictures(self):
        me = self.sign_in()
        picture = {"id": "77", "type": "image", "url": "https://m.example/media/77.jpg", "description": "Ein Kuchen"}
        number = self.p.write("1", ["22"], "Mein Kuchen", media_attachments=[picture])
        asked = self.p.write("1", ["22"], "Wann?", number, poll={"id": "5", "options": []})
        me.fetch()
        cid = next(iter(me.chats))
        one, poll = (next(m for m in me.messages(cid) if m["masto_id"] == n) for n in (number, asked))
        me.edit(cid, one["mid"], "Unser Kuchen")
        self.assertEqual(self.p.posts[number]["media_attachments"], [picture])
        self.assertIn("Unser Kuchen", self.p.posts[number]["content"])
        me.fetch()
        now = me.find_message(cid, one["mid"])
        self.assertEqual((now["text"], len(now["anhaenge"])), ("Unser Kuchen", 1))
        self.assertTrue(me.can_change(poll) and not me.can_edit(poll))
        with self.assertRaises(LiChatError):
            me.edit(cid, poll["mid"], "Wann denn?")

    def photo(self, size=(800, 600), kind="JPEG", **more):
        import io
        from PIL import Image
        out = io.BytesIO()
        Image.new("RGB", size, "orange").save(out, kind, **more)
        return out.getvalue()

    def files(self):
        """The provider's computer for pictures is this one here."""
        old, masto_bilder.where = masto_bilder.where, lambda url: self.p.url + urllib.parse.urlsplit(url).path
        self.addCleanup(setattr, masto_bilder, "where", old)
        self.addCleanup(setattr, masto_bilder, "ASK_S", masto_bilder.ASK_S)
        masto_bilder.ASK_S = 0.01

    def kept(self, me):
        return sorted((me.folder / "bilder").glob("*.bin"))

    def test_send_pictures(self):
        from PIL import Image
        import io
        self.files()
        me = self.sign_in()
        cid = me.start([me.search("@max@b.example")])
        exif = Image.Exif()
        exif[271] = "Kamera Mustermann"
        self.p.slow = 2
        sent = me.send(cid, "", pictures=[(self.photo((3000, 2000), exif=exif), "Ein Kuchen für Jürgen"), (self.photo(), "")])
        self.assertEqual((sent["status"], [a["alt"] for a in sent["anhaenge"]], [a["id"] for a in sent["anhaenge"]]), ("gesendet", ["Ein Kuchen für Jürgen", ""], ["500", "501"]))
        self.assertTrue(all("lokal" not in a and a["vorschau_url"] for a in sent["anhaenge"]))
        with Image.open(io.BytesIO(self.p.media["500"][0])) as up:
            self.assertEqual((up.size, dict(up.getexif())), ((2048, 1365), {}))
        self.assertEqual(len(self.p.media), 2, "nichts doppelt hochgeladen")
        self.assertEqual(self.p.posts[sent["masto_id"]]["visibility"], "direct")
        self.assertTrue(me.picture(cid, sent["mid"], 0).startswith(b"\xff\xd8"))
        self.assertEqual(self.p.loaded, [], "das eigene Bild ist schon da")
        self.assertTrue(all(b"\xff\xd8\xff" not in f.read_bytes()[:64] and f.stat().st_mode & 0o77 == 0 for f in self.kept(me)))
        me.unsend(cid, sent["mid"])
        self.assertEqual(self.kept(me), [])
        with self.assertRaises(LiChatError):
            me.send(cid, "Fünf", pictures=[(self.photo(), "")] * 5)
        self.fails("fremde_erwaehnung", lambda: me.send(cid, "@lena schau", pictures=[(self.photo(), "")]))
        self.assertEqual(len(self.p.media), 2)

    def test_pictures_wait_and_go_up_once(self):
        self.files()
        me = self.sign_in()
        cid = me.start([me.search("@max@b.example")])
        # no connection for the message itself: up once, sent once
        self.p.fail["/api/v1/statuses"] = 503
        self.fails("nicht_erreichbar", lambda: me.send(cid, "Schau", pictures=[(self.photo(), "")]))
        self.assertEqual((me.messages(cid)[-1]["status"], len(self.p.media)), ("fehler", 1))
        me = Masto(me.folder)                                   # LiChat started anew
        self.p.fail.clear()
        me.fetch()
        self.assertEqual((me.messages(cid)[-1]["status"], len(self.p.media), len(me.messages(cid))), ("gesendet", 1, 1))
        # the provider takes long: it waits, and nothing is called a failure
        old, masto_bilder.READY_S = masto_bilder.READY_S, 0.05
        self.addCleanup(setattr, masto_bilder, "READY_S", old)
        self.p.slow = 1000
        waits = me.send(cid, "Langsam", pictures=[(self.photo(), "")])
        self.assertEqual((waits["status"], me.maybe_twice(waits)), ("wartet", False))
        me.fetch()
        self.assertEqual(me.messages(cid)[-1]["status"], "wartet")
        self.p.slow = 0
        me.fetch()
        self.assertEqual((me.messages(cid)[-1]["status"], len(self.p.media)), ("gesendet", 2))
        self.assertNotIn("bilder_warten", me.messages(cid)[-1])
        # the provider has forgotten it meanwhile: up once more
        self.p.fail["/api/v1/statuses"] = 503
        self.fails("nicht_erreichbar", lambda: me.send(cid, "Vergessen", pictures=[(self.photo(), "")]))
        self.p.fail.clear()
        gone = self.p.media.pop("502")
        self.p.media["x"] = gone
        me.fetch()
        self.assertEqual((me.messages(cid)[-1]["status"], me.messages(cid)[-1]["anhaenge"][0]["id"]), ("gesendet", "503"))
        # signed in before there were pictures
        self.p.fail["/api/v2/media"] = 403
        self.fails("recht_fehlt", lambda: me.send(cid, "Darf ich?", pictures=[(self.photo(), "")]))

    def test_pictures_come_in(self):
        self.files()
        me = self.sign_in()
        self.p.media = {"1": (self.photo(kind="PNG"), "Ein Kuchen"), "2": (b"<html>kein Bild</html>", None), "3": (self.photo((9000, 9000)), None)}
        number = self.p.write("22", ["1"], "Schau", media_attachments=[self.p.picture("1"), self.p.picture("2"), self.p.picture("3"), self.p.picture("1", remote_url="https://files.m.example/x.jpg")])
        news = me.fetch()
        cid, mid = news[0]["chat"], me.messages(news[0]["chat"])[-1]["mid"]
        self.assertEqual(self.p.loaded, [], "nichts von selbst")
        self.assertTrue(me.picture(cid, mid, 0).startswith(b"\xff\xd8"))
        me.picture(cid, mid, 0)
        self.assertEqual(self.p.loaded, [("/klein/1.jpg", None)], "einmal, und ohne den Schlüssel")
        me.picture(cid, mid, 0, whole=True)
        self.assertEqual(self.p.loaded[1:], [("/gross/1.jpg", None)])
        for index, said in ((1, "nicht lesen"), (2, "zu groß"), (3, "Browser"), (4, "nicht mehr")):
            with self.assertRaisesRegex(LiChatError, said):
                me.picture(cid, mid, index)
        self.assertEqual(len(self.kept(me)), 2)
        me.delete_message(cid, mid)
        self.assertEqual(self.kept(me), [])
        # a request: only once it is accepted
        self.p.write("5", ["1"], "Kennst du mich?", asks=True, media_attachments=[self.p.picture("1")])
        me.fetch()
        asked, = me.requests
        with self.assertRaisesRegex(LiChatError, "Anfrage"):
            me.picture(asked, me.messages(asked)[-1]["mid"], 0)
        self.assertEqual(len(self.p.loaded), 4)

    def test_a_picture_that_trickles(self):
        """One byte after the other keeps every single wait short: the whole time counts, in the head and in the picture."""
        import http.client
        import socket

        class Plain(http.client.HTTPConnection):
            def __init__(self, host, context=None, **more):
                super().__init__(host, **more)
        for name, value in (("where", lambda url: url), ("_Connection", Plain), ("LOAD_S", 1)):
            self.addCleanup(setattr, masto_bilder, name, getattr(masto_bilder, name))
            setattr(masto_bilder, name, value)
        for first in (b"HTTP/1.1 200 OK\r\nContent-Length: 90000\r\n\r\n", b"HTTP/1.1 200 OK\r\nX-Lang: "):
            server = socket.create_server(("127.0.0.1", 0))

            def drip():
                there, _ = server.accept()
                try:
                    there.sendall(first)
                    for _ in range(40):
                        time.sleep(0.2)
                        there.sendall(b"a")
                except OSError:
                    pass
                there.close()
            thread = threading.Thread(target=drip, daemon=True)
            thread.start()
            began = time.monotonic()
            with self.assertRaisesRegex(LiChatError, "langsam|gerade nicht"):
                masto_bilder.download(f"https://127.0.0.1:{server.getsockname()[1]}/a.png")
            self.assertLess(time.monotonic() - began, 2.5, first)
            thread.join(10)
            server.close()

    def test_no_comment_leaves_or_stays(self):
        self.files()
        me = self.sign_in()
        cid = me.start([me.search("@max@b.example")])
        photo = self.photo(comment=b"Zuhause bei Erika")
        self.assertIn(b"Zuhause", photo)
        me.send(cid, "Schau", pictures=[(photo, "")])
        self.assertNotIn(b"Zuhause", self.p.media["500"][0])
        self.assertNotIn(b"Zuhause", masto_bilder.made_safe(photo))

    def test_pictures_make_room(self):
        self.files()
        me = self.sign_in()
        cid = me.start([me.search("@max@b.example")])
        me.set_draft_photos(cid, [{"data": b"x" * 900, "name": "a.jpg", "mime": "image/jpeg", "alt": "Kuchen"}])
        self.assertEqual((me.draft_photos(cid)[0]["alt"], me.draft_photos(cid)[0]["data"], me.has_draft(cid)), ("Kuchen", b"x" * 900, True))
        old, masto_bilder.KEPT_MAX = masto_bilder.KEPT_MAX, 2500
        self.addCleanup(setattr, masto_bilder, "KEPT_MAX", old)
        for n in range(4):
            me._keep(f"https://files.m.example/{n}", b"y" * 1000)
            os.utime(me._place(f"https://files.m.example/{n}"), (n + 1, n + 1))
        self.assertEqual([bool(me._kept(f"https://files.m.example/{n}")) for n in range(4)], [False, False, True, True])
        self.assertTrue(me.draft_photos(cid), "was wartet, bleibt")
        me.set_draft_photos(cid, [])
        self.assertFalse(me.has_draft(cid))

    def test_nothing_leaves_that_should_not(self):
        me = self.sign_in()
        cid = me.start([me.search("max@b.example")])
        for text in ("Frag @lena", "Frag @lena@c.example", "Danke @max"):
            self.assertIn("ginge die Nachricht auch an diese Person", self.fails("fremde_erwaehnung", me.send, cid, text))
        self.assertIn("5 Zeichen zu lang", self.fails("zu_lang", me.send, cid, "x" * (me.room(cid, "") + 5)))
        me.block("max@b.example")
        self.assertEqual((me.blocked, self.p.blocks), (["max@b.example"], {"22"}))
        self.fails("gesperrt", me.send, cid, "Hallo")
        self.assertEqual((self.asked("/api/v1/statuses"), me.messages(cid)), ([], []))
        me.block("max@b.example", False)
        me.send(cid, "Hallo")

    def test_not_private(self):
        me = self.sign_in()
        cid = me.start([me.search("max@b.example")])
        self.p.make_public = True
        self.p.fail["/api/v1/statuses/"] = 503
        self.fails("nicht_privat", me.send, cid, "Geheim")
        self.assertEqual(len(self.p.posts), 1)
        self.p.make_public = False
        self.fails("nicht_privat", me.send, cid, "Noch eins")
        self.p.fail.clear()
        Masto.all(self.folder)[0].fetch()             # LiChat ended in between: it is still owed
        self.assertEqual(self.p.posts, {})
        self.assertEqual(len([c for c in self.asked("/api/v1/statuses") if c[0] == "POST"]), 1)
        me.trust_again()
        self.assertEqual(me.send(cid, "Geht wieder")["status"], "gesendet")

    def test_lost_answer_is_not_sent_twice(self):
        me = self.sign_in()
        cid = me.start([me.search("max@b.example")])
        self.p.drop_answers = True
        self.fails("nicht_erreichbar", me.send, cid, "Nur einmal")
        self.p.drop_answers = False
        me.fetch()
        self.assertEqual(([m["status"] for m in me.messages(cid)], len(self.p.posts)), (["gesendet"], 1))
        self.p.drop_answers = True
        self.fails("nicht_erreichbar", me.send, cid, "Lange her")
        self.p.drop_answers = False
        late = me.messages(cid)[-1]
        late["zuerst"] -= 3600
        calls = len(self.asked("/api/v1/statuses"))
        me.resend()
        self.assertEqual((len(self.asked("/api/v1/statuses")), me.maybe_twice(late)), (calls, True))

    def test_answered_post_is_gone(self):
        self.p.write("22", ["1"], "Weg")
        me = self.sign_in()
        cid, = me.chats
        self.p.posts.clear()
        self.assertEqual(me.send(cid, "Trotzdem")["status"], "gesendet")

    def test_key_stays_with_the_provider(self):
        me = self.sign_in()
        me.fetch()
        for method, path, query, _body, headers in self.p.calls:
            self.assertNotIn(me.secret["token"], json.dumps([path, query]))
        masto.base_of = self.old
        for there, wanted in (("wss://m.example", "https://m.example"), ("wss://streaming.m.example", "https://streaming.m.example"), ("ws://m.example", None),
                              ("wss://boese.example", None), ("wss://m.example.boese.example", None), ("wss://xm.example", None), ("wss://m.example:8443", None), ("", None)):
            me.info["strom"] = there
            self.assertEqual(me._stream_url(), wanted, there)

    def test_stream(self):
        me = self.sign_in()
        news, came = [], threading.Event()
        me.on_change = lambda more: (news.extend(more), came.set())
        thread = threading.Thread(target=me.listen, daemon=True)
        thread.start()
        while not self.p.streams:
            time.sleep(0.02)
        self.p.write("22", ["1"], "Sofort", at=time.time() + 5)
        self.assertTrue(came.wait(5))
        self.assertEqual([n["text"] for n in news], ["Sofort"])
        # mine comes in by the stream before the answer: still only one
        cid = news[0]["chat"]
        for n in range(5):
            me.send(cid, f"Ich {n}")
        time.sleep(0.3)
        self.assertEqual(len(me.messages(cid)), 6)
        me.stop()
        for stream in list(self.p.streams):
            stream.put(None)
        thread.join(5)
        self.assertFalse(thread.is_alive())

    def test_names_are_not_shown_as_they_come(self):
        PEOPLE["9"] = ("lena@c.example", "Lena\u202e\n Beispiel" + "x" * 99)
        self.addCleanup(PEOPLE.update, {"9": ("lena@c.example", "Lena Beispiel")})
        self.p.write("9", ["1"], "Hallo")
        me = self.sign_in()
        self.assertRegex(me.title(next(iter(me.chats))), r"^Lena Beispielx{27}$")


class Together(unittest.TestCase):
    """Against the provider both apps are tested with (shared/mastodon/anbieter.py)."""

    def test_the_shared_provider(self):
        import subprocess
        provider = subprocess.Popen([sys.executable, str(Path(__file__).resolve().parents[2] / "shared/mastodon/anbieter.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (provider.stdin.close(), provider.wait(10), provider.stdout.close()))
        url = f"http://127.0.0.1:{int(provider.stdout.readline())}"
        old, masto.base_of = masto.base_of, lambda server: url
        self.addCleanup(setattr, masto, "base_of", old)

        def steer(code):
            with urllib.request.urlopen(url + "/_test", code.encode(), timeout=5) as answer:
                return json.loads(answer.read())["out"]
        with tempfile.TemporaryDirectory() as folder:
            steer("p.old = True")
            login = Masto.begin(folder, "erika@m.example")
            asked = urllib.parse.parse_qs(urllib.parse.urlsplit(login.url).query)
            self.assertIn("read:accounts", asked["scope"][0])
            steer(f"p.challenge = {asked['code_challenge'][0]!r}")
            Account.browser(f"{login.back}?code=gut&state={asked['state'][0]}")
            me = Masto.finish(folder, login.wait())
            self.assertEqual((me.me, me.asks, me.fetch()), ("erika@m.example", "", []))
            steer("import time\na = p.write('22', ['1'], 'Eins', at=time.time() + 5)\np.write('22', ['1'], 'Zwei', answers=a, at=time.time() + 6)")
            news = me.fetch()
            self.assertEqual([n["text"] for n in news], ["Eins", "Zwei"])
            cid = news[0]["chat"]
            me.read(cid)
            self.assertEqual(steer("out = len(p.unread)"), 0)
            steer("p.lose = 1")
            with self.assertRaises(LiChatError):
                me.send(cid, "Antwort")
            me.fetch()
            self.assertEqual([m["status"] for m in me.messages(cid) if m["from"] == me.username], ["gesendet"])
            self.assertEqual(steer("out = sum(s['account']['id'] == '1' for s in p.statuses.values())"), 1)
            group = me.start([me.search("max@b.example"), me.search("lena@c.example")])
            self.assertEqual(me.send(group, "An beide")["status"], "gesendet")
            steer("p.ask('9', 'Hallo?')")
            me.fetch()
            me.accept(me.requests[0])
            me.fetch()
            self.assertEqual((me.requests, len(me.visible_chats())), ([], 3))
            steer("p.public = True")
            with self.assertRaises(LiChatError) as no:
                me.send(cid, "Geheim")
            self.assertEqual((no.exception.grund, steer("out = [s for s in p.statuses.values() if s['visibility'] != 'direct']")), ("nicht_privat", []))
            me.trust_again()
            steer("p.public, p.slow = False, 1")
            old_wait, masto_bilder.ASK_S = masto_bilder.ASK_S, 0.01
            self.addCleanup(setattr, masto_bilder, "ASK_S", old_wait)
            sent = me.send(cid, "Schau", pictures=[(Account.photo(None), "Ein Kuchen")])
            self.assertEqual((sent["status"], sent["anhaenge"][0]["alt"], steer("out = list(p.media.values())")), ("gesendet", "Ein Kuchen", ["Ein Kuchen"]))
            me.leave()
            self.assertFalse(steer("out = p.valid"))

    def test_suggestions(self):
        self.assertIn("mastodon.social", Masto.servers())


class Mastodon_alone(unittest.TestCase):
    def test_the_lock_without_a_lichat_account(self):
        """Taken and given back again and again: what was done under it is done, no error comes after it."""
        from lichat.konten import Alone
        with tempfile.TemporaryDirectory() as folder:
            alone = Alone(folder)
            for _ in range(2):
                with alone.lock:
                    done = True
                self.assertTrue(done)
            alone.send_due()
            self.assertFalse((Path(folder) / "account.json").exists())


if __name__ == "__main__":
    unittest.main()
