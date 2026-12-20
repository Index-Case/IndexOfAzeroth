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

use crate::{arrays::flat, Entry, Walked, NO_NODE};
use numpy::{IntoPyArray, PyReadonlyArray1};
use pyo3::prelude::*;
use std::collections::BinaryHeap;

struct Graph<'a> {
    starts: &'a [i32],
    columns: &'a [i32],
    costs: &'a [f64],
}

type End = (usize, f64);

struct Search {
    dist: Vec<f64>,
    pred: Vec<i32>,
    queue: BinaryHeap<Entry>,
}

impl Search {
    fn relax(&mut self, from: usize, node: usize, cost: f64) -> Option<()> {
        let known = self.dist.get_mut(node)?;
        if cost < *known {
            *known = cost;
            *self.pred.get_mut(node)? = from as i32;
            self.queue.push(Entry {
                d: cost,
                v: node as u32,
            });
        }
        Some(())
    }
}

impl Graph<'_> {
    fn walk(&self, seeds: &[End], sinks: &[End]) -> Option<Search> {
        let source = self.starts.len().checked_sub(1)?;
        let target = source + 1;
        if target > i32::MAX as usize {
            return None;
        }
        let mut state = Search {
            dist: vec![f64::INFINITY; target + 1],
            pred: vec![NO_NODE; target + 1],
            queue: BinaryHeap::with_capacity(seeds.len()),
        };
        *state.dist.get_mut(source)? = 0.0;
        for &(node, cost) in seeds {
            if node >= source {
                return None;
            }
            state.relax(source, node, cost)?;
        }
        let mut finish = vec![f64::INFINITY; source];
        for &(node, cost) in sinks {
            *finish.get_mut(node)? = cost;
        }
        while let Some(Entry { d, v }) = state.queue.pop() {
            let from = v as usize;
            if from == target {
                break;
            }
            if d > *state.dist.get(from)? {
                continue;
            }
            let range = *self.starts.get(from)? as usize..*self.starts.get(from + 1)? as usize;
            let cols = self.columns.get(range.clone())?;
            let costs = self.costs.get(range)?;
            for (&node, &cost) in cols.iter().zip(costs) {
                if node as usize >= source || cost < 0.0 {
                    return None;
                }
                state.relax(from, node as usize, d + cost)?;
            }
            let last = *finish.get(from)?;
            if last.is_finite() {
                state.relax(from, target, d + last)?;
            }
        }
        Some(state)
    }
}

#[pyfunction]
pub(crate) fn regional_walk<'py>(
    py: Python<'py>,
    indptr: PyReadonlyArray1<'py, i32>,
    indices: PyReadonlyArray1<'py, i32>,
    data: PyReadonlyArray1<'py, f64>,
    seeds: Vec<End>,
    sinks: Vec<End>,
) -> PyResult<Option<Walked<'py>>> {
    let graph = Graph {
        starts: flat(&indptr)?,
        columns: flat(&indices)?,
        costs: flat(&data)?,
    };
    Ok(py
        .detach(|| graph.walk(&seeds, &sinks))
        .map(|s| (s.dist.into_pyarray(py), s.pred.into_pyarray(py))))
}

#[pyfunction]
pub(crate) fn regional_danger<'py>(
    py: Python<'py>,
    heights: PyReadonlyArray1<'py, f64>,
    mobs: PyReadonlyArray1<'py, f32>,
    nearby: Vec<Vec<usize>>,
    within: f64,
) -> PyResult<Bound<'py, numpy::PyArray1<f32>>> {
    let heights = flat(&heights)?;
    let mobs = flat(&mobs)?;
    let hot = py
        .detach(|| floor_heat(heights, mobs, &nearby, within))
        .ok_or_else(|| pyo3::exceptions::PyValueError::new_err("Invalid floor or mob index"))?;
    Ok(hot.into_pyarray(py))
}

fn floor_heat(
    heights: &[f64],
    mobs: &[f32],
    nearby: &[Vec<usize>],
    within: f64,
) -> Option<Vec<f32>> {
    let (pairs, rest) = mobs.as_chunks::<2>();
    if !rest.is_empty() || pairs.len() != nearby.len() {
        return None;
    }
    let mut hot = vec![0.0_f32; heights.len()];
    for (&[weight, z], floors) in pairs.iter().zip(nearby) {
        for &i in floors {
            if (*heights.get(i)? - f64::from(z)).abs() <= within {
                *hot.get_mut(i)? += weight;
            }
        }
    }
    Some(hot)
}

