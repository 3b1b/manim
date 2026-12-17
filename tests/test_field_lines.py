import os
import unittest
from unittest.mock import patch

import numpy as np

from phanimlib import _engine
from phanimlib.config import manim_config
from phanimlib.constants import RED
from phanimlib.mobject.coordinate_systems import CoordinateSystem
from phanimlib.mobject.vector_field import FieldLines
from phanimlib.mobject.vector_field import get_vectorized_rgb_gradient_function
from phanimlib.utils.color import color_to_rgba


class FlatCoordinateSystem(CoordinateSystem):
    """A 2D coordinate system with no axes, for fast checks."""

    def coords_to_point(self, *coords):
        x = np.asarray(coords[0], dtype=float)
        y = np.asarray(coords[1], dtype=float)
        if x.ndim == 0:
            return np.array([x, y, 0.0])
        return np.stack([x, y, np.zeros_like(x)], axis=-1)

    def point_to_coords(self, point):
        point = np.asarray(point, dtype=float)
        return (point[..., 0], point[..., 1])

    def get_axes(self):
        return None

    def get_all_ranges(self):
        return [self.x_range, self.y_range]


def make_system(x_range=(-3.0, 3.0, 1.0), y_range=(-3.0, 3.0, 1.0)):
    return FlatCoordinateSystem(x_range=x_range, y_range=y_range)


def rotation_field(coords):
    return np.stack([-coords[:, 1], coords[:, 0]], axis=-1)


def radial_field(coords):
    return coords


def zero_field(coords):
    return np.zeros_like(coords)


def visible_lines(lines):
    return [line for line in lines.lines if line.get_stroke_opacity() > 0]


def visible_arrows(lines):
    return [arrow for arrow in lines.arrows if arrow.get_fill_opacity() > 0]


def make_dipole(state, key="offset"):
    def dipole(coords):
        offset = state[key]
        x = coords[:, 0] - offset
        y = coords[:, 1]
        x2 = coords[:, 0] + offset
        r1 = np.hypot(x, y) ** 3 + 1e-6
        r2 = np.hypot(x2, y) ** 3 + 1e-6
        return np.stack([
            x / r1 - x2 / r2,
            y / r1 - y / r2,
        ], axis=-1)
    return dipole


dipole_args = dict(
    density=0.5,
    step_size=0.1,
    arrow_spacing=1.5,
    max_points_per_line=40,
)


