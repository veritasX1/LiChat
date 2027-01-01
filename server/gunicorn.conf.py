"""gunicorn reads this file by itself (it lies beside wsgi.py). No access log (75a84fd9): the paths hold user names and codes,
and the transparency report promises none. What goes wrong is still told – where in the code, never whose request it was."""
import logging
import os
import signal
import threading
import traceback

accesslog = None


class Nameless(logging.Filter):
    """gunicorn puts the path („Error handling request /v1/users/…“) or the raw line into some of its messages."""

    def filter(self, record):
        if "request" in str(record.msg).lower():
            record.msg, record.args = "Fehler bei einer Anfrage", ()
        if record.exc_info:
            kind, _error, trace = record.exc_info
            where = " < ".join(f"{os.path.basename(f.filename)}:{f.lineno}" for f in reversed(traceback.extract_tb(trace)[-4:]))
            record.msg, record.args = f"{record.getMessage()} – {kind.__name__ if kind else '?'} ({where})", ()
            record.exc_info = record.exc_text = None
        return True


def on_starting(server):
    server.log.error_log.addFilter(Nameless())


def post_worker_init(worker):
    if not any(isinstance(f, Nameless) for f in worker.log.error_log.filters):
        worker.log.error_log.addFilter(Nameless())
    # Asked to stop, it still waits for the open fetches, and Docker ends it after 10 seconds: what was deleted leaves the database's log
    # before that (a255c433). On a thread of its own, for a signal may come while anything is held.
    before = signal.getsignal(signal.SIGTERM)

    def stop(number, frame):
        threading.Thread(target=lambda: worker.wsgi.store.finish(), daemon=True).start()
        if callable(before):
            before(number, frame)
    signal.signal(signal.SIGTERM, stop)
