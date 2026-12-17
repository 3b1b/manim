"""Composable vector style modifiers and reusable scene themes."""

from __future__ import annotations

from abc import ABC, abstractmethod
import re
import weakref

import numpy as np

from phanimlib.constants import BLACK
from phanimlib.mobject.mobject import Mobject
from phanimlib.mobject.types.vectorized_mobject import VMobject
from phanimlib.mobject.types.vectorized_mobject import VGroup
from phanimlib.mobject.boolean_ops import _convert_vmobject_to_skia_path
from phanimlib.renderer.uniform_block import STYLE_PARAM_SLOTS
from phanimlib.utils.color import color_to_rgb
from phanimlib.utils.color import rgb_to_hex


class StyleModifier(ABC):
    """Base class for a reusable, idempotent mobject appearance modifier."""

    def _signature(self) -> str:
        options = tuple(sorted(
            (key, repr(value))
            for key, value in vars(self).items()
            if not key.startswith("_")
        ))
        return f"{type(self).__module__}.{type(self).__qualname__}:{options!r}"

    def apply(self, mobject: Mobject) -> Mobject:
        """Apply this modifier to every vector path in ``mobject``."""
        self._apply_members(list(mobject.get_family()))
        return mobject

    def _apply_members(self, members: list[Mobject]) -> None:
        signature = self._signature()
        for member in members:
            if not self.supports_member(member):
                continue
            if getattr(member, "_is_style_decoration", False):
                continue
            applied = set(getattr(member, "_applied_style_modifiers", ()))
            if signature in applied:
                continue
            self.apply_to_vmobject(member)
            applied.add(signature)
            member._applied_style_modifiers = applied
            self._remember_target(member, signature)

    def set_params(self, **params) -> StyleModifier:
        """Change stored parameters and update every applied target.

        Use this from an updater to animate a style. Geometry styles rebuild
        their decorations; shader styles update ``mob.style_params`` in place.
        """
        prepared = self._prepare_parameter_updates(dict(params))
        for name, value in prepared.items():
            setattr(self, name, value)
        self._after_parameter_update()
        return self

    def _prepare_parameter_updates(self, params: dict) -> dict:
        for name in params:
            if (
                name.startswith("_")
                or not hasattr(self, name)
                or callable(getattr(self, name))
            ):
                raise ValueError(
                    f"{type(self).__name__} has no parameter {name!r}",
                )
        return params

    def _after_parameter_update(self) -> None:
        self._refresh_targets()

    def _applied_targets(self) -> weakref.WeakKeyDictionary:
        return self.__dict__.setdefault("_targets", weakref.WeakKeyDictionary())

    def _remember_target(self, member: Mobject, signature: str) -> None:
        self._applied_targets()[member] = signature

    def _iter_targets(self) -> list[tuple[Mobject, str]]:
        return list(self.__dict__.get("_targets", {}).items())

    def _is_applied_target(self, mobject: Mobject) -> bool:
        targets = self.__dict__.get("_targets")
        return targets is not None and mobject in targets

    def _replace_target_signature(
        self,
        member: Mobject,
        old_signature: str,
        new_signature: str,
    ) -> None:
        applied = set(getattr(member, "_applied_style_modifiers", ()))
        applied.discard(old_signature)
        applied.add(new_signature)
        member._applied_style_modifiers = applied
        self._applied_targets()[member] = new_signature

    def _remove_decorations(self, mobject: VMobject) -> None:
        owned = []
        for child in mobject.submobjects:
            owner = getattr(child, "_style_modifier_ref", None)
            if owner is not None and owner() is self:
                owned.append(child)
        if owned:
            mobject.remove(*owned)

    def _mark_decoration(self, decoration: VMobject) -> None:
        decoration._is_style_decoration = True
        decoration._style_modifier_ref = weakref.ref(self)

    def _refresh_targets(self) -> None:
        targets = self._iter_targets()
        if not targets:
            return
        for member, old_signature in targets:
            self._remove_decorations(member)
            self.apply_to_vmobject(member)
            self._replace_target_signature(member, old_signature, self._signature())
    @abstractmethod
    def apply_to_vmobject(self, mobject: VMobject) -> None:
        """Modify one vector path. Implementations should be repeat-safe."""

    def supports_member(self, member: Mobject) -> bool:
        return isinstance(member, VMobject) and member.has_points()


