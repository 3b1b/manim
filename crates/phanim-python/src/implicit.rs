//! PyO3 bindings for the implicit-surface marching-cubes kernel.

use numpy::{PyArray1, PyReadonlyArray1};
use phanim_core::error::CoreError;
use phanim_core::implicit::{linspace, marching_cubes, mesh_key};
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use crate::bridge::{array1_from_vec, catch_core, detach_core, vec_from_array1};
use crate::expr::ExprProgram;

type Range = (f64, f64);
type Resolution = (usize, usize, usize);
type GridAxes = (Vec<f64>, Vec<f64>, Vec<f64>);

fn grid_setup(
    x_range: Range,
    y_range: Range,
    z_range: Range,
    resolution: Resolution,
) -> Result<GridAxes, CoreError> {
    let (nx, ny, nz) = resolution;
    if nx < 2 || ny < 2 || nz < 2 {
        return Err(CoreError::value_error(
            "resolution must be at least 2 along each axis",
        ));
    }
    Ok((
        linspace(x_range.0, x_range.1, nx),
        linspace(y_range.0, y_range.1, ny),
        linspace(z_range.0, z_range.1, nz),
    ))
}

fn validate_field_length(len: usize, resolution: Resolution) -> Result<(), CoreError> {
    let (nx, ny, nz) = resolution;
    let expected = nx
        .checked_mul(ny)
        .and_then(|v| v.checked_mul(nz))
        .ok_or_else(|| CoreError::value_error("grid resolution overflows"))?;
    if len != expected {
        return Err(CoreError::value_error(format!(
            "field has {len} values, expected {nx}*{ny}*{nz} = {expected}"
        )));
    }
    Ok(())
}

fn key_bytes(py: Python<'_>, key: [u8; 16]) -> Py<PyBytes> {
    PyBytes::new(py, &key).unbind()
}

fn points_array(py: Python<'_>, points: Vec<[f32; 3]>) -> Py<PyArray1<f32>> {
    let mut flat = Vec::with_capacity(points.len() * 3);
    for point in points {
        flat.extend_from_slice(&point);
    }
    array1_from_vec(py, flat).unbind()
}

/// Sample a compiled `func(x, y, z)` program on the grid, subtract the level,
/// and return the flat float64 field plus its mesh-cache key.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn implicit_sample_compiled(
    py: Python<'_>,
    program: &Bound<'_, ExprProgram>,
    bindings: Vec<f64>,
    x_range: Range,
    y_range: Range,
    z_range: Range,
    resolution: Resolution,
    level: f64,
) -> PyResult<(Py<PyArray1<f64>>, Py<PyBytes>)> {
    let (xs, ys, zs) = catch_core(|| grid_setup(x_range, y_range, z_range, resolution))?;
    let expr = program.borrow().program.clone();
    let (field, key) = detach_core(py, move || {
        let mut values = expr
            .eval_grid(&xs, &ys, &zs, &bindings)
            .map_err(CoreError::value_error)?;
        for value in &mut values {
            *value -= level;
        }
        let key = mesh_key(&values, x_range, y_range, z_range, resolution);
        Ok((values, key))
    })?;
    let output = array1_from_vec(py, field).unbind();
    Ok((output, key_bytes(py, key)))
}

/// Run marching cubes on a flat field and return flat float32 triangle points.
#[pyfunction]
pub fn implicit_mesh_only(
    py: Python<'_>,
    field: PyReadonlyArray1<'_, f64>,
    x_range: Range,
    y_range: Range,
    z_range: Range,
    resolution: Resolution,
) -> PyResult<Py<PyArray1<f32>>> {
    let values = vec_from_array1(&field);
    let points = detach_core(py, move || {
        let (xs, ys, zs) = grid_setup(x_range, y_range, z_range, resolution)?;
        validate_field_length(values.len(), resolution)?;
        let (nx, ny, nz) = resolution;
        Ok(marching_cubes(&values, nx, ny, nz, &xs, &ys, &zs))
    })?;
    Ok(points_array(py, points))
}

/// Run marching cubes on a flat field and return points and the cache key.
#[pyfunction]
pub fn implicit_mesh_field(
    py: Python<'_>,
    field: PyReadonlyArray1<'_, f64>,
    x_range: Range,
    y_range: Range,
    z_range: Range,
    resolution: Resolution,
) -> PyResult<(Py<PyArray1<f32>>, Py<PyBytes>)> {
    let values = vec_from_array1(&field);
    let (points, key) = detach_core(py, move || {
        let (xs, ys, zs) = grid_setup(x_range, y_range, z_range, resolution)?;
        validate_field_length(values.len(), resolution)?;
        let (nx, ny, nz) = resolution;
        let points = marching_cubes(&values, nx, ny, nz, &xs, &ys, &zs);
        let key = mesh_key(&values, x_range, y_range, z_range, resolution);
        Ok((points, key))
    })?;
    Ok((points_array(py, points), key_bytes(py, key)))
}

/// Compute the mesh-cache key for a flat field (used by differential tests).
#[pyfunction]
pub fn implicit_mesh_key(
    py: Python<'_>,
    field: PyReadonlyArray1<'_, f64>,
    x_range: Range,
    y_range: Range,
    z_range: Range,
    resolution: Resolution,
) -> PyResult<Py<PyBytes>> {
    let values = vec_from_array1(&field);
    let key = detach_core(py, move || {
        validate_field_length(values.len(), resolution)?;
        Ok(mesh_key(&values, x_range, y_range, z_range, resolution))
    })?;
    Ok(key_bytes(py, key))
}
