"""LiChat server, step 1 (single conversations): a small JSON API over WSGI, Python standard library only.

The server is deliberately "dumb": it relays end-to-end encrypted MLS blobs between devices and forgets
them once fetched. Endpoints (all JSON, blobs base64):

    POST   /v1/register             {invite, username, identity}              -> {device, token}
    GET    /v1/users/<name>         directory: devices + identity keys        (signed in)
    GET    /v1/users/<name>/geraeteliste[?ab=n]  the entries of the user's signed list of devices from number n on, at most
                                    200 at once -> {eintraege: [b64, …], letzter: number}   (signed in)
    POST   /v1/geraeteliste         {eintraege: [b64, …]}  what follows on my list (signed in) -> {letzter}; 409: another
                                    entry stands there already. The server only keeps the order – the apps check who signed.
    POST   /v1/devices              {identity} another own device             -> {device, token}
    DELETE /v1/devices/me           sign this device out, mailbox goes too
    POST   /v1/konto/loeschen       {name}: my account with all devices and everything of it, for good; the name stays taken
    POST   /v1/devices/me/token     a new token for this device -> {token}; the old one is void once the new one was used
    POST   /v1/key-packages         {key_packages: [b64, …], ersetzen?: true – instead of those still there} -> {count}
    POST   /v1/key-packages/<name>  claim one package per device of <name> ({device}: only that one) -> {key_packages: [...]}  (10/h per claimer)
    PUT    /v1/key-packages/last-resort {key_package}  kept, handed out when the supply is empty
    POST   /v1/messages             {to: [device, …], blob}                   -> {delivered, unknown, full}
    GET    /v1/messages[?warten=s]  own mailbox; with warten (1–60) the answer waits until something
                                     arrives or the time is up (the apps' standing connection) -> {messages: [...]}
    POST   /v1/messages/ack         {ids: [...]}  delivered, delete now
    PUT    /v1/anhaenge             raw encrypted bytes (≤ 100 MB, 1 GB per device) -> {id}   (card 9780f3a0)
    PUT    /v1/anhaenge?einmal=<n>  a one-time picture for n other people (fe9f2029): gone after 14 days unopened
    POST   /v1/anhaenge/teile       {groesse, einmal?} -> {id, stueck, da: 0}: a large one, in pieces (stuecke.py, a7f06566)
    PUT    /v1/anhaenge/<id>/teil?ab=<n>  the next piece, at most „stueck“ bytes -> {da}; 409 {da}: it goes on there. All there: it is an attachment
    GET    /v1/anhaenge/<id>/teil   how much of my own is there -> {da}
    PUT    /v1/anhaenge?status=1    a status (7fb41993): not given out any more after 24 hours -> {id, zeit}
    DELETE /v1/anhaenge/<id>        one of my own goes at once; the same answer if there is none or it is not mine
    GET    /v1/anhaenge/<id>        the bytes again (signed in; gone after 30 days; a one-time one: 410 once I opened it)
    POST   /v1/anhaenge/<id>/gesehen  I opened the one-time picture – deleted when every other person has
    Linking another own device (da5cbfcb, since 6c9e0340 bound to that device and confirmed). In this order, each once:
    POST   /v1/kopplung             {nachweis: sha256 hex of its secret}  a new device asks -> {code, gueltig, fassung: 2}
    GET    /v1/kopplung/<code>      what is there so far -> {fassung: 2, username, festlegung, zufall, identity, salz, bestaetigt, device}
    POST   /v1/kopplung/annehmen    {code, fassung: 2}  an existing device: that may be mine (signed in; wrong codes limited)
    POST   /v1/kopplung/<code>/festlegung  {geheimnis, festlegung}      new device: fixes its key without showing it
    POST   /v1/kopplung/<code>/zufall      {zufall}                     existing device (signed in)
    POST   /v1/kopplung/<code>/schluessel  {geheimnis, identity, salz}  new device: shows the key – both show the number
    POST   /v1/kopplung/<code>/bestaetigen {identity}                   existing device: „Verbinden“ (signed in)
    POST   /v1/kopplung/<code>/ablehnen    {}                           existing device: not mine, the code is gone (signed in)
    POST   /v1/kopplung/<code>/geraet      {geheimnis}  the new device signs in, once -> {device, token, username}
    GET    /v1/devices              my own devices with the time they signed in (no names on the server)
    DELETE /v1/devices/<id>         sign out another of my own devices (signed in)
    POST   /v1/pins                 a contact PIN for me (10 min, once)        -> {pin, gueltig}   (card 89aae55d)
    GET    /v1/key-packages         how many of mine are still there -> {da, ganz}: a server set back to an older copy has none
    GET    /v1/einladungen          who may invite here -> {wer: "alle" | "betreiber", darf, betreiber: [names], ich: do I run it, offen?: open ones
                                    of others (only for whoever runs it)}
    PUT    /v1/einladungen          {wer}  only whoever runs this server; „betreiber“ ends the open invitations of the others -> {beendet}
    POST   /v1/einladungen          an invitation by me for someone new (7 days, at most 5 open) -> {code, link, gueltig}
                                    (Olaf 10.10.: invite by QR code; /v1/register then answers {…, von: me})
                                    {"ton": true}: to play as sound (327fac86) – 10 minutes
    GET    /v1/einladungen/<code>   my played invitation, for an hour -> {angemeldet: name} once somebody signed up with it
    POST   /v1/pins/einloesen       {pin} -> {username}  (wrong PINs: 10 per 15 min and device)
    GET    /e/<code>                an invitation as a page: „In LiChat öffnen“, QR code, the code to type (card 4fe6d0ee)
    GET    /v1/health
    GET    /v1/server               {adresse}: what stands behind the names here, „erika@<adresse>“; null: none. Connected with
                                    other servers (verbund.py): also {schluessel, verbund: 1}
    PUT    /v1/zustellschluessel    {schluessel: sha256 hex, statt?: the one before}  who has it may write to me from other servers
    POST   /v1/fern/geraete | schluesselpakete | geraeteliste   {name: "erika@b.example", schluessel, device?, ab?}  as above, about
                                    somebody on another server (signed in; this server asks there and does not say for whom)
    POST   /v1/fern/ordnung/<list>[/nachholen]   {adresse, …}  the order of changes, kept by another server
    GET    /v1/fern/anhaenge/<id>?adresse=…      an attachment kept there, passed through; POST …/gesehen?adresse=…
    POST   /v1/messages             … "fern": [{adresse, schluessel, to}] -> also {wartet: [address, …], abgelehnt: [id@address, …]}
    POST   /v1/verbund/…            from other servers only, signed: zustellen, geraete, schluesselpakete, geraeteliste, ordnung, nachholen, anhang, gesehen,
           anfrageschluessel, anfrage, beitritt
    POST   /v1/fern/anfrageschluessel {name}  → {schluessel}; POST /v1/fern/anfrage {name, paket} → {ok}, whatever comes of it: may I write
           to somebody whose code I do not have? The packet is sealed for them (core/src/anfrage.rs)
    PUT    /v1/anfragen {schluessel, offen, ersetzen?}; GET → {schluessel, offen, anfragen: [{id, server, paket, eingang}]};
           DELETE …/<id>: answered, whatever the answer was; POST /v1/anfragen/server {adresse, sperren?}: all from there are answered,
           true: none from there any more, false: again
    (GET /v1/messages?warten=s&beitritte=…&anfragen=…, the marks last heard, or empty: no wait when another one holds by now)
    PUT    /v1/beitritte {offen}   I have a link into a group that holds; GET → {offen, bitten: [{id, server, paket, eingang}]}; DELETE …/<id>
    POST   /v1/beitritte/an {name, paket, zu} may I join? sealed with the key out of the link. zu: 16 hex digits, others for each time one asks,
           the same when it is sent again. 429: 50 wait there. POST /v1/fern/beitritt the same to name@address, always {ok}
    GET    /g                      the page of such a link: what is behind „#“ is not sent here

    /v1/fediverse…          the bridge into the Fediverse (fediverse.py, docs/FEDIVERSE-SCHNITTSTELLE.md); from there: /.well-known/webfinger, /fedi/…

Signed in = header "Authorization: Bearer <token>" (the device token from register).

Instant delivery (Olaf 09.10.: „wie bei einem echten Messenger“): every app keeps one waiting GET /v1/messages?warten=…
open, like Signal without Google. No push service, no third party learns when someone gets a message.
"""

import base64
import binascii
import functools
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sys
import threading
import time
import traceback
import urllib.parse
from collections import defaultdict, deque

from . import VERSION, fediverse, stuecke, verbund
from .store import ATTACHMENT_BYTES, DEVICES, STATUS_BYTES, Store, invite_key

USERNAME = re.compile(r"^[a-z0-9._-]{2,32}$")
DEVICE = re.compile(r"^[0-9a-f]{16}$")
REQUEST_BYTES = 32 + 1024 + 16        # core/src/anfrage.rs, always
MAX_BLOB = 256 * 1024          # one MLS message; attachments come later as separate encrypted uploads
MAX_IDENTITY = 1024
MAX_LIST_ENTRY = 2500         # the core's entries stay below (geraete.rs)
LINK_OLD = "Bitte LiChat auf beiden Geräten aktualisieren, dann neu koppeln"      # 6c9e0340
# What one person's devices send in ten minutes, together (323e61fa): packets times devices they go to, and the bytes of all these. Measured: a
# receipt goes to the whole group (232 bytes); somebody new in a group of 1000 devices is 82 KB for each of them.
SEND_S, SEND_COPIES, SEND_BYTES = 600, 300_000, 2 << 30
MAX_BODY = 4 * 1024 * 1024
STATUS_VERSION = 1            # GET /v1/server: attachments can end after a day (7fb41993)
AWAY_S = 3                     # how long a sender waits for another server before it says „wartet“
WAITING_ALL, WAITING_PERSON, WAITING_DEVICE = 96, 16, 2      # waiting fetches at once; above, an app looks every few seconds instead
WAITING_YOUNG_S, WAITING_PAUSE_S = 3, 10
MAX_WAIT = 60                  # seconds one waiting fetch may stay open (nginx: proxy_read_timeout above it)