class ShaderStyle(StyleModifier):
    """Insert WGSL into the fill/stroke vertex or fragment shader.

    Fragment snippets can read ``color``, ``point``, ``normal``, ``frame.time``,
    and ``mob.style_params`` and should write the resulting ``vec4f`` to ``color``.
    Vertex snippets can mutate ``point`` and ``normal`` and can read ``frame.time``
    and ``mob.style_params``. Styled grid surfaces also evaluate the snippet at
    neighboring samples so their lighting normals follow deformation. Unstyled
    surfaces keep the faster source-normal path. Imported triangle meshes keep
    their triangle normals. Vertex styles work on vector fills/strokes and 3D
    surfaces; surface mobjects only have a fill target.
    ``params`` is a four-float vector exposed as ``mob.style_params``.
    """

    def __init__(
        self,
        wgsl_code: str,
        target: str = "fill",
        params=(0.0, 0.0, 0.0, 0.0),
        stage: str = "fragment",
    ):
        if target not in ("fill", "stroke"):
            raise ValueError("ShaderStyle target must be 'fill' or 'stroke'")
        if stage not in ("vertex", "fragment"):
            raise ValueError("ShaderStyle stage must be 'vertex' or 'fragment'")
        values = np.asarray(params, dtype=float)
        if values.shape != (4,):
            raise ValueError("ShaderStyle params must contain exactly four values")
        self.wgsl_code = wgsl_code.strip()
        self.target = target
        self.stage = stage
        self.params = tuple(float(value) for value in values)

    @staticmethod
    def _validated_params(params) -> tuple[float, float, float, float]:
        values = np.asarray(params, dtype=float)
        if values.shape != (4,):
            raise ValueError("ShaderStyle params must contain exactly four values")
        return tuple(float(value) for value in values)

    def get_params(self) -> tuple[float, float, float, float]:
        """Return the four floats currently sent as ``mob.style_params``."""
        return self.params

    def set_params(self, params) -> ShaderStyle:
        """Update ``mob.style_params`` on every object this style is applied to."""
        self.params = self._validated_params(params)
        self._after_parameter_update()
        return self

    def _placeholder(self, mobject: Mobject) -> str | None:
        if isinstance(mobject, VMobject):
            if self.target == "fill" and not mobject.has_fill():
                return None
            if self.target == "stroke" and not mobject.has_stroke():
                return None
            if self.stage == "fragment":
                return (
                    "///// INSERT FILL FRAGMENT COLOR HERE /////"
                    if self.target == "fill"
                    else "///// INSERT STROKE FRAGMENT COLOR HERE /////"
                )
            return (
                "///// INSERT FILL VERTEX POSITION HERE /////"
                if self.target == "fill"
                else "///// INSERT STROKE VERTEX POSITION HERE /////"
            )
        # Surface mobjects have a fill shader but no vector stroke shader.
        if self.target != "fill" or self.stage == "fragment" and not mobject.has_points():
            return None
        return (
            "///// INSERT FILL FRAGMENT COLOR HERE /////"
            if self.stage == "fragment"
            else "///// INSERT FILL VERTEX POSITION HERE /////"
        )

    def _member_slots(self) -> weakref.WeakKeyDictionary:
        return self.__dict__.setdefault("_slot_assignments", weakref.WeakKeyDictionary())

    def _slot_code(self, slot: int) -> str:
        if slot == 0:
            return self.wgsl_code
        field = f"mob.style_params_extra[{slot - 1}]"
        return re.sub(r"\bmob\.style_params\b", field, self.wgsl_code)

    def _set_member_params(self, member: Mobject, slot: int) -> None:
        if slot == 0:
            member.uniforms["style_params"] = self.params
            return
        extra = member.uniforms["style_params_extra"].copy()
        extra[slot - 1] = self.params
        member.uniforms["style_params_extra"] = extra

    def _claim_style_slot(self, mobject: Mobject, placeholder: str) -> tuple[int, bool]:
        owners = getattr(mobject, "_shader_style_owners", None)
        if owners is None:
            mobject._shader_style_owners = owners = {}
        existing = owners.get(placeholder)
        if existing is not None:
            owner_ref, slot = existing
            if owner_ref() is self:
                self._member_slots()[mobject] = slot
                return slot, False
            raise ValueError(
                f"Cannot apply {type(self).__name__} to this mobject: another "
                f"shader style already uses its {self.target} {self.stage} slot."
            )
        if placeholder in mobject.shader_code_replacements:
            raise ValueError(
                f"Cannot apply {type(self).__name__} to this mobject: its "
                f"{self.target} {self.stage} shader slot already has code inserted."
            )
        used = getattr(mobject, "_shader_style_slots", None)
        if used is None:
            mobject._shader_style_slots = used = set()
        for slot in range(STYLE_PARAM_SLOTS):
            if slot not in used:
                break
        else:
            raise ValueError(
                f"Cannot apply {type(self).__name__} to this mobject: it already has "
                f"{STYLE_PARAM_SLOTS} shader styles, the most one mobject can hold."
            )
        used.add(slot)
        self._member_slots()[mobject] = slot
        return slot, True

    def _share_style_slot(self, mobject: Mobject, placeholder: str, slot: int) -> None:
        owner_ref = weakref.ref(self)
        for mob in mobject.get_family():
            owners = getattr(mob, "_shader_style_owners", None)
            if owners is None:
                mob._shader_style_owners = owners = {}
            owners[placeholder] = (owner_ref, slot)
            used = getattr(mob, "_shader_style_slots", None)
            if used is None:
                mob._shader_style_slots = used = set()
            used.add(slot)

    def _after_parameter_update(self) -> None:
        new_signature = self._signature()
        slots = self._member_slots()
        for member, old_signature in self._iter_targets():
            self._set_member_params(member, slots.get(member, 0))
            self._replace_target_signature(member, old_signature, new_signature)

    def apply_to_vmobject(self, mobject: VMobject) -> None:
        placeholder = self._placeholder(mobject)
        if placeholder is None:
            return
        slot, needs_code = self._claim_style_slot(mobject, placeholder)
        self._set_member_params(mobject, slot)
        if not needs_code:
            return
        self._share_style_slot(mobject, placeholder, slot)
        code = self._slot_code(slot)
        if isinstance(mobject, VMobject):
            mobject.replace_shader_code(placeholder, code, code_target=self.target)
        else:
            mobject.replace_shader_code(placeholder, code)
            if self.stage == "vertex":
                mobject.replace_shader_code(
                    "const HAS_SURFACE_VERTEX_STYLE: bool = false;",
                    "const HAS_SURFACE_VERTEX_STYLE: bool = true;",
                )

    def supports_member(self, member: Mobject) -> bool:
        if isinstance(member, VMobject):
            if self.target == "fill":
                return member.has_points() and member.has_fill()
            return member.has_points() and member.has_stroke()
        return (
            self.target == "fill"
            and member.shader_file in ("surface.wgsl", "textured_surface.wgsl")
            and member.has_points()
        )


