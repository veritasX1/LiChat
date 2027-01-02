"""Messages that vanish (f145, 8725fd42) – a part of Account (account.py); the twin of Verschwinden.kt, both are checked against
shared/verschwinden/faelle.json.

A conversation says how long: {"t": "verschwinden", "s": seconds, 0 = off}. From then on every message carries its own time, "frist", so the order of
the packets does not matter; what was written before stays. It runs from sending for whoever wrote it, from reading for the others, and from the same
moment on all devices of one person ("um" beside the read marker). What is over goes for good: text, attachment, the quote of it in answers.
An older LiChat knows nothing of this and keeps everything. So every device that knows it says so once per conversation, {"t": "verschwinden_kann"},
and who has a device that did not is named beside the setting.
"""

import math
import time

CHOICES = (0, 3600, 86400, 604800, 2419200)
LEAST, MOST = 60, 366 * 86400
UNITS = ((604800, "Woche", "Wochen"), (86400, "Tag", "Tage"), (3600, "Stunde", "Stunden"), (60, "Minute", "Minuten"))
GONE = "Automatisch gelöscht"             # in place of what an answer quoted
LATER = "Die anderen erfahren davon, sobald du wieder verbunden bist."          # set without a connection
NOT_TAKEN = "Deine Änderung am automatischen Löschen wurde nicht übernommen."          # owed, and meanwhile it may not be
WILL_GO = "Wird automatisch gelöscht"         # quoted into another conversation: nobody there could take it away


def limit(value):
    """The seconds, if this is a time a message may carry, else None."""
    return value if type(value) is int and LEAST <= value <= MOST else None


