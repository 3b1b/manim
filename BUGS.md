# Code review: bugs, bottlenecks and structure

A pass over the fork's own code: the wgpu renderer (`manimlib/renderer/`), the new
shaders, shader styles, fractals, Typst, video, the preview timeline and the window.
Upstream ManimGL code was only read where the fork changes it.

**Nothing here is fixed.** Each entry says what is wrong, what the fix looks like, and
roughly how big it is (S = a few lines, M = a function or a file, L = a design change).

Effort is not the same as importance: the first section has the bugs that produce wrong
output or crash, the second the ones that cost time.

---

## 1. Correctness bugs

### B-01 — `Typst.font_size` is wrong, and compounds on every scale
**File:** `manimlib/mobject/svg/typst_mobject.py`, `Typst.__init__`
**Problem:** `__init__` sets `self.font_size = font_size`, then calls `self.scale(...)`.
`Mobject.scale` calls `_handle_scale_side_effects` on every family member, and `Typst`
implements that by multiplying `font_size`. So the reported size is the requested size
times the scale factor, and a later `scale()` multiplies that again.
Measured: `Typst("x", font_size=48).font_size` is `0.179`, not `48`; `scale(2)` then gives
`0.358`.
**Fix:** apply the initial scale before the attribute is set, or skip the side effect
during construction (a flag, or set `font_size` after `self.scale(...)`).
**Size:** S.

