// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use numpy::{IntoPyArray, PyArray1, PyReadonlyArray1};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::cmp::Ordering;
use std::collections::BinaryHeap;

const NO_NODE: i32 = -9999;

#[derive(Clone, Copy)]
struct Entry {
    d: f64,
    v: u32,
}

impl PartialEq for Entry {
    fn eq(&self, o: &Self) -> bool {
        self.cmp(o) == Ordering::Equal
    }
}
impl Eq for Entry {}
impl PartialOrd for Entry {
    fn partial_cmp(&self, o: &Self) -> Option<Ordering> {
        Some(self.cmp(o))
    }
}
impl Ord for Entry {
    fn cmp(&self, o: &Self) -> Ordering {
        o.d.total_cmp(&self.d).then(self.v.cmp(&o.v))
    }
}

fn search<W: Copy + Into<f64>>(
    ip: &[i32],
    ix: &[i32],
    w: &[W],
    sources: &[usize],
) -> (Vec<f64>, Vec<i32>) {
    let n = ip.len() - 1;
    let mut dist = vec![f64::INFINITY; n];
    let mut pred = vec![NO_NODE; n];
    let mut done = vec![false; n];
    let mut heap = BinaryHeap::with_capacity(1024);
    for &s in sources {
        if dist[s] != 0.0 {
            dist[s] = 0.0;
            heap.push(Entry {
                d: 0.0,
                v: s as u32,
            });
        }
    }
    while let Some(Entry { d, v }) = heap.pop() {
        let v = v as usize;
        if done[v] {
            continue;
        }
        done[v] = true;
        for k in ip[v] as usize..ip[v + 1] as usize {
            let u = ix[k] as usize;
            if done[u] {
                continue;
            }
            let nd = d + w[k].into();
            if nd < dist[u] {
                dist[u] = nd;
                pred[u] = v as i32;
                heap.push(Entry { d: nd, v: u as u32 });
            }
        }
    }
    (dist, pred)
}

fn checked(n: usize, sources: Vec<i64>) -> PyResult<Vec<usize>> {
    sources
        .into_iter()
        .map(|s| {
            if s >= 0 && (s as usize) < n {
                Ok(s as usize)
            } else {
                Err(PyValueError::new_err("a source out of the graph"))
            }
        })
        .collect()
}

type Walked<'py> = (Bound<'py, PyArray1<f64>>, Bound<'py, PyArray1<i32>>);

#[pyfunction]
fn dijkstra<'py>(
    py: Python<'py>,
    indptr: PyReadonlyArray1<'py, i32>,
    indices: PyReadonlyArray1<'py, i32>,
    data: &Bound<'py, PyAny>,
    sources: Vec<i64>,
) -> PyResult<Walked<'py>> {
    let (ip, ix) = (indptr.as_slice()?, indices.as_slice()?);
    if ip.is_empty() {
        return Err(PyValueError::new_err("an empty indptr"));
    }
    let src = checked(ip.len() - 1, sources)?;
    let (dist, pred) = if let Ok(d) = data.extract::<PyReadonlyArray1<'py, f64>>() {
        let w = d.as_slice()?;
        py.detach(|| search(ip, ix, w, &src))
    } else {
        let d = data.extract::<PyReadonlyArray1<'py, f32>>()?;
        let w = d.as_slice()?;
        py.detach(|| search(ip, ix, w, &src))
    };
    Ok((dist.into_pyarray(py), pred.into_pyarray(py)))
}

fn hot_of(north: &[f64], west: &[f64], z: &[f32], rows: &[f32], within: f32) -> Vec<f32> {
    let mut hot = vec![0f32; z.len()];
    for row in rows.as_chunks::<5>().0 {
        let (n, w, r, weight, mz) = (row[0] as f64, row[1] as f64, row[2], row[3], row[4]);
        let reach = (r * r) as f64;
        for i in 0..z.len() {
            let (dn, dw) = (north[i] - n, west[i] - w);
            if dn * dn + dw * dw <= reach && (z[i] - mz).abs() <= within {
                hot[i] += weight;
            }
        }
    }
    hot
}

#[pyfunction]
fn floor_hot<'py>(
    py: Python<'py>,
    north: PyReadonlyArray1<'py, f64>,
    west: PyReadonlyArray1<'py, f64>,
    z: PyReadonlyArray1<'py, f32>,
    rows: PyReadonlyArray1<'py, f32>,
    within: f32,
) -> PyResult<Bound<'py, PyArray1<f32>>> {
    let (n, w, h, r) = (
        north.as_slice()?,
        west.as_slice()?,
        z.as_slice()?,
        rows.as_slice()?,
    );
    if n.len() != h.len() || w.len() != h.len() || r.len() % 5 != 0 {
        return Err(PyValueError::new_err(
            "floor arrays of other lengths, or rows not of 5",
        ));
    }
    let hot = py.detach(|| hot_of(n, w, h, r, within));
    Ok(hot.into_pyarray(py))
}

