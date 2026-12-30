"""Card 04a000e4 on Ubuntu, the whole way with real packages: the version before runs from its unpacked package in a window of its own process, finds the
next one, one tap, it loads (the line breaks once), waits until nothing is going on, starts anew as the new version – same conversation, same text.
Then one that does not start: the old one runs on and says so. A server and a key made here, never a real screen. [--shots DIR]"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from lichat.account import Account
from lichat_server.app import create_app

ROOT = Path(__file__).resolve().parents[2]
SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
AT = Path(SCRATCH)
FILES, ASKED, STOP = {}, [], []

# Played inside the packaged app: what a person would do, and what is seen.
PLAY = '''
import json, os, sys, time, threading
from pathlib import Path
from gi.repository import GLib, Gtk
from lichat import VERSION, app as A, update
from lichat import update_view as V
NOTES = Path(os.environ.get("PLAY", "/dev/null"))      # the trial start gets nothing of this
def note(**what):
    with open(NOTES, "a") as out: out.write(json.dumps({"version": VERSION, **what}) + "\\n")
def shot(win, name):
    if not os.environ.get("SHOTS"): return
    from gi.repository import Graphene
    s = Gtk.Snapshot(); w, h = win.get_width(), win.get_height()
    Gtk.WidgetPaintable.new(win).snapshot(s, w, h)
    n = s.to_node()
    if n: win.get_native().get_renderer().render_texture(n, Graphene.Rect().init(0, 0, w, h)).save_to_png(os.environ["SHOTS"] + "/" + name)
sent = A.App.send_notification
def told(self, name, n):
    note(mitteilung=name)
A.App.send_notification = told
def inside(w):
    yield w
    c = w.get_first_child()
    while c: yield from inside(c); c = c.get_next_sibling()
def steps(win):
    cid = next(iter(win.account.chats), None)
    if os.environ["TEIL"] == "tipp" and VERSION == "1.0.66":
        win.open_chat(cid); yield 0.6; win.input.set_text("Noch nicht fertig ge"); yield 0.6
        while not win.updates.state.offer: yield 0.1
        win.activate_action("win.updates", None); yield 0.8
        shot(win, "update-1-einstellungen.png")
        labels = [b.get_label() for b in inside(win.update_box) if isinstance(b, Gtk.Button)]
        note(knopf=labels, sagt=[l.get_label() for l in inside(win.update_box) if isinstance(l, Gtk.Label)])
        hold = threading.Event(); win.worker.do(hold.wait)
        b = next(b for b in inside(win.update_box) if isinstance(b, Gtk.Button)); b.emit("clicked"); win.updates.go()
        seen = set(); shown = False
        while win.updates.state.phase != update.APP_BUSY:
            seen.add(update.words(win.updates.state))
            if win.updates.state.loaded and not shown:
                shown = True; shot(win, "update-2-laedt.png"); win.update_dialog.close(); yield 0.4
                shot(win, "update-3-karte.png"); note(karte=win.update_card.get_visible())
            if win.updates.state.error: note(fehler=win.updates.state.error); win.quit_all(); return
            yield 0.03
        note(gesehen=sorted(seen), belegt=update.words(win.updates.state)); yield 0.3
        shot(win, "update-4-wartet.png")
        hold.set()
    elif os.environ["TEIL"] == "fehlt":
        while not win.updates.state.offer: yield 0.1
        win.updates.go()
        while not win.updates.state.error: yield 0.1
        yield 0.5
        note(karte=win.update_card.get_visible(), befehl=win.update_command.says.get_label()); shot(win, "update-7-fehlt.png")
        win.update_command.button.emit("clicked"); note(knopf=win.update_command.button.get_label())
        win.activate_action("win.updates", None); yield 0.8
        shot(win, "update-8-fehlt.png"); note(ende=True); win.quit_all()
    elif os.environ["TEIL"] == "vorschau":
        from gi.repository import Adw
        words = lambda: [l.get_label() for l in inside(win.update_box) if isinstance(l, Gtk.Label)]
        yield 1.0
        win.activate_action("win.updates", None); yield 1.0
        early = next(r for r in inside(win.update_dialog) if isinstance(r, Adw.SwitchRow) and r.get_title() == "Vorschau-Versionen anbieten")
        note(an=early.get_active(), vorher=words(), erklaert=any(V.PREVIEWS in (l.get_label() or "") for l in inside(win.update_dialog) if isinstance(l, Gtk.Label)))
        shot(win, "update-9-ohne-vorschau.png")
        early.set_active(True)
        while not win.updates.state.offer: yield 0.1
        yield 0.8
        found, place = early.compute_bounds(win)
        note(schalter=found and place.get_y() + place.get_height() <= win.get_height() and (lambda up: up.get_upper() <= up.get_page_size())(next(w for w in inside(win.update_dialog) if isinstance(w, Gtk.ScrolledWindow)).get_vadjustment()))
        note(mit=words(), gemerkt=win.settings["updates_vorschau"]); shot(win, "update-10-vorschau.png")
        early.set_active(False)
        note(gleich=win.updates.state.offer is None, danach=words()); yield 1.2
        note(spaeter=words(), gesagt=win.settings.get("update_gesagt_vorschau")); shot(win, "update-11-aus.png")
        note(ende=True); win.quit_all()
    elif VERSION == "1.0.67" or os.environ["TEIL"] == "kaputt":
        yield 1.0
        note(offen=win.get_visible(), gespraech=win.current == cid, text=win.input.get_text(), karte=win.update_card.get_visible(), fehler=win.updates.state.error, knoepfe=win.update_buttons.get_visible())
        shot(win, "update-5-danach.png" if os.environ["TEIL"] == "tipp" else "update-6-kaputt.png")
        yield 3.0
        note(ende=True); win.quit_all()
real = A.Window.updates_setup
def setup(win):
    real(win)
    if win.updates and not getattr(win, "_played", False):
        win._played = True
        win._free = False                    # a line that costs: nothing is loaded before the tap
        threading.Thread(target=win.updates.look, daemon=True).start()
        play = steps(win)
        def on():
            try: GLib.timeout_add(int(next(play) * 1000), on)
            except StopIteration: pass
            except Exception:
                import traceback; note(absturz=traceback.format_exc()); os._exit(1)
            return False
        GLib.timeout_add(700, on)
A.Window.updates_setup = setup
'''


class Slow(BaseHTTPRequestHandler):
    def log_message(self, *_): pass

    def do_GET(self):
        name, data = self.path[1:], FILES.get(self.path[1:])
        start = int(self.headers["Range"][6:-1]) if self.headers.get("Range") else 0
        ASKED.append((name, start))
        if data is None:
            return self.send_error(404)
        self.send_response(206 if start else 200)
        if start:
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        end = STOP.pop() if STOP and name.endswith(".gz") else len(data)
        for at in range(start, end, 64 * 1024):
            self.wfile.write(data[at:min(at + 64 * 1024, end)])
            time.sleep(0.05 if name.endswith(".gz") else 0)
        self.close_connection = True


def package(version, code, port, key, breaks=False):
    """The real package of this source, with the test's key, source and player inside."""
    made = AT / f"paket-{version}"
    shutil.rmtree(made, ignore_errors=True)
    made.mkdir()
    subprocess.run([str(ROOT / "tools" / "paket-ubuntu.sh"), str(made)], check=True, capture_output=True, env={**os.environ, "LICHAT_CODE": str(code)})
    subprocess.run(["tar", "-C", str(made), "-xzf", str(next(made.glob("*.gz")))], check=True)
    next(made.glob("*.gz")).unlink()
    inside = made / "lichat"
    (inside / "paket.json").write_text(json.dumps({"version": version, "code": code}))
    (inside / "lichat" / "__init__.py").write_text(f'"""LiChat"""\n\nVERSION = "{version}"\n')
    text = (inside / "lichat" / "update.py").read_text()
    text = re.sub(r"^SOURCE = .*", f'SOURCE = "http://127.0.0.1:{port}/"', text, flags=re.M)
    text = re.sub(r"^KEYS = \([^)]*\)", f'KEYS = ("{key.public_key().public_bytes_raw().hex()}", "")', text, flags=re.M)
    (inside / "lichat" / "update.py").write_text(text)
    (inside / "lichat" / "spiel.py").write_text(PLAY if not breaks else "")
    app = (inside / "lichat" / "app.py").read_text()
    if breaks:                               # loads, but there is never a window
        app = app.replace("def main(argv=None):\n", 'def main(argv=None):\n    raise RuntimeError("kein Fenster")\n')
    else:
        app = app.replace("def main(argv=None):\n", "def main(argv=None):\n    from . import spiel  # noqa\n")
    (inside / "lichat" / "app.py").write_text(app)
    subprocess.run(["tar", "-C", str(made), "-czf", str(made / f"lichat-ubuntu-{version}.tar.gz"), "lichat"], check=True)
    return made / f"lichat-ubuntu-{version}.tar.gz"


