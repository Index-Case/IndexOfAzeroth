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

use crate::arrays::{flat, IntsIn};
use crate::terrain::slice;
use numpy::{Element, PyReadonlyArray1, PyReadonlyArray2, PyReadonlyArray3, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use waycore::{
    Cell, FloorWalk, Plane, Shape, StepMask, StraightError, TerrainLine, Walls, YardGrid,
};

#[derive(FromPyObject)]
pub(crate) struct StepIn<'py>(i64, i64, i64, i64, PyReadonlyArray2<'py, bool>);

type WallsIn<'py> = (PyReadonlyArray1<'py, i64>, PyReadonlyArray2<'py, f64>);

fn plane<'a, T: Element>(array: &'a PyReadonlyArray2<'_, T>) -> PyResult<Plane<'a, T>> {
    let shape = match array.shape() {
        [rows, cols] => Shape {
            rows: *rows,
            cols: *cols,
        },
        _ => return Err(PyValueError::new_err("a grid that is not two-dimensional")),
    };
    Ok(Plane {
        shape,
        values: slice(array, shape)?,
    })
}

fn raised(error: StraightError) -> PyErr {
    PyValueError::new_err(error.to_string())
}

#[pyfunction]
pub(crate) fn straightened<'py>(
    py: Python<'py>,
    cells: PyReadonlyArray2<'py, i64>,
    steps: Vec<StepIn<'py>>,
    weights: Option<PyReadonlyArray2<'py, f64>>,
    danger: Option<PyReadonlyArray2<'py, f32>>,
    walls: Option<WallsIn<'py>>,
    rules: (f64, f64, i64, f64),
) -> PyResult<Vec<usize>> {
    let (red_slack, origin, span, step) = rules;
    let at = plane(&cells)?;
    if at.shape.cols != 2 {
        return Err(PyValueError::new_err("cells that are not rows and columns"));
    }
    let cells: Vec<Cell> = at
        .values
        .as_chunks::<2>()
        .0
        .iter()
        .map(|&[row, col]| Cell { row, col })
        .collect();
    let masks = steps
        .iter()
        .map(|StepIn(dr, dc, row0, col0, walks)| {
            Ok(StepMask {
                dr: *dr,
                dc: *dc,
                row0: *row0,
                col0: *col0,
                walks: plane(walks)?,
            })
        })
        .collect::<PyResult<Vec<_>>>()?;
    let walls = match &walls {
        Some((yards, spots)) => Some(Walls {
            yards: flat(yards)?,
            spots: plane(spots)?.values,
            grid: YardGrid { origin, span, step },
        }),
        None => None,
    };
    let line = TerrainLine {
        steps: &masks,
        weights: weights.as_ref().map(plane).transpose()?,
        danger: danger.as_ref().map(plane).transpose()?,
        walls,
        red_slack,
    };
    py.detach(|| waycore::straightened(&cells, &line))
        .map_err(raised)
}

type LayersIn<'py> = (
    PyReadonlyArray2<'py, i64>,
    PyReadonlyArray3<'py, f32>,
    PyReadonlyArray3<'py, bool>,
    f64,
);

fn stack<'a, T: Element>(array: &'a PyReadonlyArray3<'_, T>) -> PyResult<(&'a [T], Shape, usize)> {
    let (shape, layers) = match array.shape() {
        [rows, cols, layers] => (
            Shape {
                rows: *rows,
                cols: *cols,
            },
            *layers,
        ),
        _ => {
            return Err(PyValueError::new_err(
                "layers that are not three-dimensional",
            ))
        }
    };
    if !array.is_c_contiguous() {
        return Err(PyValueError::new_err("layers not held in row order"));
    }
    let values = array
        .as_slice()
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok((values, shape, layers))
}

#[pyfunction]
pub(crate) fn floor_straightened<'py>(
    py: Python<'py>,
    chain: PyReadonlyArray1<'py, i64>,
    layers: LayersIn<'py>,
    graph: (IntsIn<'py>, IntsIn<'py>),
    hot: Option<PyReadonlyArray1<'py, f32>>,
    rules: (f64, f64),
) -> PyResult<Vec<usize>> {
    let (nodes, heights, swim, res) = &layers;
    let (stair, hop) = rules;
    let nodes = plane(nodes)?;
    if nodes.shape.cols != 3 {
        return Err(PyValueError::new_err(
            "nodes that are not rows, columns and layers",
        ));
    }
    let (heights, shape, depth) = stack(heights)?;
    let (swim, swim_shape, swim_depth) = stack(swim)?;
    if swim_shape != shape || swim_depth != depth {
        return Err(PyValueError::new_err(
            "swim of another shape than the heights",
        ));
    }
    let walk = FloorWalk {
        nodes: nodes.values,
        heights,
        swim,
        shape,
        layers: depth,
        res: *res,
        indptr: graph.0.ints()?,
        indices: graph.1.ints()?,
        stair,
        hop,
    };
    let chain = flat(&chain)?;
    let hot = hot.as_ref().map(flat).transpose()?;
    py.detach(|| waycore::floor_straightened(&walk, chain, hot))
        .map_err(raised)
}
