import colorsys
import math
import os
import threading
import unittest
from unittest.mock import patch

import numpy as np
from colour import hex2rgb, rgb2hex
from scipy.spatial.transform import Rotation

from phanimlib import _engine, _phanim
from phanimlib.renderer.shader_source import data_layout_code, resample_colors
from phanimlib.renderer.uniform_block import (
    uniform_block_code,
    uniform_block_dtype,
)
from phanimlib.utils import bezier, color, space_ops
from phanimlib._engine import layout as engine_layout


def _env(engine):
    return patch.dict(os.environ, {"PHANIM_ENGINE": engine}, clear=False)


class CoreSpaceMathTests(unittest.TestCase):
    def test_norm_normalize_dist_and_cross(self):
        rng = np.random.default_rng(1234)
        for _ in range(25):
            a = rng.normal(size=int(rng.integers(1, 7)))
            b = rng.normal(size=a.shape)
            self.assertAlmostEqual(
                _phanim.space_norm(a), float(np.linalg.norm(a)), places=12
            )
            self.assertAlmostEqual(
                space_ops.get_norm(a), float(np.linalg.norm(a)), places=12
            )
            self.assertTrue(
                np.allclose(space_ops.normalize(a), a / np.linalg.norm(a), atol=1e-12)
            )
            if np.linalg.norm(a) > 1e-12:
                self.assertTrue(
                    np.allclose(_phanim.space_normalize(a), a / np.linalg.norm(a), atol=1e-12)
                )
            else:
                self.assertTrue(
                    np.allclose(_phanim.space_normalize(a, b), b, atol=1e-12)
                )
                self.assertTrue(
                    np.allclose(_phanim.space_normalize(a), np.zeros_like(a))
                )
            self.assertAlmostEqual(
                _phanim.space_get_dist(a, b),
                float(np.linalg.norm(b - a)),
                places=12,
            )
            self.assertTrue(
                np.allclose(_phanim.space_normalize(np.zeros_like(a), b), b)
            )

        v1 = rng.normal(size=3)
        v2 = rng.normal(size=3)
        self.assertTrue(np.allclose(_phanim.space_cross(v1, v2), np.cross(v1, v2), atol=1e-12))
        self.assertTrue(np.allclose(space_ops.cross(v1, v2), np.cross(v1, v2), atol=1e-12))
        batch_a = rng.normal(size=(6, 3))
        batch_b = rng.normal(size=(6, 3))
        self.assertTrue(np.allclose(_phanim.space_cross_batch(batch_a, batch_b).reshape(batch_a.shape), np.cross(batch_a, batch_b), atol=1e-12))
        with _env("rust"):
            self.assertTrue(np.allclose(space_ops.cross(batch_a, batch_b), np.cross(batch_a, batch_b), atol=1e-12))
            with _env("python"):
                self.assertTrue(np.allclose(space_ops.cross(batch_a, batch_b), np.cross(batch_a, batch_b), atol=1e-12))
        c2a = rng.normal(size=(5, 2))
        c2b = rng.normal(size=(5, 2))
        expected2 = c2a[:, 0] * c2b[:, 1] - c2a[:, 1] * c2b[:, 0]
        self.assertTrue(np.allclose(_phanim.space_cross2d_batch(c2a, c2b), expected2, atol=1e-12))

    def test_quaternions_and_rotations_match_scipy(self):
        rng = np.random.default_rng(99)
        for _ in range(25):
            q1 = rng.normal(size=4)
            q2 = rng.normal(size=4)
            q1 /= np.linalg.norm(q1)
            q2 /= np.linalg.norm(q2)
            x1, y1, z1, w1 = q1
            x2, y2, z2, w2 = q2
            expected_mult = np.array([
                w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                w1 * y2 + y1 * w2 + z1 * x2 - x1 * z2,
                w1 * z2 + z1 * w2 + x1 * y2 - y1 * x2,
                w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
            ])
            self.assertTrue(
                np.allclose(_phanim.space_quaternion_mult(np.array([q1, q2])), expected_mult, atol=1e-12)
            )
            angle = float(rng.uniform(-math.pi, math.pi))
            axis = rng.normal(size=3)
            expected_q = Rotation.from_rotvec(angle * axis / np.linalg.norm(axis)).as_quat()
            self.assertTrue(
                np.allclose(_phanim.space_quaternion_from_angle_axis(angle, axis), expected_q, atol=1e-12)
            )
            expected_matrix = Rotation.from_quat(q1).as_matrix()
            self.assertTrue(
                np.allclose(_phanim.space_rotation_matrix_from_quat(q1).reshape((3, 3)), expected_matrix, atol=1e-12)
            )
            rotvec = Rotation.from_quat(q1).as_rotvec()
            angle2 = float(np.linalg.norm(rotvec))
            axis2 = rotvec / angle2 if angle2 > 0 else np.full(3, np.nan)
            got_angle, got_axis = _phanim.space_angle_axis_from_quaternion(q1)
            self.assertAlmostEqual(got_angle, angle2, places=12)
            if angle2 > 0:
                self.assertTrue(np.allclose(got_axis, axis2, atol=1e-12))
            else:
                self.assertTrue(np.isnan(got_axis).all())
            self.assertTrue(
                np.allclose(_phanim.space_quaternion_conjugate(q1), [-q1[0], -q1[1], -q1[2], q1[3]])
            )
            vectors = rng.normal(size=(5, 3))
            rotated = _phanim.space_rotate_vectors(vectors, angle, axis).reshape(vectors.shape)
            expected_rot = vectors @ Rotation.from_rotvec(angle * axis / np.linalg.norm(axis)).as_matrix().T
            self.assertTrue(np.allclose(rotated, expected_rot, atol=1e-12))
            vectors2 = rng.normal(size=(4, 2))
            rotated2 = _phanim.space_rotate_vectors(vectors2, angle, axis).reshape(vectors2.shape)
            c, s = math.cos(angle), math.sin(angle)
            expected2 = np.column_stack([
                vectors2[:, 0] * c - vectors2[:, 1] * s,
                vectors2[:, 0] * s + vectors2[:, 1] * c,
            ])
            self.assertTrue(np.allclose(rotated2, expected2, atol=1e-12))
            self.assertTrue(
                np.allclose(
                    _phanim.space_rotation_matrix_from_angle_axis(angle, axis).reshape((3, 3)),
                    Rotation.from_rotvec(angle * axis / np.linalg.norm(axis)).as_matrix(),
                    atol=1e-12,
                )
            )

        with _env("rust"):
            angle = 0.7
            axis = np.array([0.3, -0.4, 0.5])
            self.assertTrue(
                np.allclose(
                    space_ops.rotation_matrix(angle, axis),
                    Rotation.from_rotvec(angle * axis / np.linalg.norm(axis)).as_matrix(),
                    atol=1e-12,
                )
            )
            self.assertTrue(
                np.allclose(
                    space_ops.rotate_vector([1.0, 2.0, 3.0], angle, axis),
                    np.dot([1.0, 2.0, 3.0], Rotation.from_rotvec(angle * axis / np.linalg.norm(axis)).as_matrix().T),
                    atol=1e-12,
                )
            )
            q = np.array([0.1, 0.2, 0.3, 0.9])
            self.assertTrue(
                np.allclose(
                    space_ops.rotation_matrix_transpose_from_quaternion(q),
                    Rotation.from_quat(q).as_matrix(),
                    atol=1e-12,
                )
            )
            self.assertTrue(
                np.allclose(
                    space_ops.rotation_matrix_from_quaternion(q),
                    Rotation.from_quat(q).as_matrix().T,
                    atol=1e-12,
                )
            )
            v1 = np.array([0.2, 0.7, -0.3])
            v2 = np.array([-0.5, 0.1, 0.8])
            with _env("python"):
                expected_rot_between = space_ops.rotation_between_vectors(v1, v2)
            self.assertTrue(
                np.allclose(space_ops.rotation_between_vectors(v1, v2), expected_rot_between, atol=1e-12)
            )

    def test_angle_projection_normal_and_lines(self):
        rng = np.random.default_rng(7)
        with _env("rust"):
            for _ in range(15):
                v1 = rng.normal(size=3)
                v2 = rng.normal(size=3)
                p = rng.normal(size=3)
                self.assertAlmostEqual(space_ops.angle_of_vector(v1[:2]), math.atan2(v1[1], v1[0]), places=12)
                with _env("python"):
                    expected_angle = space_ops.angle_between_vectors(v1, v2)
                    expected_project = space_ops.project_along_vector(p, v2)
                    expected_normal = space_ops.get_unit_normal(v1, v2, 1e-6)
                self.assertAlmostEqual(space_ops.angle_between_vectors(v1, v2), expected_angle, places=12)
                self.assertTrue(np.allclose(space_ops.project_along_vector(p, v2), expected_project, atol=1e-12))
                self.assertTrue(np.allclose(space_ops.get_unit_normal(v1, v2, 1e-6), expected_normal, atol=1e-12))
                self.assertAlmostEqual(space_ops.get_norm(v1), float(np.linalg.norm(v1)), places=12)
                self.assertAlmostEqual(space_ops.get_dist(v1, v2), float(np.linalg.norm(v2 - v1)), places=12)
            arr = rng.normal(size=(4, 3))
            expected_norm = arr / np.where(
                np.sqrt((arr * arr).sum(1))[:, None] == 0, 1, np.sqrt((arr * arr).sum(1))[:, None]
            )
            self.assertTrue(np.allclose(space_ops.normalize_along_axis(arr, 1), expected_norm, atol=1e-12))
            self.assertTrue(np.allclose(_phanim.space_normalize_along_axis_rows(arr).reshape(arr.shape), expected_norm, atol=1e-12))
            pts = rng.normal(size=(6, 3))
            expected_len = float(np.sqrt((np.diff(pts, axis=0) ** 2).sum(1)).sum())
            self.assertAlmostEqual(space_ops.poly_line_length(pts), expected_len, places=12)

            line1 = np.array([[0.0, 0.0, 0.0], [2.0, 2.0, 0.0]])
            line2 = np.array([[0.0, 2.0, 0.0], [2.0, 0.0, 0.0]])
            expected_inter = space_ops.line_intersection(line1, line2)
            self.assertTrue(np.allclose(expected_inter, [1.0, 1.0, 0.0], atol=1e-12))
            self.assertTrue(np.allclose(_phanim.space_line_intersection(line1, line2), [1.0, 1.0, 0.0]))
            self.assertTrue(
                np.allclose(
                    _phanim.space_find_intersection(
                        np.array([0.0, 0.0]), np.array([1.0, 0.0]),
                        np.array([1.0, -1.0]), np.array([0.0, 1.0]), 1e-5,
                    ),
                    [1.0, 0.0],
                    atol=1e-12,
                )
            )
            p0 = np.array([0.0, 0.0, 0.0])
            v0 = np.array([1.0, 0.0, 0.0])
            p1 = np.array([1.0, -1.0, 0.0])
            v1 = np.array([0.0, 1.0, 0.0])
            self.assertTrue(
                np.allclose(
                    _phanim.space_find_intersection(p0, v0, p1, v1, 1e-5),
                    [1.0, 0.0, 0.0],
                    atol=1e-12,
                )
            )
            a = np.array([0.0, 0.0])
            b = np.array([2.0, 0.0])
            p = np.array([1.0, 1.5])
            self.assertTrue(
                np.allclose(_phanim.space_closest_point_on_line(a, b, p), [1.0, 0.0], atol=1e-12)
            )
            self.assertTrue(
                np.allclose(space_ops.get_closest_point_on_line(a, b, p), [1.0, 0.0], atol=1e-12)
            )
            path = np.array([[0.0, 1.0], [1.0, 1.0], [1.0, -1.0]])
            self.assertTrue(
                space_ops.line_intersects_path(np.array([0.0, 0.0]), np.array([2.0, 0.0]), path)
            )
            self.assertFalse(
                space_ops.line_intersects_path(np.array([0.0, 3.0]), np.array([2.0, 3.0]), path)
            )

    def test_boxes_are_disjoint_matches_python_including_flat_boxes(self):
        rng = np.random.default_rng(432)
        cases = [
            (np.array([[0.0, 0.0], [1.0, 0.0]], dtype=float), np.array([[1.0, 1.0], [2.0, 1.0]], dtype=float)),
            (np.array([[0.0, 0.0], [0.5, 0.0]], dtype=float), np.array([[1.0, 0.0], [1.5, 1.0]], dtype=float)),
            (np.array([[0.0, 0.0, 0.0], [0.2, 0.2, 0.0]], dtype=float), np.array([[1.0, 1.0, 0.0], [1.2, 1.2, 0.0]], dtype=float)),
            (np.array([[0.0, 0.0], [0.5, 0.5]], dtype=float), np.array([[1.0, 1.0], [1.5, 1.5]], dtype=float)),
        ]
        for _ in range(15):
            n = int(rng.integers(2, 8))
            mins = rng.normal(size=(n, 3))
            sizes = rng.uniform(0.0, 1.5, size=(n, 3))
            maxs = mins + sizes
            cases.append((mins, maxs))
        for mins, maxs in cases:
            with _env("python"):
                expected = space_ops.boxes_are_disjoint(mins, maxs)
            with _env("rust"):
                actual = space_ops.boxes_are_disjoint(mins, maxs)
            self.assertEqual(actual, expected)
            self.assertEqual(bool(_phanim.space_boxes_are_disjoint(mins, maxs)), expected)


