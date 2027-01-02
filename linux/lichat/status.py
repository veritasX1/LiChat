"""Status for 24 hours (7fb41993, docs/STATUS.md) – a part of Account (account.py); the twin of Status.kt.

The content – text and its looks, a photo or a short clip – lies once at the server, sealed with its own key and filled up to a
step; every chosen person gets that key on their own, in the conversation of two there is already.
  * no viewer learns anything about another one: no list, no number, no choice
  * my devices hear of mine only in their own group; the copy inside the conversations they drop
  * the time is the server's: a wrong or turned-back clock here keeps nothing longer
  * off means off: nothing is fetched, nothing stays
"""

import hashlib
import json
import os
import re
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import fehlt
from .account import LiChatError, b64, cleaned, refused, unb64, write_private
from .fremdtext import picture_words

STATUS_MAGIC = b"LiChat-Status-1"
DAY = 24 * 3600
STEPS = [n * 1024 for n in (16, 64, 256, 512, 1024, 2048, 4096, 8192, 16384, 28672)]
SEAL = 12 + 16                       # nonce and tag
TEXT_MAX = 700
CLIP_MAX = 25 * 1024 * 1024
CLIP_S = 30
OPEN_EACH = 30                       # of one person at a time
REMEMBER_S = 2 * DAY                 # deleted ones: a key that comes late brings nothing back
REMEMBER = 300
KINDS = {"bild": "image/jpeg", "clip": "video/mp4"}
CHOICES = ("alle", "ausser", "nur")
SHARED = ("status", "status_weg", "status_gesehen")
OWN = ("status_eigen", "status_eigen_weg", "status_gesehen", "status_auswahl", "status_stumm")
STAYS_HERE = ("status_meine", "status_fremde", "status_weg", "status_loeschen", "status_uhr", "status_server")          # not for a new device
GONE = "Dieser Status ist nicht mehr da"
BROKEN = "Dieser Status ist beschädigt oder verändert"
NOT_HERE = "Dein Server kann noch keinen Status"


def running():
    """Seconds since this computer started, sleep included – nobody can set it."""
    return time.clock_gettime(getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC))        # the second counts sleep on a Mac


def seal_status(header, media=b""):
    """→ (sealed, key)"""
    head = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode()
    plain = len(head).to_bytes(4, "big") + head + media
    size = next((s for s in STEPS if s >= len(plain)), None)
    if size is None:
        raise LiChatError("Der Status ist zu groß")
    key, nonce = os.urandom(32), os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, plain.ljust(size, b"\0"), STATUS_MAGIC), key


def read_status(sealed, info):
    """What is inside, every field looked at: {"text", "stil", "art", "mime", "dauer", "daten", "beschreibung"}. Not what was announced: LiChatError."""
    if len(sealed) != info["groesse"] or hashlib.sha256(sealed).hexdigest() != info["sha256"]:
        raise LiChatError(BROKEN)
    try:
        plain = AESGCM(unb64(info["schluessel"])).decrypt(sealed[:12], sealed[12:], STATUS_MAGIC)
        end = 4 + int.from_bytes(plain[:4], "big")
        head = cleaned(json.loads(plain[4:end]))
        length = head.get("laenge", 0)
        kind = head.get("art")
        if type(length) is not int or not 0 <= length <= len(plain) - end or kind is not None and kind not in KINDS:
            raise ValueError
        media = plain[end:end + length]
        if kind == "bild" and not media.startswith(b"\xff\xd8\xff") or kind == "clip" and media[4:8] != b"ftyp" or not kind and media:
            raise ValueError
        text, style, lasts = head.get("text"), head.get("stil"), head.get("dauer")
        lasts = min(max(float(lasts), 0.5), CLIP_S) if type(lasts) in (int, float) else None
    except (InvalidTag, ValueError, TypeError, AttributeError, RecursionError, OverflowError, LiChatError):
        raise LiChatError(BROKEN) from None
    return {"text": text.replace("\0", "")[:TEXT_MAX] if isinstance(text, str) else "", "stil": style if isinstance(style, str) and re.fullmatch(r"[a-z0-9-]{1,20}", style) else "",
            "art": kind, "mime": KINDS.get(kind), "daten": media,
            "dauer": lasts, "beschreibung": picture_words(head.get("beschreibung"), TEXT_MAX) if kind == "bild" else ""}


