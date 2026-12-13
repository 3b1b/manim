fn hash_2d(p: vec2f) -> f32 {
    var p3 = fract(vec3f(p.xyx) * vec3f(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

fn hash_3d(p: vec3f) -> f32 {
    var p3 = fract(p * vec3f(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

fn value_noise_3d(p: vec3f) -> f32 {
    let i = floor(p);
    let f = fract(p);
    let u = f * f * (3.0 - 2.0 * f);
    return mix(
        mix(
            mix(hash_3d(i + vec3f(0.0, 0.0, 0.0)), hash_3d(i + vec3f(1.0, 0.0, 0.0)), u.x),
            mix(hash_3d(i + vec3f(0.0, 1.0, 0.0)), hash_3d(i + vec3f(1.0, 1.0, 0.0)), u.x),
            u.y),
        mix(
            mix(hash_3d(i + vec3f(0.0, 0.0, 1.0)), hash_3d(i + vec3f(1.0, 0.0, 1.0)), u.x),
            mix(hash_3d(i + vec3f(0.0, 1.0, 1.0)), hash_3d(i + vec3f(1.0, 1.0, 1.0)), u.x),
            u.y),
        u.z);
}

fn nebula_noise(direction: vec3f) -> f32 {
    let n1 = value_noise_3d(direction * 2.2);
    let n2 = value_noise_3d(direction * 4.4) * 0.5;
    let n3 = value_noise_3d(direction * 8.8) * 0.25;
    return (n1 + n2 + n3) / 1.75;
}

fn star_layer(direction: vec3f, scale: f32, radius: f32, time: f32, twinkle_amount: f32) -> f32 {
    let p = direction * scale;
    let cell = floor(p);
    let local = fract(p);

    let star_pos = vec3f(
        hash_3d(cell + vec3f(17.0, 3.0, 5.0)),
        hash_3d(cell + vec3f(5.0, 29.0, 13.0)),
        hash_3d(cell + vec3f(41.0, 19.0, 7.0)),
    );

    let d = length(local - star_pos);
    let brightness = hash_3d(cell + vec3f(73.0, 91.0, 3.0));

    // Scale the soft edge to the star's pixel footprint, keeping subpixel stars stable.
    let aa_width = clamp(fwidth(d), 0.001, radius * 0.75);
    let core = 1.0 - smoothstep(max(0.0, radius - aa_width), radius + aa_width, d);
    let gate = smoothstep(0.45, 0.85, brightness);

    let seed = hash_3d(cell + vec3f(101.0, 53.0, 17.0));
    let tw = 0.5 + 0.5 * sin(time * 2.1 + seed * 6.2831853);
    let twinkle_factor = mix(1.0, tw, twinkle_amount);

    return core * gate * twinkle_factor;
}

fn procedural_skybox_color(direction: vec3f, time: f32, params: vec4f) -> vec4f {
    let cloud = nebula_noise(direction + vec3f(0.2, 0.0, -0.3));
    let band = exp(-abs(direction.y + 0.12) * 5.0);
    let cloud_amount = smoothstep(0.34, 0.76, cloud) * band * params.y;

    let tint = smoothstep(0.35, 0.72, value_noise_3d(direction * 3.0 + vec3f(4.0, 1.0, 7.0)));
    let nebula_color = mix(
        vec3f(0.10, 0.16, 0.42),
        vec3f(0.48, 0.12, 0.42),
        tint,
    );

    var rgb = vec3f(0.003, 0.006, 0.022) + nebula_color * cloud_amount * 0.72;

    let density = max(params.x, 0.1);
    let stars = star_layer(direction, 9.0 * density, 0.05, time, params.z)
        + 0.8 * star_layer(direction, 11.0 * density, 0.025, time, params.z)
        + 0.6 * star_layer(direction, 18.0 * density, 0.035, time, params.z);

    rgb += vec3f(0.72, 0.82, 1.0) * stars * 1.8;

    return vec4f(rgb, 1.0);
}
