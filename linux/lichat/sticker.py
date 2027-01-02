"""Stickers (card 32c97057, Olaf 10.10.): send them as they are, keep packs and your own, import from WhatsApp, Telegram
and Signal – the twin of Android's core/Sticker.kt, both checked against docs/sticker-faelle.json.

Formats: WebP (still or animated), PNG/APNG, TGS (Lottie, gzip JSON), WebM – unchanged except their metadata
(WebP: EXIF/XMP chunks, PNG: text/time chunks, TGS: the top-level "meta"). WebM goes as it is (no tags are read).

On the device only, sealed with the account key like the chats (AES-256-GCM): sticker/index.bin (LICHATS1) and one
file per sticker (LICHATS2). Three shelves:
    pakete   installed packs – stay until the sticker or the whole pack is removed
    meine    stickers taken over from a chat („Zu meinen Stickern“) – stay until removed
    verlauf  your own stickers from photos – go after „behalten“ without use (1 day, 1 week = default, 1 month, always),
             a pinned one (★) stays
Network only for a Signal pack, and only when asked: fetch_signal_pack() loads it once from cdn.signal.org."""

import gzip
import hashlib
import hmac
import io
import json
import os
import re
import time
import zipfile
import zlib

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

INDEX_MAGIC = b"LICHATS1"
FILE_MAGIC = b"LICHATS2"
STICKER_MAX = 1024 * 1024           # 1 MB – Telegram allows 256 KB for video stickers, WhatsApp 500 KB for animated ones
TGS_MAX = 2 * 1024 * 1024           # unpacked Lottie JSON
PACK_MAX = 200
KEEP = {"tag": 86400, "woche": 7 * 86400, "monat": 30 * 86400, "immer": None}
KEEP_DEFAULT = "woche"
RECENT_MAX = 30
SIGNAL_CDN = "https://cdn.signal.org/stickers"
# Effects (Olaf 10.10., version 2): only the NAME travels – the receiver's own sensors make it move (tilt, shake, light);
# no sensor value ever leaves the device. Like Apple: kontur, comic, aufgeblaeht, glaenzend; more: wackelpudding,
# glitzer, leuchten.
EFFECTS = ("kontur", "comic", "aufgeblaeht", "glaenzend", "wackelpudding", "glitzer", "leuchten")
EXTENSIONS = {"image/webp": "webp", "image/png": "png", "application/x-tgsticker": "tgs", "video/webm": "webm",
              "image/gif": "gif"}


class StickerError(Exception):
    pass


# ---------------------------------------------------------------------------------------------- formats

