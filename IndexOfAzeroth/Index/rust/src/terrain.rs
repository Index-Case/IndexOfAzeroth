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

use numpy::{Element, IntoPyArray, PyArray1, PyReadonlyArray2, PyUntypedArrayMethods};
use pyo3::exceptions::{PyException, PyKeyError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;
use waycore::{
    Costs, Drops, Fall, GridError, Layers, Marks, Mobs, Move, Moves, Rules, Shape, Slope, Swim,
};

pyo3::create_exception!(
    wayloop,
    LeftToPython,
    PyException,
    "A grid the compiled terrain pass leaves to nav's Python reference: every cell swum, a tilt that is not a number."
);

type Answer<'py> = (
    Bound<'py, PyArray1<i32>>,
    Bound<'py, PyArray1<i32>>,
    Bound<'py, PyAny>,
    Bound<'py, PyArray1<f64>>,
    Bound<'py, PyArray1<bool>>,
    Bound<'py, PyArray1<bool>>,
);

#[pyfunction]
pub fn terrain<'py>(
    py: Python<'py>,
    g: &Bound<'py, PyDict>,
    rules: &Bound<'py, PyDict>,
) -> PyResult<Answer<'py>> {
    let (shape, ground, arrays) = grid(g)?;
    let layers = arrays.layers(slice(&ground, shape)?, shape)?;
    let (priced, moves) = (rules_of(rules)?, moves_of(rules)?);
    let graph = py
        .detach(|| waycore::terrain_graph(shape, &layers, &priced, &moves))
        .map_err(raised)?;
    let costs = match graph.costs {
        Costs::Single(c) => c.into_pyarray(py).into_any(),
        Costs::Double(c) => c.into_pyarray(py).into_any(),
    };
    Ok((
        graph.rows.into_pyarray(py),
        graph.cols.into_pyarray(py),
        costs,
        graph.weights.into_pyarray(py),
        graph.ok.into_pyarray(py),
        graph.drop.into_pyarray(py),
    ))
}

#[pyfunction]
pub fn weights<'py>(
    py: Python<'py>,
    g: &Bound<'py, PyDict>,
    rules: &Bound<'py, PyDict>,
) -> PyResult<Bound<'py, PyArray1<f64>>> {
    let (shape, ground, arrays) = grid(g)?;
    let layers = arrays.layers(slice(&ground, shape)?, shape)?;
    let priced = rules_of(rules)?;
    let weights = py
        .detach(|| waycore::grid_weights(shape, &layers, &priced))
        .map_err(raised)?;
    Ok(weights.into_pyarray(py))
}

fn grid<'py>(g: &Bound<'py, PyDict>) -> PyResult<(Shape, PyReadonlyArray2<'py, f32>, Arrays<'py>)> {
    let read = Read { g };
    let ground = read.required::<f32>("ground")?;
    let shape = match ground.shape() {
        [rows, cols] => Shape {
            rows: *rows,
            cols: *cols,
        },
        _ => return Err(PyValueError::new_err("the ground is not a grid")),
    };
    let arrays = Arrays {
        water: read.required("water")?,
        tilt: read.optional("tilt")?,
        holes: read.required("holes")?,
        hazard: read.required("hazard")?,
        trail: read.required("trail")?,
        building: read.required("building")?,
        ocean: read.optional("ocean")?,
        road: read.optional("road")?,
        walls: read.optional("walls")?,
        floored: read.optional("floored")?,
        barred: read.optional("barred")?,
        jumped: read.optional("jumped")?,
        danger: read.optional("danger")?,
        ring: read.optional("ring")?,
        worth: read.optional("worth")?,
        wild: read.optional("wild")?,
        pull: read.optional("pull")?,
        over: read.optional("over")?,
        capital: read.optional("capital")?,
    };
    Ok((shape, ground, arrays))
}

fn raised(error: GridError) -> PyErr {
    if error.left_to_reference() {
        LeftToPython::new_err(error.to_string())
    } else {
        PyValueError::new_err(error.to_string())
    }
}

