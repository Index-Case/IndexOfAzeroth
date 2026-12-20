// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use numpy::{IntoPyArray, PyArray1, PyReadonlyArray1};
use pyo3::prelude::*;

fn root(parents: &mut [usize], mut at: usize) -> Option<usize> {
    loop {
        let next = *parents.get(at)?;
        if next == at {
            return Some(at);
        }
        let grandparent = *parents.get(next)?;
        *parents.get_mut(at)? = grandparent;
        at = grandparent;
    }
}

fn label(n: usize, a: &[i32], b: &[i32]) -> Option<Vec<i32>> {
    if n > i32::MAX as usize || a.len() != b.len() {
        return None;
    }
    let mut parents: Vec<_> = (0..n).collect();
    for (&u, &v) in a.iter().zip(b) {
        let left = root(&mut parents, u as usize)?;
        let right = root(&mut parents, v as usize)?;
        *parents.get_mut(left.max(right))? = left.min(right);
    }

    let mut next = 0;
    let mut labels = Vec::with_capacity(n);
    for node in 0..n {
        let first = root(&mut parents, node)?;
        let group = if first == node {
            next += 1;
            next - 1
        } else {
            *labels.get(first)?
        };
        labels.push(group);
    }
    Some(labels)
}

#[pyfunction]
pub(crate) fn region_sections<'py>(
    py: Python<'py>,
    n: usize,
    sources: PyReadonlyArray1<'py, i32>,
    targets: PyReadonlyArray1<'py, i32>,
) -> Option<Bound<'py, PyArray1<i32>>> {
    let a = sources.as_array().as_slice()?.to_vec();
    let b = targets.as_array().as_slice()?.to_vec();
    py.detach(|| label(n, &a, &b))
        .map(|groups| groups.into_pyarray(py))
}
