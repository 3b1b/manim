# Lighting Improvement Plan

## Implementation Status

The first implementation pass is in place:

- Unstyled grid surfaces use the fast source-normal path. When a vertex `ShaderStyle` is applied, neighboring styled samples are used for deformation-aware lighting normals. Closed parameter edges share an averaged normal at duplicate boundary rows, keeping displaced geometry joined without wrapping mesh indices.
- Styled normals at the edges of the grid ask about the edge itself: grid coordinates are clamped before a normal is read, so a neighbor sampled past an edge or pole lands on a real point. Whether a row or column of the grid has collapsed, as at a sphere's pole, is asked of the grid rather than of the styled samples, since a style spreads a pole's coincident samples slightly apart, leaving a step which is not quite nothing but has no direction. Without these, the seam and the poles of a styled surface lit unevenly.
- The shared lighting shader now has a soft ambient lift, configurable key/fill/rim point lights, a narrower specular highlight, and a view-angle rim accent.
- `Camera.set_lighting(...)` and the public `Light` class expose the controls. `light_source_position` remains the default key light, and the existing three-value `shading` setting remains supported.
- `VertexShaderStyleExample` demonstrates a colored fill light and a rim light.

GPU shader validation on supported backends remains part of follow-up review.

## Goal

Improve the readability and visual depth of 3D surfaces, especially deformed surfaces, without replacing the renderer or introducing a full physically based rendering system. Preserve the existing `shading=(reflectiveness, gloss, shadow)` behavior as a compatibility path while adding better normals and controllable scene lighting.

## Current Lighting Path

- `Camera.light_source_position` defaults to `[-10, 10, 10]`. The camera writes the light position into the per-frame uniforms used by the shaders.
- Mobjects store a three-value `shading` uniform: reflectiveness, gloss, and shadow.
- `finalize_color.wgsl` computes a point-light direction, brightens the base color toward white on surfaces facing the light, adds a compact highlight controlled by gloss, and darkens surfaces facing away from the light.
- There is no ambient-light term, independently configurable fill or rim light, cast shadows, or illumination from the skybox.
- The regular surface shader obtains normals from neighboring points in the surface grid. It currently computes those normals before an inserted vertex-style snippet can deform the vertex position. Lighting therefore uses the original normal when a vertex shader changes `point`.

Relevant implementation files:

- `manimlib/camera/camera.py` — camera light position and per-frame uniform values.
- `manimlib/renderer/uniform_block.py` and `manimlib/shaders/inserts/frame_uniforms.wgsl` — matching CPU/GPU frame uniform layouts.
- `manimlib/mobject/mobject.py` — mobject shading values and setters.
- `manimlib/shaders/inserts/finalize_color.wgsl` — shared lighting calculation.
- `manimlib/shaders/inserts/surface_mesh.wgsl` — surface-grid normal calculation.
- `manimlib/shaders/surface.wgsl` — regular surface vertex and fragment stages.
- `manimlib/mobject/style.py` — `ShaderStyle` API and vertex-stage style behavior.

## Planned Work

### 1. Make lighting normals follow deformed surfaces

**Problem:** A vertex style can move a surface point after the grid normal has been computed. The point is deformed, but the lighting normal can still describe the undeformed surface. This is most visible with stronger waves, ripples, and radial deformations.

**Plan:**

1. Establish a surface-shader path in which vertex deformation is applied consistently to the point samples used for normal estimation.
2. For grid-based surfaces, estimate each normal from neighboring *deformed* grid points, then normalize the cross product of the two tangent directions.
3. Keep the existing edge and degenerate-grid handling, including sphere poles and one-sided steps at grid boundaries.
4. Ensure the actual rendered vertex uses the same deformation function and parameters as the neighboring samples used to estimate its normal.
5. Keep non-grid imported meshes on their triangle-normal path. Document that a style which changes arbitrary imported-mesh vertices may need to supply a corrected `normal` itself until a mesh-neighbor scheme exists.
6. Document that vertex styles can update both `point` and `normal`; provide a small example of a style that explicitly adjusts both if a generic automatic path cannot infer its derivatives.

**Acceptance criteria:**

- An undeformed sphere looks as smooth as before.
- A visibly deformed sphere’s highlights and shading follow its new lobes and valleys.
- Sphere poles and surface edges do not produce NaNs or obvious normal seams.
- Existing vertex-only and vertex-plus-fragment style examples continue to render.

