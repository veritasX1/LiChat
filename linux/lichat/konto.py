"""The own account for good (0dfe02d9), the twin of android/…/core/Konto.kt. First the server is asked whether it can do that, then the goodbye in
every conversation, so nobody writes to somebody who is gone and no group is left without an administrator; then the server forgets the
account; last goes what this computer keeps (wipe). Fails before anything has happened, or with the account still there."""

import contextlib
import shutil
from pathlib import Path

from .account import ASIDE, LiChatError
from .fedi import is_fedi_id
from .sicherung import ENDING

WAY = "/v1/konto/loeschen"
BEGUN = "konto.geloescht"         # empty; here until everything else is gone
TOO_OLD = "Dein Server kann das noch nicht. Bitte den Betreiber um das neueste Update."
STILL_THERE = "Keine Verbindung zum Server. Dein Account besteht noch. Versuch es später noch einmal."
PARTLY = "Keine Verbindung zum Server. Dein Account besteht noch, aber Gespräche hat LiChat schon verlassen. Versuch es später noch einmal."
UNCLEAR = "Die Verbindung ist abgebrochen. Deine Gespräche hat LiChat schon verlassen, und dein Account ist vielleicht schon gelöscht. Versuch es noch einmal."
# What LiChat writes into the account's folder. Where the folder is one somebody named (LICHAT_ORDNER), nothing else in it is touched.
OWN_FILES = {"account.json", ".sperre", "state.bin", "token.bin", "chats.bin", "profile.bin", "key", "stand.fertig", "einstellungen.json", "wartender-link.txt",
             "anhaenge", "ausgang", "entwuerfe", "sticker", "status", "mastodon"}


def _asks(account):
    """Without the name the server deletes nothing: 400 is a yes. → is the account still there?"""
    try:
        account.server.call("POST", WAY, {})
    except LiChatError as error:
        if error.status == 404:
            raise LiChatError(TOO_OLD, status=404) from None
        if error.status == 401 and account.profiles.get("konto_loeschen"):
            return False                 # it went the last time, only the answer never came
        if error.status != 400:
            raise
    return True


def delete_for_good(account):
    """On the server and in every conversation. This computer: wipe()."""
    def left():
        with account.lock:
            return sum(chat.get("removed") == account.username for chat in account.chats.values())
    before = left()
    try:
        _goodbye(account)
    except LiChatError as error:
        if error.status:
            raise
        unclear = account.profiles.get("konto_loeschen") and str(error) != STILL_THERE          # nothing is tried again by itself here, unlike elsewhere
        raise LiChatError(UNCLEAR if unclear else PARTLY if left() > before else STILL_THERE, status=0) from None


def _goodbye(account):
    if not _asks(account):
        return
    with account.lock:
        mine = [cid for cid, chat in account.chats.items() if not is_fedi_id(cid) and not chat.get("removed") and not chat.get("intern")
                and any(name != account.username for name in account.members(cid))]
    for cid in mine:
        try:
            account.leave(cid)
        except LiChatError as error:
            if error.status == 429:
                raise                    # too much at once: the next time goes on where this one stopped
            if error.status == 0:
                _asks(account)           # no way to the server: ends here, with the account still there
        except Exception:                # one that is damaged keeps nobody here
            pass
    _marked(account, True)
    try:
        account.server.call("POST", WAY, {"name": account.username})
    except LiChatError as error:
        if error.status:
            _marked(account, False)
            raise
        if _asks(account):               # was it only the answer that got lost?
            raise LiChatError(STILL_THERE, status=0) from None


def _marked(account, on):
    with account.lock:
        if on:
            account.profiles["konto_loeschen"] = True
        else:
            account.profiles.pop("konto_loeschen", None)
        account.save()


def wipe(folder, key_store=None, whole=False, also=()):
    """Everything of LiChat on this computer. [whole]: the folder is LiChat's alone; [also]: more files and folders of it. account.json goes first:
    ended on the way, there is no account left that would not open. A backup never goes. → what could not be deleted"""
    folder, left = Path(folder), []
    with contextlib.suppress(OSError):
        if folder.is_dir():
            (folder / BEGUN).touch()

    def away(path):
        try:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)
        except OSError:
            left.append(str(path))
    away(folder / "account.json")
    if key_store:
        try:
            key_store.delete_all(folder)
        except Exception:                # the keyring is locked, or not there
            left.append("der Schlüssel im Schlüsselbund")
    try:
        there = sorted(folder.iterdir())
    except OSError:
        there = []
    for path in there:
        name = path.name.removesuffix(".tmp").removesuffix(".neu")
        if name != BEGUN and (whole or name in OWN_FILES or name.startswith(ASIDE)) and not _backup_in(path):
            away(path)
    for path in also:
        away(Path(path))
    with contextlib.suppress(OSError):
        if not left:
            (folder / BEGUN).unlink(missing_ok=True)
        folder.rmdir()                   # only when nothing is left in it
    return left


def finish(folder, key_store=None, whole=False, also=()):
    """At the start: switched off in the middle of wipe(), or something would not go then. Once – and never where there is an account again."""
    folder = Path(folder)
    if (folder / BEGUN).exists():
        if not (folder / "account.json").exists():
            wipe(folder, key_store, whole, also)
        with contextlib.suppress(OSError):
            (folder / BEGUN).unlink(missing_ok=True)


def _backup_in(path):
    return path.name.endswith(ENDING) or path.is_dir() and not path.is_symlink() and next(path.rglob("*" + ENDING), None) is not None
