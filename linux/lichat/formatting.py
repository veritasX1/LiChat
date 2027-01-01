"""Text formatting in a message (card bcb40e06, f005–f011), the way it is typed on every keyboard, like WhatsApp:
*fett*  _kursiv_  __unterstrichen__  ~durchgestrichen~  `Code`  ```Block```  ||Spoiler||  [Titel](https://…)
and at the start of a line „> “ for a quote, „- “/„* “/„• “ for a list. The text travels as typed – an older LiChat shows
the signs, nothing breaks. The twin of Kotlin's core/Format.kt; both are checked against docs/formatierung-faelle.json.

formatted(text) → (plain, spans): the text as shown, and [(start, end, kind, target)] with kind in fett, kursiv, unter,
durch, code, spoiler, link (target = the address), zitat."""

import re
import urllib.parse
from functools import lru_cache

PAIRS = (("||", "spoiler"), ("__", "unter"), ("**", "fett"), ("*", "fett"), ("_", "kursiv"), ("~", "durch"))
INVITED = re.compile(r"(?:https?://[^/\s]+/g#|lichat://gruppe/?\?d=)[A-Za-z0-9_-]+")
TITLED = re.compile(r"\[([^\[\]\n]+)\]\((https?://[^\s()]+|mailto:[^\s()]+)\)")


def contact_name(text):
    """A message that is nothing but a contact link is a contact card (47363330): whose, or None."""
    text = str(text or "").strip()
    if not text.startswith("lichat://kontakt?") or len(text) > 600 or any(c.isspace() for c in text):
        return None
    name = (urllib.parse.parse_qs(text.split("?", 1)[1]).get("name") or [""])[0]
    return name if re.fullmatch(r"[a-z0-9._-]{2,32}", name) else None


@lru_cache(256)
def group_invited(text):
    """A message that is nothing but a link into a group (34cf8ab6): the name of the group, "" for one without, or None."""
    text = str(text or "").strip()
    if not re.match(r"https?://[^/\s]+/g#|lichat://gruppe\b", text):
        return None
    from .account import Account
    link = Account.parse_link(text)
    return link["gruppe"] if link and link["art"] == "gruppe" else None


def invited_words(name):
    return f"Einladung in die Gruppe „{name}“" if name else "Einladung in eine Gruppe"


def preview_text(text):
    """One line for the list and notifications: without the signs, a spoiler as „•••“ – it never shows there."""
    if contact_name(text):
        return "Kontakt: " + contact_name(text)
    if group_invited(text) is not None:
        return invited_words(group_invited(text))
    plain, spans = formatted(text)
    for start, end, _kind, _target in sorted((s for s in spans if s[2] == "spoiler"), reverse=True):
        plain = plain[:start] + "•••" + plain[end:]
    return " ".join(plain.split())          # one line – quotes and lists too (Michelle)


def _free(c):
    """Around a sign: the start or end, a space or punctuation – never a letter or digit (snake_case stays as it is)."""
    return c is None or not (c.isalnum())


SIGNS = set("*_~|`[")
LINE_SIGNS = ("> ", "- ", "* ", "• ")


def formatted(text):
    """Karte 0032c287: a long conversation formats every text again at each new message – a text without any sign comes
    back as it is at once, the rest from a cache (the same text gives the same result). spans is a fresh list each time."""
    plain, spans = _formatted(text)
    return plain, list(spans)


@lru_cache(maxsize=4096)
def _formatted(text):
    if SIGNS.isdisjoint(text) and not INVITED.search(text) and not any(line.startswith(LINE_SIGNS) for line in text.split("\n")):
        return text, ()
    plain, spans = _format(text)
    return plain, tuple(spans)


