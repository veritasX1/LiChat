"""The bridge into the Fediverse (a18c028c, docs/FEDIVERSE.md, docs/FEDIVERSE-SCHNITTSTELLE.md). Off unless whoever runs the server
turns it on; then every person decides for themselves. Text between two people, nothing public.

These messages are NOT end-to-end encrypted: this server and the other one can read them. So it holds a text only in memory:
  * what comes in is sealed for each of the person's devices at once and lies in the mailbox like that
  * what goes out waits in memory, an hour at most – after a restart it is gone and the app is told
  * in the database: who has it on, their key for signing, checksums of what was here, whom they block. No text.
  * to say goodbye when somebody switches it off, it keeps the inboxes they had to do with. Without a shared one that is the inbox of one
    person. They are sealed with a key from the file fediverseschluessel: the database alone does not say who writes with whom, this server
    could find out.
"""

import base64
import datetime
import email.utils
import hashlib
import hmac
import html
import html.parser
import http.client
import ipaddress
import json
import os
import re
import secrets
import socket
import sqlite3
import ssl
import sys
import threading
import time
import unicodedata
import urllib.parse
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from .verbund import CONNECT_S, TOTAL_S, Busy, Caller, CheckedConnection, Places, Refused, Stranger, Unreachable, is_address, place_of

VERSION = 1                          # GET /v1/server: "fediverse"
ACTIVITY = "application/activity+json"
ACCEPT = 'application/activity+json, application/ld+json; profile="https://www.w3.org/ns/activitystreams"'
CONTEXT = ["https://www.w3.org/ns/activitystreams", "https://w3id.org/security/v1"]
PEOPLE = ("Person", "Service", "Application", "Organization", "Group")
MAX_IN = 256 * 1024                  # one message from outside
MAX_ACTOR = 512 * 1024
MAX_HEADER, MAX_HTML = 4096, 80_000   # read by patterns and a parser: never longer, whatever a stranger sends
NAME_MAX, TEXT_OUT, TEXT_IN, WARNING_MAX, ALT_MAX, URL_MAX, ID_MAX, ATTACHMENTS = 40, 5000, 20_000, 200, 1500, 2000, 500, 16
CHOICES, CHOICE_MAX = 20, 200
SIGNED_S = 300                       # how old a signature may be
TRY_S = 3600                         # how long a message is tried
LEAVE_S = 24 * 3600                  # how long the others are told that a profile is gone
KNOWN_S, KEY_AGAIN_S = 24 * 3600, 600       # how long a person elsewhere is remembered; a key that does not fit is fetched again at most so often
KEEP_S = 31 * 24 * 3600              # checksums of what came
ON, PAUSED, LEFT = 1, 2, 0           # fedi_personen.an
LONELY_S = 30 * 24 * 3600            # a profile whose account has no device any more
GONE_S = 365 * 24 * 3600             # that there was a profile
REMEMBER = 5000                      # people elsewhere, in memory
WAITING, WAITING_EACH = 2000, 100    # messages on their way: altogether, of one person
STEPS = [n * 1024 for n in (1, 4, 16, 64, 256)]
SEAL = b"LiChat-Fediverse-1"
MID = re.compile(r"[0-9a-f]{16}")
MARK = re.compile(r"[0-9a-f]{32}")
USER = re.compile(r"[a-z0-9_](?:[a-z0-9_.-]{0,62}[a-z0-9_])?")

ERRORS = {
    "bruecke_aus": (403, "Dieser Server hat keine Brücke ins Fediverse"),
    "nicht_an": (409, "Das Fediverse ist bei dir nicht eingeschaltet"),
    "ungueltig": (400, "Die Eingabe passt nicht"),
    "eigener_server": (400, "Diese Person ist auf deinem eigenen Server. Schreib ihr mit LiChat"),
    "unbekannt": (404, "Diese Person gibt es dort nicht"),
    "server_gesperrt": (403, "Mit diesem Server ist dein Server nicht verbunden"),
    "selbst_gesperrt": (409, "Du hast diese Person oder ihren Server blockiert"),
    "nicht_erreichbar": (502, "Der andere Server ist gerade nicht erreichbar"),
    "unverstaendlich": (502, "Der andere Server hat unverständlich geantwortet"),
    "neues_konto": (409, "Hinter dieser Adresse steht jetzt ein anderes Konto"),
    "zu_lang": (413, f"Die Nachricht ist zu lang, höchstens {TEXT_OUT} Zeichen"),
    "zu_viele": (429, "Das war zu viel auf einmal"),
}


class Trouble(Exception):
    """Something the app is told, by a fixed word."""

    def __init__(self, reason, **more):
        super().__init__(reason)
        self.reason, self.more = reason, more
        self.status, self.text = ERRORS[reason]


class NotTaken(Exception):
    """An incoming message that is refused: [status]."""

    def __init__(self, status):
        super().__init__(status)
        self.status = status


class Document:
    """What the outside gets: JSON of a certain kind."""

    def __init__(self, content, kind=ACTIVITY, status=200):
        self.data, self.kind, self.status = json.dumps(content, ensure_ascii=False).encode() if content is not None else b"", kind, status


# ------------------------------------------------------------------------------------------------------------ text

def _turns(c):
    return 0x202A <= ord(c) <= 0x202E or 0x2066 <= ord(c) <= 0x2069


