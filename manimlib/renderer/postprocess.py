from __future__ import annotations

import numpy as np
import wgpu

from manimlib.renderer.pipeline import COLOR_FORMAT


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


class Bloom:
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
        self._size: tuple[int, int] | None = None
        self._source_texture = None
        self._output_texture = None

    @staticmethod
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

    def _ensure_resources(self, camera) -> None:
        width, height = camera.pixel_shape
        size = (width, height)
        if (
            self._size == size
            and self._source_texture is camera.color_texture
            and self._output_texture is camera.output_texture
        ):
            return

        device = camera.gpu.device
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
        self.source_view = camera.color_texture.create_view()
        self.output_view = camera.output_texture.create_view()
        self.sampler = device.create_sampler(
            mag_filter=wgpu.FilterMode.linear,
            min_filter=wgpu.FilterMode.linear,
            address_mode_u=wgpu.AddressMode.clamp_to_edge,
            address_mode_v=wgpu.AddressMode.clamp_to_edge,
        )

        self.bright_params = self._uniform_buffer(device)
        self.blur_params = self._uniform_buffer(device)
        self.composite_params = self._uniform_buffer(device)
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
        self.bright_pipeline = self._make_pipeline(device, _BRIGHT_SHADER, self.single_texture_layout)
        self.blur_pipeline = self._make_pipeline(device, _BLUR_SHADER, self.single_texture_layout)
        self.composite_pipeline = self._make_pipeline(device, _COMPOSITE_SHADER, self.composite_layout)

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
        self._size = size
        self._source_texture = camera.color_texture
        self._output_texture = camera.output_texture

    @staticmethod
    def _uniform_buffer(device):
        return device.create_buffer(
            size=16,
            usage=wgpu.BufferUsage.UNIFORM | wgpu.BufferUsage.COPY_DST,
        )

    def _single_texture_group(self, device, texture_view, params):
        return device.create_bind_group(
            layout=self.single_texture_layout,
            entries=[
                {"binding": 0, "resource": texture_view},
                {"binding": 1, "resource": self.sampler},
                {"binding": 2, "resource": {"buffer": params}},
            ],
        )

    @staticmethod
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

    def apply(self, camera) -> None:
        self._ensure_resources(camera)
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
        self._render_pass(encoder, self.bright_view, self.bright_pipeline, self.bright_group)
        self._render_pass(encoder, self.blur_view, self.blur_pipeline, self.blur_group)
        self._render_pass(encoder, self.output_view, self.composite_pipeline, self.composite_group)
        queue.submit([encoder.finish()])
