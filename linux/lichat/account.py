"""One LiChat account on this device: talking to the server, the MLS core, and what is kept on disk.

Shared by lichat-cli and (later) the Ubuntu app. What leaves the device are only the core's MLS bytes; the server sees
device ids and opaque blobs (docs/ARCHITEKTUR.md).

On the wire (the server's blob, opaque to it): one tag byte and the core's bytes –
    b"W" + welcome   joins a conversation
    b"M" + MLS       an application message or a commit
Inside the MLS application messages (encrypted, only members read it) a small JSON:
    {"t": "roster", "devices": {"erika": ["<device>"], …}, "title": "…"}   who gets the conversation's packets
    {"t": "text", "text": "…", "at": <unix seconds>}

On disk, in the profile folder (files 600, folder 700):
    account.json   server, user name, device id, token
    key            32 random bytes sealing the two files below – only lichat-cli; the app keeps it in the keyring
    state.bin      the core's state, sealed by the core (LICHAT1)
    chats.bin      rosters, titles and the history, sealed here (LICHATC1, AES-256-GCM)
    profile.bin    my picture and the pictures the others sent me (LICHATP1, AES-256-GCM)

Attachments (card 9780f3a0): each file gets its own random key (AES-256-GCM, LICHATA1); the server keeps only the
encrypted bytes under a random id. The MLS message carries id, key, SHA-256, name, type and kind:
    {"t": "anhang", "id", "schluessel", "sha256", "name", "mime", "groesse", "art": bild|video|sprache|datei|sticker,
     "dauer"?, "vorschau"? (small JPEG, also without EXIF), "beschreibung"? (a picture in words, at most 1500 characters, cc5b47c2)}
Photos leave without EXIF and at most 2048 px, like Messages sends them.
Stickers (32c97057) go as they are – WebP, PNG/APNG, TGS, WebM – only without metadata (sticker.py); "paket": {"id",
"name"} names the pack, "signal": {"id", "key"} lets the other side take over a Signal pack (only if they ask for it).
    "einmal": true   one-time picture (fe9f2029): no preview, opened once on one of my devices, then gone everywhere –
                     here, on my other devices ({"t": "einmal_geoeffnet", "mid"} into the chat) and on the server
                     (POST /v1/anhaenge/<id>/gesehen); unopened it lapses after 14 days. {"t": "bildschirmfoto", "mid"}
                     puts a fixed line into the chat when the phone saw a screenshot while it was open.
                     Voice messages to be heard once and round videos (ba78f4f4): sprache.py.
    "geheim": true   secret picture (f9e3f055): pixelated everywhere (made here, from the picture), a tap shows it sharp.

Delivery state (card db70d358, Olaf's scheme with Jaques): every message carries a „mid“. Devices that received it
answer end-to-end {"t": "quittung", "art": "zugestellt" | "gelesen", "mids": […], "at"} – the server learns nothing.
„gelesen“ only when read receipts are on; they are off by default and mutual (whoever has them off sends none and sees
none, like the iPhone). Under each own bubble: ◷ wird gesendet · ✓ gesendet · ✓✓ zugestellt · ✓✓ blau gelesen.

Replies and reactions (Olaf 09.10.: swipe to answer, long press for an emoji): a text may carry
    "antwort": {"mid", "from", "text"}   – the message it answers, with a short quote (also only end-to-end)
and {"t": "reaktion", "mid", "emoji"} sets the sender's one reaction on a message ("" removes it).
{"t": "text", …, "vorschau": {"url", "titel", "text"?, "bild"?}} carries the preview of a link in the text, made by the sender (vorschau.py).
{"t": "text", …, "umfrage": {"frage", "antworten", "mehrfach"}} is a poll, {"t": "stimme", "mid", "wahl", "at"} the sender's vote and
{"t": "umfrage_ende", "mid", "id", "at", "stand": {name: {"at", "wahl"}}} its end with the votes that count (umfrage.py).

Display names (Olaf 09.10.: „groß und Kleinschreibung … vor und Nachnamen“): {"t": "name", "vorname", "nachname"}
travels like the picture, only inside the conversations; the user name stays the lower-case handle on the server.

Contacts (card 89aae55d): kept only on the device (sealed in profile.bin). A contact QR / link carries user name, server
and the fingerprint of the person's identity keys – scanning it checks the fingerprint against the directory, so the
contact is „verifiziert“ (nobody slipped in other keys). A PIN (10 minutes, once) only names the user: not verified.
    lichat://kontakt?server=…&name=…&fp=…        lichat://einladung?server=…&code=…   (or https://<server>/e/<code>)

Profile pictures (Michelle B7) travel only inside the conversations, end-to-end like a text: {"t": "profile", "bild":
<JPEG base64>}. Made square, 512 px, JPEG, without EXIF (no place, no camera, Michelle 09.10.) before they leave.
"""

import base64
import contextlib
import errno
import hashlib
import io
import logging
import re
import secrets
import shutil
import socket
import ssl
import fcntl
import http.client
import json
import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import namedtuple
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

try:
    from . import datei, lichat_core
except ImportError:  # run from inside the folder
    import datei
    import lichat_core

WELCOME, MLS = b"W", b"M"
CALLS = b"rundruf".hex()          # the conversation „Rundruf“, never the id of a real group (those are 16 bytes)
CHATS_MAGIC = b"LICHATC1"
PROFILE_MAGIC = b"LICHATP1"
TOKEN_MAGIC = b"LICHATT1"     # the device's server token, sealed like the rest (Michelle f09a8086)
PICTURE_PX = 512
PICTURE_MAX = 150 * 1024   # a received picture larger than this is not kept
ATTACHMENT_MAGIC = b"LICHATA1"
ATTACHMENT_MAX = 100 * 1024 * 1024 - 64
HISTORY_LATEST_S = 86_400            # my history to a new device of mine: at the latest once a day until it went out
TOO_LARGE = "Anhang zu groß (höchstens 100 MB)"
DISK_SPARE = 200 * 1024 * 1024          # stays free on this computer's disk
ALTERED = "Anhang beschädigt oder verändert"
OUTBOX = "ausgang-"        # an attachment's local id until it is up (cf647f61)
RESEND_S = 24 * 3600       # „Nicht gesendet“ goes out by itself when the connection is back – for a day (like Android 72c8a716)
ALBUM_MAX = 10             # photos picked together at most (5749ebd0, like Messages)
# f012–f014, like Messages: how a message arrives – the twin of Kotlin's EFFECTS (bubble, screen, text in a loop).
EFFECTS = {"knall": "Nachdrücklich", "laut": "Betont", "sanft": "Behutsam", "tinte": "Verdeckt",
           "konfetti": "Konfetti", "ballons": "Ballons", "liebe": "Liebe", "feuerwerk": "Feuerwerk",
           "gross": "Größer", "klein": "Kleiner", "schuetteln": "Schütteln", "nicken": "Nicken", "zittern": "Zittern"}
SCREEN_EFFECTS = {"konfetti", "ballons", "liebe", "feuerwerk"}
TEXT_EFFECTS = {"gross", "klein", "schuetteln", "nicken", "zittern"}
# Flags a message carries end to end (card 49bec05f): weitergeleitet (f043), schutz = the sender asks not to forward
# or share it (f044 – a courtesy between LiChat apps, not a lock: a screenshot still works), lautlos (f021).
FLAGS = ("lautlos", "weitergeleitet", "schutz", "ton", "funk", "licht", "mesh")
PHOTO_PX = 2048
PHOTO_HIGH_PX = 4096       # „Fotos in hoher Qualität senden“, as on Android (8abf9eea)
DRAFT_MAGIC = b"LICHATE1"     # photos waiting in the input, sealed like the rest
KINDS = ("bild", "video", "sprache", "datei", "sticker")
ONCE_DAYS = 14             # an unopened one-time picture lapses (the server deletes it too)
TYPING_EVERY = 3     # s between two „tippt“ of mine
TYPING_FRESH = 6     # s a „tippt“ stays shown after it arrived
TYPING_LATE = 30     # s after which an arriving „tippt“ is ignored (fetched late; allows for clocks a little apart)
EDIT_WINDOW = 15 * 60   # s – like iOS: a message can be edited for 15 minutes …
EDIT_MAX = 5            # … at most five times
UNSEND_WINDOW = 2 * 60  # s – and called back for two minutes
LATE = 60               # s of slack for clocks a little apart (only the sender's own times are compared)
TYPING_PACE = 3.5    # characters per second with thumbs on a phone (Olaf 09.10.: everyone types as long as the text is)
TYPING_LONGEST = 180 # s – nobody types longer than this, however long the text
SUPPLY = 20          # key packages uploaded at the start
TIMEOUT = 20


Part = namedtuple("Part", "path start length")          # so many bytes of a file


def part_said(header):
    """„bytes 100-199/200“ → (from, size of the whole), else None"""
    match = re.fullmatch(r"bytes ([0-9]{1,15})-[0-9]{1,15}/([0-9]{1,15})", header or "")
    return (int(match[1]), int(match[2])) if match else None


class UploadCancelled(Exception):
    """The upload was stopped from the bubble (cf647f61): the bubble goes."""


WRONG_KEY = ("{name} wurde nicht hinzugefügt. Der Schlüssel, den der Server dafür geschickt hat, stimmt nicht. Versuch es später noch einmal. "
             "Bleibt es dabei, frag, wer den Server betreibt.")
NO_KEY = "{name} lässt sich gerade nicht hinzufügen. Bitte {name}, LiChat einmal zu öffnen, und versuch es dann noch einmal."
MY_NO_KEY = "Dein anderes Gerät lässt sich gerade nicht hinzufügen. Öffne dort LiChat einmal und versuch es dann noch einmal."
SIGN_IN_GONE = "Auf diesem Rechner fehlt die Anmeldung zu deinem Account. Melde ihn auf einem anderen Gerät unter „Geräte“ ab und verbinde ihn neu."


class LiChatError(Exception):
    """Something the user is told plainly (server refused, unknown chat, wrong key package …). [suggestions]: free user
    names when the wanted one is taken (ebc3d629); [detail]: the raw cause, for the log only (8e7a493b); [status]: what the server
    answered with (404 …), 0 when it was not the server."""

    def __init__(self, message="", suggestions=None, detail=None, status=0):
        super().__init__(message)
        self.suggestions = list(suggestions or [])
        self.detail = detail
        self.status = status
        self.grund, self.warten = "", 0          # why, in a word the Fediverse bridge has for it, and seconds to wait (fedi.py)


class HistoryBroken(LiChatError):
    """The history from my other device is not what was announced – trying again does not help."""


class HistoryTooBig(LiChatError):
    """The server never takes my history – trying again does not help."""


FRESH_S = 75        # a mailbox seen this long ago is up to date: one waiting fetch (50 s) and some air


def refused(error):
    """The server said no for good (a 4xx that is no sign-in, waiting or crowding matter) – sending it again changes nothing."""
    return isinstance(error, LiChatError) and 400 <= error.status < 500 and error.status not in (401, 408, 429)


TROUBLE = "Der Server hat gerade eine Störung. Versuche es in ein paar Minuten noch einmal."


def said_no(path, text, status, names=None, reason=""):
    """What the server answered, for the person. About another server it is a whole sentence already – no „Server:“, no number (3fb44499).
    [text] empty: no answer of a LiChat server, only [reason] („Service Unavailable“, from what stands in front of it; 5c5a0aab)."""
    if status >= 500 and text in ("", "Fehler im Server"):
        no = LiChatError(TROUBLE, names, status=status)
        no.detail = f"{status} {text or reason}"
        return no
    text = text or str(reason)
    whole = (path.startswith("/v1/fern/") or text.endswith(".")) and text[:1].isupper() and " " in text
    return LiChatError(f"{text.rstrip('.')}." if whole else f"Server: {text} ({status})", names, status=status)


