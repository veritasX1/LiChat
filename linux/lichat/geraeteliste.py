"""Every account's list of devices, signed by the devices themselves (core/src/geraete.rs) – what the app does with it. A part
of Account (account.py); the twin of Geraeteliste.kt.

The server keeps the lists. Which devices are a person's, only their own devices say:
  * my list: made and carried on here (own_list), told to everyone I write with ({"t": "geraete", "liste": [...]})
  * theirs: checked against what is known of them (profiles["listen"]), then only those devices come into a conversation
  * a device in a group that its person has not confirmed is taken out again (_look_after) – for everybody, so only by an app
    whose copy of the list is good. One that is unsure of it (_unsure) sends nothing itself and leaves the others alone.
A person without a list (older LiChat, older server) is treated as before.
"""

import hashlib
import time
import urllib.parse

from .account import UNREACHABLE, LiChatError, b64, lichat_core, refused, unb64      # account.py has them ready when it imports this
from .fern import far, odd, understood
from .status import running          # goes on while the computer sleeps

TOLD = 100          # entries that go along in a conversation – more is asked from the server
AGAIN_S = 24 * 3600
LIST_PAUSE_S = 3600             # until somebody whose list could not be had is asked about again
MOST_ENTRIES = 10000     # a server that never comes to an end is not listened to any longer
LEFT_OUT = "Ein Gerät von {name} ist nicht bestätigt und wurde nicht aufgenommen. Frag {name}, ob ein neues Gerät dazugekommen ist."
TAKEN_OUT = "Über {by} kam ein Gerät unter dem Namen von {name} in die Gruppe. {name} hat es nicht bestätigt, LiChat hat es entfernt."
INSIDE = ("In diesem Gespräch ist ein Gerät unter dem Namen von {name}, das {name} nicht bestätigt hat. LiChat sendet hier nichts, "
          "bis du entscheidest oder das Gerät weg ist.")
OTHERS = ("Die Geräte von {name} sind andere als bisher. Vielleicht hat {name} LiChat neu eingerichtet. Neue Geräte kommen erst dazu, "
          "wenn du {name} neu bestätigst.")
MINE = "Auf dem Server steht eine Geräteliste für deinen Account, die nicht von deinen Geräten stammt. LiChat benutzt sie nicht."
UNCONFIRMED = ("Bei deinem Account ist ein Gerät angemeldet, das nicht bestätigt ist. LiChat gleicht nichts mehr mit ihm ab. "
               "Ist es deins, melde es im Menü unter „Geräte“ ab und kopple es neu. Kennst du es nicht, melde es ab.")
CAME_BACK = ("Ein Gerät, das du abgemeldet hattest, galt zeitweise wieder als deins. LiChat hat es entfernt. "
             "Möglicherweise konnte es in dieser Zeit neue Nachrichten lesen. Aktualisiere LiChat auf allen deinen Geräten.")
ASIDE_FULL = ("Dieses Gerät ist noch nicht fertig verbunden, deshalb kommen hier keine Nachrichten an. "
              "Melde es auf deinem anderen Gerät unter Einstellungen › Geräte ab und verbinde es dann neu.")
STOPPED = "Hier kommen gerade keine neuen Nachrichten an."
LOOK_FIRST = "Neue Nachrichten kommen erst wieder an, wenn du deine Geräte durchgesehen hast."
LINK_OVER = "Dein Link in diese Gruppe gilt nicht mehr. Erstelle einen neuen, wenn du ihn noch brauchst."
ALONE = "Dieses Gespräch gehört zu einem Gerät, das {name} nicht bestätigt hat. LiChat sendet hier nichts. Schreib {name} in einem neuen Gespräch."
WRONG_NUMBERS = "Die Geräteliste von {name} passte nicht zur Gruppe. LiChat hat sie berichtigt."
GONE = "Ein Gerät unter dem Namen von {name} war nicht bestätigt. Du hast es entfernt."
LEFT = "Ein Gerät unter dem Namen von {name} war nicht bestätigt. Es ist nicht mehr in diesem Gespräch."          # by itself, or by somebody else
HELD = ("Über {by} kam wieder ein nicht bestätigtes Gerät unter dem Namen von {name} in die Gruppe. LiChat sendet hier nichts, "
        "bis du entscheidest.")


def about(text, name, by="", me=False):
    """One of the sentences above. [me]: the device goes by my own name – then it speaks to me, not about me."""
    if me:
        text = INSIDE if text == ALONE else text
        for hers, mine in (("unter dem Namen von {name}", "unter deinem Namen"), ("das {name} nicht bestätigt hat", "das du nicht bestätigt hast"),
                           ("{name} hat es nicht bestätigt", "Du hast es nicht bestätigt")):
            text = text.replace(hers, mine)
    return text.format(name=name, by=by)


def listed(parts):
    return " und ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)


def counted(values):
    """[(value, how often)], in the order they came first."""
    return [(v, values.count(v)) for v in dict.fromkeys(values)]


def under(names):
    """„unter dem Namen von Erika“ or „2 unter dem Namen von Erika und 1 unter dem Namen von Max“. [names]: one per device, as shown."""
    each = counted(names)
    return f"unter dem Namen von {each[0][0]}" if len(each) == 1 else listed([f"{n} unter dem Namen von {name}" for name, n in each])


def bar_text(names, by, alone, me=(False,)):
    """What is said about the devices held here: every name, how many, and who let them in as far as that is known (None: it is not). The words are the
    same on Android, shared/geraetefrage/faelle.json holds the two together. [me]: which of them go by my own name."""
    if len(names) == 1:
        return about(HELD if by[0] else ALONE if alone else INSIDE, names[0], by[0], me[0])
    count, people = len(names), counted([b for b in by if b])
    if alone and not people and len(set(names)) == 1:
        return f"Dieses Gespräch gehört zu {count} Geräten, die {names[0]} nicht bestätigt hat. LiChat sendet hier nichts. Schreib {names[0]} in einem neuen Gespräch."
    said = [f"In diesem Gespräch sind {count} nicht bestätigte Geräte{':' if len(set(names)) > 1 else ''} {under(names)}."]
    if people:
        unknown = by.count(None)
        said.append(f"Alle kamen über {people[0][0]}." if people[0][1] == count else
                    ", ".join(f"{'über' if i else 'Über'} {who} {'kam' if n == 1 else 'kamen'} {n}" for i, (who, n) in enumerate(people)) + ".")
        if unknown:
            said.append(f"Bei {unknown} davon weiß LiChat nicht, über wen {'es kam' if unknown == 1 else 'sie kamen'}.")
    return " ".join([*said, "LiChat sendet hier nichts, bis du entscheidest."])


def take_out_text(by):
    """The button for those nobody knows who let them in; None: there are none."""
    unknown = by.count(None)
    return None if not unknown else "Gerät entfernen" if len(by) == 1 else f"{unknown} Gerät{'e' if unknown > 1 else ''} entfernen" if unknown < len(by) else "Geräte entfernen"


def anyway_text(names):
    """What follows from „Trotzdem senden“ – for exactly these devices."""
    people = listed(list(dict.fromkeys(names)))
    if len(names) == 1:
        return f"Das nicht bestätigte Gerät liest dann alles mit, was du hier schreibst. Frag {people} vorher selbst, zum Beispiel am Telefon, ob es dazugehört."
    read = (f"Diese {len(names)} Geräte {under(names)} lesen dann alles mit, was du hier schreibst." if len(set(names)) == 1 else
            f"Diese {len(names)} Geräte lesen dann alles mit, was du hier schreibst: {under(names)}.")
    return f"{read} Frag {people} vorher selbst, zum Beispiel am Telefon, ob sie dazugehören."


ALL = "*"              # in profiles["geraete_hinaus"]: every device but this one
OFF_AGAIN = 2          # how often a device that was put back is taken off my list again


