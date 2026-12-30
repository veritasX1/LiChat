"""What I changed about a message, until the others have it (4332da11).

Called back, corrected, a reaction: it is written down together with the change itself, in profiles["nachtraege"] = [{"chat", "nachricht": what goes
out}], and struck out only once my server has taken it. The first try goes this way too, one at a time, in the order it was done. As on Android.
"""

import threading
import time

CALLED_BACK, CORRECTED, REACTION = "zurueckrufen", "bearbeiten", "reaktion"
STILL_HERE = "Das ist noch nicht bei den anderen. LiChat versucht es weiter."


class Addenda:
    """Part of Account."""

    def _addenda_setup(self):
        self._addenda_turn = threading.RLock()          # taken before the profile's lock, never under it
        self._addenda_going = False
        self._leaving = {}                              # mid → how often it is on its way out right now (_deliver)

    def _addenda(self, cid=None, mid=None):
        return [e for e in self.profiles.get("nachtraege") or [] if cid in (None, e["chat"]) and mid in (None, e["nachricht"]["mid"])]

    def still_here(self, cid, mid):
        """What of this message the others have not heard yet: {"zurueckrufen", "bearbeiten", "reaktion"}."""
        return {e["nachricht"]["t"] for e in self._addenda(cid, mid)} if self.profiles.get("nachtraege") else set()

    def _add(self, cid, note):
        """Under the lock, before the save that keeps the change itself."""
        kind, mid = note["t"], note["mid"]

        def over(entry):
            old = entry["nachricht"]
            return entry["chat"] == cid and old["mid"] == mid and (kind == CALLED_BACK or kind == REACTION == old["t"])
        self.profiles["nachtraege"] = [*(e for e in self.profiles.get("nachtraege") or [] if not over(e)), {"chat": cid, "nachricht": note}]

    def _strike(self, entry):
        rest = [e for e in self.profiles.get("nachtraege") or [] if e != entry]
        if rest:
            self.profiles["nachtraege"] = rest
        else:
            self.profiles.pop("nachtraege", None)

    def _addendum_now(self, entry, behind):
        """What goes out for it: a payload; None: not yet; False: never any more. [behind]: the later ones."""
        cid, note = entry["chat"], entry["nachricht"]
        kind, mid = note["t"], note["mid"]
        chat = self.chats.get(cid)
        if chat is None:
            return False
        message = self.find_message(cid, mid)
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
        return note

    def _addenda_ready(self, cid=None, mid=None):
        with self.lock:
            every = self.profiles.get("nachtraege") or []
            return [e for i, e in enumerate(every) if cid in (None, e["chat"]) and mid in (None, e["nachricht"]["mid"]) and self._addendum_now(e, every[i + 1:])]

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
                self._strike(entry)
            self.save()
        return found

    def _send_addenda(self, wait=True):
        """All that can go → (how many went, {chat, or None for all: what stood in the way}). [wait]: for whoever is at it already."""
        from .account import UNREACHABLE, LiChatError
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
                        self._group_message(entry["chat"], payload)
                    except (LiChatError, ValueError, OSError) as error:
                        errors[entry["chat"]] = error           # it stays; the other conversations go on
                        if getattr(error, "status", 0) == 429:
                            self._not_before = int(time.time()) + getattr(error, "warten", 60)
                        if str(error) in UNREACHABLE or getattr(error, "status", 0) == 429:
                            errors[None] = error
                        continue
                    with self.lock:
                        self._strike(entry)
                        self.save()
                    sent += 1
            finally:
                self._addenda_going = False
        finally:
            self._addenda_turn.release()
        return sent, errors

    def send_addenda(self, cid, mid):
        """The turn of what was just changed about this message. Raises when it did not get through – it is tried again."""
        from .account import LiChatError
        _, errors = self._send_addenda()
        error = errors.get(cid) or errors.get(None)
        if error is not None and self._addenda(cid, mid):
            raise LiChatError(STILL_HERE, detail=str(error)) from error

    def _still_inside(self, cid):
        """Nothing changes here that the others would never hear of."""
        from .account import LiChatError
        if self.chats[cid].get("removed"):
            raise LiChatError(self.out_of(self.chats[cid]["removed"]))
