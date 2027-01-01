"""LiChat with one's own Mastodon account (3f187e40, docs/MASTODON-SCHNITTSTELLE.md) – the twin of Masto.kt. No LiChat server takes part, and
this knows nothing of Account.

  * only `visibility: direct` is shown and sent; everything else the provider answers is dropped
  * the key goes to the computer of the sign-in and to its stream, never through a redirect, never into an address or a log
  * a message is known by the provider's number (masto_id), never by its text
  * what came in is somebody else's: every field is checked, whatever does not fit is dropped without a word
"""

import base64
import datetime
import email.utils
import functools
import hashlib
import http.client
import http.server
import json
import os
import re
import secrets
import shutil
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .account import LiChatError, cleaned, seal_file, unreachable, write_private
from .fedi import ALT_MAX, HINT_MAX, LINKS_MAX, TEXT_IN_MAX, URL_MAX, _web
from .fremdtext import line, plain, shown_name
from .masto_bilder import NotReady, Pictures, loadable, size_of

LOCKED = "Dein Schlüsselbund gibt den Schlüssel zu deinem bisherigen Verlauf gerade nicht her, vielleicht ist er gesperrt. Entsperre ihn und melde dich noch einmal an."

NET = "mastodon"
FOLDER = "mastodon"
KEY_MAGIC, CHATS_MAGIC = b"LICHATM1", b"LICHATM2"
SCOPES = "read:statuses read:search read:notifications write:statuses write:conversations write:notifications write:blocks write:media"
ANSWER_MAX, TIMEOUT = 4 << 20, 20
LOGIN_S, PENDING_S = 600, 3600
SAME_KEY_S = 3600              # as long as the provider knows an Idempotency-Key again
CATCH_UP_S = 900
SEEN_S, HIDDEN_S = 15, 120     # asking, where there is no stream
STREAM_QUIET_S = 60            # Mastodon says something every 15 s
FIRST_PAGES, PAGES = 5, 10
HOST = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")
NAME = re.compile(r"[a-z0-9_]+(?:[a-z0-9_.-]*[a-z0-9_])?")
NUMBER = re.compile(r"[A-Za-z0-9]{1,64}")
MENTION = re.compile(r"(?<![=/\w])@([a-z0-9_]+(?:[a-z0-9_.-]+[a-z0-9_]+)?)(?:@([\w.-]*\w))?", re.I)
LEADING = re.compile(r"@([a-z0-9_]+(?:[a-z0-9_.-]*[a-z0-9_])?)(?:@([\w.-]*\w))?(?=\s|$)\s*", re.I)
WEB = re.compile(r"https?://\S+")

SAID = {
    "adresse": "Das ist keine Mastodon-Adresse. Sie sieht so aus: @erika@mastodon.example",
    "kein_mastodon": "Unter dieser Adresse antwortet kein Mastodon. Prüf die Schreibweise.",
    "nicht_erreichbar": "Dein Anbieter ist gerade nicht erreichbar.",
    "abgelehnt": "Dein Anbieter hat das abgelehnt.",
    "nicht_erlaubt": "Du hast LiChat den Zugriff nicht erlaubt. Du kannst es jederzeit noch einmal versuchen.",
    "nicht_fertig": "Die Anmeldung ist noch nicht fertig.",
    "nicht_privat": "Dein Server hat diese Nachricht nicht als private angenommen. LiChat hat sie gleich gelöscht, sie war aber möglicherweise öffentlich zu sehen.",
    "zu_oft": "Das waren gerade sehr viele Anfragen. Warte ein paar Minuten.",
    "abgemeldet": "Dein Anbieter kennt diese Anmeldung nicht mehr. Melde dich neu an.",
    "unbekannt": "Diese Person gibt es dort nicht.",
    "niemand": "Dein Mastodon-Server kennt dort niemanden mehr. Es ist nichts angekommen.",
    "recht_fehlt": "LiChat darf bei deinem Anbieter noch keine Bilder hochladen. Melde dich unter „Mastodon-Konto …“ ab und wieder an.",
    "gesperrt": "Du hast diese Person blockiert.",
    "anfrage": "Nimm zuerst die Anfrage an.",
}
DONE = "Fertig. In LiChat geht es weiter, dieses Fenster kannst du schließen."
DENIED = "Die Anmeldung wurde abgelehnt. Du kannst dieses Fenster schließen."


def no(grund, text=None, status=0, warten=0):
    error = LiChatError(text or SAID[grund], status=status)
    error.grund, error.warten = grund, warten
    return error


def base_of(server):
    """Always https on the usual port; the tests put their own computer here."""
    return "https://" + server


# --------------------------------------------------------------------------------------------------------- the web

class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


class _OnlyHttps(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, newurl) if newurl.startswith("https://") else None


_direct, _following = urllib.request.build_opener(_Stay), urllib.request.build_opener(_OnlyHttps)


def _ask(method, url, token=None, body=None, form=None, headers=None, follow=False, raw=None):
    """→ (answer, headers). One answer of at most 4 MB. LiChatError with .status when it said no."""
    data = raw[1] if raw else json.dumps(body).encode() if body is not None else urllib.parse.urlencode(form).encode() if form is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={"Accept": "application/json", "User-Agent": "LiChat", **(headers or {})})
    if data is not None:
        request.add_header("Content-Type", raw[0] if raw else "application/json" if body is not None else "application/x-www-form-urlencoded")
    if token:
        request.add_unredirected_header("Authorization", "Bearer " + token)
    try:
        with (_following if follow and not token else _direct).open(request, timeout=TIMEOUT) as answer:
            raw, told = answer.read(ANSWER_MAX + 1), answer.headers
    except urllib.error.HTTPError as error:
        with error:
            wait = _reset(error.headers) if error.code == 429 else 0
        grund = ("zu_oft" if error.code == 429 else "abgemeldet" if error.code == 401 else "unbekannt" if error.code in (404, 410)
                 else "nicht_erreichbar" if error.code >= 500 else "abgelehnt")
        raise no(grund, status=error.code, warten=wait) from None
    except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
        said = unreachable(error)
        said.grund = "nicht_erreichbar"
        raise said from None
    if len(raw) > ANSWER_MAX:
        raise no("abgelehnt")
    try:
        return cleaned(json.loads(raw or b"{}")), told
    except (ValueError, RecursionError):
        raise no("kein_mastodon") from None


def _reset(headers):
    """Seconds until the provider answers again: at least a minute, at most an hour."""
    try:
        until = datetime.datetime.fromisoformat(headers.get("X-RateLimit-Reset") or "").timestamp() - time.time()
    except (ValueError, TypeError):
        until = 0
    return int(min(max(until, 60), 3600))


# ------------------------------------------------------------------------------------------- what the provider tells

def address_of(acct, domain):
    acct = str(acct).lower()
    whole = acct if "@" in acct else f"{acct}@{domain}"
    name, _, host = whole.partition("@")
    if not (NAME.fullmatch(name) and HOST.fullmatch(host)):
        raise ValueError("Adresse")
    return whole


def _number(value):
    if not (isinstance(value, str) and NUMBER.fullmatch(value)):
        raise ValueError("Nummer")
    return value


def _later(one, other):
    """Does one post number stand behind the other? Snowflakes and ULIDs alike."""
    return (len(one), one) > (len(other or ""), other or "")


def _order(message):
    """By time; the provider tells whole posts per second, so its number decides within one. What has none yet comes last."""
    number = message.get("masto_id")
    return message["at"], number is None, len(number or ""), number or ""


def _seconds(value):
    return int(datetime.datetime.fromisoformat(value).timestamp())


def _person(account, domain):
    address = address_of(account["acct"], domain)
    return {"id": _number(account["id"]), "adresse": address, "name": shown_name(account.get("display_name") or "")}


def without_circle(text, circle):
    """Mentions in front fall away when they mean somebody in the conversation (me too): a bare name, or the whole address."""
    circle = {a.lower() for a in circle} | {a.lower().partition("@")[0] for a in circle}
    while (found := LEADING.match(text)) and (f"{found[1]}@{found[2]}" if found[2] else found[1]).lower() in circle:
        text = text[found.end():]
    return text


def strangers(text, circle, me):
    """Mentions the message would also go to: whoever is not in the circle. A bare name means somebody at my own provider."""
    home, known, out = me.partition("@")[2], {a.lower() for a in (*circle, me)}, []
    for found in MENTION.finditer(text):
        if f"{found[1]}@{found[2] or home}".lower() not in known and found[0].lower() not in [o.lower() for o in out]:
            out.append(found[0])
    return out


