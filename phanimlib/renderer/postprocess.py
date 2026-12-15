from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np
import wgpu

from phanimlib.renderer.pipeline import COLOR_FORMAT


_VERTEX_SHADER = """
struct VertexOutput {
    @builtin(position) position: vec4f,
    @location(0) uv: vec2f,
}

@vertex
fn vs_main(@builtin(vertex_index) index: u32) -> VertexOutput {
    var corners = array<vec2f, 3>(
        vec2f(-1.0, -1.0), vec2f(3.0, -1.0), vec2f(-1.0, 3.0)
    );
    let corner = corners[index];
    var out: VertexOutput;
    out.position = vec4f(corner, 0.0, 1.0);
    out.uv = vec2f(0.5 + 0.5 * corner.x, 0.5 - 0.5 * corner.y);
    return out;
}
"""

_BRIGHT_SHADER = _VERTEX_SHADER + """
struct Params { values: vec4f, }
@group(0) @binding(0) var source_texture: texture_2d<f32>;
@group(0) @binding(1) var source_sampler: sampler;
@group(0) @binding(2) var<uniform> params: Params;

@fragment
fn fs_main(in: VertexOutput) -> @location(0) vec4f {
    let texel = 1.0 / vec2f(textureDimensions(source_texture));
    let color = (
        textureSample(source_texture, source_sampler, in.uv + texel * vec2f(-1.0, -1.0))
        + textureSample(source_texture, source_sampler, in.uv + texel * vec2f(0.0, -1.0)) * 2.0
        + textureSample(source_texture, source_sampler, in.uv + texel * vec2f(1.0, -1.0))
        + textureSample(source_texture, source_sampler, in.uv + texel * vec2f(-1.0, 0.0)) * 2.0
        + textureSample(source_texture, source_sampler, in.uv) * 4.0
        + textureSample(source_texture, source_sampler, in.uv + texel * vec2f(1.0, 0.0)) * 2.0
        + textureSample(source_texture, source_sampler, in.uv + texel * vec2f(-1.0, 1.0))
        + textureSample(source_texture, source_sampler, in.uv + texel * vec2f(0.0, 1.0)) * 2.0
        + textureSample(source_texture, source_sampler, in.uv + texel * vec2f(1.0, 1.0))
    ) / 16.0;
    let luminance = dot(color.rgb, vec3f(0.2126, 0.7152, 0.0722));
    let threshold = params.values.x;
    let knee = max(threshold * 0.25, 0.02);
    let soft_clamped = clamp(luminance - threshold + knee, 0.0, 2.0 * knee);
    let soft_bloom = soft_clamped * soft_clamped / (4.0 * knee + 0.00001);
    let contribution = max(luminance - threshold, soft_bloom);
    let amount = contribution / max(luminance, 0.00001);
    return vec4f(color.rgb * amount, 1.0);
}
"""

_BLUR_SHADER = _VERTEX_SHADER + """
struct Params { values: vec4f, }
@group(0) @binding(0) var source_texture: texture_2d<f32>;
@group(0) @binding(1) var source_sampler: sampler;
@group(0) @binding(2) var<uniform> params: Params;

@fragment
fn fs_main(in: VertexOutput) -> @location(0) vec4f {
    let dimensions = vec2f(textureDimensions(source_texture));
    let delta = params.values.xy * params.values.z * 0.25 / dimensions;
    var color = textureSample(source_texture, source_sampler, in.uv) * 0.26601;
    color += textureSample(source_texture, source_sampler, in.uv + delta) * 0.21301;
    color += textureSample(source_texture, source_sampler, in.uv - delta) * 0.21301;
    color += textureSample(source_texture, source_sampler, in.uv + 2.0 * delta) * 0.10936;
    color += textureSample(source_texture, source_sampler, in.uv - 2.0 * delta) * 0.10936;
    color += textureSample(source_texture, source_sampler, in.uv + 3.0 * delta) * 0.03600;
    color += textureSample(source_texture, source_sampler, in.uv - 3.0 * delta) * 0.03600;
    color += textureSample(source_texture, source_sampler, in.uv + 4.0 * delta) * 0.00888;
    color += textureSample(source_texture, source_sampler, in.uv - 4.0 * delta) * 0.00888;
    return color;
}
"""

