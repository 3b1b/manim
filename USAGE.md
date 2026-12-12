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
