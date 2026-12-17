//! Shared core error type for Rust functions called from Python.

use std::fmt;

/// Error kinds that map to Python exception classes in the binding layer.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CoreError {
    ValueError(String),
    TypeError(String),
    RuntimeError(String),
    IndexError(String),
}

impl CoreError {
    pub fn value_error(message: impl Into<String>) -> Self {
        Self::ValueError(message.into())
    }

    pub fn type_error(message: impl Into<String>) -> Self {
        Self::TypeError(message.into())
    }

    pub fn runtime_error(message: impl Into<String>) -> Self {
        Self::RuntimeError(message.into())
    }

    pub fn index_error(message: impl Into<String>) -> Self {
        Self::IndexError(message.into())
    }

    pub fn message(&self) -> &str {
        match self {
            Self::ValueError(m)
            | Self::TypeError(m)
            | Self::RuntimeError(m)
            | Self::IndexError(m) => m,
        }
    }

    pub fn kind_name(&self) -> &'static str {
        match self {
            Self::ValueError(_) => "ValueError",
            Self::TypeError(_) => "TypeError",
            Self::RuntimeError(_) => "RuntimeError",
            Self::IndexError(_) => "IndexError",
        }
    }
}

impl fmt::Display for CoreError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.message())
    }
}

impl std::error::Error for CoreError {}