def announced(data, received):
    """The key as it came, or None. [received]: when it reached my server. Whichever was earlier starts the 24 hours."""
    try:
        ok = re.fullmatch(r"[0-9a-f]{32}", data["id"]) and re.fullmatch(r"[0-9a-f]{64}", data["sha256"]) and len(unb64(data["schluessel"])) == 32 \
            and type(data["groesse"]) is int and data["groesse"] - SEAL in STEPS and type(data["at"]) is int and data["at"] > 0
    except (KeyError, TypeError, ValueError):
        return None
    if not ok:
        return None
    at = min(data["at"], int(received))
    return {**{k: data[k] for k in ("id", "schluessel", "sha256", "groesse")}, "at": at, "bis": at + DAY}


# a playlist dressed up as a video could make ffmpeg open addresses or other files (Michelle 27.12.): only containers, only this file
ONLY_THIS_FILE = ("-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm,avi,mpegts,mpeg,ogg,flv,asf,gif")


def prepare_clip(path, marks=None):
    """A video made ready: at most 30 seconds, 720 lines (1280 the long way), nothing about place, device or time → (bytes, seconds, whether it was cut).
    [marks]: a PNG as large as the video, laid over every picture (4785b820)."""
    import subprocess
    from . import klartext

    def seconds(file):
        told = subprocess.run(["ffprobe", "-v", "error", *ONLY_THIS_FILE, "-show_entries", "format=duration", "-of", "csv=p=0", str(file)], capture_output=True, timeout=60)
        try:
            return float(told.stdout)
        except ValueError:
            raise LiChatError("Dieses Video lässt sich nicht lesen") from None
    try:
        place = klartext.folder(CLIP_MAX * 2)
    except klartext.NoRoom as error:
        raise LiChatError(str(error)) from None
    with place as folder:
        target = os.path.join(folder, "clip.mp4")
        try:
            whole, over = seconds(path), []
            if marks is not None:
                with open(os.path.join(folder, "darauf.png"), "wb") as f:
                    f.write(marks)
                over = ["-protocol_whitelist", "file", "-format_whitelist", "png_pipe", "-i", os.path.join(folder, "darauf.png")]
            for quality in ("24", "30"):
                made = subprocess.run(["ffmpeg", "-v", "error", "-y", *ONLY_THIS_FILE, "-i", str(path), *over, "-t", str(CLIP_S), "-map", "[bild]", "-map", "0:a:0?", "-map_metadata", "-1", "-map_chapters", "-1",
                                       "-filter_complex", ("[0:v:0][1:v:0]overlay=0:0:format=auto," if over else "[0:v:0]") + "scale='if(gte(iw,ih),min(1280,iw),min(720,iw))':'if(gte(iw,ih),min(720,ih),min(1280,ih))':force_original_aspect_ratio=decrease:force_divisible_by=2,fps=fps=30,format=yuv420p[bild]",
                                       "-c:v", "libx264", "-preset", "veryfast", "-crf", quality, "-maxrate", "5M", "-bufsize", "8M", "-c:a", "aac", "-b:a", "128k", "-ac", "2",
                                       "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact", "-movflags", "+faststart", target], capture_output=True, timeout=600)
                if made.returncode:
                    raise LiChatError("Dieses Video lässt sich nicht umrechnen")
                if os.path.getsize(target) <= CLIP_MAX:
                    break
            with open(target, "rb") as f:
                return f.read(), min(seconds(target), CLIP_S), whole > CLIP_S + 0.5
        except FileNotFoundError:
            raise LiChatError(fehlt.FFMPEG) from None
        except (OSError, subprocess.TimeoutExpired):
            raise LiChatError("Dieses Video lässt sich nicht umrechnen") from None


