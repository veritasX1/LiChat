"""A packet that came too late (037e41d5): the keys changed more often than the core keeps them while it was on its way, so nobody can read it here
any more. Whoever cannot read it asks for it by its fingerprint ({"t": "nochmal", "pakete": […], "geraet": who asks}), and whoever sent it writes it
once more, for that device alone, with "nachgereicht": the fingerprint. It takes the place of the grey line.

Everything is encrypted for the whole group as it is now, and that only one device gets a packet is up to the server. So nothing is said again once
anybody has come in since, and words not to somebody who had them already – a device in the wrong hands must not get back what was read and deleted.
The rules, for both apps: shared/nachfragen/faelle.json.

"gesendet": what I sent, newest last – {"p": fingerprint, "an": the keys in the group then, "seit", "schon": who got it again, and the note of
fern._how_noted}; never the words. "nachfragen": what I ask for, [{"chat", "p", "seit", "gefragt"}]. "nachreichen": what I am asked for, [{"p", "geraet",
"von", "s": key}]. All three only on this device. An older LiChat neither asks nor answers, and shows nothing. The twin of Nachfragen.kt.
"""

import hashlib
import json
import re
import time

from .account import MLS, LiChatError, b64, lichat_core, unb64
from .fern import far
from .verschwinden import limit

# What is worth asking for: words, what was done to them, and what else would leave a grey line although no message is missing. Not the keys and devices
# somebody tells: as they were then, they could take the place of newer ones.
KINDS = frozenset(("text", "anhang", "bearbeiten", "zurueckrufen", "stimme", "reaktion", "umfrage_ende", "anheften", "titel", "gruppenbild", "verschwinden",
                   "quittung", "profile", "name"))
WORDS = frozenset(("text", "anhang", "bearbeiten"))
MOST_SENT = 300              # and as many receipts besides: there are many, and no message has to make room for them
MOST_RECEIPTS = 300
MOST_ASKED = 50              # in one packet
MOST_AN_HOUR = 100           # for one device
LONGEST = 7 * 86400
PRINT = re.compile(r"[0-9a-f]{32}")
HERE = ("gesendet", "nachfragen", "nachreichen")          # neither in the history for a new device nor in a backup


def fingerprint(blob):
    """Of a packet as it is on its way, its first byte included."""
    return hashlib.sha256(blob).hexdigest()[:32]


def counts(payload):
    """Is it worth asking for? What is written here may have any shape."""
    kind = payload.get("t") if isinstance(payload, dict) else None
    return isinstance(kind, str) and kind in KINDS


def short(key):
    """A key, short enough to be kept three hundred times."""
    return hashlib.sha256(bytes(key)).hexdigest()[:16]


def may(asks, then, now, already, age, words, had):
    """[then], [now]: the keys in the group when it was sent, and today; [age] in seconds; [had]: „zugestellt“ or „gelesen“ from that person."""
    return asks in then and asks in now and set(now) <= set(then) and asks not in already and 0 <= age <= LONGEST and not (words and had)


def rest(seconds, sent, now):
    """What is left of the time a message has; None: not worth sending any more."""
    return limit(seconds - max(0, now - sent))