### B-02 — Shader snippets are inserted with a regex, not a plain replace
**File:** `manimlib/renderer/material.py`, `Material.get_code`
**Problem:** `re.sub(old, new, code)` treats `new` as a replacement string, where
backslashes are escapes. A snippet with `\` (a WGSL comment, a future escape) raises
`re.error: bad escape`, and `\1`-style text is substituted instead of kept. The `old`
side is a fixed placeholder today, but nothing keeps it literal.
**Fix:** `code.replace(old, new)`, which is what these substitutions mean.
**Size:** S.

### B-03 — Ambient light and the rim accent are skipped for shading `(0, 0, 0)`
**File:** `manimlib/shaders/inserts/finalize_color.wgsl`, `add_light`
**Problem:** `if (all(mob.shading == vec3f(0.0))) { return color; }` returns before the
ambient mix, so a mobject whose shading is all zeros gets no ambient lift and no rim
accent at all. A user who calls `set_shading(0, 0, 0)` to turn off direct light also
turns off the scene-wide ambient, which is not what the name or the plan says. The base
`Mobject` default is `(0.0, 0.0, 0.0)`, so `Camera.set_lighting(ambient_intensity=...)`
has no effect on flat vector mobjects at all. That is most likely what is wanted for flat
shapes, but it is nowhere said, and it makes the ambient control look broken in a 2D
scene.
**Fix:** do the ambient and rim terms before that early return, and let the early return
only skip the three direct lights.
**Size:** S.

### B-04 — Ambient is mixed over the lit color, which dims highlights
**File:** `manimlib/shaders/inserts/finalize_color.wgsl`, `add_light`
**Problem:** `result = mix(result.rgb, ambient, ambient_intensity)` pulls the whole result
toward the ambient color, including bright, lit faces. The comment says it lifts the dark
side "without flattening the key light's highlights", but mixing lowers lit pixels toward
ambient, which is the opposite. The visible effect is a global dimming that has to be
compensated by raising the light intensity.
**Fix:** add ambient weighted by how unlit a point is, e.g.
`result.rgb + ambient * (1 - diffuse)`, or apply ambient before the lights and let them
add on top.
**Size:** S.

### B-05 — Rim light is counted twice
**File:** `manimlib/shaders/inserts/finalize_color.wgsl`, `add_light`
**Problem:** the rim light is applied once as an ordinary point light
(`apply_direct_light(..., frame.rim_position, ...)`), and again as a view-angle accent
whose strength is `frame.rim_intensity`. Moving or dimming the rim light changes two
effects at once, and the accent also reads `mob.shading.y` (gloss) as its strength, which
mixes two unrelated controls.
**Fix:** pick one meaning for the rim light. Either it is a point light or it is a
silhouette accent with its own strength field.
**Size:** S.

### B-06 — `float_to_color` divides by zero and has no colormap-length check
**Files:** `manimlib/shaders/inserts/finalize_color.wgsl`, `manimlib/mobject/mobject.py`
(`set_color_by_xyz_func`)
**Problem:** `(value - min_val) / (max_val - min_val)` is `0/0` when the range is empty
(a constant function), which produces NaN colors. The WGSL signature also fixes the
colormap at `array<vec3f, 9>`, while `get_colormap_code` builds an array of whatever
length the colormap has. A colormap that is not nine colors fails to compile.
**Fix:** guard the range (`max(max_val - min_val, 1e-6)`), and either pass the colormap
size into the generated shader or fix the sample count in Python to nine.
**Size:** S.

### B-07 — Normalizing a zero vector when a light or the camera sits on a point
**File:** `manimlib/shaders/inserts/finalize_color.wgsl`, `apply_direct_light`
**Problem:** `normalize(light_position - point)` and
`normalize(frame.camera_position - point)` are undefined when the distance is zero, which
happens whenever a light (or the camera) is moved onto the surface. The result is NaN
colors on the affected pixels, usually black or white speckle.
**Fix:** use a fallback direction when the squared length is near zero
(`select(vec3f(0, 0, 1), to_light, length2 > 1e-12)`).
**Size:** S.

### B-08 — `SurfaceDrawing` re-sorts triangles every frame
**File:** `manimlib/renderer/drawing.py`, `SurfaceDrawing.write_uniforms` /
`order_triangles_by_depth`
**Problem:** for a surface that is see-through, or that asked for `sort_to_camera`, the
triangles are gathered (`get_triangles()`), sorted (`argsort`) and uploaded
(`write_buffer`) on every frame, even when neither the points nor the camera moved. Cost
grows with triangle count: a 256×256 grid is about 130k triangles sorted per frame. The
order buffer is also destroyed and recreated whenever its size changes by even one byte.
**Fix:** remember the point-array version and the camera position used for the last sort,
and skip when both are unchanged. Grow the order buffer instead of remaking it.
**Size:** S.

### B-09 — Cached images and videos are never invalidated on reload
**File:** `manimlib/renderer/gpu.py`, `Gpu.texture`, `Gpu.texture_stack`
**Problem:** textures are cached by file path and by stack key for the life of the
device, and the window's device outlives every scene. `Scene.check_for_source_reload`
clears the shader-file cache but nothing clears these. So editing `skybox.png` or a video
file and saving the scene shows the old image until the window is closed.
**Fix:** bump a reload generation number and drop `Gpu.textures` / `Gpu.stacks` (and the
drawings that hold their views) when it changes.
**Size:** S.

### B-10 — Shader modules and pipelines accumulate across reloads
**File:** `manimlib/renderer/gpu.py` (`modules`, `pipelines`, `layouts`, `samplers`),
`manimlib/renderer/renderer.py` (`materials`)
**Problem:** `Gpu.module` is keyed on the whole generated shader source, which includes
the style snippet. Every reload that changes a snippet string builds a new module and a
new pipeline, and both stay on the device forever. A long editing session leaks GPU
objects and memory, one set per edit.
**Fix:** keep a cache generation alongside the reload generation, and rebuild the caches
when it changes (they are cheap to rebuild compared with a reload).
**Size:** M.

### B-11 — Two styles on one mobject share one parameter block
**File:** `manimlib/mobject/style.py`, `ShaderStyle.apply_to_vmobject`
**Problem:** every style writes `style_params` on the mobject (`set_uniform(...,
style_params=self.params)`), and every snippet reads `mob.style_params`. A second style
overwrites the first's values, and both snippets then read the second's numbers. Nothing
warns.
**Fix:** give each style its own slot (a per-style uniform field, or a small array indexed
by style), or reject a second style on the same target with a clear error.
**Size:** M.

### B-12 — Timeline segments keep stale frame indices after a seek branch
**File:** `manimlib/scene/timeline.py`, `record_frame` (the `t <= frame_times[-1]` branch)
**Problem:** after a seek backwards, frames after the playhead are dropped and segments
are filtered by `end_time <= t` only. A kept segment's `start_frame` / `end_frame` can
point past the new end of the list, so `previous_segment` / `next_segment` seek to a wrong
frame or clamp to the end.
**Fix:** clamp each surviving segment's frame indices to `len(self.frames) - 1`, and drop
any that no longer fits.
**Size:** S.

### B-13 — Video sources stay open for the life of the process
**File:** `manimlib/mobject/types/video_mobject.py`, `VideoSource._sources`
**Problem:** a class-level dict keeps every `av` container (file handle, decoder, and up
to 64 MB of frames) until the process exits. Reloading a scene that uses video keeps the
old handles, and on Windows a file stays locked.
**Fix:** key the cache weakly, close containers that no mobject holds any more, and clear
the cache on reload with the texture caches.
**Size:** M.

### B-14 — Typst SVG cleanup removes all top-level paths and all `defs`
**File:** `manimlib/utils/typst_file_writing.py`, `simplify_typst_svg`
**Problem:** the cleanup strips every top-level `<path>` (not only the page background it
means to remove) and then removes the whole `<defs>` element. Anything Typst puts there,
such as clip paths or gradients, is lost, and any real top-level path disappears.
**Fix:** remove only the first full-page rectangle, and keep `defs` (or inline what it
defines) rather than dropping it.
**Size:** S.

### B-15 — `Posterize` and other effects rebuild textures without freeing the old ones
**File:** `manimlib/renderer/postprocess.py`, `Bloom._ensure_resources` and
`ShaderPostProcessingEffect._ensure_resources`
**Problem:** a resize (every window resize, and every switch to output resolution) makes
new bloom textures, views, samplers, layouts and pipelines, and drops the old ones on the
floor. Freed only when Python collects them, so a long resize session holds several frames
of full-size textures.
**Fix:** call `destroy()` on the old textures before replacing them, and reuse the sampler
and layouts across sizes.
**Size:** M.

### B-16 — `Scene.add` walks the whole scene on every add when a theme is set
**File:** `manimlib/scene/scene.py`, `Scene.add`
**Problem:** with a theme, every `add` builds `set(self.get_mobject_family_members())` from
scratch. Adding n objects one at a time is O(n²) family traversals, and a themed scene is
exactly the case with many adds.
**Fix:** keep the set on the scene, updated by `add` / `remove` / `replace`.
**Size:** S.

### B-17 — The bind-group window never shrinks
**File:** `manimlib/renderer/shared_buffer.py`, `claim`
**Problem:** the bind-group window is set to the widest claim ever made and never shrinks.
A single large mobject that is later removed keeps every bind group sized for it, and each
buffer grows to that size and stays. In a scene that adds one very large text and then a
lot of small ones, every small draw binds a window far larger than it reads.
**Fix:** shrink the window back when a frame's widest claim is smaller, remaking bind
groups only when the value actually changes.
**Size:** S.

### B-18 — A bind group is made for every presented frame
**File:** `manimlib/window.py`, `Window.present`
**Problem:** `device.create_bind_group(...)` runs on every frame that reaches the screen,
although the group depends only on `self.frame_view` and `self.present_sampler`, which
change rarely. Each call allocates a bind group in the driver for the life of the frame,
and the present path is the one place where a frame must not stall.
**Fix:** keep the bind group and rebuild it only when `frame_view` is a different object.
**Size:** S.

---

## 2. Performance bottlenecks

### P-01 — Colored pencil hatching is a Python loop of point-in-path tests
**File:** `manimlib/mobject/style.py`, `ColoredPencilStyle._make_hatches`
**Problem:** for every hatch line it samples the span at `min(spacing * 0.45, 0.025)`
units and calls `SkiaPath.contains` for each sample from a Python generator. For a shape a
few units wide that is thousands of calls per path, and a text object has tens of paths,
so applying the theme to text can take seconds. It is also the slowest part of
`StyleShowcase`.
**Fix:** build one coarse coverage mask with a few vectorized scanlines, or compute the
inside intervals with the Bezier curves directly, instead of one Python call per sample.
Also raise the sample step to about `spacing * 0.5` (the noise hides the coarseness).
**Size:** M.

### P-02 — Every frame is compared against a full copy of the previous frame
**File:** `manimlib/scene/scene.py`, `SceneState.__init__` with
`Mobject.looks_identical`; `manimlib/scene/timeline.py`, `record_frame`
**Problem:** each recorded frame compares every point and uniform of every changed mobject
(`np.array_equal` twice per family member) and then copies every mobject that differs. For
a preview of a long, busy scene that is both the main per-frame CPU cost and the largest
memory use: the timeline holds a copy of the scene per frame.
**Fix:** record snapshots per segment or at a fixed stride (say every third frame) and
interpolate on playback; or store only the mobjects that an animation touched. Either is
a change to how `record_frame` is called, not to `SceneState` itself.
**Size:** L.

### P-03 — Re-gathering runs scans the whole uniform buffer several times a frame
**File:** `manimlib/renderer/renderer.py`, `Renderer.compare_uniforms` / `group`;
`manimlib/renderer/shared_buffer.py`, `matching_claims`
**Problem:** whenever any mobject's uniforms changed, the whole used part of each uniform
buffer is reshaped and compared element by element, then every drawing is re-batched with
`batch_by_comparison`. A pure movement or camera move does not trigger it, but a fade, a
colour change, or any new mobject does, so most frames of a scene that is not only moving
things pay a pass over the whole uniform buffer.
**Fix:** answer the same question from the uniform versions already recorded per drawing
(a run continues when the previous drawing's version did not change), which removes the
buffer scan. Keep the scan as the fallback for the first frame.
**Size:** M.

### P-04 — `Renderer.resolve` rebuilds the whole draw list every frame
**File:** `manimlib/renderer/renderer.py`, `resolve`
**Problem:** every frame walks `get_family()` for every top-level mobject and rebuilds a
dict and a list, with a `len(mob.data) == 0` check and a `draws()` call per member. For a
text-heavy scene that is a few thousand Python calls per frame, before any drawing.
**Fix:** cache the flattened list of drawing members on the scene's mobject version, and
only re-walk when a mobject is added, removed, or replaced.
**Size:** M.

### P-05 — Preview overlay rebuilds number mobjects ten times a second
**File:** `manimlib/scene/timeline.py`, `TimelineOverlay.update` with
`DecimalNumber.set_value`
**Problem:** `set_value` re-runs `set_submobjects_from_number` (copy or `become` per glyph,
then `arrange`), and `_layout_time_labels` re-positions the labels, twice per tenth of a
second, forever. The digit glyphs come from a cache, but the layout and copies do not.
**Fix:** update the digits in place (only the ones that changed), and update at most four
times a second; the label is 0.1 s resolution anyway.
**Size:** S.

### P-06 — Post-processing submits its own command encoder per pass
**File:** `manimlib/renderer/postprocess.py`, `Bloom.apply`,
`ShaderPostProcessingEffect.apply`, `_render_pass`
**Problem:** bloom is three separate encoders and three `queue.submit` calls, after the
scene's own pass has already been submitted. Each submit is a chance for the driver to
stall, and the same bind groups and pipelines could be recorded into the frame's encoder.
**Fix:** let the camera hand effects one encoder for the whole frame.
**Size:** M.

### P-07 — The timeline's transport HUD is drawn as ordinary mobjects every frame
**File:** `manimlib/scene/scene.py`, `draw_frame` and the overlay in
`manimlib/scene/timeline.py`
**Problem:** the overlay's ten mobjects (backdrop, icons, bar, labels, ticks) join the
draw list on every captured frame, so they go through resolve, material lookup and draw.
`track_fill.set_points_as_corners` and `playhead.move_to` also rewrite points every frame.
That is small per frame but it is constant work for something that changes only when the
playhead moves.
**Fix:** keep the HUD in its own small bundle, or update it only when the playhead moved
by more than a pixel.
**Size:** S.

---

## 3. Structure and design debt

### S-01 — `Gpu` has four jobs
**File:** `manimlib/renderer/gpu.py`
**Problem:** it creates the device, owns eight caches, hands out shared buffers, and also
records and submits render passes and bundles. The file is the place where three different
kinds of change meet, so every renderer change touches it.
**Fix:** split into a device holder (device, queue, frame uniforms), a cache object
(modules, pipelines, layouts, textures, samplers, buffers), and a recorder (passes and
bundles). No behaviour change.
**Size:** M.

### S-02 — Presenting is split between the camera and the window
**File:** `manimlib/camera/camera.py` (`capture`), `manimlib/window.py` (`show`,
`present`)
**Problem:** `capture` decides when to show (`if self.window is not None: self.window.show(...)`),
and `Window` owns the device and the present pipeline. The camera knows about windows and
the window knows about frames; neither can be tested alone.
**Fix:** give the camera a small `Presenter` interface (`show(frame_view)`), implemented
by the window.
**Size:** M.

### S-03 — Post-processing effects are built inside Python strings
**File:** `manimlib/renderer/postprocess.py`
**Problem:** every other shader is a `.wgsl` file with `#INSERT` support; the bloom shaders
are f-strings in Python, and each effect instance compiles its own modules with no cache,
so two `Bloom()` objects mean two pipelines with identical code.
**Fix:** move the three bloom shaders to `shaders/postprocess/`, and cache modules and
pipelines by code on the `Gpu`, as the rest of the renderer does.
**Size:** M.

