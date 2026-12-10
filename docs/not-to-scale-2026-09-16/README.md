# D7 3D not-to-scale dimension (Wave 135)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`not_to_scale=True` on a declared size or location now paints the
Y14.5 §1.7.12 **not-to-scale** form on the 3D
presentation overlay:

* a horizontal underline under the printed value
* the same offset-span / circular / through-line /
  ordinate / baseline / chain / origin furniture the
  kind already uses
* a plus-minus band is allowed (the underline covers
  the letters; the ± glyph still paints)
* refused together with `basic=True`, `reference=True`,
  or `limit=True`

`LINEAR` without `not_to_scale=` stays the #774 / #776 / #792
offset span. `ORIGIN` stays #846. The theoretically
exact box stays #841 (`basic=True`). Reference
parentheses stay #852 (`reference=True`). Limit
high-low stays #858 (`limit=True`). `CHAIN` stays
#834. `BASELINE` stays #830. `ORDINATE` stays #821.
Circular leader (#799), hole-callout stack (#808),
angular arc (#806), and through-line diameter (#815)
are unchanged.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
underline still marks the declared faces, not a second
table.

## What this is not

* Full D7
* A sheet underlined `LinearDimension` consume of `not_to_scale=`
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