RELAY_S = 12 * 3600          # a long call that changes to another network has to ask the relay again


TOO_MANY_DEVICES = f"Mehr als {DEVICES} Geräte gehen nicht. Melde zuerst eines ab."


class Limiter:
    """Sliding-window limit per key (like LiNotes)."""

    def __init__(self, limit, window, clock=time.time):
        self.limit, self.window, self.clock = limit, window, clock
        self.events, self.cleaned = defaultdict(deque), 0
        self.lock = threading.Lock()

    def full(self, key):
        """Whether the next one would be too many; counts nothing."""
        with self.lock:
            return len([t for t in self.events.get(key, ()) if t >= self.clock() - self.window]) >= self.limit

    def wait(self, key):
        """Seconds until one more goes."""
        with self.lock:
            seen = self.events.get(key)
            return max(1, math.ceil(seen[0] + self.window - self.clock())) if seen else 1

    def hit(self, key):
        with self.lock:
            now = self.clock()
            if len(self.events) > 10_000 and now - self.cleaned > 60:
                self.cleaned = now                # keys come from outside: only those that still count are kept
                for old in [k for k, seen in self.events.items() if not seen or seen[-1] < now - self.window]:
                    del self.events[old]
            events = self.events[key]
            while events and events[0] < now - self.window:
                events.popleft()
            if len(events) >= self.limit:
                return False
            events.append(now)
            return True


class Budget:
    """Several amounts per key in a sliding window. As long as something is left of each, the next one goes whole: how large a single one is
    never makes it fail."""

    def __init__(self, limits, window, clock=time.time):
        self.limits, self.window, self.clock = limits, window, clock
        self.events, self.cleaned = {}, 0              # key → [deque of (when, amounts), what they add up to]
        self.lock = threading.Lock()

    def _forget(self, key):
        seen, sums = self.events[key]
        while seen and seen[0][0] <= self.clock() - self.window:
            for n, amount in enumerate(seen.popleft()[1]):
                sums[n] -= amount
        if not seen:
            del self.events[key]

    def take(self, key, *amounts):
        """0: taken. Else nothing is, and it is the seconds until something is left again."""
        with self.lock:
            now = self.clock()
            if now - self.cleaned > 60:
                self.cleaned = now
                for old in list(self.events):
                    self._forget(old)
            elif key in self.events:
                self._forget(key)
            seen, sums = self.events.setdefault(key, (deque(), [0] * len(self.limits)))
            if any(total >= limit for total, limit in zip(sums, self.limits)):
                left = list(sums)
                for when, before in seen:
                    left = [a - b for a, b in zip(left, before)]
                    if all(total < limit for total, limit in zip(left, self.limits)):
                        return max(1, math.ceil(when + self.window - now))
            seen.append((now, amounts))
            for n, amount in enumerate(amounts):
                sums[n] += amount
            return 0


def name_candidates(username, first="", last=""):
    """Alternatives for a taken user name (ebc3d629): from the real name first (erika.mueller, erika.m, a.mueller,
    annamueller), then the name with a short number – all within USERNAME."""
    def clean(text):
        text = text.strip().lower()
        for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
            text = text.replace(a, b)
        return re.sub(r"[^a-z0-9]+", "", text)
    first, last = clean(first), clean(last)
    found = []
    if first and last:
        found += [f"{first}.{last}", f"{first}.{last[0]}", f"{first[0]}.{last}", f"{first}{last}", f"{first}_{last}"]
    base = username.strip("._-")[:28] or first or "lichat"
    found += [f"{base}{n}" for n in (2, 3, 7, 12, 24, 77)]
    found += [f"{base}.{secrets.randbelow(900) + 100}" for _ in range(3)]
    return [n for n in dict.fromkeys(found) if USERNAME.fullmatch(n) and n != username]


def by_browser(environ):
    """A person with a browser, not a server: those name ActivityPub's own kinds, some of them next to text/html, or nothing at all."""
    wanted = environ.get("HTTP_ACCEPT", "").lower()
    return "text/html" in wanted and "json" not in wanted


class HttpError(Exception):
    def __init__(self, status, message, extra=None):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra or {}


class Doorbell:
    """Rings for a device when something lands in its mailbox – the waiting fetch of that device wakes up. Each of them holds a thread of the
    server (deploy/Dockerfile: 128), so there is an end to them: the rest stays free for everything else (323e61fa)."""

    def __init__(self):
        self.condition = threading.Condition()
        self.rings = defaultdict(int)
        self.waiting = {}            # device → [{"seit", "wer", "weg"}], the oldest first

    def count(self, device):
        with self.condition:
            return self.rings[device]

    def ring(self, devices):
        with self.condition:
            for device in devices:
                self.rings[device] += 1
            self.condition.notify_all()

    def wait(self, device, seen, seconds, person=""):
        """True: it rang; False: it did not, or a newer fetch of the same device took the place; None: no room to wait."""
        with self.condition:
            mine, now = self.waiting.get(device, []), time.monotonic()
            if len(mine) >= WAITING_DEVICE:
                # An app has one; a second is left over from a connection that broke. Three at the same moment are no app.
                if now - mine[0]["seit"] < WAITING_YOUNG_S:
                    return None
                mine.pop(0)["weg"] = True
                self.condition.notify_all()
            everybody = [w for there in self.waiting.values() for w in there]
            if len(everybody) >= WAITING_ALL or sum(w["wer"] == person for w in everybody) >= WAITING_PERSON:
                return None
            place = {"seit": now, "wer": person, "weg": False}
            self.waiting.setdefault(device, []).append(place)
            try:
                return self.condition.wait_for(lambda: self.rings[device] != seen or place["weg"], timeout=seconds) and not place["weg"]
            finally:
                left = [w for w in self.waiting.get(device, []) if w is not place]
                if left:
                    self.waiting[device] = left
                else:
                    self.waiting.pop(device, None)


def b64(data):
    return base64.b64encode(data).decode()


def unb64(text, limit):
    if not isinstance(text, str):
        raise HttpError(400, "blob fehlt")
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise HttpError(400, "blob ist kein base64")
    if not data or len(data) > limit:
        raise HttpError(413, "blob zu groß oder leer")
    return data


