from __future__ import annotations

from collections import OrderedDict, deque
import math
import os
import platform
import random
import time
from functools import wraps
from contextlib import contextmanager
from contextlib import ExitStack

import numpy as np
from tqdm.auto import tqdm as ProgressDisplay

from phanimlib.animation.animation import Animation
from phanimlib.animation.animation import prepare_animation
from phanimlib.camera.camera import Camera
from phanimlib.camera.camera_frame import CameraFrame
from phanimlib.camera.keyframes import CameraKeyframe, CameraKeyframeTrack
from phanimlib.constants import ORIGIN, OUT, RIGHT, UL, BLACK, WHITE
from phanimlib.config import manim_config
from phanimlib.event_handler import EVENT_DISPATCHER
from phanimlib.event_handler.event_type import EventType
from phanimlib.event_keys import Keys
from phanimlib.event_keys import Mods
from phanimlib.logger import log
from phanimlib.mobject.mobject import _AnimationBuilder
from phanimlib.mobject.mobject import Group
from phanimlib.mobject.mobject import Mobject
from phanimlib.mobject.mobject import Point
from phanimlib.mobject.numbers import Integer
from phanimlib.mobject.shape_matchers import BackgroundRectangle
from phanimlib.mobject.svg.text_mobject import Text
from phanimlib.mobject.style import Theme
from phanimlib.mobject.types.vectorized_mobject import VGroup
from phanimlib.mobject.types.vectorized_mobject import VMobject
from phanimlib.scene.scene_file_writer import SceneFileWriter
from phanimlib.scene.timeline import SceneTimeline
from phanimlib.scene.zone import Subzone, Zone, _normalize_direction
from phanimlib.renderer.postprocess import Bloom, PostProcessingEffect
from phanimlib.utils.dict_ops import merge_dicts_recursively
from phanimlib.utils.family_ops import extract_mobject_family_members
from phanimlib.utils.family_ops import recursive_mobject_remove
from phanimlib.utils.rate_functions import smooth
from phanimlib.utils.sounds import play_sound
from phanimlib.utils.color import color_to_rgba
from phanimlib.window import Window

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Callable, Iterable, TypeVar, Optional
    from phanimlib.typing import Vect3

    T = TypeVar('T')

    from PIL.Image import Image

    from phanimlib.animation.animation import Animation


class CameraFollow:
    """Handle returned by ``Scene.camera_follow``. Call ``stop()`` to end it."""

    def __init__(self, scene: "Scene", target: Mobject):
        self.scene = scene
        self.target = target
        self._updater = None

    @property
    def active(self) -> bool:
        return self._updater is not None

    def stop(self) -> "CameraFollow":
        """Stop the camera from following the target."""
        if self._updater is not None:
            self.scene.frame.remove_updater(self._updater)
            self._updater = None
            if self.scene._camera_follow_handle is self:
                self.scene._camera_follow_handle = None
        return self