def cleaned(value):
    """What came in, fit to be kept: half characters (lone surrogates) become „�“, a number that is none (NaN, 1e999)
    makes the packet invalid. One of them in chats.bin and nothing could be saved any more."""
    if isinstance(value, str):
        return value.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    if isinstance(value, dict):
        return {cleaned(k): cleaned(v) for k, v in value.items()}
    if isinstance(value, list):
        return [cleaned(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Zahl außerhalb")
    return value


def announced(info):
    """The plain bytes the message says it has. Whatever is fetched stops there: who announces 1 KB cannot send 2 GB. Every LiChat has written it;
    without it, what older servers took at most."""
    return max(0, info["groesse"]) if type(info.get("groesse")) is int else ATTACHMENT_MAX


def tidy_attachment(info):
    """The fields the window draws from, only in their own type – a wrong one would break the chat at every opening."""
    for key, kinds in (("groesse", int), ("dauer", (int, float)), ("mime", str), ("vorschau", str)):
        if key in info and (not isinstance(info[key], kinds) or isinstance(info[key], bool)):
            info.pop(key)
    if "dauer" in info and not 0 <= info["dauer"] < 1e7:
        info.pop("dauer")
    if "vorschau" in info:
        try:
            base64.b64decode(info["vorschau"], validate=True)
        except ValueError:
            info.pop("vorschau")
    if "beschreibung" in info:
        words = fremdtext.picture_words(info.pop("beschreibung")) if info.get("art") == "bild" else ""
        if words:
            info["beschreibung"] = words


def forget_words(message):
    """A one-time picture in words goes with the picture: opened, lapsed, or mine and sent."""
    info = message.get("anhang") or {}
    if info.get("einmal"):
        info.pop("beschreibung", None)


NO_HOST, NO_TLS, NO_WAY = UNREACHABLE = ("Server nicht gefunden. Besteht eine Internetverbindung?", "Keine sichere Verbindung zum Server möglich.",
                                         "Keine Verbindung zum Server. LiChat versucht es gleich wieder.")


def unreachable(error):
    """No way to the server: one plain sentence per kind – the raw text (public IP, port, own address) never on the
    screen, only as detail (Michelle 8e7a493b)."""
    reason = getattr(error, "reason", error)
    if isinstance(reason, socket.gaierror):
        text = NO_HOST
    elif isinstance(reason, ssl.SSLError):
        text = NO_TLS
    else:
        text = NO_WAY
    return LiChatError(text, detail=repr(reason))


def b64(data):
    return base64.b64encode(data).decode()


def unb64(text):
    return base64.b64decode(text)


def short(conversation):
    """The id shown to people: the first 8 hex digits of the MLS group id."""
    return conversation.hex()[:8]


MENTION = re.compile(r"(?<![\w@])@([a-z0-9][a-z0-9._-]{1,31})", re.IGNORECASE)
EVERYONE = ("alle", "all")


LINK_WEB = re.compile(r"""(?i)\b(?:https?://|www\.)[^\s<>"']+""")
LINK_MAIL = re.compile(r"(?i)\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b")
LINK_PHONE = re.compile(r"(?<![\w/])\+?\d[\d \-/]{5,}\d(?![\w/])")


def find_links(text):
    """Web, mail and phone in a message (Olaf 22c918ce) as [(start, end, target)] – recognised here only, nothing is
    fetched for a preview. The twin of Kotlin's findLinks."""
    found = []

    def free(a, b):
        return all(b <= s or a >= e for s, e, _ in found)
    for m in LINK_WEB.finditer(text):
        value = m.group(0).rstrip(".,;:!?)]»“")
        found.append((m.start(), m.start() + len(value), ("https://" + value) if value.lower().startswith("www.") else value))
    for m in LINK_MAIL.finditer(text):
        if free(m.start(), m.end()):
            found.append((m.start(), m.end(), "mailto:" + m.group(0)))
    for m in LINK_PHONE.finditer(text):
        digits = sum(c.isdigit() for c in m.group(0))
        if 7 <= digits <= 15 and free(m.start(), m.end()):
            found.append((m.start(), m.end(), "tel:" + "".join(c for c in m.group(0) if c.isdigit() or c == "+")))
    return sorted(found)


# What stands beside the pictures inside a film's track and is not needed to show it: some camcorders write time, place and model there (930e680d).
# VP8 and VP9 have no room for it. A track of any other kind is written anew from its pictures.
BESIDE_PICTURES = {"h264": "6", "hevc": "39-40", "mjpeg": "225-237|239|254", "mpeg2video": "178", "av1": "5", "vp8": "", "vp9": ""}


def bare_head(path):
    """An HEVC film's head (hvcC) may hold such notes too, and filter_units leaves them there. They go; an empty box („free“) takes their place,
    so nothing else in the file moves."""
    with open(path, "r+b") as file:
        at, end = 0, path.stat().st_size
        while at + 8 <= end:                                        # the boxes of the file, up to the one that says what is where
            file.seek(at)
            size, kind = int.from_bytes(file.read(4), "big"), file.read(4)
            if size == 1:
                size = int.from_bytes(file.read(8), "big")
            if size < 8:
                return
            if kind == b"moov":
                break
            at += size
        else:
            return
        file.seek(at)
        moov = bytearray(file.read(size))
        found = moov.find(b"hvcC")
        while found >= 0:
            start, whole = found - 4, int.from_bytes(moov[found - 4:found], "big")
            box = moov[start:start + whole]
            if whole > 31 and len(box) == whole and box[8] == 1:    # 8: version 1, 22 bytes on: how many lists follow
                kept, place = [], 31
                for _ in range(box[30]):
                    first, place = place, place + 3
                    for _ in range(int.from_bytes(box[first + 1:first + 3], "big")):
                        place += 2 + int.from_bytes(box[place:place + 2], "big")
                    if place > whole:
                        raise CannotClean("Video/Aufnahme lässt sich nicht ohne Metadaten verschicken")
                    if box[first] & 0x3F not in (39, 40):
                        kept.append(bytes(box[first:place]))
                bare = bytes(box[4:30]) + bytes([len(kept)]) + b"".join(kept) + bytes(box[place:])
                free = whole - 4 - len(bare)
                if free:                                            # a list with anything in it has at least the 8 bytes a box needs
                    moov[start:start + whole] = (4 + len(bare)).to_bytes(4, "big") + bare + free.to_bytes(4, "big") + b"free" + bytes(free - 8)
            found = moov.find(b"hvcC", found + 4)
        file.seek(at)
        file.write(moov)


class CannotClean(LiChatError):
    """What a file says about whoever took it could not be taken out of it."""


class NotClean(LiChatError):
    """Place, camera and time do not come out of this one ([thing]: „diesem Video“ …): whether it goes all the same the person decides, before anything
    left (930e680d)."""

    def __init__(self, thing):
        super().__init__(f"LiChat kann Ort, Kamera und Uhrzeit nicht sicher aus {thing} entfernen.")
        self.thing = thing


PLAIN = {"video": ("diesem Video", "Video"), "image": ("diesem Foto", "Foto"), "audio": ("dieser Aufnahme", "Aufnahme")}


def really(data, mime):
    """The type by what is in a file (its first bytes), else [mime]: „urlaub.dat“ may be a photo with its place in it (Michelle 29.12.)."""
    head = bytes(data[:16])
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] in (b"WEBP", b"AVI "):
        return "image/webp" if head[8:12] == b"WEBP" else "video/x-msvideo"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE" or head[:4] == b"fLaC":
        return mime if mime.startswith("audio/") else "audio/flac" if head[:4] == b"fLaC" else "audio/x-wav"
    if head[:4] == b"OggS":
        return mime if mime.startswith(("video/", "audio/")) else "audio/ogg"
    if head[:4] in (b"II*\0", b"MM\0*"):
        return mime if mime.startswith("image/") else "image/tiff"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1", b"avif", b"avis"):
            return "image/avif" if brand[:3] == b"avi" else "image/heic"
        return mime if mime.startswith(("video/", "audio/")) else "audio/mp4" if brand[:3] == b"M4A" else "video/mp4"
    if head[:4] == b"\x1aE\xdf\xa3":
        return mime if mime.startswith(("video/", "audio/")) else "video/x-matroska"
    if head[:3] == b"ID3":
        return "audio/mpeg"
    return mime


def gif_without_metadata(data):
    """A GIF block by block (Michelle 999f37be): frames, colour tables, timing (graphic control) and the loop
    (NETSCAPE2.0 / ANIMEXTS1.0) stay; comments, XMP and every other application or text block go. Not a GIF: refused."""
    if data[:6] not in (b"GIF87a", b"GIF89a") or len(data) < 13:
        raise CannotClean("Kein GIF")
    out = bytearray(data[:13])
    flags = data[10]
    pos = 13
    if flags & 0x80:                                   # global colour table
        size = 3 * (2 ** ((flags & 7) + 1))
        out += data[pos:pos + size]
        pos += size

    def sub_blocks(at):
        while True:
            if at >= len(data):
                raise CannotClean("GIF unvollständig")
            length = data[at]
            at += 1 + length
            if length == 0:
                return at
    while pos < len(data):
        block = data[pos]
        if block == 0x3B:                              # trailer
            out.append(0x3B)
            return bytes(out)
        if block == 0x2C:                              # image: descriptor, local colour table, LZW data
            start = pos
            local = data[pos + 9]
            pos += 10
            if local & 0x80:
                pos += 3 * (2 ** ((local & 7) + 1))
            pos = sub_blocks(pos + 1)
            out += data[start:pos]
        elif block == 0x21:                            # extension
            label = data[pos + 1]
            end = sub_blocks(pos + 2)
            keep = label == 0xF9                       # graphic control: timing, transparency
            if label == 0xFF and data[pos + 2] == 11 and data[pos + 3:pos + 14] in (b"NETSCAPE2.0", b"ANIMEXTS1.0"):
                keep = True                            # the loop
            if keep:
                out += data[pos:end]
            pos = end
        else:
            raise CannotClean("GIF beschädigt")
    out.append(0x3B)
    return bytes(out)


def _pictographic(cp):
    """Roughly Unicode's Extended_Pictographic: the emoji blocks, the symbol ranges (❤ ✅ ‼ ⁉ ™ …), © ®, minus letters."""
    import unicodedata
    if cp >= 0x1F000 or cp in (0x00A9, 0x00AE, 0x3030, 0x303D, 0x3297, 0x3299, 0x2139):
        return True
    return 0x2000 <= cp <= 0x2BFF and unicodedata.category(chr(cp))[0] not in "LNZ"


def single_emoji(text):
    """Exactly one emoji – also as a sequence (👍🏽, 👩‍👩‍👧‍👦, 🇫🇷, 1️⃣, ❤️) – and nothing else (Michelle 09.10.: a reaction must
    not be „Gelesen“ or „OK“, else anyone could fake a status under a bubble)."""
    cps = [ord(c) for c in text]
    if not cps or len(text) > 16:
        return False
    joins = lambda cp: cp in (0xFE0F, 0xFE0E, 0x20E3) or 0x1F3FB <= cp <= 0x1F3FF or 0xE0020 <= cp <= 0xE007F  # noqa: E731
    regional = lambda cp: 0x1F1E6 <= cp <= 0x1F1FF  # noqa: E731
    first = cps[0]
    keycap = (first in range(0x30, 0x3A) or first in (0x23, 0x2A)) and len(cps) > 1 and cps[1] in (0xFE0F, 0x20E3)
    if not keycap and not _pictographic(first):
        return False
    end = 1
    if regional(first):
        if len(cps) < 2 or not regional(cps[1]):
            return False
        end = 2
    while end < len(cps):
        if joins(cps[end]):
            end += 1
        elif cps[end] == 0x200D and end + 1 < len(cps) and _pictographic(cps[end + 1]):
            end += 2
        else:
            return False
    return True


def emoji_only(text):
    """f015: how many emoji the text is – only emoji (spaces between allowed), else 0. 1–3 are shown big without a bubble
    like Messages. The twin of Kotlin's emojiOnly."""
    cps = [ord(c) for c in text]
    joins = lambda cp: cp in (0xFE0F, 0xFE0E, 0x20E3) or 0x1F3FB <= cp <= 0x1F3FF or 0xE0020 <= cp <= 0xE007F  # noqa: E731
    regional = lambda cp: 0x1F1E6 <= cp <= 0x1F1FF  # noqa: E731
    count, i = 0, 0
    while i < len(cps):
        cp = cps[i]
        if chr(cp).isspace():
            i += 1
            continue
        keycap = (0x30 <= cp <= 0x39 or cp in (0x23, 0x2A)) and i + 1 < len(cps) and cps[i + 1] in (0xFE0F, 0x20E3)
        if not keycap and not _pictographic(cp):
            return 0
        i += 1
        if regional(cp):
            if i >= len(cps) or not regional(cps[i]):
                return 0
            i += 1
        while i < len(cps):
            if joins(cps[i]):
                i += 1
            elif cps[i] == 0x200D and i + 1 < len(cps) and _pictographic(cps[i + 1]):
                i += 2
            else:
                break
        count += 1
    return count


def default_folder(profile):
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / "lichat-cli" / profile


def seal_file(path, key, magic, data):
    """magic + nonce + AES-GCM(JSON) – the format of chats.bin, profile.bin and token.bin."""
    nonce = os.urandom(12)
    write_private(path, magic + nonce + AESGCM(key).encrypt(nonce, json.dumps(data, ensure_ascii=False).encode(), magic))


def plain_folder(size):
    """A folder for unencrypted copies, gone after the „with“ (klartext.py)."""
    from . import klartext
    try:
        return klartext.folder(size)
    except klartext.NoRoom as error:
        raise LiChatError(str(error)) from None


def write_private(path, data):
    """Written whole or not at all, readable only by the owner."""
    tmp = path.with_name(path.name + ".tmp")
    write_down(tmp, data)
    os.replace(tmp, path)


def write_down(path, data):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def folder_down(folder):
    """What was renamed in it stays so, whatever happens to the power."""
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


SET_MARK = "stand.fertig"
# Packets ahead of a change that cannot be fetched right now. Nobody has checked yet what they say about themselves, so there is an end to them:
# per conversation, and (in base64) per conversation and for all together – as on Android.
AHEAD_S, AHEAD_DAYS, AHEAD_MAX, AHEAD_BYTES, AHEAD_BYTES_ALL = 60, 14, 200, 512 << 10, 2 << 20


def write_set(folder, files):
    """Several files of one state, all of them or none (715c1e55): first each lies whole beside its old one, then the mark says so, then
    they take their places. Ended before the mark: all as it was. After it: finish_set() goes on. The mark names what it is about
    (SHA-256) – a file beside from another time takes no place. None instead of the data: that one stays as it lies (still_lies). It is one of the
    set all the same, the mark names it too: new keys must never come to lie beside a history another LiChat wrote meanwhile (d4840b5a)."""
    finish_set(folder)
    before = {name: _sum_of(folder / name) for name, _ in files}
    for name, data in files:
        if data is not None:
            write_down(folder / (name + ".neu"), data)
    sums = {name: before[name] if data is None else hashlib.sha256(data).hexdigest() for name, data in files}
    known = {str(folder / name): _sums.pop(str(folder / name), None) for name, _ in files}          # until all have their places
    write_private(folder / SET_MARK, json.dumps({**sums, "vorher": before}).encode())
    folder_down(folder)
    _take_places(folder, [name for name, data in files if data is not None])
    _sums.update({str(folder / name): (_stat_of(folder / name), sums[name]) if data is not None else known[str(folder / name)] for name, data in files})


def still_lies(path):
    """It is what write_set() put there last, in this LiChat: nobody wrote, moved or damaged it since."""
    try:
        known = _sums.get(str(path))
        return known is not None and known[0] == _stat_of(path)
    except FileNotFoundError:
        return False


_sums = {}               # path → (what stat says, SHA-256): what I wrote last need not be read again


def _stat_of(path):
    s = path.stat()
    return s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _sum_of(path):
    """SHA-256 of the file, "" for none."""
    try:
        known = _sums.get(str(path))
        return known[1] if known and known[0] == _stat_of(path) else hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return ""


def _take_places(folder, names):
    for name in names:
        os.replace(folder / (name + ".neu"), folder / name)
    folder_down(folder)
    (folder / SET_MARK).unlink()


def finish_set(folder):
    """Under the lock of the profile: what an ended LiChat had not brought to its end. Has a LiChat from before the marks written meanwhile, its
    state is the newer one and stays (what lies in a place is neither from before nor from this set). Is one of the set damaged or gone, none
    takes its place: new keys beside an old history fit neither."""
    try:
        names = json.loads((folder / SET_MARK).read_text())
    except FileNotFoundError:
        return
    before = names.pop("vorher", None) or {}
    beside = [n for n, new in names.items() if (folder / (n + ".neu")).is_file() and hashlib.sha256((folder / (n + ".neu")).read_bytes()).hexdigest() == new]
    whole = all(n in beside or _sum_of(folder / n) == new for n, new in names.items())
    newer = any(_sum_of(folder / n) not in (old, names.get(n)) for n, old in before.items())
    _take_places(folder, beside if whole and not newer else [])


def complete_server(text):
    """What someone types into the server field: „lichat.example.org“ becomes „https://lichat.example.org“ (bf77cf96)."""
    t = (text or "").strip()
    return t if not t or "://" in t else "https://" + t


def check_server(url):
    """https only – except for a server on this computer (tests, trying it out)."""
    parsed = urllib.parse.urlparse(url)
    local = parsed.hostname in ("127.0.0.1", "localhost", "::1")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
        raise LiChatError("Server nur über https (http nur auf diesem Rechner)")
    return url.rstrip("/")


class _Stay(urllib.request.HTTPRedirectHandler):
    """My sign-in goes to my own server only: a redirect is followed on the same host, and never from https back to http (715c1e55)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        upgraded = (old.scheme, new.scheme) == ("http", "https")
        if new.hostname != old.hostname or not upgraded and (new.scheme, new.port) != (old.scheme, old.port):
            raise LiChatError(REDIRECTED)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


REDIRECTED = "Dein Server leitet LiChat an eine andere Adresse um. Dorthin wird nichts gesendet."
_own_server = urllib.request.build_opener(_Stay)
_own_server.addheaders = [("User-Agent", "LiChat")]          # as on Android (5bd87066): urllib names itself and the Python version


class Server:
    def __init__(self, url, token=None):
        self.url, self.token = check_server(url), token
        self._gate = None          # the account sets this to its return-lock gate; stays None for anonymous/link servers

    def raw(self, method, path, data=None, timeout=120, progress=None, cancelled=None, most=None):
        """Bytes in, bytes out – the attachments (no JSON around 100 MB). Going up in 64 KB pieces: [progress](sent, total)
        after each, [cancelled]() asked before each (cf647f61). [data] may be a file or a Part of one: it is read as it goes.
        [most]: more than was announced is not read into memory."""
        if self._gate is not None:
            self._gate(method, path)           # the return-lock covers the outward path for attachments too
        with self._raw(method, path, data, timeout, progress, cancelled) as response:
            answer = self._read(path, (lambda: response.read(most + 1)) if most else response.read)
        if most and len(answer) > most:
            raise LiChatError(ALTERED)
        return answer

    def fetch(self, path, target, timeout=120, progress=None, cancelled=None, most=None):
        """The answer into the file [target] (0600), piece by piece. What is there already is not fetched again (a7f06566), and what came
        before a break stays: call it once more. [most]: as many bytes as were announced – with more nothing is kept."""
        with os.fdopen(os.open(target, os.O_RDWR | os.O_CREAT, 0o600), "r+b") as out:
            there = out.seek(0, os.SEEK_END)
            if most and there > most:
                out.truncate(0)
                there = 0
            try:
                response = self._raw("GET", path, None, timeout, start=there)
            except LiChatError as error:
                if error.status != 416 or not there:
                    raise
                out.truncate(0)                  # longer than what the server has: from the start
                there, response = 0, self._raw("GET", path, None, timeout, start=0)
            with response:
                said = part_said(response.headers.get("Content-Range")) if response.status == 206 else None
                if said is None or said[0] != there:            # an older server sends all of it
                    there = 0
                    out.truncate(0)
                out.seek(there)
                total = said[1] if said and said[0] == there else int(response.headers.get("Content-Length") or 0)
                if most and total > most:
                    out.truncate(0)
                    raise LiChatError(ALTERED)
                if shutil.disk_usage(Path(target).parent).free < total - there + DISK_SPARE:
                    raise LiChatError("Auf diesem Rechner ist dafür nicht genug Platz frei")
                while piece := self._read(path, lambda: response.read(256 * 1024)):
                    if cancelled and cancelled():
                        raise UploadCancelled()
                    there += len(piece)
                    if most and there > most:
                        out.truncate(0)
                        raise LiChatError(ALTERED)
                    out.write(piece)
                    if progress and total:
                        progress(there, total)
                if there < total:                # http.client says nothing when a read(n) ends early
                    raise unreachable(EOFError("abgebrochen"))
                out.flush()
                os.fsync(out.fileno())

    @staticmethod
    def _read(_path, read):
        try:
            return read()
        except (OSError, http.client.HTTPException) as error:     # broken off in the middle
            raise unreachable(error) from None

    def _raw(self, method, path, data, timeout, progress=None, cancelled=None, start=None):
        if isinstance(data, Path):
            data = Part(data, 0, data.stat().st_size)
        body, size = data, data.length if isinstance(data, Part) else len(data or b"")
        if data is not None and (progress or cancelled or isinstance(data, Part)):
            def pieces():
                with open(data.path, "rb") if isinstance(data, Part) else io.BytesIO(data) as given:
                    given.seek(data.start if isinstance(data, Part) else 0)
                    sent = 0
                    while piece := given.read(min(64 * 1024, size - sent)):
                        if cancelled and cancelled():
                            raise UploadCancelled()
                        yield piece
                        sent += len(piece)
                        if progress:
                            progress(sent, size)
            body = pieces()
        request = urllib.request.Request(self.url + path, data=body, method=method)
        request.add_header("Content-Type", "application/octet-stream")
        if body is not data:
            request.add_header("Content-Length", str(size))
        if start is not None:
            request.add_header("Range", f"bytes={start}-")
        if self.token:
            request.add_header("Authorization", "Bearer " + self.token)
        try:
            return _own_server.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            try:
                message = json.loads(error.read()).get("error", "")
            except ValueError:
                message = ""
            raise said_no(path, str(message or ""), error.code, reason=error.reason) from None
        except (urllib.error.URLError, OSError, http.client.HTTPException) as error:     # the last: broken off in the middle
            raise unreachable(error) from None

    def call(self, method, path, body=None, timeout=TIMEOUT):
        if self._gate is not None:
            self._gate(method, path)           # the return-lock – refused calls raise before the connection opens
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.url + path, data=data, method=method)
        request.add_header("Content-Type", "application/json")
        if self.token:
            request.add_header("Authorization", "Bearer " + self.token)
        try:
            with _own_server.open(request, timeout=timeout) as response:
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            try:
                answer = json.loads(error.read())
            except ValueError:
                answer = {}
            names = [n for n in answer.get("vorschlaege") or [] if isinstance(n, str)][:3]
            no = said_no(path, str(answer.get("error") or ""), error.code, names, error.reason)
            no.grund = answer["grund"] if isinstance(answer.get("grund"), str) else ""
            no.warten = min(max(answer["warten"], 1), 86400) if type(answer.get("warten")) is int else 60
            raise no from None
        except (urllib.error.URLError, OSError, http.client.HTTPException) as error:     # the last: broken off in the middle
            raise unreachable(error) from None


def invite_code(plain):
    """A code as people read it: groups of four."""
    return "-".join(plain[i:i + 4] for i in range(0, len(plain), 4))


# What a link may name as its server and its code (1ede65eb): both are shown, so neither may be a sentence. shared/links/faelle.json, the same on Android.
LINK_SERVER = re.compile(r"(https?://(\[[0-9A-Fa-f:.]{2,45}\]|(?:[^\W_]|[.-]){1,253})(:[0-9]{1,5})?/?)?")
LINK_CODE = re.compile(r"[A-Za-z0-9-]{4,40}")
LINK_NAME = re.compile(r"[a-z0-9._-]{2,32}(@[a-z0-9.-]{3,253}(:[0-9]{1,5})?)?")          # in a contact link; the same on Android
ASIDE = "beiseite "
LOCK_FILE = ".sperre"           # empty; trying to open makes it anew


def lay_aside(folder, keys=None, stays=()):
    """The account in [folder] that does not open makes room for a new one: moved into a folder of its own, with its key, never deleted. [stays]: what
    is not part of it. state.bin goes first: ended on the way, nothing opens here without its history. account.json goes last: the next time goes
    on with the same folder – unless something of that name lies there already, nothing is ever put in its place. → where it lies"""
    folder = Path(folder)
    if (folder / SET_MARK).exists():
        finish_set(folder)                       # else its halves would lie there without what says so
    order = {"state.bin": 0, "account.json": 2}
    going = sorted((p for p in folder.iterdir() if p.name not in stays and not p.name.startswith(ASIDE)), key=lambda p: (order.get(p.name, 1), p.name))
    begun = sorted((p for p in folder.glob(ASIDE + "*") if not (p / "account.json").exists() and not any((p / one.name).exists() for one in going if one.name != LOCK_FILE)), reverse=True)
    target = named = begun[0] if begun else folder / time.strftime(f"{ASIDE}%Y-%m-%d %H.%M.%S")
    count = 1
    while not begun and target.exists():
        count += 1
        target = named.with_name(f"{named.name} ({count})")
    if keys:
        keys.hand_on(folder, target)
    target.mkdir(mode=0o700, exist_ok=True)
    for path in going:
        os.replace(path, target / path.name)
    folder_down(folder)
    return target


def key_for_new(folder, key):
    """[key] for an account about to begin in [folder]: bytes, None, or what makes one – called only here, once it is certain that there is
    none yet. Made before, it took the place of the key of the account that was there (Michelle 29.12.)."""
    if (folder / "account.json").exists():
        raise LiChatError(f"In {folder} gibt es schon einen Account")
    return key() if callable(key) else key


class LinkStopped(LiChatError):
    """The person pressed „Abbrechen“ while two devices were being linked."""


class NewLink:
    """The new device's side of a link: asks for a code, then agrees on the number (see Account.link_number)."""

    def __init__(self, server):
        self.server, self.secret = Server(server), secrets.token_hex(32)
        answer = self.server.call("POST", "/v1/kopplung", {"nachweis": hashlib.sha256(self.secret.encode()).hexdigest()})
        if answer.get("fassung") != 2:
            raise LiChatError(Account.LINK_TOO_OLD)
        self.code, self.opened = answer["code"], running()
        self.device = self.username = self.number = None
        self.identity = self.salt = self.zufall = None
        self.confirmed = False                  # the human must confirm the number on this device too

    @property
    def uri(self):
        return Account.link_uri(self.server.url, self.code)

    def step(self, name, body):
        return self.server.call("POST", f"/v1/kopplung/{urllib.parse.quote(self.code)}/{name}", {"geheimnis": self.secret, **body})

    def gone(self):
        """The code is gone although an existing device had taken it: it said no – or its ten minutes are over."""
        return Account.LINK_REJECTED if running() - self.opened < 590 else Account.LINK_EXPIRED

    def agree(self, wait=600, poll=1.0, stopped=lambda: False):
        """Step 2: waits until an existing device took the code, then returns the number both show now."""
        self.username = Account.link_wait(self.server, self.code, "username", wait, poll, stopped)["username"]
        self.device = lichat_core.Device(self.username)
        identity, salt = bytes(self.device.identity_key()), secrets.token_hex(32)
        self.step("festlegung", {"festlegung": Account.link_commitment(identity, salt)})
        nonce = Account.link_wait(self.server, self.code, "zufall", 60, poll, stopped, self.gone)["zufall"]
        if nonce[:8] != Account.LINK_KENNUNG:       # no Kennung -> the other device still runs 1.4, no downgrade
            raise LiChatError(Account.LINK_PEER_OLD)
        if len(nonce) != 64:                        # the whole checkvalue material (Kennung 8 + r 16 + Prüfwert 40)
            raise LiChatError(Account.LINK_PEER_OLD)  # must be there – stop here, never let link_finish make a lockless account
        self.step("schluessel", {"identity": b64(identity), "salz": salt})
        self.identity, self.salt, self.zufall = identity, salt, nonce
        self.number = Account.link_number(self.code, self.username, identity, salt, nonce)
        return self.number

    def confirm_number(self):
        """The human compared the six digits and tapped „Ja, gleiche Zahl“ here. Without this, link_finish will not sign in."""
        if self.number is None:
            raise LiChatError("Es gibt noch keine Zahl zu bestätigen.")
        self.confirmed = True


UNSEEN = object()               # as the mark of what was read last: fits nothing on the disk


class ProfileLock:
    """A lock for one profile – threads of this process (RLock) and other processes (flock on .sperre). Taking it first
    loads what another process saved meanwhile, so nobody works on an old state and overwrites the newer one."""

    def __init__(self, account):
        self.account = account
        self.thread = threading.RLock()
        self.depth = 0
        self.fd = None

    def __enter__(self):
        self.thread.acquire()
        try:
            if self.depth == 0:
                self.fd = os.open(self.account.folder / ".sperre", os.O_CREAT | os.O_RDWR, 0o600)
                fcntl.flock(self.fd, fcntl.LOCK_EX)
                self.account._reload_if_changed()
            self.depth += 1
        except BaseException:           # not taken: nobody else may wait for it for ever (0dfe02d9)
            if self.depth == 0:
                self._let_go()
            self.thread.release()
            raise
        return self

    def __exit__(self, *_):
        try:
            self.depth -= 1
            if self.depth == 0:
                try:
                    self.account._seen = self.account._disk_mark() if self.account._read_whole else UNSEEN
                except OSError:
                    self.account._seen = UNSEEN          # what was done is done: look again next time
                finally:
                    self._let_go()
        finally:
            self.thread.release()
        return False

    def _let_go(self):
        """The file goes in any case; its trouble never hides the error somebody is waiting to hear about."""
        fd, self.fd = self.fd, None
        if fd is None:
            return
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass                        # closing it lets go as well
        try:
            os.close(fd)
        except OSError:
            pass


from .ausschnitt import Crop  # noqa: E402
from .geraeteliste import LEFT_OUT, WRONG_NUMBERS, DeviceLists  # noqa: E402 – needs what stands above
from .adressen import ELSEWHERE, Addresses, OlderLiChat  # noqa: E402
from .fern import digest, FULL_BOX, GONE, NOT_READY, OLD_CODE, Elsewhere, NoRoom, far  # noqa: E402
from .anfragen import Requests  # noqa: E402
from . import fehlt, fremdtext, sprache, umfrage, vorschau  # noqa: E402
from .fedi import HERE as FEDI_HERE, OWN as FEDI_OWN, Fediverse, is_fedi_id, only_lichat  # noqa: E402
from .status import OWN as STATUS_OWN, SHARED as STATUS_SHARED, STAYS_HERE as STATUS_HERE, Status, running  # noqa: E402
from .hinweis import Hints  # noqa: E402
from .anrufe import Phone, missed  # noqa: E402
from .stuecke import LargeMixin  # noqa: E402
from .rollen import ABLE, ONLY_ADMINS, Roles  # noqa: E402
from . import gruppenlink  # noqa: E402
from .verschwinden import Vanishing, limit as vanish_limit  # noqa: E402
from . import langtext, nachfragen  # noqa: E402
from .sicherung import LIST_GONE, RETURN, Backup, merged  # noqa: E402
from .aufholen import Behind, NotYet  # noqa: E402
from .ablage import LaidDown  # noqa: E402
from .nachtraege import OPENED, POLL_OVER, VOTE, Addenda  # noqa: E402
from .frueh import Early, in_rounds  # noqa: E402
from .notizen import KINDS as NOTE_KINDS, MISSING, NOT_AS_NOTE, NOT_HERE, NOTES, Notes  # noqa: E402


class OneAtATime:
    """What listens in the core, for more than one thread: the microphone (or the radio) has its own, and while a piece is heard the core takes no other
    call – „Already mutably borrowed“ (979edf68). Whoever comes second waits for that piece, about a millisecond."""

    def __init__(self, core):
        self._core, self._turn = core, threading.Lock()

    def __getattr__(self, name):
        job = getattr(self._core, name)

        def in_turn(*args):
            with self._turn:
                return job(*args)
        return in_turn


@only_lichat
class Account(DeviceLists, Addresses, Elsewhere, Requests, Status, Fediverse, Hints, Phone, LargeMixin, Backup, Roles, Vanishing, gruppenlink.GroupLinks, LaidDown, Addenda, Early, nachfragen.Again, Notes):
    """An account in [folder]. Use Account.register(…) once, then Account(folder) to open it. [key]: the sealing key
    from the keyring (the app); without it the key file in the folder (lichat-cli)."""
    _read_whole = False             # nothing read yet; with Mastodon alone (konten.Alone) there never is anything

    def __init__(self, folder, key=None, info=None):
        self.folder = Path(folder)
        self._lifted = threading.local()     # exist before _outward_gate is attached – _renew_token may consult it at startup
        try:
            # [info] in memory: link_finish/register build the account before account.json exists, so its lock lands first.
            self.info = info if info is not None else json.loads((self.folder / "account.json").read_text())
            self.key = key if key is not None else (self.folder / "key").read_bytes()
        except FileNotFoundError:
            raise LiChatError("Noch kein Account – erst „register“") from None
        with open(os.open(self.folder / ".sperre", os.O_CREAT | os.O_RDWR, 0o600)) as held:       # nobody else is in the middle of saving
            fcntl.flock(held, fcntl.LOCK_EX)
            self._load()
        self._fresh()
        if "geraete_ok" not in self.profiles and self._had_list():
            try:
                self._list_lost()
            except OSError:
                pass                    # no room: it holds in memory, and is found out again with the next start
        token = self.info.get("token")
        if token:
            # An account from before 09.10. evening: the token moves out of account.json into token.bin (sealed), no new
            # sign-in (Michelle f09a8086: a copied account.json let someone fetch – and so lose – this device's packets).
            # The old token stays in backups of account.json – it gets replaced by a new one (Michelle, „erneuern“ below).
            seal_file(self.folder / "token.bin", self.key, TOKEN_MAGIC, {"token": token, "erneuern": True})
            self.info.pop("token")
            write_private(self.folder / "account.json", json.dumps(self.info, indent=1).encode())
        else:
            token = self._unseal("token.bin", TOKEN_MAGIC, {}).get("token")
            if not token:
                raise LiChatError(SIGN_IN_GONE)
        self.server = Server(self.info["server"], token)
        self.server._gate = self._outward_gate     # the return-lock sits on this account's own server only
        self._renew_token()
        self._put_right()
        self._tidy_status()

    def _fresh(self):
        """What is only in memory."""
        # Held while the state changes (never during a wait at the server): the app's window reads under it too – and a
        # second lichat-cli on the same profile waits for it (Michelle 09.10.: „warten“ + „abholen“ overwrote each other).
        self.lock = ProfileLock(self)
        if self.profiles.get("geraete_ok"):
            self._remember_list()      # an account from before this marker already has its list
        self._fedi_telling = threading.Lock()
        self._full_read = self._full_said = False          # „nothing comes in any more“ (device_warnings)
        self._returning, self._return_problem = threading.Lock(), None          # the steps of coming back out of a backup, and what stands in their way (sicherung.py)
        self._seen = self._disk_mark()
        self._owe_packages = 0      # welcomes whose key package still has to be replaced
        self._laid_setup()         # what I sent and whose turn has not come (ablage.py)
        self._notes_setup()        # „Notiz an mich“ (notizen.py)
        self._addenda_setup()      # what I changed about it and the others have not heard yet (nachtraege.py)
        self._pause = Behind(self) # after a break: are all changes of the group here? (16be33a8)
        self.uploads = {}           # mid → share sent (0…1) while an attachment goes up (cf647f61)
        self._cancelling = set()
        self._large_setup()
        self.invited_by = None      # who invited this account – set right after register (Olaf 10.10.)
        self._typing = {}           # chat → {sender: when their „tippt“ came} – only in memory, never saved (884f7c8a)
        self._hints_begin()
        self._phone_begin()
        self._typed = {}            # chat → when I last said „tippt“ there
        self._asked = None          # the mark of the requests waiting at my server (anfragen.py), as it last said
        self._asked_seen = ""       # … and the one I cannot open yet
        self._request_key_checked = 0
        self._joining = None        # the same for who wants into a group by my link (gruppenlink.py) …
        self._joins_seen = ""       # … and the one looked at; "": look again
        self._status_clock = None   # (my server's time, seconds this computer ran then) – status.py
        self._status_heard = False # whether it said that since the start
        self._status_sending = threading.RLock()
        self._arrived = None        # when the packet being read reached my server
        self._ahead_reading, self._ahead_below = False, None          # _ahead_now, under the lock
        self._aside = []            # news from changes caught up beside the mailbox – the next fetch tells them
        self.standing = None        # set by whoever keeps the standing connection and tells its news; called when I am back sooner than it noticed
        self._up_to_date = None     # when the mailbox was last seen to its end (time.time()); None: not since the last break
        self.crowded = 0            # seconds until the next look, when my server has no room for one more waiting fetch
        self._list_keys = None          # with whom my own list was asked for last, while there is none
        self._lists_due, self._lists_pause = set(), {}        # whose list is still to be looked at; name or server → not before (running)
        self._list_asked = 0        # when my list of devices was last compared with the server's
        self._address_asked = 0     # when my server was last asked for its address (adressen.py)
        self._addresses_taken = self._leaves_renewed = 0
        self._key_checked = 0       # when the server last heard which delivery key is mine (fern.py)
        self._supply_asked = 0
        self._owe_whole = 0         # of _owe_packages: those with the whole address
        self._address_later = {}    # chat → when changing over to the address did not work there
        self._ahead_next = {}       # chat → when to look again for the change its packets wait for (running)
        self._ahead_since = None    # since when the packet being read has waited
        self._leaf_later = {}       # the same for the roles (rollen.py)
        self._own_making, self._own_group_tried = threading.Lock(), 0
        self._history_sending = threading.Lock()          # „Verbinden“ and a fetch beside it
        self._own_asked = {}        # group of my devices → the keys the directory was asked about, and until when that will do (monotonic)
        self._own_later = {}        # a group that may be my devices' → when to ask again whose it is (monotonic)
        self._own_telling = threading.Lock()          # what waited goes out in one turn (_tell_waiting)
        self._linking = None        # the key of the device being linked right now
        self._off = (None, {})      # what _taken_off found, and for which list
        self._came_back = set()     # those of them that stood on it again
        self._own_tried = 0         # when a device of mine was last taken into the conversations it is missing in
        self._off_tried = (None, 0)  # which were off my list when one of them was last taken out of my conversations, and when
        self._older_own = {}        # another device of mine → when it was too old for a conversation
        self._bare = set()          # joined, but no list of devices yet
        self._owe_roster = set()    # chats whose list of devices has gaps
        self._refused_turn = threading.Lock()          # one at a time goes through what did not fit (fern.py)
        self._made, self._renewals = {}, {}            # packet → (chat, what is in it, how often what waits there had been written again, who can read it); chat → how often
        self._given = {}                             # device → when it got something again (nachfragen.py)
        self._unordered = set()     # chats whose next change goes without the server's list (it does not fit this device)

    def _put_right(self):
        """At the start: what an ended LiChat left as „Wird gesendet“ is „Nicht gesendet“ (it goes out again with the next
        connection, 9507972f), and a message that got in twice stands there once (dff8b7a0)."""
        with self.lock:
            self._settle_laid()
            changed = False
            for chat in self.chats.values():
                for m in chat["messages"]:
                    if m.get("status") == "wartet" and m.get("from") == self.username:
                        m["status"] = "fehler"
                        changed = True
                    if isinstance(m.get("anhang"), dict):
                        tidy_attachment(m["anhang"])
                        if m["anhang"].get("beschreibung") and (m.get("status") == "gesendet" and not m.get("kein_platz") if m.get("from") == self.username else self.once_state(m) != "neu"):
                            forget_words(m)
                changed = self._once_each(chat) or changed
            if not self.profiles.get("lesemarken"):       # 84732f1b: from here on no marker means „nothing read yet“ – not for what was there before
                for chat in self.chats.values():
                    self._read_so_far(chat, chat["messages"])
                self.profiles["lesemarken"] = changed = True
            if changed:
                self.save()

    @staticmethod
    def _once_each(chat):
        """Every mid once per chat – the lists on the screen use it as their key. The same one from another sender is no
        copy: that message stays, without the borrowed mid."""
        seen, kept, changed = {}, [], False
        for m in chat["messages"]:
            mid = m.get("mid")
            if mid and mid in seen:
                changed = True
                if seen[mid] == m.get("from"):
                    continue
                m.pop("mid")
            elif mid:
                seen[mid] = m.get("from")
            kept.append(m)
        if changed:
            chat["messages"] = kept
        return changed

    def _renew_token(self):
        """After the move out of account.json: a new token from the server, the old one void – copies of the old
        account.json fetch nothing any more. Offline or an older server: tried again at the next start."""
        with self.lock:
            stored = self._unseal("token.bin", TOKEN_MAGIC, {})
            if not stored.get("erneuern"):
                self.server.token = stored.get("token") or self.server.token
                return
            try:
                fresh = self.server.call("POST", "/v1/devices/me/token", {})["token"]
            except (LiChatError, KeyError):
                return
            seal_file(self.folder / "token.bin", self.key, TOKEN_MAGIC, {"token": fresh})
            self.server.token = fresh

    # return-lock. While profiles["rueckkehr_offen"] is set, the only things that may leave this device are reading (GET),
    # acking the own mailbox, signing THIS device off and deleting the account. The thread finishing the return (come_back) lifts the
    # gate for itself with _lift_gate(), so it can write the own list and sign the unchosen devices off; no other thread slips through.
    def _outward_gate(self, method, path):
        if not self.profiles.get("rueckkehr_offen") or getattr(getattr(self, "_lifted", None), "on", False):
            return
        if method == "GET":
            return
        base = path.split("?", 1)[0]
        if base in ("/v1/messages/ack", "/v1/konto/loeschen", "/v1/devices/me") or base == f"/v1/devices/{self.device_id}":
            return
        raise LiChatError(self.RETURN_LOCKED)

    @contextlib.contextmanager
    def _lift_gate(self):
        """Open the return-lock for this thread alone, for the outward steps that follow from coming back. Restored afterwards, so
        a thread running beside it stays blocked in the meantime."""
        before = getattr(self._lifted, "on", False)     # Michelle: keep nesting safe – restore, do not just close (an inner end would shut the gate too early)
        self._lifted.on = True
        try:
            yield
        finally:
            self._lifted.on = before

    # ------------------------------------------------------------------------------------------ setup

    @classmethod
    def register(cls, folder, server, invite, username, key=None):
        folder = Path(folder)
        key = key_for_new(folder, key)
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o700)
        anonymous = Server(server)
        device = lichat_core.Device(username)
        own_key = key is None
        key = os.urandom(32) if own_key else key
        # Never the real name (930e680d): it goes only to whom I write with. What is free instead of a taken name the server makes from that.
        answer = anonymous.call("POST", "/v1/register", {"invite": invite, "username": username, "identity": b64(device.identity_key())})
        # from the start this account has a device list. The marker tells a later missing geraete_ok apart from a
        # genuine pre-6c9e0340 account that never had one – so a loss is never quietly filled from the server.
        info = {"server": anonymous.url, "username": username, "device": answer["device"], "geraeteliste": True}
        # Key packages are made (and their private halves kept in the state) before they are offered.
        packages = device.key_packages(SUPPLY)
        reserve = device.last_resort_key_package()
        if own_key:
            write_private(folder / "key", key)
        write_private(folder / "state.bin", bytes(device.save(key)))
        seal_file(folder / "token.bin", key, TOKEN_MAGIC, {"token": answer["token"]})
        seal_file(folder / "profile.bin", key, PROFILE_MAGIC, {"me": None, "people": {}, "nur_verglichen": True, "geraete_ok": [b64(device.identity_key())]})
        write_private(folder / "account.json", json.dumps(info, indent=1).encode())
        account = cls(folder, None if own_key else key)
        account.profiles["vorrat_kann"] = ABLE
        account.save()
        account.server.call("POST", "/v1/key-packages", {"key_packages": [b64(p) for p in packages]})
        account.server.call("PUT", "/v1/key-packages/last-resort", {"key_package": b64(reserve)})
        account._first_address()
        inviter = str(answer.get("von") or "")
        account.invited_by = inviter if re.fullmatch(r"[a-z0-9._-]{2,32}", inviter) else None   # Olaf 10.10.: invite by QR code
        return account

    # ------------------------------------------------------------------------------------------ linking (card da5cbfcb)
    # Like Signal/WhatsApp: the NEW device shows a code (QR + 8 signs), an existing device of the person accepts it, then
    # the new device makes its keys for that name and signs in once. The existing device then puts it into every
    # conversation (MLS add); it reads what comes after – older messages stay on the other devices.

    # Linking a second device (da5cbfcb, since 6c9e0340 bound to that device and confirmed). The new one shows a code;
    # both then show the same six digits, made from its key, and only „Verbinden“ on the existing one lets it in. The key
    # is fixed before the existing device adds its random value: a server in between cannot try keys until digits match.
    # The twin of Kotlin's NewLink/LinkRequest – the same texts are hashed.

    LINK_TOO_OLD = "Dein LiChat-Server kann das sichere Koppeln noch nicht – er muss zuerst aktualisiert werden"
    LINK_REJECTED = "Das andere Gerät hat abgelehnt."
    LINK_EXPIRED = "Der Code ist abgelaufen."
    LINK_UNKNOWN = "Diesen Code gibt es nicht oder er ist abgelaufen. Vergleiche ihn mit dem neuen Gerät oder zeige dort einen neuen an."
    # one side still runs 1.4. No downgrade – name which device must be updated (Roman's texts, the two directions apart).
    LINK_PEER_OLD = "Aktualisiere LiChat auf deinem anderen Gerät. Dort steht nach etwa zwei Minuten „Abgelaufen“, das macht nichts. Fang nach dem Update hier neu an."
    LINK_NEW_OLD = "Aktualisiere LiChat auf dem neuen Gerät. Dort steht jetzt, dass abgelehnt wurde. Das liegt nur an der älteren Version."
    LINK_INTERRUPTED = "Das Verbinden wurde durch das Update unterbrochen. Fang bitte noch einmal an."
    LINK_NOT_CONFIRMED = "Bestätige zuerst auf diesem Gerät, dass die Zahl mit dem anderen übereinstimmt."
    # return-lock: while rueckkehr_offen is set, nothing but reading, acking the own mailbox, signing THIS device out and
    # deleting the account leaves the device (Android throws DevicesOpen). The server gate and _encrypted raise this.
    RETURN_LOCKED = "Du kannst schon lesen. Zum Schreiben und Telefonieren sieh erst deine Geräte durch."          # Android: CONFIRM_FIRST

    # the number binds A's key too, through the Prüfwert in `zufall`. A fixes `zufall` before N shows its key,
    # so it fits these two keys only. Shared test vectors: shared/pruefzahl/faelle.json. Vorsätze „-3“.
    LINK_KENNUNG = hashlib.sha256("LiChat-Kopplung-3".encode()).hexdigest()[:8]

    @staticmethod
    def _link_norm_code(code):
        """The code as it is hashed: upper-case, without separators."""
        return "".join(ch for ch in str(code).upper() if ch.isalnum())

    @classmethod
    def link_checkvalue(cls, code, username, identity_a, r):
        """Prüfwert (40 hex): binds A's key, the code, the name and the fresh r. A puts Kennung+r+Prüfwert into `zufall`."""
        text = "\n".join(["LiChat-Gegenstueck-3", cls._link_norm_code(code), username, b64(identity_a), r])
        return hashlib.sha256(text.encode()).hexdigest()[:40]

    @classmethod
    def link_zufall(cls, code, username, identity_a, r):
        """The 64 hex A sends: Kennung (8) + r (16, i. e. 8 fresh bytes) + Prüfwert (40)."""
        return cls.LINK_KENNUNG + r + cls.link_checkvalue(code, username, identity_a, r)

    @classmethod
    def link_number(cls, code, username, identity, salt, zufall):
        """The six digits both devices show: over A's `zufall` and N's key+salt (so both keys are bound)."""
        text = "\n".join(["LiChat-Kopplung-3", cls._link_norm_code(code), username, b64(identity), salt, zufall])
        number = int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big") % 1_000_000
        return f"{number // 1000:03d} {number % 1000:03d}"

    @staticmethod
    def link_commitment(identity, salt):
        """N fixes its key without showing it (fassung 3)."""
        return hashlib.sha256("\n".join(["LiChat-Festlegung-3", b64(identity), salt]).encode()).hexdigest()

    @staticmethod
    def link_commitment_old(identity, salt):
        """The 1.4 form of the commitment – only to recognise an older new device, then „aktualisiere es“ (no downgrade)."""
        return hashlib.sha256("\n".join(["LiChat-Festlegung-2", b64(identity), salt]).encode()).hexdigest()

    @staticmethod
    def link_state(server, code, gone):
        try:
            return server.call("GET", f"/v1/kopplung/{urllib.parse.quote(code)}")
        except LiChatError as e:
            if e.status == 404:
                raise LiChatError(gone()) from None
            raise

    @staticmethod
    def link_wait(server, code, field, wait, poll, stopped=lambda: False, gone=lambda: Account.LINK_EXPIRED):
        """The link's state as soon as the other side did its step ([field] is there)."""
        end = time.time() + wait
        while True:
            state = Account.link_state(server, code, gone)
            if state.get("fassung") != 2:
                raise LiChatError(Account.LINK_TOO_OLD)
            if state.get(field):
                return state
            if stopped():
                raise LinkStopped("Abgebrochen")
            if time.time() > end:
                raise LiChatError("Abgelaufen – bitte noch einmal beginnen")
            time.sleep(poll)

    @staticmethod
    def link_open(server):
        """New device, step 1: a code for this device alone – its secret stays here."""
        return NewLink(server)

    @staticmethod
    def link_uri(server, code):
        """What the new device's QR code says (Olaf: „per QR-Code koppeln“): lichat://koppeln?server=…&code=…"""
        return f"lichat://koppeln?server={urllib.parse.quote(server, safe='')}&code={code}"

    @classmethod
    def link_finish(cls, folder, link, name="", key=None, wait=600, poll=1.0, stopped=lambda: False):
        """New device, step 3: once the existing device said „Verbinden“ – signed in with the key whose number was shown.
        only after the human confirmed the number on this device too (link.confirm_number)."""
        folder = Path(folder)
        key = key_for_new(folder, key)
        if not link.confirmed:          # after the folder check, so „there is already an account“ still comes first
            raise LiChatError(cls.LINK_NOT_CONFIRMED)
        cls.link_wait(link.server, link.code, "bestaetigt", wait, poll, stopped, link.gone)
        device, username = link.device, link.username
        answer = link.step("geraet", {})
        if answer["username"] != username:
            raise LiChatError("Der Server nennt einen anderen Account – nicht verbunden")
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o700)
        own_key = key is None
        key = os.urandom(32) if own_key else key
        info = {"server": link.server.url, "username": username, "device": answer["device"], "geraeteliste": True}  # list-era marker
        if not getattr(link, "zufall", None) or len(link.zufall) != 64:
            # never a lockless account. Without the full checkvalue material there is no gegenstueck – stop and
            # sign the just-registered device out again (agree() already stops earlier; this is the last guard).
            self_out = Server(link.server.url, answer["token"])
            try: self_out.call("DELETE", "/v1/devices/me")
            except Exception: pass
            raise LiChatError(cls.LINK_INTERRUPTED)
        packages = device.key_packages(SUPPLY)
        reserve = device.last_resort_key_package()
        try:
            if own_key:
                write_private(folder / "key", key)
            write_private(folder / "state.bin", bytes(device.save(key)))
            seal_file(folder / "token.bin", key, TOKEN_MAGIC, {"token": answer["token"]})
            seal_file(folder / "profile.bin", key, PROFILE_MAGIC, {"me": None, "people": {}, "nur_verglichen": True, "geraete_ok": [b64(device.identity_key())]})
            # the account is built in memory (info), so its lock lands on disk before account.json marks it as there.
            account = cls(folder, None if own_key else key, info=info)
            account.profiles["gekoppelt"] = int(time.time())
            account.profiles["vorrat_kann"] = ABLE
            # Until A's device-word is checked, only A counts. A is recognised by the checkvalue in the number's `zufall`
            # (Kennung 8 + r 16 + Prüfwert 40), so the material to recompute it against the sender's key is kept until then.
            account.profiles["gegenstueck"] = {"code": link.code, "name": username,
                                               "r": link.zufall[8:24], "pruefwert": link.zufall[24:64]}
            if name:
                account.profiles["geraetename"] = str(name)[:40]     # only here – never on the server
            account.save()                                           # lock + gegenstueck + geraete_ok on disk ...
            write_private(folder / "account.json", json.dumps(info, indent=1).encode())   # ... account.json last: only now is the account there
        except BaseException:
            # nothing half-made. No account.json (so a folder like this counts as aborted at the next start), the partial state is
            # cleared so a second attempt begins clean, and the device is signed out so no ghost is left at the server.
            for leftover in ("account.json", "profile.bin", "chats.bin", "state.bin", "token.bin", "key", SET_MARK):
                try: (folder / leftover).unlink()
                except FileNotFoundError: pass
            for stale in folder.glob("*.neu"):
                try: stale.unlink()
                except FileNotFoundError: pass
            try: Server(link.server.url, answer["token"]).call("DELETE", "/v1/devices/me")
            except Exception: pass
            raise
        # The address first: my other device sees this one as soon as its reserve is there. A package from before the address would make
        # it „too old“ for the conversations that have one – out for an hour, without a word.
        account._first_address()
        if not account.profiles.get("adresse_vorrat"):
            account.server.call("POST", "/v1/key-packages", {"key_packages": [b64(p) for p in packages]})
            account.server.call("PUT", "/v1/key-packages/last-resort", {"key_package": b64(reserve)})
        return account

    def request_link(self, code, wait=60, poll=1.0, stopped=lambda: False):
        """Existing device, step 1: that code may be my new device. Returns {code, number, identity} to compare – nothing
        is let in by this. [code]: as typed, or the scanned/pasted lichat://koppeln link."""
        parsed = self.parse_link(code)
        if parsed and parsed["art"] == "koppeln":
            if parsed["server"] and parsed["server"].rstrip("/") != self.info["server"].rstrip("/"):
                raise LiChatError("Das neue Gerät hat einen anderen Server gewählt")
            code = parsed["code"]
        code = str(code).strip()
        path = f"/v1/kopplung/{urllib.parse.quote(code)}"
        # An old server would let the device in with the next call already.
        if self.link_state(self.server, code, lambda: self.LINK_UNKNOWN).get("fassung") != 2:
            raise LiChatError(self.LINK_TOO_OLD)
        self.server.call("POST", "/v1/kopplung/annehmen", {"code": code, "fassung": 2})
        try:
            commitment = self.link_wait(self.server, code, "festlegung", wait, poll, stopped)["festlegung"]
            # A fixes `zufall` = Kennung + r + Prüfwert(A's key) BEFORE N shows its key – the number cannot
            # try keys until the digits match. r is fresh, so the same A never makes the same number twice.
            r = secrets.token_hex(8)
            nonce = self.link_zufall(code, self.username, bytes(self.device.identity_key()), r)
            self.server.call("POST", path + "/zufall", {"zufall": nonce})
            state = self.link_wait(self.server, code, "identity", wait, poll, stopped)
            identity, salt = unb64(state["identity"]), str(state.get("salz"))
            if self.link_commitment(identity, salt) != commitment:
                if self.link_commitment_old(identity, salt) == commitment:
                    raise LiChatError(self.LINK_NEW_OLD)       # a 1.4 new device – no downgrade, it must update
                raise LiChatError("Der Schlüssel des neuen Geräts wurde unterwegs verändert – nicht verbunden")
        except Exception:
            self.reject_link({"code": code})
            raise
        return {"code": code, "identity": identity,
                "number": self.link_number(code, self.username, identity, salt, nonce)}

    def reject_link(self, request):
        """„Nicht verbinden“: the code is gone, the new device learns it."""
        try:
            self.server.call("POST", f"/v1/kopplung/{urllib.parse.quote(request['code'])}/ablehnen", {})
        except LiChatError:
            pass                                  # it runs out by itself

    def confirm_link(self, request, wait=60, poll=1.0):
        """„Verbinden“: exactly the key whose number was compared gets in, then into every conversation, and only now the
        history goes to it. Returns the new device's id."""
        key = b64(request["identity"])
        self._confirmed_keys()
        with self.lock:
            before, self._linking = list(self.profiles["geraete_ok"]), key
            self.profiles["geraete_ok"] = sorted(set(before) | {key})
            self.save()
        path = f"/v1/kopplung/{urllib.parse.quote(request['code'])}"
        try:
            self.server.call("POST", path + "/bestaetigen", {"identity": key})
            device = self.link_wait(self.server, request["code"], "device", wait, poll)["device"]
            if self.directory(self.username).get(device) != request["identity"]:
                raise LiChatError("Angemeldet hat sich ein anderes Gerät – nicht verbunden")
        except Exception:
            with self.lock:
                self.profiles["geraete_ok"] = before
                self.save()
            self._linking = None
            raise
        self.owe_history(device)              # Olaf: „synchronisieren sich einmal und bleiben dann synchronisiert“
        try:
            self.sync_own_devices()
        except LiChatError:                   # the rest follows by itself (_keep_own_devices); what comes now must not be lost with it
            self._own_tried = time.time() - 3300
        finally:
            self._linking = None
        with self.lock:
            self._owe_word(key)               # which devices are mine – by the exact key I compared
        self._owed_word()                     # try at once (before the history); stays owed and is re-sent each fetch until it goes out
        self.history_now()
        return device

    def _had_list(self):
        """That there is a list of my devices stands outside of it as well: if it is gone, whatever took it, the server must not write a new
        one. Only an account from before 6c9e0340 never had one (_confirmed_keys, once)."""
        return bool(self.info.get("geraeteliste")) or not (self.folder / "profile.bin").exists() or any(
            k in self.profiles for k in ("liste", "listen", "gekoppelt", "rueckkehr", "rueckkehr_offen"))

    def _remember_list(self):
        if self.info.get("geraeteliste"):
            return
        self.info["geraeteliste"] = True
        try:
            write_private(self.folder / "account.json", json.dumps(self.info, indent=1).encode())
        except OSError:
            self.info.pop("geraeteliste", None)     # no room now – do not pretend it is written, try again next start

    def _list_lost(self):
        """Only this device is sure. Which of the others are mine says the person, as after a backup (sicherung.py) – just linked it is the
        word of the device that let this one in (gegenstueck)."""
        with self.lock:
            g = self.profiles.get("gegenstueck")
            self.profiles["geraete_ok"] = sorted({b64(self.device.identity_key()), *([g["a"]] if g and g.get("a") else [])})
            if not g and not self.returned() and "*" not in (self.profiles.get("geraete_hinaus") or []):          # „Nur dieses Gerät verwenden“ was said already
                self.profiles["rueckkehr_offen"] = {"stand": LIST_GONE}
            self._remember_list()
            self.save()

    def _confirmed_keys(self):
        """Keys of my devices let in on this one. From before 6c9e0340 there is no list: those signed in by then count."""
        if "geraete_ok" not in self.profiles and self._had_list():
            self._list_lost()
        if "geraete_ok" not in self.profiles:
            listed = {b64(k) for k in self.directory(self.username).values()}
            with self.lock:
                self.profiles.setdefault("geraete_ok", sorted(listed | {b64(self.device.identity_key())}))
                self.save()
                self._remember_list()
        return self.profiles["geraete_ok"]

    def _meet(self, key):
        """recognise the device I linked with by the checkvalue in the number's `zufall`, kept in `gegenstueck` at
        link_finish. The first key that matches is A and is taken into geraete_ok at once; until then only my own device counts,
        the others wait for the list (adopt). Returns whether this key is A. Under the lock of whoever calls."""
        g = self.profiles.get("gegenstueck")
        if not g or not key:
            return bool(g) and g.get("a") == b64(key)
        if g.get("a"):
            return g["a"] == b64(key)
        if self.link_checkvalue(g["code"], g["name"], bytes(key), g["r"]) != g["pruefwert"]:
            return False
        g["a"] = b64(key)
        self.profiles["geraete_ok"] = sorted(set(self.profiles.get("geraete_ok") or []) | {b64(key)})
        return True

    def _adopt_list(self, g):
        """learn my signed list as A's word points at it, so my devices follow the list (not a frozen set) – the
        difference tells when a device that was on the list at that entry is taken off in a later one. geraete_ok stays {eigenes, A};
        the rest comes from the learnt list. met = only A, since A's word vouches for it – the same check on both platforms.
        Returns whether it adopted. A word without a number (nummer < 0) is never adopted from the bare enumeration."""
        wort, a, own = g["wort"], unb64(g["a"]), self.device.identity_key()
        try:
            entries, last = self._ask_list(self.username, 1)
        except LiChatError:
            return False                     # no connection / server error: „noch nicht“, retried each fetch
        nummer = wort["nummer"]
        if nummer < 0:
            return False
        if nummer == 0 and not last:         # no list yet, or a server that keeps none: the keys named in the word count, nothing to learn
            devices = {unb64(d) for d in wort["geraete"] if isinstance(d, str)}
            if own not in devices:
                return False
            with self.lock:
                self.profiles["geraete_ok"] = sorted({b64(d) for d in devices} | {b64(a), b64(own)})
            return True
        if nummer > 0:
            if last is None or last < nummer or len(entries) < nummer:
                return False
            take = entries[:nummer]
        elif not entries:                    # nummer == 0 but a list exists: anchor the whole chain at A
            return False
        else:
            take = entries
        try:
            _, number, lasthash, _, devices = lichat_core.geraete_pruefen(self.username, None, take, [a])
        except (ValueError, LookupError):
            return False
        if nummer > 0 and (number != nummer or b64(lasthash) != wort["letzter"]):
            return False
        if own not in {bytes(d) for d in devices}:
            return False                     # my own key must stand in the list
        if self._learn(self.username, take, [a]) is not None:
            return False
        with self.lock:
            self.profiles["liste"] = [b64(e) for e in take]          # at once: a backup made right now has to name it
        return True

    def _try_adopt(self):
        """adopt the list A's word points to, once it is on the server and checks out – learn it (geraete_ok stays
        {eigenes, A}, the devices follow the list) and clear gegenstueck. Until then only my own device and A count (_my_keys)."""
        g = self.profiles.get("gegenstueck")
        if not g or not g.get("a") or "wort" not in g:
            return
        if not self._adopt_list(g):
            return                           # not yet – retried each fetch (30 s)
        with self.lock:
            self.profiles.pop("gegenstueck", None)
            self.save()

    def _set_aside(self, cid, key, payload):
        """keep a packet of another of my devices that arrived while it was still open which are mine. Nothing is ever
        pushed out (_aside_full). Stored raw (the bytes on the wire), read back through _take after adoption (_take_aside)."""
        aside = self.profiles.setdefault("eigen_vorab", [])
        aside.append({"chat": cid, "von": b64(key), "wort": b64(payload), "um": self._arrived})

    def _aside_full(self):
        """Not known yet which devices are mine, and no more fits: the rest stays at the server, and the person is told (device_warnings)."""
        aside = self._own_held() and self.profiles.get("eigen_vorab") or []
        return len(aside) >= 200 or sum(len(e["wort"]) for e in aside) >= 3 * 1024 * 1024

    def _take_aside(self):
        """once linking is adopted (gegenstueck gone), read what was kept, in arrival order – only from keys that now
        count; the rest falls away. An own step, so a break between adopting and reading loses nothing (the buffer stays until read)."""
        if self._own_held() or not self.profiles.get("eigen_vorab"):
            return
        aside = list(self.profiles.get("eigen_vorab") or [])
        news, kept = [], []
        for i, e in enumerate(aside):
            cid, key = e["chat"], unb64(e["von"])
            chat = self.chats.get(cid)
            if key not in self._my_keys() or not chat or chat.get("removed") or cid not in self._groups():
                continue                     # the sending device does not count after all, or a group I am no longer in – it falls away
            members = {bytes(k) for _, k in self.device.identities(bytes.fromhex(cid))}
            if not members <= self._my_keys() | self._put_out():          # one the person just said no to is taken out of it next
                continue                     # a key in the group is not one of my confirmed devices (one may be there
                                             # under my name) – everything from that group falls away. Checked by key, not by name.
            received = {"conversation": bytes.fromhex(cid), "kind": "message", "sender": self.username,
                        "key": key, "payload": unb64(e["wort"])}
            arrived = self._arrived
            self._arrived = e.get("um")       # it counts as arriving when it first did (f145-style)
            try:
                news += self._take(received)
            except (ValueError, KeyError):    # only a genuine content error means this packet can never be
                logging.getLogger("lichat.account").warning(  # read – drop just it (so it does not hold up the rest for good) and note it
                    "a buffered own-device packet could not be read and was dropped")   # without its content
            except OSError as err:
                if err.errno in (errno.ENOSPC, errno.EDQUOT):   # no room to write the result now: keep this one and the rest, try again next fetch
                    kept += aside[i:]
                    break
                kept.append(e)                # a rights error or the like is an OSError too – keep it (never silently lost), but go on with the
            except Exception:                 # rest rather than block the buffer for good; likewise anything unexpected is kept, not dropped
                kept.append(e)
            finally:
                self._arrived = arrived
        with self.lock:
            # Read and emptied in one save: only what was read goes; fails the save, buffer and the rest stay as they were on disk.
            if kept:
                self.profiles["eigen_vorab"] = kept
            else:
                self.profiles.pop("eigen_vorab", None)
            self.save()
        self._aside += news

    def _my_keys(self):
        """The devices that belong into my conversations: confirmed here, or on my signed list (confirmed on another one of mine). Neither
        what the server lists beyond that nor who is in a group counts – only a device just linked, which has no list yet, goes by the
        group it was taken into (_judge_own). while a word is not yet adopted (gegenstueck), only my own device and A (met)."""
        if self.profiles.get("rueckkehr_offen"):
            return {bytes(self.device.identity_key())}           # the list came along at once: until the person has looked at it, it does not count
        if self.profiles.get("gegenstueck"):
            return {unb64(k) for k in self._confirmed_keys()} - self._taken_off().keys()
        keys = {unb64(k) for k in self._confirmed_keys()}
        if self._not_listed_yet():
            keys |= {unb64(k) for chat in list(self.chats.values()) if not chat.get("removed") for k in chat.get("verbuergt") or []}
        known = self._known_list(self.username)
        if known:
            keys |= {bytes(d) for d in known[4]}
        return keys - self._taken_off().keys() - self._put_out()

    # ------------------------------------------------------------------------------------------ my devices' own group
    # A conversation of my devices only (marked „intern“, never shown): the history goes through it once when a device is
    # linked, and my settings follow on every change – end-to-end like everything else, the server sees opaque packets.

    HISTORY_MAGIC = b"LICHATV1"

    def own_groups(self):
        """Usually one. Two when two devices without one began at the same time, or when one did not know the group the others had. Only those
        that hold nothing but my devices: until then nothing goes into the others (_clear_own)."""
        with self.lock:
            return [cid for cid, chat in self.chats.items() if chat.get("intern") and not chat.get("removed") and not self._not_mine_in(cid)]

    def _own_unclear(self):
        """A group of my devices with somebody in it I do not know (yet)."""
        with self.lock:
            return [cid for cid, chat in self.chats.items() if chat.get("intern") and not chat.get("removed") and self._not_mine_in(cid)]

    def own_group_id(self):
        """The latest: whoever began it had no other and took in everyone."""
        return (self.own_groups() or [None])[-1]

    def visible_chats(self):
        """The conversations people see (without my devices' own group, and one that may be it, _judge_own)."""
        return {cid: chat for cid, chat in self.chats.items() if not chat.get("intern") and not chat.get("anfrage")      # fedi.py: requests stand apart
                and not (chat.get("eigen_offen") and self._only_me_so_far(chat))}

    def _only_me_so_far(self, chat):
        """Nothing was said in it, and nobody else is known to be in it."""
        return not chat["messages"] and not set(chat["roster"]) - {self.username}

    def own_group(self):
        """My devices' own group – made when there is a second device and none yet (sync_own_devices keeps it complete)."""
        with self._own_making:
            return self._own_group()

    def _own_group(self):
        cid = self.own_group_id()
        if cid or self._own_unclear():
            return cid
        listed = self.directory(self.username)
        packages, devices = [], []
        mine = self._my_keys()
        for device in sorted(d for d, key in listed.items() if d != self.device_id and key in mine):
            for item in self.server.call("POST", f"/v1/key-packages/{urllib.parse.quote(self.username)}", {"device": device})["key_packages"]:
                package = unb64(item["key_package"])
                owner, key = self._package_owner(package, self.username)
                if item["device"] == device and owner == self.username and listed.get(device) == bytes(key):
                    packages.append(package)
                    devices.append(device)
        if not packages:
            return None
        roster = {self.username: sorted([self.device_id] + devices)}
        with self.lock:
            conversation, welcome = self.device.start_conversation(packages)
            cid = bytes(conversation).hex()
            self.chats[cid] = {"title": "", "roster": roster, "messages": [], "intern": True}
            hello = self.device.encrypt(bytes(conversation), self._payload({"t": "roster", "devices": roster, "title": "", "intern": True}))
            # On the disk with the group: broken off right here, they would stand in it for ever and never hear of it.
            self.profiles.setdefault("ausstehend", []).extend({"to": devices, "blob": b64(blob)} for blob in (WELCOME + bytes(welcome), MLS + bytes(hello)))
            self.save()
        self._send_out()
        return cid

    def _keep_setting(self, key, on):
        """Kept, or as before: a setting that is not on the disk must not count until the next start only (under the lock)."""
        there, before = key in self.profiles, self.profiles.get(key)
        self.profiles[key] = bool(on)
        try:
            self.save()
        except Exception:
            self.profiles.pop(key)
            if there:
                self.profiles[key] = before
            raise

    def _tell_own_devices(self, payload):
        """A note to my other devices (settings), if I have any."""
        if payload.get("chat") == CALLS:          # only on this device
            return
        if is_fedi_id(payload.get("chat")):       # the cid may be another one there
            chat = self.chats[payload["chat"]]
            if payload.get("key") == "gelesen_mid" and payload.get("value"):
                self._fedi_tell({"t": "fedi_gelesen", "adresse": chat["adresse"], "wer": chat["wer"], "mid": payload["value"]})
            return
        with self.lock:
            waits = bool(self._own_unclear() or self.profiles.get("eigen_wartet"))
            if waits:              # said once it is settled, and in its turn (_tell_waiting)
                self._say_later(payload)
                self.save()
        try:
            if not waits:
                try:
                    return self._to_own_groups(payload)
                except LiChatError as error:
                    if refused(error):
                        raise
                    with self.lock:          # it holds here: the others hear of it once there is a way (_tell_waiting)
                        self._say_later(payload)
                        self.save()
                    return
            self._tell_waiting()
        except LiChatError:
            pass                   # kept: with the next fetch

    def _say_later(self, payload):
        """Under the lock; saved by whoever calls. Of what only the last word counts, an earlier one waits no longer."""
        what = lambda p: (p.get("t"), p.get("chat"), p.get("key"), p.get("name")) if p.get("t") in ("gespraech", "stumm", "blockiert", "kontaktbild", "name", "profile") else None
        waiting = [p for p in self.profiles.get("eigen_wartet") or [] if what(p) is None or what(p) != what(payload)]
        self.profiles["eigen_wartet"] = [*waiting, payload][-200:]

    def _to_own_groups(self, payload):
        for cid in self.own_groups():
            if self.targets(cid):
                self._group_message(cid, payload)

    # What my devices tell each other goes out when it changes. A device that was not in the group then never heard it (28.12.: linking had
    # broken off before the group was made). So each asks once, with what it has itself; the others answer. Only gaps are filled.

    def _own_others(self):
        """The keys of my other devices, as far as they are confirmed (under the lock). A device just linked knows them from the group first."""
        if self.profiles.get("rueckkehr_offen"):
            return set()
        known, groups = self._known_list(self.username), self._groups()
        keys = {b64(k) for k in known[4]} if known else set(self.profiles.get("geraete_ok") or [])
        if not known:
            keys |= {b64(k) for cid in self.own_groups() if cid in groups for k in self.device.device_keys(bytes.fromhex(cid), self.username)}
        return keys - {b64(self.device.identity_key())}

    def _keep_own_state(self):
        """After each fetch, and in this order: a group, the question, the answers."""
        with self.lock:
            others = self._own_others()
            fresh = abs(time.time() - (self.profiles.get("gekoppelt") or 0)) < 600          # the device that let me in is just making it
        if not others or self.profiles.get("verlauf_offen"):
            return
        if self._own_unclear():
            return
        if not self.own_group_id():
            if fresh or time.time() - self._own_group_tried < 3600:
                return
            self._own_group_tried = time.time()
            if not self.own_group():
                return
        cid = self.own_group_id()
        ask = self.profiles.get("stand_gefragt") != cid
        if cid not in self._groups() or not self.targets(cid) or not (ask or self.profiles.get("stand_schuldig")):
            return
        with self.lock:
            parts = self._own_state()
        if ask:
            parts[0]["bitte"] = True
        for part in parts:
            self._tell_own_devices({"t": "stand", **part})
        with self.lock:
            self.profiles["stand_gefragt"] = cid
            self.profiles.pop("stand_schuldig", None)
            self.save()

    OWN_CHAT = ("stumm", "angeheftet", "lesebestaetigungen", "gelesen_mid", "archiviert", "ton")
    OWN_SETTINGS = ("lesebestaetigungen", "tippanzeige", "anfragen_an", "status_an", "kopplungshinweis")

    def _own_state(self):
        """What my other devices may lack, in parts: a picture each (under the lock)."""
        p, now = self.profiles, self.status_now()
        first = {"einstellungen": {k: bool(p[k]) for k in self.OWN_SETTINGS if k in p}, "blockiert": sorted(self.blocked),
                 "gespraeche": {cid: kept for cid, chat in self.visible_chats().items() if cid != CALLS and not is_fedi_id(cid)
                                and (kept := {k: chat[k] for k in self.OWN_CHAT if chat.get(k) not in (None, "", False)})},
                 "status_stumm": list(self.status_muted),
                 "status": [{**{k: s[k] for k in ("id", "schluessel", "sha256", "groesse", "at")}, "an": list(s["an"])} for s in p.get("status_meine") or [] if s["bis"] > now]}
        if p.get("name"):
            first["name"] = p["name"]
        if self.status_choice:
            first["status_auswahl"] = self.status_choice
        return [first] + ([{"bild": p["me"]}] if p.get("me") else []) + [{"kontaktbilder": {n: v}} for n, v in (p.get("kontaktbilder") or {}).items() if v]

    def _heard_own_state(self, data):
        """From another device of mine (under the lock): what is empty here is filled, nothing here is replaced or emptied."""
        p = self.profiles
        part = lambda key, kind: data[key] if isinstance(data.get(key), kind) else kind()
        if data.get("bitte"):
            p["stand_schuldig"] = True
        self._read_unsaid()
        for key, value in part("einstellungen", dict).items():
            if key in self.OWN_SETTINGS and key not in p and isinstance(value, bool):
                p[key] = value
                if key == "status_an" and not value:
                    p.pop("status_fremde", None)
        for name in part("blockiert", list):
            if isinstance(name, str) and name not in self.blocked:
                self.blocked[name] = int(time.time())
                self.not_checked(name)
                self._status_block(name)
        for cid, kept in part("gespraeche", dict).items():
            chat = self.chats.get(cid)
            if chat is None or chat.get("intern") or not isinstance(kept, dict):
                continue
            for key, value in kept.items():
                if key in self.OWN_CHAT and key not in chat:
                    chat[key] = value
                    if key == "gelesen_mid":
                        chat.pop("gelesen_hier", None)
                        self._told_so_far(chat)          # whether to say so was up to the device it was read on
        name = part("name", dict)
        if not any((p.get("name") or {}).values()) and any(isinstance(name.get(k), str) and name[k] for k in ("vorname", "nachname")):
            p["name"] = {k: str(name.get(k) or "")[:40] for k in ("vorname", "nachname")}
            p.setdefault("names", {})[self.username] = p["name"]
        if not p.get("me") and part("bild", str) and len(data["bild"]) <= PICTURE_MAX * 2:
            p["me"] = data["bild"]
        for name, value in part("kontaktbilder", dict).items():
            picture = {"vorschau": value}
            tidy_attachment(picture)
            if picture.get("vorschau") and len(picture["vorschau"]) <= PICTURE_MAX * 2 and not p.setdefault("kontaktbilder", {}).get(name):
                p["kontaktbilder"][name] = value
        for name in part("status_stumm", list):
            if isinstance(name, str) and name not in self.status_muted:
                self._status_mute(name, True)
        if not self.status_choice and part("status_auswahl", dict):
            self._status_choose(data["status_auswahl"])
        for status in part("status", list):
            if isinstance(status, dict):
                self._own_status({**status, "t": "status_eigen"})
        return [{"chat": None, "settings": True}]

    def _history(self):
        """What a new device of mine gets, and a backup (sicherung.py). Under the lock."""
        return {"chats": {c: {**{k: chat.get(k) for k in ("title", "bild", "stumm", "verschwinden", "verschwinden_kann")}, "messages": [m for m in chat["messages"] if not m.get("morse")]}
                          for c, chat in self.visible_chats().items() if c not in (CALLS, NOTES) and not is_fedi_id(c)},
                "notizen": self.notes_all(),          # by itself: LiChat 1.1 would take it for a group
                "fediverse": self._fedi_history(),
                "profile": {k: v for k, v in self.profiles.items() if k not in (
                    "sicherung", "rueckkehr", "rueckkehr_offen", "geraete_hinaus", "liste_ungesehen", "gegenstueck", "eigen_vorab", "wort_schuldig", "rueckkehrer", "wiederhergestellt", "gekoppelt", "geraete_ok", "geraetename", "verlauf_offen", "ausstehend", "erledigt", "aenderungen", "nachgeholt",
                    "verfrueht", "voraus", "zugestellt_offen", "gelesen_offen", "bild_offen", "nachtraege", "kennungen", "koppler", "koppler_an", "listen", "listen_streit", "liste", "liste_fremd", "geraete_fehlen", "fraglich", "listen_fragen", "geraete_weg",
                    "adressen", "adresse_vorrat", "vorrat_kann", "ganz_kann", "adresse_fremd", "vorrat_ganz", "zustellung_neu", "zustellung_warten", "anfrage_neu",
                    "anfrage_warten", "lesemarken", "ohne_schluessel", "ausstehend_was", "nicht_gepasst", "fern_personen", "stand_gefragt", "stand_schuldig", "verlauf_schuldig", "eigen_wartet", "geraete_unbestaetigt", "geraete_unbestaetigt_offen", "liste_fremd_gelesen", "geraete_zurueck_gesehen", "geraete_durch", "eigen_neu", "beitritte_weg", "notizen_gefragt", "notizen_schuldig", "notizen_da", "notizen_gebeten", "anhang_grenze", "konto_loeschen", *nachfragen.HERE, *STATUS_HERE,
                    *FEDI_HERE)}}

    def send_history(self, device):
        """Everything I have – conversations with their messages, names, pictures, settings – once to my new device:
        sealed with a fresh key, put on the server as an attachment, the key only inside my devices' own group."""
        cid = self.own_group_id()
        if not cid:
            return False
        import zlib
        with self.lock:
            archive = self._history()
        data = zlib.compress(json.dumps(archive, ensure_ascii=False).encode(), 9)
        key, nonce = os.urandom(32), os.urandom(12)
        sealed = nonce + AESGCM(key).encrypt(nonce, data, self.HISTORY_MAGIC)
        if len(sealed) > ATTACHMENT_MAX:
            raise HistoryTooBig("Der Verlauf ist zu groß für eine Übertragung")
        try:
            attachment = json.loads(self.server.raw("PUT", "/v1/anhaenge", sealed))["id"]
        except LiChatError as error:
            if error.status == 413:
                raise HistoryTooBig(str(error)) from error
            raise
        self._group_message(cid, {"t": "verlauf", "fuer": device, "id": attachment, "schluessel": b64(key),
                                  "sha256": hashlib.sha256(sealed).hexdigest()})
        return True

    def send_device_word(self):
        """into my devices' own group, before the history – which devices are mine, with the number and the hash of the
        list entry that names them. N trusts it only from the key whose checkvalue matches, and only once; with a list the devices
        count as they stand at that entry, without one the keys named here."""
        cid = self.own_group_id()
        if not cid or cid not in self._groups() or not self.targets(cid):
            return False
        with self.lock:
            known = self._known_list(self.username)
            keys = sorted(self._confirmed_keys())
        nummer, letzter = (known[1], b64(known[2])) if known else (0, "")
        try:
            self._group_message(cid, {"t": "geraetewort", "geraete": keys, "nummer": nummer, "letzter": letzter})
        except LiChatError:
            return False          # owed, re-sent with the next fetch once the N side tracks it
        return True

    def _words_owed(self):
        """The keys of the devices that still wait for the word (under the lock). Before 1.5 was out it was one device by its number, its key beside it."""
        owed = self.profiles.get("wort_schuldig") or []
        if isinstance(owed, str):
            key = self.profiles.get("wort_schluessel")
            owed = [key] if key else []
        return list(owed)

    def _owe_word(self, key, owe=True):
        """Under the lock. Each for itself: a second device let in while the first still waits must not take its word away."""
        owed = [k for k in self._words_owed() if k != key] + [key] * owe
        self.profiles.pop("wort_schluessel", None)
        if owed:
            self.profiles["wort_schuldig"] = owed
        else:
            self.profiles.pop("wort_schuldig", None)
        self.save()

    def _owed_word(self):
        """the device word stays owed until the new device is in my own group and my signed list actually names
        it – only then does its number point at an entry that lists it. Re-tried each fetch until it goes out. By the key I compared, not by
        what the server names."""
        with self.lock:
            owed = [] if self.profiles.get("rueckkehr_offen") else self._words_owed()
        for key in owed:
            with self.lock:
                mine, known, cid = unb64(key) in self._my_keys(), self._known_list(self.username), self.own_group_id()
                there = cid and cid in self._groups() and any(bytes(k) == unb64(key) for _, k in self.device.identities(bytes.fromhex(cid)))
            if mine and (not there or known and unb64(key) not in {bytes(d) for d in known[4]}):
                continue              # not in yet – keep owing (never send a word that cannot be adopted, or that it cannot read)
            if not mine or self.send_device_word():          # (signed out again meanwhile: nobody waits for it)
                with self.lock:
                    self._owe_word(key, owe=False)

    def owe_history(self, device):
        """a7b6ed98: that device is in and lacks my history. Written down before it goes out, so that neither a break nor the end of
        LiChat loses it. {device: {"ab": not before, "mal": how often tried}}, only on this device."""
        with self.lock:
            self._history_as_now()
            self.profiles.setdefault("verlauf_schuldig", {})[device] = {"ab": 0, "mal": 0}
            self.save()

    def _history_as_now(self):
        """LiChat 1.2 and 1.3 wrote it down as [[device, key]] (under the lock)."""
        owed = self.profiles.get("verlauf_schuldig")
        if isinstance(owed, list):
            self.profiles["verlauf_schuldig"] = {entry[0]: {"ab": 0, "mal": 0} for entry in owed}

    def history_now(self):
        """Right away; what fails follows with a later fetch."""
        try:
            self._owed_history()
        except (LiChatError, ValueError, OSError):
            pass

    def history_owed(self, device):
        return device in (self.profiles.get("verlauf_schuldig") or {})

    def _owed_history(self):
        """What a device of mine still has to get from here. Only to one that is confirmed and stands in my own group."""
        if not self.profiles.get("verlauf_schuldig"):
            return
        with self.lock:
            self._history_as_now()
        if not self._history_sending.acquire(blocking=False):
            return          # it is just going out – also when that itself fetches first (_catch_up_first)
        try:
            self._send_owed_history()
        finally:
            self._history_sending.release()

    def _send_owed_history(self):
        now = time.time()
        due = [d for d, e in dict(self.profiles.get("verlauf_schuldig") or {}).items() if not 0 < e["ab"] - now <= HISTORY_LATEST_S]
        if not due:
            return
        listed = self.directory(self.username)
        for device in due:
            if device not in listed or listed[device] not in self._my_keys():
                self._history_settled(device)          # signed out meanwhile, or never let in
                continue
            with self.lock:          # counted first: whatever happens now, the next try waits
                owed = self.profiles["verlauf_schuldig"][device]
                owed.update(ab=int(now + min(HISTORY_LATEST_S, 60 * 4 ** min(owed["mal"], 8))), mal=owed["mal"] + 1)
                self.save()
            try:
                cid = self.own_group()
                if cid not in self._groups() or listed[device] not in {bytes(k) for k in self.device.device_keys(bytes.fromhex(cid), self.username)} \
                        or device not in self.targets(cid) or not self.send_history(device):
                    continue          # not in there yet (_keep_own_devices)
            except HistoryTooBig as error:
                with self.lock:
                    self._aside.append({"chat": None, "problem": f"Dein neues Gerät bekommt den Verlauf nicht: {error}", "zeigen": True})
            except (LiChatError, ValueError, OSError):
                continue
            self._history_settled(device)

    def _history_settled(self, device):
        with self.lock:
            owed = self.profiles.get("verlauf_schuldig") or {}
            owed.pop(device, None)
            if not owed:
                self.profiles.pop("verlauf_schuldig", None)
            self.save()

    def _history_due(self):
        """The history a new device still has to fetch. Its key came in a packet that can be read only once, so it is kept
        (sealed, „verlauf_offen“) until the download worked – a server error only means: again with the next fetch."""
        with self.lock:
            data = self.profiles.get("verlauf_offen")
        if not data:
            return []
        try:
            sealed = self.server.raw("GET", f"/v1/anhaenge/{data['id']}")
            with self.lock:
                if self.profiles.get("verlauf_offen") != data:
                    return []          # another process was faster
                news = self._take_history(data, sealed)
                self.profiles.pop("verlauf_offen", None)
                self.save()
            return news
        except Exception as error:
            if isinstance(error, LiChatError) and error.status not in (404, 410) and not isinstance(error, HistoryBroken):
                return []              # no connection, server trouble: later
            with self.lock:
                self.profiles.pop("verlauf_offen", None)
                self.save()
            return [{"chat": None, "problem": "Der Verlauf vom anderen Gerät ließ sich nicht übernehmen"}]

    def _take_history(self, data, sealed):
        """On the new device: the history from my other device, merged in front of what came since."""
        import zlib
        if hashlib.sha256(sealed).hexdigest() != data.get("sha256"):
            raise HistoryBroken("Verlauf verändert – nicht übernommen")
        archive = cleaned(json.loads(zlib.decompress(AESGCM(unb64(data["schluessel"])).decrypt(sealed[:12], sealed[12:], self.HISTORY_MAGIC))))
        for cid, old in archive.get("chats", {}).items():
            chat = self.chats.setdefault(cid, {"title": "", "roster": {}, "messages": []})
            kept = [m for m in chat["messages"] if m.get("text") != "Ältere Nachrichten gibt es nur auf deinen anderen Geräten."]
            known = {m.get("mid") for m in old.get("messages") or [] if m.get("mid")}
            theirs = list(old.get("messages") or [])
            # out of a backup there may be older ones here than the other device has
            chat["messages"] = merged(kept, theirs) if self.profiles.get("rueckkehr") else theirs + [m for m in kept if not m.get("mid") or m["mid"] not in known]
            for key in ("title", "bild", "verschwinden", "verschwinden_kann"):
                if old.get(key) and not chat.get(key):
                    chat[key] = old[key]
            self._read_so_far(chat, theirs)          # until my other device says how far I read
            if old.get("stumm"):
                chat["stumm"] = True
            for m in chat["messages"]:
                if m.get("status") == "wartet":
                    m["status"] = "gesendet"       # the other device was still sending it – it does that, not this one
            self._once_each(chat)
        self._take_notes(archive.get("notizen"))
        self._take_fedi_history(archive.get("fediverse"))
        profile = archive.get("profile", {})
        for key, value in profile.items():
            if key == "kontakte" and isinstance(value, dict):
                self.profiles[key] = {**value, **(self.profiles.get(key) or {})}          # what I decided here holds
            elif key in ("people", "names") and isinstance(value, dict):
                self.profiles.setdefault(key, {}).update(value)
            elif key not in self.profiles or self.profiles.get(key) in (None, {}, ""):
                self.profiles[key] = value
        return [{"chat": None, "synced": True}]

    def my_devices(self):
        """My devices: [{device, since, this, name, bestaetigt}] – the time each signed in; a name only for this one (it stays here)."""
        listed, keys = self.server.call("GET", "/v1/devices")["devices"], self.directory(self.username)
        with self.lock:
            sure = {d: self._confirmed_number(k) for d, k in keys.items()}
        return [{"device": d["device"], "since": d.get("created", 0), "this": d["device"] == self.device_id, "bestaetigt": sure.get(d["device"], True),
                 "name": self.profiles.get("geraetename", "") if d["device"] == self.device_id else ""} for d in listed]

    def remove_my_device(self, device):
        """Signs out another of my devices and takes it out of every conversation – it reads nothing that follows."""
        if device == self.device_id:
            raise LiChatError("Dieses Gerät meldest du in seinen eigenen Einstellungen ab")
        self.own_list(without=device)
        self.server.call("DELETE", f"/v1/devices/{device}")
        self.sync_own_devices()

    def sync_own_devices(self):
        """Every conversation holds exactly my devices from the directory: new ones are added (MLS), signed-out ones
        taken out. Cheap when nothing changed (one directory call). Returns how many conversations changed. One that fails keeps
        none of the others waiting; it is told at the end."""
        if self.profiles.get("rueckkehr_offen"):
            return 0                 # not said yet which are mine: nobody comes in, nobody goes out
        self.own_list()              # first the list others check, then the invitations
        listed = self.directory(self.username)
        mine = self._my_keys()
        changed, failed = 0, None
        for cid in list(self.chats):
            chat = self.chats[cid]
            if chat.get("removed") or cid not in {bytes(c).hex() for c in self.device.conversations()}:
                continue
            try:
                changed += self._sync_one(cid, listed, mine)
            except LiChatError as error:
                if refused(error) or not self._is_far(cid):
                    failed = failed or error
                    continue
                self._own_tried = time.time() - 3300        # another server is out of reach: once more in five minutes, the rest goes on
                self._off_tried = (self._off_tried[0], time.time() - 3300)
        if failed:
            raise failed
        return changed

    def _sync_one(self, cid, listed, mine):
        chat, changed = self.chats[cid], 0
        have = set(chat["roster"].get(self.username, []))
        missing = sorted(d for d in set(listed) - have if listed[d] in mine)
        known = self._known_list(self.username)
        stay = (set(listed.values()) | {bytes(k) for k in (known[4] if known else [])}) - self._taken_off().keys() - self._put_out()     # on my list: not the server's to take out (715c1e55)
        if chat.get("intern"):
            stay &= mine
        gone_keys = [bytes(k) for k in self.device.device_keys(bytes.fromhex(cid), self.username) if bytes(k) not in stay]
        if chat.get("intern"):
            with self.lock:
                self._tell_unconfirmed(set(gone_keys) & set(listed.values()))
        numbers = (self.profiles.get("kennungen") or {}).get(self.username, {})
        def signed_out(cid=cid):
            conversation = bytes.fromhex(cid)
            for key in map(bytes, self.device.device_keys(conversation, self.username)):
                if key not in stay:
                    rest = self.targets(cid)
                    roster = {**self.chats[cid]["roster"]}
                    roster[self.username] = [d for d in roster.get(self.username, []) if d in listed or d in numbers and unb64(numbers[d]) in stay]
                    return {"commit": self.device.remove_device(conversation, key), "rest": rest, "roster": roster}
            return None
        for _ in gone_keys:
            self._change(cid, signed_out)
        packages, whole = {}, self._is_far(cid)
        for device in missing:
            if time.time() - self._older_own.get((cid, device), 0) < 3600 and not self._own_knows(listed[device]):
                continue
            for number, package in self._packages_of(self.username, device, whole):
                owner, key = self._package_owner(package, self.username)
                if number == device and owner == (self._whole_name(self.username) if whole else self.username) and listed.get(device) == bytes(key):
                    packages[device] = package

        def signed_in(cid=cid, packages=packages):
            conversation = bytes.fromhex(cid)
            here = {bytes(k) for k in self.device.device_keys(conversation, self.username)}
            adding = sorted(d for d in packages if listed[d] not in here)     # another of my devices may have been quicker
            if not adding:
                return None
            self._fits(cid, [(self.username, packages[d]) for d in adding])
            rest, roster = self.targets(cid), {**self.chats[cid]["roster"]}
            roster[self.username] = sorted(set(roster.get(self.username, [])) | set(adding))
            commit, welcome = self._invite(conversation, [(self.username, packages[d]) for d in adding])
            return {"commit": commit, "welcome": welcome, "rest": rest, "neu": adding, "roster": roster, "gruss": "liste"}
        if packages:
            try:
                self._change(cid, signed_in)
            except OlderLiChat:             # it comes in once it is up to date; the other conversations do not wait for it
                self._older_own.update({(cid, d): time.time() for d in packages})
                packages = {}
        if packages or gone_keys:
            changed += 1
        return changed

    def _keep_own_devices(self):
        """After each fetch: a device of mine that is missing somewhere comes in by itself – its LiChat was too old for a conversation
        when it was linked, or there was no connection. And one that is off my list goes out of every conversation it is still in.
        Looked for without the server; tried once an hour, at once when that device says that it is up to date (_heard_address) or
        when another one came off my list."""
        if self.profiles.get("rueckkehr_offen"):
            return
        with self.lock:
            off = frozenset(self._taken_off()) | self._put_out()
            look_missing = time.time() - self._own_tried >= 3600
            look_off = off and (off != self._off_tried[0] or time.time() - self._off_tried[1] >= 3600)
            if not look_missing and not look_off:
                return
            known = self._known_list(self.username)
            # confirmed here and not on the list yet: writing it had failed
            mine = ({bytes(k) for k in (known[4] if known else [])} | {unb64(k) for k in self.profiles.get("geraete_ok") or []}) - off
            groups = self._groups()
            here = [{bytes(k) for k in self.device.device_keys(bytes.fromhex(cid), self.username)}
                    for cid, chat in self.chats.items() if cid in groups and not chat.get("removed") and chat["roster"]]
            missing = look_missing and any(mine - keys for keys in here)
            too_many = look_off and any(off & keys for keys in here)
        if too_many:
            self._off_tried = (off, time.time())
        if missing:
            self._own_tried = time.time()
        if missing or too_many:
            try:
                self.sync_own_devices()
            except Exception:
                if too_many:            # broken off: once more in five minutes
                    self._off_tried = (off, time.time() - 3300)
                raise

    @property
    def username(self):
        return self.info["username"]

    @property
    def device_id(self):
        return self.info["device"]

    # ------------------------------------------------------------------------------------------ storage

    def _disk_mark(self):
        try:
            stat = (self.folder / "state.bin").stat()
            return stat.st_mtime_ns, stat.st_size, stat.st_ino
        except FileNotFoundError:
            return None

    def _reload_if_changed(self):
        """Another process saved since we last looked: take its state (device, chats, pictures) before changing anything."""
        if self._disk_mark() == getattr(self, "_seen", None) and not (self.folder / SET_MARK).exists():
            return
        self._seen = UNSEEN             # until it is read to its end
        self._load()

    def _load(self):
        self._written = None
        self._read_whole = False        # an error on the way: what is in memory may be ahead of the disk, so read again next time
        finish_set(self.folder)
        device = lichat_core.Device.load((self.folder / "state.bin").read_bytes(), self.key)
        chats = self._unseal("chats.bin", CHATS_MAGIC, {})
        self.profiles = self._unseal("profile.bin", PROFILE_MAGIC, {"me": None, "people": {}, "nur_verglichen": True})
        if not self.profiles.get("nur_verglichen"):
            # Until 1.2 a pasted link counted like a scanned one (3f182326). Nobody can tell them apart now: taken back once, on this device
            # only. Saved together with whatever is saved next, so a start that breaks off does it again, and one that was saved never does.
            for name in self.contacts:
                self.not_checked(name)
            self.profiles["nur_verglichen"] = True
        self.device, self.chats = device, chats          # all three or none, as they were saved
        self._find_laid()
        self._read_whole = True

    def _mine(self, cid, mid):
        """One of my messages, looked up again (after a reload the old dict is gone)."""
        message = self.find_message(cid, mid)
        if message is None:
            raise LiChatError("Diese Nachricht gibt es nicht mehr")
        return message

    def _may_leave(self, cid, message):
        """Never out of here any more: deleted, called back, or in a conversation deleted since (0358fb11)."""
        return (message is not None and not message.get("geloescht") and not message.get("zurueckgerufen")
                and not self.chats[cid].get("geloescht", 0) >= max(message.get("at", 0), 2))

    def _unseal(self, name, magic, empty):
        path = self.folder / name
        if not path.exists():
            return empty
        sealed = path.read_bytes()
        if not sealed.startswith(magic):
            raise LiChatError(f"{name} ist beschädigt")
        body = sealed[len(magic):]
        return json.loads(AESGCM(self.key).decrypt(body[:12], body[12:], magic))

    def _sealed(self, magic, plain):
        nonce = os.urandom(12)
        return magic + nonce + AESGCM(self.key).encrypt(nonce, plain, magic)

    def _seal(self, name, magic, data):
        write_private(self.folder / name, self._sealed(magic, json.dumps(data, ensure_ascii=False).encode("utf-8", "replace")))

    def save(self):
        """The core's state first, then the chats – both before anything is acknowledged on the server. All three or none
        (write_set): a state ahead of its chats would lose the messages in between. The core's state is always written; a history or a profile that is
        the same as last time stays as it lies, with a long history that is most of the work (d4840b5a)."""
        finish_set(self.folder)             # before looking: it may still put one of them in its place
        files, now, last = [("state.bin", bytes(self.device.save(self.key)))], {}, getattr(self, "_written", None) or {}
        self._written = None                # whatever happens on the way: next time all of it
        for name, magic, data in (("chats.bin", CHATS_MAGIC, self.chats), ("profile.bin", PROFILE_MAGIC, self.profiles)):
            plain = json.dumps(data, ensure_ascii=False).encode("utf-8", "replace")
            now[name] = hashlib.sha256(self.key + plain).digest()          # only here in memory
            files.append((name, None if last.get(name) == now[name] and still_lies(self.folder / name) else self._sealed(magic, plain)))
        write_set(self.folder, files)
        self._written = now

    # ------------------------------------------------------------------------------------------ conversations

    def chat(self, ref):
        """A chat by its short id (or a longer prefix of it); one of the Fediverse by its address, with or without „fedi:“."""
        whole = "fedi:" + ref.lower().removeprefix("fedi:").removeprefix("@")
        if whole in self.chats:              # „fedi:…#1234“ is another account at the same address
            return whole
        found = [c for c in self.chats if c.startswith(ref.lower())]
        if len(found) != 1:
            raise LiChatError(f"Kein eindeutiges Gespräch „{ref}“")
        return found[0]

    def directory(self, username):
        """The user's devices and public keys, as the server lists them ({} when the name is unknown)."""
        try:
            if far(username):
                return self._directory_far(username)
            return {d["device"]: unb64(d["identity"]) for d in self.server.call("GET", f"/v1/users/{urllib.parse.quote(username)}")["devices"]}
        except LiChatError as error:
            if error.status == 404:
                return {}
            raise

    def start(self, usernames, title=""):
        """A conversation with these people (all their devices). Every claimed key package must belong to the user and
        the device the directory names – the server cannot slip in a device of its own."""
        others = sorted({u for u in map(self._name_here, usernames) if u and u != self.username})
        if not others:
            raise LiChatError("Mit wem? Mindestens eine andere Person")
        self._check_names(others)
        roster, packages, left = self._claim(others, any(map(far, others)))
        roster[self.username] = [self.device_id]
        with self.lock:
            conversation, welcome = self._invite(None, packages)
            conversation = bytes(conversation)
            cid = conversation.hex()
            self.chats[cid] = {"title": title, "roster": roster, "messages": [], **({"ordnung": self.device.home} if any(map(far, roster)) else {})}
            self._say_left_out(cid, left)
            notes = [{"t": "roster", "devices": roster, "title": title}]
            if any(map(far, roster)) and self.profiles.get("zustellung"):
                notes.append({"t": "zustellung", **self.profiles["zustellung"]})       # so they can answer
            if self.profiles["me"]:
                notes.append({"t": "profile", "bild": self.profiles["me"]})
            if self.profiles.get("name"):
                notes.append({"t": "name", **self.profiles["name"]})
            # On the disk with the conversation (bc96474d): broken off right here, nobody in it would ever read a word, and nothing would say so.
            targets, out, first = self.targets(cid), self.profiles.setdefault("ausstehend", []), b64(WELCOME + bytes(welcome))
            out.append({"to": targets, "blob": first})
            for note in notes:
                out.append({"to": targets, "blob": b64(MLS + bytes(self._encrypted(cid, note)))})
                self.profiles.setdefault("ausstehend_was", {})[digest(out[-1]["blob"])] = self._how_noted(cid, note)
            self.save()
        self._pause.begun(cid)
        try:
            self._send_out(first)
            self.sync_own_devices()      # my other devices belong in it too (card da5cbfcb)
        except LiChatError as error:
            if refused(error):
                raise
            # The conversation is there: what is left goes out with the next connection, and before anything written in it (_in_order).
        return cid

    def _say_left_out(self, cid, names):
        for name in names:
            line = self._system(self.chats[cid], self._left_out(name))
            self._aside.append({"chat": cid, "system": line["text"]})

    def _left_out(self, name):
        return LEFT_OUT.format(name=self.display(name))

    def _wrong_key(self, name, detail=None):
        """The key the server handed out is none, or not this person's: nobody is added, and it is not made light of."""
        return LiChatError(WRONG_KEY.format(name="Dein Gerät" if name == self.username else self.display(name)), detail=detail)

    def _no_key(self, name):
        return LiChatError(MY_NO_KEY if name == self.username else NO_KEY.format(name=self.display(name)))

    def _package_owner(self, package, name):
        try:
            return lichat_core.Device.key_package_owner(package)
        except ValueError as error:
            raise self._wrong_key(name, repr(error)) from None

    def _claim(self, users, whole=False):
        """[whole]: with the whole address, for a conversation across servers. One key package per device of each user – each checked against the directory (name and identity key) and against
        the person's own list of devices. → (roster, [(person, package)], whose devices were left out)"""
        roster, packages, left = {}, [], []
        for user in users:
            listed = self.directory(user)
            claimed = self._packages_of(user, whole=whole)
            if not claimed and whole and not far(user):
                raise LiChatError(NOT_READY.format(name=self.display(user)))
            if not claimed:
                raise self._no_key(user)
            allowed = self._allowed_now(user)
            for device, package in claimed:
                owner, key = self._package_owner(package, user)
                if owner != (self._whole_name(user) if whole else user) or listed.get(device) != bytes(key):
                    raise self._wrong_key(user)
                if allowed is not None and bytes(key) not in allowed:
                    left += [user] * (user not in left)
                    continue
                roster.setdefault(user, []).append(device)
                packages.append((user, package))
            if user not in roster:
                raise LiChatError(f"Von {self.display(user)} ist gerade kein bestätigtes Gerät erreichbar")
        return roster, packages, left

    # ------------------------------------------------------------------------------------------ groups (card d45b319a)

    def add(self, cid, usernames):
        """Adds people to a conversation: the commit to everyone so far, the welcome to the new devices, then the new
        roster (with the group's name and picture) to all. Newcomers read only what comes after (MLS)."""
        chat = self.chats[cid]
        if chat.get("removed"):
            raise LiChatError("Du bist nicht mehr in diesem Gespräch")
        new = sorted({u for u in map(self._name_here, usernames) if u and u != self.username and u not in chat["roster"]})
        if not new:
            raise LiChatError("Wen hinzufügen? Die Person ist schon dabei")
        self._must(cid, "hinzufuegen")
        self._check_names(new)      # before anything changes – an unknown name leaves the group as it was (Michelle 4da136eb)
        whole = self._is_far(cid)
        if not whole and any(map(far, new)):
            self._all_ready(cid)
            whole = True
        claimed = {name: self._claim([name], whole) for name in new}

        def plan():
            names = [n for n in new if n not in self.members(cid)]      # someone else may have been quicker
            if not names:
                return None
            people = [p for n in names for p in claimed[n][1]]
            self._fits(cid, people)
            rest, roster = self.targets(cid), {**self.chats[cid]["roster"]}
            for name in names:
                roster.update(claimed[name][0])
            commit, welcome = self._invite(bytes.fromhex(cid), people)
            return {"commit": commit, "welcome": welcome, "rest": rest, "neu": sorted(d for n in names for d in claimed[n][0][n]),
                    "roster": roster, "gruss": "alles",
                    "zeilen": [f"Du hast {self.display(n)} hinzugefügt." for n in names] + [self._left_out(n) for n in names if claimed[n][2]]}
        self._change(cid, plan)

    # Changing a group in order (5f2fec5e). Two devices that changed it at the same moment each went on with their own
    # change, and the group had split for good. Now a change is only prepared (core: pending), then the server's list says
    # whether it is the first of this epoch. If not, the first one is taken over and mine made anew on top of it.
    # A change under way is kept in profiles["aenderungen"] (also over a restart: the server may have said yes already).

    BUSY = "Die Gruppe wird gerade von anderen geändert. Versuch es gleich noch einmal"

    def _change(self, cid, plan, leaving=False):
        """[plan] (under the lock, called again when someone else was quicker): prepares the change in the core and says
        what follows from it – or None, nothing left to do. {"commit", "rest": who gets it, "roster", and for newcomers
        "welcome", "neu": their devices; "zeilen": grey lines, "gruss": what everyone is told then: "liste" | "alles"}."""
        self._catch_up_first()        # what is in my mailbox was written before the changes I may have missed
        with self.lock:
            self._settle(cid)
            if self._is_far(cid):
                self._catch_up(cid, strict=True)       # out of reach: said now, before a change is under way and nothing can be written
            for _ in range(10):
                if self.chats[cid].get("removed") and not leaving:
                    raise LiChatError("Du bist nicht mehr in diesem Gespräch")
                self._complete_roster(cid)
                try:
                    made = plan()
                except PermissionError:            # the roles there do not allow it (rollen.py), or not any more
                    raise LiChatError(ONLY_ADMINS) from None
                if made is None:
                    return False
                record = {**made, "epoche": self.device.turn(bytes.fromhex(cid))[1], "commit": b64(MLS + bytes(made["commit"]))}
                if made.get("welcome"):
                    record["welcome"] = b64(WELCOME + bytes(made["welcome"]))
                self.profiles.setdefault("aenderungen", {})[cid] = record
                self.save()
                if self._settle(cid):
                    break
            else:
                raise LiChatError(self.BUSY)
            try:
                self._send_out()
            except LiChatError:
                pass          # the change holds; it goes out with the next connection
        return True

    def _settle(self, cid):
        """Asks the server about the change under way, if there is one. False: someone else was first, theirs is taken over
        and mine dropped. Raises when the server cannot be asked – then it stays under way."""
        record = self.profiles.get("aenderungen", {}).get(cid)
        if not record:
            return True
        conversation = bytes.fromhex(cid)
        listing, epoch, access, following = self.device.turn(conversation) if cid in self._groups() else (b"", -1, b"", None)
        if following is None or epoch != record["epoche"]:
            self._drop_change(cid)        # a change from the mailbox came in between
            return False
        first = None
        if cid not in self._unordered:
            try:
                answer = self._order(cid, listing, {
                    "epoche": epoch, "zugang": bytes(access).hex(), "naechster": bytes(following).hex(), "aenderung": record["commit"]})
                first = None if answer.get("dran") else unb64(answer["aenderung"])
            except LiChatError as error:
                # A server without the list (404), or one whose list does not fit this device (403): as it was before it.
                if not refused(error):
                    raise
        self._unordered.discard(cid)
        if first is None:
            self._finish(cid, record)
            return True
        self._drop_change(cid)
        if self._take_change(cid, first):
            self._catch_up(cid)
        else:
            self._unordered.add(cid)
        self.save()
        return False

    def _groups(self):
        return {bytes(c).hex() for c in self.device.conversations()}

    def _drop_change(self, cid):
        self.profiles.get("aenderungen", {}).pop(cid, None)
        if cid in self._groups():
            self.device.withdraw(bytes.fromhex(cid))

    def _finish(self, cid, record):
        """My change holds: this device goes over to it, and everything the others need is kept until it is out."""
        conversation, chat = bytes.fromhex(cid), self.chats[cid]
        self.device.accept(conversation)
        self.profiles["aenderungen"].pop(cid, None)
        self._remember_all(chat)
        self._who_is_in(chat, record["roster"])
        chat["roster"] = record["roster"]
        chat.pop("luecken", None)
        self._still_leaving(cid)
        if any(map(far, chat["roster"])):
            chat.setdefault("ordnung", self.device.home)          # the first ones from elsewhere: the list stays where it is
        for line in record.get("zeilen") or []:
            self._system(chat, line)
        out = []
        if record["rest"]:
            out.append({"to": record["rest"], "blob": record["commit"]})
        if record.get("welcome"):
            out.append({"to": record["neu"], "blob": record["welcome"]})
        notes = []
        if record.get("gruss"):
            notes.append({"t": "roster", "devices": chat["roster"], "title": chat.get("title", "")})
            if chat.get("intern"):
                notes[0]["intern"] = True      # a third device knows it as my devices' group, never shown
            if chat.get("bild"):
                notes.append({"t": "gruppenbild", "bild": chat["bild"], "bisher": True})      # as it was: nobody changed it
            notes += self._vanish_note(chat)
        if record.get("gruss") == "alles":
            chat["gebracht"] = int(time.time())
            if self.profiles["me"]:
                notes.append({"t": "profile", "bild": self.profiles["me"]})
            if self.profiles.get("name"):
                notes.append({"t": "name", **self.profiles["name"]})
        everyone = self.targets(cid)
        for note in notes if everyone else []:
            out.append({"to": everyone, "blob": b64(MLS + bytes(self.device.encrypt(conversation, self._payload(self._outward(cid, note)))))})
            self.profiles.setdefault("ausstehend_was", {})[digest(out[-1]["blob"])] = self._how_noted(cid, note)       # not in there: an older LiChat could not send it
        self.profiles.setdefault("ausstehend", []).extend(out)
        self.save()

    def _take_change(self, cid, blob):
        """A change from the server's list. False: this device cannot use it."""
        record = self.profiles.get("aenderungen", {}).get(cid)
        if record and unb64(record["commit"]) == blob:
            self._finish(cid, record)          # my own – only the answer had got lost
            return True
        try:
            conversation, epoch, change = lichat_core.Device.about(blob[1:])
            if blob[:1] != MLS or not change or bytes(conversation).hex() != cid:
                return False
            received = self._read(blob[1:])
        except PermissionError as error:
            self._aside.append(self._not_taken(cid, error, blob))
            return False
        except Exception:
            return False
        self.profiles.get("aenderungen", {}).pop(cid, None)
        self._know(blob)          # it still comes by mail, too
        self._aside += self._take(received)
        if received["kind"] == "changed":
            try:
                self._complete_roster(cid, received["sender"])
            except LiChatError:
                self._owe_roster.add(cid)        # the change itself is taken: only the list is still to come
                raise
            finally:
                self._aside += self._ahead_now(cid)          # before the next change: two or three on, and its keys are gone
        return True

    def _catch_up(self, cid, strict=False, to=None):
        """Takes over the changes this device has missed. Returns how many. [strict]: raises when another server is out of reach.
        [to]: only up to this epoch – the packet to be read was written in it, and the core keeps the keys of three rounds."""
        count = 0
        while cid in self._groups() and count < 1000:
            listing, epoch, access, _ = self.device.turn(bytes.fromhex(cid))
            if to is not None and epoch >= to:
                break
            try:
                change = self._order(cid, listing, {"epoche": epoch, "zugang": bytes(access).hex()}, again=True).get("aenderung")
            except LiChatError as error:
                if refused(error) or self._is_far(cid) and not strict:       # another server out of reach holds up nothing here
                    break
                raise
            if not change or not self._take_change(cid, unb64(change)):
                break
            count += 1
        return count

    def _complete_roster(self, cid, by=None, bare=False):
        """Who is in the group but not (with every device) in my list – after a change whose list has not come yet, or no
        longer fits because another change followed. The keys in the group say which devices they are."""
        chat = self.chats[cid]
        if chat.get("removed") or not (chat["roster"] or bare):      # just joined: the list is on its way
            return
        empty = not chat["roster"] and not chat.get("roster_vorher")          # filled one by one: nobody of them is new
        for name in self.members(cid):
            if name in (chat.get("gegangen") or []):
                continue                               # said goodbye, only not taken out yet
            keys = {bytes(k) for k in self.device.device_keys(bytes.fromhex(cid), name)}
            if len(keys) == len(set(chat["roster"].get(name, []))):
                continue
            try:
                devices = sorted(d for d, key in self.directory(name).items() if key in keys)
            except LiChatError as error:
                if not far(name):
                    raise
                if not refused(error):
                    self._owe_roster.add(cid)          # their server is out of reach: with a later fetch
                continue
            if not devices:
                continue
            if name not in chat["roster"] and by:
                line = self._system(chat, f"{self.display(by)} hat {self.display(name)} hinzugefügt.")
                self._aside.append({"chat": cid, "system": line["text"]})
            if not empty:
                self._who_is_in(chat, [name], more=True)
            chat["roster"][name] = devices

    TAKEN_IN_AGAIN = "hat dich wieder ins Gespräch aufgenommen – neue Nachrichten sind ab hier lesbar."
    NOT_FOLLOWED = ("wollte dich wieder ins Gespräch aufnehmen. LiChat hat das nicht übernommen, denn die Gruppe hat sich seitdem geändert. "
                    "Ein Verwalter kann dich wieder aufnehmen.")

    def take_in_again(self, cid, username, devices=None):
        """A member whose device reads nothing here any more – its state split off when two devices changed the group at
        the same moment (Michelle 02.11.: „konnte nicht entschlüsselt werden“ for days). Those devices out and in again in
        one commit, each with a fresh key package; the welcome replaces the stale group on their side (core: only forward,
        only from someone who was in it). Nobody sees „entfernt“ in between. [devices]: ids or their beginnings – only
        these (a device that is fine and runs an older LiChat would refuse the welcome); none named: all of theirs here.
        Returns the devices taken in again."""
        chat = self.chats[cid]
        if chat.get("removed"):
            raise LiChatError("Du bist nicht mehr in diesem Gespräch")
        username = self._name_here(username)
        if username == self.username:
            raise LiChatError("Dich selbst nimmt ein anderes Mitglied wieder auf")
        if username not in self.members(cid):
            raise LiChatError(f"{username} ist nicht in diesem Gespräch")
        conversation = bytes.fromhex(cid)
        listed = self.directory(username)
        here = {bytes(k) for k in self.device.device_keys(conversation, username)}
        if devices:
            chosen = []
            for start in devices:
                found = [d for d in listed if d.startswith(str(start).strip().lower())]
                if len(found) != 1:
                    raise LiChatError(f"Gerät „{start}“ von {username} {'nicht gefunden' if not found else 'nicht eindeutig'}")
                if listed[found[0]] not in here:
                    raise LiChatError(f"Gerät {found[0][:8]} von {username} ist in diesem Gespräch nicht dabei")
                chosen.append(found[0])
        else:
            chosen = [d for d in listed if listed[d] in here]
        allowed = self._allowed_now(username)
        chosen = sorted({d for d in chosen if allowed is None or listed[d] in allowed})
        if not chosen:
            raise LiChatError(f"Kein Gerät von {username} ist in diesem Gespräch")
        packages = {}
        for device in chosen:
            whole = self._is_far(cid)
            match = [p for d, p in self._packages_of(username, device, whole) if d == device]
            if not match:
                raise self._no_key(username)
            owner, key = self._package_owner(match[0], username)
            if owner != (self._whole_name(username) if whole else username) or listed[device] != bytes(key):
                raise self._wrong_key(username)
            packages[device] = match[0]

        def plan():
            here = {bytes(k) for k in self.device.device_keys(conversation, username)}
            still = [d for d in chosen if listed[d] in here]
            if not still:
                return None
            self._fits(cid, [(username, packages[d]) for d in still])
            roster = {**self.chats[cid]["roster"]}
            roster[username] = sorted(set(roster.get(username, [])) | set(still))
            commit, welcome = self.device.take_in_again(conversation, [listed[d] for d in still], [packages[d] for d in still])
            return {"commit": commit, "welcome": welcome, "rest": sorted(set(self.targets(cid)) - set(still)), "neu": still,
                    "roster": roster, "zeilen": [f"Du hast {username} neu aufgenommen."], "gruss": "alles"}
        if not self._change(cid, plan):
            raise LiChatError(f"{username} ist nicht in diesem Gespräch")
        return chosen

    def _group_message(self, cid, payload, line=None, status=None, leaving=False, still=None):
        """[still]: asked once more when all I had missed is here; no: nothing goes out → False."""
        chat = self.chats[cid]
        if chat.get("removed") and not leaving:
            raise LiChatError("Du bist nicht mehr in diesem Gespräch")
        kind = payload.get("t") if isinstance(payload, dict) else None
        self._in_order(cid, always=kind == "verlassen", kind=kind if isinstance(kind, str) else None, leaving=leaving)
        with self.lock:
            chat = self.chats[cid]
            if chat.get("removed") and not leaving:            # that is what I had missed
                raise LiChatError("Du bist nicht mehr in diesem Gespräch")
            if still is not None and not still():
                return False
            if line:
                self._system(chat, line)
            packet = self._encrypted(cid, payload)
            self.save()
            targets = self.targets(cid)
        if targets:                  # the last one in a group writes to nobody any more
            self._post(targets, b64(MLS + bytes(packet)), status)
        return True

    def rename(self, cid, title):
        """The group's name – only inside the conversation, never on the server."""
        self._must(cid, "benennen")
        title = str(title).strip()[:80]
        self._share(cid, "titel", title, f"Du hast die Gruppe „{title}“ genannt." if title else "Du hast den Gruppennamen entfernt.")

    def set_group_picture(self, cid, path, crop=Crop()):
        """The group's picture (512 px, without EXIF) – end-to-end like everything else; None removes it."""
        self._must(cid, "benennen")
        picture = b64(self.prepare_picture(path, crop)) if path else ""
        self._share(cid, "gruppenbild", picture or None, "Du hast das Gruppenbild geändert." if picture else "Du hast das Gruppenbild entfernt.")

    def out_of(self, by):
        """Why nothing can be written here any more; [by] is „removed“ of the conversation."""
        return "Du hast das Gespräch verlassen." if by == self.username else f"{self.display(by)} hat dich aus dem Gespräch entfernt."

    def leave(self, cid, successor=None):
        """Leaving: the others are told and the first of them takes this device out of the MLS group; here the
        conversation stays readable, nothing more can be written. [successor]: gets my office if nobody else has it (rollen.py)."""
        if self.username in (self.roles(cid) or {"verwalter": []})["verwalter"]:
            self._give_up_office(cid, successor)
        with self.lock:
            self._unsay_office(cid, self.username)
        self._group_message(cid, self._farewell(cid), "Du hast das Gespräch verlassen.")
        with self.lock:
            self.chats[cid]["removed"] = self.username
            self.save()

    def mute(self, cid, on):
        """Stummschalten: no notifications for this conversation – on all my devices (their own group)."""
        self._chat_setting(cid, "stumm", bool(on))

    def archive(self, cid, on):
        """Archiv: out of the list and without notifications (a mention still comes through) until I take it out again – new
        messages do not bring it back. On all my devices. What is archived is not pinned any more."""
        if on and self.chats[cid].get("angeheftet"):
            self.pin(cid, False)
        self._chat_setting(cid, "archiviert", int(time.time()) if on else None)

    def archived(self, cid):
        return bool((self.chats.get(cid) or {}).get("archiviert"))

    def quiet(self, cid):
        """No notification for what comes there: muted or archived."""
        return bool((self.chats.get(cid) or {}).get("stumm")) or self.archived(cid)

    def tone(self, cid):
        """The tone of this conversation: an id from shared/toene/raw/toene.json, „keiner“, or None – the general one."""
        value = (self.chats.get(cid) or {}).get("ton")
        return value if isinstance(value, str) and value else None

    def set_tone(self, cid, tone):
        self._chat_setting(cid, "ton", tone or None)

    def group_picture(self, cid):
        value = self.chats.get(cid, {}).get("bild")
        return unb64(value) if value else None

    # ------------------------------------------------------------------------------------------ profile pictures

    @staticmethod
    def prepare_picture(path, crop=Crop()):
        """The chosen square (from the middle, unless chosen), 512 px, JPEG – and nothing else from the file: no EXIF (place, camera, time)."""
        from PIL import Image
        image = Account._read_picture(path.read() if hasattr(path, "read") else Path(path).read_bytes())
        left, top, side = crop.square(*image.size)
        image = image.crop((left, top, left + side, top + side)).resize((PICTURE_PX, PICTURE_PX), Image.LANCZOS)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=82, optimize=True)
        return out.getvalue()

    def set_picture(self, path, crop=Crop()):
        """My picture (None: remove it), sent end-to-end into every conversation."""
        picture = b64(self.prepare_picture(path, crop)) if path else ""
        sends = []
        with self.lock:
            self.profiles["me"] = picture or None
            for cid, chat in self.chats.items():
                if chat.get("removed"):              # „Rundruf“, or I am no longer in it: nobody there to tell
                    continue
                if self._guarded(cid) or not self._pause.known(cid):
                    self._owe_mine(cid, not picture)       # once the person has decided, or I know that nothing is missing there
                    continue
                sends.append((self.targets(cid), self._encrypted(cid, {"t": "profile", "bild": picture})))
            self.save()
        for targets, packet in sends:
            if targets:
                self._post(targets, b64(MLS + bytes(packet)))
        self._tell_mine()

    # ------------------------------------------------------------------------------------------ contacts (89aae55d)

    @staticmethod
    def fingerprint(identities):
        """16 bytes of SHA-256 over a user's identity keys (sorted) – what a contact QR carries and scanning checks."""
        digest = hashlib.sha256(b"".join(sorted(bytes(i) for i in identities))).hexdigest()
        return digest[:32]

    def known_keys(self, username):
        """The identity keys of a person's devices as my conversations with them know them – not as the server says."""
        keys = set()
        for raw in self.device.conversations():
            if self.chats.get(bytes(raw).hex(), {}).get("removed"):
                continue
            keys |= {bytes(key) for user, key in self.device.identities(bytes(raw)) if user == username}
        return keys

    def contact_link(self, username=None):
        """A contact as a link (and QR): no phone number, only name, server and the keys' fingerprint. Somebody else's
        (47363330) says „weiter“ instead of „fp“: whoever gets it from me has not seen that person's own code – never
        verified, also in a LiChat that does not know the word yet. The fingerprint is of keys I know myself."""
        if username and username != self.username:
            known, shown = self.known_keys(username), self.display(username)
            if not known:
                raise LiChatError(f"LiChat kennt den Schlüssel von {shown} noch nicht. Beginne zuerst ein Gespräch.")
            try:
                listed = {bytes(k) for k in self.directory(username).values()}
            except LiChatError:
                listed = known          # no network: what I know
            if not listed:
                raise LiChatError(f"{shown} gibt es auf diesem Server nicht mehr")
            if not listed <= known:
                raise LiChatError(f"{shown} hat ein Gerät, das in eurem Gespräch noch fehlt. Versuch es später noch einmal.")
            short, _, address = username.partition("@")
            server = f"https://{address}" if address else self.info["server"]          # an older LiChat must not look for that name here
            return (f"lichat://kontakt?server={urllib.parse.quote(server, safe='')}&name={short}"
                    f"&weiter={self.fingerprint(listed)}{self._address_in_link(username)}")
        mine = self._known_list(self.username)       # what my devices say, not what the server lists
        fp = self.fingerprint(mine[4] if mine else list(self.directory(self.username).values()) or [bytes(self.device.identity_key())])
        konto = f"&konto={mine[0][:16].hex()}" if mine else ""       # stays the same whatever devices I get later
        key = self.connected and self.profiles.get("zustellung")
        zustell = f"&zustell={key['schluessel']}" if key else ""      # lets people on other servers write to me; not in a contact passed on
        return f"lichat://kontakt?server={urllib.parse.quote(self.info['server'], safe='')}&name={self.username}{konto}&fp={fp}{self._address_in_link(self.username)}{zustell}"

    @staticmethod
    def parse_link(text):
        """A pasted or scanned text: {"art": "kontakt", "server", "name", "fp"} | {"art": "einladung", "server", "code"} | None."""
        text = str(text).strip()
        match = re.match(r"^(https?://[^/\s]+)/e/([A-Za-z0-9-]{4,40})/?$", text)
        if match and LINK_SERVER.fullmatch(match.group(1)):
            return {"art": "einladung", "server": match.group(1), "code": match.group(2).upper()}
        match = re.match(r"^https?://[^/\s]+/g#([A-Za-z0-9_-]+)$", text) or re.match(r"^lichat://gruppe/?\?d=([A-Za-z0-9_-]+)$", text)
        if match:
            link = gruppenlink.unpack(match.group(1))
            return link and {"art": "gruppe", **link}
        parsed = urllib.parse.urlparse(text)
        if parsed.scheme != "lichat":
            return None
        query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        if not LINK_SERVER.fullmatch(query.get("server", "")) or parsed.netloc != "kontakt" and not LINK_CODE.fullmatch(query.get("code", "")):
            return None
        if parsed.netloc == "einladung":
            return {"art": "einladung", "server": query.get("server", ""), "code": query["code"].upper()}
        if parsed.netloc == "koppeln":
            return {"art": "koppeln", "server": query.get("server", ""), "code": query["code"].upper()}
        if parsed.netloc == "kontakt" and LINK_NAME.fullmatch(query.get("name", "").lower()):          # only names (1ede65eb)
            return {"art": "kontakt", "server": query.get("server", ""), "name": query["name"].lower(), "fp": query.get("weiter") or query.get("fp", ""),
                    "weiter": "weiter" in query, **({"konto": query["konto"]} if re.fullmatch("[0-9a-f]{32}", query.get("konto", "")) else {}),
                    **({"zustell": query["zustell"]} if re.fullmatch("[0-9a-f]{64}", query.get("zustell", "")) else {}),
                    **({"adresse": query["adresse"].lower()} if re.fullmatch(r"[A-Za-z0-9.-]{3,253}", query.get("adresse", "")) else {})}
        return None

    @property
    def contacts(self):
        return self.profiles.setdefault("kontakte", {})

    def not_checked(self, username):
        """Whatever I compared once does not hold any more (under the lock; the caller saves)."""
        if username in self.contacts:
            self.contacts[username] = {**self.contacts[username], "verifiziert": False}

    def add_contact(self, username, fingerprint=None, seen=False, source=None, konto=None):
        """Adds a contact – verified when the fingerprint from their QR matches the directory now. Not [seen], only heard
        (327fac86): it must match as well, but anybody could have played it – not verified. [konto]: the beginning of that
        person's list of devices, in their own code – it holds when they have other devices by now, and seen with my own eyes it
        settles whose list counts."""
        username = self._name_here(username)
        listed = self.directory(username)
        if not listed:
            raise LiChatError(OLD_CODE.format(name=username) if far(username) else f"{username} gibt es auf diesem Server nicht")
        self._refresh_list(username)
        known = self._known_list(username)
        if konto and seen and (self.differs(username) or known[0][:16].hex() != konto if known else self._ask_list(username, 1)[0]):
            self.confirm_again(username, bytes.fromhex(konto))
            known = self._known_list(username)
        if konto and known:
            verified = known[0][:16].hex() == konto and not self.differs(username)
        else:
            verified = bool(fingerprint) and self.fingerprint(list(listed.values())) == fingerprint
        if not seen and self.differs(username):
            verified = False          # other devices than I know, and only somebody's word for them (3f182326)
        if fingerprint and not verified:
            raise LiChatError(f"Der Schlüssel von {username} passt nicht {source or ('zum QR-Code' if seen else 'zum Link')} – Kontakt nicht übernommen"
                              + (". Hat diese Person LiChat neu eingerichtet, öffne euer Gespräch und wähle „Neu bestätigen …“" if not seen and self.differs(username) else ""))
        with self.lock:
            known = self.contacts.get(username, {})
            self.contacts[username] = {"verifiziert": (verified and seen) or known.get("verifiziert", False), "seit": known.get("seit", int(time.time()))}
            self.save()
        return self.contacts[username]

    def add_contact_link(self, text, seen=False, source=None):
        """[seen]: scanned from that person's own screen – only who calls this knows. A link that was pasted may come from anybody (3f182326):
        it adds the contact, but proves nothing and settles nothing."""
        link = self.parse_link(text)
        if not link or link["art"] != "kontakt":
            raise LiChatError("Das ist kein LiChat-Kontakt")
        self._ask_before(link.get("adresse"))
        # The address says whose server it is – that one may be reached in more than one way. Its keys are compared all the same.
        same = link["adresse"] == self.device.home if link.get("adresse") and self.device.home else \
            not link["server"] or check_server(urllib.parse.unquote(link["server"])) == self.info["server"]
        if not same:
            if link.get("adresse") and self.device.home:
                name = self._add_far_contact(link, seen)
                return name, self.contacts[name]
            raise LiChatError(ELSEWHERE.format(name=f"{link['name']}@{link['adresse']}") if link.get("adresse") else "Dieser Kontakt ist auf einem anderen LiChat-Server")
        if link["name"] == self.username:
            raise LiChatError("Das ist dein eigener Kontakt")
        return link["name"], self.add_contact(link["name"], link["fp"], seen and not link["weiter"],
                                              source or ("zum geteilten Kontakt" if link["weiter"] else None),
                                              None if link["weiter"] else link.get("konto"))

    def new_pin(self):
        """A PIN for someone to add me (10 minutes, once)."""
        return self.server.call("POST", "/v1/pins", {})["pin"]

    def redeem_pin(self, pin):
        username = self.server.call("POST", "/v1/pins/einloesen", {"pin": pin})["username"]
        return username, self.add_contact(username)

    def inviting(self):
        """Who may invite on my server (3f187e40): {wer, darf, betreiber, ich, offen?} – as it said last. An older one says nothing: everybody."""
        return {"wer": "alle", "darf": True, "betreiber": [], "ich": False, **(self.profiles.get("einladen") or {})}

    def ask_inviting(self):
        try:
            said = self.server.call("GET", "/v1/einladungen")
        except LiChatError as error:
            if error.status not in (404, 405):
                raise
            said = {}
        with self.lock:
            if said != self.profiles.get("einladen"):
                self.profiles["einladen"] = said
                self.save()
        return self.inviting()

    def set_inviting(self, only):
        """Only for whoever runs the server: [only] they invite, or everybody. Ends the open invitations of the others."""
        self.server.call("PUT", "/v1/einladungen", {"wer": "betreiber" if only else "alle"})
        return self.ask_inviting()

    def new_invite(self):
        """An invitation for someone new (7 days, at most 5 open): (code, link). Its QR code brings server and code along –
        the new person only types their name and lands in the conversation with me (Olaf 10.10.)."""
        made = self.server.call("POST", "/v1/einladungen", {})
        return made["code"], made["link"]

    # Pairing by sound (327fac86): the same links as in the QR codes, made and heard in the core (ton.rs). Everybody in the
    # room hears them and could play others – what comes in is shown first, and a contact never counts as verified.

    def sound_invite(self):
        """An invitation to play: its own code, ten minutes. (code, link)"""
        made = self.server.call("POST", "/v1/einladungen", {"ton": True})
        if made.get("gueltig") != 600:
            raise LiChatError("Dein LiChat-Server kann Einladungen per Ton noch nicht – er muss zuerst aktualisiert werden")
        return made["code"], f"lichat://einladung?server={urllib.parse.quote(self.info['server'], safe='')}&code={made['code']}"

    def invite_used_by(self, code):
        """The user name that signed up with my played invitation, or None so far."""
        return self.server.call("GET", f"/v1/einladungen/{urllib.parse.quote(code)}").get("angemeldet")

    @staticmethod
    def link_sound(link):
        """A lichat:// link as sound: 16 bit mono, 48 kHz."""
        parsed = Account.parse_link(link)
        if not parsed or not parsed["server"]:
            raise LiChatError("Das lässt sich nicht als Ton senden")
        kinds = {"einladung": 1, "kontakt": 2, "koppeln": 3}
        try:
            return lichat_core.ton_senden(kinds[parsed["art"]], parsed["server"], parsed.get("code") or parsed.get("name"), bytes.fromhex(parsed.get("fp", "")))
        except ValueError as e:
            raise LiChatError("Das lässt sich nicht als Ton senden") from e

    @staticmethod
    def heard_link(heard):
        """What the core heard, as the link it was; None if that is no link LiChat makes – anybody can play a sound (1ede65eb)."""
        kind, server, text, fp = heard
        server = urllib.parse.quote(server, safe="")
        if kind == 2:
            link = f"lichat://kontakt?server={server}&name={urllib.parse.quote(text, safe='')}&fp={bytes(fp).hex()}"
        else:
            link = f"lichat://{'einladung' if kind == 1 else 'koppeln'}?server={server}&code={urllib.parse.quote(invite_code(text), safe='')}"
        return link if Account.parse_link(link) else None

    def mark_listened(self, cid, attachment):
        """A voice message heard (1a682a79): Signal's dot beside its time goes. Only here, not told to anyone."""
        with self.lock:
            for m in self.chats[cid]["messages"]:
                if (m.get("anhang") or {}).get("id") == attachment and not m.get("angehoert"):
                    m["angehoert"] = True
                    self.save()

    # Voice messages that go two minutes after they were heard to the end (f096): only here, off at first, never my own.

    @property
    def file_names(self):
        """930e680d: whether a document goes with its own name. None: nobody has chosen yet, then without. The same on Android."""
        on = self.profiles.get("dateinamen")
        return on if type(on) is bool else None

    def set_file_names(self, on):
        with self.lock:
            self._keep_setting("dateinamen", bool(on))

    @property
    def voice_expires(self):
        return self.profiles.get("sprache_verfaellt") is True

    def set_voice_expires(self, on):
        with self.lock:
            self.profiles["sprache_verfaellt"] = bool(on)
            if not on:
                for chat in self.chats.values():
                    for m in chat["messages"]:
                        m.pop("verfaellt_um", None)
            self.save()

    def heard_out(self, cid, mid, now=None):
        """Heard to the end: from now on two minutes. Heard again: from then."""
        with self.lock:
            message = self.find_message(cid, mid) if self.voice_expires and cid in self.chats else None
            if message is not None and sprache.expires(message, self.username):
                message["verfaellt_um"] = int(time.time() if now is None else now) + sprache.EXPIRE_S
                self.save()
                return True
        return False

    def keep_voice(self, cid, mid):
        with self.lock:
            message = self.find_message(cid, mid)
            message["behalten"] = True
            message.pop("verfaellt_um", None)
            self.save()

    def voices_over(self, now=None, playing=None):
        """What is due goes for good, not to „Zuletzt gelöscht“ – except the one just [playing]. → the conversations it went from."""
        now, gone = time.time() if now is None else now, set()
        if not self.voice_expires:
            return gone
        with self.lock:
            for cid, chat in self.chats.items():
                due = [m for m in chat["messages"] if m.get("verfaellt_um") and m["verfaellt_um"] <= now and sprache.expires(m, self.username)
                       and m.get("mid") != playing]
                for m in due:
                    self._forget_sealed(m["anhang"]["id"])
                if due:
                    self._marker_stays(chat, {m["mid"] for m in due if m.get("mid")})
                    chat["messages"] = [m for m in chat["messages"] if m not in due]
                    gone.add(cid)
            if gone:
                self.save()
        return gone

    @staticmethod
    def _come_back(chat):
        """A new message brings a deleted conversation back – what was there stays in „Zuletzt gelöscht“."""
        for m in chat["messages"]:
            m.setdefault("geloescht", chat["geloescht"] if chat["geloescht"] > 1 else int(time.time()))
        chat.pop("geloescht", None)

    def _chats_alone(self, user):
        """The conversations with just this person that still go on, the one used last first."""
        found = [cid for cid, chat in self.visible_chats().items() if not chat.get("removed") and not chat.get("title")
                 and [u for u in chat.get("roster", {}) if u != self.username] == [user] and not self._left_behind(cid)]
        return sorted(found, key=lambda cid: max((m.get("at") or 0 for m in self.chats[cid]["messages"] if not m.get("system") and not m.get("geloescht")), default=0),
                      reverse=True)

    def chat_there(self, user):
        """The conversation there is to see with just this person, or None. Asks nobody and begins nothing (b8779b32)."""
        return next((cid for cid in self._chats_alone(user) if not self.chats[cid].get("geloescht")), None)

    def chat_with(self, user):
        """The conversation with just this person: the one there is, else a new one (a code scanned → straight into it). One I deleted goes on, for the
        others it never ended; what was in it stays deleted."""
        cid = self.chat_there(user) or next(iter(self._chats_alone(user)), None)
        if cid is None:
            return self.start([user])
        with self.lock:
            if self.chats[cid].get("geloescht"):
                self._come_back(self.chats[cid])
                self.save()
        if not self._known_list(user):
            self._look(user)        # perhaps set up anew: then this conversation asks
        return cid

    def chat_with_all(self, typed):
        """With all of these, as typed: one person alone gets the conversation there is, more of them a new group. My own name does not count."""
        names = {self.name_of_address(n) if "@" in n else n for n in typed}
        if names == {self.username}:
            return self.notes_open()
        people = sorted(names - {self.username})
        return self.chat_with(people[0]) if len(people) == 1 else self.start(people)

    def _check_names(self, names):
        """A name nobody has („erika“, and she is erika.muster): plainly, with a guess instead of „Server: unbekannt (404)“."""
        for missing in names:
            if not self.directory(missing):
                if far(missing):
                    raise LiChatError(OLD_CODE.format(name=missing))
                guess = next((p for p in self.known_people() if missing in p or p.split(".")[0] == missing), None)
                raise LiChatError(f"„{missing}“ gibt es auf diesem Server nicht" + (f" – meinst du {guess}?" if guess else ""))

    def person_of(self, cid):
        """The one other person of a 1:1 conversation, else None."""
        chat = self.chats.get(cid) or {}
        others = [u for u in chat.get("roster", {}) if u != self.username]
        return others[0] if len(others) == 1 and not chat.get("title") else None

    def known_people(self):
        """People I could write to without typing their exact name: contacts, everyone in my conversations, and everyone who
        ever wrote in one of them (also someone taken out of a group since – Michelle 4da136eb)."""
        people = set(self.contacts) | {u for chat in self.visible_chats().values() for u in chat.get("roster", {})} \
            | {m.get("from") for chat in self.visible_chats().values() for m in chat.get("messages", []) if m.get("from") and not m.get("system") and not is_fedi_id(m["from"])}
        return sorted(people - {self.username, None})

    def display(self, username):
        """What people see: „Vorname Nachname“ when that person told us (end to end), else the user name."""
        if is_fedi_id(username):
            return username[5:]            # the whole address: their name can be the same as somebody's in LiChat
        if username == self.username:
            mine = self.profiles.get("name") or {}
        else:
            mine = (self.profiles.get("names") or {}).get(username) or {}
        full = " ".join(x for x in (mine.get("vorname", ""), mine.get("nachname", "")) if x).strip()
        return full or username

    def set_name(self, first, last):
        """My first and last name – any letters, upper and lower case, spaces – sent end-to-end into every conversation."""
        first, last = str(first).strip()[:40], str(last).strip()[:40]
        sends = []
        with self.lock:
            self.profiles["name"] = {"vorname": first, "nachname": last}
            for cid in self.chats:
                if self.chats[cid].get("removed"):
                    continue
                if self._guarded(cid) or not self._pause.known(cid):
                    self._owe_mine(cid)
                    continue
                sends.append((self.targets(cid), self._encrypted(cid, {"t": "name", "vorname": first, "nachname": last})))
            self.save()
        for targets, packet in sends:
            if targets:
                self._post(targets, b64(MLS + bytes(packet)))
        self._tell_mine()

    @staticmethod
    def suggest_username(first, last=""):
        """„Erika Mustermann“ → „erika.mustermann“: what the server accepts, made from the name instead of refusing input."""
        import unicodedata
        text = f"{first} {last}".strip().lower()
        for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
            text = text.replace(a, b)
        text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
        text = re.sub(r"[^a-z0-9._-]+", ".", text).strip("._-")
        return re.sub(r"\.{2,}", ".", text)[:32]

    def picture(self, username):
        """The JPEG bytes of [username]'s picture (mine too), or None – my own contact picture for them first (8534fe11)."""
        own = self.profiles.get("kontaktbilder", {}).get(username)
        value = own or (self.profiles["me"] if username == self.username else self.profiles["people"].get(username))
        return unb64(value) if value else None

    def has_contact_picture(self, username):
        return bool(self.profiles.get("kontaktbilder", {}).get(username))

    def set_contact_picture(self, username, path_or_bytes, crop=Crop()):
        """A picture of someone only for me, like Apple Contacts (Olaf 8534fe11): it follows on my devices (their own group),
        the person learns nothing. None: their shared picture again („Zurücksetzen“)."""
        if isinstance(path_or_bytes, (bytes, bytearray)):
            path_or_bytes = io.BytesIO(bytes(path_or_bytes))
        value = b64(self.prepare_picture(path_or_bytes, crop)) if path_or_bytes is not None else None
        with self.lock:
            pictures = self.profiles.setdefault("kontaktbilder", {})
            if value:
                pictures[username] = value
            else:
                pictures.pop(username, None)
            self.save()
        self._tell_own_devices({"t": "kontaktbild", "name": username, "bild": value})

    def targets(self, cid):
        return sorted({d for devices in self.chats[cid]["roster"].values() for d in devices} - {self.device_id})

    @staticmethod
    def _payload(data):
        return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()

    def send(self, cid, text, reply_to=None, changed=None, silent=False, later=None, effect=None, forwarded=False, quote=None,
             begun=None, poll=None, preview=None, defer=False):
        """[reply_to]: the mid of the message this answers – its sender and a short quote travel along. [changed]: called
        once the bubble is there, before it goes out (it shows at once, even while the server is slow). [silent] (f021):
        the others get it without sound. [later] (f020): kept here as „geplant“, send_due sends it then (unix seconds).
        [defer]: only kept and shown, at once whatever the server does – send_queued sends it (2801e61c)."""
        text = text.strip()
        if not text:
            raise LiChatError("Leere Nachricht")
        if cid != NOTES and not langtext.fits(text):          # a note that large goes to my devices as an attachment (notizen.py)
            raise LiChatError(langtext.TOO_LONG)
        if waits := self.waiting_text(cid):
            raise LiChatError(waits)
        if self.chats[cid].get("removed"):
            raise LiChatError("Ein Rundruf geht nur als kurzer Text, mit Tönen, per Bluetooth oder gemorst." if cid == CALLS
                              else self.out_of(self.chats[cid]["removed"]))
        if cid == NOTES and (later is not None or poll):
            raise LiChatError(NOT_AS_NOTE)
        at = int(time.time())
        if later is not None and later <= at:
            raise LiChatError("Der Zeitpunkt ist schon vorbei")
        message = {"from": self.username, "text": text, "at": later or at, "mid": secrets.token_hex(8),
                   "status": "geplant" if later is not None else "wartet"}
        payload = {"t": "text", "text": text, "at": at, "mid": message["mid"]}
        if silent:
            message["lautlos"] = payload["lautlos"] = True
        if forwarded:
            message["weitergeleitet"] = payload["weitergeleitet"] = True
        if self.chats[cid].get("schutz"):
            message["schutz"] = payload["schutz"] = True
        if effect in EFFECTS:
            message["effekt"] = payload["effekt"] = effect
        if poll:
            message["umfrage"] = payload["umfrage"] = poll
        if effect != "tinte" and (preview := vorschau.received(preview, text)):          # not beside something covered
            message["vorschau"] = payload["vorschau"] = preview
        if answer := self._answer_to(cid, reply_to, quote):
            message["antwort"] = payload["antwort"] = answer
        if self.vanish_after(cid):
            message["frist"] = self.vanish_after(cid)
        if cid == NOTES:
            self._as_note(message)
        if defer:
            self._lay(cid, message, text, begun, reply_to, quote)
            if changed:
                changed()
            return message
        with self.lock:
            self.chats[cid]["messages"].append(message)
            self._draft_sent(cid, text, begun, reply_to)
            self.save()
        if changed:
            changed()
        if later is not None:
            return message
        if cid == NOTES:
            return self.notes_soon()
        return self._deliver(cid, message, payload)

    def _answer_to(self, cid, reply_to, quote):
        """What a message answers, with text or an attachment alike: one here, or – f036 „Privat antworten“ – one from a group, with its name."""
        if reply_to:
            quoted = self.find_message(cid, reply_to)
            return quoted and {"mid": reply_to, "from": quoted["from"], "text": (self.describe(quoted) or quoted.get("text", ""))[:120],
                               **({"verschwindet": True} if quoted.get("frist") else {})}
        if quote:
            return {"from": str(quote.get("from", ""))[:300], "text": str(quote.get("text", ""))[:120], "gruppe": str(quote.get("gruppe", ""))[:80]}
        return None

    @staticmethod
    def answered(answer):
        """The same as it came in: checked and cut, or None – the message itself stays either way (shared/antwort/faelle.json)."""
        if not isinstance(answer, dict):
            return None
        mid, who, text, group = (answer.get(key) if isinstance(answer.get(key), str) else "" for key in ("mid", "from", "text", "gruppe"))
        if re.fullmatch(r"[0-9a-f]{16}", mid):
            return {"mid": mid, "from": who[:300], "text": text[:120], **({"verschwindet": True} if answer.get("verschwindet") is True else {})}
        return {"from": who[:300], "text": text[:120], "gruppe": group[:80]} if group else None

    # ------------------------------------------------------------------------------------------ polls (f076, 804a35ed)

    def send_poll(self, cid, poll, changed=None, forwarded=False, defer=False):
        """A question with answers everybody here can choose from. [poll]: from umfrage.made."""
        poll = umfrage.valid(poll)
        if poll is None:
            raise LiChatError("Diese Umfrage lässt sich nicht senden")
        return self.send(cid, umfrage.readable(poll), changed=changed, forwarded=forwarded, poll=poll, defer=defer)

    def poll_votes(self, message):
        """{name: chosen numbers} as I see it."""
        return umfrage.counted(message, self.blocked)

    def _early_votes(self, chat, message):
        """What came before its poll: somebody on a third server had it first (server to server, there is no common order)."""
        mid, early = message.get("mid"), chat.get("umfrage_frueh") or []
        for sender, data in [e for e in early if e[1].get("mid") == mid]:
            (umfrage.take_vote if data["t"] == "stimme" else umfrage.take_end)(message, sender, data)
        if early:
            chat["umfrage_frueh"] = [e for e in early if e[1].get("mid") != mid]

    def can_vote(self, cid, message):
        """Not after the end, and not on one of mine that nobody has yet (the vote would arrive before it)."""
        return (bool(message.get("umfrage")) and message.get("umfrage_ende") is None and not self.chats[cid].get("removed")
                and not message.get("geloescht") and message.get("status") not in ("wartet", "fehler", "geplant"))

    def choose(self, cid, mid, number):
        """An answer clicked: chosen, or no longer. It counts here at once, and is written down (nachtraege.py) → the vote that send_vote then sends."""
        with self.lock:
            message = self._mine(cid, mid)
            if not self.can_vote(cid, message):
                raise LiChatError("Hier lässt sich nicht mehr abstimmen")
            if not 0 <= number < len(message["umfrage"]["antworten"]):
                raise LiChatError("Diese Antwort gibt es nicht")
            chosen = set(umfrage.counted(message).get(self.username, []))
            chosen = chosen ^ {number} if message["umfrage"]["mehrfach"] else {number} - chosen
            vote = {"at": umfrage.vote_time(message, self.username, time.time()), "wahl": sorted(chosen)}
            umfrage.take_vote(message, self.username, vote)
            self._add(cid, {"t": VOTE, "mid": mid, **vote})
            return vote

    def send_vote(self, cid, mid, vote):
        """[vote] is from choose(), which may not wait for the disk: here it gets there, then it goes out."""
        with self.lock:
            self.save()
        self.send_addenda(cid, mid, VOTE)

    def can_end_poll(self, cid, message):
        return message.get("from") == self.username and self.can_vote(cid, message)

    def end_poll(self, cid, mid, changed=None):
        """My poll is over, for everybody and for good."""
        with self.lock:
            message = self._mine(cid, mid)
            if not self.can_end_poll(cid, message):
                raise LiChatError("Diese Umfrage lässt sich nicht beenden")
            end = message["umfrage_ende"] = umfrage.made_end(message, time.time())
            self._add(cid, {"t": POLL_OVER, "mid": mid, **end})
            self.save()
        if changed:
            changed()
        self.send_addenda(cid, mid, POLL_OVER)

    def send_due(self, now=None, changed=None):
        """f020: what was planned and is due now goes out, oldest first – with the time it really leaves."""
        if self.profiles.get("rueckkehr_offen"):
            return 0                           # nothing goes out while coming back – planned stays planned
        now = int(time.time()) if now is None else now
        with self.lock:
            due = sorted(((cid, m) for cid, chat in self.chats.items() if not chat.get("removed") and not chat.get("geloescht")
                          for m in chat["messages"] if m.get("status") == "geplant" and self._may_leave(cid, m) and m.get("at", 0) <= now),
                         key=lambda pair: pair[1]["at"])
            for cid, m in due:
                m["status"], m["at"] = "fehler", now        # if it fails now it is „Nicht gesendet“ and resent later
                self._to_end(cid, m)
            if due:
                self.save()
        sent = 0
        for cid, message in due:
            try:
                sent += self.retry(cid, message["mid"], changed) is not None
            except LiChatError:
                pass
        return sent

    def send_planned_now(self, cid, mid):
        with self.lock:
            message = next((m for m in self.chats[cid]["messages"] if m.get("mid") == mid and m.get("status") == "geplant"), None)
            if message is not None and self._may_leave(cid, message):
                message["status"], message["at"] = "fehler", int(time.time())
                self._to_end(cid, message)
                self.save()
        return self.retry(cid, mid)

    def _to_end(self, cid, message):
        """A planned message that leaves now stands where it leaves – after what was sent meanwhile (Michelle, like Apple)."""
        messages = self.chats[cid]["messages"]
        messages.remove(message)
        messages.append(message)

    def react(self, cid, mid, emoji, defer=False):
        """My reaction on a message (one per person, like iOS); "" takes it back. [defer], here and below: kept, and send_addenda() sends it."""
        emoji = str(emoji).strip()          # any emoji (Olaf: „+“), ZWJ sequences like 👩‍👩‍👧 included – but only an emoji
        if emoji and not single_emoji(emoji):
            raise LiChatError("Als Reaktion geht genau ein Emoji")
        with self.lock:
            target = self._mine(cid, mid)
            self._still_inside(cid)
            reactions = target.setdefault("reaktionen", {})
            if emoji:
                reactions[self.username] = emoji
            else:
                reactions.pop(self.username, None)
            if cid == NOTES:
                self._touch(target)
            elif target.get("status") != "geplant":
                self._add(cid, {"t": "reaktion", "mid": mid, "emoji": emoji, "at": int(time.time())})
            self.save()
        if cid == NOTES:
            self.notes_soon()
        elif not defer:
            self.send_addenda(cid, mid)

    # ------------------------------------------------------------------------------------------ mentions (d54175ed)

    def mentioned(self, cid, text):
        """Who „@name“ in this text means: members of this conversation only, „@alle“ = everyone else. Worked out by every
        receiver from the text itself – nobody can claim a mention that is not in the message."""
        names = {name.lower().rstrip("._-") for name in MENTION.findall(text or "")}
        members = set(self.chats.get(cid, {}).get("roster", {}))
        if names & set(EVERYONE):
            return sorted(members)
        return sorted(names & members)

    def mentions_me(self, cid, text):
        names = {name.lower().rstrip("._-") for name in MENTION.findall(text or "")}
        return self.username in names or bool(names & set(EVERYONE))

    def mention_candidates(self, cid, typed):
        """While typing „@…“ in a group: the members that fit (name or display name), me left out – for the suggestions."""
        typed = typed.lower()
        return [u for u in sorted(self.chats.get(cid, {}).get("roster", {}))
                if u != self.username and (u.startswith(typed) or self.display(u).lower().startswith(typed))]

    # ------------------------------------------------------------------------------------------ edit / unsend (4ceca163)

    def can_edit(self, message, now=None):
        now = now or time.time()
        if message.get("stand"):                # a note: always
            return bool(message.get("text"))
        return (message.get("from") == self.username and not message.get("netz") and bool(message.get("text")) and not message.get("zurueckgerufen") and not message.get("morse")
                and message.get("mid") and not message.get("umfrage") and now - message.get("at", 0) <= EDIT_WINDOW
                and len(message.get("bearbeitet", [])) < EDIT_MAX)

    def can_unsend(self, message, now=None):
        now = now or time.time()
        return (message.get("from") == self.username and not message.get("netz") and not message.get("stand") and message.get("mid") and not message.get("zurueckgerufen") and not message.get("morse")
                and now - message.get("at", 0) <= UNSEND_WINDOW)

    def edit(self, cid, mid, text, defer=False):
        """My message, corrected (iOS: 15 minutes, five times). Everyone sees „Bearbeitet“ and can look at the earlier
        versions – end-to-end like the message itself."""
        text = text.strip()
        if not text:
            raise LiChatError("Leere Nachricht – zum Entfernen „Nachricht zurückziehen“")
        if cid != NOTES and not langtext.fits(text):
            raise LiChatError(langtext.TOO_LONG)
        with self.lock:
            message = self._mine(cid, mid)
            if not self.can_edit(message):
                raise LiChatError("Bearbeiten geht nur 15 Minuten lang und höchstens fünfmal")
            self._still_inside(cid)
            if text == message["text"]:
                return                      # nothing new, and the others would not take it for something new either
            now = int(time.time())
            self._apply_edit(message, text, now)
            if cid == NOTES:
                message["bearbeitet"] = message["bearbeitet"][-EDIT_MAX:]
                self._touch(message)
            elif message.get("status") != "geplant":          # else it leaves with the new words
                self._add(cid, {"t": "bearbeiten", "mid": mid, "text": text, "at": now})
            self.save()
        if cid == NOTES:
            self.notes_soon()
        elif not defer:
            self.send_addenda(cid, mid)

    # ------------------------------------------------------------------------------------------ message actions (49bec05f)

    def find_message(self, cid, mid):
        return next((m for m in self.chats[cid]["messages"] if m.get("mid") == mid and not m.get("anruf")), None)

    def can_forward(self, message):
        """f044: what the sender protected, a one-time picture or a called-back message is not passed on."""
        return not (message.get("netz") or message.get("zurueckgerufen") or message.get("morse") or (message.get("anhang") or {}).get("einmal")
                    or (message.get("schutz") and message.get("from") != self.username) or message.get("system"))

    def forward(self, from_cid, mid, to_cid, changed=None, anyway=False, defer=False):
        """f043: the message once more in another chat, marked „Weitergeleitet“ – an attachment opened here and sent anew
        (its own key), never the same server copy."""
        message = self.find_message(from_cid, mid)
        if message is None or not self.can_forward(message):
            raise LiChatError("Diese Nachricht lässt sich nicht weiterleiten")
        info = message.get("anhang")
        if info:
            kind = info.get("art") if info.get("art") in KINDS else "datei"
            if kind in ("video", "datei") and not str(info.get("mime")).startswith("image/"):
                size = info["groesse"] if type(info.get("groesse")) is int else 0
                with plain_folder(size) as folder:
                    return self._forward(to_cid, message, info, kind, self.open_into(info, Path(folder) / "ein"), changed, anyway, defer)
            return self._forward(to_cid, message, info, kind, self.open_attachment(info), changed, anyway, defer)
        if message.get("umfrage"):
            return self.send_poll(to_cid, message["umfrage"], changed=changed, forwarded=True, defer=defer)         # a new one, without votes
        return self.send(to_cid, message.get("text", ""), changed=changed, forwarded=True, preview=message.get("vorschau"), defer=defer)

    def _forward(self, to_cid, message, info, kind, data, changed, anyway=False, defer=False):
        return self.send_attachment(to_cid, data, info.get("name") or "Datei", info.get("mime") or "application/octet-stream",
                                    kind, duration=info.get("dauer"), caption=message.get("text", ""), changed=changed, anyway=anyway, defer=defer,
                                    secret=kind == "bild" and bool(info.get("geheim")),         # pixelated there too
                                    wave=info.get("welle"), forwarded=True, round_=bool(info.get("rund")),
                                    preview=unb64(info["vorschau"]) if info.get("rund") and info.get("vorschau") else None,
                                    pack=info.get("paket") if kind == "sticker" else None,
                                    effect=info.get("effekt") if kind == "sticker" else None, words=info.get("beschreibung", ""))

    def pin_message(self, cid, mid):
        """f046: one message pinned at the top for everyone in the chat; None takes it off."""
        if mid and self.find_message(cid, mid) is None:
            raise LiChatError("Nachricht nicht gefunden")
        if cid == NOTES:
            raise LiChatError(NOT_AS_NOTE)
        self._share(cid, "anheften", mid or None, "Du hast eine Nachricht angeheftet." if mid else "Du hast die angeheftete Nachricht gelöst.")

    def pinned_message(self, cid):
        mid = (self.chats.get(cid) or {}).get("nachricht_angeheftet")
        message = self.find_message(cid, mid) if mid else None
        return None if message is None or message.get("zurueckgerufen") or message.get("geloescht") else message

    def star(self, cid, mid, on=True):
        """f047: marked for me (only on this device, never sent) – like WhatsApp's star."""
        with self.lock:
            message = self.find_message(cid, mid)
            if message is None:
                raise LiChatError("Nachricht nicht gefunden")
            if on:
                message["markiert"] = True
            else:
                message.pop("markiert", None)
            self.save()

    def starred(self, cid=None):
        """[(cid, message)] newest first – one chat or all."""
        found = [(c, m) for c, chat in self.chats.items() if cid in (None, c) and not chat.get("geloescht")
                 for m in chat["messages"] if m.get("markiert") and not m.get("zurueckgerufen") and not m.get("geloescht")]
        return sorted(found, key=lambda pair: pair[1].get("at", 0), reverse=True)

    def draft_quote(self, cid):
        """f036: the group message quoted in a private answer – waits with the draft of the 1:1 chat (only here)."""
        return (self.chats.get(cid) or {}).get("entwurf_zitat")

    def set_draft_quote(self, cid, quote):
        self._chat_setting(cid, "entwurf_zitat", dict(quote) if quote else None, tell=False)

    def set_protected(self, cid, on):
        """f044: my messages in this chat from now on ask the others not to forward or share them."""
        self._chat_setting(cid, "schutz", True if on else None, tell=False)

    def message_info(self, cid, mid):
        """f057/f032/f033: when it was sent, and per person delivered / read (read only with read receipts on – mutual)."""
        message = self.find_message(cid, mid)
        if message is None:
            raise LiChatError("Nachricht nicht gefunden")
        people = []
        if message.get("from") == self.username:
            read = message.get("gelesen") or {} if self.receipts_for(cid) else {}
            got = message.get("zugestellt") or {}
            for person in [u for u in self.members(cid) if u != self.username and u in message.get("an", [u])]:       # whoever came later never got it
                people.append((person, got.get(person) or read.get(person), read.get(person)))
        return {"gesendet": message.get("at"), "bearbeitet": message.get("bearbeitet_am"), "personen": people,
                "von": message.get("from")}

    def unsend(self, cid, mid, defer=False):
        """My message taken back (iOS: two minutes) – for everyone a grey line instead of the bubble."""
        with self.lock:
            message = self._mine(cid, mid)
            if not self.can_unsend(message):
                raise LiChatError("Zurückziehen geht nur in den ersten zwei Minuten")
            planned = message.get("status") == "geplant"          # nobody has it: nothing to call back
            if not planned:
                self._still_inside(cid)
            self._apply_unsend(self.chats[cid], message)
            if not planned:
                self._add(cid, {"t": "zurueckrufen", "mid": mid, "at": int(time.time())})
            self.save()
        if not defer:
            self.send_addenda(cid, mid)

    @staticmethod
    def _apply_edit(message, text, at):
        message.setdefault("bearbeitet", []).append({"text": message.get("text", ""), "at": message.get("bearbeitet_am", message.get("at"))})
        message["text"] = text
        message["bearbeitet_am"] = at
        message.pop("vorschau", None)          # it belongs to what was written before

    @staticmethod
    def _apply_unsend(chat, message):
        for key in ("text", "anhang", "bearbeitet", "bearbeitet_am", "antwort", "reaktionen", "umfrage", "stimmen", "umfrage_ende", "vorschau"):
            message.pop(key, None)
        message["text"] = ""
        message["zurueckgerufen"] = True
        if message.get("status") != "gesendet":
            message.pop("status", None)        # never „Nicht gesendet“ or „geplant“ again – it does not go out
        for other in chat["messages"]:     # quotes of it go too
            if (other.get("antwort") or {}).get("mid") == message.get("mid"):
                other["antwort"]["text"] = ""
                other["antwort"]["zurueckgerufen"] = True

    def _deliver(self, cid, message, payload, again=None):
        """_deliver_now, and behind it whatever was changed about the message meanwhile (4332da11) – however it ended."""
        mid = message["mid"]
        with self.lock:
            self._leaving[mid] = self._leaving.get(mid, 0) + 1
        try:
            return self._deliver_now(cid, message, payload, again)
        finally:
            with self.lock:
                self._leaving[mid] -= 1
                if not self._leaving[mid]:
                    del self._leaving[mid]
            if self._addenda(cid, mid) and self._addenda_ready(cid, mid):
                self._send_addenda(wait=False)

    def _deliver_now(self, cid, message, payload, again=None):
        """Encrypts and posts one of my messages; its status follows: wartet → gesendet, or fehler (a red line, retry).
        [again]: (devices, devices still without room) – once more, only for whoever had no room for it (_send_refused)."""
        had = message.get("status") == "gesendet"          # somebody lacks it on one of their devices only
        if message.get("frist"):
            payload["frist"] = message["frist"]            # f145, for every kind and every further try
        try:
            if not langtext.fits(message.get("text") or ""):          # laid down before there was a limit: it can never leave
                raise LiChatError(langtext.TOO_LONG)
            self.up_to_date(cid)
            if not self.targets(cid):
                # Just joined: the welcome is there, the roster (who has which devices) comes with the next fetch.
                # Fetching here would swallow news meant for the app's listener – so say it plainly (Jean-Marie 09.10.).
                raise LiChatError("Das Gespräch wird gerade noch eingerichtet – in ein paar Sekunden noch einmal senden")
            self._in_order(cid)
            if again is None:
                self._send_refused(cid)          # older ones that did not fit go first
            self._close_gaps(cid)
            with self.lock:
                if self.chats[cid].get("removed"):             # that is what I had missed
                    raise LiChatError("Du bist nicht mehr in diesem Gespräch")
                if not self._may_leave(cid, self.find_message(cid, message["mid"])):
                    if not had:
                        self._not_sent(cid, message["mid"])
                    return None
                whom = set(self.chats[cid]["roster"])
                targets, behind = again or (self.targets(cid), self._without(cid))
                targets, behind = sorted(set(targets) - set(behind)), set(behind) & set(self.targets(cid))
                if targets:
                    packet = self._encrypted(cid, payload)
                    self._count_missed(cid, set(self.targets(cid)) - set(targets))
                self.save()
            answer = (self._post(targets, b64(MLS + bytes(packet)), kind="nachricht") if targets else
                      {"unknown": [], "wartet": [], "abgelehnt": [], "aufgehoben": [], "kein_platz": []})
            self._check_refused(cid, answer)
            self._say_refused(cid, answer)
            self._unreached(cid, answer.get("unknown"))
        except Exception as error:
            if not had:
                self._not_sent(cid, message["mid"])
            if getattr(error, "status", 0) == 429:
                self._not_before = int(time.time()) + getattr(error, "warten", 60)
            if not refused(error):
                self._up_to_date = None        # perhaps no way to the server
            if isinstance(error, (LiChatError, ValueError, OSError)):
                raise
            raise LiChatError("Nicht gesendet", detail=repr(error)) from error
        with self.lock:
            mine = self.find_message(cid, message["mid"])
            nowhere = False
            if mine is not None:           # deleted for good meanwhile: nothing to mark
                refused_by = behind | set(answer["kein_platz"])
                nowhere = self._not_fitted(cid, mine, refused_by, answer.get("unknown") or (), again is not None)
                if not mine.get("zurueckgerufen") or not nowhere:
                    mine["status"] = "fehler" if nowhere else "gesendet"
                if not had:
                    mine["gesendet"] = int(time.time())
                    now = set(self.chats[cid]["roster"])
                    if "an" not in mine and now - whom:           # came in while it was on its way: they do not get it
                        mine["an"] = sorted((whom & now) - {self.username})
                if not refused_by:
                    forget_words(mine)
                mine["fern_server"] = sorted({*(mine.get("fern_server") or [] if again else []), *(answer.get("server_wartet") or [])})
                self._waits_now(cid, mine)             # from what lies in the queue now: it may be out already (5eb4116a)
                if not self.waits(mine):
                    mine.pop("fern_server")
                if mine.get("zurueckgerufen") and not self._addenda(cid, message["mid"]):
                    # By another device of mine while it was on its way: that word may have come first and found nothing. Timed so that it still counts.
                    self._add(cid, {"t": "zurueckrufen", "mid": message["mid"], "at": min(int(time.time()), mine.get("at", 0) + UNSEND_WINDOW)})
                self.save()
            names = ", ".join(self.display(n) for n in mine["kein_platz"]["ganz"]) if nowhere else ""
        if nowhere:
            raise NoRoom(FULL_BOX.format(name=names))
        return answer

    def _not_sent(self, cid, mid):
        """„Nicht gesendet“ – unless it is gone or called back."""
        with self.lock:
            mine = self.find_message(cid, mid)
            if mine is not None and not mine.get("zurueckgerufen"):
                mine["status"] = "fehler"
            self.save()

    def retry(self, cid, mid, changed=None):
        """„Nicht gesendet“ tapped: the same message (same mid) once more – an attachment still in the outbox goes up first.
        None: nothing to send (deleted, called back, or on its way already)."""
        with self.lock:
            message = self._mine(cid, mid)
            if not self._may_leave(cid, message) or message.get("status") != "fehler":
                return None
            lacks = (message.get("kein_platz") or {}).get("ganz")
            if lacks:
                if [cid, mid] not in self.profiles.setdefault("nicht_gepasst", []):
                    self.profiles["nicht_gepasst"].append([cid, mid])
            else:
                message["status"] = "wartet"
                self._laid.discard(mid)          # it goes now: its turn in the queue is over (ablage.py)
        if lacks:
            with self.lock:                      # somebody asks: then the server is asked, too
                for device in self._still_without(cid, message) & set(self._full):
                    self._full[device] = (0, self._full[device][1])
            self._send_kept()
            self._send_refused(cid, mid)
            if message.get("status") == "fehler" and message.get("kein_platz"):
                if not set(lacks) & set(self.chats[cid]["roster"]):
                    raise LiChatError(GONE.format(name=", ".join(self.display(n) for n in lacks)))
                raise NoRoom(FULL_BOX.format(name=", ".join(self.display(n) for n in lacks)))
            return {}
        if (message.get("anhang") or {}).get("id", "").startswith(OUTBOX):
            return self._upload(cid, message, changed)
        return self._deliver(cid, message, self._again_payload(message))

    @staticmethod
    def _again_payload(message):
        payload = sprache.packed(message) if message.get("anhang") else {"t": "text", "text": message["text"], "at": message["at"], "mid": message["mid"]}
        payload.update({flag: True for flag in FLAGS if message.get(flag)})
        if message.get("umfrage"):
            payload["umfrage"] = message["umfrage"]
        if message.get("vorschau"):
            payload["vorschau"] = message["vorschau"]
        if message.get("effekt") in EFFECTS:
            payload["effekt"] = message["effekt"]
        if message.get("antwort"):
            payload["antwort"] = message["antwort"]
        return payload

    def _failed(self, now):
        with self.lock:
            return sorted(((cid, m) for cid, chat in self.chats.items() if not chat.get("removed") for m in chat["messages"]
                           if m.get("from") == self.username and m.get("status") == "fehler" and not m.get("kein_platz")        # that goes with _send_refused
                           and self._may_leave(cid, m) and now - m.get("at", 0) <= RESEND_S),
                          key=lambda pair: ((pair[1].get("anhang") or {}).get("id", "").startswith(OUTBOX) and (pair[1]["anhang"].get("groesse") or 0) > 8 << 20,
                                            pair[1].get("at", 0)))          # a large file holds up nothing that was written after it

    def resend_failed(self, now=None, changed=None):
        """The connection is back: what failed (my own messages from the last day) goes out again, oldest first."""
        if self.profiles.get("rueckkehr_offen"):
            return 0                           # nothing is resent while coming back – unsent stays unsent
        now = int(time.time()) if now is None else now
        sent = 0
        for cid, message in self._failed(now):
            try:
                sent += self.retry(cid, message["mid"], changed) is not None
            except LiChatError:
                pass
        return sent + self._send_addenda()[0] + self.send_notes(quiet=True) + self.fedi_resend(now, changed)

    RESEND_AFTER = (15, 60, 300, 900)
    _not_before = 0                         # my server said how long to wait: not tried earlier, but then at once
    _again = (frozenset(), 0, 0)            # what had failed, how often tried, when next

    def resend_now(self, now=None):
        """Only the sending failed, the waiting fetch lives on: nobody would try again (Michelle 27.12.). Called every few seconds while
        connected; tries at once, then after 15 s, 1, 5 and 15 minutes. A message that failed newly starts this anew. As on Android."""
        now = int(time.time()) if now is None else now
        waiting = frozenset([m["mid"] for _, m in self._failed(now)] + [mid for _, _, mid in self._fedi_failed(now)]
                            + [(e["chat"], *(e["nachricht"].get(k) for k in ("mid", "t", "at"))) for e in self._addenda_ready()] + self.notes_waiting())
        if now < self._not_before:
            return 0
        before, tries, due = self._again
        if self._not_before:
            self._not_before = tries = due = 0
        if not waiting <= before:
            tries = due = 0
        if not waiting or tries > len(self.RESEND_AFTER) or now < due:
            self._again = (waiting, tries, due) if waiting else (waiting, 0, 0)
            return 0
        self._again = (waiting, tries + 1, now + (self.RESEND_AFTER + (0,))[tries])
        return self.resend_failed(now)

    # ------------------------------------------------------------------------------------------ delivery state (db70d358)

    @property
    def read_receipts(self):
        return bool(self.profiles.get("lesebestaetigungen", False))

    def set_read_receipts(self, on):
        with self.lock:
            self._read_unsaid()
            self._keep_setting("lesebestaetigungen", on)
        self._tell_own_devices({"t": "einstellungen", "lesebestaetigungen": bool(on)})

    # ------------------------------------------------------------------------------------------ by sound (f0e9923d)
    # Offered in every chat with up to seven others, only this device can hide it (68425a40). Without a network one side may not
    # have heard of the group's last change yet, and an epoch that is over cannot be derived again. So its key is kept
    # (profiles["koppler"]) for a week – never once a device was taken out: that one still knows it, and may stand in earshot.

    SOUND_CHARS = 300
    SOUND_BYTES = 700             # six parts of 118, less the mid
    SOUND_PEOPLE = 8              # each of them answers in turn
    SOUND_EPOCHS = 4
    SOUND_KEEP_S = 7 * 86400

    @property
    def sound_on(self):
        return bool(self.profiles.get("koppler_an", True))

    def set_sound_on(self, on):
        with self.lock:
            self.profiles["koppler_an"] = bool(on)
            for kept in (self.profiles.get("koppler") or {}).values():
                if not on:
                    kept["epochen"] = []          # the keys go; which counters were used stays
            self._keep_sound_keys()
            self.save()

    def sound_possible(self, cid, way="ton"):
        """Groups only by sound: Bluetooth links two devices, light would take minutes."""
        chat = self.chats.get(cid) or {}
        return bool(self.sound_on and chat and not chat.get("removed") and not chat.get("intern") and not self._guarded(cid) and cid in self._groups()
                    and 2 <= len(self.members(cid)) <= (self.SOUND_PEOPLE if way == "ton" else 2))

    def sound_too_many(self, cid):
        """A group in which nothing but its size is in the way."""
        chat = self.chats.get(cid) or {}
        return bool(self.sound_on and chat and not chat.get("removed") and not chat.get("intern") and cid in self._groups() and len(self.members(cid)) > self.SOUND_PEOPLE)

    def _sound_epoch(self, cid, kept):
        """For the core. My other devices are left out: one lying next to me would answer for the others."""
        me = bytes(self.device.identity_key()).hex()
        return (kept["epoche"], unb64(kept["schluessel"]), [bytes.fromhex(d) for d, name in kept["geraete"].items() if name != self.username or d == me],
                bytes.fromhex(cid) if len(set(kept["geraete"].values())) > 2 else None)

    def sound_turn(self, cid, epoch, sender=None):
        """Who answers [sender] (a device; None: me) when: (how many are before me, how many answer at all) – or None: not in it any
        more. Every device works out the same order. For my own the first number is my place among all."""
        with self.lock:
            devices = next((e["geraete"] for e in ((self.profiles.get("koppler") or {}).get(cid) or {}).get("epochen", []) if e["epoche"] == epoch), {})
            me = bytes(self.device.identity_key()).hex()
            who = devices.get(bytes(sender).hex() if sender else me)
            order = sorted(d for d, name in devices.items() if name != who)
            if who is None or (sender and me not in order):
                return None
            return (order if sender else sorted(devices)).index(me), len(order)

    def sound_names(self, cid, epoch, devices=None):
        """User names behind these devices, each once; None: everybody else in that epoch."""
        with self.lock:
            known = next((e["geraete"] for e in ((self.profiles.get("koppler") or {}).get(cid) or {}).get("epochen", []) if e["epoche"] == epoch), {})
            return sorted({name for d, name in known.items() if name != self.username and (devices is None or d in {bytes(x).hex() for x in devices})})

    def _keep_sound_keys(self):
        if not self.sound_on:
            return
        with self.lock:
            kept = self.profiles.setdefault("koppler", {})
            changed = False
            for cid in list(kept):
                if kept[cid]["epochen"] and not self.sound_possible(cid):
                    kept[cid]["epochen"] = []
                    changed = True
            for cid in self.chats:
                if not self.sound_possible(cid):
                    continue
                mine = kept.setdefault(cid, {"epochen": [], "zaehler": {}, "gehoert": []})
                epoch, key, _devices = self.device.sound_key(bytes.fromhex(cid))
                devices = {bytes(k).hex(): name for name in self.members(cid) for k in self.device.device_keys(bytes.fromhex(cid), name)}
                now = int(time.time())
                before = [{**e, "vorbei": e.get("vorbei", now)} for e in mine["epochen"] if e["epoche"] < epoch and set(e["geraete"]) <= set(devices)]
                epochs = [{"epoche": epoch, "schluessel": b64(bytes(key)), "geraete": devices}] + \
                    [e for e in before if abs(now - e["vorbei"]) < self.SOUND_KEEP_S][:self.SOUND_EPOCHS - 1]
                if epochs == mine["epochen"]:
                    continue
                mine["epochen"] = epochs
                over = [e["epoche"] for e in epochs]
                mine["gehoert"] = [h for h in mine["gehoert"] if h[0] in over]
                # one without a counter was never begun here: 1.0.28 forgot those of older epochs, nothing is written in them
                mine["zaehler"] = {str(epoch): 0, **{e: n for e, n in mine["zaehler"].items() if int(e) in over}}
                changed = True
            if changed:
                self.save()

    def sound_open(self, cid, way="ton"):
        """What an open „Per Ton“ window listens and sounds with (core). [way]: „ton“ or „funk“ (9dc45951, funk.py) – the same
        keys, counters and packets, only what carries them differs."""
        with self.lock:
            if not self.sound_possible(cid, way):
                raise LiChatError(f"Per Ton geht es bis {self.SOUND_PEOPLE} Personen" if way == "ton" else "Das geht nur in Gesprächen mit einer Person")
            self._keep_sound_keys()
            epochs = [self._sound_epoch(cid, e) for e in self.profiles["koppler"][cid]["epochen"]]
        try:
            return OneAtATime(lichat_core.Koppler(epochs, self.device.identity_key(), way == "ton"))
        except ValueError as error:
            raise LiChatError(str(error)) from error

    def _sound_parts(self, cid, core, payload, epoch=None, way="ton"):
        """Sounds of [payload] in one epoch (None: this one). The counters are used up before anything sounds – the caller saves."""
        mine = self.profiles["koppler"][cid]
        here, key, _devices = self.device.sound_key(bytes.fromhex(cid))
        if not mine["epochen"] or here != mine["epochen"][0]["epoche"] or b64(bytes(key)) != mine["epochen"][0]["schluessel"] or core.epoche() != here:
            raise LiChatError("Das Gespräch hat sich gerade geändert – beende „Per Ton“ und schalte es noch einmal ein")
        epoch = here if epoch is None else epoch
        try:
            if epoch != here:
                self._keep_sound_keys()             # a week over, a device taken out: not in that one any more
                old = next((e for e in mine["epochen"] if e["epoche"] == epoch and str(epoch) in mine["zaehler"]), None)
                if old is None:
                    raise LiChatError("Das lässt sich nicht als Ton senden")
                core = lichat_core.Koppler([self._sound_epoch(cid, old)], self.device.identity_key(), way == "ton")
            counter = int(mine["zaehler"].get(str(epoch), 0))
            if len(set(next(e["geraete"] for e in mine["epochen"] if e["epoche"] == epoch).values())) > 2:
                payload = bytes(self.device.sound_sign(bytes.fromhex(cid), epoch, counter, payload))
            parts = [bytes(p) for p in (core.senden if way == "ton" else core.pakete)(counter, payload)]
        except (ValueError, OverflowError) as error:
            raise LiChatError("Das lässt sich nicht als Ton senden") from error
        mine["zaehler"][str(epoch)] = counter + len(parts)
        return {"parts": parts, "counter": counter, "epoch": epoch}

    def sound_again(self, cid, mid, core, epoch, way="ton"):
        """The same message in an older epoch: nobody answered, the other side may not know the newest one yet."""
        if self.profiles.get("rueckkehr_offen"):
            raise LiChatError(self.RETURN_LOCKED)      # the carrier (sound/light/mesh) bypasses the server – no send while coming back
        with self.lock:
            message = self.find_message(cid, mid)
            if message is None or not self.sound_possible(cid, way):
                raise LiChatError("Per Ton geht es in diesem Gespräch nicht mehr")
            out = self._sound_parts(cid, core, bytes.fromhex(mid) + message["text"].encode(), epoch, way)
            self.save()
        return out

    def sound_send(self, cid, text, core, known=None, way="ton"):
        """The bubble and its sounds → {"mid", "parts", "counter", "epoch", "epochs"}; [known]: the epoch the other side was
        heard in. "epochs": those worth a try, this one first. Saved before anything sounds: never two texts under one counter."""
        if self.profiles.get("rueckkehr_offen"):
            raise LiChatError(self.RETURN_LOCKED)      # the carrier (sound/light/mesh) bypasses the server – no send while coming back
        text = text.strip()
        if not text:
            raise LiChatError("Leere Nachricht")
        if len(text) > self.SOUND_CHARS or len(text.encode()) > self.SOUND_BYTES - (64 if len(self.members(cid)) > 2 else 0):          # the signature
            raise LiChatError(f"Zu lang für Töne – höchstens {self.SOUND_CHARS} Zeichen")
        mid = secrets.token_hex(8)
        with self.lock:
            if not self.sound_possible(cid, way):
                raise LiChatError("Per Ton geht es in diesem Gespräch nicht mehr")
            mine = self.profiles["koppler"][cid]
            epochs = [e["epoche"] for e in mine["epochen"] if str(e["epoche"]) in mine["zaehler"]]
            if known in epochs:
                epochs = [known]
            out = self._sound_parts(cid, core, bytes.fromhex(mid) + text.encode(), epochs[0] if epochs else None, way)
            self.chats[cid]["messages"].append({"from": self.username, "text": text, "at": int(time.time()), "mid": mid,
                                                "status": "wartet", way: True})
            self.save()
        return {"mid": mid, **out, "epochs": epochs or [out["epoch"]]}

    def sound_done(self, cid, mid, arrived):
        """The sounds are over: the same message (same mid) also goes the usual way – to everyone's other devices, and to the
        other side in case it heard nothing. Without a network it waits like any other."""
        with self.lock:
            message = self.find_message(cid, mid)
            if message is None:
                return
            if arrived:
                message["ton_da"] = int(time.time())
            if message.get("status") == "wartet":
                message["status"] = "fehler"
            self.save()
        try:
            self.retry(cid, mid)
        except LiChatError:
            pass                      # resend_failed takes it along later

    def sound_received(self, cid, epoch, device, counter, payload, way="ton"):
        """A message heard → news for the user; None: it was here already, somebody plays a recording."""
        with self.lock:
            mine = self.profiles["koppler"][cid]
            key = [epoch, device.hex(), counter]
            sender = next((e["geraete"].get(device.hex()) for e in mine["epochen"] if e["epoche"] == epoch), None)
            if sender is None or key in mine["gehoert"]:
                return None
            mine["gehoert"] = mine["gehoert"][-999:] + [key]
            try:
                text = payload[8:].decode()
            except UnicodeDecodeError:
                text = ""
            news = []
            if len(payload) > 8 and text:
                content = {"t": "text", "text": text, "at": int(time.time()), "mid": payload[:8].hex(), way: True}
                news = self._take({"kind": "message", "conversation": bytes.fromhex(cid), "sender": sender, "key": bytes(device), "payload": json.dumps(content).encode()})
            self.save()
            return news

    def morse_note(self, cid, text, mine, mid=None, save=True):
        """Real Morse in the transcript (9dc45951): plain, only on this device – no ticks, nothing goes over the network. What was
        read has no sender, anybody can blink. With [mid] the bubble grows → its mid."""
        with self.lock:
            message = next((m for m in self.chats[cid]["messages"] if m.get("mid") == mid), None) if mid else None
            if message is None:
                message = {"from": self.username if mine else "", "at": int(time.time()), "mid": mid or os.urandom(8).hex(), "morse": True}
                self.chats[cid]["messages"].append(message)
            message["text"] = text
            if save:
                self.save()
            return message["mid"]

    def calls_open(self):
        """„Rundruf“ (9794eef5): a conversation without a group and without people, only on this device. „removed“: nothing goes over the
        network from here, every way there asks for that already. → its id"""
        with self.lock:
            chat = self.chats.setdefault(CALLS, {"title": "Rundruf", "roster": {}, "messages": [], "removed": "rundruf"})
            chat.pop("geloescht", None)
            self.save()
        return CALLS

    def call_note(self, text, mine, way, mid=None):
        """A call in the transcript, kept like Morse; nobody knows who calls. [way]: ton, morseton, funk, mesh, alle. With [mid] the bubble
        grows (Morse). → its mid"""
        with self.lock:
            mid = self.morse_note(CALLS, text, mine, mid, save=False)
            next(m for m in self.chats[CALLS]["messages"] if m.get("mid") == mid)["rundruf"] = way
            self.save()
            return mid

    def morse_broken(self, cid, mid):
        """„Abbrechen“ while it was blinking: the bubble says so."""
        with self.lock:
            message = next((m for m in self.chats[cid]["messages"] if m.get("mid") == mid), None)
            if message:
                message["abgebrochen"] = True
                self.save()

    # ------------------------------------------------------------------------------------------ typing (884f7c8a)
    # Olaf 09.10.: „… tippt“ only with the switch on (off by default, privacy) and mutual like read receipts – off means I
    # neither send it nor see it. {"t": "tippt", "at"} travels end-to-end, at most every TYPING_EVERY s, nothing is stored.

    @property
    def typing_indicator(self):
        return bool(self.profiles.get("tippanzeige", False))

    def set_typing_indicator(self, on):
        with self.lock:
            self._keep_setting("tippanzeige", on)
            if not on:
                self._typing.clear()
        self._tell_own_devices({"t": "einstellungen", "tippanzeige": bool(on)})

    def typing(self, cid):
        """I am typing in this chat: tell the others (rate-limited; nothing when switched off)."""
        now = time.monotonic()
        if not self.typing_indicator or self.chats[cid].get("removed") or now - self._typed.get(cid, -TYPING_EVERY) < TYPING_EVERY:
            return False
        self._typed[cid] = now
        with self.lock:
            targets = self.targets(cid)
            if not targets or self._guarded(cid) or not self._pause.known(cid):
                return False        # nobody to tell yet (just joined) – no 400 every few seconds from the server
            if self._is_far(cid) and any(self.waits(m) for m in self.chats[cid]["messages"][-1:]):
                return False        # their server is out of reach: nothing that is old tomorrow
            packet = self._encrypted(cid, {"t": "tippt", "at": int(time.time())})
            self.save()
        self._post(targets, b64(MLS + bytes(packet)), kind="leise")
        return True

    def type_like_a_person(self, cid, text, sleep=time.sleep):
        """Olaf 09.10.: everyone in the chat takes as long as a person would to type this text on a phone – short
        quickly, long slowly – with „…“ for those who see it (both have the switch on). Then the caller sends."""
        import random
        try:
            self.up_to_date(cid)             # else nobody would see „…“ after a break
        except LiChatError:
            pass
        seconds = min(TYPING_LONGEST, max(1.5, len(text) / TYPING_PACE)) * random.uniform(0.85, 1.2)
        waited = 0.0
        while True:
            self._typed.pop(cid, None)
            try:
                self.typing(cid)
            except LiChatError:
                pass        # „…“ is a nicety – the message still goes
            left = seconds - waited
            if left <= 0:
                return seconds
            step = min(TYPING_EVERY, left)
            sleep(step)
            waited += step

    def typing_now(self, cid):
        """Who is typing in this chat right now (shown as „…“ under the last bubble)."""
        if not self.typing_indicator:
            return []
        now = time.time()
        return sorted(u for u, at in self._typing.get(cid, {}).items() if now - at < TYPING_FRESH)

    @property
    def _owe_delivered(self):
        """chat → mids that arrived and still get their „zugestellt“. Saved with everything else: a refusal or a restart loses none (323e61fa)."""
        return self.profiles.setdefault("zugestellt_offen", {})

    def _receipt(self, cid, kind, mids):
        if not mids or self.chats[cid].get("removed"):
            return None
        self._may_write(cid)
        if not self._pause.may_tell(cid):
            raise NotYet()
        with self.lock:
            packet = self._encrypted(cid, {"t": "quittung", "art": kind, "mids": mids, "at": int(time.time())})
            self.save()
            targets = self.targets(cid)
        return targets, packet

    def mark_read(self, cid):
        """The chat is on screen: it counts as read up to its last message (on all my devices – card 300129f8), and with
        read receipts on (for this chat – 3c0400ad) the others learn which of their messages were read."""
        if cid == NOTES:
            return                  # all of it is mine
        self._read_up_to(cid)
        if is_fedi_id(cid) or not self.receipts_for(cid) or self._guarded(cid):
            return
        with self.lock:
            mids = [m["mid"] for m in self.chats[cid]["messages"]
                    if m.get("mid") and m["from"] not in ("", self.username) and not m.get("system") and not m.get("gelesen_gemeldet")]
            for m in self.chats[cid]["messages"]:
                if m.get("mid") in mids:
                    m["gelesen_gemeldet"] = True
            if mids:
                self.profiles.setdefault("gelesen_offen", {}).setdefault(cid, []).extend(mids)       # until it is out
        self._say_read(cid)

    def _say_read(self, cid):
        owed = self.profiles.get("gelesen_offen") or {}
        mids = list(owed.get(cid) or [])
        if self.profiles.get("rueckkehr_offen"):
            return                       # stays owed until my devices are confirmed (sicherung.py)
        if cid in self.chats and mids and self._shut(cid):
            return                       # one for all of them, once there is room
        if cid in self.chats and mids and self.receipts_for(cid) and not self._guarded(cid):       # switched off meanwhile: nothing goes out any more
            try:
                sent = self._receipt(cid, "gelesen", mids)
                if sent:
                    self._post(sent[0], b64(MLS + bytes(sent[1])), kind="leise")
            except NotYet:
                return
            except LiChatError as error:
                if not refused(error):
                    raise
        self._paid(owed, cid, mids)

    def _paid(self, owed, cid, mids):
        with self.lock:
            left = [m for m in owed.get(cid) or [] if m not in mids]            # more may have come meanwhile
            if left:
                owed[cid] = left
            else:
                owed.pop(cid, None)

    def _owed_reads(self):
        for cid in list(self.profiles.get("gelesen_offen") or {}):
            self._say_read(cid)

    # ------------------------------------------------------------------------------------------ Mac points (Michelle 09.10.)
    # Pinned (206118bf), unread marker + „als ungelesen“ (300129f8), read receipts per chat (3c0400ad), blocking + filters
    # (1f800b4f), „Zuletzt gelöscht“ (a0ceee6e). Chat settings follow on all my devices (their own group) – deleting
    # stays on the device.

    SYNCED_CHAT_KEYS = ("stumm", "angeheftet", "lesebestaetigungen", "ungelesen", "gelesen_mid", "archiviert", "ton")
    DELETED_DAYS = 30

    def _chat_setting(self, cid, key, value, tell=True):
        with self.lock:
            if value is None:
                self.chats[cid].pop(key, None)
            else:
                self.chats[cid][key] = value
            self.save()
        if tell and key in self.SYNCED_CHAT_KEYS:
            self._tell_own_devices({"t": "gespraech", "chat": cid, "key": key, "value": value, **({"um": int(time.time())} if key == "gelesen_mid" else {})})

    def draft(self, cid):
        """What I had begun to type here (979f9b22, like Messages) – only on this device, sealed with the chats."""
        return (self.chats.get(cid) or {}).get("entwurf", "")

    def set_draft(self, cid, text):
        if cid not in self.chats or self.draft(cid) == text:
            return
        self._chat_setting(cid, "entwurf", text if text.strip() else None, tell=False)

    def _draft_sent(self, cid, text, begun=None, reply_to=None):
        """7bfb0191: what goes is no draft any more – dropped in the same save as the message, so an app ended right then
        never offers the text a second time. [begun]: the draft as it stood when I sent (it may lack the last letters);
        something else typed since then stays."""
        kept = self.draft(cid)
        if kept and (kept == begun or kept.strip() == text.strip()):
            self.chats[cid].pop("entwurf")
        if reply_to and self.draft_reply(cid) == reply_to:
            self.chats[cid].pop("entwurf_antwort")

    def draft_reply(self, cid):
        """f004: the message I had begun to answer here (its mid) – it waits with the draft, like Messages."""
        return (self.chats.get(cid) or {}).get("entwurf_antwort")

    def set_draft_reply(self, cid, mid):
        if cid not in self.chats or self.draft_reply(cid) == (mid or None):
            return
        self._chat_setting(cid, "entwurf_antwort", mid or None, tell=False)

    def has_draft(self, cid):
        """f003: something begun here – text or the answer to a message – shown in the list as „Entwurf:“."""
        return bool(self.draft(cid).strip() or self.draft_reply(cid) or (self._draft_folder(cid) / "liste.bin").exists())

    # Photos waiting in the input stay with their conversation, also after LiChat was closed – only on this device, sealed in
    # entwuerfe/<hash of the chat>/, never sent, gone once they are sent. The same files as on Android.

    def _draft_folder(self, cid):
        return self.folder / "entwuerfe" / hashlib.sha256(cid.encode()).hexdigest()[:32]

    def _draft_seal(self, data):
        nonce = os.urandom(12)
        return DRAFT_MAGIC + nonce + AESGCM(self.key).encrypt(nonce, data, DRAFT_MAGIC)

    def _draft_open(self, path):
        sealed = path.read_bytes()
        at = len(DRAFT_MAGIC)
        return AESGCM(self.key).decrypt(sealed[at:at + 12], sealed[at + 12:], DRAFT_MAGIC)

    def draft_photos(self, cid):
        """[{data, name, mime, once, secret, marked, as_file}]"""
        folder = self._draft_folder(cid)
        try:
            return [{"data": self._draft_open(folder / o["datei"]), "name": o.get("name", "Foto.jpg"), "mime": o.get("mime", "image/jpeg"),
                     "once": bool(o.get("einmal")), "secret": bool(o.get("geheim")), "as_file": bool(o.get("datei_art")), "marked": bool(o.get("markiert")),
                     **({"alt": o["beschreibung"]} if o.get("beschreibung") else {}),
                     **({"path": o["pfad"], "seconds": o.get("dauer", 0)} if o.get("pfad") else {})}
                    for o in json.loads(self._draft_open(folder / "liste.bin"))]
        except (OSError, ValueError, KeyError, InvalidTag):
            return []

    def set_draft_photos(self, cid, photos):
        import shutil
        folder = self._draft_folder(cid)
        shutil.rmtree(folder, ignore_errors=True)
        if not photos:
            return
        folder.mkdir(parents=True, mode=0o700)
        listed = []
        for n, p in enumerate(photos):
            write_private(folder / f"{n}.bin", self._draft_seal(p["data"]))
            listed.append({"datei": f"{n}.bin", "name": p["name"], "mime": p["mime"], "einmal": p["once"], "geheim": p["secret"],
                           "datei_art": p["as_file"], "markiert": p["marked"], **({"beschreibung": p["alt"]} if p.get("alt") else {}), **({"pfad": p["path"], "dauer": p.get("seconds", 0)} if p.get("path") else {})})
        write_private(folder / "liste.bin", self._draft_seal(json.dumps(listed).encode()))

    def receipts_for(self, cid):
        """Read receipts in this chat: its own setting, else the general one (Apple: per conversation)."""
        own = self.chats.get(cid, {}).get("lesebestaetigungen")
        return self.read_receipts if own is None else bool(own)

    def _read_unsaid(self, cid=None):
        """Before read receipts change (under the lock): what was read without them is never told later (80fabe7c)."""
        for c in [cid] if cid else list(self.chats):
            if c in self.chats and not is_fedi_id(c) and not self.receipts_for(c):
                self._told_so_far(self.chats[c])

    def _told_so_far(self, chat):
        index = self._read_index(chat)
        for m in chat["messages"][:index + 1] if index is not None else []:
            if m.get("mid") and m.get("from") not in ("", self.username) and not m.get("system"):
                m["gelesen_gemeldet"] = True

    def set_receipts_for(self, cid, on):
        """None = like the general setting again."""
        with self.lock:
            self._read_unsaid(cid)
        self._chat_setting(cid, "lesebestaetigungen", None if on is None else bool(on))

    def pin(self, cid, on):
        self._chat_setting(cid, "angeheftet", int(time.time()) if on else None)

    def pinned(self):
        """Pinned conversations, first pinned first (like the Mac's grid)."""
        chats = self.visible_chats()
        return sorted((c for c, chat in chats.items() if chat.get("angeheftet") and not chat.get("archiviert")), key=lambda c: chats[c]["angeheftet"])

    def _read_up_to(self, cid):
        chat = self.chats[cid]
        last = next((m.get("mid") for m in reversed(chat["messages"]) if m.get("mid") and not m.get("morse")), None)
        if chat.get("ungelesen"):
            self._chat_setting(cid, "ungelesen", None)
        if last and chat.get("gelesen_mid") != last:
            self._chat_setting(cid, "gelesen_mid", last)
        chat.pop("gelesen_hier", None)
        with self.lock:
            if self._vanish_begin(chat, time.time()):
                self.save()

    @staticmethod
    def _read_index(chat):
        """Where the read marker stands in chat["messages"] (deleted ones too): its index, -1 = nothing read yet, None = nobody
        reads there (my devices among themselves, calls to all). 84732f1b: the marker can name a message this device does not have – read on the phone up to one
        that could not be decrypted here or of a kind this LiChat does not know. Then everything here until that moment
        counts as read: the last message this device had then is kept as „gelesen_hier“ (only on this device). Without a
        marker that one alone counts, for what was here already when it came in (_read_so_far)."""
        if chat.get("intern") or chat.get("removed") == "rundruf":
            return None
        marker = chat.get("gelesen_mid")
        if marker is None and not chat.get("gelesen_hier"):
            return -1
        messages = chat["messages"]
        for anchor in (marker, chat.get("gelesen_hier")):
            if anchor:
                index = next((i for i in range(len(messages) - 1, -1, -1) if messages[i].get("mid") == anchor), None)
                if index is not None:
                    return index
        if marker is not None and "gelesen_hier" not in chat:
            chat["gelesen_hier"] = next((m.get("mid") for m in reversed(messages) if m.get("mid")), "")
            return len(messages) - 1
        return -1

    @staticmethod
    def _read_so_far(chat, messages):
        """These were here already or came with a history: read, as long as no marker says anything else. Only on this device."""
        if chat.get("gelesen_mid") is None and "gelesen_hier" not in chat:
            chat["gelesen_hier"] = next((m["mid"] for m in reversed(messages) if m.get("mid")), "")

    def _older_marker(self, chat, mid):
        """From another device of mine, late: it had read less than is read here already. „Als ungelesen markieren“ is a key of its own."""
        there = next((i for i, m in enumerate(chat["messages"]) if mid and m.get("mid") == mid), None)
        here = self._read_index(chat)
        return there is not None and here is not None and there < here

    def mark_unread(self, cid):
        """„Als ungelesen markieren“ – the blue dot comes back (on all my devices)."""
        self._chat_setting(cid, "ungelesen", True)

    def unread(self, cid):
        """How many messages of others came after the read marker (a chat marked unread counts at least 1)."""
        chat = self.chats[cid]
        index = self._read_index(chat)
        after = [] if index is None else [m for m in chat["messages"][index + 1:] if not m.get("geloescht")]
        count = sum(1 for m in after if m.get("from") not in ("", self.username) and (not m.get("system") or missed(m, self.username)))
        return max(count, 1 if chat.get("ungelesen") else 0)

    def unread_mids(self, cid):
        """What „↑ 3 ungelesene Nachrichten“ means, in order: the same as [unread] counts."""
        chat = self.chats[cid]
        index = self._read_index(chat)
        return [] if index is None else [m["mid"] for m in chat["messages"][index + 1:] if m.get("mid") and not m.get("geloescht")
                                         and m.get("from") not in ("", self.username) and (not m.get("system") or missed(m, self.username))]

    def first_unread(self, cid):
        """The mid of the first unread message (for „↑ Zur ersten ungelesenen“), or None."""
        return next(iter(self.unread_mids(cid)), None)

    # blocking and filters (1f800b4f)

    @property
    def blocked(self):
        return self.profiles.setdefault("blockiert", {})

    def block(self, username, on=True):
        """Nothing more from this person: messages, reactions, „tippt“ are dropped, no receipts go back, no notification."""
        with self.lock:
            if on:
                self.blocked[username] = int(time.time())
                self.not_checked(username)
            else:
                self.blocked.pop(username, None)
            self.save()
        if on:
            self._status_block(username, tell=True)
        if on and far(username):
            self.new_delivery_key()
        self._tell_own_devices({"t": "blockiert", "name": username, "an": bool(on)})
        if on:
            self._send_status()

    def known(self, cid):
        """Bekannt: someone in my contacts, or a chat I wrote in myself; else Unbekannt (Apple's filter)."""
        chat = self.chats[cid]
        if is_fedi_id(cid):
            return True             # accepted, or begun by me
        others = [u for u in chat.get("roster", {}) if u != self.username]
        return any(u in self.contacts for u in others) or any(m.get("from") == self.username and not m.get("system") for m in chat["messages"])

    def filtered(self, which="alle"):
        """alle | bekannt | unbekannt | ungelesen | archiviert | geloescht – the list as the filter shows it."""
        chats = {c: chat for c, chat in self.visible_chats().items()}
        if which == "geloescht":
            return [c for c, chat in chats.items() if chat.get("geloescht") or any(m.get("geloescht") for m in chat["messages"])]
        shown = [c for c, chat in chats.items() if not chat.get("geloescht") and bool(chat.get("archiviert")) == (which == "archiviert")]
        if which == "bekannt":
            return [c for c in shown if self.known(c)]
        if which == "unbekannt":
            return [c for c in shown if not self.known(c)]
        if which == "ungelesen":
            return [c for c in shown if self.unread(c)]
        return shown

    # „Zuletzt gelöscht“ (a0ceee6e) – only on this device, 30 days, then gone

    def delete_chat(self, cid):
        if cid == NOTES:
            return self._notes_delete()
        self._chat_setting(cid, "geloescht", int(time.time()), tell=False)
        if self.is_fedi(cid):
            self._fedi_say(cid, "geloescht")

    def delete_message(self, cid, mid):
        if cid == NOTES:
            return self._notes_delete(mid)
        with self.lock:
            message = self._mine(cid, mid)
            message["geloescht"] = int(time.time())
            self.save()

    def deleted_words(self, cid):
        """(when, what) „Zuletzt gelöscht“ says about a conversation: which messages are gone, not the last one still there."""
        chat = self.chats[cid]
        if chat.get("geloescht"):
            count = sum(1 for m in chat["messages"] if not m.get("system"))
            return chat["geloescht"], "Ganzes Gespräch" + (f", {count} Nachricht{'en' if count > 1 else ''}" if count else "")
        gone = sorted((m for m in chat["messages"] if m.get("geloescht")), key=lambda m: m["geloescht"])
        if not gone:
            return 0, ""
        said = ("Du: " if gone[-1].get("from") == self.username else "") + self.describe(gone[-1])
        return gone[-1]["geloescht"], f"Gelöscht: {said}" if len(gone) == 1 else f"{len(gone)} Nachrichten gelöscht, zuletzt: {said}"

    def restore(self, cid, mid=None):
        """Back from „Zuletzt gelöscht“: the conversation, or one message."""
        if cid == NOTES:
            return self._notes_restore(mid)
        with self.lock:
            if mid is None:
                self.chats[cid].pop("geloescht", None)
                for m in self.chats[cid]["messages"]:
                    m.pop("geloescht", None)
            else:
                self._mine(cid, mid).pop("geloescht", None)
            self.save()

    def purge(self, cid=None, mid=None, now=None):
        """Gone for good: what was deleted 30 days ago (or now, when asked). A conversation stays a member of its group
        (empty and hidden) – a new message brings it back. What was attached goes from the disk, too."""
        limit, over = (now or time.time()) - self.DELETED_DAYS * 86400, []
        with self.lock:
            for c, chat in self.chats.items():
                if cid and c != cid:
                    continue
                if c == NOTES:
                    over += self._notes_purge(bool(cid), mid, limit)
                    continue
                old = chat.get("geloescht")
                whole = bool(old and (cid or old < limit) and mid is None)
                due = [m for m in chat["messages"] if whole or m.get("geloescht") and (
                    (mid and m.get("mid") == mid) or (not mid and (cid or m["geloescht"] < limit)))]
                if whole and (due or old != 1):
                    chat["geloescht"] = 1          # hidden, nothing left to restore
                    for begun in ("entwurf", "entwurf_antwort", "entwurf_zitat", "frueh"):       # as on Android
                        chat.pop(begun, None)
                    self.set_draft_photos(c, [])
                    over.append(None)
                if due:
                    self._marker_stays(chat, {m["mid"] for m in due if m.get("mid")})
                    chat["messages"] = [m for m in chat["messages"] if not any(m is one for one in due)]
                    over += due
            if over or cid:
                self.save()
            ids = {(m.get("anhang") or {}).get("id") for m in over if m} - {None}
            if ids:             # only now: had it not been kept, they would still be needed
                for name in ids - {(m.get("anhang") or {}).get("id") for chat in self.chats.values() for m in chat["messages"]}:
                    self._forget_sealed(name)
        if cid == NOTES:
            self.notes_soon()

    _purged = None                          # when it was looked through last

    def purge_due(self, now=None):
        """„Zuletzt gelöscht“ empties itself: looked through after the start, then once a day. By the clock here and that of my server – one that is
        far ahead must not take anything away."""
        now = min(time.time(), self.status_now()) if now is None else now
        if self._purged is None or abs(now - self._purged) >= 86400:
            self._purged = now
            try:
                self.purge(now=now)
            except OSError:
                self._purged = None         # not kept, no room on the disk: with the next fetch

    # Whose receipt counts for one of my messages (4e727b92): who was there when it went out, and still is. Only once somebody comes in later it is noted,
    # message["an"]; checked against shared/haken/faelle.json, as the twin in Account.kt.

    def _who_is_in(self, chat, now, more=False):
        """Who is in this conversation changes, right before "roster" does. Somebody new: my messages that went out before keep whom they went to.
        Whoever goes is taken from there, also for when they come back. [more]: only added, the list may not be whole. Under the lock."""
        before, now = set(chat.get("roster_vorher") or chat["roster"]), set(now)
        if not more:
            chat.pop("roster_vorher", None)
        if not before:
            return                                 # just joined
        after = before | now if more else now
        came = after - before - {self.username}
        if came or before - after:
            for m in chat["messages"]:
                if m.get("from") != self.username or not m.get("mid"):
                    continue
                # The next try of these goes to everybody who is in it then.
                unsent = m.get("status") in ("wartet", "geplant") or m.get("status") == "fehler" and not m.get("kein_platz")
                if came and not unsent and "an" not in m:
                    m["an"] = sorted(before - {self.username})
                if "an" in m:
                    m["an"] = [u for u in m["an"] if u in after]
        if more and chat.get("roster_vorher"):
            chat["roster_vorher"] = sorted(after)

    @staticmethod
    def _emptied(chat):
        """Taken in again: the list comes with the next packet, until then I remember who was there. Under the lock."""
        if chat["roster"] and "roster_vorher" not in chat:
            chat["roster_vorher"] = sorted(chat["roster"])
        chat["roster"] = {}

    def tick(self, cid, message):
        """(state, time) of one of my messages: wartet | unterwegs (waits for another server) | fehler | gesendet | zugestellt | gelesen. In a group „zugestellt“ /
        „gelesen“ once everyone has it; „gelesen“ only while my own read receipts are on (mutual)."""
        state = message.get("status", "gesendet")
        if message.get("netz"):
            return state, message.get("status_um", message["at"])
        if message.get("ton_da") and state in ("wartet", "fehler"):
            return "zugestellt", message["ton_da"]           # the other device answered by sound; the network comes later
        if state in ("wartet", "fehler", "geplant"):
            return state, message["at"]
        others = [u for u in self.chats[cid]["roster"] if u != self.username and u in message.get("an", [u])]
        delivered, read = message.get("zugestellt", {}), message.get("gelesen", {})
        if others and self.receipts_for(cid) and all(u in read for u in others):
            return "gelesen", max(read[u] for u in others)
        if others and all(u in delivered or u in read for u in others):
            return "zugestellt", max((delivered.get(u) or read.get(u)) for u in others)
        if message.get("ton_da"):
            return "zugestellt", message["ton_da"]
        if self.waits(message):
            return "unterwegs", message["at"]        # another server has not taken it yet
        return "gesendet", message.get("gesendet", message["at"])

    def remove(self, cid, usernames):
        """Takes these people out of the conversation (test plan S2). The commit reaches everyone who was in it – the
        removed devices learn it and can read nothing after it."""
        names = sorted({u for u in usernames if u != self.username})
        self._must(cid, "verwalten")

        def plan():
            here = [n for n in names if n in self.members(cid)]
            if not here:
                return None
            roster = {u: d for u, d in self.chats[cid]["roster"].items() if u not in here}
            return {"commit": self.device.remove_members(bytes.fromhex(cid), here), "rest": self.targets(cid), "roster": roster,
                    "zeilen": [f"Du hast {self.display(n)} aus dem Gespräch entfernt." for n in here]}
        self._change(cid, plan)
        self._brought_by(cid, names)
        with self.lock:
            self._taken_out(cid, [n for n in names if n not in (self.chats[cid].get("gegangen") or [])])
            self.save()

    @staticmethod
    def _system(chat, text):
        """A grey line in the history (no bubble): who joined, who was taken out."""
        line = {"from": "", "system": True, "text": text, "at": int(time.time())}
        chat["messages"].append(line)
        return line

    # ------------------------------------------------------------------------------------------ attachments

    @staticmethod
    def prepare_photo(data, high=False):
        """A photo as it may leave: upright, at most 2048 px ([high]: 4096), JPEG – nothing else of the file (no EXIF: place,
        camera). HEIC and AVIF are read too (e3d7d0fd)."""
        from PIL import Image
        image = Account._read_picture(data)
        side = PHOTO_HIGH_PX if high else PHOTO_PX
        image.thumbnail((side, side), Image.LANCZOS)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=92 if high else 85, optimize=True)
        preview = image.copy()
        preview.thumbnail((320, 320), Image.LANCZOS)
        small = io.BytesIO()
        preview.save(small, "JPEG", quality=70)
        return out.getvalue(), small.getvalue()

    @staticmethod
    def picture_without_metadata(data):
        out = io.BytesIO()
        Account._read_picture(data).save(out, "JPEG", quality=95)
        return out.getvalue()

    @staticmethod
    def _read_picture(data):
        from .bilder import PictureError, read_picture
        try:
            return read_picture(data)
        except PictureError as error:
            raise CannotClean(str(error)) from None

    @staticmethod
    def clean_media(data, suffix):
        """The tracks copied unchanged into a fresh MP4 – no place, no times, no user data (ffmpeg, no re-encoding)."""
        with plain_folder(2 * len(data)) as folder:
            source, target = Path(folder) / f"ein.{suffix}", Path(folder) / f"aus.{suffix}"
            source.write_bytes(data)
            Account.clean_media_file(source, target)
            return target.read_bytes()

    @staticmethod
    def clean_media_file(source, target):
        """No cover picture either (V): that is a photo of its own. And nothing of what stands beside the pictures (BESIDE_PICTURES)."""
        import subprocess
        try:
            seen = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "V", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
                                   "file:" + str(source)], capture_output=True, text=True, timeout=60)
            if seen.returncode != 0:                  # what is in it nobody knows then
                raise CannotClean("Video/Aufnahme lässt sich nicht lesen")
            told = seen.stdout.split()
            inside, known = [], [codec.strip(",") for codec in told]
            for n, codec in enumerate(known):
                if BESIDE_PICTURES.get(codec):
                    inside += [f"-bsf:v:{n}", "filter_units=remove_types=" + BESIDE_PICTURES[codec]]
                elif codec not in BESIDE_PICTURES:
                    inside += [f"-c:v:{n}", "libx264", f"-crf:v:{n}", "20", f"-preset:v:{n}", "veryfast", f"-pix_fmt:v:{n}", "yuv420p",
                               f"-filter:v:{n}", "pad=ceil(iw/2)*2:ceil(ih/2)*2", f"-bsf:v:{n}", "filter_units=remove_types=6"]
            anew = any(codec not in BESIDE_PICTURES for codec in known)
            result = subprocess.run(["ffmpeg", "-v", "error", "-y", "-protocol_whitelist", "file", "-i", "file:" + str(source), "-map", "0:V?", "-map", "0:a?",
                                     "-map_metadata", "-1", "-map_chapters", "-1", "-c", "copy", *inside,
                                     "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
                                     "-movflags", "+faststart", str(target)], capture_output=True, timeout=(1200 if anew else 300) + source.stat().st_size // (200_000 if anew else 5_000_000))
        except subprocess.TimeoutExpired:
            raise CannotClean("Das Bereinigen dieses Videos dauert zu lange") from None
        except OSError:
            raise LiChatError(fehlt.FFMPEG) from None
        if result.returncode != 0 or not target.exists():
            raise CannotClean("Video/Aufnahme lässt sich nicht ohne Metadaten verschicken")
        if "hevc" in known:
            bare_head(Path(target))

    def send_attachment(self, cid, data, name, mime, kind, duration=None, preview=None, once=False, secret=False, changed=None,
                        caption="", album=None, defer=False, wave=None, forwarded=False, pack=None, effect=None, high=False, round_=False,
                        reply_to=None, quote=None, anyway=False, words=""):
        """NotClean: nothing happened yet. [anyway]: then it goes as it is, as a file; only its name stays here.
        Encrypts [data] with its own key, uploads the encrypted bytes, then announces it end-to-end in the chat.
        [once]: a one-time picture (fe9f2029) or voice message (f095), [secret]: a photo pixelated until tapped (f9e3f055), [round_]: a round
        video message (f097), [reply_to], [quote]: as with send, [words]: what is on the picture (cc5b47c2). [data] may be a file: a video, a recording or any file is then never whole in memory (a7f06566)."""
        if kind in ("datei", "video"):
            if isinstance(data, Path):
                with open(data, "rb") as given:
                    mime = really(given.read(16), mime)
            else:
                mime = really(data, mime)
            if mime.startswith("image/"):
                kind = "datei"
        if isinstance(data, Path):
            if kind in ("bild", "sticker") or mime.startswith("image/"):
                if data.stat().st_size > ATTACHMENT_MAX:
                    raise LiChatError(TOO_LARGE)
                data = data.read_bytes()
            else:
                self.check_size(data.stat().st_size)
        if kind not in KINDS:
            raise LiChatError("unbekannte Art von Anhang")
        if self.chats[cid].get("removed"):
            raise LiChatError("Ein Rundruf geht nur als kurzer Text, mit Tönen, per Bluetooth oder gemorst." if cid == CALLS
                              else self.out_of(self.chats[cid]["removed"]))
        if waits := self.waiting_text(cid):
            raise LiChatError(waits)
        if anyway:
            if once or secret:             # as a file it would be neither
                raise LiChatError("Das geht mit dieser Art Anhang nicht")
            word = PLAIN.get(mime.partition("/")[0], ("", "Datei"))[1]
            ending = re.sub(r"[^a-z0-9]", "", str(name).rpartition(".")[2].lower())[:5] if "." in str(name) else ""
            return self._send_sealed(cid, data, f"{word}.{ending}" if ending else word, mime, "datei", None, None, False, False, changed, caption, None, defer, None,
                                     forwarded, None, effect, False, reply_to, quote)
        try:
            return self._send_clean(cid, data, name, mime, kind, duration, preview, once, secret, changed, caption, album, defer, wave, forwarded, pack, effect, high, round_,
                                    reply_to, quote, words)
        except CannotClean as error:
            if once or secret or kind == "sticker" or round_ or wave:
                raise LiChatError(str(error)) from None
            thing = "video" if mime.startswith("video/") else "audio" if mime.startswith("audio/") or kind == "sprache" else "image"
            raise NotClean(PLAIN[thing][0]) from error

    def _send_clean(self, cid, data, name, mime, kind, duration, preview, once, secret, changed, caption, album, defer, wave, forwarded, pack, effect, high, round_, reply_to, quote, words=""):
        if kind == "sticker":
            # 32c97057: transparency and animation stay – only metadata goes; no preview, it is small anyway
            from .sticker import clean, file_name, sticker_id
            data, mime = clean(data)
            name, preview = file_name(mime, sticker_id(data)), None
        elif kind in ("bild", "datei") and not isinstance(data, Path) and (mime == "image/gif" or data[:6] in (b"GIF87a", b"GIF89a")):
            # A GIF stays a GIF – animated, looping (Michelle 999f37be): only comments, XMP and other extra blocks go.
            try:
                data, mime, kind = gif_without_metadata(data), "image/gif", "bild"
            except IndexError:
                raise CannotClean("GIF unvollständig") from None
            name = "Foto.gif"
            preview = self.prepare_photo(data)[1]          # the first frame as the preview
        elif kind == "bild":
            data, preview = self.prepare_photo(data, high)
            mime, name = "image/jpeg", "Foto.jpg"          # never the file's own name (930e680d): it tells the time, often more
        elif kind == "datei" and mime.startswith("image/") and mime not in ("image/gif", "image/svg+xml"):
            # Sent as a file: full size – but never with its metadata (Michelle: place, camera, time); shown as a picture
            # like on the iPhone (with its preview).
            data, mime, name = self.picture_without_metadata(data), "image/jpeg", "Foto.jpg"
            preview, kind = self.prepare_photo(data)[1], "bild"
        elif kind == "datei" and not mime.startswith(("video/", "audio/")) and self.file_names is not True:
            ending = re.search(r"\.([A-Za-z0-9]{1,8})$", str(name))          # a document keeps its name only if the person chose that (930e680d)
            name = f"Dokument.{ending[1].lower()}" if ending else "Dokument"
        elif kind in ("video", "sprache") or kind == "datei" and mime.startswith(("video/", "audio/")):
            # Without the container's metadata: an MP4 carries the place (©xyz) and the time of recording.
            video = kind == "video" or kind == "datei" and mime.startswith("video/")
            suffix, mime = ("mp4", "video/mp4") if video else ("m4a", "audio/mp4")
            name = "Video.mp4" if video else "Sprachnachricht.m4a" if name == "Sprachnachricht.m4a" else "Aufnahme.m4a"          # recorded here, or a file somebody chose
            if not video and (sound := self._own_format(data)):
                # MP3, Ogg, WAV and FLAC stay what they are, without a question (7a56fb6b)
                folder, clean_one, ending, mime = sound
                with folder:
                    return self._send_sealed(cid, clean_one if isinstance(data, Path) else clean_one.read_bytes(), f"Aufnahme.{ending}", mime, kind, duration, preview, once, secret,
                                             changed, caption, album, defer, wave, forwarded, pack, effect, round_, reply_to, quote)
            if isinstance(data, Path):
                with plain_folder(data.stat().st_size) as folder:
                    clean_one = Path(folder) / f"aus.{suffix}"
                    self.clean_media_file(data, clean_one)
                    if video and preview is None:
                        preview, duration = self._seen_film(clean_one, duration)
                    return self._send_sealed(cid, clean_one, name, mime, kind, duration, preview, once, secret, changed, caption, album, defer, wave,
                                             forwarded, pack, effect, round_, reply_to, quote)
            data = self.clean_media(data, suffix)
            if video and preview is None:
                with plain_folder(len(data)) as folder:
                    (Path(folder) / "aus.mp4").write_bytes(data)
                    preview, duration = self._seen_film(Path(folder) / "aus.mp4", duration)
        return self._send_sealed(cid, data, name, mime, kind, duration, preview, once, secret, changed, caption, album, defer, wave, forwarded, pack, effect, round_, reply_to, quote, words)

    @staticmethod
    def _own_format(data):
        """(folder to leave, the clean recording in it, ending, type), or None: not one of the formats of tonspur.py."""
        from . import tonspur
        size = data.stat().st_size if isinstance(data, Path) else len(data)
        with contextlib.ExitStack() as held:
            folder = Path(held.enter_context(plain_folder(size if isinstance(data, Path) else 2 * size)))
            source, target = data if isinstance(data, Path) else folder / "ein", folder / "aus"
            if source is not data:
                source.write_bytes(data)
            try:
                made = tonspur.clean(source, target)
            except tonspur.Unclear as error:
                raise CannotClean(f"Aufnahme lässt sich nicht ohne Metadaten verschicken: {error}") from None
            except OSError as error:
                raise LiChatError(fehlt.FFMPEG if isinstance(error, FileNotFoundError) else "Auf diesem Rechner ist dafür nicht genug Platz frei"
                                  if error.errno == errno.ENOSPC else "Die Aufnahme lässt sich nicht lesen") from None
            return (held.pop_all(), target, *made) if made else None

    @staticmethod
    def _seen_film(path, duration):
        """The small picture in the bubble and the length, as Android sends them."""
        from . import film
        picture, seconds = film.look(path, 320)
        return picture, seconds if duration is None else duration

    def _send_sealed(self, cid, data, name, mime, kind, duration, preview, once, secret, changed, caption, album, defer, wave, forwarded, pack, effect, round_,
                     reply_to=None, quote=None, words=""):
        """What is left without metadata: sealed, shown, sent."""
        if cid == NOTES and once:
            raise LiChatError(NOT_AS_NOTE)
        size = data.stat().st_size if isinstance(data, Path) else len(data)
        if once and kind not in ("bild", "sprache") or secret and kind != "bild":
            raise LiChatError("Das geht mit dieser Art Anhang nicht")
        if once and kind == "sprache":
            caption = ""            # the sentence for an older LiChat has that place
        if once:
            preview = None          # nothing of the picture stays in the chat
        key, nonce = os.urandom(32), os.urandom(12)
        # The bubble is there at once (cf647f61): the sealed bytes wait in the outbox until they are up.
        mid = secrets.token_hex(8)
        if isinstance(data, Path):
            folder = self.folder / "anhaenge"
            folder.mkdir(exist_ok=True, mode=0o700)
            if shutil.disk_usage(folder).free < size + DISK_SPARE:
                raise LiChatError("Auf diesem Rechner ist dafür nicht genug Platz frei")
            digest, size = datei.seal(data, folder / (OUTBOX + mid), key, nonce, ATTACHMENT_MAGIC)
        else:
            sealed = nonce + AESGCM(key).encrypt(nonce, data, ATTACHMENT_MAGIC)
            self._keep_sealed(OUTBOX + mid, sealed)
            digest = hashlib.sha256(sealed).hexdigest()
            del sealed
        info = {"id": OUTBOX + mid, "schluessel": b64(key), "sha256": digest,
                "name": str(name)[:200], "mime": str(mime)[:100], "groesse": size, "art": kind}
        if duration is not None:
            info["dauer"] = round(float(duration), 1)
        if round_ and kind == "video":
            info["rund"] = True
        if kind == "sprache" and wave:
            info["welle"] = [max(0, min(31, int(v))) for v in list(wave)[:sprache.WAVE_MAX]]     # measured while recording (1a682a79)
        if preview:
            info["vorschau"] = b64(preview)
        if kind == "bild" and (words := fremdtext.picture_words(words)):
            info["beschreibung"] = words
        if once:
            info["einmal"] = True       # the sender cannot open it either (nothing kept here once it is up)
        if secret:
            info["geheim"] = True
        if kind == "sticker" and effect:
            from .sticker import EFFECTS as STICKER_EFFECTS
            if effect not in STICKER_EFFECTS:
                raise LiChatError("unbekannter Sticker-Effekt")
            info["effekt"] = effect          # only the name – the receiver's sensors make it move
        if kind == "sticker" and pack:
            info["paket"] = {"id": str(pack.get("id", ""))[:64], "name": str(pack.get("name", ""))[:80]}
            if pack.get("signal"):
                info["paket"]["signal"] = {"id": pack["signal"]["id"], "key": pack["signal"]["key"]}
        at = int(time.time())
        # The caption lives in the same message as the picture (2fcc3eef, like Messages) – one bubble, one delivery.
        message = {"from": self.username, "text": str(caption or "").strip(), "at": at, "anhang": info, "mid": mid, "status": "wartet"}
        if forwarded:
            message["weitergeleitet"] = True
        if self.chats[cid].get("schutz"):
            message["schutz"] = True
        if album and not once and not secret:
            message["album"] = dict(album)      # photos picked together stay together (5749ebd0)
        if answer := self._answer_to(cid, reply_to, quote):
            message["antwort"] = answer
        if self.vanish_after(cid):
            message["frist"] = self.vanish_after(cid)
        if cid == NOTES:
            self._as_note(message)
        if defer:
            self._lay(cid, message, message["text"], None, reply_to, quote)
            return message          # an album shows up whole once its first photo goes up – not growing bubble by bubble
        with self.lock:
            self.chats[cid]["messages"].append(message)
            self._draft_sent(cid, message.get("text", ""), reply_to=reply_to)
            self.save()
        if changed:
            changed()
        if cid == NOTES:
            return self.notes_soon()
        return self._upload(cid, message, changed)

    @property
    def stickers(self):
        """The sticker shelves of this account (32c97057), sealed with the account key."""
        if getattr(self, "_stickers", None) is None:
            from .sticker import StickerStore
            self._stickers = StickerStore(self.folder / "sticker", self.key)
        return self._stickers

    def send_sticker(self, cid, sid, changed=None, effect=None, reply_to=None, quote=None, defer=False):
        """A sticker from the shelves into the chat – its pack named, a Signal pack with its key (to take over); an own
        sticker with the effect it was made with, unless [effect] says another ("" = none)."""
        entry, pack = self.stickers.find(sid)
        if entry is None:
            raise LiChatError("Diesen Sticker gibt es nicht mehr")
        data = self.stickers.data(sid)
        chosen = entry.get("effekt") if effect is None else (effect or None)
        message = self.send_attachment(cid, data, "", entry["mime"], "sticker", changed=changed, pack=pack, effect=chosen, reply_to=reply_to, quote=quote, defer=defer)
        self.stickers.used(sid)
        return message

    def keep_sticker(self, info):
        """„Zu meinen Stickern“: a received sticker into my shelf – only on a tap, never by itself (with its effect)."""
        sid = self.stickers.keep(self.open_attachment(info), info.get("mime"), pack=info.get("paket"))
        if info.get("effekt"):
            entry, _pack = self.stickers.find(sid)
            entry["effekt"] = info["effekt"]
            self.stickers._save()
        return sid

    @staticmethod
    def new_album(count):
        """A fresh album: a function nr (1…) → {id, nr, anzahl}."""
        album = secrets.token_hex(8)
        return lambda nr: {"id": album, "nr": nr, "anzahl": count}

    def cancel_upload(self, mid):
        if mid in self.uploads:
            self._cancelling.add(mid)

    def _upload(self, cid, message, changed=None):
        """Up with it (if it still waits in the outbox), then delivered. Fails → „Nicht gesendet“, the bytes stay for a
        retry; cancelled → the bubble and the bytes go."""
        info, mid, changed = message["anhang"], message["mid"], changed or self.moved
        if info["id"].startswith(OUTBOX):
            path = self.folder / "anhaenge" / info["id"]
            if not path.exists():
                self._not_sent(cid, mid)
                raise LiChatError("Anhang ist nicht mehr da – bitte neu senden")
            self.uploads[mid] = 0.0
            if changed:
                changed()

            def step(sent, total):
                share = sent / total
                if abs(share - self.uploads.get(mid, 0)) >= (0.01 if total > 50 << 20 else 0.04) or sent == total:
                    self.uploads[mid] = share
                    if changed:
                        changed()
            try:
                self._in_order(cid)             # may nothing be sent here, nothing goes up either (715c1e55)
                people = len([m for m in self.members(cid) if m != self.username])
                once = info.get("einmal")
                attachment = self._send_up(message, path, max(1, people) if once else 0, step, lambda: mid in self._cancelling)
                with self.lock:
                    message.pop("hoch", None)
                    mine = self.find_message(cid, mid)
                    if not self._may_leave(cid, mine):
                        # Deleted or called back while it went up: nobody gets its key.
                        if mine is None or mine.get("zurueckgerufen"):
                            path.unlink(missing_ok=True)
                        self._not_sent(cid, mid)
                        return None
                    mine["anhang"]["id"] = attachment
                    if once:
                        path.unlink(missing_ok=True)
                    else:
                        path.rename(path.with_name(attachment))
                    self.save()
                    message = mine
            except UploadCancelled:
                self._drop_begun(message)
                with self.lock:
                    self.chats[cid]["messages"] = [m for m in self.chats[cid]["messages"] if m.get("mid") != mid]
                    self.save()
                path.unlink(missing_ok=True)
                return {}
            except Exception as error:
                self._not_sent(cid, mid)
                if isinstance(error, (LiChatError, ValueError, OSError)):
                    raise
                raise LiChatError("Nicht gesendet", detail=repr(error)) from error
            finally:
                self.uploads.pop(mid, None)
                self._cancelling.discard(mid)
                if changed:
                    changed()
        payload = sprache.packed(message)
        payload.update({flag: True for flag in FLAGS if message.get(flag)})
        return self._deliver(cid, message, payload)

    def _keep_sealed(self, attachment, sealed):
        folder = self.folder / "anhaenge"
        folder.mkdir(exist_ok=True, mode=0o700)
        write_private(folder / attachment, sealed)

    def open_attachment(self, info):
        """The plain bytes: from the local (still encrypted) copy or fetched again – checked against the SHA-256 the sender
        announced, then decrypted. Nothing plain is stored here; the app writes a temporary file only to show it.
        For what must be in memory anyway, a picture; everything else: open_into."""
        sealed = self._sealed_here(info).read_bytes()
        if hashlib.sha256(sealed).hexdigest() != info["sha256"]:
            raise LiChatError("Anhang beschädigt oder verändert")
        return AESGCM(unb64(info["schluessel"])).decrypt(sealed[:12], sealed[12:], ATTACHMENT_MAGIC)

    def open_into(self, info, target, progress=None, cancelled=None):
        """The same into the file [target] (0600), never whole in memory."""
        try:
            datei.unseal(self._sealed_here(info, progress, cancelled), target, unb64(info["schluessel"]), info["sha256"], ATTACHMENT_MAGIC, announced(info) if type(info.get("groesse")) is int else None)
        except datei.Altered:
            raise LiChatError("Anhang beschädigt oder verändert") from None
        return target

    def _sealed_here(self, info, progress=None, cancelled=None):
        """The sealed file, fetched if it is not here yet. Only what matches the sender's SHA-256 is kept."""
        if info["id"].startswith(MISSING):
            raise LiChatError(NOT_HERE)
        path = self.folder / "anhaenge" / info["id"]
        if not path.exists():
            path.parent.mkdir(exist_ok=True, mode=0o700)
            try:
                self._fetch_sealed(info, path, progress, cancelled)
            except LiChatError as error:
                if error.status in (404, 410) and self._note_file_gone(info):
                    raise LiChatError(NOT_HERE) from None
                raise
        return path

    def _forget_sealed(self, attachment):
        (self.folder / "anhaenge" / attachment).unlink(missing_ok=True)

    def once_state(self, message, now=None):
        """A one-time picture or voice message: "eigen" (I sent it), "neu", "geoeffnet" or "abgelaufen" (14 days unopened); else None."""
        info = message.get("anhang") or {}
        if not info.get("einmal"):
            return None
        if message.get("from") == self.username:
            return "eigen"
        if message.get("geoeffnet"):
            return "geoeffnet"
        if (now or time.time()) - message.get("at", 0) > ONCE_DAYS * 86400:
            return "abgelaufen"
        return "neu"

    def open_once(self, cid, mid):
        """The one-time picture's bytes – only in memory, once: afterwards it is marked opened here, my other devices drop
        it, the sender sees „Geöffnet“ and the server deletes it when every other person has opened it."""
        data = self.fetch_once(cid, mid)
        try:
            self.once_opened(cid, mid)
        except LiChatError:
            pass                    # written down, it goes out later; what is loaded is shown all the same (731254d6)
        return data

    def fetch_once(self, cid, mid):
        """The bytes, not opened yet: a voice message counts as opened when it starts to play (once_opened)."""
        message = next((m for m in self.chats[cid]["messages"] if m.get("mid") == mid), None)
        if message is None or self.once_state(message) != "neu":
            raise LiChatError("Das lässt sich nicht mehr öffnen")
        info = message["anhang"]
        try:
            sealed = self.server.raw("GET", self._kept_at(info), most=announced(info) + 28)
        except LiChatError as error:
            if error.status not in (404, 410):
                raise               # offline: try again later
            with self.lock:
                message["geoeffnet"] = int(time.time())
                forget_words(message)
                self.save()
            raise LiChatError("Das ist nicht mehr da")
        if hashlib.sha256(sealed).hexdigest() != info["sha256"]:
            raise LiChatError("Anhang beschädigt oder verändert")
        return AESGCM(unb64(info["schluessel"])).decrypt(sealed[:12], sealed[12:], ATTACHMENT_MAGIC)

    def mark_opened(self, cid, mid):
        """Here at once, before the first sound. → may it be opened? Not a second time, and not if another device was quicker."""
        with self.lock:
            message = self.find_message(cid, mid) if cid in self.chats else None
            if message is None or self.once_state(message) != "neu":
                return False
            message["geoeffnet"] = int(time.time())
            forget_words(message)
            self._add(cid, {"t": OPENED, "mid": mid, "at": message["geoeffnet"]})
            self.save()
        return True

    def once_opened(self, cid, mid):
        """Opened: said to the server, my other devices and the sender – now, or when there is a way again (nachtraege.py)."""
        self.mark_opened(cid, mid)
        self.send_addenda(cid, mid, OPENED)

    def report_screenshot(self, cid, mid):
        """The phone saw a screenshot while a one-time picture was open: a fixed line for everyone in the chat."""
        with self.lock:
            self._still_inside(cid)
            self._add(cid, {"t": "bildschirmfoto", "mid": mid, "at": int(time.time())})
            self._system(self.chats[cid], "Du hast ein Bildschirmfoto von einem Foto gemacht, das man nur einmal ansehen kann.")
            self.save()
        self.send_addenda(cid, mid, "bildschirmfoto")

    def media(self, cid):
        """The info's overview like on the iPhone (43358d35): photos and videos, links, documents, voice messages – sent and
        received, newest first. One-time pictures never; secret ones carry "geheim" (the app pixelates them)."""
        found = {"fotos": [], "links": [], "dokumente": [], "sprache": []}
        for message in reversed(self.chats[cid]["messages"]):
            if message.get("system") or message.get("zurueckgerufen") or message.get("geloescht"):
                continue
            info = message.get("anhang")
            if info:
                if info.get("einmal"):
                    continue
                group = {"bild": "fotos", "video": "fotos", "sprache": "sprache"}.get(info.get("art"), "dokumente")
                found[group].append(message)
            else:
                for link in find_links(message.get("text", "")):
                    if link[2].startswith(("http://", "https://")):
                        found["links"].append({"url": link[2], "message": message})
        return found

    @staticmethod
    def describe(message):
        """One line for the list and notifications: the text, or what the attachment is."""
        if message.get("hinweis") and not message.get("zurueckgerufen"):
            return message["hinweis"]              # the text stays covered (fedi.py)
        if message.get("zurueckgerufen"):
            return "Nachricht zurückgezogen"
        info = message.get("anhang")
        if message.get("effekt") == "tinte" and not info:
            return "Verdeckte Nachricht"       # f012: covered there too
        if message.get("umfrage"):
            return umfrage.short(message["umfrage"])
        if not info:
            from .formatting import preview_text
            words, there = preview_text(message.get("text", "")), message.get("anhaenge") or []        # there: over the Fediverse
            if there and not message.get("geloescht") and (there[0].get("art") == "bild" or not words.strip()):
                label = {"bild": "Foto", "video": "Video", "ton": "Ton", "umfrage": "Umfrage", "zitat": "Zitat"}.get(there[0].get("art"), "Datei")
                return f"{label}: {words}" if words.strip() else label
            return words
        if info.get("einmal"):
            return "Sprachnachricht · Einmal anhören" if info.get("art") == "sprache" else "Foto · Nur einmal ansehen"
        label = {"bild": "Foto", "video": "Videonachricht" if info.get("rund") else "Video", "sprache": "Sprachnachricht", "sticker": "Sticker"}.get(info.get("art"), "Datei: " + info.get("name", ""))
        from .formatting import preview_text
        caption = preview_text((message.get("text") or "").strip())
        return f"{label}: {caption}" if caption else label        # with its caption (2fcc3eef)

    def members(self, cid):
        """The people in it – each once, however many devices they have (Michelle 8534fe11: Olaf's second device made his
        chat with Michelle look like a group of three)."""
        if self.chats.get(cid, {}).get("removed") or cid == NOTES:
            return [self.username]
        if self.chats.get(cid, {}).get("wartet") is not None:
            return [self.username, *self.chats[cid]["wartet"]]
        return list(dict.fromkeys(self.device.members(bytes.fromhex(cid))))

    def safety_code(self, cid):
        if self.chats.get(cid, {}).get("removed") or self.chats.get(cid, {}).get("wartet") is not None:
            return ""
        """Groups of five digits, the same on every member's device (compare in person or by phone)."""
        raw = bytes(self.device.safety_code(bytes.fromhex(cid)))
        return " ".join(f"{int.from_bytes(raw[i:i + 4], 'big') % 100000:05d}" for i in range(0, len(raw) - 3, 4))

    # ------------------------------------------------------------------------------------------ mailbox

    def fetch(self, wait=0, tell=None):
        """[tell]: gets what arrived at once – what the packets left to do may take long (35cda9c6); returned is then only what that brought.
        Fetches the mailbox, decrypts, keeps – and only then acknowledges. Returns what is new for the user:
        [{"chat", "from", "text", "at"} | {"chat", "joined": True} | {"chat", "problem"}].
        [wait] seconds: the server answers as soon as something arrives (the app's standing connection, no push
        service). Only one fetch at a time per account – the app's listener thread."""
        try:
            news, more = self._fetch_packets(0 if self._aside else wait)       # something to tell already: no waiting
        except Exception:
            self._up_to_date = None
            raise
        self._up_to_date = time.time()
        self.purge_due()
        self._pause.fetched()
        news += self._history_due()

        def told(news):
            if tell and news:
                tell(news)
                return []
            return news
        news = told(news)
        while more:            # stopped at a history: it stands in front of what comes behind it
            try:
                part, more = self._fetch_packets()
            except LiChatError:
                break          # what is here already gets reported; the rest waits at the server
            news += told(part + self._history_due())
        self._follow_ups()
        with self.lock:
            news, self._aside = news + self._aside, []
        return news

    def _catch_up_first(self, now=False):
        """Before the first message after a break (a9694da5): meanwhile someone may have come in or linked a device, and what is
        written for the old round never reaches them. The news wait in _aside: the standing connection tells them, or the next fetch, and
        the console at its end (lichat-cli). [now]: however short the break was."""
        if not now and not self._pause.stale() and (not self.standing or self._up_to_date and abs(time.time() - self._up_to_date) < FRESH_S) or self._pause._busy():
            return
        news = self.fetch()
        with self.lock:
            self._aside = news + self._aside
        if self.standing:
            self.standing()

    def up_to_date(self, cid):
        """Before I write there: my mailbox is empty and no change of the group is missing. Raises when my server is out of reach."""
        self._catch_up_first()
        self._pause.ready(cid)

    def news_on_the_way(self):
        """What came in beside a fetch and nobody was told yet. For whoever ends now and never fetches again."""
        with self.lock:
            news, self._aside = self._aside, []
        return news

    def _follow_ups(self):
        """What the packets left to do: new key packages, taking out who left, „zugestellt“, my picture. Each on its own –
        one that fails stays owed for the next fetch and never costs the news."""
        with self._pause.by_itself():
            self._follow_up()

    def _follow_up(self):
        for step in (self._try_adopt, self._take_aside, self._owed_word, self._owed_ahead, self._keep_coming_back, self._phone_answer, self._keep_sound_keys, self._owed_vanish_words, self._owed_changes, self._owed_rosters, self._owed_numbers, self._owed_returns, self._owed_packages, self._check_supply, self._owed_removals, self._send_out, self._owed_receipts, self._owed_reads, self._owed_pictures, self._keep_lists, self._keep_own_devices, self._clear_own, self._renew_told, self._tell_waiting, self._owed_history, self._keep_own_state, self._keep_notes, self._keep_addresses, self._keep_roles, self._keep_elsewhere, self._owed_link_ends, self._keep_joins, self._keep_status, self._keep_fedi, self._ask_for_lost, self._give_again):
            try:
                step()
            except (LiChatError, ValueError, OSError):
                pass

    def _owed_packages(self):
        # Each welcome used up a key package of the supply: replace it (state saved before offering).
        count = self._owe_whole
        if count:
            with self.lock:
                packages = self.device.key_packages_for_others(count)
                self.save()
            self.server.call("POST", "/v1/key-packages", {"key_packages": [b64(p) for p in packages], "ganz": True})
            self._owe_whole -= count
            self._owe_packages -= count
        count = self._owe_packages
        if count:
            with self.lock:
                packages = self.device.key_packages(count)
                self.save()
            self.server.call("POST", "/v1/key-packages", {"key_packages": [b64(p) for p in packages]})
            self._owe_packages -= count

    def _check_supply(self):
        """Once a day: is there still a supply? A server set back to an older copy starts without one, and what is used up is replaced only
        one for one."""
        if time.time() - self._supply_asked < 86400:
            return
        try:
            there = self.server.call("GET", "/v1/key-packages")
        except LiChatError as error:
            if not refused(error):
                raise
            there = {}                                    # an older server
        for name, make, use in (("da", self.device.key_packages, True),
                                ("ganz", self.device.key_packages_for_others, self.connected and self.profiles.get("vorrat_ganz") == self.device.home)):
            if use and type(there.get(name)) is int and 0 <= there[name] < SUPPLY // 2:
                with self.lock:
                    packages = make(SUPPLY - there[name])
                    self.save()
                self.server.call("POST", "/v1/key-packages", {"key_packages": [b64(p) for p in packages], "ganz": name == "ganz"})
        self._supply_asked = time.time()

    def _still_leaving(self, cid):
        """Who said goodbye and is still in the MLS group (under the lock)."""
        chat = self.chats[cid]
        if chat.get("gegangen"):
            members = self._inside(cid)
            chat["gegangen"] = [n for n in chat["gegangen"] if n in members]
            if not chat["gegangen"]:
                chat.pop("gegangen")
        if chat.get("abschiede"):
            chat["abschiede"] = {n: a for n, a in chat["abschiede"].items() if n in (chat.get("gegangen") or [])}
            if not chat["abschiede"]:
                chat.pop("abschiede")

    def _owed_removals(self):
        """The first of those still here takes out who left – looked at anew each time: several may go at once, that first one too."""
        for cid, chat in list(self.chats.items()):
            names = set(chat.get("gegangen") or [])
            first = min(chat["roster"], key=self._whole_name if self._is_far(cid) else str, default=None) if names else None       # the same for everybody
            if names and not chat.get("removed") and self.roles(cid):
                self._take_out_left(cid, names)
                continue
            if first != self.username or chat.get("removed") or cid not in self._groups():
                continue
            left = [d for name in sorted(names) for d in self._devices_of(name)]     # they get the commit too (and forget the group)

            def plan(cid=cid, names=names, left=left):
                still = sorted(set(names) & set(self.members(cid)))
                if not still:
                    return None
                roster = {u: d for u, d in self.chats[cid]["roster"].items() if u not in still}
                return {"commit": self.device.remove_members(bytes.fromhex(cid), still), "roster": roster,
                        "rest": sorted(set(self.targets(cid)) | set(left))}
            try:
                self._change(cid, plan)
            except LiChatError as error:
                if refused(error) or not self._is_far(cid):
                    raise                    # another server out of reach holds up nothing here

    def _send_out(self, mine=None):
        """What has to get out, in its order. [mine]: this one refused for good is an error."""
        # Under the lock: sent by two at once, everyone would get it twice, and before the messages that build on it.
        with self.lock:
            while self.profiles.get("ausstehend"):
                no = None
                try:
                    self._post(**self.profiles["ausstehend"][0], kind="muss")
                except LiChatError as error:
                    if not refused(error):
                        raise
                    no = error
                sent = self.profiles["ausstehend"].pop(0)
                if not self.profiles["ausstehend"]:
                    self.profiles.pop("ausstehend_was", None)
                self.save()
                if no and sent["blob"] == mine:
                    raise no

    def _owed_changes(self):
        for cid in list(self.profiles.get("aenderungen") or {}):
            with self.lock:
                self._settle(cid)

    def _owed_rosters(self):
        bare = {c for c, chat in self.chats.items() if not chat["roster"] and not chat.get("removed")}
        # Across servers also: somebody whose key had not come yet when the list was made.
        gaps = {c for c in self._open_chats() if self._is_far(c) and c not in bare and set(self.chats[c]["roster"]) != set(self.members(c)) - set(self.chats[c].get("gegangen") or [])}
        for cid in self._owe_roster | gaps | (bare & self._bare):       # joined, and the list has not come by the next time either
            self._owe_roster.discard(cid)
            with self.lock:
                if cid in self._groups():
                    self._complete_roster(cid, bare=True)
                    self.save()
        self._bare = bare

    def _encrypted(self, cid, payload):
        """A packet for everyone in the conversation (under the lock). While a change of mine is under way nothing can be
        encrypted – it is settled first."""
        if self.profiles.get("rueckkehr_offen"):
            raise LiChatError(self.RETURN_LOCKED)      # no encryption while coming back – the ratchet must not advance (renewal.keep stays empty)
        if cid in (self.profiles.get("aenderungen") or {}):
            self._settle(cid)
        if cid not in self._groups():
            raise LiChatError("Du bist nicht mehr in diesem Gespräch")       # taken out, as it turned out just now
        if self.chats[cid].get("intern"):
            if self._not_mine_in(cid):
                raise LiChatError(self.BUSY)             # nothing goes in there until it is settled (_clear_own)
            # Every packet says what this group is: the one that said so first may have been lost, and it would stand in the list, empty.
            payload = {**payload, "intern": True, **({"devices": self.chats[cid]["roster"]} if payload.get("t") == "stand" else {})}
        packet = self.device.encrypt(bytes.fromhex(cid), self._payload(self._outward(cid, payload)))
        self._made[b64(MLS + bytes(packet))] = (cid, payload, self._renewals.get(cid, 0), self._keys_now(cid) if nachfragen.counts(payload) else [])          # until it is on its way (_post)
        while len(self._made) > 2000:
            self._made.pop(next(iter(self._made)))
        return packet

    def _in_order(self, cid, always=False, kind=None, leaving=False):
        """Before writing in a conversation: what I have missed, then a change of mine under way comes first. Nothing goes to
        a device nobody confirmed (_may_write), except – [always] – that I leave."""
        self._catch_up_first()
        if not leaving:
            self._pause.before(cid, kind)
        if waits := self.waiting_text(cid):
            raise LiChatError(waits)
        if not always:
            self._may_write(cid)
        if self.profiles.get("ausstehend") or cid in (self.profiles.get("aenderungen") or {}):
            with self.lock:
                self._settle(cid)
                self._send_out()

    def _owed_receipts(self):
        # „zugestellt“ for what just arrived (always on – only „gelesen“ can be switched off).
        for cid, mids in [(c, list(m)) for c, m in self._owe_delivered.items()]:
            if cid in self.chats and self.held(cid):
                continue                     # told once the person has decided
            if cid in self.chats and self._shut(cid):
                continue                     # one for all of them, once there is room
            try:
                sent = self._receipt(cid, "zugestellt", list(mids)) if cid in self.chats else None
                if sent:
                    self._post(sent[0], b64(MLS + bytes(sent[1])), kind="leise")
            except NotYet:
                continue
            except LiChatError as error:
                if not refused(error):
                    raise
            self._paid(self._owe_delivered, cid, mids)

    def _owed_pictures(self):
        # Joined a conversation: the others get my picture once I know who they are (the roster).
        for cid, gone in list((self.profiles.get("bild_offen") or {}).items()):
            if cid in self.chats and self.held(cid):
                continue
            try:
                for note in ([{"t": "profile", "bild": self.profiles["me"] or ""}] if self.profiles["me"] or gone else []) \
                        + ([{"t": "name", **self.profiles["name"]}] if self.profiles.get("name") else []):
                    if cid in self.chats:
                        with self._pause.by_itself():
                            self._group_message(cid, note)
            except NotYet:
                continue
            except LiChatError as error:
                if not refused(error) and not self.chats.get(cid, {}).get("removed"):
                    raise
            with self.lock:
                (self.profiles.get("bild_offen") or {}).pop(cid, None)
                self.save()

    def _owe_mine(self, cid, gone=False):
        """This chat still has to hear my picture and name – over a restart, too. [gone]: that I have none any more is news as well. Under the lock."""
        owed = self.profiles.setdefault("bild_offen", {})
        owed[cid] = gone or owed.get(cid, False)

    def _tell_mine(self):
        """After I changed them: the chats that were not up to date. Whoever cannot be told now stays owed."""
        try:
            self._catch_up_first()
            self._owed_pictures()
        except (LiChatError, OSError):
            pass

    def _fetch_packets(self, wait=0):
        """One round at the mailbox → (news, whether packets are left behind a history that has to come first)."""
        if self._aside_full():
            self.crowded = 60
            said, self._full_said = self._full_said, True
            return [] if said else [{"chat": None, "problem": self._full_text(), "geraete_hinweis": True}], False
        if wait:
            # The long wait happens outside the lock; what arrived is fetched again under it, so two processes on one
            # profile never handle (and acknowledge) the same packets twice.
            # The marks I know go along: who asked since the last answer is not waited for.
            known = (f"&beitritte={self._joining or ''}" if self._links() else "") + (f"&anfragen={self._asked or ''}" if self.connected else "")
            answer = self.server.call("GET", f"/v1/messages?warten={int(wait)}&pause=1{known}", timeout=TIMEOUT + wait)
            self._heard_time(answer.get("zeit"))
            self.crowded = min(max(answer["pause"], 1), 60) if type(answer.get("pause")) is int else 0
            if not answer["messages"]:
                self._asked, self._joining = answer.get("anfragen"), answer.get("beitritte")
                return [], False
        with self.lock:
            answer = self.server.call("GET", "/v1/messages")
            self._heard_time(answer.get("zeit"))
            waiting, self._asked, self._joining = self._in_rounds(answer["messages"]), answer.get("anfragen"), answer.get("beitritte")
            news, joined, done, more = [], 0, [], False
            handled = set(self.profiles.get("erledigt") or [])
            owed = bool(self.profiles.get("verlauf_offen"))      # one the server could not give before holds up nothing
            marks = []           # by content: the server starts its numbers over once the mailbox was empty
            for item in waiting:
                marks.append(hashlib.sha256(str(item["blob"]).encode()).hexdigest()[:32])
                if marks[-1] in handled:
                    done.append(item["id"])        # kept already, only the acknowledgement got lost
                    continue
                if item.get("art") is not None:          # set by my server alone; such an entry is never read as LiChat, nor the other way round
                    if item["art"] == "fediverse":
                        news.extend(self._fedi_packet(unb64(item["blob"])))
                    done.append(item["id"])
                    continue
                tag = body = b""
                try:
                    self._arrived = item.get("received")
                    blob = unb64(item["blob"])
                    tag, body = blob[:1], blob[1:]
                    if tag == WELCOME:
                        cid = bytes(self.device.join(body)).hex()
                        if {u for u, _ in self.device.identities(bytes.fromhex(cid))} <= {self.username}:
                            self._meet(bytes(self.device.inviter()))     # recognise A already at the invitation, but only in a group of just my own devices
                        if cid in self.chats:
                            # taken in again (take_in_again, Michelle 02.11.): the same conversation, readable from here on
                            out = self.chats[cid].pop("removed", None) is not None
                            if self.chats[cid].pop("wartet", None) is not None:
                                self._emptied(self.chats[cid])          # who is in it now, they say
                            if not self.chats[cid].get("roster"):
                                self.chats[cid]["ordnung_offen"] = b64(bytes(self.device.inviter()))          # came with the history
                            line = self._system(self.chats[cid], self._again_text(cid, out))
                            news.append({"chat": cid, "system": line["text"]})
                        else:
                            self.chats[cid] = {"title": "", "roster": {}, "messages": [], "ordnung_offen": b64(bytes(self.device.inviter()))}      # fern.py
                            joined += 1
                            self._waited_for(cid)
                            news.append({"chat": cid, "joined": True})
                        self._note_strangers(cid)
                        if not self.chats[cid].get("eigen_offen"):
                            news.extend(self._early_ones(cid))
                    elif tag == MLS and (cid := self._own_open(blob)):
                        self._keep_early_packet(cid, blob)               # behind those that wait already
                        news.extend(self._own_settled(cid))
                    elif tag == MLS:
                        news.extend(self._receive(blob))
                    elif tag == RETURN:
                        self._heard_return(blob)
                    else:
                        news.append({"chat": None, "problem": "unbekanntes Paket"})
                except Exception as error:
                    # Replayed, forged or from an epoch long gone: the core refused it. Or a wrong type inside (5ba0ae61) –
                    # whatever one packet does, the mailbox goes on: noted, acknowledged, never tried again. Not swallowed (Michelle 09.10.): its
                    # conversation shows a grey line, so nobody believes a message never came.
                    line = self._unreadable(tag, body, error)
                    if line:
                        news.append(line)
                self._arrived = None
                done.append(item["id"])
                if self.profiles.get("verlauf_offen") and not owed and item is not waiting[-1]:
                    more = True
                    break
                if self._aside_full():
                    break
            if not done:
                return news, False
            self.profiles["erledigt"] = marks
            try:
                self.save()
            except Exception:
                self._load()        # not kept: back to what is on the disk, so the packets can be read again
                raise
            self._owe_packages += joined
            self._owe_whole += sum(1 for n in news if n.get("joined") and self._is_far(n["chat"]))
            # Acknowledged before the lock opens: another process on this profile must not get these packets again.
            try:
                self.server.call("POST", "/v1/messages/ack", {"ids": done})
            except LiChatError:
                more = False        # they come once more and are only acknowledged then
        return news, more

    @staticmethod
    def _in_rounds(items):
        """The mailbox, what was written earlier in a conversation first (frueh.py)."""
        found = []
        for item in items:
            try:
                blob = unb64(item["blob"]) if item.get("art") is None else b""
                found.append(lichat_core.Device.about(blob[1:]) if blob[:1] == MLS else "einladung" if blob[:1] == WELCOME else "anderes")
            except Exception:
                found.append("unklar")
        return [items[place] for place in in_rounds(found)]

    def _know(self, blob):
        """Read already: the same packet once more (sent again because an answer got lost) is no news and no riddle."""
        self.profiles["nachgeholt"] = (self.profiles.get("nachgeholt") or [])[-499:] + [hashlib.sha256(blob).hexdigest()[:32]]

    def _read(self, body):
        """The core reads a packet; with it, which devices were in the group before."""
        conversation = bytes(lichat_core.Device.conversation_of(body))
        before = {(user, bytes(k)) for user, k in self.device.identities(conversation)} if conversation.hex() in self._groups() else set()
        roles = self.roles(conversation.hex())
        return {**self.device.receive(body), "rollen": roles, "vorher": {k for _, k in before}, "wer": before}

    def _receive(self, blob):
        """One packet of a conversation. From an epoch this device has not reached: the change in between is still under way
        or never came – it is on the server's list."""
        mark = hashlib.sha256(blob).hexdigest()[:32]
        if mark in (self.profiles.get("nachgeholt") or []):
            return []
        try:
            received = self._read(blob[1:])
        except PermissionError as error:
            return [self._not_taken(bytes(lichat_core.Device.conversation_of(blob[1:])).hex(), error, blob)]
        except Exception:
            conversation, epoch, _ = lichat_core.Device.about(blob[1:])
            cid = bytes(conversation).hex()
            if cid not in self._groups():
                # Someone wrote before the invitation got here (whoever sent it was cut off): read once it does.
                self._keep_early_packet(cid, blob)
                return []
            if epoch <= self.device.turn(bytes(conversation))[1]:
                raise
            if running() < self._ahead_next.get(cid, 0):
                return self._keep_ahead(cid, blob)
            before, self._ahead_below = self._ahead_below, epoch          # what waits comes first, but no change from here on
            try:
                caught = self._catch_up(cid, strict=True, to=epoch)
            except LiChatError:
                # No way to the list right now. Left unacknowledged, the packet would be back at once, round after round, and one server out
                # of reach would hold up every conversation – so it waits here (715c1e55).
                self._ahead_next[cid] = running() + AHEAD_S
                if self.device.turn(bytes(conversation))[1] < epoch:
                    return self._keep_ahead(cid, blob)
                caught = 1
            finally:
                self._ahead_below = before
            if not caught:
                raise
            self.chats.get(cid, {}).pop("voraus_voll", None)
            if mark in (self.profiles.get("nachgeholt") or []):
                return []
            received = self._read(blob[1:])
        self._know(blob)
        # (a change that comes in here takes the place of one of mine under way: _settle sees the new epoch)
        news = self._now_it_is_here(bytes(received["conversation"]).hex(), self._take_again(received, lichat_core.Device.about(blob[1:])[1]))
        if received["kind"] == "changed":
            self.chats.get(bytes(received["conversation"]).hex(), {}).pop("voraus_voll", None)
        news += self._ahead_now(bytes(received["conversation"]).hex(), changes=False)          # the next packet in the mailbox may be from this round
        return news

    def _keep_early_packet(self, cid, blob):
        early = [e for e in self.profiles.get("verfrueht") or [] if e["at"] > time.time() - 7 * 86400]
        self.profiles["verfrueht"] = early[-99:] + [{"chat": cid, "blob": b64(blob), "at": int(time.time())}]

    def _own_open(self, blob):
        """The conversation of this packet, as long as it is not settled whose devices are in it: a packet can be read only once."""
        if self._own_held():
            return None              # read at once – the word which are mine is among it –, and set aside (_take)
        cid = bytes(lichat_core.Device.conversation_of(blob[1:])).hex()
        return cid if (self.chats.get(cid) or {}).get("eigen_offen") else None

    def _own_settled(self, cid):
        """Asks once more (under the lock); once it is settled, what waited is read, in its order. → news"""
        if time.monotonic() < self._own_later.get(cid, 0) or self._judge_own(cid) is None:
            return []
        return self._early_ones(cid)

    def _keep_ahead(self, cid, blob):
        """A packet that waits for a change. Without room for it the conversation says so – once, until the change is there. → news"""
        kept, text = self.profiles.setdefault("voraus", []), b64(blob)
        here = [len(e["blob"]) for e in kept if e["chat"] == cid]
        if len(here) >= AHEAD_MAX or sum(here) + len(text) > AHEAD_BYTES or sum(len(e["blob"]) for e in kept) + len(text) > AHEAD_BYTES_ALL:
            chat = self.chats.get(cid)
            if chat is None or chat.get("voraus_voll"):
                return []
            chat["voraus_voll"] = True
            return [{"chat": cid, "system": self._system(chat, self.UNREADABLE)["text"]}]
        kept.append({"chat": cid, "blob": text, "at": self._arrived, "seit": self._ahead_since or int(time.time())})
        return []

    def _ahead_now(self, cid, changes=True):
        """What waits for the round reached now, or an earlier one. Asks nobody, and is called after every single change: read later, its keys are
        gone. A change may be among it, so round by round – without [changes] they wait on for _owed_ahead, once the mailbox is empty. → news"""
        news = []
        if self._ahead_reading or not any(e["chat"] == cid for e in self.profiles.get("voraus") or []):
            return news
        self._ahead_reading, before = True, self._ahead_below
        try:
            while cid in self._groups():
                here = self.device.turn(bytes.fromhex(cid))[1]
                if not changes:
                    self._ahead_below = here
                if not self._ahead_waits(cid, here):
                    break
                news += self._ahead_ones(cid, here)
        finally:
            self._ahead_reading, self._ahead_below = False, before
        return news

    def _ahead_waits(self, cid, to=None):
        """[to]: only what was written in this round or before."""
        found = []
        for entry in self.profiles.get("voraus") or []:
            if entry["chat"] == cid:
                _, epoch, change = lichat_core.Device.about(unb64(entry["blob"])[1:])
                if to is None or epoch <= to and (self._ahead_below is None or (epoch, change) < (self._ahead_below, True)):
                    found.append((epoch, change, entry))
        return [entry for *_, entry in sorted(found, key=lambda f: f[:2])]

    def _ahead_ones(self, cid, to=None):
        """What waited for a change of this conversation (under the lock), round by round – not in the order it came."""
        kept, mine = self.profiles.get("voraus") or [], self._ahead_waits(cid, to)
        if not mine:
            return []
        self.profiles["voraus"] = [e for e in kept if not any(e is m for m in mine)]
        self._ahead_next.pop(cid, None)
        news, arrived, since = [], self._arrived, self._ahead_since
        try:
            for item in mine:
                blob = unb64(item["blob"])
                self._arrived, self._ahead_since = item["at"], item["seit"]
                try:
                    if item["seit"] < time.time() - AHEAD_DAYS * 86400:
                        raise ValueError("Die Änderung davor ist nicht mehr gekommen")
                    news += self._receive(blob)
                except Exception as error:
                    line = self._unreadable(blob[:1], blob[1:], error)
                    if line:
                        news.append(line)
        finally:
            self._arrived, self._ahead_since = arrived, since
        return news

    def _owed_ahead(self):
        for cid in dict.fromkeys(e["chat"] for e in self.profiles.get("voraus") or []):
            if running() < self._ahead_next.get(cid, 0):
                continue
            with self.lock:
                news = self._ahead_ones(cid)
                try:
                    self.save()
                except Exception:
                    self._load()
                    raise
                self._aside += news

    def _early_ones(self, cid):
        """What came before the invitation into this conversation. From before my time in it: not for me, no word about it."""
        early = self.profiles.get("verfrueht") or []
        self.profiles["verfrueht"] = [e for e in early if e["chat"] != cid]
        news = []
        for item in early:
            if item["chat"] == cid:
                if self.chats.get(cid, {}).get("eigen_offen"):          # open again after one of them: the rest waits on
                    self.profiles["verfrueht"].append(item)
                    continue
                try:
                    news += self._receive(unb64(item["blob"]))
                except Exception:
                    pass
        return news

    def _take(self, received, epoch=None):
        cid = bytes(received["conversation"]).hex()
        chat = self.chats.setdefault(cid, {"title": "", "roster": {}, "messages": []})
        if chat.get("intern") and chat.get("removed") and chat.get("vergessen"):
            return []                # never was my devices' group
        if received["kind"] == "removed":
            if chat.get("removed") == self.username:
                return []      # I left myself – the commit only confirms it
            chat["removed"] = received["sender"]
            return [{"chat": cid, "removed": received["sender"]}]
        if received["kind"] != "message":
            # Keys or members changed: whoever is no longer in the group gets no more packets – and everyone still in it
            # reads who took whom out, like Messages (Michelle 31ec7628).
            members = self._inside(cid)
            gone = sorted(u for u in chat["roster"] if u not in members and not chat.get("removed"))
            self._remember_all(chat)
            if gone:
                self._who_is_in(chat, [u for u in chat["roster"] if u in members])
            chat["roster"] = {u: d for u, d in chat["roster"].items() if u in members}
            self._taken_out(cid, [n for n in gone if n not in (chat.get("gegangen") or [])])
            self._still_leaving(cid)
            news = []
            for name in gone:
                line = self._system(chat, f"{self.display(received['sender'])} hat {self.display(name)} aus dem Gespräch entfernt.")
                news.append({"chat": cid, "system": line["text"]})
            news += self._say_swapped(cid, received["wer"])
            news += self._said_about_roles(cid, received)
            self._note_device_out(cid, received)
            self._note_strangers(cid, received["vorher"], received["sender"], bytes(received["key"]))
            return news
        sender = received["sender"]
        if "key" in received and self._is_stranger(cid, sender, bytes(received["key"])):
            return []            # under somebody's name, but not from a device of theirs
        try:
            data = cleaned(json.loads(bytes(received["payload"])))
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return [{"chat": cid, "problem": f"unlesbare Nachricht von {sender}"}]
        data = self._inward(cid, data, sender)
        if chat.get("intern") or data.get("intern"):
            # My devices' own group: only I may write in it (MLS says who sent it).
            if sender != self.username:
                return [{"chat": cid, "problem": "fremde Nachricht in der Gerätegruppe – verworfen"}]
            key = bytes(received.get("key") or b"")
            self._meet(key)                                      # A is recognised from its word (and any packet), then counts
            if not self._said_by_mine(cid, key):
                # while linking, a packet from another of my devices whose key does not count yet is not
                # thrown away (MLS reads once) but kept, and read after the word is adopted. roster/geraetewort are done with.
                # The same while nobody has said yet which devices are mine (rueckkehr_offen).
                if self._own_held() and data.get("t") not in ("roster", "geraetewort") \
                        and {u for u, _ in self.device.identities(bytes.fromhex(cid))} <= {self.username}:
                    self._set_aside(cid, key, received["payload"])
                return []
            chat["intern"] = True
            if data.get("t") == "roster":
                chat["roster"] = {self.username: list((data.get("devices") or {}).get(self.username, []))}
                return []
            if data.get("t") == "geraetewort":
                # A's word about which devices are mine. Believed only from the key the checkvalue matched (meet), and
                # only the first while the word is still open. The list is checked against it later (adopt).
                g = self.profiles.get("gegenstueck")
                if g and g.get("a") == b64(bytes(received.get("key") or b"")) and "wort" not in g:
                    number = data.get("nummer")
                    g["wort"] = {"nummer": number if isinstance(number, int) else -1, "letzter": str(data.get("letzter") or ""),
                                 "geraete": sorted({d for d in (data.get("geraete") or []) if isinstance(d, str)})}
                return []
            if data.get("t") == "adressen":
                self._heard_address(sender, bytes(received.get("key") or b""), data)
                return []
            if data.get("t") == "zustellung":
                self._heard_key(sender, data)
                return []
            if data.get("t") == "gruppenlink":
                self._heard_link(data)
                return []
            if data.get("t") == "anfrageschluessel":
                self._heard_request_key(data)
                return []
            if data.get("t") == "stand":
                listed = data["devices"].get(self.username) if isinstance(data.get("devices"), dict) else None
                if not chat["roster"].get(self.username) and isinstance(listed, list) and all(isinstance(d, str) for d in listed) \
                        and len(set(listed)) == len(self.device.device_keys(bytes.fromhex(cid), self.username)):
                    chat["roster"] = {self.username: listed}          # the packet with it was lost
                return self._heard_own_state(data)
            if data.get("t") == "verlauf":
                if data.get("fuer") != self.device_id:
                    return []
                self.profiles["verlauf_offen"] = {k: str(data.get(k, "")) for k in ("id", "schluessel", "sha256")}
                return []            # fetch loads it before it goes on
            if data.get("t") == "einstellungen":
                if "lesebestaetigungen" in data:
                    self._read_unsaid()
                for key in self.OWN_SETTINGS:
                    if key in data:
                        self.profiles[key] = bool(data[key])
                if data.get("status_an") is False:
                    self.profiles.pop("status_fremde", None)
                return [{"chat": None, "settings": True}]
            if data.get("t") in STATUS_OWN:
                return self._own_status(data)
            if data.get("t") in FEDI_OWN:
                return self._own_fedi(data)
            if data.get("t") == "gespraech" and data.get("chat") in self.chats and data.get("key") in self.SYNCED_CHAT_KEYS:
                if data["key"] == "gelesen_mid" and self._older_marker(self.chats[data["chat"]], data.get("value")):
                    return []
                if data["key"] == "lesebestaetigungen":
                    self._read_unsaid(data["chat"])
                if data.get("value") is None:
                    self.chats[data["chat"]].pop(data["key"], None)
                else:
                    self.chats[data["chat"]][data["key"]] = data["value"]
                if data["key"] == "gelesen_mid":
                    self.chats[data["chat"]].pop("gelesen_hier", None)     # 84732f1b: anchored anew where it is now
                    self._told_so_far(self.chats[data["chat"]])              # whether to say so was up to the device it was read on (80fabe7c)
                    um = data.get("um")          # when it was read there: their time runs from then here too (f145)
                    self._vanish_begin(self.chats[data["chat"]], min(um, time.time()) if type(um) is int and um > 0 else time.time())
                return [{"chat": None, "settings": True}]
            if data.get("t") == "kontaktbild" and isinstance(data.get("name"), str):
                pictures = self.profiles.setdefault("kontaktbilder", {})
                picture = {"vorschau": data.get("bild")}
                tidy_attachment(picture)
                if picture.get("vorschau") and len(picture["vorschau"]) <= PICTURE_MAX * 2:
                    pictures[data["name"]] = data["bild"]
                else:
                    pictures.pop(data["name"], None)
                return [{"chat": None, "settings": True}]
            if data.get("t") == "blockiert" and isinstance(data.get("name"), str):
                if data.get("an"):
                    self.blocked[data["name"]] = int(time.time())
                    self.not_checked(data["name"])
                    self._status_block(data["name"])
                else:
                    self.blocked.pop(data["name"], None)
                return [{"chat": None, "settings": True}]
            if data.get("t") == "stumm" and data.get("chat") in self.chats:
                self.chats[data["chat"]]["stumm"] = bool(data.get("an"))
                return [{"chat": None, "settings": True}]
            if data.get("t") == "name":
                self.profiles["name"] = {"vorname": str(data.get("vorname") or "")[:40], "nachname": str(data.get("nachname") or "")[:40]}
                self.profiles.setdefault("names", {})[sender] = self.profiles["name"]
                return [{"chat": None, "settings": True}]
            if data.get("t") == "profile":
                self.profiles["me"] = data.get("bild") or None
                return [{"chat": None, "settings": True}]
            if data.get("t") in NOTE_KINDS:
                return self._heard_note(data)
            return []
        if sender in self.blocked and data.get("t") in ("text", "anhang", "reaktion", "tippt", "kopplung", "anruf", "bearbeiten", "zurueckrufen", "profile", "name", "nochmal"):
            return []          # blocked (1f800b4f): nothing from them, no receipt, no notification
        if data.get("t") == "nochmal":
            self._asked_again(cid, sender, received.get("key") or b"", data)
            return []
        if data.get("t") in STATUS_SHARED:
            return self._heard_status(cid, sender, data)
        if data.get("t") in ("text", "anhang") and isinstance(data.get("mid"), str):
            there = self.find_message(cid, data["mid"])
            if there is not None and there.get("from") == sender:
                # Sent again because only the server's answer got lost (dff8b7a0): it is here – say „zugestellt“ once more.
                if sender != self.username:
                    self._owe_delivered.setdefault(cid, []).append(data["mid"])
                return []
        if chat.get("geloescht") and data.get("t") in ("text", "anhang"):
            self._come_back(chat)
        if data.get("t") == "roster":
            devices = data.get("devices") or {}
            if not isinstance(devices, dict):
                devices = {}
            # Only names that really are in the MLS group may get packets (a member cannot add a stranger's device).
            if not all(isinstance(v, list) and all(isinstance(d, str) for d in v) for v in devices.values()):
                return [{"chat": cid, "problem": f"Teilnehmerliste von {sender} passt nicht zur Gruppe – nicht übernommen"}]
            members = set(self.members(cid)) - set(chat.get("gegangen") or [])
            if epoch is not None and epoch < self.device.turn(bytes.fromhex(cid))[1] or self._is_far(cid) and set(devices) < members:
                # Another change came after it (5f2fec5e), or the sender does not know everybody's devices yet (another server):
                # what still fits counts, the rest stays as it is here.
                devices = {**{n: d for n, d in chat["roster"].items() if n in members}, **{
                    n: d for n, d in devices.items() if n in members and len(set(d)) == len(self.device.device_keys(bytes.fromhex(cid), n))}}
                self._owe_roster.add(cid)
            elif set(devices) - set(chat.get("gegangen") or []) != members:
                return [{"chat": cid, "problem": f"Teilnehmerliste von {sender} passt nicht zur Gruppe – nicht übernommen"}]
            # Per device too (card da5cbfcb): as many devices per person as the MLS group has leaves for them – the server
            # cannot slip in a device that is not in the group.
            for name, listed in devices.items():
                if len(set(listed)) != len(self.device.device_keys(bytes.fromhex(cid), name)):
                    return [{"chat": cid, "problem": f"Geräteliste von {name} passt nicht zur Gruppe – nicht übernommen"}]
            wrong = self._check_numbers(cid, devices)
            known = set(chat["roster"])
            news = self._take_order(cid, sender, bytes(received.get("key") or b""), data.get("ordnung"))
            for name in wrong:
                line = self._system(chat, WRONG_NUMBERS.format(name=self.display(name)))
                news.append({"chat": cid, "system": line["text"]})
            if known:    # not the first roster after joining: say who came in, like Messages
                for name in sorted(set(devices) - known):
                    line = self._system(chat, f"{self.display(sender)} hat {self.display(name)} hinzugefügt." if name != self.username else f"{self.display(sender)} hat dich hinzugefügt.")
                    news.append({"chat": cid, "system": line["text"]})
                for name in sorted(set(devices) & known):
                    # Another device of someone I write with – worth knowing, like a changed safety code.
                    if name != self.username and len(devices[name]) > len(chat["roster"].get(name, [])) and not self._strange_under(cid, name):
                        line = self._system(chat, f"{self.display(name)} benutzt jetzt ein weiteres Gerät.")
                        news.append({"chat": cid, "system": line["text"]})
            elif self.profiles.get("gekoppelt") and len(devices.get(self.username, [])) > 1 and not chat["messages"]:
                # This device came later: what was written before stays on my other devices (MLS – no copies).
                self._system(chat, "Ältere Nachrichten gibt es nur auf deinen anderen Geräten.")
            self._who_is_in(chat, devices)
            chat["roster"] = devices
            if not known or self.may(cid, "benennen", sender):
                title = str(data.get("title") or chat["title"])
                if waiting := self._addenda(cid, kind="titel"):          # nobody named it with this: my new name still goes out
                    waiting[0]["vorher"] = title
                else:
                    chat["title"] = title
            if (self.profiles["me"] or self.profiles.get("name")) and sender != self.username:
                self._owe_mine(cid)
            return news
        if data.get("t") in ("titel", "gruppenbild") and not self.may(cid, "benennen", sender) \
                and not (data["t"] == "gruppenbild" and data.get("bisher") is True and not chat.get("bild")):       # what whoever takes somebody in brings along
            return []
        if data.get("t") == "titel":
            title = str(data.get("titel") or "")[:80]
            if self._mine_stays(cid, "titel", title) or (chat.get("title") or "") == title:          # the same once more: its answer was lost
                return []
            chat["title"] = title
            line = self._system(chat, f"{self.display(sender)} hat die Gruppe „{title}“ genannt." if title else f"{self.display(sender)} hat den Gruppennamen entfernt.")
            return [{"chat": cid, "system": line["text"]}]
        if data.get("t") == "gruppenbild":
            picture = str(data.get("bild") or "")
            try:
                raw = unb64(picture) if picture else b""
            except ValueError:
                raw = b"?"
            if raw and (len(raw) > PICTURE_MAX or not raw.startswith(b"\xff\xd8\xff")):
                return [{"chat": cid, "problem": f"Gruppenbild von {sender} nicht übernommen"}]
            if data.get("bisher") is not True and self._mine_stays(cid, "gruppenbild", picture or None):
                return []
            same, chat["bild"] = (chat.get("bild") or "") == picture, picture or None
            if same or data.get("bisher") is True:
                return []
            line = self._system(chat, f"{self.display(sender)} hat das Gruppenbild geändert." if picture else f"{self.display(sender)} hat das Gruppenbild entfernt.")
            return [{"chat": cid, "system": line["text"]}]
        if data.get("t") == "verlassen" and sender == self.username:
            # On another device of mine: the commit of whoever takes me out only confirms it (ccc6a90d).
            line = self._system(chat, self.out_of(self.username))
            chat["removed"] = self.username
            return [{"chat": cid, "system": line["text"]}]
        if data.get("t") == "verlassen":
            # No more packets for the one who left; the first remaining member takes the device out of the group (_owed_removals).
            self._remember_all(chat)
            self._who_is_in(chat, set(chat["roster"]) - {sender})
            chat["roster"].pop(sender, None)
            self._unsay_office(cid, sender)
            line = self._system(chat, f"{self.display(sender)} hat das Gespräch verlassen.")
            if sender in self._inside(cid):
                chat["gegangen"] = sorted({*(chat.get("gegangen") or []), sender})
                self._heard_farewell(cid, sender, data.get("abschied"))
            return [{"chat": cid, "system": line["text"]}]
        if data.get("t") == "adressen":
            self._heard_address(sender, bytes(received.get("key") or b""), data)
            return []
        if data.get("t") == "zustellung":
            self._heard_key(sender, data)
            return []
        if data.get("t") == "schluessel":
            return []                                  # _inward has them
        if data.get("t") == "geraete":
            self._heard_list(cid, sender, bytes(received.get("key") or b""), data)
            return []
        if data.get("t") == "name":
            first, last = str(data.get("vorname") or "").strip()[:40], str(data.get("nachname") or "").strip()[:40]
            names = self.profiles.setdefault("names", {})
            if first or last:
                names[sender] = {"vorname": first, "nachname": last}
            else:
                names.pop(sender, None)
            return [{"chat": cid, "picture": sender}]     # like a new picture: shown, nothing to answer
        if data.get("t") == "profile":
            picture = data.get("bild") or ""
            try:
                raw = unb64(picture) if picture else b""
            except ValueError:
                raw = b"?"
            if raw and (len(raw) > PICTURE_MAX or not raw.startswith(b"\xff\xd8\xff")):
                return [{"chat": cid, "problem": f"Profilbild von {sender} nicht übernommen"}]
            if raw:
                self.profiles["people"][sender] = picture
            else:
                self.profiles["people"].pop(sender, None)
            return [{"chat": cid, "picture": sender}]
        if data.get("t") == "einmal_geoeffnet":
            target = next((m for m in chat["messages"] if m.get("mid") == data.get("mid") and (m.get("anhang") or {}).get("einmal")), None)
            if target is None:
                return self._before_it(cid, received, str(data.get("mid", ""))) if self.find_message(cid, data.get("mid")) is None else []
            if sender == self.username:          # opened on another of my devices: gone here too
                target["geoeffnet"] = int(time.time())
                forget_words(target)
                self._forget_sealed(target["anhang"]["id"])
            elif target.get("from") == self.username:
                target.setdefault("geoeffnet_von", {})[sender] = int(time.time())
            return [{"chat": cid, "opened": target.get("mid")}]
        if data.get("t") == "bildschirmfoto" and isinstance(data.get("mid"), str):
            who = "Du hast" if sender == self.username else f"{self.display(sender)} hat"
            line = self._system(chat, f"{who} ein Bildschirmfoto von einem Foto gemacht, das man nur einmal ansehen kann.")
            return [{"chat": cid, "system": line["text"]}]
        if data.get("t") == "verschwinden":
            return self._vanish_set(cid, sender, received.get("key"), data)
        if data.get("t") == "verschwinden_kann":
            self._vanish_knows(chat, received.get("key"))
            return [{"chat": None, "settings": True}]
        if data.get("t") == "anheften":
            # f046: one message pinned at the top of the chat, for everyone; "" takes it off
            mid = str(data.get("mid") or "")
            self._early_pin_over(chat)
            if mid and not any(m.get("mid") == mid for m in chat["messages"]):
                return self._before_it(cid, received, mid)
            if self._mine_stays(cid, "anheften", mid or None) or (chat.get("nachricht_angeheftet") or "") == mid:
                return []
            chat["nachricht_angeheftet"] = mid or None
            who = "Du hast" if sender == self.username else f"{self.display(sender)} hat"
            line = self._system(chat, f"{who} eine Nachricht angeheftet." if mid else f"{who} die angeheftete Nachricht gelöst.")
            return [{"chat": cid, "system": line["text"]}]
        if data.get("t") == "reaktion":
            mid, emoji = str(data.get("mid", "")), str(data.get("emoji") or "").strip()
            target = next((m for m in chat["messages"] if m.get("mid") == mid and not m.get("anruf")), None)
            if target is None and self.find_message(cid, mid) is None:
                return self._before_it(cid, received, mid)
            if target is None or (emoji and not single_emoji(emoji)):
                return []           # no text dressed up as a reaction („Gelesen“, „OK“)
            reactions = target.setdefault("reaktionen", {})
            before = reactions.get(sender, "")
            if emoji:
                reactions[sender] = emoji
            else:
                reactions.pop(sender, None)
            return [{"chat": cid, "reaction": emoji, "before": before, "from": sender,
                     "target": (self.describe(target) or target.get("text", ""))[:60]}]
        if data.get("t") in ("stimme", "umfrage_ende"):
            target = self.find_message(cid, str(data.get("mid", "")))
            if target is None:
                if re.fullmatch(r"[0-9a-f]{16}", str(data.get("mid", ""))):
                    chat["umfrage_frueh"] = [*(chat.get("umfrage_frueh") or []), [sender, data]][-200:]
                return []
            take = umfrage.take_vote if data["t"] == "stimme" else umfrage.take_end
            return [{"chat": cid, "poll": target["mid"], "from": sender}] if take(target, sender, data) and sender not in self.blocked else []
        if data.get("t") in ("bearbeiten", "zurueckrufen"):
            # Only the one who wrote it, only within the windows – measured on the sender's own clock (message „at“
            # against the edit's „at“), so a phone that was offline for a day still takes a correction made in time.
            mid = str(data.get("mid", ""))
            target = next((m for m in chat["messages"] if m.get("mid") == mid and not m.get("anruf")), None)
            at = self._when(data)
            if target is None and self.find_message(cid, mid) is None:
                return self._before_it(cid, received, mid)
            if target is None or target.get("from") != sender or target.get("zurueckgerufen"):
                return []
            if data["t"] == "bearbeiten":
                text = str(data.get("text") or "").strip()
                if (not text or at - target.get("at", 0) > EDIT_WINDOW + LATE or len(target.get("bearbeitet", [])) >= EDIT_MAX
                        or not target.get("text") or target.get("umfrage") or text == target["text"]):          # the same: sent twice, or it left with the new words
                    return []
                self._apply_edit(target, text, at)
                return [{"chat": cid, "edited": mid, "from": sender}]
            if at - target.get("at", 0) > UNSEND_WINDOW + LATE:
                return []
            self._apply_unsend(chat, target)
            return [{"chat": cid, "unsent": mid, "from": sender}]
        if data.get("t") == "tippt":
            # Late ones (fetched after a while offline) mean nothing any more.
            if sender == self.username or not self.typing_indicator or abs(time.time() - int(data.get("at") or 0)) > TYPING_LATE:
                return []
            self._typing.setdefault(cid, {})[sender] = time.time()
            return [{"chat": cid, "typing": sender}]
        if data.get("t") == "kopplung":
            return self._heard_hint(cid, sender, data, self.status_now() - self._arrived if self._arrived else 0)
        if data.get("t") == "anruf":
            return self._heard_phone(cid, sender, data, self.status_now() - self._arrived if self._arrived else 0)
        if data.get("t") == "quittung":
            kind = data.get("art")
            mids = {str(m) for m in (data.get("mids") or []) if isinstance(m, str)}
            told = kind
            if kind == "gelesen" and not self.receipts_for(cid):
                kind = "zugestellt"          # mutual: with mine off nothing is kept of who has read, only that it got there – else all of it would show once they are on
            if kind in ("zugestellt", "gelesen") and sender != self.username:
                at = self._when(data)
                for m in chat["messages"]:
                    if m.get("from") == self.username and m.get("mid") in mids:
                        there = m.setdefault(kind, {})
                        if kind == told or sender not in there:
                            there[sender] = at
            return [{"chat": cid, "receipt": kind}]
        once = sprache.once(data.get("einmal_ton")) if data.get("t") == "text" else None
        if once:            # to be heard once: from here on an attachment like the one-time picture
            data = {**{k: v for k, v in data.items() if k not in ("text", "einmal_ton", "album")}, **once, "t": "anhang"}
        if data.get("t") == "anhang":
            info = {k: data.get(k) for k in ("id", "schluessel", "sha256", "name", "mime", "groesse", "art", "dauer", "vorschau", "beschreibung") if data.get(k) is not None}
            if info.get("art") == "sprache" and sprache.wave(data.get("welle")):
                info["welle"] = data["welle"]           # a voice message's real wave (1a682a79)
            if sprache.is_round(data):
                info["rund"] = True
            tidy_attachment(info)
            for flag in ("einmal", "geheim"):
                if data.get(flag) is True and info.get("art") == "bild":
                    info[flag] = True
            if once:
                info["einmal"] = True
            if info.get("einmal"):
                info.pop("vorschau", None)
            if info.get("art") == "sticker" and data.get("effekt"):
                from .sticker import EFFECTS as STICKER_EFFECTS
                if data.get("effekt") in STICKER_EFFECTS:
                    info["effekt"] = data["effekt"]           # an unknown one is simply not shown
            pack = data.get("paket")
            if info.get("art") == "sticker" and isinstance(pack, dict):
                # 32c97057: which pack a sticker is from – a Signal pack only with a well-formed id and key
                clean_pack = {"id": str(pack.get("id", ""))[:64], "name": str(pack.get("name", ""))[:80]}
                signal = pack.get("signal")
                if isinstance(signal, dict) and re.fullmatch(r"[0-9a-f]{32}", str(signal.get("id"))) \
                        and re.fullmatch(r"[0-9a-f]{64}", str(signal.get("key"))):
                    clean_pack["signal"] = {"id": signal["id"], "key": signal["key"]}
                info["paket"] = clean_pack
            try:
                good = (re.fullmatch(r"[0-9a-f]{32}", str(info.get("id"))) and len(unb64(info.get("schluessel", ""))) == 32
                        and re.fullmatch(r"[0-9a-f]{64}", str(info.get("sha256"))) and info.get("art") in KINDS
                        and len(info.get("vorschau", "")) <= 64 * 1024)
            except (ValueError, TypeError):
                good = False
            if not good:
                return [{"chat": cid, "problem": f"Anhang von {sender} unvollständig – nicht übernommen"}]
            info["name"] = str(info.get("name", "Datei"))[:200].replace("/", "_")
            if far(sender):
                info["ort"] = sender.partition("@")[2]         # never what the message says: only their own server
            message = {"from": sender, "text": str(data.get("text") or ""), "at": self._when(data), "anhang": info}
            message.update({flag: True for flag in FLAGS if data.get(flag) is True})
            if frist := vanish_limit(data.get("frist")):
                message["frist"] = frist
                self._vanish_knows(chat, received.get("key"))
            if answer := self._quote_kept(cid, self.answered(data.get("antwort"))):
                message["antwort"] = answer
            album = data.get("album")
            if isinstance(album, dict) and re.fullmatch(r"[0-9a-f]{16}", str(album.get("id", ""))) and not info.get("einmal") \
                    and not info.get("geheim") and isinstance(album.get("anzahl"), int) and isinstance(album.get("nr"), int) \
                    and 2 <= album["anzahl"] <= ALBUM_MAX and 1 <= album["nr"] <= album["anzahl"]:
                message["album"] = {"id": album["id"], "nr": album["nr"], "anzahl": album["anzahl"]}
            self._typing.get(cid, {}).pop(sender, None)
            self._remember_mid(cid, message, data)
            chat["messages"].append(message)
            return [{"chat": cid, "from": sender, "text": self.describe(message), "at": message["at"], "anhang": info}]
        if data.get("t") == "text":
            message = {"from": sender, "text": str(data.get("text", "")), "at": self._when(data)}
            if answer := self._quote_kept(cid, self.answered(data.get("antwort"))):
                message["antwort"] = answer
            message.update({flag: True for flag in FLAGS if data.get(flag) is True})
            if frist := vanish_limit(data.get("frist")):
                message["frist"] = frist
                self._vanish_knows(chat, received.get("key"))
            poll = umfrage.received(data.get("umfrage"), message["text"])
            if poll:
                message["umfrage"] = poll
            elif data.get("effekt") != "tinte" and (preview := vorschau.received(data.get("vorschau"), message["text"])):
                message["vorschau"] = preview
            self._typing.get(cid, {}).pop(sender, None)
            self._remember_mid(cid, message, data)
            if poll:
                self._early_votes(chat, message)
            chat["messages"].append(message)
            if data.get("lautlos") is True:
                message["lautlos"] = True       # f021: no sound for this one
            if data.get("effekt") in EFFECTS:
                message["effekt"] = data["effekt"]
            news = {"chat": cid, **{k: v for k, v in message.items() if k != "mid"}}
            if message.get("effekt") == "tinte" or poll:
                news["text"] = self.describe(message)      # the notification keeps it covered
            if (len(chat.get("roster", {})) > 2 or chat.get("title")) and self.mentions_me(cid, message["text"]):
                news["mention"] = True      # „@ich“ or „@alle“: a notification even when the chat is muted (iOS)
            return [news]
        return []

    @staticmethod
    def _when(data):
        """The packet's time; one no calendar knows makes the packet invalid (it would break every list it stands in)."""
        at = int(data.get("at") or time.time())
        if not 0 <= at < 1 << 33:
            raise ValueError("Zeit außerhalb")
        return at

    UNREADABLE = "Eine Nachricht konnte nicht entschlüsselt werden."
    FROM_OUTSIDE = "Ein fremdes Gerät wollte ohne Einladung in dieses Gespräch. LiChat hat das nicht zugelassen."

    def _not_taken(self, cid, error, blob):
        """The core did not take over a change (lib.rs, Rejected): another name for the member it names, or "" from outside; or one the
        roles do not allow (rollen.rs, NotAllowed). One
        line; the device goes on without it, that member's cannot be read here any more."""
        self._know(blob)          # it comes by mail and from the server's list
        by, roles = str(error), isinstance(error, lichat_core.NotAllowed)
        chat, text = self.chats.setdefault(cid, {"title": "", "roster": {}, "messages": []}), self.FROM_OUTSIDE
        if by:
            wish = "etwas ändern, das hier nur die Verwalter dürfen" if roles else "hier einen anderen Namen annehmen"
            text = f"{self.display(by)} wollte {wish}. LiChat hat das nicht übernommen. Weitere Nachrichten von diesem Gerät sind hier nicht lesbar."
            chat["abgelehnt"] = {"von": by, "zeile": int(time.time())}
        return {"chat": cid, "system": self._system(chat, text)["text"]}

    def _again_text(self, cid, out):
        """Who took me in again. After a time outside ([out]) it may have other administrators: said, since nobody saw it happen here."""
        key = bytes(self.device.inviter())
        by = next((name for name, k in self.device.identities(bytes.fromhex(cid)) if bytes(k) == key), None)
        text = (f"{self.display(by)} {self.TAKEN_IN_AGAIN}" if by not in (None, self.username)
                else "Du bist wieder im Gespräch – neue Nachrichten sind ab hier lesbar.")
        roles = self.roles(cid) if out else None
        return text + (f" Verwalter: {', '.join('du' if n == self.username else self.display(n) for n in roles['verwalter'])}." if roles else "")

    def _unreadable(self, tag, body, error):
        if tag == WELCOME and isinstance(error, lichat_core.NotAllowed):
            kept = bytes(self.device.not_followed()).hex()
            if kept in self.chats:
                line = self._system(self.chats[kept], f"{self.display(str(error))} {self.NOT_FOLLOWED}")
                return {"chat": kept, "system": line["text"]}
        try:
            cid = bytes(lichat_core.Device.conversation_of(body)).hex() if tag == MLS else None
        except Exception:
            cid = None
        self._notes_unreadable(cid)
        if cid in self.chats:
            refused_one = self.chats[cid].get("abgelehnt")
            if refused_one and refused_one["von"] in self.members(cid):
                # _not_taken() has said why; every receipt of that device would be another line
                if time.time() - refused_one["zeile"] < 3600:
                    return None
                refused_one["zeile"] = int(time.time())
            line = self._system(self.chats[cid], self.UNREADABLE)
            self._note_unread(cid, body, line)
            return {"chat": cid, "system": line["text"]}
        return {"chat": None, "problem": f"Paket verworfen: {error}"}

    def _remember_mid(self, cid, message, data):
        mid = data.get("mid")
        if isinstance(mid, str) and re.fullmatch(r"[0-9a-f]{16}", mid) and self.find_message(cid, mid) is None:
            message["mid"] = mid
            if message.get("from") != self.username:      # my own, written on another of my devices: no receipt
                self._owe_delivered.setdefault(cid, []).append(mid)

    def title(self, cid):
        chat = self.chats[cid]
        if chat.get("title"):
            return chat["title"]
        if self.is_fedi(cid):
            return chat["adresse"]
        names = [u for u in chat["roster"] if u != self.username] or [u for u in self.members(cid) if u != self.username]
        return ", ".join(sorted(self.display(u) for u in names)) or "(leer)"
