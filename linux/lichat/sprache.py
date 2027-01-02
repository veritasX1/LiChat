"""Voice and round video messages (ba78f4f4): what the packets look like and what is taken from them; both apps are held to
shared/sprache/faelle.json.

To be heard once (f095): {"t": "text", "mid", "at", "text": ONCE_TEXT, "einmal_ton": {"id", "schluessel", "sha256", "name", "mime", "groesse",
"dauer", "welle"?}}. A text, because an older LiChat ignores „einmal“ on a voice message and would play it as often as one likes; so it shows the
sentence. Here it becomes an attachment of the kind „sprache“ with „einmal“, and goes the way of the one-time picture.

Round (f097): an ordinary video with "rund": true – an older LiChat shows an ordinary video.

Gone two minutes after hearing (f096): nothing is sent, every device for itself; off at first."""

import base64
import re

ONCE_TEXT = "Sprachnachricht zum einmaligen Anhören. Dafür musst du LiChat aktualisieren."
WAVE_MAX = 100             # bars in a voice message's wave at most (1a682a79)
SIZE_MAX = 100 * 1024 * 1024
EXPIRE_S = 120
FIELDS = ("id", "schluessel", "sha256", "name", "mime", "groesse", "dauer")


def wave(value):
    """The bars as they should be – at most WAVE_MAX numbers 0…31 – or None."""
    good = isinstance(value, list) and 1 <= len(value) <= WAVE_MAX \
        and all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 31 for v in value)
    return value if good else None


def once(told):
    """The attachment in "einmal_ton", or None: then the sentence stays an ordinary text."""
    if not isinstance(told, dict):
        return None
    number = {k: v for k in ("groesse", "dauer") if isinstance(v := told.get(k), (int, float)) and not isinstance(v, bool)}
    if any(not isinstance(told.get(k), str) for k in ("id", "schluessel", "sha256", "name", "mime")) or len(number) != 2:
        return None
    try:
        key = base64.b64decode(told["schluessel"], validate=True)
    except ValueError:
        return None
    if not (re.fullmatch(r"[0-9a-f]{32}", told["id"]) and re.fullmatch(r"[0-9a-f]{64}", told["sha256"]) and len(key) == 32
            and told["mime"].startswith("audio/") and isinstance(told["groesse"], int) and 1 <= told["groesse"] <= SIZE_MAX and 0 <= told["dauer"] < 1e7):
        return None
    info = {**{k: told[k] for k in FIELDS}, "art": "sprache", "einmal": True}
    if wave(told.get("welle")):
        info["welle"] = told["welle"]
    return info


def packed(message):
    """The packet of a message with an attachment, whatever kind it is. The only place where one is made – sent again it is the same, and
    a voice message to be heard once never goes out as an ordinary one."""
    info, head = message["anhang"], {"at": message["at"], "mid": message["mid"]}
    if info.get("einmal") and info.get("art") == "sprache":
        out = {"t": "text", **head, "text": ONCE_TEXT, "einmal_ton": {k: info[k] for k in (*FIELDS, "welle") if k in info}}
    else:
        out = {"t": "anhang", **head, **info}
        out.update({k: message[k] for k in ("text", "album") if message.get(k)})
    if message.get("antwort"):
        out["antwort"] = message["antwort"]
    return out


def is_round(data):
    return data.get("art") == "video" and data.get("rund") is True


def expires(message, me):
    """May it go two minutes after hearing? Only what somebody else sent, never one that is kept."""
    info = message.get("anhang") or {}
    return info.get("art") == "sprache" and not info.get("einmal") and message.get("from") != me and not message.get("behalten")
