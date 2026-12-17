//! Phase 1 PyO3 bindings for space_ops, bezier, color, arrays and guards.

use numpy::{PyArray1, PyReadonlyArray1, PyReadonlyArray2, PyReadwriteArray1};
use phanim_core::error::CoreError;
use phanim_core::{bezier, color, math};
use pyo3::prelude::*;

use crate::bridge::{catch_core, detach_core, vec_from_array1, vec_from_array2};

fn as_vec3(values: &[f64], what: &str) -> Result<[f64; 3], CoreError> {
    if values.len() != 3 {
        return Err(CoreError::value_error(format!("{what} must have length 3")));
    }
    Ok([values[0], values[1], values[2]])
}

fn rows4(values: &[f64], rows: usize, what: &str) -> Result<Vec<[f64; 4]>, CoreError> {
    if values.len() != rows * 4 {
        return Err(CoreError::value_error(format!(
            "{what} must have shape (N, 4)"
        )));
    }
    Ok((0..rows)
        .map(|i| {
            [
                values[i * 4],
                values[i * 4 + 1],
                values[i * 4 + 2],
                values[i * 4 + 3],
            ]
        })
        .collect())
}

// ---------------------------------------------------------------------------
// space_ops

#[pyfunction]
pub fn space_norm(vect: PyReadonlyArray1<'_, f64>) -> f64 {
    math::norm_slice(&vec_from_array1(&vect))
}

#[pyfunction]
pub fn space_get_dist(
    v1: PyReadonlyArray1<'_, f64>,
    v2: PyReadonlyArray1<'_, f64>,
) -> PyResult<f64> {
    let a = vec_from_array1(&v1);
    let b = vec_from_array1(&v2);
    catch_core(|| {
        if a.len() != b.len() {
            return Err(CoreError::value_error("vectors must have the same length"));
        }
        Ok(math::distance_slice(&a, &b))
    })
}

