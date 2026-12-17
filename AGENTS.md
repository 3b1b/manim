# AGENTS.md
Notes for a new chat that works on this repository. Read this file first, then
`STRUCTURE.md` for the file-by-file map (might be updated, take with a gain of salt).

## What this project is

`phanim` is a fork of Grant Sanderson's ManimGL (3b1b/manim). It adds features that improve the 3D and physics animation experience and visuals, including a timeline, hot reload, audio sync, zones, styles and themes with shaders, a skybox,
post-processing, and Typst text.

The most important differences are the timeline and the modified lighting pipeline.
These are the biggest features and therefore the most prone to have bugs caused by them.

Three names are easy to mix up:

| Thing | Value |
| --- | --- |
| Repository and project | `phanim` |
| Import name (the package) | `phanimlib` |
| Name on PyPI (the distribution) | `phanimgl` |
| Commands | `phanim`, `phanim-render` |

`phanimgl` is used because `phanim` on PyPI already belongs to another person.

## CORE PRINCIPLES
- This project should serve as an EASY to use and FAST (as in low time to develop animations!!) way to make 3D cinematic-looking physics animations. Therefore, APIs should be simple to write and read, but they should be optionally deep and customizable. Low skill floor, high skill ceiling.
- Users should be able to develop their own styles of video, hence, the library should be expandable.
- It should be easy to prototype: hot reload as fast as humanly possible. Everything as close to realtime as possible.
- It should allow for making *cohesive* and *rich* animations, not generic or repetetive ones. This should be a tool for people wanting to teach hard concepts in a visual manner, rather than a tool to make viral instagram reels.
- The project should be thought of as a game engine. 

## Environment

- Python 3.12 or newer. `.python-version` says `3.12` and `requires-python` is
  `>=3.12`.
- The package manager is `uv`. The machine is Windows, and terminal commands
  run in Git Bash.
- Bare `python` and `python3` are the Microsoft Store stub, so they fail. Use
  `uv run python`, `uv run phanim`, or `.venv/Scripts/python.exe`.
- The Rust stable toolchain is pinned to 1.97.1 in `rust-toolchain.toml`.
  `uv sync` builds the PyO3 extension `phanimlib._phanim` with maturin.
  End users of binary wheels do not need Rust.

```sh
uv sync --extra typst      # make .venv, build extension, install this checkout
uv run phanim example_scenes.py OpeningManimExample
uv run python -m phanimlib example_scenes.py OpeningManimExample
cargo test --workspace
cargo clippy --workspace --all-targets -- -D warnings
cargo fmt --check
```

- Plain `uv sync` removes the `typst` extra. Add `--extra typst` to keep Typst
  objects working.
- If `uv sync` leaves the environment without the `phanim` command, run
  `uv sync --extra typst --reinstall-package phanimgl`.
- `uv run` changes whenever `pyproject.toml` or `uv.lock` changes. After you
  edit either file, commit `uv.lock` too. CI runs `uv lock --check`.

## What runs where

- `phanimlib/__main__.py` is the command line. `extract_scene.py` loads the
  scene file and picks the scene class.
- `phanimlib/scene/scene.py` holds the main `Scene` class: play, wait, add,
  camera, zones, themes, sound, reload. Most behaviour changes start here.
  It is 1405 lines, so find the method before you edit.
- `phanimlib/__init__.py` re-exports the public API for `from phanimlib import
  *`. Export a new public class here.
- `phanimlib/shaders/*.wgsl` are loaded at run time. The Python side lives in
  `phanimlib/renderer/`. Change both together.
- Package data is configured under `[tool.maturin] include` in `pyproject.toml`;
  it keeps `*.wgsl`, `*.yml` and the inserts inside the wheel and sdist.
