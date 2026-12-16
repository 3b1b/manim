# Plan: FieldLines preview, build speed, and in-place update

## Goal

Make `FieldLines` faster in the live preview window. Keep the current accurate
result for final video renders. Add an option on `FieldLines` for cases that
need accurate lines in the preview. Reduce mobject build cost. Add a small
`FieldLines`-only way to update lines when the field changes without remaking
all line and arrow mobjects every frame.

## Measured basis

Dipole example: 35 lines, 122 arrows, current build ~0.097 s. Each curve can
run up to 30 units in each direction.

- Current accurate RK4, `step_size=0.1`, `max_steps=300`: trace ~0.063 s,
  mean shape error 0.0013, max 0.019 scene units.
- Midpoint, `step_size=0.2`, same length: trace ~0.021 s, mean error 0.071,
  max 0.300.
- Adaptive RK4, max step 0.5, min step 0.01, target turn 10° per step:
  trace ~0.013 s, mean error 0.033, max ~0.22 to the reference curve. The gap
  to the reference is up to ~0.32 where curves stop earlier near charges.
  This is faster and more accurate than midpoint 0.2.
- Fixed line and arrow build cost is ~0.030 s. Fast preview should be ~0.043 s
  per rebuild, about 23 fps for this example.
  - Arrows: ~0.018 s.
  - Lines: ~0.012 s.
- A sampled grid (cell 0.25) was accurate (mean 0.0049, max 0.022) but slower
  than the exact field for this cheap vectorized field (trace 0.098 s vs
  0.053 s). Do not add a grid path now.

## Behaviour: quality option

- `quality="accurate"` uses the current RK4 path unchanged.
- `quality="fast"` uses adaptive RK4:
  - max step 0.5 scene units, min step 0.01, initial step 0.1.
  - target turn 10° per accepted step. The next step is
    `clamp(h * clamp(target_angle / turn_angle, 0.5, 2.0), 0.01, 0.5)`.
  - preserve the current length budget:
    `budget = step_size * max_steps`, capped by `max_length` when it is set.
  - stop a row when it leaves the ranges, the field is too weak, the budget
    is reached, `max_steps` is reached, the next step would hit the minimum,
    or one step turns more than 40°.
  - stop rules near charges mean fast curves can end slightly before accurate
    curves.
- `quality="auto"` (default) picks `fast` only when a scene is running with a
  live preview window and not writing a movie. It picks `accurate` for final
  movie renders, headless use, and direct `FieldLines` construction with no
  scene.
- Add one option only: `quality` on `FieldLines`, with values `auto`, `fast`,
  and `accurate`. There is no scene setting and no CLI flag.
- The low-level `integrate(step)` keeps its explicit fixed step. `line_paths()`
  uses the selected solver.
- Preview and final renders can differ slightly because of the solver. This is
  expected. The accurate override is for presentation or cases where that
  difference matters.

## Behaviour: low-risk build fixes

These keep the same look and the same number of lines and arrows.

1. Write arrow fill colors directly as RGBA arrays.
   - Do not call `rgb_to_color` once per arrow and then convert back to RGB
     inside `set_fill`.
   - Compute the RGBA values once for all arrows, build the arrow template
     once, and write `fill_rgba` and `fill_rgba_end` directly on each copy.
   - For a fixed color, convert it once.
2. Trim single-subpath line setup.
   - Each line is one subpath. Write `subpath_range` directly for a single
     subpath instead of running the general end-finding and Python loop in
     `set_subpath_range`.
   - Write the fixed-size line points directly instead of going through the
     general resize path where the size does not change.
   - Keep the existing general path for anything that is not a single smooth
     path.

Do not change arrow spacing in fast mode and do not change the
`arrow_spacing=None` default. Users who want fewer arrows can set
`arrow_spacing` themselves.

## Behaviour: in-place FieldLines update

Add a small update path that only works for `FieldLines`. Do not add a general
mobject reuse system.

- Add `FieldLines.refresh()`. It traces the lines again from the current
  `self.func` and writes the result into the existing line and arrow mobjects.
  It does not create new mobjects during normal updates.