_COMPOSITE_SHADER = _VERTEX_SHADER + """
struct Params { values: vec4f, }
@group(0) @binding(0) var scene_texture: texture_2d<f32>;
@group(0) @binding(1) var bloom_texture: texture_2d<f32>;
@group(0) @binding(2) var source_sampler: sampler;
@group(0) @binding(3) var<uniform> params: Params;

@fragment
fn fs_main(in: VertexOutput) -> @location(0) vec4f {
    let dimensions = vec2f(textureDimensions(bloom_texture));
    let delta = params.values.y * 0.25 / dimensions.y;
    var glow = textureSample(bloom_texture, source_sampler, in.uv) * 0.26601;
    glow += textureSample(bloom_texture, source_sampler, in.uv + vec2f(0.0, delta)) * 0.21301;
    glow += textureSample(bloom_texture, source_sampler, in.uv - vec2f(0.0, delta)) * 0.21301;
    glow += textureSample(bloom_texture, source_sampler, in.uv + vec2f(0.0, 2.0 * delta)) * 0.10936;
    glow += textureSample(bloom_texture, source_sampler, in.uv - vec2f(0.0, 2.0 * delta)) * 0.10936;
    glow += textureSample(bloom_texture, source_sampler, in.uv + vec2f(0.0, 3.0 * delta)) * 0.03600;
    glow += textureSample(bloom_texture, source_sampler, in.uv - vec2f(0.0, 3.0 * delta)) * 0.03600;
    glow += textureSample(bloom_texture, source_sampler, in.uv + vec2f(0.0, 4.0 * delta)) * 0.00888;
    glow += textureSample(bloom_texture, source_sampler, in.uv - vec2f(0.0, 4.0 * delta)) * 0.00888;
    let base = textureSample(scene_texture, source_sampler, in.uv);
    let bloom = glow.rgb * params.values.x * (vec3f(1.0) - base.rgb);
    return vec4f(base.rgb + bloom, base.a);
}
"""

_SHADER_POSTPROCESS_FRAGMENT = """
struct Params { values: vec4f, }
@group(0) @binding(0) var source_texture: texture_2d<f32>;
@group(0) @binding(1) var source_sampler: sampler;
@group(0) @binding(2) var<uniform> effect_data: Params;

///// INSERT POSTPROCESS FUNCTIONS HERE /////

@fragment
fn fs_main(in: VertexOutput) -> @location(0) vec4f {
    let uv = in.uv;
    let resolution = vec2f(textureDimensions(source_texture));
    let params = effect_data.values;
    var color = textureSample(source_texture, source_sampler, uv);
    ///// INSERT POSTPROCESS COLOR HERE /////
    return color;
}
"""


def _make_pipeline(device, code: str, layout):
    module = device.create_shader_module(code=code)
    pipeline_layout = device.create_pipeline_layout(bind_group_layouts=[layout])
    return device.create_render_pipeline(
        layout=pipeline_layout,
        vertex={"module": module, "entry_point": "vs_main"},
        fragment={
            "module": module,
            "entry_point": "fs_main",
            "targets": [{"format": COLOR_FORMAT}],
        },
        primitive={"topology": wgpu.PrimitiveTopology.triangle_list},
    )


def _uniform_buffer(device):
    return device.create_buffer(
        size=16,
        usage=wgpu.BufferUsage.UNIFORM | wgpu.BufferUsage.COPY_DST,
    )


def _free(gpu_object) -> None:
    """Free a texture or a buffer now, rather than when Python gets to it"""
    if gpu_object is not None:
        gpu_object.destroy()


def _render_pass(encoder, view, pipeline, bind_group):
    render_pass = encoder.begin_render_pass(color_attachments=[{
        "view": view,
        "load_op": wgpu.LoadOp.clear,
        "store_op": wgpu.StoreOp.store,
        "clear_value": (0.0, 0.0, 0.0, 0.0),
    }])
    render_pass.set_pipeline(pipeline)
    render_pass.set_bind_group(0, bind_group)
    render_pass.draw(3)
    render_pass.end()


class PostProcessingEffect(ABC):
    """Base class for a full-frame GPU effect in the camera render chain.

    ``apply`` reads ``source_texture`` and must render its result to
    ``output_texture``. The camera supplies distinct textures, so effects can be
    chained without reading and writing the same texture in one pass.
    """

    @abstractmethod
    def apply(self, camera, source_texture, output_texture) -> None:
        """Render this effect from the source texture into the output texture."""
        raise NotImplementedError

    def _timeline_state(self):
        """Return a plain snapshot of animatable settings, or None."""
        return None

    def _restore_timeline_state(self, state) -> None:
        """Put settings back to a snapshot from ``_timeline_state``."""
        pass


