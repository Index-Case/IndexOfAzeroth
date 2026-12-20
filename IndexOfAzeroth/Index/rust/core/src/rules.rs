// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Swim {
    pub depth: f64,
    pub price: f64,
    pub base: f64,
    pub ocean: f64,
    pub offshore_from: f64,
    pub offshore_span: f64,
    pub offshore_cost: f64,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Slope {
    pub easy_up: f64,
    pub max_up: f64,
    pub climb: f64,
    pub steep_cost: f64,
    pub scramble: f64,
    pub up_move: f64,
    pub up_price: f64,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Mobs {
    pub danger_cost: f64,
    pub cap: f64,
    pub ring_cost: f64,
    pub seek_floor: f64,
    pub seek_gain: f64,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Marks {
    pub wild: f64,
    pub building: f64,
    pub road: f64,
    pub path: f64,
    pub gather: f64,
    pub over_road: f64,
    pub over: f64,
    pub capital: f64,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Drops {
    pub down: f64,
    pub jump_least: f64,
    pub jump_most: f64,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Fall {
    pub most: Option<f64>,
    pub safe: f64,
    pub guard: bool,
    pub guard_float: bool,
    pub guard_cost: f64,
    pub run_float: f64,
    pub drop_cost: f64,
    pub margin: f64,
    pub from: f64,
    pub share: f64,
    pub off: f64,
    pub run_speed: f64,
    pub top_seconds: f64,
    pub top_yards: f64,
    pub pull: f64,
    pub top_speed: f64,
    pub health_run: f64,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Rules {
    pub cell: f64,
    pub ghost: bool,
    pub swim: Swim,
    pub slope: Slope,
    pub mobs: Mobs,
    pub marks: Marks,
    pub drops: Drops,
    pub fall: Fall,
}

impl Rules {
    pub fn fall_most(&self) -> Option<f64> {
        self.fall.most.filter(|most| *most != 0.0)
    }
}
