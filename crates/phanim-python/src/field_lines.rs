//! PyO3 bindings for field-line tracing (`FieldLinesState`).

use numpy::{PyArray1, PyArrayMethods, PyReadonlyArray1, PyReadonlyArray2};
use phanim_core::error::CoreError;
use phanim_core::field_lines::{AffineMapping, FieldTraceConfig, TraceOutput, trace_field_lines};
use pyo3::prelude::*;

use crate::bridge::{array1_from_vec, catch_core, detach_core, vec_from_array1, vec_from_array2};
use crate::expr::ExprProgram;

type TraceArrays = (Vec<Py<PyArray1<f64>>>, Vec<Py<PyArray1<f64>>>);

#[pyclass]
pub struct FieldLinesState {
    config: FieldTraceConfig,
    affine: AffineMapping,
}

fn points_from_array(points: &PyReadonlyArray2<'_, f64>) -> Result<Vec<[f64; 3]>, CoreError> {
    let (values, rows, dim) = vec_from_array2(points);
    if dim != 3 {
        return Err(CoreError::value_error(format!(
            "points must have shape (N, 3), got ({rows}, {dim})"
        )));
    }
    Ok((0..rows)
        .map(|row| [values[row * 3], values[row * 3 + 1], values[row * 3 + 2]])
        .collect())
}

fn make_config(
    quality_is_fast: bool,
    step_size: f64,
    max_steps: usize,
    max_length: Option<f64>,
    min_magnitude: f64,
    range_low: &PyReadonlyArray1<'_, f64>,
    range_high: &PyReadonlyArray1<'_, f64>,
) -> FieldTraceConfig {
    FieldTraceConfig {
        quality_is_fast,
        step_size,
        max_steps,
        max_length,
        min_magnitude,
        range_low: vec_from_array1(range_low),
        range_high: vec_from_array1(range_high),
    }
}

#[allow(clippy::too_many_arguments)]
fn make_affine(
    basis_t: &PyReadonlyArray2<'_, f64>,
    pinv_t: &PyReadonlyArray2<'_, f64>,
    point_offset: &PyReadonlyArray1<'_, f64>,
    coord_offset: &PyReadonlyArray1<'_, f64>,
) -> Result<AffineMapping, CoreError> {
    let (basis, dim, basis_cols) = vec_from_array2(basis_t);
    let (pinv, pinv_rows, pinv_cols) = vec_from_array2(pinv_t);
    if basis_cols != 3 || pinv_rows != 3 || pinv_cols != dim {
        return Err(CoreError::value_error(format!(
            "affine matrix shapes ({dim}, {basis_cols}) and ({pinv_rows}, {pinv_cols}) are not compatible"
        )));
    }
    let point_offset_values = vec_from_array1(point_offset);
    if point_offset_values.len() != 3 {
        return Err(CoreError::value_error("point_offset must have length 3"));
    }
    let point_offset = [
        point_offset_values[0],
        point_offset_values[1],
        point_offset_values[2],
    ];
    let coord_offset = vec_from_array1(coord_offset);
    AffineMapping::new(dim, basis, pinv, point_offset, coord_offset).map_err(CoreError::value_error)
}

impl FieldLinesState {
    #[allow(clippy::too_many_arguments)]
    fn from_parts(
        quality_is_fast: bool,
        step_size: f64,
        max_steps: usize,
        max_length: Option<f64>,
        min_magnitude: f64,
        range_low: &PyReadonlyArray1<'_, f64>,
        range_high: &PyReadonlyArray1<'_, f64>,
        basis_t: &PyReadonlyArray2<'_, f64>,
        pinv_t: &PyReadonlyArray2<'_, f64>,
        point_offset: &PyReadonlyArray1<'_, f64>,
        coord_offset: &PyReadonlyArray1<'_, f64>,
    ) -> PyResult<Self> {
        catch_core(|| {
            let config = make_config(
                quality_is_fast,
                step_size,
                max_steps,
                max_length,
                min_magnitude,
                range_low,
                range_high,
            );
            let affine = make_affine(basis_t, pinv_t, point_offset, coord_offset)?;
            if affine.dim != config.range_low.len() {
                return Err(CoreError::value_error(
                    "coordinate dimension does not match range arrays",
                ));
            }
            Ok(Self { config, affine })
        })
    }
}

fn output_to_arrays(py: Python<'_>, output: TraceOutput) -> TraceArrays {
    let paths = output
        .paths
        .into_iter()
        .map(|path| {
            let mut flat = Vec::with_capacity(path.len() * 3);
            for point in path {
                flat.extend_from_slice(&point);
            }
            array1_from_vec(py, flat).unbind()
        })
        .collect();
    let magnitudes = output
        .magnitudes
        .into_iter()
        .map(|values| array1_from_vec(py, values).unbind())
        .collect();
    (paths, magnitudes)
}

