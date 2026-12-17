"""Record the public Python API surface into a stable JSON snapshot.

Used by ``tests/test_public_api.py`` to catch accidental changes and by
``tests/tools/record_public_api.py`` to regenerate the fixture on purpose.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "public_api.json"

KEY_CLASSES = {
    "phanimlib.scene.scene.Scene": [
        "add",
        "remove",
        "play",
        "wait",
        "play_bg",
        "add_slide",
        "camera_follow",
        "camera_keyframe",
        "add_zone",
        "go_to_zone",
        "seek",
        "draw_frame",
    ],
    "phanimlib.scene.scene.SceneState": ["restore_scene", "mobjects_match", "n_changes"],
    "phanimlib.scene.interactive_scene.InteractiveScene": [],
    "phanimlib.camera.camera.Camera": [
        "capture",
        "get_frame_bytes",
        "get_image",
        "get_pixel_size",
        "add_post_processing_effect",
        "remove_post_processing_effect",
        "set_bloom",
        "set_lighting",
    ],
    "phanimlib.camera.camera.ThreeDCamera": [],
    "phanimlib.window.Window": [
        "init_for_scene",
        "get_size",
        "show",
        "poll_events",
        "is_key_pressed",
        "has_undrawn_event",
        "focus",
        "destroy",
    ],
    "phanimlib.mobject.mobject.Mobject": [
        "shift",
        "scale",
        "rotate",
        "copy",
        "become",
        "restore",
        "add_updater",
        "get_family",
    ],
    "phanimlib.mobject.types.vectorized_mobject.VMobject": [
        "set_points",
        "set_points_as_corners",
        "set_points_smoothly",
    ],
    "phanimlib.mobject.types.surface.Surface": ["get_resolution", "set_resolution"],
    "phanimlib.mobject.implicit_surface.ImplicitSurface": [
        "set_func",
        "set_level",
        "set_bounds",
        "set_grid_resolution",
        "rebuild",
        "get_num_triangles",
        "clear_cache",
        "cache_info",
    ],
    "phanimlib.mobject.vector_field.FieldLines": [
        "draw_lines",
        "refresh",
        "line_paths",
        "integrate",
        "decimate",
    ],
    "phanimlib.mobject.three_dimensions.Planet": [],
    "phanimlib.mobject.three_dimensions.Star": [],
    "phanimlib.mobject.value_tracker.ValueTracker": ["get_value", "set_value"],
    "phanimlib.mobject.svg.typst_mobject.Typst": [],
    "phanimlib.mobject.svg.typst_mobject.MathTypst": [],
    "phanimlib.mobject.svg.tex_mobject.Tex": [],
    "phanimlib.mobject.svg.tex_mobject.TexText": [],
    "phanimlib.mobject.svg.text_mobject.Text": [],
    "phanimlib.scene.zone.Zone": ["add", "play"],
    "phanimlib.scene.zone.Subzone": ["add", "play"],
}

# Methods whose full parameter signature is part of the compatibility check.
SIGNED_METHODS = {
    "phanimlib.scene.scene.Scene": [
        "add",
        "play",
        "wait",
        "play_bg",
        "add_slide",
        "camera_follow",
        "add_zone",
        "go_to_zone",
    ],
    "phanimlib.camera.camera.Camera": [
        "capture",
        "get_frame_bytes",
        "get_image",
        "set_lighting",
        "set_bloom",
    ],
    "phanimlib.mobject.mobject.Mobject": ["shift", "scale", "rotate", "copy", "become"],
    "phanimlib.mobject.implicit_surface.ImplicitSurface": [
        "set_func",
        "set_level",
        "set_bounds",
        "set_grid_resolution",
    ],
    "phanimlib.window.Window": ["init_for_scene", "show", "poll_events", "get_size"],
}


def _simple_default(value):
    if value is inspect.Parameter.empty:
        return "<required>"
    if isinstance(value, (str, int, float, bool, type(None))):
        return repr(value)
    if isinstance(value, (tuple, list)):
        if len(value) <= 4 and all(
            isinstance(item, (str, int, float, bool, type(None))) for item in value
        ):
            return repr(value)
    return f"<{type(value).__name__}>"


def describe_signature(func) -> dict:
    try:
        signature = inspect.signature(func)
    except (TypeError, ValueError):
        return {"unavailable": True}
    params = []
    for parameter in signature.parameters.values():
        params.append(
            {
                "name": parameter.name,
                "kind": parameter.kind.name,
                "default": _simple_default(parameter.default),
            }
        )
    return {"parameters": params}


def _imported_modules() -> list[str]:
    init_source = (ROOT / "phanimlib" / "__init__.py").read_text(encoding="utf-8")
    tree = ast.parse(init_source)
    modules = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith("phanimlib"):
                modules.append(node.module)
    return sorted(set(modules))


def _public_names(module) -> list[str]:
    exported = getattr(module, "__all__", None)
    if exported is not None:
        return sorted(name for name in exported if isinstance(name, str))
    names = []
    for name in dir(module):
        if name.startswith("_"):
            continue
        value = getattr(module, name)
        if isinstance(value, types.ModuleType):
            continue
        names.append(name)
    return sorted(names)


def _module_snapshot(module_name: str) -> dict:
    module = importlib.import_module(module_name)
    return {
        "names": _public_names(module),
        "all": sorted(getattr(module, "__all__", []))
        if getattr(module, "__all__", None) is not None
        else None,
    }


def _resolve_class(path: str):
    module_name, class_name = path.rsplit(".", 1)
    module = importlib.import_module(module_name)
    return getattr(module, class_name)


def _class_snapshot(path: str, signed_names: list[str]) -> dict:
    cls = _resolve_class(path)
    members = {}
    for name in sorted(dir(cls)):
        if name.startswith("_"):
            continue
        try:
            value = inspect.getattr_static(cls, name)
        except AttributeError:
            continue
        if callable(value) or isinstance(value, (property, staticmethod, classmethod)):
            members[name] = type(value).__name__
    signed = {}
    for name in signed_names:
        attr = getattr(cls, name, None)
        if attr is None:
            continue
        target = attr.__func__ if isinstance(attr, (staticmethod, classmethod)) else attr
        signed[name] = describe_signature(target)
    return {
        "module": cls.__module__,
        "qualname": cls.__qualname__,
        "init": describe_signature(cls.__init__),
        "members": members,
        "signed": signed,
    }


def _constants_snapshot() -> dict:
    module = importlib.import_module("phanimlib.constants")
    names = sorted(name for name in dir(module) if not name.startswith("_"))
    simple = {}
    for name in names:
        value = getattr(module, name)
        if isinstance(value, types.ModuleType):
            continue
        if isinstance(value, (int, float, str, bool, type(None))):
            simple[name] = repr(value)
        elif isinstance(value, (tuple, list)) and len(value) <= 4 and all(
            isinstance(item, (int, float, str, bool, type(None))) for item in value
        ):
            simple[name] = repr(value)
    return {"names": names, "simple_values": simple}


def _example_scenes_snapshot() -> dict:
    source = (ROOT / "example_scenes.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    classes = []
    self_attributes = set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            classes.append(node.name)
        elif isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == "self":
                self_attributes.add(node.attr)
            names.add(node.attr)
        elif isinstance(node, ast.Name):
            names.add(node.id)
    import phanimlib

    public = {name for name in dir(phanimlib) if not name.startswith("_")}
    return {
        "classes": sorted(classes),
        "self_attributes": sorted(self_attributes),
        "public_names_used": sorted(names & public),
    }


def build_snapshot() -> dict:
    modules = _imported_modules()
    snapshot = {
        "package": {
            "names": sorted(
                name
                for name in dir(importlib.import_module("phanimlib"))
                if not name.startswith("_")
            )
        },
        "modules": {name: _module_snapshot(name) for name in modules},
        "classes": {
            path: _class_snapshot(path, SIGNED_METHODS.get(path, []))
            for path in sorted(KEY_CLASSES)
        },
        "constants": _constants_snapshot(),
        "example_scenes": _example_scenes_snapshot(),
    }
    return snapshot


def dumps(snapshot: dict) -> str:
    return json.dumps(snapshot, indent=2, sort_keys=True) + "\n"


def main() -> int:
    snapshot = build_snapshot()
    FIXTURE_PATH.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE_PATH.write_text(dumps(snapshot), encoding="utf-8")
    print(f"Wrote {FIXTURE_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
