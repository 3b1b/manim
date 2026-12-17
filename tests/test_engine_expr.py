import math
import unittest

import numpy as np

from phanimlib import _phanim
from phanimlib._engine.expr import UnsupportedExpression, lower_function, try_lower_function
from phanimlib.mobject.value_tracker import ValueTracker


def rotation_field(coords):
    return np.stack([-coords[:, 1], coords[:, 0]], axis=-1)


def make_state_dipole(state):
    def dipole(coords):
        offset = state["offset"]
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


def make_tracker_dipole_generator():
    def make_dipole(tracker):
        def dipole(coords):
            offset = tracker.get_value()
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

    return make_dipole


def gyroid_field(x, y, z):
    return (
        np.sin(x) * np.cos(y)
        + np.sin(y) * np.cos(z)
        + np.sin(z) * np.cos(x)
    )


def math_field(coords):
    x = coords[:, 0]
    y = coords[:, 1]
    return np.stack([
        np.sin(x) + np.sqrt(np.abs(y)) - np.exp(x * 0.1),
        np.arctan2(y, x) + np.floor(x) + np.ceil(y) + math.radians(90.0),
    ], axis=-1)


def boolean_field(coords):
    x = coords[:, 0]
    y = coords[:, 1]
    positive = x > 0
    return np.stack([
        np.where(positive, x, -x),
        np.where(x < -0.5, y, np.where(x > 0.5, y, 0.0)),
    ], axis=-1)


def clip_field(coords):
    x = coords[:, 0]
    y = coords[:, 1]
    return np.stack([
        np.clip(x, -1.0, 1.0),
        np.minimum(np.maximum(y, -2.0), 2.0),
    ], axis=-1)


def scalar_grid(x, y, z):
    return 2.5


def unsupported_loop(coords):
    total = coords.copy()
    for index in range(len(coords)):
        total[index] = total[index] * 2.0
    return total


def unsupported_copy(coords):
    out = coords.copy()
    out[coords[:, 0] < 0] = 0.0
    return out


class ExpressionLoweringTests(unittest.TestCase):
    def make_coords(self):
        rng = np.random.default_rng(7)
        return rng.uniform(-2.0, 2.0, size=(32, 2))

    def compiled_values(self, program, coords):
        bindings = program.evaluate_bindings()
        out = program.program.eval_vector_field(coords, bindings)
        return out.reshape(coords.shape)

    def test_rotation_field_compiles_and_matches(self):
        coords = self.make_coords()
        program = lower_function(rotation_field)
        np.testing.assert_allclose(
            self.compiled_values(program, coords),
            rotation_field(coords),
            atol=1e-12,
        )

    def test_dipole_with_dynamic_dict_binding(self):
        state = {"offset": 1.5}
        func = make_state_dipole(state)
        program = lower_function(func)
        coords = self.make_coords()
        np.testing.assert_allclose(
            self.compiled_values(program, coords),
            func(coords),
            atol=1e-12,
        )
        self.assertEqual(len(program.binding_thunks), 1)
        state["offset"] = 0.3
        np.testing.assert_allclose(
            self.compiled_values(program, coords),
            func(coords),
            atol=1e-12,
        )

    def test_dipole_with_value_tracker_get_value(self):
        tracker = ValueTracker(1.5)
        func = make_tracker_dipole_generator()(tracker)
        program = lower_function(func)
        coords = self.make_coords()
        np.testing.assert_allclose(
            self.compiled_values(program, coords),
            func(coords),
            atol=1e-12,
        )
        tracker.set_value(0.25)
        np.testing.assert_allclose(
            self.compiled_values(program, coords),
            func(coords),
            atol=1e-12,
        )

    def test_math_boolean_and_clip_expressions(self):
        coords = self.make_coords()
        for func in (math_field, boolean_field, clip_field):
            with self.subTest(func=func.__name__):
                program = lower_function(func)
                np.testing.assert_allclose(
                    self.compiled_values(program, coords),
                    func(coords),
                    atol=1e-12,
                )

    def test_gyroid_grid_compiles(self):
        program = lower_function(gyroid_field, expected_arity=3)
        xs = np.linspace(-np.pi, np.pi, 7)
        ys = np.linspace(-2.0, 2.0, 5)
        zs = np.linspace(-1.0, 1.0, 4)
        X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
        out = program.program.eval_grid(xs, ys, zs, program.evaluate_bindings())
        np.testing.assert_allclose(out, gyroid_field(X, Y, Z).ravel(), atol=1e-12)

    def test_scalar_grid_broadcasts(self):
        program = lower_function(scalar_grid, expected_arity=3)
        xs = np.array([0.0, 1.0])
        ys = np.array([0.0, 2.0])
        zs = np.array([0.0, 3.0])
        out = program.program.eval_grid(xs, ys, zs, [])
        np.testing.assert_allclose(out, np.full(8, 2.5))

    def test_unsupported_functions_fall_back(self):
        self.assertIsNone(try_lower_function(unsupported_loop, expected_arity=1))
        self.assertIsNone(try_lower_function(unsupported_copy, expected_arity=1))
        with self.assertRaises(UnsupportedExpression):
            lower_function(unsupported_loop)
        self.assertIsNone(try_lower_function(rotation_field, expected_arity=2))

    def test_malformed_ir_raises_value_error(self):
        with self.assertRaises(ValueError):
            _phanim.ExprProgram("{")
        program = _phanim.ExprProgram(
            '{"params":["x"],"locals":[],"result":{"op":"missing"}}'
        )
        with self.assertRaises(ValueError):
            program.eval_vector_field(np.zeros((2, 1)), [])

    def test_arity_mismatch_raises_value_error(self):
        program = lower_function(gyroid_field, expected_arity=3)
        with self.assertRaises(ValueError):
            program.program.eval_vector_field(np.zeros((2, 3)), [])


if __name__ == "__main__":
    unittest.main()
