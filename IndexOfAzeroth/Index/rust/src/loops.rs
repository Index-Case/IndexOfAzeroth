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

use pyo3::prelude::*;

type Score = (f64, f64);
type Terms = (f64, f64, f64, f64);

struct Field {
    speed: f64,
    wait: f64,
    total: f64,
    seconds: f64,
    tie: f64,
    shorter: f64,
}

impl Field {
    fn score(&self, (nodes, yards, penalty, fights): Terms) -> Score {
        let share = if self.total > 0.0 {
            (nodes / self.total).min(1.0)
        } else {
            1.0
        };
        let lap = (yards + penalty) / self.speed + nodes * self.seconds + fights;
        let duration = lap.max(self.wait / share.max(1e-6)).max(1.0);
        (nodes * 60.0 / duration, yards)
    }

    fn pick(&self, moves: &[Option<Terms>], mut best: Score) -> (Option<usize>, Score) {
        let mut choice = None;
        for (index, terms) in moves.iter().enumerate() {
            let Some(terms) = terms else { continue };
            let (rate, yards) = self.score(*terms);
            if rate > best.0 * (1.0 + self.tie)
                || (rate >= best.0 * (1.0 - self.tie * self.tie) && yards < best.1 - self.shorter)
            {
                choice = Some(index);
                best = (rate, yards);
            }
        }
        (choice, best)
    }
}

#[pyfunction]
pub(crate) fn loop_move(
    py: Python<'_>,
    moves: Vec<Option<Terms>>,
    current: Score,
    settings: (f64, f64, f64, f64, f64, f64),
) -> (Option<usize>, Score) {
    let (speed, wait, total, seconds, tie, shorter) = settings;
    let field = Field {
        speed,
        wait,
        total,
        seconds,
        tie,
        shorter,
    };
    py.detach(|| field.pick(&moves, current))
}

type Projection = (f64, f64, f64);

fn project(line: &[[f64; 2]], lengths: &[f64], [x, y]: [f64; 2]) -> Option<Projection> {
    let mut along = 0.0;
    let mut best = None;
    for (&[[a, b], [u, v]], &length) in line.array_windows::<2>().zip(lengths) {
        let dx = u - a;
        let dy = v - b;
        let t = (((x - a) * dx + (y - b) * dy) / (length * length).max(1e-9)).clamp(0., 1.);
        let north = (a + t * dx) - x;
        let west = (b + t * dy) - y;
        let distance = north * north + west * west;
        if best.is_none_or(|(old, _)| distance < old) {
            best = Some((distance, (along + t * length, north, west)));
        }
        along += length;
    }
    best.map(|(_, projection)| projection)
}

#[pyfunction]
pub(crate) fn nearest_segments(
    py: Python<'_>,
    line: numpy::PyReadonlyArray1<'_, f64>,
    lengths: numpy::PyReadonlyArray1<'_, f64>,
    spots: numpy::PyReadonlyArray1<'_, f64>,
) -> PyResult<Option<Vec<Projection>>> {
    use crate::arrays::flat;
    let (line, tail) = flat(&line)?.as_chunks::<2>();
    let lengths = flat(&lengths)?;
    let (spots, rest) = flat(&spots)?.as_chunks::<2>();
    if !tail.is_empty() || !rest.is_empty() || lengths.len() + 1 != line.len() {
        return Ok(None);
    }
    Ok(py.detach(|| spots.iter().map(|&p| project(line, lengths, p)).collect()))
}
