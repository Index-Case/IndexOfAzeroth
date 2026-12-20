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
pub(crate) struct Vocabulary(Vec<String>);

#[pyfunction]
pub(crate) fn vocabulary(words: Vec<String>) -> Option<Vocabulary> {
    (words.is_sorted() && words.iter().all(|w| w.is_ascii())).then_some(Vocabulary(words))
}

enum Spelling {
    Item(usize),
    Npc,
}

#[derive(Default)]
struct Rows {
    older: Vec<usize>,
    previous: Vec<usize>,
    current: Vec<usize>,
}

impl Rows {
    fn distance(&mut self, query: &[u8], word: &[u8], rule: Spelling) -> usize {
        self.previous.clear();
        self.previous.extend(0..=word.len());
        for (i, &a) in query.iter().enumerate() {
            self.current.clear();
            let mut left = i + 1;
            self.current.push(left);
            let mut least = left;
            let neighbours = self.previous.iter().zip(self.previous.iter().skip(1));
            for (j, (&b, (&diagonal, &above))) in word.iter().zip(neighbours).enumerate() {
                left = (left.min(above) + 1).min(diagonal + usize::from(a != b));
                if matches!(rule, Spelling::Npc)
                    && i > 0
                    && j > 0
                    && word.get(j - 1) == Some(&a)
                    && query.get(i - 1) == Some(&b)
                {
                    if let Some(cost) = self.older.get(j - 1) {
                        left = left.min(cost + 1);
                    }
                }
                least = least.min(left);
                self.current.push(left);
            }
            if let Spelling::Item(limit) = rule {
                if least > limit {
                    return least;
                }
            }
            std::mem::swap(&mut self.older, &mut self.previous);
            std::mem::swap(&mut self.previous, &mut self.current);
        }
        let whole = self.previous.last().copied().unwrap_or(query.len());
        match rule {
            Spelling::Item(_) => whole,
            Spelling::Npc => (query.len().saturating_sub(1).max(1)..=query.len() + 1)
                .filter_map(|n| self.previous.get(n))
                .copied()
                .fold(whole, usize::min),
        }
    }
}

#[pyfunction]
pub(crate) fn item_words(
    py: Python<'_>,
    vocab: &Vocabulary,
    queries: Vec<(String, usize)>,
    inside: usize,
) -> Vec<Vec<(usize, bool)>> {
    let mut rows = Rows::default();
    py.detach(|| {
        queries
            .iter()
            .map(|(q, limit)| {
                let mut matches = Vec::new();
                let prefix_only = q.len() < inside && *limit == 0;
                let start = if prefix_only {
                    vocab.0.partition_point(|s| s < q)
                } else {
                    0
                };
                for (i, word) in vocab.0.iter().enumerate().skip(start) {
                    if word.starts_with(q) || (q.len() >= inside && word.contains(q)) {
                        matches.push((i, false));
                    } else if prefix_only {
                        break;
                    } else if *limit > 0 && word.len() >= q.len().saturating_sub(*limit) {
                        let prefix = word
                            .as_bytes()
                            .get(..q.len().saturating_add(*limit))
                            .unwrap_or(word.as_bytes());
                        if rows.distance(q.as_bytes(), prefix, Spelling::Item(*limit)) <= *limit {
                            matches.push((i, true));
                        }
                    }
                }
                matches
            })
            .collect()
    })
}

#[pyfunction]
pub(crate) fn npc_distances(
    py: Python<'_>,
    vocab: &Vocabulary,
    query: &[u8],
    width: usize,
) -> Vec<usize> {
    let mut rows = Rows::default();
    py.detach(|| {
        vocab
            .0
            .iter()
            .map(|word| {
                let prefix = word.as_bytes().get(..width).unwrap_or(word.as_bytes());
                rows.distance(query, prefix, Spelling::Npc)
            })
            .collect()
    })
}
