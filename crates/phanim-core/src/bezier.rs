//! Bezier and interpolation helpers matching `phanimlib/utils/bezier.py`.

use crate::error::CoreError;

pub fn interpolate_flat(start: &[f64], end: &[f64], alpha: f64) -> Result<Vec<f64>, CoreError> {
    if start.len() != end.len() {
        return Err(CoreError::value_error("start and end shapes differ"));
    }
    Ok(start
        .iter()
        .zip(end)
        .map(|(s, e)| (1.0 - alpha) * s + alpha * e)
        .collect())
}

pub fn interpolate_arrays(
    start: &[f64],
    end: &[f64],
    alpha: &[f64],
) -> Result<Vec<f64>, CoreError> {
    if start.len() != end.len() || start.len() != alpha.len() {
        return Err(CoreError::value_error("start, end and alpha shapes differ"));
    }
    Ok(start
        .iter()
        .zip(end)
        .zip(alpha)
        .map(|((s, e), a)| (1.0 - a) * s + a * e)
        .collect())
}

pub fn mid_flat(start: &[f64], end: &[f64]) -> Result<Vec<f64>, CoreError> {
    if start.len() != end.len() {
        return Err(CoreError::value_error("start and end shapes differ"));
    }
    Ok(start.iter().zip(end).map(|(s, e)| (s + e) / 2.0).collect())
}

pub fn inverse_interpolate_flat(
    start: &[f64],
    end: &[f64],
    value: &[f64],
) -> Result<Vec<f64>, CoreError> {
    if start.len() != end.len() || start.len() != value.len() {
        return Err(CoreError::value_error("start, end and value shapes differ"));
    }
    Ok(start
        .iter()
        .zip(end)
        .zip(value)
        .map(|((s, e), v)| (v - s) / (e - s))
        .collect())
}

fn choose(n: usize, k: usize) -> f64 {
    if k > n {
        return 0.0;
    }
    let k = k.min(n - k);
    let mut result = 1.0_f64;
    for i in 0..k {
        result = result * (n - i) as f64 / (i + 1) as f64;
    }
    result
}

fn eval_row(points: &[f64], rows: usize, dim: usize, t: f64) -> Vec<f64> {
    let degree = rows - 1;
    let mut out = vec![0.0; dim];
    for k in 0..rows {
        let weight = (1.0 - t).powi((degree - k) as i32) * t.powi(k as i32) * choose(degree, k);
        for d in 0..dim {
            out[d] += weight * points[k * dim + d];
        }
    }
    out
}

pub fn bezier_eval(points: &[f64], dim: usize, t: f64) -> Result<Vec<f64>, CoreError> {
    if dim == 0 || points.is_empty() || !points.len().is_multiple_of(dim) {
        return Err(CoreError::value_error(
            "bezier needs a non-empty point array",
        ));
    }
    let rows = points.len() / dim;
    Ok(eval_row(points, rows, dim, t))
}

pub fn partial_bezier_points(
    points: &[f64],
    dim: usize,
    a: f64,
    b: f64,
) -> Result<Vec<f64>, CoreError> {
    if dim == 0 || points.is_empty() || !points.len().is_multiple_of(dim) {
        return Err(CoreError::value_error(
            "partial_bezier_points needs a non-empty point array",
        ));
    }
    let rows = points.len() / dim;
    if a == 1.0 {
        let last = &points[(rows - 1) * dim..];
        let mut out = Vec::with_capacity(points.len());
        for _ in 0..rows {
            out.extend_from_slice(last);
        }
        return Ok(out);
    }
    // a_to_1[i] is the point of the curve from points[i:] evaluated at a.
    let mut a_to_1 = vec![0.0; points.len()];
    for i in 0..rows {
        let subgroup = &points[i * dim..];
        let value = eval_row(subgroup, rows - i, dim, a);
        a_to_1[i * dim..(i + 1) * dim].copy_from_slice(&value);
    }
    let end_prop = (b - a) / (1.0 - a);
    let mut out = vec![0.0; points.len()];
    for i in 0..rows {
        let subgroup = &a_to_1[..(i + 1) * dim];
        let value = eval_row(subgroup, i + 1, dim, end_prop);
        out[i * dim..(i + 1) * dim].copy_from_slice(&value);
    }
    Ok(out)
}

pub fn partial_quadratic_bezier_points(
    points: &[f64],
    dim: usize,
    a: f64,
    b: f64,
) -> Result<Vec<f64>, CoreError> {
    if dim == 0 || points.len() != 3 * dim {
        return Err(CoreError::value_error(
            "partial_quadratic_bezier_points needs 3 points",
        ));
    }
    let p0 = &points[0..dim];
    let p1 = &points[dim..2 * dim];
    let p2 = &points[2 * dim..3 * dim];
    if a == 1.0 {
        let mut out = Vec::with_capacity(3 * dim);
        for _ in 0..3 {
            out.extend_from_slice(p2);
        }
        return Ok(out);
    }
    let curve = |t: f64| -> Vec<f64> {
        (0..dim)
            .map(|d| p0[d] * (1.0 - t) * (1.0 - t) + 2.0 * p1[d] * t * (1.0 - t) + p2[d] * t * t)
            .collect()
    };
    let h0 = if a > 0.0 { curve(a) } else { p0.to_vec() };
    let h2 = if b < 1.0 { curve(b) } else { p2.to_vec() };
    let end_prop = (b - a) / (1.0 - a);
    let mut out = Vec::with_capacity(3 * dim);
    out.extend_from_slice(&h0);
    for d in 0..dim {
        let h1_prime = (1.0 - a) * p1[d] + a * p2[d];
        out.push((1.0 - end_prop) * h0[d] + end_prop * h1_prime);
    }
    out.extend_from_slice(&h2);
    Ok(out)
}

