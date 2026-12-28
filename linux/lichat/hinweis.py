"""„… sendet mit Tönen“ (d013c546): the other side learns that something is about to sound, blink or be morsed for them – a part of
Account (account.py); the twin of Hinweis.kt.

{"t": "kopplung", "id", "weg", "an": true, "sek"}   it begins, or goes on (the same id)
{"t": "kopplung", "id", "an": false}                it is over
{"t": "kopplung", "id", "bereit": true}             I listen

Fleeting like „tippt“: end-to-end, only between two people, nothing of it is stored and no word of the message is in it. Never in the
Fediverse, in requests, or for a call to everybody. How long it holds is counted here, from when my server got it: a clock that is
wrong on either side does not matter. The microphone or the camera only open when somebody taps.

Both at once the same way: the smaller id goes first. The other side listens meanwhile, says „bereit“, and follows when the first is
over. Nobody says „bereit“ while something of their own sounds or goes first. Who begins with a hint already on the screen takes a
greater id than that one.
"""

import re
import secrets

from .account import MLS, LiChatError, b64
from .fedi import is_fedi_id
from .status import running

WAYS = ("ton", "licht", "morseton", "morselicht")
HINT_MAX = 120          # s one packet holds at most: whoever takes longer says so again
HINT_NOTE_EVERY = 10    # s between two notifications about the same person


