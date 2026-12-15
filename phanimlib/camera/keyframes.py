"""Camera keyframe track.

A track holds camera poses at scene times and moves the camera between them.
The pose is a function of the scene time alone, so the same time always gives
the same camera. A seek and a re-render therefore match.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

import numpy as np

from phanimlib.constants import DEG
from phanimlib.utils.rate_functions import smooth

if TYPE_CHECKING:
    from phanimlib.camera.camera_frame import CameraFrame
    from phanimlib.typing import Vect3


# Angles are kept in degrees, so a full turn is 360
HALF_TURN = 180.0
FULL_TURN = 360.0

# Order of the channels in the interpolation loop: angles first, then placement
CHANNELS = ("theta", "phi", "gamma", "center", "height")
# The polar angle has no turn around the axis, so it does not wrap
NON_WRAPPING_CHANNELS = ("phi",)


@dataclass
class CameraKeyframe:
    """One camera pose at one scene time. Every channel is optional.

    Angles are in degrees. A channel that is None is taken from the keyframes
    around this one.
    """

    time: float
    theta: float | None = None
    phi: float | None = None
    gamma: float | None = None
    center: Vect3 | None = None
    height: float | None = None


class CameraKeyframeTrack:
    """Camera poses over time, with smooth interpolation.

    Each camera channel is held at its first keyframed value before the first
    keyframe, and at its last value after the last keyframe. A channel that no
    keyframe sets is not touched, so a track can turn the camera and leave the
    camera position to a normal animation.
    """

    def __init__(self, rate_func: Callable[[float], float] = smooth):
        self.rate_func = rate_func
        self.keyframes: list[CameraKeyframe] = []
        # One sorted list per channel, rebuilt when a keyframe is added
        self._channels: dict[str, list[CameraKeyframe]] = {}

    def __len__(self) -> int:
        return len(self.keyframes)

    def add(self, keyframe: CameraKeyframe) -> CameraKeyframe:
        """Add one keyframe. Two keyframes cannot share a time."""
        keyframe.time = float(keyframe.time)
        if any(np.isclose(keyframe.time, kf.time) for kf in self.keyframes):
            raise ValueError(
                f"A camera keyframe already exists at time {keyframe.time}"
            )
        # Sorted, so that keyframes may be given in any order
        index = bisect_right([kf.time for kf in self.keyframes], keyframe.time)
        self.keyframes.insert(index, keyframe)
        self._rebuild_channels()
        return keyframe

    def clear(self) -> None:
        self.keyframes.clear()
        self._channels.clear()

    def _rebuild_channels(self) -> None:
        self._channels = {
            name: [kf for kf in self.keyframes if getattr(kf, name) is not None]
            for name in CHANNELS
        }

    @property
    def start_time(self) -> float | None:
        return self.keyframes[0].time if self.keyframes else None

    @property
    def end_time(self) -> float | None:
        return self.keyframes[-1].time if self.keyframes else None

    def channel_names(self) -> list[str]:
        return [name for name, kfs in self._channels.items() if kfs]

    def value_at(self, channel: str, time: float):
        """Value of one channel at a time, or None if the channel is unused."""
        keyframes = self._channels.get(channel) or []
        if not keyframes:
            return None
        if time <= keyframes[0].time:
            return self._as_output(channel, getattr(keyframes[0], channel))
        if time >= keyframes[-1].time:
            return self._as_output(channel, getattr(keyframes[-1], channel))

        times = [kf.time for kf in keyframes]
        index = bisect_right(times, time) - 1
        before = keyframes[index]
        after = keyframes[index + 1]
        span = after.time - before.time
        alpha = 0.0 if span <= 0 else (time - before.time) / span
        alpha = self.rate_func(alpha)

        start = np.asarray(getattr(before, channel), dtype=float)
        end = np.asarray(getattr(after, channel), dtype=float)
        # A number keyframes as a 0-d array, so that both kinds share the code
        if start.ndim == 0:
            start = start.reshape(1)
            end = end.reshape(1)
            scalar = True
        else:
            scalar = False
        if channel not in NON_WRAPPING_CHANNELS:
            # Take the shorter way around, so 350 to 10 degrees turns 20 degrees
            end = self._nearest_turn(start, end)
        value = (1 - alpha) * start + alpha * end
        return float(value[0]) if scalar else value

    @staticmethod
    def _as_output(channel: str, value):
        if channel == "center":
            return np.asarray(value, dtype=float)
        return float(value)

    @staticmethod
    def _nearest_turn(start: np.ndarray, end: np.ndarray) -> np.ndarray:
        start = np.atleast_1d(start)
        end = np.atleast_1d(end)
        delta = (end - start + HALF_TURN) % FULL_TURN - HALF_TURN
        return start + delta

    def apply(self, frame: CameraFrame, time: float) -> CameraFrame:
        """Move the frame to its pose at this time."""
        if not self.keyframes or time < self.keyframes[0].time:
            return frame

        angles = {
            name: self.value_at(name, time)
            for name in ("theta", "phi", "gamma")
        }
        angles = {name: value for name, value in angles.items() if value is not None}
        if angles:
            frame.set_euler_angles(units=DEG, **angles)

        center = self.value_at("center", time)
        if center is not None:
            frame.move_to(np.asarray(center, dtype=float))

        height = self.value_at("height", time)
        if height is not None:
            frame.set_height(float(height))

        return frame
