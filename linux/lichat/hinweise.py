"""What others get to see of names, addresses and ids (930e680d): the words, in shared/hinweise, the same file as on Android. Each is written there once; it stands
on the page „Was andere sehen“ and before the way is used for the first time. The windows for it: hinweise_view.py."""
import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def words():
    """Beside the program when installed, in shared/ when run from the sources."""
    for path in (HERE / "hinweise.json", HERE.parents[1] / "shared" / "hinweise" / "hinweise.json"):
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError("hinweise.json")


def line(id):
    return next(one for part in words()["abschnitte"] for one in part["zeilen"] if one["id"] == id)


def say(id, which="text", person=""):
    """One of the sentences of a line."""
    return line(id)[which].replace("{person}", person)


def text(id, name="", address=""):
    """What a line says on this computer; None: it is not there on Ubuntu. [name], [address]: of its Bluetooth, "" – not known."""
    one = line(id)
    said = one.get("text") or (one["ubuntu"] if name and address or "ubuntu_ohne" not in one else one["ubuntu_ohne"]) if "text" in one or "ubuntu" in one else None
    return said and said.replace("{name}", name).replace("{adresse}", address).replace("{nummer}", "")


def shown(id, name="", address=""):
    """The values a line shows. With other ones its switch is off again."""
    return f"{name}|{address}" if "bluetooth" in id else ""


def rings(person):
    return f"{say('anrufe', 'klingelt', person)} {say('anrufe', 'nur_dieser')}"
