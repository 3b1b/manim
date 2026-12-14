import unittest

import numpy as np

from phanimlib.mobject.coordinate_systems import CoordinateSystem
from phanimlib.mobject.vector_field import FieldLines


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
        self.assertEqual(len(lines.lines), 0)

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
        self.assertEqual(len(lines.lines), len(lines.paths))
        self.assertGreater(len(lines.paths), 0)


if __name__ == "__main__":
    unittest.main()
