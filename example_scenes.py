import numpy as np

from phanimlib import *
from phanimlib import camera
from phanimlib.renderer import texture

# To watch one of these scenes, run the following:
# phanim example_scenes.py OpeningManimExample
# Use -s to skip to the end and just save the final frame
# Use -w to write the animation to a file
# Use -o to write it to a file and open it once done
# Use -n <number> to skip ahead to the n'th animation of a scene.


class OpeningManimExample(Scene):
    def construct(self):
        intro_words = Text("""
            The original motivation for manim was to
            better illustrate mathematical functions
            as transformations.
        """)
        intro_words.to_edge(UP)

        self.play(Write(intro_words))
        self.wait(2)

        # Linear transform
        grid = NumberPlane((-10, 10), (-5, 5))
        matrix = [[1, 1], [0, 1]]
        linear_transform_words = VGroup(
            Text("This is what the matri"), IntegerMatrix(matrix), Text("looks like")
        )
        linear_transform_words.arrange(RIGHT)
        linear_transform_words.to_edge(UP)
        linear_transform_words.set_backstroke(width=5)

        self.play(
            ShowCreation(grid), FadeTransform(intro_words, linear_transform_words)
        )
        self.wait()
        self.play(grid.animate.apply_matrix(matrix), run_time=3)
        self.wait()

        # Complex map
        c_grid = ComplexPlane()
        moving_c_grid = c_grid.copy()
        moving_c_grid.prepare_for_nonlinear_transform()
        c_grid.set_stroke(BLUE_E, 1)
        c_grid.add_coordinate_labels(font_size=24)
        complex_map_words = TexText("""
            Or thinking of the plane asss $\\mathds{C}$,\\\\
            this is the map $z \\rightarrow z^2$
        """)
        complex_map_words.to_corner(UR)
        complex_map_words.set_backstroke(width=5)

        self.play(
            FadeOut(grid),
            Write(c_grid, run_time=3),
            FadeIn(moving_c_grid),
            FadeTransform(linear_transform_words, complex_map_words),
        )
        self.wait()
        self.play(
            moving_c_grid.animate.apply_complex_function(lambda z: z**2),
            run_time=6,
        )
        self.wait(2)


class AnimatingMethods(Scene):
    def construct(self):
        grid = Tex(R"\pi").get_grid(10, 10, height=4)
        self.add(grid)

        # You can animate the application of mobject methods with the
        # ".animate" syntax:
        self.play(grid.animate.shift(LEFT))

        # Both of those will interpolate between the mobject's initial
        # state and whatever happens when you apply that method.
        # For this example, calling grid.shift(LEFT) would shift the
        # grid one unit to the left, but both of the previous calls to
        # "self.play" animate that motion.

        # The same applies for any method, including those setting colors.
        self.play(grid.animate.set_color(YELLOW))
        self.wait()
        self.play(grid.animate.set_submobject_colors_by_gradient(BLUE, GREEN))
        self.wait()
        self.play(grid.animate.set_height(TAU - MED_SMALL_BUFF))
        self.wait()

        # The method Mobject.apply_complex_function lets you apply arbitrary
        # complex functions, treating the points defining the mobject as
        # complex numbers.
        self.play(grid.animate.apply_complex_function(np.exp), run_time=5)
        self.wait()

        # Even more generally, you could apply Mobject.apply_function,
        # which takes in functions form R^3 to R^3
        self.play(
            grid.animate.apply_function(
                lambda p: [
                    p[0] + 0.5 * math.sin(p[1]),
                    p[1] + 0.5 * math.sin(p[0]),
                    p[2],
                ]
            ),
            run_time=5,
        )
        self.wait()


class TextExample(Scene):
    def construct(self):
        # To run this scene properly, you should have "Consolas" font in your computer
        # for full usage, you can see https://github.com/3b1b/manim/pull/680
        text = Text("Here is a text", font="Consolas", font_size=90)
        difference = Text(
            """
            The most important difference between Text and TexText is that\n
            you can change the font more easily, but can't use the LaTeX grammar
            """,
            font="Arial",
            font_size=24,
            # t2c is a dict that you can choose color for different text
            t2c={"Text": BLUE, "TexText": BLUE, "LaTeX": ORANGE},
        )
        VGroup(text, difference).arrange(DOWN, buff=1)
        self.play(Write(text))
        self.play(FadeIn(difference, UP))
        self.wait(3)

        fonts = Text(
            "And you can also set the font according to different words",
            font="Arial",
            t2f={"font": "Consolas", "words": "Consolas"},
            t2c={"font": BLUE, "words": GREEN},
        )
        fonts.set_width(FRAME_WIDTH - 1)
        slant = Text(
            "And the same as slant and weight",
            font="Consolas",
            t2s={"slant": ITALIC},
            t2w={"weight": BOLD},
            t2c={"slant": ORANGE, "weight": RED},
        )
        VGroup(fonts, slant).arrange(DOWN, buff=0.8)
        self.play(FadeOut(text), FadeOut(difference, shift=DOWN))
        self.play(Write(fonts))
        self.wait()
        self.play(Write(slant))
        self.wait()


