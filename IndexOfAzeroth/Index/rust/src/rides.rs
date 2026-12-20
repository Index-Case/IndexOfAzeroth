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
use numpy::PyReadonlyArray1;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

const SIDE: i64 = 128;
const TILES: u8 = 64;

struct Tile<'a> {
    row: i64,
    col: i64,
    offset: usize,
    pieces: &'a [i32],
}

type TileInput<'py> = (u8, u8, usize, PyReadonlyArray1<'py, i32>);

#[pyfunction]
pub(crate) fn ride_ground(
    py: Python<'_>,
    cells: Vec<(i32, i32)>,
    tiles: Vec<TileInput<'_>>,
    radius: u8,
) -> PyResult<Vec<Option<usize>>> {
    let mut ground = Vec::with_capacity(tiles.len());
    for (col, row, offset, array) in &tiles {
        let pieces = flat(array)?;
        if *col >= TILES
            || *row >= TILES
            || pieces.len() != (SIDE * SIDE) as usize
            || offset.checked_add(i32::MAX as usize).is_none()
        {
            return Err(PyValueError::new_err("Invalid ride tile"));
        }
        ground.push(Tile {
            row: i64::from(*row) * SIDE,
            col: i64::from(*col) * SIDE,
            offset: *offset,
            pieces,
        });
    }
    Ok(py.detach(|| {
        cells
            .iter()
            .map(|&(row, col)| nearest(&ground, i64::from(row), i64::from(col), i64::from(radius)))
            .collect()
    }))
}

fn nearest(tiles: &[Tile<'_>], row: i64, col: i64, radius: i64) -> Option<usize> {
    let mut best = None;
    for tile in tiles {
        let r = row - tile.row;
        let c = col - tile.col;
        if c + radius < 0 || c - radius >= SIDE {
            continue;
        }
        for y in (r - radius).max(0)..=(r + radius).min(SIDE - 1) {
            for x in (c - radius).max(0)..=(c + radius).min(SIDE - 1) {
                let dy = y - r;
                let dx = x - c;
                let distance = dy * dy + dx * dx;
                if let Some(&piece) = tile
                    .pieces
                    .get((y * SIDE + x) as usize)
                    .filter(|&&p| p >= 0)
                {
                    let node = tile.offset + piece as usize;
                    if distance == 0 {
                        return Some(node);
                    }
                    let candidate = (distance, dy, dx, node);
                    if best.is_none_or(|old| candidate < old) {
                        best = Some(candidate);
                    }
                }
            }
        }
    }
    best.map(|(_, _, _, node)| node)
}
