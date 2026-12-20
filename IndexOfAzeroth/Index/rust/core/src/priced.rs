// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use crate::cells::Cells;
use crate::error::GridError;
use crate::grid::{Layers, Moves, Shape, at, mark};
use crate::masks::Masks;
use crate::number::{max32, max64, unit64};
use crate::rules::Rules;

#[derive(Debug, Clone, PartialEq)]
pub enum Costs {
    Single(Vec<f32>),
    Double(Vec<f64>),
}

#[derive(Debug)]
pub(crate) struct Edges {
    pub rows: Vec<i32>,
    pub cols: Vec<i32>,
    pub costs: Costs,
}

pub(crate) struct Pricing<'a> {
    pub shape: Shape,
    pub layers: &'a Layers<'a>,
    pub rules: &'a Rules,
    pub moves: &'a Moves,
    pub cells: &'a Cells,
    pub weights: &'a [f64],
    pub flat: Option<&'a [f64]>,
}

#[derive(Clone, Copy, Debug)]
enum Price {
    Plain(f64),
    Fall(f64),
    Guard(f32),
}

impl Price {
    fn kept(self, fell: bool) -> f64 {
        match self {
            Price::Plain(cost) if fell => f64::from(cost as f32),
            Price::Plain(cost) => cost,
            Price::Fall(cost) => f64::from(cost as f32),
            Price::Guard(cost) => f64::from(cost),
        }
    }
}

impl Pricing<'_> {
    pub(crate) fn edges(&self, masks: &Masks) -> Result<Edges, GridError> {
        let mut rows = Vec::new();
        let mut cols = Vec::new();
        let mut costs = Vec::new();
        let mut prices = Vec::new();
        let (mut every_single, mut any) = (true, false);
        let moves = self.moves.steps.iter().map(|s| (s.at, s.mv, s.yards));
        for (plane, mv, yards) in
            moves.chain(self.moves.jumps.iter().map(|j| (j.at, j.mv, j.yards)))
        {
            let (ok, drop) = masks.plane(plane)?;
            if !ok.iter().any(|&allowed| allowed) {
                continue;
            }
            prices.clear();
            let mut fell = false;
            let (sources, columns) = mv.sources(self.shape);
            for row in sources {
                for col in columns.clone() {
                    let from = self.shape.cell(row, col)?;
                    if !at(ok, from)? {
                        continue;
                    }
                    let to = mv.from(self.shape, from)?;
                    let (price, falls) = self.price(yards, from, to, at(drop, from)?)?;
                    fell |= falls;
                    rows.push(node(from)?);
                    cols.push(node(to)?);
                    prices.push(price);
                }
            }
            costs.extend(prices.iter().map(|p| p.kept(fell)));
            every_single &= fell;
            any = true;
        }
        let costs = if any && every_single {
            Costs::Single(costs.iter().map(|&c| c as f32).collect())
        } else {
            Costs::Double(costs)
        };
        Ok(Edges { rows, cols, costs })
    }

    fn price(
        &self,
        yards: f64,
        from: usize,
        to: usize,
        dropped: bool,
    ) -> Result<(Price, bool), GridError> {
        let (cells, rules) = (self.cells, self.rules);
        let (top, foot) = (at(&cells.height, from)?, at(&cells.height, to)?);
        let rise_most = (yards * rules.slope.up_price) as f32;
        let wet = at(&cells.swim, from)? && at(&cells.swim, to)?;
        let trail = at(self.layers.trail, from)? && at(self.layers.trail, to)?;
        let steep = foot - top > rise_most && !wet && !trail;
        let scramble = f64::from(if steep {
            rules.slope.scramble as f32
        } else {
            0.0f32
        });
        let mut cost = yards
            * max64(
                (at(self.weights, from)? + at(self.weights, to)?) / 2.0,
                scramble,
            );
        if let Some(flat) = self.flat {
            if foot < top {
                cost = yards * (at(flat, from)? + at(flat, to)?) / 2.0;
            }
        }
        let drop_cost = f64::from(if dropped {
            rules.fall.drop_cost as f32
        } else {
            0.0f32
        });
        let mut price = Price::Plain(cost + drop_cost);
        let fell = top - foot;
        let falls = rules.fall_most().is_some()
            && dropped
            && (fell > rise_most || yards > rules.cell * 1.5);
        if falls {
            price = Price::Fall(self.fall_price(f64::from(fell), cost));
        }
        if rules.fall.guard {
            if let Some(guarded) = self.guarded(yards, from, to, dropped)? {
                price = Price::Guard(guarded);
            }
        }
        Ok((price, falls))
    }

    fn guarded(
        &self,
        yards: f64,
        from: usize,
        to: usize,
        dropped: bool,
    ) -> Result<Option<f32>, GridError> {
        let (cells, fall) = (self.cells, self.rules.fall);
        let most = fall.most.ok_or(GridError::Missing("fall_most"))? as f32;
        let face = cells.face.as_deref();
        let (top, foot) = (at(&cells.height, from)?, at(&cells.height, to)?);
        let (face_from, face_to) = (mark(face, from)?, mark(face, to)?);
        if !(dropped && (face_from || face_to || top - foot > most)) {
            return Ok(None);
        }
        let down = if fall.guard_float {
            max32(yards as f32, (top - foot) * fall.run_float as f32)
        } else {
            yards as f32
        };
        let leaves = if face_from {
            0.0f32
        } else {
            (fall.drop_cost + fall.guard_cost) as f32
        };
        Ok(Some(down + leaves))
    }

    fn fall_price(&self, yards: f64, walk: f64) -> f64 {
        let fall = self.rules.fall;
        let landed = max64(yards - fall.safe, 0.0) + fall.margin;
        let share = if landed < fall.from {
            0.0
        } else {
            unit64(fall.share * landed - fall.off)
        };
        let fallen = max64(yards, 0.0);
        let seconds = if fallen <= fall.top_yards {
            (2.0 * fallen / fall.pull).sqrt()
        } else {
            fall.top_seconds + (fallen - fall.top_yards) / fall.top_speed
        };
        max64(walk, fall.run_speed * seconds) + fall.drop_cost + fall.health_run * share
    }
}

fn node(cell: usize) -> Result<i32, GridError> {
    i32::try_from(cell).map_err(|_| GridError::TooManyCells(cell))
}
