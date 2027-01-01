"""Servers talking to each other (8cfc426b, docs/SERVERVERBUND.md). Off unless whoever runs the server turns it on.

An app only ever talks to its own server; this one hands sealed packets on and asks for public keys. It never says for whom: the
other server learns that something comes from here, for which of its devices, when and how big – not who sent it.

  * Where another server is: https://<address>/.well-known/lichat {"fassung": 1, "server": "https://…"}; 404: at the address itself.
  * Who it is: its key (Ed25519) at <place>/v1/server, remembered from the first contact on. Another key later: nothing goes on until
    whoever runs this server says so (admin.py).
  * Every request is signed (RFC 9421: method, path, body, for whom, when, once).
  * Addresses come from strangers: only https on port 443, no redirects, no private addresses – looked at on the very connection.
  * What cannot be delivered waits (table ausgang), up to 30 days.
"""

import base64
import contextlib
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import re
import secrets
import socket
import ssl
import sys
import threading
import time
import urllib.parse
from collections import defaultdict

from .store import OUTBOX_BYTES, OUTBOX_PACKETS

VERSION = 1                       # of what servers say to each other
MAX_ANSWER = 4 * 1024 * 1024
MAX_SMALL = 4096                  # .well-known/lichat, /v1/server
CONNECT_S, TOTAL_S = 8, 25       # everything about one question together takes no longer than TOTAL_S
ASK_S, PLACE_WAIT_S = 14, 3       # the same while an app waits for the answer (it gives up after 20 s), and for its turn before that
ASKING, ASKING_EACH = 24, 4       # questions to others at the same moment: altogether, by one person or to one server
HEARD = 8                         # servers looked up at the same moment because they wrote here for the first time
LOADING, LOADING_EACH, LOADING_WAIT_S = 32, 6, 20     # attachments being passed through, by one person, and how long to wait for a turn
SLOWEST = 32 * 1024               # bytes per second an attachment has to come with at least
FIRST, AGAIN, FIRST_EACH = 32, 8, 4     # deliveries at the same moment: what somebody just wrote, of that by one person, and further tries
PLACE_S = 24 * 3600               # how long a place is remembered
SIGNED_S = 300                    # how old a signed request may be
BATCH, BATCH_BYTES = 50, 2 * 1024 * 1024
SHARE = 4                            # one person has a quarter of what may wait for a server
FIRST_WAIT_S, LONGEST_WAIT_S = 15, 3600
FULL_WAIT_S = 900                 # until the next look whether a full mailbox has room again
DOUBTFUL = 3                      # packets one try may see refused on their own before it is taken for the server's trouble, not theirs
SIGNED = '("@method" "@path" "content-digest" "lichat-an")'
HEX64 = re.compile(r"[0-9a-f]{64}")
DEVICE = re.compile(r"[0-9a-f]{16}")


class Unreachable(Exception):
    """Not now – perhaps later."""


class Odd(Unreachable):
    """An answer nobody can use."""


class Busy(Unreachable):
    """No free place on this side."""


class Refused(Exception):
    """The other server said no: [status]."""

    def __init__(self, status):
        super().__init__(status)
        self.status = status


class Stranger(Exception):
    """Not one this server talks to, or not who it says."""


def public(ip):
    """Whether an address is one of the open internet – also behind the ways to write an IPv4 address as an IPv6 one."""
    ip = ipaddress.ip_address(ip)
    if ip.version == 6:
        inside = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if ip in ipaddress.ip_network("64:ff9b::/96"):
            inside = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if inside is not None:
            return public(inside)
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified or ip.is_loopback or ip.is_link_local)


def _text64(value):
    if not isinstance(value, str):
        return False
    try:
        base64.b64decode(value, validate=True)
    except ValueError:
        return False
    return True


def _pairs(answer, kind, key):
    return isinstance(answer.get(kind), list) and all(
        isinstance(e, dict) and isinstance(e.get("device"), str) and DEVICE.fullmatch(e["device"]) and _text64(e.get(key)) for e in answer[kind])


def _said(answer):
    return isinstance(answer, dict) and all(isinstance(answer.get(kind, []), list) for kind in ("unknown", "full"))


