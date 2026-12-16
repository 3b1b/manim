from __future__ import annotations

import math

import numpy as np

from phanimlib.animation.animation import Animation
from phanimlib.constants import BLUE, BLUE_D, BLUE_E, GREY_A, BLACK
from phanimlib.constants import IN, ORIGIN, OUT, RIGHT
from phanimlib.constants import PI, TAU
from phanimlib.mobject.mobject import Group
from phanimlib.mobject.mobject import Mobject
from phanimlib.mobject.mobject import _AnimationBuilder
from phanimlib.mobject.types.surface import Surface
from phanimlib.mobject.types.vectorized_mobject import VGroup
from phanimlib.mobject.types.vectorized_mobject import VMobject
from phanimlib.mobject.geometry import Polygon
from phanimlib.mobject.geometry import Square
from phanimlib.renderer.uniform_block import COMMON_UNIFORMS
from phanimlib.renderer.uniform_block import uniform_block_dtype
from phanimlib.utils.bezier import interpolate
from phanimlib.utils.color import color_to_rgb
from phanimlib.utils.iterables import adjacent_pairs
from phanimlib.utils.space_ops import compass_directions
from phanimlib.utils.space_ops import get_norm
from phanimlib.utils.space_ops import z_to_vector

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from typing import Tuple, TypeVar
    from phanimlib.typing import ManimColor, Vect3, Sequence

    T = TypeVar("T", bound=Mobject)


class SurfaceMesh(VGroup):
    def __init__(
        self,
        uv_surface: Surface,
        resolution: Tuple[int, int] = (21, 11),
        stroke_width: float = 1,
        stroke_color: ManimColor = GREY_A,
        normal_nudge: float = 1e-2,
        depth_test: bool = True,
        **kwargs
    ):
        self.uv_surface = uv_surface
        self.resolution = resolution
        self.normal_nudge = normal_nudge

        super().__init__(
            stroke_color=stroke_color,
            stroke_width=stroke_width,
            depth_test=depth_test,
            **kwargs
        )

    def init_points(self) -> None:
        uv_surface = self.uv_surface

        full_nu, full_nv = uv_surface.get_resolution()
        part_nu, part_nv = self.resolution
        # 'indices' are treated as floats. Later, there will be
        # an interpolation between the floor and ceiling of these
        # indices
        u_indices = np.linspace(0, full_nu - 1, part_nu)
        v_indices = np.linspace(0, full_nv - 1, part_nv)

        points = uv_surface.get_points()
        normals = uv_surface.get_unit_normals()
        nudge = self.normal_nudge
        nudged_points = points + nudge * normals

        for ui in u_indices:
            path = VMobject()
            low_ui = full_nv * int(math.floor(ui))
            high_ui = full_nv * int(math.ceil(ui))
            path.set_points_smoothly(interpolate(
                nudged_points[low_ui:low_ui + full_nv],
                nudged_points[high_ui:high_ui + full_nv],
                ui % 1
            ))
            self.add(path)
        for vi in v_indices:
            path = VMobject()
            path.set_points_smoothly(interpolate(
                nudged_points[int(math.floor(vi))::full_nv],
                nudged_points[int(math.ceil(vi))::full_nv],
                vi % 1
            ))
            self.add(path)


# 3D shapes

class Sphere(Surface):
    def __init__(
        self,
        u_range: Tuple[float, float] = (0, TAU),
        v_range: Tuple[float, float] = (0, PI),
        resolution: Tuple[int, int] = (101, 51),
        radius: float = 1.0,
        clockwise=False,
        **kwargs,
    ):
        self.radius = radius
        self.clockwise = clockwise
        super().__init__(
            u_range=u_range,
            v_range=v_range,
            resolution=resolution,
            **kwargs
        )

    def uv_func(self, u: float, v: float) -> np.ndarray:
        sign = -1 if self.clockwise else +1
        return self.radius * np.array([
            math.cos(sign * u) * math.sin(v),
            math.sin(sign * u) * math.sin(v),
            -math.cos(v)
        ])