class WaterShader(ShaderStyle):
    """A small animated water fill shader for examples and quick scenes."""

    def __init__(
        self,
        frequency: float = 4.5,
        speed: float = 1.4,
        foam: float = 0.12,
    ):
        self.frequency = float(frequency)
        self.speed = float(speed)
        self.foam = float(foam)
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
        let foam = pow(foam_wave, 14.0) * mob.style_params.z;
        let deep_blue = vec3f(0.012, 0.11, 0.28);
        let shallow_blue = vec3f(0.025, 0.48, 0.68);
        let water_color = mix(deep_blue, shallow_blue, depth) + vec3f(foam);
        color = vec4f(water_color, color.a);
        """
        super().__init__(
            wgsl_code,
            target="fill",
            params=(self.frequency, self.speed, self.foam, 0.0),
        )

    def set_params(self, params=None, **kwargs) -> WaterShader:
        """Set the vector params or named ``frequency``, ``speed``, ``foam``."""
        if params is not None and kwargs:
            raise ValueError("Give either a params vector or named parameters, not both")
        if params is not None:
            values = self._validated_params(params)
            self.frequency, self.speed, self.foam = values[:3]
            return super().set_params(values)
        allowed = {"frequency", "speed", "foam"}
        unknown = set(kwargs) - allowed
        if unknown:
            names = ", ".join(sorted(unknown))
            raise ValueError(f"Unknown WaterShader parameter(s): {names}")
        if "frequency" in kwargs:
            self.frequency = float(kwargs["frequency"])
        if "speed" in kwargs:
            self.speed = float(kwargs["speed"])
        if "foam" in kwargs:
            self.foam = float(kwargs["foam"])
        return super().set_params((self.frequency, self.speed, self.foam, 0.0))

    def set_frequency(self, frequency: float) -> WaterShader:
        return self.set_params(frequency=frequency)

    def set_speed(self, speed: float) -> WaterShader:
        return self.set_params(speed=speed)

    def set_foam(self, foam: float) -> WaterShader:
        return self.set_params(foam=foam)


class CartoonStyle(StyleModifier):
    """Give vector shapes a bold backstroke like a cartoon ink outline."""

    def __init__(self, color=BLACK, width: float = 7.0):
        self.color = color
        self.width = float(width)

    def _prepare_parameter_updates(self, params: dict) -> dict:
        params = super()._prepare_parameter_updates(params)
        if "width" in params:
            params["width"] = float(params["width"])
        return params

    def set_color(self, color) -> CartoonStyle:
        return self.set_params(color=color)

    def set_width(self, width: float) -> CartoonStyle:
        return self.set_params(width=width)

    def apply_to_vmobject(self, mobject: VMobject) -> None:
        # Render the added outline just behind the original path. Keeping it as
        # a separate layer leaves the object's existing fill and stroke intact.
        self._remove_decorations(mobject)
        backstroke = mobject.copy()
        backstroke.clear()
        backstroke.set_fill(opacity=0)
        backstroke.set_stroke(
            color=self.color,
            width=max(self.width, mobject.get_stroke_width() + self.width),
            opacity=1,
            behind=False,
        )
        backstroke.z_index = mobject.z_index - 1e-3
        self._mark_decoration(backstroke)
        mobject.add(backstroke)


def _has_structural_submobjects(mobject: VMobject) -> bool:
    return any(
        not getattr(submobject, "_is_style_decoration", False)
        for submobject in mobject.submobjects
    )


def _add_rough_contour(
    mobject: VMobject,
    color,
    roughness: float,
    stroke_width: float,
    opacity: float,
    seed: int,
    owner: StyleModifier | None = None,
) -> VMobject | None:
    """Add one stable, slightly irregular contour as a child path."""
    if _has_structural_submobjects(mobject):
        return None
    sketch = _make_rough_contour(mobject, color, roughness, stroke_width, opacity, seed)
    if owner is not None:
        owner._mark_decoration(sketch)
    mobject.add(sketch)
    return sketch


def _make_rough_contour(
    mobject: VMobject,
    color,
    roughness: float,
    stroke_width: float,
    opacity: float,
    seed: int,
) -> VMobject:
    sketch = mobject.copy()
    sketch.set_fill(opacity=0)
    amplitude = roughness * max(mobject.get_width(), mobject.get_height(), 0.5)
    rng = np.random.default_rng(seed + len(mobject.get_points()))

    def jitter(points: np.ndarray) -> np.ndarray:
        offsets = rng.uniform(-amplitude, amplitude, points.shape)
        if offsets.ndim > 1 and offsets.shape[-1] >= 3:
            offsets[..., 2] = 0.0
        return points + offsets

    sketch.apply_points_function(jitter)
    sketch.set_stroke(color=color, width=stroke_width, opacity=opacity, behind=False)
    sketch.set_fill(opacity=0)
    sketch._is_style_decoration = True
    return sketch


class DrawnStyle(StyleModifier):
    """Add a lightly jittered second contour for a hand-drawn look.

    The original fill remains intact. Filled paths get a sketch line in their fill
    color; open paths get one in their stroke color. The additional contour is a
    child mobject, so it follows ordinary transforms and animation interpolation.
    """

    def __init__(
        self,
        roughness: float = 0.018,
        stroke_width: float = 1.8,
        opacity: float = 0.55,
        seed: int = 0,
        color=None,
    ):
        if roughness < 0:
            raise ValueError("roughness must be non-negative")
        self.roughness = float(roughness)
        self.stroke_width = float(stroke_width)
        self.opacity = float(opacity)
        self.seed = int(seed)
        self.color = color

    def _prepare_parameter_updates(self, params: dict) -> dict:
        params = super()._prepare_parameter_updates(params)
        for name in ("roughness", "stroke_width", "opacity"):
            if name in params:
                params[name] = float(params[name])
        if "seed" in params:
            params["seed"] = int(params["seed"])
        if params.get("roughness", self.roughness) < 0:
            raise ValueError("roughness must be non-negative")
        return params

    def set_roughness(self, roughness: float) -> DrawnStyle:
        return self.set_params(roughness=roughness)

    def set_stroke_width(self, stroke_width: float) -> DrawnStyle:
        return self.set_params(stroke_width=stroke_width)

    def set_opacity(self, opacity: float) -> DrawnStyle:
        return self.set_params(opacity=opacity)

    def set_color(self, color) -> DrawnStyle:
        return self.set_params(color=color)

    def apply_to_vmobject(self, mobject: VMobject) -> None:
        # Restrict decorations to leaf paths: copying a parent with children would
        # duplicate the whole group and compound the effect.
        if _has_structural_submobjects(mobject):
            return
        self._remove_decorations(mobject)
        if mobject.has_fill():
            color = mobject.get_fill_color()
        elif mobject.has_stroke():
            color = mobject.get_stroke_color()
        else:
            return

        _add_rough_contour(
            mobject,
            self.color or color,
            self.roughness,
            self.stroke_width,
            self.opacity,
            self.seed,
            owner=self,
        )


class ColoredPencilStyle(StyleModifier):
    """Fill vector shapes with clipped, hand-drawn pencil hatching.

    Set ``crosshatch=True`` to add a second, lighter hatch direction. ``spacing``
    is measured in scene units; line width uses Manim's usual stroke units.
    """

    def __init__(
        self,
        outline_color=None,
        hatch_color=None,
        spacing: float = 0.08,
        stroke_width: float = 2.0,
        outline_width: float = 4.5,
        angle: float = 48,
        opacity: float = 1.0, # Opacity of the hatch
        crosshatch: bool = False,
        crosshatch_opacity: float = 0.55, # Opacity of only the crossing lines
        base_fill_opacity: float = 0.0,
        roughness: float = 0.02,
        seed: int = 2,
    ):
        if spacing <= 0:
            raise ValueError("spacing must be greater than zero")
        if stroke_width <= 0 or outline_width < 0:
            raise ValueError("stroke_width must be positive and outline_width non-negative")
        if not 0 <= base_fill_opacity <= 1:
            raise ValueError("base_fill_opacity must be between 0 and 1")
        self.outline_color = outline_color
        self.hatch_color = hatch_color
        self.spacing = float(spacing)
        self.stroke_width = float(stroke_width)
        self.outline_width = float(outline_width)
        self.angle = float(angle)
        self.crosshatch = bool(crosshatch)
        self.crosshatch_opacity = float(crosshatch_opacity)
        self.opacity = float(opacity)
        self.base_fill_opacity = float(base_fill_opacity)
        self.roughness = float(roughness)
        self.seed = int(seed)

    def _prepare_parameter_updates(self, params: dict) -> dict:
        params = super()._prepare_parameter_updates(params)
        for name in ("spacing", "stroke_width", "outline_width", "angle", "opacity", "crosshatch_opacity", "base_fill_opacity", "roughness"):
            if name in params:
                params[name] = float(params[name])
        if "seed" in params:
            params["seed"] = int(params["seed"])
        if "crosshatch" in params:
            params["crosshatch"] = bool(params["crosshatch"])
        if params.get("spacing", self.spacing) <= 0:
            raise ValueError("spacing must be greater than zero")
        if params.get("stroke_width", self.stroke_width) <= 0 or params.get("outline_width", self.outline_width) < 0:
            raise ValueError("stroke_width must be positive and outline_width non-negative")
        base_fill = params.get("base_fill_opacity", self.base_fill_opacity)
        if not 0 <= base_fill <= 1:
            raise ValueError("base_fill_opacity must be between 0 and 1")
        return params

    def set_spacing(self, spacing: float) -> ColoredPencilStyle:
        return self.set_params(spacing=spacing)

    def set_crosshatch(self, crosshatch: bool) -> ColoredPencilStyle:
        return self.set_params(crosshatch=crosshatch)

    def apply_to_vmobject(self, mobject: VMobject) -> None:
        if not mobject.has_fill() and not self._is_applied_target(mobject):
            return
        self._remove_decorations(mobject)
        if _has_structural_submobjects(mobject):
            return

        hatch_color = self.hatch_color
        if hatch_color is None:
            hatch_color = mobject.get_fill_color()

        # Resolve defaults per object. A theme shares one modifier instance
        # across many objects, so storing this value on `self` would leak the
        # first object's stroke color into every later object.
        outline_color = self.outline_color
        if outline_color is None:
            outline_color = mobject.get_stroke_color()

        outline = _make_rough_contour(
            mobject,
            outline_color,
            self.roughness,
            self.outline_width,
            0.9,
            self.seed,
        )
        self._mark_decoration(outline)
        hatches = self._make_hatches(mobject, hatch_color)
        # By default show only the pencil marks, without a solid fill beneath them.
        mobject.set_fill(opacity=self.base_fill_opacity)
        # Keep the hand-jittered contour, but remove the smooth original stroke.
        mobject.set_stroke(width=0, opacity=0)
        if hatches.submobjects:
            self._mark_decoration(hatches)
            mobject.add(hatches)
        mobject.add(outline)

    def _make_hatches(self, mobject: VMobject, color) -> VGroup:
        fill_path = _convert_vmobject_to_skia_path(mobject)
        points = mobject.get_points()
        result = VGroup()
        if len(points) < 3:
            return result

        corners = np.array([
            [points[:, 0].min(), points[:, 1].min()],
            [points[:, 0].min(), points[:, 1].max()],
            [points[:, 0].max(), points[:, 1].min()],
            [points[:, 0].max(), points[:, 1].max()],
        ])
        rng = np.random.default_rng(self.seed + 7919 * len(points))
        angle_opacities = [(self.angle, self.opacity)]
        if self.crosshatch:
            angle_opacities.append((self.angle + 90, self.opacity * self.crosshatch_opacity))

        for angle, line_opacity in angle_opacities:
            layer = VMobject(
                fill_opacity=0,
                stroke_color=color,
                stroke_width=self.stroke_width,
                stroke_opacity=line_opacity,
                flat_stroke=True,
            )
            theta = np.deg2rad(angle)
            direction = np.array([np.cos(theta), np.sin(theta)])
            normal = np.array([-direction[1], direction[0]])
            normal_extents = corners @ normal
            along_extents = corners @ direction
            t_min, t_max = along_extents.min(), along_extents.max()
            count = int(np.ceil((normal_extents.max() - normal_extents.min()) / self.spacing)) + 1
            offsets = np.linspace(normal_extents.min(), normal_extents.max(), count)
            sample_step = min(self.spacing * 0.45, 0.025)
            samples_count = max(2, int(np.ceil((t_max - t_min) / sample_step)) + 1)
            along_samples = np.linspace(t_min, t_max, samples_count)
            path_points: list[np.ndarray] = []

            for offset in offsets:
                line_offset = offset + rng.uniform(-self.spacing * 0.12, self.spacing * 0.12)
                samples = line_offset * normal + along_samples[:, None] * direction
                inside = np.fromiter(
                    (fill_path.contains((float(x), float(y))) for x, y in samples),
                    dtype=bool,
                    count=len(samples),
                )
                transitions = np.diff(np.pad(inside.astype(np.int8), (1, 1)))
                starts = np.flatnonzero(transitions == 1)
                ends = np.flatnonzero(transitions == -1)
                for start, end in zip(starts, ends):
                    if end - start < 2:
                        continue
                    # Sampling is only used to find the shape boundary. Store a
                    # few points per stroke, instead of every sample, to keep
                    # vector geometry and timeline snapshots compact.
                    indices = np.linspace(start, end - 1, 5).round().astype(int)
                    anchors = samples[indices].copy()
                    noise = rng.normal(0, self.roughness * 0.7, len(anchors) - 2)
                    anchors[1:-1] += noise[:, None] * normal
                    stroke_points = [anchors[0]]
                    for first, last in zip(anchors[:-1], anchors[1:]):
                        stroke_points.extend(((first + last) / 2, last))

                    if path_points:
                        # The duplicate endpoint marks a new, open subpath in
                        # VMobject's quadratic-curve point representation.
                        path_points.extend((path_points[-1], stroke_points[0]))
                        path_points.extend(stroke_points[1:])
                    else:
                        path_points.extend(stroke_points)

            if path_points:
                # One allocation per hatch direction avoids quadratic array
                # growth from repeatedly calling add_line_to for every pencil mark.
                xy_points = np.asarray(path_points, dtype=float)
                xyz_points = np.column_stack((xy_points, np.zeros(len(xy_points))))
                layer.set_points(xyz_points)
                layer._is_style_decoration = True
                result.add(layer)

        result._is_style_decoration = True
        return result


class Theme:
    """An ordered collection of modifiers for scene-wide styling."""

    def __init__(self, *modifiers: StyleModifier):
        self.modifiers = list(modifiers)

    def apply(self, mobject: Mobject) -> Mobject:
        for modifier in self.modifiers:
            modifier.apply(mobject)
        return mobject

    def apply_new(self, mobject: Mobject, existing_members: set[Mobject]) -> Mobject:
        """Apply modifiers only to family members not already in a scene."""
        new_members = [member for member in mobject.get_family() if member not in existing_members]
        for modifier in self.modifiers:
            modifier._apply_members(new_members)
        return mobject

    def add(self, *modifiers: StyleModifier) -> Theme:
        self.modifiers.extend(modifiers)
        return self
