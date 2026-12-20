// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use numpy::PyReadonlyArray2;
use pyo3::prelude::*;

#[derive(Clone, Copy)]
struct Point(f64, f64);

fn furthest(points: &[Point], keep: f64) -> Option<Option<usize>> {
    let (&Point(x, y), &Point(u, v)) = (points.first()?, points.last()?);
    let (dx, dy) = (u - x, v - y);
    let length = dx * dx + dy * dy;
    let (mut best, mut second, mut pos) = (0.0, 0.0, None);
    for (i, &Point(a, b)) in points.iter().enumerate().take(points.len() - 1).skip(1) {
        let t = if length > 0.0 {
            (((a - x) * dx + (b - y) * dy) / length).clamp(0.0, 1.0)
        } else {
            0.0
        };
        let distance = (x + t * dx - a).hypot(y + t * dy - b);
        if distance > best {
            second = best;
            best = distance;
            pos = Some(i);
        } else if distance > second {
            second = distance;
        }
    }
    if (best - keep).abs() < 1e-8 || (best > keep && best - second < 1e-8) {
        return None;
    }
    Some(if best > keep { pos } else { None })
}

fn simplify(points: &[Point], keep: f64) -> Option<Vec<usize>> {
    if points.len() < 3
        || !keep.is_finite()
        || keep < 0.0
        || points
            .iter()
            .any(|p| !(p.0.abs() <= 100_000.0 && p.1.abs() <= 100_000.0))
    {
        return None;
    }
    let last = points.len() - 1;
    let mut ids = vec![0, last];
    let mut stack = vec![(0, last)];
    while let Some((i, j)) = stack.pop() {
        if i + 1 < j {
            if let Some(k) = furthest(points.get(i..=j)?, keep)? {
                ids.push(i + k);
                stack.extend([(i, i + k), (i + k, j)]);
            }
        }
    }
    ids.sort_unstable();
    Some(ids)
}

#[pyfunction]
pub(crate) fn leg_bends(
    py: Python<'_>,
    pts: PyReadonlyArray2<'_, f64>,
    keep: f64,
) -> Option<Vec<usize>> {
    let points = pts
        .as_array()
        .outer_iter()
        .map(|p| Some(Point(*p.get(0)?, *p.get(1)?)))
        .collect::<Option<Vec<_>>>()?;
    py.detach(|| simplify(&points, keep))
}
