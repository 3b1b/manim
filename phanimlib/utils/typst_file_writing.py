"""Helpers for compiling Typst source to SVG."""

from __future__ import annotations

from functools import lru_cache
from copy import deepcopy
from contextlib import contextmanager
from threading import RLock
from xml.etree import ElementTree as ET


_compiler_lock = RLock()
_SVG_NAMESPACE = "http://www.w3.org/2000/svg"
ET.register_namespace("", _SVG_NAMESPACE)


def _get_typst_module():
    try:
        import typst
    except ImportError as err:
        raise ImportError(
            "Typst support requires the optional 'typst' package. Install it with "
            "`uv sync --extra typst` (or `uv pip install typst`)."
        ) from err
    return typst


@lru_cache(maxsize=1)
def _get_typst_compiler():
    """Keep Typst's compiler and font state warm across mobject creations."""
    return _get_typst_module().Compiler()


def warm_typst_compiler() -> None:
    """Initialize Typst before a preview starts advancing its timeline."""
    try:
        _get_typst_module()
    except ImportError:
        return
    _get_typst_compiler()


@contextmanager
def suspend_preview_audio_during_typst_work():
    """Keep the preview soundtrack from underrunning during SVG generation."""
    from phanimlib.config import manim_config

    scene = getattr(manim_config.run, "current_scene", None)
    timeline = getattr(scene, "timeline", None)
    suspend = getattr(timeline, "suspend_audio", None)
    suspended = bool(suspend()) if callable(suspend) else False
    try:
        yield
    finally:
        if suspended:
            timeline.resume_audio()


@lru_cache(maxsize=256)
def typst_to_svg(source: str) -> str:
    """Compile an in-memory Typst document and return its SVG source."""
    with _compiler_lock:
        result = _get_typst_compiler().compile(
            input=source.encode("utf-8"),
            format="svg",
        )
    if isinstance(result, list):
        if not result:
            raise ValueError("Typst produced no SVG output")
        result = result[0]
    svg = result.decode("utf-8") if isinstance(result, bytes) else str(result)
    return simplify_typst_svg(svg)


def _page_size(root) -> tuple[float, float] | None:
    """The page's width and height in user units, from the view box Typst writes"""
    view_box = (root.get("viewBox") or "").replace(",", " ").split()
    if len(view_box) != 4:
        return None
    try:
        return float(view_box[2]), float(view_box[3])
    except ValueError:
        return None


def _fills_page(path, page: tuple[float, float], tolerance: float = 1e-3) -> bool:
    """Whether this path is a rectangle of the page's own size"""
    from svgelements import Path as SvgPath

    try:
        x_min, y_min, x_max, y_max = SvgPath(path.get("d") or "").bbox()
    except Exception:
        # Geometry this reader cannot make sense of is not the page background
        return False
    width, height = page
    return (
        abs(x_min) <= tolerance
        and abs(y_min) <= tolerance
        and abs(x_max - width) <= tolerance
        and abs(y_max - height) <= tolerance
    )


def simplify_typst_svg(svg: str) -> str:
    """Expand Typst glyph references for Manim's SVG importer.

    Typst exports glyph paths inside ``symbol`` definitions referenced by
    ``use`` elements. ManimGL's SVG importer intentionally skips ``use``, so
    inline those paths, and take out the page-sized background path Typst emits.
    A definition the importer would read as ordinary geometry goes too, and
    nothing else does: a document's own paths are kept.
    """
    root = ET.fromstring(svg)

    def tag_name(element):
        return element.tag.rsplit("}", 1)[-1]

    symbols = {
        symbol.get("id"): list(symbol)
        for symbol in root.iter()
        if tag_name(symbol) == "symbol" and symbol.get("id")
    }
    parents = {child: parent for parent in root.iter() for child in parent}
    for use in [element for element in root.iter() if tag_name(element) == "use"]:
        href = use.get("href") or use.get("{http://www.w3.org/1999/xlink}href")
        symbol_id = href[1:] if href and href.startswith("#") else None
        parent = parents.get(use)
        if parent is None or symbol_id not in symbols:
            continue
        index = list(parent).index(use)
        for offset, child in enumerate(symbols[symbol_id]):
            clone = deepcopy(child)
            x, y = float(use.get("x", 0)), float(use.get("y", 0))
            if x or y:
                clone.set("transform", f"translate({x} {y}) " + clone.get("transform", ""))
            # The use element carries the glyph fill; preserve it on the path.
            for key, value in use.attrib.items():
                if key in ("href", "{http://www.w3.org/1999/xlink}href", "x", "y", "transform"):
                    continue
                clone.attrib.setdefault(key, value)
            parent.insert(index + offset, clone)
        parent.remove(use)

    # A symbol is now drawn where it was used, so the definition would draw it again. A clip
    # path would be read as ordinary geometry, the importer not clipping anything, and paint
    # over the page instead. Everything else a document defines is left alone.
    for element in list(root.iter()):
        if tag_name(element) in ("symbol", "clipPath"):
            parent = parents.get(element)
            if parent is not None:
                parent.remove(element)

    # Typst's first top-level path paints the whole auto-sized page white. Only a path as big
    # as the page is taken out: a document's own rectangle can share its outline exactly.
    page = _page_size(root)
    if page is not None:
        for child in list(root):
            if tag_name(child) == "path" and _fills_page(child, page):
                root.remove(child)
                break
    return ET.tostring(root, encoding="unicode")