- Usage with a changing field:
  ```python
  field_lines = FieldLines(dipole, axes, density=0.5, arrow_spacing=1.5)
  field_lines.add_updater(lambda mob: mob.refresh())
  self.add(field_lines)
  ```
  This replaces `always_redraw(lambda: FieldLines(...))` for this example.
- Lines:
  - Allocate one line mobject slot per seed at construction.
  - Give every line slot a fixed point count of `2 * max_points_per_line - 1`.
  - On refresh, decimate and pad the path to `max_points_per_line` anchors,
    smooth it, and write the points into the fixed arrays. Padding repeats the
    last anchor.
  - Write `subpath_range`, stroke colors and stroke widths into the existing
    arrays. Keep taper widths tied to the real path, not the padded tail.
  - If a seed has no path (weak field or no movement), hide its slot with zero
    stroke alpha and collapsed points. It can become visible again later.
- Arrows:
  - Keep one arrow mobject pool shared by all lines. The pool grows only when
    an update needs more arrows than before. It never shrinks.
  - Reuse slots in a stable order: line order, then distance along the line.
  - Write arrow points and fill colors directly into active slots. Hide unused
    slots with zero fill alpha.
  - The first update may still add arrows if the initial count was low. After
    the pool has reached the peak count, updates create no mobjects.
- Fixed shape:
  - Seed coordinates, `max_points_per_line`, `arrow_spacing`, arrow size and
    stroke style stay fixed during refresh. Only the field output changes,
    for example through a `ValueTracker` closure.
  - Changing these options needs a new `FieldLines` (or a full rebuild).
    `refresh()` may fall back to a full rebuild when the fixed inputs no
    longer match.
- Timeline:
  - `refresh()` reads the current trackers, like `always_redraw` does.
  - Pool growth changes the number of submobjects. Check that scene snapshots
    and seeking restore the same picture as a fresh build at that time.

## Final revision: more realtime ideas

Target: at least 30 fps in the live preview for the dipole example, so the whole
frame must fit in about 33 ms. Fast tracing costs about 13 ms, which leaves
about 20 ms for geometry writes, color writes, uploads, drawing and timeline
recording. Measure each idea before keeping it.

1. Do less work inside `refresh()`:
   - Build and cache the magnitude color function once, not on every draw. It
     only depends on `magnitude_range` and `color_map`.
   - Map line colors in one batch. Stack the resampled magnitudes of all lines,
     call the gradient function once, then copy each line's slice into its
     `stroke_rgba` array. This keeps exact colors and removes per-line calls.
   - Keep scratch arrays on the instance for anchors, smooth points and arrow
     geometry, sized from `max_points_per_line` and the arrow pool. Reuse them
     every refresh instead of allocating new arrays per line.
   - Write each changed line with one `with line.data.being_written()` block:
     points, colors, widths and `subpath_range`. That gives one version bump per
     line instead of several.
   - Do not rewrite fixed per-record fields on refresh. Every line slot has the
     same fixed point count, so stroke widths (flat or tapered) stay unchanged.
     Stroke colors stay unchanged when `color_by_magnitude` is false and alpha
     stays constant when it is true. Only the parts that depend on the field are
     written each refresh.
   - Remember which arrow slots and line slots are hidden. Hide a slot once when
     it becomes unused. Do not write it again while it stays hidden, so its
     data version does not change and the renderer skips its upload.
   - Compute arrow world points for all active arrows in one batched numpy
     operation, then write each arrow's points and fill RGBA directly. Do not
     build Python lists of specs or copy the Arrow template on refresh.
2. Trim tracing work:
   - For fast mode, add an internal field call that returns directions and speeds
     without converting back to coordinate space for RK4 stages whose
     coordinates are unused. Keep the accepted-point call that checks ranges.
   - Keep the accurate path unchanged. Only tune fast-mode step limits after a
     timing breakdown shows tracing still takes most of the frame.
