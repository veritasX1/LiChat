"""The encrypted backup (f164, docs/SICHERUNG.md): one file and a code of 30 digits, the same on both systems. Twin: core/Sicherung.kt.

In the file (the core seals it, core/src/sicherung.rs), one part after the other, each with a small JSON head:
    {"art": "konto"}        server, name, device, its access and its signature key – nothing of any MLS group
    {"art": "verlauf"}      what a linked device gets too (send_history), zlib
    {"art": "stickerablage"}, {"art": "sticker", "id"}
    {"art": "anhang", "id"} as it lies here, sealed with the key in its message
Unknown ones are skipped.

Coming back: a NEW device with a new signature key. The old one signs the next entry of my list of devices (itself out, the new one in) and the
packet „take me in again“, and is signed out. Everybody who shares a conversation with it then swaps the two in one change. What is not done yet
stands in profiles["rueckkehr"] and goes on with the next fetch.

Are there other devices of mine, the person says first which of them are theirs (1.5): the server could keep to itself that one was signed out after
the backup. Until then profiles["rueckkehr_offen"] = {"stand": "frage", "geraete", "gesichert", "am"} holds everything back (Account._outward_gate);
confirm_devices() makes it "raeumt": the others are signed out and go off my list. Is there somebody on it the person was not shown, it is asked
once more; else this device goes on and the lock is gone. Only then anybody is asked to take me in. The same when my list of devices is lost here.
"""

import json
import os
import re
import shutil
import time
import zlib
from pathlib import Path

from .account import (ABLE, CALLS, CHATS_MAGIC, PROFILE_MAGIC, SUPPLY, TOKEN_MAGIC, LiChatError, Server, b64, check_server, cleaned, key_for_new, lichat_core, refused, seal_file, unb64,
                      write_private)      # account.py has them ready when it imports this
from .adressen import OlderLiChat
from .fern import far
from .geraeteliste import ALL, MINE
from .notizen import NOTES

RETURN = b"R"                                   # beside WELCOME and MLS
AGAIN_S = 7 * 86400                             # who has not taken me in yet is asked again, with fresh key packages
KEEP_ASKED_S = 7 * 86400                        # how long I try to do it when their list does not say so yet
MOST_ASKED = 100
DAILY_S = 86400
KEEP_FILES = 2
SAY_AFTER_S = 3 * 86400
SPARE = 200 * 1024 * 1024
ENDING = ".lichatsicherung"
NAME = re.compile(r"LiChat \d{4}-\d\d-\d\d \d\d\.\d\d\.\d\d" + re.escape(ENDING))
SMALL = 512 * 1024 * 1024                       # the history is read into memory
WRONG = "Der Sicherungscode passt nicht zu dieser Datei, oder die Datei ist beschädigt"
NO_FILE = "Das ist keine Sicherung von LiChat"
NOT_YET = "Dieses Gerät ist noch nicht fertig gekoppelt. Öffne LiChat auf deinem anderen Gerät, danach geht es."
USED = "used"                                   # LiChatError.grund: only the history can be had from this file
USED_TEXT = ("Mit dieser Datei kommst du nicht mehr in deinen Account: Das Gerät wurde abgemeldet, der Account wurde gelöscht, oder die Sicherung wurde schon einmal zurückgespielt. "
             "Nach einer Abmeldung kannst du den Verlauf trotzdem wiederherstellen, sobald LiChat hier mit demselben Account eingerichtet ist. Ein gelöschter Account kommt nicht zurück.")
WAITS = "Dieses Gespräch wartet noch, bis {name} wieder online ist. Dann kannst du hier schreiben."
CAME_BACK = "{name} hat LiChat aus einer Sicherung wiederhergestellt."
I_CAME_BACK = "Du hast LiChat aus einer Sicherung wiederhergestellt."
# Of a chat, beside what a linked device gets
CHAT_KEYS = ("title", "bild", "stumm", "angeheftet", "gelesen_mid", "archiviert", "ton", "lesebestaetigungen", "removed", "geloescht", "ordnung", "draussen")
# Of the profile: what belongs to this device alone (see send_history), and here it does not
OWN_AGAIN = ("geraete_ok", "listen", "liste", "geraetename", "zustellung", "zustellschluessel", "zustellung_gehoert")


LIST_GONE = "liste_fehlt"
CLEARING = "LiChat ändert gerade deine Geräteliste. Sobald dein Server erreichbar ist, geht es weiter."
LISTS_DIFFER = "Das kommt vor, wenn der Server selbst aus einer Sicherung zurückgeholt wurde. Geändert ist noch nichts."
NO_WAY_BACK = "So kommt dieses Gerät nicht mehr in deinen Account. Melde es auf einem anderen unter „Geräte“ ab und verbinde es neu. Den Verlauf holst du danach aus der Sicherung."
STILL_IN = "Geräte, die du abgelehnt hast, sind noch angemeldet. Melde sie dort auch ab."         # nobody is signed out before my list holds
NOT_LISTED = ("Dieses Gerät steht nicht auf deiner Geräteliste. Deshalb kannst du hier nur lesen. "
              f"Melde es auf deinem anderen Gerät unter Einstellungen › Geräte ab und verbinde es dann neu. {STILL_IN}")
NOT_PROVEN = ("LiChat kann nicht prüfen, ob die Geräteliste auf dem Server von dir ist. Deshalb kannst du hier nur lesen. "
              f"Melde dieses Gerät auf deinem anderen Gerät unter Einstellungen › Geräte ab und verbinde es dann neu. {STILL_IN}")
NO_LIST_NOW = "LiChat kann deine Geräteliste gerade nicht laden."


class ListsDiffer(LiChatError):
    """My server's list does not go with the one in the backup; nothing has been changed. [can_link]: another device is signed in; [can_alone]:
    the device in the backup is on the server's list, so it can carry that one on with this device alone."""

    def __init__(self, can_link, can_alone):
        super().__init__(LISTS_DIFFER)
        self.can_link, self.can_alone = can_link, can_alone