# What an answer has to look like. Checked here, once, for everything that is asked: nothing behind it has to expect rubbish.
SHAPES = {
    "zustellen": lambda a: isinstance(a.get("pakete"), list) and all(map(_said, a["pakete"])),
    "geraete": lambda a: _pairs(a, "devices", "identity"),
    "schluesselpakete": lambda a: _pairs(a, "key_packages", "key_package"),
    "geraeteliste": lambda a: isinstance(a.get("eintraege"), list) and all(map(_text64, a["eintraege"])) and type(a.get("letzter")) is int and 0 <= a["letzter"] <= 10 ** 6,
    "ordnung": lambda a: a.get("dran") is True or a.get("dran") is False and _text64(a.get("aenderung")),
    "gesehen": lambda a: True,
    "anfrage": lambda a: a.get("ok") is True,
    "beitritt": lambda a: a.get("ok") is True,
    "anfrageschluessel": lambda a: _text64(a.get("schluessel")) and len(base64.b64decode(a["schluessel"])) == 32,
    "nachholen": lambda a: "aenderung" in a and (a["aenderung"] is None or _text64(a["aenderung"])),
}


def _object(data):
    """A JSON object, or None – also for one nested so deep that Python gives up."""
    try:
        found = json.loads(data)
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


class Places:
    """So many at the same moment, and so many of them for the same person or server. Whoever finds none free waits a moment."""

    def __init__(self, most, each):
        self.most, self.each, self.taken, self.condition = most, each, defaultdict(int), threading.Condition()

    @contextlib.contextmanager
    def one(self, *who, seconds=None):
        limits = {None: self.most, **{w: self.each for w in who}}
        with self.condition:
            if not self.condition.wait_for(lambda: all(self.taken.get(w, 0) < most for w, most in limits.items()), PLACE_WAIT_S if seconds is None else seconds):
                raise Busy()
            for w in limits:
                self.taken[w] += 1
        try:
            yield
        finally:
            with self.condition:
                for w in limits:
                    self.taken[w] -= 1
                    if not self.taken[w]:
                        del self.taken[w]
                self.condition.notify_all()


class Passing:
    """An attachment on its way through: read there while it is written here, never kept. [close] ends it, whatever happened."""

    def __init__(self, answer, size, over, ends):
        self.answer, self.size, self.over, self.ends = answer, size, over, ends
        said = answer.headers.get("Content-Range") if answer.status == 206 else None
        self.range = said if said and re.fullmatch(r"bytes [0-9]{1,15}-[0-9]{1,15}/[0-9]{1,15}", said) else None

    def __iter__(self):
        left = self.size
        while left and (chunk := self.answer.read1(65536)):
            left -= len(chunk)
            yield chunk
        if left or self.over.is_set():
            raise Unreachable("unvollständig")         # the connection to the app breaks off: it notices

    def close(self):
        while self.ends:
            self.ends.pop()()


class CheckedConnection(http.client.HTTPSConnection):
    """Looks the name up itself and connects to exactly the address it has checked."""

    until = None                    # time.monotonic() at which it is over

    def connect(self):
        try:
            found = {entry[4][0] for entry in socket.getaddrinfo(self.host, 443, type=socket.SOCK_STREAM)}
        except (OSError, UnicodeError) as error:
            raise Unreachable("Name nicht gefunden") from error
        if not found or not all(public(ip) for ip in found):
            raise Stranger("keine öffentliche Adresse")
        last = None
        for ip in sorted(found, key=lambda i: ":" in i):
            left = CONNECT_S if self.until is None else min(CONNECT_S, self.until - time.monotonic())
            if left <= 0:                    # however many addresses it names
                raise Unreachable("zu langsam")
            try:
                plain = socket.create_connection((ip, 443), left)
                # There before the handshake: whoever cuts it off has something to cut.
                self.sock = self._context.wrap_socket(plain, server_hostname=self.host, do_handshake_on_connect=False)
                if self.until is not None and time.monotonic() >= self.until:
                    raise Unreachable("zu langsam")
                self.sock.do_handshake()
                return
            except OSError as error:
                last = error
        raise last


def is_address(text):
    from .store import ADDRESS
    return isinstance(text, str) and len(text) <= 253 and bool(ADDRESS.fullmatch(text)) and not text.rpartition(".")[2].isdigit()


