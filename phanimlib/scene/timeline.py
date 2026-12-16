from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
import time
from typing import TYPE_CHECKING

import numpy as np

from phanimlib.constants import BLUE_C, FRAME_HEIGHT, FRAME_WIDTH, GREY_B, LEFT, RIGHT, WHITE
from phanimlib.mobject.geometry import Dot, Line, Polygon, Rectangle, RoundedRectangle
from phanimlib.mobject.numbers import DecimalNumber
from phanimlib.mobject.types.vectorized_mobject import VGroup

if TYPE_CHECKING:
    from phanimlib.mobject.mobject import Mobject
    from phanimlib.scene.scene import Scene, SceneState


@dataclass
class TimelineFrame:
    time: float
    state: SceneState


@dataclass
class TimelineSegment:
    index: int
    label: str
    start_time: float
    end_time: float
    start_frame: int
    end_frame: int


@dataclass
class Slide:
    """A named stretch of the timeline that starts at a Scene.add_slide() call."""
    index: int
    label: str
    zone: str | None
    start_time: float
    start_frame: int
    end_time: float
    end_frame: int
    end_state: SceneState | None = None


class TimelineOverlay:
    """Fixed-in-frame transport bar with play/pause, rewind, and scrubbable seek bar."""

    bar_width: float = FRAME_WIDTH - 0.5
    bar_height: float = 0.52
    bar_y: float = -FRAME_HEIGHT / 2 + 0.34
    rewind_x: float = -(FRAME_WIDTH - 0.5) / 2 + 0.42
    play_x: float = -(FRAME_WIDTH - 0.5) / 2 + 0.92
    track_left: float = -(FRAME_WIDTH - 0.5) / 2 + 1.38
    track_right: float = (FRAME_WIDTH - 0.5) / 2 - 2.05
    track_width: float = track_right - track_left
    time_center_x: float = (FRAME_WIDTH - 0.5) / 2 - 1.05
    button_hit_radius: float = 0.24
    track_hit_half_height: float = 0.22

    def __init__(self):
        self._built: bool = False
        self._mobjects: list[Mobject] = []
        self._last_segment_signature: tuple[int, float] | None = None
        self._last_curr_tenth: int | None = None
        self._last_total_tenth: int | None = None

    @staticmethod
    def _configure_hud_mobject(mob: Mobject) -> Mobject:
        mob.fix_in_frame()
        for submob in mob.get_family():
            submob.depth_test = False
            submob.z_index = 1000
        return mob

    def _ensure_built(self) -> None:
        if self._built:
            return

        self.backdrop = self._configure_hud_mobject(
            RoundedRectangle(
                width=self.bar_width,
                height=self.bar_height,
                corner_radius=0.1,
                fill_color="#141414",
                fill_opacity=0.82,
                stroke_color="#444444",
                stroke_width=1.0,
            ).move_to([0.0, self.bar_y, 0.0])
        )

        # Rewind icon: vertical bar + two left-pointing triangles
        rewind_bar = Line(
            [-0.12, -0.09, 0.0],
            [-0.12, 0.09, 0.0],
            stroke_color=WHITE,
            stroke_width=2.5,
        )
        tri1 = Polygon(
            [-0.10, 0.0, 0.0],
            [0.02, 0.09, 0.0],
            [0.02, -0.09, 0.0],
            fill_color=WHITE,
            fill_opacity=1.0,
            stroke_width=0.0,
        )
        tri2 = tri1.copy().shift([0.11, 0.0, 0.0])
        self.rewind_icon = self._configure_hud_mobject(
            VGroup(rewind_bar, tri1, tri2).move_to([self.rewind_x, self.bar_y, 0.0])
        )

        # Play icon: right-pointing triangle
        self.play_icon = self._configure_hud_mobject(
            Polygon(
                [-0.08, 0.11, 0.0],
                [-0.08, -0.11, 0.0],
                [0.12, 0.0, 0.0],
                fill_color=WHITE,
                fill_opacity=1.0,
                stroke_width=0.0,
            ).move_to([self.play_x, self.bar_y, 0.0])
        )

        # Pause icon: two vertical bars
        bar_l = Rectangle(
            width=0.055,
            height=0.20,
            fill_color=WHITE,
            fill_opacity=1.0,
            stroke_width=0.0,
        ).shift([-0.055, 0.0, 0.0])
        bar_r = bar_l.copy().shift([0.11, 0.0, 0.0])
        self.pause_icon = self._configure_hud_mobject(
            VGroup(bar_l, bar_r).move_to([self.play_x, self.bar_y, 0.0])
        )

        track_center_x = 0.5 * (self.track_left + self.track_right)
        self.track_bg = self._configure_hud_mobject(
            Rectangle(
                width=self.track_width,
                height=0.07,
                fill_color="#4A4A4A",
                fill_opacity=1.0,
                stroke_width=0.0,
            ).move_to([track_center_x, self.bar_y, 0.0])
        )

        self.track_fill = self._configure_hud_mobject(
            Rectangle(
                width=0.001,
                height=0.07,
                fill_color=BLUE_C,
                fill_opacity=1.0,
                stroke_width=0.0,
            ).move_to([self.track_left, self.bar_y, 0.0])
        )

        self.segment_ticks = self._configure_hud_mobject(VGroup())

        self.playhead = self._configure_hud_mobject(
            Dot(
                radius=0.085,
                fill_color=WHITE,
                fill_opacity=1.0,
            ).move_to([self.track_left, self.bar_y, 0.0])
        )

        self.curr_label = self._configure_hud_mobject(
            DecimalNumber(0.0, num_decimal_places=1, font_size=22, color=WHITE)
        )
        self.slash_line = self._configure_hud_mobject(
            Line(
                [-0.04, -0.09, 0.0],
                [0.04, 0.09, 0.0],
                stroke_color=GREY_B,
                stroke_width=1.8,
            )
        )
        self.total_label = self._configure_hud_mobject(
            DecimalNumber(0.0, num_decimal_places=1, font_size=22, color=GREY_B)
        )
        self._layout_time_labels()

        self._built = True

    def _layout_time_labels(self) -> None:
        self.slash_line.move_to([self.time_center_x, self.bar_y, 0.0])
        self.curr_label.next_to(self.slash_line, LEFT, buff=0.07)
        self.total_label.next_to(self.slash_line, RIGHT, buff=0.07)
        self._configure_hud_mobject(self.curr_label)
        self._configure_hud_mobject(self.total_label)

    def _update_segment_ticks(self, timeline: SceneTimeline) -> None:
        duration = timeline.duration
        sig = (len(timeline.segments), round(duration, 4))
        if sig == self._last_segment_signature:
            return
        self._last_segment_signature = sig

        ticks = []
        if duration > 0:
            start_t = timeline.start_time
            for seg in timeline.segments:
                frac = (seg.start_time - start_t) / duration
                if 0.0 < frac < 1.0:
                    x = self.track_left + frac * self.track_width
                    ticks.append(
                        Line(
                            [x, self.bar_y - 0.08, 0.0],
                            [x, self.bar_y + 0.08, 0.0],
                            stroke_color="#999999",
                            stroke_width=1.5,
                        )
                    )
        self.segment_ticks.set_submobjects(ticks)
        self._configure_hud_mobject(self.segment_ticks)

    def update(self, timeline: SceneTimeline) -> None:
        self._ensure_built()

        frac = timeline.progress
        fill_width = max(0.001, frac * self.track_width)
        half_h = 0.035
        x0 = self.track_left
        x1 = self.track_left + fill_width
        y0 = self.bar_y - half_h
        y1 = self.bar_y + half_h
        self.track_fill.set_points_as_corners([
            [x0, y0, 0.0],
            [x1, y0, 0.0],
            [x1, y1, 0.0],
            [x0, y1, 0.0],
            [x0, y0, 0.0],
        ])
        self.playhead.move_to([self.track_left + frac * self.track_width, self.bar_y, 0.0])

        self._update_segment_ticks(timeline)

        curr_rel = max(0.0, timeline.current_time - timeline.start_time)
        total_rel = timeline.duration
        curr_tenth = int(round(curr_rel * 10))
        total_tenth = int(round(total_rel * 10))
        if curr_tenth != self._last_curr_tenth or total_tenth != self._last_total_tenth:
            self._last_curr_tenth = curr_tenth
            self._last_total_tenth = total_tenth
            self.curr_label.set_value(curr_tenth / 10.0)
            self.total_label.set_value(total_tenth / 10.0)
            self._layout_time_labels()

    def get_mobjects(self, timeline: SceneTimeline) -> list[Mobject]:
        self.update(timeline)
        transport_icon = self.pause_icon if timeline.is_playing else self.play_icon
        return [
            self.backdrop,
            self.rewind_icon,
            transport_icon,
            self.track_bg,
            self.segment_ticks,
            self.track_fill,
            self.playhead,
            self.curr_label,
            self.slash_line,
            self.total_label,
        ]

    # Pure geometry hit-testing in fixed-frame coordinates

    def hit_bar(self, fixed_point: np.ndarray) -> bool:
        x, y = float(fixed_point[0]), float(fixed_point[1])
        half_w = self.bar_width / 2
        half_h = self.bar_height / 2 + 0.06
        return (-half_w <= x <= half_w) and (self.bar_y - half_h <= y <= self.bar_y + half_h)

    def hit_rewind(self, fixed_point: np.ndarray) -> bool:
        x, y = float(fixed_point[0]), float(fixed_point[1])
        return (
            abs(x - self.rewind_x) <= self.button_hit_radius
            and abs(y - self.bar_y) <= self.button_hit_radius
        )

    def hit_play_pause(self, fixed_point: np.ndarray) -> bool:
        x, y = float(fixed_point[0]), float(fixed_point[1])
        return (
            abs(x - self.play_x) <= self.button_hit_radius
            and abs(y - self.bar_y) <= self.button_hit_radius
        )

    def hit_track(self, fixed_point: np.ndarray) -> bool:
        x, y = float(fixed_point[0]), float(fixed_point[1])
        return (
            (self.track_left - 0.1 <= x <= self.track_right + 0.1)
            and abs(y - self.bar_y) <= self.track_hit_half_height
        )

    def track_fraction_for_x(self, x: float) -> float:
        if self.track_width <= 0:
            return 0.0
        return float(np.clip((x - self.track_left) / self.track_width, 0.0, 1.0))


