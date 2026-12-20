// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
#![forbid(unsafe_code)]
#![deny(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::todo,
    clippy::dbg_macro
)]

use numpy::{Element, PyReadonlyArray1};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use waycore::{Floats, Ints};

#[derive(FromPyObject)]
pub(crate) enum FloatsIn<'py> {
    Single(PyReadonlyArray1<'py, f32>),
    Double(PyReadonlyArray1<'py, f64>),
}

impl FloatsIn<'_> {
    pub(crate) fn floats(&self) -> PyResult<Floats<'_>> {
        Ok(match self {
            FloatsIn::Single(values) => Floats::Single(flat(values)?),
            FloatsIn::Double(values) => Floats::Double(flat(values)?),
        })
    }
}

#[derive(FromPyObject)]
pub(crate) enum IntsIn<'py> {
    Narrow(PyReadonlyArray1<'py, i32>),
    Wide(PyReadonlyArray1<'py, i64>),
}

impl IntsIn<'_> {
    pub(crate) fn ints(&self) -> PyResult<Ints<'_>> {
        Ok(match self {
            IntsIn::Narrow(values) => Ints::Narrow(flat(values)?),
            IntsIn::Wide(values) => Ints::Wide(flat(values)?),
        })
    }
}

pub(crate) fn flat<'a, T: Element>(array: &'a PyReadonlyArray1<'_, T>) -> PyResult<&'a [T]> {
    array
        .as_slice()
        .map_err(|e| PyValueError::new_err(e.to_string()))
}
