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
use std::collections::{HashMap, HashSet};

#[derive(FromPyObject)]
pub(crate) struct Event {
    at: f64,
    kind: String,
    spell: String,
    unit: String,
    other: String,
}

#[derive(FromPyObject)]
pub(crate) struct Pull {
    match_key: String,
    length: f64,
    pub(crate) solo_kill: bool,
    events: Vec<Event>,
    pub(crate) learned: Vec<String>,
}

pub(crate) struct Path {
    pub(crate) tree: &'static str,
    pub(crate) attack: &'static str,
    pub(crate) lasting: &'static str,
    pub(crate) utility: &'static str,
}

pub(crate) fn path(class: u8, tree: u8) -> Path {
    let (tree, attack, lasting, utility) = match (class, tree) {
        (1, 1) => ("Arms", "Mortal Strike|Overpower|Slam", "Rend", "Charge"),
        (1, 2) => ("Fury", "Bloodthirst|Whirlwind|Overpower", "Rend", "Charge"),
        (1, 3) => (
            "Protection",
            "Shield Slam|Revenge|Thunder Clap",
            "Rend",
            "Shield Block",
        ),
        (1, _) => ("Warrior", "Heroic Strike|Slam", "Rend", "Charge"),
        (2, 1) => (
            "Holy",
            "Holy Shock|Flash of Light|Holy Light",
            "",
            "Divine Protection",
        ),
        (2, 2) => (
            "Protection",
            "Judgement|Consecration|Holy Strike",
            "",
            "Holy Shield",
        ),
        (2, 3) => (
            "Retribution",
            "Judgement|Holy Strike|Hammer of Wrath",
            "",
            "Hammer of Justice",
        ),
        (2, _) => ("Paladin", "Holy Strike|Judgement", "", "Divine Protection"),
        (3, 1) => (
            "Beast Mastery",
            "Arcane Shot|Aimed Shot",
            "Serpent Sting",
            "Bestial Wrath",
        ),
        (3, 2) => (
            "Marksmanship",
            "Sniper Shot|Aimed Shot|Arcane Shot",
            "Serpent Sting",
            "Rapid Fire",
        ),
        (3, 3) => (
            "Survival",
            "Raptor Strike|Mongoose Bite|Arcane Shot",
            "Serpent Sting",
            "Wing Clip",
        ),
        (3, _) => (
            "Hunter",
            "Arcane Shot|Raptor Strike",
            "Serpent Sting",
            "Concussive Shot",
        ),
        (4, 1) => (
            "Assassination",
            "Mutilate|Shank|Sinister Strike",
            "Rupture|Garrote",
            "Thistle Tea",
        ),
        (4, 2) => (
            "Combat",
            "Sinister Strike|Shank",
            "Rupture|Garrote",
            "Blade Flurry|Thistle Tea",
        ),
        (4, 3) => (
            "Subtlety",
            "Hemorrhage|Ghostly Strike|Shank|Backstab",
            "Garrote|Rupture",
            "Thistle Tea",
        ),
        (4, _) => (
            "Rogue",
            "Sinister Strike|Backstab",
            "Garrote|Rupture",
            "Thistle Tea",
        ),
        (5, 1) => (
            "Discipline",
            "Penance|Smite|Flash Heal",
            "Shadow Word: Pain",
            "Power Word: Shield",
        ),
        (5, 2) => (
            "Holy",
            "Smite|Heal|Flash Heal|Holy Fire",
            "Shadow Word: Pain",
            "Power Word: Shield",
        ),
        (5, 3) => (
            "Shadow",
            "Mind Flay|Mind Blast",
            "Shadow Word: Pain|Devouring Plague",
            "Vampiric Embrace",
        ),
        (5, _) => (
            "Priest",
            "Smite|Lesser Heal",
            "Shadow Word: Pain",
            "Power Word: Shield",
        ),
        (7, 1) => (
            "Elemental",
            "Lightning Bolt|Chain Lightning|Fire Nova",
            "Flame Shock",
            "Elemental Mastery",
        ),
        (7, 2) => (
            "Enhancement",
            "Stormstrike|Earth Shock|Lightning Bolt",
            "Flame Shock",
            "Shamanistic Rage",
        ),
        (7, 3) => (
            "Restoration",
            "Healing Wave|Chain Heal|Lesser Healing Wave",
            "Flame Shock",
            "Nature's Swiftness",
        ),
        (7, _) => (
            "Shaman",
            "Lightning Bolt|Earth Shock",
            "Flame Shock",
            "Searing Totem",
        ),
        (8, 1) => (
            "Arcane",
            "Arcane Blast|Arcane Missiles|Arcane Wrath",
            "",
            "Arcane Power",
        ),
        (8, 2) => ("Fire", "Fireball|Scorch|Pyroblast", "", "Combustion"),
        (8, 3) => ("Frost", "Frostbolt|Ice Lance", "", "Frost Nova"),
        (8, _) => (
            "Mage",
            "Fireball|Frostbolt|Arcane Missiles",
            "",
            "Fire Blast",
        ),
        (9, 1) => (
            "Affliction",
            "Drain Life|Shadow Bolt|Wrack",
            "Corruption|Bane of Agony|Siphon Life",
            "Life Tap",
        ),
        (9, 2) => (
            "Demonology",
            "Searing Pain|Shadow Bolt",
            "Corruption|Immolate|Bane of Agony",
            "Life Tap",
        ),
        (9, 3) => (
            "Destruction",
            "Shadow Bolt|Incinerate|Conflagrate",
            "Immolate|Bane of Agony",
            "Shadowburn",
        ),
        (9, _) => (
            "Warlock",
            "Shadow Bolt|Drain Life",
            "Corruption|Immolate|Bane of Agony",
            "Life Tap",
        ),
        (11, 1) => (
            "Balance",
            "Wrath|Starfire",
            "Insect Swarm|Moonfire",
            "Faerie Fire",
        ),
        (11, 2) => (
            "Feral Combat",
            "Claw|Shred|Maul|Swipe|Primal Bite",
            "Rake|Rip|Lacerate",
            "Faerie Fire",
        ),
        (11, 3) => (
            "Restoration",
            "Regrowth|Healing Touch|Rejuvenation|Swiftmend",
            "Moonfire",
            "Nature's Swiftness",
        ),
        (11, _) => ("Druid", "Wrath|Healing Touch", "Moonfire", "Thorns"),
        _ => ("", "", "", ""),
    };
    Path {
        tree,
        attack,
        lasting,
        utility,
    }
}

