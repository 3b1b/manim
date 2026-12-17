//! Shared PyO3 bridge helpers: error mapping, panic guards and NumPy views.

use std::any::Any;
use std::panic::{AssertUnwindSafe, catch_unwind};

use numpy::{PyArray1, PyReadonlyArray1, PyReadonlyArray2, PyUntypedArrayMethods};
use phanim_core::error::CoreError;
use pyo3::exceptions::{PyIndexError, PyRuntimeError, PyTypeError, PyValueError};
use pyo3::prelude::*;

/// Map a core error to the matching Python exception.
pub fn core_error_to_py(error: CoreError) -> PyErr {
    match error {
        CoreError::ValueError(message) => PyValueError::new_err(message),
        CoreError::TypeError(message) => PyTypeError::new_err(message),
        CoreError::RuntimeError(message) => PyRuntimeError::new_err(message),
        CoreError::IndexError(message) => PyIndexError::new_err(message),
    }
}

fn panic_message(payload: Box<dyn Any + Send>) -> String {
    if let Some(text) = payload.downcast_ref::<&str>() {
        (*text).to_string()
    } else if let Some(text) = payload.downcast_ref::<String>() {
        text.clone()
    } else {
        "unknown panic payload".to_string()
    }
}

/// Run a core-result closure with a catch_unwind guard at the FFI boundary.
pub fn catch_core<T>(f: impl FnOnce() -> Result<T, CoreError>) -> PyResult<T> {
    match catch_unwind(AssertUnwindSafe(f)) {
        Ok(result) => result.map_err(core_error_to_py),
        Err(payload) => Err(PyRuntimeError::new_err(format!(
            "internal Rust panic: {}",
            panic_message(payload)
        ))),
    }
}

/// Run pure Rust work without the GIL, with error mapping and a panic guard.
pub fn detach_core<T: Send>(
    py: Python<'_>,
    f: impl FnOnce() -> Result<T, CoreError> + Send,
) -> PyResult<T> {
    catch_core(|| py.detach(f))
}

/// Run closure returning a plain String error (used by phase 2 kernels).
pub fn catch_string<T>(f: impl FnOnce() -> Result<T, String>) -> PyResult<T> {
    catch_core(|| f().map_err(CoreError::ValueError))
}

/// Copy a 1D float64 NumPy view into a Vec without calling Python code.
pub fn vec_from_array1(array: &PyReadonlyArray1<'_, f64>) -> Vec<f64> {
    array.as_array().iter().copied().collect()
}

/// Copy a 2D float64 NumPy view into a row-major Vec plus its shape.
pub fn vec_from_array2(array: &PyReadonlyArray2<'_, f64>) -> (Vec<f64>, usize, usize) {
    let shape = array.shape();
    let values = array.as_array().iter().copied().collect();
    (values, shape[0], shape[1])
}

pub fn array1_from_vec<'py, T: numpy::Element>(
    py: Python<'py>,
    values: Vec<T>,
) -> Bound<'py, PyArray1<T>> {
    PyArray1::from_vec(py, values)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn core_errors_have_expected_kinds() {
        assert_eq!(CoreError::value_error("x").kind_name(), "ValueError");
        assert_eq!(CoreError::type_error("x").kind_name(), "TypeError");
        assert_eq!(CoreError::runtime_error("x").kind_name(), "RuntimeError");
        assert_eq!(CoreError::index_error("x").kind_name(), "IndexError");
    }
}