def sniff(data):
    """The sticker's type from its first bytes (never from a file name): mime or None."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:2] == b"\x1f\x8b":
        return "application/x-tgsticker"
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "video/webm"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return None


def animated(data):
    mime = sniff(data)
    if mime == "image/webp":
        return b"ANIM" in data[12:4096]
    if mime == "image/png":
        return b"acTL" in data[:4096]
    return mime in ("application/x-tgsticker", "video/webm", "image/gif")


# What a picture needs to be shown; all else goes, also what nobody knows yet.
WEBP_KEEP = (b"VP8X", b"VP8 ", b"VP8L", b"ALPH", b"ANIM", b"ANMF", b"ICCP")
PNG_KEEP = (b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"cICP", b"sBIT", b"bKGD", b"pHYs", b"acTL", b"fcTL", b"fdAT")


def _webp_pieces(data):
    pos = 0
    while pos + 8 <= len(data):
        size = int.from_bytes(data[pos + 4:pos + 8], "little")
        if pos + 8 + size > len(data):
            raise StickerError("WebP unvollständig")
        if data[pos:pos + 4] in (b"ALPH", b"VP8 ", b"VP8L"):
            yield data[pos:pos + 8 + size] + bytes(size & 1)
        pos += 8 + size + (size & 1)


def _webp_clean(data):
    out, pos = bytearray(), 12
    while pos + 8 <= len(data):
        tag, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        chunk = data[pos:pos + 8 + size + (size & 1)]
        if len(chunk) < 8 + size:
            raise StickerError("WebP unvollständig")
        if tag == b"VP8X":
            chunk = bytearray(chunk)
            chunk[8] &= ~(0x08 | 0x04) & 0xFF          # no EXIF, no XMP
            chunk = bytes(chunk)
        if tag == b"ANMF":                             # a frame: its place and time, then pieces like these
            if size < 16:
                raise StickerError("WebP unvollständig")
            inner = b"".join(_webp_pieces(chunk[24:8 + size]))
            chunk = b"ANMF" + (16 + len(inner)).to_bytes(4, "little") + chunk[8:24] + inner
        if tag in WEBP_KEEP:
            out += chunk
        pos += 8 + size + (size & 1)
    if bytes(out[:4]) not in (b"VP8 ", b"VP8L", b"VP8X"):
        raise StickerError("WebP ohne Bild")
    return b"RIFF" + (len(out) + 4).to_bytes(4, "little") + b"WEBP" + bytes(out)


def _png_clean(data):
    out, pos = bytearray(data[:8]), 8
    while pos + 12 <= len(data):
        size = int.from_bytes(data[pos:pos + 4], "big")
        tag = data[pos + 4:pos + 8]
        if pos + 12 + size > len(data):
            raise StickerError("PNG unvollständig")
        if tag in PNG_KEEP:
            out += data[pos:pos + 12 + size]
        pos += 12 + size
        if tag == b"IEND":
            break
    if out[12:16] != b"IHDR" or not out.endswith(b"IEND\xaeB`\x82"):
        raise StickerError("PNG unvollständig")
    return bytes(out)


# What a TGS needs to be drawn: these fields and no others, and words only where the drawing knows them. No names, marks, scripts, texts or pictures.
TGS_KEYS = frozenset(("a ao b bm c closed ct d ddd e eo fr g h hasMask hd i id ind inv ip ir is it k ks l layers lc lj m masksProperties ml ml2 mm "
                      "mode n o op or os p parent pt r refId rx ry rz s sa sc sh shapes sk so sr st sw sy t td tm to ti tp tr tt ty v w x y z").split())
# („n“ of a movement is the name of its curve, made of its numbers.)
TGS_WORDS = {"ty": re.compile(r"gr|sh|rc|el|sr|fl|st|gf|gs|tr|tm|rd|rp|mm|op|pb|zz|tw"), "mode": re.compile("[nasildf]"), "n": re.compile("[dgo]|[0-9p_]{1,48}"), 
             "sc": re.compile("#[0-9a-fA-F]{3,8}")}
TGS_DEEP = 100
TGS_PARTS, TGS_NODES = 10, 60_000        # how deep parts may stand in parts, and how much may be drawn at once, everything repeated counted each time
TGS_CHAIN = 60                           # how many layers may hang on one another
TGS_THINGS = 200_000                      # how many values and lists there may be in all, over all its movements
TGS_FAR = 100_000                         # no place, size or width is further out
TGS_STILL = {"o": {"a": 0, "k": 100}, "r": {"a": 0, "k": 0}, "p": {"a": 0, "k": [0, 0, 0]}, "a": {"a": 0, "k": [0, 0, 0]}, "s": {"a": 0, "k": [100, 100, 100]}}


def _tgs_dash(marks):
    """How long a dash and its gap are together, at their shortest."""
    total = 0
    for mark in marks if isinstance(marks, list) else ():
        if not isinstance(mark, dict) or mark.get("n") == "o":
            continue
        k = mark["v"].get("k") if isinstance(mark.get("v"), dict) else None
        values = [k] if not isinstance(k, list) else [n for x in k for n in (x.get("s") if isinstance(x, dict) and isinstance(x.get("s"), list) else [x])]
        values = [abs(n) for n in values if isinstance(n, (int, float)) and not isinstance(n, bool)]
        total += min(values, default=0)
    return total


def _tgs_weight(lottie):
    """Refuses what never ends or draws without measure: parts inside themselves, or repeated over and over."""
    parts, known = {a["id"]: a["layers"] for a in lottie["assets"]}, {}

    def number(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool)

    def most(value):
        k = value.get("k") if isinstance(value, dict) else None
        found = [k] if number(k) else [n for x in k if isinstance(x, (dict, int, float))
                                       for n in ([x] if number(x) else [*(x.get("s") or []), *(x.get("e") or [])] if isinstance(x, dict)
                                                 and all(isinstance(x.get(e) or [], list) for e in "se") else [])] if isinstance(k, list) else []
        return max([1, *(abs(n) for n in found if number(n))])

    def length(node):
        """Roughly how long the lines in it are, at most."""
        if isinstance(node, list):
            return sum(length(x) for x in node)
        if not isinstance(node, dict):
            return 0
        kind, inner = node.get("ty"), sum(length(x) for x in node.values())
        if kind in ("el", "rc"):
            return inner + 4 * most(node.get("s"))
        if kind == "sr":
            return inner + 2 * most(node.get("pt")) * (most(node.get("or")) + most(node.get("ir")))
        if isinstance(node.get("v"), list):                    # a path: its points and the handles beside them
            points = [[n if number(n) else 0 for n in p[:2]] for p in node["v"] if isinstance(p, list)]
            inner += sum(abs(a - b) for one, two in zip(points, points[-1:] + points) for a, b in zip(one, two))
            for side in (node.get("i"), node.get("o")):
                inner += sum(abs(n) for p in side if isinstance(p, list) for n in p[:2] if number(n)) if isinstance(side, list) else 0
        return inner

    def look(node):
        """How many things it draws. A repeater repeats what stands in the same list."""
        if isinstance(node, dict):
            return 1 + (most(node.get("pt")) if node.get("ty") == "sr" else 0) + sum(look(x) for x in node.values())
        if not isinstance(node, list):
            return 0
        things = sum(look(x) for x in node)
        for x in node:                                         # each stroke of a dashed line is drawn on its own
            if isinstance(x, dict) and x.get("ty") in ("st", "gs") and x.get("d"):
                things += length(node) / _tgs_dash(x["d"])
        for x in node:
            if isinstance(x, dict) and x.get("ty") == "rp":
                things = min(things * most(x.get("c")), 10 * TGS_NODES)
        return things

    def weigh(layers, deep):
        if deep > TGS_PARTS:
            raise StickerError("TGS kaputt")
        total = 0
        for layer in layers:
            total += look(layer)
            about = layer.get("refId")
            if about:
                if about not in known:
                    known[about] = weigh(parts[about], deep + 1)
                total += known[about]
            if total > TGS_NODES:
                raise StickerError("TGS zu aufwendig")
        return total
    weigh(lottie["layers"], 0)


def _tgs_chain(layers):
    """Refuses layers that hang on one another in a circle, or in a chain without measure: who draws follows it up to its end."""
    above, known = {}, {}                                      # number → the numbers its layers hang on (one may be there twice)

    def number(value):
        return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    for layer in layers:
        above.setdefault(number(layer.get("ind")), set()).add(number(layer.get("parent")))

    def height(which, deep):
        if which is None or which not in above:
            return 0
        if deep > TGS_CHAIN:
            raise StickerError("TGS kaputt")
        if which not in known:
            known[which] = 1 + max(height(up, deep + 1) for up in above[which])
        return known[which]
    if any(height(which, 1) > TGS_CHAIN for which in above):
        raise StickerError("TGS kaputt")


def _tgs_clean(data):
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as f:
            plain = f.read(TGS_MAX + 1)
        if len(plain) > TGS_MAX:
            raise StickerError("Sticker zu groß")
        deep, things, inside, escaped = 0, 0, False, False     # looked at first: what is nested without end, or too much, is never unpacked
        for c in plain:
            if inside:
                inside, escaped = escaped or c != 34, not escaped and c == 92
            elif c == 34:
                inside = True
            elif c in b"[{,":
                things += 1
                if things > TGS_THINGS:
                    raise StickerError("TGS zu aufwendig")
                deep += c != 44
                if deep > TGS_DEEP:
                    raise StickerError("TGS kaputt")
            elif c in b"]}":
                deep -= 1
        lottie = json.loads(plain)
    except (OSError, EOFError, zlib.error, ValueError, RecursionError) as error:
        raise StickerError("TGS kaputt") from error
    if not isinstance(lottie, dict) or not isinstance(lottie.get("layers"), list):
        raise StickerError("Kein Lottie-Sticker")
    assets = [a for a in lottie["assets"] if isinstance(a, dict)] if isinstance(lottie.get("assets"), list) else []
    parts = {a["id"]: f"c{n}" for n, a in enumerate(assets) if isinstance(a.get("id"), str) and isinstance(a.get("layers"), list)}

    def fits(key, value):
        return not isinstance(value, str) or key in TGS_WORDS and TGS_WORDS[key].fullmatch(value)

    def bare(node, key=""):
        if isinstance(node, list):
            return [bare(x) for x in node if fits(key, x)]
        if not isinstance(node, dict):
            if isinstance(node, (int, float)) and not abs(node) <= TGS_FAR:
                raise StickerError("TGS kaputt")
            return node
        kept = {k: bare(v, k) for k, v in node.items() if k in TGS_KEYS and fits(k, v)}
        if kept.get("ty") in ("st", "gs") and "d" in kept and _tgs_dash(kept["d"]) < 1:
            del kept["d"]                                      # too fine to be seen
        return kept

    def layers(all_):
        found = []
        for layer in all_:
            if not isinstance(layer, dict):
                continue
            kept, about = bare(layer), layer.get("refId")
            kept.pop("refId", None)
            if layer.get("ty") == 0 and isinstance(about, str) and about in parts:
                kept["refId"] = parts[about]
            elif layer.get("ty") not in (1, 3, 4):
                kept["ty"] = 3                                 # a text, a picture or nothing: it draws nothing, but others may move with it
            if not isinstance(kept.get("ks"), dict):
                kept["ks"] = TGS_STILL
            found.append(kept)
        _tgs_chain(found)
        return found

    def between(least, value, highest):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and least <= value <= highest
    if not (between(1, lottie.get("fr"), 240) and between(1, lottie.get("w"), 10000) and between(1, lottie.get("h"), 10000)
            and between(0, lottie.get("ip", 0), 36000) and between(lottie.get("ip", 0) + 1, lottie.get("op"), 36000)):
        raise StickerError("TGS kaputt")
    out = {k: lottie[k] for k in ("fr", "ip", "op", "w", "h", "ddd", "tgs") if isinstance(lottie.get(k), (int, float))}
    if isinstance(lottie.get("v"), str) and re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,3}){1,2}", lottie["v"]):
        out["v"] = lottie["v"]
    out["assets"] = [{"id": parts[a["id"]], "layers": layers(a["layers"])} for a in assets
                     if isinstance(a.get("id"), str) and a["id"] in parts and isinstance(a.get("layers"), list)]
    out["layers"] = layers(lottie["layers"])
    _tgs_weight(out)
    try:
        return gzip.compress(json.dumps(out, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    except ValueError as error:                                # a number without end
        raise StickerError("TGS kaputt") from error


# What a WebM needs to be shown, by the element it stands in: „>“ is looked into, „*“ may be long (everything else is a number of at most eight
# bytes), „_“ has to be there, but its text becomes blanks. All that is not named here goes: titles, tags, dates, fonts, unknown things, old gaps.
WEBM = {parent: {int(entry.rstrip(">*_"), 16): entry[-1] for entry in names.split()} for parent, names in {
    0: "1A45DFA3> 18538067>",
    0x1A45DFA3: "4286 42F7 42F2 42F3 4282 4287 4285",
    0x18538067: "114D9B74> 1549A966> 1654AE6B> 1F43B675> 1C53BB6B>",
    0x114D9B74: "4DBB>", 0x4DBB: "53AB 53AC",
    0x1549A966: "2AD7B1 4489 4D80_ 5741_",
    0x1654AE6B: "AE>", 0xAE: "D7 73C5 83 B9 88 55AA 9C 6DE7 6DF8 23E383 234E7A 55EE 86 63A2* 56AA 56BB E0> 6D80> 41E4>",
    0xE0: "9A 53B8 53C0 B0 BA 54AA 54BB 54CC 54DD 54B0 54BA 54B2 54B3 55B0>",
    0x55B0: "55B1 55B2 55B3 55B4 55B5 55B6 55B7 55B8 55B9 55BA 55BB 55BC 55BD 55D0>",
    0x55D0: "55D1 55D2 55D3 55D4 55D5 55D6 55D7 55D8 55D9 55DA",
    0x41E4: "41F0 41E7", 0x6D80: "6240>", 0x6240: "5031 5032 5033 5034>", 0x5034: "4254 4255",
    0x1F43B675: "E7 A7 AB A3* A0>", 0xA0: "A1* 9B FA FB 75A2 75A1>", 0x75A1: "A6>", 0xA6: "EE A5*",
    0x1C53BB6B: "BB>", 0xBB: "B3 B7>", 0xB7: "F7 F1 F0 B2 5378 EA",
}.items()}
WEBM_SEGMENT, WEBM_CLUSTER, WEBM_TRACK, WEBM_GROUP = 0x18538067, 0x1F43B675, 0xAE, 0xA0


def _webm_clean(data):
    """A WebM of the same length: whatever is not needed becomes „Void“ full of zeros, so every place named in it stays right. Only the picture
    stays, a sticker makes no sound."""
    out = bytearray(data)
    pictures, now = set(), {}                                  # the numbers of the tracks that stay; codec and number of the one being read

    def number(at, end, whole):
        """→ (value, how many bytes): with its marker for an element's name, without for a length."""
        first = data[at] if at < end else 0
        length = 9 - first.bit_length()
        if first == 0 or at + length > end:
            raise StickerError("WebM kaputt")
        value = int.from_bytes(data[at:at + length], "big")
        return (value if whole else value & ((1 << 7 * length) - 1)), length

    def blank(start, end):
        whole = end - start
        head = b"\xec" + bytes([0x80 | whole - 2]) if whole < 129 else b"\xec\x01" + (whole - 9).to_bytes(7, "big")
        out[start:end] = head + bytes(whole - len(head))

    def walk(at, end, parent, open_end=False):
        """→ where it ended. Never deeper than the table, nothing in it stands in itself."""
        while at < end:
            start = at
            name, used = number(at, end, True)
            at += used
            size, used = number(at, end, False)
            at += used
            if open_end and parent == WEBM_CLUSTER and WEBM[WEBM_SEGMENT].get(name) == ">":
                return start                                   # a cluster of unknown length ends where the next part begins
            kind = WEBM[parent].get(name)
            if size == (1 << 7 * used) - 1:
                if kind != ">" or name not in (WEBM_SEGMENT, WEBM_CLUSTER):
                    raise StickerError("WebM kaputt")
                at = walk(at, end, name, True)
                continue
            stop = at + size
            if stop > end:
                raise StickerError("WebM unvollständig")
            if kind == ">":
                walk(at, stop, name)
                if name == WEBM_TRACK:
                    if now.pop("codec", b"") in (b"V_VP8", b"V_VP9", b"V_AV1"):
                        pictures.add(now.pop("track", 0))
                    else:
                        blank(start, stop)
                    now.clear()
                elif name == WEBM_GROUP and now.pop("block", None) not in pictures:
                    blank(start, stop)
            elif kind == "_":
                out[at:stop] = b" " * size
            elif kind is None or size > 8 and kind != "*":
                blank(start, stop)
            elif name == 0x86:
                now["codec"] = data[at:stop].rstrip(b"\0")
            elif name == 0xD7:
                now["track"] = int.from_bytes(data[at:stop], "big")
            elif name == 0xA1:
                now["block"] = number(at, stop, False)[0]
            elif name == 0xA3 and number(at, stop, False)[0] not in pictures:
                blank(start, stop)
            at = stop
        return at
    walk(0, len(data), 0)
    if not pictures:
        raise StickerError("WebM ohne Bild")
    return bytes(out)