class FieldLinesTests(unittest.TestCase):
    def test_curves_follow_a_rotation_field_on_circles(self):
        seeds = np.array([[1.0, 0.0], [0.0, 1.0], [-1.0, 0.0], [0.0, -1.0]])
        lines = FieldLines(
            rotation_field,
            make_system(x_range=(-3.0, 3.0, 1.0), y_range=(-3.0, 3.0, 1.0)),
            seeds=seeds,
            step_size=0.01,
            max_steps=200,
            arrow_spacing=None,
        )
        self.assertEqual(len(lines.paths), 4)
        for path, seed in zip(lines.paths, seeds):
            radii = np.linalg.norm(path[:, :2], axis=1)
            np.testing.assert_allclose(radii, np.linalg.norm(seed), atol=0.01)

    def test_radial_field_moves_away_from_the_seed(self):
        lines = FieldLines(
            radial_field,
            make_system(),
            seeds=np.array([[0.5, 0.0]]),
            step_size=0.02,
            max_steps=100,
            bidirectional=False,
        )
        path = lines.paths[0]
        np.testing.assert_allclose(path[0, :2], [0.5, 0.0], atol=1e-9)
        radii = np.linalg.norm(path[:, :2], axis=1)
        self.assertTrue(np.all(np.diff(radii) > 0))
        self.assertGreater(radii[-1], radii[0])

    def test_bidirectional_curve_holds_the_seed_inside(self):
        lines = FieldLines(
            rotation_field,
            make_system(),
            seeds=np.array([[2.0, 0.0]]),
            step_size=0.01,
            max_steps=40,
            bidirectional=True,
        )
        path = lines.paths[0]
        distances = np.linalg.norm(path[:, :2] - [2.0, 0.0], axis=1)
        closest = int(np.argmin(distances))
        self.assertLess(distances[closest], 1e-6)
        # The seed is not an endpoint: both directions were drawn
        self.assertGreater(closest, 0)
        self.assertLess(closest, len(path) - 1)

    def test_curves_stay_inside_the_coordinate_ranges(self):
        args = dict(
            step_size=0.02,
            max_steps=400,
            bidirectional=True,
        )
        lines = FieldLines(radial_field, make_system(), seeds=np.array([[0.2, 0.1]]), **args)
        path = lines.paths[0]
        self.assertTrue(np.all(np.abs(path[:, :2]) <= 3.0 + 1e-6))

        lines = FieldLines(rotation_field, make_system(), seeds=np.array([[0.2, 0.1]]), **args)
        for path in lines.paths:
            self.assertTrue(np.all(np.abs(path[:, :2]) <= 3.0 + 1e-6))

    def test_zero_field_draws_nothing(self):
        lines = FieldLines(
            zero_field,
            make_system(),
            seeds=np.array([[1.0, 1.0], [0.0, 0.0]]),
            step_size=0.05,
            max_steps=10,
        )
        self.assertEqual(len(lines.paths), 0)
        # One fixed slot per seed exists, but every slot is hidden.
        self.assertEqual(len(lines.lines), 2)
        self.assertEqual(len(visible_lines(lines)), 0)

    def test_same_seeds_give_the_same_paths(self):
        args = dict(step_size=0.05, max_steps=40, seeds=np.array([[1.0, 0.5]]))
        first = FieldLines(rotation_field, make_system(), **args)
        second = FieldLines(rotation_field, make_system(), **args)
        np.testing.assert_allclose(first.paths[0], second.paths[0])

    def test_max_length_stops_a_long_curve(self):
        lines = FieldLines(
            rotation_field,
            make_system(),
            seeds=np.array([[2.0, 0.0]]),
            step_size=0.01,
            max_steps=1000,
            max_length=0.5,
            bidirectional=True,
        )
        path = lines.paths[0]
        lengths = np.linalg.norm(np.diff(path, axis=0), axis=1)
        # max_length is a budget for each direction
        self.assertLessEqual(lengths.sum(), 2 * 0.5 + 1e-9)

    def test_seed_filter_keeps_a_subset(self):
        lines = FieldLines(
            rotation_field,
            make_system(),
            density=1.0,
            seed_filter=lambda coords: coords[:, 0] > 0,
            step_size=0.05,
            max_steps=5,
        )
        self.assertTrue(len(lines.seed_coords) > 0)
        self.assertTrue(np.all(lines.seed_coords[:, 0] > 0))

    def test_arrow_spacing_adds_direction_arrows(self):
        lines = FieldLines(
            rotation_field,
            make_system(),
            seeds=np.array([[1.0, 0.0]]),
            step_size=0.02,
            max_steps=50,
            arrow_spacing=0.5,
        )
        self.assertGreater(len(lines.arrows), 0)

    def test_drawn_lines_cover_every_path(self):
        lines = FieldLines(
            rotation_field,
            make_system(),
            density=1.0,
            step_size=0.05,
            max_steps=20,
        )
        self.assertEqual(len(visible_lines(lines)), len(lines.paths))
        self.assertGreater(len(lines.paths), 0)

    def test_quality_option_resolves_auto_from_the_scene(self):
        seeds = np.array([[1.0, 0.0]])
        age = dict(seeds=seeds, step_size=0.05, max_steps=10)

        with patch.object(manim_config.run, "current_scene", None, create=True):
            self.assertEqual(FieldLines(rotation_field, make_system(), **age).quality, "accurate")

        class FakeWriter:
            def __init__(self, write_to_movie):
                self.write_to_movie = write_to_movie

        class FakeScene:
            def __init__(self, window, write_to_movie):
                self.window = window
                self.file_writer = FakeWriter(write_to_movie)

        with patch.object(manim_config.run, "current_scene", FakeScene(object(), False), create=True):
            self.assertEqual(FieldLines(rotation_field, make_system(), **age).quality, "fast")
        with patch.object(manim_config.run, "current_scene", FakeScene(object(), True), create=True):
            self.assertEqual(FieldLines(rotation_field, make_system(), **age).quality, "accurate")
        with patch.object(manim_config.run, "current_scene", FakeScene(None, False), create=True):
            self.assertEqual(FieldLines(rotation_field, make_system(), **age).quality, "accurate")

        self.assertEqual(FieldLines(rotation_field, make_system(), quality="fast", **age).quality, "fast")
        self.assertEqual(FieldLines(rotation_field, make_system(), quality="accurate", **age).quality, "accurate")
        with self.assertRaises(ValueError):
            FieldLines(rotation_field, make_system(), quality="turbo", **age)

    def test_fast_mode_follows_a_smooth_field_and_stays_in_ranges(self):
        seeds = np.array([[1.0, 0.0], [0.0, 1.0], [-1.0, 0.0], [0.0, -1.0]])
        lines = FieldLines(
            rotation_field,
            make_system(),
            seeds=seeds,
            step_size=0.02,
            max_steps=100,
            quality="fast",
        )
        self.assertEqual(len(lines.paths), 4)
        for path in lines.paths:
            radii = np.linalg.norm(path[:, :2], axis=1)
            np.testing.assert_allclose(radii, 1.0, atol=0.01)
            self.assertTrue(np.all(np.abs(path[:, :2]) <= 3.0 + 1e-6))

    def test_fast_mode_keeps_the_length_budget(self):
        lines = FieldLines(
            rotation_field,
            make_system(),
            seeds=np.array([[1.0, 0.0]]),
            quality="fast",
            bidirectional=True,
            step_size=0.02,
            max_steps=10,
        )
        total = np.linalg.norm(np.diff(lines.paths[0], axis=0), axis=1).sum()
        self.assertLessEqual(total, 2 * 0.02 * 10 + 1e-9)

        capped = FieldLines(
            rotation_field,
            make_system(),
            seeds=np.array([[1.0, 0.0]]),
            quality="fast",
            bidirectional=True,
            step_size=0.02,
            max_steps=1000,
            max_length=0.3,
        )
        total = np.linalg.norm(np.diff(capped.paths[0], axis=0), axis=1).sum()
        self.assertLessEqual(total, 2 * 0.3 + 1e-9)

    def test_fast_mode_stops_at_sharp_turns_and_the_step_limit(self):
        sharp = FieldLines(
            rotation_field,
            make_system(),
            seeds=np.array([[0.02, 0.0]]),
            step_size=0.05,
            max_steps=100,
            quality="fast",
            bidirectional=False,
        )
        # One step would turn far more than 40 degrees, so only the seed remains.
        self.assertEqual(len(sharp.paths[0]), 1)

        angle = np.radians(120.0)
        c, s = np.cos(angle), np.sin(angle)

        def spiral(coords):
            x, y = coords[:, 0], coords[:, 1]
            return np.stack([c * x - s * y, s * x + c * y], axis=-1)

        spiral_lines = FieldLines(
            spiral,
            make_system(),
            seeds=np.array([[0.5, 0.0]]),
            step_size=0.05,
            max_steps=100,
            quality="fast",
            bidirectional=False,
        )
        path = spiral_lines.paths[0]
        self.assertGreater(len(path), 1)
        self.assertLess(len(path), 100)
        arc = np.linalg.norm(np.diff(path, axis=0), axis=1).sum()
        self.assertLess(arc, 0.05 * 100)
        self.assertGreater(np.linalg.norm(path[-1, :2]), 0.02)

    def test_direct_arrow_fill_colors(self):
        gradient_lines = FieldLines(
            rotation_field,
            make_system(),
            seeds=np.array([[1.0, 0.0]]),
            step_size=0.02,
            max_steps=50,
            arrow_spacing=0.5,
            color_by_magnitude=True,
            magnitude_range=(0.0, 4.0),
        )
        arrows = gradient_lines.arrows.submobjects
        self.assertGreater(len(arrows), 0)
        centers = np.array([arrow.get_center() for arrow in arrows])
        magnitudes = gradient_lines.field_speeds(centers)
        expected = get_vectorized_rgb_gradient_function(
            *gradient_lines.magnitude_range, gradient_lines.color_map,
        )(magnitudes)
        for arrow, rgb in zip(arrows, expected):
            rgba = arrow.uniforms["fill_rgba"]
            np.testing.assert_allclose(rgba[:3], rgb, atol=1e-3)
            np.testing.assert_allclose(rgba, arrow.uniforms["fill_rgba_end"])
            self.assertEqual(float(rgba[3]), 1.0)

        fixed_lines = FieldLines(
            rotation_field,
            make_system(),
            seeds=np.array([[1.0, 0.0]]),
            step_size=0.02,
            max_steps=50,
            arrow_spacing=0.5,
            arrow_color=RED,
        )
        expected_fixed = color_to_rgba(RED, 1.0)
        for arrow in fixed_lines.arrows.submobjects:
            np.testing.assert_allclose(arrow.uniforms["fill_rgba"], expected_fixed, atol=1e-6)
            np.testing.assert_allclose(arrow.uniforms["fill_rgba_end"], expected_fixed, atol=1e-6)

    def assert_matches_fresh(self, lines, fresh):
        self.assertEqual(len(lines.paths), len(fresh.paths))
        for path, fresh_path in zip(lines.paths, fresh.paths):
            np.testing.assert_allclose(path, fresh_path, atol=1e-6)
        for values, fresh_values in zip(lines.magnitudes, fresh.magnitudes):
            np.testing.assert_allclose(values, fresh_values, atol=1e-6)
        self.assertEqual(len(lines.lines), len(fresh.lines))
        for line, fresh_line in zip(lines.lines, fresh.lines):
            for key in ("point", "stroke_rgba", "stroke_width"):
                np.testing.assert_allclose(
                    line.data[key], fresh_line.data[key], atol=1e-5,
                )
            np.testing.assert_array_equal(
                line.data["subpath_range"], fresh_line.data["subpath_range"],
            )
        active = visible_arrows(lines)
        fresh_active = visible_arrows(fresh)
        self.assertEqual(len(active), len(fresh_active))
        for arrow, fresh_arrow in zip(active, fresh_active):
            np.testing.assert_allclose(arrow.data["point"], fresh_arrow.data["point"], atol=1e-5)
            np.testing.assert_allclose(
                arrow.uniforms["fill_rgba"], fresh_arrow.uniforms["fill_rgba"], atol=1e-5,
            )
            np.testing.assert_allclose(
                arrow.uniforms["fill_rgba_end"], fresh_arrow.uniforms["fill_rgba_end"], atol=1e-5,
            )
        for extra in lines.arrows.submobjects[len(active):]:
            self.assertEqual(extra.get_fill_opacity(), 0.0)

    def test_refresh_matches_a_fresh_build(self):
        state = {"offset": 1.5}
        field = make_dipole(state)
        args = dict(
            dipole_args,
            stroke_width=1.5,
            color_by_magnitude=True,
            taper_stroke_width=True,
        )
        system = make_system(x_range=(-6.0, 6.0, 1.0), y_range=(-4.0, 4.0, 1.0))
        lines = FieldLines(field, system, **args)
        for offset in (0.5, 4.0, 1.5, 3.0):
            state["offset"] = offset
            lines.refresh()
            fresh = FieldLines(field, system, **args)
            self.assert_matches_fresh(lines, fresh)

    def test_refresh_reuses_slots_and_hides_extra_arrows(self):
        state = {"offset": 1.5}
        field = make_dipole(state)
        system = make_system(x_range=(-6.0, 6.0, 1.0), y_range=(-4.0, 4.0, 1.0))
        lines = FieldLines(field, system, **dipole_args)
        line_ids = [id(line) for line in lines.lines.submobjects]

        state["offset"] = 4.0
        lines.refresh()
        pool_size = len(lines.arrows.submobjects)
        self.assertEqual(len(visible_arrows(lines)), 131)
        arrow_ids = [id(arrow) for arrow in lines.arrows.submobjects]

        state["offset"] = 0.5
        lines.refresh()
        self.assertEqual([id(line) for line in lines.lines.submobjects], line_ids)
        self.assertEqual([id(arrow) for arrow in lines.arrows.submobjects], arrow_ids)
        self.assertEqual(len(lines.arrows.submobjects), pool_size)
        self.assertEqual(len(visible_arrows(lines)), 88)
        hidden = lines.arrows.submobjects[len(visible_arrows(lines)):]
        self.assertTrue(all(arrow.get_fill_opacity() == 0.0 for arrow in hidden))
        hidden_versions = [(arrow.data.version, arrow.uniforms.version) for arrow in hidden]

        lines.refresh()
        self.assertEqual(
            [(arrow.data.version, arrow.uniforms.version) for arrow in hidden],
            hidden_versions,
        )

        state["offset"] = 1.5
        lines.refresh()
        self.assertEqual([id(arrow) for arrow in lines.arrows.submobjects], arrow_ids)
        self.assertEqual(len(visible_arrows(lines)), 116)

    def test_inactive_slots_padding_taper_and_arrow_spacing_none(self):
        factor = {"value": 1.0}

        def split_field(coords):
            out = coords * factor["value"]
            out = out.copy()
            out[coords[:, 0] < 0] = 0.0
            return out

        lines = FieldLines(
            split_field,
            make_system(),
            seeds=np.array([[-1.0, 0.0], [1.0, 0.0]]),
            step_size=0.1,
            max_steps=3,
            bidirectional=True,
            max_points_per_line=10,
            color_by_magnitude=False,
            taper_stroke_width=True,
            arrow_spacing=None,
        )
        self.assertEqual(len(lines.lines), 2)
        self.assertEqual(len(lines.paths), 1)
        self.assertEqual(len(visible_lines(lines)), 1)
        self.assertEqual(len(lines.arrows.submobjects), 0)

        hidden = lines.lines[0]
        visible = lines.lines[1]
        expected_count = 2 * 10 - 1
        np.testing.assert_allclose(
            hidden.data["point"], np.tile([-1.0, 0.0, 0.0], (expected_count, 1)),
        )
        self.assertEqual(hidden.get_stroke_opacity(), 0.0)
        hidden_version = hidden.data.version

        self.assertEqual(len(visible.data), expected_count)
        # Three steps each way give seven anchors and thirteen drawn points.
        real_len = 13
        np.testing.assert_allclose(
            visible.data["point"][real_len:],
            np.tile(visible.data["point"][real_len - 1], (expected_count - real_len, 1)),
        )
        widths = visible.data["stroke_width"][:, 0]
        self.assertTrue(np.all(widths[real_len:] == 0.0))
        self.assertGreater(widths[1:real_len - 1].max(), 0.0)

        factor["value"] = 2.0
        lines.refresh()
        self.assertEqual(hidden.data.version, hidden_version)
        self.assertEqual(lines.arrows.submobjects, [])
        self.assertIsNone(lines._arrow_template)

    def test_refresh_rebuilds_when_fixed_options_change(self):
        state = {"offset": 1.5}
        field = make_dipole(state)
        system = make_system(x_range=(-6.0, 6.0, 1.0), y_range=(-4.0, 4.0, 1.0))
        lines = FieldLines(field, system, **dipole_args)
        self.assertGreater(len(lines.arrows.submobjects), 0)

        lines.arrow_spacing = None
        lines.stroke_width = 3.0
        lines.refresh()
        self.assertIsNone(lines._arrow_template)
        self.assertEqual(len(lines.arrows.submobjects), 0)
        visible = visible_lines(lines)
        self.assertGreater(len(visible), 0)
        for line in visible:
            np.testing.assert_allclose(line.data["stroke_width"][:, 0], 3.0)

    def make_engine_lines(self, engine, func, **kwargs):
        with patch.dict(os.environ, {"PHANIM_ENGINE": engine}, clear=False):
            return FieldLines(func, make_system(**kwargs.pop("system_kwargs", {})), **kwargs)

    def test_rust_and_python_engines_match(self):
        if not _engine.extension_available():
            self.skipTest("Rust extension is not available")
        state = {"offset": 1.5}
        args = dict(
            dipole_args,
            stroke_width=1.5,
            color_by_magnitude=True,
            taper_stroke_width=True,
        )
        system_kwargs = dict(x_range=(-6.0, 6.0, 1.0), y_range=(-4.0, 4.0, 1.0))
        for quality in ("accurate", "fast"):
            with self.subTest(quality=quality):
                python_lines = self.make_engine_lines(
                    "python",
                    make_dipole(state),
                    system_kwargs=system_kwargs,
                    quality=quality,
                    **args,
                )
                rust_lines = self.make_engine_lines(
                    "rust",
                    make_dipole(state),
                    system_kwargs=system_kwargs,
                    quality=quality,
                    **args,
                )
                self.assertIsNotNone(rust_lines._lowered_field)
                self.assert_matches_fresh(rust_lines, python_lines)
                for offset in (0.5, 4.0, 1.5):
                    state["offset"] = offset
                    python_lines.refresh()
                    rust_lines.refresh()
                    self.assert_matches_fresh(rust_lines, python_lines)

    def test_rust_callback_fallback_matches_python(self):
        if not _engine.extension_available():
            self.skipTest("Rust extension is not available")

        def loop_field(coords):
            values = coords.copy()
            for index in range(len(coords)):
                values[index] = values[index] * 0.5
            return values

        seeds = np.array([[1.0, 0.0], [-1.0, 0.5]])
        with patch.dict(os.environ, {"PHANIM_ENGINE": "python"}, clear=False):
            python_lines = FieldLines(
                loop_field, make_system(), seeds=seeds, step_size=0.05, max_steps=20,
            )
        with patch.dict(os.environ, {"PHANIM_ENGINE": "rust"}, clear=False):
            rust_lines = FieldLines(
                loop_field, make_system(), seeds=seeds, step_size=0.05, max_steps=20,
            )
        self.assertIsNone(rust_lines._lowered_field)
        self.assert_matches_fresh(rust_lines, python_lines)

    def test_refresh_survives_timeline_seek(self):
        from phanimlib.mobject.value_tracker import ValueTracker
        from phanimlib.scene.scene import Scene

        offset = ValueTracker(1.5)

        def dipole(coords):
            return make_dipole({"offset": offset.get_value()})(coords)

        system = make_system(x_range=(-6.0, 6.0, 1.0), y_range=(-4.0, 4.0, 1.0))
        scene = Scene(
            record_timeline=True,
            file_writer_config={"write_to_movie": False, "quiet": True},
        )
        lines = FieldLines(dipole, system, **dipole_args)
        lines.add_updater(lambda mob: mob.refresh())
        scene.add(lines, offset)

        scene.timeline.begin_recording()
        scene.increment_time(1.0)
        offset.set_value(0.5)
        scene.update_mobjects(0)
        scene.timeline.record_frame()
        scene.increment_time(1.0)
        offset.set_value(4.0)
        scene.update_mobjects(0)
        scene.timeline.record_frame()
        scene.timeline.finish_recording()

        for time_value in (1.0, 2.0, 0.0):
            scene.seek(time_value)
            expected_offset = 0.5 if time_value == 1.0 else 4.0 if time_value == 2.0 else 1.5
            self.assertAlmostEqual(float(offset.get_value()), expected_offset)
            fresh = FieldLines(dipole, system, **dipole_args)
            self.assert_matches_fresh(lines, fresh)


if __name__ == "__main__":
    unittest.main()
