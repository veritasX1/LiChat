"""Voice calls between two people (1ce3a760): who rings, who answers, what stands in the history – a part of Account (account.py); the
twin of Anrufe.kt. The sound itself goes from device to device (WebRTC) and never comes through here.

{"t": "anruf", "id", "was": "ruf", "art": "ton", "sdp", "ueber"?}   it rings; the description holds the key's fingerprint, but no address;
                                                              [ueber]: the way into the relay of the caller's server, both use the same
{"t": "anruf", "id", "was": "an", "wer", "sdp"}               taken; [wer]: which of the devices (16 hex)
{"t": "anruf", "id", "was": "weg", "wer", "wege": [[mid, nr, text]]}   where I can be reached – only after it was taken
{"t": "anruf", "id", "was": "ab" | "besetzt"}                 no
{"t": "anruf", "id", "was": "ende", "dauer"}                  over

All of it end-to-end like a message, only between two people, and none of it is kept as a message: the history gets one grey line. Who
is called says nothing back unless it really rings there, so blocked, unknown, muted and switched off all look the same to the caller.
A call holds 45 s, counted from when my server got it: a clock that is wrong on either side does not matter.
"""

import re
import secrets
import time

from .account import MLS, LiChatError, b64
from .fedi import is_fedi_id
from .status import running

RING = 45               # s
TRIES, TRIES_S = 3, 600         # that often somebody rings in vain, then only the line in the history
SDP_MAX, WAY_MAX, WAYS_MAX = 20_000, 1_000, 40
ID = re.compile(r"[0-9a-f]{16}")
KINDS = {"ton": "Sprachanruf"}
RELAY = {"server": re.compile(r"[A-Za-z0-9.-]{1,253}:(3478|443)"), "name": re.compile(r"[0-9]{1,12}:[0-9a-f]{1,32}"), "wort": re.compile(r"[A-Za-z0-9+/=]{1,64}")}
FINGERPRINT = re.compile(r"^a=fingerprint:(.*?)\r?$", re.M)


def without_addresses(sdp):
    """The description before anybody has taken the call: nothing in it says where I am."""
    lines = [line for line in str(sdp).replace("\r\n", "\n").split("\n") if line and not line.startswith(("a=candidate:", "a=end-of-candidates"))]
    lines = [re.sub(r"IN IP[46] \S+", "IN IP4 0.0.0.0", line) if line.startswith(("c=", "o=", "a=rtcp:")) else line for line in lines]
    return "\r\n".join(lines) + "\r\n"


def good_sdp(sdp):
    """One key, and one the other side can check."""
    if not isinstance(sdp, str) or len(sdp) > SDP_MAX or not sdp.startswith("v=0"):
        return False
    prints = {p.strip().lower() for p in FINGERPRINT.findall(sdp)}
    return len(prints) == 1 and bool(re.fullmatch(r"sha-256 ([0-9a-f]{2}:){31}[0-9a-f]{2}", prints.pop()))


def good_ways(ways):
    return (isinstance(ways, list) and 0 < len(ways) <= WAYS_MAX
            and all(isinstance(w, list) and len(w) == 3 and isinstance(w[0], str) and len(w[0]) <= 32 and type(w[1]) is int and 0 <= w[1] < 8
                    and isinstance(w[2], str) and len(w[2]) <= WAY_MAX and "\n" not in w[2] and "\r" not in w[2] for w in ways))


def good_relay(relay):
    """{"server": "name:port", "name", "wort"} → the same without anything else, or None. Only the usual ports: nobody sends me knocking elsewhere."""
    if not isinstance(relay, dict) or not all(isinstance(relay.get(k), str) and pattern.fullmatch(relay[k]) for k, pattern in RELAY.items()):
        return None
    return {k: relay[k] for k in RELAY}


def lasted(seconds):
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes // 60}:{minutes % 60:02d}:{rest:02d}" if minutes >= 60 else f"{minutes}:{rest:02d}"


def line_text(call, mine):
    """What the grey line says. [stand]: offen | an | ab | besetzt | gescheitert | fremd."""
    name, how = KINDS.get(call.get("art"), "Anruf"), call.get("stand")
    if how == "an":
        return f"{name}, {lasted(call['dauer'])}" if call.get("dauer") else name
    if how == "gescheitert":
        return f"{name}, keine Verbindung"
    if mine:
        return f"{name}, " + {"ab": "abgelehnt", "besetzt": "besetzt"}.get(how, "keine Antwort")
    return "Anruf hat nicht geklingelt, du hast hier noch nie geschrieben" if how == "fremd" else f"Abgelehnter {name}" if how == "ab" else f"Verpasster {name}"


