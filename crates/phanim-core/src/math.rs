//! Shared 2D/3D math used by `space_ops` and later phases.

use crate::error::CoreError;

const DEFAULT_TOL: f64 = 1e-8;

/// A 3D vector.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Vec3(pub [f64; 3]);

impl Vec3 {
    pub const ZERO: Self = Self([0.0, 0.0, 0.0]);

    pub fn new(x: f64, y: f64, z: f64) -> Self {
        Self([x, y, z])
    }

    pub fn plus(self, other: Self) -> Self {
        Self([
            self.0[0] + other.0[0],
            self.0[1] + other.0[1],
            self.0[2] + other.0[2],
        ])
    }

    pub fn minus(self, other: Self) -> Self {
        Self([
            self.0[0] - other.0[0],
            self.0[1] - other.0[1],
            self.0[2] - other.0[2],
        ])
    }

    pub fn scale(self, factor: f64) -> Self {
        Self([self.0[0] * factor, self.0[1] * factor, self.0[2] * factor])
    }

    pub fn dot(self, other: Self) -> f64 {
        self.0[0] * other.0[0] + self.0[1] * other.0[1] + self.0[2] * other.0[2]
    }

    pub fn cross(self, other: Self) -> Self {
        Self([
            self.0[1] * other.0[2] - self.0[2] * other.0[1],
            self.0[2] * other.0[0] - self.0[0] * other.0[2],
            self.0[0] * other.0[1] - self.0[1] * other.0[0],
        ])
    }

    pub fn norm(self) -> f64 {
        self.dot(self).sqrt()
    }

    pub fn normalized(self) -> Self {
        let norm = self.norm();
        if norm > 0.0 {
            self.scale(1.0 / norm)
        } else {
            Self::ZERO
        }
    }
}

/// A generic 4-component vector.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Vec4(pub [f64; 4]);

impl Vec4 {
    pub fn new(x: f64, y: f64, z: f64, w: f64) -> Self {
        Self([x, y, z, w])
    }

    pub fn norm(self) -> f64 {
        self.0.iter().map(|v| v * v).sum::<f64>().sqrt()
    }
}

/// A quaternion with scalar part last, matching SciPy `Rotation.as_quat()`.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Quat {
    pub x: f64,
    pub y: f64,
    pub z: f64,
    pub w: f64,
}

impl Quat {
    pub const IDENTITY: Self = Self {
        x: 0.0,
        y: 0.0,
        z: 0.0,
        w: 1.0,
    };

    pub fn from_array(values: [f64; 4]) -> Self {
        Self {
            x: values[0],
            y: values[1],
            z: values[2],
            w: values[3],
        }
    }

    pub fn to_array(self) -> [f64; 4] {
        [self.x, self.y, self.z, self.w]
    }

    pub fn normalized(self) -> Self {
        let norm = (self.x * self.x + self.y * self.y + self.z * self.z + self.w * self.w).sqrt();
        if norm == 0.0 {
            Self::IDENTITY
        } else {
            Self {
                x: self.x / norm,
                y: self.y / norm,
                z: self.z / norm,
                w: self.w / norm,
            }
        }
    }

    pub fn multiply(self, other: Self) -> Self {
        Self {
            x: self.w * other.x + self.x * other.w + self.y * other.z - self.z * other.y,
            y: self.w * other.y + self.y * other.w + self.z * other.x - self.x * other.z,
            z: self.w * other.z + self.z * other.w + self.x * other.y - self.y * other.x,
            w: self.w * other.w - self.x * other.x - self.y * other.y - self.z * other.z,
        }
    }

    pub fn conjugate(self) -> Self {
        Self {
            x: -self.x,
            y: -self.y,
            z: -self.z,
            w: self.w,
        }
    }

    /// Rotation vector `angle * normalize(axis)`, as a quaternion.
    pub fn from_angle_axis(angle: f64, axis: [f64; 3]) -> Self {
        let axis_norm = (axis[0] * axis[0] + axis[1] * axis[1] + axis[2] * axis[2]).sqrt();
        if axis_norm == 0.0 {
            return Self::IDENTITY;
        }
        let factor = (angle * 0.5).sin() / axis_norm;
        Self {
            x: axis[0] * factor,
            y: axis[1] * factor,
            z: axis[2] * factor,
            w: (angle * 0.5).cos(),
        }
    }

