from __future__ import annotations

import itertools as it
import math

import numpy as np
from scipy.integrate import solve_ivp

from phanimlib.constants import FRAME_HEIGHT, FRAME_WIDTH
from phanimlib.constants import RIGHT
from phanimlib.constants import DEFAULT_MOBJECT_COLOR
from phanimlib.animation.indication import VShowPassingFlash
from phanimlib.mobject.types.vectorized_mobject import VGroup
from phanimlib.mobject.types.vectorized_mobject import VMobject
from phanimlib.utils.bezier import approx_smooth_quadratic_bezier_handles
from phanimlib.utils.bezier import interpolate
from phanimlib.utils.bezier import inverse_interpolate
from phanimlib.config import manim_config
from phanimlib.utils.color import color_to_rgba
from phanimlib.utils.color import get_colormap_list
from phanimlib.utils.color import get_color_map
from phanimlib.utils.iterables import cartesian_product
from phanimlib.utils.iterables import resize_with_interpolation
from phanimlib.utils.rate_functions import linear
from phanimlib.utils.space_ops import get_norm


_FAST_MAX_STEP = 0.5
_FAST_MIN_STEP = 0.01
_FAST_INITIAL_STEP = 0.1
_FAST_TARGET_TURN = math.radians(10.0)
_FAST_MAX_TURN = math.radians(40.0)


def _resolve_quality(quality: str) -> str:
    """Pick the solver mode. Auto uses fast only in a live preview window."""
    if quality not in ("auto", "fast", "accurate"):
        raise ValueError(
            f"quality must be 'auto', 'fast' or 'accurate', not {quality!r}"
        )
    if quality != "auto":
        return quality
    scene = getattr(manim_config.run, "current_scene", None)
    if scene is not None and getattr(scene, "window", None) is not None:
        writer = getattr(scene, "file_writer", None)
        if writer is not None and not writer.write_to_movie:
            return "fast"
    return "accurate"


def _smooth_path_points(points: np.ndarray) -> np.ndarray:
    """Build a smooth quadratic path in one call, as set_points_smoothly does."""
    anchors = np.asarray(points, dtype=float)
    if len(anchors) <= 1:
        return anchors
    handles = 0.5 * (anchors[:-1] + anchors[1:])
    if len(anchors) > 2:
        tangent_out = handles - anchors[:-1]
        tangent_in = anchors[1:] - handles
        tangent_in_inner = tangent_in[:-1].copy()
        tangent_in_inner[(tangent_out[:-1] == 0).all(1)] = 0.0
        dots = (tangent_in_inner * tangent_out[1:]).sum(1)
        norms = np.sqrt(
            (tangent_in_inner ** 2).sum(1) * (tangent_out[1:] ** 2).sum(1)
        )
        is_smooth = bool((dots >= norms * math.cos(math.radians(1.0))).all())
    else:
        is_smooth = True
    if not is_smooth:
        handles = approx_smooth_quadratic_bezier_handles(anchors)
        starts = anchors[:-1]
        ends = anchors[1:]
        false_ends = (starts == handles).all(1)
        handles[false_ends] = 0.5 * (starts[false_ends] + ends[false_ends])
        degenerate = (handles == ends).all(1)
        handles[degenerate] = 0.5 * (starts[degenerate] + ends[degenerate])
    points_array = np.empty((2 * len(anchors) - 1, 3), dtype=float)
    points_array[0::2] = anchors
    points_array[1::2] = np.asarray(handles).reshape(-1, 3)
    return points_array

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Callable, Iterable, Sequence, TypeVar, Tuple, Optional
    from phanimlib.typing import ManimColor, Vect3, VectN, VectArray, Vect3Array, Vect4Array

    from phanimlib.mobject.coordinate_systems import CoordinateSystem
    from phanimlib.mobject.mobject import Mobject

    T = TypeVar("T")


#### Delete these two ###
def get_vectorized_rgb_gradient_function(
    min_value: T,
    max_value: T,
    color_map: str
) -> Callable[[VectN], Vect3Array]:
    rgbs = np.array(get_colormap_list(color_map))

    def func(values):
        alphas = inverse_interpolate(
            min_value, max_value, np.array(values)
        )
        alphas = np.clip(alphas, 0, 1)
        scaled_alphas = alphas * (len(rgbs) - 1)
        indices = scaled_alphas.astype(int)
        next_indices = np.clip(indices + 1, 0, len(rgbs) - 1)
        inter_alphas = scaled_alphas % 1
        inter_alphas = inter_alphas.repeat(3).reshape((len(indices), 3))
        result = interpolate(rgbs[indices], rgbs[next_indices], inter_alphas)
        return result

    return func


def get_rgb_gradient_function(
    min_value: T,
    max_value: T,
    color_map: str
) -> Callable[[float], Vect3]:
    vectorized_func = get_vectorized_rgb_gradient_function(min_value, max_value, color_map)
    return lambda value: vectorized_func(np.array([value]))[0]
####


def ode_solution_points(function, state0, time, dt=0.01):
    solution = solve_ivp(
        lambda t, state: function(state),
        t_span=(0, time),
        y0=state0,
        t_eval=np.arange(0, time, dt)
    )
    return solution.y.T


def move_along_vector_field(
    mobject: Mobject,
    func: Callable[[Vect3], Vect3]
) -> Mobject:
    mobject.add_updater(
        lambda m, dt: m.shift(
            func(m.get_center()) * dt
        )
    )
    return mobject


def move_submobjects_along_vector_field(
    mobject: Mobject,
    func: Callable[[Vect3], Vect3]
) -> Mobject:
    def apply_nudge(mob, dt):
        for submob in mob:
            x, y = submob.get_center()[:2]
            if abs(x) < FRAME_WIDTH and abs(y) < FRAME_HEIGHT:
                submob.shift(func(submob.get_center()) * dt)

    mobject.add_updater(apply_nudge)
    return mobject


def move_points_along_vector_field(
    mobject: Mobject,
    func: Callable[[float, float], Iterable[float]],
    coordinate_system: CoordinateSystem
) -> Mobject:
    cs = coordinate_system
    origin = cs.get_origin()

    def apply_nudge(mob, dt):
        mob.apply_function(
            lambda p: p + (cs.c2p(*func(*cs.p2c(p))) - origin) * dt
        )
    mobject.add_updater(apply_nudge)
    return mobject


def get_sample_coords(
    coordinate_system: CoordinateSystem,
    density: float = 1.0
) -> it.product[tuple[Vect3, ...]]:
    ranges = []
    for range_args in coordinate_system.get_all_ranges():
        _min, _max, step = range_args
        step /= density
        ranges.append(np.arange(_min, _max + step, step))
    return np.array(list(it.product(*ranges)))


