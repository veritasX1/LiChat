"""Pictures before they leave: reading them (HEIC and AVIF too, e3d7d0fd) and marking them up (4fb76dfd).

HEIC is what iPhones photograph in. Neither Pillow nor every system can read it, but ffmpeg – which LiChat needs anyway – can:
it gives the picture's tiles, they are put together here. Everything happens on this computer.

The marks are the same as on Android (ui/Markup.kt): kept in the picture's own pixels, so the screen and the sent picture match.
"""

import io
import json
import math
import struct
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import klartext, schriften

MARKUP_PX = 4096
TOO_LARGE = "Dieses Foto ist zu groß"
CROP_SHAPES = (("Frei", None), ("Quadrat", 1.0), ("4:3", 4 / 3), ("16:9", 16 / 9))
COLOURS = ((0, 0, 0), (255, 255, 255), (255, 59, 48), (255, 204, 0), (52, 199, 89), (0, 122, 255))
WIDTHS = (("Dünn", 0.5), ("Mittel", 1.0), ("Dick", 2.2))
FONTS = tuple((name, font) for _key, name, _file, font in schriften.ALL)
GROUNDS = (("Ohne Fläche", "ohne"), ("Fläche", "voll"), ("Durchsichtige Fläche", "halb"))          # behind a text
ALIGNS = (("Linksbündig", "links"), ("Zentriert", "mitte"), ("Rechtsbündig", "rechts"))
BOARD = (1080, 1920)          # an area to write on, without a photo (048a8652); all of this is in shared/texte/faelle.json
BOARD_WIDE, BOARD_WORDS, BOARD_HIGH, SMALLER = 0.86, 10, 0.94, 0.95
COLOUR_NAMES = ("Schwarz", "Weiß", "Rot", "Gelb", "Grün", "Blau")


class PictureError(Exception):
    """Not a picture LiChat can read."""


# ------------------------------------------------------------------------------------------ HEIC and AVIF

def is_heif(data):
    """An ISO file whose brand says still picture: HEIC (iPhone) or AVIF."""
    if len(data) < 16 or data[4:8] != b"ftyp":
        return False
    size = min(struct.unpack(">I", data[:4])[0], 256)
    brands = {data[8:12]} | {data[i:i + 4] for i in range(16, size, 4)}
    return bool(brands & {b"heic", b"heix", b"heim", b"heis", b"mif1", b"avif"})


def _boxes(data, start, end):
    while start + 8 <= end:
        size, kind = struct.unpack(">I4s", data[start:start + 8])
        head = 8
        if size == 1 and start + 16 <= end:
            size, head = struct.unpack(">Q", data[start + 8:start + 16])[0], 16
        elif size == 0:
            size = end - start
        if size < head or start + size > end:
            return
        yield kind, start + head, start + size
        start += size


def heif_turns(data):
    """How the picture is to be shown: [("irot", quarter turns to the left) | ("imir", axis)] of the main picture, in order."""
    try:
        meta = next(((a, b) for kind, a, b in _boxes(data, 0, len(data)) if kind == b"meta"), None)
        if meta is None:
            return []
        inside = {kind: (a, b) for kind, a, b in _boxes(data, meta[0] + 4, meta[1])}
        a = inside[b"pitm"][0]
        main = struct.unpack(">H", data[a + 4:a + 6])[0] if data[a] == 0 else struct.unpack(">I", data[a + 4:a + 8])[0]
        properties, wanted = [], []
        for kind, a, b in _boxes(data, *inside[b"iprp"]):
            if kind == b"ipco":
                properties = list(_boxes(data, a, b))
            elif kind == b"ipma":
                version, wide = data[a], data[a + 3] & 1
                count, at = struct.unpack(">I", data[a + 4:a + 8])[0], a + 8
                for _ in range(count):
                    item = struct.unpack(">H", data[at:at + 2])[0] if version < 1 else struct.unpack(">I", data[at:at + 4])[0]
                    at += 2 if version < 1 else 4
                    number, at = data[at], at + 1
                    for _ in range(number):
                        index = struct.unpack(">H", data[at:at + 2])[0] & 0x7FFF if wide else data[at] & 0x7F
                        at += 2 if wide else 1
                        if item == main:
                            wanted.append(index)
        found = []
        for index in wanted:
            kind, a, _b = properties[index - 1]
            if kind in (b"irot", b"imir"):
                found.append((kind.decode(), data[a] & (3 if kind == b"irot" else 1)))
        return found
    except (KeyError, IndexError, struct.error, StopIteration):
        return []


