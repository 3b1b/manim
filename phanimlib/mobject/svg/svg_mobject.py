from __future__ import annotations

import re
from xml.etree import ElementTree as ET

import numpy as np
import svgelements as se
import io
from pathlib import Path

from phanimlib.constants import RIGHT
from phanimlib.constants import TAU
from phanimlib.logger import log
from phanimlib.mobject.geometry import Circle
from phanimlib.mobject.geometry import Line
from phanimlib.mobject.geometry import Polygon
from phanimlib.mobject.geometry import Polyline
from phanimlib.mobject.geometry import Rectangle
from phanimlib.mobject.geometry import RoundedRectangle
from phanimlib.mobject.types.vectorized_mobject import VMobject
from phanimlib.utils.bezier import get_quadratic_approximation_of_cubic
from phanimlib.utils.bezier import quadratic_bezier_points_for_arc
from phanimlib.utils.images import get_full_vector_image_path
from phanimlib.utils.iterables import hash_obj
from phanimlib.utils.space_ops import rotation_about_z

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from phanimlib.typing import ManimColor, Vect3Array


# A stroke_width of 100 spans one unit of a default scale frame, see
# STROKE_WIDTH_CONVERSION in shaders/stroke.wgsl
STROKE_WIDTHS_PER_UNIT: float = 100.0

SVG_HASH_TO_MOB_MAP: dict[int, list[VMobject]] = {}
PATH_TO_POINTS: dict[str, Vect3Array] = {}
RAW_PATH_TO_POINTS: dict[str, Vect3Array] = {}

_PATH_TOKEN_RE = re.compile(
    r"([MmZzLlHhVvCcSsQqTtAa])|([+-]?(?:\d*\.\d+|\d+\.?)(?:[eE][+-]?\d+)?)"
)
_POINT_TOLERANCE = 1e-8


def _points_equal(p0: np.ndarray, p1: np.ndarray) -> bool:
    return bool(np.all(np.abs(p1 - p0) < _POINT_TOLERANCE))


def _xy_equal(start: np.ndarray, end: np.ndarray) -> bool:
    return (
        abs(float(start[0]) - float(end[0])) < _POINT_TOLERANCE
        and abs(float(start[1]) - float(end[1])) < _POINT_TOLERANCE
    )


def _line_points(start: np.ndarray, end: np.ndarray) -> np.ndarray | None:
    if _xy_equal(start, end):
        return None
    return np.array([(start + end) / 2, end])


