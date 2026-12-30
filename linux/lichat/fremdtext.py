"""Somebody else's text, fit to be shown: HTML to plain text, names to one line (docs/MASTODON-SCHNITTSTELLE.md, section 6). The same rules as
on the server of the bridge (server/lichat_server/fediverse.py) – shared/mastodon/faelle.json holds the two together."""

import html.parser
import re
import unicodedata

NAME_MAX = 40
WORDS_MAX = 1500


def _turns(c):
    return 0x202A <= ord(c) <= 0x202E or 0x2066 <= ord(c) <= 0x2069


def line(text, most):
    """One line of somebody else's text: no breaks, nothing that turns the writing around."""
    text = "".join("" if _turns(c) else " " if unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") else c for c in text) if isinstance(text, str) else ""
    return " ".join(text.split())[:most].strip()


def shown_name(text, most=NAME_MAX):
    """The name somebody gives themselves: no signs one cannot see, or two names look the same. They may join two emojis."""
    if not isinstance(text, str):
        return ""
    text = "".join(c for i, c in enumerate(text) if not (unicodedata.category(c) == "Cf" or c in "\u034f\u115f\u1160\u2800\u3164\uffa0")
                   or c == "\u200d" and 0 < i < len(text) - 1 and unicodedata.category(text[i + 1]) == "So" and (text[i - 1] == "\ufe0f" or unicodedata.category(text[i - 1]) in ("So", "Sk")))
    return line(text, most)


def picture_words(text, most=WORDS_MAX):
    """What is on a picture, said by whoever sent it (cc5b47c2): read out and shown like a name, only longer. shared/bildbeschreibung/faelle.json"""
    return shown_name(text, most)


def many_lines(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n").replace("\u2029", "\n")
    text = "".join(c for c in text if c in "\n\t" or not (_turns(c) or unicodedata.category(c) in ("Cc", "Cs")))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(part.rstrip() for part in text.split("\n"))).strip()


class _Reader(html.parser.HTMLParser):
    """HTML to plain text. A link always shows where it leads, whatever it calls itself."""
    BLOCKS = {"p", "div", "blockquote", "ul", "ol", "pre", "h1", "h2", "h3", "h4", "h5", "h6", "table", "tr", "section", "article"}
    UNSEEN = {"script", "style", "template", "head", "title", "noscript", "svg", "math", "iframe", "object"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.unseen, self.link = [], None, None        # unseen: [tag, how deep]

    def handle_starttag(self, tag, attributes):
        if self.unseen:
            self.unseen[1] += tag == self.unseen[0]
            return
        if tag in self.UNSEEN:
            self.unseen = [tag, 1]
            return
        if tag == "br":
            self.out.append("\n")
        elif tag == "li":
            self.out.append("\n• ")
        elif tag in self.BLOCKS:
            self.out.append("\n\n")
        elif tag == "a":
            self._end_link()
            given = dict(attributes)
            self.link = (len(self.out), given.get("href") or "", (given.get("class") or "").split())

    def handle_endtag(self, tag):
        if self.unseen:
            self.unseen[1] -= tag == self.unseen[0]
            if not self.unseen[1]:
                self.unseen = None
            return
        if tag == "a":
            self._end_link()
        elif tag in self.BLOCKS:
            self.out.append("\n\n")

    def handle_data(self, data):
        if not self.unseen:
            self.out.append(re.sub(r"[ \t\r\n]+", " ", data))

    def _end_link(self):
        if self.link is None:
            return
        (start, href, kinds), self.link = self.link, None
        shown = "".join(self.out[start:]).strip()
        if not re.match(r"https?://", href) or {"mention", "hashtag"} & set(kinds) and re.fullmatch(r"[@#][^\s@/]+", shown):
            return
        if shown.rstrip("/") != href.rstrip("/"):
            name, slash, _ = shown.partition("/")
            address = shown.startswith(("http://", "https://", "www.")) or slash and "." in name and not re.search(r"\s", name)
            self.out[start:] = [f"{shown} ({href})" if shown and not address else href]

    def text(self):
        self.close()
        self._end_link()
        return many_lines("".join(self.out))


def plain(content):
    reader = _Reader()
    reader.feed(content)
    return reader.text()