class Scene(object):
    random_seed: int = 0
    pan_sensitivity: float = 0.5
    scroll_sensitivity: float = 20
    drag_to_pan: bool = True
    max_num_saved_states: int = 50
    default_camera_config: dict = dict()
    default_file_writer_config: dict = dict()
    samples = 0
    # Euler angles, in degrees
    default_frame_orientation = (0, 0)

    def __init__(
        self,
        window: Optional[Window] = None,
        camera_config: dict = dict(),
        file_writer_config: dict = dict(),
        skip_animations: bool = False,
        always_update_mobjects: bool = False,
        start_at_animation_number: int | None = None,
        end_at_animation_number: int | None = None,
        show_animation_progress: bool = False,
        leave_progress_bars: bool = False,
        preview_while_skipping: bool = True,
        presenter_mode: bool = False,
        default_wait_time: float = 1.0,
        invert_zoom_scroll: bool = False,
        record_timeline: bool | None = None,
        show_timeline: bool = True,
        slides_mode: bool = False,
    ):
        self.skip_animations = skip_animations
        self.always_update_mobjects = always_update_mobjects
        self.start_at_animation_number = start_at_animation_number
        self.end_at_animation_number = end_at_animation_number
        self.show_animation_progress = show_animation_progress
        self.leave_progress_bars = leave_progress_bars
        self.preview_while_skipping = preview_while_skipping
        self.presenter_mode = presenter_mode
        self.default_wait_time = default_wait_time
        self.invert_zoom_scroll = invert_zoom_scroll
        self.slides_mode = slides_mode

        self.camera_config = merge_dicts_recursively(
            manim_config.camera,         # Global default
            self.default_camera_config,  # Updated configuration that subclasses may specify
            camera_config,               # Updated configuration from instantiation
        )
        self.file_writer_config = merge_dicts_recursively(
            manim_config.file_writer,
            self.default_file_writer_config,
            file_writer_config,
        )

        self.window = window
        if self.window:
            self.window.init_for_scene(self)
            # Keep live scene timing aligned with the preview's 60 FPS target.
            self.camera_config["fps"] = 60

        # Core state of the scene
        self.camera: Camera = Camera(
            window=self.window,
            samples=self.samples,
            **self.camera_config
        )
        self.frame: CameraFrame = self.camera.frame
        self.frame.reorient(*self.default_frame_orientation)
        self.frame.make_orientation_default()
        # Poses set with camera_keyframe, applied from the scene time on every frame
        self.camera_keyframes = CameraKeyframeTrack()
        self._camera_follow_handle: CameraFollow | None = None

        self.file_writer = SceneFileWriter(self, **self.file_writer_config)
        self.mobjects: list[Mobject] = [self.camera.frame]
        self.id_to_mobject_map: dict[int, Mobject] = dict()
        # The family members a theme has already been offered, kept here so that adding one
        # mobject does not walk the whole scene, see add
        self._themed_members: set[Mobject] = set()
        self.num_plays: int = 0
        self.time: float = 0
        self._background_animations = []
        self.skip_time: float = 0
        self.original_skipping_status: bool = self.skip_animations
        self.undo_stack = []
        self.redo_stack = []
        if record_timeline is None:
            record_timeline = (self.window is not None) or (not self.file_writer.write_to_movie)
        self.timeline = SceneTimeline(
            self,
            enabled=record_timeline,
            show_overlay=show_timeline,
        )
        self.zones: dict[str, Zone] = {}
        self._watched_file: str | None = None
        self._watched_file_signature: tuple[int, int] | None = None
        self._pending_file_signature: tuple[int, int] | None = None
        self._pending_file_since: float | None = None
        self._force_source_reload = False
        self._reload_state: dict | None = None
        self._end_scene_requested = False
        self.theme: Theme | None = None
        self._preview_fps_overlay: VGroup | None = None
        self._preview_fps_value: Integer | None = None
        self._preview_fps_timestamps: deque[float] = deque(maxlen=60)
        self._preview_fps_last_frame_time: float | None = None
        self._preview_fps_last_update = 0.0

        if self.start_at_animation_number is not None:
            self.skip_animations = True
        if self.file_writer.has_progress_display():
            self.show_animation_progress = False

        # Items associated with interaction
        self.mouse_point = Point()
        self.mouse_drag_point = Point()
        self.hold_on_wait = self.presenter_mode
        self.quit_interaction = False

        # Much nicer to work with deterministic scenes
        if self.random_seed is not None:
            random.seed(self.random_seed)
            np.random.seed(self.random_seed)

    def __str__(self) -> str:
        return self.__class__.__name__

    def get_window(self) -> Window | None:
        return self.window

    def run(self) -> None:
        manim_config.run.current_scene = self
        self.virtual_animation_start_time: float = 0
        self.real_animation_start_time: float = time.time()
        self._watched_file = self._get_watched_file()
        self._watched_file_signature = self._get_file_signature(self._watched_file)
        self._pending_file_signature = None
        self._pending_file_since = None
        self._reload_state = (
            getattr(manim_config.run, "reload_state", None)
            if self.window is not None else None
        )
        if self._reload_state is not None:
            view_offset = self._reload_state.get("camera_view_offset")
            if view_offset is not None:
                self.camera.set_preview_view_offset(view_offset)
        self.file_writer.begin()

        self.setup()
        if self.window is not None:
            # Keep Typst's one-time compiler/font initialization out of the
            # timeline, where it could appear as a playback hitch.
            from phanimlib.utils.typst_file_writing import warm_typst_compiler
            warm_typst_compiler()
        self.timeline.begin_recording()
        try:
            self.construct()
            self._finish_background_animations()
            self.timeline.finish_recording()
            if self._reload_state is not None:
                reload_state = self._reload_state
                self.timeline.seek(reload_state["time"])
                self.virtual_animation_start_time = self.time
                self.real_animation_start_time = time.time()
                manim_config.run.reload_state = None
                self._reload_state = None
                if reload_state["is_playing"]:
                    self.timeline.play()
                else:
                    # The scene must play internally while rebuilding its timeline,
                    # but the user's paused transport state wins after restoration.
                    self.timeline.pause()
            self.interact()
        except EndScene:
            self._finish_background_animations()
            self.timeline.finish_recording()
        except KeyboardInterrupt:
            # Get rid keyboard interupt symbols
            print("", end="\r")
            self.file_writer.ended_with_interrupt = True
            self.timeline.finish_recording()
        self.tear_down()
        if getattr(manim_config.run, "current_scene", None) is self:
            manim_config.run.current_scene = None

    def setup(self) -> None:
        """
        This is meant to be implement by any scenes which
        are comonly subclassed, and have some common setup
        involved before the construct method is called.
        """
        pass

    def construct(self) -> None:
        # Where all the animation happens
        # To be implemented in subclasses
        pass

    def tear_down(self) -> None:
        self.stop_skipping()
        self.timeline.close_audio()
        self.file_writer.finish()
        if self.window and not manim_config.run.is_reload:
            self.window.destroy()
            self.window = None

    def interact(self) -> None:
        """
        If there is a window, enter a loop which updates the frame, each of those
        pulling whatever events the window has to report
        """
        if self.window is None:
            return
        if self.slides_mode:
            log.info(
                "\nTips: Slides mode. `right`/`space` next slide, `left` previous, " +
                "`home`/`end` first/last, `tab` toggle bar. " +
                "Press `command + q` or `esc` to quit"
            )
        else:
            log.info(
                "\nTips: Using the keys `d`, `f`, or `z` " +
                "you can interact with the scene. " +
                "Timeline: `space`/`p` play/pause, `0`/`home` rewind, " +
                "`left`/`right` seek, `,`/`.` step, `[`/`]` segments, `tab` toggle bar. " +
                "Press `command + q` or `esc` to quit"
            )
        self.skip_animations = False
        if self.slides_mode and self.timeline.slides:
            self.timeline.show_slide(0, play=True)
        while not self.is_window_closing():
            self.timeline.step_interact()

    def embed(
        self,
        close_scene_on_exit: bool = True,
        show_animation_progress: bool = False,
    ) -> None:
        if not self.window:
            # Embed is only relevant for interactive development with a Window
            return
        self.show_animation_progress = show_animation_progress
        self.stop_skipping()
        self.update_frame(force_draw=True)

        # Imported here rather than with the module, since the shell it brings with it is only
        # wanted by a scene which is embedded
        from phanimlib.scene.scene_embed import InteractiveSceneEmbed

        InteractiveSceneEmbed(self).launch()

        # End scene when exiting an embed
        if close_scene_on_exit:
            raise EndScene()

    # Only these methods should touch the camera

    def get_image(self) -> Image:
        if self.window is None:
            return self.camera.get_image()
        # A window has the camera drawing at its size, so the frame has to be drawn again
        # at the resolution an image of it is meant to come out at
        with self.camera.at_output_resolution():
            self.camera.capture(*self.mobjects)
            return self.camera.get_image()

    def show(self) -> None:
        self.update_frame(force_draw=True)
        self.get_image().show()

    def update_frame(self, dt: float = 0, force_draw: bool = False) -> None:
        self.check_for_source_reload()
        self.increment_time(dt)
        self._progress_background_animations(dt)
        self.update_mobjects(dt)
        self.draw_frame(dt, force_draw)

    @staticmethod
    def _get_file_signature(file_path: str | None) -> tuple[int, int] | None:
        if file_path is None:
            return None
        try:
            stat = os.stat(file_path)
            return stat.st_mtime_ns, stat.st_size
        except OSError:
            return None

    @staticmethod
    def _get_watched_file() -> str | None:
        run_config = manim_config.run
        if not run_config.show_in_window or not run_config.file_name:
            return None
        return os.path.abspath(os.path.expanduser(run_config.file_name))

    def check_for_source_reload(self) -> None:
        """Restart a preview when its source file changes and still compiles."""
        if self._end_scene_requested:
            self._end_scene_requested = False
            raise EndScene()
        if self._watched_file is None:
            return
        force_reload = self._force_source_reload
        self._force_source_reload = False
        signature = self._get_file_signature(self._watched_file)
        if signature is None:
            self._pending_file_signature = None
            self._pending_file_since = None
            return
        if not force_reload:
            if signature == self._watched_file_signature:
                self._pending_file_signature = None
                self._pending_file_since = None
                return
            if signature != self._pending_file_signature:
                # Editors may save by writing the file in several steps. Wait until the
                # signature has settled before trying to reload it.
                self._pending_file_signature = signature
                self._pending_file_since = time.monotonic()
                return
            if (
                self._pending_file_since is not None
                and time.monotonic() - self._pending_file_since < 0.2
            ):
                return
        self._watched_file_signature = signature
        self._pending_file_signature = None
        self._pending_file_since = None
        try:
            with open(self._watched_file, encoding="utf-8") as source_file:
                compile(source_file.read(), self._watched_file, "exec")
        except (OSError, SyntaxError) as err:
            log.error("Scene reload paused until the source is fixed: %s", err)
            self.timeline.pause()
            if self.window is not None:
                self.window.canvas.set_title("Phanim — Scene error (details in terminal)")
            return

        log.info("Scene file changed; restarting preview")
        # Shader files and their #INSERT dependencies are cached after first use.
        # A scene reload can change Python-provided shader snippets, but it must
        # also pick up edits to WGSL files before the new scene builds materials.
        from phanimlib.renderer.shader_source import read_shader_file
        read_shader_file.cache_clear()
        # The device outlives the scene, so an image or a video is read from its file again
        # rather than drawn as it was first loaded, see Gpu.drop_images
        self.camera.gpu.drop_images()
        # The shaders are built afresh too, the source they come from having been edited,
        # see Gpu.new_generation
        self.camera.gpu.new_generation()
        # If another save lands while a previous version is rebuilding, retain
        # the user's original playhead and transport state. The reconstruction
        # timeline itself temporarily reports playing while it catches up.
        manim_config.run.reload_state = (
            dict(self._reload_state)
            if self._reload_state is not None
            else {
                "time": self.timeline.current_time,
                "is_playing": self.timeline.is_playing,
            }
        )
        manim_config.run.reload_state["camera_view_offset"] = (
            self.camera.get_preview_view_offset()
        )
        manim_config.run.is_reload = True
        raise EndScene()

    def draw_frame(self, dt: float = 0, force_draw: bool = False) -> None:
        if self.skip_animations and not force_draw:
            return

        if self.is_window_closing():
            raise EndScene()

        if self._reload_state is not None:
            # Reconstruct the whole timeline off-screen. Showing frames as soon as
            # the old playhead is reached makes a paused preview appear to resume
            # while the remainder of construct() is still running.
            if self.window is not None:
                self.window.poll_events()
            return

        if self.window is not None and self.slides_mode and self.timeline.is_live:
            # Slides mode builds its timeline off-screen, then presents the first
            # slide in Scene.interact(), instead of playing construct() live.
            if self.is_window_closing():
                raise EndScene()
            self.window.poll_events()
            return

        if self.window is not None and min(self.window.get_size()) <= 0:
            # Keep scene time and animation updates moving while minimized, but do not
            # resize GPU textures or present frames until the window is restored.
            self.window.poll_events()
            return

        if self.window and dt == 0 and not self.window.has_undrawn_event() and not force_draw:
            # In this case, there's no need for new rendering, but we
            # shoudl still listen for new events
            self.window.poll_events()
            return

        mobjects = self.mobjects
        if self.window:
            mobjects = list(self.mobjects)
            if self.timeline.should_show_overlay():
                mobjects.extend(self.timeline.get_overlay_mobjects())
            self._update_preview_fps()
            mobjects.append(self._get_preview_fps_overlay())
        self.camera.animation_time = self.time
        self.camera.capture(*mobjects)

        if self.window and not self.skip_animations:
            vt = self.time - self.virtual_animation_start_time
            rt = time.time() - self.real_animation_start_time
            time.sleep(max(vt - rt, 0))

    def _get_preview_fps_overlay(self) -> VGroup:
        """Build the HUD once; it is passed only to live-window captures."""
        if self._preview_fps_overlay is None:
            label = Text("FPS", font_size=15, color=WHITE)
            self._preview_fps_value = Integer(
                0,
                color=WHITE,
                font_size=15,
                group_with_commas=False,
            )
            content = VGroup(label, self._preview_fps_value).arrange(RIGHT, buff=0.1)
            self._preview_fps_overlay = content
            self._preview_fps_overlay.to_corner(UL, buff=0.18)
            self._preview_fps_overlay.fix_in_frame()
            self._preview_fps_overlay.set_z_index(10000)
        return self._preview_fps_overlay

    def _update_preview_fps(self) -> None:
        """Update a rolling preview frame rate twice per second."""
        now = time.perf_counter()
        if self._preview_fps_last_frame_time is not None:
            self._preview_fps_timestamps.append(now)
        self._preview_fps_last_frame_time = now

        if self._preview_fps_last_update == 0.0:
            self._preview_fps_last_update = now
            return
        if now - self._preview_fps_last_update < 0.5:
            return
        if len(self._preview_fps_timestamps) >= 2:
            elapsed = self._preview_fps_timestamps[-1] - self._preview_fps_timestamps[0]
            if elapsed > 0 and self._preview_fps_value is not None:
                fps = (len(self._preview_fps_timestamps) - 1) / elapsed
                self._preview_fps_value.set_value(round(fps))
        self._preview_fps_last_update = now

    def emit_frame(self) -> None:
        if not self.skip_animations:
            self.file_writer.write_frame()

    # Related to updating

    def update_mobjects(self, dt: float) -> None:
        # The camera keyframe track reads the scene time, not dt, so a seek to a
        # time and a render of that time put the camera in the same place
        if len(self.camera_keyframes) > 0:
            self.camera_keyframes.apply(self.frame, self.time)
        for mobject in self.mobjects:
            # The frame rate is passed in so that if dt spans multiple frames,
            # as it does when animations are skipped, time based updaters are
            # still called once per frame that would have been rendered
            mobject.update(dt, frame_rate=self.camera.fps)

    def should_update_mobjects(self) -> bool:
        return self.always_update_mobjects or any(
            mob.has_updaters() for mob in self.mobjects
        )

    # Related to time

    def get_time(self) -> float:
        return self.time

    def increment_time(self, dt: float) -> None:
        self.time += dt

    # Related to internal mobject organization

    def get_top_level_mobjects(self) -> list[Mobject]:
        # Return only those which are not in the family
        # of another mobject from the scene
        mobjects = self.get_mobjects()
        families = [m.get_family() for m in mobjects]

        def is_top_level(mobject):
            num_families = sum([
                (mobject in family)
                for family in families
            ])
            return num_families == 1
        return list(filter(is_top_level, mobjects))

    def get_mobject_family_members(self) -> list[Mobject]:
        return extract_mobject_family_members(self.mobjects)

    @staticmethod
    def affects_mobject_list(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(self, *args, **kwargs):
            func(self, *args, **kwargs)
            return self
        return wrapper

    @affects_mobject_list
    def add(self, *new_mobjects: Mobject):
        """
        Mobjects will be displayed, from background to
        foreground in the order with which they are added.
        """
        # Removed first, so that whatever is being added is treated as new by the theme below
        self.remove(*new_mobjects)
        for mobject in new_mobjects:
            if self.theme is not None:
                self.theme.apply_new(mobject, self._themed_members)
            # Registered as it is added, so that a theme applied later leaves it alone. This
            # is what keeps an add from walking the scene, see _themed_members
            self._themed_members.update(mobject.get_family())
        self.mobjects += new_mobjects
        # No reordering by z_index here: this list stays in the order things were added, and
        # the renderer settles what a z_index has to say about drawing order, see
        # Renderer.resolve
        self.id_to_mobject_map.update({
            id(sm): sm
            for m in new_mobjects
            for sm in m.get_family()
        })
        return self

    def add_mobjects_among(self, values: Iterable):
        """
        This is meant mostly for quick prototyping,
        e.g. to add all mobjects defined up to a point,
        call self.add_mobjects_among(locals().values())
        """
        self.add(*filter(
            lambda m: isinstance(m, Mobject),
            values
        ))
        return self

    def set_theme(self, theme: Theme | None) -> Scene:
        """Set a theme for mobjects added after this call."""
        self.theme = theme
        return self

    @affects_mobject_list
    def replace(self, mobject: Mobject, *replacements: Mobject):
        if mobject in self.mobjects:
            index = self.mobjects.index(mobject)
            self.mobjects = [
                *self.mobjects[:index],
                *replacements,
                *self.mobjects[index + 1:]
            ]
            self._themed_members.difference_update(mobject.get_family())
            for replacement in replacements:
                self._themed_members.update(replacement.get_family())
        return self

    @affects_mobject_list
    def remove(self, *mobjects_to_remove: Mobject):
        """
        Removes anything in mobjects from scenes mobject list, but in the event that one
        of the items to be removed is a member of the family of an item in mobject_list,
        the other family members are added back into the list.

        For example, if the scene includes Group(m1, m2, m3), and we call scene.remove(m1),
        the desired behavior is for the scene to then include m2 and m3 (ungrouped).
        """
        to_remove = set(extract_mobject_family_members(mobjects_to_remove))
        new_mobjects, _ = recursive_mobject_remove(self.mobjects, to_remove)
        self.mobjects = new_mobjects
        # What leaves the scene is new again if it comes back, as far as a theme is concerned
        self._themed_members.difference_update(to_remove)

    @affects_mobject_list
    def remove_all_except(self, *mobjects_to_keep : Mobject):
        self.clear()
        self.add(*mobjects_to_keep)

    def bring_to_front(self, *mobjects: Mobject):
        self.add(*mobjects)
        return self

    @affects_mobject_list
    def bring_to_back(self, *mobjects: Mobject):
        self.remove(*mobjects)
        self.mobjects = list(mobjects) + self.mobjects
        for mobject in mobjects:
            self._themed_members.update(mobject.get_family())
        return self

    @affects_mobject_list
    def clear(self):
        self.mobjects = []
        self._themed_members.clear()
        return self

    def get_mobjects(self) -> list[Mobject]:
        return list(self.mobjects)

    def get_mobject_copies(self) -> list[Mobject]:
        return [m.copy() for m in self.mobjects]

    def point_to_mobject(
        self,
        point: np.ndarray,
        search_set: Iterable[Mobject] | None = None,
        buff: float = 0
    ) -> Mobject | None:
        """
        E.g. if clicking on the scene, this returns the top layer mobject
        under a given point
        """
        if search_set is None:
            search_set = self.mobjects
        for mobject in reversed(search_set):
            if mobject.is_point_touching(point, buff=buff):
                return mobject
        return None

    def get_group(self, *mobjects):
        if all(isinstance(m, VMobject) for m in mobjects):
            return VGroup(*mobjects)
        else:
            return Group(*mobjects)

    def id_to_mobject(self, id_value):
        return self.id_to_mobject_map[id_value]

    def ids_to_group(self, *id_values):
        return self.get_group(*filter(
            lambda x: x is not None,
            map(self.id_to_mobject, id_values)
        ))

    def i2g(self, *id_values):
        return self.ids_to_group(*id_values)

    def i2m(self, id_value):
        return self.id_to_mobject(id_value)

    # Related to skipping

    def update_skipping_status(self) -> None:
        if self.start_at_animation_number is not None:
            if self.num_plays == self.start_at_animation_number:
                self.skip_time = self.time
                if not self.original_skipping_status:
                    self.stop_skipping()
        if self.end_at_animation_number is not None:
            if self.num_plays >= self.end_at_animation_number:
                raise EndScene()

    def stop_skipping(self) -> None:
        self.virtual_animation_start_time = self.time
        self.real_animation_start_time = time.time()
        self.skip_animations = False

    # Methods associated with running animations

    def get_time_progression(
        self,
        run_time: float,
        n_iterations: int | None = None,
        desc: str = "",
        override_skip_animations: bool = False
    ) -> list[float] | np.ndarray | ProgressDisplay:
        if self.skip_animations and not override_skip_animations:
            return [run_time]

        if run_time <= 0:
            times = np.array([], dtype=float)
        else:
            frame_dt = 1 / self.camera.fps
            frame_count = max(1, int(np.ceil(run_time / frame_dt - 1e-10)))
            times = np.arange(1, frame_count + 1, dtype=float) * frame_dt
            # Always record the requested endpoint, even when floating point
            # rounding puts the last regular frame just before the duration.
            times[-1] = run_time

        self.file_writer.set_progress_display_description(sub_desc=desc)

        if self.show_animation_progress:
            return ProgressDisplay(
                times,
                total=n_iterations,
                leave=self.leave_progress_bars,
                ascii=True if platform.system() == 'Windows' else None,
                desc=desc,
                bar_format="{l_bar} {n_fmt:3}/{total_fmt:3} {rate_fmt}{postfix}",
            )
        else:
            return times

    def get_run_time(self, animations: Iterable[Animation]) -> float:
        return np.max([animation.get_run_time() for animation in animations])

    def get_animation_time_progression(
        self,
        animations: Iterable[Animation]
    ) -> list[float] | np.ndarray | ProgressDisplay:
        animations = list(animations)
        run_time = self.get_run_time(animations)
        description = f"{self.num_plays} {animations[0]}"
        if len(animations) > 1:
            description += ", etc."
        time_progression = self.get_time_progression(run_time, desc=description)
        return time_progression

    def get_wait_time_progression(
        self,
        duration: float,
        stop_condition: Callable[[], bool] | None = None
    ) -> list[float] | np.ndarray | ProgressDisplay:
        kw = {"desc": f"{self.num_plays} Waiting"}
        if stop_condition is not None:
            kw["n_iterations"] = -1  # So it doesn't show % progress
            kw["override_skip_animations"] = True
        return self.get_time_progression(duration, **kw)

    def pre_play(self, description: str = "", record_segment: bool = True):
        if self.presenter_mode and self.num_plays == 0:
            self.hold_loop()

        self.update_skipping_status()
        if record_segment:
            self.timeline.begin_segment(description)

        if not self.skip_animations:
            self.file_writer.begin_animation()

        if self.window:
            self.virtual_animation_start_time = self.time
            self.real_animation_start_time = time.time()

    def post_play(self):
        self.timeline.end_segment()

        if not self.skip_animations:
            self.file_writer.end_animation()

        if self.preview_while_skipping and self.skip_animations and self.window is not None:
            # Show some quick frames along the way
            self.update_frame(dt=0, force_draw=True)

        self.num_plays += 1

    def begin_animations(self, animations: Iterable[Animation]) -> None:
        all_mobjects = set(self.get_mobject_family_members())
        for animation in animations:
            family = animation.mobject.get_family()
            drawn = [mob for mob in family if mob.has_points()]
            shown_already = len(drawn) > 0 and all(mob in all_mobjects for mob in drawn)
            if self.theme is not None and animation.mobject not in all_mobjects and not shown_already:
                self.theme.apply_new(animation.mobject, all_mobjects)
            animation.begin()
            # Anything animated that's not already in the
            # scene gets added to the scene.  Note, for
            # animated mobjects that are in the family of
            # those on screen, this can result in a restructuring
            # of the scene.mobjects list, which is usually desired.
            # A group holding nothing but mobjects already on screen is
            # itself already on screen, though, and restructuring for its
            # sake would cost its ancestors whatever points they draw
            # themselves, so leave the scene as it is.
            if animation.mobject not in all_mobjects and not shown_already:
                self.add(animation.mobject)
                all_mobjects = all_mobjects.union(family)

    def progress_through_animations(self, animations: Iterable[Animation]) -> None:
        last_t = 0
        for t in self.get_animation_time_progression(animations):
            dt = t - last_t
            last_t = t
            # The clock moves before anything else in the frame, so that time
            # based updaters are evaluated at the moment the frame stands for.
            self.increment_time(dt)
            for animation in animations:
                animation.update_reference_mobjects(dt, frame_rate=self.camera.fps)
                alpha = t / animation.run_time
                animation.interpolate(alpha)
            self._progress_background_animations(dt)
            # Updaters on the mobjects themselves have the last word, applied
            # on top of whatever the animations just interpolated
            self.update_mobjects(dt)
            self.timeline.record_frame()
            self.draw_frame(dt)
            self.emit_frame()
            self.timeline.handle_live_playback()

    def finish_animations(self, animations: Iterable[Animation]) -> None:
        for animation in animations:
            animation.finish()
            animation.clean_up_from_scene(self)
        # Note that the passage of time during the animation, including
        # for the case of skipped animations, is handled by
        # progress_through_animations
        self.update_mobjects(0)

    def _progress_background_animations(self, dt: float) -> None:
        if not self._background_animations:
            return
        active = []
        finished = []
        for animation, elapsed in self._background_animations:
            elapsed += dt
            animation.update_reference_mobjects(dt, frame_rate=self.camera.fps)
            run_time = animation.run_time
            alpha = 1.0 if run_time <= 0 else min(elapsed / run_time, 1.0)
            animation.interpolate(alpha)
            if run_time <= 0 or elapsed >= run_time - 1e-9:
                finished.append(animation)
            else:
                active.append((animation, elapsed))
        self._background_animations = active
        for animation in finished:
            animation.finish()
            animation.clean_up_from_scene(self)

    def _finish_background_animations(self) -> None:
        if not self._background_animations:
            return
        animations = [animation for animation, _ in self._background_animations]
        self._background_animations = []
        self.finish_animations(animations)

    @affects_mobject_list
    def play(
        self,
        *proto_animations: Animation | _AnimationBuilder,
        run_time: float | None = None,
        rate_func: Callable[[float], float] | None = None,
        lag_ratio: float | None = None,
    ) -> None:
        if len(proto_animations) == 0:
            log.warning("Called Scene.play with no animations")
            return
        animations = list(map(prepare_animation, proto_animations))
        for anim in animations:
            anim.update_rate_info(run_time, rate_func, lag_ratio)
        description = ", ".join(type(a).__name__ for a in animations[:2])
        if len(animations) > 2:
            description += ", ..."
        self.pre_play(description, record_segment=False)
        self.begin_animations(animations)
        # Animation.begin() establishes each mobject's true starting appearance
        # (for example, an empty path for ShowCreation). Capture that state after
        # it runs so timeline playback never flashes the untouched full object.
        self.timeline.begin_segment(description)
        self.progress_through_animations(animations)
        self.finish_animations(animations)
        self.post_play()

    def play_bg(
        self,
        *proto_animations: Animation | _AnimationBuilder,
        run_time: float | None = None,
        rate_func: Callable[[float], float] | None = None,
        lag_ratio: float | None = None,
    ) -> None:
        """Start animations now and continue without waiting for them to end.

        Background animations advance during later ``play`` and ``wait`` calls.
        Any still running when ``construct`` ends jump to their final state.
        """
        if len(proto_animations) == 0:
            log.warning("Called Scene.play_bg with no animations")
            return
        animations = list(map(prepare_animation, proto_animations))
        for anim in animations:
            anim.update_rate_info(run_time, rate_func, lag_ratio)
        self.begin_animations(animations)
        for animation in animations:
            self._background_animations.append((animation, 0.0))

    def wait(
        self,
        duration: Optional[float] = None,
        stop_condition: Callable[[], bool] = None,
        note: str = None,
        ignore_presenter_mode: bool = False
    ):
        if duration is None:
            duration = self.default_wait_time
        self.pre_play("Wait")
        self.update_mobjects(dt=0)  # Any problems with this?
        if self.presenter_mode and not self.skip_animations and not ignore_presenter_mode:
            if note:
                log.info(note)
            self.hold_loop()
        else:
            time_progression = self.get_wait_time_progression(duration, stop_condition)
            last_t = 0
            for t in time_progression:
                self.check_for_source_reload()
                dt = t - last_t
                last_t = t
                self.increment_time(dt)
                self._progress_background_animations(dt)
                self.update_mobjects(dt)
                self.timeline.record_frame()
                self.draw_frame(dt)
                self.emit_frame()
                self.timeline.handle_live_playback()
                if stop_condition is not None and stop_condition():
                    break
        self.post_play()

    def hold_loop(self):
        while self.hold_on_wait:
            self.update_frame(dt=1 / self.camera.fps)
        self.hold_on_wait = True

    def wait_until(
        self,
        stop_condition: Callable[[], bool],
        max_time: float = 60
    ):
        self.wait(max_time, stop_condition=stop_condition)

    def force_skipping(self):
        self.original_skipping_status = self.skip_animations
        self.skip_animations = True
        return self

    def revert_to_original_skipping_status(self):
        if hasattr(self, "original_skipping_status"):
            self.skip_animations = self.original_skipping_status
        return self

    def add_sound(
        self,
        sound_file: str,
        time_offset: float = 0,
        gain: float | None = None,
        gain_to_background: float | None = None
    ):
        if self.skip_animations:
            return
        time = self.get_time() + time_offset
        self.file_writer.add_sound(sound_file, time, gain, gain_to_background)
        self.timeline.audio_changed()

    # Timeline playback helpers

    def add_post_processing_effect(
        self,
        effect: PostProcessingEffect,
    ) -> PostProcessingEffect:
        """Append a GPU post-processing effect to the scene's render chain."""
        return self.camera.add_post_processing_effect(effect)

    def remove_post_processing_effect(self, effect: PostProcessingEffect) -> None:
        """Remove a previously added GPU post-processing effect."""
        self.camera.remove_post_processing_effect(effect)

    def add_bloom(
        self,
        intensity: float = 2.0,
        threshold: float = 0.64,
        radius: float = 5.0,
        resolution_scale: int = 2,
    ) -> Bloom:
        """Enable a GPU bloom effect for the whole scene and return its settings."""
        effect = Bloom(
            intensity=intensity,
            threshold=threshold,
            radius=radius,
            resolution_scale=resolution_scale,
        )
        self.camera.set_bloom(effect)
        return effect

    def get_timeline_ignored_mobjects(self) -> list[Mobject]:
        return []

    def pause(self) -> None:
        self.timeline.pause()

    def resume(self) -> None:
        self.timeline.play()

    def toggle_playback(self) -> None:
        self.timeline.toggle_play()

    def rewind(self, duration: float | None = None) -> None:
        self.timeline.rewind(duration)

    def seek(self, target_time: float) -> None:
        self.timeline.seek(target_time)

    @staticmethod
    def _orientation_for_view_direction(direction: np.ndarray):
        from scipy.spatial.transform import Rotation

        view_direction = _normalize_direction(direction)
        orientation, _ = Rotation.align_vectors([view_direction], [OUT])
        return orientation

    def _move_camera_to(
        self,
        point: np.ndarray,
        orientation=None,
        height: float | None = None,
        run_time: float = 1.0,
        animate: bool = True,
    ) -> None:
        point = np.asarray(point, dtype=float)
        if animate:
            frame_animation = self.frame.animate.move_to(point)
            if orientation is not None:
                frame_animation.set_orientation(orientation)
            if height is not None:
                frame_animation.set_height(height)
            self.play(frame_animation, run_time=run_time)
        else:
            self.frame.move_to(point)
            if orientation is not None:
                self.frame.set_orientation(orientation)
            if height is not None:
                self.frame.set_height(height)

    def camera_face(
        self,
        target: Mobject | np.ndarray,
        run_time: float = 1.0,
        animate: bool = True,
        direction: np.ndarray | None = None,
    ) -> None:
        """Center the camera on a mobject or point, optionally viewing from a direction.

        ``direction`` points from the target toward the camera. For example,
        ``UP`` views the target from above and ``OUT`` is the default front view.
        """
        point = target.get_center() if isinstance(target, Mobject) else np.array(target, dtype=float)
        orientation = None
        if direction is not None:
            orientation = self._orientation_for_view_direction(direction)
        self._move_camera_to(
            point,
            orientation=orientation,
            run_time=run_time,
            animate=animate,
        )

    def camera_follow(
        self,
        target: Mobject,
        distance: float | None = None,
        run_time: float = 1.0,
        animate: bool = True,
        direction: np.ndarray | None = None,
    ) -> CameraFollow:
        """Move the camera to a mobject and keep it centered on that mobject.

        The camera first moves to the target (over ``run_time`` seconds when
        ``animate`` is true), then follows it on every frame. The approach also
        tracks the target if it moves, so the camera never snaps onto it. Call
        ``stop()`` on the returned handle, or ``stop_camera_follow()``, to stop.

        ``distance`` is the distance from the target to the camera. When given,
        the zoom is set so the camera sits that far from the target. When None,
        the current zoom is kept. ``direction`` points from the target toward
        the camera, as in ``camera_face``; None keeps the current orientation.
        """
        if not isinstance(target, Mobject):
            raise TypeError("camera_follow target must be a Mobject")
        if run_time < 0 or not math.isfinite(run_time):
            raise ValueError("camera_follow run_time must be a non-negative finite number")
        height = None
        if distance is not None:
            distance = float(distance)
            if not math.isfinite(distance) or distance <= 0:
                raise ValueError("camera_follow distance must be a positive finite number")
            fovy = float(self.frame.get_field_of_view())
            height = 2.0 * distance * math.tan(0.5 * fovy)
        self.stop_camera_follow()
        orientation = None
        if direction is not None:
            orientation = self._orientation_for_view_direction(direction)
        start_frame = self.frame.copy()
        end_frame = self.frame.copy()
        if orientation is not None:
            end_frame.set_orientation(orientation)
        if height is not None:
            end_frame.set_height(height)
        start_center = start_frame.get_center()
        moving = bool(animate) and run_time > 0
        start_time = self.time if moving else -math.inf
        pose_finished = [False]

        # The updater is stateless with respect to timeline seeks: the approach
        # progress comes from the scene time, and the center follows the live
        # target, so it runs after background animations and never lags or snaps.
        def follow(frame):
            if moving:
                alpha = min(max((self.time - start_time) / run_time, 0.0), 1.0)
            else:
                alpha = 1.0
            alpha = smooth(alpha)
            if alpha < 1.0 or not pose_finished[0]:
                frame.interpolate(start_frame, end_frame, alpha)
                pose_finished[0] = alpha >= 1.0
            target_center = target.get_center()
            frame.move_to(start_center + (target_center - start_center) * alpha)

        handle = CameraFollow(self, target)
        handle._updater = follow
        self.frame.add_updater(follow)
        self._camera_follow_handle = handle
        if moving:
            # Advance the scene clock and record the segment like other camera moves.
            self.play(
                Animation(self.frame, run_time=run_time, name="CameraFollow"),
                run_time=run_time,
            )
        return handle

    def stop_camera_follow(self) -> Scene:
        """Stop the active camera follow, if there is one."""
        if self._camera_follow_handle is not None:
            self._camera_follow_handle.stop()
        return self

    def camera_keyframe(
        self,
        time: float | None = None,
        theta: float | None = None,
        phi: float | None = None,
        gamma: float | None = None,
        center: np.ndarray | tuple[float, float, float] | None = None,
        height: float | None = None,
    ) -> Scene:
        """Set a camera pose at a scene time. The camera moves there smoothly.

        ``time`` is in seconds on the scene clock, and None means the current
        time. Angles are in degrees, as in ``frame.reorient``. Give only the
        parts you want this keyframe to hold: a part that is not given keeps
        the value of the keyframes around it.

        The pose is a function of the scene time, so a seek in the timeline
        shows the same camera as a render. The track also moves the camera
        while an animation plays. Do not move the frame by hand in the same
        stretch of time.
        """
        if time is None:
            time = self.time
        self.camera_keyframes.add(CameraKeyframe(
            time=float(time),
            theta=None if theta is None else float(theta),
            phi=None if phi is None else float(phi),
            gamma=None if gamma is None else float(gamma),
            center=None if center is None else np.array(center, dtype=float),
            height=None if height is None else float(height),
        ))
        return self

    def clear_camera_keyframes(self) -> Scene:
        """Drop the camera keyframe track and leave the camera where it is."""
        self.camera_keyframes.clear()
        return self

    def add_zone(
        self,
        name: str,
        direction: np.ndarray = RIGHT,
        spacing: float | None = None,
        move_camera: bool = True,
        run_time: float = 1.0,
        camera_direction: np.ndarray = OUT,
    ) -> Zone:
        """Create a named region beside the previous zone and return its group.

        Add objects with ``zone.add(...)`` to place them relative to this zone.
        ``zone.offset`` is also available for APIs that take an explicit offset.
        The camera views the zone from ``OUT`` by default.
        """
        if name in self.zones:
            raise ValueError(f"A zone named {name!r} already exists")
        direction = _normalize_direction(direction)
        if spacing is None:
            spacing = 0.8 * self.frame.get_width()
        previous = next(reversed(self.zones.values()), None)
        offset = (
            previous.offset + direction * float(spacing)
            if previous is not None else ORIGIN.copy()
        )
        zone = Zone(name, offset)
        zone._scene = self
        zone.view_height = self.frame.get_height()
        self.zones[name] = zone
        self.add(zone)
        if move_camera:
            self.go_to_zone(name, run_time=run_time, direction=camera_direction)
        return zone

    def go_to_zone(
        self,
        name: str,
        direction: np.ndarray = OUT,
        run_time: float = 1.0,
        animate: bool = True,
    ) -> None:
        """Move the camera to a zone from a viewing direction (``OUT`` by default)."""
        try:
            zone = self.zones[name]
        except KeyError:
            known = ", ".join(self.zones) or "none"
            raise KeyError(f"Unknown zone {name!r}. Known zones: {known}") from None
        if direction is None:
            direction = OUT
        orientation = self._orientation_for_view_direction(direction)
        self._move_camera_to(
            zone.get_zone_center(),
            orientation=orientation,
            height=zone.view_height,
            run_time=run_time,
            animate=animate,
        )

    def _find_subzone_by_name(self, name: str) -> Subzone:
        matches = []
        all_names = []

        def collect(zone: Zone) -> None:
            for subzone in zone.subzones.values():
                all_names.append(subzone.name)
                if subzone.name == name:
                    matches.append(subzone)
                collect(subzone)

        for zone in self.zones.values():
            collect(zone)
        if not matches:
            known = ", ".join(all_names) or "none"
            raise KeyError(f"Unknown subzone {name!r}. Known subzones: {known}")
        if len(matches) > 1:
            raise KeyError(
                f"Subzone name {name!r} is ambiguous. Pass the zone and subzone names."
            )
        return matches[0]

    def _resolve_subzone_target(
        self,
        *targets,
        zone: str | Zone | None = None,
        subzone: str | Subzone | None = None,
    ) -> Subzone:
        items = list(targets)
        if subzone is not None:
            if items:
                raise TypeError("Pass the subzone once")
            items.append(subzone)
        if zone is not None:
            if not items:
                raise TypeError("go_to_subzone() needs a subzone")
            items.insert(0, zone)
        if len(items) == 1:
            target = items[0]
            if isinstance(target, Subzone):
                return target
            if isinstance(target, str):
                return self._find_subzone_by_name(target)
            raise TypeError(f"Unsupported subzone target: {target!r}")
        if len(items) == 2:
            parent_ref, sub_ref = items
            if isinstance(parent_ref, Zone):
                parent = parent_ref
            elif isinstance(parent_ref, str):
                parent = self.zones.get(parent_ref)
                if parent is None:
                    parent = self._find_subzone_by_name(parent_ref)
            else:
                raise TypeError(f"Unsupported zone target: {parent_ref!r}")
            if isinstance(sub_ref, Subzone):
                return sub_ref
            if isinstance(sub_ref, str):
                try:
                    return parent.subzones[sub_ref]
                except KeyError:
                    known = ", ".join(parent.subzones) or "none"
                    raise KeyError(
                        f"Unknown subzone {sub_ref!r} in zone {parent.name!r}. "
                        f"Known subzones: {known}"
                    ) from None
            raise TypeError(f"Unsupported subzone target: {sub_ref!r}")
        raise TypeError("go_to_subzone() takes a subzone, or a zone and a subzone")

    def go_to_subzone(
        self,
        *targets,
        zone: str | Zone | None = None,
        subzone: str | Subzone | None = None,
        camera_direction: np.ndarray | None = None,
        direction: np.ndarray | None = None,
        run_time: float = 1.0,
        animate: bool = True,
    ) -> Subzone:
        """Move the camera closer to a subzone.

        Pass a subzone object or name, or a zone and a subzone. The camera views
        the subzone from ``OUT`` by default.
        """
        target = self._resolve_subzone_target(
            *targets,
            zone=zone,
            subzone=subzone,
        )
        view_direction = camera_direction if camera_direction is not None else direction
        if view_direction is None:
            view_direction = OUT
        orientation = self._orientation_for_view_direction(view_direction)
        height = target.view_height
        if height is None:
            if target.parent is not None and target.parent.view_height is not None:
                height = target.parent.view_height / target.scale
            else:
                height = self.frame.get_height() / target.scale
        self._move_camera_to(
            target.get_zone_center(),
            orientation=orientation,
            height=height,
            run_time=run_time,
            animate=animate,
        )
        return target

    def add_slide(
        self,
        zone: str | None = None,
        camera_direction: np.ndarray | None = None,
        run_time: float = 1.0,
        animate: bool = True,
        label: str | None = None,
        direction: np.ndarray | None = None,
    ):
        """Mark a new slide, then move the camera to ``zone`` when given.

        ``camera_direction`` points from the zone toward the camera, as in
        ``add_zone`` and ``camera_face``, and defaults to ``OUT``.
        ``direction`` is an alias for it.
        """
        view_direction = camera_direction if camera_direction is not None else direction
        slide = self.timeline.mark_slide(
            label=label if label is not None else (zone or ""),
            zone=zone,
        )
        if zone is not None:
            self.go_to_zone(
                zone,
                direction=view_direction,
                run_time=run_time,
                animate=animate,
            )
        return slide

    def next_slide(self, play: bool = True) -> bool:
        return self.timeline.next_slide(play=play)

    def previous_slide(self, play: bool = False) -> bool:
        return self.timeline.previous_slide(play=play)

    # Helpers for interactive development

    def get_state(self) -> SceneState:
        return SceneState(self)

    @affects_mobject_list
    def restore_state(self, scene_state: SceneState):
        scene_state.restore_scene(self)

    def save_state(self) -> None:
        state = self.get_state()
        if self.undo_stack and state.mobjects_match(self.undo_stack[-1]):
            return
        self.redo_stack = []
        self.undo_stack.append(state)
        if len(self.undo_stack) > self.max_num_saved_states:
            self.undo_stack.pop(0)

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.get_state())
            self.restore_state(self.undo_stack.pop())

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.get_state())
            self.restore_state(self.redo_stack.pop())

    @contextmanager
    def temp_skip(self):
        prev_status = self.skip_animations
        self.skip_animations = True
        try:
            yield
        finally:
            if not prev_status:
                self.stop_skipping()

    @contextmanager
    def temp_progress_bar(self):
        prev_progress = self.show_animation_progress
        self.show_animation_progress = True
        try:
            yield
        finally:
            self.show_animation_progress = prev_progress

    @contextmanager
    def temp_record(self):
        with self.camera.at_output_resolution():
            self.file_writer.begin_insert()
            try:
                yield
            finally:
                self.file_writer.end_insert()

    def temp_config_change(self, skip=False, record=False, progress_bar=False):
        stack = ExitStack()
        if skip:
            stack.enter_context(self.temp_skip())
        if record:
            stack.enter_context(self.temp_record())
        if progress_bar:
            stack.enter_context(self.temp_progress_bar())
        return stack

    def is_window_closing(self):
        return self.window and (self.window.is_closing or self.quit_interaction)

    # Event handling
    def set_floor_plane(self, plane: str = "xy"):
        if plane == "xy":
            self.frame.set_euler_axes("zxz")
        elif plane == "xz":
            self.frame.set_euler_axes("zxy")
        else:
            raise Exception("Only `xz` and `xy` are valid floor planes")

    def on_mouse_motion(
        self,
        point: Vect3,
        d_point: Vect3
    ) -> None:
        assert self.window is not None
        self.mouse_point.move_to(point)

        event_data = {"point": point, "d_point": d_point}
        propagate_event = EVENT_DISPATCHER.dispatch(EventType.MouseMotionEvent, **event_data)
        if propagate_event is not None and propagate_event is False:
            return

        frame = self.camera.get_preview_frame()
        # Handle perspective changes
        if self.window.is_key_pressed(ord(manim_config.key_bindings.pan_3d)):
            ff_d_point = frame.to_fixed_frame_point(d_point, relative=True)
            ff_d_point *= self.pan_sensitivity
            frame.increment_theta(-ff_d_point[0])
            frame.increment_phi(ff_d_point[1])
            self.camera.update_preview_view_offset(frame)
        # Handle frame movements
        elif self.window.is_key_pressed(ord(manim_config.key_bindings.pan)):
            frame.shift(-d_point)
            self.camera.update_preview_view_offset(frame)

    def on_mouse_drag(
        self,
        point: Vect3,
        d_point: Vect3,
        buttons: int,
        modifiers: int
    ) -> None:
        self.mouse_drag_point.move_to(point)
        frame = self.camera.get_preview_frame()
        if self.timeline.handle_mouse_drag(frame.to_fixed_frame_point(point)):
            return
        if self.drag_to_pan:
            frame.shift(-d_point)
            self.camera.update_preview_view_offset(frame)

        event_data = {"point": point, "d_point": d_point, "buttons": buttons, "modifiers": modifiers}
        propagate_event = EVENT_DISPATCHER.dispatch(EventType.MouseDragEvent, **event_data)
        if propagate_event is not None and propagate_event is False:
            return

    def on_mouse_press(
        self,
        point: Vect3,
        button: int,
        mods: int
    ) -> None:
        self.mouse_drag_point.move_to(point)
        if self.timeline.handle_mouse_press(
            self.camera.get_preview_frame().to_fixed_frame_point(point)
        ):
            return
        event_data = {"point": point, "button": button, "mods": mods}
        propagate_event = EVENT_DISPATCHER.dispatch(EventType.MousePressEvent, **event_data)
        if propagate_event is not None and propagate_event is False:
            return

    def on_mouse_release(
        self,
        point: Vect3,
        button: int,
        mods: int
    ) -> None:
        if self.timeline.handle_mouse_release():
            return
        event_data = {"point": point, "button": button, "mods": mods}
        propagate_event = EVENT_DISPATCHER.dispatch(EventType.MouseReleaseEvent, **event_data)
        if propagate_event is not None and propagate_event is False:
            return

    def on_mouse_scroll(
        self,
        point: Vect3,
        offset: Vect3,
        x_pixel_offset: float,
        y_pixel_offset: float
    ) -> None:
        event_data = {"point": point, "offset": offset}
        propagate_event = EVENT_DISPATCHER.dispatch(EventType.MouseScrollEvent, **event_data)
        if propagate_event is not None and propagate_event is False:
            return

        rel_offset = -y_pixel_offset / self.camera.get_pixel_height()
        if self.invert_zoom_scroll:
            rel_offset *= -1
        frame = self.camera.get_preview_frame()
        frame.scale(
            1 - self.scroll_sensitivity * rel_offset,
            about_point=point
        )
        self.camera.update_preview_view_offset(frame)

    def on_key_release(
        self,
        symbol: int,
        modifiers: int
    ) -> None:
        event_data = {"symbol": symbol, "modifiers": modifiers}
        propagate_event = EVENT_DISPATCHER.dispatch(EventType.KeyReleaseEvent, **event_data)
        if propagate_event is not None and propagate_event is False:
            return

    def on_key_press(
        self,
        symbol: int,
        modifiers: int
    ) -> None:
        try:
            char = chr(symbol)
        except OverflowError:
            log.warning("The value of the pressed key is too large.")
            return

        event_data = {"symbol": symbol, "modifiers": modifiers}
        propagate_event = EVENT_DISPATCHER.dispatch(EventType.KeyPressEvent, **event_data)
        if propagate_event is not None and propagate_event is False:
            return

        if symbol == Keys.F5 and not (modifiers & Mods.ANY):
            self._force_source_reload = True
        elif char == manim_config.key_bindings.reset:
            # Only the live view is reset. The camera frame belongs to the scene, and the
            # timeline records it every frame, so moving it here would be recorded and
            # would change what the scene plays back, see get_preview_frame.
            self.camera.reset_preview_view()
        elif char == "z" and (modifiers & Mods.CTRL_OR_CMD):
            self.undo()
        elif char == "z" and (modifiers & (Mods.CTRL_OR_CMD | Mods.SHIFT)):
            self.redo()
        # command + q
        elif char == manim_config.key_bindings.quit and (modifiers & Mods.CTRL_OR_CMD):
            self.quit_interaction = True
        # Space or right arrow
        elif char == " ":
            if self.presenter_mode and self.hold_on_wait:
                self.hold_on_wait = False
            elif not (modifiers & Mods.ANY):
                self.timeline.toggle_play()
        elif char == "p" and not (modifiers & Mods.ANY):
            self.timeline.toggle_play()
        elif (char == "0" or symbol == Keys.HOME) and not (modifiers & Mods.ANY):
            if self.slides_mode and self.timeline.slides:
                self.timeline.show_slide(0, play=False)
            else:
                self.timeline.rewind()
        elif symbol == Keys.END and not (modifiers & Mods.ANY):
            if self.slides_mode and self.timeline.slides:
                self.timeline.show_slide(len(self.timeline.slides) - 1, play=False)
            else:
                self.timeline.seek_to_end()
        elif char == "," and not (modifiers & Mods.ANY):
            self.timeline.step(-1)
        elif char == "." and not (modifiers & Mods.ANY):
            self.timeline.step(1)
        elif char == "[" and not (modifiers & Mods.ANY):
            if self.slides_mode and self.timeline.slides:
                self.timeline.previous_slide(play=False)
            else:
                self.timeline.previous_segment()
        elif char == "]" and not (modifiers & Mods.ANY):
            if self.slides_mode and self.timeline.slides:
                self.timeline.next_slide(play=True)
            else:
                self.timeline.next_segment()
        elif symbol == Keys.TAB and not (modifiers & Mods.ANY):
            self.timeline.toggle_overlay()
        elif symbol in (Keys.LEFT, Keys.RIGHT):
            if symbol == Keys.RIGHT and self.hold_on_wait:
                self.hold_on_wait = False
            elif not getattr(self, "selection", None) and not (modifiers & (Mods.CTRL_OR_CMD | Mods.ALT)):
                if self.slides_mode and self.timeline.slides:
                    if symbol == Keys.RIGHT:
                        self.timeline.next_slide(play=True)
                    else:
                        self.timeline.previous_slide(play=False)
                else:
                    step_sec = 0.25 if (modifiers & Mods.SHIFT) else 1.0
                    delta = step_sec if symbol == Keys.RIGHT else -step_sec
                    self.timeline.seek(self.timeline.current_time + delta)

    def on_resize(self, width: int, height: int) -> None:
        pass

    def on_show(self) -> None:
        pass

    def on_hide(self) -> None:
        pass

    def on_close(self) -> None:
        pass

    def focus(self) -> None:
        """
        Puts focus on the ManimGL window.
        """
        if not self.window:
            return
        self.window.focus()

    def set_background_color(self, background_color, background_opacity=1) -> None:
        self.camera.background_rgba = list(color_to_rgba(
            background_color, background_opacity
        ))


