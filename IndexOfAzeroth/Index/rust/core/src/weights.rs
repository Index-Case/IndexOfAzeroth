// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use crate::error::GridError;
use crate::grid::{Layers, Shape, at, mark};
use crate::number::{max32, min32, unit32, unit64};
use crate::rules::Rules;
use crate::shore::land_distance;

pub(crate) fn cell_weights(
    shape: Shape,
    layers: &Layers<'_>,
    rules: &Rules,
    swim: &[bool],
    with_tilt: bool,
) -> Result<Vec<f64>, GridError> {
    let mut weight = swim_weights(shape, layers, rules, swim)?;
    if let (true, Some(tilt)) = (with_tilt, layers.tilt) {
        slope_factors(shape, tilt, layers.trail, rules, swim, &mut weight)?;
    }
    mob_factors(layers, rules, &mut weight)?;
    mark_factors(layers, rules, swim, &mut weight)?;
    Ok(weight)
}

fn swim_weights(
    shape: Shape,
    layers: &Layers<'_>,
    rules: &Rules,
    swim: &[bool],
) -> Result<Vec<f64>, GridError> {
    let rule = rules.swim;
    let swum = if rules.ghost { 1.0 } else { rule.price };
    let mut weight: Vec<f64> = swim.iter().map(|&s| if s { swum } else { 1.0 }).collect();
    if rules.ghost {
        return Ok(weight);
    }
    if let Some(ocean) = layers.ocean {
        for ((w, &s), &o) in weight.iter_mut().zip(swim).zip(ocean) {
            *w *= if s && o { rule.ocean } else { 1.0 };
        }
    }
    if swim.iter().any(|&s| s) {
        let out = land_distance(shape, swim)?;
        let lake = rule.price != rule.base;
        let share = (rule.price - 1.0) / (rule.base - 1.0);
        for (k, (w, (&s, &cells))) in weight.iter_mut().zip(swim.iter().zip(&out)).enumerate() {
            let yards = cells * rules.cell;
            let mut far = (rule.offshore_cost - 1.0)
                * unit64((yards - rule.offshore_from) / rule.offshore_span);
            if lake {
                far *= if mark(layers.ocean, k)? { 1.0 } else { share };
            }
            *w *= if s { 1.0 + far } else { 1.0 };
        }
    }
    Ok(weight)
}

fn slope_factors(
    shape: Shape,
    tilt: &[f32],
    trail: &[bool],
    rules: &Rules,
    swim: &[bool],
    weight: &mut [f64],
) -> Result<(), GridError> {
    let rule = rules.slope;
    let near = steepest_near(shape, tilt)?;
    let (easy, span, steep, limit) = (
        rule.easy_up as f32,
        (rule.max_up - rule.easy_up) as f32,
        rule.steep_cost as f32,
        rule.max_up as f32,
    );
    for ((w, &s), &n) in weight.iter_mut().zip(swim).zip(&near) {
        let factor = if s {
            1.0f32
        } else {
            1.0f32 + steep * unit32((n - easy) / span)
        };
        *w *= f64::from(factor);
    }
    for (((w, &s), &t), &tr) in weight.iter_mut().zip(swim).zip(tilt).zip(trail) {
        *w *= if !s && !tr && t > limit {
            rule.scramble
        } else {
            1.0
        };
    }
    Ok(())
}

fn mob_factors(layers: &Layers<'_>, rules: &Rules, weight: &mut [f64]) -> Result<(), GridError> {
    let rule = rules.mobs;
    let (cost, cap, ring_cost) = (
        rule.danger_cost as f32,
        rule.cap as f32,
        rule.ring_cost as f32,
    );
    if let Some(danger) = layers.danger {
        for (w, &d) in weight.iter_mut().zip(danger) {
            *w *= f64::from(1.0f32 + cost * min32(d, cap));
        }
    }
    if let Some(ring) = layers.ring {
        let danger = layers.danger.ok_or(GridError::Missing("danger"))?;
        for ((w, &r), &d) in weight.iter_mut().zip(ring).zip(danger) {
            *w *= f64::from(if d > 0.0 {
                1.0f32
            } else {
                1.0f32 + ring_cost * min32(r, cap)
            });
        }
    }
    if let Some(worth) = layers.worth {
        let (floor, gain) = (rule.seek_floor as f32, rule.seek_gain as f32);
        for (w, &v) in weight.iter_mut().zip(worth) {
            *w *= f64::from(max32(floor, 1.0f32 - gain * min32(v, cap)));
        }
    }
    Ok(())
}

fn mark_factors(
    layers: &Layers<'_>,
    rules: &Rules,
    swim: &[bool],
    weight: &mut [f64],
) -> Result<(), GridError> {
    let rule = rules.marks;
    for (k, w) in weight.iter_mut().enumerate() {
        let painted = mark(layers.road, k)?;
        let walked = at(layers.trail, k)? && !painted;
        if let Some(wild) = layers.wild {
            let open = at(wild, k)? && !walked && !painted && !(at(swim, k)? && rules.ghost);
            *w *= if open { rule.wild } else { 1.0 };
        }
        let clear = match (layers.ring, layers.danger) {
            (Some(_), Some(danger)) => at(danger, k)? <= 0.0 || at(danger, k)?.is_nan(),
            (Some(_), None) => return Err(GridError::Missing("danger")),
            (None, _) => true,
        };
        let footprint = if at(layers.building, k)? {
            rule.building
        } else {
            1.0
        };
        let ground = if painted && clear {
            rule.road
        } else if walked && clear {
            rule.path
        } else {
            1.0
        };
        *w = *w * footprint * ground;
        if mark(layers.pull, k)? {
            *w = rule.gather;
        }
        if mark(layers.over, k)? {
            *w *= if painted { rule.over_road } else { rule.over };
        }
        if mark(layers.capital, k)? {
            *w *= rule.capital;
        }
    }
    Ok(())
}

fn steepest_near(shape: Shape, tilt: &[f32]) -> Result<Vec<f32>, GridError> {
    shape.check("tilt", tilt)?;
    if tilt.iter().any(|t| t.is_nan()) {
        return Err(GridError::TiltGap);
    }
    let mut across = Vec::with_capacity(tilt.len());
    for row in 0..shape.rows {
        let cells = row_of(tilt, shape, row)?;
        let last = shape.cols.saturating_sub(1);
        for col in 0..shape.cols {
            let (west, east) = (
                at(cells, col.saturating_sub(1))?,
                at(cells, (col + 1).min(last))?,
            );
            across.push(west.max(at(cells, col)?).max(east));
        }
    }
    let mut out = Vec::with_capacity(tilt.len());
    let last = shape.rows.saturating_sub(1);
    for row in 0..shape.rows {
        let above = row_of(&across, shape, row.saturating_sub(1))?;
        let below = row_of(&across, shape, (row + 1).min(last))?;
        let middle = row_of(&across, shape, row)?;
        out.extend(
            above
                .iter()
                .zip(middle)
                .zip(below)
                .map(|((&a, &m), &b)| a.max(m).max(b)),
        );
    }
    Ok(out)
}

fn row_of<T>(cells: &[T], shape: Shape, row: usize) -> Result<&[T], GridError> {
    let start = shape.cell(row, 0)?;
    let end = start.checked_add(shape.cols).ok_or(GridError::OffGrid)?;
    cells.get(start..end).ok_or(GridError::OffGrid)
}
