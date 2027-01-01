"""Updates with one tap (04a000e4), the twin of LiUpdate.kt: the same states and words. No GTK here; update_view.py shows it.

On lisoftware.de: ubuntu.json {version, code, datei, groesse, sha256, neu: […], pakete: […]}, ubuntu.json.sig (64 bytes, Ed25519 over the raw bytes
of ubuntu.json) and the package. Previews (486923f5), only for who wants them: the same as ubuntu-vorschau.json with "reife": "vorschau", and the
package has „-vorschau“ in its name, which versions up to 1.0.75 do not take. Nothing else is fetched; no identifier, no device data goes out. The signature is checked before the JSON is
read, and the package against what stands in there – a changed server cannot slip in anything.

Fetched (on from where it broke) → size, SHA-256 → unpacked into a folder of its own → started on trial → it stands beside the others as
„fassungen/<code>“ and main.py takes it at the next start. Nothing that runs is overwritten, the conversations are not touched, and the version
before stays. LiChat from a Git folder has no paket.json: there is no update there."""

import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from pathlib import Path

SOURCE = "https://lisoftware.de/lichat/download/"
# Ed25519, 32 bytes each as hex: the main and the spare key. Empty: LiChat does not look for updates.
KEYS = ("fcaf11e05ae56d8421b635ad38ca92ab5a09cd963c17e4c7afbfb894e30d0f2f",
        "0e65849663d397685042ffa4b0887dff235fbca41df77c1ffd641bbdd089ee0b")

STABLE, PREVIEW = "stabil", "vorschau"          # „reife“, signed in the JSON and once more in paket.json; anything else is for nobody

APART_S = 6 * 3600                  # between two looks by itself
PAUSES = (1, 2, 4, 8, 15, 30, 30, 60, 60, 60, 120, 120)
UNPACKED_MAX = 500 * 1000 * 1000
SPARE = 50 * 1000 * 1000

REST, LOADING, NO_NETWORK, NO_SERVER, APP_BUSY, INSTALLING = "ruhe", "laedt", "kein_netz", "server_weg", "app_belegt", "installiert"

NOT_LOADED = "Das Update konnte nicht geladen werden. Bitte versuche es noch einmal."
NOT_INSTALLED = "Das Update konnte nicht installiert werden. Bitte versuche es noch einmal."
DAMAGED = "Das Update ist beschädigt angekommen. Es wurde nichts verändert."
NO_ROOM = "Für das Update ist nicht genug Speicher frei."
NOT_REACHED = "Der Server für Updates ist nicht erreichbar."


def running():
    """As in status.py, here without the rest of LiChat: time.monotonic() stands still while the computer sleeps (cc3665d2)."""
    return time.clock_gettime(getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC))


class UpdateError(Exception):
    """Why it did not work, in words for the person – never a path or a technical message. [command]: what they can do about it in the terminal."""
    command = None


class Lacks(UpdateError):
    """Ubuntu still needs something for it. LiChat itself never asks for the administrator's password."""

    def __init__(self, offer, names):
        super().__init__(f"LiChat {offer.version} braucht noch etwas von Ubuntu. Kopiere diesen Befehl, füge ihn im Programm „Terminal“ ein und drücke die Eingabetaste. "
                         "Tippe danach auf „Noch einmal“. Bis dahin läuft die bisherige Version weiter.")
        self.command = "sudo apt install " + " ".join(names)


class Answered(OSError):
    """The server is there and says no."""


class NotWanted(Exception):
    """A preview, and they were switched off meanwhile."""


class OnlyFree(OSError):
    """The network costs money now, and nobody tapped."""


@dataclass(frozen=True)
class Offer:
    version: str
    code: int
    file: str
    sha256: str
    size: int
    news: tuple = ()
    packages: tuple = ()
    grade: str = STABLE

    @property
    def name(self):
        return self.version + (" Vorschau" if self.grade == PREVIEW else "")


@dataclass(frozen=True)
class State:
    """What the screen shows. [offer]: the newer version, if one is known; [ready]: it is fetched already."""
    offer: Offer | None = None
    ready: bool = False
    phase: str = REST
    loaded: int = 0
    total: int = 0
    error: str | None = None
    command: str | None = None       # belongs to [error]


def mb(size):
    return f"{(size + 500_000) // 1_000_000} MB"