class TexTransformExample(Scene):
    def construct(self):
        # Tex to color map
        t2c = {
            "A": BLUE,
            "B": TEAL,
            "C": GREEN,
        }
        # Configuration to pass along to each Tex mobject
        kw = dict(font_size=72, t2c=t2c)
        lines = VGroup(
            Tex("A^2 + B^2 = C^2", **kw),
            Tex("A^2 = C^2 - B^2", **kw),
            Tex("A^2 = (C + B)(C - B)", **kw),
            Tex(R"A = \sqrt{(C + B)(C - B)}", **kw),
        )
        lines.arrange(DOWN, buff=LARGE_BUFF)

        self.add(lines[0])
        # The animation TransformMatchingStrings will line up parts
        # of the source and target which have matching substring strings.
        # Here, giving it a little path_arc makes each part rotate into
        # their final positions, which feels appropriate for the idea of
        # rearranging an equation
        self.play(
            TransformMatchingStrings(
                lines[0].copy(),
                lines[1],
                # matched_keys specifies which substring should
                # line up. If it's not specified, the animation
                # will align the longest matching substrings.
                # In this case, the substring "^2 = C^2" would
                # trip it up
                matched_keys=["A^2", "B^2", "C^2"],
                # When you want a substring from the source
                # to go to a non-equal substring from the target,
                # use the key map.
                key_map={"+": "-"},
                path_arc=90 * DEG,
            ),
        )
        self.wait()
        self.play(
            TransformMatchingStrings(lines[1].copy(), lines[2], matched_keys=["A^2"])
        )
        self.wait()
        self.play(
            TransformMatchingStrings(
                lines[2].copy(),
                lines[3],
                key_map={"2": R"\sqrt"},
                path_arc=-30 * DEG,
            ),
        )
        self.wait(2)
        self.play(LaggedStartMap(FadeOut, lines, shift=2 * RIGHT))

        # TransformMatchingShapes will try to line up all pieces of a
        # source mobject with those of a target, regardless of the
        # what Mobject type they are.
        source = Text("the morse code", height=1)
        target = Text("here come dots", height=1)
        saved_source = source.copy()

        self.play(Write(source))
        self.wait()
        kw = dict(run_time=3, path_arc=PI / 2)
        self.play(TransformMatchingShapes(source, target, **kw))
        self.wait()
        self.play(TransformMatchingShapes(target, saved_source, **kw))
        self.wait()


class TexIndexing(Scene):
    def construct(self):
        # You can index into Tex mobject (or other StringMobjects) by substrings
        equation = Tex(R"e^{\pi i} = -1", font_size=144)

        self.add(equation)
        self.play(FlashAround(equation["e"]))
        self.wait()
        self.play(Indicate(equation[R"\pi"]))
        self.wait()
        self.play(
            TransformFromCopy(
                equation[R"e^{\pi i}"].copy().set_opacity(0.5),
                equation["-1"],
                path_arc=-PI / 2,
                run_time=3,
            )
        )
        self.play(FadeOut(equation))

        # Or regular expressions
        equation = Tex("A^2 + B^2 = C^2", font_size=144)

        self.play(Write(equation))
        for part in equation[re.compile(r"\w\^2")]:
            self.play(FlashAround(part))
        self.wait()
        self.play(FadeOut(equation))

        # Indexing by substrings like this may not work when
        # the order in which Latex draws symbols does not match
        # the order in which they show up in the string.
        # For example, here the infinity is drawn before the sigma
        # so we don't get the desired behavior.
        equation = Tex(
            R"\sum_{n = 1}^\infty \frac{1}{n^2} = \frac{\pi^2}{6}", font_size=72
        )
        self.play(FadeIn(equation))
        self.play(
            equation[R"\infty"].animate.set_color(RED)
        )  # Doesn't hit the infinity
        self.wait()
        self.play(FadeOut(equation))

        # However you can always fix this by explicitly passing in
        # a string you might want to isolate later. Also, using
        # \over instead of \frac helps to avoid the issue for fractions
        equation = Tex(
            R"\sum_{n = 1}^\infty {1 \over n^2} = {\pi^2 \over 6}",
            # Explicitly mark "\infty" as a substring you might want to access
            isolate=[R"\infty"],
            font_size=72,
        )
        self.play(FadeIn(equation))
        self.play(equation[R"\infty"].animate.set_color(RED))  # Got it!
        self.wait()
        self.play(FadeOut(equation))


class UpdatersExample(Scene):
    def construct(self):
        square = Square()
        square.set_fill(BLUE_E, 1)

        # On all frames, the constructor Brace(square, UP) will
        # be called, and the mobject brace will set its data to match
        # that of the newly constructed object
        brace = always_redraw(Brace, square, UP)

        label = TexText("Width = 0.00")
        number = label.make_number_changeable("0.00")

        # This ensures that the method deicmal.next_to(square)
        # is called on every frame
        label.always.next_to(brace, UP)
        # You could also write the following equivalent line
        # label.add_updater(lambda m: m.next_to(brace, UP))

        # If the argument itself might change, you can use f_always,
        # for which the arguments following the initial Mobject method
        # should be functions returning arguments to that method.
        # The following line ensures thst decimal.set_value(square.get_y())
        # is called every frame
        number.f_always.set_value(square.get_width)
        # You could also write the following equivalent line
        # number.add_updater(lambda m: m.set_value(square.get_width()))

        self.add(square, brace, label)

        # Notice that the brace and label track with the square
        self.play(
            square.animate.scale(2),
            rate_func=there_and_back,
            run_time=2,
        )
        self.wait()
        self.play(
            square.animate.set_width(5, stretch=True),
            run_time=3,
        )
        self.wait()
        self.play(square.animate.set_width(2), run_time=3)
        self.wait()

        # In general, you can always call Mobject.add_updater, and pass in
        # a function that you want to be called on every frame.  The function
        # should take in either one argument, the mobject, or two arguments,
        # the mobject and the amount of time since the last frame.
        now = self.time
        w0 = square.get_width()
        square.add_updater(lambda m: m.set_width(w0 * math.sin(self.time - now) + w0))
        self.wait(4 * PI)

        # Time based
        square.clear_updaters()
        square.add_updater(lambda m, dt: m.rotate(dt))
        self.wait(6)


