"""Names with their server's address, „erika@example.org“ (8cfc426b, docs/SERVERVERBUND.md) – what the app does with them. A part
of Account (account.py); the twin of Adressen.kt.

People of my own server stay „erika“ to the app everywhere; only the core knows both forms (lib.rs, shown). Here:
  * the address is learned from my server once and kept for good (_learn_address). A server without one: everything as before.
  * a LiChat from before would take „erika@…“ for somebody new. So each device says that it knows addresses: in its new key packages
    (signed, core), and in the conversations it is in already ({"t": "adressen", "adresse": …}, _tell_address).
  * where all of them do, each device takes its whole address (_take_addresses) – nobody sees a line about it.
  * from then on nobody comes in with an older LiChat (_fits).
"""

import hashlib
import re
import time
import urllib.parse

from .account import LiChatError, b64, lichat_core, refused      # account.py has them ready when it imports this
from .aufholen import NotYet

ASK_S = 24 * 3600      # how often my server is asked for its address
AT_ONCE = 5            # conversations changed over after one fetch, then a pause: the server counts what a device sends
PAUSE_S = 60
LATER_S = 3600         # a conversation where it did not work
OLDER = "{name} hat noch eine ältere Version von LiChat und kann erst nach einem Update in dieses Gespräch."
MOVED = "Dein LiChat-Server nennt jetzt die Adresse {new}. Dein Name bleibt {name}."
ELSEWHERE = "„{name}“ ist auf einem anderen LiChat-Server. Dorthin kann LiChat noch nicht schreiben."


class OlderLiChat(LiChatError):
    """Somebody's LiChat is too old for a conversation with addresses."""


