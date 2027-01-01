"""198a12be: very long texts. What fits into one message, and in which pieces a long text is shown. Twin of core/Langtext.kt, cases in
shared/langtext/faelle.json."""

import unicodedata
from functools import lru_cache

from .formatting import formatted

MOST = 200_000          # the server takes 256 KiB for a message; the rest is room for what goes along and the encryption
SHOWN = 3_000           # letters in a bubble, then „Ganzen Text zeigen“
TOO_LONG = "Der Text ist zu lang für eine Nachricht. Kürze ihn oder schick ihn als Datei."


def weight(text):
    """What the text needs once it is packed (JSON in UTF-8), for both apps alike: a sign one of them escapes counts as escaped."""
    return sum(1 if " " <= c <= "~" and c not in '"\\/' else 2 if c in '"\\/\n\r\t\b\f' else 6 if c < " " or c in "\u2028\u2029" else
               len(c.encode("utf-8", "replace")) for c in text)


def fits(text):
    return len(text) * 6 <= MOST or weight(text) <= MOST


def _joined(plain, at):
    """Between these two a letter would fall apart: an accent, an emoji of several."""
    c = plain[at]
    return c in "\u200d\ufe0f" or unicodedata.combining(c) != 0 or "\U0001f3fb" <= c <= "\U0001f3ff" or plain[at - 1] == "\u200d"


def pieces(plain, links, size=SHOWN):
    """[(start, end)]: the text in pieces of at most [size], ending at a line or a word where there is one. [links]: [(start, end)],
    one of them is never cut (a shortened address leads somewhere else) unless it is longer than two pieces – whoever draws it leaves
    such a one without the link."""
    out, a = [], 0
    while a < len(plain):
        b = min(a + size, len(plain))
        if b < len(plain):
            low = a + size * 4 // 5
            at = plain.rfind("\n", low, b)
            if at < 0:
                at = plain.rfind(" ", low, b)
            if at >= 0:
                b = at + 1
            for start, end in links:
                if start < b < end:
                    b = start if start > a else end if end - a <= 2 * size else b
                    break
            while b < len(plain) and b > a + 1 and _joined(plain, b):
                b -= 1
        out.append((a, b))
        a = b
    return out


def within(ranges, a, b):
    """Of [(start, end, …)] what lies in the piece a–b, counted from its start."""
    return [(max(r[0], a) - a, min(r[1], b) - a, *r[2:]) for r in ranges if r[0] < b and r[1] > a]


@lru_cache(maxsize=32)
def parts(text):
    """[(start, end)] of the formatted text, as bubble and page show it. One entry: it fits into the bubble."""
    from .account import find_links          # account.py needs this file first
    plain, spans = formatted(text)
    if len(plain) <= SHOWN:
        return ((0, len(plain)),)
    return tuple(pieces(plain, [(s[0], s[1]) for s in spans if s[2] == "link"] + [(a, b) for a, b, _t in find_links(plain)]))


def start(text):
    """The piece a bubble shows, None: all of it."""
    found = parts(text) if len(text) > SHOWN else ()
    return found[0] if len(found) > 1 else None
