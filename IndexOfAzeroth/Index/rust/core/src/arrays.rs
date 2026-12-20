// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
#[derive(Clone, Copy, Debug)]
pub enum Floats<'a> {
    Single(&'a [f32]),
    Double(&'a [f64]),
}

impl<'a> Floats<'a> {
    pub(crate) fn count(self) -> usize {
        match self {
            Floats::Single(values) => values.len(),
            Floats::Double(values) => values.len(),
        }
    }

    pub(crate) fn singles(self) -> impl Iterator<Item = f32> + 'a {
        let singles: &[f32] = match self {
            Floats::Single(values) => values,
            Floats::Double(_) => &[],
        };
        singles.iter().copied()
    }

    pub(crate) fn wides(self) -> impl Iterator<Item = f64> + 'a {
        let (singles, doubles): (&[f32], &[f64]) = match self {
            Floats::Single(values) => (values, &[]),
            Floats::Double(values) => (&[], values),
        };
        singles
            .iter()
            .map(|&x| f64::from(x))
            .chain(doubles.iter().copied())
    }
}

#[derive(Clone, Copy, Debug)]
pub enum Ints<'a> {
    Narrow(&'a [i32]),
    Wide(&'a [i64]),
}

impl<'a> Ints<'a> {
    pub(crate) fn count(self) -> usize {
        match self {
            Ints::Narrow(values) => values.len(),
            Ints::Wide(values) => values.len(),
        }
    }

    pub(crate) fn at(self, place: usize) -> Option<i64> {
        match self {
            Ints::Narrow(values) => values.get(place).map(|&x| i64::from(x)),
            Ints::Wide(values) => values.get(place).copied(),
        }
    }

    pub(crate) fn values(self) -> impl Iterator<Item = i64> + 'a {
        let (narrow, wide): (&[i32], &[i64]) = match self {
            Ints::Narrow(values) => (values, &[]),
            Ints::Wide(values) => (&[], values),
        };
        narrow
            .iter()
            .map(|&x| i64::from(x))
            .chain(wide.iter().copied())
    }
}
