"""Entry point, e.g. `gunicorn wsgi:app` behind the reverse proxy, or for a local try:
    LICHAT_DATA=/tmp/lichat python3 wsgi.py   (listens on 127.0.0.1:8090 only)"""

import atexit
import sys
import threading
import time
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from lichat_server.app import create_app

app = create_app()
if not app.public:
    print("Achtung: LICHAT_OEFFENTLICH fehlt. Einladungen gehen erst, wenn dort die Adresse deines Servers steht, zum Beispiel https://chat.example.org", file=sys.stderr, flush=True)


def purge_hourly():
    while True:
        try:
            app.store.purge()
            pause = 3600
        except Exception as error:          # the thread goes on: without it nothing old would ever go on a quiet server
            print(f"Fehler: Aufräumen – {type(error).__name__}", file=sys.stderr, flush=True)
            pause = 300
        time.sleep(pause)


threading.Thread(target=purge_hourly, daemon=True).start()
atexit.register(app.store.finish)          # gunicorn waits for the open fetches first: there gunicorn.conf.py is sooner

class ThreadingServer(ThreadingMixIn, WSGIServer):
    """One thread per request: every app keeps a waiting fetch open (GET /v1/messages?warten=…)."""
    daemon_threads = True


class Quiet(WSGIRequestHandler):
    def log_message(self, *_):
        """No access log here either."""


if __name__ == "__main__":
    with make_server("127.0.0.1", 8090, app, server_class=ThreadingServer, handler_class=Quiet) as server:
        print("LiChat-Server auf http://127.0.0.1:8090")
        server.serve_forever()
