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

use crate::arrays::{flat, FloatsIn};
use crate::terrain::slice;
use numpy::{IntoPyArray, PyArray1, PyReadonlyArray1, PyReadonlyArray2, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use waycore::{CellBox, Floor, FloorMoves, FloorPrices, JoinGround, Joins, NodeMap, Reach, Shape};

type Ints<'py> = PyReadonlyArray1<'py, i64>;

type Edges<'py> = (
    Bound<'py, PyArray1<i64>>,
    Bound<'py, PyArray1<i64>>,
    Bound<'py, PyArray1<f64>>,
);

#[derive(FromPyObject)]
pub(crate) struct FloorIn<'py>(
    i64,
    (Ints<'py>, Ints<'py>, FloatsIn<'py>),
    f64,
    Option<PyReadonlyArray1<'py, f32>>,
    Option<PyReadonlyArray1<'py, bool>>,
    (
        Ints<'py>,
        Ints<'py>,
        Ints<'py>,
        FloatsIn<'py>,
        PyReadonlyArray1<'py, f64>,
    ),
    PyReadonlyArray1<'py, bool>,
);

impl FloorIn<'_> {
    fn floor(&self) -> PyResult<Floor<'_>> {
        let FloorIn(offset, (from, to, costs), dear, hot, capital, joins, onto) = self;
        let (nodes, rows, cols, heights, yards) = joins;
        Ok(Floor {
            offset: *offset,
            moves: FloorMoves {
                from: flat(from)?,
                to: flat(to)?,
                costs: costs.floats()?,
            },
            dear: *dear,
            hot: hot.as_ref().map(flat).transpose()?,
            capital: capital.as_ref().map(flat).transpose()?,
            joins: Joins {
                nodes: flat(nodes)?,
                rows: flat(rows)?,
                cols: flat(cols)?,
                heights: heights.floats()?,
                yards: flat(yards)?,
                onto: flat(onto)?,
            },
        })
    }
}

#[derive(FromPyObject)]
pub(crate) struct GroundIn<'py>(
    i64,
    i64,
    i64,
    i64,
    PyReadonlyArray2<'py, f32>,
    PyReadonlyArray2<'py, bool>,
    Option<PyReadonlyArray2<'py, i64>>,
    i64,
);

impl GroundIn<'_> {
    fn ground(&self) -> PyResult<JoinGround<'_>> {
        let GroundIn(r0, c0, r1, c1, heights, passable, pieces, cols) = self;
        let shape = match heights.shape() {
            [rows, cols] => Shape {
                rows: *rows,
                cols: *cols,
            },
            _ => return Err(PyValueError::new_err("the ground is not a grid")),
        };
        Ok(JoinGround {
            cells: CellBox {
                r0: *r0,
                c0: *c0,
                r1: *r1,
                c1: *c1,
            },
            shape,
            heights: slice(heights, shape)?,
            passable: slice(passable, shape)?,
            nodes: match pieces {
                Some(pieces) => NodeMap::Pieces(slice(pieces, shape)?),
                None => NodeMap::Cells(*cols),
            },
        })
    }
}

#[pyfunction]
pub(crate) fn floor_edges<'py>(
    py: Python<'py>,
    floors: Vec<FloorIn<'py>>,
    ground: GroundIn<'py>,
    prices: (f64, f64, f64, f64, f64, f64),
) -> PyResult<Edges<'py>> {
    let (danger_cost, danger_cap, capital_cost, join_up, join_yards, drop_cost) = prices;
    let prices = FloorPrices {
        danger_cost,
        danger_cap,
        capital_cost,
        join_up,
        join_yards,
        drop_cost,
    };
    let ground = ground.ground()?;
    let floors = floors
        .iter()
        .map(FloorIn::floor)
        .collect::<PyResult<Vec<_>>>()?;
    let edges = py
        .detach(|| waycore::floor_edges(&ground, &floors, &prices))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok((
        edges.rows.into_pyarray(py),
        edges.cols.into_pyarray(py),
        edges.costs.into_pyarray(py),
    ))
}

#[pyfunction]
pub(crate) fn meeting_pairs(
    py: Python<'_>,
    reach: Vec<Option<(i64, i64, i64, i64)>>,
) -> Vec<(usize, usize)> {
    let reach: Vec<Option<Reach>> = reach
        .into_iter()
        .map(|bounds| {
            bounds.map(|(north_least, north_most, west_least, west_most)| Reach {
                north_least,
                north_most,
                west_least,
                west_most,
            })
        })
        .collect();
    py.detach(|| waycore::meeting_pairs(&reach))
}