def clean(data):
    """(bytes without metadata, mime) – or StickerError for anything that is no sticker."""
    if len(data) > STICKER_MAX:
        raise StickerError("Sticker zu groß (höchstens 1 MB)")
    mime = sniff(data)
    if mime == "image/webp":
        return _webp_clean(data), mime
    if mime == "image/png":
        return _png_clean(data), mime
    if mime == "application/x-tgsticker":
        return _tgs_clean(data), mime
    if mime == "video/webm":
        return _webm_clean(data), mime
    if mime == "image/gif":
        from .account import LiChatError, gif_without_metadata
        try:
            return gif_without_metadata(data), mime
        except (LiChatError, IndexError) as error:
            raise StickerError("GIF kaputt") from error
    raise StickerError("Kein Sticker (WebP, PNG, APNG, TGS oder WebM)")


def sticker_id(data):
    return hashlib.sha256(data).hexdigest()[:16]


# ---------------------------------------------------------------------------------------------- import

def _items(files):
    """[(name, bytes)] → [(bytes, mime, emoji)] – stickers cleaned, saved pictures (also JPEG) made 512 px WebP;
    the rest is skipped."""
    found = []
    for name, data in files:
        try:
            cleaned, mime = as_sticker_picture(data) if len(data) <= 20 * STICKER_MAX else clean(data)
        except StickerError:
            continue
        found.append((cleaned, mime, "", label_of(name)))
    return found