3. Know the cost outside `FieldLines`:
   - The preview timeline records a `SceneState` every frame. When the field
     changes every frame, every line and every active arrow differs from the
     last frame, so the snapshot compares and copies all of them. This is the
     known cost in `BUGS.md` P-02. Measure it on the moving dipole example.
     Do not change the timeline system in this task; record the cost and leave a
     note for follow-up.
   - Lines have no fill and share uniforms, so the renderer can group their
     strokes. Arrows are filled mobjects with a fill color in each mobject's
     uniforms, so arrows with different magnitude colors are separate draws.
     Measure `camera.capture` after `refresh()` is in place. If arrow draws
     dominate, note it as follow-up rather than adding a shader change here.
   - Replacing `always_redraw` with `refresh()` also removes the per-frame
     `become` and family rebuild that the example pays now.
4. Only if 30 fps is still missed:
   - Document a user-side updater that refreshes every second frame, for example
     by counting updater calls or keeping a time accumulator. Do not add a new
     option unless the user asks for it.

## Implementation steps

1. `phanimlib/mobject/vector_field.py`:
   - Add a small helper to resolve `quality` from the argument and the active
     scene's window/file-writer state.
   - Add adaptive RK4 batch integration, reusing the existing active-row
     filtering, first-stage reuse, bidirectional batching, and preallocated
     buffers. Add the direction-only field helper if timing shows it helps.
   - Keep the current accurate path equivalent to current behaviour.
   - Use the selected solver in `line_paths()`.
   - Apply build fix 1 in `_build_arrows`: direct RGBA, no per-arrow
     `rgb_to_color`.
   - Apply build fix 2 in line drawing: direct single-subpath `subpath_range`
     and fixed-size writes.
   - Add `refresh()` with fixed line slots and a growing arrow pool.
   - Cache the color function, batch color mapping, reuse scratch arrays, skip
     fixed fields, and keep hidden slots untouched, as in the final revision.
   - Share the path-to-geometry code between the first build and `refresh()`
     so both produce the same result.
2. `tests/test_field_lines.py`:
   - Test explicit `fast` and `accurate` modes and the auto rule (preview
     window -> fast; movie render or no scene -> accurate).
   - Test fast mode keeps lines inside ranges, stops at the length budget, and
     stays close to accurate on a smooth field.
   - Test fast mode stops curves when the adaptive step limit is reached.
   - Test direct arrow colors match the old result.
   - Test `refresh()` on a changing field matches a fresh `FieldLines` build in
     paths, points, colors, stroke widths and arrows.
   - Test that line mobjects and warmed arrow mobjects are reused across
     refresh calls (same object ids), that extra arrows are hidden when the
     count drops, and that they return when needed.
   - Test inactive line slots, padding, taper, and arrow spacing None.
   - Test refresh after changing the field back and forth, and timeline
     snapshot/seek if the test setup allows it.
   - Test that hidden slots do not bump their data version while they stay
     hidden, and that fixed stroke widths are not rewritten.
   - Run existing tests; default headless mode must stay accurate.
3. Documentation:
   - `USAGE.md`: document `quality` on `FieldLines`, the adaptive fast mode,
     and `refresh()` with `add_updater`.
   - `AGENTS.md`: note auto preview/final selection, the adaptive stop rules,
     the accurate path must stay unchanged, and that `refresh()` assumes fixed
     line shape with a growing arrow pool and skips hidden or fixed fields.
   - `example_scenes.py`: only if asked, replace `always_redraw` in
     `FieldLinesExample` with `FieldLines` plus `refresh()` updater.
4. Verification:
   - Time the dipole example with fast and accurate modes.
   - Confirm final render selection picks accurate.
   - Time initial build and average `refresh()` cost on the moving dipole
     example; compare with current `always_redraw` build cost (~0.097 s).
   - Break down the refresh frame: trace, line writes, color mapping, arrow
     writes, `camera.capture`, and timeline snapshot. Target 33 ms or less per
     frame in the live preview.
   - Check that no new mobjects are created after the arrow pool has warmed.
   - Run `uv run python -m unittest discover -s tests`.

## Out of scope

- Reusing arbitrary mobjects or changing `always_redraw`.
- Geometry interpolation between updates.
- Grid lookup or GPU tracing.
- Changing the final render path.
- Adaptive stepping in the accurate mode.
- Automatic arrow spacing changes by mode.
- Changing timeline recording (`BUGS.md` P-02), renderer grouping, arrow
  shaders, or arrow spacing defaults.
- Adding a refresh-rate option to `FieldLines` unless asked.
