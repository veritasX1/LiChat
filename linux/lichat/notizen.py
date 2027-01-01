"""„Notiz an mich“ (807d3617): a conversation with nobody but my own devices.

Its id is fixed, so there can never be two. It has no group of its own: a note goes to my other devices inside the group they have anyway, as
{"t": "notiz", "messages": [the whole note], "weg": {}}. Always the whole note, never what changed about it: so the same rule puts it in its place
whether it comes by itself, with the history, out of a backup or because a device asked. With one device nothing leaves it. As on Android; the rule is
checked against shared/notizen/faelle.json.
"""

import base64
import hashlib
import json
import os
import re
import threading
import time
import zlib

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NOTES = b"notiz".hex()          # never the id of a real group (those are 16 bytes)
NOTES_TITLE = "Notiz an mich"
OUTBOX = "ausgang-"              # as in account.py: the local id of what is not on the server
FIELDS = {"mid": str, "at": int, "stand": int, "text": str, "anhang": dict, "antwort": dict, "weitergeleitet": bool, "vorschau": dict, "album": dict,
          "bearbeitet": list, "bearbeitet_am": int, "reaktion": str, "geloescht": int}
NEEDED = ("mid", "at", "stand", "text")
ONLY_HERE = ("markiert",)          # the star, on this device only (f047)


def _mid(mid):
    return isinstance(mid, str) and re.fullmatch(r"[0-9a-f]{1,64}", mid) is not None


def _stand(stand, now):
    return type(stand) is int and 0 < stand <= now + 86_400_000


def _well_formed(info):
    """An attachment that can be opened. [id] empty: never was on the server."""
    texts = [info.get(k) for k in ("id", "schluessel", "sha256", "art")]
    if not all(isinstance(t, str) for t in texts) or not re.fullmatch(r"(?:[0-9a-f]{16,64})?", texts[0]) or not re.fullmatch(r"[0-9a-f]{64}", texts[2]):
        return False
    try:
        return len(base64.b64decode(texts[1], validate=True)) == 32
    except ValueError:
        return False


def tidy_note(note, now):
    """The fields a note has, each in its own type, or None: not a note. [now]: in ms – nothing is from tomorrow."""
    if not isinstance(note, dict):
        return None
    kept = {k: note[k] for k, kind in FIELDS.items() if type(note.get(k)) is kind}
    if any(k not in kept for k in NEEDED) or not _mid(kept["mid"]) or not _stand(kept["stand"], now) or not 0 <= kept["at"] <= now // 1000 + 86_400:
        return None
    if "anhang" in note and not ("anhang" in kept and _well_formed(kept["anhang"])):
        return None
    if "bearbeitet" in kept and not all(isinstance(e, dict) and type(e.get("text")) is str and type(e.get("at")) is int for e in kept["bearbeitet"]):
        kept.pop("bearbeitet")
    return kept


def tidy_gone(gone, now):
    return {mid: stand for mid, stand in gone.items() if _mid(mid) and _stand(stand, now)} if isinstance(gone, dict) else {}


def _rank(note):
    return note["stand"], bool(note.get("geloescht")), note["text"].encode("utf-8", "surrogatepass")


def put_together(here, gone, notes, more_gone, now, lies_here=bool):
    """What is here and what came → (notes, gone for good). It does not matter what came first, nor how often. [lies_here](id): is that file on
    this device? Then the attachment keeps the id it has here."""
    kept, away = {n["mid"]: n for n in here}, dict(gone)
    for note in filter(None, (tidy_note(n, now) for n in (notes if isinstance(notes, list) else []))):
        old = kept.get(note["mid"])
        mine, theirs = (old or {}).get("anhang") or {}, note.get("anhang") or {}
        same = bool(mine) and mine.get("sha256") == theirs.get("sha256")
        if old is None or _rank(note) > _rank(old):
            if same and (not theirs["id"] or lies_here(mine["id"])):
                note = {**note, "anhang": {**theirs, "id": mine["id"]}}
            kept[note["mid"]] = {**note, **{k: old[k] for k in ONLY_HERE if old and k in old}}
        elif same and theirs["id"] and not mine["id"]:
            kept[note["mid"]] = {**old, "anhang": {**mine, "id": theirs["id"]}}
    for mid, stand in tidy_gone(more_gone, now).items():
        away[mid] = max(stand, away.get(mid, 0))
    for mid in [m for m in away if m in kept]:
        if kept[mid]["stand"] > away[mid]:
            del away[mid]
        else:
            del kept[mid]
    return sorted(kept.values(), key=lambda n: (n["at"], n["mid"])), away


