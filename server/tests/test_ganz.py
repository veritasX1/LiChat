"""All of a change or nothing of it (323e61fa): every step of it fails once, as with a full disk, and afterwards the database is as before.
Run:  python3 tests/test_ganz.py"""

import hashlib
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lichat_server.store import Store, token_hash  # noqa: E402


class Failing:
    """The connection; the [at]-th thing written fails."""

    def __init__(self, real, at):
        self.real, self.left, self.failed = real, at, False

    def _write(self, sql):
        if sql.lstrip().split()[0].upper() in ("INSERT", "UPDATE", "DELETE"):
            self.left -= 1
            if self.left == 0:
                self.failed = True
                raise sqlite3.OperationalError("database or disk is full")

    def execute(self, sql, *more):
        self._write(sql)
        return self.real.execute(sql, *more)

    def executemany(self, sql, rows):
        for row in list(rows):
            self._write(sql)
            self.real.execute(sql, row)

    def __enter__(self):
        return self.real.__enter__()

    def __exit__(self, *error):
        return self.real.__exit__(*error)

    def __getattr__(self, name):
        return getattr(self.real, name)


class Whole(unittest.TestCase):
    def store(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = Store(folder.name)
        self.addCleanup(store.finish)
        self.device = store.register(store.create_invite(), "erika", b"e" * 32)[0]
        self.second = store.add_device("erika", b"f" * 32)[0]
        for device in (self.device, self.second):
            store.add_key_packages(device, [b"1", b"2"])
            store.set_last_resort(device, b"r")
            store.deliver([device], b"da")
        return store

    @staticmethod
    def kept(store):
        tables = [row[0] for row in store.db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite%'")]
        return {t: sorted(map(repr, store.db.execute(f"SELECT * FROM {t}"))) for t in tables}

    def every_step(self, prepare, change):
        steps = 0
        while True:
            store = self.store()
            given, before = prepare(store), None
            before, real = self.kept(store), store.db
            store.local.connection = failing = Failing(real, steps + 1)
            try:
                change(store, given)
            except sqlite3.OperationalError:
                pass
            store.local.connection = real
            if not failing.failed:
                self.assertFalse(real.in_transaction)
                self.assertNotEqual(self.kept(store), before, "it does something")
                real.close()
                return steps
            steps += 1
            self.assertFalse(real.in_transaction)
            self.assertEqual(self.kept(store), before, f"step {steps} failed")
            real.close()

    def test_register(self):
        steps = self.every_step(lambda s: s.create_invite(), lambda s, code: s.register(code, "max", b"m" * 32))
        self.assertGreaterEqual(steps, 4)
        self.every_step(lambda s: s.create_operator_invite(), lambda s, code: s.register(code, "max", b"m" * 32))

    def test_the_invitation_still_counts_afterwards(self):
        store = self.store()
        code, real = store.create_invite(), store._add_device
        store._add_device = lambda *_: (_ for _ in ()).throw(OSError("voll"))
        with self.assertRaises(OSError):
            store.register(code, "max", b"m" * 32)
        store._add_device = real
        self.assertTrue(store.register(code, "max", b"m" * 32))
        store.db.close()

    def test_operator_invite(self):
        self.every_step(lambda s: None, lambda s, _: s.create_operator_invite())
        self.every_step(lambda s: None, lambda s, _: s.create_invite("von:erika", watch=True))

    def test_link(self):
        def ready(store):
            code = store.link_open(token_hash("geheim"))
            store.link_accept(code, "erika", self.device)
            store.link_commit(code, "geheim", "c")
            store.link_nonce(code, self.device, "n")
            store.link_key(code, "geheim", b"k" * 32, "s")
            store.link_confirm(code, self.device, b"k" * 32)
            return code
        self.assertEqual(self.every_step(ready, lambda s, code: self.assertTrue(s.link_finish(code, "geheim"))), 2)

    def test_key_packages(self):
        self.every_step(lambda s: None, lambda s, _: s.add_key_packages(self.device, [b"neu", b"neu2"], instead=True))
        self.every_step(lambda s: None, lambda s, _: self.assertEqual(len(s.claim_key_packages("erika")), 2))

    def test_too_many_leave_the_old_ones(self):
        store = self.store()
        with self.assertRaises(ValueError):
            store.add_key_packages(self.device, [b"x"] * 101, instead=True)
        self.assertEqual(store.key_package_count(self.device), 2)
        store.db.close()

    def test_deliver(self):
        self.assertEqual(self.every_step(lambda s: None, lambda s, _: s.deliver([self.device, self.second], b"neu")), 2)

    def test_deliver_from(self):
        self.assertEqual(self.every_step(lambda s: None, lambda s, _: s.deliver_from("a.example", "k", "erika", [self.device, self.second], b"neu")), 3)

    def test_signed_out(self):
        self.every_step(lambda s: None, lambda s, _: s.remove_device(self.device))
        self.every_step(lambda s: None, lambda s, _: self.assertTrue(s.remove_own_device("erika", self.second)))

    def test_joins(self):
        def asked(store):
            store.set_joins("erika", True)
            store.keep_join("erika", "", hashlib.sha256(b"wer").hexdigest(), b"p")
        self.every_step(asked, lambda s, _: s.set_joins("erika", False))

    def test_pins(self):
        self.every_step(lambda s: s.create_pin("erika"), lambda s, _: s.create_pin("erika"))

    def test_the_outbox(self):
        def waits(store):
            store.outbox_put("b.example", "k", [self.device, self.second], b"zu", "m1")
            store.outbox_put("b.example", "k", [self.device], b"zu", "m2")
            return store.outbox_next("b.example", 1, 1)[0]
        self.assertEqual(self.every_step(waits, lambda s, row: s.outbox_full("b.example", row, [self.device, self.second], 60)), 3)


if __name__ == "__main__":
    unittest.main()
