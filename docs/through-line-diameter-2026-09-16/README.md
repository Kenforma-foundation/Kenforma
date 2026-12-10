# D7 3D through-line diameter (Wave 127)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`DimensionKind.DIAMETER` on a single cylinder now paints the Y14.5
§1.8.2 through-line form on the 3D presentation overlay:

* opposite-rim arrows
* a dimension line through the axis
* the same `⌀` prefix the circular leader already letters
* the #792 narrow-span switch when the printed value is wider than
  the diameter (9 mm `⌀9.000` is; a 40 mm span is not)

`DIAMETRAL` / `RADIAL` stay the #799 rim leader. `HOLE` with
`Part.hole` wizard metadata stays the #808 stack. Prior linear
furniture (#774 / #776 / #792), the angular arc (#806), and the
coverage refuse (#786) are unchanged.

## What this is not

* Full D7
* The sheet `DiametralDimension` through-line B-followup (still
  parked — leader form remains the sheet circle consume)
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
* A `HOLE` stack invented from a bare cylinder