### S-04 — `Material.get_code` takes a mobject but only reads its dtypes
**File:** `manimlib/renderer/material.py`
**Problem:** the signature suggests per-mobject work, but only `mobject.data.dtype` and
`mobject.uniforms.dtype` are used. Also `get_shader_code` returns `None` when a file is
missing, and that `None` goes to `create_shader_module`, which fails with a message about
a null module rather than about the missing file.
**Fix:** pass the two dtypes, and raise a clear error naming the file when it is missing.
**Size:** S.

### S-05 — `lru_cache` on an instance method
**File:** `manimlib/renderer/pipeline.py`, `PipelineState.resolved`
**Problem:** `@lru_cache` on a method keyed on `self` keeps every `PipelineState` alive for
the life of the process. The states are declared as module constants today, so the leak is
bounded, but it becomes unbounded as soon as a state is built per mobject.
**Fix:** use a module-level dict keyed on `(state, depth_test)` instead.
**Size:** S.

### S-06 — Two copies of the preview playback loop
**File:** `manimlib/scene/timeline.py`, `handle_live_playback` and `step_interact`
**Problem:** the two loops share about forty lines of the same pacing, seeking and
EndScene handling, written twice and already slightly different (one breaks at the end,
the other stops playing).
**Fix:** one helper that runs a single step, called by both.
**Size:** S.