def checked_list(server, name, old, profile, alone):
    """My list on the server beside the one in the backup, before anything is signed in. → (what holds now, its entries); None: there is none.
    What the server lacks and the backup has, it gets again."""
    def theirs():
        entries = []
        while True:
            try:
                answer = server.call("GET", f"/v1/users/{name}/geraeteliste?ab={1 + len(entries)}")
            except LiChatError as error:
                if refused(error):
                    return None                       # a server without lists
                raise
            try:
                more, last = [unb64(e) for e in answer["eintraege"]], int(answer["letzter"])
            except (KeyError, TypeError, ValueError) as error:
                raise LiChatError("Der Server hat nicht richtig geantwortet.", detail=repr(error)) from None
            entries += more
            if not more or len(entries) >= last:
                return entries

    def checked(known, entries, by=()):
        try:
            state = lichat_core.geraete_pruefen(name, known, entries, list(by))
        except (LookupError, ValueError):
            return None
        state = (bytes(state[0]), state[1], bytes(state[2]), state[3], [bytes(d) for d in state[4]])
        return (state, entries) if old in state[4] else None

    def differ():
        others = len(server.call("GET", "/v1/devices")["devices"]) > 1
        return ListsDiffer(others, bool(there) and checked(None, there) is not None)

    try:
        saved = [unb64(e) for e in profile.get("liste") or []]
    except (TypeError, ValueError):
        raise LiChatError(NO_FILE) from None
    there = theirs()
    if alone or not saved:
        if not there and not alone:
            return None
        found = checked(None, there, () if alone else (old,)) if there else None
        if found is None:
            raise differ()
        return found
    try:
        known = lichat_core.geraete_pruefen(name, None, saved, [])
    except (LookupError, ValueError):
        raise differ() from None
    if there is None:
        raise differ()
    if len(there) < len(saved):
        try:
            for start in range(len(there), len(saved), 200):
                server.call("POST", "/v1/geraeteliste", {"eintraege": [b64(e) for e in saved[start:start + 200]]})
        except LiChatError as error:
            if refused(error):
                raise differ() from None
            raise
        there = theirs() or []
    found = checked((bytes(known[0]), known[1], bytes(known[2]), known[3], [bytes(d) for d in known[4]]), there) if len(there) >= len(saved) else None
    if found is None:
        raise differ()
    return found


def digits(code):
    return "".join(c for c in str(code) if c.isdigit())


def shown_code(code):
    """Six groups of five."""
    return " ".join(code[i:i + 5] for i in range(0, len(code), 5))


def used(text=USED_TEXT):
    error = LiChatError(text)
    error.grund = USED
    return error


def merged(old, new):
    """Two histories of one conversation: each message once, in order. [new] wins where both have it."""
    known = {m["mid"] for m in new if m.get("mid")}
    lines = {(m.get("at"), m.get("text")) for m in new if not m.get("mid")}
    out, at = [], 0
    for number, m in enumerate([m for m in old if (m["mid"] not in known if m.get("mid") else (m.get("at"), m.get("text")) not in lines)] + list(new)):
        at = m["at"] if isinstance(m.get("at"), (int, float)) else at
        out.append((at, number, m))
    return [m for _, _, m in sorted(out, key=lambda e: e[:2])]


class Opened:
    """A backup, checked from end to end."""

    def __init__(self, source, code=None, key=None):
        try:
            salt = lichat_core.sicherung_salz(str(source))
        except (ValueError, OSError):
            raise LiChatError(NO_FILE) from None
        try:
            self.file = lichat_core.SicherungLesen(str(source), key or lichat_core.sicherung_schluessel(digits(code), salt))
        except (ValueError, OSError):
            raise LiChatError(WRONG) from None
        self.parts = []
        for number, (head, size) in enumerate(self.file.teile()):
            try:
                head = json.loads(head)
            except ValueError:
                continue
            if isinstance(head, dict):
                self.parts.append((number, head, size))
        try:
            self.konto = self._json("konto")
            self.history = self._json("verlauf")
            if not re.fullmatch(r"[a-z0-9._-]{2,32}", self.konto["name"]) or not isinstance(self.history.get("chats"), dict):
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError, zlib.error):
            raise LiChatError(NO_FILE) from None

    def _json(self, art):
        number, _, size = next(p for p in self.parts if p[1].get("art") == art) if any(p[1].get("art") == art for p in self.parts) else (None, None, 0)
        if number is None or size > SMALL:
            raise ValueError(art)
        unpack = zlib.decompressobj()
        data = unpack.decompress(bytes(self.file.lies(number)), SMALL)
        if not unpack.eof:
            raise ValueError("zu groß")
        return cleaned(json.loads(data))

    def size(self):
        return sum(size for _, _, size in self.parts)

    def attachments(self, folder, wanted, progress=None):
        """Those [wanted] (ids out of the messages) into [folder]: no name out of the file is ever a path by itself. [progress](0…1)."""
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        whole, done = self.size(), 0
        for number, head, size in self.parts:
            done += size
            if progress:
                progress(done / whole)
            name = head.get("id")
            if head.get("art") != "anhang" or name not in wanted or not re.fullmatch(r"[0-9a-f]{16,64}", name) or (folder / name).exists():
                continue
            half = folder / (name + ".tmp")
            self.file.lies_in(number, str(half))
            os.chmod(half, 0o600)
            os.replace(half, folder / name)

    def stickers(self, store):
        from .sticker import STICKER_MAX
        if store.index()["pakete"] or store.index()["meine"] or store.index()["verlauf"]:
            return                                   # mine stay as they are
        there = set()
        for number, head, size in self.parts:
            if head.get("art") == "sticker" and size <= STICKER_MAX * 2:
                there.add(store._store(bytes(self.file.lies(number))))
        try:
            index = self._json("stickerablage")
            keep = lambda shelf: [s for s in shelf if isinstance(s, dict) and s.get("id") in there]
            store.index().update(meine=keep(index["meine"]), verlauf=keep(index["verlauf"]), behalten=index["behalten"],
                                 pakete=[{**p, "sticker": keep(p["sticker"])} for p in index["pakete"] if keep(p["sticker"])])
        except (ValueError, KeyError, TypeError, zlib.error):
            return
        store._save()