class CoordinateSystemExample(Scene):
    def construct(self):
        axes = Axes(
            # x-axis ranges from -1 to 10, with a default step size of 1
            x_range=(-1, 10),
            # y-axis ranges from -2 to 2 with a step size of 0.5
            y_range=(-2, 2, 0.5),
            # The axes will be stretched so as to match the specified
            # height and width
            height=6,
            width=10,
            # Axes is made of two NumberLine mobjects.  You can specify
            # their configuration with axis_config
            axis_config=dict(
                stroke_color=GREY_A,
                stroke_width=2,
                numbers_to_exclude=[0],
            ),
            # Alternatively, you can specify configuration for just one
            # of them, like this.
            y_axis_config=dict(
                big_tick_numbers=[-2, 2],
            ),
        )
        # Keyword arguments of add_coordinate_labels can be used to
        # configure the DecimalNumber mobjects which it creates and
        # adds to the axes
        axes.add_coordinate_labels(
            font_size=20,
            num_decimal_places=1,
        )
        self.add(axes)

        # Axes descends from the CoordinateSystem class, meaning
        # you can call call axes.coords_to_point, abbreviated to
        # axes.c2p, to associate a set of coordinates with a point,
        # like so:
        dot = Dot(fill_color=RED)
        dot.move_to(axes.c2p(0, 0))
        self.play(FadeIn(dot, scale=0.5))
        self.play(dot.animate.move_to(axes.c2p(3, 2)))
        self.wait()
        self.play(dot.animate.move_to(axes.c2p(5, 0.5)))
        self.wait()

        # Similarly, you can call axes.point_to_coords, or axes.p2c
        # print(axes.p2c(dot.get_center()))

        # We can draw lines from the axes to better mark the coordinates
        # of a given point.
        # Here, the always_redraw command means that on each new frame
        # the lines will be redrawn
        h_line = always_redraw(lambda: axes.get_h_line(dot.get_left()))
        v_line = always_redraw(lambda: axes.get_v_line(dot.get_bottom()))

        self.play(
            ShowCreation(h_line),
            ShowCreation(v_line),
        )
        self.play(dot.animate.move_to(axes.c2p(3, -2)))
        self.wait()
        self.play(dot.animate.move_to(axes.c2p(1, 1)))
        self.wait()

        # If we tie the dot to a particular set of coordinates, notice
        # that as we move the axes around it respects the coordinate
        # system defined by them.
        f_always(dot.move_to, lambda: axes.c2p(1, 1))
        self.play(
            axes.animate.scale(0.75).to_corner(UL),
            run_time=2,
        )
        self.wait()
        self.play(FadeOut(VGroup(axes, dot, h_line, v_line)))

        # Other coordinate systems you can play around with include
        # ThreeDAxes, NumberPlane, and ComplexPlane.


class GraphExample(Scene):
    def construct(self):
        axes = Axes((-3, 10), (-1, 8), height=6)
        axes.add_coordinate_labels()

        self.play(Write(axes, lag_ratio=0.01, run_time=1))

        # Axes.get_graph will return the graph of a function
        sin_graph = axes.get_graph(
            lambda x: 2 * math.sin(x),
            color=BLUE,
        )
        # By default, it draws it so as to somewhat smoothly interpolate
        # between sampled points (x, f(x)).  If the graph is meant to have
        # a corner, though, you can set use_smoothing to False
        relu_graph = axes.get_graph(
            lambda x: max(x, 0),
            use_smoothing=False,
            color=YELLOW,
        )
        # For discontinuous functions, you can specify the point of
        # discontinuity so that it does not try to draw over the gap.
        step_graph = axes.get_graph(
            lambda x: 2.0 if x > 3 else 1.0,
            discontinuities=[3],
            color=GREEN,
        )

        # Axes.get_graph_label takes in either a string or a mobject.
        # If it's a string, it treats it as a LaTeX expression.  By default
        # it places the label next to the graph near the right side, and
        # has it match the color of the graph
        sin_label = axes.get_graph_label(sin_graph, "\\sin(x)")
        relu_label = axes.get_graph_label(relu_graph, Text("ReLU"))
        step_label = axes.get_graph_label(step_graph, Text("Step"), x=4)

        self.play(
            ShowCreation(sin_graph),
            FadeIn(sin_label, RIGHT),
        )
        self.wait(2)
        self.play(
            ReplacementTransform(sin_graph, relu_graph),
            FadeTransform(sin_label, relu_label),
        )
        self.wait()
        self.play(
            ReplacementTransform(relu_graph, step_graph),
            FadeTransform(relu_label, step_label),
        )
        self.wait()

        parabola = axes.get_graph(lambda x: 0.25 * x**2)
        parabola.set_stroke(BLUE)
        self.play(FadeOut(step_graph), FadeOut(step_label), ShowCreation(parabola))
        self.wait()

        # You can use axes.input_to_graph_point, abbreviated
        # to axes.i2gp, to find a particular point on a graph
        dot = Dot(fill_color=RED)
        dot.move_to(axes.i2gp(2, parabola))
        self.play(FadeIn(dot, scale=0.5))

        # A value tracker lets us animate a parameter, usually
        # with the intent of having other mobjects update based
        # on the parameter
        x_tracker = ValueTracker(2)
        dot.add_updater(lambda d: d.move_to(axes.i2gp(x_tracker.get_value(), parabola)))

        self.play(x_tracker.animate.set_value(4), run_time=3)
        self.play(x_tracker.animate.set_value(-2), run_time=3)
        self.wait()


