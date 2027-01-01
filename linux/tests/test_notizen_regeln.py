"""„Notiz an mich“ (807d3617): the rule both systems share, against shared/notizen/faelle.json."""

import itertools
import json
import unittest
from pathlib import Path

from lichat.notizen import ahead, checksum, put_together

CASES = json.loads((Path(__file__).parents[2] / "shared/notizen/faelle.json").read_text(encoding="utf-8"))
NOW = CASES["jetzt"]
pair = lambda part: (part["messages"], part["weg"])


class Rules(unittest.TestCase):
    def test_cases(self):
        for case in CASES["einordnen"]:
            with self.subTest(case["name"]):
                there = put_together(*pair(case["hier"]), *pair(case["kommt"]), NOW)
                self.assertEqual(there, pair(case["ergebnis"]))
                self.assertEqual(put_together(*there, *pair(case["kommt"]), NOW), there, "noch einmal")

    def test_sums(self):
        for case in CASES["summe"]:
            self.assertEqual(checksum(*pair(case)), case["summe"], case["name"])

    def test_any_order_ends_the_same(self):
        parts = [pair(case[side]) for case in CASES["einordnen"][:16] for side in ("hier", "kommt")]
        for three in itertools.combinations(parts, 3):
            ends = []
            for order in itertools.permutations(three):
                state = [], {}
                for part in order:
                    state = put_together(*state, *part, NOW)
                ends.append((state[0], state[1], checksum(*state)))
            self.assertTrue(all(end == ends[0] for end in ends), three)

    def test_who_is_ahead(self):
        """Only who has something the other lacks sends it back – once both are together, nobody does."""
        for case in CASES["einordnen"]:
            here, come = pair(case["hier"]), pair(case["kommt"])
            then = put_together(*here, *come, NOW)
            self.assertFalse(ahead(*then, *then, NOW), case["name"])
            if checksum(*put_together([], {}, *come, NOW)) == checksum(*then):
                self.assertFalse(ahead(*then, *come, NOW) and then == put_together([], {}, *come, NOW), case["name"])
        note = CASES["einordnen"][0]["kommt"]["messages"]
        self.assertTrue(ahead(note, {}, [], {}, NOW))
        self.assertTrue(ahead([], {note[0]["mid"]: 1000}, note, {}, NOW))
        self.assertFalse(ahead(note, {}, [], {note[0]["mid"]: 1000}, NOW))


if __name__ == "__main__":
    unittest.main()
