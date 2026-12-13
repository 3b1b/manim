fn float_to_color(value: f32, min_val: f32, max_val: f32, colormap_data: array<vec3f, 9>) -> vec3f {
    let alpha = clamp((value - min_val) / (max_val - min_val), 0.0, 1.0);
    let disc_alpha = min(i32(alpha * 8.0), 7);
    var map = colormap_data;
    return mix(map[disc_alpha], map[disc_alpha + 1], 8.0 * alpha - f32(disc_alpha));
}

fn apply_direct_light(
    result_in: vec4f,
    point: vec3f,
    normal: vec3f,
    light_position: vec3f,
    light_color: vec3f,
    intensity: f32,
    darken_back_faces: bool,
) -> vec4f {
    if (intensity <= 0.0) { return result_in; }

    let reflectiveness = max(mob.shading.x, 0.0);
    let gloss = max(mob.shading.y, 0.0);
    let shadow = max(mob.shading.z, 0.0);
    let to_light = normalize(light_position - point);
    let facing_light = dot(to_light, normal);
    var result = result_in;

    // Keep the material's base color while tinting it toward the light on lit faces.
    let diffuse = clamp(max(facing_light, 0.0) * reflectiveness * intensity, 0.0, 1.0);
    result = vec4f(mix(result.rgb, light_color, diffuse), result.a);

    // A narrower, conventional specular lobe avoids the broad wash of the former term.
    let to_camera = normalize(frame.camera_position - point);
    let light_reflection = reflect(-to_light, normal);
    let specular = pow(max(dot(light_reflection, to_camera), 0.0), 24.0)
        * gloss * intensity;
    result = vec4f(mix(result.rgb, light_color, clamp(specular, 0.0, 1.0)), result.a);

    if (darken_back_faces && facing_light < 0.0) {
        let darkening = clamp(-facing_light * shadow, 0.0, 1.0);
        result = vec4f(mix(result.rgb, vec3f(0.0), darkening), result.a);
    }
    return result;
}

fn add_light(color: vec4f, point: vec3f, normal_in: vec3f) -> vec4f {
    if (all(mob.shading == vec3f(0.0))) { return color; }

    let normal = normalize(normal_in);
    var result = apply_direct_light(
        color, point, normal, frame.light_position, frame.key_color.rgb,
        frame.key_color.a, true,
    );
    result = apply_direct_light(
        result, point, normal, frame.fill_position, frame.fill_color.rgb,
        frame.fill_intensity, false,
    );
    result = apply_direct_light(
        result, point, normal, frame.rim_position, frame.rim_color.rgb,
        frame.rim_intensity, false,
    );

    // Ambient light lifts the dark side without flattening the key light's highlights.
    let ambient = color.rgb * frame.ambient_color;
    result = vec4f(
        mix(result.rgb, ambient, clamp(frame.ambient_intensity, 0.0, 1.0)),
        result.a,
    );

    // A restrained view-angle accent gives silhouettes separation from dark backgrounds.
    let to_camera = normalize(frame.camera_position - point);
    let rim = pow(1.0 - max(dot(normal, to_camera), 0.0), 3.0)
        * frame.rim_intensity * max(mob.shading.y, 0.0);
    result = vec4f(
        mix(result.rgb, frame.rim_color.rgb, clamp(rim, 0.0, 0.65)),
        result.a,
    );
    return result;
}

fn finalize_color(color_in: vec4f, point: vec3f, normal: vec3f) -> vec4f {
    var color = color_in;
    ///// INSERT COLOR FUNCTION HERE /////
    // The line above may be replaced by arbitrary code snippets, as per the method
    // Mobject.set_color_by_code
    return add_light(color, point, normal);
}
