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

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

#[pyfunction]
pub(crate) fn shortest_tour(
    py: Python<'_>,
    costs: Vec<f64>,
    paths: &[u8],
    legs: usize,
) -> PyResult<usize> {
    py.detach(|| shortest(&costs, paths, legs))
        .ok_or_else(|| PyValueError::new_err("Invalid tour or leg index"))
}

fn shortest(costs: &[f64], paths: &[u8], legs: usize) -> Option<usize> {
    if legs == 0 || !paths.len().is_multiple_of(legs) {
        return None;
    }
    let mut best = None;
    for (index, path) in paths.chunks_exact(legs).enumerate() {
        let mut total = 0.0_f64;
        let mut correction = 0.0;
        for &leg in path {
            let cost = *costs.get(usize::from(leg))?;
            let next = total + cost;
            correction += if total.abs() >= cost.abs() {
                (total - next) + cost
            } else {
                (cost - next) + total
            };
            total = next;
        }
        if correction.is_finite() {
            total += correction;
        }
        if best.is_none_or(|(_, distance)| total < distance) {
            best = Some((index, total));
        }
    }
    best.map(|(index, _)| index)
}

type Visit = (f64, Vec<f64>);

#[pyfunction]
pub(crate) fn visit_clocks(
    py: Python<'_>,
    visits: Vec<Visit>,
    legs: Vec<(f64, f64, f64)>,
    xp: f64,
    threshold: Option<f64>,
    need: Option<f64>,
) -> Option<Vec<(f64, f64, f64)>> {
    py.detach(|| {
        (0..visits.len())
            .map(|slot| {
                let mut clock = 0.0;
                let mut got = 0.0;
                let mut into = xp;
                let last = visits.len().checked_sub(1)?;
                for k in 0..visits.len() {
                    if need.is_some_and(|target| got >= target) {
                        break;
                    }
                    if threshold.is_some_and(|limit| into >= limit) {
                        return None;
                    }
                    let (idx, leg) = match k.cmp(&slot) {
                        std::cmp::Ordering::Less => (k, legs.get(k)?.0),
                        std::cmp::Ordering::Equal => (last, legs.get(k)?.1),
                        std::cmp::Ordering::Greater => (
                            k - 1,
                            if k == slot + 1 {
                                legs.get(slot)?.2
                            } else {
                                legs.get(k - 1)?.0
                            },
                        ),
                    };
                    let (work, gains) = visits.get(idx)?;
                    clock += leg;
                    clock += work;
                    for gain in gains {
                        got += gain;
                        into += gain;
                    }
                }
                if threshold.is_some_and(|limit| into >= limit)
                    && need.is_none_or(|target| got < target)
                {
                    return None;
                }
                Some((clock, got, into))
            })
            .collect()
    })
}