**Implementation caution:** Avoid evaluating a time-dependent deformation differently for the rendered point and its neighboring samples. Both must use the same scene time and style parameters, or the estimated normals will shimmer.

### 2. Add a soft ambient contribution

**Problem:** The current shader darkens surfaces facing away from the one light directly toward black. This can erase form and color detail in shadow-facing regions.

**Plan:**

1. Add a small ambient contribution to the shared lighting calculation.
2. Keep the ambient term separate from the direct-light response so scenes can raise fill without washing out highlights.
3. Start with a neutral ambient color and modest intensity; avoid making ambient illumination so strong that surface orientation becomes hard to read.
4. Preserve current output when the new lighting controls are left at compatibility defaults, or document and intentionally tune the new defaults if improved shading is chosen as the default behavior.

**Acceptance criteria:**

- The unlit side retains recognizable object color and surface detail.
- The light-facing side remains visibly brighter, so the object still has readable volume.
- Existing `shading` arguments continue to have a clear, documented effect.

### 3. Add configurable key, fill, and rim lights

**Problem:** One hard-coded point light gives limited control over form. The skybox is only a background and does not provide illumination.

**Plan:**

1. Introduce a small scene/camera-facing light description with at least position or direction, color, and intensity.
2. Support three useful roles:
   - **Key:** the main light that defines the shape.
   - **Fill:** a weaker light that lifts shadow-facing surfaces.
   - **Rim:** a light placed behind or beside the object to separate its silhouette from the background.
3. Make the lights available as per-frame shader data. Update the Python uniform dtype and the WGSL frame struct together; their layouts must remain identical.
4. Use a fixed, documented maximum light count or another compact GPU-friendly representation. Start with a small count appropriate for key, fill, and rim rather than designing a general lighting framework.
5. Keep a compatibility mapping for `light_source_position` so existing scenes continue to work as a single-key-light setup.
6. Add convenient scene-level setters or a light collection API only after settling on clear ownership and update semantics. Avoid making lights ordinary rendered mobjects unless that has a concrete use in the current renderer.

**Acceptance criteria:**

- Existing scenes using `light_source_position` still render.
- A scene can move and recolor the key light and adjust fill/rim intensity without custom shader code.
- Light configuration changes update live previews and timeline frames consistently.
- The additional uniform data has a bounded, documented cost.

### 4. Make material controls clearer while retaining compatibility

**Problem:** The current `reflectiveness`, `gloss`, and `shadow` values are inexpensive controls, but they are not a complete material model and can be hard to tune as lighting grows.

**Plan:**

1. Retain `set_shading()` and its existing tuple ordering.
2. Document the controls as legacy direct-light response controls, not physical reflectance or cast-shadow settings.
3. Consider adding named setters for ambient response and specular strength/roughness when the lighting implementation makes those meanings precise.
4. Keep style-specific WGSL available for deliberate custom effects, while ensuring the standard lighting path remains usable without custom shaders.

**Acceptance criteria:**

- Existing scenes using positional shading tuples remain valid.
- New named controls have unambiguous units/ranges and useful defaults.
- The standard scene API covers common lighting adjustments without requiring shader edits.

## Suggested Implementation Order

1. Fix normals for deformed grid surfaces and confirm normal orientation at boundaries.
2. Add a modest ambient term and tune the balance against the existing direct light.
3. Add bounded key/fill/rim light data and preserve `light_source_position` compatibility.
4. Add or refine named material and scene controls, then update examples and usage documentation.

This order makes the geometry-derived shading correct before expanding the number of lights and controls.

## Validation Scenes and Checks

Use small examples that isolate one property at a time:

- A static sphere with the existing default lighting.
- A strongly deformed sphere with vertex displacement, compared with and without corrected normals.
- A sphere under key light only, then key plus fill, then key plus fill and rim.
- A dark-background scene to check silhouette separation and an ordinary bright-background scene to ensure the rim is not excessive.
- A surface with a pole or boundary to catch degenerate normal calculations.
- Existing `VertexShaderStyleExample` and other 3D examples to check compatibility.

Check that shader compilation succeeds on supported backends, frame-uniform layouts match, timeline seeking and live preview use the same lighting values, and lighting changes do not introduce visible flicker.

## Out of Scope for This Plan

- Shadow maps or ray-traced shadows.
- Physically based rendering, environment probes, or image-based lighting.
- Treating the procedural or image skybox as an illuminating environment.
- A general-purpose node-based material editor.

These could be considered later, but they are not required to improve the current shape readability.
