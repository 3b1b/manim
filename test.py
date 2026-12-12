"""Small live-preview scene for the vector style modifier API."""

from manimlib import *


class StyleShowcase(Scene):
    def construct(self):
        title = Text("Style modifiers", font_size=48)
        title.to_edge(UP)
        self.add(title)

        names = ["Original", "DrawnStyle", "CartoonStyle", "Theme"]
        x_positions = [-4.5, -1.5, 1.5, 4.5]
        colors = [BLUE, TEAL, YELLOW, RED]
        shapes = [
            Circle(radius=0.8, color=color, fill_opacity=0.9, stroke_width=2)
            for color in colors
        ]
        for shape, x in zip(shapes, x_positions):
            shape.move_to([x, 0.1, 0])

        drawn = DrawnStyle(roughness=0.02, stroke_width=3.2, seed=3)
        drawn.apply(shapes[1])

        cartoon = CartoonStyle(color=BLACK, width=8)
        cartoon.apply(shapes[2])

        cartoon = ColoredPencilStyle(roughness=0.03)
        cartoon.apply(shapes[3])

        labels = VGroup(*[
            Text(name, font_size=24).move_to([x, -1.35, 0])
            for name, x in zip(names, x_positions)
        ])
        self.add(labels)

        # A scene theme automatically styles mobjects added while it is active.
        # self.set_theme(Theme(
        #     CartoonStyle(color=BLACK, width=10),
        #     DrawnStyle(roughness=0.032, stroke_width=3.0, seed=11),
        # ))
        self.add(shapes[3])
        self.set_theme(None)

        self.play(*(ShowCreation(shape) for shape in shapes), run_time=2.5)
        self.wait(2)
