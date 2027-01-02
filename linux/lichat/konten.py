"""One window, two nets: the LiChat account and one's own Mastodon account (3f187e40). The window asks Together; what belongs to Mastodon – every
conversation and person whose id begins with „masto:“ – goes to masto.py, everything else to Account. Neither knows the other, and nothing goes over."""

import os
from collections.abc import Mapping
from pathlib import Path

from .account import Account, LiChatError, lichat_core

PREFIX = "masto:"
NOBODY = "ohne-konto"
NEEDS_LICHAT = "Dafür brauchst du einen LiChat-Account."
NOT_THERE = "Das gibt es nur in LiChat, nicht im Fediverse."


def is_masto(cid):
    return isinstance(cid, str) and cid.startswith(PREFIX)


class _Nowhere:
    url = token = ""

    def call(self, *_args, **_how):
        raise LiChatError(NEEDS_LICHAT)
    raw = call


class Alone(Account):
    """No LiChat account: an empty one that never touches the disk or a server, so that the window works with Mastodon alone."""
    sound_on = typing_indicator = status_shown = connected = fedi_possible = False

    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.info, self.key = {"server": "", "username": NOBODY, "device": ""}, os.urandom(32)
        self.device, self.chats, self.profiles, self.server = lichat_core.Device(NOBODY), {}, {"me": None, "people": {}}, _Nowhere()
        self._fresh()

    def _reload_if_changed(self):
        pass

    def save(self):
        pass

    def fetch(self, wait=0):
        return []


class Me(str):
    """Who I am, in both nets: what I wrote is „from“ one of two ids. The ids of the two never look alike."""

    def __new__(cls, lichat, masto):
        me = super().__new__(cls, lichat)
        me.masto = masto
        return me

    def __eq__(self, other):
        return str.__eq__(self, other) is True or other == self.masto

    def __ne__(self, other):
        return not self == other
    __hash__ = str.__hash__


class _Both(Mapping):
    """The conversations of both. Looked up, never written to."""

    def __init__(self, one, other):
        self.parts = one, other

    def __getitem__(self, cid):
        return self.parts[is_masto(cid)][cid]

    def __iter__(self):
        for part in self.parts:
            yield from list(part)

    def __len__(self):
        return sum(map(len, self.parts))


class _Locks:
    """Always LiChat's first: nobody who holds Mastodon's waits for LiChat's."""

    def __init__(self, *locks):
        self.locks = locks

    def __enter__(self):
        for lock in self.locks:
            lock.__enter__()
        return self

    def __exit__(self, *_):
        for lock in reversed(self.locks):
            lock.__exit__(None, None, None)
        return False


class Side:
    """Mastodon under the names the window knows from Account. What there is only in LiChat is refused, or is simply not there."""

    def __init__(self, masto):
        self.masto = masto
        for name in ("title", "display", "unread", "first_unread", "unread_mids", "draft", "set_draft", "draft_reply", "set_draft_reply", "has_draft", "mute", "pin", "mark_unread", "archive", "archived", "quiet", "tone", "set_tone",
                     "delete_chat", "delete_message", "members", "find_message", "edit", "unsend", "mark_read", "draft_photos", "set_draft_photos"):
            setattr(self, name, getattr(masto, name))
        self.full_name, self.fedi_can_write, self.fedi_accept, self.fedi_decline, self.fedi_retry = masto.display, masto.can_write, masto.accept, masto.decline, masto.retry

    def fedi_send(self, cid, text, changed=None, begun=None, reply_to=None, pictures=()):
        return self.masto.send(cid, text, reply_to, changed, pictures)

    def tick(self, _cid, message):
        return message.get("status", "gesendet"), message.get("status_um", message["at"])

    def is_fedi(self, _cid):
        return True

    def _nothing(self, *_args, **_how):
        return None
    picture = group_picture = draft_quote = set_draft_quote = question = person_of = pinned_message = typing = deleted_words = _nothing
    has_contact_picture = receipts_for = sound_possible = sound_too_many = can_forward = can_edit = can_unsend = can_end_poll = known = vanish_after = _nothing

    def typing_now(self, _cid):
        return []

    def still_here(self, _cid, _mid):
        return ()                          # there it is changed only once the provider has it

    def hint_now(self, _cid):
        return None

    def __getattr__(self, name):
        def refuse(*_args, **_how):
            raise LiChatError(NOT_THERE)
        return refuse


class Together:
    def __init__(self, lichat, masto):
        self.__dict__.update(lichat=lichat, masto=masto, side=Side(masto), alone=isinstance(lichat, Alone))
        self.__dict__.update(username=Me(lichat.username, masto.username), lock=_Locks(lichat.lock, masto.lock))

    def __getattr__(self, name):
        there = getattr(self.lichat, name)
        if not callable(there):
            return there

        def call(*args, **how):
            return getattr(self.side if args and is_masto(args[0]) else self.lichat, name)(*args, **how)
        return call

    def __setattr__(self, name, value):
        setattr(self.lichat, name, value)

    @property
    def chats(self):
        return _Both(self.lichat.chats, self.masto.chats)

    def visible_chats(self):
        return {**self.lichat.visible_chats(), **self.masto.visible_chats()}

    def pinned(self):
        chats = self.chats
        return sorted(self.lichat.pinned() + self.masto.pinned(), key=lambda c: chats[c]["angeheftet"])

    def filtered(self, which="alle"):
        there = [c for c in self.masto.visible_chats() if self.masto.archived(c) == (which == "archiviert")]
        return self.lichat.filtered(which) + ([] if which in ("unbekannt", "geloescht") else [c for c in there if which != "ungelesen" or self.masto.unread(c)])

    # The Fediverse of the window: with an own Mastodon account new conversations there go through it, the ones of the bridge stay where they are.

    def fedi_ready(self):
        return not self.masto.signed_out or self.lichat.fedi_ready()

    @property
    def fedi_requests(self):
        return self.masto.requests + (self.lichat.fedi_requests if self.lichat.fedi_ready() else [])

    def through_masto(self):
        return not self.masto.signed_out

    def fedi_search(self, typed):
        return self.masto.search(typed) if self.through_masto() else self.lichat.fedi_search(typed)

    def fedi_start(self, person):
        return self.masto.start([person]) if "id" in person else self.lichat.fedi_start(person)


def together(lichat, masto, folder):
    """What the window works with: the LiChat account as it is while there is no other."""
    return lichat if masto is None else Together(lichat or Alone(folder), masto)