def attachment_ids(chats):
    return {m["anhang"]["id"] for chat in chats.values() for m in chat.get("messages") or []
            if isinstance(m, dict) and isinstance(m.get("anhang"), dict) and isinstance(m["anhang"].get("id"), str)}


def note_files(opened):
    """Of „Notiz an mich“ (notizen.py)."""
    notes = opened.history.get("notizen")
    return attachment_ids({"": notes}) if isinstance(notes, dict) and isinstance(notes.get("messages") or [], list) else set()


def room_for(folder, size):
    if shutil.disk_usage(folder).free < size + SPARE:
        raise LiChatError("Dafür ist nicht genug Platz frei")


class Backup:
    """Part of Account."""

    # ------------------------------------------------------------------------------------------ writing

    def _backup_history(self):
        archive = self._history()
        chats = {c: self.chats[c] for c in archive["chats"]}
        for cid, chat in chats.items():
            archive["chats"][cid] = {**{k: chat[k] for k in CHAT_KEYS if chat.get(k) is not None}, "personen": self._people_of(cid),
                                     "messages": [m for m in archive["chats"][cid]["messages"] if not (self._once_closed(m) or m.get("geloescht") or m.get("frist"))]}
            for i, m in enumerate(kept := archive["chats"][cid]["messages"]):          # f145: nothing that vanishes, not even quoted
                if (m.get("antwort") or {}).get("verschwindet"):
                    kept[i] = {**m, "antwort": {**m["antwort"], "text": ""}}
        archive["notizen"], self._note_names = self._notes_for_backup()
        archive["profile"].update({k: self.profiles[k] for k in OWN_AGAIN if self.profiles.get(k)})
        if owed := self.addenda_to_keep(archive["chats"]):
            archive["profile"]["nachtraege"] = owed
        return archive

    def _once_closed(self, message):
        info = message.get("anhang")
        return isinstance(info, dict) and bool(info.get("einmal")) and not message.get("geoeffnet")

    def _people_of(self, cid):
        chat = self.chats[cid]
        if chat.get("wartet") is not None:
            return list(chat["wartet"])
        names = self.members(cid) if cid in self._groups() and not chat.get("removed") else chat["roster"]
        return sorted(set(names) - {self.username})

    def write_backup(self, target, key, salt, attachments=True, progress=None):
        """The backup into the file [target] – whole and checked, or not at all. [key], [salt]: new_backup_code(). → how many pictures and files are
        not in it, because they do not lie on this device (never loaded, or too large for a while)."""
        target = Path(target)
        half = target.with_name(target.name + ".tmp")
        with self.lock:
            sealing = os.urandom(32)
            konto = {"server": self.info["server"], "name": self.username, "geraet": self.device_id, "zugang": self.server.token, "seit": int(time.time()),
                     "schluessel": b64(sealing), "identitaet": b64(bytes(self.device.bare().save(sealing)))}
            history = self._backup_history()
            store = self.stickers
            index = json.loads(json.dumps(store.index()))
        files, missing = [], 0
        if attachments:
            names = {**{name: name for name in attachment_ids(history["chats"])}, **self._note_names}
            for name in sorted(names):
                path = self.folder / "anhaenge" / names[name]
                if re.fullmatch(r"[0-9a-f]{16,64}", name) and path.is_file():
                    files.append((name, path, path.stat().st_size))
                else:
                    missing += 1
        whole, done = sum(size for *_, size in files) or 1, 0
        room_for(target.parent, whole)
        pack = lambda data: zlib.compress(json.dumps(data, ensure_ascii=False).encode("utf-8", "replace"), 6)
        try:
            write_private(half, b"")
            out = lichat_core.SicherungSchreiben(str(half), key, salt)
            out.dazu('{"art": "konto"}', pack(konto))
            out.dazu('{"art": "verlauf"}', pack(history))
            out.dazu('{"art": "stickerablage"}', pack(index))
            for sid in {s["id"] for shelf in (index["meine"], index["verlauf"], *(p["sticker"] for p in index["pakete"])) for s in shelf}:
                try:
                    out.dazu(json.dumps({"art": "sticker", "id": sid}), store.data(sid))
                except OSError:
                    pass
            for name, path, size in files:
                if not path.exists():
                    missing += 1                 # gone meanwhile
                    continue
                out.datei(json.dumps({"art": "anhang", "id": name}), str(path))
                done += size
                if progress:
                    progress(done / whole)
            out.fertig()
            Opened(half, key=key)                # read once more, from end to end
            os.replace(half, target)
        except OSError as error:
            raise LiChatError("Die Sicherung ließ sich nicht schreiben", detail=repr(error)) from None
        finally:
            half.unlink(missing_ok=True)
        return missing

    @staticmethod
    def new_backup_code():
        """→ (the code to be shown once, key, salt)"""
        code, salt = lichat_core.sicherung_code(), bytes(lichat_core.sicherung_salz(None))
        return code, bytes(lichat_core.sicherung_schluessel(code, salt)), salt

    # by itself: profiles["sicherung"] = {ordner, anhaenge, schluessel, salz, zuletzt, versucht, fehlt_seit, gesagt}

    @property
    def backup(self):
        return self.profiles.get("sicherung") or None

    def set_backup(self, folder, key=None, salt=None, attachments=True):
        """Every day into [folder]; None: no more. The key of the code is kept, never the code."""
        with self.lock:
            if folder is None:
                self.profiles.pop("sicherung", None)
            else:
                old = self.profiles.get("sicherung") or {}
                self.profiles["sicherung"] = {**old, "ordner": str(folder), "anhaenge": bool(attachments), "schluessel": b64(key) if key else old["schluessel"],
                                              "salz": b64(salt) if salt else old["salz"], "fehlt_seit": old.get("fehlt_seit") or int(time.time())}
            self.save()

    def backup_due(self, now=None):
        b, now = self.backup, now or time.time()
        return bool(b) and abs(now - b.get("zuletzt", 0)) >= DAILY_S and abs(now - b.get("versucht", 0)) >= 3600

    def backup_late(self, now=None):
        """Since when there should have been one – the app says so after three days."""
        b = self.backup
        since = max(b.get("zuletzt") or 0, b.get("fehlt_seit") or 0) if b else 0
        return since if since and (now or time.time()) - since > SAY_AFTER_S else None

    def back_up(self, progress=None, now=None):
        """One into the chosen folder, then the older ones go – only mine, and only when the new one is whole."""
        with self.lock:
            b, now = dict(self.profiles["sicherung"]), now or time.time()
            self.profiles["sicherung"]["versucht"] = int(now)
            self.save()
        folder, salt = Path(b["ordner"]), unb64(b["salz"])
        if not folder.is_dir():
            raise LiChatError("Der Ordner für die Sicherung ist nicht da")
        if self.profiles.get("rueckkehr_offen"):
            raise LiChatError(self.RETURN_LOCKED)          # which devices are mine is not said yet, and it would stand in the file
        if self._known_list(self.username) is None and not self.own_list() and self._ask_list(self.username, 1)[1] is not None:
            raise LiChatError(NOT_YET)           # just linked: nobody could come back with that file, my list would be a stranger's to it
        for half in folder.iterdir():                # LiChat was ended in the middle of it
            if half.name.endswith(".tmp") and NAME.fullmatch(half.name[:-4]):
                try:
                    if bytes(lichat_core.sicherung_salz(str(half))) == salt:
                        half.unlink()
                except (ValueError, OSError):
                    pass
        target = folder / time.strftime(f"LiChat %Y-%m-%d %H.%M.%S{ENDING}", time.localtime(now))
        missing = self.write_backup(target, unb64(b["schluessel"]), salt, b.get("anhaenge", True), progress)
        with self.lock:
            if self.profiles.get("sicherung"):
                self.profiles["sicherung"].update(zuletzt=int(now), groesse=target.stat().st_size, ohne=missing)
                self.save()
        mine = []                                    # the phone's may lie in the same folder: they neither go nor count
        for path in folder.iterdir():
            try:
                if NAME.fullmatch(path.name) and path.is_file() and bytes(lichat_core.sicherung_salz(str(path))) == salt:
                    mine.append(path)
            except (ValueError, OSError):
                pass
        for old in sorted(mine)[:-KEEP_FILES]:
            try:
                old.unlink()
            except OSError:
                pass
        return target

    # ------------------------------------------------------------------------------------------ coming back

    @classmethod
    def come_back(cls, folder, source, code, key=None, progress=None, alone=False):
        """The account out of a backup, on a device without LiChat. LiChatError.grund „used“: only the history can be had from it. ListsDiffer:
        nothing has happened, the person chooses; [alone] is „Nur dieses Gerät verwenden“: the server's list goes on with this device and
        nobody else. Afterwards returned() says whether the person has to look at their other devices first."""
        folder = Path(folder)
        key_for_new(folder, None)                   # an account is there: said before the long way through the file
        opened = Opened(source, code)
        konto = opened.konto
        try:
            old = lichat_core.Device.load(unb64(konto["identitaet"]), unb64(konto["schluessel"]))
            url, name, token, before = check_server(konto["server"]), konto["name"], str(konto["zugang"]), str(konto["geraet"])
        except (ValueError, KeyError, TypeError):
            raise LiChatError(NO_FILE) from None
        server = Server(url, token)

        def as_old(method, path, body=None):
            try:
                return server.call(method, path, body)
            except LiChatError as error:
                raise used() if error.status == 401 else error
        as_old("GET", "/v1/devices")                # before anything big is unpacked
        profile, before_key = opened.history.get("profile") or {}, bytes(old.identity_key())
        try:
            mine = checked_list(server, name, before_key, profile, alone)
        except LiChatError as error:
            raise used() if error.status == 401 else error
        key = key_for_new(folder, key)              # made only now: a wrong code or an old backup leaves no key behind
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o700)
        room_for(folder, opened.size())
        device = lichat_core.Device(name)
        if old.home:
            device.set_home(old.home)
        chats = {cid: chat for cid, chat in opened.history["chats"].items() if isinstance(chat, dict)}
        # Who else is mine says the person, not the server: it could keep to itself that one was signed out after the backup.
        own, state = b64(device.identity_key()), mine[0] if mine else None
        saved = [k for k in profile.get("geraete_ok") or [] if isinstance(k, str)]
        others = [] if alone else sorted({b64(d) for d in state[4]} if state else set(saved))
        others = [k for k in others if k not in (b64(before_key), own)]
        named_then = {*saved, *(((profile.get("listen") or {}).get(name) or {}).get("geraete") or [])}          # as it was when the backup was made
        profiles = {"me": None, "people": {}, **profile, "geraete_ok": [own],
                    "rueckkehr": {"alt": konto["identitaet"], "schluessel": konto["schluessel"], "zugang": token, "geraet": before, "seit": int(time.time())}}
        if state:
            profiles["liste"] = [b64(e) for e in mine[1]]
            profiles["listen"] = {**(profiles.get("listen") or {}), name: {"konto": b64(state[0]), "nummer": state[1], "letzter": b64(state[2]), "name": state[3],
                                                                            "geraete": [b64(d) for d in state[4]]}}
        else:
            profiles["liste_ungesehen"] = True
        if alone:
            profiles["geraete_hinaus"] = [ALL]
        if alone or others:                         # on the disk before there is an account: no start without it
            profiles["rueckkehr_offen"] = {"stand": "raeumt" if alone else "frage", "geraete": others, "gesichert": [k for k in others if k in named_then],
                                           "am": konto["seit"] if isinstance(konto.get("seit"), int) else 0}
        for chat in chats.values():
            people = [p for p in chat.pop("personen", None) or [] if isinstance(p, str)]
            chat["roster"] = {p: [] for p in people}
            chat.setdefault("title", "")
            chat["messages"] = [m for m in chat.get("messages") or [] if isinstance(m, dict)]
            if not chat.get("removed"):
                chat["wartet"] = people
        opened.attachments(folder / "anhaenge", attachment_ids(chats) | note_files(opened), progress)
        answer = as_old("POST", "/v1/devices", {"identity": b64(device.identity_key())})
        own_key = key is None
        key = os.urandom(32) if own_key else key
        if own_key:
            write_private(folder / "key", key)
        write_private(folder / "state.bin", bytes(device.save(key)))
        seal_file(folder / "token.bin", key, TOKEN_MAGIC, {"token": answer["token"]})
        seal_file(folder / "chats.bin", key, CHATS_MAGIC, chats)
        seal_file(folder / "profile.bin", key, PROFILE_MAGIC, profiles)
        write_private(folder / "account.json", json.dumps({"server": url, "username": name, "device": answer["device"], "geraeteliste": True}, indent=1).encode())      # last: now there is an account
        account = cls(folder, None if own_key else key)
        opened.stickers(account.stickers)
        account._take_notes(opened.history.get("notizen"))
        account._take_fedi_history(opened.history.get("fediverse"))
        account.save()
        try:
            account._keep_coming_back()
        except LiChatError:
            pass                    # it goes on with the next fetch
        return account

    def returned(self):
        """Which of my devices the server's list and the backup name, to be looked at before anything goes out: {"am": when the backup was made,
        "geraete": [key]}. None: nothing to ask."""
        open_ = self.profiles.get("rueckkehr_offen") or {}
        return {"am": open_.get("am") or 0, "geraete": list(open_.get("geraete") or [])} if open_.get("stand") == "frage" else None

    def return_devices(self):
        """Those, as far as anybody knows them (devices have no names outside): [{"key", "since", "saved", "new", "mine"}]. [new]: not there yet when
        they were asked before, [mine]: what was said then, or nothing yet. [saved]: the backup itself names it.
        [since] is only what the server says; 0: not signed in any more. First the new ones, then those that came after the backup."""
        asked = self.returned()
        if not asked:
            return []
        numbers = {b64(k): d for d, k in self.directory(self.username).items()}
        since = {d["device"]: d.get("created", 0) for d in self.server.call("GET", "/v1/devices")["devices"]}
        open_ = self.profiles.get("rueckkehr_offen") or {}
        saved, new, off = (set(k or []) for k in (open_.get("gesichert"), open_.get("neu"), self.profiles.get("geraete_hinaus")))
        return sorted(({"key": k, "since": since.get(numbers.get(k), 0), "saved": k in saved, "new": k in new, "mine": k not in new | off} for k in asked["geraete"]), key=lambda d: (not d["new"], d["saved"], -d["since"]))

    def confirm_devices(self, mine):
        """„Das sind meine Geräte“: [mine] of those asked about (their keys). The others are signed out and off my list before the first word
        goes out. The answer is kept in one step: whatever breaks off after it, only that goes on."""
        with self.lock:
            open_ = self.profiles.get("rueckkehr_offen") or {}
            if open_.get("stand") != "frage":
                return
            asked = open_.get("geraete") or []
            self.profiles["geraete_ok"] = sorted({k for k in asked if k in set(mine)} | {b64(self.device.identity_key())})
            # None of them is mine: then nobody they let in meanwhile is, either, and it is not asked for ever („Nur dieses Gerät verwenden“)
            self.profiles["geraete_hinaus"] = sorted((set(self.profiles.get("geraete_hinaus") or []) | set(asked)) - set(mine) - {ALL}) + ([] if set(asked) & set(mine) else [ALL])
            self.profiles["rueckkehr_offen"] = {"stand": "raeumt", "am": open_.get("am") or 0, **{k: open_[k] for k in ("gesichert", "verloren") if k in open_}}
            self.save()
        self._keep_coming_back(wait=30)

    def _keep_coming_back(self, now=None, wait=0):
        """The steps that are left; each may be done again. Then, once a week, whoever has not taken me in yet is asked again. One thread at a
        time; a fetch does not wait for the other ([wait]: seconds) – it may hold the lock that one needs."""
        if not self._returning.acquire(timeout=wait):
            return
        try:
            self._go_on_coming_back(now or time.time())
            self._return_problem = None
        except LiChatError as error:
            # without a connection it just goes on later; what stays so has to be said (waiting_text), or there is no way out to be seen
            self._return_problem = NO_WAY_BACK if error.grund == USED else f"{MINE} {NO_WAY_BACK}" if str(error) == MINE else str(error) if str(error) in (NOT_LISTED, NOT_PROVEN, NO_LIST_NOW) else None
            raise
        finally:
            self._returning.release()

    def _go_on_coming_back(self, now):
        back = self.profiles.get("rueckkehr")
        lost = lambda: self.profiles.get("rueckkehr_offen") and (not back or self.profiles["rueckkehr_offen"].get("verloren"))
        old = self._old_self()
        if (self.profiles.get("rueckkehr_offen") or {}).get("stand") == LIST_GONE:
            self._who_is_there(old)
        if self.returned():
            return
        if not back:
            if lost():
                with self._lift_gate():
                    if self._list_as_said(None):
                        self._cleared_out(None)
            return
        with self._lift_gate():                     # for these steps alone; what follows needs no open door, the lock is gone by then
            if not back.get("vorrat"):
                self._first_address()
                with self.lock:
                    packages, reserve = self.device.key_packages(SUPPLY), self.device.last_resort_key_package()
                    self.save()
                self.server.call("POST", "/v1/key-packages", {"key_packages": [b64(p) for p in packages]})
                self.server.call("PUT", "/v1/key-packages/last-resort", {"key_package": b64(reserve)})
                self.profiles["vorrat_kann"] = ABLE
                self._back_step(vorrat=True)
            if not back.get("liste"):
                self._sign_out(old)               # first: then an honest server takes no entry of theirs any more
                if not self._hand_over_list(old):
                    return
                self._back_step(liste=True)
            elif lost() and not self._list_as_said(old):
                return
            self._cleared_out(old)
        if not back.get("abgemeldet"):
            try:
                Server(self.server.url, back["zugang"]).call("DELETE", "/v1/devices/me")
            except LiChatError as error:
                if error.status not in (401, 404):
                    raise
            self._back_step(abgemeldet=True, zugang="")
        waiting = [c for c, chat in self.chats.items() if chat.get("wartet") is not None]
        if not waiting and back.get("gefragt"):
            with self.lock:
                self.profiles.pop("rueckkehr", None)          # the old key is not needed any more
                self.save()
        elif abs(now - back.get("gefragt", 0)) >= AGAIN_S:
            self.ask_again(now)

    def _back_step(self, **done):
        with self.lock:
            self.profiles["rueckkehr"].update(done)
            self.save()

    def _old_self(self):
        back = self.profiles.get("rueckkehr")
        return lichat_core.Device.load(unb64(back["alt"]), unb64(back["schluessel"])) if back else None

    def _sign_out(self, old):
        """Those the person said no to, at the server. → their keys"""
        off, keep = set(self.profiles.get("geraete_hinaus") or []), {b64(d.identity_key()) for d in (self.device, old) if d}
        out = {d: b64(k) for d, k in self.directory(self.username).items() if b64(k) not in keep and (ALL in off or b64(k) in off)}
        for device in sorted(out):
            try:
                self.server.call("DELETE", f"/v1/devices/{device}")
            except LiChatError as error:
                if not refused(error):              # gone already: fine
                    raise
        return set(out.values())

    def _cleared_out(self, old):
        """Those that are not mine are off my list: whoever of them is still signed in goes now. Then this device speaks again."""
        if not self.profiles.get("rueckkehr_offen"):
            return
        out = self._sign_out(old)
        with self.lock:
            if ALL in (self.profiles.get("geraete_hinaus") or []):
                self.profiles["geraete_hinaus"] = sorted({b64(k) for k in self._taken_off()} | out | set(self.profiles["geraete_hinaus"]) - {ALL})
            self.profiles.pop("rueckkehr_offen", None)
            self._list_unseen()
            self._lists_due.add(self.username)
            self.save()

    def _not_shown(self, devices):
        """Those among [devices] the person was not asked about: somebody let them in since. None after „Nur dieses Gerät verwenden“."""
        off = self.profiles.get("geraete_hinaus") or []
        mine = {bytes(d.identity_key()) for d in (self.device, self._old_self()) if d} | {unb64(k) for k in self.profiles["geraete_ok"]}
        return set() if ALL in off else set(devices) - mine - self._barred()

    def _asked_anew(self, devices, **more):
        """In every attempt, and also when this device is on my list already – one I said no to may have signed it on, together with somebody
        else: with one among [devices] the person was not shown, everything stays shut and it is asked once more, with the list as it is now.
        What was said so far stands. → whether that is so"""
        with self.lock:
            new = self._not_shown(devices)
            if new:
                mine = {bytes(d.identity_key()) for d in (self.device, self._old_self()) if d}
                self.profiles.setdefault("rueckkehr_offen", {}).update(stand="frage", geraete=sorted(b64(d) for d in set(devices) - mine - self._barred()),
                                                                       neu=sorted(b64(d) for d in new), **more)
                self.save()
            return bool(new)

    def _list_unseen(self):
        """Under the lock, when everything opens: the server had no list of mine to show. The first one it comes up with later may be an old one,
        with a device on it that is long gone (_learn asks then)."""
        if self._known_list(self.username) is None:
            self.profiles["liste_ungesehen"] = True

    def _who_is_there(self, old):
        """My list of devices is gone (Account._list_lost): who is signed in says the server, who was on my signed list that list. Which of them
        are mine, says the person. Until then nothing goes out."""
        me, own = self.username, [bytes(d.identity_key()) for d in (self.device, old) if d]
        others = {b64(k) for k in self.directory(me).values()}
        entries, _last = self._ask_list(me, 1)
        if entries:
            try:
                others |= {b64(d) for d in lichat_core.geraete_pruefen(me, self._known_list(me), entries, sorted(own))[4]}
            except (LookupError, ValueError):
                pass                    # not mine: own_list says so
        others -= {b64(k) for k in own}
        with self.lock:
            if others:
                self.profiles["rueckkehr_offen"] = {"stand": "frage", "geraete": sorted(others), "verloren": True}
            else:
                self.profiles.pop("rueckkehr_offen", None)
                self._list_unseen()
                self._lists_due.add(me)
            self.save()

    def _list_as_said(self, old):
        """After a loss my list is there, and this device is on it. Those that are not mine are signed out first, then they can let in nobody any
        more; then the list is looked at, and they go off it. → False: asked once more"""
        me, known = self.username, self._known_list(self.username)
        entries, last = self._ask_list(me, 1)
        if entries and last >= (known[1] if known else 1):          # before anybody is signed out: else nobody is left who could let this one in again
            try:
                on = lichat_core.geraete_pruefen(me, known, entries, sorted({unb64(k) for k in self.profiles["geraete_ok"]} | self._under_my_name()))[4]
            except (LookupError, ValueError) as error:
                raise LiChatError(NOT_PROVEN) from error
            if bytes(self.device.identity_key()) not in map(bytes, on):
                raise LiChatError(NOT_LISTED)
        self._sign_out(old)
        if self.own_list(returning=True):
            return True
        if self.returned():
            return False
        known = self._known_list(self.username)
        if last is not None or known and (self._put_out() & {bytes(d) for d in known[4]} or ALL in (self.profiles.get("geraete_hinaus") or []) and len(known[4]) > 1):
            raise LiChatError(MINE if self.profiles.get("liste_fremd") else NO_LIST_NOW)
        return True                     # a server without lists

    def _hand_over_list(self, old):
        """→ False: there is somebody on it the person has to be asked about first"""
        me, new, before = self.username, bytes(self.device.identity_key()), bytes(old.identity_key())
        for _ in range(5):
            entries, last = self._ask_list(me, 1)
            if last is None:                      # a server without lists – it cannot take away the one I know
                if self._known_list(me) is None:
                    return True
                raise LiChatError(NO_LIST_NOW)
            known = None
            if entries:
                try:
                    known = lichat_core.geraete_pruefen(me, self._known_list(me), entries, [before])
                except (LookupError, ValueError) as error:
                    raise LiChatError(MINE, detail=repr(error)) from None
                known = (bytes(known[0]), known[1], bytes(known[2]), known[3], [bytes(d) for d in known[4]])
            devices = set(known[4]) if known else {before}
            if not devices & {new, before}:
                raise used()
            # Those I said no to go first, whoever else is there; who signs is on it. Only when nobody is left to be asked about, this one goes on and the old one off.
            signer, unknown = (self.device if new in devices else old), self._not_shown(devices)
            others = set() if ALL in (self.profiles.get("geraete_hinaus") or []) else devices - {new, before} - self._barred()
            wanted = others | ({bytes(signer.identity_key())} if unknown else {new})
            if not known or wanted != devices:
                entry = signer.sign_devices(known, sorted(wanted) if known else [before])
                try:
                    self.server.call("POST", "/v1/geraeteliste", {"eintraege": [b64(entry)]})
                except LiChatError as error:
                    if not refused(error):
                        raise
                continue                          # from the server once more: it counts as it stands there
            if self._asked_anew(devices):
                return False
            with self.lock:
                self._learn(me, entries, [before])
                self.profiles["liste"] = [b64(e) for e in entries]
                self.save()
            return True
        raise LiChatError(self.BUSY)

    def ask_again(self, now=None):
        """„Take me in again“ to everybody in a conversation that waits, and to my other devices. → how many devices"""
        back = self.profiles.get("rueckkehr")
        if not back or self.profiles.get("rueckkehr_offen"):
            return 0
        old = lichat_core.Device.load(unb64(back["alt"]), unb64(back["schluessel"]))
        people = {p for chat in self.chats.values() for p in chat.get("wartet") or []}
        to, missing = [], False
        for name in [self.username, *sorted(people)]:
            try:
                there = [d for d in self.directory(name) if d != self.device_id]
                if far(name):
                    with self.lock:                # whose they are, for the way there (_parts)
                        self.profiles.setdefault("fern_personen", {}).update({d: name for d in there})
                to += there
            except LiChatError as error:
                if not far(name) and not refused(error):
                    raise
                missing = True
        with self.lock:
            packet = old.hand_over(self.device, int(now or time.time()))
            self.save()                           # the private halves of the packages in it
        if to:
            self._post(sorted(to), b64(RETURN + bytes(packet)))
        # somebody's server out of reach: once more in an hour
        self._back_step(gefragt=int((now or time.time()) - (AGAIN_S - 3600 if missing else 0)))
        return len(to)

    def _return_waits(self):
        return self._return_problem or CLEARING

    def waiting_text(self, cid):
        """Why nothing can be written here yet – or None."""
        if self.profiles.get("rueckkehr_offen") and cid not in (NOTES, CALLS):
            return self.RETURN_LOCKED if self.returned() else self._return_waits()
        waits = self.chats[cid].get("wartet")
        if waits is None:
            return None
        if self._return_problem:
            return self._return_problem
        if not waits:
            return "In diesem Gespräch ist niemand mehr."
        return WAITS.format(name=self.display(waits[0]) if len(waits) == 1 else "jemand aus der Gruppe")

    def begin_anew(self, cid):
        """A new conversation with the same people, the history goes along: nobody is left who could take me in. → its id"""
        waits = self.chats[cid].get("wartet")
        if not waits:
            raise LiChatError("Dieses Gespräch wartet auf niemanden")
        new = self.start(list(waits), self.chats[cid].get("title") or "")
        with self.lock:
            self._move_history(cid, new)
            self.save()
        return new

    def _move_history(self, cid, new):
        old = self.chats.pop(cid)
        chat = self.chats[new]
        chat["messages"] = merged(old["messages"], chat["messages"])
        for entry in self._addenda(cid):
            entry["chat"] = new
        for k in CHAT_KEYS:
            if k not in ("removed", "geloescht", "ordnung") and old.get(k) and not chat.get(k):
                chat[k] = old[k]

    def _waited_for(self, cid):
        """Joined a new conversation with just one person, while the one with them waits (both of us came back at once): one goes on in the other."""
        people = [n for n in self.members(cid) if n != self.username]
        old = next((c for c, chat in self.chats.items() if chat.get("wartet") == people and not chat.get("title") and len(people) == 1), None)
        if old:
            self._move_history(old, cid)
            self._aside.append({"chat": cid, "ersetzt": old})

    # ------------------------------------------------------------------------------------------ somebody came back

    def _heard_return(self, blob):
        """Under the lock: kept, and done after the fetch (_owed_returns). One whose old key I share no conversation with may still be a
        device of mine; anybody else's is the first to go when there are too many."""
        old, new, _, _ = lichat_core.rueckkehr_pruefen(blob[1:])
        kept = [e for e in self.profiles.get("rueckkehrer") or [] if e["neu"] != b64(new)]
        if bytes(new) != bytes(self.device.identity_key()):
            entry = {"paket": b64(blob[1:]), "neu": b64(new), "seit": int(time.time())}
            self.profiles["rueckkehrer"] = ([*kept, entry] if self._name_of_key(bytes(old)) else [entry, *kept])[-MOST_ASKED:]

    def _name_of_key(self, key):
        names = {user for raw in self.device.conversations() for user, k in self.device.identities(bytes(raw)) if bytes(k) == key}
        return names.pop() if len(names) == 1 else None

    def _owed_returns(self):
        for entry in list(self.profiles.get("rueckkehrer") or []):
            try:
                done = self._take_back(unb64(entry["paket"]))
            except LiChatError as error:
                if not refused(error) and not isinstance(error, OlderLiChat):
                    continue                    # no connection: with the next fetch, the others all the same
                done = False
            if done or time.time() - entry["seit"] > KEEP_ASKED_S:
                with self.lock:
                    self.profiles["rueckkehrer"] = [e for e in self.profiles.get("rueckkehrer") or [] if e["neu"] != entry["neu"]]
                    self.save()

    def _take_back(self, packet):
        """That device in the place of its old one, in every conversation. False: their list does not say so (yet)."""
        old, new, _, packages = lichat_core.rueckkehr_pruefen(packet)
        old, new = bytes(old), bytes(new)
        name = self._name_of_key(old)
        if name is None:                        # done already, by whoever was quicker – or a device of mine that was in no conversation yet
            if b64(new) not in (self.profiles.get("zurueck_gesagt") or []):
                self._my_other_came_back(old, new)
            return True
        if name == self.username:
            return self._my_other_came_back(old, new)
        if self._refresh_list(name):
            return False                        # another list than the known one: the person decides, not this packet
        allowed = self._allowed(name)
        if allowed is None or new not in allowed or old in allowed:
            return False
        listed = self.directory(name)
        device = next((d for d, key in listed.items() if key == new), None)
        if device is None:
            return False
        by_name = {self._package_owner(bytes(p), name)[0]: bytes(p) for p in packages}
        for cid in list(self.chats):
            if self.chats[cid].get("removed") or cid not in self._groups():
                continue
            conversation = bytes.fromhex(cid)
            if old not in {bytes(k) for k in self.device.device_keys(conversation, name)}:
                continue
            package = by_name.get(self._whole_name(name) if self._is_far(cid) else name)
            if package is None:
                continue                        # not from here: whoever holds the other form does it

            def plan(cid=cid, conversation=conversation, package=package):
                here = {bytes(k) for k in self.device.device_keys(conversation, name)}
                if old not in here or new in here:
                    return None
                self._fits(cid, [(name, package)])
                roster = {**self.chats[cid]["roster"]}
                roster[name] = sorted({d for d in roster.get(name, []) if d in listed} | {device})
                rest = sorted({d for u, devices in roster.items() for d in devices if d not in (device, self.device_id)})
                commit, welcome = self.device.replace_device(conversation, old, package, packet)
                return {"commit": commit, "welcome": welcome, "rest": rest, "neu": [device], "roster": roster,
                        "zeilen": [CAME_BACK.format(name=self.display(name))], "gruss": "alles"}
            if self._change(cid, plan):
                with self.lock:
                    self._aside.append({"chat": cid, "system": CAME_BACK.format(name=self.display(name))})
        return True

    def _my_other_came_back(self, old, new):
        """Another device of mine: my list says which are mine, it comes in like a linked one and gets what came since. And I am told –
        whoever has the file and the code could have done that."""
        if not self.own_list():
            return False
        known = self._known_list(self.username)
        if not known or new not in known[4] or old in known[4]:
            return False
        self.sync_own_devices()
        device = next((d for d, key in self.directory(self.username).items() if key == new), None)
        if device:
            self.owe_history(device)          # goes out below: that somebody came back is said in any case
        else:
            self.own_group()
        with self.lock:
            said = self.profiles.setdefault("zurueck_gesagt", [])
            if b64(new) not in said:             # it asks again every week while somebody has not taken it in: told once
                self.profiles["zurueck_gesagt"] = [*said, b64(new)][-MOST_ASKED:]
                self.profiles["wiederhergestellt"] = {"at": int(time.time()), "geraet": device or ""}
                self._aside.append({"chat": None, "wiederhergestellt": device or ""})
            self.save()
        self.history_now()
        return True

    def _say_swapped(self, cid, before):
        """After a change by somebody else: a device out and another one of that person in at one stroke is one that came back. I say it myself –
        that device could keep it to itself."""
        now = {(user, bytes(k)) for user, k in self.device.identities(bytes.fromhex(cid))}
        news = []
        for name in sorted({u for u, _ in before - now} & {u for u, _ in now - before}):
            line = self._system(self.chats[cid], I_CAME_BACK if name == self.username else CAME_BACK.format(name=self.display(name)))
            news.append({"chat": cid, "system": line["text"]})
        return news

    # ------------------------------------------------------------------------------------------ only the history

    def add_history(self, source, code, progress=None):
        """„Verlauf einspielen“: into the account that is here, nothing twice. → how many messages came."""
        opened = Opened(source, code)
        if opened.konto["name"] != self.username:
            raise LiChatError(f"Die Sicherung gehört zu einem anderen Account ({opened.konto['name']})")
        room_for(self.folder, opened.size())
        chats = {cid: chat for cid, chat in opened.history["chats"].items() if isinstance(chat, dict)}
        opened.attachments(self.folder / "anhaenge", attachment_ids(chats) | note_files(opened), progress)
        with self.lock:
            count = self._take_notes(opened.history.get("notizen"))
            self.profiles.pop("notizen_gefragt", None)          # my other devices may have changed them since
            for cid, chat in chats.items():
                messages = [m for m in chat.get("messages") or [] if isinstance(m, dict)]
                people = [p for p in chat.get("personen") or [] if isinstance(p, str)]
                here = cid if cid in self.chats else next((c for c, own in self.visible_chats().items() if len(people) == 1 and not chat.get("title") and self.person_of(c) == people[0]), None)
                if cid in self.chats:          # every device says itself whom it does not know (3e347a73): else twice, and as if something new had come
                    messages = [m for m in messages if not m.get("frage")]
                if here is None:
                    here = cid
                    self.chats[cid] = {**{k: chat[k] for k in CHAT_KEYS if chat.get(k) is not None}, "title": chat.get("title") or "", "roster": {p: [] for p in people}, "messages": [],
                                       **({} if chat.get("removed") else {"wartet": people})}
                self._read_so_far(self.chats[here], messages)
                before = len(self.chats[here]["messages"])
                self.chats[here]["messages"] = merged(messages, self.chats[here]["messages"])
                count += len(self.chats[here]["messages"]) - before
            people = opened.history.get("profile", {}).get("people")
            for name, picture in (people if isinstance(people, dict) else {}).items():
                self.profiles.setdefault("people", {}).setdefault(name, picture)
            self._put_right()
            self.save()
        opened.stickers(self.stickers)
        return count