class TexAndNumbersExample(Scene):
    def construct(self):
        axes = Axes((-3, 3), (-3, 3), unit_size=1)
        axes.to_edge(DOWN)
        axes.add_coordinate_labels(font_size=16)
        circle = Circle(radius=2)
        circle.set_stroke(YELLOW, 3)
        circle.move_to(axes.get_origin())
        self.add(axes, circle)

        # When numbers show up in tex, they can be readily
        # replaced with DecimalMobjects so that methods like
        # get_value and set_value can be called on them, and
        # animations like ChangeDecimalToValue can be called
        # on them.
        tex = Tex("x^2 + y^2 = 4.00")
        tex.next_to(axes, UP, buff=0.5)
        value = tex.make_number_changeable("4.00")

        # This will tie the right hand side of our equation to
        # the square of the radius of the circle
        value.add_updater(lambda v: v.set_value(circle.get_radius() ** 2))
        self.add(tex)

        text = Text(
            """
            You can manipulate numbers
            in Tex mobjects
        """,
            font_size=30,
        )
        text.next_to(tex, RIGHT, buff=1.5)
        arrow = Arrow(text, tex)
        self.add(text, arrow)

        self.play(
            circle.animate.set_height(2.0),
            run_time=4,
            rate_func=there_and_back,
        )

        # By default, tex.make_number_changeable replaces the first occurrence
        # of the number,but by passing replace_all=True it replaces all and
        # returns a group of the results
        exponents = tex.make_number_changeable("2", replace_all=True)
        self.play(
            LaggedStart(
                *(FlashAround(exp, buff=0.1, color=RED) for exp in exponents),
                lag_ratio=0.2,
            ),
            exponents.animate.set_color(RED),
        )

        def func(x, y):
            # Switch from manim coords to axes coords
            xa, ya = axes.point_to_coords(np.array([x, y, 0]))
            return xa**4 + ya**4 - 4

        new_curve = ImplicitFunction(func)
        new_curve.match_style(circle)
        circle.rotate(angle_of_vector(new_curve.get_start()))  # Align
        value.clear_updaters()

        self.play(
            *(ChangeDecimalToValue(exp, 4) for exp in exponents),
            ReplacementTransform(circle.copy(), new_curve),
            circle.animate.set_stroke(width=1, opacity=0.5),
        )


class SurfaceExample(ThreeDScene):
    def construct(self):
        surface_text = Text("For 3d scenes, try using surfaces")
        surface_text.fix_in_frame()
        surface_text.to_edge(UP)
        self.add(surface_text)
        self.wait(0.1)

        torus1 = Torus(r1=1, r2=1)
        torus2 = Torus(r1=3, r2=1)
        sphere = Sphere(radius=3, resolution=torus1.get_resolution())
        # You can texture a surface with up to two images, which will
        # be interpreted as the side towards the light, and away from
        # the light.  These can be either urls, or paths to a local file
        # in whatever you've set as the image directory in
        # the custom_config.yml file

        day_texture = (
            "https://www.solarsystemscope.com/textures/download/2k_earth_daymap.jpg"
        )
        night_texture = (
            "https://www.solarsystemscope.com/textures/download/2k_earth_nightmap.jpg"
        )

        surfaces = [
            TexturedSurface(surface, day_texture, night_texture)
            for surface in [sphere, torus1, torus2]
        ]

        for mob in surfaces:
            mob.shift(IN)
            mob.mesh = SurfaceMesh(mob)
            mob.mesh.set_stroke(WHITE, 1, opacity=0.5)

        surface = surfaces[0]

        self.play(
            FadeIn(surface),
            ShowCreation(surface.mesh, lag_ratio=0.01, run_time=3),
        )
        for mob in surfaces:
            mob.add(mob.mesh)
        surface.save_state()
        self.play(Rotate(surface, PI / 2), run_time=2)
        for mob in surfaces[1:]:
            mob.rotate(PI / 2)

        self.play(Transform(surface, surfaces[1]), run_time=3)

        self.play(
            Transform(surface, surfaces[2]),
            # Move camera frame during the transition
            self.frame.animate.increment_phi(-10 * DEG),
            self.frame.animate.increment_theta(-20 * DEG),
            run_time=3,
        )
        # Add ambient rotation
        self.frame.add_updater(lambda m, dt: m.increment_theta(-0.1 * dt))

        # Play around with where the light is
        light_text = Text("You can move around the light source")
        light_text.move_to(surface_text)
        light_text.fix_in_frame()

        self.play(FadeTransform(surface_text, light_text))
        light = self.camera.light_source
        light_dot = GlowDot(color=WHITE, radius=0.5)
        light_dot.always.move_to(light)
        self.add(light, light_dot)
        light.save_state()
        self.play(light.animate.move_to(3 * IN), run_time=5)
        self.play(light.animate.shift(10 * OUT), run_time=5)

        drag_text = Text("Try moving the mouse while pressing d or f")
        drag_text.move_to(light_text)
        drag_text.fix_in_frame()

        self.play(FadeTransform(light_text, drag_text))
        self.wait()


class InteractiveDevelopment(Scene):
    def construct(self):
        circle = Circle()
        circle.set_fill(BLUE, opacity=0.5)
        circle.set_stroke(BLUE_E, width=4)
        square = Square()

        self.play(ShowCreation(square))
        self.wait()

        # This opens an iPython terminal where you can keep writing
        # lines as if they were part of this construct method.
        # In particular, 'square', 'circle' and 'self' will all be
        # part of the local namespace in that terminal.
        self.embed()

        # Try copying and pasting some of the lines below into
        # the interactive shell
        self.play(ReplacementTransform(square, circle))
        self.wait()
        self.play(circle.animate.stretch(4, 0))
        self.play(Rotate(circle, 90 * DEG))
        self.play(circle.animate.shift(2 * RIGHT).scale(0.25))

        text = Text("""
            In general, using the interactive shell
            is very helpful when developing new scenes
        """)
        self.play(Write(text))

        # In the interactive shell, you can just type
        # play, add, remove, clear, wait, save_state and restore,
        # instead of self.play, self.add, self.remove, etc.

        # To interact with the window, type touch().  You can then
        # scroll in the window, or zoom by holding down 'z' while scrolling,
        # and change camera perspective by holding down 'd' while moving
        # the mouse.  Press 'r' to reset to the standard camera position.
        # Press 'q' to stop interacting with the window and go back to
        # typing new commands into the shell.

        # In principle you can customize a scene to be responsive to
        # mouse and keyboard interactions
        always(circle.move_to, self.mouse_point)


