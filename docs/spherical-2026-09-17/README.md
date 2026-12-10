# D7 3D spherical size (Wave 140)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`spherical=True` on a declared diameter or
radius now paints the Y14.5 §1.8.1 /
§1.8.2.5 **spherical size** form on the 3D
presentation overlay:

* `S⌀` before a diametral / through-line
  value (`S⌀9.000`)
* `SR` before a radial value (`SR4.500`)
* the same circular-leader / through-line
  furniture the kind already uses
* the prefix sits *inside* a not-to-scale
  underline, basic box, or reference
  parenthesis; nX stays outside
* composes with a plus-minus band
  (`S⌀9.000 ±0.100`)
* composes with `places=N` (`4X S⌀9.000`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`,
  `maximum=` / `minimum=`, and
  `arc_length=True`
* refused on `LINEAR`, `ANGULAR`,
  `ORDINATE`, `BASELINE`, `CHAIN`,
  `ORIGIN`, and `HOLE` (those are not
  a spherical size)

`DIAMETRAL` / `RADIAL` without `spherical=`
stay the #799 circular leader (`⌀` / `R`).
`DIAMETER` without `spherical=` stays the
#815 through-line (`⌀`). `ORIGIN` stays #846.
The theoretically exact box stays #841
(`basic=True`). Reference parentheses stay
#852 (`reference=True`). Limit high-low stays
#858 (`limit=True`). Not-to-scale underline
stays #864 (`not_to_scale=True`). Single-limit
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
* A redo of Wave 139 #888 (Y14.5 §1.8.11 arc length)
* A redo of #883 statistical ST, #876 nX, #869 MAX/MIN,
  #864 not-to-scale, #858 limit, or #852 reference
  parentheses
* A sheet `S⌀` / `SR` `DiametralDimension` consume of
  `spherical=`
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
