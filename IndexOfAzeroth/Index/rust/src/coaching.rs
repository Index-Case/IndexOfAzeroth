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
use crate::priorities::{flows, Flow};
use crate::rotation::{path, review, Pull};
use pyo3::prelude::*;
use std::collections::{BTreeMap, BTreeSet};

struct Choices {
    area: &'static str,
    finish: &'static str,
}

fn choices(class: u8, tree: u8) -> Choices {
    let (area, finish) = match (class, tree) {
        (1, 3) => ("Thunder Clap|Cleave", "Revenge|Shield Slam"),
        (1, _) => ("Whirlwind|Thunder Clap|Cleave", "Execute|Heroic Strike"),
        (2, 2) => ("Consecration|Hammer of the Righteous", "Judgement"),
        (2, _) => ("Consecration|Holy Wrath", "Hammer of Wrath|Judgement"),
        (3, 3) => ("Explosive Trap|Multi-Shot", "Raptor Strike|Arcane Shot"),
        (3, _) => ("Multi-Shot|Volley", "Arcane Shot|Raptor Strike"),
        (4, 2) => ("Blade Flurry", "Eviscerate|Slice and Dice"),
        (4, _) => ("Blade Flurry", "Eviscerate"),
        (5, 3) => ("Mind Sear", "Shadow Word: Death|Mind Blast"),
        (5, _) => ("Holy Nova|Mind Sear", "Shadow Word: Death|Smite"),
        (7, 2) => ("Magma Totem|Fire Nova|Chain Lightning", "Earth Shock"),
        (7, _) => (
            "Chain Lightning|Magma Totem|Fire Nova",
            "Earth Shock|Lightning Bolt",
        ),
        (8, 1) => ("Arcane Explosion|Blizzard", "Fire Blast"),
        (8, 2) => ("Flamestrike|Blast Wave|Arcane Explosion", "Fire Blast"),
        (8, _) => (
            "Blizzard|Cone of Cold|Arcane Explosion",
            "Ice Lance|Fire Blast",
        ),
        (9, 3) => ("Rain of Fire", "Conflagrate|Shadowburn"),
        (9, _) => ("Rain of Fire", "Shadow Bolt|Drain Soul"),
        (11, 2) => ("Swipe", "Ferocious Bite|Maul"),
        (11, _) => ("Hurricane", "Moonfire|Wrath"),
        _ => ("", ""),
    };
    Choices { area, finish }
}

fn pick(names: &str, known: &BTreeSet<String>) -> String {
    names
        .split('|')
        .find(|s| !s.is_empty() && known.contains(*s))
        .unwrap_or_default()
        .into()
}

type Fact = (
    String,
    Vec<String>,
    Vec<String>,
    Vec<String>,
    Vec<String>,
    Vec<String>,
);
type Day = Vec<(u8, Pull)>;
#[pyfunction]
pub(crate) fn rotation_day(py: Python<'_>, class: u8, rows: Day) -> Vec<Fact> {
    py.detach(|| {
        rows.iter()
            .map(|(tree, f)| {
                let p = path(class, *tree);
                let (_, events, _, _) = review(&p, f);
                let mut casts = BTreeSet::new();
                let mut opener = String::new();
                let mut late = Vec::new();
                let mut stopped = Vec::new();
                let mut effects = Vec::new();
                for (_, spell, role, _) in events {
                    match role.as_str() {
                        "late" => late.push(spell),
                        "interrupt" => stopped.push(spell),
                        _ => {
                            if opener.is_empty() {
                                opener = spell.clone();
                            }
                            if role == "effect" && f.solo_kill {
                                effects.push(spell.clone());
                            }
                            casts.insert(spell);
                        }
                    }
                }
                let known = f
                    .learned
                    .iter()
                    .chain(&casts)
                    .cloned()
                    .collect::<BTreeSet<_>>();
                let mut options = Vec::new();
                for names in [p.attack, choices(class, *tree).area] {
                    options.push(pick(names, &known));
                }
                (
                    opener,
                    casts.into_iter().collect(),
                    late,
                    stopped,
                    effects,
                    options,
                )
            })
            .collect()
    })
}

