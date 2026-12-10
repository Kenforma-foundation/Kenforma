# D7 3D repetitive features (Wave 137)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`places=N` on a declared size or location now paints the
Y14.5 §1.8.13 **repetitive** form on the 3D
presentation overlay:

* `NX` before the printed value (`4X 5.000`)
* the same offset-span / circular / through-line /
  ordinate / baseline / chain / origin furniture the
  kind already uses
* the count sits *outside* a basic box, reference
  parentheses, limit divider, or not-to-scale underline
* composes with a plus-minus band (`4X 5.000 ±0.100`)
* composes with `maximum=True` / `minimum=True`
  (`4X 5.000 MAX`)
* refused when `N` is not an integer of two or more
  (`1X` is not repetitive; a bool / Quantity is not a count)

`LINEAR` without `places=` stays the #774 / #776 / #792
offset span. `ORIGIN` stays #846. The theoretically
exact box stays #841 (`basic=True`). Reference
parentheses stay #852 (`reference=True`). Limit
high-low stays #858 (`limit=True`). Not-to-scale
underline stays #864 (`not_to_scale=True`). Single-limit
MAX/MIN stays #869 (`maximum=` / `minimum=`). `CHAIN`
stays #834. `BASELINE` stays #830. `ORDINATE` stays
#821. Circular leader (#799), hole-callout stack
(#808), angular arc (#806), and through-line
diameter (#815) are unchanged.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
prefix still marks the declared faces, not a second
table.

## What this is not

* Full D7
* A sheet `nX` `LinearDimension` consume of `places=`
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
