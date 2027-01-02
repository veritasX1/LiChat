"""The Fediverse side of an account (lichat/fedi.py) against a bridge made here after docs/FEDIVERSE-SCHNITTSTELLE.md. No net, invented people."""
import itertools
import json
import os
import sys
import time
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[2] / "server")]

from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402

import test_account  # noqa: E402
from lichat import fedi  # noqa: E402
from lichat.account import LiChatError, b64, lichat_core, unb64  # noqa: E402

MAX = {"adresse": "max@b.example", "wer": "https://b.example/users/max"}
OTHER = {"adresse": "max@b.example", "wer": "https://b.example/users/max2"}


def sealed(public, device, data, size=1024):
    """As the server does it: P ‖ nonce ‖ AES-256-GCM(length ‖ JSON ‖ zeros)."""
    key, nonce = os.urandom(32), os.urandom(12)
    said = json.dumps(data).encode()
    while size < len(said) + 4:
        size *= 4
    plain = (len(said).to_bytes(4, "big") + said).ljust(size, b"\0")
    return bytes(lichat_core.anfrage_verschliessen(unb64(public), "fediverse/" + device, key)) + nonce + AESGCM(key).encrypt(nonce, plain, b"LiChat-Fediverse-1")


class Bridge:
    """One person's bridge; every device of theirs is joined with [on]."""

    def __init__(self):
        self.kept = None                # the name of a profile that is paused
        self.name, self.keys, self.boxes, self.blocked = None, {}, {}, []
        self.sent, self.refuse, self.lose_answer, self.calls, self.number = [], None, False, [], 0

    def on(self, account):
        account.profiles["fedi_server"] = True
        account._address_asked = time.time()             # the test server has no bridge to tell of
        real, device = account.server.call, account.device_id
        self.boxes.setdefault(device, [])

        def call(method, path, body=None, timeout=15):
            if path.startswith("/v1/fediverse"):
                self.calls.append((method, path[len("/v1/fediverse"):], body))
                return self.answer(method, path[len("/v1/fediverse"):], body, device)
            if path == "/v1/messages/ack":
                self.boxes[device] = [i for i in self.boxes[device] if i["id"] not in body["ids"]]
                body = {"ids": [i for i in body["ids"] if i < 10 ** 9]}
            answer = real(method, path, body, timeout) if path != "/v1/messages/ack" or body["ids"] else {}
            if path.partition("?")[0] == "/v1/messages" and method == "GET":
                answer["messages"] = answer["messages"] + self.boxes[device]
            return answer
        account.server.call = call
        return account

    def no(self, reason, status=409, **more):
        error = LiChatError("Server", status=status)
        error.grund, error.warten = reason, more.get("warten", 60)
        return error

    def state(self, device):
        return {"an": True, "adresse": "erika@a.example", "name": self.name, "geraet": device in self.keys, "gesperrt": list(self.blocked)} if self.name else \
            {"an": False, "pause": True, "adresse": "erika@a.example", "name": self.kept, "gesperrt": list(self.blocked)} if self.kept else {"an": False}

    def answer(self, method, path, body, device):
        if self.refuse and path == "/senden":
            raise self.refuse
        if (method, path) == ("PUT", ""):
            self.name, self.keys[device] = body["name"], body["schluessel"]
        elif (method, path) == ("DELETE", ""):
            self.name, self.kept, self.keys = None, self.name or self.kept, {}
        elif (method, path) == ("DELETE", "/profil"):
            self.name, self.kept, self.keys = None, None, {}
        elif path == "/geraet":
            self.keys[device] = body["schluessel"]
        elif path == "/suchen":
            if body["adresse"] != MAX["adresse"]:
                raise self.no("unbekannt", 404)
            return {**MAX, "name": "Max\u202e Mustermann\n@x"}
        elif path == "/senden":
            if body["id"] not in [b["id"] for b in self.sent]:
                self.sent.append(body)
            if self.lose_answer:
                raise LiChatError("Keine Verbindung")
            return {"ok": True}
        elif path == "/sperren":
            self.blocked = sorted(set(self.blocked) - {body["adresse"]} | ({body["adresse"]} if body["an"] else set()))
        return self.state(device)

    def put(self, data, only=None, raw=None):
        for device, key in self.keys.items():
            if only in (None, device):
                self.number += 1
                self.boxes[device].append({"id": 10 ** 9 + self.number, "art": "fediverse", "blob": b64(raw if raw is not None else sealed(key, device, data))})


