# D7 3D composite FCF (Wave 162)

**Status:** one furniture slice, not full D7.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`composite=` / `composite_datums=` on a declared geometric
tolerance now paints the Y14.5 **composite feature-control
frame** on the 3D presentation overlay:

* two stacked segments under one shared characteristic
* the lower segment is the tighter zone (Y14.5 composite)
* a horizontal divider that starts after the shared
  characteristic cell — the same grammar the sheet
  `CompositeFrame` already draws
* the same FCF outer box + cell dividers #765 already
  paints for a single row
* datums → targets → tolerances → dimensions — the same
  prefix `Drawing.presentation_placements` walks
* one characteristic, one table row; a second POSITION
  on the same face is still `ToleranceAlreadyDeclaredError`
* a looser lower zone is refused (the lower segment is
  the tighter control)
* `composite_datums=` without `composite=` is refused
* `FeatureControlFrame.of` stays the upper segment
  (sheet consume of the stacked box is not this slice)

```python
part.named_face('Cut1.wall').tolerance(
    Characteristic.POSITION,
    ToleranceZone(0.5, diametral=True),
    datums=('A', 'B', 'C'),
    composite=ToleranceZone(0.1, diametral=True),
    composite_datums=('A',),
)
```

`frame_for_tolerance` is the overlay / validator constructor.
`is_composite` is the overlay predicate (non-empty
`FcfLayout.horizontals`).

A single-row tolerance stays #765. `as_datum` stays the
#756 triangle. The datum-target divided circle stays
#1023. `between=True` stays #980 (`↔`). Named extremities
stay #1017. The CF hexagon stays #1009. The all-over
double circle stays #1001. The leader-elbow circle
stays #998.

SI millimetre furniture; overlay still converts to metres
at paint time. `.present_at` keeps the author's attach;
the stacked box stays centred on the text point.

## What this is not

* Full D7
* A redo of Wave 161 #1023 (Y14.5 §4.24 datum target)
* A redo of Wave 160 #1017 (Y14.5 §3.3.19 between A/B extremities)
* A redo of Wave 159 #1009 (Y14.5 §2.7.5 continuous-feature hexagon)
* A redo of Wave 158 #1001 (Y14.5 §3.3.18 all-over double circle)
* A redo of Wave 157 #998 (Y14.5 §3.3.17 leader-elbow circle)
* A redo of Wave 156 #991 (Y14.5 §3.3.18 all over `◎`)
* A redo of Wave 155 #985 (Y14.5 §3.3.17 all around `↻`)
* A redo of Wave 154 #980 (Y14.5 §3.3.19 between `↔`)
* A redo of Wave 153 #975 (Y14.5 §2.7.5 continuous feature `CF`)
* A redo of #765 3D FCF box furniture (single row)
* A redo of #756 Y14.5 3D datum triangles
* A redo of earlier note/prefix slices (TYP / EQ SP / THRU /
  chamfer / spherical / …)
* A sheet `CompositeFrame` consume of `composite=`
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