def _run(command):
    try:
        done = subprocess.run(command, capture_output=True, timeout=60)
    except FileNotFoundError:
        raise PictureError("Für HEIC-Fotos fehlt ffmpeg") from None
    except subprocess.TimeoutExpired:
        raise PictureError("Dieses Foto lässt sich nicht lesen") from None
    if done.returncode != 0:
        raise PictureError("Dieses HEIC-Foto lässt sich hier nicht lesen")
    return done.stdout


def read_heif(data):
    """The picture as a Pillow image, upright."""
    try:
        place = klartext.folder(len(data) + 256 * 1024 * 1024)          # with the unpacked picture
    except klartext.NoRoom as error:
        raise PictureError(str(error)) from None
    with place as folder:
        return _unpack(data, folder)


def _unpack(data, folder):
    from PIL import Image
    source, target = Path(folder) / "ein.heic", Path(folder) / "aus.png"
    source.write_bytes(data)
    safe = ["-v", "error", "-protocol_whitelist", "file"]
    this = ["-f", "mov", "-i", str(source)]         # HEIC and AVIF are always this container – no other reader gets the file
    about = json.loads(_run(["ffprobe", *safe, "-show_streams", "-show_stream_groups", "-of", "json", *this]) or b"{}")
    streams = {s["index"]: s for s in about.get("streams", []) if s.get("codec_type") == "video"}
    grids = [g["components"][0] for g in about.get("stream_groups", []) if g.get("type") == "Tile Grid" and g.get("components")]
    grid = max(grids, key=lambda g: g["width"] * g["height"], default=None)
    largest = max(streams.values(), key=lambda s: s.get("width", 0) * s.get("height", 0), default=None)
    if largest is None:
        raise PictureError("Dieses HEIC-Foto lässt sich hier nicht lesen")
    if grid is not None and grid["width"] * grid["height"] < largest["width"] * largest["height"]:
        grid = None             # the grid is only a small preview
    # before anything is unpacked: the picture itself, and all that is unpacked for it
    unpacked = [streams[t["stream_index"]] for t in grid["subcomponents"]] if grid else [largest]
    pixels = sum(s.get("width", 0) * s.get("height", 0) for s in unpacked)
    if max(pixels, grid["width"] * grid["height"] if grid else 0) > Image.MAX_IMAGE_PIXELS * 2:
        raise PictureError(TOO_LARGE)
    if grid is None:
        chain, crop = [str(largest["index"])], ""
        graph = f"[0:{chain[0]}]null[aus]"
    else:
        tiles = grid["subcomponents"]
        crop = f"crop={grid['width']}:{grid['height']}:{grid['horizontal_offset']}:{grid['vertical_offset']}"
        inputs = "".join(f"[0:{t['stream_index']}]" for t in tiles)
        places = "|".join(f"{t['tile_horizontal_offset']}_{t['tile_vertical_offset']}" for t in tiles)
        graph = (f"{inputs}xstack=inputs={len(tiles)}:layout={places},{crop}[aus]" if len(tiles) > 1 else f"{inputs}{crop}[aus]")
    _run(["ffmpeg", *safe, "-y", "-noautorotate", *this, "-filter_complex", graph, "-map", "[aus]", "-frames:v", "1", "-update", "1", str(target)])
    try:
        with Image.open(target) as image:
            picture = image.convert("RGB")
    except Image.DecompressionBombError:
        raise PictureError(TOO_LARGE) from None
    except OSError:
        raise PictureError("Dieses HEIC-Foto lässt sich hier nicht lesen") from None
    for kind, value in heif_turns(data):
        if kind == "irot" and value:
            picture = picture.transpose((Image.ROTATE_90, Image.ROTATE_180, Image.ROTATE_270)[value - 1])
        elif kind == "imir":
            picture = picture.transpose(Image.FLIP_LEFT_RIGHT if value else Image.FLIP_TOP_BOTTOM)
    return picture


def read_picture(data):
    """Any photo as an upright RGB picture in memory – whatever Pillow reads, and HEIC/AVIF. Only its pixels: what else stood in the file
    (a comment, for one) Pillow would write into every JPEG made from it (Michelle 28.12.)."""
    picture = _pixels(data)
    picture.info = {}
    return picture


def _pixels(data):
    from PIL import Image, ImageOps
    try:
        with Image.open(io.BytesIO(data)) as image:
            image = ImageOps.exif_transpose(image)
            if image.has_transparency_data:             # a cut-out or an icon: on white, not on black
                image = image.convert("RGBA")
                ground = Image.new("RGBA", image.size, "white")
                ground.alpha_composite(image)
                image = ground
            return image.convert("RGB")
    except Image.DecompressionBombError:
        raise PictureError(TOO_LARGE) from None
    except (OSError, ValueError, SyntaxError):
        if is_heif(data):
            return read_heif(data)
        raise PictureError("Dieses Foto lässt sich nicht lesen") from None


