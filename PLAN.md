# Plan: Rewrite the Phanim engine in Rust

Status: **approved; phase 0 complete; phase 1 complete; phase 2 in
progress.** Phase 1 (shared Rust math, bezier, color and layout modules;
NumPy/PyO3 bridge with error mapping and panic guards; Python wrappers with
Python fallback and shared layout descriptors) is implemented and tested
against the Python/SciPy/colour references within 1e-9. Phase 2A
(expression compiler), 2B (FieldLines tracing via persistent Rust state and
Python facade; line/arrow writes are still Python) and 2C (ImplicitSurface
sampling, marching cubes and mesh-key parity) are implemented and checked
locally against the Python reference. The phase 2 bindings now share the
phase 1 core error/panic bridge and math/bezier/color wrappers. Phase 2D and
2E are not started, so the phase 2 gate is not passed yet. Phase 0 local gate checks
passed earlier (full test suite, extension import, `cargo test`,
`cargo fmt --check`, `cargo clippy`, local wheel and sdist build, recorded
golden PNGs, baseline benchmarks). CI workflows were added but have not run on
GitHub yet. No git commits, tags, pushes or releases are part of this plan
unless the user asks for them separately.

Read `AGENTS.md` and `STRUCTURE.md` before touching code. This plan follows the
"Engine rewrite to Rust" section of `ROADMAP.md`: the engine becomes Rust, the
Python API for writing scenes stays, the change is gradual (slow paths move to
Rust first, not one big rewrite), and performance must improve.

---

## 1. Goal and scope

### 1.1 What "the engine" means here

The **engine** is everything that runs a scene once the user's Python code has
described it:

- numeric kernels (vector/bezier math, geometry operations, field-line tracing,
  implicit-surface extraction, path/geometry smoothing, later physics);
- the GPU renderer (device, buffers, materials, grouping, bundling, render
  passes, post-processing, frame readback);
- timeline snapshot storage, comparison and restore;
- the window/present/input host;
- storage of mobject geometry/uniform data and the per-frame draw list;
- text and graphics import: Typst compilation, LaTeX compilation and
  dvisvgm conversion, SVG parsing, and conversion of paths into curve data
  returned to Python.

The **Python API** stays:

- scene files, `Scene` / `InteractiveScene` subclassing and lifecycle,
  `construct()`, `play`, `wait`, `play_bg`, slides, zones, themes, styles;
- `Mobject`, `VMobject`, geometry/shape classes, `Animation` classes, updaters,
  `always_redraw`, camera helpers, `ValueTracker`, event handlers;
- CLI/config, scene loading, hot reload, module loading;
- the user-facing text and graphics classes (`Text`, `Tex`, `Typst`,
  `MathTypst`, `SVG`), which build their mobjects from the curve data the Rust
  import pipeline returns (glyph/cell grouping, selection, coloring and
  transforms stay in Python); `Text` keeps Pango rendering in Python unless
  moved later;
- audio decoding/playback, video decoding via `av`, IPython embedding;
- user extension points: custom `Mobject` subclasses with their own
  `data_dtype` / `uniform_dtype` / WGSL, custom `ShaderStyle` snippets,
  custom `PostProcessingEffect` shaders, custom `SceneState`-restorable
  attributes.

Porting the engine does **not** mean porting the Python class hierarchy or
user-facing scene semantics to Rust. Python remains the scene-authoring layer;
Rust replaces the expensive runtime behind it.

### 1.2 Success criteria

1. **Feature parity.** Every feature reachable through the current public API
   works through the Rust engine. Results may differ numerically in the last
   bits or by documented tolerances, but pictures and timelines are equivalent.
2. **Python API compatibility.** Existing scenes in `example_scenes.py`,
   `test.py` (manual), `tests/`, and typical user scenes keep working with the
   same imports, class names, constructors, methods, return values and numpy
   array behaviour. Breaking changes are allowed only where unavoidable, and
   each one is listed in a "Breaking changes" section of the change that makes
   it (see section 4).
3. **Performance improves** on the paths the roadmap calls out:
   - Field lines, dipole example: fast mode ~21 ms -> 1-3 ms; accurate mode
     ~89 ms -> 5-10 ms; moving-dipole preview reaches >= 30 fps (<= 33 ms per
     frame end-to-end in the live preview).
   - Implicit surface rebuilds, renderer per-frame CPU work, timeline snapshot
     and seek cost, and per-mobject Python overhead all measurably improve.
4. **Existing tests keep passing** (CPU-only `unittest` suite, no GPU needed),
   plus new differential, golden-image, API-compatibility and benchmark checks.
5. **No hard GPU requirement at import time.** `from phanimlib import *` and
   unit tests work headless; GPU device creation stays lazy.
6. **Extensibility survives.** Custom shaders, styles, dtypes and mobject
   subclasses work through the Rust renderer without editing Rust.

### 1.3 Out of scope for this rewrite

These are roadmap items enabled or helped by the rewrite, not part of reaching parity.
Each gets its own plan after this one lands (see phase 7):

- deterministic physics layer (`PhysicsWorld`, bodies, springs, collisions);
- GPU-accelerated `FieldLines` / expression-to-WGSL;
- physically based rendering and glTF import;
- new interactivity API, optics mobjects, chemistry/astronomy mobjects;
- moving CLI/audio/video decoding into Rust (Typst, LaTeX and SVG import
  are in scope, phase 2E);
- new visual features or redesigning animation semantics.

---

## 2. Roadmap requirements mapped to this plan

| Roadmap requirement | Where handled |
| --- | --- |
| Keep the Python API for scene development | Sections 4, 5; every phase |
| Rewrite gradually, slow functions first | Phases 0-2 ship first and independently; phases 3-6 follow behind feature flags |
| Rewrite `FieldLines` calculation in Rust; fast 21 ms -> 1-3 ms, accurate 89 ms -> 5-10 ms; realtime field lines | Phase 2A-2B |
| Convert Python field functions to a form Rust can run (simple expression parser) | Phase 2A (`phanim-expr`), with callback fallback |
| Physics-based rendering becomes easier | Renderer is a standalone Rust wgpu crate with extensible materials/shaders (phase 3) |
| Deterministic physics layer later | Rust core owns fixed-step simulation, snapshots and timeline (phases 4, 7) |
| GPU-accelerated complex mobjects later | Expression IR is designed so it can also lower to WGSL (phase 2A, 7) |
| Library stays extensible though harder to extend | Shader/WGSL + dtype descriptors stay data-driven; custom Python subclasses still work |

---

## 3. Current baseline (what we are replacing)

- Python package `phanimlib/` (~33k lines of Python). Hot areas:
  - `mobject/vector_field.py` (`FieldLines`, `VectorField`, `StreamLines`);
  - `mobject/implicit_surface.py` (own NumPy marching cubes with its own
    256-case table, plus an LRU mesh cache; it does not use `isosurfaces`);
  - `mobject/types/vectorized_mobject.py`, `mobject/mobject.py`,
    `mobject/types/surface.py`, `utils/bezier.py`, `utils/space_ops.py`;
  - `renderer/` (`gpu.py`, `drawing.py`, `renderer.py`, `material.py`,
    `pipeline.py`, `shared_buffer.py`, `uniform_block.py`, `shader_source.py`,
    `postprocess.py`, `texture.py`, `lighting.py`) built on wgpu-py;
  - `scene/timeline.py` and `scene/scene.py` `SceneState` (per-frame full
    Python copies and array comparisons, `BUGS.md` P-02);
  - `window.py` on GLFW + rendercanvas with a manually pumped event loop
    (`glfw_window` is only used inside `window.py`; `window.canvas.set_title`
    is called from `__main__.py` and `scene.py`);
  - `camera/camera.py` (targets, `FrameStream` readback, post-processing chain);
  - text/graphics import: `utils/typst_file_writing.py`,
    `utils/tex_file_writing.py`, `mobject/svg/svg_mobject.py`,
    `mobject/svg/typst_mobject.py`, `mobject/svg/tex_mobject.py`,
    `mobject/svg/string_mobject.py` (Python compilation, XML/SVG parsing and
    path conversion; near-realtime but not realtime).
- WGSL shaders live in `phanimlib/shaders/` (`*.wgsl` and `inserts/*.wgsl`).
  Python assembles final WGSL from numpy dtypes (`data_layout_code`,
  `uniform_block_code`) and inserts; custom styles rewrite snippets.