#[pymethods]
impl FieldLinesState {
    #[new]
    #[allow(clippy::too_many_arguments)]
    fn new(
        quality_is_fast: bool,
        step_size: f64,
        max_steps: usize,
        max_length: Option<f64>,
        min_magnitude: f64,
        range_low: PyReadonlyArray1<'_, f64>,
        range_high: PyReadonlyArray1<'_, f64>,
        basis_t: PyReadonlyArray2<'_, f64>,
        pinv_t: PyReadonlyArray2<'_, f64>,
        point_offset: PyReadonlyArray1<'_, f64>,
        coord_offset: PyReadonlyArray1<'_, f64>,
    ) -> PyResult<Self> {
        Self::from_parts(
            quality_is_fast,
            step_size,
            max_steps,
            max_length,
            min_magnitude,
            &range_low,
            &range_high,
            &basis_t,
            &pinv_t,
            &point_offset,
            &coord_offset,
        )
    }

    #[allow(clippy::too_many_arguments)]
    fn configure(
        &mut self,
        quality_is_fast: bool,
        step_size: f64,
        max_steps: usize,
        max_length: Option<f64>,
        min_magnitude: f64,
        range_low: PyReadonlyArray1<'_, f64>,
        range_high: PyReadonlyArray1<'_, f64>,
        basis_t: PyReadonlyArray2<'_, f64>,
        pinv_t: PyReadonlyArray2<'_, f64>,
        point_offset: PyReadonlyArray1<'_, f64>,
        coord_offset: PyReadonlyArray1<'_, f64>,
    ) -> PyResult<()> {
        let next = Self::from_parts(
            quality_is_fast,
            step_size,
            max_steps,
            max_length,
            min_magnitude,
            &range_low,
            &range_high,
            &basis_t,
            &pinv_t,
            &point_offset,
            &coord_offset,
        )?;
        self.config = next.config;
        self.affine = next.affine;
        Ok(())
    }

    #[pyo3(signature = (program, bindings, initial_points, signs, step_abs_override=None))]
    fn trace_compiled(
        &self,
        py: Python<'_>,
        program: &Bound<'_, ExprProgram>,
        bindings: Vec<f64>,
        initial_points: PyReadonlyArray2<'_, f64>,
        signs: PyReadonlyArray1<'_, f64>,
        step_abs_override: Option<f64>,
    ) -> PyResult<TraceArrays> {
        let initial = catch_core(|| points_from_array(&initial_points))?;
        let signs = vec_from_array1(&signs);
        let config = self.config.clone();
        let affine = self.affine.clone();
        let expr = program.borrow().program.clone();
        let output = detach_core(py, move || {
            let mut evaluator =
                |coords: &[f64], dim: usize| expr.eval_vector_field(coords, dim, &bindings);
            trace_field_lines(
                &initial,
                &signs,
                &config,
                &affine,
                &mut evaluator,
                step_abs_override,
            )
            .map_err(CoreError::value_error)
        })?;
        Ok(output_to_arrays(py, output))
    }

    #[pyo3(signature = (callable, initial_points, signs, step_abs_override=None))]
    fn trace_callback(
        &self,
        py: Python<'_>,
        callable: &Bound<'_, PyAny>,
        initial_points: PyReadonlyArray2<'_, f64>,
        signs: PyReadonlyArray1<'_, f64>,
        step_abs_override: Option<f64>,
    ) -> PyResult<TraceArrays> {
        let initial = catch_core(|| points_from_array(&initial_points))?;
        let signs = vec_from_array1(&signs);
        let config = self.config.clone();
        let affine = self.affine.clone();
        let output = catch_core(|| {
            trace_field_lines(
                &initial,
                &signs,
                &config,
                &affine,
                &mut |coords: &[f64], dim: usize| {
                    let rows = coords.len() / dim;
                    let flat = PyArray1::from_vec(py, coords.to_vec());
                    let array = flat.reshape([rows, dim]).map_err(|e| e.to_string())?;
                    let result = callable.call1((array,)).map_err(|e| e.to_string())?;
                    let readonly: PyReadonlyArray2<'_, f64> = result
                        .extract()
                        .map_err(|e| format!("field callback must return a 2D float array: {e}"))?;
                    let (values, got_rows, got_dim) = vec_from_array2(&readonly);
                    if got_rows != rows || got_dim != dim {
                        return Err(format!(
                            "field callback returned shape ({got_rows}, {got_dim}), expected ({rows}, {dim})"
                        ));
                    }
                    Ok(values)
                },
                step_abs_override,
            )
            .map_err(CoreError::value_error)
        })?;
        Ok(output_to_arrays(py, output))
    }
}