def _planet_color_rgb(color) -> np.ndarray:
    if isinstance(color, (tuple, list, np.ndarray)):
        values = np.asarray(color, dtype=float).reshape(3)
    else:
        values = np.asarray(color_to_rgb(color), dtype=float).reshape(3)
    if not np.all(np.isfinite(values)):
        raise ValueError("Planet colors must contain finite values")
    return values


def _planet_sun_direction(direction) -> np.ndarray:
    values = np.asarray(direction, dtype=float).reshape(3)
    length = float(np.linalg.norm(values))
    if not np.isfinite(length) or length < 1e-8:
        raise ValueError("Planet sun_direction must be a non-zero vector")
    return values / length


def _finite_param_float(owner: str, name: str, value) -> float:
    result = float(value)
    if not np.isfinite(result):
        raise ValueError(f"{owner} {name} must be finite")
    return result


def _planet_finite_float(name: str, value) -> float:
    return _finite_param_float("Planet", name, value)


def _star_color_rgb(color) -> np.ndarray:
    if isinstance(color, (tuple, list, np.ndarray)):
        values = np.asarray(color, dtype=float).reshape(3)
    else:
        values = np.asarray(color_to_rgb(color), dtype=float).reshape(3)
    if not np.all(np.isfinite(values)):
        raise ValueError("Star colors must contain finite values")
    return values


def _star_kelvin(value) -> float:
    result = float(value)
    if not np.isfinite(result) or result <= 0.0:
        raise ValueError("Star temperature must be a positive finite number")
    return result


_PLANET_PARAM_UNIFORMS = (
    "sun_direction",
    "ocean_color",
    "land_color",
    "ice_color",
    "cloud_color",
    "atmosphere_color",
    "cloud_amount",
    "cloud_speed",
    "atmosphere",
    "night_lights",
    "sea_level",
    "seed",
)

_PLANET_SETTER_METHODS = frozenset({
    "set_sun_direction",
    "set_ocean_color",
    "set_land_color",
    "set_ice_color",
    "set_cloud_color",
    "set_atmosphere_color",
    "set_colors",
    "set_cloud_amount",
    "set_cloud_speed",
    "set_atmosphere",
    "set_night_lights",
    "set_sea_level",
    "set_seed",
})


class _ParamUniformAnimation(Animation):
    """Animate only the given shader uniforms and leave all other state alone."""

    def __init__(self, target: Mobject, targets: dict[str, np.ndarray], **kwargs):
        super().__init__(target, **kwargs)
        self.targets = {
            key: np.array(value, dtype=float, copy=True)
            for key, value in targets.items()
        }
        self.start_values: dict[str, np.ndarray] = {}

    def begin(self) -> None:
        self.start_values = {
            key: np.array(self.mobject.uniforms[key], dtype=float, copy=True)
            for key in self.targets
        }
        super().begin()

    def interpolate_mobject(self, alpha: float) -> None:
        alpha = self.rate_func(self.time_spanned_alpha(alpha))
        updates = {}
        for key, target in self.targets.items():
            start = self.start_values[key]
            updates[key] = start + (target - start) * alpha
        if updates:
            self.mobject.set_uniform(recurse=False, **updates)


class _ParamAnimateBuilder(_AnimationBuilder):
    """Build parameter animations for a shader mobject's ``animate`` that do
    not touch unrelated state, so several can run at the same time."""

    param_uniforms: tuple[str, ...] = ()
    setter_methods: frozenset[str] = frozenset()

    def __init__(self, target: Mobject):
        super().__init__(target)
        self._method_calls = []

    def __getattr__(self, method_name: str):
        method = getattr(self.mobject.target, method_name)

        def update_target(*method_args, **method_kwargs):
            method(*method_args, **method_kwargs)
            self._method_calls.append((method_name, method_args, method_kwargs))
            return self

        return update_target

    def build(self):
        names = {name for name, _, _ in self._method_calls}
        if self._method_calls and names <= self.setter_methods:
            mobject = self.mobject
            targets = {}
            for key in self.param_uniforms:
                value = np.array(mobject.target.uniforms[key], dtype=float, copy=True)
                current = np.asarray(mobject.uniforms[key], dtype=float)
                if not np.array_equal(current, value):
                    targets[key] = value
            return _ParamUniformAnimation(mobject, targets, **self.anim_args)
        # Any other method keeps the standard animate behavior.
        builder = _AnimationBuilder(self.mobject)
        for name, args, kwargs in self._method_calls:
            getattr(builder, name)(*args, **kwargs)
        if self.anim_args:
            builder.set_anim_args(**self.anim_args)
        return builder.build()