def vectorize(pointwise_function: Callable[[Tuple], Tuple]):
    def v_func(coords_array: VectArray) -> VectArray:
        return np.array([pointwise_function(*coords) for coords in coords_array])

    return v_func


# Mobjects


class VectorField(VMobject):
    def __init__(
        self,
        # Vectorized function: Takes in an array of coordinates, returns an array of outputs.
        func: Callable[[VectArray], VectArray],
        # Typically a set of Axes or NumberPlane
        coordinate_system: CoordinateSystem,
        sample_coords: Optional[VectArray] = None,
        density: float = 2.0,
        magnitude_range: Optional[Tuple[float, float]] = None,
        color: Optional[ManimColor] = None,
        color_map_name: Optional[str] = "3b1b_colormap",
        color_map: Optional[Callable[[Sequence[float]], Vect4Array]] = None,
        stroke_opacity: float = 1.0,
        stroke_width: float = 3,
        tip_width_ratio: float = 4,
        tip_len_to_width: float = 0.01,
        max_vect_len: float | None = None,
        max_vect_len_to_step_size: float = 0.8,
        flat_stroke: bool = False,
        norm_to_opacity_func=None,  # TODO, check on this
        **kwargs
    ):
        self.func = func
        self.coordinate_system = coordinate_system
        self.stroke_width = stroke_width
        self.tip_width_ratio = tip_width_ratio
        self.tip_len_to_width = tip_len_to_width
        self.norm_to_opacity_func = norm_to_opacity_func

        # Search for sample_points
        if sample_coords is not None:
            self.sample_coords = sample_coords
        else:
            self.sample_coords = get_sample_coords(coordinate_system, density)
        self.update_sample_points()

        if max_vect_len is None:
            step_size = get_norm(self.sample_points[1] - self.sample_points[0])
            self.max_displayed_vect_len = max_vect_len_to_step_size * step_size
        else:
            self.max_displayed_vect_len = max_vect_len * coordinate_system.x_axis.get_unit_size()

        # Prepare the color map
        if magnitude_range is None:
            max_value = max(map(get_norm, func(self.sample_coords)))
            magnitude_range = (0, max_value)

        self.magnitude_range = magnitude_range

        if color is not None:
            self.color_map = None
        else:
            self.color_map = color_map or get_color_map(color_map_name)

        self.init_base_stroke_width_array(len(self.sample_coords))

        super().__init__(
            stroke_opacity=stroke_opacity,
            flat_stroke=flat_stroke,
            **kwargs
        )
        self.set_stroke(color, stroke_width)
        self.update_vectors()

    def init_points(self):
        n_samples = len(self.sample_coords)
        self.set_points(np.zeros((8 * n_samples - 1, 3)))

    def get_sample_points(
        self,
        center: np.ndarray,
        width: float,
        height: float,
        depth: float,
        x_density: float,
        y_density: float,
        z_density: float
    ) -> np.ndarray:
        to_corner = np.array([width / 2, height / 2, depth / 2])
        spacings = 1.0 / np.array([x_density, y_density, z_density])
        to_corner = spacings * (to_corner / spacings).astype(int)
        lower_corner = center - to_corner
        upper_corner = center + to_corner + spacings
        return cartesian_product(*(
            np.arange(low, high, space)
            for low, high, space in zip(lower_corner, upper_corner, spacings)
        ))

    def init_base_stroke_width_array(self, n_sample_points):
        arr = np.ones(8 * n_sample_points - 1)
        arr[4::8] = self.tip_width_ratio
        arr[5::8] = self.tip_width_ratio * 0.5
        arr[6::8] = 0
        arr[7::8] = 0
        self.base_stroke_width_array = arr

    def set_sample_coords(self, sample_coords: VectArray):
        self.sample_coords = sample_coords
        return self

    def set_stroke(self, color=None, width=None, opacity=None, behind=None, flat=None, recurse=True):
        super().set_stroke(color, None, opacity, behind, flat, recurse)
        if width is not None:
            self.set_stroke_width(float(width))
        return self

    def set_stroke_width(self, width: float):
        if self.get_num_points() > 0:
            self.data['stroke_width'] = width * self.base_stroke_width_array[:, np.newaxis]
            self.stroke_width = width
        return self

    def update_sample_points(self):
        self.sample_points = self.coordinate_system.c2p(*self.sample_coords.T)

    def update_vectors(self):
        tip_width = self.tip_width_ratio * self.stroke_width
        tip_len = self.tip_len_to_width * tip_width

        # Outputs in the coordinate system
        outputs = self.func(self.sample_coords)
        output_norms = np.linalg.norm(outputs, axis=1)[:, np.newaxis]

        # Corresponding vector values in global coordinates
        out_vects = self.coordinate_system.c2p(*outputs.T) - self.coordinate_system.get_origin()
        out_vect_norms = np.linalg.norm(out_vects, axis=1)[:, np.newaxis]
        unit_outputs = np.zeros_like(out_vects)
        np.true_divide(out_vects, out_vect_norms, out=unit_outputs, where=(out_vect_norms > 0))

        # How long should the arrows be drawn, in global coordinates
        max_len = self.max_displayed_vect_len
        if max_len < np.inf:
            drawn_norms = max_len * np.tanh(out_vect_norms / max_len)
        else:
            drawn_norms = out_vect_norms

        # What's the distance from the base of an arrow to
        # the base of its head?
        dist_to_head_base = np.clip(drawn_norms - tip_len, 0, np.inf)  # Mixing units!

        # Everything below writes through views onto the data rather than replacing fields
        with self.data.being_written():
            # Set all points
            points = self.get_points()
            points[0::8] = self.sample_points
            points[2::8] = self.sample_points + dist_to_head_base * unit_outputs
            points[4::8] = points[2::8]
            points[6::8] = self.sample_points + drawn_norms * unit_outputs
            for i in (1, 3, 5):
                points[i::8] = 0.5 * (points[i - 1::8] + points[i + 1::8])
            points[7::8] = points[6:-1:8]

            # Adjust stroke widths
            width_arr = self.stroke_width * self.base_stroke_width_array
            width_scalars = np.clip(drawn_norms / tip_len, 0, 1)
            width_scalars = np.repeat(width_scalars, 8)[:-1]
            self.get_stroke_widths()[:] = width_scalars * width_arr

            # Potentially adjust opacity and color
            if self.color_map is not None:
                self.get_stroke_colors()  # Ensures the array is updated to appropriate length
                low, high = self.magnitude_range
                self.data['stroke_rgba'][:, :3] = self.color_map(
                    inverse_interpolate(low, high, np.repeat(output_norms, 8)[:-1])
                )[:, :3]

            if self.norm_to_opacity_func is not None:
                self.get_stroke_opacities()[:] = self.norm_to_opacity_func(
                    np.repeat(output_norms, 8)[:-1]
                )
        return self


