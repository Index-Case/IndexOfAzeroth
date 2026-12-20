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

type Ask = (f64, u32);
type Band = (f64, f64, f64);
type Listing = (f64, u64);

#[derive(FromPyObject)]
pub(crate) struct Book(Vec<Ask>, bool, Option<Band>);

#[pyfunction]
pub(crate) fn buy_prices(py: Python<'_>, books: Vec<Book>, limit: usize) -> Vec<Vec<Listing>> {
    py.detach(|| books.iter().map(|book| prices(book, limit)).collect())
}

fn matched(price: f64, newest: bool) -> f64 {
    if newest || price <= 1.0 {
        price
    } else {
        price - 1.0
    }
}

fn prices(Book(asks, newest, market): &Book, limit: usize) -> Vec<Listing> {
    let mut listings = Vec::with_capacity(limit.min(asks.len().saturating_sub(1)));
    let mut left = asks.as_slice();
    while listings.len() < limit {
        let Some((_, remaining)) = left.split_first() else {
            break;
        };
        left = remaining;
        let Some((first, rest)) = left.split_first() else {
            break;
        };
        let fallback = market.map_or_else(|| matched(first.0, *newest), |(_, _, price)| price);
        let mut previous = first.0;
        let mut price = fallback;
        for &(ask, _) in rest {
            if ask == previous {
                let offer = matched(ask, *newest);
                if market.is_none_or(|(low, high, _)| low <= offer && offer <= high) {
                    price = offer;
                    break;
                }
            }
            previous = ask;
        }
        let ahead = left
            .iter()
            .take_while(|(ask, _)| *ask < price || (!*newest && *ask == price))
            .map(|(_, units)| u64::from(*units))
            .sum();
        listings.push((price, ahead));
    }
    listings
}

#[derive(FromPyObject, Default)]
pub(crate) struct Step(f64, f64, f64, f64, f64);

#[derive(FromPyObject)]
pub(crate) struct Offer(usize, Vec<Step>);

#[derive(FromPyObject)]
pub(crate) struct Limits(f64, f64, f64, f64, f64);

type Funding = (Vec<(usize, f64)>, Vec<Option<&'static str>>);

#[pyfunction]
pub(crate) fn buy_funding(py: Python<'_>, offers: Vec<Offer>, limits: Limits) -> Option<Funding> {
    py.detach(|| fund(&offers, &limits))
}

fn fund(offers: &[Offer], limits: &Limits) -> Option<Funding> {
    let Limits(budget, spend, risk, lambda, share) = *limits;
    let empty = Step::default();
    let mut taken = vec![0usize; offers.len()];
    let mut groups = vec![0.0; offers.len()];
    let mut blocked = vec![None; offers.len()];
    let mut order = Vec::new();
    let mut spent = 0.0;
    loop {
        let mut best = None;
        for (i, Offer(group, steps)) in offers.iter().enumerate() {
            let k = *taken.get(i)?;
            let Some(next) = steps.get(k) else {
                continue;
            };
            let old = if k == 0 { &empty } else { steps.get(k - 1)? };
            let more = next.2 - old.2;
            let gain = next.0 - old.0;
            let var = next.1 - old.1;
            let reason = if more <= 0.0 || gain - lambda * var <= 0.0 {
                "share"
            } else if spent + more > spend {
                "room"
            } else if next.2 > next.3 * budget * risk {
                if next.3 > 0.0 {
                    "purse"
                } else {
                    "kelly"
                }
            } else if *groups.get(*group)? + more > share {
                "share"
            } else {
                let value = (next.4 - old.4) / more;
                if best.is_none_or(|(price, _, _, _)| value > price) {
                    best = Some((value, i, *group, more));
                }
                continue;
            };
            *blocked.get_mut(i)? = Some(reason);
        }
        let Some((_, i, group, more)) = best else {
            return Some((order, blocked));
        };
        *taken.get_mut(i)? += 1;
        *groups.get_mut(group)? += more;
        spent += more;
        order.push((i, more));
    }
}