class _PlanetAnimateBuilder(_ParamAnimateBuilder):
    param_uniforms = _PLANET_PARAM_UNIFORMS
    setter_methods = _PLANET_SETTER_METHODS


class Planet(Sphere):
    """A sphere with a procedural, texture-free planet surface shader.

    Continents, oceans, polar ice, clouds, night-side city lights, and an
    atmosphere rim are generated in WGSL from 3D noise on the sphere's own
    coordinates. The surface rotates with the mobject and needs no image file.
    ``sun_direction`` is the world-space direction from the planet toward the
    sun and is normalized automatically. ``cloud_speed`` moves the clouds with
    scene time. Use the ``set_*`` methods from updaters or animations to change
    parameters while the scene runs.
    """

    shader_file: str = "planet.wgsl"
    uniform_dtype: np.dtype = uniform_block_dtype(
        *COMMON_UNIFORMS,
        ("resolution", 2),
        ("closed_axes", 2),
        ("sun_direction", 3),
        ("ocean_color", 3),
        ("land_color", 3),
        ("ice_color", 3),
        ("cloud_color", 3),
        ("atmosphere_color", 3),
        ("cloud_amount", 1),
        ("cloud_speed", 1),
        ("atmosphere", 1),
        ("night_lights", 1),
        ("sea_level", 1),
        ("seed", 1),
    )

    def __init__(
        self,
        radius: float = 1.0,
        ocean_color="#1b4f9c",
        land_color="#3f7a3a",
        ice_color="#e8f1f8",
        cloud_color="#f2f4f7",
        atmosphere_color="#6fa8ff",
        cloud_amount: float = 0.45,
        cloud_speed: float = 0.02,
        atmosphere: float = 0.35,
        night_lights: float = 0.35,
        sea_level: float = 0.52,
        sun_direction=(1.0, 0.6, 0.8),
        seed: float = 0.0,
        resolution: Tuple[int, int] = (101, 51),
        clockwise: bool = False,
        **kwargs,
    ):
        self.ocean_color = _planet_color_rgb(ocean_color)
        self.land_color = _planet_color_rgb(land_color)
        self.ice_color = _planet_color_rgb(ice_color)
        self.cloud_color = _planet_color_rgb(cloud_color)
        self.atmosphere_color = _planet_color_rgb(atmosphere_color)
        self.cloud_amount = _planet_finite_float("cloud_amount", cloud_amount)
        self.cloud_speed = _planet_finite_float("cloud_speed", cloud_speed)
        self.atmosphere = _planet_finite_float("atmosphere", atmosphere)
        self.night_lights = _planet_finite_float("night_lights", night_lights)
        self.sea_level = _planet_finite_float("sea_level", sea_level)
        self.sun_direction = _planet_sun_direction(sun_direction)
        self.seed = _planet_finite_float("seed", seed)
        super().__init__(
            radius=radius,
            resolution=resolution,
            clockwise=clockwise,
            **kwargs,
        )

    def init_uniforms(self):
        super().init_uniforms()
        self.uniforms["sun_direction"] = self.sun_direction
        self.uniforms["ocean_color"] = self.ocean_color
        self.uniforms["land_color"] = self.land_color
        self.uniforms["ice_color"] = self.ice_color
        self.uniforms["cloud_color"] = self.cloud_color
        self.uniforms["atmosphere_color"] = self.atmosphere_color
        self.uniforms["cloud_amount"] = self.cloud_amount
        self.uniforms["cloud_speed"] = self.cloud_speed
        self.uniforms["atmosphere"] = self.atmosphere
        self.uniforms["night_lights"] = self.night_lights
        self.uniforms["sea_level"] = self.sea_level
        self.uniforms["seed"] = self.seed

    def set_sun_direction(self, direction) -> "Planet":
        self.sun_direction = _planet_sun_direction(direction)
        self.set_uniform(recurse=False, sun_direction=self.sun_direction)
        return self

    def set_ocean_color(self, color) -> "Planet":
        self.ocean_color = _planet_color_rgb(color)
        self.set_uniform(recurse=False, ocean_color=self.ocean_color)
        return self

    def set_land_color(self, color) -> "Planet":
        self.land_color = _planet_color_rgb(color)
        self.set_uniform(recurse=False, land_color=self.land_color)
        return self

    def set_ice_color(self, color) -> "Planet":
        self.ice_color = _planet_color_rgb(color)
        self.set_uniform(recurse=False, ice_color=self.ice_color)
        return self

    def set_cloud_color(self, color) -> "Planet":
        self.cloud_color = _planet_color_rgb(color)
        self.set_uniform(recurse=False, cloud_color=self.cloud_color)
        return self

    def set_atmosphere_color(self, color) -> "Planet":
        self.atmosphere_color = _planet_color_rgb(color)
        self.set_uniform(recurse=False, atmosphere_color=self.atmosphere_color)
        return self

    def set_colors(
        self,
        ocean_color=None,
        land_color=None,
        ice_color=None,
        cloud_color=None,
        atmosphere_color=None,
    ) -> "Planet":
        if ocean_color is not None:
            self.set_ocean_color(ocean_color)
        if land_color is not None:
            self.set_land_color(land_color)
        if ice_color is not None:
            self.set_ice_color(ice_color)
        if cloud_color is not None:
            self.set_cloud_color(cloud_color)
        if atmosphere_color is not None:
            self.set_atmosphere_color(atmosphere_color)
        return self

    def set_cloud_amount(self, cloud_amount: float) -> "Planet":
        self.cloud_amount = _planet_finite_float("cloud_amount", cloud_amount)
        self.set_uniform(recurse=False, cloud_amount=self.cloud_amount)
        return self

    def set_cloud_speed(self, cloud_speed: float) -> "Planet":
        self.cloud_speed = _planet_finite_float("cloud_speed", cloud_speed)
        self.set_uniform(recurse=False, cloud_speed=self.cloud_speed)
        return self

    def set_atmosphere(self, atmosphere: float) -> "Planet":
        self.atmosphere = _planet_finite_float("atmosphere", atmosphere)
        self.set_uniform(recurse=False, atmosphere=self.atmosphere)
        return self

    def set_night_lights(self, night_lights: float) -> "Planet":
        self.night_lights = _planet_finite_float("night_lights", night_lights)
        self.set_uniform(recurse=False, night_lights=self.night_lights)
        return self

    def set_sea_level(self, sea_level: float) -> "Planet":
        self.sea_level = _planet_finite_float("sea_level", sea_level)
        self.set_uniform(recurse=False, sea_level=self.sea_level)
        return self

    def set_seed(self, seed: float) -> "Planet":
        self.seed = _planet_finite_float("seed", seed)
        self.set_uniform(recurse=False, seed=self.seed)
        return self

    @property
    def animate(self) -> _PlanetAnimateBuilder:
        return _PlanetAnimateBuilder(self)


