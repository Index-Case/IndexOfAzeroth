// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use crate::error::GridError;
use crate::grid::{Layers, Shape};
use crate::rules::Rules;

#[derive(Debug)]
pub(crate) struct Cells {
    pub swim: Vec<bool>,
    pub height: Vec<f32>,
    pub blocked: Vec<bool>,
    pub wall: Vec<bool>,
    pub face: Option<Vec<bool>>,
    pub hard: Option<Vec<bool>>,
}

impl Cells {
    pub(crate) fn of(shape: Shape, layers: &Layers<'_>, rules: &Rules) -> Result<Cells, GridError> {
        let cells = shape.cells()?;
        let swim = on_water(layers, rules);
        let height = layers
            .water
            .iter()
            .zip(layers.ground)
            .zip(&swim)
            .map(|((&w, &g), &s)| if s { w } else { g })
            .collect();
        let climb = rules.slope.climb as f32;
        let steep = if rules.ghost {
            None
        } else {
            Some(faces(
                layers.tilt.ok_or(GridError::Missing("tilt"))?,
                &swim,
                climb,
            ))
        };
        let blocked = blocked(layers, steep.as_deref());
        let hard = rules.fall.guard.then(|| blocked_open(layers));
        let face = (rules.ghost || rules.fall.guard).then(|| match layers.tilt {
            Some(tilt) => faces(tilt, &swim, climb),
            None => vec![false; cells],
        });
        let wall = match layers.walls {
            Some(walls) => blocked.iter().zip(walls).map(|(&b, &w)| b && w).collect(),
            None => vec![false; cells],
        };
        Ok(Cells {
            swim,
            height,
            blocked,
            wall,
            face,
            hard,
        })
    }
}

pub(crate) fn on_water(layers: &Layers<'_>, rules: &Rules) -> Vec<bool> {
    let depth = (if rules.ghost { 0.0 } else { rules.swim.depth }) as f32;
    layers
        .water
        .iter()
        .zip(layers.ground)
        .map(|(&w, &g)| !w.is_nan() && w - g > depth)
        .collect()
}

fn faces(tilt: &[f32], swim: &[bool], climb: f32) -> Vec<bool> {
    tilt.iter()
        .zip(swim)
        .map(|(&t, &s)| !s && t > climb)
        .collect()
}

fn blocked(layers: &Layers<'_>, steep: Option<&[bool]>) -> Vec<bool> {
    let open = blocked_open(layers);
    match steep {
        Some(steep) => open.iter().zip(steep).map(|(&b, &s)| b || s).collect(),
        None => open,
    }
}

fn blocked_open(layers: &Layers<'_>) -> Vec<bool> {
    let base = layers
        .ground
        .iter()
        .zip(layers.holes)
        .zip(layers.trail)
        .zip(layers.hazard)
        .map(|(((&g, &hole), &trail), &hazard)| ((g.is_nan() || hole) && !trail) || hazard);
    match layers.walls {
        Some(walls) => {
            let opened: Vec<bool> = match layers.floored {
                Some(floored) => layers
                    .trail
                    .iter()
                    .zip(floored)
                    .map(|(&t, &f)| t && !f)
                    .collect(),
                None => layers.trail.to_vec(),
            };
            base.zip(walls)
                .zip(opened)
                .map(|((b, &w), o)| b || (w && !o))
                .collect()
        }
        None => base.collect(),
    }
}
