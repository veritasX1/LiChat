"""Polls (f076): the rules, held to shared/umfragen/faelle.json like Android's."""

import json
import random
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from lichat import umfrage  # noqa: E402

CASES = json.loads((HERE.parent.parent / "shared/umfragen/faelle.json").read_text())


class Rules(unittest.TestCase):
    def test_valid(self):
        for case in CASES["umfragen"]:
            with self.subTest(case["name"]):
                self.assertEqual(umfrage.received(case["umfrage"], case["text"]), case["umfrage"] if case["gueltig"] else None)

    def test_counted_in_every_order(self):
        poll, chance = CASES["auswertung_umfrage"], random.Random(76)
        for case in CASES["auswertungen"]:
            events = case["ereignisse"]
            for order in (events, events[::-1], *(chance.sample(events, len(events)) for _ in range(20))):
                message = {"from": poll["von"], "at": poll["at"], "umfrage": {"frage": poll["frage"], "antworten": poll["antworten"], "mehrfach": case["mehrfach"]}}
                for event in order:
                    take = umfrage.take_vote if event["inhalt"]["t"] == "stimme" else umfrage.take_end
                    take(message, event["von"], event["inhalt"])
                with self.subTest(case["name"]):
                    self.assertEqual((umfrage.counted(message), (message.get("umfrage_ende") or {}).get("at")), (case["ergebnis"], case["ende"]))

    def test_made(self):
        self.assertEqual(umfrage.made(" Wann? ", ["Ja ", "", "Nein"], False), {"frage": "Wann?", "antworten": ["Ja", "Nein"], "mehrfach": False})
        for question, answers, said in (("", ["a", "b"], "Frage"), ("F", ["a", " "], "zwei"), ("F", ["a", "a "], "gleich"), ("F" * 201, ["a", "b"], "200"),
                                        ("F", ["a" * 101, "b"], "100"), ("F", list("abcdefghijklm"), "12"), ("F\nG", ["a", "b"], "Zeichen"), ("F", ["\u202ea", "b"], "Zeichen")):
            with self.assertRaisesRegex(umfrage.PollError, said):
                umfrage.made(question, answers, False)

    def test_times(self):
        message = {"at": 1000, "stimmen": {"max": [{"at": 1500, "wahl": [0]}], "moritz": [{"at": 1100, "wahl": [0]}, {"at": 1200, "wahl": []}]}}
        self.assertEqual([umfrage.vote_time(message, *a) for a in (("erika", 900), ("erika", 1200), ("max", 1200))], [1000, 1200, 1501])
        ends = [umfrage.made_end(message, now) for now in (900, 1200)]
        self.assertNotEqual(ends[0]["id"], ends[1]["id"])
        self.assertEqual(ends, [{"id": end["id"], "at": at, "stand": {"max": {"at": 1500, "wahl": [0]}}} for end, at in zip(ends, (1000, 1200))], "eine vorgehende Uhr verschiebt das Ende nicht")
        message["stimmen"]["max"][0]["at"] = (1 << 33) - 1
        with self.assertRaisesRegex(umfrage.PollError, "Uhrzeit"):
            umfrage.vote_time(message, "max", 1200)


if __name__ == "__main__":
    unittest.main()
