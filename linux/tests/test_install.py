"""install.sh says in one sentence that this Ubuntu is too old, and changes nothing then (cc5b47c2): python3 -m unittest test_install"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "install.sh"


class Install(unittest.TestCase):
    def run_it(self, **more):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        done = subprocess.run(["sh", str(SCRIPT)], env={"PATH": os.environ["PATH"], "HOME": home.name, "PYTHONDONTWRITEBYTECODE": "1"} | more, capture_output=True, text=True, timeout=60)
        return done, sorted(p.name for p in Path(home.name).rglob("*") if p.is_file())

    def test_here_it_is_set_up(self):
        done, files = self.run_it()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("lichat", files)
        self.assertIn("io.github.veritasx1.LiChat.desktop", files)

    def test_too_old(self):
        """An older libadwaita, set up as a stand-in, and none at all: each with its own reason, never the other one's."""
        ubuntu, package = "Ubuntu 26.04 oder neuer", "gir1.2-adw-1"
        for old, says, never in (("class Adw: pass\nclass Gtk: pass\n", ubuntu, package), ("", package, ubuntu)):
            with tempfile.TemporaryDirectory() as folder:
                gi = Path(folder) / "gi"
                gi.mkdir()
                (gi / "__init__.py").write_text("def require_version(*_): pass\n")
                (gi / "repository.py").write_text(old)
                done, files = self.run_it(PYTHONPATH=folder)
            self.assertEqual((done.returncode, files), (1, []))
            self.assertIn(says, done.stderr)
            self.assertNotIn(never, done.stderr)
            self.assertNotIn("Traceback", done.stderr)


if __name__ == "__main__":
    unittest.main()