def label_of(file_name):
    """„pepe_happy-02.png“ → „pepe happy 02“ – a name screen readers can say (Michelle: only numbers before)."""
    stem = file_name.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return re.sub(r"[_\-.]+", " ", stem).strip()[:60]


# ---------------------------------------------------------------------------------------------- archives (Olaf 10.10.)
# Packs as ZIP, .wastickers, tar(.gz) – and on Ubuntu RAR4/RAR5/7z through the system's libarchive (BSD licence). Only
# read, never written to disk (no zip slip possible: names are only used to group), with limits against archive bombs;
# encrypted archives are refused with a note. Every folder inside becomes a pack of its own.
ARCHIVE_FILES = 600
ARCHIVE_TOTAL = 150 * 1024 * 1024
ARCHIVE_FILE = 25 * 1024 * 1024
ARCHIVE_RATIO = 200


class ArchiveError(StickerError):
    pass


def archive_kind(data):
    if data[:4] == b"PK\x03\x04" or data[:4] == b"PK\x05\x06":
        return "zip"
    if data[:7] == b"Rar!\x1a\x07\x00" or data[:8] == b"Rar!\x1a\x07\x01\x00":
        return "rar"
    if data[:6] == b"7z\xbc\xaf\x27\x1c":
        return "7z"
    if len(data) > 262 and data[257:262] == b"ustar":
        return "tar"
    if data[:2] == b"\x1f\x8b":
        try:
            head = gzip.GzipFile(fileobj=io.BytesIO(data)).read(512)
        except OSError:
            return None
        return "tar.gz" if len(head) > 262 and head[257:262] == b"ustar" else None     # else: a TGS sticker
    return None


def _check(entries, packed_size):
    total = sum(len(d) for _n, d in entries)
    if len(entries) > ARCHIVE_FILES or total > ARCHIVE_TOTAL:
        raise ArchiveError("Das Archiv ist zu groß für ein Sticker-Paket")
    if packed_size and total > ARCHIVE_RATIO * packed_size and total > 10 * 1024 * 1024:
        raise ArchiveError("Das Archiv wäre ausgepackt verdächtig groß. LiChat hat es nicht übernommen.")
    return entries


def _safe_name(name):
    """A path inside an archive as folder parts only – „..“, absolute and drive parts dropped."""
    parts = [p for p in re.split(r"[\\/]+", name) if p and p not in (".", "..") and not p.endswith(":")]
    return "/".join(parts)


def read_archive(data):
    """[(path inside, bytes)] of the files in an archive – or ArchiveError (unknown, encrypted, too big)."""
    kind = archive_kind(data)
    if kind == "zip":
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as error:
            raise ArchiveError("Das ZIP-Archiv ist beschädigt") from error
        infos = [i for i in archive.infolist() if not i.is_dir()]
        if any(i.flag_bits & 0x1 for i in infos):
            raise ArchiveError("Das Archiv ist verschlüsselt – bitte ohne Passwort packen")
        if len(infos) > ARCHIVE_FILES or sum(i.file_size for i in infos) > ARCHIVE_TOTAL or any(i.file_size > ARCHIVE_FILE for i in infos):
            raise ArchiveError("Das Archiv ist zu groß für ein Sticker-Paket")
        return _check([(_safe_name(i.filename), archive.read(i)) for i in infos], len(data))
    if kind in ("tar", "tar.gz"):
        import tarfile
        entries = []
        try:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as archive:
                for member in archive:
                    if not member.isfile():
                        continue                         # links, devices – never
                    if member.size > ARCHIVE_FILE or len(entries) >= ARCHIVE_FILES:
                        raise ArchiveError("Das Archiv ist zu groß für ein Sticker-Paket")
                    entries.append((_safe_name(member.name), archive.extractfile(member).read()))
        except tarfile.TarError as error:
            raise ArchiveError("Das Archiv ist beschädigt") from error
        return _check(entries, len(data))
    if kind in ("rar", "7z"):
        return _check(_libarchive(data), len(data))
    raise ArchiveError("Unbekanntes Archiv (ZIP, RAR, 7z oder tar.gz)")


def _libarchive(data):
    """RAR4/RAR5/7z read with the system's libarchive (ctypes, nothing to install on Ubuntu)."""
    import ctypes
    import ctypes.util
    path = ctypes.util.find_library("archive") or "libarchive.so.13"
    try:
        lib = ctypes.CDLL(path)
    except OSError as error:
        raise ArchiveError("RAR und 7z brauchen libarchive (Paket libarchive13)") from error
    lib.archive_read_new.restype = ctypes.c_void_p
    lib.archive_read_support_format_all.argtypes = [ctypes.c_void_p]
    lib.archive_read_support_filter_all.argtypes = [ctypes.c_void_p]
    lib.archive_read_open_memory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    lib.archive_read_next_header.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.archive_entry_pathname_utf8.argtypes = [ctypes.c_void_p]
    lib.archive_entry_pathname_utf8.restype = ctypes.c_char_p
    lib.archive_entry_pathname.argtypes = [ctypes.c_void_p]
    lib.archive_entry_pathname.restype = ctypes.c_char_p
    lib.archive_entry_size.argtypes = [ctypes.c_void_p]
    lib.archive_entry_size.restype = ctypes.c_int64
    lib.archive_entry_filetype.argtypes = [ctypes.c_void_p]
    lib.archive_entry_filetype.restype = ctypes.c_uint
    lib.archive_entry_is_encrypted.argtypes = [ctypes.c_void_p]
    lib.archive_read_has_encrypted_entries.argtypes = [ctypes.c_void_p]
    lib.archive_read_data.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    lib.archive_read_data.restype = ctypes.c_ssize_t
    lib.archive_read_free.argtypes = [ctypes.c_void_p]
    lib.archive_error_string.argtypes = [ctypes.c_void_p]
    lib.archive_error_string.restype = ctypes.c_char_p
    handle = lib.archive_read_new()
    buffer = ctypes.create_string_buffer(data, len(data))
    entries = []
    try:
        lib.archive_read_support_filter_all(handle)
        lib.archive_read_support_format_all(handle)
        if lib.archive_read_open_memory(handle, buffer, len(data)) != 0:
            raise ArchiveError("Das Archiv lässt sich nicht öffnen")
        entry = ctypes.c_void_p()
        chunk = ctypes.create_string_buffer(64 * 1024)
        while True:
            status = lib.archive_read_next_header(handle, ctypes.byref(entry))
            if status == 1:                              # ARCHIVE_EOF
                break
            if status < -20:                             # ARCHIVE_FAILED / FATAL
                raise ArchiveError("Das Archiv ist beschädigt")
            if lib.archive_entry_is_encrypted(entry):
                raise ArchiveError("Das Archiv ist verschlüsselt – bitte ohne Passwort packen")
            if lib.archive_entry_filetype(entry) != 0o100000:   # regular files only
                continue
            if lib.archive_entry_size(entry) > ARCHIVE_FILE or len(entries) >= ARCHIVE_FILES:
                raise ArchiveError("Das Archiv ist zu groß für ein Sticker-Paket")
            raw = lib.archive_entry_pathname_utf8(entry) or lib.archive_entry_pathname(entry) or b""
            name = raw.decode("utf-8", "replace")
            out = bytearray()
            while True:
                n = lib.archive_read_data(handle, chunk, len(chunk))
                if n < 0:
                    message = lib.archive_error_string(handle) or b""
                    if b"ncrypt" in message or b"assword" in message:
                        raise ArchiveError("Das Archiv ist verschlüsselt – bitte ohne Passwort packen")
                    raise ArchiveError("Das Archiv ist beschädigt")
                if n == 0:
                    break
                out += chunk.raw[:n]
                if len(out) > ARCHIVE_FILE:
                    raise ArchiveError("Das Archiv ist zu groß für ein Sticker-Paket")
            entries.append((_safe_name(name), bytes(out)))
    finally:
        lib.archive_read_free(handle)
    return entries