def room_for(text, most, per_link, to):
    """Letters still free; the addresses in front count."""
    return most - sum(len(a) + 2 for a in to) - len(WEB.sub("x" * per_link, text))


def circle_id(number, server, others):
    return "masto:" + hashlib.sha256(f"{number}@{server}\n{','.join(sorted(others))}".encode()).hexdigest()[:16]


def mid_of(server, number):
    return hashlib.sha256(f"{server}\n{number}".encode()).hexdigest()[:16]


def read_status(status, number, server, domain):
    """A post as the provider tells it → {"cid", "teilnehmer", "nachricht", "bezug"}, or None: not private, only to me, or broken. [number]: mine."""
    try:
        if status["visibility"] != "direct":
            return None
        by = _person(status["account"], domain)
        people = {p["id"]: p for p in [*(_person(m, domain) for m in status["mentions"]), by]}
        mine = by["id"] == number
        me = people.pop(number, None)
        if not isinstance(status["mentions"], list):
            return None
        if not people:
            return None
        there = _number(status["id"])
        circle = [p["adresse"] for p in people.values()] + ([me["adresse"]] if me else [])
        text = without_circle(plain(status.get("content") or ""), circle)
        message = {"mid": mid_of(server, there), "from": "masto:" + by["adresse"], "at": _seconds(status["created_at"]),
                   "text": text[:TEXT_IN_MAX], "netz": NET, "masto_id": there}
        if status.get("spoiler_text"):
            message["hinweis"] = line(status["spoiler_text"], HINT_MAX) or "Inhaltswarnung"
        if status.get("edited_at"):
            message["bearbeitet_am"] = _seconds(status["edited_at"])
        kinds = {"image": "bild", "gifv": "video", "video": "video", "audio": "ton"}
        links = []
        for a in (status.get("media_attachments") or [])[:LINKS_MAX]:
            url = next((u for u in (a.get("url"), a.get("remote_url")) if _web(u, URL_MAX)), None)
            if url:
                links.append({"art": kinds.get(a.get("type"), "datei"), "url": url, "alt": str(a.get("description") or "")[:ALT_MAX]})
                small = loadable(a) if a.get("type") == "image" else None
                if small and len(small) <= URL_MAX:                     # shown here; without „vorschau_url“ it is a link
                    links[-1].update({"id": _number(a["id"]), "vorschau_url": small}, **dict(zip(("breite", "hoehe"), size_of(a) or ())))
                    if status.get("sensitive") is True:
                        links[-1]["heikel"] = True
        page = status.get("url") if _web(status.get("url"), URL_MAX) else None
        links += [{"art": art, "url": page, "alt": ""} for art, there in (("umfrage", status.get("poll")), ("zitat", status.get("quote"))) if there and page]
        if links:
            message["anhaenge"] = links
        if mine:
            message["status"] = "gesendet"
        if page:
            message["seite"] = page
        about = status.get("in_reply_to_id")
        return {"cid": circle_id(number, server, people), "teilnehmer": sorted(people.values(), key=lambda p: p["id"]), "nachricht": message,
                "bezug": about if isinstance(about, str) and NUMBER.fullmatch(about) else None}
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return None


# ------------------------------------------------------------------------------------------------------ signing in

class Login:
    """One sign-in under way: the port that waits for the browser, and what only this computer knows. A new one ends the one before."""

    def __init__(self, folder, typed, server, name, keys):
        self.folder, self.typed, self.server, self.name, self.keys = folder, typed, server, name, keys
        self.state, self.secret = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        self.until, self.came, self.address = time.time() + LOGIN_S, threading.Event(), None
        login = self

        class Page(http.server.BaseHTTPRequestHandler):
            timeout = 10

            def do_GET(self):
                parts = urllib.parse.urlsplit(self.path)
                given = urllib.parse.parse_qs(parts.query)
                right = parts.path == "/" and secrets.compare_digest(given.get("state", [""])[0].encode(), login.state.encode()) and not login.came.is_set()
                words = (DENIED if given.get("error") else DONE) if right else "Hier gibt es nichts."
                page = (f'<!DOCTYPE html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>LiChat</title>'
                        f'<body style="font:1.2rem system-ui;max-width:28rem;margin:20vh auto;padding:0 1rem;text-align:center;color-scheme:light dark">{words}').encode()
                self.send_response(200 if right else 404)
                for header, value in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(page))), ("Referrer-Policy", "no-referrer"),
                                      ("Cache-Control", "no-store"), ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'"), ("Connection", "close")):
                    self.send_header(header, value)
                self.end_headers()
                self.wfile.write(page)
                if right:
                    login.address = login.back + self.path[1:]
                    login.came.set()

            def log_message(self, *_):
                pass                    # the code stands in the address
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
        self.httpd.daemon_threads = True
        self.back = f"http://127.0.0.1:{self.httpd.server_port}/"
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()

    def wait(self, stop=lambda: False):
        """→ the address the browser came back with, or None: stopped, or ten minutes over. Then the port is closed."""
        try:
            while not self.came.wait(0.2):
                if stop() or time.time() > self.until or self.httpd is None:
                    return None
            return self.address
        finally:
            self.cancel()

    def cancel(self):
        httpd, self.httpd = self.httpd, None
        if httpd:
            httpd.shutdown()
            httpd.server_close()


_logins = {}                           # folder → the sign-in under way


def _locked(method):
    @functools.wraps(method)
    def run(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)
    return run