type History = Vec<(u8, u8, String, bool, f64, Fact)>;
type Metric = (String, String, Vec<usize>, usize, usize, usize, usize);
type Summary = (
    String,
    Vec<Flow>,
    usize,
    Vec<Metric>,
    Vec<(String, Vec<usize>, usize, usize)>,
);
type Bucket = BTreeMap<(u8, String, bool), Vec<(usize, bool)>>;

fn summary(class: u8, tree: u8, known: BTreeSet<String>, rows: History) -> Summary {
    let mut groups = BTreeMap::<(&str, String), Bucket>::new();
    let mut skills = BTreeMap::<String, (Vec<usize>, usize, usize)>::new();
    let mut logged = 0;
    for (i, (spec, level, mode, group, seconds, (first, casts, late, stops, effects, options))) in
        rows.into_iter().enumerate()
    {
        if casts.is_empty() {
            continue;
        }
        logged += 1;
        for spell in &casts {
            let item = skills.entry(spell.clone()).or_default();
            item.0.push(i);
            item.1 += usize::from(spell == &first);
            item.2 += usize::from(stops.contains(spell));
        }
        if spec != tree || level == 0 {
            continue;
        }
        let mut record = |kind, spell: &str, miss| {
            if !spell.is_empty() {
                groups
                    .entry((kind, spell.into()))
                    .or_default()
                    .entry((level, mode.clone(), group))
                    .or_default()
                    .push((i, miss));
            }
        };
        if mode != "pvp" {
            for spell in effects.into_iter().collect::<BTreeSet<_>>() {
                record("late", &spell, late.contains(&spell));
            }
            if seconds >= 10.0 && mode == "area" {
                if let Some(area) = options.get(1) {
                    record(
                        "area",
                        area,
                        !choices(class, tree)
                            .area
                            .split('|')
                            .any(|s| casts.iter().any(|a| a == s)),
                    );
                }
            } else if seconds >= 10.0
                && mode == "single"
                && !group
                && !matches!((class, tree), (2, 1) | (5, 1 | 2) | (7 | 11, 3))
            {
                if let Some(hit) = options.first() {
                    record(
                        "core",
                        hit,
                        ![
                            path(class, tree).attack,
                            path(class, 0).attack,
                            choices(class, tree).finish,
                        ]
                        .iter()
                        .flat_map(|names| names.split('|'))
                        .any(|s| casts.iter().any(|a| a == s)),
                    );
                }
            }
        }
    }
    let mut metrics = Vec::new();
    for ((kind, spell), buckets) in groups {
        if !known.contains(&spell) {
            continue;
        }
        let (mut n, mut before, mut after, mut span) = (0, 0, 0, 0);
        let mut examples = Vec::new();
        for observations in buckets.values() {
            n += observations.len();
            examples.extend(observations.iter().filter(|e| e.1).map(|e| e.0));
            let part = observations.len() / 2;
            if part >= 3 {
                span += part;
                before += observations.iter().take(part).filter(|e| e.1).count();
                after += observations.iter().rev().take(part).filter(|e| e.1).count();
            }
        }
        examples.sort_unstable();
        metrics.push((kind.to_string(), spell, examples, n, before, after, span));
    }
    metrics.sort_by_key(|m| {
        std::cmp::Reverse((m.3 >= 5, m.0 == "late" && !m.2.is_empty(), m.2.len(), m.3))
    });
    let mut actions = skills
        .into_iter()
        .map(|(name, (ids, opens, stops))| (name, ids, opens, stops))
        .collect::<Vec<_>>();
    actions.sort_by_key(|a| std::cmp::Reverse(a.1.len()));
    let name = path(class, tree).tree.into();
    (name, flows(class, tree, &known), logged, metrics, actions)
}

#[pyfunction]
pub(crate) fn rotation_summary(
    py: Python<'_>,
    class: u8,
    tree: u8,
    known: Vec<String>,
    rows: History,
) -> Summary {
    py.detach(|| summary(class, tree, known.into_iter().collect(), rows))
}
