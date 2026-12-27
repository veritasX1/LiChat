"""Polls (f076, 804a35ed): what makes one valid, how votes are kept and counted. Twin of Umfrage.kt, both are held to
shared/umfragen/faelle.json.

A poll is an ordinary text message with the field „umfrage“; its text is the readable version, so an older LiChat shows
something sensible. Votes are collected and only judged when counted: whoever got them in another order counts the same.
The end names the votes that count, as whoever asked saw them („stand“: time and choice per person). No clock decides, nobody can
vote afterwards under an old time, and whoever ends it cannot make up a vote: it counts only if that person really cast it.
"""

import re
import secrets
import unicodedata

QUESTION, ANSWER, ANSWERS = 200, 100, (2, 12)       # characters are code points


class PollError(ValueError):
    pass


def _whole(value):
    return type(value) is int


def _time(value):
    return _whole(value) and 0 <= value < 1 << 33       # as Account._when


# Listed here, not asked from the Unicode tables: those differ between Python and Android.
_INVISIBLE = ((0xAD, 0xAD), (0x34F, 0x34F), (0x61C, 0x61C), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E),
              (0x2060, 0x206F), (0x2800, 0x2800), (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF9, 0xFFFB), (0x1D173, 0x1D17A))
_JOINER = "\u200d"          # holds emoji like families together


def _invisible(c):
    return any(first <= ord(c) <= last for first, last in _INVISIBLE)


def _turns(c):
    """Turns the direction of what follows: an answer could read as another one."""
    return "\u202a" <= c <= "\u202e" or "\u2066" <= c <= "\u2069"


def _line(value, most):
    """One line of text without control characters, nothing blank around it, something to see in it."""
    return (isinstance(value, str) and 1 <= len(value) <= most and value == value.strip()
            and not any(unicodedata.category(c) == "Cc" or c in "\u2028\u2029" or _turns(c) for c in value)
            and any(not c.isspace() and not _invisible(c) for c in value))


def _looks(answer):
    """Two answers with the same of this look the same."""
    return unicodedata.normalize("NFC", "".join(c for c in answer if c == _JOINER or not _invisible(c)))


def _alike(answers):
    return len({_looks(a) for a in answers}) != len(answers)


def valid(poll):
    """The poll with nothing but its own fields, or None."""
    if not isinstance(poll, dict):
        return None
    question, answers, several = poll.get("frage"), poll.get("antworten"), poll.get("mehrfach")
    if not _line(question, QUESTION) or type(several) is not bool or not isinstance(answers, list):
        return None
    if not ANSWERS[0] <= len(answers) <= ANSWERS[1] or not all(_line(a, ANSWER) for a in answers) or _alike(answers):
        return None
    return {"frage": question, "antworten": list(answers), "mehrfach": several}


def readable(poll):
    return "\n".join([f"Umfrage: {poll['frage']}", *(f"• {a}" for a in poll["antworten"])])


def short(poll):
    return f"Umfrage: {poll['frage']}"


def received(poll, text):
    """What came in with a text message: only a poll if everybody reads the same question in its text."""
    poll = valid(poll)
    return poll if poll and readable(poll) == text else None


def made(question, answers, several):
    """A new one from what was typed; PollError says what is missing."""
    question, answers = question.strip(), [a.strip() for a in answers if a.strip()]
    if not question:
        raise PollError("Die Umfrage braucht eine Frage")
    if len(answers) < ANSWERS[0]:
        raise PollError("Eine Umfrage braucht mindestens zwei Antworten")
    if len(answers) > ANSWERS[1]:
        raise PollError(f"Mehr als {ANSWERS[1]} Antworten gehen nicht")
    if _alike(answers):
        raise PollError("Zwei Antworten sind gleich")
    if len(question) > QUESTION:
        raise PollError(f"Die Frage ist zu lang, höchstens {QUESTION} Zeichen")
    if any(len(a) > ANSWER for a in answers):
        raise PollError(f"Eine Antwort ist zu lang, höchstens {ANSWER} Zeichen")
    poll = valid({"frage": question, "antworten": answers, "mehrfach": bool(several)})
    if poll is None:
        raise PollError("In der Frage oder einer Antwort steht ein Zeichen, das hier nicht geht")
    return poll


# ---------------------------------------------------------------------------------------------- votes, on the message

def _choice(poll, choice):
    if not isinstance(choice, list) or not all(_whole(n) and 0 <= n < len(poll["antworten"]) for n in choice):
        return None
    if len(set(choice)) != len(choice) or len(choice) > 1 and not poll["mehrfach"]:
        return None
    return sorted(choice)


def take_vote(message, sender, data):
    """A vote of [sender] on this message; True if something new is kept."""
    poll = message.get("umfrage")
    choice = _choice(poll, data.get("wahl")) if poll else None
    if choice is None or not _time(data.get("at")):
        return False
    before = message.get("stimmen", {}).get(sender, [])
    vote = {"at": data["at"], "wahl": choice}
    if vote in before:
        return False
    # All are kept: with a limit it would depend on the order whether the one the end names is still there.
    message.setdefault("stimmen", {})[sender] = sorted([*before, vote], key=lambda v: (v["at"], v["wahl"]))
    return True


def _stand(poll, stand):
    """{name: {"at", "wahl"}}, or None if anything in it is wrong."""
    if not isinstance(stand, dict):
        return None
    found = {}
    for name, vote in stand.items():
        choice = _choice(poll, vote.get("wahl")) if isinstance(vote, dict) else None
        if not choice or not _time(vote.get("at")):
            return None
        found[name] = {"at": vote["at"], "wahl": choice}
    return found


def _first(end):
    """Which of two ends counts. In the same second (from two of my devices) the id decides: names differ from server to server."""
    return end["at"], end["id"]


def take_end(message, sender, data):
    """Only whoever asked ends it; of several the earliest counts."""
    poll, at = message.get("umfrage"), data.get("at")
    if not poll or message.get("from") != sender or not _time(at) or at < message.get("at", 0):
        return False
    stand = _stand(poll, data.get("stand"))
    if stand is None or not isinstance(data.get("id"), str) or not re.fullmatch(r"[0-9a-f]{16}", data["id"]):
        return False
    end, before = {"id": data["id"], "at": at, "stand": stand}, message.get("umfrage_ende")
    if before is not None and _first(before) <= _first(end):
        return False
    message["umfrage_ende"] = end
    return True


def _latest(message):
    return {name: votes[-1] for name, votes in message.get("stimmen", {}).items() if votes and votes[-1]["wahl"]}


def counted(message, hidden=()):
    """{name: chosen numbers}, only who chose something. [hidden]: whom I blocked – not shown to me, for the others they count."""
    end, votes = message.get("umfrage_ende"), message.get("stimmen", {})
    found = _latest(message) if end is None else {name: vote for name, vote in end["stand"].items() if vote in votes.get(name, [])}
    return {name: vote["wahl"] for name, vote in found.items() if name not in hidden}


def vote_time(message, name, now):
    own = message.get("stimmen", {}).get(name, [])
    at = max(int(now), message.get("at", 0), own[-1]["at"] + 1 if own else 0)
    if not _time(at):
        raise PollError("Deine letzte Stimme trägt eine falsche Uhrzeit und lässt sich nicht mehr ändern")
    return at


def made_end(message, now):
    """The end as I send it – also with the votes of people I blocked: missing, they would notice."""
    return {"id": secrets.token_hex(8), "at": max(int(now), message.get("at", 0)), "stand": _latest(message)}
