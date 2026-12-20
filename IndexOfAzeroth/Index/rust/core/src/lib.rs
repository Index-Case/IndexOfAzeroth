// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
mod arrays;
mod cells;
mod csr;
mod error;
mod floors;
mod grid;
mod masks;
mod number;
mod priced;
mod rules;
mod shore;
mod straight;
mod weights;

pub use arrays::{Floats, Ints};
pub use csr::{Compressed, Pieces, joined};
pub use error::{FloorError, GridError, JoinError, StraightError};
pub use floors::{
    CellBox, Floor, FloorEdges, FloorMoves, FloorPrices, JoinGround, Joins, NodeMap, Reach,
    floor_edges, meeting_pairs,
};
pub use grid::{Jump, Layers, Move, Moves, Shape, Step};
pub use priced::Costs;
pub use rules::{Drops, Fall, Marks, Mobs, Rules, Slope, Swim};
pub use straight::{
    Cell, FloorWalk, Plane, StepMask, TerrainLine, Walls, YardGrid, floor_straightened,
    straightened,
};

#[derive(Debug)]
pub struct TerrainGraph {
    pub rows: Vec<i32>,
    pub cols: Vec<i32>,
    pub costs: Costs,
    pub weights: Vec<f64>,
    pub ok: Vec<bool>,
    pub drop: Vec<bool>,
}

pub fn grid_weights(
    shape: Shape,
    layers: &Layers<'_>,
    rules: &Rules,
) -> Result<Vec<f64>, GridError> {
    layers.check(shape)?;
    let swim = cells::on_water(layers, rules);
    weights::cell_weights(shape, layers, rules, &swim, true)
}

pub fn terrain_graph(
    shape: Shape,
    layers: &Layers<'_>,
    rules: &Rules,
    moves: &Moves,
) -> Result<TerrainGraph, GridError> {
    layers.check(shape)?;
    let cells = cells::Cells::of(shape, layers, rules)?;
    let weights = weights::cell_weights(shape, layers, rules, &cells.swim, true)?;
    let flat = match (rules.ghost, layers.tilt) {
        (true, Some(_)) => Some(weights::cell_weights(
            shape,
            layers,
            rules,
            &cells.swim,
            false,
        )?),
        _ => None,
    };
    let masks = masks::Masks::of(shape, layers, rules, moves, &cells)?;
    let costs = priced::Pricing {
        shape,
        layers,
        rules,
        moves,
        cells: &cells,
        weights: &weights,
        flat: flat.as_deref(),
    };
    let edges = costs.edges(&masks)?;
    Ok(TerrainGraph {
        rows: edges.rows,
        cols: edges.cols,
        costs: edges.costs,
        weights,
        ok: masks.ok,
        drop: masks.drop,
    })
}
