"""Which part of a photo becomes a profile picture (afaa478e), like „Bewegen und skalieren“ on an iPhone. The photo always fills the circle.
Android has the same in core/Ausschnitt.kt; both are checked against shared/ausschnitt/faelle.json."""
import math
from typing import NamedTuple

ZOOM_MAX = 5


class Crop(NamedTuple):
    """The middle as a share of the upright photo, and how much larger than „just fills the circle“."""
    x: float = 0.5
    y: float = 0.5
    zoom: float = 1.0

    def side(self, wide, high):
        """How much of the photo is across the circle, in its own dots."""
        return min(wide, high) / self.zoom

    def inside(self, wide, high):
        zoom = min(max(self.zoom, 1.0), ZOOM_MAX)
        half = min(wide, high) / zoom / 2
        return Crop(min(max(self.x, half / wide), 1 - half / wide), min(max(self.y, half / high), 1 - half / high), zoom)

    def moved(self, wide, high, across, down):
        """The photo is pulled, in circles (1 = as far as the circle is wide)."""
        side = self.side(wide, high)
        return Crop(self.x - across * side / wide, self.y - down * side / high, self.zoom).inside(wide, high)

    def larger(self, wide, high, by, across=0.0, down=0.0):
        """What is under the pointer stays there; it is that far from the middle, in circles."""
        zoom = min(max(self.zoom * by, 1.0), ZOOM_MAX)
        less = self.side(wide, high) - min(wide, high) / zoom
        return Crop(self.x + across * less / wide, self.y + down * less / high, zoom).inside(wide, high)

    def square(self, wide, high):
        """(left, top, side) in whole dots of the upright photo."""
        kept = self.inside(wide, high)
        side = max(1, math.floor(kept.side(wide, high) + 1e-6))
        return tuple(min(max(math.floor(middle * size - side / 2 + 1e-6), 0), size - side) for middle, size in ((kept.x, wide), (kept.y, high))) + (side,)
