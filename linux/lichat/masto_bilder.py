"""Pictures over one's own Mastodon account (3f187e40): what may be loaded and from where, kept sealed on this device, and sent. Rules in
docs/MASTODON-SCHNITTSTELLE.md. Mixed into masto.Masto."""

import hashlib
import http.client
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .account import LiChatError, write_private

PICTURE_MAGIC = b"LICHATM3"
FOLDER = "bilder"
BYTES_MAX, PIXELS_MAX, SIDE_MAX = 16 << 20, 40_000_000, 2048
KEPT_MAX = 200 << 20            # per account; the oldest go first, they can be loaded again
LOAD_S, READY_S, ASK_S = 60, 60, 1.0
HOME = re.compile(r"(^|\.)(local|localhost|internal|intranet|lan|home|corp|private|home\.arpa|fritz\.box)$")
HOST = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")


def host_of(url):
    """The computer of an address, or None when LiChat goes nowhere near it: only https on the usual port, only a name in the internet."""
    try:
        parts = urllib.parse.urlsplit(url)
        host, port = (parts.hostname or "").lower(), parts.port
    except (ValueError, TypeError, AttributeError):
        return None
    if parts.scheme != "https" or port not in (None, 443) or "@" in parts.netloc or not HOST.fullmatch(host) or HOME.search(host):
        return None
    return host


def loadable(attachment):
    """The address of the small picture, or None: then it stays a link. The provider names its own copy in „url“ and „preview_url“, perhaps on a
    computer of its own (files.…); where that is the one of „remote_url“, the other person's provider would learn who looks."""
    url, remote = attachment.get("url"), attachment.get("remote_url")
    small = attachment.get("preview_url") or url
    try:
        far = (urllib.parse.urlsplit(remote).hostname or "").lower() if isinstance(remote, str) and remote else None
    except ValueError:
        return None
    hosts = host_of(url), host_of(small)
    return small if None not in hosts and far not in hosts and (far or not remote) else None


def size_of(attachment):
    """(width, height) as the provider says, or None."""
    meta = attachment.get("meta")
    size = meta.get("original") if isinstance(meta, dict) else None
    size = (size.get("width"), size.get("height")) if isinstance(size, dict) else ()
    return size if len(size) == 2 and all(type(n) is int and 0 < n <= 100_000 for n in size) else None


def where(url):
    """The tests put their own computer here."""
    return url


# --------------------------------------------------------------------------------------------------------- loading

def _public(address, timeout=None, source=None, **_more):
    """Connects only to addresses in the internet, never to this device or the network at home, whatever the name says."""
    problem = OSError("Keine Adresse im Internet")
    for family, kind, proto, _name, place in socket.getaddrinfo(*address, type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(place[0].partition("%")[0]).is_global:
            continue
        there = socket.socket(family, kind, proto)
        try:
            there.settimeout(timeout if isinstance(timeout, (int, float)) else 20)
            there.connect(place)
            return there
        except OSError as error:
            there.close()
            problem = error
    raise problem


class _Connection(http.client.HTTPSConnection):
    def connect(self):
        if self._tunnel_host is None:          # through the proxy of this computer it is the proxy's name
            self._create_connection = _public
        super().connect()


class _Https(urllib.request.HTTPSHandler):
    made = None

    def https_open(self, request):
        def make(host, **more):
            self.made = _Connection(host, **more)
            return self.made
        return self.do_open(make, request, context=ssl.create_default_context())

    def give_up(self):
        """Ends an answer whose head never gets finished; the socket's own time starts anew with every byte."""
        try:
            self.made.sock.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError):
            pass


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def download(url):
    """The bytes at [url]: without a key, without following anywhere, at most BYTES_MAX in LOAD_S."""
    request = urllib.request.Request(where(url), headers={"User-Agent": "LiChat", "Accept": "image/*"})
    end, parts, size, https = time.monotonic() + LOAD_S, [], 0, _Https()
    late = threading.Timer(LOAD_S, https.give_up)
    late.daemon = True
    late.start()
    try:
        with urllib.request.build_opener(https, _Stay()).open(request, timeout=min(20, LOAD_S)) as answer:
            while part := answer.read1(1 << 16):           # what is there: read() would wait for all 64 KB (Michelle 28.12.)
                parts.append(part)
                size += len(part)
                if size > BYTES_MAX:
                    raise LiChatError("Das Bild ist zu groß.")
                if time.monotonic() > end:
                    break
        if time.monotonic() > end:                         # also where the head was cut off
            raise LiChatError("Das Bild lädt zu langsam.")
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError):
        raise LiChatError("Das Bild lässt sich gerade nicht laden.") from None
    finally:
        late.cancel()
    return b"".join(parts)