### S-07 — `Window` depends on private rendercanvas members
**File:** `manimlib/window.py`, `glfw_window` property and `poll_events`
**Problem:** `self.canvas._window` and `self.canvas._process_events()` are private, and
`RenderCanvas` also has `force_draw` / `get_context("wgpu")` in a fast-moving API. A
rendercanvas update can break the preview with an `AttributeError` inside a frame.
**Fix:** pin the dependency in `setup.cfg`, and put the two private uses behind a small
compatibility layer with a version check.
**Size:** S.

### S-08 — Typst audio suspension reaches through private state
**File:** `manimlib/utils/typst_file_writing.py`,
`suspend_preview_audio_during_typst_work`
**Problem:** it reads `manim_config.run.current_scene`, then
`scene.timeline._audio_player` and calls `timeline._sync_audio(...)`. That is four layers
crossed by private names, and it silently does nothing when any of them change.
**Fix:** let the timeline expose `suspend_audio()` / `resume_audio()`, and have the scene
register itself somewhere with a public name.
**Size:** S.

### S-09 — Style application is tracked in an ad-hoc attribute
**File:** `manimlib/mobject/style.py`, `StyleModifier._signature` and `_apply_members`
**Problem:** "already applied" is a `set` of strings built from `repr(vars(self))` on a
plain attribute. A style whose attribute has an unstable repr (an array, an object) gets a
new signature each call and is applied again; the set also grows without bound and is
copied in `become`.
**Fix:** compare the modifier object itself (or a tuple of its values) against a list, and
declare which attributes make up the identity.
**Size:** S.

