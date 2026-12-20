// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use crate::arrays::Ints;
use crate::error::StraightError;
use crate::grid::Shape;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Cell {
    pub row: i64,
    pub col: i64,
}

#[derive(Clone, Copy, Debug)]
pub struct Plane<'a, T> {
    pub shape: Shape,
    pub values: &'a [T],
}

impl<T: Copy> Plane<'_, T> {
    fn at(&self, cell: Cell, what: &'static str) -> Result<T, StraightError> {
        let off = StraightError::OffArray(what);
        let row = usize::try_from(cell.row).map_err(|_| off.clone())?;
        let col = usize::try_from(cell.col).map_err(|_| off.clone())?;
        if row >= self.shape.rows || col >= self.shape.cols {
            return Err(off);
        }
        let place = self.shape.cell(row, col).map_err(|_| off.clone())?;
        self.values.get(place).copied().ok_or(off)
    }
}

#[derive(Clone, Copy, Debug)]
pub struct StepMask<'a> {
    pub dr: i64,
    pub dc: i64,
    pub row0: i64,
    pub col0: i64,
    pub walks: Plane<'a, bool>,
}

#[derive(Clone, Copy, Debug)]
pub struct YardGrid {
    pub origin: f64,
    pub span: i64,
    pub step: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct Walls<'a> {
    pub yards: &'a [i64],
    pub spots: &'a [f64],
    pub grid: YardGrid,
}

impl Walls<'_> {
    fn spot(&self, i: usize) -> Result<(f64, f64), StraightError> {
        let off = StraightError::OffArray("cell's spot");
        let at = i.checked_mul(2).ok_or(off.clone())?;
        let north = self.spots.get(at).copied().ok_or(off.clone())?;
        let west = self.spots.get(at + 1).copied().ok_or(off)?;
        Ok((north, west))
    }

    fn crossed(&self, i: usize, j: usize) -> Result<bool, StraightError> {
        let (from, to) = (self.spot(i)?, self.spot(j)?);
        let (dn, dw) = (to.0 - from.0, to.1 - from.1);
        let reach = (dn.hypot(dw) / self.grid.step).ceil();
        if !(0.0..1e9).contains(&reach) {
            return Err(StraightError::TooFar);
        }
        let div = reach as usize;
        let step = if div > 0 { 1.0 / div as f64 } else { 0.0 };
        for k in 0..=div {
            let t = if k == div && div > 0 {
                1.0
            } else {
                k as f64 * step
            };
            let yard = self.yard(from.0 + dn * t, from.1 + dw * t)?;
            if self.yards.binary_search(&yard).is_ok() {
                return Ok(true);
            }
        }
        Ok(false)
    }

    fn yard(&self, north: f64, west: f64) -> Result<i64, StraightError> {
        let whole = |x: f64| {
            let y = (self.grid.origin - x).floor();
            if (-1e15..1e15).contains(&y) {
                Ok(y as i64)
            } else {
                Err(StraightError::TooFar)
            }
        };
        whole(north)?
            .checked_mul(self.grid.span)
            .and_then(|rows| rows.checked_add(whole(west).ok()?))
            .ok_or(StraightError::TooFar)
    }
}

#[derive(Clone, Copy, Debug)]
pub struct TerrainLine<'a> {
    pub steps: &'a [StepMask<'a>],
    pub weights: Option<Plane<'a, f64>>,
    pub danger: Option<Plane<'a, f32>>,
    pub walls: Option<Walls<'a>>,
    pub red_slack: f64,
}