def parse_archive(data, name="Sticker"):
    """An archive → its packs: the files directly inside are one pack (named like the archive), every folder another
    one (named like the folder); a folder with title.txt/contents.json is read like a WhatsApp pack."""
    groups = {}
    for path, content in read_archive(data):
        base = path.rsplit("/", 1)[-1]
        if not base or base.startswith(".") or "__MACOSX" in path:
            continue
        folder = path.rsplit("/", 1)[0] if "/" in path else ""
        groups.setdefault(folder, []).append((base, content))
    if len(groups) == 1 and "" not in groups:            # one folder around everything: that is the pack
        groups = {"": next(iter(groups.values()))}
    packs = []
    for folder in sorted(groups):
        files = groups[folder]
        label = folder.rsplit("/", 1)[-1] if folder else name
        names = {n for n, _d in files}
        try:
            if "contents.json" in names or "title.txt" in names:
                out = io.BytesIO()
                with zipfile.ZipFile(out, "w") as again:
                    for n, d in files:
                        again.writestr(n, d)
                packs.append(parse_wastickers(out.getvalue(), label))
            else:
                packs.append(parse_files(files, label, "datei"))
        except StickerError:
            continue
    if not packs:
        raise StickerError("Im Archiv sind keine Bilder oder Sticker")
    return packs