### S-10 — Shader/Python constants duplicated by hand
**Files:** `manimlib/renderer/drawing.py` (`stroke_verts_per_curve = 6 * (32 - 1)`) and
`manimlib/shaders/stroke.wgsl` (`MAX_STEPS: i32 = 32`); `float_to_color`'s
`array<vec3f, 9>` and `N_MANDELBROT_COLORS = 9`.
**Problem:** two numbers must agree for a stroke to draw correctly, and one of them is
not checked. `module_specs` already validates the border declaration string; the step
count is not validated.
**Fix:** keep the constant in one place, or read it out of the shader source and assert.
**Size:** S.

### S-11 — `interactive_scene.py` and `scene.py` are too large to change safely
**Files:** `manimlib/scene/interactive_scene.py` (667 lines), `manimlib/scene/scene.py`
(1405 lines)
**Problem:** `scene.py` holds lifecycle, timeline glue, zones, themes, sound, reload,
resolution handling and the FPS overlay. `interactive_scene.py` holds camera gestures,
selection, text boxes and clipboard. Most regression risk in the fork sits in these two.
**Fix:** move the FPS overlay to the timeline module and the camera gestures to a helper
object; no API change.
**Size:** M each.

---

## 4. Portability and fragile assumptions

### R-01 — Render bundles have no fallback
**File:** `manimlib/renderer/gpu.py`, `bundle`; `manimlib/renderer/renderer.py`,
`Bundling.take`
**Problem:** `create_render_bundle_encoder` is optional in wgpu and not supported on every
backend. When it fails, the exception happens inside a frame, so the preview stops rather
than running slower. `Renderer(bundle=...)` is the only switch, and it is set from config,
not from a failure.
**Fix:** catch the error once, log it, and set `bundling.allowed = False`.
**Size:** S.

