//! PyO3 wrapper for `phanim-expr` programs.

use numpy::{PyReadonlyArray1, PyReadonlyArray2};
use phanim_core::error::CoreError;
use phanim_expr::ExprProgram as CoreProgram;
use pyo3::prelude::*;

use crate::bridge::{array1_from_vec, catch_string, detach_core, vec_from_array1, vec_from_array2};

#[pyclass]
pub struct ExprProgram {
    pub(crate) program: CoreProgram,
}

#[pymethods]
impl ExprProgram {
    #[new]
    fn new(source: &str) -> PyResult<Self> {
        let program = catch_string(|| CoreProgram::from_json(source))?;
        Ok(Self { program })
    }

    fn param_names(&self) -> Vec<String> {
        self.program.params().to_vec()
    }

    fn param_count(&self) -> usize {
        self.program.params().len()
    }

    fn binding_count(&self) -> usize {
        self.program.binding_count()
    }

    /// Evaluate a vector field `(N, dim) -> (N, dim)` and return flat values.
    fn eval_vector_field(
        &self,
        py: Python<'_>,
        coords: PyReadonlyArray2<'_, f64>,
        bindings: Vec<f64>,
    ) -> PyResult<Py<numpy::PyArray1<f64>>> {
        let (flat, _rows, dim) = vec_from_array2(&coords);
        let program = self.program.clone();
        let out = detach_core(py, move || {
            program
                .eval_vector_field(&flat, dim, &bindings)
                .map_err(CoreError::value_error)
        })?;
        Ok(array1_from_vec(py, out).unbind())
    }

    /// Evaluate a scalar grid program `func(x, y, z)` and return flat values.
    fn eval_grid(
        &self,
        py: Python<'_>,
        xs: PyReadonlyArray1<'_, f64>,
        ys: PyReadonlyArray1<'_, f64>,
        zs: PyReadonlyArray1<'_, f64>,
        bindings: Vec<f64>,
    ) -> PyResult<Py<numpy::PyArray1<f64>>> {
        let xs = vec_from_array1(&xs);
        let ys = vec_from_array1(&ys);
        let zs = vec_from_array1(&zs);
        let program = self.program.clone();
        let out = detach_core(py, move || {
            program
                .eval_grid(&xs, &ys, &zs, &bindings)
                .map_err(CoreError::value_error)
        })?;
        Ok(array1_from_vec(py, out).unbind())
    }
}
