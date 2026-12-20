// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Kind {
    Pickup,
    Objective,
    Dungeon,
    TurnIn,
    Other,
}

impl Kind {
    fn rank(self) -> Option<u8> {
        match self {
            Self::Pickup => Some(0),
            Self::Objective | Self::Dungeon => Some(1),
            Self::TurnIn => Some(2),
            Self::Other => None,
        }
    }
}

type Input = (
    Option<char>,
    Option<u32>,
    Vec<u32>,
    Vec<u32>,
    Vec<u32>,
    Option<u32>,
    Option<u32>,
    Option<u32>,
    Option<u32>,
    bool,
    bool,
);

struct Step {
    kind: Kind,
    quest: Option<u32>,
    ids: Vec<u32>,
    required: Vec<u32>,
    either: Vec<u32>,
    parent: Option<u32>,
    closes: [Option<u32>; 2],
    opens: Option<u32>,
    gets: bool,
    held: bool,
}

impl From<Input> for Step {
    fn from(
        (code, quest, ids, required, either, parent, dis, until, opens, gets, held): Input,
    ) -> Self {
        let kind = match code {
            Some('P') => Kind::Pickup,
            Some('O') => Kind::Objective,
            Some('D') => Kind::Dungeon,
            Some('T') => Kind::TurnIn,
            _ => Kind::Other,
        };
        Self {
            kind,
            quest,
            ids,
            required,
            either,
            parent,
            closes: [dis, until],
            opens,
            gets,
            held,
        }
    }
}

impl Step {
    fn needs(&self, other: &Self) -> bool {
        use Kind::{Dungeon, Objective, Pickup, TurnIn};
        if self.ids.iter().any(|id| other.ids.contains(id)) {
            if let (Some(a), Some(b)) = (self.kind.rank(), other.kind.rank()) {
                if b < a {
                    return true;
                }
            }
            if other.gets
                && (self.kind == Dungeon
                    || (self.kind == Objective && !self.gets && other.kind == Objective))
            {
                return true;
            }
        }
        match (self.kind, other.kind) {
            (Pickup, TurnIn) => {
                other.quest.is_some_and(|id| self.required.contains(&id))
                    || (other.opens.is_some() && self.quest == other.opens)
            }
            (Pickup, Pickup) => self.parent.is_some_and(|p| p > 0 && Some(p) == other.quest),
            (TurnIn, Pickup) => self.quest.is_some() && other.closes.contains(&self.quest),
            _ => false,
        }
    }
}

fn dependencies(steps: &[Step]) -> Vec<Vec<usize>> {
    steps
        .iter()
        .enumerate()
        .map(|(k, step)| {
            let mut picked = false;
            let mut before = Vec::new();
            for (j, other) in steps.iter().enumerate() {
                if k == j {
                    continue;
                }
                let first = !picked
                    && step.kind == Kind::Pickup
                    && other.kind == Kind::TurnIn
                    && other.quest.is_some_and(|id| step.either.contains(&id));
                picked |= first;
                if first || (step.held && j < k) || step.needs(other) {
                    before.push(j);
                }
            }
            before
        })
        .collect()
}

#[pyfunction]
pub(crate) fn quest_dependencies(py: Python<'_>, rows: Vec<Input>) -> Vec<Vec<usize>> {
    let steps: Vec<Step> = rows.into_iter().map(Step::from).collect();
    py.detach(|| dependencies(&steps))
}

fn typical(
    lengths: &[Option<f64>],
    (default, least, most, hop): (f64, f64, f64, f64),
    buffer: &mut Vec<f64>,
) -> Option<f64> {
    buffer.clear();
    let mut positive = false;
    for &length in lengths.iter().flatten() {
        if length > 0. {
            positive = true;
            if length >= hop {
                buffer.push(length);
            }
        }
    }
    if buffer.is_empty() {
        return Some(if positive { least } else { default });
    }
    buffer.sort_unstable_by(f64::total_cmp);
    let mid = buffer.len() / 2;
    let mut median = *buffer.get(mid)?;
    if buffer.len().is_multiple_of(2) {
        median = (median + *buffer.get(mid - 1)?) / 2.;
    }
    Some(median.max(least).min(most))
}