impl TerrainLine<'_> {
    fn allowed(&self, from: Cell, to: Cell) -> Result<bool, StraightError> {
        let (dr, dc) = (to.row - from.row, to.col - from.col);
        let mask = self
            .steps
            .iter()
            .find(|mask| mask.dr == dr && mask.dc == dc)
            .ok_or(StraightError::NoStep(dr, dc))?;
        let (i, j) = (from.row - mask.row0, from.col - mask.col0);
        let inside = usize::try_from(i)
            .ok()
            .zip(usize::try_from(j).ok())
            .filter(|&(i, j)| i < mask.walks.shape.rows && j < mask.walks.shape.cols);
        match inside {
            Some(_) => mask.walks.at(Cell { row: i, col: j }, "step's walk"),
            None => Ok(false),
        }
    }

    fn red(&self, cells: &[Cell]) -> Result<Option<Vec<f64>>, StraightError> {
        let Some(danger) = self.danger else {
            return Ok(None);
        };
        let mut red = Vec::with_capacity(cells.len());
        let mut sum = 0.0;
        red.push(sum);
        for (a, b) in cells.iter().zip(cells.iter().skip(1)) {
            let step = if danger.at(*b, "cell's danger")? > 0.0 {
                hypot(b.row - a.row, b.col - a.col)
            } else {
                0.0
            };
            sum += step;
            red.push(sum);
        }
        Ok(Some(red))
    }

    fn ok(
        &self,
        cells: &[Cell],
        red: Option<&[f64]>,
        i: usize,
        j: usize,
    ) -> Result<bool, StraightError> {
        let off = || StraightError::OffArray("chain's cell");
        let (a, b) = (
            *cells.get(i).ok_or_else(off)?,
            *cells.get(j).ok_or_else(off)?,
        );
        let n = (b.row - a.row).abs().max((b.col - a.col).abs());
        let ends_w = match self.weights {
            Some(w) => Some((w.at(a, "cell's weight")?, w.at(b, "cell's weight")?)),
            None => None,
        };
        let ends_d = match self.danger {
            Some(d) => Some((d.at(a, "cell's danger")?, d.at(b, "cell's danger")?)),
            None => None,
        };
        let limit = ends_w.map(|(wa, wb)| py_max(wa, wb));
        let mobs = ends_d.map(|(da, db)| py_max(da, db));
        let mut cheapest = ends_w.map(|(wa, wb)| py_min(wa, wb));
        let mut reached = 0u32;
        let mut prev = a;
        for k in 1..=n {
            let p = Cell {
                row: rounded(a.row, b.row - a.row, k, n),
                col: rounded(a.col, b.col - a.col, k, n),
            };
            if !self.allowed(prev, p)? {
                return Ok(false);
            }
            if let (Some(w), Some(limit)) = (self.weights, limit) {
                if w.at(p, "cell's weight")? > limit + 1e-6 {
                    return Ok(false);
                }
            }
            if let (Some(d), Some(mobs)) = (self.danger, mobs) {
                let here = d.at(p, "cell's danger")?;
                if here > mobs + 1e-6_f32 {
                    return Ok(false);
                }
                if here > 0.0 {
                    reached += 1;
                }
            }
            if let (Some(w), Some(least)) = (self.weights, cheapest) {
                cheapest = Some(py_min(least, w.at(p, "cell's weight")?));
            }
            prev = p;
        }
        if let Some(red) = red {
            let cut = red.get(j).ok_or_else(off)? - red.get(i).ok_or_else(off)?;
            let through = f64::from(reached) * hypot(b.row - a.row, b.col - a.col) / n as f64;
            if reached > 0 && through > cut + self.red_slack {
                return Ok(false);
            }
        }
        if let Some(walls) = self.walls {
            if walls.crossed(i, j)? {
                return Ok(false);
            }
        }
        self.keeps_cheap(cells, i, j, cheapest)
    }

    fn keeps_cheap(
        &self,
        cells: &[Cell],
        i: usize,
        j: usize,
        cheapest: Option<f64>,
    ) -> Result<bool, StraightError> {
        let (Some(weights), Some(cheapest)) = (self.weights, cheapest) else {
            return Ok(true);
        };
        let skipped = cells
            .get(i + 1..j)
            .ok_or(StraightError::OffArray("chain's cell"))?;
        let mut least: Option<f64> = None;
        for &cell in skipped {
            let w = weights.at(cell, "cell's weight")?;
            least = Some(least.map_or(w, |l| py_min(l, w)));
        }
        Ok(least.is_none_or(|least| least >= cheapest - 1e-6))
    }
}

pub fn straightened(cells: &[Cell], line: &TerrainLine<'_>) -> Result<Vec<usize>, StraightError> {
    if cells.len() < 3 {
        return Ok((0..cells.len()).collect());
    }
    let red = line.red(cells)?;
    let last = cells.len() - 1;
    let (mut kept, mut i) = (vec![0], 0);
    while i < last {
        let mut j = last;
        while j > i + 1 && !line.ok(cells, red.as_deref(), i, j)? {
            j = if j - i > 40 {
                (i + 1).max(i + (j - i) / 2)
            } else {
                j - 1
            };
        }
        kept.push(j);
        i = j;
    }
    Ok(kept)
}

#[derive(Clone, Copy, Debug)]
pub struct FloorWalk<'a> {
    pub nodes: &'a [i64],
    pub heights: &'a [f32],
    pub swim: &'a [bool],
    pub shape: Shape,
    pub layers: usize,
    pub res: f64,
    pub indptr: Ints<'a>,
    pub indices: Ints<'a>,
    pub stair: f64,
    pub hop: f64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Spot {
    row: i64,
    col: i64,
    layer: i64,
}

