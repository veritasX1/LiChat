"""The app's sealing key in the GNOME keyring (libsecret) – never as a file next to the data it seals."""

import base64
import os
from pathlib import Path

import gi

gi.require_version("Secret", "1")
from gi.repository import Secret  # noqa: E402

SCHEMA = Secret.Schema.new("io.github.veritasx1.LiChat", Secret.SchemaFlags.NONE, {"folder": Secret.SchemaAttributeType.STRING})


def load(folder):
    """The key for the account in [folder], or None."""
    value = Secret.password_lookup_sync(SCHEMA, {"folder": str(folder)}, None)
    return base64.b64decode(value) if value else None


def create(folder):
    """A new key takes the place of the one before: never where there is an account it could open."""
    if any((Path(folder) / name).exists() for name in ("account.json", "konto.json")):          # LiChat's, or one at Mastodon
        raise FileExistsError(f"In {folder} gibt es schon einen Account")
    key = os.urandom(32)
    Secret.password_store_sync(SCHEMA, {"folder": str(folder)}, Secret.COLLECTION_DEFAULT, "LiChat – Schlüssel des Geräts",
                               base64.b64encode(key).decode(), None)
    return key


def hand_on(folder, target):
    """The key of [folder] also for [target], where its account is about to lie. Raises when there is one that cannot be read right now: it would be
    lost with the next create()."""
    key = load(folder)
    if key:
        Secret.password_store_sync(SCHEMA, {"folder": str(target)}, Secret.COLLECTION_DEFAULT, "LiChat – Schlüssel des Geräts, beiseitegelegt",
                                   base64.b64encode(key).decode(), None)
    elif Secret.password_search_sync(SCHEMA, {"folder": str(folder)}, Secret.SearchFlags.NONE, None):
        raise PermissionError("Der Schlüsselbund ist gesperrt.")


def delete(folder):
    Secret.password_clear_sync(SCHEMA, {"folder": str(folder)}, None)


def delete_all(folder):
    """Every key for [folder] and for what lies in it: Mastodon, accounts laid aside. Those of other folders stay."""
    found = Secret.password_search_sync(SCHEMA, {}, Secret.SearchFlags.ALL, None)
    folders = {item.get_attributes().get("folder") for item in found}
    for name in {str(folder)} | {f for f in folders if f and Path(f).is_relative_to(folder)}:
        delete(name)
