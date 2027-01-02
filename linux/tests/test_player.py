"""A clip where no sound service answers: pictures all the same, and no loudspeaker is looked for."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
SCRIPT = """
import sys, time
from gi.repository import GLib
from lichat import player
loop, seen, ended = GLib.MainContext.default(), [], []
def until(what, seconds=15):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        loop.iteration(False); time.sleep(.002)
    assert what()
for _ in range(5):                                  # one after the other, let go in the middle
    p = player.Player(sys.argv[1], on_picture=seen.append); p.play()
    count = len(seen); until(lambda: len(seen) > count + 2); p.close(); p.close()
p = player.Player(sys.argv[1], on_picture=seen.append, on_ended=lambda: ended.append(1)); p.play()
until(lambda: ended); assert p.get_ended() and p.get_error() is None and p.get_duration() > 800_000; p.close()
held = player.Player(sys.argv[1], on_picture=seen.append); count = len(seen)
until(lambda: len(seen) > count); assert not held.get_playing(); held.close()      # the first picture without playing
only = player.Player(sys.argv[1]); assert only.get_error() == player.NO_SOUND; only.close()
maps = open("/proc/self/maps").read()
assert "pcm_pipewire" not in maps and "libopenal" not in maps, "looked for a loudspeaker"
print("gut")
"""
LARGE = """
import sys, time
from gi.repository import GLib
from lichat import player
seen, said = [], []
p = player.Player(sys.argv[1], on_picture=seen.append, on_refused=said.append); p.play()
end = time.monotonic() + 15
while not seen and not said and time.monotonic() < end:
    GLib.MainContext.default().iteration(False); time.sleep(.002)
print(len(seen) > 0, said == [player.TOO_LARGE] == [p.get_error()], p.get_playing()); p.close()
"""


class PlayerTest(unittest.TestCase):
    def test_without_a_sound_service(self):
        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "clip.mp4"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=25:duration=1", "-f", "lavfi",
                            "-i", "sine=duration=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(clip)], check=True)
            env = {**os.environ, "PULSE_SERVER": "none", "PYTHONPATH": str(HERE)}
            env.pop("LICHAT_LAUTSPRECHER", None)
            done = subprocess.run([sys.executable, "-W", "ignore", "-c", SCRIPT, str(clip)], env=env, capture_output=True, text=True, timeout=90)
            self.assertEqual("gut", done.stdout.strip(), done.stderr[-1500:])

    def test_a_picture_has_a_largest_size(self):
        with tempfile.TemporaryDirectory() as folder:
            for size, plays in (("4096x160", True), ("160x4096", True), ("4112x160", False), ("160x4112", False)):
                clip = Path(folder) / f"{size}.mp4"
                subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=5:duration=0.6",
                                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(clip)], check=True)
                done = subprocess.run([sys.executable, "-W", "ignore", "-c", LARGE, str(clip)], env={**os.environ, "PULSE_SERVER": "none", "PYTHONPATH": str(HERE)},
                                      capture_output=True, text=True, timeout=90)
                self.assertEqual("True False True" if plays else "False True False", done.stdout.strip(), size + done.stderr[-1500:])


if __name__ == "__main__":
    unittest.main()