class App:
    def __init__(self, data_dir=None, clock=time.time, trusted_proxies=None, address=None, federation=None, bridge=None, public=None, relay=None, limits=None):
        self.store = Store(data_dir or os.environ.get("LICHAT_DATA", "./data"), clock=clock, limits=stuecke.Limits.from_settings(os.environ) if limits is None else limits)
        # The address behind the names (8cfc426b) – not where the server is (LICHAT_DOMAIN). Every app remembers it for good.
        self.behind_names = self.store.fixed_address((os.environ.get("LICHAT_ADRESSE", "") if address is None else address).strip().lower())
        # Other servers (verbund.py): None as long as nobody turned it on. [federation]: the settings, else from the environment.
        self.others = verbund.Federation.from_settings(self.store, self.behind_names, os.environ if federation is None else federation, clock)
        self.doorbell = Doorbell()
        # Into the Fediverse (fediverse.py): None as long as nobody turned it on.
        self.bridge = fediverse.Bridge.from_settings(self.store, self.doorbell, self.behind_names, os.environ if bridge is None else bridge, clock)
        # X-Real-IP only from our own reverse proxy (Michelle ddb9b934): LICHAT_TRUSTED_PROXIES="127.0.0.1" on the Pi.
        proxies = os.environ.get("LICHAT_TRUSTED_PROXIES", "") if trusted_proxies is None else trusted_proxies
        self.trusted_proxies = {p.strip() for p in proxies.split(",") if p.strip()}
        self.register_limit = Limiter(10, 3600, clock)
        # Claiming key packages: per claimer and user, so nobody empties a supply (3c7ea47d).
        self.claim_limit = Limiter(10, 3600, clock)
        self.own_claims = Limiter(2000, 3600, clock)        # my own devices: a new one needs a package for every conversation I have
        self.list_limit = Limiter(60, 3600, clock)
        self.send_limit = Limiter(300, 600, clock)
        self.send_budget = Budget((SEND_COPIES, SEND_BYTES), SEND_S, clock)
        self.turn_limit = Limiter(600, 600, clock)          # order of group changes, per device
        self.auth_failures = Limiter(20, 900, clock)
        self.pin_failures = Limiter(10, 900, clock)
        self.new_devices = Limiter(10, 86400, clock)        # per person, back from a backup included
        self.link_limit = Limiter(20, 3600, clock)          # new link codes per address
        self.link_failures = Limiter(10, 900, clock)        # wrong codes typed on an existing device
        # From other servers: per server, and for what a stranger could use up per person.
        self.others_limit = Limiter(3000, 600, clock)
        self.others_claims = Limiter(300, 3600, clock)
        self.others_turns = Limiter(600, 3600, clock)
        self.new_servers = Limiter(10, 3600, clock)         # per internet address
        self.any_new_server = Limiter(100, 3600, clock)
        self.new_addresses = Limiter(20, 3600, clock)       # servers never heard of that a person sends to
        self.loading_limit = Limiter(1200, 3600, clock)     # attachments from elsewhere, per device
        self.my_requests = Limiter(20, 86400, clock)         # asking strangers, per person here …
        self.their_requests = Limiter(200, 86400, clock)     # … and all of another server
        self.my_joins = Limiter(60, 86400, clock)            # asking to be let into a group, sent again included
        self.joins_to = Limiter(200, 86400, clock)           # from one other server to one name, whether there is such a person or not
        self.asking_limit = Limiter(120, 3600, clock)       # my people asking elsewhere, per device
        # The relay for calls (deploy/weiterleitung): „name:port“ and the secret it shares with this server; both or nothing.
        self.relay, self.relay_secret = (os.environ.get(n, "").strip() for n in ("LICHAT_WEITERLEITUNG", "LICHAT_WEITERLEITUNG_GEHEIMNIS")) if relay is None else relay
        if self.relay and (len(self.relay_secret) < 32 or not re.fullmatch(r"[A-Za-z0-9.-]{1,253}:[0-9]{1,5}", self.relay)):
            raise SystemExit("LICHAT_WEITERLEITUNG braucht die Form name:port und ein LICHAT_WEITERLEITUNG_GEHEIMNIS ab 32 Zeichen")
        self.relay_limit = Limiter(30, 3600, clock)         # calls, per person
        self.public = (os.environ.get("LICHAT_OEFFENTLICH", "") if public is None else public).strip().rstrip("/")
        # 30 days for unfetched messages and attachments: the server tidies up by itself, at most once an hour, beside
        # the requests (it said so in the README, but „purge“ only ran by hand – found for 1.0).
        self.clock, self.last_purge, self.purging = clock, clock(), threading.Lock()
        self.sorting, self.is_sorting = threading.Lock(), False
        self.sort_in()                      # what an ended server had not looked at yet
        self.routes = [
            ("POST", r"/v1/register", self.register, False),
            ("GET", r"/v1/users/(?P<name>[^/]+)", self.user, True),
            ("GET", r"/v1/users/(?P<name>[^/]+)/geraeteliste", self.device_list, True),
            ("POST", r"/v1/geraeteliste", self.device_list_next, True),
            ("POST", r"/v1/devices", self.new_device, True),
            ("DELETE", r"/v1/devices/me", self.remove_me, True),
            ("POST", r"/v1/konto/loeschen", self.remove_account, True),
            ("POST", r"/v1/devices/me/token", lambda env, body, me: {"token": self.store.renew_token(me[0])}, True),
            ("GET", r"/v1/devices", lambda env, body, me: {"devices": self.store.own_devices(me[1])}, True),
            ("DELETE", r"/v1/devices/(?P<device>[0-9a-f]{16})", self.remove_own_device, True),
            ("POST", r"/v1/kopplung", self.link_open, False),
            ("POST", r"/v1/kopplung/annehmen", self.link_accept, True),
            ("GET", r"/v1/kopplung/(?P<code>[A-Za-z0-9-]{4,20})", self.link_state, False),
            ("POST", r"/v1/kopplung/(?P<code>[A-Za-z0-9-]{4,20})/festlegung", self.link_commit, False),
            ("POST", r"/v1/kopplung/(?P<code>[A-Za-z0-9-]{4,20})/zufall", self.link_nonce, True),
            ("POST", r"/v1/kopplung/(?P<code>[A-Za-z0-9-]{4,20})/schluessel", self.link_key, False),
            ("POST", r"/v1/kopplung/(?P<code>[A-Za-z0-9-]{4,20})/bestaetigen", self.link_confirm, True),
            ("POST", r"/v1/kopplung/(?P<code>[A-Za-z0-9-]{4,20})/ablehnen", self.link_reject, True),
            ("POST", r"/v1/kopplung/(?P<code>[A-Za-z0-9-]{4,20})/geraet", self.link_finish, False),
            ("POST", r"/v1/key-packages", self.upload_key_packages, True),
            ("GET", r"/v1/key-packages", lambda env, body, me: self.store.supply(me[0]), True),
            ("POST", r"/v1/key-packages/(?P<name>[^/]+)", self.claim_key_packages, True),
            ("PUT", r"/v1/key-packages/last-resort", self.upload_last_resort, True),
            ("POST", r"/v1/messages", self.send, True),
            ("GET", r"/v1/messages", self.mailbox, True),
            ("POST", r"/v1/messages/ack", self.ack, True),
            ("POST", r"/v1/ordnung/(?P<name>[0-9a-f]{64})", self.take_turn, True),
            ("POST", r"/v1/ordnung/(?P<name>[0-9a-f]{64})/nachholen", self.turn_taken, True),
            ("GET", r"/v1/health", lambda env, body, me: {"ok": True, "version": VERSION}, False),
            ("GET", r"/v1/server", self.about, False),
            ("PUT", r"/v1/zustellschluessel", self.set_delivery_key, True),
            ("POST", r"/v1/anrufe/weiterleitung", self.relay_access, True),
            ("POST", r"/v1/fern/(?P<what>geraete|schluesselpakete|geraeteliste)", self.ask_elsewhere, True),
            ("POST", r"/v1/fern/ordnung/(?P<name>[0-9a-f]{64})(?P<again>(?:/nachholen)?)", self.turn_elsewhere, True),
            ("POST", r"/v1/fern/(?P<what>anfrageschluessel|anfrage)", self.request_elsewhere, True),
            ("PUT", r"/v1/anfragen", self.set_requests, True),
            ("GET", r"/v1/anfragen", self.requests, True),
            ("POST", r"/v1/anfragen/server", self.requests_of_server, True),
            ("DELETE", r"/v1/anfragen/(?P<request>[0-9a-f]{16})", self.answer_request, True),
            ("PUT", r"/v1/beitritte", self.set_joins, True),
            ("GET", r"/v1/beitritte", self.joins, True),
            ("POST", r"/v1/beitritte/an", self.join_here, True),
            ("DELETE", r"/v1/beitritte/(?P<request>[0-9a-f]{16})", self.answer_join, True),
            ("POST", r"/v1/fern/beitritt", self.join_elsewhere, True),
            ("POST", r"/v1/verbund/(?P<what>beitritt|anfrageschluessel|anfrage|zustellen|geraete|schluesselpakete|geraeteliste|ordnung|nachholen|anhang|gesehen)", self.from_elsewhere, False),
            ("GET", r"/v1/fern/anhaenge/(?P<attachment>[0-9a-f]{32})(?P<seen>)", self.attachment_elsewhere, True),
            ("POST", r"/v1/fern/anhaenge/(?P<attachment>[0-9a-f]{32})(?P<seen>/gesehen)", self.attachment_elsewhere, True),
            ("GET", r"/v1/fediverse", self.my_bridge(lambda b, me, body: b.state(me)), True),
            ("PUT", r"/v1/fediverse", self.my_bridge(lambda b, me, body: b.switch_on(me, body), self.list_limit), True),
            ("DELETE", r"/v1/fediverse", self.my_bridge(lambda b, me, body: b.switch_off(me[1])), True),
            ("DELETE", r"/v1/fediverse/profil", self.my_bridge(lambda b, me, body: b.leave(me[1])), True),
            ("PUT", r"/v1/fediverse/geraet", self.my_bridge(lambda b, me, body: b.join(me, body), self.list_limit), True),
            ("POST", r"/v1/fediverse/suchen", self.my_bridge(lambda b, me, body: b.search(me, body)), True),
            ("POST", r"/v1/fediverse/senden", self.my_bridge(lambda b, me, body: b.send(me, body)), True),
            ("POST", r"/v1/fediverse/sperren", self.my_bridge(lambda b, me, body: b.block(me, body)), True),
            ("PUT", r"/v1/anhaenge", self.put_attachment, True),
            ("POST", r"/v1/pins", self.new_pin, True),
            ("GET", r"/v1/einladungen", self.inviting, True),
            ("PUT", r"/v1/einladungen", self.set_inviting, True),
            ("POST", r"/v1/einladungen", self.new_invite, True),
            ("GET", r"/v1/einladungen/(?P<code>[A-Za-z0-9-]{4,40})", self.invite_state, True),
            ("POST", r"/v1/pins/einloesen", self.redeem_pin, True),
            ("GET", r"/e/(?P<code>[A-Za-z0-9-]{4,40})", self.invite_page, False),
            ("GET", r"/g", self.group_page, False),
            ("POST", r"/v1/anhaenge/teile", self.begin_pieces, True),
            ("PUT", r"/v1/anhaenge/(?P<attachment>[0-9a-f]{32})/teil", self.put_piece, True),
            ("GET", r"/v1/anhaenge/(?P<attachment>[0-9a-f]{32})/teil", self.how_far, True),
            ("GET", r"/v1/anhaenge/(?P<attachment>[0-9a-f]{32})", self.get_attachment, True),
            ("DELETE", r"/v1/anhaenge/(?P<attachment>[0-9a-f]{32})", self.drop_attachment, True),
            ("POST", r"/v1/anhaenge/(?P<attachment>[0-9a-f]{32})/gesehen", self.seen_once, True),
        ]
        if self.bridge:                # what the outside may ask; else there is no such path
            self.routes += [
                ("GET", r"/\.well-known/webfinger", self.shown(lambda b, env: b.webfinger(urllib.parse.parse_qs(env.get("QUERY_STRING", "")).get("resource", [""])[0])), False),
                ("GET", r"/fedi/server", self.shown(lambda b, env: Page(b.page()) if by_browser(env) else b.server_actor()), False),
                ("GET", r"/fedi/p/(?P<mark>[0-9a-f]{32})", self.shown(lambda b, env, mark: Page(b.page(mark)) if by_browser(env) else b.profile(mark)), False),
                ("GET", r"/fedi/p/(?P<mark>[0-9a-f]{32})/ausgang", self.shown(lambda b, env, mark: b.nothing(mark)), False),
                ("POST", r"/fedi/p/(?P<mark>[0-9a-f]{32})/eingang", self.from_fediverse, False),
            ]

    # WSGI ----------------------------------------------------------------------------------------

    def tidy(self):
        if self.clock() - self.last_purge < 3600 or not self.purging.acquire(blocking=False):
            return
        self.last_purge = self.clock()

        def run():
            try:
                self.store.purge()
                self.sort_in()
                if self.bridge:
                    self.bridge.tidy()
            except Exception as error:         # a full disk, a database that is busy: again in five minutes, not in an hour
                self.last_purge = self.clock() - 3600 + 300
                print(f"Fehler: Aufräumen – {type(error).__name__}", file=sys.stderr, flush=True)
            finally:
                self.purging.release()
        threading.Thread(target=run, daemon=True).start()

    def __call__(self, environ, start_response):
        self.tidy()
        try:
            status, payload = 200, self.dispatch(environ)
        except HttpError as error:
            status, payload = error.status, {"error": error.message, **error.extra}
        except Exception as error:      # told with the route's pattern, never with the path: it holds names and codes (75a84fd9)
            where = traceback.extract_tb(error.__traceback__)[-1]
            print(f"Fehler: {environ['REQUEST_METHOD']} {environ.get('lichat.route', '?')} – {type(error).__name__} "
                  f"({os.path.basename(where.filename)}:{where.lineno})", file=sys.stderr, flush=True)
            status, payload = 500, {"error": "Fehler im Server"}
        if isinstance(payload, Page):
            data = payload.html.encode()
            start_response("200 OK", [("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(data))),
                                      ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                                      ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; img-src data:" + (
                                          f"; script-src 'sha256-{b64(hashlib.sha256(payload.script.encode()).digest())}'" if payload.script else ""))])
            return [data]
        if isinstance(payload, (Raw, verbund.Passing)):
            part = [("Content-Range", payload.range)] if payload.range else []
            start_response("206 Partial Content" if part else "200 OK", [("Content-Type", "application/octet-stream"), ("Content-Length", str(payload.size)),
                                                                        ("Cache-Control", "no-store"), *part])
            return payload
        kind = "application/json"
        if isinstance(payload, fediverse.Document):
            status, kind, data = payload.status, payload.kind, payload.data
        else:
            data = json.dumps(payload).encode()
        reason = {200: "OK", 202: "Accepted", 410: "Gone", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
                  405: "Method Not Allowed", 409: "Conflict", 413: "Payload Too Large", 416: "Range Not Satisfiable", 507: "Insufficient Storage", 426: "Upgrade Required",
                  429: "Too Many Requests", 500: "Internal Server Error", 502: "Bad Gateway", 503: "Service Unavailable"}.get(status, "Error")
        start_response(f"{status} {reason}", [("Content-Type", kind), ("Content-Length", str(len(data))),
                                              ("Cache-Control", "no-store")])
        return [data]

    def dispatch(self, environ):
        method, path = environ["REQUEST_METHOD"], environ.get("PATH_INFO", "")
        allowed = False
        for verb, pattern, handler, signed_in in self.routes:
            match = re.fullmatch(pattern, path)
            if not match:
                continue
            allowed = True
            environ["lichat.route"] = re.sub(r"\(\?P(<\w+>)[^)]*\)", r"\1", pattern)
            if verb != method:
                continue
            me = self.authenticate(environ) if signed_in else None
            body = {} if handler in (self.put_attachment, self.put_piece, self.from_fediverse) else self.body(environ, method)
            return handler(environ, body, me, **match.groupdict())
        raise HttpError(405 if allowed else 404, "unbekannt")

    def address(self, environ):
        remote = environ.get("REMOTE_ADDR") or "?"
        if remote in self.trusted_proxies and environ.get("HTTP_X_REAL_IP"):
            return environ["HTTP_X_REAL_IP"]
        return remote

    def counted(self, environ):
        """Whom a limit is for: the address, with IPv6 the network it is in (ddb9b934)."""
        return fediverse.network_of(self.address(environ))

    def authenticate(self, environ):
        header = environ.get("HTTP_AUTHORIZATION", "")
        if not header.startswith("Bearer "):
            raise HttpError(401, "nicht angemeldet")
        me = self.store.device_for_token(header[7:])
        if me is None:
            if not self.auth_failures.hit(self.counted(environ)):
                raise HttpError(429, "zu viele Versuche")
            raise HttpError(401, "nicht angemeldet")
        return me

    @staticmethod
    def body(environ, method):
        if method not in ("POST", "PUT"):
            return {}
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY:
            raise HttpError(413, "zu groß")
        raw = environ["lichat.body"] = environ["wsgi.input"].read(length) if length else b""
        try:
            data = json.loads(raw or b"{}")
        except (ValueError, RecursionError):          # the latter up to Python 3.12: thousands of brackets
            raise HttpError(400, "kein JSON")
        if not isinstance(data, dict):
            raise HttpError(400, "kein JSON-Objekt")
        return data

    # Handlers ------------------------------------------------------------------------------------

    def check_identity(self, identity):
        if not isinstance(identity, str) or not 16 <= len(identity) <= MAX_IDENTITY:
            raise HttpError(400, "Schlüssel fehlt")
        unb64(identity, MAX_IDENTITY)
        return identity

    def register(self, environ, body, me):
        if not self.register_limit.hit(self.counted(environ)):
            raise HttpError(429, "zu viele Versuche")
        username = str(body.get("username", ""))
        if not USERNAME.fullmatch(username):
            raise HttpError(400, "Benutzername: 2–32 Zeichen a–z, 0–9, . _ -")
        identity = self.check_identity(body.get("identity"))
        inviter = self.store.inviter(str(body.get("invite", "")))
        try:
            device, token = self.store.register(str(body.get("invite", "")), username, identity)
        except KeyError:
            if self.store.expired_invite(body.get("invite", "")):
                raise HttpError(403, "Diese Einladung ist abgelaufen. Bitte um eine neue.", {"grund": "abgelaufen"})
            raise HttpError(403, "Diese Einladung gilt nicht. Vielleicht ist sie schon benutzt, beendet oder nicht ganz richtig abgetippt. Bitte um eine neue.")
        except ValueError:
            # ebc3d629: free alternatives – only reached with a valid invitation and under the register limit (10/h)
            raise HttpError(409, "Benutzername vergeben", {"vorschlaege": self.store.free_names(
                name_candidates(username, str(body.get("vorname", "")), str(body.get("nachname", ""))))})
        answer = {"device": device, "token": token}
        if inviter:
            answer["von"] = inviter          # the new person lands in the conversation with whoever invited them
        return answer

    def user(self, environ, body, me, name):
        devices = self.store.devices(name)
        if not devices:
            raise HttpError(404, "unbekannt")
        ready = self.store.ready_for_others(name) if self.others else ()
        return {"username": name, "devices": [{**d, "verbund": True} if d["device"] in ready else d for d in devices]}

    def device_list(self, environ, body, me, name):
        start = urllib.parse.parse_qs(environ.get("QUERY_STRING", "")).get("ab", ["1"])[0]
        if not re.fullmatch(r"[0-9]{1,6}", start):
            raise HttpError(400, "ab: Nummer")
        entries, last = self.store.device_list(name, int(start))
        return {"eintraege": [b64(e) for e in entries], "letzter": last}

    def device_list_next(self, environ, body, me):
        if not self.list_limit.hit(me[1]):
            raise HttpError(429, "zu viele Änderungen")
        entries = body.get("eintraege")
        if not isinstance(entries, list) or not 1 <= len(entries) <= 200:
            raise HttpError(400, "eintraege fehlt")
        try:
            return {"letzter": self.store.device_list_next(me[1], [unb64(e, MAX_LIST_ENTRY) for e in entries])}
        except LookupError:
            raise HttpError(409, "Dort steht schon ein anderer Eintrag")
        except ValueError:
            raise HttpError(400, "kein Eintrag einer Geräteliste")

    def new_device(self, environ, body, me):
        """Back from a backup: the asking device is the old one."""
        identity = self.check_identity(body.get("identity"))
        self.room_today(me[1])
        done = self.store.replace_device(me[1], me[0], identity)
        if done is None:
            raise HttpError(409, TOO_MANY_DEVICES)
        self.new_devices.hit(me[1])
        device, token = done
        return {"device": device, "token": token}

    def room_today(self, name):
        if self.new_devices.full(name):
            raise HttpError(429, "Heute sind schon 10 Geräte dazugekommen. Versuche es morgen wieder.")

    def room_to_link(self, name):
        if not self.store.device_room(name):
            raise HttpError(409, TOO_MANY_DEVICES)
        self.room_today(name)

    def remove_own_device(self, environ, body, me, device):
        if device == me[0]:
            raise HttpError(400, "Dieses Gerät meldet sich mit DELETE /v1/devices/me ab")
        if not self.store.remove_own_device(me[1], device):
            raise HttpError(404, "kein Gerät von dir")
        if self.bridge:
            self.bridge.device_gone(me[1])
        return {"ok": True}

    # Linking, in the order of the steps (6c9e0340). An app from before it never falls back to the unconfirmed way.

    @staticmethod
    def hex64(body, field):
        value = body.get(field)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise HttpError(400, f"{field} fehlt")
        return value

    @staticmethod
    def link_due(done):
        if not done:
            raise HttpError(409, "Kopplung abgelaufen oder nicht an der Reihe – bitte neu beginnen")
        return {"ok": True}

    def link_open(self, environ, body, me):
        if "nachweis" not in body:
            raise HttpError(426, LINK_OLD)
        if not self.link_limit.hit(self.counted(environ)):
            raise HttpError(429, "zu viele Versuche")
        return {"code": self.store.link_open(self.hex64(body, "nachweis")), "gueltig": 600, "fassung": 2}

    def link_accept(self, environ, body, me):
        if body.get("fassung") != 2:
            raise HttpError(426, LINK_OLD)
        self.room_to_link(me[1])               # said here, where a device can be signed out
        if not self.store.link_accept(str(body.get("code", "")), me[1], me[0]):
            if not self.link_failures.hit(me[0]):
                raise HttpError(429, "zu viele falsche Codes – bitte später")
            raise HttpError(404, "Code unbekannt, abgelaufen oder schon benutzt")
        return {"ok": True}

    def link_commit(self, environ, body, me, code):
        return self.link_due(self.store.link_commit(code, self.hex64(body, "geheimnis"), self.hex64(body, "festlegung")))

    def link_nonce(self, environ, body, me, code):
        return self.link_due(self.store.link_nonce(code, me[0], self.hex64(body, "zufall")))

    def link_key(self, environ, body, me, code):
        return self.link_due(self.store.link_key(code, self.hex64(body, "geheimnis"), self.check_identity(body.get("identity")),
                                                 self.hex64(body, "salz")))

    def link_confirm(self, environ, body, me, code):
        self.room_to_link(me[1])
        done = self.link_due(self.store.link_confirm(code, me[0], self.check_identity(body.get("identity"))))
        self.new_devices.hit(me[1])
        return done

    def link_reject(self, environ, body, me, code):
        return {"ok": self.store.link_reject(code, me[0])}

    def link_state(self, environ, body, me, code):
        state = self.store.link_state(code)
        if state is None:
            raise HttpError(404, "Code unbekannt, abgelaufen oder abgelehnt")
        return {"fassung": 2, **state}

    def link_finish(self, environ, body, me, code):
        if "geheimnis" not in body:
            raise HttpError(426, LINK_OLD)
        done = self.store.link_finish(code, self.hex64(body, "geheimnis"))
        if done is None:
            raise HttpError(409, "Noch nicht bestätigt oder schon benutzt")
        return {"device": done[0], "token": done[1], "username": done[2]}

    def remove_me(self, environ, body, me):
        self.store.remove_device(me[0])
        if self.bridge:
            self.bridge.device_gone(me[1])
        return {"ok": True}

    def remove_account(self, environ, body, me):
        """For good, for all devices. The name says it once more: an app that asks by mistake has not got it there."""
        if body.get("name") != me[1]:
            raise HttpError(400, "Name fehlt")
        if self.bridge:
            self.bridge.leave(me[1])           # while it is known whose profile it is
        else:
            fediverse.forget_profile(self.store, me[1])
        self.store.remove_account(me[1])
        return {"ok": True}

    def upload_key_packages(self, environ, body, me):
        packages = body.get("key_packages")
        if not isinstance(packages, list) or not packages:
            raise HttpError(400, "key_packages fehlt")
        blobs = [unb64(p, MAX_BLOB) for p in packages]
        try:
            return {"count": self.store.add_key_packages(me[0], blobs, body.get("ersetzen") is True, body.get("ganz") is True)}
        except ValueError:
            raise HttpError(409, "zu viele Key-Packages")

    def upload_last_resort(self, environ, body, me):
        self.store.set_last_resort(me[0], unb64(body.get("key_package"), MAX_BLOB), body.get("ganz") is True)
        return {"ok": True}

    def claim_key_packages(self, environ, body, me, name):
        if not self.store.devices(name):
            raise HttpError(404, "unbekannt")
        if not (self.own_claims.hit(me[0]) if name == me[1] else self.claim_limit.hit((me[0], name))):
            raise HttpError(429, "zu viele Abrufe")
        return self.claimed(name, body)

    def claimed(self, name, body, whole=False):
        return {"key_packages": [{"device": p["device"], "key_package": b64(p["key_package"]), "last_resort": p.get("last_resort", False)}
                                 for p in self.store.claim_key_packages(name, str(body.get("device") or "") or None, whole or body.get("ganz") is True)]}

    # Order of group changes (5f2fec5e): the server says whose change is first, never what it is or who is in the group.

    def turn_epoch(self, body, me):
        if not self.turn_limit.hit(me[0]):
            raise HttpError(429, "zu viele Änderungen")
        epoch = body.get("epoche")
        if not isinstance(epoch, int) or isinstance(epoch, bool) or not 0 <= epoch < 2 ** 53:
            raise HttpError(400, "Epoche ungültig")
        return epoch, self.hex64(body, "zugang")

    def take_turn(self, environ, body, me, name):
        epoch, access = self.turn_epoch(body, me)
        try:
            first = self.store.take_turn(name, epoch, access, self.hex64(body, "naechster"), unb64(body.get("aenderung"), MAX_BLOB))
        except PermissionError:
            raise HttpError(403, "nicht aus diesem Stand")
        return {"dran": first is None, "aenderung": b64(first) if first is not None else None}

    def turn_taken(self, environ, body, me, name):
        change = self.store.turn_taken(name, *self.turn_epoch(body, me))
        return {"aenderung": b64(change) if change is not None else None}

    def send(self, environ, body, me):
        if not self.send_limit.hit(me[0]):
            raise HttpError(429, "zu viele Nachrichten", {"warten": self.send_limit.wait(me[0])})
        to, away = body.get("to"), body.get("fern") or []
        if not isinstance(to, list) or not (to or away) or len(to) > 1000 or not all(
                isinstance(d, str) and DEVICE.fullmatch(d) for d in to):
            raise HttpError(400, "Empfänger fehlen")
        blob = unb64(body.get("blob"), MAX_BLOB)
        away, to = self.check_away(away) if away else [], sorted(set(to))
        copies = len(to) + sum(len(part["to"]) for part in away)
        wait = self.send_budget.take(me[1], copies, copies * len(blob))
        if wait:
            raise HttpError(429, "zu viele Nachrichten", {"warten": wait})
        known, unknown, full = self.store.deliver(to, blob)
        self.doorbell.ring(known)
        answer = {"delivered": known, "unknown": unknown, "full": full}
        return {**answer, **self.send_away(me[1], away, blob, answer)} if away else answer

    # Other servers (verbund.py, 8cfc426b). My people's side: their app asks here, this server asks there – and does not say for whom.

    def about(self, environ, body, me):
        answer = {"adresse": self.behind_names, "status": STATUS_VERSION, "anhang": {"groesse": self.store.pieces.limits.one, "stueck": stuecke.PIECE_BYTES}}
        if self.others:
            answer |= {"schluessel": self.others.public_key, "verbund": verbund.VERSION}
        if self.bridge:
            answer["fediverse"] = fediverse.VERSION
        return answer

    def relay_access(self, environ, body, me):
        """What a call needs to use the relay (TURN, use-auth-secret): a name that says until when, and nothing about who. Both sides of
        the call use it; the caller sends it along end to end encrypted."""
        if not self.relay:
            raise HttpError(404, "keine Weiterleitung eingerichtet")
        if not self.relay_limit.hit(me[1]):
            raise HttpError(429, "zu viele Anrufe")
        # The same name for a person for some hours: the relay counts its places by name.
        until = (int(self.clock()) // RELAY_S + 2) * RELAY_S
        name = f"{until}:{hmac.new(self.relay_secret.encode(), f'{me[1]}:{until}'.encode(), hashlib.sha256).hexdigest()[:16]}"
        return {"server": self.relay, "name": name, "wort": base64.b64encode(hmac.new(self.relay_secret.encode(), name.encode(), hashlib.sha1).digest()).decode()}

    def my_bridge(self, what, limit=None):
        """What an app asks of the bridge. What goes wrong has a fixed word: {"error", "grund"}."""
        def handler(environ, body, me):
            try:
                if not self.bridge:
                    raise fediverse.Trouble("bruecke_aus")
                if limit and not limit.hit(me[1]):
                    raise fediverse.Trouble("zu_viele", warten=int(limit.window))
                return what(self.bridge, me, body)
            except fediverse.Trouble as error:
                raise HttpError(error.status, error.text, {"grund": error.reason, **error.more})
        return handler

    def shown(self, what):
        def handler(environ, body, me, **more):
            try:
                return what(self.bridge, environ, **more)
            except fediverse.NotTaken as error:
                raise HttpError(error.status, "unbekannt")
        return handler

    def from_fediverse(self, environ, body, me, mark):
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = -1
        if not 0 < length <= fediverse.MAX_IN:
            raise HttpError(413 if length > 0 else 400, "nicht angenommen")
        raw = environ["wsgi.input"].read(length)
        names = {"host": "HTTP_HOST", "content-type": "CONTENT_TYPE", "content-length": "CONTENT_LENGTH"}
        query = environ.get("QUERY_STRING", "")
        path = environ.get("PATH_INFO", "") + (f"?{query}" if query else "")
        try:
            return self.bridge.take(mark, path, lambda name: environ.get(names.get(name) or "HTTP_" + name.upper().replace("-", "_")), raw, self.address(environ))
        except fediverse.NotTaken as error:
            raise HttpError(error.status, "nicht angenommen")

    def set_delivery_key(self, environ, body, me):
        """{schluessel: sha256 of it, statt?: sha256 of the one before, ersetzen?: whatever there is} → {ok}; 409: another one of my
        devices was quicker"""
        if not self.list_limit.hit(me[1]):
            raise HttpError(429, "zu viele Änderungen")
        if not self.store.set_delivery_key(me[1], self.hex64(body, "schluessel"), self.hex64(body, "statt") if body.get("statt") else None,
                                           body.get("ersetzen") is True):
            raise HttpError(409, "Es gibt schon einen anderen Zustellschlüssel")
        return {"ok": True}

    def need_others(self, address):
        if not self.others:
            raise HttpError(403, "Dieser Server ist nicht mit anderen verbunden")
        if not self.others.talks_to(address):
            raise HttpError(403, "Mit diesem Server ist dein Server nicht verbunden")

    def ask(self, me, address, what, body):
        return self.said(address, lambda: self.others.ask(me[1], address, what, body))

    @staticmethod
    def said(address, job):
        """[job] asks another server; what goes wrong there, in words for the app."""
        try:
            return job()
        except verbund.Busy:
            raise HttpError(503, "Es laufen gerade viele Anfragen an andere Server. Versuch es gleich noch einmal")
        except verbund.Odd:
            raise HttpError(502, f"Der Server {address} hat unverständlich geantwortet")
        except verbund.Unreachable:
            raise HttpError(502, f"Der Server {address} ist gerade nicht erreichbar")
        except verbund.Refused as error:
            raise HttpError(error.status if error.status in (403, 404, 409, 410) else 502, f"Der Server {address} hat abgelehnt")
        except verbund.Stranger:
            raise HttpError(403, f"Die Verbindung zu {address} ist nicht sicher und deshalb gesperrt")

    @staticmethod
    def whole_name(body):
        name, _, address = str(body.get("name", "")).partition("@")
        if not USERNAME.fullmatch(name) or not verbund.is_address(address):
            raise HttpError(400, "Name mit Adresse fehlt")
        return name, address

    def ask_elsewhere(self, environ, body, me, what):
        """What this server answers about its own people – about somebody elsewhere: {name: "erika@b.example", schluessel, …}."""
        name, address = self.whole_name(body)
        self.need_others(address)
        if not self.asking_limit.hit(me[0]):
            raise HttpError(429, "zu viele Abrufe")
        question = {"name": name, "schluessel": self.hex64(body, "schluessel")}
        if what == "schluesselpakete" and DEVICE.fullmatch(str(body.get("device", ""))):
            question["device"] = body["device"]
        if what == "geraeteliste":
            question["ab"] = body["ab"] if isinstance(body.get("ab"), int) and 0 < body["ab"] < 10 ** 6 else 1
        return self.ask(me, address, what, question)

    def request_elsewhere(self, environ, body, me, what):
        name, address = self.whole_name(body)
        self.need_others(address)
        if what == "anfrageschluessel":
            if not self.asking_limit.hit(me[0]):
                raise HttpError(429, "zu viele Abrufe")
            return self.ask(me, address, what, {"name": name})
        packet = self.request_packet(body)
        if not self.my_requests.hit(me[1]):
            raise HttpError(429, "Heute sind keine weiteren Anfragen möglich")
        return self.ask(me, address, what, {"name": name, "paket": packet, "wer": self.others.who(f"anfrage/{name}@{address}", me[1])})

    @staticmethod
    def request_packet(body):
        packet = unb64(body.get("paket"), REQUEST_BYTES)
        if len(packet) != REQUEST_BYTES:
            raise HttpError(400, "Anfrage ungültig")
        return b64(packet)

    def request_from(self, address, body, what):
        """Whether there is somebody of that name here, and whether they want requests: the answer is the same, and as quick."""
        name = str(body.get("name", ""))
        if not USERNAME.fullmatch(name):
            raise HttpError(400, "Name fehlt")
        if what == "anfrageschluessel":
            found = self.store.request_key(name)
            nobody = self.others.nobody(name)
            return {"schluessel": found[0] if found else nobody}
        packet, who = unb64(self.request_packet(body), REQUEST_BYTES), self.hex64(body, "wer")
        if not self.their_requests.hit(address):
            raise HttpError(429, "zu viele Anfragen")
        self.come_in("anfrage", name, address, who, packet)
        return {"ok": True}

    def come_in(self, kind, name, address, who, packet):
        """On the disk before „ok“, whatever happens next (323e61fa) – and looked at after it, else the time told who is here."""
        if not self.store.come_in(kind, name, address, who, packet):
            raise HttpError(503, "gerade ist zu viel los")
        self.sort_in()

    def sort_in(self):
        """What came in goes where it belongs, one after the other, beside the answers."""
        with self.sorting:
            if self.is_sorting or not self.store.come_in_next():
                return
            self.is_sorting = True

        def run():
            failed = set()
            while True:
                with self.sorting:
                    row = None
                    try:
                        row = self.store.come_in_next(failed)
                    finally:
                        if not row:
                            self.is_sorting = False
                if not row:
                    return
                number, kind, name, address, who, packet = row
                try:
                    if kind == "anfrage":
                        self.store.keep_request(name, address, who, packet)
                    else:
                        self.ring_for_join(name, self.store.keep_join(name, address, who, packet))
                    self.store.come_in_done(number)
                except Exception as error:          # it stays, and is tried again with the next one or within the hour
                    failed.add(number)
                    print(f"Fehler: Eingang – {type(error).__name__}", file=sys.stderr, flush=True)
        threading.Thread(target=run, daemon=True).start()

    def set_requests(self, environ, body, me):
        key = unb64(body.get("schluessel"), 32)
        if len(key) != 32 or not isinstance(body.get("offen"), bool):
            raise HttpError(400, "Schlüssel fehlt")
        if not self.list_limit.hit(me[1]):
            raise HttpError(429, "zu viele Änderungen")
        if not self.store.set_request_key(me[1], b64(key), body["offen"], body.get("ersetzen") is True):
            raise HttpError(409, "Es gibt schon einen anderen Schlüssel für Anfragen")
        return {"ok": True}

    def requests(self, environ, body, me):
        key, wanted = self.store.request_key(me[1]) or (None, True)
        return {"schluessel": key, "offen": wanted, "gesperrt": self.store.request_blocks(me[1]), "anfragen": [{**r, "paket": b64(r["paket"])} for r in self.store.requests(me[1])]}

    def requests_of_server(self, environ, body, me):
        address, block = body.get("adresse"), body.get("sperren")
        if not verbund.is_address(address) or block not in (None, True, False):
            raise HttpError(400, "Adresse fehlt")
        if not self.list_limit.hit(me[1]):
            raise HttpError(429, "zu viele Änderungen")
        if not self.store.requests_from(me[1], address, block):
            raise HttpError(409, "Du hast schon zu viele Server gesperrt")
        return {"ok": True}

    def answer_request(self, environ, body, me, request):
        if not self.store.answer_request(me[1], request):
            raise HttpError(404, "Anfrage nicht mehr da")
        return {"ok": True}

    # Joining a group by its link (docs/GRUPPEN.md, 34cf8ab6)

    @functools.cached_property
    def joining_secret(self):
        return hmac.new(self.store.server_key(), b"beitritte", hashlib.sha256).digest()

    def set_joins(self, environ, body, me):
        if not isinstance(body.get("offen"), bool):
            raise HttpError(400, "offen fehlt")
        if not self.list_limit.hit(me[1]):
            raise HttpError(429, "zu viele Änderungen")
        self.store.set_joins(me[1], body["offen"])
        return {"ok": True}

    def joins(self, environ, body, me):
        return {"offen": self.store.joins_wanted(me[1]), "bitten": [{**r, "paket": b64(r["paket"])} for r in self.store.joins(me[1])]}

    def answer_join(self, environ, body, me, request):
        if not self.store.answer_join(me[1], request):
            raise HttpError(404, "Bitte nicht mehr da")
        return {"ok": True}

    def join_from_here(self, body, me, whom):
        """→ (packet, who asks): apart for each time somebody asks, and nobody sees from it who wants into the same group."""
        packet, once = self.request_packet(body), str(body.get("zu", ""))
        if not re.fullmatch(r"[0-9a-f]{16}", once):
            raise HttpError(400, "zu fehlt")
        if not self.my_joins.hit(me[1]):
            raise HttpError(429, "Heute sind keine weiteren Bitten um Aufnahme möglich")
        return packet, hmac.new(self.joining_secret, f"{whom}\n{once}\n{me[1]}".encode(), hashlib.sha256).hexdigest()

    def join_here(self, environ, body, me):
        name = str(body.get("name", ""))
        if not USERNAME.fullmatch(name):
            raise HttpError(400, "Name fehlt")
        packet, who = self.join_from_here(body, me, name)
        kept = self.store.keep_join(name, "", who, unb64(packet, REQUEST_BYTES))
        if kept == "voll":               # that there is somebody of that name everybody signed in here can see anyway
            raise HttpError(429, "Dort warten gerade zu viele auf eine Antwort. Versuch es morgen noch einmal")
        self.ring_for_join(name, kept)
        return {"ok": True}

    def join_elsewhere(self, environ, body, me):
        name, address = self.whole_name(body)
        self.need_others(address)
        packet, who = self.join_from_here(body, me, f"{name}@{address}")
        return self.ask(me, address, "beitritt", {"name": name, "paket": packet, "wer": who})

    def join_from(self, address, body):
        """The same answer, and as quick, whether there is such a person, a link that holds, or a free place."""
        name = str(body.get("name", ""))
        if not USERNAME.fullmatch(name):
            raise HttpError(400, "Name fehlt")
        packet, who = unb64(self.request_packet(body), REQUEST_BYTES), self.hex64(body, "wer")
        if not self.joins_to.hit((address, name)):
            raise HttpError(429, "zu viele Bitten")
        self.come_in("beitritt", name, address, who, packet)
        return {"ok": True}

    def ring_for_join(self, name, kept):
        """Whoever waits for messages hears of it at once."""
        if kept == "neu":
            self.doorbell.ring([d["device"] for d in self.store.devices(name)])

    def attachment_elsewhere(self, environ, body, me, attachment, seen):
        """An attachment stays on the server of whoever sent it; this one passes it through when it is opened and keeps nothing.
        ?adresse=…; /gesehen: somebody here opened a one-time picture."""
        address = urllib.parse.parse_qs(environ.get("QUERY_STRING", "")).get("adresse", [""])[0]
        self.need_others(address)
        if not self.loading_limit.hit(me[0]):
            raise HttpError(429, "zu viele Abrufe")
        question = {"id": attachment, "wer": self.others.who(f"{address}/{attachment}", me[1])}
        if seen:
            return self.ask(me, address, "gesehen", question)
        asked = environ.get("HTTP_RANGE", "")
        if asked:                      # an older server does not know it and sends all of it, at most 100 MB
            question["teil"] = asked[:60]
        return self.said(address, lambda: self.others.attachment(me[1], address, question, max(ATTACHMENT_BYTES, self.store.pieces.limits.one) if asked else ATTACHMENT_BYTES))

    def attachment_for_others(self, address, body, seen):
        attachment, who = str(body.get("id", "")), f"{self.hex64(body, 'wer')}@{address}"
        if not re.fullmatch(r"[0-9a-f]{32}", attachment):
            raise HttpError(400, "Anhang fehlt")
        return self.seen_once(None, None, (None, who), attachment) if seen else self.get_attachment(None, body, (None, who), attachment)

    def turn_elsewhere(self, environ, body, me, name, again):
        address = str(body.get("adresse", ""))
        try:
            self.need_others(address)
        except HttpError as error:
            raise HttpError(503, error.message)            # not a no from the list itself: the app must not go on without it
        epoch, access = self.turn_epoch(body, me)
        question = {"liste": name, "epoche": epoch, "zugang": access}
        if not again:
            question |= {"naechster": self.hex64(body, "naechster"), "aenderung": b64(unb64(body.get("aenderung"), MAX_BLOB))}
        try:
            return self.ask(me, address, "nachholen" if again else "ordnung", question)
        except HttpError as error:
            if error.status == 403 and "gesperrt" in error.message:
                raise HttpError(503, error.message)
            raise

    def check_away(self, away):
        if not isinstance(away, list) or len(away) > 100 or not all(isinstance(a, dict) for a in away):
            raise HttpError(400, "Empfänger fehlen")
        once, seen = [], set()                     # each device there gets it once
        for part in away:
            self.hex64(part, "schluessel")
            to = part.get("to")
            if not isinstance(to, list) or not 0 < len(to) <= 100 or not all(isinstance(d, str) and DEVICE.fullmatch(d) for d in to):
                raise HttpError(400, "Empfänger fehlen")
            where = str(part.get("adresse", ""))
            new = sorted({d for d in to if (where, d) not in seen})
            seen |= {(where, d) for d in new}
            if new:
                once.append({**part, "to": new})
        return once

    def send_away(self, person, away, blob, answer):
        """[away]: [{adresse, schluessel, to}]. What does not get there within a moment waits here: „wartet“ names those servers."""
        marks, closed, new = {}, [], {}
        for part in away:
            devices = sorted(set(part["to"]))
            if not self.others or not self.others.talks_to(str(part.get("adresse", ""))):
                closed += [f"{d}@{part.get('adresse')}" for d in devices]       # the others get it all the same
                continue
            if part["adresse"] not in new and not self.store.other_server(part["adresse"]):
                # Never heard of: whoever writes with somebody has asked there before. A few all the same – not any number of them.
                new[part["adresse"]] = self.new_addresses.hit(person)
            mark, over = self.others.outbox.put(part["adresse"], part["schluessel"], devices, blob, person) if new.get(part["adresse"], True) else (None, devices)
            if mark:
                marks[mark] = (part["adresse"], devices)
            answer["full"] = answer["full"] + [f"{d}@{part['adresse']}" for d in over]
        if not marks:
            return {"full": answer["full"], "wartet": [], "abgelehnt": closed}
        # A server that is off does not make every message to a group slow for whoever writes it. Is there nobody else, one try is worth it.
        unlikely = {m for m, (address, _) in marks.items() if self.others.outbox.troubled(address)}
        if len(unlikely) == len(marks) and not answer["delivered"]:
            unlikely = set()
        for address in {a for a, _ in marks.values()}:
            self.others.outbox.go(address, person)
        results = self.others.outbox.results(list(marks), AWAY_S, unlikely)
        more = {"wartet": sorted({marks[m][0] for m in marks if m not in results}), "abgelehnt": closed}
        for mark, said in results.items():
            address, devices = marks[mark]
            if said.get("abgelehnt"):
                more["abgelehnt"] += [f"{d}@{address}" for d in devices]
            answer["unknown"] = answer["unknown"] + [f"{d}@{address}" for d in devices if d in (said.get("unknown") or [])]
            over = said.get("voll") or []             # not even kept here
            answer["full"] = answer["full"] + [f"{d}@{address}" for d in over]
            if set(said.get("full") or []) - set(over):                      # for them it waits here until there is room
                more["wartet"] = sorted({*more["wartet"], address})
        return {"unknown": answer["unknown"], "full": answer["full"], **more}

    # … and the other servers' side: signed by one of them. A person is only there for who has their delivery key.

    def from_elsewhere(self, environ, body, me, what):
        if not self.others:
            raise HttpError(404, "unbekannt")

        def new_server():
            if not self.new_servers.hit(self.counted(environ)) or not self.any_new_server.hit(""):
                raise HttpError(429, "zu viele neue Server")
        try:
            address = self.others.who_asks(environ, environ["lichat.body"], new_server)
        except (verbund.Stranger, verbund.Refused):
            raise HttpError(403, "nicht angenommen")
        except verbund.Unreachable:
            raise HttpError(503, "deine Adresse ist gerade nicht erreichbar")
        self.others.outbox.awake(address)
        if not self.others_limit.hit(address):
            raise HttpError(429, "zu viel auf einmal")
        if what == "zustellen":
            return self.delivered_from(address, body)
        if what in ("ordnung", "nachholen"):
            return self.turn_for_others(address, body, what == "nachholen")
        if what in ("anhang", "gesehen"):
            return self.attachment_for_others(address, body, what == "gesehen")
        if what in ("anfrageschluessel", "anfrage"):
            return self.request_from(address, body, what)
        if what == "beitritt":
            return self.join_from(address, body)
        name = str(body.get("name", ""))
        if self.store.opened_by(self.hex64(body, "schluessel")) != name or not name:
            raise HttpError(404, "unbekannt")
        if what == "geraete":
            return {"devices": self.store.devices(name)}
        if what == "geraeteliste":
            start = body.get("ab") if isinstance(body.get("ab"), int) and not isinstance(body.get("ab"), bool) else 1
            entries, last = self.store.device_list(name, max(1, min(start, 10 ** 6)))
            return {"eintraege": [b64(e) for e in entries], "letzter": last}
        if not self.others_claims.hit(address) or not self.claim_limit.hit((address, name)):
            raise HttpError(429, "zu viele Abrufe")
        return self.claimed(name, body, whole=True)

    def delivered_from(self, address, body):
        packets = body.get("pakete")
        if not isinstance(packets, list) or not 0 < len(packets) <= verbund.BATCH:
            raise HttpError(400, "pakete fehlen")
        answers = []
        for packet in packets:
            to = packet.get("to") if isinstance(packet, dict) else None
            if not isinstance(to, list) or not 0 < len(to) <= 100 or not all(isinstance(d, str) and DEVICE.fullmatch(d) for d in to) \
                    or not re.fullmatch(r"[0-9a-f]{32}", str(packet.get("kennung", ""))):
                raise HttpError(400, "Paket ungültig")
            blob = unb64(packet.get("blob"), MAX_BLOB)
            name = self.store.opened_by(self.hex64(packet, "schluessel"))
            if name is None:
                answers.append({"abgelehnt": True})
                continue
            answer, ring = self.store.deliver_from(address, packet["kennung"], name, sorted(set(to)), blob)
            self.doorbell.ring(ring)
            answers.append(answer)
        return {"pakete": answers}

    def turn_for_others(self, address, body, again):
        if not self.others_turns.hit(address):
            raise HttpError(429, "zu viele Änderungen")
        name = self.hex64(body, "liste")
        me = (f"@{address}",)            # turn_epoch counts per device, here per server
        return self.turn_taken(None, body, me, name) if again else self.take_turn(None, body, me, name)

    def mailbox(self, environ, body, me):
        query = urllib.parse.parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True)
        try:
            wait = min(max(int(query.get("warten", ["0"])[0]), 0), MAX_WAIT)
        except ValueError:
            raise HttpError(400, "warten: Sekunden")
        marks = {"anfragen": lambda: self.store.requests_mark(me[1]) if self.others else None, "beitritte": lambda: self.store.joins_mark(me[1])}
        seen = self.doorbell.count(me[0])      # before looking: a delivery in between is not missed
        found = self.store.fetch(me[0])
        if wait and any(k in query and query[k][0] != (mark() or "") for k, mark in marks.items()):
            wait = 0                           # came between two waits: its ring is counted in [seen] already
        crowded = False
        if not found and wait:
            rang = self.doorbell.wait(me[0], seen, wait, me[1])
            crowded = rang is None
            if crowded and "pause" not in query:
                # An app that does not know "pause" asks again at once after an answer; after an error it leaves 2 s at least (up to 1.0.72 not more:
                # it looks without waiting first, that works, and it begins at 2 s again).
                raise HttpError(503, "gerade warten zu viele Geräte")
            if rang:
                found = self.store.fetch(me[0])
        asked, joining = (mark() for mark in marks.values())
        return {"messages": [{"id": m["id"], "blob": b64(m["blob"]), "received": m["received"], **({"art": m["art"]} if m["art"] else {})} for m in found], "zeit": int(self.store.clock()), **({"pause": WAITING_PAUSE_S} if crowded else {}), **({"anfragen": asked} if asked else {}), **({"beitritte": joining} if joining else {})}

    def put_attachment(self, environ, body, me):
        try:
            size = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            size = 0
        if size <= 0:
            raise HttpError(400, "Anhang leer")
        if size > min(ATTACHMENT_BYTES, self.store.pieces.limits.one):
            raise HttpError(413, "Anhang zu groß (höchstens 100 MB)" if size > ATTACHMENT_BYTES else self.too_large())
        if not self.send_limit.hit(me[0]):
            raise HttpError(429, "zu viele Anhänge")
        status = urllib.parse.parse_qs(environ.get("QUERY_STRING", "")).get("status") == ["1"]          # 7fb41993: gone after a day
        if status and size > STATUS_BYTES:
            raise HttpError(413, "Der Status ist zu groß")
        try:
            attachment = self.store.keep_attachment(me[0], environ["wsgi.input"], size, me[1] if status else None)
        except ValueError as error:
            if str(error) == "Status":
                raise HttpError(413, "Du hast schon zu viele laufende Status. Lösche einen oder warte, bis einer abläuft")
            raise self.no_room(error)
        except EOFError:
            raise HttpError(400, "Anhang unvollständig")
        people = urllib.parse.parse_qs(environ.get("QUERY_STRING", "")).get("einmal", [""])[0]
        if people:
            self.store.keep_once(attachment, max(1, min(1000, int(people) if people.isdigit() else 1)))
        return {"id": attachment, "zeit": int(self.store.clock())}

    def too_large(self):
        return f"Dieser Server nimmt Anhänge bis {megabytes(self.store.pieces.limits.one)}."

    def no_room(self, error):
        return {"groesse": lambda: HttpError(413, self.too_large()),
                "kontingent": lambda: HttpError(413, "Speicher für Anhänge voll – ältere verschwinden nach 30 Tagen"),
                "offen": lambda: HttpError(429, "Es sind schon zu viele Anhänge unterwegs. Warte, bis einer fertig ist."),
                "platte": lambda: HttpError(507, "Auf dem Server ist gerade nicht genug Platz für diesen Anhang.")}[error.why]()

    def begin_pieces(self, environ, body, me):
        size, people = body.get("groesse"), body.get("einmal", 0)
        if type(size) is not int or size <= 0 or type(people) is not int or not 0 <= people <= 1000:
            raise HttpError(400, "groesse fehlt")
        if not self.send_limit.hit(me[0]):
            raise HttpError(429, "zu viele Anhänge")
        try:
            return {"id": self.store.pieces.begin(me[0], size, people), "stueck": stuecke.PIECE_BYTES, "da": 0}
        except stuecke.NoRoom as error:
            raise self.no_room(error)

    def put_piece(self, environ, body, me, attachment):
        start, length = urllib.parse.parse_qs(environ.get("QUERY_STRING", "")).get("ab", [""])[0], environ.get("CONTENT_LENGTH") or ""
        if not re.fullmatch(r"[0-9]{1,15}", start) or not re.fullmatch(r"[0-9]{1,15}", length) or not int(length):
            raise HttpError(400, "ab fehlt")
        if int(length) > stuecke.PIECE_BYTES:
            raise HttpError(413, "Stück zu groß")
        try:
            return {"id": attachment, "da": self.store.pieces.add(me[0], attachment, int(start), environ["wsgi.input"], int(length))}
        except (KeyError, FileNotFoundError):
            raise HttpError(404, "Dieser Anhang ist hier nicht begonnen")
        except stuecke.Elsewhere as error:
            raise HttpError(409, "Es geht an anderer Stelle weiter", {"da": error.there})
        except EOFError as error:
            raise HttpError(400, "Stück unvollständig", {"da": error.args[0]})

    def how_far(self, environ, body, me, attachment):
        there = self.store.pieces.there(me[0], attachment)
        if there is None:
            raise HttpError(404, "Dieser Anhang ist hier nicht begonnen")
        return {"id": attachment, "da": there}

    def drop_attachment(self, environ, body, me, attachment):
        """One of my own, at once. The same answer when it is not there or not mine."""
        self.store.drop_attachment(me[1], attachment)
        return {"ok": True}

    def get_attachment(self, environ, body, me, attachment):
        found = self.store.attachment(attachment)
        if found is None:
            raise HttpError(404, "Anhang nicht mehr da")
        if self.store.once_seen_by(attachment, me[1]):
            raise HttpError(410, "Schon angesehen")
        path, size = found
        asked = part_of(environ.get("HTTP_RANGE") if environ else body.get("teil"), size)
        if asked is None and size > ATTACHMENT_BYTES:          # an older app would take all of it into memory
            raise HttpError(426, "Dieser Anhang ist größer als 100 MB. Bitte aktualisiere LiChat, dann lässt er sich öffnen.")
        return Raw(path, size, asked)

    def seen_once(self, environ, body, me, attachment):
        if not self.store.seen_once(attachment, me[1]):
            raise HttpError(404, "Kein Einmal-Bild")
        return {}

    def reachable(self):
        """An invitation says where this server is. Without that setting there is none – never a guess that leads to somebody else's."""
        if not self.public:
            raise HttpError(503, "Dieser Server kennt seine eigene Adresse nicht. Der Betreiber muss sie bei LICHAT_OEFFENTLICH eintragen, dann gehen Einladungen.")

    def inviting(self, environ, body, me):
        who, run_by = self.store.who_invites(), self.store.operators()
        answer = {"wer": who, "darf": who == "alle" or me[1] in run_by, "betreiber": run_by, "ich": me[1] in run_by}
        if answer["ich"]:
            answer["offen"] = self.store.invites_of_others()
        return answer

    def set_inviting(self, environ, body, me):
        if me[1] not in self.store.operators():
            raise HttpError(403, "Das kann nur der Betreiber dieses Servers ändern.", {"grund": "betreiber"})
        if body.get("wer") not in ("alle", "betreiber"):
            raise HttpError(400, "wer: alle oder betreiber")
        return {"beendet": self.store.set_who_invites(body["wer"])}

    def new_invite(self, environ, body, me):
        """Someone already here invites someone new (Olaf 10.10.): the QR code carries server and code, the new person
        only types their name. At most 5 open per person, valid for 7 days – the register limit stays as it is."""
        if not self.store.may_invite(me[1]):
            raise HttpError(403, "Auf diesem Server lädt nur der Betreiber ein.", {"grund": "betreiber"})
        self.reachable()
        note = f"von:{me[1]}"
        if self.store.open_invites(note) >= 5:
            raise HttpError(429, "Höchstens 5 offene Einladungen – eine davon muss erst genutzt werden oder ablaufen")
        if body.get("ton") is True:      # played as sound (327fac86): everybody in the room hears it – ten minutes, and I see who came
            code = self.store.create_invite(note, days=600 / 86400, watch=True)
            return {"code": code, "link": f"{self.public}/e/{code}", "gueltig": 600}
        code = self.store.create_invite(note, days=7)
        return {"code": code, "link": f"{self.public}/e/{code}", "gueltig": 7 * 86400}

    def invite_state(self, environ, body, me, code):
        name = self.store.invite_used_by(code, f"von:{me[1]}")
        if name is None:
            raise HttpError(404, "Einladung unbekannt")
        return {"angemeldet": name} if name else {}

    def new_pin(self, environ, body, me):
        return {"pin": self.store.create_pin(me[1]), "gueltig": 600}

    def redeem_pin(self, environ, body, me):
        username = self.store.redeem_pin(str(body.get("pin", "")))
        if username is None:
            if not self.pin_failures.hit(me[0]):
                raise HttpError(429, "zu viele falsche PINs – bitte später")
            raise HttpError(404, "PIN unbekannt oder abgelaufen")
        return {"username": username}

    def invite_page(self, environ, body, me, code):
        """The invitation as a page (QR, link, code). Says nothing about whether the code is valid – no oracle."""
        import html
        from urllib.parse import quote
        from .qrcodegen import QrCode
        self.reachable()
        code = invite_key(code)
        link = f"{self.public}/e/{code}"
        app = f"lichat://einladung?server={quote(self.public, safe='')}&code={code}"
        qr = QrCode.encode_text(link, QrCode.Ecc.MEDIUM)
        cells = "".join(f'<rect x="{x + 4}" y="{y + 4}" width="1" height="1"/>' for y in range(qr.get_size()) for x in range(qr.get_size()) if qr.get_module(x, y))
        size = qr.get_size() + 8
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="240" height="240" shape-rendering="crispEdges">'
               f'<rect width="100%" height="100%" fill="#fff"/><g fill="#000">{cells}</g></svg>')
        import base64 as b
        image = "data:image/svg+xml;base64," + b.b64encode(svg.encode()).decode()
        return Page(f"""{HEAD.format(title="Einladung zu LiChat")}<h1>Einladung zu LiChat</h1><p>Ende-zu-Ende verschlüsselt, ohne Telefonnummer.</p>
<p><a class="b" href="{html.escape(app)}">In LiChat öffnen</a></p>
{GET_IT}<p>Oder mit LiChat scannen:</p><img alt="QR-Code der Einladung" src="{image}">
<p>Zum Abtippen: <code>{html.escape(code)}</code>Server: {html.escape(self.public)}</p></body></html>""")

    def group_page(self, environ, body, me):
        """A link into a group: the same page for all – the browser does not send what is behind „#“."""
        return Page(HEAD.format(title="Einladung in eine Gruppe") + f"""<h1>Einladung in eine Gruppe</h1><p id="was">In LiChat siehst du, welche Gruppe es ist und wer einlädt.</p>
<p><a class="b" id="auf" href="lichat://gruppe">In LiChat öffnen</a></p>
{GET_IT}<p>Du brauchst dafür LiChat und ein Konto. Hast du noch keines, bitte die Person, die dir den Link geschickt hat, um eine Einladung.</p>
<noscript><p>Kopiere den ganzen Link und füge ihn in LiChat unter „Neue Nachricht“ ein.</p></noscript>
<script>{GROUP_SCRIPT}</script></body></html>""", GROUP_SCRIPT)

    def ack(self, environ, body, me):
        ids = body.get("ids")
        if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
            raise HttpError(400, "ids fehlen")
        self.store.acknowledge(me[0], ids)
        return {"ok": True}


