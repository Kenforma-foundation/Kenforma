# D7 3D controlled radius (Wave 141)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`controlled_radius=True` on a declared radius now paints the
Y14.5 §1.8.2.1 **controlled radius** form on the 3D
presentation overlay:

* `CR` before a radial value (`CR4.500`)
* the same circular-leader furniture the kind already uses
* the prefix sits *inside* a not-to-scale underline, basic
  box, or reference parenthesis; nX stays outside
* composes with a plus-minus band (`CR4.500 ±0.100`)
* composes with `places=N` (`4X CR4.500`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`, and
  `arc_length=True`
* refused on `DIAMETER`, `DIAMETRAL`, `LINEAR`,
  `ANGULAR`, `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those are not a
  controlled radius)
* refused together with `spherical=True`
  (`SR` is not `CR`)

`RADIAL` without `controlled_radius=` stays the
#799 circular leader (`R`). `spherical=True` stays
#894 (`SR` / `S⌀`). `ORIGIN` stays #846. The
theoretically exact box stays #841 (`basic=True`).
Reference parentheses stay #852 (`reference=True`).
Limit high-low stays #858 (`limit=True`). Not-to-scale
underline stays #864 (`not_to_scale=True`). Single-limit
MAX/MIN stays #869 (`maximum=` / `minimum=`).
Repetitive nX stays #876 (`places=`).
Statistical ST stays #883 (`statistical=`).
Arc-length mark stays #888 (`arc_length=`).
`CHAIN` stays #834. `BASELINE` stays #830.
`ORDINATE` stays #821. Hole-callout stack
(#808) and angular arc (#806) are unchanged.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## What this is not

* Full D7
* A redo of Wave 140 #894 (Y14.5 §1.8.1 / §1.8.2.5 spherical `S⌀` / `SR`)
* A redo of #888 arc length, #883 statistical ST, #876 nX,
  #869 MAX/MIN, #864 not-to-scale, #858 limit, or
  #852 reference parentheses
* A sheet `CR` `RadialDimension` consume of
  `controlled_radius=`
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
