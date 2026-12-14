from __future__ import annotations

import numpy as np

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

    def become(self, mobject: Mobject, match_updaters: bool = False) -> Zone:
        super().become(mobject, match_updaters=match_updaters)
        if isinstance(mobject, Zone):
            self.name = mobject.name
            self.offset = mobject.offset.copy()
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


def _normalize_direction(direction: np.ndarray) -> np.ndarray:
    direction = np.array(direction, dtype=float)
    norm = np.linalg.norm(direction)
    if norm == 0:
        raise ValueError("Zone direction must not be the zero vector")
    return direction / norm
