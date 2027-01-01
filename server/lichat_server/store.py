"""Server storage (SQLite). The server only ever sees opaque, end-to-end encrypted blobs:
MLS key packages and MLS messages. It keeps no contact lists, no group names, no message text
and – for messages – not even the sender (sealed sender: the sender is inside the ciphertext).

Rules from the concept (Olaf's note 1a8a84fc, Michelle's test plan S3):
- a delivered message is deleted as soon as the device acknowledges it,
- a message nobody fetched is deleted after 30 days,
- registration only with a single-use invitation, no phone number.
"""

import contextlib
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from .stuecke import Limits, NoRoom, Pieces

KEEP_UNFETCHED = 30 * 24 * 3600      # seconds
DEVICES = 20                         # one person's; whoever has more already keeps them (323e61fa)
KEEP_ONCE = 14 * 24 * 3600           # one-time pictures nobody opened (Michelle fe9f2029)
MAX_KEY_PACKAGES = 100               # per device
ADDRESS = re.compile(r"(?=.*\.)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))*")       # as in the core, is_address
MAILBOX_BYTES = 32 * 1024 * 1024     # per device: nobody fills a stranger's mailbox (Michelle 4ba8dc07)
MAILBOX_MESSAGES = 5000
INVITE_DAYS = 14
STATUS_S = 24 * 3600                 # a status (7fb41993): not given out a second longer, whoever asks
STATUS_BYTES = 28 * 1024 * 1024 + 64          # one, filled up to its step (apps: status.py)
STATUS_OPEN = 30                     # of one person at a time …
STATUS_ALL = 200 * 1024 * 1024       # … and together
OPEN_REQUESTS = 100               # that a person has not answered yet …
OPEN_JOINS = 50                   # who asks to be let into a person's groups and waits for an answer
OPEN_EACH = 5                     # … and of them from one server: a single one must not fill the list
NEW_EACH = 10                     # from one server to one person in a day, answered ones included
BLOCKED_SERVERS = 500             # that one person wants no requests from
KEY_GRACE = 7 * 24 * 3600            # how long an old delivery key still opens the door, so that everybody can get the new one
OUTBOX_PACKETS, OUTBOX_BYTES = 5000, 64 * 1024 * 1024        # waiting for one other server
COME_IN = 2000               # requests from other servers not looked at yet: normally none
# What waits for a full mailbox there counts on its own, else one forgotten phone would close the way to everybody on that server.
FULL_PACKETS, FULL_BYTES = 500, 8 * 1024 * 1024              # … for one device
FULL_PACKETS_ALL, FULL_BYTES_ALL = 2500, 32 * 1024 * 1024    # … for all of them there
LOG_PAUSE, LOG_RETRY = 60, 2         # seconds: what was deleted leaves the log at most this often, and again when somebody was in the way
LIST_MAX = 4096      # entries of a list of devices: what the apps check at most (geraete.rs)
INVITE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def name_mark(username):
    return hashlib.sha256(b"LiChat-vergeben-1\n" + username.encode()).hexdigest()


def invite_key(code):
    """What a person typed, as stored: upper case, without spaces and dashes, then in groups of four again.
    Older codes (before 09.10., mixed case) are looked up as they are."""
    plain = "".join(ch for ch in str(code).upper() if ch.isalnum())
    return "-".join(plain[i:i + 4] for i in range(0, len(plain), 4))
