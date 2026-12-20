// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use crate::error::GridError;
use crate::grid::Shape;

pub(crate) fn land_distance(shape: Shape, swim: &[bool]) -> Result<Vec<f64>, GridError> {
    shape.check("swim", swim)?;
    if swim.iter().all(|&s| s) {
        return Err(GridError::NoLand);
    }
    let down = column_gaps(shape, swim)?;
    let mut out = Vec::with_capacity(swim.len());
    let mut envelope = Envelope::default();
    for row in down.chunks(shape.cols.max(1)) {
        envelope.fill(row)?;
        for col in 0..row.len() {
            out.push(f64::from(envelope.least(col)?).sqrt());
        }
    }
    Ok(out)
}

fn column_gaps(shape: Shape, swim: &[bool]) -> Result<Vec<Option<u32>>, GridError> {
    let cols = shape.cols.max(1);
    let mut gaps = vec![None; swim.len()];
    let mut last: Vec<Option<usize>> = vec![None; cols];
    for (row, (cells, gap_row)) in swim.chunks(cols).zip(gaps.chunks_mut(cols)).enumerate() {
        for ((&wet, gap), seen) in cells.iter().zip(gap_row.iter_mut()).zip(last.iter_mut()) {
            if !wet {
                *seen = Some(row);
            }
            *gap = seen.map(|at| rows_between(row, at)).transpose()?;
        }
    }
    let mut next: Vec<Option<usize>> = vec![None; cols];
    for (row, (cells, gap_row)) in swim
        .chunks(cols)
        .zip(gaps.chunks_mut(cols))
        .enumerate()
        .rev()
    {
        for ((&wet, gap), seen) in cells.iter().zip(gap_row.iter_mut()).zip(next.iter_mut()) {
            if !wet {
                *seen = Some(row);
            }
            if let Some(at) = *seen {
                let below = rows_between(at, row)?;
                *gap = Some(gap.map_or(below, |above| above.min(below)));
            }
        }
    }
    Ok(gaps)
}

fn rows_between(to: usize, from: usize) -> Result<u32, GridError> {
    to.checked_sub(from)
        .and_then(|gap| u32::try_from(gap).ok())
        .ok_or(GridError::OffGrid)
}

#[derive(Default)]
struct Envelope {
    parts: Vec<(i64, i64)>,
    starts: Vec<Option<(i64, i64)>>,
    at: usize,
}

impl Envelope {
    fn fill(&mut self, gaps: &[Option<u32>]) -> Result<(), GridError> {
        self.parts.clear();
        self.starts.clear();
        self.at = 0;
        for (col, gap) in gaps.iter().enumerate() {
            if let Some(gap) = gap {
                let col = i64::try_from(col).map_err(|_| GridError::OffGrid)?;
                self.add(col, i64::from(*gap) * i64::from(*gap));
            }
        }
        Ok(())
    }

    fn add(&mut self, col: i64, square: i64) {
        while let Some(&(last, last_square)) = self.parts.last() {
            let top = (square + col * col) - (last_square + last * last);
            let bottom = 2 * (col - last);
            match self.starts.last().copied().flatten() {
                Some((start_top, start_bottom)) if top * start_bottom <= start_top * bottom => {
                    self.parts.pop();
                    self.starts.pop();
                }
                _ => {
                    self.parts.push((col, square));
                    self.starts.push(Some((top, bottom)));
                    return;
                }
            }
        }
        self.parts.push((col, square));
        self.starts.push(None);
    }

    fn least(&mut self, col: usize) -> Result<u32, GridError> {
        let x = i64::try_from(col).map_err(|_| GridError::OffGrid)?;
        while let Some(Some((top, bottom))) = self.starts.get(self.at + 1) {
            if *top < x * *bottom {
                self.at += 1;
            } else {
                break;
            }
        }
        let (part, square) = self.parts.get(self.at).copied().ok_or(GridError::OffGrid)?;
        u32::try_from((x - part) * (x - part) + square).map_err(|_| GridError::OffGrid)
    }
}
