"""Timeline snapshot and seek benchmark on a busy scene."""

from __future__ import annotations

import sys

from common import ROOT, measure, print_json

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from phanimlib.constants import BLUE, RIGHT, UP  # noqa: E402
from phanimlib.mobject.geometry import Square  # noqa: E402
from phanimlib.mobject.types.vectorized_mobject import VGroup  # noqa: E402
from phanimlib.mobject.value_tracker import ValueTracker  # noqa: E402
from phanimlib.scene.scene import Scene, SceneState  # noqa: E402
from phanimlib.utils.rate_functions import linear  # noqa: E402


class BusyScene(Scene):
    def construct(self):
        shapes = VGroup(
            *(
                Square(side_length=0.3)
                .set_fill(BLUE, 0.6)
                .move_to([(index % 10 - 4.5) * 0.6, (index // 10 - 2.5) * 0.5, 0])
                for index in range(60)
            )
        )
        tracker = ValueTracker(0.0)
        self.shapes = shapes
        self.tracker = tracker
        self.add(shapes, tracker)
        self.play(
            shapes.animate.shift(RIGHT * 1.5 + UP * 0.2),
            tracker.animate.set_value(1.0),
            run_time=1.0,
            rate_func=linear,
        )


def build_scene() -> BusyScene:
    scene = BusyScene(
        camera_config={"fps": 10},
        file_writer_config={"write_to_movie": False, "quiet": True},
    )
    scene.setup()
    scene.timeline.begin_recording()
    scene.construct()
    scene.timeline.finish_recording()
    return scene


def run() -> dict:
    scene = build_scene()
    results = {
        "recorded_frames": len(scene.timeline.frames),
        "mobject_count": len(scene.mobjects),
        "record_state_ms": measure(lambda: SceneState(scene), repeats=5, warmup=1),
        "seek_restore_ms": measure(lambda: scene.seek(0.5), repeats=5, warmup=1),
        "seek_end_ms": measure(lambda: scene.seek(0.95), repeats=5, warmup=1),
    }
    return results


if __name__ == "__main__":
    print_json("timeline", run())