def offer(made, secret, news):
    subprocess.run([sys.executable, str(ROOT / "tools" / "update-ubuntu.py"), "signieren", str(made), str(secret), *news], check=True, capture_output=True)
    FILES.clear()
    for path in (made, made.with_name("ubuntu.json"), made.with_name("ubuntu.json.sig")):
        FILES[path.name] = path.read_bytes()


def run(home, part, folder):
    notes = AT / f"{part}.txt"
    env = {**os.environ, "PLAY": str(notes), "TEIL": part, "LICHAT_ORDNER": str(folder), "XDG_CACHE_HOME": str(AT / "cache"), "SHOTS": str(SHOTS or "")}
    log = AT / f"{part}.log"
    with open(log, "w") as out:
        try:
            subprocess.run([sys.executable, str(home / "main.py")], env=env, stdout=out, stderr=out, timeout=60)
        except subprocess.TimeoutExpired:
            print("Zeit um", flush=True)
    said = [json.loads(line) for line in notes.read_text().splitlines()] if notes.exists() else []
    assert said and said[-1].get("ende"), (said, log.read_text()[-4000:], ASKED)
    return said


def main():
    headless_only()
    http = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    server = create_app(str(AT / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    home = AT / "lichat"
    erika, max_ = (Account.register(f, url, server.store.create_invite(), n) for n, f in (("erika", home / "konto"), ("max", AT / "max")))
    erika.set_name("Erika", "Mustermann"), max_.set_name("Max", "Mustermann")
    cid = max_.start(["erika"])
    for _ in range(3):
        erika.fetch(), max_.fetch()
    max_.send(cid, "Kommst du heute?")
    erika.fetch()
    (home / "konto" / "einstellungen.json").write_text(json.dumps({"erklaert": True, "updates": True}))
    secret = AT / "geheim"
    subprocess.run([sys.executable, str(ROOT / "tools" / "update-ubuntu.py"), "schluessel", str(secret)], check=True, capture_output=True)
    assert secret.stat().st_mode & 0o777 == 0o600
    key = Ed25519PrivateKey.from_private_bytes(secret.read_bytes())
    old = package("1.0.66", 68, http.server_port, key)
    subprocess.run(["tar", "-C", str(AT), "-xzf", str(old)], check=True)

    new = package("1.0.67", 69, http.server_port, key)
    offer(new, secret, ["Updates mit einem Tipp", "Große Dateien bis 2 GB"])
    STOP.append(new.stat().st_size // 2)
    del erika
    said = run(home, "tipp", home / "konto")
    for line in said:
        print(line, flush=True)
    get = lambda name, version=None: next(s[name] for s in said if name in s and (version is None or s["version"] == version))
    assert get("knopf")[0].startswith("Laden und installieren (") and "• Große Dateien bis 2 GB" in get("sagt") and "Korrekturupdate" in get("sagt")
    assert get("karte", "1.0.66") is True and get("belegt") == "Wird installiert, sobald du hier fertig bist."
    assert any(re.match(r"Update wird geladen, \d+ von \d+ MB", s) for s in get("gesehen"))
    assert [at for name, at in ASKED if name.endswith(".gz")] == [0, new.stat().st_size // 2]
    after = next(s for s in said if "offen" in s)
    assert after["version"] == "1.0.67" and after["offen"] and after["gespraech"] and after["text"] == "Noch nicht fertig ge" and not after["karte"], after
    assert {"version": "1.0.67", "mitteilung": "lichat-update"} in said, "„LiChat wurde aktualisiert“"
    assert (home / "fassungen" / "69" / "bleibt").exists() and not (home / "fassungen" / "69" / "startet").exists()
    assert [m["text"] for m in Account(home / "konto").chats[cid]["messages"] if m.get("text")][-1] == "Kommst du heute?"
    cli = subprocess.run([sys.executable, str(home / "lichat-cli"), "hilfe"], capture_output=True, text=True, timeout=30)
    assert "lichat-cli" in cli.stdout + cli.stderr and "Traceback" not in cli.stderr, cli.stderr

    # One that gets through the trial start and then has no window: back, and said once
    broken = package("1.0.68", 70, http.server_port, key, breaks=True)
    subprocess.run(["tar", "-C", str(home / "fassungen"), "-xzf", str(broken)], check=True)
    (home / "fassungen" / "lichat").rename(home / "fassungen" / "70")
    said = run(home, "kaputt", home / "konto")
    after = next(s for s in said if "offen" in s)
    print(after, flush=True)
    assert after["version"] == "1.0.67" and after["karte"] and after["knoepfe"]
    assert after["fehler"] == "LiChat 1.0.68 ließ sich auf diesem Rechner nicht starten. Die bisherige Version läuft weiter."

    # Ubuntu lacks something: what to do, ready to copy
    told = {**json.loads(FILES["ubuntu.json"]), "version": "1.0.69", "code": 71, "datei": "lichat-ubuntu-1.0.69.tar.gz", "pakete": ["dpkg", "lichat-gibt-es-nicht"]}
    FILES["ubuntu.json"] = json.dumps(told).encode()
    FILES["ubuntu.json.sig"] = key.sign(FILES["ubuntu.json"])
    said = run(home, "fehlt", home / "konto")
    print(said, flush=True)
    assert said[0]["karte"] and said[0]["befehl"] == "sudo apt install lichat-gibt-es-nicht" and said[1]["knopf"] == "Befehl kopiert"

    # previews (486923f5): only with the switch, at once, and gone at once
    offer(new, secret, ["Schon da"])
    told = {**told, "version": "1.1", "code": 72, "reife": "vorschau", "datei": "lichat-ubuntu-1.1-vorschau.tar.gz", "pakete": ["dpkg"], "neu": ["Neue Schriften"]}
    FILES["ubuntu-vorschau.json"] = json.dumps(told).encode()
    FILES["ubuntu-vorschau.json.sig"] = key.sign(FILES["ubuntu-vorschau.json"])
    ASKED.clear()
    said = run(home, "vorschau", home / "konto")
    for line in said:
        print(line, flush=True)
    get = lambda name: next(s[name] for s in said if name in s)
    assert get("an") is False and get("erklaert") and not any("1.1" in w for w in get("vorher"))
    assert {"LiChat 1.1", "Funktionsupdate · Vorschau", "• Neue Schriften"} <= set(get("mit")) and get("gemerkt") is True and get("schalter"), "der Schalter bleibt zu sehen"
    assert get("gleich") and not any("1.1" in w for w in get("danach") + get("spaeter"))
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
