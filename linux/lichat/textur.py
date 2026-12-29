"""Somebody else's picture onto the screen. Its size is read (b71bb9c5)
from its head before anything is unpacked."""

import io

import gi

gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib  # noqa: E402

from . import bilder  # noqa: E402

LARGEST = 400_000_000          # pixels of a JPEG that is still made smaller while it is read
WHOLE = 50_000_000              # pixels of a photo looked at at full size: 200 MB
SMALL = 2048 * 2048             # previews, profile pictures: far less in every LiChat
MOVING = 4096 * 4096            # one picture of a GIF, as on Android
FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "TIFF", "BMP")


def _opened(data):
    """Only the head is read. A JPEG past Pillow's own limit too: smaller() reads it at a fraction of its size."""
    from PIL import Image, JpegImagePlugin
    if data[:3] == b"\xff\xd8\xff":
        return JpegImagePlugin.JpegImageFile(io.BytesIO(data))
    return Image.open(io.BytesIO(data), formats=FORMATS)


def pixels(data):
    """Width times height by the head alone, and the format. (None, None): no picture, or beyond what Pillow would touch."""
    from PIL import Image
    try:
        with _opened(data) as image:
            return image.width * image.height, image.format
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        return None, None


def fits(data, most=WHOLE):
    count, _kind = pixels(data)
    return count is not None and count <= most


def texture(data, most=SMALL):
    """The texture. GLib.Error as for a broken picture: too large, or none at all."""
    if not fits(data, most):
        raise GLib.Error(bilder.TOO_LARGE)
    return Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))


def smaller(data, side, quality=92):
    """[data] at most [side] px wide and high, a moving one by its first picture. None: too large to unpack. A JPEG may be larger than
    WHOLE: it is made smaller while it is read – unless it comes in several passes, those are all kept until the last."""
    from PIL import Image
    count, kind = pixels(data)
    if count is None or count > (LARGEST if kind == "JPEG" else WHOLE):
        return None
    try:
        with _opened(data) as image:
            if max(image.size) <= side:
                return data
            if count > WHOLE:
                if image.info.get("progressive"):
                    return None
                part = next(n for n in (2, 4, 8) if count <= 30_000_000 * n * n or n == 8)
                image.draft(None, (image.width // part, image.height // part))          # thumbnail() alone would do so only from twice that on
            profile = image.info.get("icc_profile")
            image.thumbnail((side, side))
            out = io.BytesIO()
            if kind == "JPEG":
                image.save(out, "JPEG", quality=quality, icc_profile=profile, comment=b"")
            else:
                image.save(out, "PNG", icc_profile=profile)
            return out.getvalue()
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        return None