class CoreBezierTests(unittest.TestCase):
    def test_interpolate_mid_inverse_parity(self):
        rng = np.random.default_rng(11)
        for _ in range(10):
            start = rng.normal(size=(4, 3))
            end = rng.normal(size=(4, 3))
            alpha = float(rng.uniform(-0.5, 1.5))
            expected = (1 - alpha) * start + alpha * end
            self.assertTrue(np.allclose(bezier.interpolate(start, end, alpha), expected, atol=1e-12))
            self.assertTrue(np.allclose(_phanim.bezier_interpolate_flat(start.ravel(), end.ravel(), alpha), expected.ravel(), atol=1e-12))
            alphas = rng.uniform(-0.5, 1.5, size=start.shape)
            expected = (1 - alphas) * start + alphas * end
            self.assertTrue(np.allclose(bezier.interpolate(start, end, alphas), expected, atol=1e-12))
            expected_mid = (start + end) / 2.0
            self.assertTrue(np.allclose(bezier.mid(start, end), expected_mid, atol=1e-12))
            self.assertTrue(np.allclose(bezier.inverse_interpolate(start, end + 1.0, end), np.true_divide(end - start, (end + 1.0) - start), atol=1e-12))
            with _env("rust"):
                scalar_inverse = bezier.inverse_interpolate(-2.0, 3.0, start)
            self.assertTrue(np.allclose(scalar_inverse, (start + 2.0) / 5.0, atol=1e-12))

    def test_bezier_eval_partial_and_handles(self):
        rng = np.random.default_rng(12)
        for dim in (2, 3):
            for rows in (2, 3, 5):
                points = rng.normal(size=(rows, dim))
                n = rows - 1
                t = float(rng.uniform(-0.2, 1.2))
                expected = sum(
                    ((1 - t) ** (n - k)) * (t ** k) * math.comb(n, k) * points[k]
                    for k in range(rows)
                )
                self.assertTrue(np.allclose(_phanim.bezier_eval_flat(points, t), expected, atol=1e-12))
                self.assertTrue(np.allclose(bezier.bezier(points)(t), expected, atol=1e-12))
                a = float(rng.uniform(0.0, 0.6))
                b = float(rng.uniform(a + 0.01, 1.0))
                with _env("python"):
                    expected_partial = np.array(bezier.partial_bezier_points(points, a, b))
                got_partial = _phanim.bezier_partial(points, a, b).reshape(rows, dim)
                self.assertTrue(np.allclose(got_partial, expected_partial, atol=1e-12))
                self.assertTrue(np.allclose(np.array(bezier.partial_bezier_points(points, a, b)), expected_partial, atol=1e-12))
                self.assertTrue(np.allclose(np.array(bezier.partial_bezier_points([row for row in points], a, b)), expected_partial, atol=1e-12))

            points = rng.normal(size=(3, dim))
            a = float(rng.uniform(0.0, 0.7))
            b = float(rng.uniform(a + 0.01, 1.0))
            with _env("python"):
                expected_q = np.array(bezier.partial_quadratic_bezier_points(points, a, b))
            got_q = _phanim.bezier_partial_quadratic(points, a, b).reshape(3, dim)
            self.assertTrue(np.allclose(got_q, expected_q, atol=1e-12))
            self.assertTrue(np.allclose(np.array(bezier.partial_quadratic_bezier_points(points, a, b)), expected_q, atol=1e-12))
            self.assertTrue(np.allclose(np.array(bezier.partial_quadratic_bezier_points([row for row in points], a, b)), expected_q, atol=1e-12))

        arc = bezier.quadratic_bezier_points_for_arc(1.7, 6)
        self.assertEqual(arc.shape, (13, 3))
        angle = 1.7
        n = 6
        theta = angle / n
        angles = np.linspace(0, angle, 2 * n + 1)
        expected_arc = np.column_stack([np.cos(angles), np.sin(angles), np.zeros(2 * n + 1)])
        expected_arc[1::2, :2] /= np.cos(theta / 2)
        self.assertTrue(np.allclose(arc, expected_arc, atol=1e-12))
        self.assertTrue(np.allclose(_phanim.bezier_arc(angle, n).reshape(13, 3), expected_arc, atol=1e-12))

        for _ in range(4):
            handles_points = rng.normal(size=(6, 2))
            with _env("python"):
                expected_handles = bezier.approx_smooth_quadratic_bezier_handles(handles_points)
            got_handles = bezier.approx_smooth_quadratic_bezier_handles(handles_points)
            self.assertTrue(np.allclose(got_handles, expected_handles, atol=1e-12))
            self.assertTrue(np.allclose(_phanim.bezier_approx_handles(handles_points).reshape(5, 2), expected_handles, atol=1e-12))