#[pyfunction]
pub(crate) fn closest_reached(
    py: Python<'_>,
    nodes: PyReadonlyArray1<'_, i64>,
    distances: PyReadonlyArray1<'_, f64>,
    costs: PyReadonlyArray1<'_, f64>,
) -> PyResult<Option<usize>> {
    let (nodes, distances, costs) = (flat(&nodes)?, flat(&distances)?, flat(&costs)?);
    Ok(py.detach(|| closest(nodes, distances, costs)))
}

fn closest(nodes: &[i64], distances: &[f64], costs: &[f64]) -> Option<usize> {
    if nodes.len() != distances.len() {
        return None;
    }
    let mut best = None;
    let mut beyond = f64::INFINITY;
    for (i, &distance) in distances.iter().enumerate() {
        if distance > beyond {
            continue;
        }
        if !distance.is_finite() {
            return None;
        }
        let rounded = (distance * 10.).round_ties_even() / 10.;
        let node = *nodes.get(i)? as usize;
        let cost = *costs.get(node)?;
        if best.is_none_or(|(d, c, _)| rounded < d || (rounded == d && cost < c)) {
            best = Some((rounded, cost, i));
            beyond = rounded + 0.1;
        }
    }
    best.map(|(_, _, i)| i)
}

type Connections = Vec<(i64, (f64, usize))>;

#[pyfunction]
pub(crate) fn best_connections(
    py: Python<'_>,
    nodes: PyReadonlyArray1<'_, i64>,
    local: PyReadonlyArray1<'_, i64>,
    costs: PyReadonlyArray1<'_, f64>,
) -> PyResult<Option<Connections>> {
    let (nodes, local, costs) = (flat(&nodes)?, flat(&local)?, flat(&costs)?);
    Ok(py.detach(|| connections(nodes, local, costs)))
}

fn connections(nodes: &[i64], local: &[i64], costs: &[f64]) -> Option<Connections> {
    if nodes.len() != local.len() {
        return None;
    }
    let mut positions = std::collections::HashMap::with_capacity(nodes.len() / 8);
    let mut result = Connections::with_capacity(nodes.len() / 8);
    for (&node, &at) in nodes.iter().zip(local) {
        if node < 0 {
            continue;
        }
        let cost = *costs.get(at as usize)?;
        let position = *positions.entry(node).or_insert(result.len());
        if let Some((_, best)) = result.get_mut(position) {
            if cost < best.0 {
                *best = (cost, at as usize);
            }
        } else {
            result.push((node, (cost, at as usize)));
        }
    }
    Some(result)
}

impl Graph<'_> {
    fn reach(&self, sources: &[usize]) -> Option<Vec<bool>> {
        let n = self.starts.len().checked_sub(1)?;
        let mut reached = vec![false; n];
        let mut stack = Vec::from(sources);
        for &s in sources {
            *reached.get_mut(s)? = true;
        }
        while let Some(node) = stack.pop() {
            let range = *self.starts.get(node)? as usize..*self.starts.get(node + 1)? as usize;
            for (&dest, &cost) in self
                .columns
                .get(range.clone())?
                .iter()
                .zip(self.costs.get(range)?)
            {
                if !cost.is_finite() {
                    continue;
                }
                if !(0.0..=1e280).contains(&cost) {
                    return None;
                }
                let seen = reached.get_mut(dest as usize)?;
                if !*seen {
                    *seen = true;
                    stack.push(dest as usize);
                }
            }
        }
        Some(reached)
    }
}

#[pyfunction]
pub(crate) fn regional_reach<'py>(
    py: Python<'py>,
    indptr: PyReadonlyArray1<'py, i32>,
    indices: PyReadonlyArray1<'py, i32>,
    data: PyReadonlyArray1<'py, f64>,
    sources: Vec<usize>,
) -> PyResult<Option<Bound<'py, numpy::PyArray1<bool>>>> {
    let graph = Graph {
        starts: flat(&indptr)?,
        columns: flat(&indices)?,
        costs: flat(&data)?,
    };
    Ok(py
        .detach(|| graph.reach(&sources))
        .map(|mask| mask.into_pyarray(py)))
}
