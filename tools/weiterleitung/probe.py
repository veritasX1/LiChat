"""Zwei Seiten sprechen nur über die Weiterleitung, alles auf 127.0.0.1 dieses Computers. python3 probe.py <turnserver> [Sekunden] [Gültigkeit]"""
import base64, hashlib, hmac, os, re, secrets, subprocess, sys, tempfile, threading, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "linux"))
import gi
gi.require_version("Gst", "1.0")
from gi.repository import GLib
from lichat import leitung
import sperren

GEHEIM = secrets.token_hex(32)
def access(valid):
    name = f"{int(time.time()) + valid}:{secrets.token_hex(4)}"
    return name, base64.b64encode(hmac.new(GEHEIM.encode(), name.encode(), hashlib.sha1).digest()).decode()

def main(program, last=6, valid=3600):
    sperren.free()          # two on one port share the packets, and calls fail at random
    threading.Thread(target=GLib.MainLoop().run, daemon=True).start()
    with tempfile.TemporaryDirectory() as folder:
        conf = Path(folder) / "turnserver.conf"
        conf.write_text((HERE.parent.parent / "deploy/weiterleitung/turnserver.conf").read_text().replace("EIGENE", "127.0.0.1").replace("GEHEIM", GEHEIM) + "allow-loopback-peers\n")
        conf.chmod(0o600)
        turn = subprocess.Popen([program, "-c", str(conf), "--pidfile", f"{folder}/pid", "--userdb", f"{folder}/db"])
        time.sleep(1)
        try:
            lines, stood, ways, began = [], [[], []], [[], []], time.monotonic()
            def side(me):
                line = leitung.Line(lambda *way: (ways[me].append(way[2]), lines[1 - me].add([list(way)]) if ready.is_set() else late.append((1 - me, list(way)))),
                                    lambda state: (stood[me].append(state), print(f"{time.monotonic() - began:6.2f} Seite {me}: {state}", flush=True)),
                                    relay=dict(zip(("server", "name", "wort"), ("127.0.0.1:3478", *access(valid)))), source=f"audiotestsrc is-live=true freq={440 * (me + 1)}", sink="level name=pegel interval=1000000000 ! fakesink sync=true")
                line.rtc.set_property("ice-transport-policy", 1)
                return line
            ready, late, done = threading.Event(), [], threading.Event()
            lines += [side(0), side(1)]
            def taken(good):
                ready.set()
                for to, way in late: lines[to].add([way])
                done.set()
            lines[0].offer(lambda sdp: lines[1].answer(sdp, lambda back: lines[0].take(back, taken)))
            done.wait(10)
            time.sleep(last)
            print("Wege:", sorted({re.sub(r"^candidate:\S+ \d+ ", "", w) for side_ in ways for w in side_}))
            for line in lines: line.close()
            time.sleep(1)
            return 0 if all(s == [leitung.CONNECTED] for s in stood) else 1
        finally:
            turn.terminate(); turn.wait(5)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1], *map(int, sys.argv[2:])))