def words(state):
    """What is going on, the same words as on Android."""
    return {REST: "",
            LOADING: f"Update wird geladen, {state.loaded // 1_000_000} von {mb(state.total)}" if state.total and state.loaded else "Update wird geladen …",
            NO_NETWORK: "Wartet auf das Netz. Es geht von selbst weiter.",
            NO_SERVER: "Der Server ist gerade nicht erreichbar. Es geht von selbst weiter.",
            APP_BUSY: "Wird installiert, sobald du hier fertig bist.",
            INSTALLING: "Wird installiert …"}[state.phase]


# ---------------------------------------------------------------------------------------------- which version is which (486923f5, shared/updates)

def parts(version):
    """„1.0.75“ and „1.0.75-test“ → [1, 0, 75]; what is missing counts as 0, so 1.1 is 1.1.0."""
    found = [int(n) for n in re.match(r"[0-9]*(\.[0-9]+)*", version)[0].split(".") if n]
    return found + [0] * (4 - len(found))


def kind(old, new):
    """„gross“, „funktion“, „korrektur“, or „gleich“."""
    old, new = parts(old), parts(new)
    return "gross" if old[0] != new[0] else "funktion" if old[1] != new[1] else "korrektur" if old != new else "gleich"


def kind_words(old, offer):
    """The same for the person: „Funktionsupdate · Vorschau“, „Fertige Version“."""
    preview, what = offer.grade == PREVIEW, kind(old, offer.version)
    if what == "gleich":
        return "Neue Vorschau" if preview else "Fertige Version"
    return {"gross": "Großes Update", "funktion": "Funktionsupdate", "korrektur": "Korrekturupdate"}[what] + (" · Vorschau" if preview else "")


def choose(version, code, stable, preview):
    """Which of the two is for who has [version] with [code]. Never a lower version: a correction for everybody may be built after a preview of the
    next one. [preview] is only given when previews are wanted."""
    fits = [o for o, grade in ((stable, STABLE), (preview, PREVIEW)) if o and o.grade == grade and o.code > code and parts(o.version) >= parts(version)]
    return max(fits, key=lambda o: (parts(o.version), o.code), default=None)


# ---------------------------------------------------------------------------------------------- where LiChat stands

def own():
    return Path(__file__).resolve().parent.parent


def base(folder=None):
    """Where the package was unpacked: with main.py for the starter and the autostart entry, and „fassungen“."""
    folder = folder or own()
    return folder.parent.parent if folder.parent.name == "fassungen" else folder


def package(folder):
    """paket.json as {"version", "code"}, or None."""
    try:
        said = json.loads((folder / "paket.json").read_text())
        return said if type(said["code"]) is int and isinstance(said["version"], str) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def preview_runs(folder=None):
    return (package(folder or own()) or {}).get("reife") == PREVIEW


def can_update(folder=None):
    """Only the unpacked package of this very person, never a Git folder."""
    folder = folder or own()
    place = base(folder)
    return bool(package(folder)) and not (place / ".git").exists() and not (place.parent / ".git").exists() and os.access(place, os.W_OK)


def _put(target, data, mode):
    part = target.with_name(f".{target.name}.neu")
    part.write_bytes(data)
    part.chmod(mode)
    os.replace(part, target)


def no_way_back(folder=None):
    """Before an account is written in a way older versions cannot read: from here on main.py never goes back to one of them."""
    folder = folder or own()
    if base(folder) != folder:
        with open(folder / "bleibt", "ab") as mark:
            os.fsync(mark.fileno())


def well(folder=None):
    """The window stands: this version works. What is older than the one before it goes, and the starter files are the ones of this version."""
    folder = folder or own()
    place = base(folder)
    if place == folder:
        return
    try:
        no_way_back(folder)
        (folder / "startet").unlink(missing_ok=True)
        for name in ("main.py", "lichat-cli", "install.sh"):
            new = (folder / name).read_bytes()
            if not (place / name).exists() or (place / name).read_bytes() != new:
                _put(place / name, new, (folder / name).stat().st_mode & 0o777)
        older = sorted((int(f.name) for f in folder.parent.iterdir() if f.name.isdigit() and int(f.name) < int(folder.name)), reverse=True)
        works = [n for n in older if not (folder.parent / str(n) / "kaputt").exists()]
        for n in older:
            if n not in works[:1]:
                shutil.rmtree(folder.parent / str(n), ignore_errors=True)
    except OSError:
        pass


