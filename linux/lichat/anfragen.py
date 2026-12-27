"""Requests (8cfc426b, docs/SERVERVERBUND.md, step 6): writing to „max@b.example“ without having their contact code – a part of
Account (account.py); the twin of Anfragen.kt.

A request says who asks (whole name, the name people see, fingerprint, delivery key), sealed for the other person (core anfrage.rs):
the servers carry it and see only its size. Accepting is adding a contact by its code – the directory has to agree with it.
  * the key for requests belongs to the person: made by one device, passed on in my devices' own group, its public half at my server
  * whoever asks hears nothing back: neither „declined“ nor „no such person“ nor „wants none“
  * nothing in a request is shown as sure before it is accepted: the whole address always stands beside the name
"""

import json
import re
import time

from .account import LiChatError, b64, lichat_core, unb64
from .fern import KEY, NEED_CODE, ONE_DAY, far

SHOWN = 40
KEEP_ASKED_S = 60 * ONE_DAY
NOT_POSSIBLE = "Anfragen an {address} sind noch nicht möglich. " + NEED_CODE
NOT_READY_YET = "Anfragen gehen gleich, dein Server richtet sie gerade ein. Versuch es in einer Minute noch einmal."


def shown_name(text):
    """The name somebody gives themselves, for one line: no line breaks, no signs that turn the writing around, no „@“ – that would
    look like an address."""
    text = "".join(c if c.isprintable() and c != "@" else " " for c in str(text))
    return " ".join(text.split())[:SHOWN].strip()


