"""Who may change a group (34cf8ab6, docs/GRUPPEN.md): administrators, what everybody may do beside them, and leaving – a part of
Account (account.py); the twin of Rollen.kt.

The roles are in the group itself, and every device checks every change against them (core, rollen.rs). Here:
  * a group has none until somebody in it says who administers it; then everybody may do everything, as before.
  * all devices in it have to know roles. Each renews its leaf once per group to say so (_renew_leaves), and its supply of key
    packages (adressen.py). Where there are roles, nobody comes in with an older LiChat (_fits).
  * name and picture are messages, not changes of the group: whoever may not do that is passed over by the one who reads it.
  * leaving: first the office, to somebody else if nobody has it then; after it a signed goodbye, with which anybody may take me out.
"""

import time

from .account import LiChatError, b64, unb64

ABLE = 1                       # what this version's key packages say: 1 = it knows roles
AT_ONCE, PAUSE_S, LATER_S = 5, 60, 3600
ONLY_ADMINS = "Das dürfen in dieser Gruppe nur die Verwalter"
OLDER_ONES = "{names} hat noch eine ältere Version von LiChat. Verwalter gibt es hier erst nach dem Update."
OLDER_MANY = "{names} haben noch eine ältere Version von LiChat. Verwalter gibt es hier erst nach dem Update."


