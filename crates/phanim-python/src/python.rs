use pyo3::prelude::*;

use crate::core::*;
use crate::expr::ExprProgram;
use crate::field_lines::FieldLinesState;
use crate::implicit::{
    implicit_mesh_field, implicit_mesh_key, implicit_mesh_only, implicit_sample_compiled,
};
use crate::layout::{layout_codes, layout_validate};

/// Version reported by the bridge crate.
#[pyfunction]
fn engine_version() -> &'static str {
    crate::binding_version()
}

/// Truthy when the Rust extension module is built and loaded.
#[pyfunction]
fn backend_available() -> bool {
    true
}

/// Alias used by panic-guard tests.
#[pyfunction]
fn _test_panic() -> PyResult<()> {
    test_panic()
}

/// Version of the linked `phanim-core` crate.
#[pyfunction]
fn core_version() -> &'static str {
    crate::linked_core_version()
}

/// Trivial binding used to check that calls cross the extension boundary.
#[pyfunction]
fn ping() -> &'static str {
    "pong"
}

#[pymodule]
fn _phanim(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(engine_version, m)?)?;
    m.add_function(wrap_pyfunction!(backend_available, m)?)?;
    m.add_function(wrap_pyfunction!(core_version, m)?)?;
    m.add_function(wrap_pyfunction!(ping, m)?)?;
    m.add_class::<ExprProgram>()?;
    m.add_class::<FieldLinesState>()?;
    m.add_function(wrap_pyfunction!(implicit_sample_compiled, m)?)?;
    m.add_function(wrap_pyfunction!(implicit_mesh_only, m)?)?;
    m.add_function(wrap_pyfunction!(implicit_mesh_field, m)?)?;
    m.add_function(wrap_pyfunction!(implicit_mesh_key, m)?)?;
    m.add_function(wrap_pyfunction!(layout_validate, m)?)?;
    m.add_function(wrap_pyfunction!(layout_codes, m)?)?;
    m.add_function(wrap_pyfunction!(space_norm, m)?)?;
    m.add_function(wrap_pyfunction!(space_get_dist, m)?)?;
    m.add_function(wrap_pyfunction!(space_normalize, m)?)?;
    m.add_function(wrap_pyfunction!(space_poly_line_length, m)?)?;
    m.add_function(wrap_pyfunction!(space_cross, m)?)?;
    m.add_function(wrap_pyfunction!(space_cross_batch, m)?)?;
    m.add_function(wrap_pyfunction!(space_cross2d_batch, m)?)?;
    m.add_function(wrap_pyfunction!(space_quaternion_mult, m)?)?;
    m.add_function(wrap_pyfunction!(space_quaternion_from_angle_axis, m)?)?;
    m.add_function(wrap_pyfunction!(space_angle_axis_from_quaternion, m)?)?;
    m.add_function(wrap_pyfunction!(space_quaternion_conjugate, m)?)?;
    m.add_function(wrap_pyfunction!(space_rotate_vectors, m)?)?;
    m.add_function(wrap_pyfunction!(space_rotation_matrix_from_quat, m)?)?;
    m.add_function(wrap_pyfunction!(space_rotation_matrix_from_angle_axis, m)?)?;
    m.add_function(wrap_pyfunction!(space_rotation_between_vectors, m)?)?;
    m.add_function(wrap_pyfunction!(space_angle_of_vector, m)?)?;
    m.add_function(wrap_pyfunction!(space_angle_between_vectors, m)?)?;
    m.add_function(wrap_pyfunction!(space_project_along_vector, m)?)?;
    m.add_function(wrap_pyfunction!(space_normalize_along_axis_rows, m)?)?;
    m.add_function(wrap_pyfunction!(space_get_unit_normal, m)?)?;
    m.add_function(wrap_pyfunction!(space_line_intersection, m)?)?;
    m.add_function(wrap_pyfunction!(space_find_intersection, m)?)?;
    m.add_function(wrap_pyfunction!(space_closest_point_on_line, m)?)?;
    m.add_function(wrap_pyfunction!(space_line_intersects_path, m)?)?;
    m.add_function(wrap_pyfunction!(space_boxes_are_disjoint, m)?)?;
    m.add_function(wrap_pyfunction!(bezier_interpolate_flat, m)?)?;
    m.add_function(wrap_pyfunction!(bezier_interpolate_arrays, m)?)?;
    m.add_function(wrap_pyfunction!(bezier_mid_flat, m)?)?;
    m.add_function(wrap_pyfunction!(bezier_inverse_flat, m)?)?;
    m.add_function(wrap_pyfunction!(bezier_eval_flat, m)?)?;
    m.add_function(wrap_pyfunction!(bezier_partial, m)?)?;
    m.add_function(wrap_pyfunction!(bezier_partial_quadratic, m)?)?;
    m.add_function(wrap_pyfunction!(bezier_arc, m)?)?;
    m.add_function(wrap_pyfunction!(bezier_approx_handles, m)?)?;
    m.add_function(wrap_pyfunction!(color_hex_to_rgb, m)?)?;
    m.add_function(wrap_pyfunction!(color_rgb_to_hex, m)?)?;
    m.add_function(wrap_pyfunction!(color_rgb_to_hsv, m)?)?;
    m.add_function(wrap_pyfunction!(color_hsv_to_rgb, m)?)?;
    m.add_function(wrap_pyfunction!(color_resample, m)?)?;
    m.add_function(wrap_pyfunction!(color_lookup, m)?)?;
    m.add_function(wrap_pyfunction!(array_sum_squares, m)?)?;
    m.add_function(wrap_pyfunction!(array_add_inplace, m)?)?;
    m.add_function(wrap_pyfunction!(array_linspace, m)?)?;
    m.add_function(wrap_pyfunction!(gil_check_spin, m)?)?;
    m.add_function(wrap_pyfunction!(test_panic, m)?)?;
    m.add_function(wrap_pyfunction!(_test_panic, m)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn binding_version_is_not_empty() {
        assert!(!engine_version().is_empty());
        assert_eq!(ping(), "pong");
    }
}