class Page:
    def __init__(self, html, script=""):
        """[script]: the only one that runs there."""
        self.html, self.script = html, script


HEAD = """<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><title>{title}</title><style>
:root{{color-scheme:light dark;--text:#1d1d1f;--leise:#6e6e73;--grund:#fff;--link:#0066cc}}
@media (prefers-color-scheme:dark){{:root{{--text:#f5f5f7;--leise:#a1a1a6;--grund:#1c1c1e;--link:#4da3ff}}}}
body{{font:17px/1.4 -apple-system,Inter,system-ui,sans-serif;text-align:center;max-width:34em;margin:40px auto;padding:0 16px;color:var(--text);background:var(--grund)}}
a{{color:var(--link)}} img{{border-radius:12px}}
a.b{{display:inline-block;background:#0071e3;color:#fff;padding:12px 22px;border-radius:12px;text-decoration:none;font-weight:600}}
code{{display:block;font-size:22px;letter-spacing:2px;white-space:nowrap;color:var(--text);margin:4px 0 12px}} p{{color:var(--leise)}}</style></head><body>
"""
GET_IT = """<p>Noch kein LiChat? <a href="https://lisoftware.de/lichat/" target="_blank" rel="noopener noreferrer">Hier herunterladen</a><br>
Danach kommst du auf diese Seite zurück und tippst auf „In LiChat öffnen“.</p>
"""
# What is behind „#“ stays in the browser: only this script reads it, and hands it to LiChat.
GROUP_SCRIPT = """const d=location.hash.slice(1),a=document.getElementById("auf");
if(/^[A-Za-z0-9_-]{100,3000}$/.test(d))a.href="lichat://gruppe?d="+d;
else{a.remove();document.getElementById("was").textContent="Der Link ist nicht vollständig. Lass ihn dir noch einmal schicken."}"""