def read_zip(data, limit=PACK_MAX):
    """[(name, bytes)] from a ZIP – sizes checked before unpacking (no zip bombs), folders flattened, hidden files out."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise StickerError("Kein Sticker-Paket (ZIP)") from error
    files = []
    for entry in archive.infolist():
        base = entry.filename.rsplit("/", 1)[-1]
        if entry.is_dir() or not base or base.startswith(".") or entry.file_size > max(STICKER_MAX, 256 * 1024):
            continue
        files.append((base, archive.read(entry)))
        if len(files) > limit + 10:
            break
    return files


def parse_wastickers(data, fallback="WhatsApp-Paket"):
    """A WhatsApp pack (.wastickers / ZIP): title.txt + author.txt + WebPs, or a contents.json like WhatsApp's sample
    app. → {"name", "autor", "quelle": "whatsapp", "sticker": [(bytes, mime, emoji)]}"""
    files = dict(read_zip(data))
    name, author, emojis = fallback, "", {}
    if "contents.json" in files:
        try:
            pack = json.loads(files["contents.json"])["sticker_packs"][0]
            name, author = pack.get("name") or name, pack.get("publisher") or ""
            emojis = {s.get("image_file"): "".join(s.get("emojis") or [])[:8] for s in pack.get("stickers", [])}
        except (ValueError, KeyError, IndexError, TypeError):
            pass
    if "title.txt" in files:
        name = files["title.txt"].decode("utf-8", "replace").strip() or name
    if "author.txt" in files:
        author = files["author.txt"].decode("utf-8", "replace").strip()
    tray = {"tray.png", "tray.webp"} | {n for n in files if n.startswith("tray")}
    stickers = []
    for file_name in sorted(files):
        if file_name in tray or file_name.endswith((".json", ".txt")):
            continue
        for cleaned, mime, _, label in _items([(file_name, files[file_name])]):
            stickers.append((cleaned, mime, emojis.get(file_name, ""), label))
    if not stickers:
        raise StickerError("Im Paket sind keine Sticker")
    return {"name": name[:80], "autor": author[:80], "quelle": "whatsapp", "sticker": stickers[:PACK_MAX]}


def parse_files(files, name="Sticker", source="datei"):
    """Single sticker files or ZIPs of them (Telegram exports .webp/.tgs/.webm) → like parse_wastickers."""
    flat = []
    for file_name, data in files:
        if archive_kind(data):
            flat += [(p.rsplit("/", 1)[-1], d) for p, d in read_archive(data)]
        else:
            flat.append((file_name, data))
    stickers = _items(flat)
    if not stickers:
        raise StickerError("Keine Sticker gefunden (WebP, PNG, APNG, TGS oder WebM)")
    return {"name": name[:80], "autor": "", "quelle": source, "sticker": stickers[:PACK_MAX]}


# Signal: https://signal.art/addstickers/#pack_id=<32 hex>&pack_key=<64 hex>
def signal_link(text):
    """(pack_id, pack_key) from a Signal sticker link – or None. Order of the two parts does not matter."""
    text = (text or "").strip()
    ids = re.search(r"pack_id=([0-9a-fA-F]{32})", text)
    keys = re.search(r"pack_key=([0-9a-fA-F]{64})", text)
    if ("signal.art/addstickers" in text or "sgnl://addstickers" in text) and ids and keys:
        return ids.group(1).lower(), keys.group(1).lower()
    return None


def _signal_keys(pack_key):
    derived = HKDF(algorithm=SHA256(), length=64, salt=b"\0" * 32, info=b"Sticker Pack").derive(bytes.fromhex(pack_key))
    return derived[:32], derived[32:]


def signal_decrypt(blob, pack_key):
    """IV(16) | AES-256-CBC | HMAC-SHA256(32) with keys from HKDF(pack_key, "Sticker Pack") – as Signal does it."""
    aes, mac = _signal_keys(pack_key)
    if len(blob) < 16 + 16 + 32:
        raise StickerError("Signal-Paket kaputt")
    body, tag = blob[:-32], blob[-32:]
    if not hmac.compare_digest(hmac.new(mac, body, hashlib.sha256).digest(), tag):
        raise StickerError("Signal-Paket: Schlüssel passt nicht")
    decryptor = Cipher(algorithms.AES(aes), modes.CBC(body[:16])).decryptor()
    padded = decryptor.update(body[16:]) + decryptor.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    return unpadder.update(padded) + unpadder.finalize()


def signal_encrypt(plain, pack_key, iv=None):
    """Only for tests and our own test packs."""
    aes, mac = _signal_keys(pack_key)
    iv = iv or os.urandom(16)
    padder = padding.PKCS7(128).padder()
    data = padder.update(plain) + padder.finalize()
    encryptor = Cipher(algorithms.AES(aes), modes.CBC(iv)).encryptor()
    body = iv + encryptor.update(data) + encryptor.finalize()
    return body + hmac.new(mac, body, hashlib.sha256).digest()


def _varint(data, pos):
    value, shift = 0, 0
    while True:
        if pos >= len(data):
            raise StickerError("Signal-Paket kaputt")
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7


def _fields(data):
    pos = 0
    while pos < len(data):
        key, pos = _varint(data, pos)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, pos = _varint(data, pos)
        elif wire == 2:
            length, pos = _varint(data, pos)
            value, pos = data[pos:pos + length], pos + length
        elif wire == 5:
            value, pos = data[pos:pos + 4], pos + 4
        elif wire == 1:
            value, pos = data[pos:pos + 8], pos + 8
        else:
            raise StickerError("Signal-Paket kaputt")
        yield number, value


def parse_signal_manifest(data):
    """Pack {title=1, author=2, cover=3, stickers=4 {id=1, emoji=2, contentType=3}} → {"name", "autor", "sticker": [(id, emoji)]}"""
    pack = {"name": "Signal-Paket", "autor": "", "sticker": []}
    for number, value in _fields(data):
        if number == 1:
            pack["name"] = value.decode("utf-8", "replace")[:80]
        elif number == 2:
            pack["autor"] = value.decode("utf-8", "replace")[:80]
        elif number == 4:
            sticker = {"id": 0, "emoji": ""}
            for inner, item in _fields(value):
                if inner == 1:
                    sticker["id"] = item
                elif inner == 2:
                    sticker["emoji"] = item.decode("utf-8", "replace")[:8]
            pack["sticker"].append((sticker["id"], sticker["emoji"]))
    return pack


def signal_manifest(title, author, stickers):
    """Only for tests: the manifest protobuf for [(id, emoji)]."""
    def field(number, payload):
        key = bytes([(number << 3) | 2])
        return key + _encode_varint(len(payload)) + payload
    out = field(1, title.encode()) + field(2, author.encode())
    for number, emoji in stickers:
        inner = bytes([0x08]) + _encode_varint(number) + field(2, emoji.encode())
        out += field(4, inner)
    return out


def _encode_varint(value):
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def fetch_signal_pack(pack_id, pack_key, get=None):
    """Load a Signal pack ONCE from Signal's CDN – call only after the person said yes (the question names the server).
    [get](url) → bytes may be swapped for tests. → like parse_wastickers, plus "signal": {"id", "key"}."""
    if get is None:
        import urllib.request

        def get(url):
            request = urllib.request.Request(url, headers={"User-Agent": "LiChat"})
            with urllib.request.urlopen(request, timeout=20) as answer:
                return answer.read(STICKER_MAX * 2)
    manifest = parse_signal_manifest(signal_decrypt(get(f"{SIGNAL_CDN}/{pack_id}/manifest.proto"), pack_key))
    stickers = []
    for number, emoji in manifest["sticker"][:PACK_MAX]:
        try:
            data, mime = clean(signal_decrypt(get(f"{SIGNAL_CDN}/{pack_id}/full/{number}"), pack_key))
        except StickerError:
            continue
        stickers.append((data, mime, emoji))
    if not stickers:
        raise StickerError("Im Signal-Paket sind keine Sticker")
    return {"name": manifest["name"], "autor": manifest["autor"], "quelle": "signal", "sticker": stickers,
            "signal": {"id": pack_id, "key": pack_key}}


# ---------------------------------------------------------------------------------------------- the store

class StickerStore:
    def __init__(self, folder, key, now=time.time):
        self.folder, self.key, self.now = folder, key, now
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._index = None

    # sealed files
    def _seal(self, magic, plain):
        nonce = os.urandom(12)
        return magic + nonce + AESGCM(self.key).encrypt(nonce, plain, magic)

    def _open(self, magic, sealed):
        if sealed[:len(magic)] != magic:
            raise StickerError("Sticker-Ablage kaputt")
        body = sealed[len(magic):]
        return AESGCM(self.key).decrypt(body[:12], body[12:], magic)

    def _write(self, name, data):
        from .account import write_private
        write_private(self.folder / name, data)

    def index(self):
        if self._index is None:
            path = self.folder / "index.bin"
            try:
                self._index = json.loads(self._open(INDEX_MAGIC, path.read_bytes())) if path.exists() else {}
            except Exception:
                self._index = {}
            for shelf in ("pakete", "meine", "verlauf", "benutzt"):
                self._index.setdefault(shelf, [])
            self._index.setdefault("behalten", KEEP_DEFAULT)
        return self._index

    def _save(self):
        self._write("index.bin", self._seal(INDEX_MAGIC, json.dumps(self.index(), ensure_ascii=False).encode()))

    def _store(self, data):
        sid = sticker_id(data)
        if not (self.folder / (sid + ".bin")).exists():
            self._write(sid + ".bin", self._seal(FILE_MAGIC, data))
        return sid

    def data(self, sid):
        return self._open(FILE_MAGIC, (self.folder / (sid + ".bin")).read_bytes())

    def _in_use(self, sid):
        index = self.index()
        return any(s["id"] == sid for p in index["pakete"] for s in p["sticker"]) or \
            any(s["id"] == sid for s in index["meine"] + index["verlauf"])

    def _drop_file(self, sid):
        if not self._in_use(sid):
            (self.folder / (sid + ".bin")).unlink(missing_ok=True)

    # packs
    def add_pack(self, pack):
        """pack from parse_wastickers / parse_files / fetch_signal_pack → its id. The same Signal pack again: replaced."""
        index = self.index()
        # the same files under another name stay a pack of their own (Michelle: the first one was pushed out)
        pid = (pack.get("signal") or {}).get("id") or hashlib.sha256(pack["name"].encode() + b"\0" + b"".join(
            sticker_id(item[0]).encode() for item in pack["sticker"])).hexdigest()[:16]
        old = [p for p in index["pakete"] if p["id"] == pid]
        entry = {"id": pid, "name": pack["name"], "autor": pack.get("autor", ""), "quelle": pack.get("quelle", "datei"),
                 "sticker": [dict({"id": self._store(item[0]), "mime": item[1], "emoji": item[2]},
                                  **({"name": item[3]} if len(item) > 3 and item[3] else {})) for item in pack["sticker"]]}
        if pack.get("signal"):
            entry["signal"] = dict(pack["signal"])
        index["pakete"] = [p for p in index["pakete"] if p["id"] != pid] + [entry]
        self._save()
        for p in old:
            for s in p["sticker"]:
                self._drop_file(s["id"])
        return pid

    def remove_pack(self, pid):
        index = self.index()
        gone = [p for p in index["pakete"] if p["id"] == pid]
        index["pakete"] = [p for p in index["pakete"] if p["id"] != pid]
        self._save()
        for p in gone:
            for s in p["sticker"]:
                self._drop_file(s["id"])

    def move_pack(self, pid, to):
        index = self.index()
        pack = next((p for p in index["pakete"] if p["id"] == pid), None)
        if pack:
            index["pakete"].remove(pack)
            index["pakete"].insert(max(0, min(to, len(index["pakete"]))), pack)
            self._save()

    # single stickers
    def keep(self, data, mime=None, emoji="", pack=None):
        """„Zu meinen Stickern“ – a received sticker, for good (until removed)."""
        data, mime = clean(data)
        sid = self._store(data)
        index = self.index()
        if not any(s["id"] == sid for s in index["meine"]):
            entry = {"id": sid, "mime": mime, "emoji": emoji}
            if pack:
                entry["paket"] = {k: pack[k] for k in ("id", "name") if k in pack}
            index["meine"].append(entry)
            self._save()
        return sid

    def add_own(self, data, effect=None):
        """A sticker made from a photo → the Verlauf (goes after „behalten“ without use), with its effect if any."""
        data, mime = clean(data)
        sid = self._store(data)
        index = self.index()
        entry = next((s for s in index["verlauf"] if s["id"] == sid), None)
        if entry is None:
            entry = {"id": sid, "mime": mime, "zuletzt": self.now(), "angeheftet": False}
            index["verlauf"].append(entry)
        else:
            entry["zuletzt"] = self.now()
        if effect in EFFECTS:
            entry["effekt"] = effect
        else:
            entry.pop("effekt", None)
        self._save()
        return sid

    def used(self, sid):
        """Sent: an own sticker counts as used again; every sticker goes to the front of „Zuletzt“ (like iOS)."""
        index = self.index()
        entry = next((s for s in index["verlauf"] if s["id"] == sid), None)
        if entry:
            entry["zuletzt"] = self.now()
        index["benutzt"] = ([sid] + [s for s in index["benutzt"] if s != sid])[:RECENT_MAX]
        self._save()

    def recent(self):
        """„Zuletzt“: what was sent lately (still there), then own stickers not yet sent – pinned ones first."""
        index = self.index()
        found = []
        for sid in index["benutzt"]:
            entry, _pack = self.find(sid)
            if entry is not None:
                found.append(entry)
        found += [s for s in index["verlauf"] if s["id"] not in index["benutzt"]]
        return sorted(found, key=lambda s: not s.get("angeheftet"))

    def pin(self, sid, on=True):
        entry = next((s for s in self.index()["verlauf"] if s["id"] == sid), None)
        if entry:
            entry["angeheftet"] = bool(on)
            self._save()

    def remove(self, sid):
        """One sticker – from the Verlauf, from „Meine“, or out of its pack."""
        index = self.index()
        index["verlauf"] = [s for s in index["verlauf"] if s["id"] != sid]
        index["meine"] = [s for s in index["meine"] if s["id"] != sid]
        index["benutzt"] = [s for s in index["benutzt"] if s != sid]
        for pack in index["pakete"]:
            pack["sticker"] = [s for s in pack["sticker"] if s["id"] != sid]
        index["pakete"] = [p for p in index["pakete"] if p["sticker"]]
        self._save()
        self._drop_file(sid)

    def find(self, sid):
        """(entry, pack or None)."""
        index = self.index()
        for pack in index["pakete"]:
            for s in pack["sticker"]:
                if s["id"] == sid:
                    return s, pack
        for s in index["meine"] + index["verlauf"]:
            if s["id"] == sid:
                return s, None
        return None, None

    # keeping time
    def set_keep(self, value):
        if value not in KEEP:
            raise StickerError("unbekannte Dauer")
        self.index()["behalten"] = value
        self._save()
        self.tidy()

    def tidy(self):
        """Own stickers unused longer than „behalten“ go (pinned ones stay). How many went."""
        index = self.index()
        limit = KEEP.get(index.get("behalten"), KEEP[KEEP_DEFAULT])
        if limit is None:
            return 0
        now = self.now()
        gone = [s for s in index["verlauf"] if not s.get("angeheftet") and now - s.get("zuletzt", 0) > limit]
        if gone:
            index["verlauf"] = [s for s in index["verlauf"] if s not in gone]
            self._save()
            for s in gone:
                self._drop_file(s["id"])
        return len(gone)


def from_photo(photo, shape="quadrat", box=None, tolerance=40):
    """Your own sticker from a photo (no AI): cut to a square or a circle, or „freistellen“ – the background that touches
    the edge and looks like the corners becomes transparent. [box] = (x0, y0, x1, y1) in the photo, else the middle
    square. → WebP 512×512 with transparency, without EXIF."""
    from PIL import Image, ImageDraw, ImageOps
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(photo))).convert("RGBA")
    if box is None:
        side = min(image.size)
        left, top = (image.width - side) // 2, (image.height - side) // 2
        box = (left, top, left + side, top + side)
    image = image.crop(tuple(int(v) for v in box))
    if shape == "karo":
        image = remove_checkerboard(image)
        bbox = image.getchannel("A").getbbox()
        if bbox:
            image = image.crop(bbox)
    if shape == "freistellen":
        image = remove_background(image, tolerance)
        bbox = image.getchannel("A").getbbox()
        if bbox:
            image = image.crop(bbox)
    image.thumbnail((512, 512))
    canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    canvas.paste(image, ((512 - image.width) // 2, (512 - image.height) // 2))
    if shape == "kreis":
        mask = Image.new("L", (512, 512), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, 511, 511), fill=255)
        alpha = canvas.getchannel("A")
        canvas.putalpha(Image.composite(alpha, mask, mask))
    out = io.BytesIO()
    canvas.save(out, "WEBP", lossless=True)
    return out.getvalue()


def remove_background(image, tolerance=40):
    """Edge-connected pixels close (per channel ≤ tolerance) to one of the four corner colours become transparent –
    the same rule as Android's StickerMaker.removeBackground."""
    from collections import deque
    width, height = image.size
    pixels = image.load()
    corners = {pixels[0, 0][:3], pixels[width - 1, 0][:3], pixels[0, height - 1][:3], pixels[width - 1, height - 1][:3]}

    def near(color):
        return any(all(abs(a - b) <= tolerance for a, b in zip(color[:3], c)) for c in corners)
    seen = bytearray(width * height)
    queue = deque()
    for x in range(width):
        queue.extend(((x, 0), (x, height - 1)))
    for y in range(height):
        queue.extend(((0, y), (width - 1, y)))
    while queue:
        x, y = queue.popleft()
        at = y * width + x
        if seen[at]:
            continue
        seen[at] = 1
        color = pixels[x, y]
        if not near(color):
            continue
        pixels[x, y] = (color[0], color[1], color[2], 0)
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < width and 0 <= ny < height and not seen[ny * width + nx]:
                queue.append((nx, ny))
    return image


