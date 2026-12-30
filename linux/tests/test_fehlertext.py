"""What LiChat says about errors of the computer (5c5a0aab): in German, with a way on, never a path."""
import base64
import errno
import json
import os
import socket
import ssl
import sys
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from cryptography.exceptions import InvalidTag  # noqa: E402

from lichat import fehlertext as words  # noqa: E402
from lichat.account import NO_HOST, NO_TLS, NO_WAY, LiChatError  # noqa: E402
from lichat.sticker import StickerError  # noqa: E402


def of(number):
    return OSError(number, os.strerror(number), "/home/erika/geheim.jpg")


class Said(unittest.TestCase):
    def test_a_cause_each(self):
        for number, text in ((errno.ENOSPC, words.NO_ROOM), (errno.EDQUOT, words.NO_ROOM), (errno.EACCES, words.NOT_ALLOWED), (errno.EROFS, words.NOT_ALLOWED),
                             (errno.ENOENT, words.GONE), (errno.EIO, words.UNREADABLE), (errno.ENETUNREACH, NO_WAY), (errno.ECONNRESET, NO_WAY)):
            self.assertEqual(words.said(of(number)), text, number)
            self.assertNotIn("geheim", words.said(of(number)))
        self.assertEqual(words.said(TimeoutError("timed out")), NO_WAY)
        self.assertEqual(words.said(urllib.error.URLError(ConnectionRefusedError())), NO_WAY)

    def test_the_net_has_its_own_numbers(self):
        self.assertEqual(ssl.SSLError(1, "certificate verify failed").errno, errno.EPERM)
        self.assertEqual(words.said(ssl.SSLError(1, "certificate verify failed")), NO_TLS)
        self.assertEqual(words.said(socket.gaierror(-2, "Name or service not known")), NO_HOST)

    def test_own_words_stay(self):
        for error in (LiChatError("Leere Nachricht"), StickerError("Sticker zu groß (höchstens 1 MB)"), ValueError(words.FROM_CORE[0]), words.Told("In diesem Ordner sind keine Bilder oder Sticker"), PermissionError("Der Schlüsselbund ist gesperrt.")):
            self.assertEqual(words.said(error), str(error))

    def test_words_of_python_never(self):
        for make in (lambda: json.loads("{"), lambda: b"\xff".decode(), lambda: int("abc"), lambda: base64.b64decode("a")):
            with self.assertRaises(ValueError) as caught:
                make()
            self.assertEqual(words.said(caught.exception), words.UNKNOWN)
        self.assertEqual(words.said(KeyError("x")), words.UNKNOWN)
        self.assertIsNone(words.known(KeyError("x")))

    def test_the_account_does_not_open(self):
        for error, text in ((MemoryError(), words.MEMORY), (of(errno.ENOSPC), words.NO_ROOM), (of(errno.EACCES), words.FILES), (of(errno.EIO), words.DAMAGED),
                            (InvalidTag(), words.DAMAGED), (LiChatError("state.bin ist beschädigt"), words.DAMAGED), (RuntimeError("x"), words.RESTART)):
            self.assertEqual(words.not_opened(error), text, error)


if __name__ == "__main__":
    unittest.main()
