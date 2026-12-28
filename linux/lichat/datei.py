"""Attachments piece by piece, never whole in memory (a7f06566, up to 2 GB) – what core/src/datei.rs does for Android. The format is the one of
every attachment: nonce (12) ‖ AES-256-GCM ‖ tag (16)."""

import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

PIECE = 1 << 20
NONCE, TAG = 12, 16


class Altered(ValueError):
    """Not what the sender announced or sealed."""


def _new(target):
    return os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb")


def _safe(out):
    out.flush()
    os.fsync(out.fileno())


def seal(source, target, key, nonce, magic):
    """[source] sealed into [target] → (SHA-256 of the sealed file, bytes of the plain one). It stands there whole or not at all."""
    part = target.with_name(target.name + ".tmp")
    try:
        lock = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
        lock.authenticate_additional_data(magic)
        digest, size = hashlib.sha256(nonce), 0
        with open(source, "rb") as given, _new(part) as out:
            out.write(nonce)
            while piece := given.read(PIECE):
                size += len(piece)
                piece = lock.update(piece)
                digest.update(piece)
                out.write(piece)
            end = lock.finalize() + lock.tag
            digest.update(end)
            out.write(end)
            _safe(out)
        os.replace(part, target)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return digest.hexdigest(), size


def digest_of(path):
    with open(path, "rb") as given:
        return hashlib.file_digest(given, "sha256").hexdigest()


def unseal(source, target, key, sha256, magic, size=None):
    """[source] opened into [target] – which stays only if the whole file is what [sha256], the key and the announced [size] say."""
    left = os.path.getsize(source) - NONCE - TAG
    if left < 0 or size is not None and left != size:
        raise Altered
    part = target.with_name(target.name + ".tmp")
    try:
        with open(source, "rb") as given, _new(part) as out:
            nonce = given.read(NONCE)
            lock = Cipher(algorithms.AES(key), modes.GCM(nonce)).decryptor()
            lock.authenticate_additional_data(magic)
            digest = hashlib.sha256(nonce)
            while left:
                piece = given.read(min(PIECE, left))
                if not piece:
                    raise Altered
                left -= len(piece)
                digest.update(piece)
                out.write(lock.update(piece))
            tag = given.read(TAG)
            digest.update(tag)
            if digest.hexdigest() != sha256:
                raise Altered
            lock.finalize_with_tag(tag)
            out.flush()
        os.replace(part, target)
    except InvalidTag:
        part.unlink(missing_ok=True)
        raise Altered from None
    except BaseException:
        part.unlink(missing_ok=True)
        raise
