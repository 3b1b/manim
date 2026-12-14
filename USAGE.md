# Using this ManimGL fork

This repository is a local, editable installation of ManimGL. It requires Python 3.12 or newer.

## System requirements

- [FFmpeg](https://ffmpeg.org/) is required to write video files.
- LaTeX is optional and is needed for `Tex` objects.
- Typst is optional and is needed for `Typst` and `MathTypst` objects.
- Linux users need Pango and its development headers for text rendering (for Debian or Ubuntu: `sudo apt install ffmpeg libpango1.0-dev`).
- The interactive preview needs a working graphics driver. Timeline audio playback uses the system's default audio output device.

## Install

This is a Python project. Its metadata and dependencies live in `pyproject.toml`, and the exact versions live in `uv.lock`. [`uv`](https://docs.astral.sh/uv/getting-started/installation/) reads both files and builds the environment for you. It needs Python 3.12 or newer, and `uv` can download that Python for you.

From the repository directory, run one command:

```sh
uv sync
```

This makes `.venv`, installs the dependencies at the versions in `uv.lock`, and installs this checkout in editable mode. Editable mode means changes to this checkout are used directly by the environment.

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

`pip` works too. In an environment with Python 3.12, run `pip install -e .`.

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
shader. `SpaceSkyboxExample` demonstrates it with a planet:

```powershell
uv run phanim example_scenes.py SpaceSkyboxExample
```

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
particle would go. It uses its own RK4 solver and a fixed step, so the same scene
always gives the same curves. Timeline seeking and repeated renders stay equal.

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

A curve stops at the edge of the coordinate ranges, so give the system ranges
that are large enough for the picture you want.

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