class SceneTimeline:
    """Records scene states across frames and provides play/pause/rewind/seek playback."""

    def __init__(
        self,
        scene: Scene,
        enabled: bool = True,
        show_overlay: bool = True,
        playback_speed: float = 1.0,
        loop: bool = False,
    ):
        self.scene: Scene = scene
        self.enabled: bool = enabled
        self.show_overlay: bool = show_overlay
        self.playback_speed: float = playback_speed
        self.loop: bool = loop

        self.frames: list[TimelineFrame] = []
        self.frame_times: list[float] = []
        self.segments: list[TimelineSegment] = []
        self.slides: list[Slide] = []
        self.current_slide: int = -1
        self._active_slide: Slide | None = None

        self.current_index: int = -1
        self.is_playing: bool = False
        self.is_live: bool = False
        self.manually_paused: bool = False
        self.is_scrubbing: bool = False
        self.capturing_pointer: bool = False

        self._active_segment_start_time: float | None = None
        self._active_segment_start_frame: int = 0
        self._active_segment_label: str = ""
        self._play_anchor_time: float = 0.0
        self._play_wall_start: float = 0.0
        self.overlay: TimelineOverlay = TimelineOverlay()
        self._audio_player = None
        self._audio_unavailable = False

    def _sync_audio(self, playing: bool | None = None) -> None:
        """Place the soundtrack at the timeline playhead and set its transport state."""
        if not self.enabled or not self.scene.file_writer.includes_sound:
            return
        if self._audio_unavailable:
            return
        if self._audio_player is None:
            try:
                from phanimlib.utils.sounds import TimelineAudioPlayer
                self._audio_player = TimelineAudioPlayer(self.scene.file_writer.audio_segment)
            except Exception:
                # Audio output is optional; the visual preview remains usable without a
                # supported output device or the optional sounddevice package.
                self._audio_unavailable = True
                return
        should_play = self.is_playing if playing is None else playing
        if getattr(self.scene, "_reload_state", None) is not None:
            should_play = False
        self._audio_player.set_position(self.current_time, should_play)

    def suspend_audio(self) -> bool:
        """Pause preview audio if it is playing; report whether it was paused."""
        if self._audio_player is None or not self.is_playing:
            return False
        self._sync_audio(playing=False)
        return True

    def resume_audio(self) -> None:
        """Restore preview audio playback after `suspend_audio`."""
        self._sync_audio(playing=True)

    def audio_changed(self) -> None:
        """Refresh the preview stream after the scene soundtrack is edited."""
        if self._audio_player is not None:
            self._audio_player.close()
            self._audio_player = None
        self._sync_audio(playing=self.is_playing)

    def close_audio(self) -> None:
        if self._audio_player is not None:
            self._audio_player.close()
            self._audio_player = None

    @property
    def start_time(self) -> float:
        return self.frames[0].time if self.frames else 0.0

    @property
    def end_time(self) -> float:
        return self.frames[-1].time if self.frames else 0.0

    @property
    def duration(self) -> float:
        return max(0.0, self.end_time - self.start_time)

    @property
    def current_time(self) -> float:
        if 0 <= self.current_index < len(self.frames):
            return self.frames[self.current_index].time
        return self.scene.time

    @property
    def progress(self) -> float:
        if self.duration <= 0:
            return 0.0
        return float(np.clip((self.current_time - self.start_time) / self.duration, 0.0, 1.0))

    @property
    def at_end(self) -> bool:
        return len(self.frames) > 0 and self.current_index >= len(self.frames) - 1

    # Recording lifecycle

    def begin_recording(self) -> None:
        self.is_live = True
        self.is_playing = True
        self.manually_paused = False
        # Slides mode builds the timeline off-screen and starts audio in interact().
        self._sync_audio(playing=not self.scene.slides_mode)
        if self.enabled and not self.scene.skip_animations:
            self.record_frame()

    def finish_recording(self) -> None:
        if self.enabled and not self.scene.skip_animations:
            self.record_frame(force=True)
        self._close_active_slide()
        self.is_live = False
        self.is_playing = False
        self._sync_audio(playing=False)
        if self.frames:
            self.current_index = len(self.frames) - 1

    def begin_segment(self, label: str = "") -> None:
        if not self.enabled or self.scene.skip_animations:
            return
        self.record_frame(force=True)
        self._active_segment_start_time = self.scene.time
        self._active_segment_start_frame = max(0, len(self.frames) - 1)
        self._active_segment_label = label

    def end_segment(self) -> None:
        if not self.enabled or self.scene.skip_animations:
            self._active_segment_start_time = None
            return
        self.record_frame(force=True)
        if self._active_segment_start_time is not None:
            self.segments.append(
                TimelineSegment(
                    index=self.scene.num_plays,
                    label=self._active_segment_label,
                    start_time=self._active_segment_start_time,
                    end_time=self.scene.time,
                    start_frame=self._active_segment_start_frame,
                    end_frame=max(0, len(self.frames) - 1),
                )
            )
            self._active_segment_start_time = None

    def mark_slide(self, label: str = "", zone: str | None = None) -> Slide:
        """Record a new slide boundary at the current scene time."""
        from phanimlib.scene.scene import SceneState

        now = float(self.scene.time)
        if self.enabled and not self.scene.skip_animations:
            self.record_frame(force=True)
        last_frame = max(0, len(self.frames) - 1)
        state = None
        if self.enabled and not self.scene.skip_animations:
            if self.frames and abs(self.frames[-1].time - now) < 1e-9:
                state = self.frames[-1].state
            else:
                state = SceneState(
                    self.scene,
                    ignore=self.scene.get_timeline_ignored_mobjects(),
                )
        first_time = self.frames[0].time if self.frames else now
        if not self.slides and now > first_time + 1e-9:
            # Content before the first marker still forms a slide of its own.
            self.slides.append(Slide(
                index=0,
                label="",
                zone=None,
                start_time=first_time,
                start_frame=0,
                end_time=now,
                end_frame=last_frame,
                end_state=state,
            ))
        if self._active_slide is not None:
            self._active_slide.end_time = now
            self._active_slide.end_frame = last_frame
            self._active_slide.end_state = state
        slide = Slide(
            index=len(self.slides),
            label=label,
            zone=zone,
            start_time=now,
            start_frame=last_frame,
            end_time=now,
            end_frame=last_frame,
        )
        self.slides.append(slide)
        self._active_slide = slide
        return slide

    def _close_active_slide(self) -> None:
        if self._active_slide is None:
            return
        last_frame = max(0, len(self.frames) - 1)
        state = self.frames[-1].state if self.frames else None
        self._active_slide.end_time = float(self.scene.time)
        self._active_slide.end_frame = last_frame
        self._active_slide.end_state = state
        self._active_slide = None

    def _slide_index_for_time(self, time_value: float) -> int:
        index = 0
        for slide in self.slides:
            if slide.start_time <= time_value + 1e-9:
                index = slide.index
            else:
                break
        return index

    def show_slide(self, index: int, play: bool = False) -> bool:
        """Show a slide, optionally playing its animation up to its end."""
        if not self.slides:
            return False
        idx = int(np.clip(index, 0, len(self.slides) - 1))
        slide = self.slides[idx]
        self.current_slide = idx
        has_animation = slide.end_time > slide.start_time + 1e-6 and len(self.frames) > 1
        if play and has_animation:
            self.is_playing = False
            self.manually_paused = False
            start_frame = min(slide.start_frame, len(self.frames) - 1)
            self.seek_frame(start_frame, sync_audio=True, reset_play_clock=False)
            self.play()
            return True
        self.is_playing = False
        self.manually_paused = True
        if self.frames:
            self.current_index = int(np.clip(
                slide.end_frame, 0, len(self.frames) - 1,
            ))
        if slide.end_state is not None:
            self.scene.restore_state(slide.end_state)
            self.scene.update_mobjects(0)
        elif self.frames:
            self.seek_frame(
                min(slide.end_frame, len(self.frames) - 1),
                reset_play_clock=False,
            )
        self._sync_audio(playing=False)
        self._note_window_event()
        return True

    def next_slide(self, play: bool = True) -> bool:
        if not self.slides:
            return False
        target = 0 if self.current_slide < 0 else self.current_slide + 1
        if target >= len(self.slides):
            return False
        return self.show_slide(target, play=play)

    def previous_slide(self, play: bool = False) -> bool:
        if not self.slides:
            return False
        if self.current_slide <= 0:
            return self.show_slide(0, play=play)
        return self.show_slide(self.current_slide - 1, play=play)

    def record_frame(self, force: bool = False) -> None:
        if not self.enabled or self.scene.skip_animations:
            return
        from phanimlib.scene.scene import SceneState

        t = float(self.scene.time)
        ignored = self.scene.get_timeline_ignored_mobjects()

        # A seek during live recording creates a new branch. Discard the old
        # future before appending, otherwise frame_times stops being sorted and
        # bisect-based seeking can no longer reach older frames reliably.
        if self.frames and t <= self.frame_times[-1]:
            idx = bisect_left(self.frame_times, t)
            if idx < len(self.frames) and self.frame_times[idx] == t:
                if not force and idx == len(self.frames) - 1:
                    return
                ref_state = self.frames[idx - 1].state if idx > 0 else None
                state = SceneState(self.scene, ignore=ignored, reference_state=ref_state)
                self.frames[idx] = TimelineFrame(time=t, state=state)
                del self.frames[idx + 1:]
                del self.frame_times[idx + 1:]
            else:
                ref_state = self.frames[idx - 1].state if idx > 0 else None
                state = SceneState(self.scene, ignore=ignored, reference_state=ref_state)
                del self.frames[idx:]
                del self.frame_times[idx:]
                self.frames.append(TimelineFrame(time=t, state=state))
                self.frame_times.append(t)
            # The frames past the new branch are gone, so a segment kept has to end within
            # what is left of the timeline, or seeking to it lands on the wrong frame
            last = len(self.frames) - 1
            kept = []
            for segment in self.segments:
                if segment.end_time > t:
                    continue
                segment.end_frame = min(segment.end_frame, last)
                segment.start_frame = min(segment.start_frame, segment.end_frame)
                kept.append(segment)
            self.segments = kept
            self.current_index = last
            return

        ref_state = self.frames[-1].state if self.frames else None
        state = SceneState(self.scene, ignore=ignored, reference_state=ref_state)
        self.frames.append(TimelineFrame(time=t, state=state))
        self.frame_times.append(t)
        self.current_index = len(self.frames) - 1

    # Transport controls

    def _reset_play_clock(self) -> None:
        self._play_anchor_time = self.current_time
        self._play_wall_start = time.time()

    def _note_window_event(self) -> None:
        if self.scene.window is not None:
            self.scene.window.note_event()

    def play(self) -> None:
        if not self.is_live and self.at_end and len(self.frames) > 1:
            self.seek_frame(0)
        self.is_playing = True
        self.manually_paused = False
        self._reset_play_clock()
        self._sync_audio(playing=True)
        self._note_window_event()

    def pause(self) -> None:
        self.is_playing = False
        self.manually_paused = True
        self._sync_audio(playing=False)
        self._note_window_event()

    def toggle_play(self) -> None:
        if self.is_playing:
            self.pause()
            return
        if self.scene.slides_mode and self.slides:
            if self.current_slide < 0:
                self.show_slide(0, play=True)
                return
            slide = self.slides[self.current_slide]
            at_slide_end = (
                self.current_index >= slide.end_frame
                or abs(self.current_time - slide.end_time) < 1e-6
            )
            if at_slide_end:
                if self.current_slide + 1 < len(self.slides):
                    self.show_slide(self.current_slide + 1, play=True)
                else:
                    self.show_slide(self.current_slide, play=True)
                return
            self.play()
            return
        self.play()

    def rewind(self, duration: float | None = None) -> None:
        if not self.frames:
            return
        if duration is None:
            self.seek_frame(0)
        else:
            self.seek(self.current_time - float(duration))

    def seek_to_end(self) -> None:
        if self.frames:
            self.seek_frame(len(self.frames) - 1)

    def seek_fraction(self, fraction: float) -> None:
        if not self.frames:
            return
        clamped = float(np.clip(fraction, 0.0, 1.0))
        if clamped <= 0.0:
            self.seek_frame(0)
            return
        if clamped >= 1.0:
            self.seek_to_end()
            return
        target_time = self.start_time + clamped * self.duration
        self.seek(target_time)

    def seek(
        self,
        target_time: float,
        sync_audio: bool = True,
        reset_play_clock: bool = True,
    ) -> None:
        if not self.frames:
            return
        if target_time <= self.start_time:
            self.seek_frame(
                0,
                sync_audio=sync_audio,
                reset_play_clock=reset_play_clock,
            )
            return
        if target_time >= self.end_time:
            self.seek_frame(
                len(self.frames) - 1,
                sync_audio=sync_audio,
                reset_play_clock=reset_play_clock,
            )
            return
        clamped = float(np.clip(target_time, self.start_time, self.end_time))
        idx = bisect_left(self.frame_times, clamped)
        if idx >= len(self.frame_times):
            idx = len(self.frame_times) - 1
        elif idx > 0:
            before = self.frame_times[idx - 1]
            after = self.frame_times[idx]
            if abs(clamped - before) <= abs(after - clamped):
                idx -= 1
        self.seek_frame(
            idx,
            sync_audio=sync_audio,
            reset_play_clock=reset_play_clock,
        )

    def seek_frame(
        self,
        index: int,
        sync_audio: bool = True,
        reset_play_clock: bool = True,
    ) -> None:
        if not self.frames:
            return
        idx = int(np.clip(index, 0, len(self.frames) - 1))
        self.current_index = idx
        self.scene.restore_state(self.frames[idx].state)
        self.scene.update_mobjects(0)
        if sync_audio:
            self._sync_audio()
        if self.is_playing and reset_play_clock:
            self._reset_play_clock()
        self._note_window_event()

    def step(self, delta_frames: int = 1) -> None:
        if not self.frames:
            return
        self.pause()
        self.seek_frame(self.current_index + delta_frames)

    def previous_segment(self) -> None:
        if not self.frames:
            return
        if not self.segments:
            self.rewind()
            return
        curr_t = self.current_time
        for seg in reversed(self.segments):
            if seg.start_time < curr_t - 1e-3:
                self.seek_frame(seg.start_frame)
                return
        self.rewind()

    def next_segment(self) -> None:
        if not self.frames:
            return
        curr_t = self.current_time
        for seg in self.segments:
            if seg.start_time > curr_t + 1e-3:
                self.seek_frame(seg.start_frame)
                return
        self.seek_to_end()

    # Overlay & live/interactive loops

    def toggle_overlay(self, show: bool | None = None) -> None:
        self.show_overlay = (not self.show_overlay) if show is None else bool(show)
        self._note_window_event()

    def should_show_overlay(self) -> bool:
        return self.enabled and self.show_overlay and len(self.frames) > 1

    def get_overlay_mobjects(self) -> list[Mobject]:
        return self.overlay.get_mobjects(self)

    def _sync_live_frontier_clock(self) -> None:
        self.scene.virtual_animation_start_time = self.scene.time
        self.scene.real_animation_start_time = time.time()

    def handle_live_playback(self) -> None:
        """Handles pause, rewind, and catch-up playback while construct() is running."""
        if not self.enabled or self.scene.window is None or not self.frames:
            return
        if self.is_playing and self.at_end:
            return

        from phanimlib.scene.scene import EndScene

        fps = max(1, self.scene.camera.fps)
        frame_dt = 1.0 / fps
        self._reset_play_clock()

        while not (self.is_playing and self.at_end):
            if self.scene._end_scene_requested:
                self.scene._end_scene_requested = False
                raise EndScene()
            if self.scene.is_window_closing():
                raise EndScene()
            self.scene.check_for_source_reload()

            loop_start = time.time()
            if self.is_playing:
                elapsed = (loop_start - self._play_wall_start) * self.playback_speed
                target_time = self._play_anchor_time + elapsed
                if target_time >= self.end_time:
                    self.seek_frame(
                        len(self.frames) - 1,
                        reset_play_clock=False,
                    )
                    self.scene.draw_frame(dt=0, force_draw=True)
                    break
                self.seek(
                    target_time,
                    sync_audio=False,
                    reset_play_clock=False,
                )
                self.scene.draw_frame(dt=0, force_draw=True)
            else:
                self.scene.update_mobjects(0)
                self.scene.draw_frame(dt=0)

            spent = time.time() - loop_start
            time.sleep(max(frame_dt - spent, 0.0))

        self._sync_live_frontier_clock()

    def step_interact(self) -> None:
        """Runs one iteration of Scene.interact()."""
        self.scene.check_for_source_reload()
        fps = max(1, self.scene.camera.fps)
        frame_dt = 1.0 / fps
        loop_start = time.time()

        if self.is_playing and self.frames:
            elapsed = (loop_start - self._play_wall_start) * self.playback_speed
            target_time = self._play_anchor_time + elapsed
            limit_time = self.end_time
            limit_index = len(self.frames) - 1
            if self.scene.slides_mode and self.slides:
                if self.current_slide < 0:
                    self.current_slide = self._slide_index_for_time(
                        self._play_anchor_time,
                    )
                slide = self.slides[self.current_slide]
                limit_time = min(limit_time, slide.end_time)
                limit_index = min(slide.end_frame, len(self.frames) - 1)
            if target_time >= limit_time:
                if limit_time < self.end_time - 1e-9:
                    # Slides mode pauses when the current slide finishes.
                    self.seek_frame(limit_index, reset_play_clock=False)
                    self.is_playing = False
                    self._sync_audio(playing=False)
                elif self.loop and len(self.frames) > 1:
                    self.seek_frame(0)
                    self._reset_play_clock()
                    if self.scene.slides_mode and self.slides:
                        self.current_slide = 0
                else:
                    self.seek_frame(
                        len(self.frames) - 1,
                        reset_play_clock=False,
                    )
                    self.is_playing = False
                    self._sync_audio(playing=False)
            else:
                self.seek(
                    target_time,
                    sync_audio=False,
                    reset_play_clock=False,
                )
            self.scene.draw_frame(dt=0, force_draw=True)
        elif (
            len(self.frames) <= 1
            and not self.manually_paused
            and self.scene.should_update_mobjects()
        ):
            self.scene.update_frame(frame_dt)
            return
        else:
            self.scene.update_mobjects(0)
            self.scene.draw_frame(dt=0)

        spent = time.time() - loop_start
        time.sleep(max(frame_dt - spent, 0.0))

    # Mouse interaction on the overlay

    def handle_mouse_press(self, fixed_point: np.ndarray) -> bool:
        if not self.should_show_overlay():
            return False
        if not self.overlay.hit_bar(fixed_point):
            return False

        self.capturing_pointer = True
        if self.overlay.hit_rewind(fixed_point):
            self.rewind()
        elif self.overlay.hit_play_pause(fixed_point):
            self.toggle_play()
        elif self.overlay.hit_track(fixed_point):
            self.pause()
            self.is_scrubbing = True
            self.seek_fraction(self.overlay.track_fraction_for_x(float(fixed_point[0])))
        return True

    def handle_mouse_drag(self, fixed_point: np.ndarray) -> bool:
        if not self.capturing_pointer:
            return False
        if self.is_scrubbing:
            self.seek_fraction(self.overlay.track_fraction_for_x(float(fixed_point[0])))
        return True

    def handle_mouse_release(self) -> bool:
        if not self.capturing_pointer and not self.is_scrubbing:
            return False
        self.is_scrubbing = False
        self.capturing_pointer = False
        return True