def ahead(here, gone, notes, more_gone, now):
    """Is there something here that the other device lacks, or has older?"""
    theirs, away = {n["mid"]: _rank(n) for n in filter(None, (tidy_note(n, now) for n in (notes if isinstance(notes, list) else [])))}, tidy_gone(more_gone, now)
    return (any(_rank(n) > theirs.get(n["mid"], (0,)) and n["stand"] > away.get(n["mid"], 0) for n in here)
            or any(stand > away.get(mid, 0) and stand >= theirs.get(mid, (0,))[0] for mid, stand in gone.items()))


def checksum(notes, gone):
    """The same on two devices that have the same notes."""
    lines = {n["mid"]: f"{n['mid']}|{n['stand']}|{1 if n.get('geloescht') else 0}" for n in notes} | {mid: f"{mid}|{stand}|1" for mid, stand in gone.items()}
    return hashlib.sha256("\n".join(lines[mid] for mid in sorted(lines)).encode()).hexdigest()


KINDS = ("notiz", "notizen", "notizen_bitte", "notiz_anhang", "notiz_anhang_bitte")
FILE_ID = re.compile(r"[0-9a-f]{16,64}")
MISSING = "fehlt-"              # the local id of an attachment that lies on another device of mine only
PACKET_MAX = 180_000          # bytes of one note as a packet: my server takes 256 KiB, sealed and in base64
ASK_EVERY = 7 * 86_400
NOT_HERE = "Diese Datei liegt noch auf einem anderen deiner Geräte. LiChat fragt dort nach ihr."
NOT_AS_NOTE = "Das geht in „Notiz an mich“ nicht"


def to_note(message):
    note = {k: message[k] for k in FIELDS if message.get(k) is not None and k not in ("reaktion", "anhang")}
    if mine := (message.get("reaktionen") or {}).get(message.get("from")):
        note["reaktion"] = mine
    if info := message.get("anhang"):
        note["anhang"] = {**info, "id": "" if info["id"].startswith((OUTBOX, MISSING)) else info["id"]}
    return note