- `phanimlib/_engine/` holds backend selection and capability flags.
  `core_enabled()` controls the phase 1 wrappers in `space_ops`, `bezier`,
  `color`, `shader_source` and `uniform_block`; they call Rust when the
  extension is present unless `PHANIM_ENGINE=python`. `_engine/layout.py`
  builds structured-dtype descriptors and shares WGSL layout code generation.
  `field_lines` and `implicit_surface` resolve to Rust by default when the
  extension is present; `PHANIM_ENGINE=python` forces the reference path.
  `_engine/expr.py` lowers simple field functions to Rust IR and falls back
  to callback evaluation for unsupported Python constructs. See `PLAN.md`
  for what is finished in each phase.
- `crates/phanim-core/` is pure Rust with no Python or GPU dependency. It
  holds shared math, bezier, color and layout modules (`math`, `bezier`,
  `color`, `layout`, `error`), field-line tracing (`field_lines`), marching
  cubes (`implicit`), and other shared numerics. `crates/phanim-expr/`
  evaluates the expression IR; `crates/phanim-python/` holds the PyO3 bindings
  for `phanimlib._phanim`, including shared NumPy array, error-mapping and
  panic-guard helpers in `bridge.rs`. Its `extension-module` feature is
  enabled by maturin, so plain `cargo test --workspace` needs no Python link.
- Shader or Python constant pairs must agree by hand. See `BUGS.md`, S-10.

`STRUCTURE.md` has the full file map and a table of "where to make common
changes".

## Tests

The tests use `unittest`, not `pytest`. There is no pytest config and no dev
dependency group. `.github/workflows/build.yml` runs Rust checks, the CPU
suite on three OSes, and the wheel matrix.

```sh
uv run python -m unittest discover -s tests
```

139 tests, about a minute on a development machine; golden render tests run
only when a GPU adapter, recorded PNGs, and optional tools (Typst, LaTeX) are
present. Sources:

- `tests/test_timeline.py`
- `tests/test_sounds.py`
- `tests/test_space_ops.py`
- `tests/test_coordinate_systems.py`
- `tests/test_field_lines.py`
- `tests/test_camera_keyframes.py`
- `tests/test_camera_follow.py`
- `tests/test_implicit_surface.py`
- `tests/test_planet.py`, `tests/test_star.py`
- `tests/test_typst.py`
- `tests/test_style_postprocess_animation.py`
- `tests/test_public_api.py` (fixture in `tests/fixtures/public_api.json`,
  regenerate with `tests/tools/record_public_api.py` only for deliberate API
  changes)
- `tests/test_core_math.py` (Math/bezier/color/layout differential,
  array/GIL and panic-guard tests)
- `tests/test_engine_info.py`
- `tests/test_engine_expr.py`
- `tests/test_golden_renders.py` (goldens in `tests/goldens/`, recorded with
  `tests/tools/make_goldens.py`)

`tests/parity.py`, `tests/golden_scenes.py` and `tests/tools/` hold test helpers.
Benchmarks live in `benchmarks/`; run `uv run python benchmarks/run_benchmarks.py`
to compare against `benchmarks/baseline_python.json`.

Other files in `tests/` are manual checks: `preview_window.py`,
`render_compare.py`, `readback.py`, `bounding_box.py`, `surface_order.py`.
They open a window or a GPU device, so do not run them in a chat.

`BUGS.md` lists known bugs and slow paths that are still open. Do not report
them as new findings.

## Test files
- `example_scenes.py` is the project example scene file, used to showcase features. Change it only when the task
  needs it. It is also the working API reference.
- `test.py`, `test.wav` and `skybox.png` are untracked or ignored scene assets
  for local preview testing. Do not delete or otherwise modify them unless explicitly requested.

## Release and publishing

Do not release and publish anything unless explictly requested.
Also, do not make git commits, unless explicitly requested. 
It is expected that the user will do these procedures manually.

In case of a EXPLICIT REQUEST to release or publish:

```sh
uv version --bump alpha    # 0.1.0a3 -> 0.1.0a4
uv lock
```

Then commit, and publish a GitHub Release with the tag equal to the version
(`0.1.0a3`, no `v` prefix). `.github/workflows/publish.yml` runs on a
published release only. A tag push alone starts nothing.