def named(entry):
    """The devices an entry names (its form: geraete.rs; checked by the core before)."""
    at = 38 + entry[37]
    return {entry[at + 1 + 32 * i:at + 33 + 32 * i] for i in range(entry[at])}


class DeviceLists:
    # ------------------------------------------------------------------------------------------ what is known

    def _known_list(self, name):
        """What the core checked last of [name]'s list, as the core takes it – or None."""
        k = (self.profiles.get("listen") or {}).get(name)
        return (unb64(k["konto"]), k["nummer"], unb64(k["letzter"]), k["name"], [unb64(d) for d in k["geraete"]]) if k else None

    def _learn(self, name, entries, met):
        """Checks [entries] of [name]'s list and keeps what follows from them. None: fine; else „widerspruch“ (another list
        than the known one), „unverbuergt“ (a first list none of the devices in [met] has signed) or „uneinig“ (one of them
        has, but others of them were never on it)."""
        known = self._known_list(name)
        try:
            konto, number, last, own, devices = lichat_core.geraete_pruefen(name, known, entries, sorted(met))
        except LookupError as error:
            return str(error.args[0])
        if known is None and name != self.username and not set(met) <= set().union(*(named(e) for e in entries)):
            return "uneinig"
        if known is None and name == self.username and self.profiles.get("liste_ungesehen") and not self.profiles.get("rueckkehr_offen"):
            # The server had none when I was asked which devices are mine: this may be an old one.
            if self._asked_anew({bytes(d) for d in devices}, verloren=True):
                return "ungefragt"
        if known is None or number > known[1]:
            with self.lock:
                if name == self.username:
                    self.profiles.pop("liste_ungesehen", None)
                self.profiles.setdefault("listen", {})[name] = {"konto": b64(konto), "nummer": number, "letzter": b64(last), "name": own,
                                                                "geraete": [b64(d) for d in devices]}
                for chat in self.chats.values():          # one that came in before its entry did
                    for key in [k for k, f in (chat.get("fremd") or {}).items() if f["name"] == name and unb64(k) in devices]:
                        chat["fremd"].pop(key)
                (self.profiles.get("fraglich") or {}).pop(name, None)
                if known is None and name != self.username:
                    self._note_inside(name)
                self._still_missing(name)
        return None

    def _vouchers(self, name, but=()):
        """The devices whose word counts for a first list of [name]'s: those in a conversation of just the two of us, where
        nobody else can bring one in; without any, those I know from groups. Never [but], and none that turned up when I knew
        others of that person already (profiles["fraglich"])."""
        doubtful = {unb64(k) for k in (self.profiles.get("fraglich") or {}).get(name, [])} | set(but)
        alone, all_ = set(), set()
        for raw in self.device.conversations():
            chat = self.chats.get(bytes(raw).hex())
            if not chat or chat.get("removed") or chat.get("intern"):
                continue
            inside = self.device.identities(bytes(raw))
            keys = {bytes(k) for user, k in inside if user == name} - doubtful
            all_ |= keys
            us = {self.username, name}
            if {user for user, _ in inside} <= us and not chat.get("title") and all(m.get("from", "") in us | {""} for m in chat["messages"]):
                alone |= keys
        return alone or all_

    def _note_inside(self, name):
        """[name]'s list is known now: who is in my conversations under that name and not on it."""
        for cid, chat in self.chats.items():
            if chat.get("removed") or chat.get("intern") or cid not in self._groups():
                continue
            for user, key in self._strangers(cid):
                if user == name and b64(key) not in (chat.get("fremd") or {}):
                    chat.setdefault("fremd", {})[b64(key)] = {"name": name, "von": None, "art": "neu"}

    def _ask_list(self, name, start):
        """Entries from the server and the number of its last one; ([], None): it keeps no lists. Raises without a connection."""
        entries, last = [], 0
        while True:
            try:
                answer = self._ask_far("geraeteliste", name, ab=start + len(entries)) if far(name) else \
                    self.server.call("GET", f"/v1/users/{urllib.parse.quote(name)}/geraeteliste?ab={start + len(entries)}")
            except LiChatError as error:
                if refused(error):
                    return [], None
                raise
            with understood(name):
                entries += [unb64(e) for e in answer["eintraege"]]
                last = int(answer["letzter"])
            if not answer["eintraege"] or start + len(entries) > last:
                return entries, last
            if len(entries) > MOST_ENTRIES:
                raise odd(name)

    def _refresh_list(self, name, but=()):
        """[name]'s list from the server, checked. The answer is what _learn says. For a first one the devices I know vouch
        (_vouchers) – not [but], those it is about."""
        known = self._known_list(name)
        entries, last = self._ask_list(name, known[1] if known else 1)
        behind = self.__dict__.setdefault("_behind", set())       # whose list the server has shorter than I know it, or not at all
        behind.discard(name)
        if known and (last is None or last < known[1]):
            behind.add(name)
        if known and last is not None and 0 < last < known[1]:
            entries, last = self._ask_list(name, 1)         # shorter than what I know: set back – or another one altogether
        if not entries:
            return None
        try:
            wrong = self._learn(name, entries, set() if known else self._vouchers(name, but))
        except ValueError:
            wrong = "widerspruch" if known else "unverbuergt"       # no list at all: nothing of it counts
        if wrong == "unverbuergt" and self._all_gone(name, self._vouchers(name, but)):
            wrong = "uneinig"
        if wrong in ("widerspruch", "uneinig"):
            self._other_devices(name)
        if not wrong:
            self._judge_again(name)
        return wrong

    def _unsure(self, name):
        """Whether what I know of [name]'s devices may be out of date: another list than mine is going round, or the server does not
        have mine. A device I do not know may well be theirs then."""
        return self.differs(name) or name in self.__dict__.get("_behind", ())

    def _judge_again(self, name):
        """[name]'s list is good (again): devices that were only held because of that are looked after now."""
        if self._unsure(name):
            return
        self._still_missing(name)
        with self.lock:
            for chat in self.chats.values():
                for stranger in (chat.get("fremd") or {}).values():
                    if stranger["name"] == name and stranger.pop("streit", None) and stranger["art"] == "angehalten":
                        stranger["art"] = "neu"

    def _still_missing(self, name):
        """[name]'s list is good, and a device one of theirs let in is still not on it (715c1e55): no longer waited for once the one that brought
        it is signed out, or after a day. (It is on the list before it is invited – the day is only for safety.)"""
        allowed = self._allowed(name)
        if allowed is None or name != self.username and self._unsure(name):
            return
        with self.lock:
            for chat in self.chats.values():
                for key, stranger in (chat.get("fremd") or {}).items():
                    if stranger["name"] != name or stranger["art"] != "wartet" or stranger.get("ich") or unb64(key) in allowed:
                        continue
                    if "seit" not in stranger:
                        if stranger["von"] != name or stranger.get("streit"):
                            continue                    # from before, and the person's word
                        stranger["seit"] = int(time.time())
                    by = stranger.get("durch")
                    if by and unb64(by) not in allowed or time.time() - stranger["seit"] > AGAIN_S:
                        stranger["art"] = "neu"

    def _all_gone(self, name, keys):
        """The devices I know of [name] are signed out, every one: set up anew, or not that person – nobody left to vouch, so I am asked."""
        return bool(keys) and not keys & {bytes(k) for k in self.directory(name).values()}

    def _look(self, name):
        """[name]'s list as it is now, as far as there is a connection."""
        try:
            self._refresh_list(name)
        except LiChatError:
            pass

    def _unreached(self, cid, unknown):
        """The server knows none of the devices of somebody here any more ([unknown]): are there others by now? Raises when
        nobody at all got the message – it stays, not sent."""
        mine, unknown = self.username, set(unknown or [])
        with self.lock:
            others = {name: set(devices) for name, devices in self.chats[cid]["roster"].items() if name != mine and devices}
        gone = [name for name, devices in others.items() if devices <= unknown]
        for name in gone:
            self._look(name)
        if gone and len(gone) == len(others) and any(self.differs(name) for name in gone):
            raise LiChatError(OTHERS.format(name=self.display(next(n for n in gone if self.differs(n)))))

    def _other_devices(self, name):
        """Said once, in every conversation with that person: the list is not the one I know."""
        with self.lock:
            said = self.profiles.setdefault("listen_streit", {})
            if name in said:
                return
            said[name] = int(time.time())
            for cid, chat in self.chats.items():
                if not chat.get("removed") and not chat.get("intern") and name in chat["roster"]:
                    line = self._system(chat, OTHERS.format(name=self.display(name)))
                    line["frage"] = True
                    self._aside.append({"chat": cid, "system": line["text"], "neu_bestaetigen": name})
            self.save()

    def differs(self, name):
        """Whether [name]'s devices are others than the known ones – the app offers „Neu bestätigen“ then."""
        return name in (self.profiles.get("listen_streit") or {})

    def confirm_again(self, name, account=None):
        """The person says: these are [name]'s devices now (after a call, or by their code: [account] in it)."""
        entries, _ = self._ask_list(name, 1)
        if not entries:
            raise LiChatError(f"{self.display(name)} hat gerade keine Geräteliste auf dem Server")
        try:
            konto = lichat_core.geraete_pruefen(name, None, entries, [])[0]
        except (ValueError, LookupError):
            raise LiChatError(f"Die Geräteliste von {self.display(name)} stimmt nicht – nichts geändert") from None
        if account and not bytes(konto).startswith(account):
            raise LiChatError(f"Der Kontakt passt nicht zu den Geräten von {self.display(name)} – nichts geändert")
        with self.lock:
            (self.profiles.get("listen") or {}).pop(name, None)
            if not account:
                self.not_checked(name)          # my word after a call lets me write again, it compares no keys (3f182326)
            self._learn(name, entries, [])
            (self.profiles.get("listen_streit") or {}).pop(name, None)
            self.__dict__.setdefault("_behind", set()).discard(name)
            self._judge_again(name)
            self.save()

    def _allowed(self, name):
        """The keys that may come in under [name], or None: no list, as before."""
        if name == self.username:
            known = self._known_list(name)
            return self._my_keys() if known and bytes(self.device.identity_key()) in known[4] else None
        known = self._known_list(name)
        return {bytes(d) for d in known[4]} if known else None

    def _allowed_now(self, name):
        """The same, asked from the server first: who may be invited."""
        wrong = self._refresh_list(name)
        if wrong == "unverbuergt" and not self._known_list(name):
            return self._vouchers(name)        # a list, but not by a device I know: those I know, until one of them speaks
        if wrong == "uneinig":
            raise LiChatError(OTHERS.format(name=self.display(name)))
        return self._allowed(name)

    # ------------------------------------------------------------------------------------------ which number is whose key

    def _numbers(self, cid, name, ask=False):
        """The numbers of [name]'s devices in this conversation, by their keys in the group – or None: not all known ([ask]: the server's
        directory says it). A list of participants is only somebody's word, and with a wrong number a person gets nothing any more (715c1e55)."""
        keys = {b64(k) for k in self.device.device_keys(bytes.fromhex(cid), name)}
        seen = self.profiles.setdefault("kennungen", {}).setdefault(name, {})       # number → key
        if ask and keys - set(seen.values()):
            seen.update({d: b64(k) for d, k in self.directory(name).items()})
        here = {key: number for number, key in seen.items() if key in keys}
        return sorted(here.values()) if keys and len(here) == len(keys) else None

    def _check_numbers(self, cid, devices):
        """[devices] as they came with somebody's list: what I know to be wrong is put right at once. → whose was wrong"""
        wrong = []
        for name, listed in devices.items():
            right = self._numbers(cid, name)
            if right is None:
                self.chats[cid]["kennungen_offen"] = True        # holds until the directory has been asked
            elif set(right) != set(listed):
                devices[name] = right
                wrong.append(name)
        return wrong

    def _owed_numbers(self):
        """Whose numbers nobody has checked yet: a question at the server each, and only the first time."""
        if "kennungen" not in self.profiles:
            for chat in self.chats.values():
                if chat["roster"] and not chat.get("removed") and not chat.get("intern"):
                    chat["kennungen_offen"] = True               # once, for what came before there was this
        for cid, chat in list(self.chats.items()):
            if not chat.get("kennungen_offen") or cid not in self._groups():
                continue
            missing = False
            for name in sorted(chat["roster"]):
                place = name.rpartition("@")[2] if far(name) else name
                if self._numbers(cid, name) is None:
                    if running() < self._lists_pause.get(place, 0):
                        missing = True
                        continue
                    if not self._softly(lambda n=name: self._numbers(cid, n, ask=True)):
                        self._lists_pause[place] = running() + LIST_PAUSE_S
                        missing = True
                        continue
                with self.lock:
                    chat = self.chats[cid]
                    right = self._numbers(cid, name)
                    if right and name in chat["roster"] and set(right) != set(chat["roster"][name]):
                        chat["roster"][name] = right
                        line = self._system(chat, WRONG_NUMBERS.format(name=self.display(name)))
                        self._aside.append({"chat": cid, "system": line["text"]})
            with self.lock:
                if not missing:
                    self.chats[cid].pop("kennungen_offen", None)
                self.save()

    # ------------------------------------------------------------------------------------------ my own list

    def _note_missing(self, listed):
        """A device on my list that the server does not name any more: signed out on itself with an older LiChat – or the server keeps it from me.
        Only I know (715c1e55), so it stays until I said so. Asked once; „behalten“ holds until it is listed again."""
        known, own = self._known_list(self.username), bytes(self.device.identity_key())
        there = set(listed.values())
        if own not in there:
            return                              # not a word about me at all
        with self.lock:
            seen = self.profiles.setdefault("kennungen", {}).setdefault(self.username, {})
            seen.update({d: b64(k) for d, k in listed.items()})        # whose number it was, for when it is gone
            warned = self.profiles.get("geraete_unbestaetigt_offen")
            if warned and set(warned) - {b64(k) for k in there}:          # signed out: nothing to say any more
                self.profiles["geraete_unbestaetigt_offen"] = [k for k in warned if unb64(k) in there]
                self.save()
            before = self.profiles.get("geraete_fehlen") or {}
            now = {b64(k): before.get(b64(k)) or {"seit": int(time.time())} for k in map(bytes, known[4] if known else []) if k not in there and k not in self._taken_off()}
            if now != before:
                self.profiles["geraete_fehlen"] = now
                if set(now) - set(before):
                    self._aside.append({"chat": None, "geraet_fehlt": True})
                self.save()

    def missing_devices(self):
        """The devices of mine to ask about (their keys). They have no names here, so it is one question for all of them."""
        return sorted(k for k, m in (self.profiles.get("geraete_fehlen") or {}).items() if not m.get("behalten"))

    def keep_missing(self, keys):
        with self.lock:
            for key in set(keys) & set(self.profiles.get("geraete_fehlen") or {}):
                self.profiles["geraete_fehlen"][key]["behalten"] = True
            self.save()

    def remove_missing(self, keys):
        """I signed them out: off my list, then out of every conversation."""
        if not self.own_list(gone={unb64(k) for k in keys}):
            raise LiChatError(self.BUSY)
        self.sync_own_devices()

    def own_list(self, without=None, gone=(), returning=False):
        """My list says which devices are mine: begun by the first device with this version, carried on by whichever lets one
        in or signs one out. Only the server's order decides between two at the same moment – without it there is no list.
        [without]: a device about to be signed out, [gone]: the keys of those that are. Returns True when the list is as it should be.
        [returning]: the person has just said which are mine (sicherung.py) – that counts, and nobody they were not asked about stays."""
        me = self.username
        mine_now = (lambda: {unb64(k) for k in self.profiles["geraete_ok"]}) if returning else self._my_keys
        if self.profiles.get("rueckkehr_offen") and not returning:
            return False                 # back out of a backup, and nobody has said yet which are mine: nothing is written (sicherung.py)
        if self.profiles.get("gegenstueck"):
            self._try_adopt()            # just linked: the word of the one that let me in says which entry holds, before that nothing is written
            if self.profiles.get("gegenstueck"):
                return False
        for _ in range(5):
            mine = self.profiles.get("liste") or []
            entries, last = self._ask_list(me, len(mine) or 1)
            if last is None:
                return False
            if mine and last < len(mine):
                # set back to an older copy: it gets the missing ones again – if they still fit
                entries, _ = self._ask_list(me, 1)
                try:
                    self.server.call("POST", "/v1/geraeteliste", {"eintraege": mine[last:last + 200]})
                except LiChatError as error:
                    if refused(error):
                        return self._not_mine()
                    raise
                continue
            if entries:
                try:
                    wrong = self._learn(me, entries, set() if self._known_list(me) else mine_now() | (self._under_my_name() if returning or self.profiles.get("liste_ungesehen") else set()))
                except ValueError:
                    wrong = "widerspruch"
                if wrong == "widerspruch":
                    return self._not_mine()
                if wrong:
                    return False         # just linked: my other devices' own group has not come yet
                fresh = [b64(e) for e in entries][1 if mine else 0:]
                if fresh:
                    with self.lock:
                        self.profiles["liste"] = mine + fresh
                        self.save()
            known, listed = self._known_list(me), self.directory(me)
            own = bytes(self.device.identity_key())
            before = {bytes(d) for d in known[4]} if known else set()
            if known and own not in before:
                return False             # another of my devices has to let this one in
            self._note_missing(listed)
            there = {key for device, key in listed.items() if device != without}
            # The server leaving one out takes nobody off: that says one of my devices.
            wanted = (before - {listed.get(without), *gone}) | (there & mine_now()) | {own}
            if returning:
                if self._not_shown(before):
                    wanted = set(before)           # nothing but those I said no to: the person is asked about the others first
                wanted = {own} if ALL in (self.profiles.get("geraete_hinaus") or []) else wanted - self._barred()
            else:                                  # put back by an older LiChat: as below
                wanted -= {k for k in self._put_out() if self._taken_off().get(k, 0) < OFF_AGAIN or k not in there}
            # put back by an older LiChat: off again, but not for ever while the server names it – it would do the same. It is not mine all the same.
            wanted -= {k for k, often in self._taken_off().items() if often < OFF_AGAIN or k not in there}
            if known and wanted == before:
                self.profiles.pop("liste_fremd", None)
                self._only_listed()
                return not (returning and self._asked_anew(before))
            entry = self.device.sign_devices(known, sorted(wanted))
            try:
                self.server.call("POST", "/v1/geraeteliste", {"eintraege": [b64(entry)]})
            except LiChatError as error:
                if not refused(error):
                    raise
                continue                  # another of my devices was quicker: on top of theirs
            with self.lock:
                self._learn(me, [bytes(entry)], [])
                self.profiles["liste"] = (self.profiles.get("liste") or []) + [b64(entry)]
                gone = {b64(k) for k in before - wanted}
                if "geraete_ok" in self.profiles:
                    self.profiles["geraete_ok"] = [k for k in self.profiles["geraete_ok"] if k not in gone]
                self._only_listed()
                self.save()
            if not returning:
                return True                   # else once more: as it stands at the server now
        return False

    def _under_my_name(self):
        """Who is in my conversations under my name, but for those found to be strange there. Only to tell that a list is mine, after a loss: this
        device may never have signed an entry itself. Which of them are mine, the person says."""
        with self.lock:
            keys = set()
            for cid in self._groups():
                chat = self.chats.get(cid) or {}
                if not chat.get("removed"):
                    keys |= {bytes(k) for k in self.device.device_keys(bytes.fromhex(cid), self.username)} - {unb64(k) for k in chat.get("fremd") or {}}
            return keys

    def _put_out(self):
        """Those the person did not know when coming back out of a backup: signed out, and in no conversation of mine."""
        return {unb64(k) for k in self.profiles.get("geraete_hinaus") or [] if k != ALL}

    def _barred(self):
        """Those that do not stay, and that nobody is asked about: no was said to them, or they were taken off my list before."""
        return self._put_out() | self._taken_off().keys()

    def _taken_off(self):
        """{key: how often} of those one of my devices took off my list: never mine again, whatever was confirmed here, whatever the server
        still names and whoever puts it back (an older LiChat does, for one it linked itself). A device linked or come back has always a new key."""
        entries = self.profiles.get("liste") or []
        mark = (len(entries), entries[-1] if entries else "")
        if mark != self._off[0]:
            off, again, before, own = {}, set(), set(), bytes(self.device.identity_key())
            for entry in entries:
                now = named(unb64(entry))
                if own in now:
                    again |= now & off.keys()
                for key in before - now:
                    off[key] = off.get(key, 0) + 1
                before = now
            off.pop(own, None)
            self._off, self._came_back = (mark, off), {b64(k) for k in again - {own}}
        return self._off[1]

    def _only_listed(self):
        """My list is complete: a device another one of mine signed out is not mine any more, whatever was confirmed here once. Except the
        one being linked right now."""
        with self.lock:
            known, kept = self._known_list(self.username), self.profiles.get("geraete_ok")
            if not known or kept is None:
                return
            listed = {b64(d) for d in known[4]} | {b64(self.device.identity_key()), self._linking}
            if set(kept) - listed:
                self.profiles["geraete_ok"] = [k for k in kept if k in listed]
                self.save()

    def _my_list(self):
        if self.own_list():
            self._still_missing(self.username)

    def _not_mine(self):
        if not self.profiles.get("liste_fremd"):
            with self.lock:
                self.profiles["liste_fremd"] = int(time.time())
                self._aside.append({"chat": None, "problem": MINE, "geraete_hinweis": True})
                self.save()
        return False

    def _keep_lists(self):
        """After each fetch: my list once a day, then who has not heard it yet, then what is odd in my groups."""
        if time.time() - self._list_asked > AGAIN_S:
            with self.lock:
                self._lists_due |= {name for cid, chat in self.visible_chats().items() if not chat.get("removed") for name in chat["roster"]} | {self.username}
            self._list_asked = time.time()
        if not self._known_list(self.username) and "geraete_ok" in self.profiles:
            keys = self._my_keys()          # just linked: with my devices' own group there is somebody to vouch for it, so once more (807d3617)
            if keys != self._list_keys:
                self._list_keys = keys
                self._lists_due.add(self.username)
        for name in sorted(self._lists_due | set(self.profiles.get("listen_fragen") or []), key=lambda n: (n != self.username, n)):
            place = name.rpartition("@")[2] if far(name) else name            # one server that is off costs one try, not one for everybody there
            if running() < self._lists_pause.get(place, 0):
                continue
            if not self._softly(self._my_list if name == self.username else lambda n=name: self._refresh_list(n)):
                self._lists_pause[place] = running() + LIST_PAUSE_S
                continue
            self._lists_due.discard(name)
            with self.lock:
                if name in (self.profiles.get("listen_fragen") or []):
                    self.profiles["listen_fragen"].remove(name)
                    self.save()
        self._tell_list()
        self._softly(self._say_devices_out)
        for cid, chat in list(self.chats.items()):
            if chat.get("ungefragt"):
                self._softly(lambda c=cid: self._ask_again(c))
            if chat.get("fremd") and any(f["art"] == "neu" for f in chat["fremd"].values()):
                self._softly(lambda c=cid: self._look_after(c))

    @staticmethod
    def _softly(job):
        """Whether [job] went well. What does not work for one person or conversation holds up none of the others (35cda9c6) – only when my own
        server is out of reach, there is no use in going on: raises."""
        try:
            job()
            return True
        except (LiChatError, ValueError, OSError) as error:
            if str(error) in UNREACHABLE:
                raise
            return False

    def _tell_list(self):
        """My list, end-to-end, to everybody I write with: again when it grew or somebody (or a device) came in."""
        mine = self.profiles.get("liste")
        if not mine:
            return
        for cid in self.visible_chats():
            chat = self.chats[cid]
            if chat.get("removed") or cid not in self._groups() or len(chat["roster"]) < 2 or self.held(cid):
                continue
            who = sorted(bytes(k) for user, k in self.device.identities(bytes.fromhex(cid)) if user != self.username)
            mark = f"{len(mine)}:{hashlib.sha256(b''.join(who)).hexdigest()[:16]}"
            if chat.get("liste_gesagt") != mark:
                if not self._softly(lambda c=cid: self._group_message(c, {"t": "geraete", "liste": mine if len(mine) <= TOLD else mine[-TOLD:]})):
                    continue
                with self.lock:
                    self.chats[cid]["liste_gesagt"] = mark
                    self.save()

    def _heard_list(self, cid, sender, key, data):
        """Somebody's list out of a conversation: their device's own word, and more than the server's."""
        try:
            entries = [unb64(e) for e in data.get("liste") or [] if isinstance(e, str)][-TOLD:]
            known = self._known_list(sender)
            if not entries or sender == self.username:
                return
            if known is None and self._vouchers(sender) != {key}:
                # The first I hear, and there are other devices of theirs that could say so: the server's copy is compared with them
                if sender not in self.profiles.setdefault("listen_fragen", []):
                    self.profiles["listen_fragen"].append(sender)
                return
            if known is None and key not in lichat_core.geraete_pruefen(sender, None, entries, [])[4]:
                return
            wrong = self._learn(sender, entries, [] if known else [key])
        except (ValueError, LookupError):
            return               # a part of a long list, or none: the server is asked when it matters
        if wrong == "widerspruch":
            chat = self.chats[cid]
            if b64(key) not in (chat.get("fremd") or {}) and not any(k == b64(key) for k, _, _ in chat.get("entfernt") or []):
                self._other_devices(sender)
            elif sender not in self.profiles.setdefault("listen_fragen", []):
                # An unconfirmed list counts for its own conversation only; the server is asked for the one that counts.
                self.profiles["listen_fragen"].append(sender)

    # ------------------------------------------------------------------------------------------ my devices' own group

    def _not_listed_yet(self):
        """Linked, and not on my list yet: only the group I was taken into can say who my other devices are."""
        known = self._known_list(self.username)
        return bool(self.profiles.get("gekoppelt") or self.profiles.get("rueckkehr")) and not (known and bytes(self.device.identity_key()) in {bytes(k) for k in known[4]})

    def _just_linked(self):
        """… and none of them is known here: the one moment in which that group is taken as it is."""
        return self._not_listed_yet() and not self._my_keys() - {bytes(self.device.identity_key())}

    def _vouched(self, cid, before, by_key):
        """A device of mine took others into my devices' group, and there was nobody else in it: its word, signed with that change. So one
        linked by a LiChat without lists stays; the list follows (own_list). Noted only: it counts once my list was asked (_word_counts)."""
        chat = self.chats[cid]
        now = {bytes(k) for _, k in self.device.identities(bytes.fromhex(cid))} if cid in self._groups() else set()
        mine, known = self._my_keys(), {unb64(k) for k in chat.get("eigen") or []}
        if not self._only_my_name(cid) or by_key not in mine | known or before - mine - known:
            return
        if by_key in mine and now - before - mine:
            self.profiles["geraete_durch"] = {**(self.profiles.get("geraete_durch") or {}), **{b64(k): b64(by_key) for k in now - before - mine}}

    def _word_counts(self, there):
        """[there]: the keys the server's directory names. With my list as it is now: whom the devices in _vouched may bring (under the lock)."""
        waiting, mine = self.profiles.pop("geraete_durch", None) or {}, self._my_keys()
        new = {k for k, by in waiting.items() if unb64(k) in there and unb64(by) in mine}
        if new:
            self.profiles["geraete_ok"] = sorted({*self._confirmed_keys(), *new})
            self._lists_due.add(self.username)

    def _tell_unconfirmed(self, keys):
        """[keys] are signed in under my account and nobody confirmed them: perhaps mine from long ago, perhaps not. Once each, never without
        a word (under the lock)."""
        said = self.profiles.get("geraete_unbestaetigt") or []
        new = sorted({b64(k) for k in keys} - set(said))
        if new:
            self.profiles["geraete_unbestaetigt"] = [*said, *new][-100:]
            self.profiles["geraete_unbestaetigt_offen"] = [*(self.profiles.get("geraete_unbestaetigt_offen") or []), *new][-100:]
            self._aside.append({"chat": None, "problem": UNCONFIRMED, "geraete_hinweis": True})

    def device_warnings(self):
        """What has to be said about my own devices until somebody has read it, or the reason is gone: UNCONFIRMED, MINE, CAME_BACK – and
        that nothing comes in any more (_aside_full)."""
        with self.lock:
            full = [self._full_text()] if self._aside_full() and not self._full_read else []
            open_ = {unb64(k) for k in self.profiles.get("geraete_unbestaetigt_offen") or []}
            fremd = self.profiles.get("liste_fremd")
            return full + ([UNCONFIRMED] if open_ and open_ - self._my_keys() else []) + (
                [MINE] if fremd and self.profiles.get("liste_fremd_gelesen") != fremd else []) + (
                [CAME_BACK] if self._taken_off() and self._came_back - set(self.profiles.get("geraete_zurueck_gesehen") or []) else [])

    def _full_text(self):
        if not self.profiles.get("rueckkehr_offen"):
            return ASIDE_FULL
        return LOOK_FIRST if self.returned() else f"{STOPPED} {self._return_waits()}"

    def device_warning_read(self, text):
        with self.lock:
            if text in (ASIDE_FULL, LOOK_FIRST) or text.startswith(STOPPED):
                self._full_read = True             # until the next start: as long as it lasts, it is said again
                return
            if text == MINE:
                self.profiles["liste_fremd_gelesen"] = self.profiles.get("liste_fremd")
            elif text == CAME_BACK:
                self.profiles["geraete_zurueck_gesehen"] = sorted(self._came_back)
            else:
                self.profiles.pop("geraete_unbestaetigt_offen", None)
            self.save()

    def _confirmed_number(self, key):
        """Whether the device with this key is one of mine – or it cannot be said: this one is not on my list itself (yet)."""
        known, own = self._known_list(self.username), bytes(self.device.identity_key())
        return not known or own not in {bytes(k) for k in known[4]} or key in self._my_keys() | {own}

    def _once_with_me(self):
        """The keys of all devices that stood on my signed list together with this one. (One signed out before that is as strange as any.)"""
        own, entries = bytes(self.device.identity_key()), [{bytes(k) for k in named(unb64(e))} for e in self.profiles.get("liste") or []]
        return set().union(*(keys for keys in entries if own in keys))

    def _only_my_name(self, cid):
        return {user for user, _ in self.device.identities(bytes.fromhex(cid))} == {self.username}

    def _not_mine_in(self, cid):
        """(user, key) in there that are not my confirmed devices (under the lock)."""
        if cid not in self._groups():
            return []
        mine = self._my_keys() | {bytes(self.device.identity_key())}
        return [(user, bytes(k)) for user, k in self.device.identities(bytes.fromhex(cid)) if user != self.username or bytes(k) not in mine]

    def _own_held(self):
        """Just linked, or the person was not asked yet: which devices are mine is still open. What they say meanwhile is set aside (_take)."""
        return bool(self.profiles.get("gegenstueck") or self.profiles.get("rueckkehr_offen"))

    def _judge_own(self, cid, joined=False):
        """Whether this is my devices' own group (under the lock). A name is not enough: every device in it has to be confirmed. True; False:
        it is not, or not yet (then _clear_own); None: nobody could be asked, so its packets wait."""
        chat = self.chats[cid]
        joined, there = joined or bool(chat.get("eigen_offen")), set()
        if joined and self._not_listed_yet():
            chat["eigen_frisch"] = True            # (own_list may change that while the rest is still open)
        if self._own_held():
            if joined:
                chat["eigen_offen"] = True
            return None                # not known yet which are mine: nothing is judged, nobody warned of, and no group forgotten
        if self._not_mine_in(cid) and self._only_my_name(cid):
            try:
                self.own_list()                    # it may just have grown
                there = set(self.directory(self.username).values())
                self._word_counts(there)
                if self._just_linked():       # the one I was linked at may be signed out already: it is not in there any more
                    chat["verbuergt"] = sorted(b64(k) for k in {bytes(k) for _, k in self.device.identities(bytes.fromhex(cid))} & there)
                    self.own_list()                # with them it can be checked
            except LiChatError:
                chat["eigen_offen"] = True
                self._own_later[cid] = time.monotonic() + 30
                return None
        chat.pop("eigen_offen", None)
        fresh = chat.pop("eigen_frisch", False)
        strange = self._not_mine_in(cid)
        if not strange:
            self._remember_own(cid)
            return True
        own, keys = bytes(self.device.identity_key()), {k for _, k in strange}
        others = {bytes(k) for _, k in self.device.identities(bytes.fromhex(cid))} - {own}
        by = unb64(chat.get("ordnung_offen") or "") if joined else b""              # who took me in (fern.py)
        if fresh and by in keys and by in self._once_with_me():
            # The one I was linked at, signed out before I looked: the group stays, and here its word still counts. It is taken out first.
            chat["eigen"] = sorted(b64(k) for k in others - keys | {own, by})
            return False
        self._tell_unconfirmed(keys & there)          # also when the group is forgotten: the device is still signed in
        # A conversation of mine that everybody else has left holds only my devices, too: it is never forgotten.
        if chat.get("intern") and (not self._only_my_name(cid) or not others - keys) \
                or joined and self._only_me_so_far(chat) and (not others - keys or by in keys):
            self._forget_own(cid)
        return False

    def _remember_own(self, cid):
        now = sorted(b64(k) for _, k in self.device.identities(bytes.fromhex(cid)))
        if self.chats[cid].get("eigen") != now:
            self.chats[cid]["eigen"] = now
            return True
        return False

    def _said_by_mine(self, cid, key):
        """Whether a packet about my own devices is from one of them, in a group of nobody else's (under the lock)."""
        if not self._only_my_name(cid) or self.profiles.get("rueckkehr_offen"):
            return False               # (not known yet which are mine: it is set aside, _take)
        # What one of mine wrote before it was signed out still counts, in this group only: my list may say already that it is gone.
        mine = lambda: (self._my_keys() | {unb64(k) for k in self.chats[cid].get("eigen") or []}) - self._put_out()
        if key not in mine():
            self._judge_own(cid)
        chat = self.chats[cid]
        if not chat.get("removed") and key not in mine() and not chat["messages"] and mine() & {
                bytes(k) for _, k in self.device.identities(bytes.fromhex(cid))} - {bytes(self.device.identity_key())}:
            chat["intern"] = True              # mine are in it: not shown, and that one is taken out (_clear_own); what it says does not count
        return not chat.get("removed") and key in mine()

    def _forget_own(self, cid):
        """It is not my devices' group: nothing in it counts, nothing goes there. What went there already is made anew (_clear_own)."""
        told = self.chats[cid]
        if told.get("intern"):
            again = self.profiles.setdefault("eigen_neu", {"links": []})
            again["links"] = sorted({*again["links"], *(told.get("links_gesagt") or {})})
            for name, mark in (("zustellung", "zustellung_gesagt"), ("anfrage", "anfrage_gesagt")):
                again[name] = again.get(name) or mark in told
        self.chats[cid] = {"title": "", "roster": {}, "messages": [], "intern": True, "removed": self.username, "vergessen": True}
        self.profiles["verfrueht"] = [e for e in self.profiles.get("verfrueht") or [] if e["chat"] != cid]
        (self.profiles.get("aenderungen") or {}).pop(cid, None)
        self.save()

    def _own_numbers(self):
        """Who gets what is said in my devices' group follows from the keys in it, not from what one of them said last: that may have been
        before another one came or went. The directory is asked for a key nobody knows the number of – not with every fetch."""
        me = self.username
        for cid in self.own_groups() + self._own_unclear():
            with self.lock:
                if cid not in self._groups():
                    continue
                right, keys = self._numbers(cid, me), {b64(k) for k in self.device.device_keys(bytes.fromhex(cid), me)}
            if right is None:
                before, until = self._own_asked.get(cid, (None, 0))
                if before != keys or time.monotonic() > until:
                    self._numbers(cid, me, ask=True)
                    self._own_asked[cid] = keys, time.monotonic() + 600
            with self.lock:
                seen = self.profiles["kennungen"].get(me) or {}
                right = sorted(d for d, k in seen.items() if k in keys)
                if right and set(right) != set(self.chats[cid]["roster"].get(me) or []):
                    self.chats[cid]["roster"] = {me: right}
                    self.save()

    def _clear_own(self):
        """After each fetch: groups that wait for an answer, and devices that have no business in mine."""
        with self.lock:
            for cid, chat in list(self.chats.items()):
                if chat.get("eigen_offen"):
                    self._aside += self._own_settled(cid)
                    self.save()
            if any([self._remember_own(cid) for cid in self.own_groups() if cid in self._groups()]):
                self.save()
            unclear = self._own_unclear()
        self._own_numbers()
        for cid in unclear:
            with self.lock:
                if self._judge_own(cid) is not False or self.chats[cid].get("removed"):
                    continue
            self._softly(lambda c=cid: self._take_out_strange(c))
        if unclear:
            self._own_numbers()

    def _take_out_strange(self, cid):
        from .account import ONLY_ADMINS, LiChatError
        try:
            self._sync_one(cid, self.directory(self.username), self._my_keys())
        except LiChatError as error:
            if str(error) != ONLY_ADMINS:
                raise
            with self.lock:
                self._forget_own(cid)

    def _renew_told(self):
        """What had been told to a group that was not mine after all (_forget_own) is made anew."""
        again = self.profiles.get("eigen_neu")
        if not again:
            return
        with self.lock:
            if again.get("zustellung"):
                self.new_delivery_key()
            if again.get("anfrage"):
                self.profiles.pop("anfrage_neu", None)
                self.profiles["anfrage_warten"] = 1           # long enough ago: a new one at once
            again.update(zustellung=False, anfrage=False)
            self.save()
        for cid in [c for c in again["links"] if c in (self.profiles.get("gruppenlinks") or {})]:
            with self.lock:
                if cid in self.chats:
                    self._aside.append({"chat": cid, "system": self._system(self.chats[cid], LINK_OVER)["text"]})
            self._softly(lambda c=cid: self.drop_group_link(c))
        with self.lock:
            self.profiles.pop("eigen_neu", None)
            self.save()

    def _tell_waiting(self):
        """What my devices could not be told while their group was not settled: one by one, each kept until it is out."""
        from .account import LiChatError, refused
        if not self._own_telling.acquire(blocking=False):
            return
        try:
            while self.profiles.get("eigen_wartet") and not self._own_unclear():
                payload = self.profiles["eigen_wartet"][0]
                try:
                    self._to_own_groups(payload)
                except LiChatError as error:
                    if not refused(error):
                        raise
                with self.lock:
                    rest = self.profiles.get("eigen_wartet") or []
                    self.profiles["eigen_wartet"] = rest[1:] if rest and rest[0] == payload else rest
                    if not self.profiles["eigen_wartet"]:
                        self.profiles.pop("eigen_wartet")
                    self.save()
        finally:
            self._own_telling.release()

    # ------------------------------------------------------------------------------------------ devices nobody confirmed

    def _strangers(self, cid):
        """(user, key) in this group that are not on their person's list – as far as there is one."""
        allowed, out = {}, []
        for user, key in self.device.identities(bytes.fromhex(cid)):
            if user not in allowed:
                allowed[user] = self._allowed(user)
            if allowed[user] is not None and bytes(key) not in allowed[user]:
                out.append((user, bytes(key)))
        return out

    def _note_strangers(self, cid, before=(), by=None, by_key=None):
        """After a change ([by], from the device [by_key]; [before]: the keys that were in the group) or on joining (nobody
        named): who came in that is not confirmed. Their list is asked anew first – it may just have grown. Under the lock."""
        chat = self.chats[cid]
        if chat.get("intern") or by is None and not chat["roster"] and not chat["messages"] and self._only_my_name(cid):
            if by is not None:
                self._vouched(cid, set(before), by_key)
            self._judge_own(cid, joined=by is None)
            return
        came = {(user, bytes(key)) for user, key in self.device.identities(bytes.fromhex(cid)) if bytes(key) not in before}
        first = self._doubt(cid, came, before, by, by_key)
        for user in sorted({u for u, _ in came if u != self.username and not self._known_list(u)}):
            try:
                self._refresh_list(user, first[user])
            except LiChatError:           # no answer: kept, and asked again before anything is sent (_ask_again)
                chat["ungefragt"] = (chat.get("ungefragt") or []) + [[u, b64(k), by, b64(by_key) if by_key else None] for u, k in came if u == user]
        self._note(cid, came, by, by_key)

    def _note_device_out(self, cid, received):
        """52532800: somebody took out a device of another member who stays – nobody would see why nothing arrives there any more. Under the
        lock; said after the fetch, when their list is known as it is now (_say_devices_out)."""
        now, by = {(u, bytes(k)) for u, k in self.device.identities(bytes.fromhex(cid))}, received["sender"]
        lost, came = received["wer"] - now, {u for u, _ in now - received["wer"]}
        gone = [[cid, u, b64(k), by] for u, k in sorted(lost) if u in {n for n, _ in now} - came - {by} and b64(k) not in (self.chats[cid].get("fremd") or {})]
        if gone and not self.chats[cid].get("intern"):
            self.profiles["geraete_weg"] = [*(self.profiles.get("geraete_weg") or []), *gone][-100:]

    def _say_devices_out(self):
        """Only of a device that is on their list: what they signed out themselves, or never confirmed, is taken out by whoever sees it first."""
        for entry in list(self.profiles.get("geraete_weg") or []):
            cid, user, key, by = entry
            try:
                self.own_list() if user == self.username else self._refresh_list(user)
            except LiChatError:
                continue              # no answer about this one: asked again with the next fetch, the others are said
            with self.lock:
                known = self._known_list(user)
                if known and unb64(key) in {bytes(d) for d in known[4]} and cid in self._groups() and not self.chats[cid].get("removed"):
                    line = self._system(self.chats[cid], f"{self.display(by)} hat ein Gerät von {'dir' if user == self.username else self.display(user)} aus dem Gespräch entfernt.")
                    self._aside.append({"chat": cid, "system": line["text"]})
                self.profiles["geraete_weg"].remove(entry)
                self.save()

    def _doubted(self, name):
        return {unb64(k) for k in (self.profiles.get("fraglich") or {}).get(name, [])}

    def _doubt(self, cid, came, before, by, by_key):
        """A device that turns up under the name of somebody I know other devices of, not let in by one of those: it vouches
        for nothing until their list names it. → per person the devices seen for the first time now"""
        first = {}
        for user in sorted({u for u, _ in came if u != self.username and not self._known_list(u)}):
            new = {k for u, k in came if u == user}
            earlier = {bytes(k) for u, k in self.device.identities(bytes.fromhex(cid)) if u == user and bytes(k) in before}
            for raw in self.device.conversations():
                other = bytes(raw).hex()
                if other != cid and other in self.chats and not self.chats[other].get("removed"):
                    earlier |= {bytes(k) for u, k in self.device.identities(bytes(raw)) if u == user}
            doubted = self._doubted(user)
            first[user] = new - earlier
            if by == user and by_key in earlier - doubted:
                doubted -= new
            elif earlier - doubted:
                doubted |= new - earlier
            if doubted:
                self.profiles.setdefault("fraglich", {})[user] = sorted(b64(k) for k in doubted)
            else:
                (self.profiles.get("fraglich") or {}).pop(user, None)
        return first

    def _ask_again(self, cid):
        """Who came in while the server did not answer for their list. Raises when it still does not."""
        with self.lock:
            chat = self.chats[cid]
            while chat.get("ungefragt"):
                user, key, by, by_key = chat["ungefragt"][0]
                if cid in self._groups() and not chat.get("removed") and user in self.members(cid):        # who is out again holds nobody up
                    if not self._known_list(user):
                        try:
                            self._refresh_list(user, {unb64(e[1]) for e in chat["ungefragt"] if e[0] == user})
                        except LiChatError as error:
                            raise self._not_checked(user, error) from None
                    self._note(cid, {(user, unb64(key))}, by, unb64(by_key) if by_key else None)
                chat["ungefragt"].pop(0)
            chat.pop("ungefragt", None)
            self.save()

    def _note(self, cid, came, by, by_key):
        chat = self.chats[cid]
        inside = [(user, bytes(key)) for user, key in self.device.identities(bytes.fromhex(cid))]
        there = {b64(key) for _, key in inside}
        noted = chat.get("fremd") or {}
        found = [(u, k) for u, k in self._strangers(cid) if (u, k) in came and (b64(k) not in noted or noted[b64(k)]["art"] == "neu")]
        for user in sorted({u for u, _ in found}):
            try:
                self.own_list() if user == self.username else self._refresh_list(user)
            except LiChatError:
                pass                 # noted all the same: asked again before anything is sent
        still = {b64(k) for _, k in self._strangers(cid)}
        for user, key in found:
            if b64(key) in still:
                own = by == user and by_key in (self._allowed(user) or ())      # let in by a confirmed device of that person
                noted[b64(key)] = {"name": user, "von": by, **({"art": "wartet", "seit": int(time.time()), "durch": b64(by_key)} if own else {"art": "neu"})}
                if user == self.username and by is None and key in self._taken_off().keys() | self._put_out():
                    noted[b64(key)]["raus"] = True          # was in there when I was taken in again, and is signed out: said already, not asked anew
                # Unsure of the list: read, with the notice, when that person's own device let it in or none of theirs was here.
                if user != self.username and self._unsure(user) and (
                        by == user and by_key and not self._is_stranger(cid, user, by_key) or not any(e[0] == user and e not in came for e in inside)):
                    noted[b64(key)]["offen"] = True
        for k, f in noted.items():       # held, and taken out by somebody who knows better: what it still wrote is not shown either
            if k not in there and f.get("streit") and not f.get("offen"):
                chat["entfernt"] = [*(chat.get("entfernt") or []), [k, f["von"], f["name"]]][-100:]
        noted = {k: f for k, f in noted.items() if k in still or k not in there and f["art"] == "neu"}     # gone: the stop is over
        if noted or "fremd" in chat:
            chat["fremd"] = noted

    def _is_stranger(self, cid, sender, key):
        """Whether what this device writes is not shown. No [key]: it is out of the group already – hers are still in it, so
        after one that was taken out under [sender]'s name it is that one's."""
        if not key:
            return self._strange_under(cid, sender) or any(name == sender for _, _, name in self.chats[cid].get("entfernt") or [])
        stranger = (self.chats[cid].get("fremd") or {}).get(b64(key))
        # one that was there before me is read, with the notice: it may be that person, set up anew
        return bool(stranger) and stranger["art"] != "wartet" and stranger["von"] is not None and not stranger.get("offen")

    def _strange_under(self, cid, name):
        return any(f["name"] == name and f["art"] != "wartet" for f in (self.chats[cid].get("fremd") or {}).values())

    def _look_after(self, cid):
        """Takes the devices out that nobody confirmed – each once, and nobody's second one: then the person decides (held)."""
        if self.profiles.get("rueckkehr_offen"):
            return                       # my own other devices would count as strangers
        with self.lock:
            chat = self.chats[cid]
            for key, stranger in list((chat.get("fremd") or {}).items()):
                if stranger["art"] != "neu" or chat.get("removed") or cid not in self._groups():
                    continue
                name, by, raw = stranger["name"], stranger["von"], unb64(key)
                wrong = None if name == self.username else self._refresh_list(name)       # raises without a connection: it stays noted, nothing is sent
                conversation = bytes.fromhex(cid)
                here = raw in {bytes(k) for k in self.device.device_keys(conversation, name)}
                if here and raw in (self._allowed(name) or {raw}) and not wrong:
                    chat["fremd"].pop(key)
                    continue
                shown = {"by": self.display(by) if by else "", "name": self.display(name), "me": name == self.username}
                out = stranger.get("raus")            # take_out(): the person says so
                if here and by is None and not out:
                    # was there before me: who brought it, and why, I cannot know – so it stays, but nothing goes to it
                    stranger["art"] = "angehalten"
                    self._say(cid, about(ALONE if self._left_behind(cid) else INSIDE, **shown), ask=True)
                    continue
                # Unsure of the list: it may be theirs. I send nothing; whoever has the list takes it out, if it is not.
                if name != self.username and (wrong or self._unsure(name)) and (not out or self.differs(name)):
                    if here:
                        said = any(f["name"] == name and f["art"] == "angehalten" for f in chat["fremd"].values())
                        stranger.update(art="angehalten", streit=True)
                        if not said:
                            self._say(cid, about(INSIDE, **shown), ask=True)
                        continue
                    if stranger.get("offen"):
                        chat["fremd"].pop(key)       # signed out by that person, for all I know
                        continue
                once = chat.setdefault("entfernt", [])
                if here and not out and any(key == k or by == b for k, b, _ in once):
                    stranger["art"] = "angehalten"
                    self._say(cid, about(HELD, **shown), ask=True, angehalten=by)
                    continue
                if here:
                    listed = self.directory(name)

                    def plan():
                        if raw not in {bytes(k) for k in self.device.device_keys(conversation, name)}:
                            return None
                        rest, roster = self.targets(cid), {**self.chats[cid]["roster"]}
                        left = {bytes(k) for k in self.device.device_keys(conversation, name)} - {raw}
                        roster[name] = [d for d in roster.get(name, []) if listed.get(d) in left]
                        gone = [d for d, k in listed.items() if k == raw]
                        if not roster[name]:
                            roster.pop(name)
                        return {"commit": self.device.remove_device(conversation, raw), "rest": sorted(set(rest) | set(gone)),
                                "roster": roster, "gruss": "liste"}
                    self._change(cid, plan)
                    chat = self.chats[cid]
                chat["entfernt"] = [*(chat.get("entfernt") or []), [key, by, name]][-100:]
                (chat.get("fremd") or {}).pop(key, None)
                self._say(cid, about(TAKEN_OUT if by else GONE if here and out else LEFT, **shown))
            self.save()

    def _say(self, cid, text, ask=False, **more):
        """A grey line – once, however many devices it is about. [ask]: the bar asks the same, the line is not drawn meanwhile."""
        messages = self.chats[cid]["messages"]
        if messages and messages[-1].get("system") and messages[-1]["text"] == text:
            return
        line = self._system(self.chats[cid], text)
        if ask:
            line["frage"] = True
        self._aside.append({"chat": cid, "system": text, **more})

    def _all_held(self, cid):
        """{key: (name, who let it in – None: not known, or not to be blamed)} of the devices the person has to decide about."""
        with self.lock:
            return {k: (f["name"], None if f.get("streit") else f["von"]) for k, f in (self.chats[cid].get("fremd") or {}).items() if f["art"] == "angehalten"}

    def held(self, cid):
        """Nothing is sent here until the person decides: {"name", "von"} of the first – remove „von“ from the group, or send_anyway()."""
        return next(({"name": name, "von": by} for name, by in self._all_held(cid).values()), None)

    def _guarded(self, cid):
        """Somebody nobody confirmed is in here, and nothing has been decided: no other way of writing is offered either."""
        return bool(self.profiles.get("rueckkehr_offen")) or any(f["art"] != "wartet" for f in ((self.chats.get(cid) or {}).get("fremd") or {}).values())

    def question(self, cid):
        """What the person has to decide in this conversation: {"art": "angehalten" | "andere", "name", "von", "text"} or None. Held, also
        "geraete": {key: (name, von)} – all of them; what the person says counts for these and for none that comes later (dfdb8f18)."""
        chat = self.chats.get(cid) or {}
        if not chat or chat.get("removed") or chat.get("intern"):
            return None
        other = next((n for n in sorted(chat["roster"]) if self.differs(n)), None)
        if other:
            return {"art": "andere", "name": other, "von": None, "text": OTHERS.format(name=self.display(other))}
        held = self._all_held(cid)
        if not held:
            return None
        name, by = next(iter(held.values()))
        return {"art": "angehalten", "name": name, "von": by, "geraete": held, "text": self.held_text(held, cid), "allein": self._left_behind(cid)}

    def _left_behind(self, cid):
        """A conversation of just two without any confirmed device of the other person (they set LiChat up anew, or it never was
        them): writing to them goes on in a new one."""
        people = {}
        if cid in self._groups() and not self.chats[cid].get("title"):
            for user, key in self.device.identities(bytes.fromhex(cid)):
                people.setdefault(user, set()).add(bytes(key))
        others = [u for u in people if u != self.username]
        allowed = self._allowed(others[0]) if len(others) == 1 else None
        return allowed is not None and not people[others[0]] & allowed

    def take_out(self, cid):
        """The person says: the device that was here before me goes."""
        with self.lock:
            for stranger in (self.chats[cid].get("fremd") or {}).values():
                if stranger["art"] == "angehalten" and (stranger["von"] is None or stranger.get("streit")):
                    stranger.update(art="neu", raus=True)
        self._look_after(cid)

    def held_text(self, held, cid):
        """[held]: as _all_held() has them."""
        return bar_text([self.display(n) for n, _ in held.values()], [b and self.display(b) for _, b in held.values()], self._left_behind(cid),
                        [n == self.username for n, _ in held.values()])

    def send_anyway(self, cid, devices):
        """[devices]: the keys the person was told about. Any other one that is held stays so, and is asked about."""
        with self.lock:
            for key, stranger in (self.chats[cid].get("fremd") or {}).items():
                if stranger["art"] == "angehalten" and key in devices:
                    stranger.update(art="wartet", ich=True)          # my word, not LiChat's: it stays so
            self.save()

    def _brought_by(self, cid, names):
        """These people were taken out: what they brought goes too, and the stop is over."""
        with self.lock:
            chat = self.chats[cid]
            for stranger in (chat.get("fremd") or {}).values():
                if stranger["von"] in names and stranger["art"] == "angehalten":
                    stranger["art"] = "neu"
                    chat["entfernt"] = []
        self._look_after(cid)

    def _may_write(self, cid):
        """Before anything is written here: strangers are looked after first."""
        if self.chats[cid].get("ungefragt"):
            self._ask_again(cid)
        strange = [f["art"] for f in (self.chats[cid].get("fremd") or {}).values()]
        if "neu" in strange:
            self._look_after(cid)
        held = self._all_held(cid)
        if held:
            raise LiChatError(self.held_text(held, cid))
