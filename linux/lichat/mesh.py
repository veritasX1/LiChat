"""LiChat over a Meshtastic radio (321eebee), without any network: the radio hangs on a USB port or is reached by its address in
the house. It gets LiChat's sealed packets (core/src/mesh.rs) and sends them by LoRa; other radios pass them on, reading them can
only the conversation. An attempt: tried with the simulated radio of meshtasticd only, not with a real one yet."""
import os
import secrets
import socket
import threading
import time
from pathlib import Path

from gi.repository import GLib

PORT = 4403
ALIVE_S = 240            # the radio drops who has been silent for a quarter of an hour
NO_REGION = "Im Funkgerät ist noch keine Region eingestellt, so darf es nicht senden."
NOT_HEARD, USED_UP = 5, 9


def why(failed):
    return "Die Sendezeit für diese Stunde ist aufgebraucht. So schreibt es das Gesetz vor." if failed == USED_UP \
        else "Kein anderes Funkgerät hat es gehört." if failed == NOT_HEARD else "Das Funkgerät konnte nicht senden."


def ports():
    """[(name, path)] of what hangs on USB and has a serial line. Nothing is opened: it may be something else entirely."""
    folder = Path("/dev/serial/by-id")
    return [(p.name.removeprefix("usb-").split("-if")[0].replace("_", " "), str(p)) for p in sorted(folder.iterdir())] if folder.is_dir() else []


class Line:
    """Bytes to and from the radio: [where] is a path below /dev/ or an address with or without a port. OSError: no way."""

    def __init__(self, where):
        self.socket, self.where = None, where
        if where.startswith("/dev/"):
            import termios
            self.fd = os.open(where, os.O_RDWR | os.O_NOCTTY | os.O_CLOEXEC)
            try:
                raw = termios.tcgetattr(self.fd)
                raw[0] = raw[1] = raw[3] = 0
                raw[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
                raw[4] = raw[5] = termios.B115200
                raw[6][termios.VMIN], raw[6][termios.VTIME] = 0, 10
                termios.tcsetattr(self.fd, termios.TCSANOW, raw)
            except termios.error as error:
                os.close(self.fd)
                raise OSError(str(error)) from error
        else:
            host, _, port = where.rpartition(":") if where.count(":") == 1 else (where, "", "")
            self.socket = socket.create_connection((host, int(port) if port.isdigit() else PORT), timeout=8)
            self.socket.settimeout(1)
            self.fd = self.socket.fileno()

    def read(self):
        """b"": nothing for a second. OSError: over."""
        if not self.socket:
            data = os.read(self.fd, 4096)
            if not data and not os.path.exists(self.where):
                raise OSError("abgezogen")
            return data
        try:
            data = self.socket.recv(4096)
        except TimeoutError:
            return b""
        if not data:
            raise OSError("beendet")
        return data

    def write(self, data):
        while data:
            data = data[self.socket.send(data) if self.socket else os.write(self.fd, data):]

    def close(self):
        if self.socket:
            self.socket.close()
        else:
            os.close(self.fd)


class Mesh:
    """The carrier for funk.Talk. tell(text): what the radio says about a packet of mine."""
    way, tries, finds = "mesh", 3, False
    searching, ready = "Verbindet mit dem Funkgerät …", "Bereit. Auf der anderen Seite braucht es auch ein Meshtastic-Gerät."
    rest = "Zehn Minuten Ruhe – das Funkgerät ist wieder frei."

    def __init__(self, where, tell, line=Line):
        self.where, self.tell, self.make = where, tell, line
        self.turn, self.line, self.radio, self.lock = 0, None, None, threading.Lock()

    def patience(self, packets):
        """A packet takes one to two seconds on the air, and up to three radios pass it on, each after a pause."""
        return 20000 + 8000 * len(packets)

    def start(self, core, linked, got, over):
        self.stop()
        epoch = core.epoche()
        if epoch is None:
            GLib.idle_add(lambda: over("Für dieses Gespräch fehlt noch der Schlüssel") and False)
            return

        def seen(event):
            kind, value = event
            if kind == "bereit":
                if value:
                    linked(epoch)
                else:
                    self.stop()
                    over(NO_REGION)
            elif kind == "paket":
                got(bytes(value))
            elif kind == "fehler":
                self.tell(why(value))
        self._run(seen, over)

    def _run(self, seen, over):
        """The line on a thread of its own, seen(event) and over(reason) in the main loop."""
        from . import lichat_core
        turn = self.turn
        radio = self.radio = lichat_core.Funkgeraet(secrets.randbits(31) | 1)

        def here(what, *args):
            def run():
                if turn == self.turn:
                    what(*args)
                return False
            GLib.idle_add(run)

        def ended(reason):
            self.stop()
            over(reason)

        def run():
            line = None
            try:
                line = self.make(self.where)
                with self.lock:
                    if turn != self.turn:
                        return
                    self.line = line
                line.write(b"\xc3" * 32 + radio.hallo())          # the first bytes wake a sleeping one
                alive = time.monotonic()
                while turn == self.turn:
                    for event in radio.gelesen(line.read()):
                        here(seen, event)
                    if time.monotonic() - alive > ALIVE_S:
                        alive = time.monotonic()
                        line.write(radio.lebt())
            except PermissionError:
                here(ended, "Dieses Konto darf den USB-Anschluss nicht benutzen (Gruppe „dialout“)")
            except (OSError, ValueError):
                here(ended, "Das Funkgerät ist nicht erreichbar" if self.line is not line or line is None else "Die Verbindung zum Funkgerät ist weg")
            finally:
                if line:
                    try:
                        line.write(radio.ende())
                    except OSError:
                        pass
                    with self.lock:
                        if self.line is line:
                            self.line = None
                    line.close()
        threading.Thread(target=run, daemon=True).start()

    def send(self, packet):
        with self.lock:
            line, message = self.line, self.radio.senden(bytes(packet), secrets.randbits(31) | 1)
        if line and message:
            try:
                line.write(message)
            except OSError:
                pass                 # the reading thread notices it too

    def again(self):
        """Nothing to look for: whoever is in reach hears it."""

    def stop(self):
        with self.lock:
            self.turn += 1
            self.line = None
