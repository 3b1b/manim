"""Typst, LaTeX and SVG import benchmarks (cold and cached)."""

from __future__ import annotations

import importlib.util
import shutil
import sys

from common import ROOT, measure, print_json

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def clear_typst_caches():
    try:
        from phanimlib.mobject.svg.svg_mobject import RAW_PATH_TO_POINTS
        from phanimlib.mobject.svg.typst_mobject import _typst_layout
        from phanimlib.utils.typst_file_writing import typst_to_svg

        typst_to_svg.cache_clear()
        _typst_layout.cache_clear()
        RAW_PATH_TO_POINTS.clear()
    except Exception:
        pass


def clear_svg_caches():
    try:
        from phanimlib.mobject.svg.svg_mobject import PATH_TO_POINTS, RAW_PATH_TO_POINTS

        PATH_TO_POINTS.clear()
        RAW_PATH_TO_POINTS.clear()
    except Exception:
        pass


SVG_SAMPLE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
<g transform="translate(5 5)">
<path d="M10 80 C 40 10, 65 10, 95 80 S 150 150, 180 80"
 fill="#336699" stroke="#ffffff" stroke-width="2"/>
<circle cx="50" cy="50" r="20" fill="#ff8800"/>
</g></svg>"""


def run() -> dict:
    results = {}

    if importlib.util.find_spec("typst") is not None:
        try:
            from phanimlib.mobject.svg.typst_mobject import MathTypst, Typst

            clear_typst_caches()
            results["typst_cold_ms"] = measure(
                lambda: (clear_typst_caches(), Typst("benchmark text")),
                repeats=3,
                warmup=0,
            )
            Typst("benchmark text")
            results["typst_object_cached_ms"] = measure(
                lambda: Typst("benchmark text"), repeats=5, warmup=1
            )
            clear_typst_caches()
            results["typst_math_cold_ms"] = measure(
                lambda: (clear_typst_caches(), MathTypst("sum_(k=1)^n k")),
                repeats=2,
                warmup=0,
            )
        except Exception as error:
            results["typst_error"] = str(error)
    else:
        results["typst_skipped"] = "typst extra is not installed"

    try:
        from phanimlib.mobject.svg.svg_mobject import SVGMobject

        clear_svg_caches()
        results["svg_cold_ms"] = measure(
            lambda: (clear_svg_caches(), SVGMobject(svg_string=SVG_SAMPLE)),
            repeats=3,
            warmup=0,
        )
        SVGMobject(svg_string=SVG_SAMPLE)
        results["svg_cached_ms"] = measure(
            lambda: SVGMobject(svg_string=SVG_SAMPLE), repeats=5, warmup=1
        )
    except Exception as error:
        results["svg_error"] = str(error)

    has_latex = shutil.which("latex") is not None and shutil.which("dvisvgm") is not None
    if has_latex:
        try:
            from phanimlib.mobject.svg.tex_mobject import Tex
            from phanimlib.utils.tex_file_writing import latex_to_svg

            latex_to_svg.cache_clear()
            results["latex_cold_ms"] = measure(
                lambda: (latex_to_svg.cache_clear(), Tex(r"x^2 + y^2 = r^2")),
                repeats=1,
                warmup=0,
            )
            Tex(r"x^2 + y^2 = r^2")
            results["latex_cached_ms"] = measure(
                lambda: Tex(r"x^2 + y^2 = r^2"), repeats=3, warmup=1
            )
        except Exception as error:
            results["latex_error"] = str(error)
    else:
        results["latex_skipped"] = "latex or dvisvgm not found"

    return results


if __name__ == "__main__":
    print_json("import", run())
