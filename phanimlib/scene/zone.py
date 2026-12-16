from __future__ import annotations

import numpy as np

from phanimlib.constants import FRAME_HEIGHT, ORIGIN
from phanimlib.mobject.mobject import Group, Mobject

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from phanimlib.scene.scene import Scene


class Zone(Group):
    """A named group whose children are positioned relative to its offset."""

    def __init__(self, name: str, offset: np.ndarray):
        self.name = name
        self.offset = np.array(offset, dtype=float)
        self._scene: Scene | None = None
        self.subzones: dict[str, Subzone] = {}
        self.view_height: float | None = None
        super().__init__()

    def add(self, *mobjects: Mobject) -> Zone:
        for mobject in mobjects:
            mobject.shift(self.offset)
        super().add(*mobjects)
        return self

    def shift(self, vector: np.ndarray) -> Zone:
        delta = np.array(vector, dtype=float)
        self.offset += delta
        super().shift(vector)
        return self

    def get_zone_center(self) -> np.ndarray:
        if self.submobjects:
            return self.get_center()
        return self.offset.copy()

    def copy(self, deep: bool = False) -> Zone:
        result = super().copy(deep=deep)
        if not deep:
            result.subzones = dict(self.subzones)
        return result

    def add_subzone(
        self,
        scale: float = 1.0,
        offset: np.ndarray = ORIGIN,
        name: str | None = None,
        move_camera: bool = True,
        run_time: float = 1.0,
        camera_direction: np.ndarray | None = None,
        direction: np.ndarray | None = None,
        animate: bool = True,
    ) -> Subzone:
        """Create a smaller region inside this zone and optionally move to it.

        ``scale`` is the apparent zoom factor: 2 shows the subzone twice as
        large. The camera moves closer while viewing the subzone from ``OUT``
        by default. ``offset`` is measured from this zone's origin.
        """
        scale = float(scale)
        if not np.isfinite(scale) or scale <= 0:
            raise ValueError("Subzone scale must be a positive number")
        if move_camera and self._scene is None:
            raise RuntimeError("This zone is not attached to a scene")
        if name is None:
            index = len(self.subzones)
            name = f"{self.name}.subzone{index}"
            while name in self.subzones:
                index += 1
                name = f"{self.name}.subzone{index}"
        elif name in self.subzones:
            raise ValueError(
                f"A subzone named {name!r} already exists in zone {self.name!r}"
            )
        base_height = self.view_height
        if base_height is None and self._scene is not None:
            base_height = self._scene.frame.get_height()
        if base_height is None:
            base_height = FRAME_HEIGHT
        subzone = Subzone(
            name,
            self.offset + np.array(offset, dtype=float),
            scale=scale,
            parent=self,
            view_height=base_height / scale,
        )
        subzone._scene = self._scene
        self.subzones[name] = subzone
        if self._scene is not None:
            self._scene.add(subzone)
        if move_camera:
            self._scene.go_to_subzone(
                subzone,
                camera_direction=camera_direction,
                direction=direction,
                run_time=run_time,
                animate=animate,
            )
        return subzone

    def go_to_subzone(
        self,
        subzone: str | Subzone | None = None,
        camera_direction: np.ndarray | None = None,
        direction: np.ndarray | None = None,
        run_time: float = 1.0,
        animate: bool = True,
    ) -> Subzone:
        """Move the camera closer to a subzone of this zone from ``OUT`` by default."""
        if self._scene is None:
            raise RuntimeError("This zone is not attached to a scene")
        return self._scene.go_to_subzone(
            self,
            subzone,
            camera_direction=camera_direction,
            direction=direction,
            run_time=run_time,
            animate=animate,
        )

    def become(self, mobject: Mobject, match_updaters: bool = False) -> Zone:
        super().become(mobject, match_updaters=match_updaters)
        if isinstance(mobject, Zone):
            self.name = mobject.name
            self.offset = mobject.offset.copy()
            if self.view_height is not None or mobject.view_height is not None:
                self.view_height = mobject.view_height
        if isinstance(self, Subzone) and isinstance(mobject, Subzone):
            self.scale = mobject.scale
            self.parent = mobject.parent
        return self

    def play(self, *animations, **kwargs):
        """Add animation targets to this zone, then play them in its scene.

        Example: ``zone.play(ShowCreation(Sphere()))``.
        """
        if self._scene is None:
            raise RuntimeError("This zone is not attached to a scene")
        from phanimlib.mobject.mobject import _AnimationBuilder

        def get_targets(animation):
            if isinstance(animation, _AnimationBuilder):
                yield animation.mobject
            elif hasattr(animation, "animations"):
                for child in animation.animations:
                    yield from get_targets(child)
            elif hasattr(animation, "mobject"):
                yield animation.mobject
            else:
                raise TypeError(f"Unsupported animation: {animation!r}")

        members = set(self.get_family())
        for animation in animations:
            for mobject in get_targets(animation):
                if mobject not in members:
                    # A previously top-level mobject becomes a child of the zone.
                    self._scene.remove(mobject)
                    self.add(mobject)
                    members.update(mobject.get_family())
        return self._scene.play(*animations, **kwargs)


class Subzone(Zone):
    """A region inside a zone with its own camera scale and offset."""

    def __init__(
        self,
        name: str,
        offset: np.ndarray,
        scale: float = 1.0,
        parent: Zone | None = None,
        view_height: float | None = None,
    ):
        self.parent = parent
        self.scale = float(scale)
        super().__init__(name, offset)
        self.view_height = view_height

    def _total_scale(self) -> float:
        total = self.scale
        ancestor = self.parent
        while isinstance(ancestor, Subzone):
            total *= ancestor.scale
            ancestor = ancestor.parent
        return total

    def add(self, *mobjects: Mobject) -> Subzone:
        inverse_scale = 1.0 / self._total_scale()
        for mobject in mobjects:
            mobject.scale(inverse_scale, about_point=ORIGIN)
        super().add(*mobjects)
        return self


def _normalize_direction(direction: np.ndarray) -> np.ndarray:
    direction = np.array(direction, dtype=float)
    norm = np.linalg.norm(direction)
    if norm == 0:
        raise ValueError("Zone direction must not be the zero vector")
    return direction / norm