    /// Shortest-arc rotation vector as SciPy `Rotation.as_rotvec()` returns it.
    pub fn to_rotvec(self) -> [f64; 3] {
        let q = self.normalized();
        let q = if q.w < 0.0 {
            Self {
                x: -q.x,
                y: -q.y,
                z: -q.z,
                w: -q.w,
            }
        } else {
            q
        };
        let sin_half = (q.x * q.x + q.y * q.y + q.z * q.z).sqrt();
        if sin_half < 1e-15 {
            return [0.0, 0.0, 0.0];
        }
        let angle = 2.0 * sin_half.atan2(q.w);
        let factor = angle / sin_half;
        [q.x * factor, q.y * factor, q.z * factor]
    }

    /// Active rotation matrix for `Rotation.from_quat(quat).as_matrix()`.
    pub fn to_matrix(self) -> Mat3 {
        let q = self.normalized();
        let (x, y, z, w) = (q.x, q.y, q.z, q.w);
        Mat3([
            [
                1.0 - 2.0 * (y * y + z * z),
                2.0 * (x * y - z * w),
                2.0 * (x * z + y * w),
            ],
            [
                2.0 * (x * y + z * w),
                1.0 - 2.0 * (x * x + z * z),
                2.0 * (y * z - x * w),
            ],
            [
                2.0 * (x * z - y * w),
                2.0 * (y * z + x * w),
                1.0 - 2.0 * (x * x + y * y),
            ],
        ])
    }
}

/// A 3x3 row-major matrix. Matrices are active rotations: `m * v` rotates a
/// column vector.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Mat3(pub [[f64; 3]; 3]);