class ControlsExample(Scene):
    drag_to_pan = False

    def setup(self):
        self.textbox = Textbox()
        self.checkbox = Checkbox()
        self.color_picker = ColorSliders()
        self.panel = ControlPanel(
            Text("Text", font_size=24),
            self.textbox,
            Line(),
            Text("Show/Hide Text", font_size=24),
            self.checkbox,
            Line(),
            Text("Color of Text", font_size=24),
            self.color_picker,
        )
        self.add(self.panel)

    def construct(self):
        text = Text("text", font_size=96)

        def text_updater(old_text):
            assert isinstance(old_text, Text)
            new_text = Text(self.textbox.get_value(), font_size=old_text.font_size)
            # new_text.align_data_and_family(old_text)
            new_text.move_to(old_text)
            if self.checkbox.get_value():
                new_text.set_fill(
                    color=self.color_picker.get_picked_color(),
                    opacity=self.color_picker.get_picked_opacity(),
                )
            else:
                new_text.set_opacity(0)
            old_text.become(new_text)

        text.add_updater(text_updater)

        self.add(MotionMobject(text))

        self.textbox.set_value("Manim")
        # self.wait(60)
        # self.embed()
        #


class PhanimLogo(Scene):
    def construct(self) -> None:
        self.add(SpaceSkybox(star_density=2.0, nebula_strength=1.9, twinkle=0.5))
        self.add_bloom(threshold=0.6, intensity=2, radius=6)
        cartoon = CartoonStyle(width=8, color=RED)
        pencil = ColoredPencilStyle()
        P = Tex("P").shift(LEFT * 1.25).scale(5)
        h = Tex("h").shift(RIGHT * 1.25).scale(5)
        anim = Tex("an \\vec{i}m").shift(RIGHT * 5).shift(UP*0.32).scale(5)
        cartoon.apply(P)
        pencil.apply(h)
        self.frame.shift(RIGHT*2.6)
        self.play(DrawBorderThenFill(P))
        self.play(ShowCreation(FunctionGraph(function=lambda x: (np.sin(15*x)**2-0.5)*0.5 - 0.2*x, x_range=(-0.48,0.77,0.01))))

        self.play(DrawBorderThenFill(h))
        self.play(DrawBorderThenFill(anim))

class StylesExample(Scene):
    """Compare style fills and animate their parameters."""

    def construct(self):
        self.set_background_color(BLACK)
        coloredPencil = Theme(ColoredPencilStyle(outline_width=1.6))
        half = Square(side_length=10, fill_color=WHITE, stroke_color=WHITE, fill_opacity=1, z_index=-1).shift(RIGHT * 5)


        shapes = VGroup(
            Square(side_length=1, color=RED, stroke_color=WHITE, fill_opacity=1).shift(LEFT * 5),
            Circle(radius=0.5, color=BLUE, stroke_color=ORANGE, fill_opacity=1).shift(LEFT * 2.6)
        )
        self.set_theme(coloredPencil)

        labels = VGroup(
            Text("Crosshatch", font_size=26).next_to(shapes[0], DOWN, buff=0.45),
            Text("Single hatch", font_size=26).next_to(shapes[1], DOWN, buff=0.45),
        )
        self.add(labels)
        title = Text("Colored pencil hatching",fill_color=BLACK,stroke_color=BLACK, font_size=30).next_to(shapes, UP)
        self.add(title)
        self.set_theme(None)
        self.play(ShowCreation(half), run_time=1.5)
        self.wait(0.5)
        self.set_theme(coloredPencil)

        crosshatch = ColoredPencilStyle(outline_width=2.6, crosshatch=True, crosshatch_opacity=0.4)
        crosshatch.apply(shapes[0])
        noncross = ColoredPencilStyle(outline_width=2.6, crosshatch=False)
        noncross.apply(shapes[1])

        cartoon = CartoonStyle(width=10.6, color=BLACK)
        shapes2 = VGroup(
            Square(side_length=1, color=RED, stroke_color=WHITE, fill_opacity=1).shift(RIGHT * 2.6),
            Circle(radius=0.5, color=BLUE, stroke_color=ORANGE, fill_opacity=1).shift(RIGHT * 5),
        )
        cartoon.apply(shapes2[0])
        cartoon.apply(shapes2[1])

        self.set_theme(Theme(cartoon))
        title2 = Text("Cartoon style", font_size=30, fill_color=WHITE, stroke_color=BLACK).next_to(shapes2, UP)
        self.add(title2)
        
        self.set_theme(None)

        self.play(ShowCreation(shapes), ShowCreation(shapes2), run_time=2.5)

        text = Text("They can be animated!", fill_color=WHITE,stroke_color=WHITE, font_size=30).to_edge(UP)
        self.play(ShowCreation(BackgroundRectangle(text, buff=0.1)), DrawBorderThenFill(text), run_time=1.5)

        spacing = ValueTracker(0.08)
        spacing.add_updater(lambda t: crosshatch.set_spacing(t.get_value()))
        angle = ValueTracker(48.0)
        angle.add_updater(lambda t: crosshatch.set_params(angle=t.get_value()))
        outline = ValueTracker(2.6)
        outline.add_updater(
            lambda t: noncross.set_params(outline_width=t.get_value()),
        )
        width = ValueTracker(10.6)
        width.add_updater(lambda t: cartoon.set_params(width=t.get_value()))
        self.add(spacing, angle, outline, width)
        self.play(
            spacing.animate.set_value(0.045),
            angle.animate.set_value(75.0),
            outline.animate.set_value(6.0),
            width.animate.set_value(3.0),
            run_time=3,
        )
        self.play(
            spacing.animate.set_value(0.08),
            angle.animate.set_value(48.0),
            outline.animate.set_value(2.6),
            width.animate.set_value(10.6),
            run_time=2,
        )
        self.wait(0.5)