def jpeg(picture, quality=95):
    """A new file, so nothing of the original's metadata is left."""
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=quality, comment=b"")        # else Pillow takes over the original's
    return out.getvalue()


# ------------------------------------------------------------------------------------------ marking up

@dataclass
class Stroke:
    points: list
    colour: tuple
    width: float
    marker: bool = False
    pencil: bool = False
    angle: float = 0.0      # around its middle, as with everything here


@dataclass
class Shape:
    kind: str               # "rechteck", "kreis", "pfeil", "linie", "sprechblase"
    a: tuple
    b: tuple
    colour: tuple
    width: float
    angle: float = 0.0      # never for „pfeil“ and „linie“: their two ends say it


@dataclass
class Text:
    text: str
    at: tuple
    colour: tuple
    size: float
    angle: float = 0.0
    font: str = FONTS[0][1]
    ground: str = "ohne"    # the area behind it, in its colour; the letters are black or white then
    wide: float = 0.0       # where its lines break by themselves (on a board); 0: only where that was typed
    align: str = "mitte"


@dataclass
class Emoji:
    emoji: str
    at: tuple
    size: float
    angle: float = 0.0


@dataclass
class Sticker:
    image: object           # Pillow, RGBA
    at: tuple
    size: float             # its longer side
    angle: float = 0.0


@dataclass
class Signature:
    """Written in a field of its own; the points around 0, one high."""
    strokes: list
    wide: float
    at: tuple
    colour: tuple
    size: float             # its height
    angle: float = 0.0


@dataclass
class Lens:
    """„Lupe“: what is under it, twice as large. The photo only, not the marks."""
    at: tuple
    size: float             # across
    angle: float = 0.0


PLACED = (Text, Emoji, Sticker, Signature, Lens)


def signature(strokes, at, colour, height):
    """From what was written on the field, or None for a mere dot."""
    points = [p for stroke in strokes for p in stroke]
    if not points:
        return None
    left, top = min(p[0] for p in points), min(p[1] for p in points)
    wide, high = max(p[0] for p in points) - left, max(p[1] for p in points) - top
    if max(wide, high) < 12:
        return None
    high = max(high, wide / 12)             # a flat stroke stays one
    middle = left + wide / 2, (top + max(p[1] for p in points)) / 2
    return Signature([[((x - middle[0]) / high, (y - middle[1]) / high) for x, y in stroke] for stroke in strokes], wide / high, at, colour, height)


