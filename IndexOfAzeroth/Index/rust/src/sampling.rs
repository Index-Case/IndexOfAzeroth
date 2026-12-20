// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use numpy::{IntoPyArray, PyArray1, PyReadonlyArray1};
use pyo3::prelude::*;

fn sample(line: &[f32], counts: &[i64]) -> Option<Vec<f32>> {
    if line.len() != (counts.len() + 1) * 2 {
        return None;
    }
    let size = counts.iter().try_fold(1usize, |n, &m| {
        if m > 0 && m <= 1_000_000 {
            n.checked_add(m as usize)
        } else {
            None
        }
    })?;
    if size > 1_000_000 {
        return None;
    }
    let mut out = Vec::with_capacity(size * 2);
    out.extend_from_slice(line.get(..2)?);
    for (segment, &n) in line.windows(4).step_by(2).zip(counts) {
        let &[x, y, u, v] = segment else { return None };
        for i in 1..=n {
            let frac = (i as f64 / n as f64) as f32;
            out.extend([x + (u - x) * frac, y + (v - y) * frac]);
        }
    }
    Some(out)
}

#[pyfunction]
pub(crate) fn walk_samples<'py>(
    py: Python<'py>,
    line: PyReadonlyArray1<'py, f32>,
    counts: PyReadonlyArray1<'py, i64>,
) -> Option<Bound<'py, PyArray1<f32>>> {
    let line = line.as_array().as_slice()?.to_vec();
    let counts = counts.as_array().as_slice()?.to_vec();
    py.detach(|| sample(&line, &counts))
        .map(|out| out.into_pyarray(py))
}
