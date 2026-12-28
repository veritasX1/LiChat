"""Large attachments in pieces (a7f06566): up to 2 GB, with a break in the middle it goes on where it stopped – also after the next start.

Up: the server says what it takes (GET /v1/server, „anhang“); what is larger than one piece goes to /v1/anhaenge/<id>/teil. The id stands in the
message as „hoch“ until all of it is there. An older server gets it in one go, up to 100 MB. Down: into „<id>.teil“, and the rest with Range."""

import json
import os
import threading
import time

from . import datei
from .account import ALTERED, LiChatError, Part, UploadCancelled, announced      # account.py has them ready when it imports this

ONE_GO = 100 * 1024 * 1024 - 64          # plain bytes an older server takes
AGAIN_S = (1, 2, 4, 8, 15, 30)           # the connection is gone: so long until the next try; then „Nicht gesendet“
KEEP_PART_S = 7 * 86400                  # half a download nobody asked for again


def size_text(size):
    for unit in ("Byte", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "Byte" else f"{size:.1f} {unit}".replace(".", ",")
        size /= 1024


def tidy(folder):
    """At the start: what a LiChat that was cut off left half written."""
    try:
        for path in list(folder.iterdir()):
            old = {".tmp": 3600, ".teil": KEEP_PART_S}.get(path.suffix)
            if old and path.stat().st_mtime < time.time() - old:
                path.unlink(missing_ok=True)
    except OSError:
        pass


class LargeMixin:
    """Part of Account."""

    def _large_setup(self):
        self.downloads = {}                # attachment id → share fetched (0…1), while the app shows it
        self._stopping, self._fetching, self._fetching_lock = set(), {}, threading.Lock()
        self.moved = None                  # the window: redraw, an attachment went on without a tap (resend_failed)
        tidy(self.folder / "anhaenge")

    # ------------------------------------------------------------------------------------------ up

    def attachment_limits(self):
        """(bytes one sealed attachment may have, bytes of a piece or None) as my server says – out of reach: as it said last."""
        try:
            said = self.server.call("GET", "/v1/server").get("anhang")
        except LiChatError as error:
            if error.status not in (401, 404):
                known = self.profiles.get("anhang_grenze")
                return tuple(known) if known else (ONE_GO + 28, None)
            said = None                    # a server without that answer
        found = (ONE_GO + 28, None)
        if isinstance(said, dict) and all(type(said.get(k)) is int and said[k] > 0 for k in ("groesse", "stueck")):
            found = (said["groesse"], min(said["stueck"], 8 << 20))
        with self.lock:
            if self.profiles.get("anhang_grenze") != list(found):
                self.profiles["anhang_grenze"] = list(found)
                self.save()
        return found

    def check_size(self, size):
        """Before anything is read, cleaned or sealed: my server takes it, and there is room for the sealed copy."""
        if size > (8 << 20) and size + 28 > (most := self.attachment_limits()[0]):
            raise LiChatError(f"Der Anhang ist zu groß. Dein Server nimmt höchstens {size_text(most).replace(',0 ', ' ')}.")

    def _wait_again(self, tries, stopped):
        end = time.monotonic() + AGAIN_S[tries]
        while time.monotonic() < end:
            if stopped():
                raise UploadCancelled()
            time.sleep(min(0.1, AGAIN_S[tries]))

    def _send_up(self, message, path, people, step, stopped):
        """The sealed file to my server → its id there."""
        size, once = path.stat().st_size, f"?einmal={people}" if people else ""
        limit, piece = self.attachment_limits() if size > (8 << 20) else (ONE_GO + 28, None)
        if size > limit:
            raise LiChatError(f"Der Anhang ist zu groß. Dein Server nimmt höchstens {size_text(limit).replace(',0 ', ' ')}.")
        if not piece or size <= piece:
            return json.loads(self.server.raw("PUT", "/v1/anhaenge" + once, path, progress=step, cancelled=stopped))["id"]
        there, tries, anew = None, 0, 0
        if stopped():
            raise UploadCancelled()
        while there != size:
            try:
                if not message.get("hoch"):
                    begun = self.server.call("POST", "/v1/anhaenge/teile", {"groesse": size, **({"einmal": people} if people else {})})
                    with self.lock:
                        message["hoch"] = str(begun["id"])
                        self.save()
                    there = 0
                at = f"/v1/anhaenge/{message['hoch']}/teil"
                if there is None:
                    there = json.loads(self.server.raw("GET", at))["da"]
                    step(there, size)
                    continue
                part = Part(path, there, min(piece, size - there))
                there = json.loads(self.server.raw("PUT", f"{at}?ab={there}", part, progress=lambda sent, _all: step(part.start + sent, size), cancelled=stopped))["da"]
                tries = 0
            except LiChatError as error:
                if error.status == 404 and message.get("hoch") and anew < 2:           # lay there too long, or the server lost it
                    message.pop("hoch", None)
                    there, anew = None, anew + 1
                    continue
                if error.status not in (0, 400, 409, 500, 502, 503, 504) or tries >= len(AGAIN_S):
                    raise
                self._wait_again(tries, stopped)
                there, tries = None, tries + 1
        return message["hoch"]

    def _drop_begun(self, message):
        """„Abbrechen“: my server need not keep the place."""
        begun = message.pop("hoch", None)
        if begun:
            def tell():
                try:
                    self.server.call("DELETE", f"/v1/anhaenge/{begun}")
                except LiChatError:
                    pass                    # it goes there after two days
            threading.Thread(target=tell, daemon=True).start()

    # ------------------------------------------------------------------------------------------ down

    def cancel_download(self, attachment):
        if attachment in self.downloads:
            self._stopping.add(attachment)

    def fetch_shown(self, info, target, changed=None):
        """open_into with „how far“ for the window. Stopped: None – the next tap goes on from there."""
        key = info["id"]
        if (self.folder / "anhaenge" / key).exists():
            return self.open_into(info, target)
        if key in self.downloads:
            return None                      # on its way already
        self.downloads[key] = 0.0

        def step(got, total):
            share = got / total
            if share - self.downloads.get(key, 0) >= (0.01 if total > 50 << 20 else 0.04) or got == total:
                self.downloads[key] = share
                if changed:
                    changed()
        if changed:
            changed()
        try:
            return self.open_into(info, target, step, lambda: key in self._stopping)
        except UploadCancelled:
            return None
        finally:
            self.downloads.pop(key, None)
            self._stopping.discard(key)
            if changed:
                changed()

    def _fetch_sealed(self, info, path, progress, stopped):
        """Into [path]; what came before a break stays in „.teil“ and is not fetched again."""
        with self._fetching_lock:
            turn = self._fetching.setdefault(info["id"], threading.Lock())
        with turn:                            # the bubble and the media window may both want it
            if path.exists():
                return
            part, tries = path.with_name(path.name + ".teil"), 0
            while True:
                before = part.stat().st_size if part.exists() else 0
                try:
                    self.server.fetch(self._kept_at(info), part, progress=progress, cancelled=stopped, most=announced(info) + 28)
                    break
                except LiChatError as error:
                    if error.status in (404, 410):
                        part.unlink(missing_ok=True)
                    now = part.stat().st_size if part.exists() else 0
                    if now > before:
                        tries = 0
                    # Nothing of it is here yet: said at once, as before. Else it is worth waiting for.
                    said_here = error.status == 0 and error.detail is None        # no room, more than announced: waiting changes nothing
                    if said_here or error.status not in (0, 502, 503, 504) or not now or tries >= len(AGAIN_S):
                        raise
                    self._wait_again(tries, stopped or (lambda: False))
                    tries += 1
            if datei.digest_of(part) != info["sha256"]:
                part.unlink(missing_ok=True)
                raise LiChatError(ALTERED)
            os.replace(part, path)
