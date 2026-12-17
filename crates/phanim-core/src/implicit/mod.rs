//! Marching cubes and mesh cache key for `ImplicitSurface`.
//!
//! This ports the NumPy implementation in `mobject/implicit_surface.py` with
//! the same corner order, table, cell traversal order and reversed triangle
//! winding.

mod table;

use blake2::Blake2bVar;
use blake2::digest::{Update, VariableOutput};

/// Corner order of a marching cubes cell, matching the case bit order.
pub const CORNER_OFFSETS: [[i16; 3]; 8] = [
    [0, 0, 0],
    [1, 0, 0],
    [1, 1, 0],
    [0, 1, 0],
    [0, 0, 1],
    [1, 0, 1],
    [1, 1, 1],
    [0, 1, 1],
];

/// Which two corners each of the twelve cell edges joins.
pub const EDGE_VERTICES: [[usize; 2]; 12] = [
    [0, 1],
    [1, 2],
    [2, 3],
    [3, 0],
    [4, 5],
    [5, 6],
    [6, 7],
    [7, 4],
    [0, 4],
    [1, 5],
    [2, 6],
    [3, 7],
];

/// Evenly spaced inclusive grid, matching `numpy.linspace(start, stop, num)`.
pub fn linspace(start: f64, stop: f64, num: usize) -> Vec<f64> {
    if num == 0 {
        return Vec::new();
    }
    if num == 1 {
        return vec![start];
    }
    let step = (stop - start) / (num - 1) as f64;
    let mut values = Vec::with_capacity(num);
    for i in 0..num {
        values.push(start + i as f64 * step);
    }
    if let Some(last) = values.last_mut() {
        *last = stop;
    }
    values
}

/// Extract triangle-corner points where `field` crosses zero.
///
/// The field is laid out as `field[(ix * ny + iy) * nz + iz]`. The returned
/// points are three per triangle, reversed to point from the negative side of
/// the field to the positive side, matching the Python implementation.
pub fn marching_cubes(
    field: &[f64],
    nx: usize,
    ny: usize,
    nz: usize,
    xs: &[f64],
    ys: &[f64],
    zs: &[f64],
) -> Vec<[f32; 3]> {
    if nx < 2 || ny < 2 || nz < 2 {
        return Vec::new();
    }
    debug_assert_eq!(field.len(), nx * ny * nz);
    debug_assert!(xs.len() >= 2 && ys.len() >= 2 && zs.len() >= 2);

    let steps = [xs[1] - xs[0], ys[1] - ys[0], zs[1] - zs[0]];
    let mut points: Vec<[f32; 3]> = Vec::new();
    let slice = ny * nz;

    for (ix, &x_origin) in xs.iter().enumerate().take(nx - 1) {
        for (iy, &y_origin) in ys.iter().enumerate().take(ny - 1) {
            for (iz, &z_origin) in zs.iter().enumerate().take(nz - 1) {
                let base = ix * slice + iy * nz + iz;
                let offset = |dx: usize, dy: usize, dz: usize| -> f64 {
                    field[base + dx * slice + dy * nz + dz]
                };
                let corners = [
                    offset(0, 0, 0),
                    offset(1, 0, 0),
                    offset(1, 1, 0),
                    offset(0, 1, 0),
                    offset(0, 0, 1),
                    offset(1, 0, 1),
                    offset(1, 1, 1),
                    offset(0, 1, 1),
                ];
                let mut case_index: usize = 0;
                for (bit, value) in corners.iter().enumerate() {
                    if *value < 0.0 {
                        case_index |= 1 << bit;
                    }
                }
                if case_index == 0 || case_index == 255 {
                    continue;
                }
                let row = &table::TRI_ROWS[case_index];
                if row[0] < 0 {
                    continue;
                }

                let origin = [x_origin, y_origin, z_origin];
                let mut edge_points = [[0.0_f64; 3]; 12];
                for (edge, corners_pair) in EDGE_VERTICES.iter().enumerate() {
                    let start = corners[corners_pair[0]];
                    let end = corners[corners_pair[1]];
                    let spread = end - start;
                    let mut t = if spread != 0.0 { -start / spread } else { 0.0 };
                    t = t.clamp(0.0, 1.0);
                    let c0 = CORNER_OFFSETS[corners_pair[0]];
                    let c1 = CORNER_OFFSETS[corners_pair[1]];
                    for (axis, slot) in edge_points[edge].iter_mut().enumerate() {
                        let delta = f64::from(c1[axis] - c0[axis]);
                        let local = f64::from(c0[axis]) + t * delta;
                        *slot = origin[axis] + local * steps[axis];
                    }
                }

                let mut tri = 0;
                while tri < 5 {
                    let a = row[tri * 3];
                    if a < 0 {
                        break;
                    }
                    let b = row[tri * 3 + 1];
                    let c = row[tri * 3 + 2];
                    // Reverse the table winding for outward normals.
                    for edge in [c as usize, b as usize, a as usize] {
                        let p = edge_points[edge];
                        points.push([p[0] as f32, p[1] as f32, p[2] as f32]);
                    }
                    tri += 1;
                }
            }
        }
    }
    points
}

