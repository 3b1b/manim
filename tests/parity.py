"""Parity helpers for the gradual Rust engine port.

CPU helpers compare arrays and rendered frames. Scene helpers run the current
Python CLI or build a scene in-process for frame capture. Tests that need a GPU
skip when no adapter is available.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def array_report(expected, actual, *, rtol=1e-9, atol=1e-9) -> dict:
    """Compare two arrays and return absolute and relative difference details."""
    left = np.asarray(expected)
    right = np.asarray(actual)
    report = {
        "shapes_match": left.shape == right.shape,
        "expected_shape": list(left.shape),
        "actual_shape": list(right.shape),
    }
    if left.shape != right.shape:
        report.update(
            {
                "close": False,
                "max_abs_diff": float("inf"),
                "max_rel_diff": float("inf"),
                "mismatched": None,
            }
        )
        return report
    if not (np.issubdtype(left.dtype, np.number) and np.issubdtype(right.dtype, np.number)):
        report.update({"close": bool(np.array_equal(left, right)), "max_abs_diff": None})
        return report
    left64 = left.astype(np.float64)
    right64 = right.astype(np.float64)
    diff = np.abs(left64 - right64)
    finite = np.isfinite(left64) & np.isfinite(right64)
    abs_diff = float(diff[finite].max()) if finite.any() else 0.0
    scale = np.maximum(np.abs(left64), np.abs(right64))
    relative = np.zeros_like(diff)
    np.divide(diff, scale, out=relative, where=(scale > 0) & finite)
    rel_diff = float(relative[finite].max()) if finite.any() else 0.0
    close = bool(
        np.allclose(left64, right64, rtol=rtol, atol=atol, equal_nan=True)
    )
    mismatched = int((~np.isclose(left64, right64, rtol=rtol, atol=atol, equal_nan=True)).sum())
    report.update(
        {
            "close": close,
            "max_abs_diff": abs_diff,
            "max_rel_diff": rel_diff,
            "mismatched": mismatched,
        }
    )
    return report


def arrays_close(expected, actual, *, rtol=1e-9, atol=1e-9) -> bool:
    """True when two arrays agree within the given tolerances."""
    return array_report(expected, actual, rtol=rtol, atol=atol)["close"]


def frame_metrics(expected, actual, *, threshold=2 / 255.0) -> dict:
    """Compare two RGB/RGBA frames with mean, max and bad-pixel fraction."""
    left = np.asarray(expected, dtype=np.int16)
    right = np.asarray(actual, dtype=np.int16)
    report = {
        "shapes_match": left.shape == right.shape,
        "expected_shape": list(left.shape),
        "actual_shape": list(right.shape),
    }
    if left.shape != right.shape:
        report.update(
            {
                "mean_abs_diff": float("inf"),
                "max_abs_diff": float("inf"),
                "fraction_over_threshold": float("inf"),
                "threshold": threshold,
            }
        )
        return report
    # Ignore alpha when both frames carry it; compare RGB channels like the renderer.
    if left.ndim == 3 and left.shape[2] == 4:
        left = left[:, :, :3]
        right = right[:, :, :3]
    left = left.astype(np.float64) / 255.0
    right = right.astype(np.float64) / 255.0
    diff = np.abs(left - right)
    per_pixel = diff.max(axis=2) if diff.ndim == 3 else diff
    mean_abs = float(diff.mean())
    max_abs = float(diff.max())
    fraction = float((per_pixel > threshold).mean())
    report.update(
        {
            "mean_abs_diff": mean_abs,
            "max_abs_diff": max_abs,
            "fraction_over_threshold": fraction,
            "threshold": threshold,
        }
    )
    return report


def frames_close(
    expected,
    actual,
    *,
    mean_tolerance=4 / 255.0,
    max_tolerance=24 / 255.0,
    bad_fraction=0.01,
    threshold=8 / 255.0,
) -> tuple[bool, dict]:
    """Compare frames with the tolerances used by golden-image checks."""
    report = frame_metrics(expected, actual, threshold=threshold)
    if not report["shapes_match"]:
        return False, report
    ok = (
        report["mean_abs_diff"] <= mean_tolerance
        and report["max_abs_diff"] <= max_tolerance
        and report["fraction_over_threshold"] <= bad_fraction
    )
    return ok, report


def load_image(path) -> np.ndarray:
    """Load an image as an RGB uint8 array."""
    return np.asarray(Image.open(path).convert("RGB"), dtype=np.uint8)


def gpu_available() -> bool:
    """Best-effort check for a usable wgpu adapter, without creating a window."""
    try:
        import wgpu

        adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
        return adapter is not None
    except Exception:
        return False


def render_scene(
    scene_file,
    scene_name: str,
    output_dir,
    *,
    still: bool = True,
    quality: str = "l",
    extra_args=(),
    timeout: float | None = None,
) -> Path | None:
    """Render a scene through the current CLI and return the written file."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    quality_flags = {"l": "-l", "m": "-m", "hd": "--hd", "uhd": "--uhd"}
    command = [
        sys.executable,
        "-m",
        "phanimlib",
        str(scene_file),
        scene_name,
        "-w",
        quality_flags[quality],
        "--video_dir",
        str(output_dir),
    ]
    if still:
        command.append("-s")
    command.extend(extra_args)
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    written = sorted(
        path
        for path in output_dir.glob(f"{scene_name}.*")
        if path.suffix.lower() in (".png", ".mp4", ".mov", ".gif")
    )
    if not written:
        raise RuntimeError(
            f"Scene {scene_name} wrote no file (exit {result.returncode}).\n"
            f"stdout:\n{result.stdout[-1500:]}\nstderr:\n{result.stderr[-1500:]}"
        )
    return written[0]


def run_scene(scene_file, scene_name: str, *extra_args, timeout: float | None = None):
    """Run the CLI for a scene and return the completed process."""
    return subprocess.run(
        [sys.executable, "-m", "phanimlib", str(scene_file), scene_name, *extra_args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