#[pyfunction]
#[pyo3(signature = (vect, fallback=None))]
pub fn space_normalize(
    py: Python<'_>,
    vect: PyReadonlyArray1<'_, f64>,
    fallback: Option<PyReadonlyArray1<'_, f64>>,
) -> PyResult<Py<PyArray1<f64>>> {
    let values = vec_from_array1(&vect);
    let fallback_values = fallback.as_ref().map(vec_from_array1);
    let out = catch_core(|| Ok(math::normalize_slice(&values, fallback_values.as_deref())))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_poly_line_length(points: PyReadonlyArray2<'_, f64>) -> PyResult<f64> {
    let (values, _rows, dim) = vec_from_array2(&points);
    catch_core(|| Ok(math::poly_line_length(&values, dim)))
}

#[pyfunction]
pub fn space_cross(
    py: Python<'_>,
    v1: PyReadonlyArray1<'_, f64>,
    v2: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let a = vec_from_array1(&v1);
    let b = vec_from_array1(&v2);
    let out = catch_core(|| Ok(math::cross3(as_vec3(&a, "v1")?, as_vec3(&b, "v2")?).to_vec()))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_cross_batch(
    py: Python<'_>,
    v1: PyReadonlyArray2<'_, f64>,
    v2: PyReadonlyArray2<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let (a, rows_a, dim_a) = vec_from_array2(&v1);
    let (b, rows_b, dim_b) = vec_from_array2(&v2);
    let out = catch_core(|| {
        if rows_a != rows_b || dim_a != 3 || dim_b != 3 {
            return Err(CoreError::value_error("cross expects two (N, 3) arrays"));
        }
        let mut result = Vec::with_capacity(rows_a * 3);
        for row in 0..rows_a {
            let cross = math::cross3(
                [a[row * 3], a[row * 3 + 1], a[row * 3 + 2]],
                [b[row * 3], b[row * 3 + 1], b[row * 3 + 2]],
            );
            result.extend_from_slice(&cross);
        }
        Ok(result)
    })?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_cross2d_batch(
    py: Python<'_>,
    a: PyReadonlyArray2<'_, f64>,
    b: PyReadonlyArray2<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let (av, rows_a, dim_a) = vec_from_array2(&a);
    let (bv, rows_b, dim_b) = vec_from_array2(&b);
    let out = catch_core(|| {
        if rows_a != rows_b || dim_a != 2 || dim_b != 2 {
            return Err(CoreError::value_error("cross2d expects two (N, 2) arrays"));
        }
        Ok((0..rows_a)
            .map(|row| {
                math::cross2d(
                    [av[row * 2], av[row * 2 + 1]],
                    [bv[row * 2], bv[row * 2 + 1]],
                )
            })
            .collect())
    })?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_quaternion_mult(
    py: Python<'_>,
    quats: PyReadonlyArray2<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let (values, rows, dim) = vec_from_array2(&quats);
    let out = catch_core(|| {
        if dim != 4 {
            return Err(CoreError::value_error("quaternions must have shape (N, 4)"));
        }
        let list = rows4(&values, rows, "quaternions")?;
        Ok(math::quaternion_mult(&list).to_vec())
    })?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_quaternion_from_angle_axis(
    py: Python<'_>,
    angle: f64,
    axis: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let axis_values = vec_from_array1(&axis);
    let out = catch_core(|| {
        Ok(math::quaternion_from_angle_axis(angle, as_vec3(&axis_values, "axis")?).to_vec())
    })?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_angle_axis_from_quaternion(
    py: Python<'_>,
    quat: PyReadonlyArray1<'_, f64>,
) -> PyResult<(f64, Py<PyArray1<f64>>)> {
    let values = vec_from_array1(&quat);
    let (angle, axis) = catch_core(|| {
        if values.len() != 4 {
            return Err(CoreError::value_error("quaternion must have length 4"));
        }
        let q = [values[0], values[1], values[2], values[3]];
        Ok(math::angle_axis_from_quaternion(q))
    })?;
    Ok((angle, PyArray1::from_vec(py, axis.to_vec()).unbind()))
}

#[pyfunction]
pub fn space_quaternion_conjugate(
    py: Python<'_>,
    quat: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let values = vec_from_array1(&quat);
    let out = catch_core(|| {
        if values.len() != 4 {
            return Err(CoreError::value_error("quaternion must have length 4"));
        }
        Ok(vec![-values[0], -values[1], -values[2], values[3]])
    })?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_rotate_vectors(
    py: Python<'_>,
    vectors: PyReadonlyArray2<'_, f64>,
    angle: f64,
    axis: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let (values, _rows, dim) = vec_from_array2(&vectors);
    let axis_values = vec_from_array1(&axis);
    let out = detach_core(py, move || {
        let axis = if dim == 3 {
            as_vec3(&axis_values, "axis")?
        } else {
            [0.0, 0.0, 1.0]
        };
        math::rotate_vectors(&values, dim, angle, axis)
    })?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_rotation_matrix_from_quat(
    py: Python<'_>,
    quat: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let values = vec_from_array1(&quat);
    let out = catch_core(|| {
        if values.len() != 4 {
            return Err(CoreError::value_error("quaternion must have length 4"));
        }
        let matrix = math::rotation_matrix_from_quat([values[0], values[1], values[2], values[3]]);
        Ok(matrix.to_flat().to_vec())
    })?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_rotation_matrix_from_angle_axis(
    py: Python<'_>,
    angle: f64,
    axis: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let axis_values = vec_from_array1(&axis);
    let out = catch_core(|| {
        let matrix = math::rotation_matrix(angle, as_vec3(&axis_values, "axis")?);
        Ok(matrix.to_flat().to_vec())
    })?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn space_rotation_between_vectors(
    py: Python<'_>,
    v1: PyReadonlyArray1<'_, f64>,
    v2: PyReadonlyArray1<'_, f64>,
    right: PyReadonlyArray1<'_, f64>,
    up: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let a = vec_from_array1(&v1);
    let b = vec_from_array1(&v2);
    let r = vec_from_array1(&right);
    let u = vec_from_array1(&up);
    let out = catch_core(|| {
        let matrix = math::rotation_between_vectors(
            as_vec3(&a, "v1")?,
            as_vec3(&b, "v2")?,
            as_vec3(&r, "right")?,
            as_vec3(&u, "up")?,
        );
        Ok(matrix.to_flat().to_vec())
    })?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_angle_of_vector(vector: PyReadonlyArray1<'_, f64>) -> PyResult<f64> {
    let values = vec_from_array1(&vector);
    catch_core(|| {
        if values.len() < 2 {
            return Err(CoreError::value_error(
                "vector needs at least two components",
            ));
        }
        Ok(math::angle_of_vector(&values))
    })
}

#[pyfunction]
pub fn space_angle_between_vectors(
    v1: PyReadonlyArray1<'_, f64>,
    v2: PyReadonlyArray1<'_, f64>,
) -> PyResult<f64> {
    let a = vec_from_array1(&v1);
    let b = vec_from_array1(&v2);
    catch_core(|| {
        if a.len() != b.len() {
            return Err(CoreError::value_error("vectors must have the same length"));
        }
        Ok(math::angle_between_vectors(&a, &b))
    })
}

#[pyfunction]
pub fn space_project_along_vector(
    py: Python<'_>,
    point: PyReadonlyArray1<'_, f64>,
    vector: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let p = vec_from_array1(&point);
    let v = vec_from_array1(&vector);
    let out = catch_core(|| {
        Ok(math::project_along_vector(as_vec3(&p, "point")?, as_vec3(&v, "vector")?).to_vec())
    })?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_normalize_along_axis_rows(
    py: Python<'_>,
    array: PyReadonlyArray2<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let (values, _rows, dim) = vec_from_array2(&array);
    let out = detach_core(py, move || {
        Ok(math::normalize_along_axis_rows(&values, dim))
    })?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
#[pyo3(signature = (v1, v2, tol, out, down))]
pub fn space_get_unit_normal(
    py: Python<'_>,
    v1: PyReadonlyArray1<'_, f64>,
    v2: PyReadonlyArray1<'_, f64>,
    tol: f64,
    out: PyReadonlyArray1<'_, f64>,
    down: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let a = vec_from_array1(&v1);
    let b = vec_from_array1(&v2);
    let o = vec_from_array1(&out);
    let d = vec_from_array1(&down);
    let result = catch_core(|| {
        Ok(math::get_unit_normal(
            as_vec3(&a, "v1")?,
            as_vec3(&b, "v2")?,
            tol,
            as_vec3(&o, "out")?,
            as_vec3(&d, "down")?,
        )
        .to_vec())
    })?;
    Ok(PyArray1::from_vec(py, result).unbind())
}

#[pyfunction]
pub fn space_line_intersection(
    py: Python<'_>,
    line1: PyReadonlyArray2<'_, f64>,
    line2: PyReadonlyArray2<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let (a, rows_a, dim_a) = vec_from_array2(&line1);
    let (b, rows_b, dim_b) = vec_from_array2(&line2);
    let out = catch_core(|| {
        if rows_a != 2 || rows_b != 2 || dim_a < 2 || dim_b < 2 {
            return Err(CoreError::value_error("line needs two points"));
        }
        let line1 = ([a[0], a[1]], [a[dim_a], a[dim_a + 1]]);
        let line2 = ([b[0], b[1]], [b[dim_b], b[dim_b + 1]]);
        Ok(math::line_intersection(line1, line2)?.to_vec())
    })?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_find_intersection(
    py: Python<'_>,
    p0: PyReadonlyArray1<'_, f64>,
    v0: PyReadonlyArray1<'_, f64>,
    p1: PyReadonlyArray1<'_, f64>,
    v1: PyReadonlyArray1<'_, f64>,
    threshold: f64,
) -> PyResult<Py<PyArray1<f64>>> {
    let a = vec_from_array1(&p0);
    let av = vec_from_array1(&v0);
    let b = vec_from_array1(&p1);
    let bv = vec_from_array1(&v1);
    let out = catch_core(|| math::find_intersection_single(&a, &av, &b, &bv, threshold))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_closest_point_on_line(
    py: Python<'_>,
    a: PyReadonlyArray1<'_, f64>,
    b: PyReadonlyArray1<'_, f64>,
    p: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let av = vec_from_array1(&a);
    let bv = vec_from_array1(&b);
    let pv = vec_from_array1(&p);
    let out = catch_core(|| math::closest_point_on_line(&av, &bv, &pv))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn space_line_intersects_path(
    start: PyReadonlyArray1<'_, f64>,
    end: PyReadonlyArray1<'_, f64>,
    path: PyReadonlyArray2<'_, f64>,
) -> PyResult<bool> {
    let s = vec_from_array1(&start);
    let e = vec_from_array1(&end);
    let (p, _rows, dim) = vec_from_array2(&path);
    catch_core(|| math::line_intersects_path(&s, &e, &p, dim))
}

#[pyfunction]
pub fn space_boxes_are_disjoint(
    mins: PyReadonlyArray2<'_, f64>,
    maxs: PyReadonlyArray2<'_, f64>,
) -> PyResult<bool> {
    let (a, rows_a, dim_a) = vec_from_array2(&mins);
    let (b, rows_b, dim_b) = vec_from_array2(&maxs);
    catch_core(|| {
        if rows_a != rows_b || dim_a != dim_b {
            return Err(CoreError::value_error(
                "box arrays must have the same shape",
            ));
        }
        math::boxes_are_disjoint(&a, &b, dim_a)
    })
}

// ---------------------------------------------------------------------------
// bezier

#[pyfunction]
pub fn bezier_interpolate_flat(
    py: Python<'_>,
    start: PyReadonlyArray1<'_, f64>,
    end: PyReadonlyArray1<'_, f64>,
    alpha: f64,
) -> PyResult<Py<PyArray1<f64>>> {
    let s = vec_from_array1(&start);
    let e = vec_from_array1(&end);
    let out = catch_core(|| bezier::interpolate_flat(&s, &e, alpha))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn bezier_interpolate_arrays(
    py: Python<'_>,
    start: PyReadonlyArray1<'_, f64>,
    end: PyReadonlyArray1<'_, f64>,
    alpha: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let s = vec_from_array1(&start);
    let e = vec_from_array1(&end);
    let a = vec_from_array1(&alpha);
    let out = catch_core(|| bezier::interpolate_arrays(&s, &e, &a))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn bezier_mid_flat(
    py: Python<'_>,
    start: PyReadonlyArray1<'_, f64>,
    end: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let s = vec_from_array1(&start);
    let e = vec_from_array1(&end);
    let out = catch_core(|| bezier::mid_flat(&s, &e))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn bezier_inverse_flat(
    py: Python<'_>,
    start: PyReadonlyArray1<'_, f64>,
    end: PyReadonlyArray1<'_, f64>,
    value: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let s = vec_from_array1(&start);
    let e = vec_from_array1(&end);
    let v = vec_from_array1(&value);
    let out = catch_core(|| bezier::inverse_interpolate_flat(&s, &e, &v))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn bezier_eval_flat(
    py: Python<'_>,
    points: PyReadonlyArray2<'_, f64>,
    t: f64,
) -> PyResult<Py<PyArray1<f64>>> {
    let (values, _rows, dim) = vec_from_array2(&points);
    let out = catch_core(|| bezier::bezier_eval(&values, dim, t))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn bezier_partial(
    py: Python<'_>,
    points: PyReadonlyArray2<'_, f64>,
    a: f64,
    b: f64,
) -> PyResult<Py<PyArray1<f64>>> {
    let (values, _rows, dim) = vec_from_array2(&points);
    let out = catch_core(|| bezier::partial_bezier_points(&values, dim, a, b))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn bezier_partial_quadratic(
    py: Python<'_>,
    points: PyReadonlyArray2<'_, f64>,
    a: f64,
    b: f64,
) -> PyResult<Py<PyArray1<f64>>> {
    let (values, _rows, dim) = vec_from_array2(&points);
    let out = catch_core(|| bezier::partial_quadratic_bezier_points(&values, dim, a, b))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn bezier_arc(py: Python<'_>, angle: f64, n_components: usize) -> PyResult<Py<PyArray1<f64>>> {
    let out = bezier::quadratic_bezier_points_for_arc(angle, n_components);
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn bezier_approx_handles(
    py: Python<'_>,
    points: PyReadonlyArray2<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let (values, _rows, dim) = vec_from_array2(&points);
    let out = catch_core(|| bezier::approx_smooth_quadratic_bezier_handles(&values, dim))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

// ---------------------------------------------------------------------------
// color

#[pyfunction]
pub fn color_hex_to_rgb(py: Python<'_>, hex_code: &str) -> PyResult<Py<PyArray1<f64>>> {
    let out = catch_core(|| Ok(color::hex_to_rgb(hex_code)?.to_vec()))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn color_rgb_to_hex(rgb: PyReadonlyArray1<'_, f64>) -> PyResult<String> {
    let values = vec_from_array1(&rgb);
    catch_core(|| color::rgb_to_hex(as_vec3(&values, "rgb")?))
}

#[pyfunction]
pub fn color_rgb_to_hsv(
    py: Python<'_>,
    rgb: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let values = vec_from_array1(&rgb);
    let out = catch_core(|| Ok(color::rgb_to_hsv(as_vec3(&values, "rgb")?).to_vec()))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn color_hsv_to_rgb(
    py: Python<'_>,
    hsv: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let values = vec_from_array1(&hsv);
    let out = catch_core(|| Ok(color::hsv_to_rgb(as_vec3(&values, "hsv")?).to_vec()))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn color_resample(
    py: Python<'_>,
    colors: PyReadonlyArray2<'_, f64>,
    count: usize,
) -> PyResult<Py<PyArray1<f64>>> {
    let (values, rows, dim) = vec_from_array2(&colors);
    let out = catch_core(|| color::resample_colors(&values, rows, dim, count))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

#[pyfunction]
pub fn color_lookup(
    py: Python<'_>,
    rgbas: PyReadonlyArray2<'_, f64>,
    values: PyReadonlyArray1<'_, f64>,
) -> PyResult<Py<PyArray1<f64>>> {
    let (colors, rows, dim) = vec_from_array2(&rgbas);
    if dim != 4 {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "colormap must have shape (N, 4)",
        ));
    }
    let lookup = vec_from_array1(&values);
    let out = catch_core(|| color::colormap_lookup(&colors, rows, &lookup))?;
    Ok(PyArray1::from_vec(py, out).unbind())
}

// ---------------------------------------------------------------------------
// array bridge helpers and guard tests

/// Read a 1D float64 array without copying it into Python objects.
#[pyfunction]
pub fn array_sum_squares(array: PyReadonlyArray1<'_, f64>) -> f64 {
    array.as_array().iter().map(|v| v * v).sum()
}

/// Write into an existing 1D float64 NumPy buffer in place.
#[pyfunction]
pub fn array_add_inplace(mut array: PyReadwriteArray1<'_, f64>, value: f64) -> PyResult<()> {
    let slice = array
        .as_slice_mut()
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    for item in slice.iter_mut() {
        *item += value;
    }
    Ok(())
}

/// Create a NumPy array from a Rust-owned vector.
#[pyfunction]
pub fn array_linspace(
    py: Python<'_>,
    start: f64,
    stop: f64,
    count: usize,
) -> PyResult<Py<PyArray1<f64>>> {
    let values = phanim_core::implicit::linspace(start, stop, count);
    Ok(PyArray1::from_vec(py, values).unbind())
}

/// Release the GIL while doing a small deterministic loop (GIL smoke test).
#[pyfunction]
pub fn gil_check_spin(py: Python<'_>, count: u64) -> u64 {
    catch_core(|| {
        Ok(py.detach(move || {
            let mut acc = 0_u64;
            for value in 0..count {
                acc = acc.wrapping_add(value);
            }
            std::hint::black_box(acc)
        }))
    })
    .unwrap_or(0)
}

/// Intentional panic to test the FFI catch_unwind boundary.
#[pyfunction]
pub fn test_panic() -> PyResult<()> {
    catch_core(|| {
        panic!("intentional panic for FFI guard test");
    })
}
