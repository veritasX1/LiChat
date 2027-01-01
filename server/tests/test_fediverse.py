"""The bridge into the Fediverse (lichat_server/fediverse.py, a18c028c) against a made-up other server: real https on this computer, own
certificate authority, names on .test. What it must not let through is tried as well."""

import base64
import contextlib
import datetime
import email.utils
import hashlib
import io
import json
import re
import ssl
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT.parent / "linux")]
from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

from lichat import lichat_core  # noqa: E402
from lichat_server import fediverse  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

PUBLIC = "https://www.w3.org/ns/activitystreams#Public"
HOSTS = ("b.test", "social.b.test", "c.test")


class Clock:
    def __init__(self):
        self.now = float(int(time.time()))

    def __call__(self):
        return self.now


def authority(folder):
    """→ (ca.pem, server.pem with its key)"""
    def name(text):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])
    now, ca, key = datetime.datetime.now(datetime.timezone.utc), ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())

    def made(subject, public, more):
        b = (x509.CertificateBuilder().subject_name(name(subject)).issuer_name(name("Testzertifikate")).public_key(public).serial_number(x509.random_serial_number())
             .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=1)))
        b = b.add_extension(x509.SubjectKeyIdentifier.from_public_key(public), False).add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), False)
        for extension, critical in more:
            b = b.add_extension(extension, critical)
        return b.sign(ca, hashes.SHA256()).public_bytes(serialization.Encoding.PEM)
    usage = x509.KeyUsage(False, False, False, False, False, True, True, False, False)
    (folder / "ca.pem").write_bytes(made("Testzertifikate", ca.public_key(), [(x509.BasicConstraints(True, None), True), (usage, True)]))
    (folder / "server.pem").write_bytes(made("b.test", key.public_key(), [(x509.SubjectAlternativeName([x509.DNSName(h) for h in HOSTS]), False)]) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return folder / "ca.pem", folder / "server.pem"


class Other:
    """All other servers in one: people by id, addresses by webfinger, and everything that was asked or sent."""

    def __init__(self, folder):
        self.people, self.names, self.moved, self.asked, self.got, self.answer = {}, {}, {}, [], [], 202
        self.ca, pem = authority(folder)
        other = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, status, content=None, kind="application/activity+json", place=None):
                data = json.dumps(content).encode() if content is not None else b""
                self.send_response(status)
                for k, v in (("Content-Type", kind), ("Content-Length", str(len(data))), *([("Location", place)] if place else [])):
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                host, url = self.headers["Host"], urllib.parse.urlsplit(self.path)
                other.asked.append((host, self.path, dict(self.headers)))
                if url.path == "/.well-known/webfinger":
                    if host in other.moved:
                        return self.reply(302, place=other.moved[host].format(query=url.query))
                    resource = urllib.parse.parse_qs(url.query)["resource"][0]
                    found = other.names.get((host, resource[5:]))
                    return self.reply(200, {"subject": "acct:" + found[0], "links": [{"rel": "self", "type": "application/activity+json", "href": found[1]}]}) if found else self.reply(404)
                person = other.people.get(f"https://{host}{url.path}")
                self.reply(*(person if isinstance(person, tuple) else (200, person) if person else (404,)))

            def do_POST(self):
                other.got.append((self.headers["Host"], self.path, dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
                self.reply(other.answer)
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(pem)
        self.http.socket = context.wrap_socket(self.http.socket, server_side=True)
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def person(self, name, host="b.test", address=None, key=None, shared=None):
        who, key = f"https://{host}/users/{name}", key or KEYS[0]
        self.people[who] = {"id": who, "type": "Person", "preferredUsername": name, "name": f"{name.title()} Mustermann", "inbox": f"{who}/inbox",
                            "publicKey": {"id": f"{who}#main-key", "owner": who, "publicKeyPem": fediverse.public_pem(key)}, **({"endpoints": {"sharedInbox": shared}} if shared else {})}
        address = address or f"{name}@{host}"
        for a in {address, f"{name}@{host}"}:
            self.names[a.partition("@")[2], a] = (address, who)
        return who


KEYS = []


def setUpModule():
    KEYS.extend(fediverse.new_key() for _ in range(2))


class FediverseTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.clock, self.other = Clock(), Other(Path(self.folder.name))
        self.addCleanup(self.other.http.server_close)
        self.addCleanup(self.other.http.shutdown)
        self.log = io.StringIO()
        self.app = self.start()
        self.addCleanup(lambda: self.app.store.finish())          # its thread for the log may still be at work in the folder
        self.keys = {}
        self.erna = self.device("erna")

    def start(self, **more):
        port = self.other.http.server_port
        settings = {"LICHAT_FEDIVERSE": "alle", "LICHAT_OEFFENTLICH": "https://chat.lichat.test", "LICHAT_FEDIVERSE_TESTNETZ": str(self.other.ca),
                    "LICHAT_FEDIVERSE_TESTZIELE": ",".join(f"{h}=127.0.0.1:{port}" for h in HOSTS), **more}
        with contextlib.redirect_stderr(self.log):
            return create_app(self.folder.name + "/daten", clock=self.clock, address="lichat.test", federation={}, bridge=settings)

    # the app's side

    def call(self, method, path, body=None, token=None, headers=None, raw=None):
        raw = raw if raw is not None else json.dumps(body).encode() if body is not None else b""
        path, _, query = path.partition("?")
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query, "REMOTE_ADDR": "192.0.2.1", "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw),
                   **({"HTTP_AUTHORIZATION": "Bearer " + token} if token else {})}
        for name, value in (headers or {}).items():
            environ[{"content-type": "CONTENT_TYPE"}.get(name.lower()) or "HTTP_" + name.upper().replace("-", "_")] = value
        said = {}
        with contextlib.redirect_stderr(self.log):
            data = b"".join(self.app(environ, lambda status, head: said.update(status=int(status[:3]), head=dict(head))))
        self.head = said["head"]
        return said["status"], data.decode() if self.head["Content-Type"].startswith("text/html") else json.loads(data) if data else None

    def device(self, name, to=None):
        identity = base64.b64encode(b"x" * 32).decode()
        if to:
            answer = self.call("POST", "/v1/devices", {"identity": identity}, to["token"])[1]
        else:
            answer = self.call("POST", "/v1/register", {"invite": self.app.store.create_invite(), "username": name, "identity": identity})[1]
        private, public = lichat_core.anfrage_schluessel()
        return {**answer, "name": name, "privat": bytes(private), "schluessel": base64.b64encode(bytes(public)).decode()}

    def on(self, me=None, name="Erna Mustermann"):
        me = me or self.erna
        status, said = self.call("PUT", "/v1/fediverse", {"name": name, "schluessel": me["schluessel"]}, me["token"])
        self.assertEqual(status, 200, said)
        return self.app.bridge.actor_id(self.app.bridge.person(me["name"])["kennung"])

    def box(self, me=None, keep=False):
        me = me or self.erna
        out, found = [], self.call("GET", "/v1/messages", token=me["token"])[1]["messages"]
        for m in found:
            self.assertEqual(m["art"], "fediverse")
            sealed = base64.b64decode(m["blob"])
            key = bytes(lichat_core.anfrage_oeffnen(me["privat"], "fediverse/" + me["device"], sealed[:1072]))
            plain = AESGCM(key).decrypt(sealed[1072:1084], sealed[1084:], b"LiChat-Fediverse-1")
            self.assertIn(len(plain), fediverse.STEPS)
            size = int.from_bytes(plain[:4], "big")
            self.assertEqual(plain[4 + size:].strip(b"\0"), b"")
            out.append(json.loads(plain[4:4 + size]))
        if not keep:
            self.call("POST", "/v1/messages/ack", {"ids": [m["id"] for m in found]}, me["token"])
        return out

    def send(self, text="Hallo", mid="ab" * 8, address="max@b.test", who="https://b.test/users/max", me=None, **more):
        return self.call("POST", "/v1/fediverse/senden", {"adresse": address, "wer": who, "id": mid, "text": text, **more}, (me or self.erna)["token"])

    def receipt(self):
        """What came once the server has said how the sending went – it is off the waiting list and at the other side a moment before that."""
        out = []
        self.until(lambda: out.extend(self.box()) or any(m["t"] == "zustellung" for m in out))
        return out

    def until(self, what, seconds=5):
        end = time.monotonic() + seconds
        while not what():
            self.assertLess(time.monotonic(), end, "nichts passiert")
            time.sleep(0.01)

    # the other side

    def note(self, actor, text="Hallo Erna", who="https://b.test/users/max", number=1, kind="Create", **more):
        thing = f"{who}/statuses/{number}"
        note = {"id": thing, "type": "Note", "attributedTo": who, "content": f"<p>{text}</p>", "to": actor, "published": "2026-12-27T20:58:06+01:00",
                "tag": {"type": "Mention", "href": actor, "name": "@erna"}, **more}
        return {"id": f"{thing}#{kind}", "type": kind, "actor": who, "to": actor, "object": note}

    def post(self, actor, activity, key=None, key_id=None, modern=False, change=None, at=None, body=None):
        path = actor[len("https://chat.lichat.test"):] + "/eingang"
        raw = body if body is not None else json.dumps(activity).encode()
        key_id, now = key_id or activity["actor"] + "#main-key", int(self.clock() if at is None else at)
        if modern:
            headers = self.modern(key or KEYS[0], key_id, path, raw, now)
        else:
            headers = fediverse.signed(key or KEYS[0], key_id, "POST", "chat.lichat.test", path, now, raw)
        if change:
            raw = change(headers, raw) or raw
        return self.call("POST", path, headers=headers, raw=raw)[0]

    @staticmethod
    def modern(key, key_id, path, raw, now):
        from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
        digest = "sha-256=:" + base64.b64encode(hashlib.sha256(raw).digest()).decode() + ":"
        params = f'("@method" "@target-uri" "content-digest");created={now};keyid="{key_id}";alg="rsa-v1_5-sha256"'
        base = f'"@method": POST\n"@target-uri": https://chat.lichat.test{path}\n"content-digest": {digest}\n"@signature-params": {params}'
        proof = base64.b64encode(serialization.load_der_private_key(key, None).sign(base.encode(), PKCS1v15(), hashes.SHA256())).decode()
        return {"Host": "chat.lichat.test", "Content-Digest": digest, "Signature-Input": "sig1=" + params, "Signature": f"sig1=:{proof}:"}

    # ------------------------------------------------------------------------------------------------------------ off

    def test_off_there_is_nothing(self):
        actor = self.on()
        with contextlib.redirect_stderr(self.log):
            self.app = create_app(self.folder.name + "/daten", clock=self.clock, address="lichat.test", federation={}, bridge={})
        for path in ("/.well-known/webfinger?resource=acct:erna@lichat.test", actor[24:], "/fedi/server"):
            self.assertEqual(self.call("GET", path)[0], 404)
        self.assertNotIn("fediverse", self.call("GET", "/v1/server")[1])
        for method, path in (("GET", ""), ("PUT", ""), ("DELETE", ""), ("PUT", "/geraet"), ("POST", "/suchen"), ("POST", "/senden"), ("POST", "/sperren")):
            status, said = self.call(method, "/v1/fediverse" + path, {}, self.erna["token"])
            self.assertEqual((status, said["grund"]), (403, "bruecke_aus"))
        self.assertEqual(self.other.asked + self.other.got, [])

    def test_the_test_switch_cannot_be_on_by_mistake(self):
        def start(home, **settings):
            with contextlib.redirect_stderr(io.StringIO()):
                return fediverse.Bridge.from_settings(self.app.store, self.app.doorbell, home, {"LICHAT_FEDIVERSE": "alle", **settings})
        ca = str(self.other.ca)
        for home, settings in (("example.org", {"LICHAT_FEDIVERSE_TESTNETZ": ca}), ("lichat.test", {"LICHAT_FEDIVERSE_TESTNETZ": ca, "LICHAT_OEFFENTLICH": "https://example.org"}),
                               ("example.org", {"LICHAT_FEDIVERSE_TESTZIELE": "b.test=127.0.0.1:1"}), ("lichat.test", {"LICHAT_FEDIVERSE_TESTNETZ": ca, "LICHAT_FEDIVERSE_TESTZIELE": "b.test=192.0.2.1:1"}),
                               ("", {}), ("example.org", {"LICHAT_FEDIVERSE": "an"})):
            with self.assertRaises(SystemExit, msg=str((home, settings))):
                start(home, **settings)
        normal, test = start("example.org"), self.app.bridge
        self.assertEqual([normal.talks_to(h) for h in ("example.net", "b.test", "example.org", "localhost", "127.0.0.1")], [True, False, False, False, False])
        self.assertEqual([test.talks_to(h) for h in ("example.net", "b.test", "lichat.test", "chat.lichat.test")], [False, True, False, False])

    def test_lists_of_servers(self):
        self.app = self.start(LICHAT_FEDIVERSE_GESPERRT="b.test")
        self.assertEqual([self.app.bridge.talks_to(h) for h in ("b.test", "social.b.test", "xb.test")], [False, False, True])
        self.app = self.start(LICHAT_FEDIVERSE="liste", LICHAT_FEDIVERSE_SERVER="b.test")
        self.assertEqual([self.app.bridge.talks_to(h) for h in ("b.test", "social.b.test", "c.test")], [True, True, False])

    # ------------------------------------------------------------------------------------------------- on, off, profile

    def test_only_who_turned_it_on_is_there(self):
        paula = self.device("paula")
        self.assertEqual(self.call("GET", "/v1/fediverse", token=self.erna["token"]), (200, {"an": False}))
        unknown = self.call("GET", "/.well-known/webfinger?resource=acct:niemand@lichat.test")
        self.assertEqual(self.call("GET", "/.well-known/webfinger?resource=acct:erna@lichat.test"), unknown)
        self.assertEqual(unknown[0], 404)
        actor = self.on()
        self.assertEqual(self.call("GET", "/v1/server")[1]["fediverse"], 1)
        self.assertEqual(self.call("GET", "/.well-known/webfinger?resource=acct:paula@lichat.test"), unknown)
        for resource in ("acct:erna@lichat.test", "acct%3Aerna%40lichat.test", "acct:Erna@Lichat.test", "acct:erna@chat.lichat.test", actor):
            status, found = self.call("GET", "/.well-known/webfinger?resource=" + resource)
            self.assertEqual((status, found["subject"], found["links"][0]["href"], self.head["Content-Type"]), (200, "acct:erna@lichat.test", actor, "application/jrd+json"))
        status, profile = self.call("GET", actor[24:])
        self.assertEqual((status, self.head["Content-Type"], profile["name"], profile["discoverable"], profile["publicKey"]["owner"]),
                         (200, "application/activity+json", "Erna Mustermann", False, actor))
        self.assertNotIn("icon", profile)
        self.assertEqual(self.call("GET", actor[24:] + "/ausgang")[1]["totalItems"], 0)
        neutral = self.call("GET", "/.well-known/webfinger?resource=acct:chat.lichat.test@lichat.test")[1]
        self.assertEqual((neutral["subject"], neutral["links"][0]["href"]), ("acct:chat.lichat.test@lichat.test", "https://chat.lichat.test/fedi/server"))
        shown = self.call("GET", "/fedi/server")[1]
        self.assertNotRegex(json.dumps({**shown, "publicKey": None}).lower(), r"\berna\b")          # not in „username“
        self.assertEqual(self.call("PUT", "/v1/fediverse/geraet", {"schluessel": paula["schluessel"]}, paula["token"])[1]["grund"], "nicht_an")
        for bad in ({"name": ""}, {"name": "a\nb"}, {"name": "x" * 41}, {"name": "\u202egnulk"}, {"schluessel": "AAAA"}, {"schluessel": base64.b64encode(bytes(32)).decode()}, {"name": 5}):
            self.assertEqual(self.call("PUT", "/v1/fediverse", {"name": "Paula", "schluessel": paula["schluessel"], **bad}, paula["token"])[1]["grund"], "ungueltig", bad)

    def test_off_is_a_pause(self):
        self.other.person("max", shared="https://b.test/inbox")
        actor = self.on()
        self.post(actor, self.note(actor))
        self.send()
        self.receipt()
        unknown = self.call("GET", "/fedi/p/" + "0" * 32)
        off = {"an": False, "pause": True, "adresse": "erna@lichat.test", "name": "Erna Mustermann", "gesperrt": []}
        self.assertEqual(self.call("DELETE", "/v1/fediverse", token=self.erna["token"]), (200, off))
        self.assertEqual(self.call("GET", "/v1/fediverse", token=self.erna["token"]), (200, off))
        self.assertEqual((self.call("GET", actor[24:]), self.call("GET", actor[24:] + "/ausgang")), (unknown, unknown), "never 410: that means for good")
        self.assertEqual(self.call("GET", "/.well-known/webfinger?resource=acct:erna@lichat.test")[0], 404)
        self.assertEqual(self.post(actor, self.note(actor, number=2)), 404)
        self.assertEqual(self.send(mid="cd" * 8)[1]["grund"], "nicht_an")
        self.assertEqual((self.box(), len(self.other.got), self.app.bridge.waiting), ([], 1, []), "nobody is told")
        self.clock.now += 400 * 24 * 3600
        self.app.bridge.tidy()
        self.app = self.start()
        self.assertEqual(self.on(), actor, "the same one: who knew it still reaches it")
        self.assertEqual(self.post(actor, self.note(actor, number=3)), 202)
        self.send(mid="ef" * 8)
        self.until(lambda: len(self.other.got) == 2)

    def test_leaving_says_goodbye_and_forgets_the_key(self):
        who = self.other.person("max", shared="https://b.test/inbox")
        actor = self.on()
        self.assertEqual(self.post(actor, self.note(actor)), 202)
        self.send()
        self.receipt()
        self.assertEqual(self.call("DELETE", "/v1/fediverse/profil", token=self.erna["token"]), (200, {"an": False}))
        self.assertEqual(self.app.bridge.person(mark=actor[-32:])["name"], "")
        self.app.store.db.execute("UPDATE fedi_personen SET name = 'Erna Mustermann'")           # one from before
        self.app.bridge._tables()
        self.assertEqual(self.app.bridge.person(mark=actor[-32:])["name"], "")
        self.assertEqual(self.call("GET", actor[24:])[0], 410)
        self.assertEqual(self.call("GET", "/.well-known/webfinger?resource=acct:erna@lichat.test")[0], 404)
        self.until(lambda: len(self.other.got) == 2)
        host, path, headers, body = self.other.got[1]
        self.assertEqual((host, path, json.loads(body)["type"], json.loads(body)["object"]), ("b.test", "/inbox", "Delete", actor))
        mark = actor[-32:]
        self.until(lambda: self.app.bridge.person(mark=mark)["schluessel"] is None)
        self.assertIsNone(self.app.bridge.person(mark=mark)["username"])
        self.assertEqual(self.post(actor, self.note(actor, number=2)), 410)
        self.assertNotEqual(self.on(), actor, "a new one behind the address")
        self.assertEqual(self.call("GET", actor[24:])[0], 410)
        self.assertEqual(who, "https://b.test/users/max")

    def test_the_key_goes_after_a_day_even_if_nobody_listens(self):
        self.other.person("max")
        actor = self.on()
        self.post(actor, self.note(actor))
        self.other.answer = 500
        self.call("DELETE", "/v1/fediverse", token=self.erna["token"])          # out of a pause, too
        self.call("DELETE", "/v1/fediverse/profil", token=self.erna["token"])
        self.until(lambda: self.other.got)
        self.clock.now += 24 * 3600 + 1
        self.app.bridge.tidy()
        self.assertIsNone(self.app.bridge.person(mark=actor[-32:])["schluessel"])

    def test_it_goes_with_the_account(self):
        """On, paused, and while the bridge is off."""
        self.other.person("max", shared="https://b.test/inbox")
        actor = self.on()
        self.assertEqual(self.post(actor, self.note(actor)), 202)
        self.send()
        self.receipt()
        self.assertEqual(self.call("POST", "/v1/konto/loeschen", {"name": "erna"}, token=self.erna["token"])[0], 200)
        self.assertEqual(self.call("GET", actor[24:])[0], 410)
        self.until(lambda: len(self.other.got) == 2)
        self.assertEqual(json.loads(self.other.got[1][3])["type"], "Delete")
        self.assertIsNone(self.app.bridge.person(mark=actor[-32:])["username"])

        store = self.app.store
        store.register(store.create_invite(), "moritz", "k" * 40)
        store.db.execute("INSERT INTO fedi_personen VALUES ('m', 'moritz', 'Moritz', x'01', 2, 1)")
        fediverse.forget_profile(store, "moritz")
        store.remove_account("moritz")
        self.assertEqual(store.db.execute("SELECT username, name, schluessel, an FROM fedi_personen WHERE kennung = 'm'").fetchone(), (None, "", None, 0))

    def test_the_last_device_pauses_it(self):
        actor, second = self.on(), self.device("erna", self.erna)
        self.call("PUT", "/v1/fediverse/geraet", {"schluessel": second["schluessel"]}, second["token"])
        self.call("DELETE", "/v1/devices/me", token=self.erna["token"])
        self.assertEqual(self.call("GET", actor[24:])[0], 200)
        self.call("DELETE", "/v1/devices/me", token=second["token"])
        self.assertEqual(self.call("GET", actor[24:])[0], 404)
        self.clock.now += 30 * 24 * 3600 - 5
        self.app.bridge.tidy()
        self.assertEqual(self.call("GET", actor[24:])[0], 404)
        self.clock.now += 10
        self.app.bridge.tidy()
        self.assertEqual(self.call("GET", actor[24:])[0], 410, "nobody can come back to it")

    # ---------------------------------------------------------------------------------------------------- searching

    def test_searching(self):
        def search(address):
            status, said = self.call("POST", "/v1/fediverse/suchen", {"adresse": address}, self.erna["token"])
            return said if status == 200 else said["grund"]
        self.other.person("max")
        self.assertEqual(search("max@b.test"), "nicht_an")
        self.on()
        self.assertEqual(search("max@b.test"), {"adresse": "max@b.test", "wer": "https://b.test/users/max", "name": "Max Mustermann"})
        for _, path, headers in self.other.asked:
            self.assertNotIn("erna", (path + json.dumps({**headers, "Signature": re.sub(r'signature="[^"]*"', "", headers.get("Signature", ""))})).lower())
        asked = [h for _, p, h in self.other.asked if p == "/users/max"][0]
        self.assertIn('keyId="https://chat.lichat.test/fedi/server#schluessel"', asked["Signature"])
        self.assertEqual([search(a) for a in ("niemand@b.test", "max", "max@localhost", "max@example.org", "paula@lichat.test", None, "max@b.test/x")],
                         ["unbekannt", "ungueltig", "ungueltig", "server_gesperrt", "eigener_server", "ungueltig", "ungueltig"])
        # an account that lies elsewhere: b.test lets social.b.test answer, once
        moved = self.other.person("lisa", "social.b.test", "lisa@c.test")
        self.other.names["social.b.test", "lisa@c.test"] = ("lisa@c.test", moved)
        self.other.moved["c.test"] = "https://social.b.test/.well-known/webfinger?{query}"
        self.assertEqual(search("lisa@c.test")["wer"], moved)
        self.other.moved["social.b.test"] = "https://b.test/.well-known/webfinger?{query}"
        self.assertEqual(search("lisa@c.test"), "unverstaendlich")
        for place in ("https://example.org/.well-known/webfinger?{query}", "http://social.b.test/.well-known/webfinger?{query}", "https://social.b.test/users/lisa?{query}", "https://social.b.test:8443/.well-known/webfinger?{query}"):
            self.other.moved = {"c.test": place}
            self.assertIn(search("lisa@c.test"), ("unverstaendlich", "nicht_erreichbar"), place)

    def test_an_answer_that_is_no_person(self):
        self.on()
        who = self.other.person("max")
        good = self.other.people[who]
        for bad in ({"id": who + "x"}, {"type": "Note"}, {"inbox": "https://c.test/inbox"}, {"inbox": None}, {"publicKey": {**good["publicKey"], "owner": "https://b.test/users/lisa"}},
                    {"publicKey": {**good["publicKey"], "id": "https://c.test/key"}}, {"publicKey": 5}, {"preferredUsername": "a b"}):
            self.other.people[who] = {**good, **bad}
            self.assertEqual(self.call("POST", "/v1/fediverse/suchen", {"adresse": "max@b.test"}, self.erna["token"])[1]["grund"], "unverstaendlich", bad)
        self.other.people[who] = {**good, "name": "Max\n\u202eMuster\u0007 <b>" + "x" * 90}
        self.assertEqual(self.call("POST", "/v1/fediverse/suchen", {"adresse": "max@b.test"}, self.erna["token"])[1]["name"], ("Max Muster <b>" + "x" * 90)[:40])

    # ------------------------------------------------------------------------------------------------------- sending

    def test_sending(self):
        who, second = self.other.person("max"), None
        actor = self.on()
        second = self.device("erna", self.erna)
        self.call("PUT", "/v1/fediverse/geraet", {"schluessel": second["schluessel"]}, second["token"])
        self.assertEqual(self.send("Hallo <Max> & https://example.org/a?b=1.\nZeile 2\n\nAbsatz", antwort_auf=who + "/statuses/7"), (200, {"ok": True}))
        self.until(lambda: self.other.got)
        host, path, headers, body = self.other.got[0]
        said = json.loads(body)
        self.assertEqual((host, path, said["to"], said["cc"], said["object"]["to"], said["object"]["tag"][0]["href"]), ("b.test", "/users/max/inbox", [who], [], [who], who))
        self.assertEqual(said["object"]["content"], '<p>Hallo &lt;Max&gt; &amp; <a href="https://example.org/a?b=1" rel="nofollow noopener">https://example.org/a?b=1</a>.<br>Zeile 2</p><p>Absatz</p>')
        self.assertEqual((said["object"]["inReplyTo"], said["object"]["id"]), (who + "/statuses/7", f"{actor}/n/{'ab' * 8}"))
        low = {k.lower(): v for k, v in headers.items()}
        sign = fediverse.Signature("POST", path, "b.test", low.get, body, self.clock())
        self.assertEqual(sign.key_id, actor + "#schluessel")
        self.assertTrue(sign.by(self.call("GET", actor[24:])[1]["publicKey"]["publicKeyPem"]))
        for me in (self.erna, second):
            self.until(lambda: self.call("GET", "/v1/messages", token=me["token"])[1]["messages"])
            self.assertEqual(self.box(me), [{"t": "zustellung", "id": "ab" * 8, "stand": "zugestellt"}])
        self.assertEqual(self.send("noch einmal"), (200, {"ok": True}))
        time.sleep(0.1)
        self.assertEqual(len(self.other.got), 1, "the same one only once")

    def test_quick_ones_keep_their_order_in_one_conversation(self):
        """Others sort by the time and make a conversation of what refers to nothing."""
        self.other.person("max")
        actor = self.on()
        mids = [f"{n:016x}" for n in range(1, 9)]
        for before, mid in zip([None] + mids, mids):
            self.assertEqual(self.send(f"Nummer {mid}", mid=mid, **({"antwort_mid": before} if before else {})), (200, {"ok": True}))
        self.until(lambda: len(self.other.got) == 8)
        said = [json.loads(g[3])["object"] for g in self.other.got]
        self.assertEqual([s.get("inReplyTo") for s in said], [None] + [f"{actor}/n/{m}" for m in mids[:-1]])
        times = [s["published"] for s in said]
        self.assertEqual(times, sorted(set(times)))
        self.assertTrue(all(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", t) for t in times))
        for bad in ("x", 5, "https://b.test/1", "AB" * 8):
            self.assertEqual(self.send("Hallo", mid="cd" * 8, antwort_mid=bad)[1]["grund"], "ungueltig")

    def test_the_database_alone_does_not_say_with_whom(self):
        self.other.person("max")
        self.on()
        self.assertEqual(self.send("Hallo")[0], 200)
        self.until(lambda: self.other.got)
        kept = self.app.store.db.execute("SELECT * FROM fedi_kontakte").fetchall()
        self.assertEqual(len(kept), 1)
        self.assertNotIn(b"b.test", b"".join(p.read_bytes() for p in self.app.store.dir.iterdir() if p.is_file()))
        bridge = self.app.bridge
        self.assertTrue(bridge._open_contact(kept[0][0], kept[0][2]).startswith("https://b.test/"))
        self.assertIsNone(bridge._open_contact("0" * 32, kept[0][2]))
        self.send("Noch einmal", mid="cd" * 8)
        self.assertEqual(self.app.store.db.execute("SELECT count(*) FROM fedi_kontakte").fetchone()[0], 1)
        bridge.contact_key = bytes(64)                  # restored without the file: nobody to tell, and still off
        self.assertEqual(self.app.bridge.leave("erna"), {"an": False})

    def test_what_cannot_be_sent(self):
        self.other.person("max")
        self.assertEqual(self.send()[1]["grund"], "nicht_an")
        self.on()
        second = self.device("erna", self.erna)
        cases = [({"me": second}, "nicht_an"), ({"text": " \n "}, "ungueltig"), ({"text": "\ud800"}, "ungueltig"), ({"text": 5}, "ungueltig"), ({"text": "ä" * 5001}, "zu_lang"), ({"mid": "x"}, "ungueltig"),
                 ({"who": "http://b.test/users/max"}, "ungueltig"), ({"address": "erna@lichat.test"}, "eigener_server"), ({"address": "max@example.org"}, "server_gesperrt"),
                 ({"who": "https://b.test/users/lisa"}, "neues_konto"), ({"address": "niemand@b.test"}, "unbekannt"), ({"antwort_auf": "x"}, "ungueltig")]
        for more, reason in cases:
            status, said = self.send(**more)
            self.assertEqual((status, said.get("grund")), (fediverse.ERRORS[reason][0], reason), more)
        self.assertEqual(self.send("ä" * 5000)[0], 200)
        self.call("POST", "/v1/fediverse/sperren", {"adresse": "b.test", "an": True}, self.erna["token"])
        self.assertEqual(self.send(mid="cd" * 8)[1]["grund"], "selbst_gesperrt")

    def test_they_arrive_as_they_were_written(self):
        self.other.person("max")
        self.other.person("lisa")
        self.on()
        late, slow = [0], self.other.http.RequestHandlerClass
        before = slow.do_POST

        def dawdle(handler):
            late[0] += 1
            time.sleep(0.08 if late[0] % 2 else 0)
            before(handler)
        slow.do_POST = dawdle
        for n in range(6):
            self.assertEqual(self.send(f"N{n}", mid=f"{n:016x}")[0], 200)
        self.until(lambda: len(self.other.got) == 6)
        self.assertEqual([re.search("N[0-9]", g[3].decode())[0] for g in self.other.got], [f"N{n}" for n in range(6)])
        self.until(lambda: not self.app.bridge.waiting)
        # one that has to wait keeps back only what goes to the same person
        self.other.got.clear()
        self.other.answer = 503
        self.send("M1", mid="a1" * 8)
        self.until(lambda: any(s.tries for s in self.app.bridge.waiting))
        self.other.answer = 202
        self.send("M2", mid="a2" * 8)
        self.send("L", mid="a3" * 8, address="lisa@b.test", who="https://b.test/users/lisa")
        self.until(lambda: len(self.other.got) == 2)
        self.assertIn(b">L<", self.other.got[1][3])
        self.clock.now += 16
        self.until(lambda: len(self.other.got) == 4)
        self.assertEqual([re.search("M[0-9]", g[3].decode())[0] for g in self.other.got[2:]], ["M1", "M2"])

    def test_not_there_and_the_deadline(self):
        self.other.person("max")
        self.on()
        self.other.answer = 503
        self.send("Geheimnis-Nr-1")
        self.until(lambda: self.other.got and not self.app.bridge.waiting[0].busy)
        self.assertEqual(self.box(), [])
        self.other.answer = 202
        self.clock.now += 16
        self.app.bridge.pump()
        self.assertEqual(self.receipt()[0]["stand"], "zugestellt")
        for answer, reason in ((503, "nicht_erreichbar"), (401, "abgelehnt")):
            self.other.answer = answer
            self.send(mid=f"{answer:016x}")
            for _ in range(40):
                self.until(lambda: not any(s.busy for s in self.app.bridge.waiting))
                self.clock.now += 100
                self.app.bridge.pump()
            self.assertEqual(self.receipt(), [{"t": "zustellung", "id": f"{answer:016x}", "stand": "gescheitert", "grund": reason}])
        self.other.answer = 404
        self.send(mid="11" * 8)
        self.assertEqual(self.receipt()[0]["grund"], "abgelehnt")

    def test_restart_and_switching_off_while_something_waits(self):
        self.other.person("max")
        self.on()
        self.other.answer = 503
        self.send()
        self.until(lambda: self.other.got and not self.app.bridge.waiting[0].busy)
        self.app.bridge.waiting.clear()             # the old process is gone
        self.app = self.start()
        self.assertEqual(self.box(), [{"t": "zustellung", "id": "ab" * 8, "stand": "gescheitert", "grund": "neustart"}])
        self.app = self.start()
        self.assertEqual(self.box(), [], "said once")
        self.send(mid="cd" * 8)
        self.call("DELETE", "/v1/fediverse", token=self.erna["token"])
        self.assertEqual(self.box()[-1]["grund"], "abgeschaltet")

    def test_no_text_in_any_file(self):
        self.other.person("max")
        actor = self.on()
        self.other.answer = 503
        self.send("Ausgehend-Geheim-4711")
        self.post(actor, self.note(actor, "Eingehend-Geheim-4711"))
        self.post(actor, self.note(actor, "Falsch-Geheim-4711", number=3), key=KEYS[1])
        self.assertEqual(len(self.box(keep=True)), 1)
        for file in Path(self.folder.name, "daten").rglob("*"):
            if file.is_file():
                data = file.read_bytes()
                for word in (b"Geheim-4711", b"max@b.test", b"users/max/statuses"):
                    self.assertNotIn(word, data, file.name)
        self.assertNotRegex(self.log.getvalue(), r"4711|max|erna")

    def test_limits(self):
        self.other.person("max")
        self.on()
        self.app.bridge.sends.limit = 2
        self.assertEqual([self.send(mid=f"{n:016x}")[0] for n in range(3)], [200, 200, 429])
        self.assertEqual(self.send(mid="ff" * 8)[1]["warten"], 600)
        self.app.bridge.new_people.limit, self.app.bridge.sends.limit = 1, 100
        self.other.person("lisa")
        self.assertEqual(self.send(address="lisa@b.test", who="https://b.test/users/lisa", mid="aa" * 8)[0], 429)
        self.assertEqual(self.send(mid="bb" * 8)[0], 200)

    # ------------------------------------------------------------------------------------------------------ receiving

    def test_receiving(self):
        who, actor = self.other.person("max"), self.on()
        mention = f'<span class="h-card"><a href="{actor}" class="u-url mention">@<span>erna</span></a></span> '
        self.assertEqual(self.post(actor, self.note(actor, mention + 'Grüße &amp; &lt;b&gt;<br>zweite <script>x()</script><a href="https://example.org/lang"><span class="invisible">https://</span>example.org/lang</a>')), 202)
        got = self.box()
        self.assertEqual(got, [{"t": "nachricht", "adresse": "max@b.test", "wer": who, "name": "Max Mustermann", "id": who + "/statuses/1", "at": 1798401486,
                                "text": "Grüße & <b>\nzweite https://example.org/lang"}])
        self.assertEqual(self.post(actor, self.note(actor), modern=True), 202, "again: said thank you …")
        self.assertEqual(self.box(), [], "… and dropped")
        self.assertEqual(self.post(actor, self.note(actor, "neu", number=2, to=[actor], cc=[], tag=[], inReplyTo=f"{actor}/n/{'ab' * 8}"), modern=True), 202)
        self.assertEqual(self.box()[0]["antwort_mid"], "ab" * 8)
        self.assertEqual(self.post(actor, self.note(actor, "anders", kind="Update", updated="2026-12-27T19:59:00Z")), 202)
        changed = self.box()[0]
        self.assertEqual((changed["t"], changed["text"], changed["at"]), ("geaendert", "anders", 1798401540))
        self.post(actor, self.note(actor, "noch anders", kind="Update"))
        self.assertEqual(self.box()[0]["at"], int(self.clock()), "no time of its own: now")
        for thing in (who + "/statuses/1", {"type": "Tombstone", "id": who + "/statuses/2"}):
            self.assertEqual(self.post(actor, {"id": "x", "type": "Delete", "actor": who, "object": thing}), 202)
            self.assertEqual(self.box()[0]["t"], "geloescht")
        self.post(actor, self.note(actor, kind="Update"))
        self.assertEqual(self.box(), [], "deleted stays deleted")
        self.post(actor, {"id": "x", "type": "Delete", "actor": who, "object": who + "/statuses/9"})
        self.post(actor, self.note(actor, number=9))
        self.assertEqual(self.box(), [], "the delete was here first")

    def test_everything_a_message_can_hold(self):
        who, actor = self.other.person("max"), self.on()
        self.post(actor, self.note(actor, "x" * 20_001, summary="Achtung\nZeile " + "y" * 300, attachment=[
            {"type": "Document", "mediaType": "image/png", "url": "https://b.test/a.png", "name": "Ein\nBild"}, {"type": "Video", "url": "https://b.test/v"},
            {"mediaType": "image/png", "url": "http://b.test/a.png"}, {"url": "javascript:x"}, {"mediaType": "audio/ogg", "url": [{"href": "https://b.test/t.ogg"}]}, 5], published="2099-01-01T00:00:00Z"))
        got = self.box()[0]
        self.assertEqual((len(got["text"]), got["gekuerzt"], len(got["hinweis"]), got["at"]), (20_000, True, 200, int(self.clock())))
        self.assertEqual(got["anhaenge"], [{"art": "bild", "url": "https://b.test/a.png", "alt": "Ein Bild"}, {"art": "video", "url": "https://b.test/v", "alt": ""}, {"art": "ton", "url": "https://b.test/t.ogg", "alt": ""}])
        for number, more in enumerate(({"to": [actor, who]}, {"cc": who + "/followers"}, {"to": PUBLIC}, {"cc": [PUBLIC]}, {"type": "Question", "to": PUBLIC}, {"type": "Article"}, {"content": "", "attachment": []}), 10):
            self.assertEqual(self.post(actor, self.note(actor, number=number, **more)), 202)
        self.assertEqual(self.box(), [], "only what is for this one person alone")

    def test_a_poll_is_a_text(self):
        self.other.person("max")
        actor = self.on()
        choices = [{"type": "Note", "name": n, "replies": {"totalItems": 0}} for n in ("Ja", "Nein\n\u202ex", "")] + [5]
        poll = lambda text="Kommst du?", **more: self.note(actor, text, **{"type": "Question", "oneOf": choices, **more})
        self.post(actor, poll())
        end = "[Abstimmen geht in LiChat nicht. Antworte mit einer Nachricht.]"
        got = self.box()
        self.assertEqual([(g["t"], g["text"]) for g in got], [("nachricht", f"Kommst du?\n\n[Umfrage, eine Antwort möglich]\n• Ja\n• Nein x\n{end}")])
        self.assertEqual(self.post(actor, poll(kind="Update")), 202)
        self.assertEqual(self.box(), [], "a vote changes no words")
        self.post(actor, poll("Kommst du mit?", kind="Update", updated="2026-12-27T21:00:00Z"))
        self.assertEqual([(g["t"], g["text"][:14]) for g in self.box()], [("geaendert", "Kommst du mit?")])
        self.post(actor, poll("x" * 19_990, number=2, oneOf=None, anyOf=choices * 30))
        got = self.box()[0]
        self.assertEqual((len(got["text"]), got["gekuerzt"], got["text"].count("• "), "mehrere Antworten" in got["text"], got["text"].endswith(end)), (20_000, True, 20, True, True))
        for number, odd in enumerate((None, "x", {}, [], [None]), 3):
            self.post(actor, poll(number=number, oneOf=odd))
        self.assertEqual([g["text"] for g in self.box()], ["Kommst du?"] * 5)

    def test_the_profile_in_a_browser(self):
        actor = self.on(name="Erna <b>&\"' M")
        path, browser = actor[24:], {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
        status, page = self.call("GET", path, headers=browser)
        self.assertEqual((status, self.head["Content-Type"]), (200, "text/html; charset=utf-8"))
        self.assertIn("default-src 'none'", self.head["Content-Security-Policy"])
        self.assertIn("Erna &lt;b&gt;&amp;&quot;&#x27; M", page)
        self.assertIn("@erna@lichat.test", page)
        self.assertNotIn("<b>", page)
        self.assertIn("steht keine Person", self.call("GET", "/fedi/server", headers=browser)[1])
        for accept in ({}, {"Accept": "*/*"}, {"Accept": fediverse.ACCEPT}, {"Accept": "application/activity+json, text/html;q=0.1"}, {"Accept": 'text/html, application/ld+json; profile="x"'}):
            self.assertEqual((self.call("GET", path, headers=accept)[1]["id"], self.head["Content-Type"]), (actor, "application/activity+json"), accept)
        self.assertEqual(self.call("GET", "/fedi/p/" + "0" * 32, headers=browser)[0], 404)
        self.call("DELETE", "/v1/fediverse", token=self.erna["token"])
        self.assertEqual(self.call("GET", path, headers=browser), self.call("GET", "/fedi/p/" + "0" * 32, headers=browser))

    def test_attacks(self):
        max_, lisa, actor = self.other.person("max"), self.other.person("lisa", key=KEYS[1]), self.on()

        def other_body(headers, raw):
            return raw.replace(b"Hallo", b"Hollo")

        def both_changed(headers, raw):
            raw = other_body(headers, raw)
            headers["Digest"] = fediverse._digest(raw)
            return raw

        def swap(name, value):
            return lambda headers, raw: headers.__setitem__(name, value)

        def without(part):
            return lambda headers, raw: headers.__setitem__("Signature", headers["Signature"].replace(part, ""))
        foreign = self.note(actor, who=max_)
        foreign["object"]["attributedTo"] = lisa
        elsewhere = self.note(actor)
        elsewhere["object"]["id"] = "https://c.test/1"
        cases = {
            "body": dict(change=other_body), "body and digest": dict(change=both_changed), "no digest": dict(change=lambda h, r: h.pop("Digest") and None), "no signature": dict(change=lambda h, r: h.pop("Signature") and None),
            "old": dict(at=self.clock() - 301), "early": dict(at=self.clock() + 301), "date moved": dict(at=self.clock() - 900, change=swap("Date", email.utils.formatdate(self.clock(), usegmt=True))),
            "digest not signed": dict(change=without(" digest")), "host": dict(change=swap("Host", "b.test")), "wrong key": dict(key=KEYS[1]), "somebody else's key": dict(key=KEYS[1], key_id=lisa + "#main-key"),
            "key from another server": dict(key_id="https://c.test/users/max#main-key"), "http key": dict(key_id="http://b.test/users/max#main-key"),
            "modern body": dict(modern=True, change=other_body), "modern old": dict(modern=True, at=self.clock() - 301), "modern wrong key": dict(modern=True, key=KEYS[1]),
            "written by another": dict(activity=foreign), "lies elsewhere": dict(activity=elsewhere)}
        for name, case in cases.items():
            self.app.bridge.tried.clear()
            activity = case.pop("activity", None) or self.note(actor)
            self.assertEqual(self.post(actor, activity, **case), 401, name)
        self.app.bridge.tried.clear()
        self.assertEqual(self.post(actor, {**self.note(actor), "actor": "https://example.org/users/max"}), 403)
        for body, status in ((b"[]", 400), (b"{", 400), (b"[" * 100_000, 400), (b'{"actor": 5}', 401), (b" " * (fediverse.MAX_IN + 1), 413)):
            self.assertEqual(self.post(actor, {"actor": max_}, body=body), status)
        self.assertEqual(self.post(actor[:-1] + ("0" if actor[-1] != "0" else "1"), self.note(actor)), 404)
        self.assertEqual(self.post(actor, {"id": "x", "type": "Delete", "actor": max_, "object": lisa + "/statuses/1"}), 202)
        self.assertEqual(self.box(), [])
        # somebody cannot delete or change what another one wrote
        self.post(actor, self.note(actor))
        self.post(actor, {"id": "x", "type": "Delete", "actor": lisa, "object": max_ + "/statuses/1"}, key=KEYS[1])
        self.assertEqual([m["t"] for m in self.box()], ["nachricht"])

    def test_long_nonsense_holds_nobody_up(self):
        """Patterns and the parser run while everybody else waits: no text a stranger sends may take them long (Michelle, 27.12.)."""
        def signature(**header):
            header = {"host": "h.test", **{k.replace("_", "-"): v for k, v in header.items()}}
            with self.assertRaises(fediverse.NotTaken):
                fediverse.Signature("POST", "/x", "h.test", header.get, b"{}", time.time())
        n, fine = 250_000, 'headers="(request-target) host digest date"'
        for job in (lambda: signature(signature="a" * n), lambda: signature(signature=",a" * 2000), lambda: signature(signature="," + " " * 4000),
                    lambda: signature(signature=fine, digest="," * n), lambda: signature(signature=fine, digest="x", date="9" * n),
                    lambda: signature(signature_input="a" * n), lambda: signature(signature_input="a=(" + '"b" ' * 1000), lambda: signature(signature="a", signature_input='a=("b")' + ";a=1" * 1000),
                    *(lambda c=c: fediverse.plain(c[:fediverse.MAX_HTML]) for c in ('<a href="https://x.test/">' + "a." * n + "</a>", "<svg>" * n + "</style>" * n, "<svg>" * 8000 + "</style>" * 5000,
                                                                                  '<a href="https://x.test/">b' * n, "<!--" * n, "<a " * n, "<![" * n, "&" * n, "<br>" * n, "<a b='" * n))):
            begin = time.process_time()
            job()
            self.assertLess(time.process_time() - begin, 0.8)
        actor = self.on()
        self.other.person("max")
        self.assertEqual(self.post(actor, self.note(actor, "ab " * 80_000)), 202)
        self.assertTrue(self.box()[0]["gekuerzt"])

    def test_nobody_uses_up_somebody_elses_limit(self):
        actor, who = self.on(), self.other.person("max")
        path = actor[len("https://chat.lichat.test"):] + "/eingang"
        for limiter in (self.app.bridge.incoming, self.app.bridge.incoming_each):
            limiter.limit = 3
        for _ in range(5):
            self.assertEqual(self.call("POST", path, headers={"Host": "chat.lichat.test"}, raw=b"{}")[0], 401)
            self.assertEqual(self.post(actor, self.note(actor), key=KEYS[1]), 401)
        self.assertEqual([self.post(actor, self.note(actor, number=n)) for n in range(4)], [202, 202, 202, 429])
        self.other.person("max", "c.test")
        self.assertEqual(self.post(actor, self.note(actor, who="https://c.test/users/max")), 202, "another server is not concerned")
        self.app.bridge.knocks.limit = 1
        self.clock.now += 601
        self.assertEqual([self.post(actor, self.note(actor, number=n)) for n in (8, 9)], [202, 429])
        self.assertEqual(fediverse.network_of("2001:db8::1"), fediverse.network_of("2001:db8::ffff:2"))
        self.assertNotEqual(fediverse.network_of("192.0.2.1"), fediverse.network_of("192.0.2.2"))
        self.assertTrue(who)

    def test_odd_but_signed(self):
        actor, who = self.on(), self.other.person("max")
        for odd in ({"to": [[actor]]}, {"to": [{"id": [actor]}]}, {"attributedTo": [[who]]}):
            self.assertEqual(self.post(actor, self.note(actor, **odd)), 400, odd)
        self.assertEqual(self.post(actor, self.note(actor, number="\ud800")), 401)
        self.assertEqual(self.box(), [])
        self.assertEqual(self.post(actor, self.note(actor, number=2, inReplyTo="https://b.test/\ud800", attachment=[{"mediaType": "image/png", "url": "https://b.test/\ud800"}])), 202)
        self.assertEqual({"antwort_auf", "anhaenge"} & set(self.box()[0]), set())
        self.assertEqual(self.post(actor, self.note(actor, number=3, content=None, contentMap={"de": "<p>Moin</p>"}, summaryMap={"de": "Gruß"})), 202)
        said = self.box()[0]
        self.assertEqual((said["text"], said["hinweis"]), ("Moin", "Gruß"))
        self.assertNotIn("Fehler", self.log.getvalue())

    def test_names_that_look_the_same_are_the_same(self):
        for given, there in (("Er\u200bna\u2060 M\ufeff", "Erna M"), ("\u3164Erna\u00ad", "Erna"), ("Er\u200dna", "Erna"), ("\u202eErna", "Erna"),
                             ("Fam \U0001f468\u200d\U0001f469\u200d\U0001f467", "Fam \U0001f468\u200d\U0001f469\u200d\U0001f467"), ("\u2764\ufe0f\u200d\U0001f525", "\u2764\ufe0f\u200d\U0001f525"), (5, "")):
            self.assertEqual(fediverse.shown_name(given), there)

    def test_a_faked_address(self):
        actor = self.on()
        self.other.person("max")
        # social.b.test claims its account were max@b.test – b.test itself knows nothing of that
        liar = self.other.person("max", "social.b.test", "max@b.test")
        self.other.names["b.test", "max@b.test"] = ("max@b.test", "https://b.test/users/max")
        self.assertEqual(self.post(actor, self.note(actor, who=liar)), 401)
        self.assertEqual(self.box(), [])
        # and one that is true: the account elsewhere, the address confirmed there
        true = self.other.person("lisa", "social.b.test", "lisa@c.test")
        self.assertEqual(self.post(actor, self.note(actor, who=true)), 202)
        self.assertEqual(self.box()[0]["adresse"], "lisa@c.test")

    def test_a_new_key_is_fetched_once(self):
        who, actor = self.other.person("max"), self.on()
        self.assertEqual(self.post(actor, self.note(actor)), 202)
        count = len(self.other.asked)
        self.assertEqual(self.post(actor, self.note(actor, number=2)), 202)
        self.assertEqual(len(self.other.asked), count, "remembered")
        for _ in range(3):
            self.assertEqual(self.post(actor, self.note(actor, number=3), key=KEYS[1]), 401)
        once = len(self.other.asked)
        self.assertLessEqual(once, count + 2)
        self.other.person("max", key=KEYS[1])
        self.assertEqual(self.post(actor, self.note(actor, number=3), key=KEYS[1]), 401)
        self.clock.now += 601
        self.assertEqual(self.post(actor, self.note(actor, number=3), key=KEYS[1]), 202)
        self.assertEqual(self.post(actor, self.note(actor, number=4)), 401, "the old one is void")

    def test_blocking(self):
        who, actor = self.other.person("max"), self.on()
        status, said = self.call("POST", "/v1/fediverse/sperren", {"adresse": "@Max@b.test", "wer": who, "an": True}, self.erna["token"])
        self.assertEqual((status, said["gesperrt"]), (200, ["max@b.test"]))
        self.assertEqual(self.post(actor, self.note(actor)), 202, "they hear nothing of it")
        self.other.people[who]["preferredUsername"] = "moritz"
        self.other.names["b.test", "moritz@b.test"] = ("moritz@b.test", who)
        self.clock.now += 25 * 3600
        self.assertEqual(self.post(actor, self.note(actor, number=2)), 202)
        self.assertEqual(self.box(), [], "another name does not help")
        self.assertEqual(self.call("POST", "/v1/fediverse/sperren", {"adresse": "max@b.test", "an": False}, self.erna["token"])[1]["gesperrt"], [])
        self.post(actor, self.note(actor, number=3))
        self.assertEqual(self.box()[0]["adresse"], "moritz@b.test")

    def test_follow_and_leaving(self):
        who, actor = self.other.person("max"), self.on()
        asked = len(self.other.asked)
        stranger = "https://b.test/users/weg"
        self.assertEqual(self.post(actor, {"id": "x", "type": "Delete", "actor": stranger, "object": stranger}), 202)
        self.assertEqual(len(self.other.asked), asked, "nobody is asked about somebody unknown")
        self.assertEqual(self.post(actor, {"id": who + "/follow/1", "type": "Follow", "actor": who, "object": actor}), 202)
        self.until(lambda: self.other.got)
        said = json.loads(self.other.got[0][3])
        self.assertEqual((said["type"], said["object"]["id"]), ("Reject", who + "/follow/1"))
        for kind in ("Like", "Announce", "Undo", "Flag"):
            self.assertEqual(self.post(actor, {"id": "x", "type": kind, "actor": who, "object": actor}), 202)
        self.assertEqual(self.box(), [])
        self.assertEqual(self.post(actor, {"id": "x", "type": "Delete", "actor": who, "object": who}), 202)
        self.assertEqual(self.box(), [{"t": "konto_weg", "adresse": "max@b.test", "wer": who}])

    def test_a_full_mailbox_is_told(self):
        self.other.person("max")
        actor = self.on()
        self.call("DELETE", "/v1/devices/me", token=self.device("erna", self.erna)["token"])
        self.app.store.db.execute("DELETE FROM fedi_geraete")
        self.assertEqual(self.post(actor, self.note(actor)), 503)
        self.app.bridge._join((self.erna["device"], "erna"), base64.b64decode(self.erna["schluessel"]))
        self.assertEqual(self.post(actor, self.note(actor)), 202)
        self.assertEqual(len(self.box()), 1, "sent again it comes through")

    def test_the_same_at_the_same_moment(self):
        self.other.person("max")
        actor = self.on()
        self.post(actor, self.note(actor, number=0))
        self.box()
        threads = [threading.Thread(target=self.app.bridge._note, args=(self.app.bridge.person("erna"), self.app.bridge.known["https://b.test/users/max"], self.note(actor), self.note(actor)["object"], False)) for _ in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(self.box()), 1)


class TextTest(unittest.TestCase):
    def test_html(self):
        for given, there in (("<p>a</p><p>b<br/>c</p>", "a\n\nb\nc"), ("<ul><li>a</li><li>b</li></ul>", "• a\n• b"), ('<a href="https://boese.example/x">https://gut.example</a>', "https://boese.example/x"),
                             ('<a href="https://boese.example/x">Klick hier</a>', "Klick hier (https://boese.example/x)"), ('<a href="javascript:x()">x</a>', "x"), ("a\u202eb\u0000c", "abc"), ("<!-- x -->a<style>b</style>", "a"),
                             ('<a class="mention" href="https://b.test/@max">@max</a>', "@max"), ('<a class="mention" href="https://boese.example">Bank</a>', "Bank (https://boese.example)"),
                             ("<a href='https://b.test/x'>offen", "offen (https://b.test/x)"), ("a &amp;lt; b", "a &lt; b"), ("<p>a</p>" * 3, "a\n\na\n\na")):
            self.assertEqual(fediverse.plain(given), there, given)

    def test_back_and_forth(self):
        for text in ("a & b < c", "Zeile\nZeile\n\nAbsatz", "https://example.org/?a=1&b=2, und (https://example.org/x)", "Ümläüte 👩‍👩‍👧"):
            self.assertEqual(fediverse.plain(fediverse.as_html(text)), text)

    def test_recorded_from_gotosocial(self):
        """What a real GoToSocial 0.22.6 sent (shared/fediverse/gotosocial.json): the signature covers what it has to."""
        recorded = json.loads((ROOT.parent / "shared/fediverse/gotosocial.json").read_text())
        seen = 0
        for entry in recorded:
            if entry["art"] != "POST":
                continue
            head = {k.lower(): v for k, v in entry["kopf"].items()}
            found = re.search(r'headers="([^"]*)"', head["signature"])[1].split()
            self.assertLessEqual({"(request-target)", "host", "digest", "date"}, set(found))
            content = entry["inhalt"]
            if content["type"] == "Create":
                self.assertIsInstance(content["object"]["to"], str)
                self.assertIn("Hallo Neu, Grüße & <b>Zeichen</b> https://example.org\nzweite Zeile", fediverse.plain(content["object"]["content"]))
            seen += 1
        self.assertGreaterEqual(seen, 3)


if __name__ == "__main__":
    unittest.main()
