"""Unencrypted copies that a program beside LiChat needs for a moment (ffmpeg, the recording, hearing it first, a player).

They lie in the session's own folder, XDG_RUNTIME_DIR/lichat: in memory, gone at logout. Without one, or without room in it (a
large video), they go to LiChat's own data folder. Every running LiChat has a folder of its own there and keeps it locked; the
lock ends with the process, however it ends – so [tidy] knows at the next start what was left behind.
"""

import fcntl
import os
import re
import shutil
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

ROOM = 64 * 1024 * 1024         # at least this much stays free
shown = {}                      # path → attachment id: copies another program was given, or a moving sticker plays from
_mine = {}                      # place -> (descriptor that holds the lock, folder)
_lock = threading.Lock()


class NoRoom(ValueError):         # the window shows its text (app.plainly)
    def __init__(self):
        super().__init__("Auf diesem Rechner ist dafür nicht genug Platz frei")


def _places():
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "lichat" / "klartext"
    return ([Path(runtime) / "lichat"] if runtime and os.path.isdir(runtime) else []) + [data]


def _guard(place):
    """One at a time in [place], over all processes: nobody tidies a folder that is just being made."""
    place.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(place, 0o700)
    held = os.open(place, os.O_RDONLY | os.O_DIRECTORY)
    fcntl.flock(held, fcntl.LOCK_EX)
    return held


def _own(place):
    with _lock:
        known = _mine.get(place)
        if known and known[1].is_dir():
            return known[1]
        guard = _guard(place)
        try:
            folder = Path(tempfile.mkdtemp(prefix="klar-", dir=place))
            held = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
            fcntl.flock(held, fcntl.LOCK_EX)
        finally:
            os.close(guard)
        if known:
            os.close(known[0])
        _mine[place] = held, folder
        return folder


def private(size=0):
    """This LiChat's folder (0700) with room for [size] bytes."""
    for place in _places():
        try:
            folder = _own(place)
            if shutil.disk_usage(folder).free >= size + ROOM:
                return folder
        except OSError:
            continue
    raise NoRoom


def name(said, key=""):
    """What an attachment is called in private(): the name came with the message, so only letters, digits and a few signs stay, never at the
    front a dot or a dash; not too long, and its ending stays – by it the other program is found."""
    def clean(text, more=""):
        return "".join(c if unicodedata.category(c)[0] in "LMN" or c in more else "_" for c in unicodedata.normalize("NFC", str(text or "")))
    said = clean(said, " ._-()+,").rstrip(" .")
    stem, _dot, ending = said.rpartition(".")
    if not stem or not ending.isalnum() or len(ending) > 10:
        stem, ending = said, ""
    stem = stem.strip(" ._-")
    for most in range(80, 0, -1):                            # a folder takes 255 bytes, a sign may have four of them
        if len(stem[:most].encode()) <= 160:
            break
    stem = stem[:most].rstrip(" ._-") or "anhang"
    return f"{clean(key)[:8] or 'datei'}-{stem}{'.' + ending if ending else ''}"


def folder(size=0):
    """A folder of its own for a „with“, gone afterwards. [size]: how many bytes will lie in it, about."""
    return tempfile.TemporaryDirectory(dir=private(size))


def only(alive):
    """6216a320: copies of attachments that are not among [alive] any more go now, not at logout. A program that still has one open keeps what it reads.
    → their ids"""
    gone = {key for key in shown.values() if key not in alive}
    for path in [path for path, key in shown.items() if key in gone]:
        Path(path).unlink(missing_ok=True)
        del shown[path]
    return gone


def file(suffix, size=0):
    """(descriptor, name) of an empty file (0600); whoever asked deletes it."""
    return tempfile.mkstemp(suffix=suffix, dir=private(size))


def _abandoned(folder):
    held = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(held)


def _from_before(entry):
    """In the folder for temporary files, as versions up to 1.0.56 named them."""
    if re.fullmatch(r"lichat-(vorhoeren|aufnahme)-\w+\.m4a", entry.name):
        return True
    if re.fullmatch(r"lichat-\w{8}", entry.name) and entry.is_dir(follow_symlinks=False):
        inside = os.listdir(entry.path)
        return bool(inside) and all(re.fullmatch(r"(ein|aus)\.\w+|clip\.mp4", name) for name in inside)
    return False


def _sweep(place, left_over):
    for entry in list(os.scandir(place)):
        try:
            if entry.is_symlink() or entry.stat(follow_symlinks=False).st_uid != os.getuid() or not left_over(entry):
                continue
            if entry.is_dir(follow_symlinks=False):
                shutil.rmtree(entry.path)
            else:
                os.unlink(entry.path)
        except OSError:
            continue


def forget():
    """This LiChat's copies, now: the account is gone (konto.py)."""
    with _lock:
        for held, folder in _mine.values():
            shutil.rmtree(folder, ignore_errors=True)
            os.close(held)
        _mine.clear()


def tidy():
    """At the start: what an ended LiChat left behind. A second one that is running keeps its copies."""
    def old(entry):             # versions up to 1.0.56 hold no lock: one may still be running and using it
        return time.time() - entry.stat(follow_symlinks=False).st_mtime > 3600
    for place in _places():
        if not place.is_dir():
            continue
        try:
            guard = _guard(place)
        except OSError:
            continue
        try:
            _sweep(place, lambda entry: _abandoned(entry.path) if entry.name.startswith("klar-") else old(entry))
        finally:
            os.close(guard)
    _sweep(tempfile.gettempdir(), lambda entry: entry.name.startswith("lichat-") and old(entry) and _from_before(entry))
