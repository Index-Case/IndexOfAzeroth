// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
use crate::arrays::Floats;
use crate::error::FloorError;
use crate::grid::Shape;
use crate::number::min32;

impl Floats<'_> {
    fn at(self, place: usize, what: &'static str) -> Result<Float, FloorError> {
        match self {
            Floats::Single(values) => values.get(place).copied().map(Float::Single),
            Floats::Double(values) => values.get(place).copied().map(Float::Double),
        }
        .ok_or(FloorError::OffArray(what))
    }
}

#[derive(Clone, Copy, Debug)]
enum Float {
    Single(f32),
    Double(f64),
}

impl Float {
    fn wide(self) -> f64 {
        match self {
            Float::Single(x) => f64::from(x),
            Float::Double(x) => x,
        }
    }

    fn times(self, k: f64) -> Float {
        match self {
            Float::Single(x) => Float::Single(x * k as f32),
            Float::Double(x) => Float::Double(x * k),
        }
    }

    fn times_single(self, f: f32) -> Float {
        match self {
            Float::Single(x) => Float::Single(x * f),
            Float::Double(x) => Float::Double(x * f64::from(f)),
        }
    }

    fn less_single(self, g: f32) -> Float {
        match self {
            Float::Single(x) => Float::Single(x - g),
            Float::Double(x) => Float::Double(x - f64::from(g)),
        }
    }

    fn at_most(self, k: f64) -> bool {
        match self {
            Float::Single(x) => x <= k as f32,
            Float::Double(x) => x <= k,
        }
    }

    fn at_least(self, k: f64) -> bool {
        match self {
            Float::Single(x) => x >= k as f32,
            Float::Double(x) => x >= k,
        }
    }

    fn size_over(self, k: f64) -> bool {
        match self {
            Float::Single(x) => x.abs() > k as f32,
            Float::Double(x) => x.abs() > k,
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub struct FloorMoves<'a> {
    pub from: &'a [i64],
    pub to: &'a [i64],
    pub costs: Floats<'a>,
}

#[derive(Clone, Copy, Debug)]
pub struct Joins<'a> {
    pub nodes: &'a [i64],
    pub rows: &'a [i64],
    pub cols: &'a [i64],
    pub heights: Floats<'a>,
    pub yards: &'a [f64],
    pub onto: &'a [bool],
}

#[derive(Clone, Copy, Debug)]
pub struct Floor<'a> {
    pub offset: i64,
    pub moves: FloorMoves<'a>,
    pub dear: f64,
    pub hot: Option<&'a [f32]>,
    pub capital: Option<&'a [bool]>,
    pub joins: Joins<'a>,
}

