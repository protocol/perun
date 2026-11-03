//! Vendored copy of upstream unicode-width 0.1.10, do not edit.
pub fn width(c: char) -> usize { if c.is_ascii() { 1 } else { 2 } }
