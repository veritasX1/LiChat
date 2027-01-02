#!/usr/bin/env python3
"""lichat-server (Teil C, eigener Server): checks, backups, putting back, status. No root, no Docker, only 127.0.0.1 and folders of its own.
The last test runs the real server with invented people; it needs the core (linux/lichat/lichat_core.abi3.so) and is skipped without."""

import collections
import contextlib
import datetime
import importlib.machinery
import importlib.util
import io
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "linux")]
sys.dont_write_bytecode = True
from lichat_server.app import create_app  # noqa: E402
from lichat_server.store import Store  # noqa: E402

loader = importlib.machinery.SourceFileLoader("lichat_server_cli", str(ROOT / "lichat-server"))
cli = importlib.util.module_from_spec(importlib.util.spec_from_loader("lichat_server_cli", loader))
sys.modules["lichat_server_cli"] = cli
loader.exec_module(cli)
T0 = datetime.datetime(2026, 12, 1, 3, 0).timestamp()
DAY = 86400


class Clock:
    now = T0

    def __call__(self):
        return self.now


class Pretend(cli.Runtime):
    """Instead of the containers."""
    settings = {"LICHAT_ADRESSE": "chat.example.org", "LICHAT_FASSUNG": "1.0.59"}

    def __init__(self, good=(True,)):
        self.good, self.did = list(good), []

    def state(self): return "laeuft"
    def stop(self): self.did.append("stop")
    def start(self): self.did.append("start")
    def answers(self): return self.good.pop(0) if self.good else True


DiskSpace = collections.namedtuple("DiskSpace", "total used free")


class Base(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        self.data = self.home / "daten"
        with mock.patch.dict(os.environ, {"LICHAT_OEFFENTLICH": "https://chat.example.org", "LICHAT_FEDIVERSE": "alle", "LICHAT_ADRESSE": "chat.example.org"}):
            create_app(self.data)
        (self.data / "adresse").write_text("chat.example.org\n")
        for key in cli.KEYS:
            (self.data / key).write_bytes(b"geheim-" + key.encode())
        (self.data / "anhaenge").mkdir(exist_ok=True)
        (self.data / "anhaenge" / "a1").write_bytes(b"ANHANG-INHALT")
        self.sql("INSERT INTO accounts VALUES ('erika', 1)", "INSERT INTO devices (id, username, token, identity, created) VALUES ('d1', 'erika', 't', 'i', 1)",
                 "INSERT INTO messages (device, blob, received) VALUES ('d1', CAST('WARTENDE-NACHRICHT' AS BLOB), 1)", "INSERT INTO key_packages (device, blob) VALUES ('d1', CAST('EINMAL-SCHLUESSEL' AS BLOB))",
                 "INSERT INTO last_resort VALUES ('d1', CAST('RESERVE' AS BLOB))", "INSERT INTO attachments VALUES ('a1', 'd1', 13, 1)")
        self.clock = Clock()
        self.backups = cli.Backups(self.home, self.clock)

    def sql(self, *lines, path=None):
        with contextlib.closing(sqlite3.connect(path or self.data / "lichat.db")) as db, db:
            return [db.execute(line).fetchall() for line in lines][-1]

    def run_main(self, *argv, typed=(), passwords=(), runtime=None, root=True):
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=[*typed, EOFError]), mock.patch("getpass.getpass", side_effect=passwords), \
                mock.patch.object(cli.time, "time", self.clock), \
                mock.patch.object(cli.shutil, "disk_usage", lambda _: DiskSpace(100 * 10**9, 50 * 10**9, 50 * 10**9)), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main(list(argv), self.home, runtime or Pretend(), root)
        return code, out.getvalue()


class Checks(unittest.TestCase):
    def test_address(self):
        for typed in ("chat.example.org", " https://Chat.Example.org/ ", "http://chat.example.org/e/x", "chat.example.org."):
            self.assertEqual(cli.address(typed), "chat.example.org")
        self.assertEqual(cli.address("chat.müller.example"), "chat.xn--mller-kva.example")
        for typed in ("", "chat", "192.0.2.5", "chat..org", "-a.org", "a b.org", "chat.example.org:8443", "a.org;reboot", "$(id).org", "a.org\nb"):
            with self.assertRaises(cli.Problem, msg=typed):
                cli.address(typed)

    def test_every_failure_says_what_to_do(self):
        good = [cli.check_system({"ID": "raspbian", "ID_LIKE": "debian"}, 64, "aarch64"), cli.check_room(6e9), cli.check_name("a.org", ["8.8.8.8"]), cli.check_ports({22, 8080})]
        bad = [cli.check_system({"ID": "fedora"}, 64, "x86_64"), cli.check_system({"ID": "debian"}, 32, "armv7l"), cli.check_system({"ID": "debian"}, 32, "aarch64"),
               cli.check_room(4e9), cli.check_disk("/dev/mmcblk0p2"), cli.check_name("a.org", []), cli.check_ports({80}), cli.check_ports({80, 443}),
               *(cli.check_name("a.org", ["8.8.8.8", inside]) for inside in ("192.0.2.5", "100.64.0.1", "127.0.0.1", "fd00::1"))]
        self.assertTrue(all(c.good for c in good))
        for check in bad:
            self.assertFalse(check.good)
            self.assertTrue(check.help, check.line)
        self.assertIsNone(cli.check_disk("/dev/sda1"))

    def test_disk_and_ports(self):
        mounts = "/dev/mmcblk0p2 / ext4 rw 0 0\n/dev/sda1 /mnt/platte ext4 rw 0 0\n"
        self.assertEqual(cli.disk_of("/mnt/platte/lichat", mounts), ("/dev/sda1", "ext4"))
        self.assertEqual(cli.disk_of("/mnt/platte2", mounts)[0], "/dev/mmcblk0p2")
        self.assertFalse(cli.check_disk("/dev/sda1", "exfat").good)
        table = "  sl  local_address rem_address   st\n   0: 00000000:0050 00000000:0000 0A 0\n   1: 0100007F:01BB 0100007F:9999 01 0\n"
        self.assertEqual(cli.listening(table), {80})