type Moment = (f64, String, String, Option<f64>);
type Review = (String, Vec<Moment>, Vec<String>, Vec<String>);
fn listed(names: &str, name: &str) -> bool {
    !name.is_empty() && names.split('|').any(|s| s.eq_ignore_ascii_case(name))
}

pub(crate) fn review(p: &Path, pull: &Pull) -> Review {
    let mut moments = Vec::new();
    let mut starts = HashMap::new();
    let mut applied = HashSet::new();
    let mut seen = HashSet::new();
    let mut casts = HashMap::new();
    for e in &pull.events {
        let spell = e.spell.as_str();
        let unit = e.unit.as_str();
        match e.kind.as_str() {
            "start" => {
                starts.insert((unit, spell), e.at);
            }
            "end" => {
                starts.remove(&(unit, spell));
            }
            "stop" => {
                let delay = starts
                    .remove(&(unit, e.other.as_str()))
                    .map(|t| e.at - t)
                    .filter(|s| (0.0..=15.0).contains(s));
                moments.push((e.at, e.spell.clone(), "interrupt".to_owned(), delay));
            }
            "cast" => {
                seen.insert(spell);
                let kind = if listed(p.attack, spell) {
                    "core"
                } else if listed(p.utility, spell) {
                    "tool"
                } else if listed(p.lasting, spell) {
                    "effect"
                } else {
                    "cast"
                };
                casts.insert((unit, spell), e.at);
                moments.push((e.at, e.spell.clone(), kind.to_owned(), None));
            }
            _ => {}
        }
        if e.kind == "apply"
            && pull.solo_kill
            && listed(p.lasting, spell)
            && applied.insert((unit, spell))
            && e.at >= 4.0
            && e.at >= pull.length * 0.55
            && pull.length - e.at <= 4.0
            && e.at <= pull.length
            && casts.get(&(unit, spell)).is_some_and(|t| e.at - t < 1.0)
        {
            moments.push((
                e.at,
                e.spell.clone(),
                "late".to_owned(),
                Some((pull.length - e.at).max(0.0)),
            ));
        }
    }
    let known = |names: &str| {
        names
            .split('|')
            .filter(|s| {
                !s.is_empty()
                    && (seen.contains(s) || pull.learned.iter().any(|a| a.eq_ignore_ascii_case(s)))
            })
            .map(String::from)
            .collect::<Vec<_>>()
    };
    (
        p.tree.to_owned(),
        moments,
        known(p.attack),
        known(p.utility),
    )
}

type Habit = (String, String, Vec<usize>, usize, Option<f64>);
type Comparison = (usize, usize, f64, f64, usize, usize);
type Batch = (Vec<Review>, Vec<Habit>, Vec<Comparison>);

fn median(values: &mut [f64]) -> Option<f64> {
    values.sort_by(f64::total_cmp);
    let hi = values.len() / 2;
    let lo = values.len().checked_sub(1)? / 2;
    Some((values.get(lo)? + values.get(hi)?) / 2.0)
}

