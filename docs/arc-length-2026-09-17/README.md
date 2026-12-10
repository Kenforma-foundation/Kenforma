# D7 3D arc length (Wave 139)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`arc_length=True` on a declared size or
location now paints the Y14.5 §1.8.11
**arc length** form on the 3D
presentation overlay:

* a circular-segment mark above the printed
  value (the letters stay the kind's value)
* the same offset-span / circular / through-line /
  ordinate / baseline / chain / origin furniture the
  kind already uses
* the mark sits *over* the printed core; nX and
  ST stay outside that wrap
* composes with a plus-minus band (`5.000 ±0.100`)
* composes with `places=N` (`4X 5.000`)
* composes with `statistical=True`
* composes with `basic=True`, `reference=True`,
  `limit=True`, `not_to_scale=True`, and
  `maximum=` / `minimum=`
* refused on `ANGULAR` (Y14.5 §1.8.1 letters
  the included angle, not an arc length)

`LINEAR` without `arc_length=` stays the
#774 / #776 / #792 offset span. `ORIGIN` stays #846.
The theoretically exact box stays #841 (`basic=True`).
Reference parentheses stay #852 (`reference=True`).
Limit high-low stays #858 (`limit=True`). Not-to-scale
underline stays #864 (`not_to_scale=True`). Single-limit
MAX/MIN stays #869 (`maximum=` / `minimum=`).
Repetitive nX stays #876 (`places=`). Statistical ST
stays #883 (`statistical=`). `CHAIN` stays #834.
`BASELINE` stays #830. `ORDINATE` stays #821.
Circular leader (#799), hole-callout stack (#808),
angular arc (#806), and through-line diameter
(#815) are unchanged.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
mark still marks the declared faces, not a second
table.

## What this is not

* Full D7
* A redo of #883 statistical ST + elongated hexagon
* A sheet arc-length `LinearDimension` consume of
  `arc_length=`
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
