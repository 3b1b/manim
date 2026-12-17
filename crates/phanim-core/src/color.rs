//! RGB/hex conversions and colormap resampling/lookup.

use crate::error::CoreError;

/// Parse `#rgb` or `#rrggbb` like `colour.hex2rgb`.
pub fn hex_to_rgb(hex_code: &str) -> Result<[f64; 3], CoreError> {
    let invalid = || {
        CoreError::value_error(format!(
            "Invalid value '{hex_code}' provided for rgb color."
        ))
    };
    let Some(rest) = hex_code.strip_prefix('#') else {
        return Err(invalid());
    };
    let (r, g, b) = if rest.len() == 6 {
        (&rest[0..2], &rest[2..4], &rest[4..6])
    } else if rest.len() == 3 {
        (&rest[0..1], &rest[1..2], &rest[2..3])
    } else {
        return Err(invalid());
    };
    let expand = |text: &str| -> Result<f64, CoreError> {
        let value = if text.len() == 1 {
            format!("{text}{text}")
        } else {
            text.to_string()
        };
        u8::from_str_radix(&value, 16)
            .map(|v| v as f64 / 255.0)
            .map_err(|_| invalid())
    };
    Ok([expand(r)?, expand(g)?, expand(b)?])
}

/// Convert RGB in `[0, 1]` to HSV in `[0, 1]`, like `colorsys.rgb_to_hsv`.
pub fn rgb_to_hsv(rgb: [f64; 3]) -> [f64; 3] {
    let (r, g, b) = (rgb[0], rgb[1], rgb[2]);
    let max = r.max(g).max(b);
    let min = r.min(g).min(b);
    let delta = max - min;
    let mut h = 0.0;
    if delta != 0.0 {
        if max == r {
            h = (g - b) / delta;
        } else if max == g {
            h = 2.0 + (b - r) / delta;
        } else {
            h = 4.0 + (r - g) / delta;
        }
        h /= 6.0;
        if h < 0.0 {
            h += 1.0;
        }
    }
    let s = if max == 0.0 { 0.0 } else { delta / max };
    [h, s, max]
}

/// Convert HSV in `[0, 1]` to RGB, like `colorsys.hsv_to_rgb`.
pub fn hsv_to_rgb(hsv: [f64; 3]) -> [f64; 3] {
    let (h, s, v) = (hsv[0], hsv[1], hsv[2]);
    if s == 0.0 {
        return [v, v, v];
    }
    let scaled = (h - h.floor()) * 6.0;
    let sector = (scaled.floor() as i64).rem_euclid(6);
    let fraction = scaled - scaled.floor();
    let p = v * (1.0 - s);
    let q = v * (1.0 - s * fraction);
    let t = v * (1.0 - s * (1.0 - fraction));
    match sector {
        0 => [v, t, p],
        1 => [q, v, p],
        2 => [p, v, t],
        3 => [p, q, v],
        4 => [t, p, v],
        _ => [v, p, q],
    }
}

/// Format RGB floats like `colour.rgb2hex(rgb, force_long=True).upper()`.
pub fn rgb_to_hex(rgb: [f64; 3]) -> Result<String, CoreError> {
    if rgb.iter().any(|v| *v < 0.0 || *v > 1.0) {
        return Err(CoreError::value_error(
            "rgb_to_hex expects values between 0 and 1",
        ));
    }
    let mut hex = String::from("#");
    for value in rgb {
        let channel = ((value * 255.0 + 0.5 - 5e-7).trunc() as i64).clamp(0, 255);
        hex.push_str(&format!("{channel:02x}"));
    }
    Ok(hex.to_uppercase())
}

/// Linear resampling used to turn a colormap into a shader array.
pub fn resample_colors(
    colors: &[f64],
    rows: usize,
    dim: usize,
    count: usize,
) -> Result<Vec<f64>, CoreError> {
    if dim == 0 || !colors.len().is_multiple_of(dim) {
        return Err(CoreError::value_error("invalid color array"));
    }
    if rows == 0 {
        return Ok(vec![0.0; count * 3]);
    }
    let last = rows as f64 - 1.0;
    if last <= 0.0 {
        let first = &colors[0..dim];
        let mut out = Vec::with_capacity(count * dim);
        for _ in 0..count {
            out.extend_from_slice(first);
        }
        return Ok(out);
    }
    if count <= 1 {
        return Ok(colors[0..dim].to_vec());
    }
    let mut out = Vec::with_capacity(count * dim);
    for index in 0..count {
        let position = index as f64 * last / (count - 1) as f64;
        let low = (position as usize).min(rows - 1);
        let high = (low + 1).min(rows - 1);
        let weight = position - low as f64;
        for d in 0..dim {
            let start = colors[low * dim + d];
            let end = colors[high * dim + d];
            out.push(start + (end - start) * weight);
        }
    }
    Ok(out)
}

/// Interpolate an RGBA colormap at values between 0 and 1.
pub fn colormap_lookup(rgbas: &[f64], rows: usize, values: &[f64]) -> Result<Vec<f64>, CoreError> {
    if rows == 0 {
        return Err(CoreError::value_error("colormap needs at least one color"));
    }
    let last = rows as f64 - 1.0;
    let mut out = Vec::with_capacity(values.len() * 4);
    for &value in values {
        let alpha = value.clamp(0.0, 1.0);
        let scaled = alpha * last;
        let index = (scaled.trunc() as usize).min(rows - 1);
        let next = (index + 1).min(rows - 1);
        let fraction = scaled - scaled.trunc();
        for d in 0..4 {
            let start = rgbas[index * 4 + d];
            let end = rgbas[next * 4 + d];
            out.push(start * (1.0 - fraction) + end * fraction);
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hex_and_rgb_round_trip() {
        let rgb = hex_to_rgb("#123456").unwrap();
        assert!((rgb[0] - 0x12 as f64 / 255.0).abs() < 1e-15);
        let hex = rgb_to_hex(rgb).unwrap();
        assert_eq!(hex, "#123456");
        assert!(hex_to_rgb("#12345678").is_err());
    }

    #[test]
    fn colormap_lookup_interpolates() {
        let rgbas = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1.0, 1.0];
        let out = colormap_lookup(&rgbas, 2, &[0.0, 0.5, 1.0]).unwrap();
        assert_eq!(out.len(), 12);
        assert!((out[4] - 0.5).abs() < 1e-12);
        assert!((out[6] - 0.5).abs() < 1e-12);
    }
}
