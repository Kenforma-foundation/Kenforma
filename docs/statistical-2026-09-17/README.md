# D7 3D statistical tolerancing (Wave 138)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`statistical=True` on a declared size or
location now paints the Y14.5 §2.17
**statistical tolerancing** form on the 3D
presentation overlay:

* `ST` after the plus-minus band (`5.000 ±0.100 ST`)
* an elongated hexagon around those two letters
* the same offset-span / circular / through-line /
  ordinate / baseline / chain / origin furniture the
  kind already uses
* the suffix sits *outside* a not-to-scale underline
  or limit divider
* composes with a plus-minus band (required)
* composes with `places=N` (`4X 5.000 ±0.100 ST`)
* composes with `limit=True` (`5.100-4.900 ST`)
* composes with `not_to_scale=True`
* refused without a plus-minus band
* refused together with `basic=True`,
  `reference=True`, `maximum=True`, or
  `minimum=True`

`LINEAR` without `statistical=` stays the
#774 / #776 / #792 offset span. `ORIGIN` stays #846.
The theoretically exact box stays #841 (`basic=True`).
Reference parentheses stay #852 (`reference=True`).
Limit high-low stays #858 (`limit=True`). Not-to-scale
underline stays #864 (`not_to_scale=True`). Single-limit
MAX/MIN stays #869 (`maximum=` / `minimum=`).
Repetitive nX stays #876 (`places=`). `CHAIN`
stays #834. `BASELINE` stays #830. `ORDINATE` stays
#821. Circular leader (#799), hole-callout stack
(#808), angular arc (#806), and through-line
diameter (#815) are unchanged.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
suffix still marks the declared faces, not a second
table.

## What this is not

* Full D7
* A sheet `ST` `LinearDimension` consume of
  `statistical=`
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