def note(n, text="Hallo", who=MAX, **more):
    return {"t": "nachricht", **who, "name": "Max Mustermann", "id": f"https://b.example/notes/{n}", "at": 1_700_000_000 + n, "text": text, **more}


class Fedi(test_account.Base):
    def setUp(self):
        super().setUp()
        self.bridge = Bridge()
        self.erika = self.bridge.on(self.person("erika"))
        self.erika.fedi_on(" Erika  Mustermann ")
        self.assertEqual(self.erika.fetch(), [{"chat": None, "settings": True}])          # the window looks anew

    def begin(self, account=None):
        account = account or self.erika
        return account.fedi_start(account.fedi_search(" @Max@B.example "))

    def told(self, *data, account=None):
        account = account or self.erika
        news = []
        for one in data:
            self.bridge.put(one, only=account.device_id)
        news = account.fetch()
        return news

    # ---------------------------------------------------------------- on, off, writing

    def test_on_and_off(self):
        self.assertTrue(self.erika.fedi_ready())
        self.assertEqual(self.bridge.name, "Erika Mustermann")
        key = self.bridge.keys[self.erika.device_id]
        self.erika.fedi_off()
        self.assertFalse(self.erika.fedi_ready())
        self.assertEqual((self.erika.fedi["pause"], self.erika.fedi["name"], self.erika.fedi["adresse"]), (True, "Erika Mustermann", "erika@a.example"))
        self.erika.fedi_delete()
        self.assertEqual((self.erika.fedi["an"], self.erika.fedi["pause"], self.erika.fedi["name"]), (False, False, ""))
        self.erika.fedi_on("Erika")
        self.assertEqual(self.bridge.keys[self.erika.device_id], key, "something may still wait for the old key")
        with self.assertRaises(LiChatError):
            self.erika.fedi_on("\n\u202e ")

    def test_write_and_what_becomes_of_it(self):
        cid = self.begin()
        self.assertEqual(cid, "fedi:max@b.example")
        self.assertEqual(self.erika.title(cid), "Max Mustermann x")           # one line, nothing that looks like an address
        said = self.erika.fedi_send(cid, " Guten Tag ")
        self.assertEqual(self.bridge.sent, [{**MAX, "id": said["mid"], "text": "Guten Tag"}])
        self.assertEqual(self.erika.tick(cid, said)[0], "gesendet")
        self.told({"t": "zustellung", "id": said["mid"], "stand": "zugestellt"})
        self.assertEqual(self.erika.tick(cid, self.erika.find_message(cid, said["mid"]))[0], "zugestellt")
        self.told({"t": "zustellung", "id": said["mid"], "stand": "gescheitert", "grund": "neustart"})
        self.assertEqual(self.erika.find_message(cid, said["mid"])["status"], "zugestellt", "there is there")
        self.told(note(1, "Moin", at=int(time.time()), antwort_mid=said["mid"]))
        self.assertNotIn("antwort", self.erika.chats[cid]["messages"][-1], "no quote of the line above")
        self.erika.fedi_send(cid, "Und selbst?")
        self.assertEqual(self.bridge.sent[-1]["antwort_auf"], "https://b.example/notes/1")
        before = self.bridge.sent[-1]["id"]
        self.erika.fedi_send(cid, "Noch etwas")            # to my own as well: otherwise each is a conversation of its own there
        self.assertEqual((self.bridge.sent[-1]["antwort_mid"], "antwort_auf" in self.bridge.sent[-1]), (before, False))
        with self.assertRaises(LiChatError):
            self.erika.fedi_send(cid, "x" * 5001)
        self.erika.fedi_send(cid, "😀" * 5000)            # codepoints, not bytes
        again = self.reopen(self.erika)
        self.assertEqual(len(again.chats[cid]["messages"]), 5)

    def test_no_connection_same_mid(self):
        cid = self.begin()
        self.bridge.refuse = LiChatError("Keine Verbindung")
        with self.assertRaises(LiChatError):
            self.erika.fedi_send(cid, "eins")
        mid = self.erika.chats[cid]["messages"][-1]["mid"]
        self.bridge.refuse, self.bridge.lose_answer = None, True
        self.assertEqual(self.erika.resend_failed(), 0)          # it got there, the answer did not get back
        self.bridge.lose_answer = False
        self.assertEqual(self.erika.resend_failed(), 1)
        self.assertEqual([b["id"] for b in self.bridge.sent], [mid])
        self.assertEqual(self.erika.resend_failed(), 0)

    def test_what_waited_makes_one_thread(self):
        """Several written without a connection: each refers to the one before, not all to the same (Michelle 27.12.)."""
        cid = self.begin()
        self.bridge.refuse = LiChatError("Keine Verbindung")
        for text in ("eins", "zwei", "drei"):
            with self.assertRaises(LiChatError):
                self.erika.fedi_send(cid, text)
        waiting = self.erika.chats[cid]["messages"][-3:]
        for n, m in enumerate(waiting):
            m["at"] -= 30 - n
        self.bridge.refuse = None
        before = len(self.bridge.sent)
        self.assertEqual(self.erika.fedi_resend(), 3)
        sent = self.bridge.sent[before:]
        self.assertEqual([b["text"] for b in sent], ["eins", "zwei", "drei"])
        self.assertEqual([b.get("antwort_mid") for b in sent[1:]], [b["id"] for b in sent[:2]])
        self.assertTrue(all(m["raus_um"] > m["at"] for m in waiting))

    def test_given_up_only_by_hand_with_a_new_mid(self):
        cid = self.begin()
        mid = self.erika.fedi_send(cid, "eins")["mid"]
        self.told({"t": "zustellung", "id": mid, "stand": "gescheitert", "grund": "nicht_erreichbar"})
        self.assertEqual(self.erika.tick(cid, self.erika.find_message(cid, mid))[0], "fehler")
        self.assertEqual(self.erika.resend_failed(), 0)
        self.assertEqual(len(self.bridge.sent), 1)
        new = self.erika.fedi_retry(cid, mid)
        self.assertNotEqual(new["mid"], mid)
        self.assertNotIn("gescheitert", new)
        self.assertEqual([b["id"] for b in self.bridge.sent], [mid, new["mid"]])
        self.assertEqual(len(self.erika.chats[cid]["messages"]), 1)

    def test_too_many_waits(self):
        cid = self.begin()
        self.bridge.refuse = self.bridge.no("zu_viele", 429, warten=300)
        with self.assertRaises(LiChatError):
            self.erika.fedi_send(cid, "eins")
        self.bridge.refuse = None
        self.assertEqual(self.erika.fedi_resend(), 0)
        self.assertEqual(self.erika.fedi_resend(now=int(time.time()) + 301), 1)

    def test_refused_for_good(self):
        cid = self.begin()
        self.bridge.refuse = self.bridge.no("neues_konto")
        with self.assertRaisesRegex(LiChatError, "ein anderer Account"):
            self.erika.fedi_send(cid, "eins")
        self.assertTrue(self.erika.chats[cid]["weg"])
        self.bridge.refuse = None
        self.assertEqual(self.erika.fedi_resend(), 0)
        with self.assertRaises(LiChatError):
            self.erika.fedi_send(cid, "zwei")
        self.assertEqual(self.bridge.sent, [])

    # ---------------------------------------------------------------- never from one net into the other

    def test_what_only_lichat_has_is_refused(self):
        bernd = self.person("bernd")
        pair = self.erika.start(["bernd"])
        self.erika.send(pair, "geheim")
        mid = self.erika.chats[pair]["messages"][-1]["mid"]
        cid = self.begin()
        own = self.erika.fedi_send(cid, "offen")["mid"]
        self.told(note(1))
        theirs = self.erika.chats[cid]["messages"][-1]["mid"]
        before, posted = json.dumps(self.erika.chats[cid], sort_keys=True), len(self.bridge.sent)
        e, poll = self.erika, {"frage": "?", "antworten": ["a", "b"], "mehrfach": False}
        packets = []
        e._post = lambda *a, **k: packets.append(a)
        for what, tried in {
                "send": lambda: e.send(cid, "x"), "later": lambda: e.send(cid, "x", later=time.time() + 99), "poll": lambda: e.send_poll(cid, poll),
                "react": lambda: e.react(cid, theirs, "👍"), "edit": lambda: e.edit(cid, own, "y"), "unsend": lambda: e.unsend(cid, own),
                "into": lambda: e.forward(pair, mid, cid), "out": lambda: e.forward(cid, theirs, pair), "into, named": lambda: e.forward(pair, mid, to_cid=cid),
                "attachment": lambda: e.send_attachment(cid, b"x", "x.txt", "text/plain", "datei"), "photos": lambda: e.set_draft_photos(cid, [b"x"]),
                "sticker": lambda: e.send_sticker(cid, "x"), "pin": lambda: e.pin_message(cid, own), "star": lambda: e.star(cid, own), "add": lambda: e.add(cid, ["bernd"]),
                "remove": lambda: e.remove(cid, ["bernd"]), "rename": lambda: e.rename(cid, "x"), "leave": lambda: e.leave(cid),
                "retry": lambda: e.retry(cid, own), "sound": lambda: e.sound_open(cid), "raw": lambda: e._group_message(cid, {"t": "text"})}.items():
            with self.subTest(what), self.assertRaisesRegex(LiChatError, "nur in LiChat"):
                tried()
        e.typing(cid)
        e.mark_read(cid)
        self.assertEqual(packets, [])
        self.assertEqual(len(self.bridge.sent), posted)
        after = {**json.loads(before), "gelesen_mid": theirs}
        after.pop("gelesen_hier")
        self.assertEqual(after, e.chats[cid])
        for message in e.chats[cid]["messages"]:
            self.assertFalse(e.can_edit(message) or e.can_unsend(message) or e.can_forward(message) or e.can_vote(cid, message))
        self.assertFalse(e.sound_possible(cid) or e.sound_possible(cid, "bt"))
        with self.assertRaisesRegex(LiChatError, "kein Fediverse"):
            e.fedi_send(pair, "x")
        self.assertEqual(len(bernd.fetch()), 2)

    def test_two_nets_two_people(self):
        self.begin()
        self.assertEqual(self.erika.known_people(), [])
        self.assertEqual(self.erika.display("fedi:max@b.example"), "max@b.example")
        self.assertIsNone(self.erika.person_of("fedi:max@b.example"))

    def test_entry_is_only_what_the_server_calls_it(self):
        """An MLS packet marked „fediverse“, a Fediverse packet without the mark, a mark nobody knows: nothing shows, all acknowledged."""
        cid = self.begin()
        self.erika.fedi_send(cid, "x")
        box = self.bridge.boxes[self.erika.device_id]
        good = b64(sealed(self.bridge.keys[self.erika.device_id], self.erika.device_id, note(1)))
        box += [{"id": 2 * 10 ** 9, "blob": good}, {"id": 2 * 10 ** 9 + 1, "art": "neu", "blob": good}, {"id": 2 * 10 ** 9 + 2, "art": "fediverse", "blob": "%%"},
                {"id": 2 * 10 ** 9 + 3, "art": "fediverse", "blob": b64(b"\x01" + os.urandom(2000))}]
        self.erika.fetch()
        self.assertEqual(len(self.erika.chats[cid]["messages"]), 1)
        self.assertEqual(self.bridge.boxes[self.erika.device_id], [])

    # ---------------------------------------------------------------- requests

    def test_request(self):
        news = self.told(note(1, "Kennst du mich?"), note(2))
        cid = "fedi:max@b.example"
        self.assertEqual(news, [{"chat": cid, "fedi_anfrage": True}])           # once, and without what it says
        self.assertEqual(self.erika.fedi_requests, [cid])
        self.assertNotIn(cid, self.erika.visible_chats())
        with self.assertRaises(LiChatError):
            self.erika.fedi_send(cid, "x")
        self.erika.fedi_accept(cid)
        self.assertIn(cid, self.erika.filtered())
        self.assertEqual(len(self.erika.chats[cid]["messages"]), 2)
        self.assertEqual(self.told(note(3, "Schön"))[0]["text"], "Schön")
        self.erika.delete_chat(cid)
        self.told(note(4))
        self.assertEqual(self.erika.fedi_requests, [cid], "deleted: forgotten that I knew them")
        self.erika.fedi_decline(cid)
        self.assertNotIn(cid, self.erika.chats)

    def test_limits_of_requests(self):
        self.told(*[note(n) for n in range(25)])
        self.assertEqual([m["at"] for m in self.erika.chats["fedi:max@b.example"]["messages"]], [1_700_000_000 + n for n in range(5, 25)])
        self.told(*[note(100 + n, who={"adresse": f"p{n}@c.example", "wer": f"https://c.example/{n}"}) for n in range(55)])
        self.assertEqual(len(self.erika.fedi_requests), 50)
        self.assertNotIn("fedi:max@b.example", self.erika.chats)

    def test_block(self):
        self.told(note(1))
        self.erika.fedi_block(MAX["adresse"], who=MAX["wer"])
        self.assertEqual(self.bridge.calls[-1][2], {**MAX, "an": True})
        self.erika.fedi_block(MAX["adresse"], False, MAX["wer"])
        self.erika.fedi_block("b.example", who=MAX["wer"])
        self.assertEqual(self.bridge.calls[-1][2], {"adresse": "b.example", "an": True})
        self.assertEqual(self.erika.fedi_requests, [])
        self.erika.fetch()
        self.assertEqual(self.told(note(2), note(3, who={"adresse": "x@sub.b.example", "wer": "https://sub.b.example/x"}),
                                   note(4, who={"adresse": "y@firma.example", "wer": "https://social.b.example/y"})), [])
        self.assertEqual(self.erika.fedi_requests, [])
        self.erika.fedi_block("b.example", False)
        self.told(note(5))
        self.assertEqual(len(self.erika.fedi_requests), 1)

    # ---------------------------------------------------------------- the same person, their changes

    def test_another_account_behind_the_address(self):
        cid = self.begin()
        self.told(note(1, "alt"))
        self.told(note(2, "neu", who=OTHER))
        new = self.erika.fedi_requests[0]
        self.assertRegex(new, r"^fedi:max@b\.example#[0-9a-f]{8}$")
        self.assertTrue(self.erika.chats[cid]["weg"])
        self.assertFalse(self.erika.fedi_can_write(cid))
        self.assertEqual([m["text"] for m in self.erika.chats[cid]["messages"]], ["alt", fedi.OTHER_ACCOUNT])
        self.told({"t": "geloescht", **OTHER, "id": "https://b.example/notes/1"})
        self.assertEqual(self.erika.chats[cid]["messages"][0]["text"], "alt", "not theirs to delete")

    def test_changed_and_deleted(self):
        cid = self.begin()
        first, second = note(1, "eins"), note(2, "zwei")
        self.told(first, first, second)
        self.assertEqual(len(self.erika.chats[cid]["messages"]), 2)
        def change(n, at, text, **more):
            return {**note(n, text, **more), "t": "geaendert", "at": 1_700_000_000 + at}
        self.assertEqual(self.told(change(1, 50, "drei", hinweis="Vorsicht"))[0]["edited"], self.erika.chats[cid]["messages"][0]["mid"])
        self.assertEqual(self.told(change(1, 40, "älter"), change(1, 50, "drei", hinweis="Vorsicht")), [])
        self.assertEqual(len(self.told(change(1, 50, "vier"), change(1, 50, "drei", hinweis="Vorsicht"))), 2, "same second: the later one")
        message = self.erika.chats[cid]["messages"][0]
        self.assertEqual((message["text"], message["bearbeitet"][0]["text"], self.erika.describe(message)), ("drei", "eins", "Vorsicht"))
        self.told(change(3, 70, "später"), change(3, 60, "früher"), note(3, "zuerst"))        # the change was quicker
        self.assertEqual(self.erika.chats[cid]["messages"][-1]["text"], "später")
        self.assertEqual(self.erika.profiles["fedi_frueh_geaendert"], [])
        self.told({"t": "geloescht", **MAX, "id": second["id"]})
        self.assertTrue(self.erika.chats[cid]["messages"][1]["zurueckgerufen"])
        self.assertEqual(self.told(change(2, 99, "wieder da"), {"t": "geloescht", **MAX, "id": "https://b.example/notes/99"}), [])
        self.told({"t": "konto_weg", **MAX})
        self.assertFalse(self.erika.fedi_can_write(cid))
        self.assertEqual(self.told(note(9)), [])

    def test_what_does_not_fit(self):
        cid = self.begin()
        for broken in ({"at": "gestern"}, {"at": True}, {"at": -1}, {"text": 5}, {"id": "x" * 501}, {"id": ""}, {"id": 5}, {"wer": "http://b.example/x"},
                       {"wer": "https://b.example\\@c.example/"}, {"adresse": "max"}, {"adresse": "ma x@b.example"}, {"t": "neu"}, {"t": None}):
            with self.subTest(broken):
                self.assertEqual(self.told({**note(1), **broken}), [])
        key = self.bridge.keys[self.erika.device_id]
        self.bridge.put(None, raw=sealed(key, "0" * 32, note(1)))             # for another device
        self.bridge.put(None, raw=sealed(key, self.erika.device_id, note(1))[:-1])
        self.assertEqual(self.erika.fetch(), [])
        self.assertEqual(self.erika.chats[cid]["messages"], [])
        links = [{"art": "bild", "url": "https://b.example/1.png", "alt": "a" * 2000}, {"art": "böse", "url": "https://b.example/2"},
                 {"art": "bild", "url": "http://b.example/3"}, {"art": "bild", "url": "https://bank.example@b.example/4"}, "x",
                 {"art": "bild", "url": "https://b.example/" + "x" * 2000}, *[{"art": "bild", "url": f"https://b.example/{n}"} for n in range(30)]]
        self.told(note(1, "ü" * 20_001, hinweis="Zeile\nzwei " + "x" * 300, anhaenge=links))
        message = self.erika.chats[cid]["messages"][0]
        self.assertEqual((len(message["text"]), message["gekuerzt"], len(message["hinweis"])), (20_000, True, 200))
        self.assertTrue(message["hinweis"].startswith("Zeile zwei"))
        self.assertEqual([a["art"] for a in message["anhaenge"][:2]], ["bild", "datei"])
        self.assertEqual(len(message["anhaenge"][0]["alt"]), 1500)
        self.assertLessEqual(len(message["anhaenge"]), 16)
        self.assertEqual({fedi.server_of(a) for a in message["anhaenge"]}, {"b.example"})