class Backing(Base):
    def test_every_table_is_decided(self):
        """A new table on the server: say in lichat-server whether the backup keeps it."""
        tables = {row[0] for row in self.sql("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}
        self.assertEqual(tables, cli.KEPT | cli.WAITING | cli.USED_ONCE)
        self.assertFalse(cli.KEPT & (cli.WAITING | cli.USED_ONCE))

    def test_who_runs_it_after_going_back(self):
        """Taken from somebody since the backup, or an invitation used since: neither comes back with it."""
        tell = lambda path, what: [row[0] for row in self.sql(what, path=path)]
        self.sql("INSERT INTO accounts VALUES ('max', 1)", "INSERT INTO accounts VALUES ('lena', 1)", "INSERT INTO betreiber VALUES ('erika')", "INSERT INTO betreiber VALUES ('max')",
                 "INSERT INTO invites VALUES ('BENUTZT', 9e9, '')", "INSERT INTO invites VALUES ('OFFEN', 9e9, '')", "INSERT INTO invites VALUES ('BETREIBER', 9e9, '')",
                 "INSERT INTO betreiber_einladung VALUES ('BETREIBER')", "UPDATE einstellungen SET wert = 'alle'")
        kept = self.backups.make().folder / "lichat.db"
        self.assertEqual(tell(kept, "SELECT username FROM betreiber ORDER BY 1"), ["erika", "max"])
        self.assertEqual(tell(kept, "SELECT code FROM betreiber_einladung"), [], "once is once, also on another computer")
        self.sql("DELETE FROM betreiber WHERE username = 'max'", "INSERT INTO accounts VALUES ('moritz', 1)", "INSERT INTO betreiber VALUES ('lena')", "INSERT INTO betreiber VALUES ('moritz')",
                 "DELETE FROM invites WHERE code = 'BENUTZT'", "UPDATE einstellungen SET wert = 'betreiber'")
        now, target = self.data / "lichat.db", self.home / "neu.db"
        self.assertEqual(cli.with_what_still_counts(kept, now, target), (target, 0))
        self.assertEqual(tell(target, "SELECT username FROM betreiber ORDER BY 1"), ["erika", "lena"], "moritz has no account in it")
        self.assertEqual(tell(target, "SELECT wert FROM einstellungen"), ["betreiber"])
        self.assertEqual(tell(target, "SELECT code FROM invites ORDER BY 1"), ["BETREIBER", "OFFEN"])
        self.assertEqual(self.sql("PRAGMA foreign_key_check", path=target), [])
        # a backup from before there was such a thing; and a server that does not know it yet
        self.sql("DROP TABLE betreiber", "DROP TABLE einstellungen", path=kept)
        self.assertEqual(cli.with_what_still_counts(kept, now, target), (target, 0))
        self.assertEqual(tell(target, "SELECT username FROM betreiber ORDER BY 1"), ["erika", "lena"])
        self.sql("DROP TABLE betreiber", "DROP TABLE einstellungen")
        self.assertEqual(cli.with_what_still_counts(kept, now, target), (target, 0))
        (self.home / "daten2").mkdir()
        shutil.copyfile(target, self.home / "daten2" / "lichat.db")
        create_app(self.home / "daten2")                         # the server itself makes what is missing
        self.assertEqual(tell(self.home / "daten2" / "lichat.db", "SELECT wert FROM einstellungen"), ["alle"])

    def test_a_deleted_account_stays_deleted_after_going_back(self):
        """Neither the account nor its name comes back with an older backup – also when nobody else is left on the server."""
        tell = lambda path, what: [row[0] for row in self.sql(what, path=path)]
        self.sql("INSERT INTO accounts VALUES ('max', 1)", "INSERT INTO devices (id, username, token, identity, created) VALUES ('d2', 'max', 't2', 'i', 1)")
        kept, now, target = self.backups.make().folder / "lichat.db", self.data / "lichat.db", self.home / "neu.db"
        for name, left in (("max", ["erika"]), ("erika", [])):
            Store(self.data).remove_account(name)
            self.assertEqual(cli.with_what_still_counts(kept, now, target)[0], target)
            self.assertEqual(tell(target, "SELECT username FROM accounts"), left)
            folder = self.home / f"ohne-{name}"
            folder.mkdir()
            shutil.copyfile(target, folder / "lichat.db")
            self.assertEqual(Store(folder).free_names(["erika", "max", "moritz"]), ["moritz"])
        self.sql("DROP TABLE vergeben", path=kept)               # a backup from before there was such a thing
        self.assertEqual(cli.with_what_still_counts(kept, now, target)[0], target)
        self.assertEqual(len(tell(target, "SELECT pruefsumme FROM vergeben")), 2)

    def test_daily_holds_nothing_waiting(self):
        done = self.backups.make()
        raw = b"".join(p.read_bytes() for p in done.folder.rglob("*") if p.is_file())
        for never in (b"WARTENDE-NACHRICHT", b"EINMAL-SCHLUESSEL", b"ANHANG-INHALT", b"geheim-"):
            self.assertNotIn(never, raw)
        self.assertIn(b"RESERVE", raw)
        self.assertEqual(cli.census(done.folder / "lichat.db"), (1, 1))
        self.assertEqual({p.name for p in done.keys.iterdir()}, set(cli.KEYS))
        self.assertFalse([p for p in (self.home / "sicherung").rglob("*") if p.stat().st_mode & 0o077])

    def test_seven_days_and_whole_ones_a_day(self):
        whole = self.backups.make(whole=True)
        self.assertIn(b"WARTENDE-NACHRICHT", (whole.folder / "lichat.db").read_bytes())
        self.clock.now += DAY - 10
        self.backups.daily()
        self.assertTrue(whole.folder.exists())
        self.clock.now += 20
        self.backups.daily()
        self.assertFalse(whole.folder.exists() or whole.keys.exists())
        for _ in range(10):
            self.clock.now += DAY
            self.assertIsNotNone(self.backups.daily())
            self.assertIsNone(self.backups.daily())
        self.assertEqual(len(self.backups.all()), 7)
        self.assertEqual(len(list((self.home / "sicherung" / "schluessel").iterdir())), 7)

    def test_links_lead_nowhere(self):
        secret = self.home / "fremd"
        secret.write_text("FREMDE-DATEI")
        (self.data / "fediverseschluessel").unlink()
        (self.data / "fediverseschluessel").symlink_to(secret)
        (self.data / "anhaenge" / "a2").symlink_to(secret)
        done = self.backups.make(whole=True)
        self.assertFalse((done.keys / "fediverseschluessel").exists() or os.path.lexists(done.folder / "anhaenge" / "a2"))
        self.backups.put_back(done)
        self.assertEqual(secret.read_text(), "FREMDE-DATEI")

    def test_nothing_half_done_stays(self):
        with mock.patch.object(cli, "sound", side_effect=OSError(28, "voll")):
            code, said = self.run_main("sichern")
        self.assertEqual(code, 1)
        self.assertIn("Der Platz reicht nicht", said)
        self.assertEqual([p for p in (self.home / "sicherung").rglob("*") if p.is_file()], [])

    def test_restore(self):
        self.backups.make()
        self.sql("INSERT INTO accounts VALUES ('spaeter', 2)")
        (self.data / "serverschluessel").write_bytes(b"anders")
        self.clock.now += 3600
        code, said = self.run_main("zurueckspielen", typed=("1", "n"))
        self.assertEqual((code, len(self.backups.all())), (1, 1))
        runtime = Pretend()
        code, said = self.run_main("zurueckspielen", typed=("1", "j"), runtime=runtime)
        self.assertEqual((code, runtime.did), (0, ["stop", "start"]), said)
        self.assertIn("müssen noch einmal gesendet werden", said)
        self.assertEqual(self.sql("SELECT username FROM accounts"), [("erika",)])
        self.assertEqual((self.data / "serverschluessel").read_bytes(), b"geheim-serverschluessel")
        whole = next(b for b in self.backups.all() if b.whole)
        self.assertEqual(cli.census(whole.folder / "lichat.db"), (2, 1))

    def test_removed_stays_removed(self):
        """A lost phone taken out after the backup must not be signed in again, nor an access that was changed since."""
        self.sql("INSERT INTO accounts VALUES ('max', 1)", *(f"INSERT INTO devices (id, username, token, identity, created) VALUES ('{i}', '{u}', 'alt-{i}', 'i', 1)" for i, u in (("handy", "erika"), ("m1", "max"))),
                 "INSERT INTO last_resort VALUES ('handy', x'00')")
        self.backups.make()
        self.sql("PRAGMA foreign_keys=ON", "DELETE FROM devices WHERE id IN ('handy', 'm1')", "DELETE FROM accounts WHERE username = 'max'", "UPDATE devices SET token = 'neu' WHERE id = 'd1'")
        self.clock.now += 3600
        code, said = self.run_main("zurueckspielen", typed=("1", "j"))
        self.assertEqual(code, 0, said)
        self.assertEqual(self.sql("SELECT id, token FROM devices"), [("d1", "neu")])
        self.assertEqual((self.sql("SELECT username FROM accounts"), self.sql("SELECT device FROM last_resort")), ([("erika",)], [("d1",)]))
        self.assertIn("außer den seitdem entfernten", said)

    def test_emptied_server_comes_back(self):
        self.backups.make()
        self.sql("DELETE FROM devices", "DELETE FROM accounts")
        self.clock.now += 3600
        self.assertEqual(self.run_main("zurueckspielen", typed=("1", "j"))[0], 0)
        self.assertEqual(cli.census(self.data / "lichat.db"), (1, 1))

    def test_restore_fails_and_goes_back(self):
        self.backups.make()
        self.sql("INSERT INTO accounts VALUES ('spaeter', 2)")
        self.clock.now += 3600
        code, said = self.run_main("zurueckspielen", typed=("1", "j"), runtime=Pretend(good=(False, True)))
        self.assertEqual(code, 1)
        self.assertIn("Stand von eben wiederhergestellt", said)
        self.assertEqual(cli.census(self.data / "lichat.db"), (2, 1))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM messages"), [(1,)])
        self.assertEqual((self.data / "anhaenge" / "a1").read_bytes(), b"ANHANG-INHALT")

    def test_closed_file(self):
        try:
            import cryptography  # noqa: F401
        except ImportError:
            self.skipTest("cryptography fehlt")
        stick = self.home / "stick"
        stick.mkdir()
        code, said = self.run_main("sichern", "--nach", str(stick), passwords=("vier gute alte Wörter",) * 2)
        self.assertEqual(code, 0, said)
        blob = next(stick.iterdir()).read_bytes()
        self.assertNotIn(b"geheim", blob)
        inside = cli.unpack(blob, "vier gute alte Wörter")
        self.assertEqual(set(inside), {"lichat.db", "adresse", *cli.KEYS})
        for wrong in (lambda: cli.unpack(blob, "falsch"), lambda: cli.unpack(blob[:-1] + bytes([blob[-1] ^ 1]), "vier gute alte Wörter"), lambda: cli.unpack(b"x", "y")):
            self.assertRaises(cli.Problem, wrong)
        self.assertEqual(self.run_main("sichern", "--nach", str(stick), passwords=("kurz",))[0], 1)
        self.assertEqual(self.run_main("sichern", "--nach", str(self.home / "fehlt"))[0], 1)


class Relay(unittest.TestCase):
    def test_asked_like_a_phone(self):
        import socket
        with socket.create_server(("127.0.0.1", 0)) as tcp, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            port = tcp.getsockname()[1]
            udp.bind(("127.0.0.1", port))
            udp.settimeout(5)

            def answer(right):
                said, who = udp.recvfrom(2048)
                udp.sendto(b"\x01\x01\0\0" + said[4:] if right else b"unsinn, aber lang genug", who)
            for right in (True, False):
                thread = threading.Thread(target=answer, args=(right,))
                thread.start()
                with mock.patch.object(cli.socket.socket, "settimeout", lambda self, _s, real=cli.socket.socket.settimeout: real(self, .2)):
                    self.assertEqual(cli.relay_reached("127.0.0.1", port), right)
                thread.join()
        self.assertFalse(cli.relay_reached("127.0.0.1", port))
        places = [(family, 0, 0, "", place) for family, place in ((socket.AF_INET, ("192.0.2.1", 1)), (socket.AF_INET6, ("2001:db8::1", 1)))]
        for answers, good in (((True, True), True), ((True, False), False), ((True, None), True), ((None, None), False)):          # IPv4 and IPv6: a phone may take either
            answers = iter(answers)
            with mock.patch.object(cli.socket, "getaddrinfo", return_value=places), mock.patch.object(cli, "relay_answers", side_effect=lambda *a: next(answers)):
                self.assertEqual(cli.relay_reached("chat.example.org"), good)


class Status(Base):
    def test_report(self):
        now = datetime.datetime(2026, 12, 28, 14, 0)
        fine = dict(address="chat.example.org", certificate_days=61, free=412 * 10 ** 9, backup=now.replace(hour=3), now=now)
        good, lines = cli.report(cli.Facts(**fine))
        self.assertTrue(good)
        self.assertEqual(lines[0], "Dein LiChat-Server läuft. Alles in Ordnung.")
        self.assertIn("heute, 3:00 Uhr", "\n".join(lines))
        for change, word in (({"state": "aus"}, "läuft nicht"), ({"state": "neustart"}, "gleich wieder aus"), ({"reached": False}, "erreiche ich ihn"), ({"certificate_days": 3}, "Zertifikat"),
                             ({"certificate_days": 1}, "noch 1 Tag und"), ({"certificate_days": 0}, "abgelaufen"), ({"free": 10 ** 8}, "kein Platz"), ({"kept_free": 500 * 10 ** 9}, "Große Anhänge"), ({"calls": True, "relay": "aus"}, "Weiterleitung dafür läuft nicht"),
                             ({"calls": True, "relay_reached": False}, "von außen nicht zu erreichen"),
                             ({"looked": now.date() - datetime.timedelta(days=36)}, "Seit 36 Tagen"), ({"backup": None}, "keine Sicherung"), ({"backup": now - datetime.timedelta(days=4)}, "4 Tage")):
            good, lines = cli.report(cli.Facts(**{**fine, **change}))
            self.assertFalse(good)
            self.assertIn(word, lines[0])
            self.assertTrue(lines[1].startswith("  "), lines)

    def test_command(self):
        self.backups.make()
        with mock.patch.object(cli, "reach", return_value=(True, 60)):
            self.assertEqual(self.run_main("status", "--kurz"), (0, "ok\n"))
        self.assertIn("sudo", self.run_main("status", root=False)[1])
        self.assertEqual(self.run_main("unsinn")[0], 2)


SERVE = """import sys
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
class Threads(ThreadingMixIn, WSGIServer): daemon_threads = True
class Quiet(WSGIRequestHandler):
    def log_message(self, *a): pass
from lichat_server.app import create_app
make_server("127.0.0.1", int(sys.argv[2]), create_app(sys.argv[1]), server_class=Threads, handler_class=Quiet).serve_forever()"""


class FakeComputer(cli.Computer):
    """No Docker, no apt, no systemd: remembers what was asked for. [broken]: versions, tags or image ids that do not start, [unbuilt]: versions
    that do not build. [outside]: what the registry has under a name – another id there is a correction.
    As Docker 29: an image without a name is gone at once, also under a container that runs."""
    def __init__(self, root, tags=("v1.0.59",)):
        super().__init__(root)
        self.docker_there, self.tags, self.broken, self.unbuilt, self.did, self.boxes = False, list(tags), set(), set(), [], {}
        self.looks = self.restarts = 0   # [restarts]: how often a healthy one has started again, the last time an hour ago
        self.no_relay = set()            # versions whose relay cannot be built
        self.outside, self.images, self.ids, self.basis = {"python:3.12-slim": "python-1", cli.CADDY: "caddy-1"}, {}, {}, {}
        self.coturn, self.caddy_line, self.offline = "coturn 1", None, False

    def has(self, command): return self.docker_there

    def run(self, *command, stdin=None, secret=False):
        self.did.append(" ".join(command))
        tool, rest = command[0], command[1:]
        if tool == "apt-get" and "docker.io" in rest:
            self.docker_there = True
        elif tool == "git":
            if rest[0] == "clone":
                shutil.copytree(ROOT / "deploy", Path(rest[-1]) / "deploy")
                shutil.copytree(ROOT / "server/lichat_server", Path(rest[-1]) / "server/lichat_server", ignore=shutil.ignore_patterns("__pycache__"))
                (Path(rest[-1]) / ".git").mkdir()
            elif rest[2] == "show":
                file = rest[3].split(":")[1]
                return True, self.caddy_line if file == "lichat-server" and self.caddy_line else (ROOT / file).read_bytes()
            return True, "\n".join(self.tags).encode() if len(rest) > 2 and rest[2] == "tag" else b""
        elif tool == "docker":
            return self.on_docker(*rest)
        return True, b""

    def id_of(self, image):
        return self.images.get(image) or (image if image in self.images.values() else None)

    def on_docker(self, what, *rest):
        if what == "pull":
            if self.offline or rest[-1] not in self.outside:
                return False, b""
            self.images[rest[-1]] = self.outside[rest[-1]]
        elif what == "build":
            tag = rest[rest.index("-t") + 1]
            version = tag.split(":")[1]
            if version in (self.no_relay if tag.startswith(cli.RELAY) else self.unbuilt):
                return False, b""
            self.images[tag] = f"{tag}|{self.coturn}|{len(self.did)}"
            if "--label" in rest:
                self.basis[self.images[tag]] = rest[rest.index("--label") + 1].split("=")[1]
        elif what == "run" and "-d" in rest:
            if not self.id_of(rest[-1]):
                return False, b""
            self.boxes[rest[2]], self.ids[rest[2]] = rest[-1], self.id_of(rest[-1])
        elif what == "run" and "dpkg-query" in rest:
            found = self.id_of(rest[-2])
            return found is not None, (found or "|").split("|")[1].encode()
        elif what == "rm":
            self.boxes.pop(rest[-1], None), self.ids.pop(rest[-1], None)
        elif what == "tag":
            if not self.id_of(rest[0]):
                return False, b""
            self.images[rest[1]] = self.id_of(rest[0])
        elif what == "container":
            return True, b"x" if rest[-1][6:-1] in self.boxes else b""
        elif what == "inspect" and "{{.Image}}" in rest:
            return True, self.ids[rest[-1]].encode()
        elif what == "inspect":
            # What falls over is „running“ for a moment after every start (Michelle, 28.12.2026)
            image, now = self.ids.get(rest[-1], ""), datetime.datetime.now(datetime.timezone.utc)
            state, count, since = "running", self.restarts, now - datetime.timedelta(hours=1)
            if {self.boxes.get(rest[-1]), image, *image.split("|")} & self.broken:
                self.looks += 1
                state, count, since = "running" if self.looks % 2 else "restarting", self.looks // 2, now
            return True, rest[1].replace("{{.State.Status}}", state).replace("{{.RestartCount}}", str(count)).replace("{{.State.StartedAt}}", f"{since:%Y-%m-%dT%H:%M:%S.123456789Z}").encode()
        elif what == "image" and rest[0] == "inspect":
            found = self.id_of(rest[-1])
            return found is not None, (self.basis.get(found, "") if "lichat.basis" in " ".join(rest) else found or "").encode()
        elif what == "image" and rest[0] == "ls":
            return True, "\n".join(sorted(i for i in self.images if i.split(":")[0] == rest[-1])).encode()
        elif what == "image" and rest[0] == "rm":
            self.images.pop(rest[1], None)
        elif what == "exec":
            return True, b"AB2C-DE3F-GH4J-KM5N\n"
        return True, b""


class FakeRuntime(cli.Runtime):
    WAIT = -1

    def answers(self):
        version = self.computer.boxes.get(cli.SERVER, ":").split(":")[1]
        return bool(version) and not {version, self.computer.ids[cli.SERVER]} & self.computer.broken


GOOD = [cli.Check(True, "alles gut")]


class Installing(Base):
    def setUp(self):
        super().setUp()
        self.new = self.home / "neu"                # what will be /srv/lichat
        self.computer = FakeComputer(self.home / "rechner")
        self.lookups = {"checks": GOOD, "reach": (True, 89), "relay": True, "free": True, "here": True,
                        "disk": DiskSpace(100 * 10**9, 50 * 10**9, 50 * 10**9)}          # not the disk of whoever runs the tests (be68d914)

    def go(self, *argv, typed=(), passwords=()):
        out, runtime = io.StringIO(), FakeRuntime(self.new, self.computer)
        with mock.patch("builtins.input", side_effect=[*typed, EOFError, EOFError]), mock.patch("getpass.getpass", side_effect=passwords), mock.patch.object(cli, "CERTIFICATE_WAIT", -1), \
                mock.patch.object(cli.time, "sleep"), mock.patch.object(cli.os, "chown", create=True), \
                mock.patch.object(cli.shutil, "disk_usage", side_effect=lambda _: self.lookups["disk"]), \
                mock.patch.object(cli, "ready_for", side_effect=lambda *a, **k: self.lookups["checks"]), mock.patch.object(cli, "reach", side_effect=lambda *a, **k: self.lookups["reach"]), \
                mock.patch.object(cli, "relay_reached", side_effect=lambda *a: self.lookups["relay"]), mock.patch.object(cli, "relay_answers", side_effect=lambda *a: self.lookups["here"]), \
                mock.patch.object(cli, "relay_port_free", side_effect=lambda: self.lookups["free"]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return cli.main(list(argv), self.new, runtime, True, self.computer), out.getvalue()

    def installed(self, calls="n"):
        """Set up, with the data of the pretended server."""
        code, said = self.go("einrichten", typed=("https://Chat.example.org/", "j", calls, ""))
        self.assertEqual(code, 0, said)
        shutil.copytree(self.data, self.new / "daten", dirs_exist_ok=True)
        return said

    def test_no_update_without_room(self):
        self.installed()
        self.computer.tags += ["v1.0.60"]
        self.lookups["disk"] = DiskSpace(100 * 10**9, 99 * 10**9, 10**9)
        code, said = self.go("aktualisieren", typed=("j",))
        self.assertEqual(code, 1)
        self.assertIn("müssen 2 GB frei sein", said)

    def test_setup(self):
        said = self.installed()
        self.assertIn("https://chat.example.org/e/AB2C-DE3F-GH4J-KM5N", said)
        self.assertIn("▀", said)
        self.assertEqual(self.computer.boxes, {cli.SERVER: "lichat-server:1.0.59", cli.HTTPS: cli.CADDY})
        self.assertIn("LICHAT_ADRESSE=chat.example.org\n", (self.new / "einstellungen").read_text())
        run = next(d for d in self.computer.did if d.startswith("docker run") and cli.SERVER in d)
        for needed in ("127.0.0.1:8440:8000", "--read-only", "--cap-drop ALL", "LICHAT_TRUSTED_PROXIES=172.30.0.1"):
            self.assertIn(needed, run)
        self.assertTrue((self.home / "rechner/etc/systemd/system/lichat-server.timer").exists())
        self.assertEqual(self.go("status")[0], 1)               # no backup yet
        self.assertEqual(self.go("sichern")[0], 0)
        self.assertEqual(self.go("status", "--kurz"), (0, "ok\n"))

    def test_nothing_changes_before_yes(self):
        for typed in ((), ("chat.example.org", "j", "j", "n"), ("chat.example.org", "j", "j"), ("chat.example.org", "j")):
            self.assertEqual(self.go("einrichten", typed=typed)[0], 1)
            self.assertFalse(self.new.exists())
        self.lookups["checks"] = [cli.check_name("chat.example.org", [])]
        self.assertEqual(self.go("einrichten", typed=("chat.example.org", "j", "j"))[0], 1)
        self.assertFalse(self.new.exists() or self.computer.did)

    def test_not_reached_then_again(self):
        self.lookups["reach"] = (False, None)
        code, said = self.go("einrichten", typed=("chat.example.org", "j", "j", "j"))
        self.assertEqual(code, 1)
        self.assertIn("Portfreigabe", said)
        self.assertIn("3478 (UDP und TCP)", said)
        self.lookups["reach"] = (True, 89)
        code, said = self.go("einrichten")                   # no question a second time
        self.assertEqual(code, 0, said)

    def test_other_web_server_stays(self):
        self.lookups.update(checks=[*GOOD, cli.check_ports({80, 443})], reach=(False, None))
        code, said = self.go("einrichten", typed=("chat.example.org", "j", "n", "j"))
        self.assertNotIn(cli.HTTPS, self.computer.boxes)
        config = (self.new / "nginx-lichat.conf").read_text()
        self.assertIn("server_name chat.example.org;", config)
        self.assertNotIn("DEINE-DOMAIN", config)
        self.lookups["reach"] = (True, 89)
        code, said = self.go("einrichten")
        self.assertEqual((code, cli.HTTPS in self.computer.boxes), (0, False), said)

    def test_foreign_server_untouched(self):
        self.computer.docker_there = True
        self.computer.boxes[cli.SERVER] = "irgendwas"
        code, said = self.go("einrichten", typed=("chat.example.org", "j", "j"))
        self.assertEqual((code, self.computer.boxes), (1, {cli.SERVER: "irgendwas"}))
        self.assertFalse(self.new.exists())

    def test_other_disk(self):
        disk = self.home / "platte" / "lichat"
        code, said = self.go("einrichten", "--ordner", str(disk), typed=("chat.example.org", "j", "n", "j"))
        self.assertEqual(code, 0, said)
        self.assertTrue(self.new.is_symlink() and (disk / "daten").is_dir())

    def test_update(self):
        self.installed()
        self.assertIn("schon die neueste", self.go("aktualisieren")[1])
        self.assertEqual(self.computer.ids[cli.SERVER], self.computer.images["lichat-server:1.0.59"])
        self.computer.tags += ["v1.0.60", "v1.0.9", "irgendwas", "v2-test"]
        code, said = self.go("aktualisieren", typed=("j",))
        self.assertEqual((code, self.computer.boxes[cli.SERVER]), (0, "lichat-server:1.0.60"), said)
        self.assertEqual(self.go("aktualisieren", "--zurueck", typed=("j",))[0], 0)
        self.assertEqual(self.computer.boxes[cli.SERVER], "lichat-server:1.0.59")

    def test_update_fails(self):
        self.installed()
        before = self.sql("SELECT COUNT(*) FROM messages", path=self.new / "daten/lichat.db")
        self.computer.tags.append("v1.0.60")
        self.computer.unbuilt.add("1.0.60")
        code, said = self.go("aktualisieren", typed=("j",))
        self.assertIn("läuft unverändert mit 1.0.59", said)
        self.assertFalse(any(d.startswith("docker stop") for d in self.computer.did))
        self.computer.unbuilt.clear()
        self.computer.broken.add("1.0.60")
        code, said = self.go("aktualisieren", typed=("j",))
        self.assertEqual((code, self.computer.boxes[cli.SERVER]), (1, "lichat-server:1.0.59"))
        self.assertIn("Zurück auf 1.0.59, dein Server läuft wieder", said)
        self.assertIn("LICHAT_FASSUNG=1.0.59\n", (self.new / "einstellungen").read_text())
        self.assertEqual(self.sql("SELECT COUNT(*) FROM messages", path=self.new / "daten/lichat.db"), before)

    def settings(self):
        return dict(line.split("=", 1) for line in (self.new / "einstellungen").read_text().splitlines())

    def test_calls_from_the_start(self):
        """The relay is set up with one „ja“: the same secret on both sides, never seen on a command line, and nothing else of the server's settings."""
        said = self.installed(calls="")
        self.assertIn("Er sieht aber, von welchen Internetadressen", said)
        self.assertIn("Anrufe klappen auch unterwegs", said)
        now = self.settings()
        secret = now["LICHAT_WEITERLEITUNG_GEHEIMNIS"]
        self.assertEqual((now["LICHAT_WEITERLEITUNG"], len(secret)), ("chat.example.org:3478", 64))
        self.assertEqual((self.new / "weiterleitung").read_text(), f"LICHAT_WEITERLEITUNG_GEHEIMNIS={secret}\nLICHAT_WEITERLEITUNG_MBIT=20\n")
        self.assertEqual((self.new / "weiterleitung").stat().st_mode & 0o777, 0o600)
        self.assertNotIn(secret, said + "".join(self.computer.did))
        self.assertEqual(self.computer.boxes[cli.RELAY], "lichat-weiterleitung:1.0.59")
        run = next(d for d in self.computer.did if d.startswith("docker run") and cli.RELAY in d)
        for needed in ("3478:3478/udp", "3478:3478/tcp", f"--network {cli.RELAY} ", "--read-only", "--cap-drop ALL", "--memory 256m"):
            self.assertIn(needed, run)
        self.assertLess(self.computer.did.index(run), max(i for i, d in enumerate(self.computer.did) if d.startswith("docker run") and "8440" in d), "the server starts knowing it")
        from lichat_server.app import App
        App(self.home / "probe", relay=(now["LICHAT_WEITERLEITUNG"], secret), trusted_proxies="")          # the server takes them
        self.go("sichern")
        self.assertEqual(self.go("status", "--kurz"), (0, "ok\n"))
        self.lookups["relay"] = False
        code, said = self.go("status")
        self.assertEqual(code, 1)
        self.assertIn("Gib im Router auch 3478 frei, UDP und TCP", said)
        self.lookups["reach"] = (False, None)                        # not even the server is reached from here: no word about the relay
        self.assertNotIn("Weiterleitung", self.go("status")[1])
        self.computer.boxes.pop(cli.RELAY)
        self.lookups["reach"] = (True, 89)
        self.assertIn("anrufe an", self.go("status")[1])

    def test_calls_on_and_off(self):
        self.installed()
        self.assertEqual((self.settings()["LICHAT_WEITERLEITUNG"], cli.RELAY in self.computer.boxes), ("", False))
        self.assertIn("Nichts geändert", self.go("anrufe", "an", typed=("n",))[1])
        self.lookups["free"] = False
        self.assertIn("benutzt schon ein anderes Programm", self.go("anrufe", "an", typed=("j",))[1])
        self.lookups.update(free=True, relay=False)
        code, said = self.go("anrufe", "an", typed=("j",))
        self.assertEqual((code, self.settings()["LICHAT_WEITERLEITUNG"]), (0, "chat.example.org:3478"), said)
        self.assertIn("Gib im Router auch 3478 frei", said)
        for typed, share in (("10", 5), ("2,4", 4), ("40", 20), ("5000", 1000)):
            self.assertEqual(self.go("anrufe", "an", "--hochladen", typed)[0], 0)
            self.assertIn(f"LICHAT_WEITERLEITUNG_MBIT={share}\n", (self.new / "weiterleitung").read_text())
        for wrong in ("schnell", "-3", "", "10\nX=1"):
            self.assertEqual(self.go("anrufe", "an", "--hochladen", wrong)[0], 1 if wrong else 0, wrong)
        self.computer.no_relay.add("1.0.59")
        self.go("anrufe", "an", "--hochladen", "10")
        self.assertEqual(self.settings()["LICHAT_WEITERLEITUNG_MBIT"], "1000", "not changed, so not said either")
        self.lookups["free"] = False                                  # it is ours that holds the port
        self.assertIn("es bleibt wie vorher", self.go("anrufe", "an")[1])
        self.assertIn(cli.RELAY, self.computer.boxes)
        code, said = self.go("anrufe", "aus")
        self.assertEqual((code, self.settings()["LICHAT_WEITERLEITUNG"], cli.RELAY in self.computer.boxes, (self.new / "weiterleitung").exists()), (0, "", False, False), said)
        self.assertFalse([i for i in self.computer.images if i.startswith(cli.RELAY)])

    def test_calls_fail_and_the_rest_goes_on(self):
        self.computer.no_relay.add("1.0.59")
        said = self.installed(calls="j")
        self.assertIn("ließ sich nicht starten. Alles andere geht weiter", said)
        self.assertEqual(self.settings()["LICHAT_WEITERLEITUNG"], "")
        self.computer.no_relay.clear()
        self.computer.broken.add("lichat-weiterleitung:1.0.59")          # built, but it falls over
        self.assertEqual(self.go("anrufe", "an", typed=("j",))[0], 1)
        self.assertEqual((self.settings()["LICHAT_WEITERLEITUNG"], cli.RELAY in self.computer.boxes), ("", False))

    def test_calls_and_updates(self):
        self.installed(calls="j")
        secret = self.settings()["LICHAT_WEITERLEITUNG_GEHEIMNIS"]
        self.computer.tags.append("v1.0.60")
        self.computer.coturn = "coturn 1.5"
        self.assertEqual(self.go("aktualisieren", typed=("j",))[0], 0)
        self.assertEqual((self.computer.boxes[cli.RELAY], self.settings()["LICHAT_WEITERLEITUNG_GEHEIMNIS"]), ("lichat-weiterleitung:1.0.60", secret))
        self.computer.tags.append("v1.0.61")
        self.computer.broken.add("lichat-weiterleitung:1.0.61")
        self.computer.coturn, kept = "coturn 2", self.computer.ids[cli.RELAY]
        self.assertEqual(self.go("aktualisieren", typed=("j",))[0], 0)
        self.assertEqual((self.computer.boxes[cli.SERVER], self.computer.ids[cli.RELAY]), ("lichat-server:1.0.61", kept))

    def test_corrections_without_a_new_version(self):
        """Python, Caddy and coturn get theirs under the same name (Michelle): looked for, asked for, taken, and only what is different."""
        self.installed(calls="j")
        c = self.computer
        first = dict(c.ids)
        before = len(c.did)
        code, said = self.go("aktualisieren")
        self.assertEqual((code, c.ids), (0, first), said)                 # nothing new: nothing restarted, no call ended
        self.assertIn("Alles ist auf dem neuesten Stand", said)
        self.assertFalse([d for d in c.did[before:] if d.startswith(("docker run -d", "docker stop", "docker rm"))])
        self.assertFalse([i for i in c.images if i.endswith(":vorher")])
        self.assertLessEqual(set(first.values()), set(c.images.values()), "what runs still has a name")
        c.outside.update({"python:3.12-slim": "python-2", cli.CADDY: "caddy-2"})
        c.coturn = "coturn 2"
        self.assertEqual(self.go("aktualisieren", typed=("n",))[0], 1)
        self.assertEqual(c.ids, first)
        code, said = self.go("aktualisieren", typed=("j",))               # said no before, and it is still known
        self.assertEqual(code, 0, said)
        self.assertEqual((c.basis[c.ids[cli.SERVER]], c.ids[cli.HTTPS]), ("python-2", "caddy-2"))
        self.assertIn("coturn 2", c.ids[cli.RELAY])
        for name in c.ids:
            self.assertNotEqual(c.ids[name], first[name])
        self.assertFalse([i for i in c.images if i.endswith(":vorher")])

    def test_corrections_that_do_not_run(self):
        self.installed(calls="j")
        c = self.computer
        first = dict(c.ids)
        c.outside[cli.CADDY] = "caddy-2"
        c.broken.add("caddy-2")
        code, said = self.go("aktualisieren")
        self.assertEqual((code, c.ids), (1, first), said)
        self.assertIn("läuft wie bisher weiter", said)
        c.coturn = "coturn 2"
        c.broken.add("coturn 2")
        for _ in range(3):                                         # and it can be tried again
            c.looks = _
            code, said = self.go("aktualisieren")
            self.assertEqual((code, c.ids), (1, first), said)
            self.assertIn(first[cli.RELAY], c.images.values())
        c.coturn = "coturn 1"
        c.outside.update({cli.CADDY: "caddy-1", "python:3.12-slim": "python-2"})
        real = FakeRuntime.answers
        with mock.patch.object(FakeRuntime, "answers", lambda self: real(self) and self.computer.basis[self.computer.ids[cli.SERVER]] != "python-2"):
            code, said = self.go("aktualisieren", typed=("j",))
        self.assertIn("vorigen Stand zurückgeholt", said)
        self.assertEqual((code, c.ids[cli.SERVER], c.images["lichat-server:1.0.59"]), (1, first[cli.SERVER], first[cli.SERVER]))
        c.offline = True
        self.assertIn("Prüf die Internetverbindung", self.go("aktualisieren")[1])
        self.assertEqual(c.ids[cli.SERVER], first[cli.SERVER])

    def test_falls_over_again_and_again(self):
        """Docker says „running“ for a moment after every start: neither a new part nor „status“ takes that for healthy."""
        self.installed(calls="j")
        c = self.computer
        first = dict(c.ids)
        self.lookups["reach"] = (False, None)                      # not to be reached from here: the state is all there is
        c.outside[cli.CADDY] = "caddy-2"
        c.broken.add("caddy-2")
        for looks in (0, 1):
            c.looks = looks
            code, said = self.go("aktualisieren")
            self.assertEqual((code, c.ids), (1, first), said)
        c.outside[cli.CADDY] = "caddy-1"
        c.broken = {first[cli.RELAY]}
        c.looks = 6
        self.assertEqual(cli.Runtime(self.new, c).state(cli.RELAY), "neustart")
        c.broken, c.restarts = set(), 3                            # it did once, long ago
        self.assertEqual(cli.Runtime(self.new, c).state(cli.RELAY), "laeuft")
        c.restarts, self.lookups["here"] = 0, False                # it runs and does not answer
        c.coturn = "coturn 2"
        code, said = self.go("aktualisieren")
        self.assertEqual(code, 1, said)

    def test_new_version_brings_its_caddy(self):
        """Read from the new version, not from the older program that is doing the update."""
        self.installed()
        c = self.computer
        c.tags.append("v1.0.60")
        c.caddy_line, c.outside["caddy:2.11-alpine"] = b'X = 1\nCADDY = "caddy:2.11-alpine"\n', "caddy-neu"
        code, said = self.go("aktualisieren", typed=("j",))
        self.assertEqual((code, c.boxes[cli.HTTPS], c.ids[cli.HTTPS]), (0, "caddy:2.11-alpine", "caddy-neu"), said)
        self.assertEqual((self.new / "Caddyfile").read_bytes(), (ROOT / "deploy/einfach/Caddyfile").read_bytes())

    def test_older_server_hears_of_calls(self):
        """Set up before there was such a thing: said once an update brings it, and nothing is switched on."""
        self.installed()
        file = self.new / "einstellungen"
        file.write_text("".join(line for line in file.read_text().splitlines(True) if "WEITERLEITUNG" not in line))
        self.computer.tags.append("v1.0.60")
        code, said = self.go("aktualisieren", typed=("j",))
        self.assertIn("sudo lichat-server anrufe an", said)
        self.assertNotIn(cli.RELAY, self.computer.boxes)

    def test_fediverse(self):
        self.installed()
        self.assertEqual(self.go("fediverse", "an")[0], 1)
        self.assertIn("unverschlüsselt", self.go("fediverse", "an", typed=("j",))[1])
        self.assertIn("LICHAT_FEDIVERSE=alle\n", (self.new / "einstellungen").read_text())
        self.assertIn("auch nicht in bestehenden", self.go("fediverse", "aus")[1])
        self.assertIn("LICHAT_FEDIVERSE=aus\n", (self.new / "einstellungen").read_text())

    def test_new_computer_from_closed_backup(self):
        try:
            import cryptography  # noqa: F401
        except ImportError:
            self.skipTest("cryptography fehlt")
        (self.home / "einstellungen").write_text("LICHAT_FEDIVERSE=alle\nLICHAT_FASSUNG=0.0.1\nLICHAT_DATA=/etc\nLICHAT_ANHANG_GROESSE=500M\nLICHAT_WEITERLEITUNG=alt.example.org:3478\nLICHAT_WEITERLEITUNG_GEHEIMNIS=ALTES-GEHEIMNIS\n")
        file = self.home / "stick"
        file.write_bytes(cli.pack(self.backups.make(), "vier gute alte Wörter"))
        self.assertEqual(self.go("einrichten", "--aus", str(file), passwords=("falsch",))[0], 1)
        self.assertFalse(self.new.exists())
        code, said = self.go("einrichten", "--aus", str(file), typed=("j",), passwords=("vier gute alte Wörter",))
        self.assertEqual(code, 0, said)
        self.assertIn("1 Konten, 1 Geräte", said)
        settings = (self.new / "einstellungen").read_text()
        self.assertIn("LICHAT_FEDIVERSE=alle\n", settings)
        self.assertNotIn("LICHAT_DATA", settings)
        self.assertIn("LICHAT_ANHANG_GROESSE=500M\n", settings)
        self.assertIn("LICHAT_WEITERLEITUNG=chat.example.org:3478\n", settings)          # as on the old computer, without asking again
        self.assertNotIn("ALTES-GEHEIMNIS", settings)
        self.assertIn("LICHAT_FASSUNG=1.0.59\n", settings)
        self.assertEqual((self.new / "daten/serverschluessel").read_bytes(), b"geheim-serverschluessel")


class Real(cli.Runtime):
    def __init__(self, data, port):
        self.data, self.port, self.process = data, port, None

    def start(self):
        env = {**os.environ, "PYTHONPATH": str(ROOT / "server"), "LICHAT_OEFFENTLICH": "https://chat.example.org", "PYTHONDONTWRITEBYTECODE": "1"}
        self.process = subprocess.Popen([sys.executable, "-W", "ignore", "-c", SERVE, str(self.data), str(self.port)], env=env)

    def stop(self):
        if self.process:
            self.process.terminate()
            self.process.wait()
            self.process = None

    def answers(self):
        for _ in range(100):
            try:
                return urllib.request.urlopen(f"http://127.0.0.1:{self.port}/v1/health", timeout=1).status == 200
            except OSError:
                time.sleep(.1)
        return False


class WithPeople(unittest.TestCase):
    def test_apps_go_on_after_restore(self):
        try:
            from lichat.account import Account
        except ImportError as error:
            self.skipTest(f"Kern fehlt: {error}")
        from lichat_server.store import Store
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        runtime = Real(home / "daten", 18462)
        self.addCleanup(runtime.stop)
        runtime.start()
        self.assertTrue(runtime.answers())
        url, backups = "http://127.0.0.1:18462", cli.Backups(home)
        def person(name):
            code = Store(home / "daten").create_invite()
            return Account.register(home / name, url, code, name)
        def got(who, chat, text):
            who.fetch()
            return sum(m.get("text") == text for m in who.chats.get(chat, {"messages": []})["messages"])
        erika, max_, paul = person("erika"), person("max"), person("paul")
        chat = erika.start(["max"])
        erika.send(chat, "vor der Sicherung")
        self.assertEqual(got(max_, chat, "vor der Sicherung"), 1)
        daily = backups.make()
        # After the backup: read, a new conversation (uses up a one-time key), one message still waiting.
        erika.send(chat, "nach der Sicherung")
        self.assertEqual(got(max_, chat, "nach der Sicherung"), 1)
        second = paul.start(["max"])
        paul.send(second, "neues Gespräch")
        self.assertEqual(got(max_, second, "neues Gespräch"), 1)
        erika.send(chat, "noch nicht abgeholt")
        backups.restore(daily, runtime)
        self.assertEqual(got(max_, chat, "noch nicht abgeholt"), 0)
        self.assertEqual(got(max_, chat, "nach der Sicherung"), 1)            # not a second time
        # Old and new conversations, both ways.
        max_.send(chat, "geht weiter")
        self.assertEqual(got(erika, chat, "geht weiter"), 1)
        erika.send(chat, "auch zurück")
        self.assertEqual(got(max_, chat, "auch zurück"), 1)
        paul.send(second, "auch hier")
        self.assertEqual(got(max_, second, "auch hier"), 1)
        for number in range(3):
            erika = person(f"erika{number}")
            third = erika.start(["max"])
            erika.send(third, "ganz neu")
            self.assertEqual(got(max_, third, "ganz neu"), 1, number)

    def test_group_changed_after_the_backup(self):
        """Paul missed that Adele came in. Without the newer order he would make another change in its place, and the group splits."""
        try:
            from lichat.account import Account
        except ImportError as error:
            self.skipTest(f"Kern fehlt: {error}")
        from lichat_server.store import Store
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        runtime, backups = Real(home / "daten", 18464), cli.Backups(home)
        self.addCleanup(runtime.stop)
        runtime.start()
        self.assertTrue(runtime.answers())
        people = {name: Account.register(home / name, "http://127.0.0.1:18464", Store(home / "daten").create_invite(), name) for name in ("erika", "max", "paul", "adele", "xaver")}
        group = people["erika"].start(["max", "paul"], "Gruppe")
        people["max"].fetch(), people["paul"].fetch()
        daily = backups.make()
        people["erika"].add(group, ["adele"])
        backups.restore(daily, runtime)
        people["paul"].add(group, ["xaver"])
        for _ in range(2):
            for person in people.values():
                person.fetch()
        # Adele's welcome was waiting and is lost with the restore: she is in the group for the others, but not on her device.
        there = [name for name in people if name != "adele"]
        for name in there:
            self.assertEqual(sorted(people[name].members(group)), sorted(people), name)
        for name in there:
            people[name].send(group, f"von {name}")
            for other in there:
                people[other].fetch()
                self.assertEqual(sum(m.get("text") == f"von {name}" for m in people[other].chats[group]["messages"]), 1, f"{name} an {other}")

    def test_lost_phone_with_the_apps(self):
        """Removed after the backup: out after putting it back, and everybody else goes on – also with people who are new."""
        try:
            from lichat.account import Account, LiChatError
        except ImportError as error:
            self.skipTest(f"Kern fehlt: {error}")
        from lichat_server.store import Store
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        runtime, backups, url = Real(home / "daten", 18465), cli.Backups(home), "http://127.0.0.1:18465"
        self.addCleanup(runtime.stop)
        runtime.start()
        self.assertTrue(runtime.answers())
        def person(name):
            return Account.register(home / name, url, Store(home / "daten").create_invite(), name)
        def link(account, name):
            new = Account.link_open(url)
            thread = threading.Thread(target=lambda: account.confirm_link(account.request_link(new.uri, poll=0.05), poll=0.05))
            thread.start()
            new.agree(poll=0.05, wait=20)
            new.confirm_number()
            other = Account.link_finish(home / f"{account.username}-{name}", new, name, poll=0.05, wait=20)
            thread.join(10)
            account.sync_own_devices()
            other.fetch()
            return other
        def writes(who, to, chat, text):
            who.send(chat, text)
            to.fetch()
            self.assertEqual(sum(m.get("text") == text for m in to.chats[chat]["messages"]), 1, text)
        erika, max_ = person("erika"), person("max")
        chat = erika.start(["max"])
        max_.fetch()
        lost = link(erika, "handy")
        max_.fetch()
        daily = backups.make()
        erika.remove_my_device(lost.device_id)
        max_.fetch()
        self.assertEqual(backups.restore(daily, runtime), 1)
        with self.assertRaises(LiChatError):
            lost.fetch()
        self.assertEqual(len(erika.directory("erika")), 1)
        writes(erika, max_, chat, "eins")
        writes(max_, erika, chat, "zwei")
        new = person("neu")
        writes(new, erika, new.start(["erika"]), "drei")
        laptop = link(erika, "laptop")
        max_.fetch()
        writes(max_, laptop, chat, "vier")
        writes(laptop, max_, chat, "fünf")


if __name__ == "__main__":
    unittest.main()
