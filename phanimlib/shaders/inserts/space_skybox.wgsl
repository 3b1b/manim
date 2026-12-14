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

fn hash_33(p: vec3f) -> vec3f {
    var p3 = fract(p * vec3f(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yxz + 33.33);
    return fract((p3.xxy + p3.yxx) * p3.zyx);
}

fn grad_corner(i: vec3f, f: vec3f, o: vec3f) -> f32 {
    return dot(hash_33(i + o) * 2.0 - 1.0, f - o);
}

// Perlin-style gradient noise, roughly in [-0.9, 0.9]
fn gradient_noise_3d(p: vec3f) -> f32 {
    let i = floor(p);
    let f = fract(p);
    let u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0); // quintic fade, no creases

    return mix(
        mix(
            mix(grad_corner(i, f, vec3f(0, 0, 0)), grad_corner(i, f, vec3f(1, 0, 0)), u.x),
            mix(grad_corner(i, f, vec3f(0, 1, 0)), grad_corner(i, f, vec3f(1, 1, 0)), u.x),
            u.y),
        mix(
            mix(grad_corner(i, f, vec3f(0, 0, 1)), grad_corner(i, f, vec3f(1, 0, 1)), u.x),
            mix(grad_corner(i, f, vec3f(0, 1, 1)), grad_corner(i, f, vec3f(1, 1, 1)), u.x),
            u.y),
        u.z);
}

// A rotation that isn't axis-aligned, so octaves don't share grid directions
const ROT = mat3x3f(
    vec3f( 0.00,  0.80,  0.60),
    vec3f(-0.80,  0.36, -0.48),
    vec3f(-0.60, -0.48,  0.64),
);

// Returns ~[0,1], clustered around 0.5
fn fbm(p_in: vec3f, octaves: i32) -> f32 {
    var p = p_in;
    var amp = 0.5;
    var sum = 0.0;
    var norm = 0.0;
    for (var i = 0; i < octaves; i++) {
        sum += amp * gradient_noise_3d(p);
        norm += amp;
        p = ROT * p * 2.03 + vec3f(1.7, 9.2, 4.1); // rotate, scale, offset
        amp *= 0.5;
    }
    return 0.5 + 0.5 * sum / norm;
}

fn star_layer(direction: vec3f, scale: f32, radius: f32, time: f32,
              twinkle_amount: f32, boost: f32) -> vec3f {
    let p = direction * scale;
    let cell = floor(p);
    let local = fract(p);

    let jitter = vec3f(
        hash_3d(cell + vec3f(17.0, 3.0, 5.0)),
        hash_3d(cell + vec3f(5.0, 29.0, 13.0)),
        hash_3d(cell + vec3f(41.0, 19.0, 7.0)),
    );
    let star_pos = mix(vec3f(0.25), vec3f(0.75), jitter);   // keep stars off cell faces
    let d = length(local - star_pos);
    let brightness = hash_3d(cell + vec3f(73.0, 91.0, 3.0));

    let aa = max(length(fwidth(p)), 0.0005);
    let core = 1.0 - smoothstep(max(0.0, radius - aa), radius + aa, d);

    // Your original gate, with the threshold lowered inside the Milky Way band
    let gate = smoothstep(0.45 - 0.25 * boost, 0.85 - 0.25 * boost, brightness);
    // Optional: heavier tail so only a few stars are bright (use gate alone to match your original)
    let mag = gate * gate * gate;

    let glow = exp(-d / radius * 2.5) * 0.15 * mag;

    let seed = hash_3d(cell + vec3f(101.0, 53.0, 17.0));
    let freq = mix(1.5, 4.0, seed);
    let tw = mix(1.0, 0.6 + 0.4 * sin(time * freq + seed * 6.2831853), twinkle_amount);

    let t = hash_3d(cell + vec3f(7.0, 61.0, 23.0));
    let col = mix(vec3f(1.0, 0.7, 0.45), vec3f(0.65, 0.78, 1.0), t);

    return col * (core + glow) * mag * tw;
}

