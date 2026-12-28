"""A provider for the tests: as much of Mastodon as LiChat asks for, on this computer only, with invented people. It keeps what it was asked
(calls) and can be told to behave badly (the fields below)."""

import base64
import datetime
import hashlib
import json
import queue
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PEOPLE = {"1": ("erika", "Erika Mustermann"), "22": ("max@b.example", "Max Mustermann"), "9": ("lena@c.example", "Lena Beispiel"), "5": ("paul", "Paul Muster")}


class No(Exception):
    pass


class Provider:
    def __init__(self, domain="m.example"):
        self.domain, self.calls, self.lock = domain, [], threading.RLock()
        self.posts, self.threads, self.requests, self.apps, self.codes, self.tokens, self.keys = {}, {}, {}, {}, {}, {}, {}
        self.blocks, self.streams, self.count = set(), [], 1000
        self.version, self.stream, self.has_requests, self.other, self.login_as = "4.5.0", True, True, None, "1"      # other: webfinger points there
        self.make_public = self.drop_answers = self.unknown = False
        self.media, self.files, self.loaded, self.slow = {}, {}, [], 0        # pictures {number: (bytes, description)}, {path: bytes}, what was asked for
        self.many, self.hidden = True, set()        # many posts asked for at once; posts such an answer leaves out though they are there
        self.fail, self.link_to = {}, None                          # {path start: status}
        provider = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def do(self):
                parts = urllib.parse.urlsplit(self.path)
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                kind = self.headers.get("Content-Type") or ""
                body = {"raw": raw} if kind.startswith("multipart/") else json.loads(raw) if raw and "json" in kind else {k: v[0] for k, v in urllib.parse.parse_qs(raw.decode()).items()}
                query = {k: v[0] for k, v in urllib.parse.parse_qs(parts.query).items()}
                query |= {"id[]": urllib.parse.parse_qs(parts.query).get("id[]", [])} if "id[]" in query else {}
                provider.calls.append((self.command, parts.path, query, body, dict(self.headers)))
                if parts.path == "/api/v1/streaming/direct" and provider.stream:
                    return provider.hold(self)
                if parts.path in provider.files:                     # files.m.example: no key, no JSON
                    provider.loaded.append((parts.path, self.headers.get("Authorization")))
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")        # never believed
                    self.end_headers()
                    return self.wfile.write(provider.files[parts.path])
                extra = {}
                try:
                    for start, status in provider.fail.items():
                        if parts.path.startswith(start):
                            raise No(status)
                    with provider.lock:
                        answer, status = provider.answer(self.command, parts.path, query, body, self.headers, extra), 200
                except No as no:
                    answer, status = {"error": "no"}, no.args[0]
                if status == 200 and provider.drop_answers and self.command == "POST" and parts.path == "/api/v1/statuses":
                    return self.connection.close()
                data = json.dumps(answer).encode()
                self.send_response(status)
                for k, v in extra.items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            do_GET = do_POST = do_PUT = do_DELETE = do

            def log_message(self, *_):
                pass
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.httpd.handle_error = lambda *_: None
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self):
        for stream in self.streams:
            stream.put(None)
        self.httpd.shutdown()
        self.httpd.server_close()

    # what the tests do -------------------------------------------------------------------------------------------

    def account(self, number, mention=False):
        acct, name = PEOPLE[number]
        told = {"id": number, "username": acct.partition("@")[0], "acct": acct}
        return told if mention else {**told, "display_name": name}

    def write(self, by, to, text, about=None, at=None, visibility="direct", unread=True, asks=False, **more):
        """Somebody writes. → the post's number"""
        with self.lock:
            self.count += 1
            number, now = str(self.count), at or time.time()
            when = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            names = "".join(f'<span class="h-card"><a href="https://x.example/@{PEOPLE[p][0]}" class="u-url mention">@<span>{PEOPLE[p][0].partition("@")[0]}</span></a></span> ' for p in to)
            self.posts[number] = {"id": number, "url": f"https://b.example/@x/{number}", "created_at": when, "edited_at": None, "visibility": visibility, "spoiler_text": "",
                                  "in_reply_to_id": about, "account": self.account(by), "content": f"<p>{names}{text}</p>", "mentions": [self.account(p, True) for p in to],
                                  "media_attachments": [], "poll": None, **more}
            circle = ",".join(sorted({by, *to} - {"1"}))
            root = self.root(number)
            if asks:
                self.requests["r" + number] = number
            elif visibility == "direct" and circle:
                thread = self.threads.setdefault((root, circle), {"id": f"t{root}x{len(self.threads)}", "last": number, "circle": circle.split(",")})
                thread.update(last=number, unread=unread and by != "1")
                self.tell(thread)
            return number

    def picture(self, number, ready=True, **more):
        for size in ("gross", "klein"):
            self.files[f"/{size}/{number}.jpg"] = self.media[number][0]
        return {"id": number, "type": "image", "url": f"https://files.m.example/gross/{number}.jpg" if ready else None, "preview_url": f"https://files.m.example/klein/{number}.jpg",
                "remote_url": None, "description": self.media[number][1], "meta": {"original": {"width": 800, "height": 600}}, **more}

    def root(self, number):
        while self.posts.get(number, {}).get("in_reply_to_id") in self.posts:
            number = self.posts[number]["in_reply_to_id"]
        return number

    def tell(self, thread):
        for stream in self.streams:
            stream.put(self.shown(thread))

    def shown(self, thread):
        return {"id": thread["id"], "unread": thread.get("unread", False), "accounts": [self.account(n) for n in thread.get("circle", [])], "last_status": self.posts.get(thread["last"])}

    def hold(self, handler):
        mine = queue.Queue()
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream")
        handler.end_headers()
        handler.wfile.write(b":)\n")
        handler.wfile.flush()
        self.streams.append(mine)
        while (told := mine.get()) is not None:
            handler.wfile.write(b"event: conversation\ndata: " + json.dumps(told).encode() + b"\n\n")
            handler.wfile.flush()
        self.streams.remove(mine)

    def allow(self, url, yes=True):
        """The person in the browser. → where it goes back to"""
        given = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
        assert given["redirect_uri"] == self.apps[given["client_id"]]["redirect_uris"]
        code = f"code{len(self.codes)}"
        self.codes[code] = given
        return given["redirect_uri"] + "?" + urllib.parse.urlencode({**({"code": code} if yes else {"error": "access_denied"}), "state": given["state"]})

    # what it answers ---------------------------------------------------------------------------------------------

    def answer(self, method, path, query, body, headers, extra):
        if path == "/api/v2/instance":
            if self.unknown:
                raise No(404)
            return {"domain": self.domain, "version": self.version, "configuration": {"urls": {"streaming": "wss://" + self.domain}, "statuses": {"max_characters": 500, "characters_reserved_per_url": 23}}}
        if path == "/.well-known/webfinger" and self.other:
            return {"links": [{"rel": "self", "href": f"https://{self.other}/users/erika"}]}
        if path == "/api/v1/apps":
            self.apps[f"app{len(self.apps)}"] = body
            return {"client_id": f"app{len(self.apps) - 1}", "client_secret": "geheim"}
        if path == "/oauth/token":
            asked = self.codes.pop(body["code"], None)
            proof = base64.urlsafe_b64encode(hashlib.sha256(body["code_verifier"].encode()).digest()).decode().rstrip("=")
            if not asked or asked["code_challenge"] != proof or asked["redirect_uri"] != body["redirect_uri"]:
                raise No(400)
            token = f"schluessel{len(self.keys)}-{len(self.tokens)}"
            self.tokens[token] = self.login_as
            return {"access_token": token, "token_type": "Bearer"}
        if path == "/oauth/revoke":
            self.tokens.pop(body["token"], None)
            return {}
        me = self.tokens.get((headers.get("Authorization") or "").removeprefix("Bearer "))
        if not me:
            raise No(401)
        if path == "/api/v2/media" or path.startswith("/api/v1/media/"):
            number = path.rpartition("/")[2]
            if method == "POST":
                number = str(500 + len(self.media))
                parts = body["raw"].split(b"\r\n--")
                data = parts[0].split(b"\r\n\r\n", 1)[1]
                self.media[number] = data, parts[1].split(b"\r\n\r\n", 1)[1].decode() if b'name="description"' in parts[1] else None
            elif number not in self.media:
                raise No(404)
            slow, self.slow = self.slow > 0, max(0, self.slow - 1)
            return self.picture(number, not slow)
        if path == "/api/v1/accounts/verify_credentials":
            return self.account(me)
        if path == "/api/v1/conversations":
            rows = sorted(self.threads.values(), key=lambda t: int(t["last"]), reverse=True)
            rows = [t for t in rows if not query.get("max_id") or int(t["last"]) < int(query["max_id"])]
            page = rows[:int(query["limit"])]
            if len(rows) > len(page):
                extra["Link"] = f'<{self.link_to or self.url}/api/v1/conversations?max_id={page[-1]["last"]}>; rel="next"'
            return [self.shown(t) for t in page]
        if found := re.fullmatch(r"/api/v1/conversations/(\w+)/read", path):
            for thread in self.threads.values():
                if thread["id"] == found[1]:
                    thread["unread"] = False
            return {}
        if path == "/api/v1/notifications/requests":
            if not self.has_requests:
                raise No(404)
            return [{"id": r, "account": self.posts[n]["account"], "last_status": self.posts[n]} for r, n in self.requests.items()]
        if found := re.fullmatch(r"/api/v1/notifications/requests/(\w+)/(accept|dismiss)", path):
            number = self.requests.pop(found[1])
            if found[2] == "accept":
                self.threads[(number, "anfrage")] = {"id": "t" + number, "last": number, "unread": True}
            return {}
        if path == "/api/v2/search":
            whole = query["q"].removeprefix("@")
            return {"accounts": [self.account(n) for n, (acct, _) in PEOPLE.items() if (acct if "@" in acct else f"{acct}@{self.domain}").startswith(whole[:4])]}
        if found := re.fullmatch(r"/api/v1/accounts/(\w+)/(block|unblock)", path):
            (self.blocks.add if found[2] == "block" else self.blocks.discard)(found[1])
            return {}
        if path == "/api/v1/statuses" and method == "POST":
            key = headers["Idempotency-Key"]
            if key in self.keys:
                return self.posts[self.keys[key]]
            if body.get("in_reply_to_id") and body["in_reply_to_id"] not in self.posts:
                raise No(404)
            to, rest = self.mentioned(body["status"])
            if set(to) - set(body["allowed_mentions"]):
                raise No(422)
            media = body.get("media_ids") or []
            if any(m not in self.media for m in media):
                raise No(422)
            self.keys[key] = self.write(me, to, rest, body.get("in_reply_to_id"), media_attachments=[self.picture(m) for m in media], visibility="public" if self.make_public else body["visibility"])
            return self.posts[self.keys[key]]
        if path == "/api/v1/statuses" and method == "GET":
            if not self.many:
                raise No(404)                      # before Mastodon 4.3
            return [self.posts[n] for n in query["id[]"] if n in self.posts and n not in self.hidden]
        if found := re.fullmatch(r"/api/v1/statuses/(\w+)(/context)?", path):
            post = self.posts.get(found[1])
            if not post:
                raise No(404)
            if found[2]:
                family = [p for n, p in self.posts.items() if self.root(n) == self.root(found[1]) and n != found[1]]
                return {"ancestors": [p for p in family if int(p["id"]) < int(post["id"])], "descendants": [p for p in family if int(p["id"]) > int(post["id"])]}
            if method == "DELETE":
                del self.posts[found[1]]
                self.threads = {k: t for k, t in self.threads.items() if t["last"] != found[1]}
            elif method == "PUT":
                _, rest = self.mentioned(body["status"])
                kept = [a for a in post["media_attachments"] if a["id"] in body.get("media_ids", [])]          # as Mastodon 5.0.4 does it
                post.update(content=f"<p>{rest}</p>", media_attachments=kept, edited_at=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"))
            return post
        raise No(404)

    @staticmethod
    def mentioned(text):
        there = {(acct if "@" in acct else acct + "@m.example"): n for n, (acct, _) in PEOPLE.items()}
        names = re.findall(r"@([\w.]+@[\w.]+\w)", text)
        return [there[n] for n in names if n in there], re.sub(r"^(@\S+\s+)+", "", text)