def missed(message, me):
    call = message.get("anruf")
    return isinstance(call, dict) and message.get("from") != me and call.get("stand") in ("offen", "besetzt", "fremd")


class Phone:
    def _phone_begin(self):
        self._phone = None          # the one call of this device: {"id", "chat", "with", "out", "state": ruft|klingelt|an, "until", "wer", "sdp", "since"}
        self._phone_else = None     # (chat, until): another device of mine calls there
        self._phone_vain = {}       # person → when they rang in vain
        self._phone_gone = []       # calls that are over: a late packet does not bring them back
        self._phone_owed = []       # answers that go out after the fetch
        self._phone_clock = running
        self._phone_new = lambda: secrets.token_hex(8)

    # ------------------------------------------------------------------------------------------ what the app does

    def phone_partner(self, cid):
        """Whom I can call in here, or None."""
        return self._hint_partner(cid)

    def phone_now(self):
        """This device's call, or None: {"id", "chat", "with", "out", "state", "rest"}."""
        with self.lock:
            call = self._phone
            if call and call["state"] == "klingelt" and call["until"] <= self._phone_clock():
                self._phone_over()          # nobody took it: the line says so since it began
                call = None
            return call and {k: call[k] for k in ("id", "chat", "with", "out", "state")} | {"rest": max(0.0, call["until"] - self._phone_clock())}

    def phone_relay(self):
        """For a call I begin: the way into my server's relay, or None (none there, an older server, no net)."""
        try:
            return good_relay(self.server.call("POST", "/v1/anrufe/weiterleitung", {}))
        except LiChatError:
            return None

    def phone_call(self, cid, sdp, kind="ton", relay=None):
        """Rings at the other side → the call's id. Addresses do not go along (phone_ways, once it is taken)."""
        sdp = without_addresses(sdp)
        if kind not in KINDS or not good_sdp(sdp):
            raise LiChatError("Der Anruf ist nicht möglich")
        who = self.phone_partner(cid)
        if not who:
            raise LiChatError("Hier kannst du nicht anrufen")
        if self.phone_now():
            raise LiChatError("Du telefonierst gerade schon")
        self._in_order(cid)
        with self.lock:
            if self._phone:
                raise LiChatError("Du telefonierst gerade schon")
            call = self._phone = {"id": self._phone_new(), "chat": cid, "with": who, "out": True, "state": "ruft",
                                  "until": self._phone_clock() + RING, "wer": None, "since": None}
            self._phone_line(cid, call["id"], self.username, kind)
            self.save()
        if not self._phone_send(cid, {"id": call["id"], "was": "ruf", "art": kind, "sdp": sdp, **({"ueber": relay} if good_relay(relay) else {})}):
            with self.lock:
                if self._phone is call:
                    self._phone_over()
                self._phone_unline(cid, call["id"])
                self.save()
            raise LiChatError("Keine Verbindung zum Server")
        return call["id"]

    def phone_offer(self, id):
        """The caller's description – to be read only once the call is taken."""
        with self.lock:
            return self._phone["sdp"] if self._phone and self._phone["id"] == id and not self._phone["out"] else None

    def phone_offer_relay(self, id):
        """The way into the caller's relay, or None."""
        with self.lock:
            return self._phone.get("ueber") if self._phone and self._phone["id"] == id and not self._phone["out"] else None

    def phone_accept(self, id, sdp):
        """Taken here; my other devices stop ringing. False: too late."""
        sdp = without_addresses(sdp)
        if not good_sdp(sdp):
            return False
        self.phone_now()
        with self.lock:
            call = self._phone
            if not call or call["id"] != id or call["state"] != "klingelt":
                return False
            sure = self._phone_sure(call)
            call.update(state="an", wer=secrets.token_hex(8))
            self._phone_mark(call["chat"], id, "an")
            self._phone_vain.pop(call["with"], None)
            self.save()
        if sure and self._phone_send(call["chat"], {"id": id, "was": "an", "wer": call["wer"], "sdp": sdp}):
            return True
        self.phone_end(id, failed=True)
        return False

    def phone_decline(self, id):
        with self.lock:
            call = self._phone
            if not call or call["id"] != id or call["state"] != "klingelt":
                return False
            self._phone_mark(call["chat"], id, "ab")
            self._phone_over()
            self.save()
        return self._phone_send(call["chat"], {"id": id, "was": "ab"})

    def phone_ways(self, id, ways):
        """Where I can be reached. Nothing goes out before the call was taken."""
        with self.lock:
            call = self._phone
            if not call or call["id"] != id or call["state"] != "an" or not good_ways(ways):
                return False
            sure = self._phone_sure(call)
        if not sure:
            self.phone_end(id, failed=True)
            return False
        return self._phone_send(call["chat"], {"id": id, "was": "weg", "wer": call["wer"], "wege": ways})

    def phone_connected(self, id):
        """From here on we hear each other: the time counts."""
        with self.lock:
            if self._phone and self._phone["id"] == id and not self._phone["since"]:
                self._phone["since"] = self._phone_clock()

    def phone_lasts(self, id):
        with self.lock:
            call = self._phone
            return self._phone_clock() - call["since"] if call and call["id"] == id and call["since"] else None

    def phone_end(self, id, failed=False):
        """Hung up, given up, or [failed]: no connection between the two."""
        with self.lock:
            call = self._phone
            if not call or call["id"] != id:
                return False
            seconds = self._phone_seconds(call)
            if call["state"] == "an":
                self._phone_mark(call["chat"], id, "gescheitert" if failed and not call["since"] else "an", seconds)
            self._phone_over()
            self.save()
        return self._phone_send(call["chat"], {"id": id, "was": "ende", "dauer": seconds})

    # ------------------------------------------------------------------------------------------ inside

    def _phone_seconds(self, call):
        return max(0, int(self._phone_clock() - call["since"])) if call["since"] else 0

    def _phone_sure(self, call):
        """Still the two of us, and no device nobody confirmed: one that came while it rang would learn where I am (Michelle 28.12.)."""
        return self._hint_partner(call["chat"]) == call["with"] and not self.chats[call["chat"]].get("ungefragt")

    def _phone_over(self):
        self._phone_gone = [*self._phone_gone[-49:], self._phone["id"]]
        self._phone = None

    def _phone_send(self, cid, what):
        """Whether it went out. Nothing is kept for later: in a minute it means nothing."""
        try:
            with self.lock:
                targets = self.targets(cid)
                if not targets or cid in (self.profiles.get("aenderungen") or {}) or self._guarded(cid):
                    return False
                if what["was"] in ("an", "weg") and not (self._phone and self._phone_sure(self._phone)):          # once more, now that nothing can come between
                    return False
                packet = self._encrypted(cid, {"t": "anruf", **what})
                self.save()
            self._post(targets, b64(MLS + bytes(packet)))
            return True
        except LiChatError:
            return False

    def _phone_answer(self):
        """After a fetch: what is owed to a caller."""
        while self._phone_owed:
            cid, what = self._phone_owed.pop(0)
            self._phone_send(cid, what)

    def _phone_line(self, cid, id, who, kind, how="offen"):
        # the number only for „gelesen bis hierher“: find_message leaves it out, so nobody edits, answers or takes back this line
        line = {"from": who, "system": True, "at": int(time.time()), "mid": id, "anruf": {"id": id, "art": kind, "stand": how}}
        line["text"] = line_text(line["anruf"], who == self.username)
        self.chats[cid]["messages"].append(line)

    def _phone_find(self, cid, id):
        return next((m for m in reversed(self.chats[cid]["messages"][-200:]) if (m.get("anruf") or {}).get("id") == id), None)

    def _phone_mark(self, cid, id, how, seconds=0):
        line = self._phone_find(cid, id)
        if line:
            line["anruf"]["stand"] = how
            if seconds:
                line["anruf"]["dauer"] = seconds
            line["text"] = line_text(line["anruf"], line["from"] == self.username)

    def _phone_unline(self, cid, id):
        line = self._phone_find(cid, id)
        if line:
            self.chats[cid]["messages"].remove(line)

    def _phone_knows(self, cid):
        """Only people I know ring: contacts, where I wrote myself, and whom I have called."""
        return self.known(cid) or any(m.get("from") == self.username and m.get("anruf") for m in self.chats[cid]["messages"])

    def _heard_phone(self, cid, sender, data, age):
        """Under the lock; [age]: seconds since my server got it. "phone": klingelt | kreuz | verpasst | an | weg | ab | besetzt | ende | woanders."""
        id, what = data.get("id"), data.get("was")
        if not isinstance(id, str) or not ID.fullmatch(id) or is_fedi_id(cid):
            return []
        me = sender == self.username
        call = self._phone if self._phone and self._phone["id"] == id and self._phone["chat"] == cid else None
        news = {"chat": cid, "id": id, "from": sender}
        if what == "ruf":
            return self._phone_rings(cid, sender, data, max(0, age), news)
        if not me and sender != self._hint_partner(cid):
            return []
        if what == "an":
            wer = data.get("wer")
            if not isinstance(wer, str) or not ID.fullmatch(wer):
                return []
            if me:
                if call and call["state"] == "klingelt":          # another device of mine took it
                    self._phone_mark(cid, id, "an")
                    self._phone_over()
                    return [{**news, "phone": "woanders"}]
                if not call:
                    self._phone_mark(cid, id, "an")
                return []
            if not call:
                line = self._phone_find(cid, id)
                if line and line["from"] == self.username and id not in self._phone_gone:
                    self._phone_mark(cid, id, "an")               # another device of mine called
                return []
            if not call["out"] or call["state"] != "ruft":
                return []                                         # a second device of theirs was slower: phone_ways tells it
            if call["until"] <= self._phone_clock() or not good_sdp(data.get("sdp")):
                self._phone_mark(cid, id, "gescheitert")
                self._phone_over()
                self._phone_owed.append((cid, {"id": id, "was": "ende", "dauer": 0}))
                return [{**news, "phone": "ende"}]
            call.update(state="an", wer=wer)
            self._phone_mark(cid, id, "an")
            return [{**news, "phone": "an", "sdp": data["sdp"]}]
        if what == "weg":
            if me or not call or call["state"] != "an" or not good_ways(data.get("wege")):
                return []
            if data.get("wer") != call["wer"]:
                if call["out"]:
                    return []
                self._phone_over()                                # two of my devices took it, the other one was first
                return [{**news, "phone": "woanders"}]
            return [{**news, "phone": "weg", "wege": data["wege"]}]
        if what in ("ab", "besetzt"):
            if me:
                if call and call["state"] == "klingelt" and what == "ab":
                    self._phone_mark(cid, id, "ab")
                    self._phone_over()
                    return [{**news, "phone": "woanders"}]
                if not call and what == "ab":
                    self._phone_mark(cid, id, "ab")
                return []
            line = self._phone_find(cid, id)
            if line and line["from"] == self.username and line["anruf"]["stand"] == "offen" and (not call or call["state"] == "ruft"):
                self._phone_mark(cid, id, what)
                if call:
                    self._phone_over()
                    return [{**news, "phone": what}]
            return []
        if what == "ende":
            seconds = data.get("dauer")
            seconds = min(seconds, 7 * 86400) if type(seconds) is int and seconds > 0 else 0
            if me or not call:
                line = self._phone_find(cid, id)
                if not call and line and line["anruf"]["stand"] == "an" and not line["anruf"].get("dauer"):
                    self._phone_mark(cid, id, "an", seconds)      # on another device of mine
                if self._phone_else and self._phone_else[0] == cid and me:
                    self._phone_else = None
                return []
            if call["state"] == "an":
                self._phone_mark(cid, id, "an", self._phone_seconds(call))
            elif call["out"]:
                return []                                         # not theirs to end before they took it
            self._phone_over()
            return [{**news, "phone": "ende"}]
        return []

    def _phone_rings(self, cid, sender, data, age, news):
        id, kind, now, rest = data["id"], data.get("art"), self._phone_clock(), RING - age
        if self._phone_find(cid, id) or id in self._phone_gone or kind not in KINDS or not good_sdp(data.get("sdp")):
            return []
        if sender == self.username:
            self._phone_line(cid, id, sender, kind)               # called on another device of mine
            self._phone_else = (cid, now + rest) if rest > 0 else None
            return [{"chat": None, "settings": True}]
        if self._hint_partner(cid) != sender:
            return []
        mine, crossed = self._phone, False
        if rest > 0 and mine and mine["chat"] == cid and mine["out"] and mine["state"] == "ruft":
            if mine["id"] < id:                                   # both at once: the smaller one goes on, the other side takes it
                self._phone_gone = [*self._phone_gone[-49:], id]
                return []
            self._phone_unline(cid, mine["id"])
            self._phone_over()
            mine, crossed = None, True
        if rest > 0 and self._phone_else and self._phone_else[0] == cid and self._phone_else[1] > now:
            return []                                             # my other device has just called there: the two find each other
        knows = self._phone_knows(cid) or crossed
        self._phone_line(cid, id, sender, kind, "offen" if knows else "fremd")
        muted = bool(self.chats[cid].get("stumm"))
        vain = [t for t in self._phone_vain.get(sender, []) if now - t < TRIES_S]
        self._phone_vain[sender] = [*vain, now][-TRIES:]
        if not crossed and (rest <= 0 or not knows or muted or len(vain) >= TRIES):
            return [{**news, "phone": "verpasst", "melden": knows and not muted and len(vain) < TRIES}]
        if mine:
            self._phone_owed.append((cid, {"id": id, "was": "besetzt"}))
            return [{**news, "phone": "verpasst", "melden": True}]
        self._phone = {"id": id, "chat": cid, "with": sender, "out": False, "state": "klingelt", "until": now + rest, "wer": None,
                       "since": None, "sdp": data["sdp"], "ueber": good_relay(data.get("ueber"))}
        return [{**news, "phone": "kreuz" if crossed else "klingelt"}]
