"""Render the golden scenes into ``tests/goldens/``.

Run from the repository root with a GPU available:

    uv run python tests/tools/make_goldens.py
    uv run python tests/tools/make_goldens.py --only TextGolden FieldLinesGolden
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import shutil
import sys
import tempfile
from pathlib import Path

TESTS = Path(__file__).resolve().parent.parent
ROOT = TESTS.parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import parity
from golden_scenes import GOLDEN_SCENES

GOLDENS = TESTS / "goldens"
SCENES_FILE = TESTS / "golden_scenes.py"


def requirement_available(name: str) -> bool:
    if name == "typst":
        return importlib.util.find_spec("typst") is not None
    return shutil.which(name) is not None


def scene_available(spec: dict) -> bool:
    return all(requirement_available(name) for name in spec["requires"])


def render_seek_scene(scene_cls, seek_time: float, output_path: Path) -> None:
    scene = scene_cls(
        camera_config={"resolution": (480, 270)},
        file_writer_config={"write_to_movie": False, "quiet": True},
    )
    scene.setup()
    scene.timeline.begin_recording()
    scene.construct()
    scene.timeline.finish_recording()
    scene.seek(seek_time)
    scene.camera.animation_time = scene.time
    scene.camera.capture(*scene.mobjects)
    scene.camera.get_image().save(output_path)
    try:
        scene.timeline.close_audio()
    except Exception:
        pass


def render_golden(spec: dict, output_dir: Path) -> Path | None:
    name = spec["name"]
    target = output_dir / f"{name}.png"
    if spec.get("kind") == "seek":
        module = importlib.import_module("golden_scenes")
        scene_cls = getattr(module, name)
        render_seek_scene(scene_cls, float(spec["seek_time"]), target)
        return target
    with tempfile.TemporaryDirectory() as temporary:
        rendered = parity.render_scene(
            SCENES_FILE,
            name,
            temporary,
            still=True,
            quality="l",
        )
        if rendered is None:
            return None
        if rendered.suffix.lower() != ".png":
            print(f"  {name}: rendered {rendered.name}, expected a PNG")
            return None
        output_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(rendered), target)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="+", default=[])
    parser.add_argument("--out", default=str(GOLDENS))
    args = parser.parse_args()

    if not parity.gpu_available():
        print("No GPU adapter available; golden scenes were not generated.")
        return 1

    output_dir = Path(args.out)
    output_dir.mkdir(parents=True, exist_ok=True)
    selected = [
        spec
        for spec in GOLDEN_SCENES
        if not args.only or spec["name"] in args.only
    ]
    failures = []
    for spec in selected:
        name = spec["name"]
        if not scene_available(spec):
            print(f"  {name:30s} skipped (missing {', '.join(spec['requires'])})")
            continue
        try:
            path = render_golden(spec, output_dir)
            if path is None:
                failures.append(name)
                print(f"  {name:30s} FAILED")
            else:
                print(f"  {name:30s} wrote {path}")
        except Exception as error:
            failures.append(name)
            print(f"  {name:30s} FAILED: {error}")
    if failures:
        print(f"{len(failures)} failed: {', '.join(failures)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