impl Floor<'_> {
    fn check(&self) -> Result<(), FloorError> {
        let moves = self.moves.from.len();
        same("building's moves", self.moves.to.len(), moves)?;
        same("building's moves", self.moves.costs.count(), moves)?;
        let joins = self.joins.nodes.len();
        same("building's joins", self.joins.rows.len(), joins)?;
        same("building's joins", self.joins.cols.len(), joins)?;
        same("building's joins", self.joins.heights.count(), joins)?;
        same("building's joins", self.joins.yards.len(), joins)?;
        same("building's joins", self.joins.onto.len(), joins)
    }

    fn most_edges(&self) -> Option<usize> {
        self.joins
            .nodes
            .len()
            .checked_mul(2)
            .and_then(|joins| joins.checked_add(self.moves.from.len()))
    }

    fn priced_moves(&self, prices: &FloorPrices, edges: &mut FloorEdges) -> Result<(), FloorError> {
        let moves = self.moves;
        let (danger, cap) = (prices.danger_cost as f32, prices.danger_cap as f32);
        for (place, (&from, &to)) in moves.from.iter().zip(moves.to).enumerate() {
            let mut cost = moves.costs.at(place, "move's cost")?.times(self.dear);
            if let Some(hot) = self.hot {
                let near = (value(hot, from, "danger")? + value(hot, to, "danger")?) / 2.0;
                cost = cost.times_single(1.0 + danger * min32(near, cap));
            }
            if let Some(capital) = self.capital {
                let share = f64::from(u8::from(value(capital, from, "capital")?))
                    + f64::from(u8::from(value(capital, to, "capital")?));
                cost =
                    Float::Double(cost.wide() * (1.0 + (prices.capital_cost - 1.0) * share / 2.0));
            }
            edges.push(
                shifted(from, self.offset)?,
                shifted(to, self.offset)?,
                cost.wide(),
            );
        }
        Ok(())
    }

    fn joins_to(
        &self,
        ground: &JoinGround<'_>,
        prices: &FloorPrices,
        edges: &mut FloorEdges,
        downs: &mut Vec<Edge>,
    ) -> Result<(), FloorError> {
        downs.clear();
        let joins = self.joins;
        for (place, (&row, &col)) in joins.rows.iter().zip(joins.cols).enumerate() {
            if !ground.cells.holds(row, col) {
                continue;
            }
            let (r, c) = (row - ground.cells.r0, col - ground.cells.c0);
            let cell = ground.cell(r, c)?;
            let height = joins.heights.at(place, "join's height")?;
            let rise = height.less_single(at(ground.heights, cell, "ground")?);
            let open = at(ground.passable, cell, "passable cell")?;
            let up = open
                && at(joins.onto, place, "join's onto")?
                && rise.at_most(prices.join_up)
                && rise.at_least(-prices.join_yards);
            let down = open && rise.at_most(prices.join_yards) && rise.at_least(-prices.join_up);
            if !up && !down {
                continue;
            }
            let drop = f64::from(u8::from(rise.size_over(prices.join_up)));
            let yards = at(joins.yards, place, "join's yards")? + drop * prices.drop_cost;
            let terrain = ground.node(r, c, cell)?;
            let floor = shifted(at(joins.nodes, place, "join's node")?, self.offset)?;
            if up {
                edges.push(terrain, floor, yards);
            }
            if down {
                downs.push(Edge {
                    from: floor,
                    to: terrain,
                    cost: yards,
                });
            }
        }
        for edge in downs.iter() {
            edges.push(edge.from, edge.to, edge.cost);
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug)]
pub struct FloorPrices {
    pub danger_cost: f64,
    pub danger_cap: f64,
    pub capital_cost: f64,
    pub join_up: f64,
    pub join_yards: f64,
    pub drop_cost: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct CellBox {
    pub r0: i64,
    pub c0: i64,
    pub r1: i64,
    pub c1: i64,
}

impl CellBox {
    fn holds(&self, row: i64, col: i64) -> bool {
        row >= self.r0 && row < self.r1 && col >= self.c0 && col < self.c1
    }
}

#[derive(Clone, Copy, Debug)]
pub enum NodeMap<'a> {
    Cells(i64),
    Pieces(&'a [i64]),
}

#[derive(Clone, Copy, Debug)]
pub struct JoinGround<'a> {
    pub cells: CellBox,
    pub shape: Shape,
    pub heights: &'a [f32],
    pub passable: &'a [bool],
    pub nodes: NodeMap<'a>,
}