impl Mat3 {
    pub fn identity() -> Self {
        Self([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
    }

    pub fn transpose(self) -> Self {
        let mut out = [[0.0; 3]; 3];
        for (row, out_row) in out.iter_mut().enumerate() {
            for (col, cell) in out_row.iter_mut().enumerate() {
                *cell = self.0[col][row];
            }
        }
        Self(out)
    }

    pub fn mul_vec(self, v: [f64; 3]) -> [f64; 3] {
        [
            self.0[0][0] * v[0] + self.0[0][1] * v[1] + self.0[0][2] * v[2],
            self.0[1][0] * v[0] + self.0[1][1] * v[1] + self.0[1][2] * v[2],
            self.0[2][0] * v[0] + self.0[2][1] * v[1] + self.0[2][2] * v[2],
        ]
    }

    pub fn mul_mat(self, other: Self) -> Self {
        let mut out = [[0.0; 3]; 3];
        for (row, out_row) in out.iter_mut().enumerate() {
            for (col, cell) in out_row.iter_mut().enumerate() {
                *cell = (0..3).map(|k| self.0[row][k] * other.0[k][col]).sum();
            }
        }
        Self(out)
    }

    pub fn to_flat(self) -> [f64; 9] {
        let mut out = [0.0; 9];
        for (row, values) in self.0.iter().enumerate() {
            out[row * 3..row * 3 + 3].copy_from_slice(values);
        }
        out
    }
}

/// A 4x4 row-major affine matrix with translation in the last column.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Mat4(pub [[f64; 4]; 4]);

impl Mat4 {
    pub fn identity() -> Self {
        Self([
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ])
    }

    pub fn translation(offset: [f64; 3]) -> Self {
        let mut m = Self::identity();
        m.0[0][3] = offset[0];
        m.0[1][3] = offset[1];
        m.0[2][3] = offset[2];
        m
    }

    pub fn scale(factors: [f64; 3]) -> Self {
        let mut m = Self::identity();
        m.0[0][0] = factors[0];
        m.0[1][1] = factors[1];
        m.0[2][2] = factors[2];
        m
    }

    pub fn from_rotation_translation(rotation: Mat3, translation: [f64; 3]) -> Self {
        let mut m = Self::identity();
        for (row, translation_value) in translation.iter().enumerate() {
            m.0[row][..3].copy_from_slice(&rotation.0[row]);
            m.0[row][3] = *translation_value;
        }
        m
    }

    pub fn mul_mat(self, other: Self) -> Self {
        let mut out = [[0.0; 4]; 4];
        for (row, out_row) in out.iter_mut().enumerate() {
            for (col, cell) in out_row.iter_mut().enumerate() {
                *cell = (0..4).map(|k| self.0[row][k] * other.0[k][col]).sum();
            }
        }
        Self(out)
    }

    pub fn transform_point(self, point: [f64; 3]) -> [f64; 3] {
        [
            self.0[0][0] * point[0]
                + self.0[0][1] * point[1]
                + self.0[0][2] * point[2]
                + self.0[0][3],
            self.0[1][0] * point[0]
                + self.0[1][1] * point[1]
                + self.0[1][2] * point[2]
                + self.0[1][3],
            self.0[2][0] * point[0]
                + self.0[2][1] * point[1]
                + self.0[2][2] * point[2]
                + self.0[2][3],
        ]
    }

    pub fn transform_vector(self, vector: [f64; 3]) -> [f64; 3] {
        [
            self.0[0][0] * vector[0] + self.0[0][1] * vector[1] + self.0[0][2] * vector[2],
            self.0[1][0] * vector[0] + self.0[1][1] * vector[1] + self.0[1][2] * vector[2],
            self.0[2][0] * vector[0] + self.0[2][1] * vector[1] + self.0[2][2] * vector[2],
        ]
    }
}

pub fn norm_slice(values: &[f64]) -> f64 {
    values.iter().map(|v| v * v).sum::<f64>().sqrt()
}

pub fn normalize_slice(values: &[f64], fallback: Option<&[f64]>) -> Vec<f64> {
    let norm = norm_slice(values);
    if norm > 0.0 {
        values.iter().map(|v| v / norm).collect()
    } else if let Some(fb) = fallback {
        fb.to_vec()
    } else {
        vec![0.0; values.len()]
    }
}

pub fn distance_slice(a: &[f64], b: &[f64]) -> f64 {
    let diff: Vec<f64> = a.iter().zip(b).map(|(x, y)| x - y).collect();
    norm_slice(&diff)
}

pub fn cross3(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    Vec3(a).cross(Vec3(b)).0
}

pub fn cross2d(a: [f64; 2], b: [f64; 2]) -> f64 {
    a[0] * b[1] - a[1] * b[0]
}

pub fn poly_line_length(points: &[f64], dim: usize) -> f64 {
    if dim == 0 {
        return 0.0;
    }
    let rows = points.len() / dim;
    let mut total = 0.0;
    for row in 1..rows {
        let mut sum_sq = 0.0;
        for d in 0..dim {
            let diff = points[row * dim + d] - points[(row - 1) * dim + d];
            sum_sq += diff * diff;
        }
        total += sum_sq.sqrt();
    }
    total
}

pub fn angle_of_vector(vector: &[f64]) -> f64 {
    vector[1].atan2(vector[0])
}

pub fn angle_between_vectors(a: &[f64], b: &[f64]) -> f64 {
    let n1 = norm_slice(a);
    let n2 = norm_slice(b);
    if n1 == 0.0 || n2 == 0.0 {
        return 0.0;
    }
    let dot: f64 = a.iter().zip(b).map(|(x, y)| x * y).sum();
    let cos_angle = (dot / (n1 * n2)).clamp(-1.0, 1.0);
    cos_angle.acos()
}

pub fn quaternion_mult(quats: &[[f64; 4]]) -> [f64; 4] {
    if quats.is_empty() {
        return [0.0, 0.0, 0.0, 1.0];
    }
    let mut result = Quat::from_array(quats[0]);
    for next in &quats[1..] {
        result = result.multiply(Quat::from_array(*next));
    }
    result.to_array()
}

pub fn quaternion_from_angle_axis(angle: f64, axis: [f64; 3]) -> [f64; 4] {
    Quat::from_angle_axis(angle, axis).to_array()
}

/// Returns `(angle, axis)` matching the Python wrapper's `as_rotvec` use.
/// An identity rotation returns angle 0 and a NaN axis, like `0.0 / 0.0`.
pub fn angle_axis_from_quaternion(quat: [f64; 4]) -> (f64, [f64; 3]) {
    let rotvec = Quat::from_array(quat).to_rotvec();
    let angle = norm_slice(&rotvec);
    if angle == 0.0 {
        return (0.0, [f64::NAN, f64::NAN, f64::NAN]);
    }
    (
        angle,
        [rotvec[0] / angle, rotvec[1] / angle, rotvec[2] / angle],
    )
}

pub fn rotation_matrix_from_quat(quat: [f64; 4]) -> Mat3 {
    Quat::from_array(quat).to_matrix()
}

pub fn rotation_matrix(angle: f64, axis: [f64; 3]) -> Mat3 {
    Quat::from_angle_axis(angle, axis).to_matrix()
}

pub fn rotate_vectors(
    vectors: &[f64],
    dim: usize,
    angle: f64,
    axis: [f64; 3],
) -> Result<Vec<f64>, CoreError> {
    if dim != 2 && dim != 3 {
        return Err(CoreError::value_error(format!(
            "rotate_vectors supports dimension 2 or 3, got {dim}"
        )));
    }
    if !vectors.len().is_multiple_of(dim) {
        return Err(CoreError::value_error(
            "vector buffer length does not match dimension",
        ));
    }
    let rows = vectors.len() / dim;
    let mut out = vec![0.0; vectors.len()];
    if dim == 2 {
        let c = angle.cos();
        let s = angle.sin();
        for row in 0..rows {
            let x = vectors[row * 2];
            let y = vectors[row * 2 + 1];
            out[row * 2] = x * c - y * s;
            out[row * 2 + 1] = x * s + y * c;
        }
    } else {
        let matrix = rotation_matrix(angle, axis);
        for row in 0..rows {
            let v = [vectors[row * 3], vectors[row * 3 + 1], vectors[row * 3 + 2]];
            let rotated = matrix.mul_vec(v);
            out[row * 3..row * 3 + 3].copy_from_slice(&rotated);
        }
    }
    Ok(out)
}

pub fn rotation_between_vectors(v1: [f64; 3], v2: [f64; 3], right: [f64; 3], up: [f64; 3]) -> Mat3 {
    let atol = DEFAULT_TOL;
    let diff = Vec3(v1).minus(Vec3(v2)).0;
    if norm_slice(&diff) < atol {
        return Mat3::identity();
    }
    let mut axis = cross3(v1, v2);
    if norm_slice(&axis) < atol {
        axis = cross3(v1, right);
    }
    if norm_slice(&axis) < atol {
        axis = cross3(v1, up);
    }
    rotation_matrix(angle_between_vectors(&v1, &v2), axis)
}

pub fn project_along_vector(point: [f64; 3], vector: [f64; 3]) -> [f64; 3] {
    let dot = Vec3(point).dot(Vec3(vector));
    [
        point[0] - vector[0] * dot,
        point[1] - vector[1] * dot,
        point[2] - vector[2] * dot,
    ]
}

pub fn normalize_along_axis_rows(array: &[f64], dim: usize) -> Vec<f64> {
    let rows = array.len().checked_div(dim).unwrap_or(0);
    let mut out = vec![0.0; array.len()];
    for row in 0..rows {
        let slice = &array[row * dim..(row + 1) * dim];
        let norm = norm_slice(slice);
        let divisor = if norm == 0.0 { 1.0 } else { norm };
        for d in 0..dim {
            out[row * dim + d] = slice[d] / divisor;
        }
    }
    out
}

pub fn get_unit_normal(
    v1: [f64; 3],
    v2: [f64; 3],
    tol: f64,
    out: [f64; 3],
    down: [f64; 3],
) -> [f64; 3] {
    let n1 = Vec3(v1).normalized().0;
    let n2 = Vec3(v2).normalized().0;
    let cp = cross3(n1, n2);
    let cp_norm = norm_slice(&cp);
    if cp_norm < tol {
        let new_cp = cross3(cross3(n1, out), n1);
        let new_cp_norm = norm_slice(&new_cp);
        if new_cp_norm < tol {
            down
        } else {
            [
                new_cp[0] / new_cp_norm,
                new_cp[1] / new_cp_norm,
                new_cp[2] / new_cp_norm,
            ]
        }
    } else {
        [cp[0] / cp_norm, cp[1] / cp_norm, cp[2] / cp_norm]
    }
}

pub fn line_intersection(
    line1: ([f64; 2], [f64; 2]),
    line2: ([f64; 2], [f64; 2]),
) -> Result<[f64; 3], CoreError> {
    let det2 = |a: [f64; 2], b: [f64; 2]| a[0] * b[1] - a[1] * b[0];
    let x_diff = [line1.0[0] - line1.1[0], line2.0[0] - line2.1[0]];
    let y_diff = [line1.0[1] - line1.1[1], line2.0[1] - line2.1[1]];
    let div = det2(x_diff, y_diff);
    if div == 0.0 {
        return Err(CoreError::runtime_error("Lines do not intersect"));
    }
    let d = [det2(line1.0, line1.1), det2(line2.0, line2.1)];
    let x = det2(d, x_diff) / div;
    let y = det2(d, y_diff) / div;
    Ok([x, y, 0.0])
}

pub fn find_intersection_single(
    p0: &[f64],
    v0: &[f64],
    p1: &[f64],
    v1: &[f64],
    threshold: f64,
) -> Result<Vec<f64>, CoreError> {
    let dim = p0.len();
    if v0.len() != dim || p1.len() != dim || v1.len() != dim || (dim != 2 && dim != 3) {
        return Err(CoreError::value_error(
            "find_intersection expects matching 2D or 3D vectors",
        ));
    }
    let ratio = if dim == 2 {
        let p1_p0 = [p1[0] - p0[0], p1[1] - p0[1]];
        let numer = cross2d([v1[0], v1[1]], p1_p0);
        let mut denom = cross2d([v1[0], v1[1]], [v0[0], v0[1]]);
        if denom.abs() < threshold {
            denom = f64::INFINITY;
        }
        numer / denom
    } else {
        let p1_p0 = [p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]];
        let cp1 = cross3([v1[0], v1[1], v1[2]], p1_p0);
        let cp2 = cross3([v1[0], v1[1], v1[2]], [v0[0], v0[1], v0[2]]);
        let numer = cp1.iter().map(|x| x * x).sum::<f64>();
        let mut denom = cp1.iter().zip(&cp2).map(|(a, b)| a * b).sum::<f64>();
        if denom.abs() < threshold {
            denom = f64::INFINITY;
        }
        numer / denom
    };
    Ok((0..dim).map(|d| p0[d] + ratio * v0[d]).collect())
}

pub fn closest_point_on_line(a: &[f64], b: &[f64], p: &[f64]) -> Result<Vec<f64>, CoreError> {
    let ab: Vec<f64> = a.iter().zip(b).map(|(x, y)| x - y).collect();
    let pb: Vec<f64> = p.iter().zip(b).map(|(x, y)| x - y).collect();
    let denom: f64 = ab.iter().map(|v| v * v).sum();
    if denom == 0.0 {
        return Err(CoreError::value_error("line endpoints are identical"));
    }
    let t: f64 = (pb.iter().zip(&ab).map(|(x, y)| x * y).sum::<f64>() / denom).clamp(0.0, 1.0);
    Ok(a.iter()
        .zip(b)
        .map(|(av, bv)| t * av + (1.0 - t) * bv)
        .collect())
}

pub fn line_intersects_path(
    start: &[f64],
    end: &[f64],
    path: &[f64],
    dim: usize,
) -> Result<bool, CoreError> {
    if start.len() < 2 || end.len() < 2 || dim < 2 || !path.len().is_multiple_of(dim) {
        return Err(CoreError::value_error("invalid path or line coordinates"));
    }
    let rows = path.len() / dim;
    if rows < 2 {
        return Ok(false);
    }
    let p1 = [start[0], start[1]];
    let q1 = [end[0], end[1]];
    let v1 = [q1[0] - p1[0], q1[1] - p1[1]];
    for row in 0..rows - 1 {
        let p2 = [path[row * dim], path[row * dim + 1]];
        let q2 = [path[(row + 1) * dim], path[(row + 1) * dim + 1]];
        let v2 = [q2[0] - p2[0], q2[1] - p2[1]];
        let p2_p1 = [p2[0] - p1[0], p2[1] - p1[1]];
        let q2_p1 = [q2[0] - p1[0], q2[1] - p1[1]];
        let p1_p2 = [p1[0] - p2[0], p1[1] - p2[1]];
        let q1_p2 = [q1[0] - p2[0], q1[1] - p2[1]];
        let mis1 = cross2d(v1, p2_p1) * cross2d(v1, q2_p1) < 0.0;
        let mis2 = cross2d(v2, p1_p2) * cross2d(v2, q1_p2) < 0.0;
        if mis1 && mis2 {
            return Ok(true);
        }
    }
    Ok(false)
}

/// Axis-aligned boxes: no two share an interior volume. Touching faces count
/// as separate, matching `space_ops.boxes_are_disjoint`.
pub fn boxes_are_disjoint(mins: &[f64], maxs: &[f64], dim: usize) -> Result<bool, CoreError> {
    if dim == 0 || !mins.len().is_multiple_of(dim) || mins.len() != maxs.len() {
        return Err(CoreError::value_error("box arrays have invalid shapes"));
    }
    let n = mins.len() / dim;
    if n < 2 {
        return Ok(true);
    }
    let mut maxs = maxs.to_vec();
    let mut spreads = vec![0.0_f64; dim];
    let mut spread_max = 0.0_f64;
    for d in 0..dim {
        let min_v = (0..n)
            .map(|i| mins[i * dim + d])
            .fold(f64::INFINITY, f64::min);
        let max_v = (0..n)
            .map(|i| maxs[i * dim + d])
            .fold(f64::NEG_INFINITY, f64::max);
        spreads[d] = max_v - min_v;
        spread_max = spread_max.max(spreads[d]);
    }
    let thickness = 1e-6 * spread_max.max(1.0);
    for i in 0..n {
        for d in 0..dim {
            let low = mins[i * dim + d];
            if maxs[i * dim + d] - low < thickness {
                maxs[i * dim + d] = low + thickness;
            }
        }
    }
    // Sweep along the axis with the largest original spread, like Python's argmax.
    let mut axis = 0;
    for d in 1..dim {
        if spreads[d] > spreads[axis] {
            axis = d;
        }
    }
    let mut order: Vec<usize> = (0..n).collect();
    order.sort_by(|&a, &b| {
        mins[a * dim + axis]
            .partial_cmp(&mins[b * dim + axis])
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    let mut first = 0_usize;
    for (index, &box_index) in order.iter().enumerate() {
        let low = &mins[box_index * dim..(box_index + 1) * dim];
        let high = &maxs[box_index * dim..(box_index + 1) * dim];
        while maxs[order[first] * dim + axis] <= low[axis] {
            first += 1;
        }
        for &other in &order[first..index] {
            if (0..dim).all(|d| mins[other * dim + d] < high[d] && maxs[other * dim + d] > low[d]) {
                return Ok(false);
            }
        }
    }
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quaternion_round_trip_and_matrix() {
        let rotvec = [0.21060241, 0.42120481, 0.63180722];
        let quat = Quat::from_array([0.1, 0.2, 0.3, 0.9]);
        let back = quat.to_rotvec();
        for i in 0..3 {
            assert!((back[i] - rotvec[i]).abs() < 1e-7);
        }
        let matrix = quat.to_matrix();
        assert!((matrix.0[0][0] - 0.7263157894736842).abs() < 1e-12);
        assert!(Mat4::identity().transform_point([1.0, 2.0, 3.0]) == [1.0, 2.0, 3.0]);
    }

    #[test]
    fn math_helpers_match_basic_identities() {
        assert_eq!(cross3([1.0, 0.0, 0.0], [0.0, 1.0, 0.0]), [0.0, 0.0, 1.0]);
        assert!((norm_slice(&[3.0, 4.0]) - 5.0).abs() < 1e-12);
        let rotated =
            rotate_vectors(&[1.0, 0.0], 2, std::f64::consts::FRAC_PI_2, [0.0; 3]).unwrap();
        assert!((rotated[0]).abs() < 1e-12 && (rotated[1] - 1.0).abs() < 1e-12);
        assert!(boxes_are_disjoint(&[0.0, 0.0, 2.0, 0.0], &[1.0, 1.0, 3.0, 1.0], 2).unwrap());
    }
}
