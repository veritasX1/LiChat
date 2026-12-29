#!/usr/bin/env python3
"""Writes shared/ungelesen/faelle.json (84732f1b): how many messages of a conversation are unread, on Ubuntu and Android the same. Look at every
difference before it is checked in."""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "linux"), str(ROOT / "server")]
from lichat.account import Account  # noqa: E402

ABOUT = ("Ungelesen in einem Gespräch, ich bin „erika“. gespraech: wie es im Konto liegt. ungelesen und erste (Kennung der ersten ungelesenen oder null) werden daran gezählt. "
         "Fehlt gelesen_mid, ist noch nichts gelesen, außer bis gelesen_hier (nur auf diesem Gerät, wird nie verschickt). schritte, der Reihe nach: "
         "„vorhanden“: einmalig beim ersten Start mit dieser Fassung (Merker „lesemarken“ im Profil, geht nicht an andere Geräte) und bei eingespieltem Verlauf: Ohne beide Marken wird "
         "gelesen_hier auf die letzte Nachricht mit Kennung gesetzt, sonst auf „“. „marke“: gelesen_mid kommt von einem anderen eigenen Gerät; steht sie hier vor der jetzigen, gilt sie nicht. "
         "„neu“: Diese Nachricht kommt an.")


def message(mid, who="max", **more):
    return {"from": who, "text": mid, "mid": mid, **more}


THREE = [message("a"), message("b"), message("c")]
CASES = [
    ("neues Gespräch, nie geöffnet", {"messages": THREE}, []),
    ("neues Gespräch, von mir begonnen", {"messages": [message("a", "erika"), message("b")]}, []),
    ("gelesen bis b", {"messages": THREE, "gelesen_mid": "b"}, []),
    ("von Hand als ungelesen", {"messages": THREE, "gelesen_mid": "c", "ungelesen": True}, []),
    ("gelöschte, eigene und Systemzeilen zählen nicht", {"messages": [message("a"), message("b", geloescht=1), message("c", "erika"), message("d", "", system=True), message("e")], "gelesen_mid": "a"}, []),
    ("ein verpasster Anruf zählt", {"messages": [message("a"), message("b", system=True, anruf={"id": "b", "art": "ton", "stand": "offen"})], "gelesen_mid": "a"}, []),
    ("Gruppe meiner Geräte", {"messages": THREE, "intern": True}, []),
    ("Rundruf", {"messages": THREE, "removed": "rundruf"}, []),
    ("vor dieser Fassung nie geöffnet", {"messages": THREE}, ["vorhanden", ("neu", message("d"))]),
    ("vor dieser Fassung leer", {"messages": []}, ["vorhanden", ("neu", message("a"))]),
    ("schon eine Marke: bleibt", {"messages": THREE, "gelesen_mid": "a"}, ["vorhanden"]),
    ("eingespielt, dann sagt das andere Gerät, bis wohin", {"messages": THREE}, ["vorhanden", ("marke", "c"), ("neu", message("d"))]),
    ("ältere Marke kommt spät", {"messages": THREE, "gelesen_mid": "c"}, [("marke", "a")]),
    ("neuere Marke", {"messages": THREE, "gelesen_mid": "a"}, [("marke", "c")]),
    ("Marke auf eine Nachricht, die es hier nicht gibt", {"messages": THREE, "gelesen_mid": "a"}, [("marke", "x"), ("neu", message("d"))]),
    ("und danach eine ältere", {"messages": THREE, "gelesen_mid": "a"}, [("marke", "x"), ("marke", "b")]),
]


class Erika(Account):
    def __init__(self, chat):
        self.chats = {"c": chat}

    username = "erika"

    def step(self, what):
        chat = self.chats["c"]
        if what == "vorhanden":
            self._read_so_far(chat, chat["messages"])
        elif what[0] == "neu":
            chat["messages"].append(what[1])
        elif not self._older_marker(chat, what[1]):
            chat["gelesen_mid"] = what[1]
            chat.pop("gelesen_hier", None)
            self._read_index(chat)


def made():
    out = []
    for about, chat, steps in CASES:
        erika = Erika(copy.deepcopy(chat))
        look = lambda: {"ungelesen": erika.unread("c"), "erste": erika.first_unread("c")}
        case = {"was": about, "gespraech": chat, **look(), "schritte": []}
        for step in steps:
            erika.step(step)
            case["schritte"].append({"schritt": step if isinstance(step, str) else step[0], **({} if isinstance(step, str) else {"wert": step[1]}), **look()})
        out.append(case)
    return {"hinweis": ABOUT, "faelle": out}


if __name__ == "__main__":
    (ROOT / "shared/ungelesen").mkdir(exist_ok=True)
    found = made()
    (ROOT / "shared/ungelesen/faelle.json").write_text('{"hinweis": ' + json.dumps(found["hinweis"], ensure_ascii=False) + ',\n "faelle": [\n  ' +
                                                       ",\n  ".join(json.dumps(c, ensure_ascii=False) for c in found["faelle"]) + "]}\n", encoding="utf-8")
