"""What was said about a message before the message itself came (a3f34ebe): somebody's words waited for room in my mailbox, or for their connection.

A reaction, a correction, a message called back, pinned, or opened once on another device of mine: kept in the conversation, chat["frueh"] =
[{"von", "inhalt": the packet's text as it came, "an": when my server had it, "seit": when I read it}], and read again right after the message – by
the same rules as ever. Only on this device: neither linking nor a backup takes it along. Votes in a poll have their own (umfrage_frueh). As on Android.
"""

import json
import re
import time

MOST, EACH, LONGEST, DAYS = 100, 40, 100_000, 7          # per conversation: entries, from one person, characters together


def in_rounds(found):
    """[(conversation, round, whether it changes the group) | "einladung" | "unklar" | "anderes"], as they lie in the mailbox → the places, as they are read
    (0d1703cd). Somebody's words that had to wait lie behind changes of the group since, and a few rounds later their keys are gone. Round by round,
    the change that ends one last; else as they came. Nothing moves across an invitation, or what cannot be told. shared/postfach/runden.json"""
    order, places = list(range(len(found))), {}

    def settled():
        for there in places.values():
            for place, was in zip(there, sorted(there, key=lambda p: (found[p][1], bool(found[p][2])))):
                order[place] = was
        places.clear()
    for place, what in enumerate(found):
        if what in ("einladung", "unklar"):
            settled()
        elif what != "anderes":
            places.setdefault(bytes(what[0]), []).append(place)
    settled()
    return order


class Early:
    """Part of Account."""

    def _before_it(self, cid, received, mid):
        """Under the lock: about a message that is not here. It may still come. → no news"""
        chat = self.chats[cid]
        if not re.fullmatch(r"[0-9a-f]{16}", mid):
            return []
        said = {"von": received["sender"], "inhalt": bytes(received["payload"]).decode(), "an": self._arrived, "seit": int(time.time())}
        kept = list(chat.get("frueh") or [])
        theirs = [e for e in kept if e["von"] == said["von"]]
        if len(theirs) >= EACH:             # nobody takes the room of the others
            kept.remove(theirs[0])
        kept = [*kept, said][-MOST:]
        while kept and sum(len(e["inhalt"]) for e in kept) > LONGEST:
            kept.pop(0)
        self._keep_early(chat, kept)
        return []

    @staticmethod
    def _keep_early(chat, kept):
        if kept:
            chat["frueh"] = kept
        else:
            chat.pop("frueh", None)

    def _early_pin_over(self, chat):
        """Something else was pinned since, or nothing is: the one that never turned up is not it any more."""
        if chat.get("frueh"):
            self._keep_early(chat, [e for e in chat["frueh"] if json.loads(e["inhalt"]).get("t") != "anheften"])

    def _now_it_is_here(self, cid, news):
        """Under the lock, right after a packet: was it a message somebody spoke of already? [news]: what it gave. → all of it"""
        chat = self.chats.get(cid) or {}
        early = chat.get("frueh")
        if not early:
            return news
        there = {m["mid"] for m in chat["messages"] if m.get("mid")}
        mine = [e for e in early if json.loads(e["inhalt"]).get("mid") in there]
        if not mine:
            return news
        self._keep_early(chat, [e for e in early if e not in mine])
        arrived, more = self._arrived, []
        try:
            for entry in mine:
                self._arrived = entry["an"]
                try:
                    more += self._take({"kind": "message", "conversation": bytes.fromhex(cid), "sender": entry["von"], "payload": entry["inhalt"].encode()})
                except Exception:
                    pass            # nonsense in it: the message itself is fine
        finally:
            self._arrived = arrived
        for one in more:
            mid = one.get("unsent") or one.get("edited")
            if mid:             # never told as it was before
                words = self.describe(self.find_message(cid, mid))
                news = [n for n in news if "text" not in n] if one.get("unsent") else [{**n, "text": words} if "text" in n else n for n in news]
        return news + more

    def _early_over(self, now):
        """Under the lock: what never came. Not kept longer than the messages themselves would be. → was there any?"""
        over = False
        for cid, chat in self.chats.items():
            if chat.get("frueh"):
                longest = min(DAYS * 86400, self.vanish_after(cid) or DAYS * 86400)
                kept = [e for e in chat["frueh"] if e["seit"] > now - longest]
                over = over or len(kept) < len(chat["frueh"])
                self._keep_early(chat, kept)
        return over
