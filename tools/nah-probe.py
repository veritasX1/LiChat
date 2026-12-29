#!/usr/bin/env python3
"""Kann dieser Rechner einer Direktverbindung beitreten, die ein Handy geöffnet hat (911f48aa)? Gegenstück zu NahProbe in der Testfassung.

    python3 tools/nah-probe.py <Name> <Kennwort> [Ausgabedatei]

Der Rechner verlässt dafür sein WLAN und kommt am Ende immer dorthin zurück, spätestens nach zwei Minuten. Das Ergebnis steht in der Ausgabedatei.
Es geht nichts außer Zufallsdaten hinaus, und zwar nur an das Handy. Die Verbindung wird danach wieder gelöscht."""
import os
import signal
import socket
import subprocess
import sys
import threading
import time

PROFILE = "lichat-nah-probe"
PORT = 47800


def nm(*args, wait=60):
    made = subprocess.run(["nmcli", "-w", str(wait), *args], capture_output=True, text=True, timeout=wait + 10)
    return made.returncode, (made.stdout + made.stderr).strip()


def read(sock, count):
    out = bytearray()
    while len(out) < count:
        part = sock.recv(min(65536, count - len(out)))
        if not part:
            raise OSError("Verbindung vorzeitig zu Ende")
        out += part
    return bytes(out)


def main(name, word, target="-"):
    out = sys.stdout if target == "-" else open(target, "w", encoding="utf-8")

    def say(text):
        print(time.strftime("%H:%M:%S"), text, file=out, flush=True)

    def too_long(*_):
        raise TimeoutError("Zwei Minuten sind um")
    signal.signal(signal.SIGALRM, too_long)
    for kind in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(kind, too_long)
    before = [line.split(":")[0] for line in nm("-t", "-f", "UUID,TYPE", "connection", "show", "--active")[1].splitlines() if line.endswith("wireless")]
    say(f"Bisheriges WLAN gemerkt: {len(before)}")
    try:
        signal.alarm(120)
        for _ in range(6):                      # until the phone's network is seen
            nm("device", "wifi", "rescan")
            time.sleep(3)
            seen = [line for line in nm("-t", "-f", "SSID,FREQ,SIGNAL,SECURITY", "device", "wifi", "list")[1].splitlines() if line.startswith(name + ":")]
            if seen:
                break
        say(f"Gesehen: {seen or 'nein'}")
        nm("connection", "delete", PROFILE)
        # never a way into the internet, and gone by itself with the next start of the computer
        code, text = nm("connection", "add", "save", "no", "type", "wifi", "con-name", PROFILE, "ssid", name, "autoconnect", "no", "wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", word,
                        "ipv4.never-default", "yes", "ipv6.method", "link-local")
        say("Profil angelegt" if code == 0 else f"Profil: {text}")
        start = time.time()
        code, text = nm("connection", "up", PROFILE, wait=45)
        say(f"Beitritt {'gelungen' if code == 0 else 'gescheitert'} nach {time.time() - start:.1f} s" + ("" if code == 0 else f": {text}"))
        if code:
            return 1
        say("Adresse: " + nm("-g", "IP4.ADDRESS,IP4.GATEWAY,IP4.DNS", "connection", "show", PROFILE)[1].replace("\n", " "))
        try:
            socket.create_connection(("1.1.1.1", 443), 4).close()
            say("ACHTUNG: Das Internet ist trotzdem erreichbar")
        except OSError:
            say("Kein Internet, wie gewollt")
        with socket.create_connection(("192.0.2.1", PORT), 10) as s:
            s.settimeout(30)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            times = []
            for _ in range(50):
                t = time.perf_counter()
                s.sendall(b"x")
                read(s, 1)
                times.append((time.perf_counter() - t) * 1000)
            times.sort()
            say(f"Laufzeit: Mitte {times[25]:.1f} ms, höchstens {times[-1]:.1f} ms")
            data = os.urandom(10 * 1024 * 1024)
            t = time.perf_counter()
            threading.Thread(target=s.sendall, args=(data,), daemon=True).start()
            back = read(s, len(data))
            say(f"10 MB hin und zurück in {time.perf_counter() - t:.1f} s, {'alles richtig' if back == data else 'FEHLER in den Daten'}")
        return 0
    except Exception as error:
        say(f"Abgebrochen: {type(error).__name__} {error}")
        return 1
    finally:
        signal.alarm(0)
        for kind in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(kind, signal.SIG_IGN)
        nm("connection", "delete", PROFILE)
        for one in before:
            for _ in range(3):
                code, text = nm("connection", "up", one, wait=45)
                if code == 0:
                    break
                time.sleep(3)
            say("Zurück im bisherigen WLAN" if code == 0 else f"Nicht zurück: {text}")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(2)
    sys.exit(main(*sys.argv[1:]))