impl FloorWalk<'_> {
    fn spot(&self, node: i64) -> Result<Spot, StraightError> {
        let off = StraightError::OffArray("floor node");
        let at = usize::try_from(node)
            .ok()
            .and_then(|n| n.checked_mul(3))
            .ok_or(off.clone())?;
        let got = |k: usize| self.nodes.get(at + k).copied().ok_or(off.clone());
        Ok(Spot {
            row: got(0)?,
            col: got(1)?,
            layer: got(2)?,
        })
    }

    fn place(&self, spot: Spot) -> Result<usize, StraightError> {
        let off = StraightError::OffArray("layer's spot");
        let row = usize::try_from(spot.row).map_err(|_| off.clone())?;
        let col = usize::try_from(spot.col).map_err(|_| off.clone())?;
        let layer = usize::try_from(spot.layer).map_err(|_| off.clone())?;
        if row >= self.shape.rows || col >= self.shape.cols || layer >= self.layers {
            return Err(off);
        }
        self.shape
            .cell(row, col)
            .ok()
            .and_then(|cell| cell.checked_mul(self.layers))
            .and_then(|start| start.checked_add(layer))
            .ok_or(off)
    }

    fn height(&self, spot: Spot) -> Result<f32, StraightError> {
        let place = self.place(spot)?;
        self.heights
            .get(place)
            .copied()
            .ok_or(StraightError::OffArray("layer's height"))
    }

    fn swum(&self, spot: Spot) -> Result<bool, StraightError> {
        let place = self.place(spot)?;
        self.swim
            .get(place)
            .copied()
            .ok_or(StraightError::OffArray("layer's swim"))
    }

    fn moves(&self, node: i64) -> Result<impl Iterator<Item = Option<i64>> + '_, StraightError> {
        let off = StraightError::OffArray("graph's row");
        let at = usize::try_from(node).map_err(|_| off.clone())?;
        let first = self.indptr.at(at).ok_or(off.clone())?;
        let past = self.indptr.at(at + 1).ok_or(off.clone())?;
        let (first, past) = (
            usize::try_from(first).map_err(|_| off.clone())?,
            usize::try_from(past).map_err(|_| off)?,
        );
        Ok((first..past).map(|k| self.indices.at(k)))
    }

    fn drop(&self, a: i64, b: i64) -> Result<bool, StraightError> {
        let (sa, sb) = (self.spot(a)?, self.spot(b)?);
        let across = hypot(sb.row - sa.row, sb.col - sa.col) * self.res;
        let hop = (across * self.stair + self.hop) as f32;
        let fell = self.height(sa)? - self.height(sb)? > hop;
        if !fell {
            return Ok(false);
        }
        for to in self.moves(b)? {
            if to.ok_or(StraightError::OffArray("graph's move"))? == a {
                return Ok(false);
            }
        }
        Ok(true)
    }

    fn ok(&self, a: i64, b: i64, hot: Option<&[f32]>) -> Result<bool, StraightError> {
        let (sa, sb) = (self.spot(a)?, self.spot(b)?);
        let (ha, hb) = (self.height(sa)?, self.height(sb)?);
        let wet = self.swum(sa)? || self.swum(sb)?;
        let mobs = match hot {
            Some(hot) => Some(py_max(danger(hot, a)?, danger(hot, b)?)),
            None => None,
        };
        let n = (sb.row - sa.row).abs().max((sb.col - sa.col).abs());
        let mut cur = a;
        for k in 1..=n {
            let (row, col) = (
                rounded(sa.row, sb.row - sa.row, k, n),
                rounded(sa.col, sb.col - sa.col, k, n),
            );
            let want = f64::from(ha) + f64::from((hb - ha) * k as f32) / n as f64;
            let mut best: Option<(i64, f64)> = None;
            for to in self.moves(cur)? {
                let to = to.ok_or(StraightError::OffArray("graph's move"))?;
                let spot = self.spot(to)?;
                if spot.row != row || spot.col != col || (!wet && self.swum(spot)?) {
                    continue;
                }
                if self.drop(cur, to)? {
                    continue;
                }
                let d = (f64::from(self.height(spot)?) - want).abs();
                if d < best.map_or(1e9, |(_, least)| least) {
                    best = Some((to, d));
                }
            }
            let Some((next, _)) = best else {
                return Ok(false);
            };
            if let (Some(hot), Some(mobs)) = (hot, mobs) {
                if danger(hot, next)? > mobs + 1e-6_f32 {
                    return Ok(false);
                }
            }
            cur = next;
        }
        Ok(cur == b)
    }
}

pub fn floor_straightened(
    walk: &FloorWalk<'_>,
    chain: &[i64],
    hot: Option<&[f32]>,
) -> Result<Vec<usize>, StraightError> {
    if chain.len() < 3 {
        return Ok((0..chain.len()).collect());
    }
    let node = |k: usize| {
        chain
            .get(k)
            .copied()
            .ok_or(StraightError::OffArray("chain's node"))
    };
    let last = chain.len() - 1;
    let (mut kept, mut i) = (vec![0], 0);
    while i < last {
        let mut j = last.min(i + 80);
        while j > i + 1 && !walk.ok(node(i)?, node(j)?, hot)? {
            j -= if j - i < 12 { 1 } else { 1.max((j - i) / 4) };
        }
        kept.push(j);
        i = j;
    }
    Ok(kept)
}

fn danger(hot: &[f32], node: i64) -> Result<f32, StraightError> {
    usize::try_from(node)
        .ok()
        .and_then(|at| hot.get(at).copied())
        .ok_or(StraightError::OffArray("floor node's danger"))
}

fn rounded(a: i64, d: i64, k: i64, n: i64) -> i64 {
    (a as f64 + (d * k) as f64 / n as f64).round_ties_even() as i64
}

fn hypot(dr: i64, dc: i64) -> f64 {
    let (x, y) = (dr as f64, dc as f64);
    (x * x + y * y).sqrt()
}

fn py_max<T: PartialOrd>(a: T, b: T) -> T {
    if b > a { b } else { a }
}

fn py_min<T: PartialOrd>(a: T, b: T) -> T {
    if b < a { b } else { a }
}