class Notes:
    """Part of Account. A note is one of my messages without a status, with "stand" (when it last changed, in ms) and, as long as my other devices
    have to hear of it, "offen". Gone for good: chat["weg"] = {mid: stand}, and in "weg_offen" what they have to hear of."""

    def _notes_setup(self):
        self._notes_turn = threading.RLock()            # taken before the profile's lock, never under it

    def notes_open(self):
        """The conversation, begun now if need be → its id"""
        with self.lock:
            chat = self.chats.get(NOTES)
            if chat is None or chat.get("geloescht"):
                self._notes_chat().pop("geloescht", None)
                self.save()
        return NOTES

    def _notes_chat(self):
        return self.chats.setdefault(NOTES, {"title": NOTES_TITLE, "roster": {}, "messages": []})

    def _touch(self, message):
        """Changed here, now (under the lock)."""
        message["stand"] = max(int(time.time() * 1000), message.get("stand", 0) + 1)
        message["offen"] = True

    def _as_note(self, message):
        for key in ("status", "frist", "effekt", "lautlos", "schutz"):
            message.pop(key, None)
        # "at" counts seconds, and all devices order by it: photos of one album must not lie there in any order
        message["at"] = max([message["at"], *(m["at"] + 1 for m in self._notes_chat()["messages"] if m["at"] < message["at"] + 600)])
        self._touch(message)

    # ------------------------------------------------------------------------------------------ deleting: on all my devices, 30 days in „Zuletzt gelöscht“

    def _notes_delete(self, mid=None):
        with self.lock:
            chat, now = self.chats[NOTES], int(time.time())
            for m in [self._mine(NOTES, mid)] if mid else [m for m in chat["messages"] if not m.get("geloescht")]:
                m["geloescht"] = now
                self._touch(m)
            if mid is None:
                chat["geloescht"] = now
            self.save()
        self.notes_soon()

    def _notes_restore(self, mid=None):
        with self.lock:
            chat = self.chats[NOTES]
            for m in [self._mine(NOTES, mid)] if mid else chat["messages"]:
                if m.pop("geloescht", None):
                    self._touch(m)
            chat.pop("geloescht", None)
            self.save()
        self.notes_soon()

    def _notes_purge(self, asked, mid, limit):
        """Under the lock. After 30 days each device does this by itself, with the stand the note has – nobody has to be told. [asked]: now. → what went"""
        chat = self.chats[NOTES]
        over = [m for m in chat["messages"] if m.get("geloescht") and (m["mid"] == mid if mid else asked or m["geloescht"] < limit)]
        for m in over:
            if asked:
                self._touch(m)
                chat["weg_offen"] = [*(chat.get("weg_offen") or []), m["mid"]]
            chat.setdefault("weg", {})[m["mid"]] = m["stand"]
            chat["messages"].remove(m)
        if chat.get("geloescht") and not chat["messages"]:
            chat["geloescht"] = 1
        return over

    # ------------------------------------------------------------------------------------------ putting in its place what comes

    def notes_all(self, deleted=True):
        """{"messages", "weg"}: for a new device, a backup, or one that asked."""
        with self.lock:
            chat = self.chats.get(NOTES) or {"messages": []}
            return {"messages": [to_note(m) for m in chat["messages"] if m.get("stand") and (deleted or not m.get("geloescht"))], "weg": dict(chat.get("weg") or {})}

    def _notes_for_backup(self):
        """As always without what is deleted. → ({"messages", "weg"}, {the name in the backup: the file here}): a file that never was on the server goes
        by its SHA-256."""
        with self.lock:
            kept, files = self.notes_all(deleted=False), {}
            for note in kept["messages"]:
                if info := note.get("anhang"):
                    here = self.find_message(NOTES, note["mid"])["anhang"]["id"]
                    if not info["id"] and (self.folder / "anhaenge" / here).is_file():
                        info["id"] = info["sha256"]
                    if info["id"]:
                        files[info["id"]] = here
            return kept, files

    def _take_notes(self, came):
        """Under the lock. → how many are new here"""
        from .account import single_emoji, tidy_attachment
        if not isinstance(came, dict) or not (came.get("messages") or came.get("weg")):
            return 0
        chat = self._notes_chat()
        old = {m["mid"]: m for m in chat["messages"]}
        before = {mid: to_note(m) for mid, m in old.items()}
        folder = self.folder / "anhaenge"
        notes, chat["weg"] = put_together(list(before.values()), chat.get("weg") or {}, came.get("messages"), came.get("weg"), int(time.time() * 1000),
                                          lambda name: bool(name) and (folder / name).is_file())
        messages = []
        for note in notes:
            mine = old.get(note["mid"])
            if mine is not None and before[note["mid"]] is note:
                messages.append(mine)
                continue
            message = {"from": self.username, **{k: v for k, v in note.items() if k != "reaktion"}}
            if note.get("reaktion") and single_emoji(note["reaktion"]):
                message["reaktionen"] = {self.username: note["reaktion"]}
            if note.get("anhang"):
                message["anhang"] = info = dict(note["anhang"])
                tidy_attachment(info)
                tidy = {k: v for k, v in info.items() if k != "id"}
                local = ((mine or {}).get("anhang") or {}).get("id", "")
                if not info["id"]:
                    info["id"] = local if local.startswith(OUTBOX) and mine["anhang"]["sha256"] == tidy["sha256"] else MISSING + note["mid"]
                elif local.startswith(OUTBOX) and (folder / local).is_file() and mine["anhang"]["sha256"] == tidy["sha256"]:
                    (folder / local).rename(folder / info["id"])
            if mine is not None and mine.get("offen") and mine["stand"] == note["stand"]:
                message["offen"] = True
            messages.append(message)
        fresh = len({n["mid"] for n in notes} - set(old))
        chat["messages"] = messages
        if chat.get("weg_offen"):
            chat["weg_offen"] = [mid for mid in chat["weg_offen"] if mid in chat["weg"]]
        there = [m for m in messages if not m.get("geloescht")]
        if there:
            chat.pop("geloescht", None)
        elif not there and not chat.get("geloescht") and (messages or chat["weg"]) and not chat.get("entwurf"):
            chat["geloescht"] = max((m["geloescht"] for m in messages), default=1)          # deleted on another device: nothing to see here either
        return fresh

    def _heard_note(self, data):
        """In my devices' own group, from me (under the lock)."""
        kind, mid = data["t"], data.get("mid")
        if kind == "notiz":
            self._take_notes(data)
        elif kind == "notizen_bitte":
            here = self.notes_all()
            if data.get("summe") != checksum(here["messages"], here["weg"]):
                self.profiles["notizen_schuldig"] = True
            return []
        elif kind == "notizen":
            here = self.notes_all()
            if data.get("summe") != checksum(here["messages"], here["weg"]) and FILE_ID.fullmatch(str(data.get("id"))):
                self.profiles["notizen_da"] = [*(self.profiles.get("notizen_da") or []), {k: str(data.get(k, "")) for k in ("id", "schluessel", "sha256")}][-5:]
            return []
        elif _mid(mid) and NOTES in self.chats:
            info = (self.find_message(NOTES, mid) or {}).get("anhang")
            if info and kind == "notiz_anhang_bitte" and (self.folder / "anhaenge" / info["id"]).is_file():
                self.profiles["notizen_gebeten"] = sorted({*(self.profiles.get("notizen_gebeten") or []), mid})
                return []
            if not (info and kind == "notiz_anhang" and info["id"].startswith(MISSING) and data.get("sha256") == info["sha256"] and FILE_ID.fullmatch(str(data.get("id")))):
                return []
            info["id"] = data["id"]
        return [{"chat": None, "settings": True}]

    # ------------------------------------------------------------------------------------------ telling my other devices

    def _notes_groups(self):
        """Where they hear of it (under the lock); [] while there is another device and no group yet; None: there is no other device."""
        if not self._own_others():
            return [] if self.profiles.get("gekoppelt") else None          # linked: there is one, the group is on its way
        return [cid for cid in self.own_groups() if cid in self._groups() and self.targets(cid)]

    def notes_waiting(self):
        """What could go out now."""
        with self.lock:
            chat = self.chats.get(NOTES)
            owed = [(m["mid"], m["stand"]) for m in chat["messages"] if m.get("offen")] + [(mid, 0) for mid in chat.get("weg_offen") or []] if chat else []
            return owed if owed and self._notes_groups() != [] else []

    def notes_soon(self):
        """Right away, but nobody waits for it: the note is kept already."""
        if self.notes_waiting():
            threading.Thread(target=self.send_notes, kwargs={"quiet": True}, daemon=True).start()

    def send_notes(self, quiet=False):
        """All that my other devices have not heard yet, one note at a time. → how many"""
        from .account import LiChatError
        sent = 0
        with self._notes_turn:
            try:
                while (found := self._next_note()) is not None:
                    groups, payload = found
                    if len(json.dumps(payload, ensure_ascii=False).encode("utf-8", "replace")) > PACKET_MAX:
                        # Too long for one packet (f8a63874): it goes with all of them as a sealed file, and holds up nobody.
                        with self.lock:
                            self.profiles["notizen_schuldig"] = True
                        self._send_all_notes()
                    else:
                        for cid in groups:
                            self._group_message(cid, payload)
                    with self.lock:
                        for note in payload["messages"]:
                            mine = self.find_message(NOTES, note["mid"])
                            if mine is not None and mine["stand"] == note["stand"]:
                                mine.pop("offen", None)
                        chat = self.chats[NOTES]
                        rest = [mid for mid in chat.pop("weg_offen", None) or [] if payload["weg"].get(mid) != chat["weg"].get(mid)]
                        if rest:
                            chat["weg_offen"] = rest
                        self.save()
                    sent += 1
            except (LiChatError, ValueError, OSError) as error:
                if getattr(error, "status", 0) == 429:
                    self._not_before = int(time.time()) + getattr(error, "warten", 60)
                if not quiet:
                    raise
        return sent

    def _next_note(self):
        """→ (groups, packet), its attachment is up; None: nothing to say, or nobody to say it to."""
        while True:
            with self.lock:
                chat = self.chats.get(NOTES)
                owed = [m for m in chat["messages"] if m.get("offen")] if chat else []
                if not owed and not (chat or {}).get("weg_offen"):
                    return None
                groups = self._notes_groups()
                if groups is None:                      # they get everything with the history, should there ever be one
                    for m in owed:
                        m.pop("offen")
                    chat.pop("weg_offen", None)
                    self.profiles.pop("notizen_gefragt", None)          # and if there is one after all, both compare first
                    self.save()
                if not groups:
                    return None
                if chat.get("weg_offen"):
                    return groups, {"t": "notiz", "messages": [], "weg": {mid: chat["weg"][mid] for mid in chat["weg_offen"][:200] if mid in chat["weg"]}}
                message = min(owed, key=lambda m: ((m.get("anhang") or {}).get("groesse") or 0 if (m.get("anhang") or {}).get("id", "").startswith(OUTBOX) else 0, m["stand"]))
                info = message.get("anhang") or {}
                path = self.folder / "anhaenge" / info.get("id", "")
                if message.get("geloescht") or message.get("nur_hier") or not info.get("id", "").startswith(OUTBOX) or not path.is_file():
                    return groups, {"t": "notiz", "messages": [to_note(message)], "weg": {}}
            self._note_up(message["mid"], message, path)

    def _note_up(self, mid, message, path):
        from .account import UploadCancelled, refused
        moved = self.moved or (lambda: None)

        def step(sent, total):
            self.uploads[mid] = sent / total
            moved()
        try:
            name = self._send_up(message, path, 0, step, lambda: (self.find_message(NOTES, mid) or {"geloescht": 1}).get("geloescht"))
        except UploadCancelled:
            return                                      # deleted meanwhile
        except Exception as error:
            if not refused(error):
                raise
            name = None                                 # too large for my server: the others see that there is something
        finally:
            self.uploads.pop(mid, None)
        with self.lock:
            mine = self.find_message(NOTES, mid)
            message.pop("hoch", None)
            if mine is not None and mine.get("anhang") and mine["anhang"]["id"] == path.name:
                if name is None:
                    mine["nur_hier"] = True
                else:
                    path.rename(path.with_name(name))
                    mine["anhang"]["id"] = name
            self.save()
        moved()

    # ------------------------------------------------------------------------------------------ and asking them, now and then

    def _keep_notes(self):
        """After each fetch. Each device asks once in a group, then every seven days, and when something in there could not be read: a packet may have
        been lost, or gone to a LiChat that knew nothing of notes."""
        with self.lock:
            groups = self._notes_groups()
            if not groups:
                return
            cid, asked, now = self.own_group_id(), self.profiles.get("notizen_gefragt") or {}, int(time.time())
            ask = asked.get("gruppe") != cid or not 0 <= now - asked.get("um", 0) < ASK_EVERY or asked.get("unlesbar")
            here = self.notes_all()
        self._load_notes()
        if ask:
            self._tell_own_devices({"t": "notizen_bitte", "summe": checksum(here["messages"], here["weg"])})
            with self.lock:
                self.profiles["notizen_gefragt"] = {"gruppe": cid, "um": now}
                self.save()
        if self.profiles.get("notizen_schuldig"):
            self._send_all_notes()
        self._note_files()

    def _notes_unreadable(self, cid):
        """Something in [cid] could not be read (under the lock)."""
        if (self.chats.get(cid) or {}).get("intern") and self.profiles.get("notizen_gefragt"):
            self.profiles["notizen_gefragt"]["unlesbar"] = True

    def _send_all_notes(self):
        with self.lock:
            here = self.notes_all()
        data = zlib.compress(json.dumps(here, ensure_ascii=False).encode("utf-8", "replace"), 9)
        key, nonce = os.urandom(32), os.urandom(12)
        sealed = nonce + AESGCM(key).encrypt(nonce, data, self.HISTORY_MAGIC)
        name = json.loads(self.server.raw("PUT", "/v1/anhaenge", sealed))["id"]
        self._tell_own_devices({"t": "notizen", "id": name, "schluessel": base64.b64encode(key).decode(), "sha256": hashlib.sha256(sealed).hexdigest(),
                                "summe": checksum(here["messages"], here["weg"])})
        with self.lock:
            self.profiles.pop("notizen_schuldig", None)
            self.save()

    def _load_notes(self):
        """What another device sent whole. I send mine back only if there is something here that it lacks."""
        from .account import LiChatError
        for data in self.profiles.get("notizen_da") or []:
            came = None
            try:
                sealed = self.server.raw("GET", f"/v1/anhaenge/{data['id']}")
                if hashlib.sha256(sealed).hexdigest() == data["sha256"]:
                    came = json.loads(zlib.decompress(AESGCM(base64.b64decode(data["schluessel"])).decrypt(sealed[:12], sealed[12:], self.HISTORY_MAGIC)))
            except LiChatError as error:
                if error.status not in (404, 410):
                    raise                               # later
            except (ValueError, zlib.error, InvalidTag):
                pass
            with self.lock:
                if isinstance(came, dict):
                    self._take_notes(came)
                    here = self.notes_all()
                    if ahead(here["messages"], here["weg"], came.get("messages"), came.get("weg"), int(time.time() * 1000)):
                        self.profiles["notizen_schuldig"] = True
                    self._aside.append({"chat": None, "settings": True})
                rest = [d for d in self.profiles.get("notizen_da") or [] if d != data]
                self.profiles["notizen_da"] = rest
                if not rest:
                    self.profiles.pop("notizen_da")
                self.save()

    def _note_files(self):
        """Files that lie on one device only: asked for, and sent up once more for the one that asks – the same sealed bytes."""
        with self.lock:
            lacking = [m["mid"] for m in (self.chats.get(NOTES) or {"messages": []})["messages"] if (m.get("anhang") or {}).get("id", "").startswith(MISSING)
                       and not m.get("geloescht") and not 0 <= time.time() - m.get("gefragt", 0) < 86_400]
            asked_of_me = list(self.profiles.get("notizen_gebeten") or [])
        for mid in lacking:
            self._tell_own_devices({"t": "notiz_anhang_bitte", "mid": mid})
            with self.lock:
                if NOTES in self.chats and (m := self.find_message(NOTES, mid)) is not None:
                    m["gefragt"] = int(time.time())          # once a day, on this device only
                    self.save()
        for mid in asked_of_me:
            with self.lock:
                info = dict((self.find_message(NOTES, mid) or {}).get("anhang") or {}) if NOTES in self.chats else {}
            path = self.folder / "anhaenge" / info.get("id", "")
            if info and path.is_file():
                from .account import refused
                try:
                    name = self._send_up({}, path, 0, lambda *_: None, lambda: False)
                    self._tell_own_devices({"t": "notiz_anhang", "mid": mid, "sha256": info["sha256"], "id": name})
                except Exception as error:
                    if not refused(error):
                        raise
            with self.lock:
                rest = [m for m in self.profiles.get("notizen_gebeten") or [] if m != mid]
                self.profiles["notizen_gebeten"] = rest
                if not rest:
                    self.profiles.pop("notizen_gebeten")
                self.save()

    def _note_file_gone(self, info):
        """My server has this file no longer (it keeps them 30 days). One of a note may still lie on another device. → is it one?"""
        with self.lock:
            message = next((m for m in (self.chats.get(NOTES) or {"messages": []})["messages"] if (m.get("anhang") or {}).get("id") == info["id"]), None)
            if message is None:
                return False
            message["anhang"]["id"] = MISSING + message["mid"]
            message.pop("gefragt", None)
            self.save()
        return True
