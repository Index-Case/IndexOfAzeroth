// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
pub(crate) fn max64(a: f64, b: f64) -> f64 {
    if a.is_nan() || a >= b { a } else { b }
}

pub(crate) fn max32(a: f32, b: f32) -> f32 {
    if a.is_nan() || a >= b { a } else { b }
}

pub(crate) fn min32(a: f32, b: f32) -> f32 {
    if a.is_nan() || a <= b { a } else { b }
}

pub(crate) fn min64(a: f64, b: f64) -> f64 {
    if a.is_nan() || a <= b { a } else { b }
}

pub(crate) fn unit64(x: f64) -> f64 {
    min64(max64(x, 0.0), 1.0)
}

pub(crate) fn unit32(x: f32) -> f32 {
    min32(max32(x, 0.0), 1.0)
}
