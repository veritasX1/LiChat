"""After a server outage (Michelle 27.12.): while someone looks at LiChat a new try comes within 5 s, in the background the pauses
grow up to a minute, and opening the window or sending something tries at once. At the start and after an outage what was left
lying goes out at once, not after the first long wait. No window, no server – only the waiting."""

import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import nie_echt  # noqa: E402,F401  never the real camera or microphone
from lichat import app  # noqa: E402

app.GLib = SimpleNamespace(idle_add=lambda job, *args: job(*args))
tries = []


class Gone:
    standing = None

    def fetch(self, wait, tell=None):
        tries.append(time.monotonic())
        raise app.LiChatError("Server nicht erreichbar")


seen = [False]
assert app.Listener.SEEN_PAUSE == 5
app.Listener.SEEN_PAUSE = 1
listener = app.Listener(Gone(), lambda news: None, lambda text: None, seen=lambda: seen[0])
time.sleep(6.5)
assert len(tries) == 3, "in the background: at 0, 2 and 6 s"
listener.soon()
time.sleep(0.3)
assert len(tries) == 4, "opened: at once, not after 8 s"
seen[0] = True
listener.soon()
time.sleep(3.5)
assert len(tries) >= 8, "looked at: every second (here), not after 16"
listener.running = False


class Quiet:
    """A server that answers – and nobody writes."""
    standing, waits, sent, down = None, [], [], False

    def fetch(self, wait, tell=None):
        if self.down:
            raise app.LiChatError("Server nicht erreichbar")
        self.waits.append(wait)
        time.sleep(min(wait, 1))
        return []

    def resend_failed(self):
        self.sent.append(time.monotonic())
        return 1


quiet, news = Quiet(), []
begun = time.monotonic()
listener = app.Listener(quiet, lambda n: news.append(time.monotonic()), lambda text: None, seen=lambda: True)
time.sleep(0.5)
assert quiet.waits == [0, app.WAIT_SECONDS], quiet.waits
assert quiet.sent and quiet.sent[0] - begun < 0.4 and news[0] - begun < 0.4, "at once"
quiet.down = True
time.sleep(1.5)
quiet.down, back = False, len(quiet.waits)
time.sleep(1.5)
assert quiet.waits[back] == 0 and len(quiet.sent) == 2, "the same after an outage"
listener.running = False


class NoRoom:
    """A server that answers, but takes no waiting fetch: an older one, or one in front of it, says no; mine says when to come again (323e61fa)."""
    standing, crowded = None, 0

    def __init__(self, says):
        self.says, self.waits = says, []

    def fetch(self, wait, tell=None):
        if wait:
            self.waits.append(time.monotonic())
            if not self.says:
                raise app.LiChatError("Server: gerade warten zu viele Geräte (503)")
            self.crowded = self.says
        return []

    def resend_failed(self):
        return 0


refused, errors = NoRoom(0), []
listener = app.Listener(refused, lambda n: None, errors.append, seen=lambda: False)
time.sleep(7)
assert len(refused.waits) == 3, f"at 0, 2 and 6 s, not every 2 s: {len(refused.waits)}"
listener.running = False
listener.soon()
crowded, errors = NoRoom(2), []
listener = app.Listener(crowded, lambda n: None, errors.append, seen=lambda: True)
time.sleep(5)
assert len(crowded.waits) == 3 and not errors and listener.connected, "every 2 s as told, and that is no error"
listener.soon()
time.sleep(0.3)
assert len(crowded.waits) == 4, "opened: at once"
listener.running = False
print("ALLES OK")