_STAR_PARAM_UNIFORMS = (
    "temperature",
    "forced_color",
    "use_forced_color",
    "granulation",
    "activity",
    "rotation_speed",
    "glow",
    "seed",
)

_STAR_SETTER_METHODS = frozenset({
    "set_temperature",
    "set_forced_color",
    "clear_forced_color",
    "set_granulation",
    "set_activity",
    "set_rotation_speed",
    "set_glow",
    "set_seed",
})


class _StarAnimateBuilder(_ParamAnimateBuilder):
    param_uniforms = _STAR_PARAM_UNIFORMS
    setter_methods = _STAR_SETTER_METHODS


class Star(Sphere):
    """A sphere with a procedural, texture-free star surface shader.

    The base color comes from the ``temperature`` in kelvin (1000 to 40000
    is the useful range) using a blackbody approximation. Pass
    ``forced_color`` or call ``set_forced_color`` to override the blackbody
    color, for example to make a green star. Granulation, sunspots, limb
    darkening, and a rim glow are generated in WGSL. ``rotation_speed``
    churns the surface with scene time. Use the ``set_*`` methods from
    updaters or animations to change parameters while the scene runs.
    """

    shader_file: str = "star.wgsl"
    uniform_dtype: np.dtype = uniform_block_dtype(
        *COMMON_UNIFORMS,
        ("resolution", 2),
        ("closed_axes", 2),
        ("temperature", 1),
        ("forced_color", 3),
        ("use_forced_color", 1),
        ("granulation", 1),
        ("activity", 1),
        ("rotation_speed", 1),
        ("glow", 1),
        ("seed", 1),
    )

    def __init__(
        self,
        radius: float = 1.0,
        temperature: float = 5778.0,
        forced_color=None,
        granulation: float = 0.6,
        activity: float = 0.35,
        rotation_speed: float = 0.05,
        glow: float = 0.35,
        seed: float = 0.0,
        resolution: Tuple[int, int] = (73, 37),
        clockwise: bool = False,
        **kwargs,
    ):
        self.temperature = _star_kelvin(temperature)
        if forced_color is None:
            self.forced_color = None
            self.use_forced_color = 0.0
        else:
            self.forced_color = _star_color_rgb(forced_color)
            self.use_forced_color = 1.0
        self.granulation = _finite_param_float("Star", "granulation", granulation)
        self.activity = _finite_param_float("Star", "activity", activity)
        self.rotation_speed = _finite_param_float("Star", "rotation_speed", rotation_speed)
        self.glow = _finite_param_float("Star", "glow", glow)
        self.seed = _finite_param_float("Star", "seed", seed)
        super().__init__(
            radius=radius,
            resolution=resolution,
            clockwise=clockwise,
            **kwargs,
        )

    def init_uniforms(self):
        super().init_uniforms()
        self.uniforms["temperature"] = self.temperature
        self.uniforms["forced_color"] = (
            np.ones(3) if self.forced_color is None else self.forced_color
        )
        self.uniforms["use_forced_color"] = self.use_forced_color
        self.uniforms["granulation"] = self.granulation
        self.uniforms["activity"] = self.activity
        self.uniforms["rotation_speed"] = self.rotation_speed
        self.uniforms["glow"] = self.glow
        self.uniforms["seed"] = self.seed

    def set_temperature(self, temperature: float) -> "Star":
        self.temperature = _star_kelvin(temperature)
        self.set_uniform(recurse=False, temperature=self.temperature)
        return self

    def set_forced_color(self, color) -> "Star":
        self.forced_color = _star_color_rgb(color)
        self.use_forced_color = 1.0
        self.set_uniform(
            recurse=False,
            forced_color=self.forced_color,
            use_forced_color=self.use_forced_color,
        )
        return self

    def clear_forced_color(self) -> "Star":
        self.forced_color = None
        self.use_forced_color = 0.0
        self.set_uniform(recurse=False, use_forced_color=self.use_forced_color)
        return self

    def set_granulation(self, granulation: float) -> "Star":
        self.granulation = _finite_param_float("Star", "granulation", granulation)
        self.set_uniform(recurse=False, granulation=self.granulation)
        return self

    def set_activity(self, activity: float) -> "Star":
        self.activity = _finite_param_float("Star", "activity", activity)
        self.set_uniform(recurse=False, activity=self.activity)
        return self

    def set_rotation_speed(self, rotation_speed: float) -> "Star":
        self.rotation_speed = _finite_param_float("Star", "rotation_speed", rotation_speed)
        self.set_uniform(recurse=False, rotation_speed=self.rotation_speed)
        return self

    def set_glow(self, glow: float) -> "Star":
        self.glow = _finite_param_float("Star", "glow", glow)
        self.set_uniform(recurse=False, glow=self.glow)
        return self

    def set_seed(self, seed: float) -> "Star":
        self.seed = _finite_param_float("Star", "seed", seed)
        self.set_uniform(recurse=False, seed=self.seed)
        return self

    @property
    def animate(self) -> _StarAnimateBuilder:
        return _StarAnimateBuilder(self)