def place_of(text):
    """„https://host“ and nothing else, or None."""
    if not isinstance(text, str) or len(text) > 300:
        return None
    match = re.fullmatch(r"https://([a-z0-9.-]+)/?", text)
    return f"https://{match[1]}" if match and is_address(match[1]) else None


def signature_base(method, path, digest, to, params):
    return (f'"@method": {method}\n"@path": {path}\n"content-digest": {digest}\n"lichat-an": {to}\n"@signature-params": {params}').encode()


class Caller:
    """Asks other servers: only open addresses, never longer than it may, nothing followed."""

    def __init__(self):
        self.context = ssl.create_default_context()

    def _connection(self, base, until):
        connection = CheckedConnection(urllib.parse.urlsplit(base).hostname, timeout=CONNECT_S, context=self.context)
        connection.until = until
        return connection

    def _request(self, base, method, path, body=None, headers=None, limit=MAX_ANSWER, until=None, follow=False):
        """→ (status, bytes). Never follows a redirect; [follow]: also says where it leads. [until]: time.monotonic() at which it is
        cut off."""
        answer, over, ends = self._open(base, method, path, body, headers, until or time.monotonic() + TOTAL_S)
        try:
            data = b""
            while chunk := answer.read1(65536):
                data += chunk
                if len(data) > limit:
                    raise Refused(502)
            if over.is_set() or answer.length:        # cut off, or not all of it came: that is no answer
                raise Unreachable("unvollständig")
            return (answer.status, data, answer.headers.get("Location")) if follow else (answer.status, data)
        except (OSError, http.client.HTTPException) as error:
            raise Unreachable(type(error).__name__) from error
        finally:
            for end in ends:
                end()

    def _open(self, base, method, path, body, headers, until, slowest=None):
        """→ (answer with nothing read yet, event: cut off, what ends it). [slowest]: once it answers, it gets as long as what it sends
        needs at that many bytes per second."""
        connection = self._connection(base, until)
        over, line = threading.Event(), []

        def cut_off():
            over.set()
            try:
                socket.socket.shutdown(line[0] if line else connection.sock, socket.SHUT_RDWR)        # past the TLS part: that one is in use right now
            except (OSError, TypeError):
                pass

        def timer(seconds):
            end = threading.Timer(max(0, seconds), cut_off)         # however slowly it trickles in
            end.daemon = True
            end.start()
            return end
        end = timer(until - time.monotonic())
        try:
            connection.connect()
            line.append(connection.sock)            # with „Connection: close“ http.client forgets it while the answer is still coming in
            if over.is_set():                       # while there was nothing to cut off yet
                raise Unreachable("zu langsam")
            connection.request(method, path, body=body, headers={"Accept": "application/json", "User-Agent": "LiChat", **(headers or {})})
            answer = connection.getresponse()
            if slowest and answer.status in (200, 206):
                end.cancel()
                end = timer(TOTAL_S + (answer.length or 0) / slowest)
            return answer, over, [connection.close, answer.close, end.cancel]
        except BaseException as error:
            end.cancel()
            connection.close()
            if isinstance(error, (OSError, http.client.HTTPException)):
                raise Unreachable(type(error).__name__) from error
            raise


