# D7 3D dimension origin (Wave 132)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`DimensionKind.ORIGIN` on a two-face location now paints the
Y14.5 §1.8.12 **dimension origin** form on the 3D
presentation overlay:

* the same offset-span dimension line `LINEAR` already uses
* an open circle at the origin-end tip (the first named face)
* one inward arrow at the feature end
* the absolute printed value (always positive)

`LINEAR` stays the #774 / #776 / #792 offset span.
`CHAIN` stays #834. `BASELINE` stays #830.
`ORDINATE` stays #821. The theoretically exact box
stays #841 (`basic=True` on an existing kind).
Circular leader (#799), hole-callout stack (#808),
angular arc (#806), and through-line diameter (#815)
are unchanged.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
circle still marks the declared origin face, not a second
table.

## What this is not

* Full D7
* A sheet `OriginDimension` annotation class
* The sheet `DiametralDimension` through-line B-followup
  (still parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