class Torus(Surface):
    def __init__(
        self,
        u_range: Tuple[float, float] = (0, TAU),
        v_range: Tuple[float, float] = (0, TAU),
        r1: float = 3.0,
        r2: float = 1.0,
        **kwargs,
    ):
        self.r1 = r1
        self.r2 = r2
        super().__init__(
            u_range=u_range,
            v_range=v_range,
            **kwargs,
        )

    def uv_func(self, u: float, v: float) -> np.ndarray:
        P = np.array([math.cos(u), math.sin(u), 0])
        return (self.r1 - self.r2 * math.cos(v)) * P - self.r2 * math.sin(v) * OUT


class Cylinder(Surface):
    def __init__(
        self,
        u_range: Tuple[float, float] = (0, TAU),
        v_range: Tuple[float, float] = (-1, 1),
        resolution: Tuple[int, int] = (101, 11),
        height: float = 2,
        radius: float = 1,
        axis: Vect3 = OUT,
        **kwargs,
    ):
        self.height = height
        self.radius = radius
        self.axis = axis
        super().__init__(
            u_range=u_range,
            v_range=v_range,
            resolution=resolution,
            **kwargs
        )

    def init_points(self):
        super().init_points()
        self.scale(self.radius)
        self.set_depth(self.height, stretch=True)
        self.apply_matrix(z_to_vector(self.axis))

    def uv_func(self, u: float, v: float) -> np.ndarray:
        return np.array([np.cos(u), np.sin(u), v])


