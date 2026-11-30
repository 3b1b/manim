import importlib.util
from pathlib import Path

module_path = Path(__file__).parents[1] / "manimlib" / "utils" / "iterables.py"
spec = importlib.util.spec_from_file_location("iterables_under_test", module_path)
iterables = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iterables)


def test_make_even_with_empty_sequence():
    assert iterables.make_even([], [1, 2, 3]) == ([], [])
    assert iterables.make_even([1, 2, 3], []) == ([], [])


def test_make_even_with_both_empty():
    assert iterables.make_even([], []) == ([], [])