class SpaceShowcase(ThreeDScene):
    """Show a procedural planet orbiting in a procedural space skybox."""
    def construct(self):
        self.add(SpaceSkybox(star_density=2.0, nebula_strength=1.9, twinkle=0.5))
        self.add_bloom(threshold=0.3, intensity=1.5, radius=8)
        self.camera_face([0, 0, 0], direction=OUT+UP)
        planet = Planet(radius=0.3, seed=0.0).shift(OUT * 2.5)
        
        planet.rotate(20 * DEG, RIGHT)

        star = Star(
                    radius=0.85,
                    temperature=3400.0,
                    seed=0.4,
                )

        
        title = Text("SpaceShowcase", font_size=48, color=WHITE).to_edge(UP)
        self.play(FadeIn(title), ShowCreation(planet), ShowCreation(star), run_time=1.5)
        self.play_bg(
            Rotating(
                planet,
                angle=TAU,
                axis=UP,
                about_point=ORIGIN,
                run_time=12,
                rate_func=linear,
            ),
            planet.animate.set_seed(0.2),
            run_time=12
        )
        self.camera_follow(planet, distance=2.5, run_time=1.0, animate=True, direction=None)
        self.play(
            planet.animate.set_colors(
                ocean_color="#1b2a6b",
                land_color="#a8642d",
                ice_color="#fff2d8",
                atmosphere_color="#ff9a4d",
            ).set_sun_direction((0.6, 0.4, 1.0)),
            run_time=2,
        )
        self.play(
            planet.animate.set_cloud_amount(0.75)
            .set_atmosphere(0.6)
            .set_night_lights(0.7),
            run_time=2,
        )
        self.play(
            planet.animate.set_colors(
                ocean_color="#1b4f9c",
                land_color="#3f7a3a",
                ice_color="#e8f1f8",
                atmosphere_color="#6fa8ff",
            )
            .set_cloud_amount(0.45)
            .set_atmosphere(0.35)
            .set_night_lights(0.35),
            run_time=2,
        )
        
        self.camera_follow(star, distance=3.2, run_time=1.5, animate=True, direction=None)
        self.play(
            star.animate.set_temperature(12000.0).set_activity(0.45),
            run_time=3,
        )
        self.play(
            star.animate.set_forced_color("#3dff6e").set_granulation(0.85),
            run_time=2,
        )
        self.play(star.animate.clear_forced_color().set_temperature(5000.0), run_time=2)
        self.wait(2.0)


class PosterizeExample(ThreeDScene):
    """Show a full-frame color quantization effect in the post-processing chain."""

    def construct(self):
        self.add(SpaceSkybox())
        self.camera_face([0,0,0], direction=OUT)
        posterize = self.add_post_processing_effect(Posterize(levels=4))
        warm = Circle(radius=1.6, fill_color=Color("#ff754a"), fill_opacity=1)
        cool = Square(side_length=2.4, fill_color=Color("#28c5bd"), fill_opacity=1)
        warm.shift(LEFT * 2.2)
        cool.shift(RIGHT * 2.2)
        title = Text("POSTERIZE", font_size=54, color=WHITE).to_edge(UP)
        self.add(warm, cool, title)
        levels = ValueTracker(4.0)
        levels.add_updater(
            lambda t: posterize.set_levels(max(2, round(t.get_value()))),
        )
        self.add(levels)
        self.play(
            warm.animate.scale(1.15),
            cool.animate.rotate(PI / 6),
            levels.animate.set_value(2.0),
            run_time=2,
        )
        self.play(levels.animate.set_value(8.0), run_time=2)
        self.play(levels.animate.set_value(4.0), run_time=1)
        self.wait(1.5)


class FireShader(ShaderStyle):
    """A small animated water fill shader for the shader example."""

    def __init__(
        self,
        frequency: float = 4.5,
        speed: float = 1.4,
        foam: float = 0.12,
    ):
        wgsl_code = """
        let frequency = max(mob.style_params.x, 0.1);
        let speed = mob.style_params.y;
        let wave_a = sin(point.x * frequency + frame.time * speed);
        let wave_b = cos(point.y * frequency * 1.7 - frame.time * speed * 0.73);
        let depth = clamp(0.52 + 0.24 * wave_a + 0.18 * wave_b, 0.0, 1.0);
        let foam_wave = max(
            0.0,
            sin((point.x + point.y * 0.7) * frequency * 1.5 + frame.time * speed * 1.8)
        );
        let red = vec3f(0.8, 0.38, 0.05);
        let orange = vec3f(0.35, 0.20, 0.02);
        let fire_color = mix(red, orange, depth);
        color = vec4f(fire_color, color.a);
        """
        super().__init__(
            wgsl_code,
            target="fill",
            params=(frequency, speed, foam, 0.0),
        )


class FragmentShaderStyleExample(Scene):
    def construct(self):
        self.add(SpaceSkybox(nebula_strength=0.0))
        shader = WaterShader(frequency=4.2, speed=1.3, foam=0.16)
        shader2 = FireShader(frequency=4.2, speed=1.3, foam=0.16)
        water = Circle(
            fill_color=BLUE,
            fill_opacity=1,
            stroke_color=WHITE,
            stroke_width=2,
        )
        water.shift(DOWN * 0.3+LEFT*3)

        threeD = Sphere(radius=1.35, color=BLUE, resolution=(48, 48)).to_edge(RIGHT * 3)

        title = Text("Water shader", font_size=72, stroke_width =1.5).next_to(water, DOWN)
        titlef = Text("Fire shader", font_size=72, stroke_width =1.5).next_to(threeD, DOWN)
        title2 = Text("The shader works on complex vector fills and 3D surfaces", font_size=30).to_edge(UP)
        shader.apply(water)
        shader.apply(title)
        shader2.apply(threeD)
        shader2.apply(titlef)
        self.add(water, title, title2, titlef, threeD)
        self.wait(1)
        self.play(self.frame.animate.rotate(PI/4, RIGHT))
        self.wait(10)


