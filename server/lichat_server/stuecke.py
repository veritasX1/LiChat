"""Large attachments (a7f06566): they come up in pieces, and after a break it goes on where it stopped. The bytes are encrypted before they get here.

Begin: size, quota and disk are checked once and the whole place is set aside. Every piece says where it begins; what does not fit is told where
to go on. With the last one it is an attachment like any other, with the same id. The database says how far a file is good: it is written there
only after the disk has the bytes, what a crash left behind that is cut off."""

import os
import re
import secrets
import shutil
import threading

PIECE_BYTES = 8 * 1024 * 1024            # one piece at most
KEEP_UNFINISHED = 48 * 3600              # without a new piece
UNFINISHED_OPEN = 20                     # of one device at a time
UNITS = {"": 1, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3, "t": 1024 ** 4}


class NoRoom(ValueError):
    """[why]: groesse (one alone), kontingent (all of a device), platte, offen (too many begun)"""

    def __init__(self, why):
        super().__init__(why)
        self.why = why


class Elsewhere(ValueError):
    """The piece does not begin where the file ends: [there]."""

    def __init__(self, there):
        super().__init__(there)
        self.there = there


def size_of(text, name="Größe"):
    """„2G“, „500 MB“, „1073741824“ → bytes"""
    match = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*([kmgt]?)i?b?", str(text).strip().lower())
    if not match:
        raise SystemExit(f"{name}: „{text}“ ist keine Größe. Erwartet wird zum Beispiel 2G oder 500M.")
    return int(float(match[1].replace(",", ".")) * UNITS[match[2]])


class Limits:
    """What the operator allows; the apps ask for it at /v1/server."""

    def __init__(self, one=2 * UNITS["g"], device=10 * UNITS["g"], free=10):
        self.one, self.device, self.free = one, device, free

    @classmethod
    def from_settings(cls, settings):
        limits = cls()
        if settings.get("LICHAT_ANHANG_GROESSE", "").strip():
            limits.one = max(1, size_of(settings["LICHAT_ANHANG_GROESSE"], "LICHAT_ANHANG_GROESSE"))
        if settings.get("LICHAT_ANHANG_JE_GERAET", "").strip():
            limits.device = size_of(settings["LICHAT_ANHANG_JE_GERAET"], "LICHAT_ANHANG_JE_GERAET")
        free = settings.get("LICHAT_PLATTE_FREI", "").strip().rstrip("%").strip()
        if free:
            if not free.isdigit() or int(free) > 90:
                raise SystemExit("LICHAT_PLATTE_FREI: Erwartet wird eine Zahl von 0 bis 90, in Prozent.")
            limits.free = int(free)
        return limits


class _Open:
    """One upload under way. [turn]: whose piece may write; a newer one takes over from one whose connection is dead."""

    def __init__(self, there):
        self.lock, self.turn, self.there = threading.Lock(), 0, there