class Again:
    """Part of Account."""

    def _keep_again(self, name, entries):
        if entries:
            self.profiles[name] = entries
        else:
            self.profiles.pop(name, None)

    def _keys_now(self, cid):
        """Who can read what is written now."""
        return [short(key) for _, key in self.device.identities(bytes.fromhex(cid))]

    # ------------------------------------------------------------------------------------------ whoever sent it

    def _note_sent(self, blob, made):
        """This packet leaves. Under the lock."""
        if not made or not counts(made[1]) or "nachgereicht" in made[1]:
            return
        cid, payload, _, keys = made
        if payload.get("einmal") or payload.get("einmal_ton"):
            return                               # to be seen or heard once: never twice on its way
        p, sent, now = fingerprint(unb64(blob)), self.profiles.get("gesendet") or [], int(time.time())
        if self.chats.get(cid, {"intern": True}).get("intern") or any(e["p"] == p for e in sent):
            return
        try:
            note = {k: v for k, v in self._how_noted(cid, payload).items() if k != "worte"}
        except KeyError:
            return                               # nothing to find it by
        sent = [*(e for e in sent if e["seit"] > now - LONGEST), {**note, "p": p, "an": keys, "seit": now}]
        alike = [e for e in sent if (e["was"] == "quittung") == (note["was"] == "quittung")]
        gone = {e["p"] for e in alike[:-(MOST_RECEIPTS if note["was"] == "quittung" else MOST_SENT)]}
        self.profiles["gesendet"] = [e for e in sent if e["p"] not in gone]

    def _asked_again(self, cid, sender, key, data):
        """Somebody could not read these. Under the lock."""
        given, prints = data.get("geraet"), data.get("pakete")
        if not isinstance(given, str) or far(given) or not isinstance(prints, list):
            return
        device = f"{given}@{sender.partition('@')[2]}" if far(sender) else given
        if device == self.device_id or device not in (self.chats[cid]["roster"].get(sender) or []):
            return
        mine, owed = {e["p"]: e for e in self.profiles.get("gesendet") or [] if e["chat"] == cid}, list(self.profiles.get("nachreichen") or [])
        for p in list(dict.fromkeys(p for p in prints if isinstance(p, str)))[:MOST_ASKED]:
            entry = mine.get(p)
            if entry and self._may_again(entry, sender, short(key)):
                entry["schon"] = [*(entry.get("schon") or []), short(key)]
                owed.append({"p": p, "geraet": device, "von": sender, "s": short(key)})
        self._keep_again("nachreichen", owed[-MOST_SENT:])

    def _may_again(self, entry, person, key, noted=False):
        """[noted]: it stands in „schon“ because it is about to go out."""
        words = entry["was"] in WORDS
        message = (self.find_message(entry["chat"], entry.get("mid")) if words else None) or {}
        had = any(person in (message.get(state) or {}) for state in ("zugestellt", "gelesen"))
        return may(key, entry["an"], self._keys_now(entry["chat"]), [] if noted else entry.get("schon") or [], time.time() - entry["seit"], words, had)

    def _give_again(self):
        """What I was asked for goes out, written from how it is now. What is not there any more is not said again."""
        for one in list(self.profiles.get("nachreichen") or []):
            times = self._given[one["geraet"]] = [t for t in self._given.get(one["geraet"], []) if t > time.time() - 3600]
            if len(times) >= MOST_AN_HOUR:
                continue
            try:
                entry = next((e for e in self.profiles.get("gesendet") or [] if e["p"] == one["p"]), None)
                if entry and entry["chat"] in self._groups():
                    self._in_order(entry["chat"], kind="nochmal")
                with self.lock:
                    packet = self._written_again(one)
                    if packet == "":
                        continue                 # a change of mine comes first
                    if packet:
                        self.save()              # a key must not be used for two packets
                if packet:
                    times.append(time.time())
                    self._post([one["geraet"]], packet, kind="leise")
            except LiChatError:
                continue                         # with the next fetch
            with self.lock:
                self._keep_again("nachreichen", [e for e in self.profiles.get("nachreichen") or [] if (e["p"], e["geraet"]) != (one["p"], one["geraet"])])
                self.save()

    def _written_again(self, one):
        """→ the packet, "": not now, None: nothing (any more). Under the lock."""
        entry = next((e for e in self.profiles.get("gesendet") or [] if e["p"] == one["p"]), None)
        cid = entry and entry["chat"]
        if entry is None or cid not in self._groups() or self.chats[cid].get("removed") or one["geraet"] not in (self.chats[cid]["roster"].get(one["von"]) or []):
            return None
        if self._changing(cid):
            return ""
        if not self._may_again(entry, one["von"], one["s"], noted=True):          # somebody came in meanwhile
            return None
        payload = self._once_more({**entry, "to": [one["geraet"]]}, [])
        if payload is None:
            return None
        if "frist" in payload:
            message = self.find_message(cid, entry["mid"])
            payload["frist"] = rest(payload["frist"], message.get("gesendet") or message["at"], int(time.time()))
            if payload["frist"] is None:
                return None
        blob = b64(MLS + bytes(self._encrypted(cid, {**payload, "nachgereicht": one["p"]})))
        self._made.pop(blob, None)               # as it is: waits it here, it is not written once more
        self._count_missed(cid, set(self.targets(cid)) - {one["geraet"]})
        return blob

    # ------------------------------------------------------------------------------------------ whoever could not read it

    def _note_unread(self, cid, body, line):
        """Is it only too old? Then the grey line knows which packet it stands for. Under the lock."""
        try:
            _, epoch, change = lichat_core.Device.about(body)
        except Exception:
            return
        chat = self.chats[cid]
        if change or cid not in self._groups() or epoch >= self.device.turn(bytes.fromhex(cid))[1] or chat.get("intern") or chat.get("removed"):
            return
        p, now = fingerprint(MLS + body), int(time.time())
        asking = [e for e in self.profiles.get("nachfragen") or [] if e["seit"] > now - LONGEST]
        if not any(e["p"] == p for e in asking):
            line["pakete"] = [p]
            self._keep_again("nachfragen", [*asking, {"chat": cid, "p": p, "seit": now}][-MOST_SENT:])

    def _ask_for_lost(self):
        """Asked for once."""
        waiting = {}
        for entry in self.profiles.get("nachfragen") or []:
            if not entry.get("gefragt"):
                waiting.setdefault(entry["chat"], []).append(entry["p"])
        for cid, prints in waiting.items():
            if cid not in self.chats or cid not in self._groups() or self.chats[cid].get("removed"):
                continue
            try:
                for at in range(0, len(prints), MOST_ASKED):
                    some = prints[at:at + MOST_ASKED]
                    self._group_message(cid, {"t": "nochmal", "pakete": some, "geraet": self.device_id})
                    with self.lock:
                        for entry in self.profiles.get("nachfragen") or []:
                            if entry["p"] in some:
                                entry["gefragt"] = int(time.time())
                        self.save()
            except LiChatError:
                continue                         # with the next fetch; the other conversations do not wait for it

    def _take_again(self, received, epoch):
        """_take, and what was sent again goes where its grey line was; that goes once nothing it stands for is missing. Under the lock."""
        cid = bytes(received["conversation"]).hex()
        p = self._answers(cid, received)
        if p is None:
            return self._take(received, epoch)
        before = len(self.chats[cid]["messages"])
        try:
            return self._take(received, epoch)
        finally:
            self._keep_again("nachfragen", [e for e in self.profiles["nachfragen"] if e["p"] != p])
            all_of_it = self.chats[cid]["messages"]
            at = next((i for i, m in enumerate(all_of_it[:before]) if p in (m.get("pakete") or [])), None)
            if at is not None:
                new, grey = [m for m in all_of_it[before:] if not m.get("system")], all_of_it[at]
                left = [q for q in grey["pakete"] if q != p]
                if left:
                    grey["pakete"] = left
                all_of_it[:] = [*all_of_it[:at], *new, *([grey] if left else []), *all_of_it[at + 1:before], *(m for m in all_of_it[before:] if m.get("system"))]

    def _answers(self, cid, received):
        """Which packet this one stands for – only if I asked for it."""
        asking = self.profiles.get("nachfragen")
        if not asking or received["kind"] != "message":
            return None
        try:
            p = json.loads(bytes(received["payload"])).get("nachgereicht")
        except (ValueError, AttributeError):
            return None
        return p if isinstance(p, str) and PRINT.fullmatch(p) and any(e["p"] == p and e["chat"] == cid for e in asking) else None
