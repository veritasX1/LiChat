"""Random input: whatever comes in, the server answers with a sentence and never falls over. The seed is fixed, so that a failure can be repeated
(LICHAT_ZUFALL=<number>: another one, LICHAT_RUNDEN=<number>: longer)."""

import collections
import io
import json
import os
import random
import re
import time
import unittest

from test_api import ApiTest as Api, b64
from lichat_server import fediverse

SEED, ROUNDS = int(os.environ.get("LICHAT_ZUFALL", "20261229")), int(os.environ.get("LICHAT_RUNDEN", "1500"))
WORDS = ["", "a", "erika", "erika@chat.example.org", "../../etc/passwd", "\x00", "\u202e", "ß" * 40, "A" * 70000, "AAAA", "0" * 64, "%00", "' OR 1=1 --", "\ud800"]
KEYS = ("ab adresse aenderung an antwort_auf antwort_mid blob code device einmal eintraege epoche ersetzen fassung fern ganz groesse id identity ids invite "
        "key_package key_packages nachname name offen paket pakete pin schluessel sperren statt teil text to ton username vorname wer zu").split()


class Anything(Api):
    def value(self, r, depth=0):
        kind = r.randrange(11 if depth < 4 else 8)
        if kind < 3:
            return r.choice(WORDS + [self.device, self.other, "0" * 32, "max", [self.other], b64(b"x" * 40)])
        if kind == 3:
            return r.choice([0, -1, 1, 2**31, 2**63, 2**200, 0.5, -1e308])
        if kind < 6:
            return r.choice([None, True, False])
        if kind < 8:
            return "".join(chr(r.randrange(1, 0xD7FF)) for _ in range(r.randrange(30)))
        if kind == 8:
            return [self.value(r, depth + 1) for _ in range(r.randrange(5))]
        return {r.choice(KEYS): self.value(r, depth + 1) for _ in range(r.randrange(7))}

    def path(self, r, pattern):
        """An address this pattern lets through."""
        def part(found):
            form = found[1]
            if form.startswith("[0-9a-f]"):
                size = int(form[9:-1])
                return r.choice([self.device, self.other]) if size == 16 else "".join(r.choice("0123456789abcdef") for _ in range(size))
            if "|" in form:
                return r.choice(form.replace("(?:", "").replace(")?", "|").split("|")) if "(?:" not in form else r.choice(["", "/nachholen"])
            return r.choice(["", "/gesehen"]) if form in ("", "/gesehen") else r.choice(["erika", "max", "ABCD-1234", "x" * 20, "%00", "\x00" * 5, "….."])
        path = re.sub(r"\(\?P<\w+>((?:\(\?:[^)]*\)\??|[^()])*)\)", part, pattern)
        return path.replace("\\.", ".")

    def ask(self, method, path, raw, query="", token=None):
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw), "REMOTE_ADDR": "198.51.100.1",
                   "QUERY_STRING": query, **({"HTTP_AUTHORIZATION": token} if token is not None else {})}
        said = {}
        b"".join(self.app(environ, lambda status, headers, *more: said.update(status=int(status.split()[0]))))
        return said["status"]

    def test_any_json_to_any_address(self):
        r, bad, answers = random.Random(SEED), [], collections.Counter()
        self.device, token = self.account("erika")
        self.other, _ = self.account("max")
        signed = "Bearer " + token
        for i in range(ROUNDS):
            self.clock.now += 60          # the limits of tries are not what is looked at here
            method, pattern, *_ = r.choice(self.app.routes)
            path = self.path(r, pattern)
            if r.random() < 0.05:
                method = r.choice(["GET", "POST", "PUT", "DELETE", "PATCH"])
            given = self.value(r)
            raw = json.dumps(given if r.random() < 0.1 else {k: self.value(r, 2) for k in r.sample(KEYS, r.randrange(1, len(KEYS)))}).encode()
            if r.random() < 0.2:
                raw = bytes(r.randrange(256) for _ in range(r.randrange(60)))
            elif r.random() < 0.1:
                raw = raw[:len(raw) // 2]
            elif r.random() < 0.02:
                raw = b"[" * 30000
            if pattern == r"/v1/devices/me" and method == "DELETE":
                continue                       # the device is needed further on
            token = signed if r.random() < 0.9 else r.choice([None, "", "Bearer", "Bearer " + "x" * 40, "Basic YTpi"])
            try:
                status = self.ask(method, path, raw, r.choice(["", "after=x", "after=-1&wait=9e9", "%ff=%00", "limit=" + "9" * 400]), token)
            except Exception as e:
                status = repr(e)
            if not isinstance(status, int) or status >= 500 and status not in (503, 507):
                bad.append((i, method, path[:60], raw[:120], status))
            answers[status] += 1
        self.assertEqual(bad[:5], [], f"{len(bad)}, Startwert {SEED}")
        self.assertGreater(answers[400], ROUNDS // 10, f"it got past the door: {answers}")
        self.assertGreater(answers[200], ROUNDS // 50, f"{answers}")
        self.assertLess(answers[401], ROUNDS // 4, f"{answers}")


class AnyHtml(unittest.TestCase):
    PARTS = ["<p>", "</p>", "<a href=\"https://example.org/\">", "<a href='javascript:x'>", "</a>", "<script>", "</script>", "<br>", "<li>", "<!--", "-->", "<![CDATA[", "]]>", "&amp;", "&#0;",
             "&#x110000;", "&", "<", ">", "\"", "<svg><title>", "</svg>", "<style", "<a" * 20, "Hallo", " ", "\n", "\u202e", "\x00", "<p class=\"" + "x" * 300, "<!DOCTYPE", "<?php", "</"]

    def test_any_html_becomes_plain_text(self):
        r = random.Random(SEED)
        for i in range(ROUNDS):
            given = "".join(r.choice(self.PARTS) for _ in range(r.randrange(40)))
            begun = time.monotonic()
            try:
                text = fediverse.plain(given)
            except Exception as e:
                self.fail(f"Startwert {SEED}, Nr. {i}: {given!r} → {e!r}")
            self.assertLess(time.monotonic() - begun, 1, given)
            self.assertFalse([c for c in "\x00\u202e" if c in text], given)

    def test_long_html_does_not_take_long(self):
        for part in ("<p>", "<a href=\"https://example.org/\">x", "<", "&", "<!--", "</", "<svg>", "\n\n\n"):
            begun = time.monotonic()
            fediverse.plain(part * (200_000 // len(part)))
            self.assertLess(time.monotonic() - begun, 5, part)


def load_tests(loader, _tests, _pattern):          # not the tests of ApiTest once more
    suite = unittest.TestSuite(loader.loadTestsFromTestCase(AnyHtml))
    suite.addTest(Anything("test_any_json_to_any_address"))
    return suite
