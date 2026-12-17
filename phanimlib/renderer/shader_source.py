from __future__ import annotations

import os
import re
from functools import lru_cache

from phanimlib.renderer.uniform_block import uniform_block_code
from phanimlib.utils.directories import get_shader_dir
from phanimlib.utils.file_ops import find_file

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Sequence
    import numpy as np


"""
Where a shader finds each thing it reads, grouped by how often it changes. These numbers are
the contract between the source generated here and the bind groups the renderer sets: a shader
declares them in the inserts, and what is below is what those agree with.
"""
FRAME_GROUP = 0
MOBJECT_GROUP = 1
RESOURCE_GROUP = 2
# Within the resource group: a mobject's records first, then a sampler and a texture for each
# image its kind names, see texture_binding_code
DATA_BINDING = 0
SAMPLER_BINDING = 1
FIRST_TEXTURE_BINDING = 2


def get_shader_code(
    filename: str,
    data_dtype: np.dtype,
    uniform_dtype: np.dtype,
    texture_names: tuple[str, ...] = (),
    texture_kinds: tuple[str, ...] = (),
) -> str | None:
    """
    Reads a shader from file, filling in what its source depends on about the mobject it will
    be drawing: where the fields of a record sit, what it holds for the whole of itself, and
    which binding each image it named is at.

    Called once per kind of mobject, when its material is built, so nothing here is cached
    beyond the reading of the files themselves.
    """
    code = read_shader_file(filename)
    if code is None:
        return None
    return (
        code
        .replace("// DATA_LAYOUT", data_layout_code(data_dtype))
        .replace("// MOBJECT_UNIFORMS", uniform_block_code(uniform_dtype))
        .replace("// TEXTURES", texture_binding_code(texture_names, texture_kinds))
    )


def data_layout_code(dtype: np.dtype) -> str:
    """
    Where each field of a record sits, in floats, for a shader to index by. No shader is handed
    vertex attributes: each reads the records of its buffer itself, as a flat array of floats,
    see inserts/read_data.wgsl.
    """
    from phanimlib._engine.layout import data_layout_code as _layout_code

    return _layout_code(dtype)


# What an image is declared as in a shader, and how its view is bound, see
# renderer.texture.TextureSource.kind
TEXTURE_KINDS = {
    "2d": ("texture_2d<f32>", "2d"),
    "2d-array": ("texture_2d_array<f32>", "2d-array"),
}


def texture_binding_code(
    texture_names: tuple[str, ...], texture_kinds: tuple[str, ...] = (),
) -> str:
    """
    How a shader declares the images its kind of mobject named, and the sampler they share,
    each from the binding it was actually put in and as whatever its kind says: one image, or
    a stack the shader picks from.
    """
    if not texture_names:
        return ""
    kinds = texture_kinds or ("2d",) * len(texture_names)
    lines = [f"@group({RESOURCE_GROUP}) @binding({SAMPLER_BINDING}) "
             f"var image_sampler: sampler;"]
    lines += [
        f"@group({RESOURCE_GROUP}) @binding({FIRST_TEXTURE_BINDING + index}) "
        f"var {name}: {TEXTURE_KINDS[kind][0]};"
        for index, (name, kind) in enumerate(zip(texture_names, kinds))
    ]
    return "\n".join(lines)


@lru_cache()
def read_shader_file(filename: str) -> str | None:
    """The source of one shader, with the files it names by "#INSERT" pasted into it"""
    if not filename:
        return None

    try:
        filepath = find_file(
            filename,
            directories=[get_shader_dir(), "/"],
            extensions=[],
        )
    except IOError:
        return None

    with open(filepath, "r") as f:
        result = f.read()

    # Functions shared between shaders live in files of their own, named by "#INSERT" lines
    insertions = re.findall(r"^#INSERT .*\.wgsl$", result, flags=re.MULTILINE)
    for line in insertions:
        inserted_code = read_shader_file(
            os.path.join("inserts", line.replace("#INSERT ", ""))
        )
        result = result.replace(line, inserted_code)
    return result


# How many colors a colormap is sampled at, which is the length of the shader array the
# generated snippet declares, see inserts/finalize_color.wgsl
COLORMAP_STOPS = 9


def get_colormap_code(rgb_list: Sequence[float]) -> str:
    """A list of colors as a shader array literal, for a snippet coloring by a value"""
    colors = list(rgb_list)
    # A shader array holds a fixed number of colors, so any other count is spread over these
    if len(colors) != COLORMAP_STOPS:
        colors = resample_colors(colors, COLORMAP_STOPS)
    text = ", ".join("vec3f({}, {}, {})".format(*rgb) for rgb in colors)
    return f"array<vec3f, {COLORMAP_STOPS}>({text})"


def resample_colors(colors: Sequence, count: int) -> list:
    """The same colors over that many stops, by straight lines between the ones given"""
    colors = list(colors)
    last = len(colors) - 1
    if last <= 0:
        return [colors[0] if colors else (0.0, 0.0, 0.0)] * count
    from phanimlib import _engine

    if _engine.core_enabled():
        from phanimlib import _phanim
        try:
            array = np.asarray(colors, dtype=np.float64)
            if array.ndim == 2:
                flat = _phanim.color_resample(
                    np.ascontiguousarray(array), int(count)
                )
                resampled_array = np.asarray(flat, dtype=np.float64).reshape(
                    (int(count), array.shape[1])
                )
                return [tuple(row) for row in resampled_array]
        except Exception:
            pass
    resampled = []
    for index in range(count):
        position = index * last / (count - 1)
        low = min(int(position), last)
        high = min(low + 1, last)
        weight = position - low
        resampled.append(tuple(
            start + (end - start) * weight
            for start, end in zip(colors[low], colors[high])
        ))
    return resampled
