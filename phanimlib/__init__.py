try:
    from importlib.metadata import version, PackageNotFoundError
except ImportError:  # For Python <3.8 fallback
    from importlib_metadata import version, PackageNotFoundError  # type: ignore

try:
    __version__ = version("phanimgl")
except PackageNotFoundError:
    __version__ = "unknown"


from phanimlib.config import manim_config

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from phanimlib.typing import *

from phanimlib.constants import *

from phanimlib.window import *

from phanimlib.animation.animation import *
from phanimlib.animation.composition import *
from phanimlib.animation.creation import *
from phanimlib.animation.fading import *
from phanimlib.animation.growing import *
from phanimlib.animation.indication import *
from phanimlib.animation.movement import *
from phanimlib.animation.numbers import *
from phanimlib.animation.rotation import *
from phanimlib.animation.specialized import *
from phanimlib.animation.transform import *
from phanimlib.animation.transform_matching_parts import *
from phanimlib.animation.update import *

from phanimlib.camera.camera import *
from phanimlib.renderer.postprocess import *

from phanimlib.mobject.boolean_ops import *
from phanimlib.mobject.changing import *
from phanimlib.mobject.coordinate_systems import *
from phanimlib.mobject.fractals import *
from phanimlib.mobject.frame import *
from phanimlib.mobject.functions import *
from phanimlib.mobject.geometry import *
from phanimlib.mobject.implicit_surface import *
from phanimlib.mobject.interactive import *
from phanimlib.mobject.matrix import *
from phanimlib.mobject.mobject import *
from phanimlib.mobject.mobject_update_utils import *
from phanimlib.mobject.number_line import *
from phanimlib.mobject.numbers import *
from phanimlib.mobject.probability import *
from phanimlib.mobject.shape_matchers import *
from phanimlib.mobject.style import *
from phanimlib.mobject.svg.brace import *
from phanimlib.mobject.svg.drawings import *
from phanimlib.mobject.svg.string_mobject import *
from phanimlib.mobject.svg.svg_mobject import *
from phanimlib.mobject.svg.special_tex import *
from phanimlib.mobject.svg.tex_mobject import *
from phanimlib.mobject.svg.typst_mobject import *
from phanimlib.mobject.svg.text_mobject import *
from phanimlib.mobject.three_dimensions import *
from phanimlib.mobject.types.dot_cloud import *
from phanimlib.mobject.types.image_mobject import *
from phanimlib.mobject.types.point_cloud_mobject import *
from phanimlib.mobject.types.surface import *
from phanimlib.mobject.types.video_mobject import *
from phanimlib.mobject.types.vectorized_mobject import *
from phanimlib.mobject.value_tracker import *
from phanimlib.mobject.vector_field import *

from phanimlib.scene.interactive_scene import *
from phanimlib.scene.scene import *
from phanimlib.scene.zone import *

from phanimlib.renderer.shader_source import get_colormap_code
from phanimlib.renderer.uniform_block import *

from phanimlib.utils.bezier import *
from phanimlib.utils.cache import *
from phanimlib.utils.color import *
from phanimlib.utils.dict_ops import *
from phanimlib.utils.debug import *
from phanimlib.utils.directories import *
from phanimlib.utils.file_ops import *
from phanimlib.utils.images import *
from phanimlib.utils.iterables import *
from phanimlib.utils.paths import *
from phanimlib.utils.rate_functions import *
from phanimlib.utils.simple_functions import *
from phanimlib.utils.sounds import *
from phanimlib.utils.space_ops import *
from phanimlib.utils.svg_export import *
from phanimlib.utils.tex import *