def _svg_path_to_points(path_d: str) -> np.ndarray | None:
    """Convert common SVG path commands to VMobject points in one pass.

    This mirrors ``VMobjectFromSVGPath.handle_commands`` for paths without arcs.
    All cubic curves in the path are approximated together, which keeps glyph
    import from spending most of its time in per-curve NumPy calls. Returns
    ``None`` for paths this fast reader does not cover, so the caller can use
    svgelements.
    """
    tokens = []
    position = 0
    for match in _PATH_TOKEN_RE.finditer(path_d):
        if path_d[position:match.start()].strip(" ,\t\r\n"):
            return None
        command = match.group(1)
        if command is not None:
            if command in "Aa":
                return None
            tokens.append(command)
        else:
            tokens.append(float(match.group(2)))
        position = match.end()
    if path_d[position:].strip(" ,\t\r\n") or not tokens:
        return None

    chunks: list[np.ndarray | None] = []
    cubics: list[tuple[int, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    current = None
    subpath_start = None
    previous_quadratic_control = None
    previous_cubic_control = None
    command = None
    first_moveto = False
    index = 0
    count = len(tokens)

    def coordinates(amount: int) -> list[float] | None:
        nonlocal index
        if index + amount > count:
            return None
        values = tokens[index:index + amount]
        if any(isinstance(value, str) for value in values):
            return None
        index += amount
        return values

    while index < count:
        token = tokens[index]
        if isinstance(token, str):
            command = token
            index += 1
            if command in "Zz":
                if current is None or subpath_start is None:
                    return None
                line = _line_points(current, subpath_start)
                if line is not None:
                    chunks.append(line)
                    current = subpath_start
                previous_quadratic_control = None
                previous_cubic_control = None
                command = None
                continue
            first_moveto = command in "Mm"
        elif command is None:
            return None

        if command in "Zz":
            continue

        if command in "Mm" and first_moveto:
            values = coordinates(2)
            if values is None:
                return None
            x, y = values
            if command == "m" and current is not None:
                x += current[0]
                y += current[1]
            point = np.array([x, y, 0.0])
            if chunks:
                chunks.append(np.vstack([current, point]))
            else:
                chunks.append(point.reshape(1, 3))
            current = point
            subpath_start = point
            first_moveto = False
            command = "l" if command == "m" else "L"
            previous_quadratic_control = None
            previous_cubic_control = None
            continue

        if command in "LlTtMm":
            values = coordinates(2)
            if values is None:
                return None
            x, y = values
            if command in "lm":
                x += current[0]
                y += current[1]
            point = np.array([x, y, 0.0])
            line = _line_points(current, point)
            if line is not None:
                chunks.append(line)
            current = point
            previous_quadratic_control = None
            previous_cubic_control = None
            continue

        if command in "HhVv":
            values = coordinates(1)
            if values is None:
                return None
            value = values[0]
            if command in "hv":
                value += current[0] if command == "h" else current[1]
            point = current.copy()
            if command in "Hh":
                point[0] = value
            else:
                point[1] = value
            line = _line_points(current, point)
            if line is not None:
                chunks.append(line)
            current = point
            previous_quadratic_control = None
            previous_cubic_control = None
            continue

        if command in "QqTt":
            if command in "Qq":
                values = coordinates(4)
                if values is None:
                    return None
                cx, cy, x, y = values
                if command == "q":
                    cx += current[0]
                    cy += current[1]
                    x += current[0]
                    y += current[1]
                control = np.array([cx, cy, 0.0])
            else:
                values = coordinates(2)
                if values is None:
                    return None
                x, y = values
                if command == "t":
                    x += current[0]
                    y += current[1]
                if previous_quadratic_control is None:
                    control = current.copy()
                else:
                    control = 2 * current - previous_quadratic_control
            end = np.array([x, y, 0.0])
            if not _xy_equal(current, end):
                if _xy_equal(control, current):
                    control = (control + end) / 2
                chunks.append(np.vstack([control, end]))
            current = end
            previous_quadratic_control = control
            previous_cubic_control = None
            continue

        if command in "CcSs":
            if command in "Cc":
                values = coordinates(6)
                if values is None:
                    return None
                c1x, c1y, c2x, c2y, x, y = values
                if command == "c":
                    c1x += current[0]
                    c1y += current[1]
                    c2x += current[0]
                    c2y += current[1]
                    x += current[0]
                    y += current[1]
                control1 = np.array([c1x, c1y, 0.0])
            else:
                values = coordinates(4)
                if values is None:
                    return None
                c2x, c2y, x, y = values
                if command == "s":
                    c2x += current[0]
                    c2y += current[1]
                    x += current[0]
                    y += current[1]
                if previous_cubic_control is None:
                    control1 = current.copy()
                else:
                    control1 = 2 * current - previous_cubic_control
            control2 = np.array([c2x, c2y, 0.0])
            end = np.array([x, y, 0.0])
            chunk_index = len(chunks)
            chunks.append(None)
            cubics.append((chunk_index, current.copy(), control1, control2, end))
            current = end
            previous_cubic_control = control2
            previous_quadratic_control = None
            continue

        return None

    if cubics:
        starts = np.array([item[1] for item in cubics])
        handles1 = np.array([item[2] for item in cubics])
        handles2 = np.array([item[3] for item in cubics])
        ends = np.array([item[4] for item in cubics])
        approximations = get_quadratic_approximation_of_cubic(
            starts, handles1, handles2, ends
        )
        for number, (chunk_index, start, _, _, end) in enumerate(cubics):
            approximation = approximations[5 * number:5 * number + 5]
            start_point, handle1, middle, handle2, end_point = approximation
            if _xy_equal(handle2, end_point):
                handle2 = (middle + end_point) / 2
            if _xy_equal(handle1, start_point):
                handle1 = (start_point + middle) / 2
            chunks[chunk_index] = np.vstack([handle1, middle, handle2, end_point])

    if not chunks:
        return None
    points = np.vstack(chunks)
    # A trailing move command adds two points that mark a new path; the
    # original reader removes them again, as they have no geometry after them.
    if len(points) >= 3 and _points_equal(points[-3], points[-2]):
        points = points[:-2]
    return points


def _raw_svg_path_points(raw_d: str) -> Vect3Array | None:
    points = RAW_PATH_TO_POINTS.get(raw_d)
    if points is None:
        points = _svg_path_to_points(raw_d)
        if points is None:
            raw_path = se.Path(d=raw_d)
            raw_mob = VMobjectFromSVGPath(raw_path)
            points = raw_mob.get_points().copy()
        RAW_PATH_TO_POINTS[raw_d] = points
    return points


def get_svg_content_height(svg_string: str) -> float:
    # Strip root attributes to match SVGMobject.modify_xml_tree,
    # which avoids viewBox unit conversions (e.g. pt to px for dvisvgm)
    root = ET.fromstring(svg_string)
    view_box = root.get("viewBox") or root.get("viewbox")
    root.attrib.clear()
    data_stream = io.BytesIO()
    ET.ElementTree(root).write(data_stream)
    data_stream.seek(0)
    svg = se.SVG.parse(data_stream)
    bbox = svg.bbox()
    if bbox is None:
        # Some dvisvgm versions express glyph geometry through SVG references that
        # svgelements does not include in bbox(). Its viewBox still gives the same
        # coordinate-space height needed for text-size calibration.
        if view_box:
            try:
                _, _, _, height = map(float, view_box.replace(",", " ").split())
            except ValueError:
                height = 0.0
            if np.isfinite(height) and height > 0:
                return height
        raise ValueError("SVG has no measurable content or usable viewBox")
    return bbox[3] - bbox[1]


def _convert_point_to_3d(x: float, y: float) -> np.ndarray:
    return np.array([x, y, 0.0])


class SVGMobject(VMobject):
    file_name: str = ""
    height: float | None = 2.0
    width: float | None = None
    # When true, cache path points before SVG transforms so repeated glyphs and
    # paths can share them across different SVGs. Typst glyphs benefit most.
    cache_raw_svg_paths: bool = False

    def __init__(
        self,
        file_name: str = "",
        svg_string: str = "",
        should_center: bool = True,
        height: float | None = None,
        width: float | None = None,
        # Style that overrides the original svg
        color: ManimColor = None,
        fill_color: ManimColor = None,
        fill_opacity: float | None = None,
        stroke_width: float | None = None,
        stroke_color: ManimColor = None,
        stroke_opacity: float | None = None,
        # Style that fills only when not specified
        # If None, regarded as default values from svg standard
        svg_default: dict = dict(
            color=None,
            opacity=None,
            fill_color=None,
            fill_opacity=None,
            stroke_width=None,
            stroke_color=None,
            stroke_opacity=None,
        ),
        path_string_config: dict = dict(),
        **kwargs
    ):
        if svg_string != "":
            self.svg_string = svg_string
        elif file_name != "":
            self.svg_string = self.file_name_to_svg_string(file_name)
        elif self.file_name != "":
            self.svg_string = self.file_name_to_svg_string(self.file_name)
        else:
            raise Exception("Must specify either a file_name or svg_string SVGMobject")

        self.svg_default = dict(svg_default)
        self.path_string_config = dict(path_string_config)

        super().__init__(**kwargs)
        self.init_svg_mobject()
        self.ensure_positive_orientation()

        # Initialize position
        height = height or self.height
        width = width or self.width

        initial_height = self.get_height()

        if should_center:
            self.center()
        if height is not None:
            self.set_height(height)
        if width is not None:
            self.set_width(width)

        # Widths read from the file are in the svg's own user units, while the geometry
        # above has just been resized to the requested height or width. Converting them
        # keeps a stroke the thickness it looks in the file, whatever units that file
        # happens to be drawn in.
        if initial_height > 0:
            units_per_user_unit = self.get_height() / initial_height
            self.scale_stroke_widths(STROKE_WIDTHS_PER_UNIT * units_per_user_unit)

        # Rather than passing style into super().__init__
        # do it after svg has been taken in. Left until last so that a width asked for
        # here is the width drawn, rather than something the resizing above has scaled.
        self.set_style(
            fill_color=color or fill_color,
            fill_opacity=fill_opacity,
            stroke_color=color or stroke_color,
            stroke_width=stroke_width,
            stroke_opacity=stroke_opacity,
        )

    def scale_stroke_widths(self, factor: float) -> None:
        if factor == 1:
            return
        for mob in self.get_family():
            # The group holding the shapes carries no points of its own, so no widths either
            if len(mob.data) == 0:
                continue
            mob.set_stroke(width=factor * mob.get_stroke_widths(), recurse=False)

    def init_svg_mobject(self) -> None:
        hash_val = hash_obj(self.hash_seed)
        if hash_val in SVG_HASH_TO_MOB_MAP:
            submobs = [sm.copy() for sm in SVG_HASH_TO_MOB_MAP[hash_val]]
        else:
            submobs = self.mobjects_from_svg_string(self.svg_string)
            SVG_HASH_TO_MOB_MAP[hash_val] = [sm.copy() for sm in submobs]

        self.add(*submobs)
        self.flip(RIGHT)  # Flip y

    @property
    def hash_seed(self) -> tuple:
        # Returns data which can uniquely represent the result of `init_points`.
        # The hashed value of it is stored as a key in `SVG_HASH_TO_MOB_MAP`.
        return (
            self.__class__.__name__,
            self.svg_default,
            self.path_string_config,
            self.svg_string
        )

    def mobjects_from_svg_string(self, svg_string: str) -> list[VMobject]:
        element_tree = ET.ElementTree(ET.fromstring(svg_string))
        new_tree = self.modify_xml_tree(element_tree)

        # New svg based on tree contents
        data_stream = io.BytesIO()
        new_tree.write(data_stream)
        data_stream.seek(0)
        svg = se.SVG.parse(data_stream)
        data_stream.close()

        return self.mobjects_from_svg(svg)

    def file_name_to_svg_string(self, file_name: str) -> str:
        return Path(get_full_vector_image_path(file_name)).read_text()

    def modify_xml_tree(self, element_tree: ET.ElementTree) -> ET.ElementTree:
        config_style_attrs = self.generate_config_style_dict()
        style_keys = (
            "fill",
            "fill-opacity",
            "stroke",
            "stroke-opacity",
            "stroke-width",
            "style"
        )
        root = element_tree.getroot()
        style_attrs = {
            k: v
            for k, v in root.attrib.items()
            if k in style_keys
        }

        # Ignore other attributes in case that svgelements cannot parse them
        SVG_XMLNS = "{http://www.w3.org/2000/svg}"
        new_root = ET.Element("svg")
        config_style_node = ET.SubElement(new_root, f"{SVG_XMLNS}g", config_style_attrs)
        root_style_node = ET.SubElement(config_style_node, f"{SVG_XMLNS}g", style_attrs)
        root_style_node.extend(root)
        return ET.ElementTree(new_root)

    def generate_config_style_dict(self) -> dict[str, str]:
        keys_converting_dict = {
            "fill": ("color", "fill_color"),
            "fill-opacity": ("opacity", "fill_opacity"),
            "stroke": ("color", "stroke_color"),
            "stroke-opacity": ("opacity", "stroke_opacity"),
            "stroke-width": ("stroke_width",)
        }
        svg_default_dict = self.svg_default
        result = {}
        for svg_key, style_keys in keys_converting_dict.items():
            for style_key in style_keys:
                if svg_default_dict[style_key] is None:
                    continue
                result[svg_key] = str(svg_default_dict[style_key])
        return result

    def mobjects_from_svg(self, svg: se.SVG) -> list[VMobject]:
        result = []
        for shape in svg.elements():
            if isinstance(shape, (se.Group, se.Use)):
                continue
            elif isinstance(shape, se.Path):
                mob = self.path_to_mobject(shape, svg)
            elif isinstance(shape, se.SimpleLine):
                mob = self.line_to_mobject(shape)
            elif isinstance(shape, se.Rect):
                mob = self.rect_to_mobject(shape)
            elif isinstance(shape, (se.Circle, se.Ellipse)):
                mob = self.ellipse_to_mobject(shape)
            elif isinstance(shape, se.Polygon):
                mob = self.polygon_to_mobject(shape)
            elif isinstance(shape, se.Polyline):
                mob = self.polyline_to_mobject(shape)
            # elif isinstance(shape, se.Text):
            #     mob = self.text_to_mobject(shape)
            elif type(shape) == se.SVGElement:
                continue
            else:
                log.warning("Unsupported element type: %s", type(shape))
                continue
            if not mob.has_points():
                continue
            if isinstance(shape, se.GraphicObject):
                self.apply_style_to_mobject(mob, shape)
            if isinstance(shape, se.Transformable) and shape.apply:
                self.handle_transform(mob, shape.transform)
            result.append(mob)
        return result

    @staticmethod
    def handle_transform(mob: VMobject, matrix: se.Matrix) -> VMobject:
        mat = np.array([
            [matrix.a, matrix.c],
            [matrix.b, matrix.d]
        ])
        vec = np.array([matrix.e, matrix.f, 0.0])
        mob.apply_matrix(mat)
        mob.shift(vec)
        return mob

    @staticmethod
    def apply_style_to_mobject(
        mob: VMobject,
        shape: se.GraphicObject
    ) -> VMobject:
        # svgelements hands back a stroke width of 1.0 even for a shape painted with
        # `stroke: none`, so the width is only taken when a stroke color came with it.
        # Otherwise it is zeroed, which is what an unstroked shape should draw as.
        has_stroke = shape.stroke is not None and shape.stroke.hexrgb is not None
        mob.set_style(
            stroke_width=shape.stroke_width if has_stroke else 0.0,
            stroke_color=shape.stroke.hexrgb if has_stroke else None,
            stroke_opacity=shape.stroke.opacity if has_stroke else None,
            fill_color=shape.fill.hexrgb,
            fill_opacity=shape.fill.opacity
        )
        return mob

    def path_to_mobject(self, path: se.Path, svg: se.SVG) -> VMobjectFromSVGPath:
        if path.id in svg.objects:
            # If this path reuses a referenced definition (<use>), build the mobject from
            # the original geometry.
            # We apply the transform ourselves so we (1) keep the full precision of the 
            # reference and (2) only store one entry in PATH_TO_POINTS.
            ref_path = svg.objects[path.id]
            mob = VMobjectFromSVGPath(ref_path, **self.path_string_config)
            if 'transform' in path.values:
                matrix = se.Matrix(path.values['transform'])
                rotation = np.array([[matrix.a, matrix.b],
                                     [matrix.c, matrix.d]])
                translation = np.array([[matrix.e, matrix.f]])
                mob.apply_points_function(
                    lambda points: np.concatenate([points[:, :2] @ rotation + translation,
                                                   points[:, [2]]],
                                                  axis=1),
                    about_point=None,
                    about_edge=None,
                    works_on_bounding_box=False)
            return mob
        else:
            return VMobjectFromSVGPath(
                path,
                use_raw_points_cache=self.cache_raw_svg_paths,
                **self.path_string_config,
            )

    def line_to_mobject(self, line: se.SimpleLine) -> Line:
        return Line(
            start=_convert_point_to_3d(line.x1, line.y1),
            end=_convert_point_to_3d(line.x2, line.y2)
        )

    def rect_to_mobject(self, rect: se.Rect) -> Rectangle:
        if rect.rx == 0 or rect.ry == 0:
            mob = Rectangle(
                width=rect.width,
                height=rect.height,
            )
        else:
            mob = RoundedRectangle(
                width=rect.width,
                height=rect.height * rect.rx / rect.ry,
                corner_radius=rect.rx
            )
            mob.stretch_to_fit_height(rect.height)
        mob.shift(_convert_point_to_3d(
            rect.x + rect.width / 2,
            rect.y + rect.height / 2
        ))
        return mob

    def ellipse_to_mobject(self, ellipse: se.Circle | se.Ellipse) -> Circle:
        mob = Circle(radius=ellipse.rx)
        mob.stretch_to_fit_height(2 * ellipse.ry)
        mob.shift(_convert_point_to_3d(
            ellipse.cx, ellipse.cy
        ))
        return mob

    def polygon_to_mobject(self, polygon: se.Polygon) -> Polygon:
        points = [
            _convert_point_to_3d(*point)
            for point in polygon
        ]
        return Polygon(*points)

    def polyline_to_mobject(self, polyline: se.Polyline) -> Polyline:
        points = [
            _convert_point_to_3d(*point)
            for point in polyline
        ]
        return Polyline(*points)

    def text_to_mobject(self, text: se.Text):
        pass


class VMobjectFromSVGPath(VMobject):
    def __init__(
        self,
        path_obj: se.Path,
        use_raw_points_cache: bool = False,
        **kwargs
    ):
        # caches (transform.inverse(), rot, shift)
        self.transform_cache: tuple[se.Matrix, np.ndarray, np.ndarray] | None = None
        self.use_raw_points_cache = use_raw_points_cache

        self.path_obj = path_obj
        super().__init__(**kwargs)

    def _init_raw_cached_points(self) -> bool:
        attributes = self.path_obj.values.get("attributes", {})
        raw_d = attributes.get("d")
        if not raw_d:
            return False
        points = _raw_svg_path_points(raw_d)
        points = points.copy()
        transform_string = self.path_obj.values.get("transform")
        if transform_string:
            matrix = se.Matrix(transform_string)
            rotation = np.array([[matrix.a, matrix.b], [matrix.c, matrix.d]])
            translation = np.array([matrix.e, matrix.f])
            points[:, :2] = points[:, :2] @ rotation + translation
        self.set_points(points)
        return True

    def init_points(self) -> None:
        # After a given svg_path has been converted into points, the result
        # will be saved so that future calls for the same pathdon't need to
        # retrace the same computation.
        if self.use_raw_points_cache and self._init_raw_cached_points():
            return
        path_string = self.path_obj.d()
        if path_string not in PATH_TO_POINTS:
            self.handle_commands()
            # Save for future use
            PATH_TO_POINTS[path_string] = self.get_points().copy()
        else:
            points = PATH_TO_POINTS[path_string]
            self.set_points(points)

    def handle_commands(self) -> None:
        segment_class_to_func_map = {
            se.Move: (self.start_new_path, ("end",)),
            se.Close: (self.close_path, ()),
            se.Line: (lambda p: self.add_line_to(p, allow_null_line=False), ("end",)),
            se.QuadraticBezier: (lambda c, e: self.add_quadratic_bezier_curve_to(c, e, allow_null_curve=False), ("control", "end")),
            se.CubicBezier: (self.add_cubic_bezier_curve_to, ("control1", "control2", "end"))
        }
        for segment in self.path_obj:
            segment_class = segment.__class__
            if segment_class is se.Arc:
                self.handle_arc(segment)
            else:
                func, attr_names = segment_class_to_func_map[segment_class]
                points = [
                    _convert_point_to_3d(*segment.__getattribute__(attr_name))
                    for attr_name in attr_names
                ]
                func(*points)

        # Get rid of the side effect of trailing "Z M" commands.
        if self.has_new_path_started():
            self.resize_points(self.get_num_points() - 2)

    def handle_arc(self, arc: se.Arc) -> None:
        if self.transform_cache is not None:
            transform, rot, shift = self.transform_cache
        else:
            # The transform obtained in this way considers the combined effect
            # of all parent group transforms in the SVG.
            # Therefore, the arc can be transformed inversely using this transform
            # to correctly compute the arc path before transforming it back.
            transform = se.Matrix(self.path_obj.values.get('transform', ''))
            rot = np.array([
                [transform.a, transform.c],
                [transform.b, transform.d]
            ])
            shift = np.array([transform.e, transform.f, 0])
            transform.inverse()
            self.transform_cache = (transform, rot, shift)

        # Apply inverse transformation to the arc so that its path can be correctly computed
        arc *= transform

        # The value of n_components is chosen based on the implementation of VMobject.arc_to
        n_components = int(np.ceil(8 * abs(arc.sweep) / TAU))

        # Obtain the required angular segments on the unit circle
        arc_points = quadratic_bezier_points_for_arc(arc.sweep, n_components)
        arc_points @= np.array(rotation_about_z(arc.get_start_t())).T

        # Transform to an ellipse, considering rotation and translating the ellipse center
        arc_points[:, 0] *= arc.rx
        arc_points[:, 1] *= arc.ry
        arc_points @= np.array(rotation_about_z(arc.get_rotation().as_radians)).T
        arc_points += [*arc.center, 0]

        # Transform back
        arc_points[:, :2] @= rot.T
        arc_points += shift

        self.append_points(arc_points[1:])