def failed_start(folder=None):
    """Said once: the version that was put in did not start, and this one runs on. → its version, or None"""
    folder = folder or own()
    try:
        for other in (base(folder) / "fassungen").iterdir():
            mark = other / "kaputt"
            if not (other / "bleibt").exists() and other.name.isdigit() and int(other.name) > ((package(folder) or {}).get("code") or 0) and mark.exists() and mark.read_text() == "neu":
                mark.write_text("gesagt")
                return (package(other) or {}).get("version") or ""
    except OSError:
        pass
    return None


def probe():
    """main.py --probe, in an empty folder, without network and window: does everything load on this computer?"""
    import importlib
    import pkgutil
    import socket

    def no(*_):
        raise OSError("kein Netz beim Probestart")
    socket.socket.connect = socket.socket.connect_ex = no
    import lichat
    from .account import lichat_core
    for module in pkgutil.iter_modules(lichat.__path__):
        if module.name != "lichat_core":
            importlib.import_module(f"lichat.{module.name}")
    if not lichat_core.Device:
        return 1
    print(f"LiChat {(package(own()) or {}).get('code')} läuft")
    return 0


# ---------------------------------------------------------------------------------------------- what there is

def signed(raw, signature, keys=None):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    for key in keys or KEYS:
        if key and len(signature) == 64:
            try:
                Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(signature, raw)
                return True
            except InvalidSignature:
                pass
    return False


def read_offer(raw, grade=STABLE):
    """ubuntu.json, or for [grade] PREVIEW ubuntu-vorschau.json – only after [signed]. One in the place of the other is refused."""
    said = json.loads(raw)
    if (said["reife"] if "reife" in said or grade != STABLE else STABLE) != grade:
        raise ValueError("falscher Reifegrad")
    offer = Offer(said["version"], said["code"], said["datei"], said["sha256"].lower(), said["groesse"], tuple(said.get("neu") or ()), tuple(said.get("pakete") or ()), grade)
    if not (re.fullmatch(r"[0-9]+(\.[0-9]+){1,3}", offer.version) and type(offer.code) is int and type(offer.size) is int and offer.size > 0
            and offer.file == f"lichat-ubuntu-{offer.version}{'-vorschau' if grade == PREVIEW else ''}.tar.gz" and re.fullmatch(r"[0-9a-f]{64}", offer.sha256)
            and all(isinstance(n, str) for n in offer.news) and all(re.fullmatch(r"[a-z0-9][a-z0-9.+-]+", p) for p in offer.packages)):
        raise ValueError("ubuntu.json passt nicht")
    return offer


def missing_packages(names):
    """What Ubuntu still needs for it. Without dpkg nobody can tell: nothing."""
    try:
        said = subprocess.run(["dpkg-query", "-W", "-f=${Package} ${db:Status-Status}\n", *names], capture_output=True, text=True, timeout=20).stdout if names else ""
    except (OSError, subprocess.SubprocessError):
        return []
    there = {line.split()[0] for line in said.splitlines() if line.endswith(" installed")}
    return [n for n in names if n not in there]


# ---------------------------------------------------------------------------------------------- the update