class Cone(Cylinder):
    def __init__(
        self,
        u_range: Tuple[float, float] = (0, TAU),
        v_range: Tuple[float, float] = (0, 1),
        *args,
        **kwargs,
    ):
        super().__init__(u_range=u_range, v_range=v_range, *args, **kwargs)

    def uv_func(self, u: float, v: float) -> np.ndarray:
        return np.array([(1 - v) * np.cos(u), (1 - v) * np.sin(u), v])


class Line3D(Cylinder):
    def __init__(
        self,
        start: Vect3,
        end: Vect3,
        width: float = 0.05,
        resolution: Tuple[int, int] = (21, 25),
        **kwargs
    ):
        axis = end - start
        super().__init__(
            height=get_norm(axis),
            radius=width / 2,
            axis=axis,
            resolution=resolution,
            **kwargs
        )
        self.shift((start + end) / 2)


class Disk3D(Surface):
    def __init__(
        self,
        radius: float = 1,
        u_range: Tuple[float, float] = (0, 1),
        v_range: Tuple[float, float] = (0, TAU),
        resolution: Tuple[int, int] = (2, 100),
        **kwargs
    ):
        super().__init__(
            u_range=u_range,
            v_range=v_range,
            resolution=resolution,
            **kwargs,
        )
        self.scale(radius)

    def uv_func(self, u: float, v: float) -> np.ndarray:
        return np.array([
            u * math.cos(v),
            u * math.sin(v),
            0
        ])


class Square3D(Surface):
    def __init__(
        self,
        side_length: float = 2.0,
        u_range: Tuple[float, float] = (-1, 1),
        v_range: Tuple[float, float] = (-1, 1),
        resolution: Tuple[int, int] = (2, 2),
        **kwargs,
    ):
        super().__init__(
            u_range=u_range, 
            v_range=v_range, 
            resolution=resolution, 
            **kwargs
        )
        self.scale(side_length / 2)

    def uv_func(self, u: float, v: float) -> np.ndarray:
        return np.array([u, v, 0])


def square_to_cube_faces(square: T) -> list[T]:
    radius = square.get_height() / 2
    square.move_to(radius * OUT)
    result = [square.copy()]
    result.extend([
        square.copy().rotate(PI / 2, axis=vect, about_point=ORIGIN)
        for vect in compass_directions(4)
    ])
    result.append(square.copy().rotate(PI, RIGHT, about_point=ORIGIN))
    return result


