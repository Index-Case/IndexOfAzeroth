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

type Runs = Vec<(usize, usize)>;
const TARGET: usize = 32 * 1024;

struct Container {
    close: u8,
    first: usize,
    start: usize,
    member: usize,
}

impl Container {
    fn new(open: u8, first: usize) -> Self {
        Self {
            close: if open == b'{' { b'}' } else { b']' },
            first,
            start: first,
            member: first,
        }
    }

    fn finish_member(&mut self, end: usize, closing: bool, runs: &mut Runs) {
        if end - self.member >= TARGET {
            if self.start < self.member {
                runs.push((self.start, self.member - 1));
            }
            self.start = end + 1;
        } else if end - self.start >= TARGET || (closing && self.start != self.first) {
            runs.push((self.start, end));
            self.start = end + 1;
        }
        self.member = end + 1;
    }
}

fn scan(chars: impl Iterator<Item = u8>) -> Option<Runs> {
    let mut runs = Vec::new();
    let mut stack = Vec::new();
    let mut quoted = false;
    let mut escaped = false;
    for (pos, ch) in chars.enumerate() {
        if quoted {
            if escaped {
                escaped = false;
            } else if ch == b'\\' {
                escaped = true;
            } else if ch == b'"' {
                quoted = false;
            }
            continue;
        }
        match ch {
            b'"' => quoted = true,
            b'{' | b'[' => {
                if stack.len() >= 128 {
                    return None;
                }
                stack.push(Container::new(ch, pos + 1));
            }
            b',' => stack.last_mut()?.finish_member(pos, false, &mut runs),
            b'}' | b']' => {
                let mut container = stack.pop()?;
                if ch != container.close {
                    return None;
                }
                container.finish_member(pos, true, &mut runs);
            }
            _ => {}
        }
    }
    (stack.is_empty() && !quoted).then_some(runs)
}

#[pyfunction]
pub(crate) fn json_batches(py: Python<'_>, text: &str) -> Option<Runs> {
    py.detach(|| {
        if text.is_ascii() {
            scan(text.bytes())
        } else {
            scan(
                text.chars()
                    .map(|ch| if ch.is_ascii() { ch as u8 } else { b' ' }),
            )
        }
    })
}
