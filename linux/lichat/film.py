"""A video before it is sent (e3d7d0fd): one picture of it and how long it is, made by ffmpeg. Nothing leaves the computer, nothing stays on the disk."""
import json
import mimetypes
import subprocess

FROM_FILES = ("-protocol_whitelist", "file")


def is_video(name):
    return (mimetypes.guess_type(str(name))[0] or "").startswith("video/")


def look(path, side=640):
    """(a JPEG at most [side] px, seconds). None for what cannot be found out: such a video still goes, only without a picture. Takes a moment."""
    seconds = picture = None
    try:
        told = subprocess.run(["ffprobe", "-v", "error", *FROM_FILES, "-show_entries", "format=duration", "-of", "json", f"file:{path}"], capture_output=True, timeout=20)
        seconds = float(json.loads(told.stdout)["format"]["duration"])
        seconds = seconds if 0 < seconds < 1e6 else None
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        pass
    # a little into it, because the first picture is often black; upright, as ffmpeg turns it by itself
    for start in dict.fromkeys((min(1.0, (seconds or 0) / 4), 0)):
        try:
            made = subprocess.run(["ffmpeg", "-v", "error", *FROM_FILES, "-ss", f"{start:.2f}", "-i", f"file:{path}", "-map", "0:v:0", "-frames:v", "1", "-map_metadata", "-1",
                                   "-vf", f"scale='min({side},iw)':'min({side},ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
                                   "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "-"], capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            break
        if made.stdout[:2] == b"\xff\xd8":
            picture = made.stdout
            break
    return picture, seconds


def clock(seconds):
    whole = int(round(seconds or 0))
    return f"{whole // 3600}:{whole // 60 % 60:02d}:{whole % 60:02d}" if whole >= 3600 else f"{whole // 60}:{whole % 60:02d}"