fn habits(reviews: &[Review]) -> Vec<Habit> {
    use std::collections::BTreeMap;
    let mut groups = BTreeMap::<(&str, &str), Vec<usize>>::new();
    let mut delays = BTreeMap::<&str, Vec<f64>>::new();
    let mut measured = 0;
    for (i, (_, events, core, tools)) in reviews.iter().enumerate() {
        let mut casts = events
            .iter()
            .filter(|e| matches!(e.2.as_str(), "core" | "effect" | "cast" | "tool"));
        let Some(first) = casts.next() else { continue };
        measured += 1;
        groups
            .entry(("open", first.1.as_str()))
            .or_default()
            .push(i);
        for spell in core {
            groups
                .entry(("option", spell.as_str()))
                .or_default()
                .push(i);
        }
        for tool in tools {
            groups.entry(("ready", tool.as_str())).or_default().push(i);
        }
        for (_, spell, role, time) in events {
            if role == "interrupt" {
                if let Some(t) = time {
                    delays.entry(spell).or_default().push(*t);
                }
            }
            if role == "late" {
                let rows = groups.entry(("effect", spell)).or_default();
                if rows.last() != Some(&i) {
                    rows.push(i);
                }
            }
            if matches!(
                role.as_str(),
                "interrupt" | "core" | "tool" | "late" | "effect"
            ) {
                let rows = groups.entry((role, spell)).or_default();
                if rows.last() != Some(&i) {
                    rows.push(i);
                }
            }
        }
    }
    let mut out = Vec::new();
    for (&(kind, spell), indices) in &groups {
        if (kind == "ready" && groups.contains_key(&("tool", spell)))
            || (kind == "option" && (indices.len() < 3 || groups.contains_key(&("core", spell))))
        {
            continue;
        }
        let (role, total, delay) = match kind {
            "option" => ("alternative", indices.len(), None),
            "ready" => ("unused", indices.len(), None),
            "tool" => (
                "tool",
                groups.get(&("ready", spell)).map_or(0, Vec::len),
                None,
            ),
            "interrupt" => (
                "interrupt",
                measured,
                delays.get_mut(spell).and_then(|v| median(v)),
            ),
            "late" => (
                "late",
                groups
                    .get(&("effect", spell))
                    .map_or(0, Vec::len)
                    .max(indices.len()),
                None,
            ),
            _ => (kind, measured, None),
        };
        out.push((
            role.to_owned(),
            spell.to_owned(),
            indices.to_vec(),
            total,
            delay,
        ));
    }
    out.sort_by_key(|h| std::cmp::Reverse(h.2.len()));
    out
}

fn comparisons(pulls: &[Pull], reviews: &[Review]) -> Vec<Comparison> {
    use std::collections::BTreeMap;
    let mut samples = BTreeMap::<&str, BTreeMap<&str, Vec<(usize, f64)>>>::new();
    for (i, (f, (_, events, _, _))) in pulls.iter().zip(reviews).enumerate() {
        if !f.solo_kill || f.match_key.is_empty() {
            continue;
        }
        if let Some(first) = events
            .iter()
            .find(|e| matches!(e.2.as_str(), "core" | "effect" | "cast" | "tool"))
        {
            samples
                .entry(&f.match_key)
                .or_default()
                .entry(&first.1)
                .or_default()
                .push((i, f.length));
        }
    }
    let mut result = Vec::new();
    for by_spell in samples.values() {
        let mut times = by_spell
            .values()
            .filter(|v| v.len() >= 3)
            .filter_map(|v| {
                let mut list: Vec<_> = v.iter().map(|(_, duration)| *duration).collect();
                let middle = median(&mut list)?;
                let closest = v
                    .iter()
                    .min_by(|a, b| (a.1 - middle).abs().total_cmp(&(b.1 - middle).abs()))?;
                Some((middle, closest.0, v.len()))
            })
            .collect::<Vec<_>>();
        times.sort_by(|a, b| a.0.total_cmp(&b.0));
        if let (Some(fast), Some(slow)) = (times.first(), times.last()) {
            if slow.0 - fast.0 >= 1.0 {
                result.push((slow.1, fast.1, slow.0, fast.0, slow.2, fast.2));
            }
        }
    }
    result.sort_by(|a, b| (b.2 - b.3).total_cmp(&(a.2 - a.3)));
    result
}

#[pyfunction]
pub(crate) fn rotation_review(py: Python<'_>, class: u8, tree: u8, pulls: Vec<Pull>) -> Batch {
    py.detach(|| {
        let p = path(class, tree);
        let rows: Vec<_> = pulls.iter().map(|f| review(&p, f)).collect();
        let stats = habits(&rows);
        let pairs = comparisons(&pulls, &rows);
        (rows, stats, pairs)
    })
}
