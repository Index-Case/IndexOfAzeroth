// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use numpy::{IntoPyArray, PyArray1, PyReadonlyArray2};
use pyo3::prelude::*;

type Hits<'py> = (Bound<'py, PyArray1<bool>>, Bound<'py, PyArray1<bool>>);

#[derive(Clone, Copy)]
struct Point {
    north: f32,
    west: f32,
    height: Option<f32>,
}

struct Threat {
    position: Point,
    radius: f32,
}

impl Threat {
    fn reaches(&self, point: Point, levels: Option<f32>) -> bool {
        let dx = self.position.north - point.north;
        let dy = self.position.west - point.west;
        if let (Some(a), Some(b), Some(z)) = (self.position.height, point.height, levels) {
            if (a - b).abs() > z {
                return false;
            }
        }
        dx * dx + dy * dy <= self.radius * self.radius
    }
}

fn hits(points: &[Point], mobs: &[Threat], levels: Option<f32>) -> (Vec<bool>, Vec<bool>) {
    let mut along = vec![false; points.len()];
    let mut seen = vec![false; mobs.len()];
    let mut north = (f32::INFINITY, f32::NEG_INFINITY);
    let mut west = north;
    for p in points {
        north = (north.0.min(p.north), north.1.max(p.north));
        west = (west.0.min(p.west), west.1.max(p.west));
    }
    for (mob, passed) in mobs.iter().zip(&mut seen) {
        let p = mob.position;
        let pad = mob.radius.abs() * 1.0001;
        if !mob.radius.is_finite()
            || p.north + pad < north.0
            || p.north - pad > north.1
            || p.west + pad < west.0
            || p.west - pad > west.1
        {
            continue;
        }
        for (&point, hot) in points.iter().zip(&mut along) {
            if mob.reaches(point, levels) {
                *passed = true;
                *hot = true;
            }
        }
    }
    (along, seen)
}

#[pyfunction]
#[pyo3(signature = (looks, rows, levels))]
pub(crate) fn path_exposure<'py>(
    py: Python<'py>,
    looks: PyReadonlyArray2<'py, f32>,
    rows: PyReadonlyArray2<'py, f32>,
    levels: Option<f32>,
) -> Option<Hits<'py>> {
    let point = |r: numpy::ndarray::ArrayView1<'_, f32>, z| {
        Some(Point {
            north: *r.get(0)?,
            west: *r.get(1)?,
            height: r.get(z).copied(),
        })
    };
    let points = looks
        .as_array()
        .outer_iter()
        .map(|r| point(r, 2))
        .collect::<Option<Vec<_>>>()?;
    let mobs = rows
        .as_array()
        .outer_iter()
        .map(|r| {
            Some(Threat {
                radius: *r.get(2)?,
                position: point(r, 4)?,
            })
        })
        .collect::<Option<Vec<_>>>()?;
    let (a, b) = py.detach(|| hits(&points, &mobs, levels));
    Some((a.into_pyarray(py), b.into_pyarray(py)))
}