class CoreColorTests(unittest.TestCase):
    def test_hex_rgb_round_trip_and_errors(self):
        for text in ("#abc", "#ABC", "#123456", "#a1B2c3", "#000000", "#ffffff"):
            expected = np.array(hex2rgb(text))
            self.assertTrue(np.allclose(color.hex_to_rgb(text), expected, atol=1e-15))
            self.assertTrue(np.allclose(_phanim.color_hex_to_rgb(text), expected, atol=1e-15))
        for text in ("123456", "#12", "#1234", "#12345678", "#zzzzzz"):
            with self.subTest(text=text):
                with _env("python"):
                    with self.assertRaises(ValueError) as expected_ctx:
                        color.hex_to_rgb(text)
                with _env("rust"):
                    with self.assertRaises(ValueError) as actual_ctx:
                        color.hex_to_rgb(text)
                self.assertEqual(str(actual_ctx.exception), str(expected_ctx.exception))
        rng = np.random.default_rng(5)
        samples = list(rng.uniform(0.0, 1.0, size=(20, 3))) + [
            np.array([0.0, 0.5, 1.0]),
            np.array([1.0, 0.0, 0.0]),
            np.array([0.5, 0.5, 0.5]),
        ]
        for rgb in samples:
            expected = rgb2hex(tuple(rgb), force_long=True).upper()
            self.assertEqual(color.rgb_to_hex(rgb), expected)
            self.assertEqual(_phanim.color_rgb_to_hex(np.asarray(rgb)), expected)
            hsv = _phanim.color_rgb_to_hsv(np.asarray(rgb))
            self.assertTrue(np.allclose(hsv, colorsys.rgb_to_hsv(*rgb), atol=1e-12))
            self.assertTrue(np.allclose(_phanim.color_hsv_to_rgb(hsv), rgb, atol=1e-12))
        for hue in (0.0, 0.17, 0.5, 0.83, 1.0):
            hsv = np.array([hue, 0.64, 0.81])
            self.assertTrue(
                np.allclose(_phanim.color_hsv_to_rgb(hsv), colorsys.hsv_to_rgb(*hsv), atol=1e-12)
            )

    def test_resample_and_colormap_lookup(self):
        rng = np.random.default_rng(6)
        colors = rng.uniform(0.0, 1.0, size=(5, 3))
        count = 9
        expected = []
        last = len(colors) - 1
        for index in range(count):
            position = index * last / (count - 1)
            low = min(int(position), last)
            high = min(low + 1, last)
            weight = position - low
            expected.append(tuple(colors[low] + (colors[high] - colors[low]) * weight))
        expected = np.array(expected)
        self.assertTrue(np.allclose(np.asarray(resample_colors(colors, count)), expected, atol=1e-12))
        with _env("python"):
            self.assertTrue(np.allclose(np.asarray(resample_colors(colors, count)), expected, atol=1e-12))
        self.assertTrue(np.allclose(_phanim.color_resample(colors, count).reshape(count, 3), expected, atol=1e-12))

        hexes = ["#ff0000", "#00ff00", "#0000ff", "#ffffff"]
        rgbas = np.array([
            [1.0, 0.0, 0.0, 1.0],
            [0.0, 1.0, 0.0, 1.0],
            [0.0, 0.0, 1.0, 1.0],
            [1.0, 1.0, 1.0, 1.0],
        ])
        values = np.array([-0.5, 0.0, 0.1, 0.33, 0.99, 1.0, 2.0])
        function = color.get_colormap_from_colors(hexes)
        with _env("rust"):
            mapped = function(values)
        with _env("python"):
            expected_lookup = function(values)
        self.assertTrue(np.allclose(mapped, expected_lookup, atol=1e-12))
        clipped = np.clip(values, 0.0, 1.0)
        scaled = clipped * (len(rgbas) - 1)
        indices = scaled.astype(int)
        next_indices = np.clip(indices + 1, 0, len(rgbas) - 1)
        fraction = (scaled % 1)[:, None]
        expected_manual = rgbas[indices] * (1 - fraction) + rgbas[next_indices] * fraction
        self.assertTrue(np.allclose(_phanim.color_lookup(rgbas, values).reshape(len(values), 4), expected_manual, atol=1e-12))