#[allow(clippy::too_many_arguments)]
fn stamp(
    h: usize,
    w: usize,
    mobs: &[f64],
    single: bool,
    weights: &[f32],
    mz: &[f32],
    ground: &Ground,
    extra: f64,
    ringed: bool,
    under: f32,
) -> (Vec<f32>, Vec<f32>, Vec<f32>) {
    let mut danger = vec![0f32; h * w];
    let mut worth = vec![0f32; h * w];
    let mut ring = if ringed {
        vec![0f32; h * w]
    } else {
        Vec::new()
    };
    let trunc = |x: f64| x as i64;
    for (k, m) in mobs.as_chunks::<3>().0.iter().enumerate() {
        let (mr, mc, rad, weight) = (m[0], m[1], m[2], weights[k]);
        let reach = Reach::of(mr, mc, rad, if weight > 0.0 { extra } else { 0.0 }, single);
        let out = reach.out;
        let i0 = trunc(reach.top).max(0) as usize;
        let i1 = (trunc(reach.bottom) + 2).min(h as i64).max(0) as usize;
        let j0 = trunc(reach.left).max(0) as usize;
        let j1 = (trunc(reach.right) + 2).min(w as i64).max(0) as usize;
        if weight > 0.0 && mz[k].is_finite() {
            let gi = trunc(mr).max(0).min(h as i64 - 1) as usize;
            let gj = trunc(mc).max(0).min(w as i64 - 1) as usize;
            if ground.covers(gi * w + gj, mz[k], under) {
                continue;
            }
        }
        let (rad2, out2) = (reach.rad2, reach.out2);
        for i in i0..i1 {
            let di = i as f64 + 0.5 - mr;
            for j in j0..j1 {
                let dj = j as f64 + 0.5 - mc;
                let d2 = di * di + dj * dj;
                let reached = if d2 <= rad2 { 1f32 } else { 0f32 };
                let at = i * w + j;
                if weight >= 0.0 {
                    danger[at] += weight * reached;
                    if ringed && weight > 0.0 {
                        let deep = ((out - d2.sqrt()) / extra).clamp(0.0, 1.0)
                            * if d2 <= out2 { 1.0 } else { 0.0 };
                        let x = (weight as f64) * deep;
                        let kept = ring[at] as f64;
                        ring[at] = (if x > kept { x } else { kept }) as f32;
                    }
                } else {
                    worth[at] -= weight * reached;
                }
            }
        }
    }
    (danger, worth, ring)
}

struct Reach {
    top: f64,
    bottom: f64,
    left: f64,
    right: f64,
    out: f64,
    rad2: f64,
    out2: f64,
}

impl Reach {
    fn of(mr: f64, mc: f64, rad: f64, extra: f64, single: bool) -> Reach {
        if single {
            let (r, c, d) = (mr as f32, mc as f32, rad as f32);
            let o = d + extra as f32;
            Reach {
                top: (r - o) as f64,
                bottom: (r + o) as f64,
                left: (c - o) as f64,
                right: (c + o) as f64,
                out: o as f64,
                rad2: (d * d) as f64,
                out2: (o * o) as f64,
            }
        } else {
            let o = rad + extra;
            Reach {
                top: mr - o,
                bottom: mr + o,
                left: mc - o,
                right: mc + o,
                out: o,
                rad2: rad * rad,
                out2: o * o,
            }
        }
    }
}

enum Ground<'a> {
    Single(&'a [f32]),
    Double(&'a [f64]),
}

impl Ground<'_> {
    fn covers(&self, at: usize, mz: f32, under: f32) -> bool {
        match self {
            Ground::Single(g) => g
                .get(at)
                .is_some_and(|&gz| gz.is_finite() && mz < gz - under),
            Ground::Double(g) => g
                .get(at)
                .is_some_and(|&gz| gz.is_finite() && (mz as f64) < gz - under as f64),
        }
    }

    fn len(&self) -> usize {
        match self {
            Ground::Single(g) => g.len(),
            Ground::Double(g) => g.len(),
        }
    }
}

type Stamped<'py> = (
    Bound<'py, PyArray1<f32>>,
    Bound<'py, PyArray1<f32>>,
    Bound<'py, PyArray1<f32>>,
);

