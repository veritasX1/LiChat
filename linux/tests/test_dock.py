"""Karte 8db81f59 without a window: the dock number is the unread messages of the listed chats, and a chat's
notification goes once it is read (also on another device). Invented chats only; the D-Bus signal goes to a probe.

    python3 tests/test_dock.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lichat import app as app_module  # noqa: E402


class Konto:
    def __init__(self):
        self.chats = {"a": 2, "b": 0, "intern": 3}

    def unread(self, cid):
        return self.chats[cid]

    def filtered(self, _which):
        return ["a", "b"]          # the own devices' group is never in the list


class Bus:
    def __init__(self):
        self.sent = []

    def emit_signal(self, dest, path, iface, member, params):
        assert (iface, member) == ("com.canonical.Unity.LauncherEntry", "Update")
        self.sent.append(params.unpack())


class Programm:
    def __init__(self):
        self.bus, self.withdrawn = Bus(), []

    def get_application_id(self):
        return app_module.APP_ID

    def get_dbus_connection(self):
        return self.bus

    def withdraw_notification(self, note_id):
        self.withdrawn.append(note_id)


class Fenster:
    update_dock = app_module.Window.update_dock

    def __init__(self):
        self.account, self.programm = Konto(), Programm()
        self.notified, self.dock_count = None, None

    def get_application(self):
        return self.programm


def main():
    w = Fenster()
    w.update_dock()
    uri = "application://io.github.veritasx1.LiChat.desktop"
    assert w.programm.bus.sent == [(uri, {"count": 2, "count-visible": True})], w.programm.bus.sent
    assert w.programm.withdrawn == ["lichat-b", "lichat-anruf-b"]           # after a start: every read chat's notification goes once
    assert w.notified == {"a", "intern"}
    w.update_dock()
    assert len(w.programm.bus.sent) == 1                  # unchanged: nothing sent
    w.account.chats["a"] = 0                              # read on the phone
    w.update_dock()
    assert w.programm.withdrawn == ["lichat-b", "lichat-anruf-b", "lichat-a", "lichat-anruf-a"]
    assert w.programm.bus.sent[-1] == (uri, {"count": 0, "count-visible": False})
    w.programm.get_application_id = lambda: app_module.APP_ID + ".Test"
    w.account.chats["a"] = 5
    w.update_dock()
    assert len(w.programm.bus.sent) == 2                  # a test or second LiChat never touches the real dock
    print("1/1 Tests grün")


if __name__ == "__main__":
    main()