class Update:
    """[watch](state) is told on any thread. [online], [free]: is there a network, and one that costs nothing. [busy]: a recording, something being
    sent – then nothing is swapped. [restart](offer): everything is in place. [previews]: they are wanted."""

    def __init__(self, folder=None, source=SOURCE, keys=None, cache=None, watch=None, online=lambda: True, free=lambda: True, busy=lambda: False, restart=lambda offer: None, previews=lambda: False):
        self.folder = folder or own()
        self.place = base(self.folder)
        self.source, self.keys = source, keys or KEYS
        self.cache = cache or Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "lichat" / "update"
        self.watch, self.online, self.free, self.busy, self.restart = watch or (lambda state: None), online, free, busy, restart
        self.previews = previews
        self.state, self.lock = State(), threading.Lock()
        self.net = threading.Event()             # the network came back, or another one
        self.ended = False
        self._fetching = threading.Lock()
        self._tapped = False
        self.looked = None                       # running() of the last look

    @property
    def possible(self):
        return any(self.keys) and can_update(self.folder)

    @property
    def version(self):
        return (package(self.folder) or {}).get("version") or ""

    @property
    def code(self):
        return (package(self.folder) or {}).get("code") or 0

    def set(self, **what):
        if "error" in what:
            what.setdefault("command", None)
        with self.lock:
            self.state = replace(self.state, **what)
        self.watch(self.state)

    # ---- asking

    def _get(self, name, most):
        request = urllib.request.Request(self.source + name, headers={"User-Agent": "LiUpdate", "Accept-Encoding": "identity", "Cache-Control": "no-cache"})
        try:
            with urllib.request.urlopen(request, timeout=15) as answer:
                data = answer.read(most + 1)
        except urllib.error.HTTPError as error:
            raise Answered(error.code) from None
        except http.client.HTTPException as error:
            raise OSError(str(error)) from None
        if len(data) > most:
            raise ValueError("Antwort zu groß")
        return data

    def ask(self):
        """The newest version there, None when it is not newer than this one. OSError: no way there; ValueError: not signed by us, or nonsense."""
        stable, preview = self._read("ubuntu.json", STABLE), None
        if self.previews():
            try:
                preview = self._read("ubuntu-vorschau.json", PREVIEW)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass                             # there is none just now, and the stable one counts all the same
        return choose(self.version, self.code, stable, preview)

    def _read(self, name, grade):
        raw, signature = self._get(name, 64 * 1024), self._get(name + ".sig", 64)
        if not signed(raw, signature, self.keys):
            raise ValueError("Signatur passt nicht")
        return read_offer(raw, grade)

    def wanted(self, offer):
        return offer.grade != PREVIEW or bool(self.previews())

    def switched(self):
        """The switch for previews was turned: [by_itself] looks again at once. Off: a preview that was found or fetched is gone right away; one that is
        being installed stops."""
        self.looked = None
        if not self.previews():
            self._forget_previews()
        self.net.set()

    def _forget_previews(self):
        with self.lock:
            offer = self.state.offer
            if self._tapped or offer is None or offer.grade != PREVIEW:
                offer = None
            else:
                self.state = State()
        if not self._tapped:
            for old in self.cache.glob("*-vorschau.tar.gz"):
                old.unlink(missing_ok=True)
        if offer is not None:
            (self.cache / f"{offer.sha256}.teil").unlink(missing_ok=True)
            self.watch(self.state)

    def search(self):
        """Says in [state] what there is. UpdateError: the server cannot be reached."""
        try:
            offer = self.ask()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise UpdateError(NOT_REACHED) from error
        if offer is not None and not self.wanted(offer):
            return None                              # switched off while it was asking
        with self.lock:
            if self.state.phase == REST:
                # [error] stays: the search at the start must not wipe away „ließ sich nicht starten“ before anybody read it
                self.state = State(offer, offer is not None and self.here(offer), error=self.state.error, command=self.state.command)
        self.watch(self.state)
        return offer

    # ---- fetching

    def _file(self, offer):
        return self.cache / offer.file

    def fits(self, path, offer):
        if path.stat().st_size != offer.size:
            return False
        with open(path, "rb") as given:
            return hashlib.file_digest(given, "sha256").hexdigest() == offer.sha256

    def here(self, offer):
        try:
            return self.fits(self._file(offer), offer)
        except OSError:
            return False

    def _wait(self, seconds):
        """→ the network came back meanwhile"""
        back = self.net.wait(seconds)
        self.net.clear()
        return back

    def fetch(self, offer, patience=None, only_free=False, said=lambda loaded, waits, server: None):
        """The package, whole and checked. One at a time: whoever comes second finds it there. [patience]: so many tries without a tap."""
        with self._fetching:
            if self.here(offer):
                return self._file(offer)
            self.cache.mkdir(parents=True, exist_ok=True, mode=0o700)
            part = self.cache / f"{offer.sha256}.teil"
            for old in self.cache.iterdir():
                if old != part and old.is_file():
                    old.unlink(missing_ok=True)
            in_one = not part.exists()
            while True:
                self._fetch_all(offer, part, patience, only_free, said)
                if self.fits(part, offer):
                    os.replace(part, self._file(offer))
                    return self._file(offer)
                part.unlink(missing_ok=True)
                if in_one:                      # else it was put together out of two pieces: once more in one
                    raise UpdateError(DAMAGED)
                in_one = True

    def _fetch_all(self, offer, part, patience, only_free, said):
        tries = with_net = 0
        while True:
            before = part.stat().st_size if part.exists() else 0
            try:
                if only_free and not (self.free() and self.wanted(offer)):
                    raise OnlyFree
                return self._fetch_on(offer, part, only_free, lambda loaded: said(loaded, False, False))
            except (OSError, http.client.HTTPException) as error:
                there = part.stat().st_size if part.exists() else 0
                if shutil.disk_usage(self.cache).free < offer.size - there + SPARE:
                    raise UpdateError(NO_ROOM) from error
                if there > before:
                    tries = with_net = 0
                online = self.online()
                if online or patience is not None:
                    if with_net >= (len(PAUSES) if patience is None else patience) or isinstance(error, OnlyFree):
                        raise UpdateError(NOT_LOADED) from error
                    with_net += 1
                said(there, True, isinstance(error, Answered) or online and isinstance(getattr(error, "reason", error), ConnectionRefusedError))
                if self._wait(PAUSES[min(tries, len(PAUSES) - 1)]):
                    tries = with_net = 0
                else:
                    tries += 1

    def _fetch_on(self, offer, part, only_free, said):
        there = part.stat().st_size if part.exists() else 0
        if there > offer.size:
            part.unlink()
            there = 0
        if there == offer.size:
            return
        request = urllib.request.Request(self.source + offer.file, headers={"User-Agent": "LiUpdate", "Accept-Encoding": "identity"})
        if there:
            request.add_header("Range", f"bytes={there}-")
        try:
            answer = urllib.request.urlopen(request, timeout=20)
        except urllib.error.HTTPError as error:
            if error.code == 416:
                part.unlink(missing_ok=True)      # what is there does not fit; a 503 says nothing about it
            raise Answered(error.code) from None
        with answer:
            on = answer.status == 206 and (answer.headers.get("Content-Range") or "").startswith(f"bytes {there}-")
            if answer.status == 206 and not on:
                part.unlink(missing_ok=True)
                raise Answered(206)
            there = there if on else 0
            with open(part, "ab" if on else "wb") as out:
                while chunk := answer.read(64 * 1024):
                    out.write(chunk)
                    there += len(chunk)
                    if there > offer.size:
                        break
                    if only_free and not (self.free() and self.wanted(offer)):
                        raise OnlyFree
                    said(there)
            if there > offer.size:
                part.unlink(missing_ok=True)
                raise OSError("mehr als angekündigt")
            if there < offer.size:
                raise OSError("abgebrochen")

    # ---- putting it in

    def unpack(self, path, offer):
        """→ the folder of its own, tried out; not yet the one main.py takes."""
        versions = self.place / "fassungen"
        versions.mkdir(exist_ok=True, mode=0o700)
        for old in versions.glob(".neu-*"):
            shutil.rmtree(old, ignore_errors=True)
        room = Path(tempfile.mkdtemp(prefix=".neu-", dir=versions))
        try:
            with tarfile.open(path, "r:gz") as tar:
                members, size = [], 0
                for member in tar:
                    size += member.size
                    if not (member.isfile() or member.isdir()) or member.name.split("/")[0] != "lichat" or size > UNPACKED_MAX:
                        raise tarfile.TarError(member.name)
                    members.append(member)
                if shutil.disk_usage(versions).free < size + SPARE:
                    raise UpdateError(NO_ROOM)
                tar.extractall(room, members, filter="data")
            new = room / "lichat"
            said = package(new)
            if not said or (said["code"], said["version"], said.get("reife", STABLE)) != (offer.code, offer.version, offer.grade) or (new / "fassungen").exists():
                raise UpdateError(NOT_INSTALLED)
            self.try_out(new, room, offer)
            return new
        except BaseException:
            shutil.rmtree(room, ignore_errors=True)
            raise

    def try_out(self, new, room, offer):
        with tempfile.TemporaryDirectory(dir=room) as empty:
            env = {"HOME": empty, "PATH": "/usr/bin:/bin", "LANG": os.environ.get("LANG", "C.UTF-8"), "GSETTINGS_BACKEND": "memory", "PYTHONDONTWRITEBYTECODE": "1",
                   **{f"XDG_{name}_HOME": f"{empty}/{name.lower()}" for name in ("DATA", "CONFIG", "CACHE", "STATE")}, "XDG_RUNTIME_DIR": empty,
                   "LICHAT_ORDNER": f"{empty}/konto", "DBUS_SESSION_BUS_ADDRESS": f"unix:path={empty}/keiner"}
            try:
                done = subprocess.run([sys.executable, str(new / "main.py"), "--probe"], env=env, cwd=empty, capture_output=True, text=True, timeout=90)
            except (OSError, subprocess.SubprocessError) as error:
                raise UpdateError(NOT_INSTALLED) from error
        if done.returncode or f"LiChat {offer.code} läuft" not in done.stdout:
            raise UpdateError(NOT_INSTALLED) from RuntimeError(done.stderr[-2000:])

    def put_in(self, new, offer):
        """From the next start on this one."""
        target = self.place / "fassungen" / str(offer.code)
        room = new.parent
        if target.exists():                      # it was there and did not start; the person wants it once more
            shutil.rmtree(target)
        os.replace(new, target)
        shutil.rmtree(room, ignore_errors=True)
        self._file(offer).unlink(missing_ok=True)

    # ---- the one tap

    def go(self):
        """Fetched if need be, checked, installed – all by itself, seen in [state]. Another tap meanwhile does nothing."""
        with self.lock:
            if self._tapped or not self.possible:
                return
            self._tapped = True
        self.set(phase=LOADING, error=None, loaded=0, total=self.state.offer.size if self.state.offer else 0)
        threading.Thread(target=self._go, daemon=True).start()

    def _go(self):
        new = None
        try:
            offer = self._newest()
            if offer is None:
                self.set(offer=None, ready=False, phase=REST)
                return
            lacks = missing_packages(offer.packages)
            if lacks:
                raise Lacks(offer, lacks)
            self.set(offer=offer, phase=LOADING, total=offer.size)
            last = [None]

            def said(loaded, waits, server):
                if not self.wanted(offer):
                    raise NotWanted
                phase = LOADING if not waits else NO_SERVER if server else NO_NETWORK
                step = (phase, loaded * 200 // offer.size)
                if step != last[0]:
                    last[0] = step
                    self.set(phase=phase, loaded=loaded)
            path = self.fetch(offer, said=said)
            self.set(ready=True, phase=INSTALLING)
            new = self.unpack(path, offer)
            while self.busy():
                if self.state.phase != APP_BUSY:
                    self.set(phase=APP_BUSY)
                time.sleep(0.5)
            if not self.wanted(offer):
                raise NotWanted
            self.set(phase=INSTALLING)
            self.put_in(new, offer)
            self.restart(offer)
        except NotWanted:
            if new is not None:
                shutil.rmtree(new.parent, ignore_errors=True)
            for file in (self._file(offer), self.cache / f"{offer.sha256}.teil"):
                file.unlink(missing_ok=True)
            self.set(offer=None, ready=False, phase=REST)
        except Exception as error:
            print(f"Update: {error.__cause__ or error!r}", file=sys.stderr, flush=True)
            if new is not None:
                shutil.rmtree(new.parent, ignore_errors=True)
            self.set(phase=REST, error=str(error) if isinstance(error, UpdateError) else NOT_INSTALLED, command=getattr(error, "command", None))
        finally:
            self._tapped = False

    def _newest(self):
        tries = with_net = 0
        while True:
            try:
                return self.ask()
            except OSError as error:
                known = self.state.offer
                if known and self.wanted(known) and self.here(known):
                    return known                     # the version known from before will do
                online = self.online()
                if online:
                    if with_net >= len(PAUSES):
                        raise UpdateError(NOT_LOADED) from error
                    with_net += 1
                self.set(phase=NO_SERVER if online else NO_NETWORK)
                if self._wait(PAUSES[min(tries, len(PAUSES) - 1)]):
                    tries = with_net = 0
                else:
                    tries += 1
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                raise UpdateError(NOT_LOADED) from error

    # ---- by itself

    def look(self):
        """At the start and every 6 h, and fetched beforehand where the network costs nothing. → (offer, ready), None: nothing to say."""
        if self._tapped or not self.possible:
            return None
        if self.looked is None or running() - self.looked >= APART_S:
            self.looked = now = running()          # before: a switch turned while it asks sets it back, and that must stay
            try:
                self.search()
            except UpdateError:
                if self.looked == now:
                    self.looked = None
                return None
        offer = self.state.offer
        if offer is None or (self.place / "fassungen" / str(offer.code)).exists():
            return None
        if missing_packages(offer.packages):
            return offer, False               # said all the same, or one stays on the old version and never knows; the tap says what to do
        if not self.state.ready and self.free():
            try:
                self.fetch(offer, patience=2, only_free=True)
                if self.wanted(offer):
                    self.set(ready=True)
            except (UpdateError, OSError):
                pass
        if not self.wanted(offer):
            self._forget_previews()
            return None
        return None if self._tapped else (offer, self.state.ready)

    def by_itself(self, wanted, tell):
        """The thread: [wanted]() – the setting; [tell](offer, ready)."""
        while not self.ended:
            self.net.clear()
            if wanted():
                found = self.look()
                if found:
                    tell(*found)
            self._wait(3600)
            time.sleep(1)                     # a network that is just coming up

    def end(self):
        self.ended = True
        self.net.set()
