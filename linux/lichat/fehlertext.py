"""What the window says about an error that does not come from LiChat itself (5c5a0aab): a cause and a way on – never the computer's own words, which
are English and name paths. No GTK needed."""
import errno
import socket
import ssl

from cryptography.exceptions import InvalidTag

from .account import LiChatError, SIGN_IN_GONE, unreachable
from .sticker import StickerError

UNKNOWN = "Das hat nicht geklappt – bitte noch einmal versuchen"
NO_ROOM = "Auf diesem Rechner ist kein Platz mehr frei. Lösch etwas und versuch es noch einmal."
NOT_ALLOWED = "LiChat hat auf diese Datei oder diesen Ordner keinen Zugriff. Prüf die Zugriffsrechte oder nimm einen anderen Ort."
GONE = "Eine Datei ist nicht mehr da. Vielleicht wurde sie verschoben oder gelöscht. Sieh nach, ob es sie noch gibt, und versuch es noch einmal."
UNREADABLE = "Die Datei lässt sich gerade nicht lesen oder schreiben. Steckt das Laufwerk noch? Versuch es dann noch einmal."

# The server does not know this device any more (81ffc9ff). Only said, nothing follows from it: a server can be wrong about it.
SIGNED_OUT = "LiChat ist auf diesem Gerät abgemeldet, zum Beispiel weil du deine Sicherung auf einem anderen Gerät zurückgespielt hast. "\
             "Deine Nachrichten kannst du hier weiter lesen."
RING = "Der Schlüsselbund ist gesperrt oder antwortet nicht. Entsperr ihn und versuch es noch einmal. Hilft das nicht, melde dich am Rechner ab und wieder an."
MEMORY = "Der Arbeitsspeicher ist voll. Schließ andere Programme und versuch es noch einmal."
FILES = "LiChat darf die Dateien deines Accounts nicht lesen. Prüf die Zugriffsrechte und versuch es noch einmal."
DAMAGED = "Eine Datei deines Accounts lässt sich nicht lesen. Kommt das wieder, hilft nur „Neu einrichten“. "\
          "Mit einer Sicherung bekommst du deinen Account zurück, ohne sie kommst du nicht mehr heran."
RESTART = "Starte den Rechner neu und versuch es noch einmal."

NO_NET = (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN)
FROM_CORE = ("Das lässt sich nicht als Ton senden", "Es wird schon gelauscht", "Zu lang", "Zu lang für Töne", "Sicherung verändert oder falscher Code")
ROOM, RIGHTS = (errno.ENOSPC, errno.EDQUOT), (errno.EACCES, errno.EPERM, errno.EROFS)


class Told(ValueError):
    """Something is wrong with what was given, in words for the window. A bare ValueError never gets there: Python raises those too."""


def said(error):
    """The sentence for [error], always one."""
    return known(error) or UNKNOWN


def known(error):
    """The same, None: nobody has thought of this one."""
    if getattr(error, "status", 0) == 401 and str(error) == "Server: nicht angemeldet (401)":
        return SIGNED_OUT
    if isinstance(error, (LiChatError, StickerError)):
        return str(error) or None
    if isinstance(error, ValueError) and not isinstance(error, OSError):
        ours = type(error).__module__.split(".")[0] == "lichat" or str(error) in FROM_CORE
        return str(error) or None if ours else None                    # else in the words of Python
    if isinstance(error, OSError):
        # first: their numbers are not those of files (a certificate that is wrong has the 1 of „not allowed“)
        if isinstance(error, (ConnectionError, TimeoutError, socket.gaierror, ssl.SSLError)) or hasattr(error, "reason") or error.errno in NO_NET:
            return str(unreachable(error))
        if error.errno in ROOM:
            return NO_ROOM
        if error.errno in RIGHTS:
            return NOT_ALLOWED
        if error.errno == errno.ENOENT:
            return GONE
        return UNREADABLE if error.errno is not None else str(error) or None
    return None


def not_opened(error):
    """Why the account that is there does not open, and what helps. [error] is whatever came up on the way."""
    if isinstance(error, MemoryError):
        return MEMORY
    if isinstance(error, OSError) and error.errno in ROOM:
        return NO_ROOM
    if isinstance(error, OSError) and error.errno in RIGHTS:
        return FILES
    if str(error) == SIGN_IN_GONE:
        return SIGN_IN_GONE
    if isinstance(error, (LiChatError, OSError, ValueError, KeyError, InvalidTag)):          # a file is there, but not what it should be
        return DAMAGED
    return RESTART