def _format(text):
    chars = [[c, set(), None] for c in text]          # character, kinds, link target

    def code(pattern, kind):
        # ```block``` and `code`: the signs go, nothing inside is formatted further
        nonlocal chars
        joined = "".join(c[0] for c in chars)
        out, at = [], 0
        for match in pattern.finditer(joined):
            if any("code" in chars[k][1] for k in range(match.start(), match.end())):
                continue
            out.extend(chars[at:match.start()])
            inner = match.start(1)
            for k in range(inner, match.end(1)):
                chars[k][1].add("code")
                out.append(chars[k])
            at = match.end()
        out.extend(chars[at:])
        chars = out
    code(re.compile(r"```\n?([\s\S]+?)\n?```"), "code")
    code(re.compile(r"`([^`\n]+)`"), "code")

    # a written address stays as it is – https://x.de/_a_ is no italic (its signs belong to the link)
    from .account import find_links
    for start, end, _target in find_links("".join(c[0] for c in chars)):
        for k in range(start, end):
            chars[k][1].add("roh")

    # [Titel](https://…): the title shows, the address is the link
    joined = "".join(c[0] for c in chars)
    out, at = [], 0
    for match in TITLED.finditer(joined):
        if any("code" in chars[k][1] for k in range(match.start(), match.end())):
            continue
        out.extend(chars[at:match.start()])
        for k in range(match.start(1), match.end(1)):
            chars[k][1].discard("roh")
            chars[k][2] = match.group(2)
            out.append(chars[k])
        at = match.end()
    out.extend(chars[at:])
    chars = out

    # a link into a group is five lines of signs: what it is shows, the address is the link (34cf8ab6)
    joined = "".join(c[0] for c in chars)
    out, at = [], 0
    for match in INVITED.finditer(joined):
        name = group_invited(match.group())
        if name is None or any("code" in chars[k][1] or chars[k][2] for k in range(match.start(), match.end())):
            continue
        out.extend(chars[at:match.start()])
        out.extend([c, {"roh"}, match.group()] for c in invited_words(name))
        at = match.end()
    out.extend(chars[at:])
    chars = out

    def sign_at(i, sign):
        return all(0 <= i + k < len(chars) and chars[i + k][0] == ch and not {"code", "roh"} & chars[i + k][1]
                   for k, ch in enumerate(sign))

    def char(i):
        return chars[i][0] if 0 <= i < len(chars) else None

    for sign, kind in PAIRS:
        if sign not in "".join(c[0] for c in chars):
            continue                                  # no such sign at all (0032c287: was a walk over every character)
        n = len(sign)
        i = 0
        while i < len(chars):
            if chars[i][0] != sign[0] or not sign_at(i, sign) or not _free(char(i - 1)) or char(i - 1) == sign[0] \
                    or char(i + n) is None or char(i + n).isspace() or char(i + n) == sign[0]:
                i += 1
                continue
            j = i + n
            close = None
            while j < len(chars) and chars[j][0] != "\n":
                if chars[j][0] == sign[0] and sign_at(j, sign) and not char(j - 1).isspace() and _free(char(j + n)) and char(j + n) != sign[0]:
                    close = j
                    break
                j += 1
            if close is None:
                i += 1
                continue
            for k in range(i + n, close):
                chars[k][1].add(kind)
            del chars[close:close + n]
            del chars[i:i + n]
            i = close - n
    # lines: „> “ a quote, „- “ / „* “ / „• “ a list point
    out, start = [], True
    k = 0
    while k < len(chars):
        if start and "code" not in chars[k][1]:
            two = "".join(c[0] for c in chars[k:k + 2])
            if two == "> ":
                line_end = next((m for m in range(k + 2, len(chars)) if chars[m][0] == "\n"), len(chars))
                for m in range(k + 2, line_end):
                    chars[m][1].add("zitat")
                k += 2
                start = False
                continue
            if two in ("- ", "* ", "• "):
                out.append(["•", set(), None])
                out.append([" ", set(), None])
                k += 2
                start = False
                continue
        out.append(chars[k])
        start = chars[k][0] == "\n"
        k += 1
    chars = out

    plain = "".join(c[0] for c in chars)
    spans = []
    for kind in ("fett", "kursiv", "unter", "durch", "code", "spoiler", "zitat", "link"):
        k = 0
        while k < len(chars):
            has = (chars[k][2] is not None) if kind == "link" else kind in chars[k][1]
            if not has:
                k += 1
                continue
            end = k
            target = chars[k][2]
            while end < len(chars) and ((chars[end][2] == target) if kind == "link" else kind in chars[end][1]):
                end += 1
            spans.append((k, end, kind, target if kind == "link" else None))
            k = end
    return plain, sorted(spans)