### R-02 — The present path assumes a non-sRGB surface format
**File:** `manimlib/window.py`, `configure`
**Problem:** the chosen format is `get_preferred_format(...)` with `-srgb` removed, which
relies on the surface listing a plain format that matches. On a backend that offers only
sRGB, the `removesuffix` does nothing and the frame gets gamma-encoded twice, washing it
out.
**Fix:** pick a format from `canvas.get_supported_formats(adapter)` explicitly, and
document the choice next to the shader.
**Size:** S.

### R-03 — Texture kinds are string tags shared by name
**Files:** `manimlib/renderer/shader_source.py` (`TEXTURE_KINDS`),
`manimlib/renderer/texture.py` (`kind`)
**Problem:** the kind is a bare string on both sides ("2d", "2d-array"), mapped to WGSL and
wgpu values in two places by hand. A new kind means editing both, and a typo is a compile
error from a generated shader with no line number to point at.
**Fix:** one enum with the type name and the wgpu dimension on it.
**Size:** S.

---

## 5. Smaller items, worth a line each

- **`manimlib/mobject/fractals.py`, `PlaneFractal`:** draws `verts_per_record * records` =
  24 vertices for four corners, of which the shader uses six and discards the rest. Harmless
  but it hides the real count; a `vertices` override would say what is meant.
- **`manimlib/scene/zone.py`, `Zone.add`:** shifts every added mobject by the zone offset,
  so adding the same mobject twice (or re-adding after a `remove`) shifts it twice.
- **`manimlib/scene/timeline.py`, `_sync_audio`:** called from every `seek_frame` with
  `sync_audio=True`, which during scrubbing means a device call per mouse move.
- **`manimlib/renderer/gpu.py`, `render_pass`:** submits in `finally`, so an exception in
  the middle of a frame submits a half-recorded pass.
- **`manimlib/shaders/true_dot.wgsl`:** repeats the `mob.shading != vec3f(0.0)` test that
  `add_light` already makes, so the two can drift apart.
- **`manimlib/mobject/numbers.py`, `char_to_cahced_mob`:** `lru_cache` on a function with
  `**text_config`, so an unhashable value there raises `TypeError` instead of a useful
  message; the name is also misspelled.
- **`manimlib/window.py`, `get_position`:** indexes `POSITION_STEPS` with the raw characters
  of the config string, so a typo is a `KeyError` at startup.
- **`manimlib/scene/scene.py`, `get_top_level_mobjects`:** O(n²) family membership; unused
  by the fork's own code but public.

---

## Suggested order

1. The wrong-output bugs that are cheap: B-01, B-02, B-03, B-05, B-06, B-07, B-12.
2. The ones that matter in a session: B-09, B-10, B-08, R-01.
3. The frame-time work, measured first: P-03, P-04, P-05, P-06.
4. P-01 and P-02 last: both are real, both are larger, and both change behaviour a user can
   see (hatch density, snapshot granularity).
