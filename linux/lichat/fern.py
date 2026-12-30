"""People on other servers, „max@b.example“ (8cfc426b, docs/SERVERVERBUND.md, step 4) – a part of Account (account.py); the twin
of Fern.kt.

The app talks to its own server only; that one passes on. To the app a person from elsewhere is „max@b.example“ everywhere and
their device „<id>@b.example“, so a list of receivers stays a flat list and only _post takes it apart.
  * delivery key: whoever has it may write to a person from outside. Mine is made by the app; the servers know its hash. It is in my
    contact code and goes along in conversations with people elsewhere ({"t": "zustellung"}); a new one when I block somebody there.
  * in such a conversation the list of devices says whole names and bare ids (_on_wire), each side reads them its own way (_from_wire).
  * the order of changes is kept by the server of whoever began the conversation ("ordnung", fixed with the first list after
    joining; whoever was in the group before knows it, and no member can move it)
  * an attachment stays on the server of whoever sent it (info["ort"], for one from elsewhere); mine passes it through (_kept_at).
  * a group: whoever takes somebody in passes on the delivery keys known here (in the roster); everybody says their own again when somebody
    is new (_tell_my_key). Until a key is there, packets for that person wait here (profiles["ohne_schluessel"]) – never lost: the
    group would fall apart for them.
"""

import functools
import contextlib
import hashlib
import os
import re
import secrets
import time
import urllib.parse

from .account import WELCOME, LiChatError, b64, lichat_core, refused, unb64

ONE_DAY = 24 * 3600
GIVE_UP_S = 30 * ONE_DAY        # the server keeps it no longer
ADDRESS = re.compile(r"[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})+(:[0-9]{1,5})?")
KEY = re.compile(r"[0-9a-f]{64}")
NOT_READY = "{name} braucht erst ein neueres LiChat und muss es einmal öffnen. Danach geht es in einer Gruppe mit Personen auf anderen Servern."
NOT_THERE = "{name} bekommt deine Nachrichten hier gerade nicht. Der Server {address} nimmt sie nicht an."
KEY_COMES = "Der Schlüssel von {name} ist noch unterwegs. Versuch es gleich noch einmal."
NOT_CHECKED = "Die Geräte von {name} lassen sich gerade nicht prüfen, der Server {address} antwortet nicht. Du kannst hier schreiben, sobald er wieder da ist."
# Not all of their devices: one forgotten in a drawer would close the group for good – whoever it belongs to can take it out.
ONE_NOT_READY = "Ein Gerät von {name} hat noch kein neueres LiChat. {name} kann LiChat dort einmal öffnen oder das Gerät unter Einstellungen › Geräte herausnehmen."
MINE_NOT_READY = "Ein anderes Gerät von dir hat noch kein neueres LiChat. Öffne LiChat dort einmal, oder nimm es unter Einstellungen › Geräte heraus."
# Packets that wait here: no delivery key yet, or no room in the mailbox. What does not fit is never dropped in silence (ba381c32): a message
# is „Nicht gesendet“ and goes out later, anything else is said in the chat (it may use twice as much), a change of keys always fits.
# For tests: LICHAT_WARTESCHLANGE="5" (packets) or "5,20000" (packets, bytes).
def most(text):
    count, _, size = (text or "").partition(",")
    return int(count) if count.isdigit() and int(count) else 1000, int(size) if size.isdigit() and int(size) else 12 << 20


MOST_KEPT, MOST_BYTES = most(os.environ.get("LICHAT_WARTESCHLANGE"))
# The core reads at most 1000 packets of one sender that lie behind a gap. Before that new keys are made, they count from the start.
MOST_MISSED = 800
FULL_BOX = "Das Postfach von {name} ist voll. Die Nachricht geht hinaus, sobald dort wieder Platz ist."
GONE = "{name} ist nicht mehr in diesem Gespräch. Die Nachricht ist dort nicht angekommen."
FULL_NOTE = "Das Postfach von {name} ist voll. Was du hier änderst, kommt dort gerade nicht an."
NEED_CODE = "Um „{name}“ zu schreiben, brauchst du den Kontakt-Code dieser Person. Lass ihn dir zeigen oder schicken."
OLD_CODE = "Der Kontakt-Code von „{name}“ gilt nicht mehr. Lass dir einen neuen geben."
REFUSED = "„{name}“ nimmt gerade keine Nachrichten von dir an. Lass dir den Kontakt-Code noch einmal geben."


def far(name):
    return "@" in name