class Cube(Group):
    def __init__(
        self,
        color: ManimColor = BLUE,
        opacity: float = 1,
        shading: Tuple[float, float, float] = (0.1, 0.5, 0.1),
        square_resolution: Tuple[int, int] = (2, 2),
        side_length: float = 2,
        **kwargs,
    ):
        face = Square3D(
            resolution=square_resolution,
            side_length=side_length,
            color=color,
            opacity=opacity,
            shading=shading,
        )
        super().__init__(*square_to_cube_faces(face), **kwargs)


class Prism(Cube):
    def __init__(
        self,
        width: float = 3.0,
        height: float = 2.0,
        depth: float = 1.0,
        **kwargs
    ):
        super().__init__(**kwargs)
        for dim, value in enumerate([width, height, depth]):
            self.rescale_to_fit(value, dim, stretch=True)


class VGroup3D(VGroup):
    def __init__(
        self,
        *vmobjects: VMobject,
        depth_test: bool = True,
        shading: Tuple[float, float, float] = (0.2, 0.2, 0.2),
        **kwargs
    ):
        super().__init__(*vmobjects, **kwargs)
        self.set_shading(*shading)
        if depth_test:
            self.apply_depth_test()


class VCube(VGroup3D):
    def __init__(
        self,
        side_length: float = 2.0,
        fill_color: ManimColor = BLUE_D,
        fill_opacity: float = 1,
        stroke_width: float = 0,
        **kwargs
    ):
        style = dict(
            fill_color=fill_color,
            fill_opacity=fill_opacity,
            stroke_width=stroke_width,
            **kwargs
        )
        face = Square(side_length=side_length, **style)
        super().__init__(*square_to_cube_faces(face), **style)


class VPrism(VCube):
    def __init__(
        self,
        width: float = 3.0,
        height: float = 2.0,
        depth: float = 1.0,
        **kwargs
    ):
        super().__init__(**kwargs)
        for dim, value in enumerate([width, height, depth]):
            self.rescale_to_fit(value, dim, stretch=True)


class Dodecahedron(VGroup3D):
    def __init__(
        self,
        fill_color: ManimColor = BLUE_E,
        fill_opacity: float = 1,
        stroke_color: ManimColor = BLUE_E,
        stroke_width: float = 1,
        shading: Tuple[float, float, float] = (0.2, 0.2, 0.2),
        **kwargs,
    ):
        style = dict(
            fill_color=fill_color,
            fill_opacity=fill_opacity,
            stroke_color=stroke_color,
            stroke_width=stroke_width,
            shading=shading,
            **kwargs
        )

        # Start by creating two of the pentagons, meeting
        # back to back on the positive x-axis
        phi = (1 + math.sqrt(5)) / 2
        x, y, z = np.identity(3)
        pentagon1 = Polygon(
            np.array([phi, 1 / phi, 0]),
            np.array([1, 1, 1]),
            np.array([1 / phi, 0, phi]),
            np.array([1, -1, 1]),
            np.array([phi, -1 / phi, 0]),
            **style
        )
        pentagon2 = pentagon1.copy().stretch(-1, 2, about_point=ORIGIN)
        pentagon2.reverse_points()
        x_pair = VGroup(pentagon1, pentagon2)
        z_pair = x_pair.copy().apply_matrix(np.array([z, -x, -y]).T)
        y_pair = x_pair.copy().apply_matrix(np.array([y, z, x]).T)

        pentagons = [*x_pair, *y_pair, *z_pair]
        for pentagon in list(pentagons):
            pc = pentagon.copy()
            pc.apply_function(lambda p: -p)
            pc.reverse_points()
            pentagons.append(pc)

        super().__init__(*pentagons, **style)


class Prismify(VGroup3D):
    def __init__(self, vmobject, depth=1.0, direction=IN, **kwargs):
        # At the moment, this assume stright edges
        vect = depth * direction
        pieces = [vmobject.copy()]
        points = vmobject.get_anchors()
        for p1, p2 in adjacent_pairs(points):
            wall = VMobject()
            wall.match_style(vmobject)
            wall.set_points_as_corners([p1, p2, p2 + vect, p1 + vect])
            pieces.append(wall)
        top = vmobject.copy()
        top.shift(vect)
        top.reverse_points()
        pieces.append(top)
        super().__init__(*pieces, **kwargs)