# ---------------------------------------------------------------------------------------------- checkerboard (Olaf 10.10.)
# Pictures from an image search that claim to be transparent often have the grey-white checkerboard burnt in. Without AI:
# learn the pattern at the edge (cell size, offset, the two colours), flood from the edge only through pixels that have
# exactly the colour the checkerboard would have THERE, then close the bites with the cell size. White parts of the
# motif stay (a plain flood fill eats them). Twin: Android's Sticker.learnChecker / checkerMask.

def learn_checker(pixels, width, height):
    """{"zelle", "versatz", "hell", "dunkel", "erste_hell"} from row 1 (pixels: ARGB ints, row by row) – or None."""
    if width < 8 or height < 3:
        return None
    row = [pixels[width + x] for x in range(width)]
    light = [(((p >> 16) & 255) + ((p >> 8) & 255) + (p & 255)) / 3 for p in row]
    middle = (max(light) + min(light)) / 2
    bits = [v > middle for v in light]
    runs, n = [], 1
    for a, b in zip(bits, bits[1:]):
        if a == b:
            n += 1
        else:
            runs.append(n)
            n = 1
    runs.append(n)
    if len(runs) < 4:
        return None
    inner = runs[1:-1]
    cell = max(set(inner), key=lambda v: (inner.count(v), -v))
    offset = (cell - runs[0]) % cell

    def common(want):
        found = {}
        for x, bright in enumerate(bits):
            if bright == want:
                p = row[x]
                key = ((p >> 16) & 255) // 8 * 8, ((p >> 8) & 255) // 8 * 8, (p & 255) // 8 * 8
                found[key] = found.get(key, 0) + 1
        return max(found, key=lambda k: (found[k], k))
    return {"zelle": cell, "versatz": offset, "hell": common(True), "dunkel": common(False), "erste_hell": bits[0]}


