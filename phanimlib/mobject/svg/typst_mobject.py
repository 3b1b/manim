"""SVG-backed text and math objects rendered with Typst."""

from __future__ import annotations

from functools import lru_cache

from phanimlib.constants import WHITE
from phanimlib.mobject.svg.svg_mobject import SVGMobject, get_svg_content_height
from phanimlib.utils.typst_file_writing import suspend_preview_audio_during_typst_work
from phanimlib.utils.typst_file_writing import typst_to_svg


_REFERENCE_SIZE = 144


def _document(content: str, preamble: str = "") -> str:
    # Auto-sized pages avoid importing a full letter/A4 page into the scene.
    return (
        "#set page(width: auto, height: auto, margin: 0pt)\n"
        f"#set text(size: {_REFERENCE_SIZE}pt, fill: white)\n"
        f"{preamble}\n{content}"
    )


@lru_cache(maxsize=1)
def _typst_scale_factor() -> float:
    height = get_svg_content_height(typst_to_svg(_document("0")))
    if height <= 0:
        raise ValueError("Typst produced an SVG with no measurable text height")
    return 1.0 / (_REFERENCE_SIZE * height)


class Typst(SVGMobject):
    """Render Typst markup as a scalable vector mobject.

    ``font_size`` follows the same convention as :class:`Tex`: 144 gives a
    reference glyph height of one Manim unit. Typst is an optional dependency.
    """

    def __init__(
        self,
        text: str,
        font_size: int = 48,
        typst_preamble: str = "",
        **kwargs,
    ):
        self.typst_string = text
        self.font_size = font_size
        with suspend_preview_audio_during_typst_work():
            svg = typst_to_svg(_document(text, typst_preamble))
            # SVGMobject interprets None as its default height (2 units), so pass
            # the SVG's native content height to preserve Typst's point coordinates.
            native_height = get_svg_content_height(svg)
            super().__init__(
                svg_string=svg,
                height=native_height,
                color=kwargs.pop("color", WHITE),
                **kwargs,
            )
            self.scale(_typst_scale_factor() * font_size)
            # Written after the scale, whose side effect multiplies whatever the attribute
            # holds, so that the size reported is the one asked for
            self.font_size = font_size

    def _handle_scale_side_effects(self, scale_factor):
        self.font_size *= scale_factor
        return self


class MathTypst(Typst):
    """Render Typst math syntax, such as ``sum_(k=1)^n k``."""

    def __init__(self, formula: str, **kwargs):
        self.formula = formula
        super().__init__(f"${formula}$", **kwargs)
