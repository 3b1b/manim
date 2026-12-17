"""ImplicitSurface rebuild benchmarks: gyroid 32 and 96^3, trefoil 44."""

from __future__ import annotations

import sys

import numpy as np

from common import ROOT, measure, print_json

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from phanimlib.mobject.implicit_surface import ImplicitSurface  # noqa: E402


def gyroid(x, y, z):
    return (
        np.sin(x) * np.cos(y)
        + np.sin(y) * np.cos(z)
        + np.sin(z) * np.cos(x)
    )


def trefoil_factory(samples: int = 120, tube_radius: float = 0.55):
    def trefoil(x, y, z):
        t = np.linspace(0, 2 * np.pi, samples, endpoint=False)
        curve = np.stack(
            [
                (2 + np.cos(3 * t)) * np.cos(2 * t),
                (2 + np.cos(3 * t)) * np.sin(2 * t),
                np.sin(3 * t),
            ],
            axis=-1,
        )
        nearest = np.full(np.broadcast(x, y, z).shape, np.inf)
        for px, py, pz in curve:
            nearest = np.minimum(
                nearest, (x - px) ** 2 + (y - py) ** 2 + (z - pz) ** 2
            )
        return nearest - tube_radius**2

    return trefoil


def make_surface(func, resolution: int) -> ImplicitSurface:
    ImplicitSurface.clear_cache()
    return ImplicitSurface(
        func,
        x_range=(-np.pi, np.pi),
        y_range=(-np.pi, np.pi),
        z_range=(-np.pi, np.pi),
        resolution=resolution,
    )


def run() -> dict:
    results = {}
    results["gyroid_32_rebuild_ms"] = measure(
        lambda: make_surface(gyroid, 32), repeats=5, warmup=1
    )
    results["gyroid_96_kernel_ms"] = measure(
        lambda: make_surface(gyroid, 96), repeats=2, warmup=0
    )
    trefoil = trefoil_factory()
    results["trefoil_44_rebuild_ms"] = measure(
        lambda: ImplicitSurface(
            trefoil,
            x_range=(-3.6, 3.6),
            y_range=(-3.6, 3.6),
            z_range=(-3.6, 3.6),
            resolution=44,
        ),
        repeats=2,
        warmup=0,
    )
    return results


if __name__ == "__main__":
    print_json("implicit_surface", run())
