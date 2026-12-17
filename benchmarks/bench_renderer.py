"""Renderer per-frame CPU cost on a text-heavy and a moving-object scene."""

from __future__ import annotations

import sys

from common import ROOT, measure, print_json

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TESTS = ROOT / "tests"
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import parity  # noqa: E402
from phanimlib.camera.camera import Camera  # noqa: E402
from phanimlib.constants import BLUE, DOWN, RIGHT  # noqa: E402
from phanimlib.mobject.geometry import Circle  # noqa: E402
from phanimlib.mobject.svg.text_mobject import Text  # noqa: E402
from phanimlib.mobject.types.vectorized_mobject import VGroup  # noqa: E402


def run() -> dict:
    if not parity.gpu_available():
        return {"skipped": "no GPU adapter available"}

    try:
        camera = Camera(resolution=(640, 360))

        labels = VGroup(
            *(
                Text(f"line {index}: f(x) = x^2 + {index}", font_size=22)
                for index in range(12)
            )
        ).arrange(DOWN, buff=0.12)

        def text_frame():
            camera.capture(labels)

        moving = Circle(radius=0.6, fill_color=BLUE, fill_opacity=1)
        step = [0]

        def moving_frame():
            step[0] += 1
            moving.shift(RIGHT * (0.01 if step[0] % 2 else -0.01))
            camera.capture(moving)

        results = {
            "text_heavy_frame_ms": measure(text_frame, repeats=8, warmup=2),
            "moving_object_frame_ms": measure(moving_frame, repeats=8, warmup=2),
        }
        return results
    except Exception as error:
        return {"skipped": f"renderer unavailable: {error}"}


if __name__ == "__main__":
    print_json("renderer", run())