- Shader/data layout contract: each mobject defines `data_dtype` and
  `uniform_dtype` numpy structured dtypes; `StructuredArray` carries a
  `version` integer; mobjects store `data`, `uniforms`, `textures`,
  `shader_file`, `shader_code_replacements`, `drawing_class`.
- Known CPU bottlenecks to fix along the way (`BUGS.md`): P-01 colored-pencil
  hatching, P-02 full-copy snapshots every frame, P-03 uniform-buffer rescan,
  P-04 per-frame `resolve` walk, P-05 overlay number rebuilds, P-06 one encoder
  per post-processing pass, P-07 overlay draw cost.
- Baseline test command: `uv run python -m unittest discover -s tests`.
  The CPU `tests/test_*.py` modules are `test_timeline`, `test_sounds`,
  `test_space_ops`, `test_coordinate_systems`, `test_field_lines`,
  `test_camera_keyframes`, `test_implicit_surface`,
  `test_style_postprocess_animation`, plus `test_camera_follow`, `test_planet`,
  `test_star` and `test_typst` (the file list in AGENTS.md omits the last four).
  Example/benchmark scenes: `uv run phanim example_scenes.py FieldLinesExample`
  and `uv run phanim example_scenes.py ImplicitSurfaceExample` (use `-w` to
  render to file).

---

## 4. Target architecture

### 4.1 Layers and repository layout

```
User scene (.py)
   -> phanimlib/ Python API layer (Scene, Mobject, Animation, Text, Tex, Typst,
      SVG, audio, CLI, hot reload, user callbacks)
   -> phanimlib/_engine/ Python bridge helpers (backend selection, expression
      lowering, dtype/layout descriptors, numpy views)
   -> phanimlib._phanim  (PyO3 extension, crate phanim-python)
        -> crates/phanim-core     math, bezier, color, geometry kernels,
                                  field lines, implicit surface, snapshots,
                                  future physics
        -> crates/phanim-expr     Python-AST IR evaluator; later WGSL lowering
        -> crates/phanim-import   Typst/LaTeX compilation, SVG parsing and
                                  path-to-curve conversion
        -> crates/phanim-render   wgpu device/renderer/materials/buffers/
                                  post-processing/readback
        -> crates/phanim-window   winit window, input translation, present host
```

Workspace layout:

```
Cargo.toml                      workspace members, shared lints/profile
Cargo.lock                      committed
rust-toolchain.toml             pinned stable toolchain
crates/
  phanim-core/                  no Python, no GPU
  phanim-expr/                  depends on phanim-core math only
  phanim-import/                depends on phanim-core; Typst/SVG/LaTeX import
  phanim-render/                depends on phanim-core; wgpu/naga
  phanim-window/                depends on phanim-render; winit
  phanim-python/                PyO3 bindings; cdylib phanimlib._phanim
  phanim-physics/               added in phase 7, not now
phanimlib/                      existing Python package (API preserved)
  _engine/                      Python-side bridges: __init__.py (backend
                                selection, capability flags, engine_info),
                                expr.py, layout.py, ...
tests/                          existing unittests + new parity/API tests
benchmarks/                     perf scripts and recorded baselines
```

Rules:

- `phanim-core` and `phanim-expr` stay free of Python and wgpu so they can be
  unit-tested with plain `cargo test` and reused by the future physics/GPU
  work.
- `phanim-render` takes no dependency on Python; the binding crate translates.
- `phanim-import` keeps Typst's larger dependency tree out of `phanim-core`
  and `phanim-render`; it has no GPU or window dependency.
- Shaders stay in `phanimlib/shaders/` (single source on disk, packaged in the
  wheel). Python passes assembled WGSL source strings to Rust so custom dtypes
  and styles keep working unchanged. Rust compiles/caches them with wgpu.


### 4.2 Python <-> Rust boundary contract

- **One extension module**: `phanimlib._phanim` built with PyO3 + maturin,
  Python >= 3.12, numpy interop via the `numpy` crate.
- **Zero-copy arrays**: pass numpy arrays through the buffer protocol
  (`PyReadonlyArray` / raw memoryview); do not `.tolist()` or copy per frame.
  Return numpy arrays (or views onto Rust-owned buffers) where Python expects
  arrays.
- **GIL discipline**: pure Rust computation runs inside `Python::allow_threads`.
  Call Python callbacks only with the GIL held. Never hold both a Rust lock and
  the GIL in a way that can deadlock: drop Rust locks before calling Python.
- **Lifetimes**: borrowed numpy pointers are used only for the duration of a
  call. Anything Rust keeps beyond the call is either copied into Rust-owned
  buffers or held as a `Py<PyAny>` reference (registered callbacks, texture
  sources). Never retain a raw pointer into a numpy array across calls, because
  numpy reallocation invalidates it.
- **Version counters**: Python keeps the existing `StructuredArray.version` /
  `Uniforms.version` contract. Rust renderer compares versions to skip
  re-uploading; a custom write through a numpy view must still go through
  `being_written()`/`note_change()`. After phase 6 Rust owns the buffer, but
  the same version semantics remain.
- **Errors**: Rust `CoreError` maps to Python `ValueError` / `TypeError` /
  `RuntimeError` / `IndexError` as appropriate; messages match what existing
  tests check where practical. Panics are caught at every FFI entry with
  `catch_unwind` (do not compile with `panic = "abort"`) and surfaced as Python
  exceptions.
- **No import-time GPU**: device/adapter creation only happens when a camera or
  window first needs it. `cargo test` and CPU tests run without a GPU.
- **Determinism**: parallel loops (Rayon) are allowed only across independent
  rows/seeds and must preserve output order; never parallelize floating-point
  reductions whose order changes results. Math kernels compute in `f64` and
  convert to `f32` only where the existing data arrays are `f32`.
- **Backend switch during migration**: `phanimlib/_engine/__init__.py` exposes
  `engine_info()` and selects per-subsystem implementation with environment
  variable `PHANIM_ENGINE` (`auto` default, `python`, `rust`) plus capability
  flags (`field_lines`, `implicit_surface`, `import`, `renderer`, `timeline`,
  `window`).
  The old Python code stays available as the reference/test oracle until each
  phase gate passes; the default flips per phase only after its gate passes.
  At the end of phase 6 the old engine paths and flags are removed (final
  releases require the extension; wheels ship it).

### 4.3 Layout, dtype and shader contract