def straight(a, b):
    """With the ruler: the end of the line, level or upright where it nearly is."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if abs(dy) < abs(dx) * 0.07:
        return b[0], a[1]
    return (a[0], b[1]) if abs(dx) < abs(dy) * 0.07 else b


def two_ends(mark):
    return isinstance(mark, Shape) and mark.kind in ("pfeil", "linie")


def _box(mark):
    points = mark.points if isinstance(mark, Stroke) else (mark.a, mark.b)
    return min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)


def middle(mark):
    """What it is turned around."""
    if isinstance(mark, PLACED):
        return mark.at
    left, top, right, bottom = _box(mark)
    return (left + right) / 2, (top + bottom) / 2


def around(point, centre, angle, factor=1):
    dx, dy, cos, sin = point[0] - centre[0], point[1] - centre[1], math.cos(angle) * factor, math.sin(angle) * factor
    return centre[0] + dx * cos - dy * sin, centre[1] + dx * sin + dy * cos


def moved(mark, dx, dy):
    if isinstance(mark, PLACED):
        return replace(mark, at=(mark.at[0] + dx, mark.at[1] + dy))
    if isinstance(mark, Stroke):
        return replace(mark, points=[(x + dx, y + dy) for x, y in mark.points])
    return replace(mark, a=(mark.a[0] + dx, mark.a[1] + dy), b=(mark.b[0] + dx, mark.b[1] + dy))


def reshaped(mark, factor, turn, small, large):
    """[factor] times as large and turned by [turn], its middle stays. Its longer side ends between [small] and [large]."""
    longer = 2 * max(half(mark))
    factor = max(small / longer, min(large / longer, factor)) if longer else 1
    if isinstance(mark, PLACED):
        if isinstance(mark, Text):                                   # the lines stay the same
            mark = replace(mark, wide=mark.wide * factor)
        return replace(mark, size=mark.size * factor, angle=mark.angle + turn)
    centre = middle(mark)
    if isinstance(mark, Stroke):             # a line drawn by hand gets thicker as it grows, a shape keeps its line
        return replace(mark, points=[around(p, centre, 0, factor) for p in mark.points], width=mark.width * factor, angle=mark.angle + turn)
    ends = two_ends(mark)
    return replace(mark, a=around(mark.a, centre, turn if ends else 0, factor), b=around(mark.b, centre, turn if ends else 0, factor), angle=0.0 if ends else mark.angle + turn)


def stretched(mark, side, x, y, small):
    """A frame pulled wider ([side] 0, at the right) or higher (1, at the bottom) to this place; the opposite edge stays where it is."""
    centre, box = middle(mark), _box(mark)
    there = around((x, y), centre, -mark.angle)
    left, top, right, bottom = box
    if side == 0:
        right = max(left + small, there[0])
    else:
        bottom = max(top + small, there[1])
    centre_now = around(((left + right) / 2, (top + bottom) / 2), centre, mark.angle)       # turned around its new middle the edge would wander
    wide, high = (right - left) / 2, (bottom - top) / 2
    return replace(mark, a=(centre_now[0] - wide, centre_now[1] - high), b=(centre_now[0] + wide, centre_now[1] + high))


def handles(mark):
    """{name: place}: „ecke“ makes it larger and turns it, „rechts“ and „unten“ pull a frame wider and higher, „a“ and „b“ are the ends of a line."""
    if two_ends(mark):
        return {"a": mark.a, "b": mark.b}
    (x, y), (wide, high) = middle(mark), half(mark)
    places = {"ecke": (x + wide, y + high)}
    if isinstance(mark, Shape):
        places |= {"rechts": (x + wide, y), "unten": (x, y + high)}
    return {name: around(p, (x, y), mark.angle) for name, p in places.items()}


SNAP = 0.06          # so near to level or upright (in radians) it is level or upright


def pulled(mark, name, first, point, small, large):
    """[mark] as it was when its handle was taken at [first], now that the pointer is at [point]."""
    if name in ("a", "b"):
        other = mark.b if name == "a" else mark.a
        return replace(mark, **{name: straight(other, point) if mark.kind == "linie" else point})
    if name in ("rechts", "unten"):
        return stretched(mark, 0 if name == "rechts" else 1, *point, small)
    x, y = middle(mark)
    angle = mark.angle + math.atan2(point[1] - y, point[0] - x) - math.atan2(first[1] - y, first[0] - x)
    level = math.floor(angle / (math.pi / 2) + 0.5) * math.pi / 2
    if abs(angle - level) < SNAP:
        angle = level
    return reshaped(mark, math.hypot(point[0] - x, point[1] - y) / (math.hypot(first[0] - x, first[1] - y) or 1), angle - mark.angle, small, large)


def with_the_photo(mark, height):
    """The photo, [height] high, is turned a quarter to the right – and the mark with it."""
    def place(p):
        return height - p[1], p[0]
    if two_ends(mark):
        return replace(mark, a=place(mark.a), b=place(mark.b))
    centre = middle(mark)
    there = place(centre)
    out = moved(mark, there[0] - centre[0], there[1] - centre[1])
    return out if isinstance(mark, Lens) else replace(out, angle=mark.angle + math.pi / 2)         # what a lens shows is the turned photo already


def half(mark):
    """(half its width, half its height), before it is turned."""
    if isinstance(mark, (Stroke, Shape)):
        left, top, right, bottom = _box(mark)
        return (right - left + mark.width) / 2, (bottom - top + mark.width) / 2
    if isinstance(mark, Sticker):
        longer = max(mark.image.size)
        return mark.size * mark.image.width / longer / 2, mark.size * mark.image.height / longer / 2
    if isinstance(mark, Signature):
        return mark.size * mark.wide / 2, mark.size / 2
    if isinstance(mark, Lens):
        return mark.size / 2, mark.size / 2
    import cairo
    layout, _pango = _words(cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, 1, 1)), mark)          # as wide as its longest line
    width, height = layout.get_pixel_size()
    if isinstance(mark, Text) and mark.ground != "ohne":
        width, height = width + mark.size * 0.7, height + mark.size * 0.2
    return width / 2, height / 2


def onto_photo(at, wide, size):
    """Where something new goes so that all of it lies on the photo, [wide]: half its width and height; what is larger than the photo goes into its middle."""
    return tuple(whole / 2 if 2 * h >= whole else min(max(v, h), whole - h) for v, h, whole in zip(at, wide, size))


TEXT_WIDEST = 0.94          # of the photo's width


def text_factor(wide, photo):
    """How much smaller a new text becomes, [wide] with its area, so that all of it can be read."""
    return min(1.0, photo * TEXT_WIDEST / wide)


def inside(mark, x, y, more=0):
    """The place seen from the mark, straightened, lies in its frame."""
    at, wide = middle(mark), half(mark)
    dx, dy = x - at[0], y - at[1]
    cos, sin = math.cos(mark.angle), math.sin(mark.angle)
    return abs(dx * cos + dy * sin) <= wide[0] + more and abs(dy * cos - dx * sin) <= wide[1] + more


def _apart(p, a, b):
    """How far [p] is from the line a–b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    along = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy))) if dx or dy else 0
    return math.hypot(p[0] - a[0] - along * dx, p[1] - a[1] - along * dy)


