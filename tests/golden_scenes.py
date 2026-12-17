"""Small deterministic scenes used for golden-image comparison.

Each scene covers one feature group. The harness records one PNG per scene in
``tests/goldens/`` and compares later renders against it. Optional scenes skip
cleanly when their external tool is missing.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from phanimlib import *

ASSETS = Path(__file__).parent / "assets"


def checker_image(size: int = 32) -> str:
    ASSETS.mkdir(exist_ok=True)
    path = ASSETS / f"golden_checker{size}.png"
    if not path.exists():
        rows, cols = np.indices((size, size))
        squares = ((rows // max(1, size // 8) + cols // max(1, size // 8)) % 2).astype(np.uint8)
        Image.fromarray(
            np.stack(
                [
                    255 * squares,
                    (255 * rows / size).astype(np.uint8),
                    (255 * cols / size).astype(np.uint8),
                ],
                axis=2,
            )
        ).save(path)
    return str(path)


GOLDEN_SCENES = (
    {"name": "VectorFillStrokeGolden", "requires": ()},
    {"name": "SurfacesTransparencyGolden", "requires": ()},
    {"name": "PlanetStarGolden", "requires": ()},
    {"name": "SkyboxGolden", "requires": ()},
    {"name": "TexturesGolden", "requires": ()},
    {"name": "BloomStylesGolden", "requires": ()},
    {"name": "TextGolden", "requires": ()},
    {"name": "TexGolden", "requires": ("latex", "dvisvgm")},
    {"name": "TypstGolden", "requires": ("typst",)},
    {"name": "FieldLinesGolden", "requires": ()},
    {"name": "ImplicitSurfaceGolden", "requires": ()},
    {
        "name": "TimelineSeekGolden",
        "requires": (),
        "kind": "seek",
        "seek_time": 0.5,
    },
)


class VectorFillStrokeGolden(Scene):
    def construct(self):
        circle = Circle(radius=1.0).set_fill(BLUE, 1).set_stroke(WHITE, 6)
        square = Square(side_length=1.6).set_fill(RED, 0.6).set_stroke(YELLOW, 8)
        square.shift(0.5 * RIGHT + 0.4 * UP)
        line = Line(2 * LEFT, 2 * RIGHT).set_stroke(GREEN, 10)
        group = Group(circle, square).arrange(RIGHT, buff=0.5)
        group.shift(0.7 * UP)
        line.to_edge(DOWN, buff=0.6)
        self.add(group, line)


class SurfacesTransparencyGolden(ThreeDScene):
    def construct(self):
        sphere = Sphere(radius=1.0, resolution=(24, 16)).set_color(BLUE, 0.5)
        surface = ParametricSurface(
            lambda u, v: [u, v, 0.6 * np.sin(2 * u) * np.cos(2 * v)],
            u_range=(-1, 1),
            v_range=(-1, 1),
            resolution=(21, 21),
        ).set_color(YELLOW, 0.5)
        surface.set_sort_to_camera(True)
        group = Group(sphere, surface).arrange(RIGHT, buff=0.6)
        self.add(group)
        self.frame.reorient(25, 70)


class PlanetStarGolden(ThreeDScene):
    def construct(self):
        planet = Planet(radius=0.8, seed=0.0).shift(LEFT * 1.4)
        star = Star(radius=0.6, temperature=5200.0, seed=0.4).shift(RIGHT * 1.4)
        self.add(planet, star)
        self.frame.reorient(15, 70)


class SkyboxGolden(ThreeDScene):
    def construct(self):
        self.add(SpaceSkybox(star_density=1.0, nebula_strength=0.8, twinkle=0.2))
        self.add(Sphere(radius=1.0, color=TEAL))
        self.frame.reorient(20, 70)


class TexturesGolden(ThreeDScene):
    def construct(self):
        path = checker_image()
        surface = TexturedSurface(Sphere(radius=1.0, resolution=(24, 16)), path)
        image = ImageMobject(path, height=1.8)
        group = Group(surface, image).arrange(RIGHT, buff=0.7)
        self.add(group)
        self.frame.reorient(10, 70)


class BloomStylesGolden(Scene):
    def construct(self):
        self.add_bloom(threshold=0.5, intensity=0.5, radius=3)
        circle = Circle(radius=1.2, fill_color=BLUE, fill_opacity=1, stroke_color=WHITE, stroke_width=3)
        style = ShaderStyle(
            "color = vec4f(color.rgb * vec3f(0.6 + 0.4 * sin(point.x * 4.0), 1.0, 1.0), color.a);",
            stage="fragment",
            target="fill",
        )
        style.apply(circle)
        self.add(circle)


class TextGolden(Scene):
    def construct(self):
        self.add(Text("Golden text", font_size=56))


class TexGolden(Scene):
    def construct(self):
        self.add(Tex(r"e^{i\pi} + 1 = 0", font_size=56))


class TypstGolden(Scene):
    def construct(self):
        self.add(MathTypst("sum_(k=1)^n k = (n(n+1))/2", font_size=48))


class FieldLinesGolden(Scene):
    def construct(self):
        axes = Axes(x_range=(-3, 3, 1), y_range=(-2, 2, 1))

        def dipole(coords):
            x = coords[:, 0] - 1.0
            y = coords[:, 1]
            x2 = coords[:, 0] + 1.0
            r1 = np.hypot(x, y) ** 3 + 1e-6
            r2 = np.hypot(x2, y) ** 3 + 1e-6
            return np.stack([x / r1 - x2 / r2, y / r1 - y / r2], axis=-1)

        field = FieldLines(
            dipole,
            axes,
            density=0.5,
            step_size=0.1,
            color_by_magnitude=True,
            arrow_spacing=1.5,
            stroke_width=2.0,
            quality="accurate",
        )
        self.add(axes, field)


class ImplicitSurfaceGolden(ThreeDScene):
    def construct(self):
        def gyroid(x, y, z):
            return (
                np.sin(x) * np.cos(y)
                + np.sin(y) * np.cos(z)
                + np.sin(z) * np.cos(x)
            )

        surface = ImplicitSurface(
            gyroid,
            x_range=(-PI, PI),
            y_range=(-PI, PI),
            z_range=(-PI, PI),
            resolution=16,
            level=0.0,
            color=TEAL,
        )
        self.add(surface)
        self.frame.reorient(20, 70)


class TimelineSeekGolden(Scene):
    """Seek frame is captured at ``seek_time``, not at the end of construct."""

    default_camera_config = {"resolution": (480, 270)}

    def construct(self):
        square = Square(side_length=2.0, fill_color=BLUE, fill_opacity=1)
        square.set_stroke(WHITE, 4)
        dot = Dot(color=YELLOW).shift(LEFT * 2)
        self.square_golden = square
        self.add(square, dot)
        self.play(
            square.animate.shift(RIGHT * 4),
            dot.animate.shift(RIGHT * 4),
            run_time=1.0,
            rate_func=linear,
        )