class ShaderPostProcessingEffect(PostProcessingEffect):
    """A single-pass effect defined by a WGSL fragment snippet.

    The snippet is inserted in a fullscreen fragment shader and can read/write
    ``color`` (the sampled source pixel), ``uv``, ``resolution``, and ``params``
    (a ``vec4f`` supplied by the caller). It may also sample ``source_texture``
    using ``source_sampler``. Optional ``helper_functions`` are inserted at
    module scope for custom WGSL functions.
    """

    def __init__(
        self,
        wgsl_code: str,
        params=(0.0, 0.0, 0.0, 0.0),
        helper_functions: str = "",
    ):
        self.wgsl_code = ""
        self.helper_functions = ""
        self.set_params(params)
        self.set_shader_code(wgsl_code, helper_functions)
        self._device = None
        self._source_texture = None
        self._output_texture = None

    def set_params(self, params) -> ShaderPostProcessingEffect:
        values = np.asarray(params, dtype=np.float32)
        if values.shape != (4,):
            raise ValueError("Shader post-processing params must contain exactly four values")
        self.params = values.copy()
        return self

    def get_params(self) -> tuple[float, float, float, float]:
        return tuple(float(value) for value in self.params)

    def _timeline_state(self):
        return self.get_params()

    def _restore_timeline_state(self, state) -> None:
        if state is None:
            return
        values = np.asarray(state, dtype=np.float32)
        if values.shape == (4,):
            self.params = values.copy()

    def set_shader_code(
        self,
        wgsl_code: str,
        helper_functions: str | None = None,
    ) -> ShaderPostProcessingEffect:
        code = wgsl_code.strip()
        if not code:
            raise ValueError("Shader post-processing WGSL code cannot be empty")
        self.wgsl_code = code
        if helper_functions is not None:
            self.helper_functions = helper_functions.strip()
        # Compiled pipelines are immutable; the next apply rebuilds them.
        self._device = None
        return self

    def _ensure_resources(self, camera, source_texture, output_texture) -> None:
        device = camera.gpu.device
        if (
            self._device is device
            and self._source_texture is source_texture
            and self._output_texture is output_texture
        ):
            return

        if self._device is not device:
            self._make_device_resources(device)
            self._device = device

        self.source_view = source_texture.create_view()
        self.output_view = output_texture.create_view()
        self.bind_group = device.create_bind_group(
            layout=self.layout,
            entries=[
                {"binding": 0, "resource": self.source_view},
                {"binding": 1, "resource": self.sampler},
                {"binding": 2, "resource": {"buffer": self.params_buffer}},
            ],
        )
        self._source_texture = source_texture
        self._output_texture = output_texture

    def _make_device_resources(self, device) -> None:
        """
        Everything the effect needs that costs the same at any frame size. A resize keeps it,
        so only a new device or new shader code builds it again.
        """
        if getattr(self, "params_buffer", None) is not None:
            _free(self.params_buffer)
        entries = [
            {"binding": 0, "visibility": wgpu.ShaderStage.FRAGMENT,
             "texture": {"sample_type": wgpu.TextureSampleType.float}},
            {"binding": 1, "visibility": wgpu.ShaderStage.FRAGMENT,
             "sampler": {"type": wgpu.SamplerBindingType.filtering}},
            {"binding": 2, "visibility": wgpu.ShaderStage.FRAGMENT,
             "buffer": {"type": wgpu.BufferBindingType.uniform}},
        ]
        self.layout = device.create_bind_group_layout(entries=entries)
        shader_code = (
            _VERTEX_SHADER
            + _SHADER_POSTPROCESS_FRAGMENT
            .replace("///// INSERT POSTPROCESS FUNCTIONS HERE /////", self.helper_functions)
            .replace("///// INSERT POSTPROCESS COLOR HERE /////", self.wgsl_code)
        )
        self.pipeline = _make_pipeline(device, shader_code, self.layout)
        self.params_buffer = _uniform_buffer(device)
        self.sampler = device.create_sampler(
            mag_filter=wgpu.FilterMode.linear,
            min_filter=wgpu.FilterMode.linear,
            address_mode_u=wgpu.AddressMode.clamp_to_edge,
            address_mode_v=wgpu.AddressMode.clamp_to_edge,
        )

    def apply(self, camera, source_texture, output_texture) -> None:
        self._ensure_resources(camera, source_texture, output_texture)
        camera.gpu.queue.write_buffer(self.params_buffer, 0, self.params)
        encoder = camera.gpu.device.create_command_encoder()
        _render_pass(encoder, self.output_view, self.pipeline, self.bind_group)
        camera.gpu.queue.submit([encoder.finish()])


