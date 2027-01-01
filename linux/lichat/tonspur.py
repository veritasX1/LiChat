"""A recording in its own format, with nothing but its sound (7a56fb6b): MP3, Ogg (Vorbis, Opus, FLAC), WAV and FLAC. No title, no cover, no place, no device,
no time – and nothing loses quality. Copied is only what is known to be sound; whatever stands before, between and behind is left out. What does not
fit is not guessed at: Unclear, then the person is asked. The same as core/Tonspur.kt, tried on shared/aufnahmen."""
import hashlib
import mmap
import struct
import subprocess
import zlib

RATES = (44100, 48000, 32000)
BITS = {1: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320), 2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)}
TURNED = bytes(int(f"{n:08b}"[::-1], 2) for n in range(256))
WAVE_REST = bytes.fromhex("000000001000800000aa00389b71")          # how the kind of an „extensible“ WAV goes on


class Unclear(Exception):
    """It cannot be told for sure what in it is sound."""


def clean(source, target):
    """Writes the sound of the file [source] into the new file [target]. (ending, type) – or None: none of these formats."""
    if source.stat().st_size < 16:
        return None
    with open(source, "rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
        start = after_id3(data, 0)
        head = data[start:start + 12]
        if head[:4] == b"fLaC":
            again(source, target, "flac")
            return "flac", "audio/flac"
        with open(target, "wb") as out:
            if head[:4] == b"RIFF" and head[8:] == b"WAVE":
                wave(data, start, out)
                return "wav", "audio/x-wav"
            if head[:4] == b"OggS":
                kind = ogg(data, start, out)
            else:
                return ("mp3", "audio/mpeg") if mp3(data, start, out) else None
    if kind == "flac":
        again(source, target, "ogg")
    return "opus" if kind == "opus" else "ogg", "audio/ogg"


def after_id3(data, at):
    while data[at:at + 3] == b"ID3" and at + 10 <= len(data) and max(data[at + 6:at + 10]) < 128:
        a, b, c, d = data[at + 6:at + 10]
        end = at + 10 + (a << 21 | b << 14 | c << 7 | d) + (10 if data[at + 5] & 16 else 0)
        if end > len(data):
            break
        at = end
    return at


# MP3 ----------------------------------------------------------------------------------------------

def frame(data, at):
    """(length, what stays the same in all of them, where the side information ends) of the Layer III frame at [at]; None: there is none."""
    head = data[at:at + 4]
    if len(head) < 4 or head[0] != 0xFF or head[1] & 0xE6 != 0xE2 or head[1] >> 3 & 3 == 1 or not 0 < head[2] >> 4 < 15 or head[2] >> 2 & 3 == 3 or head[3] & 3 == 2:
        return None
    version = head[1] >> 3 & 3                                      # 3: MPEG 1, 2: MPEG 2, 0: 2.5
    rate = RATES[head[2] >> 2 & 3] >> {3: 0, 2: 1, 0: 2}[version]
    first = version == 3
    length = (144 if first else 72) * BITS[1 if first else 2][head[2] >> 4] * 1000 // rate + (head[2] >> 1 & 1)
    mono = head[3] >> 6 == 3
    side = 4 + ((17 if mono else 32) if first else (9 if mono else 17))
    return length, (version, rate), side


def mp3(data, at, out):
    """Frame by frame. A frame counts when another one of its kind, or the end, or a tag follows it."""
    same, number, size, told = None, 0, len(data), False
    while at < size:
        found = frame(data, at)
        if found and (same is None or found[1] == same) and at + found[0] <= size:
            length, kind, side = found
            following = at + length
            if following == size or data[following:following + 3] in (b"ID3", b"TAG") or data[following:following + 8] in (b"APETAGEX", b"LYRICSBE") \
                    or (then := frame(data, following)) and then[1] == kind or number > 1 and same == kind:
                one, same = data[at:following], kind
                note = info(one, side)
                if note is None:
                    out.write(one)
                    number += 1
                elif not number and not told:                       # how long it is, for the first only: joined files have one each
                    out.write(note)
                    told = True
                at = following
                continue
        tag = after_id3(data, at)
        at = tag if tag > at else after_noise(data, at + 1)
    return number > 1


def after_noise(data, at):
    found = data.find(b"\xff", at)
    return len(data) if found < 0 else found


def info(one, side):
    """The silent first frame that says how long it is and what a player leaves out at both ends: those numbers, nothing behind them. None: a frame with sound."""
    if one[36:40] == b"VBRI":
        entries, each = struct.unpack(">HxxH", one[54:60])
        end = 62 + entries * each
    elif one[side:side + 4] in (b"Xing", b"Info"):
        flags = one[side + 7]
        end = side + 8 + (4 if flags & 1 else 0) + (4 if flags & 2 else 0) + (100 if flags & 4 else 0) + (4 if flags & 8 else 0)
        if one[end:end + 4] in (b"LAME", b"Lavf", b"Lavc"):
            # the program's name goes, but only these make a player look at the numbers behind it
            return one[:end] + b"LAME" + bytes(5) + one[end + 9:end + 36].ljust(27, b"\0") + bytes(max(0, len(one) - end - 36)) if end + 36 <= len(one) else one[:end].ljust(len(one), b"\0")
    else:
        return None
    return one[:end].ljust(len(one), b"\0")


# WAV ----------------------------------------------------------------------------------------------

def wave(data, start, out):
    at, form, sound = start + 12, None, None
    while at + 8 <= len(data) and sound is None:
        name, size = data[at:at + 4], struct.unpack("<I", data[at + 4:at + 8])[0]
        if name in (b"fmt ", b"data") and at + 8 + size > len(data):
            raise Unclear("abgeschnitten")
        if name == b"fmt " and form is None:
            form = data[at + 8:at + 8 + size]
        elif name == b"data":
            sound = at + 8, size
        at += 8 + size + size % 2
    if form is None or len(form) < 16 or sound is None or not sound[1]:
        raise Unclear("kein Ton")
    kind, channels, _rate, _bytes, block, bits = struct.unpack("<HHIIHH", form[:16])
    if kind == 0xFFFE and len(form) >= 40 and form[26:40] == WAVE_REST:
        rest, inner = struct.pack("<H", 22) + form[18:40], form[24] | form[25] << 8
    else:
        rest, inner = b"", kind
    if inner not in (1, 3, 6, 7) or not channels or block != channels * ((bits + 7) // 8):          # whole samples, float, A-law, µ-law
        raise Unclear("unbekannte Art")
    form = form[:16] + rest
    where, size = sound
    size -= size % block
    out.write(b"RIFF" + struct.pack("<I", 4 + 8 + len(form) + 8 + size + size % 2) + b"WAVEfmt " + struct.pack("<I", len(form)) + form + b"data" + struct.pack("<I", size))
    copy(data, where, size, out)
    out.write(bytes(size % 2))


def copy(data, at, size, out):
    for place in range(at, at + size, 1 << 20):
        out.write(data[place:min(place + (1 << 20), at + size)])


# Ogg ----------------------------------------------------------------------------------------------

def checksum(page):
    """Ogg's CRC is the usual one with every byte the other way round."""
    return int(f"{zlib.crc32(page.translate(TURNED), 0xFFFFFFFF) ^ 0xFFFFFFFF:032b}"[::-1], 2)


def page_of(flags, position, serial, number, laces, body):
    page = b"OggS\0" + bytes([flags]) + position + struct.pack("<III", serial, number, 0) + bytes([len(laces)]) + laces + body
    return page[:22] + struct.pack("<I", checksum(page)) + page[26:]


def pages(data, at):
    """(flags, position, serial, laces, body) – what stands between them is left out, but a broken one is not."""
    while (at := data.find(b"OggS", at)) >= 0:
        count = data[at + 26] if at + 27 <= len(data) else 0
        laces = data[at + 27:at + 27 + count]
        end = at + 27 + count + sum(laces)
        if data[at + 4:at + 5] != b"\0" or len(laces) < count or end > len(data):
            raise Unclear("abgeschnitten")
        page = data[at:end]
        if checksum(page[:22] + bytes(4) + page[26:]) != struct.unpack("<I", page[22:26])[0]:
            raise Unclear("beschädigt")
        yield page[5], page[6:14], page[14:18], laces, page[27 + count:]
        at = end


def ogg(data, at, out):
    """One stream after the other (joined files have several), each: its head, an empty note in place of the one with title and cover, its sound."""
    serial, stream, number, kind, kinds, wanted, held, ended = None, 0, 0, None, set(), 0, [], True
    for flags, position, mark, laces, body in pages(data, at):
        if flags & 2:
            if not ended or held:
                raise Unclear("mehrere Spuren")
            if len(laces) == 0 or laces[-1] == 255 or flags & 1:
                raise Unclear("kein Kopf")
            if body[:7] == b"\1vorbis" and len(body) == 30:
                kind, wanted = "vorbis", 2
            elif body[:8] == b"OpusHead" and len(body) >= 19 and len(body) >= (size := 21 + body[9] if body[18] else 19):
                kind, wanted, body, laces = "opus", 1, body[:size], None
            elif body[:5] == b"\x7fFLAC":
                kind, wanted = "flac", 0
            else:
                raise Unclear("unbekannte Art")
            kinds.add(kind)
            if len(kinds) > 1:
                raise Unclear("mehrere Arten")
            serial, stream, number, ended, held = mark, stream + 1, 1, False, [b""] if wanted else []
            out.write(page_of(2, position, stream, 0, laces or bytes([len(body)]), body))
            continue
        if mark != serial or ended:
            raise Unclear("mehrere Spuren")
        if kind == "flac":                                          # written anew from its samples
            continue
        if held:
            place = 0
            for n, lace in enumerate(laces):
                held[-1] += body[place:place + lace]
                place += lace
                if len(held[-1]) > 32 << 20:
                    raise Unclear("Kopf zu groß")
                if lace < 255:
                    if len(held) == wanted:
                        if n + 1 != len(laces):
                            raise Unclear("Ton im Kopf")
                        for page in heads(kind, held, stream):
                            out.write(page)
                            number += 1
                        held = []
                        break
                    held.append(b"")
            continue
        ended = bool(flags & 4)
        out.write(page_of(flags & 5, position, stream, number, laces, body))
        number += 1
    if held or not stream:
        raise Unclear("kein Ton")
    return kind


def heads(kind, held, stream):
    """The pages between the first one and the sound: an empty note, and what a Vorbis player needs."""
    if kind == "opus":
        if held[0][:8] != b"OpusTags":
            raise Unclear("kein Kopf")
        packets = [b"OpusTags" + bytes(8)]
    else:
        if held[0][:7] != b"\3vorbis" or held[1][:7] != b"\5vorbis":
            raise Unclear("kein Kopf")
        packets = [b"\3vorbis" + bytes(8) + b"\1", held[1]]
    laces, body = b"".join(b"\xff" * (len(p) // 255) + bytes([len(p) % 255]) for p in packets), b"".join(packets)
    found, on = [], 0
    for n in range(0, len(laces), 255):
        part = laces[n:n + 255]
        piece, body = body[:sum(part)], body[sum(part):]
        ends = any(lace < 255 for lace in part)
        found.append(page_of(on, bytes(8) if ends else b"\xff" * 8, stream, 1 + len(found), part, piece))
        on = int(part[-1] == 255)
    return found


# FLAC ---------------------------------------------------------------------------------------------

def again(source, target, form):
    """FLAC loses nothing: written anew from its samples, and only if they are the same afterwards. ffmpeg is there anyway (film.py)."""
    def run(*args):
        try:
            done = subprocess.run(["ffmpeg", "-v", "error", "-y", "-protocol_whitelist", "file,pipe", *args], capture_output=True, timeout=300 + source.stat().st_size // 1_000_000)
        except subprocess.TimeoutExpired:
            raise Unclear("dauert zu lange") from None
        if done.returncode:
            raise Unclear("nicht lesbar")
        return done.stdout.strip()

    def samples(path):
        return run("-i", f"file:{path}", "-map", "0:a", "-c:a", "pcm_s32le", "-f", "hash", "-hash", "sha256", "-")
    before = samples(source)
    run("-i", f"file:{source}", "-map", "0:a:0", "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1", "-c:a", "flac",
        "-fflags", "+bitexact", "-flags:a", "+bitexact", "-f", form, f"file:{target}")
    if before.endswith(hashlib.sha256().hexdigest().encode()) or samples(target) != before:
        raise Unclear("nicht gleich")