class Federation(Caller):
    """[mode]: "alle" – every server but the [blocked] ones; "liste" – only those on [allowed]. [places]: for test servers only –
    {address: base URL}, there without https and on any address."""

    def __init__(self, store, home, mode, allowed=(), blocked=(), places=None, clock=time.time):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        super().__init__()
        self.store, self.home, self.mode, self.clock = store, home, mode, clock
        self.allowed, self.blocked, self.places = set(allowed), set(blocked), dict(places or {})
        self.secret = store.server_key()
        self.key = Ed25519PrivateKey.from_private_bytes(self.secret)
        self.public_key = base64.b64encode(self.key.public_key().public_bytes_raw()).decode()
        self.nonces, self.nonce_lock = {}, threading.Lock()
        self.asking, self.heard, self.loading = Places(ASKING, ASKING_EACH), Places(HEARD, 1), Places(LOADING, LOADING_EACH)
        self.outbox = Outbox(self)

    @classmethod
    def from_settings(cls, store, home, settings, clock=time.time):
        """None: off."""
        mode = settings.get("LICHAT_VERBUND", "").strip().lower()
        if mode in ("", "aus"):
            return None
        if mode not in ("alle", "liste"):
            raise SystemExit("LICHAT_VERBUND: „alle“, „liste“ oder „aus“")
        if not home:
            raise SystemExit("LICHAT_VERBUND braucht eine LICHAT_ADRESSE: Sie steht hinter den Namen, die andere Server sehen.")
        try:
            import cryptography  # noqa: F401
        except ImportError:
            raise SystemExit("LICHAT_VERBUND braucht das Python-Paket „cryptography“ (im mitgelieferten Dockerfile enthalten).") from None

        def names(setting):
            found = {n.strip().lower().rstrip(".") for n in settings.get(setting, "").replace(",", " ").split()}
            for name in found:
                if not is_address(name):
                    raise SystemExit(f"{setting}: „{name}“ ist keine Adresse. Erwartet wird ein Name wie example.org.")
            return found
        places = dict(p.split("=", 1) for p in settings.get("LICHAT_VERBUND_TESTZIELE", "").replace(",", " ").split())
        if places:
            print("Achtung: LICHAT_VERBUND_TESTZIELE ist gesetzt. Das ist nur für Testserver, Verbindungen dorthin sind ungeschützt.",
                  file=sys.stderr, flush=True)
        return cls(store, home, mode, names("LICHAT_VERBUND_SERVER"), names("LICHAT_VERBUND_GESPERRT"), places, clock)

    def talks_to(self, address):
        return is_address(address) and address != self.home and address not in self.blocked and (self.mode == "alle" or address in self.allowed)

    # ---------------------------------------------------------------------------------------------- asking others

    def _connection(self, base, until):
        if base in self.places.values():
            url = urllib.parse.urlsplit(base)
            return http.client.HTTPConnection(url.hostname, url.port or 80, timeout=CONNECT_S)
        return super()._connection(base, until)

    def _small(self, base, path, until):
        status, data = self._request(base, "GET", path, limit=MAX_SMALL, until=until)
        if status == 404:
            return None
        if status != 200:
            raise Unreachable(f"{path}: {status}")
        found = _object(data)
        if found is None:
            raise Odd(f"{path}: kein JSON-Objekt")
        return found

    def server(self, address, until=None):
        """(place, key) of another server. Its key is remembered for good, the place for a day."""
        if not self.talks_to(address):
            raise Stranger(address)
        known = self.store.other_server(address)
        if known and known["ort_bis"] > self.clock() and address not in self.places:
            return known["ort"], known["schluessel"]
        until = until or time.monotonic() + ASK_S
        place = self.places.get(address)
        if not place:
            says = self._small(f"https://{address}", "/.well-known/lichat", until)
            place = f"https://{address}" if says is None else place_of(says.get("server"))
            if not place:
                raise Unreachable("/.well-known/lichat: kein Ort")
        about = self._small(place, "/v1/server", until) or {}
        key = about.get("schluessel")
        try:
            right = len(base64.b64decode(key, validate=True)) == 32
        except (TypeError, ValueError):
            right = False
        if about.get("adresse") != address or not right:
            raise Unreachable("dort ist kein LiChat-Server mit dieser Adresse, der sich verbindet")
        if known and known["schluessel"] != key:
            self._other_key(address)
        self.store.remember_server(address, place, key, self.clock() + PLACE_S)
        return place, key

    def check(self, address=None):
        """For the operator (admin.py): whether another server, or this one, can be reached as others reach it → (well, sentence).
        Nothing is remembered."""
        mine = address in (None, self.home)
        address = self.home if mine else address
        if not mine and not self.talks_to(address):
            return False, f"{address} ist keine Adresse, gesperrt oder steht nicht auf deiner Liste (LICHAT_VERBUND, _SERVER, _GESPERRT)."
        until, place = time.monotonic() + TOTAL_S, self.places.get(address)
        where = f"https://{address}/.well-known/lichat"
        try:
            if not place:
                says = self._small(f"https://{address}", "/.well-known/lichat", until)
                place = f"https://{address}" if says is None else place_of(says.get("server"))
                if not place:
                    return False, f"{where} nennt keinen brauchbaren Ort. Erwartet wird {{\"fassung\": 1, \"server\": \"https://chat.example.org\"}}."
            where = f"{place}/v1/server"
            about = self._small(place, "/v1/server", until)
        except Stranger:
            return False, f"{where}: Der Name führt zu keiner öffentlichen Internetadresse."
        except (Unreachable, Refused, Odd) as error:
            words = {"SSLCertVerificationError": "Das Zertifikat ist ungültig, abgelaufen oder für einen anderen Namen.",
                     "ConnectionRefusedError": "Port 443 antwortet nicht.", "TimeoutError": "Keine Antwort.", "ConnectionResetError": "Die Verbindung wurde abgebrochen."}
            return False, f"{where}: {words.get(str(error), str(error))}"
        if not about or about.get("adresse") != address:
            return False, f"{where}: Dort steht kein LiChat-Server mit der Adresse {address}." + (
                "" if mine else " Oder er ist nicht unter seiner Domain zu finden, dann fehlt ihm die Datei /.well-known/lichat.")
        if about.get("verbund") != VERSION or not isinstance(about.get("schluessel"), str):
            return False, f"{where}: Der Server verbindet sich nicht mit anderen."
        known = None if mine else self.store.other_server(address)
        if about["schluessel"] != (self.public_key if mine else known["schluessel"] if known else about["schluessel"]):
            return False, f"{where}: " + ("Dort antwortet ein anderer Server als dieser." if mine else
                                         f"Er hat einen anderen Schlüssel als bisher. Frag dort nach. Stimmt es, hilft: server-vergessen {address}")
        return True, f"{address} ist erreichbar unter {place}."

    def _other_key(self, address):
        if self.store.server_warned(address):
            print(f"Achtung: {address} hat einen anderen Serverschlüssel als bisher. Es geht nichts mehr dorthin und nichts wird angenommen. "
                  f"Ist das richtig so, dann: python3 -m lichat_server.admin server-vergessen {address}", file=sys.stderr, flush=True)
        raise Stranger("anderer Serverschlüssel")

    def ask(self, person, address, what, body):
        """[call] while an app waits: with a free place for this person and that server, and quicker."""
        with self.asking.one(("person", person), ("server", address)):
            return self.call(address, what, body, ASK_S)

    def call(self, address, what, body, seconds=None):
        """POST /v1/verbund/<what> on another server → its answer, of the right shape. Unreachable | Refused | Stranger."""
        until = time.monotonic() + (seconds or TOTAL_S)
        place, _key = self.server(address, until)
        path, data, headers = self._signed(address, what, body)
        status, found = self._request(place, "POST", path, data, headers, until=until)
        self._no(status)
        answer = _object(found)
        if answer is None or not SHAPES[what](answer):
            raise Odd("Antwort passt nicht")
        return answer

    def attachment(self, person, address, body, most):
        """An attachment kept on another server → Passing, to be closed."""
        place = self.loading.one(("person", person), seconds=LOADING_WAIT_S)
        place.__enter__()
        ends = [lambda: place.__exit__(None, None, None)]
        try:
            until = time.monotonic() + ASK_S
            base, _key = self.server(address, until)
            path, data, headers = self._signed(address, "anhang", body)
            answer, over, more = self._open(base, "POST", path, data, headers, until, SLOWEST)
            ends += more
            self._no(200 if answer.status == 206 and "teil" in body else answer.status)
            if answer.length is None or not 0 < answer.length <= most:
                raise Odd("Größe passt nicht")
            return Passing(answer, answer.length, over, ends)
        except BaseException:
            while ends:
                ends.pop()()
            raise

    @staticmethod
    def _no(status):
        if status in (429, 500, 502, 503, 504, 507) or 300 <= status < 400:
            raise Unreachable(str(status))
        if status != 200:
            raise Refused(status)

    def who(self, thing, person):
        """Somebody of mine as another server may tell them apart, for this one thing only: no name, and another one next time."""
        return hmac.new(self.secret, f"{thing}\n{person}".encode(), hashlib.sha256).hexdigest()

    def nobody(self, name):
        """The key for requests of somebody who is not here (or never said one): always the same, and like any other."""
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
        seed = hmac.new(self.secret, f"niemand/{name}".encode(), hashlib.sha256).digest()
        return base64.b64encode(X25519PrivateKey.from_private_bytes(seed).public_key().public_bytes_raw()).decode()

    def _signed(self, address, what, body):
        path, data = f"/v1/verbund/{what}", json.dumps(body, separators=(",", ":")).encode()
        digest = f"sha-256=:{base64.b64encode(hashlib.sha256(data).digest()).decode()}:"
        params = f'{SIGNED};created={int(self.clock())};nonce="{secrets.token_hex(16)}";keyid="{self.home}";alg="ed25519"'
        signature = base64.b64encode(self.key.sign(signature_base("POST", path, digest, address, params))).decode()
        return path, data, {
            "Content-Type": "application/json", "Content-Digest": digest, "LiChat-An": address,
            "Signature-Input": f"lichat={params}", "Signature": f"lichat=:{signature}:"}

    # ---------------------------------------------------------------------------------------------- being asked

    def who_asks(self, environ, raw, new_server):
        """The address of the server a request is signed by, or Stranger. [new_server]: called before one is looked up that never
        came before – raises when there were too many."""
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        said = environ.get("HTTP_SIGNATURE_INPUT", "")
        match = re.fullmatch(r'lichat=(' + re.escape(SIGNED) + r';created=(\d{1,12});nonce="([0-9a-f]{32})";keyid="([a-z0-9.-]{3,253})";alg="ed25519")', said)
        signed = re.fullmatch(r"lichat=:([A-Za-z0-9+/=]{88}):", environ.get("HTTP_SIGNATURE", ""))
        digest = f"sha-256=:{base64.b64encode(hashlib.sha256(raw).digest()).decode()}:"
        if not match or not signed or environ.get("HTTP_CONTENT_DIGEST") != digest or environ.get("HTTP_LICHAT_AN") != self.home:
            raise Stranger("Unterschrift fehlt")
        params, created, nonce, address = match.groups()
        now = self.clock()
        if abs(now - int(created)) > SIGNED_S or not self.talks_to(address):
            raise Stranger(address)
        known = self.store.other_server(address)
        if not known:
            new_server()
        if known:
            key = known["schluessel"]
        else:
            with self.heard.one(address):
                key = self.server(address)[1]
        base = signature_base(environ["REQUEST_METHOD"], environ.get("PATH_INFO", ""), digest, self.home, params)
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(base64.b64decode(signed[1]), base)
        except (InvalidSignature, ValueError):
            raise Stranger("Unterschrift passt nicht") from None
        with self.nonce_lock:
            if len(self.nonces) > 20000:
                self.nonces = {n: t for n, t in self.nonces.items() if t > now - 2 * SIGNED_S}
            if (address, nonce) in self.nonces:
                raise Stranger("schon einmal da gewesen")
            self.nonces[address, nonce] = now
        return address


