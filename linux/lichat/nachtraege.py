"""What I changed about a message or a group, until the others have it (4332da11, 731254d6).

Called back, corrected, a reaction: it is written down together with the change itself, in profiles["nachtraege"] = [{"chat", "nachricht": what goes
out}], and struck out only once my server has taken it. The first try goes this way too, one at a time, in the order it was done. As on Android.

A group's name, its picture and what is pinned there exist once: only the last note of each kind counts, {"chat", "nachricht": {"t", "at", "mid"?},
"vorher": what the others have}; the name and the picture are read from the conversation when they go out. "mid" is always there, 1.1 insists on it.
Theirs or mine, the later one counts: "at" is the time of my server, as is that of what comes in – the clock here may be wrong.

My vote in a poll and the end of mine go the same way (41729119): had they been taken back here because only the server's answer got lost, they would
count for everybody else. Both carry their time and count once, however often they arrive.

A one-time picture or voice message I opened is written down, too: until my other devices know, they would open it once more.
"""

import threading
import time

CALLED_BACK, CORRECTED, REACTION = "zurueckrufen", "bearbeiten", "reaktion"
SCREENSHOT, OPENED = "bildschirmfoto", "einmal_geoeffnet"
VOTE, POLL_OVER = "stimme", "umfrage_ende"
SHARED = {"titel": "title", "gruppenbild": "bild", "anheften": "nachricht_angeheftet"}          # kind → where the conversation keeps it
NOT_MINE = {"titel": "Du kannst den Gruppennamen nicht mehr ändern. Es gilt wieder der vorige.",
            "gruppenbild": "Du kannst das Gruppenbild nicht mehr ändern. Es gilt wieder das vorige."}
STILL_HERE = "Das ist noch nicht bei den anderen. LiChat versucht es weiter."


