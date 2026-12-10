# D7 3D chain form (Wave 130)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`DimensionKind.CHAIN` on a two-face location now paints the
Y14.5 §1.8.14 **chain** form on the 3D presentation overlay:

* a dimension line at the sheet base offset (15 mm)
* siblings that share an axis sit on that same offset
  (no level stack)
* same-axis siblings share one outward so consecutive
  segments meet at the shared feature
* extension lines from both features
* inward arrows on the shared-offset tips
* the incremental printed value (Y14.5 §1.8.14)

`LINEAR` stays the #774 / #776 / #792 offset span.
`ORDINATE` stays the #821 feature leader.
`BASELINE` stays the #830 shared-origin stack.
Circular leader (#799), hole-callout stack (#808),
angular arc (#806), and through-line diameter (#815)
are unchanged.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
shared offset is still the declared faces, not a second table.

## What this is not

* Full D7
* The sheet `DiametralDimension` through-line B-followup (still
  parked)
* A sheet `ChainDimension` annotation class
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