class Addresses:
    def full_name(self, username):
        """What the person is called everywhere: „erika@example.org“ – the short name as long as my server has no address."""
        home = self.device.home
        return f"{username}@{home}" if username and home and "@" not in username else username

    def _name_here(self, typed):
        """A typed name as this server knows it: „erika“, also for „@erika@example.org“."""
        name = str(typed).strip().lower()
        home = self.device.home
        if home and "@" in name.lstrip("@"):
            short, _, address = name.lstrip("@").partition("@")
            if address != home:
                if self.connected and re.fullmatch(r"[a-z0-9._-]+", short) and re.fullmatch(r"[a-z0-9.-]{3,253}", address):
                    return f"{short}@{address}"          # needs their contact code (fern.py)
                raise LiChatError(ELSEWHERE.format(name=name))
            return short
        return name

    def _keep_addresses(self):
        """After each fetch."""
        self._learn_address()
        if self.device.home:
            self._tell_address()
            self._take_addresses()

    def _own_knows(self, key):
        """Another device of mine knows addresses – seen in my devices' own group, whatever its first key package said."""
        group = self.own_group_id()
        with self.lock:
            try:
                return bool(group) and bytes(key) in {bytes(k) for k in self.device.knowing_addresses(bytes.fromhex(group))}
            except ValueError:               # not in it (yet)
                return False

    def _first_address(self):
        """Right after signing in. Not reached: with the first fetch."""
        try:
            self._learn_address()
        except (LiChatError, ValueError, OSError):
            pass

    def _ask_before(self, address):
        """A contact from [address]: right after the start my server may not have said yet whether it is connected with others – so
        it is asked first. Raises without a connection."""
        if address and not (self.device.home and (address == self.device.home or self.connected)):
            self._address_asked = 0
            self._learn_address()

    def _learn_address(self):
        if time.time() - self._address_asked > ASK_S:
            try:
                about = self.server.call("GET", "/v1/server")
                address, others, status = about.get("adresse"), about.get("verbund") == 1, about.get("status") == 1
                fediverse = about.get("fediverse") == 1
            except LiChatError as error:
                if not refused(error):
                    raise
                address, others, status, fediverse = None, False, False, False                 # an older server
            if not isinstance(address, str) or not re.fullmatch(r"[a-z0-9.-]{3,253}", address):
                address = None
            self._address_asked = time.time()
            home = self.device.home
            with self.lock:
                if others != bool(self.profiles.get("verbund")):
                    self.profiles["verbund"] = others
                    self.save()
                if status != bool(self.profiles.get("status_server")):
                    self.profiles["status_server"] = status
                    self.save()
                if fediverse != bool(self.profiles.get("fedi_server")):
                    self.profiles["fedi_server"] = fediverse
                    self.save()
                if address and not home:
                    self.device.set_home(address)      # ValueError: not an address
                    self.save()
                elif address and address != home and self.profiles.get("adresse_fremd") != address:
                    self.profiles["adresse_fremd"] = address
                    self.save()
                    self._aside.append({"chat": None, "problem": MOVED.format(new=address, name=self.full_name(self.username))})
        from .account import ABLE, SUPPLY
        if self.device.home and self.profiles.get("adresse_vorrat") != self.device.home or self.profiles.get("vorrat_kann") != ABLE:
            # The supply on the server does not say yet that this device knows addresses, or roles.
            with self.lock:
                packages, reserve = self.device.key_packages(SUPPLY), self.device.last_resort_key_package()
                self.save()
            self.server.call("POST", "/v1/key-packages", {"key_packages": [b64(p) for p in packages], "ersetzen": True})
            self.server.call("PUT", "/v1/key-packages/last-resort", {"key_package": b64(reserve)})
            with self.lock:
                if self.device.home:
                    self.profiles["adresse_vorrat"] = self.device.home
                self.profiles["vorrat_kann"] = ABLE
                self.save()
        if self.connected:
            self._keep_whole_supply()          # before I say that I know addresses: then my other devices take me in (_heard_address)

    # ------------------------------------------------------------------------------------------ who knows addresses

    def _heard_address(self, sender, key, data):
        """A device in a conversation says it for itself."""
        address = data.get("adresse")
        if key and isinstance(address, str) and len(address) <= 253:
            said = self.profiles.setdefault("adressen", {})
            if sender == self.username and said.get(b64(key)) != address:       # another device of mine, up to date now: it may come in
                self._older_own.clear()
                self._own_tried = 0
            said[b64(key)] = address

    def _short_ones(self, cid):
        """(devices that still have the short name in this conversation, those of them that do not know addresses as far as I know)"""
        conversation = bytes.fromhex(cid)
        short = {bytes(k) for k in self.device.without_address(conversation)}
        said = self.profiles.get("adressen") or {}
        known = {bytes(k) for k in self.device.knowing_addresses(conversation)} | {bytes(self.device.identity_key())}
        return short, {k for k in short - known if said.get(b64(k)) != self.device.home}

    def _open_chats(self):
        return [cid for cid, chat in self.visible_chats().items() if not chat.get("removed") and cid in self._groups() and not self.held(cid)]

    def _tell_address(self):
        """Once in each conversation from before, and again when somebody came in. Where my key package said it already: nothing."""
        me = bytes(self.device.identity_key())
        # In my devices' own group, too: there one of mine is heard that is not in the other conversations yet.
        own = self.own_group_id()
        for cid in self._open_chats() + ([own] if own in self._groups() else []):
            conversation = bytes.fromhex(cid)
            others = sorted(k for _, k in ((u, bytes(k)) for u, k in self.device.identities(conversation)) if k != me)
            if not others or me in {bytes(k) for k in self.device.knowing_addresses(conversation)}:
                continue
            mark = hashlib.sha256(b"".join(others)).hexdigest()[:16]
            if self.chats[cid].get("adresse_gesagt") != mark:
                try:
                    self._group_message(cid, {"t": "adressen", "adresse": self.device.home})
                except NotYet:
                    continue
                with self.lock:
                    self.chats[cid]["adresse_gesagt"] = mark
                    self.save()

    def _take_addresses(self):
        """My whole address, in every conversation whose devices all know what that is."""
        if time.time() - self._addresses_taken < PAUSE_S:
            return
        me, done = bytes(self.device.identity_key()), 0

        for cid in self._open_chats():
            def plan(cid=cid):
                short, older = self._short_ones(cid)
                if me not in short or older:
                    return None
                return {"commit": self.device.take_address(bytes.fromhex(cid)), "rest": self.targets(cid), "roster": {**self.chats[cid]["roster"]}}
            with self.lock:
                short, older = self._short_ones(cid)
            if me not in short or older or not self.chats[cid]["roster"] or time.time() - self._address_later.get(cid, 0) < LATER_S:
                continue
            try:
                done += self._change(cid, plan)
            except LiChatError:
                self._address_later[cid] = time.time()
            if done >= AT_ONCE:
                self._addresses_taken = time.time()
                return

    def _fits(self, cid, newcomers):
        """[newcomers]: (person, key package) about to come in. Where somebody has the whole address already, an older LiChat would take
        them for strangers – it stays out. Asked under the lock, right before the change."""
        conversation = bytes.fromhex(cid)
        if self.roles(cid):
            for person, package in newcomers:
                if not self.device.key_package_knows_roles(package):
                    raise OlderLiChat(OLDER.format(name="Dein anderes Gerät" if person == self.username else self.display(person)))
        if len(self.device.without_address(conversation)) == len(self.device.identities(conversation)):
            return
        said = self.profiles.get("adressen") or {}
        for person, package in newcomers:
            if not lichat_core.Device.key_package_knows_addresses(package) \
                    and said.get(b64(bytes(lichat_core.Device.key_package_owner(package)[1]))) != self.device.home:
                raise OlderLiChat(OLDER.format(name="Dein anderes Gerät" if person == self.username else self.display(person)))

    def _address_in_link(self, username):
        """For a contact's link: an older LiChat passes over it."""
        full = self.full_name(username)
        return f"&adresse={urllib.parse.quote(full.partition('@')[2], safe='')}" if "@" in full else ""
