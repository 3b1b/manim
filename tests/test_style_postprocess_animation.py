import unittest

import numpy as np

from phanimlib.constants import WHITE
from phanimlib.mobject.geometry import Circle, Square
from phanimlib.mobject.style import (
    CartoonStyle,
    ColoredPencilStyle,
    DrawnStyle,
    ShaderStyle,
    WaterShader,
)
from phanimlib.mobject.value_tracker import ValueTracker
from phanimlib.renderer.postprocess import (
    Bloom,
    Posterize,
    ShaderPostProcessingEffect,
)


class StyleParameterTests(unittest.TestCase):
    def test_shader_style_params_update_every_applied_mobject(self):
        style = ShaderStyle(
            "color = vec4f(mob.style_params.rgb, color.a);",
            params=(0.1, 0.2, 0.3, 0.4),
        )
        first = Circle(fill_opacity=1)
        second = Square(fill_opacity=1)
        style.apply(first)
        style.apply(second)

        style.set_params((0.5, 0.6, 0.7, 0.8))

        np.testing.assert_allclose(first.uniforms["style_params"], [0.5, 0.6, 0.7, 0.8])
        np.testing.assert_allclose(second.uniforms["style_params"], [0.5, 0.6, 0.7, 0.8])
        self.assertEqual(style.get_params(), (0.5, 0.6, 0.7, 0.8))

        third = Circle(fill_opacity=1)
        style.apply(third)
        np.testing.assert_allclose(third.uniforms["style_params"], [0.5, 0.6, 0.7, 0.8])

    def test_water_shader_named_params_update_uniform(self):
        water = WaterShader(frequency=4.0, speed=1.2, foam=0.1)
        shape = Circle(fill_opacity=1)
        water.apply(shape)

        water.set_frequency(7.0)
        water.set_speed(2.5)
        water.set_foam(0.3)
        np.testing.assert_allclose(shape.uniforms["style_params"], [7.0, 2.5, 0.3, 0.0])

        water.set_params(frequency=3.0, foam=0.05)
        np.testing.assert_allclose(shape.uniforms["style_params"], [3.0, 2.5, 0.05, 0.0])
        self.assertEqual(water.frequency, 3.0)
        self.assertEqual(water.speed, 2.5)
        self.assertEqual(water.foam, 0.05)

    def test_cartoon_style_refresh_replaces_its_outline(self):
        style = CartoonStyle(color=WHITE, width=4)
        shape = Square(fill_opacity=1)
        style.apply(shape)
        self.assertEqual(len(shape.submobjects), 1)
        old_outline = shape.submobjects[0]
        old_width = old_outline.get_stroke_width()

        style.set_params(width=9)

        self.assertEqual(len(shape.submobjects), 1)
        new_outline = shape.submobjects[0]
        self.assertIsNot(new_outline, old_outline)
        self.assertGreater(new_outline.get_stroke_width(), old_width)

    def test_drawn_style_refresh_and_validation(self):
        style = DrawnStyle(roughness=0.01)
        shape = Square(fill_opacity=1)
        style.apply(shape)
        self.assertEqual(len(shape.submobjects), 1)
        old_contour = shape.submobjects[0]
        old_points = old_contour.get_points().copy()

        style.set_params(roughness=0.08, stroke_width=3.0)

        self.assertEqual(len(shape.submobjects), 1)
        new_contour = shape.submobjects[0]
        self.assertIsNot(new_contour, old_contour)
        self.assertEqual(new_contour.get_stroke_width(), 3.0)
        self.assertFalse(np.allclose(new_contour.get_points(), old_points))
        with self.assertRaises(ValueError):
            style.set_params(roughness=-0.1)

    def test_colored_pencil_refresh_replaces_hatching(self):
        style = ColoredPencilStyle(spacing=0.25)
        shape = Square(fill_opacity=1)
        style.apply(shape)
        self.assertEqual(len(shape.submobjects), 2)
        self.assertEqual(len(shape.submobjects[0].submobjects), 1)

        style.set_params(spacing=0.35, crosshatch=True)

        self.assertEqual(len(shape.submobjects), 2)
        self.assertEqual(len(shape.submobjects[0].submobjects), 2)
        with self.assertRaises(ValueError):
            style.set_params(spacing=0)
        with self.assertRaises(ValueError):
            style.set_params(base_fill_opacity=2)


