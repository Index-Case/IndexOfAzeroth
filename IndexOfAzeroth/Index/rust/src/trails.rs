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
use std::collections::HashMap;

const TILE: i64 = 128;
const WIDTH: i64 = 8192;

type Cell = (i64, i64);
fn cell(key: i64) -> Cell {
    (key.div_euclid(WIDTH), key.rem_euclid(WIDTH))
}

#[pyclass(frozen)]
pub(crate) struct Trails(HashMap<Cell, Vec<(Cell, f32)>>);

#[pyfunction]
pub(crate) fn trail_index(
    py: Python<'_>,
    keys: PyReadonlyArray1<'_, i64>,
    heights: PyReadonlyArray1<'_, f32>,
) -> PyResult<Option<Trails>> {
    let (keys, heights) = (flat(&keys)?, flat(&heights)?);
    if keys.len() != heights.len() {
        return Ok(None);
    }
    Ok(Some(py.detach(|| {
        let mut tiles = HashMap::<_, Vec<_>>::new();
        for (&key, &z) in keys.iter().zip(heights) {
            let (r, c) = cell(key);
            tiles
                .entry((r.div_euclid(TILE), c / TILE))
                .or_default()
                .push(((r, c), z));
        }
        Trails(tiles)
    })))
}

type Bounds = (i64, i64, i64, i64);
type Masks = (Vec<bool>, Vec<bool>);
type Output<'py> = (Bound<'py, PyArray1<bool>>, Bound<'py, PyArray1<bool>>);

impl Trails {
    fn masks(
        &self,
        (r0, c0, r1, c1): Bounds,
        ground: &[f32],
        walked: &[i64],
        within: f32,
    ) -> Option<Masks> {
        let width = usize::try_from(c1.checked_sub(c0)?).ok()?;
        let height = usize::try_from(r1.checked_sub(r0)?).ok()?;
        if width.checked_mul(height)? != ground.len() || width == 0 || height == 0 {
            return None;
        }
        let position = |(r, c): Cell| {
            (r >= r0 && r < r1 && c >= c0 && c < c1)
                .then(|| (r - r0) as usize * width + (c - c0) as usize)
        };
        let mut npc = vec![false; ground.len()];
        for tr in r0.div_euclid(TILE)..=(r1 - 1).div_euclid(TILE) {
            for tc in c0.div_euclid(TILE)..=(c1 - 1).div_euclid(TILE) {
                if let Some(points) = self.0.get(&(tr, tc)) {
                    for &(where_, z) in points {
                        if let Some(i) = position(where_) {
                            if (*ground.get(i)? - z).abs() <= within {
                                *npc.get_mut(i)? = true;
                            }
                        }
                    }
                }
            }
        }
        let mut all = npc.clone();
        for &key in walked {
            if let Some(i) = position(cell(key)) {
                *all.get_mut(i)? = true;
            }
        }
        Some((all, npc))
    }
}

#[pyfunction]
pub(crate) fn trail_masks<'py>(
    py: Python<'py>,
    index: &Trails,
    bounds: Bounds,
    ground: PyReadonlyArray1<'py, f32>,
    walked: Vec<i64>,
    within: f32,
) -> PyResult<Option<Output<'py>>> {
    let ground = flat(&ground)?;
    Ok(py
        .detach(|| index.masks(bounds, ground, &walked, within))
        .map(|(all, npc)| (all.into_pyarray(py), npc.into_pyarray(py))))
}
