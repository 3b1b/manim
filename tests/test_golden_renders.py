"""Compare fresh renders of the golden scenes with the recorded PNG goldens.

Tests skip cleanly when there is no GPU adapter, a required external tool is
missing, or the golden PNG has not been generated yet.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).parent
for entry in (TESTS, TESTS / "tools"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import parity
from golden_scenes import GOLDEN_SCENES
from make_goldens import GOLDENS, render_golden, scene_available

HAS_GPU = parity.gpu_available()


@unittest.skipUnless(HAS_GPU, "no GPU adapter available")
class GoldenRenderTests(unittest.TestCase):
    def test_golden_scenes_match(self):
        for spec in GOLDEN_SCENES:
            name = spec["name"]
            with self.subTest(scene=name):
                if not scene_available(spec):
                    self.skipTest(f"missing {', '.join(spec['requires'])}")
                golden_path = GOLDENS / f"{name}.png"
                if not golden_path.exists():
                    self.skipTest(f"golden PNG not recorded: {golden_path}")
                with tempfile.TemporaryDirectory() as temporary:
                    rendered = render_golden(spec, Path(temporary))
                    self.assertIsNotNone(rendered)
                    expected = parity.load_image(golden_path)
                    actual = parity.load_image(rendered)
                ok, report = parity.frames_close(expected, actual)
                self.assertTrue(ok, f"{name} differs from golden: {report}")


if __name__ == "__main__":
    unittest.main()