class Addenda:
    """Part of Account."""

    def _addenda_setup(self):
        self._addenda_turn = threading.RLock()          # taken before the profile's lock, never under it
        self._addenda_going = False
        self._leaving = {}                              # mid → how often it is on its way out right now (_deliver)

    def _addenda(self, cid=None, mid=None, kind=None):
        return [e for e in self.profiles.get("nachtraege") or [] if cid in (None, e["chat"]) and mid in (None, e["nachricht"].get("mid"))
                and kind in (None, e["nachricht"]["t"])]

    def still_here(self, cid, mid):
        """What of this message the others have not heard yet: {"zurueckrufen", "bearbeiten", "reaktion", "stimme", "umfrage_ende"}."""
        return {e["nachricht"]["t"] for e in self._addenda(cid, mid)} if self.profiles.get("nachtraege") else set()

    def _add(self, cid, note):
        """Under the lock, before the save that keeps the change itself."""
        kind, mid = note["t"], note["mid"]

        def over(entry):
            old = entry["nachricht"]
            return entry["chat"] == cid and old.get("mid") == mid and old["t"] not in SHARED and (kind == CALLED_BACK or kind == old["t"] in (REACTION, VOTE))
        self.profiles["nachtraege"] = [*(e for e in self.profiles.get("nachtraege") or [] if not over(e)), {"chat": cid, "nachricht": note}]

    def _share(self, cid, kind, value, line):
        """The group's name, its picture or the pinned message: changed here, written down and on the disk in one go – then it goes out."""
        with self.lock:
            self._still_inside(cid)
            chat, field = self.chats[cid], SHARED[kind]
            old = self._addenda(cid, kind=kind)
            note = {"t": kind, "at": int(self.status_now()), "mid": (value or "") if kind == "anheften" else ""}
            self.profiles["nachtraege"] = [*(e for e in self.profiles.get("nachtraege") or [] if e not in old),
                                           {"chat": cid, "nachricht": note, "vorher": old[0].get("vorher") if old else chat.get(field)}]
            chat[field] = value
            if kind == "anheften":
                self._early_pin_over(chat)
            self._system(chat, line)
            self.save()
        self.send_addenda(cid, kind=kind)

    def _mine_stays(self, cid, kind, value):
        """Under the lock: [value] came from somebody else, or from another device of mine. If my server took it before I made my change, mine
        stays and goes out after it: in the end all have mine. Otherwise theirs counts."""
        for entry in self._addenda(cid, kind=kind):
            if self._arrived and self._arrived < entry["nachricht"]["at"]:
                entry["vorher"] = value
                return True
            self._strike(entry)
        return False

    def _not_mine_any_more(self, entry):
        """Under the lock: I may not change it by now. Here, too, it is what the others have."""
        kind, chat = entry["nachricht"]["t"], self.chats.get(entry["chat"])
        if kind in NOT_MINE and chat is not None:
            chat[SHARED[kind]] = entry.get("vorher")
            self._system(chat, NOT_MINE[kind])

    def addenda_to_keep(self, chats):
        """For a backup (9ea37b93): called back, opened once, a vote or the end of a poll – if this device is lost, the one that comes back still has to say so. Said twice they do
        no harm; an old correction, reaction or name would take the place of a newer one, so these are left out."""
        return [{"chat": e["chat"], "nachricht": dict(e["nachricht"])} for e in self._addenda() if e["nachricht"]["t"] in (CALLED_BACK, OPENED, VOTE, POLL_OVER) and e["chat"] in chats]

    def _strike(self, entry):
        rest = [e for e in self.profiles.get("nachtraege") or [] if e != entry]
        if rest:
            self.profiles["nachtraege"] = rest
        else:
            self.profiles.pop("nachtraege", None)

    def _addendum_now(self, entry, behind):
        """What goes out for it: a payload; None: not yet; False: never any more. [behind]: the later ones."""
        cid, note = entry["chat"], entry["nachricht"]
        kind, mid = note["t"], note.get("mid")
        chat = self.chats.get(cid)
        if chat is None:
            return False
        if chat.get("wartet") is not None:
            return None                         # back from a backup, not taken in again yet
        if kind in NOT_MINE:
            if chat.get("removed") or not chat.get("roster"):
                return None
            return {"t": kind, kind.removeprefix("gruppen"): chat.get(SHARED[kind]) or ""} if self.may(cid, "benennen") else False
        if kind == "anheften" and (chat.get("nachricht_angeheftet") or "") != mid:
            return False
        if kind == SCREENSHOT or kind == "anheften" and not mid:
            return None if chat.get("removed") or not chat.get("roster") else {"t": kind, "mid": mid}
        message = self.find_message(cid, mid)
        if kind == OPENED:                      # also when I deleted it here since
            if message is not None and message.get("zurueckgerufen"):
                return False
            return None if chat.get("removed") or not chat.get("roster") else {"t": kind, "mid": mid}
        if kind == "anheften" and message is not None and message.get("zurueckgerufen"):
            return {"t": kind, "mid": ""} if chat.get("roster") and not chat.get("removed") else None          # nothing is pinned here now; they may not even know it
        if kind != CALLED_BACK:
            if message is None or message.get("zurueckgerufen"):
                return False
            if kind == CORRECTED and message.get("text") != note["text"] and not any(
                    e["chat"] == cid and e["nachricht"]["t"] == CORRECTED and e["nachricht"]["mid"] == mid for e in behind):
                return False                    # corrected again by an older LiChat that knows nothing of this list
        if chat.get("removed") or not chat.get("roster"):
            return None
        if mid in self._leaving:
            return None                         # it would arrive before the message, and find nothing
        if kind == CALLED_BACK:
            return note
        if message.get("from") == self.username and (message.get("status") in ("wartet", "geplant") or message.get("status") == "fehler" and not message.get("kein_platz")):
            return None
        if kind == REACTION:
            return {"t": kind, "mid": mid, "emoji": (message.get("reaktionen") or {}).get(self.username, "")}
        return {"t": kind, "mid": mid} if kind == "anheften" else note

    def _addenda_ready(self, cid=None, mid=None):
        with self.lock:
            every = self.profiles.get("nachtraege") or []
            return [e for i, e in enumerate(every) if cid in (None, e["chat"]) and mid in (None, e["nachricht"].get("mid")) and self._addendum_now(e, every[i + 1:])]

    def _next_addendum(self, skip):
        """Under the lock: (entry, payload), or None. What is over is struck out on the way."""
        every, over, found = self.profiles.get("nachtraege") or [], [], None
        for i, entry in enumerate(every):
            if entry["chat"] in skip:
                continue
            payload = self._addendum_now(entry, every[i + 1:])
            if payload is False:
                over.append(entry)
            elif payload:
                found = entry, payload
                break
        if over:
            for entry in over:
                self._not_mine_any_more(entry)
                self._strike(entry)
            self.save()
        return found

    def _send_addenda(self, wait=True):
        """All that can go → (how many went, {chat, or None for all: what stood in the way}). [wait]: for whoever is at it already."""
        from .account import UNREACHABLE, LiChatError
        if self.profiles.get("rueckkehr_offen"):
            return 0, {}                                # no addenda go out while coming back
        sent, errors = 0, {}
        if not self._addenda_turn.acquire(blocking=wait):
            return sent, errors
        try:
            if self._addenda_going:             # called from within: the loop below goes on anyway
                return sent, errors
            self._addenda_going = True
            try:
                while None not in errors:
                    with self.lock:
                        found = self._next_addendum(errors)
                    if found is None:
                        break
                    entry, payload = found
                    try:
                        if payload["t"] in SHARED:          # what somebody else changed after me has to be here before mine could go out
                            self._catch_up_first(now=True)
                        if payload["t"] == OPENED:
                            self._opened_there(entry["chat"], payload["mid"])
                        if not self._group_message(entry["chat"], payload, still=lambda e=entry, p=payload: p["t"] not in SHARED or (
                                e in self._addenda(e["chat"]) and self._addendum_now(e, []) == p)):
                            continue                        # somebody else changed it after me, or I did once more: look again
                    except (LiChatError, ValueError, OSError) as error:
                        errors[entry["chat"]] = error           # it stays; the other conversations go on
                        if getattr(error, "status", 0) == 429:
                            self._not_before = int(time.time()) + getattr(error, "warten", 60)
                        if str(error) in UNREACHABLE or getattr(error, "status", 0) == 429:
                            errors[None] = error
                        continue
                    with self.lock:
                        if payload["t"] not in SHARED or self._addendum_now(entry, []) == payload:          # else changed once more meanwhile
                            self._strike(entry)
                        self.save()
                    sent += 1
            finally:
                self._addenda_going = False
        finally:
            self._addenda_turn.release()
        return sent, errors

    def _opened_there(self, cid, mid):
        """My server deletes it when everybody has opened it. Without a way to it the whole note waits, whatever else it says does not matter:
        there it lapses after 14 days anyway."""
        from .account import UNREACHABLE, LiChatError
        info = (self.find_message(cid, mid) or {}).get("anhang")
        if info:
            try:
                self.server.call("POST", self._kept_at(info, "/gesehen"), {})
            except LiChatError as error:
                if str(error) in UNREACHABLE:
                    raise

    def send_addenda(self, cid, mid=None, kind=None):
        """The turn of what was just changed about this message. Raises when it did not get through – it is tried again."""
        from .account import LiChatError
        _, errors = self._send_addenda()
        error = errors.get(cid) or errors.get(None)
        if error is not None and self._addenda(cid, mid, kind):
            raise LiChatError(STILL_HERE, detail=str(error)) from error

    def _still_inside(self, cid):
        """Nothing changes here that the others would never hear of."""
        from .account import LiChatError
        if self.chats[cid].get("removed"):
            raise LiChatError(self.out_of(self.chats[cid]["removed"]))