class Hints:
    def _hints_begin(self):
        self._hints = {}            # chat → what somebody announces: {"id", "from", "way", "until"} – all of this only in memory
        self._hint_answered = {}    # chat → the same, once „bereit“ went out: no longer offered, but it still goes first
        self._hint_mine = {}        # chat → my own: {"id", "way", "heard"}
        self._hint_gone = []        # ids that are over or were answered: a late packet does not bring them back
        self._hint_noted = {}       # person → when a notification was last allowed
        self._hint_clock = running

    @property
    def coupling_hints(self):
        return bool(self.profiles.get("kopplungshinweis", True))

    def set_coupling_hints(self, on):
        with self.lock:
            self.profiles["kopplungshinweis"] = bool(on)
            if not on:
                self._hints.clear()
            self.save()
        self._tell_own_devices({"t": "einstellungen", "kopplungshinweis": bool(on)})

    def _hint_partner(self, cid):
        """The one other person in here; None where there is nobody to tell."""
        chat = self.chats.get(cid)
        if is_fedi_id(cid) or not chat or chat.get("removed") or chat.get("intern") or chat.get("anfrage") or self._guarded(cid) or cid not in self._groups():
            return None
        others = [m for m in self.members(cid) if m != self.username]
        return others[0] if len(others) == 1 and others[0] not in self.blocked else None

    def _hint_send(self, cid, what):
        """Whether it went out. Nothing is kept for later: tomorrow it means nothing."""
        try:
            with self.lock:
                targets = self.targets(cid)
                if not targets or cid in (self.profiles.get("aenderungen") or {}) or self._is_far(cid) and any(self.waits(m) for m in self.chats[cid]["messages"][-1:]):
                    return False
                packet = self._encrypted(cid, {"t": "kopplung", **what})
                self.save()
            self._post(targets, b64(MLS + bytes(packet)))
            return True
        except LiChatError:
            return False

    def hint_begin(self, cid, way, seconds):
        """It is about to begin, [seconds] with the waiting → the id, or None: nobody learns of it, so nothing is worth waiting for."""
        if way not in WAYS or not self.coupling_hints or not self._hint_partner(cid):
            return None
        with self.lock:
            shown = self._hint_before(cid, way)
            id = secrets.token_hex(8)
            if shown and id <= shown["id"]:
                id = f"{min(int(shown['id'], 16) + 1 + secrets.randbelow(1 << 32), (1 << 64) - 1):016x}"
            mine = {"id": id, "way": way, "heard": None}          # and later "begun"
            self._hint_mine[cid] = mine          # before it goes out: the answer may be quicker than the server's
        if self._hint_send(cid, {"id": mine["id"], "weg": way, "an": True, "sek": self._hint_seconds(seconds)}):
            return mine["id"]
        with self.lock:
            if self._hint_mine.get(cid) is mine:
                del self._hint_mine[cid]
        return None

    @staticmethod
    def _hint_seconds(seconds):
        return max(1, min(HINT_MAX, round(seconds)))

    def hint_renew(self, cid, id, seconds):
        mine = self._hint_mine.get(cid)
        return bool(mine and mine["id"] == id and self._hint_partner(cid)
                    and self._hint_send(cid, {"id": id, "weg": mine["way"], "an": True, "sek": self._hint_seconds(seconds)}))

    def hint_end(self, cid, id):
        """Over, or broken off."""
        with self.lock:
            if (self._hint_mine.get(cid) or {}).get("id") != id:
                return False
            del self._hint_mine[cid]
        return bool(self._hint_partner(cid) and self._hint_send(cid, {"id": id, "an": False}))

    def hint_begun(self, cid):
        """Mine sounds or blinks from now on: from here it lets nobody go first."""
        with self.lock:
            if cid in self._hint_mine:
                self._hint_mine[cid]["begun"] = True

    def _hint_before(self, cid, way):
        """What the other side has announced for the same way, answered or not."""
        for hint in (self._hint_answered.get(cid), self._hints.get(cid)):
            if hint and hint["way"] == way and hint["until"] > self._hint_clock() and hint["from"] not in self.blocked:
                return hint
        return None

    def hint_taken(self, cid, way):
        """Whether the other side sends this way right now, or is about to."""
        with self.lock:
            return self._hint_before(cid, way) is not None

    def hint_waits(self, cid):
        """Who goes before mine, or None: then it is my turn (and time to say so again, hint_renew)."""
        with self.lock:
            mine = self._hint_mine.get(cid)
            before = self._hint_before(cid, mine["way"]) if mine and not mine.get("begun") else None
            return before["from"] if before and before["id"] < mine["id"] else None

    def hint_ready(self, cid, id):
        """The microphone or the camera is open: they may begin; my other devices no longer offer it. False too while mine goes first."""
        with self.lock:
            shown, mine = self._hints.get(cid), self._hint_mine.get(cid)
            if (shown or {}).get("id") != id:
                return False
            if mine and (mine.get("begun") or shown["way"] != mine["way"] or id >= mine["id"]):
                return False
            self._hint_answered[cid] = shown
            del self._hints[cid]
            self._hint_over(id)
        return bool(self._hint_partner(cid) and self._hint_send(cid, {"id": id, "bereit": True}))

    def hint_now(self, cid):
        """What somebody announces in this chat right now: {"id", "from", "way", "rest"} or None."""
        with self.lock:
            hint = self._hints.get(cid)
            rest = hint["until"] - self._hint_clock() if hint else 0
            if rest <= 0 or hint["from"] in self.blocked or not self.coupling_hints:
                self._hints.pop(cid, None)
                return None
            return {"id": hint["id"], "from": hint["from"], "way": hint["way"], "rest": rest}

    def hint_heard(self, cid, id):
        """Who listens to mine, or None."""
        mine = self._hint_mine.get(cid)
        return mine["heard"] if mine and mine["id"] == id else None

    def _hint_over(self, id):
        self._hint_gone = [*self._hint_gone[-49:], id]

    def _heard_hint(self, cid, sender, data, age):
        """Under the lock; [age]: seconds since my server got it."""
        id = data.get("id")
        if not isinstance(id, str) or not re.fullmatch(r"[0-9a-f]{16}", id):
            return []
        shown, mine = self._hints.get(cid), self._hint_mine.get(cid)
        news = {"chat": cid, "id": id, "from": sender}
        if data.get("bereit") is True:
            if sender == self.username:             # another device of mine listens
                self._hint_over(id)
                if shown and shown["id"] == id:
                    self._hint_answered[cid] = self._hints.pop(cid)
                    return [{**news, "hint": "ende", "from": shown["from"], "way": shown["way"]}]
            elif mine and mine["id"] == id and not mine["heard"]:
                mine["heard"] = sender
                return [{**news, "hint": "bereit", "way": mine["way"]}]
            return []
        if sender == self.username:
            return []
        answered = self._hint_answered.get(cid)
        answered = answered if answered and answered["id"] == id and answered["from"] == sender else None
        if data.get("an") is False:
            self._hint_over(id)
            if answered:
                del self._hint_answered[cid]
            if not shown or shown["id"] != id or shown["from"] != sender:
                return []                           # a late end does not take away the next one
            del self._hints[cid]
            return [{**news, "hint": "ende", "way": shown["way"]}]
        way, seconds = data.get("weg"), data.get("sek")
        if answered and data.get("an") is True and type(seconds) in (int, float) and 0 < seconds < 1e6:
            answered["until"] = self._hint_clock() + min(seconds, HINT_MAX) - max(0, age)          # it takes longer
            return []
        if (data.get("an") is not True or way not in WAYS or type(seconds) not in (int, float) or not 0 < seconds < 1e6 or id in self._hint_gone
                or not self.coupling_hints or self._hint_partner(cid) != sender):
            return []
        now, rest = self._hint_clock(), min(seconds, HINT_MAX) - max(0, age)
        if rest <= 0:
            return []
        again = bool(shown and shown["id"] == id and shown["until"] > now)
        self._hints[cid] = {"id": id, "from": sender, "way": way, "until": now + rest}
        note = not again and not self.chats[cid].get("stumm") and now - self._hint_noted.get(sender, -HINT_NOTE_EVERY) >= HINT_NOTE_EVERY
        if note:
            self._hint_noted[sender] = now
        return [{**news, "hint": "weiter" if again else "beginn", "way": way, "melden": note}]
