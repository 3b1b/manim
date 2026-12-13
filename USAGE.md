# Using this ManimGL fork

This repository is a local, editable installation of ManimGL. It requires Python 3.10 or newer. The examples below use Python 3.12.

## System requirements

- [FFmpeg](https://ffmpeg.org/) is required to write video files.
- LaTeX is optional and is needed for `Tex` objects.
- Typst is optional and is needed for `Typst` and `MathTypst` objects.
- Linux users need Pango and its development headers for text rendering (for Debian or Ubuntu: `sudo apt install ffmpeg libpango1.0-dev`).
- The interactive preview needs a working graphics driver. Timeline audio playback uses the system's default audio output device.

## Install this checkout with `uv`

Install [`uv`](https://docs.astral.sh/uv/getting-started/installation/) if it is not already available. From the repository directory, create a virtual environment and install this checkout in editable mode. Editable mode means changes to this checkout are used directly by the environment.

### Windows PowerShell

```powershell
uv python install 3.12
uv venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -e .
```

To enable Typst as well, install the optional extra instead:

```powershell
uv pip install --python .venv\Scripts\python.exe -e ".[typst]"
```

Run ManimGL through that environment:

```powershell
uv run --no-project --python .venv\Scripts\python.exe -m manimlib example_scenes.py OpeningManimExample
```

### macOS and Linux

```sh
uv python install 3.12
uv venv --python 3.12
uv pip install --python .venv/bin/python -e .
```

To enable Typst as well, install the optional extra instead:

```sh
uv pip install --python .venv/bin/python -e '.[typst]'
```

Run ManimGL through that environment:

```sh
uv run --no-project --python .venv/bin/python -m manimlib example_scenes.py OpeningManimExample
```

You can replace `example_scenes.py OpeningManimExample` with the path to your scene file and the scene class name. To see all command-line options, add `--help`.

## Typst text and math

After installing the `typst` extra, use `Typst` for regular Typst markup and
`MathTypst` for math. Both compile to vector shapes and can be animated like
other mobjects:

```python
from manimlib import *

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
uv run --no-project --python .venv\Scripts\python.exe -m manimlib example_scenes.py SpaceSkyboxExample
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
uv run --no-project --python .venv\Scripts\python.exe -m manimlib example_scenes.py PosterizeExample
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
from manimlib import *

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
uv run --no-project --python .venv\Scripts\python.exe -m manimlib example_scenes.py VertexShaderStyleExample
```

Run the water example with:

```powershell
uv run --no-project --python .venv\Scripts\python.exe -m manimlib example_scenes.py WaterShaderExample
```

`self.set_theme(None)` stops the theme from applying to future objects; styling
already applied stays on those objects. Run the visual showcase with:

Use `ColoredPencilShowcase` to preview both crosshatched and single-direction fills.

```powershell
uv run --no-project --python .venv\Scripts\python.exe -m manimlib example_scenes.py ColoredPencilShowcase
```

## Preview and hot reload

Start a scene without `-w` to open the interactive preview:

```sh
uv run --no-project --python .venv/bin/python -m manimlib path/to/scenes.py MyScene
```

On Windows, use `.venv\Scripts\python.exe` instead of `.venv/bin/python` in the command. Saving the scene file restarts the preview. The saved code must compile; if it has a syntax error, the current preview stays open until you save a valid edit.

The preview timeline supports play/pause (`space` or `p`), rewind (`0` or `home`), left/right seek, frame step (`,` and `.`), and segment navigation (`[` and `]`). Audio added with `self.add_sound(...)` follows timeline playback and seeking.

## Render a video

Pass `-w` to write a movie instead of opening the preview. Quality flags such as `-l` (low) and `-m` (medium) can be added as needed.

```sh
uv run --no-project --python .venv/bin/python -m manimlib -w path/to/scenes.py MyScene
```

Windows command:

```powershell
uv run --no-project --python .venv\Scripts\python.exe -m manimlib -w path\to\scenes.py MyScene
```

Rendered files are written under the configured output directory (by default, `videos/`).

## Install into an existing `uv` environment

If you already have a virtual environment managed by `uv`, install the checkout into it with:

```sh
uv pip install --python /path/to/your/venv/bin/python -e /path/to/phanim
```

On Windows, the interpreter path is typically `C:\path\to\venv\Scripts\python.exe`. Replace `/path/to/phanim` with this repository's directory.
