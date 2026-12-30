#!/usr/bin/env python3
"""Ein langsamer Server, um das In-App-Update der Messfassung zu prüfen (6a849621).

    python3 tools/update-probe.py neue.apk 69 [--version 1.1] [--vorschau] [--kbs 1500] [--abbruch 1]
    adb reverse tcp:8092 tcp:8092

--version: wie in der APK, niedriger als die installierte bietet LiChat sie nicht an · --vorschau: sie steht nur in vorschau.json (486923f5)
--kbs: Kilobyte je Sekunde · --abbruch N: die ersten N Downloads brechen in der Mitte ab. Hört nur auf diesem Rechner (127.0.0.1)."""
import argparse
import hashlib
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
args.add_argument("apk", type=Path)
args.add_argument("code", type=int)
args.add_argument("--version", default="99.0")
args.add_argument("--vorschau", action="store_true")
args.add_argument("--kbs", type=int, default=1500)
args.add_argument("--abbruch", type=int, default=0)
args.add_argument("--port", type=int, default=8092)
args = args.parse_args()
data = args.apk.read_bytes()
name = "LiChat-probe-vorschau.apk" if args.vorschau else "LiChat-probe.apk"
info = {"version": args.version, "code": args.code, "datei": name, "sha256": hashlib.sha256(data).hexdigest(), "groesse": len(data), "neu": ["Nur zum Prüfen"]}
pages = {"/version.json": info}
if args.vorschau:
    pages = {"/version.json": {**info, "version": "1.0", "code": 1, "datei": "LiChat-probe.apk"}, "/vorschau.json": {**info, "reife": "vorschau"}}
broken = [args.abbruch]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(pages[self.path]).encode() if self.path in pages else data if self.path == f"/{name}" else None
        span = self.headers.get("Range", "")
        start = int(span[6:-1]) if body is data and span.startswith("bytes=") and span.endswith("-") and span[6:-1].isdigit() else 0
        self.send_response(404 if body is None else 206 if start else 200)
        if start:
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        self.send_header("Content-Length", str(len(body or b"") - start))
        self.end_headers()
        if body is not data:
            self.wfile.write(body or b"")
            return
        end = len(data)
        if broken[0] > 0:
            broken[0] -= 1
            end = start + (end - start) // 2
        step = args.kbs * 100          # a tenth of a second
        for at in range(start, end, step):
            self.wfile.write(data[at:min(at + step, end)])
            time.sleep(0.1)
        self.log_message("%s", f"ab {start} bis zum Ende geladen" if end == len(data) else f"ab {start}, bei {end} absichtlich abgebrochen")
        self.close_connection = True


print(f"http://127.0.0.1:{args.port}/ – {len(data) // 1000} kB, etwa {len(data) // (args.kbs * 1000)} s je Download", flush=True)
ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
