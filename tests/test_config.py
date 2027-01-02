from argparse import Namespace
from pathlib import Path

from addict import Dict

from manimlib.config import get_output_directory


def test_mirror_module_path_without_prefix():
    args = Namespace(file="code.py", video_dir=None)
    config = Dict(directories=dict(output="videos", mirror_module_path=True))

    assert get_output_directory(args, config) == Path("videos/code")


def test_mirror_module_path_with_prefix(tmp_path):
    args = Namespace(file=str(tmp_path / "scenes" / "code.py"), video_dir="out")
    config = Dict(directories=dict(
        mirror_module_path=True,
        removed_mirror_prefix=str(tmp_path),
    ))

    assert get_output_directory(args, config) == Path("out/scenes/code")


def test_mirror_module_path_outside_prefix(tmp_path):
    args = Namespace(file=str(tmp_path / "scenes-old" / "part.1.py"), video_dir="out")
    config = Dict(directories=dict(
        mirror_module_path=True,
        removed_mirror_prefix=str(tmp_path / "scenes"),
    ))

    assert get_output_directory(args, config) == Path("out/part.1")
