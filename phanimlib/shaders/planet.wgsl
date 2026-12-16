/*
A procedural planet surface. Continents, oceans, ice caps, clouds, night-side
city lights, and an atmosphere rim are generated from 3D noise on the sphere's
own coordinates, so the surface rotates with the mobject and needs no texture.
The local direction comes from the surface grid indices, which keeps the
pattern attached to the planet when its points are rotated or moved.
*/
#INSERT mobject_uniforms.wgsl
#INSERT frame_uniforms.wgsl
#INSERT read_data.wgsl
#INSERT project_point.wgsl
#INSERT surface_mesh.wgsl
#INSERT clip_test.wgsl

const PLANET_TAU: f32 = 6.28318530718;
const PLANET_PI: f32 = 3.14159265359;

fn planet_hash_3d(p: vec3f) -> f32 {
    var p3 = fract(p * vec3f(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

fn planet_hash_33(p: vec3f) -> vec3f {
    var p3 = fract(p * vec3f(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yxz + 33.33);
    return fract((p3.xxy + p3.yxx) * p3.zyx);
}

fn planet_grad_corner(i: vec3f, f: vec3f, o: vec3f) -> f32 {
    return dot(planet_hash_33(i + o) * 2.0 - 1.0, f - o);
}

// Perlin-style gradient noise, roughly in [-0.9, 0.9]
fn planet_noise(p: vec3f) -> f32 {
    let i = floor(p);
    let f = fract(p);
    let u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    return mix(
        mix(
            mix(
                planet_grad_corner(i, f, vec3f(0.0, 0.0, 0.0)),
                planet_grad_corner(i, f, vec3f(1.0, 0.0, 0.0)),
                u.x,
            ),
            mix(
                planet_grad_corner(i, f, vec3f(0.0, 1.0, 0.0)),
                planet_grad_corner(i, f, vec3f(1.0, 1.0, 0.0)),
                u.x,
            ),
            u.y,
        ),
        mix(
            mix(
                planet_grad_corner(i, f, vec3f(0.0, 0.0, 1.0)),
                planet_grad_corner(i, f, vec3f(1.0, 0.0, 1.0)),
                u.x,
            ),
            mix(
                planet_grad_corner(i, f, vec3f(0.0, 1.0, 1.0)),
                planet_grad_corner(i, f, vec3f(1.0, 1.0, 1.0)),
                u.x,
            ),
            u.y,
        ),
        u.z,
    );
}

const PLANET_ROT = mat3x3f(
    vec3f( 0.00,  0.80,  0.60),
    vec3f(-0.80,  0.36, -0.48),
    vec3f(-0.60, -0.48,  0.64),
);

// Returns roughly [0, 1], clustered around 0.5
fn planet_fbm(p_in: vec3f, octaves: i32) -> f32 {
    var p = p_in;
    var amp = 0.5;
    var sum = 0.0;
    var norm = 0.0;
    for (var i = 0; i < octaves; i++) {
        sum += amp * planet_noise(p);
        norm += amp;
        p = PLANET_ROT * p * 2.03 + vec3f(1.7, 9.2, 4.1);
        amp *= 0.5;
    }
    return 0.5 + 0.5 * sum / norm;
}

fn planet_rotate_z(v: vec3f, angle: f32) -> vec3f {
    let c = cos(angle);
    let s = sin(angle);
    return vec3f(c * v.x - s * v.y, s * v.x + c * v.y, v.z);
}

// The sphere's own direction for a grid vertex, independent of mobject transforms.
fn planet_local_direction(index: u32) -> vec3f {
    let shape = vec2i(mob.resolution);
    let nu = max(shape.x, 2);
    let nv = max(shape.y, 2);
    let u_index = index / u32(nv);
    let v_index = index % u32(nv);
    let u = f32(v_index) / f32(nv - 1) * PLANET_TAU;
    let v = f32(u_index) / f32(nu - 1) * PLANET_PI;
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
    out.local_dir = planet_local_direction(vertex.index);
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

    // Domain-warped elevation field for continents and ocean basins.
    let warp_p = local_dir * 2.1 + seed_offset;
    let warp = vec3f(
        planet_fbm(warp_p + vec3f(11.3, 2.7, 5.1), 3),
        planet_fbm(warp_p + vec3f(4.1, 17.9, 8.3), 3),
        planet_fbm(warp_p + vec3f(7.7, 6.2, 23.4), 3),
    ) - vec3f(0.5);
    let q = local_dir * 1.7 + warp * 1.1 + seed_offset;
    let elevation = planet_fbm(q * 1.5, 5);
    let sea = clamp(mob.sea_level, 0.05, 0.95);
    let land_mask = smoothstep(sea - 0.02, sea + 0.02, elevation);

    // Ocean: darker in deep water, lighter near the coast.
    let depth = clamp((sea - elevation) / 0.30, 0.0, 1.0);
    var ocean = mix(mob.ocean_color * 1.35, mob.ocean_color * 0.35, depth);
    let ocean_var = planet_fbm(local_dir * 9.0 + seed_offset * 0.3, 3) - 0.5;
    ocean *= 1.0 + 0.12 * ocean_var;

    // Land: varied vegetation and lighter high ground.
    let land_var = planet_fbm(q * 4.2 + vec3f(3.1, 9.7, 1.3), 4);
    let elevation_ramp = clamp((elevation - sea) / 0.30, 0.0, 1.0);
    var land = mix(mob.land_color * 0.55, mob.land_color * 1.25, land_var);
    let highland = mix(mob.land_color * 0.9, vec3f(0.82, 0.78, 0.66), 0.45);
    land = mix(land, highland, elevation_ramp * 0.35);

    var surface = mix(ocean, land, land_mask);

    // Polar ice caps, with a noisy edge. The sphere's poles are along local Z.
    let cap_noise = planet_fbm(local_dir * 5.0 + seed_offset, 3);
    let latitude = abs(local_dir.z);
    let polar = smoothstep(0.74, 0.86, latitude + (cap_noise - 0.5) * 0.12);
    surface = mix(surface, mob.ice_color, polar);

    // Clouds drift around the planet's axis with scene time.
    let cloud_dir = planet_rotate_z(local_dir, frame.time * mob.cloud_speed);
    let cloud_warp = planet_fbm(cloud_dir * 2.4 + seed_offset * 0.5, 4);
    let cloud_noise = planet_fbm(
        cloud_dir * 4.0 + vec3f(cloud_warp * 1.5, 1.7, 3.1),
        5,
    );
    let cloud_threshold = mix(0.75, 0.35, clamp(mob.cloud_amount, 0.0, 1.0));
    let cloud = smoothstep(cloud_threshold, cloud_threshold + 0.18, cloud_noise);

    let albedo = mix(surface, mob.cloud_color, cloud * 0.92);

    // Directional sunlight from the configured sun direction.
    let normal = normalize(in.normal);
    let sun_dir = normalize(mob.sun_direction);
    let nl = dot(normal, sun_dir);
    let lambert = max(nl, 0.0);
    let terminator = smoothstep(-0.12, 0.22, nl);
    var rgb = albedo * mix(0.012, 0.05 + 1.15 * lambert, terminator);

    // Specular glint on open water.
    let view_dir = normalize(frame.camera_position - in.point);
    let half_dir = normalize(sun_dir + view_dir);
    let specular = pow(max(dot(normal, half_dir), 0.0), 48.0)
        * (1.0 - land_mask) * (1.0 - cloud) * terminator * 0.65;
    rgb += vec3f(1.0, 0.95, 0.85) * specular;

    // Warm city lights on the night side, mostly near coasts.
    let city_noise = planet_fbm(q * 7.0 + vec3f(19.0, 3.0, 11.0), 3);
    let city_cluster = pow(max(city_noise - 0.55, 0.0) / 0.45, 2.0);
    let coast = 1.0 - smoothstep(0.0, 0.14, elevation - sea);
    let night = 1.0 - terminator;
    let cities = city_cluster * land_mask * (0.4 + 0.6 * coast)
        * clamp(mob.night_lights, 0.0, 2.0) * night * (1.0 - cloud * 0.8);
    rgb += vec3f(1.0, 0.72, 0.35) * cities;

    // Atmosphere rim glow, strongest on the lit side.
    let rim = pow(1.0 - max(dot(normal, view_dir), 0.0), 3.0);
    let atmo_vis = max(smoothstep(-0.35, 0.30, nl), 0.12);
    rgb += mob.atmosphere_color * rim * max(mob.atmosphere, 0.0) * atmo_vis;

    return vec4f(clamp(rgb, vec3f(0.0), vec3f(1.0)), alpha);
}
