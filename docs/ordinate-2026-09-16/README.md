# D7 3D ordinate form (Wave 128)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`DimensionKind.ORDINATE` on a two-face location now paints the
Y14.5 §1.8.16 form on the 3D presentation overlay:

* a short perpendicular leader from the feature (`point2`)
* no arrowhead
* no dimension line
* the absolute printed value (Y14.5 §1.8.16.2)

`LINEAR` stays the #774 / #776 / #792 offset span. `BASELINE`
stays that same linear stack — the sheet `BaselineDimension`
level offset is not this slice. Circular leader (#799), hole
stack (#808), angular arc (#806), and through-line diameter
(#815) are unchanged.

## What this is not

* Full D7
* 3D baseline stacking (parked)
* The sheet `DiametralDimension` through-line B-followup (still
  parked)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