def touches(mark, x, y, near):
    """Whether the rubber at this place meets the mark: its line, not the empty middle of a shape."""
    if isinstance(mark, PLACED):
        return inside(mark, x, y, near / 2)
    near += mark.width / 2
    if mark.angle:
        x, y = around((x, y), middle(mark), -mark.angle)
    if isinstance(mark, Stroke):
        points = mark.points if len(mark.points) > 1 else mark.points * 2
    elif mark.kind in ("pfeil", "linie"):
        points = [mark.a, mark.b]
    else:
        (ax, ay), (bx, by) = mark.a, mark.b
        if mark.kind == "kreis":
            points = [((ax + bx) / 2 + (bx - ax) / 2 * math.cos(n * math.pi / 24), (ay + by) / 2 + (by - ay) / 2 * math.sin(n * math.pi / 24)) for n in range(49)]
        else:
            points = [(ax, ay), (bx, ay), (bx, by), (ax, by), (ax, ay)]
    return any(_apart((x, y), a, b) <= near for a, b in zip(points, points[1:]))


def _layout(cr, text, size, font):
    import gi
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo
    schriften.ready()
    layout = PangoCairo.create_layout(cr)
    layout.set_alignment(Pango.Alignment.CENTER)
    description = Pango.FontDescription(font)
    description.set_absolute_size(size * Pango.SCALE)
    layout.set_font_description(description)
    layout.set_text(text, -1)
    return layout, PangoCairo


def _words(cr, mark):
    if not isinstance(mark, Text):
        return _layout(cr, mark.emoji, mark.size, "Sans")
    layout, pango = _layout(cr, mark.text, mark.size, mark.font)
    if mark.wide or mark.align != "mitte":
        from gi.repository import Pango
        layout.set_alignment({"links": Pango.Alignment.LEFT, "rechts": Pango.Alignment.RIGHT}.get(mark.align, Pango.Alignment.CENTER))
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        if mark.wide:
            layout.set_width(round(mark.wide * Pango.SCALE))
    return layout, pango


def fitted(mark, height):
    """Several lines on a board, as small as it takes for all of them to be seen."""
    least = min(BOARD) / 160
    while mark.wide and 2 * half(mark)[1] > height * BOARD_HIGH and mark.size > least:
        mark = replace(mark, size=mark.size * SMALLER)
    return mark


def board(upper, lower):
    """An area to write on: a gradient from corner to corner."""
    from PIL import Image
    width, height = BOARD
    import cairo
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
    cr, colours = cairo.Context(surface), cairo.LinearGradient(0, 0, width, height)
    for at, colour in ((0, upper), (1, lower)):
        colours.add_color_stop_rgb(at, *(c / 255 for c in colour))
    cr.set_source(colours)
    cr.paint()
    surface.flush()
    return Image.frombuffer("RGB", BOARD, bytes(surface.get_data()), "raw", "BGRX", surface.get_stride(), 1)


