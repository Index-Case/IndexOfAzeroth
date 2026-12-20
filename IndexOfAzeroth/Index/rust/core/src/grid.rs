// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use crate::error::GridError;
use std::ops::Range;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Shape {
    pub rows: usize,
    pub cols: usize,
}

impl Shape {
    pub fn cells(self) -> Result<usize, GridError> {
        self.rows.checked_mul(self.cols).ok_or(GridError::OffGrid)
    }

    pub fn cell(self, row: usize, col: usize) -> Result<usize, GridError> {
        row.checked_mul(self.cols)
            .and_then(|start| start.checked_add(col))
            .ok_or(GridError::OffGrid)
    }

    pub fn check<T>(self, layer: &'static str, cells: &[T]) -> Result<(), GridError> {
        let want = self.cells()?;
        if cells.len() == want {
            Ok(())
        } else {
            Err(GridError::LayerSize {
                layer,
                got: cells.len(),
                want,
            })
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Move {
    pub dr: isize,
    pub dc: isize,
}

impl Move {
    pub fn sources(self, shape: Shape) -> (Range<usize>, Range<usize>) {
        (span(self.dr, shape.rows), span(self.dc, shape.cols))
    }

    pub fn from(self, shape: Shape, cell: usize) -> Result<usize, GridError> {
        let cols = isize::try_from(shape.cols).map_err(|_| GridError::OffGrid)?;
        let on = self
            .dr
            .checked_mul(cols)
            .and_then(|rows| rows.checked_add(self.dc))
            .ok_or(GridError::OffGrid)?;
        cell.checked_add_signed(on).ok_or(GridError::OffGrid)
    }

    pub fn half(self) -> Move {
        Move {
            dr: self.dr.div_euclid(2),
            dc: self.dc.div_euclid(2),
        }
    }

    pub fn back(self) -> Move {
        Move {
            dr: -self.dr,
            dc: -self.dc,
        }
    }
}

fn span(by: isize, len: usize) -> Range<usize> {
    let start = by.min(0).unsigned_abs();
    let end = len.saturating_sub(by.max(0).unsigned_abs());
    start..end.max(start)
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Step {
    pub mv: Move,
    pub at: usize,
    pub back: usize,
    pub yards: f64,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Jump {
    pub mv: Move,
    pub at: usize,
    pub over: Step,
    pub yards: f64,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Moves {
    pub steps: Vec<Step>,
    pub jumps: Vec<Jump>,
}

impl Moves {
    pub fn new(steps: &[Move], jumps: &[Move], yards: &[f64]) -> Result<Moves, GridError> {
        if steps.len() != 8 || jumps.len() != 8 || yards.len() != 16 {
            return Err(GridError::Moves);
        }
        let place = |mv: Move| steps.iter().position(|s| *s == mv).ok_or(GridError::Moves);
        let placed = steps
            .iter()
            .zip(yards)
            .enumerate()
            .map(|(at, (&mv, &y))| {
                Ok(Step {
                    mv,
                    at,
                    back: place(mv.back())?,
                    yards: y,
                })
            })
            .collect::<Result<Vec<_>, GridError>>()?;
        let jumped = jumps
            .iter()
            .zip(yards.iter().skip(8))
            .enumerate()
            .map(|(k, (&mv, &y))| {
                let over = placed
                    .get(place(mv.half())?)
                    .copied()
                    .ok_or(GridError::Moves)?;
                let twice = Move {
                    dr: over.mv.dr * 2,
                    dc: over.mv.dc * 2,
                };
                if twice != mv {
                    return Err(GridError::Moves);
                }
                Ok(Jump {
                    mv,
                    at: k + 8,
                    over,
                    yards: y,
                })
            })
            .collect::<Result<Vec<_>, GridError>>()?;
        Ok(Moves {
            steps: placed,
            jumps: jumped,
        })
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Layers<'a> {
    pub ground: &'a [f32],
    pub water: &'a [f32],
    pub tilt: Option<&'a [f32]>,
    pub holes: &'a [bool],
    pub hazard: &'a [bool],
    pub trail: &'a [bool],
    pub building: &'a [bool],
    pub ocean: Option<&'a [bool]>,
    pub road: Option<&'a [bool]>,
    pub walls: Option<&'a [bool]>,
    pub floored: Option<&'a [bool]>,
    pub barred: Option<&'a [u8]>,
    pub jumped: Option<&'a [u8]>,
    pub danger: Option<&'a [f32]>,
    pub ring: Option<&'a [f32]>,
    pub worth: Option<&'a [f32]>,
    pub wild: Option<&'a [bool]>,
    pub pull: Option<&'a [bool]>,
    pub over: Option<&'a [bool]>,
    pub capital: Option<&'a [bool]>,
}

impl Layers<'_> {
    pub fn check(&self, shape: Shape) -> Result<(), GridError> {
        shape.check("ground", self.ground)?;
        shape.check("water", self.water)?;
        shape.check("holes", self.holes)?;
        shape.check("hazard", self.hazard)?;
        shape.check("trail", self.trail)?;
        shape.check("building", self.building)?;
        let floats = [
            ("tilt", self.tilt),
            ("danger", self.danger),
            ("ring", self.ring),
            ("worth", self.worth),
        ];
        for (name, layer) in floats {
            layer.map_or(Ok(()), |cells| shape.check(name, cells))?;
        }
        let marks = [
            ("ocean", self.ocean),
            ("road", self.road),
            ("walls", self.walls),
            ("floored", self.floored),
            ("wild", self.wild),
            ("pull", self.pull),
            ("over", self.over),
            ("capital", self.capital),
        ];
        for (name, layer) in marks {
            layer.map_or(Ok(()), |cells| shape.check(name, cells))?;
        }
        for (name, layer) in [("barred", self.barred), ("jumped", self.jumped)] {
            layer.map_or(Ok(()), |cells| shape.check(name, cells))?;
        }
        Ok(())
    }
}

pub(crate) fn at<T: Copy>(layer: &[T], cell: usize) -> Result<T, GridError> {
    layer.get(cell).copied().ok_or(GridError::OffGrid)
}

pub(crate) fn mark(layer: Option<&[bool]>, cell: usize) -> Result<bool, GridError> {
    layer.map_or(Ok(false), |cells| at(cells, cell))
}