class Pieces:
    def __init__(self, store, limits):
        self.store, self.limits, self.lock, self.open = store, limits, threading.Lock(), {}

    # ---------------------------------------------------------------- room

    def used(self, device):
        """What a device has here, with what is only set aside yet."""
        return self.store.db.execute("SELECT (SELECT COALESCE(SUM(size), 0) FROM attachments WHERE device = ?1) + (SELECT COALESCE(SUM(size), 0) FROM teile WHERE device = ?1)",
                                     (device,)).fetchone()[0]

    def disk(self, size, small=False):
        """NoRoom when less than the operator's share stayed free. [small]: as before the large ones, only the last gigabyte is kept –
        else a full disk that worked until now would refuse every photo."""
        whole = shutil.disk_usage(self.store.dir)
        spare = whole.total * self.limits.free // 100
        coming = self.store.db.execute("SELECT COALESCE(SUM(size - da), 0) FROM teile").fetchone()[0]
        if whole.free - coming - size < (min(spare, UNITS["g"]) if small else spare):
            raise NoRoom("platte")

    # ---------------------------------------------------------------- up

    def begin(self, device, size, people=0):
        """→ id. [people]: a one-time attachment for so many others."""
        if size > self.limits.one:
            raise NoRoom("groesse")
        attachment = secrets.token_hex(16)
        folder = self.store.dir / "anhaenge"
        folder.mkdir(exist_ok=True, mode=0o700)
        with self.store.lock:
            if self.store.db.execute("SELECT COUNT(*) FROM teile WHERE device = ?", (device,)).fetchone()[0] >= UNFINISHED_OPEN:
                raise NoRoom("offen")
            if self.used(device) + size > self.limits.device:
                raise NoRoom("kontingent")
            self.disk(size)
            os.close(os.open(self.path(attachment), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            self.store.db.execute("INSERT INTO teile VALUES (?, ?, ?, 0, ?, ?)", (attachment, device, size, people, self.store.clock()))
        return attachment

    def path(self, attachment):
        return self.store.dir / "anhaenge" / (attachment + ".teil")

    def finish_all(self):
        """At the start: the last piece was here and the server ended before it was an attachment."""
        for (attachment,) in self.store.db.execute("SELECT id FROM teile WHERE da = size").fetchall():
            try:
                self._finish(attachment)
            except (KeyError, Elsewhere):
                pass

    def _row(self, device, attachment):
        """(size, there) of one of this device's: under way, or finished – then there is all of it. None: no such thing."""
        if self.store.db.execute("SELECT 1 FROM teile WHERE id = ? AND device = ? AND da = size", (attachment, device)).fetchone():
            try:
                self._finish(attachment)          # cut off right before: nobody may hear „all there“ of what is not an attachment yet
            except (KeyError, Elsewhere):
                pass
        return self.store.db.execute("SELECT size, da FROM teile WHERE id = ?1 AND device = ?2 UNION ALL SELECT size, size FROM attachments WHERE id = ?1 AND device = ?2",
                                     (attachment, device)).fetchone()

    def there(self, device, attachment):
        row = self._row(device, attachment)
        if row is None:
            return None
        with self.lock:
            state = self.open.get(attachment)
        return max(row[1], state.there) if state else row[1]

    def add(self, device, attachment, start, stream, length):
        """Writes [length] bytes that begin at [start] → how much is there now. KeyError: no such upload · Elsewhere: it goes on at another
        place · EOFError: the piece broke off, what came of it stays."""
        row = self._row(device, attachment)
        if row is None:
            raise KeyError(attachment)
        size, there = row
        if there == size:
            return size                       # sent again because the answer was lost
        with self.lock:
            state = self.open.setdefault(attachment, _Open(there))
        with state.lock:
            if start != state.there or start + length > size:
                raise Elsewhere(state.there)
            state.turn += 1
            turn = state.turn
        left = length
        try:
            out = open(self.path(attachment), "r+b")
        except FileNotFoundError:          # finished or given up in this moment
            self._closed(attachment)
            row = self._row(device, attachment)
            if row and row[0] == row[1]:
                return size
            raise KeyError(attachment)
        with out:
            with state.lock:
                if state.turn != turn:             # before this one got to the file: what is there now is the newer one's (323e61fa)
                    raise Elsewhere(state.there)
                real = os.fstat(out.fileno()).st_size
                if real < start:                   # something cut it off: no gap of zeros, it goes on where the file ends
                    state.there = real
                    self.store.db.execute("UPDATE teile SET da = ? WHERE id = ?", (real, attachment))
                    raise Elsewhere(real)
                out.truncate(start)
                out.seek(start)
            try:
                while left:
                    try:
                        chunk = stream.read(min(1 << 18, left))
                    except OSError:
                        chunk = b""
                    if not chunk:
                        break
                    with state.lock:
                        if state.turn != turn:             # a newer piece is at it
                            raise Elsewhere(state.there)
                        out.write(chunk)
                        out.flush()
                        state.there += len(chunk)
                        left -= len(chunk)
            finally:
                with state.lock:
                    if state.turn == turn:
                        os.fsync(out.fileno())
                        self.store.db.execute("UPDATE teile SET da = ?, zuletzt = ? WHERE id = ?", (state.there, self.store.clock(), attachment))
        with state.lock:
            if state.turn != turn:
                raise Elsewhere(state.there)
            if state.there == size:
                self._finish(attachment)
        if left:
            raise EOFError(state.there)
        return state.there

    def _finish(self, attachment):
        with self.store.lock:            # name and row together, as in keep_attachment
            row = self.store.db.execute("SELECT device, size, personen FROM teile WHERE id = ?", (attachment,)).fetchone()
            if row is None:
                if self.store.db.execute("SELECT 1 FROM attachments WHERE id = ?", (attachment,)).fetchone():
                    return               # somebody else was quicker
                raise KeyError(attachment)               # given up meanwhile
            try:
                real = self.path(attachment).stat().st_size
            except FileNotFoundError:
                real = row[1]
            if real != row[1]:           # whatever cut it off: it goes on where the file ends
                self.store.db.execute("UPDATE teile SET da = ? WHERE id = ?", (min(real, row[1] - 1), attachment))
                self._closed(attachment)
                raise Elsewhere(min(real, row[1] - 1))
            try:
                self.path(attachment).rename(self.store.attachment_path(attachment))
            except FileNotFoundError:
                if not self.store.attachment_path(attachment).exists():
                    self.store.db.execute("DELETE FROM teile WHERE id = ?", (attachment,))
                    raise KeyError(attachment) from None
                # renamed already, and then the server ended
            with self.store.db:
                self.store.db.execute("BEGIN IMMEDIATE")
                self.store.db.execute("INSERT INTO attachments VALUES (?, ?, ?, ?)", (attachment, row[0], row[1], self.store.clock()))
                if row[2]:
                    self.store.db.execute("INSERT INTO once (id, people) VALUES (?, ?)", (attachment, row[2]))
                self.store.db.execute("DELETE FROM teile WHERE id = ?", (attachment,))
        self._closed(attachment)

    def _closed(self, attachment):
        with self.lock:
            self.open.pop(attachment, None)

    def give_up(self, username, attachment):
        """„Abbrechen“: the place is free at once."""
        with self.store.lock:
            gone = self.store.db.execute("DELETE FROM teile WHERE id = ? AND device IN (SELECT id FROM devices WHERE username = ?)", (attachment, username)).rowcount
        if gone:
            self._closed(attachment)
            self.path(attachment).unlink(missing_ok=True)

    def purge(self):
        self.finish_all()
        old = [row[0] for row in self.store.db.execute("SELECT id FROM teile WHERE zuletzt < ?", (self.store.clock() - KEEP_UNFINISHED,))]
        for attachment in old:
            with self.store.lock:
                self.store.db.execute("DELETE FROM teile WHERE id = ?", (attachment,))
            self._closed(attachment)
            self.path(attachment).unlink(missing_ok=True)
