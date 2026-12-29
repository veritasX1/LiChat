"""The lock itself: python3 -m unittest test_nie_echt. Each try in a program of its own, and with PULSE_SERVER=none, should the lock ever fail."""
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run(code, **env):
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("LICHAT_")}, "PULSE_SERVER": "none", "PYTHONPATH": f"{HERE.parent}:{HERE}:{HERE.parents[1] / 'server'}", **env}
    made = subprocess.run([sys.executable, "-W", "ignore", "-c", code], cwd=HERE, env=env, capture_output=True, text=True, timeout=60)
    return made.returncode, made.stdout


class Lock(unittest.TestCase):
    def test_wrong_on_purpose(self):
        """A real source named on purpose: over before it is built. fakesink instead of a real one would do no harm: nothing gets that far."""
        for call in ('Gst.parse_launch("v4l2src ! fakesink")', 'Gst.parse_bin_from_description("pulsesrc ! fakesink", True)', 'Gst.ElementFactory.make("pipewiresrc")',
                     'Gst.ElementFactory.make("autoaudiosrc", "x")'):
            code, said = run(f"import nie_echt\nfrom gi.repository import Gst\nGst.init(None)\nprint('davor', flush=True)\ntry:\n    {call}\nexcept BaseException: pass\nprint('danach')")
            self.assertEqual((code, said.split("\n")[0], "danach" in said, "ABGEBROCHEN" in said), (9, "davor", False, True), call)

    def test_what_lichat_opens(self):
        """The camera and the microphone of LiChat itself, set to the real ones."""
        for code, env in (("from lichat import rund\nrund.Camera(print, print).look()", {"LICHAT_KAMERA": "v4l2src"}), ("from lichat import recorder\nrecorder.Recorder().start()", {"LICHAT_MIKROFON": "pulsesrc"}),
                          ("from gi.repository import Gst\nfrom lichat import licht\nGst.init(None)\nGst.parse_launch(licht.Rechner.SOURCE)", {}),
                          ("from gi.repository import Gst\nGst.init(None)\nGst.parse_launch('v4l2src device=/dev/null ! fakesink')", {})):
            back = run("import nie_echt\nimport lichat.account\n" + code, **env)
            self.assertEqual((back[0], "ABGEBROCHEN" in back[1]), (9, True), (code, back))

    def test_a_camera_that_is_not_there(self):
        self.assertEqual(run("import nie_echt\nfrom gi.repository import Gst\nGst.init(None)\nGst.parse_launch('v4l2src device=/dev/gibt-es-nicht ! fakesink')\nprint('gut')"), (0, "gut\n"))

    def test_by_itself_a_test_source(self):
        code, said = run("import nie_echt\nfrom lichat import recorder, rund, ton\nprint(rund.CAMERA.split()[0], recorder.SOURCE.split()[0], ton.SOURCE.split()[0])")
        self.assertEqual((code, said.strip()), (0, "videotestsrc audiotestsrc audiotestsrc"))

    def test_every_window_test_has_it(self):
        """Before the first line that loads LiChat."""
        for path in sorted(HERE.glob("test_gui*.py")):
            self.assertTrue(self.has(path.stem), path.name)

    def has(self, name):
        """The first of our own modules it loads is the lock, or one that has it first."""
        text = (HERE / f"{name}.py").read_text(encoding="utf-8")
        first = next(found for line in text.splitlines() if (found := re.match(r"(?:from|import) (test_\w+|lichat|nie_echt)", line))).group(1)
        return first == "nie_echt" or first.startswith("test_") and self.has(first)


if __name__ == "__main__":
    unittest.main()
