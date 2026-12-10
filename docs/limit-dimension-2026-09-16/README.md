# D7 3D limit dimension (Wave 134)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`limit=True` on a declared size or location now paints the
Y14.5 §1.7.5 **limit** form on the 3D
presentation overlay:

* high and low limits as a single-line dash (`5.100-4.900`)
* a horizontal divider at the printed value (the
  stacked-form rail)
* the same offset-span / circular / through-line /
  ordinate / baseline / chain / origin furniture the
  kind already uses
* no plus-minus glyph (the bounds *are* the limits)
* refused without a plus-minus band
* refused together with `basic=True` or `reference=True`

`LINEAR` without `limit=` stays the #774 / #776 / #792
offset span, and a plus-minus band without `limit=`
stays the #745 ± glyph. `ORIGIN` stays #846. The
theoretically exact box stays #841 (`basic=True`).
Reference parentheses stay #852 (`reference=True`).
`CHAIN` stays #834. `BASELINE` stays #830.
`ORDINATE` stays #821. Circular leader (#799),
hole-callout stack (#808), angular arc (#806), and
through-line diameter (#815) are unchanged.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
divider still marks the declared faces, not a second
table.

## What this is not

* Full D7
* A sheet stacked `LinearDimension` consume of `limit=`
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