class VertexShaderStyleExample(ThreeDScene):
    """Animate a surface by displacing its vertices in a style shader."""
    def construct(self):
        self.add(SpaceSkybox())
        self.add_bloom()
        self.camera.set_lighting(
            ambient_intensity=0.16,
            fill=Light([8, 2, 5], color=BLUE_A, intensity=0.2),
            rim=Light([-4, -8, 6], color=WHITE, intensity=0.35),
        )
        sphere = Sphere(
            radius=2,
            color=PURPLE,
            resolution=(64, 48),
        ).shift(LEFT*2.5)
        sphere2 = Sphere(
            radius=2,
            color=RED,
            resolution=(64, 48),
        ).shift(RIGHT*2.5)
        shader_style = ShaderStyle(
            "point += normal * (0.22 * sin(point.x * 10.0 + frame.time * 2.0));",
            stage="vertex",
            target="fill",
        )
        shader_style.apply(sphere)
        shader_style.apply(sphere2)
        fire_shader = WaterShader()
        fire_shader.apply(sphere2)

        self.add(Text("Vertex only").next_to(sphere, DOWN))
        self.add(Text("Vertex+Fragment").next_to(sphere2, DOWN))

        self.add(sphere)
        self.add(sphere2)
        self.frame.add_ambient_rotation(0.2)
        self.wait(8)

class FieldLinesExample(Scene):
    """Draw the field lines of an electric dipole, colored by field strength."""
    def construct(self):
        self.add(SpaceSkybox())
        axes = Axes(x_range=(-6, 6, 1), y_range=(-4, 4, 1))

        offset = ValueTracker(1.5)
        def dipole(coords):
            x = coords[:, 0] - offset.get_value()
            y = coords[:, 1]
            x2 = coords[:, 0] + offset.get_value()
            # The small term keeps the field finite on the two charges
            r1 = np.hypot(x, y) ** 3 + 1e-6
            r2 = np.hypot(x2, y) ** 3 + 1e-6
            return np.stack([
                x / r1 - x2 / r2,
                y / r1 - y / r2,
            ], axis=-1)

        field_lines = FieldLines(
            dipole,
            axes,
            density=0.6,
            step_size=0.1,
            color_by_magnitude=True,
            arrow_spacing=1.5,
            stroke_width=2.0,
        )
        field_lines.add_updater(lambda mob: mob.refresh())


        self.add(axes)
        self.play(ShowCreation(field_lines), run_time=1)
        self.play(offset.animate.set_value(3.0), run_time=4)
        self.wait(2)


class CameraKeyframeExample(ThreeDScene):
    """Move the camera around a small 3D scene on a fixed schedule."""
    def construct(self):
        self.add(SpaceSkybox())
        title = Text("Camera keyframes", font_size=36).to_corner(UL)
        title.fix_in_frame()

        bodies = Group(
            Sphere(radius=0.6, color=RED, resolution=(32, 32)).move_to(LEFT * 2.2),
            Sphere(radius=0.8, color=GREEN, resolution=(32, 32)),
            Sphere(radius=0.5, color=BLUE, resolution=(32, 32)).move_to(RIGHT * 2.2 + UP),
        )
        height = self.frame.get_height()

        # Times are on the scene clock, so a seek shows the same camera
        self.camera_keyframe(0.0, theta=-30, phi=70, height=height)
        self.camera_keyframe(3.0, theta=60, phi=45, height=height * 0.7)
        self.camera_keyframe(6.0, theta=150, phi=100, gamma=20, height=height * 0.7)
        self.camera_keyframe(9.0, theta=330, phi=70, center=[0.6, 0, 0], height=height)

        self.add(bodies, title)
        self.wait(9)


class ImplicitSurfaceExample(ThreeDScene):
    """Show a torus knot and a gyroid level set as implicit surfaces."""

    def construct(self):
        def trefoil_field(x, y, z, tube_radius=0.55, samples=120):
            t = np.linspace(0, TAU, samples, endpoint=False)
            curve = np.stack([
                (2 + np.cos(3 * t)) * np.cos(2 * t),
                (2 + np.cos(3 * t)) * np.sin(2 * t),
                np.sin(3 * t),
            ], axis=-1)
            nearest = np.full(np.broadcast(x, y, z).shape, np.inf)
            for px, py, pz in curve:
                nearest = np.minimum(
                    nearest, (x - px) ** 2 + (y - py) ** 2 + (z - pz) ** 2,
                )
            return nearest - tube_radius ** 2

        def gyroid_field(x, y, z):
            return (
                np.sin(x) * np.cos(y)
                + np.sin(y) * np.cos(z)
                + np.sin(z) * np.cos(x)
            )

        self.add(SpaceSkybox(star_density=1.4, nebula_strength=1.2, twinkle=0.25))
        self.add_bloom(threshold=0.75, intensity=0.7, radius=4)

        title = Text("Implicit surfaces", font_size=42).to_edge(UP)
        title.fix_in_frame()
        self.add(title)

        knot = ImplicitSurface(
            trefoil_field,
            x_range=(-3.6, 3.6),
            y_range=(-3.6, 3.6),
            z_range=(-3.6, 3.6),
            resolution=44,
            color=Color("#ffb347"),
            shading=(0.4, 0.3, 0.4),
        )
        knot_label = Text("Torus knot: distance to a trefoil curve = 0", font_size=26)
        knot_label.to_edge(DOWN)
        knot_label.fix_in_frame()
        self.add(knot_label)
        self.play(FadeIn(knot), run_time=1.5)
        self.play(Rotate(knot, TAU, axis=UP), run_time=5)
        self.wait(0.5)

        gyroid = ImplicitSurface(
            gyroid_field,
            x_range=(-PI, PI),
            y_range=(-PI, PI),
            z_range=(-PI, PI),
            resolution=32,
            level=-0.9,
            color=Color("#4dd0e1"),
            shading=(0.35, 0.25, 0.35),
        )
        level = ValueTracker(-0.9)
        gyroid.add_updater(lambda mob: mob.set_level(level.get_value()))
        gyroid_label = Text(
            "Gyroid level set: level moves from -0.9 to 0.9", font_size=24,
        )
        gyroid_label.to_edge(DOWN)
        gyroid_label.fix_in_frame()

        self.play(FadeOut(knot), FadeOut(knot_label), run_time=1)
        self.play(FadeIn(gyroid), FadeIn(gyroid_label), run_time=1)
        self.play(level.animate.set_value(0.9), run_time=5, rate_func=smooth)
        self.play(level.animate.set_value(-0.9), run_time=4, rate_func=smooth)
        self.wait(1)