class SharedCases(test_account.Base):
    """shared/fediverse/faelle.json: Android is held to the same."""
    CASES = json.loads((Path(__file__).resolve().parents[2] / "shared/fediverse/faelle.json").read_text())

    def shown(self, account):
        found = []
        for _, chat in account._fedi_chats():
            messages = []
            for m in sorted((m for m in chat["messages"] if not m.get("system") and not m.get("geloescht")), key=lambda m: m["at"]):
                mine = m["from"] == account.username
                messages.append({"von": "ich" if mine else "sie", "text": m["text"], **({"status": m["status"]} if mine else {}),
                                 **{k: m[k] for k in ("hinweis", "anhaenge", "gescheitert") if m.get(k)}, **({"antwort": m["antwort"]["text"]} if m.get("antwort") else {}),
                                 **({"bearbeitet": True} if m.get("bearbeitet") else {}), **({"geloescht": True} if m.get("zurueckgerufen") else {})})
            found.append({"adresse": chat["adresse"], "wer": chat["wer"], "name": chat["title"], "anfrage": bool(chat.get("anfrage")), "weg": bool(chat.get("weg")), "nachrichten": messages})
        return sorted(found, key=lambda c: c["wer"])

    def test_conversations(self):
        account = self.person("erika")
        for case in self.CASES["gespraeche"]:
            for order in itertools.permutations(case["schritte"]) if case.get("jede_reihenfolge") else [case["schritte"]]:
                with self.subTest(case["name"], order=[(s["t"], s.get("at")) for s in order][:6]):
                    account.chats.clear()
                    account.profiles.clear()
                    account.profiles["people"] = {}
                    for step in order:
                        account._own_fedi(step) if step["t"].startswith("fedi_") else account._fedi_take(step)
                    self.assertEqual(self.shown(account), sorted(case["ergebnis"], key=lambda c: c["wer"]))

    def test_what_a_new_message_refers_to(self):
        account = self.person("erika")
        for case in self.CASES["bezug"]:
            messages = [{**m, "from": "erika" if m.get("von") == "ich" else "max@b.example"} for m in case["nachrichten"]]
            self.assertEqual(account._fedi_before({"messages": messages}), case["bezug"], case["name"])

    def test_the_rest(self):
        account = self.person("erika")
        for case in self.CASES["mids"]:
            self.assertEqual(fedi.mid_of(case["wer"], case["id"]), case["mid"])
        for case in self.CASES["adressen"]:
            self.assertEqual(fedi.typed_address(case["getippt"]), case["adresse"], case)
        for case in self.CASES["gesperrt"]:
            account.profiles["fedi"] = {"an": True, "gesperrt": case["gesperrt"]}
            self.assertEqual(account._fedi_is_blocked(case["adresse"], case["wer"]), case["trifft"], case)