def made_safe(data):
    """What a stranger's picture becomes before anything shows it: read by its content, not by what the answer calls it, its size looked at before
    unpacking, and written anew as a JPEG of our own."""
    from PIL import Image, ImageOps
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP", "GIF")) as image:
            if image.width * image.height > PIXELS_MAX or max(image.size) > 30_000:
                raise LiChatError("Das Bild ist zu groß.")
            image = ImageOps.exif_transpose(image)
            if image.has_transparency_data:
                image = image.convert("RGBA")
                ground = Image.new("RGBA", image.size, "white")
                ground.alpha_composite(image)
                image = ground
            image = image.convert("RGB")
            image.thumbnail((SIDE_MAX, SIDE_MAX))
            out = io.BytesIO()
            image.save(out, "JPEG", quality=88, comment=b"")
            return out.getvalue()
    except LiChatError:
        raise
    except Exception:                                 # a broken file can make Pillow say anything
        raise LiChatError("Das Bild lässt sich nicht lesen.") from None


def form(data, description):
    """multipart/form-data with the picture and its words → (type, bytes)."""
    mark = secrets.token_hex(16)
    parts = [(f'name="file"; filename="bild.jpg"\r\nContent-Type: image/jpeg', data)]
    if description:
        parts.append(('name="description"', description.encode()))
    body = b"".join(f"--{mark}\r\nContent-Disposition: form-data; {head}\r\n\r\n".encode() + part + b"\r\n" for head, part in parts)
    return f"multipart/form-data; boundary={mark}", body + f"--{mark}--\r\n".encode()


class NotReady(Exception):
    """The provider is still working on a picture."""


