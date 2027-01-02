"""The Fediverse (a18c028c, docs/FEDIVERSE-SCHNITTSTELLE.md) – a part of Account (account.py); the twin of Fediverse.kt.

These conversations are NOT end-to-end encrypted, and nothing here ever goes over from one net to the other:
  * a conversation belongs to one net for good; is_fedi(cid) is the only place that decides
  * what an MLS group is needed for is refused here (only_lichat), not just missing in the window
  * a person is (adresse, wer), never the cid: two of my devices may have different ones for the same conversation
  * what came in is somebody else's text: every field is checked, whatever does not fit is dropped without a word
"""

import functools
import hashlib
import json
import re
import secrets
import threading
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .account import LiChatError, b64, cleaned, lichat_core, refused, unb64
from .anfragen import shown_name

NET = "fediverse"
AAD = b"LiChat-Fediverse-1"
SEALED_KEY = 1072
SIZES = {1024 << (2 * n) for n in range(5)}      # 1, 4, 16, 64, 256 KiB
TEXT_MAX, TEXT_IN_MAX = 5000, 20_000
HINT_MAX, ALT_MAX, URL_MAX, ID_MAX, LINKS_MAX = 200, 1500, 2000, 500, 16
REQUESTS_MAX, REQUEST_MESSAGES = 50, 20
EARLY_MAX, OWED_MAX, EDITS_KEPT = 200, 500, 20
RESEND_S = 86400
ADDRESS = re.compile(r"[a-z0-9_](?:[a-z0-9_.-]{0,62}[a-z0-9_])?@(?=.{3,253}$)[a-z0-9-]+(?:\.[a-z0-9-]+)+")
MID = re.compile(r"[0-9a-f]{16}")
OWN = ("fedi_an", "fedi_gesendet", "fedi_gespraech", "fedi_gelesen")
HERE = ("fedi", "fedi_server", "fedi_schluessel", "fedi_offen", "fedi_frueh_stand", "fedi_frueh_geaendert")     # never to a new device

ONLY_LICHAT = "Das gibt es nur in LiChat, nicht im Fediverse."
OTHER_ACCOUNT = "Hinter dieser Adresse steht jetzt ein anderer Account."
ACCOUNT_GONE = "Diesen Account gibt es nicht mehr."
REFERS = ("antwort_auf", "antwort_mid")      # at most one of them: their message or mine

REASONS = {
    "bruecke_aus": "Dein Server ist nicht mit dem Fediverse verbunden.",
    "nicht_an": "Das Fediverse ist bei dir ausgeschaltet.",
    "ungueltig": "Das ist keine Fediverse-Adresse. Sie sieht so aus: max@b.example",
    "eigener_server": "Diese Person ist auf deinem eigenen Server. Schreib ihr mit LiChat.",
    "unbekannt": "Diese Person gibt es dort nicht.",
    "server_gesperrt": "Dein Server lässt keine Verbindung zu diesem Server zu.",
    "selbst_gesperrt": "Du hast diese Person oder ihren Server blockiert.",
    "nicht_erreichbar": "Der andere Server ist nicht erreichbar.",
    "unverstaendlich": "Der andere Server hat unverständlich geantwortet.",
    "neues_konto": OTHER_ACCOUNT,
    "zu_lang": f"Fediverse-Nachrichten dürfen höchstens {TEXT_MAX} Zeichen lang sein.",
    "zu_viele": "Das waren gerade sehr viele. LiChat wartet einen Moment.",
    "abgelehnt": "Der andere Server hat die Nachricht abgelehnt.",
    "neustart": "Dein Server wurde neu gestartet, bevor die Nachricht ankam.",
    "abgeschaltet": "Das Fediverse wurde ausgeschaltet, bevor die Nachricht ankam.",
}

# What an MLS group is needed for, or what the Fediverse does not have (section 7). The name of the first argument(s) that are a cid.
NOT_THERE = ("add", "take_in_again", "rename", "set_group_picture", "leave", "send", "send_poll", "choose", "send_vote", "end_poll",
             "send_planned_now", "react", "edit", "unsend", "forward", "pin_message", "star", "retry", "sound_open", "sound_again",
             "sound_send", "morse_note", "remove", "send_attachment", "send_sticker", "set_draft_photos", "set_receipts_for", "set_protected",
             "open_once", "report_screenshot", "mark_listened", "_group_message", "_encrypted")


def is_fedi_id(cid):
    return isinstance(cid, str) and cid.startswith("fedi:")


