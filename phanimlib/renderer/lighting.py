"""Small point-light descriptions used by the built-in surface lighting."""

from __future__ import annotations

import numpy as np

from phanimlib.constants import WHITE
from phanimlib.utils.color import color_to_rgb


class Light:
    """A point light with an RGB color and a non-negative intensity.

    Positions are in scene coordinates. The built-in renderer currently treats
    lights as having no distance falloff, so intensity remains predictable as a
    scene is scaled.
    """

    def __init__(self, position, color=WHITE, intensity: float = 1.0):
        self.position = np.asarray(position, dtype=float).reshape(3).copy()
        self.color = self._color_array(color)
        self.intensity = float(intensity)
        self._validate()

    def _validate(self) -> None:
        if not np.all(np.isfinite(self.position)):
            raise ValueError("Light position must contain finite values")
        if not np.all(np.isfinite(self.color)) or np.any(self.color < 0):
            raise ValueError("Light color must contain finite, non-negative RGB values")
        if not np.isfinite(self.intensity) or self.intensity < 0:
            raise ValueError("Light intensity must be a finite, non-negative value")

    @staticmethod
    def _color_array(color) -> np.ndarray:
        if isinstance(color, (tuple, list, np.ndarray)):
            return np.asarray(color, dtype=float).reshape(3).copy()
        return np.asarray(color_to_rgb(color), dtype=float).reshape(3).copy()

    def set_position(self, position) -> Light:
        self.position = np.asarray(position, dtype=float).reshape(3).copy()
        self._validate()
        return self

    def set_color(self, color) -> Light:
        self.color = self._color_array(color)
        self._validate()
        return self

    def set_intensity(self, intensity: float) -> Light:
        self.intensity = float(intensity)
        self._validate()
        return self
