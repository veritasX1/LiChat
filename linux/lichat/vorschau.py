"""Previews of links (569d76bb). Off from the start. The sender's device makes one and sends it inside the encrypted message; whoever gets it loads
nothing. {"url", "titel", "text"?, "bild"? (a small JPEG, base64)}. What may be shown is held to shared/vorschau/faelle.json on both systems."""

import base64
import binascii
import html.parser
import http.client
import io
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import masto_bilder
from .fremdtext import line

URL_MAX, TITLE_MAX, TEXT_MAX = 2000, 200, 300
SIDE_MAX, PICTURE_MAX = 320, 16 * 1024
PAGE_BYTES, HEAD_CHARS, LOAD_S, STEPS = 1 << 20, 400_000, 5, 4


# ------------------------------------------------------------------------------------------ what came in

def links(text):
    """The addresses in a message a preview may belong to, as they are written there."""
    from .account import find_links
    return [text[a:b] for a, b, target in find_links(text) if text[a:b] == target and len(target) <= URL_MAX and target.isprintable() and masto_bilder.host_of(target)]


def jpeg_size(data):
    """(width, height) as the head of a JPEG says, or None – looked at before anything unpacks it."""
    if data[:2] != b"\xff\xd8":
        return None
    at = 2
    while at + 4 <= len(data) and data[at] == 0xFF:
        kind, length = data[at + 1], int.from_bytes(data[at + 2:at + 4], "big")
        if kind in (0xC0, 0xC1, 0xC2):
            return (int.from_bytes(data[at + 7:at + 9], "big"), int.from_bytes(data[at + 5:at + 7], "big")) if length >= 8 and at + 9 <= len(data) else None
        if length < 2 or not (0xE0 <= kind <= 0xEF or kind in (0xC4, 0xDB, 0xDD, 0xFE)):
            return None
        at += 2 + length
    return None


def picture(value):
    """The picture as it is kept, or None."""
    if not isinstance(value, str) or len(value) > (PICTURE_MAX + 2) // 3 * 4:
        return None
    try:
        data = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return None
    size = jpeg_size(data) if len(data) <= PICTURE_MAX else None
    return value if size and all(0 < side <= SIDE_MAX for side in size) else None


def received(value, text):
    """What is shown of a preview that came with [text], or None. Its address has to be one of the links in there, whole: „https://bank.de“ is
    also the beginning of „https://bank.de.example.org“."""
    if "||" in text:                       # a spoiler: the card would tell what is under it
        return None
    if not isinstance(value, dict) or not isinstance(value.get("url"), str) or value["url"] not in links(text):
        return None
    title = line(value.get("titel"), TITLE_MAX)
    if not title:
        return None
    found = {"url": value["url"], "titel": title}
    if words := line(value.get("text"), TEXT_MAX):
        found["text"] = words
    if image := picture(value.get("bild")):
        found["bild"] = image
    return found


def host(url):
    """The computer the link leads to, never what the page calls itself."""
    return masto_bilder.host_of(url) or ""


# ------------------------------------------------------------------------------------------ making one

DOES = frozenset("""login signin sign-in anmelden anmeldung logout signout abmelden abmeldung unsubscribe abbestellen optout opt-out confirm confirmation bestaetigen
    bestaetigung verify verification activate aktivieren reset reset-password password-reset passwort invite einladung join magic auth oauth sso""".split())
SECRET = frozenset("token access_token auth key apikey api_key secret sig signature code otp session sessionid sid password passwort pw pwd ticket hash invite".split())
UUID = re.compile("(?i)(?<![0-9a-f])[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}(?![0-9a-f])")


def leave_alone(url):
    """An address that may do something when opened, or holds good once: signing in, confirming, unsubscribing, an invitation, a long random part.
    Making a preview would open it before the person it is meant for does (Michelle)."""
    from .account import Account
    parts = urllib.parse.urlsplit(url)
    path = urllib.parse.unquote(parts.path).lower().split("/")
    query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    return (bool(Account.parse_link(url)) or any(p.removesuffix(".php").removesuffix(".html") in DOES for p in path)
            or any(name.lower() in SECRET or name.lower() in DOES or value.lower() in DOES for name, value in query)
            or bool(UUID.search(" ".join((parts.path, parts.query, parts.fragment))))
            or any(re.search("[0-9]", run) and re.search("[A-Za-z]", run) for run in re.findall("[A-Za-z0-9_]{20,}", parts.path + " " + parts.query + " " + parts.fragment)))


def same_site(one, other):
    """www.example.org, example.org and bilder.example.org. Nobody else learns of the link: neither a computer that only keeps the pictures nor one
    the page would send us on to."""
    one, other = (h.removeprefix("www.") for h in (one, other))
    return one == other or one.endswith("." + other) or other.endswith("." + one)


