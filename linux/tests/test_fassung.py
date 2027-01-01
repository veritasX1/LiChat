"""Android and Ubuntu name the same version: the app takes an update only if the package names the one that was offered."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "linux"))

from lichat import VERSION  # noqa: E402


class Fassung(unittest.TestCase):
    def test_both_apps_name_the_same(self):
        gradle = (ROOT / "android/app/build.gradle.kts").read_text()
        self.assertEqual(re.findall(r'^\s*versionName = "([0-9.]+)"', gradle, re.M), [VERSION])


if __name__ == "__main__":
    unittest.main()
