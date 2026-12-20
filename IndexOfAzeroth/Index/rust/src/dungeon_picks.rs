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
use std::collections::{BTreeMap, BTreeSet};

type Goal = (u32, bool, bool, u32);
type Run = (String, bool, Vec<Goal>);
type Count = (usize, usize, usize, u64, usize);
type Picks = (BTreeMap<String, Count>, Option<String>, Option<String>);

#[pyfunction]
pub(crate) fn dungeon_picks(runs: Vec<Run>, drops: Vec<(String, u32)>) -> Picks {
    let mut gear = BTreeMap::<String, BTreeSet<u32>>::new();
    for (key, id) in drops {
        gear.entry(key).or_default().insert(id);
    }
    let mut counts = BTreeMap::new();
    let mut xp_best = None;
    let mut gear_best = None;
    let mut xp_score = (0, 0, 0);
    let mut gear_score = (0, 0, 0);
    for (key, fits, quests) in runs {
        let mut ids = BTreeSet::new();
        let (mut done, mut held, mut xp) = (0, 0, 0_u64);
        for (id, finished, taken, reward) in quests {
            if !ids.insert(id) {
                continue;
            }
            if finished {
                done += 1;
            } else {
                held += usize::from(taken);
                xp += u64::from(reward);
            }
        }
        let items = gear.get(&key).map_or(0, BTreeSet::len);
        if fits && xp > 0 && (xp, held, items) > xp_score {
            xp_best = Some(key.clone());
            xp_score = (xp, held, items);
        }
        if fits && items > 0 && (items, xp, held) > gear_score {
            gear_best = Some(key.clone());
            gear_score = (items, xp, held);
        }
        counts.insert(key, (done, ids.len(), held, xp, items));
    }
    (counts, xp_best, gear_best)
}