class Pictures:
    @staticmethod
    def _media_number(told):
        number = told.get("id") if isinstance(told, dict) else None
        if not (isinstance(number, str) and re.fullmatch(r"[A-Za-z0-9]{1,64}", number)):
            raise LiChatError("Dein Anbieter hat das Bild nicht angenommen.")
        return number

    most_pictures = property(lambda self: self.info.get("bilder", 4))
    most_words = property(lambda self: self.info.get("alt", 1500))

    # ------------------------------------------------------------------------------------------ on this device

    def _place(self, name):
        return self.folder / FOLDER / (hashlib.sha256(name.encode()).hexdigest()[:32] + ".bin")

    def _keep(self, name, data):
        place = self._place(name)
        place.parent.mkdir(mode=0o700, exist_ok=True)
        nonce = os.urandom(12)
        write_private(place, PICTURE_MAGIC + nonce + AESGCM(self.key).encrypt(nonce, data, PICTURE_MAGIC + name.encode()))
        self._make_room()

    def _kept(self, name):
        place = self._place(name)
        try:
            sealed = place.read_bytes()
            data = AESGCM(self.key).decrypt(sealed[8:20], sealed[20:], PICTURE_MAGIC + name.encode())
            os.utime(place)
            return data
        except (OSError, ValueError, InvalidTag):
            return None

    def _make_room(self):
        """What waits to go out is not among it: that is nowhere else."""
        with self.lock:
            needed = {self._place(a["lokal"]).name for c in self.chats.values() for m in c["messages"] for a in m.get("anhaenge") or [] if a.get("lokal")}
            needed |= {self._place(self._draft_name(cid)).name for cid in self.chats}
        files = sorted(((s.st_mtime, s.st_size, p) for p in (self.folder / FOLDER).glob("*.bin") if p.name not in needed for s in [p.stat()]), key=lambda f: f[0])
        over = sum(size for _, size, _ in files) - KEPT_MAX
        for _, size, place in files:
            if over <= 0:
                break
            place.unlink(missing_ok=True)
            over -= size

    def _drop_pictures(self, message):
        for a in message.get("anhaenge") or []:
            for name in (a.get("lokal"), a.get("vorschau_url"), a.get("url")):
                if name:
                    self._place(name).unlink(missing_ok=True)

    def picture(self, cid, mid, index, whole=False):
        """The picture of a message as a JPEG: from this device, else from the provider. [whole]: large, for looking at it. Blocks."""
        with self.lock:
            message = self.find_message(cid, mid)
            try:
                a = dict(message["anhaenge"][index])
            except (KeyError, IndexError, TypeError):
                raise LiChatError("Das Bild gibt es nicht mehr.") from None
            asked = self.chats[cid].get("anfrage")
        name = a.get("lokal") or (a["url"] if whole else a.get("vorschau_url"))
        if not name:
            raise LiChatError("Das Bild öffnet sich nur im Browser.")
        data = self._kept(name)
        if data is None:
            if asked or a.get("lokal"):
                raise LiChatError("Das Bild gibt es nicht mehr." if a.get("lokal") else "Nimm zuerst die Anfrage an.")
            data = made_safe(download(name))
            with self.lock:                                  # taken back while it was loading: nothing stays
                now = self.find_message(cid, mid)
                if now and any(name in (x.get("url"), x.get("vorschau_url")) for x in now.get("anhaenge") or []):
                    self._keep(name, data)
        return data

    # ------------------------------------------------------------------------------------------ waiting in the input

    @staticmethod
    def _draft_name(cid):
        return "entwurf " + cid

    def draft_photos(self, cid):
        """As Account.draft_photos, with „alt“."""
        import base64
        kept = self._kept(self._draft_name(cid))
        return [{**p, "data": base64.b64decode(p["data"])} for p in json.loads(kept)] if kept else []

    def set_draft_photos(self, cid, photos):
        import base64
        if photos:
            self._keep(self._draft_name(cid), json.dumps([{**p, "data": base64.b64encode(p["data"]).decode()} for p in photos]).encode())
        else:
            self._place(self._draft_name(cid)).unlink(missing_ok=True)

    # ------------------------------------------------------------------------------------------ sending

    def _laid(self, pictures):
        """[(bytes, description)] → the attachments of a message that waits: smaller, without place, camera and time, sealed here."""
        from .account import Account
        if len(pictures) > self.most_pictures:
            raise LiChatError(f"Höchstens {self.most_pictures} Fotos in einer Nachricht.")
        out = []
        for data, words in pictures:
            data, _small = Account.prepare_photo(data)
            if len(data) > self.info.get("bild_groesse", BYTES_MAX):
                raise LiChatError("Dieses Foto ist deinem Anbieter zu groß.")
            name = "aus " + secrets.token_hex(16)
            self._keep(name, data)
            from PIL import Image
            with Image.open(io.BytesIO(data)) as image:
                width, height = image.size
            out.append({"art": "bild", "lokal": name, "alt": str(words or "").strip()[:self.most_words], "breite": width, "hoehe": height})
        return out

    def _note(self, cid, mid, index, **values):
        with self.lock:
            message = self.find_message(cid, mid)
            if message is None or message.get("geloescht"):
                raise LiChatError("Das Bild gibt es nicht mehr.")
            a = message["anhaenge"][index]
            for key, value in values.items():
                a.pop(key, None) if value is None else a.__setitem__(key, value)
            self.save()

    def _up(self, cid, mid, again=False):
        """All pictures of a waiting message to the provider → their numbers. What is up is remembered, so a second try does not send it twice;
        [again]: the provider does not know them any more. NotReady when it takes longer than READY_S."""
        with self.lock:
            pictures = [dict(a) for a in self.find_message(cid, mid)["anhaenge"]]
        end, numbers = time.monotonic() + READY_S, []
        for index, a in enumerate(pictures):
            number, done = (None, False) if again else (a.get("id"), a.get("oben"))
            while not done:
                told = None
                if number:
                    try:
                        told, _ = self._call("GET", f"/api/v1/media/{number}")
                    except LiChatError as error:
                        if error.grund != "unbekannt":
                            raise
                        number = None
                if not number:
                    data = self._kept(a["lokal"])
                    if data is None:
                        raise LiChatError("Das Bild gibt es nicht mehr.")
                    told, _ = self._call("POST", "/api/v2/media", raw=form(data, a["alt"]))
                    number = self._media_number(told)
                    self._note(cid, mid, index, id=number, oben=None)
                done = bool(told.get("url"))                       # 202 and 206: the number is there, the address not yet
                if done:
                    self._note(cid, mid, index, oben=True)
                elif time.monotonic() > end:
                    raise NotReady
                else:
                    time.sleep(ASK_S)
            numbers.append(number)
        return numbers

    def _arrived(self, message, told):
        """Sent: the attachments as the provider tells them, the pictures themselves stay as they are here. → did it take all of them?"""
        mine, theirs = message.get("anhaenge") or [], told.get("anhaenge") or []
        for a in mine:
            there = next((t for t in theirs if t.get("id") == a.get("id") and t.get("vorschau_url")), None)
            data = self._kept(a["lokal"]) if there and a.get("lokal") else None
            if data:
                for name in {there["vorschau_url"], there["url"]}:
                    self._keep(name, data)
            if a.get("lokal"):
                self._place(a["lokal"]).unlink(missing_ok=True)
        message.pop("anhaenge", None)
        if theirs:
            message["anhaenge"] = theirs
        return len(theirs) >= len(mine)