def load(url, accept, whole):
    """(address in the end, type, bytes), or None. Without cookies, only from the site of [url], at most PAGE_BYTES in LOAD_S; [whole]: what is
    longer is nothing, else it is cut."""
    end, first = time.monotonic() + LOAD_S, masto_bilder.host_of(url)
    for _ in range(STEPS):
        there = masto_bilder.host_of(url)
        left = end - time.monotonic()
        if not first or not there or not same_site(first, there) or left <= 0:
            return None
        https = masto_bilder._Https()
        late = threading.Timer(left, https.give_up)
        late.daemon = True
        late.start()
        parts, size = [], 0
        try:
            request = urllib.request.Request(masto_bilder.where(url), headers={"User-Agent": "Mozilla/5.0", "Accept": accept})        # which messenger it is concerns nobody
            with urllib.request.build_opener(https, masto_bilder._Stay()).open(request, timeout=left) as answer:
                kind = answer.headers.get("Content-Type") or ""
                if not kind.lower().startswith(accept.partition(",")[0].rstrip("*")):
                    return None
                while size <= PAGE_BYTES and (part := answer.read1(1 << 16)):
                    parts.append(part)
                    size += len(part)
                    if time.monotonic() > end:
                        return None
            if time.monotonic() > end or whole and size > PAGE_BYTES:
                return None
            return url, kind, b"".join(parts)[:PAGE_BYTES]
        except urllib.error.HTTPError as error:
            onward = error.headers.get("Location") if error.code in (301, 302, 303, 307, 308) else None
            error.close()
            if not onward:
                return None
            try:
                url = urllib.parse.urljoin(url, onward)
            except ValueError:
                return None
        except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError):
            return None
        finally:
            late.cancel()
    return None


class _Head(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.said, self.title, self.inside = {}, "", False

    def handle_starttag(self, tag, attributes):
        if tag == "meta":
            given = dict(attributes)
            name = (given.get("property") or given.get("name") or "").strip().lower()
            if name and given.get("content"):
                self.said.setdefault(name, given["content"])
        elif tag == "title" and not self.title:
            self.inside = True

    def handle_endtag(self, tag):
        self.inside = self.inside and tag != "title"

    def handle_data(self, data):
        if self.inside:
            self.title += data


def read(kind, data):
    """(title, text, address of the picture) as the page says."""
    named = re.search(r"charset=[\"']?([\w-]+)", kind, re.I) or re.search(r"<meta[^>]{0,200}charset=[\"']?([\w-]+)", data[:4096].decode("latin-1"), re.I)
    try:
        text = data.decode(named[1] if named else "utf-8", "replace")
    except (LookupError, UnicodeError):
        text = data.decode("utf-8", "replace")
    head = _Head()
    head.feed(re.split(r"(?i)</head\s*>|<body[\s>]", text[:HEAD_CHARS], maxsplit=1)[0])
    said = lambda *names: next((head.said[n] for n in names if head.said.get(n, "").strip()), "")
    return (line(said("og:title", "twitter:title") or head.title, TITLE_MAX), line(said("og:description", "description", "twitter:description"), TEXT_MAX),
            said("og:image:secure_url", "og:image", "og:image:url", "twitter:image").strip())


def small(data):
    """A stranger's picture, written anew small enough to travel in the message, or None."""
    from PIL import Image
    from .account import LiChatError
    try:
        safe = masto_bilder.made_safe(data)
    except LiChatError:
        return None
    for side, quality in ((SIDE_MAX, 80), (SIDE_MAX, 60), (240, 55), (160, 50), (120, 40)):
        with Image.open(io.BytesIO(safe)) as image:
            image.thumbnail((side, side))
            out = io.BytesIO()
            image.save(out, "JPEG", quality=quality, comment=b"")
        if len(out.getvalue()) <= PICTURE_MAX:
            return out.getvalue()
    return None


def made(url):
    """The preview of [url], or None where there is nothing to show. Takes seconds: never on the window's thread."""
    if leave_alone(url):
        return None
    page = load(url, "text/html, application/xhtml+xml;q=0.9", False)
    if page is None:
        return None
    title, text, image = read(*page[1:])
    if not title:
        return None
    found = {"url": url, "titel": title, "text": text}
    if image:
        try:
            address = urllib.parse.urljoin(page[0], image)
        except ValueError:
            address = ""
        loaded = load(address, "image/*", True) if masto_bilder.host_of(address) and same_site(host(url), host(address)) else None
        data = loaded and small(loaded[2])
        if data:
            found["bild"] = base64.b64encode(data).decode()
    return received(found, url)
