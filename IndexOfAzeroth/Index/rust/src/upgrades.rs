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

use pyo3::prelude::*;

#[derive(FromPyObject)]
pub(crate) struct Change(f64, f64, bool, bool);

type Totals = (f64, f64, f64, f64, Option<usize>);

#[pyfunction]
pub(crate) fn gear_totals(py: Python<'_>, items: Vec<Vec<Change>>, minimum: f64) -> Vec<Totals> {
    py.detach(|| {
        items
            .iter()
            .map(|changes| totals(changes, minimum))
            .collect()
    })
}

fn totals(changes: &[Change], minimum: f64) -> Totals {
    let (mut gain, mut loss, mut chased) = (0.0, 0.0, 0.0);
    let (mut own_gain, mut own_loss) = (0.0, 0.0);
    let (mut largest, mut holder) = (0.0, None);
    for (position, &Change(delta, weight, own, priority)) in changes.iter().enumerate() {
        let value = delta * weight;
        if value > minimum {
            gain += value;
            if priority {
                chased += value;
            }
            if own {
                own_gain += value;
            } else if value > largest {
                largest = value;
                holder = Some(position);
            }
        } else if value < -minimum {
            loss -= value;
            if own {
                own_loss -= value;
            }
        }
    }
    (gain, loss, chased, own_gain - own_loss, holder)
}
