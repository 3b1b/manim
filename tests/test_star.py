import unittest

import numpy as np

from phanimlib.mobject.three_dimensions import Sphere, Star
from phanimlib.renderer.shader_source import get_shader_code
from phanimlib.scene.scene import Scene


class _StarOverlapScene(Scene):
    def construct(self):
        star = Star(resolution=(11, 6))
        self.star = star
        self.add(star)
        self.play_bg(
            star.animate.set_temperature(9000.0),
            run_time=1.0,
        )
        self.play(
            star.animate.set_forced_color("#00ff00").set_granulation(0.9),
            run_time=1.0,
        )


class StarTests(unittest.TestCase):
    def test_star_is_sphere_with_procedural_shader(self):
        star = Star(radius=2.0, resolution=(21, 11))
        self.assertIsInstance(star, Sphere)
        self.assertEqual(star.shader_file, "star.wgsl")
        self.assertEqual(star.get_resolution(), (21, 11))
        self.assertEqual(star.get_num_points(), 21 * 11)
        self.assertAlmostEqual(float(star.uniforms["temperature"]), 5778.0)
        self.assertAlmostEqual(float(star.uniforms["use_forced_color"]), 0.0)
        self.assertAlmostEqual(float(star.uniforms["granulation"]), 0.6)

    def test_star_setters_update_uniforms(self):
        star = Star(resolution=(21, 11))
        self.assertIs(star.set_temperature(8000.0), star)
        self.assertAlmostEqual(float(star.uniforms["temperature"]), 8000.0)

        self.assertIs(star.set_forced_color("#00ff00"), star)
        np.testing.assert_allclose(star.uniforms["forced_color"], [0.0, 1.0, 0.0], atol=1e-5)
        self.assertAlmostEqual(float(star.uniforms["use_forced_color"]), 1.0)

        star.clear_forced_color()
        self.assertIsNone(star.forced_color)
        self.assertAlmostEqual(float(star.uniforms["use_forced_color"]), 0.0)

        star.set_granulation(0.8)
        star.set_activity(0.5)
        star.set_rotation_speed(-0.1)
        star.set_glow(0.7)
        star.set_seed(3.0)
        self.assertAlmostEqual(float(star.uniforms["granulation"]), 0.8)
        self.assertAlmostEqual(float(star.uniforms["activity"]), 0.5)
        self.assertAlmostEqual(float(star.uniforms["rotation_speed"]), -0.1)
        self.assertAlmostEqual(float(star.uniforms["glow"]), 0.7)
        self.assertAlmostEqual(float(star.uniforms["seed"]), 3.0)

        forced = Star(forced_color=(0.2, 0.9, 0.3), resolution=(21, 11))
        np.testing.assert_allclose(forced.uniforms["forced_color"], [0.2, 0.9, 0.3])
        self.assertAlmostEqual(float(forced.uniforms["use_forced_color"]), 1.0)

    def test_star_rejects_invalid_parameters(self):
        with self.assertRaises(ValueError):
            Star(temperature=0.0)
        with self.assertRaises(ValueError):
            Star(temperature=float("nan"))
        with self.assertRaises(ValueError):
            Star(granulation=float("inf"))
        star = Star(resolution=(21, 11))
        with self.assertRaises(ValueError):
            star.set_temperature(-5.0)

    def test_star_animations_compose_without_clobbering(self):
        star = Star(resolution=(21, 11))
        temp_anim = star.animate.set_temperature(9000.0).build()
        temp_anim.begin()
        color_anim = star.animate.set_forced_color("#00ff00").set_granulation(0.9).build()
        color_anim.begin()
        temp_anim.interpolate(0.5)
        color_anim.interpolate(0.5)
        temp_anim.interpolate(0.8)
        self.assertAlmostEqual(
            float(star.uniforms["temperature"]),
            5778.0 + (9000.0 - 5778.0) * temp_anim.rate_func(0.8),
            places=2,
        )
        np.testing.assert_allclose(star.uniforms["forced_color"], [0.5, 1.0, 0.5], atol=1e-5)
        self.assertAlmostEqual(float(star.uniforms["use_forced_color"]), 0.5)
        self.assertAlmostEqual(
            float(star.uniforms["granulation"]),
            0.6 + 0.3 * color_anim.rate_func(0.5),
            places=5,
        )

    def test_star_play_bg_temperature_and_foreground_color(self):
        scene = _StarOverlapScene(
            camera_config={"fps": 10},
            file_writer_config={"write_to_movie": False, "quiet": True},
        )
        scene.setup()
        scene.timeline.begin_recording()
        scene.construct()
        scene.timeline.finish_recording()
        scene.seek(1.0)
        self.assertAlmostEqual(float(scene.star.uniforms["temperature"]), 9000.0, places=2)
        np.testing.assert_allclose(scene.star.uniforms["forced_color"], [0.0, 1.0, 0.0], atol=1e-5)
        self.assertAlmostEqual(float(scene.star.uniforms["granulation"]), 0.9, places=5)

    def test_star_shader_source_assembles(self):
        star = Star(resolution=(21, 11))
        code = get_shader_code(
            star.shader_file,
            star.data.dtype,
            star.uniforms.dtype,
        )
        self.assertIsNotNone(code)
        self.assertIn("temperature: f32", code)
        self.assertIn("fn star_blackbody", code)
        self.assertIn("fn star_local_direction", code)
        self.assertIn("fn fs_main", code)


if __name__ == "__main__":
    unittest.main()