def only_lichat(cls):
    """Class decorator: the functions in NOT_THERE refuse a Fediverse conversation before they change anything."""
    def guarded(function):
        @functools.wraps(function)
        def call(self, cid, *args, **kwargs):
            if any(is_fedi_id(x) for x in (cid, *args, *kwargs.values())):       # forward has two of them
                raise LiChatError(ONLY_LICHAT)
            return function(self, cid, *args, **kwargs)
        return call
    for name in NOT_THERE:
        setattr(cls, name, guarded(getattr(cls, name)))
    return cls


def why(reason):
    return REASONS.get(reason, "Die Nachricht ließ sich nicht zustellen.")


def typed_address(text):
    """„ @Max@B.example “ → „max@b.example“, or None."""
    text = str(text).strip().lower()
    text = text[1:] if text.startswith("@") else text
    return text if ADDRESS.fullmatch(text) else None


def mid_of(who, there):
    """The mid of something received: the same on all my devices."""
    return hashlib.sha256(f"{who}\n{there}".encode()).hexdigest()[:16]


def _web(value, limit):
    """An https address without anything that could look like something else."""
    return isinstance(value, str) and len(value) <= limit and re.fullmatch(r"https://[^\s/@\\]+(?:/\S*)?", value) is not None and value.isprintable()


def _person(data):
    if not (isinstance(data["adresse"], str) and ADDRESS.fullmatch(data["adresse"]) and _web(data["wer"], ID_MAX)):
        raise ValueError("Person")
    return data["adresse"], data["wer"]


def _content(data):
    """What a message says: {"text", "hinweis"?, "anhaenge"?, "gekuerzt"?}"""
    if not isinstance(data["text"], str):
        raise ValueError("Text")
    said = {"text": data["text"][:TEXT_IN_MAX]}
    if data.get("gekuerzt") is True or len(data["text"]) > TEXT_IN_MAX:
        said["gekuerzt"] = True
    hint = data.get("hinweis")
    if isinstance(hint, str) and hint.strip():
        said["hinweis"] = " ".join("".join(c if c.isprintable() else " " for c in hint).split())[:HINT_MAX] or "Inhaltswarnung"
    links = [{"art": a["art"] if a.get("art") in ("bild", "video", "ton") else "datei", "url": a["url"],
              "alt": a["alt"][:ALT_MAX] if isinstance(a.get("alt"), str) else ""}
             for a in (data.get("anhaenge") if isinstance(data.get("anhaenge"), list) else [])[:LINKS_MAX]
             if isinstance(a, dict) and _web(a.get("url"), URL_MAX)]
    if links:
        said["anhaenge"] = links
    return said


def _time(value):
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < 1 << 33:
        raise ValueError("Zeit")
    return value


def server_of(link):
    """Where a link leads, to be shown with it."""
    return link["url"].split("/")[2]


