"""FieldLines dipole benchmarks: fast/accurate trace, full build and refresh."""

from __future__ import annotations

import sys

import numpy as np

from common import ROOT, measure, print_json

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from phanimlib.mobject.coordinate_systems import Axes  # noqa: E402
from phanimlib.mobject.vector_field import FieldLines  # noqa: E402


def dipole_factory():
    offset = 1.5

    def dipole(coords):
        x = coords[:, 0] - offset
        y = coords[:, 1]
        x2 = coords[:, 0] + offset
        r1 = np.hypot(x, y) ** 3 + 1e-6
        r2 = np.hypot(x2, y) ** 3 + 1e-6
        return np.stack([x / r1 - x2 / r2, y / r1 - y / r2], axis=-1)

    return dipole


def build(quality: str) -> FieldLines:
    axes = Axes(x_range=(-6, 6, 1), y_range=(-4, 4, 1))
    return FieldLines(
        dipole_factory(),
        axes,
        density=0.6,
        step_size=0.1,
        color_by_magnitude=True,
        arrow_spacing=1.5,
        stroke_width=2.0,
        quality=quality,
    )


def run() -> dict:
    results = {}
    for quality in ("fast", "accurate"):
        field = build(quality)
        results[f"trace_{quality}_ms"] = measure(field.line_paths)
        results[f"build_{quality}_ms"] = measure(field.draw_lines)
        results[f"refresh_{quality}_ms"] = measure(field.refresh)
        results[f"seed_count_{quality}"] = int(len(field.seed_points))
    return results


if __name__ == "__main__":
    print_json("field_lines", run())
