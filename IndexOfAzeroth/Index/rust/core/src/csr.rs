// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use crate::arrays::{Floats, Ints};
use crate::error::JoinError;
use crate::priced::Costs;
use std::ops::AddAssign;

#[derive(Clone, Copy, Debug)]
pub struct Pieces<'a> {
    pub rows: &'a [Ints<'a>],
    pub cols: &'a [Ints<'a>],
    pub costs: &'a [Floats<'a>],
}

impl Pieces<'_> {
    fn edges(&self) -> Result<usize, JoinError> {
        let rows = self.rows.iter().map(|piece| piece.count()).sum();
        let cols: usize = self.cols.iter().map(|piece| piece.count()).sum();
        let costs: usize = self.costs.iter().map(|piece| piece.count()).sum();
        for (what, got) in [("cols", cols), ("costs", costs)] {
            if got != rows {
                return Err(JoinError::Lengths {
                    what,
                    got,
                    want: rows,
                });
            }
        }
        Ok(rows)
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct Compressed {
    pub indptr: Vec<i32>,
    pub indices: Vec<i32>,
    pub costs: Costs,
    pub thrice: usize,
}

pub fn joined(
    nodes: usize,
    pieces: &Pieces<'_>,
    closed: Ints<'_>,
) -> Result<Compressed, JoinError> {
    i32::try_from(nodes).map_err(|_| JoinError::TooMany)?;
    pieces.edges()?;
    let open = open_nodes(nodes, closed)?;
    let single = pieces
        .costs
        .iter()
        .all(|piece| matches!(piece, Floats::Single(_)));
    let kept = Kept {
        nodes,
        pieces,
        open: open.as_deref(),
    };
    if single {
        compressed(&kept, Floats::singles, Costs::Single)
    } else {
        compressed(&kept, Floats::wides, Costs::Double)
    }
}

fn open_nodes(nodes: usize, closed: Ints<'_>) -> Result<Option<Vec<bool>>, JoinError> {
    if closed.count() == 0 {
        return Ok(None);
    }
    let mut open = vec![true; nodes];
    for node in closed.values() {
        let at = usize::try_from(node)
            .ok()
            .and_then(|at| open.get_mut(at))
            .ok_or(JoinError::OffGraph("closed node"))?;
        *at = false;
    }
    Ok(Some(open))
}

struct Kept<'a> {
    nodes: usize,
    pieces: &'a Pieces<'a>,
    open: Option<&'a [bool]>,
}

impl<'a> Kept<'a> {
    fn each<T, F, I>(
        &self,
        costs_of: &F,
        mut visit: impl FnMut(usize, i32, T) -> Result<(), JoinError>,
    ) -> Result<(), JoinError>
    where
        F: Fn(Floats<'a>) -> I,
        I: Iterator<Item = T>,
    {
        let rows = self.pieces.rows.iter().flat_map(|piece| piece.values());
        let cols = self.pieces.cols.iter().flat_map(|piece| piece.values());
        let costs = self.pieces.costs.iter().flat_map(|&piece| costs_of(piece));
        for ((row, col), cost) in rows.zip(cols).zip(costs) {
            let (row, col) = (
                node(row, self.nodes, "edge's row")?,
                node(col, self.nodes, "edge's col")?,
            );
            if let Some(open) = self.open {
                let both = open.get(row).copied().unwrap_or(false)
                    && open.get(col).copied().unwrap_or(false);
                if !both {
                    continue;
                }
            }
            visit(
                row,
                i32::try_from(col).map_err(|_| JoinError::TooMany)?,
                cost,
            )?;
        }
        Ok(())
    }
}

fn node(value: i64, nodes: usize, what: &'static str) -> Result<usize, JoinError> {
    usize::try_from(value)
        .ok()
        .filter(|&at| at < nodes)
        .ok_or(JoinError::OffGraph(what))
}

fn compressed<'a, T, F, I>(
    kept: &Kept<'a>,
    costs_of: F,
    held: fn(Vec<T>) -> Costs,
) -> Result<Compressed, JoinError>
where
    T: Copy + Default + AddAssign,
    F: Fn(Floats<'a>) -> I,
    I: Iterator<Item = T>,
{
    let off = || JoinError::OffGraph("edge's row");
    let ends = kept.nodes.checked_add(1).ok_or(JoinError::TooMany)?;
    let mut start = vec![0usize; ends];
    kept.each(&costs_of, |row, _, _| {
        *start.get_mut(row + 1).ok_or_else(off)? += 1;
        Ok(())
    })?;
    let mut sum = 0usize;
    for at in &mut start {
        sum += *at;
        *at = sum;
    }
    let mut fill = start.clone();
    let mut indices = vec![0i32; sum];
    let mut costs = vec![T::default(); sum];
    kept.each(&costs_of, |row, col, cost| {
        let at = fill.get_mut(row).ok_or_else(off)?;
        *indices.get_mut(*at).ok_or_else(off)? = col;
        *costs.get_mut(*at).ok_or_else(off)? = cost;
        *at += 1;
        Ok(())
    })?;
    let mut indptr = Vec::with_capacity(ends);
    indptr.push(0i32);
    let (mut put, mut thrice) = (0usize, 0usize);
    let mut row: Vec<(i32, T)> = Vec::with_capacity(32);
    for (&first, &past) in start.iter().zip(start.iter().skip(1)) {
        row.clear();
        let cols = indices.get(first..past).ok_or_else(off)?;
        let prices = costs.get(first..past).ok_or_else(off)?;
        row.extend(cols.iter().copied().zip(prices.iter().copied()));
        row.sort_by_key(|edge| edge.0);
        let mut current: Option<(i32, T, usize)> = None;
        for &(col, cost) in &row {
            match &mut current {
                Some((at, sum, copies)) if *at == col => {
                    *sum += cost;
                    *copies += 1;
                    if *copies == 3 {
                        thrice += 1;
                    }
                }
                _ => {
                    if let Some((at, sum, _)) = current.replace((col, cost, 1)) {
                        put = placed(&mut indices, &mut costs, put, (at, sum))?;
                    }
                }
            }
        }
        if let Some((at, sum, _)) = current {
            put = placed(&mut indices, &mut costs, put, (at, sum))?;
        }
        indptr.push(i32::try_from(put).map_err(|_| JoinError::TooMany)?);
    }
    indices.truncate(put);
    costs.truncate(put);
    Ok(Compressed {
        indptr,
        indices,
        costs: held(costs),
        thrice,
    })
}

fn placed<T>(
    indices: &mut [i32],
    costs: &mut [T],
    put: usize,
    (col, cost): (i32, T),
) -> Result<usize, JoinError> {
    let off = JoinError::OffGraph("edge laid out");
    *indices.get_mut(put).ok_or(off.clone())? = col;
    *costs.get_mut(put).ok_or(off)? = cost;
    Ok(put + 1)
}
