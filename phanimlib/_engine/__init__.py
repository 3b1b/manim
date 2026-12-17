"""Backend selection and capability flags for the gradual Rust engine port.

Phase 0 added the backend selection skeleton. Phase 1 routes shared math,
bezier, color and layout helpers through the Rust core when the extension is
available (``core_enabled``), with ``PHANIM_ENGINE=python`` keeping the Python
reference path. Phase 2 exposes Rust kernels for ``field_lines`` and
``implicit_surface``; the other subsystems stay on the Python reference
implementation until their phase gates.

The environment variable ``PHANIM_ENGINE`` accepts ``auto`` (default),
``python`` or ``rust``. A subsystem resolves to ``rust`` only when its
capability is enabled and the Rust extension is importable, otherwise to
``python``.
"""

from __future__ import annotations

import os

from phanimlib import __version__

SUBSYSTEMS = (
    "field_lines",
    "implicit_surface",
    "import",
    "renderer",
    "timeline",
    "window",
)

VALID_ENGINES = ("auto", "python", "rust")

# Set a subsystem to True in the phase that implements and gates its Rust path.
RUST_CAPABILITIES: dict[str, bool] = {
    **{name: False for name in SUBSYSTEMS},
    "field_lines": True,
    "implicit_surface": True,
}


def _extension():
    try:
        from phanimlib import _phanim
    except ImportError:
        return None
    return _phanim


def extension_available() -> bool:
    """Whether the compiled Rust extension module can be imported."""
    module = _extension()
    return module is not None and bool(module.backend_available())


def extension_version() -> str | None:
    """Version string of the compiled extension, or None when missing."""
    module = _extension()
    return None if module is None else module.engine_version()


def requested_engine() -> str:
    """The engine selected by ``PHANIM_ENGINE`` (defaults to ``auto``)."""
    value = os.environ.get("PHANIM_ENGINE", "auto").strip().lower() or "auto"
    if value not in VALID_ENGINES:
        raise ValueError(
            f"PHANIM_ENGINE must be one of {', '.join(VALID_ENGINES)}, got {value!r}"
        )
    return value


def capability_flags() -> dict[str, bool]:
    """Whether each subsystem has a gated Rust implementation available."""
    return dict(RUST_CAPABILITIES)


def resolve_engines(requested: str | None = None) -> dict[str, str]:
    """Resolve the active engine per subsystem."""
    requested = requested or requested_engine()
    if requested not in VALID_ENGINES:
        raise ValueError(
            f"PHANIM_ENGINE must be one of {', '.join(VALID_ENGINES)}, got {requested!r}"
        )
    can_use_rust = extension_available()
    if requested == "python" or not can_use_rust:
        return {name: "python" for name in SUBSYSTEMS}
    if requested == "rust":
        return {
            name: "rust" if RUST_CAPABILITIES[name] else "python"
            for name in SUBSYSTEMS
        }
    # "auto": use Rust for subsystems that have passed their phase gate.
    return {
        name: "rust" if RUST_CAPABILITIES[name] else "python"
        for name in SUBSYSTEMS
    }


def subsystem_engine(subsystem: str) -> str:
    """Active engine for one subsystem (``"python"`` when unknown)."""
    return resolve_engines().get(subsystem, "python")


def core_enabled() -> bool:
    """Whether phase 1 core math/bezier/color/layout wrappers use Rust."""
    return extension_available() and requested_engine() != "python"


def engine_info() -> dict:
    """Describe the extension and the active engine for each subsystem."""
    return {
        "phanim_version": __version__,
        "requested": requested_engine(),
        "extension_available": extension_available(),
        "extension_version": extension_version(),
        "capabilities": capability_flags(),
        "engines": resolve_engines(),
    }


__all__ = [
    "SUBSYSTEMS",
    "VALID_ENGINES",
    "RUST_CAPABILITIES",
    "capability_flags",
    "engine_info",
    "extension_available",
    "extension_version",
    "requested_engine",
    "resolve_engines",
    "subsystem_engine",
    "core_enabled",
]
