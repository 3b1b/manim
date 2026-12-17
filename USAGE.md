# Using this ManimGL fork

This repository is a local, editable installation of ManimGL. It requires Python 3.12 or newer.

## System requirements

- [FFmpeg](https://ffmpeg.org/) is required to write video files.
- LaTeX is optional and is needed for `Tex` objects.
- Typst is optional and is needed for `Typst` and `MathTypst` objects.
- Linux users need Pango and its development headers for text rendering (for Debian or Ubuntu: `sudo apt install ffmpeg libpango1.0-dev`).
- The interactive preview needs a working graphics driver. Timeline audio playback uses the system's default audio output device.

## Install

This is a Python project with a Rust extension. Its metadata and dependencies live in `pyproject.toml`, and the exact versions live in `uv.lock`. [`uv`](https://docs.astral.sh/uv/getting-started/installation/) reads both files and builds the environment for you. It needs Python 3.12 or newer, and `uv` can download that Python for you.

Building this checkout needs the Rust stable toolchain (pinned to 1.97.1 in `rust-toolchain.toml`). Install it with [rustup](https://rustup.rs/). End users who install a binary wheel do not need Rust.

From the repository directory, run one command:

```sh
uv sync
```

This makes `.venv`, installs the dependencies at the versions in `uv.lock`, and builds and installs this checkout in editable mode with `maturin`. The first build compiles the Rust extension (`phanimlib._phanim`) and can take a little time. Editable mode means changes to this checkout are used directly by the environment; Rust changes need another `uv sync`.

To enable Typst as well, add the optional extra:

```sh
uv sync --extra typst
```

Run ManimGL through the project environment:

```sh
uv run phanim example_scenes.py OpeningManimExample
```

`uv run phanim` works the same on Windows, macOS and Linux. `uv run python -m phanimlib ...` also works.

To add a package, run `uv add <name>`. It writes the requirement to `pyproject.toml` and updates `uv.lock`. Use `uv remove <name>` to take a package out again.

`pip` works too. In an environment with Python 3.12, run `pip install -e .`. It also needs the Rust toolchain.

Rust checks for development:

```sh
cargo test --workspace
cargo clippy --workspace --all-targets -- -D warnings
cargo fmt --check
```

`PHANIM_ENGINE` selects the engine backend (`auto`, `python` or `rust`). With the extension built, phase 1 core math, bezier, color and layout helpers use Rust by default, and `field_lines` and `implicit_surface` use Rust by default; the remaining subsystems stay on Python until their phase gates. Set `PHANIM_ENGINE=python` to use the reference path for comparison. `phanimlib._engine.engine_info()` shows the active engines and available capabilities, and `phanimlib._engine.core_enabled()` reports whether the shared core wrappers use Rust.

You can replace `example_scenes.py OpeningManimExample` with the path to your scene file and the scene class name. To see all command-line options, add `--help`.

## Typst text and math

After installing the `typst` extra, use `Typst` for regular Typst markup and
`MathTypst` for math. Both compile to vector shapes and can be animated like
other mobjects:

```python
from phanimlib import *

class TypstExample(Scene):
    def construct(self):
        title = Typst("*Work* = force × distance", font_size=48)
        equation = MathTypst("W = F · d", font_size=60)
        equation.next_to(title, DOWN)
        self.add(title, equation)
        self.wait(2)
```

`MathTypst` accepts Typst math syntax without surrounding dollar signs. For
example, `MathTypst("sum_(k=1)^n k = (n(n + 1)) / 2")`. Existing `Tex` and
`TexText` objects continue to use LaTeX.

Colors set inside the Typst document with `#text(fill: ...)` are kept by
default. Pass `color=...` (or `fill_color=...`) to replace every fill with one
color. Compiled SVGs and glyph outlines are cached by text and preamble, so
repeated `Typst` and `MathTypst` objects and shared glyphs are much faster.

## Skyboxes

`Skybox("skybox.png")` displays an equirectangular image behind the scene.
For a generated background that needs no image asset, use `SpaceSkybox`:

```python
self.add(SpaceSkybox(
    star_density=1.0,
    nebula_strength=0.9,
    twinkle=0.18,
))
```

`ProceduralSkybox` is the reusable base class. Pass WGSL that defines
`procedural_skybox_color(direction: vec3f, time: f32, params: vec4f) -> vec4f`;
the supplied function can include helper functions. `direction` is a normalized
world-space view ray, and `params` is the four-float block supplied to the
constructor:

```python
gradient_shader = """
fn procedural_skybox_color(direction: vec3f, time: f32, params: vec4f) -> vec4f {
    let blend = smoothstep(-0.8, 0.6, direction.y);
    return vec4f(mix(vec3f(0.01, 0.02, 0.08), vec3f(0.2, 0.45, 0.8), blend), 1.0);
}
"""
self.add(ProceduralSkybox(gradient_shader))
```

`SpaceSkybox` inherits from `ProceduralSkybox` and supplies a star-and-nebula
shader. `SpaceShowcase` demonstrates it with a procedural `Planet` whose orbit
starts with `self.play_bg(...)`, so the title and planet parameter animations
(including color changes) run at the same time:

```powershell
uv run phanim example_scenes.py SpaceShowcase
```

## Procedural planets

`Planet` is a `Sphere` with a procedural surface shader. It needs no texture
file. Continents, oceans, polar ice, clouds, night-side city lights, and an
atmosphere rim are generated in the shader:

```python
planet = Planet(
    radius=1.0,
    ocean_color="#1b4f9c",
    land_color="#3f7a3a",
    ice_color="#e8f1f8",
    cloud_color="#f2f4f7",
    atmosphere_color="#6fa8ff",
    cloud_amount=0.45,
    cloud_speed=0.02,
    atmosphere=0.35,
    night_lights=0.35,
    sea_level=0.52,
    sun_direction=(1.0, 0.6, 0.8),
    seed=0.0,
)
self.add(SpaceSkybox(), planet)
```

`sun_direction` is the world-space direction from the planet toward the sun.
It is normalized automatically. The surface pattern is attached to the
sphere's own coordinates, so rotating or moving the planet moves the surface
with it. `cloud_speed` moves the clouds with scene time. `seed` changes the
continent layout. `sea_level` moves the coastline: higher values give less
land. `cloud_amount` controls cloud coverage, `night_lights` controls the
warm city lights on the dark side, and `atmosphere` controls the rim glow.

Change parameters while the scene runs with the setters, for example
`planet.set_sun_direction(...)`, `planet.set_cloud_amount(...)`,
`planet.set_sea_level(...)`, `planet.set_seed(...)`, and
`planet.set_colors(ocean_color=..., land_color=..., ice_color=...,
cloud_color=..., atmosphere_color=...)`. They work with updaters and
`planet.animate.set_cloud_amount(...)`. Color arguments accept the same values
as the constructor, so color animations interpolate smoothly between RGB colors:

```python
self.play(
    planet.animate.set_colors(ocean_color="#1b2a6b", land_color="#a8642d")
    .set_cloud_amount(0.75),
    run_time=3,
)
```

`planet.animate.set_*` animations change only the parameters you name. So a
background seed animation and a foreground color animation can run together
without overwriting each other.

`Planet` also accepts the `Sphere` options, including `resolution`.

## Procedural stars

`Star` is a `Sphere` with a procedural star surface shader. It needs no
texture file. Granulation, sunspots, limb darkening, and a rim glow are
formed in the shader:

```python
star = Star(
    radius=1.0,
    temperature=5778.0,
    forced_color=None,
    granulation=0.6,
    activity=0.35,
    rotation_speed=0.05,
    glow=0.35,
    seed=0.0,
)
self.add(SpaceSkybox(), star)
```

`temperature` is the surface temperature in kelvin. It sets the star color
with a blackbody approximation, so cool stars look red-orange, the Sun-like
default looks white-yellow, and hot stars look blue-white. Pass
`forced_color` (or call `star.set_forced_color(...)`) to override the
temperature color, for example `star.set_forced_color("#3dff6e")` for a green
star. Call `star.clear_forced_color()` to return to the temperature color.

`granulation` controls the contrast of the bright convection cells,
`activity` controls how many dark sunspots appear, `rotation_speed` churns
the surface with scene time, `glow` controls the rim glow, and `seed` changes
the surface pattern. The setters `set_temperature`, `set_forced_color`,
`clear_forced_color`, `set_granulation`, `set_activity`,
`set_rotation_speed`, `set_glow`, and `set_seed` work with updaters and
`star.animate.set_*`:

```python
self.play(
    star.animate.set_temperature(12000.0).set_activity(0.5),
    run_time=3,
)
self.play(star.animate.set_forced_color("#3dff6e"), run_time=2)
```

Like `Planet`, `star.animate.set_*` animations change only the parameters you
name, so several can run together without overwriting each other. `Star`
also accepts the `Sphere` options, including `resolution`.

## Background animations

`self.play_bg(...)` starts an animation and returns at once. Later `play` and
`wait` calls move the background animation forward at the same time as the
foreground animation. It takes the same arguments as `self.play(...)`,
including `run_time`, `rate_func`, and `lag_ratio`:

```python
square = Square()
circle = Circle().shift(UP * 2)
self.add(square, circle)

self.play_bg(square.animate.shift(RIGHT * 4), run_time=4)
self.play(circle.animate.shift(DOWN * 2), run_time=1)
self.wait(3)
```

Each timeline frame records the current state of the background animation, so
seeking shows the same in-between states as a render. If `construct` ends while
an animation is still running, the animation jumps to its final state.

## Slides

Mark each slide with `self.add_slide()`. Pass a zone name to move the camera to
that zone at the start of the slide, without a separate `go_to_zone` call:

```python
class Lesson(Scene):
    def construct(self):
        first = self.add_zone("first", move_camera=False)
        first.add(Text("First slide"))
        second = self.add_zone("second", move_camera=False)
        second.add(Text("Second slide"))

        self.add_slide("first")
        self.wait(1)
        self.add_slide("second", camera_direction=OUT, run_time=1.0)
        self.wait(1)
```

`self.add_slide(zone=None, camera_direction=None, run_time=1.0, animate=True, label=None)`
records a slide boundary at the current scene time. If `zone` is given, the
camera moves to that zone with the same options as `go_to_zone`, and
`camera_direction` sets the viewing direction (`OUT` by default). `direction`
is an alias for `camera_direction`. Content before the first `self.add_slide()`
call is kept as an implicit first slide.

Preview the scene as a slide deck with `--slides`:

```sh
uv run phanim --slides path/to/scenes.py Lesson
```

In slides mode the scene builds its timeline off-screen, then the preview starts
with the first slide and pauses at the end of each slide. It does not play the
whole scene before you can navigate. `right` or `space` advances to the next
slide, `left` goes to the previous slide, `home` and `end` go to the first and
last slide, and `[` and `]` also step between slides. A slide with no animation
is shown as a still.

You can also call `self.next_slide()` and `self.previous_slide()` from code.

## Zones and subzones

A zone is a named region of the scene. `self.add_zone(name)` creates one beside
the previous zone and moves the camera to it. The camera views the zone from
`OUT` by default. Add objects with `zone.add(...)` or animate them with
`zone.play(...)`. `self.go_to_zone(name)` moves the camera back to a zone.

A subzone is a smaller region inside a zone. Call `zone.add_subzone(scale, offset)`
with the apparent zoom factor and an offset from the zone origin:

```python
zone = self.add_zone("lesson")
zone.add(Circle(radius=3, color=BLUE))

detail = zone.add_subzone(2.0, RIGHT * 1.5)
detail.add(Dot(color=YELLOW))

self.go_to_subzone(detail)
self.go_to_subzone(zone, "lesson.subzone0")
self.go_to_subzone("lesson", "lesson.subzone0", camera_direction=OUT)
```

`add_subzone(scale=1.0, offset=ORIGIN, name=None, move_camera=True, run_time=1.0, camera_direction=None, direction=None, animate=True)`
creates a `Subzone` group. `scale=2` makes the subzone look twice as large and
moves the camera closer. The camera views the subzone from `OUT` by default.
Pass `camera_direction` (or `direction`) to view it from another direction, like
zones do.

The subzone scales each object you add with `subzone.add(...)` or
`subzone.play(...)` by `1 / scale`. For `scale=2`, the object becomes half its
size. The camera zoom makes it look like the size you wrote. A subzone can
contain more subzones, and their scales multiply. A child of a nested subzone is
scaled by the product of all the scales above it.

`self.go_to_subzone(...)` takes a subzone object or unique name, or a zone name
and a subzone name. It also accepts `camera_direction` (default `OUT`),
`direction`, `run_time` and `animate`. `zone.go_to_subzone(...)` moves to a
subzone of that zone.
Going back to a zone with `go_to_zone` restores the zoom level that zone had
when it was created.

## Post-processing effects

`PostProcessingEffect` is the base class for full-frame GPU effects. Add effects
to the scene in order; each effect reads the previous stage's texture and writes
to a separate output texture. `Bloom` is one implementation, and
`self.add_bloom(...)` remains a convenient shorthand:

```python
bloom = self.add_bloom(threshold=0.6, intensity=1.5, radius=4)
self.add_post_processing_effect(MyPostProcessingEffect(...))
# Later, remove a particular effect:
self.remove_post_processing_effect(bloom)
```

`ShaderPostProcessingEffect` is the public convenience class for custom
single-pass WGSL effects. Its snippet can read or change `color`, and can also
read `uv`, `resolution`, and a four-float `params` vector. You can pass helper
function definitions separately when the shader needs them:

```python
class Invert(ShaderPostProcessingEffect):
    def __init__(self):
        super().__init__(
            "color = vec4f(vec3f(1.0) - color.rgb, color.a);",
        )

self.add_post_processing_effect(Invert())
```

`set_params(...)` updates the uniform vector, and `set_shader_code(...)`
replaces the WGSL snippet. `Posterize` is itself implemented on top of this
class:

```python
posterize = self.add_post_processing_effect(Posterize(levels=4))
posterize.set_levels(6)
```

Effect settings can change while the scene runs, so a `ValueTracker` and an
updater can animate them. Timeline frames save the effect settings, so seeking
restores them too:

```python
bloom = self.add_bloom(intensity=0.0)
bloom_tracker = ValueTracker(0.0)
bloom_tracker.add_updater(lambda t: bloom.set_intensity(t.get_value()))
self.add(bloom_tracker)
self.play(bloom_tracker.animate.set_value(1.5), run_time=2)

posterize = self.add_post_processing_effect(Posterize(levels=2))
level_tracker = ValueTracker(2.0)
level_tracker.add_updater(
    lambda t: posterize.set_levels(round(t.get_value())),
)
self.add(level_tracker)
self.play(level_tracker.animate.set_value(8.0), run_time=2)
```

`Bloom` has `set_intensity`, `set_threshold`, `set_radius`, and `set_params(...)`
for several settings at once. `ShaderPostProcessingEffect` and `Posterize` use
`set_params(...)`, and `get_params()` returns the current four values.
`Posterize.get_levels()` returns the number of color levels.

Run the showcase with:

```powershell
uv run phanim example_scenes.py PosterizeExample
```

For multi-pass effects or custom GPU layouts, subclass `PostProcessingEffect`
and implement `apply(self, camera, source_texture, output_texture)`. Use the
camera's GPU device and queue to render the source into the output. The
framework uses ping-pong textures between effects, so a pass never samples from
the texture it is currently rendering into.

## Style modifiers and themes

`DrawnStyle` adds a jittered second contour, `CartoonStyle` adds a bold
backstroke, and `ColoredPencilStyle` adds clipped pencil hatching to filled
vector shapes. Apply a modifier directly to one object, or use a `Theme` to style
objects added to a scene while that theme is active:

```python
from phanimlib import *

shape = Circle(color=BLUE, fill_opacity=1)
DrawnStyle(roughness=0.02).apply(shape)

class ThemedScene(Scene):
    def construct(self):
        self.set_theme(Theme(
            DrawnStyle(seed=4),
            CartoonStyle(width=7),
        ))
        self.add(Circle(color=YELLOW, fill_opacity=1))
```

For a colored-pencil fill, the solid base fill is transparent by default, so
only the pencil marks show. Set `base_fill_opacity` for a light paper tint, and
set `crosshatch=True` to add a second hatch direction:

```python
shape = Square(color="#F2A36B", fill_opacity=1)
ColoredPencilStyle(
    outline_color="#DED9FF",
    hatch_color="#7B3E35",
    spacing=0.045,
    crosshatch=True,
).apply(shape)
```

### Fill, stroke, and vertex shader styles

`ShaderStyle` inserts WGSL into either the `fragment` or `vertex` stage. Fragment
styles target vector fills/strokes and 3D surface fills. They can read `color`,
world-space `point`, `normal`, `frame.time`, and the four values in
`mob.style_params`, then write the resulting `vec4f` to `color`:

```python
water = Rectangle(width=10, height=5, fill_opacity=1)
WaterShader(frequency=4.2, speed=1.3, foam=0.16).apply(water)

sphere = Sphere(radius=1.5)
WaterShader().apply(sphere)
```

`WaterShaderExample` in `example_scenes.py` shows an animated water fill. To
write a custom `ShaderStyle`, pass a WGSL snippet and optionally select
`target="fill"` or `target="stroke"` and four numeric `params`.

Vertex styles run before projection and can mutate `point` and `normal`. This
lets a style displace geometry over time. Vertex styles work on vector fills,
vector strokes, and 3D surfaces (surface objects have only the fill target):

```python
waves = ShaderStyle(
    "point += normal * (0.22 * sin(point.x * 4.0 + frame.time * 2.0));",
    target="fill",
    stage="vertex",
)
waves.apply(Sphere(radius=2))
```

`VertexShaderStyleExample` in `example_scenes.py` shows the animated surface
displacement:

```powershell
uv run phanim example_scenes.py VertexShaderStyleExample
```

### Animating style parameters

Every style can update its parameters after it has been applied. Use an updater
with a `ValueTracker` to animate them. Seeking in the timeline restores the
style, because the styled mobject data and uniforms are saved in each frame:

```python
water = WaterShader(frequency=4.2, speed=1.3, foam=0.16)
water.apply(shape)
frequency = ValueTracker(4.2)
frequency.add_updater(lambda t: water.set_frequency(t.get_value()))
self.add(shape, frequency)
self.play(frequency.animate.set_value(9.0), run_time=3)
```

`ShaderStyle.set_params((a, b, c, d))` changes the four `mob.style_params`
values on every mobject the style was applied to. `WaterShader` also accepts
named parameters with `set_params(frequency=..., speed=..., foam=...)`, and has
`set_frequency`, `set_speed`, and `set_foam`.

Geometry styles use `set_params(...)` with their constructor names and rebuild
their added decorations:

```python
drawn = DrawnStyle(roughness=0.01)
drawn.apply(shape)
drawn.set_params(roughness=0.06, stroke_width=3.0)

cartoon = CartoonStyle(color=WHITE, width=5)
cartoon.apply(other_shape)
cartoon.set_params(width=12)

pencil = ColoredPencilStyle(spacing=0.08)
pencil.apply(filled_shape)
pencil.set_params(spacing=0.05, crosshatch=True)
```

`CartoonStyle` also has `set_color` and `set_width`. `DrawnStyle` has
`set_roughness`, `set_stroke_width`, `set_opacity`, and `set_color`.
`ColoredPencilStyle` has `set_spacing` and `set_crosshatch`. Geometry styles
rebuild their contour or hatch paths on every change, so animating
`ColoredPencilStyle` costs more than animating a shader style.

Run the water example with:

```powershell
uv run phanim example_scenes.py WaterShaderExample
```

`self.set_theme(None)` stops the theme from applying to future objects; styling
already applied stays on those objects. Run the visual showcase with:

Use `ColoredPencilShowcase` to preview both crosshatched and single-direction fills.

```powershell
uv run phanim example_scenes.py ColoredPencilShowcase
```

## Field lines

`FieldLines` draws curves that follow a vector field, so you can see where a
particle would go. It uses its own deterministic RK4 solver, so the same input
and solver mode always give the same curves. Timeline seeking and repeated
renders stay equal.

The field takes coordinates in the coordinate system, like `VectorField`:

```python
import numpy as np
from phanimlib import *

class DipoleFieldScene(Scene):
    def construct(self):
        axes = Axes(x_range=(-6, 6, 1), y_range=(-4, 4, 1))
        self.add(axes)

        def dipole(coords):
            x = coords[:, 0] - 1
            y = coords[:, 1]
            x2 = coords[:, 0] + 1
            r1 = np.hypot(x, y) ** 3
            r2 = np.hypot(x2, y) ** 3
            return np.stack([
                x / r1 - x2 / r2,
                y / r1 - y / r2,
            ], axis=-1)

        self.play(ShowCreation(FieldLines(
            dipole,
            axes,
            density=1.0,
            color_by_magnitude=True,
            arrow_spacing=1.5,
        )))
```

Main options:

- `seeds` gives the start points as coordinates, one row per curve. Without it,
  a grid over the coordinate ranges is used at `density`.
- `seed_filter` keeps a part of the grid. It takes the coordinates and returns
  a bool mask.
- `step_size` is the length of one step in frame units. Smaller values are more
  accurate and slower. `max_steps` caps the work per curve.
- `max_length` caps the arc length of each curve.
- `min_magnitude_ratio` stops a curve where the field is weak, for example at a
  point charge.
- `bidirectional` moves backwards from the seed too, so the curve crosses it.
- `arrow_spacing` adds small arrows along each curve to show the direction.
  `None` draws none.
- `color_by_magnitude` colors a curve by the field strength, with
  `magnitude_range` and `color_map`. Turn it off to use `stroke_color`.
- `quality` chooses the solver: `"auto"` (default), `"fast"` or `"accurate"`.
  `"auto"` uses `"fast"` only in a live preview window that is not writing a
  movie. Final movie renders and headless use select `"accurate"`. The fast
  mode uses adaptive RK4 steps: larger steps on straight parts and smaller
  steps on tight bends. It may stop a curve a little earlier than accurate mode
  near a point charge. Set `quality="accurate"` if the preview must match the
  final video exactly.

A curve stops at the edge of the coordinate ranges, so give the system ranges
that are large enough for the picture you want.

### Updating field lines in place

When the field changes over time, call `refresh()` from an updater instead of
rebuilding `FieldLines` every frame. It retraces the current field and writes
into the existing line and arrow mobjects:

```python
import numpy as np

offset = ValueTracker(1.5)

def dipole(coords):
    value = offset.get_value()
    x = coords[:, 0] - value
    y = coords[:, 1]
    x2 = coords[:, 0] + value
    r1 = np.hypot(x, y) ** 3 + 1e-6
    r2 = np.hypot(x2, y) ** 3 + 1e-6
    return np.stack([x / r1 - x2 / r2, y / r1 - y / r2], axis=-1)

field_lines = FieldLines(
    dipole,
    axes,
    density=0.5,
    arrow_spacing=1.5,
)
field_lines.add_updater(lambda mob: mob.refresh())
self.add(field_lines, offset)
```

`refresh()` keeps the seed points, point count per line, arrow spacing, arrow
size and style fixed. If you change those options, `refresh()` rebuilds the
drawing once. The arrow pool can grow on the first updates; after it reaches
the largest count it stays fixed and unused arrows are hidden.

## Implicit surfaces

`ImplicitSurface` draws the surface where a function of three variables equals a
level, `f(x, y, z) = level`. It uses marching cubes inside a sampling box and
needs only NumPy. The function must accept NumPy arrays and return the field
values:

```python
import numpy as np
from phanimlib import *

class GyroidScene(ThreeDScene):
    def construct(self):
        def gyroid(x, y, z):
            return (
                np.sin(x) * np.cos(y)
                + np.sin(y) * np.cos(z)
                + np.sin(z) * np.cos(x)
            )

        surface = ImplicitSurface(
            gyroid,
            x_range=(-np.pi, np.pi),
            y_range=(-np.pi, np.pi),
            z_range=(-np.pi, np.pi),
            resolution=32,
            level=0.5,
            color=TEAL,
        )
        self.add(surface)
        self.wait(2)
```

Main options:

- `x_range`, `y_range` and `z_range` are the limits of the sampling box.
- `resolution` is the number of samples along each axis, as an int or an
  `(nx, ny, nz)` tuple. More samples give a smoother mesh and take longer. The
  default is 40.
- `level` is the field value to draw. The default is 0, so `f(x, y, z) = 0`.
- `color`, `shading` and `depth_test` work as they do for `Surface`.

The mobject can be moved, rotated, scaled and faded like any other surface. To
animate the shape, change its parameters from an updater. A `ValueTracker` makes
that animation seekable in the timeline:

```python
tracker = ValueTracker(-0.8)
surface = ImplicitSurface(gyroid, x_range=(-np.pi, np.pi),
                          y_range=(-np.pi, np.pi), z_range=(-np.pi, np.pi),
                          level=-0.8)
surface.add_updater(lambda mob: mob.set_level(tracker.get_value()))
self.add(surface, tracker)
self.play(tracker.animate.set_value(0.8), run_time=4)
```

Other methods are `set_func(func)`,
`set_bounds(x_range=..., y_range=..., z_range=...)`,
`set_grid_resolution(resolution)`, `get_level()` and `get_num_triangles()`.

Extracted meshes are kept in a small in-memory cache, keyed by the sampled field
and the sampling box. Building the same surface again, or returning to a level
already shown, reuses the mesh. `ImplicitSurface.clear_cache()` empties the
cache, and `ImplicitSurface.cache_info()` returns its `size`, `limit`, `hits`
and `misses`.

Run the showcase with:

```powershell
uv run phanim example_scenes.py ImplicitSurfaceExample
```

## Camera keyframes

`camera_keyframe` sets the camera pose at a time on the scene clock. The camera
moves between the poses on a smooth curve. You do not need a `play` call: the
camera moves during any `wait` or animation that covers that time.

```python
class OrbitScene(ThreeDScene):
    def construct(self):
        self.add(SpaceSkybox())
        self.add(Sphere(radius=1.5, color=BLUE))

        height = self.frame.get_height()
        self.camera_keyframe(0.0, theta=-30, phi=70, height=height)
        self.camera_keyframe(3.0, theta=90, phi=45, height=height * 0.7)
        self.camera_keyframe(6.0, theta=210, phi=75, height=height)
        self.wait(6)
```

The arguments:

- `time` is a time in seconds on the scene clock. `None` means the current time.
- `theta`, `phi` and `gamma` are the Euler angles in degrees, as in
  `frame.reorient`. `phi` is the polar angle.
- `center` moves the point the camera looks at. `height` changes the zoom.
- Give only the parts that this keyframe must hold. A part that is not given
  keeps the value of the keyframes around it. A part that no keyframe gives is
  never touched by the track.

How it behaves:

- The pose depends on the scene time alone. A seek in the timeline shows the
  same camera as a render, and a hot reload keeps the same camera.
- Each part is held at its first keyframe value before that time, and at its
  last value after it. The camera does not move before the first keyframe.
- Turns take the shorter way around. To turn a full circle, add a keyframe at
  the half turn, for example 0, 180 and 360 degrees.
- Keyframes can be given in any order. Two keyframes cannot share a time.
- The track moves the camera on every frame, so do not move the frame by hand
  or with `add_ambient_rotation` in the same stretch of time. Use
  `clear_camera_keyframes()` to stop the track.

## Camera follow

`camera_follow` moves the camera to a mobject and keeps it centered on that
mobject while the mobject moves. It returns a handle. Call `stop()` on the
handle, or `stop_camera_follow()`, to stop following:

```python
planet = Planet(radius=1.0)
self.add(SpaceSkybox(), planet)
follow = self.camera_follow(planet, distance=4.0, run_time=1.5)
self.play(planet.animate.shift(RIGHT * 3), run_time=3)
follow.stop()
self.play(planet.animate.shift(LEFT * 3), run_time=2)
```

The arguments:

- `target` is the mobject to follow.
- `distance` is the distance from the target to the camera. The zoom is set to
  match it. When None, the current zoom is kept.
- `run_time` is the time of the move toward the target. `animate=False` snaps
  the camera there at once.
- `direction` points from the target toward the camera, as in `camera_face`.
  None keeps the current viewing direction.

The approach tracks the target even if the target moves, so the camera does not
snap onto it at the end. Starting a new follow stops the previous one. The
follow is an updater on the camera frame, so timeline snapshots restore it and
seeking keeps the camera on the target.

## Preview and hot reload

Start a scene without `-w` to open the interactive preview:

```sh
uv run phanim path/to/scenes.py MyScene
```

Saving the scene file restarts the preview. The saved code must compile; if it has a syntax error, the current preview stays open until you save a valid edit.

The preview timeline supports play/pause (`space` or `p`), rewind (`0` or `home`), left/right seek, frame step (`,` and `.`), and segment navigation (`[` and `]`). Audio added with `self.add_sound(...)` follows timeline playback and seeking.

## Render a video

Pass `-w` to write a movie instead of opening the preview. Quality flags such as `-l` (low) and `-m` (medium) can be added as needed.

```sh
uv run phanim -w path/to/scenes.py MyScene
```

Rendered files are written under the configured output directory (by default, `videos/`).
