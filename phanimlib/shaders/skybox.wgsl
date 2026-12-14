/*
Draw an equirectangular panorama as a camera-oriented background. The skybox is a
fixed-frame quad; each fragment turns its screen position into a world-space view ray.
*/
#INSERT mobject_uniforms.wgsl
#INSERT frame_uniforms.wgsl
#INSERT read_data.wgsl
#INSERT project_point.wgsl
#INSERT quad_corners.wgsl
#INSERT clip_test.wgsl

// TEXTURES

const PI: f32 = 3.141592653589793;

struct VertexOutput {
    @builtin(position) position: vec4f,
    @location(0) clip_distances: vec4f,
    @location(1) im_coords: vec2f,
    @location(2) opacity: f32,
}

@vertex
fn vs_main(@builtin(vertex_index) index: u32) -> VertexOutput {
    var out: VertexOutput;
    if (index >= VERTS_PER_QUAD) {
        out.position = vec4f(0.0, 0.0, 0.0, 1.0);
        return out;
    }
    let corner = quad_corner(index);
    let projection = project_point(read_vec3(corner, DATA_OFFSET_point));
    out.position = projection.position;
    // Keep the background at the far depth plane, so all scene geometry can draw over it.
    out.position.z = out.position.w;
    out.clip_distances = projection.clip_distances;
    out.im_coords = read_vec2(corner, DATA_OFFSET_im_coords);
    out.opacity = read_float(corner, DATA_OFFSET_opacity);
    return out;
}

@fragment
fn fs_main(in: VertexOutput) -> @location(0) vec4f {
    clip_test(in.clip_distances);

    let screen = vec2f(2.0 * in.im_coords.x - 1.0, 1.0 - 2.0 * in.im_coords.y);
    let aspect = frame.frame_rescale_factors.y / frame.frame_rescale_factors.x;
    let tan_half_fov = tan(frame.fovy * 0.5);
    let camera_direction = normalize(vec3f(
        screen.x * aspect * tan_half_fov,
        screen.y * tan_half_fov,
        -1.0,
    ));

    // frame.view contains world-to-camera rotation (and a uniform scale). Transposing its
    // rotational part takes the ray back into world coordinates; normalization removes scale.
    let world_to_camera = mat3x3f(
        frame.view[0].xyz,
        frame.view[1].xyz,
        frame.view[2].xyz,
    );
    let direction = normalize(transpose(world_to_camera) * camera_direction);
    let u = atan2(direction.y, direction.x) / (2.0 * PI) + 0.5;
    let v = 0.5 - asin(clamp(direction.z, -1.0, 1.0)) / PI;
    var color = textureSample(Texture, image_sampler, vec2f(u, v));
    color.a *= in.opacity;
    return color;
}
