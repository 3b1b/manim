"""Helpers for compiling Typst source to SVG."""

from __future__ import annotations

from functools import lru_cache
from copy import deepcopy
from contextlib import contextmanager
from threading import RLock
from xml.etree import ElementTree as ET


_compiler_lock = RLock()


def _get_typst_module():
    try:
        import typst
    except ImportError as err:
        raise ImportError(
            "Typst support requires the optional 'typst' package. Install it with "
            "`uv pip install -e '.[typst]'` (or `uv pip install typst`)."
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
    from manimlib.config import manim_config

    scene = getattr(manim_config.run, "current_scene", None)
    timeline = getattr(scene, "timeline", None)
    player = getattr(timeline, "_audio_player", None)
    resume = bool(player is not None and timeline.is_playing)
    if resume:
        timeline._sync_audio(playing=False)
    try:
        yield
    finally:
        if resume:
            timeline._sync_audio(playing=True)


@lru_cache(maxsize=256)
def typst_to_svg(source: str) -> str:
    """Compile an in-memory Typst document and return its SVG source."""
    with _compiler_lock:
        result = _get_typst_compiler().compile(
            input=source.encode("utf-8"),
            format="svg",
        )
    svg = result.decode("utf-8") if isinstance(result, bytes) else str(result)
    return simplify_typst_svg(svg)


def simplify_typst_svg(svg: str) -> str:
    """Expand Typst glyph references for Manim's SVG importer.

    Typst exports glyph paths inside ``symbol`` definitions referenced by
    ``use`` elements. ManimGL's SVG importer intentionally skips ``use``, so
    inline those paths and remove the page-sized background path Typst emits.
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

    # Typst's first top-level path paints the whole auto-sized page white.
    for child in list(root):
        if tag_name(child) == "path":
            root.remove(child)
    for child in list(root):
        if tag_name(child) == "defs":
            root.remove(child)
    return ET.tostring(root, encoding="unicode")
