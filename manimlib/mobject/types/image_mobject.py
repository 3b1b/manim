from __future__ import annotations

import numpy as np
from PIL import Image

from manimlib.constants import DL, DR, FRAME_HEIGHT, FRAME_WIDTH, UL, UR
from manimlib.mobject.mobject import Mobject
from manimlib.renderer.texture import ImageFile
from manimlib.utils.bezier import inverse_interpolate
from manimlib.utils.images import get_full_raster_image_path
from manimlib.utils.iterables import listify
from manimlib.utils.iterables import resize_with_interpolation

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Sequence, Tuple
    from manimlib.renderer.texture import TextureSource
    from manimlib.typing import Vect3


class ImageMobject(Mobject):
    shader_file: str = "image.wgsl"
    data_dtype: np.dtype = np.dtype([
        ('point', np.float32, (3,)),
        ('im_coords', np.float32, (2,)),
        ('opacity', np.float32, (1,)),
    ])
    # The four corners are expanded into the two triangles covering them by the vertex
    # shader, six of the vertices drawn doing that and the rest collapsing
    verts_per_record: int = 6

    def __init__(
        self,
        filename: str,
        height: float = 4.0,
        **kwargs
    ):
        self.height = height
        super().__init__(textures={"Texture": self.init_texture(filename)}, **kwargs)

    def init_texture(self, filename: str) -> TextureSource:
        """
        Where the pixels drawn over the four corners come from, which for an image is the
        file itself. Overridden by anything drawing the same quad from somewhere else, a
        frame of a video say, see VideoMobject.
        """
        self.image_path = get_full_raster_image_path(filename)
        self.image = Image.open(self.image_path)
        return ImageFile(self.image_path)

    def init_data(self) -> None:
        super().init_data(length=4)
        self.data["point"] = [UL, DL, UR, DR]
        self.data["im_coords"] = [(0, 0), (0, 1), (1, 0), (1, 1)]
        self.data["opacity"] = self.opacity

    def get_source_size(self) -> Tuple[int, int]:
        """The pixel size of what is drawn, which is what fixes the aspect ratio"""
        return self.image.size

    def init_points(self) -> None:
        width, height = self.get_source_size()
        self.set_width(2 * width / height, stretch=True)
        self.set_height(self.height)

    def set_opacity(self, opacity: float, recurse: bool = True):
        with self.data.being_written() as data:
            data["opacity"][:, 0] = resize_with_interpolation(
                np.array(listify(opacity)),
                self.get_num_points()
            )
        return self

    def set_color(self, color, opacity=None, recurse=None):
        return self

    def point_to_rgb(self, point: Vect3) -> Vect3:
        x0, y0 = self.get_corner(UL)[:2]
        x1, y1 = self.get_corner(DR)[:2]
        x_alpha = inverse_interpolate(x0, x1, point[0])
        y_alpha = inverse_interpolate(y0, y1, point[1])
        if not (0 <= x_alpha <= 1) and (0 <= y_alpha <= 1):
            # TODO, raise smarter exception
            raise Exception("Cannot sample color from outside an image")

        pw, ph = self.image.size
        rgb = self.image.getpixel((
            int((pw - 1) * x_alpha),
            int((ph - 1) * y_alpha),
        ))[:3]
        return np.array(rgb) / 255


class Skybox(ImageMobject):
    """A 360-degree equirectangular image background that follows camera orientation."""

    shader_file: str = "skybox.wgsl"

    def __init__(self, filename: str, **kwargs):
        kwargs.setdefault("is_fixed_in_frame", True)
        kwargs.setdefault("z_index", -1000)
        super().__init__(filename, height=FRAME_HEIGHT, **kwargs)

    def init_points(self) -> None:
        # Stretch a quad across the whole frame. The image aspect ratio must not crop the
        # panorama; the shader computes its texture coordinates from camera view rays.
        self.data["point"] = [
            [-FRAME_WIDTH / 2, FRAME_HEIGHT / 2, 0],
            [-FRAME_WIDTH / 2, -FRAME_HEIGHT / 2, 0],
            [FRAME_WIDTH / 2, FRAME_HEIGHT / 2, 0],
            [FRAME_WIDTH / 2, -FRAME_HEIGHT / 2, 0],
        ]
        self.data["im_coords"] = [(0, 0), (0, 1), (1, 0), (1, 1)]
        self.data["opacity"] = 1.0


