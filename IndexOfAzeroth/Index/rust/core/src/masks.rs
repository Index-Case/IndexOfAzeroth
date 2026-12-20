// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use crate::cells::Cells;
use crate::error::GridError;
use crate::grid::{Jump, Layers, Moves, Shape, Step, at, mark};
use crate::rules::Rules;
use std::cmp::Ordering;

#[derive(Debug)]
pub(crate) struct Masks {
    pub ok: Vec<bool>,
    pub drop: Vec<bool>,
    cells: usize,
}

struct Ground<'a> {
    shape: Shape,
    layers: &'a Layers<'a>,
    rules: &'a Rules,
    cells: &'a Cells,
}

impl Masks {
    pub(crate) fn of(
        shape: Shape,
        layers: &Layers<'_>,
        rules: &Rules,
        moves: &Moves,
        cells: &Cells,
    ) -> Result<Masks, GridError> {
        let n = shape.cells()?;
        let planes = n.checked_mul(16).ok_or(GridError::OffGrid)?;
        let mut masks = Masks {
            ok: vec![false; planes],
            drop: vec![false; planes],
            cells: n,
        };
        let ground = Ground {
            shape,
            layers,
            rules,
            cells,
        };
        for step in &moves.steps {
            let (ok, drop) = masks.plane_mut(step.at)?;
            ground.step_plane(step, ok, drop)?;
        }
        for jump in &moves.jumps {
            let (ok, drop) = masks.plane_mut(jump.at)?;
            ground.jump_plane(jump, ok, drop)?;
        }
        Ok(masks)
    }

    pub(crate) fn plane(&self, at: usize) -> Result<(&[bool], &[bool]), GridError> {
        let range = self.range(at)?;
        let ok = self.ok.get(range.clone()).ok_or(GridError::OffGrid)?;
        let drop = self.drop.get(range).ok_or(GridError::OffGrid)?;
        Ok((ok, drop))
    }

    fn plane_mut(&mut self, at: usize) -> Result<(&mut [bool], &mut [bool]), GridError> {
        let range = self.range(at)?;
        let ok = self.ok.get_mut(range.clone()).ok_or(GridError::OffGrid)?;
        let drop = self.drop.get_mut(range).ok_or(GridError::OffGrid)?;
        Ok((ok, drop))
    }

    fn range(&self, at: usize) -> Result<std::ops::Range<usize>, GridError> {
        let start = at.checked_mul(self.cells).ok_or(GridError::OffGrid)?;
        Ok(start..start.checked_add(self.cells).ok_or(GridError::OffGrid)?)
    }
}

impl Ground<'_> {
    fn step_plane(&self, step: &Step, ok: &mut [bool], drop: &mut [bool]) -> Result<(), GridError> {
        let (rows, cols) = step.mv.sources(self.shape);
        let rise_most = (step.yards * self.rules.slope.up_move) as f32;
        let down = self.rules.drops.down as f32;
        for row in rows {
            for col in cols.clone() {
                let from = self.shape.cell(row, col)?;
                let to = step.mv.from(self.shape, from)?;
                let (allowed, dropped) = self.step_at(step, from, to, rise_most, down)?;
                set(ok, from, allowed)?;
                set(drop, from, dropped)?;
            }
        }
        Ok(())
    }

    fn step_at(
        &self,
        step: &Step,
        from: usize,
        to: usize,
        rise_most: f32,
        down: f32,
    ) -> Result<(bool, bool), GridError> {
        let cells = self.cells;
        let rise = at(&cells.height, to)? - at(&cells.height, from)?;
        let wet = at(&cells.swim, from)? && at(&cells.swim, to)?;
        let open = !marked(self.layers.barred, from, to, step.at, step.back)?;
        let free = !at(&cells.blocked, from)? && !at(&cells.blocked, to)? && open;
        let leap = marked(self.layers.jumped, from, to, step.at, step.back)?;
        let face = cells.face.as_deref();
        if self.rules.ghost {
            let level = !mark(face, from)? && !mark(face, to)? && (wet || rise <= rise_most);
            let allowed = free && (rise <= 0.0 || level);
            return Ok((allowed, allowed && leap));
        }
        let mut allowed = free && (wet || (rise <= rise_most && -rise <= down));
        let mut dropped = allowed && ((!wet && -rise > rise_most) || leap);
        if let Some(hard) = cells.hard.as_deref() {
            let fall = (mark(face, from)? || mark(face, to)?) || -rise > down;
            let guarded = !at(hard, from)? && !at(hard, to)? && open && !wet && rise <= 0.0 && fall;
            allowed |= guarded;
            dropped |= guarded;
        }
        Ok((allowed, dropped))
    }

    fn jump_plane(&self, jump: &Jump, ok: &mut [bool], drop: &mut [bool]) -> Result<(), GridError> {
        let (rows, cols) = jump.mv.sources(self.shape);
        let least = self.rules.drops.jump_least as f32;
        let most = self.rules.drops.jump_most as f32;
        for row in rows {
            for col in cols.clone() {
                let from = self.shape.cell(row, col)?;
                let allowed = self.jump_at(jump, from, least, most)?;
                set(ok, from, allowed)?;
                set(drop, from, allowed && !self.rules.ghost)?;
            }
        }
        Ok(())
    }

    fn jump_at(&self, jump: &Jump, from: usize, least: f32, most: f32) -> Result<bool, GridError> {
        let cells = self.cells;
        let over = jump.over;
        let middle = over.mv.from(self.shape, from)?;
        let to = jump.mv.from(self.shape, from)?;
        let (top, foot, between) = (
            at(&cells.height, from)?,
            at(&cells.height, to)?,
            at(&cells.height, middle)?,
        );
        let fall = top - foot;
        let stood =
            !at(&cells.blocked, from)? && !at(&cells.blocked, to)? && !at(&cells.swim, from)?;
        let face = at(&cells.blocked, middle)? && !at(&cells.wall, middle)?;
        let open = !marked(self.layers.barred, from, middle, over.at, over.back)?
            && !marked(self.layers.barred, middle, to, over.at, over.back)?;
        Ok(stood && face && fall > least && fall <= most && not_above(between, top + 1.0) && open)
    }
}

fn marked(
    grid: Option<&[u8]>,
    a: usize,
    b: usize,
    d: usize,
    back: usize,
) -> Result<bool, GridError> {
    match grid {
        Some(bits) => Ok(bit(at(bits, a)?, d)? || bit(at(bits, b)?, back)?),
        None => Ok(false),
    }
}

fn bit(byte: u8, d: usize) -> Result<bool, GridError> {
    let shift = u32::try_from(d).map_err(|_| GridError::Moves)?;
    byte.checked_shr(shift)
        .map(|b| b & 1 == 1)
        .ok_or(GridError::Moves)
}

fn not_above(a: f32, b: f32) -> bool {
    a.partial_cmp(&b) != Some(Ordering::Greater)
}

fn set(plane: &mut [bool], cell: usize, value: bool) -> Result<(), GridError> {
    *plane.get_mut(cell).ok_or(GridError::OffGrid)? = value;
    Ok(())
}
