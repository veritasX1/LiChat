"""No test ever opens this computer's camera or microphone (29.12.: one did, because it named its test picture too late). Loaded before anything of LiChat.

Two locks: what LiChat asks for by itself is a test source; and whoever names a real one all the same ends the whole test before it is even built."""
import os
import re

os.environ.setdefault("LICHAT_KAMERA", "videotestsrc is-live=true")
os.environ.setdefault("LICHAT_MIKROFON", "audiotestsrc is-live=true wave=silence")

import verschluckt  # noqa: E402,F401  and no error is only printed
import gi  # noqa: E402

gi.require_version("Gst", "1.0")
from gi.repository import Gst  # noqa: E402

REAL = re.compile(r"\b(v4l2\w*src|libcamerasrc|pipewiresrc|pulsesrc|alsasrc|osssrc|oss4src|jackaudiosrc|openalsrc|auto(audio|video)src|uvch264src)\b")


def locked(build):
    def only(line, *more):
        real = REAL.search(str(line))
        given = re.search(r"v4l2src device=(\S+)", str(line))          # a camera that is not there may be asked for: how LiChat says so is tested
        if real and not (given and len(REAL.findall(str(line))) == 1 and not os.path.lexists(given.group(1))):
            print(f"ABGEBROCHEN: Der Test wollte „{real.group()}“ öffnen, Kamera oder Mikrofon dieses Computers.", flush=True)
            os._exit(9)                          # no exception: LiChat could catch it and go on
        return build(line, *more)
    return only


if not getattr(Gst, "nie_echt", False):
    Gst.nie_echt = True
    for name in ("parse_launch", "parse_launch_full", "parse_bin_from_description", "parse_bin_from_description_full"):
        setattr(Gst, name, locked(getattr(Gst, name)))
    Gst.ElementFactory.make = locked(Gst.ElementFactory.make)
    Gst.ElementFactory.find = locked(Gst.ElementFactory.find)