- Each material has one **material declaration**: record/uniform fields with
  types and offsets (derived from the mobject's `data_dtype`/`uniform_dtype`),
  WGSL source file/inserts/style snippet, pipeline-state flags, texture kinds
  and merge rules. Both the generated WGSL layout code (`shader_source.py`)
  and the Rust **layout descriptor**
  `{record_size, uniform_size, fields: [(name, offset, size, shape)], ...}`
  come from this one declaration, so hand-kept pairs (`S-10`, `R-03`) are
  replaced by generated and checked code. Rust never hardcodes built-in dtypes.
- Add a Rust `LayoutSpec` + `phanimlib/_engine/layout.py` material declaration
  builder; `data_layout_code`/`uniform_block_code` are generated from the same
  declaration and tests compare them (partly fixes S-10, R-03). In phase 3
  Rust consumes these descriptors for bind groups/buffers and caches by
  content hash; custom dtypes and shader styles work automatically.
- WGSL resources remain `@group(0)` frame uniforms, `@group(1)` mobject
  uniforms (dynamic offset), `@group(2)` data records (read-only storage,
  dynamic offset) + sampler/textures. All existing shaders, inserts and style
  snippets are kept; a `naga` validation pass in Rust tests catches layout or
  source mistakes early.

### 4.4 Expression compilation (`phanim-expr`)

Goal: run user field functions in Rust instead of calling Python per RK4 stage,
without changing how users write them.

- `phanimlib/_engine/expr.py` inspects the Python function (`inspect.getsource`
  + `ast.parse`), lowers the supported subset to a small serializable IR and
  hands it to Rust. If parsing fails (REPL function, C function, unsupported
  syntax), it returns `None` and the kernel uses a Python callback adapter.
- Supported subset (enough for dipole, gyroid, typical fields and later physics
  forces):
  - functions/lambdas with parameters and a return expression, simple local
    assignments, tuple unpacking, numeric literals, tuples/lists;
  - arithmetic, unary ops, comparisons, boolean ops, `if/else` expressions,
    powers, `np.pi`/`math`/`np` constants;
  - numpy-style array semantics: column/row indexing (`coords[:, 0]`,
    `v[..., 0]`), elementwise ops with broadcasting, shape-preserving `stack`/
    `column_stack` with `axis=-1`, and whitelisted functions (`sqrt`, `sin`,
    `cos`, `tan`, `asin`, `acos`, `atan`, `atan2`, `hypot`, `exp`, `log`,
    `abs`/`fabs`, `power`, `minimum`, `maximum`, `clip`, `where`, `floor`,
    `ceil`, `sign`, `square`, `sinh`, `cosh`, `tanh`, `erf` if needed);
  - closures/globals referenced by the body:
    - numbers/tuples/arrays become inlined constants;
    - mutable captured values accessed as `obj.get_value()` / simple
      attribute reads become **dynamic bindings**: Python evaluates them once
      per top-level call (for example once per `FieldLines.refresh()`) and
      passes the values into Rust. They are not evaluated per integration
      step. This keeps the `dipole(coords)` example with its
      `ValueTracker` working in compiled mode;
    - anything with side effects or unknown calls -> fallback.
- `phanim-expr` evaluates the IR over batches of coordinates (`&[f64]` rows)
  with the same input/output shapes as the numpy function. Compiled vs Python
  results must agree within `1e-9` relative/absolute tolerance; transcendental
  functions use Rust `std`/`libm` f64 and documented tolerance (bit-exact match
  with numpy is not required).
- Fallback adapter `PyFieldEvaluator`: Rust integrators talk to a trait
  `FieldEvaluator`; the fallback implementation batches all active rows into a
  numpy array and invokes the Python callable once per stage (today's cost
  profile), still keeping the integration loop and geometry work in Rust.
  This means a function with loops (like the trefoil field in
  `ImplicitSurfaceExample`) still works and speeds up the marching-cubes side.
- No new required user API. Optional diagnostics via `engine_info()` or
  `PHANIM_EXPR_DEBUG=1` log which functions compiled. Design IR so it can
  later be lowered to WGSL for GPU field lines (roadmap).

---

## 5. Python API compatibility contract

Must keep working unchanged:

- `from phanimlib import *` and all module paths re-exported by
  `phanimlib/__init__.py`; console scripts `phanim`, `phanim-render`;
  `python -m phanimlib`.
- Public classes/signatures/properties used by `example_scenes.py`, `tests/`,
  docs and USAGE examples: `Scene`, `InteractiveScene`, `ThreeDScene`,
  `Camera`, `ThreeDCamera`, `Window`, `Mobject`, `VMobject`, `VGroup`,
  `Group`, geometry classes, surfaces/`Surface`, `ImplicitSurface`, `Planet`,
  `Star`, `FieldLines`, `VectorField`, `StreamLines`, `DotCloud`, image/video/
  skybox classes, `Text`/`Tex`/`Typst`, animations, `ValueTracker`, `Zone`,
  `Subzone`, styles/themes, post-processing effects, `SceneState`, color/space/
  bezier helpers.
- Mobject attributes: `data`, `uniforms` (numpy structured arrays usable with
  `data["field"]`, slices, `version`, `being_written()`), `points` helpers,
  `submobjects`, `parents`, `family`, `updaters`, `textures`,
  `shader_file`, `shader_code_replacements`, `drawing_class`, transforms,
  copy/become/restore, updaters, custom Python attributes.
- CSS/hex/named colors, frame constants, typing aliases.
- Extension points: custom `data_dtype`/`uniform_dtype`, custom WGSL via
  `shader_file` or `shader_code_replacements`, custom `ShaderStyle` snippets
  with `style_params`/`style_params_extra` slots, custom
  `PostProcessingEffect` (`_timeline_state`/`_restore_timeline_state`),
  custom `Mobject` subclasses with extra Python state and updaters, user
  event handlers, `Scene.add_slide`, `camera_follow`, `camera_keyframe`.

Internal modules that may change or disappear (not part of the public
contract, but keep thin shims where cheap): `phanimlib/renderer/gpu.py`,
`renderer.py`, `drawing.py`, `material.py`, `window.py` internals,
`window.canvas`. Public re-exports from `phanimlib/__init__.py`
(`get_colormap_code`, `uniform_block` helpers, etc.) stay.

Process:

- Add `tests/test_public_api.py` + `tests/fixtures/public_api.json` in phase 0
  recording exported names and key signatures; it fails on accidental change.
- Any deliberate breaking change (including dropping a Python dependency that
  exposed behaviour) must be minimal, listed in the final summary/docs, and
  approved by the user before merging. Nothing in this plan currently requires
  a user-facing API break except that source installs will need a Rust
  toolchain (binary wheels do not).

---

## 6. Build, packaging and CI

Phase 0 implements this skeleton; later phases only add crates/features.

1. `pyproject.toml`: build backend switches from setuptools to
   `maturin` mixed layout (`python-source` = repo root so `phanimlib/` stays
   in place; `module-name = "phanimlib._phanim"`; package data includes
   `phanimlib/*.yml`, `phanimlib/shaders/*.wgsl`,
   `phanimlib/shaders/inserts/*.wgsl`, and `phanimlib/shaders/postprocess/*.wgsl`
   once phase 3 adds that directory, plus any new data). Keep project name
   `phanimgl`, version, `requires-python >= 3.12`, console scripts, extras
   (`typst`), and license metadata unchanged (do not add a `License ::`
   classifier; AGENTS.md). Remove setuptools-only package config once maturin
   builds wheel + sdist correctly.
2. `Cargo.toml` workspace, `rust-toolchain.toml` pinned to a tested stable
   toolchain, `Cargo.lock` committed. PyO3 extension-module feature enabled for
   the cdylib.
3. Wheel policy: build per-interpreter wheels for CPython 3.12, 3.13, 3.14 on
   Windows/macOS/Linux (unless abi3 is proven with Python/numpy interop; do
   not assume it). sdist includes Cargo workspace + crates. End users install
   binary wheels with no Rust; `uv sync` from a checkout builds the extension
   (document Rust stable + `uv` requirement in USAGE.md). `uv build` and
   `uv lock --check` must keep working; commit `uv.lock` whenever
   `pyproject.toml` changes (when user asks for commits).
4. CI: add a build/test workflow (Rust fmt/clippy/tests, Python unittest on
   CPU-only runners, wheel build matrix) and update `publish.yml` to collect
   platform wheels + sdist before `uv publish`. Trusted publishing settings and
   tag rules stay as documented in AGENTS.md; do not touch release tags here.
5. Developer commands:
   - `cargo test --workspace`, `cargo clippy --workspace --all-targets -- -D warnings`,
     `cargo fmt --check`;
   - `uv sync --extra typst` (builds extension in editable mode via maturin);
     `uv run python -m unittest discover -s tests`;
   - `PHANIM_ENGINE=python` / `PHANIM_ENGINE=rust` for parity runs during
     migration;
   - headless render check: `uv run phanim -w example_scenes.py <SceneName>`.

---

## 7. Implementation phases

Each phase is independently shippable, keeps tests green, and ends with a gate
that must pass before the next phase's default flips. When a phase adds a
public feature or changes project structure, update `USAGE.md`, `STRUCTURE.md`
and `AGENTS.md` as required by AGENTS.md.

Phases 3 and 4 can be developed in parallel after phase 1; preferred order is
the one below because phase 2 gives the roadmap's visible performance win
first.

---

### Phase 0 — Baseline, compatibility net, and Rust build skeleton

Goal: no behaviour change; make it possible to build/test Rust inside the
package and to prove parity automatically.

Steps:

1. Run the baseline suite and record results:
   `uv run python -m unittest discover -s tests`. Fix nothing unrelated.
2. Add `tests/test_public_api.py` + fixture JSON: exported symbols from every
   module imported by `phanimlib/__init__.py`, key class signatures/methods,
   constants, and the API surface used by `example_scenes.py`. Later edits
   update the fixture only deliberately. New Python tests must use the public
   API where possible; internal tests exist only to check the Python
   reference path during migration.
3. Add parity helpers and golden rendering harness:
   - `tests/parity.py`: array comparison with tolerances, frame comparison
     (mean/max pixel difference and fraction of pixels over threshold),
     scene-run helpers.
   - `tests/golden_scenes.py` + `tests/tools/make_goldens.py`: small scenes
     covering vector fill/stroke, 3D surfaces and transparency ordering,
     planet/star, skybox, image/video textures, bloom/post-processing, styles/
     fragment shaders, text/Tex/Typst (skip when binaries missing),
     `FieldLines`, `ImplicitSurface`, timeline seek frames. Golden PNGs stored
     under `tests/goldens/` (generated on a GPU machine; comparison tests skip
     cleanly when no GPU or missing optional binaries).
   - `tests/test_golden_renders.py` (GPU-marked/skipped on CPU-only).
4. Add benchmark scripts under `benchmarks/` measuring with warmup + repeated
   `perf_counter`/median:
   - dipole `FieldLines` fast/accurate trace + full build + `refresh()`;
   - moving-dipole preview frame split (trace, line/arrow writes, capture,
     timeline record) when a window exists, else synthetic frame;
   - gyroid/trefoil `ImplicitSurface` rebuild (resolution 32/44 and a 96^3
     kernel benchmark);
   - timeline `record_frame`/`restore_state` on a busy scene;
   - renderer frame CPU cost on a text-heavy and a moving-object scene;
   - Typst compile + SVG/curve import, LaTeX + dvisvgm + import, and SVG file
     import (cold and cached, including a glyph-heavy Typst/Tex scene);
   - save `benchmarks/baseline_python.json` plus machine description in
     `benchmarks/README.md`.
5. Create the Cargo workspace skeleton:
   - `Cargo.toml` workspace with `crates/phanim-core` and
     `crates/phanim-python`;
   - `phanim-python`: PyO3 module `phanimlib._phanim` exposing
     `engine_version()`, `backend_available()`, a trivial test binding;
   - `phanim-core`: empty module layout (`lib.rs`) ready for phase 1;
   - `rust-toolchain.toml`, `Cargo.lock`.
6. Wire packaging: switch `pyproject.toml` to maturin mixed build as in
   section 6; ensure `phanimlib/` files, shaders, inserts, yml files are in
   wheel and sdist; verify `uv sync --extra typst`, `uv build`,
   `uv run phanim --version`, import of `phanimlib._phanim`, and that a venv
   without Rust can install the built wheel.
7. Add `phanimlib/_engine/` package (`__init__.py`, later `expr.py`,
   `layout.py`): backend flag parsing (`PHANIM_ENGINE`, default
   `auto` resolving to Python until a phase gate), `engine_info()`, capability
   dict. No existing code calls Rust yet.
8. Add `.github/workflows/build.yml` skeleton (Rust checks + CPU tests + wheel
   matrix) and update `publish.yml` to aggregate platform wheels (do not
   publish anything). Update USAGE install notes, STRUCTURE map, AGENTS build
   notes.

Gate 0: all existing tests pass; extension imports; `cargo test` passes;
wheels/sdist build locally and in CI; baseline benchmarks and golden scenes are
recorded; `PHANIM_ENGINE=python` is still the default for every subsystem.

---

### Phase 1 — Rust core math, numpy bridge, and layout contract

Goal: foundational, fully tested Rust numerics and FFI primitives used by
every later phase.

Steps:

1. `phanim-core`:
   - `math`: `Vec3`, `Vec4`, `Mat4`, quaternion/Euler rotation with the same
     conventions as `camera/camera_frame.py` and the scipy usages, affine
     transform helpers, norms, projections, intersections used by
     `utils/space_ops.py`.
   - `bezier`: interpolation, quadratic/cubic handling, handle smoothing
     (`approx_smooth_quadratic_bezier_handles`), point path helpers from
     `utils/bezier.py` and `utils/paths.py`.
   - `color`: `color_to_rgb/rgba`, hex/rgb/hsv conversions, colormap resample
     and lookup used by `utils/color.py` and `get_colormap_code`.
   - `layout`: `LayoutSpec` parser/validator for structured record layouts
     (field names, byte offsets, sizes, shapes, scalar kinds), WGSL data
     layout string comparison helpers.
2. `phanim-python` binding layer:
   - array input/output helpers (read-only/read-write numpy arrays, structured
     arrays/field views, creating numpy arrays from Rust slices, zero-copy
     where safe);
   - `allow_threads` helper pattern and Python callback wrapper used when the
     GIL must be reacquired;
   - error mapping (`CoreError` -> Python exceptions) and `catch_unwind` guard
     macro/wrapper for every entry point.
3. Python bridge `phanimlib/_engine/`:
   - `PHANIM_ENGINE` per-subsystem resolution incl. `"auto"` and capability
     check;
   - `layout.py`: build layout descriptors from numpy dtypes;
     tests comparing descriptors with `uniform_block_code`/`data_layout_code`;
   - thin wrappers used by existing modules (`space_ops`, `bezier`, `color`)
     calling Rust when enabled, Python reference otherwise. Keep public
     functions in their original modules.
4. Tests: Rust unit tests plus `tests/test_core_math.py` randomized
   differential tests against numpy/scipy (fixed seeds), array round-trip
   tests, error mapping and panic-safety tests, threaded/GIL smoke test.

Gate 1: Rust and Python paths agree within 1e-9 on math/bezier/color tests;
no-copy array round-trip verified; layout descriptor tests pass; all existing
tests pass.

---

### Phase 2 — Hot computational kernels (roadmap priority)

Goal: move the expensive pure-computation paths to Rust while keeping every
Python class and signature. This phase alone delivers the roadmap's field-line
speedups and moves Typst, LaTeX and SVG import to Rust.

#### 2A — Expression compiler (`phanim-expr`)

1. Implement AST lowering in `phanimlib/_engine/expr.py` exactly as section
   4.4 describes (supported subset, closure constants, dynamic bindings,
   unsupported -> fallback). Cover function shape conventions: vector fields
   `(N, dim) -> (N, dim)`; scalar grid fields `(X, Y, Z) -> broadcastable
   array`; later physics force functions `(x, y, z, ...)`.
2. Implement `crates/phanim-expr`: IR data types, Python-facing constructor
   from Python data, batch evaluator with numpy-compatible broadcasting for
   the whitelist, deterministic f64 math, error reporting for malformed IR.
3. Implement `PyFieldEvaluator` fallback in `phanim-python` (single batched
   Python call per stage, GIL handled inside `allow_threads` boundary).
4. Tests: `tests/test_engine_expr.py` — dipole with `ValueTracker` (dynamic
   binding), gyroid, arithmetic/indexing/broadcasting cases, unsupported
   expressions fall back correctly, compiled vs Python values within 1e-9,
   error cases (bad expression returns Python-visible error or falls back per
   contract).

#### 2B — `FieldLines` / `VectorField` tracing and in-place geometry

1. Add persistent Rust state object `FieldLinesState` owned per Python
   `FieldLines` instance: range low/high, affine mapping (or generic
   coordinate-system callback fallback), seeds, solver settings, scratch
   buffers, pool visibility state, color-map cache state.
2. Port exactly:
   - seed generation/filtering (`get_sample_coords`, `get_seed_coords`);
   - field evaluation through `FieldEvaluator` (compiled expression or Python
     callback): unit direction, speed, coordinates;
   - `inside_ranges`, `min_magnitude`/auto magnitude-range updates;
   - accurate fixed-step batch RK4 (`_integrate_batch`) with active-row
     filtering, first-stage reuse, forward/backward batching, length budget
     and 2M point buffer cap semantics (Rust memory is owned; keep same stop
     rules and loop order so output matches within tolerance);
   - fast adaptive RK4 (`_integrate_adaptive_batch`) with the exact constants
     and rules in `AGENTS.md`/existing code (max 0.5, min 0.01, initial 0.1,
     target 10 deg, stop > 40 deg, ratio clamp 0.5..2.0, budget
     `step_size * max_steps` capped by `max_length`, seed/min-magnitude and
     range stops); accurate path must remain mathematically unchanged;
   - `integrate(step)`, `line_paths()`, `_trace_slot_paths()` results (paths,
     magnitudes, slot indices);
   - decimation (`np.linspace` index semantics), smooth quadratic path
     building (`_smooth_path_points`), color resampling/gradient mapping;
   - line slot updates and hidden-slot rules, arrow collection (arc length,
     spacing, orientation, side fallback), arrow pool growth, RGBA writes,
     tapered widths; produce the same numpy-visible writes to existing
     `line.data` / `arrow.data` / `uniforms` so timeline snapshots see normal
     version bumps. Keep hidden slots untouched and fixed fields skipped.
3. `FieldLines` Python class becomes a facade: same constructor/attributes/
   methods (`draw_lines`, `refresh`, `decimate`, `_update_lines`,
   `_update_arrows`, `line_paths`, `integrate`, `field_at_points`,
   `field_speeds`, `_affine_mapping`, etc. where public/tests use them).
   Buffers stay in Python mobjects for now; Rust writes into numpy views.
   `refresh()` calls Rust with the current field evaluator/bindings each time.
4. Also port the shared vectorized `VectorField.update_vectors` path if
   profiling shows benefit (optional within this phase; do not change its
   formulas). Keep `StreamLines`/`ode_solution_points` on numpy/scipy unless
   needed (can call Rust RK4 for parity later).
5. Tests: extend `tests/test_field_lines.py` to run with Rust backend:
   existing assertions, differential tests Python vs Rust (paths,
   magnitudes, decimation, colors, arrow transforms, refresh idempotence,
   hidden slots/version behaviour), timeline seek tests, determinism across
   runs, callback fallback path.
6. Benchmarks: compare with `benchmarks/baseline_python.json`; tune batching
   memory, avoid allocations per refresh, consider `rayon` only across rows if
   deterministic and worthwhile. Target from ROADMAP: fast 1-3 ms, accurate
   5-10 ms for dipole; moving dipole preview >= 30 fps once renderer/timeline
   costs are also addressed (measure kernel time here; full frame target is
   checked again after phases 3-4).

#### 2C — `ImplicitSurface`

1. Port grid sampling + marching cubes from `mobject/implicit_surface.py` into
   `phanim-core::implicit`. The current code is a vectorized NumPy marching
   cubes (`_marching_cubes`, tables `CORNER_OFFSETS`, `EDGE_VERTICES`,
   `EDGE_MASKS`, `TRI_ROWS`/`TRI_TABLE`): sample grid coordinates, call the
   compiled expression directly in Rust or a Python callback once with meshgrid
   arrays (fallback path, preserves arbitrary NumPy functions like the trefoil
   loop), run marching cubes with the same 256-case table (move the table to
   Rust from the same source data; keep winding order: table triangles
   reversed to point from negative to positive field side), produce float32
   triangle-corner points.
2. Port mesh cache key/hash and bounded LRU semantics. `_mesh_key` hashes the
   level-subtracted float32 field plus the six range values and grid
   resolution (blake2b digest); it does not store the function identity or
   level separately because both are already in the sampled field. Keep the
   bounded `OrderedDict` cache and its `clear_cache()` / `cache_info()`
   (`size`, `limit`, `hits`, `misses`) for tests.
3. Keep `ImplicitSurface` Python methods/semantics (`set_func`, `set_level`,
   `set_bounds`, `set_grid_resolution`, `rebuild`, `get_num_triangles`,
   `get_level`, `get_func`, `get_grid_resolution`, `get_resolution() == (0, 0)`
   from `Surface` uniforms, `grid_resolution`), data written into the existing
   `Surface` data arrays.
4. Tests: existing `tests/test_implicit_surface.py` plus differential mesh
   comparison (vertex count, bounds, winding/watertightness, point tolerance),
   compiled vs callback, empty fields, cache behavior.
5. Benchmark: record speedup on gyroid 32/96^3 and trefoil resolution 44;
   target >= 5x for compiled expression extraction, measurable improvement
   with callback due to Rust marching cubes. `ImplicitSurface` never used the
   `isosurfaces` package; that dependency is still used by
   `mobject/functions.py` (`ImplicitFunction` calls `plot_isoline`), so keep it
   unless and until `plot_isoline` is ported too.

#### 2D — Vectorized/geometry hot helpers

Port kernels behind existing methods where profiling shows Python overhead on
common scenes, keeping semantics identical:
- `Mobject`/`VMobject`: point transforms (`shift`, `scale`, `rotate`,
  `apply_function`, `apply_matrix`, `move_to`, `center`), bounding boxes,
  `get_center`/`get_start_and_end`, `looks_identical` array comparison,
  `StructuredArray.interpolate` fast path (single-pass f32 blend when dtypes
  and lengths agree, including `skip_interpolation` handling), `resize` and
  `resize_with_interpolation` helpers, `set_points_smoothly` handles,
  `set_points_as_corners`, path densification/normalization used by
  creation/draw animations.
- `Mobject.get_family` cache invalidation hooks (prep for P-04): keep the
  Python list but avoid rebuilding when structure unchanged.
- P-01 colored-pencil hatching: replace the Python `SkiaPath.contains`
  sampling loop with a Rust scanline/interval test over the path data (or a
  simpler batched mask per `BUGS.md`), output identical decoration mobjects.

Tests: differential checks for transforms/paths/interpolation on random
mobjects; existing style/timeline/etc. tests. No API changes.

#### 2E — Typst, LaTeX and SVG import (`phanim-import`)

Goal: move the near-realtime text and graphics import path to Rust. Python
keeps the public classes and builds mobjects from curve data that Rust returns.

1. Add `crates/phanim-import`:
   - Typst compilation through embedded Typst Rust crates (the `typst` crates
     plus SVG export), using the same auto-sized page document `_document`,
     reference size, preamble and font availability as today (system fonts plus
     bundled Typst fonts). Compile, run the `simplify_typst_svg` steps (inline
     `use`/`symbol`, drop `clipPath`, remove the page-sized background path) and
     convert paths to curves inside Rust. Cache by `(content, preamble)` with
     the same 256-entry bound.
   - LaTeX compilation: keep the external `latex`/`xelatex` + `dvisvgm`
     toolchain, but run it from Rust (`std::process`), read templates from
     `tex_templates.yml`, keep the fixed working filenames, disk cache
     directory (`manim_config.directories.latex_cache`) and error messages
     (`LatexError`). Parse the produced SVG in Rust.
   - SVG parser: parse SVG files/strings in Rust (paths including arcs, basic
     shapes, groups, transforms, viewBox, style inheritance, `defs`/`use`) and
     convert them to the same VMobject points (`_svg_path_to_points` rules,
     quadratic approximation of cubics, point tolerance, subpath breaks) with
     fill/stroke colors, opacity, widths and content height.
   - Return data to Python as structured records: per-path numpy point arrays,
     group/glyph tree (so `StringMobject`/`Tex`/`Typst` selection and pieces
     still work), style values and bbox/height. Keep the raw-path cache keyed
     by path string in Rust (exposed to Python) so repeated glyphs and
     documents reuse points.
2. Python side stays the public API: `SVGMobject`, `VMobjectFromSVGPath`,
   `SVG` file import, `Tex`/`TexText`, `Typst`/`MathTypst` keep their
   constructors, attributes, selection methods, scaling (`font_size`) and
   style overrides. They build their VMobjects from the Rust records. Keep
   the `suspend_preview_audio_during_typst_work` hooks only around first-time
   uncached imports if audio still needs them.
3. Tests: extend `tests/test_typst.py` and add `tests/test_import_rust.py`
   with differential checks against the current Python path: point arrays
   within tolerance, path/subpath grouping, glyph tree/selection, colors and
   opacities, transforms, viewBox/height scaling, missing optional binaries
   and invalid input errors, cache hits and repeated imports. Golden scenes
   for Typst, Tex and SVG comparisons.
4. Benchmarks: Typst compile + import (cold and cached), LaTeX + dvisvgm +
   import, SVG file import and glyph-heavy Typst/Tex scenes; record the
   baseline in phase 0 and verify cached re-import is near zero and first
   import beats the Python path.

Gate 2: `PHANIM_ENGINE=rust` field lines/implicit surface/geometry/import
kernels pass all tests and differential checks; roadmap field-line targets met
in kernel benchmarks; accurate solver still matches previous outputs within
tolerance; update USAGE/AGENTS/STRUCTURE notes; default flips to Rust for these
kernels when the extension is present (Python fallback retained until phase 6).

---

### Phase 3 — Rust renderer (`phanim-render`, wgpu) and camera capture

Goal: replace the Python wgpu-py renderer/camera internals with Rust while
keeping every shader, material key and `Camera` API.

Steps:

1. `phanim-render` core:
   - device/adapter/queue creation with high-performance preference, lazy
     creation, MSAA sample count state, surface-less (offscreen) mode first;
   - frame uniform block exactly mirroring `FRAME_UNIFORMS`/WGSL
     `frame_uniforms.wgsl` (`view`, rescale factors, camera/light positions,
     colors, `time`, etc.), written when camera state changes;
   - shader module cache keyed by full WGSL source; pipeline cache keyed by
     (layout key, source hash, `PipelineState` flags); support `new_generation`
     previous-module/pipeline reuse for hot reload, and `drop_images`
     invalidation hooks;
   - `naga` validation tests over all shipped shaders/inserts with built-in
     layout descriptors (catches S-10 drift).
2. Materials, resources and draw protocol (generic, no hardcoded mobject
   types):
   - material registration comes from the single material declaration in
     section 4.3: Python registers the generated layout descriptor, WGSL per
     pass (fill, stroke, border variant for vector paths; main for generic;
     style snippets already applied), pipeline-state flags, `verts_per_record`,
     `record_size`, uniform block size, texture kinds, drawing kind (`generic`,
     `vector`, `surface`) and merge/records_between rules; Rust generates the
     WGSL layout strings or checks them against `LayoutSpec`;
   - **engine display list**: the renderer owns the ordered draw list. Python
     sends structural changes only (add/remove mobject id, tree/z_index order,
     visibility, per-draw flags, changed data/uniform versions). Rust caches
     resolve/group/merge runs (including uniform equality checks and
     vector-path separation records), shared-buffer packing with dynamic
     offsets and growth, per-mobject bind groups for textures, draw-order
     sorting (z_index, stable ties), transparent surface triangle depth sort
     (see below), render bundles with automatic fallback when unsupported
     (R-01), and one render pass per frame. Unchanged frames skip all resolve
     and grouping work. Full tree ownership moves to Rust in phase 6; the
     display list already lives there;
   - per-frame submit: only dirty entries, borrowed memoryviews for
     data/uniform arrays + versions, flags (`depth_test`, `stroke_behind`,
     `fill_group` identity, opacity/fill presence, surface
     `is_opaque`/`sort_to_camera`), background/attachments, post-processing
     chain;
   - **engine resource store**: one store owns textures, image/video/skybox
     resources and asset handles with lifetime rules. Python mobjects hold
     handles instead of scattered weak caches; scene reload clears the store
     once (replaces `VideoSource._sources` / `Gpu.drop_images` bookkeeping).
     Keep PIL/av decoding in Python for now; decoded pixels/layers go to the
     store.
3. Vector/surface special cases:
   - vector fill: stencil winding count / border / cover passes and
     stroke-behind ordering, has-fill detection from uniform alpha, fill group
     merging rules;
   - surface: opaque path with depth test; transparent or forced sort-to-camera
     path with index ordering. Move triangle sorting to Rust (parallel
     CPU/numpy-free or GPU compute shader if validated; keep cache keyed by
     data version + camera position);
   - textured surfaces, image/video/layered textures, skybox/procedural skybox,
     point clouds/dots, fractals, planet/star custom shaders, style snippets:
     all work because materials are generic WGSL + descriptors;
   - **style modifiers as registered effects**: keep the public style classes
     and `ShaderStyle` API, but let each style register its shader snippet,
     uniform/parameter slots, `style_params`/`style_params_extra` layout and a
     geometry decoration callback. Rust caches compiled variants and updates
     parameter uniforms in place. Python keeps the public attributes and
     `_mark_decoration` behaviour behind this registry, so refresh does not
     rebuild or duplicate decorations.
4. Post-processing and targets, split into four internals:
   - `CameraPose` (camera frame/view data; the only camera state in timeline
     snapshots), `RenderTargets` (color/output/MSAA/depth-stencil textures
     and resize rules), `PostProcessChain` (single-encoder chain, ping-pong
     targets, built-in and generic effect descriptors) and `ReadbackRing`
     (host-visible buffers, `FrameStream` send/drain semantics). `Camera`
     stays the public facade over these;
   - Rust camera target management: color/output/MSAA/depth-stencil textures,
     resize rules (`draw_at_window_size`, `at_output_resolution`, minimized
     window fallback), background clear color;
   - post-processing chain runs in a single command encoder submission for the
     whole frame (fixes P-06). Move Bloom shaders from Python f-strings to
     `phanimlib/shaders/postprocess/` WGSL files with caching (fixes S-03);
     support generic `ShaderPostProcessingEffect` (WGSL source + uniform/
     parameter data) and built-in effects; keep Python timeline state protocol
     (`_timeline_state`/`_restore_timeline_state`) for effect settings;
   - frame readback: Rust ring of host-visible buffers mirroring `FrameStream`
     (one frame behind), `send`/`drain`, row padding handling, sink callback
     into Python; `Camera.get_frame_bytes()`/`get_image()` preserved
     (bytes/memoryview + PIL Image still accepted).
5. Python facade:
   - `Camera` keeps constructor args, `capture(*mobjects)`, `get_frame_bytes`,
     `get_image`, `get_pixel_size`/shape, frame shape helpers, lighting API,
     post-processing add/remove/set_bloom, preview frame/offset API, animated
     time;
   - `Camera` calls Rust renderer; `Renderer`/`Drawing`/`Material` Python
     internals can become thin compatibility shims or be removed after
     migration; keep public re-exports (`get_colormap_code`, uniform helpers).
   - Python keeps its mobject tree for the public API and sends add/remove/
     order/version changes to the engine display list. Unchanged scenes do no
     per-frame family walk (P-04) or uniform rescan (P-03); full tree ownership
     moves to Rust in phase 6.
6. Tests/benchmarks:
   - golden image comparisons against pre-rewrite goldens for all golden
     scenes within tolerance (allow documented anti-aliasing/stencil tiny
     differences; compare both pixel metrics and SSIM-like threshold);
   - feature tests: custom mobject with custom dtype + shader, style snippet
     replacement, planet/star, skybox, video/image, bloom + shader
     post-processing, MSAA, resize/at_output_resolution, headless capture,
     transparency sorting, bundling on/off, bundle fallback path;
   - `tests/test_renderer_rust.py` (GPU-skipped if no adapter);
   - export a readback `tests/render_compare.py` comparison mode; benchmark
     frame CPU time and ensure no regression vs baseline; confirm P-03/P-04
     costs drop.
   - Manual preview check with old window still in use.

Gate 3: Rust renderer produces equivalent frames for all golden scenes and
existing scenes; preview and `-w` movie render work; `PHANIM_ENGINE=rust`
renderer passes tests; perf improves on text-heavy/moving scenes; old Python
renderer stays selectable until gate passes, then default flips.

---

### Phase 4 — Timeline, snapshot and state backend

Goal: cut per-frame snapshot/compare/copy cost and memory (P-02) while
preserving exact seek/restore behaviour.

Steps:

1. Design the snapshot model with the Python compatibility boundary:
   - Engine-managed state stored compactly in Rust: per-mobject `data` bytes,
     `uniforms` bytes, immutable/version-deduped shared buffers between frames
     when unchanged, tree shape (submobjects order/relationships), and
     lightweight metadata (updater identities/order, effect state hooks).
   - **per-type state protocol**: every built-in mobject type declares its
     snapshot fields (data/uniforms, transforms, type-specific state such as
     `Planet`/`Star` uniforms, `Zone.subzones`, `FieldLines` pools, style
     slots, effect settings). `copy()`, `become()`, `restore()`,
     `looks_identical` and `SceneState` use this protocol through one engine
     interface.
   - Python-backed state needed for arbitrary subclasses: any extra Python
     attributes, textures/video sources, custom objects. Unknown subclasses
     fall back to a generic Python copy hook that captures everything
     `Mobject.copy()` captures today. `copy()`/`become()`/`restore()` and
     `SceneState` public behaviour must stay identical.
2. Rust snapshot store (`phanim-core::snapshot` or `timeline`):
   - append frame/dedupe: compare only changed mobjects using version/pointer
     tracking plus fast byte compares; share unchanged buffers instead of
     copying; store per-frame delta referencing previous state;
   - restore: copy arrays back into live mobject numpy buffers (or Rust-owned
     buffers after phase 6), restore tree/metadata, bump versions so renderer
     and timeline see changes;
   - comparisons: `looks_identical`, `mobjects_match`, `n_changes`, effect
     states equality; timeline branching when recording over an earlier time
     stays identical;
   - keep `SceneState` Python wrapper with `time`, `num_plays`,
     `mobjects_to_copies`, `effect_states` (properties or compatible
     mappings) so existing code/tests reading them work. Preserve reference-
     state dedup optimization semantics (including updater function identity
     comparison).
3. Python `SceneState.__init__`/`restore_scene`, `Timeline.record_frame`,
   `seek_frame`, slides `end_state` use Rust path when enabled; Python
   reference implementation remains behind flag for differential tests.
4. Split `Scene` internals into small controllers while keeping every public
   method as a thin delegate: `SceneRuntime` (lifecycle/add/play/wait/play_bg),
   `TimelineController` (recording, seeking, slides, overlay),
   `CameraController` (camera_follow/keyframes/pose), `ZoneManager`,
   `SoundTrack` and reload handling. This lowers change risk in the large
   `scene.py` (S-11) and gives phase 6 a clean place to put engine-owned state.
5. Address memory growth without changing playback semantics:
   - first keep per-frame snapshots but dedupe unchanged arrays across frames
     (pointers/shared `Arc`-like blocks; copy-on-change);
   - if memory still exceeds target on long scenes, add segmented storage
     internals behind the same `SceneState` API; do not change recorded frame
     semantics (seeking to any recorded frame must restore the exact recorded
     picture). Do not implement interpolation-based skipping unless the user
     asks — it is a visible behaviour change.
6. Tests: existing `tests/test_timeline.py` plus differential tests Python vs
   Rust on busy scenes, custom mobject subclass with extra attributes/updaters,
   slides, branch recording after seek, style/postprocess state restore,
   `always_redraw`/`play_bg`, memory measurement in benchmark.
   Benchmarks: record_frame time, seek restore time, memory per frame on a
   scene with many static mobjects and a moving `FieldLines`; targets:
   record/seek CPU down significantly, memory down >= 2x for static-heavy
   scenes, no regression for all-moving scenes.

Gate 4: timeline tests and differential tests pass; seek output matches
freshly built frames; memory/CPU benchmark improvements recorded; default
flips to Rust snapshot backend.

---

### Phase 5 — Rust window, input, and presentation host

Goal: replace GLFW/rendercanvas windowing with a Rust winit/wgpu host while
keeping the `Window` API and manual event-pump model.

Steps:

1. `phanim-window` crate:
   - create a winit window on the main thread with the existing options:
     `size`, `position`, `position_string` (UR/OO etc. from monitor workarea),
     `monitor_index`, `full_screen`; title; DPI-aware logical/physical sizes;
     surface configured for the Rust wgpu device, choosing a
     non-sRGB preferred format with explicit fallback/selection (R-02);
   - offscreen-independent present pass (existing `present.wgsl`), frame view
     binding, resize/minimize (zero-size guard)/restore, focus, hide until
     GPU resources are ready, show, close;
   - manual event pump API (`poll_events`), no blocking winit `run()` loop
     requirement for normal flow (winit event loop on main thread with
     user-driven pump; verify Windows behavior; keep a fallback if a platform
     requires a different pump);
   - **presenter/window split**: a small `Presenter` interface owns only the
     present pass (`present.wgsl`, frame view binding, surface target) while
     the window owns creation, focus, close and size. Input translation,
     key/modifier mapping, position-string math and workarea math live in pure
     functions (unit-testable without a window);
   - input translation to the existing event dicts/`event_keys` names/modifiers/
     pointer/wheel units, pressed-key set, `note_event`/`undrawn_event`
     semantics, event callbacks into Python `Scene` handlers (`on_mouse_*`,
     `on_key_*`, `on_resize`, `on_close`), `EndScene` handling on key errors.
2. Python `Window` facade:
   - preserve `Window(scene=None, position_string=..., monitor_index=...,
     full_screen=..., size=..., position=...)`, `init_for_scene`, `get_size`,
     `show(frame_view)`, `poll_events`, `is_closing`, `is_key_pressed`,
     `has_undrawn_event`, `focus`, `destroy`, coordinate helpers
     (`pixel_coords_to_space_coords`, `event_position`, `event_point`), event
     handlers,    `pressed_keys`, `scene` attribute, `glfw_window` replacement if
     anything external relies on it (`window.py` is its only user in this
     repo), and a minimal `canvas` shim for `canvas.set_title(...)` used by
     `__main__.py` and `scene.py` (scene error title);
   - device ownership across scene reloads stays on the window: Rust device
     handle reused by `Camera.init_renderer` so pipelines/modules survive
     reloads; hidden-to-shown sequencing avoids window jump;
   - hot reload and error wait loop in `__main__.py` work unchanged
     (`wait_for_source_change` uses `window.poll_events()`, `is_closing`,
     `canvas.set_title`).
3. Tests:
   - automated unit tests for event mapping, position/workarea math, key
     translation, resize/zero-size guard, title changes (no physical window
     where possible by factoring pure logic);
   - manual checklist on Windows (and ideally Linux/macOS): preview open at
     configured corner/size/monitor, pan/zoom/3D rotate/scroll/click-drag,
     typing in interactive scenes, timeline play/pause/seek/overlay/slides,
     resize, minimize/restore, focus, close, F5/source-change hot reload,
     audio sync during playback, reusing window across scene reloads.
   - keep old GLFW window behind the backend flag until checklist passes; then
     remove `glfw`/`rendercanvas` from dependencies (with `uv lock`).

Gate 5: preview and interactive features match old window; automated tests
pass; manual checklist signed off by user; default flips to Rust window and old
window code is removed from the engine path.

---

### Phase 6 — Consolidate engine-owned mobject storage, draw pipeline, and clean up

Goal: finish the "engine in Rust" job where remaining Python overhead is
structural, and remove the old engine paths/dependencies.

Steps:

1. Profile after phases 2-5 to list remaining hot Python overhead. Expected
   items:
   - per-frame `Renderer.resolve`/family walk (P-04), now movable because tree
     metadata can live in Rust;
   - per-frame uniform/data version checks and mapping between Python mobjects
     and draw ids;
   - animation interpolation loops (`Transform`, `FadeIn`, point/value
     interpolation) touching numpy arrays from Python;
   - `StructuredArray` copies/resizes for snapshot/restore.
2. Rust-owned mobject storage (behind the same Python API):
   - **single ownership**: each `Mobject` gets an engine handle that is the
     only owner of its `data`/`uniforms` byte buffers, dtype
     descriptor/version, and tree links (`submobjects`/`parents`/family
     order). Python never keeps a second copy; `.data` / `.uniforms` are numpy
     structured array views over Rust memory (with base owner keeping memory
     alive, fields, slicing, `being_written`, `version`, `defaults`, `resize`,
     `match`, `interpolate`, `copy`, equality checks). Renderer, timeline and
     animation code read and write the same storage;
   - `submobjects`/`parents`/family cache and z_index order in Rust with
     change notifications; Python list-style access/iteration in `get_family`,
     `add`, `remove`, `set_submobjects`, `become` delegates to Rust;
   - batch interpolation/animation helpers in Rust (used by built-in
     animations and `StructuredArray.interpolate`) so a frame's transforms can
     run without Python per-field loops;
   - renderer submit accepts engine handles directly (no per-frame
     re-serialization of Python objects); the phase 3 engine display list
     becomes the only draw order and updates only on structural changes.
3. Remove legacy engine code and dependencies now that gates passed:
   - delete Python fallback engines (`renderer/gpu.py`, `drawing.py`,
     `material.py`, `pipeline.py`, `shared_buffer.py`, old `renderer.py`, old
     window internals, Python field-lines integrator, Python marching cubes,
     Python snapshot reference path) or keep only tiny pure-Python helpers that
     are still part of the public API; remove backend flags except maybe a
     diagnostic `engine_info()`;
   - remove dependencies no longer used by any live code (`wgpu`, `glfw`,
     `rendercanvas` once the Rust window is the default; `svgelements` and the
     optional Python `typst` package once the phase 2E Rust import path is the
     only one). Keep external LaTeX/dvisvgm binaries and `manimpango` (still
     used by `Text`). Do not remove
     `isosurfaces` unless `mobject/functions.py` (`plot_isoline`) is ported,
     and do not remove `scipy` while these still import it:
     `camera/camera_frame.py` and `camera/camera.py` (`Rotation`),
     `utils/space_ops.py` (`Rotation`), `utils/bezier.py` (`linalg`),
     `scene/scene.py` (`Rotation`), `mobject/vector_field.py` (`solve_ivp`),
     `mobject/svg/string_mobject.py` (`linear_sum_assignment`, `cdist`) and
     `tests/render_compare.py` (`ndimage`). Keep `numpy`, image/text/audio/video
     deps, external LaTeX/dvisvgm binaries, `trimesh` etc. that public features
     need. Check every remaining import before dropping anything. Run `uv lock`
     (commit only if asked).
   - add a one-time "Breaking changes" list if any public details changed
     (expected: none for scene APIs; internal renderer modules and mandatory
     extension for source installs are documented).
4. Final verification:
   - run all unittests, Rust tests/clippy/fmt;
   - run all relevant scenes in `example_scenes.py` in preview and `-w` render
     mode, compare selected frames to pre-rewrite goldens;
   - manual interactive checklist from phase 5 and timeline/slides/hot reload;
   - run benchmarks and write final numbers vs `benchmarks/baseline_python.json`
     into the summary/docs;
   - import-time check without GPU; wheel install check in clean venv on
     Windows (plus CI Linux/macOS);
   - new tests use the public API; remove internal-only Python fallback tests
     once the old paths are gone;
   - update README/USAGE/STRUCTURE/AGENTS/ROADMAP status and docs where
     install/architecture changed.

Gate 6 (definition of done for the rewrite): feature parity verified; Rust
engine is the only engine path; tests/goldens/benchmarks pass; performance
targets met; docs updated.

---

### Phase 7 — Roadmap follow-ups enabled by this rewrite (separate plans)

Do not implement as part of parity unless the user asks. The architecture from
phases 0-6 must make these straightforward:

- **Deterministic physics layer**: new `crates/phanim-physics` +
  `phanimlib/physics/`; semi-implicit Euler at fixed 1/240 s inside an
  accumulator decoupled from render `dt`; bodies, gravity, springs (coiled
  mobject geometry from Rust), plane/sphere collisions; expression-compiled
  force functions or Python callbacks; deterministic seeds and snapshot/replay
  integrated with the Rust timeline store (phase 4) so seeking is deterministic
  across preview and `-w` renders.
- **GPU-accelerated mobjects / FieldLines**: lower the `phanim-expr` IR to
  WGSL compute shaders or add GPU path-line tracing; keep CPU path as fallback.
  This is why the expression IR is simple and side-effect-free.
- **Physics-based lighting / PBR**: extend the renderer's generic material
  system with new WGSL shaders/layouts; glTF model import uses core geometry
  and material descriptors.
- **Better interactivity API**: built on the Rust window event host;
- **Optics / chemistry / astronomy mobjects**: geometry built with core
  kernels, shaders through the existing material system.

---

## 8. Testing, parity and benchmarking summary

- **Unit tests**: existing `tests/` suite must keep passing with the Rust
  backend default. New CPU tests: core math, expression compiler, field lines
  differential, implicit surface differential, import differential (Typst,
  LaTeX, SVG), snapshot differential, public API fixture, event mapping.
- **Rust tests**: `cargo test --workspace` for core/expr/render logic without
  Python; `naga` shader validation tests; panic/error mapping tests.
- **GPU golden tests**: skipped when no GPU/optional toolchain; compare frame
  mean/max difference and bad-pixel fraction against PNG goldens generated
  before each phase flips; per-feature scene list from phase 0.
- **Differential tests while migrating**: run both `PHANIM_ENGINE=python` and
  `PHANIM_ENGINE=rust` on random inputs/scenes and compare with documented
  tolerances (floating math ~1e-9; rendered images via golden metrics).
- **Benchmarks**: `benchmarks/` scripts print JSON; keep
  `benchmarks/baseline_python.json` and update after each phase. Required
  command for manual checks:
  `uv run python -m unittest discover -s tests`
  plus `PHANIM_ENGINE=rust uv run python -m unittest discover -s tests`
  during migration.
- **Manual checks** (do not run window scripts in automated chat tests):
  `tests/preview_window.py`, `tests/render_compare.py`, `tests/readback.py`,
  `tests/bounding_box.py`, `tests/surface_order.py`, `test.py` showcase scenes.
- Never modify/delete `test.py`, `test.wav`, `skybox.png` (untracked local
  scene assets per AGENTS.md).

Performance targets checklist:

| Area | Baseline | Target |
| --- | --- | --- |
| FieldLines fast (dipole) | ~21 ms | 1-3 ms |
| FieldLines accurate (dipole) | ~89 ms | 5-10 ms |
| Moving dipole preview | far below realtime | >= 30 fps end-to-end |
| ImplicitSurface (compiled expr) | current Python marching cubes | >= 5x extraction/rebuild |
| Typst/LaTeX/SVG import | Python compile + XML/SVG parsing | compiled in Rust, cached re-import near zero, realtime glyph-heavy scenes |
| Renderer per-frame Python work | resolve/group/upload in Python | major reduction, P-03/P-04/P-06 fixed |
| Timeline snapshot record/seek | full Python copies every frame | large CPU and memory reduction; exact seek parity |
| FieldLines/Physics determinism | deterministic | bit-identical across preview/headless/final renders for same seed/input |

---

## 9. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| FFI/copy overhead cancels Rust gains | Zero-copy buffer protocol, batch calls, version-based uploads, measure crossing cost in benchmarks every phase; avoid per-point Python callbacks via expression compiler + batched fallback |
| Expression compiler misses real user code | Keep transparent fallback to Python callback; test with example scenes including closure/`ValueTracker` and loop-heavy functions; optionally let users pass precompiled functions later if needed |
| wgpu-py vs wgpu-rs rendering differences | Same WGSL sources/passes/states; generic material descriptors; golden-image gate per phase; keep old backend behind flag until matched; `naga` validation tests |
| Custom mobjects/styles break | Dtype/shader descriptors are data-driven, not hardcoded; explicit tests for custom dtype/shader and `ShaderStyle` snippets; grow `data_dtype`/`uniform_dtype` support generically |
| Typst/LaTeX/SVG import differs from Python | Differential curve/tree/style tests against the old path; pin Typst crate version and fonts; keep simplified-SVG fallback tests; missing LaTeX/dvisvgm skips cleanly as today |
| Window event-loop/platform issues (winit vs manual GLFW pump, DPI, hot reload) | Keep manual pump facade and old window fallback until manual checklist passes; factor pure event/geometry logic for tests; Windows first (dev machine), then CI/Linux/macOS checks |
| Timeline restore misses Python-only state | Generic Python attribute hook for custom state; differential tests with subclasses/updaters/effects; keep `SceneState` semantics and reference tests |
| Build complexity / Rust toolchain friction | Binary wheels for all supported platforms/Python versions; document Rust only for source installs; keep pure-python fallback during migration; simple `uv sync` workflow via maturin |
| GIL deadlocks / panics crossing FFI | Single bridge crate, strict lock-before-callback rules, `allow_threads` only around pure Rust, `catch_unwind` at every entry, tests for error paths |
| Performance regressions in unprofiled areas | Record baseline benchmarks before changes; phase gates compare numbers; keep old path toggle until gate passes |
| Scope creep into roadmap features | Parity gate excludes physics/PBR/GPU/optics; phase 7 lists them separately; do not add new visual features during rewrite |

---

## 10. Decisions to confirm with the user

Recommended defaults are marked. Confirm or change before implementation
starts:

1. **Wheel strategy**: per-interpreter wheels for CPython 3.12-3.14 on
   Windows/Linux/macOS (recommended) vs trying abi3. Source installs require
   Rust stable; binary wheels do not.
2. **Window rewrite scope**: include phase 5 (Rust winit window/present/input
   host) in this rewrite (recommended; keeps the whole engine in Rust,
   eliminates glfw/rendercanvas), or defer it until after renderer/timeline.
3. **Old Python engine after completion**: remove fallback code in phase 6
   (recommended; tests keep golden/differential fixtures), or keep a
   `PHANIM_ENGINE=python` escape hatch.
4. **Timeline storage**: keep exact per-frame snapshots with shared/deduped
   buffers (recommended; no visible behaviour change), rather than reducing
   recorded frames or interpolating on seek.
5. **Physics roadmap implementation**: keep as a separate plan after parity
   (recommended), with phase 2/4 work only exposing the hooks it needs.

---

## 11. Execution rules for whoever implements this

- Start only after user approval of this plan; implement phase by phase, one
  gate at a time. Do not start phase N+1 by default while phase N's gate is
  unmet.
- Do not commit/tag/push/publish unless the user asks. When updating
  `pyproject.toml`, update `uv.lock` too once commits/changes are requested.
- Keep changes beside the closest existing feature and preserve naming/style.
- After each phase: update docs as required by AGENTS.md, run the tests and
  benchmarks for that gate, and report results and any user-visible changes.
- If implementation reveals a needed breaking change, stop and ask; add it to
  an explicit breaking-changes list with migration notes.
