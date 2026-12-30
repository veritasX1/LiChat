"""What stands under my messages: whose receipt counts (4e727b92, shared/haken/faelle.json) and what still waits (5eb4116a).

    cd linux && python3 -m unittest discover -s tests
"""

import json
import time
import unittest
from unittest import mock

from test_account import ROOT, Base
from lichat.account import Account
from lichat_server.store import Store


class Shared(Base):
    def test_cases(self):
        cases = json.loads((ROOT / "shared" / "haken" / "faelle.json").read_text())
        self.assertGreaterEqual(len(cases["faelle"]), 16)
        me = self.person(cases["ich"])
        me.profiles["lesebestaetigungen"] = True
        for case in cases["faelle"]:
            with self.subTest(case["fall"]):
                chat = me.chats["probe"] = {"title": "", "roster": {}, "messages": []}
                messages = {}
                for step in case["schritte"]:
                    if "liste" in step:
                        me._who_is_in(chat, step["liste"])
                        chat["roster"] = {name: ["g-" + name] for name in step["liste"]}
                    elif "wieder_aufgenommen" in step:
                        me._emptied(chat)
                    elif "neuer_versuch" in step:
                        message = messages[step["neuer_versuch"]]
                        message["status"] = "gesendet"
                        message.pop("kein_platz", None)
                    elif "quittung" in step:
                        messages[step["nachricht"]].setdefault(step["quittung"], {})[step["von"]] = 5
                    else:
                        state = step["zustand"]
                        message = {"mid": step["nachricht"], "from": me.username, "text": "x", "at": 1, "status": {"kein_platz": "gesendet", "fehler_kein_platz": "fehler"}.get(state, state)}
                        if state.endswith("kein_platz"):
                            message["kein_platz"] = {"an": ["g"], "ganz": [], "da": True}
                        messages[step["nachricht"]] = message
                        chat["messages"].append(message)
                for mid, wanted in case["erwartet"].items():
                    self.assertEqual((messages[mid].get("an"), me.tick("probe", messages[mid])[0]), (wanted["an"], wanted["haken"]), mid)


class Full(Base):
    def setUp(self):
        super().setUp()
        self.full, real = set(), Store._deliver

        def deliver(store, to, blob, kind=None):
            known, unknown, full = real(store, [d for d in to if d not in self.full], blob, kind)
            return known, unknown, full + [d for d in to if d in self.full]
        patch = mock.patch.object(Store, "_deliver", deliver)
        patch.start()
        self.addCleanup(patch.stop)
        self.erika, self.max, self.otto = map(self.person, ("erika", "max", "otto"))
        self.cid = self.erika.start(["max", "otto"], "Verein")
        for account in (self.max, self.otto, self.erika):
            account.fetch()

    def state(self, account, text):
        return account.tick(self.cid, next(m for m in account.chats[self.cid]["messages"] if m["text"] == text))[0]

    def flush(self, account):
        account._full.clear()
        account.fetch()


class WhoCounts(Full):
    def test_somebody_new_changes_nothing_before(self):
        self.erika.send(self.cid, "alt")
        self.max.fetch()
        self.otto.fetch()
        self.erika.fetch()
        self.assertEqual(self.state(self.erika, "alt"), "zugestellt")
        self.person("lena")
        self.otto.add(self.cid, ["lena"])
        self.erika.fetch()
        self.assertEqual(len(self.erika.chats[self.cid]["roster"]), 4)
        self.assertEqual(self.state(self.erika, "alt"), "zugestellt")
        old = next(m for m in self.erika.chats[self.cid]["messages"] if m["text"] == "alt")
        self.assertEqual([p[0] for p in self.erika.message_info(self.cid, old["mid"])["personen"]], ["max", "otto"])
        self.erika.send(self.cid, "neu")          # lena counts for this one
        self.max.fetch()
        self.otto.fetch()
        self.erika.fetch()
        self.assertEqual(self.state(self.erika, "neu"), "gesendet")
        Account(self.root / "geraete" / "lena").fetch()
        self.erika.fetch()
        self.assertEqual(self.state(self.erika, "neu"), "zugestellt")

    def test_i_bring_somebody_in(self):
        self.erika.send(self.cid, "alt")
        self.max.fetch()
        self.otto.fetch()
        self.erika.fetch()
        self.person("lena")
        self.erika.add(self.cid, ["lena"])
        self.assertEqual(self.state(self.erika, "alt"), "zugestellt")

    def test_a_new_list_filled_by_itself_marks_nothing(self):
        """A linked device: the messages are there, who is in it comes one by one."""
        self.erika.send(self.cid, "alt")
        with self.erika.lock:
            self.erika.chats[self.cid]["roster"] = {}
        self.erika._complete_roster(self.cid, bare=True)
        self.assertEqual(sorted(self.erika.chats[self.cid]["roster"]), ["erika", "max", "otto"])
        self.assertNotIn("an", self.erika.chats[self.cid]["messages"][-1])

    def test_ten_thousand_messages(self):
        chat = self.erika.chats[self.cid]
        chat["messages"] = [{"mid": str(i), "from": "erika", "text": "x", "at": i, "status": "gesendet"} for i in range(10000)]
        begun = time.perf_counter()
        self.erika._who_is_in(chat, ["erika", "max", "otto", "lena"])
        self.assertLess(time.perf_counter() - begun, 0.5)
        self.assertEqual(chat["messages"][0]["an"], ["max", "otto"])