def and_(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " und " + names[-1]


class Roles:
    # ------------------------------------------------------------------------------------------ what holds

    def roles(self, cid):
        """{"verwalter": [names], "hinzufuegen": may everybody add, "benennen": may everybody change name and picture}, or None:
        everybody may do everything."""
        with self.lock:
            if cid not in self._groups():
                return None
            found = self.device.roles(bytes.fromhex(cid))
        return found and {"verwalter": sorted(found[0]), "hinzufuegen": found[1], "benennen": found[2]}

    def may(self, cid, what, who=None):
        """[what]: „hinzufuegen“, „benennen“, „verwalten“ (take people out, change the roles). [who]: me, if nobody is named."""
        roles = self.roles(cid)
        return roles is None or (who or self.username) in roles["verwalter"] or roles.get(what) is True

    def _must(self, cid, what):
        if not self.may(cid, what):
            raise LiChatError(ONLY_ADMINS)

    def too_old_for_roles(self, cid):
        """Whose LiChat (one device is enough) does not know roles yet."""
        with self.lock:
            if cid not in self._groups():
                return []
            conversation = bytes.fromhex(cid)
            knowing = {bytes(k) for k in self.device.knowing_roles(conversation)}
            return sorted({name for name, key in self.device.identities(conversation) if bytes(key) not in knowing})

    # ------------------------------------------------------------------------------------------ changing them

    def set_roles(self, cid, admins=None, everybody_adds=None, everybody_names=None):
        """What is not named stays. The first time: I am an administrator, everybody may add and change the name as before."""
        old = self.too_old_for_roles(cid)
        if old:
            names = ["Dein anderes Gerät" if n == self.username else self.display(n) for n in old]
            raise LiChatError((OLDER_ONES if len(names) == 1 else OLDER_MANY).format(names=and_(names)))

        def plan():
            before = self.roles(cid)
            now = before or {"verwalter": [self.username], "hinzufuegen": True, "benennen": True}
            after = {"verwalter": sorted(set(now["verwalter"] if admins is None else admins) & set(self.members(cid))),
                     "hinzufuegen": now["hinzufuegen"] if everybody_adds is None else bool(everybody_adds),
                     "benennen": now["benennen"] if everybody_names is None else bool(everybody_names)}
            if after == before:
                return None
            if not after["verwalter"]:
                raise LiChatError("Eine Gruppe mit Verwaltern braucht mindestens einen. Mach zuerst jemand anderen zum Verwalter")
            return self._role_plan(cid, before, after)
        self._change(cid, plan)

    def make_admin(self, cid, name):
        self.set_roles(cid, sorted({*(self.roles(cid) or {"verwalter": [self.username]})["verwalter"], name}))

    def no_admin(self, cid, name):
        self.set_roles(cid, sorted(set((self.roles(cid) or {"verwalter": []})["verwalter"]) - {name}))

    def end_roles(self, cid):
        """Everybody may do everything again."""
        def plan():
            before = self.roles(cid)
            return before and self._role_plan(cid, before, None)
        self._change(cid, plan)

    def _role_plan(self, cid, before, after):
        conversation = bytes.fromhex(cid)
        commit = self.device.set_roles(conversation, after["verwalter"], after["hinzufuegen"], after["benennen"]) if after else self.device.end_roles(conversation)
        return {"commit": commit, "rest": self.targets(cid), "roster": {**self.chats[cid]["roster"]},
                "zeilen": self._role_lines(self.username, before, after, set(self.members(cid)))}

    def _role_lines(self, by, before, after, here):
        """What everybody reads about it. Who came or went has lines of their own."""
        me, who = by == self.username, self.display(by)
        has = "Du hast" if me else f"{who} hat"
        if after == before:
            return []
        if after is None:
            return [f"{has} die Verwalter abgeschafft. Hier dürfen wieder alle alles ändern."]
        lines, was = [], before or {"verwalter": [], "hinzufuegen": True, "benennen": True}
        changed = "das hast du geändert" if me else f"das hat {who} geändert"
        for name in sorted(set(after["verwalter"]) - set(was["verwalter"]), key=lambda n: (n != by, n)):
            lines.append((("Du verwaltest" if me else f"{who} verwaltet") + " diese Gruppe jetzt.") if name == by
                         else f"{has} {'dich' if name == self.username else self.display(name)} zum Verwalter gemacht.")
        for name in sorted((set(was["verwalter"]) - set(after["verwalter"])) & here):
            lines.append((("Du verwaltest" if me else f"{who} verwaltet") + " diese Gruppe nicht mehr.") if name == by
                         else f"{'Du bist' if name == self.username else f'{self.display(name)} ist'} nicht mehr Verwalter, {changed}.")
        for what, text in (("hinzufuegen", "Personen hinzufügen"), ("benennen", "Name und Bild der Gruppe ändern")):
            if after[what] != was[what]:
                lines.append(f"{text} dürfen jetzt {'alle' if after[what] else 'nur noch die Verwalter'}.")
        return lines

    def _unsay_office(self, cid, by):
        """Under the lock: [by] leaves – that they gave up the office for it goes without saying."""
        messages = self.chats[cid]["messages"]
        said = ("Du verwaltest" if by == self.username else f"{self.display(by)} verwaltet") + " diese Gruppe nicht mehr."
        if messages and messages[-1].get("system") and messages[-1].get("text") == said:
            messages.pop()

    def _said_about_roles(self, cid, received):
        """Under the lock, after a change of somebody else: the lines about it."""
        chat = self.chats[cid]
        after = self.roles(cid)
        if chat.get("removed") or cid not in self._groups() or after == received["rollen"]:
            return []
        lines = self._role_lines(received["sender"], received["rollen"], after, set(self.members(cid)))
        return [{"chat": cid, "system": self._system(chat, text)["text"]} for text in lines]

    # ------------------------------------------------------------------------------------------ leaving

    def _inside(self, cid):
        """Who is in the group, also when I have left it already (members() says only me then)."""
        return set(self.device.members(bytes.fromhex(cid))) if cid in self._groups() else set()

    def successor(self, cid):
        """Who gets the office if I leave now and name nobody – None: I have none, or am not the only one."""
        roles = self.roles(cid)
        if not roles or roles["verwalter"] != [self.username]:
            return None
        gone = set(self.chats[cid].get("gegangen") or [])
        return next((n for n in sorted(self._inside(cid)) if n != self.username and n not in gone), None)

    def _give_up_office(self, cid, successor=None):
        """Before the goodbye. In the order of the server: two who leave at once cannot leave a group without an administrator."""
        def plan():
            before = self.roles(cid)
            others = self._inside(cid) - {self.username}
            if not before or self.username not in before["verwalter"] or not others:
                return None
            left = set(before["verwalter"]) - {self.username}
            if not left or successor in others:
                left |= {successor if successor in others else self.successor(cid) or min(others)}
            return self._role_plan(cid, before, {**before, "verwalter": sorted(left)})
        return self._change(cid, plan, leaving=True)

    def _farewell(self, cid):
        """„I leave“ – with my signature under it where there are roles."""
        with self.lock:
            goodbye = self.device.goodbye(bytes.fromhex(cid)) if self.roles(cid) else None
        return {"t": "verlassen", **({"abschied": b64(goodbye)} if goodbye else {})}

    def _heard_farewell(self, cid, sender, said):
        """Under the lock."""
        try:
            goodbye = unb64(said) if isinstance(said, str) and len(said) < 1000 else b""
            if goodbye and self.device.goodbye_of(bytes.fromhex(cid), goodbye) == sender:
                self.chats[cid].setdefault("abschiede", {})[sender] = said
        except ValueError:
            pass

    def _take_out_left(self, cid, names):
        """In a group with roles: with their goodbye the first of those here does it, without one the first administrator."""
        chat, roles = self.chats[cid], self.roles(cid)
        whole = self._whole_name if self._is_far(cid) else str               # the same order for everybody
        for name in sorted(names):
            goodbye = (chat.get("abschiede") or {}).get(name)
            able = [n for n in chat["roster"] if goodbye or n in roles["verwalter"]]
            if min(able, key=whole, default=None) != self.username:
                continue
            left = self._devices_of(name)

            def plan(name=name, goodbye=goodbye, left=left):
                conversation = bytes.fromhex(cid)
                if name not in self.members(cid):
                    return None
                commit = self.device.take_out(conversation, unb64(goodbye)) if goodbye else self.device.remove_members(conversation, [name])
                return {"commit": commit, "roster": {u: d for u, d in self.chats[cid]["roster"].items() if u != name},
                        "rest": sorted(set(self.targets(cid)) | set(left))}
            try:
                self._change(cid, plan)
            except LiChatError:
                continue                     # the only administrator, on the way to hand over (_still_in_office), or no connection: later
            except ValueError:               # the goodbye is from before a change of theirs: an administrator does it
                with self.lock:
                    (chat.get("abschiede") or {}).pop(name, None)
                    self.save()

    def _still_in_office(self):
        """I have left, and was made an administrator at the same moment: on to somebody who is there."""
        for cid, chat in list(self.chats.items()):
            if chat.get("removed") != self.username or cid not in self._groups():
                continue
            roles, others = self.roles(cid), self._inside(cid) - {self.username}
            if not roles or self.username not in roles["verwalter"] or not others:
                continue
            roster = {}                  # not kept for a conversation I have left
            for name in others:
                keys = {bytes(k) for k in self.device.device_keys(bytes.fromhex(cid), name)}
                roster[name] = sorted(d for d, key in self.directory(name).items() if key in keys)
            with self.lock:
                chat["roster"] = {self.username: [self.device_id], **roster}
            if self._give_up_office(cid):
                self._group_message(cid, self._farewell(cid), leaving=True)

    # ------------------------------------------------------------------------------------------ after each fetch

    def _keep_roles(self):
        self._still_in_office()
        self._renew_leaves()

    def _renew_leaves(self):
        """Says in every group from before that this device knows roles – nobody sees a line about it."""
        if time.time() - self._leaves_renewed < PAUSE_S:
            return
        me, done = bytes(self.device.identity_key()), 0

        def lacking(cid):
            with self.lock:
                return me not in {bytes(k) for k in self.device.knowing_roles(bytes.fromhex(cid))}
        for cid in self._open_chats():
            if len(self.members(cid)) < 3 and not self.chats[cid].get("title") or not self.chats[cid]["roster"] \
                    or not lacking(cid) or time.time() - self._leaf_later.get(cid, 0) < LATER_S:
                continue

            def plan(cid=cid):
                return {"commit": self.device.renew_leaf(bytes.fromhex(cid)), "rest": self.targets(cid), "roster": {**self.chats[cid]["roster"]}} if lacking(cid) else None
            try:
                done += self._change(cid, plan)
            except LiChatError:
                self._leaf_later[cid] = time.time()
            if done >= AT_ONCE:
                self._leaves_renewed = time.time()
                return
