# D7 3D single-limit dimension (Wave 136)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`maximum=True` / `minimum=True` on a declared size or
location now paints the Y14.5 §5.5 **single-limit** form
on the 3D presentation overlay:

* `MAX` or `MIN` after the printed value (`5.000 MAX`)
* the same offset-span / circular / through-line /
  ordinate / baseline / chain / origin furniture the
  kind already uses
* no plus-minus glyph (the unspecified limit is zero
  or infinity)
* refused with a plus-minus band
* refused together with `basic=True`, `reference=True`,
  `limit=True`, or `not_to_scale=True`
* refused when both `maximum=True` and `minimum=True`

`LINEAR` without `maximum=` / `minimum=` stays the
#774 / #776 / #792 offset span. `ORIGIN` stays #846.
The theoretically exact box stays #841 (`basic=True`).
Reference parentheses stay #852 (`reference=True`).
Limit high-low stays #858 (`limit=True`). Not-to-scale
underline stays #864 (`not_to_scale=True`). `CHAIN`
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
* A sheet `MAX` / `MIN` `LinearDimension` consume of
  `maximum=` / `minimum=`
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