class WhatWaits(Full):
    def test_until_there_was_room(self):
        self.full.add(self.max.device_id)
        self.erika.send(self.cid, "während voll")
        self.assertEqual(self.state(self.erika, "während voll"), "unterwegs")
        self.full.clear()
        self.flush(self.erika)
        self.assertFalse(self.erika.profiles["ohne_schluessel"])
        self.assertEqual(self.state(self.erika, "während voll"), "gesendet")
        self.max.fetch()
        self.otto.fetch()
        self.erika.fetch()
        self.assertEqual(self.state(self.erika, "während voll"), "zugestellt")

    def test_two_full_and_one_has_room(self):
        self.full.update((self.max.device_id, self.otto.device_id))
        self.erika.send(self.cid, "beide voll")
        self.full.discard(self.max.device_id)
        self.flush(self.erika)
        self.assertEqual(self.state(self.erika, "beide voll"), "unterwegs")
        self.full.clear()
        self.flush(self.erika)
        self.assertEqual(self.state(self.erika, "beide voll"), "gesendet")

    def test_whoever_it_waited_for_left(self):
        self.full.add(self.max.device_id)
        self.erika.send(self.cid, "für Max")
        self.max.leave(self.cid)
        for _ in range(3):
            self.flush(self.erika)
            self.otto.fetch()
        self.assertNotIn("max", self.erika.members(self.cid))
        self.full.clear()
        self.flush(self.erika)
        self.assertFalse([e for e in self.erika.profiles["ohne_schluessel"] if e.get("was") == "text"])
        self.assertNotIn(self.state(self.erika, "für Max"), ("unterwegs", "fehler"))

    def test_out_before_it_is_marked(self):
        """The queue is empty again before the sender comes to mark the message."""
        self.full.add(self.max.device_id)
        real = Account._post

        def post(account, *args, **more):
            answer = real(account, *args, **more)
            if more.get("kind") == "nachricht":
                self.full.clear()
                account._full.clear()
                account._send_kept()
            return answer
        with mock.patch.object(Account, "_post", post):
            self.erika.send(self.cid, "Wettlauf")
        self.assertEqual(self.state(self.erika, "Wettlauf"), "gesendet")

    def test_a_reaction_that_waits_is_no_message(self):
        self.erika.send(self.cid, "Text")
        mid = self.erika.chats[self.cid]["messages"][-1]["mid"]
        self.full.add(self.max.device_id)
        self.erika.react(self.cid, mid, "👍")
        with self.erika.lock:
            self.erika._waits_now(self.cid, self.erika.find_message(self.cid, mid))
        self.assertEqual(self.state(self.erika, "Text"), "gesendet")

    def test_another_server_has_not_taken_it(self):
        """A mailbox gets room, their server is still out of reach: it goes on waiting. And two packets of one message."""
        self.full.add(self.max.device_id)
        self.erika.send(self.cid, "Text")
        with self.erika.lock:
            message = self.erika.chats[self.cid]["messages"][-1]
            kept = self.erika.profiles["ohne_schluessel"]
            kept.append({**kept[0]})
            first, second = kept
            kept.remove(first)
            self.erika._less_waits(first, ["b.example"])
            self.assertEqual(message["fern_wartet"], ["b.example"])
            kept.remove(second)
            self.erika._less_waits(second)
            self.assertEqual(message["fern_wartet"], ["b.example"])

    def test_marks_from_before(self):
        self.erika.send(self.cid, "von 1.0.75")
        with self.erika.lock:
            self.erika.chats[self.cid]["messages"][-1]["fern_wartet"] = [""]
            self.erika.profiles.pop("wartet_geprueft", None)
            self.erika.profiles["ohne_schluessel"] = [{"to": ["x"], "blob": "AA==", "seit": int(time.time())}]
            self.erika._old_waits()
            self.assertEqual(self.state(self.erika, "von 1.0.75"), "unterwegs")         # whose that packet is nobody knows
            self.erika.profiles["ohne_schluessel"] = []
            self.erika._old_waits()
        self.assertEqual(self.state(self.erika, "von 1.0.75"), "gesendet")

    def test_thirty_days(self):
        for got in (False, True):
            with self.subTest(got=got):
                self.full.add(self.max.device_id)
                text = f"lange {got}"
                self.erika.send(self.cid, text)
                if got:
                    self.otto.fetch()
                    self.flush(self.erika)
                with self.erika.lock:
                    for entry in self.erika.profiles["ohne_schluessel"]:
                        entry["seit"] -= 31 * 86400
                    self.erika.save()
                self.flush(self.erika)
                self.assertEqual(self.state(self.erika, text), "gesendet" if got else "fehler")

    def test_over_a_restart(self):
        self.full.add(self.max.device_id)
        self.erika.send(self.cid, "Neustart")
        self.erika = Account(self.erika.folder)
        self.assertEqual(self.state(self.erika, "Neustart"), "unterwegs")
        self.full.clear()
        self.erika.fetch()
        self.erika = Account(self.erika.folder)
        self.assertEqual(self.state(self.erika, "Neustart"), "gesendet")


if __name__ == "__main__":
    unittest.main()