class ProceduralSkybox(Skybox):
    """A camera-oriented skybox drawn by a caller-provided WGSL function.

    ``shader_code`` must define ``procedural_skybox_color(direction, time, params)``
    returning ``vec4f``. The function can include helper functions and receives a
    normalized world-space view direction, scene time, and the four ``params`` values.
    """

    shader_file: str = "procedural_skybox.wgsl"

    def __init__(
        self,
        shader_code: str,
        params=(0.0, 0.0, 0.0, 0.0),
        **kwargs,
    ):
        values = np.asarray(params, dtype=float)
        if values.shape != (4,):
            raise ValueError("ProceduralSkybox params must contain exactly four values")
        kwargs.setdefault("is_fixed_in_frame", True)
        kwargs.setdefault("z_index", -1000)
        # Skip ImageMobject's required filename/texture setup. The inherited quad
        # data and camera-facing geometry are still exactly what the skybox shader needs.
        Mobject.__init__(self, **kwargs)
        self.set_uniform(recurse=False, style_params=values)
        self.replace_shader_code(
            "///// INSERT PROCEDURAL SKYBOX FUNCTIONS HERE /////",
            shader_code.strip(),
        )


class SpaceSkybox(ProceduralSkybox):
    """A shader-generated outer-space skybox with stars and a colored nebula."""

    def __init__(
        self,
        star_density: float = 1.0,
        nebula_strength: float = 0.8,
        twinkle: float = 0.2,
        **kwargs,
    ):
        shader_code = r"""
fn hash_2d(p: vec2f) -> f32 {
    return fract(sin(dot(p, vec2f(127.1, 311.7))) * 43758.5453);
}

fn noise_2d(point: vec2f) -> f32 {
    let cell = floor(point);
    let local = fract(point);
    let t = local;
    let smooth_local = t * t * t * (t * (t * 6.0 - 15.0) + 10.0);

    let c00 = hash_2d(cell + vec2f(0.0, 0.0));
    let c10 = hash_2d(cell + vec2f(1.0, 0.0));
    let c01 = hash_2d(cell + vec2f(0.0, 1.0));
    let c11 = hash_2d(cell + vec2f(1.0, 1.0));

    let low = mix(c00, c10, smooth_local.x);
    let high = mix(c01, c11, smooth_local.x);
    return mix(low, high, smooth_local.y);
}

fn direction_to_uv(direction: vec3f) -> vec2f {
    let theta = atan2(direction.x, direction.z);
    let phi = acos(clamp(direction.y, -1.0, 1.0));
    return vec2f(
        theta / (2.0 * 3.14159265) + 0.5,
        phi / 3.14159265
    );
}

fn nebula_noise(direction: vec3f) -> f32 {
    let uv = direction_to_uv(direction);
    let point = uv * 5.0;
    return noise_2d(point);
}

fn star_layer(direction: vec3f, scale: f32, radius: f32) -> f32 {
    let uv = direction_to_uv(direction);
    let point = uv * scale;
    let cell = floor(point);
    let local = fract(point);

    let random_point = vec2f(
        hash_2d(cell + vec2f(17.0, 3.0)),
        hash_2d(cell + vec2f(5.0, 29.0))
    );

    let distance_to_star = length(local - random_point);
    let brightness = hash_2d(cell + vec2f(41.0, 19.0));

    return (1.0 - smoothstep(radius * 0.18, radius, distance_to_star))
        * smoothstep(0.73, 0.96, brightness);
}

fn procedural_skybox_color(direction: vec3f, time: f32, params: vec4f) -> vec4f {
    let cloud = nebula_noise(direction + vec3f(0.2, 0.0, -0.3));
    let band = exp(-abs(direction.y + 0.12) * 5.0);
    let cloud_amount = smoothstep(0.34, 0.76, cloud) * band * params.y;

    let uv = direction_to_uv(direction);
    let nebula_color = mix(
        vec3f(0.10, 0.16, 0.42),
        vec3f(0.48, 0.12, 0.42),
        smoothstep(0.35, 0.72, noise_2d(uv * 7.0 + vec2f(4.0, 1.0))),
    );

    var rgb = vec3f(0.003, 0.006, 0.022) + nebula_color * cloud_amount * 0.72;

    let density = max(params.x, 0.1);
    let stars = star_layer(direction, 65.0 * density, 0.052)
        + 0.8 * star_layer(direction, 145.0 * density, 0.042)
        + 0.6 * star_layer(direction, 290.0 * density, 0.034);

    let twinkle_factor = 1.0 - params.z * (0.5 + 0.5 * sin(time * 2.1 + dot(direction, vec3f(11.0, 17.0, 23.0))));
    rgb += vec3f(0.72, 0.82, 1.0) * stars * twinkle_factor * 1.8;

    return vec4f(rgb, 1.0);
}
"""
        super().__init__(
            shader_code,
            params=(star_density, nebula_strength, twinkle, 0.0),
            **kwargs,
        )