impl JoinGround<'_> {
    fn check(&self) -> Result<(), FloorError> {
        let cells = self.shape.cells().map_err(|_| FloorError::Overflow)?;
        same("ground's heights", self.heights.len(), cells)?;
        same("ground's passable cells", self.passable.len(), cells)?;
        match self.nodes {
            NodeMap::Pieces(pieces) => same("ground's pieces", pieces.len(), cells),
            NodeMap::Cells(_) => Ok(()),
        }
    }

    fn cell(&self, row: i64, col: i64) -> Result<usize, FloorError> {
        let off = FloorError::OffArray("ground's cell");
        let (r, c) = (
            usize::try_from(row).map_err(|_| off.clone())?,
            usize::try_from(col).map_err(|_| off.clone())?,
        );
        if r >= self.shape.rows || c >= self.shape.cols {
            return Err(off);
        }
        self.shape.cell(r, c).map_err(|_| off)
    }

    fn node(&self, row: i64, col: i64, cell: usize) -> Result<i64, FloorError> {
        match self.nodes {
            NodeMap::Cells(cols) => row
                .checked_mul(cols)
                .and_then(|start| start.checked_add(col))
                .ok_or(FloorError::Overflow),
            NodeMap::Pieces(pieces) => at(pieces, cell, "ground's piece"),
        }
    }
}

#[derive(Clone, Copy, Debug)]
struct Edge {
    from: i64,
    to: i64,
    cost: f64,
}

#[derive(Clone, Debug, Default, PartialEq)]
pub struct FloorEdges {
    pub rows: Vec<i64>,
    pub cols: Vec<i64>,
    pub costs: Vec<f64>,
}

impl FloorEdges {
    fn with_capacity(edges: usize) -> FloorEdges {
        FloorEdges {
            rows: Vec::with_capacity(edges),
            cols: Vec::with_capacity(edges),
            costs: Vec::with_capacity(edges),
        }
    }

    fn push(&mut self, from: i64, to: i64, cost: f64) {
        self.rows.push(from);
        self.cols.push(to);
        self.costs.push(cost);
    }
}

pub fn floor_edges(
    ground: &JoinGround<'_>,
    floors: &[Floor<'_>],
    prices: &FloorPrices,
) -> Result<FloorEdges, FloorError> {
    ground.check()?;
    let most = floors.iter().try_fold(0usize, |sum, floor| {
        floor
            .most_edges()
            .and_then(|edges| sum.checked_add(edges))
            .ok_or(FloorError::Overflow)
    })?;
    let mut edges = FloorEdges::with_capacity(most);
    let mut downs = Vec::new();
    for floor in floors {
        floor.check()?;
        floor.priced_moves(prices, &mut edges)?;
        floor.joins_to(ground, prices, &mut edges, &mut downs)?;
    }
    Ok(edges)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Reach {
    pub north_least: i64,
    pub north_most: i64,
    pub west_least: i64,
    pub west_most: i64,
}

impl Reach {
    fn near(&self, other: &Reach) -> bool {
        !(apart(self.north_least, other.north_most)
            || apart(other.north_least, self.north_most)
            || apart(self.west_least, other.west_most)
            || apart(other.west_least, self.west_most))
    }
}

fn apart(least: i64, most: i64) -> bool {
    i128::from(least) > i128::from(most) + 1
}

pub fn meeting_pairs(reach: &[Option<Reach>]) -> Vec<(usize, usize)> {
    let mut pairs = Vec::new();
    for (i, a) in reach.iter().enumerate() {
        let Some(a) = a else {
            continue;
        };
        for (j, z) in reach.iter().enumerate().skip(i + 1) {
            if z.as_ref().is_some_and(|z| a.near(z)) {
                pairs.push((i, j));
            }
        }
    }
    pairs
}

fn at<T: Copy>(values: &[T], place: usize, what: &'static str) -> Result<T, FloorError> {
    values.get(place).copied().ok_or(FloorError::OffArray(what))
}

fn value<T: Copy>(values: &[T], node: i64, what: &'static str) -> Result<T, FloorError> {
    let place = usize::try_from(node).map_err(|_| FloorError::OffArray(what))?;
    at(values, place, what)
}

fn shifted(node: i64, offset: i64) -> Result<i64, FloorError> {
    node.checked_add(offset).ok_or(FloorError::Overflow)
}

fn same(what: &'static str, got: usize, want: usize) -> Result<(), FloorError> {
    if got == want {
        Ok(())
    } else {
        Err(FloorError::Lengths { what, got, want })
    }
}