def megabytes(size):
    return f"{size / 1024 ** 3:.1f} GB".replace(".0 ", " ").replace(".", ",") if size >= 1024 ** 3 else f"{max(1, size // 1024 ** 2)} MB"


def part_of(asked, size):
    """„bytes=100-“, „bytes=100-199“ → (from, up to) in a file of [size] bytes; None: all of it was asked for."""
    match = re.fullmatch(r"bytes=([0-9]{1,15})-([0-9]{0,15})", asked.strip()) if isinstance(asked, str) else None
    if not match:
        return None
    start, end = int(match[1]), min(int(match[2]) + 1 if match[2] else size, size)
    if start >= end:
        raise HttpError(416, "Dort ist nichts mehr")
    return start, end


class Raw:
    """A file answered as bytes, read in pieces, or [part] of it: (from, up to)."""

    def __init__(self, path, size, part=None):
        self.start, end = part or (0, size)
        self.path, self.size, self.range = path, end - self.start, f"bytes {self.start}-{end - 1}/{size}" if part else None

    def __iter__(self):
        left = self.size
        with open(self.path, "rb") as f:
            f.seek(self.start)
            while left and (chunk := f.read(min(1 << 18, left))):
                left -= len(chunk)
                yield chunk


def create_app(data_dir=None, **kwargs):
    return App(data_dir, **kwargs)
