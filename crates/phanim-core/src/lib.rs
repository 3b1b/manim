//! Pure Rust numeric and geometry core for phanim.
//!
//! This crate has no Python or GPU dependency. Phase 2 adds the implicit
//! surface marching-cubes kernel here. Later phases add the rest of the math,
//! bezier, color and layout modules.

pub mod bezier;
pub mod color;
pub mod error;
pub mod field_lines;
pub mod implicit;
pub mod layout;
pub mod math;

/// Version of the Rust core crate.
pub fn core_version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn core_version_is_not_empty() {
        assert!(!core_version().is_empty());
    }
}