def words(seconds):
    if not seconds:
        return "Aus"
    unit, one, many = next((u for u in UNITS if seconds % u[0] == 0), UNITS[-1])
    count = max(1, (2 * seconds + unit) // (2 * unit))          # half goes up, as on Android
    return f"{count} {one if count == 1 else many}"


def left(message, now):
    """Beside the clock at a bubble: how long it stays once read, or how much of that is left."""
    if "weg_um" not in message:
        return words(message["frist"])
    rest = max(1, math.ceil(message["weg_um"] - now))
    for unit, _one, _many in UNITS[::-1]:            # rounded up, and what makes a whole larger one by that is one: never „60 Minuten“
        up = -(-rest // unit) * unit
        rest = up if rest >= unit or unit == UNITS[-1][0] else rest
    unit, one, many = next(u for u in UNITS if rest >= u[0])
    count = rest // unit
    return f"noch {count} {one if count == 1 else many}"


def said(who, seconds):
    """The line in the history; [who]: „Du hast“ or „Lena hat“."""
    return f"{who} das automatische Löschen " + (f"eingeschaltet: {words(seconds)}." if seconds else "ausgeschaltet.")


def not_yet(names, own=False):
    """Under the setting: with whom they stay for now; [own]: on another device of mine."""
    said = [f"Bei {names[0]} verschwinden sie noch nicht, {names[0]} muss LiChat erst aktualisieren." if len(names) == 1
            else f"Bei {len(names)} Personen verschwinden sie noch nicht."] if names else []
    if own:
        said.append("Auf deinem anderen Gerät verschwinden sie noch nicht. Aktualisiere LiChat dort.")
    return " ".join(said)


def older(names):
    """In the conversation, below the line that it was switched on. A LiChat that knows it says so only when it is online the next time: a perhaps."""
    return (f"{names[0]} hat" if len(names) == 1 else f"{len(names)} Personen haben") + " vielleicht noch eine ältere Version von LiChat. Dann bleiben die Nachrichten dort stehen."


def not_reached(error):
    """No way to the server, or it is crowded or out of order: later it may work. Everything else is an answer."""
    from .account import UNREACHABLE, LiChatError
    if isinstance(error, LiChatError):
        return str(error) in UNREACHABLE or error.status in (401, 408, 429) or error.status >= 500
    return isinstance(error, OSError)


def begins(message, me, read, now, calling=False):
    """When its time starts, or None: not yet. What did not go out waits; what was deleted unread runs too. The line of a call: once it is over, a missed
    one once it was seen; [calling]: it still goes on."""
    if message.get("anruf"):
        from .anrufe import missed
        return now if not calling and (read or not missed(message, me)) else None
    if message.get("from") == me:
        return None if message.get("status") in ("wartet", "fehler", "geplant") else message.get("gesendet") or message.get("at") or now
    return now if read or message.get("geloescht") else None


class Vanishing:
    def vanish_after(self, cid):
        """Seconds, 0 = off."""
        return limit((self.chats.get(cid) or {}).get("verschwinden")) or 0

    def set_vanish(self, cid, seconds):
        """→ True: the others have it. False: no connection, it is owed („verschwinden_schuldig“, with what the group has till then) and goes with
        the next fetch. An answer that says no takes it back and is raised."""
        self._must(cid, "benennen")
        if seconds and limit(seconds) is None:
            raise ValueError("Zeit außerhalb")
        chat, line = self.chats[cid], None
        with self.lock:
            now, owed = self.vanish_after(cid), chat.get("verschwinden_schuldig")
            if seconds == now and not owed:
                return True
            chat["verschwinden_schuldig"] = {"vorher": owed["vorher"] if owed else now}
            if seconds != now:
                chat["verschwinden"], line = seconds, self._system(chat, said("Du hast", seconds))
            self.save()
        try:
            self._vanish_send(cid, chosen=seconds)
        except Exception as error:
            if not_reached(error):
                self._up_to_date = None
                return False
            with self.lock:
                self._vanish_back(chat)
                chat["messages"] = [m for m in chat["messages"] if m is not line]
                self.save()
            raise
        return True

    def _vanish_send(self, cid, chosen=None):
        """What is owed. [chosen]: just now by me – it also stands against a word of somebody else that came in on the way there."""
        chat = self.chats[cid]
        self._in_order(cid)                  # may bring such a word
        with self.lock:
            if not chat.get("verschwinden_schuldig") and (chosen is None or chosen == self.vanish_after(cid)):
                return                       # or gone out just now, with that look
            seconds = self.vanish_after(cid) if chosen is None else chosen
            owed = chat.get("verschwinden_schuldig")
        self._group_message(cid, {"t": "verschwinden", "s": seconds})
        with self.lock:
            if chat.get("verschwinden_schuldig") is owed:            # else: chosen anew meanwhile
                chat.pop("verschwinden_schuldig", None)
                chat["verschwinden"] = seconds
                self.save()

    @staticmethod
    def _vanish_back(chat):
        """As the group has it."""
        owed = chat.pop("verschwinden_schuldig", None)
        if owed:
            chat["verschwinden"] = owed["vorher"]

    def _vanish_set(self, cid, sender, key, data):
        """The setting came in; „bisher“ = brought along by whoever took me in: nobody changed it."""
        chat, seconds = self.chats[cid], data.get("s")
        if seconds != 0 and limit(seconds) is None or type(seconds) is not int or not self.may(cid, "benennen", sender) and data.get("bisher") is not True:
            return []
        self._vanish_knows(chat, key)
        if data.get("bisher") is True:
            if "verschwinden" not in chat:
                chat["verschwinden"] = seconds
            for one in data.get("kann") if isinstance(data.get("kann"), list) else []:
                if isinstance(one, str) and len(one) <= 128:
                    self._vanish_knows(chat, one)
            return []
        chat.pop("verschwinden_schuldig", None)              # decided after me: what I still owed would overrule it
        same, chat["verschwinden"] = self.vanish_after(cid) == seconds, seconds
        if same:
            return []
        return [{"chat": cid, "system": self._system(chat, said("Du hast" if sender == self.username else f"{self.display(sender)} hat", seconds))["text"]}]

    @staticmethod
    def _vanish_knows(chat, key):
        key = key if isinstance(key, str) else bytes(key or b"").hex()
        if key and key not in chat.setdefault("verschwinden_kann", []):
            chat["verschwinden_kann"].append(key)

    def _owed_vanish_words(self):
        """What I set without a connection; and once per conversation where it is on: this device knows it. One that fails stays owed and does not
        hold up the others."""
        from .account import LiChatError
        for cid, chat in list(self.chats.items()):
            if chat.get("verschwinden_schuldig"):
                self._vanish_again(cid, chat)
            if not chat.get("verschwinden") or chat.get("verschwinden_gesagt") or chat.get("removed") or chat.get("intern") or cid not in self._groups() \
                    or self.held(cid) or not self.targets(cid):
                continue
            try:
                self._group_message(cid, {"t": "verschwinden_kann"})
            except (LiChatError, ValueError, OSError):
                continue
            with self.lock:
                chat["verschwinden_gesagt"] = True
                self.save()

    def _vanish_again(self, cid, chat):
        from .account import LiChatError
        if chat.get("removed") or cid not in self._groups():
            with self.lock:
                chat.pop("verschwinden_schuldig")            # not my conversation any more
                self.save()
            return
        try:
            self._must(cid, "benennen")
            self._vanish_send(cid)
            with self.lock:
                self._aside.append({"chat": cid, "settings": True})          # nothing else may have come: the open page still says that it is owed
        except (LiChatError, ValueError, OSError) as error:
            if not_reached(error):
                return
            with self.lock:
                self._vanish_back(chat)
                self._aside.append({"chat": cid, "system": self._system(chat, NOT_TAKEN)["text"]})
                self.save()

    def _vanish_note(self, chat):
        """For somebody who comes in."""
        return [{"t": "verschwinden", "s": chat["verschwinden"], "bisher": True, "kann": list(chat.get("verschwinden_kann") or [])[:200]}] if chat.get("verschwinden") else []

    def not_vanishing(self, cid):
        """Whose LiChat (one device is enough) did not say yet that it knows this."""
        with self.lock:
            if not self.vanish_after(cid) or cid not in self._groups():
                return []
            knowing, own = set(self.chats[cid].get("verschwinden_kann") or []), bytes(self.device.identity_key()).hex()
            return sorted({name for name, key in self.device.identities(bytes.fromhex(cid)) if bytes(key).hex() not in knowing | {own}})

    def vanish_older(self, cid):
        """With whom the messages may stay: (the line it belongs below, the words), or (None, ""). Lines written before 1.5 have other words."""
        with self.lock:
            seconds, chat = self.vanish_after(cid), self.chats[cid]
            if not seconds or chat.get("verschwinden_schuldig"):
                return None, ""
            names = [n for n in self.not_vanishing(cid) if n != self.username]
            line = next((m for m in reversed(chat["messages"]) if m.get("system") and m.get("text", "").endswith((said("", seconds), f" verschwindende Nachrichten eingeschaltet: {words(seconds)}."))), None) if names else None
            return (None, "") if line is None else (line, older([self.display(n) for n in names]))

    def _vanish_begin(self, chat, now):
        """Their time starts for what is read or sent by now. Under the lock. → did one start?"""
        timed = [(i, m) for i, m in enumerate(chat["messages"]) if m.get("frist") and "weg_um" not in m]
        if not timed:
            return False
        read, began = self._read_index(chat), False
        for i, m in timed:
            start = begins(m, self.username, read is None or i <= read, now, self.calling(m))
            if start is not None:
                m["weg_um"], began = int(start) + m["frist"], True
        return began

    def vanish_due(self, now=None, playing=None):
        """What is over goes for good – except the one just [playing]. → the conversations it went from."""
        now, gone, began = time.time() if now is None else now, set(), False
        with self.lock:
            began = self._early_over(now)
            for cid, chat in self.chats.items():
                began = self._vanish_begin(chat, now) or began
                due = [m for m in chat["messages"] if m.get("weg_um") and m["weg_um"] <= now and m.get("mid") != playing]
                if due:
                    self._gone_for_good(chat, due)
                    gone.add(cid)
            if gone or began:
                self.save()
        return gone

    def _gone_for_good(self, chat, due):
        """Out of the history without a trace; where I had read up to stays where it is. Under the lock."""
        mids = {m["mid"] for m in due if m.get("mid")}
        self._marker_stays(chat, mids)
        for m in due:
            if (m.get("anhang") or {}).get("id"):
                self._forget_sealed(m["anhang"]["id"])
        for m in chat["messages"]:
            if (m.get("antwort") or {}).get("mid") in mids:
                m["antwort"] = {**m["antwort"], "text": "", "verschwindet": True}
        if chat.get("nachricht_angeheftet") in mids:
            chat["nachricht_angeheftet"] = None
        if chat.get("entwurf_antwort") in mids:
            chat.pop("entwurf_antwort")
        chat["messages"] = [m for m in chat["messages"] if not any(m is one for one in due)]

    @staticmethod
    def _marker_stays(chat, mids):
        """Before these go: is the one I had read up to among them, the last one before it that stays says so – else what came since would count as read."""
        before = ""
        for m in chat["messages"]:
            if m.get("mid") and m["mid"] in mids:
                if m["mid"] in (chat.get("gelesen_mid"), chat.get("gelesen_hier")):
                    chat["gelesen_hier"] = before
            elif m.get("mid"):
                before = m["mid"]

    def _quote_kept(self, cid, answer):
        """A quote that came in: what is gone here already does not come back with an answer to it."""
        if answer and answer.get("verschwindet") and self.find_message(cid, answer.get("mid")) is None:
            return {**answer, "text": ""}
        return answer
