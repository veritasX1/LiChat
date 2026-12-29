#!/usr/bin/env python3
"""Sprachanrufe ausprobieren (1ce3a760): ein eigener Server auf 127.0.0.1 und Max Mustermann unter Ubuntu, ohne Fenster.
anruf-probe.py <port> [<turnserver>]   Druckt die Einladung für die andere Seite. Danach je Zeile: neu <name> · an · anbild · ab · ruf · rufbild · kamera <an|aus> · sicht <datei.png> · auf · stumm · laut · text <…> · datei <pfad> · hol · leute · einladung · ende
Mit <turnserver> (coturn) geht der Ton nur über die Weiterleitung, auch auf 127.0.0.1.
Statt Mikrofon und Lautsprecher ein Prüfton und ein Pegel, außer mit LICHAT_MIKROFON=pulsesrc LICHAT_LAUTSPRECHER=pulsesink."""

import atexit
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

os.environ.setdefault("LICHAT_MIKROFON", "audiotestsrc is-live=true wave=sine freq=440 volume=0.4")
os.environ.setdefault("LICHAT_KAMERA", "videotestsrc is-live=true pattern=smpte ! video/x-raw,width=1280,height=720,framerate=30/1")
os.environ.setdefault("LICHAT_LAUTSPRECHER", "level name=pegel interval=1000000000 post-messages=true ! fakesink sync=true")
HOME = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HOME / "linux"), str(HOME / "server")]

import gi  # noqa: E402

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402
from lichat import datei, account, leitung, telefon  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


class Threading(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class Quiet(WSGIRequestHandler):
    def log_message(self, *_a):
        pass


T0 = time.monotonic()


def note(*what):
    print(f"{time.monotonic() - T0:7.2f}", *what, flush=True)


with tempfile.TemporaryDirectory(dir="/dev/shm", prefix="cl.anruf") as root:
    port, relay = int(sys.argv[1]), None
    if len(sys.argv) > 2:          # <turnserver>: only by way of the relay, on 127.0.0.1
        sys.path.append(str(HOME / "tools/weiterleitung"))
        import sperren
        sperren.free()
        secret, conf = "a1b2c3d4" * 8, Path(root) / "turnserver.conf"
        conf.write_text((HOME / "deploy/weiterleitung/turnserver.conf").read_text().replace("EIGENE", "127.0.0.1").replace("GEHEIM", secret) + "allow-loopback-peers\n")
        turn = subprocess.Popen([sys.argv[2], "-c", str(conf), "--pidfile", f"{root}/pid", "--userdb", f"{root}/db"])
        atexit.register(turn.terminate)
        relay = "127.0.0.1:3478", secret
    app = create_app(f"{root}/server", relay=relay)
    threading.Thread(target=make_server("127.0.0.1", port, app, server_class=Threading, handler_class=Quiet).serve_forever, daemon=True).start()
    url = f"http://localhost:{port}"
    me = account.Account.register(Path(root) / "max", url, app.store.create_invite(), "max.mustermann")
    me.set_name("Max", "Mustermann")
    note("Einladung:", f"lichat://einladung?server={url.replace(':', '%3A').replace('/', '%2F')}&code={app.store.create_invite()}")

    class Line(leitung.Line):
        def __init__(self, *args, **more):
            super().__init__(*args, **more)
            if relay:
                self.rtc.set_property("ice-transport-policy", 1)

        def _bus(self, bus, message):
            if message.type == Gst.MessageType.ELEMENT and message.get_structure().get_name() == "level":
                note("gehört:", f"{message.get_structure().get_value('rms')[0]:.0f} dB")
            return super()._bus(bus, message)

    phone = telefon.Telefon(lambda c: note("Anruf:", c and f"{c.phase} {c.said} {c.name}" + (f" Kamera={c.camera} ihre={c.theirs}" if getattr(c, "can", False) else "")), lambda _c, name, *more: note("verpasst:", name, *more), line=Line)
    threading.Thread(target=GLib.MainLoop().run, daemon=True).start()

    def listen():
        while True:
            try:
                for news in me.fetch(wait=20):
                    if news.get("phone") and news["phone"] != "verpasst":
                        note("Post:", news["phone"])
                        phone.heard(me, news)
                    elif news.get("text"):
                        note("Nachricht:", news["text"])
            except Exception as error:          # noqa: BLE001
                note("fetch:", error)
                time.sleep(1)
    threading.Thread(target=listen, daemon=True).start()
    for order in sys.stdin:
        order, _, rest = order.strip().partition(" ")
        chats = list(me.visible_chats())
        if order == "ende":
            break
        if order == "zeilen":
            note([m["text"] for c in chats for m in me.chats[c]["messages"] if m.get("anruf")])
        elif order == "neu":
            me.start([rest])
        elif order == "text" and chats:
            me.send(chats[0], rest)
        elif order == "datei" and chats:          # a large attachment to them (a7f06566)
            threading.Thread(target=lambda path=rest: (me.send_attachment(chats[0], Path(path), Path(path).name, "application/octet-stream", "datei"), note("Datei ist hinaus")), daemon=True).start()
        elif order == "hol" and chats:            # the last one that came, its SHA-256
            info = [m["anhang"] for m in me.chats[chats[0]]["messages"] if m.get("anhang") and m["from"] != me.username][-1]
            note("Geholt:", info["name"], datei.digest_of(me.open_into(info, Path(root) / "geholt")))
        elif order == "einladung":
            note("Einladung:", f"lichat://einladung?server={url.replace(':', '%3A').replace('/', '%2F')}&code={app.store.create_invite()}")
        elif order == "leute":
            for name in ("erika.beispiel", "bernd.brandt"):
                account.Account.register(Path(root) / name, url, app.store.create_invite(), name).set_name(*name.title().split("."))
            note("da")
        elif order == "ruf" and chats:
            phone.call(me, chats[0])
        elif order == "rufbild" and chats:
            phone.call(me, chats[0], True)
        elif order == "kamera":
            phone.camera(rest == "an")
        elif order == "sicht":                    # what arrives from them, as a picture
            seen = phone.view.texture
            note("Bild:", phone.view.shape, seen.save_to_png(rest) if seen else "keins")
        else:
            {"an": phone.accept, "anbild": lambda: phone.accept(True), "ab": phone.decline, "auf": phone.hang_up, "stumm": lambda: phone.mute(True), "laut": lambda: phone.mute(False)}.get(order, lambda: note("?"))()
    phone.close()
    time.sleep(0.5)