- The workflow builds per-interpreter wheels for CPython 3.12-3.14 on
  Windows/macOS/Linux plus an sdist, then uploads with `uv publish`.
- It uses PyPI trusted publishing. There is no token and no secret. The
  publisher on PyPI must name owner `jxqu3`, repository `phanim`, workflow
  `publish.yml`, environment `pypi`.
- Do not add a `License ::` classifier. `license = "MIT"` plus that classifier
  makes the build fail on setuptools 77 and newer.
- PyPI never replaces a file. Every upload needs a higher version. A failed
  run can be re-run for the same version, if no file reached PyPI.
- A `missing credentials` error after a trusted publishing error means the
  first error is the real one.
- On PyPI today: `0.1.0a1`, `0.1.0a3`. PyPI `phanim` is someone else's project.
- Tags made through the GitHub release page are not in a local clone until you
  run `git fetch --tags`.

## Names that must not be renamed

These still say `manim` on purpose. A rename breaks the code or the docs:

- `manim_config` and `get_manim_dir()`
- the cache directories `manim` and `manim_downloads`
- the `manimgl_assets` CDN URLs in `docs/source/conf.py`
- the upstream links in `README.md` and `USAGE.md` that point to 3b1b

## Documentation

`docs/` is a hand-written Sphinx project. It uses no autodoc, so it needs no
runtime dependencies.

```sh
pip install -r docs/requirements.txt
cd docs && make html
```

`make` needs a Unix shell; on Windows use `docs/make.bat` in cmd, or run
`sphinx-build -b html docs/source docs/build/html`. The deploy step uses the
`DOC_DEPLOY_TOKEN` secret, and `docs.yml` runs only when `docs/**` changes.

## Work rules

- Do not commit, tag, push or publish unless the user asks.
- `dist/`, `build/`, `videos/` and `latex_cache/` are build output. Leave them
  out of commits.
- Match the style of the nearest code. Keep new behaviour beside the closest
  existing feature.
- When a there's a big feature or process involved, write a detailed step by step plan in PLAN.md, and ask the user to revise it and confirm.
- Update the status at the top of `PLAN.md` after every phase gate.

# After doing a change

If a new feature is implemented, document superficial instructions for its usage in USAGE.md. Only if asked to, make a showcase scene in example_scenes.py. 
Changes to the project structure should also introduce an update to STRUCTURE.md
When new behaviour that is important to keep in mind for future changes is introduced, add it to the next section

# Behavioural notes and side effects

- `ImplicitSurface` is a `Surface` whose shader resolution stays `(0, 0)`. That is
  the triangle-list mode of `surface_mesh.wgsl`: each record is one triangle
  corner and `verts_per_record = 1`. Its own sampling grid lives in
  `grid_resolution`, not in `uniforms["resolution"]`. Do not set the uniform to
  the sampling resolution or the shader will read the triangle data as a grid.
- Extracted implicit meshes are kept in a class-level bounded cache on
  `ImplicitSurface`, keyed by a hash of the sampled field and the sampling box.
  Anything that changes the extraction inputs must be included in `_mesh_key`.
- Style modifiers remember the targets they were applied to in `_targets`, a
  weak dictionary. `set_params` updates shader style uniforms in place and
  rebuilds geometry style decorations. Decorations added by a geometry style
  must be marked with `_mark_decoration` (or carry `_style_modifier_ref`) so a
  refresh removes only its own children and does not duplicate them. Style
  signatures ignore underscore attributes. Each `ShaderStyle` on one mobject gets
  its own four-float uniform slot: slot 0 is `style_params`, further slots are
  rows of `style_params_extra` (see `STYLE_PARAM_SLOTS`). The style rewrites its
  snippet's `mob.style_params` to the slot it claimed. Two shader styles cannot
  share one shader target and stage on the same mobject; applying a second one
  raises `ValueError`. Slot ownership is kept in `_shader_style_slots` and
  `_shader_style_owners` and is copied by `Mobject.copy` and `become`.
