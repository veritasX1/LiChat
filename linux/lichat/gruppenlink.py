"""A link into a group (34cf8ab6, docs/GRUPPEN.md) – a part of Account (account.py); the twin of Gruppenlink.kt.

The link says which group, who made it, and a key and a secret value made for this link alone. Whoever opens it asks that person to be
let in: sealed with the key, signed by the device that asks. No server sees the link, nor who wants into which group.
  * the link belongs to whoever made it: my devices know it, nobody else in the group. Whoever may not add people any more lets nobody in.
  * everybody who has the link can ask. Unless „Beitritt bestätigen“ is off, a person decides; about somebody taken out always.
  * a device that cannot open a request leaves it where it is: another one of mine may know the link already.
"""

import base64
import hashlib
import hmac
import json
import re
import secrets
import time

from .account import LiChatError, b64, lichat_core, refused, unb64
from .fern import KEY, ONE_DAY, far

VERSION = 1
NAME = re.compile(r"[a-z0-9._-]{2,32}(@[a-z0-9.-]{3,253})?")
HEX32, ONCE = re.compile(r"[0-9a-f]{32}"), re.compile(r"[0-9a-f]{16}")
KEEP_ASKED_S = 30 * ONE_DAY              # as long as the server keeps it
TITLE, SHOWN = 80, 40
OLD_SERVER = "Für Einladungslinks braucht dein Server erst eine neuere Fassung."
THEIR_OLD_SERVER = "Der Server von {name} kann noch keine Bitten um Aufnahme annehmen."
WRONG_SERVER = "Diese Gruppe ist auf einem anderen LiChat-Server ({server}), mit dem deiner nicht verbunden ist."
NOT_THEM = "Die Bitte passt nicht zu {name}. LiChat nimmt sie nicht an."


def short(cid):
    """What the link calls the group: enough to see that I am in it already, nothing anybody else can use."""
    return hashlib.sha256(b"lichat-gruppe:" + bytes.fromhex(cid)).hexdigest()[:16]


def pack(said):
    return base64.urlsafe_b64encode(json.dumps(said, ensure_ascii=False, separators=(",", ":")).encode()).rstrip(b"=").decode()


def _raw(text, size):
    return isinstance(text, str) and len(text) < 100 and len(unb64(text)) == size


def unpack(data):
    """What a link says, or None. Nothing in it is believed before that person's server and keys agree."""
    try:
        if not isinstance(data, str) or not 100 <= len(data) <= 3000 or not re.fullmatch(r"[A-Za-z0-9_-]+", data):
            return None
        said = json.loads(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)))
        texts = ("id", "gruppe", "von", "server", "fp", "key", "wert")
        if not isinstance(said, dict) or type(said.get("v")) is not int or said["v"] != VERSION or any(not isinstance(said.get(k), str) for k in texts):
            return None
        if not (ONCE.fullmatch(said["id"]) and NAME.fullmatch(said["von"]) and HEX32.fullmatch(said["fp"]) and re.fullmatch(r"https?://[^/\s]{1,260}", said["server"])
                and _raw(said["key"], 32) and _raw(said["wert"], 16)):
            return None
        out = {k: said[k] for k in texts}
        out["gruppe"] = one_line(said["gruppe"], TITLE)
        for key, fits in (("konto", HEX32), ("zustell", KEY)):
            if said.get(key) is not None:
                if not isinstance(said[key], str) or not fits.fullmatch(said[key]):
                    return None
                out[key] = said[key]
        return out
    except (ValueError, RecursionError):
        return None


def one_line(text, most):
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:most].strip()


def asked(said):
    """What somebody says who asks to be let in, or None: {"wert", "name", "anzeige", "fp", "konto"?, "zustell"?, "siegel"}."""
    try:
        if not isinstance(said, dict) or said.get("t") != "beitritt" or any(not isinstance(said.get(k), str) for k in ("wert", "name", "fp", "siegel")):
            return None
        if not (_raw(said["wert"], 16) and NAME.fullmatch(said["name"]) and HEX32.fullmatch(said["fp"]) and len(unb64(said["siegel"])) < 300):
            return None
        out = {k: said[k] for k in ("wert", "name", "fp", "siegel")}
        shown = said.get("anzeige")
        out["anzeige"] = one_line(shown.replace("@", " "), SHOWN) if isinstance(shown, str) else ""
        for key, fits in (("konto", HEX32), ("zustell", KEY)):
            if said.get(key) is not None:
                if not isinstance(said[key], str) or not fits.fullmatch(said[key]):
                    return None
                out[key] = said[key]
        return out
    except ValueError:
        return None