def _trim_submobjects_to_match(target: Mobject, source: Mobject) -> None:
    if len(target.submobjects) > len(source.submobjects):
        target.set_submobjects(target.submobjects[:len(source.submobjects)])
    elif len(target.submobjects) < len(source.submobjects):
        # Match the live object's shape first. Mobject.become() aligns both
        # sides, which would otherwise mutate the shared (immutable) snapshot.
        missing = source.submobjects[len(target.submobjects):]
        target.set_submobjects([
            *target.submobjects,
            *[submob.copy() for submob in missing],
        ])
    for sm_t, sm_s in zip(target.submobjects, source.submobjects):
        _trim_submobjects_to_match(sm_t, sm_s)


class SceneState():
    def __init__(
        self,
        scene: Scene,
        ignore: list[Mobject] | None = None,
        reference_state: SceneState | None = None,
    ):
        self.time = scene.time
        self.num_plays = scene.num_plays
        self.mobjects_to_copies = OrderedDict.fromkeys(scene.mobjects)
        if ignore:
            for mob in ignore:
                self.mobjects_to_copies.pop(mob, None)
        effect_states = []
        for effect in scene.camera.post_processing_effects:
            state = effect._timeline_state()
            if state is not None:
                effect_states.append((effect, state))
        self.effect_states = tuple(effect_states)

        if reference_state is not None:
            last_m2c = reference_state.mobjects_to_copies
        elif scene.undo_stack:
            last_m2c = scene.undo_stack[-1].mobjects_to_copies
        else:
            last_m2c = dict()
        for mob in self.mobjects_to_copies:
            # If it hasn't changed since the last state, just point to the
            # same copy as before
            if (
                mob in last_m2c
                and last_m2c[mob].looks_identical(mob)
                and [u.func for u in last_m2c[mob].updaters] == [u.func for u in mob.updaters]
            ):
                self.mobjects_to_copies[mob] = last_m2c[mob]
            else:
                self.mobjects_to_copies[mob] = mob.copy()

    def __eq__(self, state: SceneState):
        return all((
            self.time == state.time,
            self.num_plays == state.num_plays,
            self.mobjects_to_copies == state.mobjects_to_copies,
            self.effect_states == state.effect_states,
        ))

    def mobjects_match(self, state: SceneState):
        return self.mobjects_to_copies == state.mobjects_to_copies

    def n_changes(self, state: SceneState):
        m2c = state.mobjects_to_copies
        return sum(
            1 - int(mob in m2c and mob.looks_identical(m2c[mob]))
            for mob in self.mobjects_to_copies
        )

    def restore_scene(self, scene: Scene):
        scene.time = self.time
        scene.num_plays = self.num_plays
        restored = []
        for mob, mob_copy in self.mobjects_to_copies.items():
            # Snapshots are immutable timeline data. `become` copies the
            # snapshot's arrays and textures into the live mobject, so making
            # another full recursive copy here only doubles the work on every
            # playback frame and seek.
            _trim_submobjects_to_match(mob, mob_copy)
            mob.become(mob_copy, match_updaters=True)
            restored.append(mob)
        scene.mobjects = restored
        for effect, state in self.effect_states:
            effect._restore_timeline_state(state)


class EndScene(Exception):
    pass


class ThreeDScene(Scene):
    samples = 4
    default_frame_orientation = (-30, 70)
    always_depth_test = True

    def add(self, *mobjects: Mobject, set_depth_test: bool = True, perp_stroke: bool = True):
        for mob in mobjects:
            # Asked of each member of the family in turn, rather than of what holds them.
            # A group has a say of its own on being fixed in frame, which is nothing to do
            # with what it holds, and animations wrap what they are given in a fresh one,
            # so text fixed in frame would otherwise find itself depth tested for the
            # length of a FadeTransform, and vanish behind whatever it was written over.
            if set_depth_test and self.always_depth_test:
                for sm in mob.get_family():
                    if not sm.is_fixed_in_frame():
                        sm.apply_depth_test(recurse=False)
            if isinstance(mob, VMobject) and mob.has_stroke() and perp_stroke:
                mob.set_flat_stroke(False)
        super().add(*mobjects)
