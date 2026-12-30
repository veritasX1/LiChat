"""What LiChat takes on this computer (f208, f3e1d47a): the files in its own folder, by kind and by conversation. Only looked at – nothing is
opened, changed or told to anybody."""
import os
from pathlib import Path

KINDS = ("Fotos", "Videos", "Sprachnachrichten", "Dateien", "Nachrichten", "Sticker", "Status", "Mastodon", "Sonstiges")
PLACES = {"sticker": "Sticker", "status": "Status", "mastodon": "Mastodon", "chats.bin": "Nachrichten", "entwuerfe": "Nachrichten", "ausgang": "Nachrichten"}


def kind_of(info):
    art, mime = info.get("art"), str(info.get("mime") or "")
    if info.get("rund") or art == "video" or mime.startswith("video/"):
        return "Videos"
    if art == "sprache":
        return "Sprachnachrichten"
    if art == "sticker":
        return "Sticker"
    return "Fotos" if art == "bild" or mime.startswith("image/") else "Dateien"


def files(folder):
    """(where below [folder], bytes on the disk) of every file; links are not followed, what vanishes meanwhile does not count."""
    folder = Path(folder)
    for place, _folders, names in os.walk(folder):
        for name in names:
            path = Path(place, name)
            try:
                seen = path.lstat()
            except OSError:
                continue
            yield path.relative_to(folder).parts, seen.st_blocks * 512


def usage(folder, chats):
    """{"gesamt": bytes, "arten": {kind: bytes}, "gespraeche": [(cid, bytes, files)], the largest first}. A file two conversations share counts in each
    of them, and once in the rest."""
    known, where = {}, {}
    for cid, chat in chats.items():
        for message in list(chat.get("messages") or []):
            info = message.get("anhang")
            if isinstance(info, dict) and isinstance(info.get("id"), str):
                known[info["id"]] = kind_of(info)
                where.setdefault(info["id"], set()).add(cid)
    kinds, each = dict.fromkeys(KINDS, 0), {}
    for parts, size in files(folder):
        if parts[0] == "anhaenge" and len(parts) == 2:
            name = parts[1].split(".")[0]                  # half a download has an ending
            kinds[known.get(name, "Sonstiges")] += size
            for cid in where.get(name, ()):
                before = each.get(cid, (0, 0))
                each[cid] = before[0] + size, before[1] + 1
        else:
            kinds[PLACES.get(parts[0], "Sonstiges")] += size
    return {"gesamt": sum(kinds.values()), "arten": kinds, "gespraeche": sorted(((c, *n) for c, n in each.items()), key=lambda x: (-x[1], x[0]))}