class PostProcessingParameterTests(unittest.TestCase):
    def test_bloom_setters_and_params(self):
        bloom = Bloom(intensity=0.5, threshold=0.8, radius=2.0)
        self.assertIs(bloom.set_intensity(1.25), bloom)
        self.assertEqual(bloom.intensity, 1.25)
        bloom.set_threshold(2.0)
        self.assertAlmostEqual(bloom.threshold, 0.999)
        bloom.set_threshold(-1.0)
        self.assertEqual(bloom.threshold, 0.0)
        bloom.set_radius(0.0)
        self.assertEqual(bloom.radius, 0.1)

        bloom.set_params(intensity=0.7, radius=4.0)
        self.assertEqual(bloom.intensity, 0.7)
        self.assertEqual(bloom.radius, 4.0)
        self.assertEqual(bloom.get_params()["threshold"], bloom.threshold)

    def test_posterize_and_shader_params(self):
        posterize = Posterize(levels=4)
        posterize.set_levels(7)
        self.assertEqual(posterize.get_levels(), 7)
        np.testing.assert_allclose(posterize.params, [6.0, 0.0, 0.0, 0.0])
        with self.assertRaises(ValueError):
            posterize.set_levels(1)

        effect = ShaderPostProcessingEffect(
            "color = vec4f(color.rgb, color.a);",
            params=(1.0, 2.0, 3.0, 4.0),
        )
        effect.set_params((5.0, 6.0, 7.0, 8.0))
        self.assertEqual(effect.get_params(), (5.0, 6.0, 7.0, 8.0))

    def test_timeline_restores_style_and_effect_parameters(self):
        from phanimlib.scene.scene import Scene

        scene = Scene(
            record_timeline=True,
            file_writer_config={"write_to_movie": False, "quiet": True},
        )
        shape = Square(fill_opacity=1)
        style = ShaderStyle(
            "color = vec4f(color.rgb * mob.style_params.x, color.a);",
            params=(1.0, 0.0, 0.0, 0.0),
        )
        style.apply(shape)

        bloom = Bloom(intensity=0.0)
        posterize = Posterize(levels=2)
        scene.camera.post_processing_effects.extend([bloom, posterize])

        style_tracker = ValueTracker(1.0)
        level_tracker = ValueTracker(2.0)
        bloom_tracker = ValueTracker(0.0)
        style_tracker.add_updater(
            lambda tracker: style.set_params((tracker.get_value(), 0.0, 0.0, 0.0)),
        )
        level_tracker.add_updater(
            lambda tracker: posterize.set_levels(round(tracker.get_value())),
        )
        bloom_tracker.add_updater(
            lambda tracker: bloom.set_intensity(tracker.get_value()),
        )
        scene.add(shape, style_tracker, level_tracker, bloom_tracker)
        scene.update_mobjects(0)

        scene.timeline.begin_recording()
        scene.increment_time(1.0)
        style_tracker.set_value(3.0)
        level_tracker.set_value(6.0)
        bloom_tracker.set_value(1.0)
        scene.update_mobjects(0)
        scene.timeline.record_frame()
        scene.increment_time(1.0)
        style_tracker.set_value(5.0)
        level_tracker.set_value(8.0)
        bloom_tracker.set_value(2.0)
        scene.update_mobjects(0)
        scene.timeline.record_frame()
        scene.timeline.finish_recording()

        scene.seek(1.0)
        self.assertEqual(shape.uniforms["style_params"][0], 3.0)
        self.assertEqual(posterize.get_levels(), 6)
        self.assertEqual(bloom.intensity, 1.0)

        scene.seek(0.0)
        self.assertEqual(shape.uniforms["style_params"][0], 1.0)
        self.assertEqual(posterize.get_levels(), 2)
        self.assertEqual(bloom.intensity, 0.0)

        scene.seek(2.0)
        self.assertEqual(shape.uniforms["style_params"][0], 5.0)
        self.assertEqual(posterize.get_levels(), 8)
        self.assertEqual(bloom.intensity, 2.0)


if __name__ == "__main__":
    unittest.main()
