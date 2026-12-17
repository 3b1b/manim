"""Rust-backed tracing facade helpers for ``FieldLines``.

The Python class keeps all mobject state and line/arrow writes. This module
only configures the Rust solver state and converts the returned flat arrays
back to NumPy path and magnitude arrays.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from phanimlib.mobject.vector_field import FieldLines


def _configure_state(owner: "FieldLines"):
    from phanimlib import _phanim

    affine = owner._affine_mapping
    if affine is None:
        return None
    basis_t, pinv_t, point_offset, coord_offset = affine
    args = (
        owner.quality == "fast",
        float(owner.step_size),
        int(owner.max_steps),
        None if owner.max_length is None else float(owner.max_length),
        float(owner.min_magnitude),
        np.ascontiguousarray(owner.range_low, dtype=np.float64),
        np.ascontiguousarray(owner.range_high, dtype=np.float64),
        np.ascontiguousarray(basis_t, dtype=np.float64),
        np.ascontiguousarray(pinv_t, dtype=np.float64),
        np.ascontiguousarray(point_offset, dtype=np.float64),
        np.ascontiguousarray(coord_offset, dtype=np.float64),
    )
    state = getattr(owner, "_rust_state", None)
    if state is None:
        state = _phanim.FieldLinesState(*args)
        owner._rust_state = state
    else:
        state.configure(*args)
    return state


def trace_rows_rust(
    owner: "FieldLines",
    initial_points: np.ndarray,
    signs: np.ndarray,
    step_abs_override: float | None = None,
):
    """Trace rows with the Rust solver and return Python path/magnitude lists."""
    state = _configure_state(owner)
    if state is None:
        raise ValueError("Rust FieldLines tracing needs an affine coordinate map")
    points = np.ascontiguousarray(initial_points, dtype=np.float64)
    sign_array = np.ascontiguousarray(signs, dtype=np.float64)
    lowered = getattr(owner, "_lowered_field", None)
    if lowered is not None:
        bindings = lowered.evaluate_bindings()
        flat_paths, magnitudes = state.trace_compiled(
            lowered.program,
            bindings,
            points,
            sign_array,
            step_abs_override,
        )
    else:
        func = owner.func

        def callback(coords):
            out = np.asarray(func(coords), dtype=np.float64)
            if out.ndim == 1:
                out = out[np.newaxis, :]
            return out

        flat_paths, magnitudes = state.trace_callback(
            callback,
            points,
            sign_array,
            step_abs_override,
        )
    paths = [
        np.asarray(path, dtype=np.float64).reshape(-1, 3)
        for path in flat_paths
    ]
    values = [np.asarray(value, dtype=np.float64) for value in magnitudes]
    return paths, values
