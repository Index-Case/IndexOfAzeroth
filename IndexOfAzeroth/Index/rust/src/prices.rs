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

use crate::arrays::flat;
use numpy::{IntoPyArray, PyArray1, PyReadonlyArray1};
use pyo3::prelude::*;

type Input<'a, T> = PyReadonlyArray1<'a, T>;
type Ground<'a> = (
    Input<'a, i64>,
    Input<'a, f64>,
    Input<'a, f64>,
    Input<'a, bool>,
);
type Floors<'a> = (
    Input<'a, f64>,
    Input<'a, f64>,
    Input<'a, bool>,
    Input<'a, f32>,
    Input<'a, f64>,
);

#[pyfunction]
pub(crate) fn regional_prices<'py>(
    py: Python<'py>,
    ends: (Input<'py, i32>, Input<'py, i32>),
    ground: Ground<'py>,
    floors: Floors<'py>,
    fixed: Input<'py, f64>,
    rules: (f64, f32, f32, f64),
) -> PyResult<Option<Bound<'py, PyArray1<f64>>>> {
    let (a, b) = (flat(&ends.0)?, flat(&ends.1)?);
    let (blocks, weights, yards, fall) = (
        flat(&ground.0)?,
        flat(&ground.1)?,
        flat(&ground.2)?,
        flat(&ground.3)?,
    );
    let (fy, unit, ff, hot, far) = (
        flat(&floors.0)?,
        flat(&floors.1)?,
        flat(&floors.2)?,
        flat(&floors.3)?,
        flat(&floors.4)?,
    );
    let fixed = flat(&fixed)?;
    let (drop, cap, danger, capital) = rules;
    let result = py.detach(|| {
        if a.len() != b.len()
            || yards.len() != fall.len()
            || fy.len() != unit.len()
            || fy.len() != ff.len()
            || yards.len() + fy.len() + fixed.len() != a.len()
        {
            return None;
        }
        let mut out = Vec::with_capacity(a.len());
        let mut edges = a.iter().zip(b);
        let price = |node: i32| weights.get(*blocks.get(node as usize)? as usize).copied();
        for (&length, &drops) in yards.iter().zip(fall) {
            let (&i, &j) = edges.next()?;
            out.push(length * (price(i)? + price(j)?) / 2.0 + if drops { drop } else { 0. });
        }
        for ((&length, &factor), &drops) in fy.iter().zip(unit).zip(ff) {
            let (&i, &j) = edges.next()?;
            let u = (i as usize).checked_sub(blocks.len())?;
            let v = (j as usize).checked_sub(blocks.len())?;
            let mut multiplier = 1.0;
            if !hot.is_empty() {
                let heat = (*hot.get(u)? + *hot.get(v)?) / 2.0;
                multiplier = f64::from(1.0 + danger * heat.min(cap));
            }
            if !far.is_empty() {
                multiplier *= 1.0 + (capital - 1.0) * (*far.get(u)? + *far.get(v)?) / 2.0;
            }
            out.push(length * factor * multiplier + if drops { drop } else { 0. });
        }
        out.extend_from_slice(fixed);
        Some(out)
    });
    Ok(result.map(|v| v.into_pyarray(py)))
}