#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn mob_stamp<'py>(
    py: Python<'py>,
    h: usize,
    w: usize,
    mobs: PyReadonlyArray1<'py, f64>,
    single: bool,
    weights: PyReadonlyArray1<'py, f32>,
    mz: PyReadonlyArray1<'py, f32>,
    ground: &Bound<'py, PyAny>,
    extra: f64,
    ringed: bool,
    under: f32,
) -> PyResult<Stamped<'py>> {
    let (m, wt, z) = (mobs.as_slice()?, weights.as_slice()?, mz.as_slice()?);
    let ground32 = ground.extract::<PyReadonlyArray1<'py, f32>>();
    let ground64 = ground.extract::<PyReadonlyArray1<'py, f64>>();
    let g = match (&ground32, &ground64) {
        (Ok(s), _) => Ground::Single(s.as_slice()?),
        (_, Ok(d)) => Ground::Double(d.as_slice()?),
        _ => {
            return Err(PyValueError::new_err(
                "the ground neither float32 nor float64",
            ))
        }
    };
    if m.len() != 3 * wt.len() || z.len() != wt.len() || g.len() != h * w || h == 0 || w == 0 {
        return Err(PyValueError::new_err("mob or grid arrays of other lengths"));
    }
    let (d, wo, r) = py.detach(|| stamp(h, w, m, single, wt, z, &g, extra, ringed, under));
    Ok((d.into_pyarray(py), wo.into_pyarray(py), r.into_pyarray(py)))
}

struct CellBox {
    r0: i64,
    c0: i64,
    r1: i64,
    c1: i64,
}

impl CellBox {
    fn holds(&self, r: i64, c: i64) -> bool {
        r >= self.r0 && r < self.r1 && c >= self.c0 && c < self.c1
    }
}

struct YardGrid {
    corner: f64,
    origin: i64,
    span: i64,
    cell: f64,
}

impl YardGrid {
    fn cell_of(&self, k: i64) -> i64 {
        floor_div(self.corner - ((self.origin - k) as f64 - 0.5), self.cell) as i64
    }
}

fn floor_div(a: f64, b: f64) -> f64 {
    if b == 0.0 {
        return a / b;
    }
    let rem = a % b;
    let mut div = (a - rem) / b;
    if rem != 0.0 && ((b < 0.0) != (rem < 0.0)) {
        div -= 1.0;
    }
    if div != 0.0 {
        let floor = div.floor();
        if div - floor > 0.5 {
            floor + 1.0
        } else {
            floor
        }
    } else {
        0.0f64.copysign(a / b)
    }
}

fn walls_in(
    cells: &CellBox,
    grid: &YardGrid,
    barred: &[&[i64]],
    jumped: &[&[i64]],
    yards: &[&[i64]],
) -> (Vec<i64>, Vec<i64>, Vec<i64>) {
    let moves = |areas: &[&[i64]]| -> Vec<i64> {
        areas
            .iter()
            .flat_map(|codes| codes.iter().copied())
            .filter(|code| {
                let at = code.div_euclid(8);
                cells.holds(at.div_euclid(8192), at.rem_euclid(8192))
            })
            .collect()
    };
    let mut kept: Vec<i64> = yards
        .iter()
        .flat_map(|ys| ys.iter().copied())
        .filter(|y| {
            cells.holds(
                grid.cell_of(y.div_euclid(grid.span)),
                grid.cell_of(y.rem_euclid(grid.span)),
            )
        })
        .collect();
    kept.sort_unstable();
    kept.dedup();
    (moves(barred), moves(jumped), kept)
}

fn slices_of<'a>(arrays: &'a [PyReadonlyArray1<'_, i64>]) -> PyResult<Vec<&'a [i64]>> {
    arrays
        .iter()
        .map(|a| a.as_slice().map_err(PyErr::from))
        .collect()
}

type Walls<'py> = (
    Bound<'py, PyArray1<i64>>,
    Bound<'py, PyArray1<i64>>,
    Bound<'py, PyArray1<i64>>,
);

#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn box_walls<'py>(
    py: Python<'py>,
    r0: i64,
    c0: i64,
    r1: i64,
    c1: i64,
    barred: Vec<PyReadonlyArray1<'py, i64>>,
    jumped: Vec<PyReadonlyArray1<'py, i64>>,
    yards: Vec<PyReadonlyArray1<'py, i64>>,
    corner: f64,
    origin: i64,
    span: i64,
    cell: f64,
) -> PyResult<Walls<'py>> {
    if barred.len() != jumped.len() || barred.len() != yards.len() || span <= 0 {
        return Err(PyValueError::new_err(
            "areas' walls of other lengths, or a yard span not above 0",
        ));
    }
    let (b, j, y) = (slices_of(&barred)?, slices_of(&jumped)?, slices_of(&yards)?);
    let cells = CellBox { r0, c0, r1, c1 };
    let grid = YardGrid {
        corner,
        origin,
        span,
        cell,
    };
    let (kb, kj, ky) = py.detach(|| walls_in(&cells, &grid, &b, &j, &y));
    Ok((
        kb.into_pyarray(py),
        kj.into_pyarray(py),
        ky.into_pyarray(py),
    ))
}

