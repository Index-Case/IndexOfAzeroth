// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use thiserror::Error;

#[derive(Debug, Error, Clone, PartialEq, Eq)]
pub enum GridError {
    #[error("the layer {layer} holds {got} cells where the grid has {want}")]
    LayerSize {
        layer: &'static str,
        got: usize,
        want: usize,
    },
    #[error("a cell off the grid")]
    OffGrid,
    #[error("the moves are not 8 steps each with its way back and 8 jumps over a step")]
    Moves,
    #[error("{0} cells are more than an i32 numbers")]
    TooManyCells(usize),
    #[error("no cell of the grid is land")]
    NoLand,
    #[error("a cell's tilt is not a number")]
    TiltGap,
    #[error("the layer {0} is missing")]
    Missing(&'static str),
}

#[derive(Debug, Error, Clone, PartialEq, Eq)]
pub enum FloorError {
    #[error("the {what} hold {got} values where {want} go with them")]
    Lengths {
        what: &'static str,
        got: usize,
        want: usize,
    },
    #[error("a {0} lies past the array it is looked up in")]
    OffArray(&'static str),
    #[error("a node's number in the search's graph passes an i64")]
    Overflow,
}

#[derive(Debug, Error, Clone, PartialEq, Eq)]
pub enum JoinError {
    #[error("the {what} hold {got} edges where the rows hold {want}")]
    Lengths {
        what: &'static str,
        got: usize,
        want: usize,
    },
    #[error("a {0} lies off the graph's nodes")]
    OffGraph(&'static str),
    #[error("more nodes or edges than an i32 numbers")]
    TooMany,
}

#[derive(Debug, Error, Clone, PartialEq, Eq)]
pub enum StraightError {
    #[error("a {0} lies past the array it is looked up in")]
    OffArray(&'static str),
    #[error("a step of {0} rows and {1} columns has no mask of walks")]
    NoStep(i64, i64),
    #[error("a line too long to look at along its yards")]
    TooFar,
}

impl GridError {
    pub fn left_to_reference(&self) -> bool {
        match self {
            GridError::TooManyCells(_)
            | GridError::NoLand
            | GridError::TiltGap
            | GridError::Missing(_) => true,
            GridError::LayerSize { .. } | GridError::OffGrid | GridError::Moves => false,
        }
    }
}
