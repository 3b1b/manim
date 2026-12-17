"""Shared structured-record layout descriptor and WGSL code generation.

The descriptor is the single source of truth for both the data offset
constants and the uniform block struct.  When the Rust core is active, the
descriptor is validated and rendered by ``phanim_core::layout::LayoutSpec``.
"""

from __future__ import annotations

import json

import numpy as np

BLOCK_MEMBER_TYPES = {1: "f32", 2: "vec2f", 3: "vec3f", 4: "vec4f", 16: "mat4x4f"}


def _kind_name(dtype: np.dtype) -> str:
    kind = dtype.kind
    size = dtype.itemsize
    table = {
        ("f", 2): "f16",
        ("f", 4): "f32",
        ("f", 8): "f64",
        ("i", 1): "i8",
        ("i", 2): "i16",
        ("i", 4): "i32",
        ("u", 1): "u8",
        ("u", 2): "u16",
        ("u", 4): "u32",
    }
    try:
        return table[(kind, size)]
    except KeyError as exc:
        raise ValueError(f"unsupported field dtype {dtype!r}") from exc


def dtype_to_descriptor(dtype: np.dtype) -> dict:
    """Build a JSON-serialisable layout descriptor from a structured dtype."""
    dtype = np.dtype(dtype)
    if dtype.names is None:
        raise ValueError("layout requires a structured numpy dtype")
    fields = []
    for name in dtype.names:
        field_dtype, offset = dtype.fields[name][:2]
        if field_dtype.subdtype is not None:
            base, subshape = field_dtype.subdtype
            shape = [int(v) for v in subshape]
        else:
            base = field_dtype
            shape = [int(v) for v in field_dtype.shape]
        fields.append({
            "name": str(name),
            "offset": int(offset),
            "size": int(field_dtype.itemsize),
            "shape": shape,
            "kind": _kind_name(base),
        })
    return {"record_size": int(dtype.itemsize), "fields": fields}


def _rust_core():
    from phanimlib import _engine

    if not _engine.core_enabled():
        return None
    from phanimlib import _phanim

    return _phanim


def describe_layout(dtype: np.dtype) -> dict:
    """Return a validated layout descriptor for a structured dtype."""
    descriptor = dtype_to_descriptor(dtype)
    core = _rust_core()
    if core is not None:
        core.layout_validate(json.dumps(descriptor, separators=(",", ":")))
    return descriptor


def _python_data_layout_code(descriptor: dict) -> str:
    lines = [f"const DATA_STRIDE: u32 = {descriptor['record_size'] // 4}u;"]
    for field in descriptor["fields"]:
        lines.append(
            f"const DATA_OFFSET_{field['name']}: u32 = {field['offset'] // 4}u;"
        )
    return "\n".join(lines)


def _python_uniform_block_code(descriptor: dict) -> str:
    lines = []
    for field in descriptor["fields"]:
        name = field["name"]
        if name.startswith("_"):
            continue
        shape = field["shape"]
        if len(shape) == 2:
            count, size = shape
            lines.append(f"    {name}: array<{BLOCK_MEMBER_TYPES[size]}, {count}>,")
        else:
            size = shape[0] if shape else 1
            lines.append(f"    {name}: {BLOCK_MEMBER_TYPES[size]},")
    return "\n".join(lines)


def layout_codes(dtype: np.dtype) -> tuple[str, str]:
    """Return ``(data_layout_code, uniform_block_code)`` for *dtype*."""
    descriptor = dtype_to_descriptor(dtype)
    core = _rust_core()
    if core is not None:
        data_code, uniform_code = core.layout_codes(
            json.dumps(descriptor, separators=(",", ":"))
        )
        return data_code, uniform_code
    return (
        _python_data_layout_code(descriptor),
        _python_uniform_block_code(descriptor),
    )


def data_layout_code(dtype: np.dtype) -> str:
    return layout_codes(dtype)[0]


def uniform_block_code(dtype: np.dtype) -> str:
    return layout_codes(dtype)[1]