def _expected(pattern, x, y):
    cell, offset = pattern["zelle"], pattern["versatz"]
    parity = ((x + offset) // cell + (y + offset) // cell) % 2
    return pattern["hell"] if (parity == 0) == pattern["erste_hell"] else pattern["dunkel"]


def _fits(pattern, pixel, x, y, tolerance):
    e = _expected(pattern, x, y)
    return abs(((pixel >> 16) & 255) - e[0]) + abs(((pixel >> 8) & 255) - e[1]) + abs((pixel & 255) - e[2]) <= tolerance


def has_checkerboard(pixels, width, height, tolerance=40):
    """Does the picture show a fake checkerboard at its edge (no real transparency, two light greys, a regular cell)?"""
    if any((p >> 24) & 255 < 250 for p in pixels[::97]):
        return False                                       # it is really transparent
    pattern = learn_checker(pixels, width, height)
    if not pattern or not 4 <= pattern["zelle"] <= 48:
        return False
    for colour in (pattern["hell"], pattern["dunkel"]):
        if min(colour) < 140 or max(colour) - min(colour) > 24:
            return False                                    # not grey/white
    if not 8 <= abs(sum(pattern["hell"]) - sum(pattern["dunkel"])) / 3 <= 100:
        return False
    edge = [(x, 0) for x in range(width)] + [(0, y) for y in range(height)]
    good = sum(_fits(pattern, pixels[y * width + x], x, y, tolerance) for x, y in edge)
    return good >= 0.8 * len(edge)


def checker_mask(pixels, width, height, pattern, tolerance=40):
    """bytearray: 1 = background (connected to the edge, has the checkerboard's colour at its place)."""
    from collections import deque
    gone = bytearray(width * height)
    seen = bytearray(width * height)
    queue = deque()
    for x in range(width):
        queue.extend((x, (height - 1) * width + x))
    for y in range(height):
        queue.extend((y * width, y * width + width - 1))
    while queue:
        at = queue.popleft()
        if seen[at]:
            continue
        seen[at] = 1
        x, y = at % width, at // width
        if not _fits(pattern, pixels[at], x, y, tolerance):
            continue
        gone[at] = 1
        if x + 1 < width:
            queue.append(at + 1)
        if x > 0:
            queue.append(at - 1)
        if y + 1 < height:
            queue.append(at + width)
        if y > 0:
            queue.append(at - width)
    return gone


def closing_size(cell):
    return cell + 1 if cell % 2 == 0 else cell + 2


def remove_checkerboard(image, tolerance=40, smooth=True):
    """RGBA image with the fake checkerboard made transparent (bites closed, edge slightly smoothed)."""
    from PIL import Image, ImageFilter
    image = image.convert("RGBA")
    width, height = image.size
    pixels = [(a << 24) | (r << 16) | (g << 8) | b for r, g, b, a in image.getdata()]
    pattern = learn_checker(pixels, width, height)
    if not pattern:
        return image
    gone = checker_mask(pixels, width, height, pattern, tolerance)
    kept = Image.frombytes("L", (width, height), bytes(0 if g else 255 for g in gone))
    k = closing_size(pattern["zelle"])
    kept = kept.filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.MinFilter(k))
    if smooth:
        kept = kept.filter(ImageFilter.GaussianBlur(0.6))
    image.putalpha(kept)
    return image


def as_sticker_picture(data):
    """A saved picture (PNG, WebP, JPEG, still GIF …) as a sticker: at most 512 px, WebP with its transparency, no
    metadata. Animated stickers and TGS/WebM are only cleaned (resizing would lose the animation)."""
    if sniff(data) in ("application/x-tgsticker", "video/webm") or (sniff(data) and animated(data)):
        return clean(data)
    from PIL import Image, ImageOps
    try:
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    except Exception as error:
        raise StickerError("Kein Bild") from error
    image = image.convert("RGBA")
    image.thumbnail((512, 512))
    out = io.BytesIO()
    image.save(out, "WEBP", lossless=True)
    return clean(out.getvalue())


def file_name(mime, sid):
    return f"sticker-{sid[:8]}.{EXTENSIONS.get(mime, 'bin')}"