class NotThem(LiChatError):
    """Whoever signed is not who they say. An error of its own: a 409 of the server says only that somebody else was quicker."""


class GroupLinks:
    # ------------------------------------------------------------------------------------------ my links

    def _links(self):
        return self.profiles.get("gruppenlinks") or {}

    def _holds(self, link):
        """Whether it lets anybody in now."""
        cid = link["chat"]
        chat = self.chats.get(cid)
        return bool(chat) and not chat.get("removed") and cid in self._groups() and (not link["bis"] or link["bis"] > time.time()) and self.may(cid, "hinzufuegen")

    def group_link(self, cid):
        """My link into this group: {"link" for sending, "uri" for the QR code, "bestaetigen", "bis": until when, 0 = until I take it back} or None."""
        link = self._links().get(cid)
        if not link or link["bis"] and link["bis"] <= time.time():
            return None
        me = self.parse_link(self.contact_link())
        data = pack({"v": VERSION, "id": short(cid), "gruppe": self.title(cid)[:TITLE], "von": self.full_name(self.username), "server": self.info["server"].rstrip("/"),
                     **{k: me[k] for k in ("fp", "konto", "zustell") if me.get(k)}, "key": link["oeffentlich"], "wert": link["wert"]})
        return {"link": f"{self.info['server'].rstrip('/')}/g#{data}", "uri": f"lichat://gruppe?d={data}", "bestaetigen": link["bestaetigen"], "bis": link["bis"]}

    def make_group_link(self, cid, ask=True, days=0):
        """A new one; an old one of mine into this group holds no longer."""
        chat = self.chats[cid]
        if chat.get("removed") or cid not in self._groups() or chat.get("intern"):
            raise LiChatError("Du bist nicht mehr in diesem Gespräch")
        self._must(cid, "hinzufuegen")
        try:
            self.server.call("PUT", "/v1/beitritte", {"offen": True})
        except LiChatError as error:
            if error.status in (404, 405):
                raise LiChatError(OLD_SERVER, status=404) from None
            raise
        private, public = lichat_core.anfrage_schluessel()
        now = int(time.time())
        self._keep_link({"chat": cid, "privat": b64(bytes(private)), "oeffentlich": b64(bytes(public)), "wert": b64(secrets.token_bytes(16)),
                         "bestaetigen": bool(ask), "bis": now + int(days) * ONE_DAY if days else 0, "seit": now})
        return self.group_link(cid)

    def set_group_link(self, cid, ask):
        """„Beitritt bestätigen“ on or off – the link stays the same."""
        link = self._links().get(cid)
        if link:
            self._keep_link({**link, "bestaetigen": bool(ask)})

    def _keep_link(self, link):
        with self.lock:
            self.profiles.setdefault("gruppenlinks", {})[link["chat"]] = link
            self._joins_seen = ""
            self.save()
        self._tell_links()

    def drop_group_link(self, cid):
        """Taken back: nobody comes in by it any more, and who waits hears nothing."""
        with self.lock:
            gone = (self.profiles.get("gruppenlinks") or {}).pop(cid, None)
            waiting = [j for j in self.profiles.get("beitritte") or [] if j["chat"] == cid]
            self.profiles["beitritte"] = [j for j in self.profiles.get("beitritte") or [] if j["chat"] != cid]
            # Written down with it: my other devices would go on letting people in, should it break off now.
            self.profiles["beitritte_weg"] = [*(self.profiles.get("beitritte_weg") or []), *(j["id"] for j in waiting)]
            if gone:
                self._say_later({"t": "gruppenlink", "gruppe": cid, "weg": True, "seit": gone["seit"]})
            self.save()
        for step in (self._tell_waiting, self._owed_link_ends):
            try:
                step()
            except LiChatError:
                pass                 # with the next fetch

    def _owed_link_ends(self):
        """After a link was taken back: who waited there is taken off the server, and without any link nobody can ask any more."""
        if "beitritte_weg" not in self.profiles:
            return
        for request in list(self.profiles["beitritte_weg"]):
            try:
                self._answer_join(request)
            except LiChatError as error:
                if not refused(error):
                    raise
            with self.lock:
                self.profiles["beitritte_weg"] = [r for r in self.profiles["beitritte_weg"] if r != request]
                self.save()
        if not self._links():
            try:
                self.server.call("PUT", "/v1/beitritte", {"offen": False})
            except LiChatError as error:
                if not refused(error):
                    raise
        with self.lock:
            if not self.profiles.get("beitritte_weg"):
                self.profiles.pop("beitritte_weg", None)
                self.save()

    def _tell_links(self):
        """To my other devices, once, and again when one is new. With it who was taken out: a new device was not there then."""
        own = self.own_group_id()
        if own not in self._groups() or not self.targets(own):
            return
        for cid, link in list(self._links().items()):
            mark = [link["oeffentlich"], link["bestaetigen"], sorted(self.targets(own))]
            if (self.chats[own].get("links_gesagt") or {}).get(cid) == mark:
                continue
            self._group_message(own, {"t": "gruppenlink", "gruppe": cid, **{k: v for k, v in link.items() if k != "chat"},
                                      "draussen": self.chats.get(cid, {}).get("draussen") or []})
            with self.lock:
                self.chats[own].setdefault("links_gesagt", {})[cid] = mark
                self.save()

    def _heard_link(self, data):
        """Under the lock, from another device of mine. Of two made at once the later one holds."""
        cid, links = data.get("gruppe"), self.profiles.setdefault("gruppenlinks", {})
        if not isinstance(cid, str) or not re.fullmatch(r"([0-9a-f]{2}){1,64}", cid) or type(data.get("seit")) is not int:
            return
        old = links.get(cid)
        if data.get("weg") is True:
            if old and old["seit"] <= data["seit"]:
                links.pop(cid)
                self.profiles["beitritte"] = [j for j in self.profiles.get("beitritte") or [] if j["chat"] != cid]
            return
        try:
            fits = _raw(data["privat"], 32) and _raw(data["oeffentlich"], 32) and _raw(data["wert"], 16) and type(data["bestaetigen"]) is bool and type(data["bis"]) is int
        except (KeyError, ValueError):
            return
        if not fits or old and (old["seit"], old["oeffentlich"]) > (data["seit"], data["oeffentlich"]):
            return
        links[cid] = {"chat": cid, **{k: data[k] for k in ("privat", "oeffentlich", "wert", "bestaetigen", "bis", "seit")}}
        out = data.get("draussen")
        if cid in self.chats and isinstance(out, list):
            self._taken_out(cid, [n for n in out if isinstance(n, str) and NAME.fullmatch(n)])
        self._joins_seen = ""

    def _taken_out(self, cid, names):
        """Under the lock: these were taken out by somebody – they do not come back by a link alone. Who is in again is forgotten here."""
        chat = self.chats[cid]
        out = (set(chat.get("draussen") or []) | set(names)) - self._inside(cid) - {self.username}
        if out:
            chat["draussen"] = sorted(out)
        else:
            chat.pop("draussen", None)

    # ------------------------------------------------------------------------------------------ who wants in

    def joins(self, cid=None):
        """Who waits for my answer, the oldest first: [{"id", "chat", "name", "anzeige", "draussen": was taken out before, "eingang"}]"""
        return [j for j in self.profiles.get("beitritte") or [] if j["name"] not in self.blocked and cid in (None, j["chat"])]

    def _keep_joins(self):
        """After each fetch."""
        self._joined_by_link()
        links = self._links()
        if not links:
            return
        self._tell_links()
        for cid in [c for c, link in links.items() if c not in self.chats or self.chats[c].get("removed") or link["bis"] and link["bis"] <= time.time()]:
            self.drop_group_link(cid)
        if self._joining != self._joins_seen:
            self.load_joins()

    def load_joins(self):
        mark, found = self._joining, []
        for item in self.server.call("GET", "/v1/beitritte").get("bitten") or []:
            link, said = self._open_join(item)
            if not link:
                continue                         # rubbish, or for a link another device of mine is about to tell
            name, cid = self._name_here(said["name"]), link["chat"]
            if name in self.blocked or not self._holds(link) or name in self._inside(cid) or name == self.username \
                    or far(name) and not said.get("zustell"):          # nothing I could reach them with: it could never be accepted
                self._answer_join(item["id"])
                continue
            join = {**said, "id": item["id"], "chat": cid, "name": name, "ganz": said["name"], "eingang": item["eingang"], "draussen": name in (self.chats[cid].get("draussen") or [])}
            if link["bestaetigen"] or join["draussen"]:
                found.append(join)
                continue
            try:
                self._let_in(join)
            except NotThem:
                self._answer_join(item["id"])
            except LiChatError:
                found.append(join)               # the person sees it, and why when they try
        with self.lock:
            before = self.profiles.get("beitritte") or []
            self._joins_seen = mark
            if found != before:
                self.profiles["beitritte"] = found
                self.save()
                known = {j["id"] for j in before}
                self._aside += [{"chat": None, "beitritt": j["name"], "in": j["chat"]} for j in found if j["id"] not in known]
        return self.joins()

    def _open_join(self, item):
        """→ (my link, what is said), or (None, None)."""
        for link in list(self._links().values()):
            try:
                said = asked(json.loads(bytes(lichat_core.anfrage_oeffnen(unb64(link["privat"]), self.full_name(self.username), unb64(item["paket"])))))
            except (ValueError, KeyError, TypeError, RecursionError):
                continue
            address = said and said["name"].partition("@")[2]
            if said and hmac.compare_digest(said["wert"], link["wert"]) and (address == item["server"] != self.device.home if item["server"] else address in ("", self.device.home or "")):
                return link, said
        return None, None

    def _answer_join(self, request):
        try:
            self.server.call("DELETE", f"/v1/beitritte/{request}")
        except LiChatError as error:
            if error.status != 404:              # another device of mine was quicker
                raise

    def _let_in(self, join):
        """Is it them? Then in."""
        cid, name = join["chat"], join["name"]
        link = self._links().get(cid)
        if not link or not self._holds(link):
            raise LiChatError("Dein Link in diese Gruppe gilt nicht mehr.")
        known = name in self.contacts
        try:
            if far(name):
                short_, _, address = name.partition("@")
                self._add_far_contact({"name": short_, "adresse": address, "weiter": False, **{k: join.get(k) for k in ("fp", "konto", "zustell")}}, seen=False, source="zur Bitte")
            else:
                self.add_contact(name, join["fp"], seen=False, source="zur Bitte", konto=join.get("konto"))
            try:
                key = bytes(lichat_core.join_request_by(unb64(join["siegel"]), unb64(link["oeffentlich"]), unb64(link["wert"]), join["ganz"]))
            except ValueError:
                key = b""
            if key not in {bytes(k) for k in self.directory(name).values()} or key not in (self._allowed(name) or {key}):
                raise NotThem(NOT_THEM.format(name=self.display(name)))
        finally:
            if not known:                        # in a group with me, that does not make them my contact
                with self.lock:
                    self.contacts.pop(name, None)
                    self.save()
        with self.lock:
            names = self.profiles.setdefault("names", {})
            said = {"vorname": join["anzeige"], "nachname": ""} if join["anzeige"] and name not in names else None
            if said:                             # until they say it themselves; before they are in, so that the line says it too
                names[name] = said
        try:
            if name not in self._inside(cid):
                self.add(cid, [name])
        except BaseException:
            with self.lock:
                if said and names.get(name) is said:
                    names.pop(name)
            raise
        with self.lock:
            self._taken_out(cid, [])
            self.save()
        self._forget_join(join["id"])

    def _forget_join(self, request):
        self._answer_join(request)
        with self.lock:
            self.profiles["beitritte"] = [j for j in self.profiles.get("beitritte") or [] if j["id"] != request]
            self.save()

    def _join(self, request):
        found = next((j for j in self.profiles.get("beitritte") or [] if j["id"] == request), None)
        if not found:
            raise LiChatError("Diese Bitte ist schon beantwortet.")
        return found

    def accept_join(self, request):
        join = self._join(request)
        self._let_in(join)
        return join["chat"]

    def decline_join(self, request, block=False):
        """They hear nothing of it."""
        join = self._join(request)
        if block:
            self.block(join["name"])
        self._forget_join(request)

    # ------------------------------------------------------------------------------------------ I want in

    @property
    def joining(self):
        """Where I asked and have no answer yet: [{"id", "gruppe", "von", "seit"}]"""
        limit = time.time() - KEEP_ASKED_S
        return sorted(({"id": i, "gruppe": a["gruppe"], "von": a["von"], "seit": a["seit"]} for i, a in (self.profiles.get("beitreten") or {}).items()
                       if a["gesendet"] and a["seit"] > limit), key=lambda a: a["seit"])

    def look_at_link(self, text):
        """Before asking: {"gruppe", "von": the name here, "chat": I am in it already, "wartet": I asked already,
        "geprueft": the person it names is one whose code I have compared, and it names their keys}."""
        link = self.parse_link(text)
        if not link or link["art"] != "gruppe":
            raise LiChatError("Das ist kein Link in eine Gruppe, oder es fehlt ein Teil davon.")
        name = self._link_from(link)
        inside = next((c for c in self._open_chats() if short(c) == link["id"]), None)
        mine = (self.profiles.get("beitreten") or {}).get(link["id"])
        return {**link, "name": name, "chat": inside, "wartet": bool(mine and mine["gesendet"] and mine["key"] == link["key"]), "geprueft": self._names_a_checked(link, name)}

    def _names_a_checked(self, link, name):
        if not (self.contacts.get(name) or {}).get("verifiziert") or self.differs(name):
            return False
        known = self._known_list(name)
        if known and link.get("konto"):
            return known[0][:16].hex() == link["konto"]
        return self.fingerprint(sorted(self.known_keys(name))) == link["fp"]

    def waits_for(self, text):
        """Whether I asked by this link and have no answer yet. Asks nobody."""
        link = self.parse_link(text)
        mine = (self.profiles.get("beitreten") or {}).get(link["id"]) if link and link["art"] == "gruppe" else None
        return bool(mine and mine["gesendet"] and mine["key"] == link["key"] and mine["seit"] > time.time() - KEEP_ASKED_S)

    def _link_from(self, link):
        address = link["von"].partition("@")[2]
        same = address == self.device.home if address and self.device.home else link["server"] == self.info["server"].rstrip("/")
        if same:
            name = link["von"].partition("@")[0]
            if name == self.username:
                raise LiChatError("Das ist dein eigener Link.")
            return name
        if not address or not self.connected:
            raise LiChatError(WRONG_SERVER.format(server=link["server"].partition("://")[2]))
        self._ask_before(address)
        return self._name_here(link["von"])

    def ask_to_join(self, text):
        """→ the conversation, if I am in it already, else None: the answer, if any, is that I am in it."""
        link = self.look_at_link(text)
        if link["chat"]:
            return link["chat"]
        name = link["name"]
        if far(name):                            # they write to me, I to them
            if not link.get("zustell"):
                raise LiChatError(THEIR_OLD_SERVER.format(name=name))
            known, short_, address = name in self.contacts, *name.split("@")
            self._add_far_contact({"name": short_, "adresse": address, "weiter": False, **{k: link.get(k) for k in ("fp", "konto", "zustell")}}, seen=False, source="zum Link")
            if not known:
                with self.lock:
                    self.contacts.pop(name, None)
        with self.lock:                          # kept first: sent again it has to be the same one
            waiting = self.profiles.setdefault("beitreten", {})
            before = waiting.get(link["id"])
            if not before or before["key"] != link["key"] or before["seit"] < time.time() - KEEP_ASKED_S:
                before = waiting[link["id"]] = {"gruppe": link["gruppe"], "von": name, "key": link["key"], "zu": secrets.token_hex(8), "seit": int(time.time()), "gesendet": False}
            self.save()
        own, me = self.profiles.get("name") or {}, self.parse_link(self.contact_link())
        whole = self.full_name(self.username)
        said = {"t": "beitritt", "wert": link["wert"], "name": whole, "anzeige": one_line(f"{own.get('vorname', '')} {own.get('nachname', '')}".replace("@", " "), SHOWN),
                **{k: me[k] for k in ("fp", "konto", "zustell") if me.get(k)},
                "siegel": b64(bytes(self.device.join_request(unb64(link["key"]), unb64(link["wert"]), whole)))}
        packet = b64(bytes(lichat_core.anfrage_verschliessen(unb64(link["key"]), link["von"], json.dumps(said, ensure_ascii=False, separators=(",", ":")).encode())))
        try:
            self.server.call("POST", "/v1/fern/beitritt" if far(name) else "/v1/beitritte/an", {"name": name, "paket": packet, "zu": before["zu"]})
        except LiChatError as error:
            if error.status in (404, 405):
                raise LiChatError(THEIR_OLD_SERVER.format(name=name) if far(name) else OLD_SERVER, status=404) from None
            raise
        with self.lock:
            before["gesendet"] = True
            self.save()
        return None

    def forget_joining(self, which):
        """No longer shown as waiting. Whoever has the request already may still let me in."""
        with self.lock:
            (self.profiles.get("beitreten") or {}).pop(which, None)
            self.save()

    def _joined_by_link(self):
        waiting = self.profiles.get("beitreten")
        if waiting:
            limit, inside = time.time() - KEEP_ASKED_S, {short(c) for c in self._open_chats()}
            gone = [i for i, a in waiting.items() if i in inside or a["seit"] < limit]
            if gone:
                with self.lock:
                    for i in gone:
                        waiting.pop(i, None)
                    self.save()