class TimeVaryingVectorField(VectorField):
    def __init__(
        self,
        # Takes in an array of points and a float for time
        time_func: Callable[[VectArray, float], VectArray],
        coordinate_system: CoordinateSystem,
        **kwargs
    ):
        self.time = 0

        def func(coords):
            return time_func(coords, self.time)

        super().__init__(func, coordinate_system, **kwargs)
        self.add_updater(lambda m, dt: m.increment_time(dt))
        self.always.update_vectors()

    def increment_time(self, dt):
        self.time += dt


class StreamLines(VGroup):
    def __init__(
        self,
        func: Callable[[VectArray], VectArray],
        coordinate_system: CoordinateSystem,
        density: float = 1.0,
        n_repeats: int = 1,
        noise_factor: float | None = None,
        # Config for drawing lines
        solution_time: float = 3,
        dt: float = 0.05,
        arc_len: float = 3,
        max_time_steps: int = 200,
        n_samples_per_line: int = 10,
        cutoff_norm: float = 15,
        # Style info
        stroke_width: float = 1.0,
        stroke_color: ManimColor = DEFAULT_MOBJECT_COLOR,
        stroke_opacity: float = 1,
        color_by_magnitude: bool = True,
        magnitude_range: Tuple[float, float] = (0, 2.0),
        taper_stroke_width: bool = False,
        color_map: str = "3b1b_colormap",
        **kwargs
    ):
        super().__init__(**kwargs)
        self.func = func
        self.coordinate_system = coordinate_system
        self.density = density
        self.n_repeats = n_repeats
        self.noise_factor = noise_factor
        self.solution_time = solution_time
        self.dt = dt
        self.arc_len = arc_len
        self.max_time_steps = max_time_steps
        self.n_samples_per_line = n_samples_per_line
        self.cutoff_norm = cutoff_norm
        self.stroke_width = stroke_width
        self.stroke_color = stroke_color
        self.stroke_opacity = stroke_opacity
        self.color_by_magnitude = color_by_magnitude
        self.magnitude_range = magnitude_range
        self.taper_stroke_width = taper_stroke_width
        self.color_map = color_map

        self.draw_lines()
        self.init_style()

    def point_func(self, points: Vect3Array) -> Vect3:
        in_coords = np.array(self.coordinate_system.p2c(points)).T
        out_coords = self.func(in_coords)
        origin = self.coordinate_system.get_origin()
        return self.coordinate_system.c2p(*out_coords.T) - origin

    def draw_lines(self) -> None:
        lines = []

        # Todo, it feels like coordinate system should just have
        # the ODE solver built into it, no?
        lines = []
        for coords in self.get_sample_coords():
            solution_coords = ode_solution_points(self.func, coords, self.solution_time, self.dt)
            line = VMobject()
            line.set_points_smoothly(self.coordinate_system.c2p(*solution_coords.T))
            # TODO, account for arc length somehow?
            line.virtual_time = self.solution_time
            lines.append(line)
        self.set_submobjects(lines)

    def get_sample_coords(self):
        cs = self.coordinate_system
        sample_coords = get_sample_coords(cs, self.density)

        noise_factor = self.noise_factor
        if noise_factor is None:
            noise_factor = (cs.x_axis.get_unit_size() / self.density) * 0.5

        return np.array([
            coords + noise_factor * np.random.random(coords.shape)
            for n in range(self.n_repeats)
            for coords in sample_coords
        ])

    def init_style(self) -> None:
        if self.color_by_magnitude:
            values_to_rgbs = get_vectorized_rgb_gradient_function(
                *self.magnitude_range, self.color_map,
            )
            cs = self.coordinate_system
            for line in self.submobjects:
                norms = [
                    get_norm(self.func(cs.p2c(point)))
                    for point in line.get_points()
                ]
                rgbs = values_to_rgbs(norms)
                rgbas = np.zeros((len(rgbs), 4))
                rgbas[:, :3] = rgbs
                rgbas[:, 3] = self.stroke_opacity
                line.set_rgba_array(rgbas, "stroke_rgba")
        else:
            self.set_stroke(self.stroke_color, opacity=self.stroke_opacity)

        if self.taper_stroke_width:
            width = [0, self.stroke_width, 0]
        else:
            width = self.stroke_width
        self.set_stroke(width=width)


