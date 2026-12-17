import json
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).parent / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from public_api_snapshot import FIXTURE_PATH, build_snapshot


def _first_difference(expected, actual, path="snapshot"):
    if type(expected) is not type(actual):
        return f"{path}: expected {type(expected).__name__}, got {type(actual).__name__}"
    if isinstance(expected, dict):
        for key in sorted(set(expected) | set(actual)):
            child = f"{path}.{key}"
            if key not in expected:
                return f"{child}: new key {actual[key]!r}"
            if key not in actual:
                return f"{child}: missing key (was {expected[key]!r})"
            difference = _first_difference(expected[key], actual[key], child)
            if difference:
                return difference
        return None
    if isinstance(expected, list):
        if len(expected) != len(actual):
            missing = sorted(set(expected) - set(actual), key=str)
            extra = sorted(set(actual) - set(expected), key=str)
            if missing or extra:
                return f"{path}: missing {missing!r}, extra {extra!r}"
            return f"{path}: expected length {len(expected)}, got {len(actual)}"
        for index, (left, right) in enumerate(zip(expected, actual)):
            difference = _first_difference(left, right, f"{path}[{index}]")
            if difference:
                return difference
        return None
    if expected != actual:
        return f"{path}: expected {expected!r}, got {actual!r}"
    return None


class PublicApiFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with FIXTURE_PATH.open(encoding="utf-8") as file:
            cls.fixture = json.load(file)
        cls.current = build_snapshot()

    def test_fixture_file_is_current(self):
        difference = _first_difference(self.fixture, self.current)
        self.assertIsNone(
            difference,
            "Public API changed. Update tests/fixtures/public_api.json with "
            "tests/tools/record_public_api.py only when the change is deliberate.\n"
            + str(difference),
        )

    def test_snapshot_has_core_sections(self):
        for section in ("package", "modules", "classes", "constants", "example_scenes"):
            self.assertIn(section, self.current)
        self.assertIn("phanimlib.scene.scene.Scene", self.current["classes"])
        self.assertIn("FieldLines", self.current["example_scenes"]["public_names_used"])


if __name__ == "__main__":
    unittest.main()