def split_far(names):
    """["1", "2@b.example"] → (["1"], {"b.example": ["2"]})"""
    here, there = [], {}
    for name in names:
        short, _, address = name.partition("@")
        if address:
            there.setdefault(address, []).append(short)
        else:
            here.append(name)
    return here, there


def odd(name, detail=None):
    server = f"Der Server {name.rpartition('@')[2]}" if far(name) else "Der Server"
    return LiChatError(f"{server} hat unverständlich geantwortet. Versuch es später noch einmal.", detail=detail)


@contextlib.contextmanager
def understood(name):
    """Around reading what another server says: rubbish is a plain sentence, not an error in the program (3fb44499)."""
    try:
        yield
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise odd(name, repr(error)) from None


def hashed(key):
    return hashlib.sha256(bytes.fromhex(key)).hexdigest()


class NoRoom(LiChatError):
    """Somebody has it on none of their devices; the others got it."""


class CodeNeeded(LiChatError):
    """Nothing of that person known yet: the app offers to ask them (anfragen.py)."""

    def __init__(self, name):
        super().__init__(NEED_CODE.format(name=name))
        self.name = name


class Elsewhere:
    @property
    def connected(self):
        """Whether my server passes on to others."""
        return bool(self.profiles.get("verbund") and self.device.home)

    @functools.cached_property
    def _full(self):
        """{device: (when to try again, the pause)}: mailboxes without room."""
        return {}

    _kept_sent = (0, 0)             # since when, how many packets from the queue

    @property
    def _their_keys(self):
        return self.profiles.setdefault("zustellschluessel", {})

    def _is_far(self, cid):
        """A conversation with somebody on another server – or begun by somebody there who has left since: its order is still kept there."""
        return self.chats.get(cid, {}).get("ordnung", self.device.home) != self.device.home or any(far(u) for u in self.chats.get(cid, {}).get("roster", {})) or (cid in self._groups() and any(map(far, self.members(cid))))

    @staticmethod
    def _kept_at(info, end=""):
        """Where an attachment is: on my server, or passed through from the one of whoever sent it."""
        if info.get("ort"):
            return f"/v1/fern/anhaenge/{info['id']}{end}?adresse={urllib.parse.quote(info['ort'], safe='')}"
        return f"/v1/anhaenge/{info['id']}{end}"

    def waits(self, message):
        """Whether one of my messages still waits for another server, or for room in a mailbox."""
        return bool(message.get("fern_wartet"))

    # ------------------------------------------------------------------------------------------ asking and sending

    def _ask_far(self, what, name, **more):
        key = self._their_keys.get(name)
        if not key:
            together = any(name in self.chats.get(cid, {}).get("roster", {}) or name in self.members(cid) for cid in self._groups())
            raise LiChatError(KEY_COMES.format(name=self.display(name))) if together else CodeNeeded(name)
        return self.server.call("POST", f"/v1/fern/{what}", {"name": name, "schluessel": key, **more})

    def _not_checked(self, name, error):
        """Why nothing can be written in a group I just came into: the list of somebody's devices is not to be had."""
        return LiChatError(NOT_CHECKED.format(name=self.display(name), address=name.partition("@")[2]), status=error.status) if far(name) and error.status >= 500 else error

    def _directory_far(self, name):
        address, answer = name.partition("@")[2], self._ask_far("geraete", name)
        with understood(name):
            devices = {f"{d['device']}@{address}": unb64(d["identity"]) for d in answer["devices"]}
        return devices

    def _remember_all(self, chat):
        """Whose devices these are: whoever is out of the group still has to hear so."""
        for name in filter(far, chat["roster"]):
            self.profiles.setdefault("fern_personen", {}).update({d: name for d in chat["roster"][name]})

    def _devices_of(self, name):
        """The devices of somebody who left; their server may be off right now."""
        try:
            return list(self.directory(name))
        except LiChatError:
            known = [d for d, n in (self.profiles.get("fern_personen") or {}).items() if n == name]
            if not far(name) or not known:
                raise
            return known

    def _packages_of(self, name, device=None, whole=False):
        """Claimed key packages: [(device, package)]. [whole]: those with the whole address, also of people here."""
        if far(name):
            address = name.partition("@")[2]
            more = {"device": device.partition("@")[0]} if device else {}
            answer = self._ask_far("schluesselpakete", name, **more)
            with understood(name):
                return [(f"{i['device']}@{address}", unb64(i["key_package"])) for i in answer["key_packages"]]
        body = {**({"device": device} if device else {}), **({"ganz": True} if whole else {})}
        return [(i["device"], unb64(i["key_package"])) for i in
                self.server.call("POST", f"/v1/key-packages/{urllib.parse.quote(name)}", body)["key_packages"]]

    def _whose(self, device):
        for chat in self.chats.values():
            for name, devices in chat.get("roster", {}).items():
                if device in devices:
                    return name
        return (self.profiles.get("fern_personen") or {}).get(device)

    def _room_here(self, size, much=1):
        kept = self.profiles.get("ohne_schluessel") or []
        return not kept or len(kept) < MOST_KEPT * much and sum(len(e["blob"]) for e in kept) + size <= MOST_BYTES * much

    def _post(self, to, blob, status=None, kind=None):
        """A packet to these devices, wherever they are → the server's answer; {"wartet": [address]}: not there yet, my server keeps
        trying; {"abgelehnt": [device]}: their server does not take it from me; {"aufgehoben": [device]}: no room there right now, it
        waits here; {"kein_platz": [device]}: not here either, they do not get it. [status]: whose key it is – taken back if that goes.
        [kind]: "nachricht" – the caller marks it; "leise" – worth no word (a receipt, „tippt“); "muss" – always kept, as a change of keys is."""
        self._send_kept()           # what waited goes first
        here, there = split_far(to)
        behind = {d for e in self.profiles.get("ohne_schluessel") or [] for d in e["to"]}
        first, held = [d for d in here if d not in behind], [d for d in here if d in behind]
        parts, no_key, nobody = self._parts(there, behind) if there else ([], [], [])
        answer = {"unknown": [], "full": []}
        if first or parts:
            answer = self.server.call("POST", "/v1/messages", {"to": first, "blob": blob, **({"fern": parts} if there else {})})
            held += self._no_room(answer, first, parts)
        left_out = []
        if no_key or held:
            with self.lock:
                cid, change = self._about_packet(blob)
                if not (kind == "muss" or change or self._room_here(len(blob), 1 if kind else 2)):
                    left_out, no_key, held = sorted(no_key + held), [], []
                    self._count_missed(cid, left_out)
                    if kind is None:
                        self._say_full(cid, left_out)
                    self.save()
        if no_key or held:
            with self.lock:
                kept = self.profiles.setdefault("ohne_schluessel", [])
                partly = bool(parts or set(first) - set(held))
                kept.append({"to": no_key + held, "blob": blob, "seit": int(time.time()), **({"status": status, "teil": partly} if status else {})})
                if kind is None and cid in self.chats:
                    self.chats[cid].pop("voll_gesagt", None)
                self.save()
        return {**answer, "abgelehnt": (answer.get("abgelehnt") or []) + nobody, "aufgehoben": held, "kein_platz": left_out,
                "wartet": sorted(set(answer.get("wartet") or []) | {d.partition("@")[2] for d in no_key + held if far(d)})}

    def _shut(self, cid):
        """Nothing would get to anybody there: their packets wait here, and no more fit."""
        with self.lock:
            behind = {d for e in self.profiles.get("ohne_schluessel") or [] for d in e["to"]}
            return bool(behind) and set(self.targets(cid)) <= behind and not self._room_here(2000)

    @staticmethod
    def _about_packet(blob):
        """(its conversation, whether nothing after it can be read without it)"""
        packet = unb64(blob)
        if packet[:1] == WELCOME:
            return None, True
        try:
            conversation, _, change = lichat_core.Device.about(packet[1:])
            return bytes(conversation).hex(), change
        except Exception:
            return None, False

    def _count_missed(self, cid, devices):
        """These devices do not get a packet of mine (under the lock): counted until the keys change, see _close_gaps."""
        if cid in self.chats and devices:
            gaps = self.chats[cid].setdefault("luecken", {})
            for device in devices:
                gaps[device] = gaps.get(device, 0) + 1

    def _close_gaps(self, only=None):
        """New keys before somebody missed so much that they could not read what comes after it."""
        for cid, chat in list(self.chats.items()):
            if only not in (None, cid) or max((chat.get("luecken") or {}).values(), default=0) < MOST_MISSED or chat.get("removed") or cid not in self._groups():
                continue
            try:
                self._change(cid, lambda: {"commit": self.device.update_keys(bytes.fromhex(cid)), "roster": self.chats[cid]["roster"], "rest": self.targets(cid)})
            except LiChatError:
                pass                             # with the next fetch

    def _say_full(self, cid, devices):
        """A reaction, a new name … does not get there: one grey line, once until something fits again. Under the lock."""
        chat = self.chats.get(cid)
        if chat is None or chat.get("intern"):
            return
        said = chat.setdefault("voll_gesagt", [])
        for name in sorted({self._whose(d) for d in devices} - {None, self.username, *said}):
            said.append(name)
            line = self._system(chat, FULL_NOTE.format(name=self.display(name)))
            self._aside.append({"chat": cid, "system": line["text"]})

    # A message that did not fit: message["kein_platz"] = {"an": [devices without it], "ganz": [people who have it on none], "da": somebody has it}; its place in the
    # order is in profiles["nicht_gepasst"] = [[cid, mid]]. It is written once more for those devices only – the others have it.

    def _still_without(self, cid, message):
        """The devices that lack it, as things are now: somebody without it may have other devices meanwhile."""
        roster, lacks = self.chats[cid]["roster"], message.get("kein_platz") or {}
        now = set(self.targets(cid))
        return (set(lacks.get("an") or []) & now) | {d for name in lacks.get("ganz") or [] for d in roster.get(name) or [] if d in now}

    def _without(self, cid):
        """Devices that still lack an older message here: a newer one goes behind it. Under the lock."""
        waiting = [mid for c, mid in self.profiles.get("nicht_gepasst") or [] if c == cid]
        if not waiting:
            return set()
        messages = {m.get("mid"): m for m in self.chats[cid]["messages"]}
        return {d for mid in waiting if messages.get(mid) and self._may_leave(cid, messages[mid]) for d in self._still_without(cid, messages[mid])}

    def _not_fitted(self, cid, message, refused, unknown=(), again=False):
        """Notes who did not get it → whether somebody has it on none of their devices. Under the lock."""
        waiting, place = self.profiles.setdefault("nicht_gepasst", []), [cid, message["mid"]]
        lacked = message.pop("kein_platz", None) or {}
        before = lacked.get("ganz") or []
        if not refused:
            if place in waiting:
                waiting.remove(place)
            return False
        nowhere = sorted(name for name, devices in self.chats[cid]["roster"].items() if name != self.username and set(devices) & set(refused)
                         and set(devices) <= set(refused) | set(unknown) and (not again or name in before))
        there = lacked.get("da") or any(name != self.username and name not in nowhere and set(devices) - set(unknown) for name, devices in self.chats[cid]["roster"].items())
        message["kein_platz"] = {"an": sorted(refused), "ganz": nowhere, "da": bool(there)}
        if place not in waiting:
            waiting.append(place)
        return bool(nowhere)

    def _send_refused(self, cid=None, mid=None):
        """What did not fit, the oldest first: a device that still has no room for it gets none of the later ones in that chat either.
        [mid]: tapped – also after thirty days."""
        if not self.profiles.get("nicht_gepasst") or not self._refused_turn.acquire(blocking=False):
            return
        try:
            now, shut, known = time.time(), {}, {}
            for place in [p for p in self.profiles["nicht_gepasst"] if cid in (None, p[0])]:
                c, m = place
                with self.lock:
                    chat = self.chats.get(c)
                    if chat is None or chat.get("removed"):
                        self.profiles["nicht_gepasst"].remove(place)
                        continue
                    if c not in known:
                        known[c] = {each.get("mid"): each for each in chat["messages"]}
                    message = known[c].get(m)
                    missing = self._still_without(c, message) if message and self._may_leave(c, message) else set()
                    if not missing or m != mid and message["at"] < now - GIVE_UP_S:
                        self.profiles["nicht_gepasst"].remove(place)
                        if message and not missing:              # whoever lacked it is not here any more
                            if not self._may_leave(c, message) or (message.get("kein_platz") or {}).get("da") or message.get("status") != "fehler":
                                message.pop("kein_platz", None)
                                if message.get("status") == "fehler" and self._may_leave(c, message):
                                    message["status"] = "gesendet"
                        elif message and message.get("status") != "fehler":
                            message.pop("kein_platz", None)      # a device nobody has used for thirty days; the person has it
                        self.save()
                        continue
                    behind = {d for e in self.profiles.get("ohne_schluessel") or [] for d in e["to"]}
                    ready = missing - shut.setdefault(c, set())
                    at_once = {d for d in ready if d not in behind and self._full.get(d, (0, 0))[0] <= now}
                    payload = self._again_payload(message)
                    if not self._room_here(3 * len(self._payload(payload)) // 2 + 2000):
                        ready = at_once
                    if not ready:
                        shut[c] |= missing
                        continue
                    if at_once and not self._kept_turn(now):
                        return
                try:
                    self._deliver(c, message, payload, (ready, missing - ready))
                except NoRoom:
                    pass
                except LiChatError:
                    shut[c] |= missing
                if c in shut:
                    shut[c] |= set((message.get("kein_platz") or {}).get("an") or [])
        finally:
            self._refused_turn.release()

    def _no_room(self, answer, here, parts):
        """Which of the devices just written to have a full mailbox: asked again after a minute, later every quarter of an hour."""
        full = set(answer.get("full") or [])
        for device in [*here, *(f"{d}@{p['adresse']}" for p in parts for d in p["to"])]:
            if device in full:
                pause = min(2 * self._full.get(device, (0, 30))[1], 900)
                self._full[device] = (time.time() + pause, pause)
            else:
                self._full.pop(device, None)
        return sorted(full)

    def _parts(self, there, waiting=()):
        """[waiting]: devices for which something older still waits here: this goes behind it. → ([{adresse, schluessel, to}], devices whose delivery key is not known yet, devices of nobody here)"""
        parts, no_key, nobody = {}, [], []
        for address, devices in there.items():
            for device in devices:
                name = self._whose(f"{device}@{address}")
                key = self._their_keys.get(name)
                if key and f"{device}@{address}" not in waiting:
                    parts.setdefault((address, key), []).append(device)
                else:
                    (no_key if name else nobody).append(f"{device}@{address}")
        return [{"adresse": a, "schluessel": k, "to": d} for (a, k), d in parts.items()], no_key, nobody

    def _send_kept(self):
        """Packets that waited for a delivery key or for room, in order for each device. A device that still cannot get the oldest
        gets none of the later ones either: without a change of keys in between it could not read them."""
        if not self.profiles.get("ohne_schluessel"):
            return
        with self.lock:
            now = time.time()
            limit, blocked, given_up = now - GIVE_UP_S, {d for d, (due, _) in self._full.items() if due > now}, False
            try:
                for entry in list(self.profiles["ohne_schluessel"]):
                    here, there = split_far(entry["to"])
                    first = [d for d in here if d not in blocked]
                    parts, still, _ = self._parts(there, blocked)
                    still += [d for d in here if d in blocked]
                    old = entry["seit"] <= limit
                    if not first and not parts and not old:
                        blocked |= set(still)
                        continue
                    if first or parts:
                        if not self._kept_turn(now):
                            return
                        if entry.get("status"):
                            entry["teil"] = True            # some of their devices may have it from here on
                        try:
                            answer = self.server.call("POST", "/v1/messages", {"to": first, "blob": entry["blob"], **({"fern": parts} if parts else {})})
                            still += self._no_room(answer, first, parts)
                        except LiChatError as error:
                            if not refused(error):
                                return                  # with the next one, in the same order
                    blocked |= set(still)
                    entry["to"] = still
                    if not still or old:
                        self.profiles["ohne_schluessel"].remove(entry)
                        given_up |= bool(still)
            finally:
                self.save()
        if given_up:
            self._give_up()

    def _kept_turn(self, now):
        """My server takes 300 packets in ten minutes from me: a third stays free for what is written now."""
        begun, count = self._kept_sent
        if now - begun > 600:
            begun, count = now, 0
        self._kept_sent = (begun, count + 1)
        return count < 200

    def _say_refused(self, cid, answer):
        """Somebody in a group does not get it although the others do: one grey line, once."""
        gone = set(answer.get("abgelehnt") or [])
        with self.lock:
            chat = self.chats[cid]
            now = sorted(n for n, d in chat["roster"].items() if far(n) and d and set(d) <= gone)
            for name in now:
                if name not in chat.get("abgewiesen", []):
                    line = self._system(chat, NOT_THERE.format(name=self.display(name), address=name.partition("@")[2]))
                    self._aside.append({"chat": cid, "system": line["text"]})
            if now or chat.get("abgewiesen"):
                chat["abgewiesen"] = now
                self.save()

    def _check_refused(self, cid, answer):
        """Nobody got it: that is said, the message stays „nicht gesendet“."""
        gone = set(answer.get("abgelehnt") or [])
        if gone:
            others = {n: set(d) for n, d in self.chats[cid]["roster"].items() if n != self.username and d}
            if others and all(d <= gone for d in others.values()):
                raise LiChatError(REFUSED.format(name=self.display(sorted(others)[0])))

    def _give_up(self):
        """What another server did not take for thirty days is not there any more: „Nicht gesendet“."""
        limit = time.time() - GIVE_UP_S
        with self.lock:
            changed = False
            for chat in self.chats.values():
                for m in chat["messages"]:
                    if m.get("fern_wartet") and m.get("gesendet", m["at"]) < limit:
                        m.pop("fern_wartet")
                        if not m.get("zugestellt") and not m.get("gelesen") and not m.get("zurueckgerufen"):
                            m["status"] = "fehler"
                        changed = True
            if changed:
                self.save()

    # ------------------------------------------------------------------------------------------ conversations

    def _whole_name(self, username):
        return username if far(username) else f"{username}@{self.device.home}"

    def _on_wire(self, cid, devices):
        """My list of devices as everybody can read it, whatever server they are on."""
        if not any(map(far, devices)) and not self._is_far(cid):
            return devices
        return {self._whole_name(name): [d.partition("@")[0] for d in ids] for name, ids in devices.items()}

    def _from_wire(self, cid, devices):
        out = {}
        for name, ids in devices.items():
            address = str(name).partition("@")[2]
            if not address or not isinstance(ids, list) or not all(isinstance(d, str) and "@" not in d for d in ids):
                return {}                       # fits nobody: not taken over
            mine = address == self.device.home
            out[name.partition("@")[0] if mine else name] = [d if mine else f"{d}@{address}" for d in ids]
        return out

    def _outward(self, cid, payload):
        """Names inside a message, for a conversation with somebody elsewhere."""
        if not self._is_far(cid):
            return payload
        if payload.get("t") == "roster":
            order = self.chats[cid].get("ordnung") or self.device.home
            self.chats[cid]["schluessel_weiter"] = sorted(self._keys_of(payload["devices"]))
            return {**payload, "devices": self._on_wire(cid, payload["devices"]), "ordnung": order,
                    "schluessel": self._keys_of(payload["devices"])}
        if payload.get("t") == "umfrage_ende":
            return {**payload, "stand": {self._whole_name(name): vote for name, vote in payload["stand"].items()}}
        quote = payload.get("antwort")
        if isinstance(quote, dict) and quote.get("from"):
            return {**payload, "antwort": {**quote, "from": self._whole_name(quote["from"])}}
        return payload

    def _inward(self, cid, data):
        order = data.get("ordnung")
        joining = self.chats[cid].get("ordnung_offen") and isinstance(order, str)        # nobody from elsewhere may be left in it
        if not self._is_far(cid) and not (data.get("t") == "roster" and joining):
            return data
        if data.get("t") == "schluessel":
            self._told_keys(cid, data)
        if data.get("t") == "roster":
            devices = data.get("devices")
            self._told_keys(cid, data)
            return {**data, "devices": self._from_wire(cid, devices) if isinstance(devices, dict) else {}}
        if data.get("t") == "umfrage_ende" and isinstance(data.get("stand"), dict):
            home = "@" + (self.device.home or "")
            return {**data, "stand": {name.removesuffix(home): vote for name, vote in data["stand"].items()}}
        quote = data.get("antwort")
        if isinstance(quote, dict) and isinstance(quote.get("from"), str):
            name, _, address = quote["from"].partition("@")
            return {**data, "antwort": {**quote, "from": name if address == self.device.home else quote["from"]}}
        return data

    def _keys_of(self, names):
        mine = (self.profiles.get("zustellung") or {}).get("schluessel")
        keys = {self._whole_name(n): mine if n == self.username else self._their_keys.get(n) for n in names}
        return {n: k for n, k in keys.items() if k}

    def _told_keys(self, cid, data):
        """Delivery keys of the others in a group, by whoever brought us together: only as long as they have not told me themselves."""
        keys, members = data.get("schluessel"), self.members(cid)
        for name, key in keys.items() if isinstance(keys, dict) else ():
            if name in members and far(name) and isinstance(key, str) and KEY.fullmatch(key):
                self._their_keys.setdefault(name, key)

    def _pass_on_keys(self):
        """I brought somebody in and learned another one's key only afterwards (two people were taken in at the same moment, by two
        others): those two cannot reach each other, so I tell."""
        for cid in self._open_chats():
            chat = self.chats[cid]
            if time.time() - chat.get("gebracht", 0) > GIVE_UP_S or not self._is_far(cid):
                continue
            with self.lock:
                keys = self._keys_of(self.members(cid))
                told = chat.get("schluessel_weiter")
            if told is None or set(keys) - set(told):
                if told is not None:
                    self._group_message(cid, {"t": "schluessel", "schluessel": keys})
                with self.lock:
                    chat["schluessel_weiter"] = sorted(keys)
                    self.save()

    def _take_order(self, cid, sender, key, order):
        """With a list of devices that fits (under the lock): whose server keeps the order of changes."""
        chat = self.chats[cid]
        inviter = chat.get("ordnung_offen")
        if inviter:
            if inviter not in (True, b64(key)):          # True: from 1.0.51
                return []
            chat.pop("ordnung_offen")
            if not chat.get("ordnung") and isinstance(order, str) and ADDRESS.fullmatch(order):
                chat["ordnung"] = order
        elif order is not None and order != (chat.get("ordnung") or self.device.home):
            # in the conversation: whoever is in it with them should know
            line = self._system(chat, f"{self.display(sender)} wollte die Gruppe an einen anderen Server binden – nicht übernommen")
            return [{"chat": cid, "system": line["text"]}]
        return []

    def _all_ready(self, cid):
        """Before the first person from elsewhere comes into a group: everybody in it has the whole address there, and a LiChat that can
        write to other servers. Raises with the name of whoever has not."""
        self._addresses_taken = 0
        self._address_later.pop(cid, None)
        self._take_addresses()                # me, if I have not yet
        with self.lock:
            short = {bytes(k) for k in self.device.without_address(bytes.fromhex(cid))}
            people = [(n, bytes(k)) for n, k in self.device.identities(bytes.fromhex(cid))]
        for name in sorted({n for n, _ in people}):
            listed = self.server.call("GET", f"/v1/users/{urllib.parse.quote(name)}")["devices"]
            ready = {unb64(d["identity"]) for d in listed if d.get("verbund")}
            theirs = [k in short or k not in ready for n, k in people if n == name]
            if any(theirs):
                raise LiChatError(MINE_NOT_READY if name == self.username else (NOT_READY if all(theirs) else ONE_NOT_READY).format(name=self.display(name)))

    def _invite(self, conversation, people):
        """The core's invitation, with the names the packages were asked for where somebody is elsewhere. [people]: [(name, package)];
        [conversation]: None: a new one."""
        whole = any(far(n) for n, _ in people) or (conversation and self._is_far(conversation.hex()))
        packages = [(self._whole_name(n), p) for n, p in people] if whole else [p for _, p in people]
        if conversation is None:
            return self.device.start_conversation_with_others(packages) if whole else self.device.start_conversation(packages)
        return self.device.add_others(conversation, packages) if whole else self.device.add_members(conversation, packages)

    def _order(self, cid, listing, question, again=False):
        """The list of changes of this conversation, wherever it is kept."""
        address = self.chats[cid].get("ordnung")
        end = f"{bytes(listing).hex()}{'/nachholen' if again else ''}"
        if not address or address == self.device.home:
            return self.server.call("POST", f"/v1/ordnung/{end}", question)
        answer = self.server.call("POST", f"/v1/fern/ordnung/{end}", {"adresse": address, **question})
        with understood("@" + address):
            if answer.get("dran") is not True and (answer["aenderung"] is not None or not again):
                unb64(answer["aenderung"])
        return answer

    # ------------------------------------------------------------------------------------------ delivery keys

    def _keep_elsewhere(self):
        """After each fetch; most of it once my server is connected with others."""
        if not self.connected:
            self._send_kept()           # a mailbox may have been full
            self._send_refused()
            self._close_gaps()
            return
        self._keep_my_key()
        self._tell_my_key()
        self._pass_on_keys()
        self._send_kept()
        self._send_refused()
        self._close_gaps()
        self._give_up()
        self._keep_requests()

    def _keep_whole_supply(self):
        from .account import ABLE, SUPPLY
        if self.profiles.get("vorrat_ganz") == self.device.home and self.profiles.get("ganz_kann") == ABLE:
            return
        with self.lock:
            packages, reserve = self.device.key_packages_for_others(SUPPLY), self.device.last_resort_key_package_for_others()
            self.save()
        self.server.call("POST", "/v1/key-packages", {"key_packages": [b64(p) for p in packages], "ersetzen": True, "ganz": True})
        self.server.call("PUT", "/v1/key-packages/last-resort", {"key_package": b64(reserve), "ganz": True})
        with self.lock:
            self.profiles["vorrat_ganz"], self.profiles["ganz_kann"] = self.device.home, ABLE
            self.save()

    def _keep_my_key(self):
        """The server has my delivery key. Another device of mine was quicker: it tells me; if it never does, a new one."""
        now, waiting = time.time(), self.profiles.get("zustellung_warten")
        coming, mine = self.profiles.get("zustellung_neu"), self.profiles.get("zustellung")
        if waiting and not coming:
            if now - waiting < ONE_DAY:
                return
        elif mine and not coming and now - self._key_checked < ONE_DAY:
            return
        if not coming and (waiting or not mine):
            coming = {"schluessel": secrets.token_hex(32), "seit": int(now)}
            with self.lock:
                self.profiles["zustellung_neu"] = coming          # kept first: the answer may get lost
                self.save()
        key = coming or mine
        body = {"schluessel": hashed(key["schluessel"]), "statt": hashed(mine["schluessel"]) if coming and mine else None, "ersetzen": bool(waiting)}
        try:
            self.server.call("PUT", "/v1/zustellschluessel", body)
        except LiChatError as error:
            if error.status != 409:
                raise
            with self.lock:
                self.profiles.pop("zustellung_neu", None)
                self.profiles["zustellung_warten"] = int(now)
                self.save()
            return
        self._key_checked = now
        with self.lock:
            self.profiles["zustellung"] = key
            if (self.profiles.get("zustellung_neu") or key)["schluessel"] == key["schluessel"]:       # else blocked somebody meanwhile
                self.profiles.pop("zustellung_neu", None)
            self.profiles.pop("zustellung_warten", None)
            self.save()

    def _tell_my_key(self):
        """To my other devices, and to everybody elsewhere I write with: once, and again when it or the devices changed. Not to somebody
        I blocked – but a group we share goes on, and there everybody needs it."""
        mine, own = self.profiles.get("zustellung"), self.own_group_id()
        if not mine:
            return
        me = bytes(self.device.identity_key())
        for cid in [c for c in self._open_chats() if self._is_far(c)] + ([own] if own in self._groups() else []):
            people = self.device.identities(bytes.fromhex(cid))
            others = sorted(bytes(k) for _, k in people if bytes(k) != me)
            if not others or not self.targets(cid) or cid != own and len({u for u, _ in people}) == 2 and any(u in self.blocked for u, _ in people):
                continue
            mark = hashlib.sha256(mine["schluessel"].encode() + b"".join(others)).hexdigest()[:16]
            if self.chats[cid].get("zustellung_gesagt") != mark:
                self._group_message(cid, {"t": "zustellung", **mine})
                with self.lock:
                    self.chats[cid]["zustellung_gesagt"] = mark
                    self.save()

    def _heard_key(self, sender, data):
        """Somebody's delivery key from themselves; in my devices' own group also mine, or one I got by a code."""
        key, name = data.get("schluessel"), data.get("name", sender)
        if not isinstance(key, str) or not KEY.fullmatch(key) or not isinstance(name, str):
            return
        if sender == self.username:
            if name == sender:
                at = data.get("seit") if isinstance(data.get("seit"), int) else 0
                if at >= (self.profiles.get("zustellung") or {}).get("seit", 0):
                    self.profiles["zustellung"] = {"schluessel": key, "seit": at}
                    self.profiles.pop("zustellung_warten", None)
                return
        elif name != sender:
            return                    # only about themselves
        if far(name):
            self._their_keys[name] = key

    def new_delivery_key(self):
        """Whoever has the old one can write to me for a few more days, then no longer – everybody I write with gets the new one."""
        if self.profiles.get("zustellung"):
            with self.lock:
                self.profiles["zustellung_neu"] = {"schluessel": secrets.token_hex(32), "seit": int(time.time())}
                self.save()

    def _add_far_contact(self, link, seen, source=None):
        """By the code of somebody on another server."""
        name = f"{link['name'].lower()}@{link['adresse']}"
        if not self.connected:
            from .adressen import ELSEWHERE
            raise LiChatError(ELSEWHERE.format(name=name))
        if link["weiter"] or not link.get("zustell"):
            raise LiChatError(NEED_CODE.format(name=name))
        before = self._their_keys.get(name)
        self._their_keys[name] = link["zustell"]
        try:
            self.add_contact(name, link["fp"], seen, source, link.get("konto"))
        except Exception:
            if before:
                self._their_keys[name] = before
            else:
                self._their_keys.pop(name, None)
            raise
        if before != link["zustell"]:
            self._tell_own_devices({"t": "zustellung", "name": name, "schluessel": link["zustell"]})
        return name
