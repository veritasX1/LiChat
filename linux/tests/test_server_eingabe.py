"""Card bf77cf96: the server field starts empty – complete_server adds the https:// people leave out, the same as
Android's completeServer (ServerInputTest), both against docs/server-eingabe-faelle.json."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "linux"))

from lichat.account import LiChatError, check_server, complete_server  # noqa: E402


class SameAsAndroid(unittest.TestCase):
    def test_cases(self):
        for case in json.loads((ROOT / "docs" / "server-eingabe-faelle.json").read_text())["faelle"]:
            with self.subTest(case["ein"]):
                self.assertEqual(complete_server(case["ein"]), case["aus"])

    def test_http_still_refused(self):
        # completing never makes plain http acceptable – check_server still says no
        with self.assertRaises(LiChatError):
            check_server(complete_server("http://chat.example.org"))


class NoBuiltInServer(unittest.TestCase):
    def test_setup_has_no_default_server(self):
        source = (ROOT / "linux" / "lichat" / "app.py").read_text()
        self.assertNotIn('text="https://exampleserver.lisoftware.de"', source)
        self.assertNotIn('else "https://exampleserver.lisoftware.de"', source)


if __name__ == "__main__":
    unittest.main()