def first_picture(path):
    """Of a clip that was made ready, as PNG."""
    import subprocess
    try:
        made = subprocess.run(["ffmpeg", "-v", "error", *ONLY_THIS_FILE, "-i", str(path), "-frames:v", "1", "-c:v", "png", "-f", "image2pipe", "-"], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        made = None
    if made is None or made.returncode or not made.stdout:
        raise LiChatError("Dieses Video lässt sich nicht lesen")
    return made.stdout


class Status:
    # ------------------------------------------------------------------------------------------ the time

    def _heard_time(self, value):
        if type(value) in (int, float) and 1.6e9 < value < 1e11:
            self._status_clock, self._status_heard = (float(value), running()), True

    def status_now(self):
        """The time of my server. Not heard since the start: never before the last one known."""
        if self._status_clock is None:
            kept = self.profiles.get("status_uhr") or {"zuletzt": 0, "versatz": 0}
            self._status_clock = (max(kept["zuletzt"], time.time() + kept["versatz"]), running())
        return self._status_clock[0] + running() - self._status_clock[1]

    # ------------------------------------------------------------------------------------------ what there is

    @property
    def status_wanted(self):
        return bool(self.profiles.get("status_an", True))

    @property
    def status_shown(self):
        """Whether the app offers it: not at an older server – that would keep the content for thirty days."""
        return self.status_wanted and bool(self.profiles.get("status_server"))

    def my_statuses(self):
        """Mine that are still running, the oldest first: [{"id", "at", "bis", "an", "nicht", "gesehen": {name: when}}]"""
        now = self.status_now()
        return [s for s in self.profiles.get("status_meine") or [] if s["bis"] > now]

    def statuses_of(self, name):
        now = self.status_now()
        return [s for s in (self.profiles.get("status_fremde") or {}).get(name) or [] if s["bis"] > now] if self.status_shown else []

    def status_people_with(self):
        """Whose statuses there are: unseen first, then the newest; nobody muted or blocked."""
        found = [(n, self.statuses_of(n)) for n in self.profiles.get("status_fremde") or {} if n not in self.status_muted and n not in self.blocked]
        return [n for n, all_ in sorted(((n, a) for n, a in found if a), key=lambda e: (all(s.get("gesehen") for s in e[1]), -e[1][-1]["at"]))]

    @property
    def status_muted(self):
        return list(self.profiles.get("status_stumm") or [])

    @property
    def status_deleting(self):
        """How many of mine are deleted here but not yet everywhere."""
        now = self.status_now()
        return sum(1 for d in self.profiles.get("status_loeschen") or [] if d["bis"] > now and d["server"])

    # ------------------------------------------------------------------------------------------ settings

    def set_status_wanted(self, on, keep_mine=False):
        """Off: everything of others goes at once, mine too unless [keep_mine] – on all my devices."""
        with self.lock:
            self.profiles["status_an"] = bool(on)
            if not on:
                self.profiles.pop("status_fremde", None)
            self.save()
        self._tidy_status()
        self._tell_own_devices({"t": "einstellungen", "status_an": bool(on)})
        if not on and not keep_mine:
            self.delete_status([s["id"] for s in self.my_statuses()])

    def mute_status(self, name, on=True):
        """Theirs are neither shown nor fetched; they hear nothing of it."""
        self._status_mute(name, on)
        self._tell_own_devices({"t": "status_stumm", "name": name, "an": bool(on)})

    def _status_mute(self, name, on):
        with self.lock:
            self.profiles["status_stumm"] = sorted(set(self.status_muted) - {name} | ({name} if on else set()))
            self.save()

    @property
    def status_choice(self):
        """Who sees it: {"art": "alle" | "ausser" | "nur", "namen": […]}, or None before the first time."""
        return self.profiles.get("status_auswahl")

    def set_status_choice(self, kind, names=()):
        self._status_choose({"art": kind, "namen": sorted(names)})
        self._tell_own_devices({"t": "status_auswahl", **self.status_choice})

    def _status_choose(self, data):
        names = data.get("namen")
        if data.get("art") in CHOICES and isinstance(names, list) and all(isinstance(n, str) for n in names):
            with self.lock:
                self.profiles["status_auswahl"] = {"art": data["art"], "namen": names}
                self.save()

    # ------------------------------------------------------------------------------------------ who

    def _status_chat(self, name, leaving=False):
        """The conversation of two with them that a status goes through. [leaving]: also with somebody blocked, to take one back."""
        if not leaving and name in self.blocked:
            return None
        for cid, chat in self.visible_chats().items():
            if self.person_of(cid) == name and not chat.get("removed") and cid in self._groups() and not self._guarded(cid) \
                    and (leaving or not chat.get("geloescht") and self.known(cid) and not self._left_behind(cid)):
                return cid
        return None

    def status_people(self):
        """Everybody a status can go to."""
        return [n for n in sorted({self.person_of(c) for c in self.visible_chats()} - {None, self.username}) if self._status_chat(n)]

    def status_audience(self, choice=None):
        choice = choice or self.status_choice or {"art": "alle", "namen": []}
        named = set(choice["namen"])
        return [n for n in self.status_people() if choice["art"] == "alle" or (n in named) == (choice["art"] == "nur")]

    # ------------------------------------------------------------------------------------------ making one

    def publish_status(self, text="", style="", data=None, kind=None, duration=None, choice=None, progress=None, cancelled=None, description=""):
        """One for everybody in [choice] (else the last one chosen). [kind]: „bild“ or „clip“ with its [data]. [description]: what is written on the picture."""
        if self.profiles.get("rueckkehr_offen"):
            raise LiChatError(self.RETURN_LOCKED)      # no status goes out while coming back
        text = str(text).strip()
        if not text and not data:
            raise LiChatError("Leerer Status")
        if len(text) > TEXT_MAX:
            raise LiChatError(f"Der Text ist zu lang (höchstens {TEXT_MAX} Zeichen)")
        if not self.status_shown:
            raise LiChatError("Status ist ausgeschaltet" if not self.status_wanted else NOT_HERE)
        header = {"text": text, "stil": style}
        if data:
            if kind == "bild":
                data = self.prepare_photo(data)[0]
                if words := picture_words(description, TEXT_MAX):
                    header["beschreibung"] = words
            elif kind == "clip":
                if not duration or duration > CLIP_S + 0.5:
                    raise LiChatError(f"Ein Clip darf höchstens {CLIP_S} Sekunden lang sein")
                data = self.clean_media(data, "mp4")
                header["dauer"] = round(min(float(duration), CLIP_S), 1)
            else:
                raise LiChatError("In einen Status passen Text, ein Foto oder ein kurzer Clip")
            if len(data) > CLIP_MAX:
                raise LiChatError("Der Clip ist zu groß (höchstens 25 MB)")
            header.update(art=kind, laenge=len(data))
        people = self.status_audience(choice)
        if not people:
            raise LiChatError("Bei dieser Auswahl sieht niemand deinen Status")
        sealed, key = seal_status(header, data or b"")
        answer = json.loads(self.server.raw("PUT", "/v1/anhaenge?status=1", sealed, progress=progress, cancelled=cancelled))
        if type(answer.get("zeit")) is not int:
            raise LiChatError(NOT_HERE)               # it would stay for thirty days: nobody gets the key
        self._heard_time(answer["zeit"])
        mine = {"id": answer["id"], "schluessel": b64(key), "sha256": hashlib.sha256(sealed).hexdigest(), "groesse": len(sealed),
                "at": answer["zeit"], "bis": answer["zeit"] + DAY, "an": people, "offen": list(people), "nicht": [], "versucht": [], "gesehen": {}, "geraete": True}
        with self.lock:
            self.profiles.setdefault("status_meine", []).append(mine)
            self.save()
            self._keep_status_file(mine["sha256"], sealed)
        self._send_status()
        return mine["id"]

    def delete_status(self, ids):
        """Gone here at once; at the server and with everybody who has the key as soon as they can be reached."""
        with self.lock:
            for mine in [s for s in self.profiles.get("status_meine") or [] if s["id"] in ids]:
                self.profiles["status_meine"].remove(mine)
                have = self._status_have(mine, self._status_unsent(mine["id"]))
                self.profiles.setdefault("status_loeschen", []).append({"id": mine["id"], "bis": mine["bis"], "an": have, "server": True, "geraete": True})
            self.save()
        self._tidy_status()
        self._send_status()

    def _status_unsent(self, status, names=None):
        """Keys that still wait for another server's delivery key do not go out any more. → who has it on none of their devices"""
        gone = set()
        for entry in list(self.profiles.get("ohne_schluessel") or []):
            whose = {self._whose(d) for d in entry["to"]}
            if entry.get("status") == status and (names is None or whose & set(names)):
                self.profiles["ohne_schluessel"].remove(entry)
                gone |= whose if not entry.get("teil") else set()
        return gone

    @staticmethod
    def _status_have(mine, waiting):
        """Who has the key or may have it. Nobody else hears that something is gone – they never knew of it."""
        return [n for n in mine["an"] if n not in mine["nicht"] and n not in waiting and (n not in mine["offen"] or n in mine.get("versucht", []))]

    def _status_block(self, name, tell=False):
        """Blocked: theirs go, and mine go from them – for them it looks like an ordinary deletion."""
        with self.lock:
            (self.profiles.get("status_fremde") or {}).pop(name, None)
            for mine in self.profiles.get("status_meine") or []:
                if name not in mine["an"]:
                    continue
                if name in self._status_have(mine, self._status_unsent(mine["id"], [name])) and tell:
                    self.profiles.setdefault("status_loeschen", []).append({"id": mine["id"], "bis": mine["bis"], "an": [name], "server": False, "geraete": False})
                for key in ("an", "offen", "nicht", "versucht"):
                    mine[key] = [n for n in mine.get(key, []) if n != name]
                mine["gesehen"].pop(name, None)
            self.save()

    # ------------------------------------------------------------------------------------------ on its way

    def _keep_status(self):
        """After each fetch."""
        with self.lock:
            now, kept = self.status_now(), self.profiles.get("status_uhr") or {}
            if (self.profiles.get("status_fremde") or self.profiles.get("status_meine")) \
                    and (not kept or now - kept["zuletzt"] > 600 or abs(now - time.time() - kept["versatz"]) > 60):
                self.profiles["status_uhr"] = {"zuletzt": now, "versatz": now - time.time()}
                self.save()
        self._tidy_status()
        self._send_status()

    def _send_status(self):
        """Whatever is owed: keys, deletions, „gesehen“. What fails stays owed until it is over anyway."""
        with self._status_sending:
            for job in self._status_jobs():
                try:
                    if self._status_job(*job) is False:
                        continue
                except (LiChatError, ValueError, OSError) as error:
                    if not refused(error):
                        if getattr(error, "detail", None):
                            return            # no connection: the others would only wait for it as well
                        continue
                    if job[0] == "schluessel":
                        with self.lock:
                            mine = self._my_status(job[1])
                            if mine and job[2] in mine["offen"]:
                                mine["nicht"].append(job[2])
                self._status_done(*job)

    def _status_jobs(self):
        with self.lock:
            now = self.status_now()
            jobs = []
            for d in self.profiles.get("status_loeschen") or []:
                if d["bis"] > now:
                    jobs += [("weg_server", d["id"], None)] * d["server"] + [("weg_geraete", d["id"], None)] * d["geraete"] + [("weg", d["id"], n) for n in d["an"]]
            for s in self.my_statuses():
                jobs += [("geraete", s["id"], None)] * s["geraete"] + [("schluessel", s["id"], n) for n in s["offen"]]
            for name in list(self.profiles.get("status_fremde") or {}):
                jobs += [("gesehen", s["id"], name) for s in self.statuses_of(name) if s.get("melden")]
            return jobs

    def _my_status(self, status):
        return next((s for s in self.profiles.get("status_meine") or [] if s["id"] == status), None)

    def _status_job(self, what, status, name):
        """False: not now."""
        if what == "weg_server":
            self.server.call("DELETE", f"/v1/anhaenge/{status}")
        elif what == "weg_geraete":
            self._tell_own_devices({"t": "status_eigen_weg", "ids": [status]})
        elif what in ("geraete", "schluessel"):
            with self.lock:
                mine = self._my_status(status)
                if mine is None or what == "schluessel" and name not in mine["offen"]:
                    return False                  # deleted meanwhile, or somebody else was faster
                told = {k: mine[k] for k in ("id", "schluessel", "sha256", "groesse", "at")}
                people = list(mine["an"])
            if what == "geraete":
                self._tell_own_devices({"t": "status_eigen", **told, "an": people})
                return True
            cid = self._status_chat(name)
            if cid is None:
                with self.lock:
                    if name in mine["offen"]:
                        mine["nicht"].append(name)             # known here: nothing about them that they alone know
            else:
                with self.lock:
                    if name not in mine.setdefault("versucht", []):
                        mine["versucht"].append(name)              # from here on they may have it, whatever the answer
                        self.save()
                self._group_message(cid, {"t": "status", **told}, status=status)
        else:
            cid = self._status_chat(name, leaving=what == "weg")
            if cid is None:
                return False
            if what == "weg":
                self._group_message(cid, {"t": "status_weg", "ids": [status]})
            elif self.receipts_for(cid):
                self._group_message(cid, {"t": "status_gesehen", "id": status})
        return True

    def _status_done(self, what, status, name):
        with self.lock:
            if what.startswith("weg"):
                for d in self.profiles.get("status_loeschen") or []:
                    if d["id"] == status:
                        if name:
                            d["an"] = [n for n in d["an"] if n != name]
                        else:
                            d[what[4:]] = False
                self.profiles["status_loeschen"] = [d for d in self.profiles.get("status_loeschen") or [] if d["an"] or d["server"] or d["geraete"]]
            elif what == "gesehen":
                for s in (self.profiles.get("status_fremde") or {}).get(name) or []:
                    if s["id"] == status:
                        s.pop("melden", None)
            else:
                mine = self._my_status(status)
                if mine and name:
                    mine["offen"] = [n for n in mine["offen"] if n != name]
                elif mine:
                    mine["geraete"] = False
            self.save()

    # ------------------------------------------------------------------------------------------ what arrives

    def _heard_status(self, cid, sender, data):
        """From a conversation (under the lock). My own packets come back to my other devices this way: dropped."""
        kind = data["t"]
        if sender == self.username:
            return []
        if kind == "status_gesehen":
            mine = self._my_status(data.get("id"))
            if mine is None or sender not in mine["an"] or sender in mine["gesehen"] or not self.receipts_for(cid):
                return []
            mine["gesehen"][sender] = int(self.status_now())
            return self._status_news()
        if not self.status_wanted:
            return []
        theirs = self.profiles.setdefault("status_fremde", {})
        if kind == "status_weg":
            ids = data.get("ids")
            ids = [i for i in ids[:60] if isinstance(i, str) and re.fullmatch(r"[0-9a-f]{32}", i)] if isinstance(ids, list) else []
            gone = self.profiles.setdefault("status_weg", {}).setdefault(sender, {})
            gone.update({i: int(self.status_now()) for i in ids})
            for old in list(gone)[:-REMEMBER]:
                gone.pop(old)
            theirs[sender] = [s for s in theirs.get(sender) or [] if s["id"] not in ids]
            return self._status_news()
        if self.person_of(cid) != sender or sender in self.blocked or not self.known(cid):
            return []
        now = self.status_now()
        info = announced(data, min(self._arrived or now, now))
        listed = self.statuses_of(sender) if self.status_shown else [s for s in theirs.get(sender) or [] if s["bis"] > now]
        if info is None or info["bis"] <= now or info["id"] in (self.profiles.get("status_weg") or {}).get(sender, {}) \
                or any(s["id"] == info["id"] for s in listed) or len(listed) >= OPEN_EACH:
            return []
        if "@" in sender:
            info["ort"] = sender.partition("@")[2]            # never what the message says: only their own server
        theirs[sender] = sorted(listed + [info], key=lambda s: s["at"])
        return self._status_news()

    def _own_status(self, data):
        """From one of my devices, in our own group (under the lock)."""
        kind, name = data["t"], data.get("name")
        if kind == "status_auswahl":
            self._status_choose(data)
        elif kind == "status_stumm" and isinstance(name, str):
            self._status_mute(name, bool(data.get("an")))
        elif kind == "status_gesehen":
            for s in (self.profiles.get("status_fremde") or {}).get(str(data.get("von"))) or []:
                if s["id"] == data.get("id"):
                    s["gesehen"] = True
        elif kind == "status_eigen":
            now = self.status_now()
            info, people = announced(data, min(self._arrived or now, now)), data.get("an")
            if info and info["bis"] > now and not self._my_status(info["id"]) and info["id"] not in (self.profiles.get("status_weg") or {}).get(self.username, {}) \
                    and isinstance(people, list) and all(isinstance(n, str) for n in people):
                self.profiles.setdefault("status_meine", []).append({**info, "an": [n for n in people if n not in self.blocked], "offen": [], "nicht": [], "versucht": [], "gesehen": {}, "geraete": False})
        elif kind == "status_eigen_weg" and isinstance(data.get("ids"), list):
            for status in [i for i in data["ids"] if isinstance(i, str)]:
                self.profiles.setdefault("status_weg", {}).setdefault(self.username, {})[status] = int(self.status_now())
                self.profiles["status_meine"] = [s for s in self.profiles.get("status_meine") or [] if s["id"] != status]
                self._status_unsent(status)
        return self._status_news()

    @staticmethod
    def _status_news():
        return [{"chat": None, "settings": True, "status": True}]          # looked at again, never announced

    # ------------------------------------------------------------------------------------------ looking at one

    def _status_path(self, sha256):
        return self.folder / "status" / sha256

    def _keep_status_file(self, sha256, sealed):
        self._status_path(sha256).parent.mkdir(exist_ok=True, mode=0o700)
        write_private(self._status_path(sha256), sealed)

    def _status_info(self, name, status):
        listed = self.my_statuses() if name == self.username else self.statuses_of(name)
        return next((s for s in listed if s["id"] == status), None)

    def open_status(self, name, status):
        """What is inside (read_status) – from here or fetched. Nobody is told; that is seen_status, once it is really shown."""
        info = self._status_info(name, status)
        if info is None:
            raise LiChatError(GONE)
        path = self._status_path(info["sha256"])
        try:
            sealed = path.read_bytes()
        except FileNotFoundError:
            try:
                sealed = self.server.raw("GET", self._kept_at(info), most=info["groesse"])
            except LiChatError as error:
                if error.status not in (404, 410):
                    raise
                if name != self.username:
                    with self.lock:
                        listed = (self.profiles.get("status_fremde") or {}).get(name) or []
                        listed[:] = [s for s in listed if s["id"] != status]
                        self.save()
                raise LiChatError(GONE) from None
            content = read_status(sealed, info)
            with self.lock:
                if self._status_info(name, status) is None:
                    raise LiChatError(GONE)                  # deleted or over while it came
                self._keep_status_file(info["sha256"], sealed)
            return content
        return read_status(sealed, info)

    def load_next_status(self, name, status):
        """The one behind it, of the same person only – so it is there when it is wanted."""
        listed = [s["id"] for s in self.statuses_of(name)]
        behind = listed[listed.index(status) + 1:] if status in listed else []
        if behind and name not in self.status_muted:
            self.open_status(name, behind[0])

    def seen_status(self, name, status):
        """Shown to me. The author hears of it only if both of us have read receipts on."""
        with self.lock:
            info = self._status_info(name, status)
            if name == self.username or info is None or info.get("gesehen"):
                return
            cid = self._status_chat(name)
            info["gesehen"] = True
            if cid and self.receipts_for(cid):
                info["melden"] = True
            self.save()
        self._tell_own_devices({"t": "status_gesehen", "von": name, "id": status})
        self._send_status()

    def answer_status(self, name, status, text, changed=None):
        """An ordinary message with „Status“ as its quote – older apps show that too."""
        cid = self._status_chat(name)
        if cid is None or self._status_info(name, status) is None:
            raise LiChatError(GONE)
        return self.send(cid, text, quote={"from": name, "text": "Status", "gruppe": "Status"}, changed=changed)

    # ------------------------------------------------------------------------------------------ when it is over

    def _tidy_status(self):
        """What is over goes, with everything that belonged to it – also right at the start, before anything is shown. As long as the
        server has not said the time since then, that is a guess: enough to drop the content, not to forget what is still to be deleted."""
        with self.lock:
            now, before = self.status_now(), json.dumps([self.profiles.get(k) for k in STAYS_HERE])
            sure, running_ = self._status_heard, [s for s in self.profiles.get("status_meine") or [] if s["bis"] > now]
            for mine in [s for s in self.profiles.get("status_meine") or [] if sure and s["bis"] <= now]:
                self.profiles["status_meine"].remove(mine)
                self._status_unsent(mine["id"])
            theirs = self.profiles.get("status_fremde") or {}
            for name in list(theirs):
                theirs[name] = [s for s in theirs[name] if s["bis"] > now]
                if not theirs[name]:
                    theirs.pop(name)
            if sure and self.profiles.get("status_loeschen"):
                self.profiles["status_loeschen"] = [d for d in self.profiles["status_loeschen"] if d["bis"] > now]
            gone = self.profiles.get("status_weg") or {}
            for name in list(gone) if sure else ():
                gone[name] = {i: at for i, at in gone[name].items() if at > now - REMEMBER_S}
                if not gone[name]:
                    gone.pop(name)
            if json.dumps([self.profiles.get(k) for k in STAYS_HERE]) != before:
                self.save()
            wanted = {s["sha256"] for s in running_} | {s["sha256"] for all_ in theirs.values() for s in all_}
            folder = self.folder / "status"
            for path in folder.iterdir() if folder.is_dir() else ():
                if path.name not in wanted:
                    path.unlink(missing_ok=True)