pub fn quadratic_bezier_points_for_arc(angle: f64, n_components: usize) -> Vec<f64> {
    let n_points = 2 * n_components + 1;
    let mut points = vec![0.0; n_points * 3];
    let theta = if n_components > 0 {
        angle / n_components as f64
    } else {
        0.0
    };
    let scale = if n_components > 0 {
        1.0 / (theta * 0.5).cos()
    } else {
        1.0
    };
    for i in 0..n_points {
        let t = if n_points == 1 {
            0.0
        } else {
            angle * i as f64 / (n_points - 1) as f64
        };
        let mut x = t.cos();
        let mut y = t.sin();
        if i % 2 == 1 {
            x *= scale;
            y *= scale;
        }
        points[i * 3] = x;
        points[i * 3 + 1] = y;
    }
    points
}

fn is_close(a: f64, b: f64) -> bool {
    // numpy.isclose defaults: atol=1e-8, rtol=1e-5, comparing |a-b| <= atol + rtol*|b|.
    (a - b).abs() <= 1e-8 + 1e-5 * b.abs()
}

pub fn approx_smooth_quadratic_bezier_handles(
    points: &[f64],
    dim: usize,
) -> Result<Vec<f64>, CoreError> {
    if dim == 0 || points.is_empty() || !points.len().is_multiple_of(dim) {
        return Err(CoreError::value_error("invalid point array"));
    }
    let n = points.len() / dim;
    if n == 1 {
        return Ok(points.to_vec());
    }
    if n == 2 {
        let mut out = vec![0.0; dim];
        for d in 0..dim {
            out[d] = (points[d] + points[dim + d]) / 2.0;
        }
        return Ok(out);
    }
    let m = n - 2;
    let mut smooth_to_right = vec![0.0; m * dim];
    let mut smooth_to_left = vec![0.0; m * dim];
    for i in 0..m {
        for d in 0..dim {
            smooth_to_right[i * dim + d] = 0.25 * points[i * dim + d] + points[(i + 1) * dim + d]
                - 0.25 * points[(i + 2) * dim + d];
            let p_first = points[(n - 1 - i) * dim + d];
            let p_second = points[(n - 2 - i) * dim + d];
            let p_third = points[(n - 3 - i) * dim + d];
            smooth_to_left[i * dim + d] = 0.25 * p_first + p_second - 0.25 * p_third;
        }
    }
    let closed = (0..dim).all(|d| is_close(points[d], points[(n - 1) * dim + d]));
    let mut last_str = vec![0.0; dim];
    let mut last_stl = vec![0.0; dim];
    for d in 0..dim {
        if closed {
            last_str[d] = 0.25 * points[(n - 2) * dim + d] + points[(n - 1) * dim + d]
                - 0.25 * points[dim + d];
            last_stl[d] = 0.25 * points[dim + d] + points[d] - 0.25 * points[(n - 2) * dim + d];
        } else {
            last_str[d] = smooth_to_left[d];
            last_stl[d] = smooth_to_right[d];
        }
    }
    let out_rows = n - 1;
    let mut handles = vec![0.0; out_rows * dim];
    for row in 0..out_rows {
        for d in 0..dim {
            let first = if row < m {
                smooth_to_right[row * dim + d]
            } else {
                last_str[d]
            };
            let second = if row == 0 {
                last_stl[d]
            } else {
                // smooth_to_left[::-1] at position row - 1
                smooth_to_left[(m - row) * dim + d]
            };
            handles[row * dim + d] = 0.5 * first + 0.5 * second;
        }
    }
    Ok(handles)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn linear_interpolation_and_quadratic_partial() {
        let out = interpolate_flat(&[0.0, 2.0], &[2.0, 4.0], 0.25).unwrap();
        assert_eq!(out, vec![0.5, 2.5]);
        let points = [0.0, 0.0, 1.0, 0.0, 2.0, 0.0];
        let partial = partial_quadratic_bezier_points(&points, 2, 0.25, 0.75).unwrap();
        assert!((partial[0] - 0.5).abs() < 1e-12);
        assert!((partial[4] - 1.5).abs() < 1e-12);
    }

    #[test]
    fn handles_have_expected_shape() {
        let points = [0.0, 0.0, 1.0, 0.5, 2.0, 0.0, 3.0, 0.5];
        let handles = approx_smooth_quadratic_bezier_handles(&points, 2).unwrap();
        assert_eq!(handles.len(), 3 * 2);
    }
}