def _bubble(cr, left, top, width, height):
    """A speech bubble in this frame, its tip at the lower left."""
    body = height * 0.8
    r = min(width, body) * 0.25
    right, bottom = left + width, top + body
    cr.arc(right - r, top + r, r, -math.pi / 2, 0)
    cr.arc(right - r, bottom - r, r, 0, math.pi / 2)
    cr.line_to(left + max(r, width * 0.35), bottom)
    cr.line_to(left + width * 0.12, top + height)
    cr.line_to(left + max(r, width * 0.18), bottom)
    cr.arc(left + r, bottom - r, r, math.pi / 2, math.pi)
    cr.arc(left + r, top + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


def _paint_placed(cr, mark, picture):
    import cairo
    wide, high = half(mark)
    if isinstance(mark, Sticker):
        cr.scale(2 * wide / mark.image.width, 2 * high / mark.image.height)
        data = bytearray(mark.image.convert("RGBa").tobytes("raw", "BGRa"))
        cr.set_source_surface(cairo.ImageSurface.create_for_data(data, cairo.FORMAT_ARGB32, *mark.image.size, mark.image.width * 4), -mark.image.width / 2, -mark.image.height / 2)
        cr.paint()
    elif isinstance(mark, Signature):
        cr.set_source_rgb(*(c / 255 for c in mark.colour))
        cr.set_line_width(mark.size / 22)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        for stroke in mark.strokes:
            cr.move_to(*(v * mark.size for v in stroke[0]))
            for x, y in stroke[1:] or [(stroke[0][0] + 0.001, stroke[0][1])]:
                cr.line_to(x * mark.size, y * mark.size)
            cr.stroke()
    else:
        radius = mark.size / 2
        cr.arc(0, 0, radius, 0, 2 * math.pi)
        if picture is not None:
            cr.save()
            cr.clip_preserve()
            left, top = math.floor(mark.at[0] - radius / 2) - 1, math.floor(mark.at[1] - radius / 2) - 1
            side = math.ceil(radius) + 3
            cr.set_source_rgb(1, 1, 1)
            cr.paint()
            cr.scale(2, 2)
            cr.set_source_surface(surface_of(picture.crop((left, top, left + side, top + side))), left - mark.at[0], top - mark.at[1])
            cr.paint()
            cr.restore()
        cr.set_source_rgba(0, 0, 0, 0.35)
        cr.set_line_width(mark.size / 22)
        cr.stroke_preserve()
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(mark.size / 32)
        cr.stroke()


def paint_marks(cr, marks, picture=None):
    """In the picture's pixels – the caller has moved and scaled [cr]. [picture]: what a lens enlarges."""
    import cairo
    for mark in marks:
        cr.save()
        cr.new_path()
        if isinstance(mark, (Stroke, Shape)):
            red, green, blue = (c / 255 for c in mark.colour)
            marker = isinstance(mark, Stroke) and mark.marker
            cr.set_source_rgba(red, green, blue, 0.35 if marker else 0.7 if isinstance(mark, Stroke) and mark.pencil else 1)
            cr.set_line_width(mark.width)
            cr.set_line_cap(cairo.LINE_CAP_SQUARE if marker else cairo.LINE_CAP_ROUND)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            if mark.angle:
                centre = middle(mark)
                cr.translate(*centre)
                cr.rotate(mark.angle)
                cr.translate(-centre[0], -centre[1])
        if isinstance(mark, Stroke):
            cr.move_to(*mark.points[0])
            for point in mark.points[1:]:
                cr.line_to(*point)
            if len(mark.points) == 1:
                cr.line_to(mark.points[0][0] + 0.1, mark.points[0][1])
            cr.stroke()
        elif isinstance(mark, Shape):
            (ax, ay), (bx, by) = mark.a, mark.b
            left, top, width, height = min(ax, bx), min(ay, by), abs(ax - bx), abs(ay - by)
            if mark.kind == "rechteck":
                cr.rectangle(left, top, width, height)
            elif mark.kind == "kreis":
                if width > 0 and height > 0:
                    cr.save()
                    cr.translate(left + width / 2, top + height / 2)
                    cr.scale(width / 2, height / 2)
                    cr.arc(0, 0, 1, 0, 2 * math.pi)
                    cr.restore()
            elif mark.kind == "sprechblase":
                if width > 0 and height > 0:
                    _bubble(cr, left, top, width, height)
            elif mark.kind == "linie":
                cr.move_to(ax, ay)
                cr.line_to(bx, by)
            else:
                angle, head = math.atan2(by - ay, bx - ax), mark.width * 4
                cr.move_to(ax, ay)
                cr.line_to(bx, by)
                for side in (-0.5, 0.5):
                    cr.move_to(bx, by)
                    cr.line_to(bx - head * math.cos(angle + side), by - head * math.sin(angle + side))
            cr.stroke()
        elif isinstance(mark, (Sticker, Signature, Lens)):
            cr.translate(*mark.at)
            cr.rotate(mark.angle)
            _paint_placed(cr, mark, picture)
        else:
            size = mark.size
            layout, pango = _words(cr, mark)
            width, height = layout.get_pixel_size()
            cr.translate(*mark.at)
            cr.rotate(mark.angle)
            colour = mark.colour if isinstance(mark, Text) else (0, 0, 0)
            if isinstance(mark, Text) and mark.ground != "ohne":
                wide, high = width / 2 + size * 0.35, height / 2 + size * 0.1            # as half() says
                r = min(size * 0.25, high)
                for x, y, at in ((wide - r, -high + r, -0.5), (wide - r, high - r, 0), (-wide + r, high - r, 0.5), (-wide + r, -high + r, 1)):
                    cr.arc(x, y, r, at * math.pi, (at + 0.5) * math.pi)
                cr.close_path()
                cr.set_source_rgba(*(c / 255 for c in colour), 1 if mark.ground == "voll" else 0.5)
                cr.fill()
                colour = schriften.written_on(colour)
            cr.translate(-width / 2 - layout.get_pixel_extents()[1].x, -height / 2)          # lines that break by themselves may begin further right
            if isinstance(mark, Text) and mark.ground == "ohne" and not mark.wide:
                # a thin edge, so it reads on any picture
                pango.layout_path(cr, layout)
                cr.set_source_rgba(*((0, 0, 0, 0.55) if mark.colour == (255, 255, 255) else (1, 1, 1, 0.45)))
                cr.set_line_width(size / 14)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.stroke()
            cr.set_source_rgb(*(c / 255 for c in colour))
            cr.move_to(0, 0)
            pango.show_layout(cr, layout)
        cr.restore()


def surface_of(picture):
    import cairo
    data = bytearray(picture.convert("RGBA").tobytes("raw", "BGRA"))
    return cairo.ImageSurface.create_for_data(data, cairo.FORMAT_RGB24, picture.width, picture.height, picture.width * 4)


@dataclass
class Drawing:
    """The picture being marked up, with a way back for every step."""
    picture: object
    marks: list = field(default_factory=list)
    crop: tuple = None          # left, top, right, bottom while cropping
    before: list = field(default_factory=list)
    after: list = field(default_factory=list)       # what „Rückgängig“ took back
    shape: float = None         # width : height while cropping, None: free
    board: bool = False         # no photo, an area to write on
    KEPT = 8                    # pictures kept for „Rückgängig“ (turned, cropped)

    @classmethod
    def of(cls, data):
        picture = read_picture(data)
        picture.thumbnail((MARKUP_PX, MARKUP_PX))
        return cls(picture)

    @property
    def unit(self):
        """A line's width: the same look on any picture size."""
        return min(self.picture.size) / 160

    def _remember(self):
        self.after = []
        self.before.append((self.picture, list(self.marks)))
        pictures = []
        for picture, _marks in self.before:
            if not any(picture is known for known in pictures):
                pictures.append(picture)
        while len(pictures) > self.KEPT:
            gone = pictures.pop(0)
            self.before = [step for step in self.before if step[0] is not gone]

    def add(self, mark):
        """Something new; what was set with a click lies on the photo as a whole – a click beside it would cut it in half."""
        if isinstance(mark, Text) and self.board:
            mark = self.on_board(mark)
        elif isinstance(mark, Text):
            mark = replace(mark, size=mark.size * text_factor(2 * half(mark)[0], self.picture.width))
        if isinstance(mark, PLACED):
            mark = replace(mark, at=onto_photo(mark.at, half(mark), self.picture.size))
        self._remember()
        self.marks = self.marks + [mark]

    def on_board(self, mark):
        return fitted(replace(mark, wide=mark.wide or self.picture.width * BOARD_WIDE), self.picture.height)

    def paper(self, picture):
        """Another area under the same."""
        self._remember()
        self.picture = picture

    @classmethod
    def written(cls, picture, text):
        """An area with these words on it, as they look where nobody changed them."""
        new = cls(picture, board=True)
        if text:
            new.marks = [new.usual(text)]
        return new

    def usual(self, text):
        return self.on_board(Text(text, (self.picture.width / 2, self.picture.height / 2), COLOURS[1], self.unit * BOARD_WORDS))

    @property
    def plain(self):
        """The words, if nothing was done to them: they are sent as words then. Else None."""
        if len(self.marks) != 1 or not isinstance(self.marks[0], Text):
            return "" if not self.marks else None
        return self.marks[0].text if self.marks[0] == self.usual(self.marks[0].text) else None

    @property
    def said(self):
        """All that is written, for who cannot see it."""
        return "\n".join(m.text if isinstance(m, Text) else m.emoji for m in self.marks if isinstance(m, (Text, Emoji)))

    def undo(self):
        if not self.before:
            return False
        self.after.append((self.picture, list(self.marks)))
        self.picture, self.marks = self.before.pop()
        self.crop = None
        return True

    def redo(self):
        if not self.after:
            return False
        self.before.append((self.picture, list(self.marks)))
        self.picture, self.marks = self.after.pop()
        self.crop = None
        return True

    def movable(self, x, y, kinds=(Stroke, Shape) + PLACED, hollow=True):
        """What lies there, the topmost first: whose line or frame is met; [hollow]: else the shape around this place."""
        order = [i for i in range(len(self.marks) - 1, -1, -1) if isinstance(self.marks[i], kinds)]
        return next((i for i in order if touches(self.marks[i], x, y, self.unit * 4)),
                    next((i for i in order if hollow and isinstance(self.marks[i], Shape) and not two_ends(self.marks[i]) and inside(self.marks[i], x, y)), None))

    def put(self, index, mark):
        self.marks = self.marks[:index] + [mark] + self.marks[index + 1:]
        return mark

    def reshape(self, index, mark, factor, turn):
        """Larger, smaller, turned, as seen from [mark], which it was before – between a few lines' width and twice the picture."""
        return self.put(index, reshaped(mark, factor, turn, self.unit * 4, 2 * max(self.picture.size)))

    def pull(self, index, mark, name, first, point):
        return self.put(index, pulled(mark, name, first, point, self.unit * 4, 2 * max(self.picture.size)))

    def layer(self, index, front):
        """To the very front, or behind all others. → its new place"""
        self._remember()
        rest = self.marks[:index] + self.marks[index + 1:]
        self.marks = rest + [self.marks[index]] if front else [self.marks[index]] + rest
        return len(rest) if front else 0

    def remove(self, index):
        self._remember()
        self.marks = self.marks[:index] + self.marks[index + 1:]

    def rub(self, x, y, first=True):
        """The rubber: takes away whole marks, the photo stays. [first]: the first of this stroke of the rubber – one „Rückgängig“ brings
        back all it took. → whether something went"""
        index = next((i for i in range(len(self.marks) - 1, -1, -1) if touches(self.marks[i], x, y, self.unit * 3)), None)
        if index is None:
            return False
        if first:
            self._remember()
        self.marks = self.marks[:index] + self.marks[index + 1:]
        return True

    def begin_move(self):
        self._remember()

    def move(self, index, dx, dy):
        return self.put(index, moved(self.marks[index], dx, dy))

    def begin_crop(self, shape=None):
        """The whole picture – or the largest frame of this shape in its middle; a tall picture gets the shape upright."""
        width, height = self.picture.size
        if shape and height > width:
            shape = 1 / shape
        self.shape = shape
        wide, high = (min(width, height * shape), min(height, width / shape)) if shape else (width, height)
        self.crop = ((width - wide) / 2, (height - high) / 2, (width + wide) / 2, (height + high) / 2)

    def drag_crop(self, corner, x, y):
        """[corner]: 0 top left, 1 top right, 2 bottom left, 3 bottom right – the frame never leaves the picture."""
        left, top, right, bottom = self.crop
        small = min(self.picture.size) / 10
        if corner in (0, 2):
            left = min(max(0, x), right - small)
        else:
            right = max(min(self.picture.width, x), left + small)
        if corner in (0, 1):
            top = min(max(0, y), bottom - small)
        else:
            bottom = max(min(self.picture.height, y), top + small)
        if self.shape:              # the opposite corner stays, the frame keeps its shape and within what was dragged
            wide = min(right - left, (bottom - top) * self.shape)
            high = wide / self.shape
            left, right = (right - wide, right) if corner in (0, 2) else (left, left + wide)
            top, bottom = (bottom - high, bottom) if corner in (0, 1) else (top, top + high)
        self.crop = (left, top, right, bottom)

    def crop_corner(self, x, y):
        left, top, right, bottom = self.crop
        corners = ((left, top), (right, top), (left, bottom), (right, bottom))
        return min(range(4), key=lambda c: math.hypot(corners[c][0] - x, corners[c][1] - y))

    def apply_crop(self):
        if self.crop is None:
            return
        area = tuple(round(v) for v in self.crop)
        self.crop = None
        if area == (0, 0, self.picture.width, self.picture.height):
            return
        self._remember()
        self.picture, self.marks = self.picture.crop(area), [moved(m, -area[0], -area[1]) for m in self.marks]          # they can still be changed

    def turn(self):
        from PIL import Image
        self.apply_crop()
        self._remember()
        self.marks = [with_the_photo(m, self.picture.height) for m in self.marks]
        self.picture = self.picture.transpose(Image.ROTATE_270)      # a quarter to the right

    def flat(self):
        """The picture with its marks in it."""
        if not self.marks:
            return self.picture
        import cairo
        from PIL import Image
        surface = surface_of(self.picture)
        paint_marks(cairo.Context(surface), self.marks, self.picture)
        surface.flush()
        return Image.frombuffer("RGB", self.picture.size, bytes(surface.get_data()), "raw", "BGRX", surface.get_stride(), 1)

    def overlay(self):
        """Only the marks, on nothing: a PNG as large as the picture, to be laid over a film."""
        import cairo
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, *self.picture.size)
        paint_marks(cairo.Context(surface), self.marks)
        out = io.BytesIO()
        surface.write_to_png(out)
        return out.getvalue()

    def copy(self):
        """To go on with it and still be able to give it up."""
        return replace(self, marks=list(self.marks), before=list(self.before), after=list(self.after))

    def finish(self):
        self.apply_crop()
        return jpeg(self.flat())
