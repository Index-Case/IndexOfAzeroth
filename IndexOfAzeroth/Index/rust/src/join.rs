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

use crate::arrays::{FloatsIn, IntsIn};
use numpy::{IntoPyArray, PyArray1};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use waycore::{Costs, Pieces};

type Joined<'py> = (
    Bound<'py, PyArray1<i32>>,
    Bound<'py, PyArray1<i32>>,
    Bound<'py, PyAny>,
    usize,
);

#[pyfunction]
pub(crate) fn join<'py>(
    py: Python<'py>,
    nodes: usize,
    rows: Vec<IntsIn<'py>>,
    cols: Vec<IntsIn<'py>>,
    data: Vec<FloatsIn<'py>>,
    closed: IntsIn<'py>,
) -> PyResult<Joined<'py>> {
    let rows = rows
        .iter()
        .map(IntsIn::ints)
        .collect::<PyResult<Vec<_>>>()?;
    let cols = cols
        .iter()
        .map(IntsIn::ints)
        .collect::<PyResult<Vec<_>>>()?;
    let costs = data
        .iter()
        .map(FloatsIn::floats)
        .collect::<PyResult<Vec<_>>>()?;
    let closed = closed.ints()?;
    let pieces = Pieces {
        rows: &rows,
        cols: &cols,
        costs: &costs,
    };
    let graph = py
        .detach(|| waycore::joined(nodes, &pieces, closed))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    let costs = match graph.costs {
        Costs::Single(costs) => costs.into_pyarray(py).into_any(),
        Costs::Double(costs) => costs.into_pyarray(py).into_any(),
    };
    Ok((
        graph.indptr.into_pyarray(py),
        graph.indices.into_pyarray(py),
        costs,
        graph.thrice,
    ))
}
