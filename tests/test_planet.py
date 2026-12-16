import unittest

import numpy as np

from phanimlib.mobject.three_dimensions import Planet, Sphere
from phanimlib.renderer.shader_source import get_shader_code
from phanimlib.scene.scene import Scene


class _PlanetOverlapScene(Scene):
    def construct(self):
        planet = Planet(resolution=(11, 6))
        self.planet = planet
        self.add(planet)
        self.play_bg(
            planet.animate.set_seed(2.0),
            run_time=2.0,
        )
        self.play(
            planet.animate.set_colors(ocean_color="#ff0000").set_cloud_amount(0.75),
            run_time=1.0,
        )


class PlanetTests(unittest.TestCase):
    def test_planet_is_sphere_with_procedural_shader(self):
        planet = Planet(radius=2.0, resolution=(21, 11))
        self.assertIsInstance(planet, Sphere)
        self.assertEqual(planet.shader_file, "planet.wgsl")
        self.assertEqual(planet.get_resolution(), (21, 11))
        self.assertEqual(planet.get_num_points(), 21 * 11)
        np.testing.assert_allclose(
            planet.uniforms["sun_direction"],
            np.array([1.0, 0.6, 0.8]) / np.linalg.norm([1.0, 0.6, 0.8]),
        )
        self.assertAlmostEqual(planet.uniforms["cloud_amount"], 0.45)
        self.assertAlmostEqual(planet.uniforms["sea_level"], 0.52)

    def test_planet_setters_update_uniforms(self):
        planet = Planet(resolution=(21, 11))
        self.assertIs(planet.set_sun_direction((0.0, 0.0, 2.0)), planet)
        np.testing.assert_allclose(planet.uniforms["sun_direction"], [0.0, 0.0, 1.0])

        planet.set_ocean_color((0.1, 0.2, 0.3))
        np.testing.assert_allclose(planet.uniforms["ocean_color"], [0.1, 0.2, 0.3])
        planet.set_land_color("#ff0000")
        np.testing.assert_allclose(planet.uniforms["land_color"], [1.0, 0.0, 0.0])

        planet.set_cloud_amount(0.8)
        planet.set_cloud_speed(-0.1)
        planet.set_atmosphere(0.6)
        planet.set_night_lights(0.9)
        planet.set_sea_level(0.4)
        planet.set_seed(3.0)
        self.assertAlmostEqual(planet.uniforms["cloud_amount"], 0.8)
        self.assertAlmostEqual(planet.uniforms["cloud_speed"], -0.1)
        self.assertAlmostEqual(planet.uniforms["atmosphere"], 0.6)
        self.assertAlmostEqual(planet.uniforms["night_lights"], 0.9)
        self.assertAlmostEqual(planet.uniforms["sea_level"], 0.4)
        self.assertAlmostEqual(planet.uniforms["seed"], 3.0)

        planet.set_colors(ice_color=(0.9, 0.9, 1.0), cloud_color=(1.0, 1.0, 1.0))
        np.testing.assert_allclose(planet.uniforms["ice_color"], [0.9, 0.9, 1.0])
        np.testing.assert_allclose(planet.uniforms["cloud_color"], [1.0, 1.0, 1.0])

    def test_planet_rejects_invalid_parameters(self):
        with self.assertRaises(ValueError):
            Planet(sun_direction=(0.0, 0.0, 0.0))
        with self.assertRaises(ValueError):
            Planet(cloud_amount=float("nan"))
        planet = Planet(resolution=(21, 11))
        with self.assertRaises(ValueError):
            planet.set_sun_direction((0.0, 0.0, 0.0))

    def test_planet_animations_compose_without_clobbering(self):
        # A background seed animation and a foreground color animation must
        # each change only their own uniforms while running together.
        planet = Planet(resolution=(21, 11))
        seed_anim = planet.animate.set_seed(2.0).build()
        seed_anim.begin()
        color_anim = planet.animate.set_colors(
            ocean_color="#ff0000",
        ).set_cloud_amount(0.75).build()
        color_anim.begin()
        seed_anim.interpolate(0.5)
        color_anim.interpolate(0.5)
        seed_anim.interpolate(0.8)
        self.assertAlmostEqual(
            float(planet.uniforms["seed"]),
            2.0 * seed_anim.rate_func(0.8),
            places=5,
        )
        np.testing.assert_allclose(
            planet.uniforms["ocean_color"],
            [0.5 + 0.5 * planet.ocean_color[0], 0.5 * planet.ocean_color[1], 0.5 * planet.ocean_color[2]],
            atol=1e-5,
        )
        self.assertAlmostEqual(
            float(planet.uniforms["cloud_amount"]),
            0.45 + 0.5 * (0.75 - 0.45),
            places=5,
        )
        np.testing.assert_allclose(
            planet.uniforms["land_color"],
            planet.land_color,
            atol=1e-5,
        )

    def test_planet_play_bg_seed_and_foreground_colors(self):
        scene = _PlanetOverlapScene(
            camera_config={"fps": 10},
            file_writer_config={"write_to_movie": False, "quiet": True},
        )
        scene.setup()
        scene.timeline.begin_recording()
        scene.construct()
        scene.timeline.finish_recording()
        scene.seek(1.0)
        np.testing.assert_allclose(
            scene.planet.uniforms["ocean_color"], [1.0, 0.0, 0.0], atol=1e-5,
        )
        self.assertAlmostEqual(float(scene.planet.uniforms["cloud_amount"]), 0.75, places=5)
        self.assertAlmostEqual(float(scene.planet.uniforms["seed"]), 1.0, places=4)

    def test_planet_shader_source_assembles(self):
        planet = Planet(resolution=(21, 11))
        code = get_shader_code(
            planet.shader_file,
            planet.data.dtype,
            planet.uniforms.dtype,
        )
        self.assertIsNotNone(code)
        self.assertIn("sun_direction: vec3f", code)
        self.assertIn("fn planet_local_direction", code)
        self.assertIn("fn fs_main", code)


if __name__ == "__main__":
    unittest.main()