fn nebula(dir: vec3f, band: f32, core: f32) -> vec4f {
    let p = dir * 1.6 + vec3f(0.2, 0.0, -0.3);

    // Domain warp: cheap 3-octave fbm, offset per axis
    let q = vec3f(
        fbm(p * 1.3, 3),
        fbm(p * 1.3 + vec3f(5.2, 1.3, 8.1), 3),
        fbm(p * 1.3 + vec3f(9.7, 3.1, 2.4), 3),
    ) - 0.5;
    let w = p + 1.6 * q;

    // Separate density masks, each from a different slice of the warped field
    let m_blue = smoothstep(0.40, 0.70, fbm(w * 1.5, 5));
    let m_mag  = smoothstep(0.45, 0.72, fbm(w * 2.0 + vec3f(11.0, 3.0, 7.0), 5));
    let m_warm = smoothstep(0.50, 0.75, fbm(w * 2.6 + vec3f(23.0, 17.0, 5.0), 4))
               * (0.25 + core);                      // warm accent concentrates near the core

    var col = vec3f(0.05, 0.12, 0.40) * m_blue * 0.60
            + vec3f(0.45, 0.08, 0.38) * m_mag  * 0.50
            + vec3f(0.80, 0.38, 0.12) * m_warm * 0.55;

    // Mostly confined to the band, with a faint presence elsewhere
    col *= 0.12 + band;

    // Dust lanes: a different fbm slice, strongest inside the band
    let dust = smoothstep(0.50, 0.72, fbm(w * 3.2 + vec3f(31.0, 7.0, 13.0), 5)) * band;

    return vec4f(col, dust);
}

const BAND_NORMAL = vec3f(0.2425, 0.9701, 0.0);   // normalize(vec3f(0.25, 1.0, 0.0)), tilted ~14°

fn milky_way(dir: vec3f) -> vec2f {   // returns (band, core)
    // Wobble the band edge with low-frequency noise so it isn't a perfect stripe
    let wobble = (fbm(dir * 2.5 + vec3f(3.0, 8.0, 1.0), 3) - 0.5) * 0.25;
    let lat = dot(dir, BAND_NORMAL) + wobble;

    let band = exp(-lat * lat * 12.5);                 // gaussian, sigma ≈ 0.2

    // Galactic core: a bright spot along the band
    let axis_raw = vec3f(0.8, 0.15, -0.55);
    let core_axis = normalize(axis_raw - BAND_NORMAL * dot(axis_raw, BAND_NORMAL));
    let core = pow(max(dot(dir, core_axis), 0.0), 5.0) * band;

    return vec2f(band, core);
}

fn procedural_skybox_color(direction: vec3f, time: f32, params: vec4f) -> vec4f {
    let mw = milky_way(direction);
    let band = mw.x;
    let core = mw.y;

    // Background
    let bg_grad = mix(vec3f(0.002, 0.004, 0.014), vec3f(0.007, 0.009, 0.030), direction.y * 0.5 + 0.5);
    let bg_noise = (fbm(direction * 1.2 + vec3f(40.0, 2.0, 9.0), 3) - 0.5)
                 * vec3f(0.006, 0.008, 0.018);
    var rgb = bg_grad + bg_noise;

    // Nebula + dust
    let neb = nebula(direction, band, core);
    rgb += neb.rgb * params.y;

    // Unresolved-star haze: fine-grained warm glow, brightest at the core
    let haze_n = fbm(direction * 14.0, 3);
    rgb += vec3f(0.95, 0.85, 0.70) * band * (0.025 + 0.12 * core) * (0.5 + haze_n);

    // Stars, with more of them in the band
    let boost = clamp(band * (0.5 + core), 0.0, 1.0);
    let density = max(params.x, 0.1);
    let stars = star_layer(direction, 9.0 * density,  0.05,  time, params.z, boost)
        + 0.8 * star_layer(direction, 11.0 * density, 0.025, time, params.z, boost)
        + 0.6 * star_layer(direction, 18.0 * density, 0.035, time, params.z, boost);
    rgb += stars * 1.8;

    // Dust absorbs everything behind it: nebula, haze, and stars
    rgb *= 1.0 - neb.a * 0.6;

    return vec4f(rgb, 1.0);
}
