"""SVG-backed text and math objects rendered with Typst."""

from __future__ import annotations

from functools import lru_cache
import re
from xml.etree import ElementTree as ET

import numpy as np

from phanimlib.mobject.svg.svg_mobject import (
    RAW_PATH_TO_POINTS,
    SVGMobject,
    get_svg_content_height,
)
from phanimlib.mobject.svg.svg_mobject import _svg_path_to_points
from phanimlib.mobject.types.vectorized_mobject import VMobject
from phanimlib.utils.typst_file_writing import suspend_preview_audio_during_typst_work
from phanimlib.utils.typst_file_writing import typst_to_svg


_REFERENCE_SIZE = 144
_IDENTITY_TRANSFORM = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
_TRANSFORM_RE = re.compile(r"\s*([A-Za-z]+)\s*\(([^)]*)\)\s*")
_NUMBER_RE = re.compile(r"[+-]?(?:\d*\.\d+|\d+\.?)(?:[eE][+-]?\d+)?")
_SVG_STYLE_ATTRS = (
    "fill",
    "fill-opacity",
    "stroke",
    "stroke-opacity",
    "stroke-width",
)
_PATH_IGNORED_ATTRS = {
    "fill-rule",
    "stroke-linecap",
    "stroke-linejoin",
    "stroke-miterlimit",
}


def _multiply_transform(left, right):
    a1, b1, c1, d1, e1, f1 = left
    a2, b2, c2, d2, e2, f2 = right
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


@lru_cache(maxsize=256)
def _parse_transform(value: str) -> tuple[float, ...] | None:
    if not value or not value.strip():
        return _IDENTITY_TRANSFORM
    result = _IDENTITY_TRANSFORM
    position = 0
    for match in _TRANSFORM_RE.finditer(value):
        if value[position:match.start()].strip():
            return None
        name = match.group(1)
        numbers = [float(number) for number in _NUMBER_RE.findall(match.group(2))]
        if name == "matrix" and len(numbers) == 6:
            transform = tuple(numbers)
        elif name == "translate" and len(numbers) in (1, 2):
            transform = (1.0, 0.0, 0.0, 1.0, numbers[0], numbers[1] if len(numbers) == 2 else 0.0)
        elif name == "scale" and len(numbers) in (1, 2):
            transform = (numbers[0], 0.0, 0.0, numbers[1] if len(numbers) == 2 else numbers[0], 0.0, 0.0)
        else:
            return None
        result = _multiply_transform(result, transform)
        position = match.end()
    if value[position:].strip():
        return None
    return result


def _apply_fast_style(mob, style: dict) -> None:
    fill = style.get("fill", "#000000")
    if fill == "none":
        fill_color = None
        fill_opacity = 0.0
    elif fill.startswith("#"):
        fill_color = fill
        fill_opacity = float(style.get("fill-opacity", 1.0))
    else:
        raise ValueError("unsupported fill")

    stroke = style.get("stroke", "none")
    if stroke == "none":
        stroke_color = None
        stroke_opacity = None
        stroke_width = 0.0
    elif stroke.startswith("#"):
        stroke_color = stroke
        stroke_opacity = float(style.get("stroke-opacity", 1.0))
        stroke_width = float(style.get("stroke-width", 1.0))
    else:
        raise ValueError("unsupported stroke")

    mob.set_style(
        fill_color=fill_color,
        fill_opacity=fill_opacity,
        stroke_color=stroke_color,
        stroke_opacity=stroke_opacity,
        stroke_width=stroke_width,
    )