#[pyfunction]
pub(crate) fn hub_spacing(
    positions: Vec<usize>,
    walks: Vec<Option<f64>>,
    size: usize,
    steps: usize,
    limits: (f64, f64, f64, f64),
) -> Option<Vec<f64>> {
    if walks.len() != positions.len().saturating_sub(1) || size > 1_000_000 {
        return None;
    }
    let mut buffer = Vec::with_capacity(steps.min(walks.len()));
    let mut out = Vec::with_capacity(size);
    for (j, end) in positions.into_iter().enumerate() {
        if end >= size || end < out.len() {
            return None;
        }
        let lengths = walks.get(j..j.saturating_add(steps).min(walks.len()))?;
        out.resize(end + 1, typical(lengths, limits, &mut buffer)?);
    }
    out.resize(size, limits.0);
    Some(out)
}

type Key = (u32, char);

fn kind_of(step: &Bound<'_, PyDict>) -> PyResult<Kind> {
    let Some(kind) = step.get_item(pyo3::intern!(step.py(), "kind"))? else {
        return Ok(Kind::Other);
    };
    Ok(match kind.extract::<&str>()? {
        "pickup" => Kind::Pickup,
        "turnin" => Kind::TurnIn,
        "objective" => Kind::Objective,
        _ => Kind::Other,
    })
}

fn quest_of(step: &Bound<'_, PyDict>) -> PyResult<Option<u32>> {
    match step.get_item(pyo3::intern!(step.py(), "quest"))? {
        Some(id) => id.extract(),
        None => Ok(None),
    }
}

#[pyfunction]
pub(crate) fn placement_limits(
    route: &Bound<'_, PyList>,
    key: Key,
    links: Vec<(Key, Key)>,
) -> PyResult<(usize, usize)> {
    let mut before = Vec::new();
    let mut after = Vec::new();
    for (a, b) in links {
        if b == key {
            before.push(a);
        }
        if a == key || a == (key.0, 'T') {
            after.push(b);
        }
    }
    let (mut lo, mut hi) = (0, route.len());
    for (k, row) in route.iter().enumerate().rev() {
        if before.is_empty() && after.is_empty() {
            break;
        }
        let step = row.cast::<PyDict>()?;
        let kind = match kind_of(step)? {
            Kind::Pickup => 'P',
            Kind::TurnIn => 'T',
            Kind::Objective | Kind::Dungeon | Kind::Other => continue,
        };
        let Some(id) = quest_of(step)? else { continue };
        if before.contains(&(id, kind)) {
            lo = k + 1;
            before.clear();
        }
        if after.contains(&(id, kind)) {
            hi = k;
            after.retain(|p| *p != (id, kind));
        }
    }
    Ok((lo, hi))
}

struct Run {
    first: usize,
    clock: bool,
    last: Option<usize>,
}

#[pyfunction]
pub(crate) fn protected_slots(steps: &Bound<'_, PyList>) -> PyResult<Vec<usize>> {
    let mut runs = std::collections::HashMap::<u32, Run>::new();
    let mut out = Vec::new();
    for (k, row) in steps.iter().enumerate() {
        let step = row.cast::<PyDict>()?;
        let kind = kind_of(step)?;
        if runs.is_empty() && kind != Kind::Pickup {
            continue;
        }
        let Some(id) = quest_of(step)? else { continue };
        match kind {
            Kind::Pickup => {
                let active = |key| -> PyResult<bool> {
                    match step.get_item(key)? {
                        Some(value) => value.is_truthy(),
                        None => Ok(false),
                    }
                };
                let clock = active(pyo3::intern!(step.py(), "limit"))?;
                if clock || active(pyo3::intern!(step.py(), "acceptStarts"))? {
                    runs.insert(
                        id,
                        Run {
                            first: k,
                            clock,
                            last: None,
                        },
                    );
                }
            }
            Kind::Objective => {
                if let Some(run) = runs.get_mut(&id) {
                    run.last = Some(k);
                }
            }
            Kind::TurnIn => {
                if let Some(run) = runs.remove(&id) {
                    let end = if run.clock { k } else { run.last.unwrap_or(k) };
                    out.extend(run.first + 1..=end);
                }
            }
            Kind::Dungeon | Kind::Other => {}
        }
    }
    for run in runs.values() {
        if let Some(end) = run.last {
            out.extend(run.first + 1..=end);
        }
    }
    Ok(out)
}