ATTACHMENT_BYTES = 100 * 1024 * 1024        # one attachment in one go; larger ones come in pieces (stuecke.py)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    def __init__(self, data_dir, clock=time.time, limits=None):
        self.pieces = Pieces(self, limits or Limits())
        self.dir = Path(data_dir)
        self.dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.clock = clock
        self.lock = threading.Lock()
        self.log = threading.Condition()                    # about the four below, never held while anything is done
        self.log_due = self.log_busy = self.closing = False
        self.log_emptied = float("-inf")
        # One connection per thread (09.10.: a shared one broke under parallel waiting fetches – „bad parameter or other
        # API misuse“, HTTP 500). WAL lets them read side by side; writes stay in order under self.lock.
        self.path = self.dir / "lichat.db"
        self.local = threading.local()
        self.db.execute("PRAGMA journal_mode=WAL")
        # Codes live 10 minutes: a table from before 6c9e0340 is simply made anew.
        columns = [row[1] for row in self.db.execute("PRAGMA table_info(links)")]
        if columns and "proof" not in columns:
            self.db.execute("DROP TABLE links")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS invites (code TEXT PRIMARY KEY, expires REAL NOT NULL, note TEXT);
            CREATE TABLE IF NOT EXISTS invite_used (code TEXT PRIMARY KEY, note TEXT NOT NULL, username TEXT, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS accounts (username TEXT PRIMARY KEY, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS devices (
                id TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES accounts(username) ON DELETE CASCADE,
                token TEXT NOT NULL UNIQUE, identity TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS ersatz (          -- a device back from a backup, and the one it stands in for
                neu TEXT PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE, alt TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS key_packages (
                id INTEGER PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                blob BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS last_resort (
                device TEXT PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE, blob BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                blob BLOB NOT NULL, received REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS messages_device ON messages(device, id);
            -- Contact PINs (card 89aae55d): a short code that names its user for 10 minutes, once.
            CREATE TABLE IF NOT EXISTS pins (pin TEXT PRIMARY KEY, username TEXT NOT NULL, expires REAL NOT NULL);
            -- Attachments (card 9780f3a0): encrypted on the phone, the server keeps opaque bytes – no name, no type.
            -- Linking another own device (card da5cbfcb): the new device opens a code, an existing device accepts it for
            -- its account, then the new device signs in once. 10 minutes; nothing secret is kept here.
            -- Since 6c9e0340 bound to the device that asked (proof) and confirmed by the one that accepted (acceptor).
            CREATE TABLE IF NOT EXISTS links (code TEXT PRIMARY KEY, username TEXT, device TEXT, expires REAL NOT NULL,
                proof TEXT NOT NULL, acceptor TEXT, commitment TEXT, nonce TEXT, identity TEXT, salt TEXT, confirmed INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS attachments (
                id TEXT PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                size INTEGER NOT NULL, created REAL NOT NULL);
            -- Large ones on their way up (stuecke.py): „da“ bytes are good. personen: 0, or a one-time attachment for so many.
            CREATE TABLE IF NOT EXISTS teile (
                id TEXT PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE, size INTEGER NOT NULL,
                da INTEGER NOT NULL, personen INTEGER NOT NULL, zuletzt REAL NOT NULL) WITHOUT ROWID;
            -- Attachments that end sooner: a status (7fb41993).
            CREATE TABLE IF NOT EXISTS befristet (
                id TEXT PRIMARY KEY REFERENCES attachments(id) ON DELETE CASCADE, bis REAL NOT NULL) WITHOUT ROWID;
            -- The order of changes to a group (5f2fec5e): per list (a hash, no name) and epoch the first change, so two at the
            -- same moment cannot split it. zugang: hash of a secret only that epoch's devices know.
            CREATE TABLE IF NOT EXISTS ordnung (
                liste TEXT NOT NULL, epoche INTEGER NOT NULL, zugang TEXT NOT NULL, aenderung BLOB, erstellt REAL NOT NULL,
                PRIMARY KEY (liste, epoche)) WITHOUT ROWID;
            -- Every account's list of devices, signed by the devices (core/src/geraete.rs) – kept in order, not judged here.
            CREATE TABLE IF NOT EXISTS geraeteliste (
                username TEXT NOT NULL REFERENCES accounts(username) ON DELETE CASCADE, nummer INTEGER NOT NULL,
                pruefsumme BLOB NOT NULL, eintrag BLOB NOT NULL, PRIMARY KEY (username, nummer)) WITHOUT ROWID;
            -- Other servers (verbund.py, 8cfc426b). Who may deliver to a person from outside: whoever has their key, kept as a hash.
            CREATE TABLE IF NOT EXISTS zustellschluessel (
                pruefsumme TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES accounts(username) ON DELETE CASCADE, gueltig_bis REAL);
            -- Key packages with the whole address, for conversations across servers.
            CREATE TABLE IF NOT EXISTS ganze_pakete (
                id INTEGER PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE, blob BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS ganze_reserve (
                device TEXT PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE, blob BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS andere_server (
                adresse TEXT PRIMARY KEY, ort TEXT NOT NULL, schluessel TEXT NOT NULL, ort_bis REAL NOT NULL, gewarnt REAL NOT NULL DEFAULT 0);
            -- Requests from people on other servers, sealed for the person (core/src/anfrage.rs). offen: 0, they want none – the key stays, so
            -- nobody sees that from outside. paket NULL: answered; whoever asked is not heard again for a while.
            CREATE TABLE IF NOT EXISTS anfrageschluessel (
                username TEXT PRIMARY KEY REFERENCES accounts(username) ON DELETE CASCADE, schluessel TEXT NOT NULL, offen INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS anfragen_gesperrt (
                username TEXT NOT NULL REFERENCES accounts(username) ON DELETE CASCADE, adresse TEXT NOT NULL, PRIMARY KEY (username, adresse));
            CREATE TABLE IF NOT EXISTS anfragen (
                id TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES accounts(username) ON DELETE CASCADE, adresse TEXT NOT NULL, wer TEXT NOT NULL,
                paket BLOB, eingang REAL NOT NULL, UNIQUE (username, adresse, wer));
            -- May I join (docs/GRUPPEN.md)? Sealed for a link this server never sees. Apart from the requests: a device with an older LiChat
            -- would take them for rubbish and answer them. offen: this person has a link that holds. paket NULL: answered.
            CREATE TABLE IF NOT EXISTS beitritte_offen (username TEXT PRIMARY KEY REFERENCES accounts(username) ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS beitritte (
                id TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES accounts(username) ON DELETE CASCADE, adresse TEXT NOT NULL, wer TEXT NOT NULL,
                paket BLOB, eingang REAL NOT NULL, UNIQUE (username, adresse, wer));
            -- On the way to another server – without a word about who sent it; gone as soon as it is there.
            CREATE TABLE IF NOT EXISTS ausgang (
                id INTEGER PRIMARY KEY, adresse TEXT NOT NULL, schluessel TEXT NOT NULL, geraete TEXT NOT NULL, blob BLOB NOT NULL,
                kennung TEXT NOT NULL, erstellt REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS ausgang_adresse ON ausgang(adresse, id);
            -- Requests from other servers just come in: kept before the answer, looked at after it – so the answer says nothing about the name.
            CREATE TABLE IF NOT EXISTS eingang (
                id INTEGER PRIMARY KEY, art TEXT NOT NULL, name TEXT NOT NULL, adresse TEXT NOT NULL, wer TEXT NOT NULL, paket BLOB NOT NULL, seit REAL NOT NULL);
            -- Came from another server already: the same packet sent again is not delivered twice.
            CREATE TABLE IF NOT EXISTS angekommen (
                adresse TEXT NOT NULL, kennung TEXT NOT NULL, antwort TEXT NOT NULL, erstellt REAL NOT NULL, PRIMARY KEY (adresse, kennung)) WITHOUT ROWID;
            -- One-time pictures (fe9f2029): gone once every other person has opened it – the server only counts names.
            CREATE TABLE IF NOT EXISTS once (
                id TEXT PRIMARY KEY REFERENCES attachments(id) ON DELETE CASCADE, people INTEGER NOT NULL, seen TEXT NOT NULL DEFAULT '');
            -- Who runs this server, and what they decide here. Tables of their own: an older version still runs on this database.
            CREATE TABLE IF NOT EXISTS betreiber (username TEXT PRIMARY KEY REFERENCES accounts(username) ON DELETE CASCADE);
            -- Deleted accounts: nobody gets such a name again and is taken for them. Only a hash of the name, and no day.
            CREATE TABLE IF NOT EXISTS vergeben (pruefsumme TEXT PRIMARY KEY) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS betreiber_einladung (code TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS einstellungen (name TEXT PRIMARY KEY, wert TEXT NOT NULL);
            -- Decided once: a server that already has people stays as it was, a new one starts closed.
            INSERT OR IGNORE INTO einstellungen SELECT 'einladen', CASE WHEN EXISTS (SELECT 1 FROM accounts) THEN 'alle' ELSE 'betreiber' END;
        """)
        # Databases from before 09.10. still have the ntfy column „push“ – gone with ntfy (Michelle).
        if "push" in [row[1] for row in self.db.execute("PRAGMA table_info(devices)")]:
            self.db.execute("ALTER TABLE devices DROP COLUMN push")
        # Device names never on the server (Michelle 09.10.: „Erika Laptop“ was plain text there) – a database from the
        # first hours of linking loses the column.
        if "name" in [row[1] for row in self.db.execute("PRAGMA table_info(devices)")]:
            self.db.execute("ALTER TABLE devices DROP COLUMN name")

        if "art" not in [row[1] for row in self.db.execute("PRAGMA table_info(messages)")]:          # a18c028c
            self.db.execute("ALTER TABLE messages ADD COLUMN art TEXT")
        if "token_neu" not in [row[1] for row in self.db.execute("PRAGMA table_info(devices)")]:       # renew_token
            self.db.execute("ALTER TABLE devices ADD COLUMN token_neu TEXT")
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS devices_token_neu ON devices (token_neu)")
        if "voll" not in [row[1] for row in self.db.execute("PRAGMA table_info(ausgang)")]:          # 323e61fa; an older version leaves them empty
            self.db.execute("ALTER TABLE ausgang ADD COLUMN voll TEXT")
            self.db.execute("ALTER TABLE ausgang ADD COLUMN ab REAL")
        self.pieces.finish_all()

    @property
    def db(self):
        connection = getattr(self.local, "connection", None)
        if connection is None:
            connection = sqlite3.connect(self.path, isolation_level=None, timeout=30)
            connection.execute("PRAGMA foreign_keys=ON")
            # Deleted rows are overwritten, not only unlinked – on every system (a255c433).
            connection.execute("PRAGMA secure_delete=ON")
            self.local.connection = connection
        return connection

    @contextlib.contextmanager
    def change(self):
        """What belongs together: all of it, or nothing when anything goes wrong on the way (323e61fa)."""
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            yield

    def empty_log(self):
        """What was deleted still stands in the write-ahead log until that is written over (secure_delete does not reach it): empty it now.
        False: somebody was reading just then – it is tried again soon."""
        done = self._empty_log()
        if not done:
            self.empty_log_soon()
        return done

    def _empty_log(self):
        try:
            # mode=rw: a folder that is gone gets no new, empty database
            with contextlib.closing(sqlite3.connect(f"{self.path.absolute().as_uri()}?mode=rw", uri=True, isolation_level=None, timeout=0)) as db:
                db.execute("PRAGMA wal_checkpoint(PASSIVE)")         # most of it, beside everybody else
                with self.lock:                                      # the rest takes a moment; nobody is waited for (a255c433)
                    done = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
        except (sqlite3.Error, OSError):
            return False
        if done:
            self.log_emptied = time.monotonic()
        return done

    def empty_log_soon(self):
        """The same beside the requests, at most once a minute. Whoever calls does not wait."""
        with self.log:
            self.log_due = True
            if self.log_busy:
                return
            self.log_busy = True
        try:
            threading.Thread(target=self._keep_log_empty, daemon=True).start()
        except RuntimeError:                                         # no thread to be had: the next one tries again
            self._log_idle()

    def _log_idle(self):
        with self.log:
            self.log_busy = False
            self.log.notify_all()

    def _keep_log_empty(self):
        """Until nothing is due any more, whether another request comes or not."""
        try:
            self._while_log_due()
        except BaseException:                  # whatever it was: the next one begins anew
            self._log_idle()
            raise

    def _while_log_due(self):
        wait, retry = self.log_emptied + LOG_PAUSE - time.monotonic(), LOG_RETRY
        while True:
            with self.log:
                self.log.wait_for(lambda: self.closing, max(0, wait))
                self.log_due = False                                 # before: what is deleted meanwhile is due again
            done = self._empty_log()
            with self.log:
                if not self.path.exists() or done and not self.log_due:
                    self.log_busy = False
                    self.log.notify_all()
                    return
                closing = self.closing
            wait, retry = (LOG_PAUSE, LOG_RETRY) if done else (retry, min(2 * retry, LOG_PAUSE))         # what keeps failing is not tried all the time
            if closing:
                time.sleep(0.2)                                      # no pauses any more, but not without a breath either

    def finish(self):
        """The server is being stopped: from now on without the minute between, for it may be gone in seconds."""
        with self.log:
            self.closing = True
            self.log.notify_all()
        self.empty_log()
        with self.log:
            self.log.wait_for(lambda: not self.log_busy, 5)

    # Invitations ---------------------------------------------------------------------------------

    def create_invite(self, note="", days=INVITE_DAYS, watch=False, operator=False):
        """A code people can type: 16 signs from an alphabet without I, L, O, 0, 1 (nothing to mix up – Olaf could not
        tell I from l), in groups of four: „K7QX-…“. 16 of 31 signs ≈ 79 bits, plus the register limit of 10 per hour."""
        code = "-".join("".join(secrets.choice(INVITE_ALPHABET) for _ in range(4)) for _ in range(4))
        with self.change():
            self.db.execute("INSERT INTO invites VALUES (?, ?, ?)", (code, self.clock() + days * 86400, note))
            if operator:
                self.db.execute("INSERT INTO betreiber_einladung VALUES (?)", (code,))
            if watch:
                self.db.execute("DELETE FROM invite_used WHERE expires < ?", (self.clock(),))
                self.db.execute("INSERT INTO invite_used VALUES (?, ?, NULL, ?)", (code, note, self.clock() + 3600))
        return code

    def create_operator_invite(self):
        """Whoever signs up with it runs this server. A day, once."""
        return self.create_invite("Betreiber", days=1, operator=True)

    def who_invites(self):
        return self.db.execute("SELECT wert FROM einstellungen WHERE name = 'einladen'").fetchone()[0]

    def may_invite(self, username):
        return self.who_invites() == "alle" or username in self.operators()

    def set_who_invites(self, who):
        """„alle“ or „betreiber“. The latter: what others have handed out no longer counts. Returns how many that were."""
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("UPDATE einstellungen SET wert = ? WHERE name = 'einladen'", (who,))
            if who == "alle":
                return 0
            open_ = self.invites_of_others()
            self.db.execute(f"DELETE FROM invites WHERE {self.OF_OTHERS}")
            return open_

    OF_OTHERS = "note LIKE 'von:%' AND substr(note, 5) NOT IN (SELECT username FROM betreiber)"

    def invites_of_others(self):
        return self.db.execute(f"SELECT COUNT(*) FROM invites WHERE {self.OF_OTHERS} AND expires > ?", (self.clock(),)).fetchone()[0]

    def operators(self):
        return [row[0] for row in self.db.execute("SELECT username FROM betreiber ORDER BY username")]

    def set_operator(self, username, on=True):
        """False: there is no such account (or it was none)."""
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if on:
                if not self.db.execute("SELECT 1 FROM accounts WHERE username = ?", (username,)).fetchone():
                    return False
                self.db.execute("INSERT OR IGNORE INTO betreiber VALUES (?)", (username,))
                return True
            gone = self.db.execute("DELETE FROM betreiber WHERE username = ?", (username,)).rowcount > 0
            if gone and self.who_invites() == "betreiber":
                self.db.execute("DELETE FROM invites WHERE note = ?", (f"von:{username}",))
            return gone

    def expired_invite(self, invite):
        """Was a real one, only too late (kept for a month to say so)."""
        return any(self.db.execute("SELECT 1 FROM invites WHERE code = ? AND expires <= ?", (code, self.clock())).fetchone()
                   for code in (str(invite).strip(), invite_key(str(invite))))

    def invite_used_by(self, code, note):
        """Who signed up with a spoken invitation (327fac86) – only for its maker, only for an hour. None: not such a one."""
        row = self.db.execute("SELECT username FROM invite_used WHERE code = ? AND note = ? AND expires > ?",
                              (invite_key(code), note, self.clock())).fetchone()
        return None if row is None else row[0] or ""

    def open_invites(self, note):
        """How many invitations with this note are still valid (a person's own invitations: "von:<name>")."""
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM invites WHERE note = ? AND expires > ?", (note, self.clock())).fetchone()[0]

    def inviter(self, invite):
        """Who made this invitation (a user's own invitation by QR code, Olaf 10.10.) – None for the admin's."""
        with self.lock:
            for code in (str(invite).strip(), invite_key(str(invite))):
                row = self.db.execute("SELECT note FROM invites WHERE code = ? AND expires > ?", (code, self.clock())).fetchone()
                if row:
                    return row[0][4:] if (row[0] or "").startswith("von:") else None
        return None

    # Accounts and devices -----------------------------------------------------------------------

    def register(self, invite, username, identity):
        """Creates the account with its first device. Returns (device_id, token) or raises KeyError /
        ValueError. A taken name does not use up the invitation (Olaf 09.10. – trying another name must work); guessing
        names stays limited by the register limit (10 per hour and address)."""
        with self.change():
            code = str(invite).strip()
            row = self.db.execute("SELECT expires FROM invites WHERE code = ?", (code,)).fetchone()
            if row is None:
                code = invite_key(code)
                row = self.db.execute("SELECT expires FROM invites WHERE code = ?", (code,)).fetchone()
            if row is None or row[0] < self.clock():
                raise KeyError("invite")
            if self.db.execute("SELECT 1 FROM accounts WHERE username = ?", (username,)).fetchone() or self._gone([username]):
                raise ValueError("taken")
            self.db.execute("DELETE FROM invites WHERE code = ?", (code,))
            self.db.execute("UPDATE invite_used SET username = ? WHERE code = ?", (username, code))
            self.db.execute("INSERT INTO accounts VALUES (?, ?)", (username, self.clock()))
            if self.db.execute("DELETE FROM betreiber_einladung WHERE code = ?", (code,)).rowcount:
                self.db.execute("INSERT INTO betreiber VALUES (?)", (username,))
            return self._add_device(username, identity)

    def free_names(self, candidates, wanted=3):
        """The first [wanted] of [candidates] nobody has (ebc3d629)."""
        taken = {row[0] for row in self.db.execute(
            f"SELECT username FROM accounts WHERE username IN ({','.join('?' * len(candidates))})", candidates)} if candidates else set()
        taken |= self._gone(candidates)
        return [n for n in candidates if n not in taken][:wanted]

    def _gone(self, names):
        """Those of [names] that belonged to a deleted account."""
        marks = {name_mark(n): n for n in names}
        return {marks[row[0]] for row in self.db.execute(f"SELECT pruefsumme FROM vergeben WHERE pruefsumme IN ({','.join('?' * len(marks))})", list(marks))}

    def remove_account(self, username):
        """Everything about this person, at once: devices with what waits for them, keys, invitations, lists, requests. What others have
        got stays with them. The name is not given to anybody again."""
        with self.change():
            for row in self.db.execute("SELECT id FROM devices WHERE username = ?", (username,)).fetchall():
                self._forget_device(row[0])
            for table in ("pins", "links", "invite_used", "geraeteliste", "zustellschluessel", "anfrageschluessel", "anfragen_gesperrt", "anfragen",
                          "beitritte_offen", "beitritte", "betreiber"):
                self.db.execute(f"DELETE FROM {table} WHERE username = ?", (username,))
            self.db.execute("DELETE FROM eingang WHERE name = ?", (username,))
            self.db.execute("DELETE FROM invites WHERE note = ?", (f"von:{username}",))
            self.db.execute("DELETE FROM accounts WHERE username = ?", (username,))
            self.db.execute("INSERT OR IGNORE INTO vergeben VALUES (?)", (name_mark(username),))
        self.forget_orphans()
        self.empty_log()

    def add_device(self, username, identity):
        """Another device of an existing account (called by an already signed-in device)."""
        with self.lock:
            return self._add_device(username, identity)

    def device_room(self, username):
        return self.db.execute("SELECT COUNT(*) FROM devices WHERE username = ?", (username,)).fetchone()[0] < DEVICES

    def replace_device(self, username, old, identity):
        """[old] came back from a backup as a new device and is signed out right after. So that never fails for want of room: each may bring one
        beyond it, begun anew the one before goes – and a new one brings none before its old one is gone. None: no room."""
        with self.change():
            if not self.device_room(username):
                if self.db.execute("SELECT 1 FROM ersatz e JOIN devices d ON d.id = e.alt WHERE e.neu = ?", (old,)).fetchone():
                    return None
                for (unfinished,) in self.db.execute("SELECT neu FROM ersatz WHERE alt = ?", (old,)).fetchall():
                    self._forget_device(unfinished)
            device, token = self._add_device(username, identity)
            self.db.execute("INSERT INTO ersatz (neu, alt) VALUES (?, ?)", (device, old))
            return device, token

    def _add_device(self, username, identity):
        device = secrets.token_hex(8)
        token = secrets.token_urlsafe(32)
        self.db.execute("INSERT INTO devices (id, username, token, identity, created) VALUES (?, ?, ?, ?, ?)",
                        (device, username, token_hash(token), identity, self.clock()))
        return device, token

    def _forget_device(self, device):
        """Everything of a signed-out device, at once (Michelle 09.10.: its mailbox must not stay): mailbox, key packages,
        last resort, attachment entries – explicitly, not only by cascade – then the device."""
        for table in ("messages", "key_packages", "last_resort", "ganze_pakete", "ganze_reserve", "attachments", "teile"):
            self.db.execute(f"DELETE FROM {table} WHERE device = ?", (device,))
        self.db.execute("DELETE FROM devices WHERE id = ?", (device,))

    def own_devices(self, username):
        """My devices with the day they signed in – only for myself (no names: they would be plain text here)."""
        rows = self.db.execute("SELECT id, created FROM devices WHERE username = ? ORDER BY created", (username,)).fetchall()
        return [{"device": d, "created": int(c)} for d, c in rows]

    # Linking a device (card da5cbfcb) ---------------------------------------------------------------

    # Linking (6c9e0340). The new device leaves the hash of a secret when it asks for the code: only who knows the secret
    # goes on – hearing or seeing the code is not enough. Then both sides agree on a number to compare: the new device
    # fixes its key first (commitment), the existing one answers with a random value, only then the key is shown. So
    # nobody in between, this server included, can try keys until the six digits match. Each step happens once.

    def link_open(self, proof, minutes=10):
        """A new device asks to join an account: a code to show (QR + 8 signs), nobody's yet."""
        code = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(4)) + "-" + "".join(secrets.choice(INVITE_ALPHABET) for _ in range(4))
        with self.lock:
            self.db.execute("DELETE FROM links WHERE expires < ?", (self.clock(),))
            self.db.execute("INSERT INTO links (code, expires, proof) VALUES (?, ?, ?)", (code, self.clock() + minutes * 60, proof))
        return code

    def _link_step(self, code, sql, values, where):
        """One step of a link that is still valid – True when exactly this step was due."""
        with self.lock:
            done = self.db.execute(f"UPDATE links SET {sql} WHERE code = ? AND expires >= ? AND {where[0]}",
                                   (*values, invite_key(code), self.clock(), *where[1:]))
            return done.rowcount == 1

    def link_accept(self, code, username, acceptor):
        """An existing device of [username] says: that code may be my new device. False when unknown, expired or taken.
        Nothing is signed in by this. There are always 5 more minutes to compare the number."""
        return self._link_step(code, "username = ?, acceptor = ?, expires = MAX(expires, ?)",
                               (username, acceptor, self.clock() + 300), ("username IS NULL",))

    def link_commit(self, code, secret, commitment):
        return self._link_step(code, "commitment = ?", (commitment,),
                               ("proof = ? AND username IS NOT NULL AND commitment IS NULL", token_hash(secret)))

    def link_nonce(self, code, acceptor, nonce):
        return self._link_step(code, "nonce = ?", (nonce,), ("acceptor = ? AND commitment IS NOT NULL AND nonce IS NULL", acceptor))

    def link_key(self, code, secret, identity, salt):
        return self._link_step(code, "identity = ?, salt = ?", (identity, salt),
                               ("proof = ? AND nonce IS NOT NULL AND identity IS NULL", token_hash(secret)))

    def link_confirm(self, code, acceptor, identity):
        """„Verbinden“ on the existing device – for exactly the key whose number was compared."""
        return self._link_step(code, "confirmed = 1", (), ("acceptor = ? AND identity = ? AND confirmed = 0", acceptor, identity))

    def link_reject(self, code, acceptor):
        with self.lock:
            return self.db.execute("DELETE FROM links WHERE code = ? AND acceptor = ? AND device IS NULL",
                                   (invite_key(code), acceptor)).rowcount == 1

    def link_state(self, code):
        """What both sides need for the next step; None if gone. Never the secret's hash."""
        row = self.db.execute("SELECT username, commitment, nonce, identity, salt, confirmed, device, expires FROM links WHERE code = ?",
                              (invite_key(code),)).fetchone()
        if row is None or row[7] < self.clock():
            return None
        names = ("username", "festlegung", "zufall", "identity", "salz", "bestaetigt", "device")
        state = {k: v for k, v in zip(names, row) if v}
        # The device is named once its key packages lie here (the last resort comes last): the other side takes it into the
        # conversations at that moment, and without packages it stayed outside – no group, no history, no error.
        if "device" in state and not self.db.execute("SELECT 1 FROM last_resort WHERE device = ?", (state["device"],)).fetchone():
            del state["device"]
        return state

    def link_finish(self, code, secret):
        """The new device signs in with the confirmed key – once. (device, token, username) or None."""
        key = invite_key(code)
        with self.change():
            row = self.db.execute("SELECT username, identity FROM links WHERE code = ? AND expires >= ? AND proof = ? AND confirmed = 1 "
                                  "AND device IS NULL", (key, self.clock(), token_hash(secret))).fetchone()
            if row is None or not self.device_room(row[0]):       # confirmed several at once
                return None
            device, token = self._add_device(row[0], row[1])
            self.db.execute("UPDATE links SET device = ? WHERE code = ?", (device, key))
            return device, token, row[0]

    def remove_own_device(self, username, device):
        """One of my other devices signs out (from the list of my devices). False if it is not mine."""
        with self.change():
            if not self.db.execute("SELECT 1 FROM devices WHERE id = ? AND username = ?", (device, username)).fetchone():
                return False
            self._forget_device(device)
        self.empty_log()
        return True

    def renew_token(self, device):
        """A new token for this device. The old one works until the new one is used for the first time, and not any longer (Michelle zu
        f09a8086: copies of an old account.json must not keep fetching): so a device always has one that counts, even if this answer
        never arrived or was not written down."""
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.db.execute("UPDATE devices SET token_neu = ? WHERE id = ?", (token_hash(token), device))
        return token

    def device_for_token(self, token):
        """(device_id, username) for a bearer token, or None."""
        mark = token_hash(token)
        # both at once: asked one after the other, another request could make the new one the only one in between, and neither would find it
        row = self.db.execute("SELECT id, username, token = ? FROM devices WHERE token = ? OR token_neu = ?", (mark, mark, mark)).fetchone()
        if not row:
            return None
        if not row[2]:          # used for the first time: from now on the only one
            with self.lock:
                self.db.execute("UPDATE devices SET token = token_neu, token_neu = NULL WHERE token_neu = ?", (mark,))
        return row[0], row[1]

    def remove_device(self, device):
        with self.change():
            self._forget_device(device)
        self.empty_log()

    def devices(self, username):
        """Public directory entry: device ids and identity keys – what a sender needs to verify."""
        rows = self.db.execute("SELECT id, identity FROM devices WHERE username = ? ORDER BY created",
                               (username,)).fetchall()
        return [{"device": d, "identity": i} for d, i in rows]

    def ready_for_others(self, username):
        """The devices of this person that can be in a conversation with people on other servers: those with key packages for it."""
        return {row[0] for row in self.db.execute("SELECT r.device FROM ganze_reserve r JOIN devices d ON d.id = r.device WHERE d.username = ?", (username,))}

    # The signed list of devices ----------------------------------------------------------------

    def device_list(self, username, start, most=200):
        """The entries from number [start] on (at most [most]) and the number of the last one there is (0: none)."""
        rows = self.db.execute("SELECT eintrag FROM geraeteliste WHERE username = ? AND nummer >= ? ORDER BY nummer LIMIT ?",
                               (username, start, most)).fetchall()
        last = self.db.execute("SELECT MAX(nummer) FROM geraeteliste WHERE username = ?", (username,)).fetchone()[0]
        return [r[0] for r in rows], last or 0

    @staticmethod
    def list_entry(entry):
        """(number, hash of the entry before, own hash) – the head of an entry and the hash the devices reckon with."""
        if len(entry) < 135 or entry[0] != 1:
            raise ValueError("kein Eintrag")
        return int.from_bytes(entry[1:5], "big"), entry[5:37], hashlib.sha256(b"LiChat-Geraeteliste-1\n" + entry[:-64]).digest()

    def device_list_next(self, username, entries):
        """Appends what follows on the last entry, all or nothing. What is there already may come along (an answer that got
        lost, a server set back to an older copy). LookupError: another entry stands there, or one is missing before it."""
        read = [(*self.list_entry(e), e) for e in entries]
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            last, end = self.db.execute("SELECT nummer, pruefsumme FROM geraeteliste WHERE username = ? ORDER BY nummer DESC LIMIT 1",
                                        (username,)).fetchone() or (0, bytes(32))
            for number, before, own, entry in read:
                if 1 <= number <= last:
                    if self.db.execute("SELECT pruefsumme FROM geraeteliste WHERE username = ? AND nummer = ?", (username, number)).fetchone()[0] != own:
                        raise LookupError
                    continue
                if number != last + 1 or before != end or number > LIST_MAX:
                    raise LookupError
                self.db.execute("INSERT INTO geraeteliste VALUES (?, ?, ?, ?)", (username, number, own, entry))
                last, end = number, own
            return last

    # MLS key packages ---------------------------------------------------------------------------

    def fixed_address(self, wanted):
        """The address behind this server's names. Kept beside the data from the first start with one: names with it stand in
        everybody's conversations, so another one never takes its place. None: none yet."""
        path = self.dir / "adresse"
        kept = path.read_text().strip() if path.exists() else ""
        if wanted and kept and wanted != kept:
            raise SystemExit(f"LICHAT_ADRESSE ist {wanted}, aber dieser Server heißt schon {kept}. Die Adresse steht in den Gesprächen "
                             f"aller Geräte und lässt sich nicht mehr ändern. Bitte wieder {kept} eintragen.")
        if wanted and not kept:
            if len(wanted) > 253 or not ADDRESS.fullmatch(wanted):
                raise SystemExit(f"LICHAT_ADRESSE „{wanted}“ ist keine Adresse. Erwartet wird ein Name wie example.org, ohne https:// und ohne Port.")
            path.write_text(wanted + "\n")
        return kept or wanted or None

    def supply(self, device):
        return {name: self.db.execute(f"SELECT COUNT(*) FROM {table} WHERE device = ?", (device,)).fetchone()[0]
                for name, table in (("da", "key_packages"), ("ganz", "ganze_pakete"))}

    def add_key_packages(self, device, blobs, instead=False, whole=False):
        """[instead]: in place of the supply still there (its packages say something that no longer holds). [whole]: those with the
        whole address."""
        table = "ganze_pakete" if whole else "key_packages"
        with self.change():
            if instead and len(blobs) <= MAX_KEY_PACKAGES:
                self.db.execute(f"DELETE FROM {table} WHERE device = ?", (device,))
            have = self.db.execute(f"SELECT COUNT(*) FROM {table} WHERE device = ?", (device,)).fetchone()[0]
            if have + len(blobs) > MAX_KEY_PACKAGES:
                raise ValueError("too many")
            self.db.executemany(f"INSERT INTO {table} (device, blob) VALUES (?, ?)", [(device, b) for b in blobs])
            return have + len(blobs)

    def set_last_resort(self, device, blob, whole=False):
        """The device's last-resort key package (MLS RFC 9420 §16.8): handed out when the supply is empty and never
        used up, so nobody can make a device unreachable by claiming all its packages (Michelle 3c7ea47d)."""
        with self.lock:
            self.db.execute(f"INSERT OR REPLACE INTO {'ganze_reserve' if whole else 'last_resort'} VALUES (?, ?)", (device, blob))

    def claim_key_packages(self, username, only=None, whole=False):
        """One key package per device of the user (or only of device [only]); each package is used only once (MLS) –
        when none is left, the device's last-resort package (kept)."""
        out = []
        supply, reserve = ("ganze_pakete", "ganze_reserve") if whole else ("key_packages", "last_resort")
        with self.change():
            for device, _identity in self.db.execute(
                    "SELECT id, identity FROM devices WHERE username = ? ORDER BY created", (username,)).fetchall():
                if only and device != only:
                    continue
                row = self.db.execute(f"SELECT id, blob FROM {supply} WHERE device = ? ORDER BY id LIMIT 1",
                                      (device,)).fetchone()
                if row:
                    self.db.execute(f"DELETE FROM {supply} WHERE id = ?", (row[0],))
                    out.append({"device": device, "key_package": row[1]})
                else:
                    last = self.db.execute(f"SELECT blob FROM {reserve} WHERE device = ?", (device,)).fetchone()
                    if last:
                        out.append({"device": device, "key_package": last[0], "last_resort": True})
        return out

    def key_package_count(self, device):
        return self.db.execute("SELECT COUNT(*) FROM key_packages WHERE device = ?", (device,)).fetchone()[0]

    # Mailboxes -----------------------------------------------------------------------------------

    def deliver(self, devices, blob, kind=None):
        """Puts one encrypted message into the mailbox of each device. Unknown devices are skipped
        and reported, so the sender can refresh its view of the recipient; a full mailbox too.
        [kind]: „fediverse“ – only this server says that, never whoever sends a packet (fediverse.py)."""
        with self.change():
            return self._deliver(devices, blob, kind)

    def _deliver(self, devices, blob, kind=None):
        known, unknown, full = [], [], []
        for device in devices:
            if self.db.execute("SELECT 1 FROM devices WHERE id = ?", (device,)).fetchone():
                count, size = self.db.execute("SELECT COUNT(*), COALESCE(SUM(LENGTH(blob)), 0) FROM messages WHERE device = ?",
                                              (device,)).fetchone()
                if count >= MAILBOX_MESSAGES or size + len(blob) > MAILBOX_BYTES:
                    full.append(device)
                    continue
                self.db.execute("INSERT INTO messages (device, blob, received, art) VALUES (?, ?, ?, ?)",
                                (device, blob, self.clock(), kind))
                known.append(device)
            else:
                unknown.append(device)
        return known, unknown, full

    def fetch(self, device, limit=100):
        rows = self.db.execute("SELECT id, blob, received, art FROM messages WHERE device = ? ORDER BY id LIMIT ?",
                               (device, limit)).fetchall()
        return [{"id": i, "blob": b, "received": r, "art": a} for i, b, r, a in rows]

    def acknowledge(self, device, ids):
        """Delivered: gone at once (only the device's own messages)."""
        with self.lock:
            gone = self.db.executemany("DELETE FROM messages WHERE device = ? AND id = ?", [(device, i) for i in ids]).rowcount
        if gone > 0:
            self.empty_log_soon()

    def purge(self):
        """Unfetched messages and attachments older than 30 days and expired invitations go."""
        with self.lock:
            now = self.clock()
            gone = self.db.execute("DELETE FROM messages WHERE received < ?", (now - KEEP_UNFETCHED,)).rowcount
            self.db.execute("DELETE FROM invites WHERE expires < ?", (now - KEEP_UNFETCHED,))       # until then: „abgelaufen“, not „ungültig“
            self.db.execute("DELETE FROM betreiber_einladung WHERE code NOT IN (SELECT code FROM invites)")
            self.db.execute("DELETE FROM invite_used WHERE expires < ?", (now,))
            self.db.execute("DELETE FROM pins WHERE expires < ?", (now,))
            self.db.execute("DELETE FROM zustellschluessel WHERE gueltig_bis < ?", (now,))
            self.db.execute("DELETE FROM anfragen WHERE eingang < ?", (now - KEEP_UNFETCHED,))
            self.db.execute("DELETE FROM beitritte WHERE eingang < ?", (now - KEEP_UNFETCHED,))
            self.db.execute("DELETE FROM eingang WHERE seit < ?", (now - KEEP_UNFETCHED,))
            self.db.execute("DELETE FROM ausgang WHERE erstellt < ?", (now - KEEP_UNFETCHED,))
            self.db.execute("DELETE FROM angekommen WHERE erstellt < ?", (now - KEEP_UNFETCHED - 86400,))
            # Changes as long as unfetched messages; what only says who may change next, a year (else a quiet group is open).
            self.db.execute("DELETE FROM ordnung WHERE erstellt < ? AND (aenderung IS NOT NULL OR erstellt < ?)",
                            (now - KEEP_UNFETCHED, now - 365 * 86400))
            old = [row[0] for row in self.db.execute("SELECT id FROM attachments WHERE created < ?", (now - KEEP_UNFETCHED,))]
            old += [row[0] for row in self.db.execute(
                "SELECT a.id FROM attachments a JOIN once o ON o.id = a.id WHERE a.created < ? AND a.created >= ?", (now - KEEP_ONCE, now - KEEP_UNFETCHED))]
            old += [row[0] for row in self.db.execute("SELECT id FROM befristet WHERE bis <= ?", (now,))]
            self.db.executemany("DELETE FROM attachments WHERE id = ?", [(i,) for i in old])
        for attachment in old:
            self.attachment_path(attachment).unlink(missing_ok=True)
        self.pieces.purge()
        self.forget_orphans()
        self.empty_log()
        return gone

    # Order of group changes (5f2fec5e) -----------------------------------------------------------

    def take_turn(self, name, epoch, access, following, change):
        """The first change of an epoch wins. None: it is this one (also when asked again – the answer may have got lost);
        bytes: the change that was first; PermissionError: not from this epoch. [following]: the next epoch's access, so
        whoever this change removes is out at once. An epoch nobody opened (older apps change without the list) is taken by
        whoever comes first – the change before it, when it comes through the list, puts that right."""
        held = hashlib.sha256(bytes.fromhex(access)).hexdigest()
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT zugang, aenderung FROM ordnung WHERE liste = ? AND epoche = ?", (name, epoch)).fetchone()
            if row and row[0] != held:
                raise PermissionError
            if row and row[1] is not None:
                return None if row[1] == change else row[1]
            now = self.clock()
            self.db.execute("INSERT OR REPLACE INTO ordnung VALUES (?, ?, ?, ?, ?)", (name, epoch, held, change, now))
            self.db.execute("DELETE FROM ordnung WHERE liste = ? AND epoche = ? AND zugang != ?", (name, epoch + 1, following))
            self.db.execute("INSERT OR IGNORE INTO ordnung VALUES (?, ?, ?, NULL, ?)", (name, epoch + 1, following, now))
            return None

    def turn_taken(self, name, epoch, access):
        """The change that ended this epoch, for a device that missed it – or None."""
        row = self.db.execute("SELECT aenderung FROM ordnung WHERE liste = ? AND epoche = ? AND zugang = ?",
                              (name, epoch, hashlib.sha256(bytes.fromhex(access)).hexdigest())).fetchone()
        return row[0] if row else None

    # Other servers (verbund.py) --------------------------------------------------------------------

    def server_key(self):
        """This server's own signing key – made once, readable for the server only."""
        path = self.dir / "serverschluessel"
        if not path.exists():
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
                out.write(secrets.token_bytes(32))
        return path.read_bytes()

    def other_server(self, address):
        row = self.db.execute("SELECT ort, schluessel, ort_bis FROM andere_server WHERE adresse = ?", (address,)).fetchone()
        return dict(zip(("ort", "schluessel", "ort_bis"), row)) if row else None

    def remember_server(self, address, place, key, until):
        """The key only the first time: another one never takes its place by itself."""
        with self.lock:
            self.db.execute("INSERT INTO andere_server (adresse, ort, schluessel, ort_bis) VALUES (?, ?, ?, ?) "
                            "ON CONFLICT (adresse) DO UPDATE SET ort = excluded.ort, ort_bis = excluded.ort_bis WHERE schluessel = excluded.schluessel",
                            (address, place, key, until))

    def server_warned(self, address):
        """True once a day: time to say it again."""
        with self.lock:
            return self.db.execute("UPDATE andere_server SET gewarnt = ? WHERE adresse = ? AND gewarnt < ?",
                                   (self.clock(), address, self.clock() - 86400)).rowcount == 1

    def forget_server(self, address):
        with self.lock:
            return self.db.execute("DELETE FROM andere_server WHERE adresse = ?", (address,)).rowcount == 1

    def delivery_key(self, username):
        """The hash of the key that counts now, or None."""
        row = self.db.execute("SELECT pruefsumme FROM zustellschluessel WHERE username = ? AND gueltig_bis IS NULL", (username,)).fetchone()
        return row[0] if row else None

    def set_delivery_key(self, username, hashed, instead, always=False):
        """A person's first delivery key, or a new one for [instead] – that one still opens for a while. [always]: whatever it is. False: another of their
        devices was quicker."""
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT pruefsumme FROM zustellschluessel WHERE username = ? AND gueltig_bis IS NULL", (username,)).fetchone()
            now = row[0] if row else None
            if now == hashed:
                return True
            if (now != instead and not always) or self.db.execute("SELECT 1 FROM zustellschluessel WHERE pruefsumme = ?", (hashed,)).fetchone():
                return False
            # the one before that is over at once
            self.db.execute("DELETE FROM zustellschluessel WHERE username = ? AND gueltig_bis IS NOT NULL", (username,))
            self.db.execute("UPDATE zustellschluessel SET gueltig_bis = ? WHERE username = ?", (self.clock() + KEY_GRACE, username))
            self.db.execute("INSERT INTO zustellschluessel VALUES (?, ?, NULL)", (hashed, username))
            return True

    # Requests ------------------------------------------------------------------------------------

    def request_key(self, username):
        """(public key, whether they want requests), or None."""
        row = self.db.execute("SELECT schluessel, offen FROM anfrageschluessel WHERE username = ?", (username,)).fetchone()
        return (row[0], bool(row[1])) if row else None

    def set_request_key(self, username, key, wanted, always=False):
        """False: there is another key already, of another of their devices."""
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT schluessel FROM anfrageschluessel WHERE username = ?", (username,)).fetchone()
            if row and row[0] != key:
                if not always:
                    return False
                self.db.execute("DELETE FROM anfragen WHERE username = ?", (username,))         # nobody can open them any more
            self.db.execute("INSERT OR REPLACE INTO anfrageschluessel VALUES (?, ?, ?)", (username, key, int(wanted)))
            return True

    def keep_request(self, username, address, who, packet):
        """One from each: a new one takes the place of the last, after an answer none counts for a while. No server gets more than a few
        places; with the list full, the oldest of whichever server has the most makes room."""
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            found = self.request_key(username)
            if not found or not found[1] or address in self.request_blocks(username):
                return
            if self.db.execute("UPDATE anfragen SET paket = ? WHERE username = ? AND adresse = ? AND wer = ? AND paket IS NOT NULL",
                               (packet, username, address, who)).rowcount:
                return
            if self.db.execute("SELECT 1 FROM anfragen WHERE username = ? AND adresse = ? AND wer = ?", (username, address, who)).fetchone():
                return                       # answered
            each = dict(self.db.execute("SELECT adresse, COUNT(*) FROM anfragen WHERE username = ? AND paket IS NOT NULL GROUP BY adresse", (username,)))
            today = self.db.execute("SELECT COUNT(*) FROM anfragen WHERE username = ? AND adresse = ? AND eingang > ?", (username, address, self.clock() - 86400)).fetchone()[0]
            mine = each.get(address, 0)
            if mine >= OPEN_EACH or today >= NEW_EACH:
                return
            if sum(each.values()) >= OPEN_REQUESTS:
                loudest = max(each, key=each.get)
                if each[loudest] <= mine + 1:            # nobody has more than their share
                    return
                self.db.execute("DELETE FROM anfragen WHERE id = (SELECT id FROM anfragen WHERE username = ? AND adresse = ? AND paket IS NOT NULL "
                                "ORDER BY eingang, rowid LIMIT 1)", (username, loudest))
            self.db.execute("INSERT INTO anfragen VALUES (?, ?, ?, ?, ?, ?)", (secrets.token_hex(8), username, address, who, packet, self.clock()))

    def come_in(self, kind, name, address, who, packet):
        """Kept whether there is somebody of that [name] or not. False: too much lies here already."""
        with self.change():
            if self.db.execute("SELECT COUNT(*) FROM eingang").fetchone()[0] >= COME_IN:
                return False
            self.db.execute("INSERT INTO eingang (art, name, adresse, wer, paket, seit) VALUES (?, ?, ?, ?, ?, ?)", (kind, name, address, who, packet, self.clock()))
            return True

    def come_in_next(self, skip=()):
        """→ (id, kind, name, address, who, packet) of the oldest one, or None."""
        return self.db.execute("SELECT id, art, name, adresse, wer, paket FROM eingang WHERE id NOT IN (SELECT value FROM json_each(?)) ORDER BY id LIMIT 1",
                               (json.dumps(list(skip)),)).fetchone()

    def come_in_done(self, number):
        with self.lock:
            self.db.execute("DELETE FROM eingang WHERE id = ?", (number,))

    def request_blocks(self, username):
        """The servers this person wants no requests from."""
        return [row[0] for row in self.db.execute("SELECT adresse FROM anfragen_gesperrt WHERE username = ? ORDER BY adresse", (username,))]

    def requests_from(self, username, address, block=None):
        """All that wait from one server are answered. [block]: none from there any more (True), or again (False). False: too many blocked."""
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if block is False:
                self.db.execute("DELETE FROM anfragen_gesperrt WHERE username = ? AND adresse = ?", (username, address))
                return True
            if block:
                blocked = self.request_blocks(username)
                if address not in blocked and len(blocked) >= BLOCKED_SERVERS:
                    return False
                self.db.execute("INSERT OR IGNORE INTO anfragen_gesperrt VALUES (?, ?)", (username, address))
            self.db.execute("UPDATE anfragen SET paket = NULL WHERE username = ? AND adresse = ? AND paket IS NOT NULL", (username, address))
            return True

    def requests(self, username):
        return [{"id": i, "server": a, "paket": p, "eingang": t} for i, a, p, t in self.db.execute(
            "SELECT id, adresse, paket, eingang FROM anfragen WHERE username = ? AND paket IS NOT NULL ORDER BY eingang", (username,))]

    def requests_mark(self, username):
        """Changes with every request that comes, goes or is replaced, and with the blocked servers; None without any."""
        waiting = [r["id"].encode() + r["paket"][:32] for r in self.requests(username)] + [f"/{a}".encode() for a in self.request_blocks(username)]
        return hashlib.sha256(b"".join(waiting)).hexdigest()[:16] if waiting else None

    def answer_request(self, username, request):
        with self.lock:
            return self.db.execute("UPDATE anfragen SET paket = NULL WHERE username = ? AND id = ? AND paket IS NOT NULL", (username, request)).rowcount == 1

    # Joining a group by its link ------------------------------------------------------------------

    def set_joins(self, username, wanted):
        with self.change():
            if wanted:
                self.db.execute("INSERT OR IGNORE INTO beitritte_offen VALUES (?)", (username,))
            else:
                self.db.execute("DELETE FROM beitritte_offen WHERE username = ?", (username,))
                self.db.execute("DELETE FROM beitritte WHERE username = ?", (username,))

    def joins_wanted(self, username):
        return self.db.execute("SELECT 1 FROM beitritte_offen WHERE username = ?", (username,)).fetchone() is not None

    def keep_join(self, username, address, who, packet):
        """[who]: this one asking, the same when it is sent again. → "neu", "da" (sent again, or answered), "voll", or None: no link holds."""
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if not self.joins_wanted(username) or address in self.request_blocks(username):
                return None
            if self.db.execute("SELECT 1 FROM beitritte WHERE username = ? AND adresse = ? AND wer = ?", (username, address, who)).fetchone():
                return "da"
            if self.db.execute("SELECT COUNT(*) FROM beitritte WHERE username = ? AND paket IS NOT NULL", (username,)).fetchone()[0] >= OPEN_JOINS:
                return "voll"
            self.db.execute("INSERT INTO beitritte VALUES (?, ?, ?, ?, ?, ?)", (secrets.token_hex(8), username, address, who, packet, self.clock()))
            return "neu"

    def joins(self, username):
        return [{"id": i, "server": a, "paket": p, "eingang": t} for i, a, p, t in self.db.execute(
            "SELECT id, adresse, paket, eingang FROM beitritte WHERE username = ? AND paket IS NOT NULL ORDER BY eingang, rowid", (username,))]

    def joins_mark(self, username):
        """Changes with every one that comes or goes; None without any."""
        waiting = [i for i, in self.db.execute("SELECT id FROM beitritte WHERE username = ? AND paket IS NOT NULL ORDER BY id", (username,))]
        return hashlib.sha256("".join(waiting).encode()).hexdigest()[:16] if waiting else None

    def answer_join(self, username, request):
        with self.lock:
            return self.db.execute("UPDATE beitritte SET paket = NULL WHERE username = ? AND id = ? AND paket IS NOT NULL", (username, request)).rowcount == 1

    def opened_by(self, key):
        """Whose delivery key this is, or None."""
        row = self.db.execute("SELECT username FROM zustellschluessel WHERE pruefsumme = ? AND (gueltig_bis IS NULL OR gueltig_bis > ?)",
                              (hashlib.sha256(bytes.fromhex(key)).hexdigest(), self.clock())).fetchone()
        return row[0] if row else None

    def deliver_from(self, address, mark, username, devices, blob):
        """A packet from another server for devices of [username] – once, however often it is sent. Whose mailbox was full gets it when
        it is sent again and there is room. → (answer, devices to ring for)"""
        with self.change():
            row = self.db.execute("SELECT antwort FROM angekommen WHERE adresse = ? AND kennung = ?", (address, mark)).fetchone()
            before = json.loads(row[0]) if row else None
            if before and not before["full"]:
                return before, []
            theirs = {d["device"] for d in self.devices(username)}
            known, unknown, full = self._deliver([d for d in (before["full"] if before else devices) if d in theirs], blob)
            answer = {"unknown": before["unknown"] if before else sorted(set(unknown) | set(devices) - theirs), "full": full}
            self.db.execute("INSERT INTO angekommen VALUES (?, ?, ?, ?) ON CONFLICT (adresse, kennung) DO UPDATE SET antwort = excluded.antwort",
                            (address, mark, json.dumps(answer), self.clock()))
        return answer, known

    # What waits for another server, in the order it was written. [voll]: this one device's mailbox there was full; its packets wait until
    # [ab], then the oldest of them goes to see whether there is room.

    def _outbox_insert(self, address, key, devices, blob, mark, since, full=None, until=None):
        self.db.execute("INSERT INTO ausgang (adresse, schluessel, geraete, blob, kennung, erstellt, voll, ab) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (address, key, json.dumps(devices), blob, mark, since, full, until))

    def outbox_put(self, address, key, devices, blob, mark):
        """→ (those of [devices] it waits for because their mailbox is full, those it is not kept for: too much is waiting)."""
        with self.change():
            full = self._outbox_behind(address)
            behind = [d for d in devices if d in full]            # what is older goes first
            others, kept = [d for d in devices if d not in full], []
            if others:
                count, size = self.db.execute("SELECT COUNT(*), COALESCE(SUM(LENGTH(blob)), 0) FROM ausgang WHERE adresse = ? AND voll IS NULL", (address,)).fetchone()
                if count >= OUTBOX_PACKETS or size + len(blob) > OUTBOX_BYTES:
                    return [], devices
                self._outbox_insert(address, key, others, blob, mark, self.clock())
            for device in behind:
                if self._outbox_room_for(full, device, len(blob)):
                    self._outbox_insert(address, key, [device], blob, secrets.token_hex(16), self.clock(), device, full[device][0])
                    kept.append(device)
            return kept, [d for d in behind if d not in kept]

    def _outbox_behind(self, address):
        """{device whose mailbox is full: [when to look again, packets, bytes]}"""
        return {d: list(more) for d, *more in self.db.execute(
            "SELECT voll, MIN(ab), COUNT(*), SUM(LENGTH(blob)) FROM ausgang WHERE adresse = ? AND voll IS NOT NULL GROUP BY voll", (address,))}

    @staticmethod
    def _outbox_room_for(full, device, size):
        """Room for one more packet behind that full mailbox – then it is counted in [full]."""
        there = full.setdefault(device, [None, 0, 0])
        if there[1] >= FULL_PACKETS or there[2] + size > FULL_BYTES or sum(f[1] for f in full.values()) >= FULL_PACKETS_ALL or sum(f[2] for f in full.values()) + size > FULL_BYTES_ALL:
            return False
        there[1], there[2] = there[1] + 1, there[2] + size
        return True

    def outbox_next(self, address, count, size, skip=()):
        """The oldest ones whose time has come, together at most [size] bytes – but always one."""
        look = [row[0] for row in self.db.execute("SELECT MIN(id) FROM ausgang WHERE adresse = ? AND voll IS NOT NULL GROUP BY voll HAVING MIN(ab) <= ?", (address, self.clock()))]
        out, total = [], 0
        for i, key, devices, blob, mark, full in self.db.execute(
                "SELECT id, schluessel, geraete, blob, kennung, voll FROM ausgang WHERE adresse = ? AND (voll IS NULL OR id IN (SELECT value FROM json_each(?))) "
                "AND id NOT IN (SELECT value FROM json_each(?)) ORDER BY id LIMIT ?", (address, json.dumps(look), json.dumps(list(skip)), count)):
            total += len(blob)
            if out and total > size:
                break
            out.append({"id": i, "schluessel": key, "geraete": json.loads(devices), "blob": blob, "kennung": mark, "voll": full})
        return out

    def outbox_full(self, address, row, full, wait):
        """The mailboxes of [full] had no room for this packet: it waits, for each of them on its own. Returns those it is not kept for."""
        until = self.clock() + wait
        with self.change():
            # Another mark: an older server says „full“ for the same one ever after.
            behind, over = self._outbox_behind(address), []
            for device in full:
                if not self._outbox_room_for(behind, device, len(row["blob"])):
                    over.append(device)
                    continue
                self.db.execute("INSERT INTO ausgang (adresse, schluessel, geraete, blob, kennung, erstellt, voll, ab) "
                                "SELECT adresse, schluessel, ?, blob, ?, erstellt, ?, ? FROM ausgang WHERE id = ?", (json.dumps([device]), secrets.token_hex(16), device, until, row["id"]))
            self.db.execute("DELETE FROM ausgang WHERE id = ?", (row["id"],))
            return over

    def outbox_still_full(self, address, row, wait):
        with self.change():
            self.db.execute("UPDATE ausgang SET kennung = ? WHERE id = ?", (secrets.token_hex(16), row["id"]))
            self.db.execute("UPDATE ausgang SET ab = ? WHERE adresse = ? AND voll = ?", (self.clock() + wait, address, row["voll"]))

    def outbox_room(self, address, device):
        """There is room again: all of it may go."""
        with self.lock:
            self.db.execute("UPDATE ausgang SET voll = NULL, ab = NULL WHERE adresse = ? AND voll = ?", (address, device))

    def outbox_done(self, ids):
        with self.lock:
            gone = self.db.executemany("DELETE FROM ausgang WHERE id = ?", [(i,) for i in ids]).rowcount
        if gone > 0:
            self.empty_log_soon()

    def other_servers(self):
        """For the operator: [(address, how much waits for it)]"""
        return self.db.execute("SELECT adresse, SUM(n) FROM (SELECT adresse, 0 AS n FROM andere_server UNION ALL SELECT adresse, 1 FROM ausgang) "
                               "GROUP BY adresse ORDER BY adresse").fetchall()

    def outbox_addresses(self, due=False):
        """[due]: only those for which something may go now."""
        return [row[0] for row in self.db.execute("SELECT DISTINCT adresse FROM ausgang WHERE NOT ? OR voll IS NULL OR ab <= ?", (due, self.clock()))]

    def outbox_marks(self, address):
        return {row[0] for row in self.db.execute("SELECT kennung FROM ausgang WHERE adresse = ?", (address,))}

    # Contact PINs --------------------------------------------------------------------------------

    def create_pin(self, username, minutes=10):
        """A PIN for „Kontakt hinzufügen“: 8 signs without I/L/O/0/1, 10 minutes, once; the user's earlier PIN goes."""
        pin = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(4)) + "-" + "".join(secrets.choice(INVITE_ALPHABET) for _ in range(4))
        with self.change():
            self.db.execute("DELETE FROM pins WHERE username = ? OR expires < ?", (username, self.clock()))
            self.db.execute("INSERT INTO pins VALUES (?, ?, ?)", (pin, username, self.clock() + minutes * 60))
        return pin

    def redeem_pin(self, pin):
        """The user behind a PIN – and the PIN is gone (once). None when unknown or expired."""
        key = invite_key(pin)
        with self.lock:
            row = self.db.execute("SELECT username, expires FROM pins WHERE pin = ?", (key,)).fetchone()
            self.db.execute("DELETE FROM pins WHERE pin = ? OR expires < ?", (key, self.clock()))
        return row[0] if row and row[1] >= self.clock() else None

    # Attachments ---------------------------------------------------------------------------------

    def attachment_path(self, attachment):
        return self.dir / "anhaenge" / attachment

    def keep_attachment(self, device, stream, size, username=None):
        """Stores [size] bytes from [stream] under a new random id (128 bits – whoever knows it may fetch it; it only
        travels inside the end-to-end encrypted message). Over the device's quota: ValueError. [username]: a status of theirs."""
        def room():
            open_, used = self.db.execute("SELECT COUNT(*), COALESCE(SUM(a.size), 0) FROM befristet b JOIN attachments a ON a.id = b.id JOIN devices d ON d.id = a.device "
                                          "WHERE d.username = ? AND b.bis > ?", (username, self.clock())).fetchone()
            if open_ >= STATUS_OPEN or used + size > STATUS_ALL:
                raise ValueError("Status")

        def fits():
            if username:
                room()
            if self.pieces.used(device) + size > self.pieces.limits.device:
                raise NoRoom("kontingent")
        with self.lock:
            fits()
            self.pieces.disk(size, small=True)
        attachment = secrets.token_hex(16)
        folder = self.dir / "anhaenge"
        folder.mkdir(exist_ok=True, mode=0o700)
        part = folder / (attachment + ".teil")
        written = 0
        with open(part, "wb") as out:
            while written < size:
                chunk = stream.read(min(1 << 20, size - written))
                if not chunk:
                    break
                out.write(chunk)
                written += len(chunk)
        if written != size:
            part.unlink(missing_ok=True)
            raise EOFError("unvollständig")
        with self.lock:      # name and row together: „forget_orphans“ in between took a finished upload for an orphan
            try:
                fits()                   # others may have come in meanwhile (323e61fa)
            except ValueError:
                part.unlink(missing_ok=True)
                raise
            part.rename(folder / attachment)
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                self.db.execute("INSERT INTO attachments VALUES (?, ?, ?, ?)", (attachment, device, size, self.clock()))
                if username:
                    self.db.execute("INSERT INTO befristet VALUES (?, ?)", (attachment, self.clock() + STATUS_S))
        return attachment

    def keep_once(self, attachment, people):
        with self.lock:
            self.db.execute("INSERT INTO once (id, people) VALUES (?, ?)", (attachment, people))

    def once_seen_by(self, attachment, username):
        row = self.db.execute("SELECT seen FROM once WHERE id = ?", (attachment,)).fetchone()
        return bool(row) and username in row[0].split(",")

    def seen_once(self, attachment, username):
        """[username] opened the one-time picture: when every other person has, it is deleted. False: not a one-time one."""
        with self.lock:
            row = self.db.execute("SELECT people, seen FROM once WHERE id = ?", (attachment,)).fetchone()
            if row is None:
                return False
            seen = [n for n in row[1].split(",") if n]
            if username not in seen:
                seen.append(username)
            if len(seen) >= row[0]:
                self.db.execute("DELETE FROM attachments WHERE id = ?", (attachment,))
                gone = True
            else:
                self.db.execute("UPDATE once SET seen = ? WHERE id = ?", (",".join(seen), attachment))
                gone = False
        if gone:
            self.attachment_path(attachment).unlink(missing_ok=True)
        return True

    def attachment(self, attachment):
        """(path, size) of a kept attachment, or None – also from the second on at which its time is over."""
        row = self.db.execute("SELECT a.size FROM attachments a LEFT JOIN befristet b ON b.id = a.id WHERE a.id = ? AND (b.bis IS NULL OR b.bis > ?)",
                              (attachment, self.clock())).fetchone()
        path = self.attachment_path(attachment)
        return (path, row[0]) if row and path.exists() else None

    def drop_attachment(self, username, attachment):
        """One this person has put here, from whichever device, also one only half up. Not said: whether there was one."""
        self.pieces.give_up(username, attachment)
        with self.lock:
            mine = self.db.execute("DELETE FROM attachments WHERE id = ? AND device IN (SELECT id FROM devices WHERE username = ?)", (attachment, username)).rowcount
        if mine:
            self.attachment_path(attachment).unlink(missing_ok=True)

    def forget_orphans(self):
        """Files whose device was signed out (rows gone by cascade) – removed from the disk too."""
        folder = self.dir / "anhaenge"
        if not folder.exists():
            return
        with self.lock:
            known = {row[0] for row in self.db.execute("SELECT id FROM attachments UNION ALL SELECT id || '.teil' FROM teile UNION ALL SELECT id FROM teile")}
            for path in folder.iterdir():
                if path.name in known:
                    continue
                try:         # an upload under way stays; the file's time is the computer's, not self.clock
                    running = path.name.endswith(".teil") and path.stat().st_mtime > time.time() - 3600
                except FileNotFoundError:
                    continue
                if not running:
                    path.unlink(missing_ok=True)
