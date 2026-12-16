import unittest

import numpy as np

from phanimlib.constants import LEFT, RIGHT, UP
from phanimlib.mobject.geometry import Square
from phanimlib.scene.scene import Scene
from phanimlib.utils.rate_functions import linear


class CameraFollowDemoScene(Scene):
    def construct(self):
        sq = Square(side_length=1.0)
        self.sq = sq
        self.add(sq)
        self.frame.move_to(LEFT * 5)
        self.follow = self.camera_follow(sq, distance=4.0, run_time=0.5)
        self.play(sq.animate.shift(RIGHT * 2), run_time=1.0, rate_func=linear)
        self.follow.stop()
        self.play(sq.animate.shift(UP * 2), run_time=1.0, rate_func=linear)


class MovingTargetScene(Scene):
    def construct(self):
        sq = Square(side_length=1.0)
        self.sq = sq
        self.add(sq)
        self.frame.move_to(LEFT * 5)
        self.play_bg(sq.animate.shift(RIGHT * 3), run_time=1.0, rate_func=linear)
        self.camera_follow(sq, distance=4.0, run_time=1.0)
        self.wait(0.5)


class SwitchingTargetScene(Scene):
    def construct(self):
        first = Square(side_length=1.0).shift(LEFT * 3)
        second = Square(side_length=1.0).shift(RIGHT * 3)
        self.first = first
        self.second = second
        self.add(first, second)
        self.first_follow = self.camera_follow(first, distance=4.0, animate=False)
        self.second_follow = self.camera_follow(second, distance=4.0, animate=False)


class CameraFollowTests(unittest.TestCase):
    def _build_scene(self) -> CameraFollowDemoScene:
        scene = CameraFollowDemoScene(
            camera_config={"fps": 10},
            file_writer_config={"write_to_movie": False, "quiet": True},
        )
        scene.setup()
        scene.timeline.begin_recording()
        scene.construct()
        scene.timeline.finish_recording()
        return scene

    def test_camera_moves_to_target_and_follows_until_stopped(self):
        scene = self._build_scene()
        frame = scene.frame

        # The approach is animated, not a snap.
        scene.seek(0.3)
        self.assertLess(frame.get_center()[0], 0.0)
        self.assertGreater(frame.get_center()[0], -5.0)

        # After the approach, the camera sits at the requested distance.
        scene.seek(0.5)
        np.testing.assert_allclose(frame.get_center(), scene.sq.get_center(), atol=1e-6)
        camera_location = frame.get_implied_camera_location()
        self.assertAlmostEqual(
            float(np.linalg.norm(camera_location - frame.get_center())),
            4.0,
            places=4,
        )

        # During the follow, the frame stays on the moving square.
        scene.seek(1.0)
        np.testing.assert_allclose(frame.get_center(), scene.sq.get_center(), atol=1e-6)
        self.assertAlmostEqual(float(scene.sq.get_center()[0]), 1.0, places=4)

        # After stop(), the frame stays put while the square moves on.
        scene.seek(2.0)
        self.assertAlmostEqual(float(frame.get_center()[0]), 2.0, places=4)
        self.assertAlmostEqual(float(frame.get_center()[1]), 0.0, places=4)
        self.assertAlmostEqual(float(scene.sq.get_center()[1]), 1.0, places=4)

    def test_moving_target_is_tracked_during_the_approach(self):
        scene = MovingTargetScene(
            camera_config={"fps": 10},
            file_writer_config={"write_to_movie": False, "quiet": True},
        )
        scene.setup()
        scene.timeline.begin_recording()
        scene.construct()
        scene.timeline.finish_recording()
        frame = scene.frame

        # Midway, the camera is on its way and is not already snapped to the target.
        scene.seek(0.5)
        self.assertLess(float(frame.get_center()[0]), float(scene.sq.get_center()[0]))
        self.assertGreater(float(frame.get_center()[0]), -5.0)

        # At the end of the approach the camera is exactly on the moved target,
        # with no jump left after the approach.
        scene.seek(1.0)
        np.testing.assert_allclose(frame.get_center(), scene.sq.get_center(), atol=1e-6)
        self.assertAlmostEqual(float(scene.sq.get_center()[0]), 3.0, places=4)

        scene.seek(1.4)
        np.testing.assert_allclose(frame.get_center(), scene.sq.get_center(), atol=1e-6)

    def test_animate_false_snaps_and_handle_stops(self):
        scene = Scene(
            camera_config={"fps": 10},
            file_writer_config={"write_to_movie": False, "quiet": True},
        )
        sq = Square()
        handle = scene.camera_follow(sq, distance=3.0, animate=False)
        self.assertTrue(handle.active)
        np.testing.assert_allclose(scene.frame.get_center(), sq.get_center(), atol=1e-6)
        self.assertAlmostEqual(
            float(np.linalg.norm(
                scene.frame.get_implied_camera_location() - scene.frame.get_center()
            )),
            3.0,
            places=4,
        )
        handle.stop()
        self.assertFalse(handle.active)
        self.assertFalse(scene.frame.has_updaters())

    def test_new_follow_stops_the_previous_follow(self):
        scene = SwitchingTargetScene(
            camera_config={"fps": 10},
            file_writer_config={"write_to_movie": False, "quiet": True},
        )
        scene.setup()
        scene.timeline.begin_recording()
        scene.construct()
        scene.timeline.finish_recording()
        self.assertFalse(scene.first_follow.active)
        self.assertTrue(scene.second_follow.active)
        # Only one follow updater is present, so the frame stays on the new target.
        self.assertEqual(len(scene.frame.updaters), 1)
        scene.frame.update()
        np.testing.assert_allclose(
            scene.frame.get_center(), scene.second.get_center(), atol=1e-6,
        )

    def test_rejects_invalid_arguments(self):
        scene = Scene(
            camera_config={"fps": 10},
            file_writer_config={"write_to_movie": False, "quiet": True},
        )
        with self.assertRaises(TypeError):
            scene.camera_follow((0, 0, 0))
        with self.assertRaises(ValueError):
            scene.camera_follow(Square(), distance=0.0)
        with self.assertRaises(ValueError):
            scene.camera_follow(Square(), distance=float("nan"))


if __name__ == "__main__":
    unittest.main()