class OwnDevices(test_account.Base):
    link = test_account.Devices.link

    def setUp(self):
        super().setUp()
        self.bridge = Bridge()
        self.phone = self.bridge.on(self.person("erika"))
        self.phone.fedi_on("Erika Mustermann")
        self.cid = self.phone.fedi_start(self.phone.fedi_search("max@b.example"))

    def both(self):
        for _ in range(3):
            self.phone.fetch()
            self.laptop.fetch()

    def second(self):
        self.laptop = self.bridge.on(self.link(self.phone))
        self.both()
        return self.laptop

    def test_new_device_gets_everything_and_joins_by_itself(self):
        self.phone.fedi_send(self.cid, "vorher")
        self.bridge.put(note(1, "Antwort"))
        self.bridge.put(note(2, who={"adresse": "neu@c.example", "wer": "https://c.example/neu"}))
        self.phone.fetch()
        self.bridge.refuse = LiChatError("Keine Verbindung")
        with self.assertRaises(LiChatError):
            self.phone.fedi_send(self.cid, "noch nicht draußen")
        self.bridge.refuse = None
        laptop = self.second()
        self.assertTrue(laptop.fedi_ready())
        self.assertEqual([m["text"] for m in laptop.chats[self.cid]["messages"]], ["vorher", "Antwort"])
        self.assertEqual(laptop.chats[self.cid]["removed"], "fediverse")
        self.assertEqual(laptop.fedi_requests, ["fedi:neu@c.example"])
        self.assertNotEqual(laptop.profiles["fedi_schluessel"], self.phone.profiles["fedi_schluessel"])
        self.assertEqual(self.phone.resend_failed(), 1)
        self.both()
        self.assertEqual([m["text"] for m in laptop.chats[self.cid]["messages"]], ["vorher", "Antwort", "noch nicht draußen"])
        self.assertEqual(laptop.resend_failed(), 0)
        self.assertEqual(len(self.bridge.sent), 2)

    def test_sent_again_replaces_the_old_one_everywhere(self):
        laptop = self.second()
        first = self.phone.fedi_send(self.cid, "eins")["mid"]
        self.both()
        self.bridge.put({"t": "zustellung", "id": first, "stand": "gescheitert", "grund": "neustart"})
        self.both()
        self.assertEqual(laptop.chats[self.cid]["messages"][-1]["gescheitert"], "neustart")
        self.bridge.refuse = self.bridge.no("nicht_erreichbar", 502)           # twice in vain: my laptop only knows the first
        mid = first
        for _ in range(2):
            with self.assertRaises(LiChatError):
                self.phone.fedi_retry(self.cid, mid)
            mid = self.phone.chats[self.cid]["messages"][-1]["mid"]
        self.bridge.refuse = None
        for _ in range(2):                                                      # and once more after that one failed as well
            mid = self.phone.fedi_retry(self.cid, mid)["mid"]
            self.both()
            self.assertEqual([(m["mid"], m["status"]) for m in laptop.chats[self.cid]["messages"]], [(mid, "gesendet")])
            self.bridge.put({"t": "zustellung", "id": mid, "stand": "gescheitert", "grund": "neustart"})
            self.both()
        self.assertEqual(len(self.phone.chats[self.cid]["messages"]), 1)
        self.assertNotIn("ersetzt", self.phone.chats[self.cid]["messages"][0])

    def test_refers_to_the_last_one_on_every_device(self):
        laptop = self.second()
        first = self.phone.fedi_send(self.cid, "eins")["mid"]
        self.both()
        second = laptop.fedi_send(self.cid, "zwei")["mid"]
        self.assertEqual(self.bridge.sent[-1]["antwort_mid"], first)
        self.both()
        self.assertEqual(self.phone.find_message(self.cid, second)["antwort_mid"], first)
        self.bridge.put({"t": "zustellung", "id": second, "stand": "gescheitert", "grund": "neustart"})
        self.bridge.put(note(1, "drei", at=int(time.time()) + 5))
        self.both()
        self.phone.fedi_retry(self.cid, second)            # anew: to what is the last one now
        self.assertEqual((self.bridge.sent[-1].get("antwort_auf"), "antwort_mid" in self.bridge.sent[-1]), ("https://b.example/notes/1", False))
        self.bridge.refuse = self.bridge.no("zu_viele", 429)            # never got out: same mid, and it refers to what is last when it leaves
        with self.assertRaises(LiChatError):
            self.phone.fedi_send(self.cid, "vier")
        waiting = dict(self.phone.chats[self.cid]["messages"][-1])
        self.bridge.refuse = None
        self.bridge.put(note(2, "fünf", at=int(time.time()) + 9))
        self.both()
        self.phone.fedi_retry(self.cid, waiting["mid"])
        self.assertEqual({k: self.bridge.sent[-1].get(k) for k in ("id", "antwort_auf")}, {"id": waiting["mid"], "antwort_auf": "https://b.example/notes/2"})

    def test_an_older_lichat_makes_no_ordinary_conversation_of_it(self):
        self.phone.fedi_send(self.cid, "offen")
        archive, dumps = {}, json.dumps
        def seen(data, *args, **kwargs):
            if isinstance(data, dict) and "fediverse" in data and "chats" in data:
                archive.update(data)
            return dumps(data, *args, **kwargs)
        account_json = test_account.account_module.json
        account_json.dumps, before = seen, account_json.dumps
        try:
            self.second()
        finally:
            account_json.dumps = before
        self.assertEqual(len(archive["fediverse"]), 1)
        self.assertFalse([c for c in archive["chats"] if c.startswith("fedi:")])
        self.assertFalse([k for k in archive["profile"] if k.startswith("fedi")])

    def test_what_i_do_here_is_there_too(self):
        laptop = self.second()
        said = self.phone.fedi_send(self.cid, "vom Handy")
        for only in self.bridge.keys:                       # the note is quicker than my other device
            self.bridge.put({"t": "zustellung", "id": said["mid"], "stand": "zugestellt"}, only=only)
        laptop.profiles["fedi_frueh_stand"] = []
        self.both()
        self.assertEqual([(m["text"], m["status"]) for m in laptop.chats[self.cid]["messages"]], [("vom Handy", "zugestellt")])
        self.bridge.put(note(1))
        self.both()
        self.assertEqual((self.phone.unread(self.cid), laptop.unread(self.cid)), (1, 1))
        self.phone.mark_read(self.cid)
        self.both()
        self.assertEqual(laptop.unread(self.cid), 0)
        asks = {"adresse": "neu@c.example", "wer": "https://c.example/neu"}
        self.bridge.put(note(2, who=asks))
        self.both()
        self.phone.fedi_accept(self.phone.fedi_requests[0])
        self.both()
        self.assertEqual(laptop.fedi_requests, [])
        laptop.delete_chat("fedi:neu@c.example")
        self.both()
        self.assertTrue(self.phone.chats["fedi:neu@c.example"]["geloescht"])
        laptop.fedi_off()
        self.both()
        self.assertFalse(self.phone.fedi_ready())

    def test_the_same_person_under_another_cid(self):
        """The phone knew the account before; the laptop hears only of the new one. Everything still finds its place."""
        laptop = self.second()
        del laptop.chats[self.cid]
        laptop.save()
        self.bridge.put(note(1, "neu", who=OTHER))
        self.both()
        there, here = self.phone.fedi_requests[0], laptop.fedi_requests[0]
        self.assertNotEqual(there, here)
        laptop.fedi_accept(here)
        laptop.fedi_send(here, "Hallo neu")
        laptop.mark_read(here)
        self.both()
        self.assertEqual([m["text"] for m in self.phone.chats[there]["messages"]], ["neu", "Hallo neu"])
        self.assertEqual((self.phone.fedi_requests, self.phone.unread(there)), ([], 0))
        self.assertEqual(len([m for m in self.phone.chats[self.cid]["messages"] if not m.get("system")]), 0)

    def test_what_my_other_devices_could_not_hear_is_told_later(self):
        laptop = self.second()
        post, self.phone._post = self.phone._post, None
        def down(*args, **kwargs):
            raise LiChatError("Keine Verbindung")
        self.phone._post = down
        self.phone.fedi_send(self.cid, "nur hier")
        self.assertEqual([p["t"] for p in self.phone.profiles["eigen_wartet"]].count("fedi_gesendet"), 1)          # with everything else that waits for them
        self.phone._post = post
        self.both()
        self.assertEqual(laptop.chats[self.cid]["messages"][-1]["text"], "nur hier")
        self.assertEqual([m["text"] for m in laptop.chats[self.cid]["messages"]].count("nur hier"), 1)
        self.assertFalse(self.phone.profiles.get("fedi_offen") or self.phone.profiles.get("eigen_wartet"))


if __name__ == "__main__":
    unittest.main()