class CoreLayoutAndBridgeTests(unittest.TestCase):
    def test_layout_descriptor_and_codes(self):
        dtypes = [
            uniform_block_dtype(("is_fixed_in_frame", 1), ("shading", 3), ("style_params", 4)),
            uniform_block_dtype(("is_fixed_in_frame", 1), ("colors", 4, 9), ("style_params_extra", 4, 3)),
        ]
        for dtype in dtypes:
            descriptor = engine_layout.describe_layout(dtype)
            self.assertEqual(descriptor["record_size"], dtype.itemsize)
            self.assertEqual([field["name"] for field in descriptor["fields"]], list(dtype.names))
            for field in descriptor["fields"]:
                self.assertEqual(field["offset"], dtype.fields[field["name"]][1])
                self.assertEqual(field["size"], dtype.fields[field["name"]][0].itemsize)
                self.assertEqual(field["kind"], "f32")
            data_code, uniform_code = engine_layout.layout_codes(dtype)
            self.assertEqual(data_code, engine_layout._python_data_layout_code(descriptor))
            self.assertEqual(uniform_code, engine_layout._python_uniform_block_code(descriptor))
            self.assertEqual(data_layout_code(dtype), data_code)
            self.assertEqual(uniform_block_code(dtype), uniform_code)
            with _env("python"):
                self.assertEqual(data_layout_code(dtype), data_code)
                self.assertEqual(uniform_block_code(dtype), uniform_code)
            with self.assertRaises(ValueError):
                _phanim.layout_validate('{"record_size": 8, "fields": [{"name": "a", "offset": 4, "size": 8, "shape": [2], "kind": "f32"}]}')
            with self.assertRaises(ValueError):
                _phanim.layout_validate('{"record_size": 8, "fields": [{"name": "a", "offset": 0, "size": 4, "shape": [1], "kind": "f32"}, {"name": "a", "offset": 4, "size": 4, "shape": [1], "kind": "f32"}]}')

    def test_array_round_trip_in_place_and_output(self):
        source = np.arange(12.0, dtype=np.float64)
        view = source[::2]
        self.assertAlmostEqual(_phanim.array_sum_squares(view), float(np.sum(view * view)), places=12)
        before_ptr = source.__array_interface__["data"][0]
        _phanim.array_add_inplace(source, 1.5)
        self.assertEqual(source.__array_interface__["data"][0], before_ptr)
        self.assertTrue(np.allclose(source, np.arange(12.0) + 1.5))
        generated = _phanim.array_linspace(-1.0, 2.0, 7)
        self.assertTrue(np.allclose(generated, np.linspace(-1.0, 2.0, 7), atol=1e-12))

    def test_error_mapping_and_panic_guard(self):
        with self.assertRaises(ValueError):
            _phanim.color_hex_to_rgb("not-a-color")
        with self.assertRaises(ValueError):
            _phanim.color_rgb_to_hex(np.array([2.0, 0.0, 0.0]))
        with self.assertRaises(RuntimeError):
            _phanim.space_line_intersection(
                np.array([[0.0, 0.0], [1.0, 1.0]]),
                np.array([[0.0, 1.0], [1.0, 2.0]]),
            )
        with self.assertRaises(ValueError):
            _phanim.space_cross(np.array([1.0, 2.0]), np.array([1.0, 2.0, 3.0]))
        with self.assertRaises(ValueError):
            _phanim.ExprProgram("{not json")
        with self.assertRaises(RuntimeError) as ctx:
            _phanim.test_panic()
        self.assertIn("internal Rust panic", str(ctx.exception))
        self.assertEqual(_phanim.ping(), "pong")

    def test_core_enabled_and_library_wrappers_under_both_engines(self):
        with _env("python"):
            self.assertFalse(_engine.core_enabled())
        with _env("rust"):
            self.assertTrue(_engine.core_enabled())
            self.assertTrue(np.allclose(space_ops.get_norm(np.array([3.0, 4.0])), 5.0))
            with _env("python"):
                self.assertFalse(_engine.core_enabled())
                self.assertTrue(np.allclose(space_ops.get_norm(np.array([3.0, 4.0])), 5.0))

    def test_gil_release_and_threaded_calls(self):
        stop = threading.Event()
        started = threading.Event()
        counter = {"value": 0}

        def worker():
            started.set()
            while not stop.is_set():
                counter["value"] += 1

        thread = threading.Thread(target=worker)
        thread.start()
        started.wait(timeout=2.0)
        result = _phanim.gil_check_spin(80_000_000)
        stop.set()
        thread.join(timeout=2.0)
        self.assertIsInstance(result, int)
        self.assertGreater(counter["value"], 0)

        errors = []

        def call_extension():
            try:
                for _ in range(100):
                    got = _phanim.space_rotate_vectors(
                        np.array([[1.0, 0.0, 0.0]]), math.pi / 2, np.array([0.0, 0.0, 1.0])
                    )
                    if not np.allclose(got, [0.0, 1.0, 0.0], atol=1e-12):
                        errors.append(got)
            except Exception as error:  # pragma: no cover - assertion reports it
                errors.append(error)

        threads = [threading.Thread(target=call_extension) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