def _typst_mobjects_from_svg(svg: str) -> list[VMobject] | None:
    """Import the paths in Typst's simplified SVG without svgelements.

    Returns None for markup this reader does not cover, so the ordinary SVG
    importer can handle it.
    """
    try:
        root = ET.fromstring(svg)
    except ET.ParseError:
        return None

    def tag_name(element) -> str:
        return element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""

    if tag_name(root) != "svg":
        return None

    mobjects: list[VMobject] = []

    def walk(element, parent_transform, inherited_style) -> bool:
        tag = tag_name(element)
        if tag == "defs":
            return len(element) == 0
        if tag not in ("svg", "g", "path"):
            return False

        style = inherited_style
        new_style = {
            key: element.get(key)
            for key in _SVG_STYLE_ATTRS
            if element.get(key) is not None
        }
        if new_style:
            style = {**inherited_style, **new_style}

        transform_value = element.get("transform")
        transform = _parse_transform(transform_value or "")
        if transform is None:
            return False
        combined = (
            _multiply_transform(parent_transform, transform)
            if transform != _IDENTITY_TRANSFORM
            else parent_transform
        )

        if tag == "path":
            for key in element.attrib:
                if key in ("d", "transform") or key in _SVG_STYLE_ATTRS or key in _PATH_IGNORED_ATTRS:
                    continue
                return False
        else:
            allowed = set(_SVG_STYLE_ATTRS) | {"transform"}
            if tag == "svg":
                allowed.update({"width", "height", "viewBox", "viewbox", "version", "preserveAspectRatio"})
            for key in element.attrib:
                if key not in allowed:
                    return False

        if tag == "path":
            path_d = element.get("d")
            if not path_d:
                return True
            points = RAW_PATH_TO_POINTS.get(path_d)
            if points is None:
                points = _svg_path_to_points(path_d)
                if points is None:
                    return False
                RAW_PATH_TO_POINTS[path_d] = points
            points = points.copy()
            if combined != _IDENTITY_TRANSFORM:
                a, b, c, d, e, f = combined
                x, y = points[:, 0].copy(), points[:, 1].copy()
                points[:, 0] = a * x + c * y + e
                points[:, 1] = b * x + d * y + f
            mob = VMobject()
            mob.set_points(points)
            try:
                _apply_fast_style(mob, style)
            except ValueError:
                return False
            mobjects.append(mob)
            return True

        for child in element:
            if not walk(child, combined, style):
                return False
        return True

    if not walk(root, _IDENTITY_TRANSFORM, {}):
        return None
    return mobjects


def _document(content: str, preamble: str = "") -> str:
    # Auto-sized pages avoid importing a full letter/A4 page into the scene.
    return (
        "#set page(width: auto, height: auto, margin: 0pt)\n"
        f"#set text(size: {_REFERENCE_SIZE}pt, fill: white)\n"
        f"{preamble}\n{content}"
    )


@lru_cache(maxsize=256)
def _typst_layout(content: str, preamble: str = "") -> str:
    """Return the simplified SVG for a Typst document."""
    return typst_to_svg(_document(content, preamble))


@lru_cache(maxsize=1)
def _typst_scale_factor() -> float:
    svg = _typst_layout("0")
    mobs = _typst_mobjects_from_svg(svg)
    if mobs is not None and mobs:
        all_points = np.vstack([mob.get_points() for mob in mobs])
        height = float(all_points[:, 1].max() - all_points[:, 1].min())
    else:
        height = get_svg_content_height(svg)
    if height <= 0:
        raise ValueError("Typst produced an SVG with no measurable content height")
    return 1.0 / (_REFERENCE_SIZE * height)


class Typst(SVGMobject):
    """Render Typst markup as a scalable vector mobject.

    ``font_size`` follows the same convention as :class:`Tex`: 144 gives a
    reference glyph height of one Manim unit. Typst is an optional dependency.
    """

    cache_raw_svg_paths = True
    # Keep imported geometry in Typst's own units; font_size scales it below.
    # This avoids a second SVG parse just to measure its height first.
    height = None

    def __init__(
        self,
        text: str,
        font_size: int = 48,
        typst_preamble: str = "",
        **kwargs,
    ):
        self.typst_string = text
        self.font_size = font_size
        # Keep heights given explicitly by the caller from colliding with the
        # native SVG height passed below; font_size still sets the final scale.
        kwargs.pop("height", None)
        with suspend_preview_audio_during_typst_work():
            svg = _typst_layout(text, typst_preamble)
            super().__init__(
                svg_string=svg,
                # None keeps fills written in the Typst document, including
                # `#text(fill: ...)`; an explicit color overrides them all.
                color=kwargs.pop("color", None),
                **kwargs,
            )
            self.scale(_typst_scale_factor() * font_size)
            # Written after the scale, whose side effect multiplies whatever the attribute
            # holds, so that the size reported is the one asked for
            self.font_size = font_size

    def mobjects_from_svg_string(self, svg_string: str) -> list[VMobject]:
        mobs = _typst_mobjects_from_svg(svg_string)
        if mobs is not None:
            return mobs
        return super().mobjects_from_svg_string(svg_string)

    def _handle_scale_side_effects(self, scale_factor):
        self.font_size *= scale_factor
        return self


class MathTypst(Typst):
    """Render Typst math syntax, such as ``sum_(k=1)^n k``."""

    def __init__(self, formula: str, **kwargs):
        self.formula = formula
        super().__init__(f"${formula}$", **kwargs)