class Requests:
    @property
    def requests(self):
        """Whoever asks and has no answer yet, the oldest first: [{"id", "name", "anzeige", "fp", "konto", "zustell", "eingang"}]"""
        return [r for r in self.profiles.get("anfragen") or [] if r["name"] not in self.blocked] if self.connected else []

    @property
    def requests_wanted(self):
        return bool(self.profiles.get("anfragen_an", True))

    def set_requests_wanted(self, on):
        with self.lock:
            self.profiles["anfragen_an"] = bool(on)
            self._request_key_checked = 0
            self.save()
        self._tell_own_devices({"t": "einstellungen", "anfragen_an": bool(on)})
        if self.connected:
            self._keep_request_key()

    @property
    def request_blocks(self):
        """Servers I want no requests from; whoever there has my code can write all the same."""
        return list(self.profiles.get("anfragen_gesperrt") or []) if self.connected else []

    def answer_server(self, address, block=None):
        """All requests from one server go. [block]: none from there any more (True), or again (False)."""
        self.server.call("POST", "/v1/anfragen/server", {"adresse": address, **({} if block is None else {"sperren": block})})
        with self.lock:
            if block is not False:
                self.profiles["anfragen"] = [r for r in self.profiles.get("anfragen") or [] if r["name"].partition("@")[2] != address]
            if block is not None:
                self.profiles["anfragen_gesperrt"] = sorted(set(self.request_blocks) - {address} | ({address} if block else set()))
            self.save()

    # ------------------------------------------------------------------------------------------ asking

    def name_of_address(self, typed):
        """„@Max@b.example“ → who that is to me; my server is asked first whether it is connected with others."""
        self._ask_before(str(typed).strip().lower().lstrip("@").partition("@")[2])
        return self._name_here(typed)

    def ask_to_write(self, name):
        """May I write to them? Answered, if at all, by a conversation they begin."""
        name = self.name_of_address(name)
        if not far(name):
            raise LiChatError(f"{name} ist auf deinem Server, dafür braucht es keine Anfrage.")
        address = name.partition("@")[2]
        mine = self.profiles.get("zustellung")
        if not self.connected or not mine:
            raise LiChatError(NOT_READY_YET)
        own = self.profiles.get("name") or {}
        link = self.parse_link(self.contact_link())
        said = {"name": self.full_name(self.username), "anzeige": shown_name(f"{own.get('vorname', '')} {own.get('nachname', '')}"),
                "fp": link["fp"], "konto": link.get("konto"), "zustell": mine["schluessel"]}
        try:
            key = unb64(self.server.call("POST", "/v1/fern/anfrageschluessel", {"name": name}).get("schluessel") or "")
            packet = bytes(lichat_core.anfrage_verschliessen(key, name, json.dumps(said, ensure_ascii=False).encode()))
            self.server.call("POST", "/v1/fern/anfrage", {"name": name, "paket": b64(packet)})
        except LiChatError as error:
            if error.status == 404:              # their server is older, or mine
                raise LiChatError(NOT_POSSIBLE.format(address=address, name=name), status=404) from None
            raise
        except ValueError as error:              # not a key
            raise LiChatError(f"Der Server {address} hat unverständlich geantwortet. Versuch es später noch einmal.", detail=repr(error)) from None
        with self.lock:
            self.profiles.setdefault("gefragt", {})[name] = int(time.time())
            self.save()
        return name

    def _answered(self):
        """Somebody I asked began a conversation: I know them."""
        asked = self.profiles.get("gefragt")
        if not asked:
            return
        there = {n for c in self._open_chats() for n in self.chats[c].get("roster", {})}
        limit = time.time() - KEEP_ASKED_S
        with self.lock:
            for name in [n for n, at in asked.items() if n in there or at < limit]:
                asked.pop(name)
                if name in there:
                    self.contacts.setdefault(name, {"verifiziert": False, "seit": int(time.time())})
                self.save()

    # ------------------------------------------------------------------------------------------ being asked

    def _keep_requests(self):
        """After each fetch, once my server is connected with others."""
        try:
            self._answered()
            self._keep_request_key()
            if self._asked != self.profiles.get("anfragen_stand") and self._asked != self._asked_seen:
                self.load_requests()
        except LiChatError as error:
            if error.status not in (404, 405):
                raise
            self._request_key_checked = time.time()         # my server is older

    def _keep_request_key(self):
        """My server has the public half. Another device of mine was quicker: it tells me; if it never does, a new one."""
        now, waiting, mine = time.time(), self.profiles.get("anfrage_warten"), self.profiles.get("anfrage_schluessel")
        if waiting and now - waiting < ONE_DAY:
            return
        if not mine or waiting:
            mine = self.profiles.get("anfrage_neu")
            if not mine:
                private, public = lichat_core.anfrage_schluessel()
                mine = {"privat": b64(bytes(private)), "oeffentlich": b64(bytes(public)), "seit": int(now)}
                with self.lock:
                    self.profiles["anfrage_neu"] = mine             # kept first: the answer may get lost
                    self.save()
        elif now - self._request_key_checked < ONE_DAY:
            return self._tell_request_key()
        try:
            self.server.call("PUT", "/v1/anfragen", {"schluessel": mine["oeffentlich"], "offen": self.requests_wanted, "ersetzen": bool(waiting)})
        except LiChatError as error:
            if error.status != 409:
                raise
            with self.lock:
                self.profiles["anfrage_warten"] = int(now)
                self.save()
            return
        self._request_key_checked = now
        with self.lock:
            self.profiles["anfrage_schluessel"] = mine
            self.profiles.pop("anfrage_neu", None)
            self.profiles.pop("anfrage_warten", None)
            self.save()
        self._tell_request_key()

    def _tell_request_key(self):
        """To my other devices, once, and again when one is new."""
        own, mine = self.own_group_id(), self.profiles["anfrage_schluessel"]
        if own not in self._groups() or not self.targets(own):
            return
        mark = [mine["oeffentlich"], sorted(self.targets(own))]
        if self.chats[own].get("anfrage_gesagt") != mark:
            self._group_message(own, {"t": "anfrageschluessel", **mine})
            with self.lock:
                self.chats[own]["anfrage_gesagt"] = mark
                self.save()

    def _heard_request_key(self, data):
        """From another device of mine. When two made one each, the server took one: the later one replaced it."""
        try:
            fits = len(unb64(data["privat"])) == len(unb64(data["oeffentlich"])) == 32 and isinstance(data["seit"], int)
        except (KeyError, TypeError, ValueError):
            return
        if fits and data["seit"] >= (self.profiles.get("anfrage_schluessel") or {}).get("seit", 0):
            self.profiles["anfrage_schluessel"] = {k: data[k] for k in ("privat", "oeffentlich", "seit")}
            for key in ("anfrage_warten", "anfrage_neu"):
                self.profiles.pop(key, None)
            self._request_key_checked, self._asked_seen = 0, ""       # what is waiting can be opened now

    def _open_request(self, item, key):
        """→ what is shown, or None: rubbish, or said in the name of another server than the one it came from."""
        try:
            said = json.loads(bytes(lichat_core.anfrage_oeffnen(unb64(key["privat"]), self.full_name(self.username), unb64(item["paket"]))))
            name, fp, konto, key = said["name"], said["fp"], said.get("konto"), said["zustell"]
            short, _, address = name.partition("@")
            fits = address == item["server"] != self.device.home and re.fullmatch(r"[a-z0-9._-]{2,32}", short) and KEY.fullmatch(key) \
                and re.fullmatch(r"[0-9a-f]{32}", fp) and (konto is None or re.fullmatch(r"[0-9a-f]{32}", konto))
            return {"id": item["id"], "name": name, "anzeige": shown_name(said.get("anzeige") or ""), "fp": fp, "konto": konto, "zustell": key,
                    "eingang": item["eingang"]} if fits else None
        except (LiChatError, KeyError, TypeError, ValueError, AttributeError):
            return None

    def load_requests(self):
        """What waits at my server. Rubbish and people I blocked go without a word."""
        mark = self._asked
        answer, key = self.server.call("GET", "/v1/anfragen"), self.profiles.get("anfrage_schluessel")
        if not key or answer.get("schluessel") != key["oeffentlich"]:
            self._asked_seen = mark
            return self.requests                 # sealed for a key another device of mine is about to tell
        found, gone = [], []
        for item in answer.get("anfragen") or []:
            request = self._open_request(item, key)
            (found if request and request["name"] not in self.blocked else gone).append(request or item)
        for item in gone:
            self._answer(item["id"])
        with self.lock:
            before = self.profiles.get("anfragen") or [], self.profiles.get("anfragen_gesperrt") or []
            blocked = [a for a in answer.get("gesperrt") or [] if isinstance(a, str)]
            self.profiles.update({"anfragen": found, "anfragen_gesperrt": blocked, "anfragen_stand": mark})
            self.save()
            if (found, blocked) != before:
                self._aside.append({"chat": None, "anfragen": True})
        return self.requests

    def _answer(self, request):
        try:
            self.server.call("DELETE", f"/v1/anfragen/{request}")
        except LiChatError as error:
            if error.status != 404:              # another device of mine was quicker
                raise

    def _forget_request(self, request):
        self._answer(request)
        with self.lock:
            self.profiles["anfragen"] = [r for r in self.profiles.get("anfragen") or [] if r["id"] != request]
            self.save()

    def _request(self, request):
        found = next((r for r in self.requests if r["id"] == request), None)
        if not found:
            raise LiChatError("Diese Anfrage ist schon beantwortet.")
        return found

    def accept_request(self, request):
        """They become a contact – checked like one by a code – and there is a conversation, begun by me → its id."""
        asked = self._request(request)
        short, _, address = asked["name"].partition("@")
        self._add_far_contact({"name": short, "adresse": address, "fp": asked["fp"], "konto": asked["konto"], "zustell": asked["zustell"], "weiter": False},
                              seen=False, source="zur Anfrage")
        cid = self.chat_with(asked["name"])
        with self.lock:
            self.chats[cid].pop("zustellung_gesagt", None)       # one we had already: they may have lost my key
            if asked["anzeige"]:                 # until they say it themselves
                self.profiles.setdefault("names", {}).setdefault(asked["name"], {"vorname": asked["anzeige"], "nachname": ""})
            self.save()
        self._forget_request(request)
        return cid

    def decline_request(self, request, block=False):
        """They hear nothing of it."""
        asked = self._request(request)
        if block:
            self.block(asked["name"])
        self._forget_request(request)