- `VideoSource._sources` is a weak-value cache keyed by path. A source closes its
  `av` container when no mobject holds it, and `Gpu.drop_images` calls
  `VideoSource.clear()` with the texture caches so scene reload releases open
  files.
- Post-processing settings are not mobjects, so `SceneState.effect_states`
  saves them separately through each effect's `_timeline_state()` and
  `_restore_timeline_state(state)`. New effects with animatable settings must
  implement both methods or timeline seeking will not restore them. Style
  settings need no extra snapshot because they live in mobject uniforms and
  data, which `SceneState` already copies.
- `Scene.play_bg(...)` starts background animations and returns at once. They
  advance only inside `play`, `wait`, and `update_frame` through
  `_progress_background_animations(dt)`, so any new frame loop must call it too.
  `Scene.run()` calls `_finish_background_animations()` before
  `timeline.finish_recording()`, so an animation still active when `construct`
  ends jumps to its final state. Timeline seeking relies on per-frame mobject
  snapshots, not on animation timers.
- Typst layout is cached in `_typst_layout(text, preamble)` as simplified SVG.
  `Typst` defaults `color` to `None`, so `#text(fill: ...)` in the Typst source
  is kept; an explicit `color` or `fill_color` overrides every fill. The SVG
  simplifier registers the default SVG namespace so it does not emit `ns0:`
  tags. `Typst` keeps geometry in Typst units (`height = None`) and scales by
  `font_size` against the cached `"0"` reference height, so it does not parse
  the SVG once more just to measure height. It imports path-only simplified
  SVGs with `_typst_mobjects_from_svg`; unsupported SVG features fall back to
  `SVGMobject.mobjects_from_svg_string`. Glyph paths use `_svg_path_to_points`,
  which batches cubic approximation and stores results in `RAW_PATH_TO_POINTS`
  before transforms. `timeline.suspend_audio()` and `timeline.resume_audio()`
  are the public hooks `suspend_preview_audio_during_typst_work` uses.
- `FieldLines` caches an affine coordinate mapping when the coordinate system is linear (`_affine_mapping`); nonlinear systems fall back to `c2p` and `p2c`. Integration keeps only active rows, reuses the RK4 first stage, batches forward and backward directions together, and writes to preallocated path buffers when small enough. `quality` is resolved at construction: `"auto"` picks `"fast"` only when `manim_config.run.current_scene` has a window and `file_writer.write_to_movie` is false; headless and movie renders stay `"accurate"`. The accurate solver path must stay unchanged. The fast solver is adaptive RK4: max step 0.5, min step 0.01, initial step 0.1, target turn 10 degrees, stop at turn over 40 degrees or a next step at the minimum, and a length budget of `step_size * max_steps` capped by `max_length`. `integrate(step)` stays fixed-step; `line_paths()` uses the selected solver.
  Lines have one fixed slot per seed with `2 * max_points_per_line - 1` points. Refresh smooths the real anchors, pads the array tail by repeating the last point, and writes points, single-subpath ranges (once), colors and widths directly. Stroke widths and colors are fixed fields and skipped when unchanged; tapered widths depend on the real path length. Hidden slots have zero stroke alpha and collapsed points and are not rewritten while hidden. Arrows share a growing pool; the pool never shrinks, active arrows are written directly as points plus `fill_rgba`/`fill_rgba_end` (no per-arrow `rgb_to_color`), and extra arrows are hidden with zero fill alpha. Magnitude colors use a cached colormap and one batch gradient call; auto `magnitude_range` and `min_magnitude` are recomputed on refresh to match a fresh build. Scratch arrays live in `_buffers` so timeline copies do not copy them. `refresh()` assumes fixed seeds, point count, arrow options and style; a changed fixed option triggers a full `draw_lines()` rebuild. Timeline restore can trim or extend the arrow pool, so `refresh()` syncs its visibility list to `len(self.arrows.submobjects)` before writing.