class Outbox:
    """What is on its way to other servers. In order for each of them, one at a time; a server that does not answer is left alone for
    longer and longer, up to an hour.

    Slow servers hold up nobody but themselves and whoever writes to them: what a person just wrote has its own places, only a few of
    them for the same person, and a server that did not answer last time is tried again on other ones."""

    def __init__(self, federation):
        self.federation, self.store = federation, federation.store
        self.condition = threading.Condition()
        self.busy = {}               # address → the person whose message it was, or None: another try
        self.ready = {}              # the same, for those without a free place yet, in order
        self.once_more = {}          # the same: somebody wrote while it was busy
        self.heard = set()           # addresses that asked something while a try was on its way
        self.due, self.pause = {}, {}
        self.behind = {}             # mark of a packet → devices whose mailbox is full, for them it waits
        self.taken = {}              # address → how often it took something
        self.refused = {}            # address → {id of a packet: (how often refused, [taken] when it was last)}
        self.answers = {}            # mark of a packet → what became of it, for whoever still waits
        self.waiting = set()
        self.from_whom = {}          # address → person → {mark: bytes}: only here in memory, on disk nobody can see who wrote to whom
        self.timer = None
        if self.store.outbox_addresses():
            self._keep_time()

    def _share(self, address, person, size):
        """Whether [person] may let one more packet wait for that server: a quarter of the room at most, or one fills it for everybody."""
        with self.condition:
            mine = dict(self.from_whom.get(address, {}).get(person, {}))
        if len(mine) < OUTBOX_PACKETS // SHARE and sum(mine.values()) + size <= OUTBOX_BYTES // SHARE:
            return True
        there = self.store.outbox_marks(address)
        with self.condition:
            people = self.from_whom.get(address, {})
            for name in list(people):
                people[name] = {m: n for m, n in people[name].items() if m in there}
                if not people[name]:
                    del people[name]
            mine = people.get(person, {})
            return len(mine) < OUTBOX_PACKETS // SHARE and sum(mine.values()) + size <= OUTBOX_BYTES // SHARE

    def put(self, address, key, devices, blob, person=None):
        """→ (the packet's mark, those of [devices] it is not kept for: too much is waiting already). No mark: for none of them."""
        if person and not self._share(address, person, len(blob)):
            return None, devices
        mark = secrets.token_hex(16)
        with self.condition:
            self.waiting.add(mark)
        behind, over = self.store.outbox_put(address, key, devices, blob, mark)
        with self.condition:
            if len(over) == len(devices):
                self.waiting.discard(mark)
                return None, over
            if person and len(behind) + len(over) < len(devices):
                self.from_whom.setdefault(address, {}).setdefault(person, {})[mark] = len(blob)
            if len(behind) + len(over) == len(devices):
                self.answers[mark] = None          # nothing of it goes now
            elif behind:
                self.behind[mark] = behind
        return mark, over

    def troubled(self, address):
        """Whether that server did not answer last time."""
        with self.condition:
            return address in self.pause

    def results(self, marks, seconds, unlikely=()):
        """{mark: answer} for those that got one within [seconds]; the others are still waiting, and so it does for the devices in "full". Once only [unlikely] ones are left,
        nobody waits for them any longer."""
        with self.condition:
            self.condition.wait_for(lambda: all(m in self.answers or m in unlikely for m in marks), timeout=seconds)
            found = {m: self.answers.pop(m) for m in marks if m in self.answers}
            for people in self.from_whom.values():
                for packets in people.values():
                    for m in (m for m, answer in found.items() if answer is not None):         # None: it waits
                        packets.pop(m, None)
            self.waiting -= set(marks)
            behind = {m: self.behind.pop(m, []) for m in marks}
        return {m: {**a, "full": sorted({*(a.get("full") or []), *behind[m]})} for m, a in found.items() if a is not None}

    def go(self, address, person=None):
        """Starts sending to that server, unless it is being done, has to wait or no place is free. [person] just wrote: one try is
        worth it."""
        with self.condition:
            if address in self.busy:
                if person:
                    self.once_more[address] = person
                return None
            if not person and address not in self.ready and self.due.get(address, 0) > self.federation.clock():
                return None
            person = person or self.ready.get(address)
            if address in self.pause:
                person = None                     # did not answer last time
            if not self._room(person):
                self.ready[address] = person
                return None
            thread = self._begin(address, person)
        self._keep_time()
        thread.start()
        return thread

    def _room(self, person):
        taken = list(self.busy.values())
        if person is None:
            return taken.count(None) < AGAIN
        return taken.count(person) < FIRST_EACH and len(taken) - taken.count(None) < FIRST

    def _begin(self, address, person):
        self.ready.pop(address, None)
        self.busy[address] = person
        return threading.Thread(target=self._send, args=(address,), daemon=True)

    def _next(self):
        """A place is free: whoever waited longest and fits."""
        with self.condition:
            threads = [self._begin(address, person) for address, person in list(self.ready.items()) if self._room(person)]
        for thread in threads:
            thread.start()

    def awake(self, address):
        """That server just asked something: it is there again, no need to wait any longer. A try that is on its way may still fail,
        begun when the server was away: then another one follows at once, not after the pause (card 7828e935)."""
        with self.condition:
            if address in self.busy:
                self.heard.add(address)
                return
            waiting = self.due.pop(address, None) is not None
        if waiting:
            self.go(address)

    def pump(self):
        """Everything whose time has come."""
        return [t for t in (self.go(address) for address in self.store.outbox_addresses(due=True)) if t]

    def _keep_time(self):
        with self.condition:
            if self.timer is None:
                self.timer = threading.Thread(target=self._tick, daemon=True)
                self.timer.start()

    def _tick(self):
        while True:
            time.sleep(5)
            try:
                self.pump()
            except Exception as error:       # the database is busy, or gone in a test: next time
                if not os.path.exists(self.store.path):
                    return
                print(f"Fehler: Ausgang – {type(error).__name__}", file=sys.stderr, flush=True)

    def _pause(self, address):
        """It did not answer, or takes nothing: left alone, longer and longer."""
        with self.condition:
            pause = self.pause[address] = min(2 * self.pause.get(address, FIRST_WAIT_S / 2), LONGEST_WAIT_S)
            self.due[address] = self.federation.clock() + pause
            for mark in self.store.outbox_marks(address) & self.waiting:
                self.answers[mark] = None
            self.condition.notify_all()

    def _doubtful(self, address):
        """The packets to leave out: refused, and nothing was taken since. Are there no others, the least often refused ones have their turn."""
        refused, taken = self.refused.get(address, {}), self.taken.get(address, 0)
        out = {i for i, (_, when) in refused.items() if when == taken}
        if out and not self.store.outbox_next(address, 1, 1, out):
            least = min(refused[i][0] for i in out)
            out = {i for i in out if refused[i][0] > least}
        return out

    def _send(self, address):
        try:
            count, doubts, skip = BATCH, 0, self._doubtful(address)
            while rows := self.store.outbox_next(address, count, BATCH_BYTES, skip):
                answers = None
                try:
                    answers = self.federation.call(address, "zustellen", {"pakete": [
                        {"kennung": r["kennung"], "schluessel": r["schluessel"], "to": r["geraete"], "blob": base64.b64encode(r["blob"]).decode()} for r in rows]}).get("pakete")
                    if len(answers) != len(rows):
                        answers = None
                        raise Odd("Antwort passt nicht")
                except (Unreachable, Refused, Stranger) as error:
                    if isinstance(error, Refused) and error.status in (400, 413):
                        # One of them does not suit it, or it takes nothing at all right now (its proxy, its clock): one by one tells. Only what is
                        # refused again after others got through is really refused; everything else waits (323e61fa).
                        if count > 1:
                            count = 1
                            continue
                        row, taken = rows[0], self.taken.get(address, 0)
                        refused = self.refused.setdefault(address, {})
                        often, when = refused.get(row["id"], (0, taken))
                        if often and when < taken:
                            answers = [{"abgelehnt": True}]
                        else:
                            refused[row["id"]] = often + 1, taken
                            skip.add(row["id"])
                            doubts += 1
                            if doubts < DOUBTFUL:
                                continue
                except Exception as error:       # not foreseen: waits like any other, instead of being tried without end
                    print(f"Fehler: Ausgang – {type(error).__name__}", file=sys.stderr, flush=True)
                if answers is None:
                    self._pause(address)
                    return
                if not answers[0].get("abgelehnt") or len(rows) > 1:
                    self.taken[address] = self.taken.get(address, 0) + 1
                    skip, doubts = set(), 0
                self._answered(address, rows, answers)
            if skip:                             # only what it refused is left
                self._pause(address)
        finally:
            with self.condition:
                self.busy.pop(address, None)
                person = self.once_more.pop(address, None)
                if address in self.heard:
                    self.heard.discard(address)
                    self.due.pop(address, None)
            self._next()
            # something may have come in between the last look and now
            if self.store.outbox_next(address, 1, 1) and address not in self.due:
                self.go(address, person)

    def _answered(self, address, rows, answers):
        done = []
        for row, answer in zip(rows, answers):
            full = [d for d in row["geraete"] if d in (answer.get("full") or [])]
            if row["voll"] and full:
                self.store.outbox_still_full(address, row, FULL_WAIT_S)
                continue
            if full:
                answer["voll"] = self.store.outbox_full(address, row, full, FULL_WAIT_S)
            else:
                done.append(row["id"])
            if row["voll"]:
                self.store.outbox_room(address, row["voll"])
        self.store.outbox_done(done)
        with self.condition:
            self.pause.pop(address, None)
            self.due.pop(address, None)
            for row, answer in zip(rows, answers):
                self.refused.get(address, {}).pop(row["id"], None)
                if row["kennung"] in self.waiting:
                    self.answers[row["kennung"]] = answer
            self.condition.notify_all()
