"""What I send is on the disk before it waits for its turn (2801e61c).

The profile's lock may be held for as long as a server takes to answer. So a message is not laid down under it: it gets a small sealed file of its own in
„ausgang“ and its bubble at once. Whoever loads the profile finds it there and puts it into its conversation; with the next save under the lock it
belongs to the chats, and the file goes.
"""

import json
import threading
import time

FOLDER = "ausgang"
MAGIC = b"LICHATL1"


class LaidDown:
    """Part of Account."""
    _laying = threading.Lock()                  # for a moment only, also under the profile's lock – never the other way round
    _laid_last = 0

    def _laid_setup(self):
        self._laid = set()                      # mids laid down in this process whose turn has not come

    def _lay(self, cid, message, text="", begun=None, reply_to=None, quote=False):
        """On the disk, then among the messages of the conversation. Never waits for the profile's lock. Raises when it cannot be kept."""
        from .account import seal_file
        folder = self.folder / FOLDER
        with self._laying:
            folder.mkdir(exist_ok=True, mode=0o700)
            self._laid_last = max(time.time_ns(), self._laid_last + 1)          # their order, whatever the clock does
            entry = {"chat": cid, "message": message, "text": text, "begonnen": begun, "antwort": reply_to, "zitat": bool(quote)}
            seal_file(folder / f"{self._laid_last:020d}-{message['mid']}", self.key, MAGIC, entry)
            self._laid.add(message["mid"])
            self._put_in(entry)

    def _laid_files(self):
        try:
            return sorted(p for p in (self.folder / FOLDER).iterdir() if not p.name.endswith(".tmp"))
        except FileNotFoundError:
            return []

    def _put_in(self, entry):
        """Into the conversation, unless it is there. The size of no dict changes: somebody holding the lock may be going through them."""
        chat, message = self.chats.get(entry["chat"]), entry["message"]
        if chat is None:
            return False
        if not any(m.get("mid") == message["mid"] and m.get("from") == message["from"] for m in chat["messages"]):
            chat["messages"].append(message)
            if chat.get("entwurf") and (chat["entwurf"] == entry["begonnen"] or chat["entwurf"].strip() == entry["text"].strip()):
                chat["entwurf"] = ""
        return True

    def _find_laid(self):
        """After the profile was read: what was laid down since it was last saved."""
        for path in self._laid_files():
            try:
                entry = json.loads(self._open_laid(path))
                with self._laying:
                    self._put_in(entry)
            except (OSError, ValueError, KeyError, TypeError):
                pass                            # taken over by another process just now, or not readable: the profile opens all the same

    def _open_laid(self, path):
        from .account import AESGCM, InvalidTag
        data = path.read_bytes()
        if not data.startswith(MAGIC):
            raise ValueError("kein Eintrag")
        try:
            return AESGCM(self.key).decrypt(data[len(MAGIC):][:12], data[len(MAGIC) + 12:], MAGIC)
        except InvalidTag:
            raise ValueError("beschädigt") from None

    def _settle_laid(self):
        """Under the lock: what is laid down belongs to the chats from here on → whether anything was saved."""
        done = []
        for path in self._laid_files():
            try:
                entry = json.loads(self._open_laid(path))
                with self._laying:
                    there = self._put_in(entry)
                if there:
                    chat = self.chats[entry["chat"]]
                    self._draft_sent(entry["chat"], entry["text"], entry["begonnen"], entry["antwort"])
                    if chat.get("entwurf") == "":
                        chat.pop("entwurf")
                    if entry["zitat"]:
                        chat.pop("entwurf_zitat", None)
            except FileNotFoundError:
                continue
            except (ValueError, KeyError, TypeError):
                pass                            # nobody can read it any more
            done.append(path)
        if done:
            self.save()                         # before the files go
            for path in done:
                path.unlink(missing_ok=True)
        return bool(done)

    def send_queued(self, cid, message, changed=None):
        """The turn of a message laid down with defer=True. None: it does not go – called back, deleted, planned for later, or somebody else took it along."""
        from .account import LiChatError
        mid = message["mid"]
        with self.lock:
            try:
                self._settle_laid()
            except OSError:
                self._laid.discard(mid)         # its file stays, it comes back with the next start
                mine = self.find_message(cid, mid) if cid in self.chats else None
                if mine is not None:
                    mine["status"] = "fehler"
                raise
            mine = self.find_message(cid, mid) if cid in self.chats else None
            if mid not in self._laid:
                return None
            self._laid.discard(mid)
            if mine is not None and mine.get("stand"):         # a note (notizen.py)
                self.notes_soon()
                return None
            if not self._may_leave(cid, mine) or mine.get("status") not in ("wartet", "fehler"):          # fehler: another process opened the profile meanwhile
                return None
            if self.chats[cid].get("removed"):
                self._not_sent(cid, mid)
                raise LiChatError(self.out_of(self.chats[cid]["removed"]))
            if mine["status"] != "wartet":
                mine["status"] = "wartet"
                self.save()
        if mine.get("anhang"):
            return self._upload(cid, mine, changed)
        return self._deliver(cid, mine, self._again_payload(mine))