class Fediverse:
    _fedi_checked = False                 # asked once after the start, and again when another device of mine says so

    def is_fedi(self, cid):
        """Does this conversation belong to the Fediverse? By its id and its field: both are set together and never change."""
        return is_fedi_id(cid) and (self.chats.get(cid) or {}).get("netz") == NET

    @property
    def fedi_possible(self):
        """My server has the bridge."""
        return bool(self.profiles.get("fedi_server"))

    @property
    def fedi(self):
        """My state as the server said last: {"an", "pause", "adresse", "name", "geraet", "gesperrt"}. pause: off, but my server keeps the profile."""
        return self.profiles.get("fedi") or {"an": False}

    @property
    def fedi_blocked(self):
        return [a for a in self.fedi.get("gesperrt") or [] if isinstance(a, str)]

    def fedi_ready(self):
        return self.fedi_possible and bool(self.fedi.get("an")) and bool(self.fedi.get("geraet"))

    def _fedi_chats(self):
        return [(cid, chat) for cid, chat in self.chats.items() if self.is_fedi(cid)]

    def _fedi_call(self, method, path, body=None):
        try:
            return self.server.call(method, "/v1/fediverse" + path, body)
        except LiChatError as error:
            if error.grund:
                said = LiChatError(why(error.grund), status=error.status)
                said.grund, said.warten = error.grund, error.warten
                raise said from None
            raise

    def _fedi_heard(self, answer):
        with self.lock:
            before = self.profiles.get("fedi")
            self.profiles["fedi"] = {"an": answer.get("an") is True, "pause": answer.get("pause") is True, "adresse": str(answer.get("adresse") or ""), "name": shown_name(answer.get("name") or ""),
                                     "geraet": answer.get("geraet") is True, "gesperrt": [a for a in answer.get("gesperrt") or [] if isinstance(a, str)]}
            if self.profiles["fedi"] != before:
                self._aside.append({"chat": None, "settings": True})       # the window looks anew
            self.save()
        return self.fedi

    def _fedi_key(self):
        """This device's own key, made once and kept: something may still be waiting for it."""
        with self.lock:
            if not self.profiles.get("fedi_schluessel"):
                private, public = lichat_core.anfrage_schluessel()
                self.profiles["fedi_schluessel"] = {"privat": b64(bytes(private)), "oeffentlich": b64(bytes(public))}
                self.save()                   # before the server hears of it
            return self.profiles["fedi_schluessel"]["oeffentlich"]

    # ------------------------------------------------------------------------------------------ on and off

    def fedi_on(self, name):
        """Switches it on, or changes the name everybody can see."""
        name = shown_name(name)
        if not name:
            raise LiChatError("Gib einen Namen ein. Er wird öffentlich.")
        was = bool(self.fedi.get("an"))
        self._fedi_heard(self._fedi_call("PUT", "", {"name": name, "schluessel": self._fedi_key()}))
        self._fedi_checked = True
        if not was:
            self._fedi_tell({"t": "fedi_an", "an": True})
        return self.fedi

    def fedi_off(self):
        """A pause: nobody finds me there, nothing comes in. On again, whoever knew me still reaches me."""
        self._fedi_leave("")

    def fedi_delete(self):
        """For good: the other servers are asked to delete my profile, and mostly never take this address again."""
        self._fedi_leave("/profil")

    def _fedi_leave(self, path):
        self._fedi_heard(self._fedi_call("DELETE", path))
        self._fedi_tell({"t": "fedi_an", "an": False})

    def _keep_fedi(self):
        """After each fetch: this device signs itself up once the bridge is on, what is owed goes out."""
        if self.fedi_possible and not self._fedi_checked:
            try:
                state = self._fedi_call("GET", "")
                if state.get("an") and not state.get("geraet"):
                    state = self._fedi_call("PUT", "/geraet", {"schluessel": self._fedi_key()})
                self._fedi_heard(state)
            except LiChatError as error:
                if not refused(error):
                    raise
                if error.grund in ("bruecke_aus", "nicht_an"):
                    self._fedi_heard({"an": False})
            self._fedi_checked = True
        self._fedi_tell_out()
        now = time.time()
        with self.lock:
            due = any(m.get("warten_bis") and m["warten_bis"] <= now for _, chat in self._fedi_chats() for m in chat["messages"])
        if due:
            self.fedi_resend()

    def fedi_block(self, whom, on=True, who=None):
        """[whom]: „max@b.example“, or „b.example“ for everybody there; [who]: their account, so another name does not help. They are not told."""
        whom = str(whom).strip().lower().lstrip("@")
        self._fedi_heard(self._fedi_call("POST", "/sperren", {"adresse": whom, "an": bool(on), **({"wer": who} if who and "@" in whom else {})}))
        if on:
            with self.lock:
                gone = [(c, chat) for c, chat in self._fedi_chats() if chat.get("anfrage") and self._fedi_is_blocked(chat["adresse"], chat["wer"])]
            for cid, _ in gone:
                self.fedi_decline(cid)

    def _fedi_is_blocked(self, address, who):
        """The person, or a server: the one in the address and the one the account is on can be two (max@example.org on social.example.org)."""
        hosts = {address.partition("@")[2], who.split("/")[2].partition(":")[0].lower()}
        return any(b == address or "@" not in b and any(h == b or h.endswith("." + b) for h in hosts) for b in self.fedi_blocked)

    # ------------------------------------------------------------------------------------------ people and conversations

    def fedi_find(self, address, who):
        """The cid of the conversation with this person, or None. Never by the address alone."""
        return next((cid for cid, chat in self._fedi_chats() if chat["adresse"] == address and chat["wer"] == who), None)

    def fedi_search(self, typed):
        """→ {"adresse", "wer", "name"} of the person behind an address. Their server learns that somebody here asks, not who."""
        address = typed_address(typed)
        if not address:
            raise LiChatError(REASONS["ungueltig"])
        answer = self._fedi_call("POST", "/suchen", {"adresse": address})
        try:
            address, who = _person(answer)
        except (KeyError, ValueError):
            raise LiChatError(REASONS["unverstaendlich"]) from None
        return {"adresse": address, "wer": who, "name": shown_name(answer.get("name") or "")}

    def fedi_start(self, person):
        """The conversation with somebody fedi_search found; a request of theirs is accepted by that."""
        address, who = _person(person)
        with self.lock:
            cid = self._fedi_open(address, who, person.get("name"))
            asked = self.chats[cid].pop("anfrage", None)
            self.save()
        if asked:
            self._fedi_say(cid, "angenommen")
        return cid

    def _fedi_open(self, address, who, name):
        """The conversation with this person, made if there is none (under the lock). Whoever was behind the address before is not."""
        cid = self.fedi_find(address, who)
        if cid is None:
            for _, chat in self._fedi_chats():
                if chat["adresse"] == address and not chat.get("weg"):
                    self._fedi_over(chat, OTHER_ACCOUNT)
            cid = "fedi:" + address
            if cid in self.chats:
                cid += "#" + hashlib.sha256(who.encode()).hexdigest()[:8]
            self.chats[cid] = {"netz": NET, "adresse": address, "wer": who, "title": "", "roster": {}, "removed": NET, "messages": [],
                               "gelesen_mid": "", "gelesen_hier": ""}         # nothing read yet: the first message counts as unread
        chat = self.chats[cid]
        if chat.get("geloescht"):               # as in LiChat: what was there stays in „Zuletzt gelöscht“
            for m in chat["messages"]:
                m.setdefault("geloescht", chat["geloescht"] if chat["geloescht"] > 1 else int(time.time()))
            chat.pop("geloescht")
        chat["title"] = shown_name(name or "") or chat["title"]
        return cid

    def _fedi_over(self, chat, line):
        chat["weg"] = True
        self._system(chat, line)

    @property
    def fedi_requests(self):
        """Who wrote to me for the first time, the newest first: the cids. Name and whole address are shown, no text."""
        asked = [(chat["messages"][-1]["at"] if chat["messages"] else 0, cid) for cid, chat in self._fedi_chats()
                 if chat.get("anfrage") and not chat.get("geloescht")]
        return [cid for _, cid in sorted(asked, reverse=True)]

    def fedi_accept(self, cid):
        with self.lock:
            self.chats[cid].pop("anfrage", None)
            self.save()
        self._fedi_say(cid, "angenommen")

    def fedi_decline(self, cid):
        """The request goes, with everything in it. They hear nothing."""
        with self.lock:
            chat = self.chats.get(cid)
            if not self.is_fedi(cid) or not chat.get("anfrage"):
                return
            del self.chats[cid]
            self.save()
        self._fedi_say(None, "abgelehnt", chat)

    def _fedi_say(self, cid, state, chat=None):
        chat = chat or self.chats[cid]
        self._fedi_tell({"t": "fedi_gespraech", "adresse": chat["adresse"], "wer": chat["wer"], "stand": state})

    # ------------------------------------------------------------------------------------------ writing

    def fedi_can_write(self, cid):
        chat = self.chats.get(cid) or {}
        return self.is_fedi(cid) and self.fedi_ready() and not (chat.get("weg") or chat.get("anfrage") or self._fedi_is_blocked(chat["adresse"], chat["wer"]))

    def fedi_send(self, cid, text, changed=None, begun=None):
        """Into the Fediverse, readable by the servers. Never called for a LiChat conversation: it refuses one."""
        text = str(text).strip()
        if not self.is_fedi(cid):
            raise LiChatError("Das ist kein Fediverse-Gespräch.")
        if not text:
            raise LiChatError("Leere Nachricht")
        if len(text) > TEXT_MAX:
            raise LiChatError(REASONS["zu_lang"])
        with self.lock:
            chat = self.chats[cid]
            if not self.fedi_can_write(cid):
                raise LiChatError(OTHER_ACCOUNT if chat.get("weg") else "Nimm zuerst die Anfrage an." if chat.get("anfrage")
                                  else REASONS["selbst_gesperrt"] if self._fedi_is_blocked(chat["adresse"], chat["wer"]) else REASONS["nicht_an"])
            message = {"mid": secrets.token_hex(8), "from": self.username, "at": int(time.time()), "text": text, "netz": NET, "status": "wartet"}
            chat["messages"].append(message)
            self._draft_sent(cid, text, begun)
            self.save()
        if changed:
            changed()
        return self._fedi_post(cid, message["mid"])

    def _fedi_before(self, chat):
        """What a new message refers to: the last one in time, theirs or mine – without it each is a conversation of its own over
        there. Not what is called back, and of mine only what went out. Settled when it leaves: what waited for a connection counts
        from then on (raus_um), theirs from when it came in (da_um): their clock is not mine, or the thread forks over there."""
        def counts(m):
            if m.get("system") or m.get("zurueckgerufen"):
                return False
            return m.get("status") in ("gesendet", "zugestellt") if m.get("from") == self.username else bool(m.get("fedi_id"))
        last = max(((m.get("da_um") or max(m["at"], m.get("raus_um", 0)), n) for n, m in enumerate(chat["messages"]) if counts(m)), default=None)
        if last is None:
            return {}
        last = chat["messages"][last[1]]
        return {"antwort_mid": last["mid"]} if last["from"] == self.username else {"antwort_auf": last["fedi_id"]}

    def _fedi_post(self, cid, mid):
        """One message to my server; the same mid twice is sent once. → the message as it stands now."""
        with self.lock:
            message, chat = self._mine(cid, mid), self.chats[cid]
            for field in REFERS:
                message.pop(field, None)
            message.update(self._fedi_before(chat))
            body = {"adresse": chat["adresse"], "wer": chat["wer"], "id": mid, "text": message["text"]}
            body.update({k: message[k] for k in REFERS if message.get(k)})
        try:
            self._fedi_call("POST", "/senden", body)
        except LiChatError as error:
            with self.lock:
                message = self.find_message(cid, mid)
                if message is not None and message.get("status") == "wartet":       # its note may have been quicker
                    message["status"] = "fehler"
                    message.pop("warten_bis", None)
                    if error.grund == "zu_viele":
                        message["warten_bis"] = int(time.time()) + error.warten
                    elif error.grund:
                        message["gescheitert"] = error.grund
                    if error.grund == "neues_konto" and not self.chats[cid].get("weg"):
                        self._fedi_over(self.chats[cid], OTHER_ACCOUNT)
                    self.save()
            if error.grund in ("nicht_an", "bruecke_aus"):
                self._fedi_checked = False
            raise
        except Exception:
            with self.lock:
                message = self.find_message(cid, mid)
                if message is not None and message.get("status") == "wartet":
                    message["status"] = "fehler"
                    self.save()
            raise
        with self.lock:
            message = self.find_message(cid, mid)
            if message is None:
                return None
            if message.get("status") == "wartet":
                message.update({"status": "gesendet", "status_um": int(time.time())})
            message.pop("warten_bis", None)
            if int(time.time()) > message["at"]:
                message["raus_um"] = int(time.time())
            self._fedi_owe_sent(cid, message)
            self.save()
        self._fedi_tell_out()
        return message

    def fedi_retry(self, cid, mid, changed=None):
        """„Erneut senden“. What the bridge had given up goes out as a new message; what never got to my server keeps its mid."""
        with self.lock:
            message, chat = self._mine(cid, mid), self.chats[cid]
            if message.get("status") != "fehler" or not self._may_leave(cid, message):
                return None
            if not self.fedi_can_write(cid):
                raise LiChatError(OTHER_ACCOUNT if chat.get("weg") else REASONS["nicht_an"])
            if message.pop("gescheitert", None):
                new = secrets.token_hex(8)
                if chat.get("gelesen_mid") == mid:
                    chat["gelesen_mid"] = new
                message.update({"mid": new, "at": int(time.time())})
                if message.pop("fedi_gesagt", None) or not message.get("ersetzt"):
                    message["ersetzt"] = mid           # the one my other devices know (a new one from the history); in vain once more: it stays
                chat["messages"].remove(message)
                chat["messages"].append(message)
            message["status"] = "wartet"
            message.pop("warten_bis", None)
            self.save()
            mid = message["mid"]
        if changed:
            changed()
        return self._fedi_post(cid, mid)

    def _fedi_failed(self, now):
        """What goes out again by itself: only what never got to my server. What failed over there waits for the person."""
        with self.lock:
            return sorted(((m["at"], cid, m["mid"]) for cid, chat in self._fedi_chats() if self.fedi_can_write(cid) for m in chat["messages"]
                          if m.get("status") == "fehler" and not m.get("gescheitert") and self._may_leave(cid, m)
                          and m.get("warten_bis", 0) <= now and now - m["at"] <= RESEND_S))

    def fedi_resend(self, now=None, changed=None):
        sent = 0
        for _, cid, mid in self._fedi_failed(int(time.time()) if now is None else now):
            try:
                sent += self.fedi_retry(cid, mid, changed) is not None
            except LiChatError as error:
                if not error.grund or error.grund == "zu_viele":
                    break                       # no connection, or enough for now: the others would only say the same
        return sent

    # ------------------------------------------------------------------------------------------ my other devices

    def _fedi_owe_sent(self, cid, message):
        """My other devices get what I wrote, once it is out (under the lock)."""
        if message.get("fedi_gesagt"):
            return
        chat = self.chats[cid]
        message["fedi_gesagt"] = True
        self._fedi_owe({"t": "fedi_gesendet", "adresse": chat["adresse"], "wer": chat["wer"], "name": chat["title"], "mid": message["mid"],
                        "at": message["at"], "text": message["text"], **{k: message[k] for k in REFERS if message.get(k)},
                        **({"ersetzt": message.pop("ersetzt")} if message.get("ersetzt") else {})})

    def _fedi_owe(self, payload):
        if self.own_group_id():
            owed = self.profiles.get("fedi_offen") or []
            if payload["t"] == "fedi_gelesen":        # only the last one counts
                owed = [p for p in owed if (p["t"], p.get("adresse"), p.get("wer")) != ("fedi_gelesen", payload["adresse"], payload["wer"])]
            self.profiles["fedi_offen"] = [*owed, payload][-OWED_MAX:]

    def _fedi_tell(self, payload):
        with self.lock:
            self._fedi_owe(payload)
            self.save()
        self._fedi_tell_out()

    def _fedi_tell_out(self):
        """In their order; what does not get out stays for the next fetch."""
        if not self.profiles.get("fedi_offen") or not self._fedi_telling.acquire(blocking=False):
            return
        try:
            while True:
                with self.lock:
                    owed = self.profiles.get("fedi_offen") or []
                if not owed:
                    return
                try:
                    self._tell_own_devices(owed[0])
                except LiChatError:
                    return
                with self.lock:
                    rest = self.profiles.get("fedi_offen") or []
                    if owed[0] in rest:
                        rest.remove(owed[0])
                    self.profiles["fedi_offen"] = rest
                    self.save()
        finally:
            self._fedi_telling.release()

    def _own_fedi(self, data):
        """From another device of mine (account.py, _take; under the lock)."""
        kind = data["t"]
        if kind == "fedi_an":
            self._fedi_checked = False
            if data.get("an") is False:
                self.profiles["fedi"] = {"an": False}
            return [{"chat": None, "settings": True}]
        address, who = _person(data)
        if kind == "fedi_gesendet":
            if not (MID.fullmatch(str(data["mid"])) and isinstance(data["text"], str)):
                return []
            cid = self.fedi_find(address, who)
            if cid and self.find_message(cid, data["mid"]):
                return []
            message = {"mid": data["mid"], "from": self.username, "at": _time(data["at"]), "text": data["text"][:TEXT_IN_MAX], "netz": NET,
                       "status": "gesendet", "fedi_gesagt": True}
            if isinstance(data.get("antwort_auf"), str):
                message["antwort_auf"] = data["antwort_auf"][:ID_MAX]
            elif MID.fullmatch(str(data.get("antwort_mid"))):
                message["antwort_mid"] = data["antwort_mid"]
            cid = self._fedi_open(address, who, data.get("name"))
            chat = self.chats[cid]
            chat.pop("anfrage", None)                  # I wrote to them
            old = self.find_message(cid, data["ersetzt"]) if MID.fullmatch(str(data.get("ersetzt"))) else None
            if old is not None and old.get("from") == self.username and old.get("status") != "zugestellt":
                chat["messages"].remove(old)           # „Erneut senden“ there: this is the same one again
                if chat.get("gelesen_mid") == old["mid"]:
                    chat["gelesen_mid"] = message["mid"]
            chat["messages"].append(message)
            early = self.profiles.get("fedi_frueh_stand") or []
            for note in [n for n in early if n["id"] == message["mid"]]:
                self._fedi_state(message, note)
            self.profiles["fedi_frueh_stand"] = [n for n in early if n["id"] != message["mid"]]
            return [{"chat": cid, "from": self.username, "text": message["text"], "at": message["at"]}]
        cid = self.fedi_find(address, who)
        if cid is None:
            return []
        if kind == "fedi_gespraech":
            if data.get("stand") == "angenommen":
                self.chats[cid].pop("anfrage", None)
            elif data.get("stand") == "abgelehnt" and self.chats[cid].get("anfrage"):
                del self.chats[cid]
            elif data.get("stand") == "geloescht" and not self.chats[cid].get("geloescht"):
                self.chats[cid]["geloescht"] = int(time.time())
        elif kind == "fedi_gelesen" and MID.fullmatch(str(data["mid"])):
            self.chats[cid]["gelesen_mid"] = data["mid"]
            self.chats[cid].pop("gelesen_hier", None)
            self._read_index(self.chats[cid])
        return [{"chat": None, "settings": True}]

    # ------------------------------------------------------------------------------------------ the mailbox

    def _fedi_packet(self, blob):
        """One entry „art: fediverse“ → news. Never raises: what cannot be opened or does not fit is dropped (section 4)."""
        try:
            key = self.profiles.get("fedi_schluessel")
            if not key or len(blob) - SEALED_KEY - 28 not in SIZES:
                return []
            secret = bytes(lichat_core.anfrage_oeffnen(unb64(key["privat"]), "fediverse/" + self.device_id, blob[:SEALED_KEY]))
            nonce, sealed = blob[SEALED_KEY:SEALED_KEY + 12], blob[SEALED_KEY + 12:]
            plain = AESGCM(secret).decrypt(nonce, sealed, AAD)
            size = int.from_bytes(plain[:4], "big")
            if size > len(plain) - 4:
                return []
            data = cleaned(json.loads(plain[4:4 + size]))
        except Exception:
            return []
        return self._fedi_take(data)

    def _fedi_take(self, data):
        """What stood in it (shared/fediverse/faelle.json)."""
        try:
            take = {"nachricht": self._fedi_message, "geaendert": self._fedi_changed, "geloescht": self._fedi_deleted,
                    "konto_weg": self._fedi_gone, "zustellung": self._fedi_note}.get(data.get("t"))
            return take(data) if take else []
        except Exception:             # whatever one packet does, the mailbox goes on
            return []

    def _fedi_message(self, data):
        address, who = _person(data)
        there = data["id"]
        if not isinstance(there, str) or not 0 < len(there) <= ID_MAX or self._fedi_is_blocked(address, who):
            return []
        message = {"mid": mid_of(who, there), "from": "fedi:" + address, "at": _time(data["at"]), "da_um": int(time.time()), "fedi_id": there, "netz": NET, **_content(data)}
        known = self.fedi_find(address, who)
        if known and (self.chats[known].get("weg") or self.find_message(known, message["mid"])):
            return []
        asks = known is None or bool(self.chats[known].get("geloescht")) or bool(self.chats[known].get("anfrage"))
        cid = self._fedi_open(address, who, data.get("name"))
        chat = self.chats[cid]
        quoted = self._fedi_quoted(chat, data)
        if quoted:
            message["antwort"] = quoted
        early = self.profiles.get("fedi_frueh_geaendert") or []
        mine = [e for e in early if (e["wer"], e["id"]) == (who, there)]
        if mine:
            self.profiles["fedi_frueh_geaendert"] = [e for e in early if e not in mine]
            for edit in sorted(mine, key=lambda e: e["at"]):
                self._fedi_edit(message, edit)
        chat["messages"].append(message)
        if not asks:
            return [{"chat": cid, "from": message["from"], "text": self.describe(message), "at": message["at"]}]
        chat["anfrage"] = True
        here = [m for m in chat["messages"] if not m.get("geloescht") and not m.get("system")]
        for old in here[:-REQUEST_MESSAGES]:
            chat["messages"].remove(old)
        for old in self.fedi_requests[REQUESTS_MAX:]:
            del self.chats[old]
        return [{"chat": cid, "fedi_anfrage": True}] if len(here) == 1 and cid in self.chats else []

    @staticmethod
    def _fedi_quoted(chat, data):
        """What this answers, as LiChat shows it – only a message that is here, and not the one right before it: over there every answer
        refers to something, and a quote of the line above says nothing (Michelle 27.12.)."""
        before = next((m for m in reversed(chat["messages"]) if not m.get("system") and not m.get("geloescht")), None)
        for field, value in (("mid", data.get("antwort_mid")), ("fedi_id", data.get("antwort_auf"))):
            told = next((m for m in chat["messages"] if value and m.get(field) == value), None)
            if told and told is not before and not told.get("zurueckgerufen") and not told.get("geloescht"):
                return {"mid": told["mid"], "from": told["from"], "text": (told.get("hinweis") or told.get("text", ""))[:120]}
        return None

    def _fedi_theirs(self, data):
        """(cid, message) that this change is about, if the same person wrote it."""
        address, who = _person(data)
        cid = self.fedi_find(address, who)
        message = self.find_message(cid, mid_of(who, data["id"])) if cid and isinstance(data["id"], str) else None
        return (cid, message) if message is not None and message.get("fedi_id") == data["id"] else (cid, None)

    def _fedi_edit(self, message, edit):
        """→ did it count? No older version than the one shown; within the same second the one that came later."""
        told = {k: edit.get(k) for k in ("text", "hinweis", "anhaenge", "gekuerzt")}
        if message.get("zurueckgerufen") or edit["at"] < message.get("bearbeitet_am", message["at"]) or told == {k: message.get(k) for k in told}:
            return False
        self._apply_edit(message, edit["text"], edit["at"])
        message["bearbeitet"] = message["bearbeitet"][-EDITS_KEPT:]
        for key in ("hinweis", "anhaenge", "gekuerzt"):
            message.pop(key, None)
            if edit.get(key):
                message[key] = edit[key]
        return True

    def _fedi_changed(self, data):
        address, who = _person(data)
        if self._fedi_is_blocked(address, who) or not isinstance(data["id"], str) or not 0 < len(data["id"]) <= ID_MAX:
            return []
        edit = {"wer": who, "id": data["id"], "at": _time(data["at"]), **_content(data)}
        cid, message = self._fedi_theirs(data)
        if message is None:
            self.profiles["fedi_frueh_geaendert"] = [*(self.profiles.get("fedi_frueh_geaendert") or []), edit][-EARLY_MAX:]
            return []
        if self.chats[cid].get("weg") or not self._fedi_edit(message, edit) or self.chats[cid].get("anfrage"):
            return []
        return [{"chat": cid, "edited": message["mid"], "from": message["from"]}]

    def _fedi_deleted(self, data):
        cid, message = self._fedi_theirs(data)
        if message is None or message.get("zurueckgerufen"):
            return []
        self._apply_unsend(self.chats[cid], message)
        for key in ("hinweis", "anhaenge", "gekuerzt"):
            message.pop(key, None)
        return [] if self.chats[cid].get("anfrage") else [{"chat": cid, "unsent": message["mid"], "from": message["from"]}]

    def _fedi_gone(self, data):
        cid = self.fedi_find(*_person(data))
        if cid is None or self.chats[cid].get("weg"):
            return []
        self._fedi_over(self.chats[cid], ACCOUNT_GONE)
        return [] if self.chats[cid].get("anfrage") else [{"chat": cid, "system": ACCOUNT_GONE}]

    def _fedi_note(self, data):
        """What became of one of mine."""
        if not MID.fullmatch(str(data["id"])) or data.get("stand") not in ("zugestellt", "gescheitert"):
            return []
        note = {"id": data["id"], "stand": data["stand"], "grund": str(data.get("grund") or "abgelehnt")[:40]}
        for cid, _ in self._fedi_chats():
            message = self.find_message(cid, note["id"])
            if message is not None and message.get("from") == self.username:
                self._fedi_owe_sent(cid, message)            # it is out, even if my server's „ok“ got lost
                return [{"chat": cid, "receipt": note["stand"]}] if self._fedi_state(message, note) else []
        self.profiles["fedi_frueh_stand"] = [*(self.profiles.get("fedi_frueh_stand") or []), note][-EARLY_MAX:]
        return []

    @staticmethod
    def _fedi_state(message, note):
        if message.get("status") == "zugestellt":
            return False
        message.update({"status": "zugestellt" if note["stand"] == "zugestellt" else "fehler", "status_um": int(time.time())})
        message.pop("gescheitert", None)
        message.pop("warten_bis", None)
        if note["stand"] == "gescheitert":
            message["gescheitert"] = note["grund"]
        return True

    # ------------------------------------------------------------------------------------------ the history for a new device

    def _fedi_history(self):
        """In a field of its own, so an older LiChat never makes ordinary conversations of it (under the lock). What is not out
        yet stays here: this device sends it and says so then."""
        return [{**{k: chat[k] for k in ("netz", "adresse", "wer", "title", "weg", "anfrage", "stumm", "gelesen_mid") if chat.get(k) is not None},
                 "messages": [m for m in chat["messages"] if m.get("status") not in ("wartet", "fehler") or m.get("gescheitert")]}
                for _, chat in self._fedi_chats() if not chat.get("geloescht")]

    def _take_fedi_history(self, told):
        for old in told if isinstance(told, list) else []:
            address, who = _person(old)
            known = self.fedi_find(address, who)
            cid = known or self._fedi_open(address, who, old.get("title"))
            chat = self.chats[cid]
            mids = {m.get("mid") for m in old["messages"] if m.get("mid")}
            chat["messages"] = list(old["messages"]) + [m for m in chat["messages"] if not m.get("mid") or m["mid"] not in mids]
            for key in ("weg", "stumm", "gelesen_mid"):
                if old.get(key) and not chat.get(key):
                    chat[key] = old[key]
            if chat.get("gelesen_mid") and chat.get("gelesen_hier") == "":
                chat.pop("gelesen_hier")
            if old.get("anfrage") and not known:
                chat["anfrage"] = True
            elif not old.get("anfrage"):
                chat.pop("anfrage", None)
            self._once_each(chat)