class SlidesExample(Scene):
    """Showcase of slides (and their integration with zones).
    Preview with: uv run phanim --slides example_scenes.py SlidesExample
    """

    def construct(self):
        intro = self.add_zone("intro", move_camera=False)
        self.add_slide("intro")
        title = Text("Slides", font_size=72, color=WHITE)
        subtitle = Text(
            "Mark each slide with self.add_slide()",
            font_size=28,
            color=GREY_A,
        )
        VGroup(title, subtitle).arrange(DOWN, buff=0.4)
        intro.add(title, subtitle)
        self.play(Write(title), FadeIn(subtitle, shift=UP * 0.3), run_time=1.2)
        self.wait(0.6)

        second = self.add_zone("second", move_camera=False)
        self.add_slide("second", camera_direction=OUT, run_time=0.8)
        shapes = VGroup(
            Square(side_length=1.2, color=GREEN_C, fill_opacity=0.35).shift(LEFT * 2),
            Circle(radius=0.8, color=BLUE_C, fill_opacity=0.35),
            Triangle(color=YELLOW_C, fill_opacity=0.35).shift(RIGHT * 2),
        )
        label = Text(
            "self.add_slide(\"second\", camera_direction=OUT)",
            font_size=30,
            color=WHITE,
        ).shift(DOWN * 2.2)
        second.add(shapes, label)
        self.play(
            ShowCreation(shapes[0]),
            ShowCreation(shapes[1]),
            ShowCreation(shapes[2]),
            FadeIn(label, shift=UP * 0.2),
            run_time=1.0,
        )
        self.play(Rotate(shapes, PI / 2), run_time=0.8)
        self.wait(0.4)

        third = self.add_zone("third", move_camera=False)
        self.add_slide(
            "third",
            camera_direction=OUT,
            run_time=0.8,
            label="Camera direction",
        )
        frame = VGroup(
            Square(side_length=2.4, color=RED_C, fill_opacity=0.25),
            Circle(radius=1.0, color=WHITE, fill_opacity=0.35),
        )
        third_label = Text(
            "Each zone is its own slide",
            font_size=32,
            color=WHITE,
        ).shift(UP * 2.3)
        third.add(frame, third_label)
        self.play(FadeIn(frame, scale=0.7), Write(third_label), run_time=1.0)
        self.play(frame.animate.rotate(PI / 3), run_time=1.0)
        self.wait(0.4)
        self.play(FadeOut(frame), FadeOut(third_label), run_time=0.5)

        # A slide without a zone keeps the camera where it is.
        self.add_slide(label="Finale")
        finale = Text(
            "Use --slides to present\nArrow keys move between slides",
            font_size=34,
            color=WHITE,
        )
        third.add(finale)
        self.play(Write(finale), run_time=1.0)
        self.wait(1.0)

class ZonesAndSubzones(ThreeDScene):
    def construct(self):
        self.add(SpaceSkybox())
        self.add_bloom(threshold=0.75, intensity=0.7, radius=4)
        self.camera.set_lighting(
            ambient_intensity=0.16,
            fill=Light([8, 2, 5], color=BLUE_A, intensity=0.2),
            rim=Light([-4, -8, 6], color=WHITE, intensity=0.35),
        )
        zone1 = self.add_zone("zone1")
        zone1.play(ShowCreation(Sphere(radius=1, color=BLUE, resolution=(32, 32)).shift(DOWN * 2.2)))
        zone1.play(DrawBorderThenFill(Text("zone 1")))
        self.wait(1)
        zone2 = self.add_zone("zone2")
        zone2.play(DrawBorderThenFill(Text("zone 2")))
        self.wait(1)
        subzone1 = zone2.add_subzone(scale=2, offset=LEFT+DOWN)
        subzone1.play(DrawBorderThenFill(Text("subzone 1")))
        subzone2 = zone2.add_subzone(scale=2, offset=RIGHT+DOWN)
        subzone2.play(DrawBorderThenFill(Text("subzone 2").to_edge(UP)))

        self.go_to_zone("zone1")
        self.wait(2)

        

class TypstStress(Scene):
    """Stress test for Typst rendering"""
    def construct(self):
        typ = always_redraw(lambda: Typst(f"arrow({self.time})s", font_size=48))
        self.add(typ)
        self.wait(5)

class Blank(ThreeDScene):
    """Blank scene"""
    def construct(self):
        self.embed()