class FieldLines(VGroup):
    """Curves that follow a vector field.

    Each curve starts at a seed point and moves along the field, so it shows
    where a particle would go. The solver is deterministic and has no
    randomness, so the same input and solver mode always draw the same picture.
    That keeps timeline seeking and repeated renders identical.

    The field follows the `VectorField` convention: `func` takes an array of
    coordinates in the coordinate system and returns an array of vectors in the
    same units.

    Parameters
    ----------
    func
        Field function. Takes an array of shape `(n, dimension)` and returns
        an array of the same shape.
    coordinate_system
        The system the field lives in, for example `Axes` or `ThreeDAxes`.
        Its ranges also bound the curves.
    density
        Seed density when `seeds` is None.
    seeds
        Optional seed coordinates, one row per line.
    seed_filter
        Optional function that takes the seed coordinates and returns a bool
        mask. Use it to start lines only in part of the plane.
    step_size
        Length of one integration step, in frame units.
    max_steps
        Largest number of steps in each direction. Each step costs field calls,
        so a large value makes a scene slower.
    max_length
        Largest arc length of a curve, in frame units. None means no limit.
        With `bidirectional`, this is the budget for each direction.
    min_magnitude_ratio
        A curve stops where the field is weaker than this fraction of the
        strongest seed value. It stops lines that fall into a point.
    bidirectional
        Also integrate backwards from the seed, so the curve crosses the seed.
    arrow_spacing
        Distance between direction arrows, in frame units. None draws no
        arrows.
    quality
        Solver mode: "auto" (default), "fast" or "accurate". "auto" uses
        the adaptive fast solver only in a live preview window that is not
        writing a movie. Final renders and headless use stay accurate.

    Call `refresh()` to retrace the field and update the existing lines and
    arrows in place when the field changes, for example from an updater.
    """

    def __init__(
        self,
        func: Callable[[VectArray], VectArray],
        coordinate_system: CoordinateSystem,
        density: float = 1.0,
        seeds: Optional[VectArray] = None,
        seed_filter: Optional[Callable[[VectArray], np.ndarray]] = None,
        step_size: float = 0.05,
        max_steps: int = 300,
        max_length: Optional[float] = None,
        min_magnitude_ratio: float = 1e-3,
        bidirectional: bool = True,
        max_points_per_line: int = 80,
        quality: str = "auto",
        # Style info
        stroke_width: float = 1.5,
        stroke_color: ManimColor = DEFAULT_MOBJECT_COLOR,
        stroke_opacity: float = 1.0,
        color_by_magnitude: bool = True,
        magnitude_range: Optional[Tuple[float, float]] = None,
        color_map: str = "3b1b_colormap",
        taper_stroke_width: bool = False,
        arrow_spacing: Optional[float] = None,
        arrow_size: float = 0.15,
        arrow_thickness: float = 1.5,
        arrow_color: Optional[ManimColor] = None,
        **kwargs
    ):
        super().__init__(**kwargs)
        self.func = func
        self.coordinate_system = coordinate_system
        self.density = density
        self.step_size = step_size
        self.max_steps = max_steps
        self.max_length = max_length
        self.min_magnitude_ratio = min_magnitude_ratio
        self.bidirectional = bidirectional
        self.max_points_per_line = max_points_per_line
        self.quality = _resolve_quality(quality)
        self.stroke_width = stroke_width
        self.stroke_color = stroke_color
        self.stroke_opacity = stroke_opacity
        self.color_by_magnitude = color_by_magnitude
        self.color_map = color_map
        self.taper_stroke_width = taper_stroke_width
        self.arrow_spacing = arrow_spacing
        self.arrow_size = arrow_size
        self.arrow_thickness = arrow_thickness
        self.arrow_color = arrow_color

        ranges = coordinate_system.get_all_ranges()
        if len(ranges) == 0:
            raise ValueError(
                "FieldLines needs a coordinate system with ranges, "
                f"but {type(coordinate_system).__name__} has none"
            )
        self.range_low = np.array([r[0] for r in ranges], dtype=float)
        self.range_high = np.array([r[1] for r in ranges], dtype=float)
        self.origin = coordinate_system.get_origin()
        self._affine_mapping = self._build_affine_mapping()

        self.seed_coords = self.get_seed_coords(seeds, seed_filter)
        self.seed_points = self.coords_to_points(self.seed_coords)

        self._auto_magnitude_range = magnitude_range is None
        if magnitude_range is None:
            self.magnitude_range = (0.0, 0.0)
        else:
            self.magnitude_range = magnitude_range
        self.min_magnitude = 0.0

        # Caches, pool state and reusable buffers. Buffers live in a dict so
        # timeline copies do not copy the scratch arrays.
        self._colormap_rgbs = None
        self._color_key = None
        self._values_to_rgbs = None
        self._fixed_line_rgba = None
        self._arrow_template = None
        self._fixed_arrow_rgba = None
        self._arrow_visible: list[bool] = []
        self._line_visible: list[bool] = []
        self._line_width_len: list[int] = []
        self._buffers: dict = {}
        self._max_line_points = 2 * max(2, int(max_points_per_line)) - 1
        self._drawing_signature_cache = None

        self.lines = VGroup()
        self.arrows = VGroup()
        self.add(self.lines, self.arrows)

        from phanimlib import _engine

        self._rust_enabled = _engine.subsystem_engine("field_lines") == "rust"
        self._rust_state = None
        self._lowered_field = None
        if self._rust_enabled:
            from phanimlib._engine.expr import try_lower_function

            self._lowered_field = try_lower_function(func, expected_arity=1)

        self.paths: list[np.ndarray] = []
        self.magnitudes: list[np.ndarray] = []
        self.draw_lines()

    # Seed handling

    def get_seed_coords(
        self,
        seeds: Optional[VectArray],
        seed_filter: Optional[Callable[[VectArray], np.ndarray]],
    ) -> np.ndarray:
        if seeds is None:
            coords = np.asarray(get_sample_coords(self.coordinate_system, self.density))
        else:
            coords = np.asarray(seeds, dtype=float)
            if coords.ndim == 1:
                coords = coords[np.newaxis, :]
        if seed_filter is not None and len(coords) > 0:
            mask = np.asarray(seed_filter(coords), dtype=bool)
            coords = coords[mask]
        return coords

    # Field evaluation

    def _build_affine_mapping(self):
        """Cache a fast affine coordinate map when the system is linear."""
        try:
            dim = len(self.range_low)
            spans = self.range_high - self.range_low
            base = self.range_low.copy()
            deltas = np.where(np.abs(spans) > 0, spans * 0.25, 1.0)
            cs = self.coordinate_system

            def c2p(coords):
                result = np.asarray(cs.c2p(*np.asarray(coords).T), dtype=float)
                if result.ndim == 1:
                    result = result[np.newaxis, :]
                return result

            base_point = c2p(base[np.newaxis, :])[0]
            basis = np.empty((3, dim), dtype=float)
            for axis in range(dim):
                probe = base.copy()
                probe[axis] += deltas[axis]
                basis[:, axis] = (c2p(probe[np.newaxis, :])[0] - base_point) / deltas[axis]

            test_coords = np.vstack([
                base + 0.5 * spans,
                base + spans * np.linspace(0.2, 0.8, dim) + 0.1 * deltas,
            ])
            predicted_points = base_point + (test_coords - base) @ basis.T
            actual_points = c2p(test_coords)
            if not np.allclose(predicted_points, actual_points, rtol=1e-7, atol=1e-7):
                return None

            pinv = np.linalg.pinv(basis)
            predicted_coords = base + (actual_points - base_point) @ pinv.T
            raw_coords = cs.p2c(actual_points)
            if isinstance(raw_coords, tuple):
                actual_coords = np.stack(
                    [np.asarray(column, dtype=float) for column in raw_coords],
                    axis=-1,
                )
            else:
                actual_coords = np.asarray(raw_coords, dtype=float)
                if actual_coords.shape == (dim, len(actual_points)):
                    actual_coords = actual_coords.T
            if actual_coords.shape != predicted_coords.shape:
                return None
            if not np.allclose(predicted_coords, actual_coords, rtol=1e-7, atol=1e-7):
                return None
            basis_t = basis.T.copy()
            pinv_t = pinv.T.copy()
            point_offset = base_point - base @ basis_t
            coord_offset = base - base_point @ pinv_t
            return basis_t, pinv_t, point_offset, coord_offset
        except Exception:
            return None

    def coords_to_points(self, coords: np.ndarray) -> np.ndarray:
        """Convert an array of coordinates into an array of points."""
        if len(coords) == 0:
            return np.zeros((0, 3))
        array = np.asarray(coords, dtype=float)
        if array.ndim == 1:
            array = array[np.newaxis, :]
        if self._affine_mapping is not None:
            basis_t, _, point_offset, _ = self._affine_mapping
            return array @ basis_t + point_offset
        points = self.coordinate_system.c2p(*array.T)
        points = np.asarray(points, dtype=float)
        if points.ndim == 1:
            points = points[np.newaxis, :]
        return points

    def field_at_points(
        self,
        points: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return unit directions, speeds and coordinates at the given points."""
        if self._affine_mapping is not None:
            basis_t, pinv_t, _, coord_offset = self._affine_mapping
            coords = points @ pinv_t + coord_offset
        else:
            coords = np.asarray(self.coordinate_system.p2c(points), dtype=float)
            if coords.ndim == 1:
                coords = coords[np.newaxis, :]
            else:
                coords = coords.T
        out = np.asarray(self.func(coords), dtype=float)
        if out.ndim == 1:
            out = out[np.newaxis, :]
        if self._affine_mapping is not None:
            vectors = out @ basis_t
        else:
            vectors = self.coords_to_points(out) - self.origin
        speeds = np.sqrt((vectors * vectors).sum(axis=1))
        units = np.zeros_like(vectors)
        np.true_divide(
            vectors,
            speeds[:, np.newaxis],
            out=units,
            where=speeds[:, np.newaxis] > 0,
        )
        return units, speeds, coords

    def field_speeds(self, points: np.ndarray) -> np.ndarray:
        if len(points) == 0:
            return np.zeros(0)
        return self.field_at_points(points)[1]

    def rk4_step(self, points: np.ndarray, step: float) -> np.ndarray:
        k1 = self.field_at_points(points)[0]
        k2 = self.field_at_points(points + 0.5 * step * k1)[0]
        k3 = self.field_at_points(points + 0.5 * step * k2)[0]
        k4 = self.field_at_points(points + step * k3)[0]
        return points + (step / 6.0) * (k1 + 2 * k2 + 2 * k3 + k4)

    def inside_ranges(self, coords: np.ndarray) -> np.ndarray:
        return np.all(
            (coords >= self.range_low - 1e-9) & (coords <= self.range_high + 1e-9),
            axis=1,
        )

    # Integration

    def _integrate_batch(
        self,
        initial_points: np.ndarray,
        signs: np.ndarray,
        step_abs: float,
    ) -> tuple[list[np.ndarray], list[np.ndarray]]:
        n_rows = len(initial_points)
        units, speeds, _ = self.field_at_points(initial_points)
        use_buffer = n_rows * (self.max_steps + 1) <= 2_000_000
        if use_buffer:
            path_buffer = np.empty(
                (n_rows, self.max_steps + 1, initial_points.shape[1]), dtype=float,
            )
            magnitude_buffer = np.empty((n_rows, self.max_steps + 1), dtype=float)
            counts = np.ones(n_rows, dtype=int)
            path_buffer[:, 0] = initial_points
            magnitude_buffer[:, 0] = speeds
        else:
            paths = [[point.copy()] for point in initial_points]
            magnitudes = [[speed] for speed in speeds]

        def collected() -> tuple[list[np.ndarray], list[np.ndarray]]:
            if not use_buffer:
                return (
                    [np.array(path) for path in paths],
                    [np.array(values) for values in magnitudes],
                )
            return (
                [path_buffer[i, :counts[i]].copy() for i in range(n_rows)],
                [magnitude_buffer[i, :counts[i]].copy() for i in range(n_rows)],
            )

        active_indices = np.flatnonzero(speeds > self.min_magnitude)
        if len(active_indices) == 0:
            return collected()

        active_points = initial_points[active_indices]
        active_signs = signs[active_indices]
        active_k1 = units[active_indices].copy()
        lengths = np.zeros(len(active_indices))

        for _ in range(self.max_steps):
            if len(active_indices) == 0:
                break
            signed_step = (step_abs * active_signs)[:, np.newaxis]
            k2 = self.field_at_points(active_points + 0.5 * signed_step * active_k1)[0]
            k3 = self.field_at_points(active_points + 0.5 * signed_step * k2)[0]
            k4 = self.field_at_points(active_points + signed_step * k3)[0]
            new_points = active_points + (signed_step / 6.0) * (
                active_k1 + 2 * k2 + 2 * k3 + k4
            )
            units_new, speeds_new, coords = self.field_at_points(new_points)
            keep = self.inside_ranges(coords) & (speeds_new > self.min_magnitude)
            if self.max_length is not None:
                keep &= lengths + step_abs <= self.max_length + 1e-12
            if not keep.any():
                break
            kept = np.flatnonzero(keep)
            if use_buffer:
                global_kept = active_indices[kept]
                positions = counts[global_kept]
                path_buffer[global_kept, positions] = new_points[kept]
                magnitude_buffer[global_kept, positions] = speeds_new[kept]
                counts[global_kept] = positions + 1
            else:
                for local in kept:
                    index = active_indices[local]
                    paths[index].append(new_points[local])
                    magnitudes[index].append(speeds_new[local])
            active_indices = active_indices[keep]
            active_points = new_points[keep]
            active_signs = active_signs[keep]
            active_k1 = units_new[keep]
            lengths = lengths[keep] + step_abs

        return collected()

    def _integrate_adaptive_batch(
        self,
        initial_points: np.ndarray,
        signs: np.ndarray,
    ) -> tuple[list[np.ndarray], list[np.ndarray]]:
        n_rows = len(initial_points)
        units, speeds, _ = self.field_at_points(initial_points)
        use_buffer = n_rows * (self.max_steps + 1) <= 2_000_000
        if use_buffer:
            path_buffer = np.empty(
                (n_rows, self.max_steps + 1, initial_points.shape[1]), dtype=float,
            )
            magnitude_buffer = np.empty((n_rows, self.max_steps + 1), dtype=float)
            counts = np.ones(n_rows, dtype=int)
            path_buffer[:, 0] = initial_points
            magnitude_buffer[:, 0] = speeds
        else:
            paths = [[point.copy()] for point in initial_points]
            magnitudes = [[speed] for speed in speeds]

        def collected() -> tuple[list[np.ndarray], list[np.ndarray]]:
            if not use_buffer:
                return (
                    [np.array(path) for path in paths],
                    [np.array(values) for values in magnitudes],
                )
            return (
                [path_buffer[i, :counts[i]].copy() for i in range(n_rows)],
                [magnitude_buffer[i, :counts[i]].copy() for i in range(n_rows)],
            )

        budget = float(self.step_size * self.max_steps)
        if self.max_length is not None:
            budget = min(budget, float(self.max_length))
        start_h = min(_FAST_INITIAL_STEP, _FAST_MAX_STEP, budget)
        active_indices = np.flatnonzero(speeds > self.min_magnitude)
        if (
            len(active_indices) == 0
            or self.max_steps <= 0
            or start_h < _FAST_MIN_STEP
        ):
            return collected()

        active_points = initial_points[active_indices]
        active_signs = signs[active_indices].astype(float)
        active_k1 = units[active_indices].copy()
        active_h = np.full(len(active_indices), start_h)
        lengths = np.zeros(len(active_indices))
        steps = np.zeros(len(active_indices), dtype=int)

        while len(active_indices) > 0:
            h_now = active_h
            signed_h = (h_now * active_signs)[:, np.newaxis]
            k2 = self.field_at_points(active_points + 0.5 * signed_h * active_k1)[0]
            k3 = self.field_at_points(active_points + 0.5 * signed_h * k2)[0]
            k4 = self.field_at_points(active_points + signed_h * k3)[0]
            new_points = active_points + (signed_h / 6.0) * (
                active_k1 + 2 * k2 + 2 * k3 + k4
            )
            units_new, speeds_new, coords = self.field_at_points(new_points)

            keep = self.inside_ranges(coords) & (speeds_new > self.min_magnitude)
            new_lengths = lengths + h_now
            keep &= new_lengths <= budget + 1e-12
            dots = (active_k1 * units_new).sum(axis=1)
            turn = np.arccos(np.clip(dots, -1.0, 1.0))
            keep &= turn <= _FAST_MAX_TURN + 1e-12
            keep &= steps < self.max_steps
            if not keep.any():
                break

            kept = np.flatnonzero(keep)
            if use_buffer:
                global_kept = active_indices[kept]
                positions = counts[global_kept]
                path_buffer[global_kept, positions] = new_points[kept]
                magnitude_buffer[global_kept, positions] = speeds_new[kept]
                counts[global_kept] = positions + 1
            else:
                for local in kept:
                    index = active_indices[local]
                    paths[index].append(new_points[local])
                    magnitudes[index].append(speeds_new[local])

            ratio = np.empty_like(turn)
            positive_turn = turn > 1e-12
            np.divide(
                _FAST_TARGET_TURN,
                turn,
                out=ratio,
                where=positive_turn,
            )
            ratio[~positive_turn] = 2.0
            ratio = np.clip(ratio, 0.5, 2.0)
            raw_next_h = h_now * ratio
            next_h = np.clip(raw_next_h, _FAST_MIN_STEP, _FAST_MAX_STEP)
            steps_new = steps + 1
            remaining = budget - new_lengths
            next_h = np.minimum(next_h, remaining)
            advance = (
                keep
                & (raw_next_h > _FAST_MIN_STEP + 1e-12)
                & (remaining >= _FAST_MIN_STEP - 1e-12)
                & (steps_new < self.max_steps)
            )
            advance_indices = np.flatnonzero(advance)
            if len(advance_indices) == 0:
                break

            active_indices = active_indices[advance_indices]
            active_points = new_points[advance_indices]
            active_signs = active_signs[advance_indices]
            active_k1 = units_new[advance_indices]
            active_h = next_h[advance_indices]
            lengths = new_lengths[advance_indices]
            steps = steps_new[advance_indices]

        return collected()

    def _trace_rows(
        self,
        initial_points: np.ndarray,
        signs: np.ndarray,
    ) -> tuple[list[np.ndarray], list[np.ndarray]]:
        if (
            getattr(self, "_rust_enabled", False)
            and getattr(self, "_affine_mapping", None) is not None
        ):
            from phanimlib._engine.field_lines import trace_rows_rust

            return trace_rows_rust(self, initial_points, signs)
        if self.quality == "fast":
            return self._integrate_adaptive_batch(initial_points, signs)
        return self._integrate_batch(initial_points, signs, abs(self.step_size))

    def integrate(self, step: float) -> tuple[list[np.ndarray], list[np.ndarray]]:
        """Move all seeds along the field with one fixed step size."""
        n_seeds = len(self.seed_points)
        if n_seeds == 0:
            return [], []
        sign = 1.0 if step >= 0 else -1.0
        signs = np.full(n_seeds, sign)
        if (
            getattr(self, "_rust_enabled", False)
            and getattr(self, "_affine_mapping", None) is not None
        ):
            from phanimlib._engine.field_lines import trace_rows_rust

            return trace_rows_rust(
                self, self.seed_points, signs, step_abs_override=abs(step),
            )
        return self._integrate_batch(self.seed_points, signs, abs(step))

    def _trace_slot_paths(self) -> tuple[list[int], list[np.ndarray], list[np.ndarray]]:
        n_seeds = len(self.seed_points)
        if n_seeds == 0:
            return [], [], []
        if not self.bidirectional:
            traced, traced_values = self._trace_rows(
                self.seed_points, np.ones(n_seeds),
            )
            slots = [i for i, path in enumerate(traced) if len(path) > 0]
            return (
                slots,
                [traced[i] for i in slots],
                [traced_values[i] for i in slots],
            )

        initial_points = np.vstack([self.seed_points, self.seed_points])
        signs = np.concatenate([np.ones(n_seeds), -np.ones(n_seeds)])
        all_paths, all_magnitudes = self._trace_rows(initial_points, signs)
        forward_paths = all_paths[:n_seeds]
        forward_magnitudes = all_magnitudes[:n_seeds]
        back_paths = all_paths[n_seeds:]
        back_magnitudes = all_magnitudes[n_seeds:]
        slots, paths, magnitudes = [], [], []
        for i in range(n_seeds):
            forward = forward_paths[i]
            forward_values = forward_magnitudes[i]
            back = back_paths[i]
            back_values = back_magnitudes[i]
            # The seed point is the first point of both runs, so drop one copy
            path = np.vstack([back[::-1][:-1], forward]) if len(back) > 1 else forward
            values = np.concatenate([back_values[::-1][:-1], forward_values])
            if len(path) > 1:
                slots.append(i)
                paths.append(path)
                magnitudes.append(values)
        return slots, paths, magnitudes

    def line_paths(self) -> tuple[list[np.ndarray], list[np.ndarray]]:
        _, paths, magnitudes = self._trace_slot_paths()
        return paths, magnitudes

    def _update_field_scale(self) -> None:
        speeds = self.field_speeds(self.seed_points)
        max_speed = float(np.max(speeds)) if len(speeds) > 0 else 0.0
        self.min_magnitude = self.min_magnitude_ratio * max_speed
        if self._auto_magnitude_range:
            self.magnitude_range = (0.0, max_speed)

    def _drawing_signature(self) -> tuple:
        explicit_range = None
        if not self._auto_magnitude_range:
            explicit_range = (float(self.magnitude_range[0]), float(self.magnitude_range[1]))
        return (
            self.max_points_per_line,
            self.arrow_spacing,
            self.arrow_size,
            self.arrow_thickness,
            self.arrow_color,
            self.stroke_width,
            self.stroke_color,
            self.stroke_opacity,
            self.color_by_magnitude,
            self.color_map,
            self.taper_stroke_width,
            explicit_range,
            self.step_size,
            self.max_steps,
            self.max_length,
            self.min_magnitude_ratio,
            self.bidirectional,
        )

    def _get_values_to_rgbs(self):
        low, high = self.magnitude_range
        key = (float(low), float(high))
        if self._values_to_rgbs is not None and self._color_key == key:
            return self._values_to_rgbs
        if self._colormap_rgbs is None:
            self._colormap_rgbs = np.asarray(
                get_colormap_list(self.color_map), dtype=float,
            )
        rgbs = self._colormap_rgbs
        low, high = self.magnitude_range

        def values_to_rgbs(values):
            alphas = inverse_interpolate(low, high, np.asarray(values))
            alphas = np.clip(alphas, 0, 1)
            scaled_alphas = alphas * (len(rgbs) - 1)
            indices = scaled_alphas.astype(int)
            next_indices = np.clip(indices + 1, 0, len(rgbs) - 1)
            inter_alphas = scaled_alphas % 1
            inter_alphas = inter_alphas.repeat(3).reshape((len(indices), 3))
            return interpolate(rgbs[indices], rgbs[next_indices], inter_alphas)

        self._values_to_rgbs = values_to_rgbs
        self._color_key = key
        return values_to_rgbs

    def draw_lines(self) -> None:
        """Build the line slots, arrow pool and arrows from the current field."""
        self._update_field_scale()
        self.lines.clear()
        self.arrows.clear()
        self._buffers = {}
        self._colormap_rgbs = None
        self._color_key = None
        self._values_to_rgbs = None
        self.paths = []
        self.magnitudes = []
        self._arrow_visible = []

        n_seeds = len(self.seed_points)
        n_points = self._max_line_points
        self._line_visible = [False] * n_seeds
        self._line_width_len = [-1] * n_seeds

        ranges_index = np.arange(n_points, dtype=np.float32)
        subpath_ranges = np.empty((n_points, 2), dtype=np.float32)
        subpath_ranges[:, 0] = ranges_index
        subpath_ranges[:, 1] = (n_points - 1) - ranges_index

        for seed_point in self.seed_points:
            line = VMobject()
            line.data.resize(n_points)
            with line.data.being_written() as data:
                data["point"][:] = seed_point
                data["stroke_rgba"][:] = 0.0
                if self.taper_stroke_width:
                    data["stroke_width"][:, 0] = 0.0
                else:
                    data["stroke_width"][:, 0] = float(self.stroke_width)
                data["subpath_range"][:] = subpath_ranges
            line.refresh_bounding_box()
            line.refresh_unit_normal()
            self.lines.add(line)

        self._fixed_line_rgba = None
        if not self.color_by_magnitude:
            self._fixed_line_rgba = color_to_rgba(
                self.stroke_color, self.stroke_opacity,
            )

        self._arrow_template = None
        self._fixed_arrow_rgba = None
        if self.arrow_spacing is not None and self.arrow_spacing > 0:
            from phanimlib.mobject.geometry import Arrow

            template_color = self.arrow_color or self.stroke_color
            self._arrow_template = Arrow(
                np.zeros(3),
                RIGHT * self.arrow_size,
                buff=0,
                fill_color=template_color,
                thickness=self.arrow_thickness,
            )
            if not self.color_by_magnitude:
                self._fixed_arrow_rgba = color_to_rgba(template_color, 1.0)
            template_points = self._arrow_template.get_points()
            self._buffers["arrow_local_x"] = (
                template_points[:, 0] - 0.5 * self.arrow_size
            )
            self._buffers["arrow_local_y"] = template_points[:, 1].copy()

        slots, paths, magnitudes = self._trace_slot_paths()
        self.paths = paths
        self.magnitudes = magnitudes
        entries = list(zip(slots, paths, magnitudes))
        self._update_lines(entries)
        self._update_arrows(entries)
        self._drawing_signature_cache = self._drawing_signature()

    def refresh(self) -> "FieldLines":
        """Retrace the field and update the existing lines and arrows in place."""
        if self._drawing_signature() != self._drawing_signature_cache:
            self.draw_lines()
            return self
        self._update_field_scale()
        slots, paths, magnitudes = self._trace_slot_paths()
        self.paths = paths
        self.magnitudes = magnitudes
        entries = list(zip(slots, paths, magnitudes))
        self._update_lines(entries)
        self._update_arrows(entries)
        return self

    def decimate(
        self,
        path: np.ndarray,
        values: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Keep at most `max_points_per_line` points of a path."""
        limit = max(2, int(self.max_points_per_line))
        if len(path) <= limit:
            return path, values
        indices = np.linspace(0, len(path) - 1, limit).astype(int)
        return path[indices], values[indices]

    def _update_lines(self, entries: list) -> None:
        n_slots = len(self.lines.submobjects)
        if n_slots == 0:
            return
        n_points = self._max_line_points
        gradient = self.color_by_magnitude
        values_to_rgbs = None
        if gradient and entries:
            values_to_rgbs = self._get_values_to_rgbs()

        prepared = []
        value_parts = []
        for slot_index, path, values in entries:
            anchors, kept_values = self.decimate(path, values)
            real_len = max(1, 2 * len(anchors) - 1)
            resampled = None
            if gradient:
                if len(kept_values) > 1:
                    resampled = np.interp(
                        np.linspace(0.0, 1.0, real_len),
                        np.linspace(0.0, 1.0, len(kept_values)),
                        kept_values,
                    )
                else:
                    value = float(kept_values[0]) if len(kept_values) else 0.0
                    resampled = np.full(real_len, value)
                value_parts.append(resampled)
            prepared.append((slot_index, anchors, real_len, resampled))

        all_rgbs = None
        if gradient and prepared:
            all_rgbs = values_to_rgbs(np.concatenate(value_parts))

        active = set()
        offset = 0
        for slot_index, anchors, real_len, resampled in prepared:
            slot = self.lines[slot_index]
            active.add(slot_index)
            points = _smooth_path_points(anchors)
            was_visible = self._line_visible[slot_index]
            with slot.data.being_written() as data:
                point_rows = data["point"]
                if real_len >= n_points:
                    point_rows[:] = points[:n_points]
                else:
                    point_rows[:real_len] = points
                    point_rows[real_len:] = points[-1]
                if gradient:
                    rgba = data["stroke_rgba"]
                    rgba[:real_len, :3] = all_rgbs[offset:offset + real_len]
                    offset += real_len
                    rgba[:real_len, 3] = self.stroke_opacity
                    if real_len < n_points:
                        rgba[real_len:] = 0.0
                elif not was_visible:
                    data["stroke_rgba"][:] = self._fixed_line_rgba
                if self.taper_stroke_width:
                    if not was_visible or self._line_width_len[slot_index] != real_len:
                        widths = resize_with_interpolation(
                            np.array([0.0, self.stroke_width, 0.0]), real_len,
                        )
                        data["stroke_width"][:real_len, 0] = widths
                        if real_len < n_points:
                            data["stroke_width"][real_len:, 0] = 0.0
                        self._line_width_len[slot_index] = real_len
            slot.refresh_bounding_box()
            slot.refresh_unit_normal()
            self._line_visible[slot_index] = True

        for slot_index in range(n_slots):
            if slot_index in active or not self._line_visible[slot_index]:
                continue
            self._hide_line_slot(slot_index)

    def _hide_line_slot(self, slot_index: int) -> None:
        slot = self.lines[slot_index]
        with slot.data.being_written() as data:
            data["point"][:] = self.seed_points[slot_index]
            data["stroke_rgba"][:] = 0.0
            if self.taper_stroke_width:
                data["stroke_width"][:, 0] = 0.0
        slot.refresh_bounding_box()
        self._line_visible[slot_index] = False
        self._line_width_len[slot_index] = -1

    def _collect_arrows(self, entries: list):
        template = self._arrow_template
        spacing = self.arrow_spacing
        if template is None or spacing is None or spacing <= 0:
            return None, None, None, 0
        buffers = self._buffers
        centers = buffers.get("arrow_centers")
        directions_buf = buffers.get("arrow_directions")
        values_buf = buffers.get("arrow_values")
        capacity = 0 if centers is None else len(centers)
        count = 0
        for _, path, values in entries:
            if len(path) < 2:
                continue
            segments = np.linalg.norm(np.diff(path, axis=0), axis=1)
            arc = np.concatenate([[0.0], np.cumsum(segments)])
            total = arc[-1]
            if total < 1e-9:
                continue
            distances = np.arange(0.5 * spacing, total, spacing)
            if len(distances) == 0:
                continue
            indices = np.searchsorted(arc, distances)
            indices = np.clip(indices, 1, len(path) - 1)
            directions = path[indices] - path[indices - 1]
            norms = np.linalg.norm(directions, axis=1)
            good = norms >= 1e-9
            if not good.any():
                continue
            indices = indices[good]
            directions = directions[good] / norms[good, np.newaxis]
            count_here = len(indices)
            if count + count_here > capacity:
                new_capacity = max(count + count_here, 2 * capacity, 16)
                new_centers = np.empty((new_capacity, 3), dtype=float)
                new_directions = np.empty((new_capacity, 3), dtype=float)
                new_values = np.empty(new_capacity, dtype=float)
                if count > 0:
                    new_centers[:count] = centers[:count]
                    new_directions[:count] = directions_buf[:count]
                    new_values[:count] = values_buf[:count]
                centers = new_centers
                directions_buf = new_directions
                values_buf = new_values
                buffers["arrow_centers"] = centers
                buffers["arrow_directions"] = directions_buf
                buffers["arrow_values"] = values_buf
                capacity = new_capacity
            centers[count:count + count_here] = path[indices]
            directions_buf[count:count + count_here] = directions
            values_buf[count:count + count_here] = values[indices]
            count += count_here
        if count == 0:
            return None, None, None, 0
        return centers[:count], directions_buf[:count], values_buf[:count], count

    def _update_arrows(self, entries: list) -> None:
        if self._arrow_template is None:
            return
        centers, directions, values, count = self._collect_arrows(entries)
        pool = self.arrows
        pool_len = len(pool.submobjects)
        visibility = self._arrow_visible
        if len(visibility) > pool_len:
            del visibility[pool_len:]
        elif len(visibility) < pool_len:
            visibility.extend([False] * (pool_len - len(visibility)))

        if count > pool_len:
            new_arrows = [self._arrow_template.copy() for _ in range(count - pool_len)]
            pool.add(*new_arrows)
            visibility.extend([False] * len(new_arrows))
            pool_len = len(pool.submobjects)

        if count > 0:
            fills = None
            if self.color_by_magnitude:
                rgbs = self._get_values_to_rgbs()(values)
                fills = np.ones((count, 4), dtype=float)
                fills[:, :3] = rgbs
            local_x = self._buffers["arrow_local_x"]
            local_y = self._buffers["arrow_local_y"]
            sides = np.cross(np.array([0.0, 0.0, 1.0]), directions)
            side_norms = np.linalg.norm(sides, axis=1)
            bad_sides = side_norms < 1e-8
            if bad_sides.any():
                sides[bad_sides] = np.cross(RIGHT, directions[bad_sides])
                side_norms = np.linalg.norm(sides, axis=1)
            sides /= side_norms[:, np.newaxis]
            world = (
                centers[:, np.newaxis, :]
                + (local_x[np.newaxis, :, np.newaxis] * directions[:, np.newaxis, :])
                + (local_y[np.newaxis, :, np.newaxis] * sides[:, np.newaxis, :])
            )
            for i in range(count):
                arrow = pool[i]
                arrow.data["point"][:] = world[i]
                arrow.data.note_change()
                arrow.refresh_bounding_box()
                arrow_fill = fills[i] if fills is not None else self._fixed_arrow_rgba
                uniforms_array = arrow.uniforms.array
                uniforms_array["fill_rgba"][0] = arrow_fill
                uniforms_array["fill_rgba_end"][0] = arrow_fill
                arrow.uniforms.note_change()
                visibility[i] = True

        for i in range(count, pool_len):
            if not visibility[i]:
                continue
            arrow = pool[i]
            uniforms_array = arrow.uniforms.array
            uniforms_array["fill_rgba"][0, 3] = 0.0
            uniforms_array["fill_rgba_end"][0, 3] = 0.0
            arrow.uniforms.note_change()
            visibility[i] = False


class AnimatedStreamLines(VGroup):
    def __init__(
        self,
        stream_lines: StreamLines,
        lag_range: float = 4,
        rate_multiple: float = 1.0,
        line_anim_config: dict = dict(
            rate_func=linear,
            time_width=1.0,
        ),
        **kwargs
    ):
        super().__init__(**kwargs)
        self.stream_lines = stream_lines

        for line in stream_lines:
            line.anim = VShowPassingFlash(
                line,
                run_time=line.virtual_time / rate_multiple,
                **line_anim_config,
            )
            line.anim.begin()
            line.time = -lag_range * np.random.random()
            self.add(line.anim.mobject)

        self.add_updater(lambda m, dt: m.update(dt))

    def update(self, dt: float = 0) -> None:
        stream_lines = self.stream_lines
        for line in stream_lines:
            line.time += dt
            adjusted_time = max(line.time, 0) % line.anim.run_time
            line.anim.update(adjusted_time / line.anim.run_time)
