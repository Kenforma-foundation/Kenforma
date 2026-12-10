# D7 3D baseline stack (Wave 129)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`DimensionKind.BASELINE` on a two-face location now paints the
Y14.5 §1.8.15 **baseline** form on the 3D presentation overlay:

* a dimension line at the sheet base offset (15 mm)
* siblings that share an origin face and axis stack by
  measured span (`+10 mm` per level)
* extension lines from both features
* inward arrows on the stacked tips
* the absolute printed value (Y14.5 §1.8.15)

`LINEAR` stays the #774 / #776 / #792 offset span.
`ORDINATE` stays the #821 feature leader. Circular leader
(#799), hole-callout stack (#808), angular arc (#806), and
through-line diameter (#815) are unchanged.

SI millimetre furniture; overlay still converts to metres at
paint time. `.present_at` keeps the author's letters; the
stack offset is still the declared faces, not a second table.

## What this is not

* Full D7
* Y14.5 §1.8.14 chain dimensioning
* The sheet `DiametralDimension` through-line B-followup (still
  parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
