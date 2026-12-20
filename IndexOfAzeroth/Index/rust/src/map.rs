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

#[pyclass(frozen)]
pub(crate) struct QuestPoints(Vec<(u32, f64, f64)>);

#[pyfunction]
pub(crate) fn quest_points(points: Vec<(u32, f64, f64)>) -> QuestPoints {
    QuestPoints(points)
}

#[pyfunction]
pub(crate) fn visible_quests(
    py: Python<'_>,
    points: &QuestPoints,
    bounds: (f64, f64, f64, f64),
    margin: f64,
) -> Vec<u32> {
    py.detach(|| points.visible(bounds, margin))
}

impl QuestPoints {
    fn visible(&self, (left, right, top, bottom): (f64, f64, f64, f64), margin: f64) -> Vec<u32> {
        let extent = -margin..=1.0 + margin;
        let mut quests = Vec::new();
        for &(id, north, west) in &self.0 {
            if quests.last() != Some(&id)
                && extent.contains(&((left - west) / (left - right)))
                && extent.contains(&((top - north) / (top - bottom)))
            {
                quests.push(id);
            }
        }
        quests
    }
}
