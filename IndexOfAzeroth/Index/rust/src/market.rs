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

type Observation = (f64, f64, f64);

#[derive(FromPyObject)]
pub(crate) struct Item(String, f64, Vec<Observation>);

type Moment = (String, f64, f64, usize);
type Fit = (Vec<Moment>, Vec<f64>);

#[pyfunction]
pub(crate) fn sale_moments(py: Python<'_>, items: Vec<Item>, mut moments: Vec<Moment>) -> Fit {
    py.detach(|| {
        let mut spans = Vec::with_capacity(items.len());
        for Item(kind, units, pairs) in &items {
            let mut hours = 0.0;
            let mut sold = 0.0;
            for &(span, sales, _) in pairs {
                hours += span;
                sold += sales;
            }
            spans.push(hours);
            if pairs.len() < 2 {
                continue;
            }
            for kind in [kind.as_str(), "all"] {
                if !moments.iter().any(|m| m.0 == kind) {
                    moments.push((kind.to_owned(), 0.0, 0.0, 0));
                }
            }
            accumulate(kind, *units, pairs, sold / hours, &mut moments);
        }
        (moments, spans)
    })
}

fn accumulate(
    item_kind: &str,
    units: f64,
    pairs: &[Observation],
    rate: f64,
    moments: &mut [Moment],
) {
    let n = pairs.len() as f64;
    for &(hours, sold, weight) in pairs {
        let events = sold / units;
        let mean = rate * hours / units;
        let square = (events - mean).powf(std::hint::black_box(2.0));
        let top = weight * (square * n / (n - 1.0) - events);
        let bottom = weight * mean * mean;
        for (kind, numerator, denominator, count) in moments.iter_mut() {
            if kind == item_kind || kind == "all" {
                *numerator += top;
                *denominator += bottom;
                *count += 1;
            }
        }
    }
}

#[derive(FromPyObject)]
pub(crate) struct Forecast(f64, f64, f64, f64);

#[pyfunction]
pub(crate) fn sale_ranges(py: Python<'_>, forecasts: Vec<Forecast>) -> Vec<Option<(u32, u32)>> {
    py.detach(|| forecasts.iter().map(quantiles).collect())
}

fn quantiles(forecast: &Forecast) -> Option<(u32, u32)> {
    let Forecast(mean, variance, low, high) = *forecast;
    if mean <= 0.0 {
        return Some((0, 0));
    }
    if !(low <= high && low >= 0.0 && high <= 1.0 && mean.is_finite() && variance.is_finite()) {
        return None;
    }
    let poisson = variance <= mean * (1.0 + 1e-9);
    let (shape, keep) = if poisson {
        (0.0, 0.0)
    } else {
        let shape = mean * mean / (variance - mean);
        (shape, shape / (shape + mean))
    };
    let mut logp = if poisson { -mean } else { shape * keep.ln() };
    let mut total = 0.0;
    let mut first = None;
    for count in 0..=10_000_000 {
        total += logp.exp();
        if !total.is_finite()
            || (total - high).abs() < 1e-10
            || (first.is_none() && (total - low).abs() < 1e-10)
        {
            return None;
        }
        if first.is_none() && total >= low - 1e-12 {
            first = Some(count);
        }
        if total >= high - 1e-12 {
            return Some((first?, count));
        }
        let n = f64::from(count);
        logp += if poisson {
            mean.ln() - (n + 1.0).ln()
        } else {
            (n + shape).ln() - (n + 1.0).ln() + (1.0 - keep).ln()
        };
    }
    None
}