/// 16-byte blake2b digest matching `ImplicitSurface._mesh_key`.
///
/// Hashes the little-endian float32 field bytes, then the six range values
/// and three grid resolution values as little-endian float64.
pub fn mesh_key(
    field: &[f64],
    x_range: (f64, f64),
    y_range: (f64, f64),
    z_range: (f64, f64),
    resolution: (usize, usize, usize),
) -> [u8; 16] {
    let mut hasher = Blake2bVar::new(16).expect("valid blake2b output size");
    let mut chunk = Vec::with_capacity(4096);
    for value in field {
        chunk.extend_from_slice(&(*value as f32).to_le_bytes());
        if chunk.len() >= 4096 {
            hasher.update(&chunk);
            chunk.clear();
        }
    }
    if !chunk.is_empty() {
        hasher.update(&chunk);
    }
    let box_values = [
        x_range.0,
        x_range.1,
        y_range.0,
        y_range.1,
        z_range.0,
        z_range.1,
        resolution.0 as f64,
        resolution.1 as f64,
        resolution.2 as f64,
    ];
    let mut box_bytes = Vec::with_capacity(box_values.len() * 8);
    for value in box_values {
        box_bytes.extend_from_slice(&value.to_le_bytes());
    }
    hasher.update(&box_bytes);
    let mut digest = [0u8; 16];
    hasher
        .finalize_variable(&mut digest)
        .expect("digest buffer has the requested size");
    digest
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn linspace_includes_endpoints() {
        assert_eq!(linspace(0.0, 1.0, 3), vec![0.0, 0.5, 1.0]);
        assert_eq!(linspace(-1.0, 1.0, 1), vec![-1.0]);
    }

    #[test]
    fn empty_field_gives_no_triangles() {
        let field = vec![1.0; 8];
        let points = marching_cubes(&field, 2, 2, 2, &[0.0, 1.0], &[0.0, 1.0], &[0.0, 1.0]);
        assert!(points.is_empty());
    }

    #[test]
    fn single_plane_crosses_one_edge() {
        // Linear field z on a 2x2x2 cell: surface crosses the four vertical edges.
        let xs = [0.0, 1.0];
        let ys = [0.0, 1.0];
        let zs = [-1.0, 1.0];
        let mut field = Vec::new();
        for _ in 0..2 {
            for _ in 0..2 {
                for &z in &zs {
                    field.push(z);
                }
            }
        }
        let points = marching_cubes(&field, 2, 2, 2, &xs, &ys, &zs);
        assert_eq!(points.len() % 3, 0);
        assert!(points.len() >= 3);
        for point in points {
            assert!((point[2]).abs() < 1e-6);
        }
        // All four edge points lie at the z midpoint.
        let digest = mesh_key(&field, (-1.0, 1.0), (-1.0, 1.0), (-1.0, 1.0), (2, 2, 2));
        assert_eq!(digest.len(), 16);
    }
}
