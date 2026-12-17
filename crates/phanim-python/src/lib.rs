//! Python extension module `phanimlib._phanim`.
//!
//! The PyO3 bindings are enabled with the `extension-module` feature so that
//! `cargo test --workspace` runs without linking a Python interpreter. Maturin
//! enables the feature for wheel and editable builds.

/// Version of the binding crate.
pub fn binding_version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

/// Version of the linked core crate.
pub fn linked_core_version() -> &'static str {
    phanim_core::core_version()
}

#[cfg(feature = "extension-module")]
mod bridge;
#[cfg(feature = "extension-module")]
mod core;
#[cfg(feature = "extension-module")]
mod expr;
#[cfg(feature = "extension-module")]
mod field_lines;
#[cfg(feature = "extension-module")]
mod implicit;
#[cfg(feature = "extension-module")]
mod layout;
#[cfg(feature = "extension-module")]
mod python;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn versions_are_not_empty() {
        assert!(!binding_version().is_empty());
        assert!(!linked_core_version().is_empty());
    }
}
