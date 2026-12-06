import unittest

import numpy as np
import svgelements as se

from manimlib.mobject.svg import svg_mobject
from manimlib.mobject.svg.svg_mobject import VMobjectFromSVGPath
from manimlib.mobject.types.vectorized_mobject import VMobject


class CubicToQuadraticTests(unittest.TestCase):
    def test_simple_approx_falls_back_on_near_parallel_inflection(self):
        # Segment from Noto Sans SC '换' at font_size=23 where Cairo rounding
        # yields angle ~0.00043 deg and denom ~ -1.6e-5 (above find_intersection's
        # 1e-5 threshold), previously shooting the handle ~414 units away.
        a0 = np.array([5.917969, 21.344726, 0.0])
        h0 = np.array([4.363281, 21.856445, 0.0])
        h1 = np.array([2.964844, 22.313476, 0.0])
        a1 = np.array([1.71875, 22.723633, 0.0])

        mob = VMobject(use_simple_quadratic_approx=True)
        mob.start_new_path(a0)
        mob.add_cubic_bezier_curve_to(h0, h1, a1)

        pts = mob.get_points()
        self.assertEqual(len(pts), 5)
        ctrl = np.vstack([a0, h0, h1, a1])
        self.assertTrue((pts[:, :2] >= ctrl[:, :2].min(axis=0) - 1e-6).all())
        self.assertTrue((pts[:, :2] <= ctrl[:, :2].max(axis=0) + 1e-6).all())

    def test_simple_approx_falls_back_on_backward_ray_and_parallel_s_curve(self):
        # s < 0 backward tangent intersection (Noto Sans SC '号', font_size=23).
        a0 = np.array([11.070312, 17.696289, 0.0])
        h0 = np.array([10.847656, 18.411133, 0.0])
        h1 = np.array([10.609375, 19.157226, 0.0])
        a1 = np.array([10.367188, 19.93457, 0.0])

        mob = VMobject(use_simple_quadratic_approx=True)
        mob.start_new_path(a0)
        mob.add_cubic_bezier_curve_to(h0, h1, a1)
        pts = mob.get_points()
        self.assertEqual(len(pts), 5)
        chord = np.linalg.norm(a1 - a0)
        self.assertLess(np.linalg.norm(pts - a0, axis=1).max(), chord * 1.1)

        # Strictly parallel S-curve (denom == 0) should keep curvature instead
        # of collapsing to a straight line.
        s_mob = VMobject(use_simple_quadratic_approx=True)
        s_mob.start_new_path(np.array([0.0, 0.0, 0.0]))
        s_mob.add_cubic_bezier_curve_to(
            np.array([1.0, 0.5, 0.0]),
            np.array([2.0, -0.5, 0.0]),
            np.array([3.0, 0.0, 0.0]),
        )
        s_pts = s_mob.get_points()
        self.assertEqual(len(s_pts), 5)
        self.assertGreater(np.abs(s_pts[:, 1]).max(), 0.2)

    def test_simple_approx_keeps_single_quadratic_when_rays_intersect_forward(self):
        for scale in (1e-4, 1.0, 1e4):
            mob = VMobject(use_simple_quadratic_approx=True)
            mob.start_new_path(np.array([0.0, 0.0, 0.0]))
            mob.add_cubic_bezier_curve_to(
                np.array([1.0, 0.2, 0.0]) * scale,
                np.array([2.0, 0.2, 0.0]) * scale,
                np.array([3.0, 0.0, 0.0]) * scale,
            )
            pts = mob.get_points()
            self.assertEqual(len(pts), 3)
            np.testing.assert_allclose(
                pts[1], np.array([1.5, 0.3, 0.0]) * scale, rtol=1e-7, atol=1e-12
            )

    def test_svg_path_cache_keys_on_use_simple_quadratic_approx(self):
        path = se.Path("M 0,0 C 1,0.2 2,0.2 3,0")
        saved = svg_mobject.PATH_TO_POINTS.copy()
        try:
            svg_mobject.PATH_TO_POINTS.clear()
            simple = VMobjectFromSVGPath(path, use_simple_quadratic_approx=True)
            split = VMobjectFromSVGPath(path, use_simple_quadratic_approx=False)
            self.assertEqual(len(simple.get_points()), 3)
            self.assertEqual(len(split.get_points()), 5)
        finally:
            svg_mobject.PATH_TO_POINTS.clear()
            svg_mobject.PATH_TO_POINTS.update(saved)


if __name__ == "__main__":
    unittest.main()
