"""A made-up provider for the tests of both apps: behaves like Mastodon 4.5 as far as docs/MASTODON-SCHNITTSTELLE.md needs it.

Starts on a free port of 127.0.0.1 and prints it. erika is 1 (signed in), max@b.example 22, lena@c.example 9. The token is „schluessel“.
The test steers it with POST /_test: Python, run with p (the provider); what stands in „out“ comes back as JSON.
"""

import base64
import hashlib
import json
import queue
import re
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

PEOPLE = {"1": "erika", "22": "max@b.example", "9": "lena@c.example"}


def when(at):
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def account(number):
    acct = PEOPLE[number]
    return {"id": number, "username": acct.split("@")[0], "acct": acct, "display_name": acct.split("@")[0].title() + " Mustermann"}


class Provider:
    def __init__(self):
        self.lock = threading.RLock()
        self.late = set()         # there already, but the list does not name them yet (Mastodon 5.0.4 under load)
        self.asked, self.statuses, self.threads, self.unread, self.requests, self.keys = [], {}, {}, set(), {}, {}
        self.stream = queue.Queue()
        self.next, self.valid, self.challenge = 100, True, None
        self.old = False          # before 4.3: no „profile“
        self.public = False       # takes private messages as public ones
        self.media, self.slow = {}, 0          # uploaded pictures {number: description}; so often one is still being worked on (202, 206)
        self.files, self.loaded, self.raw = {}, [], []          # {path: bytes}, [[path, key]] asked for, what was uploaded
        self.many, self.hidden = True, set()          # False: before Mastodon 4.3, nobody answers for many posts at once; left out of such an answer though there
        self.lose = 0             # so often a status is made, but the answer gets lost (Java asks a second time by itself)
        self.answer = {}          # „POST /api/v1/apps“ or a part of the line → status instead of the real answer

    def write(self, by, to, text, thread="t", answers=None, visibility="direct", listed=True, at=None):
        number, self.next = str(self.next), self.next + 1
        self.statuses[number] = {
            "id": number, "uri": f"https://m.example/s/{number}", "url": f"https://m.example/@x/{number}", "created_at": when(at or time.time()), "edited_at": None,
            "visibility": visibility, "sensitive": False, "spoiler_text": "", "in_reply_to_id": answers, "account": account(by), "content": f"<p>{text}</p>",
            "mentions": [account(t) for t in to], "media_attachments": [], "poll": None}
        if listed:
            self.threads.setdefault(thread, []).append(number)
            if by != "1":
                self.unread.add(thread)
        return number

    def ask(self, by, text, visibility="direct"):
        """Somebody I do not follow: filtered, in no conversation."""
        number = self.write(by, ["1"], text, visibility=visibility, listed=False)
        self.requests["r" + number] = number
        return "r" + number

    def change(self, number, text):
        self.statuses[number].update(content=f"<p>{text}</p>", edited_at=when(time.time()))

    def there(self, thread):
        return [n for n in self.threads[thread] if n in self.statuses]

    def conversation(self, thread):
        last = self.statuses[[n for n in self.there(thread) if n not in self.late][-1]]
        others = {a["id"] for a in [last["account"], *last["mentions"]]} - {"1"}
        return {"id": thread, "unread": thread in self.unread and not self.late.intersection(self.there(thread)), "accounts": [account(o) for o in sorted(others)], "last_status": last}

    def push(self, thread):
        self.stream.put(f"event: conversation\ndata: {json.dumps(self.conversation(thread))}\n\n")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *_):
        pass

    def say(self, status, body=None):
        data = json.dumps({} if body is None else body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def any(self):
        p, url = self.server.p, urlsplit(self.path)
        path, query = url.path, dict(parse_qsl(url.query))
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        text = raw.decode(errors="replace")         # a picture is no text
        if path == "/_test":
            known = {"p": p, "out": None}
            with p.lock:
                exec(text, known)          # noqa: S102 – only ever on 127.0.0.1, only in tests
            return self.say(200, {"out": known["out"]})
        if path in p.files:                                    # its computer for pictures: asks for no key
            p.loaded.append([path, self.headers.get("Authorization")])
            self.send_response(200)
            self.send_header("Content-Length", str(len(p.files[path])))
            self.end_headers()
            return self.wfile.write(p.files[path])
        line = f"{self.command} {path}"
        p.asked.append(line)
        if line == "POST /api/v2/media":
            p.raw.append(raw)
        given = next((status for part, status in p.answer.items() if part in line), None)
        if given:
            return self.say(given)
        if path == "/api/v1/streaming/direct":
            return self.hold(p)
        with p.lock:
            return self.serve(p, line, path, query, text)

    do_GET = do_POST = do_PUT = do_DELETE = any

    def hold(self, p):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        try:
            while True:
                try:
                    self.wfile.write(p.stream.get(timeout=.2).encode())
                except queue.Empty:
                    self.wfile.write(b":thump\n")
                self.wfile.flush()
        except OSError:
            pass

    def serve(self, p, line, path, query, text):
        if line == "GET /api/v2/instance":
            return self.say(200, {"domain": "m.example", "version": "4.5.0", "configuration": {
                "urls": {"streaming": "wss://m.example"}, "statuses": {"max_characters": 500, "characters_reserved_per_url": 23, "max_media_attachments": 4}, "media_attachments": {"description_limit": 1500, "image_size_limit": 16 << 20}}})
        if line == "POST /api/v1/apps":
            return self.say(422) if p.old and "profile" in json.loads(text)["scopes"] else self.say(200, {"client_id": "app", "client_secret": "geheim"})
        if line == "POST /oauth/token":
            form = dict(parse_qsl(text))
            proof = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).decode().rstrip("=")
            if (form["code"], form["client_secret"], proof) != ("gut", "geheim", p.challenge):
                return self.say(400, {"error": "invalid_grant"})
            p.valid = True
            return self.say(200, {"access_token": "schluessel", "token_type": "Bearer"})
        if line == "POST /oauth/revoke":
            p.valid = p.valid and dict(parse_qsl(text)).get("token") != "schluessel"
            return self.say(200)
        if not p.valid or self.headers.get("Authorization") != "Bearer schluessel":
            return self.say(401, {"error": "The access token is invalid"})
        part = path.split("/")
        number = part[4] if len(part) > 4 else ""
        if path == "/api/v1/accounts/verify_credentials":
            return self.say(200, account("1"))
        if line == "GET /api/v1/conversations":
            return self.say(200, sorted((p.conversation(t) for t in p.threads if p.there(t)), key=lambda c: -int(c["last_status"]["id"])))
        if path.startswith("/api/v1/conversations/") and path.endswith("/read"):
            p.unread.discard(number)
            return self.say(200)
        if path.endswith("/context"):
            thread = next((p.there(t) for t, all_ in p.threads.items() if number in all_ and number in p.statuses), None)
            if thread is None:
                return self.say(404)
            return self.say(200, {"ancestors": [p.statuses[n] for n in thread if int(n) < int(number)], "descendants": [p.statuses[n] for n in thread if int(n) > int(number)]})
        if line == "GET /api/v1/notifications/requests":
            return self.say(200, [{"id": r, "account": p.statuses[n]["account"], "last_status": p.statuses[n]} for r, n in p.requests.items()])
        if path.startswith("/api/v1/notifications/requests/") and part[5] in p.requests:
            status = p.requests.pop(part[5])
            if part[6] == "accept":
                p.threads["a" + status] = [status]
                p.unread.add("a" + status)
            return self.say(200)
        if path == "/api/v2/search":
            return self.say(200, {"accounts": [account(n) for n in PEOPLE] if query.get("resolve") == "true" and query.get("type") == "accounts" else []})
        if line == "POST /api/v2/media" or path.startswith("/api/v1/media/"):
            if self.command == "POST":
                number, p.next = str(p.next), p.next + 1
                words = re.search(r'name="description"\r\n(?:[^\r\n]+\r\n)*\r\n(.*?)\r\n--', text, re.S)
                p.media[number] = words[1] if words else None
            elif number not in p.media:
                return self.say(404)
            slow, p.slow = p.slow > 0, max(0, p.slow - 1)
            return self.say((202 if self.command == "POST" else 206) if slow else 200, self.picture(p, number, not slow))
        if line == "POST /api/v1/statuses":
            return self.post(p, json.loads(text))
        if line == "GET /api/v1/statuses":
            wanted = [v for k, v in parse_qsl(self.path.partition("?")[2]) if k == "id[]"]
            return self.say(200, [p.statuses[n] for n in wanted if n in p.statuses and n not in p.hidden]) if p.many else self.say(404)
        if path.startswith("/api/v1/statuses/"):
            if number not in p.statuses:
                return self.say(404)
            if self.command == "PUT":
                body = json.loads(text)
                p.change(number, body["status"])
                kept = body.get("media_ids") or []          # what is not named again is gone (Mastodon 5.0.4)
                p.statuses[number]["media_attachments"] = [m for m in p.statuses[number]["media_attachments"] if m["id"] in kept]
            status = p.statuses.pop(number) if self.command == "DELETE" else p.statuses[number]
            return self.say(200, status)
        if re.fullmatch(r"/api/v1/accounts/\d+/(un)?block", path):
            return self.say(200)
        return self.say(404)

    @staticmethod
    def picture(p, number, ready=True):
        return {"id": number, "type": "image", "url": f"https://files.m.example/{number}.jpg" if ready else None, "preview_url": f"https://files.m.example/klein/{number}.jpg",
                "remote_url": None, "description": p.media[number], "meta": {"original": {"width": 40, "height": 30}}}

    def post(self, p, body):
        key = self.headers.get("Idempotency-Key")
        number = p.keys.get(key)
        if number not in p.statuses:
            to = [n for n, acct in PEOPLE.items() if n != "1" and "@" + acct in body["status"]]
            if set(to) != set(body.get("allowed_mentions") or []):
                return self.say(422)
            media = body.get("media_ids") or []
            if any(m not in p.media for m in media):
                return self.say(422, {"error": "Validation failed"})
            answers = body.get("in_reply_to_id")
            thread = next((t for t, all_ in p.threads.items() if answers in all_), f"t{p.next}")
            number = p.keys[key] = p.write("1", to, body["status"], thread, answers, visibility="public" if p.public else body["visibility"])
            p.statuses[number]["media_attachments"] = [self.picture(p, m) for m in media]
        if p.lose:
            p.lose -= 1
            return self.connection.close()
        return self.say(200, p.statuses[number])


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server.p = Provider()
    print(server.server_port, flush=True)
    threading.Thread(target=lambda: (sys.stdin.read(), server.shutdown()), daemon=True).start()          # ends with the test that started it
    server.serve_forever()