mod arrays;
mod bends;
mod coaching;
mod components;
mod dungeon_picks;
mod exposure;
mod floors;
mod join;
mod json;
mod loops;
mod map;
mod market;
mod nearby;
mod ordering;
mod picks;
mod prices;
mod priorities;
mod regional;
mod rides;
mod rotation;
mod sampling;
mod search;
mod straight;
mod terrain;
mod tours;
mod trails;
mod upgrades;

#[pymodule]
fn wayloop(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(rotation::rotation_review, m)?)?;
    m.add_function(wrap_pyfunction!(coaching::rotation_day, m)?)?;
    m.add_function(wrap_pyfunction!(coaching::rotation_summary, m)?)?;
    m.add_function(wrap_pyfunction!(dungeon_picks::dungeon_picks, m)?)?;
    m.add_function(wrap_pyfunction!(floors::floor_edges, m)?)?;
    m.add_function(wrap_pyfunction!(floors::meeting_pairs, m)?)?;
    m.add_function(wrap_pyfunction!(terrain::terrain, m)?)?;
    m.add_function(wrap_pyfunction!(terrain::weights, m)?)?;
    m.add("LeftToPython", m.py().get_type::<terrain::LeftToPython>())?;
    m.add_function(wrap_pyfunction!(box_walls, m)?)?;
    m.add_function(wrap_pyfunction!(mob_stamp, m)?)?;
    m.add_function(wrap_pyfunction!(dijkstra, m)?)?;
    m.add_function(wrap_pyfunction!(join::join, m)?)?;
    m.add_function(wrap_pyfunction!(json::json_batches, m)?)?;
    m.add_function(wrap_pyfunction!(market::sale_moments, m)?)?;
    m.add_function(wrap_pyfunction!(market::sale_ranges, m)?)?;
    m.add_function(wrap_pyfunction!(picks::buy_prices, m)?)?;
    m.add_function(wrap_pyfunction!(loops::loop_move, m)?)?;
    m.add_function(wrap_pyfunction!(map::quest_points, m)?)?;
    m.add_function(wrap_pyfunction!(map::visible_quests, m)?)?;
    m.add_function(wrap_pyfunction!(tours::shortest_tour, m)?)?;
    m.add_function(wrap_pyfunction!(upgrades::gear_totals, m)?)?;
    m.add_function(wrap_pyfunction!(regional::regional_walk, m)?)?;
    m.add_function(wrap_pyfunction!(regional::regional_danger, m)?)?;
    m.add_function(wrap_pyfunction!(regional::closest_reached, m)?)?;
    m.add_function(wrap_pyfunction!(prices::regional_prices, m)?)?;
    m.add_function(wrap_pyfunction!(regional::best_connections, m)?)?;
    m.add_function(wrap_pyfunction!(trails::trail_index, m)?)?;
    m.add_function(wrap_pyfunction!(trails::trail_masks, m)?)?;
    m.add_function(wrap_pyfunction!(regional::regional_reach, m)?)?;
    m.add_function(wrap_pyfunction!(tours::visit_clocks, m)?)?;
    m.add_function(wrap_pyfunction!(picks::buy_funding, m)?)?;
    m.add_function(wrap_pyfunction!(loops::nearest_segments, m)?)?;
    m.add_function(wrap_pyfunction!(rides::ride_ground, m)?)?;
    m.add_function(wrap_pyfunction!(search::vocabulary, m)?)?;
    m.add_function(wrap_pyfunction!(search::item_words, m)?)?;
    m.add_function(wrap_pyfunction!(search::npc_distances, m)?)?;
    m.add_function(wrap_pyfunction!(straight::straightened, m)?)?;
    m.add_function(wrap_pyfunction!(straight::floor_straightened, m)?)?;
    m.add_function(wrap_pyfunction!(nearby::nearby_floors, m)?)?;
    m.add_function(wrap_pyfunction!(ordering::quest_dependencies, m)?)?;
    m.add_function(wrap_pyfunction!(exposure::path_exposure, m)?)?;
    m.add_function(wrap_pyfunction!(components::region_sections, m)?)?;
    m.add_function(wrap_pyfunction!(sampling::walk_samples, m)?)?;
    m.add_function(wrap_pyfunction!(bends::leg_bends, m)?)?;
    m.add_function(wrap_pyfunction!(ordering::hub_spacing, m)?)?;
    m.add_function(wrap_pyfunction!(ordering::placement_limits, m)?)?;
    m.add_function(wrap_pyfunction!(ordering::protected_slots, m)?)?;
    m.add_function(wrap_pyfunction!(floor_hot, m)?)?;
    Ok(())
}