class Bloom(PostProcessingEffect):
    """A GPU bloom pass that extracts bright pixels, blurs them, and adds the glow."""

    def __init__(
        self,
        intensity: float = 0.65,
        threshold: float = 0.84,
        radius: float = 3.0,
        resolution_scale: int = 2,
    ):
        self.intensity = float(intensity)
        self.threshold = float(np.clip(threshold, 0.0, 0.999))
        self.radius = max(0.1, float(radius))
        self.resolution_scale = max(1, int(resolution_scale))
        self._device = None
        self._size: tuple[int, int] | None = None
        self._source_texture = None
        self._output_texture = None
        self.bright_texture = None
        self.blur_texture = None

    def set_intensity(self, intensity: float) -> Bloom:
        self.intensity = float(intensity)
        return self

    def set_threshold(self, threshold: float) -> Bloom:
        self.threshold = float(np.clip(threshold, 0.0, 0.999))
        return self

    def set_radius(self, radius: float) -> Bloom:
        self.radius = max(0.1, float(radius))
        return self

    def set_params(
        self,
        intensity: float | None = None,
        threshold: float | None = None,
        radius: float | None = None,
    ) -> Bloom:
        """Update any of the bloom settings without touching the others."""
        if intensity is not None:
            self.set_intensity(intensity)
        if threshold is not None:
            self.set_threshold(threshold)
        if radius is not None:
            self.set_radius(radius)
        return self

    def get_params(self) -> dict[str, float]:
        return {
            "intensity": self.intensity,
            "threshold": self.threshold,
            "radius": self.radius,
        }

    def _timeline_state(self):
        return self.get_params()

    def _restore_timeline_state(self, state) -> None:
        if isinstance(state, dict):
            self.set_params(
                intensity=state.get("intensity"),
                threshold=state.get("threshold"),
                radius=state.get("radius"),
            )

    def _ensure_resources(self, camera, source_texture, output_texture) -> None:
        width, height = camera.pixel_shape
        size = (width, height)
        if (
            self._device is camera.gpu.device
            and self._size == size
            and self._source_texture is source_texture
            and self._output_texture is output_texture
        ):
            return

        device = camera.gpu.device
        if self._device is not device:
            self._make_device_resources(device)
            self._device = device

        if self._size != size:
            self._make_textures(device, width, height)
            self._size = size

        self.source_view = source_texture.create_view()
        self.output_view = output_texture.create_view()
        self.bright_group = self._single_texture_group(
            device, self.source_view, self.bright_params,
        )
        self.blur_group = self._single_texture_group(
            device, self.bright_view, self.blur_params,
        )
        self.composite_group = device.create_bind_group(
            layout=self.composite_layout,
            entries=[
                {"binding": 0, "resource": self.source_view},
                {"binding": 1, "resource": self.blur_view},
                {"binding": 2, "resource": self.sampler},
                {"binding": 3, "resource": {"buffer": self.composite_params}},
            ],
        )
        self._source_texture = source_texture
        self._output_texture = output_texture

    def _make_textures(self, device, width, height) -> None:
        """The two textures the blur chain needs, made again at a new frame size"""
        _free(self.bright_texture)
        _free(self.blur_texture)
        bloom_size = (
            max(1, width // self.resolution_scale),
            max(1, height // self.resolution_scale),
        )
        usage = wgpu.TextureUsage.RENDER_ATTACHMENT | wgpu.TextureUsage.TEXTURE_BINDING
        self.bright_texture = device.create_texture(
            size=(*bloom_size, 1), format=COLOR_FORMAT, usage=usage,
        )
        self.blur_texture = device.create_texture(
            size=(*bloom_size, 1), format=COLOR_FORMAT, usage=usage,
        )
        self.bright_view = self.bright_texture.create_view()
        self.blur_view = self.blur_texture.create_view()

    def _make_device_resources(self, device) -> None:
        """
        Everything bloom needs that costs the same at any frame size. A resize keeps it, so
        only a new device builds it again.
        """
        for name in ("bright_params", "blur_params", "composite_params"):
            _free(getattr(self, name, None))
        self.sampler = device.create_sampler(
            mag_filter=wgpu.FilterMode.linear,
            min_filter=wgpu.FilterMode.linear,
            address_mode_u=wgpu.AddressMode.clamp_to_edge,
            address_mode_v=wgpu.AddressMode.clamp_to_edge,
        )
        self.bright_params = _uniform_buffer(device)
        self.blur_params = _uniform_buffer(device)
        self.composite_params = _uniform_buffer(device)
        texture_entries = [
            {"binding": 0, "visibility": wgpu.ShaderStage.FRAGMENT,
             "texture": {"sample_type": wgpu.TextureSampleType.float}},
            {"binding": 1, "visibility": wgpu.ShaderStage.FRAGMENT,
             "sampler": {"type": wgpu.SamplerBindingType.filtering}},
            {"binding": 2, "visibility": wgpu.ShaderStage.FRAGMENT,
             "buffer": {"type": wgpu.BufferBindingType.uniform}},
        ]
        self.single_texture_layout = device.create_bind_group_layout(entries=texture_entries)
        composite_entries = [
            {"binding": 0, "visibility": wgpu.ShaderStage.FRAGMENT,
             "texture": {"sample_type": wgpu.TextureSampleType.float}},
            {"binding": 1, "visibility": wgpu.ShaderStage.FRAGMENT,
             "texture": {"sample_type": wgpu.TextureSampleType.float}},
            {"binding": 2, "visibility": wgpu.ShaderStage.FRAGMENT,
             "sampler": {"type": wgpu.SamplerBindingType.filtering}},
            {"binding": 3, "visibility": wgpu.ShaderStage.FRAGMENT,
             "buffer": {"type": wgpu.BufferBindingType.uniform}},
        ]
        self.composite_layout = device.create_bind_group_layout(entries=composite_entries)
        self.bright_pipeline = _make_pipeline(device, _BRIGHT_SHADER, self.single_texture_layout)
        self.blur_pipeline = _make_pipeline(device, _BLUR_SHADER, self.single_texture_layout)
        self.composite_pipeline = _make_pipeline(device, _COMPOSITE_SHADER, self.composite_layout)
        # A new device means the old textures belong to the old one
        self._size = None

    def _single_texture_group(self, device, texture_view, params):
        return device.create_bind_group(
            layout=self.single_texture_layout,
            entries=[
                {"binding": 0, "resource": texture_view},
                {"binding": 1, "resource": self.sampler},
                {"binding": 2, "resource": {"buffer": params}},
            ],
        )

    def apply(self, camera, source_texture, output_texture) -> None:
        self._ensure_resources(camera, source_texture, output_texture)
        queue = camera.gpu.queue
        queue.write_buffer(
            self.bright_params, 0,
            np.array([self.threshold, 0, 0, 0], dtype=np.float32),
        )
        queue.write_buffer(
            self.blur_params, 0,
            np.array([1, 0, self.radius, 0], dtype=np.float32),
        )
        queue.write_buffer(
            self.composite_params, 0,
            np.array([self.intensity, self.radius, 0, 0], dtype=np.float32),
        )

        encoder = camera.gpu.device.create_command_encoder()
        _render_pass(encoder, self.bright_view, self.bright_pipeline, self.bright_group)
        _render_pass(encoder, self.blur_view, self.blur_pipeline, self.blur_group)
        _render_pass(encoder, self.output_view, self.composite_pipeline, self.composite_group)
        queue.submit([encoder.finish()])


class Posterize(ShaderPostProcessingEffect):
    """Reduce each RGB channel to a fixed number of color levels per pixel."""

    _WGSL = """
    let steps = max(params.x, 1.0);
    color = vec4f(floor(color.rgb * steps + vec3f(0.5)) / steps, color.a);
    """

    def __init__(self, levels: int = 5):
        levels = self._validate_levels(levels)
        self.levels = levels
        super().__init__(self._WGSL, params=(levels - 1, 0.0, 0.0, 0.0))

    @staticmethod
    def _validate_levels(levels: int) -> int:
        levels = int(levels)
        if levels < 2:
            raise ValueError("Posterize levels must be at least 2")
        return levels

    def get_levels(self) -> int:
        return self.levels

    def set_levels(self, levels: int) -> Posterize:
        self.levels = self._validate_levels(levels)
        self.set_params((self.levels - 1, 0.0, 0.0, 0.0))
        return self

    def set_params(self, params) -> Posterize:
        values = np.asarray(params, dtype=np.float32)
        if values.shape != (4,):
            raise ValueError("Shader post-processing params must contain exactly four values")
        self.params = values.copy()
        self.levels = self._validate_levels(int(round(float(values[0]) + 1.0)))
        return self

    def _restore_timeline_state(self, state) -> None:
        if state is None:
            return
        self.set_params(state)