- Zones and subzones live in `Zone.subzones`. A `Subzone` is a `Zone` with `parent`, `scale` and `view_height`. `add_subzone(scale, offset)` places its origin at the parent origin plus `offset` and stores `view_height = parent.view_height / scale`, so nested subzones multiply their scale. `go_to_subzone` moves the camera to the subzone center and uses that stored height; it uses the same direction alignment as `camera_face`, with `OUT` as the default viewing direction. `add_zone` and `go_to_zone` also default to viewing from `OUT`. `Subzone.add` (and `play` when it adopts new targets) scales each new child by `1 / total_scale`, where `total_scale` is the product of the subzone's scale and its parent subzones' scales, before shifting it by the subzone offset. `go_to_zone` restores the zone's saved `view_height`. Keep `Zone.subzones` shallow-copied in `Zone.copy` so timeline snapshots do not share the dictionary, and preserve `subzones` in `Zone.become`.
- `Scene.camera_follow(target, distance=..., run_time=..., animate=..., direction=...)` adds one updater on `self.frame`. That updater both eases the pose from a saved start frame to a saved end frame (using `scene.time - start_time` and `smooth`) and moves the frame center toward `target.get_center()` with the same eased alpha, so a moving target is tracked during the approach and never snaps at the end. It runs in `update_mobjects`, after background animations, and is a plain frame updater, so timeline snapshots record it and seeking restores it. The approach duration is advanced by a no-op `Animation` on the frame played with `run_time`. `distance` sets the end frame height to `2 * distance * tan(fovy / 2)` so the implied camera location is that far from the target. `camera_follow` returns a `CameraFollow` handle; `handle.stop()` or `Scene.stop_camera_follow()` removes the updater. Starting a new follow stops the previous one.
- `Planet` is a `Sphere` with `shader_file = "planet.wgsl"`. Its shader derives the local sphere direction from the surface grid indices (`mob.resolution`), not from world `point` or `normal`, so the procedural surface stays attached to the planet when the mobject is rotated or moved. It ignores scene lights and uses its own `sun_direction` uniform. Its extra uniforms live in `Planet.uniform_dtype`, so timeline snapshots restore them with the rest of the mobject uniforms. `Planet.animate` returns a `_PlanetAnimateBuilder`: chains of `set_*` calls build a `_PlanetUniformAnimation` that interpolates only the changed uniform fields (for example `seed` or the color vectors) and leaves points, other uniforms and other active animations alone; this lets a `play_bg` seed animation and foreground color animations run together. Any non-`set_*` method falls back to the standard `_AnimationBuilder`/`MoveToTarget` path.
- `Star` is a `Sphere` with `shader_file = "star.wgsl"` and the same local-direction-from-grid-indices trick as `Planet`. Its color comes from a blackbody approximation of `temperature` in the shader, blended with `forced_color` by `use_forced_color` (0 or 1), so temperature and forced-color animations stay visible and can blend. `Star.animate` uses the shared `_ParamAnimateBuilder`/`_ParamUniformAnimation` (same as `Planet`) so `set_*` chains only touch their own uniforms. Its extra uniforms live in `Star.uniform_dtype`.
- `Scene.camera_follow(...)` calls `stop_camera_follow()` first, so starting a follow on a new target automatically stops the previous follow. Tested in `tests/test_camera_follow.py`.
- Slides live in `SceneTimeline.slides`. `Scene.add_slide(...)` marks a boundary
  before moving the camera to the given zone. Each `Slide` stores its own
  `end_state` snapshot, so still slides that share one scene time can be shown
  without extra timeline frames. `--slides` sets `Scene.slides_mode`; playback
  pauses at each slide's `end_time`, and slide keys use
  `SceneTimeline.show_slide`, `next_slide` and `previous_slide`. While
  `timeline.is_live` is true, slides mode skips preview drawing and pacing in
  `draw_frame`, so `construct()` records the timeline quickly and the preview
  enters presentation directly in `Scene.interact()`.
 