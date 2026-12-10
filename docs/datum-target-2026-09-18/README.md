# D7 3D datum target (Wave 161)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`NamedFace.datum_target(index, area=…)` on a face that already
carries `as_datum` now paints the Y14.5 §4.24 **datum-target
divided circle** on the 3D presentation overlay:

* a 10 mm divided circle at the derived text point (`A1`)
* a horizontal chord through the centre — the same grammar
  the sheet `DatumTarget` already draws
* an X on the feature for a target *point* (omit `area`)
* `⌀6.000` in the label for a circular target area
* a second target on the same face steps along the
  lettering axis so A1 and A2 do not occupy one point
* datums first, then targets, then tolerances, then
  dimensions — the same prefix
  `Drawing.presentation_placements` walks
* the boxed datum letter stays #756
* the face must already carry `as_datum`; a free-floating
  circle is refused
* `clear_datum('A')` drops A1 / A2 with the letter

`ROLE_DATUM_TARGET` is the overlay role.
`DeclaredDatumTarget` is the part-scoped fact.
`datum_target_from_callout` is that furniture.

`as_datum` without a target stays the triangle + boxed
letter (#756). `between=True` stays #980 (`↔`). Named
extremities stay #1017. The CF hexagon stays #1009. The
all-over double circle stays #1001. The leader-elbow
circle stays #998.

SI millimetre furniture; overlay still converts to metres at
paint time. The target still marks the declared face, not a
second table.

## What this is not

* Full D7
* A redo of Wave 160 #1017 (Y14.5 §3.3.19 between A/B extremities)
* A redo of Wave 159 #1009 (Y14.5 §2.7.5 continuous-feature hexagon)
* A redo of Wave 158 #1001 (Y14.5 §3.3.18 all-over double circle)
* A redo of Wave 157 #998 (Y14.5 §3.3.17 leader-elbow circle)
* A redo of Wave 156 #991 (Y14.5 §3.3.18 all over `◎`)
* A redo of Wave 155 #985 (Y14.5 §3.3.17 all around `↻`)
* A redo of Wave 154 #980 (Y14.5 §3.3.19 between `↔`)
* A redo of Wave 153 #975 (Y14.5 §2.7.5 continuous feature `CF`)
* A redo of #756 Y14.5 3D datum triangles
* A redo of earlier note/prefix slices (TYP / EQ SP / THRU /
  chamfer / spherical / …)
* A sheet `DatumTarget` consume of `DeclaredDatumTarget`
* The 3D composite FCF (Y14.5 composite, Wave 162)
* A movable datum target (Y14.5 §4.24, Wave 163)
* Envelope `Ⓔ` (Y14.5 §2.7.1, Wave 164)
* Free-state `Ⓕ` (Y14.5 circled F, Wave 165)
* Projected `Ⓟ` (Y14.5 circled P, Wave 166)
* Independency `Ⓘ` (still later)
* A non-45° / two-linear chamfer form
  (Y14.5 §4.5.16 still later)
* The sheet hole-callout stack (`format_hole_callout`
  + rim arrow) — still parked
* Binary DWG / ODA
* DualBrep / CADFS
* A Decision 9 change