struct Read<'a, 'py> {
    g: &'a Bound<'py, PyDict>,
}

impl<'py> Read<'_, 'py> {
    fn required<T: Element>(&self, key: &'static str) -> PyResult<PyReadonlyArray2<'py, T>> {
        self.optional(key)?
            .ok_or_else(|| raised(GridError::Missing(key)))
    }

    fn optional<T: Element>(&self, key: &str) -> PyResult<Option<PyReadonlyArray2<'py, T>>> {
        match self.g.get_item(key)? {
            Some(value) => Ok(Some(value.extract::<PyReadonlyArray2<'py, T>>()?)),
            None => Ok(None),
        }
    }
}

struct Arrays<'py> {
    water: PyReadonlyArray2<'py, f32>,
    tilt: Option<PyReadonlyArray2<'py, f32>>,
    holes: PyReadonlyArray2<'py, bool>,
    hazard: PyReadonlyArray2<'py, bool>,
    trail: PyReadonlyArray2<'py, bool>,
    building: PyReadonlyArray2<'py, bool>,
    ocean: Option<PyReadonlyArray2<'py, bool>>,
    road: Option<PyReadonlyArray2<'py, bool>>,
    walls: Option<PyReadonlyArray2<'py, bool>>,
    floored: Option<PyReadonlyArray2<'py, bool>>,
    barred: Option<PyReadonlyArray2<'py, u8>>,
    jumped: Option<PyReadonlyArray2<'py, u8>>,
    danger: Option<PyReadonlyArray2<'py, f32>>,
    ring: Option<PyReadonlyArray2<'py, f32>>,
    worth: Option<PyReadonlyArray2<'py, f32>>,
    wild: Option<PyReadonlyArray2<'py, bool>>,
    pull: Option<PyReadonlyArray2<'py, bool>>,
    over: Option<PyReadonlyArray2<'py, bool>>,
    capital: Option<PyReadonlyArray2<'py, bool>>,
}

impl<'py> Arrays<'py> {
    fn layers<'a>(&'a self, ground: &'a [f32], shape: Shape) -> PyResult<Layers<'a>> {
        Ok(Layers {
            ground,
            water: slice(&self.water, shape)?,
            tilt: maybe(&self.tilt, shape)?,
            holes: slice(&self.holes, shape)?,
            hazard: slice(&self.hazard, shape)?,
            trail: slice(&self.trail, shape)?,
            building: slice(&self.building, shape)?,
            ocean: maybe(&self.ocean, shape)?,
            road: maybe(&self.road, shape)?,
            walls: maybe(&self.walls, shape)?,
            floored: maybe(&self.floored, shape)?,
            barred: maybe(&self.barred, shape)?,
            jumped: maybe(&self.jumped, shape)?,
            danger: maybe(&self.danger, shape)?,
            ring: maybe(&self.ring, shape)?,
            worth: maybe(&self.worth, shape)?,
            wild: maybe(&self.wild, shape)?,
            pull: maybe(&self.pull, shape)?,
            over: maybe(&self.over, shape)?,
            capital: maybe(&self.capital, shape)?,
        })
    }
}

pub(crate) fn slice<'a, T: Element>(
    array: &'a PyReadonlyArray2<'_, T>,
    shape: Shape,
) -> PyResult<&'a [T]> {
    if array.shape() != [shape.rows, shape.cols] {
        return Err(PyValueError::new_err(
            "a layer of another shape than the ground",
        ));
    }
    if !array.is_c_contiguous() {
        return Err(PyValueError::new_err("a layer not held in row order"));
    }
    array
        .as_slice()
        .map_err(|e| PyValueError::new_err(e.to_string()))
}

fn maybe<'a, T: Element>(
    array: &'a Option<PyReadonlyArray2<'_, T>>,
    shape: Shape,
) -> PyResult<Option<&'a [T]>> {
    array.as_ref().map(|a| slice(a, shape)).transpose()
}

