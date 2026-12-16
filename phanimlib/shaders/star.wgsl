/*
A procedural star surface. Granulation, sunspots, limb darkening, and a rim
glow are generated from 3D noise on the sphere's own coordinates, so the
surface rotates with the mobject and needs no texture. The base color comes
from a blackbody approximation of the temperature in kelvin, unless a forced
color is set. The local direction comes from the surface grid indices, which
keeps the pattern attached to the star when its points are rotated or moved.
*/
#INSERT mobject_uniforms.wgsl
#INSERT frame_uniforms.wgsl
#INSERT read_data.wgsl
#INSERT project_point.wgsl
#INSERT surface_mesh.wgsl
#INSERT clip_test.wgsl

const STAR_TAU: f32 = 6.28318530718;
const STAR_PI: f32 = 3.14159265359;

fn star_hash_3d(p: vec3f) -> f32 {
    var p3 = fract(p * vec3f(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

fn star_hash_33(p: vec3f) -> vec3f {
    var p3 = fract(p * vec3f(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yxz + 33.33);
    return fract((p3.xxy + p3.yxx) * p3.zyx);
}

fn star_grad_corner(i: vec3f, f: vec3f, o: vec3f) -> f32 {
    return dot(star_hash_33(i + o) * 2.0 - 1.0, f - o);
}

// Perlin-style gradient noise, roughly in [-0.9, 0.9]
fn star_noise(p: vec3f) -> f32 {
    let i = floor(p);
    let f = fract(p);
    let u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    return mix(
        mix(
            mix(
                star_grad_corner(i, f, vec3f(0.0, 0.0, 0.0)),
                star_grad_corner(i, f, vec3f(1.0, 0.0, 0.0)),
                u.x,
            ),
            mix(
                star_grad_corner(i, f, vec3f(0.0, 1.0, 0.0)),
                star_grad_corner(i, f, vec3f(1.0, 1.0, 0.0)),
                u.x,
            ),
            u.y,
        ),
        mix(
            mix(
                star_grad_corner(i, f, vec3f(0.0, 0.0, 1.0)),
                star_grad_corner(i, f, vec3f(1.0, 0.0, 1.0)),
                u.x,
            ),
            mix(
                star_grad_corner(i, f, vec3f(0.0, 1.0, 1.0)),
                star_grad_corner(i, f, vec3f(1.0, 1.0, 1.0)),
                u.x,
            ),
            u.y,
        ),
        u.z,
    );
}

const STAR_ROT = mat3x3f(
    vec3f( 0.00,  0.80,  0.60),
    vec3f(-0.80,  0.36, -0.48),
    vec3f(-0.60, -0.48,  0.64),
);

// Returns roughly [0, 1], clustered around 0.5
fn star_fbm(p_in: vec3f, octaves: i32) -> f32 {
    var p = p_in;
    var amp = 0.5;
    var sum = 0.0;
    var norm = 0.0;
    for (var i = 0; i < octaves; i++) {
        sum += amp * star_noise(p);
        norm += amp;
        p = STAR_ROT * p * 2.03 + vec3f(1.7, 9.2, 4.1);
        amp *= 0.5;
    }
    return 0.5 + 0.5 * sum / norm;
}

fn star_rotate_z(v: vec3f, angle: f32) -> vec3f {
    let c = cos(angle);
    let s = sin(angle);
    return vec3f(c * v.x - s * v.y, s * v.x + c * v.y, v.z);
}

// Blackbody color approximation, normalized to [0, 1].
fn star_blackbody(kelvin: f32) -> vec3f {
    let t = clamp(kelvin, 1000.0, 40000.0) / 100.0;
    var r: f32;
    var g: f32;
    var b: f32;
    if (t <= 66.0) {
        r = 255.0;
        g = 99.4708025861 * log(t) - 161.1195681661;
        if (t <= 19.0) {
            b = 0.0;
        } else {
            b = 138.5177312231 * log(t - 10.0) - 305.0447927307;
        }
    } else {
        r = 329.698727446 * pow(t - 60.0, -0.1332047592);
        g = 288.1221695283 * pow(t - 60.0, -0.0755148492);
        b = 255.0;
    }
    return clamp(vec3f(r, g, b) / 255.0, vec3f(0.0), vec3f(1.0));
}

// The sphere's own direction for a grid vertex, independent of mobject transforms.
fn star_local_direction(index: u32) -> vec3f {
    let shape = vec2i(mob.resolution);
    let nu = max(shape.x, 2);
    let nv = max(shape.y, 2);
    let u_index = index / u32(nv);
    let v_index = index % u32(nv);
    let u = f32(u_index) / f32(nu - 1) * STAR_TAU;
    let v = f32(v_index) / f32(nv - 1) * STAR_PI;
    return vec3f(cos(u) * sin(v), sin(u) * sin(v), -cos(v));
}

struct VertexOutput {
    @builtin(position) position: vec4f,
    @location(0) clip_distances: vec4f,
    @location(1) color: vec4f,
    @location(2) point: vec3f,
    @location(3) normal: vec3f,
    @location(4) local_dir: vec3f,
}

@vertex
fn vs_main(@builtin(vertex_index) index: u32) -> VertexOutput {
    var out: VertexOutput;
    let vertex = read_surface_vertex(index);
    if (!vertex.drawn) {
        out.position = vec4f(0.0, 0.0, 0.0, 1.0);
        return out;
    }
    let point = vertex.point;
    let normal = vertex.normal;
    let projection = project_point(point);
    out.position = projection.position;
    out.clip_distances = projection.clip_distances;
    out.point = point;
    out.normal = normal;
    out.color = read_vec4(vertex.index, DATA_OFFSET_rgba);
    out.local_dir = star_local_direction(vertex.index);
    return out;
}

@fragment
fn fs_main(in: VertexOutput) -> @location(0) vec4f {
    clip_test(in.clip_distances);
    let alpha = in.color.a;
    if (alpha <= 0.0) { discard; }

    let local_dir = normalize(in.local_dir);
    let seed_offset = vec3f(
        fract(mob.seed * 0.137 + 0.17) * 31.0,
        fract(mob.seed * 0.731 + 0.53) * 37.0,
        fract(mob.seed * 0.419 + 0.11) * 41.0,
    );
    let churn = frame.time * mob.rotation_speed;

    // Rotate and warp the noise so the surface convection keeps changing.
    let dir = star_rotate_z(local_dir, churn);
    let warp_p = dir * 2.4 + seed_offset;
    let warp = vec3f(
        star_fbm(warp_p + vec3f(11.3, 2.7, 5.1), 3),
        star_fbm(warp_p + vec3f(4.1, 17.9, 8.3), 3),
        star_fbm(warp_p + vec3f(7.7, 6.2, 23.4), 3),
    ) - vec3f(0.5);

    // Bright convection granules over darker lanes.
    let cell_noise = star_fbm(
        dir * 5.5 + warp * 1.7 + seed_offset + vec3f(0.0, 0.0, churn * 0.35),
        5,
    );
    let granules = smoothstep(0.40, 0.72, cell_noise);
    let fine = star_fbm(dir * 13.0 + warp * 2.2 + seed_offset * 1.3, 4);
    let granulation = clamp(mob.granulation, 0.0, 2.0);
    var surface = 0.62 + (granules - 0.5) * 0.85 * granulation
        + (fine - 0.5) * 0.35 * granulation;

    // Sunspots: dark umbra with a softer penumbra, controlled by activity.
    let spot_field = star_fbm(
        dir * 2.1 + seed_offset * 0.7 + vec3f(churn * 0.04, 0.0, 0.0),
        4,
    );
    let spot_threshold = mix(0.74, 0.40, clamp(mob.activity, 0.0, 1.0));
    let umbra = smoothstep(spot_threshold, spot_threshold + 0.07, spot_field);
    let penumbra = smoothstep(spot_threshold - 0.08, spot_threshold, spot_field);
    surface *= (1.0 - 0.55 * penumbra) * (1.0 - 0.80 * umbra);
    surface = max(surface, 0.0);

    let temp_color = star_blackbody(mob.temperature);
    let base = mix(
        temp_color,
        mob.forced_color,
        clamp(mob.use_forced_color, 0.0, 1.0),
    );

    // Limb darkening and a hot rim glow.
    let normal = normalize(in.normal);
    let view_dir = normalize(frame.camera_position - in.point);
    let mu = max(dot(normal, view_dir), 0.0);
    let limb = mix(0.42, 1.0, pow(mu, 0.55));
    let heat = surface * limb;
    var rgb = mix(base * heat * 1.35, vec3f(1.0), pow(clamp(heat, 0.0, 1.0), 4.0) * 0.30);
    let rim = pow(1.0 - mu, 3.0) * max(mob.glow, 0.0);
    rgb += base * rim * 1.1;

    return vec4f(clamp(rgb, vec3f(0.0), vec3f(1.0)), alpha);
}