def line(text, most):
    """One line of somebody else's text: no breaks, nothing that turns the writing around."""
    text = "".join("" if _turns(c) else " " if unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") else c for c in text) if isinstance(text, str) else ""
    return " ".join(text.split())[:most].strip()


def shown_name(text):
    """The name somebody gives themselves: no signs one cannot see, or two names look the same. They may join two emojis."""
    if not isinstance(text, str):
        return ""
    text = "".join(c for i, c in enumerate(text) if not (unicodedata.category(c) == "Cf" or c in "\u034f\u115f\u1160\u2800\u3164\uffa0")
                   or c == "\u200d" and 0 < i < len(text) - 1 and unicodedata.category(text[i + 1]) == "So" and (text[i - 1] == "\ufe0f" or unicodedata.category(text[i - 1]) in ("So", "Sk")))
    return line(text, NAME_MAX)


def many_lines(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n").replace("\u2029", "\n")
    text = "".join(c for c in text if c in "\n\t" or not (_turns(c) or unicodedata.category(c) in ("Cc", "Cs")))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(part.rstrip() for part in text.split("\n"))).strip()


class _Reader(html.parser.HTMLParser):
    """HTML to plain text. A link always shows where it leads, whatever it calls itself."""
    BLOCKS = {"p", "div", "blockquote", "ul", "ol", "pre", "h1", "h2", "h3", "h4", "h5", "h6", "table", "tr", "section", "article"}
    UNSEEN = {"script", "style", "template", "head", "title", "noscript", "svg", "math", "iframe", "object"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.unseen, self.link = [], None, None        # unseen: [tag, how deep]

    def handle_starttag(self, tag, attributes):
        if self.unseen:
            self.unseen[1] += tag == self.unseen[0]
            return
        if tag in self.UNSEEN:
            self.unseen = [tag, 1]
            return
        if tag == "br":
            self.out.append("\n")
        elif tag == "li":
            self.out.append("\n• ")
        elif tag in self.BLOCKS:
            self.out.append("\n\n")
        elif tag == "a":
            self._end_link()
            given = dict(attributes)
            self.link = (len(self.out), given.get("href") or "", (given.get("class") or "").split())

    def handle_endtag(self, tag):
        if self.unseen:
            self.unseen[1] -= tag == self.unseen[0]
            if not self.unseen[1]:
                self.unseen = None
            return
        if tag == "a":
            self._end_link()
        elif tag in self.BLOCKS:
            self.out.append("\n\n")

    def handle_data(self, data):
        if not self.unseen:
            self.out.append(re.sub(r"[ \t\r\n]+", " ", data))

    def _end_link(self):
        if self.link is None:
            return
        (start, href, kinds), self.link = self.link, None
        shown = "".join(self.out[start:]).strip()
        if not re.match(r"https?://", href) or {"mention", "hashtag"} & set(kinds) and re.fullmatch(r"[@#][^\s@/]+", shown):
            return
        if shown.rstrip("/") != href.rstrip("/"):
            name, slash, _ = shown.partition("/")
            address = shown.startswith(("http://", "https://", "www.")) or slash and "." in name and not re.search(r"\s", name)
            self.out[start:] = [f"{shown} ({href})" if shown and not address else href]

    def text(self):
        self.close()
        self._end_link()
        return many_lines("".join(self.out))


def plain(content):
    reader = _Reader()
    reader.feed(content)
    return reader.text()


def as_html(text):
    def part(piece):
        out, last = [], 0
        for found in re.finditer(r"https?://[^\s<>\"]+", piece):
            url = found[0].rstrip(".,;:!?)'")
            out += [html.escape(piece[last:found.start()]), f'<a href="{html.escape(url)}" rel="nofollow noopener">{html.escape(url)}</a>']
            last = found.start() + len(url)
        return "".join(out) + html.escape(piece[last:])
    return "".join("<p>" + "<br>".join(part(row) for row in block.split("\n")) + "</p>" for block in re.split(r"\n{2,}", text))


# --------------------------------------------------------------------------------------------------------- sealing

def _hkdf(salt, key, info, length):
    prk = hmac.new(salt or bytes(32), key, "sha256").digest()
    out, block = b"", b""
    while len(out) < length:
        block = hmac.new(prk, block + info + bytes([len(out) // 32 + 1]), "sha256").digest()
        out += block
    return out[:length]


def _packet(public, to, inside):
    """A packet as core/src/anfrage.rs opens it: HPKE (RFC 9180, one message, X25519, HKDF-SHA256, AES-128-GCM), always 1072 bytes."""
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    def extract(suite, salt, label, key):
        return hmac.new(salt or bytes(32), b"HPKE-v1" + suite + label + key, "sha256").digest()

    def expand(suite, prk, label, info, length):
        block = hmac.new(prk, length.to_bytes(2, "big") + b"HPKE-v1" + suite + label + info + b"\x01", "sha256").digest()
        return block[:length]            # never more than one block here
    once = X25519PrivateKey.generate()
    sent = once.public_key().public_bytes_raw()
    kem, suite = b"KEM\x00\x20", b"HPKE\x00\x20\x00\x01\x00\x01"
    shared = expand(kem, extract(kem, b"", b"eae_prk", once.exchange(X25519PublicKey.from_public_bytes(public))), b"shared_secret", sent + public, 32)
    info = b"LiChat-Anfrage-1\n" + to.encode()
    context = b"\x00" + extract(suite, b"", b"psk_id_hash", b"") + extract(suite, b"", b"info_hash", info)
    secret = extract(suite, shared, b"secret", b"")
    key, nonce = expand(suite, secret, b"key", context, 16), expand(suite, secret, b"base_nonce", context, 12)
    return sent + AESGCM(key).encrypt(nonce, (len(inside).to_bytes(2, "big") + inside).ljust(1024, b"\0"), b"")


def seal(public, device, content):
    """[content] for one device: a new key in a packet only that device opens, then the content, filled up to a step."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    data = json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode()
    data = len(data).to_bytes(4, "big") + data
    size = next(s for s in STEPS if s >= len(data))
    key, nonce = secrets.token_bytes(32), secrets.token_bytes(12)
    return _packet(public, f"fediverse/{device}", key) + nonce + AESGCM(key).encrypt(nonce, data.ljust(size, b"\0"), SEAL)


# ------------------------------------------------------------------------------------------------------ signatures

def _digest(body):
    return "SHA-256=" + base64.b64encode(hashlib.sha256(body).digest()).decode()


def new_key():
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
    return rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(Encoding.DER, PrivateFormat.PKCS8, NoEncryption())


def public_pem(private):
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_der_private_key
    return load_der_private_key(private, None).public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()


def signed(private, key_id, method, host, path, now, body=None):
    """The headers of a signed request, in the form every server understands (draft-cavage-http-signatures-12)."""
    from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
    from cryptography.hazmat.primitives.hashes import SHA256
    from cryptography.hazmat.primitives.serialization import load_der_private_key
    headers = {"Host": host, "Date": email.utils.formatdate(now, usegmt=True)}
    if body is not None:
        headers |= {"Digest": _digest(body), "Content-Type": ACTIVITY}
    names = ["(request-target)", *(n.lower() for n in headers)]
    text = "\n".join([f"(request-target): {method.lower()} {path}", *(f"{n.lower()}: {v}" for n, v in headers.items())])
    proof = base64.b64encode(load_der_private_key(private, None).sign(text.encode(), PKCS1v15(), SHA256())).decode()
    return {**headers, "Signature": f'keyId="{key_id}",algorithm="rsa-sha256",headers="{" ".join(names)}",signature="{proof}"'}


def _fits(pem, proof, text):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
    from cryptography.hazmat.primitives.hashes import SHA256
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    try:
        key = load_pem_public_key(pem.encode())
        if isinstance(key, RSAPublicKey) and 2048 <= key.key_size <= 8192:
            key.verify(proof, text, PKCS1v15(), SHA256())
        elif isinstance(key, Ed25519PublicKey):
            key.verify(proof, text)
        else:
            return False
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


class Signature:
    """What a request says about its signature – read, not yet believed. NotTaken: it does not cover what it has to."""

    def __init__(self, method, path, host, header, body, now):
        """[header]: name in small letters → value or None. [path]: with the query."""
        self.method, self.path, self.host, self.given, self.now = method, path, host, header, now
        if header("host") != host:
            raise NotTaken(401)
        self._modern(body) if self.header("signature-input") else self._usual(body)
        if not self.key_id or len(self.key_id) > ID_MAX:
            raise NotTaken(401)

    def header(self, name):
        value = self.given(name)
        if value is not None and len(value) > MAX_HEADER:
            raise NotTaken(401)
        return value

    def _time(self, at):
        if at is None or abs(self.now - at) > SIGNED_S:
            raise NotTaken(401)

    @staticmethod
    def _proof(text):
        try:
            return base64.b64decode(text, validate=True)
        except (ValueError, TypeError):
            raise NotTaken(401) from None

    def _usual(self, body):
        given = {n: a or b for n, a, b in re.findall(r'(?:^|,)\s*([a-zA-Z]+)=(?:"([^"]*)"|(\d+))', self.header("signature") or "")}
        numbers = {n: given[n] for n in ("created", "expires") if re.fullmatch(r"[0-9]{1,12}", given.get(n, ""))}
        names = given.get("headers", "").lower().split()
        needed = {"(request-target)", "host", "digest"}
        if not needed <= set(names) or len(set(names)) != len(names) or len(names) > 20:
            raise NotTaken(401)
        sums = [part.strip().partition("=")[2] for part in (self.header("digest") or "").split(",") if part.strip().lower().startswith("sha-256=")]
        if sums != [_digest(body).partition("=")[2]]:
            raise NotTaken(401)
        if "(created)" in names:
            self._time(int(numbers["created"]) if "created" in numbers else None)
        elif "date" in names:
            try:
                self._time(email.utils.parsedate_to_datetime(self.header("date") or "").timestamp())
            except (ValueError, TypeError, OverflowError):
                raise NotTaken(401) from None
        else:
            raise NotTaken(401)
        if "expires" in numbers and int(numbers["expires"]) < self.now:
            raise NotTaken(401)
        special = {"(request-target)": f"{self.method.lower()} {self.path}", "(created)": numbers.get("created"), "(expires)": numbers.get("expires")}
        rows = []
        for name in names:
            value = special[name] if name in special else self.header(name)
            if value is None:
                raise NotTaken(401)
            rows.append(f"{name}: {value}")
        self.key_id, self.proof, self.text = given.get("keyId", ""), self._proof(given.get("signature")), "\n".join(rows).encode()

    def _modern(self, body):
        """RFC 9421, only the first signature."""
        found = re.match(r'\s*([a-z*][a-z0-9_.*-]*)=(\(((?:"[a-z0-9@-]+" ?)*)\)((?:;[a-z]+=(?:"[^"\\]*"|\d+))*))\s*(?:,|$)', self.header("signature-input"))
        if not found:
            raise NotTaken(401)
        label, params, names = found[1], found[2], re.findall(r'"([^"]+)"', found[3])
        given = {n: a or b for n, a, b in re.findall(r';([a-z]+)=(?:"([^"]*)"|(\d+))', found[4])}
        there = set(names)
        if len(there) != len(names) or not {"@method", "content-digest"} <= there or not ("@target-uri" in there or {"@authority"} <= there and there & {"@path", "@request-target"}):
            raise NotTaken(401)
        sums = re.findall(r"(?:^|,)\s*sha-256=:([A-Za-z0-9+/=]+):", self.header("content-digest") or "")
        if sums != [_digest(body).partition("=")[2]] or not str(given.get("created", "")).isdigit():
            raise NotTaken(401)
        self._time(int(given["created"]))
        if str(given.get("expires", "")).isdigit() and int(given["expires"]) < self.now:
            raise NotTaken(401)
        special = {"@method": self.method, "@target-uri": f"https://{self.host}{self.path}", "@authority": self.host, "@scheme": "https",
                   "@path": self.path.partition("?")[0], "@request-target": self.path, "@query": "?" + self.path.partition("?")[2]}
        rows = []
        for name in names:
            value = special.get(name) if name.startswith("@") else self.header(name)
            if value is None:
                raise NotTaken(401)
            rows.append(f'"{name}": {value}')
        proof = re.search(rf"(?:^|,)\s*{re.escape(label)}=:([A-Za-z0-9+/=]+):", self.header("signature") or "")
        self.key_id, self.proof = given.get("keyid", ""), self._proof(proof[1] if proof else None)
        self.text = "\n".join([*rows, f'"@signature-params": {params}']).encode()

    def by(self, pem):
        return _fits(pem, self.proof, self.text)


# ------------------------------------------------------------------------------------------------------ the bridge

class TestConnection(http.client.HTTPSConnection):
    """Test servers only: always this computer, whatever the name says."""
    until, port_here = None, 443

    def connect(self):
        plain_socket = socket.create_connection(("127.0.0.1", self.port_here), CONNECT_S)
        self.sock = self._context.wrap_socket(plain_socket, server_hostname=self.host)


def host_of(url, most=ID_MAX):
    """The host of „https://host/…“, or None: another port, a name with a password, anything odd."""
    if not isinstance(url, str) or len(url) > most or re.search(r"[\x00-\x20\x7f\\\ud800-\udfff]", url):
        return None
    match = re.match(r"https://([a-z0-9.-]+)(?::443)?(?=[/?#]|$)", url)
    return match[1] if match and is_address(match[1]) else None


def path_of(url):
    parts = urllib.parse.urlsplit(url)
    return (parts.path or "/") + (f"?{parts.query}" if parts.query else "")


def _json(data):
    try:
        found = json.loads(data)
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def _one(value):
    return value.get("id") if isinstance(value, dict) else value


def _all(value):
    found = [] if value is None else [_one(v) for v in value] if isinstance(value, list) else [_one(value)]
    if not all(v is None or isinstance(v, str) for v in found):
        raise NotTaken(400)
    return found


def _text(thing, name):
    """A text, or the first language of its „…Map“ – some give only that."""
    if isinstance(thing.get(name), str):
        return thing[name]
    said = thing.get(name + "Map")
    return next((t for t in said.values() if isinstance(t, str)), "") if isinstance(said, dict) else ""


def network_of(remote):
    """Whom to count (ddb9b934): with IPv6 everybody has 2⁶⁴ addresses. An IPv4 address written as IPv6 is that one, not a network they all share.
    What is no address counts as one and the same."""
    try:
        ip = ipaddress.ip_address(str(remote).strip().partition("%")[0])
    except ValueError:
        return "?"
    if ip.version == 6 and (int(ip) >> 32 in (0xFFFF, 0x64FF9B << 64)):          # ::ffff:… and 64:ff9b::…, where a network translates
        ip = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    return str(ipaddress.ip_network((int(ip) >> 64 << 64, 64))) if ip.version == 6 else str(ip)


class Sending:
    """One request on its way. [text] only ever here, in memory."""

    def __init__(self, person, inbox, body, until, now, mid=None, leaving=False):
        self.person, self.inbox, self.body, self.until, self.mid, self.leaving = person, inbox, body, until, mid, leaving
        self.next, self.tries, self.busy, self.refused = now, 0, False, False


def forget_profile(store, username):
    """The account goes while the bridge is off: nobody can be told any more, but nothing of it stays."""
    if store.db.execute("SELECT 1 FROM sqlite_master WHERE name = 'fedi_personen'").fetchone():
        with store.change():
            for (mark,) in store.db.execute("SELECT kennung FROM fedi_personen WHERE username = ?", (username,)).fetchall():
                for table in ("fedi_gesehen", "fedi_eigene", "fedi_kontakte"):
                    store.db.execute(f"DELETE FROM {table} WHERE kennung = ?", (mark,))
                store.db.execute("UPDATE fedi_personen SET an = 0, name = '', schluessel = NULL, username = NULL, geaendert = ? WHERE kennung = ?", (store.clock(), mark))
            for table in ("fedi_geraete", "fedi_gesperrt"):
                store.db.execute(f"DELETE FROM {table} WHERE username = ?", (username,))


class Bridge(Caller):
    def __init__(self, store, doorbell, home, base, mode, allowed=(), blocked=(), testnet=None, targets=None, clock=time.time):
        from .app import Limiter
        super().__init__()
        self.store, self.doorbell, self.home, self.base, self.clock = store, doorbell, home, base, clock
        self.host, self.mode, self.allowed, self.blocked, self.testnet, self.targets = host_of(base), mode, set(allowed), set(blocked), testnet, dict(targets or {})
        if testnet:
            self.context = ssl.create_default_context(cafile=testnet)
        self._tables()
        self.server_secret = self._server_key()
        self.contact_key = _hkdf(b"LiChat-Fediverse", self.server_secret, b"kontakte", 64)          # 32 for the checksum, 32 to seal
        self.last_ms = 0
        self.known, self.lock = OrderedDict(), threading.RLock()           # people elsewhere: id → record
        self.tried = {}                                                   # key id → when it was fetched again
        self.asking = Places(24, 4)
        self.sends, self.new_people, self.searches = Limiter(60, 600, clock), Limiter(30, 86400, clock), Limiter(60, 3600, clock)
        self.incoming, self.incoming_each, self.strangers, self.any_stranger = Limiter(1200, 600, clock), Limiter(300, 600, clock), Limiter(60, 3600, clock), Limiter(5000, 3600, clock)
        self.knocks = Limiter(1200, 600, clock)                           # the only one that counts before the signature: by address, so nobody uses up another's
        self.wrote = OrderedDict()                                        # (person, id elsewhere): not a new one
        self.waiting, self.wake, self.more = [], threading.Condition(self.lock), False
        self.workers = ThreadPoolExecutor(8, thread_name_prefix="fediverse")
        self.keeper = None
        self._after_restart()

    @classmethod
    def from_settings(cls, store, doorbell, home, settings, clock=time.time):
        """None: off."""
        mode = settings.get("LICHAT_FEDIVERSE", "").strip().lower()
        testnet = settings.get("LICHAT_FEDIVERSE_TESTNETZ", "").strip()
        if mode in ("", "aus"):
            return None
        if mode not in ("alle", "liste"):
            raise SystemExit("LICHAT_FEDIVERSE: „alle“, „liste“ oder „aus“")
        if not home:
            raise SystemExit("LICHAT_FEDIVERSE braucht eine LICHAT_ADRESSE: Sie steht hinter den Namen, die andere sehen.")
        try:
            import cryptography  # noqa: F401
        except ImportError:
            raise SystemExit("LICHAT_FEDIVERSE braucht das Python-Paket „cryptography“ (im mitgelieferten Dockerfile enthalten).") from None
        base = place_of((settings.get("LICHAT_OEFFENTLICH") or f"https://{home}").strip())
        if base is None:
            raise SystemExit("LICHAT_OEFFENTLICH: Erwartet wird https://name, ohne Port und Pfad.")
        test = home.endswith(".test") and base.endswith(".test")
        if testnet and not test:         # .test never exists on the internet: this cannot be on by mistake
            raise SystemExit("LICHAT_FEDIVERSE_TESTNETZ geht nur, wenn die Adresse dieses Servers auf .test endet.")
        targets = {}
        for entry in settings.get("LICHAT_FEDIVERSE_TESTZIELE", "").replace(",", " ").split():
            match = re.fullmatch(r"([a-z0-9.-]+\.test)=127\.0\.0\.1:(\d{1,5})", entry)
            if not testnet or not match:
                raise SystemExit("LICHAT_FEDIVERSE_TESTZIELE: nur mit LICHAT_FEDIVERSE_TESTNETZ, Form name.test=127.0.0.1:8443")
            targets[match[1]] = int(match[2])

        def names(setting):
            found = {n.strip().lower().rstrip(".") for n in settings.get(setting, "").replace(",", " ").split()}
            for name in found:
                if not is_address(name):
                    raise SystemExit(f"{setting}: „{name}“ ist keine Adresse. Erwartet wird ein Name wie example.org.")
            return found
        if testnet:
            print("Achtung: LICHAT_FEDIVERSE_TESTNETZ ist gesetzt. Die Brücke spricht nur mit .test auf diesem Rechner.", file=sys.stderr, flush=True)
        return cls(store, doorbell, home, base, mode, names("LICHAT_FEDIVERSE_SERVER"), names("LICHAT_FEDIVERSE_GESPERRT"), testnet, targets, clock)

    # ------------------------------------------------------------------------------------------------------ kept

    def _tables(self):
        self.store.db.executescript("""
            -- an 2: switched off. Mark and key stay, or whoever knows them could never be written to again: a „Delete“ ties the name over
            -- there to the old mark for good (Michelle, GoToSocial 0.22.6). an 0: deleted for good; the key stays until the others were
            -- told (a day at most), the name at once, the mark to answer „gone“.
            CREATE TABLE IF NOT EXISTS fedi_personen (
                kennung TEXT PRIMARY KEY, username TEXT REFERENCES accounts(username) ON DELETE SET NULL, name TEXT NOT NULL,
                schluessel BLOB, an INTEGER NOT NULL, geaendert REAL NOT NULL);
            DROP INDEX IF EXISTS fedi_personen_an;
            UPDATE fedi_personen SET name = '' WHERE an = 0 AND name <> '';
            CREATE UNIQUE INDEX IF NOT EXISTS fedi_personen_da ON fedi_personen(username) WHERE an > 0;
            CREATE TABLE IF NOT EXISTS fedi_geraete (
                device TEXT PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE, username TEXT NOT NULL, schluessel BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS fedi_gesperrt (
                username TEXT NOT NULL REFERENCES accounts(username) ON DELETE CASCADE, adresse TEXT NOT NULL, wer TEXT, PRIMARY KEY (username, adresse)) WITHOUT ROWID;
            -- Where to say goodbye: the inbox of a whole server wherever there is one. Sealed, see _contact.
            CREATE TABLE IF NOT EXISTS fedi_kontakte (
                kennung TEXT NOT NULL, summe BLOB NOT NULL, eingang BLOB NOT NULL, PRIMARY KEY (kennung, summe)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS fedi_gesehen (
                kennung TEXT NOT NULL, summe BLOB NOT NULL, weg INTEGER NOT NULL, erstellt REAL NOT NULL, PRIMARY KEY (kennung, summe)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS fedi_eigene (
                kennung TEXT NOT NULL, mid TEXT NOT NULL, wartet INTEGER NOT NULL, erstellt REAL NOT NULL, PRIMARY KEY (kennung, mid)) WITHOUT ROWID;
        """)

    def _server_key(self):
        path = self.store.dir / "fediverseschluessel"
        if not path.exists():
            key = new_key()
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
                out.write(key)
        return path.read_bytes()

    def _rows(self, sql, *values):
        cursor = self.store.db.execute(sql, values)
        names = [c[0] for c in cursor.description or ()]
        return [dict(zip(names, row)) for row in cursor]

    def _write(self, sql, *values):
        with self.store.lock:
            return self.store.db.execute(sql, values).rowcount

    def person(self, username=None, mark=None):
        """Whoever has it on."""
        found = self._rows("SELECT * FROM fedi_personen WHERE username = ? AND an = 1", username) if mark is None else self._rows("SELECT * FROM fedi_personen WHERE kennung = ?", mark)
        return found[0] if found else None

    def _me(self, username):
        person = self.person(username)
        if person is None:
            raise Trouble("nicht_an")
        return person

    def blocks(self, username):
        return [r["adresse"] for r in self._rows("SELECT adresse FROM fedi_gesperrt WHERE username = ? ORDER BY adresse", username)]

    def _blocks(self, username, address, who):
        """[who]: their id – another name for the same person does not help."""
        return bool(self._rows("SELECT 1 FROM fedi_gesperrt WHERE username = ? AND wer = ?", username, who)) or any(address == b or address.endswith("@" + b) or address.endswith("." + b) and "@" not in b for b in self.blocks(username))

    def tidy(self):
        now = self.clock()
        self._write("DELETE FROM fedi_gesehen WHERE erstellt < ?", now - KEEP_S)
        self._write("DELETE FROM fedi_eigene WHERE erstellt < ?", now - KEEP_S)
        self._write("UPDATE fedi_personen SET schluessel = NULL, username = NULL WHERE an = 0 AND geaendert < ?", now - LEAVE_S)
        self._write("DELETE FROM fedi_kontakte WHERE kennung IN (SELECT kennung FROM fedi_personen WHERE an = 0 AND schluessel IS NULL)")
        self._write("DELETE FROM fedi_personen WHERE an = 0 AND geaendert < ?", now - GONE_S)
        for row in self._rows("SELECT username FROM fedi_personen p WHERE an = 1 AND NOT EXISTS (SELECT 1 FROM fedi_geraete g WHERE g.username = p.username)"):
            self.switch_off(row["username"])
        for row in self._rows("SELECT username FROM fedi_personen p WHERE an = 2 AND geaendert < ? AND NOT EXISTS (SELECT 1 FROM devices d WHERE d.username = p.username)", now - LONELY_S):
            self.leave(row["username"])

    def device_gone(self, username):
        """One of theirs signed out: with nobody left to read it, it goes off – a lost phone must not cost the name."""""
        if self.person(username) and not self._rows("SELECT 1 FROM fedi_geraete WHERE username = ?", username):
            self.switch_off(username)

    # --------------------------------------------------------------------------------------------- what the app asks

    def state(self, me):
        person = self.person(me[1])
        if person is None:
            kept = self._rows("SELECT name FROM fedi_personen WHERE username = ? AND an = 2", me[1])
            return {"an": False, "pause": True, "adresse": f"{me[1]}@{self.home}", "name": kept[0]["name"], "gesperrt": self.blocks(me[1])} if kept else {"an": False}
        return {"an": True, "adresse": f"{me[1]}@{self.home}", "name": person["name"], "gesperrt": self.blocks(me[1]),
                "geraet": bool(self._rows("SELECT 1 FROM fedi_geraete WHERE device = ?", me[0]))}

    @staticmethod
    def _key(body):
        try:
            key = base64.b64decode(body.get("schluessel"), validate=True)
        except (ValueError, TypeError):
            raise Trouble("ungueltig") from None
        if len(key) != 32:
            raise Trouble("ungueltig")
        try:
            _packet(key, "", b"")            # a point that gives everybody the same secret
        except ValueError:
            raise Trouble("ungueltig") from None
        return key

    def _join(self, me, key):
        self._write("INSERT INTO fedi_geraete VALUES (?, ?, ?) ON CONFLICT (device) DO UPDATE SET schluessel = excluded.schluessel", me[0], me[1], key)

    def switch_on(self, me, body):
        name, key = body.get("name"), self._key(body)
        if not isinstance(name, str) or not name or shown_name(name) != name or not USER.fullmatch(me[1]):
            raise Trouble("ungueltig")
        again = "UPDATE fedi_personen SET name = ?, an = 1, geaendert = ? WHERE username = ? AND an > 0"        # the same mark as before a pause
        if not self._write(again, name, self.clock(), me[1]):
            try:
                self._write("INSERT INTO fedi_personen VALUES (?, ?, ?, ?, 1, ?)", secrets.token_hex(16), me[1], name, new_key(), self.clock())
            except sqlite3.IntegrityError:              # another device, at the same moment
                self._write(again, name, self.clock(), me[1])
        self._join(me, key)
        return self.state(me)

    def join(self, me, body):
        key = self._key(body)
        self._me(me[1])
        self._join(me, key)
        return self.state(me)

    def switch_off(self, username):
        """A pause: nobody finds the profile, nothing is taken, and the others are not told. On again it is the same one."""
        person = self.person(username)
        if person is not None and self._write("UPDATE fedi_personen SET an = 2, geaendert = ? WHERE kennung = ? AND an = 1", self.clock(), person["kennung"]):
            self._drop(person)
            self._write("DELETE FROM fedi_geraete WHERE username = ?", username)
        return self.state((None, username))

    def leave(self, username):
        """For good: the others are asked to delete the profile."""
        self.switch_off(username)
        for person in self._rows("SELECT * FROM fedi_personen WHERE username = ? AND an = 2", username):
            if self._write("UPDATE fedi_personen SET an = 0, name = '', geaendert = ? WHERE kennung = ? AND an = 2", self.clock(), person["kennung"]):
                self._write("DELETE FROM fedi_gesehen WHERE kennung = ?", person["kennung"])
                self._write("DELETE FROM fedi_eigene WHERE kennung = ?", person["kennung"])
                self._say_goodbye(person["kennung"], self.clock() + LEAVE_S)
        return self.state((None, username))

    def _drop(self, person):
        """What still waits is not sent any more."""
        with self.lock:
            mine = [s for s in self.waiting if s.person == person["kennung"]]
            self.waiting = [s for s in self.waiting if s.person != person["kennung"]]
        for sending in mine:
            if sending.mid:
                self._report(person, sending.mid, "abgeschaltet")

    def _say_goodbye(self, mark, until):
        actor = self.actor_id(mark)
        inboxes = [inbox for r in self._rows("SELECT eingang FROM fedi_kontakte WHERE kennung = ?", mark) if (inbox := self._open_contact(mark, r["eingang"]))]
        body = json.dumps({"@context": CONTEXT[0], "id": f"{actor}#ende", "type": "Delete", "actor": actor, "object": actor,
                           "to": ["https://www.w3.org/ns/activitystreams#Public"]}).encode()
        with self.lock:
            self.waiting += [Sending(mark, inbox, body, until, self.clock(), leaving=True) for inbox in inboxes]
        if not inboxes:
            self._forget_key(mark)
        self._awake()

    def _forget_key(self, mark):
        self._write("UPDATE fedi_personen SET schluessel = NULL, username = NULL WHERE kennung = ? AND an = 0", mark)

    def block(self, me, body):
        what = str(body.get("adresse", "")).strip().lower().lstrip("@")
        who = body.get("wer") if "@" in what else None
        if not (is_address(what) or self._address(what)) or not isinstance(body.get("an"), bool) or who is not None and host_of(who) is None:
            raise Trouble("ungueltig")
        if body["an"]:
            if len(self.blocks(me[1])) >= 1000:
                raise Trouble("zu_viele", warten=86400)
            self._write("INSERT INTO fedi_gesperrt VALUES (?, ?, ?) ON CONFLICT (username, adresse) DO UPDATE SET wer = COALESCE(excluded.wer, wer)", me[1], what, who)
        else:
            self._write("DELETE FROM fedi_gesperrt WHERE username = ? AND adresse = ?", me[1], what)
        return self.state(me)

    @staticmethod
    def _address(text):
        user, at, host = text.partition("@") if isinstance(text, str) else ("", "", "")
        return (user, host) if at and USER.fullmatch(user) and is_address(host) else None

    def _limit(self, limiter, key):
        if not limiter.hit(key):
            raise Trouble("zu_viele", warten=int(limiter.window))

    def search(self, me, body):
        self._me(me[1])
        parts = self._address(body.get("adresse"))
        if parts is None:
            raise Trouble("ungueltig")
        if parts[1] in (self.home, self.host):
            raise Trouble("eigener_server")
        if not self.talks_to(parts[1]):
            raise Trouble("server_gesperrt")
        self._limit(self.searches, me[1])
        them = self._asked(me[1], lambda: self._find("@".join(parts)))
        return {k: them[k] for k in ("adresse", "wer", "name")}

    def _asked(self, who, job):
        """[job] asks another server; what goes wrong there, as a word for the app."""
        try:
            with self.asking.one(who):
                return job()
        except Busy:
            raise Trouble("zu_viele", warten=5) from None
        except Refused as error:
            raise Trouble("unbekannt" if error.status in (404, 410) else "server_gesperrt" if error.status in (401, 403) else "unverstaendlich" if error.status < 500 else "nicht_erreichbar") from None
        except Unreachable:
            raise Trouble("nicht_erreichbar") from None
        except Stranger:
            raise Trouble("nicht_erreichbar") from None
        except ValueError:
            raise Trouble("unverstaendlich") from None

    def send(self, me, body):
        person = self._me(me[1])
        if not self._rows("SELECT 1 FROM fedi_geraete WHERE device = ?", me[0]):
            raise Trouble("nicht_an")
        parts, mid, text, who, about = self._address(body.get("adresse")), body.get("id"), body.get("text"), body.get("wer"), body.get("antwort_auf")
        before = body.get("antwort_mid")            # an answer to one of my own
        if parts is None or not isinstance(mid, str) or not MID.fullmatch(mid) or not isinstance(text, str) or host_of(who) is None \
                or about is not None and host_of(about) is None \
                or before is not None and not (isinstance(before, str) and MID.fullmatch(before)):
            raise Trouble("ungueltig")
        try:
            text.encode()
        except UnicodeEncodeError:
            raise Trouble("ungueltig") from None
        text = many_lines(text)
        if not text:
            raise Trouble("ungueltig")
        if len(text) > TEXT_OUT:
            raise Trouble("zu_lang")
        if self._rows("SELECT 1 FROM fedi_eigene WHERE kennung = ? AND mid = ?", person["kennung"], mid):
            return {"ok": True}
        address = "@".join(parts)
        if parts[1] in (self.home, self.host):
            raise Trouble("eigener_server")
        if not self.talks_to(parts[1]) or not self.talks_to(host_of(who)):
            raise Trouble("server_gesperrt")
        if self._blocks(me[1], address, who):
            raise Trouble("selbst_gesperrt")
        self._limit(self.sends, me[1])
        known = (person["kennung"], who) in self.wrote
        if not known:
            self._limit(self.new_people, me[1])
        them = self._remembered(who)
        if them is None or them["adresse"] != address:
            them = self._asked(me[1], lambda: self._find(address))
        if them["wer"] != who:
            raise Trouble("neues_konto")
        self._wrote(person["kennung"], who)
        now = self.clock()
        actor, note = self.actor_id(person["kennung"]), f"{self.actor_id(person['kennung'])}/n/{mid}"
        # Others sort by „published“: with milliseconds, and never twice the same.
        with self.lock:
            self.last_ms = ms = max(int(now * 1000), self.last_ms + 1)
        when = datetime.datetime.fromtimestamp(ms // 1000, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{ms % 1000:03}Z"
        # Without „inReplyTo“ every message is a conversation of its own over there.
        reply = about if about and host_of(about) == host_of(who) else f"{actor}/n/{before}" if before and before != mid else None
        activity = {"@context": CONTEXT[0], "id": f"{note}#neu", "type": "Create", "actor": actor, "published": when, "to": [who], "cc": [], "object": {
            "id": note, "type": "Note", "attributedTo": actor, "published": when, "to": [who], "cc": [], "content": as_html(text),
            **({"inReplyTo": reply} if reply else {}), "tag": [{"type": "Mention", "href": who, "name": "@" + address}]}}
        with self.lock:
            if len(self.waiting) >= WAITING or sum(s.person == person["kennung"] and s.mid is not None for s in self.waiting) >= WAITING_EACH:
                raise Trouble("zu_viele", warten=60)
            if not self._write("INSERT OR IGNORE INTO fedi_eigene VALUES (?, ?, 1, ?)", person["kennung"], mid, now):
                return {"ok": True}
            self._contact(person["kennung"], them)
            self.waiting.append(Sending(person["kennung"], them["eingang"], json.dumps(activity, ensure_ascii=False).encode(), now + TRY_S, now, mid))
        self._awake()
        return {"ok": True}

    def _wrote(self, mark, who):
        with self.lock:
            self.wrote[mark, who] = True
            while len(self.wrote) > 4 * REMEMBER:
                self.wrote.popitem(last=False)

    def _contact(self, mark, them):
        """Remembered to say goodbye. The checksum has a key, too: without the file nobody can try out names."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        inbox = (them["fuer_alle"] or them["eingang"]).encode()
        summe = hmac.digest(self.contact_key[:32], mark.encode() + b"\n" + inbox, "sha256")
        if self._rows("SELECT 1 FROM fedi_kontakte WHERE kennung = ? AND summe = ?", mark, summe):
            return
        nonce = os.urandom(12)
        padded = inbox + bytes(-len(inbox) % 256)         # its length says nothing
        self._write("INSERT OR IGNORE INTO fedi_kontakte VALUES (?, ?, ?)", mark, summe, nonce + AESGCM(self.contact_key[32:]).encrypt(nonce, padded, mark.encode()))

    def _open_contact(self, mark, sealed):
        """None: the key is another one, after a restore without the file."""
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        try:
            return AESGCM(self.contact_key[32:]).decrypt(sealed[:12], sealed[12:], mark.encode()).rstrip(b"\0").decode()
        except InvalidTag:
            return None

    # ------------------------------------------------------------------------------------------------- on their way

    def _awake(self):
        with self.wake:
            if self.keeper is None:
                self.keeper = threading.Thread(target=self._keep_going, name="fediverse", daemon=True)
                self.keeper.start()
            self.more = True
            self.wake.notify_all()

    def _keep_going(self):
        while True:
            self.more = False
            try:
                self.pump()
            except Exception as error:              # told without a word about whom
                print(f"Fediverse: {type(error).__name__}", file=sys.stderr, flush=True)
            with self.wake:
                if not self.more:
                    self.wake.wait(1 if self.waiting else 60)

    def pump(self):
        """From one person to another only one at a time, the next once it is through or given up: over there they stand as they were written."""
        now, begin, ahead = self.clock(), [], set()
        with self.lock:
            busy = {}
            for s in self.waiting:
                if s.busy:
                    busy[host_of(s.inbox)] = busy.get(host_of(s.inbox), 0) + 1
            for s in self.waiting:
                host, way = host_of(s.inbox), (s.person, s.inbox, s.leaving)
                if way in ahead:
                    continue
                ahead.add(way)
                if not s.busy and s.next <= now and busy.get(host, 0) < 4:
                    s.busy, busy[host] = True, busy.get(host, 0) + 1
                    begin.append(s)
        for s in begin:
            self.workers.submit(self._go, s)

    def _go(self, sending):
        outcome = None              # None: again later; "": there; else why not
        try:
            outcome = self._try(sending)
        except (Unreachable, Stranger, ValueError):
            pass
        except Exception as error:
            print(f"Fediverse: {type(error).__name__}", file=sys.stderr, flush=True)
        finally:
            self._after(sending, outcome)

    def _try(self, sending):
        host = host_of(sending.inbox)
        person = self.person(mark=sending.person)
        if person is None or person["schluessel"] is None:
            return "abgeschaltet"
        if not self.talks_to(host):
            return "server_gesperrt"
        path = path_of(sending.inbox)
        headers = signed(person["schluessel"], self.actor_id(sending.person) + "#schluessel", "POST", host, path, self.clock(), sending.body)
        status, _ = self._request(f"https://{host}", "POST", path, sending.body, headers, MAX_ACTOR)
        if 200 <= status < 300:
            return ""
        sending.refused = status < 500
        # 401: perhaps it could not fetch our key just now.
        return "abgelehnt" if 400 <= status < 500 and status not in (401, 408, 429) else None

    def _after(self, sending, outcome):
        now = self.clock()
        with self.lock:
            sending.busy, sending.tries = False, sending.tries + 1
            if outcome is None and now < sending.until:
                sending.next = min(now + min(15 * 4 ** (sending.tries - 1), 600), sending.until)
                return
            if sending not in self.waiting:            # switched off meanwhile: said already
                return
            self.waiting.remove(sending)
            self._awake()
            last = sending.leaving and not any(s.leaving and s.person == sending.person for s in self.waiting)
        if last:
            self._forget_key(sending.person)
        if sending.mid:
            if outcome is None:
                outcome = "abgelehnt" if sending.refused else "nicht_erreichbar"
            person = self.person(mark=sending.person)
            if person and person["an"] == ON:
                self._report(person, sending.mid, outcome)

    def _report(self, person, mid, reason):
        self._write("UPDATE fedi_eigene SET wartet = 0 WHERE kennung = ? AND mid = ?", person["kennung"], mid)
        self._to_devices(person["username"], {"t": "zustellung", "id": mid, **({"stand": "gescheitert", "grund": reason} if reason else {"stand": "zugestellt"})})

    def _after_restart(self):
        for row in self._rows("SELECT p.*, e.mid FROM fedi_eigene e JOIN fedi_personen p USING (kennung) WHERE e.wartet = 1 AND p.an = 1"):
            self._report(row, row["mid"], "neustart")
        for row in self._rows("SELECT kennung, geaendert FROM fedi_personen WHERE an = 0 AND schluessel IS NOT NULL"):
            self._say_goodbye(row["kennung"], row["geaendert"] + LEAVE_S)

    def _to_devices(self, username, content):
        """Into the mailbox of every device that signed on, sealed for each. → True if one of them has it"""
        there = False
        for row in self._rows("SELECT device, schluessel FROM fedi_geraete WHERE username = ?", username):
            known, _, _ = self.store.deliver([row["device"]], seal(row["schluessel"], row["device"], content), "fediverse")
            self.doorbell.ring(known)
            there = there or bool(known)
        return there

    # ----------------------------------------------------------------------------------------------- people elsewhere

    def talks_to(self, host):
        if not is_address(host) or host in (self.home, self.host) or host.endswith(".test") != bool(self.testnet):
            return False

        def on(names):
            return any(host == n or host.endswith("." + n) for n in names)
        return not on(self.blocked) and (self.mode == "alle" or on(self.allowed))

    def _connection(self, base, until):
        host = urllib.parse.urlsplit(base).hostname
        if not self.talks_to(host):
            raise Stranger("nicht erlaubt")
        if self.testnet:
            connection = TestConnection(host, timeout=CONNECT_S, context=self.context)
            connection.port_here = self.targets.get(host, 443)
            return connection
        connection = CheckedConnection(host, timeout=CONNECT_S, context=self.context)
        connection.until = until
        return connection

    def _get(self, url, until):
        """Something of another server, signed by this one – never by a person: it only learns that somebody here asks."""
        host = host_of(url)
        if host is None:
            raise ValueError("Adresse")
        path = path_of(url)
        headers = {**signed(self.server_secret, self.base + "/fedi/server#schluessel", "GET", host, path, self.clock()), "Accept": ACCEPT}
        status, data = self._request(f"https://{host}", "GET", path, None, headers, MAX_ACTOR, until)
        if status != 200:
            raise Refused(status)
        found = _json(data)
        if found is None:
            raise ValueError("kein JSON")
        return found

    def _webfinger(self, address, until):
        """„max@b.example“ → (its true form, the person's id). One step to another host is usual here: b.example lets social.b.example answer."""
        host = address.partition("@")[2]
        path = "/.well-known/webfinger?resource=" + urllib.parse.quote(f"acct:{address}", safe=":@")
        status, data, place = self._request(f"https://{host}", "GET", path, None, {"Accept": "application/jrd+json"}, MAX_ACTOR, until, follow=True)
        if status in (301, 302, 303, 307, 308):
            other = host_of(place, URL_MAX)
            if other is None or not path_of(place).startswith("/.well-known/webfinger?"):
                raise ValueError("Umleitung")
            status, data = self._request(f"https://{other}", "GET", path_of(place), None, {"Accept": "application/jrd+json"}, MAX_ACTOR, until)
        if status != 200:
            raise Refused(status)
        found = _json(data) or {}
        subject = found.get("subject")
        true = subject[5:].lower() if isinstance(subject, str) and subject.startswith("acct:") else address
        links = found.get("links") if isinstance(found.get("links"), list) else []
        ids = [entry.get("href") for entry in links if isinstance(entry, dict) and entry.get("rel") == "self"
               and str(entry.get("type", "")).replace(" ", "").lower().startswith(("application/activity+json", "application/ld+json"))]
        if self._address(true) is None or not ids or host_of(ids[0]) is None:
            raise ValueError("webfinger")
        return true, ids[0]

    def _read(self, who, until):
        """The person with this id, as their server shows them. Everything has to lie on that same server."""
        found = self._get(who, until)
        host, key = host_of(who), found.get("publicKey")
        key = next((k for k in key if isinstance(k, dict)), None) if isinstance(key, list) else key
        inbox, points = found.get("inbox"), found.get("endpoints")
        shared = points.get("sharedInbox") if isinstance(points, dict) else None
        name = found.get("preferredUsername")
        if found.get("id") != who or found.get("type") not in PEOPLE or host_of(inbox) != host or not isinstance(key, dict) or key.get("owner") != who \
                or host_of(key.get("id")) != host or not isinstance(key.get("publicKeyPem"), str) or len(key["publicKeyPem"]) > 4096 \
                or not isinstance(name, str) or not USER.fullmatch(name.lower()):
            raise ValueError("Person")
        return {"wer": who, "name": shown_name(_text(found, "name")), "kurz": name.lower(), "eingang": inbox,
                "fuer_alle": shared if host_of(shared) == host else None, "schluessel_id": key["id"], "schluessel": key["publicKeyPem"], "geholt": self.clock()}

    def _keep(self, them):
        with self.lock:
            self.known[them["wer"]] = them
            self.known.move_to_end(them["wer"])
            while len(self.known) > REMEMBER:
                self.known.popitem(last=False)
        return them

    def _remembered(self, who):
        them = self.known.get(who)
        return them if them and self.clock() - them["geholt"] < KNOWN_S else None

    def _find(self, address):
        """By address. Its true form has to lead to the same person again."""
        until = time.monotonic() + TOTAL_S
        true, who = self._webfinger(address, until)
        if true != address:
            if not self.talks_to(true.partition("@")[2]) or self._webfinger(true, until) != (true, who):
                raise ValueError("webfinger")
        return self._keep({**self._read(who, until), "adresse": true})

    def _by_id(self, who):
        """By id, as an incoming message names them: which address leads there?"""
        until = time.monotonic() + TOTAL_S
        them = self._read(who, until)
        guess = f"{them['kurz']}@{host_of(who)}"
        true, there = self._webfinger(guess, until)
        if there != who or true != guess and self._webfinger(true, until) != (true, who) or not self.talks_to(true.partition("@")[2]):
            raise ValueError("webfinger")
        return self._keep({**them, "adresse": true})

    # ------------------------------------------------------------------------------------------- what the outside sees

    def actor_id(self, mark):
        return f"{self.base}/fedi/p/{mark}"

    def webfinger(self, resource):
        match = re.fullmatch(r"acct:@?([^@]+)@([^@]+)", resource or "")
        if match and match[1].lower() == self.host and match[2].lower() in (self.home, self.host) or resource == self.base + "/fedi/server":
            # The sender without a person: other servers look it up like anybody else before they answer it.
            return self._found(f"{self.host}@{self.home}", self.base + "/fedi/server")
        person = self.person(match[1].lower()) if match and match[2].lower() in (self.home, self.host) else None
        if person is None and MARK.fullmatch((resource or "").rpartition("/fedi/p/")[2]):
            person = self.person(mark=resource.rpartition("/")[2]) if resource == self.actor_id(resource.rpartition("/")[2]) else None
        if person is None or person["an"] != ON:
            raise NotTaken(404)
        return self._found(f"{person['username']}@{self.home}", self.actor_id(person["kennung"]))

    @staticmethod
    def _found(address, who):
        return Document({"subject": f"acct:{address}", "links": [{"rel": "self", "type": ACTIVITY, "href": who}]}, "application/jrd+json")

    def page(self, mark=None):
        """The same address in a browser: Mastodon leads there with „Originalprofil öffnen“. It says what the profile says, and what to do."""
        person = self._shown(mark) if mark else None
        name = html.escape(person["name"] if person else "LiChat-Server")
        about = (f"<p class=a>@{html.escape(person['username'])}@{html.escape(self.home)}</p><p>Diese Person ist über LiChat im Fediverse erreichbar. Beiträge gibt es hier nicht.</p>"
                 "<p>Zum Schreiben such in deiner Fediverse-App, zum Beispiel Mastodon, nach dieser Adresse und schick eine private Nachricht nur an sie.</p>"
                 "<p>Solche Nachrichten sind nicht Ende-zu-Ende verschlüsselt.</p>") if person else "<p>Mit diesem Konto fragt ein LiChat-Server andere Server im Fediverse. Dahinter steht keine Person.</p>"
        return ("<!DOCTYPE html><html lang=de><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><meta name=robots content=noindex>"
                f"<title>{name}</title><style>:root{{color-scheme:light dark}}body{{font:17px/1.45 system-ui,sans-serif;max-width:32em;margin:12vh auto;padding:0 24px;overflow-wrap:anywhere}}"
                f"h1{{font-size:28px;margin:0}}.a{{margin-top:4px;opacity:.7;user-select:all}}</style><h1>{name}</h1>{about}</html>")

    def _shown(self, mark):
        person = self.person(mark=mark)
        if person is None or person["an"] == PAUSED:          # never 410: that means for good
            raise NotTaken(404)
        if person["an"] == LEFT:
            raise NotTaken(410)
        return person

    def profile(self, mark):
        person, actor = self._shown(mark), self.actor_id(mark)
        return Document({"@context": [*CONTEXT, {"manuallyApprovesFollowers": "as:manuallyApprovesFollowers", "toot": "http://joinmastodon.org/ns#",
                                                 "discoverable": "toot:discoverable", "indexable": "toot:indexable"}],
                         "id": actor, "type": "Person", "preferredUsername": person["username"], "name": person["name"], "inbox": f"{actor}/eingang", "outbox": f"{actor}/ausgang",
                         "manuallyApprovesFollowers": True, "discoverable": False, "indexable": False,
                         "publicKey": {"id": f"{actor}#schluessel", "owner": actor, "publicKeyPem": public_pem(person["schluessel"])}})

    def nothing(self, mark):
        """The outbox: there has to be one, there is never anything in it."""
        self._shown(mark)
        return Document({"@context": CONTEXT[0], "id": f"{self.actor_id(mark)}/ausgang", "type": "OrderedCollection", "totalItems": 0, "orderedItems": []})

    def server_actor(self):
        actor = self.base + "/fedi/server"
        return Document({"@context": CONTEXT, "id": actor, "type": "Application", "preferredUsername": self.host, "name": "LiChat-Server", "inbox": f"{actor}/eingang",
                         "outbox": f"{actor}/ausgang", "manuallyApprovesFollowers": True,
                         "publicKey": {"id": f"{actor}#schluessel", "owner": actor, "publicKeyPem": public_pem(self.server_secret)}})

    # ------------------------------------------------------------------------------------------------------ coming in

    def take(self, mark, path, header, body, remote):
        """A message for the person [mark]. Whatever it is, the sender hears no more than that it came."""
        remote = network_of(remote)
        if not self.knocks.hit(remote):
            raise NotTaken(429)
        person = self._shown(mark)
        said = Signature("POST", path, self.host, header, body, self.clock())
        data = _json(body)
        if data is None:
            raise NotTaken(400)
        kind, who, thing = data.get("type"), _one(data.get("actor")), data.get("object")
        host = host_of(who)
        if host is None or host_of(said.key_id) != host or not isinstance(kind, str):
            raise NotTaken(401)
        if not self.talks_to(host):
            raise NotTaken(403)
        leaves = kind == "Delete" and _one(thing) == who
        if leaves and who not in self.known:          # whoever leaves tells everybody, and their key is gone already
            return Document(None, status=202)
        them = self._signed_by(said, who, remote)
        if not self.incoming.hit(host) or not self.incoming_each.hit(f"{mark} {host}"):       # only now it is sure who that is
            raise NotTaken(429)
        if self._blocks(person["username"], them["adresse"], who) or self._blocks(person["username"], host, who):
            return Document(None, status=202)
        if leaves:
            with self.lock:
                self.known.pop(who, None)
            self._deliver(person, them, {"t": "konto_weg"})
        elif kind == "Follow" and _one(thing) == self.actor_id(mark):
            self._decline(person, them, data)
        elif kind in ("Create", "Update") and isinstance(thing, dict) and thing.get("type") in ("Note", "Question"):
            if kind == "Update" and thing["type"] == "Question" and not thing.get("updated"):
                return Document(None, status=202)           # only somebody's vote: the words are the same
            self._note(person, them, data, thing, kind == "Update")
        elif kind == "Delete" and host_of(_one(thing)) == host:
            self._deleted(person, them, _one(thing))
        return Document(None, status=202)

    def _signed_by(self, said, who, remote):
        them = self._remembered(who)
        if them and them["schluessel_id"] == said.key_id and said.by(them["schluessel"]):
            return them
        now = self.clock()
        with self.lock:
            if now - self.tried.get(said.key_id, -KEY_AGAIN_S) < KEY_AGAIN_S:
                raise NotTaken(401)
            for old in [k for k, at in self.tried.items() if now - at >= KEY_AGAIN_S]:
                del self.tried[old]
            if not self.strangers.hit(remote) or not self.any_stranger.hit("") or len(self.tried) > 4 * REMEMBER:
                raise NotTaken(429)
            self.tried[said.key_id] = now
        try:
            with self.asking.one("eingang", host_of(who)):
                them = self._by_id(who)
        except Refused as error:
            raise NotTaken(401 if error.status < 500 else 503) from None
        except Unreachable:
            with self.lock:
                self.tried.pop(said.key_id, None)
            raise NotTaken(503) from None
        except (Stranger, ValueError):
            raise NotTaken(401) from None
        if them["schluessel_id"] != said.key_id or not said.by(them["schluessel"]):
            raise NotTaken(401)
        with self.lock:
            self.tried.pop(said.key_id, None)            # it fits: remembered with the person
        return them

    def _decline(self, person, them, follow):
        actor = self.actor_id(person["kennung"])
        body = {"@context": CONTEXT[0], "id": f"{actor}#nein-{secrets.token_hex(8)}", "type": "Reject", "actor": actor, "to": [them["wer"]],
                "object": {"id": follow["id"], "type": "Follow", "actor": them["wer"], "object": actor} if host_of(follow.get("id")) == host_of(them["wer"]) else them["wer"]}
        now = self.clock()
        with self.lock:
            if len(self.waiting) < WAITING:
                self._contact(person["kennung"], them)
                self.waiting.append(Sending(person["kennung"], them["eingang"], json.dumps(body).encode(), now + TRY_S, now))
        self._awake()

    @staticmethod
    def _sum(who, thing):
        return hashlib.sha256(f"{who}\n{thing}".encode()).digest()

    def _seen(self, person, them, thing):
        found = self._rows("SELECT weg FROM fedi_gesehen WHERE kennung = ? AND summe = ?", person["kennung"], self._sum(them["wer"], thing))
        return found[0]["weg"] if found else None

    def _mark(self, person, them, thing, gone):
        self._write("INSERT INTO fedi_gesehen VALUES (?, ?, ?, ?) ON CONFLICT (kennung, summe) DO UPDATE SET weg = excluded.weg, erstellt = excluded.erstellt",
                    person["kennung"], self._sum(them["wer"], thing), gone, self.clock())

    def _deliver(self, person, them, content):
        self._contact(person["kennung"], them)
        if not self._to_devices(person["username"], {"t": content.pop("t"), "adresse": them["adresse"], "wer": them["wer"], **content}):
            raise NotTaken(503)             # full, or nobody signed on yet: later

    def _note(self, person, them, activity, note, changed):
        actor, thing = self.actor_id(person["kennung"]), note.get("id")
        if host_of(thing) != host_of(them["wer"]) or _all(note.get("attributedTo")) != [them["wer"]]:
            raise NotTaken(401)
        if {a for given in (activity, note) for kind in ("to", "cc", "bto", "bcc", "audience") for a in _all(given.get(kind)) if a} != {actor}:
            return                          # not only for this one person
        content = _text(note, "content")
        text = self._without_me(plain(content[:MAX_HTML]), person["username"])
        choices = self._choices(note) if note["type"] == "Question" else ""
        room = TEXT_IN - len(choices) - 2 if choices else TEXT_IN
        said = {"id": thing, "at": self._when(note, changed), "text": (text[:room] + "\n\n" + choices).strip() if choices else text[:room]}
        if len(text) > room or len(content) > MAX_HTML:
            said["gekuerzt"] = True
        about = _one(note.get("inReplyTo"))
        if not changed and isinstance(about, str) and host_of(about):
            mine = about[len(actor) + 3:] if about.startswith(actor + "/n/") else ""
            said |= {"antwort_mid": mine} if MID.fullmatch(mine) else {"antwort_auf": about}
        if warning := line(_text(note, "summary"), WARNING_MAX):
            said["hinweis"] = warning
        if attachments := self._attachments(note.get("attachment")):
            said["anhaenge"] = attachments
        if not said["text"] and not attachments and not warning:
            return
        with self.lock:                     # the same message twice at the same moment
            seen = self._seen(person, them, thing)
            if seen == 1 or seen == 0 and not changed:
                return
            self._deliver(person, them, {"t": "geaendert", **said} if changed else {"t": "nachricht", "name": them["name"], **said})
            if not changed:
                self._mark(person, them, thing, 0)
        self._wrote(person["kennung"], them["wer"])

    def _deleted(self, person, them, thing):
        with self.lock:
            seen = self._seen(person, them, thing)
            if seen == 1:
                return
            if seen == 0:                   # never been here: nothing to say, only to remember
                self._deliver(person, them, {"t": "geloescht", "id": thing})
            self._mark(person, them, thing, 1)

    def _when(self, note, changed):
        now = int(self.clock())
        try:                # an update without its own time (GoToSocial names only the first one) is from now
            at = datetime.datetime.fromisoformat(str(note.get("updated" if changed else "published")).replace("Z", "+00:00"))
            return max(0, min(now, int((at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)).timestamp())))
        except (ValueError, OverflowError):
            return now

    def _without_me(self, text, username):
        """Other servers begin a private message with the names it goes to."""
        return re.sub(rf"\A(?:@{re.escape(username)}(?:@{re.escape(self.home)}|@{re.escape(self.host)})?(?=\s|$)\s*)+", "", text, flags=re.I)

    @staticmethod
    def _choices(note):
        """A poll as text: LiChat cannot vote there, but whoever asks should not wait for nothing."""
        several = isinstance(note.get("anyOf"), list)
        given = [line(_text(c, "name"), CHOICE_MAX) for c in (note["anyOf"] if several else note["oneOf"] if isinstance(note.get("oneOf"), list) else []) if isinstance(c, dict)]
        given = [f"• {c}" for c in given if c][:CHOICES]
        return "\n".join([f"[Umfrage, {'mehrere Antworten' if several else 'eine Antwort'} möglich]", *given, "[Abstimmen geht in LiChat nicht. Antworte mit einer Nachricht.]"]) if given else ""

    @staticmethod
    def _attachments(given):
        out = []
        for entry in given if isinstance(given, list) else [given] if isinstance(given, dict) else []:
            if not isinstance(entry, dict):
                continue
            url, kind = entry.get("url") or entry.get("href"), str(entry.get("mediaType") or "").lower()
            if isinstance(url, list):
                url = next((u for u in url if isinstance(u, (str, dict))), None)
            if isinstance(url, dict):
                kind, url = kind or str(url.get("mediaType") or "").lower(), url.get("href")
            if host_of(url, URL_MAX) is None:
                continue
            what = {"image": "bild", "video": "video", "audio": "ton"}.get(kind.partition("/")[0] or str(entry.get("type")).lower(), "datei")
            out.append({"art": what, "url": url, "alt": line(entry.get("name") or "", ALT_MAX)})
        return out[:ATTACHMENTS]