class Masto(Pictures):
    """One Mastodon account on this device. Every call that goes to the provider belongs into a background thread."""

    # ------------------------------------------------------------------------------------------ before there is one

    @staticmethod
    def parse(text):
        """What somebody types → (server, name or "")."""
        text = str(text).strip().lower()
        if text.startswith("https://"):
            host, _, path = text[8:].partition("/")
            path = path.rstrip("/")
            name = path[1:] if path.startswith("@") else path
            right = path == "" or path.startswith("@") and NAME.fullmatch(name)
        else:
            name, at, host = text.removeprefix("@").rpartition("@")
            right = NAME.fullmatch(name) if at else not text.startswith("@")
        if not right or not HOST.fullmatch(host):
            raise no("adresse")
        return host, name

    @staticmethod
    def servers():
        """Suggestions shipped with LiChat: their addresses; nothing is asked for them."""
        for place in (Path(__file__).parent, Path(__file__).parents[2] / "shared/mastodon/vorschlaege"):
            try:
                return [s for s in json.loads((place / "mastodon-server.json").read_text()) if HOST.fullmatch(s)]
            except (OSError, ValueError):
                continue
        return []

    @staticmethod
    def _instance(server):
        told, _ = _ask("GET", base_of(server) + "/api/v2/instance")
        if not isinstance(told, dict) or not isinstance(told.get("domain"), str) or not HOST.fullmatch(told["domain"].lower()):
            raise no("kein_mastodon")
        return told

    @staticmethod
    def begin(folder, text, back=None, keys=None):
        """→ Login; its url is for the browser. The port is open before the app is registered: it stands in redirect_uris. [back]: only Android."""
        folder = Path(folder) / FOLDER
        server, name = Masto.parse(text)
        try:
            told = Masto._instance(server)
        except LiChatError as error:
            if error.grund == "zu_oft" or not name:
                raise no("kein_mastodon") if error.grund in ("unbekannt", "abgelehnt", "abgemeldet") else error
            other = Masto._elsewhere(server, name)
            if not other:
                raise no("kein_mastodon") if error.grund != "nicht_erreichbar" else error
            server, told = other, Masto._instance(other)
        Masto.cancel(folder.parent)
        login = Login(folder, str(text).strip(), server, name, keys)
        try:
            version = [int(n) for n in re.findall(r"\d+", str(told.get("version")).split("+")[0])[:2]]
            scopes = ("profile " if version >= [4, 3] else "read:accounts ") + SCOPES
            while True:
                try:
                    app, _ = _ask("POST", base_of(server) + "/api/v1/apps", body={"client_name": "LiChat", "redirect_uris": login.back, "scopes": scopes})
                    break
                except LiChatError as error:
                    if error.status != 422 or not scopes.startswith("profile "):
                        raise
                    scopes = "read:accounts " + SCOPES          # it says it is new, and still does not know „profile“
            login.client = {"client_id": str(app["client_id"]), "client_secret": str(app["client_secret"])}
        except (KeyError, TypeError):
            login.cancel()
            raise no("kein_mastodon") from None
        except LiChatError as error:
            login.cancel()
            raise no("zu_oft", "Bei diesem Anbieter haben sich gerade zu viele angemeldet. Versuch es in zehn Minuten noch einmal.") if error.grund == "zu_oft" else error
        login.instance = told
        login.url = base_of(server) + "/oauth/authorize?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": login.client["client_id"], "redirect_uri": login.back, "scope": scopes, "state": login.state,
            "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(login.secret.encode()).digest()).decode().rstrip("="), "code_challenge_method": "S256"})
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_private(folder / "anmeldung.json", json.dumps({"eingabe": login.typed, "seit": int(time.time())}).encode())
        _logins[str(folder)] = login
        return login

    @staticmethod
    def _elsewhere(server, name):
        """The address and the computer can be two: max@example.org on social.example.org."""
        try:
            told, _ = _ask("GET", base_of(server) + "/.well-known/webfinger?" + urllib.parse.urlencode({"resource": f"acct:{name}@{server}"}), follow=True)
            href = next(link["href"] for link in told["links"] if link.get("rel") == "self")
            host = urllib.parse.urlsplit(href)
            return host.netloc if host.scheme == "https" and HOST.fullmatch(host.netloc) and host.netloc != server else None
        except (LiChatError, KeyError, TypeError, ValueError, AttributeError, StopIteration):
            return None

    @staticmethod
    def cancel(folder):
        login = _logins.pop(str(Path(folder) / FOLDER), None)
        if login:
            login.cancel()

    @staticmethod
    def pending(folder):
        """What was typed for a sign-in begun less than an hour ago, or None. Its port is gone with LiChat."""
        file = Path(folder) / FOLDER / "anmeldung.json"
        try:
            begun = json.loads(file.read_text())
            if 0 <= time.time() - begun["seit"] < PENDING_S:
                return str(begun["eingabe"])
            file.unlink()
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    @staticmethod
    def finish(folder, address):
        """What the browser came back with → a Masto. Its [asks] is empty, or says why the person has to be asked before keep() or refuse():
        „anderer_name“ (not the one typed) or „anderes_konto“ (another one is on this device)."""
        login = _logins.pop(str(Path(folder) / FOLDER), None)
        given = urllib.parse.parse_qs(urllib.parse.urlsplit(address or "").query)
        if login is None or not secrets.compare_digest(given.get("state", [""])[0].encode(), login.state.encode()):
            raise no("nicht_erlaubt", SAID["nicht_fertig"])
        if given.get("error") or not given.get("code"):
            raise no("nicht_erlaubt" if given.get("error", [""])[0] == "access_denied" else "abgelehnt")
        base = base_of(login.server)
        told, _ = _ask("POST", base + "/oauth/token", form={**login.client, "grant_type": "authorization_code", "code": given["code"][0],
                                                            "redirect_uri": login.back, "code_verifier": login.secret})
        token = told.get("access_token") if isinstance(told, dict) else None
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
            raise no("abgelehnt")
        secret = {"token": token, **login.client}
        try:
            me, headers = _ask("GET", base + "/api/v1/accounts/verify_credentials", token)
            domain = login.instance["domain"].lower()
            person = _person(me, domain)
        except (LiChatError, KeyError, ValueError, TypeError) as error:
            Masto._give_back(login.server, secret)
            raise error if isinstance(error, LiChatError) else no("kein_mastodon") from None
        try:
            now = int(email.utils.parsedate_to_datetime(headers.get("Date")).timestamp())       # the provider's clock dates the posts
        except (TypeError, ValueError):
            now = int(time.time())
        info = {"server": login.server, "domain": domain, "adresse": person["adresse"], "name": person["name"], "nummer": person["id"], "seit": now,
                **Masto._limits(login.instance)}
        if isinstance(told.get("expires_in"), int):
            info["ablauf"] = int(time.time()) + told["expires_in"]
        home = login.folder / hashlib.sha256(f"{person['id']}@{login.server}".encode()).hexdigest()[:16]
        others = [m for m in Masto.all(folder, login.keys) if m.folder != home]
        masto = Masto(home, login.keys, info, secret)
        masto.typed = login.typed
        masto.asks = ("anderes_konto" if others else "anderer_name" if login.name and login.name != person["adresse"].partition("@")[0] else "")
        masto._others = others
        if not masto.asks:
            masto.keep()
        return masto

    @staticmethod
    def _limits(told):
        def of(*path):
            value = told
            for step in path:
                value = value.get(step) if isinstance(value, dict) else None
            return value
        most, link, stream = of("configuration", "statuses", "max_characters"), of("configuration", "statuses", "characters_reserved_per_url"), of("configuration", "urls", "streaming")
        return {"laenge": most if type(most) is int and 0 < most < 1 << 20 else 500, "je_link": link if type(link) is int and 0 < link < 1000 else 23,
                "strom": stream if isinstance(stream, str) else "",
                **{key: value for key, value, limit in (("bilder", of("configuration", "statuses", "max_media_attachments"), LINKS_MAX), ("alt", of("configuration", "media_attachments", "description_limit"), ALT_MAX),
                                                        ("bild_groesse", of("configuration", "media_attachments", "image_size_limit"), 1 << 30)) if type(value) is int and 0 < value for value in [min(value, limit)]}}

    @staticmethod
    def _give_back(server, secret):
        """The key back to the provider at once; → did it work?"""
        try:
            _ask("POST", base_of(server) + "/oauth/revoke", form=secret)
            return True
        except LiChatError:
            return False

    @staticmethod
    def all(folder, keys=None):
        """The accounts signed in on this device. One whose key is gone is not among them."""
        out = []
        for home in sorted((Path(folder) / FOLDER).glob("*/konto.json")):
            try:
                out.append(Masto(home.parent, keys))
            except (OSError, ValueError, KeyError, TypeError, LiChatError, InvalidTag):
                continue
        return out

    # ------------------------------------------------------------------------------------------ on this device

    def __init__(self, folder, keys=None, info=None, secret=None):
        self.folder, self.keys, self.lock = Path(folder), keys, threading.RLock()
        self.asks, self.typed, self.on_change, self.in_front = "", "", lambda news: None, lambda: True
        self._sending, self._held, self._pause, self._stream, self._wake = 0, [], 0, None, threading.Event()
        self._fetching, self._moved = threading.Lock(), False
        if info:
            self.info, self.secret, self.data = info, secret, None
            return
        self.info = json.loads((self.folder / "konto.json").read_text())
        self.key = self._key()
        if not self.key:
            raise LiChatError("Der Schlüssel zu deinem Mastodon-Konto fehlt auf diesem Gerät. Melde dich neu an.")
        self.secret, self.data = self._open("schluessel.bin", KEY_MAGIC, {}), self._open("gespraeche.bin", CHATS_MAGIC, self._empty())
        for m in (m for c in self.data["chats"].values() for m in c["messages"] if m.get("status") == "wartet"):
            m["status"] = "fehler"                    # LiChat ended while it went out
            m.pop("bilder_warten", None)

    @staticmethod
    def _empty():
        return {"chats": {}, "faeden": {}, "versteckt": {}, "gesperrt": {}, "zu_loeschen": [], "gelesen_offen": [], "erstes_mal": True}

    def _key(self, make=False):
        """In the keyring like LiChat's own, or – in tests – as a file beside it."""
        if self.keys:
            return self.keys.load(self.folder) or (self.keys.create(self.folder) if make else None)
        file = self.folder / "key"
        if make and not file.exists():
            write_private(file, os.urandom(32))
        return file.read_bytes() if file.exists() else None

    def _open(self, name, magic, empty):
        file = self.folder / name
        if not file.exists():
            return empty
        sealed = file.read_bytes()
        if not sealed.startswith(magic):
            raise LiChatError(f"{name} ist beschädigt")
        return json.loads(AESGCM(self.key).decrypt(sealed[8:20], sealed[20:], magic))

    def save(self):
        seal_file(self.folder / "gespraeche.bin", self.key, CHATS_MAGIC, self.data)

    def _save_info(self):
        write_private(self.folder / "konto.json", json.dumps(self.info, ensure_ascii=False).encode())

    def keep(self):
        """The sign-in counts. The same account again goes on with the same history; another one takes the place of the one before."""
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.keys and (self.folder / "konto.json").exists() and not self.keys.load(self.folder):
            self._lay_aside()
        self.key = self._key(make=True)
        try:
            self.data = self._open("gespraeche.bin", CHATS_MAGIC, self._empty())
        except (InvalidTag, ValueError, LiChatError):
            self.data = self._empty()
        try:
            self.info["seit"] = min(self.info["seit"], json.loads((self.folder / "konto.json").read_text())["seit"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        seal_file(self.folder / "schluessel.bin", self.key, KEY_MAGIC, self.secret)
        self.save()
        self._save_info()                  # last: it is what makes the folder an account
        (self.folder.parent / "anmeldung.json").unlink(missing_ok=True)
        for other in getattr(self, "_others", []):
            if not other.signed_out:
                self._give_back(other.server, other.secret)
            other._forget()
        self.asks, self._others = "", []

    def _lay_aside(self):
        """There is a history here, and no key for it. Is the keyring only locked, nothing is touched: a new key would take the old one's place.
        Is the key gone, the history makes room, but it is not deleted."""
        target = self.folder / time.strftime("beiseite %Y-%m-%d %H.%M.%S")
        try:
            self.keys.hand_on(self.folder, target)
        except Exception as error:
            raise LiChatError(LOCKED) from error
        target.mkdir(mode=0o700, exist_ok=True)
        for name in ("gespraeche.bin", "schluessel.bin", "konto.json"):          # the last one is what makes the folder an account
            if (self.folder / name).exists():
                os.replace(self.folder / name, target / name)

    def refuse(self):
        """„Nein, das bin ich nicht“: the key goes back at once, nothing is kept. → did the provider take it?"""
        return self._give_back(self.server, self.secret)

    def _forget(self):
        if self.keys:
            self.keys.delete(self.folder)
        shutil.rmtree(self.folder, ignore_errors=True)

    def leave(self, only_here=False):
        """Signs out: the key back to the provider, then everything of it off this device."""
        if not only_here and not self.signed_out and not self._give_back(self.server, self.secret):
            raise no("nicht_erreichbar", f"Dein Anbieter ist nicht erreichbar. Meldest du dich nur hier ab, bleibt LiChat dort eingetragen: auf {self.server} "
                                         "unter Einstellungen, Konto, Autorisierte Anwendungen kannst du den Zugriff selbst entziehen.")
        self.stop()
        with self.lock:
            self._forget()

    # ------------------------------------------------------------------------------------------ who and what

    me = property(lambda self: self.info["adresse"])
    username = property(lambda self: "masto:" + self.info["adresse"])       # what Account calls it: messages of mine are „from“ this
    server = property(lambda self: self.info["server"])
    signed_out = property(lambda self: bool(self.info.get("abgemeldet")) or time.time() > self.info.get("ablauf", 1 << 40))
    chats = property(lambda self: self.data["chats"])
    blocked = property(lambda self: sorted(self.data["gesperrt"]))
    not_private = property(lambda self: bool(self.data.get("nicht_privat")))

    @_locked
    def visible_chats(self):
        return {cid: chat for cid, chat in self.chats.items() if not chat.get("anfrage")}

    @property
    def requests(self):
        """The cids of those who wrote and are held back by the provider, the newest first."""
        with self.lock:
            asked = [(chat["messages"][-1]["at"] if chat["messages"] else 0, cid) for cid, chat in self.chats.items() if chat.get("anfrage")]
        return [cid for _, cid in sorted(asked, reverse=True)]

    def messages(self, cid):
        return self.chats[cid]["messages"]

    def find_message(self, cid, mid):
        return next((m for m in (self.chats.get(cid) or {"messages": []})["messages"] if m.get("mid") == mid), None)

    def members(self, cid):
        return [p["adresse"] for p in self.chats[cid]["teilnehmer"]]

    def title(self, cid):
        return ", ".join(p["name"] or p["adresse"] for p in self.chats[cid]["teilnehmer"])

    def display(self, who):
        """The name somebody gives themselves, else the address. Anybody can take any name: where it matters, the address stands beside it."""
        address = str(who).removeprefix("masto:")
        if address == self.me:
            return self.info.get("name") or self.me
        with self.lock:
            return next((p["name"] for chat in self.chats.values() for p in chat["teilnehmer"] if p["adresse"] == address and p["name"]), address)

    def unread(self, cid):
        chat = self.chats[cid]
        return max(sum(1 for m in chat["messages"] if m.get("neu")), 1 if chat.get("ungelesen") else 0)

    def first_unread(self, cid):
        return next(iter(self.unread_mids(cid)), None)

    def unread_mids(self, cid):
        return [m["mid"] for m in self.chats[cid]["messages"] if m.get("neu")]

    def link(self, cid, mid):
        """The post's page for „Im Browser öffnen“, or None."""
        return (self.find_message(cid, mid) or {}).get("seite")

    # What holds only on this device (the same names as in Account).

    @_locked
    def _setting(self, cid, key, value):
        if cid in self.chats and self.chats[cid].get(key) != value:
            self.chats[cid].pop(key, None)
            if value is not None:
                self.chats[cid][key] = value
            self.save()

    def draft(self, cid):
        return (self.chats.get(cid) or {}).get("entwurf", "")

    def set_draft(self, cid, text):
        self._setting(cid, "entwurf", text if text.strip() else None)

    def draft_reply(self, cid):
        return (self.chats.get(cid) or {}).get("entwurf_antwort")

    def set_draft_reply(self, cid, mid):
        self._setting(cid, "entwurf_antwort", mid or None)

    def has_draft(self, cid):
        return bool(self.draft(cid).strip() or self.draft_reply(cid) or self._place(self._draft_name(cid)).exists())

    def mute(self, cid, on):
        self._setting(cid, "stumm", True if on else None)

    def muted(self, cid):
        return bool(self.chats[cid].get("stumm"))

    def archive(self, cid, on):
        if on:
            self._setting(cid, "angeheftet", None)
        self._setting(cid, "archiviert", int(time.time()) if on else None)

    def archived(self, cid):
        return bool((self.chats.get(cid) or {}).get("archiviert"))

    def quiet(self, cid):
        return self.muted(cid) or self.archived(cid)

    def tone(self, cid):
        value = (self.chats.get(cid) or {}).get("ton")
        return value if isinstance(value, str) and value else None

    def set_tone(self, cid, tone):
        self._setting(cid, "ton", tone or None)

    def pin(self, cid, on):
        self._setting(cid, "angeheftet", int(time.time()) if on else None)

    def pinned(self):
        chats = self.visible_chats()
        return sorted((c for c, chat in chats.items() if chat.get("angeheftet") and not chat.get("archiviert")), key=lambda c: chats[c]["angeheftet"])

    def mark_unread(self, cid):
        self._setting(cid, "ungelesen", True)

    @_locked
    def delete_message(self, cid, mid):
        """Only here. It keeps its number, so the history does not bring it back."""
        message = self.find_message(cid, mid)
        if message:
            self._drop_pictures(message)
            message["geloescht"], message["text"] = int(time.time()), ""
            for key in ("hinweis", "anhaenge", "antwort", "neu", "seite"):
                message.pop(key, None)
            if not message.get("masto_id"):
                self.messages(cid).remove(message)
            self.save()

    @_locked
    def delete_chat(self, cid):
        """Only here: it is out of sight until something newer comes, and what was in it does not come back."""
        chat = self.chats.pop(cid, None)
        if chat:
            for m in chat["messages"]:
                self._drop_pictures(m)
            self.set_draft_photos(cid, [])
            last = self.data["versteckt"].get(cid, "")
            for number in [m.get("masto_id") or "" for m in chat["messages"]] + [f["letzte"] for f in self.data["faeden"].values() if f["cid"] == cid]:
                last = number if _later(number, last) else last
            self.data["versteckt"][cid] = last
            self.save()

    # ------------------------------------------------------------------------------------------ talking to the provider

    def _call(self, method, path, **how):
        if self.signed_out:
            raise no("abgemeldet")
        if time.time() < self._pause:
            raise no("zu_oft", warten=int(self._pause - time.time()) + 1)
        try:
            return _ask(method, base_of(self.server) + path, self.secret["token"], **how)
        except LiChatError as error:
            if error.grund == "zu_oft":
                self._pause = time.time() + error.warten
            if error.status == 401:
                if path != "/api/v1/accounts/verify_credentials":
                    self._call("GET", "/api/v1/accounts/verify_credentials")       # one 401 can be a mistake: only two are a sign-out
                    raise no("abgelehnt", status=401) from None
                with self.lock:
                    self.info["abgemeldet"] = True
                    self._save_info()
            raise

    def _read(self, status):
        return read_status(status, self.info["nummer"], self.server, self.info["domain"])

    def _chat(self, cid, people):
        """The conversation of this circle, made if there is none (under the lock)."""
        chat = self.chats.setdefault(cid, {"netz": NET, "name": "", "title": "", "roster": {}, "removed": NET, "teilnehmer": [], "messages": []})
        known = {p["id"]: p["name"] for other in (*self.chats.values(), chat) for p in other["teilnehmer"] if p["name"]}       # mentions carry no name
        chat["teilnehmer"] = [{**p, "name": p["name"] or known.get(p["id"], "")} for p in people]
        chat["name"] = chat["title"] = self.title(cid)
        chat["adresse"] = ", ".join(self.members(cid))
        return chat

    def _take(self, told, unread=False, quiet=False):
        """One post read by _read into its conversation (under the lock) → news. [unread]: it counts; [quiet]: no news of it."""
        cid, message = told["cid"], told["nachricht"]
        if not _later(message["masto_id"], self.data["versteckt"].get(cid, "")):
            return []
        mine = message["from"] == self.username
        old = next((m for m in (self.chats.get(cid) or {"messages": []})["messages"] if m.get("masto_id") == message["masto_id"]), None)
        if old is None and mine and self._sending:
            self._held.append(told)           # perhaps the one just going out: its answer will tell its number
            return []
        chat = self._chat(cid, told["teilnehmer"])
        if old is not None:
            changed = message.get("bearbeitet_am", 0) > old.get("bearbeitet_am", 0) and not old.get("zurueckgerufen") and not old.get("geloescht")
            if old.get("geloescht"):
                return []
            for key in ("text", "hinweis", "anhaenge", "bearbeitet_am", "seite") if changed else ("seite",):
                old.pop(key, None)
                if key in message:
                    old[key] = message[key]
            return [{"chat": cid, "edited": old["mid"], "from": old["from"]}] if changed and not quiet else []
        fresh = not mine and message["at"] >= self.info["seit"] and not self.data["erstes_mal"]
        quoted = self._quoted(chat, told["bezug"], message)
        if quoted:
            message["antwort"] = quoted
        if unread and not mine:
            message["neu"] = True
        chat["messages"].append(message)
        chat["messages"].sort(key=_order)
        if fresh:
            self._told_elsewhere(told)
        if quiet or not fresh or not unread or chat.get("anfrage"):
            return []
        return [{"chat": cid, "from": message["from"], "text": message.get("hinweis") or message["text"] or ("Foto" if message.get("anhaenge", [{}])[0].get("art") == "bild" else "Anhang"), "at": message["at"]}]

    @staticmethod
    def _quoted(chat, about, message):
        """Over there every answer refers to something: a quote of the line right above says nothing (as in fedi.py)."""
        before = [m for m in chat["messages"] if not m.get("system") and m["at"] <= message["at"]]
        told = next((m for m in before if about and m.get("masto_id") == about), None)
        if told is None or told is before[-1] or told.get("zurueckgerufen"):
            return None
        return {"mid": told["mid"], "from": told["from"], "text": (told.get("hinweis") or told["text"] or ("Foto" if told.get("anhaenge") else ""))[:120]}

    def _told_elsewhere(self, told):
        """Somebody left a person out, or took one in: the conversation goes on in another one, and the old one says so once."""
        for cid, chat in self.chats.items():
            if cid == told["cid"] or not told["bezug"] or not any(m.get("masto_id") == told["bezug"] for m in chat["messages"]):
                continue
            was, now = {p["id"]: p for p in chat["teilnehmer"]}, {p["id"]: p for p in told["teilnehmer"]}
            gone, came = [was[i] for i in was if i not in now], [now[i] for i in now if i not in was]
            names = " und ".join(self.display(p["adresse"]) for p in gone or came)
            how = f"ohne {names} geantwortet" if gone else f"mit {names} weitergeschrieben"
            self._system(chat, f"{self.display(told['nachricht']['from'])} hat {how}. Die Nachricht steht in einem eigenen Gespräch.")
            return

    @staticmethod
    def _system(chat, text):
        chat["messages"].append({"from": "", "system": True, "text": text, "at": int(time.time())})

    # ------------------------------------------------------------------------------------------ what is new

    def fetch(self):
        """Catches up: conversations, requests, and what was left undone → news like Account.fetch. One at a time."""
        with self._fetching:
            first = self.data["erstes_mal"]
            news = self._conversations(first)
            if first:
                with self.lock:
                    self.data["erstes_mal"] = False
                    self.save()
            news += self._requests(first)
            self._left_undone()
            return news

    def _conversations(self, first):
        news, before = [], None
        for _ in range(FIRST_PAGES if first else PAGES):
            told, headers = self._call("GET", "/api/v1/conversations?limit=40" + (f"&max_id={before}" if before else ""))
            changed = False
            for conversation in told if isinstance(told, list) else []:
                more = self._conversation(conversation, first)
                changed = changed or more is not None
                news += more or []
            before = self._next(headers)
            if not before or not changed:
                break
        return news

    @staticmethod
    def _next(headers):
        """Only the number out of the Link: the address stays ours."""
        found = re.search(r'<([^>]*)>\s*;\s*rel="?next"?', headers.get("Link") or "")
        number = urllib.parse.parse_qs(urllib.parse.urlsplit(found[1]).query).get("max_id", [""])[0] if found else ""
        return number if NUMBER.fullmatch(number) else None

    def _conversation(self, conversation, first=False, sure=False):
        """One thread of the list → news, or None when nothing changed in it. Mastodon tells only its last post; what came between is fetched."""
        try:
            thread, unread = _number(conversation["id"]), conversation.get("unread") is True
            last = self._read(conversation["last_status"]) if conversation.get("last_status") else None
        except (KeyError, TypeError, ValueError):
            return None
        if last is None:
            return None
        names = {}
        for account in conversation.get("accounts") if isinstance(conversation.get("accounts"), list) else []:
            try:
                names[_number(account["id"])] = shown_name(account.get("display_name") or "")
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
        for person in last["teilnehmer"]:
            person["name"] = person["name"] or names.get(person["id"], "")
        number, cid = last["nachricht"]["masto_id"], last["cid"]
        with self.lock:
            known = self.data["faeden"].get(thread)
            here = next((m for m in (self.chats.get(cid) or {"messages": []})["messages"] if m.get("masto_id") == number), None)
            edited = here is not None and not here.get("zurueckgerufen") and not here.get("geloescht") and here.get("bearbeitet_am", 0) < last["nachricht"].get("bearbeitet_am", 0)
            if known and not sure and not edited and (known["letzte"], known["ungelesen"]) == (number, unread):
                return None
        # What stands behind it is not in the list yet: taken now it would be old when the list tells it as unread (Michelle 28.12.).
        between = [] if first else [t for t in self._thread(number) if not _later(t["nachricht"]["masto_id"], number)]
        # The last one went out from here: writing made the thread read over there, but what came just before it was never seen.
        unseen = here is not None and here["from"] == self.username
        with self.lock:
            self._moved = True
            self.data["faeden"][thread] = {"cid": cid, "letzte": number, "ungelesen": unread}
            news = []
            for told in sorted((t for t in between if t["cid"] == cid), key=lambda t: t["nachricht"]["at"]):
                news += self._take(told, (unread or unseen) and told["nachricht"]["at"] >= self.info["seit"])
            news += self._take(last, unread)
            if cid in self.chats:
                if self.chats[cid].pop("anfrage", None):
                    news += [{"chat": None, "settings": True}]
                if not unseen and not any(f["ungelesen"] for f in self.data["faeden"].values() if f["cid"] == cid) and thread not in self.data["gelesen_offen"]:
                    for m in self.chats[cid]["messages"]:           # read somewhere else
                        m.pop("neu", None)
            self.save()
        return news

    def _thread(self, number):
        """The private posts around one, whatever circle they have."""
        try:
            told, _ = self._call("GET", f"/api/v1/statuses/{number}/context")
            posts = [*told["ancestors"], *told["descendants"]]
        except LiChatError as error:
            if error.grund != "unbekannt":
                raise
            return []
        except (KeyError, TypeError):
            return []
        return [t for t in map(self._read, posts) if t]

    def _requests(self, first):
        """Whom the provider holds back: not in the conversations, and nobody is told. Not everywhere (GoToSocial, before 4.3)."""
        if self.data.get("ohne_anfragen", 0) > time.time():
            return []
        try:
            told, _ = self._call("GET", "/api/v1/notifications/requests?limit=40")
        except LiChatError as error:
            if error.status not in (403, 404):
                raise
            self.data["ohne_anfragen"] = int(time.time()) + 86400
            return []
        news, there = [], set()
        with self.lock:
            for request in told if isinstance(told, list) else []:
                try:
                    number, last = _number(request["id"]), self._read(request["last_status"])
                except (KeyError, TypeError, ValueError):
                    continue
                if last is None or last["nachricht"]["from"] == self.username:
                    continue
                cid, known = last["cid"], self.chats.get(last["cid"])
                if any(p["adresse"] in self.data["gesperrt"] for p in last["teilnehmer"]):
                    continue
                if known and not known.get("anfrage"):
                    news += self._take(last, True)            # I have written there: it is no stranger
                    continue
                if not _later(last["nachricht"]["masto_id"], self.data["versteckt"].get(cid, "")):
                    continue
                there.add(cid)
                self._moved = self._moved or known is None
                self._chat(cid, last["teilnehmer"])["anfrage"] = number
                self._take(last, True, quiet=True)
                if known is None and not first and last["nachricht"]["at"] >= self.info["seit"]:
                    news.append({"chat": cid, "fedi_anfrage": True})
            for cid in [c for c, chat in self.chats.items() if chat.get("anfrage") and c not in there]:
                del self.chats[cid]                    # answered somewhere else
                self._moved = True
            self.save()
        return news

    def _left_undone(self):
        """What the provider did not take when it should: what must not be public goes first."""
        for number in list(self.data["zu_loeschen"]):
            self._delete(number)
        for thread in list(self.data["gelesen_offen"]):
            self._tell_read(thread)
        self.resend()

    def load(self, cid):
        """The history, when the conversation is opened: what is there, what was changed, what is gone → did anything change?"""
        with self.lock:
            threads = {f["letzte"] for f in self.data["faeden"].values() if f["cid"] == cid}
            before = json.dumps(self.chats[cid]["messages"], sort_keys=True)
        found, newer = [], set()                 # newer than the list: comes with fetch, which tells of it
        for number in sorted(threads, key=lambda n: (len(n), n), reverse=True)[:10]:
            around = self._thread(number)
            found += around
            newer |= {t["nachricht"]["masto_id"] for t in around if _later(t["nachricht"]["masto_id"], number)}
            last = self._post_at(number)
            found += [last] if last else []
        seen = {t["nachricht"]["masto_id"] for t in found}
        with self.lock:
            missing = [m["masto_id"] for m in self.chats.get(cid, {"messages": []})["messages"] if m.get("masto_id") and not m.get("zurueckgerufen") and m["masto_id"] not in seen]
        gone = [n for n in missing[-10:] if self._post_at(n) is False]
        with self.lock:
            if cid not in self.chats:
                return False
            here = {m.get("masto_id") for m in self.chats[cid]["messages"]}
            for told in sorted((t for t in found if t["cid"] == cid), key=lambda t: t["nachricht"]["at"]):
                if told["nachricht"]["masto_id"] in here or told["nachricht"]["masto_id"] not in newer:
                    self._take(told, quiet=True)
            for m in self.chats[cid]["messages"]:
                if m.get("masto_id") in gone:
                    self._called_back(m)
            changed = json.dumps(self.chats[cid]["messages"], sort_keys=True) != before
            if changed:
                self.save()
            return changed

    LOOK_MANY, LOOK_FEW = 20, 5
    _many = True              # one question for many posts: Mastodon from 4.3 on; found out anew whenever LiChat starts

    def look_over(self, cid):
        """While the conversation is before someone's eyes: what was changed or taken back in its last messages → did anything change? New ones
        come by themselves. Gone is only what the provider says is gone when asked for it alone."""
        with self.lock:
            chat = self.chats.get(cid)
            if not chat or chat.get("anfrage"):
                return False
            numbers = [m["masto_id"] for m in chat["messages"] if m.get("masto_id") and not m.get("zurueckgerufen") and not m.get("geloescht")][-self.LOOK_MANY:]
            before = json.dumps(chat["messages"], sort_keys=True)
        if not numbers:
            return False
        found = {}
        if self._many:
            try:
                answer, _ = self._call("GET", "/api/v1/statuses?" + urllib.parse.urlencode([("id[]", n) for n in numbers]))
            except LiChatError as error:
                if error.status not in (400, 404, 405, 422):
                    raise
                answer = None
            self._many = isinstance(answer, list)
            found = {told["nachricht"]["masto_id"]: told for told in map(self._read, answer or []) if told} if self._many else {}
        gone = set()
        for number in [n for n in numbers if n not in found][-self.LOOK_FEW:]:
            told = self._post_at(number)
            if told:
                found[number] = told
            elif told is False:
                gone.add(number)
        with self.lock:
            if cid not in self.chats:
                return False
            here = {m.get("masto_id") for m in self.chats[cid]["messages"]}
            for number, told in found.items():
                if number in here and told["cid"] == cid:
                    self._take(told, quiet=True)
            for m in self.chats[cid]["messages"]:
                if m.get("masto_id") in gone:
                    self._called_back(m)
            changed = json.dumps(self.chats[cid]["messages"], sort_keys=True) != before
            if changed:
                self.save()
            return changed

    def _post_at(self, number):
        """→ the post as _read tells it, False when it is gone, None when it is nothing for here."""
        try:
            return self._read(self._call("GET", f"/api/v1/statuses/{number}")[0])
        except LiChatError as error:
            if error.grund != "unbekannt":
                raise
            return False

    def _called_back(self, message):
        self._drop_pictures(message)
        message["zurueckgerufen"], message["text"] = int(time.time()), ""
        for key in ("hinweis", "anhaenge", "seite", "neu", "antwort"):
            message.pop(key, None)

    def read(self, cid):
        """It is on the screen: read here at once, then at the provider. The other side does not learn it."""
        with self.lock:
            chat = self.chats.get(cid)
            if not chat or chat.get("anfrage"):
                return
            threads = [n for n, f in self.data["faeden"].items() if f["cid"] == cid and f["ungelesen"]]
            if not threads and not self.unread(cid):
                return
            chat.pop("ungelesen", None)
            for m in chat["messages"]:
                m.pop("neu", None)
            for thread in threads:
                self.data["faeden"][thread]["ungelesen"] = False
            self.data["gelesen_offen"] = [*self.data["gelesen_offen"], *(t for t in threads if t not in self.data["gelesen_offen"])]
            self.save()
        for thread in threads:
            self._tell_read(thread)
    mark_read = read

    def _tell_read(self, thread):
        try:
            self._call("POST", f"/api/v1/conversations/{thread}/read")
        except LiChatError as error:
            if error.grund not in ("unbekannt", "abgelehnt"):
                return                         # the next fetch says it
        with self.lock:
            if thread in self.data["gelesen_offen"]:
                self.data["gelesen_offen"].remove(thread)
                self.save()

    # ------------------------------------------------------------------------------------------ people

    def search(self, address):
        """→ {"id", "adresse", "name"} of exactly this address; another hit does not count."""
        host, name = self.parse(address)
        if not name:
            raise no("adresse", "Hier fehlt der Name. Eine Adresse sieht so aus: @max@mastodon.example")
        whole = f"{name}@{host}"
        if whole == self.me:
            raise no("adresse", "Das ist deine eigene Adresse.")
        told, _ = self._call("GET", "/api/v2/search?" + urllib.parse.urlencode({"type": "accounts", "resolve": "true", "limit": 5, "q": "@" + whole}))
        for account in (told.get("accounts") if isinstance(told, dict) else None) or []:
            try:
                person = _person(account, self.info["domain"])
            except (KeyError, TypeError, ValueError):
                continue
            if person["adresse"] == whole:
                return person
        raise no("unbekannt")

    @_locked
    def start(self, people):
        people = sorted({p["id"]: {k: p[k] for k in ("id", "adresse", "name")} for p in people}.values(), key=lambda p: p["id"])
        if not people:
            raise no("adresse")
        cid = circle_id(self.info["nummer"], self.server, [p["id"] for p in people])
        self._chat(cid, people)
        self.save()
        return cid

    def accept(self, cid):
        self._call("POST", f"/api/v1/notifications/requests/{self.chats[cid]['anfrage']}/accept")
        self._setting(cid, "anfrage", None)

    def decline(self, cid):
        """They hear nothing of it."""
        self._call("POST", f"/api/v1/notifications/requests/{self.chats[cid]['anfrage']}/dismiss")
        self.delete_chat(cid)

    def block(self, address, on=True):
        """Holds in the whole Mastodon account, not only here."""
        address = str(address).removeprefix("masto:").lower()
        with self.lock:
            number = self.data["gesperrt"].get(address) or next((p["id"] for c in self.chats.values() for p in c["teilnehmer"] if p["adresse"] == address), None)
        number = number or self.search(address)["id"]
        self._call("POST", f"/api/v1/accounts/{number}/{'block' if on else 'unblock'}")
        with self.lock:
            if on:
                self.data["gesperrt"][address] = number
                for cid in [c for c, chat in self.chats.items() if chat.get("anfrage") and address in self.members(c)]:
                    del self.chats[cid]
            else:
                self.data["gesperrt"].pop(address, None)
            self.save()

    # ------------------------------------------------------------------------------------------ writing

    def room(self, cid, text):
        return room_for(text, self.info["laenge"], self.info["je_link"], self.members(cid))

    def strangers(self, cid, text):
        """Mentions of people who are not in the conversation: with one of them LiChat does not send."""
        return strangers(text, self.members(cid), self.me)

    def can_write(self, cid):
        chat = self.chats.get(cid)
        return bool(chat) and not (self.signed_out or self.not_private or chat.get("anfrage") or any(a in self.data["gesperrt"] for a in self.members(cid)))

    def _may(self, cid, text, alone=False):
        """The text as it goes out, or a LiChatError: everything is checked before anything leaves, also when editing. [alone]: a picture
        needs no words."""
        text = str(text).strip()
        if not text and not alone:
            raise LiChatError("Leere Nachricht")
        if self.signed_out:
            raise no("abgemeldet")
        if self.not_private:
            raise no("nicht_privat")
        if self.chats[cid].get("anfrage"):
            raise no("abgelehnt", SAID["anfrage"])
        if any(a in self.data["gesperrt"] for a in self.members(cid)):
            raise no("gesperrt")
        foreign = self.strangers(cid, text)
        if foreign:
            raise no("fremde_erwaehnung", f"Mit „{foreign[0]}“ ginge die Nachricht auch an diese Person. Nimm das @ weg.")
        over = -self.room(cid, text)
        if over > 0:
            raise no("zu_lang", f"Die Nachricht ist {over} Zeichen zu lang." if over > 1 else "Die Nachricht ist ein Zeichen zu lang.")
        return text

    def trust_again(self):
        """The person wants to go on sending although this server had not kept a message private."""
        with self.lock:
            self.data.pop("nicht_privat", None)
            self.save()

    def send(self, cid, text, reply_to=None, changed=None, pictures=()):
        """[pictures]: [(bytes, description)]"""
        laid = self._laid(pictures) if self._may(cid, text, bool(pictures)) or pictures else []
        with self.lock:
            text = self._may(cid, text, bool(laid))
            message = {"mid": secrets.token_hex(8), "from": self.username, "at": int(time.time()), "text": text, "netz": NET, "status": "wartet"}
            if laid:
                message["anhaenge"] = laid
            told = self.find_message(cid, reply_to) if reply_to else None
            if told and told.get("masto_id") and not told.get("zurueckgerufen"):
                message["antwort"] = {"mid": told["mid"], "from": told["from"], "text": (told.get("hinweis") or told["text"] or ("Foto" if told.get("anhaenge") else ""))[:120]}
            chat = self.chats[cid]
            chat["messages"].append(message)
            if text and chat.get("entwurf", "").strip() == text:
                chat.pop("entwurf")
                chat.pop("entwurf_antwort", None)
            self.save()
        if changed:
            changed()
        return self._post(cid, message["mid"])

    def _about(self, cid, message):
        """What it answers, else the last one there: without it each would be a conversation of its own at the provider."""
        told = self.find_message(cid, message["antwort"]["mid"]) if message.get("antwort") else None
        if not (told and told.get("masto_id") and not told.get("zurueckgerufen")):
            told = max((m for m in self.chats[cid]["messages"] if m.get("masto_id") and not m.get("zurueckgerufen")), key=lambda m: (m["at"], len(m["masto_id"]), m["masto_id"]), default=None)
        return told["masto_id"] if told else None

    def _myself(self, text):
        """My own number, if I mention myself: the provider would refuse the message otherwise."""
        home = self.info["domain"]
        return [self.info["nummer"]] if any(f"{m[1]}@{m[2] or home}".lower() == self.me for m in MENTION.finditer(text)) else []

    def _body(self, cid, text):
        return {"status": " ".join("@" + a for a in self.members(cid)) + " " + text, "visibility": "direct",
                "allowed_mentions": [p["id"] for p in self.chats[cid]["teilnehmer"]] + self._myself(text)}

    def _post(self, cid, mid):
        """One message out. The same mid twice within an hour is one post there. → the message as it stands now."""
        with self.lock:
            message = self.find_message(cid, mid)
            body, about = self._body(cid, message["text"]), self._about(cid, message)
            pictures = bool(message.get("anhaenge"))
            self._sending += 1
            if not pictures:
                message["zuerst"] = message.get("zuerst") or int(time.time())
            self.save()
        told, error = None, None
        try:
            again = False
            while True:
                if pictures:
                    try:
                        body["media_ids"] = self._up(cid, mid, again)
                    except LiChatError as said:
                        raise no("recht_fehlt", status=403) if said.status == 403 else said
                    with self.lock:
                        message["zuerst"] = message.get("zuerst") or int(time.time())       # only now it can arrive twice
                        self.save()
                try:
                    told = self._out(body, about, mid)
                    break
                except LiChatError as said:
                    if said.status != 422 or not pictures or again:
                        raise
                    again = True                                  # it does not know the pictures any more: up once more
            _number(told["id"])
        except NotReady:
            with self.lock:                                       # nothing is wrong, it only takes long: the next fetch goes on
                message["bilder_warten"] = True
                self._sending -= 1
                self.save()
            return message
        except LiChatError as said:
            error = said if hasattr(said, "grund") else no("abgelehnt", str(said))
        except (KeyError, TypeError, ValueError):
            error = no("abgelehnt")
        try:
            return self._went(cid, mid, told, error)
        finally:
            with self.lock:
                self._sending -= 1
                held, self._held = (self._held, []) if not self._sending else ([], self._held)
                for each in held:
                    self._take(each)
                if held:
                    self.save()

    def _out(self, body, about, mid):
        for refers in ({"in_reply_to_id": about}, {}) if about else ({},):
            try:
                return self._call("POST", "/api/v1/statuses", body={**body, **refers}, headers={"Idempotency-Key": mid})[0]
            except LiChatError as said:
                if said.status != 404 or not refers:          # what it answers is gone: it goes without
                    raise

    def _went(self, cid, mid, told, error):
        with self.lock:
            message = self.find_message(cid, mid)
            if error is None and told.get("visibility") != "direct":
                self.data["nicht_privat"] = True             # before anything else can go out
                self.data["zu_loeschen"].append(told["id"])
                error = no("nicht_privat")
            circle = self._read(told) if error is None else None
            if error is None and circle is None:             # nobody in it but me: the provider knew none of the addresses
                self.data["zu_loeschen"].append(told["id"])
                error = no("niemand")
            if message is not None:
                if error:
                    message["status"] = "fehler"
                    if error.grund not in ("nicht_erreichbar", "zu_oft", "abgemeldet"):
                        message["gescheitert"] = error.grund
                else:
                    message.update({"status": "gesendet", "status_um": int(time.time()), "masto_id": told["id"],
                                    "at": circle["nachricht"]["at"]})      # the provider's clock, as for all the others
                    if circle["nachricht"].get("seite"):
                        message["seite"] = circle["nachricht"]["seite"]
                    chat = self.chats[cid]
                    if message.get("anhaenge") and not self._arrived(message, circle["nachricht"]):
                        self._system(chat, "Dein Anbieter hat nicht alle Bilder angenommen.")
                    chat["messages"] = [m for m in chat["messages"] if m is message or m.get("masto_id") != told["id"]]      # the list was quicker after a lost answer
                    here = {p["id"] for p in circle["teilnehmer"]}
                    lost = [p for p in chat["teilnehmer"] if p["id"] not in here]
                    if lost:
                        self._system(chat, f"{' und '.join(self.display(p['adresse']) for p in lost)} war nicht zu erreichen und hat die letzte Nachricht nicht bekommen.")
            self.save()
            owed = list(self.data["zu_loeschen"])
        for number in owed:
            self._delete(number)
        if error:
            raise error
        return message

    def _delete(self, number):
        """What must not stay at the provider; without a connection the next fetch tries again."""
        try:
            self._call("DELETE", f"/api/v1/statuses/{number}")
        except LiChatError as error:
            if error.grund != "unbekannt":
                return
        with self.lock:
            if number in self.data["zu_loeschen"]:
                self.data["zu_loeschen"].remove(number)
                self.save()

    def maybe_twice(self, message):
        """Too long ago for the provider to know it again: sending once more could make two of it, so the person is asked."""
        return bool(message.get("zuerst")) and not message.get("gescheitert") and time.time() - message["zuerst"] >= SAME_KEY_S - 60

    def retry(self, cid, mid, changed=None):
        """„Erneut senden“. After an hour, or once the provider had refused it, it is a new message."""
        with self.lock:
            message = self.find_message(cid, mid)
            if message is None or message.get("status") != "fehler" and not message.pop("bilder_warten", None):
                return None
            self._may(cid, message["text"], bool(message.get("anhaenge")))
            if message.pop("gescheitert", None) or self.maybe_twice(message):
                message.update({"mid": secrets.token_hex(8), "at": int(time.time())})
                message.pop("zuerst", None)
                self.chats[cid]["messages"].remove(message)
                self.chats[cid]["messages"].append(message)
            message["status"] = "wartet"
            self.save()
            mid = message["mid"]
        if changed:
            changed()
        return self._post(cid, mid)

    def resend(self):
        """By itself only what had no connection, and only as long as it cannot come twice."""
        with self.lock:
            left = [(m["at"], cid, m["mid"]) for cid in self.chats if self.can_write(cid) for m in self.chats[cid]["messages"]
                    if (m.get("status") == "fehler" or m.get("bilder_warten")) and not m.get("gescheitert") and not self.maybe_twice(m)]
        for _, cid, mid in sorted(left):
            try:
                self.retry(cid, mid)
            except LiChatError as error:
                if error.grund in ("nicht_erreichbar", "zu_oft", "abgemeldet"):
                    return

    def can_change(self, message):
        """Mine and out."""
        return bool(message.get("from") == self.username and message.get("masto_id") and not message.get("zurueckgerufen"))

    def can_edit(self, message):
        """Polls and quotes are only a link here: another text would lose them. Pictures stay (edit names them again)."""
        return self.can_change(message) and not any(a["art"] in ("umfrage", "zitat") for a in message.get("anhaenge") or [])

    def edit(self, cid, mid, text):
        with self.lock:
            message = self.find_message(cid, mid)
            if not message or not self.can_edit(message):
                raise LiChatError("Diese Nachricht lässt sich nicht bearbeiten.")
            text = self._may(cid, text, bool(message.get("anhaenge")))
            body = {k: v for k, v in self._body(cid, text).items() if k != "visibility"}
            number, attached = message["masto_id"], bool(message.get("anhaenge"))
        if attached:                                 # what is not named again is taken off over there (Michelle 28.12.)
            now, _ = self._call("GET", f"/api/v1/statuses/{number}")
            try:
                body.update(media_ids=[_number(a["id"]) for a in now["media_attachments"]], sensitive=now.get("sensitive") is True)
            except (KeyError, TypeError, ValueError):
                raise no("abgelehnt") from None
        told, _ = self._call("PUT", f"/api/v1/statuses/{number}", body={**body, "spoiler_text": message.get("hinweis", "")})
        with self.lock:
            message = self.find_message(cid, mid)
            if message is not None:
                read = self._read(told)
                message.update({"text": text, "bearbeitet_am": read["nachricht"].get("bearbeitet_am") if read else None})
                message["bearbeitet_am"] = message["bearbeitet_am"] or int(time.time())
                self.save()
        return message

    def unsend(self, cid, mid):
        message = self.find_message(cid, mid)
        if not message or not self.can_change(message):
            raise LiChatError("Diese Nachricht lässt sich nicht zurücknehmen.")
        try:
            self._call("DELETE", f"/api/v1/statuses/{message['masto_id']}")
        except LiChatError as error:
            if error.grund != "unbekannt":
                raise
        with self.lock:
            message = self.find_message(cid, mid)
            if message is not None:
                self._called_back(message)
                self.save()

    # ------------------------------------------------------------------------------------------ staying up to date

    def _stream_url(self):
        """The provider names it, and the key goes there: only the same computer, or one below the same address."""
        try:
            url = urllib.parse.urlsplit(self.info.get("strom") or "")
            host, port = url.hostname or "", url.port
        except ValueError:
            return None
        homes = (self.server, self.info["domain"])
        if url.scheme not in ("wss", "https") or port not in (None, 443) or url.username or not any(host == h or host.endswith("." + h) for h in homes):
            return None
        return base_of(host)

    def listen(self, stop=lambda: False):
        """Blocks: catches up, then holds the stream; where there is none it asks again and again. News go to on_change. Ends with [stop], stop(),
        or once signed out."""
        self._over, pause = False, 2
        while not (stop() or self._over):
            self._wake.clear()
            try:
                if self._follow(stop):
                    pause = 2
                    continue
                if stop() or self._over:
                    return
                self._catch_up()
                pause = 2
                wait = SEEN_S if self.in_front() else HIDDEN_S
            except LiChatError as error:
                if self.signed_out:
                    self.on_change([{"chat": None, "settings": True}])
                    return
                wait, pause = max(pause, error.warten), min(pause * 2, HIDDEN_S)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:       # an answer nobody expected: the kind only, never contents
                print("LiChat: Mastodon", type(error).__name__, flush=True)
                wait, pause = pause, min(pause * 2, HIDDEN_S)
            self._wake.wait(wait)

    def _catch_up(self):
        self._moved = False
        news = self.fetch()
        if news or self._moved:                 # read somewhere else, or here for the first time: nothing to tell, but to show
            self.on_change(news or [{"chat": None, "settings": True}])

    def soon(self):
        """Look now: LiChat was opened."""
        self._wake.set()

    def stop(self):
        self._over = True
        self._wake.set()
        stream, self._stream = self._stream, None
        if stream:
            try:                     # closing alone does not wake the thread that is reading
                stream.fp.raw._sock.shutdown(socket.SHUT_RDWR)
            except (OSError, AttributeError):
                pass

    def _follow(self, stop):
        """The stream until it breaks or it is time to catch up → was there one?"""
        url = self._stream_url()
        if not url or self.info.get("ohne_strom", 0) > time.time():
            return False
        request = urllib.request.Request(url + "/api/v1/streaming/direct", headers={"Accept": "text/event-stream", "User-Agent": "LiChat"})
        request.add_unredirected_header("Authorization", "Bearer " + self.secret["token"])
        began, kind = time.time(), ""
        try:
            with _direct.open(request, timeout=STREAM_QUIET_S) as stream:
                if not (stream.headers.get("Content-Type") or "").startswith("text/event-stream"):
                    raise ValueError
                self._stream = stream
                self._catch_up()                 # connected first: nothing is lost between the list and the stream
                while not (stop() or self._over) and time.time() - began < CATCH_UP_S:
                    row = stream.readline(ANSWER_MAX)
                    if not row or not row.endswith(b"\n"):
                        break
                    row = row.decode("utf-8", "replace").rstrip("\r\n")
                    if row.startswith("event:"):
                        kind = row[6:].strip()
                    elif row.startswith("data:") and kind == "conversation":
                        news = self._conversation(cleaned(json.loads(row[5:])), sure=True)
                        if news:
                            self.on_change(news)
                    elif not row:
                        kind = ""
        except urllib.error.HTTPError as error:
            error.close()
            if error.code in (401, 403, 429) or error.code >= 500:
                return False                 # the next fetch finds out what it is
            self.info["ohne_strom"] = int(time.time()) + 86400
            return False
        except (urllib.error.URLError, OSError, http.client.HTTPException, AttributeError):
            return time.time() - began > 5          # it had held: catch up at once
        except ValueError:
            if time.time() - began < 5:
                self.info["ohne_strom"] = int(time.time()) + 3600
            return False
        finally:
            self._stream = None
        return time.time() - began > 5
