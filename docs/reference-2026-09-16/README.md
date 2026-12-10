# D7 3D reference dimension (Wave 133)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`reference=True` on a declared size or location now paints the
Y14.5 §1.7.6 **informational** form on the 3D
presentation overlay:

* parentheses around the printed value
* the same offset-span / circular / through-line /
  ordinate / baseline / chain / origin furniture the
  kind already uses
* no plus-minus band (refused at declare time — a
  reference dimension is not inspected)
* refused together with `basic=True` (theoretically
  exact boxes the value; reference parentheses it)

`LINEAR` without `reference=` stays the #774 / #776 / #792
offset span. `ORIGIN` stays #846. The theoretically
exact box stays #841 (`basic=True`). `CHAIN` stays #834.
`BASELINE` stays #830. `ORDINATE` stays #821.
Circular leader (#799), hole-callout stack (#808),
angular arc (#806), and through-line diameter (#815)
are unchanged.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
parentheses still mark the declared faces, not a second
table.

## What this is not

* Full D7
* A sheet parenthesised `LinearDimension` consume of
  `reference=`
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