fn number(rules: &Bound<'_, PyDict>, key: &str) -> PyResult<f64> {
    rules
        .get_item(key)?
        .ok_or_else(|| PyKeyError::new_err(key.to_owned()))?
        .extract::<f64>()
}

fn flag(rules: &Bound<'_, PyDict>, key: &str) -> PyResult<bool> {
    rules
        .get_item(key)?
        .ok_or_else(|| PyKeyError::new_err(key.to_owned()))?
        .extract::<bool>()
}

fn rules_of(rules: &Bound<'_, PyDict>) -> PyResult<Rules> {
    let n = |key: &str| number(rules, key);
    let swim = Swim {
        depth: n("swim_depth")?,
        price: n("swim_price")?,
        base: n("swim_base")?,
        ocean: n("ocean_cost")?,
        offshore_from: n("offshore_from")?,
        offshore_span: n("offshore_span")?,
        offshore_cost: n("offshore_cost")?,
    };
    let slope = Slope {
        easy_up: n("easy_up")?,
        max_up: n("max_up")?,
        climb: n("climb")?,
        steep_cost: n("steep_cost")?,
        scramble: n("scramble")?,
        up_move: n("up_move")?,
        up_price: n("up_price")?,
    };
    let mobs = Mobs {
        danger_cost: n("danger_cost")?,
        cap: n("danger_cap")?,
        ring_cost: n("ring_cost")?,
        seek_floor: n("seek_floor")?,
        seek_gain: n("seek_gain")?,
    };
    let marks = Marks {
        wild: n("wild")?,
        building: n("building")?,
        road: n("road")?,
        path: n("path")?,
        gather: n("gather")?,
        over_road: n("over_road")?,
        over: n("over")?,
        capital: n("capital")?,
    };
    let drops = Drops {
        down: n("down")?,
        jump_least: n("jump_least")?,
        jump_most: n("jump_most")?,
    };
    Ok(Rules {
        cell: n("cell")?,
        ghost: flag(rules, "ghost")?,
        swim,
        slope,
        mobs,
        marks,
        drops,
        fall: fall_of(rules)?,
    })
}

fn fall_of(rules: &Bound<'_, PyDict>) -> PyResult<Fall> {
    let n = |key: &str| number(rules, key);
    let most = rules
        .get_item("fall_most")?
        .ok_or_else(|| PyKeyError::new_err("fall_most"))?
        .extract::<Option<f64>>()?;
    Ok(Fall {
        most,
        safe: n("fall_safe")?,
        guard: flag(rules, "guard")?,
        guard_float: flag(rules, "guard_float")?,
        guard_cost: n("guard_cost")?,
        run_float: n("run_float")?,
        drop_cost: n("drop_cost")?,
        margin: n("fall_margin")?,
        from: n("fall_from")?,
        share: n("fall_share")?,
        off: n("fall_off")?,
        run_speed: n("run_speed")?,
        top_seconds: n("top_seconds")?,
        top_yards: n("top_yards")?,
        pull: n("fall_pull")?,
        top_speed: n("fall_top")?,
        health_run: n("health_run")?,
    })
}

fn moves_of(rules: &Bound<'_, PyDict>) -> PyResult<Moves> {
    let listed = |key: &str| -> PyResult<Vec<Move>> {
        let pairs = rules
            .get_item(key)?
            .ok_or_else(|| PyKeyError::new_err(key.to_owned()))?
            .extract::<Vec<(isize, isize)>>()?;
        Ok(pairs.into_iter().map(|(dr, dc)| Move { dr, dc }).collect())
    };
    let yards = rules
        .get_item("yards")?
        .ok_or_else(|| PyKeyError::new_err("yards"))?
        .extract::<Vec<f64>>()?;
    Moves::new(&listed("steps")?, &listed("jumps")?, &yards).map_err(raised)
}
