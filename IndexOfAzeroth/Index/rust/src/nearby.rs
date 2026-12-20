// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use numpy::{PyReadonlyArray3, PyUntypedArrayMethods};
use pyo3::prelude::*;

#[derive(Clone, Copy)]
enum Height {
    Any,
    Range(f64, f64),
    Exact(f32),
}

impl Height {
    fn accepts(self, z: f32) -> bool {
        match self {
            Self::Any => true,
            Self::Range(lo, hi) => (lo..=hi).contains(&f64::from(z)),
            Self::Exact(target) => (target - z).abs() <= 3.0,
        }
    }
}

struct Grid<'a> {
    nodes: &'a [i64],
    heights: &'a [f32],
    width: usize,
    layers: usize,
}

impl Grid<'_> {
    fn append(&self, row: usize, col: usize, height_filter: Height, out: &mut Vec<i64>) {
        let start = (row * self.width + col) * self.layers;
        let cells = start..start + self.layers;
        if let (Some(ids), Some(zs)) = (self.nodes.get(cells.clone()), self.heights.get(cells)) {
            for (&id, &height) in ids.iter().zip(zs) {
                if id >= 0 && height_filter.accepts(height) {
                    out.push(id);
                }
            }
        }
    }
}

#[pyfunction]
#[pyo3(signature = (nodes, heights, center, radius, every, range, exact=None))]
pub(crate) fn nearby_floors(
    nodes: PyReadonlyArray3<'_, i64>,
    heights: PyReadonlyArray3<'_, f32>,
    center: (i32, i32),
    radius: u32,
    every: bool,
    range: Option<(f64, f64)>,
    exact: Option<f32>,
) -> Option<Vec<i64>> {
    if nodes.shape() != heights.shape()
        || !nodes.is_c_contiguous()
        || !heights.is_c_contiguous()
        || radius > 32
    {
        return None;
    }
    let &[h, w, layers] = nodes.shape() else {
        return None;
    };
    let (ids, zs) = (nodes.as_array(), heights.as_array());
    let grid = Grid {
        nodes: ids.as_slice()?,
        heights: zs.as_slice()?,
        width: w,
        layers,
    };
    let (r, c) = (i64::from(center.0), i64::from(center.1));
    let filter = match (range, exact) {
        (Some((lo, hi)), None) => Height::Range(lo, hi),
        (None, Some(z)) => Height::Exact(z),
        (None, None) => Height::Any,
        (Some(_), Some(_)) => return None,
    };
    let mut out = Vec::new();
    for d in 0..=i64::from(radius) {
        for y in (r - d).max(0)..=(r + d).min(h as i64 - 1) {
            for x in (c - d).max(0)..=(c + d).min(w as i64 - 1) {
                if (y - r).abs().max((x - c).abs()) == d {
                    grid.append(y as usize, x as usize, filter, &mut out);
                }
            }
        }
        if !every && !out.is_empty() {
            break;
        }
    }
    Some(out)
}
